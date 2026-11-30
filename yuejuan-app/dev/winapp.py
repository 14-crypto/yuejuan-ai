# -*- coding: utf-8 -*-
r"""打开"真的"软件窗口给测试用：源码（python app.py）或打包好的 exe 都行。

- 设置、阅卷记录、浏览器目录都指向测试给的临时目录；YJ_INSTANCE 让它能和用户自己开着的软件同时开（互不打扰）。
- 窗口里的 WebView2 开一个调试端口（环境变量 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS，只对这个进程有效），
  测试通过它在窗口里面点按钮、读界面（cdp.Page）——不动真实的鼠标键盘，也不截屏幕上的别的窗口（截图用 PrintWindow，只截这个窗口）。
- 关窗口用 WM_CLOSE（和点右上角的叉一样）；要确认时，在网页里的对话框上点按钮。
"""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp  # noqa: E402

user32 = ctypes.windll.user32
TITLE = 'AI 阅卷助手'
WM_CLOSE = 0x0010
try:   # 高分屏上量窗口大小才准（不然截图会被裁掉一截）
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass


# 画图用的函数用自己的一份，句柄写明是 64 位的（ctypes.windll 里的那份是大家共用的，改了它会影响别处）
_user, _gdi = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
_H, _P, _I = ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int
for _f, _res, _args in ((_user.GetWindowDC, _H, (_H,)), (_user.GetDC, _H, (_H,)), (_user.ReleaseDC, _I, (_H, _H)), (_user.PrintWindow, _I, (_H, _H, _I)),
                        (_user.FillRect, _I, (_H, _P, _H)), (_user.DrawIconEx, _I, (_H, _I, _I, _H, _I, _I, _I, _H, _I)), (_user.GetIconInfo, _I, (_H, _P)),
                        (_user.DestroyIcon, _I, (_H,)), (_user.PrivateExtractIconsW, ctypes.c_uint, (ctypes.c_wchar_p, _I, _I, _I, _P, _P, _I, _I)),
                        (_user.SendMessageTimeoutW, _H, (_H, _I, _H, _H, _I, _I, _P)),
                        (_gdi.CreateCompatibleDC, _H, (_H,)), (_gdi.CreateCompatibleBitmap, _H, (_H, _I, _I)), (_gdi.CreateSolidBrush, _H, (_I,)),
                        (_gdi.SelectObject, _H, (_H, _H)), (_gdi.DeleteObject, _I, (_H,)), (_gdi.DeleteDC, _I, (_H,)), (_gdi.GetObjectW, _I, (_H, _I, _P)),
                        (_gdi.GetDIBits, _I, (_H, _H, _I, _I, _P, _P, _I))):
    _f.restype, _f.argtypes = _res, _args


class BMIH(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG),
                ('biPlanes', wintypes.WORD), ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG), ('biYPelsPerMeter', wintypes.LONG),
                ('biClrUsed', wintypes.DWORD), ('biClrImportant', wintypes.DWORD)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD),
                ('szExeFile', ctypes.c_wchar * 260)]


def process_tree(pid):
    """pid 和它所有的子孙进程。打包成单个 exe 时，双击起来的那个进程只负责解压，真正开窗口的是它的子进程"""
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = k32.CreateToolhelp32Snapshot(2, 0)   # TH32CS_SNAPPROCESS
    parent = {}
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
        while ok:
            parent[e.th32ProcessID] = e.th32ParentProcessID
            ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
    finally:
        k32.CloseHandle(ctypes.c_void_p(snap))
    tree, grew = {pid}, True
    while grew:
        grew = False
        for p, pp in parent.items():
            if pp in tree and p not in tree:
                tree.add(p)
                grew = True
    return tree


def windows_of(pid, title=TITLE):
    """进程 pid（连同它的子进程）的、标题是 title、看得见的顶层窗口"""
    found = []
    pids = process_tree(pid)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value in pids and user32.IsWindowVisible(h):
            txt = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(h, txt, 256)
            if txt.value == title:
                found.append(h)
        return True
    user32.EnumWindows(cb, 0)
    return found


def all_app_windows(title=TITLE):
    """所有标题是 title 的看得见的顶层窗口（用户自己开着的软件也算在内）"""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        txt = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(h, txt, 256)
        if txt.value == title and user32.IsWindowVisible(h):
            found.append(h)
        return True
    user32.EnumWindows(cb, 0)
    return found


