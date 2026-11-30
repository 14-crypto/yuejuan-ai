# -*- coding: utf-8 -*-
r"""
AI 阅卷助手的"核心"：除了界面以外的所有事情都在这里——设置的读写、四个转发程序的启动 / 停止、端口被旧程序占着时的替换、
浏览器扩展的检测、AI 接口（Key、模型、测试）、阅卷日志的读取（已读、回评）、诊断信息、运行记录。

界面（ui\ 里的网页）不直接碰这些：webapi.py 把这里的方法包成本机的 HTTP 接口，网页用 fetch 调；
窗口（app.py，WebView2）只负责把网页显示出来，外加"选文件夹 / 另存为"这类系统对话框（通过 Core.dialogs 交进来）。
所以这个模块可以单独测，不用开窗口。
"""
import collections
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from urllib import request as urlrequest

import aiconf
import cleanup
import diag
import extcheck
import hub as hubmod
import logstore

APP_TITLE = 'AI 阅卷助手'
VERSION = '2.1'   # 和 build.py 里的 VERSION 一起改
FROZEN = getattr(sys, 'frozen', False)
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
ASSET_DIR = os.path.join(sys._MEIPASS, 'assets') if FROZEN else APP_DIR
UI_DIR = os.path.join(ASSET_DIR, 'ui')
SETTINGS_DIR = os.environ.get('YJ_SETTINGS_DIR') or os.path.join(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir(), 'AI阅卷助手')
SETTINGS_FILE = os.path.join(SETTINGS_DIR, 'settings.json')
SOURCE_EXT_DIR = os.path.join(os.path.dirname(APP_DIR), 'yuejuan-ext')   # 开发时的扩展源码文件夹（打包后用不到）


def _build_info():
    """build.py 写的 build_info.json（打包时间）；直接跑源码时没有这个文件"""
    try:
        with open(os.path.join(ASSET_DIR, 'build_info.json'), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


BUILD_INFO = _build_info()

if not FROZEN:  # 直接用 python 跑源码时，从隔壁四个文件夹里找转发程序
    for _sub in ('xinjiaoyu', 'zhixue', 'haoyuejuan', 'ai2k12'):
        sys.path.insert(0, os.path.join(os.path.dirname(APP_DIR), _sub))

# avatar：小方块里的字、底色、字色；domain：设置里选网站时显示的网址
PLATFORMS = [
    {'key': 'xinjiaoyu', 'name': '新教育', 'module': 'ai_grader_proxy', 'js': 'ai_grader.js', 'port': 8765,
     'unit': '份', 'domain': 'xinjiaoyu.cn', 'avatar': ('新', '#E6F4EA', '#1E8E3E')},
    {'key': 'zhixue', 'name': '智学网', 'module': 'zhixue_proxy', 'js': 'zhixue_grader.js', 'port': 8766,
     'unit': '份', 'domain': 'zhixue.com', 'avatar': ('智', '#E8F0FE', '#1A5FD8')},
    {'key': 'haoyuejuan', 'name': '阅小二', 'module': 'haoyuejuan_proxy', 'js': 'haoyuejuan_grader.js', 'port': 8767,
     'unit': '篇', 'domain': 'haoyuejuan.com', 'avatar': ('阅', '#FDF1E3', '#C25E0A')},
    {'key': 'ai2k12', 'name': '只有实验', 'module': 'ai2k12_proxy', 'js': 'ai2k12_grader.js', 'port': 8769,
     'unit': '份', 'domain': 'ai2k12.com', 'avatar': ('实', '#F1E9FB', '#7A3FC0')},
]
PLATFORM_BY_KEY = {p['key']: p for p in PLATFORMS}


def resolve_site(v):
    """网站名（新教育 / 智学网 / 阅小二 / 只有实验）或 key（xinjiaoyu / zhixue / haoyuejuan / ai2k12）-> key；认不出就是 None"""
    for p in PLATFORMS:
        if v in (p['key'], p['name']):
            return p['key']
    return None


# ======================= 设置的读写 =======================
_settings_lock = threading.RLock()   # 界面的请求、扩展检测各在各的线程里：读、"读出来改了再存回去"都要排队，不然后存的会把先存的盖掉


def load_settings():
    with _settings_lock:
        try:
            with open(SETTINGS_FILE, encoding='utf-8') as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}


def save_settings(d):
    with _settings_lock:
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_FILE + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
        except OSError:
            return False
        for n in range(6):   # 杀毒软件、索引服务偶尔会占着文件一小会儿：等一下再换
            try:
                os.replace(SETTINGS_FILE + '.tmp', SETTINGS_FILE)
                return True
            except OSError:
                time.sleep(0.03 * (n + 1))
        return False


def update_settings(change):
    """读出设置，交给 change(设置) 改，再存回去；整个过程不让别的线程插进来。返回存成功没有"""
    with _settings_lock:
        s = load_settings()
        return save_settings(change(s) or s)


# ======================= 运行记录：各转发程序的输出都收到这里 =======================
RUN_LOG_MAX = 5 * 1024 * 1024
_run_log = {'path': None}
_run_log_lock = threading.Lock()
_LINE_TIME = re.compile(r'^(\d{1,2}:\d{2}:\d{2})\s+(.*)$')
_LINE_ERR = re.compile(r'失败|出错|错误|Traceback|Error')


class LogBuffer:
    """最近的运行记录（界面的"运行记录"框从这里取，按序号只取新的）"""
    KEEP = 2500

    def __init__(self):
        self.lock = threading.Lock()
        self.lines = collections.deque(maxlen=self.KEEP)
        self.seq = 0

    def add(self, tag, text):
        m = _LINE_TIME.match(text)
        stamp, msg = (m.group(1), m.group(2)) if m else (time.strftime('%H:%M:%S'), text)
        with self.lock:
            self.seq += 1
            self.lines.append((self.seq, stamp, tag, msg, bool(_LINE_ERR.search(msg))))

    def since(self, seq, limit=KEEP):
        with self.lock:
            out = [x for x in self.lines if x[0] > seq]
            return out[-limit:], self.seq

    def clear(self):
        with self.lock:
            self.lines.clear()


LOG = LogBuffer()


def rotate_run_log(path, limit=RUN_LOG_MAX):
    """运行记录一直往后写，天长日久会很大：超过 5 MB，打开软件时把它改名成「运行记录.旧.log」（再旧的那份被覆盖），重新开始写"""
    try:
        if os.path.getsize(path) > limit:
            os.replace(path, os.path.splitext(path)[0] + '.旧.log')
            return True
    except OSError:
        pass
    return False


def emit(tag, text):
    lines = [s for s in str(text).splitlines() if s.strip()]
    if not lines:
        return
    for s in lines:
        LOG.add(tag, s)
    if _run_log['path']:
        stamp = time.strftime('%Y-%m-%d %H:%M:%S')
        try:
            with _run_log_lock, open(_run_log['path'], 'a', encoding='utf-8') as f:
                f.writelines('%s [%s] %s\n' % (stamp, tag, s) for s in lines)
        except OSError:
            pass


def say(msg):
    emit('程序', time.strftime('%H:%M:%S') + ' ' + msg)


def make_print(tag):
    """替换某个转发程序模块里的 print：它打印的每一行都进运行记录，前面标上是哪个网站"""
    def _print(*args, sep=' ', end='\n', file=None, flush=False):
        emit(tag, sep.join(str(a) for a in args))
    return _print


class Stream:
    """接管 sys.stdout / sys.stderr：exe 没有黑窗口，它们本来是 None；没接住的异常也会写到运行记录里"""

    def __init__(self, tag):
        self.tag, self.buf, self.lock = tag, '', threading.Lock()

    def write(self, s):
        with self.lock:
            parts = (self.buf + s).split('\n')
            self.buf = parts.pop()
        for line in parts:
            emit(self.tag, line)
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False


# ======================= 转发程序：载入、启动、停止 =======================
_modules = {}
_local = urlrequest.build_opener(urlrequest.ProxyHandler({}))  # 访问本机不走系统代理


