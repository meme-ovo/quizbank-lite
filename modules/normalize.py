"""文本标准化与相似度计算。

面向中文题干设计:字符 n-gram + rapidfuzz(缺失时降级 difflib),
不依赖分词器,也不调用任何联网或生成式服务。
"""
import json
import math
import re
import unicodedata

try:
    from rapidfuzz import fuzz as _fuzz

    def ratio(a, b):
        return _fuzz.ratio(a or '', b or '') / 100.0

    def partial_ratio(a, b):
        return _fuzz.partial_ratio(a or '', b or '') / 100.0
except ImportError:
    from difflib import SequenceMatcher

    def ratio(a, b):
        return SequenceMatcher(None, a or '', b or '').ratio()

    def partial_ratio(a, b):
        return SequenceMatcher(None, a or '', b or '').ratio()


PUNCT_MAP = str.maketrans({
    '，': ',', '。': '.', '？': '?', '！': '!', '；': ';', '：': ':',
    '（': '(', '）': ')', '【': '[', '】': ']', '“': '"', '”': '"',
    '‘': "'", '’': "'", '、': ',', '．': '.', '　': ' ',
})
LEADING_QNUM = re.compile(r'^\s*(?:第\s*)?\d+\s*[.、．)）:：,，]\s*')
OPTION_PREFIX = re.compile(r'^\s*[(（]?([A-Za-z])\s*[)）.、．:：]\s*')
SPACE_RE = re.compile(r'\s+')


def normalize_text(text):
    """NFKC 归一 + 标点统一 + 去空白 + 去开头题号。用于比对,不用于展示。"""
    if not text:
        return ''
    s = unicodedata.normalize('NFKC', str(text)).translate(PUNCT_MAP)
    s = LEADING_QNUM.sub('', s)
    s = SPACE_RE.sub('', s)
    return s.lower()


def parse_option_line(line):
    """拆出 'A. xxx' 的 (字母, 内容);非选项行返回 (None, 原内容)。"""
    m = OPTION_PREFIX.match(line or '')
    if not m:
        return None, SPACE_RE.sub(' ', line or '').strip()
    return m.group(1).upper(), SPACE_RE.sub(' ', line[m.end():]).strip()


def normalize_options(options):
    """接收选项列表或 JSON 字符串,返回 [(字母, 标准化内容)]。"""
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except Exception:
            options = [x for x in re.split(r'[\n;；]', options) if x.strip()]
    out = []
    for item in options or []:
        if isinstance(item, dict):
            letter = item.get('key') or item.get('label')
            text = item.get('text') or item.get('value') or ''
        else:
            letter, text = parse_option_line(str(item))
        norm = normalize_text(text)
        if norm:
            out.append((str(letter or '').upper(), norm))
    return out


def normalize_answer(answer):
    """答案标准化:提取选项字母集合,'ABCD'/'A,B'/'A、B' 统一为 'ABCD'。"""
    if answer is None:
        return ''
    if isinstance(answer, (list, tuple, set)):
        letters = [str(x).strip().upper() for x in answer]
    else:
        s = unicodedata.normalize('NFKC', str(answer)).upper()
        if '正确' in s and ':' not in s and '：' not in s:
            s = s.replace('正确', '')
        letters = re.findall(r'[A-Z]', s)
    return ''.join(sorted(set(x for x in letters if len(x) == 1 and 'A' <= x <= 'Z')))


# 与题目无关的页面信息:姓名、学号、成绩、计时器等
NOISE_LINE_RE = re.compile(
    r'(?:姓名|考生姓名|学号|考号|准考证号|班级|年级|专业|学院|学校|手机号|电话号码)\s*[:：]'
    r'|(?:题量|满分|总分|得分|成绩|剩余时间|用时|答题时间|交卷时间|开始时间)\s*[:：]'
    r'|第\s*\d+\s*次作答'
    r'|^\s*\d{6,}\s*$'
    r'|^\s*[A-Za-z]\d{7,}\s*$'
)
QNUM_HEAD_RE = re.compile(r'^\s*\d+\s*(?:【|[.．、])')


def is_noise_line(line):
    """是否为与题目无关的信息行。"""
    return bool(NOISE_LINE_RE.search(str(line or '')))


