"""QuizBank Lite - 轻量本地应用。

本地运行: python app.py  然后浏览器打开 http://127.0.0.1:5000
"""
import json
import os
import uuid

from flask import (Flask, abort, flash, redirect, render_template, request,
                   send_file, session, url_for)
from werkzeug.utils import secure_filename

from modules import (config, conflict, db, import_docx, import_image_ocr,
                     import_text, import_web_quiz, match, normalize)

ROOT = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)
CFG = config.load_config()
app.secret_key = CFG.get('secret_key', 'local-dev-key')
db.init_db(CFG)


def pending_save(items):
    token = uuid.uuid4().hex[:10]
    folder = config.upload_dir(CFG)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'pending_' + token + '.json'), 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    return token


def pending_load(token):
    if not token:
        return None
    path = os.path.join(config.upload_dir(CFG), 'pending_' + secure_filename(token) + '.json')
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def chapter_map():
    return {c['name']: c['id'] for c in db.list_chapters(CFG)}


@app.template_filter('brief')
def brief(value, n=70):
    s = str(value or '')
    return s if len(s) <= n else s[:n] + '…'


@app.template_filter('basename')
def basename_filter(value):
    return os.path.basename(str(value or '')).replace('\\', '/')


def _parse_options(value):
    try:
        data = json.loads(value or '[]')
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _option_views(value, answer):
    letters = normalize.normalize_answer(answer)
    out = []
    for item in _parse_options(value):
        if isinstance(item, dict):
            letter = str(item.get('key') or item.get('label') or '').upper()
            text = str(item.get('text') or item.get('value') or '')
        else:
            letter, text = normalize.parse_option_line(str(item))
            letter = (letter or '').upper()
        out.append({'letter': letter, 'text': text, 'selected': letter in letters})
    return out


def _conflict_view(c):
    """给冲突裁决页补充答案文字、选项高亮和文字对比结论。"""
    c = dict(c)
    a_opts = c.get('source_a_options_json') or '[]'
    b_opts = c.get('source_b_options_json') or c.get('options_json') or '[]'
    c['a_options'] = _option_views(a_opts, c.get('source_a_answer'))
    c['b_options'] = _option_views(b_opts, c.get('source_b_answer'))
    c['source_a_answer_text'] = c.get('source_a_answer_text') or normalize.answer_text(
        c.get('source_a_answer', ''), a_opts)
    c['source_b_answer_text'] = c.get('source_b_answer_text') or normalize.answer_text(
        c.get('source_b_answer', ''), b_opts)
    ta = normalize.answer_text_key(c.get('source_a_answer', ''), a_opts)
    tb = normalize.answer_text_key(c.get('source_b_answer', ''), b_opts)
    c['text_comparable'] = bool(ta and tb)
    c['text_same'] = bool(ta and tb and ta == tb)
    chosen = c.get('chosen_answer') or ''
    c['chosen_text'] = normalize.answer_text(chosen, b_opts) or normalize.answer_text(chosen, a_opts)
    return c


@app.route('/upload/<path:name>')
def uploaded_file(name):
    path = os.path.join(config.upload_dir(CFG), secure_filename(os.path.basename(name)))
    if not os.path.isfile(path):
        abort(404)
    return send_file(path)


@app.context_processor
def inject_common():
    return {'stats': db.stats(CFG), 'all_chapters': db.list_chapters(CFG)}


# ---------- 首页 ----------
@app.route('/')
def index():
    return render_template('index.html', recent=db.list_questions(cfg=CFG)[-8:][::-1])


# ---------- 题库管理 ----------
@app.route('/questions')
def questions():
    keys = ('chapter_id', 'qtype', 'source_type', 'review_status', 'keyword')
    filters = {k: request.args[k] for k in keys if request.args.get(k)}
    return render_template('questions.html', questions=db.list_questions(filters, CFG),
                           filters=filters)


@app.route('/question/new', methods=['GET', 'POST'])
def question_new():
    if request.method == 'POST':
        data = request.form.to_dict()
        data['options'] = [x.strip() for x in request.form.getlist('options') if x.strip()]
        db.create_question(data, CFG)
        flash('题目已添加')
        return redirect(url_for('questions'))
    return render_template('question_form.html', q=None)


