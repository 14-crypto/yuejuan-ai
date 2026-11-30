# -*- coding: utf-8 -*-
r"""
网页界面的本机服务：把 ui\ 里的网页交给窗口（WebView2）显示，再把 core.Core 的方法包成 JSON 接口给网页调用。

安全：只听 127.0.0.1 的随机端口；接口和原卷图都要带软件这次启动时生成的口令（网页地址 # 后面带进去，别的网页拿不到）；
Host 头不是 127.0.0.1/localhost 这个端口的一律拒绝（防 DNS rebinding）；静态文件只从 ui\ 里读，不许 .. 出去。

接口：都是 POST /api/<名字>，body 是 JSON，回 JSON；原卷图是 GET /img?site=&id=&i=&t=口令。
"""
import json
import mimetypes
import os
import secrets
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import core

TYPES = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
         '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon', '.json': 'application/json', '.woff2': 'font/woff2'}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        """网页那边先断开了连接（翻页太快、原卷图还没传完就换了一份）是正常的，不记；别的错才写进运行记录"""
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        core.emit('程序', '界面服务出错：\n' + traceback.format_exc())


def _routes(c):
    """接口名 -> 处理函数（拿到 body 字典，返回要回给网页的字典）"""
    s = lambda d, k, default='': d.get(k, default) if isinstance(d.get(k, default), str) else default   # noqa: E731
    return {
        'boot': lambda d: c.boot(),
        'state': lambda d: c.state(d.get('since') or 0),
        'site': lambda d: c.select_site(s(d, 'key'), bool(d.get('confirmed'))),
        'service/toggle': lambda d: c.toggle(s(d, 'key')),
        'service/replace': lambda d: c.replace_stale(s(d, 'key'), bool(d.get('confirmed'))),
        'quit': lambda d: c.quit(bool(d.get('confirmed'))),
        'ai/save': lambda d: c.ai_save(s(d, 'base'), s(d, 'key'), s(d, 'model')),
        'ai/test': lambda d: c.ai_test(s(d, 'base'), s(d, 'key'), s(d, 'model')),
        'ai/models': lambda d: c.ai_models(s(d, 'base'), s(d, 'key'), bool(d.get('check'))),
        'ai/paste': lambda d: c.ai_paste(),
        'ai/clean_model': lambda d: c.ai_clean_model(s(d, 'name')),
        'clipboard/get': lambda d: {'ok': True, 'text': core.clipboard_get()},
        'clipboard/set': lambda d: {'ok': core.clipboard_set(s(d, 'text'))},
        'datadir/info': lambda d: c.data_dir_info(),
        'datadir/pick': lambda d: c.data_dir_pick(),
        'datadir/reset': lambda d: c.data_dir_reset(),
        'records/overview': lambda d: c.records_overview(s(d, 'before')),
        'records/clean': lambda d: c.records_clean([x for x in (d.get('sites') or []) if isinstance(x, str)], s(d, 'before'), d.get('all') is True),
        'open': lambda d: c.open_path(s(d, 'what')),
        'ext/recheck': lambda d: c.recheck_ext(),
        'ext/open': lambda d: c.open_extensions_page(s(d, 'browser')),
        'ext/copy_address': lambda d: c.copy_address(s(d, 'browser')),
        'ext/copy_path': lambda d: c.copy_ext_path(),
        'diag/export': lambda d: c.export_diag(),
        'logs/list': lambda d: c.logs_list(s(d, 'site'), bool(d.get('force'))),
        'logs/storage': lambda d: c.logs_storage(s(d, 'site')),
        'logs/detail': lambda d: c.logs_detail(s(d, 'site'), s(d, 'id')),
        'logs/viewed': lambda d: c.mark_viewed(s(d, 'site'), [x for x in (d.get('ids') or []) if isinstance(x, str)]),
        'logs/recheck': lambda d: c.set_recheck(s(d, 'site'), s(d, 'id'), d.get('score')),
        'log/clear': lambda d: (core.LOG.clear(), {'ok': True})[1],
        'client/error': lambda d: c.client_error(s(d, 'text')),
    }


