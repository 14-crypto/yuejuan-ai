# -*- coding: utf-8 -*-
r"""
AI 阅卷助手 —— 程序入口。

一个窗口（WebView2，Windows 10/11 自带的 Edge 内核，用 pywebview 打开）显示 ui\ 里的网页；
网页通过本机接口（webapi.py）调 core.py 干活：启动 / 停止四个网站的转发程序、读阅卷日志、检测浏览器扩展、AI 接口……
打包：双击 build.bat（见 build.py）。

命令行参数（一般用不到，测试用）：
  --site 阅小二          这一次用哪个网站（不写进设置；写网站名或 haoyuejuan / zhixue / xinjiaoyu / ai2k12）
  --start                打开就启动选中的网站（旧写法 --start 阅小二 也认，等于 --site 阅小二 --start）
  --data 目录            阅卷记录存到这个目录（优先于设置里存的）
  --page service|logs|ext|settings   打开就停在这一页
环境变量（都只给测试用）：YJ_SETTINGS_DIR 设置文件放到这个目录；YJ_BROWSER_ROOTS 浏览器的 User Data 目录（见 extcheck.py）；
YJ_INSTANCE 随便写点字，就能和已经开着的软件同时再开一个；YJ_DEBUG=1 打开网页的开发者工具。
"""
import ctypes
import os
import sys
import threading
import time
import traceback
from ctypes import wintypes

import core
import extcheck
import webapi

_mutex = None
WEBVIEW2_DOWNLOAD = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703'   # 微软官方的 WebView2 运行库安装程序（常青版引导程序）


# ======================= 系统自带的消息框（网页还没出来、或者网页没反应时用）=======================
def message_box(text, kind=0x30):
    try:
        ctypes.windll.user32.MessageBoxW(None, text, core.APP_TITLE, kind | 0x10000)   # MB_SETFOREGROUND
    except Exception:
        pass


def ask_yes_no(text):
    """「是 / 否」。浮在最前面，别被挡住"""
    try:
        return ctypes.windll.user32.MessageBoxW(None, text, core.APP_TITLE, 0x04 | 0x30 | 0x10000 | 0x40000) == 6
    except Exception:
        return True


# ======================= 启动前 =======================
def _app_windows():
    """本软件的主窗口：[(句柄, 看不看得见)]。光看标题不行：Edge 里开着同名网页时，系统会给 Alt+Tab 准备一堆标题一样的隐形窗口，
    把它们当成"已经开着"，双击就没反应了。所以还要认窗口类别：2.0 是 WinForms 窗口，1.x 是 Tk 窗口"""
    u32 = ctypes.WinDLL('user32')
    u32.FindWindowExW.restype = ctypes.c_void_p
    u32.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    out, h = [], None
    for _ in range(1000):
        h = u32.FindWindowExW(None, h, None, core.APP_TITLE)
        if not h:
            break
        cls = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(ctypes.c_void_p(h), cls, 128)
        if cls.value.startswith('WindowsForms10.Window') or cls.value == 'TkTopLevel':
            out.append((h, bool(u32.IsWindowVisible(ctypes.c_void_p(h)))))
    return out


def single_instance(wait=15.0):
    """只允许开一个窗口：已经开着就把那个窗口调到前面，自己退出。
    已经有一个在跑、但看不见窗口，有两种可能：上一个刚关（收尾还要一两秒），或者刚双击、窗口还没出来——等它一会儿，
    等到它退干净了就接着打开，等到它的窗口出来了就调到前面。不然"改了存放位置、关掉马上再打开"会没反应"""
    global _mutex
    if os.name != 'nt':
        return True
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    name = 'Local\\AIYueJuanZhuShou' + os.environ.get('YJ_INSTANCE', '')   # YJ_INSTANCE：测试时允许同时开第二个
    end = time.time() + wait
    while True:
        handle = k32.CreateMutexW(None, False, name)
        if ctypes.get_last_error() != 183:   # 183 = ERROR_ALREADY_EXISTS
            _mutex = handle
            return True
        k32.CloseHandle(ctypes.c_void_p(handle))
        shown = [h for h, visible in _app_windows() if visible]
        if shown:
            u32 = ctypes.WinDLL('user32')
            if u32.IsIconic(ctypes.c_void_p(shown[0])):
                u32.ShowWindow(ctypes.c_void_p(shown[0]), 9)  # SW_RESTORE：最小化了也还原
            u32.SetForegroundWindow(ctypes.c_void_p(shown[0]))
            return False
        if time.time() > end:
            return False
        time.sleep(0.2)