@app.route('/question/<int:qid>')
def question_detail(qid):
    q = db.get_question(qid, CFG)
    if not q:
        abort(404)
    return render_template('question_detail.html', q=q)


@app.route('/question/<int:qid>/edit', methods=['GET', 'POST'])
def question_edit(qid):
    q = db.get_question(qid, CFG)
    if not q:
        abort(404)
    if request.method == 'POST':
        data = request.form.to_dict()
        data['options'] = [x.strip() for x in request.form.getlist('options') if x.strip()]
        db.update_question(qid, data, CFG)
        flash('题目已更新')
        return redirect(url_for('question_detail', qid=qid))
    return render_template('question_form.html', q=q)


@app.route('/question/<int:qid>/delete', methods=['POST'])
def question_delete(qid):
    db.delete_question(qid, CFG)
    flash('题目已删除')
    return redirect(url_for('questions'))


@app.route('/chapters', methods=['GET', 'POST'])
def chapters():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if name:
            db.ensure_chapter(name, CFG)
            flash('章节已添加')
        return redirect(url_for('chapters'))
    return render_template('chapters.html', chapters=db.list_chapters(CFG))


@app.route('/chapters/<int:cid>/delete', methods=['POST'])
def chapter_delete(cid):
    db.delete_chapter(cid, CFG)
    flash('章节已删除,该章节题目已转为未分类')
    return redirect(url_for('chapters'))


# ---------- 导入 ----------
@app.route('/import')
def import_page():
    return render_template('import.html', ocr_available=import_image_ocr.ocr_available())


@app.route('/import/text', methods=['POST'])
def import_text_submit():
    items = import_text.parse_text(request.form.get('text', ''))
    if not items:
        flash('未解析到题目,请检查文本格式(题号 + 选项 + 答案)')
        return redirect(url_for('import_page'))
    return redirect(url_for('import_preview', token=pending_save(items)))


@app.route('/import/docx', methods=['POST'])
def import_docx_submit():
    f = request.files.get('file')
    if not f or not f.filename:
        flash('请选择 .docx 文件')
        return redirect(url_for('import_page'))
    path = import_image_ocr.save_upload(f, CFG)
    try:
        items = import_docx.parse_docx(path)
    except Exception as exc:
        flash('解析失败:' + str(exc))
        return redirect(url_for('import_page'))
    if not items:
        flash('文档中未解析到题目')
        return redirect(url_for('import_page'))
    for item in items:
        item['source_ref'] = f.filename
    return redirect(url_for('import_preview', token=pending_save(items)))


@app.route('/import/image', methods=['POST'])
def import_image_submit():
    f = request.files.get('image')
    if not f or not f.filename:
        flash('请选择图片')
        return redirect(url_for('import_page'))
    if not import_image_ocr.ocr_available():
        flash('未安装 OCR 依赖。请运行 python -m pip install -r requirements-ocr.txt,或改用"粘贴 OCR 文本"')
        return redirect(url_for('import_page'))
    path = import_image_ocr.save_upload(f, CFG)
    try:
        text, conf = import_image_ocr.ocr_image(path, CFG)
    except Exception as exc:
        flash('OCR 失败:' + str(exc))
        return redirect(url_for('import_page'))
    items = import_image_ocr.parse_ocr_text(text, source_ref=f.filename)
    for item in items:
        item['confidence'] = conf
        item['review_status'] = 'pending' if conf < 0.8 else 'approved'
        item['image_path'] = path
    if not items:
        session['ocr_raw_text'] = text
        flash('OCR 完成但未解析出题目,请复制下方文本到"粘贴文本"手动整理')
        return redirect(url_for('import_page'))
    return redirect(url_for('import_preview', token=pending_save(items)))


@app.route('/import/preview/<token>')
def import_preview(token):
    items = pending_load(token)
    if items is None:
        abort(404)
    return render_template('import_preview.html', items=items, token=token)


