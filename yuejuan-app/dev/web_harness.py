# -*- coding: utf-8 -*-
r"""网页界面测试的"场地"：临时的设置目录和阅卷记录（现造的假数据，见 fake_data.py），在本进程里起 core + webapi，
不弹浏览器、不开资源管理器、不碰剪贴板（都换成记录下来的假动作）。web_check.py、web_shots.py 都用它。

用法：
    import web_harness as H
    env = H.Env()          # 铺好数据、起好后端
    env.url                # 用无头 Edge 打开这个地址
    env.close()
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SP = os.path.join(tempfile.gettempdir(), 'yj_web_check')
OUT = os.path.join(SP, 'out')
DATA = os.path.join(SP, 'data')
SETTINGS = os.path.join(SP, 'settings')
FAKE_EDGE = os.path.join(SP, 'fake_edge')
for _d in (OUT, SETTINGS, FAKE_EDGE, DATA):
    shutil.rmtree(_d, ignore_errors=True)
os.makedirs(OUT)
os.environ['YJ_SETTINGS_DIR'] = SETTINGS                       # core 一载入就读这个：要在 import core 之前设
os.environ['YJ_BROWSER_ROOTS'] = 'Edge=' + FAKE_EDGE            # 扩展检测只读这个假目录，不碰真实浏览器
os.environ.setdefault('YJ_NO_LOCAL', '1')                       # 测的是公开的那种包：没有预先填好的接口地址（不读 local.json）

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC  # noqa: E402
sys.path.insert(0, APP_SRC)
import cdp  # noqa: E402,F401   先载入：它留住真的 subprocess.Popen（起无头 Edge 用）
import core  # noqa: E402
import fake_data  # noqa: E402
import hub as hubmod  # noqa: E402
import sites  # noqa: E402
import webapi  # noqa: E402
for _p in sites.SITES:
    _p['port'] += 10000      # 各网站的服务用测试自己的端口：用户的软件可能正开着
core.UI_DIR = os.environ.get('YJ_UI_DIR') or core.UI_DIR   # 换一份界面来测（故意改坏了的副本，验证测试本身抓不抓得到）

CALLS = {'popen': [], 'startfile': [], 'pick': [], 'save': []}
CLIP = {'text': '剪贴板原来的内容'}


class _FakePopen:
    def __init__(self, args, **kw):
        CALLS['popen'].append(list(args))
        self.returncode = 0

    def poll(self):
        return 0

    def wait(self, *a, **kw):
        return 0


class _Subprocess:
    """core 里用的 subprocess：Popen 换成假的（不真的打开浏览器），别的（netstat、tasklist）照旧"""
    Popen = _FakePopen

    def __getattr__(self, k):
        import subprocess
        return getattr(subprocess, k)


def _clip_set(text):
    CLIP['text'] = text
    return True


core.subprocess = _Subprocess()
core.os.startfile = lambda p: CALLS['startfile'].append(p)
core.clipboard_set = _clip_set
core.clipboard_get = lambda: CLIP['text']


class Dialogs:
    """系统对话框换成脚本：folder / save 是下一次要"选"的结果（None = 用户点了取消）"""
    folder = None
    save = None

    def pick_folder(self, title, initial):
        CALLS['pick'].append((title, initial))
        return self.folder

    def save_file(self, title, initial_dir, name):
        CALLS['save'].append((title, initial_dir, name))
        return self.save


def seed():
    """假的阅卷记录：新教育 357 份、智学网 630 份、阅小二 646 篇（带"答题卡"图片）；只有实验另造三条"""
    fake_data.write(DATA, ['xinjiaoyu', 'zhixue', 'haoyuejuan'])
    write_ai2k12()


ai2k12_entry = fake_data.ai2k12_entry


def write_ai2k12(rows=None):
    d = os.path.join(DATA, '只有实验')
    os.makedirs(d, exist_ok=True)
    rows = rows or [ai2k12_entry(1, 5, 5), ai2k12_entry(2, 0, 0), ai2k12_entry(3, None, None, review='第 12 题写的是“-1 或 ?”，有看不清的字')]
    with open(os.path.join(d, 'ai2k12_log.jsonl'), 'w', encoding='utf-8') as f:
        for e in rows:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    for fn in ('ai2k12_recheck.json', 'ai2k12_recheck_done.json'):
        try:
            os.remove(os.path.join(d, fn))
        except OSError:
            pass


class FakeRelay:
    """假的中转站（127.0.0.1 的空闲端口），测试里绝不碰真的中转站。带图的聊天请求它"读出来"的就是 answer。
    mode：ok / nomodel / hidden / badkey / quota / nolist / blind / noimage / temp"""
    MODELS = ['deepseek-v4.1-flash', 'gpt-6-luna', 'Qwen-VL-Max']

    def __init__(self):
        self.mode = 'ok'
        self.answer = '0000'
        self.hits = []
        self.delay = 0.0
        relay = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, obj):
                data = json.dumps(obj).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                relay.hits.append(('GET', self.path, self.headers.get('Authorization'), b''))
                if self.path != '/v1/models' or relay.mode == 'nolist':
                    return self._reply(404, {'error': {'message': 'not found'}})
                if relay.mode == 'badkey':
                    return self._reply(401, {'code': 'INVALID_API_KEY', 'message': 'Invalid API key'})
                if relay.mode == 'quota':
                    return self._reply(429, {'error': {'message': 'quota exceeded'}})
                ids = ['gpt-6-luna'] if relay.mode in ('nomodel', 'hidden') else relay.MODELS
                self._reply(200, {'object': 'list', 'data': [{'id': i} for i in ids]})

            def do_POST(self):
                import time
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
                relay.hits.append(('POST', self.path, self.headers.get('Authorization'), body))
                if relay.delay:
                    time.sleep(relay.delay)
                if self.path != '/v1/chat/completions':
                    return self._reply(404, {'error': {'message': 'not found'}})
                req = json.loads(body.decode('utf-8'))
                has_image = any(isinstance(m.get('content'), list) and any(isinstance(c, dict) and c.get('type') == 'image_url' for c in m['content'])
                                for m in req.get('messages') or [] if isinstance(m, dict))
                mode = relay.mode
                if mode == 'nomodel':
                    return self._reply(404, {'error': {'message': 'model not found: %s' % req.get('model')}})
                if mode == 'badkey':
                    return self._reply(401, {'code': 'INVALID_API_KEY', 'message': 'Invalid API key'})
                if mode == 'quota':
                    return self._reply(429, {'error': {'message': 'quota exceeded'}})
                if mode == 'temp' and req.get('temperature') == 0:
                    return self._reply(400, {'error': {'message': "Unsupported value: 'temperature' does not support 0 with this model."}})
                if mode == 'noimage' and has_image:
                    return self._reply(400, {'error': {'message': 'Image input is not supported for this model'}})
                text = relay.answer if (has_image and mode != 'blind') else 'OK'
                self._reply(200, {'choices': [{'message': {'role': 'assistant', 'content': text}}]})
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.port = self.srv.server_address[1]
        self.base = 'http://127.0.0.1:%d' % self.port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def auths(self, method):
        return [h[2] for h in self.hits if h[0] == method]

    def chats(self):
        return [json.loads(h[3].decode('utf-8')) for h in self.hits if h[0] == 'POST']

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


class Env:
    """起好的后端：.core、.server、.url、.dialogs、.hub"""

    def __init__(self, site=None, hub_port=8793):
        seed()
        core._run_log['path'] = os.path.join(DATA, '运行记录.log')
        if site:
            core.save_settings({'platform': site})
        # 联络站用测试自己的端口：用户的 AI阅卷助手 可能正开着（8760），别把假的“扩展报到”发到他的软件里去
        self.hub = hubmod.Hub(core.APP_TITLE, core.VERSION, port=hub_port)
        self.hub.start()
        self.dialogs = Dialogs()
        self.core = core.Core(DATA, core.default_data_dir(), site, hub=self.hub, dialogs=self.dialogs)
        self.core.start_monitor()
        self.server = webapi.UIServer(self.core, core.UI_DIR).start()
        self.url = self.server.url()

    def close(self):
        try:
            self.core.shutdown()
        finally:
            self.server.stop()
