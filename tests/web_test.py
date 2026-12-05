"""Web 路由冒烟测试:python tests/web_test.py"""
import atexit
import json
import os
import sys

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
cfg['database'] = 'data/web_test.db'
with open(CFG_PATH, 'w', encoding='utf-8') as f:
    json.dump(cfg, f, ensure_ascii=False, indent=2)

DB_FILE = os.path.join(ROOT, 'data', 'web_test.db')
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)

from app import app  # noqa: E402

client = app.test_client()
pages = ['/', '/questions', '/question/new', '/chapters', '/import',
         '/web-detect', '/web-detect/configs', '/conflicts', '/match']
for path in pages:
    resp = client.get(path)
    assert resp.status_code == 200, (path, resp.status_code)

resp = client.post('/import/text',
                   data={'text': '第一章 测试\n1、测试题?\nA. 甲\nB. 乙\n答案:B\n'},
                   follow_redirects=True)
assert resp.status_code == 200 and '确认入库' in resp.data.decode('utf-8')

from modules import config as mconfig, db as mdb  # noqa: E402

mdb.create_question({'stem': '测试题?', 'options': ['A. 甲', 'B. 乙'],
                     'answer': 'B', 'source_type': 'text'}, mconfig.load_config())

resp = client.post('/match/text', data={'query': '完全不相关的量子力学题目'},
                   follow_redirects=True)
assert resp.status_code == 200 and '匹配失败' in resp.data.decode('utf-8')

# 开源版不提供备份页与导出路由(应 404)
for path in ('/backup', '/backup/export/json'):
    assert client.get(path).status_code == 404, (path, client.get(path).status_code)

print('PASS: 全部页面可访问 / 文本导入预览 / 匹配失败提示 / 无备份页')
