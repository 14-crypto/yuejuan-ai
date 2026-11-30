# -*- coding: utf-8 -*-
r"""网页界面逐页截图（看样子用，不做检查）：python -X utf8 dev\web_shots.py [宽 高]
要在 PowerShell 里跑。截图在 %TEMP%\yj_web_check\out\shot_*.png"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_harness as H  # noqa: E402
import cdp  # noqa: E402

W, HT = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1500, 880)


def main():
    env = H.Env(site=None)
    b = cdp.Edge(W, HT)
    n = [0]

    def shot(name):
        n[0] += 1
        p = os.path.join(H.OUT, 'shot_%02d_%s.png' % (n[0], name))
        time.sleep(0.45)
        b.shot(p)
        print('截图', p)

    try:
        b.goto(env.url)
        ok = b.wait('window.yj && window.yj.boot && document.querySelector("#page-settings .tile")', 15)
        print('界面起来了' if ok else '界面没起来')
        shot('settings_first')
        b.js("location.hash = '#/service'")
        shot('service_empty')
        b.js("location.hash = '#/logs'")
        shot('logs_nosite')
        b.js("location.hash = '#/settings'")
        b.wait('document.querySelector("#page-settings.active")', 3)
        b.click_el('#page-settings .tile[data-key=haoyuejuan]')
        b.wait('document.querySelector("#page-settings .tile.selected")', 5)
        shot('settings_selected')
        b.js("location.hash = '#/service'")
        shot('service')
        b.js("location.hash = '#/logs'")
        b.wait('document.querySelectorAll("#page-logs .row").length > 3', 8)
        b.wait('[...document.querySelectorAll("#page-logs .stage img")].every(i => i.complete)', 8)
        shot('logs_hyg')
        b.key('ArrowDown')
        b.key('ArrowDown')
        b.wait('[...document.querySelectorAll("#page-logs .stage img")].every(i => i.complete)', 8)
        shot('logs_hyg_3rd')
        b.click_el('#page-logs .stage img')
        b.wait('document.querySelector(".lightbox img") && document.querySelector(".lightbox img").complete', 5)
        shot('lightbox')
        b.key('Escape')
        b.js("location.hash = '#/settings'")
        b.click_el('#page-settings .tile[data-key=zhixue]')
        b.js("location.hash = '#/logs'")
        b.wait('document.querySelector("#page-logs .stats").textContent.includes("智学网")', 8)
        b.wait('[...document.querySelectorAll("#page-logs .stage img")].every(i => i.complete)', 8)
        shot('logs_zx')
        b.js("location.hash = '#/settings'")
        b.click_el('#page-settings .tile[data-key=ai2k12]')
        b.js("location.hash = '#/logs'")
        b.wait('document.querySelector("#page-logs .stats").textContent.includes("只有实验")', 8)
        b.key('End')
        shot('logs_ai2k12')
        b.js("location.hash = '#/ext'")
        shot('ext')
        b.js("location.hash = '#/settings'")
        shot('settings_ai2k12')
        b.js("document.querySelector('#page-settings .page-inner').parentElement.scrollTop = 99999")
        shot('settings_bottom')
        print('console:', b.console[-20:])
        print('errors:', b.errors)
    finally:
        b.close()
        env.close()


if __name__ == '__main__':
    main()
