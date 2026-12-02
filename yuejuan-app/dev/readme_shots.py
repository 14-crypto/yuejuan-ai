# -*- coding: utf-8 -*-
r"""README 里的截图（docs\img\*.png）：界面改了就重新拍一遍。题目、学生、分数全是编的，路径也换成通用的。
要在 PowerShell 里跑：python -X utf8 dev\readme_shots.py"""
import io
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_harness as H  # noqa: E402
import aiconf  # noqa: E402
import cdp  # noqa: E402
import core  # noqa: E402
import fake_ai  # noqa: E402
import mock_sites  # noqa: E402
import sites  # noqa: E402
from _paths import DEV_ROOT, PANEL  # noqa: E402

OUT = os.path.join(DEV_ROOT, 'docs', 'img')
ROOT_SHOWN = 'C:\\Users\\老师\\AppData\\Local\\AI阅卷助手\\阅卷记录'
EXT_SHOWN = 'D:\\AI阅卷助手\\浏览器扩展'
PRINT = ('body{margin:0;background:#fff}.p{width:1000px;box-sizing:border-box;padding:56px 66px;font:22px/1.75 "SimSun",serif;color:#111}h1{font:bold 30px/1.6 "SimHei";text-align:center;margin:0 0 6px}h2{font:bold 24px "SimHei";margin:22px 0 8px}'
         '.c{text-align:center}.m{font-family:"KaiTi";text-indent:2em}')
HAND = 'body{margin:0;background:#fcfcfa}.p{width:1000px;box-sizing:border-box;padding:34px 46px 46px;font:30px/1.75 "STXingkai","KaiTi";color:#1b2a55}.n{font:20px "SimSun";color:#555}'
CHOICE = ''.join('<div>%d．下列关于明清时期经济与社会变化的说法，正确的是（　　）<br>　A．……　　B．……　　C．……　　D．……</div>' % i for i in range(1, 11))
Q = fake_ai.TEXT17.split('\n')
P1 = '<h1>2026～2027 学年第一学期期中考试<br>高二历史试题</h1><div class="c">（满分 100 分，考试时间 75 分钟）</div><h2>一、选择题：本大题共 16 小题，每小题 3 分，共 48 分。</h2>' + CHOICE
P2 = '<h2>二、非选择题：本大题共 4 小题，共 52 分。</h2>' + ''.join('<div%s>%s</div>' % (' class="m"' if '材料' in x[:3] else '', x) for x in Q) + (
    '<div style="margin-top:20px">18．（13 分）阅读材料，完成下列要求。</div><div class="m">材料　1901 年清政府宣布实行“新政”：编练新军，裁撤绿营；奖励实业，颁布《商人通例》《公司律》；废除科举，兴办学堂，派遣留学生；改革官制。</div>'
    '<div>（1）根据材料，概括清末新政的主要内容。（6 分）</div><div>（2）结合所学知识，评价清末新政。（7 分）</div>')
P3 = ('<div>19．（12 分）有学者认为“近代中国的每一次开放，都伴随着一次观念的更新”。请结合中国近代史的史实，围绕上述观点自拟论题并加以论述。（要求：论题明确，史实准确，论证充分，表述清晰。）</div>'
      '<div style="margin-top:26px">20．（15 分）阅读材料，回答问题。</div><div class="m">材料　1978 年以后，我国农村普遍推行家庭联产承包责任制。到 1984 年，粮食产量比 1978 年增加 1 亿多吨，农民人均纯收入由 134 元增加到 355 元。</div>'
      '<div>（1）根据材料，指出农村改革取得的成就。（5 分）</div><div>（2）结合所学知识，说明农村改革的历史意义。（10 分）</div>')
ANS = '<h1>高二历史参考答案及评分细则</h1><h2>17．（12 分）</h2><div>%s</div>' % '</div><div>'.join(fake_ai.ANSWER17.split('\n'))
S = ['(1) ① 民营手工业超过官营，成为主流。② 出现了像盛泽镇这样专门从事丝织业的市镇。<br>(2) ① 农业发展，桑、棉等经济作物种得多了，还有玉米、番薯这些高产作物。② 商品经济发展，市场大了。③ 赋税折银，束缚少了。④ 美洲白银流进来。',
     '(1) 手工业越来越发达，织布的人多了，日夜不停。出现了机户和机工，这是雇佣关系。<br>(2) 经济发展，人口也多了，劳动力多。政府重视手工业。',
     '(1) 由官营变成民营为主；有了雇佣关系。<br>(2) 白银货币化，赋役折银；江南人多地少，粮食从湖广运来，可以种桑种棉。']
