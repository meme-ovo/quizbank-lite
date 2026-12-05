"""补充导入文件夹 2-9 的小测截图(修复题号格式后)。

运行: python -u scripts/import_shots_remaining.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from modules import config, conflict, db, import_ocr_screenshots  # noqa: E402

BASE = os.environ.get('QUIZ_MATERIALS_DIR', 'path/to/your/materials')
FOLDERS = ['2', '3', '4', '5', '6', '7', '8', '9']

all_q = []
for folder in FOLDERS:
    qs, stats = import_ocr_screenshots.parse_folder(os.path.join(BASE, folder))
    for q in qs:
        q['source_type'] = 'web'
        q['source_ref'] = q.get('source_ref', folder)
        q['_chapter_name'] = q.get('chapter') or folder
        q['confidence'] = 0.85
    all_q.extend(qs)
    print(folder, len(qs), '题', flush=True)

cfg = config.load_config()
result = conflict.merge_imported(all_q, cfg=cfg)
print('导入结果:', result, flush=True)
print('最终统计:', db.stats(cfg), flush=True)
