# -*- coding: utf-8 -*-
r"""README 里的截图（docs\img\*.png）：界面改了就重新拍一遍。全是假数据，路径也换成通用的。
要在 PowerShell 里跑，8766、8767 端口空着：python -X utf8 dev\readme_shots.py"""
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import web_harness as H  # noqa: E402
import cdp  # noqa: E402
import core  # noqa: E402
import fake_data  # noqa: E402
from _paths import DEV_ROOT  # noqa: E402

OUT = os.path.join(DEV_ROOT, 'docs', 'img')
ROOT_SHOWN = 'C:\\Users\\老师\\AppData\\Local\\AI阅卷助手\\阅卷记录'
EXT_SHOWN = 'D:\\AI阅卷助手\\浏览器扩展'


def main():
    os.makedirs(OUT, exist_ok=True)
    core.BUILD_INFO = {}
    env = H.Env(site='haoyuejuan')
    fake_data.write(H.DATA, ['ai2k12'], n=120)
    env.core.ext_dir = EXT_SHOWN
    core.update_settings(lambda s: s.update(ai={'base': 'https://api.example.com', 'key': 'sk-' + 'x' * 32}))
    core.migrate_settings()
    b = cdp.Edge(1560, 900, 1.2)

    def shot(name):
        b.js("[...document.querySelectorAll('.path-box')].forEach(e => { if (e.id === 'dd-path') e.textContent = %r; })" % ROOT_SHOWN)
        b.js("document.querySelector('#dd-note').textContent = '当前为默认位置'; document.querySelectorAll('.toast').forEach(t => t.remove())")
        time.sleep(0.5)
        b.shot(os.path.join(OUT, name + '.png'))
        print('截图', name)

    try:
        q = urllib.parse.urlencode({'v': env.core.ext_version, 'b': 'Edge', 'id': 'abcdefghijklmnopabcdefghijklmnop'})
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:%d/hello?%s' % (env.hub.port, q), timeout=3).read()
        b.goto(env.url)
        b.wait('window.yj && window.yj.boot && document.querySelector("#svc-btn")', 15)
        core.emit = lambda *a: None                     # 启动时的几行里有这台电脑的路径：不要，下面自己写几行
        b.click_el('#svc-btn')
        b.wait("document.querySelector('#svc-chip').textContent === '运行中'", 15)
        b.wait("document.querySelector('#ext-banner.ok')", 10)
        core.LOG.clear()
        b.js("document.querySelector('#svc-log').replaceChildren()")
        for tag, text in (('程序', '10:02:11 AI 阅卷助手 2.1 已就绪'), ('阅小二', '10:02:14 阅小二作文 AI 阅卷转发程序已启动：http://127.0.0.1:8767'), ('阅小二', '10:02:14 按格子数字数：已启用'),
                          ('阅小二', '10:03:02 deepseek-v4.1-flash 返回 200（2 张图），用时 41.6 秒'), ('阅小二', '10:03:02 密号 20260647  AI 46 分  DeepSeek 46 分（二类上）'), ('阅小二', '10:03:09 密号 20260647  提交 46 分（AI 46，差 0）')):
            core.LOG.add(tag, text)
        b.wait("document.querySelectorAll('#svc-log .l').length >= 6", 5)
        shot('service')
        b.js("location.hash = '#/logs'")
        b.wait("document.querySelectorAll('#lg-rows .row').length > 600", 8)
        for k in ('ArrowDown',) * 3:
            b.key(k)
            time.sleep(0.3)
        b.wait("[...document.querySelectorAll('#lg-pages img')].every(i => i.complete && i.naturalWidth > 0)", 8)
        time.sleep(0.6)
        shot('logs')
        b.js("location.hash = '#/ext'")
        b.wait("document.querySelector('#page-ext.active')", 3)
        shot('ext')
        b.js("location.hash = '#/settings'")
        b.wait("document.querySelector('#page-settings.active')", 3)
        shot('settings')
        env.core.runners_by_key['haoyuejuan'].stop()
        env.core.changed()
        b.click_el('#rec-clean')
        b.wait("document.querySelectorAll('#cl-sites .ck-row').length === 4", 8)
        b.click_el('#cl-sites .ck-row[data-key=zhixue]')
        b.js("document.querySelector('#cl-range .chip[data-k=d30]').click()")
        b.wait("!document.querySelector('#cl-del').disabled", 5)
        shot('clean')
        print('报错：', b.errors)
    finally:
        b.close()
        env.close()


if __name__ == '__main__':
    main()
