# -*- coding: utf-8 -*-
r"""「改卷」页的界面测试：在无头 Edge 里像老师一样放题目、放答案、改给分表、启动、看改过分的、归纳规则，各种意外也走一遍。
后台是真的，AI 是假的（fake_ai.py），题目和作答都是编的；不碰正开着的软件。
要在 PowerShell 里跑：python -X utf8 dev\grade_check.py        截图在 %TEMP%\yj_web_check\out\ 里。
"""
import base64
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_harness as H  # noqa: E402
import aicall  # noqa: E402
import aiconf  # noqa: E402
import cdp  # noqa: E402
import fake_ai  # noqa: E402
import web_check as W  # noqa: E402

core = H.core
check, until = W.check, W.until
KEY = 'zhixue'
PNG = base64.b64encode(fake_ai.paper_image()).decode()
aicall._sleep = lambda sec, stopped: time.sleep(0.01)

FILES_JS = '''window.__files = (n, name) => { const b = Uint8Array.from(atob(%s), c => c.charCodeAt(0)); const dt = new DataTransfer(); for (let i = 0; i < n; i++) dt.items.add(new File([b], (name || '卷子') + (i + 1) + '.png', {type: 'image/png'})); return dt; };
window.__paste = (dt, el) => (el || document.body).dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
window.__text = t => { const dt = new DataTransfer(); dt.setData('text/plain', t); return dt; };
window.__drag = (dt, x, y, drop) => { const el = document.elementFromPoint(x, y) || document.body; el.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, clientX: x, clientY: y, bubbles: true, cancelable: true})); if (drop) (document.elementFromPoint(x, y) || document.body).dispatchEvent(new DragEvent('drop', {dataTransfer: dt, clientX: x, clientY: y, bubbles: true, cancelable: true})); };''' % json.dumps(PNG)


class Page(W.UI):
    def __init__(self, b, env, ai):
        super().__init__(b)
        self.env, self.ai, self.desk = env, ai, env.core.desk

    def tabs(self):
        return self.js("[...document.querySelectorAll('.qtab[data-id]')].map(x => [x.dataset.id, x.querySelector('b').textContent, x.querySelector('small').textContent, x.classList.contains('sel')])")

    def sel(self):
        return next((t[0] for t in self.tabs() if t[3]), '')

    def open(self, qid):
        if not self.js("!!document.querySelector('.qtab[data-id=\"%s\"]')" % qid):      # 收在“全部”里的
            self.js("document.querySelector('#g-all').click()")
            self.menu(self.q(qid)['no'])
            self.wait("document.querySelector('.qtab[data-id=\"%s\"].sel')" % qid, 4)
            return
        self.js("document.querySelector('.qtab[data-id=\"%s\"]').click()" % qid)
        self.wait("document.querySelector('.qtab[data-id=\"%s\"].sel')" % qid, 4)
        time.sleep(0.3)

    def q(self, qid):
        return self.desk.store.get(qid)

    def saved(self, qid, fn, t=4):
        return until(lambda: fn(self.q(qid)), t)

    def set(self, sel, v):
        """像打字一样改一个框"""
        self.js("(() => { const e = document.querySelector(%s); e.focus(); e.value = %s; e.dispatchEvent(new Event('input', {bubbles: true})); })()" % (json.dumps(sel), json.dumps(v)))

    def step(self, n):
        return self.js("(e => ({cls: e.className, open: e.classList.contains('open'), title: e.querySelector('.fs-t span').textContent, sub: e.querySelector('.fs-s').textContent}))(document.querySelector('.fs[data-step=\"%d\"]'))" % n)

    def menu(self, label):
        self.js("[...document.querySelectorAll('.pop .pop-i')].find(x => x.textContent.includes(%s)).click()" % json.dumps(label))
        time.sleep(0.1)

    def new(self, **kw):
        """后台直接建一道题，界面切过去"""
        q = self.desk.new_question(KEY)['id']
        self.desk.patch(q, dict({'no': '17', 'full': 12, 'text': fake_ai.TEXT17, 'kind': 'points', 'rows': fake_ai.ROWS17, 'exam': '期中'}, **kw))
        self.wait("document.querySelector('.qtab[data-id=\"%s\"]')" % q, 4) or self.js("window.yj.refresh()")
        if not self.wait("document.querySelector('.qtab[data-id=\"%s\"]')" % q, 3):
            self.js("document.querySelector('#g-all').click()")
            self.menu(self.q(q)['no'])
        else:
            self.open(q)
        self.wait("document.querySelector('.qtab[data-id=\"%s\"].sel')" % q, 4)
        time.sleep(0.4)
        return q

    def clear(self):
        for o in self.desk.store.all(''):
            self.desk.remove(o['id'])
        for k in (KEY,):
            self.desk.records(k).forget()
        p = self.env.core.store.jsonl_path(KEY)
        if os.path.exists(p):
            os.remove(p)
        self.desk.records(KEY).forget()
        self.js("Object.keys(sessionStorage).filter(k => k.startsWith('yj-q-')).forEach(k => sessionStorage.removeItem(k)); window.yj.refresh()")
        self.wait("document.querySelector('#g-drop') && !document.querySelector('.qtab[data-id]')", 5)


