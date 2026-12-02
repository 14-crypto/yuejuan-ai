# -*- coding: utf-8 -*-
r"""
真窗口冒烟测试：打开真的软件窗口（WebView2），看能启动、界面加载出来、原卷图显示得出来、关窗口的确认对不对。
设置、阅卷记录、浏览器目录都指向临时目录；YJ_INSTANCE 让它能和你自己开着的软件同时开。
在窗口里点按钮走的是 WebView2 的调试端口（只发给这个窗口里的网页），不动真实的鼠标键盘；截图用 PrintWindow，只截这个窗口。

用法：python -X utf8 dev\smoke_exe.py              测打包好的 AI阅卷助手.exe
      python -X utf8 dev\smoke_exe.py --source     测源码（python app.py）：打包前先用它看一眼
      python -X utf8 dev\smoke_exe.py 路径\某个.exe
      加 --only crash,reopen 只跑某几项（first_run logs grade running session_end crash reopen double_launch data_dir dark_title）
截图在 %TEMP%\yj_smoke\。「启动服务、关窗口要确认」那一项要 8760、8767 端口空着（软件开着就跳过）。
"""
import base64
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import time
import urllib.request

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC, EXE as DEFAULT_EXE  # noqa: E402
import fake_ai  # noqa: E402
import fake_data  # noqa: E402
import winapp  # noqa: E402

SOURCE = '--source' in sys.argv
ONLY = sys.argv[sys.argv.index('--only') + 1].split(',') if '--only' in sys.argv else []
ARGS = [a for a in sys.argv[1:] if not a.startswith('--') and a != ','.join(ONLY)]
EXE = ARGS[0] if ARGS else DEFAULT_EXE
OUT = os.path.join(tempfile.gettempdir(), 'yj_smoke')
RESULTS = []
SKIPPED = []


def check(name, cond, detail=''):
    RESULTS.append((name, bool(cond)))
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % str(detail)[:400]), flush=True)
    return bool(cond)


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) != 0


def cmd(*args):
    if SOURCE:
        return [sys.executable, '-X', 'utf8', os.path.join(APP_SRC, 'app.py'), *args]
    return [EXE, *args]


def open_app(tag, args, settings=None):
    sdir = os.path.join(OUT, 'settings_' + tag)
    os.makedirs(sdir, exist_ok=True)
    if settings is not None:
        with open(os.path.join(sdir, 'settings.json'), 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False)
    return winapp.App(cmd(*args), sdir, os.path.join(OUT, 'fake_edge'), instance='smoke-' + tag, cwd=APP_SRC if SOURCE else None)


def started(app, label):
    ok = check('[%s] 软件启动了，出现了自己的窗口' % label, app.wait_window(60))
    ok = ok and check('[%s] 窗口里的界面加载出来了（连得上、取到了 boot）' % label, app.attach(40))
    return ok


def not_blank(img):
    return len(img.resize((40, 40)).getcolors(100000) or []) > 20


def run_log(data_dir):
    p = os.path.join(data_dir, '运行记录.log')
    return open(p, encoding='utf-8', errors='replace').read() if os.path.exists(p) else ''


