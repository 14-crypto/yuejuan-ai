# -*- coding: utf-8 -*-
"""
阅小二（haoyuejuan.com）作文 AI 阅卷本地转发程序（配合 haoyuejuan_grader.js 使用）

为什么需要它：
  1. 大模型接口一般不允许网页跨域请求，阅卷网页里的脚本没法直接调它；
  2. 阅小二的答题图放在阿里云 OSS（xxxx.wylkyj.com）上，不允许网页跨域读取，脚本拿不到图片内容。
  所以网页脚本只把答题图的链接发过来，由本程序下载图片，再加上 API key 转给大模型。
  API key 不写在本文件里，也不会出现在网页中：用 AI阅卷助手「设置」里填的那一把。

它还负责：
  - 把每篇作文的 AI 评分写进 haoyuejuan_log.csv（Excel 可直接打开）和 haoyuejuan_log.jsonl
  - 把答题原图存进 haoyuejuan_images 文件夹，生成带原图的审阅页 haoyuejuan_log.html（每篇一屏：左边原图、右边 AI 的评分和理由）
  - 提供 /grader.js，网页控制台用一行代码就能加载阅卷脚本

平时由 AI阅卷助手 启动（窗口里选网站、点启动，调的是下面的 start()）。
开发时也可以单独运行：双击 start_haoyuejuan_proxy.bat（或 python haoyuejuan_proxy.py），改卷期间窗口不要关，Ctrl+C 退出。
端口是 8767，和新教育（8765）、智学网（8766）那两个工具错开，可以同时开。
"""
import base64
import csv
import hashlib
import html
import io
import json
import os
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import parse_qs, urlparse

try:
    from PIL import Image
except ImportError:  # 没装 Pillow 就不切图，直接用原图
    Image = None
try:
    import numpy as np
except ImportError:  # 没装 numpy 就不按格子数字数（网页会改用 AI 抄写的字数）
    np = None

# ================= 配置 =================
# 认得哪些模型：名字 -> (接口地址, key)。网页脚本 haoyuejuan_grader.js 里 CONFIG.MODELS 的 id 要和这里的名字一样
# 接口地址、API Key、模型都不写在这里：在 AI阅卷助手 里运行时，由软件把「设置」里填的交进来（aiconf.apply）；
# 单独运行（开发调试）时，main() 去读软件「设置」里的那一份（use_app_settings）。地址是带版本号的那一层，后面直接接 /chat/completions
MODELS = {
    'deepseek-v4.1-flash': ('', ''),
    'gpt-6-luna': ('', ''),
    'gpt-6-sol': ('', ''),
}
MODEL_OVERRIDE = ''   # AI阅卷助手「设置」里选的模型（软件交进来）：转发时把网页面板请求里的 model 换成它；空 = 照网页写的
HOST = '127.0.0.1'
PORT = 8767
# 只接受这些网页发来的请求，防止别的网站借用你的 key
ALLOWED_ORIGINS = {
    'https://www.haoyuejuan.com',
    'https://haoyuejuan.com',
    'http://127.0.0.1:%d' % PORT,  # 本程序自己提供的审阅页
    'http://localhost:%d' % PORT,
}
# 只替网页下载这些网站上的答题图
IMAGE_HOST_SUFFIXES = ('.wylkyj.com', '.aliyuncs.com')
IMAGE_REFERER = 'https://www.haoyuejuan.com/'
IMAGE_TIMEOUT = 30      # 下载答题图的超时（秒）
UPSTREAM_TIMEOUT = 300  # 等大模型返回的超时（秒）：作文要整篇读完再打分，比填空题慢

# 按答题卡的格子数字数（和老师看格子旁印的 ▲200/▲400… 标记一个数法）：每栏 24 行、每行 22 格，
# 格子区高度约是图高的 0.927、宽度约是图宽的 0.901；GRID_MARKS 是印着 ▲ 标记的格，数的时候跳过（▲ 会被当成字）
GRID_ROWS, GRID_COLS, GRID_HRATIO, GRID_WRATIO = 24, 22, 0.927, 0.901
GRID_TOP_RATIO = 0.041  # 格子顶边离图片上沿 ≈ 图高的 4.1%
GRID_GAP_ROWS = 4       # 连续这么多行空着以后又出现的墨迹不算字（作文是连着写的；多半是边框、杂点）
GRID_MARKS = (200, 400, 600, 800, 900, 1000)

# =======================================

HERE = os.path.dirname(os.path.abspath(__file__))
JS_FILE = os.path.join(HERE, 'haoyuejuan_grader.js')

