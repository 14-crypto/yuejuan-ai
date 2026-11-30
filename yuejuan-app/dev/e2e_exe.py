# -*- coding: utf-8 -*-
r"""
打包好的 exe 的端到端实测（不碰用户的浏览器、不用真实鼠标键盘）：
  0. 全新设置、没填 API Key：--start 起不来服务，窗口里提示去设置
  1. 启动 exe（设置、阅卷记录、"浏览器配置"都指向临时目录，设置里填了个假 key），--site 阅小二 --start
  2. 检查 exe 在旁边生成/更新了「浏览器扩展」文件夹（含 background.js、版本对）
  3. 在"隔离的临时 Edge 配置"里加载这个文件夹 -> 扩展向 exe 报到 -> exe 窗口里的「浏览器扩展」页变成"运行正常"
  4. 同一个扩展在真实的阅小二页面上：服务开着时，面板脚本有没有被注入
  5. 正常关掉 exe：点叉 -> 窗口里的网页弹出"要关闭软件吗？" -> 点「关闭」
窗口里的操作都走 WebView2 的调试端口（见 winapp.py），只发给这个窗口里的网页，不动鼠标；截图用 PrintWindow 只截这个窗口。
要 8760、8765~8767 端口空着（AI阅卷助手 开着就先关掉）。
用法：python dev\e2e_exe.py [exe 路径]    截图在 %TEMP%\yj_e2e\
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib import request as R

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import EXE as DEFAULT_EXE  # noqa: E402
import winapp  # noqa: E402
ARGS = [a for a in sys.argv[1:] if not a.startswith('--')]
EXE = ARGS[0] if ARGS else DEFAULT_EXE
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
OUT = os.path.join(tempfile.gettempdir(), 'yj_e2e')
OPENER = R.build_opener(R.ProxyHandler({}))
RESULTS = []


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond)))
    print(('OK   ' if cond else 'FAIL ') + name + (('   [%s]' % detail) if detail else ''), flush=True)


def get(port, path):
    with OPENER.open('http://127.0.0.1:%d%s' % (port, path), timeout=3) as r:
        return json.loads(r.read().decode('utf-8'))


def up(port):
    try:
        return get(port, '/ping').get('ok') is True
    except Exception:
        return False


def kill_tree(proc):
    subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)


# 要关掉的浏览器功能：第一项让 --load-extension 能用；后面几项是 Edge 的"本地网络访问"保护
# （https 页面访问 127.0.0.1 要用户点"允许"。无头浏览器没有弹窗可点，关掉它就等于用户点了"允许"）
LOAD_EXT = 'DisableLoadExtensionCommandLineSwitch'
NO_LNA = LOAD_EXT + ',LocalNetworkAccessChecks,LocalNetworkAccessChecksWebSockets,PrivateNetworkAccessForWorkers,BlockInsecurePrivateNetworkRequests'


def edge_args(profile, ext, *more, features=LOAD_EXT):
    return [EDGE, '--headless=new', '--user-data-dir=' + profile, '--no-first-run', '--no-default-browser-check', '--disable-sync',
            '--disable-features=' + features, '--load-extension=' + ext, *more]


def main():
    for p in (8760, 8765, 8766, 8767):
        if up(p):
            print('端口 %d 已经被占用，先把占用它的程序关掉再测。' % p)
            return 2
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    fake_edge = os.path.join(OUT, 'fake_edge')

    # —— 0. 全新设置（没填 API Key）——
    app0 = winapp.App([EXE, '--data', os.path.join(OUT, 'data0'), '--site', '阅小二', '--start'], os.path.join(OUT, 'settings0'), fake_edge, instance='e2e0')
    try:
        check('没填 key：exe 的窗口出来了、界面加载好了', app0.wait_window(60) and app0.attach(40))
        t0 = time.time()
        started = False
        while time.time() - t0 < 15 and not started:
            started = up(8767)
            time.sleep(0.5)
        check('没填 API Key：起不来阅小二服务（软件里不带 key）', not started, 'ping(8767)=%s' % started)
        if app0.page:
            check('没填 API Key：窗口里写着“需要设置”，大按钮是「去设置」',
                  app0.page.wait("document.querySelector('#svc-chip') && document.querySelector('#svc-chip').textContent === '需要设置'"
                                 " && document.querySelector('#svc-btn').textContent === '去设置'", 10))
            time.sleep(0.8)
            app0.grab(os.path.join(OUT, '00_no_key.png'))
            app0.page.click_el('#svc-btn')
            check('点「去设置」：跳到设置页、光标在 API Key 框里',
                  app0.page.wait("location.hash === '#/settings' && document.activeElement && document.activeElement.id === 'ai-key'", 5))
    finally:
        ok, _asked = app0.close()
        if not ok:
            app0.kill()
        for _ in range(20):
            if not up(8767):
                break
            time.sleep(0.5)
        check('没填 key 的那一轮：exe 已退出、端口放开了', not app0.alive() and not up(8767))
    # 之后几项测的是"填了 key 的正常使用"：设置里放一把假 key（这个测试不会真的去调 AI）
    settings_dir = os.path.join(OUT, 'settings')
    os.makedirs(settings_dir, exist_ok=True)
    with open(os.path.join(settings_dir, 'settings.json'), 'w', encoding='utf-8') as f:
        json.dump({'ai': {'base': 'http://127.0.0.1:9', 'key': 'sk-e2e-test-0123456789'}}, f)

    exe_dir = os.path.dirname(EXE)
    ext_dir = os.path.join(exe_dir, '浏览器扩展')
    app = winapp.App([EXE, '--data', os.path.join(OUT, 'data'), '--site', '阅小二', '--start', '--page', 'ext'], settings_dir, fake_edge, instance='e2e')
    edge1 = None
    try:
        t0 = time.time()
        while time.time() - t0 < 60 and not (up(8760) and up(8767)):
            time.sleep(0.5)
        check('exe 启动：联络站(8760)和阅小二服务(8767)都起来了', up(8760) and up(8767), '%.1fs' % (time.time() - t0))
        check('exe 旁边生成了「浏览器扩展」文件夹', os.path.isdir(ext_dir), ext_dir)
        files = ('manifest.json', 'background.js', 'inject.js', 'main.js', 'popup.html', 'popup.js', 'icons/icon128.png', 'icons/icon16.png')
        check('扩展文件齐全（含 background.js 和图标）', all(os.path.exists(os.path.join(ext_dir, f)) for f in files))
        mf = json.load(open(os.path.join(ext_dir, 'manifest.json'), encoding='utf-8'))
        src_ver = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'yuejuan-ext', 'manifest.json'), encoding='utf-8'))['version']
        check('生成的扩展是新版（和源码一样的版本，带后台报到）', mf.get('version') == src_ver and 'background' in mf, str(mf.get('version')))
        check('exe 里的扩展文件和源码文件夹一致', all(
            open(os.path.join(ext_dir, f), 'rb').read() == open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'yuejuan-ext', f), 'rb').read()
            for f in ('manifest.json', 'background.js', 'inject.js', 'main.js', 'popup.js')))
        check('找得到 exe 的窗口、界面加载好了', app.wait_window(30) and app.attach(40))
        page = app.page
        check('扩展还没装：窗口里的「浏览器扩展」页是红色“还没有检测到”', page.wait("document.querySelector('#ext-banner.bad')", 15),
              page.js("document.querySelector('#ext-title').textContent"))
        time.sleep(1.0)
        app.grab(os.path.join(OUT, '01_before_extension.png'))

        # —— 扩展向 exe 报到 ——
        prof1 = os.path.join(OUT, 'edge1')
        edge1 = subprocess.Popen(edge_args(prof1, ext_dir, 'about:blank'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ok = page.wait("document.querySelector('#ext-banner.ok')", 40)   # 扩展启动 + 报到 + exe 后台每 3 秒刷新一次状态
        check('扩展向 exe 报到后：窗口里变成绿色“运行正常”', ok, page.js("document.querySelector('#ext-title').textContent"))
        time.sleep(0.6)
        app.grab(os.path.join(OUT, '02_after_heartbeat.png'))
        print('截图：%s' % OUT)
        kill_tree(edge1)
        edge1 = None
        time.sleep(1)

        # —— 真实的阅小二页面：服务开着，面板脚本有没有被注入 ——
        def page_dom(profile, features):
            r = subprocess.run(edge_args(profile, ext_dir, '--virtual-time-budget=20000', '--dump-dom',
                                         'https://www.haoyuejuan.com/', features=features), capture_output=True, timeout=180)
            return r.stdout.decode('utf-8', 'replace')

        def injected(dom):
            return re.findall(r'<script[^>]*src="(http://127\.0\.0\.1:8767/grader\.js[^"]*)"', dom)
        dom_a = page_dom(os.path.join(OUT, 'edge2'), LOAD_EXT)          # 对照：默认设置（没人点过"允许本地网络访问"）
        print('对照（默认设置，没人点过“允许本地网络访问”）：注入=%s 提示条=%s' % (bool(injected(dom_a)), 'yj-assistant-banner' in dom_a))
        dom_b = page_dom(os.path.join(OUT, 'edge3'), NO_LNA)            # 等于用户点了"允许"
        inj, banner = injected(dom_b), 'yj-assistant-banner' in dom_b
        check('用户允许本地网络访问后：扩展在真实阅小二页面上注入了面板脚本(grader.js)', bool(inj), '没注入，提示条=%s' % banner if not inj else inj[0][:60])
        check('注入成功时不该再有"没连上"的提示条', not banner)
        with open(os.path.join(OUT, 'haoyuejuan_dom_allowed.html'), 'w', encoding='utf-8') as f:
            f.write(dom_b)
    finally:
        if edge1:
            kill_tree(edge1)
        ok, asked = app.close()
        check('关闭 exe：运行中会先问“要关闭软件吗？”，点「关闭」后退出', ok and asked, 'exit=%s asked=%s' % (ok, asked))
        if not ok:
            app.kill()
        for _ in range(20):
            if not up(8767) and not up(8760):
                break
            time.sleep(0.5)
        check('exe 已退出、端口都放开了', not up(8760) and not up(8767))
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d 项检查，%d 项失败' % (len(RESULTS), len(bad)))
    for n in bad:
        print('  失败：' + n)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
