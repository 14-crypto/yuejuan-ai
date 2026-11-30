# -*- coding: utf-8 -*-
r"""
打包后的 AI阅卷助手.exe 里「只有实验」这一站能不能起来（不碰真实的阅卷网站）：
  - 设置、阅卷记录都指向临时目录，设置里填个假 key；--site 只有实验 --start
  - 看 8769 端口：/ping 通、/grader.js 是 exe 里带的那份（单个 AI 的版本，里面没有 API Key）
  - 往 /log 写一条假记录，看阅卷记录文件夹里「只有实验」下生成了日志（jsonl、csv、网页）
  - 只认 chrome-extension 和 ai2k12.com 来的请求：别的网站的 Origin 会被拒绝
  - 端口先被一个“旧的转发程序”占着（假的，回 {"ok":true,"logCount":3}）：exe 打开后要马上发现，运行记录里写明（不能悄悄拿来用）
用法：python dev\smoke_ai2k12_exe.py      （需要 8769、8760 端口空着：先把 AI阅卷助手 和手动开的转发程序关掉）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from urllib import request as R

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import EXE  # noqa: E402
import winapp  # noqa: E402
OPENER = R.build_opener(R.ProxyHandler({}))
RESULTS = []


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond)))
    print(('OK   ' if cond else 'FAIL ') + name + (('   [%s]' % detail) if detail else ''), flush=True)


def http(method, path, body=None, origin=None, port=8769):
    req = R.Request('http://127.0.0.1:%d%s' % (port, path), data=body, method=method)
    if origin:
        req.add_header('Origin', origin)
    if body is not None:
        req.add_header('Content-Type', 'application/json')
    try:
        with OPENER.open(req, timeout=5) as r:
            return r.status, r.read()
    except Exception as e:
        code = getattr(e, 'code', None)
        return code, (e.read() if hasattr(e, 'read') else str(e).encode('utf-8'))


STALE_STUB = r'''
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b = json.dumps({"ok": True, "logCount": 3}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''


def stale_phase(settings, tmp):
    """端口被旧的转发程序占着时打开 exe：运行记录里要写明发现了它"""
    stub = subprocess.Popen([sys.executable, '-c', STALE_STUB, '8769'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    data = os.path.join(tmp, 'data_stale')
    proc = None
    try:
        t0 = time.time()
        while time.time() - t0 < 15 and http('GET', '/ping')[0] != 200:
            time.sleep(0.2)
        check('（旧转发程序）假的旧转发程序占着 8769', http('GET', '/ping')[0] == 200)
        proc = winapp.App([EXE, '--data', data, '--site', '只有实验'], settings, os.path.join(tmp, 'fake_edge'), instance='a2smoke')
        log = os.path.join(data, '运行记录.log')
        found = ''
        t0 = time.time()
        while time.time() - t0 < 25 and not found:
            time.sleep(0.5)
            try:
                with open(log, encoding='utf-8') as f:
                    text = f.read()
                if '被一个旧的转发程序占着' in text:
                    found = text
            except OSError:
                pass
        check('（旧转发程序）exe 打开后发现了它：运行记录里写明“被一个旧的转发程序占着”，并告诉用户怎么办', found and '替换并启动' in found, found[-200:] if found else '没写')
        check('（旧转发程序）没有悄悄拿它来用：旧的还在、软件没有自己起服务（8769 上仍是旧的那个）',
              stub.poll() is None and json.loads(http('GET', '/ping')[1].decode('utf-8')).get('logCount') == 3)
    finally:
        if proc is not None:
            proc.wait_window(20)
            ok, _ = proc.close()   # 像用户那样关（强杀会在 %TEMP% 留下几十 MB 的解压目录）
            check('（旧转发程序）点叉：没启动服务，软件直接退出', ok)
            if not ok:
                proc.kill()
        if stub.poll() is None:
            stub.kill()
            stub.wait(5)
        time.sleep(0.5)


def main():
    for p in (8760, 8769):
        if http('GET', '/ping', port=p)[0] == 200:
            print('端口 %d 已经被占用，先把占用它的程序关掉再测' % p)
            return 2
    tmp = tempfile.mkdtemp(prefix='yj_a2smoke_')
    settings = os.path.join(tmp, 'settings')
    data = os.path.join(tmp, 'data')
    os.makedirs(settings)
    with open(os.path.join(settings, 'settings.json'), 'w', encoding='utf-8') as f:
        json.dump({'platform': 'ai2k12', 'ai': {'base': 'http://127.0.0.1:9', 'key': 'sk-test-' + '0' * 24}}, f)
    stale_phase(settings, tmp)
    app = winapp.App([EXE, '--data', data, '--site', '只有实验', '--start'], settings, os.path.join(tmp, 'fake_edge'), instance='a2smoke')
    try:
        t0 = time.time()
        up = False
        while time.time() - t0 < 60 and not up:
            time.sleep(0.5)
            up = http('GET', '/ping')[0] == 200
        check('exe 启动后「只有实验」的服务（8769）起来了', up, '%.1fs' % (time.time() - t0))
        if not up:
            return 1
        st, body = http('GET', '/grader.js')
        js = body.decode('utf-8', 'replace')
        check('/grader.js 是只有实验的面板脚本', st == 200 and '只有实验' in js and 'a2Grader' in js and len(js) > 50000, '%s %d 字' % (st, len(js)))
        check('面板脚本里没有 API Key，也没有多个 AI / 裁判的流程', 'sk-' not in js and 'JUDGE' not in js and '裁判' not in js and 'CONFIG.MODEL ' not in js)
        check('面板脚本里只配了一个 AI（CONFIG.MODEL）', 'MODEL: { id:' in js)
        # exe 里带的是不是最新版：模型格式容错、自动重试、面板版本自检都在（防止"软件换了、里面还是旧脚本"）
        check('exe 里的面板脚本是最新版（格式容错、自动重试、75 秒超时、版本自检都在）',
              all(k in js for k in ('class FormatError', 'AI_ERROR_RETRY', 'REQUEST_TIMEOUT_MS: 75000', 'function checkVersion')))
        ver = json.loads(http('GET', '/ping')[1].decode('utf-8')).get('ver') or ''
        check('/ping 里带着面板脚本的版本号（8 位十六进制）', len(ver) == 8 and all(c in '0123456789abcdef' for c in ver), ver)
        check('/grader.js 里的版本号和 /ping 里的是同一个，占位符已经换掉', ("PANEL_VER = '%s'" % ver) in js and "'__GRADER_VER__'" not in js, ver)
        check('同一个脚本多次取版本号不变', json.loads(http('GET', '/ping')[1].decode('utf-8')).get('ver') == ver and http('GET', '/grader.js')[1].decode('utf-8', 'replace') == js)
        st, _ = http('GET', '/ping', origin='https://evil.example.com')
        check('别的网站的请求被拒绝（403）', st == 403, str(st))
        st, _ = http('GET', '/ping', origin='https://qm.ai2k12.com')
        check('qm.ai2k12.com 的请求放行', st == 200, str(st))
        st, _ = http('GET', '/ping', origin='https://notai2k12.com')
        check('名字只是以 ai2k12.com 结尾的别家网站被拒绝', st == 403, str(st))
        st, _ = http('GET', '/ping', origin='chrome-extension://abcdefghijklmnopabcdefghijklmnop')
        check('浏览器扩展的请求放行', st == 200, str(st))
        entry = {'id': '9000|三-12', 'block': '三-12', 'blockLabel': '12~14', 'imageId': '9000', 'progress': '1/5', 'time': '2026-10-27 12:00:00',
                 'mode': '半自动', 'aiScore': 10, 'finalScore': None, 'review': '', 'final': [{'no': '12', 'correct': True}, {'no': '13', 'correct': True}, {'no': '14', 'correct': False}],
                 'models': [{'label': 'DeepSeek', 'id': 'deepseek-v4.1-flash', 'unclear': False, 'reason': '14：没写',
                             'blanks': [{'no': '12', 'read': '-1 或 -1/2', 'correct': True, 'note': ''}, {'no': '13', 'read': '[-21,39]', 'correct': True, 'note': ''},
                                        {'no': '14', 'read': '', 'correct': False, 'note': '没写'}]}]}
        entry.update({'finalScore': 10, 'finalAt': '2026-10-27 12:00:05', 'imageId': '9000'})
        st, _ = http('POST', '/log', json.dumps(entry, ensure_ascii=False).encode('utf-8'), origin='https://qm.ai2k12.com')
        check('/log 收下一条记录', st == 200, str(st))
        d = os.path.join(data, '只有实验')
        files = sorted(os.listdir(d)) if os.path.isdir(d) else []
        check('阅卷记录文件夹里生成了「只有实验」的日志', 'ai2k12_log.jsonl' in files and 'ai2k12_log.csv' in files and 'ai2k12_log.html' in files, str(files))
        st, page = http('GET', '/log.html')
        html = page.decode('utf-8', 'replace')
        check('审阅页能打开，显示 12~14、AI 10 分、没有“裁判”', st == 200 and '第 12~14 题' in html and '10' in html and '裁判' not in html, str(st))
        # —— 回评：软件在阅卷记录文件夹里写标记，阅卷页面通过 /log 的 op 取队列、报结果 ——
        def rpc(**body):
            st2, b = http('POST', '/log', json.dumps(body, ensure_ascii=False).encode('utf-8'), origin='https://qm.ai2k12.com')
            return st2, json.loads(b.decode('utf-8'))
        st, q = rpc(op='recheck-queue')
        check('（回评）没有标记时队列是空的，order 里有提交过的卷子', st == 200 and q['items'] == [] and q['order'] == ['9000'] and q['full'] == 15, str(q))
        with open(os.path.join(d, 'ai2k12_recheck.json'), 'w', encoding='utf-8') as f:   # 软件的日志页就是这样写标记的
            json.dump({'9000|三-12': {'score': 15, 'at': 1793000000000}, '没有这份|三-12': {'score': 5, 'at': 1}, '9000x': 'bad'}, f, ensure_ascii=False)
        st, q = rpc(op='recheck-queue')
        check('（回评）软件写了标记后：队列里有这一份、15 分、原来 10 分；不存在的、坏的标记不算', st == 200 and len(q['items']) == 1
              and q['items'][0]['imageId'] == '9000' and q['items'][0]['score'] == 15 and q['items'][0]['prev'] == 10 and q['items'][0]['markAt'] == 1793000000000, str(q))
        st, r = rpc(op='recheck-result', id='9000|三-12', markAt=1793000000000, state='done', score=15, note='')
        check('（回评）报告回评成功', st == 200 and r.get('ok') is True, str(r))
        st, q = rpc(op='recheck-queue')
        check('（回评）成功后队列里没有了', q['items'] == [], str(q))
        done = json.load(open(os.path.join(d, 'ai2k12_recheck_done.json'), encoding='utf-8'))
        check('（回评）结果文件里记下了：done、对应哪一次标记、时间', done['9000|三-12']['state'] == 'done' and done['9000|三-12']['markAt'] == 1793000000000 and done['9000|三-12']['doneAt'], str(done))
        last = [json.loads(x) for x in open(os.path.join(d, 'ai2k12_log.jsonl'), encoding='utf-8') if x.strip()][-1]
        check('（回评）日志里这份最后提交的分数改成了 15，并记了"从 10 改到 15"', last['finalScore'] == 15 and last['recheck']['from'] == 10 and last['recheck']['to'] == 15, str(last))
        st, r = rpc(op='recheck-result', id='不存在|三-12', state='done', score=3)
        check('（回评）对不存在的卷子报结果：不接受', r.get('ok') is False, str(r))
        with open(os.path.join(d, 'ai2k12_recheck.json'), 'w', encoding='utf-8') as f:   # 又标了一次（时间不同）：重新进队列
            json.dump({'9000|三-12': {'score': 5, 'at': 1793000000999}}, f)
        st, q = rpc(op='recheck-queue')
        check('（回评）又改了分数重新标记：重新进队列（旧结果针对的是上一次标记）', len(q['items']) == 1 and q['items'][0]['score'] == 5 and q['items'][0]['prev'] == 15, str(q))
        rpc(op='recheck-result', id='9000|三-12', markAt=1793000000999, state='failed', score=5, note='没找到')
        st, q = rpc(op='recheck-queue')
        check('（回评）失败的不会反复重试：不再出现在队列里（软件里显示失败，由你决定重试）', q['items'] == [], str(q))
        st, page = http('GET', '/log.html')
        check('（回评）审阅页上标出了"已回评"', '已回评' in page.decode('utf-8', 'replace'))
        st, ping = http('GET', '/ping')
        check('/ping 里的记录数是 1', json.loads(ping.decode('utf-8')).get('logCount') == 1, ping.decode('utf-8'))
    finally:
        opened = app.wait_window(20) and app.attach(20)
        ok, asked = app.close()
        check('点叉、确认后软件正常退出', opened and ok and asked, 'exit=%s asked=%s' % (ok, asked))
        if not ok:
            app.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d 项检查，%d 项失败' % (len(RESULTS), len(bad)))
    for n in bad:
        print('  失败：' + n)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
