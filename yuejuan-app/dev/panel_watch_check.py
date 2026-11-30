# -*- coding: utf-8 -*-
"""新教育 / 智学网 / 阅小二 三个站的"面板版本自检"的真实浏览器测试：真的转发程序模块 + 真的 Edge（无头、独立的用户目录）+ 真的面板脚本。
（只有实验的面板里自带一套，另有 panel_version_check.py 测它。）

这三个站的面板脚本本身没改：转发程序在 /grader.js 交给网页的脚本后面多带一小段"版本自检"，/ping 里带版本号。每个站测三种情形：
  A. 网页上的面板和转发程序版本一样 —— 页面上没有红色提示，正在运行的面板不会被暂停；
  B. 转发程序现在的版本和网页上这份面板的对不上（软件更新了、网页没刷新）—— 页面顶上出现红色提示（写明按 F5），
     假装正在运行的面板被暂停、面板的提示条也写明了；
  C. 老的转发程序，/ping 里没有版本号 —— 不吵（没有红色提示、不暂停）。
不碰你的浏览器、不碰你的阅卷页面：页面是本地起的一个假页面，只加载面板脚本。8765、8766、8767 端口必须是空的。用法：python dev\\panel_watch_check.py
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

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import DEV_ROOT as ROOT  # noqa: E402   # 各平台文件夹所在的仓库根目录
SITES = [  # (名字, 文件夹, 模块, 端口, 面板脚本, window 上的名字, 面板 CSS 前缀)
    ('新教育', 'xinjiaoyu', 'ai_grader_proxy', 8765, 'ai_grader.js', '__aiGrader', 'aig'),
    ('智学网', 'zhixue', 'zhixue_proxy', 8766, 'zhixue_grader.js', '__zxGrader', 'zxg'),
    ('阅小二', 'haoyuejuan', 'haoyuejuan_proxy', 8767, 'haoyuejuan_grader.js', '__hyGrader', 'hyg'),
]

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>假的阅卷页（测试用）</title></head>
<body><div id="app"></div>
<script src="http://127.0.0.1:%(port)d/grader.js"></script>
<script>
setTimeout(() => {
  const g = window['%(name)s'];
  document.body.dataset.loaded = g ? '1' : '0';
  if (g) g.state.running = true;          // 假装正在运行：发现是旧面板时应该被暂停
}, 1000);
setTimeout(() => {
  const g = window['%(name)s'];
  const bar = document.getElementById('yj-stale-bar');
  const al = document.querySelector('.%(pre)s-alert, #%(pre)s-root .%(pre)s-alert');
  document.body.dataset.running = g ? String(g.state.running) : 'none';
  document.body.dataset.bar = String(!!bar);
  document.body.dataset.bartext = bar ? bar.textContent : '';
  document.body.dataset.alert = al ? al.textContent : '';
}, 7000);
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


def make_handler(html):
    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = html.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    return Page


def dump_dom(url):
    prof = tempfile.mkdtemp(prefix='yj_pw_')
    try:
        cmd = [EDGE, '--headless=new', '--disable-gpu', '--user-data-dir=' + prof, '--no-first-run', '--no-default-browser-check', '--disable-sync',
               '--disable-extensions', '--virtual-time-budget=15000', '--dump-dom', url]
        r = subprocess.run(cmd, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
        return r.stdout.decode('utf-8', 'replace')
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def attr(dom, name):
    m = re.search(r'data-%s="([^"]*)"' % name, dom)
    return m.group(1).replace('&amp;', '&') if m else None


def test_site(site):
    label, folder, module, port, js, gname, pre = site
    print('=== %s（%s，端口 %d）' % (label, module, port))
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1', port)) == 0:
            print('FAIL %d 端口已经有程序在用了：先把「AI 阅卷助手」里的服务停掉（或关掉软件）再测' % port)
            return 1
    pdir = os.path.join(ROOT, folder)
    data = tempfile.mkdtemp(prefix='yj_pw_data_')
    sys.path.insert(0, pdir)
    m = importlib.import_module(module)
    old = m.HERE
    for k, v in list(vars(m).items()):          # 日志、图片这些文件都放到临时目录，不碰真的阅卷记录
        if k.isupper() and isinstance(v, str) and (v == old or v.startswith(old + os.sep)):
            setattr(m, k, data + v[len(old):])
    m.JS_FILE = os.path.join(pdir, js)
    page_port = free_port()
    m.ALLOWED_ORIGINS.add('http://127.0.0.1:%d' % page_port)
    server = m.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    page_server = http.server.ThreadingHTTPServer(('127.0.0.1', page_port), make_handler(PAGE % {'port': port, 'name': gname, 'pre': pre}))
    threading.Thread(target=page_server.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/' % page_port
    before = bad
    try:
        print('--- A. 面板和转发程序版本一样')
        orig = m.grader_script
        text, ver = orig()
        check('版本号是 8 位十六进制', re.fullmatch(r'[0-9a-f]{8}', ver) is not None, ver)
        check('交给网页的脚本 = 原面板脚本 + 版本自检，自检里写着这个版本号和本站端口',
              text.startswith(open(m.JS_FILE, encoding='utf-8').read()) and "const VER = '%s'" % ver in text and 'PORT = %d' % port in text and 'NAME = \'%s\'' % gname in text and '__VER__' not in text, text[-300:])
        dom = dump_dom(url)
        print('     ', {k: attr(dom, k) for k in ('loaded', 'running', 'bar', 'alert')})
        check('面板加载出来了', attr(dom, 'loaded') == '1', attr(dom, 'loaded'))
        check('页面上没有红色提示', attr(dom, 'bar') == 'false', attr(dom, 'bar'))
        check('正在运行的面板没有被暂停', attr(dom, 'running') == 'true', attr(dom, 'running'))

        print('--- B. 转发程序现在的版本和网页上这份面板的对不上（旧面板）')
        calls = {'n': 0}

        def fake():
            t, v = orig()
            calls['n'] += 1
            if calls['n'] == 1:                 # 第一次是交给网页的脚本：它带的是"旧版本号"
                return t.replace("const VER = '%s'" % v, "const VER = 'aaaaaaaa'", 1), 'aaaaaaaa'
            return t, 'bbbbbbbb'                # 之后 /ping 报的是"软件现在的版本"
        m.grader_script = fake
        dom = dump_dom(url)
        print('     ', {k: attr(dom, k) for k in ('loaded', 'running', 'bar', 'bartext', 'alert')})
        check('面板加载出来了', attr(dom, 'loaded') == '1', attr(dom, 'loaded'))
        check('页面顶上出现了红色提示', attr(dom, 'bar') == 'true', attr(dom, 'bar'))
        check('红色提示写明了：软件更新了、按 F5、重新点开始', all(w in (attr(dom, 'bartext') or '') for w in ('软件已经更新', 'F5', '重新点开始')), attr(dom, 'bartext'))
        check('正在运行的面板被暂停了', attr(dom, 'running') == 'false', attr(dom, 'running'))
        check('面板自己的提示条也写明了怎么办', 'F5' in (attr(dom, 'alert') or ''), attr(dom, 'alert'))

        print('--- C. 老的转发程序：/ping 里没有版本号')
        calls['n'] = 0

        def fake_old():
            t, v = orig()
            calls['n'] += 1
            if calls['n'] == 1:
                return t.replace("const VER = '%s'" % v, "const VER = 'aaaaaaaa'", 1), 'aaaaaaaa'
            return t, ''                        # /ping 不带版本
        m.grader_script = fake_old
        dom = dump_dom(url)
        print('     ', {k: attr(dom, k) for k in ('loaded', 'running', 'bar')})
        check('没有红色提示（不吵）', attr(dom, 'bar') == 'false', attr(dom, 'bar'))
        check('正在运行的面板没有被暂停', attr(dom, 'running') == 'true', attr(dom, 'running'))
        m.grader_script = orig
    finally:
        server.shutdown()
        server.server_close()
        page_server.shutdown()
        page_server.server_close()
        shutil.rmtree(data, ignore_errors=True)
        sys.path.remove(pdir)
    return bad - before


def main():
    only = [a for a in sys.argv[1:]]
    for site in SITES:
        if only and site[1] not in only:
            continue
        test_site(site)
    print('\n%d 项失败' % bad if bad else '\n全部通过')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