# 面板版本自检：面板脚本是网页打开时从本程序取的一份。软件更新了（换了 exe、改了评分规则）而网页没刷新，页面上跑的还是旧面板，
# 旧规则会接着改学生的卷子。所以交给网页的脚本后面多带一小段（WATCH_JS）：每 30 秒问一次 /ping 里的面板版本，对不上就在页面顶上挂一条红色提示，
# 让老师按 F5 刷新，并让正在运行的阅卷先暂停。面板版本 = 交出去的脚本内容的指纹（改一个字就变）。四个转发程序都有这一套（只有实验的面板里是自带的）。
WATCH_NAME = '__hyGrader'   # 面板脚本挂在 window 上的名字（发现是旧面板时要用它暂停）
WATCH_JS = r'''
;(() => {
  const VER = '__VER__', PORT = __PORT__, NAME = '__NAME__', BAR = 'yj-stale-bar', KEY = '__yjWatch' + PORT;
  const MSG = '软件已经更新了，但网页上还是旧版的 AI 阅卷面板（版本对不上）：请按 F5 刷新这个网页，再重新点开始';
  try { if (window[KEY]) clearInterval(window[KEY]); } catch (e) { /* 脚本被重复加载：只留一个计时器 */ }
  async function check() {
    let served = "";
    try {
      const r = await fetch('http://127.0.0.1:' + PORT + '/ping', { cache: 'no-store', signal: AbortSignal.timeout ? AbortSignal.timeout(8000) : undefined });   // 8 秒没回就当没连上
      if (!r.ok) return;
      served = String((await r.json()).ver || "");
    } catch (e) { return; }   // 软件没开、连不上：面板自己会显示，这里不吵
    if (!served || served === VER) return;
    if (!document.getElementById(BAR) && document.body) {
      const bar = document.createElement('div');
      bar.id = BAR;
      bar.textContent = '⚠ ' + MSG + '（点这一条也可以刷新）';
      bar.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;padding:8px 16px;background:#d4380d;color:#fff;font:14px/1.5 "Microsoft YaHei",sans-serif;text-align:center;cursor:pointer';
      bar.onclick = () => location.reload();
      document.body.appendChild(bar);
    }
    try { const g = window[NAME]; if (g && g.state && g.state.running) g.pause(MSG); } catch (e) { /* 暂停不了也没关系，红条已经挂上了 */ }
  }
  window[KEY] = setInterval(check, 30000);
  setTimeout(check, 4000);
})();
'''


def grader_script():
    # 交给网页的面板脚本（原脚本 + 版本自检）和它的版本号
    with open(JS_FILE, 'r', encoding='utf-8') as f:
        text = f.read()
    ver = hashlib.sha1((text + WATCH_JS).encode('utf-8')).hexdigest()[:8]
    watch = WATCH_JS.replace('__VER__', ver).replace('__PORT__', str(PORT)).replace('__NAME__', WATCH_NAME)
    return text + '\n' + watch, ver


LOG_JSONL = os.path.join(HERE, 'haoyuejuan_log.jsonl')
LOG_CSV = os.path.join(HERE, 'haoyuejuan_log.csv')
LOG_HTML = os.path.join(HERE, 'haoyuejuan_log.html')
LOG_FILE = os.path.join(HERE, 'haoyuejuan_proxy.log')  # 转发程序自己的运行记录（下载失败等）
IMAGE_DIR_NAME = 'haoyuejuan_images'  # 每篇作文的答题原图存在这里（学生的答题卡，别外传，改完可以删）
IMAGE_DIR = os.path.join(HERE, IMAGE_DIR_NAME)
PROBE_DIR = os.environ.get('HY_PROBE_DIR')  # 只在开发测试时用：/probe 顺便把图存到这里

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

_lock = threading.Lock()
_entries = {}  # 作文 id -> 日志条目（dict 保持首次出现的顺序）


_log_file_lock = threading.Lock()


def actual_model(entry):
    """软件「设置」里换了模型时，网页面板记日志用的还是它脚本里写的模型名（比如 DeepSeek）：改成实际用的那个"""
    if MODEL_OVERRIDE and isinstance(entry, dict):
        ms = list(entry.get('models') or []) + ([entry['judge']] if isinstance(entry.get('judge'), dict) else [])
        for m in ms:
            if isinstance(m, dict) and m.get('id') and m['id'] != MODEL_OVERRIDE:
                m['id'] = m['label'] = MODEL_OVERRIDE
    return entry


def log(msg):
    """打印到黑窗口，同时追加到 haoyuejuan_proxy.log（窗口关了也能查）"""
    line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
    print(line[11:], flush=True)
    try:
        with _log_file_lock, open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + chr(10))
    except OSError:
        pass


def load_existing_log():
    if not os.path.exists(LOG_JSONL):
        return
    with open(LOG_JSONL, 'r', encoding='utf-8', errors='replace') as f:   # 断电时写了半个字之类：坏的只是那一行
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and entry.get('id'):
                _entries.setdefault(entry['id'], {}).update(entry)


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def score_diff(e):
    """提交分 − AI 分（两个都有才算）"""
    ai, final = num(e.get('aiScore')), num(e.get('finalScore'))
    return None if ai is None or final is None else final - ai


def signed(points):
    """扣分项的分数：扣 1 分显示 −1，加 1 分（points 为负）显示 +1"""
    p = num(points) or 0
    return ('+%s' % fmt(-p)) if p < 0 else ('−%s' % fmt(p))


def fmt(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)


def parts_text(m):
    return '；'.join('%s %s%s' % (p.get('name', ''), fmt(p.get('score')), '（%s）' % p['level'] if p.get('level') else '')
                    for p in m.get('parts') or [])


def deduct_text(m):
    return '；'.join('%s %s%s' % (d.get('item', ''), signed(d.get('points')), '（程序算）' if d.get('auto') else '')
                    for d in m.get('deduct') or [])


