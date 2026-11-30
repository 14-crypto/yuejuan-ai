# -*- coding: utf-8 -*-
"""
AI 阅卷本地转发程序（配合 ai_grader.js 使用）

为什么需要它：
  大模型接口一般不允许网页跨域请求，阅卷网页里的脚本没法直接调它。
  网页脚本改成请求本机 http://127.0.0.1:8765，由本程序加上 API key 转发给大模型接口。
  API key 不写在本文件里，也不会出现在网页中：用 AI阅卷助手「设置」里填的那一把。

它还负责：
  - 把每份卷子的识别文本和分数写进 ai_grader_log.csv（Excel 可直接打开）和 ai_grader_log.jsonl
  - 提供 /grader.js，网页控制台用一行代码就能加载阅卷脚本

平时由 AI阅卷助手 启动（窗口里选网站、点启动，调的是下面的 start()）。
开发时也可以单独运行：双击 start_proxy.bat（或 python ai_grader_proxy.py），改卷期间窗口不要关，Ctrl+C 退出。
"""
import base64
import csv
import hashlib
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

# ================= 配置 =================
# 接口地址、API Key、模型都不写在这里：在 AI阅卷助手 里运行时，由软件把「设置」里填的交进来（aiconf.apply）；
# 单独运行（开发调试）时，main() 去读软件「设置」里的那一份（use_app_settings）。地址是带版本号的那一层，后面直接接 /chat/completions
API_BASE = ''
API_KEY = ''
MODEL_OVERRIDE = ''   # AI阅卷助手「设置」里选的模型（软件交进来）：转发时把网页面板请求里的 model 换成它；空 = 照网页写的
HOST = '127.0.0.1'
PORT = 8765
# 只接受这些网页发来的请求，防止别的网站借用你的 key
ALLOWED_ORIGINS = {
    'https://www.xinjiaoyu.cn',
    'https://xinjiaoyu.cn',
    'https://www.xinjiaoyu.com',
}
UPSTREAM_TIMEOUT = 180  # 秒
# =======================================

HERE = os.path.dirname(os.path.abspath(__file__))
JS_FILE = os.path.join(HERE, 'ai_grader.js')

# 面板版本自检：面板脚本是网页打开时从本程序取的一份。软件更新了（换了 exe、改了评分规则）而网页没刷新，页面上跑的还是旧面板，
# 旧规则会接着改学生的卷子。所以交给网页的脚本后面多带一小段（WATCH_JS）：每 30 秒问一次 /ping 里的面板版本，对不上就在页面顶上挂一条红色提示，
# 让老师按 F5 刷新，并让正在运行的阅卷先暂停。面板版本 = 交出去的脚本内容的指纹（改一个字就变）。四个转发程序都有这一套（只有实验的面板里是自带的）。
WATCH_NAME = '__aiGrader'   # 面板脚本挂在 window 上的名字（发现是旧面板时要用它暂停）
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


LOG_JSONL = os.path.join(HERE, 'ai_grader_log.jsonl')
LOG_CSV = os.path.join(HERE, 'ai_grader_log.csv')
IMAGE_DIR_NAME = 'ai_grader_images'  # 每份卷子的答题原图存在这里（学生答题卡，别外传，改完可以删）
IMAGE_DIR = os.path.join(HERE, IMAGE_DIR_NAME)

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

_lock = threading.Lock()
_entries = {}  # 卷子 id -> 日志条目（dict 保持首次出现的顺序）


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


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


def write_csv():
    point_names = []
    for e in _entries.values():
        for name in (e.get('points') or {}):
            if name not in point_names:
                point_names.append(name)
    header = (['题号', '进度', '时间', '图片ID', '模式', 'AI分', '提交分', '判相同', '有同有异', '字迹不清']
              + point_names + ['识别文本', '理由', '备注'])
    tmp = LOG_CSV + '.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        for e in _entries.values():
            pts = e.get('points') or {}
            final = e.get('finalScore')
            w.writerow([e.get('question', ''), e.get('progress', ''), e.get('time', ''), e.get('imageId', ''), e.get('mode', ''),
                        e.get('aiScore', ''), '' if final is None else final,
                        yes_no(e.get('same')), yes_no(e.get('mixed')), yes_no(e.get('unclear'))]
                       + [yes_no(pts.get(n)) for n in point_names]
                       + [e.get('text', ''), e.get('reason', ''), e.get('note', '')])
    try:
        os.replace(tmp, LOG_CSV)
    except PermissionError:
        log('[提示] ai_grader_log.csv 被占用（可能正在 Excel 里打开），这次没更新；ai_grader_log.jsonl 照常记录')


