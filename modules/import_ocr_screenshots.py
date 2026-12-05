"""小测成绩截图 OCR 解析。

从截图 OCR 结果中按 y 坐标重建文本行,识别题号、题干、选项、我的答案。
选项字母常因浅色字漏识别,按出现顺序补 A/B/C/D。
"""
import os
import re

from . import normalize

_engine = None

NOISE_RE = re.compile(
    r'题量|满分|第\s*\d+\s*次作答|本次成|单选题\s*[（(]?\s*共|多选题\s*[（(]?\s*共'
    r'|章节测验|^\d+[.．]\d+\s*分|^\d+\s*分', re.I
)
QNUM_RE = re.compile(r'^\s*(\d+)\s*【[^】]*】\s*(\d+)\s*[.．、]\s*(.*)$')
QNUM_TAGGED = re.compile(r'^\s*(\d+)\s*【[^】]*】\s*(.*)$')
QNUM_SIMPLE = re.compile(r'^\s*(\d+)\s*[.．、]\s*(.*)$')
QTYPE_SCORE = re.compile(
    r'^\s*\d+\s*[.．、]?\s*[(（]?\s*(?:单|多)选题\s*[,，]\s*[\d.]+\s*分\s*[)）]?\s*$')
ANS_RE = re.compile(r'(?:我的答案|正确答案|答案)\s*[:：]\s*([A-Za-z]{1,6})')
OPT_PREFIX = re.compile(r'^\s*[(（]?([A-Za-z])\s*[、.．)）:：]\s*')
CHAPTER_RE = re.compile(r'^第\s*[一二三四五六七八九十\d]+\s*讲')


def get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def ocr_lines(path):
    """OCR 图片并返回按位置重建后的 [(y, x, text)]。"""
    result, _ = get_engine()(path)
    raw = []
    for box, text, score in (result or []):
        if normalize.is_skewed_box(box):
            continue  # 倾斜水印(姓名/学号),不参与题目解析
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        raw.append({'y': sum(ys) / len(ys), 'x': min(xs), 'text': str(text).strip()})
    raw.sort(key=lambda r: (r['y'], r['x']))
    lines, bucket = [], []
    for item in raw:
        if bucket and abs(item['y'] - bucket[0]['y']) <= 13:
            bucket.append(item)
        else:
            if bucket:
                lines.append(bucket)
            bucket = [item]
    if bucket:
        lines.append(bucket)
    out = []
    for b in lines:
        b.sort(key=lambda r: r['x'])
        text = ' '.join(r['text'] for r in b).strip()
        if text:
            out.append((b[0]['y'], b[0]['x'], text))
    return out


def parse_lines(lines, source_ref='', chapter='', require_answer=True):
    """把 OCR 文本行转成题目列表。require_answer=False 时允许无答案题(用于匹配)。"""
    questions, cur, in_options = [], None, False

    def flush():
        nonlocal cur, in_options
        if cur and cur['stem'] and (cur['answer'] or not require_answer):
            cur['answer'] = normalize.normalize_answer(cur['answer'])
            cur['qtype'] = 'multi' if len(cur['answer']) > 1 else 'single'
            cur['options'] = ['{}. {}'.format(chr(65 + i), t)
                              for i, t in enumerate(cur['options']) if t]
            questions.append(cur)
        cur, in_options = None, False

    for y, x, text in lines:
        if not text or normalize.is_noise_line(text):
            continue
        if CHAPTER_RE.match(text):
            flush()
            chapter = text
            continue
        if NOISE_RE.search(text) and not ANS_RE.search(text):
            continue

        if QTYPE_SCORE.match(text):
            # 「5. (单选题，2.0 分)」这类行只有题号和分值,题干在下一行
            flush()
            cur = {'stem': '', 'options': [], 'answer': '', 'chapter': chapter,
                   'source_ref': source_ref, 'note': '截图OCR,请核对'}
            in_options = False
            continue

        if cur and not cur['stem'] and not in_options:
            # 题干行:补回被 OCR 丢掉的前半括号
            cur['stem'] = re.sub(r'^\s*\)(?=\S)', '()', text).strip()
            in_options = True
            continue

        qm = QNUM_RE.match(text)
        qn = QNUM_TAGGED.match(text) if not qm else None
        qs = QNUM_SIMPLE.match(text) if not (qm or qn) else None
        if qm or qn or qs:
            flush()
            stem = qm.group(3) if qm else (qn.group(2) if qn else qs.group(2))
            cur = {'stem': stem.strip(), 'options': [], 'answer': '',
                   'chapter': chapter, 'source_ref': source_ref, 'note': '截图OCR,请核对'}
            in_options = True
            continue

        am = ANS_RE.search(text)
        if am and cur:
            cur['answer'] = am.group(1)
            in_options = False
            continue

        if in_options and cur:
            content = OPT_PREFIX.sub('', text).strip()
            content = re.sub(r'^\d+[.．]\d+\s*分?$', '', content).strip()
            if content:
                cur['options'].append(content)
    flush()
    return questions


def parse_image(path, require_answer=True):
    """识别单张截图,返回题目列表。"""
    return parse_lines(ocr_lines(path), source_ref=os.path.basename(path),
                       require_answer=require_answer)


def parse_folder(folder, max_files=None):
    """识别文件夹内所有 png,返回 (题目列表, 文件统计)。"""
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(('.png', '.jpg', '.jpeg')))
    if max_files:
        files = files[:max_files]
    all_q, stats = [], []
    chapter = ''
    for name in files:
        path = os.path.join(folder, name)
        try:
            lines = ocr_lines(path)
            for _y, _x, text in lines[:1]:
                if CHAPTER_RE.match(text):
                    chapter = text
            qs = parse_lines(lines, source_ref=os.path.basename(folder) + '/' + name, chapter=chapter)
        except Exception as exc:
            qs = []
            stats.append((name, 0, str(exc)[:60]))
            continue
        all_q.extend(qs)
        stats.append((name, len(qs), ''))
    return all_q, stats
