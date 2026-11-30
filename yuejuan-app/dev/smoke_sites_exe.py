# -*- coding: utf-8 -*-
r"""
打包后的 AI阅卷助手.exe 里 新教育 / 智学网 / 阅小二 三个站能不能起来、面板版本自检在不在（不碰真实的阅卷网站）：
  对每个站：设置、阅卷记录都指向临时目录，设置里填个假 key；--site <网站> --start
  - /ping 通，里面有面板脚本的版本号（8 位十六进制）
  - /grader.js 是这个站的面板脚本 + 版本自检（里面写着同一个版本号、本站端口、面板在 window 上的名字），没有 API Key
  - 别的网站的请求被拒绝（403），这个站自己的网页放行
  - 运行记录里写着"面板脚本版本"那一行，没有 Traceback
  - 关掉软件后端口放开
用法：python dev\smoke_sites_exe.py [exe 路径]      （需要 8760、8765~8767 端口空着：先把 AI阅卷助手 和手动开的转发程序关掉）
"""
import json
import os
import shutil
import sys
import tempfile
import time
from urllib import request as R

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import EXE as DEFAULT_EXE  # noqa: E402
import winapp  # noqa: E402
EXE = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_EXE
OPENER = R.build_opener(R.ProxyHandler({}))
RESULTS = []
SITES = [  # (网站名, key, 端口, 面板在 window 上的名字, 这个站的网页 Origin, 面板脚本里的特征字)
    ('新教育', 'xinjiaoyu', 8765, '__aiGrader', 'https://www.xinjiaoyu.com', 'AI 阅卷助手'),
    ('智学网', 'zhixue', 8766, '__zxGrader', 'https://www.zhixue.com', '智学网 AI 阅卷'),
    ('阅小二', 'haoyuejuan', 8767, '__hyGrader', 'https://www.haoyuejuan.com', '阅小二作文 AI 阅卷'),
]


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond)))
    print(('OK   ' if cond else 'FAIL ') + name + (('   [%s]' % detail) if detail else ''), flush=True)


def http(port, path, origin=None):
    req = R.Request('http://127.0.0.1:%d%s' % (port, path))
    if origin:
        req.add_header('Origin', origin)
    try:
        with OPENER.open(req, timeout=5) as r:
            return r.status, r.read()
    except Exception as e:
        return getattr(e, 'code', None), (e.read() if hasattr(e, 'read') else str(e).encode('utf-8'))


def test_site(name, key, port, gname, origin, feature):
    print('=== %s（端口 %d）' % (name, port))
    tmp = tempfile.mkdtemp(prefix='yj_site_smoke_')
    settings, data = os.path.join(tmp, 'settings'), os.path.join(tmp, 'data')
    os.makedirs(settings)
    with open(os.path.join(settings, 'settings.json'), 'w', encoding='utf-8') as f:
        json.dump({'platform': key, 'ai': {'base': 'http://127.0.0.1:9', 'key': 'sk-test-' + '0' * 24}}, f)
    app = winapp.App([EXE, '--data', data, '--site', name, '--start'], settings, os.path.join(tmp, 'fake_edge'), instance='sitesmoke')
    try:
        t0 = time.time()
        up = False
        while time.time() - t0 < 60 and not up:
            time.sleep(0.5)
            up = http(port, '/ping')[0] == 200
        check('[%s] exe 启动后服务（%d）起来了' % (name, port), up, '%.1fs' % (time.time() - t0))
        if not up:
            return
        ping = json.loads(http(port, '/ping')[1].decode('utf-8'))
        ver = ping.get('ver') or ''
        check('[%s] /ping 里带着面板脚本的版本号（8 位十六进制），记录数是 0' % name,
              len(ver) == 8 and all(c in '0123456789abcdef' for c in ver) and ping.get('logCount') == 0, str(ping))
        st, body = http(port, '/grader.js')
        js = body.decode('utf-8', 'replace')
        check('[%s] /grader.js 是这个站的面板脚本' % name, st == 200 and feature in js and len(js) > 30000, '%s %d 字' % (st, len(js)))
        check('[%s] 面板脚本后面带着版本自检：版本号和 /ping 里的是同一个、本站端口、面板名字 %s' % (name, gname),
              ("const VER = '%s'" % ver) in js and 'PORT = %d' % port in js and ("NAME = '%s'" % gname) in js and 'yj-stale-bar' in js
              and '__VER__' not in js and '__PORT__' not in js and '__NAME__' not in js, js[-400:])
        check('[%s] 脚本里没有 API Key' % name, 'sk-' not in js.replace('sk-****', ''))
        check('[%s] 同一个脚本多次取，版本号不变' % name,
              json.loads(http(port, '/ping')[1].decode('utf-8')).get('ver') == ver and http(port, '/grader.js')[1].decode('utf-8', 'replace') == js)
        st, _ = http(port, '/ping', origin='https://evil.example.com')
        check('[%s] 别的网站的请求被拒绝（403）' % name, st == 403, str(st))
        st, _ = http(port, '/ping', origin=origin)
        check('[%s] 这个站自己的网页放行（%s）' % (name, origin), st == 200, str(st))
        log = os.path.join(data, '运行记录.log')
        text = open(log, encoding='utf-8', errors='replace').read() if os.path.exists(log) else ''
        check('[%s] 运行记录里写着"面板脚本版本：%s"，没有 Traceback' % (name, ver), ('面板脚本版本：' + ver) in text and 'Traceback' not in text, text[-300:])
    finally:
        opened = app.wait_window(20) and app.attach(20)   # 像用户那样关：点叉 → 网页里确认（强杀会在 %TEMP% 留下几十 MB 的解压目录）
        ok, asked = app.close()
        check('[%s] 点叉、确认后软件正常退出' % name, opened and ok and asked, 'exit=%s asked=%s' % (ok, asked))
        if not ok:
            app.kill()
        check('[%s] 关掉软件后端口放开' % name, http(port, '/ping')[0] != 200)
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    for p in (8760, 8765, 8766, 8767):
        if http(p, '/ping')[0] == 200:
            print('端口 %d 已经被占用，先把占用它的程序关掉再测' % p)
            return 2
    if not os.path.exists(EXE):
        print('找不到 exe：%s' % EXE)
        return 2
    for site in SITES:
        test_site(*site)
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d 项检查，%d 项失败' % (len(RESULTS), len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