def scenario_first_run():
    label = '全新设置'
    data = os.path.join(OUT, 'data_first')
    app = open_app('first', ['--data', data])
    try:
        if not started(app, label):
            return
        p = app.page
        boot = p.js('yj.boot')
        check('[%s] 版本号对、%s' % (label, '直接跑源码（没有打包时间）' if SOURCE else '带着打包时间'),
              boot['version'] and (not boot['built'] if SOURCE else bool(boot['built'])), '%s %s' % (boot['version'], boot['built']))
        check('[%s] 没选过网站：停在「改卷」页，先选网站' % label, p.js('location.hash') == '#/grade' and p.js("document.querySelectorAll('#g-nosite .tile').length") == 4, p.js('location.hash'))
        x, y, w, h = winapp.window_rect(app.hwnd)
        inner = p.js('[innerWidth, innerHeight]')
        check('[%s] 窗口够大（网页区不小于 960×620）' % label, inner[0] >= 960 and inner[1] >= 600, str(inner))
        time.sleep(1.0)
        img = app.grab(os.path.join(OUT, 'first_grade.png'))
        check('[%s] 窗口截图有内容（不是白板）' % label, not_blank(img))
        check('[%s] 字体、图标字体都加载了' % label, p.js("document.fonts.check('16px \"Segoe Fluent Icons\"') || document.fonts.check('16px \"Segoe MDL2 Assets\"')"))
        check('[%s] 网页里没有 JS 报错' % label, not p.errors, str(p.errors[:3]))
        ico = os.path.join(APP_SRC, 'app.ico')
        for what, big, px in (('标题栏', False, winapp.user32.GetSystemMetrics(49)), ('任务栏、Alt+Tab', True, winapp.user32.GetSystemMetrics(11))):
            got = winapp.window_icon(app.hwnd, big)
            check('[%s] %s的图标用的是 app.ico 里 %d 像素的那一张（不是拿别的尺寸硬缩的）' % (label, what, px),
                  winapp.same_picture(got, winapp.ico_image(ico, px)), got and got.size)
        if not SOURCE:
            check('[%s] exe 文件的图标和 app.ico 一样（16、32、48、256 像素都对）' % label,
                  all(winapp.same_picture(winapp.exe_icon(EXE, s), winapp.ico_image(ico, s)) for s in (16, 32, 48, 256)))
    finally:
        ok, asked = app.close()
        check('[%s] 点叉关闭：没有服务在运行，不问、直接退出' % label, ok and not asked, 'exit=%s asked=%s' % (ok, asked))
        if not ok:
            app.kill()
        check('[%s] 运行记录里没有 Traceback' % label, 'Traceback' not in run_log(data), run_log(data)[-400:])


def scenario_logs():
    label = '日志页'
    data = os.path.join(OUT, 'data_logs')
    fake_data.write(data, ['haoyuejuan'])
    app = open_app('logs', ['--data', data, '--site', '阅小二', '--page', 'logs'])
    try:
        if not started(app, label):
            return
        p = app.page
        check('[%s] 停在「阅卷日志」页，列出了 646 篇' % label, p.wait("location.hash === '#/logs' && document.querySelectorAll('#lg-rows .row').length === 646", 15),
              p.js("document.querySelectorAll('#lg-rows .row').length"))
        check('[%s] 原卷图在真窗口里显示出来了' % label, p.wait("document.querySelectorAll('#lg-pages img').length && [...document.querySelectorAll('#lg-pages img')].every(i => i.complete && i.naturalWidth > 0)", 15))
        time.sleep(0.8)
        img = app.grab(os.path.join(OUT, 'logs.png'))
        w, h = img.size
        mid = img.crop((int(w * 0.36), int(h * 0.25), int(w * 0.62), int(h * 0.85)))
        colors = len(mid.resize((80, 80)).getcolors(100000) or [])
        check('[%s] 截图中间是原卷图（颜色丰富，不是空白底）' % label, colors > 60, '颜色数 %d' % colors)
        p.key('ArrowRight')
        p.key('ArrowRight')
        check('[%s] 按 → 翻到第 3 篇' % label, p.wait("document.querySelector('#lg-pos').textContent.startsWith('3 /')", 5), p.js("document.querySelector('#lg-pos').textContent"))
        # 窗口缩小：网页跟着排版，没有横向滚动条，列表自动收起
        winapp.user32.MoveWindow(app.hwnd, 60, 60, 1000, 660, True)
        time.sleep(1.2)
        check('[%s] 窗口缩小到 1000 宽：没有横向溢出，列表自动收起' % label,
              p.js("document.documentElement.scrollWidth <= innerWidth && !!document.querySelector('.logs-body.nolist')"), p.js('innerWidth'))
        app.grab(os.path.join(OUT, 'logs_small.png'))
        p.key('ArrowRight')      # 刚翻到第 4 篇就立刻关窗口：也要记成看过
        p.wait("document.querySelector('#lg-pos').textContent.startsWith('4 /')", 3)
    finally:
        ok, asked = app.close()
        check('[%s] 点叉关闭：直接退出' % label, ok and not asked)
        if not ok:
            app.kill()
    vj = os.path.join(data, '阅小二', '已查看.json')
    ids = json.load(open(vj, encoding='utf-8')).get('ids') if os.path.isfile(vj) else []
    check('[%s] 关窗口时“看过了”的记录存好了（4 篇，包括刚翻到就关的那篇）' % label, len(ids or []) == 4, '%s %s' % (vj, len(ids or [])))


