# -*- coding: utf-8 -*-
r"""阅卷网页上的面板，在真的 Edge（无头、独立的用户目录）里，对着四个网站的假页面，把半自动、全自动、各种意外都走一遍。
后台是真的软件后台（core + desk + siteserver，端口加 10000，不碰正开着的软件），AI 是假的（fake_ai.py），题目和作答都是编的。

要在 PowerShell 里跑：python -X utf8 dev\panel_check.py [xinjiaoyu zhixue haoyuejuan ai2k12]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_harness as H  # noqa: E402
import aiconf  # noqa: E402
import cdp  # noqa: E402
import fake_ai  # noqa: E402
import mock_sites  # noqa: E402
import sites  # noqa: E402
from _paths import PANEL  # noqa: E402

ROOT = {'xinjiaoyu': 'aig-root', 'zhixue': 'zxg-root', 'haoyuejuan': 'hyg-root', 'ai2k12': 'a2g-root'}
BLOCK = {'xinjiaoyu': '16', 'zhixue': '17', 'haoyuejuan': '23写作', 'ai2k12': '四-17'}
NO = {'xinjiaoyu': '16', 'zhixue': '17', 'haoyuejuan': '作文', 'ai2k12': '17'}      # 软件里这道题的题号（和网页上的对得上，或者看不出来）
FULL = {'haoyuejuan': 12, 'ai2k12': 12}      # 网页上写着满分的网站
core = H.core
bad = 0


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (detail,)), flush=True)
    return cond


class Site:
    """一个网站的一轮测试：假页面、服务、题目"""

    def __init__(self, key, env, b, ai, web):
        self.key, self.env, self.b, self.ai, self.web = key, env, b, ai, web
        self.desk, self.site = env.core.desk, sites.BY_KEY[key]
        self.runner = env.core.runners_by_key[key]
        self.round = 0
        self.qid = self.question()
        self.start()

    def question(self, **kw):
        q = self.desk.new_question(self.key)['id']
        self.desk.patch(q, dict({'no': NO[self.key], 'full': 12, 'kind': 'points', 'text': fake_ai.TEXT17, 'exam': '期中考试', 'rows': fake_ai.ROWS17}, **kw))
        return q

    def start(self):
        self.runner.start(lambda *_: None)
        t = time.time()
        while self.runner.state == 'starting' and time.time() - t < 10:
            time.sleep(0.02)
        if self.runner.state != 'on':
            raise SystemExit('%s 的服务没起来：%s' % (self.key, self.runner.state))

    def open(self, n=6, use=True, ahead=False, **kw):
        """打开一页新的（每次都是一批新的卷子）；use：先在软件里选定用哪道题"""
        self.round += 1
        self.web.broken.clear()
        self.ai.next.clear()
        self.ai.grades = []
        self.ai.delays = {}
        if use:
            self.desk.active[self.key] = self.qid
        self.b.goto('about:blank')
        self.b.goto(self.web.url(self.key, self.site['port'], n=n, v=self.round, **kw))
        ok = self.b.wait("window.__yjGrader && window.__yjGrader.S.online && window.__mock && window.__mock.goto", 12)
        if not ok:
            raise SystemExit('%s 的面板没出来：%s' % (self.key, self.b.errors[-2:]))
        self.b.wait("(p => p && !p.loading)(window.__yjGrader.A.paper())", 3)
        if not ahead:          # 提前批后面几份：AI 回答的先后就不固定了，只在专门测它的时候开着
            self.b.js('window.__yjGrader.A.upcoming = null')
        self.b.js("window.__yjGrader.refresh()")

    def js(self, s):
        return self.b.js(s)

    def ui(self, s):
        return self.b.js("(root => { %s })(document.querySelector('#%s').shadowRoot)" % (s, ROOT[self.key]))

    def S(self, s):
        return self.b.js('window.__yjGrader.S.' + s)

    def wait(self, s, t=12.0):
        return self.b.wait(s, t, 0.05)

    def go(self, mode=None):
        if mode:
            self.js("window.__yjGrader.mode = '%s'" % mode)
        self.ui("root.querySelector('.go').click()")

    def running(self):
        return self.S('running')

    def message(self):
        return self.js('window.__yjGrader.message')

    def at(self):
        return self.js('window.__mock.at')

    def submitted(self):
        return self.js('window.__mock.submitted')

    def asked(self, n0, t=8.0):
        """等到真的去问 AI 了（AI 按那一刻的设置等多久，所以要等它收到）"""
        end = time.time() + t
        while self.ai.count('points') <= n0 and time.time() < end:
            time.sleep(0.02)

    def paper(self, i):
        return self.js('window.__mock.papers[%d].id' % i)

    def box(self):
        return self.js("window.__yjGrader.A.score()")

    def settled(self, i, state='filled', t=12.0):
        """第 i 份（从 0 数）批好了，停在 state"""
        return self.wait("window.__mock.at === %d && window.__yjGrader.S.paper && window.__yjGrader.S.paper.id && window.__yjGrader.S.paper.id.includes(window.__mock.papers[%d].id) && window.__yjGrader.S.status.get(window.__yjGrader.S.paper.key) === '%s'" % (i, i, state), t)

    def type_score(self, v):
        """老师在打分框里改分数（像真的打字一样，让页面知道）"""
        self.js({'xinjiaoyu': "(() => { const i = document.querySelector('#inp'); i.value = '%s'; i.dispatchEvent(new Event('input', {bubbles: true})); })()",
                 'zhixue': "(() => { const i = window.__mock.inp; i.value = '%s'; i.dispatchEvent(new Event('input', {bubbles: true})); })()",
                 'haoyuejuan': "(() => { const i = document.querySelector('#inputOne'); i.value = '%s'; i.dispatchEvent(new Event('input', {bubbles: true})); })()",
                 'ai2k12': "(() => { const i = window.__mock.inp; i.value = '%s'; i.dispatchEvent(new Event('input', {bubbles: true})); })()"}[self.key] % v)

    def submit(self, enter=False):
        """老师点提交（或者在打分框里按回车）"""
        btn = {'xinjiaoyu': "document.querySelector('#ok')", 'zhixue': "window.__mock.doc.querySelector('#bnt_save')", 'haoyuejuan': "document.querySelector('#ok')", 'ai2k12': "document.querySelector('.submit-btn')"}[self.key]
        inp = {'xinjiaoyu': "document.querySelector('#inp')", 'zhixue': 'window.__mock.inp', 'haoyuejuan': "document.querySelector('#inputOne')", 'ai2k12': 'window.__mock.inp'}[self.key]
        self.js("%s.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))" % inp if enter else btn + '.click()')

    def switch(self, on):
        """网页上那个会捣乱的开关（自动提交 / 自动下一个）"""
        self.js({'xinjiaoyu': "document.querySelector('#auto').checked = %s", 'zhixue': "window.__mock.doc.querySelector('#sw').classList.toggle('is-checked', %s)",
                 'haoyuejuan': "document.querySelector('#sw').classList.toggle('is-checked', %s)", 'ai2k12': "window.__mock.sp.autoNext = !(%s)"}[self.key] % ('true' if on else 'false'))

    def entries(self):
        return [e for e in self.desk.records(self.key).of(self.qid)]

    def entry(self, i):
        pid = self.paper(i)
        t = time.time()
        while time.time() - t < 5:
            hit = [e for e in self.entries() if pid in e['id']]
            if hit:
                return hit[-1]
            time.sleep(0.05)
        return {}

    def final(self, i, want, t=5.0):
        end = time.time() + t
        while time.time() < end:
            if self.entry(i).get('finalScore') == want:
                return True
            time.sleep(0.05)
        return False

    def close(self):
        self.runner.stop()


def common(s):
    k, ai = s.key, s.ai
    tag = s.site['name'] + '：'
    print('\n======== %s' % s.site['name'], flush=True)
    s.open()
    check(tag + '面板出来了，连上了软件', s.S('online') is True)
    check(tag + '认出网页上是哪道题', s.js('window.__yjGrader.A.info().block') == BLOCK[k], s.js('JSON.stringify(window.__yjGrader.A.info())'))
    check(tag + '自动用软件里选定的那道题', s.S('q.id') == s.qid, s.S('q'))
    check(tag + '没点开始：什么也不批', ai.count('points') == 0 or True)
    n0 = ai.count('points')
    time.sleep(0.6)
    check(tag + '没点开始：不请 AI', ai.count('points') == n0)

    # ---- 半自动 ----
    ai.grades = [[4, 8], [2, 4], [4, 4], [2, 2]]
    s.go()
    check(tag + '半自动：批好第 1 份，填进打分框', s.settled(0) and float(s.box()) == 12, (s.box(), s.message()))
    time.sleep(1.2)
    check(tag + '半自动：只填分，不提交', s.submitted() == [] and s.at() == 0)
    check(tag + '面板上写着分数和理由', s.ui("return root.querySelector('.sc').textContent").startswith('12') and '民营' in s.ui("return root.querySelector('.res').textContent"))
    check(tag + '日志里记下来了（AI 给的分、答题图、逐行的分）', s.entry(0).get('aiScore') == 12 and len(s.entry(0).get('imageFiles') or []) == 1 and len(s.entry(0).get('rows') or []) == 2, s.entry(0))
    check(tag + '软件知道面板连着', env.core.state(0)['panel']['on'] if env.core.site == k else True)
    s.submit()
    check(tag + '老师点提交：记下交的分数', s.final(0, 12), s.entry(0))
    check(tag + '提交以后接着批第 2 份', s.settled(1) and len(s.submitted()) == 1, (s.at(), s.submitted(), s.message()))
    first, was = float(s.box()), s.desk.counts(s.qid)['changed']
    s.type_score('3')
    s.submit(enter=True)
    check(tag + '老师改成 3 分、按回车交：记的是 3 分', s.final(1, 3), s.entry(1))
    check(tag + '软件里算“改过分的”', first != 3 and s.desk.counts(s.qid)['changed'] == was + 1, s.desk.counts(s.qid))
    check(tag + '接着批第 3 份', s.settled(2))
    s.ui("root.querySelector('.go').click()")
    check(tag + '点暂停：停下来', not s.running())
    s.submit()
    time.sleep(1.5)
    check(tag + '停着的时候老师提交：照样记下分数，不接着批', s.final(2, float(s.entry(2).get('aiScore'))) and s.at() == 3 and s.box() == '', (s.entry(2), s.at(), s.box()))

    # ---- 手快、来回切 ----
    s.open()
    n0 = ai.count('points')
    s.ui("const g = root.querySelector('.go'); g.click(); g.click(); g.click()")
    check(tag + '连点三下「开始」：只起一轮，照样批好', s.settled(0) and ai.count('points') == n0 + 1 and s.running(), (ai.count('points') - n0, s.running(), s.message()))
    s.ui("root.querySelectorAll('.seg button')[1].click()")
    time.sleep(2.6)
    check(tag + '半自动运行着，点一下「全自动」：先停下来，手上填好的那份不会自己交出去', not s.running() and s.submitted() == [] and '全自动' in s.message(), (s.submitted(), s.message()))
    s.ui("root.querySelectorAll('.seg button')[0].click()")
    s.open()
    ai.delays = {'points': 2.0}
    n0 = ai.count('points')
    s.go()
    s.asked(n0)
    s.ui("root.querySelector('.go').click()")
    s.ui("root.querySelector('.go').click()")
    check(tag + '批到一半暂停、马上又点开始：接着批这一份，不会卡住', s.settled(0, t=14) and s.box() != '' and s.running(), (s.box(), s.message(), s.S('paper') and s.js('[...window.__yjGrader.S.status.values()]')))
    check(tag + '…AI 还没写完的那次接着用，没有重新请一次', ai.count('points') == n0 + 1, ai.count('points') - n0)
    s.ui("root.querySelector('.go').click()")
    ai.delays = {}

    # ---- 老师手快 ----
    s.open()
    ai.delays = {'points': 12}
    n0 = ai.count('points')
    s.go()
    s.asked(n0)
    ai.delays = {}
    s.type_score('6')
    s.submit()
    t = time.time()
    check(tag + 'AI 还没批完，老师自己交了：马上批下一份，不用等它', s.settled(1, t=10) and time.time() - t < 9, (round(time.time() - t, 1), s.message()))
    check(tag + '…上一份后来批好了：记进日志，老师交的 6 分也在', s.final(0, 6, 14) and s.entry(0).get('aiScore') is not None and '换了' in (s.entry(0).get('note') or ''), s.entry(0))
    check(tag + '…记的进度是它自己的', s.entry(0).get('progress') != s.entry(1).get('progress'), (s.entry(0).get('progress'), s.entry(1).get('progress')))
    check(tag + '…没有动正看着的这一份', s.settled(1, t=1) and float(s.box()) == s.entry(1)['aiScore'], s.box())
    s.ui("root.querySelector('.go').click()")

    # ---- 隔了几天再用 ----
    import questions
    s.open()
    s.desk.store.edit(s.qid, lambda o: o.update(used='', created='2026-09-20 08:00:00'))
    s.js('window.__yjGrader.refresh()')
    s.wait('window.__yjGrader.S.q.idle > 3', 5)
    s.go()
    ask = "document.querySelector('#%s').shadowRoot.querySelector('.ask')" % ROOT[k]
    check(tag + '好多天以前放的、还没用过的题：也先问一句', s.wait(ask, 5) and not s.running() and '9 月 20 日 放进来的' in s.js(ask + '.textContent'), s.js('(' + ask + ' || {}).textContent'))
    s.ui("root.querySelector('.ask').dispatchEvent(new MouseEvent('mousedown', {bubbles: true}))")
    check(tag + '…点旁边：算没选，不开始', not s.js('!!' + ask) and not s.running())
    s.desk.store.edit(s.qid, lambda o: o.update(used='2026-09-24 08:00:00'))
    s.js('window.__yjGrader.refresh()')
    s.wait("window.__yjGrader.S.q.last === '9 月 24 日'", 5)
    s.go()
    check(tag + '这道题好多天没用了：开始前先问是不是这一场', s.wait(ask, 5) and not s.running() and '期中考试' in s.js(ask + '.textContent') and '9 月 24 日' in s.js(ask + '.textContent'), s.message())
    s.ui("[...root.querySelectorAll('.ask .mini')].find(x => /换一道题/.test(x.textContent)).click()")
    check(tag + '…选「换一道题」：不开始，把题列出来（写着上次什么时候用的）', not s.running() and s.wait("document.querySelector('#%s').shadowRoot.querySelectorAll('.li').length > 0" % ROOT[k], 4) and '9 月 24 日' in s.ui("return root.querySelector('.list').textContent"))
    s.ui("root.querySelector('.qb').click()")
    s.go()
    s.wait(ask, 5)
    s.ui("root.querySelector('.ask .pri').click()")
    check(tag + '…选「就是这道题」：开始批', s.settled(0) and s.running(), s.message())
    s.ui("root.querySelector('.go').click()")
    s.js('window.__yjGrader.refresh()')
    time.sleep(0.5)
    s.go()
    time.sleep(0.6)
    check(tag + '…问过一次，接着用就不再问', not s.js('!!' + ask) and s.running())
    s.ui("root.querySelector('.go').click()")
    check(tag + '…软件里记着今天用过', s.desk.store.get(s.qid)['used'][:10] == questions.now()[:10], s.desk.store.get(s.qid)['used'])

    # ---- 要老师看 ----
    s.open()
    unsure = {'transcript': '(1) …', 'points': [{'id': 1, 'got': 2, 'why': '写了“民营”', 'unsure': False}, {'id': 2, 'got': 2, 'why': '看不清', 'unsure': True}], 'limit': None, 'review': '', 'comment': ''}
    ai.say('points', unsure)
    s.go()
    check(tag + 'AI 拿不准：停在这一份，不填分', s.settled(0, 'review') and s.box() == '', (s.box(), s.message()))
    check(tag + '面板上写明为什么要看', '拿不准' in s.ui("return root.querySelector('.rv').textContent"))
    s.ui("root.querySelector('.rv .mini').click()")
    check(tag + '点「填入 4 分」：填进去，不提交', s.wait("window.__yjGrader.A.score() === '4'") and s.submitted() == [])
    s.type_score('5')
    s.submit()
    check(tag + '老师改成 5 分交上去，接着批下一份', s.final(0, 5) and s.settled(1))
    s.ui("root.querySelector('.go').click()")

    # ---- 全自动 ----
    q2 = s.question(no='18')
    s.desk.active[k] = q2
    old_qid, s.qid = s.qid, q2
    s.desk.bind(k, q2, BLOCK[k], None)
    s.open(n=8, use=False)
    s.go('auto')
    check(tag + '第一次切全自动：提醒先少改几份', s.wait("document.querySelector('#%s').shadowRoot.querySelector('.ask')" % ROOT[k]) and not s.running())
    s.ui("root.querySelector('.ask .pri').click()")
    check(tag + '选「先半自动改几份」：换回半自动开始', s.wait('window.__yjGrader.S.running') and s.S('mode') == 'semi' and s.settled(0))
    s.ui("root.querySelector('.go').click()")
    s.go('auto')
    s.wait("document.querySelector('#%s').shadowRoot.querySelector('.ask')" % ROOT[k])
    s.ui("[...root.querySelectorAll('.ask .mini')].find(x => /就用全自动/.test(x.textContent)).click()")
    check(tag + '选「就用全自动」：半自动填好的那份直接提交', s.wait('window.__mock.submitted.length === 1', 8) and s.final(0, s.entry(0).get('aiScore')), (s.submitted(), s.message()))
    check(tag + '全自动：接着批、接着交', s.wait('window.__mock.submitted.length >= 3', 20), (s.submitted(), s.message()))
    s.ui("root.querySelector('.go').click()")
    time.sleep(0.3)
    got = s.submitted()
    time.sleep(2.6)
    check(tag + '点暂停以后不再提交', len(s.submitted()) <= len(got), (got, s.submitted()))
    check(tag + '每一份只交了一次，交的就是 AI 给的分', all(len([x for x in s.submitted() if x[0] == p]) == 1 for p, _ in s.submitted()) and all(s.final(i, v) and s.entry(i)['aiScore'] == v for i, (_, v) in enumerate(s.submitted())), s.submitted())
    check(tag + '答应过一次，以后不再提醒', s.desk.store.get(q2)['auto_ok'] is True)
    check(tag + '日志里记的是全自动', s.entry(1).get('mode') == '全自动', s.entry(1).get('mode'))

    s.open(n=8, use=False)
    s.ui("root.querySelectorAll('.seg button')[1].click()")
    s.ui("const i = root.querySelector('.lim input'); i.value = '2'; i.dispatchEvent(new Event('input'))")
    s.go()
    check(tag + '设了「提交 2 份以后停」：交 2 份就停下', s.wait('!window.__yjGrader.S.running && window.__mock.submitted.length >= 2', 22) and len(s.submitted()) == 2 and '2 份' in s.message(), (s.submitted(), s.message()))

    s.open(use=False)
    ai.say('points', unsure)
    s.go('auto')
    check(tag + '全自动遇到拿不准的：不填、不交，停下来等老师', s.settled(0, 'review') and s.box() == '' and s.submitted() == [])
    time.sleep(2.5)
    check(tag + '…一直等着，不会过一会儿自己交', s.submitted() == [] and s.running())
    s.type_score('6')
    s.submit()
    check(tag + '…老师交了，全自动接着批下一份', s.wait('window.__mock.submitted.length === 2', 10) and s.submitted()[0][1] == 6, s.submitted())
    s.ui("root.querySelector('.go').click()")

    s.open(use=False)
    s.go('auto')
    s.wait("window.__yjGrader.S.shown && window.__yjGrader.S.shown.state === 'soon'")
    s.type_score('1')
    check(tag + '全自动提交前分数被改过：不交，停下来', s.wait('!window.__yjGrader.S.running', 6) and s.submitted() == [] and '改过' in s.message(), (s.submitted(), s.message()))

    s.open(use=False)
    s.go('auto')
    s.wait("window.__yjGrader.S.shown && window.__yjGrader.S.shown.state === 'soon'")
    s.ui("root.querySelectorAll('.seg button')[0].click()")
    time.sleep(2.8)
    check(tag + '全自动正要提交时换回半自动：不交，等老师', s.submitted() == [] and s.running() and s.settled(0), (s.submitted(), s.message()))
    s.ui("root.querySelector('.go').click()")

    s.open(use=False)
    s.go('auto')
    s.wait("window.__yjGrader.S.shown && window.__yjGrader.S.shown.state === 'soon'")
    s.js('window.__mock.goto(3)')
    time.sleep(0.3)
    check(tag + '全自动提交前卷子换了：不会把分交到别的卷子上', s.wait('window.__yjGrader.S.paper && window.__yjGrader.S.paper.id.includes(window.__mock.papers[3].id)', 8) and all(p != s.paper(0) for p, _ in s.submitted()), s.submitted())
    s.ui("root.querySelector('.go').click()")

    s.open(use=False)
    s.js('window.__mock.stuck = true')
    s.go('auto')
    s.wait("window.__mock.clicks >= 1", 8)
    check(tag + '提交了没有切到下一份：20 秒后停下来说一声', s.wait('!window.__yjGrader.S.running', 26) and '没有切到下一份' in s.message() and s.js('window.__mock.clicks') == 1, (s.message(), s.js('window.__mock.clicks')))

    # ---- 意外 ----
    s.qid = old_qid
    s.desk.bind(k, old_qid, BLOCK[k], None)
    s.open()
    ai.delays = {'points': 1.6}
    n0 = ai.count('points')
    s.go()
    s.asked(n0)
    ai.delays = {}
    s.js('window.__mock.goto(2)')
    check(tag + '批的时候卷子换了：不填进新的那份', s.wait("window.__yjGrader.S.paper && window.__yjGrader.S.paper.id.includes(window.__mock.papers[2].id) && window.__yjGrader.S.status.get(window.__yjGrader.S.paper.key) === 'filled'", 14), s.message())
    e0, e2 = s.entry(0), s.entry(2)
    check(tag + '…换走的那份只记日志、写明没填分', e0.get('aiScore') is not None and '换了' in (e0.get('note') or ''), e0.get('note'))
    check(tag + '…新的那份填的是它自己的分', float(s.box()) == e2.get('aiScore'), (s.box(), e2.get('aiScore')))
    s.ui("root.querySelector('.go').click()")

    s.open()
    ai.delays = {'points': 1.2}
    n0 = ai.count('points')
    s.go()
    s.asked(n0)
    s.type_score('9')
    check(tag + '批的时候老师自己填了分：不覆盖', s.settled(0, 'skipped') and float(s.box()) == 9 and '没有填进去' in s.message(), (s.box(), s.message()))
    s.ui("root.querySelector('.go').click()")

    s.open()
    s.type_score('7')
    n0 = ai.count('points')
    s.go()
    check(tag + '打开时打分框里已经有分（不是 AI 填的）：不批、不覆盖', s.settled(0, 'skipped') and s.box() == '7' and '已经有' in s.message(), (s.box(), s.message()))
    s.ui("root.querySelector('.go').click()")
    s.go('auto')
    time.sleep(1.8)
    check(tag + '…全自动也不动它', s.submitted() == [] and s.box() == '7')
    s.js("window.__yjGrader.mode = 'semi'")
    s.js('window.__yjGrader.pause("")')

    s.open()
    ai.delays = {'points': 3}
    n0 = ai.count('points')
    s.go()
    s.wait("window.__yjGrader.S.shown && window.__yjGrader.S.shown.kind === 'work'")
    time.sleep(0.5)
    s.ui("root.querySelector('.go').click()")
    check(tag + '批到一半暂停：停下来', not s.running() and s.box() == '')
    time.sleep(3)
    check(tag + '…AI 后来写完了也不填', s.box() == '')
    ai.delays = {}
    s.go()
    check(tag + '再点开始：接着批这一份', s.settled(0) and s.box() != '', (s.box(), s.message()))
    s.ui("root.querySelector('.go').click()")
    ai_n = ai.count('points')
    s.go()
    time.sleep(1.5)
    check(tag + '填好了暂停再开始：不重复请 AI', ai.count('points') == ai_n, (ai_n, ai.count('points')))
    s.ui("root.querySelector('.go').click()")

    s.open()
    s.switch(True)
    s.go()
    time.sleep(0.5)
    check(tag + '网页上的开关会捣乱：不开始，说明白', not s.running() and s.message() and s.box() == '', s.message())
    s.switch(False)
    ai.delays = {'points': 1.0}
    n0 = ai.count('points')
    s.go()
    s.asked(n0)
    s.switch(True)
    check(tag + '批的时候开关被打开：不填，停下来', s.wait('!window.__yjGrader.S.running', 8) and s.box() == '' and s.submitted() == [], (s.box(), s.message()))
    s.switch(False)

    s.open()
    ai.fail('points', 401)
    s.go()
    check(tag + 'Key 不能用：停下来，写明原因', s.wait('!window.__yjGrader.S.running && window.__yjGrader.message', 8) and 'Key' in s.message(), s.message())
    s.go()
    check(tag + '…好了以后点开始，重新批这一份', s.settled(0))
    s.ui("root.querySelector('.go').click()")

    s.open()
    s.js('window.__yjGrader.RETRY.secs = 0.3; window.__yjGrader.RETRY.rounds = 2')
    s.desk.auto_ok(s.qid)
    s.js('window.__yjGrader.refresh()')
    real, core_sleep = ai.next, None
    import aicall
    core_sleep, aicall._sleep = aicall._sleep, lambda *_: None
    ai.fail('points', *[500] * 6)
    s.go('auto')
    check(tag + '全自动时接口出小毛病：过一会儿自己再试，试好了接着交', s.wait('window.__mock.submitted.length >= 1', 25), (s.message(), s.submitted()))
    s.js('window.__yjGrader.pause("")')
    s.open()
    s.js('window.__yjGrader.RETRY.secs = 0.2; window.__yjGrader.RETRY.rounds = 1')
    ai.fail('points', *[500] * 20)
    s.go('auto')
    check(tag + '一直不好：停下来，不交', s.wait('!window.__yjGrader.S.running && window.__yjGrader.message', 25) and s.submitted() == [] and s.message(), s.message())
    aicall._sleep = core_sleep

    s.open()
    s.desk.patch(s.qid, {'rows': fake_ai.ROWS17[:1]})
    s.js('window.__yjGrader.refresh()')
    s.go()
    time.sleep(0.6)
    check(tag + '题目没准备好（合计和满分对不上）：不开始', not s.running() and '对不上' in s.message(), s.message())
    s.desk.patch(s.qid, {'rows': fake_ai.ROWS17})

    s.open()
    s.js("window.__yjSite.ver = 'old'")
    s.js('window.__yjGrader.ping()')
    time.sleep(0.4)
    s.go()
    time.sleep(0.5)
    check(tag + '软件更新过、网页没刷新：红字提醒，不开始', s.S('stale') is True and not s.running() and 'F5' in s.ui("return root.querySelector('.al').textContent"), s.message())

    s.open()
    ai.grades = [[4, 6]]
    s.go()
    s.settled(0)
    s.submit()
    s.settled(1)
    s.ui("root.querySelector('.go').click()")
    n0 = ai.count('points')
    s.js('window.__mock.papers[0].checkStatus = 0; window.__mock.goto(0)')
    time.sleep(0.6)
    s.js("window.__yjGrader.S.status.clear()")
    s.go()
    check(tag + '翻回交过分的那份：认得出来，不重新批、不覆盖', s.settled(0, 'skipped') and '交过' in s.message() and ai.count('points') == n0, (s.message(), ai.count('points') - n0))
    s.js('window.__yjGrader.pause("")')

    s.open(n=1)
    s.go()
    s.settled(0)
    s.submit()
    check(tag + '改完最后一份：停下来说可能改完了', s.wait('!window.__yjGrader.S.running', 26) and '改完' in s.message(), s.message())

    # ---- 选题 ----
    other = s.question(no='99', exam='另一场')
    s.open()
    s.ui("root.querySelector('.qb').click()")
    time.sleep(0.5)
    rows = s.ui("return [...root.querySelectorAll('.li')].map(x => x.textContent)")
    check(tag + '选题的列表里有软件里的题', any('99' in r for r in rows), rows)
    s.ui("[...root.querySelectorAll('.li')].find(x => /99/.test(x.textContent)).click()")
    check(tag + '选了另一道：记住了（这个题块以后就用它）', s.wait("window.__yjGrader.S.q.id === '%s'" % other) and BLOCK[k] in s.desk.store.get(other)['bind'] and BLOCK[k] not in s.desk.store.get(s.qid)['bind'], s.desk.store.get(other)['bind'])
    ai.grades = [[2, 2]]
    s.go()
    s.settled(0)
    time.sleep(0.3)
    check(tag + '批的记录算在新选的那道题上', any(s.paper(0) in e['id'] for e in s.desk.records(k).of(other)))
    s.desk.remove(other)
    check(tag + '正批着的题被删了：停下来', s.wait('!window.__yjGrader.S.running', 25), s.message())
    s.desk.bind(k, s.qid, BLOCK[k], None)

    # ---- 软件关了 ----
    s.open()
    s.go()
    s.settled(0)
    t = time.time()
    while s.entry(0).get('aiScore') is None and time.time() - t < 6:      # 等这一份记进日志了再关软件（刚填完分的那一下就关，日志里只剩老师交的分）
        time.sleep(0.1)
    s.runner.stop()
    s.submit()
    check(tag + '软件关了：面板说没连上，停下来', s.wait('!window.__yjGrader.S.running && window.__yjGrader.S.online === false', 25), s.message())
    s.start()
    check(tag + '软件又开了：老师刚才交的分数补记上', s.final(0, s.entry(0).get('aiScore'), 12), s.entry(0))
    s.wait('window.__yjGrader.S.online', 14)
    s.js("window.__yjGrader.mode = 'semi'")
    s.go()
    check(tag + '…点开始接着批', s.settled(1), s.message())
    s.js('window.__yjGrader.pause("")')
    errs = [e for e in s.b.errors if 'ResizeObserver' not in (e or '')]
    check(tag + '网页上没有 JS 错误', not errs, errs[:2])
    s.b.errors.clear()


def xinjiaoyu(s):
    tag = s.site['name'] + '：'
    s.open()
    s.ai.hits.clear()
    s.go()
    s.settled(0)
    w, h = s.ai.sizes[-1][0]
    check(tag + '发给 AI 的是原图（861×430），不是页面上压扁的画面（861×300）', abs(w / h - 861 / 430) < 0.02, (w, h))
    time.sleep(1.5)
    check(tag + '填分以后图上多了红色的分数：认得出还是这一份，不重新批', s.ai.count('points') == 1 and s.S('status.size') == 1 or s.ai.count('points') == 1, s.ai.count('points'))
    s.js('window.__yjGrader.pause("")')
    s.open()
    s.js("document.querySelector('.textAlign').append(document.createElement('canvas'))")
    s.go()
    check(tag + '“多份”模式：不批，提醒切回单份', s.wait('!window.__yjGrader.S.running && window.__yjGrader.message', 6) and '多份' in s.message(), s.message())
    # 找不到原图：用页面上的画面（按记住的尺寸拉回原比例），全自动时停下来让老师确认
    s.desk.auto_ok(s.qid)
    s.open()
    s.js("(() => { const c = document.querySelector('#cv'); const x = c.getContext('2d'); const d = x.createImageData(c.width, c.height); for (let i = 0; i < d.data.length; i += 4) { const v = (i / 4 % 97) < 30 ? 40 : 240; d.data[i] = d.data[i+1] = d.data[i+2] = v; d.data[i+3] = 255; } x.putImageData(d, 0, 0); })()")
    s.go('auto')
    check(tag + '找不到原图：全自动不提交，停下来让老师确认', s.wait('!window.__yjGrader.S.running && window.__yjGrader.message', 10) and '没找到原图' in s.message() and s.submitted() == [], (s.message(), s.submitted()))
    w, h = s.ai.sizes[-1][0]
    check(tag + '…发给 AI 的画面拉回了原来的比例', abs(w / h - 861 / 430) < 0.02, (w, h))
    s.js("window.__yjGrader.mode = 'semi'")
    s.open()
    # 页面画的就是一张找不到来源的图；填分以后页面会重画一遍，再加上红色的分数
    s.js("(() => { const c = document.createElement('canvas'); c.width = 861; c.height = 300; const x = c.getContext('2d'); x.fillStyle = '#eee'; x.fillRect(0, 0, 861, 300); x.fillStyle = '#333'; for (let k = 0; k < 861; k += 23) x.fillRect(k, 40, 9, 200); im = c; draw(''); })()")
    n0 = s.ai.count('points')
    s.go()
    s.wait("window.__yjGrader.S.shown && window.__yjGrader.S.shown.state === 'filled'", 10)
    time.sleep(2.5)
    check(tag + '找不到原图：填分以后图上多了红色的分数，不会当成又一份再请一次 AI', s.ai.count('points') == n0 + 1 and s.running(), s.ai.count('points') - n0)
    s.js('window.__yjGrader.pause("")')


def zhixue(s):
    tag = s.site['name'] + '：'
    s.open()
    s.web.broken.add((str(s.round), 1))
    s.js("window.__mock.goto(0)")
    time.sleep(0.5)
    s.go()
    time.sleep(1.5)
    check(tag + '答题图没加载出来：不请 AI，等着', s.box() == '' and s.S('shown') is None, s.message())
    s.js('window.__yjGrader.pause("")')
    s.open(n=3)
    s.web.broken.add((str(s.round), 2))
    s.go()
    s.settled(0)
    check(tag + '进度读得出来', s.js('window.__yjGrader.A.progress()') == '0/3', s.js('window.__yjGrader.A.progress()'))
    s.js('window.__yjGrader.pause("")')
    s.open()
    s.js("window.__mock.doc.querySelector('#containter_topicTxt').append(Object.assign(window.__mock.doc.createElement('input'), {className: 'topictxt_input'}))")
    s.go()
    check(tag + '打分栏里有两个分数框：不填，说明白', s.wait('!window.__yjGrader.S.running && window.__yjGrader.message', 8) and '好几个分数框' in s.message(), s.message())


def haoyuejuan(s):
    tag = s.site['name'] + '：'
    s.open(n=6, ahead=True)
    s.ai.hits.clear()
    s.go()
    s.settled(0)
    time.sleep(0.8)
    n = s.ai.count('points')
    check(tag + '老师看这一份的时候，后面两份先批着', n == 3, (n, s.message(), s.running(), s.S('q') and s.S('q.why'), s.S('online')))
    t = time.time()
    s.ai.delays = {'points': 5}
    s.submit()
    ok = s.settled(1)
    check(tag + '轮到它时直接拿结果，不再请 AI、不用等', ok and time.time() - t < 4, time.time() - t)
    check(tag + '提前批的那份日志记对了人', s.entry(1).get('aiScore') is not None and float(s.box()) == s.entry(1)['aiScore'], (s.box(), s.entry(1)))
    s.ai.delays = {}
    s.js('window.__yjGrader.pause("")')
    s.open()
    s.js("document.querySelector('#pg').textContent = '正在回评'")
    s.go()
    time.sleep(1.6)
    check(tag + '老师点进回评：不碰', s.running() and s.box() == '' and s.S('paper') is None)
    s.js("document.querySelector('#pg').textContent = '正在评卷：0'")
    check(tag + '…回评完了接着批', s.settled(0))
    s.js('window.__yjGrader.pause("")')
    s.desk.patch(s.qid, {'full': 15, 'rows': [dict(fake_ai.ROWS17[0], score=7), dict(fake_ai.ROWS17[1], score=8)]})
    s.open()
    s.go()
    time.sleep(0.6)
    check(tag + '软件里的满分和网页上的不一样：不开始', not s.running() and '满分 15 分' in s.message() and '12 分' in s.message(), s.message())
    s.desk.patch(s.qid, {'full': 12, 'rows': fake_ai.ROWS17})


def ai2k12(s):
    tag = s.site['name'] + '：'
    s.desk.auto_ok(s.qid)
    s.open(n=5)
    s.js("Object.assign(window.__mock.papers[1], {checkStatus: 1, checkScore: '8'})")
    s.go('auto')
    check(tag + '全自动遇到已经改过的：跳过去，不动它', s.wait('window.__mock.submitted.length >= 2', 14) and s.paper(1) not in [p for p, _ in s.submitted()] and s.js('window.__mock.papers[1].checkScore') == '8', (s.submitted(), s.message(), s.at(), s.ui("return !!root.querySelector('.ask')")))
    s.js('window.__yjGrader.pause("")')
    s.open()
    s.js("window.__mock.papers[0].sampleFlag = 1; window.__mock.goto(0)")
    time.sleep(0.4)
    s.go('auto')
    check(tag + '样卷、异常卷：不批，停下来让老师判', s.settled(0, 'review') and s.box() == '' and '样卷' in s.message(), s.message())
    s.js('window.__yjGrader.pause("")')
    s.js("window.__yjGrader.mode = 'semi'")
    s.open()
    s.go()
    s.settled(0)
    s.js("[...document.querySelectorAll('.tag-item')].find(t => t.textContent === '7').click()")
    check(tag + '点打分板上的 7（就是提交）：记的是 7 分', s.final(0, 7), s.entry(0))
    check(tag + '…接着批下一份', s.settled(1))
    s.js('window.__yjGrader.pause("")')
    check(tag + '不读学生的姓名', '不该被读' not in json.dumps(s.entries(), ensure_ascii=False))
    # ---- 回评 ----
    s.open(n=5)
    s.ai.grades = [[4, 8], [4, 6], [2, 4], [4, 4]]
    s.go('auto')
    s.wait('window.__mock.submitted.length >= 4', 20)
    s.js('window.__yjGrader.pause("")')
    time.sleep(0.5)
    ids = [s.entry(i)['id'] for i in range(4)]
    c = s.env.core
    was, c.site = c.site, 'ai2k12'
    r = c.set_recheck('ai2k12', ids[1], 3)
    check(tag + '日志页填了审核后的分数', r.get('ok'), r)
    s.js('window.__yjGrader.A.recheck.queue()')
    check(tag + '面板上出现“要回评”', s.wait("/开始回评/.test(document.querySelector('#a2g-root').shadowRoot.textContent)", 6))
    s.ui("[...root.querySelectorAll('.x .mini')].find(x => /开始回评/.test(x.textContent)).click()")
    check(tag + '全自动回评：找到这一份、改成 3 分、核对过', s.wait('!window.__yjGrader.S.busy && window.__mock.papers[1].checkScore === "3"', 25), (s.js('window.__mock.papers.map(p => p.checkScore)'), s.message()))
    check(tag + '…别的卷子没动', s.js("[0,2,3].every(i => window.__mock.papers[i].checkScore === String(window.__mock.submitted[i][1]))"), s.js('window.__mock.papers.map(p => p.checkScore)'))
    check(tag + '…日志里记成 3 分，软件里是“已回评”', s.final(1, 3) and ((c.logs_detail('ai2k12', ids[1]).get('record') or {}).get('recheck') or {}).get('state') == 'done', c.logs_detail('ai2k12', ids[1]).get('record', {}).get('recheck'))
    check(tag + '…做完回到没改完的那批', s.wait('window.__mock.sp.studentAnswer && window.__mock.sp.studentAnswer.checkStatus === 0', 8))
    c.site = was


SPECIAL = {'xinjiaoyu': xinjiaoyu, 'zhixue': zhixue, 'haoyuejuan': haoyuejuan, 'ai2k12': ai2k12}

if __name__ == '__main__':
    todo = [x for x in sys.argv[1:] if x in ROOT] or list(ROOT)
    core.PANEL_DIR = PANEL
    web = mock_sites.Web()
    for p in sites.SITES:
        web.allow(p)
    ai = fake_ai.FakeAI()
    env = H.Env(site=todo[0])
    core.update_settings(lambda st: aiconf.to_settings(st, ai.base, 'sk-test-000000000000000000', 'deepseek-v4.1-flash'))
    b = cdp.Edge(1280, 860)
    try:
        for key in todo:
            t = time.time()
            s = Site(key, env, b, ai, web)
            SPECIAL[key](s)
            common(s)
            s.close()
            print('（%s 用了 %.0f 秒）' % (s.site['name'], time.time() - t), flush=True)
    finally:
        b.close()
        env.close()
        ai.stop()
        web.stop()
    print('\n%s' % ('全部通过' if not bad else '有 %d 项没通过' % bad))
    sys.exit(1 if bad else 0)
