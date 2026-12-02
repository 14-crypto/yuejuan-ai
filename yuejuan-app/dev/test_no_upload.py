# -*- coding: utf-8 -*-
r"""学生的东西不往外传：
  1. 要发出去的源码里（软件本身、面板、扩展、使用说明）没有 API Key、没有 local.json 的 never_ship 里写的东西；
  2. 源码里会连网的地方只有这几处：AI 接口（老师自己填的）、答题图所在的阅卷网站、本机；
  3. 真的批一份、改一份、归纳一次：所有往外的请求都只到老师填的那个接口，答题图只发给它；
  4. build 的"保险"：源文件里哪天混进 API Key、或者 never_ship 里写的东西，打包的第一步就停下来。
exe 本身的检查（读出 exe 里所有字符串）在 build.py 里，打包时自动做。
用法：python -X utf8 dev\test_no_upload.py        不用开软件，不连外网
"""
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.request

os.environ['YJ_NO_LOCAL'] = '1'
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
ROOT = os.path.dirname(APP)
sys.path.insert(0, HERE)
sys.path.insert(0, APP)
import fake_ai  # noqa: E402

bad = 0


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (detail,)), flush=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def shippable_files():
    """会进安装包（或者随包发给老师）的源文件：面板、浏览器扩展、软件本身的模块、界面、使用说明"""
    out = []
    for folder, exts in ((os.path.join(ROOT, 'panel'), ('.js',)), (os.path.join(ROOT, 'yuejuan-ext'), ('.js', '.json', '.html')), (os.path.join(APP, 'ui'), ('.js', '.html', '.css')), (APP, ('.py',))):
        out += [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(exts) and n not in ('build.py', 'make_icon.py')]
    return out + [os.path.join(APP, '使用说明.txt')]


