"""端到端测试:示例数据 → 文本导入 → docx 冲突 → 裁决 → 匹配。

运行: python tests/e2e_test.py
"""
import atexit
import json
import os
import sys

from docx import Document

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CFG_PATH = os.path.join(ROOT, 'config.json')
original = open(CFG_PATH, encoding='utf-8').read() if os.path.exists(CFG_PATH) else None


def restore():
    if original is None:
        if os.path.exists(CFG_PATH):
            os.remove(CFG_PATH)
    else:
        with open(CFG_PATH, 'w', encoding='utf-8') as f:
            f.write(original)


atexit.register(restore)

cfg = json.loads(original) if original else json.loads(
    open(os.path.join(ROOT, 'config.example.json'), encoding='utf-8').read())
cfg['database'] = 'data/e2e_test.db'
with open(CFG_PATH, 'w', encoding='utf-8') as f:
    json.dump(cfg, f, ensure_ascii=False, indent=2)

DB_FILE = os.path.join(ROOT, 'data', 'e2e_test.db')
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)

from app import app  # noqa: E402
from modules import db, conflict, config as mconfig  # noqa: E402

client = app.test_client()

# 1. 准备初始题目(直接走数据层写入临时测试库;开源版无示例加载入口)
with open(os.path.join(ROOT, 'sample_data', 'sample_questions.json'), encoding='utf-8') as f:
    seed_items = json.load(f)
for it in seed_items:
    it['_chapter_name'] = it.get('chapter') or '未分类'
conflict.merge_imported(seed_items, cfg=mconfig.load_config())
assert db.stats()['questions'] == 6

# 2. 文本导入 -> 预览 -> 人工确认入库
resp = client.post('/import/text', data={
    'text': '第二章 追加章节\n1、追加的题目?\nA. 甲\nB. 乙\n答案:A\n'}, follow_redirects=False)
token = resp.headers['Location'].rsplit('/', 1)[-1]
resp = client.post('/import/commit/' + token, data={
    'selected': '0', 'chapter': '追加章节',
    'stem_0': '追加的题目?', 'opts_0': 'A. 甲\nB. 乙', 'answer_0': 'A',
}, follow_redirects=True)
assert '入库 1 题' in resp.data.decode('utf-8')
assert db.stats()['questions'] == 7

# 3. docx 导入同题但不同答案 -> 冲突登记
doc = Document()
doc.add_paragraph('第一章 示例章节')
doc.add_paragraph('1、下列哪一项不是 Python 的基本数据类型?')
doc.add_paragraph('A. int')
doc.add_paragraph('B. list')
doc.add_paragraph('C. for')
doc.add_paragraph('D. str')
doc.add_paragraph('答案:C')
docx_path = os.path.join(ROOT, 'data', 'uploads', 'e2e_tmp.docx')
os.makedirs(os.path.dirname(docx_path), exist_ok=True)
doc.save(docx_path)
with open(docx_path, 'rb') as f:
    resp = client.post('/import/docx', data={'file': (f, '题库.docx')}, follow_redirects=False)
token = resp.headers['Location'].rsplit('/', 1)[-1]
resp = client.post('/import/commit/' + token, data={
    'selected': '0', 'chapter': '第一章 示例章节',
    'stem_0': '下列哪一项不是 Python 的基本数据类型?',
    'opts_0': 'A. int\nB. list\nC. for\nD. str',
    'answer_0': 'B',
}, follow_redirects=True)
assert '冲突 1 题' in resp.data.decode('utf-8')
assert db.stats()['conflicts'] == 1

# 4. 裁决前正式答案未被覆盖
q = [q for q in db.list_questions() if q['stem'].startswith('下列哪一项不是 Python')][0]
assert q['answer'] == 'C', q['answer']

# 5. 裁决采用版本 B
conflict_id = db.list_conflicts('pending')[0]['id']
resp = client.post('/conflicts/%d/resolve' % conflict_id, data={'choice': 'b'},
                   follow_redirects=True)
assert '采用答案:B' in resp.data.decode('utf-8')
q = [q for q in db.list_questions() if q['stem'].startswith('下列哪一项不是 Python')][0]
assert q['answer'] == 'B'
assert db.stats()['conflicts'] == 0

# 6. 匹配成功与失败
resp = client.post('/match/text', data={
    'query': '下列哪一项不是 Python 的基本数据类型? A.int B.list C.for D.str'
}, follow_redirects=True)
body = resp.data.decode('utf-8')
assert '匹配成功' in body and '答案:' in body

resp = client.post('/match/text', data={'query': '不完全相关的量子场论题目是什么?'},
                   follow_redirects=True)
body = resp.data.decode('utf-8')
assert '匹配失败' in body and '未确认' in body

# 7. 开源版不提供备份导出路由
assert client.get('/backup').status_code == 404
assert client.get('/backup/export/json').status_code == 404

os.remove(docx_path)
print('PASS: 端到端流程全部通过(示例 → 导入 → 冲突 → 裁决 → 匹配)')
print('stats:', db.stats())