def write_csv():
    entries = list(_entries.values())
    labels = []
    for e in entries:
        for m in e.get('models') or []:
            if m.get('label') not in labels:
                labels.append(m.get('label'))
    per = ['分', '类别', '基准分', '分项', '扣分', '字数', '写完', '文体', '错别字', '标题', '评语', '说明']
    header = (['时间', '密号', '答题卡', '原图', '模式', 'AI分', '提交分', '提交−AI', '定分方式', '需人工审核']
              + ['%s%s' % (lb, c) for lb in labels for c in per] + ['备注'])
    tmp = LOG_CSV + '.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        for e in entries:
            files = e.get('imageFiles') or []
            link = ('=HYPERLINK("%s","看图")' % os.path.join(HERE, *files[0].split('/'))) if files else ''
            row = [e.get('time', ''), e.get('secret', ''), e.get('sheet', ''), link, e.get('mode', ''),
                   fmt(num(e.get('aiScore'))), fmt(num(e.get('finalScore'))), fmt(score_diff(e)),
                   e.get('how', ''), e.get('review', '')]
            by = {m.get('label'): m for m in e.get('models') or []}
            for lb in labels:
                m = by.get(lb) or {}
                if m.get('error'):
                    row += ['出错'] + [''] * (len(per) - 2) + [m['error']]
                    continue
                row += [fmt(num(m.get('score'))), m.get('level', ''), fmt(num(m.get('base'))), parts_text(m), deduct_text(m),
                        fmt(num(m.get('words'))), '否' if m.get('finished') is False else '是', m.get('genre', ''),
                        '、'.join(m.get('typos') or []), m.get('title', ''), m.get('comment', ''), m.get('note', '')]
            row.append(e.get('note', ''))
            w.writerow(row)
    try:
        os.replace(tmp, LOG_CSV)
    except PermissionError:
        log('[提示] haoyuejuan_log.csv 被占用（可能正在 Excel 里打开），这次没更新；haoyuejuan_log.jsonl 照常记录')