def _picture(hdc, w, h, paint):
    """开一块 w×h 的内存画布，paint(画布) 画上去，返回 PIL 图"""
    from PIL import Image
    mdc = _gdi.CreateCompatibleDC(hdc)
    bmp = _gdi.CreateCompatibleBitmap(hdc, w, h)
    _gdi.SelectObject(mdc, bmp)
    paint(mdc)
    bi = BMIH()
    bi.biSize, bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = ctypes.sizeof(BMIH), w, -h, 1, 32
    buf = ctypes.create_string_buffer(w * h * 4)
    _gdi.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    _gdi.DeleteDC(mdc)
    _gdi.DeleteObject(bmp)
    return Image.frombuffer('RGBA', (w, h), buf, 'raw', 'BGRA', 0, 1).convert('RGB')


def grab(hwnd, path=None):
    """只截这个窗口（PrintWindow + PW_RENDERFULLCONTENT，WebView2 的内容也截得到），返回 PIL 图"""
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    hdc = _user.GetWindowDC(hwnd)
    img = _picture(hdc, rect.right - rect.left, rect.bottom - rect.top, lambda mdc: _user.PrintWindow(hwnd, mdc, 2))
    _user.ReleaseDC(hwnd, hdc)
    if path:
        img.save(path)
    return img


# ---------- 图标 ----------
class ICONINFO(ctypes.Structure):
    _fields_ = [('fIcon', wintypes.BOOL), ('xHotspot', wintypes.DWORD), ('yHotspot', wintypes.DWORD), ('hbmMask', ctypes.c_void_p), ('hbmColor', ctypes.c_void_p)]


class BITMAP(ctypes.Structure):
    _fields_ = [('bmType', wintypes.LONG), ('bmWidth', wintypes.LONG), ('bmHeight', wintypes.LONG), ('bmWidthBytes', wintypes.LONG),
                ('bmPlanes', wintypes.WORD), ('bmBitsPixel', wintypes.WORD), ('bmBits', ctypes.c_void_p)]


def icon_image(hicon):
    """一个图标（HICON）画在白底上的样子，按它自己的大小，返回 PIL 图"""
    ii, bm = ICONINFO(), BITMAP()
    _user.GetIconInfo(hicon, ctypes.byref(ii))
    _gdi.GetObjectW(ii.hbmColor, ctypes.sizeof(bm), ctypes.byref(bm))
    for h in (ii.hbmMask, ii.hbmColor):
        _gdi.DeleteObject(h)
    w, h = bm.bmWidth, bm.bmHeight
    brush = _gdi.CreateSolidBrush(0xFFFFFF)

    def paint(mdc):
        _user.FillRect(mdc, ctypes.byref(wintypes.RECT(0, 0, w, h)), brush)
        _user.DrawIconEx(mdc, 0, 0, hicon, w, h, 0, None, 3)
    hdc = _user.GetDC(None)
    img = _picture(hdc, w, h, paint)
    _user.ReleaseDC(None, hdc)
    _gdi.DeleteObject(brush)
    return img


def window_icon(hwnd, big):
    """窗口的图标：小的（标题栏）或大的（任务栏、Alt+Tab）；没有就是 None"""
    res = ctypes.c_size_t(0)
    _user.SendMessageTimeoutW(hwnd, 0x007F, 1 if big else 0, 0, 2, 5000, ctypes.byref(res))   # WM_GETICON
    return icon_image(res.value) if res.value else None


def exe_icon(path, px):
    """exe 的图标（资源管理器、任务栏里看到的）里 px×px 的那一张"""
    h, i = ctypes.c_void_p(0), wintypes.UINT(0)
    if _user.PrivateExtractIconsW(path, 0, px, px, ctypes.byref(h), ctypes.byref(i), 1, 0) != 1 or not h.value:
        return None
    try:
        return icon_image(h.value)
    finally:
        _user.DestroyIcon(h.value)


def ico_image(path, px):
    """ico 文件里 px×px 的那一张，画在白底上"""
    from PIL import Image
    with Image.open(path) as f:
        if (px, px) not in f.ico.sizes():
            return None
        im = f.ico.getimage((px, px)).convert('RGBA')
    white = Image.new('RGBA', im.size, (255, 255, 255, 255))
    white.alpha_composite(im)
    return white.convert('RGB')


def same_picture(a, b, tolerance=3.0):
    """两张图是不是同一张：大小一样，平均每个像素差不超过 tolerance（0～255）"""
    from PIL import ImageChops, ImageStat
    return a is not None and b is not None and a.size == b.size and max(ImageStat.Stat(ImageChops.difference(a, b)).mean) <= tolerance


def window_rect(hwnd):
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