def webview2_version():
    """装着的 WebView2 运行库是哪个版本；没装（或者 .NET 太旧、用不了）返回 None。
    和 pywebview 自己判断的办法一样：看 Edge 更新程序在注册表里的记录。没有它时 pywebview 会退回 IE 内核，界面就显示不出来了"""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full') as k:
            if winreg.QueryValueEx(k, 'Release')[0] < 394802:   # .NET 4.6.2
                return None
    except OSError:
        return None
    channels = ('{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', '{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}',   # 正式版、Beta
                '{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}', '{65C35B14-6C1D-4122-AC46-7148CC9D6497}')   # Dev、Canary
    places = ((winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\%s'),
              (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\EdgeUpdate\Clients\%s'),
              (winreg.HKEY_CURRENT_USER, r'SOFTWARE\Microsoft\EdgeUpdate\Clients\%s'))
    for ch in channels:
        for hive, path in places:
            try:
                with winreg.OpenKey(hive, path % ch) as k:
                    v = str(winreg.QueryValueEx(k, 'pv')[0] or '')
            except OSError:
                continue
            try:
                if v and int(v.split('.')[0]) >= 86:
                    return v
            except ValueError:
                continue
    return None


def ask_install_webview2():
    """缺 WebView2 运行库：说清楚怎么办，问要不要现在打开微软的下载地址"""
    MB_YESNO, MB_ICONWARNING, IDYES = 0x04, 0x30, 6
    try:
        r = ctypes.windll.user32.MessageBoxW(
            None, '这台电脑缺少「Microsoft Edge WebView2 运行库」，软件的界面要靠它来显示。\n\n'
                  'Windows 11 和较新的 Windows 10 一般都自带；没有的话装一下就行：微软官方的，免费，一两分钟。\n\n'
                  '点「是」打开下载地址，下载好后双击装上，再重新打开本软件。\n（地址：%s）' % WEBVIEW2_DOWNLOAD,
            core.APP_TITLE, MB_YESNO | MB_ICONWARNING)
        if r == IDYES:
            os.startfile(WEBVIEW2_DOWNLOAD)
    except Exception:
        pass


def webview_data_dir():
    """WebView2 的临时数据放哪：固定放在设置文件夹里，软件退出时会清空。
    不用 pywebview 默认的"每次在 %TEMP% 里新建一个"：软件被强制结束（关机、任务管理器）时，那种会一个个留下来越积越多"""
    d = os.path.join(core.SETTINGS_DIR, 'webview')
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, '.write_test')
        with open(probe, 'w') as f:
            f.write('ok')
        os.remove(probe)
        return d
    except OSError:
        return None   # 写不进去：退回 pywebview 的默认做法


# ======================= 屏幕和窗口 =======================
def work_area():
    """(宽, 高, 缩放%)：主屏幕能用的大小（去掉任务栏），换算成逻辑像素。150% 缩放的 2560×1600 就是 1707×1019"""
    try:
        u32 = ctypes.windll.user32
        r = wintypes.RECT()
        if u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
            try:
                k = (u32.GetDpiForSystem() or 96) / 96.0   # 进程没声明自己认得高分屏时，系统给的已经是逻辑像素，这里正好得 1
            except AttributeError:
                k = 1.0
            scale = k
            try:
                gdi = ctypes.windll.gdi32
                dc = u32.GetDC(None)
                real, virt = gdi.GetDeviceCaps(dc, 118), gdi.GetDeviceCaps(dc, 8)   # DESKTOPHORZRES / HORZRES：真实像素和给我们看的像素之比
                u32.ReleaseDC(None, dc)
                scale = k * (real / virt if virt else 1)
            except Exception:
                pass
            return int((r.right - r.left) / k), int((r.bottom - r.top) / k), int(round(scale * 100))
    except Exception:
        pass
    return 1600, 860, 100


def window_size(sw, sh):
    """窗口开多大、最小能缩到多小。小屏幕（比如 1366×768 再放大 125%）上不能比屏幕还高，不然底下一截看不见、也缩不回去"""
    w, h = max(640, min(1500, sw - 40)), max(420, min(880, sh - 24))   # 日志页要放得下原卷，默认大一些
    return w, h, (min(960, w), min(620, h))


def tint_titlebar(form, color='#F4F6FA', border='#E4E8EF', text='#0F172A'):
    """Windows 11：标题栏颜色和网页的底色一致（老系统不支持就算了）。
    系统开着深色模式时 pywebview 会把标题栏的字和按钮设成白的，白字配浅底就看不见了，所以深色标记（20）和字的颜色（36）也一起定下来"""
    try:
        hwnd = form.Handle.ToInt64()

        def put(attr, value):
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), 4)

        def rgb(c):
            return int(c[1:3], 16) | int(c[3:5], 16) << 8 | int(c[5:7], 16) << 16
        put(20, 0)
        put(35, rgb(color))    # 标题栏底色
        put(34, rgb(border))   # 窗口边框
        put(36, rgb(text))     # 标题文字
    except Exception:
        pass