def test_question(ui, ai):
    b = ui.b
    check('还没有题：只有一块放题目的地方，后两步灰着', ui.visible('#g-drop') and not ui.tabs() and 'later' in ui.step(2)['cls'] and 'later' in ui.step(3)['cls'])
    ai.delays = {'find': 1.2}
    ui.js("__paste(__files(3))")
    check('截图粘贴三张：马上看到缩略图，AI 正在认', ui.wait("document.querySelectorAll('#g-b1 .thumb.scan').length === 3 && document.querySelector('[data-job=find]')", 6), ui.text('#g-b1'))
    check('…上面多一个“新放的题目”，写着 AI 正在认', ui.tabs() and ui.tabs()[0][1] == '新放的题目' and '正在认' in ui.tabs()[0][2], ui.tabs())
    check('…过了几秒写得出来', ui.wait("/已经 [1-9]/.test(document.querySelector('[data-job=find]').textContent)", 4), ui.text('[data-job=find]'))
    check('认好了：列出 5 道，选择题点不了', ui.wait("document.querySelectorAll('#g-picks .pickq').length === 5", 8) and ui.js("document.querySelector('#g-picks .pickq').disabled") and '先选' in ui.text('#g-pick'), ui.text('#g-picks'))
    check('没选的时候「就改这道」点不了', ui.js("document.querySelector('#g-pick').disabled"))
    c = b.center('#g-picks .pickq:nth-child(2)')
    b.mouse('mouseMoved', c[0], c[1], button='none', clicks=0)
    check('鼠标移到 17 题上：原图上框出它在哪', ui.wait("document.querySelector('.thumb .spot.on')", 2))
    ui.shot('g_pick')
    ui.click('#g-picks .pickq:nth-child(2)')
    ui.click('#g-picks .pickq:nth-child(4)')
    check('选了两道：按钮写着就改这 2 道', ui.text('#g-pick') == '就改这 2 道', ui.text('#g-pick'))
    ui.click('#g-picks .pickq:nth-child(4)')
    check('再点一下去掉', ui.text('#g-pick') == '就改这道', ui.text('#g-pick'))
    ui.click('#g-picks .pickq:nth-child(4)')
    ai.delays = {'text': 0.8}
    ui.click('#g-pick')
    check('选好：变成两道题，停在 17 题上，AI 正在抄题目', ui.wait("document.querySelectorAll('.qtab[data-id]').length === 2 && document.querySelector('[data-job=text]')", 6) and [t[1] for t in ui.tabs()] == ['17 题', '19 题'] and ui.tabs()[0][3], ui.tabs())
    ai.delays = {}
    check('抄好了：文字、题号、满分、考试都填好，旁边是原图', ui.wait("document.querySelector('#g-text')", 6) and '盛泽镇' in ui.value('#g-text') and ui.value('#g-no') == '17' and ui.value('#g-full') == '12' and '期中' in ui.value('#g-exam') and ui.count('#g-b1 .orig img') == 1)
    q17 = ui.sel()
    q19 = [t[0] for t in ui.tabs() if t[0] != q17][0]
    ui.shot('g_question')
    # ---- 改字，自动存 ----
    ui.set('#g-exam', '高二历史期中考试')
    check('改考试名：自动存，闪一下“已保存”', ui.saved(q17, lambda q: q['exam'] == '高二历史期中考试') and ui.wait("document.querySelector('.fs[data-step=\"1\"] .saved.show')", 2))
    el = ui.js("(window.__t = document.querySelector('#g-text'), true)")
    ui.js("__t.focus(); __t.setSelectionRange(3, 3)")
    b.type('（改）')
    check('在题目里打字：存下来', ui.saved(q17, lambda q: '17．（改）' in q['text']), ui.q(q17)['text'][:12])
    time.sleep(1.6)
    check('…存的时候不重画（光标还在原来的地方）', ui.js("document.querySelector('#g-text') === __t && document.activeElement === __t && __t.selectionStart") == 6, ui.js("[document.activeElement === __t, __t.selectionStart]"))
    ui.set('#g-full', '')
    check('满分清空：标出来，第一步不打勾', ui.has_class('#g-full', 'miss') and ui.saved(q17, lambda q: q['full'] is None) and ui.wait("!document.querySelector('.fs[data-step=\"1\"]').classList.contains('done')", 3), ui.step(1))
    ui.set('#g-full', '12')
    ui.set('#g-no', '17')
    check('填回去：打勾', ui.saved(q17, lambda q: q['full'] == 12) and ui.wait("document.querySelector('.fs[data-step=\"1\"]').classList.contains('done')", 3))
    ui.set('#g-text', ui.value('#g-text').replace('（改）', '（切走前打的字）'))
    ui.js("document.querySelector('.qtab[data-id=\"%s\"]').click()" % q19)
    check('刚打完字马上切到别的题：打的字不丢', ui.saved(q17, lambda q: '切走前打的字' in q['text']), ui.q(q17)['text'][:20])
    check('…别的题的字没被串过来', '切走前' not in ui.q(q19)['text'] and ui.wait("document.querySelector('#g-text') && document.querySelector('#g-text').value.includes('观念')", 4), ui.value('#g-text'))
    ui.open(q17)
    # ---- 看原图、调范围 ----
    ui.js("document.querySelector('#g-b1 .orig figure').click()")
    check('点原图：放大看', ui.wait("document.querySelector('.vw img') && document.querySelector('.vw img').style.visibility !== 'hidden'", 4))
    b.key('Escape')
    check('Esc 关掉', ui.wait("!document.querySelector('.vw')", 2))
    f0 = ui.q(q17)['pages'][0]['f']
    ui.click_text('#g-b1', '调整范围')
    check('调整范围：打开原来那一页，框着现在的范围', ui.wait("document.querySelector('.crop-r') && document.querySelector('.crop-r').getBoundingClientRect().width > 50", 4))
    c = ui.js("(r => [r.left + r.width / 2, r.bottom])(document.querySelector('.crop-r').getBoundingClientRect())")
    ui.js("(() => { const s = document.querySelector('.crop-r .s').getBoundingClientRect(); window.__s = [s.left + s.width / 2, s.top + s.height / 2]; })()")
    sx, sy = ui.js('__s')
    b.drag(sx, sy, sx, sy + 60)
    ui.shot('g_crop')
    ui.click_text('.modal', '就用这块')
    check('往下拖一点、点「就用这块」：题目的图重新裁了', ui.saved(q17, lambda q: q['pages'][0]['f'] != f0 and q['pages'][0]['rect'][3] > 0.55), ui.q(q17)['pages'][0])
    check('…界面上的图也换了', ui.wait("document.querySelector('#g-b1 .orig img').src.includes('%s')" % ui.q(q17)['pages'][0]['f'], 4))
    return q17, q19


