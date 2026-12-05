"""小测网页题目精准检测(依赖 Playwright,见 requirements-web.txt)。

策略:
  1. persistent context 保留登录态,需要登录时以有头模式打开由用户手动登录;
  2. 排除 header/nav/aside/footer/按钮/计时器/进度条/广告等噪声;
  3. 用文本密度、链接密度、题号出现次数选出正文主容器;
  4. 站点配置的 question_selector 优先,否则按题号正则切分;
  5. 低置信度结果进入"待确认",由用户勾选修正后入库。

检测在浏览器内以 JS 完成,返回结构化 JSON,不依赖 BeautifulSoup。
"""
import os
from datetime import datetime

from . import config as cfgmod

DEFAULT_SITE_CONFIG = {
    'main_selector': '',
    'question_selector': '',
    'stem_selector': '',
    'option_selector': '',
    'answer_selector': '',
    'analysis_selector': '',
    'exclude_selectors': [
        'header', 'nav', 'aside', 'footer', 'script', 'style', 'noscript', 'iframe',
        '[role="navigation"]', '[role="banner"]', '[role="contentinfo"]',
        '.sidebar', '.side-bar', '.nav', '.navbar', '.header', '.footer',
        '.breadcrumb', '.pagination', '.pager', '.timer', '.countdown',
        '.progress', '.advert', '.advertisement', '.ad-banner', '.toolbar',
    ],
    'qnum_pattern': r'^\s*(\d+)\s*[.、．)）:]',
    'option_pattern': r'^\s*([A-Za-z])\s*[.、．)）:：]',
    'answer_pattern': r'(?:正确答案|答案)\s*[:：]?\s*([A-Za-z]{1,6})',
    'analysis_pattern': r'(?:解析|分析)\s*[:：]\s*([^\n]+)',
}

_context = None

JS_DETECT = r"""
(site) => {
  function mk(p, flags) { try { return new RegExp(p, flags || 'g'); } catch (e) { return null; } }
  const qnum = mk(site.qnum_pattern, 'gm') || /^\s*(\d+)\s*[.、．)）:]/gm;
  const optp = mk(site.option_pattern, 'gm') || /^\s*([A-Za-z])\s*[.、．)）:：]/gm;
  const ansp = mk(site.answer_pattern, 'i') || /(?:正确答案|答案)\s*[:：]?\s*([A-Za-z]{1,6})/i;
  const anap = mk(site.analysis_pattern, 'i') || /(?:解析|分析)\s*[:：]\s*([^\n]+)/i;
  const noise = 'header,nav,aside,footer,script,style,noscript,iframe,[role="navigation"],[role="banner"],[role="contentinfo"],.sidebar,.side-bar,.nav,.navbar,.header,.footer,.breadcrumb,.pagination,.pager,.timer,.countdown,.progress,.advert,.advertisement,.ad-banner,.toolbar';
  const exclude = site.exclude_selectors || [];
  function isNoise(el) {
    if (el.closest && el.closest(noise)) return true;
    for (const s of exclude) { try { if (el.closest(s)) return true; } catch (e) {} }
    return false;
  }
  const all = Array.from(document.querySelectorAll('div,section,article,main,ul,ol,form,li'));
  const cands = [];
  for (const el of all) {
    if (isNoise(el)) continue;
    const txt = (el.innerText || '').trim();
    if (txt.length < 20) continue;
    let linkLen = 0;
    const as = el.querySelectorAll('a');
    for (const a of as) linkLen += (a.innerText || '').length;
    const linkRatio = linkLen / txt.length;
    if (linkRatio > 0.4) continue;
    qnum.lastIndex = 0;
    const nums = txt.match(qnum) || [];
    if (nums.length < 2) continue;
    const score = nums.length * 12 - linkRatio * 40 - Math.min(txt.length / 2500, 14) + (el.matches('main,article') ? 4 : 0);
    cands.push({ el: el, txt: txt, score: score });
  }
  cands.sort((a, b) => b.score - a.score);
  const main = (site.main_selector && document.querySelector(site.main_selector)) || (cands[0] && cands[0].el) || document.body;
  const pageText = (main.innerText || '').trim();
  const blocks = [];
  if (site.question_selector) {
    document.querySelectorAll(site.question_selector).forEach(function (el) {
      if (isNoise(el)) return;
      blocks.push({ raw: el.innerText || '', el: el });
    });
  }
  if (!blocks.length) {
    const re = mk(site.qnum_pattern, 'g') || /(\d+)\s*[.、．)）]/g;
    const marks = [];
    let m;
    while ((m = re.exec(pageText)) !== null) {
      marks.push({ start: m.index, num: m[1] || '' });
      if (m.index === re.lastIndex) re.lastIndex++;
    }
    for (let i = 0; i < marks.length; i++) {
      const s = marks[i].start;
      const e = i + 1 < marks.length ? marks[i + 1].start : pageText.length;
      blocks.push({ raw: pageText.slice(s, e), el: null, num: marks[i].num });
    }
  }
  const out = [];
  blocks.forEach(function (b, idx) {
    const lines = (b.raw || '').split('\n').map(function (x) { return x.trim(); }).filter(function (x) { return !!x; });
    if (!lines.length) return;
    let num = b.num || '';
    let first = lines[0];
    qnum.lastIndex = 0;
    const qm = qnum.exec(first);
    if (qm) { num = qm[1]; first = first.replace(qm[0], '').trim(); }
    else if (num) { first = first.replace(new RegExp('^\\s*' + num + '\\s*[.、．)）:]\\s*'), '').trim(); }
    const stemLines = [];
    const opts = [];
    let answer = '', analysis = '';
    if (first) stemLines.push(first);
    for (let i = 1; i < lines.length; i++) {
      const line = lines[i];
      optp.lastIndex = 0;
      const om = optp.exec(line);
      if (om) { opts.push({ key: (om[1] || '').toUpperCase(), text: line.slice(om[0].length).trim() }); continue; }
      ansp.lastIndex = 0;
      const am = ansp.exec(line);
      if (am) { answer = (am[1] || '').toUpperCase(); continue; }
      anap.lastIndex = 0;
      const nm = anap.exec(line);
      if (nm) { analysis += (analysis ? ' ' : '') + nm[1].trim(); continue; }
      if (!opts.length && stemLines.length) stemLines.push(line);
      else analysis += (analysis ? ' ' : '') + line;
    }
    const stem = stemLines.join(' ').trim();
    if (!stem) return;
    let conf = 0.30;
    if (num) conf += 0.12;
    if (stem.length > 6) conf += 0.18;
    if (opts.length >= 2) conf += 0.22;
    if (opts.length >= 4) conf += 0.06;
    if (answer) conf += 0.08;
    if (site.question_selector) conf += 0.08;
    conf = Math.min(0.99, Math.round(conf * 100) / 100);
    let rect = null;
    if (b.el && b.el.getBoundingClientRect) {
      const r = b.el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        rect = { x: Math.round(r.x + window.scrollX), y: Math.round(r.y + window.scrollY), width: Math.round(r.width), height: Math.round(r.height) };
      }
    }
    out.push({
      number: num || String(idx + 1), stem: stem, options: opts,
      qtype: (answer || '').length > 1 ? 'multi' : 'single',
      answer: answer, analysis: analysis, confidence: conf, rect: rect
    });
  });
  return { detected: out, main_tag: main.tagName, main_len: pageText.length, candidates: cands.length };
}
"""


