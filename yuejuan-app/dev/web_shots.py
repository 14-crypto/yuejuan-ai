# -*- coding: utf-8 -*-
r"""界面的每一种状态各截一张图（看样子用，不做检查；题目、学生、分数全是编的，AI 是假的）：
    python -X utf8 dev\web_shots.py [宽 高]
要在 PowerShell 里跑。截图在 %TEMP%\yj_web_check\out\shot_*.png"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_harness as H  # noqa: E402
import aiconf  # noqa: E402
import cdp  # noqa: E402
import core  # noqa: E402
import fake_ai  # noqa: E402
import readme_shots as R  # noqa: E402

W, HT = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1440, 900)
MATH = ('三、填空题：本题共 3 小题，每小题 5 分，共 15 分．\n12．过点 P(1,－2) 且在两坐标轴上的截距互为相反数的直线的斜率为 ______．\n13．已知直线 l 的倾斜角 α 满足 |cosα| ≤ √2/2，则 α 的取值范围是 ______．\n'
        '14．已知圆 C：x²＋y²－2x－4y＋1＝0，则点 A(4,6) 到圆 C 上的点的最大距离为 ______．')
ESSAY = '四、写作（60 分）\n23．阅读下面的材料，根据要求写作。\n有人说，走得快的人看见终点，走得慢的人看见沿途；也有人说，真正的快，是在该慢的地方肯慢下来。\n以上材料引发了你怎样的联想和思考？请写一篇文章。要求：选准角度，确定立意，明确文体，自拟标题；不少于 800 字。'
DRAG = """(() => { const dt = new DataTransfer(); dt.items.add(new File(['x'], 'a.png', {type: 'image/png'})); const t = document.elementFromPoint(560, 450);
  for (const k of ['dragenter', 'dragover']) t.dispatchEvent(new DragEvent(k, {dataTransfer: dt, bubbles: true, cancelable: true, clientX: 560, clientY: 450})); })()"""


def main():
    ai = fake_ai.FakeAI()
    env = H.Env(site=None)
    core.update_settings(lambda s: aiconf.to_settings(s, ai.base, 'sk-' + 'x' * 32, 'deepseek-v4.1-flash'))
    desk = env.core.desk
    b = cdp.Edge(W, HT)
    n = [0]

    def shot(name, full=False, wait=0.5):
        n[0] += 1
        time.sleep(wait)
        if full:                                # 整页：把窗口拉到和内容一样高
            b.viewport(W, max(HT, min(3200, b.js("document.querySelector('#page-grade .page-inner').scrollHeight + 10"))), 1.0)
            time.sleep(0.35)
        p = os.path.join(H.OUT, 'shot_%02d_%s.png' % (n[0], name))
        b.shot(p)
        if full:
            b.viewport(W, HT, 1.0)
            time.sleep(0.1)
        print('截图', p, flush=True)

    def tab(qid, sel):
        b.js("document.querySelector('.qtab[data-id=\"%s\"]').click()" % qid)
        b.wait("document.querySelector('%s')" % sel, 8)
        time.sleep(0.4)

    def center(sel):
        b.js("document.querySelector('%s').scrollIntoView({block: 'center'})" % sel)

    try:
        papers, answer = [R.draw(b, R.PRINT, x) for x in (R.P1, R.P2, R.P3)], R.draw(b, R.PRINT, R.ANS)
        stu = [R.draw(b, R.HAND, '<div class="n">17．</div><div>%s</div>' % x) for x in R.S]
        b.viewport(W, HT, 1.0)
        # 还没选网站
        b.goto(env.url)
        b.wait('window.yj && window.yj.boot && document.querySelector("#page-settings .tile")', 15)
        shot('设置_第一次打开')
        for page, name in (('grade', '改卷_没选网站'), ('logs', '日志_没选网站'), ('ext', '浏览器扩展')):
            b.js("location.hash = '#/%s'" % page)
            shot(name)
        b.js("location.hash = '#/settings'")
        b.click_el('#page-settings .tile[data-key=xinjiaoyu]')
        b.wait('document.querySelector("#page-settings .tile.selected")', 5)
        shot('设置_选好了')
        # 放题目
        b.js("location.hash = '#/grade'")
        b.wait("document.querySelector('#g-drop')", 5)
        shot('改卷_空的')
        b.click_el('#g-site')
        shot('换网站菜单')
        b.key('Escape')
        ai.delays = {'find': 5}
        did = ''
        for i, x in enumerate(papers):
            did = desk.upload('xinjiaoyu', did, 'question', '期中试卷_%d.png' % (i + 1), x)['id']
        desk.find(did)
        b.js("window.yj.refresh()")
        time.sleep(1.8)
        shot('AI 正在认题')
        b.wait("document.querySelector('#g-picks')", 12)
        shot('选要改的题')
        for i in (1, 3):
            b.js("document.querySelectorAll('#g-picks .pickq')[%d].click()" % i)
        shot('选了两道')
        ai.delays = {'text': 4}
        b.click_el('#g-pick')
        time.sleep(1.2)
        shot('AI 正在抄题')
        b.wait("document.querySelector('#g-text')", 12)
        shot('题目认好了_还没答案', True)
        b.js("document.querySelector('.orig .pillbtn').click()")
        b.wait("document.querySelector('.crop-m')", 5)
        shot('调整范围', wait=1.0)
        b.key('Escape')
        time.sleep(0.4)
        b.js("window.__d = setInterval(() => { %s }, 100)" % DRAG)
        shot('拖进来')
        b.js("clearInterval(window.__d)")
        time.sleep(0.5)
        # 答案、给分表
        ai.delays = {'table': 5}
        q17, q19 = (next(q for q in desk.store.all('q-', 'xinjiaoyu') if q['no'] == x)['id'] for x in ('17', '19'))
        desk.upload('xinjiaoyu', q17, 'answer', '参考答案.png', answer)
        desk.table(q17)
        time.sleep(1.5)
        shot('AI 正在整理给分表', True)
        b.wait("document.querySelector('#g-table')", 14)
        shot('给分表', True)
        for sel, name in (('#g-kind', '换批法菜单'), ('#g-reans', '换一份答案菜单'), ('.fs[data-step="1"] .fs-acts button[title="更多"]', '题目菜单')):
            b.click_el(sel)
            shot(name)
            b.key('Escape')
        # 阅卷
        b.wait("document.querySelector('#g-start')", 5)
        center('#g-start')
        shot('可以启动了')
        b.click_el('#g-start')
        b.wait("document.querySelector('#g-live')", 8)
        center('#g-live')
        shot('启动了_还没连上')
        run = env.core.runners_by_key['xinjiaoyu']
        svc = run.service
        svc.handle({'op': 'page', 'block': '17', 'full': 12})
        svc.handle({'op': 'use', 'qid': q17, 'block': '17', 'full': 12})
        ai.delays = {}
        ai.grades = [[4, 8], [4, 4], [4, 6], [2, 4], [4, 8], [0, 2], [4, 6]]

        def grade(qid, k, final=None):
            paper = '%s-%d' % (qid, k)
            svc.handle({'op': 'grade', 'qid': qid, 'paper': paper, 'images': [fake_ai.data_url(R.draw_mark(stu[k % 3], k))], 'wait': 20})
            svc.handle({'op': 'save', 'qid': qid, 'paper': paper, 'code': 'A%02d' % k, 'progress': '%d/412' % k, 'mode': 'semi'})
            if final is not None:
                svc.handle({'op': 'final', 'qid': qid, 'paper': paper, 'score': final})
        for k, x in enumerate((12, 4, 10, 6, 12, 0, 10), 1):
            grade(q17, k, x)
        b.wait("document.querySelector('#g-changed')", 8)
        b.js("document.querySelector('#page-grade').scrollTop = 0")
        shot('改了几份', True)
        b.js("document.querySelector('#g-changed .chg-r .pic').click()")
        shot('看一份', wait=1.0)
        b.key('Escape')
        ai.delays = {'rules': 4}
        b.js("document.querySelector('#g-learn').click()")
        time.sleep(1.3)
        center('[data-job=rules]')
        shot('正在归纳')
        b.wait("document.querySelector('#g-sug')", 12)
        center('#g-sug')
        shot('建议的规则')
        b.js("document.querySelector('#g-apply').click()")
        b.wait("document.querySelector('#g-try')", 8)
        center('#g-try')
        shot('规则加好了')
        ai.delays, ai.grades = {'points': 1.2}, [[2, 2], [0, 0], [2, 4]]
        b.js("document.querySelector('#g-try').click()")
        time.sleep(2.2)
        shot('正在再批一遍')
        time.sleep(4)
        center('.tryrow')
        shot('再批完了')
        b.js("document.querySelector('#page-grade').scrollTop = 0")
        b.js("document.querySelector('#g-run .rl-head').click()")
        shot('运行记录', True)
        b.js("document.querySelector('#g-run .rl-head').click()")
        ai.delays = {}
        # 别的题型
        desk.table(q19, '', False)
        tab(q19, '#g-table')
        shot('按等级', True)
        e = desk.new_question('xinjiaoyu')['id']
        desk.patch(e, {'no': '作文', 'full': 60, 'text': ESSAY})
        desk.table(e, 'levels', True)
        b.js("window.yj.refresh()")
        time.sleep(1.2)
        tab(e, '.essay')
        shot('作文', True)
        m = desk.new_question('xinjiaoyu')['id']
        desk.patch(m, {'no': '12～14', 'full': 15, 'text': MATH})
        desk.table(m, 'blanks', True)
        b.js("window.yj.refresh()")
        time.sleep(1.2)
        tab(m, '.achip')
        shot('填空', True)
        for qid in (q19, e, m):
            grade(qid, 1, None)
        desk.patch(m, {'full': 20})
        time.sleep(1.2)
        shot('合计不对', True)
        # 没弄成、打字
        x = desk.new_question('xinjiaoyu')['id']
        desk.patch(x, {'no': '21', 'full': 10, 'text': '21．简述辛亥革命的历史意义。（10 分）'})
        b.js("window.yj.refresh()")
        time.sleep(1.2)
        tab(x, '#g-ans-ai')
        shot('打字的题_还没答案')
        ai.next['table'] = ['看不懂'] * 8
        b.js("document.querySelector('#g-ans-ai').click()")
        b.wait("document.querySelector('.fail')", 30)
        shot('整理失败')
        ai.next['table'] = []
        b.click_el('#g-ans-type')
        shot('打字放答案')
        b.key('Escape')
        time.sleep(0.4)
        b.js("document.querySelector('#g-add').click()")
        shot('再加一道题')
        run.stop()
        tab(x, '#g-ans-ai')
        b.click_el('.fs[data-step="1"] .fs-acts button[title="更多"]')
        b.js("[...document.querySelectorAll('.pop button')].find(t => t.textContent.includes('删掉这道题')).click()")
        shot('删题确认')
        b.key('Escape')
        time.sleep(0.4)
        for i in range(6):
            desk.patch(desk.new_question('xinjiaoyu')['id'], {'no': str(30 + i), 'full': 10, 'text': '第 %d 题' % (30 + i)})
        b.js("window.yj.refresh()")
        shot('很多题', wait=1.5)
        # 日志
        b.js("location.hash = '#/logs'")
        b.wait("document.querySelectorAll('#lg-rows .row').length > 6", 8)
        if not b.js("!!document.querySelector('#lg-group').offsetParent"):      # 窗口窄的时候列表默认收着
            b.click_el('#lg-toggle')
            time.sleep(0.4)
        for k in range(4):
            b.js("document.querySelectorAll('#lg-rows .row')[%d].click()" % k)
            b.wait("[...document.querySelectorAll('#lg-pages img')].every(i => i.complete)", 8)
            shot('日志_%d' % (k + 1))
        b.click_el('#lg-group')
        shot('日志_题目菜单')
        b.key('Escape')
        b.click_el('#page-logs .stage img')
        b.wait('document.querySelector(".lightbox img") && document.querySelector(".lightbox img").complete', 5)
        shot('日志_放大')
        b.key('Escape')
        for key, name in (('haoyuejuan', '阅小二'), ('ai2k12', '只有实验')):      # 3.0 以前的记录
            b.js("location.hash = '#/settings'")
            b.click_el('#page-settings .tile[data-key=%s]' % key)
            b.js("location.hash = '#/logs'")
            b.wait('document.querySelector("#page-logs .stats").textContent.includes("%s")' % name, 8)
            b.wait('[...document.querySelectorAll("#page-logs .stage img")].every(i => i.complete)', 8)
            shot('日志_' + name)
        print('网页上的错误：', b.errors)
    finally:
        b.close()
        env.close()
        ai.stop()


if __name__ == '__main__':
    main()