def session_ending():
    """Windows 正在关机 / 注销"""
    try:
        return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))   # SM_SHUTTINGDOWN
    except Exception:
        return False


class Dialogs:
    """系统自带的"选文件夹 / 另存为"对话框（pywebview 提供），给 Core 用"""

    def __init__(self):
        self.window = None

    def pick_folder(self, title, initial):
        import webview
        res = self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=initial or '')
        return res[0] if res else None

    def save_file(self, title, initial_dir, name):
        import webview
        res = self.window.create_file_dialog(webview.FileDialog.SAVE, directory=initial_dir or '', save_filename=name,
                                             file_types=('压缩文件 (*.zip)',))
        if not res:
            return None
        return res if isinstance(res, str) else res[0]


class Shell:
    """窗口这一头的事：什么时候能关、怎么问、网页卡住或崩了怎么办"""

    def __init__(self, c, srv, win):
        self.c, self.srv, self.win = c, srv, win
        self.closing = False          # 已经决定关了
        self.asking = False           # 正在问"要关闭软件吗"
        self.session_end_at = -100.0  # 上一次收到"Windows 要关机 / 注销"是什么时候
        self.reloads = []             # 网页崩了以后自动重新加载的时间
        c.quit_cb = self.destroy
        win.events.closing += self.on_closing
        win.events.shown += self.on_shown
        win.events.loaded += self.on_loaded
        win.events.closed += c.shutdown   # 不管怎么关的（包括关机）：看过的记录存盘、服务停掉

    def destroy(self):
        self.closing = True
        try:
            self.win.destroy()
        except Exception:
            pass

    def ending(self):
        return session_ending() or time.monotonic() - self.session_end_at < 10

    def on_closing(self):
        """点了右上角的叉（或者 Windows 要关机）"""
        if self.closing or self.ending():   # 关机 / 注销：不拦着 Windows
            return True
        if not self.c.running():
            return True                     # 收尾放在 closed 里：万一是关机、又被别的程序取消了，软件还好好的
        if not self.asking:
            self.asking = True
            threading.Thread(target=self._ask, daemon=True).start()
        return False

    def _ask(self):
        """还有网站在阅卷：让网页问一声（网页里点了「关闭」会调 /api/quit）。
        网页没反应（卡住了、没加载出来）就用系统自带的消息框问——不能让人关不掉窗口"""
        try:
            time.sleep(0.15)
            if self.closing or self.ending():
                return
            got = []

            def run():
                try:
                    got.append(self.win.evaluate_js('(window.yjAskClose ? (window.yjAskClose(), 1) : 0)'))
                except Exception:
                    pass
            t = threading.Thread(target=run, daemon=True)
            t.start()
            t.join(4)
            if (got and got[0] == 1) or self.closing or self.ending():
                return
            names = '、'.join(self.c.running())
            if not names or ask_yes_no('关闭这个窗口，%s的 AI 阅卷就停了。\n\n确定要关闭吗？' % names):
                self.c.shutdown()
                self.destroy()
        finally:
            self.asking = False

    def on_shown(self):
        form = self.win.native
        tint_titlebar(form)
        try:
            form.update_title_bar_theme = lambda: tint_titlebar(form)   # 系统切换深色 / 浅色时 pywebview 会重设标题栏，换成我们的
        except Exception:
            pass
        try:
            import clr
            from System.Reflection import BindingFlags
            from System.Windows.Forms import CloseReason, Form
            reason = clr.GetClrType(Form).GetField('closeReason', BindingFlags.NonPublic | BindingFlags.Instance)
            none = getattr(CloseReason, 'None')

            def native_closing(sender, args):   # 排在 pywebview 的处理后面：关机 / 注销时，把"先别关"改回"可以关"
                if args.CloseReason == CloseReason.WindowsShutDown:
                    self.session_end_at = time.monotonic()
                    args.Cancel = False
                    # .NET 会一直记着"正在关机"：万一关机被别的程序取消了，之后再关窗口还会被当成关机、不问就关。这里清掉
                    if reason is not None:
                        reason.SetValue(form, none)
            form.FormClosing += native_closing
        except Exception:
            core.emit('程序', traceback.format_exc())

    def on_loaded(self):
        """网页第一次加载好：挂上"网页进程崩了"的处理（挂一次就够）"""
        self.win.events.loaded -= self.on_loaded
        form = self.win.native
        try:
            from System import Action

            def hook():
                form.browser.webview.CoreWebView2.ProcessFailed += self._process_failed
            form.Invoke(Action(hook))
        except Exception:
            core.emit('程序', traceback.format_exc())

    def _process_failed(self, sender, args):
        kind = str(args.ProcessFailedKind)
        core.say('界面的网页进程出了问题（%s）' % kind)
        now = time.monotonic()
        if 'RenderProcess' in kind:   # 只是显示界面的那部分崩了：服务照常，重新加载就好。一分钟里崩了三次就不再试
            self.reloads = [t for t in self.reloads if now - t < 60] + [now]
            if len(self.reloads) <= 3:
                try:
                    sender.Reload()
                    return
                except Exception:
                    core.emit('程序', traceback.format_exc())
        elif 'Browser' not in kind:
            return                    # GPU 之类的辅助进程：WebView2 自己会重启
        threading.Thread(target=message_box, args=('软件的界面出了问题，请关掉软件重新打开。\n\n已经批好的卷子都存着，不会丢。',), daemon=True).start()

    def watchdog(self, secs=30):
        """窗口开了但界面一直没加载出来（WebView2 坏了之类）：说一声该怎么办，别让人对着空白窗口干等"""
        if self.srv.booted.wait(secs) or self.closing or self.ending():
            return
        core.say('界面没有加载出来：%d 秒里网页一直没有连上软件' % secs)
        message_box('软件打开了，但界面没有显示出来。\n\n请先关掉它，重新打开一次；还不行就重启电脑再试。\n\n'
                    '再不行，打开下面的地址，重新装一次微软的 WebView2 运行库（免费，一两分钟）：\n' + WEBVIEW2_DOWNLOAD)