def ping(port):
    try:
        with _local.open('http://127.0.0.1:%d/ping' % port, timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def probe_proxy(port):
    """这个端口上有没有一个转发程序在回应（以前单独开的、没关干净的那种）：有就返回它 /ping 的内容，没有返回 None。
    （四个转发程序的 /ping 都回 {"ok": true, "logCount": 记录数}，别的程序不会这样回）"""
    try:
        with _local.open('http://127.0.0.1:%d/ping' % port, timeout=2) as resp:
            d = json.loads(resp.read().decode('utf-8'))
        return d if isinstance(d, dict) and d.get('ok') is True and 'logCount' in d else None
    except Exception:
        return None


def port_owner(port):
    """谁在占着本机的这个端口：(进程号, 进程名)；认不出来返回 None。用系统自带的 netstat 和 tasklist。
    外部地址的端口是 0 就是在监听（不去认 LISTENING 这个词：中文系统里可能被翻译）"""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        out = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True, stdin=subprocess.DEVNULL, creationflags=flags, timeout=15).stdout.decode('oem', 'replace')
        pid = None
        for line in out.splitlines():
            m = re.match(r'^\s*TCP\s+(\S+):%d\s+\S+:0\s+\S+\s+(\d+)\s*$' % port, line)
            if m and m.group(1) in ('127.0.0.1', '0.0.0.0', '[::]', '[::1]'):
                pid = int(m.group(2))
                break
        if not pid:
            return None
        t = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/FO', 'CSV', '/NH'], capture_output=True, stdin=subprocess.DEVNULL, creationflags=flags,
                           timeout=15).stdout.decode('oem', 'replace')
        m = re.match(r'^"([^"]+)"', t.strip())
        return pid, (m.group(1) if m else '?')
    except Exception:
        return None


def stop_process(pid):
    """结束一个进程；返回有没有成功"""
    try:
        r = subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=15)
        return r.returncode == 0
    except Exception:
        return False


# 以前单独开的转发程序是 python 脚本；只有占着端口的是这几种程序，软件才会（问过用户之后）替他关掉
REPLACEABLE_PROCESSES = ('python.exe', 'pythonw.exe', 'py.exe')


def relocate(m, folder):
    """转发程序模块里的文件路径（HERE、LOG_CSV、IMAGE_DIR……都是 HERE 开头的）挪到 folder；面板脚本还在原来的地方"""
    js, old = m.JS_FILE, m.HERE
    os.makedirs(folder, exist_ok=True)
    for k, v in list(vars(m).items()):
        if k.isupper() and isinstance(v, str) and (v == old or v.startswith(old + os.sep)):
            setattr(m, k, folder + v[len(old):])
    m.JS_FILE = js


def load_platform(p, data_root):
    """载入某个网站的转发程序模块，把它的输出接到运行记录、文件路径挪到 阅卷记录\\<网站名>"""
    m = _modules.get(p['key'])
    if m:
        return m
    m = importlib.import_module(p['module'])
    m.print = make_print(p['name'])
    if FROZEN:
        m.JS_FILE = os.path.join(ASSET_DIR, p['js'])  # 面板脚本从程序里带的那份读
    relocate(m, os.path.join(data_root, p['name']))
    _modules[p['key']] = m
    return m


def run_alone(key, m):
    """转发程序单独运行（开发调试）时由它的 main() 调：接口地址、Key、模型、记录的存放位置都和软件用同一份。返回能不能阅卷"""
    s = load_settings()
    relocate(m, os.path.join(pick_data_root(s.get('data_dir')), PLATFORM_BY_KEY[key]['name']))
    return aiconf.apply(key, m, *aiconf.from_settings(s), aiconf.model_from_settings(s))


def forget(key):
    """阅卷记录清理过了：已经载入的转发程序把内存里记着的也忘掉，不然它下次写文件时会把删掉的又写回去"""
    m = _modules.get(key)
    for name in ('_entries', '_samples', '_papers', '_img_cache', '_cmd'):
        d = getattr(m, name, None)
        if isinstance(d, dict):
            d.clear()


class Runner:
    """一个网站的转发程序。state：off / starting / on / busy（端口被别的程序占着）/
    stale（端口被一个旧的转发程序占着：以前单独开的、没关干净的，它用它自己的 API Key、记录也不在本软件里，所以不拿来用，
    由用户确认后替换成本软件自带的）/ nokey（AI 接口还没填好：接口地址、API Key）/ error"""

    def __init__(self, p):
        self.p = p
        self.server = None
        self.state = 'off'
        self.gen = 0   # 每次启动 / 停止加 1：后台查"端口被谁占着"的线程回来时，靠它知道这期间动没动过本软件的服务

    def count(self):
        m = _modules.get(self.p['key'])
        return len(getattr(m, '_entries', None) or {}) if m else 0

    def start(self, data_root, on_state):
        self.gen += 1
        self.state = 'starting'
        on_state(self)

        def work():
            p = self.p
            try:
                m = load_platform(p, data_root)
                s = load_settings()
                ready = aiconf.apply(p['key'], m, *aiconf.from_settings(s), aiconf.model_from_settings(s))   # 把设置里填的接口地址、Key、选的模型交给它
                server = m.start() if ready else None
            except OSError as e:
                if probe_proxy(p['port']) is not None:
                    # 不能悄悄拿它来用：它调 AI 用的是它自己带的 Key（不是「设置」里填的），记录也写在它自己的文件夹里、不会出现在「阅卷日志」
                    say('%s：端口 %d 被一个旧的转发程序占着（可能是以前单独开的）。它用的是它自己的 API Key，记录也不会出现在本软件里；'
                        '在「服务」页点「替换并启动」，软件会关掉它、换成自带的服务' % (p['name'], p['port']))
                    state = 'stale'
                else:
                    say('%s 启动失败：端口 %d 被别的程序占用了（%s）' % (p['name'], p['port'], e))
                    state = 'busy'
            except Exception:
                say('%s 启动出错：\n%s' % (p['name'], traceback.format_exc()))
                state = 'error'
            else:
                if server is None:
                    say('%s：%s。请到「设置」页的「AI 接口」里填好，再回来启动' % (p['name'], AI_STATE_TEXT[aiconf.state_of(s)] or 'AI 接口还没填好'))
                    state = 'nokey'
                else:
                    self.server = server
                    threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.5}, daemon=True).start()
                    state = 'on'
            self.state = state
            on_state(self)

        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        self.gen += 1
        server, self.server = self.server, None
        if server:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                say('%s 停止时出错：%s' % (self.p['name'], traceback.format_exc()))
            say('%s 已停止' % self.p['name'])
        self.state = 'off'


# ======================= 剪贴板（Windows）=======================
def clipboard_get():
    """读剪贴板里的文字；没有文字返回 ''"""
    if os.name != 'nt':
        return ''
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
    u32.GetClipboardData.restype = wintypes.HANDLE
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    for _ in range(10):
        if u32.OpenClipboard(None):
            break
        time.sleep(0.03)
    else:
        return ''
    try:
        h = u32.GetClipboardData(13)   # CF_UNICODETEXT
        if not h:
            return ''
        p = k32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ''
        finally:
            k32.GlobalUnlock(h)
    finally:
        u32.CloseClipboard()


def clipboard_set(text):
    """把文字放进剪贴板；成功返回 True"""
    if os.name != 'nt':
        return False
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    data = str(text).encode('utf-16-le') + b'\x00\x00'
    for _ in range(10):
        if u32.OpenClipboard(None):
            break
        time.sleep(0.03)
    else:
        return False
    try:
        u32.EmptyClipboard()
        h = k32.GlobalAlloc(0x0002, len(data))   # GMEM_MOVEABLE
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        return bool(u32.SetClipboardData(13, h))
    finally:
        u32.CloseClipboard()


AI_STATE_TEXT = {'ok': '', 'nokey': '还没有填 AI 的 API Key', 'nobase': '还没有填 AI 的接口地址',
                 'broken': '存着的 API Key 在这台电脑上解不开（换过电脑或 Windows 账户），要重新填一次'}