def strip_noise_lines(text):
    """移除姓名/学号等非题目内容;若存在题号行,丢弃其之前的页眉信息。"""
    lines = [l.strip() for l in (text or '').splitlines()
             if l.strip() and not is_noise_line(l)]
    for i, line in enumerate(lines):
        if QNUM_HEAD_RE.match(line):
            lines = lines[i:]
            break
    return '\n'.join(lines)


def option_map(options):
    """返回 {字母: 原始选项文字}。接受列表、JSON 字符串或以分号分隔的文本。"""
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except Exception:
            options = [x for x in re.split(r'[\n;；]', options) if x.strip()]
    out = {}
    for item in options or []:
        if isinstance(item, dict):
            letter = str(item.get('key') or item.get('label') or '').strip().upper()
            text = str(item.get('text') or item.get('value') or '').strip()
        else:
            letter, text = parse_option_line(str(item))
            letter = (letter or '').upper()
        text = SPACE_RE.sub(' ', text or '').strip()
        if letter and text:
            out[letter] = text
    return out


def answer_text(answer, options):
    """答案字母 -> 对应选项文字。多选按字母序用 ' / ' 连接,用于展示。"""
    letters = normalize_answer(answer)
    mapping = option_map(options)
    parts = [mapping[l] for l in letters if l in mapping]
    return ' / '.join(parts)


def answer_text_key(answer, options):
    """答案文字的比对键:标准化后排序拼接。无法完整取到文字时返回空串。"""
    letters = normalize_answer(answer)
    mapping = option_map(options)
    if not letters or any(l not in mapping for l in letters):
        return ''
    return '|'.join(sorted(normalize_text(mapping[l]) for l in letters))


def stem_key(stem, options=None):
    """题目指纹:标准化题干 + 已排序选项内容。用于精确去重。"""
    parts = [normalize_text(stem)]
    if options:
        # 选项按内容排序:同一道题即使选项顺序不同也得到相同指纹
        parts.extend(sorted(t for _, t in normalize_options(options)))
    return '|'.join(parts)


def option_similarity(a, b):
    """选项集相似度:按内容贪心配对后取平均分,兼顾顺序无关。"""
    if not a or not b:
        return 0.0
    ta = [t for _, t in normalize_options(a)]
    tb = [t for _, t in normalize_options(b)]
    if not ta or not tb:
        return 0.0
    used = set()
    scores = []
    for x in ta:
        best, bi = 0.0, -1
        for i, y in enumerate(tb):
            if i in used:
                continue
            s = ratio(x, y)
            if s > best:
                best, bi = s, i
        if bi >= 0:
            used.add(bi)
        scores.append(best)
    return sum(scores) / len(scores)


def is_skewed_box(box):
    """判断 OCR 文本框是否为倾斜水印:正文接近水平,水印明显倾斜且更高。"""
    try:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        return h > 40 and h / max(w, 1.0) > 0.3
    except Exception:
        return False


def ngrams(text, n=3):
    s = normalize_text(text)
    if len(s) < n:
        return [s] if s else []
    return [s[i:i + n] for i in range(len(s) - n + 1)]


def combined_similarity(q1, q2, n=3):
    """综合相似度:题干占 0.7,选项占 0.3。"""
    s1, s2 = normalize_text(q1.get('stem', '')), normalize_text(q2.get('stem', ''))
    if not s1 or not s2:
        return 0.0
    title_score = 0.6 * ratio(s1, s2) + 0.4 * partial_ratio(s1, s2)
    opt_score = option_similarity(q1.get('options'), q2.get('options'))
    return round(0.7 * title_score + 0.3 * opt_score, 4)


def bm25_scores(query, corpus, n=3, k1=1.5, b=0.75):
    """字符 n-gram BM25。corpus 为文本列表,返回与之一一对应的分数列表。"""
    docs = [ngrams(d, n) for d in corpus]
    q = ngrams(query, n)
    if not q or not docs:
        return [0.0] * len(docs)
    N = len(docs)
    avgdl = sum(len(d) for d in docs) / N or 1.0
    df = {}
    for d in docs:
        for tok in set(d):
            df[tok] = df.get(tok, 0) + 1
    scores = []
    for d in docs:
        tf = {}
        for tok in d:
            tf[tok] = tf.get(tok, 0) + 1
        dl = len(d) or 1
        s = 0.0
        for tok in q:
            f = tf.get(tok, 0)
            if not f:
                continue
            idf = max(0.0, math.log(1.0 + (N - df[tok] + 0.5) / (df[tok] + 0.5)))
            s += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / avgdl))
        scores.append(s)
    return scores
