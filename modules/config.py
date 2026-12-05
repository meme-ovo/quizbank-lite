"""本地配置加载:首次运行从 config.example.json 复制生成 config.json。"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, 'config.example.json')
LOCAL = os.path.join(ROOT, 'config.json')


def load_config():
    if not os.path.exists(LOCAL):
        with open(EXAMPLE, 'r', encoding='utf-8') as f:
            cfg = json.load(f)
        with open(LOCAL, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    with open(LOCAL, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_config(cfg):
    with open(LOCAL, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def abs_path(rel):
    if os.path.isabs(rel):
        return rel
    return os.path.join(ROOT, rel)


def db_path(cfg=None):
    cfg = cfg or load_config()
    return abs_path(cfg.get('database', 'data/quiz.db'))


def upload_dir(cfg=None):
    cfg = cfg or load_config()
    return abs_path(cfg.get('upload_folder', 'data/uploads'))