def human_size(n):
    for unit, k in (('GB', 1 << 30), ('MB', 1 << 20), ('KB', 1 << 10)):
        if n >= k:
            return '%.1f %s' % (n / k, unit) if unit == 'GB' else '%d %s' % (round(n / k), unit)
    return '%d B' % n


def fmt_score(v):
    return '—' if v is None else logstore._fmt(v)


class NoDialogs:
    """没有窗口时（测试）用的"系统对话框"：什么都不选"""

    def pick_folder(self, title, initial):
        return None

    def save_file(self, title, initial_dir, name):
        return None


# ======================= 核心 =======================
class Core:
    """软件的全部状态和动作。界面通过 webapi 调这里的方法；后台线程改了状态就加一下 self.rev，界面轮询时看得到"""
    STATE_TEXT = {'on': '运行中', 'off': '没启动', 'starting': '正在启动', 'busy': '端口被别的程序占着',
                  'stale': '端口被旧的转发程序占着', 'nokey': 'AI 接口还没填好', 'error': '启动出错'}

    def __init__(self, data_root, default_data_dir, site=None, ext_dir=None, hub=None, dialogs=None):
        self.data_root, self.default_data_dir = data_root, default_data_dir
        self.site = site if site in PLATFORM_BY_KEY else None
        self.runners = [Runner(p) for p in PLATFORMS]
        self.runners_by_key = {r.p['key']: r for r in self.runners}
        self.dialogs = dialogs or NoDialogs()
        self.lock = threading.RLock()
        self.rev = 0
        self.ext_dir = ext_dir or extcheck.ensure_extension_dir(FROZEN, APP_DIR, ASSET_DIR, SOURCE_EXT_DIR, SETTINGS_DIR)
        self.ext_version = extcheck.read_version(extcheck.bundled_dir(FROZEN, ASSET_DIR, SOURCE_EXT_DIR))
        self.hub = hub or hubmod.Hub(APP_TITLE, VERSION)
        if hub is None:
            self.hub.start()
        self.known_ext_ids = set(load_settings().get('ext_ids') or [])
        self.ext_result = None
        self.ext_monitor = None
        self.store = logstore.LogStore(data_root)
        self._records = {}          # 网站 -> (日志文件的签名, 记录列表, {id: 记录})
        self._viewed = {}           # 网站 -> 看过的记录 id
        self._viewed_dirty = set()
        self._viewed_timer = None
        self._sizes = {}            # 原卷图的 (宽, 高)
        self._rec_lock = threading.RLock()
        self._viewed_lock = threading.RLock()
        self._list_error = {}       # 网站 -> 上次读日志出的错（同样的错只往运行记录里写一次）
        self._stale_asked = {}      # 网站 -> 问"要不要关掉旧程序"时说的是哪个进程
        self._client_errors = 0
        self._data_dir0 = load_settings().get('data_dir')   # 打开软件时设置里的存放位置：后来改没改，和它比
        self.data_dir_lost = ''     # 设置里的存放位置这次用不了（移动硬盘没插上之类），临时存到了别处：它原来是哪（app.py 填）
        self._cleaning = False      # 正在清理阅卷记录：这会儿不让启动服务
        self.webview2 = ''          # 界面用的 WebView2 是哪个版本（app.py 填，诊断信息里用）
        self.quit_cb = None         # 界面确认关闭后调它（app.py 交进来：关窗口）

    # ---------- 小工具 ----------
    def changed(self, *_):
        with self.lock:
            self.rev += 1

    def platform_of(self, key):
        return PLATFORM_BY_KEY[key]

    def start_monitor(self):
        self.ext_monitor = ExtMonitor(self)

    # ---------- 给界面的整体状态（界面每秒左右来取一次）----------
    def boot(self):
        """界面一打开就要的东西：不怎么变的信息 + 设置里的值"""
        s = load_settings()
        base, key = aiconf.from_settings(s)
        return {
            'title': APP_TITLE, 'version': VERSION, 'built': BUILD_INFO.get('built') or '',
            'platforms': [{'key': p['key'], 'name': p['name'], 'domain': p['domain'], 'unit': p['unit'], 'port': p['port'],
                           'avatar': list(p['avatar']), 'recheck': bool(logstore.PLATFORM_BY_KEY[p['key']].get('recheck'))} for p in PLATFORMS],
            'data_root': self.data_root, 'default_data_dir': self.default_data_dir, 'data_dir_lost': self.data_dir_lost,
            'ext_dir': self.ext_dir or '', 'ext_version': self.ext_version,
            'browsers': [name for name, _exe in extcheck.installed_browsers()],
            'ai': {'base': base, 'key': key, 'model': aiconf.model_from_settings(s), 'default_model': aiconf.DEFAULT_MODEL,
                   'default_base': aiconf.DEFAULT_BASE},
            'guide': os.path.exists(os.path.join(APP_DIR, '使用说明.txt')),
            'state': self.state(0),
        }

    def state(self, since=0):
        s = load_settings()
        ai = aiconf.state_of(s)
        lines, seq = LOG.since(int(since or 0))
        site = self.site
        r = self.runners_by_key[site] if site else None
        return {
            'rev': self.rev, 'site': site,
            'services': {x.p['key']: self._service(x) for x in self.runners},
            'nav': self._nav_status(r),
            'checklist': self._checklist(r, ai),
            'ext': self.ext_result or {'level': None, 'title': '正在检测…', 'detail': ''},
            'hub_error': ('软件和扩展之间的“报到”通道没能启动（端口 %d 被占用），现在只能靠读浏览器的设置文件来判断。' % self.hub.port) if self.hub.error else '',
            'ai': {'state': ai, 'text': AI_STATE_TEXT[ai], 'model': aiconf.model_from_settings(s)},
            'log': [list(x) for x in lines], 'log_seq': seq,
            'logs_sig': self._sig(site) if site else None,
        }

    def _sig(self, site):
        return self._sig_text(self.store.signature(site))

    def _service(self, r):
        p = r.p
        st = r.state
        detail = {'off': '点右边的「启动」开始', 'starting': '正在启动，请稍等…',
                  'on': '已记录 %d %s' % (r.count(), p['unit']), 'busy': '端口 %d 被其他程序占用，重启电脑后再试' % p['port'],
                  'stale': '旧的转发程序占着端口，点右边「替换并启动」', 'nokey': 'AI 接口还没填好，请先到「设置」里填',
                  'error': '启动出错，详情见下方运行记录'}[st]
        chip = {'off': ('off', '未启动'), 'starting': ('wait', '启动中'), 'on': ('ok', '运行中'), 'busy': ('bad', '端口被占用'),
                'stale': ('warn', '被旧程序占用'), 'nokey': ('warn', '需要设置'), 'error': ('bad', '出错了')}[st]
        button = {'off': ('启动', 'primary', 'play'), 'starting': ('启动中…', 'primary', 'loading'), 'on': ('停止', 'danger', 'stop'),
                  'nokey': ('去设置', 'primary', 'gear'), 'stale': ('替换并启动', 'primary', 'refresh')}.get(st, ('重试', 'primary', 'refresh'))
        return {'state': st, 'count': r.count() if st == 'on' else 0, 'detail': detail, 'chip': list(chip), 'button': list(button)}

    def _nav_status(self, r):
        """左下角的小状态：选中网站的服务现在怎么样"""
        if not r:
            return {'kind': 'off', 'title': '还没选阅卷网站', 'sub': '去「设置」里选一个'}
        kind, sub = {'on': ('on', '运行中 · 已记录 %d %s' % (r.count(), r.p['unit'])),
                     'off': ('off', '服务未启动'), 'starting': ('wait', '正在启动…'), 'nokey': ('warn', '需要先填 AI 接口'),
                     'busy': ('bad', '端口被占用'), 'stale': ('warn', '被旧的转发程序占着'), 'error': ('bad', '启动出错了')}[r.state]
        return {'kind': kind, 'title': r.p['name'], 'sub': sub}

    def _checklist(self, r, ai):
        """服务页「开始阅卷前」清单：四步，每一步的状态都是从软件当前的真实情况算出来的"""
        ext = self.ext_result or {}
        level = ext.get('level')
        rows = {}
        if ai == 'ok':
            rows['key'] = ('done', ('ok', '已填写'), '')
        else:
            rows['key'] = ('warn', ('warn', {'nokey': '还没填', 'nobase': '还差接口地址', 'broken': '要重新填'}[ai]), '去填写')
        if level in ('ok', 'installed'):
            txt = '运行正常' if level == 'ok' else '已安装并启用'
            if level == 'ok' and ext.get('browser'):
                txt += '（%s）' % ext['browser']
            rows['ext'] = ('done', ('ok', txt), '')
        elif level is None:
            rows['ext'] = ('todo', ('wait', '检测中…'), '')
        else:
            txt = {'old': '需要更新', 'disabled': '被关闭了', 'moved': '文件夹找不到了', 'missing': '还没有安装'}.get(level, '需要处理')
            rows['ext'] = ('warn', ('warn', txt), '去处理')
        st = r.state if r else 'off'
        if st == 'on':
            rows['run'] = ('done', ('ok', '运行中'), '')
        elif st == 'stale':
            rows['run'] = ('warn', ('warn', '旧程序占着端口'), '去处理')
        elif st == 'starting':
            rows['run'] = ('todo', ('wait', '启动中…'), '')
        elif st == 'nokey':
            rows['run'] = ('warn', ('warn', '需要先填 AI 接口'), '')
        elif st in ('busy', 'error'):
            rows['run'] = ('bad', ('bad', '端口被占用' if st == 'busy' else '出错了'), '')
        else:
            rows['run'] = ('todo', ('off', '未启动'), '')
        rows['open'] = ('todo', None, '')
        name = r.p['name'] if r else '阅卷'
        titles = {'key': ('填好 AI 接口', '接口地址和 API Key：阅卷时要靠它来批改'),
                  'ext': ('安装浏览器扩展', '装好后，阅卷网页上会自动出现 AI 面板'),
                  'run': ('启动服务', '点上面的「启动」；阅卷期间请保持本软件开着'),
                  'open': ('打开「%s」的阅卷网页' % name, '已经打开的按 F5 刷新，页面上会出现 AI 阅卷面板')}
        order = ('key', 'ext', 'run', 'open')
        first = next((k for k in order if rows[k][0] != 'done'), None)
        out = []
        for k in order:
            state, chip, link = rows[k]
            if state == 'todo' and k == first:
                state = 'now'
            out.append({'key': k, 'state': state, 'title': titles[k][0], 'sub': titles[k][1],
                        'chip': chip[1] if chip else '', 'chip_kind': chip[0] if chip else '', 'link': link})
        left = sum(1 for x in out[:3] if x['state'] != 'done')
        head = ('都准备好了，去打开阅卷网页吧', 'ok') if not left else ('还差 %d 步就能开始阅卷' % left, 'warn')
        return {'rows': out, 'headline': head[0], 'headline_kind': head[1]}

    # ---------- 选网站 ----------
    def select_site(self, key, confirmed=False):
        """设置里点了某个网站：立即生效（不用重启）并记住。正在运行的旧网站要先问一声（confirmed 为 True 才停掉）"""
        if key not in PLATFORM_BY_KEY:
            return {'ok': False, 'error': '没有这个网站'}
        if key == self.site:
            return {'ok': True}
        old = self.runners_by_key.get(self.site) if self.site else None
        if old and old.state == 'starting':
            return {'ok': False, 'inform': {'title': '请稍等', 'message': '「%s」正在启动，请等它启动完再切换。' % old.p['name']}}
        if old and old.state == 'on':
            if not confirmed:
                return {'ok': False, 'confirm': {'title': '切换阅卷网站', 'ok': '停止并切换',
                                                 'message': '切换到「%s」会先停止「%s」的服务。\n\n要继续吗？' % (self.platform_of(key)['name'], old.p['name'])}}
            old.stop()
        if old and old.state != 'on':
            old.state = 'off'   # 以前的"端口被占用 / 已有程序在运行"之类状态，换回来时重新判断
        self.flush_viewed()
        self.site = key
        if not update_settings(lambda s: s.update(platform=key)):
            say('没能保存「阅卷网站」的选择（这次有效，下次打开要重新选）')
        self.changed()
        self.probe_stale()
        return {'ok': True}

    # ---------- 服务 ----------
    def toggle(self, key):
        """服务卡片上的大按钮。返回 {'ok':…}；需要界面做别的事时带上 goto（比如去设置填 key）或 confirm（替换旧程序）"""
        r = self.runners_by_key.get(key)
        if not r:
            return {'ok': False}
        if r.state == 'starting':
            return {'ok': True}
        if self._cleaning and r.state != 'on':
            return {'ok': False, 'error': '正在清理阅卷记录，请等它清理完再启动'}
        if r.state == 'nokey':
            ai = aiconf.state_of(load_settings())
            if ai == 'ok':
                r.state = 'off'    # 设置里其实已经填好了（比如手动改过设置文件）：直接再试一次
            else:
                return {'ok': False, 'goto': 'settings', 'focus': 'base' if ai == 'nobase' else 'key'}
        if r.state == 'on':
            r.stop()
            self.changed()
        elif r.state == 'stale':
            return self.replace_stale(key)
        else:
            r.start(self.data_root, self.changed)
        return {'ok': True}

    def replace_stale(self, key, confirmed=False):
        """端口被一个旧的转发程序占着：先问一声，确认后关掉它，再启动本软件自带的服务（用「设置」里填的 Key、记录存进本软件）。
        软件只会关 python 程序（以前单独开的转发程序都是 python 脚本），别的程序占着端口时只提示、不动它"""
        r = self.runners_by_key.get(key)
        if not r:
            return {'ok': False}
        p = r.p
        if confirmed and probe_proxy(p['port']) is None:   # 问的这会儿它自己退出了：直接启动（端口要是被别的程序占了，启动时会照常提示）
            r.state = 'off'
            r.start(self.data_root, self.changed)
            return {'ok': True}
        owner = port_owner(p['port'])
        if not owner:
            return {'ok': False, 'inform': {'title': '没能认出占着端口的程序', 'kind': 'warn',
                                            'message': '端口 %d 上有一个旧的转发程序，但软件没能认出是哪个程序在占着它。\n\n'
                                                       '请重启电脑后再试，或者在任务管理器里把它（一般是「python.exe」）结束掉。' % p['port']}}
        pid, name = owner
        if name.lower() not in REPLACEABLE_PROCESSES:
            return {'ok': False, 'inform': {'title': '不能替你关掉它', 'kind': 'warn',
                                            'message': '占着端口 %d 的是「%s」（进程号 %d），不像是以前单独开的转发程序（那种是 python.exe），软件不会去关别的程序。\n\n'
                                                       '请先自己把它关掉，再点「重试」。' % (p['port'], name, pid)}}
        if not confirmed or self._stale_asked.get(key) != pid:   # 没问过，或者占着端口的已经换成另一个进程了：（重新）问，说清楚要关的是哪个
            self._stale_asked[key] = pid
            return {'ok': False, 'confirm': {'title': '替换旧的转发程序', 'ok': '关掉并启动', 'action': 'replace', 'site': key,
                                             'message': '端口 %d 被一个旧的转发程序占着（%s，进程号 %d）。\n\n'
                                                        '它是以前单独开的「%s」转发程序：调 AI 用的是它自己带的 API Key（不是你在「设置」里填的那把），'
                                                        '记录也不会出现在本软件的「阅卷日志」里。\n\n'
                                                        '关掉它，换成本软件自带的服务吗？阅卷网页会自动连到本软件，在页面上点一下「开始」就能接着阅卷。'
                                                        % (p['port'], name, pid, p['name'])}}
        r.state = 'starting'
        self.changed()

        def work():
            ok = stop_process(pid)
            for _ in range(20):                      # 最多等 5 秒，等它真的退出、端口放开
                if ok and probe_proxy(p['port']) is None:
                    break
                time.sleep(0.25)
            say('%s：%s旧的转发程序（%s，进程号 %d）' % (p['name'], '已关掉' if ok else '没能关掉', name, pid))
            r.state = 'off'
            r.start(self.data_root, self.changed)
        threading.Thread(target=work, daemon=True).start()
        return {'ok': True}

    def probe_stale(self):
        """看一眼：选中的网站，端口是不是已经被旧的转发程序占着了（是的话卡片马上提示，不用等到点「启动」才发现）"""
        r = self.runners_by_key.get(self.site) if self.site else None
        if not r or r.state != 'off':
            return
        gen0 = r.gen

        def work():
            stale = probe_proxy(r.p['port']) is not None
            if stale and r.state == 'off' and r.gen == gen0:   # 这期间没启动 / 停止过：占着端口的才不是我们自己的服务
                r.state = 'stale'
                say('%s：端口 %d 已经被一个旧的转发程序占着。它用的是它自己的 API Key，记录也不会出现在本软件里；点「替换并启动」换成本软件自带的服务'
                    % (r.p['name'], r.p['port']))
                self.changed()
        threading.Thread(target=work, daemon=True).start()

    def running(self):
        return [r.p['name'] for r in self.runners if r.state in ('on', 'starting')]

    def shutdown(self):
        for r in self.runners:
            if r.state == 'on':
                r.stop()
        self.flush_viewed()
        if self.ext_monitor:
            self.ext_monitor.stop()
        self.hub.stop()

    def quit(self, confirmed=False):
        names = self.running()
        if names and not confirmed:
            return {'ok': False, 'confirm': {'title': '要关闭软件吗？', 'ok': '关闭', 'cancel': '继续阅卷', 'danger': True, 'action': 'quit',
                                             'message': '关闭这个窗口，%s的 AI 阅卷就停了。\n\n确定要关闭吗？' % '、'.join(names)}}
        self.shutdown()
        if self.quit_cb:
            threading.Thread(target=self.quit_cb, daemon=True).start()
        return {'ok': True}

    # ---------- AI 接口 ----------
    def apply_ai(self):
        """设置里的 AI 接口（API Key、模型）改了：交给已经载入的转发程序（服务开着也马上生效），
        并让之前因为没填 key 停住的网站恢复成可以启动"""
        s = load_settings()
        base, key = aiconf.from_settings(s)
        model = aiconf.model_from_settings(s)
        for k, m in list(_modules.items()):
            aiconf.apply(k, m, base, key, model)
        if base and key:
            for r in self.runners:
                if r.state == 'nokey':
                    r.state = 'off'
        else:
            lost = [r.p['name'] for r in self.runners if r.state == 'on']
            if lost:
                say('%s：API Key 已清除，现在阅卷会失败。请重新填好 Key' % '、'.join(lost))
        self.changed()

    @staticmethod
    def clean_ai(base, key, model):
        """输入框里的 (接口地址, key, 模型) 清理一下；哪一项不对返回 (None, 原因)"""
        key, err = aiconf.clean_key(key)
        if not err:
            base, err = aiconf.clean_base(base)
        if not err and key and not base:
            err = aiconf.NEED_BASE
        if not err:
            model, err = aiconf.clean_model(model)
        return (None, err) if err else ((base, key, model), '')

    def ai_save(self, base, key, model):
        got, err = self.clean_ai(base, key, model)
        if err:
            return {'ok': False, 'error': err}
        base, key, model = got
        if not update_settings(lambda s: aiconf.to_settings(s, base, key, model)):
            return {'ok': False, 'error': '没能保存：设置文件写不进去，请检查磁盘'}
        self.apply_ai()
        return {'ok': True, 'base': base, 'key': key, 'model': model, 'cleared': not key}

    def ai_test(self, base, key, model):
        got, err = self.clean_ai(base, key, model)
        if err:
            return {'ok': False, 'error': err}
        base, key, model = got
        if not key:   # 框里空着就说空着，不能拿已经保存的那把去测：测完说"通过，点保存就用它"，一保存就把 Key 清掉了
            return {'ok': False, 'level': 'warn', 'error': '先填好 API Key 再测试'}
        mt = aiconf.GRADING_MAX_TOKENS.get(self.site, aiconf.GRADING_MAX_TOKENS_DEFAULT)   # 和选中网站阅卷时一样
        res = aiconf.test_ai(base, key, model, max_tokens=mt)
        return {'ok': True, 'base': base, 'key': key, 'model': model, **res}

    def ai_models(self, base, key, check_only=False):
        """这把 Key 能用哪些模型（框里没填 Key 就用已经保存的那把）。check_only：只看 Key 和地址填得对不对，不去问接口"""
        key, err = aiconf.clean_key(key)
        if not err:
            base, err = aiconf.clean_base(base)
        if err:
            return {'ok': False, 'level': 'err', 'error': err}
        key = key or aiconf.from_settings(load_settings())[1]
        if not base:
            return {'ok': False, 'level': 'warn', 'error': aiconf.NEED_BASE}
        if not key:
            return {'ok': False, 'level': 'warn', 'error': '先填好 API Key，才能看这把 Key 能用哪些模型'}
        if check_only:
            return {'ok': True}
        ids, err = aiconf.list_models(base, key)
        return {'ok': ids is not None, 'models': ids or [], 'error': err}

    @staticmethod
    def ai_paste():
        """Key 旁边的「粘贴」：剪贴板里的文字清理成 Key（去掉空格、引号、Bearer）"""
        key, err = aiconf.clean_key(clipboard_get())
        if err or not key:
            return {'ok': False, 'error': err or '剪贴板里没有文字：先在别处把 Key 复制好，再点「粘贴」'}
        return {'ok': True, 'key': key}

    @staticmethod
    def ai_clean_model(name):
        model, err = aiconf.clean_model(name)
        return {'ok': False, 'error': err} if err else {'ok': True, 'model': model}

    # ---------- 阅卷记录的存放位置 ----------
    def data_dir_pick(self):
        d = self.dialogs.pick_folder('选择阅卷记录的存放位置', self.data_root)
        if not d:
            return {'ok': False, 'cancelled': True}
        d = os.path.abspath(d)
        d = d if os.path.basename(d) == '阅卷记录' else os.path.join(d, '阅卷记录')
        if not update_settings(lambda s: s.update(data_dir=d)):
            return {'ok': False, 'error': '保存设置失败，请换个位置再试。'}
        return {'ok': True, 'path': d}

    def data_dir_reset(self):
        if 'data_dir' not in load_settings():
            return {'ok': True, 'already': True}

        def drop(s):
            s.pop('data_dir', None)
        if not update_settings(drop):
            return {'ok': False, 'error': '保存设置失败，请稍后再试。'}
        return {'ok': True, 'path': self.default_data_dir}

    def data_dir_info(self):
        """current 现在用着的；saved 设置里存的；changed 这次打开以后改过、要重启才生效；same 现在用的就是默认位置；
        lost 设置里的位置这次用不了，临时存到了 current"""
        saved = load_settings().get('data_dir')
        return {'ok': True, 'current': self.data_root, 'saved': saved or self.default_data_dir, 'default': self.default_data_dir,
                'changed': saved != self._data_dir0, 'same': same_path(self.data_root, self.default_data_dir), 'lost': self.data_dir_lost}

    # ---------- 清理阅卷记录 ----------
    def records_overview(self, before=''):
        """「清理阅卷记录」窗口要的：每个网站一共几份，以及 before 这一天之前（空着就是全部）的有几份、几张图、占多大"""
        before = cleanup.good_date(before)
        if before is None:
            return {'ok': False, 'error': '日期写得不对'}
        out = []
        for r in self.runners:
            try:
                d = cleanup.plan(self.store, r.p['key'], before)
            except OSError as e:
                return {'ok': False, 'error': '「%s」的记录读不出来：%s' % (r.p['name'], e)}
            out.append(dict(d, key=r.p['key'], size=human_size(d['bytes']), running=r.state in ('on', 'starting')))
        return {'ok': True, 'before': before, 'sites': out}

    def records_clean(self, sites, before='', everything=False):
        """删掉这几个网站在 before 这一天之前的记录和原卷图；everything 才是全部删掉——光是没给日期不算：
        哪天界面上出了岔子、日期是空的，也不能因此把全部记录都删了。服务开着的网站要先停：不然 AI 正批着的这份会写乱"""
        before = cleanup.good_date(before)
        todo = [r for r in self.runners if r.p['key'] in sites]
        if before is None or not todo or bool(before) == bool(everything):
            return {'ok': False, 'error': '先选要清理的网站和日期'}
        with self.lock:
            busy = [r.p['name'] for r in todo if r.state in ('on', 'starting')]
            if busy:
                return {'ok': False, 'error': '「%s」正在运行。先到「服务」页停止它，再来清理' % '」「'.join(busy)}
            if self._cleaning:
                return {'ok': False, 'error': '正在清理，请稍等'}
            self._cleaning = True
        count = images = size = 0
        failed, done = [], []
        try:
            self.flush_viewed()      # 还没存盘的“看过了”先存掉：不然清理完它才写，又把清掉的编号写回去
            for r in todo:
                key = r.p['key']
                try:
                    d = cleanup.clean(self.store, key, before)
                except OSError as e:
                    failed.append('「%s」的日志文件（%s），这个网站的没有删' % (r.p['name'], e.strerror or e))
                    continue
                count, images, size = count + d['count'], images + d['images'], size + d['bytes']
                failed += d['failed']
                done.append(r.p['name'])
                forget(key)
                with self._rec_lock:
                    self._records.pop(key, None)
                with self._viewed_lock:
                    self._viewed.pop(key, None)
                    self._viewed_dirty.discard(key)
            if done:
                with _run_log_lock:
                    for path in (_run_log['path'], os.path.splitext(_run_log['path'])[0] + '.旧.log') if _run_log['path'] else ():
                        if not cleanup.trim_run_log(path, done, before):
                            failed.append(os.path.basename(path))
                say('清理阅卷记录：%s，%s，删掉了 %d 份记录、%d 张原卷图，腾出 %s' % (
                    '、'.join(done), ('%s 之前的' % before) if before else '全部', count, images, human_size(size)))
        finally:
            self._cleaning = False
        self.changed()
        return {'ok': bool(done), 'count': count, 'images': images, 'size': human_size(size), 'failed': failed,
                'error': '' if done else '没有清理成：' + '；'.join(failed)}

    # ---------- 打开文件夹 / 文件 ----------
    def open_path(self, what):
        target = {'data_root': self.data_root, 'ext_dir': self.ext_dir,
                  'guide': os.path.join(APP_DIR, '使用说明.txt')}.get(what)
        if what == 'logs_folder':
            target = self.store.folder_dir(self.site) if self.site else self.data_root
        try:
            if what in ('logs_folder', 'data_root'):
                os.makedirs(target, exist_ok=True)
            if not target or not os.path.exists(target):
                return {'ok': False, 'error': '找不到' + {'ext_dir': '扩展文件夹', 'guide': '使用说明'}.get(what, '这个文件夹') + ('：' + target if target else '')}
            os.startfile(target)
        except OSError as e:
            return {'ok': False, 'error': '打不开：%s' % e}
        return {'ok': True}

    # ---------- 浏览器扩展 ----------
    def on_ext_status(self, r):
        self.ext_result = r
        self.changed()

    def remember_ext_id(self, ext_id):
        """扩展第一次向软件报到：记下它的 ID。以后就算它的文件夹被删了，也认得出浏览器里那条记录"""
        if ext_id in self.known_ext_ids:
            return
        self.known_ext_ids.add(ext_id)
        update_settings(lambda s: s.update(ext_ids=sorted(self.known_ext_ids)))

    def recheck_ext(self):
        if self.ext_monitor:
            self.ext_monitor.kick_now()
        return {'ok': True}

    def copy_address(self, browser):
        """只把扩展管理页的地址复制好（浏览器已经开着时用）"""
        addr = extcheck.extensions_address(browser) or 'edge://extensions'
        return {'ok': True, 'address': addr, 'opened': False, 'copied': bool(clipboard_set(addr))}

    def open_extensions_page(self, browser):
        """打开浏览器，并把扩展管理页的地址复制好。
        不能直接让浏览器打开 edge://extensions：浏览器会无视命令行里的内部页面地址，只开一个新标签页（实测）。
        所以打开软件自己提供的一个普通网页（联络站里的提示页），上面写着怎么粘贴：Ctrl+L、Ctrl+V、回车"""
        exe, addr = extcheck.find_browser_exe(browser), extcheck.extensions_address(browser)
        if not exe or not addr:
            return {'ok': False, 'inform': {'title': '没有找到浏览器', 'kind': 'warn',
                                            'message': '没有找到 %s。请自己打开浏览器，在地址栏输入 %s 再回车。' % (browser, addr or '')}}
        copied = bool(clipboard_set(addr))
        page = ('http://127.0.0.1:%d/guide/extensions?b=%s' % (self.hub.port, browser)) if self.hub.server else 'about:blank'
        try:
            subprocess.Popen([exe, page], creationflags=0x08000000)   # CREATE_NO_WINDOW：不闪黑框
        except OSError as e:
            say('打开 %s 失败：%s' % (browser, e))
            return {'ok': True, 'address': addr, 'opened': False, 'failed': True, 'copied': copied}
        return {'ok': True, 'address': addr, 'opened': True, 'copied': copied}

    def copy_ext_path(self):
        if not self.ext_dir:
            return {'ok': False}
        return {'ok': clipboard_set(self.ext_dir)}

    # ---------- 诊断信息 ----------
    def diag_info(self):
        """收集"软件现在是什么情况"，交给 diag.py 排版打包。只收软件自己的状态，不含学生的任何数据"""
        import platform
        s = load_settings()
        base, key = aiconf.from_settings(s)
        ext = self.ext_result or {}
        try:
            free = '%.1f GB' % (shutil.disk_usage(self.data_root).free / 2 ** 30)
        except OSError:
            free = ''
        records = {}
        for p in logstore.PLATFORMS:   # 只数有几份，不读内容
            ids = set()
            try:
                with open(os.path.join(self.data_root, p['folder'], p['jsonl']), encoding='utf-8', errors='replace') as f:
                    for line in f:
                        try:
                            ids.add(json.loads(line).get('id'))
                        except (ValueError, AttributeError):
                            pass
            except OSError:
                continue
            records[p['name']] = '%d' % len(ids)
        return {
            'now': time.strftime('%Y-%m-%d %H:%M:%S'), 'version': VERSION, 'built': BUILD_INFO.get('built') or '（直接运行源码，没有打包）',
            'exe': sys.executable if FROZEN else '直接运行源码：' + os.path.abspath(__file__),
            'site': self.platform_of(self.site)['name'] if self.site else '',
            'data_root': self.data_root, 'free': free, 'settings_dir': SETTINGS_DIR,
            'windows': '%s（%s）' % (platform.platform(), platform.version()),
            'screen': self.screen_info(),
            'python': platform.python_version(), 'webview2': self.webview2,
            'hub': '端口 %s，%s' % (self.hub.port, '在运行' if self.hub.server else '没有启动成功'),
            'services': [{'name': x.p['name'], 'port': x.p['port'], 'state': self.STATE_TEXT.get(x.state, x.state), 'ping': False, 'panel_ver': ''}
                         for x in self.runners],
            'ai_base': base or '（没填）', 'ai_model': aiconf.model_from_settings(s),
            'ai_key': ('已填（%d 个字符）' % len(key)) if key else AI_STATE_TEXT[aiconf.state_of(s)],
            'ext': {k: ext.get(k) for k in ('title', 'detail', 'browser', 'version')},
            'ext_bundled': self.ext_version, 'ext_dir': self.ext_dir, 'records': records,
        }

    screen = ''

    def screen_info(self):
        return self.screen or '（不详）'

    def export_diag(self):
        """「导出诊断信息」：让用户挑个地方存，把软件现在的情况（不含学生的数据）打成 zip"""
        from concurrent.futures import ThreadPoolExecutor
        initdir = os.path.join(os.environ.get('USERPROFILE') or '', 'Desktop')
        dest = self.dialogs.save_file('导出诊断信息', initdir if os.path.isdir(initdir) else self.data_root, diag.default_name())
        if not dest:
            return {'ok': False, 'cancelled': True}
        if not dest.lower().endswith('.zip'):
            dest += '.zip'
        info, settings = self.diag_info(), load_settings()
        secrets = [aiconf.from_settings(settings)[1]]
        # 每个端口上有没有转发程序在回应、回的面板脚本版本。Windows 上连一个没人听的本机端口要等约 2 秒才报"拒绝"，四个一起问
        with ThreadPoolExecutor(max_workers=len(info['services'])) as pool:
            for s, d in zip(info['services'], pool.map(lambda s: probe_proxy(s['port']), info['services'])):
                s['ping'], s['panel_ver'] = d is not None, (d or {}).get('ver') or ''
        try:
            diag.write_zip(dest, info, settings, _run_log['path'], secrets, [p['name'] for p in PLATFORMS], os.path.expanduser('~'))
        except OSError as e:
            return {'ok': False, 'error': '文件写不进去：%s\n\n换一个位置再试一次（比如桌面）。' % e}
        say('已导出诊断信息：%s' % dest)
        return {'ok': True, 'path': dest}

    # ---------- 界面里没接住的错 ----------
    def client_error(self, text):
        """写进运行记录，「导出诊断信息」里就看得到。一次最多记 20 条，免得刷屏"""
        self._client_errors += 1
        if self._client_errors <= 20:
            emit('程序', '界面出错：' + str(text)[:1500])
        return {'ok': True}

    # ---------- 阅卷日志 ----------
    def _load_records(self, site, force=False):
        """(指纹, 记录, {id: 记录})。指纹在读之前取：读的时候又来了新的，指纹就对不上，下一次轮询会再读一遍，不会漏掉"""
        sig = self.store.signature(site)
        cached = self._records.get(site)
        if cached and cached[0] == sig and not force:
            return cached
        with self._rec_lock:
            cached = self._records.get(site)
            if cached and cached[0] == sig and not force:
                return cached
            recs = self.store.records(site) if sig is not None else []
            cached = (sig, recs, {r['id']: r for r in recs})
            self._records[site] = cached
            return cached

    @staticmethod
    def _sig_text(sig):
        return None if sig is None else '-'.join(str(x) for x in sig)

    def logs_list(self, site, force=False):
        """左边列表要的：每份的摘要（不含评语全文），外加统计、已读。force：日志没变也重新读（比如图片文件夹刚放回来）"""
        if site not in PLATFORM_BY_KEY:
            return {'ok': False, 'records': [], 'error': '没有这个网站'}
        p = self.platform_of(site)
        sig0 = self.store.signature(site)
        try:
            sig, recs, _by = self._load_records(site, force)
        except Exception as e:   # 同样的错只往运行记录里写一次，别每秒刷一屏
            text = '%s: %s' % (type(e).__name__, e)
            if self._list_error.get(site) != text:
                self._list_error[site] = text
                emit('程序', '读「%s」的阅卷日志出错：\n%s' % (p['name'], traceback.format_exc()))
            return {'ok': False, 'records': [], 'sig': self._sig_text(sig0), 'error': '「%s」的日志文件读不出来（%s）' % (p['name'], text)}
        self._list_error.pop(site, None)
        viewed = self._viewed_of(site)
        scores = [r['ai'] for r in recs if r['ai'] is not None]
        rows = []
        for r in recs:
            rows.append({'id': r['id'], 'seq': r['seq'], 'code': r['code'], 'label': r['label'], 'title': r['title'], 'time': r['time'],
                         'ai': r['ai'], 'final': r['final'], 'full': r['full'], 'flag': r['flag'], 'images': len(r['images']),
                         'unread': r['id'] not in viewed, 'recheck': r.get('recheck')})
        return {'ok': True, 'site': site, 'name': p['name'], 'unit': p['unit'], 'records': rows, 'sig': self._sig_text(sig),
                'recheck': self.store.supports_recheck(site),
                'stats': {'count': len(recs), 'min': min(scores) if scores else None, 'max': max(scores) if scores else None,
                          'queued': sum(1 for r in recs if r.get('recheck') and r['recheck']['state'] == 'queued')}}

    def logs_storage(self, site):
        """列表底下那行字：图片占了多少、磁盘还剩多少（图多、放在网络盘上时会慢，所以和列表分开取）"""
        if site not in PLATFORM_BY_KEY:
            return {'ok': False}
        total = 0
        try:
            for ent in os.scandir(self.store.images_dir(site)):
                if ent.is_file():
                    total += ent.stat().st_size
        except OSError:
            pass
        try:
            free = human_size(shutil.disk_usage(self.data_root).free)
        except OSError:
            free = ''
        return {'ok': True, 'images': human_size(total), 'free': free}

    def logs_detail(self, site, rid):
        if site not in PLATFORM_BY_KEY:
            return {'ok': False, 'error': '没有这个网站'}
        _sig, _recs, by = self._load_records(site)
        r = by.get(rid)
        if not r:
            return {'ok': False, 'error': '这一份找不到了（日志可能刚更新过），点「刷新」试试'}
        imgs = []
        for i, path in enumerate(r['images']):
            size, ver = self._size_of(path)
            imgs.append({'i': i, 'w': size[0] if size else 1000, 'h': size[1] if size else 1400, 'v': ver, 'bad': size is None})
        return {'ok': True, 'record': {k: r[k] for k in ('id', 'seq', 'code', 'label', 'title', 'time', 'mode', 'ai', 'final', 'full',
                                                           'meta', 'items', 'sections', 'flag', 'recheck')}, 'images': imgs}

    def _size_of(self, path):
        """((宽, 高), 版本)：读不出来的图宽高是 None（不缓存：可能只是暂时被别的程序占着）。版本 = 修改时间 + 大小，图换了网页才会重新取"""
        try:
            st = os.stat(path)
            ver = '%x-%x' % (st.st_mtime_ns, st.st_size)
        except OSError:
            return None, '0'
        hit = self._sizes.get(path)
        if hit and hit[1] == ver:
            return hit
        try:
            from PIL import Image
            with Image.open(path) as im:
                size = im.size
        except Exception:
            return None, ver
        self._sizes[path] = (size, ver)
        return size, ver

    def image_path(self, site, rid, idx):
        """原卷图的文件路径：只认日志里这一份记着的图（不按网页给的路径读文件）"""
        if site not in PLATFORM_BY_KEY:
            return None
        _sig, _recs, by = self._load_records(site)
        r = by.get(rid)
        if not r or not (0 <= idx < len(r['images'])):
            return None
        return r['images'][idx]

    def _viewed_of(self, site):
        with self._viewed_lock:
            if site not in self._viewed:
                ids = set()
                try:
                    with open(self.store.viewed_path(site), encoding='utf-8') as f:
                        ids = set(json.load(f).get('ids') or [])
                except (OSError, ValueError, AttributeError):
                    pass
                self._viewed[site] = ids
            return self._viewed[site]

    def mark_viewed(self, site, ids):
        if site not in PLATFORM_BY_KEY:
            return {'ok': False}
        with self._viewed_lock:
            v = self._viewed_of(site)
            new = [i for i in ids if i not in v]
            if new:
                v.update(new)
                self._viewed_dirty.add(site)
                if self._viewed_timer:
                    self._viewed_timer.cancel()
                self._viewed_timer = threading.Timer(1.5, self.flush_viewed)   # 翻页时隔 1.5 秒存一次，关软件、换网站时也会存
                self._viewed_timer.daemon = True
                self._viewed_timer.start()
        return {'ok': True}

    def flush_viewed(self):
        """把"看过了"的记录存盘"""
        with self._viewed_lock:
            for site in list(self._viewed_dirty):
                path = self.store.viewed_path(site)
                try:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path + '.tmp', 'w', encoding='utf-8') as f:
                        json.dump({'ids': sorted(self._viewed.get(site) or [])}, f, ensure_ascii=False)
                    os.replace(path + '.tmp', path)
                    self._viewed_dirty.discard(site)
                except OSError:
                    pass

    def set_recheck(self, site, rid, score):
        """日志页「人工审核（回评）」：score 为 None 就是撤销"""
        if site not in PLATFORM_BY_KEY or not self.store.supports_recheck(site):
            return {'ok': False, 'error': '这个网站不支持回评'}
        _sig, _recs, by = self._load_records(site)
        r = by.get(rid)
        if not r:
            return {'ok': False, 'error': '这一份找不到了，刷新一下'}
        if score is None:
            self.store.clear_recheck(site, rid)
            return {'ok': True, 'recheck': None}
        if r['final'] is None:
            return {'ok': False, 'error': '这份还没有提交过分数，没有什么可回评的'}
        full = int(r['full']) if r.get('full') else 15
        txt = str(score).strip().replace('分', '')
        if not re.fullmatch(r'\d{1,3}', txt) or not 0 <= int(txt) <= full:
            return {'ok': False, 'error': '请填 0～%d 的整数。' % full}
        score = int(txt)
        if abs(score - r['final']) < 1e-9:
            self.store.clear_recheck(site, rid)
            return {'ok': True, 'recheck': None, 'same': True, 'score': score}
        try:
            self.store.set_recheck(site, rid, score)
        except OSError as e:
            return {'ok': False, 'error': '没能保存：%s' % e}
        return {'ok': True, 'recheck': {'mark': score, 'at': None, 'state': 'queued', 'note': '', 'doneAt': ''}, 'score': score}


