# -*- coding: utf-8 -*-
r"""
浏览器扩展的检测、补文件、找浏览器。给桌面软件的「浏览器扩展」页用。

检测有两道，互相兜底：
  1. scan()：读浏览器配置文件（Edge / Chrome 每个用户配置里的 Secure Preferences，extensions.settings），
     看有没有装「AI 阅卷助手」、开着还是被关了、文件夹还在不在。浏览器没打开也能查。
     这是浏览器内部格式，将来浏览器改版可能认不出来，所以还有第二道：
  2. 扩展自己每分钟向软件报到（hub.py），收到就说明它真的开着、能连上软件。
evaluate() 把两道的结果合成一个状态：运行正常 / 已安装并启用 / 需要更新 / 被关闭 / 文件夹找不到 / 没检测到。

环境变量 YJ_BROWSER_ROOTS（测试用）："Edge=某目录;Chrome=某目录"，指定浏览器的 User Data 目录，不去读真实的浏览器。
"""
import json
import os
import shutil
import time

EXT_NAME = 'AI 阅卷助手'      # manifest.json 里的 name，靠它认出我们的扩展
FRESH = 150                    # 多少秒内收到过扩展的报到，算"现在连着"（和 hub.FRESH 一致）
_LOCAL = os.environ.get('LOCALAPPDATA') or ''

