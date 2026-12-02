# -*- coding: utf-8 -*-
r"""app.py 启动前的几道检查（不开窗口）：
  - 这台电脑上认得出 WebView2 运行库的版本；
  - 认不出来（没装）时：不往下开窗口，弹提示问要不要打开微软的下载地址；点「是」就打开那个地址，点「否」什么也不做；
  - .NET 太旧也算"用不了"。
弹窗、打开网址都换成记录下来的假动作，不会真的弹出来。用法：python -X utf8 dev\test_app_start.py
"""
import ctypes
import os
import sys
import tempfile
import types
import winreg

os.environ['YJ_SETTINGS_DIR'] = tempfile.mkdtemp(prefix='yj_app_start_')   # 万一哪天没在该停的地方停下，也只碰这个临时文件夹，不碰真的设置
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC  # noqa: E402
sys.path.insert(0, APP_SRC)
import app  # noqa: E402

bad = 0


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % detail), flush=True)


class FakeUser32:
    """代替系统的消息框：记下写了什么，按 answer 回（6 = 是，7 = 否）"""
    answer = 7

    def __init__(self):
        self.texts = []

    def MessageBoxW(self, hwnd, text, title, flags):
        self.texts.append(text)
        return self.answer


class Trap(types.ModuleType):
    """假的 webview 模块：main() 要是没在检查那一步停下、往下去开窗口，一碰它就记下来并报错"""
    reached = []

    def __getattr__(self, k):
        Trap.reached.append(k)
        raise RuntimeError('不该走到开窗口这一步')


def run_main():
    try:
        app.main()
    except RuntimeError:
        pass


def test_sizes():
    """各种屏幕上窗口都不能比屏幕大、最小尺寸也不能比窗口大（不然底下一截看不见、也缩不回去）"""
    for sw, sh, what in ((1707, 1019, '2560×1600 放大 150%'), (1536, 816, '1080p 放大 125%'), (1280, 672, '1080p 放大 150%'), (1097, 576, '1080p 放大 175%'),
                         (960, 492, '1080p 放大 200%'), (1366, 720, '1366×768'), (1093, 566, '1366×768 放大 125%'), (1280, 752, '1280×800')):
        w, h, (mw, mh) = app.window_size(sw, sh)
        check('屏幕 %s：窗口 %d×%d 放得下，最小 %d×%d 不比窗口大' % (what, w, h, mw, mh), w <= sw and h <= sh and mw <= w and mh <= h)
    w, h, scale = app.work_area()
    check('读得到这台电脑的屏幕大小和缩放（%d×%d，%d%%）' % (w, h, scale), w > 600 and h > 400 and 100 <= scale <= 400)


def test_windows():
    """认"软件已经开着"：只认本软件的窗口类别，标题一样的别的窗口不算"""
    real = [h for h, _ in app._app_windows()]
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    u.CreateWindowExW.restype = ctypes.c_void_p
    u.CreateWindowExW.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong] + [ctypes.c_int] * 4 + [ctypes.c_void_p] * 4
    k.GetModuleHandleW.restype = ctypes.c_void_p
    h = u.CreateWindowExW(0x08000000 | 0x80, 'STATIC', app.core.APP_TITLE, 0x80000000, -2000, -2000, 10, 10, None, None, k.GetModuleHandleW(None), None)   # 不显示的小窗口
    try:
        check('标题一样、但不是本软件的窗口：不算“已经开着”', h and [x for x, _ in app._app_windows()] == real, (h, app._app_windows()))
    finally:
        u.DestroyWindow(ctypes.c_void_p(h))