def main():
    opts = core.parse_args(sys.argv[1:])
    if core.running_from_temp():
        message_box('看起来你是在压缩包里直接双击打开的。\n\n'
                    '请先把压缩包解压（右键压缩包 →「全部解压缩」），再打开解压出来的文件夹里的「AI阅卷助手.exe」。\n\n'
                    '不解压的话，阅卷记录会丢失，浏览器扩展也装不上。')
        return
    if not single_instance():
        return
    webview2 = webview2_version()
    if not webview2:
        ask_install_webview2()
        return
    core.migrate_settings()
    settings = core.load_settings()
    site = opts['site'] or core.resolve_site(settings.get('platform'))   # 命令行的 --site 优先，其次是设置里选的；都没有就是还没选
    data_root = core.pick_data_root(opts['data'] or settings.get('data_dir'))
    core._run_log['path'] = os.path.join(data_root, '运行记录.log')
    core.rotate_run_log(core._run_log['path'])
    if core.FROZEN or sys.stdout is None:
        sys.stdout = core.Stream('程序')
        sys.stderr = core.Stream('程序')
    threading.excepthook = lambda a: core.emit('程序', ''.join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))
    import logging

    import webview   # 放在换好输出之后：它一载入就记住 sys.stderr，打包后的窗口程序里那时还是空的
    logging.getLogger('pywebview').setLevel(logging.ERROR)
    # 装浏览器扩展用的文件夹：软件自带一份，没有或者旧了就在 exe 旁边（写不进去就在应用数据里）补出来
    ext_dir = extcheck.ensure_extension_dir(core.FROZEN, core.APP_DIR, core.ASSET_DIR, core.SOURCE_EXT_DIR, core.SETTINGS_DIR)
    dialogs = Dialogs()
    c = core.Core(data_root, core.default_data_dir(), site, ext_dir, dialogs=dialogs)
    c.start_monitor()
    core.say('AI 阅卷助手 %s 已就绪。阅卷记录保存在：%s' % (core.VERSION, data_root))
    wanted = opts['data'] or settings.get('data_dir')
    if isinstance(wanted, str) and wanted and not core.same_path(wanted, data_root):
        c.data_dir_lost = wanted
        core.say('设置里的阅卷记录位置现在用不了：%s。这次先存到上面那个位置' % wanted)
    srv = webapi.UIServer(c, core.UI_DIR).start()

    sw, sh, scale = work_area()
    c.screen = '能用的大小 %d×%d（逻辑像素），缩放 %d%%' % (sw, sh, scale)
    c.webview2 = webview2
    w, h, min_size = window_size(sw, sh)
    page = opts['page'] if opts['page'] in ('service', 'logs', 'ext', 'settings') else ''
    win = webview.create_window(core.APP_TITLE, srv.url(page), width=w, height=h, min_size=min_size,
                                background_color='#F4F6FA', text_select=True)
    dialogs.window = win
    shell = Shell(c, srv, win)
    threading.Thread(target=shell.watchdog, daemon=True).start()

    def housekeeping():
        time.sleep(15)
        core.clean_stale_unpack()
    threading.Thread(target=housekeeping, daemon=True).start()
    if opts['start'] and site:
        c.toggle(site)
    else:
        c.probe_stale()
    try:
        # icon：不给的话它从 exe 里取一张大的，标题栏上的小图标就是硬缩出来的、发糊；给了就各用各的尺寸
        webview.start(gui='edgechromium', private_mode=True, storage_path=webview_data_dir(), debug=bool(os.environ.get('YJ_DEBUG')),
                      icon=os.path.join(core.ASSET_DIR, 'app.ico'))
    except Exception:
        core.emit('程序', '界面没能打开：\n' + traceback.format_exc())
        message_box('软件的界面没能打开。\n\n请重启电脑再试；还不行，打开下面的地址，重新装一次微软的 WebView2 运行库（免费，一两分钟）：\n' + WEBVIEW2_DOWNLOAD)
        c.shutdown()
    srv.stop()


if __name__ == '__main__':
    main()
