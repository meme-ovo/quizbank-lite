"""列出待裁决冲突的简洁清单:python scripts/conflict_summary.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from modules import config, db  # noqa: E402

cfg = config.load_config()
rows = db.list_conflicts('pending', cfg)
print('待裁决冲突:', len(rows))
for i, c in enumerate(rows, 1):
    print('\n%d. %s' % (i, c['stem'][:90]))
    print('   A: %s  (%s · %s)' % (c['source_a_answer'], c['source_a_type'], c['source_a_ref']))
    print('   B: %s  (%s · %s)' % (c['source_b_answer'], c['source_b_type'], c['source_b_ref']))
print('\n裁决入口: http://127.0.0.1:5000/conflicts')