HTML_HEAD = '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>阅小二作文 AI 阅卷日志</title>
<style>
body{font:14px/1.6 "Microsoft YaHei",-apple-system,sans-serif;margin:0;background:#f4f6f9;color:#222}
.bar{position:sticky;top:0;z-index:1;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 16px;background:#fff;border-bottom:1px solid #e3e8ef}
.bar b{font-size:16px;margin-right:8px}
.bar button{font:inherit;padding:2px 12px;border:1px solid #c8d0dc;border-radius:4px;background:#fff;cursor:pointer}
.bar button.on{background:#2f6bff;border-color:#2f6bff;color:#fff}
.list{padding:0 16px 24px}
.card{display:flex;gap:16px;align-items:stretch;height:calc(100vh - var(--bar, 52px) - 20px);box-sizing:border-box;
  margin:10px 0;padding:10px 12px;background:#fff;border:1px solid #e3e8ef;border-radius:8px;scroll-margin-top:calc(var(--bar, 52px) + 10px)}
.card.review{border-color:#ffb37a;background:#fffaf5}
.card.big{border-color:#f0c24b}
.pics{flex:none;display:flex;gap:4px;height:100%;max-width:64vw}
.pics a{display:block;height:100%;cursor:zoom-in}
.pics img{display:block;height:100%;width:auto;max-width:32vw;object-fit:contain;object-position:left top;border:1px solid #ddd;background:#fff}
.nopic{width:40vw}
.info{flex:1;min-width:0;overflow:auto;padding-right:4px}
.head{display:flex;flex-wrap:wrap;gap:12px;align-items:baseline}
.bigscore{font-size:34px;font-weight:700;color:#2f6bff;line-height:1.2}
.of{color:#888}
.line{margin:6px 0}
.tag{padding:0 6px;border-radius:3px;background:#eef3ff;color:#2f5bd8}
.tag.bad{background:#fff1e6;color:#c2410c}
.model{border-top:1px dashed #dde3ec;margin-top:10px;padding-top:8px}
.model h4{margin:0 0 4px;font-size:15px}
.model .s{font-size:20px;font-weight:700;color:#2f6bff}
table{border-collapse:collapse;margin:4px 0}
th,td{border:1px solid #e3e8ef;padding:2px 10px;text-align:left;vertical-align:top}
th{background:#f7f9fc;white-space:nowrap}
.comment{white-space:pre-wrap}
details{margin-top:6px}
details pre{white-space:pre-wrap;font:14px/1.8 "KaiTi","STKaiti","Microsoft YaHei",serif;background:#fafbfc;border:1px solid #eef0f3;padding:8px 10px;margin:4px 0}
.muted{color:#888}.bad{color:#d4380d}.ok{color:#19a15f}
</style></head><body>
'''

HTML_TAIL = '''<script>
(function () {
  function apply(f) {
    document.querySelectorAll('.card').forEach(function (c) {
      c.style.display = (f === 'all' || c.getAttribute('data-flag').indexOf(f) >= 0) ? '' : 'none';
    });
    document.querySelectorAll('button[data-f]').forEach(function (x) { x.classList.toggle('on', x.getAttribute('data-f') === f); });
    if (location.hash.slice(1) !== f) history.replaceState(null, '', '#' + f);
  }
  document.querySelectorAll('button[data-f]').forEach(function (b) { b.onclick = function () { apply(b.getAttribute('data-f')); }; });
  apply(location.hash.slice(1) || 'all');
  function reload() {
    try { sessionStorage.setItem('hyjlog.y', String(window.scrollY)); } catch (e) {}
    location.reload();
  }
  try {
    var y = sessionStorage.getItem('hyjlog.y');
    if (y) { window.scrollTo(0, +y); sessionStorage.removeItem('hyjlog.y'); }
  } catch (e) {}
  document.getElementById('reload').onclick = reload;
  var auto = document.getElementById('auto');
  try { auto.checked = localStorage.getItem('hyjlog.auto') === '1'; } catch (e) {}
  auto.onchange = function () { try { localStorage.setItem('hyjlog.auto', auto.checked ? '1' : '0'); } catch (e) {} };
  setInterval(function () { if (auto.checked) reload(); }, 30000);
  var bar = document.querySelector('.bar');
  function setBar() { document.documentElement.style.setProperty('--bar', bar.offsetHeight + 'px'); }
  setBar();
  window.addEventListener('resize', setBar);
  // ↑↓（或 PageUp/PageDown、j/k）一篇一篇地翻
  document.addEventListener('keydown', function (ev) {
    var step = { ArrowDown: 1, PageDown: 1, j: 1, ArrowUp: -1, PageUp: -1, k: -1 }[ev.key];
    if (!step || (ev.target.closest && ev.target.closest('input, textarea, select, details'))) return;
    var cs = Array.prototype.filter.call(document.querySelectorAll('.card'), function (c) { return c.style.display !== 'none'; });
    if (!cs.length) return;
    var top = bar.offsetHeight, i = cs.length - 1;
    for (var n = 0; n < cs.length; n++) { if (cs[n].getBoundingClientRect().bottom > top + 60) { i = n; break; } }
    ev.preventDefault();
    cs[Math.max(0, Math.min(cs.length - 1, i + step))].scrollIntoView({ block: 'start' });
  });
})();
</script></body></html>
'''

BIG_DIFF = 5  # 提交分和 AI 分差这么多以上，审阅页上标黄


def _model_html(m, esc):
    if m.get('error'):
        return '<div class="model"><h4>%s</h4><div class="bad">出错：%s</div></div>' % (esc(m.get('label', '')), esc(m['error']))
    rows = ''.join('<tr><th>%s</th><td>%s</td><td class="muted">%s</td><td class="muted">%s</td></tr>' % (
        esc(p.get('name', '')), esc(fmt(p.get('score'))), esc(p.get('level') or ''), esc(p.get('note') or ''))
        for p in m.get('parts') or [])
    deds = ''.join('<tr><th>%s</th><td class="%s">%s</td><td class="muted">%s</td><td class="muted">%s</td></tr>' % (
        esc(d.get('item', '')), 'ok' if (d.get('points') or 0) < 0 else 'bad', esc(signed(d.get('points'))), '程序算' if d.get('auto') else '', esc(d.get('note') or ''))
        for d in m.get('deduct') or [])
    facts = '　'.join(x for x in [
        ('标题：' + esc(m['title'])) if m.get('title') else '<span class="bad">没写标题</span>' if 'title' in m else '',
        ('写到约 %s 字（按%s数）' % (esc(fmt(m['words'])), esc(m.get('wordsBy') or ''))) if num(m.get('words')) is not None else '',
        '<span class="bad">没写完</span>' if m.get('finished') is False else '',
        ('<span class="bad">文体：%s</span>' % esc(m['genre'])) if m.get('genre') and '记叙' not in m['genre'] else '',
        ('错别字：' + esc('、'.join(m['typos']))) if m.get('typos') else '',
        ('用时 %.0f 秒' % (m['ms'] / 1000)) if num(m.get('ms')) else ''] if x)
    text = ('<details><summary>AI 抄录的全文</summary><pre>%s</pre></details>' % esc(m['text'])) if m.get('text') else ''
    return ('<div class="model"><h4>%s　<span class="s">%s</span> 分　%s<span class="muted">基准分 %s</span></h4>%s%s<div class="line comment">%s</div>%s%s</div>') % (
        esc(m.get('label', '')), esc(fmt(m.get('score'))), ('<span class="tag">%s</span> ' % esc(m['level'])) if m.get('level') else '',
        esc(fmt(m.get('base'))), ('<table>%s%s</table>' % (rows, deds)) if rows or deds else '',
        '<div class="line muted">%s</div>' % facts if facts else '', esc(m.get('comment') or ''),
        '<div class="line muted">%s</div>' % esc(m['note']) if m.get('note') else '', text)


def _card(e, esc):
    ai, final, diff = num(e.get('aiScore')), num(e.get('finalScore')), score_diff(e)
    review = bool(e.get('review'))
    big = diff is not None and abs(diff) >= BIG_DIFF
    flags = ' '.join(f for f, on in (('review', review), ('diff', diff not in (None, 0)), ('big', big)) if on)
    files = e.get('imageFiles') or []
    pics = ''.join('<a href="%s" target="_blank" title="点开看原图"><img src="%s" loading="lazy"></a>' % (esc(f), esc(f)) for f in files) \
        or '<div class="nopic muted">（这篇没有保存原图）</div>'
    if final is None:
        sub = '<span class="muted">还没提交</span>'
    else:
        sub = '提交 <b>%s</b> 分%s' % (esc(fmt(final)), '' if not diff else '（<span class="%s">%s%s</span>）' % (
            'bad' if big else 'muted', '+' if diff > 0 else '', esc(fmt(diff))))
    verdict = ('<span class="tag bad">需人工审核：%s</span>' % esc(e['review'])) if review else \
        ('<span class="tag">%s</span>' % esc(e['how'])) if e.get('how') else ''
    models = ''.join(_model_html(m, esc) for m in e.get('models') or [])
    note = ('<div class="line muted">备注：%s</div>' % esc(e['note'])) if e.get('note') else ''
    return ('<div class="card%s%s" data-flag="%s"><div class="pics">%s</div><div class="info">'
            '<div class="head"><b>密号 %s</b><span class="muted">%s</span><span class="muted">%s</span></div>'
            '<div class="line">AI <span class="bigscore">%s</span><span class="of"> / %s</span> 分　%s</div>'
            '<div class="line">%s</div>%s%s</div></div>') % (
        ' review' if review else '', ' big' if big else '', flags, pics, esc(e.get('secret', '') or e.get('id', '')),
        esc(e.get('time', '')), esc(e.get('mode', '')), '—' if ai is None else esc(fmt(ai)), esc(fmt(e.get('full') or 60)),
        sub, verdict, models, note)


def build_html():
    esc = html.escape
    entries = list(reversed(list(_entries.values())))  # 最新的在最上面
    counts = {'review': 0, 'diff': 0, 'big': 0}
    cards = []
    for e in entries:
        card = _card(e, esc)
        flag = re.search(r'data-flag="([^"]*)"', card).group(1).split()
        for f in flag:
            counts[f] += 1
        cards.append(card)
    done = [e for e in entries if score_diff(e) is not None]
    mad = (sum(abs(score_diff(e)) for e in done) / len(done)) if done else None
    bar = ('<div class="bar"><b>阅小二作文 AI 阅卷日志</b><span class="muted">%d 篇 · %s 生成%s</span>'
           '<button data-f="all">全部</button><button data-f="review">需人工审核 %d</button>'
           '<button data-f="diff">提交分≠AI %d</button><button data-f="big">相差 ≥%d 分 %d</button>'
           '<span class="muted" style="margin-left:auto">↑↓ 键一篇篇翻 · 点图看原图</span><button id="reload">刷新</button>'
           '<label><input type="checkbox" id="auto"> 每 30 秒自动刷新</label></div>') % (
               len(entries), time.strftime('%H:%M:%S'),
               '' if mad is None else ' · 已提交 %d 篇，和 AI 平均相差 %.1f 分' % (len(done), mad),
               counts['review'], counts['diff'], BIG_DIFF, counts['big'])
    return HTML_HEAD + bar + '<div class="list">' + '\n'.join(cards) + '</div>' + HTML_TAIL


def write_html():
    page = build_html()
    with open(LOG_HTML + '.tmp', 'w', encoding='utf-8') as f:
        f.write(page)
    os.replace(LOG_HTML + '.tmp', LOG_HTML)


def fetch_image(url):
    """下载答题图（浏览器因为跨域拿不到）。网络抖动就重试，链接过期（4xx）不重试"""
    host = urlparse(url).hostname or ''
    if not host.endswith(IMAGE_HOST_SUFFIXES):
        raise ValueError('不替这个网站下载图片：' + host)
    last = None
    for attempt in range(3):
        if attempt:
            time.sleep(2 * attempt)
        req = urlrequest.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': IMAGE_REFERER})
        try:
            with urlrequest.urlopen(req, timeout=IMAGE_TIMEOUT) as resp:
                return resp.read(), (resp.headers.get('Content-Type') or 'image/jpeg').split(';')[0]
        except urlerror.HTTPError as ex:
            if ex.code < 500:
                raise
            last = ex
        except Exception as ex:  # 超时、连接被重置、TLS 握手失败
            last = ex
        log('[下载答题图] 第 %d 次失败：%s' % (attempt + 1, last))
    raise last


# 同一张图会被几个模型用、还要存进日志：缓存几分钟，只下载一次
_img_cache = {}  # 指纹 -> (时间, 内容)
_img_lock = threading.Lock()


def _cached(key, make):
    with _img_lock:
        hit = _img_cache.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    value = make()
    with _img_lock:
        _img_cache[key] = (time.time(), value)
        for old in sorted(_img_cache, key=lambda x: _img_cache[x][0])[:-40]:
            del _img_cache[old]
    return value


def image_key(url):
    """一张答题图的身份：网址取 主机 + 路径 + 裁剪参数（签名、过期时间、token 每次都变，不算）；data URL 取内容哈希"""
    if url.startswith(('http://', 'https://')):
        u = urlparse(url)
        crop = (parse_qs(u.query).get('x-oss-process') or [''])[0]
        return hashlib.sha1(('%s%s#%s' % (u.netloc, u.path, crop)).encode('utf-8')).hexdigest()
    return hashlib.sha1(url.encode('utf-8')).hexdigest()


def raw_image(url):
    """答题原图的 (内容, 类型)：网址就下载，data URL 就直接解出来"""
    def make():
        if url.startswith(('http://', 'https://')):
            return fetch_image(url)
        head, b64 = url.split(',', 1)
        return base64.b64decode(b64), head[5:].split(';')[0]
    return _cached('raw|' + image_key(url), make)


def strips(url, n):
    """把一张答题图横着切成 n 条（上下各留一点重叠，免得把一行字切成两半），每条转成 data URL。
    作文一栏有 1500×1950 左右，模型那边会把大图缩小，切开后每个字更清楚"""
    def make():
        data, ctype = raw_image(url)
        if n <= 1 or Image is None:
            return ['data:%s;base64,%s' % (ctype, base64.b64encode(data).decode('ascii'))]
        im = Image.open(io.BytesIO(data)).convert('RGB')
        h, overlap = im.height, int(im.height * 0.03)
        out = []
        for i in range(n):
            top, bottom = max(0, h * i // n - overlap), min(h, h * (i + 1) // n + overlap)
            buf = io.BytesIO()
            im.crop((0, top, im.width, bottom)).save(buf, 'PNG')
            out.append('data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii'))
        return out
    return _cached('strips%d|' % n + image_key(url), make)


def _page_rows(d, k):
    """第 k 张答题图每一行写了字的格子：[(行号, [格号…])]；认不出格子返回 None"""
    h, w = d.shape
    if not (1.1 < h / w < 1.5):  # 不是一栏答题卡的样子（比如两栏拼成一张的照片）
        return None
    prof = d[:, int(w * 0.05):int(w * 0.95)].mean(axis=1)
    longy = np.where(prof > 0.5)[0]
    colp = d.mean(axis=0)
    longx = np.where(colp > 0.5)[0]
    tops = [y for y in longy if y < 0.1 * h]
    lefts = [x for x in longx if x < 0.1 * w]
    rights = [x for x in longx if x > 0.9 * w]
    if not tops or not (lefts or rights):
        return None
    # 格子顶边在图高 4.1% 左右（实测 3.7%～4.5%）：取离这个位置最近的长横线。
    # 不能取"上面 10% 里最靠下的那条"——第二栏开头学生写的一道长横线（破折号、下划线）会被当成顶边，整张格子往下错一行
    expect_top = GRID_TOP_RATIO * h
    near_top = [y for y in longy if abs(y - expect_top) <= 25]
    top = min(near_top, key=lambda y: abs(y - expect_top)) if near_top else max(tops)
    # 左右边框有一边扫得淡、断断续续（竖线密度不到 0.5）时，用另一边加格子区宽度（≈ 图宽的 0.901）推出来
    gx0 = max(lefts) if lefts else min(rights) - GRID_WRATIO * w
    gx1 = min(rights) if rights else max(lefts) + GRID_WRATIO * w
    expect = top + GRID_HRATIO * h  # 底边框大概在这里；附近有长横线就用它
    near = [y for y in longy if abs(y - expect) <= 15]
    bot = min(near, key=lambda y: abs(y - expect)) if near else expect
    pitch = (bot - top) / GRID_ROWS
    if not 40 <= pitch <= 140:
        return None
    # 只留笔画：十字腐蚀，去掉 1～2 像素粗的格子虚线
    s = np.zeros_like(d)
    s[1:-1, 1:-1] = d[1:-1, 1:-1] & d[:-2, 1:-1] & d[2:, 1:-1] & d[1:-1, :-2] & d[1:-1, 2:]
    cw = (gx1 - gx0) / GRID_COLS
    masked = set()
    for n in GRID_MARKS:  # 第 n 格的 ▲ 标记印在这一行和下一行的交界处，扫描后可能落在任一行：同一列两行都跳过
        g, col = (n - 1) // GRID_COLS, (n - 1) % GRID_COLS
        for gr in (g, g + 1):
            if gr // GRID_ROWS == k:
                masked.add((gr % GRID_ROWS, col))
    rows = []
    for r in range(GRID_ROWS):
        band = s[int(top + r * pitch + 0.12 * pitch):int(top + (r + 1) * pitch - 0.12 * pitch)]
        rows.append((r, [c for c in range(GRID_COLS)
                         if (r, c) not in masked and band[:, int(gx0 + c * cw) + 3:int(gx0 + (c + 1) * cw) - 3].sum() > 60]))
    return rows


def grid_cells(urls):
    """这篇作文写到了第几格（几张答题图按顺序接起来数，标题那一行也算，和格子旁的 ▲ 标记一致）；数不了返回 None"""
    if np is None or Image is None:
        return None
    last, prev, empty_run = None, [], 0
    for k, url in enumerate(urls):
        data, _ = raw_image(url)
        d = np.asarray(Image.open(io.BytesIO(data)).convert('L')) < 128
        rows = _page_rows(d, k)
        if rows is None:
            return None
        for r, cells in rows:
            # 前一行是空的、这一行只有一格有墨迹：多半是杂点或没屏蔽掉的印刷标记，不算写到这里；
            # 已经连续空了好几行、后面又冒出来的墨迹也不算（边框线、杂点）
            if cells and not (len(cells) == 1 and not prev) and not (last is not None and empty_run >= GRID_GAP_ROWS):
                last = k * GRID_ROWS * GRID_COLS + r * GRID_COLS + cells[-1] + 1
            empty_run = 0 if cells else empty_run + 1
            prev = cells
    return last or 0


def save_images(entry, urls):
    """把这篇作文的答题原图存进 haoyuejuan_images，返回相对路径列表（审阅页直接用）"""
    os.makedirs(IMAGE_DIR, exist_ok=True)
    stamp = re.sub(r'\D', '', entry.get('time') or time.strftime('%Y%m%d%H%M%S'))[:14]
    rec = re.sub(r'[^0-9A-Za-z]', '', str(entry.get('secret') or entry['id']))[:12]
    files = []
    for i, url in enumerate(urls):
        data, ctype = raw_image(url)
        ext = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/jpg': '.jpg', 'image/webp': '.webp'}.get(ctype, '.jpg')
        name = '%s_%s_%d%s' % (stamp, rec, i + 1, ext)
        with open(os.path.join(IMAGE_DIR, name), 'wb') as f:
            f.write(data)
        files.append(IMAGE_DIR_NAME + '/' + name)
    return files


def inline_images(body):
    """把请求里的答题图网址换成图片内容，返回 (请求内容, 发给模型的图片张数)。
    请求里可以带 x_split（每张图横切成几条，默认 1 = 不切），转发前去掉"""
    payload = json.loads(body.decode('utf-8'))
    n = int(payload.pop('x_split', 1) or 1)
    count = 0
    for msg in payload.get('messages') or []:
        content = msg.get('content')
        if not isinstance(content, list):
            continue
        new = []
        for part in content:
            iu = part.get('image_url') if isinstance(part, dict) and part.get('type') == 'image_url' else None
            url = (iu or {}).get('url') or ''
            if iu and (url.startswith(('http://', 'https://')) or (url.startswith('data:image/') and ';base64,' in url)):
                for s in strips(url, n):
                    new.append({**part, 'image_url': {**iu, 'url': s}})
                    count += 1
            else:
                new.append(part)
        msg['content'] = new
    return payload, count


class Handler(BaseHTTPRequestHandler):
    server_version = 'HaoyuejuanGraderProxy/1.0'

    def log_message(self, fmt, *args):
        pass  # 不打印默认的访问日志

    def _origin_ok(self):
        origin = self.headers.get('Origin')
        return origin is None or origin in ALLOWED_ORIGINS

    def _cors(self):
        origin = self.headers.get('Origin')
        if origin in ALLOWED_ORIGINS:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Access-Control-Max-Age', '600')

    def _send(self, status, body, ctype='application/json; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(status)
        self._cors()
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False))

    def do_OPTIONS(self):
        if not self._origin_ok():
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(204)
        self._cors()
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        if not self._origin_ok():
            return self._json(403, {'error': 'origin not allowed'})
        path = self.path.split('?')[0]
        if path == '/ping':
            try:
                ver = grader_script()[1]
            except OSError:
                ver = ''
            return self._json(200, {'ok': True, 'logCount': len(_entries), 'ver': ver})
        if path == '/grader.js':
            try:
                return self._send(200, grader_script()[0], 'application/javascript; charset=utf-8')
            except OSError as e:
                return self._json(500, {'error': str(e)})
        if path == '/log.html':  # 面板上"打开审阅页"按钮打开的就是这个，每次现生成，总是最新的
            with _lock:
                page = build_html()
            return self._send(200, page, 'text/html; charset=utf-8')
        m = re.match(r'^/(?:img|%s)/([\w.\-]+)$' % IMAGE_DIR_NAME, path)  # 面板和审阅页里的原图
        if m:
            fp = os.path.join(IMAGE_DIR, m.group(1))
            if os.path.isfile(fp):
                with open(fp, 'rb') as f:
                    ext = os.path.splitext(fp)[1].lower()
                    return self._send(200, f.read(), {'.png': 'image/png', '.webp': 'image/webp'}.get(ext, 'image/jpeg'))
        return self._json(404, {'error': 'not found'})

    def do_POST(self):
        if not self._origin_ok():
            return self._json(403, {'error': 'origin not allowed'})
        path = self.path.split('?')[0]
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else b''
        if path == '/v1/chat/completions':
            return self._forward(body)
        if path == '/log':
            return self._save_log(body)
        if path == '/count':  # 按格子数这篇写到第几格
            return self._count(body)
        if path == '/probe':  # 测试用：只下载答题图，返回尺寸，不调模型
            return self._probe(body)
        return self._json(404, {'error': 'not found'})

    def _count(self, body):
        try:
            urls = json.loads(body.decode('utf-8')).get('urls') or []
            return self._json(200, {'ok': True, 'cells': grid_cells(urls)})
        except urlerror.HTTPError as e:
            detail = ' '.join(e.read()[:400].decode('utf-8', 'replace').split())
            return self._json(502, {'error': '答题图链接已过期，请按 F5 刷新阅卷页面' if 'expired' in detail.lower() else 'HTTP %s：%s' % (e.code, detail[:200])})
        except Exception as e:
            return self._json(502, {'error': str(e)})

    def _probe(self, body):
        try:
            urls = json.loads(body.decode('utf-8')).get('urls') or []
            out = []
            for i, u in enumerate(urls):
                data, ctype = raw_image(u)
                size = None
                if Image is not None:
                    im = Image.open(io.BytesIO(data))
                    size = [im.width, im.height]
                item = {'bytes': len(data), 'type': ctype, 'size': size}
                if PROBE_DIR:  # 开发测试时设了环境变量 HY_PROBE_DIR 才会存
                    os.makedirs(PROBE_DIR, exist_ok=True)
                    name = '%s_%d.png' % (re.sub(r'[^0-9A-Za-z]', '', os.path.splitext(os.path.basename(urlparse(u).path))[0]) or 'img', i + 1)
                    with open(os.path.join(PROBE_DIR, name), 'wb') as f:
                        f.write(data)
                    item['saved'] = name
                out.append(item)
            return self._json(200, {'ok': True, 'images': out})
        except urlerror.HTTPError as e:
            detail = ' '.join(e.read()[:400].decode('utf-8', 'replace').split())
            return self._json(502, {'error': 'HTTP %s：%s' % (e.code, detail)})
        except Exception as e:
            return self._json(502, {'error': str(e)})

    def _forward(self, body):
        t0 = time.time()
        try:
            payload, n_img = inline_images(body)
        except urlerror.HTTPError as e:
            detail = ' '.join(e.read()[:600].decode('utf-8', 'replace').split())
            log('[下载答题图失败] HTTP %s  %s' % (e.code, detail))
            msg = ('答题图链接已过期，请按 F5 刷新阅卷页面后重新加载脚本' if 'expired' in detail.lower()
                   else '下载答题图失败（HTTP %s）：%s' % (e.code, detail[:200]))
            return self._json(502, {'error': {'message': msg}})
        except Exception as e:
            log('[下载答题图失败] %s' % e)
            return self._json(502, {'error': {'message': '下载答题图失败：%s' % e}})
        if MODEL_OVERRIDE:   # 软件「设置」里选了模型：网页面板里写的是哪个，都换成它
            payload['model'] = MODEL_OVERRIDE
        model = payload.get('model') or ''
        if model not in MODELS:
            return self._json(400, {'error': {'message': '转发程序不认得模型 %s（见 haoyuejuan_proxy.py 的 MODELS）' % model}})
        base, key = MODELS[model]
        if not (base and key):
            log('[没有 API Key] 请打开 AI阅卷助手，在「设置」里填好接口地址和 API Key')
            return self._json(401, {'error': {'message': '还没有 API Key：请打开「AI阅卷助手」，在「设置」里填好接口地址和 API Key'}})
        req = urlrequest.Request(
            base + '/chat/completions', data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            method='POST', headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        try:
            with urlrequest.urlopen(req, timeout=UPSTREAM_TIMEOUT) as resp:
                status, data = resp.status, resp.read()
        except urlerror.HTTPError as e:
            status, data = e.code, e.read()
        except Exception as e:
            log('[转发失败] %s：%s' % (model, e))
            return self._json(502, {'error': {'message': '本地转发程序连不上大模型接口：%s' % e}})
        log('%s 返回 %s（%d 张图），用时 %.1f 秒' % (model, status, n_img, time.time() - t0))
        if status >= 400:
            log('  错误内容：%s' % data[:300].decode('utf-8', 'replace'))
        self._send(status, data)

    def _save_log(self, body):
        try:
            entry = json.loads(body.decode('utf-8'))
        except ValueError:
            return self._json(400, {'error': 'bad json'})
        actual_model(entry)   # 换了模型的话，日志里记实际用的那个
        if not isinstance(entry, dict) or not entry.get('id'):
            return self._json(400, {'error': 'missing id'})
        urls = entry.pop('images', None) or []  # 网页第一次记这篇时会带上答题图，存成文件后日志里只留路径
        with _lock:
            old = dict(_entries.get(entry['id']) or {})
        if urls and not old.get('imageFiles'):  # 下载、存图在锁外面做：网络慢的时候别卡住别的请求
            try:
                entry['imageFiles'] = save_images({**old, **entry}, urls)
            except Exception as ex:
                log('[保存原图失败] 密号 %s：%s（网页会再发一次）' % ((old.get('secret') or entry.get('secret') or '?'), ex))
        with _lock:
            if entry.get('imageFiles') and (_entries.get(entry['id']) or {}).get('imageFiles'):
                entry.pop('imageFiles')  # 别的请求已经存过了
            _entries.setdefault(entry['id'], {}).update(entry)
            with open(LOG_JSONL, 'a', encoding='utf-8') as f:
                f.write(json.dumps(entry, ensure_ascii=False) + '\n')
            try:
                write_csv()
            except Exception as ex:
                log('[提示] 写 CSV 失败：%s' % ex)
            try:
                write_html()
            except Exception as ex:
                log('[提示] 写审阅页失败：%s' % ex)
        e = _entries[entry['id']]
        if set(entry) - {'id', 'finalScore', 'imageFiles'}:
            ms = '  '.join(('%s 出错' % m.get('label')) if m.get('error') else '%s %s 分%s' % (
                m.get('label'), fmt(m.get('score')), '（%s）' % m['level'] if m.get('level') else '') for m in e.get('models') or [])
            log('密号 %s  AI %s 分%s  %s' % (e.get('secret', '?'), fmt(num(e.get('aiScore'))) or '—',
                                         ('（需审核：%s）' % e['review']) if e.get('review') else '', ms))
        if entry.get('finalScore') is not None:
            d = score_diff(e)
            log('密号 %s  提交 %s 分%s' % (e.get('secret', '?'), fmt(entry['finalScore']), '' if d is None else '（AI %s，差 %s）' % (fmt(num(e.get('aiScore'))), fmt(d))))
        return self._json(200, {'ok': True, 'imageFiles': e.get('imageFiles') or []})


class Server(ThreadingHTTPServer):
    # Windows 默认允许两个程序占同一个端口：重复启动时第二个也"启动成功"，网页的请求会乱分给两个程序。
    # 这里改成独占端口：已经开着一个，再启动就直接报"端口被占用"
    allow_reuse_address = os.name != 'nt'

    def server_bind(self):
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def start():
    """读已有日志、占好端口，返回 server（由调用方 serve_forever）。端口被占用时抛 OSError"""
    load_existing_log()
    server = Server((HOST, PORT), Handler)
    log('阅小二作文 AI 阅卷转发程序已启动：http://%s:%d' % (HOST, PORT))
    try:
        log('面板脚本版本：%s（网页上的面板和它对不上时，网页顶上会出现红色提示，请按 F5 刷新）' % grader_script()[1])
    except OSError:
        pass
    log('模型：%s' % '、'.join(MODELS))
    log('日志：%s（已有 %d 篇）；带原图的审阅页：%s' % (LOG_CSV, len(_entries), LOG_HTML))
    log('按格子数字数：%s' % ('已启用' if np is not None and Image is not None else '没装 numpy/Pillow，改用 AI 抄写的字数'))
    try:
        write_csv()
        write_html()
    except Exception as ex:
        log('[提示] 写日志文件失败：%s' % ex)
    return server


def use_app_settings():
    """单独运行（开发调试用）时：接口地址、Key、模型，还有记录的存放位置，都和「AI阅卷助手」软件用同一份（不往源码文件夹里写学生的数据）"""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'yuejuan-app'))
    import core
    if not core.run_alone('haoyuejuan', sys.modules[__name__]):
        log('还没有 API Key：请打开「AI阅卷助手」，在「设置」里填好接口地址和 API Key，再重新运行')


def main():
    use_app_settings()
    try:
        server = start()
    except OSError as e:
        log('启动失败：端口 %d 可能已被占用（是不是已经开着一个转发程序？）%s' % (PORT, e))
        input('按回车退出')
        return
    log('改卷期间不要关这个窗口，Ctrl+C 退出')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log('已退出')


if __name__ == '__main__':
    main()