class ExtMonitor:
    """后台线程：每 3 秒把"浏览器配置里的记录"和"扩展的报到"合成一个状态，变了就交给 Core。
    读浏览器配置文件比较慢一点，每 5 秒才读一次；点「重新检测」会立刻重读"""
    SCAN_EVERY = 5

    def __init__(self, core):
        self.core = core
        self.kick = threading.Event()
        self.force_scan = False
        self.alive = True
        self.last = None
        self.findings = []
        self.scanned_at = 0.0
        threading.Thread(target=self._run, daemon=True).start()

    def kick_now(self):
        self.force_scan = True
        self.kick.set()

    def stop(self):
        self.alive = False
        self.kick.set()

    def compute(self):
        now = time.time()
        if self.force_scan or now - self.scanned_at >= self.SCAN_EVERY:
            self.force_scan = False
            self.scanned_at = now
            self.findings = extcheck.scan(known_ids=tuple(self.core.known_ext_ids))
        hb = self.core.hub.latest()
        if hb and hb['id'] not in self.core.known_ext_ids:
            self.core.remember_ext_id(hb['id'])
        return extcheck.evaluate(self.findings, hb, self.core.ext_version, now)

    def _run(self):
        while self.alive:
            try:
                res = self.compute()
                if res != self.last:
                    self.last = res
                    self.core.on_ext_status(res)
            except Exception:
                emit('程序', '检测浏览器扩展时出错：\n' + traceback.format_exc())
            self.kick.wait(3)
            self.kick.clear()