def playwright_available():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def merge_site_config(user_cfg):
    merged = dict(DEFAULT_SITE_CONFIG)
    if user_cfg:
        if isinstance(user_cfg, str):
            import json
            try:
                user_cfg = json.loads(user_cfg)
            except Exception:
                user_cfg = {}
        merged.update(user_cfg)
    return merged


def is_open():
    return _context is not None


def open_page(url, site_cfg=None, cfg=None, headless=None):
    """打开小测页面并保持浏览器上下文,支持用户手动登录后再检测。"""
    global _context
    if not playwright_available():
        raise RuntimeError('未安装 Playwright。请运行: python -m pip install -r requirements-web.txt && python -m playwright install chromium')
    from playwright.sync_api import sync_playwright

    cfg = cfg or cfgmod.load_config()
    web = cfg.get('web', {})
    if headless is None:
        headless = web.get('headless', True)
    if _context:
        close()
    pw = sync_playwright().start()
    user_dir = cfgmod.abs_path(web.get('user_data_dir', 'data/browser_profile'))
    os.makedirs(user_dir, exist_ok=True)
    ctx = pw.chromium.launch_persistent_context(user_dir, headless=bool(headless))
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(url, wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(int(web.get('wait_seconds', 3)) * 1000)
    _context = {'pw': pw, 'ctx': ctx, 'page': page, 'url': url}
    return {'url': page.url, 'title': page.title(), 'headless': bool(headless)}


def detect(site_cfg=None, cfg=None):
    """在当前页面上检测题目块,保存 DOM 与截图,返回检测结果。"""
    if not _context:
        raise RuntimeError('请先打开小测页面')
    cfg = cfg or cfgmod.load_config()
    page = _context['page']
    merged = merge_site_config(site_cfg)
    raw = page.evaluate(JS_DETECT, merged)

    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    folder = cfgmod.upload_dir(cfg)
    os.makedirs(folder, exist_ok=True)
    dom_path = os.path.join(folder, 'dom_' + stamp + '.html')
    shot_path = os.path.join(folder, 'page_' + stamp + '.png')
    try:
        with open(dom_path, 'w', encoding='utf-8') as f:
            f.write(page.content())
    except Exception:
        dom_path = ''
    try:
        page.screenshot(path=shot_path, full_page=True)
    except Exception:
        shot_path = ''

    items = raw.get('detected', [])
    for i, q in enumerate(items):
        q['crop'] = ''
        rect = q.get('rect')
        if rect and rect.get('width', 0) < 4000 and rect.get('height', 0) < 4000:
            crop_path = os.path.join(folder, 'q{}_{}.png'.format(i + 1, stamp))
            try:
                page.screenshot(path=crop_path, clip=rect)
                q['crop'] = crop_path
            except Exception:
                pass
        q['confidence'] = float(q.get('confidence', 0.3))
        q['selected'] = q['confidence'] >= 0.75
        q['excluded'] = False
    return {
        'items': items, 'main_tag': raw.get('main_tag', ''),
        'main_len': raw.get('main_len', 0), 'candidates': raw.get('candidates', 0),
        'dom_path': dom_path, 'screenshot': shot_path, 'url': _context['url'],
    }


def close():
    global _context
    if _context:
        try:
            _context['ctx'].close()
        except Exception:
            pass
        try:
            _context['pw'].stop()
        except Exception:
            pass
        _context = None