def scenario_grade():
    """「改卷」页在真窗口里走一遍：放 PDF（Windows 自带的 PDF 组件在打包以后还能用）、放答案、启动、面板批一份、改过分的列出来"""
    label = '改卷'
    if not (port_free(8760) and port_free(8767)):
        SKIPPED.append('8760 / 8767 端口被占着（AI 阅卷助手开着？）：「改卷」没测')
        return
    ai = fake_ai.FakeAI()
    data = os.path.join(OUT, 'data_grade')
    app = open_app('grade', ['--data', data, '--site', '阅小二', '--page', 'grade'], settings={'platform': 'haoyuejuan', 'ai': {'base': ai.base, 'key': 'sk-smoke-test-0123456789'}})
    try:
        if not started(app, label):
            return
        p = app.page
        pdf = io.BytesIO()
        pages = [Image.open(io.BytesIO(fake_ai.paper_image('第 %d 页' % i))) for i in (1, 2, 3)]
        pages[0].save(pdf, 'PDF', save_all=True, append_images=pages[1:])
        js = """(() => { const f = (b64, name, type) => new File([Uint8Array.from(atob(b64), c => c.charCodeAt(0))], name, {type}); const dt = new DataTransfer(); dt.items.add(f('%s', '%s', '%s')); document.body.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); })()"""
        check('[%s] 「改卷」页：放题目的地方出来了' % label, p.wait("document.querySelector('#g-drop')", 8))
        p.js(js % (base64.b64encode(pdf.getvalue()).decode(), '卷子.pdf', 'application/pdf'))
        check('[%s] 放进来一份三页的 PDF：拆成三张图，AI 认出 5 道题' % label, p.wait("document.querySelectorAll('#g-b1 .thumb[data-f]').length === 3 && document.querySelectorAll('#g-picks .pickq').length === 5", 40), p.js("document.querySelector('#g-b1').textContent")[:200])
        time.sleep(0.6)
        app.grab(os.path.join(OUT, 'grade_pick.png'))
        p.click_el('#g-picks .pickq:nth-child(2)')
        p.click_el('#g-pick')
        check('[%s] 选了 17 题：题目抄好了' % label, p.wait("document.querySelector('#g-text') && document.querySelector('#g-text').value.includes('盛泽镇')", 15))
        p.js(js % (base64.b64encode(fake_ai.paper_image('答案')).decode(), '答案.png', 'image/png'))
        check('[%s] 粘贴答案：整理成给分表，合计一致' % label, p.wait("document.querySelector('#g-total') && document.querySelector('#g-total').textContent.includes('和满分一致')", 15), p.js("document.querySelector('#g-b2').textContent")[:200])
        time.sleep(0.6)
        app.grab(os.path.join(OUT, 'grade_table.png'))
        p.click_el('#g-start')
        check('[%s] 启动' % label, p.wait("document.querySelector('#g-live')", 10) and not port_free(8767))

        def op(**kw):
            req = urllib.request.Request('http://127.0.0.1:8767/log', data=json.dumps(kw).encode(), headers={'Content-Type': 'application/json', 'Origin': 'https://www.haoyuejuan.com'})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=40) as r:
                return json.loads(r.read())
        js_text = urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:8767/grader.js', timeout=5).read().decode('utf-8')
        check('[%s] 网页要的面板脚本是完整的' % label, '__yjPanel' in js_text and 'hyg-root' in js_text and '阅小二' in js_text and len(js_text) > 40000, len(js_text))
        r = op(op='page', block='17', full=12)
        check('[%s] 面板连上：告诉它用哪道题' % label, r['q'] and r['q']['label'] == '17 题' and p.wait("document.querySelector('#g-live:not(.wait)')", 5), r)
        qid = r['q']['id']
        ai.grades = [[4, 6]]
        r = op(op='grade', qid=qid, paper='S1', images=[fake_ai.data_url(fake_ai.paper_image('作答'))], wait=20)
        check('[%s] 批一份：AI 给 10 分' % label, r['state'] == 'done' and r['result']['score'] == 10, r)
        op(op='save', qid=qid, paper='S1', code='20260001', mode='semi')
        op(op='final', qid=qid, paper='S1', score=4)
        check('[%s] 老师改成 4 分：列在「你改过分的」里' % label, p.wait("document.querySelectorAll('#g-changed .chg-r').length === 1", 6))
        p.js("document.querySelector('#g-changed').scrollIntoView({block: 'center'})")
        check('[%s] 答题图的小图显示出来了' % label, p.wait("(i => i && i.complete && i.naturalWidth > 0)(document.querySelector('#g-changed .pic img'))", 6))
        time.sleep(0.5)
        app.grab(os.path.join(OUT, 'grade_changed.png'))
        check('[%s] 网页里没有 JS 报错' % label, not p.errors, str(p.errors[:3]))
    finally:
        ok, _ = app.close()
        if not ok:
            app.kill()
        ai.stop()
    log = run_log(data)
    check('[%s] 题目、答题图、日志都存在这台电脑的阅卷记录里' % label, os.path.isdir(os.path.join(data, '题目')) and os.path.isfile(os.path.join(data, '阅小二', 'haoyuejuan_log.jsonl')) and len(os.listdir(os.path.join(data, '阅小二', 'haoyuejuan_images'))) == 1)
    check('[%s] 运行记录里没有 Traceback、没有 Key' % label, 'Traceback' not in log and 'sk-smoke' not in log, log[-500:])


