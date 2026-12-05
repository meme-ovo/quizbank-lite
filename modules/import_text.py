"""文本粘贴导入:把自由格式的题目文本解析成结构化题目。

支持格式:
  1、题干内容?
  A. 选项一
  B. 选项二
  答案:A
  解析:xxxx
"""
import re

from . import normalize

QNUM_RE = re.compile(r'^\s*(?:第\s*)?(\d+)\s*[.、．)）:：]\s*(.*)$')
OPT_RE = re.compile(r'^\s*[(（]?([A-Za-z])\s*[)）.、．:：]\s*(.*)$')
ANS_RE = re.compile(r'^\s*(?:正确答案|答案|answer)\s*[:：]?\s*(.*)$', re.I)
ANA_RE = re.compile(r'^\s*(?:答案解析|解析|分析|explanation)\s*[:：]?\s*(.*)$', re.I)
CHAPTER_RE = re.compile(r'^\s*(?:#{1,3}\s*)?(第\s*[一二三四五六七八九十百\d]+\s*[章节篇]\s*.{0,40})$')
QTYPE_RE = re.compile(r'[\[【(（]?(多选题|单选|多选|不定项)[ \]】)）]?')


def _flush(cur, chapter, out):
    if not cur or not cur['stem']:
        return
    if cur['options']:
        cur['qtype'] = 'multi' if len(normalize.normalize_answer(cur['answer'])) > 1 else (
            'multi' if QTYPE_RE.search(cur['stem']) and '多选' in QTYPE_RE.search(cur['stem']).group(1) else 'single')
    else:
        cur['qtype'] = 'single'
    m = QTYPE_RE.search(cur['stem'])
    if m:
        cur['stem'] = QTYPE_RE.sub('', cur['stem']).strip()
        if '多选' in m.group(1):
            cur['qtype'] = 'multi'
    cur['chapter'] = chapter
    out.append(cur)


def parse_text(text):
    """返回题目字典列表。"""
    out, cur, chapter = [], None, ''
    for raw in (text or '').splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        cm = CHAPTER_RE.match(line)
        if cm:
            _flush(cur, chapter, out)
            cur = None
            chapter = cm.group(1).strip()
            continue
        qm = QNUM_RE.match(line)
        if qm:
            _flush(cur, chapter, out)
            cur = {'number': int(qm.group(1)), 'stem': qm.group(2).strip(),
                   'options': [], 'answer': '', 'analysis': '', 'qtype': 'single',
                   'chapter': chapter, 'note': ''}
            continue
        om = OPT_RE.match(line)
        if om and cur:
            cur['options'].append('{}. {}'.format(om.group(1).upper(), om.group(2).strip()))
            continue
        am = ANS_RE.match(line)
        if am and cur:
            cur['answer'] = am.group(1).strip()
            continue
        nm = ANA_RE.match(line)
        if nm and cur:
            cur['analysis'] = nm.group(1).strip()
            continue
        if cur:
            if not cur['options']:
                cur['stem'] += (' ' if cur['stem'] else '') + line.strip()
            else:
                cur['analysis'] += (' ' if cur['analysis'] else '') + line.strip()
    _flush(cur, chapter, out)
    return [q for q in out if q['stem']]


def to_question(q, source_ref='', chapter_map=None):
    """解析结果 -> 入库题目。chapter_map 为 {章节名: chapter_id}。"""
    chapter_map = chapter_map or {}
    name = q.get('chapter') or '未分类'
    return {
        'chapter_id': chapter_map.get(name),
        'qtype': q.get('qtype', 'single'),
        'stem': q['stem'],
        'options': q.get('options', []),
        'answer': normalize.normalize_answer(q.get('answer', '')),
        'analysis': q.get('analysis', ''),
        'source_type': 'text',
        'source_ref': source_ref or '粘贴文本',
        'confidence': 1.0,
        'review_status': 'approved',
        'note': q.get('note', ''),
        '_chapter_name': name,
    }
