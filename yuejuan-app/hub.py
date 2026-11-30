# -*- coding: utf-8 -*-
"""
「软件 <-> 浏览器扩展」的联络小站：只监听本机 127.0.0.1:8760。

浏览器扩展的后台每分钟来 /hello 报一次到（带浏览器名、扩展版本、扩展 ID），软件据此判断
"扩展装好了、开着、而且能连上软件"。扩展弹窗用 /ping 看软件开没开。
只记录：时间、浏览器、扩展版本、扩展 ID。不收任何网页内容、账号或阅卷数据。
和各网站的转发程序（8765~8769）互不相干：软件一打开它就在，不管有没有点「启动」。
"""
import json
import os
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOST = '127.0.0.1'
PORT = 8760
FRESH = 150  # 多少秒内收到过报到，算"现在连着"（扩展每 60 秒报一次，留够余量）


class _Server(ThreadingHTTPServer):
    # 和转发程序一样独占端口：已经开着一个软件，再开一个就直接绑定失败，不会两个抢同一个端口
    allow_reuse_address = os.name != 'nt'
    daemon_threads = True

    def server_bind(self):
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


# 软件点「打开浏览器」后，浏览器里显示的提示页。浏览器不允许别的程序直接打开它自己的内部页面（edge://），
# 所以软件只能打开这个普通网页，并把地址复制好；提示页告诉用户怎么粘贴进去
GUIDE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>打开扩展管理页 · AI 阅卷助手</title>
<style>
  :root { color-scheme: light dark; --bg:#f3f4f6; --card:#fff; --text:#1f2329; --sub:#5f6670; --line:#e3e6ea; --primary:#2563eb; --soft:#eaf1fe; }
  @media (prefers-color-scheme: dark) { :root { --bg:#16181d; --card:#20232a; --text:#eceef2; --sub:#a3a9b3; --line:#31353d; --primary:#6ea0ff; --soft:#25324d; } }
  * { box-sizing: border-box; }
  body { margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center; padding:24px;
         background:var(--bg); color:var(--text); font:16px/1.7 "Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif; }
  main { width:100%; max-width:640px; background:var(--card); border:1px solid var(--line); border-radius:14px; padding:32px 36px; }
  h1 { margin:0 0 6px; font-size:24px; }
  .sub { margin:0 0 22px; color:var(--sub); font-size:15px; }
  ol { margin:0; padding:0; list-style:none; counter-reset:n; }
  li { counter-increment:n; position:relative; padding:12px 0 12px 48px; font-size:18px; }
  li::before { content:counter(n); position:absolute; left:0; top:11px; width:32px; height:32px; border-radius:50%; text-align:center;
               line-height:32px; font-weight:700; font-size:16px; background:var(--soft); color:var(--primary); }
  kbd { display:inline-block; padding:1px 9px; border:1px solid var(--line); border-bottom-width:2px; border-radius:6px; background:var(--bg);
        font:600 15px/1.5 Consolas,monospace; }
  code { padding:2px 8px; border-radius:6px; background:var(--soft); color:var(--primary); font:600 16px Consolas,monospace; }
  .alt { margin:18px 0 0; padding-top:16px; border-top:1px solid var(--line); color:var(--sub); font-size:15px; }
  button { margin-top:14px; padding:8px 18px; border:1px solid var(--line); border-radius:8px; background:var(--card); color:var(--text); font:inherit; font-size:15px; cursor:pointer; }
  button:hover { background:var(--bg); }
  #ok { margin-left:10px; color:#16a34a; font-size:15px; }
  .tip { margin:18px 0 0; color:var(--sub); font-size:14px; }
</style></head><body><main>
<h1>只差一步：打开「扩展管理页」</h1>
<p class="sub">浏览器不允许别的程序直接打开它自己的内部页面，所以要你自己进去一下，只要 3 个动作：</p>
<ol>
  <li>按 <kbd>Ctrl</kbd> + <kbd>L</kbd>（或者用鼠标点一下浏览器最上面的地址栏）</li>
  <li>按 <kbd>Ctrl</kbd> + <kbd>V</kbd> 粘贴 —— 地址 <code>{{ADDR}}</code> 已经帮你复制好了</li>
  <li>按 <kbd>回车</kbd></li>
</ol>
<p class="alt">也可以：点 {{BROWSER}} 右上角的<b>拼图图标</b>（扩展），再点<b>「管理扩展」</b>。</p>
<button id="copy" type="button">粘贴出来的不对？再复制一次地址</button><span id="ok"></span>
<p class="tip">进到「扩展管理页」以后，回到「AI阅卷助手」软件，照「浏览器扩展」页里的第 2 步继续。这个页面可以关掉。</p>
</main>
<script>
document.getElementById('copy').onclick = function () {
  var ok = document.getElementById('ok');
  navigator.clipboard.writeText('{{ADDR}}').then(function () { ok.textContent = '已复制 ✓'; },
    function () { ok.textContent = '没能自动复制，请手动输入：{{ADDR}}'; ok.style.color = '#d97706'; });
};
</script></body></html>
"""

EXT_ADDRESS = {'Edge': 'edge://extensions', 'Chrome': 'chrome://extensions'}


def _clean(v, n=40):
    """扩展发来的字段只留安全的字符、限长度（浏览器名可能是中文）"""
    return re.sub(r'[^0-9A-Za-z._\-一-鿿 ]', '', (v or '')[:n])


class Hub:
    def __init__(self, app_name, app_version, port=PORT):
        self.app_name, self.app_version, self.port = app_name, app_version, port
        self.lock = threading.Lock()
        self.seen = {}      # 扩展 ID -> {'t': 最近一次报到的时间, 'version', 'browser', 'id', 'count'}
        self.server = None
        self.error = None   # 起不来时的原因（端口被占用等）；不影响软件其他功能，只是少了"报到"这一道检测

    def start(self):
        hub = self

        class Handler(BaseHTTPRequestHandler):
            server_version = 'AIYueJuanHub/1.0'

            def log_message(self, fmt, *args):
                pass

            def _json(self, obj, status=200):
                body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)

            def _html(self, text):
                body = text.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlparse(self.path)
                if u.path == '/guide/extensions':
                    b = 'Chrome' if (parse_qs(u.query).get('b') or [''])[0] == 'Chrome' else 'Edge'   # 只认这两个，别的一律当 Edge
                    return self._html(GUIDE_HTML.replace('{{ADDR}}', EXT_ADDRESS[b]).replace('{{BROWSER}}', b))
                if u.path == '/hello':
                    hub.record(parse_qs(u.query))
                    return self._json({'ok': True, 'app': hub.app_name, 'version': hub.app_version})
                if u.path == '/ping':
                    return self._json({'ok': True, 'app': hub.app_name, 'version': hub.app_version})
                return self._json({'error': 'not found'}, 404)

        try:
            self.server = _Server((HOST, self.port), Handler)
        except OSError as e:
            self.error = str(e)
            return False
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.5}, daemon=True).start()
        return True

    def stop(self):
        server, self.server = self.server, None
        if server:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass

    def record(self, q):
        ext_id = _clean((q.get('id') or [''])[0]) or 'unknown'
        with self.lock:
            old = self.seen.get(ext_id) or {'count': 0}
            self.seen[ext_id] = {
                't': time.time(), 'id': ext_id,
                'version': _clean((q.get('v') or [''])[0], 20),
                'browser': _clean((q.get('b') or [''])[0], 20) or '浏览器',
                'count': old['count'] + 1,
            }

    def latest(self):
        """最近一次报到的扩展（可能已经过期），没有就是 None。返回的字典里多一个 age = 距今多少秒"""
        with self.lock:
            if not self.seen:
                return None
            rec = dict(max(self.seen.values(), key=lambda r: r['t']))
        rec['age'] = max(time.time() - rec['t'], 0)
        return rec