@app.route('/import/commit/<token>', methods=['POST'])
def import_commit(token):
    items = pending_load(token)
    if items is None:
        abort(404)
    chapter = request.form.get('chapter', '').strip() or '未分类'
    to_merge = []
    for i in request.form.getlist('selected'):
        try:
            idx = int(i)
            item = dict(items[idx])
        except (ValueError, IndexError):
            continue
        item['stem'] = request.form.get('stem_' + i, item.get('stem', '')).strip()
        item['options'] = [x.strip() for x in request.form.get('opts_' + i, '').splitlines() if x.strip()]
        item['answer'] = request.form.get('answer_' + i, item.get('answer', '')).strip()
        item['_chapter_name'] = request.form.get('chap_' + i) or chapter
        if item['stem']:
            to_merge.append(item)
    result = conflict.merge_imported(to_merge, default_chapter=chapter, cfg=CFG)
    flash('入库 {} 题,合并 {} 题,冲突 {} 题,跳过 {} 题'.format(
        result['added'], result['merged'], result['conflicts'], result['skipped']))
    return redirect(url_for('questions'))


# ---------- 小测网页检测 ----------
@app.route('/web-detect')
def web_detect_page():
    token = session.get('detect_token')
    return render_template('web_detect.html', items=pending_load(token) if token else None,
                           detect_token=token, configs=db.list_site_configs(CFG),
                           sessions=db.list_detect_sessions(CFG),
                           opened=import_web_quiz.is_open(),
                           playwright=import_web_quiz.playwright_available(),
                           ocr_raw=session.pop('ocr_raw_text', ''))


def _site_by_id(site_id):
    if not site_id:
        return None
    try:
        return db.get_site_config(cid=int(site_id), cfg=CFG)
    except ValueError:
        return None


@app.route('/web-detect/open', methods=['POST'])
def web_detect_open():
    url = request.form.get('url', '').strip()
    site = _site_by_id(request.form.get('site_id'))
    try:
        info = import_web_quiz.open_page(url, site['config'] if site else None, CFG,
                                         headless='headless' in request.form)
        flash('页面已打开:' + info['title'])
        if not info['headless']:
            flash('如需登录,请在打开的浏览器中手动登录,然后点击"开始检测"')
    except Exception as exc:
        flash('打开失败:' + str(exc))
    return redirect(url_for('web_detect_page'))


@app.route('/web-detect/run', methods=['POST'])
def web_detect_run():
    site = _site_by_id(request.form.get('site_id'))
    try:
        result = import_web_quiz.detect(site['config'] if site else None, CFG)
        db.save_detect_session({
            'url': result['url'], 'site_name': site['name'] if site else '',
            'detected_json': json.dumps(result['items'], ensure_ascii=False),
            'screenshot_path': result['screenshot'], 'dom_path': result['dom_path'],
            'status': 'pending',
        }, CFG)
        session['detect_token'] = pending_save(result['items'])
        flash('检测到 {} 道题,正文容器 {} / 候选块 {},请人工确认'.format(
            len(result['items']), result['main_tag'], result['candidates']))
    except Exception as exc:
        flash('检测失败:' + str(exc))
    return redirect(url_for('web_detect_page'))


@app.route('/web-detect/confirm', methods=['POST'])
def web_detect_confirm():
    token = session.get('detect_token')
    items = pending_load(token) or []
    chapter = request.form.get('chapter', '').strip() or '未分类'
    to_merge = []
    for i in request.form.getlist('selected'):
        try:
            item = dict(items[int(i)])
        except (ValueError, IndexError):
            continue
        item['stem'] = request.form.get('stem_' + i, item.get('stem', '')).strip()
        item['options'] = [x.strip() for x in request.form.get('opts_' + i, '').splitlines() if x.strip()]
        item['answer'] = request.form.get('answer_' + i, item.get('answer', '')).strip()
        item['source_type'] = 'web'
        item['source_ref'] = request.form.get('source_ref', '') or item.get('url', '小测网页')
        item['image_path'] = item.get('crop', '')
        item['qtype'] = 'multi' if len(item['answer']) > 1 else item.get('qtype', 'single')
        item['_chapter_name'] = request.form.get('chap_' + i) or chapter
        if item['stem']:
            to_merge.append(item)
    result = conflict.merge_imported(to_merge, default_chapter=chapter, cfg=CFG)
    session.pop('detect_token', None)
    flash('入库 {} 题,合并 {} 题,冲突 {} 题'.format(
        result['added'], result['merged'], result['conflicts']))
    return redirect(url_for('questions'))


