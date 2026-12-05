"""核心逻辑冒烟测试:使用独立测试数据库,不影响真实题库。

运行: python tests/smoke_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from modules import config, conflict, db, import_text, match  # noqa: E402

CFG = dict(config.load_config())
CFG['database'] = 'data/smoke_test.db'
DB_FILE = config.abs_path(CFG['database'])
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)
db.init_db(CFG)

Q = {
    'stem': '示例题的核心不包括?',
    'options': ['A. int', 'B. list', 'C. for', 'D. str'],
    'answer': 'B',
    'source_type': 'web',
    'source_ref': '测试网页',
    '_chapter_name': '第一章 概述',
}

r1 = conflict.merge_imported([Q], cfg=CFG)
assert r1['added'] == 1, r1
r2 = conflict.merge_imported([dict(Q, source_type='text', source_ref='粘贴文本')], cfg=CFG)
assert r2['merged'] == 1, r2
# 选项顺序不同、答案文字相同(list),只是字母从 B 变成 C —— 不算冲突
r2b = conflict.merge_imported([dict(
    Q, answer='C',
    options=['A. int', 'B. for', 'C. list', 'D. str'],
    source_type='docx', source_ref='选项重排版.docx')], cfg=CFG)
assert r2b['merged'] == 1, r2b
assert len(db.list_conflicts('pending', CFG)) == 0
# 字母相同(B)但答案文字不同 —— 才是真冲突
r3 = conflict.merge_imported([dict(
    Q, answer='C', source_type='docx', source_ref='题库.docx')], cfg=CFG)
assert r3['conflicts'] == 1, r3
crow = db.list_conflicts('pending', CFG)[0]
assert crow['source_a_answer_text'] == 'list', crow
assert crow['source_b_answer_text'] == 'for', crow
assert len(db.list_conflicts('pending', CFG)) == 1

hit = match.match('示例题的核心不包括? A.int B.list C.for D.str', CFG)
assert hit['matched'], hit
assert hit['best']['answer'] == 'B'

miss = match.match('量子力学中薛定谔方程的本征值如何求解?', CFG)
assert not miss['matched'], miss

parsed = import_text.parse_text('1、测试题?\nA. 甲\nB. 乙\n答案:A\n')
assert len(parsed) == 1 and parsed[0]['answer'] == 'A', parsed

cid = db.list_conflicts('pending', CFG)[0]['id']
conflict.resolve(cid, 'b', cfg=CFG)
qid = db.get_question(1, CFG)['id']
assert db.get_question(qid, CFG)['answer'] == 'C'

print('PASS: 导入去重 / 来源合并 / 按答案文字判冲突 / 裁决 / 匹配成功 / 匹配失败 / 文本解析')
print('stats:', db.stats(CFG))
