# -*- coding: utf-8 -*-
"""「只有实验」面板里"助手工具"默认藏起来的真实浏览器测试：真的转发程序模块 + 真的 Edge（无头、独立的用户目录）+ 真的面板脚本。
  第一次打开：采集未阅 / 按名单评分 / 采集已改卷 这几个按钮都看不见（给老师用的包里不该出现"把学生答卷存到本地"这类按钮）；
  在控制台里 __a2Grader.assist(true) 之后看得见，并且记在 localStorage 里，同一个浏览器配置再打开还在；assist(false) 再藏起来。
不碰你的浏览器、不碰你的阅卷页面：页面是本地起的一个假页面，只加载面板脚本。端口 8769 必须是空的。用法：python dev\\panel_assist_check.py
"""
import http.server
import importlib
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
PROXY_DIR = site_dir('ai2k12')

PROBE = """
const show = sel => { const e = document.querySelector('#a2g-root ' + sel); return e ? (e.getClientRects().length ? 'shown' : 'hidden') : 'missing'; };   // 祖先藏着的也算藏着
const snap = () => ['.a2g-tools', '.a2g-collect', '.a2g-collect-tail', '.a2g-apply', '.a2g-export', '.a2g-report'].map(s => s.slice(5) + '=' + show(s)).join(' ');
"""
PAGES = {
    # 第一次：看默认状态 → 打开 → 看 → 藏起来 → 看 → 再打开（留给第二次页面看"记住了没有"）
    'first': """<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div>
<script src="http://127.0.0.1:8769/grader.js"></script>
<script>""" + PROBE + """
setTimeout(() => {
  const g = window.__a2Grader;
  const out = [];
  out.push('default: ' + snap());
  g.assist(true);  out.push('on: ' + snap());
  g.assist(false); out.push('off: ' + snap());
  g.assist(true);
  document.body.dataset.report = out.join(' | ');
}, 1500);
</script></body></html>""",
    'second': """<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div>
<script src="http://127.0.0.1:8769/grader.js"></script>
<script>""" + PROBE + """
setTimeout(() => { document.body.dataset.report = 'again: ' + snap(); }, 1500);
</script></body></html>""",
}

bad = 0


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % detail), flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES['second' if self.path.startswith('/second') else 'first'].encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def dump_dom(url, profile):
    cmd = [EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + profile, '--no-first-run', '--no-default-browser-check', '--disable-sync',
           '--disable-extensions', '--virtual-time-budget=9000', '--dump-dom', url]
    r = subprocess.run(cmd, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    return r.stdout.decode('utf-8', 'replace')


def report(dom):
    m = re.search(r'data-report="([^"]*)"', dom)
    return m.group(1) if m else ''


def main():
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1', 8769)) == 0:
            sys.exit('8769 端口已经有程序在用了：先把「AI 阅卷助手」里的「只有实验」停掉（或关掉软件）再测')
    data = tempfile.mkdtemp(prefix='yj_as_data_')
    prof = tempfile.mkdtemp(prefix='yj_as_prof_')
    sys.path.insert(0, PROXY_DIR)
    m = importlib.import_module('ai2k12_proxy')
    old = m.HERE
    for k, v in list(vars(m).items()):
        if k.isupper() and isinstance(v, str) and (v == old or v.startswith(old + os.sep)):
            setattr(m, k, data + v[len(old):])
    m.JS_FILE = os.path.join(PROXY_DIR, 'ai2k12_grader.js')
    page_port = free_port()
    m.ALLOWED_ORIGINS.add('http://127.0.0.1:%d' % page_port)
    server = m.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    page_server = http.server.ThreadingHTTPServer(('127.0.0.1', page_port), Page)
    threading.Thread(target=page_server.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d' % page_port
    try:
        first = report(dump_dom(base + '/first', prof))
        print('     ', first)
        parts = dict(p.split(': ', 1) for p in first.split(' | ') if ': ' in p)
        check('面板加载出来了、四个状态都量到了', set(parts) == {'default', 'on', 'off'}, first)
        hid = 'tools=hidden collect=hidden collect-tail=hidden apply=hidden'
        check('默认：助手工具那一行（采集未阅、按名单评分）、采集已改卷 都是藏着的', parts.get('default', '').startswith(hid), parts.get('default'))
        check('默认：别的按钮（导出、打开审阅页）照常显示', 'export=shown' in parts.get('default', '') and 'report=shown' in parts.get('default', ''), parts.get('default'))
        on = parts.get('on', '')
        check('assist(true) 之后：助手工具那一行、采集已改卷、采集未阅、按名单评分 都显示出来了',
              on.startswith('tools=shown collect=shown collect-tail=shown apply=shown'), on)
        check('assist(false) 之后：又藏起来了', parts.get('off', '').startswith(hid), parts.get('off'))
        second = report(dump_dom(base + '/second', prof))
        print('     ', second)
        check('关掉页面、同一个浏览器配置再打开：记住了上次是开着的', 'tools=shown collect=shown collect-tail=shown apply=shown' in second, second)
    finally:
        server.shutdown()
        server.server_close()
        page_server.shutdown()
        page_server.server_close()
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(prof, ignore_errors=True)
    print('\n%d 项失败' % bad if bad else '\n全部通过')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