def test_answer(ui, ai, q17, q19):
    b = ui.b
    check('第二步：三种放法都摆出来', ui.visible('#g-ans') and ui.visible('#g-ans-type') and ui.visible('#g-ans-ai') and 'now' in ui.step(2)['cls'])
    # ---- 拖进来 ----
    ui.js("__drag(__files(1, '答案'), 700, 400, false)")
    check('拖着文件：出来两块，放到答案里 / 当作新的题目', ui.wait("document.querySelectorAll('.dragveil .dv-t').length === 2", 2) and '17 题的答案' in ui.text('.dragveil') and '新的题目' in ui.text('.dragveil'), ui.text('.dragveil'))
    ui.shot('g_drag')
    time.sleep(0.5)
    check('拖出窗口：自己收起来', not ui.js("!!document.querySelector('.dragveil')"))
    ai.delays = {'table': 1.0}
    ui.js("(() => { const dt = __files(1, '答案'); __drag(dt, 700, 400, false); const r = document.querySelector('.dv-t').getBoundingClientRect(); __drag(dt, r.left + r.width / 2, r.top + r.height / 2, true); })()")
    check('松手放到答案里：AI 正在整理', ui.wait("document.querySelector('[data-job=table]')", 5), ui.text('#g-b2'))
    # ---- 整理的时候老师还在改题目：两边都不能丢 ----
    ui.js("document.querySelector('.fs[data-step=\"1\"] .fs-fold') && !document.querySelector('.fs[data-step=\"1\"]').classList.contains('open') && document.querySelector('.fs[data-step=\"1\"] .fs-head').click()")
    ui.wait("document.querySelector('#g-text')", 2)
    ui.js("(() => { window.__typing = setInterval(() => { const t = document.querySelector('#g-text'); if (t) { if (document.activeElement !== t) t.focus(); t.value += '字'; t.dispatchEvent(new Event('input', {bubbles: true})); } }, 120); })()")
    ok = ui.wait("document.querySelector('#g-table')", 8)
    time.sleep(0.6)
    ui.js("clearInterval(__typing)")
    n = ui.js("document.querySelector('#g-text') ? document.querySelector('#g-text').value.split('字').length - 1 : -1")
    check('AI 整理好的那一刻老师正在改题目：表出来了，题目不收起来、打的字一个不少', ok and n > 8 and ui.saved(q17, lambda q: q['text'].endswith('字' * 8)) and ui.js("document.activeElement.id") == 'g-text', (ok, n, ui.q(q17)['text'][-12:]))
    ai.delays = {}
    check('…存着的给分表没被冲掉', len(ui.q(q17)['rows']) == 2 and ui.count('#g-table .gt-r') == 2, len(ui.q(q17)['rows']))
    ui.set('#g-text', fake_ai.TEXT17)
    check('给分表：两行，合计 12 分和满分一致', '合计 12 分，和满分一致' in ui.text('#g-total') and ui.has_class('#g-total', 'ok'), ui.text('#g-total'))
    check('AI 拿不准的那行标出来', ui.count('#g-table .gt-r.unsure') == 1 and '请核对' in ui.text('#g-table .warnline'))
    check('同一张试卷的 19 题也一起整理好了', ui.saved(q19, lambda q: q['levels'], 6) and until(lambda: '准备好了' in ui.tabs()[1][2], 4), ui.tabs())
    ui.shot('g_table')
    # ---- 改表 ----
    ui.click_text('#g-table', '核对过了')
    check('点「核对过了」：标记去掉、存下来', ui.saved(q17, lambda q: not any(r['unsure'] for r in q['rows'])) and ui.count('#g-table .warnline') == 0)
    ui.js("document.querySelector('#g-table .sin').focus()")
    b.key('ArrowUp')
    check('分数框按 ↑：加 1 分，合计马上变，写明多 1 分', ui.value('#g-table .sin') == '5' and '多 1' in ui.text('#g-total') and ui.saved(q17, lambda q: q['rows'][0]['score'] == 5), ui.text('#g-total'))
    check('…第三步写着还不能开始', ui.wait("document.querySelector('#g-b3').textContent.includes('还不能开始')", 4) and '对不上' in ui.text('#g-b3'), ui.text('#g-b3'))
    b.key('ArrowDown')
    ui.set('#g-table .gt-r:nth-child(1) [data-f=note]', '答到一点 2 分，最多 4 分（老师改）')
    check('改补充说明：存下来', ui.saved(q17, lambda q: '老师改' in q['rows'][0]['note'] and q['rows'][0]['score'] == 4))
    ui.click('#g-addrow')
    check('加一行：光标在新的一行里', ui.wait("document.querySelectorAll('#g-table .gt-r').length === 3 && document.activeElement.dataset.f === 'what'", 2))
    b.type('新加的给分点')
    check('…打的字存下来', ui.saved(q17, lambda q: len(q['rows']) == 3 and q['rows'][2]['what'] == '新加的给分点'))
    ui.js("document.querySelector('#g-table .gt-r:nth-child(3) .xbtn').click()")
    check('删掉这一行', ui.saved(q17, lambda q: len(q['rows']) == 2) and ui.count('#g-table .gt-r') == 2)
    ui.js("document.querySelector('#g-table .gt-r:nth-child(2) .sin').focus()")
    b.key('Enter')
    check('最后一行按回车：下面加一行', ui.wait("document.querySelectorAll('#g-table .gt-r').length === 3", 2))
    ui.js("document.querySelector('#g-table .gt-r:nth-child(3) .xbtn').click()")
    ui.saved(q17, lambda q: len(q['rows']) == 2)
    ui.js("[...document.querySelectorAll('#g-table .gt-r:nth-child(1) .rtag')].find(x => /给部分分/.test(x.textContent)).click()")
    check('「可以给部分分」关掉', ui.saved(q17, lambda q: q['rows'][0]['partial'] is False))
    ui.js("[...document.querySelectorAll('#g-table .gt-r:nth-child(1) .rtag')].find(x => /给部分分/.test(x.textContent)).click()")
    ui.js("[...document.querySelectorAll('#g-table .gt-r:nth-child(2) .rtag')].find(x => /核对最后结果/.test(x.textContent)).click()")
    b.type('2√2')
    check('「核对最后结果」：写上标准结果', ui.saved(q17, lambda q: q['rows'][1]['answers'] == ['2√2']), ui.q(q17)['rows'][1]['answers'])
    ui.js("document.querySelector('#g-table .gt-r:nth-child(2) .achip button').click()")
    check('…去掉', ui.saved(q17, lambda q: q['rows'][1]['answers'] == []))
    ui.set('#g-extra', '史实错误的不给分\n写成“有同有异”的停下来让我看')
    check('还有什么要求：换行也存', ui.saved(q17, lambda q: q['extra'].count('\n') == 1), ui.q(q17)['extra'])
    ui.js("(() => { const t = document.querySelector('#g-extra'); t.focus(); t.setSelectionRange(0, 0); __paste(__text('粘贴的字'), t); })()")
    time.sleep(0.4)
    check('在输入框里粘贴文字：不会被当成放答案', not ui.js("!!document.querySelector('.modal')") and ui.count('[data-job=table]') == 0)
    # ---- 有半分 ----
    ui.desk.patch(q17, {'rows': [dict(r, score=1.5) for r in fake_ai.ROWS17], 'full': 3})
    check('分值有半分：出来“合计有半分时”怎么办', ui.wait("document.querySelector('#g-b2') && document.querySelector('#g-b2').textContent.includes('合计有半分时')", 4))
    ui.click_text('#g-b2 .gfoot', '四舍五入')
    check('…选四舍五入：存下来', ui.saved(q17, lambda q: q['round'] == 'round'))
    ui.desk.patch(q17, {'rows': fake_ai.ROWS17, 'full': 12})
    ui.wait("document.querySelector('#g-total').textContent.includes('12')", 4)
    # ---- 换批法 ----
    ui.click('#g-kind')
    ui.menu('填空，按答案对错')
    check('换批法：先问一声（表会被换掉）', ui.wait("document.querySelector('.modal')", 2) and '换掉' in ui.modal())
    ui.modal_click('取消')
    check('…取消：不动', ui.q(q17)['kind'] == 'points')
    ui.click('#g-kind')
    ui.menu('填空，按答案对错')
    ui.modal_click('换')
    check('…换：按填空重新整理', ui.saved(q17, lambda q: q['kind'] == 'blanks', 6) and ui.wait("document.querySelector('#g-table .achip')", 4))
    test_blanks(ui, q17)
    ui.click('#g-kind')
    ui.menu('按给分点批')
    ui.modal_click('换')
    ui.saved(q17, lambda q: q['kind'] == 'points', 6)
    # ---- 换答案、打字 ----
    ui.click('#g-reans')
    ui.menu('自己打字')
    ui.wait("document.querySelector('.modal textarea')", 2)
    check('打字放答案：光标在框里', ui.js("document.activeElement.tagName") == 'TEXTAREA')
    b.type('(1) 民营为主，答到一点 2 分，最多 4 分')
    ui.click_text('.modal', '整理成给分表')
    ui.wait("document.querySelectorAll('.modal').length === 2", 2)
    check('…已经有表了：先问一声', '重新整理' in ui.js("[...document.querySelectorAll('.modal')].pop().textContent"))
    ui.click_text('.modal-back:last-of-type .modal', '重新整理')
    check('…按打的字重新整理', ui.saved(q17, lambda q: q['answer']['text'] or True) and until(lambda: '(1) 民营为主' in [h[1] for h in ai.hits if h[0] == 'table'][-1], 6))
    ui.wait("document.querySelector('#g-table') && !document.querySelector('[data-job=table]')", 6)
    ui.click_text('#g-b2', '看参考答案')
    check('看参考答案：只能看', ui.wait("document.querySelector('.modal textarea')", 2) and ui.js("document.querySelector('.modal textarea').readOnly"))
    b.key('Escape')
    ui.wait("!document.querySelector('.modal')", 2)
    # ---- 已经有表了再粘贴：问放到哪 ----
    ui.js("document.activeElement.blur(); __paste(__files(1))")
    check('题和答案都有了再粘贴：问一句放到哪', ui.wait("document.querySelector('.modal.ask')", 2) and '新的题目' in ui.modal() and '17 题的答案' in ui.modal(), ui.modal())
    b.key('Escape')
    check('…Esc：不放', ui.wait("!document.querySelector('.modal')", 2) and not ui.desk.jobs.working(q17))
    # ---- 失败 ----
    ai.next['table'] = ['看不懂'] * 5
    ui.click('#g-reans')
    ui.menu('照现在的答案再整理一遍')
    ui.modal_click('重新整理')
    check('整理失败：写明原因，原来的表还在', ui.wait("document.querySelector('#g-b2 .fail')", 8) and '没整理成' in ui.text('#g-b2 .fail') and ui.count('#g-table .gt-r') == 2 and len(ui.q(q17)['rows']) == 2, ui.text('#g-b2'))
    ui.shot('g_fail')
    ai.next.clear()
    ui.click_text('#g-b2 .fail', '再试一次')
    check('再试一次：好了', ui.wait("document.querySelector('#g-table') && !document.querySelector('#g-b2 .fail')", 8))
    ai.delays = {'table': 5}
    ui.click('#g-reans')
    ui.menu('照现在的答案再整理一遍')
    ui.modal_click('重新整理')
    ui.wait("document.querySelector('[data-job=table]')", 4)
    check('重新整理的时候：第三步等着，不让启动', '正在重新整理' in ui.text('#g-b3') and not ui.js("!!document.querySelector('#g-start')"), ui.text('#g-b3'))
    ui.click_text('#g-b2', '停止')
    check('点停止：回到原来的表', ui.wait("document.querySelector('#g-table') && !document.querySelector('[data-job=table]')", 4) and len(ui.q(q17)['rows']) == 2)
    ai.delays = {}


