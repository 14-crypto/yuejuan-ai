# -*- coding: utf-8 -*-
r"""
打包后的 AI阅卷助手.exe 里四个网站的服务能不能起来（不碰真实的阅卷网站）：
  对每个站：设置、阅卷记录都指向临时目录，设置里填个假 key，阅卷记录里先放好一道题；--site <网站> --start
  - /ping 通、带着面板的版本号；/grader.js 是这个站的面板，没有 API Key
  - 别的网站的请求被拒绝（403），这个站自己的网页、浏览器扩展放行
  - 面板的请求（用哪道题、记一份、记提交的分）都能走通，日志写进阅卷记录
  - 只有实验：回评的标记、队列、报结果
  - 端口先被一个“旧的转发程序”占着：exe 打开后要马上发现，运行记录里写明（不能悄悄拿来用）
  - 关掉软件后端口放开
用法：python dev\smoke_sites_exe.py [exe 路径]      （需要 8760、8765~8769 端口空着：先把 AI阅卷助手 关掉）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from urllib import request as R

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC, EXE as DEFAULT_EXE  # noqa: E402
sys.path.insert(0, APP_SRC)
import questions  # noqa: E402
import winapp  # noqa: E402
EXE = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_EXE
OPENER = R.build_opener(R.ProxyHandler({}))
RESULTS = []
SITES = [  # (网站名, key, 端口, 面板的根元素, 这个站的网页 Origin, 名字像它的别家网站, 日志文件)
    ('新教育', 'xinjiaoyu', 8765, 'aig-root', 'https://www.xinjiaoyu.com', 'https://notxinjiaoyu.com', 'ai_grader_log.jsonl'),
    ('智学网', 'zhixue', 8766, 'zxg-root', 'https://www.zhixue.com', 'https://zhixue.com.evil.com', 'zhixue_log.jsonl'),
    ('阅小二', 'haoyuejuan', 8767, 'hyg-root', 'https://www.haoyuejuan.com', 'https://nothaoyuejuan.com', 'haoyuejuan_log.jsonl'),
    ('只有实验', 'ai2k12', 8769, 'a2g-root', 'https://qm.ai2k12.com', 'https://notai2k12.com', 'ai2k12_log.jsonl'),
]


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond)))
    print(('OK   ' if cond else 'FAIL ') + name + (('   [%s]' % (detail,)) if detail and not cond else ''), flush=True)


def http(port, path, origin=None, body=None):
    req = R.Request('http://127.0.0.1:%d%s' % (port, path), data=None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8'))
    if origin:
        req.add_header('Origin', origin)
    if body is not None:
        req.add_header('Content-Type', 'application/json')
    try:
        with OPENER.open(req, timeout=8) as r:
            return r.status, r.read()
    except Exception as e:
        return getattr(e, 'code', None), (e.read() if hasattr(e, 'read') else str(e).encode('utf-8'))


STALE_STUB = r"""
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b = json.dumps({"ok": True, "logCount": 3}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
"""


def make_settings(tmp, key):
    settings = os.path.join(tmp, 'settings')
    os.makedirs(settings)
    with open(os.path.join(settings, 'settings.json'), 'w', encoding='utf-8') as f:
        json.dump({'platform': key, 'ai': {'base': 'http://127.0.0.1:9', 'key': 'sk-test-' + '0' * 24}}, f)
    return settings


def test_stale(port=8769):
    """端口被旧的转发程序占着时打开 exe：运行记录里要写明发现了它"""
    tmp = tempfile.mkdtemp(prefix='yj_stale_smoke_')
    settings, data = make_settings(tmp, 'ai2k12'), os.path.join(tmp, 'data')
    stub = subprocess.Popen([sys.executable, '-c', STALE_STUB, str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    app = None
    try:
        t0 = time.time()
        while time.time() - t0 < 15 and http(port, '/ping')[0] != 200:
            time.sleep(0.2)
        check('（旧转发程序）假的旧转发程序占着 %d' % port, http(port, '/ping')[0] == 200)
        app = winapp.App([EXE, '--data', data, '--site', '只有实验'], settings, os.path.join(tmp, 'fake_edge'), instance='stalesmoke')
        log, found, t0 = os.path.join(data, '运行记录.log'), '', time.time()
        while time.time() - t0 < 25 and not found:
            time.sleep(0.5)
            try:
                text = open(log, encoding='utf-8').read()
            except OSError:
                continue
            if '被一个旧的转发程序占着' in text:
                found = text
        check('（旧转发程序）exe 打开后发现了它：运行记录里写明，并告诉用户怎么办', found and '替换并启动' in found, found[-200:] if found else '没写')
        check('（旧转发程序）没有悄悄拿它来用：旧的还在、软件没有自己起服务', stub.poll() is None and json.loads(http(port, '/ping')[1].decode('utf-8')).get('logCount') == 3)
    finally:
        if app is not None:
            app.wait_window(20) and app.attach(20)      # 等界面出来再关：窗口刚冒出来的那一瞬间（人手点不到）叉会被吞掉
            ok, _ = app.close()   # 像用户那样关（强杀会在 %TEMP% 留下几十 MB 的解压目录）
            check('（旧转发程序）点叉：没启动服务，软件直接退出', ok)
            if not ok:
                app.kill()
        if stub.poll() is None:
            stub.kill()
            stub.wait(5)
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)


def test_site(name, key, port, root, origin, fake, jsonl):
    print('=== %s（端口 %d）' % (name, port))
    tmp = tempfile.mkdtemp(prefix='yj_site_smoke_')
    settings, data = make_settings(tmp, key), os.path.join(tmp, 'data')
    st = questions.Store(data)
    q = st.put(questions.blank(key))['id']
    st.patch(q, {'no': '17', 'full': 12, 'kind': 'points', 'text': '题目', 'exam': '期中', 'rows': [{'what': '要点', 'score': 12, 'partial': True}]})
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
        check('[%s] /ping 里带着面板的版本号（8 位十六进制），记录数是 0' % name, len(ver) == 8 and all(c in '0123456789abcdef' for c in ver) and ping.get('logCount') == 0, str(ping))
        code, body = http(port, '/grader.js')
        js = body.decode('utf-8', 'replace')
        check('[%s] /grader.js 是这个站的面板：公共部分 + 这个站的部分，版本号、端口都对' % name, code == 200 and js.startswith('window.__yjSite = ') and ('"ver": "%s"' % ver) in js and ('"port": %d' % port) in js and ("'%s'" % root) in js and '__yjPanel' in js
              and len(js) > 40000, '%s %d 字' % (code, len(js)))
        check('[%s] 别的站的部分没混进来' % name, not [r for *_, r, _o, _f, _j in SITES if r != root and "rootId: '%s'" % r in js])
        check('[%s] 脚本里没有 API Key、没有接口地址' % name, 'sk-' not in js and '127.0.0.1:9' not in js.replace('127.0.0.1:%d' % port, ''))
        check('[%s] 同一个脚本多次取，版本号不变' % name, json.loads(http(port, '/ping')[1].decode('utf-8')).get('ver') == ver and http(port, '/grader.js')[1].decode('utf-8', 'replace') == js)
        for o, want in (('https://evil.example.com', 403), (fake, 403), (origin, 200), ('chrome-extension://abcdefghijklmnopabcdefghijklmnop', 200)):
            check('[%s] %s 的请求：%s' % (name, o, '放行' if want == 200 else '拒绝'), http(port, '/ping', origin=o)[0] == want and http(port, '/log', o, {'op': 'page'})[0] == want)

        def op(**kw):
            c, b = http(port, '/log', origin, kw)
            return json.loads(b.decode('utf-8')) if c == 200 else {'code': c}
        r = op(op='page', block='17', full=12)
        check('[%s] 面板问用哪道题：给的是阅卷记录里的那一道' % name, r.get('q') and r['q']['id'] == q and not r['q']['why'], r)
        check('[%s] 选定' % name, op(op='use', qid=q, block='17', full=12).get('ok'))
        check('[%s] 记一份、记提交的分' % name, op(op='save', qid=q, paper='P1', code='C1', imageId='9000', progress='1/5', mode='semi').get('ok') and op(op='final', qid=q, paper='P1', score=10).get('ok'))
        log_path = os.path.join(data, name, jsonl)
        rows = [json.loads(x) for x in open(log_path, encoding='utf-8') if x.strip()] if os.path.isfile(log_path) else []
        check('[%s] 日志写进了阅卷记录' % name, rows and rows[0]['id'] == q + '|P1' and rows[-1].get('finalScore') == 10, rows[-1:])
        check('[%s] 接口连不上：批的时候说清楚，不会卡住' % name, (lambda g: g.get('state') in ('failed', 'working'))(op(op='grade', qid=q, paper='P2', images=['data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='], wait=1)))
        if key == 'ai2k12':
            d, eid = os.path.join(data, name), q + '|P1'
            check('（回评）没有标记时队列是空的，order 里有提交过的卷子', (lambda x: x.get('items') == [] and x.get('order') == ['9000'])(op(op='recheck-queue')), op(op='recheck-queue'))
            with open(os.path.join(d, 'ai2k12_recheck.json'), 'w', encoding='utf-8') as f:   # 软件的日志页就是这样写标记的
                json.dump({eid: {'score': 12, 'at': 1793000000000}, '没有这份': {'score': 5, 'at': 1}, '9000x': 'bad'}, f, ensure_ascii=False)
            x = op(op='recheck-queue')
            check('（回评）写了标记后：队列里有这一份；不存在的、坏的标记不算', len(x['items']) == 1 and x['items'][0]['imageId'] == '9000' and x['items'][0]['score'] == 12 and x['items'][0]['prev'] == 10 and x['items'][0]['markAt'] == 1793000000000, x)
            check('（回评）报告回评成功，队列里没有了', op(op='recheck-result', id=eid, markAt=1793000000000, state='done', score=12, note='').get('ok') and op(op='recheck-queue')['items'] == [])
            last = [json.loads(y) for y in open(log_path, encoding='utf-8') if y.strip()][-1]
            check('（回评）日志里最后提交的分数改成了 12，并记了"从 10 改到 12"', last.get('finalScore') == 12 and last['recheck']['from'] == 10 and last['recheck']['to'] == 12, last)
            check('（回评）对不存在的卷子报结果：不接受', op(op='recheck-result', id='不存在', state='done', score=3).get('ok') is False)
            with open(os.path.join(d, 'ai2k12_recheck.json'), 'w', encoding='utf-8') as f:   # 又标了一次（时间不同）：重新进队列
                json.dump({eid: {'score': 5, 'at': 1793000000999}}, f)
            check('（回评）重新标记：重新进队列', (lambda i: len(i) == 1 and i[0]['score'] == 5 and i[0]['prev'] == 12)(op(op='recheck-queue')['items']))
            op(op='recheck-result', id=eid, markAt=1793000000999, state='failed', score=5, note='没找到')
            check('（回评）失败的不会反复重试', op(op='recheck-queue')['items'] == [])
        text = open(os.path.join(data, '运行记录.log'), encoding='utf-8', errors='replace').read()
        check('[%s] 运行记录里写着服务已启动，没有 Traceback、没有 Key' % name, '服务已启动' in text and 'Traceback' not in text and 'sk-test' not in text, text[-300:])
    finally:
        opened = app.wait_window(20) and app.attach(20)   # 像用户那样关：点叉 → 网页里确认（强杀会在 %TEMP% 留下几十 MB 的解压目录）
        ok, asked = app.close()
        check('[%s] 点叉、确认后软件正常退出' % name, opened and ok and asked, 'exit=%s asked=%s' % (ok, asked))
        if not ok:
            app.kill()
        check('[%s] 关掉软件后端口放开' % name, http(port, '/ping')[0] != 200)
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    for p in (8760, 8765, 8766, 8767, 8769):
        if http(p, '/ping')[0] == 200:
            print('端口 %d 已经被占用，先把占用它的程序关掉再测' % p)
            return 2
    if not os.path.exists(EXE):
        print('找不到 exe：%s' % EXE)
        return 2
    test_stale()
    for site in SITES:
        test_site(*site)
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d 项检查，%d 项失败' % (len(RESULTS), len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
