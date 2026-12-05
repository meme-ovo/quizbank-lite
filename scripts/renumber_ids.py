"""把 questions 表的 id 按当前顺序重排为 1..N 连续编号。

背景:早期删除噪声题/示例题留下跳号(如 140/152/317),导致最大 id 大于实际题数。
本脚本:
  1. 按现有 id 升序遍历题目,映射到 1..N;
  2. 同步更新 conflicts.question_id 的引用;
  3. 重建 questions 表并重置 sqlite_sequence,保证后续新增题从 N+1 开始。

用法:
  python scripts/renumber_ids.py            # 只读预演
  python scripts/renumber_ids.py --commit   # 实际执行
"""
import os
import sys

# 以当前工作目录为项目根,脚本才能在任意版本(闭源/开源)下正确运行
ROOT = os.getcwd()
sys.path.insert(0, ROOT)

import argparse  # noqa: E402

from modules import config, db  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--commit', action='store_true', help='实际写入,默认只读预演')
    args = ap.parse_args()

    cfg = config.load_config()
    conn = db.connect(cfg)
    try:
        conn.execute('PRAGMA foreign_keys=OFF')
        rows = conn.execute('SELECT * FROM questions ORDER BY id').fetchall()
        old_ids = [r['id'] for r in rows]
        mapping = {old: i + 1 for i, old in enumerate(old_ids)}
        gaps = [i for i in range(1, max(old_ids) + 1) if i not in set(old_ids)] if old_ids else []

        print('题目数:', len(rows))
        print('当前 id 范围:', (min(old_ids), max(old_ids)) if old_ids else '空')
        print('跳号数量:', len(gaps), '示例:', gaps[:10])
        print('重编号示例:', [(o, mapping[o]) for o in old_ids[:5]],
              '...', [(o, mapping[o]) for o in old_ids[-5:]])

        conflicts = conn.execute(
            'SELECT id, question_id FROM conflicts WHERE question_id IS NOT NULL').fetchall()
        affected = [(c['id'], c['question_id'], mapping.get(c['question_id']))
                    for c in conflicts
                    if c['question_id'] in mapping and mapping[c['question_id']] != c['question_id']]
        print('需同步更新的冲突引用:', affected)

        if not args.commit:
            print('[预演] 未写入。加 --commit 实际执行。')
            return

        cols = [r[1] for r in conn.execute('PRAGMA table_info(questions)')]
        col_sql = ', '.join('"%s"' % c for c in cols)
        create_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='questions'").fetchone()[0]

        # 用临时表承载重编号后的数据
        conn.execute('DROP TABLE IF EXISTS questions_tmp')
        conn.execute(create_sql.replace('CREATE TABLE questions', 'CREATE TABLE questions_tmp', 1))
        tmp_cols = [r[1] for r in conn.execute('PRAGMA table_info(questions_tmp)')]
        tmp_sql = ', '.join('"%s"' % c for c in tmp_cols)
        for r in rows:
            data = dict(r)
            data['id'] = mapping[r['id']]
            conn.execute(
                'INSERT INTO questions_tmp (%s) VALUES (%s)' % (
                    tmp_sql, ', '.join('?' for _ in tmp_cols)),
                [data[c] for c in tmp_cols])

        conn.execute('DROP TABLE questions')
        conn.execute('ALTER TABLE questions_tmp RENAME TO questions')

        # 同步冲突引用
        for cid, old_qid, new_qid in affected:
            conn.execute('UPDATE conflicts SET question_id=? WHERE id=?', (new_qid, cid))

        # 重置自增序列,使下一条新增题目从 N+1 开始
        conn.execute("DELETE FROM sqlite_sequence WHERE name='questions'")
        if rows:
            conn.execute('INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)',
                         ('questions', len(rows)))
        conn.commit()

        check = [r[0] for r in conn.execute('SELECT id FROM questions ORDER BY id')]
        print('执行后 id 连续:', check == list(range(1, len(rows) + 1)))
        print('执行后 id 范围:', (min(check), max(check)))
        print('完成。')
    finally:
        conn.close()


if __name__ == '__main__':
    main()