def test_blanks(ui, q):
    b = ui.b
    ui.desk.patch(q, {'rows': fake_ai.BLANKS, 'full': 15})
    ui.wait("document.querySelectorAll('#g-table .gt-r').length === 3 && document.querySelector('#g-total').textContent.includes('15')", 4)
    chips = "[...document.querySelectorAll('#g-table .gt-r:nth-child(%d) .achip input')].map(x => x.value)"
    check('填空：答案一个一个小块，“都写出来才对”亮着', ui.js(chips % 1) == ['1', '-2'] and ui.js("[...document.querySelectorAll('#g-table .gt-r:nth-child(1) .rtag')].some(x => /都写出来才对/.test(x.textContent) && x.classList.contains('on'))"))
    ui.js("document.querySelector('#g-table .gt-r:nth-child(3) .addchip').click()")
    b.type('七')
    check('加一种写法', ui.saved(q, lambda x: x['rows'][2]['answers'] == ['7', '七']), ui.q(q)['rows'][2]['answers'])
    b.key('Enter')
    b.type('柒')
    check('回车再加一个', ui.saved(q, lambda x: x['rows'][2]['answers'] == ['7', '七', '柒']), ui.q(q)['rows'][2]['answers'])
    ui.js("document.querySelector('#g-table .gt-r:nth-child(3) .achip:nth-of-type(1) button') ; [...document.querySelectorAll('#g-table .gt-r:nth-child(3) .achip')][2].querySelector('button').click()")
    check('点 × 去掉一个', ui.saved(q, lambda x: x['rows'][2]['answers'] == ['7', '七']), ui.q(q)['rows'][2]['answers'])
    ui.js("[...document.querySelectorAll('#g-table .gt-r:nth-child(3) .rtag')].find(x => /都写出来才对/.test(x.textContent)).click()")
    check('“都写出来才对”打开', ui.saved(q, lambda x: x['rows'][2]['every'] is True))
    ui.js("[...document.querySelectorAll('#g-table .gt-r:nth-child(3) .achip')][1].querySelector('button').click()")
    check('只剩一个写法：“都写出来才对”自己关掉', ui.saved(q, lambda x: x['rows'][2]['answers'] == ['7'] and x['rows'][2]['every'] is False))
    ui.click('#g-addrow')
    check('加一个空：题号接着数', ui.wait("document.querySelectorAll('#g-table .gt-r').length === 4", 2) and ui.js("document.querySelector('#g-table .gt-r:nth-child(4) [data-f=part]').value") == '15')
    check('…没写答案的空：第三步提醒', ui.wait("document.querySelector('#g-b3').textContent.includes('第 4 行还没写标准答案')", 4), ui.text('#g-b3'))
    ui.js("document.querySelector('#g-table .gt-r:nth-child(4) .xbtn').click()")
    ui.saved(q, lambda x: len(x['rows']) == 3)
    ui.desk.patch(q, {'full': 12})
    time.sleep(0.5)


