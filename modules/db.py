"""SQLite 数据访问层。所有真实题库数据只写入本地 data/quiz.db。"""
import json
import os
import sqlite3
from datetime import datetime

from . import config as cfgmod
from . import normalize

SCHEMA = """
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    parent_id INTEGER,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chapter_id INTEGER,
    qtype TEXT NOT NULL DEFAULT 'single',
    stem TEXT NOT NULL,
    stem_norm TEXT,
    fingerprint TEXT,
    options_json TEXT,
    answer TEXT,
    analysis TEXT,
    source_type TEXT,
    source_ref TEXT,
    image_path TEXT,
    confidence REAL DEFAULT 1.0,
    review_status TEXT DEFAULT 'approved',
    note TEXT,
    created_at TEXT,
    updated_at TEXT,
    FOREIGN KEY(chapter_id) REFERENCES chapters(id)
);
CREATE INDEX IF NOT EXISTS idx_q_fingerprint ON questions(fingerprint);
CREATE INDEX IF NOT EXISTS idx_q_chapter ON questions(chapter_id);
CREATE INDEX IF NOT EXISTS idx_q_status ON questions(review_status);

CREATE TABLE IF NOT EXISTS conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL,
    question_id INTEGER,
    stem TEXT,
    options_json TEXT,
    source_a_type TEXT,
    source_a_answer TEXT,
    source_a_answer_text TEXT,
    source_a_options_json TEXT,
    source_a_ref TEXT,
    source_b_type TEXT,
    source_b_answer TEXT,
    source_b_answer_text TEXT,
    source_b_options_json TEXT,
    source_b_ref TEXT,
    status TEXT DEFAULT 'pending',
    chosen_answer TEXT,
    chosen_source TEXT,
    created_at TEXT,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS site_configs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    domain TEXT,
    config_json TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS detect_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT,
    site_name TEXT,
    detected_json TEXT,
    screenshot_path TEXT,
    dom_path TEXT,
    status TEXT DEFAULT 'pending',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS match_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT,
    result_json TEXT,
    matched INTEGER DEFAULT 0,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def now():
    return datetime.now().isoformat(timespec='seconds')


def connect(cfg=None):
    path = cfgmod.db_path(cfg)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


def init_db(cfg=None):
    conn = connect(cfg)
    try:
        conn.executescript(SCHEMA)
        # 兼容已有数据库:补齐后加的字段
        for table, columns in {
            'conflicts': {
                'source_a_answer_text': 'TEXT',
                'source_a_options_json': 'TEXT',
                'source_b_answer_text': 'TEXT',
                'source_b_options_json': 'TEXT',
            }
        }.items():
            existing = {r['name'] for r in conn.execute('PRAGMA table_info(%s)' % table)}
            for name, typ in columns.items():
                if name not in existing:
                    conn.execute('ALTER TABLE %s ADD COLUMN %s %s' % (table, name, typ))
        # 指纹规则改为「选项排序」后,对已有数据一次性重算
        if not conn.execute("SELECT 1 FROM schema_meta WHERE key='fingerprint_sorted_v2'").fetchone():
            for row in conn.execute('SELECT id, stem, options_json FROM questions').fetchall():
                fp = normalize.stem_key(row['stem'] or '', row['options_json'] or '[]')
                conn.execute('UPDATE questions SET fingerprint=? WHERE id=?', (fp, row['id']))
            for row in conn.execute('SELECT id, stem, options_json FROM conflicts').fetchall():
                fp = normalize.stem_key(row['stem'] or '', row['options_json'] or '[]')
                conn.execute('UPDATE conflicts SET fingerprint=? WHERE id=?', (fp, row['id']))
            conn.execute("INSERT INTO schema_meta(key, value) VALUES ('fingerprint_sorted_v2', '1')")
        conn.commit()
    finally:
        conn.close()


def _options(row):
    try:
        return json.loads(row['options_json'] or '[]')
    except Exception:
        return []


def row_to_question(row):
    if row is None:
        return None
    d = dict(row)
    d['options'] = _options(row)
    d.pop('options_json', None)
    return d


QUESTION_FIELDS = (
    'chapter_id', 'qtype', 'stem', 'stem_norm', 'fingerprint', 'options_json',
    'answer', 'analysis', 'source_type', 'source_ref', 'image_path',
    'confidence', 'review_status', 'note',
)


def prepare_question(data):
    """把外部传入的题目字典规整为数据库字段。"""
    stem = (data.get('stem') or '').strip()
    options = data.get('options') or []
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except Exception:
            options = [x.strip() for x in options.splitlines() if x.strip()]
    fingerprint = data.get('fingerprint') or normalize.stem_key(stem, options)
    return {
        'chapter_id': data.get('chapter_id') or None,
        'qtype': data.get('qtype') or 'single',
        'stem': stem,
        'stem_norm': normalize.normalize_text(stem),
        'fingerprint': fingerprint,
        'options_json': json.dumps(options, ensure_ascii=False),
        'answer': (data.get('answer') or '').strip(),
        'analysis': (data.get('analysis') or '').strip(),
        'source_type': data.get('source_type') or 'manual',
        'source_ref': data.get('source_ref') or '',
        'image_path': data.get('image_path') or '',
        'confidence': float(data.get('confidence', 1.0) or 1.0),
        'review_status': data.get('review_status') or 'approved',
        'note': data.get('note') or '',
    }


def list_questions(filters=None, cfg=None):
    filters = filters or {}
    clauses, params = [], []
    if filters.get('chapter_id'):
        clauses.append('q.chapter_id = ?')
        params.append(filters['chapter_id'])
    if filters.get('qtype'):
        clauses.append('q.qtype = ?')
        params.append(filters['qtype'])
    if filters.get('source_type'):
        clauses.append('q.source_type = ?')
        params.append(filters['source_type'])
    if filters.get('review_status'):
        clauses.append('q.review_status = ?')
        params.append(filters['review_status'])
    if filters.get('keyword'):
        kw = '%' + filters['keyword'].strip() + '%'
        clauses.append('(q.stem LIKE ? OR q.answer LIKE ? OR q.note LIKE ?)')
        params.extend([kw, kw, kw])
    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    sql = ('SELECT q.*, c.name AS chapter_name FROM questions q '
           'LEFT JOIN chapters c ON q.chapter_id = c.id' + where +
           ' ORDER BY c.sort_order, c.name, q.id')
    conn = connect(cfg)
    try:
        rows = conn.execute(sql, params).fetchall()
        return [row_to_question(r) for r in rows]
    finally:
        conn.close()


def get_question(qid, cfg=None):
    conn = connect(cfg)
    try:
        row = conn.execute(
            'SELECT q.*, c.name AS chapter_name FROM questions q '
            'LEFT JOIN chapters c ON q.chapter_id = c.id WHERE q.id = ?', (qid,)
        ).fetchone()
        return row_to_question(row)
    finally:
        conn.close()


def find_by_fingerprint(fp, cfg=None):
    conn = connect(cfg)
    try:
        row = conn.execute(
            'SELECT q.*, c.name AS chapter_name FROM questions q '
            'LEFT JOIN chapters c ON q.chapter_id = c.id WHERE q.fingerprint = ?', (fp,)
        ).fetchone()
        return row_to_question(row)
    finally:
        conn.close()


def create_question(data, cfg=None):
    p = prepare_question(data)
    cols = list(QUESTION_FIELDS) + ['created_at', 'updated_at']
    vals = [p[k] for k in QUESTION_FIELDS] + [now(), now()]
    conn = connect(cfg)
    try:
        cur = conn.execute(
            'INSERT INTO questions ({}) VALUES ({})'.format(','.join(cols), ','.join('?' * len(cols))),
            vals,
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def update_question(qid, data, cfg=None):
    patch = {}
    for k in QUESTION_FIELDS:
        if k in data:
            patch[k] = data[k]
    if 'options' in data:
        patch['options_json'] = json.dumps(data['options'], ensure_ascii=False)
    if 'stem' in patch:
        patch['stem_norm'] = normalize.normalize_text(patch['stem'])
        patch['fingerprint'] = normalize.stem_key(patch['stem'], data.get('options') or [])
    if not patch:
        return False
    patch['updated_at'] = now()
    conn = connect(cfg)
    try:
        conn.execute('UPDATE questions SET ' + ','.join(k + '=?' for k in patch) + ' WHERE id=?',
                     list(patch.values()) + [qid])
        conn.commit()
        return True
    finally:
        conn.close()


def delete_question(qid, cfg=None):
    conn = connect(cfg)
    try:
        conn.execute('DELETE FROM questions WHERE id=?', (qid,))
        conn.commit()
    finally:
        conn.close()


def list_chapters(cfg=None):
    conn = connect(cfg)
    try:
        rows = conn.execute(
            'SELECT c.*, (SELECT COUNT(*) FROM questions q WHERE q.chapter_id=c.id) AS qcount '
            'FROM chapters c ORDER BY c.sort_order, c.name'
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def ensure_chapter(name, cfg=None):
    name = (name or '未分类').strip() or '未分类'
    conn = connect(cfg)
    try:
        row = conn.execute('SELECT id FROM chapters WHERE name=?', (name,)).fetchone()
        if row:
            return row['id']
        cur = conn.execute('INSERT INTO chapters (name, sort_order) VALUES (?, ?)',
                           (name, conn.execute('SELECT COUNT(*) FROM chapters').fetchone()[0]))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def delete_chapter(cid, cfg=None):
    conn = connect(cfg)
    try:
        conn.execute('UPDATE questions SET chapter_id=NULL WHERE chapter_id=?', (cid,))
        conn.execute('DELETE FROM chapters WHERE id=?', (cid,))
        conn.commit()
    finally:
        conn.close()


def stats(cfg=None):
    conn = connect(cfg)
    try:
        def scalar(sql):
            return conn.execute(sql).fetchone()[0]
        return {
            'questions': scalar('SELECT COUNT(*) FROM questions'),
            'chapters': scalar('SELECT COUNT(*) FROM chapters'),
            'pending': scalar("SELECT COUNT(*) FROM questions WHERE review_status='pending'"),
            'conflicts': scalar("SELECT COUNT(*) FROM conflicts WHERE status='pending'"),
            'by_type': [dict(r) for r in conn.execute(
                'SELECT qtype, COUNT(*) AS n FROM questions GROUP BY qtype')],
            'by_source': [dict(r) for r in conn.execute(
                'SELECT source_type, COUNT(*) AS n FROM questions GROUP BY source_type')],
        }
    finally:
        conn.close()


def list_conflicts(status=None, cfg=None):
    conn = connect(cfg)
    try:
        sql = 'SELECT * FROM conflicts'
        params = []
        if status:
            sql += ' WHERE status=?'
            params.append(status)
        sql += ' ORDER BY id DESC'
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def create_conflict(data, cfg=None):
    keys = ('fingerprint', 'question_id', 'stem', 'options_json', 'source_a_type',
            'source_a_answer', 'source_a_answer_text', 'source_a_options_json', 'source_a_ref',
            'source_b_type', 'source_b_answer', 'source_b_answer_text', 'source_b_options_json',
            'source_b_ref')
    vals = [data.get(k) or '' for k in keys]
    conn = connect(cfg)
    try:
        conn.execute('INSERT INTO conflicts ({}, created_at) VALUES ({}, ?)'.format(
            ','.join(keys), ','.join('?' * len(keys))), vals + [now()])
        conn.commit()
    finally:
        conn.close()


def resolve_conflict(cid, chosen_answer, chosen_source, cfg=None):
    conn = connect(cfg)
    try:
        conn.execute("UPDATE conflicts SET status='resolved', chosen_answer=?, chosen_source=?, resolved_at=? WHERE id=?",
                     (chosen_answer, chosen_source, now(), cid))
        conn.commit()
    finally:
        conn.close()


def delete_conflict(cid, cfg=None):
    conn = connect(cfg)
    try:
        conn.execute('DELETE FROM conflicts WHERE id=?', (cid,))
        conn.commit()
    finally:
        conn.close()


def list_site_configs(cfg=None):
    conn = connect(cfg)
    try:
        return [dict(r) for r in conn.execute('SELECT * FROM site_configs ORDER BY name').fetchall()]
    finally:
        conn.close()


def get_site_config(cid=None, name=None, cfg=None):
    conn = connect(cfg)
    try:
        if cid:
            row = conn.execute('SELECT * FROM site_configs WHERE id=?', (cid,)).fetchone()
        else:
            row = conn.execute('SELECT * FROM site_configs WHERE name=?', (name,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d['config'] = json.loads(d.pop('config_json') or '{}')
        return d
    finally:
        conn.close()


def save_site_config(name, data, domain='', cfg=None):
    conn = connect(cfg)
    try:
        j = json.dumps(data, ensure_ascii=False, indent=2)
        row = conn.execute('SELECT id FROM site_configs WHERE name=?', (name,)).fetchone()
        if row:
            conn.execute('UPDATE site_configs SET domain=?, config_json=?, updated_at=? WHERE id=?',
                         (domain, j, now(), row['id']))
            sid = row['id']
        else:
            cur = conn.execute('INSERT INTO site_configs (name, domain, config_json, created_at, updated_at) VALUES (?,?,?,?,?)',
                               (name, domain, j, now(), now()))
            sid = cur.lastrowid
        conn.commit()
        return sid
    finally:
        conn.close()


def delete_site_config(sid, cfg=None):
    conn = connect(cfg)
    try:
        conn.execute('DELETE FROM site_configs WHERE id=?', (sid,))
        conn.commit()
    finally:
        conn.close()


def save_detect_session(data, cfg=None):
    keys = ('url', 'site_name', 'detected_json', 'screenshot_path', 'dom_path', 'status')
    vals = [data.get(k) or '' for k in keys]
    conn = connect(cfg)
    try:
        cur = conn.execute('INSERT INTO detect_sessions ({}, created_at) VALUES ({}, ?)'.format(
            ','.join(keys), ','.join('?' * len(keys))), vals + [now()])
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_detect_session(sid, cfg=None):
    conn = connect(cfg)
    try:
        row = conn.execute('SELECT * FROM detect_sessions WHERE id=?', (sid,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_detect_sessions(cfg=None):
    conn = connect(cfg)
    try:
        return [dict(r) for r in conn.execute(
            'SELECT id, url, site_name, status, created_at FROM detect_sessions ORDER BY id DESC LIMIT 30')]
    finally:
        conn.close()


def log_match(query, results, matched, cfg=None):
    conn = connect(cfg)
    try:
        conn.execute('INSERT INTO match_logs (query, result_json, matched, created_at) VALUES (?,?,?,?)',
                     (query[:500], json.dumps(results, ensure_ascii=False), 1 if matched else 0, now()))
        conn.commit()
    finally:
        conn.close()


def export_all(cfg=None):
    conn = connect(cfg)
    try:
        return {
            'version': 1,
            'exported_at': now(),
            'chapters': [dict(r) for r in conn.execute('SELECT * FROM chapters')],
            'questions': [row_to_question(r) for r in conn.execute(
                'SELECT q.*, c.name AS chapter_name FROM questions q LEFT JOIN chapters c ON q.chapter_id=c.id')],
            'site_configs': [dict(r) for r in conn.execute('SELECT * FROM site_configs')],
            'conflicts': [dict(r) for r in conn.execute('SELECT * FROM conflicts')],
        }
    finally:
        conn.close()


def import_all(data, cfg=None):
    """备份恢复:仅导入题目与章节,跳过重复指纹。"""
    added = 0
    for c in data.get('chapters', []):
        conn = connect(cfg)
        try:
            conn.execute('INSERT OR IGNORE INTO chapters (id, name, sort_order) VALUES (?,?,?)',
                         (c.get('id'), c.get('name'), c.get('sort_order', 0)))
            conn.commit()
        finally:
            conn.close()
    for q in data.get('questions', []):
        if find_by_fingerprint(normalize.stem_key(q.get('stem', ''), q.get('options', [])), cfg):
            continue
        create_question(q, cfg)
        added += 1
    return added
