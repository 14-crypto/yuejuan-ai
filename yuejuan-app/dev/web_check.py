# -*- coding: utf-8 -*-
r"""
新界面（网页 + WebView2）的整套测试：本进程里起 core + webapi（临时的设置目录、阅卷记录是现造的假数据），
用无头 Edge 打开界面，像老师一样点按钮、按键盘、填 Key，检查每一步界面和后台对不对，顺手逐页截图。

用法（要在 PowerShell 里跑）：python -X utf8 dev\web_check.py [--only live,lightbox]      --only 只跑某几组
  · 截图在 %TEMP%\yj_web_check\out\；最后一行是"全部通过"或失败项数。
  · 不碰你的浏览器、设置、阅卷记录和剪贴板；不弹浏览器、不开资源管理器（都换成记录下来的假动作）；AI 用的是本机的假中转站。
  · 联络站用测试自己的端口 8793，四个网站的服务用 18765～18769：软件开着也能测。「改卷」页另有一套更细的：grade_check.py。
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_harness as H  # noqa: E402   （先载入它：设好临时目录的环境变量，再载入 core）
import cdp  # noqa: E402
import aiconf  # noqa: E402
import core  # noqa: E402

RESULTS = []
SKIPPED = []
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond), detail))
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % str(detail)[:600]), flush=True)
    return bool(cond)


def until(fn, t=4.0):
    """等后台（Python 这边）的条件成立"""
    end = time.time() + t
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return bool(fn())


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) != 0


class UI:
    """对无头 Edge 里的界面的一些顺手操作"""

    def __init__(self, b):
        self.b = b
        self.n = 0

    def js(self, expr):
        return self.b.js(expr)

    def wait(self, expr, t=6.0):
        return self.b.wait(expr, t)

    def text(self, sel):
        return self.js("(() => { const e = document.querySelector(%s); return e ? e.textContent : null; })()" % json.dumps(sel))

    def value(self, sel):
        return self.js("(() => { const e = document.querySelector(%s); return e ? e.value : null; })()" % json.dumps(sel))

    def visible(self, sel):
        return self.js("(() => { const e = document.querySelector(%s); if (!e) return false; const r = e.getBoundingClientRect();"
                       " return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; })()" % json.dumps(sel))

    def has_class(self, sel, cls):
        return self.js("(() => { const e = document.querySelector(%s); return !!(e && e.classList.contains(%s)); })()" % (json.dumps(sel), json.dumps(cls)))

    def count(self, sel):
        return self.js("document.querySelectorAll(%s).length" % json.dumps(sel))

    def click(self, sel, clicks=1):
        self.b.click_el(sel, clicks)
        time.sleep(0.08)

    def click_text(self, scope, label):
        """点 scope 里面文字含 label 的那个按钮 / 链接（看得见的第一个）"""
        c = self.js("""(() => { const els = [...document.querySelectorAll(%s)].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height && e.textContent.includes(%s); });
            if (!els.length) return null; els[0].scrollIntoView({block: 'nearest'}); const r = els[0].getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()"""
                    % (json.dumps(scope + ' button, ' + scope + ' a, ' + scope + ' .faq-q'), json.dumps(label)))
        if not c:
            raise cdp.CDPError('找不到按钮：%s 里的“%s”' % (scope, label))
        self.b.click(c[0], c[1])
        time.sleep(0.08)

    def fill(self, sel, text):
        """像粘贴一样把输入框换成 text"""
        self.js("(() => { const e = document.querySelector(%s); e.focus(); e.value = %s; e.dispatchEvent(new Event('input', {bubbles: true})); })()"
                % (json.dumps(sel), json.dumps(text)))

    def go(self, page):
        self.js("location.hash = '#/%s'" % page)
        ok = self.wait("document.querySelector('#page-%s.active')" % page, 3)
        time.sleep(0.35)
        return ok

    def modal(self):
        return self.text('.modal-back .modal')

    def modal_click(self, label):
        self.click_text('.modal-back .modal .m-foot', label)
        self.wait("!document.querySelector('.modal-back')", 3)
        time.sleep(0.1)

    def shot(self, name):
        self.n += 1
        time.sleep(0.3)
        self.b.shot(os.path.join(H.OUT, '%02d_%s.png' % (self.n, name)))

    def logs_ready(self):
        """日志页：当前这一份的原卷图都加载好了"""
        return self.wait("[...document.querySelectorAll('#lg-pages img')].every(i => i.complete && i.naturalWidth > 0)", 8)


def settings_file():
    try:
        with open(os.path.join(H.SETTINGS, 'settings.json'), encoding='utf-8') as f:
            return json.load(f)
    except OSError:
        return {}


def saved_key():
    """设置文件里存着的 Key（文件里是加密过的，这里解出来）"""
    return aiconf.from_settings(settings_file())[1]


def write_fake_edge(entries):
    d = os.path.join(H.FAKE_EDGE, 'Default')
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'Secure Preferences'), 'w', encoding='utf-8') as f:
        json.dump({'extensions': {'settings': entries}}, f, ensure_ascii=False)


EXT_ID = 'abcdefghijklmnopabcdefghijklmnop'


def hello(env, version=None, browser='Edge'):
    q = urllib.parse.urlencode({'v': version or env.core.ext_version, 'b': browser, 'id': EXT_ID})
    with OPENER.open('http://127.0.0.1:%d/hello?%s' % (env.hub.port, q), timeout=3) as r:
        return json.loads(r.read().decode('utf-8'))


# ---------------------------------------------------------------------
def add_entry(site_dir, n, **kw):
    """往某个网站的日志里追加一份（照着最后一份抄）"""
    name = {'阅小二': 'haoyuejuan_log.jsonl', '智学网': 'zhixue_log.jsonl', '只有实验': 'ai2k12_log.jsonl'}[site_dir]
    src = os.path.join(H.DATA, site_dir, name)
    e = json.loads(open(src, encoding='utf-8').read().splitlines()[-1])
    e.update(dict({'id': 'live-%d' % n, 'time': '2026-11-30 10:%02d:00' % n, 'aiScore': 30 + n, 'finalScore': 30 + n}, **kw))
    with open(src, 'a', encoding='utf-8') as f:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')
    return e


def pick(ui, key):
    ui.go('settings')
    ui.click('#page-settings .tile[data-key=%s]' % key)
    ui.wait("document.querySelector('#page-settings .tile[data-key=%s].selected')" % key, 3)


def rows_n(ui):
    return ui.count('#lg-rows .row')


def test_live(ui, env):
    """一边 AI 在阅卷（日志不断多出来）、一边老师在看：正在看的、滚到哪了、打到一半的字，都不能动"""
    c = env.core
    pick(ui, 'haoyuejuan')
    ui.go('logs')
    n0 = len(c.store.records('haoyuejuan'))
    ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % n0, 6)
    ui.b.key('Home')
    ui.click('#lg-rows .row:nth-child(3)')
    ui.wait("document.querySelector('#lg-pos').textContent.startsWith('3 /')", 3)
    ui.logs_ready()
    time.sleep(0.4)
    title = ui.text('#lg-title')
    ui.js("document.querySelector('#lg-comments').scrollTop = 150; document.querySelector('#lg-rows').scrollTop = 4000;"
          "window.__keep = [document.querySelector('#lg-pages img'), document.querySelector('#lg-rows .row.sel'), document.querySelector('#lg-comments .sec'), document.querySelector('#lg-items .item')];"
          "getSelection().selectAllChildren(document.querySelector('#lg-comments .sec-b'));")
    time.sleep(0.2)
    before = ui.js("[document.querySelector('#lg-comments').scrollTop, document.querySelector('#lg-rows').scrollTop, String(getSelection())]")
    top_row = ui.js("(() => { const b = document.querySelector('#lg-rows').getBoundingClientRect(); return document.elementFromPoint(b.left + 80, b.top + 60).closest('.row').textContent; })()")
    add_entry('阅小二', 1, secret='90000001')
    check('[边阅卷边看] 来一份新的：列表多一份、未读数加一', ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % (n0 + 1), 5))
    time.sleep(0.5)
    after = ui.js("[document.querySelector('#lg-comments').scrollTop, document.querySelector('#lg-rows').scrollTop, String(getSelection())]")
    same = ui.js("[document.querySelector('#lg-pages img') === __keep[0], document.querySelector('#lg-rows .row.sel') === __keep[1], document.querySelector('#lg-comments .sec') === __keep[2], document.querySelector('#lg-items .item') === __keep[3]]")
    top_row2 = ui.js("(() => { const b = document.querySelector('#lg-rows').getBoundingClientRect(); return document.elementFromPoint(b.left + 80, b.top + 60).closest('.row').textContent; })()")
    check('[边阅卷边看] 右边还是正在看的那篇，位置变成 4', ui.text('#lg-title') == title and ui.text('#lg-pos') == '4 / %d' % (n0 + 1), ui.text('#lg-pos'))
    check('[边阅卷边看] 评语滚到哪还在哪', after[0] == before[0] and before[0] > 0, '%s -> %s' % (before[0], after[0]))
    check('[边阅卷边看] 列表里眼前看到的还是那几行（不跳走）', top_row == top_row2, '%s -> %s' % (top_row, top_row2))
    check('[边阅卷边看] 选中的文字还选着', before[2] and after[2] == before[2], '%r -> %r' % (before[2][:20], after[2][:20]))
    check('[边阅卷边看] 原卷图、列表行、评语、给分项都没有重画（不会闪）', same == [True] * 4, same)
    check('[边阅卷边看] 列表往下滚着时，上面多了新的：出现“1 份新的”提示', ui.has_class('#lg-fresh', 'show') and ui.text('#lg-fresh') == '1 份新的', ui.text('#lg-fresh'))
    ui.shot('live_fresh')
    ui.click('#lg-fresh')
    check('[边阅卷边看] 点它：滚回最上面，提示收起', ui.wait("document.querySelector('#lg-rows').scrollTop < 5 && !document.querySelector('#lg-fresh.show')", 3))
    ui.js("getSelection().removeAllRanges()")

    # 正在看的那一份自己变了（AI 先识别、后填分：同一份写两行）
    src = os.path.join(H.DATA, '阅小二', 'haoyuejuan_log.jsonl')
    cur = next(r for r in c.store.records('haoyuejuan') if r['code'] in title)
    ui.js("document.querySelector('#lg-comments').scrollTop = 120")
    with open(src, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'id': cur['id'], 'aiScore': 41, 'finalScore': 38}, ensure_ascii=False) + '\n')
    check('[边阅卷边看] 正在看的这篇的分数变了：右边、列表里的分数跟着变', ui.wait("document.querySelector('#lg-score').textContent.startsWith('41')", 5)
          and '提交 38 分' in ui.text('#lg-final') and '41 /' in ui.text('#lg-rows .row.sel'), ui.text('#lg-score'))
    check('[边阅卷边看] 分数变了，评语的滚动位置、原卷图还是不动', ui.js("document.querySelector('#lg-comments').scrollTop") == 120
          and ui.js("document.querySelector('#lg-pages img') === __keep[0]"), ui.js("document.querySelector('#lg-comments').scrollTop"))

    # 「未读」筛选时来新的：不能自己跳走、不能乱标看过
    ui.click_text('#lg-chips', '未读')
    ui.wait("document.querySelector('#lg-chips .chip[data-k=unread].active')", 2)
    time.sleep(0.4)
    ui.b.key('ArrowDown')
    time.sleep(0.5)
    t0, u0 = ui.text('#lg-title'), int(ui.text('#lg-chips .chip[data-k=unread] b'))
    add_entry('阅小二', 2, secret='90000002')
    check('[边阅卷边看] 「未读」筛选时来新的：未读数加一', ui.wait("+document.querySelector('#lg-chips .chip[data-k=unread] b').textContent === %d" % (u0 + 1), 5), ui.text('#lg-chips'))
    time.sleep(0.6)
    check('[边阅卷边看] 「未读」筛选时来新的：还是正在看的那篇，没有自己跳走', ui.text('#lg-title') == t0, '%s -> %s' % (t0, ui.text('#lg-title')))
    ui.wait("document.querySelectorAll('#lg-rows .row').length > 1", 2)
    check('[边阅卷边看] 刚看过的几篇还留在「未读」列表里（不会看一篇少一篇、列表乱跳）', ui.js("!!document.querySelector('#lg-rows .row.sel')"))
    ui.click_text('#lg-chips', '未读')

    # 翻页和刷新撞在一起：不会把人拉回去
    ui.b.key('Home')
    time.sleep(0.4)
    real = c.logs_list
    c.logs_list = lambda *a, **k: (real(*a, **k), time.sleep(0.7))[0]      # 读列表慢的时候（日志很大、在网络盘上）
    try:
        add_entry('阅小二', 3, secret='90000003')
        time.sleep(1.1)           # 轮询发现变了，正在慢慢读
        ui.b.key('ArrowRight')
        ui.b.key('ArrowRight')
        time.sleep(0.3)
        t1 = ui.text('#lg-title')
        time.sleep(2.0)
        check('[边阅卷边看] 正在重新读列表的时候翻页：读完不会被拉回去', ui.text('#lg-title') == t1, '%s -> %s' % (t1, ui.text('#lg-title')))
    finally:
        c.logs_list = real

    # 连着按：最后停在哪，右边就是哪
    ui.b.key('Home')
    time.sleep(0.4)
    for _ in range(25):
        ui.b.key('ArrowRight')
    recs = c.store.records('haoyuejuan')
    check('[快翻] 连按 25 下 →：停在第 26 篇，右边、列表、图都对得上', ui.wait("document.querySelector('#lg-title').textContent.includes(%s)" % json.dumps(recs[25]['code']), 4)
          and ui.text('#lg-pos').startswith('26 /') and recs[25]['code'] in ui.text('#lg-rows .row.sel') and ui.logs_ready())
    src0 = ui.js("document.querySelector('#lg-pages img').src")
    check('[快翻] 中间的图是这一篇的', urllib.parse.quote(recs[25]['id'], safe='') in src0, src0)
    r = env.server
    body = urllib.request.Request('http://127.0.0.1:%d%s' % (r.port, src0[src0.index('/img'):]))
    with OPENER.open(body, timeout=5) as resp:
        cc = resp.headers.get_all('Cache-Control')
    check('[快翻] 原卷图允许浏览器缓存（翻回来不用再取），别的内容不缓存', cc and cc == ['private, max-age=3600'], cc)

    # 先点的那篇内容回来得慢、后点的回来得快：最后显示的是后点的
    real_d, slow = c.logs_detail, recs[60]['id']
    c.logs_detail = lambda site, rid: ((time.sleep(1.2) if rid == slow else None), real_d(site, rid))[1]
    try:
        ui.js("document.querySelector('#lg-rows .row:nth-child(61)').click()")
        time.sleep(0.1)
        ui.js("document.querySelector('#lg-rows .row:nth-child(101)').click()")
        ui.wait("document.querySelector('#lg-title').textContent.includes(%s)" % json.dumps(recs[100]['code']), 3)
        time.sleep(1.8)
        check('[快翻] 先点的那篇回来得慢：不会过一会儿冒出来盖掉后点的', recs[100]['code'] in ui.text('#lg-title') and ui.text('#lg-pos').startswith('101 /')
              and urllib.parse.quote(recs[100]['id'], safe='') in ui.js("document.querySelector('#lg-pages img').src"), ui.text('#lg-title'))
        # 先点的那篇最后回来的是个错误：也不能把正在看的清掉
        slow2 = recs[80]['id']
        c.logs_detail = lambda site, rid: (time.sleep(1.2), {'ok': False, 'error': '测试：读不到'})[1] if rid == slow2 else real_d(site, rid)
        ui.js("document.querySelector('#lg-rows .row:nth-child(81)').click()")
        time.sleep(0.1)
        ui.js("document.querySelector('#lg-rows .row:nth-child(121)').click()")
        ui.wait("document.querySelector('#lg-title').textContent.includes(%s)" % json.dumps(recs[120]['code']), 3)
        time.sleep(1.8)
        check('[快翻] 先点的那篇最后读失败了：不会把正在看的清掉', recs[120]['code'] in ui.text('#lg-title') and '读不到' not in ui.text('#lg-stage'), ui.text('#lg-title') + ui.text('#lg-stage'))
    finally:
        c.logs_detail = real_d

    # 点进评语里：上下键滚评语，不翻份；左右键还是翻份
    ui.click('#lg-comments')
    p0 = ui.text('#lg-pos')
    ui.b.key('PageDown')
    time.sleep(0.4)
    check('[键盘] 点进评语以后按 PageDown：不翻份', ui.text('#lg-pos') == p0, ui.text('#lg-pos'))
    ui.b.key('ArrowRight')
    check('[键盘] 点进评语以后按 →：照样翻份', ui.wait("document.querySelector('#lg-pos').textContent !== %s" % json.dumps(p0), 3))
    ui.js("document.activeElement.blur()")


def test_recheck_safety(ui, env):
    """回评改的是平台里的真实分数：打到一半的字不能丢，更不能记到别的学生头上"""
    c = env.core
    marks = c.store.recheck_paths('ai2k12')[0]
    H.write_ai2k12([H.ai2k12_entry(i, 5, 5) for i in range(1, 6)])
    pick(ui, 'ai2k12')
    ui.go('logs')
    ui.wait("document.querySelectorAll('#lg-rows .row').length === 5", 6)
    ui.b.key('Home')
    ui.wait("document.querySelector('#lg-title').textContent.includes('第 5 份')", 3)
    ui.click('#lg-recheck input')
    ui.b.type('1')
    with open(os.path.join(H.DATA, '只有实验', 'ai2k12_log.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps(H.ai2k12_entry(6, 10, 10), ensure_ascii=False) + '\n')
    ui.wait("document.querySelectorAll('#lg-rows .row').length === 6", 5)
    time.sleep(0.5)
    ui.b.type('2')
    v = ui.js("[document.querySelector('#lg-recheck input').value, document.activeElement && document.activeElement.id]")
    check('[回评] 正打着分数时来了新的一份：打的字、光标都在，接着打', v == ['12', 'lg-rc-input'], v)
    ui.b.key('Enter')
    check('[回评] 回车：记到正在看的这一份（第 5 份）头上', until(lambda: os.path.exists(marks) and json.load(open(marks, encoding='utf-8')).get('5|三-12', {}).get('score') == 12)
          and list(json.load(open(marks, encoding='utf-8'))) == ['5|三-12'], open(marks, encoding='utf-8').read() if os.path.exists(marks) else '没写')

    # 这一份的分数在打字时变了（AI 那边刚填完分）：卡片要更新，打的字留着
    ui.b.key('ArrowRight')
    ui.wait("document.querySelector('#lg-recheck').textContent.includes('现在提交 5 分')", 3)
    ui.click('#lg-recheck input')
    ui.b.type('7')
    with open(os.path.join(H.DATA, '只有实验', 'ai2k12_log.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps({'id': '4|三-12', 'aiScore': 10, 'finalScore': 10}, ensure_ascii=False) + '\n')
    ui.wait("document.querySelector('#lg-recheck').textContent.includes('现在提交 10 分')", 5)
    v = ui.js("[document.querySelector('#lg-recheck input').value, document.activeElement && document.activeElement.id]")
    check('[回评] 打字时这一份的分数变了：提示换成新的，打的字和光标还在', v == ['7', 'lg-rc-input'], v)
    ui.js("window.__inp = document.querySelector('#lg-recheck input'); __inp.setSelectionRange(0, 1)")
    with open(os.path.join(H.DATA, '只有实验', 'ai2k12_log.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps({'id': '4|三-12', 'aiScore': 0}, ensure_ascii=False) + '\n')          # 只有 AI 的分变了，提交的分没变
    ui.wait("document.querySelector('#lg-score').textContent.startsWith('0')", 5)
    check('[回评] 打字时别的内容变了、回评这块没变：输入框还是原来那个，光标选区都不动',
          ui.js("[document.querySelector('#lg-recheck input') === __inp, document.activeElement === __inp, __inp.value, __inp.selectionStart, __inp.selectionEnd]") == [True, True, '7', 0, 1],
          ui.js("[document.querySelector('#lg-recheck input') === __inp, document.activeElement === __inp, __inp.value, __inp.selectionStart, __inp.selectionEnd]"))
    ui.js("window.__sec = document.querySelector('#lg-comments .sec'); window.__item = document.querySelector('#lg-items .item')")
    ui.fill('#lg-recheck input', '8')
    ui.b.key('Enter')
    ui.wait("document.querySelector('#lg-recheck').textContent.includes('在回评队列里')", 3)
    time.sleep(1.6)
    check('[回评] 加入回评以后（标记文件变了，日志页重新读了一遍）：评语、给分项没有重画', ui.js("[document.querySelector('#lg-comments .sec') === __sec, document.querySelector('#lg-items .item') === __item]") == [True, True])
    ui.click('#lg-rc-undo')
    ui.wait("document.querySelector('#lg-recheck').textContent.includes('现在提交 10 分')", 3)
    ui.click('#lg-recheck input')
    ui.b.type('6')
    ui.b.key('Escape')
    check('[回评] 按 Esc：放弃打的字，松开输入框', ui.js("[document.querySelector('#lg-recheck input').value, document.activeElement === document.body]") == ['', True])

    # 翻到下一份、内容还没取回来时就打字回车：绝不能记到上一份头上
    real = c.logs_detail
    c.logs_detail = lambda *a: (time.sleep(0.9), real(*a))[1]
    try:
        n0 = len(json.load(open(marks, encoding='utf-8')))
        ui.click('#lg-recheck input')
        ui.b.type('3')
        ui.js("document.querySelector('#lg-rows .row:nth-child(6)').click()")      # 翻到第 1 份（离得远，没有提前取过，内容要 0.9 秒才回来）
        time.sleep(0.1)
        ui.b.key('Enter')
        locked = ui.js("document.querySelector('#lg-recheck').inert")
        time.sleep(0.4)
        check('[回评] 翻到另一份、内容还没回来：回评卡片锁住，这时按回车什么也不记', locked is True and len(json.load(open(marks, encoding='utf-8'))) == n0,
              '%s %s' % (locked, open(marks, encoding='utf-8').read()))
        check('[回评] 内容回来以后：卡片解锁，是新那一份的，框里是空的', ui.wait("!document.querySelector('#lg-recheck').inert && document.querySelector('#lg-title').textContent.includes('第 1 份')", 4)
              and ui.value('#lg-recheck input') == '', ui.value('#lg-recheck input'))
    finally:
        c.logs_detail = real
    # 点两下很快：只记一次、不报错
    ui.fill('#lg-recheck input', '9')
    ui.click('#lg-rc-add', clicks=2)
    time.sleep(0.5)
    check('[回评] 按钮快点两下：只记一次', json.load(open(marks, encoding='utf-8')).get('1|三-12', {}).get('score') == 9, open(marks, encoding='utf-8').read())
    # 回评筛选下撤销：不会自己跳走
    ui.click_text('#lg-chips', '回评')
    ui.wait("document.querySelector('#lg-chips .chip[data-k=recheck].active')", 2)
    time.sleep(0.5)
    t0 = ui.text('#lg-title')
    ui.click('#lg-rc-undo')
    time.sleep(1.6)
    check('[回评] 「回评」筛选下撤销：还停在这一份，没有自己跳到别的份', ui.text('#lg-title') == t0, '%s -> %s' % (t0, ui.text('#lg-title')))
    ui.click_text('#lg-chips', '回评')
    # 存不进去（文件被占着）：写明，不当成成功
    real_set = c.store.set_recheck

    def fail(*a):
        raise PermissionError(13, '文件被占用')
    c.store.set_recheck = fail
    try:
        ui.fill('#lg-recheck input', '11')
        ui.b.key('Enter')
        check('[回评] 存不进去：写明没能保存，打的字还在', ui.wait("document.querySelector('#lg-rc-msg').textContent.includes('没能保存')", 3) and ui.value('#lg-recheck input') == '11', ui.text('#lg-rc-msg'))
    finally:
        c.store.set_recheck = real_set


def refresh(ui):
    ui.wait("!document.querySelector('#lg-refresh').classList.contains('loading')", 3)
    ui.click('#lg-refresh')
    ui.wait("!document.querySelector('#lg-refresh').classList.contains('loading')", 5)


def test_images(ui, env):
    """原卷图：坏的、没了的、换了的"""
    c = env.core
    pick(ui, 'zhixue')
    ui.go('logs')
    recs = c.store.records('zhixue')
    ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % len(recs), 6)
    k = next(i for i, r in enumerate(recs) if r['images'] and i > 2)
    path = recs[k]['images'][0]
    good = open(path, 'rb').read()
    open(path, 'wb').write(b'this is not an image')
    ui.click('#lg-rows .row:nth-child(%d)' % (k + 1))
    check('[原卷图] 图坏了：写明读不出来', ui.wait("document.querySelector('#lg-pages .pg.bad') && document.querySelector('#lg-pages').textContent.includes('读不出来')", 4), ui.text('#lg-stage'))
    ui.shot('image_bad')
    ui.click('#lg-pages .pg')
    time.sleep(0.3)
    check('[原卷图] 坏图点了不弹大图', not ui.js("!!document.querySelector('.lightbox')"))
    open(path, 'wb').write(good)
    refresh(ui)
    check('[原卷图] 图恢复了，点「刷新」：显示出来', ui.wait("!document.querySelector('#lg-pages .pg.bad') && document.querySelector('#lg-pages img') && document.querySelector('#lg-pages img').naturalWidth > 0", 5))
    os.remove(path)
    refresh(ui)
    check('[原卷图] 图被删了，点「刷新」：写明没有存原卷图，列表里标“无图”', ui.wait("document.querySelector('#lg-msg').textContent.includes('没有存原卷图')", 5)
          and '无图' in ui.text('#lg-rows .row.sel'), ui.text('#lg-msg'))
    open(path, 'wb').write(good)
    refresh(ui)
    ui.wait("document.querySelector('#lg-pages img')", 4)


def test_lightbox(ui, env):
    c = env.core
    pick(ui, 'haoyuejuan')
    ui.go('logs')
    ui.wait("document.querySelector('#lg-stats').textContent.includes('阅小二')", 5)
    recs = c.store.records('haoyuejuan')
    ui.b.key('Home')
    k = next(i for i, r in enumerate(recs) if len(r['images']) == 2 and len(recs[i + 1]['images']) == 2)
    ui.click('#lg-rows .row:nth-child(%d)' % (k + 1))
    ui.logs_ready()
    n_listen = "(() => { window.__adds = 0; const f = window.addEventListener; window.addEventListener = function (...a) { if (a[0] === 'mousemove') window.__adds++; return f.apply(this, a); }; return 1; })()"
    ui.js(n_listen)
    ui.click('#lg-pages .pg')
    check('[大图] 打开；右边的分数和评语还露在外面', ui.wait("document.querySelector('.lightbox') && document.querySelector('.lightbox img').style.visibility === ''", 4)
          and ui.js("document.querySelector('.lightbox').getBoundingClientRect().right <= document.querySelector('.detail').getBoundingClientRect().left + 1"))
    ui.shot('lightbox_side')
    check('[大图] 第一页时「上一页」是灰的', ui.js("document.querySelector('#lb-prev').disabled") is True and ui.js("document.querySelector('#lb-next').disabled") is False)
    ui.b.key('ArrowLeft')
    check('[大图] 第一页按 ←：不绕到最后一页', '第 1 / 2 页' in ui.text('#lb-label'))
    ui.b.key('ArrowRight')
    ui.b.key('ArrowRight')
    check('[大图] 按到最后一页就停', '第 2 / 2 页' in ui.text('#lb-label') and ui.js("document.querySelector('#lb-next').disabled") is True)
    x, y = ui.js("(() => { const r = document.querySelector('#lb-canvas').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
    ui.b.wheel(x, y, -360)
    time.sleep(0.2)
    z = ui.text('#lb-pct')
    ui.b.click(x, y, clicks=2)
    check('[大图] 缩放过以后双击：变成原始大小 100%', ui.wait("document.querySelector('#lb-pct').textContent === '100%'", 2), z + ' -> ' + ui.text('#lb-pct'))
    ui.b.click(x, y, clicks=2)
    check('[大图] 100% 时再双击：回到适合窗口', ui.wait("document.querySelector('#lb-pct').textContent !== '100%'", 2), ui.text('#lb-pct'))
    ui.b.wheel(x, y, -240)
    time.sleep(0.2)
    z = ui.text('#lb-pct')
    ui.b.viewport(1400, 860)
    time.sleep(0.4)
    check('[大图] 自己缩放过以后改窗口大小：缩放不变', ui.text('#lb-pct') == z, z + ' -> ' + ui.text('#lb-pct'))
    ui.b.viewport(1500, 880)
    ui.b.key('ArrowDown')
    check('[大图] 按 ↓：换到下一篇，大图跟着换、回到第 1 页，右边的评语也是它的', ui.wait("document.querySelector('.lb-title').textContent.includes(%s)" % json.dumps(recs[k + 1]['code']), 4)
          and '第 1 / 2 页' in ui.text('#lb-label') and recs[k + 1]['code'] in ui.text('#lg-title'), ui.text('.lb-title'))
    ui.click('#lg-prev')
    check('[大图] 点右边的「上一份」：大图跟着换回去', ui.wait("document.querySelector('.lb-title').textContent.includes(%s)" % json.dumps(recs[k]['code']), 4), ui.text('.lb-title'))
    ui.b.key('Escape')
    check('[大图] Esc 关闭', ui.wait("!document.querySelector('.lightbox')", 2))
    for _ in range(6):
        ui.click('#lg-pages .pg')
        ui.wait("document.querySelector('.lightbox')", 2)
        ui.b.key('Escape')
        ui.wait("!document.querySelector('.lightbox')", 2)
    moved = ui.js("(() => { let n = 0; const o = Object.getOwnPropertyDescriptor(CSSStyleDeclaration.prototype, 'transform'); return window.__adds; })()")
    ui.b.mouse('mouseMoved', 400, 400, button='none', clicks=0)
    check('[大图] 开关 7 次：每次只挂一个拖动监听，关掉就摘掉', moved == 7, moved)
    ui.click('#lg-pages .pg')
    ui.wait("document.querySelector('.lightbox')", 2)
    ui.go('settings')
    check('[大图] 切到别的页：大图自动关掉', not ui.js("!!document.querySelector('.lightbox')"))


def test_clicks_and_keys(ui, env):
    """按钮按下慢一点、Tab、回车、右键、拖文件、中键"""
    b = ui.b
    pick(ui, 'haoyuejuan')
    ui.go('grade')
    write_fake_edge({})
    with env.hub.lock:
        env.hub.seen.clear()                # 扩展没装：「改卷」页上面的横条里有「装浏览器扩展」
    env.core.recheck_ext()
    check('（前提）上面的横条里有「装浏览器扩展」', ui.wait("document.querySelector('#g-need-ext')", 10))
    if ui.count('#g-need-ext'):
        c = b.center('#g-need-ext')
        b.mouse('mouseMoved', c[0], c[1], button='none', clicks=0)
        b.mouse('mousePressed', c[0], c[1])
        time.sleep(1.4)                     # 期间界面至少刷新了一次
        b.mouse('mouseReleased', c[0], c[1])
        check('[点按] 横条里的按钮：按住一秒多再松开，点击照样算', ui.wait("location.hash !== '#/grade'", 3), ui.js('location.hash'))
    ui.go('settings')
    ui.js("window.__n = [document.querySelector('#site-note a'), document.querySelector('#ai-save span'), document.querySelector('#g-site .avatar'), document.querySelector('#g-drop')]")
    time.sleep(2.2)
    check('[点按] 没有变化时，界面上的元素一直是同一个（刷新状态不重画）',
          ui.js("[document.querySelector('#site-note a'), document.querySelector('#ai-save span'), document.querySelector('#g-site .avatar'), document.querySelector('#g-drop')].every((x, i) => x && x === __n[i])"))

    # 对话框的键盘
    def ask(focus, key):
        ui.js("""(async () => { const m = await import('/lib.js'); window.__v = 'wait'; m.confirmBox({title: '测试', message: 'm', danger: true, ok: '关闭', cancel: '继续阅卷'}).then(v => { window.__v = v; }); return 1; })()""")
        ui.wait("document.querySelector('.modal')", 2)
        if focus:
            ui.js("[...document.querySelectorAll('.modal .m-foot button')].find(x => x.textContent === %s).focus()" % json.dumps(focus))
        b.key(key)
        time.sleep(0.25)
        v = ui.js("String(window.__v)")
        if ui.js("!!document.querySelector('.modal')"):
            b.key('Escape')
            time.sleep(0.2)
        return v
    check('[对话框] 焦点在「继续阅卷」上按回车：是取消，不是关闭', ask('继续阅卷', 'Enter') == 'false')
    check('[对话框] 一打开就按回车：确定', ask(None, 'Enter') == 'true')
    check('[对话框] Esc：取消', ask(None, 'Escape') == 'false')
    ui.js("""(async () => { const m = await import('/lib.js'); window.__v = 'wait'; m.confirmBox({title: '测试', message: 'm'}).then(v => { window.__v = v; }); return 1; })()""")
    ui.wait("document.querySelector('.modal')", 2)
    seen = []
    for _ in range(4):
        b.key('Tab')
        seen.append(ui.js("document.activeElement.textContent"))
    check('[对话框] Tab 只在对话框的按钮之间转', set(seen) == {'取消', '确定'}, seen)
    b.click(200, 200)
    time.sleep(0.2)
    check('[对话框] 点对话框外面：不会当成取消', ui.js("String(window.__v)") == 'wait' and ui.js("!!document.querySelector('.modal')"))
    b.key('ArrowRight')
    b.key('Escape')
    check('[对话框] 关掉以后，后面的界面又能点了', ui.wait("!document.querySelector('.modal') && !document.getElementById('app').inert", 2))

    # 右键菜单
    def rclick(sel, dx=None):
        """右键点一下。dx：离左边几个像素（要点在选中的文字上面，点在空白处浏览器会先把选中取消）"""
        c2 = b.center(sel)
        if dx is not None:
            c2 = [ui.js("document.querySelector(%s).getBoundingClientRect().left" % json.dumps(sel)) + dx, c2[1]]
        b.mouse('mousePressed', c2[0], c2[1], button='right')
        b.mouse('mouseReleased', c2[0], c2[1], button='right')
        time.sleep(0.15)
    ui.fill('#ai-key', '')
    H.CLIP['text'] = 'sk-menu-11112222\n'
    rclick('#ai-key')
    check('[右键] Key 框：弹出剪切 / 复制 / 粘贴 / 全选；空的时候只有粘贴能点', ui.text('.ctxmenu') == '剪切复制粘贴全选'
          and ui.js("[...document.querySelectorAll('.ctxmenu button')].map(x => x.disabled)") == [True, True, False, True], ui.text('.ctxmenu'))
    ui.shot('ctxmenu')
    ui.click_text('.ctxmenu', '粘贴')
    check('[右键] 粘贴：填进去了（去掉末尾的换行）', ui.wait("document.querySelector('#ai-key').value === 'sk-menu-11112222'", 2) and not ui.js("!!document.querySelector('.ctxmenu')"), ui.value('#ai-key'))
    ui.js("document.querySelector('#ai-key').select()")
    rclick('#ai-key')
    check('[右键] Key 遮着的时候：不给剪切、复制（免得泄露）', ui.js("[...document.querySelectorAll('.ctxmenu button')].map(x => x.disabled)") == [True, True, False, False])
    b.key('Escape')
    ui.wait("!document.querySelector('.ctxmenu')", 2)
    ui.fill('#ai-model', 'abc-model')
    ui.js("document.querySelector('#ai-model').setSelectionRange(0, 3)")
    rclick('#ai-model', 10)
    ui.click_text('.ctxmenu', '剪切')
    check('[右键] 模型框剪切：选中的进剪贴板、从框里去掉', until(lambda: H.CLIP['text'] == 'abc') and ui.wait("document.querySelector('#ai-model').value === '-model'", 2), ui.value('#ai-model'))
    ui.fill('#ai-model', '')
    core.say('右键测试第一行')
    core.say('右键测试第二行')
    ui.go('grade')
    ui.js("document.querySelector('#g-run').classList.add('open')")
    ui.wait("document.querySelector('#run-log').textContent.includes('右键测试第二行')", 4)
    ui.js("(() => { const l = [...document.querySelectorAll('#run-log .l')].slice(-2); const r = document.createRange(); r.setStart(l[0].firstChild.firstChild, 0); r.setEnd(l[1].lastChild.firstChild, 5); getSelection().removeAllRanges(); getSelection().addRange(r); l[1].scrollIntoView(); })()")
    rclick('#run-log .l:last-child .m', 12)
    ui.click_text('.ctxmenu', '复制')
    until(lambda: '右键测试' in H.CLIP['text'])
    lines = H.CLIP['text'].split('\n')
    check('[右键] 复制运行记录：一条一行', len(lines) == 2 and lines[0].endswith('右键测试第一行') and '系统' in lines[1], H.CLIP['text'])
    ui.js("getSelection().removeAllRanges()")
    rclick('#page-grade h1')
    check('[右键] 没有可复制的地方：什么也不弹', not ui.js("!!document.querySelector('.ctxmenu')"))

    # 拖文件、中键、Ctrl + 点
    p = os.path.join(H.SP, 'drop.txt')
    open(p, 'w').write('x')
    for t in ('dragEnter', 'dragOver', 'drop'):
        b.send('Input.dispatchDragEvent', {'type': t, 'x': 700, 'y': 400, 'data': {'items': [], 'files': [p], 'dragOperationsMask': 1}})
        time.sleep(0.05)
    time.sleep(0.5)
    check('[拖文件] 把文件拖进窗口：界面不会被换掉', ui.js('location.href').startswith('http://127.0.0.1') and ui.js("!!document.querySelector('#nav')"))
    check('[拖文件] 刚拖进来就松手：也当成放题目，不会在新窗口里打开那个文件', until(lambda: env.core.desk.store.all('d-'), 4) and not any('drop.txt' in t['url'] for t in b.send('Target.getTargets')['targetInfos']))
    time.sleep(0.5)
    for o in env.core.desk.store.all(''):
        env.core.desk.remove(o['id'])
    n_targets = len(b.send('Target.getTargets')['targetInfos'])
    c3 = b.center('#nav a[data-page=logs]')
    b.mouse('mousePressed', c3[0], c3[1], button='middle')
    b.mouse('mouseReleased', c3[0], c3[1], button='middle')
    b.mouse('mousePressed', c3[0], c3[1], modifiers=2)
    b.mouse('mouseReleased', c3[0], c3[1], modifiers=2)
    time.sleep(0.6)
    check('[链接] 中键、Ctrl + 点导航：不会另开一个浏览器窗口', len(b.send('Target.getTargets')['targetInfos']) == n_targets)
    ui.go('grade')


def test_settings_edges(ui, env, relay):
    """设置页容易出岔子的地方。进来之前：设置里已经存着一把能用的 Key"""
    ui.go('settings')
    real_test = aiconf.test_ai
    aiconf.test_ai = lambda *a, **kw: real_test(*a, **dict(kw, digits='4739'))
    res = lambda: ui.text('#ai-result')   # noqa: E731
    idle = "!document.querySelector('#ai-test').classList.contains('loading')"
    try:
        saved = saved_key()
        check('（前提）设置里存着一把 Key', bool(saved))
        relay.mode, relay.answer = 'ok', '4739'
        ui.fill('#ai-key', '')
        relay.hits.clear()
        ui.click('#ai-test')
        check('[Key] 框清空了点「测试」：提示先填 Key——不拿已经存着的那把去测（测完说“通过”，一保存就把 Key 清掉了）',
              ui.wait("document.querySelector('#ai-result').textContent.includes('先填好 API Key')", 4) and not relay.hits and saved_key() == saved, res())
        ui.fill('#ai-key', saved)
        # 测试的过程中清掉 Key 并回车保存：旧的测试结果不能再冒出来
        relay.delay = 1.2
        ui.click('#ai-test')
        ui.wait("document.querySelector('#ai-test.loading')", 2)
        ui.fill('#ai-key', '')
        ui.b.key('Enter')
        check('[Key] 测试还没完就清空 Key 回车：显示“已清除”，按钮恢复', ui.wait("document.querySelector('#ai-result').textContent.includes('已清除')", 4)
              and ui.js(idle) and ui.js("!document.querySelector('#ai-save').disabled"), res())
        time.sleep(3.0)
        check('[Key] 过一会儿，旧的测试结果没有冒出来盖掉它', '已清除' in res(), res())
        relay.delay = 0
        # 选模型：Key / 地址不对就直接说，不先弹空列表
        ui.fill('#ai-base', 'ht!tp://坏的')
        ui.fill('#ai-key', 'sk-x-1234567890')
        ui.click('#ai-pick')
        time.sleep(0.5)
        check('[选模型] 地址填得不对：直接提示，不弹列表', '接口地址' in res() and not ui.js("!!document.querySelector('.picker')"), res())
        ui.fill('#ai-base', relay.base)
        relay.mode = 'nolist'
        ui.click('#ai-pick')
        ui.wait("document.querySelector('.picker .p-msg')", 4)
        ui.b.type('有中文 的模型')
        ui.b.key('Enter')
        check('[选模型] 自己写的模型名不对：当场说，不关掉', ui.wait("document.querySelector('.picker').textContent.includes('模型名不对')", 3), ui.text('.picker'))
        ui.b.click(60, 400)
        check('[选模型] 点外面：关掉', ui.wait("!document.querySelector('.picker')", 2))
        relay.mode = 'ok'
        # 恢复
        ui.fill('#ai-key', saved)
        ui.fill('#ai-model', '')
        ui.click('#ai-save')
        ui.wait(idle + " && document.querySelector('#ai-result').textContent.includes('已保存')", 15)
        check('（恢复）Key 又存好了', saved_key() == saved, res())
    finally:
        aiconf.test_ai = real_test
        relay.delay, relay.mode = 0, 'ok'
    # 选文件夹的窗口开着的时候再点：不会开出第二个
    n0 = len(H.CALLS['pick'])
    gate = threading.Event()
    real_pick = env.dialogs.pick_folder
    env.dialogs.pick_folder = lambda *a: (H.CALLS['pick'].append(a), gate.wait(5), None)[2]
    try:
        ui.click('#dd-change', clicks=2)
        time.sleep(0.5)
        check('[存放位置] 「更改位置…」双击：只开一个选文件夹的窗口', len(H.CALLS['pick']) == n0 + 1, len(H.CALLS['pick']) - n0)
    finally:
        gate.set()
        env.dialogs.pick_folder = real_pick
    ui.wait("!document.querySelector('#dd-change').disabled", 3)
    # 打不开的文件夹：说一声
    real_dir = env.core.ext_dir
    env.core.ext_dir = os.path.join(H.SP, '没有这个文件夹')
    ui.go('ext')
    ui.click('#ext-open-dir')
    check('[扩展] 扩展文件夹没了，点「打开文件夹」：说一声', ui.wait("document.querySelector('.modal') && document.querySelector('.modal').textContent.includes('找不到扩展文件夹')", 3), ui.modal())
    ui.modal_click('知道了')
    env.core.ext_dir = real_dir
    real_set = core.clipboard_set
    core.clipboard_set = lambda t: False
    ui.click('#ext-copy-path')
    check('[扩展] 剪贴板被占着：不说“已复制”，提示再试', ui.wait("[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('没能复制'))", 3) and '已复制' not in ui.text('#ext-copied'))
    if ui.visible('#ext-open-edge'):
        ui.click('#ext-open-edge')
        check('[扩展] 剪贴板被占着时打开浏览器：提示自己输地址', ui.wait("document.querySelector('#ext-hint').textContent.includes('自己输入')", 3), ui.text('#ext-hint'))
    core.clipboard_set = real_set


def test_errors(ui, env):
    """出错的时候：日志读不出来、接口出错、网页出错"""
    c = env.core
    pick(ui, 'xinjiaoyu')
    ui.go('logs')
    n = len(c.store.records('xinjiaoyu'))
    ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % n, 6)
    src = os.path.join(H.DATA, '新教育', 'ai_grader_log.jsonl')
    with open(src, 'ab') as f:
        f.write(b'\xff\xfe\x00 half a line\n{"id": "bad-1", "points": "not a dict", "aiScore": 1}\n')
    check('[出错] 日志里有坏的字节、格式不对的一条：别的照常显示，坏的那条单独说明', ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % (n + 1), 6), rows_n(ui))
    real, calls = c.store.records, []

    def boom(*a, **k):
        calls.append(1)
        raise RuntimeError('日志读不了（测试）')
    c.store.records = boom
    log0 = run_log_text()
    with open(src, 'a', encoding='utf-8') as f:
        f.write('{"id": "x-2", "aiScore": 2}\n')
    check('[出错] 日志读不出来：标题下面写明', ui.wait("document.querySelector('#lg-stats').textContent.includes('读不出来')", 6), ui.text('#lg-stats'))
    k = len(calls)
    time.sleep(3.2)
    check('[出错] 读不出来时不会每秒重试一遍', len(calls) <= k + 1, '%d -> %d' % (k, len(calls)))
    check('[出错] 错误只往运行记录里写一次', run_log_text()[len(log0):].count('日志读不了（测试）') <= 2 and run_log_text()[len(log0):].count('Traceback') == 1,
          run_log_text()[len(log0):].count('Traceback'))
    c.store.records = real
    ui.click('#lg-refresh')
    check('[出错] 好了以后点「刷新」：恢复显示', ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % (n + 2), 6), rows_n(ui))
    # 接口出错：告诉用户、写进运行记录
    real_open = c.open_path

    def bad_open(*a):
        raise RuntimeError('打开出错（测试）')
    c.open_path = bad_open
    ui.click('#lg-folder')
    check('[出错] 点了按钮但后台出错：弹提示，不是没反应', ui.wait("[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('没有成功'))", 4))
    c.open_path = real_open
    ui.js("setTimeout(() => { throw new Error('界面出错测试 XYZ'); }, 0)")
    check('[出错] 网页里没接住的错：写进了运行记录', until(lambda: '界面出错测试 XYZ' in run_log_text()))
    del ui.b.errors[:]
    ui.b.console[:] = [x for x in ui.b.console if 'XYZ' not in x[1] and '500' not in x[1] and '没有成功' not in x[1]]


def run_log_text():
    p = core._run_log['path']
    return open(p, encoding='utf-8', errors='replace').read() if os.path.exists(p) else ''


def test_settings_race(ui, env):
    """设置文件被几个线程同时读、改、存：谁存的都不能丢"""
    import threading as th
    errs = []

    def work(k):
        for i in range(25):
            if not core.update_settings(lambda s, k=k, i=i: s.update({'race_%d' % k: i})):
                errs.append((k, i))
            core.load_settings()
    ts = [th.Thread(target=work, args=(k,)) for k in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    s = settings_file()
    check('[设置] 6 个线程同时改设置各 25 次：全都存上了，没有互相盖掉', not errs and all(s.get('race_%d' % k) == 24 for k in range(6)), '%s %s' % (errs[:3], {k: v for k, v in s.items() if k.startswith('race')}))

    def clean(d):
        for k in [x for x in d if x.startswith('race_')]:
            d.pop(k)
    core.update_settings(clean)


# =====================================================================
def test_first_run(ui, env):
    check('界面起来了：取到 boot、四个页面都建好了', ui.wait("window.yj && yj.boot && document.querySelector('#page-settings .tile') && document.querySelector('#lg-rows') && document.querySelector('#page-grade .tile')", 15))
    check('左上角和「关于」里的图标都显示出来了', ui.wait("[...document.querySelectorAll('.brand img, .about img')].filter(i => i.complete && i.naturalWidth > 0).length === 2", 5))
    check('首次使用：停在「改卷」页，先选一个阅卷网站', ui.js('location.hash') == '#/grade' and ui.has_class('#nav a[data-page=grade]', 'active') and '先选一个阅卷网站' in ui.text('#g-nosite') and ui.count('#g-nosite .tile') == 4, ui.text('#g-nosite'))
    check('首次使用：还没选网站，放题目那三步不出来，右上角也没有网站', not ui.visible('#g-drop') and not ui.visible('#g-site'))
    ui.shot('first_grade')
    ui.go('settings')
    check('首次使用：四个网站都没选中', ui.count('#page-settings .tile.selected') == 0 and ui.count('#page-settings .tile') == 4)
    check('首次使用：网站下面有琥珀色提示', ui.has_class('#site-note', 'warn') and '首次使用' in ui.text('#site-note'), ui.text('#site-note'))
    check('首次使用：左下角写“还没选阅卷网站”，「设置」旁边有琥珀色点',
          ui.text('#ss-t') == '还没选阅卷网站' and ui.has_class('#nav a[data-page=settings] .badge-dot', 'warn'), ui.text('#ss-t'))
    ui.shot('first_settings')
    ui.go('logs')
    check('首次使用：日志页是“还没有选择阅卷网站”的空状态', ui.visible('#lg-empty') and '还没有选择阅卷网站' in ui.text('#lg-empty') and not ui.visible('#lg-rows'))
    ui.shot('first_logs')


def test_pick_site(ui, env):
    ui.go('grade')
    ui.click('#g-nosite .tile[data-key=haoyuejuan]')
    check('在「改卷」页点「阅小二」：立即选中、写进设置文件', ui.wait("document.querySelector('#g-drop') && document.querySelector('#g-drop').getBoundingClientRect().height > 100", 4)
          and settings_file().get('platform') == 'haoyuejuan' and env.core.site == 'haoyuejuan', str(settings_file()))
    check('出来三步：放题目、放答案、开始阅卷；右上角是阅小二', ui.count('#page-grade .fs') == 3 and '阅小二' in ui.text('#g-site') and not ui.visible('#g-nosite'), ui.text('#g-site'))
    check('左下角变成“阅小二 · 服务未启动”', ui.wait("document.querySelector('#ss-t').textContent === '阅小二'", 3) and ui.text('#ss-s') == '服务未启动', ui.text('#ss-s'))
    check('上面的横条：还差 AI 接口、浏览器扩展两步', ui.wait("document.querySelector('#g-need-key') && document.querySelector('#g-need-ext')", 6) and '还差 2 步' in ui.text('#g-need'), ui.text('#g-need'))
    ui.shot('grade_picked')
    ui.click('#g-need-key')
    check('点「填 AI 接口」：跳到设置页，光标在 API Key 框里', ui.wait("location.hash === '#/settings' && document.activeElement && document.activeElement.id === 'ai-key'", 4), ui.js('document.activeElement && document.activeElement.id'))
    check('设置页：只有阅小二是选中的，写着“已选择「阅小二」”', ui.count('#page-settings .tile.selected') == 1 and ui.has_class('#page-settings .tile[data-key=haoyuejuan]', 'selected') and '已选择「阅小二」' in ui.text('#site-note'), ui.text('#site-note'))
    ui.shot('settings_picked')
    ui.js("document.querySelector('#site-note a').click()")
    check('点「去「改卷」页放题目」：回到改卷页', ui.wait("location.hash === '#/grade'", 3))
    core.update_settings(lambda d: d.update(ai={'key': 'sk-' + 'q' * 20}))      # 有 Key、没地址（比如从别的版本换过来的）
    check('有 Key、没有接口地址：横条里写“还差接口地址”', ui.wait("document.querySelector('#g-need').textContent.includes('还差接口地址')", 4), ui.text('#g-need'))
    ui.click('#g-need-key')
    check('点「填接口地址」：光标在接口地址框里', ui.wait("location.hash === '#/settings' && document.activeElement && document.activeElement.id === 'ai-base'", 4), ui.js('document.activeElement && document.activeElement.id'))
    core.update_settings(lambda d: d.update(ai={'base': 'https://api.example.com', 'key_enc': 'AAAA'}))     # 从别的电脑拷来的设置：解不开
    check('存着的 Key 在这台电脑上解不开：写明要重新填一次', ui.wait("document.querySelector('#ai-hint').textContent.includes('解不开')", 4) and ui.has_class('#ai-hint', 'warn'), ui.text('#ai-hint'))
    ui.go('grade')
    check('…横条里也写要重新填', ui.wait("document.querySelector('#g-need').textContent.includes('要重新填')", 4), ui.text('#g-need'))
    core.update_settings(lambda d: (d.pop('ai'), d)[1])
    # 右上角换网站
    ui.click('#g-site')
    check('右上角的网站：点开是四个网站的小菜单', ui.wait("document.querySelectorAll('.pop .pop-i').length === 4", 2) and ui.has_class('.pop .pop-i:nth-child(3)', 'on'), ui.text('.pop'))
    ui.b.key('Escape')
    check('…Esc 收起来', ui.wait("!document.querySelector('.pop')", 2))
    ui.click('#g-site')
    ui.b.click(700, 600)
    check('…点别处也收起来', ui.wait("!document.querySelector('.pop')", 2))
    ui.click('#g-site')
    ui.click('.pop .pop-i:nth-child(2)')
    check('…点智学网：换过去', ui.wait("document.querySelector('#g-site').textContent.includes('智学网')", 4) and env.core.site == 'zhixue')
    ui.click('#g-site')
    ui.click('.pop .pop-i:nth-child(3)')
    check('…再换回阅小二', ui.wait("document.querySelector('#g-site').textContent.includes('阅小二')", 4) and env.core.site == 'haoyuejuan')


def test_logs(ui, env):
    c = env.core
    ui.go('logs')
    check('日志页：阅小二 646 篇，统计行写着最低最高分', ui.wait("document.querySelectorAll('#lg-rows .row').length === 646", 8) and '共 646 份' in ui.text('#lg-stats')
          and '最高' in ui.text('#lg-stats'), ui.text('#lg-stats'))
    check('日志页：空状态卡片藏起来了', not ui.visible('#lg-empty'))
    recs = c.store.records('haoyuejuan')
    first = recs[0]
    check('默认选中最新的一篇，右边是它的密号和分数', ui.wait("document.querySelector('#lg-pos').textContent.startsWith('1 / 646')", 4)
          and first['code'] in ui.text('#lg-title') and ui.text('#lg-score').startswith(core.fmt_score(first['ai'])), ui.text('#lg-title'))
    check('原卷图都加载出来了（%d 张）' % len(first['images']), ui.logs_ready() and ui.count('#lg-pages img') == len(first['images']))
    sizes = ui.js("[...document.querySelectorAll('#lg-pages img')].map(i => { const r = i.getBoundingClientRect(); return [r.width, r.height]; })")
    stage = ui.js("(() => { const r = document.querySelector('#lg-stage').getBoundingClientRect(); return [r.width, r.height]; })()")
    check('原卷图完整放在中间那块里（不超出）', sizes and all(w <= stage[0] and h <= stage[1] for w, h in sizes), '%s 放在 %s' % (sizes, stage))
    check('AI 给分项没有多出“null”之类的字', 'null' not in ui.text('#lg-items') and 'undefined' not in ui.text('#page-logs'), ui.text('#lg-items'))
    check('「上一份」在第一篇时是灰的', ui.js("document.querySelector('#lg-prev').disabled") is True)
    unread0 = ui.js("+document.querySelector('#lg-chips .chip:nth-child(2) b').textContent")
    check('看过的那篇：蓝点没了，「未读」计数是 645', unread0 == 645 and not ui.has_class('#lg-rows .row.sel', 'unread'), unread0)
    ui.shot('logs_haoyuejuan')

    ui.b.key('ArrowRight')
    check('按 →：到第 2 篇', ui.wait("document.querySelector('#lg-pos').textContent.startsWith('2 / 646') && document.querySelector('#lg-title').textContent.includes(%s)" % json.dumps(recs[1]['code']), 3),
          ui.text('#lg-pos'))
    ui.b.key('ArrowDown')
    check('按 ↓：到第 3 篇', ui.wait("document.querySelector('#lg-pos').textContent.startsWith('3 / 646')", 3), ui.text('#lg-pos'))
    ui.b.key('End')
    check('按 End：到最后一篇', ui.wait("document.querySelector('#lg-pos').textContent.startsWith('646 / 646')", 3) and ui.js("document.querySelector('#lg-next').disabled") is True,
          ui.text('#lg-pos'))
    ui.b.key('Home')
    check('按 Home：回到第一篇', ui.wait("document.querySelector('#lg-pos').textContent.startsWith('1 / 646')", 3), ui.text('#lg-pos'))
    ui.click('#lg-next')
    check('点「下一份」：到第 2 篇', ui.wait("document.querySelector('#lg-pos').textContent.startsWith('2 / 646')", 3))
    ui.click('#lg-rows .row:nth-child(6)')
    check('点列表第 6 行：右边换成它', ui.wait("document.querySelector('#lg-pos').textContent.startsWith('6 / 646') && document.querySelector('#lg-title').textContent.includes(%s)" % json.dumps(recs[5]['code']), 3))
    seen_ids = {recs[i]['id'] for i in (0, 1, 2, 5, 645)}
    time.sleep(2.6)
    vp = c.store.viewed_path('haoyuejuan')
    saved = set(json.load(open(vp, encoding='utf-8')).get('ids') or []) if os.path.exists(vp) else set()
    check('看过的几篇存进了“已读”文件（隔一会儿自动存）', seen_ids <= saved, '%d / %d' % (len(seen_ids & saved), len(seen_ids)))

    # 搜索：打字只筛列表，不换正在看的这一份、不乱标"看过"；回车才看找到的第一份
    unread1 = ui.text('#lg-chips .chip[data-k=unread] b')
    ui.click('#lg-search')
    ui.b.type(recs[40]['code'])
    check('搜密号：列表只剩那一篇；右边还是刚才在看的那篇，未读数没变', ui.wait("document.querySelectorAll('#lg-rows .row').length === 1", 3)
          and recs[5]['code'] in ui.text('#lg-title') and ui.text('#lg-pos') == '– / 1' and ui.text('#lg-chips .chip[data-k=unread] b') == unread1,
          '%s | %s | %s' % (ui.text('#lg-title'), ui.text('#lg-pos'), ui.text('#lg-chips')))
    ui.b.key('Enter')
    check('回车：右边换成找到的那一篇，光标离开搜索框', ui.wait("document.querySelector('#lg-title').textContent.includes(%s)" % json.dumps(recs[40]['code']), 3)
          and ui.text('#lg-pos') == '1 / 1' and ui.js("document.activeElement !== document.querySelector('#lg-search')"), ui.text('#lg-title'))
    ui.click('#lg-search')
    ui.b.key('ArrowRight')
    time.sleep(0.3)
    check('在搜索框里按 → 不翻页（光标在框里移动）', ui.text('#lg-pos') == '1 / 1', ui.text('#lg-pos'))
    ui.fill('#lg-search', '第 %d 篇' % 3 if False else '没有这种东西xyz')
    check('搜不到：列表写“没有符合条件的”，右边还是刚才那篇', ui.wait("getComputedStyle(document.querySelector('.ll-empty')).display !== 'none'", 3)
          and '没有符合条件的' in ui.text('.ll-empty') and recs[40]['code'] in ui.text('#lg-title'), ui.text('.ll-empty'))
    ui.click('.ll-head .clear')
    check('点搜索框里的 ×：清空，列表恢复，右边还是刚才那篇', ui.wait("document.querySelectorAll('#lg-rows .row').length === 646", 3) and ui.value('#lg-search') == ''
          and recs[40]['code'] in ui.text('#lg-title') and ui.text('#lg-pos') == '41 / 646', ui.text('#lg-pos'))
    t12 = next(r for r in recs if r['title'])['title'].strip('《》')[:6]
    ui.fill('#lg-search', ' '.join(t12))
    n12 = sum(1 for r in recs if t12 in (r['title'] or ''))
    check('搜题目，字中间有空格也找得到（%d 篇）' % n12, ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % n12, 3), ui.count('#lg-rows .row'))
    ui.b.key('Escape')
    check('搜索框里按 Esc：先清空', ui.wait("document.querySelectorAll('#lg-rows .row').length === 646", 3) and ui.value('#lg-search') == '')
    ui.js("document.activeElement.blur()")
    ui.click_text('#lg-chips', '需留意')
    n_flag = sum(1 for r in recs if r['flag'])
    check('点「需留意」：只剩带提醒的 %d 篇，右边有琥珀色提醒' % n_flag, ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % n_flag, 3)
          and ui.visible('#lg-flag'), ui.count('#lg-rows .row'))
    ui.shot('logs_flag_filter')
    ui.click_text('#lg-chips', '未读')
    n_unread = ui.js("+document.querySelector('#lg-chips .chip.active b').textContent")
    check('点「未读」：列表里都是没看过的（打开的这篇刚标成已读）', ui.wait("document.querySelector('#lg-chips .chip.active').textContent.startsWith('未读')", 3)
          and ui.count('#lg-rows .row') == n_unread + 1, '%s 行 / 未读 %s' % (ui.count('#lg-rows .row'), n_unread))
    ui.click_text('#lg-chips', '未读')
    check('再点一下「未读」：恢复成全部', ui.wait("document.querySelectorAll('#lg-rows .row').length === 646", 3) and ui.has_class('#lg-chips .chip[data-k=all]', 'active'))

    # 隐藏列表
    ui.click('#lg-toggle')
    check('点「隐藏列表」：列表收起，按钮变「显示列表」', ui.wait("document.querySelector('.logs-body.nolist')", 2) and ui.text('#lg-toggle') == '显示列表')
    ui.logs_ready()
    ui.shot('logs_nolist')
    ui.click('#lg-toggle')
    check('再点：列表回来', ui.wait("!document.querySelector('.logs-body.nolist')", 2) and ui.text('#lg-toggle') == '隐藏列表')

    # 看大图
    ui.b.key('Home')
    ui.wait("document.querySelector('#lg-pos').textContent.startsWith('1 / ') && document.querySelector('#lg-title').textContent.includes(%s)" % json.dumps(recs[0]['code']), 4)
    time.sleep(0.4)
    ui.logs_ready()
    ui.click('#lg-pages img')
    check('点原卷：打开大图', ui.wait("document.querySelector('.lightbox img') && document.querySelector('.lightbox img').complete", 4))
    ui.wait("document.querySelector('.lightbox img').style.visibility === ''", 3)
    pct0 = ui.text('#lb-pct')
    ui.click_text('.lightbox .lb-bar', '原始大小')
    check('点「原始大小」：100%', ui.wait("document.querySelector('#lb-pct').textContent === '100%'", 2), pct0)
    ui.b.key('ArrowRight')
    check('大图里按 →：换到第 2 页', ui.wait("document.querySelector('.lightbox .lb-bar').textContent.includes('第 2 / 2 页')", 2))
    ui.b.wheel(700, 450, -240)
    time.sleep(0.2)
    ui.shot('lightbox')
    ui.b.key('ArrowLeft')
    pos = ui.text('#lg-pos')
    check('大图里按 ←/→ 只换页，不换卷子', pos.startswith('1 / 646'), pos)
    ui.b.key('Escape')
    check('按 Esc：关掉大图', ui.wait("!document.querySelector('.lightbox')", 2))

    # 新的一篇进来：自动刷新，选中的不变
    src = os.path.join(H.DATA, '阅小二', 'haoyuejuan_log.jsonl')
    ui.click('#lg-rows .row:nth-child(4)')
    ui.wait("document.querySelector('#lg-pos').textContent.startsWith('4 / 646')", 3)
    cur_code = recs[3]['code']
    lines = open(src, encoding='utf-8').read().splitlines()
    e = json.loads(lines[-1])
    e.update({'id': 'new-test-entry', 'secret': '99999999', 'time': '2026-11-29 10:00:00', 'aiScore': 52, 'finalScore': 52})
    with open(src, 'a', encoding='utf-8') as f:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')
    check('阅卷记录多了一篇：列表自动刷新成 647 篇，新的一篇在最上面、是未读', ui.wait("document.querySelectorAll('#lg-rows .row').length === 647", 6)
          and '99999999' in ui.text('#lg-rows .row:nth-child(1)') and ui.has_class('#lg-rows .row:nth-child(1)', 'unread'), ui.count('#lg-rows .row'))
    check('刷新后右边还是刚才在看的那篇', cur_code in ui.text('#lg-title') and ui.text('#lg-pos').startswith('5 / 647'), ui.text('#lg-pos'))

    ui.click('#lg-folder')
    check('点「打开记录文件夹」：打开的是阅小二的记录文件夹', until(lambda: H.CALLS['startfile'][-1:] == [c.store.folder_dir('haoyuejuan')]),
          str(H.CALLS['startfile'][-1:]))


def test_other_sites(ui, env):
    for key, name, unit in (('zhixue', '智学网', '份'), ('xinjiaoyu', '新教育', '份')):
        ui.go('settings')
        ui.click('#page-settings .tile[data-key=%s]' % key)
        ui.wait("document.querySelector('#page-settings .tile[data-key=%s].selected')" % key, 3)
        ui.go('logs')
        n = len(env.core.store.records(key))
        check('换到%s：日志页是它的 %d %s' % (name, n, unit), ui.wait("document.querySelector('#lg-stats').textContent.includes('%s · 共 %d')" % (name, n), 6)
              and ui.count('#lg-rows .row') == n, ui.text('#lg-stats'))
        check('%s：没有「回评」卡片和筛选' % name, not ui.visible('#lg-recheck') and not ui.visible('#lg-chips .chip[data-k=recheck]'))
        if key == 'zhixue':
            ui.logs_ready()
            check('智学网：AI 给分是每个空的 ✓/✗', ui.count('#lg-items .item') >= 2 and ('✓' in ui.text('#lg-items') or '✗' in ui.text('#lg-items')), ui.text('#lg-items'))
        ui.shot('logs_' + key)


def test_recheck(ui, env):
    c = env.core
    store = c.store
    ui.go('settings')
    ui.click('#page-settings .tile[data-key=ai2k12]')
    ui.wait("document.querySelector('#page-settings .tile[data-key=ai2k12].selected')", 3)
    ui.go('logs')
    check('只有实验：3 份记录，有「回评」筛选和「人工审核（回评）」卡片', ui.wait("document.querySelectorAll('#lg-rows .row').length === 3", 6)
          and '回评' in ui.text('#lg-chips') and ui.visible('#lg-recheck'), ui.count('#lg-rows .row'))
    ui.shot('logs_ai2k12_first')
    check('第 3 份（还没提交分数）：输入框和按钮是灰的，写明直接在网页上判分', ui.js("document.querySelector('#lg-recheck input').disabled") is True
          and '还没有提交过分数' in ui.text('#lg-recheck'), ui.text('#lg-recheck'))
    ui.b.key('End')
    check('第 1 份：现在提交 5 分', ui.wait("document.querySelector('#lg-recheck').textContent.includes('现在提交 5 分')", 3), ui.text('#lg-recheck'))
    marks = store.recheck_paths('ai2k12')[0]
    for txt, want in (('99', '0～15 的整数'), ('abc', '0～15 的整数'), ('', '还没有填分数')):
        ui.fill('#lg-recheck input', txt)
        ui.click_text('#lg-recheck', '加入回评')
        check('回评填 %r：提示“%s”，不写标记' % (txt, want), ui.wait("document.querySelector('#lg-recheck .rc-msg').textContent.includes(%s)" % json.dumps(want), 3)
              and not os.path.exists(marks), ui.text('#lg-recheck .rc-msg'))
    ui.fill('#lg-recheck input', '5')
    ui.b.key('Enter')
    check('填的和现在提交的一样（5）：提示不用回评', ui.wait("document.querySelector('#lg-recheck .rc-msg').textContent.includes('和现在提交的分数一样')", 3)
          and not os.path.exists(marks), ui.text('#lg-recheck .rc-msg'))
    ui.fill('#lg-recheck input', '9')
    ui.b.key('Enter')
    check('填 9 回车：加入回评队列（标记文件写了 9 分）、卡片写“在回评队列里”、列表那行标“回评中”',
          ui.wait("document.querySelector('#lg-recheck').textContent.includes('在回评队列里')", 3) and os.path.exists(marks)
          and json.load(open(marks, encoding='utf-8')).get('1|三-12', {}).get('score') == 9 and '回评中' in ui.text('#lg-rows .row.sel'), ui.text('#lg-recheck'))
    check('「回评」筛选计数变成 1', ui.wait("document.querySelector('#lg-chips').textContent.includes('回评1')", 3), ui.text('#lg-chips'))
    ui.shot('logs_ai2k12_queued')
    ui.click_text('#lg-recheck', '撤销')
    check('点「撤销」：标记删掉，卡片回到可以填', ui.wait("document.querySelector('#lg-recheck').textContent.includes('现在提交 5 分')", 3)
          and '1|三-12' not in json.load(open(marks, encoding='utf-8')), ui.text('#lg-recheck'))
    # 回评做完了（转发程序写结果文件）
    ui.fill('#lg-recheck input', '8')
    ui.b.key('Enter')
    ui.wait("document.querySelector('#lg-recheck').textContent.includes('在回评队列里')", 3)
    at = json.load(open(marks, encoding='utf-8'))['1|三-12']['at']
    done = store.recheck_paths('ai2k12')[1]
    with open(done, 'w', encoding='utf-8') as f:
        json.dump({'1|三-12': {'state': 'done', 'markAt': at, 'doneAt': '2026-11-29 10:01:02', 'note': ''}}, f)
    check('转发程序回评完：卡片自动变成“已回评：平台里改成了 8 分”，按钮「再改一次」',
          ui.wait("document.querySelector('#lg-recheck').textContent.includes('已回评：平台里改成了 8 分')", 6) and '再改一次' in ui.text('#lg-recheck'),
          ui.text('#lg-recheck'))
    ui.shot('logs_ai2k12_done')
    with open(done, 'w', encoding='utf-8') as f:
        json.dump({'1|三-12': {'state': 'failed', 'markAt': at, 'doneAt': '', 'note': '页面上找不到这一份'}}, f)
    check('回评失败：卡片写原因，有「重试」和「撤销」', ui.wait("document.querySelector('#lg-recheck').textContent.includes('页面上找不到这一份')", 6)
          and '重试' in ui.text('#lg-recheck') and '撤销' in ui.text('#lg-recheck'), ui.text('#lg-recheck'))
    ui.click_text('#lg-recheck', '撤销')
    ui.wait("document.querySelector('#lg-recheck').textContent.includes('现在提交 5 分')", 3)


def test_settings_ai(ui, env, relay):
    ui.go('settings')
    real_test = aiconf.test_ai
    aiconf.test_ai = lambda *a, **kw: real_test(*a, **dict(kw, digits='4739'))   # 测试图上的数字固定下来，假中转站才“读”得对
    try:
        res = lambda: ui.text('#ai-result')   # noqa: E731
        lvl = lambda: ui.js("document.querySelector('#ai-result').className")   # noqa: E731
        idle = "document.querySelector('#ai-test') && !document.querySelector('#ai-test').classList.contains('loading')"
        ui.fill('#ai-key', '')
        ui.click('#ai-test')
        check('没有预先填好的地址：地址框是空的，写着要填什么样的', ui.value('#ai-base') == '' and 'https://api.example.com' in ui.js("document.querySelector('#ai-base').placeholder"), ui.value('#ai-base'))
        check('没填 Key 就点「测试」：提示先填 Key，不发请求', ui.wait("document.querySelector('#ai-result').textContent.includes('先填好 API Key')", 4) and not relay.hits, res())

        key1 = 'sk-test-AAAA1111BBBB2222'
        ui.fill('#ai-key', key1)
        for sel, what in (('#ai-save', '保存'), ('#ai-test', '测试'), ('#ai-pick', '选择…')):
            ui.click(sel)
            check('填了 Key、没填接口地址，点「%s」：提示先填地址，不存、不发请求' % what, ui.wait("document.querySelector('#ai-result').textContent.includes('先填接口地址')", 4)
                  and not relay.hits and not settings_file().get('ai') and not ui.js("!!document.querySelector('.modal')"), res())
        ui.fill('#ai-key', '  “%s”  ' % key1)
        ui.fill('#ai-base', relay.base + '/v1/')
        relay.answer = '0000'
        ui.click('#ai-save')
        check('点「保存」：存进设置的是清理过的 Key 和地址（默认模型不写）', ui.wait("document.querySelector('#ai-key').value === %s" % json.dumps(key1), 4)
              and sorted(settings_file().get('ai') or {}) == ['base', 'key_enc'] and saved_key() == key1 and settings_file()['ai']['base'] == relay.base, str(sorted(settings_file().get('ai') or {})))
        check('设置文件里的 Key 是加密过的：文件里找不到明文', key1 not in open(os.path.join(H.SETTINGS, 'settings.json'), encoding='utf-8').read())
        check('保存后顺便测一遍：没读对测试图 → 琥珀色“已保存，但测试没通过”', ui.wait(idle + " && document.querySelector('#ai-result').textContent.includes('已保存，但测试没通过')", 15)
              and 'warn' in lvl(), res())
        check('左边提示变成“已保存 · 阅卷用 %s”' % aiconf.DEFAULT_MODEL, ui.wait("document.querySelector('#ai-hint').textContent === '已保存 · 阅卷用 %s'" % aiconf.DEFAULT_MODEL, 3),
              ui.text('#ai-hint'))
        ui.shot('settings_ai_blind')
        relay.answer = '4739'
        relay.hits.clear()
        relay.delay = 0.8
        ui.click('#ai-test')
        check('测试时按钮转圈、「保存」点不了', ui.wait("document.querySelector('#ai-test.loading') && document.querySelector('#ai-save').disabled", 2))
        ui.shot('settings_ai_testing')
        relay.delay = 0
        check('点「测试」：测试通过（绿色），写着 Key 有效、能用能看图', ui.wait(idle + " && document.querySelector('#ai-result').textContent.includes('测试通过')", 15)
              and 'ok' in lvl() and '能看图' in res(), res())
        check('测试请求带的是刚填的 Key、默认模型', set(relay.auths('POST')) == {'Bearer ' + key1} and relay.chats()[-1]['model'] == aiconf.DEFAULT_MODEL, str(relay.auths('POST')))
        ui.shot('settings_ai_ok')
        n = len(relay.hits)
        ui.click('#ai-save')
        check('测过再「保存」：不再重测，写明刚才测试过', ui.wait("document.querySelector('#ai-result').textContent.includes('刚才测试过')", 3) and len(relay.hits) == n, res())
        check('保存后右下角弹出提示条', ui.wait("document.querySelector('.toast')", 2))

        # 选模型
        ui.click('#ai-pick')
        check('点「选择…」：弹出模型列表，3 个模型', ui.wait("document.querySelectorAll('.picker .p-item').length === 3", 5), ui.count('.picker .p-item'))
        cur = ui.js("[...document.querySelectorAll('.picker .p-item')].find(e => e.dataset.model === %s).textContent" % json.dumps(aiconf.DEFAULT_MODEL))
        check('正在用的模型标着“正在使用”“测过 · 能看图”', '正在使用' in cur and '测过 · 能看图' in cur, cur)
        ui.shot('picker')
        ui.b.key('ArrowDown')
        ui.b.key('Enter')
        check('↓ 再回车：选了下一个模型（gpt-6-luna），提示去测试', ui.wait("!document.querySelector('.picker')", 2) and ui.value('#ai-model') == 'gpt-6-luna'
              and '选了 gpt-6-luna' in res(), ui.value('#ai-model'))
        ui.click('#ai-pick')
        ui.wait("document.querySelectorAll('.picker .p-item').length === 3", 5)
        ui.b.type('qwen')
        check('搜 qwen：只剩一个', ui.wait("document.querySelectorAll('.picker .p-item').length === 1", 2))
        ui.b.key('Enter')
        check('回车：选中 Qwen-VL-Max', ui.wait("!document.querySelector('.picker')", 2) and ui.value('#ai-model') == 'Qwen-VL-Max', ui.value('#ai-model'))
        ui.click('#ai-pick')
        ui.wait("document.querySelector('.picker .p-item')", 5)
        ui.b.key('Escape')
        check('按 Esc：关掉，不改模型', ui.wait("!document.querySelector('.picker')", 2) and ui.value('#ai-model') == 'Qwen-VL-Max')
        relay.mode = 'nolist'
        ui.click('#ai-pick')
        check('接口不给模型列表：写明可以直接写模型名', ui.wait("document.querySelector('.picker .p-msg') && document.querySelector('.picker').textContent.includes('直接在上面的框里写模型名')", 5),
              ui.text('.picker'))
        ui.shot('picker_nolist')
        ui.b.type('my-model-1')
        ui.b.key('Enter')
        check('写模型名回车：用它', ui.wait("!document.querySelector('.picker')", 2) and ui.value('#ai-model') == 'my-model-1', ui.value('#ai-model'))
        relay.mode = 'badkey'
        ui.click('#ai-test')
        check('Key 不对：测试结果是红色、写着 Key 的问题', ui.wait(idle + " && document.querySelector('#ai-result').textContent.includes('测试没通过')", 15)
              and ('err' in lvl() or 'warn' in lvl()), res())
        ui.shot('settings_ai_badkey')
        relay.mode = 'ok'

        # 粘贴、显示
        H.CLIP['text'] = 'Bearer sk-paste-12345678'
        ui.click('#ai-paste')
        check('点「粘贴」：去掉 Bearer，填进 Key 框，提示去测试', ui.wait("document.querySelector('#ai-key').value === 'sk-paste-12345678'", 3) and '已粘贴' in res(), ui.value('#ai-key'))
        H.CLIP['text'] = '这不是 key'
        ui.click('#ai-paste')
        check('剪贴板里是中文：不填，提示重新复制', ui.wait("document.querySelector('#ai-result').textContent.includes('请重新复制')", 3) and ui.value('#ai-key') == 'sk-paste-12345678')
        H.CLIP['text'] = '“Bearer sk-quoted-87654321” \n'
        ui.click('#ai-paste')
        check('剪贴板里带引号、Bearer、换行的：照样清理好填进去', ui.wait("document.querySelector('#ai-key').value === 'sk-quoted-87654321'", 3), ui.value('#ai-key'))
        ui.click('#ai-show')
        check('点「显示」：Key 看得见，按钮变「隐藏」', ui.js("document.querySelector('#ai-key').type") == 'text' and ui.text('#ai-show') == '隐藏')
        ui.click('#ai-show')
        check('再点：遮住', ui.js("document.querySelector('#ai-key').type") == 'password' and ui.text('#ai-show') == '显示')

        # 清掉 Key
        ui.fill('#ai-key', '')
        ui.fill('#ai-model', '')
        ui.click('#ai-save')
        check('Key 清空再保存：已清除，写明没有 Key 就不能阅卷', ui.wait("document.querySelector('#ai-result').textContent.includes('没有 API Key 就不能阅卷')", 3)
              and 'key' not in json.dumps(settings_file().get('ai') or {}) and 'warn' in lvl(), res())
        check('清除以后：左边提示还没有填 Key，「设置」旁边有琥珀色点', ui.wait("document.querySelector('#ai-hint').textContent.includes('还没有填 AI 的 API Key')", 3)
              and ui.has_class('#nav a[data-page=settings] .badge-dot', 'warn'), ui.text('#ai-hint'))
        # 恢复成能用的（后面启动服务要用）
        ui.fill('#ai-key', key1)
        ui.fill('#ai-base', relay.base)
        ui.click('#ai-save')
        ui.wait(idle + " && document.querySelector('#ai-result').textContent.includes('已保存')", 15)
        check('重新填好 Key 保存：测试通过', 'ok' in lvl(), res())
    finally:
        aiconf.test_ai = real_test


def test_data_dir_and_diag(ui, env):
    ui.go('settings')
    check('没改过存放位置：不会说“重启后生效”', '重启' not in ui.text('#dd-note'), ui.text('#dd-note'))
    newdir = os.path.join(H.SP, 'newdata')
    env.dialogs.folder = newdir
    ui.click('#dd-change')
    check('「更改位置…」选了文件夹：弹窗写明重启后生效', ui.wait("document.querySelector('.modal')", 3) and '重启软件后生效' in ui.modal(), ui.modal())
    ui.shot('datadir_saved')
    ui.modal_click('知道了')
    check('设置里存的是选的文件夹下的「阅卷记录」，界面上换成新位置、写明重启后生效', settings_file().get('data_dir') == os.path.join(newdir, '阅卷记录')
          and ui.wait("document.querySelector('#dd-note').textContent.includes('重启软件后生效')", 3) and ui.text('#dd-path') == os.path.join(newdir, '阅卷记录'), ui.text('#dd-note'))
    env.dialogs.folder = None
    ui.click('#dd-change')
    time.sleep(0.6)
    check('选文件夹时点了取消：什么也不弹', not ui.visible('.modal'))
    ui.click('#dd-reset')
    check('「恢复默认」：弹窗写明恢复了默认位置', ui.wait("document.querySelector('.modal')", 3) and '已恢复默认' in ui.modal(), ui.modal())
    ui.modal_click('知道了')
    check('设置里不再有 data_dir', 'data_dir' not in settings_file())
    ui.click('#dd-reset')
    check('已经是默认再点：只弹一个提示条', ui.wait("[...document.querySelectorAll('.toast')].some(t => t.textContent.includes('已经是默认'))", 3) and not ui.visible('.modal'))
    ui.click('#dd-open')
    check('「打开文件夹」：打开阅卷记录文件夹', until(lambda: H.CALLS['startfile'][-1:] == [env.core.data_root]), str(H.CALLS['startfile'][-1:]))

    dest = os.path.join(H.SP, 'diag_test.zip')
    if os.path.exists(dest):
        os.remove(dest)
    env.dialogs.save = dest
    core.emit('智学网', '10:00:00 进度 7/630  AI 5 分（一致）  DeepSeek[12:老师看不到的诊断测试✓]')
    ui.click('#diag-btn')
    check('「导出诊断信息…」：弹窗写明存到哪了', ui.wait("document.querySelector('.modal') && document.querySelector('.modal').textContent.includes('已导出')", 20)
          and dest in ui.modal(), ui.modal())
    ok = os.path.exists(dest)
    names = zipfile.ZipFile(dest).namelist() if ok else []
    check('诊断包真的生成了，里面有说明', ok and any(n.endswith('.txt') for n in names), str(names))
    if ok:
        blob = b''.join(zipfile.ZipFile(dest).read(n) for n in names)
        check('诊断包里没有存着的 Key（明文、加密过的都没有）', saved_key().encode() not in blob and settings_file()['ai']['key_enc'].encode() not in blob)
        check('诊断包的运行记录里没有某一份卷子的内容', '老师看不到的诊断测试' not in blob.decode('utf-8', 'replace') and '这里不带' in blob.decode('utf-8', 'replace'))
        check('诊断包里没有 API Key', b'sk-test-AAAA1111BBBB2222' not in blob)
    ui.shot('diag_done')
    ui.modal_click('知道了')
    env.dialogs.save = None
    ui.click('#diag-btn')
    time.sleep(0.8)
    check('另存为时点了取消：什么也不弹，按钮恢复', not ui.visible('.modal') and ui.text('#diag-btn') == '导出诊断信息…')


def test_clean(ui, env):
    """清理阅卷记录：看到的数字和删掉的一样；只删选中的网站、那段日子的；运行中的不让清；别的文件不碰"""
    import fake_data
    c = env.core
    fake_data.write(H.DATA, ['xinjiaoyu', 'zhixue', 'haoyuejuan'])
    shot_dir = lambda name, sub: sorted(os.listdir(os.path.join(H.DATA, name, sub)))   # noqa: E731
    count = lambda k: len(c.store.records(k))   # noqa: E731
    mine = os.path.join(H.DATA, '智学网', '我的成绩表.xlsx')
    open(mine, 'wb').write(b'PK my own file')
    pick(ui, 'zhixue')
    ui.go('settings')

    def open_clean():
        ui.click('#rec-clean')
        return ui.wait("document.querySelectorAll('#cl-sites .ck-row').length === 4 && !document.querySelector('#cl-sites .skel')", 8)
    row = lambda k: ui.text('#cl-sites .ck-row[data-key=%s]' % k)   # noqa: E731
    disabled = lambda: ui.js("document.querySelector('#cl-del').disabled")   # noqa: E731
    check('[清理] 打开：列出四个网站各有多少份、多少张图、占多大', open_clean() and '630 份' in row('zhixue') and '646 份' in row('haoyuejuan') and '1292 张图' in row('haoyuejuan')
          and '357 份' in row('xinjiaoyu') and 'MB' in row('zhixue'), [row(k) for k in ('xinjiaoyu', 'zhixue', 'haoyuejuan', 'ai2k12')])
    check('[清理] 一个都没选：「删除…」是灰的', disabled() is True and '先在上面点' in ui.text('#cl-sum'), ui.text('#cl-sum'))
    ui.shot('clean_open')
    ui.click('#cl-sites .ck-row[data-key=zhixue]')
    total = ui.text('#cl-sum')
    n_img = len(shot_dir('智学网', 'zhixue_images'))
    check('[清理] 选了智学网：写明要删几份、几张图、从哪天到哪天', '630 份记录' in total and '%d 张原卷图' % n_img in total and '2026-09-20 ～ 2026-10-' in total and disabled() is False, total)
    ui.click('#cl-sites .ck-row[data-key=zhixue]')
    check('[清理] 再点一下：取消选中', disabled() is True)
    ui.click('#cl-sites .ck-row[data-key=zhixue]')
    ui.click('#cl-range .chip[data-k=date]')
    ui.js("(() => { const d = document.querySelector('#cl-date'); d.value = '2026-10-05'; d.dispatchEvent(new Event('change', {bubbles: true})); })()")
    old = [r for r in c.store.records('zhixue') if r['time'] < '2026-10-05']
    keep = [r for r in c.store.records('zhixue') if r['time'] >= '2026-10-05']
    ok = ui.wait("document.querySelector('#cl-sum').textContent.includes('%d 份记录')" % len(old), 5)
    check('[清理] 选「某天之前的」：只算那一天之前的（%d 份）' % len(old), ok and 0 < len(old) < 630 and '2026-10-04' in ui.text('#cl-sum') and '这个范围里 %d 份' % len(old) in row('zhixue'), ui.text('#cl-sum'))
    ui.shot('clean_date')
    ui.js("(() => { const d = document.querySelector('#cl-date'); d.value = ''; d.dispatchEvent(new Event('change', {bubbles: true})); })()")
    ok = ui.wait("document.querySelector('#cl-sum').textContent.includes('先选一个日期')", 3)
    time.sleep(1.2)                   # 等一会儿再看：数字是另外取回来的，不能取回来以后又变成能删
    ui.js("document.querySelector('#cl-del').click()")
    time.sleep(0.3)
    check('[清理] 日期清空了：不让删，硬点也没反应', ok and disabled() is True and '份记录' not in ui.text('#cl-sum') and ui.count('.modal') == 1 and count('zhixue') == 630, ui.text('#cl-sum'))
    ui.js("(() => { const d = document.querySelector('#cl-date'); d.value = '2026-10-05'; d.dispatchEvent(new Event('change', {bubbles: true})); })()")
    ui.wait("document.querySelector('#cl-sum').textContent.includes('%d 份记录') && !document.querySelector('#cl-del').disabled" % len(old), 5)
    real_over = c.records_overview
    c.records_overview = lambda *a: (time.sleep(1.2), real_over(*a))[1]          # 记录多、算得慢的时候
    try:
        ui.click('#cl-range .chip[data-k=all]')
        ui.click('#cl-sites .ck-row[data-key=haoyuejuan]')
        slow = disabled()
        ui.js("document.querySelector('#cl-del').click()")
        time.sleep(0.3)
        check('[清理] 换了范围、数字还没算回来：这时点了别的网站也不让删（不会按旧的范围删）', slow is True and ui.count('.modal') == 1)
        check('[清理] 算回来以后：可以删了，数字是新的范围的', ui.wait("!document.querySelector('#cl-del').disabled && document.querySelector('#cl-sum').textContent.includes('%d 份记录')" % (630 + 646), 5), ui.text('#cl-sum'))
        ui.click('#cl-sites .ck-row[data-key=haoyuejuan]')
        ui.click('#cl-range .chip[data-k=date]')
        ui.wait("document.querySelector('#cl-sum').textContent.includes('%d 份记录') && !document.querySelector('#cl-del').disabled" % len(old), 5)
    finally:
        c.records_overview = real_over
    ui.click('#cl-del')
    check('[清理] 点「删除…」：再问一遍，写着网站、日期、份数、删掉就找不回来', ui.wait("document.querySelectorAll('.modal').length === 2", 3) and all(
        x in ui.js("[...document.querySelectorAll('.modal')].pop().textContent") for x in ('「智学网」', '2026-10-05 之前的', '%d 份记录' % len(old), '找不回来')), ui.count('.modal'))
    ui.shot('clean_confirm')
    ui.b.key('Escape')
    check('[清理] 按 Esc：只关掉确认框，什么都没删', ui.wait("document.querySelectorAll('.modal').length === 1", 3) and count('zhixue') == 630)
    ui.click('#cl-del')
    ui.wait("document.querySelectorAll('.modal').length === 2", 3)
    ui.click_text('.modal-back:last-of-type .modal .m-foot', '删除')
    check('[清理] 确认：窗口关掉，提示删了多少、腾出多少', ui.wait("!document.querySelector('.modal') && [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('已删掉 %d 份记录'))" % len(old), 10),
          ui.js("[...document.querySelectorAll('.toast, .modal')].map(t => t.textContent)"))
    left = c.store.records('zhixue')
    check('[清理] 只剩那一天以后的，一份不多一份不少', [r['id'] for r in left] == [r['id'] for r in keep], '%d / %d' % (len(left), len(keep)))
    check('[清理] 图片：删掉的份的图没了，留下的份的图都在', set(shot_dir('智学网', 'zhixue_images')) == {os.path.basename(p) for r in keep for p in r['images']}, len(shot_dir('智学网', 'zhixue_images')))
    check('[清理] 没选的网站一份没动', count('haoyuejuan') == 646 and len(shot_dir('阅小二', 'haoyuejuan_images')) == 1292 and count('xinjiaoyu') == 357)
    check('[清理] 老师自己放在里面的文件不碰', os.path.exists(mine))
    ui.go('logs')
    check('[清理] 日志页跟着变：只剩 %d 份' % len(keep), ui.wait("document.querySelectorAll('#lg-rows .row').length === %d" % len(keep), 6), rows_n(ui))
    # 全部删掉
    ui.go('settings')
    open_clean()
    ui.click('#cl-sites .ck-row[data-key=zhixue]')
    ui.click('#cl-sites .ck-row[data-key=xinjiaoyu]')
    check('[清理] 选两个网站：份数加在一起', '%d 份记录' % (len(keep) + 357) in ui.text('#cl-sum'), ui.text('#cl-sum'))
    ui.click('#cl-del')
    ui.wait("document.querySelectorAll('.modal').length === 2", 3)
    ui.click_text('.modal-back:last-of-type .modal .m-foot', '删除')
    ui.wait("!document.querySelector('.modal')", 10)
    check('[清理] 全部删掉：两个网站都空了，图片文件夹里没有图了，另一个网站没动', count('zhixue') == 0 and count('xinjiaoyu') == 0 and not shot_dir('智学网', 'zhixue_images') and count('haoyuejuan') == 646 and os.path.exists(mine))
    ui.go('logs')
    check('[清理] 日志页变成空状态', ui.wait("document.querySelectorAll('#lg-rows .row').length === 0", 6) and ui.visible('#lg-empty'), ui.text('#lg-empty'))
    ui.go('settings')
    open_clean()
    check('[清理] 没有记录的网站点不了', ui.js("document.querySelector('#cl-sites .ck-row[data-key=zhixue]').disabled") is True and '没有记录' in row('zhixue'), row('zhixue'))
    ui.b.key('Escape')
    ui.wait("!document.querySelector('.modal')", 3)
    # 正在运行的网站不让清；清理的时候出错要说清楚
    c.runners_by_key['haoyuejuan'].state = 'on'
    try:
        open_clean()
        check('[清理] 正在运行的网站点不了，写明先停止', ui.js("document.querySelector('#cl-sites .ck-row[data-key=haoyuejuan]').disabled") is True and '先到「改卷」页停止' in row('haoyuejuan'), row('haoyuejuan'))
        ui.b.key('Escape')
        ui.wait("!document.querySelector('.modal')", 3)
        got = c.records_clean(['haoyuejuan'], '', True)
        check('[清理] 绕过界面直接调：运行中的一样不让清', got['ok'] is False and '正在运行' in got['error'] and count('haoyuejuan') == 646, got)
    finally:
        c.runners_by_key['haoyuejuan'].state = 'off'
    check('[清理] 日期写得不对、没选网站、网站名不对：都不动', not c.records_clean(['haoyuejuan'], '2026-13-40')['ok'] and not c.records_clean([], '', True)['ok'] and not c.records_clean(['..'], '', True)['ok'] and count('haoyuejuan') == 646)
    check('[清理] 没给日期、也没明说“全部”：不动（不能把没日期当成全部删掉）；又给日期又说全部：也不动', not c.records_clean(['haoyuejuan'], '')['ok'] and not c.records_clean(['haoyuejuan'], '2026-10-05', True)['ok'] and count('haoyuejuan') == 646)
    for what, body in (('没给日期也没给 all', {'sites': ['haoyuejuan'], 'before': ''}), ('all 写成了字', {'sites': ['haoyuejuan'], 'all': 'false'}), ('什么都没给', {'sites': ['haoyuejuan']}), ('日期不是字', {'sites': ['haoyuejuan'], 'before': 20261005})):
        got = ui.js("(async () => { const m = await import('/lib.js'); return m.api('records/clean', %s); })()" % json.dumps(body))
        check('[清理] 接口：%s，不动' % what, got.get('ok') is False and count('haoyuejuan') == 646, got)
    path = c.store.jsonl_path('haoyuejuan')
    real, calls = core.cleanup.os.replace, []

    def locked(a, b):
        calls.append(b)
        if b == path:
            raise PermissionError(13, '文件被占用')
        return real(a, b)
    core.cleanup.os.replace = locked
    try:
        open_clean()
        ui.click('#cl-sites .ck-row[data-key=haoyuejuan]')
        ui.click('#cl-range .chip[data-k=date]')
        ui.js("(() => { const d = document.querySelector('#cl-date'); d.value = '2026-10-05'; d.dispatchEvent(new Event('change', {bubbles: true})); })()")
        ui.wait("document.querySelector('#cl-sum').textContent.includes('2026-10-04') && !document.querySelector('#cl-del').disabled", 5)
        ui.click('#cl-del')
        ui.wait("document.querySelectorAll('.modal').length === 2", 3)
        ui.click_text('.modal-back:last-of-type .modal .m-foot', '删除')
        check('[清理] 日志文件被占着改不了：说清楚，什么都没删（图片也还在）', ui.wait("document.querySelector('.modal') && document.querySelector('.modal').textContent.includes('没能清理')", 8)
              and count('haoyuejuan') == 646 and len(shot_dir('阅小二', 'haoyuejuan_images')) == 1292 and not os.path.exists(path + '.tmp'), ui.modal())
        ui.modal_click('知道了')
    finally:
        core.cleanup.os.replace = real
    c._cleaning = True
    try:
        r = c.toggle('haoyuejuan')
        check('[清理] 正在清理的时候点「启动」：不启动，说等一等', r['ok'] is False and '正在清理' in r['error'] and c.runners_by_key['haoyuejuan'].state == 'off', r)
    finally:
        c._cleaning = False
    # 服务开过、停了、清理、再开：转发程序内存里还记着的那些不能又写回文件里
    z = c.runners_by_key['zhixue']
    ai0 = core.load_settings().get('ai')
    core.update_settings(lambda d: aiconf.to_settings(d, 'http://127.0.0.1:9', 'sk-' + 't' * 20))      # 单跑这一组时前面没填过
    qid = c.desk.new_question('zhixue')['id']
    c.desk.patch(qid, {'no': '17', 'full': 12, 'kind': 'points', 'text': '题目', 'rows': [{'what': '要点', 'score': 12}]})

    def post(paper):
        z.service.handle({'op': 'save', 'qid': qid, 'paper': paper, 'mode': 'semi', 'final': 5})
    z.start(c.changed)
    until(lambda: z.state == 'on', 10)
    post('old-1')
    c.desk.note(qid, qid + '|old-1', '老师写的原因')
    z.stop()
    got = c.records_clean(['zhixue'], '', True)
    zdir = os.path.join(H.DATA, '智学网')
    z.start(c.changed)
    until(lambda: z.state == 'on', 10)
    n0 = z.count()
    post('new-1')
    z.stop()
    c.changed()
    text = ''.join(open(os.path.join(zdir, n), encoding='utf-8-sig').read() for n in os.listdir(zdir) if n.endswith(('.jsonl', '.csv', '.html')))
    check('[清理] 服务停了、清理、再启动：清掉的不会又冒出来', got['ok'] and got['count'] == 1 and n0 == 0 and 'new-1' in text and 'old-1' not in text, (got, n0))
    check('[清理] 题目里记着的、那几份卷子的东西（老师写的原因）也清掉了，题目本身还在', c.desk.store.get(qid) and c.desk.store.get(qid)['notes'] == {} and c.desk.store.get(qid)['rows'], c.desk.store.get(qid)['notes'])
    check('[清理] 运行记录里这个网站的旧内容也没了，留下一行“清理阅卷记录”', '清理阅卷记录：智学网' in run_log_text())
    c.desk.remove(qid)
    c.desk.records('zhixue').forget()
    core.update_settings(lambda d: (d.pop('ai', None), d.update(ai=ai0) if ai0 else None, d)[2])
    os.remove(mine)
    H.seed()


def test_ext(ui, env):
    ui.go('ext')
    check('扩展页：没装 → 红色“还没有检测到”', ui.wait("document.querySelector('#ext-banner.bad')", 8) and '还没有' in ui.text('#ext-title'), ui.text('#ext-title'))
    check('「浏览器扩展」旁边是红点', ui.has_class('#nav a[data-page=ext] .badge-dot', 'bad'))
    ui.shot('ext_missing')
    if ui.visible('#ext-open-edge'):
        n = len(H.CALLS['popen'])
        ui.click('#ext-open-edge')
        check('点「打开 Edge 并复制地址」：启动 Edge 打开提示页，地址复制好了', ui.wait("document.querySelector('#ext-hint').textContent.includes('已打开 Edge')", 3)
              and len(H.CALLS['popen']) == n + 1 and H.CALLS['popen'][-1][-1].startswith('http://127.0.0.1:%d/guide/extensions' % env.hub.port)
              and H.CLIP['text'] == 'edge://extensions', str(H.CALLS['popen'][-1:]))
        H.CLIP['text'] = ''
        ui.click('#ext-copy-addr')
        check('点「只复制地址」：复制好了，不启动浏览器', until(lambda: H.CLIP['text'] == 'edge://extensions') and '已复制' in ui.text('#ext-hint')
              and len(H.CALLS['popen']) == n + 1, H.CLIP['text'])
    else:
        SKIPPED.append('这台电脑上没找到 Edge：「打开 Edge 并复制地址」没测')
    ui.click('#ext-copy-path')
    check('点「复制路径」：剪贴板里是扩展文件夹，旁边“已复制 ✓”', until(lambda: H.CLIP['text'] == env.core.ext_dir)
          and ui.wait("document.querySelector('#ext-copied').textContent.includes('已复制')", 2), H.CLIP['text'])
    ui.click('#ext-open-dir')
    check('点「打开文件夹」：打开扩展文件夹', until(lambda: H.CALLS['startfile'][-1:] == [env.core.ext_dir]))
    ui.click_text('#page-ext', '点了“打开 Edge 并复制地址”')
    check('点常见问题：展开答案', ui.wait("document.querySelector('#page-ext .faq-item.open')", 2))
    check('扩展报到：联络站回应 ok', hello(env).get('ok') is True)
    ui.click('#ext-recheck')
    check('报到后：绿色“运行正常”，红点没了', ui.wait("document.querySelector('#ext-banner.ok')", 6) and '运行正常' in ui.text('#ext-title')
          and not ui.has_class('#nav a[data-page=ext] .badge-dot', 'bad'), ui.text('#ext-title'))
    ui.js("document.querySelector('#page-ext').scrollTop = 0")
    ui.shot('ext_ok')
    hello(env, version='1.0.0')
    ui.click('#ext-recheck')
    check('浏览器里跑的是旧版：琥珀色，写着要重新加载', ui.wait("document.querySelector('#ext-banner.warn')", 6) and '重新加载' in ui.text('#ext-banner'), ui.text('#ext-banner'))
    ui.shot('ext_old')
    hello(env)
    ui.click('#ext-recheck')
    ui.wait("document.querySelector('#ext-banner.ok')", 6)
    ui.go('grade')
    check('「改卷」页：扩展好了，横条里不再催装扩展', ui.wait("!document.querySelector('#g-need-ext')", 5), ui.text('#g-need'))


def test_run_log(ui, env):
    ui.go('grade')
    core.say('测试：运行记录里的一行 ABC123')
    check('后台写一行运行记录：「改卷」页底下马上看得到最近一行', ui.wait("document.querySelector('#g-run .last').textContent.includes('ABC123')", 4), ui.text('#g-run .last'))
    check('平时收着，只露一行', not ui.visible('#run-log'))
    ui.click('#g-run h3')
    check('点一下：展开', ui.wait("document.querySelector('#g-run').classList.contains('open')", 2) and ui.visible('#run-log') and 'ABC123' in ui.text('#run-log'))
    core.emit('阅小二', '测试：失败了一次 DEF456，文件在 %s' % os.path.join(H.DATA, '阅小二'))   # 网站服务的输出
    check('出错的那行是红色、来源写“阅小二”；路径里的阅卷记录文件夹写成“阅卷记录”', ui.wait("[...document.querySelectorAll('#run-log .l.err')].some(l => l.textContent.includes('DEF456'))", 4)
          and H.DATA not in ui.text('#run-log'), ui.text('#run-log')[-200:])
    ui.shot('grade_runlog')
    ui.click('#run-clear')
    check('点「清空」：运行记录清空', ui.wait("!document.querySelector('#run-log').textContent.includes('ABC123')", 3) and not core.LOG.since(0)[0])
    ui.click('#g-run h3')
    check('再点一下：收起来', ui.wait("!document.querySelector('#g-run').classList.contains('open')", 2))


def test_service(ui, env):
    c = env.core
    port = core.PLATFORM_BY_KEY['haoyuejuan']['port']
    pick(ui, 'haoyuejuan')
    qs = {k: c.desk.new_question(k)['id'] for k in ('haoyuejuan', 'zhixue')}
    for q in qs.values():
        c.desk.patch(q, {'no': '17', 'full': 12, 'kind': 'points', 'text': '题目', 'rows': [{'what': '要点', 'score': 12, 'partial': True}]})
    core.update_settings(lambda d: (d.pop('ai', None), d)[1])
    ui.go('grade')
    ui.wait("document.querySelector('#g-start')", 6)
    ui.click('#g-start')
    check('AI 接口还没填就点「启动」：不启动，去设置页，光标在 Key 框里', ui.wait("location.hash === '#/settings' && document.activeElement && document.activeElement.id === 'ai-key'", 8) and port_free(port), ui.js('location.hash'))
    core.update_settings(lambda d: aiconf.to_settings(d, 'http://127.0.0.1:9', 'sk-' + 't' * 20))
    ui.go('grade')
    ui.wait("document.querySelector('#g-start') && !document.querySelector('#g-start').classList.contains('loading')", 6)
    ui.click('#g-start')
    check('点「启动」：阅小二服务起来了（写着等你打开阅卷网页、有「停止」、左下角绿点）',
          ui.wait("document.querySelector('#g-live') && document.querySelector('#g-stop')", 10)
          and ui.has_class('#ss-dot', 'on') and '运行中' in ui.text('#ss-s') and '等你打开' in ui.text('#g-live'), ui.text('#g-live'))
    check('端口上真的是阅小二的服务', core.probe_proxy(port) is not None)
    n = len(H.CALLS['startfile'])
    ui.click('#g-open')
    check('点「打开阅小二」：用默认浏览器打开它的网站', until(lambda: len(H.CALLS['startfile']) == n + 1) and 'haoyuejuan' in H.CALLS['startfile'][-1], H.CALLS['startfile'][-1:])
    c.runners_by_key['haoyuejuan'].service.handle({'op': 'page', 'block': '23写作', 'full': 12})
    check('网页上的面板连上来：变成“正在阅小二上批 17 题”', ui.wait("document.querySelector('#g-live').textContent.includes('正在阅小二上批 17 题')", 4), ui.text('#g-live'))
    ui.shot('grade_running')
    ui.js("void window.yjAskClose()")
    check('关窗口时还在阅卷：先问“要关闭软件吗？”，按钮「关闭」「继续阅卷」', ui.wait("document.querySelector('.modal')", 3) and '要关闭软件吗' in ui.modal()
          and '继续阅卷' in ui.modal(), ui.modal())
    ui.shot('quit_confirm')
    ui.modal_click('继续阅卷')
    check('点「继续阅卷」：不关，服务还在', c.runners_by_key['haoyuejuan'].state == 'on' and not ui.visible('.modal'))
    # 别的对话框开着的时候点叉：照样问，压在最上面；连着点两下只问一次
    ui.go('settings')
    ui.click('#ai-pick')
    ui.wait("document.querySelector('.picker .p-item')", 5)
    ui.js("void window.yjAskClose(); void window.yjAskClose()")
    check('「选择模型」开着时点叉（连点两下）：压在上面问一声，只问一次', ui.wait("document.querySelectorAll('.modal').length === 2", 3)
          and '要关闭软件吗' in ui.js("[...document.querySelectorAll('.modal')].pop().textContent"), ui.count('.modal'))
    ui.b.key('Escape')
    check('按 Esc：只关掉上面这个，「选择模型」还开着', ui.wait("document.querySelectorAll('.modal').length === 1", 2) and ui.js("!!document.querySelector('.picker')") and c.runners_by_key['haoyuejuan'].state == 'on')
    ui.b.key('Escape')
    ui.wait("!document.querySelector('.modal')", 2)
    # 运行中换网站
    ui.go('settings')
    ui.click('#page-settings .tile[data-key=zhixue]')
    check('运行中点别的网站：先问一声', ui.wait("document.querySelector('.modal')", 3) and '会先停止「阅小二」' in ui.modal(), ui.modal())
    ui.modal_click('取消')
    check('点取消：还是阅小二、还在运行', c.site == 'haoyuejuan' and c.runners_by_key['haoyuejuan'].state == 'on')
    ui.click('#page-settings .tile[data-key=zhixue]')
    ui.wait("document.querySelector('.modal')", 3)
    ui.modal_click('停止并切换')
    check('点「停止并切换」：换成智学网，阅小二停了', ui.wait("document.querySelector('#page-settings .tile[data-key=zhixue].selected')", 4)
          and c.site == 'zhixue' and c.runners_by_key['haoyuejuan'].state == 'off' and core.probe_proxy(port) is None)

    # 端口被旧的转发程序占着 → 替换
    zport = core.PLATFORM_BY_KEY['zhixue']['port']
    stub_code = ("import json,http.server\n"
                 "class H(http.server.BaseHTTPRequestHandler):\n"
                 "    def do_GET(self):\n"
                 "        b=json.dumps({'ok':True,'logCount':3}).encode(); self.send_response(200); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)\n"
                 "    def log_message(self,*a): pass\n"
                 "http.server.HTTPServer(('127.0.0.1',%d),H).serve_forever()\n" % zport)
    stub = subprocess.Popen([sys.executable, '-c', stub_code], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=0x08000000)
    try:
        end = time.time() + 8
        while core.probe_proxy(zport) is None and time.time() < end:
            time.sleep(0.2)
        ui.go('grade')
        ui.wait("document.querySelector('#g-start') || document.querySelector('#g-stale')", 6)
        if not ui.count('#g-stale'):
            ui.click('#g-start')
        check('智学网端口被旧的转发程序占着：写明，按钮「替换并启动」', ui.wait("document.querySelector('#g-stale')", 10) and '旧程序' in ui.text('#g-b3') and '替换并启动' in ui.text('#g-stale'), ui.text('#g-b3'))
        ui.shot('grade_stale')
        ui.click('#g-stale')
        check('点「替换并启动」：先问一声，写明它用的是自己的 Key', ui.wait("document.querySelector('.modal')", 6) and '替换旧的转发程序' in ui.modal()
              and '自己带的 API Key' in ui.modal(), ui.modal())
        ui.modal_click('关掉并启动')
        check('确认后：旧程序被关掉，换成软件自带的服务（运行中）', ui.wait("document.querySelector('#g-live')", 15) and stub.poll() is not None, ui.text('#g-b3'))
    finally:
        if stub.poll() is None:
            stub.kill()
            stub.wait(5)
    ui.click('#g-stop')
    check('点「停止」：停了', ui.wait("document.querySelector('#g-start') && !document.querySelector('#g-live')", 6) and core.probe_proxy(zport) is None)

    def open_stub():
        s = subprocess.Popen([sys.executable, '-c', stub_code], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        until(lambda: core.probe_proxy(zport) is not None, 8)
        return s
    # 问的时候旧程序自己退出了：确认后直接启动，不报"认不出程序"
    stub = open_stub()
    other = None
    try:
        if not ui.count('#g-stale'):
            ui.click('#g-start')
        ui.wait("document.querySelector('#g-stale')", 10)
        ui.click('#g-stale')
        ui.wait("document.querySelector('.modal')", 6)
        stub.kill()
        stub.wait(5)
        until(lambda: core.probe_proxy(zport) is None, 6)
        ui.click_text('.modal-back .modal .m-foot', '关掉并启动')
        check('问的时候旧程序自己退出了：确认后直接启动（运行中）', ui.wait("document.querySelector('#g-live')", 15) and not ui.visible('.modal'), ui.text('#g-b3'))
        ui.click('#g-stop')
        ui.wait("document.querySelector('#g-start') && !document.querySelector('#g-live')", 6)
        # 问的时候旧程序换成了另一个进程：重新问，说的是新的那个；不会去关没问过的进程
        stub = open_stub()
        if not ui.count('#g-stale'):
            ui.click('#g-start')
        ui.wait("document.querySelector('#g-stale')", 10)
        ui.click('#g-stale')
        ui.wait("document.querySelector('.modal')", 6)
        check('问的时候写着要关的进程号', '进程号 %d' % stub.pid in ui.modal(), ui.modal())
        stub.kill()
        stub.wait(5)
        other = open_stub()
        ui.click_text('.modal-back .modal .m-foot', '关掉并启动')
        check('问的时候换成了另一个进程：重新问一遍，写的是新的进程号，没有去关它', ui.wait("document.querySelector('.modal') && document.querySelector('.modal').textContent.includes('进程号 %d')" % other.pid, 8)
              and other.poll() is None, ui.modal())
        ui.modal_click('取消')
    finally:
        for s in (stub, other):
            if s is not None and s.poll() is None:
                s.kill()
                s.wait(5)
    for q in qs.values():
        c.desk.remove(q)
    c.desk.active.clear()


def test_small_window(ui, env):
    b = ui.b
    b.send('Page.reload')   # 重新打开界面（列表的显示 / 隐藏回到默认：按窗口宽度自动）
    check('重新打开界面：停在「改卷」页', ui.wait("window.yj && yj.boot && location.hash === '#/grade' && document.querySelector('#g-drop')", 10),
          ui.js('location.hash'))
    for w, h in ((1310, 657), (1100, 700), (960, 620), (1037, 503), (904, 430)):      # 1366×768；……；1366×768 放大 125%；1080p 放大 200%
        b.viewport(w, h)
        time.sleep(0.4)
        for page in ('grade', 'logs', 'ext', 'settings'):
            ui.go(page)
            if page == 'logs':
                ui.logs_ready()
            over = ui.js("(() => { const m = document.querySelector('#main'); const p = document.querySelector('#page-%s');"
                         " return [document.documentElement.scrollWidth - innerWidth, p.scrollWidth - p.clientWidth]; })()" % page)
            check('窗口 %d×%d：「%s」页没有横向溢出' % (w, h, page), over == [0, 0], str(over))
            ui.shot('small_%d_%s' % (w, page))
        ui.go('logs')
        check('窗口 %d 宽：日志页自动收起列表' % w, ui.has_class('.logs-body', 'nolist'))
        g = ui.js("(() => { const q = s => document.querySelector(s); q('#lg-comments').scrollIntoView(); const c = q('#lg-comments').getBoundingClientRect(), d = q('.detail').getBoundingClientRect(), n = q('#lg-stage').getBoundingClientRect();"
                  " const out = {comments: Math.round(Math.min(c.bottom, d.bottom, innerHeight) - Math.max(c.top, d.top)), page: q('#page-logs').scrollHeight - q('#page-logs').clientHeight, stage: [Math.round(n.width), Math.round(n.height)]};"
                  " q('.detail').scrollTop = 0; return out; })()")
        check('窗口 %d×%d：评语滚过去看得到一块（不少于 100 像素高），整页不滚，原卷区不太小' % (w, h), g['comments'] >= 100 and g['page'] <= 0 and g['stage'][0] >= 300 and g['stage'][1] >= 150, g)
        c = ui.js("(() => { const q = s => document.querySelector(s).getBoundingClientRect(); const a = q('#lg-next'); return document.elementFromPoint(a.left + a.width / 2, a.top + a.height / 2).closest('#lg-next') !== null; })()")
        check('窗口 %d×%d：「下一份」按钮点得到' % (w, h), c is True)
        ui.go('settings')
        for opener, ready, what in (('#ai-pick', "document.querySelector('.picker .p-item')", '选择模型'), ('#rec-clean', "document.querySelectorAll('#cl-sites .ck-row').length === 4", '清理阅卷记录')):
            ui.click(opener)
            ui.wait(ready, 6)
            if what == '清理阅卷记录':
                ui.js("document.querySelector('#cl-range .chip[data-k=date]').click()")
            time.sleep(0.4)
            g = ui.js("(() => { const m = document.querySelector('.modal').getBoundingClientRect(), bs = [...document.querySelectorAll('.modal .m-foot .btn')].map(b => b.getBoundingClientRect()); const l = document.querySelector('.modal .p-list, .modal .ck-list').getBoundingClientRect();"
                      " return {top: m.top, over: m.bottom - innerHeight, side: m.right - innerWidth, btn: Math.max(...bs.map(b => b.bottom)) - m.bottom, list: l.height, hit: bs.every(b => { const e = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return e && e.closest('.m-foot'); })}; })()")
            check('窗口 %d×%d：「%s」的窗口放得下，按钮都点得到，列表至少露出一行' % (w, h, what), g['top'] >= 0 and g['over'] <= 0 and g['side'] <= 0 and g['btn'] <= 0 and g['hit'] and g['list'] >= 56, g)
            ui.shot('small_%d_%s' % (w, 'picker' if what == '选择模型' else 'clean'))
            ui.b.key('Escape')
            ui.wait("!document.querySelector('.modal')", 3)
    b.viewport(1500, 880)


class Tee:
    """stderr 照常输出，同时记下来：后台线程里没接住的错（比如界面服务的 Traceback）最后要查一遍"""

    def __init__(self, stream):
        self.stream, self.text = stream, []

    def write(self, s):
        self.text.append(s)
        return self.stream.write(s)

    def flush(self):
        self.stream.flush()


def main():
    err = Tee(sys.stderr)
    sys.stderr = err
    if not port_free(8793):
        print('FAIL 8793 端口被占着（上次的测试没退干净？）')
        return 1
    env = H.Env(site=None)
    relay = H.FakeRelay()
    b = cdp.Edge(1500, 880)
    ui = UI(b)
    try:
        b.goto(env.url)
        if '--only' in sys.argv:         # 只跑某几组：--only live,lightbox
            ui.wait("window.yj && yj.boot && document.querySelector('#page-settings .tile') && document.querySelector('#lg-rows')", 15)
            for name in sys.argv[sys.argv.index('--only') + 1].split(','):
                if name in ('logs', 'logs_search'):
                    pick(ui, 'haoyuejuan')
                fn = globals()['test_' + ('logs' if name == 'logs_search' else name)]
                fn(ui, env, relay) if name in ('settings_edges', 'settings_ai') else fn(ui, env)
            check('网页里没有 JS 报错', not b.errors, str(b.errors[:3]))
            return 1 if [r for r in RESULTS if not r[1]] else 0
        test_first_run(ui, env)
        test_pick_site(ui, env)
        test_logs(ui, env)
        test_other_sites(ui, env)
        test_recheck(ui, env)
        test_settings_ai(ui, env, relay)
        test_data_dir_and_diag(ui, env)
        test_clean(ui, env)
        test_ext(ui, env)
        test_run_log(ui, env)
        test_live(ui, env)
        test_recheck_safety(ui, env)
        test_images(ui, env)
        test_lightbox(ui, env)
        test_clicks_and_keys(ui, env)
        test_settings_edges(ui, env, relay)
        test_settings_race(ui, env)
        test_errors(ui, env)
        test_service(ui, env)
        test_small_window(ui, env)
        errs = [e for e in b.errors]
        cons = [c for c in b.console if c[0] in ('error', 'warning', 'assert') and 'favicon' not in c[1]]
        check('整个过程网页里没有 JS 报错', not errs, str(errs[:5]))
        check('控制台没有错误 / 警告', not cons, str(cons[:8]))
        run_log = open(core._run_log['path'], encoding='utf-8', errors='replace').read() if os.path.exists(core._run_log['path']) else ''
        cut = run_log.rfind('日志读不了（测试）')      # 前面 test_errors 故意弄出来的不算
        logged = [ln for ln in run_log[:run_log.find('读「新教育」的阅卷日志出错') if '读「新教育」的阅卷日志出错' in run_log else None].splitlines() if 'Traceback' in ln or '界面服务出错' in ln]
        logged += [ln for ln in (run_log[cut:].splitlines() if cut >= 0 else []) if '界面服务出错' in ln]
        check('后台没有报错：运行记录里没有 Traceback，stderr 里也没有（翻页太快时网页断开连接是正常的，不算错）',
              not logged and 'Traceback' not in ''.join(err.text), (logged[:2], ''.join(err.text)[-600:]))
        # 关窗口：没有在阅卷的服务时直接关
        quit_calls = []
        env.core.quit_cb = lambda: quit_calls.append(1)
        ui.js("void window.yjAskClose()")
        time.sleep(0.8)
        check('没有服务在运行时关窗口：不问，直接关', quit_calls == [1] and not ui.visible('.modal'))
    except Exception:
        import traceback
        traceback.print_exc()
        check('测试脚本跑完了（没有中途出错）', False)
        try:
            ui.shot('crash')
        except Exception:
            pass
    finally:
        b.close()
        relay.stop()
        env.close()
    bad = [r for r in RESULTS if not r[1]]
    for s in SKIPPED:
        print('SKIP ' + s)
    print('\n%d 项检查，%s。截图在 %s' % (len(RESULTS), '全部通过' if not bad else '%d 项失败' % len(bad), H.OUT))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