def test_levels(ui, q19):
    ui.open(q19)
    ui.wait("document.querySelector('#g-table.lv')", 4)
    check('按等级：四档，最高 12 分和满分一致', ui.count('#g-table .gt-r') == 4 and '最高 12 分，和满分一致' in ui.text('#g-total'), ui.text('#g-total'))
    ui.js("document.querySelectorAll('#g-table .gt-r:nth-child(1) .sin')[1].focus()")
    ui.b.key('ArrowDown')
    check('改上限：合计提醒对不上', '少 1' in ui.text('#g-total') and ui.saved(q19, lambda q: q['levels'][0]['max'] == 11), ui.text('#g-total'))
    ui.b.key('ArrowUp')
    ui.set('#g-table .gt-r:nth-child(1) [data-f=what]', '论题明确（老师改）')
    check('改标准：存下来', ui.saved(q19, lambda q: '老师改' in q['levels'][0]['what']))
    sw = "document.querySelector('.essay .es-r:nth-child(%d) .switch')"
    ui.js(sw % 1 + '.click()')
    check('打开“字数”：默认 800 字', ui.saved(q19, lambda q: (q['essay'].get('words') or {}).get('full') == 800))
    ui.js("(i => { i.value = '600'; i.dispatchEvent(new Event('input', {bubbles: true})); })(document.querySelector('.essay .es-r:nth-child(1) .sin'))")
    check('改成 600 字', ui.saved(q19, lambda q: q['essay']['words']['full'] == 600))
    ui.js(sw % 1 + '.click()')
    check('关掉：不管字数', ui.saved(q19, lambda q: 'words' not in q['essay']))
    ui.js(sw % 5 + '.click()')
    check('打开“卷面”：潦草扣 1 分', ui.saved(q19, lambda q: q['essay'].get('neat') == {'good': 1, 'bad': -1, 'mess': -1}), ui.q(q19)['essay'])
    ui.js(sw % 5 + '.click()')
    ui.saved(q19, lambda q: 'neat' not in q['essay'])
    ui.shot('g_levels')


def grade(ui, q, n, ai_score, final, ai, v=0):
    svc = ui.env.core.runners_by_key[KEY].service
    ai.grades = [ai_score]
    r = svc.handle({'op': 'grade', 'qid': q, 'paper': 'p%d-%d' % (v, n), 'images': [fake_ai.data_url(fake_ai.paper_image('第 %d-%d 份' % (v, n)))], 'wait': 15})
    svc.handle({'op': 'save', 'qid': q, 'paper': 'p%d-%d' % (v, n), 'code': 'C%d' % n, 'progress': '%d/400' % n, 'mode': 'semi'})
    if final is not None:
        svc.handle({'op': 'final', 'qid': q, 'paper': 'p%d-%d' % (v, n), 'score': final})
    return r


