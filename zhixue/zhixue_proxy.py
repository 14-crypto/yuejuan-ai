# -*- coding: utf-8 -*-
"""
智学网 AI 阅卷本地转发程序（配合 zhixue_grader.js 使用）

为什么需要它：
  1. 大模型接口一般不允许网页跨域请求，阅卷网页里的脚本没法直接调它；
  2. 智学网的答题图放在阿里云 OSS 上，也不允许网页跨域读取，脚本拿不到图片内容。
  所以网页脚本只把答题图的链接发过来，由本程序下载图片、放大，再加上 API key 转给大模型。
  API key 不写在本文件里，也不会出现在网页中：用 AI阅卷助手「设置」里填的那一把。

它还负责：
  - 把每份卷子每道题的识别结果和分数写进 zhixue_log.csv（Excel 可直接打开）和 zhixue_log.jsonl；
    每道题另外单独一份 zhixue_log_<题块>.csv（比如 zhixue_log_19.csv）
  - 把每份卷子的答题原图存进 zhixue_images 文件夹，并生成带原图的网页版日志：每道题一个 zhixue_log_<题块>.html，
    zhixue_log.html 是最近在改的那道题（双击用浏览器打开）；解答题每份一屏，左边原图、右边 AI 识别结果
  - 提供 /grader.js，网页控制台用一行代码就能加载阅卷脚本
  - 审阅页上点某份的"进度"时，把"跳到哪份"转给阅卷页面（审阅页 POST /cmd，阅卷页面每 1.5 秒 GET /cmd 取走）

平时由 AI阅卷助手 启动（窗口里选网站、点启动，调的是下面的 start()）。
开发时也可以单独运行：双击 start_zhixue_proxy.bat（或 python zhixue_proxy.py），改卷期间窗口不要关，Ctrl+C 退出。
端口是 8766，和新教育那个工具（8765）错开，两个可以同时开。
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
from urllib.parse import parse_qs, quote, urlparse

try:
    from PIL import Image
except ImportError:  # 没装 Pillow 就不放大，直接用原图
    Image = None

# ================= 配置 =================
# 认得哪些模型：名字 -> (接口地址, key)。网页脚本 zhixue_grader.js 里 CONFIG.MODELS 的 id 要和这里的名字一样
# 接口地址、API Key、模型都不写在这里：在 AI阅卷助手 里运行时，由软件把「设置」里填的交进来（aiconf.apply）；
# 单独运行（开发调试）时，main() 去读软件「设置」里的那一份（use_app_settings）。地址是带版本号的那一层，后面直接接 /chat/completions
MODELS = {
    'deepseek-v4.1-flash': ('', ''),
    'gpt-6-luna': ('', ''),
    'gpt-6-sol': ('', ''),
    'gpt-5.6-sol': ('', ''),  # 太慢，备用
}
MODEL_OVERRIDE = ''   # AI阅卷助手「设置」里选的模型（软件交进来）：转发时把网页面板请求里的 model 换成它；空 = 照网页写的
HOST = '127.0.0.1'
PORT = 8766
# 只接受这些网页发来的请求，防止别的网站借用你的 key
ALLOWED_ORIGINS = {
    'https://www.zhixue.com',
    'https://zhixue.com',
    # 本程序自己提供的审阅页 /log.html（点"进度"跳转时要发 POST /cmd）
    'http://127.0.0.1:%d' % PORT,
    'http://localhost:%d' % PORT,
}
# 只替网页下载这些网站上的答题图
IMAGE_HOST_SUFFIXES = ('.aliyuncs.com', '.zhixue.com')
# 各模型的答题图放大倍数（需要 Pillow）。GPT 看原图就够，放大反而慢很多
# （实测 gpt-6-sol：原图 8～15 秒，放大 2 倍 25～50 秒）；没列出的模型用原图
IMAGE_UPSCALE = {'deepseek-v4.1-flash': 2}
IMAGE_TIMEOUT = 30      # 下载答题图的超时（秒）
UPSTREAM_TIMEOUT = 180  # 等大模型返回的超时（秒）
# =======================================

HERE = os.path.dirname(os.path.abspath(__file__))
JS_FILE = os.path.join(HERE, 'zhixue_grader.js')

# 面板版本自检：面板脚本是网页打开时从本程序取的一份。软件更新了（换了 exe、改了评分规则）而网页没刷新，页面上跑的还是旧面板，
# 旧规则会接着改学生的卷子。所以交给网页的脚本后面多带一小段（WATCH_JS）：每 30 秒问一次 /ping 里的面板版本，对不上就在页面顶上挂一条红色提示，
# 让老师按 F5 刷新，并让正在运行的阅卷先暂停。面板版本 = 交出去的脚本内容的指纹（改一个字就变）。四个转发程序都有这一套（只有实验的面板里是自带的）。
WATCH_NAME = '__zxGrader'   # 面板脚本挂在 window 上的名字（发现是旧面板时要用它暂停）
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


LOG_JSONL = os.path.join(HERE, 'zhixue_log.jsonl')
LOG_CSV = os.path.join(HERE, 'zhixue_log.csv')
LOG_HTML = os.path.join(HERE, 'zhixue_log.html')
IMAGE_DIR_NAME = 'zhixue_images'  # 每份卷子的答题原图存在这里（学生的答题卡，别外传，改完可以删）
IMAGE_DIR = os.path.join(HERE, IMAGE_DIR_NAME)

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

_lock = threading.Lock()
_entries = {}  # 卷子 id -> 日志条目（dict 保持首次出现的顺序）

# 审阅页发来、等阅卷页面来取的"跳到某一份"命令
_cmd_lock = threading.Lock()
_cmd = {}             # 'pending' -> {'jump': {...}, 't': 发出时间}
_last_poll = [0.0]    # 阅卷页面最近一次来取命令的时间（据此判断阅卷页面上的脚本开没开）
CMD_TTL = 20          # 命令多少秒内没被取走就作废


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def actual_model(entry):
    """软件「设置」里换了模型时，网页面板记日志用的还是它脚本里写的模型名（比如 DeepSeek）：改成实际用的那个"""
    if MODEL_OVERRIDE and isinstance(entry, dict):
        ms = list(entry.get('models') or []) + ([entry['judge']] if isinstance(entry.get('judge'), dict) else [])
        for m in ms:
            if isinstance(m, dict) and m.get('id') and m['id'] != MODEL_OVERRIDE:
                m['id'] = m['label'] = MODEL_OVERRIDE
    return entry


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


def yes_no(v):
    if v is True:
        return '是'
    if v is False:
        return '否'
    return ''


def entry_models(e):
    """各模型的识别结果（含裁判）；只有一个模型时期的旧日志当成 DeepSeek 的结果"""
    ms = e.get('models') or [{'label': 'DeepSeek', 'blanks': e.get('blanks') or [], 'reason': e.get('reason', '')}]
    return ms + ([e['judge']] if e.get('judge') else [])


def needs_review(e):
    if 'review' in e:
        return bool(e.get('review'))
    return e.get('agree') is False or bool(e.get('unclear'))


def block_file_part(block):
    """题块名变成文件名里能用的样子：12~14 → 12-14"""
    return re.sub(r'[^0-9A-Za-z]+', '-', block or '').strip('-') or 'x'


def blocks_by_recent():
    """日志里出现过的题块，最近在改的排在前面"""
    last = {}
    for e in _entries.values():
        b, t = e.get('block') or '', e.get('time') or ''
        if b not in last or t > last[b]:
            last[b] = t
    return sorted(last, key=lambda b: last[b], reverse=True)


def is_solution(entries):
    """解答题（按给分点给分，审阅页每份一屏）：网页记了各给分点的 key，或者给分点名字像 19(1)"""
    for e in entries:
        if e.get('key'):
            return True
        for m in entry_models(e):
            if any('(' in str(b.get('no', '')) for b in m.get('blanks') or []):
                return True
    return False


def write_csv(block=None):
    """总的 zhixue_log.csv（所有题）+ 每道题单独一份 zhixue_log_<题块>.csv；block 给了就只更新这道题的那份"""
    write_csv_file(LOG_CSV, list(_entries.values()))
    for b in ([block] if block is not None else blocks_by_recent()):
        write_csv_file(os.path.join(HERE, 'zhixue_log_%s.csv' % block_file_part(b)), [e for e in _entries.values() if e.get('block') == b])


def write_csv_file(path, entries):
    nos, labels = [], []  # 所有出现过的题号、模型，按出现顺序
    for e in entries:
        for m in entry_models(e):
            if m.get('label') not in labels:
                labels.append(m.get('label'))
            for b in m.get('blanks') or []:
                if b.get('no') not in nos:
                    nos.append(b.get('no'))
    header = (['题块', '进度', '时间', '图片ID', '原图', '模式', 'AI分', '提交分', '前两模型一致', '分歧题号', '定分方式', '需人工审核']
              + [c for no in nos for c in ['第%s题%s%s' % (no, lb, kind) for lb in labels for kind in ('识别', '对错')] + ['第%s题最终' % no]]
              + ['%s说明' % lb for lb in labels] + ['备注'])
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        for e in entries:
            by_label = {m.get('label'): m for m in entry_models(e)}
            final = e.get('finalScore')
            files = e.get('imageFiles') or []
            # Excel 里点"看图"就能打开原图
            link = ('=HYPERLINK("%s","看图")' % os.path.join(HERE, *files[0].split('/'))) if files else ''
            row = [e.get('block', ''), e.get('progress', ''), e.get('time', ''), e.get('imageId', ''), link, e.get('mode', ''),
                   '' if e.get('aiScore') is None else e.get('aiScore'), '' if final is None else final,
                   yes_no(e.get('agree')), '、'.join(e.get('disputed') or []), e.get('how', ''),
                   (e.get('review') or '是') if needs_review(e) else '']
            for no in nos:
                for lb in labels:
                    m = by_label.get(lb) or {}
                    b = next((x for x in m.get('blanks') or [] if x.get('no') == no), {})
                    ok = b.get('correct')
                    row += ['出错' if m.get('error') else b.get('read', ''), '对' if ok is True else '错' if ok is False else '']
                fin = next((x for x in e.get('final') or [] if x.get('no') == no), None)
                row += ['' if fin is None else ('对' if fin.get('correct') else '错')]
            row += [('出错：' + m['error']) if m.get('error') else m.get('reason', '')
                    for m in (by_label.get(lb) or {} for lb in labels)]
            row += [e.get('note', '')]
            w.writerow(row)
    try:
        os.replace(tmp, path)
    except PermissionError:
        log('[提示] %s 被占用（可能正在 Excel 里打开），这次没更新；zhixue_log.jsonl 照常记录' % os.path.basename(path))


HTML_HEAD = '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>智学网 AI 阅卷日志</title>
<style>
body{font:14px/1.6 "Microsoft YaHei",-apple-system,sans-serif;margin:0;background:#f4f6f9;color:#222}
.bar{position:sticky;top:0;z-index:1;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 16px;background:#fff;border-bottom:1px solid #e3e8ef}
.bar b{font-size:16px;margin-right:8px}
.bar button{font:inherit;padding:2px 12px;border:1px solid #c8d0dc;border-radius:4px;background:#fff;cursor:pointer}
.bar button.on{background:#15a589;border-color:#15a589;color:#fff}
.list{padding:4px 16px 24px}
.card{background:#fff;border:1px solid #e3e8ef;border-radius:8px;padding:10px 12px;margin:10px 0}
.card.review{border-color:#ffb37a;background:#fffaf5}
.card.diff{border-color:#f0c24b;background:#fffdf3}
.head{display:flex;flex-wrap:wrap;gap:12px;align-items:baseline}
.score{font-size:20px;font-weight:700;color:#15a589}
.tag{padding:0 6px;border-radius:3px;background:#eef8f5;color:#138a73}
.tag.bad{background:#fff1e6;color:#c2410c}
.pic{display:block;max-width:100%;margin-top:8px;border:1px solid #ddd}
table{border-collapse:collapse;margin-top:8px}
th,td{border:1px solid #e3e8ef;padding:3px 10px;text-align:left}
th{background:#f7f9fc}
tr.dispute td{background:#fff1e6}
.ok{color:#19a15f}.bad{color:#d4380d}.muted{color:#888}
a.jump{color:#1f6fff;cursor:pointer;text-decoration:underline dotted;text-underline-offset:3px}
a.jump:hover{text-decoration:underline}
.toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);max-width:90%;padding:8px 16px;border-radius:6px;
  background:#15a589;color:#fff;box-shadow:0 4px 16px rgba(0,0,0,.18);opacity:0;pointer-events:none;transition:opacity .2s}
.toast.show{opacity:1}
.toast.bad{background:#d4380d}
.btab{padding:1px 12px;border:1px solid #c8d0dc;border-radius:14px;color:#333;text-decoration:none;white-space:nowrap}
.btab.on{background:#1f6fff;border-color:#1f6fff;color:#fff}
/* 解答题：每份一屏，左边答题图按屏幕高度缩放（不用滑动就能看全），右边是 AI 的识别结果 */
.list.sol .card{display:flex;gap:18px;align-items:stretch;height:calc(100vh - var(--bar, 52px) - 20px);box-sizing:border-box;
  margin:10px 0;scroll-margin-top:calc(var(--bar, 52px) + 10px)}
.solpic{flex:none;display:block;height:100%;cursor:zoom-in}
.solpic img{display:block;height:100%;width:auto;max-width:62vw;object-fit:contain;object-position:left top;border:1px solid #ddd;background:#fff}
.info{flex:1;min-width:0;overflow:auto;padding-right:4px}
.info .big{font-size:32px;font-weight:700;color:#15a589;line-height:1.2}
.info .of{color:#888}
.info .line{margin:6px 0}
.items{width:100%;margin-top:10px}
.items td{vertical-align:top}
.items th,.items td.no{white-space:nowrap}
.items td.res{white-space:nowrap;text-align:center;font-weight:700;font-size:16px}
.items td.res small{display:block;font-weight:400;font-size:12px}
.items .note{color:#888;font-size:12px}
</style></head><body>
'''

HTML_TAIL = '''<script>
(function () {
  // 筛选：记在网址 # 后面，刷新后保持
  function apply(f) {
    document.querySelectorAll('.card').forEach(function (c) {
      c.style.display = (f === 'all' || c.getAttribute('data-flag').indexOf(f) >= 0) ? '' : 'none';
    });
    document.querySelectorAll('button[data-f]').forEach(function (x) { x.classList.toggle('on', x.getAttribute('data-f') === f); });
    if (location.hash.slice(1) !== f) history.replaceState(null, '', '#' + f);
  }
  document.querySelectorAll('button[data-f]').forEach(function (b) {
    b.onclick = function () { apply(b.getAttribute('data-f')); };
  });
  apply(location.hash.slice(1) || 'all');
  // 刷新 / 自动刷新（刷新后回到原来的滚动位置）
  function reload() {
    try { sessionStorage.setItem('zxlog.y', String(window.scrollY)); } catch (e) {}
    location.reload();
  }
  try {
    var y = sessionStorage.getItem('zxlog.y');
    if (y) { window.scrollTo(0, +y); sessionStorage.removeItem('zxlog.y'); }
  } catch (e) {}
  document.getElementById('reload').onclick = reload;
  var auto = document.getElementById('auto');
  try { auto.checked = localStorage.getItem('zxlog.auto') === '1'; } catch (e) {}
  auto.onchange = function () { try { localStorage.setItem('zxlog.auto', auto.checked ? '1' : '0'); } catch (e) {} };
  setInterval(function () { if (auto.checked) reload(); }, 30000);
  // 点卡片上蓝色的"进度"：经本地转发程序通知阅卷页面跳到这份（回评）
  var toastTimer;
  function toast(msg, bad) {
    var t = document.getElementById('toast');
    t.textContent = msg;
    t.className = 'toast show' + (bad ? ' bad' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.className = 'toast'; }, 6000);
  }
  document.addEventListener('click', function (ev) {
    var a = ev.target.closest && ev.target.closest('a.jump');
    if (!a) return;
    ev.preventDefault();
    if (location.protocol === 'file:') {
      toast('这个页面是直接双击文件打开的，不能跳转。请点阅卷面板上的“📄 打开审阅页”，在打开的页面里点', true);
      return;
    }
    var prog = a.getAttribute('data-progress');
    fetch('/cmd', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ jump: { id: a.getAttribute('data-id') } }) })
      .then(function (r) { return r.json(); })
      .then(function (res) {
        if (res.error) return toast('跳不过去：' + res.error, true);
        if (!res.graderAlive) return toast('阅卷页面上的 AI 阅卷脚本没在运行（或者还是旧版本），跳不过去。先在阅卷页面加载脚本再点', true);
        toast('已通知阅卷页面跳到进度 ' + prog + ' 那份，切到阅卷标签页就能看到');
        try { if (window.opener) window.opener.focus(); } catch (e) {}
      })
      .catch(function () { toast('连不上本地转发程序（黑色窗口是不是关了？）', true); });
  });
  // 顶部工具栏的高度：解答题每份一屏的高度要扣掉它
  var bar = document.querySelector('.bar');
  function setBar() { document.documentElement.style.setProperty('--bar', bar.offsetHeight + 'px'); }
  setBar();
  window.addEventListener('resize', setBar);
  // 解答题：↑↓（或 PageUp/PageDown、j/k）一份一份地翻
  if (document.querySelector('.list.sol')) {
    document.addEventListener('keydown', function (ev) {
      var step = { ArrowDown: 1, PageDown: 1, j: 1, ArrowUp: -1, PageUp: -1, k: -1 }[ev.key];
      if (!step || (ev.target.closest && ev.target.closest('input, textarea, select'))) return;
      var cs = Array.prototype.filter.call(document.querySelectorAll('.card'), function (c) { return c.style.display !== 'none'; });
      if (!cs.length) return;
      var top = bar.offsetHeight, i = cs.length - 1;
      for (var n = 0; n < cs.length; n++) { if (cs[n].getBoundingClientRect().bottom > top + 60) { i = n; break; } }
      ev.preventDefault();
      cs[Math.max(0, Math.min(cs.length - 1, i + step))].scrollIntoView({ block: 'start' });
    });
  }
})();
</script></body></html>
'''


def _verdict(e, esc):
    if needs_review(e):
        return '<span class="tag bad">需人工审核：%s</span>' % esc(e.get('review') or '模型判断不一致')
    if e.get('how'):
        return '<span class="tag%s">%s</span>' % ('' if e.get('agree') else ' bad', esc(e['how']))
    return ''


def _progress_link(e, esc):
    prog = esc(str(e.get('progress', '')))
    if e.get('finalScore') is not None:  # 交过分的才在平台的阅卷记录里，才能跳过去
        return '<a class="jump" data-id="%s" data-progress="%s" title="在阅卷页面上跳到这份（回评）">进度 %s</a>' % (esc(e['id']), prog, prog)
    return '进度 ' + prog


def _notes(e, ms, esc):
    notes = [('%s 出错：%s' % (m.get('label'), m['error'])) if m.get('error') else ('%s：%s' % (m.get('label'), m['reason']) if m.get('reason') else '')
             for m in ms] + [('备注：' + e['note']) if e.get('note') else '']
    return esc('　'.join(n for n in notes if n))


def _card_blank(e, esc, cls, flags):
    """填空题的卡片（原来的样子）：原图在上，各模型的识别表在下"""
    ms = entry_models(e)
    ai, final = e.get('aiScore'), e.get('finalScore')
    pics = ''.join('<img class="pic" loading="lazy" src="%s">' % esc(f) for f in e.get('imageFiles') or []) \
        or '<div class="muted">（这份没有保存原图）</div>'
    nos = next((m.get('blanks') for m in ms if m.get('blanks')), None) or []
    nos = [b.get('no') for b in nos]
    fin = {b.get('no'): b for b in e.get('final') or []}
    rows = []
    for no in nos:
        cells = []
        for m in ms:
            if m.get('error'):
                cells.append('<td class="bad">出错</td>')
                continue
            b = next((x for x in m.get('blanks') or [] if x.get('no') == no), None)
            if not b:
                cells.append('<td></td>')
                continue
            c = b.get('correct')  # None：写法特殊，脚本判不了，交给老师
            tip = '；'.join(x for x in (b.get('note') or '', ('划掉的：' + b['crossed']) if b.get('crossed') else '') if x)
            cells.append('<td%s>%s <span class="%s">%s</span></td>' % (
                ' title="%s"' % esc(tip) if tip else '', esc(b.get('read') or '（空）'), 'ok' if c else 'bad',
                '✓' if c is True else '✗' if c is False else '？'))
        f = fin.get(no)
        cells.append('<td><b class="%s">%s</b></td>' % ('ok' if f and f.get('correct') else 'bad', ('对' if f.get('correct') else '错') if f else ''))
        rows.append('<tr%s><td>%s</td>%s</tr>' % (' class="dispute"' if no in (e.get('disputed') or []) else '', esc(no), ''.join(cells)))
    table = ('<table><tr><th>题号</th>%s<th>最终</th></tr>%s</table>' % (
        ''.join('<th>%s%s</th>' % ('裁判 ' if m is e.get('judge') else '', esc(m.get('label', ''))) for m in ms), ''.join(rows))) if rows else ''
    return ('<div class="card%s" data-flag="%s"><div class="head"><b>%s</b><span class="muted">%s</span><span>第 %s 题</span>'
            '<span>AI <span class="score">%s</span> 分</span>%s%s</div>%s%s<div class="muted">%s</div></div>') % (
        cls, flags, _progress_link(e, esc), esc(e.get('time', '')), esc(e.get('block', '')),
        '—' if ai is None else esc(str(ai)), '' if final is None else '<span>提交 <b>%s</b> 分</span>' % esc(str(final)),
        _verdict(e, esc), pics, table, _notes(e, ms, esc))


def _card_solution(e, esc, cls, flags, bkey=None):
    """解答题的卡片：一份一屏，左边答题图（按屏幕高度缩放），右边每个给分点的标准答案、AI 读到的、判定和得分"""
    ms = entry_models(e)
    ai, final = e.get('aiScore'), e.get('finalScore')
    key = {k.get('no'): k for k in e.get('key') or bkey or []}  # 旧记录没记 key，就借同一道题别的记录里的
    first = next((m for m in ms if not m.get('error') and m.get('blanks')), None)
    nos = [b.get('no') for b in first.get('blanks')] if first else list(key)
    fin = {b.get('no'): b for b in e.get('final') or []}
    full = sum(k.get('points') or 0 for k in key.values())
    rows = []
    for no in nos:
        k = key.get(no, {})
        reads = []
        for m in ms:
            b = None if m.get('error') else next((x for x in m.get('blanks') or [] if x.get('no') == no), None)
            if b:
                reads.append((m, b))
        f = fin.get(no)
        c = f.get('correct') if f else (reads[-1][1].get('correct') if reads else None)
        pts = k.get('points')
        read_html = '<br>'.join(
            ('<span class="muted">%s：</span>' % esc(m.get('label')) if len(reads) > 1 else '')
            + (esc(b['read']) if b.get('read') else '<span class="muted">（没写）</span>')
            + (' <span class="muted">（划掉的：%s）</span>' % esc(b['crossed']) if b.get('crossed') else '')
            for m, b in reads) or '<span class="muted">—</span>'
        note = next((b.get('note') for m, b in reversed(reads) if b.get('note') and b.get('note') != '没写'), '')
        got = '' if c is None or pts is None else '%s 分' % (pts if c else 0)
        rows.append('<tr%s><td class="no"><b>%s</b>%s</td><td>%s</td><td>%s%s</td><td class="res %s">%s<small>%s</small></td></tr>' % (
            ' class="dispute"' if no in (e.get('disputed') or []) else '', esc(no),
            '<br><span class="muted">%s 分</span>' % pts if pts is not None else '', esc(k.get('answer') or ''),
            read_html, '<div class="note">%s</div>' % esc(note) if note else '',
            'ok' if c else 'bad', '✓' if c is True else '✗' if c is False else '？', esc(got)))
    files = e.get('imageFiles') or []
    pic = ('<a class="solpic" href="%s" target="_blank" title="点开看原图"><img src="%s" loading="lazy"></a>' % (esc(files[0]), esc(files[0]))) \
        if files else '<div class="solpic muted" style="width:40%">（这份没有保存原图）</div>'
    return ('<div class="card%s" data-flag="%s">%s<div class="info">'
            '<div class="head"><b>%s</b><span class="muted">%s</span><span>第 %s 题</span></div>'
            '<div class="line">AI <span class="big">%s</span><span class="of">%s</span> 分　%s</div>'
            '<div class="line">%s</div>'
            '<table class="items"><tr><th>给分点</th><th>标准答案</th><th>AI 读到的</th><th>判定</th></tr>%s</table>'
            '<div class="line muted">%s</div></div></div>') % (
        cls, flags, pic, _progress_link(e, esc), esc(e.get('time', '')), esc(e.get('block', '')),
        '—' if ai is None else esc(str(ai)), (' / %d' % full) if full else '',
        '提交 <b>%s</b> 分' % esc(str(final)) if final is not None else '<span class="muted">还没提交</span>',
        _verdict(e, esc), ''.join(rows),
        esc('　'.join(x for x in [('%s 出错：%s' % (m.get('label'), m['error'])) for m in ms if m.get('error')] + [('备注：' + e['note']) if e.get('note') else ''] if x)))


def build_html(block=None, static=False):
    """带原图的网页版日志，每道题分开：只显示 block 这道题（没给就是最近在改的那道），最新的在最上面。
    填空题每份一张卡片（原图在上、识别表在下）；解答题每份一屏（左图右结果）。
    static=True 是写成本地文件用的：顶部切换题目的链接指向各题的 html 文件"""
    esc = html.escape
    blocks = blocks_by_recent()
    if block not in blocks:
        block = blocks[0] if blocks else ''
    entries = [e for e in reversed(list(_entries.values())) if (e.get('block') or '') == block]
    sol = is_solution(entries)
    bkey = next((e.get('key') for e in entries if e.get('key')), None)  # 这道题各给分点的分值、标准答案
    cards, counts = [], {'review': 0, 'judge': 0, 'diff': 0}
    for e in entries:
        review = needs_review(e)
        judged = bool(e.get('judge')) and not review
        ai, final = e.get('aiScore'), e.get('finalScore')
        diff = final is not None and ai is not None and str(final) != str(ai)
        flags = ' '.join(f for f, on in (('review', review), ('judge', judged), ('diff', diff)) if on)
        for f in flags.split():
            counts[f] += 1
        cls = (' review' if review else '') + (' diff' if diff else '')
        cards.append(_card_solution(e, esc, cls, flags, bkey) if sol else _card_blank(e, esc, cls, flags))
    n_by = {}
    for e in _entries.values():
        n_by[e.get('block') or ''] = n_by.get(e.get('block') or '', 0) + 1
    link = (lambda b: 'zhixue_log_%s.html' % block_file_part(b)) if static else (lambda b: 'log.html?block=' + quote(b))
    tabs = ''.join('<a class="btab%s" href="%s">第 %s 题 · %d 份</a>' % (' on' if b == block else '', esc(link(b)), esc(b), n_by.get(b, 0))
                   for b in blocks)
    hint = '↑↓ 键一份份翻 · 点图看原图 · 点蓝色“进度”在阅卷页面上跳到那份' if sol else '点蓝色的“进度”可以在阅卷页面上跳到那份'
    bar = ('<div class="bar"><b>智学网 AI 阅卷日志</b>%s<span class="muted">%d 份 · %s 生成</span>'
           '<button data-f="all">全部</button><button data-f="review">需人工审核 %d</button>'
           '<button data-f="judge">裁判定分 %d</button><button data-f="diff">提交分≠AI %d</button>'
           '<span class="muted" style="margin-left:auto">%s</span><button id="reload">刷新</button>'
           '<label><input type="checkbox" id="auto"> 每 30 秒自动刷新</label></div>') % (
               tabs, len(entries), time.strftime('%H:%M:%S'), counts['review'], counts['judge'], counts['diff'], hint)
    return HTML_HEAD + bar + '<div class="list%s">' % (' sol' if sol else '') + '\n'.join(cards) \
        + '</div><div id="toast" class="toast"></div>' + HTML_TAIL


def write_html(block=None):
    """每道题一个网页版日志 zhixue_log_<题块>.html；zhixue_log.html 是最近在改的那道题。block 给了就只更新这道题"""
    blocks = blocks_by_recent()
    for b in ([block] if block is not None else blocks):
        page = build_html(b, static=True)
        for name in ['zhixue_log_%s.html' % block_file_part(b)] + (['zhixue_log.html'] if blocks and b == blocks[0] else []):
            path = os.path.join(HERE, name)
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                f.write(page)
            os.replace(path + '.tmp', path)


def to_data_url(data, ctype, scale):
    """按倍数放大图片（手写小字更容易认）后转成 data URL；scale 为 1 就用原图"""
    if Image is not None and scale > 1:
        try:
            im = Image.open(io.BytesIO(data)).convert('RGB')
            im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, 'JPEG', quality=92)
            data, ctype = buf.getvalue(), 'image/jpeg'
        except Exception as e:
            log('[提示] 图片放大失败，改用原图：%s' % e)
    return 'data:%s;base64,%s' % (ctype, base64.b64encode(data).decode('ascii'))


def fetch_image(url):
    """下载答题图（浏览器因为跨域拿不到）"""
    host = urlparse(url).hostname or ''
    if not host.endswith(IMAGE_HOST_SUFFIXES):
        raise ValueError('不替这个网站下载图片：' + host)
    req = urlrequest.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.zhixue.com/'})
    with urlrequest.urlopen(req, timeout=IMAGE_TIMEOUT) as resp:
        return resp.read(), (resp.headers.get('Content-Type') or 'image/jpeg').split(';')[0]


# 同一张图会被几个模型用、还要存进日志：原图和放大后的图都缓存几分钟，只下载、放大一次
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


def raw_image(url):
    """答题原图的 (内容, 类型)：
    - 网址（页面刚打开时的第一份卷子）：下载下来
    - data URL（智学网提前加载好的下一份卷子，图片已经嵌在页面里）：直接解出来"""
    def make():
        if url.startswith(('http://', 'https://')):
            return fetch_image(url)
        head, b64 = url.split(',', 1)
        return base64.b64decode(b64), head[5:].split(';')[0]
    return _cached('raw|' + hashlib.sha1(url.encode('utf-8')).hexdigest(), make)


def prepared_image(url, scale):
    """交给模型的答题图：按这个模型的倍数放大"""
    if scale <= 1 and url.startswith('data:'):
        return url  # 原图就是现成的 data URL
    return _cached('%d|' % scale + hashlib.sha1(url.encode('utf-8')).hexdigest(), lambda: to_data_url(*raw_image(url), scale))


def save_images(entry, urls):
    """把这份卷子的答题原图存进 zhixue_images，返回相对路径列表（网页版日志直接用）"""
    os.makedirs(IMAGE_DIR, exist_ok=True)
    stamp = re.sub(r'\D', '', entry.get('time') or time.strftime('%Y%m%d%H%M%S'))[:14]
    rec = re.sub(r'[^0-9A-Za-z]', '', (entry.get('imageId') or entry['id']))[:8]
    block = re.sub(r'[^0-9A-Za-z]+', '-', entry.get('block') or '')
    files = []
    for i, url in enumerate(urls):
        data, ctype = raw_image(url)
        ext = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/jpg': '.jpg', 'image/webp': '.webp'}.get(ctype, '.jpg')
        name = '%s_%s_%s%s%s' % (stamp, rec, block, '_%d' % (i + 1) if len(urls) > 1 else '', ext)
        with open(os.path.join(IMAGE_DIR, name), 'wb') as f:
            f.write(data)
        files.append(IMAGE_DIR_NAME + '/' + name)
    return files


def inline_images(body):
    """把请求里的答题图换成处理好的图片内容，返回 (请求内容, 图片张数)"""
    payload = json.loads(body.decode('utf-8'))
    scale = IMAGE_UPSCALE.get(payload.get('model'), 1)
    count = 0
    for msg in payload.get('messages') or []:
        content = msg.get('content')
        if not isinstance(content, list):
            continue
        for part in content:
            if not (isinstance(part, dict) and part.get('type') == 'image_url'):
                continue
            iu = part.get('image_url') or {}
            url = iu.get('url') or ''
            if url.startswith(('http://', 'https://')) or (url.startswith('data:image/') and ';base64,' in url):
                iu['url'] = prepared_image(url, scale)
                count += 1
    return payload, count


class Handler(BaseHTTPRequestHandler):
    server_version = 'ZhixueGraderProxy/1.0'

    def log_message(self, fmt, *args):
        pass  # 不打印默认的访问日志

    # ---------- 工具 ----------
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

    # ---------- 请求处理 ----------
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
        if path == '/cmd':  # 阅卷页面每 1.5 秒来取一次审阅页发来的命令，取走就删
            with _cmd_lock:
                _last_poll[0] = time.time()
                cmd = _cmd.pop('pending', None)
            if cmd and time.time() - cmd['t'] < CMD_TTL:
                return self._json(200, {'jump': cmd['jump']})
            return self._json(200, {})
        if path == '/log.html':  # 面板上"打开审阅页"按钮打开的就是这个（?block=19 只看第 19 题），每次现生成，总是最新的
            want = (parse_qs(urlparse(self.path).query).get('block') or [None])[0]
            with _lock:
                page = build_html(want)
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
        if path == '/cmd':
            return self._save_cmd(body)
        return self._json(404, {'error': 'not found'})

    def _save_cmd(self, body):
        """审阅页上点了某份的"进度"：记下要跳到哪份，等阅卷页面来取（跳转要用的信息从日志里查）"""
        try:
            cmd = json.loads(body.decode('utf-8'))
            want = cmd['jump']['id']
        except (ValueError, KeyError, TypeError):
            return self._json(400, {'error': '请求格式不对'})
        with _lock:
            e = _entries.get(want)
        if not e:
            return self._json(404, {'error': '日志里没有这份'})
        if e.get('finalScore') is None:
            return self._json(400, {'error': '这份还没提交过分数，平台的阅卷记录里还没有它'})
        jump = {k: e.get(k) for k in ('id', 'progress', 'imageId', 'uc', 'finalScore', 'block') if e.get(k) is not None}
        with _cmd_lock:
            alive = time.time() - _last_poll[0] < 5
            if alive:
                _cmd['pending'] = {'jump': jump, 't': time.time()}
        log('审阅页：跳到进度 %s 那份%s' % (e.get('progress', '?'), '' if alive else '（阅卷页面上的脚本没在运行，没转过去）'))
        return self._json(200, {'ok': True, 'graderAlive': alive})

    def _forward(self, body):
        t0 = time.time()
        try:
            payload, n_img = inline_images(body)
        except urlerror.HTTPError as e:
            detail = e.read()[:600].decode('utf-8', 'replace')
            log('[下载答题图失败] HTTP %s  %s' % (e.code, ' '.join(detail.split())))
            if 'expired' in detail.lower():
                msg = '答题图链接已过期，请按 F5 刷新阅卷页面后重新加载脚本'
            else:
                msg = '下载答题图失败（HTTP %s）：%s' % (e.code, ' '.join(detail.split())[:200])
            return self._json(502, {'error': {'message': msg}})
        except Exception as e:
            log('[下载答题图失败] %s' % e)
            return self._json(502, {'error': {'message': '下载答题图失败：%s' % e}})
        if MODEL_OVERRIDE:   # 软件「设置」里选了模型：网页面板里写的是哪个，都换成它
            payload['model'] = MODEL_OVERRIDE
        model = payload.get('model') or ''
        if model not in MODELS:
            return self._json(400, {'error': {'message': '转发程序不认得模型 %s（见 zhixue_proxy.py 的 MODELS）' % model}})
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
        urls = entry.pop('images', None) or []  # 网页第一次记这份时会带上答题图，存成文件后日志里只留路径
        patch = set(entry) <= {'id', 'finalScore'}  # 回评时给旧卷子补存原图、补提交分，只发这几项
        with _lock:
            old = _entries.get(entry['id']) or {}
            if urls and not old.get('imageFiles'):
                try:
                    entry['imageFiles'] = save_images({**old, **entry}, urls)
                except Exception as ex:
                    log('[提示] 保存原图失败：%s' % ex)
            _entries.setdefault(entry['id'], {}).update(entry)
            with open(LOG_JSONL, 'a', encoding='utf-8') as f:
                f.write(json.dumps(entry, ensure_ascii=False) + '\n')
            blk = _entries[entry['id']].get('block') or ''  # 只更新这份所在的那道题的 CSV 和网页
            try:
                write_csv(blk)
            except Exception as ex:
                log('[提示] 写 CSV 失败：%s' % ex)
            try:
                write_html(blk)
            except Exception as ex:
                log('[提示] 写网页版日志失败：%s' % ex)
        e = _entries[entry['id']]
        final = e.get('finalScore')
        if patch:
            log('补存 进度 %s：%s%s' % (e.get('progress', '?'), ('原图 ' + '、'.join(entry.get('imageFiles') or [])) if entry.get('imageFiles') else
                                       ('已有原图' if e.get('imageFiles') else '原图没存上'),
                                       '，提交 %s 分' % entry['finalScore'] if 'finalScore' in entry else ''))
            return self._json(200, {'ok': True, 'imageFiles': e.get('imageFiles') or []})
        parts = []
        for m in entry_models(e):
            if m.get('error'):
                parts.append('%s 出错' % m.get('label'))
            else:
                parts.append('%s[%s]' % (m.get('label'), ' '.join('%s:%s%s' % (b.get('no'), b.get('read') or '(空)', {True: '✓', False: '✗'}.get(b.get('correct'), '？'))
                                                               for b in m.get('blanks') or [])))
        verdict = ('需审核：' + (e.get('review') or '')) if needs_review(e) else (e.get('how') or '一致')
        log('进度 %s  AI %s 分（%s）%s  %s' % (e.get('progress', '?'), '—' if e.get('aiScore') is None else e.get('aiScore'),
                                         verdict, '' if final is None else '，提交 %s 分' % final, '  '.join(parts) or e.get('note', '')))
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
    log('智学网 AI 阅卷转发程序已启动：http://%s:%d' % (HOST, PORT))
    try:
        log('面板脚本版本：%s（网页上的面板和它对不上时，网页顶上会出现红色提示，请按 F5 刷新）' % grader_script()[1])
    except OSError:
        pass
    log('模型：%s' % '、'.join(MODELS))
    log('图片放大：%s' % ('、'.join('%s %d 倍' % kv for kv in IMAGE_UPSCALE.items()) + '，其余用原图'
                          if Image is not None else '未启用（没装 Pillow），全部用原图'))
    log('日志文件：%s（已有 %d 条）；带原图的网页版：%s' % (LOG_CSV, len(_entries), LOG_HTML))
    log('每道题的日志分开：zhixue_log_<题块>.csv / .html（比如 zhixue_log_19.html），审阅页顶部可以切换题目')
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
    if not core.run_alone('zhixue', sys.modules[__name__]):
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
