# -*- coding: utf-8 -*-
r"""「改卷」页的后台（desk.py）和网站服务（siteserver.py）的测试：放题目 → 认 → 选 → 放答案 → 给分表 → 批 → 归纳规则 → 试新规则；
面板的各种请求（来源检查、同一份不重复批、并发、提前批、记日志、回评）。AI 是假的，不联网。用法：python -X utf8 dev\test_desk.py"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

os.environ['YJ_NO_LOCAL'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC, PANEL  # noqa: E402
sys.path.insert(0, APP_SRC)
import aicall  # noqa: E402
import desk as deskmod  # noqa: E402
import fake_ai  # noqa: E402
import questions  # noqa: E402
import sites  # noqa: E402
import siteserver  # noqa: E402

bad = 0
ROOT = tempfile.mkdtemp(prefix='yj_desk_')
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (detail,)), flush=True)
    return cond


def until(fn, t=10):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.02)
    return None


ai = fake_ai.FakeAI()
LOGS = []
CONF = [ai.base, 'sk-test-0000000000000000', 'deepseek-v4.1-flash']
aicall._sleep = lambda sec, stopped: (stopped and stopped() and (_ for _ in ()).throw(aicall.AIError('stop', '已停止')))
desk = deskmod.Desk(ROOT, lambda: tuple(CONF), lambda tag, t: LOGS.append((tag, t)), lambda *a: None)
KEY = 'zhixue'
get = desk.store.get
done = lambda oid, kind: until(lambda: (desk.jobs.get(oid, kind) or type('x', (), {'state': ''})).state != 'working' and desk.jobs.get(oid, kind))  # noqa: E731
PNG = fake_ai.paper_image()

try:
    # ======================= 放题目 =======================
    check('没选网站：不收', not desk.upload('', '', 'question', 'a.png', PNG)['ok'])
    r = desk.upload(KEY, '', 'question', '没有的格式.pptx', b'PK\x03\x04')
    check('读不了的文件：说为什么，不建空的草稿', not r['ok'] and '截图' in r['error'] and not desk.store.all('d-'))
    r = desk.upload(KEY, '', 'question', '第一张.png', PNG)
    did = r['id']
    check('放进来一张图：建一份草稿', r['ok'] and did.startswith('d-') and r['pages'] == 1)
    for n in (2, 3):
        desk.upload(KEY, did, 'question', '第%d张.png' % n, PNG)
    check('再放两张：加在同一份里', len(get(did)['pages']) == 3)
    check('一次最多 40 张', not [desk.upload(KEY, did, 'question', 'x.png', PNG) for _ in range(38)][-1]['ok'] and len(get(did)['pages']) == 40)
    for p in get(did)['pages'][3:]:
        desk.drop_page(did, p['f'])
    check('拿掉几张：只剩三张，文件也删了', len(get(did)['pages']) == 3 and len([f for f in os.listdir(os.path.join(ROOT, '题目', did)) if f.endswith('.jpg')]) == 3)
    desk.find(did)
    check('认题：认出 5 道，等老师选', done(did, 'find') and get(did)['state'] == 'choose' and len(get(did)['found']) == 5, get(did)['state'])
    check('草稿里记着是哪场考试', '期中' in get(did)['exam'])
    r = desk.pick(did, [1, 3, 99, 'x'])
    q17, q19 = r['ids']
    check('选了 17、19：建两道题，图从原图上裁下来', r['ok'] and [get(q)['no'] for q in r['ids']] == ['17', '19'] and get(q17)['pages'][0]['src'] == get(did)['pages'][1]['f'] and get(q17)['full'] == 12)
    check('裁的范围比 AI 框的宽一点', get(q17)['pages'][0]['rect'][1] < 0.095 and get(q17)['pages'][0]['rect'][3] > 0.47, get(q17)['pages'][0]['rect'])
    check('题目的文字请 AI 抄好了', done(q17, 'text') and done(q19, 'text') and '盛泽镇' in get(q17)['text'] and '观念更新' in get(q19)['text'] or '观念' in get(q19)['text'])
    check('选过的题在列表里标出来', [f['made'] for f in desk.full(get(did))['found']][1] == q17)
    r = desk.recrop(q17, 0, get(did)['pages'][1]['f'], [0.1, 0.1, 0.9, 0.5])
    check('老师调了题目图的范围：重新裁', r['ok'] and get(q17)['pages'][0]['rect'] == [0.1, 0.1, 0.9, 0.5])
    check('范围不对的不收', not desk.recrop(q17, 0, get(did)['pages'][1]['f'], [0.5, 0.5, 0.5, 0.6])['ok'] and not desk.recrop(q17, 5, 'x.jpg', [0, 0, 1, 1])['ok'] and not desk.recrop(q17, 0, '../../x.jpg', [0, 0, 1, 1])['ok'])
    ai.delays['find'] = 2
    r = desk.paste_text(KEY, '', 'question', '21．（10 分）简述辛亥革命的历史意义。')
    d2 = r['id']
    desk.find(d2)
    time.sleep(0.1)
    desk.stop(d2)
    time.sleep(2.2)
    check('点停止：AI 后来写完了也不算', get(d2)['state'] == 'new' and not get(d2)['found'], get(d2)['state'])
    ai.delays.clear()
    desk.find(d2)
    done(d2, 'find')
    q21 = until(lambda: [q for q in desk.store.all('q-', KEY) if q['no'] == '21'])
    check('粘贴的文字：只有一道题，直接建好，不用再选', q21 and q21[0]['full'] == 10 and '辛亥革命' in q21[0]['text'] and get(d2)['state'] == 'done', get(d2))
    q21 = q21[0]['id']
    ai.say('find', {'exam': '', 'questions': [], 'note': '这是一张成绩单'})
    r = desk.upload(KEY, '', 'question', 'x.png', PNG)
    desk.find(r['id'])
    done(r['id'], 'find')
    check('里面没有题：告诉老师是什么', get(r['id'])['state'] == 'none' and '成绩单' in get(r['id'])['note'])
    ai.next['find'] = [401]
    desk.find(r['id'])
    j = done(r['id'], 'find')
    check('Key 不能用：写明原因', j.state == 'failed' and 'Key' in j.error, (j.state, j.error))
    desk.remove(r['id'])
    check('草稿删掉：文件夹也没了', not os.path.exists(os.path.join(ROOT, '题目', r['id'])))

    # ======================= 放答案 =======================
    check('没放答案就整理：说还没放', not desk.table(q17)['ok'])
    check('没有给分表：还不能开始', any(p[0] == 'rows' for p in questions.problems(get(q17))))
    desk.upload(KEY, q17, 'answer', '答案.png', PNG)
    desk.table(q17)
    check('放了答案：整理成给分表，合计和满分一致', done(q17, 'table').state == 'done' and questions.problems(get(q17)) == [] and len(get(q17)['rows']) == 2 and get(q17)['answer']['by'] == 'teacher', questions.problems(get(q17)))
    check('同一张试卷上的 19 题：同一份答案，一起整理了', until(lambda: get(q19)['levels']) and get(q19)['answer']['pages'] and get(q19)['kind'] == 'levels')
    done(q19, 'table')
    v = get(q17)['ver']
    r = desk.patch(q17, {'rows': get(q17)['rows'], 'exam': '期中考试'})
    check('存字段：返回新的 rev，标准没变版本不变', r['ok'] and r['ver'] == v and r['rev'] == get(q17)['rev'])
    desk.table(q17, 'blanks', False)
    done(q17, 'table')
    check('换批法：按填空重新整理', get(q17)['kind'] == 'blanks' and get(q17)['ver'] > v)
    desk.table(q17, 'points', False)
    done(q17, 'table')
    desk.table(q21, '', True)
    done(q21, 'table')
    check('没有答案：AI 拟一份，标着要核对', get(q21)['answer']['by'] == 'ai' and any(r['unsure'] for r in get(q21)['rows']) and get(q21)['told'])
    ai.next['table'] = ['看不懂'] * 4
    desk.table(q21, '', True)
    j = done(q21, 'table')
    check('整理失败：原来的表还在', j.state == 'failed' and get(q21)['rows'], j.state)
    desk.ok_error(q21, 'table')
    check('错误提示点掉', 'table' not in desk.jobs.info(q21))
    ai.next.clear()
    old = get(q17)['answer']['pages'][0]['f']
    desk.drop_answer(q17)
    check('换答案：旧的图删掉，表留着', get(q17)['answer']['pages'] == [] and get(q17)['rows'] and desk.store.path(q17, old) is None)
    desk.paste_text(KEY, q17, 'answer', '(1) 民营，4 分')
    check('打字放答案', get(q17)['answer']['text'] == '(1) 民营，4 分' and get(q17)['answer']['by'] == 'typed')
    desk.table(q17)
    done(q17, 'table')
    check('…交给 AI 的是老师打的字', '(1) 民营，4 分' in [h[1] for h in ai.hits if h[0] == 'table'][-1])

    # ======================= 界面来取 =======================
    v = desk.view(KEY, q17)
    check('界面来取：题目、草稿、正看着的这道', v['ok'] and {q['id'] for q in v['questions']} == {q17, q19, q21} and v['it']['id'] == q17 and not v['drafts'], [q['id'] for q in v['questions']])
    check('题目按题号排', [q['no'] for q in v['questions']][:2] == ['17', '19'], [q['no'] for q in v['questions']])
    check('没变就回 same', desk.view(KEY, q17, v['sig']).get('same') is True)
    desk.patch(q17, {'exam': '期中'})
    check('变了就给新的', not desk.view(KEY, q17, v['sig']).get('same'))
    check('别的网站的题看不到', desk.view('haoyuejuan', q17)['it'] is None and desk.view('haoyuejuan')['questions'] == [])
    check('没有这个网站', desk.view('nosite')['ok'] and desk.view('nosite')['questions'] == [])
    check('乱传字段不会出错', desk.patch(q17, 'x')['ok'] and not desk.patch('q-no', {})['ok'])

    # ======================= 网站服务 =======================
    site = dict(sites.BY_KEY[KEY], port=0)
    svc = siteserver.SiteService(sites.BY_KEY[KEY], desk, lambda t: LOGS.append((KEY, t)), PANEL)
    svc.site = dict(site, port=18971)
    srv = svc.start()
    threading.Thread(target=srv.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()
    base = 'http://127.0.0.1:18971'

    def http(path, data=None, origin='https://www.zhixue.com', raw=None):
        req = urllib.request.Request(base + path, data=raw if raw is not None else json.dumps(data).encode() if data is not None else None, headers=dict({'Content-Type': 'application/json'}, **({'Origin': origin} if origin else {})))
        try:
            with LOCAL.open(req, timeout=20) as r:
                b = r.read()
                return r.status, (json.loads(b) if r.headers['Content-Type'].startswith('application/json') else b.decode()), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, None, dict(e.headers)
    op = lambda o, **kw: http('/log', dict(kw, op=o))[1]  # noqa: E731
    st, d, h = http('/ping')
    check('/ping：在、有版本号', st == 200 and d['ok'] and len(d['ver']) == 8 and 'logCount' in d)
    st, js, _ = http('/grader.js')
    check('/grader.js：面板的脚本，带着网站的信息、版本对得上', st == 200 and js.startswith('window.__yjSite = ') and d['ver'] in js and '__yjPanel' in js and '智学网' in js)
    check('面板脚本里没有接口地址、Key', CONF[0] not in js and 'sk-' not in js)
    for o, want in (('https://www.zhixue.com', 200), ('https://zhixue.com', 200), (None, 200), ('chrome-extension://abc', 200), ('https://evil.com', 403), ('http://www.zhixue.com', 403), ('https://zhixue.com.evil.com', 403), ('https://evilzhixue.com', 403), ('null', 403)):
        check('来源 %s → %d' % (o, want), http('/ping', origin=o)[0] == want and http('/log', {'op': 'page'}, origin=o)[0] == want)
    check('别的来源：连跨域的许可也不给', 'Access-Control-Allow-Origin' not in http('/ping', origin='https://evil.com')[2])
    check('自己的页面：给跨域许可', http('/ping')[2].get('Access-Control-Allow-Origin') == 'https://www.zhixue.com')
    check('不认识的路径 404；不是 JSON 400；不认识的 op', http('/x')[0] == 404 and http('/log', raw=b'{')[0] == 400 and http('/log', [1])[0] == 400 and not op('hack')['ok'])
    r = op('page', block='17', full=12)
    check('面板问用哪道题：题号对得上的', r['ok'] and r['q']['id'] == q17 and r['ai'] is True, r['q'] and r['q']['id'])
    check('…列出能选的题，没准备好的写明原因', {c['id'] for c in r['choices']} == {q17, q19, q21})
    check('面板连上来了：软件知道', time.time() - svc.seen < 2 and svc.page == {'block': '17', 'full': 12})
    check('满分对不上：写明', '15' in (op('page', block='17', full=15)['q'] or {'why': '15'})['why'])
    check('选定：以后这个题块就用它', op('use', qid=q17, block='17', full=12)['ok'] and get(q17)['bind'] == ['17'] and desk.active[KEY] == q17)
    check('…换一道：原来那道的绑定去掉', op('use', qid=q19, block='17', full=12)['ok'] and get(q17)['bind'] == [] and get(q19)['bind'] == ['17'])
    op('use', qid=q17, block='17', full=12)
    # 题块的名字每场考试都一样：新放的、题号对得上的题优先
    def make(no, created, **kw):
        q = desk.new_question(KEY)['id']
        desk.patch(q, {'no': no, 'full': 12, 'kind': 'points', 'text': '题', 'rows': [{'what': '甲', 'score': 12}]})
        desk.store.edit(q, lambda o: o.update(created=created, **kw))
        return q
    pick = lambda block, full=12: (op('page', block=block, full=full)['q'] or {}).get('id')  # noqa: E731
    old30, act0 = make('30～32', '2026-09-20 08:00:00', used='2026-09-24 10:00:00', bind=['30~32']), desk.active[KEY]
    check('选题：以前绑定过的题块', pick('30~32') == old30)
    check('选题：隔了多少天没用、上次哪天用的，告诉面板', (lambda q: q['idle'] > 3 and q['last'] == '9 月 24 日')(op('page', block='30~32', full=12)['q']))
    new30 = make('30～32', '2026-11-30 08:00:00')
    check('选题：新放了一道题号一样的（新的一场考试）：用新的，不用上一场的', pick('30~32') == new30)
    desk.patch(new30, {'rows': []})
    check('选题：…新的那道还没准备好，先不用', pick('30~32') == old30)
    desk.patch(new30, {'rows': [{'what': '甲', 'score': 12}]})
    desk.active[KEY] = old30
    check('选题：…软件里还停在上一场的那道，也用新的', pick('30~32') == new30)
    op('use', qid=new30, block='30~32', full=12)
    check('选题：选定以后就是它，上一场的那道不再占着这个题块', pick('30~32') == new30 and get(old30)['bind'] == [] and get(new30)['bind'] == ['30~32'])
    n33 = make('33', '2026-11-30 08:01:00')
    desk.active[KEY] = n33
    check('选题：软件里选的是 33 题，网页上是 34 题：不拿 33 题去批', pick('34') is None)
    check('选题：…网页上是 33 题：就用它', pick('33') == n33 and pick('第33题') == n33)
    check('选题：…满分对不上的不自动选', pick('33', 5) is None)
    check('选题：网页上看不出题号，用软件里选的那道', pick('') == n33 and pick('主观题') == n33)
    essay = make('作文', '2026-11-30 08:02:00')
    desk.active[KEY] = essay
    check('选题：软件里的题没有题号（作文），也能对上', pick('23写作') == essay)
    op('use', qid=essay, block='23写作', full=12)
    check('选题：绑定过的题，到了别的题块就不用它', pick('40') is None)
    for q in (old30, new30, n33, essay):
        desk.remove(q)
    desk.active[KEY] = act0
    check('别的网站的题不能用', not op('use', qid='q-nope', block='17')['ok'])

    # ---- 批 ----
    ai.hits.clear()
    img = lambda n: fake_ai.data_url(fake_ai.paper_image('第 %d 份' % n))  # noqa: E731
    ai.delays['points'] = 1.0
    t = time.time()
    r = op('grade', qid=q17, paper='p1', images=[img(1)], wait=0)
    check('批一份：先回“正在批”', r['state'] == 'working' and time.time() - t < 0.8, r)
    r2 = op('grade', qid=q17, paper='p1', images=[], wait=10)
    check('再来问：等批好了给结果', r2['state'] == 'done' and r2['result']['score'] is not None, r2)
    check('同一份再来一次：不重复请 AI', op('grade', qid=q17, paper='p1', images=[img(1)], wait=5)['state'] == 'done' and ai.count('points') == 1)
    ths = [threading.Thread(target=lambda: op('grade', qid=q17, paper='p2', images=[img(2)], wait=10)) for _ in range(5)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    check('同一份同时来五次：也只批一次', ai.count('points') == 2, ai.count('points'))
    check('again：老师要求重批', op('grade', qid=q17, paper='p1', images=[img(1)], wait=10, again=True)['state'] == 'done' and ai.count('points') == 3)
    t = time.time()
    for n in range(10, 16):
        op('grade', qid=q17, paper='p%d' % n, images=[img(n)], wait=0)
    until(lambda: ai.count('points') == 9 and all(j.state != 'working' for j in svc.jobs.values()), 10)
    check('一下子来六份：同时最多批三份', 1.7 < time.time() - t < 4.5, time.time() - t)
    ai.delays.clear()
    check('没有答题图：说没收到', op('grade', qid=q17, paper='new', images=[], wait=0)['kind'] == 'lost')
    check('题目没了：说清楚', op('grade', qid='q-none', paper='x', images=[img(1)])['kind'] == 'q')
    desk.patch(q21, {'full': 99})
    check('题目没准备好：不批', op('grade', qid=q21, paper='x', images=[img(1)])['kind'] == 'q' and '对不上' in op('grade', qid=q21, paper='x', images=[img(1)])['error'])
    desk.patch(q21, {'full': 10})
    check('不替别的网站下载图', '不替' in op('grade', qid=q17, paper='e1', images=['https://evil.com/a.png'], wait=5)['error'])
    check('本机地址也不下载', '不替' in op('grade', qid=q17, paper='e2', images=['http://127.0.0.1:8760/x'], wait=5)['error'] and '不替' in op('grade', qid=q17, paper='e3', images=['https://aliyuncs.com.evil.com/x'], wait=5)['error'])
    check('认不得的地址', '认不得' in op('grade', qid=q17, paper='e4', images=['file:///c:/x.png'], wait=5)['error'])
    n0 = ai.count('points')
    desk.patch(q17, {'extra': '改过规则'})
    op('grade', qid=q17, paper='p1', images=[img(1)], wait=10)
    check('规则改了：再批的是新规则', ai.count('points') == n0 + 1 and '改过规则' in ai.hits[-1][1])
    ai.delays['points'] = 1.5
    op('grade', qid=q17, paper='c1', images=[img(21)], wait=0)
    time.sleep(0.2)
    op('cancel', qid=q17, paper='c1')
    r = op('grade', qid=q17, paper='c1', images=[], wait=10)
    check('暂停：这一份作废', r['state'] == 'failed' and r['kind'] == 'stop', r)
    ai.delays.clear()
    check('…接着批：重新来', op('grade', qid=q17, paper='c1', images=[img(21)], wait=10)['state'] == 'done')
    ai.delays['points'] = 1.5
    n0 = ai.count('points')
    op('grade', qid=q17, paper='c2', images=[img(22)], wait=0)
    time.sleep(0.2)
    op('cancel', qid=q17, paper='c2')
    r = op('grade', qid=q17, paper='c2', images=[img(22)], wait=10)
    check('暂停以后马上又要：AI 还没写完的那次接着用', r['state'] == 'done' and ai.count('points') == n0 + 1, (r, ai.count('points') - n0))
    ai.delays.clear()
    n0 = ai.count('points')
    check('提前批：先把后面两份批上', op('ahead', qid=q17, papers=[[img(31)], [img(32)]])['n'] == 2)
    until(lambda: all(j.state != 'working' for j in svc.jobs.values()))
    r = op('grade', qid=q17, paper='s31', images=[img(31)], wait=10)
    check('…轮到它：直接拿结果', r['state'] == 'done' and ai.count('points') == n0 + 2, ai.count('points') - n0)
    op('save', qid=q17, paper='s31', code='A31', progress='31/400', mode='semi')
    check('…记日志记的是它自己', desk.records(KEY).get(q17 + '|s31')['aiScore'] == r['result']['score'])
    check('提前批的参数乱传：不出错', op('ahead', qid=q17, papers='x')['ok'] and not op('ahead', qid='no', papers=[])['ok'])
    # 带签名的网址：签名换了还是同一张
    k1 = svc.image_key('https://a.aliyuncs.com/x/1.png?Expires=1&Signature=a')
    check('图的身份：签名、过期时间不算，裁剪参数算', k1 == svc.image_key('https://a.aliyuncs.com/x/1.png?Expires=2&Signature=b') and k1 != svc.image_key('https://a.aliyuncs.com/x/1.png?x-oss-process=image/crop,x_1'))

    # ---- 记日志 ----
    log = desk.records(KEY)
    for n, (ai_s, fin) in enumerate([([4, 8], 12), ([4, 6], 4), ([2, 4], 6), ([4, 4], 2)], 1):
        ai.grades = [ai_s]
        op('grade', qid=q17, paper='k%d' % n, images=[img(40 + n)], wait=10)
        op('save', qid=q17, paper='k%d' % n, code='K%d' % n, imageId='i%d' % n, progress='%d/400' % n, mode='auto' if n == 1 else 'semi')
        op('final', qid=q17, paper='k%d' % n, score=fin)
    e = log.get(q17 + '|k2')
    check('日志：是哪道题、AI 给几分、交了几分、答题图、逐行的分', e['q']['label'] == '17 题' and e['aiScore'] == 10 and e['finalScore'] == 4 and len(e['imageFiles']) == 1 and len(e['rows']) == 2 and e['text'] and e['mode'] == '半自动' and e['qver'] == get(q17)['ver'], e)
    check('日志：第几份接着数', [log.get(q17 + '|k%d' % n)['n'] for n in (1, 2, 3, 4)] == [2, 3, 4, 5], [log.get(q17 + '|k%d' % n)['n'] for n in (1, 2, 3, 4)])
    check('答题图真的存下来了', os.path.getsize(os.path.join(ROOT, '智学网', *e['imageFiles'][0].split('/'))) > 1000)
    check('软件里数得清：批了几份、一样的、改过的', desk.counts(q17)['graded'] == 5 and desk.counts(q17)['same'] == 2 and desk.counts(q17)['changed'] == 2 and desk.counts(q17)['wait'] == 1, desk.counts(q17))
    op('save', qid=q17, paper='k2', mode='semi')
    check('同一份再存一次：不重复、不重存图、提交分不丢', len(log.of(q17)) == 5 and log.get(q17 + '|k2')['finalScore'] == 4 and len(os.listdir(os.path.join(ROOT, '智学网', 'zhixue_images'))) == 5)
    r = op('final', qid=q17, paper='later1', score=7)
    check('AI 还没批完老师就交了：先不记', r.get('later') and log.get(q17 + '|later1') is None)
    ai.grades = [[4, 4]]
    op('grade', qid=q17, paper='later1', images=[img(51)], wait=10)
    op('save', qid=q17, paper='later1', mode='semi', final=7)
    check('…批完存的时候带上', log.get(q17 + '|later1')['finalScore'] == 7 and log.get(q17 + '|later1')['aiScore'] == 8)
    r = op('look', qid=q17, paper='k2')
    check('这一份以前批过没有', r['known'] and r['ai'] == 10 and r['final'] == 4 and r['entry']['rows'] and r['entry']['kind'] == 'points')
    check('…没批过的', op('look', qid=q17, paper='never') == {'ok': True, 'known': False, 'ai': None, 'final': None})
    check('分数不是数：不记', not op('final', qid=q17, paper='k2', score='abc')['ok'] and log.get(q17 + '|k2')['finalScore'] == 4)
    at = log.get(q17 + '|k2')['finalAt']
    op('final', qid=q17, paper='k2', score=5)
    check('回评改分：记下新的分，不挪它在提交先后里的位置', log.get(q17 + '|k2')['finalScore'] == 5 and log.get(q17 + '|k2')['finalAt'] == at)
    op('final', qid=q17, paper='k2', score=4)
    log2 = deskmod.reclog.SiteLog(os.path.join(ROOT, '智学网'), 'zhixue_log.jsonl', 'zhixue_images')
    check('关了软件再开：日志都在，合并得对', log2.get(q17 + '|k2')['finalScore'] == 4 and log2.count() == log.count() and log2.next_no(q17) == 7, (log2.count(), log.count()))
    with open(log.path, 'ab') as f:
        f.write('{"id": "半个'.encode('utf-8')[:-2] + b'\n')
    check('日志里有半行坏的（断电）：只丢那一行', deskmod.reclog.SiteLog(os.path.join(ROOT, '智学网'), 'zhixue_log.jsonl', 'zhixue_images').count() == log.count())
    op('save', qid=q17, paper='rv', mode='auto', review='')
    check('没批成就存：AI 分是空的，不瞎编', log.get(q17 + '|rv')['aiScore'] is None)

    # ======================= 看过几份以后 =======================
    ch = desk.changed_list(get(q17))
    check('老师改过分的：列出来，新的在前', [x['n'] for x in ch] == [6, 5, 3] and ch[-1]['ai'] == 10 and ch[-1]['final'] == 4, [(x['n'], x['ai'], x['final']) for x in ch])
    k2, k4 = q17 + '|k2', q17 + '|k4'
    desk.note(q17, k2, '第 (2) 问太笼统')
    rev = get(q17)['rev']
    check('写一句原因：存下来，界面不用重画', get(q17)['notes'][k2] == '第 (2) 问太笼统' and get(q17)['rev'] == rev)
    check('没勾就归纳：提醒', not desk.suggest(q17, [])['ok'] and not desk.suggest(q17, ['不是这道题的'])['ok'])
    desk.suggest(q17, [k2, k4])
    done(q17, 'rules')
    sg = get(q17)['suggest']
    check('归纳：给出几条规则，说明从哪几份来的', sg and len(sg['items']) == 3 and sorted(sg['n']) == [3, 5], sg)
    check('…老师写的原因告诉了 AI', '第 (2) 问太笼统' in [h[1] for h in ai.hits if h[0] == 'rules'][-1])
    v = get(q17)['ver']
    r = desk.apply(q17, [{'row': sg['items'][1]['row'], 'text': '只写“经济发展”不给分（老师改过字）'}, {'row': '', 'text': sg['items'][2]['text']}, {'row': '', 'text': '  '}])
    q = get(q17)
    check('加进规则：属于某一行的补在那一行后面，别的单列', r['n'] == 2 and '老师改过字' in q['rows'][1]['note'] and q['rows'][1]['fresh'] and len(q['rules']) == 1 and q['ver'] == v + 1 and q['suggest'] is None, q['rules'])
    check('归纳过的不再列出来', [x['n'] for x in desk.changed_list(q)] == [6])
    check('问要不要试一下', q['retry']['state'] == 'ask' and sorted(q['retry']['ids']) == sorted([k2, k4]))
    ai.grades = [[2, 2], [4, 4]]
    n0 = ai.count('points')
    desk.retry(q17)
    done(q17, 'retry')
    rt = get(q17)['retry']
    check('试新规则：只批这两份，按第几份的先后', rt['state'] == 'done' and [(x['n'], x['new']) for x in rt['items']] == [(3, 4), (5, 8)] and ai.count('points') == n0 + 2, rt)
    check('…不改日志里的分', log.get(k2)['aiScore'] == 10 and log.get(k2)['finalScore'] == 4)
    desk.again(q17)
    check('还差的再归纳一次：只有没对上的那份回到列表', [x['id'] for x in desk.changed_list(get(q17))][-1] == k4 and k2 not in [x['id'] for x in desk.changed_list(get(q17))] and get(q17)['retry'] is None)
    desk.dismiss_all(q17, [x['id'] for x in desk.changed_list(get(q17))] + ['乱的', 3])
    check('这几份不用管：不再列出来', desk.changed_list(get(q17)) == [])
    op('final', qid=q17, paper='k4', score=3)
    check('…后来又改了分：重新列出来', [x['id'] for x in desk.changed_list(get(q17))] == [k4])
    ai.say('rules', {'rules': []})
    desk.suggest(q17, [k4])
    done(q17, 'rules')
    check('AI 没看出规律：说没看出来', get(q17)['suggest']['items'] == [])
    desk.dismiss(q17)
    check('不用：那几份也不再提', get(q17)['suggest'] is None and desk.changed_list(get(q17)) == [])
    r = desk.paper(q17, k2)
    check('点开一份看：分数、逐行、作答', r['ok'] and r['ai'] == 10 and r['final'] == 4 and r['rows'] and r['images'] == 1 and not desk.paper(q19, k2)['ok'] and not desk.paper(q17, 'x')['ok'])

    # ======================= 清理、删除 =======================
    desk.note(q17, k2, '备注')
    with open(log.path, 'w', encoding='utf-8') as f:
        f.write(json.dumps(dict(log.get(q17 + '|k3')), ensure_ascii=False) + '\n')
    desk.forget_papers(KEY)
    check('阅卷记录清理了：题目里记着的那些卷子的东西也去掉', list(get(q17)['notes']) == [] and list(get(q17)['dealt']) == [] and desk.counts(q17)['graded'] == 1, (get(q17)['notes'], get(q17)['dealt']))
    desk.remove(q19)
    check('删一道题：草稿还留着（另一道还要用）', get(q19) is None and get(did) is not None and os.path.exists(os.path.join(ROOT, '题目', did)))
    desk.remove(q17)
    check('都删了：草稿也删，不再是正在用的', get(did) is None and desk.active.get(KEY) != q17)
    check('删了的题：日志还在', log.get('x') is None and desk.records(KEY).count() == 1)
    check('题目文件夹里只剩还在用的', sorted(x for x in os.listdir(os.path.join(ROOT, '题目'))) == sorted([q21, d2]), os.listdir(os.path.join(ROOT, '题目')))
    d3 = deskmod.Desk(ROOT, lambda: tuple(CONF), lambda *a: None, lambda *a: None)
    check('关了再开：题目都在', [q['id'] for q in d3.store.all('q-', KEY)] == [q21])
    check('运行记录里没有 Key', not any('sk-test' in t for _, t in LOGS), [t for _, t in LOGS if 'sk-test' in t][:2])
    srv.shutdown()
    srv.server_close()
finally:
    ai.stop()
    shutil.rmtree(ROOT, ignore_errors=True)

print('\n%s' % ('全部通过' if not bad else '有 %d 项没通过' % bad))
sys.exit(1 if bad else 0)
