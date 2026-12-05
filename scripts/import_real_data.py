"""把真实资料导入本地题库应用。

用法:
  python scripts/import_real_data.py            # 只读统计(dry-run)
  python scripts/import_real_data.py --commit   # 正式写入 data/quiz.db

资料目录通过环境变量 QUIZ_MATERIALS_DIR 指定,默认 path/to/your/materials
1-9 文件夹为小测截图(排除 all-8 / all-9);5 个 docx 中有 2 组完全相同的副本,自动跳过。
"""
import argparse
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from modules import config, conflict, db, import_docx, import_ocr_screenshots, normalize  # noqa: E402

BASE = os.environ.get('QUIZ_MATERIALS_DIR', 'path/to/your/materials')
DOCX_FILES = [
    '题库_主版.docx',
    '题库整理版_A.docx',
    '题库_副本.docx',
    '题库_简版_副本.docx',
    '题库_简版.docx',
]
SHOT_FOLDERS = ['1', '2', '3', '4', '5', '6', '7', '8', '9']


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def collect():
    docx_q, seen_hash = [], set()
    for name in DOCX_FILES:
        path = os.path.join(BASE, name)
        h = sha(path)
        if h in seen_hash:
            print('  跳过重复文件:', name)
            continue
        seen_hash.add(h)
        qs = import_docx.parse_docx(path)
        for q in qs:
            if not q.get('stem') or not q.get('options') or not q.get('answer'):
                continue
            q['source_type'] = 'docx'
            q['source_ref'] = name
            q['_chapter_name'] = q.get('chapter') or '未分类'
        docx_q.extend(qs)
        print('  解析 docx:', name, len(qs), '题')

    shot_q, shot_stats = [], []
    for folder in SHOT_FOLDERS:
        path = os.path.join(BASE, folder)
        qs, stats = import_ocr_screenshots.parse_folder(path)
        for q in qs:
            q['source_type'] = 'web'
            q['source_ref'] = q.get('source_ref', folder)
            q['_chapter_name'] = q.get('chapter') or folder
            q['confidence'] = 0.85
        shot_q.extend(qs)
        shot_stats.append((folder, len(qs), sum(1 for _n, n, err in stats if n == 0)))
        print('  识别截图:', folder, len(qs), '题,失败', sum(1 for _n, n, err in stats if n == 0))
    return docx_q, shot_q, shot_stats


def report(docx_q, shot_q):
    def fp(q):
        return normalize.stem_key(q['stem'], q['options'])

    groups = {}
    for q in docx_q + shot_q:
        groups.setdefault(fp(q), []).append(q)
    conflicts = 0
    for key, items in groups.items():
        answers = {normalize.normalize_answer(q['answer']) for q in items if q['answer']}
        if len(answers) > 1:
            conflicts += 1
    print('\n=== 统计 ===')
    print('docx 题数:', len(docx_q))
    print('截图题数:', len(shot_q))
    print('合计:', len(docx_q) + len(shot_q))
    print('唯一题指纹:', len(groups))
    print('答案冲突题数:', conflicts)
    print('重复出现的题:', sum(1 for v in groups.values() if len(v) > 1))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--commit', action='store_true')
    args = parser.parse_args()

    print('收集资料...')
    docx_q, shot_q, _ = collect()
    report(docx_q, shot_q)

    if not args.commit:
        print('\n[DRY RUN] 未写入数据库。加 --commit 正式导入。')
        return

    cfg = config.load_config()
    db.init_db(cfg)
    print('\n写入 docx 题库...')
    r1 = conflict.merge_imported(docx_q, cfg=cfg)
    print(' ', r1)
    print('写入小测截图题目...')
    r2 = conflict.merge_imported(shot_q, cfg=cfg)
    print(' ', r2)
    print('\n最终统计:', db.stats(cfg))


if __name__ == '__main__':
    main()
