"""期末考试匹配:字符 n-gram BM25 粗排 + 题干/选项相似度精排。

只在本地题库中检索;低于阈值明确返回"匹配失败",并标记最接近候选为未确认。
不联网、不调用生成式模型、不编造答案。
"""
import re

from . import config, db, normalize

INLINE_OPT = re.compile(r'(?:^|\s)([A-Za-z])\s*[.、．)）:：]\s*')


def answer_text(answer, options):
    """把答案字母还原为选项文字,如 'AB' -> 'A. xxx;B. xxx'。"""
    letters = normalize.normalize_answer(answer)
    if not letters:
        return ''
    mapping = {}
    for opt in options or []:
        if isinstance(opt, dict):
            key = opt.get('key') or opt.get('label')
            text = opt.get('text') or opt.get('value') or ''
        else:
            key, text = normalize.parse_option_line(str(opt))
        if key:
            mapping[str(key).upper()] = text
    parts = ['{}. {}'.format(ch, mapping[ch]).strip() if ch in mapping else ch
             for ch in letters]
    return ' ； '.join(parts)


def parse_query(text):
    """从粘贴内容中拆出题干与选项,支持多行和单行内联两种写法。"""
    lines = [l.strip() for l in (text or '').splitlines() if l.strip()]
    stem_lines, opts = [], []
    for line in lines:
        if normalize.OPTION_PREFIX.match(line):
            opts.append(line)
        elif not opts:
            stem_lines.append(line)
        else:
            opts.append(line)
    if opts:
        return ' '.join(stem_lines), opts
    matches = list(INLINE_OPT.finditer(text or ''))
    if len(matches) >= 2:
        stem = text[:matches[0].start()].strip()
        options = [text[matches[i].start():matches[i + 1].start()].strip()
                   for i in range(len(matches) - 1)]
        options.append(text[matches[-1].start():].strip())
        return stem, options
    return text or '', []


def _eligible(cfg=None):
    qs = db.list_questions(cfg=cfg)
    return [q for q in qs if q.get('review_status') != 'rejected']


def match(query_text, cfg=None):
    """返回匹配结果字典。"""
    cfg = cfg or config.load_config()
    mcfg = cfg.get('match', {})
    top_n = int(mcfg.get('top_n', 5))
    threshold = float(mcfg.get('title_threshold', 0.62))
    n = int(mcfg.get('ngram_size', 3))

    # 只保留题目相关内容:姓名、学号、成绩等不参与匹配
    query = normalize.strip_noise_lines(query_text).strip()
    if not query:
        return {'matched': False, 'message': '请输入题目内容', 'candidates': [], 'query': ''}

    pool = _eligible(cfg)
    if not pool:
        return {'matched': False, 'message': '题库为空,请先导入题目', 'candidates': [], 'query': query}

    q_stem, q_opts = parse_query(query)
    corpus = [(q.get('stem') or '') + ' ' + ' '.join(
        x if isinstance(x, str) else str(x) for x in (q.get('options') or [])) for q in pool]
    bm = normalize.bm25_scores(query, corpus, n=n)
    max_bm = max(bm) or 1.0

    scored = []
    for q, b in zip(pool, bm):
        sim = normalize.combined_similarity({'stem': q_stem, 'options': q_opts}, q, n=n)
        total = round(0.55 * sim + 0.45 * (b / max_bm), 4)
        scored.append({
            'id': q['id'], 'stem': q['stem'], 'options': q.get('options', []),
            'answer': q.get('answer', ''),
            'answer_text': answer_text(q.get('answer', ''), q.get('options', [])),
            'analysis': q.get('analysis', ''),
            'chapter': q.get('chapter_name') or '未分类', 'qtype': q.get('qtype', 'single'),
            'source_type': q.get('source_type', ''), 'source_ref': q.get('source_ref', ''),
            'similarity': sim, 'bm25': round(b / max_bm, 4), 'score': total,
            'confirmed': False,
        })
    scored.sort(key=lambda x: (-x['score'], -x['similarity']))
    candidates = scored[:top_n]
    if not candidates:
        return {'matched': False, 'message': '匹配失败:题库中没有可比对的题目', 'candidates': [], 'query': query}

    best = candidates[0]
    if best['similarity'] >= threshold:
        best['confirmed'] = True
        return {
            'matched': True,
            'message': '匹配成功(相似度 {:.0%})'.format(best['similarity']),
            'best': best, 'candidates': candidates, 'query': query,
        }
    return {
        'matched': False,
        'message': '匹配失败:题库中没有足够相似的题目。以下候选均未确认,请勿作为答案使用。',
        'best': None, 'candidates': candidates, 'query': query,
    }