def main():
    bld = load('yj_build', os.path.join(APP, 'build.py'))
    tmp = tempfile.mkdtemp(prefix='yj_noup_')
    try:
        print('--- 1. 要发出去的源码里没有不该有的东西')
        files = shippable_files()
        hits = [os.path.relpath(p, ROOT) for p in files if bld.KEY_RX.search(open(p, encoding='utf-8', errors='replace').read()) or bld.BLOCK_RX.search(open(p, encoding='utf-8', errors='replace').read())]
        check('%d 个要发出去的源文件里没有 API Key，也没有 never_ship 里写的东西' % len(files), not hits, hits)
        gone = ('REMOTE_LOG', 'upload_remote', 'poll_reviews', '/rereviews', 'remoteUrl', 'remoteId')
        left = [(os.path.basename(p), w) for p in files for w in gone if w in open(p, encoding='utf-8', errors='replace').read()]
        check('上传、读复核分的代码一点也没有', not left, left)

        print('--- 2. 会连网的地方只有这几处')
        net = re.compile(r'urlopen\(|requests\.|http\.client|httpx|socket\.create_connection|smtplib|ftplib')
        where = sorted({os.path.basename(p) for p in files if p.endswith('.py') for ln in open(p, encoding='utf-8') if net.search(ln) and not ln.lstrip().startswith(('#', 'import', 'from'))})
        check('Python 里会连网的模块：问 AI、测接口、下载答题图、看本机端口', set(where) <= {'aicall.py', 'aiconf.py', 'siteserver.py', 'core.py', 'hub.py', 'extcheck.py'}, where)
        web = re.compile(r'https?://[^\s\'"`)<>]+')
        urls = sorted({u for p in files if p.endswith('.js') and os.path.basename(os.path.dirname(p)) in ('panel', 'ui') for u in web.findall(open(p, encoding='utf-8').read())})
        check('面板、界面里写死的网址只有本机的', all(re.match(r'https?://(127\.0\.0\.1|localhost|www\.w3\.org|api\.example\.com)', u) or u in ('http://', 'https://') for u in urls), urls)

        print('--- 3. 真的用一遍，看它往哪儿发')
        calls = []
        real = urllib.request.OpenerDirector.open

        def spy(self, req, *a, **k):
            calls.append(getattr(req, 'full_url', req))
            return real(self, req, *a, **k)
        urllib.request.OpenerDirector.open = spy
        ai = fake_ai.FakeAI()
        try:
            import desk
            import siteserver
            import sites
            d = desk.Desk(os.path.join(tmp, 'data'), lambda: (ai.base, 'sk-test-0000000000000000', 'm'), lambda *a: None, lambda *a: None)
            r = d.upload('zhixue', '', 'question', 'a.png', fake_ai.paper_image())
            d.find(r['id'])
            q = None
            for _ in range(200):
                time.sleep(0.05)
                q = next(iter(d.store.all('q-')), None)
                if q and not d.jobs.working(q['id']):
                    break
            d.upload('zhixue', q['id'], 'answer', 'b.png', fake_ai.paper_image())
            d.table(q['id'])
            while d.jobs.working(q['id']):
                time.sleep(0.05)
            svc = siteserver.SiteService(sites.BY_KEY['zhixue'], d, lambda t: None, os.path.join(ROOT, 'panel'))
            ai.grades = [[4, 8], [4, 6]]
            for n, f in ((1, 12), (2, 4)):
                svc.handle({'op': 'grade', 'qid': q['id'], 'paper': 'p%d' % n, 'images': [fake_ai.data_url(fake_ai.paper_image(str(n)))], 'wait': 10})
                svc.handle({'op': 'save', 'qid': q['id'], 'paper': 'p%d' % n, 'mode': 'semi'})
                svc.handle({'op': 'final', 'qid': q['id'], 'paper': 'p%d' % n, 'score': f})
            d.suggest(q['id'], [x['id'] for x in d.changed_list(d.store.get(q['id']))])
            while d.jobs.working(q['id']):
                time.sleep(0.05)
            check('认题、整理、批两份、归纳规则都做了', {h[0] for h in ai.hits} >= {'find', 'table', 'points', 'rules'}, {h[0] for h in ai.hits})
            check('所有往外的请求都只到老师填的那个接口', calls and all(str(u).startswith(ai.base + '/v1/') for u in calls), [u for u in calls if not str(u).startswith(ai.base)][:3])
            check('归纳规则只发文字，不再发答题图', all(h[2] == 0 for h in ai.hits if h[0] == 'rules'))
        finally:
            urllib.request.OpenerDirector.open = real
            ai.stop()

        print('--- 4. build 的保险：源文件里混进 API Key / never_ship 里写的东西就停下来')
        ok = True
        try:
            bld.check_sources()
        except SystemExit as ex:
            ok = False
            print('      停下了：', ex)
        check('真的源码：顺利通过', ok)
        bld.BLOCK_RX = re.compile('yj_[0-9a-f]{32,}|review[.]example[.]com')
        bld.HERE, bld.PANEL, bld.UI = (os.path.join(tmp, x) for x in ('app', 'panel', 'ui'))
        for x in (bld.HERE, bld.PANEL, bld.UI):
            os.makedirs(x)
        tok = 'yj_' + 'ab12cd34' * 6
        for name, where, text, stop in (
                ('软件模块里混进 API Key：停下来', 'app/core.py', "KEY = 'sk-%s'\n" % ('a1b2' * 8), True), ('注释里混进 API Key：也停下来', 'app/desk.py', '# 备用 sk-%s\n' % ('c3d4' * 8), True),
                ('面板里混进 token：停下来', 'panel/zhixue.js', "const T = '%s';\n" % tok, True), ('界面里有不想发出去的网址：停下来', 'ui/app.js', "fetch('https://review.example.com/api')\n", True),
                ('都干净：顺利通过', 'app/ok.py', 'X = 1\n', False)):
            p = os.path.join(tmp, *where.split('/'))
            with open(p, 'w', encoding='utf-8') as f:
                f.write(text)
            stopped = False
            try:
                bld.check_sources()
            except SystemExit:
                stopped = True
            check(name, stopped == stop, 'stopped=%s' % stopped)
            os.remove(p)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n%d 项失败' % bad if bad else '\n全部通过')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
