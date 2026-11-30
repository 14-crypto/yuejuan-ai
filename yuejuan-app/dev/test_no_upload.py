# -*- coding: utf-8 -*-
"""阅卷记录不往任何网站上传：
  1. 要发出去的源码里（转发程序、面板脚本、扩展、软件本身、使用说明）没有 API Key，也没有上传、读复核分的代码；
  2. 真的起一个阅小二转发程序，收一篇交了分的作文：没有任何对外请求、没有 /rereviews 接口、CSV 和审阅页里没有复核分 / 审阅站的东西；
  3. build 的"保险"：转发程序里哪天又混进 API Key、或者 local.json 的 never_ship 里写的东西，打包的暂存阶段会直接停下来。
exe 本身的检查（读出 exe 里所有字符串）在 build.py 里，打包时自动做。
用法：python dev\\test_no_upload.py        不用开软件、不碰 8767（转发程序用空闲端口）
"""
import http.client
import importlib.util
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
ROOT = os.path.dirname(APP)
PROXY = os.path.join(ROOT, 'haoyuejuan', 'haoyuejuan_proxy.py')
PANEL = os.path.join(ROOT, 'haoyuejuan', 'haoyuejuan_grader.js')

bad = 0


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % detail), flush=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def http_req(port, method, path, body=None):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    c.request(method, path, body=json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None,
              headers={'Content-Type': 'application/json'})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


def shippable_files():
    """会进安装包（或者随包发给老师）的源文件：四个转发程序、四个面板脚本、浏览器扩展、软件本身的模块、使用说明"""
    out = []
    for folder, mod, js in (('xinjiaoyu', 'ai_grader_proxy', 'ai_grader.js'), ('zhixue', 'zhixue_proxy', 'zhixue_grader.js'),
                            ('haoyuejuan', 'haoyuejuan_proxy', 'haoyuejuan_grader.js'), ('ai2k12', 'ai2k12_proxy', 'ai2k12_grader.js')):
        out += [os.path.join(ROOT, folder, mod + '.py'), os.path.join(ROOT, folder, js)]
    ext = os.path.join(ROOT, 'yuejuan-ext')
    out += [os.path.join(ext, n) for n in os.listdir(ext) if n.endswith(('.js', '.json', '.html'))]
    out += [os.path.join(APP, n) for n in os.listdir(APP) if n.endswith('.py') and n not in ('build.py', 'make_icon.py')]
    ui = os.path.join(APP, 'ui')   # 2.0 起界面是网页，也整个打进 exe
    out += [os.path.join(ui, n) for n in os.listdir(ui) if n.endswith(('.js', '.html', '.css'))]
    out.append(os.path.join(APP, '使用说明.txt'))
    return out