class App:
    """cmd：['python', 'app.py', …] 或 [exe, …]；settings_dir / browser_root：测试用的临时目录"""

    def __init__(self, cmd, settings_dir, browser_root, instance='test', env=None, cwd=None):
        self.cdp_port = cdp.free_port()
        e = dict(os.environ, YJ_INSTANCE=instance, YJ_SETTINGS_DIR=settings_dir, YJ_BROWSER_ROOTS='Edge=' + browser_root,
                 PYTHONIOENCODING='utf-8',
                 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=%d --remote-allow-origins=*' % self.cdp_port)
        e.update(env or {})
        self.proc = subprocess.Popen(cmd, env=e, cwd=cwd, stdin=subprocess.DEVNULL)
        self.hwnd = None
        self.page = None

    def alive(self):
        return self.proc.poll() is None

    def wait_window(self, timeout=40):
        end = time.time() + timeout
        while time.time() < end and self.alive():
            w = windows_of(self.proc.pid)
            if w:
                self.hwnd = w[0]
                return self.hwnd
            time.sleep(0.25)
        return None

    def attach(self, timeout=40):
        """连上窗口里的网页（界面加载好、取到 boot 为止）"""
        end = time.time() + timeout
        while True:
            ws = cdp.find_page(self.cdp_port, max(1, end - time.time()), url_prefix='http://127.0.0.1:', alive=self.alive)
            if not ws:
                return None
            try:
                self.page = cdp.Page(ws, timeout=3)
                if self.page.wait('window.yj && yj.boot && yj.state', 20):
                    return self.page
                return None
            except Exception:            # 刚崩、正在重新加载：连上的那个已经不灵了，等一下再连
                self.page = None
                if time.time() > end or not self.alive():
                    return None
                time.sleep(0.3)

    def reattach(self, timeout=20):
        if self.page:
            self.page.detach()
            self.page = None
        return self.attach(timeout)

    def grab(self, path=None):
        return grab(self.hwnd, path)

    def send(self, msg, wparam=0, lparam=0, timeout=8000):
        """给窗口发一个消息，等它处理完，返回处理结果；超时返回 None"""
        res = ctypes.c_size_t(0)
        f = user32.SendMessageTimeoutW
        f.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_size_t, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
        return res.value if f(self.hwnd, msg, wparam, lparam, 2, timeout, ctypes.byref(res)) else None

    def message_box(self, timeout=8):
        """这个进程弹出来的系统消息框（没有就是 None）"""
        end = time.time() + timeout
        while time.time() < end:
            pids = process_tree(self.proc.pid)
            found = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def cb(h, _):
                p = wintypes.DWORD()
                user32.GetWindowThreadProcessId(h, ctypes.byref(p))
                buf = ctypes.create_unicode_buffer(32)
                user32.GetClassNameW(h, buf, 32)
                if p.value in pids and buf.value == '#32770' and user32.IsWindowVisible(h):
                    found.append(h)
                return True
            user32.EnumWindows(cb, 0)
            if found:
                return found[0]
            time.sleep(0.2)
        return None

    @staticmethod
    def box_text(hwnd):
        out = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            buf = ctypes.create_unicode_buffer(1024)
            user32.GetWindowTextW(h, buf, 1024)
            out.append(buf.value)
            return True
        user32.EnumChildWindows(hwnd, cb, 0)
        return ' | '.join(out)

    @staticmethod
    def box_click(hwnd, button):
        """button：6 是，7 否，1 确定"""
        user32.PostMessageW(hwnd, 0x0111, button, 0)

    def post_close(self):
        """和点右上角的叉一样（WM_SYSCOMMAND / SC_CLOSE）"""
        user32.PostMessageW(self.hwnd, 0x0112, 0xF060, 0)

    def wait_exit(self, timeout=15):
        try:
            self.proc.wait(timeout)
            return True
        except subprocess.TimeoutExpired:
            return False

    def kill(self):
        if self.alive():
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(self.proc.pid)], capture_output=True)
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                pass
        if self.page:
            self.page.detach()

    def close(self, confirm=True, timeout=15):
        """正常关掉：发 WM_CLOSE；网页里弹出"要关闭软件吗？"就点「关闭」。返回 (退出了没有, 弹没弹确认框)"""
        if not self.alive():
            return True, False
        asked = False
        if self.hwnd:
            self.post_close()
            if self.page and confirm:
                if self.page.wait("document.querySelector('.modal-back .modal')", 2.5):
                    asked = True
                    self.click_modal('关闭')
        ok = self.wait_exit(timeout)
        if self.page:
            self.page.detach()
            self.page = None
        return ok, asked

    def click_modal(self, label):
        c = self.page.js("""(() => { const b = [...document.querySelectorAll('.modal-back .modal .m-foot button')].find(e => e.textContent.includes(%r));
            if (!b) return null; const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()""" % label)
        if c:
            self.page.click(c[0], c[1])
        return bool(c)