WHY = [('写了“民营手工业超过官营”“专门从事丝织业的市镇”', '写了农业、商品经济、赋税折银、白银流入四点'), ('写了“雇佣关系”；“织布的人多了”', '写了“劳动力多”；“经济发展”'), ('写了“民营为主”“雇佣关系”', '写了“白银货币化，赋役折银”“粮食从湖广运来”')]


def draw(b, css, body, scale=1.3):
    """把一段网页画成图（PNG 字节）"""
    b.js('document.open(); document.write(%r); document.close()' % ('<!doctype html><meta charset="utf-8"><style>%s</style><div class="p">%s</div>' % (css, body)))
    time.sleep(0.25)
    b.viewport(1000, b.js("Math.ceil(document.querySelector('.p').getBoundingClientRect().height)"), scale)
    time.sleep(0.15)
    p = os.path.join(H.OUT, 'draw.png')
    b.shot(p)
    with open(p, 'rb') as f:
        return f.read()


def main():
    os.makedirs(OUT, exist_ok=True)
    core.BUILD_INFO, core.PANEL_DIR = {}, PANEL
    web = mock_sites.Web()
    for p in sites.SITES:
        web.allow(p)
    ai = fake_ai.FakeAI()
    env = H.Env(site='zhixue')
    env.core.ext_dir = EXT_SHOWN
    core.update_settings(lambda s: aiconf.to_settings(s, ai.base, 'sk-' + 'x' * 32, 'deepseek-v4.1-flash'))
    desk = env.core.desk
    p = env.core.store.jsonl_path('zhixue')
    if os.path.exists(p):
        os.remove(p)
    desk.records('zhixue').forget()
    b = cdp.Edge(1000, 800)

    def shot(name, sel=None, h=None):
        b.js("document.querySelectorAll('.toast').forEach(t => t.remove())")
        if sel:
            b.js("document.querySelector(%r).scrollIntoView({block: 'end'})" % sel)
        if h:
            b.viewport(1440, h, 1.2)
        time.sleep(0.6)
        b.shot(os.path.join(OUT, name + '.png'))
        print('截图', name)

    try:
        papers = [draw(b, PRINT, x) for x in (P1, P2, P3)]
        answer = draw(b, PRINT, ANS)
        stu = [draw(b, HAND, '<div class="n">17．</div><div>%s</div>' % x) for x in S]
        b.viewport(1440, 900, 1.2)
        q = urllib.parse.urlencode({'v': env.core.ext_version, 'b': 'Edge', 'id': 'abcdefghijklmnopabcdefghijklmnop'})
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:%d/hello?%s' % (env.hub.port, q), timeout=3).read()
        b.goto(env.url)
        b.wait("window.yj && window.yj.boot && document.querySelector('#g-drop')", 15)
        b.wait("!document.querySelector('#g-need').firstChild", 10)
        core.emit = lambda *a: None
        did = ''
        for i, x in enumerate(papers):
            did = desk.upload('zhixue', did, 'question', '期中试卷_%d.png' % (i + 1), x)['id']
        fake_ai.FOUND[1] = fake_ai.FOUND[1][:5] + ((55, 640),)
        fake_ai.FOUND[2] = fake_ai.FOUND[2][:5] + ((650, 985),)
        desk.find(did)
        b.wait("document.querySelectorAll('#g-picks .pickq').length === 5", 10)
        b.click_el('#g-picks .pickq:nth-child(2)')
        b.click_el('#g-picks .pickq:nth-child(4)')
        c = b.center('#g-picks .pickq:nth-child(2)')
        b.mouse('mouseMoved', c[0], c[1], button='none', clicks=0)
        shot('pick', h=820)
        b.viewport(1440, 900, 1.2)
        b.click_el('#g-pick')
        b.wait("document.querySelector('#g-text')", 10)
        q17 = next(x for x in desk.store.all('q-', 'zhixue') if x['no'] == '17')['id']
        desk.upload('zhixue', q17, 'answer', '参考答案.png', answer)
        desk.table(q17)
        b.wait("document.querySelector('#g-table') && !document.querySelector('[data-job]')", 10)
        time.sleep(0.4)
        shot('table', h=980)
        desk.active['zhixue'] = q17
        env.core.runners_by_key['zhixue'].start(lambda *_: None)
        time.sleep(0.5)
        svc = env.core.runners_by_key['zhixue'].service
        svc.handle({'op': 'page', 'block': '17', 'full': 12})
        desk.patch(q17, {'rows': [dict(r, unsure='') for r in desk.store.get(q17)['rows']]})
        marks = [([4, 8], 12, 0), ([4, 4], 2, 1), ([4, 6], 6, 2), ([4, 8], 12, 0), ([4, 6], 10, 2), ([4, 8], 12, 0), ([2, 4], 4, 1), ([4, 8], 12, 0), ([4, 6], 10, 2), ([4, 8], 12, 0)]
        for n, (a, fin, k) in enumerate(marks, 1):
            pic = draw_mark(stu[k], n)
            ai.say('points', {'transcript': S[k].replace('<br>', '\n'), 'points': [{'id': i + 1, 'got': a[i], 'why': WHY[k][i], 'unsure': False} for i in (0, 1)], 'limit': None, 'review': '', 'comment': '要点比较全。' if sum(a) > 9 else '原因答得笼统。'})
            svc.handle({'op': 'grade', 'qid': q17, 'paper': 'p%d' % n, 'images': [fake_ai.data_url(pic)], 'wait': 15})
            svc.handle({'op': 'save', 'qid': q17, 'paper': 'p%d' % n, 'code': '2026%04d' % (n * 37), 'progress': '%d/412' % n, 'mode': 'semi'})
            svc.handle({'op': 'final', 'qid': q17, 'paper': 'p%d' % n, 'score': fin})
        b.viewport(1440, 900, 1.2)
        b.wait("document.querySelectorAll('#g-changed .chg-r').length === 2", 8)
        b.js("document.querySelector('#page-grade').scrollTop = 0")
        desk.note(q17, q17 + '|p2', '只写“经济发展”太笼统，不给分')
        b.js("(() => { const t = document.querySelectorAll('#g-changed .mini')[1]; t.value = '只写“经济发展”太笼统，不给分'; })()")
        shot('grade', h=960)
        b.viewport(1440, 900, 1.2)
        b.js("document.querySelector('#g-learn').click()")
        b.wait("document.querySelector('#g-sug')", 10)
        shot('rules', '#g-run')
        # 阅卷日志
        b.viewport(1560, 900, 1.2)
        b.js("location.hash = '#/logs'")
        b.wait("document.querySelectorAll('#lg-rows .row').length > 8", 8)
        for _ in range(3):
            b.key('ArrowDown')
            time.sleep(0.3)
        b.wait("[...document.querySelectorAll('#lg-pages img')].every(i => i.complete && i.naturalWidth > 0)", 8)
        b.mouse('mouseMoved', 900, 20, button='none', clicks=0)
        shot('logs')
        # 设置
        b.js("location.hash = '#/settings'")
        b.wait("document.querySelector('#page-settings.active')", 3)
        time.sleep(0.5)
        b.js("document.querySelector('#ai-base').value = 'https://api.example.com'")
        b.js("document.querySelector('#dd-path').textContent = %r; document.querySelector('#dd-note').textContent = '当前为默认位置'" % ROOT_SHOWN)
        shot('settings')
        # 网页上的面板
        mock_sites.answer_image = lambda v, i: stu[0]
        desk.auto_ok(q17)
        ai.next.clear()
        ai.say('points', {'transcript': S[0].replace('<br>', '\n'), 'points': [{'id': i + 1, 'got': (4, 8)[i], 'why': WHY[0][i], 'unsure': False} for i in (0, 1)], 'limit': None, 'review': '', 'comment': '变化答到两点，原因答得比较全。'})
        b.viewport(1440, 820, 1.2)
        b.goto(web.url('zhixue', sites.BY_KEY['zhixue']['port'], n=412))
        b.wait("window.__yjGrader && window.__yjGrader.S.online && window.__mock && window.__mock.goto", 12)
        b.js("document.querySelector('.bar b').textContent = '网上阅卷'")
        b.js("window.__mock.goto(10)")
        time.sleep(0.8)
        b.js("(() => { const s = document.querySelector('#zxg-root').shadowRoot.querySelector('.p').style; s.left = '1030px'; s.top = '150px'; })()")      # 别挡住打分的框
        b.js("document.querySelector('#zxg-root').shadowRoot.querySelector('.go').click()")
        b.wait("window.__yjGrader.S.shown && window.__yjGrader.S.shown.kind === 'entry'", 12)
        time.sleep(0.5)
        b.shot(os.path.join(OUT, 'panel.png'))
        print('截图 panel')
        print('报错：', b.errors)
    finally:
        b.close()
        env.close()
        ai.stop()
        web.stop()


def draw_mark(png, n):
    """每一份的图都不一样（同一张图会被当成同一份）：右下角点几个小点"""
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(png)).convert('RGB')
    d = ImageDraw.Draw(im)
    for k in range(n):
        d.point((im.width - 4 - k * 2, im.height - 4), fill='#EDEDEA')
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return buf.getvalue()


if __name__ == '__main__':
    main()