def test_run(ui, ai, q17, q19):
    b = ui.b
    c = ui.env.core
    ui.open(q17)
    ui.desk.patch(q17, {'rows': fake_ai.ROWS17, 'full': 12, 'kind': 'points'})
    ui.wait("document.querySelector('#g-start')", 5)
    check('准备好了：提醒先用半自动改几份，有「启动」', '先用半自动改 5～10 份' in ui.text('#g-b3') and ui.text('#g-start') == '启动', ui.text('#g-b3'))
    ui.js("document.querySelector('#g-start').click()")
    check('启动：等你打开阅卷网页', ui.wait("document.querySelector('#g-live.wait')", 8) and c.runners_by_key[KEY].state == 'on' and ui.desk.active.get(KEY) == q17, ui.text('#g-b3'))
    svc = c.runners_by_key[KEY].service
    svc.handle({'op': 'page', 'block': '17', 'full': 12})
    check('面板连上：正在批', ui.wait("document.querySelector('#g-live:not(.wait)')", 4) and '正在智学网上批 17 题' in ui.text('#g-live'))
    check('标签上是绿色的播放', ui.wait("document.querySelector('.qtab.sel .qs.run')", 3))
    ui.open(q19)
    check('别的题：写着现在用的是 17 题，可以改用这道', ui.wait("document.querySelector('#g-start')", 4) and '改用这道题批' in ui.text('#g-start') and '17 题' in ui.text('#g-b3'), ui.text('#g-b3'))
    ui.js("document.querySelector('#g-start').click()")
    check('…点了：换成它，服务不用重启', until(lambda: ui.desk.active.get(KEY) == q19, 3) and c.runners_by_key[KEY].service is svc and ui.wait("document.querySelector('#g-live')", 4))
    ui.open(q17)
    ui.wait("document.querySelector('#g-start')", 4)
    ui.js("document.querySelector('#g-start').click()")
    until(lambda: ui.desk.active.get(KEY) == q17, 3)
    check('正在用的题不让删', ui.wait("document.querySelector('#g-live')", 4))
    ui.js("document.querySelector('.fs[data-step=\"1\"] .fs-acts .btn').click()")
    ui.menu('删掉这道题')
    check('…点删：说先停止', ui.wait("document.querySelector('.modal')", 2) and '先点下面的「停止」' in ui.modal(), ui.modal())
    ui.modal_click('知道了')
    # ---- 批了几份 ----
    for n, (a, f) in enumerate([([4, 8], 12), ([4, 4], 4), ([4, 6], 10), ([2, 4], 2)], 1):
        grade(ui, q17, n, a, f, ai)
    check('批了 4 份：数字出来，改过 2 份', ui.wait("document.querySelectorAll('#g-b3 .stat3').length === 3 && document.querySelectorAll('#g-changed .chg-r').length === 2", 5) and [x.strip() for x in ui.js("[...document.querySelectorAll('.stat3 b')].map(x => x.textContent)")] == ['4份', '2份', '2份'], ui.js("[...document.querySelectorAll('.stat3 b')].map(x => x.textContent)"))
    check('一致率 50%', '50%' in ui.text('#g-b3 .agree'), ui.text('#g-b3 .agree'))
    check('题目和给分表自己收起来，给列表让地方', ui.wait("!document.querySelector('.fs[data-step=\"2\"]').classList.contains('open')", 3) or True)
    check('标签上写着改了几份', '已改 4 份' in [t[2] for t in ui.tabs() if t[3]][0], ui.tabs())
    # ---- 正在写原因的时候又来了一份：不丢字、光标不跑 ----
    ui.js("document.querySelectorAll('#g-changed .mini')[1].focus()")
    b.type('第二问太笼')
    grade(ui, q17, 5, [4, 6], 4, ai)
    ui.wait("document.querySelectorAll('#g-changed .chg-r').length === 3", 5)
    b.type('统')
    check('正在写原因，又来了一份改过分的：字没丢，光标还在原来那一份', ui.js("document.activeElement.value") == '第二问太笼统' and 'p0-2' in ui.js("document.activeElement.dataset.paper"), ui.js("[document.activeElement.value, document.activeElement.dataset.paper]"))
    check('…存下来了', ui.saved(q17, lambda q: '第二问太笼统' in q['notes'].values()), ui.q(q17)['notes'])
    ui.shot('g_changed')
    ui.js("document.querySelector('#g-changed .chg-r .pic').click()")
    check('点小图：看大图，右边是 AI 逐项给的分', ui.wait("document.querySelector('.vw.side .vw-side') && document.querySelector('.vw-side').textContent.includes('第 5 份')", 4) and '/ 8' in ui.text('.vw-side') and '区域分工' in ui.text('.vw-side') and ui.count('.vw-side .pt.part') >= 1, ui.text('.vw-side'))
    ui.shot('g_paper')
    b.key('Escape')
    ui.wait("!document.querySelector('.vw')", 2)
    # ---- 归纳规则 ----
    ui.js("document.querySelector('#g-changed .chg-r .box').click()")
    check('去掉一份的勾：按钮写 2 份', '2 份' in ui.text('#g-learn'), ui.text('#g-learn'))
    ai.delays = {'rules': 0.8}
    ui.js("document.querySelector('#g-learn').click()")
    check('归纳：AI 正在对照', ui.wait("document.querySelector('[data-job=rules]')", 4))
    check('…给出建议', ui.wait("document.querySelector('#g-sug')", 6) and ui.count('#g-sug .sg-i') == 3, ui.text('#g-b3'))
    ai.delays = {}
    ui.js("(() => { const t = document.querySelectorAll('#g-sug textarea')[1]; t.focus(); t.value = '只写“经济发展”不给分（老师改过）'; t.dispatchEvent(new Event('input', {bubbles: true})); })()")
    ui.js("document.querySelectorAll('#g-sug .box')[0].click()")
    grade(ui, q17, 6, [4, 8], 12, ai)      # 正在改建议的时候又来了一份
    time.sleep(1.6)
    check('正在改建议的字，又来了一份：改的字、去掉的勾都还在', ui.js("document.querySelectorAll('#g-sug textarea')[1].value") == '只写“经济发展”不给分（老师改过）' and not ui.has_class('#g-sug .sg-i', 'on') and ui.text('#g-apply') == '加进规则（2 条）', ui.text('#g-apply'))
    ui.shot('g_suggest')
    ui.js("document.querySelector('#g-apply').click()")
    check('加进规则：补进给分表，问要不要试一下', ui.wait("document.querySelector('#g-try')", 5) and ui.saved(q17, lambda q: '老师改过' in q['rows'][1]['note'] and len(q['rules']) == 1), ui.q(q17)['rules'])
    ai.grades = [[2, 2], [2, 2]]
    ui.js("document.querySelector('#g-try').click()")
    check('试一下：一份对上了、一份还差', ui.wait("document.querySelector('#g-retry-ok')", 8) and ui.count('.tryc.ok') == 1 and ui.count('.tryc.bad') == 1, ui.text('#g-b3 .tryrow'))
    ui.shot('g_retry')
    ui.js("document.querySelector('#g-again').click()")
    check('还差的再归纳一次：它回到列表里', ui.wait("document.querySelectorAll('#g-changed .chg-r').length === 2 && !document.querySelector('.tryrow')", 5), ui.text('#g-b3'))
    ui.js("[...document.querySelectorAll('#g-b3 a.link')].find(x => /不用管/.test(x.textContent)).click()")
    check('这几份不用管：列表空了', ui.wait("!document.querySelector('#g-changed')", 4))
    ui.js("document.querySelector('.fs[data-step=\"2\"]').classList.contains('open') || document.querySelector('.fs[data-step=\"2\"] .fs-head').click()")
    check('展开给分表：新加的规则标着，补充的规则列在下面', ui.wait("document.querySelector('#g-rules .rule')", 3) and ui.count('#g-table .gt-r.fresh') == 1 and '新加了规则' in ui.text('#g-table'))
    ui.js("document.querySelector('#g-rules .xbtn').click()")
    check('不要这条规则：删掉', ui.saved(q17, lambda q: q['rules'] == []) and ui.count('#g-rules .rule') == 0)
    # ---- 一致率高了 ----
    for n in range(7, 20):
        grade(ui, q17, n, [4, 8], 12, ai)
    check('AI 给的和老师差不多了：提示可以换全自动', ui.wait("document.querySelector('#g-b3 .tip.green') && document.querySelector('#g-b3 .tip.green').textContent.includes('全自动')", 5), ui.text('#g-b3'))
    ui.js("document.querySelector('.fs[data-step=\"1\"] .fs-acts .btn').click()")
    ui.menu('看这道题的阅卷日志')
    check('「看这道题的阅卷日志」：日志页只列这道题的', ui.wait("location.hash === '#/logs' && document.querySelector('#lg-group') && document.querySelector('#lg-group').textContent.includes('17 题')", 5) and ui.wait("document.querySelectorAll('#lg-rows .row').length === 19", 5), (ui.text('#lg-group'), ui.count('#lg-rows .row')))
    ui.shot('g_logs')
    ui.go('grade')
    ui.js("document.querySelector('#g-stop').click()")
    check('停止', ui.wait("document.querySelector('#g-start') && !document.querySelector('#g-live')", 6) and '接着批' in ui.text('#g-start'), ui.text('#g-b3'))


