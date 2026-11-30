# -*- coding: utf-8 -*-
r"""
打包 AI阅卷助手.exe 和发给老师的压缩包。用法：双击 build.bat（或 python build.py）

  python build.py             打包。旁边有 local.json 就照它来：预先填好的接口地址、exe 放哪（见 local.example.json）
  python build.py --public    打公开发布的那种：不管有没有 local.json，接口地址留空，放在 仓库\dist，压缩包叫 yuejuan-ai-v2.1.zip

打完得到：AI阅卷助手.exe、使用说明.txt，以及把这两样装在一起的 AI阅卷助手.zip（直接发这个）。
浏览器扩展（..\yuejuan-ext）已经打进 exe 里：软件打开时会在 exe 旁边生成「浏览器扩展」文件夹，并在「浏览器扩展」页教用户装、检测装好没有。
转发程序直接取 ..\xinjiaoyu、..\zhixue、..\haoyuejuan、..\ai2k12 里的 *_proxy.py 和面板脚本：改了规则，重新打包就行。
界面是 ui\ 里的网页，用 pywebview 在 WebView2（Windows 10/11 自带的 Edge 内核）窗口里显示：ui\ 整个打进 exe。
需要：pip install -r requirements-dev.txt

包里不带任何 API Key：用的人在软件「设置」里填自己的。打包前后各查一遍（源文件、打完的 exe 里所有的字符串），
找到像 Key 的内容、或者 local.json 的 never_ship 里写的东西（自己不想发出去的网址、口令之类），就不让发。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)           # 仓库：yuejuan-app、yuejuan-ext 和各平台文件夹并列放在这里
BUILD = os.path.join(HERE, 'build')
ASSETS = os.path.join(BUILD, 'assets')
NAME = 'AI阅卷助手'
PUBLIC = '--public' in sys.argv[1:]


def load_local():
    """local.json：自己打包时的偏好（不进仓库）。没有就是空的；写坏了就停下来——不能当成没有：那样 never_ship 就不检查了"""
    try:
        with open(os.path.join(HERE, 'local.json'), encoding='utf-8') as f:
            d = json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError as e:
        sys.exit('local.json 写得不对：%s' % e)
    return d if isinstance(d, dict) else {}


LOCAL = load_local()
OUT = os.path.abspath(os.path.join(ROOT, 'dist' if PUBLIC else LOCAL.get('out_dir') or 'dist'))   # exe、使用说明、压缩包放这里
VERSION = (2, 1, 0)   # 和 core.py 里的 VERSION 一起改
ZIP = os.path.join(OUT, ('yuejuan-ai-v%d.%d' % VERSION[:2] if PUBLIC else NAME) + '.zip')   # 公开发布的用英文名：GitHub 会把附件名里的汉字去掉
EXT = os.path.join(ROOT, 'yuejuan-ext')
ICON = os.path.join(HERE, 'app.ico')
GUIDE = os.path.join(HERE, '使用说明.txt')
UI = os.path.join(HERE, 'ui')          # 界面的网页（html / css / js / 图）
PROXIES = [  # (文件夹, 转发程序模块, 面板脚本)
    ('xinjiaoyu', 'ai_grader_proxy', 'ai_grader.js'),
    ('zhixue', 'zhixue_proxy', 'zhixue_grader.js'),
    ('haoyuejuan', 'haoyuejuan_proxy', 'haoyuejuan_grader.js'),
    ('ai2k12', 'ai2k12_proxy', 'ai2k12_grader.js'),
]
PROXY_STAGE = os.path.join(BUILD, 'proxies')   # 打包用的转发程序副本放这里
KEY_RX = re.compile(r'(?<![A-Za-z0-9_])sk-[A-Za-z0-9_-]{16,}')   # API Key 的样子（前面不能是字母，免得把 task-queue-… 之类的词算进去）
KEY_RX_B = re.compile(rb'(?<![A-Za-z0-9_])sk-[A-Za-z0-9_-]{16,}')
BLOCK_RX = re.compile('|'.join('(?:%s)' % x for x in LOCAL.get('never_ship') or []) or r'(?!)')   # 自己不想发出去的东西（正则），一个都不能有
# 本机装了也不要打进去的大包（程序用不到）
EXCLUDES = ['matplotlib', 'scipy', 'pandas', 'IPython', 'jupyter', 'notebook', 'PyQt5', 'PyQt6',
            'PySide2', 'PySide6', 'torch', 'cv2', 'sklearn', 'sympy', 'pytest', 'tkinter', '_tkinter',   # 2.0 起界面不用 Tk 了
            'cryptography',   # pywebview 只在开 https 时才用它（我们不开）；它里面的 "sk-ecdsa-…" 还会被下面的 key 检查误认成 API Key
            'build', 'make_icon']


def exe_text(js):
    """面板里"先双击 start_xxx.bat"这类提示，换成 exe 版的说法（只改打包进去的那份，原文件不动）"""
    js = re.sub(r'(?:双击|运行) start_\w+\.bat', '打开「AI 阅卷助手」点启动', js)
    return re.sub(r'start_\w+\.bat', '「AI 阅卷助手」', js)


def refuse_secrets(where, text):
    """要发出去的文字里有像 API Key 的、或者 never_ship 里写的东西，就停下来"""
    if KEY_RX.search(text):
        sys.exit('%s 里有像 API Key 的内容（sk-…）：包里不能带，请先删掉再打包' % where)
    if BLOCK_RX.search(text):
        sys.exit('%s 里有 local.json 的 never_ship 写着不能发出去的东西，请先删掉再打包' % where)


def stage_proxies():
    """把转发程序抄一份到 build/proxies/ 打包用，顺便查一遍里面有没有不能发出去的东西"""
    shutil.rmtree(PROXY_STAGE, ignore_errors=True)
    os.makedirs(PROXY_STAGE)
    for folder, module, _ in PROXIES:
        with open(os.path.join(ROOT, folder, module + '.py'), encoding='utf-8') as f:
            text = f.read()
        refuse_secrets(module + '.py', text)
        with open(os.path.join(PROXY_STAGE, module + '.py'), 'w', encoding='utf-8', newline='') as f:
            f.write(text)


def _strings(seq):
    for c in seq:
        if isinstance(c, str):
            yield c
        elif isinstance(c, types.CodeType):
            yield from _strings(c.co_consts)
        elif isinstance(c, (tuple, frozenset)):
            yield from _strings(c)


def secrets_in_exe(exe):
    """读出 exe 里所有 Python 模块里的字符串、以及随 exe 带的其他文件（面板脚本之类），找 API Key 和 never_ship 里写的东西。
    返回 (带 key 的模块 / 文件名列表, 带不能发的东西的模块 / 文件名列表)"""
    from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader
    ar = CArchiveReader(exe)
    data = ar.extract('PYZ.pyz')
    fd, path = tempfile.mkstemp(suffix='.pyz')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        zr = ZlibArchiveReader(path)
        keys, blocked = set(), set()
        for name in ar.toc:   # 模块之外随 exe 带的文件
            if name == 'PYZ.pyz':
                continue
            try:
                blob = ar.extract(name)
            except Exception:
                continue
            if isinstance(blob, bytes):
                if KEY_RX_B.search(blob):
                    keys.add(name)
                if BLOCK_RX.search(blob.decode('latin-1')):
                    blocked.add(name)
        for name in zr.toc:
            try:
                code = zr.extract(name)
            except Exception:
                continue
            if code is None:
                continue
            for text in _strings(code.co_consts):
                if KEY_RX.search(text):
                    keys.add(name)
                if BLOCK_RX.search(text):
                    blocked.add(name)
        return sorted(keys), sorted(blocked)
    finally:
        os.remove(path)


def foreign_dlls():
    """打进 exe 的 DLL 里，不是 Python 自己（和装在它里面的包）带的有哪些：[(名字, 从哪来的)]"""
    mine = [os.path.normcase(os.path.realpath(d)) + os.sep for d in {sys.prefix, sys.base_prefix}]
    with open(os.path.join(BUILD, 'work', 'AIYueJuan', 'Analysis-00.toc'), encoding='utf-8') as f:
        found = re.findall(r"\('([^']+)',\s*'([^']+)',\s*'(?:BINARY|EXTENSION)'\)", f.read())
    return sorted({(name, src) for name, src in ((n, s.replace('\\\\', '\\')) for n, s in found)
                   if not os.path.normcase(os.path.realpath(src)).startswith(tuple(mine))})


def version_file(path):
    v = '.'.join(map(str, VERSION))
    with open(path, 'w', encoding='utf-8') as f:
        f.write('''VSVersionInfo(
  ffi=FixedFileInfo(filevers=%(t)s, prodvers=%(t)s, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('080404b0', [
      StringStruct('FileDescription', 'AI 阅卷助手'),
      StringStruct('FileVersion', '%(v)s'),
      StringStruct('InternalName', 'AIYueJuan'),
      StringStruct('OriginalFilename', 'AI阅卷助手.exe'),
      StringStruct('ProductName', 'AI 阅卷助手'),
      StringStruct('ProductVersion', '%(v)s')])]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
''' % {'t': VERSION + (0,), 'v': v})


def write_assets():
    """要打进 exe 的东西都放进 build/assets/（每次从头来，以前留下的不会混进包里）"""
    shutil.rmtree(ASSETS, ignore_errors=True)
    os.makedirs(ASSETS)
    with open(os.path.join(ASSETS, 'build_info.json'), 'w', encoding='utf-8') as f:
        # built 显示在「设置」的关于里、也写进诊断信息（别人说"我用的是哪个版本"时对得上）
        json.dump({'built': time.strftime('%Y-%m-%d %H:%M')}, f)
    mine = {} if PUBLIC else {k: LOCAL[k] for k in ('default_base', 'default_model') if LOCAL.get(k)}   # 只带这两样，local.json 里别的不进包
    if mine:
        with open(os.path.join(ASSETS, 'local.json'), 'w', encoding='utf-8') as f:
            json.dump(mine, f, ensure_ascii=False)
    for folder, _, js in PROXIES:
        with open(os.path.join(ROOT, folder, js), encoding='utf-8') as f:
            text = exe_text(f.read())
        refuse_secrets(js, text)
        with open(os.path.join(ASSETS, js), 'w', encoding='utf-8', newline='') as f:
            f.write(text)
    shutil.copytree(UI, os.path.join(ASSETS, 'ui'), ignore=shutil.ignore_patterns('.*', '*.bak'))
    # 浏览器扩展：打进 exe，软件运行时补出来给用户装
    shutil.copytree(EXT, os.path.join(ASSETS, 'extension'), ignore=shutil.ignore_patterns('安装说明.txt', '.*'))
    if not os.path.exists(ICON):  # 图标由 make_icon.py 画（同时更新扩展的图标），改图标时单独跑它
        subprocess.run([sys.executable, os.path.join(HERE, 'make_icon.py')], check=True)
    shutil.copy2(ICON, os.path.join(ASSETS, 'app.ico'))
    return mine


def main():
    print('1/4 准备转发程序、面板脚本和图标')
    stage_proxies()
    mine = write_assets()
    print('    接口地址：%s' % ('预先填好 local.json 里写的' if mine.get('default_base') else '留空，用的人自己填'))
    vfile = os.path.join(BUILD, 'version_info.txt')
    version_file(vfile)

    print('2/4 用 PyInstaller 打包（要一两分钟）')
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
           '--name', 'AIYueJuan', '--icon', ICON, '--version-file', vfile,
           '--distpath', os.path.join(BUILD, 'dist'), '--workpath', os.path.join(BUILD, 'work'),
           '--specpath', BUILD, '--add-data', ASSETS + os.pathsep + 'assets']
    cmd += ['--paths', PROXY_STAGE]   # 四个转发程序用上面查过的副本
    for _, module, _ in PROXIES:
        cmd += ['--hidden-import', module]
    cmd += ['--paths', HERE]  # 下面这几个模块和 app.py 同目录：核心、网页接口、日志读取、清理记录、扩展检测、和扩展的联络站、AI 接口设置、诊断信息
    for mod in ('core', 'webapi', 'logstore', 'cleanup', 'extcheck', 'hub', 'aiconf', 'diag'):
        cmd += ['--hidden-import', mod]
    for mod in EXCLUDES:
        cmd += ['--exclude-module', mod]
    cmd.append(os.path.join(HERE, 'app.py'))
    # PATH 只留 Python 和 Windows 的文件夹：不然 PyInstaller 会从别的软件那里（TeX、JDK……谁排在前面就是谁）捡 DLL 打进来
    win = os.environ.get('SystemRoot') or 'C:\\Windows'
    path = os.pathsep.join([os.path.dirname(sys.executable), os.path.join(win, 'System32'), win])
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PATH=path)
    subprocess.run(cmd, check=True, env=env)
    exe = os.path.join(BUILD, 'dist', 'AIYueJuan.exe')
    foreign = foreign_dlls()
    if foreign:
        sys.exit('检查没通过：打进去的 DLL 里有不是 Python 自己带的：%s' % '、'.join('%s（%s）' % x for x in foreign))
    keys, blocked = secrets_in_exe(exe)   # 读出 exe 里所有的字符串，看里面到底带没带
    if keys:
        sys.exit('检查没通过：exe 里还能找到像 API Key 的内容（在 %s），不能发出去。' % '、'.join(keys))
    if blocked:
        sys.exit('检查没通过：exe 里有 never_ship 写着不能发出去的东西（在 %s）。' % '、'.join(blocked))
    print('检查通过：已读出 exe 里所有的字符串，没有 API Key%s' % ('，也没有 never_ship 里写的东西' if LOCAL.get('never_ship') else ''))

    print('3/4 放到：%s' % OUT)
    os.makedirs(OUT, exist_ok=True)
    dst = os.path.join(OUT, NAME + '.exe')
    leftover = dst + '.old'
    if os.path.exists(leftover):   # 上次为了让位改了名的旧版，如果它已经没在运行就顺手删掉
        try:
            os.remove(leftover)
        except OSError:
            pass
    try:
        shutil.copy2(exe, dst)
    except PermissionError:
        # 旧版正在运行：Windows 不让覆盖正在运行的 exe，但允许改名。改名让开位置，再把新版放到原名上，
        # 正在开着的那个窗口不受影响；关掉它、重新双击就是新版
        try:
            os.replace(dst, leftover)
        except OSError:
            sys.exit('复制失败：%s 正在运行，先关掉它再打包' % dst)
        try:
            shutil.copy2(exe, dst)
        except OSError:
            os.replace(leftover, dst)   # 没放成功就把旧版改回去，别让文件夹里没有程序
            raise
        print('提示：旧版正在运行，已把它改名为 %s（关掉软件后可以删）；%s 已经是新版，关掉软件重新打开即可。'
              % (os.path.basename(leftover), os.path.basename(dst)))
    shutil.copy2(GUIDE, os.path.join(OUT, '使用说明.txt'))
    # 只动上面这两样：这个文件夹里如果有软件运行时生成的「阅卷记录」「浏览器扩展」，都不要动

    print('4/4 打压缩包：%s' % ZIP)
    if os.path.exists(ZIP):
        os.remove(ZIP)
    with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(exe, NAME + '/' + NAME + '.exe')          # 直接用刚编译出来的 exe（不依赖上面那个文件夹里的状态）
        z.write(GUIDE, NAME + '/使用说明.txt')
    print('完成：exe %.1f MB，压缩包 %.1f MB' % (os.path.getsize(exe) / 2 ** 20, os.path.getsize(ZIP) / 2 ** 20))


if __name__ == '__main__':
    main()