def test_clean_unpack():
    """打开软件时清掉以前被强制结束留下的解压文件夹：只清自己的、旧的、没在用的"""
    core = app.core
    tmp = tempfile.mkdtemp(prefix='yj_unpack_')

    def make(name, ours=True, old=True):
        d = os.path.join(tmp, name)
        os.makedirs(os.path.join(d, 'assets'))
        if ours:
            for f in (os.path.join('panel', 'core.js') if name != '_MEI200' else 'ai_grader.js', 'build_info.json'):      # 200 是 3.0 以前的版本留下的
                os.makedirs(os.path.dirname(os.path.join(d, 'assets', f)), exist_ok=True)
                open(os.path.join(d, 'assets', f), 'w').close()
        open(os.path.join(d, 'x.bin'), 'w').close()
        if old:
            t = __import__('time').time() - 7200
            os.utime(d, (t, t))
        return d
    me, mine_old, mine_new, other = make('_MEI100'), make('_MEI200'), make('_MEI300', old=False), make('_MEI400', ours=False)
    busy, plain = make('_MEI500'), make('别的文件夹')
    handle = open(os.path.join(busy, 'x.bin'))                    # 正在用
    had, frozen = getattr(sys, '_MEIPASS', None), core.FROZEN
    sys._MEIPASS, core.FROZEN = me, True
    try:
        n = core.clean_stale_unpack()
        left = sorted(os.listdir(tmp))
        check('只清掉了一个：自己的、旧的、没在用的', n == 1 and not os.path.exists(mine_old), (n, left))
        check('自己正用着的、刚建的、别的软件的、正被占着的、不叫 _MEI 的，都没动', all(os.path.isfile(os.path.join(d, 'x.bin')) for d in (me, mine_new, other, busy, plain)), left)
        core.FROZEN = False
        check('直接跑源码时什么也不清', core.clean_stale_unpack(min_age=0) == 0 and os.path.exists(mine_new))
    finally:
        core.FROZEN = frozen
        if had is None:
            del sys._MEIPASS
        else:
            sys._MEIPASS = had
        handle.close()
        __import__('shutil').rmtree(tmp, ignore_errors=True)


def main():
    v = app.webview2_version()
    check('这台电脑上认得出 WebView2 运行库的版本', v and int(v.split('.')[0]) >= 86, v)

    real_open, real_query = winreg.OpenKey, winreg.QueryValueEx
    real_windll, real_startfile = ctypes.windll, os.startfile
    real_single, real_temp = app.single_instance, app.core.running_from_temp
    real_webview, real_argv = sys.modules.get('webview'), sys.argv
    fake = FakeUser32()
    opened = []
    try:
        # 1. 没装 WebView2：注册表里找不到 Edge 更新程序的记录
        def open_no_webview(hive, path, *a, **kw):
            if 'EdgeUpdate' in path:
                raise OSError('not found')
            return real_open(hive, path, *a, **kw)
        winreg.OpenKey = open_no_webview
        check('没装 WebView2：认不出版本', app.webview2_version() is None)
        ctypes.windll = types.SimpleNamespace(user32=fake, kernel32=real_windll.kernel32)
        os.startfile = opened.append
        app.single_instance = lambda: True
        app.core.running_from_temp = lambda: False
        sys.modules['webview'] = Trap('webview')
        sys.argv = ['app.py']
        run_main()
        check('没装 WebView2：弹提示，写明缺什么、去哪下载', fake.texts and 'WebView2' in fake.texts[-1] and app.WEBVIEW2_DOWNLOAD in fake.texts[-1],
              fake.texts[-1:])
        check('点「否」：不打开网址、不往下开窗口', not opened and not Trap.reached, '%s %s' % (opened, Trap.reached))
        fake.answer = 6
        run_main()
        check('点「是」：打开微软的下载地址，也不往下开窗口', opened == [app.WEBVIEW2_DOWNLOAD] and not Trap.reached, '%s %s' % (opened, Trap.reached))
        winreg.OpenKey = real_open

        # 2. .NET 太旧
        def query_old_net(key, name):
            if name == 'Release':
                return (379893, 4)   # .NET 4.5.2
            return real_query(key, name)
        winreg.QueryValueEx = query_old_net
        check('.NET 太旧（4.5.2）：也算用不了', app.webview2_version() is None)
    finally:
        winreg.OpenKey, winreg.QueryValueEx = real_open, real_query
        ctypes.windll, os.startfile = real_windll, real_startfile
        app.single_instance, app.core.running_from_temp = real_single, real_temp
        sys.argv = real_argv
        if real_webview is not None:
            sys.modules['webview'] = real_webview
        else:
            sys.modules.pop('webview', None)
    test_sizes()
    test_windows()
    test_clean_unpack()
    check('没有往设置文件夹里写任何东西', os.listdir(os.environ['YJ_SETTINGS_DIR']) == [], os.listdir(os.environ['YJ_SETTINGS_DIR']))
    __import__('shutil').rmtree(os.environ['YJ_SETTINGS_DIR'], ignore_errors=True)
    print('\n%s' % ('全部通过' if not bad else '%d 项失败' % bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