# ======================= 启动前的准备 =======================
def migrate_settings():
    """老版本存的设置（API Key 是明文、没写接口地址）换成现在的写法。打开软件时调一次"""
    with _settings_lock:
        s = load_settings()
        if aiconf.migrate(s):
            save_settings(s)


def same_path(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def default_data_dir():
    """阅卷记录（学生的答题图、分数）默认放哪：本地应用数据\\AI阅卷助手\\阅卷记录。
    不放在软件旁边：软件常被放在桌面、U 盘、共享文件夹里，整个文件夹发给别人就把学生的卷子也发出去了，换新版解压到别处记录又"不见了"；
    也不放「文档」：那里常被 OneDrive 自动同步到网上。
    老版本是放在软件旁边的：那里已经有记录的，接着用那里，不然老用户会以为记录丢了"""
    old = os.path.join(APP_DIR, '阅卷记录')
    if FROZEN and any(os.path.exists(os.path.join(old, p['folder'], p['jsonl'])) for p in logstore.PLATFORMS):
        return old
    return os.path.join(SETTINGS_DIR, '阅卷记录')


def pick_data_root(preferred):
    """阅卷记录放哪：设置里选的位置，没选就是默认位置；写不进去就依次往下退"""
    cands = ([preferred] if isinstance(preferred, str) and preferred else []) + [default_data_dir(), os.path.join(SETTINGS_DIR, '阅卷记录')]
    for d in cands:
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, '.write_test')
            with open(probe, 'w', encoding='utf-8') as f:
                f.write('ok')
            os.remove(probe)
            return d
        except OSError:
            continue
    raise SystemExit('找不到能保存阅卷记录的文件夹')