def scenario_running():
    label = '服务运行中关窗口'
    if not (port_free(8760) and port_free(8767)):
        SKIPPED.append('8760 / 8767 端口被占着（AI 阅卷助手开着？）：「运行中关窗口要确认」没测')
        return
    data = os.path.join(OUT, 'data_run')
    app = open_app('run', ['--data', data, '--site', '阅小二', '--start', '--page', 'grade'],
                   settings={'platform': 'haoyuejuan', 'ai': {'base': 'http://127.0.0.1:9', 'key': 'sk-smoke-test-0123456789'}})
    try:
        if not started(app, label):
            return
        p = app.page
        check('[%s] --start：阅小二服务起来了，界面显示运行中' % label,
              p.wait("window.yj && yj.state && yj.state.services.haoyuejuan.state === 'on'", 30) and not port_free(8767))
        time.sleep(0.5)
        app.grab(os.path.join(OUT, 'running.png'))
        app.post_close()
        check('[%s] 点叉：网页里弹出“要关闭软件吗？”，窗口还在' % label, p.wait("document.querySelector('.modal') && document.querySelector('.modal').textContent.includes('要关闭软件吗')", 5)
              and app.alive())
        time.sleep(0.4)
        app.grab(os.path.join(OUT, 'running_close_confirm.png'))
        app.click_modal('继续阅卷')
        time.sleep(1.0)
        check('[%s] 点「继续阅卷」：不关，服务还在' % label, app.alive() and not port_free(8767) and not p.js("!!document.querySelector('.modal')"))
        app.post_close()
        p.wait("document.querySelector('.modal')", 5)
        app.click_modal('关闭')
        check('[%s] 再点叉、点「关闭」：软件退出' % label, app.wait_exit(15))
        check('[%s] 端口都放开了' % label, port_free(8767) and port_free(8760))
    finally:
        if app.alive():
            app.kill()
    log = run_log(data)
    check('[%s] 运行记录里有“已停止”，没有 Traceback' % label, '已停止' in log and 'Traceback' not in log, log[-400:])


def ebwebview_leftovers():
    """%TEMP% 里 WebView2 的临时数据文件夹（pywebview 默认每次新建一个，强制结束时会留下）"""
    t = tempfile.gettempdir()
    return {n for n in os.listdir(t) if n.startswith('tmp') and os.path.isdir(os.path.join(t, n, 'EBWebView'))}


