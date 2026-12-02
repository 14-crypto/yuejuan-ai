# -*- coding: utf-8 -*-
r"""设置和用户数据的单元测试：API Key 加密、老设置的换代、接口地址、阅卷记录放哪、请求真的发到设置里填的接口。
不碰界面，设置和记录都在临时文件夹里。用法：python -X utf8 dev\test_settings.py"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix='yj_settings_')
os.environ['YJ_SETTINGS_DIR'] = os.path.join(TMP, 'settings')
os.environ['YJ_NO_LOCAL'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC  # noqa: E402
sys.path.insert(0, APP_SRC)
import aiconf  # noqa: E402
import core  # noqa: E402

KEY = 'sk-' + 'fake' * 8      # 假的
bad = total = 0


def check(name, cond, detail=''):
    global bad, total
    total += 1
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (str(detail)[:500],)), flush=True)


def test_crypt():
    e = aiconf.protect(KEY)
    check('Key 加密：密文里没有明文，是一串普通字符', e and KEY not in e and e.isascii() and '\n' not in e, e[:20])
    check('Key 加密：解得开，和原来一样', aiconf.unprotect(e) == KEY)
    aiconf._plain.clear()
    check('Key 加密：不靠内存里记着的也解得开', aiconf.unprotect(e) == KEY)
    check('Key 加密：同一把 Key 每次的密文不一样', aiconf.protect(KEY) != e)
    aiconf._plain.clear()
    tampered = e[:-8] + ('A' if e[-8] != 'A' else 'B') + e[-7:]
    for name, x in (('改了一个字', tampered), ('太短', 'AAAA'), ('不是 base64', '这不是密文'), ('空的', '')):
        check('Key 加密：%s的密文解不开，返回 None、不出错' % name, aiconf.unprotect(x) is None)
    other = subprocess.run([sys.executable, '-X', 'utf8', '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import aiconf; print(aiconf.unprotect(sys.argv[2]) == "sk-" + "fake" * 8)', APP_SRC, e],
                           capture_output=True, text=True, timeout=60)
    check('Key 加密：重开一个程序（同一个 Windows 账户）也解得开', other.stdout.strip() == 'True', other.stdout + other.stderr)
    for n in range(40):
        aiconf.unprotect(aiconf.protect(KEY + str(n)))
    check('Key 加密：内存里记着的明文不会越积越多', len(aiconf._plain) <= 21, len(aiconf._plain))


def test_settings():
    s = aiconf.to_settings({'platform': 'zhixue'}, 'https://a.example.com', KEY, 'm-1')
    check('存设置：写地址、加密过的 Key、模型；没有明文', sorted(s['ai']) == ['base', 'key_enc', 'model'] and KEY not in json.dumps(s) and s['platform'] == 'zhixue', sorted(s['ai']))
    check('存设置：读回来一样', aiconf.from_settings(s) == ('https://a.example.com', KEY) and aiconf.model_from_settings(s) == 'm-1' and aiconf.state_of(s) == 'ok')
    s = aiconf.to_settings(s, 'https://a.example.com', KEY, aiconf.DEFAULT_MODEL)
    check('存设置：默认模型不写', sorted(s['ai']) == ['base', 'key_enc'])
    s = aiconf.to_settings(s, '', '', aiconf.DEFAULT_MODEL)
    check('存设置：都清空就没有 ai 这一段', 'ai' not in s and aiconf.state_of(s) == 'nokey', s)
    real = aiconf._dpapi
    aiconf._dpapi = lambda *a: None
    try:
        s = aiconf.to_settings({}, 'https://a.example.com', KEY)
        check('系统加密用不了时：退回存明文，照样能用（总比用不了强）', aiconf.from_settings(s) == ('https://a.example.com', KEY) and 'key_enc' not in s['ai'])
    finally:
        aiconf._dpapi = real
    for ai, want in (({}, 'nokey'), ({'base': 'https://a.example.com'}, 'nokey'), ({'key': KEY}, 'nobase'), ({'key': KEY, 'base': 'https://a.example.com'}, 'ok'),
                     ({'base': 'https://a.example.com', 'key_enc': 'AAAA'}, 'broken'), ({'key_enc': 5, 'base': 'x'}, 'broken'), ('坏的', 'nokey'), (None, 'nokey'), ({'key': 123, 'base': 5}, 'nokey'),
                     ({'key': KEY, 'base': 'ht!tp://坏的'}, 'nobase')):
        got = aiconf.state_of({'ai': ai})
        check('AI 接口填好没有：%s → %s' % (str(ai).replace(KEY, 'KEY'), want), got == want and core.AI_STATE_TEXT[got] is not None, got)
    check('每种没填好的情况都有一句话说明', all(core.AI_STATE_TEXT[k] for k in ('nokey', 'nobase', 'broken')))
    for t, want in (('https://api.x.com', 'https://api.x.com/v1'), ('https://api.x.com/', 'https://api.x.com/v1'), ('https://api.x.com/v1', 'https://api.x.com/v1'), ('https://api.x.com/v1/', 'https://api.x.com/v1'),
                    ('api.x.com/v1/chat/completions', 'https://api.x.com/v1'), ('https://x.cn/compatible-mode/v1', 'https://x.cn/compatible-mode/v1'), ('https://x.cn/api/v3', 'https://x.cn/api/v3'),
                    ('https://x.cn/api/paas/v4/', 'https://x.cn/api/paas/v4'), ('https://x.cn/api/v3/chat/completions', 'https://x.cn/api/v3'), ('http://127.0.0.1:9', 'http://127.0.0.1:9/v1'), ('', '')):
        base, err = aiconf.clean_base(t)
        check('接口地址 %r → %s' % (t, want), not err and aiconf.api_root(base) == want, (base, err, aiconf.api_root(base)))


def test_migrate():
    s = {'platform': 'ai2k12', 'ext_ids': ['a'], 'ai': {'key': KEY}}
    real = aiconf.DEFAULT_BASE
    aiconf.DEFAULT_BASE = 'https://default.example.com'
    try:
        check('老设置（Key 是明文、没写地址）：换成加密的、地址写明', aiconf.migrate(s) is True and sorted(s['ai']) == ['base', 'key_enc'] and s['ai']['base'] == 'https://default.example.com'
              and KEY not in json.dumps(s) and s['ext_ids'] == ['a'], sorted(s['ai']))
        check('老设置：换完以后 Key 还是那把', aiconf.from_settings(s) == ('https://default.example.com', KEY))
        check('老设置：再换一次什么都不变', aiconf.migrate(s) is False)
    finally:
        aiconf.DEFAULT_BASE = real
    check('地址写明了：以后默认地址变了（换成公开的那种包）也还是原来那个', aiconf.from_settings(s) == ('https://default.example.com', KEY) and aiconf.state_of(s) == 'ok')
    s = {'ai': {'key': KEY, 'base': 'https://mine.example.com', 'model': 'm-2'}}
    check('老设置（自己填过地址、模型）：都留着', aiconf.migrate(s) and aiconf.from_settings(s) == ('https://mine.example.com', KEY) and s['ai']['model'] == 'm-2')
    s = {'ai': {'key': KEY}}
    check('老设置、现在又没有默认地址：Key 换成加密的，提示补地址', aiconf.migrate(s) and aiconf.state_of(s) == 'nobase' and KEY not in json.dumps(s))
    for x in ({}, {'ai': {}}, {'ai': None}, {'ai': '坏的'}, {'ai': {'key': ''}}, {'ai': {'model': 'm'}}, {'ai': {'key': '有 空格'}}):
        before = json.dumps(x)
        check('没有 Key 的设置 %s：不动' % before, aiconf.migrate(x) is False and json.dumps(x) == before)

    core.save_settings({'platform': 'zhixue', 'ai': {'key': KEY, 'base': 'https://mine.example.com'}})
    core.migrate_settings()
    text = open(core.SETTINGS_FILE, encoding='utf-8').read()
    check('打开软件时：设置文件里的明文 Key 换成了加密的', KEY not in text and 'key_enc' in text and core.load_settings()['platform'] == 'zhixue')
    check('打开软件时：旁边没有留下带明文的临时文件', os.listdir(core.SETTINGS_DIR) == ['settings.json'], os.listdir(core.SETTINGS_DIR))


def test_local():
    """local.json：自己打包时预先填好的地址"""
    d = os.path.join(TMP, 'src')
    os.makedirs(d)
    shutil.copy(os.path.join(APP_SRC, 'aiconf.py'), d)
    code = 'import sys; sys.path.insert(0, sys.argv[1]); import aiconf; print(repr(aiconf.DEFAULT_BASE), repr(aiconf.DEFAULT_MODEL), aiconf.clean_base(""))'

    def run(env=None):
        e = {k: v for k, v in os.environ.items() if k != 'YJ_NO_LOCAL'}
        return subprocess.run([sys.executable, '-X', 'utf8', '-c', code, d], capture_output=True, text=True, encoding='utf-8', timeout=60, env=dict(e, **(env or {}))).stdout.strip()
    check('没有 local.json：默认地址是空的', run() == "'' 'deepseek-v4.1-flash' ('', '')", run())
    with open(os.path.join(d, 'local.json'), 'w', encoding='utf-8') as f:
        json.dump({'default_base': 'https://api.example.com/', 'default_model': 'my-model'}, f)
    check('有 local.json：用里面的地址、模型', run() == "'https://api.example.com' 'my-model' ('https://api.example.com', '')", run())
    check('YJ_NO_LOCAL=1：不读它（测试公开的那种包）', run({'YJ_NO_LOCAL': '1'}).startswith("'' "), run({'YJ_NO_LOCAL': '1'}))
    for text in ('写坏了{', '[]', '"x"', '{"default_base": null}'):
        with open(os.path.join(d, 'local.json'), 'w', encoding='utf-8') as f:
            f.write(text)
        check('local.json 内容是 %s：当成没有，软件照常打开' % text, run().startswith("'' 'deepseek-v4.1-flash'"), run())


def test_data_dir():
    app, sdir = os.path.join(TMP, 'app'), core.SETTINGS_DIR
    os.makedirs(app, exist_ok=True)
    real = core.APP_DIR, core.FROZEN
    core.APP_DIR = app
    try:
        new = os.path.join(sdir, '阅卷记录')
        for frozen in (True, False):
            core.FROZEN = frozen
            check('新用户%s：阅卷记录放在本机的应用数据里，不在软件旁边' % ('' if frozen else '（直接跑源码）'), core.default_data_dir() == new, core.default_data_dir())
        old = os.path.join(app, '阅卷记录')
        os.makedirs(os.path.join(old, '智学网', 'zhixue_images'))
        open(os.path.join(old, '运行记录.log'), 'w').close()
        core.FROZEN = True
        check('软件旁边有「阅卷记录」文件夹，但里面一份记录都没有：还是放应用数据', core.default_data_dir() == new)
        open(os.path.join(old, '智学网', 'zhixue_log.jsonl'), 'w').close()
        check('老用户（软件旁边已经有记录）：接着用那里，记录不会"不见了"', core.default_data_dir() == old)
        core.FROZEN = False
        check('直接跑源码：不管旁边有没有，都不往源码文件夹里放', core.default_data_dir() == new)
        core.FROZEN = True
        check('设置里选了别的位置：用选的', core.pick_data_root(os.path.join(TMP, 'chosen')) == os.path.join(TMP, 'chosen'))
        blocked = os.path.join(TMP, 'file')
        open(blocked, 'w').close()
        check('选的位置用不了（不是文件夹 / 移动硬盘没插）：退回默认位置', core.pick_data_root(os.path.join(blocked, '阅卷记录')) == old)
        for x in (None, '', 5, ['x']):
            check('设置里的位置是 %r：当没选' % (x,), core.pick_data_root(x) == old)
        check('试写用的文件没有留下', not os.path.exists(os.path.join(old, '.write_test')))
        check('same_path：大小写、斜杠、相对写法不同也认得是同一个', core.same_path(old, old.upper().replace('\\', '/')) and core.same_path(os.path.join(app, '.', '阅卷记录'), old) and not core.same_path(old, new))
    finally:
        core.APP_DIR, core.FROZEN = real


class Relay:
    """假的大模型接口：记下收到的请求，原样回一句话"""

    def __init__(self):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.got = got = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)).decode('utf-8'))
                got.append((self.path, self.headers.get('Authorization'), body))
                data = json.dumps({'choices': [{'message': {'role': 'assistant', 'content': '收到 %s' % body.get('model')}}]}).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.base = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


def test_request():
    """真的把请求发到设置里填的接口：地址、Key、模型、内容都对。地址的几种写法都试"""
    from PIL import Image
    import aicall
    buf = io.BytesIO()
    Image.new('RGB', (60, 40), 'white').save(buf, 'PNG')
    r = Relay()
    for tail, path in (('', '/v1/chat/completions'), ('/v1', '/v1/chat/completions'), ('/api/v3', '/api/v3/chat/completions'), ('/compatible-mode/v1', '/compatible-mode/v1/chat/completions')):
        s = aiconf.to_settings({}, aiconf.clean_base(r.base + tail)[0], KEY, 'my-vision-model')
        conf = (*aiconf.from_settings(s), aiconf.model_from_settings(s))
        r.got.clear()
        got = aicall.ask(conf, [aicall.text('照抄学生写的内容'), aicall.image(aicall.to_url(buf.getvalue()))], lambda t: t)
        ok = len(r.got) == 1 and r.got[0][0] == path and r.got[0][1] == 'Bearer ' + KEY and r.got[0][2]['model'] == 'my-vision-model' and r.got[0][2]['temperature'] == 0
        check('接口地址写成 …%s，请求发到 %s，Key、模型、参数都对' % (tail or '（只有域名）', path), ok, [(g[0], g[2].get('model')) for g in r.got])
        m = r.got[0][2]['messages'] if r.got else []
        check('…题目和答题图都带上，只有 user 消息（有的中转站会把 system 丢掉）', [x['role'] for x in m] == ['user'] and [c['type'] for c in m[0]['content']] == ['text', 'image_url'] and m[0]['content'][1]['image_url']['url'].startswith('data:image/'))
        check('…回复读得出来', got == '收到 my-vision-model', got)
    r.got.clear()
    s = aiconf.to_settings({}, '', '')
    try:
        aicall.ask((*aiconf.from_settings(s), aiconf.model_from_settings(s)), 'x', lambda t: t)
        err = ''
    except aicall.AIError as e:
        err = e.text
    check('Key 清掉了：马上就不再往外发', '还没有填' in err and not r.got, err)
    r.srv.shutdown()


def main():
    try:
        for f in (test_crypt, test_settings, test_migrate, test_local, test_data_dir, test_request):
            f()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print('共 %d 项，%s' % (total, '全部通过' if not bad else '失败 %d 项' % bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