def running_from_temp():
    """在压缩包里直接双击 exe，解压软件会把它放到临时文件夹里运行：阅卷记录会丢，扩展也装不上"""
    if not FROZEN:
        return False
    try:
        tmp = os.path.normcase(os.path.realpath(tempfile.gettempdir())).rstrip('\\/')
        here = os.path.normcase(os.path.realpath(APP_DIR))
    except Exception:
        return False
    return here == tmp or here.startswith(tmp + os.sep)


def clean_stale_unpack(min_age=3600):
    """软件是单个 exe：每次打开先解压到 %TEMP%\\_MEI…（约 60 MB），正常退出时自动删掉；被强制结束（关机、任务管理器）就会留下来。
    打开以后顺手清掉自己以前留下的：只认里面有本软件面板脚本的文件夹；正在用的改不了名，自然就跳过了。返回清掉几个"""
    if not FROZEN:
        return 0
    me = os.path.normcase(os.path.realpath(sys._MEIPASS))
    tmp, n = os.path.dirname(sys._MEIPASS), 0
    try:
        names = os.listdir(tmp)
    except OSError:
        return 0
    for name in names:
        d = os.path.join(tmp, name)
        try:
            if not name.startswith('_MEI') or os.path.normcase(os.path.realpath(d)) == me:
                continue
            if not (os.path.isfile(os.path.join(d, 'assets', 'ai_grader.js')) and os.path.isfile(os.path.join(d, 'assets', 'build_info.json'))):
                continue   # 别的软件的，不碰
            if time.time() - os.path.getmtime(d) < min_age:
                continue
            gone = os.path.join(tmp, '_MEI_old_%s_%d' % (name[4:], os.getpid()))
            os.rename(d, gone)
            shutil.rmtree(gone, ignore_errors=True)
            n += 1
        except OSError:
            continue
    return n


def parse_args(argv):
    opts = {'start': False, 'site': None, 'data': None, 'page': None}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--start':
            opts['start'] = True
            # 旧写法 --start 阅小二：后面跟的是网站名就当作 --site；跟 all 或别的就忽略
            if i + 1 < len(argv) and not argv[i + 1].startswith('--'):
                i += 1
                site = resolve_site(argv[i].split(',')[0].strip())
                if site and not opts['site']:
                    opts['site'] = site
        elif a == '--site' and i + 1 < len(argv):
            i += 1
            opts['site'] = resolve_site(argv[i].strip())
        elif a == '--data' and i + 1 < len(argv):
            i += 1
            opts['data'] = os.path.abspath(argv[i])
        elif a == '--page' and i + 1 < len(argv):
            i += 1
            opts['page'] = argv[i].strip()
        i += 1
    return opts