def unpack_dirs():
    """单个 exe 打开时解压到 %TEMP%\\_MEI… 的文件夹（强制结束时会留下，约 60 MB）"""
    t = tempfile.gettempdir()
    return {n for n in os.listdir(t) if n.startswith('_MEI') and os.path.isfile(os.path.join(t, n, 'assets', 'panel', 'core.js'))}


RUN_SETTINGS = {'platform': 'haoyuejuan', 'ai': {'base': 'http://127.0.0.1:9', 'key': 'sk-smoke-test-0123456789'}}


def open_running(tag, label):
    app = open_app(tag, ['--data', os.path.join(OUT, 'data_' + tag), '--site', '阅小二', '--start', '--page', 'grade'], settings=RUN_SETTINGS)
    ok = started(app, label) and check('[%s] 服务起来了' % label, app.page.wait("window.yj && yj.state && yj.state.services.haoyuejuan.state === 'on'", 30))
    return app, ok


def modal_shown(p, t=3):
    return p.wait("document.querySelector('.modal')", t)


def scenario_session_end():
    label = 'Windows 关机'
    if not (port_free(8760) and port_free(8767)):
        SKIPPED.append('8760 / 8767 端口被占着：「关机时不拦着 Windows」没测')
        return
    QUERY, END = 0x0011, 0x0016
    app, ok = open_running('session', label)
    try:
        if not ok:
            return
        p = app.page
        r = app.send(QUERY)
        check('[%s] 服务运行中，Windows 问能不能关机：回答可以（不拦着）' % label, r == 1, r)
        time.sleep(1.0)
        check('[%s] 这时不弹“要关闭软件吗？”' % label, not modal_shown(p, 1))
        r = app.send(END, 0)      # 别的程序把关机取消了
        time.sleep(0.5)
        check('[%s] 关机被取消：软件还好好的，服务还在运行' % label, app.alive() and not port_free(8767) and not port_free(8760)
              and p.js("window.yj && yj.state && yj.state.services.haoyuejuan.state === 'on'"), r)
        time.sleep(10.5)
        app.post_close()
        check('[%s] 关机取消以后点叉：照常先问一声' % label, modal_shown(p, 5))
        app.click_modal('继续阅卷')
        time.sleep(0.5)
        winapp.user32.PostMessageW(app.hwnd, winapp.WM_CLOSE, 0, 0)     # 任务栏右键「关闭窗口」、任务管理器的「结束任务」发的是这个
        check('[%s] 关机取消以后从任务栏关：也照常先问一声' % label, modal_shown(p, 5))
        app.click_modal('继续阅卷')
        time.sleep(0.5)
        app.send(QUERY)
        app.send(END, 1)          # 真的要关机了
        check('[%s] 真的关机：软件自己退出' % label, app.wait_exit(15))
        check('[%s] 退出时把服务停了、端口放开' % label, port_free(8767) and port_free(8760))
        log = run_log(os.path.join(OUT, 'data_session'))
        check('[%s] 运行记录里有“已停止”，没有 Traceback' % label, '已停止' in log and 'Traceback' not in log, log[-400:])
    finally:
        if app.alive():
            app.kill()