class UIServer:
    def __init__(self, c, ui_dir, port=0, token=None):
        self.core, self.ui_dir = c, os.path.abspath(ui_dir)
        self.token = token or secrets.token_urlsafe(24)
        self.routes = _routes(c)
        self.booted = threading.Event()   # 网页取过一次 boot 了：界面真的加载出来了（app.py 的看门狗看它）
        srv = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype, extra=None):
                self.send_response(code)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('X-Content-Type-Options', 'nosniff')
                for k, v in dict({'Cache-Control': 'no-store'}, **(extra or {})).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, code, obj):
                self._send(code, json.dumps(obj, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

            def _host_ok(self):
                host = (self.headers.get('Host') or '').lower()
                return host in ('127.0.0.1:%d' % srv.port, 'localhost:%d' % srv.port)

            def do_GET(self):
                if not self._host_ok():
                    return self._json(403, {'error': 'bad host'})
                u = urlparse(self.path)
                if u.path == '/img':
                    q = parse_qs(u.query)
                    if (q.get('t') or [''])[0] != srv.token:
                        return self._json(403, {'error': 'bad token'})
                    try:
                        idx = int((q.get('i') or ['-1'])[0])
                    except ValueError:
                        idx = -1
                    path = srv.core.image_path((q.get('site') or [''])[0], (q.get('id') or [''])[0], idx)
                    if not path:
                        return self._json(404, {'error': 'no such image'})
                    try:
                        with open(path, 'rb') as f:
                            data = f.read()
                    except OSError:
                        return self._json(404, {'error': 'no such image'})
                    ctype = mimetypes.guess_type(path)[0] or 'image/jpeg'
                    return self._send(200, data, ctype, {'Cache-Control': 'private, max-age=3600'})
                rel = u.path.lstrip('/') or 'index.html'
                full = os.path.abspath(os.path.join(srv.ui_dir, *rel.split('/')))
                if not (full == srv.ui_dir or full.startswith(srv.ui_dir + os.sep)) or not os.path.isfile(full):
                    return self._json(404, {'error': 'not found'})
                ext = os.path.splitext(full)[1].lower()
                if ext not in TYPES:
                    return self._json(404, {'error': 'not found'})
                with open(full, 'rb') as f:
                    data = f.read()
                self._send(200, data, TYPES[ext])

            def do_POST(self):
                if not self._host_ok():
                    return self._json(403, {'error': 'bad host'})
                u = urlparse(self.path)
                if not u.path.startswith('/api/'):
                    return self._json(404, {'error': 'not found'})
                if self.headers.get('X-YJ-Token') != srv.token:
                    return self._json(403, {'error': 'bad token'})
                fn = srv.routes.get(u.path[5:])
                if not fn:
                    return self._json(404, {'error': 'no such api'})
                try:
                    n = int(self.headers.get('Content-Length') or 0)
                    body = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
                    if not isinstance(body, dict):
                        body = {}
                except (ValueError, UnicodeDecodeError):
                    return self._json(400, {'error': 'bad json'})
                try:
                    out = fn(body)
                except Exception:
                    core.emit('程序', '界面接口 %s 出错：\n%s' % (u.path, traceback.format_exc()))
                    return self._json(500, {'ok': False, 'error': '软件内部出错了，详情见「服务」页的运行记录'})
                if u.path == '/api/boot':
                    srv.booted.set()
                self._json(200, out if isinstance(out, dict) else {'ok': True, 'data': out})

        self.httpd = _Server(('127.0.0.1', port), Handler)
        self.port = self.httpd.server_address[1]

    def url(self, page=''):
        return 'http://127.0.0.1:%d/#t=%s%s' % (self.port, self.token, ('&p=' + page) if page else '')

    def start(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def stop(self):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass
