# -*- coding: utf-8 -*-
"""「只有实验」面板脚本和转发程序的全部离线测试，一次跑完，最后列一张表。用法：python tests\\run_all.py
（node 的几项是把 ai2k12_grader.js 放进 vm、页面环境用替身跑的；sim_* 用假的平台页面，要跑几十秒。
 真浏览器的检查在 ..\\yuejuan-app\\dev\\ 里：panel_version_check.py、panel_assist_check.py、panel_watch_check.py。）"""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS = [('node', f) for f in ('unit_judge.js', 'unit_parse.js', 'unit_rubric.js', 'sim_grade.js', 'sim_recheck.js', 'sim_manual.js')] + \
       [(sys.executable, 'test_recheck_queue.py')]

rows, bad = [], 0
for exe, f in JOBS:
    t0 = time.time()
    cmd = [exe, os.path.join(HERE, f)] if exe == 'node' else [exe, '-X', 'utf8', os.path.join(HERE, f)]
    r = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
    out = r.stdout.decode('utf-8', 'replace')
    m = re.findall(r'共\s*(\d+)\s*项，失败\s*(\d+)\s*项', out)
    total, failed = (int(m[-1][0]), int(m[-1][1])) if m else (0, -1)
    ok = r.returncode == 0 and failed == 0
    bad += 0 if ok else 1
    rows.append((f, total, failed, time.time() - t0, ok))
    if not ok:
        print(out[-1500:], r.stderr.decode('utf-8', 'replace')[-800:])
print('%-26s %5s %5s %7s' % ('测试', '项数', '失败', '用时'))
for f, total, failed, secs, ok in rows:
    print('%-26s %5d %5s %6.1fs %s' % (f, total, '?' if failed < 0 else failed, secs, '' if ok else '  <-- 有问题'))
print('\n全部通过' if not bad else '\n%d 个测试文件有问题' % bad)
sys.exit(1 if bad else 0)