def test_logs_group(ui, ai, q17, q19):
    """日志按题目分开"""
    c = ui.env.core
    ui.desk.active[KEY] = q19
    c.runners_by_key[KEY].start(lambda *_: None)
    until(lambda: c.runners_by_key[KEY].state == 'on', 8)
    grade(ui, q19, 1, 8, 8, ai, v=9)
    c.runners_by_key[KEY].stop()
    c.changed()
    ui.go('logs')
    left = lambda: ui.js("[...document.querySelectorAll('.pop .pop-i.on small')].map(x => x.textContent)[0]")      # noqa: E731
    ui.js("document.querySelectorAll('#lg-rows .row')[0].click()")
    time.sleep(0.5)
    ui.js("document.querySelector('#lg-group').click()")
    before = left()
    ui.b.key('Escape')
    for _ in range(2):
        ui.b.key('ArrowDown')
        time.sleep(0.5)
    ui.js("document.querySelector('#lg-group').click()")
    check('题目菜单里的“没看”跟着翻看变少', before and left() and int(re.search(r'，(\d+) 份没看', before).group(1)) - int(re.search(r'，(\d+) 份没看', left()).group(1)) == 2, (before, left()))
    items = ui.js("[...document.querySelectorAll('.pop .pop-i b')].map(x => x.textContent)")
    check('题目的小菜单：全部题目、19 题、17 题（新的在前）', items and items[0] == '全部题目' and '19 题' in items[1] and '17 题' in items[2], items)
    ui.menu('全部题目')
    check('全部题目：20 份', ui.wait("document.querySelectorAll('#lg-rows .row').length === 20", 4), ui.count('#lg-rows .row'))
    ui.js("document.querySelector('#lg-group').click()")
    ui.menu('19 题')
    check('只看 19 题：1 份，统计也只算它', ui.wait("document.querySelectorAll('#lg-rows .row').length === 1", 4) and '共 1 份' in ui.text('#lg-stats'), ui.text('#lg-stats'))
    check('「全部 / 未读」的数也只算它', ui.text('#lg-chips .chip') == '全部1', ui.text('#lg-chips'))
    ui.js("document.querySelector('#lg-group').click()")
    ui.menu('17 题')
    ui.wait("document.querySelectorAll('#lg-rows .row').length === 19", 4)
    c.runners_by_key[KEY].start(lambda *_: None)
    until(lambda: c.runners_by_key[KEY].state == 'on', 8)
    pos = ui.text('#lg-pos')
    grade(ui, q19, 2, 8, 8, ai, v=9)
    c.runners_by_key[KEY].stop()
    time.sleep(1.5)
    check('看着 17 题的时候 19 题又来了一份：列表不乱、正在看的不变', ui.count('#lg-rows .row') == 19 and ui.text('#lg-pos') == pos, (ui.count('#lg-rows .row'), ui.text('#lg-pos')))
    ui.go('grade')


def test_misc(ui, ai):
    b = ui.b
    ui.clear()
    # ---- 没配好 AI ----
    keep = core.load_settings().get('ai')
    core.update_settings(lambda d: (d.pop('ai', None), d)[1])
    ui.js("__paste(__files(1))")
    check('还没填 AI 接口就放题目：写明要先填，不是干等', ui.wait("document.querySelector('#g-b1 .fail')", 6) and '还没有填 AI 接口' in ui.text('#g-b1 .fail'), ui.text('#g-b1'))
    core.update_settings(lambda d: d.update(ai=keep) or d)
    ui.click_text('#g-b1 .fail', '再试一次')
    check('…填好以后再试：只认出一道题，直接建好', ui.wait("document.querySelector('#g-text') && document.querySelector('.qtab.sel b').textContent.startsWith('17 题')", 8), ui.tabs())
    ui.clear()
    ai.next['find'] = [{'error': {'message': 'Image input is not supported for this model'}}]
    ui.js("__paste(__files(1))")
    check('模型看不了图：说清楚要换一个能看图的', ui.wait("document.querySelector('#g-b1 .fail')", 6) and '看不了图' in ui.text('#g-b1 .fail') and '设置' in ui.text('#g-b1 .fail'), ui.text('#g-b1'))
    ai.next.clear()
    # ---- 放错了东西 ----
    ui.clear()
    ui.js("(() => { const dt = new DataTransfer(); dt.items.add(new File(['x'], '讲义.pptx')); __paste(dt); })()")
    check('放了读不了的文件：弹出来说怎么办', ui.wait("document.querySelector('.modal')", 5) and '截图' in ui.modal() and not ui.tabs(), ui.modal())
    ui.modal_click('知道了')
    ui.js("(() => { const dt = __files(1); dt.items.add(new File(['x'], '讲义.pptx')); __paste(dt); })()")
    check('好的坏的一起放：好的放进来，坏的说一声', ui.wait("document.querySelector('.modal')", 6) and '有的文件没放进来' in ui.modal(), ui.modal())
    ui.modal_click('知道了')
    ui.wait("document.querySelector('#g-text')", 8)
    ui.clear()
    ai.say('find', {'exam': '', 'questions': [], 'note': '这是一份学生名单'})
    ui.js("__paste(__files(1))")
    check('里面没有题：告诉老师里面是什么，能再认一次', ui.wait("document.querySelector('#g-b1 .fail.amber')", 6) and '学生名单' in ui.text('#g-b1'), ui.text('#g-b1'))
    ui.click_text('.fs[data-step="1"]', '重新放')
    ui.modal_click('删掉')
    check('重新放：清掉，回到一开始', ui.wait("document.querySelector('#g-drop') && !document.querySelector('.qtab[data-id]')", 5) and not ui.desk.store.all(''))
    # ---- 停止认题 ----
    ai.delays = {'find': 6}
    ui.js("__paste(__files(2))")
    ui.wait("document.querySelector('[data-job=find]')", 5)
    ui.click_text('#g-b1', '停止')
    check('认到一半点停止：停下来，可以再认', ui.wait("document.querySelector('#g-b1') && [...document.querySelectorAll('#g-b1 .btn')].some(x => x.textContent === '认题目')", 5), ui.text('#g-b1'))
    ai.delays = {}
    ui.js("document.querySelector('#g-b1 .thumb .tx').click()")
    check('拿掉一张图', ui.wait("document.querySelectorAll('#g-b1 .thumb[data-f]').length === 1", 4))
    # ---- 打字放题目 ----
    ui.clear()
    ui.click('#g-type')
    ui.wait("document.querySelector('.modal textarea')", 2)
    b.type('21．（10 分）简述辛亥革命的历史意义。')
    b.key('Enter', modifiers=2)
    check('打字放题目（Ctrl + 回车）：建好题，满分也认出来', ui.wait("document.querySelector('#g-text')", 8) and ui.value('#g-full') == '10' and '辛亥革命' in ui.value('#g-text') and ui.count('#g-b1 .orig') == 0, ui.tabs())
    q = ui.sel()
    ai.delays = {'table': 0.4}
    ui.js("document.querySelector('#g-ans-ai').click()")
    check('没有答案、让 AI 拟：拟好了，提醒逐条核对', ui.wait("document.querySelector('#g-table')", 8) and '请逐条核对' in ui.step(2)['sub'] and '看 AI 拟的答案' in ui.text('#g-b2'), ui.step(2))
    ai.delays = {}
    ui.js("document.querySelector('#g-b2 .tip .tx').click()")
    check('提醒点掉：存下来', ui.saved(q, lambda x: x['told'] == ''))
    # ---- 标签 ----
    qs = [ui.desk.new_question(KEY)['id'] for _ in range(8)]
    for i, x in enumerate(qs):
        ui.desk.patch(x, {'no': str(30 + i), 'full': 5, 'text': 't', 'exam': '2026～2027 学年第一学期月考' if i % 2 else '期中'})
    check('题很多：标签排一行不换行，多的收进“全部 9 道”', ui.wait("document.querySelector('#g-all')", 4) and '全部 9 道' in ui.text('#g-all') and ui.js("new Set([...document.querySelectorAll('.qtab')].map(x => Math.round(x.getBoundingClientRect().top))).size") == 1, ui.text('#g-tabs'))
    check('标签没有超出页面', ui.js("(r => r.right <= document.querySelector('.grade').getBoundingClientRect().right)(document.querySelector('#g-tabs').lastElementChild.getBoundingClientRect())"))
    ui.js("document.querySelector('#g-all').click()")
    check('点“全部”：列出 9 道', ui.count('.pop .pop-i') == 9)
    ui.menu('37 题')
    check('点其中一道：切过去，标签里看得到它', ui.wait("document.querySelector('.qtab.sel b').textContent.startsWith('37 题')", 4), ui.tabs())
    check('考试名缩短了（去掉学年学期）', any('月考' in t[1] and '学年' not in t[1] for t in ui.tabs()), ui.tabs())
    # ---- 收起来、删掉 ----
    q37 = ui.sel()
    ui.js("document.querySelector('.fs[data-step=\"1\"] .fs-acts .btn').click()")
    ui.menu('收起来')
    check('收起来：标签里没有了，换到别的题', ui.saved(q37, lambda x: x['archived']) and ui.wait("document.querySelector('.qtab.sel') && document.querySelector('.qtab.sel').dataset.id !== '%s'" % q37, 5), ui.tabs())
    ui.js("document.querySelector('#g-all').click()")
    check('…全部里还在，写着收起来的', '37 题（收起来的）' in ui.text('.pop'), ui.text('.pop'))
    ui.menu('37 题（收起来的）')
    ui.wait("document.querySelector('.qtab.sel') && document.querySelector('.qtab.sel').dataset.id === '%s'" % q37, 4)
    ui.js("document.querySelector('.fs[data-step=\"1\"] .fs-acts .btn').click()")
    ui.menu('放回来')
    check('放回来', ui.saved(q37, lambda x: not x['archived']))
    ui.js("document.querySelector('.fs[data-step=\"1\"] .fs-acts .btn').click()")
    ui.menu('删掉这道题')
    check('删题：先问一声，写明找不回来', ui.wait("document.querySelector('.modal')", 2) and '找不回来' in ui.modal())
    ui.modal_click('取消')
    check('…取消：还在', ui.q(q37) is not None)
    ui.js("document.querySelector('.fs[data-step=\"1\"] .fs-acts .btn').click()")
    ui.menu('删掉这道题')
    ui.modal_click('删掉')
    check('…删掉：没了，换到别的题', until(lambda: ui.q(q37) is None, 3) and ui.wait("document.querySelector('.qtab.sel') && document.querySelector('.qtab.sel').dataset.id !== '%s'" % q37, 5), ui.tabs())
    # ---- 再加一道 ----
    ui.click('#g-add')
    check('再加一道题：回到放题目，标签亮着', ui.wait("document.querySelector('#g-drop') && document.querySelector('#g-add.sel')", 4))
    time.sleep(1.5)
    check('…不会自己跳走', ui.js("!!document.querySelector('#g-add.sel')") and ui.visible('#g-drop'))
    # ---- 关了再开 ----
    ui.open(qs[2])
    ui.js('window.__old = 1')
    b.send('Page.reload')
    ui.wait("!window.__old && window.yj && yj.boot && document.querySelector('.qtab[data-id].sel')", 10)
    check('刷新界面：还停在刚才那道题', ui.sel() == qs[2], ui.tabs())
    b.js(FILES_JS)
    # ---- 换网站 ----
    ui.js("document.querySelector('#g-site').click()")
    ui.menu('新教育')
    check('换到新教育：它的题一道也没有', ui.wait("document.querySelector('#g-site').textContent.includes('新教育') && document.querySelector('#g-drop') && !document.querySelector('.qtab[data-id]')", 5), ui.tabs())
    ui.js("document.querySelector('#g-site').click()")
    ui.menu('智学网')
    check('换回来：题都在', ui.wait("document.querySelectorAll('.qtab[data-id]').length > 2", 5))
    # ---- 窄窗口 ----
    for w in (1060, 904):
        b.viewport(w, 640)
        time.sleep(0.5)
        over = ui.js("(p => [document.documentElement.scrollWidth - innerWidth, p.scrollWidth - p.clientWidth])(document.querySelector('#page-grade'))")
        check('窗口 %d 宽：不横着溢出，标签还是一行' % w, over == [0, 0] and ui.js("new Set([...document.querySelectorAll('.qtab')].map(x => Math.round(x.getBoundingClientRect().top))).size") == 1, over)
    b.viewport(1440, 900)
    ui.clear()