def scenario_crash():
    label = '网页崩溃'
    if not (port_free(8760) and port_free(8767)):
        SKIPPED.append('8760 / 8767 端口被占着：「网页崩溃 / 卡死」没测')
        return
    app, ok = open_running('crash', label)
    try:
        if not ok:
            return
        try:
            app.page.send('Page.crash', timeout=3)     # 让显示界面的进程崩掉
        except Exception:
            pass
        time.sleep(1.5)
        back = app.reattach(120)                           # 浏览器内核崩溃时要先写一份转储，写完软件才收到通知：一般一秒多，偶尔要几十秒
        check('[%s] 显示界面的进程崩了：自动重新加载，界面回来了' % label, back and app.page.wait("window.yj && yj.state && yj.state.services.haoyuejuan.state === 'on'", 15))
        check('[%s] 崩溃的时候服务一直在运行' % label, not port_free(8767))
        check('[%s] 没有弹出多余的消息框' % label, app.message_box(1) is None)
        check('[%s] 运行记录里记了一笔' % label, '网页进程出了问题' in run_log(os.path.join(OUT, 'data_crash')))
        # 网页卡死：点叉也要关得掉
        app.page.js("setTimeout(() => { const t = Date.now(); while (Date.now() - t < 40000) { /* 卡住 40 秒 */ } }, 50); 1")
        time.sleep(0.5)
        t0 = time.time()
        app.post_close()
        box = app.message_box(12)
        check('[%s] 网页卡死时点叉：过几秒用系统的消息框问（不会关不掉）' % label, box and 'AI 阅卷就停了' in app.box_text(box), '%.1f 秒 %s' % (time.time() - t0, app.box_text(box) if box else '没弹'))
        if box:
            app.box_click(box, 7)
            time.sleep(1.0)
            check('[%s] 点「否」：不关' % label, app.alive() and not port_free(8767))
            app.post_close()
            box = app.message_box(12)
            app.box_click(box, 6)
            check('[%s] 再点叉、点「是」：关掉了' % label, app.wait_exit(20))
            check('[%s] 端口都放开了' % label, port_free(8767) and port_free(8760))
    finally:
        if app.alive():
            app.kill()


def scenario_reopen():
    label = '刚关又开'
    data = os.path.join(OUT, 'data_reopen')
    app = open_app('reopen', ['--data', data, '--page', 'settings'])
    second = None
    try:
        if not started(app, label):
            return
        left0, mei0 = ebwebview_leftovers(), unpack_dirs()
        app.post_close()
        time.sleep(0.25)                      # 窗口刚关，进程还在收尾
        was_alive = app.alive()
        second = open_app('reopen', ['--data', data, '--page', 'settings'])
        ok = second.wait_window(40) and second.attach(40)
        check('[%s] 关掉马上再打开（上一个%s）：照常打开，不会没反应' % (label, '还在收尾' if was_alive else '已经退完'), ok)
        check('[%s] 上一个退干净了' % label, app.wait_exit(10))
        # 又双击了一次：不开第二个窗口，后来的那个自己退出
        third = open_app('reopen', ['--data', data, '--page', 'settings'])
        check('[%s] 开着的时候再双击：后来的自己退出，窗口还是只有一个' % label, third.wait_exit(25) and second.alive() and not winapp.windows_of(third.proc.pid))
        third.kill()
        # 被强制结束（任务管理器、断电）：不在 %TEMP% 里留东西，下次照常打开
        second.kill()
        time.sleep(1.0)
        for n in unpack_dirs() - mei0:       # 故意强制结束留下的解压文件夹，自己清掉（平时是软件下次打开时清）
            shutil.rmtree(os.path.join(tempfile.gettempdir(), n), ignore_errors=True)
        check('[%s] 被强制结束：没有在 %%TEMP%% 里留下 WebView2 的临时文件夹' % label, ebwebview_leftovers() <= left0, ebwebview_leftovers() - left0)
        second = open_app('reopen', ['--data', data, '--page', 'settings'])
        check('[%s] 被强制结束以后再打开：正常' % label, second.wait_window(40) and second.attach(40))
        p = second.page
        f = os.path.join(OUT, 'drop.txt')
        open(f, 'w').write('x')
        for t in ('dragEnter', 'dragOver', 'drop'):
            p.send('Input.dispatchDragEvent', {'type': t, 'x': 500, 'y': 300, 'data': {'items': [], 'files': [f], 'dragOperationsMask': 1}})
        time.sleep(1.0)
        check('[%s] 往真窗口里拖文件：界面还在' % label, p.js("location.href").startswith('http://127.0.0.1') and p.js("!!document.querySelector('#nav')"))
        ok, _ = second.close()
        check('[%s] 正常关闭：WebView2 的数据文件夹清空了' % label, ok and not os.path.exists(os.path.join(OUT, 'settings_reopen', 'webview', 'EBWebView')),
              os.listdir(os.path.join(OUT, 'settings_reopen')))
    finally:
        for a in (app, second):
            if a is not None and a.alive():
                a.kill()