def save_images(entry, dataurls):
    """把这份卷子的答题原图（网页发来的 data URL）存进 ai_grader_images，返回相对路径列表"""
    os.makedirs(IMAGE_DIR, exist_ok=True)
    stamp = re.sub(r'\D', '', entry.get('time') or time.strftime('%Y%m%d%H%M%S'))[:14]
    rec = re.sub(r'[^0-9A-Za-z]', '', str(entry.get('imageId') or entry['id']))[:16] or 'img'
    files = []
    for i, url in enumerate(dataurls):
        head, b64 = url.split(',', 1) if ',' in url else ('', url)
        ext = '.png' if 'png' in head else ('.webp' if 'webp' in head else '.jpg')
        data = base64.b64decode(b64)
        name = '%s_%s_%d%s' % (stamp, rec, i + 1, ext)
        with open(os.path.join(IMAGE_DIR, name), 'wb') as f:
            f.write(data)
        files.append(IMAGE_DIR_NAME + '/' + name)
    return files


class Handler(BaseHTTPRequestHandler):
    server_version = 'AIGraderProxy/1.0'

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
        return self._json(404, {'error': 'not found'})

    def _forward(self, body):
        base, key = API_BASE, API_KEY
        if not (base and key):
            log('[没有 API Key] 请打开 AI阅卷助手，在「设置」里填好接口地址和 API Key')
            return self._json(401, {'error': {'message': '还没有 API Key：请打开「AI阅卷助手」，在「设置」里填好接口地址和 API Key'}})
        if MODEL_OVERRIDE:   # 软件「设置」里选了模型：网页面板里写的是哪个，都换成它
            try:
                payload = json.loads(body.decode('utf-8'))
                if isinstance(payload, dict):
                    payload['model'] = MODEL_OVERRIDE
                    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            except ValueError:
                pass
        req = urlrequest.Request(
            base + '/chat/completions', data=body, method='POST',
            headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        t0 = time.time()
        try:
            with urlrequest.urlopen(req, timeout=UPSTREAM_TIMEOUT) as resp:
                status, data = resp.status, resp.read()
        except urlerror.HTTPError as e:
            status, data = e.code, e.read()
        except Exception as e:
            log('[转发失败] %s' % e)
            return self._json(502, {'error': {'message': '本地转发程序连不上大模型接口：%s' % e}})
        log('大模型接口返回 %s，用时 %.1f 秒' % (status, time.time() - t0))
        if status >= 400:
            log('  错误内容：%s' % data[:300].decode('utf-8', 'replace'))
        self._send(status, data)

    def _save_log(self, body):
        try:
            entry = json.loads(body.decode('utf-8'))
        except ValueError:
            return self._json(400, {'error': 'bad json'})
        if not isinstance(entry, dict) or not entry.get('id'):
            return self._json(400, {'error': 'missing id'})
        images = entry.pop('images', None) or []  # 网页记这份时带上答题原图（data URL），存成文件后日志里只留路径
        with _lock:
            old = dict(_entries.get(entry['id']) or {})
        if images and not old.get('imageFiles'):  # 存图在锁外做，别卡住别的请求
            try:
                entry['imageFiles'] = save_images({**old, **entry}, images)
            except Exception as ex:
                log('[保存原图失败] %s：%s' % (entry.get('imageId') or entry['id'], ex))
        with _lock:
            if entry.get('imageFiles') and (_entries.get(entry['id']) or {}).get('imageFiles'):
                entry.pop('imageFiles')  # 别的请求已经存过了
            _entries.setdefault(entry['id'], {}).update(entry)
            with open(LOG_JSONL, 'a', encoding='utf-8') as f:
                f.write(json.dumps(entry, ensure_ascii=False) + '\n')
            try:
                write_csv()
            except Exception as e:
                log('[提示] 写 CSV 失败：%s' % e)
        e = _entries[entry['id']]
        final = e.get('finalScore')
        log('进度 %s  AI %s 分%s  %s' % (e.get('progress', '?'), e.get('aiScore', '?'),
                                      '' if final is None else '，提交 %s 分' % final,
                                      (e.get('text') or e.get('note') or '')[:40].replace('\n', ' ')))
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
    log('AI 阅卷转发程序已启动：http://%s:%d' % (HOST, PORT))
    try:
        log('面板脚本版本：%s（网页上的面板和它对不上时，网页顶上会出现红色提示，请按 F5 刷新）' % grader_script()[1])
    except OSError:
        pass
    log('日志文件：%s（已有 %d 条）' % (LOG_CSV, len(_entries)))
    try:
        write_csv()
    except Exception as ex:
        log('[提示] 写日志文件失败：%s' % ex)
    return server


def use_app_settings():
    """单独运行（开发调试用）时：接口地址、Key、模型，还有记录的存放位置，都和「AI阅卷助手」软件用同一份（不往源码文件夹里写学生的数据）"""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'yuejuan-app'))
    import core
    if not core.run_alone('xinjiaoyu', sys.modules[__name__]):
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