@app.route('/web-detect/close', methods=['POST'])
def web_detect_close():
    import_web_quiz.close()
    flash('浏览器已关闭')
    return redirect(url_for('web_detect_page'))


@app.route('/web-detect/configs')
def site_configs():
    return render_template('site_configs.html', configs=db.list_site_configs(CFG),
                           default_json=json.dumps(import_web_quiz.DEFAULT_SITE_CONFIG,
                                                   ensure_ascii=False, indent=2))


@app.route('/web-detect/configs/save', methods=['POST'])
def site_config_save():
    name = request.form.get('name', '').strip()
    if not name:
        flash('请填写配置名称')
        return redirect(url_for('site_configs'))
    try:
        data = json.loads(request.form.get('config', '{}'))
    except Exception as exc:
        flash('JSON 格式错误:' + str(exc))
        return redirect(url_for('site_configs'))
    db.save_site_config(name, data, request.form.get('domain', ''), CFG)
    flash('站点配置已保存:' + name)
    return redirect(url_for('site_configs'))


@app.route('/web-detect/configs/<int:sid>/delete', methods=['POST'])
def site_config_delete(sid):
    db.delete_site_config(sid, CFG)
    flash('站点配置已删除')
    return redirect(url_for('site_configs'))


# ---------- 冲突裁决 ----------
@app.route('/conflicts')
def conflicts_page():
    rows = db.list_conflicts(cfg=CFG)
    pending = [_conflict_view(c) for c in rows if c.get('status') != 'resolved']
    history = [_conflict_view(c) for c in rows if c.get('status') == 'resolved']
    return render_template('conflicts.html', conflicts=pending, history=history)


@app.route('/conflicts/<int:cid>/resolve', methods=['POST'])
def conflict_resolve(cid):
    rec = next((c for c in db.list_conflicts(cfg=CFG) if c['id'] == cid), None)
    choice = request.form.get('choice')
    try:
        answer = conflict.resolve(cid, choice, request.form.get('custom', ''), CFG)
        opts = ''
        if rec:
            if choice == 'a':
                opts = rec.get('source_a_options_json') or ''
            elif choice == 'b':
                opts = rec.get('source_b_options_json') or rec.get('options_json') or ''
            else:
                opts = rec.get('options_json') or ''
        text = normalize.answer_text(answer, opts)
        flash('已裁决,采用答案:' + answer + (' · ' + text if text else ''))
    except Exception as exc:
        flash('裁决失败:' + str(exc))
    return redirect(url_for('conflicts_page'))


@app.route('/conflicts/<int:cid>/delete', methods=['POST'])
def conflict_delete(cid):
    db.delete_conflict(cid, CFG)
    flash('冲突记录已忽略')
    return redirect(url_for('conflicts_page'))


# ---------- 考试匹配 ----------
@app.route('/match')
def match_page():
    return render_template('match.html', result=None)


@app.route('/match/text', methods=['POST'])
def match_text():
    result = match.match(request.form.get('query', ''), CFG)
    db.log_match(result['query'], result['candidates'], result['matched'], CFG)
    return render_template('match.html', result=result)


@app.route('/match/image', methods=['POST'])
def match_image():
    f = request.files.get('image')
    if not f or not f.filename:
        flash('请选择题目照片')
        return redirect(url_for('match_page'))
    if not import_image_ocr.ocr_available():
        flash('未安装 OCR 依赖,请粘贴题目文本或安装 requirements-ocr.txt')
        return redirect(url_for('match_page'))
    path = import_image_ocr.save_upload(f, CFG)
    try:
        text, conf = import_image_ocr.ocr_image(path, CFG)
    except Exception as exc:
        flash('OCR 失败:' + str(exc))
        return redirect(url_for('match_page'))
    query = text
    try:
        from modules import import_ocr_screenshots as shot_parser
        parsed = shot_parser.parse_image(path, require_answer=False)
        if parsed:
            first = parsed[0]
            query = first['stem'] + ' ' + ' '.join(first.get('options') or [])
    except Exception:
        pass
    result = match.match(query, CFG)
    result['ocr_text'] = text
    result['ocr_conf'] = conf
    db.log_match(query, result['candidates'], result['matched'], CFG)
    return render_template('match.html', result=result)


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False)
