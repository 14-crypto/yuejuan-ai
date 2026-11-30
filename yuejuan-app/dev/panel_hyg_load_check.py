# -*- coding: utf-8 -*-
"""阅小二面板脚本（haoyuejuan_grader.js）的真实浏览器加载测试：真的转发程序模块 + 真的 Edge（无头、独立的用户目录）+ 一个只加载面板的假页面。
检查：面板能挂上、连上转发程序、没有任何 JS 报错、该有的函数还在、已经删掉的审阅站联动没有了、
      一分多钟里没有去请求 /rereviews；点"开始"（假页面里没有阅卷界面）不会出错、也不会开工；卸载干净。
端口 8767 必须空着（软件开着的话先关掉）。要在 PowerShell 里跑（在 Git Bash 里起的无头 Edge 会空手退出）。
用法：python dev\\panel_hyg_load_check.py [面板脚本路径]      不给路径就测仓库里的 haoyuejuan\\haoyuejuan_grader.js
"""
import html as htmllib
import http.server
import importlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import site_dir  # noqa: E402
PROXY_DIR = site_dir('haoyuejuan')
PANEL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(PROXY_DIR, 'haoyuejuan_grader.js')

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>假的阅卷页（测试用）</title></head>
<body><div id="app"></div>
<script>
window.__errs = [];
window.addEventListener('error', e => window.__errs.push('error: ' + e.message));
window.addEventListener('unhandledrejection', e => window.__errs.push('rejection: ' + ((e.reason && e.reason.message) || e.reason)));
const __ce = console.error;
console.error = (...a) => { window.__errs.push('console.error: ' + a.join(' ').slice(0, 160)); __ce.apply(console, a); };
</script>
<script src="http://127.0.0.1:8767/grader.js"></script>
<script>
setTimeout(async () => {
  const g = window.__hyGrader, d = document.body.dataset;
  d.loaded = g ? '1' : '0';
  if (!g) { d.errs = JSON.stringify(window.__errs); return; }
  d.exports = Object.keys(g).sort().join(',');
  d.root = document.getElementById('hyg-root') ? '1' : '0';
  const px = document.querySelector('#hyg-root .hyg-proxy');
  d.proxy = px ? px.textContent : '';
  d.rrRow = document.querySelector('#hyg-root .hyg-rr') ? '1' : '0';
  try { await g.start(); d.startErr = ''; } catch (e) { d.startErr = String(e && e.message || e); }
  d.running = String(g.state.running);
  const al = document.querySelector('#hyg-root .hyg-alert');
  d.alert = al ? al.textContent : '';
  try { g.destroy(); d.destroyed = document.getElementById('hyg-root') ? '0' : '1'; } catch (e) { d.destroyed = 'error: ' + e.message; }
  d.errs = JSON.stringify(window.__errs);
}, 3000);
</script></body></html>"""

bad = 0


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (detail,)), flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def dump_dom(url):
    prof = tempfile.mkdtemp(prefix='yj_pv_')
    try:
        cmd = [EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + prof, '--no-first-run', '--no-default-browser-check', '--disable-sync',
               '--disable-extensions', '--virtual-time-budget=70000', '--dump-dom', url]
        r = subprocess.run(cmd, capture_output=True, timeout=180, stdin=subprocess.DEVNULL)
        return r.stdout.decode('utf-8', 'replace')
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def main():
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1', 8767)) == 0:
            sys.exit('8767 端口已经有程序在用了：先把「AI 阅卷助手」里的「阅小二」停掉（或关掉软件）再测')
    data = tempfile.mkdtemp(prefix='yj_hyg_data_')
    sys.path.insert(0, PROXY_DIR)
    m = importlib.import_module('haoyuejuan_proxy')
    old = m.HERE
    for k, v in list(vars(m).items()):          # 日志、图片都放临时目录，不碰真的阅卷记录
        if k.isupper() and isinstance(v, str) and (v == old or v.startswith(old + os.sep)):
            setattr(m, k, data + v[len(old):])
    m.JS_FILE = PANEL
    page_port = free_port()
    m.ALLOWED_ORIGINS.add('http://127.0.0.1:%d' % page_port)
    paths = []
    orig_get = m.Handler.do_GET

    def rec(self):
        paths.append(self.path.split('?')[0])
        return orig_get(self)
    m.Handler.do_GET = rec
    server = m.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    page_server = http.server.ThreadingHTTPServer(('127.0.0.1', page_port), Page)
    threading.Thread(target=page_server.serve_forever, daemon=True).start()
    try:
        print('测的面板脚本：', PANEL)
        dom = dump_dom('http://127.0.0.1:%d/' % page_port)
        body = re.search(r'<body([^>]*)>', dom)
        attrs = {k[5:]: htmllib.unescape(v) for k, v in re.findall(r'(data-[\w-]+)="([^"]*)"', body.group(1))} if body else {}
        print('     ', {k: (v[:90] + '…' if len(v) > 90 else v) for k, v in attrs.items()})
        check('面板脚本加载出来了', attrs.get('loaded') == '1' and attrs.get('root') == '1', attrs)
        check('连上了转发程序（右上角：转发程序：已连接）', attrs.get('proxy', '').startswith('转发程序：已连接'), attrs.get('proxy'))
        errs = json.loads(attrs.get('errs') or '[]')
        check('页面里没有任何 JS 报错', errs == [], errs)
        exports = set((attrs.get('exports') or '').split(','))
        need = {'rereview', 'openReview', 'backfillImages', 'start', 'pause', 'destroy', 'recognizeOnce', 'buildPrompt', 'parseResult'}
        check('该有的函数都在（含回评一篇、补原图）', need <= exports, sorted(need - exports))
        check('审阅站联动的函数没有了（loadRereviews / doRereviews）', not ({'loadRereviews', 'doRereviews'} & exports), sorted(exports))
        check('面板里没有"待回评"那一行', attrs.get('rr-row') == '0', attrs.get('rr-row'))
        check('一分多钟里没有请求过 /rereviews', '/rereviews' not in paths, sorted(set(paths)))
        check('只请求了该请求的（/grader.js、/ping）', set(paths) <= {'/grader.js', '/ping'}, sorted(set(paths)))
        check('点"开始"：不出错、没有开工', attrs.get('start-err') == '' and attrs.get('running') == 'false', (attrs.get('start-err'), attrs.get('running')))
        check('点"开始"：提示条里说明了原因（找不到阅卷界面之类）', len(attrs.get('alert', '')) > 5, attrs.get('alert'))
        check('卸载（destroy）干净：面板没了、没报错', attrs.get('destroyed') == '1', attrs.get('destroyed'))
    finally:
        server.shutdown()
        server.server_close()
        page_server.shutdown()
        page_server.server_close()
        shutil.rmtree(data, ignore_errors=True)
    print('\n%d 项失败' % bad if bad else '\n全部通过')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