BROWSERS = [  # (显示名, User Data 目录, 浏览器程序的常见位置, 扩展管理页地址)
    ('Edge', os.path.join(_LOCAL, 'Microsoft', 'Edge', 'User Data'), [
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe'], 'edge://extensions/'),
    ('Chrome', os.path.join(_LOCAL, 'Google', 'Chrome', 'User Data'), [
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        os.path.join(_LOCAL, 'Google', 'Chrome', 'Application', 'chrome.exe')], 'chrome://extensions/'),
]


# ======================= 读浏览器配置 =======================
def browser_roots():
    env = os.environ.get('YJ_BROWSER_ROOTS')
    if env:
        out = []
        for part in env.split(';'):
            if '=' in part:
                name, path = part.split('=', 1)
                out.append((name.strip(), path.strip()))
        return out
    return [(name, root) for name, root, _exes, _url in BROWSERS]


_json_cache = {}  # 文件路径 -> (修改时间, 大小, 内容)：Secure Preferences 有 100KB~1MB，没变就不重新解析


def _load_json(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (st.st_mtime_ns, st.st_size)
    hit = _json_cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    _json_cache[path] = (key, data)
    return data


FOLDER_NAMES = ('yuejuan-ext', '浏览器扩展')   # 我们的扩展文件夹常见的名字（文件夹没了、读不到 manifest 时靠它认）


def _manifest_of(entry):
    """这条扩展记录的 manifest：记录里有就用；没有（真实的"加载解压缩的扩展"记录里就没有）就去它的文件夹里读，
    路径得是绝对路径才行。读不到返回 {}"""
    m = entry.get('manifest')
    if isinstance(m, dict):
        return m
    path = entry.get('path') or ''
    if os.path.isabs(path):
        try:
            with open(os.path.join(path, 'manifest.json'), encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return {}


def _is_ours(ext_id, entry, manifest, ext_name, known_ids):
    """这条记录是不是我们的扩展。依次看：manifest 里的名字 -> 扩展 ID 是不是以前报到过的 ->
    （文件夹已经不存在时）文件夹名是不是我们常用的名字"""
    if manifest.get('name') == ext_name:
        return True
    if ext_id in known_ids:
        return True
    path = entry.get('path') or ''
    if os.path.isabs(path) and not os.path.isdir(path):
        return os.path.basename(path.rstrip('\\/')).lower() in FOLDER_NAMES
    return False


def _disable_reasons(entry):
    r = entry.get('disable_reasons')
    if isinstance(r, list):
        return [x for x in r if x]
    if isinstance(r, int) and r:      # 老版本浏览器存的是位掩码整数
        return [r]
    return []


def scan(ext_name=EXT_NAME, known_ids=()):
    """在所有浏览器、所有用户配置里找我们的扩展。known_ids = 以前向软件报到过的扩展 ID（文件夹被删了也能认出来）。
    返回 [{browser, profile, id, path, path_exists, version, enabled, reasons}]"""
    found, seen_ids = [], set()
    known_ids = set(known_ids or ())
    for browser, root in browser_roots():
        if not os.path.isdir(root):
            continue
        try:
            profiles = [d for d in os.listdir(root) if d == 'Default' or d.startswith('Profile ')]
        except OSError:
            continue
        for prof in profiles:
            for fn in ('Secure Preferences', 'Preferences'):
                data = _load_json(os.path.join(root, prof, fn))
                settings = ((data or {}).get('extensions') or {}).get('settings') or {}
                for ext_id, e in settings.items():
                    if not isinstance(e, dict) or (browser, prof, ext_id) in seen_ids:
                        continue
                    manifest = _manifest_of(e)
                    if not _is_ours(ext_id, e, manifest, ext_name, known_ids):
                        continue
                    seen_ids.add((browser, prof, ext_id))
                    path = e.get('path') or ''
                    reasons = _disable_reasons(e)
                    found.append({
                        'browser': browser, 'profile': prof, 'id': ext_id, 'path': path,
                        'path_exists': (not os.path.isabs(path)) or os.path.isdir(path),
                        'version': manifest.get('version') or '',
                        'enabled': not reasons and e.get('state') != 0,
                        'reasons': reasons,
                    })
    return found


# ======================= 合成状态 =======================
def evaluate(findings, hb, bundled_version, now=None):
    """findings = scan() 的结果；hb = hub.latest()（或 None）；bundled_version = 软件里带的扩展版本。
    返回 {level, title, detail, browser, version}，level 是 ok / installed / old / disabled / moved / missing"""
    fresh = bool(hb) and hb['age'] <= FRESH
    if fresh:
        b, v = hb.get('browser') or '浏览器', hb.get('version') or ''
        if bundled_version and v and v != bundled_version:
            return _res('old', '扩展需要更新', '软件里带的扩展是 %s 版，浏览器里运行的还是 %s 版。'
                        '请打开浏览器的扩展管理页，点「AI 阅卷助手」的「重新加载」，或者重启一下浏览器。' % (bundled_version, v),
                        b, v)
        return _res('ok', '运行正常', '浏览器扩展已连接（%s · 版本 %s）。打开阅卷网页，AI 阅卷面板就会自动出现。' % (b, v or '?'), b, v)

    good = [f for f in findings if f['enabled'] and f['path_exists']]
    if good:
        f = good[0]
        stale = ''
        if hb:
            stale = '最近一次收到它的连接信号是 %s 前，浏览器可能已经关了。' % _ago(hb['age'])
        if bundled_version and f['version'] and f['version'] != bundled_version:
            return _res('old', '扩展需要更新', '软件里带的扩展是 %s 版，%s 里装的是 %s 版。请打开扩展管理页，点「AI 阅卷助手」的「重新加载」。'
                        % (bundled_version, f['browser'], f['version']), f['browser'], f['version'])
        return _res('installed', '已安装并启用', '在 %s 里找到了扩展，开关是打开的。浏览器打开后会自动连上；打开阅卷网页，面板就会出现。%s'
                    % (f['browser'], stale), f['browser'], f['version'])

    enabled_but_gone = [f for f in findings if f['enabled'] and not f['path_exists']]
    if enabled_but_gone:
        f = enabled_but_gone[0]
        return _res('moved', '扩展所在的文件夹找不到了', '%s 里记着扩展在「%s」，但这个文件夹已经被移动或删除。'
                    '请按下面的步骤重新加载一次。' % (f['browser'], f['path']), f['browser'], f['version'])

    if findings:
        f = findings[0]
        why = '被你手动关闭了' if 1 in f['reasons'] else '被浏览器停用了'
        return _res('disabled', '已安装，但被关闭了', '%s 里的「AI 阅卷助手」%s。请打开扩展管理页，把它的开关打开。'
                    % (f['browser'], why), f['browser'], f['version'])

    return _res('missing', '还没有检测到浏览器扩展', '请按下面的步骤安装一次，大约一分钟。装好后这里会自动变成绿色。', '', '')


def _res(level, title, detail, browser, version):
    return {'level': level, 'title': title, 'detail': detail, 'browser': browser, 'version': version}


def _ago(sec):
    sec = int(sec)
    if sec < 60:
        return '%d 秒' % sec
    if sec < 3600:
        return '%d 分钟' % (sec // 60)
    return '%d 小时' % (sec // 3600)


# ======================= 扩展文件：软件自带一份，缺了就补出来 =======================
def bundled_dir(frozen, asset_dir, source_dir):
    """软件里带的那份扩展：打包后在 assets\\extension，开发时就是源码文件夹 yuejuan-ext"""
    return os.path.join(asset_dir, 'extension') if frozen else source_dir


def read_version(ext_dir):
    try:
        with open(os.path.join(ext_dir, 'manifest.json'), encoding='utf-8') as f:
            return json.load(f).get('version') or ''
    except (OSError, ValueError):
        return ''


def _sync(src, dst):
    """把 src 里的文件补到 dst：不存在或内容不一样才复制（多了的文件不动）。返回复制了几个"""
    n = 0
    for dp, _dirs, files in os.walk(src):
        rel = os.path.relpath(dp, src)
        out_dir = dst if rel == '.' else os.path.join(dst, rel)
        os.makedirs(out_dir, exist_ok=True)
        for fn in files:
            a, b = os.path.join(dp, fn), os.path.join(out_dir, fn)
            same = False
            if os.path.exists(b):
                try:
                    with open(a, 'rb') as fa, open(b, 'rb') as fb:
                        same = fa.read() == fb.read()
                except OSError:
                    same = False
            if not same:
                shutil.copyfile(a, b)
                n += 1
    return n


def ensure_extension_dir(frozen, app_dir, asset_dir, source_dir, appdata_dir):
    """给用户装扩展用的文件夹：开发时直接是 yuejuan-ext；打包后在 exe 旁边的「浏览器扩展」
    （那里写不进去就放到本地应用数据里）。软件自带的新版本会同步过去。失败返回 None"""
    if not frozen:
        return source_dir if os.path.isdir(source_dir) else None
    src = bundled_dir(frozen, asset_dir, source_dir)
    if not os.path.isdir(src):
        return None
    for target in (os.path.join(app_dir, '浏览器扩展'), os.path.join(appdata_dir, '浏览器扩展')):
        try:
            _sync(src, target)
            return target
        except OSError:
            continue
    return None


# ======================= 找浏览器程序、打开它的扩展管理页 =======================
def find_browser_exe(name):
    for bname, _root, exes, _url in BROWSERS:
        if bname != name:
            continue
        for p in exes:
            if os.path.exists(p):
                return p
        try:  # 注册表里也找一下（装在别的盘的）
            import winreg
            exe = {'Edge': 'msedge.exe', 'Chrome': 'chrome.exe'}[bname]
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\%s' % exe) as k:
                        p = winreg.QueryValue(k, None)
                        if p and os.path.exists(p):
                            return p
                except OSError:
                    continue
        except ImportError:
            pass
    return None


def extensions_url(name):
    return next((url for bname, _r, _e, url in BROWSERS if bname == name), None)


def extensions_address(name):
    """要让用户粘贴进地址栏的地址（没有结尾斜杠，短一点）。
    浏览器不允许别的程序用命令行直接打开 edge:// 或 chrome:// 页面（实测会被忽略，只打开新标签页），所以只能让用户自己粘贴"""
    url = extensions_url(name)
    return url.rstrip('/') if url else None


def installed_browsers():
    """这台电脑上装了哪些支持的浏览器：[(显示名, 程序路径)]"""
    return [(n, p) for n, _r, _e, _u in BROWSERS for p in [find_browser_exe(n)] if p]
