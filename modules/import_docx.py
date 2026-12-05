""".docx 题库解析导入。依赖 python-docx(见 requirements.txt)。

针对从网页复制粘贴到 Word 的题库做了专门适配,支持:
  1【单选题】1.题干( ) / · A、选项 / 我的答案：A
  1．［单选题］题干 / A.选项 B.选项 … 我的答案：C(同一行)
  1.[单选题]题干 / A.选项(分行) / 我的答案：C
  1、题干 / A.选项 / 答案:B
"""
import os
import re

from . import normalize

try:
    from docx import Document
except ImportError:
    Document = None

QTYPE_TAG = r'(?:不定项选择题|单选题|多选题|不定项|单选|多选)'
QNUM_TAGGED = re.compile(
    r'^\s*(\d+)\s*[.．、]?\s*[\[【［]?\s*(' + QTYPE_TAG + r')\s*[\]】］]?\s*(?:(\d+)\s*[.．、]\s*)?(.*)$'
)
QNUM_SIMPLE = re.compile(r'^\s*(?:第\s*)?(\d+)\s*[.、．)）:：]\s*(.*)$')
CHAPTER_RE = re.compile(
    r'^\s*(?:第\s*[一二三四五六七八九十百\d]+\s*讲.{0,12}章节测验'
    r'|[一二三四五六七八九十\d]+\s*[.．、]\s*(?:单选题|多选题).{0,20}'
    r'|.{0,12}章节测验)\s*$'
)
NOISE_RE = re.compile(
    r'^\s*(?:\d{1,2}:\d{2}|KB/S|\d+%\s*章节|已完成.{0,30}|本次得分\s*[:：].{0,20}'
    r'|得分\s*[:：]\s*[\d.]+\s*分?|章节测验)\s*$', re.I
)
ANS_RE = re.compile(r'(?:我的答案|正确答案|答案)\s*[:：]\s*([A-Za-z]{1,6})')
OPT_MARK_RE = re.compile(r'(?:^|[\s·•])[(（]?([A-Z])\s*[、.．)）:：]\s*')
PUNCT_STRIP = re.compile(r'^[\s·•\u00a0]+')


def _clean(line):
    return PUNCT_STRIP.sub('', line or '').strip()


def _split_options(line):
    """从一行中拆出 [(字母, 内容)];支持一行多个选项。"""
    text = _clean(line)
    if not text:
        return []
    marks = list(OPT_MARK_RE.finditer(text))
    if not marks:
        return []
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        content = text[m.end():end].strip()
        out.append((m.group(1).upper(), content))
    return out


def _qtype(tag, answer):
    if '多' in (tag or ''):
        return 'multi'
    return 'multi' if len(normalize.normalize_answer(answer)) > 1 else 'single'


def parse_docx(path):
    """解析 .docx,返回题目字典列表(与 import_text 结构一致)。"""
    if Document is None:
        raise RuntimeError('未安装 python-docx,请运行: python -m pip install -r requirements.txt')
    if not os.path.isfile(path):
        raise FileNotFoundError(path)

    doc = Document(path)
    lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                lines.append('  '.join(cells))

    out, cur, chapter = [], None, ''

    def flush():
        nonlocal cur
        if cur and cur['stem']:
            cur['answer'] = normalize.normalize_answer(cur['answer'])
            cur['qtype'] = _qtype(cur.get('_tag'), cur['answer'])
            cur['chapter'] = chapter
            out.append(cur)
        cur = None

    for raw in lines:
        line = _clean(raw)
        if not line or NOISE_RE.match(line):
            continue
        if CHAPTER_RE.match(line):
            flush()
            chapter = line
            continue

        qm = QNUM_TAGGED.match(line)
        qs = QNUM_SIMPLE.match(line)
        if qm or qs:
            flush()
            if qm:
                tag, stem, number = qm.group(2), qm.group(4), qm.group(1)
            else:
                tag, stem, number = '', qs.group(2), qs.group(1)
            stem = re.sub(r'^[\s\u00a0]+', '', stem)
            cur = {'number': int(number), 'stem': stem.strip(), 'options': [],
                   'answer': '', 'analysis': '', 'chapter': chapter,
                   'note': '', '_tag': tag}
            rest = stem
            am = ANS_RE.search(rest)
            if am:
                cur['answer'] = am.group(1)
                rest = rest[:am.start()] + rest[am.end():]
            for letter, content in _split_options(rest):
                cur['options'].append('{}. {}'.format(letter, content))
            continue

        if not cur:
            continue

        am = ANS_RE.search(line)
        if am:
            cur['answer'] = am.group(1)
            line = line[:am.start()] + line[am.end():]
        opts = _split_options(line)
        if opts:
            for letter, content in opts:
                cur['options'].append('{}. {}'.format(letter, content))
            continue
        rest = line.strip()
        if not rest:
            continue
        if not cur['options']:
            cur['stem'] += ' ' + rest
        else:
            cur['analysis'] += (' ' if cur['analysis'] else '') + rest
    flush()
    return [q for q in out if q['stem']]


def to_question(q, source_ref='', chapter_map=None):
    chapter_map = chapter_map or {}
    name = q.get('chapter') or '未分类'
    return {
        'chapter_id': chapter_map.get(name),
        'qtype': q.get('qtype', 'single'),
        'stem': q['stem'],
        'options': q.get('options', []),
        'answer': normalize.normalize_answer(q.get('answer', '')),
        'analysis': q.get('analysis', ''),
        'source_type': 'docx',
        'source_ref': source_ref or os.path.basename(source_ref or ''),
        'confidence': 1.0,
        'review_status': 'approved',
        'note': q.get('note', ''),
        '_chapter_name': name,
    }
