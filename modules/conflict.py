"""去重、双向补全与答案冲突裁决。

规则:
  - 同指纹同答案 -> 合并来源,不重复入库
  - 同指纹不同答案 -> 写入 conflicts 待裁决,不修改正式答案
  - 只有一方有 -> 直接补入题库
"""
import json

from . import db, normalize


def _answer(q):
    return normalize.normalize_answer(q.get('answer', ''))


def _same_answer(a, b):
    """按答案对应的【文字】判定是否一致,而不是只看字母。

    两个来源选项顺序可能不同:同一文字答案落在不同字母上不算冲突;
    反过来字母相同但选项文字不同,才是真正的冲突。选项缺失时回退到字母比较。
    """
    na, nb = _answer(a), _answer(b)
    if not na or not nb:
        return False
    ta = normalize.answer_text_key(na, a.get('options'))
    tb = normalize.answer_text_key(nb, b.get('options'))
    if ta and tb:
        return ta == tb
    return na == nb


def dedupe(questions):
    """批次内按指纹去重,保留信息更完整的一条。"""
    seen, out = {}, []
    for q in questions:
        fp = normalize.stem_key(q.get('stem', ''), q.get('options', []))
        if fp in seen:
            old = seen[fp]
            if len(q.get('options') or []) > len(old.get('options') or []):
                old['options'] = q['options']
            if q.get('answer') and not old.get('answer'):
                old['answer'] = q['answer']
            if q.get('analysis') and not old.get('analysis'):
                old['analysis'] = q['analysis']
            continue
        seen[fp] = dict(q)
        out.append(seen[fp])
    return out


def merge_imported(questions, default_chapter='未分类', cfg=None):
    """把导入的题目并入正式题库。questions 中可带 _chapter_name。"""
    result = {'added': 0, 'merged': 0, 'conflicts': 0, 'skipped': 0}
    chapter_map = {c['name']: c['id'] for c in db.list_chapters(cfg)}

    for q in dedupe(questions):
        stem = (q.get('stem') or '').strip()
        if not stem:
            result['skipped'] += 1
            continue
        name = q.get('_chapter_name') or default_chapter
        if name not in chapter_map:
            chapter_map[name] = db.ensure_chapter(name, cfg)
        q = dict(q)
        q['chapter_id'] = q.get('chapter_id') or chapter_map[name]
        q.pop('_chapter_name', None)

        fp = normalize.stem_key(stem, q.get('options', []))
        existing = db.find_by_fingerprint(fp, cfg)
        if not existing:
            db.create_question(q, cfg)
            result['added'] += 1
            continue

        if _same_answer(existing, q):
            patch = {}
            for key in ('analysis', 'note', 'source_ref', 'image_path'):
                if q.get(key) and not existing.get(key):
                    patch[key] = q[key]
            src = ' + '.join(x for x in (existing.get('source_ref'), q.get('source_ref')) if x)
            if src and src != existing.get('source_ref'):
                patch['source_ref'] = src[:300]
            if patch:
                db.update_question(existing['id'], patch, cfg)
            result['merged'] += 1
            continue

        # 答案冲突:保留原答案,登记待裁决
        pend = db.list_conflicts(status='pending', cfg=cfg)
        if any(c.get('fingerprint') == fp for c in pend):
            result['skipped'] += 1
            continue
        a_opts = json.dumps(existing.get('options') or [], ensure_ascii=False)
        b_opts = json.dumps(q.get('options', []), ensure_ascii=False)
        a_ans = existing.get('answer', '')
        b_ans = q.get('answer', '')
        db.create_conflict({
            'fingerprint': fp,
            'question_id': existing['id'],
            'stem': stem,
            'options_json': b_opts,
            'source_a_type': existing.get('source_type', ''),
            'source_a_answer': a_ans,
            'source_a_answer_text': normalize.answer_text(a_ans, a_opts),
            'source_a_options_json': a_opts,
            'source_a_ref': existing.get('source_ref', ''),
            'source_b_type': q.get('source_type', ''),
            'source_b_answer': b_ans,
            'source_b_answer_text': normalize.answer_text(b_ans, q.get('options', [])),
            'source_b_options_json': b_opts,
            'source_b_ref': q.get('source_ref', ''),
        }, cfg)
        result['conflicts'] += 1
    return result


def compare_sources(source_a, source_b, cfg=None):
    """双向对比两组题目(如小测 vs docx),返回补全与冲突报告。不写库。"""
    def index(items):
        return {normalize.stem_key(q.get('stem', ''), q.get('options', [])): q for q in items}

    ia, ib = index(source_a), index(source_b)
    only_a = [ia[k] for k in ia if k not in ib]
    only_b = [ib[k] for k in ib if k not in ia]
    conflicts = []
    for k in ia:
        if k in ib and not _same_answer(ia[k], ib[k]):
            conflicts.append({'stem': ia[k]['stem'], 'a': ia[k], 'b': ib[k]})
    return {'only_a': only_a, 'only_b': only_b, 'conflicts': conflicts,
            'total_a': len(ia), 'total_b': len(ib)}


def resolve(cid, choice, custom_answer='', cfg=None):
    """裁决冲突。choice: 'a' | 'b' | 'custom'。"""
    rows = {c['id']: c for c in db.list_conflicts(cfg=cfg)}
    c = rows.get(int(cid))
    if not c:
        raise ValueError('冲突记录不存在')
    if choice == 'a':
        answer, source = c['source_a_answer'], c['source_a_type']
    elif choice == 'b':
        answer, source = c['source_b_answer'], c['source_b_type']
    else:
        answer, source = normalize.normalize_answer(custom_answer), '人工裁决'
        if not answer and (custom_answer or '').strip():
            # 自定义输入支持直接填答案文字,按文字反查选项字母
            target = normalize.normalize_text(custom_answer)
            options = json.loads(c.get('options_json') or '[]')
            letters = ''.join(letter for letter, text in normalize.normalize_options(options)
                              if text == target or (target and target in text))
            answer = normalize.normalize_answer(letters)
    if not answer:
        raise ValueError('答案不能为空')
    db.resolve_conflict(int(cid), answer, source, cfg)
    if c.get('question_id'):
        db.update_question(c['question_id'], {'answer': answer, 'review_status': 'approved'}, cfg)
    else:
        db.create_question({
            'stem': c['stem'],
            'options': json.loads(c['options_json'] or '[]'),
            'answer': answer,
            'source_type': 'manual',
            'source_ref': '冲突裁决',
            'note': '由冲突裁决生成',
        }, cfg)
    return answer
