"""把所有题目归入九讲章节。

用法:
  python scripts/regroup_chapters.py            # 只读分析
  python scripts/regroup_chapters.py --commit   # 正式归类并删除多余章节

归类优先级:
  1. 当前章节名含「第X讲」-> 对应讲
  2. 来源为截图文件夹 1-9 -> 对应讲
  3. 题干 BM25 + 相似度匹配已归类题 -> 取最相似讲次
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from modules import config, db, normalize  # noqa: E402

CHAPTERS = ['第{}讲章节测验'.format(x) for x in '一二三四五六七八九']
CN2NUM = dict(zip('一二三四五六七八九', range(1, 10)))
TITLE_RE = re.compile(r'第\s*([一二三四五六七八九十\d]+)\s*讲')
SHOT_RE = re.compile(r'^(?:[1-9])/')


def lecture_from_name(name):
    m = TITLE_RE.search(name or '')
    if not m:
        return None
    token = m.group(1)
    return CN2NUM.get(token) or (int(token) if token.isdigit() and 1 <= int(token) <= 9 else None)


def lecture_from_source(ref):
    if ref and SHOT_RE.match(ref):
        n = int(ref.split('/')[0])
        if 1 <= n <= 9:
            return n
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--commit', action='store_true')
    args = parser.parse_args()

    cfg = config.load_config()
    questions = db.list_questions(cfg)
    plan = {}
    seeded = []

    for q in questions:
        n = lecture_from_name(q.get('chapter_name')) or lecture_from_source(q.get('source_ref'))
        if n:
            plan[q['id']] = (n, 'direct')
            seeded.append(q)

    print('可直接归类:', len(seeded), '/', len(questions))
    print('直接归类分布:', {CHAPTERS[n - 1]: sum(1 for v in plan.values() if v[0] == n) for n in range(1, 10)})

    corpus = [s['stem'] for s in seeded]
    remaining = [q for q in questions if q['id'] not in plan]
    buckets = {n: [] for n in range(1, 10)}
    ambiguous = []
    for q in seeded:
        buckets[plan[q['id']][0]].append(q)

    scores_all = []
    for q in remaining:
        bm = normalize.bm25_scores(q['stem'], corpus, n=3)
        top = sorted(range(len(bm)), key=lambda i: -bm[i])[:12]
        best = None
        for i in top:
            sim = normalize.ratio(normalize.normalize_text(q['stem']),
                                  normalize.normalize_text(corpus[i]))
            if best is None or sim > best[0]:
                best = (sim, seeded[i])
        sim, ref_q = best
        n = plan[ref_q['id']][0]
        plan[q['id']] = (n, round(sim, 3))
        scores_all.append(sim)
        if sim < 0.45:
            ambiguous.append((q['id'], q['stem'][:60], n, sim))

    print('相似度归类:', len(remaining), '题')
    if scores_all:
        print('  平均相似度:', round(sum(scores_all) / len(scores_all), 3),
              '| 最低:', round(min(scores_all), 3),
              '| <0.45:', len(ambiguous))
    print('归类后分布:', {CHAPTERS[n - 1]: sum(1 for v in plan.values() if v[0] == n) for n in range(1, 10)})
    if ambiguous:
        print('\n低置信度样例(前10):')
        for item in ambiguous[:10]:
            print('  ', item)

    if not args.commit:
        print('\n[DRY RUN] 未修改数据库。')
        return

    id_to_name = {c['id']: c['name'] for c in db.list_chapters(cfg)}
    for name in CHAPTERS:
        db.ensure_chapter(name, cfg)
    chapter_ids = {c['name']: c['id'] for c in db.list_chapters(cfg)}

    for q in questions:
        n, _src = plan[q['id']]
        target = chapter_ids[CHAPTERS[n - 1]]
        if q.get('chapter_id') != target:
            db.update_question(q['id'], {'chapter_id': target}, cfg)

    used = {chapter_ids[name] for name in CHAPTERS}
    removed = 0
    for cid, cname in id_to_name.items():
        if cid not in used:
            db.delete_chapter(cid, cfg)
            removed += 1

    print('\n已归类:', len(plan), '题 | 删除多余章节:', removed)
    print('最终统计:', db.stats(cfg))


if __name__ == '__main__':
    main()