def scenario_double_launch():
    label = '连着双击两次'
    data = os.path.join(OUT, 'data_double')
    a = open_app('double', ['--data', data, '--page', 'settings'])
    b = open_app('double', ['--data', data, '--page', 'settings'])
    try:
        end = time.time() + 40
        while time.time() < end and a.alive() and b.alive():
            time.sleep(0.2)
        time.sleep(0.5)
        alive = [x for x in (a, b) if x.alive()]
        check('[%s] 只留下一个，另一个自己退出' % label, len(alive) == 1, len(alive))
        if len(alive) == 1:
            check('[%s] 留下的那个窗口正常' % label, alive[0].wait_window(20) and alive[0].attach(20))
            alive[0].close()
    finally:
        for x in (a, b):
            if x.alive():
                x.kill()


def scenario_data_dir():
    """没有用 --data 指定的时候：阅卷记录放哪、设置里的位置用不了、老设置里的明文 Key。
    exe 要复制一份到别处跑：它旁边的「阅卷记录」是你真的记录，不能碰（也不能放进 %TEMP%：软件会以为是在压缩包里直接打开的）"""
    label = '阅卷记录放哪'
    home = os.path.join(os.path.dirname(EXE), '_smoke_tmp')
    exe = os.path.join(home, 'AI阅卷助手.exe')
    if not SOURCE:
        shutil.rmtree(home, ignore_errors=True)
        os.makedirs(home)
        shutil.copy2(EXE, exe)

    def start(tag, settings=None):
        sdir = os.path.join(OUT, 'settings_' + tag)
        os.makedirs(sdir, exist_ok=True)
        if settings is not None:
            with open(os.path.join(sdir, 'settings.json'), 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False)
        app = winapp.App(cmd('--page', 'settings') if SOURCE else [exe, '--page', 'settings'], sdir, os.path.join(OUT, 'fake_edge'), instance='smoke-' + tag, cwd=APP_SRC if SOURCE else None)
        return app, sdir

    def finish(app):
        ok, _ = app.close()
        if not ok:
            app.kill()
    try:
        app, sdir = start('dd1')
        try:
            if started(app, label):
                root = app.page.js('yj.boot.data_root')
                check('[%s] 新用户：放在应用数据里' % label, root == os.path.join(sdir, '阅卷记录'), root)
                check('[%s] 设置页写着这个位置、是默认位置' % label, app.page.wait("document.querySelector('#dd-path').textContent === yj.boot.data_root && document.querySelector('#dd-note').textContent === '当前为默认位置'", 5), app.page.js("document.querySelector('#dd-note').textContent"))
                if not SOURCE:
                    check('[%s] 软件旁边没有冒出「阅卷记录」文件夹' % label, sorted(os.listdir(home)) == ['AI阅卷助手.exe', '浏览器扩展'], os.listdir(home))
        finally:
            finish(app)
        if not SOURCE:
            fake_data.write(os.path.join(home, '阅卷记录'), ['zhixue'], n=3)
            app, sdir = start('dd2', {'platform': 'zhixue'})
            try:
                if started(app, label):
                    root = app.page.js('yj.boot.data_root')
                    check('[%s] 老用户（软件旁边已经有记录）：接着用那里' % label, root == os.path.join(home, '阅卷记录'), root)
                    app.page.js("location.hash = '#/logs'")
                    check('[%s] 老用户：以前的记录都看得到' % label, app.page.wait("document.querySelectorAll('#lg-rows .row').length === 3", 8))
            finally:
                finish(app)
            shutil.rmtree(os.path.join(home, '阅卷记录'))
        lost = os.path.join(OUT, '不是文件夹', '阅卷记录')      # 那里有个同名的文件挡着：建不了文件夹，和移动硬盘没插上一个效果
        open(os.path.dirname(lost), 'w').close()
        key = 'sk-' + 'fake' * 8
        app, sdir = start('dd3', {'platform': 'zhixue', 'data_dir': lost, 'ai': {'key': key, 'base': 'http://127.0.0.1:9'}})
        try:
            if started(app, label):
                p = app.page
                check('[%s] 设置里的位置用不了：一打开就说清楚，写着原来是哪、这次存到哪' % label, p.wait("document.querySelector('.modal') && document.querySelector('.modal').textContent.includes('阅卷记录的位置现在用不了')", 6)
                      and lost in p.js("document.querySelector('.modal').textContent") and os.path.join(sdir, '阅卷记录') in p.js("document.querySelector('.modal').textContent"))
                time.sleep(0.6)
                app.grab(os.path.join(OUT, 'data_dir_lost.png'))
                app.click_modal('知道了')
                check('[%s] 设置页也写着' % label, p.wait("document.querySelector('#dd-note').textContent.includes('现在用不了')", 4), p.js("document.querySelector('#dd-note').textContent"))
                check('[%s] 设置里记着的位置没有被改掉（硬盘插上、重新打开就好）' % label, json.load(open(os.path.join(sdir, 'settings.json'), encoding='utf-8')).get('data_dir') == lost)
                text = open(os.path.join(sdir, 'settings.json'), encoding='utf-8').read()
                check('[%s] 老设置里的明文 Key：打开一次就换成了加密的，界面里还是那把' % label, key not in text and 'key_enc' in text and p.js("document.querySelector('#ai-key').value") == key and p.js('yj.state.ai.state') == 'ok', p.js('yj.state.ai'))
        finally:
            finish(app)
    finally:
        if not SOURCE:
            for _ in range(20):
                shutil.rmtree(home, ignore_errors=True)
                if not os.path.exists(home):
                    break
                time.sleep(0.5)