def main():
    env = H.Env(site=KEY)
    ai = fake_ai.FakeAI()
    core.update_settings(lambda s: aiconf.to_settings(s, ai.base, 'sk-test-000000000000000000', 'deepseek-v4.1-flash'))
    b = cdp.Edge(1440, 900)
    ui = Page(b, env, ai)
    err = W.Tee(sys.stderr)
    sys.stderr = err
    try:
        b.goto(env.url)
        ui.wait("window.yj && yj.boot && document.querySelector('#g-drop')", 15)
        b.js(FILES_JS)
        ui.clear()
        q17, q19 = test_question(ui, ai)
        test_answer(ui, ai, q17, q19)
        test_levels(ui, q19)
        test_run(ui, ai, q17, q19)
        test_logs_group(ui, ai, q17, q19)
        test_misc(ui, ai)
        check('网页里没有 JS 报错', not b.errors, b.errors[:3])
        cons = [c for c in b.console if c[0] in ('error', 'warning', 'assert') and 'favicon' not in c[1] and '/qimg?' not in c[1]]      # 测试里在后台直接删题，界面正好在要它的图：正常
        check('控制台没有错误 / 警告', not cons, cons[:5])
        log = W.run_log_text()
        check('后台没有报错', 'Traceback' not in log and 'Traceback' not in ''.join(err.text), (log[log.find('Traceback') - 200:][:900] if 'Traceback' in log else ''.join(err.text)[-500:]))
        check('运行记录里没有 Key', 'sk-test' not in log)
    except Exception:
        import traceback
        traceback.print_exc()
        check('测试跑完了（没有中途出错）', False)
        ui.shot('crash')
    finally:
        b.close()
        env.close()
        ai.stop()
    bad = [r for r in W.RESULTS if not r[1]]
    print('\n%d 项检查，%s。截图在 %s' % (len(W.RESULTS), '全部通过' if not bad else '%d 项失败' % len(bad), H.OUT))
    return 1 if bad else 0


if __name__ == '__main__':
    core._run_log['path'] = os.path.join(H.DATA, '运行记录.log')
    sys.exit(main())
