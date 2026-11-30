# -*- coding: utf-8 -*-
r"""
测 hub.py（扩展报到）和 extcheck.py（检测扩展装没装好）。
一部分是单元测试；一部分用"隔离的临时 Edge 配置"真的加载扩展、真的让它向软件报到：
  - 临时配置放在 %TEMP% 下，用完就删；--headless=new 没有窗口；不碰用户正在用的 Edge，也不动他的扩展设置。
  - “真实扩展向软件报到”那一项需要 8760 端口空着（AI阅卷助手没开着）；被占用时会提示并跳过。
用法：python dev\test_ext.py
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
from urllib import request as R

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import extcheck  # noqa: E402
import hub as hubmod  # noqa: E402

EXT_DIR = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'yuejuan-ext')
with open(os.path.join(EXT_DIR, 'manifest.json'), encoding='utf-8') as _f:
    EXT_VER = json.load(_f)['version']   # 扩展现在的版本（升级版本号后不用改测试）
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
OPENER = R.build_opener(R.ProxyHandler({}))
RESULTS = []


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond)))
    print(('OK   ' if cond else 'FAIL ') + name + (('   [%s]' % detail) if detail else ''), flush=True)


def get(port, path):
    with OPENER.open('http://127.0.0.1:%d%s' % (port, path), timeout=3) as r:
        return json.loads(r.read().decode('utf-8'))


def edge_args(profile, *more):
    return [EDGE, '--headless=new', '--user-data-dir=' + profile, '--no-first-run', '--no-default-browser-check', '--disable-sync',
            '--disable-features=DisableLoadExtensionCommandLineSwitch', '--load-extension=' + EXT_DIR, *more]


def kill_tree(proc):
    subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)


# ============ A. hub ============
def test_hub():
    h = hubmod.Hub('AI阅卷助手', '1.0', port=8791)
    check('hub 启动成功', h.start(), str(h.error))
    check('hub 刚启动时没有报到记录', h.latest() is None)
    check('/ping 能通', get(8791, '/ping').get('ok') is True)
    q = urllib.parse.urlencode({'v': EXT_VER, 'b': 'Edge', 'id': 'abcdefghijklmnop'})
    check('/hello 返回 ok', get(8791, '/hello?' + q).get('ok') is True)
    rec = h.latest()
    check('记录了版本、浏览器', rec and rec['version'] == EXT_VER and rec['browser'] == 'Edge', str(rec))
    check('刚报到：age 很小', rec and rec['age'] < 3)
    get(8791, '/hello?' + urllib.parse.urlencode({'v': EXT_VER, 'b': 'Edge', 'id': 'abcdefghijklmnop'}))
    check('同一个扩展再报到：计数 +1，只有一条', h.latest()['count'] == 2 and len(h.seen) == 1)
    # 脏数据：特殊字符被过滤、超长被截断
    get(8791, '/hello?' + urllib.parse.urlencode({'v': '<script>x' * 5, 'b': 'Ed"ge', 'id': 'zzz'}))
    r2 = h.latest()
    check('特殊字符被过滤', '<' not in r2['version'] and '"' not in r2['browser'], str(r2))
    # 中文浏览器名
    get(8791, '/hello?' + urllib.parse.urlencode({'v': '1.0', 'b': '其他', 'id': 'cn'}))
    check('中文浏览器名保留', h.latest()['browser'] == '其他')
    # 过期：把时间拨回去
    with h.lock:
        for v in h.seen.values():
            v['t'] -= 400
    check('400 秒前的报到：age ≈ 400', 395 < h.latest()['age'] < 410)
    # 提示页：软件点“打开浏览器”后，浏览器里显示的那个页面
    def raw(path):
        with OPENER.open('http://127.0.0.1:8791%s' % path, timeout=3) as r:
            return r.status, r.headers, r.read().decode('utf-8')
    st, hd, html = raw('/guide/extensions?b=Edge')
    check('提示页(Edge)：200、HTML、写着 edge://extensions 和 Ctrl', st == 200 and 'text/html' in hd['Content-Type']
          and 'edge://extensions' in html and 'Ctrl' in html and 'chrome://extensions' not in html)
    check('提示页(Edge)：没有残留的模板占位符', '{{' not in html)
    check('提示页(Chrome)：换成 chrome://extensions', 'chrome://extensions' in raw('/guide/extensions?b=Chrome')[2])
    st, hd, html = raw('/guide/extensions?b=%3Cscript%3Ealert(1)%3C/script%3E')
    check('提示页：浏览器名只认 Edge/Chrome，别的当 Edge，不会把输入原样放进页面', st == 200 and 'alert(1)' not in html and 'edge://extensions' in html)
    check('提示页：带了安全相关的响应头', hd.get('X-Content-Type-Options') == 'nosniff' and hd.get('Cache-Control') == 'no-store')
    # 第二个同端口的 hub 起不来（独占端口）
    h2 = hubmod.Hub('x', '1', port=8791)
    check('同一个端口再开一个 hub 会失败（独占）', h2.start() is False and h2.error)
    # 其他路径 404
    try:
        get(8791, '/nope')
        check('未知路径返回 404', False)
    except Exception as e:
        check('未知路径返回 404', '404' in str(e), str(e))
    h.stop()
    time.sleep(0.3)
    try:
        get(8791, '/ping')
        check('stop 之后端口关闭', False)
    except Exception:
        check('stop 之后端口关闭', True)


# ============ B. evaluate ============
def test_evaluate():
    ev = extcheck.evaluate
    ok_f = {'browser': 'Edge', 'profile': 'Default', 'id': 'x', 'path': EXT_DIR, 'path_exists': True,
            'version': EXT_VER, 'enabled': True, 'reasons': []}
    hb = lambda age, v=EXT_VER: {'age': age, 'version': v, 'browser': 'Edge'}  # noqa: E731
    check('刚报到 -> ok', ev([], hb(10), EXT_VER)['level'] == 'ok')
    check('刚报到但版本旧 -> old', ev([], hb(10, '1.1.2'), EXT_VER)['level'] == 'old')
    check('报到过期 + 配置里开着 -> installed', ev([ok_f], hb(999), EXT_VER)['level'] == 'installed')
    check('没报到过 + 配置里开着 -> installed', ev([ok_f], None, EXT_VER)['level'] == 'installed')
    check('installed 说明里提到报到过期了多久', '分钟' in ev([ok_f], hb(999), EXT_VER)['detail'])
    check('配置里版本旧 -> old', ev([{**ok_f, 'version': '1.1.0'}], None, EXT_VER)['level'] == 'old')
    off = {**ok_f, 'enabled': False, 'reasons': [1]}
    r = ev([off], None, EXT_VER)
    check('配置里被用户关了 -> disabled，提到手动关闭', r['level'] == 'disabled' and '手动关闭' in r['detail'])
    check('被浏览器停用（别的原因）-> disabled', '浏览器停用' in ev([{**off, 'reasons': [536870912]}], None, EXT_VER)['detail'])
    gone = {**ok_f, 'path': r'D:\不存在的\文件夹', 'path_exists': False}
    check('文件夹没了 -> moved，带上旧路径', ev([gone], None, EXT_VER)['level'] == 'moved' and '不存在的' in ev([gone], None, EXT_VER)['detail'])
    check('什么都没有 -> missing', ev([], None, EXT_VER)['level'] == 'missing')
    check('过期报到 + 配置没有 -> missing', ev([], hb(999), EXT_VER)['level'] == 'missing')
    check('被关了但刚报到 -> 以报到为准（ok）', ev([off], hb(5), EXT_VER)['level'] == 'ok')
    check('没填软件自带版本时不判 old', ev([], hb(5, '9.9'), '')['level'] == 'ok')


# ============ C. 真实 Edge：配置记录 + 报到 ============
def test_real_edge():
    if not os.path.exists(EDGE):
        print('（没找到 Edge，跳过真实浏览器测试）')
        return
    tmp = tempfile.mkdtemp(prefix='yj_edge_')
    try:
        # C1. 让 Edge 正常跑完一次（会把扩展记进配置文件），然后用 scan 去读
        subprocess.run(edge_args(tmp, '--virtual-time-budget=6000', '--dump-dom', 'about:blank'),
                       capture_output=True, timeout=120)
        os.environ['YJ_BROWSER_ROOTS'] = 'Edge=' + tmp
        found = extcheck.scan()
        check('真实 Edge 配置：找到了我们的扩展', len(found) == 1, str(found))
        if found:
            f = found[0]
            check('真实 Edge 配置：开着、路径存在、版本是最新的',
                  f['enabled'] and f['path_exists'] and f['version'] == EXT_VER, str(f))
            check('真实 Edge 配置：路径就是 yuejuan-ext', os.path.normcase(f['path']) == os.path.normcase(EXT_DIR), f['path'])
            check('综合判断：installed', extcheck.evaluate(found, None, EXT_VER)['level'] == 'installed')
            # C2. 改配置模拟各种状态
            sp = os.path.join(tmp, 'Default', 'Secure Preferences')
            orig = open(sp, encoding='utf-8').read()
            d = json.loads(orig)
            ent = d['extensions']['settings'][f['id']]

            def rescan(**changes):
                e2 = json.loads(json.dumps(ent))
                e2.update(changes)
                d['extensions']['settings'][f['id']] = e2
                open(sp, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))
                return extcheck.scan()
            r1 = rescan(disable_reasons=[1])
            check('模拟"用户关了开关" -> enabled=False', r1 and not r1[0]['enabled'] and extcheck.evaluate(r1, None, EXT_VER)['level'] == 'disabled')
            r2 = rescan(disable_reasons=[], state=0)
            check('老版本格式 state=0 也算关了', r2 and not r2[0]['enabled'])
            r3 = rescan(disable_reasons=3)
            check('老版本格式 disable_reasons 是整数也算关了', r3 and not r3[0]['enabled'])
            check('真实记录里没有 manifest 字段（所以靠读文件夹里的 manifest.json 认）', 'manifest' not in ent)
            r4 = rescan(disable_reasons=[], path=r'D:\已经删掉的文件夹\yuejuan-ext')
            check('文件夹没了、但名字像我们的 -> 还认得出，判 moved',
                  r4 and not r4[0]['path_exists'] and extcheck.evaluate(r4, None, EXT_VER)['level'] == 'moved', str(r4))
            r5 = rescan(disable_reasons=[], path=r'D:\已经删掉的文件夹\别的名字')
            check('文件夹没了、名字也不像 -> 不乱认', r5 == [], str(r5))
            d2 = extcheck.scan(known_ids={f['id']})
            check('文件夹没了、名字不像，但这个 ID 以前报到过 -> 认得出', d2 and d2[0]['id'] == f['id'] and not d2[0]['path_exists'])
            # 别的扩展（文件夹在、manifest 名字不一样）不会被误认
            other = tempfile.mkdtemp(prefix='yj_other_ext_')
            open(os.path.join(other, 'manifest.json'), 'w', encoding='utf-8').write(json.dumps({'name': '别的扩展', 'version': '9'}, ensure_ascii=False))
            r6 = rescan(disable_reasons=[], path=other)
            check('别的名字的扩展不会被误认成我们的', r6 == [], str(r6))
            shutil.rmtree(other, ignore_errors=True)
            # 配置文件坏了：不报错，当作没找到
            open(sp, 'w', encoding='utf-8').write('{坏掉的')
            check('配置文件损坏：不抛异常，按没找到处理', extcheck.scan() == [])
            open(sp, 'w', encoding='utf-8').write(orig)
        del os.environ['YJ_BROWSER_ROOTS']

        # C3. 真的让扩展向软件报到（后台 service worker -> 8760，扩展里写死的就是这个端口）
        h = hubmod.Hub('AI阅卷助手', '1.0')
        if not h.start():
            print('（跳过“真实扩展向软件报到”：8760 被占用——多半是你自己开着 AI阅卷助手。把它关掉再测这一项。）')
        else:
            tmp2 = tempfile.mkdtemp(prefix='yj_edge2_')
            proc = subprocess.Popen(edge_args(tmp2, 'about:blank'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                t0, rec = time.time(), None
                while time.time() - t0 < 40 and not rec:
                    time.sleep(0.5)
                    rec = h.latest()
                check('真实 Edge 里的扩展向软件报到了', rec is not None, 'waited %.1fs' % (time.time() - t0))
                if rec:
                    check('报到内容：版本是最新的、浏览器 Edge', rec['version'] == EXT_VER and rec['browser'] == 'Edge', str(rec))
                    check('综合判断：ok', extcheck.evaluate([], rec, EXT_VER)['level'] == 'ok')
            finally:
                kill_tree(proc)
                h.stop()
                time.sleep(1)
                shutil.rmtree(tmp2, ignore_errors=True)
        # C4. "浏览器会无视命令行里的 edge:// 地址"这件事（软件为什么不能一键打开扩展管理页）+ 提示页在真实 Edge 里能打开
        h = hubmod.Hub('AI阅卷助手', '1.0', port=8792)   # 提示页在哪个端口都一样，用自己的，不去抢 8760
        if h.start():
            try:
                port = 9371

                def pages(prof, url):
                    pr = subprocess.Popen([EDGE, '--headless=new', '--remote-debugging-port=%d' % port, '--user-data-dir=' + prof,
                                           '--no-first-run', '--no-default-browser-check', '--disable-sync', url],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    got = []

                    def poll():
                        with OPENER.open('http://127.0.0.1:%d/json/list' % port, timeout=2) as r:
                            return [(t.get('url'), t.get('title')) for t in json.loads(r.read().decode('utf-8')) if t.get('type') == 'page']
                    try:
                        for _ in range(40):
                            time.sleep(0.5)
                            try:
                                got = poll()
                            except Exception:
                                continue
                            if any(u and 'sync-confirmation' not in u and u != 'edge://newtab/' for u, _ in got):
                                break
                        time.sleep(1.5)
                        try:
                            got = poll()    # 网址一出现就读到的标题常常还是空的：等页面加载完再读一次
                        except Exception:
                            pass
                    finally:
                        kill_tree(pr)
                        time.sleep(1)
                    return got
                p1 = tempfile.mkdtemp(prefix='yj_edge3_')
                got = pages(p1, 'http://127.0.0.1:8792/guide/extensions?b=Edge')
                shutil.rmtree(p1, ignore_errors=True)
                check('真实 Edge：从命令行打开提示页，页面真的是这个网址、标题对', any(u.startswith('http://127.0.0.1:8792/guide/extensions') and '扩展管理页' in (t or '') for u, t in got), str(got))
                p2 = tempfile.mkdtemp(prefix='yj_edge4_')
                got2 = pages(p2, 'edge://extensions/')
                shutil.rmtree(p2, ignore_errors=True)
                blocked = not any((u or '').startswith('edge://extensions') for u, _ in got2)
                print('（参考，不算通过/失败）命令行直接带 edge://extensions/ 时，Edge 是否无视它：%s  页面=%s' % ('是（所以软件不能一键打开）' if blocked else '否！可以改回一键打开了', got2))
            finally:
                h.stop()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ============ D. 补文件 ============
def png_size(path):
    if not os.path.isfile(path):
        return None
    with open(path, 'rb') as f:
        head = f.read(24)
    return struct.unpack('>II', head[16:24]) if head[1:4] == b'PNG' else None


def test_sync():
    base = tempfile.mkdtemp(prefix='yj_sync_')
    try:
        src = os.path.join(base, 'src')
        shutil.copytree(EXT_DIR, src, ignore=shutil.ignore_patterns('安装说明.txt'))
        app = os.path.join(base, 'app')
        appdata = os.path.join(base, 'appdata')
        os.makedirs(app)
        assets = os.path.join(base, 'assets')
        os.makedirs(assets)
        shutil.copytree(src, os.path.join(assets, 'extension'))
        d = extcheck.ensure_extension_dir(True, app, assets, '', appdata)
        check('打包后：扩展文件夹生成在 exe 旁边', d == os.path.join(app, '浏览器扩展') and os.path.isfile(os.path.join(d, 'manifest.json')), str(d))
        check('生成的文件齐全（含 background.js 和图标）', all(os.path.exists(os.path.join(d, p)) for p in
              ('manifest.json', 'background.js', 'inject.js', 'main.js', 'popup.html', 'popup.js', 'icons/icon128.png')))
        check('不会带上安装说明.txt', not os.path.exists(os.path.join(d, '安装说明.txt')))
        with open(os.path.join(d, 'manifest.json'), encoding='utf-8') as f:
            m = json.load(f)
        icons = sorted({(int(k), v) for part in (m['icons'], m['action']['default_icon']) for k, v in part.items()})
        check('manifest 里写的图标都在，大小和写的一样', len(icons) == 5 and all(png_size(os.path.join(d, v)) == (k, k) for k, v in icons), str(icons))
        check('图标文件夹里没有用不着的', sorted(os.listdir(os.path.join(d, 'icons'))) == sorted(os.path.basename(v) for _, v in icons))
        # 弄坏一个文件、删掉一个文件 -> 再同步应该修回来
        open(os.path.join(d, 'inject.js'), 'w', encoding='utf-8').write('// 被改坏了')
        os.remove(os.path.join(d, 'background.js'))
        extcheck.ensure_extension_dir(True, app, assets, '', appdata)
        check('被改坏/被删掉的文件会被补回来',
              open(os.path.join(d, 'inject.js'), encoding='utf-8').read() == open(os.path.join(src, 'inject.js'), encoding='utf-8').read()
              and os.path.exists(os.path.join(d, 'background.js')))
        # 用户自己放的多余文件不动
        open(os.path.join(d, 'my_note.txt'), 'w', encoding='utf-8').write('x')
        extcheck.ensure_extension_dir(True, app, assets, '', appdata)
        check('多余的文件不会被删', os.path.exists(os.path.join(d, 'my_note.txt')))
        # exe 旁边写不进去（这里用"一个文件挡在目录位置上"来模拟）-> 用本地应用数据里的
        blocker = os.path.join(base, 'blocker')
        open(blocker, 'w', encoding='utf-8').write('我是个文件，不是文件夹')
        d2 = extcheck.ensure_extension_dir(True, os.path.join(blocker, 'x'), assets, '', appdata)
        check('exe 旁边写不进去时退到应用数据目录', d2 and d2.startswith(appdata) and os.path.isfile(os.path.join(d2, 'manifest.json')), str(d2))
        # 开发时直接用源码文件夹
        check('开发时直接用 yuejuan-ext', extcheck.ensure_extension_dir(False, app, assets, EXT_DIR, appdata) == EXT_DIR)
        check('读得出软件带的扩展版本', extcheck.read_version(src) == EXT_VER, extcheck.read_version(src))
    finally:
        shutil.rmtree(base, ignore_errors=True)


def main():
    test_hub()
    test_evaluate()
    test_sync()
    test_real_edge()
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d 项检查，%d 项失败' % (len(RESULTS), len(bad)))
    for n in bad:
        print('  失败：' + n)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
