"""图片 OCR 导入(基于 rapidocr_onnxruntime,已纳入核心依赖)。

OCR 结果按坐标重建文本行,便于后续按题号/选项解析。
"""
import os
import re

from werkzeug.utils import secure_filename

from . import config as cfgmod, import_text, normalize

_engine = None


def ocr_available():
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _get_engine(cfg=None):
    global _engine
    if _engine is not None:
        return _engine
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        raise RuntimeError('未安装 OCR 依赖。请在 venv 中运行: '
                           'python -m pip install -r requirements.txt')
    _engine = RapidOCR()
    return _engine


def save_upload(file_storage, cfg=None):
    """保存上传图片到 data/uploads,返回绝对路径。"""
    folder = cfgmod.upload_dir(cfg)
    os.makedirs(folder, exist_ok=True)
    name = secure_filename(file_storage.filename or 'upload.png')
    if not name:
        name = 'upload.png'
    base, ext = os.path.splitext(name)
    path = os.path.join(folder, name)
    i = 1
    while os.path.exists(path):
        path = os.path.join(folder, '{}_{}{}'.format(base, i, ext))
        i += 1
    file_storage.save(path)
    return path


# OCR 常见误识别:题型标记的形近字、括号被识别成 0/O、浅色选项字母漏识别
_QTYPE_CANON = ('單選題', '单选题', '多选題', '多选题', '判断題', '判断题', '填空題', '填空题')
_TAG_CHAR_FIX = {
    '罩': '單', '遥': '選', '逡': '選', '題': '題', '题': '题',
    '單': '單', '選': '選', '择': '選', '擇': '選',
}
_QNUM_LINE = re.compile(r'^\s*\d+\s*(?:【[^】]*】|[.．、]|\S)')
_OPT_PREFIX = re.compile(r'^\s*([A-Za-z])\s*[、.．)）:：]\s*(.*)$')
_ANS_LINE = re.compile(r'(我的答案|正确答案|答案)\s*[:：]')


def _fix_qtype_tag(tag):
    fixed = ''.join(_TAG_CHAR_FIX.get(ch, ch) for ch in tag)
    return '【' + fixed + '】' if fixed in _QTYPE_CANON else None


def clean_ocr_text(text):
    """纠正截图 OCR 的三类常见错误,输出便于核对的规范文本。"""
    lines = []
    for line in normalize.strip_noise_lines(text).splitlines():
        line = line.rstrip()
        m = re.match(r'^(\s*\d+\s*)【?([^】\s]{2,6})】?\s*(.*)$', line)
        if m:
            fixed = _fix_qtype_tag(m.group(2))
            if fixed:
                line = m.group(1).rstrip() + fixed + m.group(3)
        # 两个汉字之间的 0/O/o 几乎都是 () 的误识别
        line = re.sub(r'(?<=[\u4e00-\u9fff])[0Oo](?=[\u4e00-\u9fff])', '()', line)
        lines.append(line)

    out, i = [], 0
    while i < len(lines):
        out.append(lines[i])
        if not _QNUM_LINE.match(lines[i]):
            i += 1
            continue
        j, block = i + 1, []
        # 题号行后第一行若为长句/残缺括号,是题干,不能当选项补字母
        if j < len(lines) and not _OPT_PREFIX.match(lines[j]):
            first = lines[j].strip()
            if len(first) >= 15 or first.startswith(')'):
                first = re.sub(r'^\s*\)(?=\S)', '()', first)
                lines[j] = first
                out.append(first)
                j += 1
        while j < len(lines) and lines[j].strip():
            if _QNUM_LINE.match(lines[j]) or _ANS_LINE.search(lines[j]):
                break
            block.append(lines[j])
            j += 1
        if block:
            anchor = next(((k, _OPT_PREFIX.match(b).group(1).upper())
                           for k, b in enumerate(block) if _OPT_PREFIX.match(b)), None)
            base = ord(anchor[1]) - anchor[0] if anchor else ord('A')
            for k, b in enumerate(block):
                om = _OPT_PREFIX.match(b)
                if om:
                    letter, content = om.group(1).upper(), om.group(2).strip()
                else:
                    code = base + k
                    letter = chr(code) if ord('A') <= code <= ord('Z') else '?'
                    content = b.strip()
                out.append('{}、{}'.format(letter, content))
        i = j
    return '\n'.join(out)


def ocr_image(path, cfg=None):
    """识别图片,返回 (按阅读顺序排列的文本, 平均置信度)。"""
    engine = _get_engine(cfg)
    result, _ = engine(path)
    items = []
    for box, text, score in (result or []):
        if normalize.is_skewed_box(box):
            continue  # 倾斜的水印(姓名/学号),与题目无关
        try:
            y = sum(p[1] for p in box) / len(box)
            x = min(p[0] for p in box)
            items.append((y, x, str(text).strip(), float(score)))
        except Exception:
            continue
    items.sort(key=lambda r: (r[0], r[1]))
    lines, bucket, confs = [], [], []
    for y, x, text, score in items:
        if bucket and abs(y - bucket[0][0]) <= 13:
            bucket.append((y, x, text, score))
        else:
            if bucket:
                lines.append(bucket)
            bucket = [(y, x, text, score)]
        confs.append(score)
    if bucket:
        lines.append(bucket)
    text = '\n'.join(' '.join(t for _y, _x, t, _s in sorted(b, key=lambda r: r[1]))
                     for b in lines)
    conf = round(sum(confs) / len(confs), 3) if confs else 0.0
    return clean_ocr_text(text), conf


def parse_ocr_text(text, source_ref='', confidence=None):
    """OCR 文本 -> 题目列表,低置信度题目进入待确认。"""
    questions = import_text.parse_text(text)
    for q in questions:
        q['note'] = 'OCR 识别,请人工核对'
    return questions
