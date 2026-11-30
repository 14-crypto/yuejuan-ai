# -*- coding: utf-8 -*-
r"""用 DevTools 协议（CDP）驱动一个无头 Edge，给网页界面的测试用（web_check.py）。

- 独立的临时用户目录、不装扩展，不碰你自己的浏览器；点击、按键都发给这个无头浏览器里的网页，不动真实的鼠标键盘。
- 要在 PowerShell 里跑（Git Bash 里起的无头 Edge 会空手退出）。
- 网页里的 console 输出、没接住的 JS 错误都收在 .console / .errors 里，测试最后检查一遍。
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request

import websocket   # pip install websocket-client

EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
_Popen = subprocess.Popen   # 测试里会把 subprocess.Popen 换成假的（不弹出浏览器），这里先留住真的


class CDPError(Exception):
    pass


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


KEYS = {'ArrowLeft': 37, 'ArrowUp': 38, 'ArrowRight': 39, 'ArrowDown': 40, 'PageUp': 33, 'PageDown': 34, 'Home': 36, 'End': 35,
        'Escape': 27, 'Enter': 13, 'Tab': 9, 'Backspace': 8}


_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 本机地址不走系统代理


def find_page(port, timeout=40, url_prefix='', alive=None):
    """在调试端口上找一个网页（url 以 url_prefix 开头的）的 websocket 地址；alive() 返回 False 就不等了"""
    end = time.time() + timeout
    while time.time() < end:
        try:
            with _LOCAL.open('http://127.0.0.1:%d/json/list' % port, timeout=2) as r:
                for t in json.load(r):
                    if t.get('type') == 'page' and t.get('url', '').startswith(url_prefix) and t.get('webSocketDebuggerUrl'):
                        return t['webSocketDebuggerUrl']
        except (OSError, ValueError):
            pass
        if alive and not alive():
            return None
        time.sleep(0.3)
    return None


class Page:
    """连到一个网页（DevTools 的 websocket）：在里面算表达式、等条件、截图、发鼠标键盘事件（只发给这个网页）"""

    def __init__(self, ws_url, timeout=60):
        """timeout：连上以后头几条命令最多等多久（网页崩着的时候它一直不回，要早点放弃、重新连）"""
        self.ws = websocket.create_connection(ws_url, timeout=90, suppress_origin=True, enable_multithread=True)
        self.next_id = 0
        self.pending = {}
        self.lock = threading.Lock()
        self.console, self.errors = [], []
        self.alive = True
        threading.Thread(target=self._reader, daemon=True).start()
        try:
            for m in ('Page.enable', 'Runtime.enable', 'Log.enable'):
                self.send(m, timeout=timeout)
        except CDPError:
            self.detach()
            raise

    def detach(self):
        self.alive = False
        try:
            self.ws.close()
        except Exception:
            pass

    # ---------- 收发 ----------
    def _reader(self):
        while self.alive:
            try:
                msg = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue                # 好久没有消息：网页在发呆，连接没断
            except Exception:
                self.alive = False      # 连接断了（网页 / 窗口关了）
                for slot in list(self.pending.values()):
                    slot[1] = {'error': {'message': '连接断了'}}
                    slot[0].set()
                break
            if 'id' in msg:
                slot = self.pending.get(msg['id'])
                if slot:
                    slot[1] = msg
                    slot[0].set()
                continue
            m, p = msg.get('method'), msg.get('params') or {}
            if m == 'Runtime.consoleAPICalled':
                text = ' '.join(str(a.get('value', a.get('description', ''))) for a in p.get('args', []))
                self.console.append((p.get('type'), text))
            elif m == 'Runtime.exceptionThrown':
                d = p.get('exceptionDetails') or {}
                self.errors.append((d.get('exception') or {}).get('description') or d.get('text'))
            elif m == 'Log.entryAdded':
                e = p.get('entry') or {}
                self.console.append((e.get('level'), (e.get('text') or '') + ('  ' + e['url'] if e.get('url') else '')))

    def send(self, method, params=None, timeout=60):
        if not self.alive:
            raise CDPError('%s：连接已经断了' % method)
        slot = [threading.Event(), None]
        with self.lock:
            self.next_id += 1
            i = self.next_id
            self.pending[i] = slot
            try:
                self.ws.send(json.dumps({'id': i, 'method': method, 'params': params or {}}))
            except Exception as e:
                self.pending.pop(i, None)
                raise CDPError('%s：发不出去（%s）' % (method, e))
        if not slot[0].wait(timeout):
            raise CDPError('%s 超时' % method)
        self.pending.pop(i, None)
        if 'error' in slot[1]:
            raise CDPError('%s：%s' % (method, slot[1]['error']))
        return slot[1].get('result') or {}

    def js(self, expr, timeout=60):
        """在网页里算一个表达式（可以是 async 的），拿回能 JSON 化的结果"""
        r = self.send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': True, 'userGesture': True}, timeout)
        if 'exceptionDetails' in r:
            d = r['exceptionDetails']
            raise CDPError('JS 出错：%s' % ((d.get('exception') or {}).get('description') or d.get('text')))
        return (r.get('result') or {}).get('value')

    def wait(self, expr, timeout=10.0, every=0.1):
        """等到网页里 expr 为真（按 JS 的真假算：DOM 元素也算真）；等到了返回 True，超时返回 None"""
        end = time.time() + timeout
        while True:
            try:
                if self.js('!!(%s)' % expr):
                    return True
            except CDPError:
                if not self.alive:
                    return None
            if time.time() >= end:
                return None
            time.sleep(every)

    # ---------- 页面 ----------
    def goto(self, url, timeout=30):
        self.send('Page.navigate', {'url': url})
        return self.wait("document.readyState === 'complete'", timeout)

    def viewport(self, w, h, scale=1.0):
        self.size = (w, h)
        self.send('Emulation.setDeviceMetricsOverride', {'width': w, 'height': h, 'deviceScaleFactor': scale, 'mobile': False})

    def shot(self, path):
        r = self.send('Page.captureScreenshot', {'format': 'png'})
        with open(path, 'wb') as f:
            f.write(base64.b64decode(r['data']))
        return path

    # ---------- 输入（只发给这个无头浏览器）----------
    def mouse(self, kind, x, y, button='left', clicks=1, **kw):
        self.send('Input.dispatchMouseEvent', dict({'type': kind, 'x': x, 'y': y, 'button': button, 'clickCount': clicks}, **kw))

    def click(self, x, y, clicks=1):
        self.mouse('mouseMoved', x, y, button='none', clicks=0)
        for n in range(1, clicks + 1):
            self.mouse('mousePressed', x, y, clicks=n)
            self.mouse('mouseReleased', x, y, clicks=n)

    def center(self, selector):
        """元素的中心点（先滚进视野）；找不到就是 None"""
        return self.js("""(() => { const e = document.querySelector(%s); if (!e) return null; e.scrollIntoView({block: 'nearest'});
            const r = e.getBoundingClientRect(); if (!r.width || !r.height) return null; return [r.left + r.width / 2, r.top + r.height / 2]; })()""" % json.dumps(selector))

    def click_el(self, selector, clicks=1):
        c = self.center(selector)
        if not c:
            raise CDPError('找不到能点的元素：%s' % selector)
        self.click(c[0], c[1], clicks)
        return c

    def wheel(self, x, y, dy):
        self.send('Input.dispatchMouseEvent', {'type': 'mouseWheel', 'x': x, 'y': y, 'deltaX': 0, 'deltaY': dy})

    def drag(self, x0, y0, x1, y1, steps=6):
        self.mouse('mouseMoved', x0, y0, button='none', clicks=0)
        self.mouse('mousePressed', x0, y0)
        for k in range(1, steps + 1):
            self.mouse('mouseMoved', x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps, buttons=1)
        self.mouse('mouseReleased', x1, y1)

    def key(self, name, modifiers=0):
        code = KEYS.get(name)
        base = {'key': name, 'code': name if code else ('Key' + name.upper() if len(name) == 1 and name.isalpha() else name),
                'windowsVirtualKeyCode': code or (ord(name.upper()) if len(name) == 1 else 0), 'modifiers': modifiers}
        if name == 'Enter':
            base['text'] = '\r'
        # 回车要用 keyDown（带 text）：浏览器才会像真键盘一样接着发 keypress，焦点在按钮上时才会真的按下那个按钮
        self.send('Input.dispatchKeyEvent', dict(base, type='rawKeyDown' if code and name != 'Enter' else 'keyDown'))
        if len(name) == 1:
            self.send('Input.dispatchKeyEvent', dict(base, type='char', text=name))
        self.send('Input.dispatchKeyEvent', dict(base, type='keyUp'))

    def type(self, text):
        self.send('Input.insertText', {'text': text})


class Edge(Page):
    """自己起一个无头 Edge（独立的临时用户目录、不装扩展），连到它的第一个标签页"""

    def __init__(self, width=1500, height=880, scale=1.0):
        self.port = free_port()
        self.prof = tempfile.mkdtemp(prefix='yj_cdp_')
        self.proc = _Popen([EDGE, '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-extensions',
                            '--disable-sync', '--disable-features=msEdgeSidebarV2,EdgeCollections', '--remote-allow-origins=*',
                            '--remote-debugging-port=%d' % self.port, '--user-data-dir=' + self.prof,
                            '--window-size=%d,%d' % (width, height), 'about:blank'],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws_url = find_page(self.port, 40, alive=lambda: self.proc.poll() is None)
        if not ws_url:
            code = self.proc.poll()
            self.close()
            raise CDPError('连不上无头 Edge' + ('（它退出了，返回码 %s）' % code if code is not None else ''))
        Page.__init__(self, ws_url)
        self.viewport(width, height, scale)

    def close(self):
        self.alive = False
        try:
            self.send('Browser.close', timeout=5)
        except Exception:
            pass
        try:
            self.ws.close()
        except Exception:
            pass
        try:
            self.proc.wait(8)
        except Exception:
            self.proc.kill()
        for _ in range(10):
            shutil.rmtree(self.prof, ignore_errors=True)
            if not os.path.exists(self.prof):
                break
            time.sleep(0.5)
