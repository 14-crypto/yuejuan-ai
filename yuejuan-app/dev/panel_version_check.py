# -*- coding: utf-8 -*-
"""面板版本自检的真实浏览器测试：真的转发程序模块（ai2k12_proxy）+ 真的 Edge（无头、独立的用户目录）+ 真的面板脚本。

两种情形：
  A. 面板和转发程序版本一样 —— 右上角写着"转发程序：已连接 · 版本 xxxxxx"，点开始不会被版本拦住；
  B. 转发程序报的版本和面板脚本里的对不上（软件更新了、网页还留着旧面板）—— 右上角变红提示刷新，
     下方提示条写明怎么办，点开始不开工。
不碰你的浏览器、不碰你的阅卷页面：页面是本地起的一个假页面，只加载面板脚本。
端口 8769 必须是空的（软件开着的话先关掉）。用法：python dev\\panel_version_check.py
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

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>假的阅卷页（测试用）</title></head>
<body><div id="app"></div>
<script src="http://127.0.0.1:8769/grader.js"></script>
<script>
setTimeout(async () => {
  const g = window.__a2Grader;
  document.body.dataset.loaded = g ? '1' : '0';
  if (g) {
    await g.start();
    document.body.dataset.running = String(g.state.running);
    document.body.dataset.stale = String(g.stale);
  }
}, 2500);
</script></body></html>"""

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
               '--disable-extensions', '--virtual-time-budget=12000', '--dump-dom', url]
        r = subprocess.run(cmd, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
        return r.stdout.decode('utf-8', 'replace')
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def read_panel(dom):
    px = re.search(r'<span[^>]*class="(a2g-proxy[^"]*)"[^>]*>([^<]*)</span>', dom)
    al = re.search(r'<div class="(a2g-alert[^"]*)">([^<]*)</div>', dom)
    body = re.search(r'<body([^>]*)>', dom)
    return {
        'proxy_class': px.group(1) if px else None, 'proxy_text': px.group(2) if px else None,
        'alert_class': al.group(1) if al else None, 'alert_text': al.group(2) if al else None,
        'body': body.group(1) if body else '',
    }


def main():
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1', 8769)) == 0:
            sys.exit('8769 端口已经有程序在用了：先把「AI 阅卷助手」里的「只有实验」停掉（或关掉软件）再测')
    data = tempfile.mkdtemp(prefix='yj_pv_data_')
    sys.path.insert(0, PROXY_DIR)
    m = importlib.import_module('ai2k12_proxy')
    old = m.HERE
    for k, v in list(vars(m).items()):          # 日志、图片这些文件都放到临时目录，不碰真的阅卷记录
        if k.isupper() and isinstance(v, str) and (v == old or v.startswith(old + os.sep)):
            setattr(m, k, data + v[len(old):])
    m.JS_FILE = os.path.join(PROXY_DIR, 'ai2k12_grader.js')
    page_port = free_port()
    m.ALLOWED_ORIGINS.add('http://127.0.0.1:%d' % page_port)
    server = m.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    page_server = http.server.ThreadingHTTPServer(('127.0.0.1', page_port), Page)
    threading.Thread(target=page_server.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/' % page_port
    try:
        print('--- A. 面板和转发程序版本一样')
        orig = m.grader_script
        text, ver = orig()
        check('转发程序给网页的脚本里，版本占位符换成了版本号', "const PANEL_VER = '%s'" % ver in text and "'__GRADER_VER__'" not in text, text[text.find('PANEL_VER') - 10:text.find('PANEL_VER') + 60])
        check('版本号是 8 位十六进制', re.fullmatch(r'[0-9a-f]{8}', ver) is not None, ver)
        p = read_panel(dump_dom(url))
        print('     ', p)
        check('面板加载出来了', 'data-loaded="1"' in p['body'], p['body'])
        check('右上角写着版本号：转发程序：已连接 · 版本 %s' % ver[:6], p['proxy_text'] == '转发程序：已连接 · 版本 ' + ver[:6], p['proxy_text'])
        check('右上角是绿色的（ok）', p['proxy_class'] and 'ok' in p['proxy_class'].split(), p['proxy_class'])
        check('点开始没被版本拦住（走到了"没找到阅卷界面"这一步）', p['alert_text'] and '没找到一份一份改的阅卷界面' in p['alert_text'], p['alert_text'])
        check('面板没有标成旧版', 'data-stale="false"' in p['body'], p['body'])

        print('--- B. 转发程序报的版本和面板脚本里的对不上（旧面板）')
        calls = {'n': 0}

        def fake():
            t, v = orig()
            calls['n'] += 1
            if calls['n'] == 1:                 # 第一次是交给网页的脚本：它带的是"旧版本号"
                return t.replace("'%s'" % v, "'aaaaaaaa'", 1), 'aaaaaaaa'
            return t, 'bbbbbbbb'                # 之后 /ping 报的是"软件现在的版本"
        m.grader_script = fake
        p = read_panel(dump_dom(url))
        print('     ', p)
        check('面板加载出来了', 'data-loaded="1"' in p['body'], p['body'])
        check('右上角提示：⚠ 面板是旧版本，请按 F5 刷新网页', p['proxy_text'] == '⚠ 面板是旧版本，请按 F5 刷新网页', p['proxy_text'])
        check('右上角是红色的（bad）', p['proxy_class'] and 'bad' in p['proxy_class'].split() and 'ok' not in p['proxy_class'].split(), p['proxy_class'])
        check('提示条显示出来了，写明怎么办（F5、1份/页、自动下一个）',
              p['alert_class'] and 'show' in p['alert_class'].split() and p['alert_text'] and 'F5' in p['alert_text'] and '1份/页' in p['alert_text'] and '自动下一个' in p['alert_text'], p['alert_text'])
        check('点开始不开工（没有在运行）', 'data-running="false"' in p['body'], p['body'])
        check('面板标成旧版', 'data-stale="true"' in p['body'], p['body'])
        m.grader_script = orig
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