def main():
    sys.path.insert(0, APP)
    bld = load('yj_build', os.path.join(APP, 'build.py'))
    tmp = tempfile.mkdtemp(prefix='yj_noup_')
    real_urlopen = urllib.request.urlopen
    calls = []

    def fake_urlopen(req, *a, **k):          # 任何对外请求都记下来并拒绝（测试期间不让真的出网）
        calls.append(getattr(req, 'full_url', str(req)))
        raise RuntimeError('测试：不让出网')
    try:
        print('--- 1. 要发出去的源码里没有不该有的东西')
        files = shippable_files()
        hits = []
        for p in files:
            t = open(p, encoding='utf-8', errors='replace').read()
            if bld.KEY_RX.search(t) or bld.BLOCK_RX.search(t):
                hits.append(os.path.relpath(p, ROOT))
        check('%d 个要发出去的源文件里没有 API Key，也没有 never_ship 里写的东西' % len(files), not hits, hits)
        proxy_src = open(PROXY, encoding='utf-8').read()
        gone = ('REMOTE_LOG', 'REMOTE_DELAY', 'schedule_upload', 'upload_remote', 'poll_reviews', 'pending_rereviews', 'remote_payload', '/rereviews',
                'reviewScore', 'remoteUrl', 'remoteId')
        check('阅小二转发程序：上传、补传、读复核分、/rereviews 的代码都没了', not [w for w in gone if w in proxy_src], [w for w in gone if w in proxy_src])
        panel_src = open(PANEL, encoding='utf-8').read()
        gone_js = ('AUTO_REREVIEW', 'loadRereviews', 'doRereviews', 'showRereviews', '/rereviews', 'hyg-rr')
        check('阅小二面板脚本：按审阅站复核分自动回评的联动都没了', not [w for w in gone_js if w in panel_src], [w for w in gone_js if w in panel_src])
        check('面板里"到平台评卷历史回评一篇"的动作还在（控制台 __hyGrader.rereview；补原图也要用它的 openReview）',
              'async function rereview(' in panel_src and 'async function openReview(' in panel_src and 'async function backfillImages(' in panel_src
              and 'rereview, openReview, backfillImages' in panel_src)

        print('--- 2. 真的起一个转发程序：收一篇交了分的作文')
        urllib.request.urlopen = fake_urlopen
        m = load('hy_src', PROXY)
        data = os.path.join(tmp, 'data')
        os.makedirs(data)
        old = m.HERE
        for k, v in list(vars(m).items()):
            if k.isupper() and isinstance(v, str) and (v == old or v.startswith(old + os.sep)):
                setattr(m, k, data + v[len(old):])
        m.PORT = free_port()
        server = m.start()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            entry = {'id': 'T1', 'secret': 'S001', 'title': '测试作文', 'time': '2026-10-29 10:00:00', 'aiScore': 40, 'finalScore': 40, 'full': 60,
                     'models': [{'label': 'DeepSeek', 'id': 'deepseek-v4.1-flash', 'score': 40, 'items': [], 'level': '二类'}]}
            st, _ = http_req(m.PORT, 'POST', '/log', entry)
            time.sleep(1.2)
            st_rr, _ = http_req(m.PORT, 'GET', '/rereviews')
            st_ping, ping = http_req(m.PORT, 'GET', '/ping')
            st_html, html = http_req(m.PORT, 'GET', '/log.html')
            logtxt = open(m.LOG_FILE, encoding='utf-8').read() if os.path.exists(m.LOG_FILE) else ''
            csv_head = open(m.LOG_CSV, encoding='utf-8-sig').readline()
            e = m._entries['T1']
            check('作文能正常收下，/ping 和本地审阅页 /log.html 照常', st == 200 and st_ping == 200 and st_html == 200 and 'S001' in html.decode('utf-8'), (st, st_ping, st_html))
            check('没有任何对外请求', calls == [], calls)
            check('没有排上传的东西（模块里没有上传函数、没有上传线程）',
                  not any(hasattr(m, n) for n in ('schedule_upload', '_upload_worker', 'remote_job', '_poll_loop', 'poll_reviews')))
            check('条目里没有 remote* 字段', not [k for k in e if k.startswith('remote')], [k for k in e if k.startswith('remote')])
            check('/rereviews 接口没有了（404）', st_rr == 404, st_rr)
            check('CSV 表头里没有"复核分""反馈"两列', '复核分' not in csv_head and '反馈' not in csv_head and '提交分' in csv_head, csv_head)
            check('审阅页和运行记录里没有"审阅站"', '审阅站' not in html.decode('utf-8') and '审阅站' not in logtxt)
        finally:
            server.shutdown()
            server.server_close()

        print('--- 3. build 的保险：转发程序里又混进 API Key / never_ship 里写的东西就停下来')
        urllib.request.urlopen = real_urlopen
        bld.PROXY_STAGE = os.path.join(tmp, 'stage')
        ok = True
        try:
            bld.stage_proxies()
        except SystemExit as ex:
            ok = False
            print('      暂存时停下了：', ex)
        check('真的源码暂存顺利，四个副本和源文件一样', ok and all(
            open(os.path.join(bld.PROXY_STAGE, mod + '.py'), encoding='utf-8').read() == open(os.path.join(ROOT, folder, mod + '.py'), encoding='utf-8').read() for folder, mod, _ in bld.PROXIES))
        bld.BLOCK_RX = re.compile('yj_[0-9a-f]{32,}|review[.]example[.]com')
        fake_root = os.path.join(tmp, 'fake_root')
        os.makedirs(os.path.join(fake_root, 'haoyuejuan'))
        os.makedirs(os.path.join(fake_root, 'ai2k12'))
        tok = 'yj_' + 'ab12cd34' * 6
        bld.ROOT = fake_root
        bld.PROXIES = [('haoyuejuan', 'haoyuejuan_proxy', 'x.js'), ('ai2k12', 'ai2k12_proxy', 'y.js')]
        clean = "X = 1\n"
        cases = [
            ('阅小二转发程序里又出现了 token：停下来', "REMOTE_LOG_TOKEN = '%s'\n" % tok, clean, True),
            ('阅小二转发程序里有不想发出去的网址：也停下来', "URL = 'https://review.example.com/api/logs'\n", clean, True),
            ('别的转发程序里混进 token：也停下来', clean, "X = '%s'\n" % tok, True),
            ('转发程序里混进 API Key：停下来', "API_KEY = 'sk-%s'\n" % ('a1b2' * 8), clean, True),
            ('注释里混进 API Key：也停下来', clean, "# 备用 sk-%s\n" % ('c3d4' * 8), True),
            ('都干净：顺利通过', clean, clean, False),
        ]
        for name, hy_src, a2_src, should_stop in cases:
            with open(os.path.join(fake_root, 'haoyuejuan', 'haoyuejuan_proxy.py'), 'w', encoding='utf-8') as f:
                f.write(hy_src)
            with open(os.path.join(fake_root, 'ai2k12', 'ai2k12_proxy.py'), 'w', encoding='utf-8') as f:
                f.write(a2_src)
            bld.PROXY_STAGE = os.path.join(tmp, 'stage_fake')
            stopped = False
            try:
                bld.stage_proxies()
            except SystemExit:
                stopped = True
            check(name, stopped == should_stop, 'stopped=%s' % stopped)
    finally:
        urllib.request.urlopen = real_urlopen
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n%d 项失败' % bad if bad else '\n全部通过')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