def scenario_dark_title():
    """系统开着深色模式时，标题栏的字要看得见。只在源码模式下测：用一小段引导代码让 pywebview 以为系统是深色（不改你的系统设置）"""
    label = '深色模式的标题栏'
    if not SOURCE:
        return
    boot = os.path.join(OUT, 'dark_boot.py')
    with open(boot, 'w', encoding='utf-8') as f:
        f.write('import sys\nsys.path.insert(0, %r)\nsys.argv = ["app.py", "--data", %r, "--page", "settings"]\n'
                'import webview.platforms.winforms as w\nw.BrowserView.BrowserForm.is_dark_theme = lambda self: True\nimport app\napp.main()\n'
                % (APP_SRC, os.path.join(OUT, 'data_dark')))
    sdir = os.path.join(OUT, 'settings_dark')
    os.makedirs(sdir, exist_ok=True)
    app = winapp.App([sys.executable, '-X', 'utf8', boot], sdir, os.path.join(OUT, 'fake_edge'), instance='smoke-dark', cwd=APP_SRC)
    try:
        if not started(app, label):
            return
        time.sleep(1.0)
        img = app.grab(os.path.join(OUT, 'dark_title.png'))
        w, h = img.size
        bar = img.crop((int(w * 0.02), 4, int(w * 0.25), 36)).convert('L')
        lo, hi = bar.getextrema()
        check('[%s] 底色是浅的、字是深的（看得见）' % label, hi > 225 and lo < 110, (lo, hi))
    finally:
        ok, _ = app.close()
        if not ok:
            app.kill()


def main():
    if not SOURCE and not os.path.exists(EXE):
        print('找不到 exe：%s' % EXE)
        return 2
    others = set(winapp.all_app_windows())
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    print('测的是：%s' % ('源码 app.py' if SOURCE else EXE))
    for f in (scenario_first_run, scenario_logs, scenario_grade, scenario_running, scenario_session_end, scenario_crash, scenario_reopen, scenario_double_launch, scenario_data_dir, scenario_dark_title):
        if not ONLY or f.__name__[len('scenario_'):] in ONLY:
            f()
    check('你自己开着的软件窗口没被动', all(winapp.user32.IsWindow(h) for h in others))
    for s in SKIPPED:
        print('SKIP ' + s)
    bad = [n for n, ok in RESULTS if not ok]
    print('\n%d 项检查，%s。截图在 %s' % (len(RESULTS), '全部通过' if not bad else '%d 项失败' % len(bad), OUT))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
