# -*- coding: utf-8 -*-
"""
「只有实验」(q.ai2k12.com) AI 阅卷本地转发程序（配合 ai2k12_grader.js 使用）

为什么需要它：
  1. 大模型接口一般不允许网页跨域请求，阅卷网页里的脚本没法直接调它；
  2. 网页脚本只把答题图的链接发过来，由本程序下载图片、放大，再加上 API key 转给大模型。
  API key 不写在本文件里，也不会出现在网页中：用 AI阅卷助手「设置」里填的那一把。

它还负责：
  - 把每份卷子每道题的识别结果和分数写进 ai2k12_log.csv（Excel 可直接打开）和 ai2k12_log.jsonl；
    每道题另外单独一份 ai2k12_log_<题块>.csv
  - 把每份卷子的答题原图存进 ai2k12_images 文件夹，并生成带原图的网页版日志 ai2k12_log.html（双击用浏览器打开）
  - 提供 /grader.js，阅卷页面上的扩展（或控制台里一行代码）靠它把阅卷面板加载进来

平时由 AI阅卷助手 启动（窗口里选网站、点启动，调的是下面的 start()）。
开发时也可以单独运行：双击 start_ai2k12_proxy.bat（或 python ai2k12_proxy.py），改卷期间窗口不要关，Ctrl+C 退出。
端口是 8769，和新教育 8765、智学网 8766、阅小二 8767 错开，可以同时开。
"""
import base64
import csv
import hashlib
import html
import io
import json
import os
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import parse_qs, quote, urlparse

try:
    from PIL import Image
except ImportError:  # 没装 Pillow 就不放大，直接用原图
    Image = None

# ================= 配置 =================
# 认得哪些模型：名字 -> (接口地址, key)。网页脚本 ai2k12_grader.js 里 CONFIG.MODEL 的 id 要和这里的名字一样。
# 接口地址、API Key、模型都不写在这里：在 AI阅卷助手 里运行时，由软件把「设置」里填的交进来（aiconf.apply）；
# 单独运行（开发调试）时，main() 去读软件「设置」里的那一份（use_app_settings）。地址是带版本号的那一层，后面直接接 /chat/completions
MODELS = {
    'deepseek-v4.1-flash': ('', ''),
}
MODEL_OVERRIDE = ''   # AI阅卷助手「设置」里选的模型（软件交进来）：转发时把网页面板请求里的 model 换成它；空 = 照网页写的
HOST = '127.0.0.1'
PORT = 8769
SITE_SUFFIX = 'ai2k12.com'   # 只接受这个网站（和它的子站：q.、qm.…）发来的请求，防止别的网站借用你的 key
ALLOWED_ORIGINS = {
    # 本程序自己提供的审阅页 /log.html
    'http://127.0.0.1:%d' % PORT,
    'http://localhost:%d' % PORT,
}
# 只替网页下载这些网站上的答题图
IMAGE_HOST_SUFFIXES = ('.ai2k12.com',)
IMAGE_REFERER = 'https://q.ai2k12.com/'
# 答题图放大倍数（需要 Pillow）：手写小字放大 2 倍更容易认；没列出的模型用原图
IMAGE_UPSCALE = {'deepseek-v4.1-flash': 2}
IMAGE_TIMEOUT = 30      # 下载答题图的超时（秒）
UPSTREAM_TIMEOUT = 180  # 等大模型返回的超时（秒）
# =======================================

HERE = os.path.dirname(os.path.abspath(__file__))
JS_FILE = os.path.join(HERE, 'ai2k12_grader.js')
VER_PLACEHOLDER = "'__GRADER_VER__'"   # ai2k12_grader.js 里 PANEL_VER 的占位符，交给网页时换成版本号
LOG_JSONL = os.path.join(HERE, 'ai2k12_log.jsonl')
LOG_CSV = os.path.join(HERE, 'ai2k12_log.csv')
LOG_HTML = os.path.join(HERE, 'ai2k12_log.html')
IMAGE_DIR_NAME = 'ai2k12_images'  # 每份卷子的答题原图存在这里（学生的答题卡，别外传，改完可以删）
IMAGE_DIR = os.path.join(HERE, IMAGE_DIR_NAME)
RECHECK_FILE = os.path.join(HERE, 'ai2k12_recheck.json')        # 回评：软件日志页里填的"人工审核后的分数"（只有软件写这个文件）
RECHECK_DONE = os.path.join(HERE, 'ai2k12_recheck_done.json')   # 回评：做完的结果（只有本程序写这个文件）
PAPERS_JSONL = os.path.join(HERE, 'ai2k12_papers.jsonl')          # 采集的"还没改的卷子"：答题图 + 编号（给别人/助手看图定分用；只有采集功能写）
MANUAL_SCORES = os.path.join(HERE, 'ai2k12_manual_scores.json')    # 助手定好的分数名单：{"items":[{"imageId":…,"pos":…,"score":…}]}（只有助手写，面板读）
MANUAL_DONE = os.path.join(HERE, 'ai2k12_manual_done.jsonl')       # 按名单评分已经提交的（面板报回来，只有本程序写）
REGRADE_FILE = os.path.join(HERE, 'ai2k12_regrade.json')          # 助手要改的已阅卷子：{"items":[{"imageId":…,"pos":已阅列表里第几份,"score":…}],"full":满分}（只有助手写；面板当回评队列取）
SAMPLES_JSONL = os.path.join(HERE, 'ai2k12_samples.jsonl')      # 采集的"你已经改过的卷子"：答题图 + 你给的分（给 AI 学给分规则用；只有采集功能写）
FULL_SCORE = 15                                                 # 12~14 那道题的满分：日志条目里没记满分的（早先的日志）按它算，其余按条目自己记的 full

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

_lock = threading.Lock()
_entries = {}  # 卷子 id -> 日志条目（dict 保持首次出现的顺序）
_samples = {}  # 卷子 id|题块 -> 采集到的已改卷子
_papers = {}  # 卷子 id|题块 -> 采集到的还没改的卷子


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def actual_model(entry):
    """软件「设置」里换了模型时，网页面板记日志用的还是它脚本里写的模型名（比如 DeepSeek）：改成实际用的那个"""
    if MODEL_OVERRIDE and isinstance(entry, dict):
        ms = list(entry.get('models') or []) + ([entry['judge']] if isinstance(entry.get('judge'), dict) else [])
        for m in ms:
            if isinstance(m, dict) and m.get('id') and m['id'] != MODEL_OVERRIDE:
                m['id'] = m['label'] = MODEL_OVERRIDE
    return entry


def grader_script():
    """阅卷面板脚本的内容和它的版本号（脚本内容的指纹，改一个字就变）。把版本号写进脚本里交给网页，/ping 里也带着同一个：
    软件更新了、网页没刷新（页面上还留着旧面板）时，面板拿自己的版本和 /ping 里的一对就能发现，提醒你刷新网页"""
    with open(JS_FILE, 'r', encoding='utf-8') as f:
        text = f.read()
    ver = hashlib.sha1(text.encode('utf-8')).hexdigest()[:8]
    return text.replace(VER_PLACEHOLDER, "'%s'" % ver, 1), ver


def origin_ok(origin):
    """哪些来源可以用本程序：这个网站自己的页面、本程序的审阅页、浏览器扩展（扩展替 iframe 里的阅卷页面转发请求）"""
    if origin is None:
        return True
    if origin in ALLOWED_ORIGINS or origin.startswith('chrome-extension://'):
        return True
    m = re.match(r'^https://([a-z0-9-]+\.)*' + re.escape(SITE_SUFFIX) + r'$', origin)
    return bool(m)


def load_existing_log():
    if not os.path.exists(LOG_JSONL):
        return
    with open(LOG_JSONL, 'r', encoding='utf-8', errors='replace') as f:   # 断电时写了半个字之类：坏的只是那一行
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and entry.get('id'):
                _entries.setdefault(entry['id'], {}).update(entry)


def load_samples():
    try:
        with open(SAMPLES_JSONL, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    s = json.loads(line)
                except ValueError:
                    continue
                if isinstance(s, dict) and s.get('id'):
                    _samples[s['id']] = s
    except OSError:
        pass


def store_sample(d):
    """采集功能：网页把你已经改过的一份（答题图网址 + 你给的分）交过来：原图存进 ai2k12_images，记进 ai2k12_samples.jsonl（同一份再采集就更新）"""
    iid, block, score = str(d.get('imageId') or ''), str(d.get('block') or ''), d.get('score')
    urls = [u for u in (d.get('images') or []) if isinstance(u, str)]
    if not iid or not block or not urls or not isinstance(score, (int, float)) or isinstance(score, bool):
        return {'ok': False, 'error': 'bad request'}
    sid = '%s|%s' % (iid, block)
    with _lock:
        files = (_samples.get(sid) or {}).get('imageFiles')
    try:
        if not files:
            files = save_images({'id': sid, 'imageId': iid, 'time': time.strftime('%Y-%m-%d %H:%M:%S')}, urls)
    except Exception as ex:
        log('[提示] 采集：保存原图失败（%s）：%s' % (iid[-6:], ex))
        return {'ok': False, 'error': str(ex)}
    rec = {'id': sid, 'imageId': iid, 'block': block, 'pos': d.get('pos'), 'total': d.get('total'), 'score': score,
           'imageFiles': files, 'at': time.strftime('%Y-%m-%d %H:%M:%S')}
    with _lock:
        _samples[sid] = rec
        with open(SAMPLES_JSONL, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return {'ok': True, 'imageFiles': files}


def store_paper(d):
    """采集未阅：网页把一份还没改的卷子（编号 + 答题图网址 + 它在队列里的位置）交过来：原图存进 ai2k12_images，记进 ai2k12_papers.jsonl"""
    iid, block = str(d.get('imageId') or ''), str(d.get('block') or '')
    urls = [u for u in (d.get('images') or []) if isinstance(u, str)]
    if not iid or not block or not urls:
        return {'ok': False, 'error': 'bad request'}
    pid = '%s|%s' % (iid, block)
    with _lock:
        files = (_papers.get(pid) or {}).get('imageFiles')
    try:
        if not files:
            files = save_images({'id': pid, 'imageId': iid, 'time': time.strftime('%Y-%m-%d %H:%M:%S')}, urls)
    except Exception as ex:
        log('[提示] 采集未阅：保存原图失败（%s）：%s' % (iid[-6:], ex))
        return {'ok': False, 'error': str(ex)}
    rec = {'id': pid, 'imageId': iid, 'block': block, 'pos': d.get('pos'), 'total': d.get('total'), 'imageFiles': files, 'at': time.strftime('%Y-%m-%d %H:%M:%S')}
    with _lock:
        _papers[pid] = rec
        with open(PAPERS_JSONL, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return {'ok': True}


def manual_items():
    """按名单评分要做的：助手定好分数、还没提交过的，按位置从小到大"""
    data = read_json(MANUAL_SCORES)
    done = set()
    try:
        with open(MANUAL_DONE, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    done.add(str(json.loads(line).get('imageId')))
                except ValueError:
                    pass
    except OSError:
        pass
    items = [x for x in (data.get('items') or []) if isinstance(x, dict) and str(x.get('imageId')) not in done and isinstance(x.get('score'), int) and isinstance(x.get('pos'), int)]
    items.sort(key=lambda x: x['pos'])
    return [{'imageId': str(x['imageId']), 'pos': x['pos'], 'score': x['score']} for x in items]


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(path + '.tmp', path)


def submitted_order():
    """提交过分数的卷子（平台里的卷子编号），按提交先后排。平台的"已阅"列表也是按提交先后排的，
    回评时阅卷页面靠它估计"这一份在平台的阅卷记录里排第几" """
    es = [e for e in _entries.values() if e.get('finalScore') is not None and e.get('imageId')]
    es.sort(key=lambda e: e.get('finalAt') or e.get('time') or '')
    return [str(e['imageId']) for e in es]


def entry_full(e):
    """这份卷子所在那道题的满分：日志条目里记着（面板写日志时带上的，每道题不一样，比如 12~14 是 15 分、第 18 题是 17 分）；
    早先的日志没记，都是 12~14 那道题，按 FULL_SCORE"""
    f = e.get('full')
    return f if isinstance(f, (int, float)) and not isinstance(f, bool) and f > 0 else FULL_SCORE


def recheck_queue():
    """回评队列：软件里标了"审核后应该是多少分"、还没回评好的那些份（标记没变、结果也出来了的不算）"""
    marks, done = read_json(RECHECK_FILE), read_json(RECHECK_DONE)
    order = submitted_order()
    pos = {iid: i for i, iid in enumerate(order)}
    items = []
    fulls = [FULL_SCORE]
    for eid, m in marks.items():
        e = _entries.get(eid)
        if not e or e.get('finalScore') is None or not isinstance(m, dict):
            continue
        sc = m.get('score')
        if not isinstance(sc, (int, float)) or isinstance(sc, bool) or not 0 <= sc <= entry_full(e):   # 按这道题自己的满分查，不是固定 15
            continue
        d = done.get(eid)
        if isinstance(d, dict) and d.get('markAt') == m.get('at'):
            continue
        items.append({'id': eid, 'imageId': str(e.get('imageId')), 'score': sc, 'markAt': m.get('at'),
                      'prev': e.get('finalScore'), 'progress': e.get('progress', '')})
        fulls.append(entry_full(e))
    items.sort(key=lambda it: pos.get(it['imageId'], 10 ** 9))
    rg = read_json(REGRADE_FILE)   # 助手改分名单：不靠日志，名单里直接带着"已阅列表第几份"，面板按位置直接跳过去核对编号再改
    full = rg.get('full') if isinstance(rg.get('full'), int) and not isinstance(rg.get('full'), bool) else FULL_SCORE
    for x in (rg.get('items') or []):
        if not isinstance(x, dict):
            continue
        iid, sc, ps = str(x.get('imageId') or ''), x.get('score'), x.get('pos')
        if not iid or not isinstance(sc, int) or isinstance(sc, bool) or not 0 <= sc <= full or not isinstance(ps, int) or isinstance(ps, bool) or ps < 1:
            continue
        eid = 'regrade:' + iid
        d = done.get(eid)
        if isinstance(d, dict) and d.get('state') == 'done' and d.get('score') == sc:
            continue
        items.append({'id': eid, 'imageId': iid, 'score': sc, 'markAt': 'regrade', 'prev': None, 'progress': '第 %d 份' % ps, 'pos': ps})
    return {'ok': True, 'items': items, 'order': order, 'full': max([full] + fulls)}


def recheck_result(d):
    """阅卷页面回评完一份，把结果报回来：记进结果文件，并把这份最后提交的分数改成新的"""
    eid, state = d.get('id'), d.get('state')
    if isinstance(eid, str) and eid.startswith('regrade:') and state in ('done', 'failed'):   # 助手改分名单里的：没有日志条目，只记结果
        done = read_json(RECHECK_DONE)
        done[eid] = {'markAt': 'regrade', 'state': state, 'score': d.get('score'), 'note': str(d.get('note') or '')[:300],
                     'doneAt': time.strftime('%Y-%m-%d %H:%M:%S')}
        write_json(RECHECK_DONE, done)
        log('改分 %s：%s' % (eid[8:][-6:], ('改成 %s 分了' % d.get('score')) if state == 'done' else '没成功（%s）' % done[eid]['note']))
        return {'ok': True}
    if eid not in _entries or state not in ('done', 'failed'):
        return {'ok': False, 'error': 'bad request'}
    score = d.get('score')
    done = read_json(RECHECK_DONE)
    done[eid] = {'markAt': d.get('markAt'), 'state': state, 'score': score, 'note': str(d.get('note') or '')[:300],
                 'doneAt': time.strftime('%Y-%m-%d %H:%M:%S')}
    write_json(RECHECK_DONE, done)
    e = _entries[eid]
    if state == 'done' and isinstance(score, (int, float)) and not isinstance(score, bool) and score != e.get('finalScore'):   # 分数没变就不用改日志
        store_entry({'id': eid, 'finalScore': score, 'recheck': {'from': e.get('finalScore'), 'to': score, 'at': done[eid]['doneAt']}})
    note = done[eid]['note']
    log('回评 进度 %s：%s' % (e.get('progress', '?'), (note or '改成 %s 分了' % score) if state == 'done' else '没成功（%s）' % note))
    return {'ok': True}


def entry_models(e):
    """AI 读到的每道题（models 里只有一个 AI 的记录）"""
    return e.get('models') or []


def needs_review(e):
    return bool(e.get('review'))


def block_file_part(block):
    """题块名变成文件名里能用的样子：三-12 → 12（汉字去掉）"""
    return re.sub(r'[^0-9A-Za-z]+', '-', block or '').strip('-') or 'x'


def block_title(block):
    """题块在界面上怎么叫：日志里记了 blockLabel（比如 12~14）就用它，没有就用页面上的名字"""
    for e in _entries.values():
        if (e.get('block') or '') == block and e.get('blockLabel'):
            return e['blockLabel']
    return block


def blocks_by_recent():
    """日志里出现过的题块，最近在改的排在前面"""
    last = {}
    for e in _entries.values():
        b, t = e.get('block') or '', e.get('time') or ''
        if b not in last or t > last[b]:
            last[b] = t
    return sorted(last, key=lambda b: last[b], reverse=True)


def write_csv(block=None):
    """总的 ai2k12_log.csv（所有题）+ 每道题单独一份 ai2k12_log_<题块>.csv；block 给了就只更新这道题的那份"""
    write_csv_file(LOG_CSV, list(_entries.values()))
    for b in ([block] if block is not None else blocks_by_recent()):
        write_csv_file(os.path.join(HERE, 'ai2k12_log_%s.csv' % block_file_part(b)), [e for e in _entries.values() if e.get('block') == b])


def write_csv_file(path, entries):
    nos = []  # 所有出现过的题号，按出现顺序
    for e in entries:
        for m in entry_models(e):
            for b in m.get('blanks') or []:
                if b.get('no') not in nos:
                    nos.append(b.get('no'))
    header = (['题块', '进度', '时间', '卷子ID', '原图', '模式', 'AI分', '提交分', '需人工审核']
              + [c for no in nos for c in ('第%s题识别' % no, '第%s题对错' % no)] + ['说明', '备注'])
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        for e in entries:
            m = (entry_models(e) or [{}])[0]
            final = e.get('finalScore')
            files = e.get('imageFiles') or []
            # Excel 里点"看图"就能打开原图
            link = ('=HYPERLINK("%s","看图")' % os.path.join(HERE, *files[0].split('/'))) if files else ''
            row = [e.get('blockLabel') or e.get('block', ''), e.get('progress', ''), e.get('time', ''), e.get('imageId', ''), link, e.get('mode', ''),
                   '' if e.get('aiScore') is None else e.get('aiScore'), '' if final is None else final,
                   (e.get('review') or '是') if needs_review(e) else '']
            for no in nos:
                b = next((x for x in m.get('blanks') or [] if x.get('no') == no), {})
                ok = b.get('correct')
                row += ['出错' if m.get('error') else b.get('read', ''), '对' if ok is True else '错' if ok is False else '']
            row += [('出错：' + m['error']) if m.get('error') else m.get('reason', ''), e.get('note', '')]
            w.writerow(row)
    try:
        os.replace(tmp, path)
    except PermissionError:
        log('[提示] %s 被占用（可能正在 Excel 里打开），这次没更新；ai2k12_log.jsonl 照常记录' % os.path.basename(path))


HTML_HEAD = '''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>只有实验 AI 阅卷日志</title>
<style>
body{font:14px/1.6 "Microsoft YaHei",-apple-system,sans-serif;margin:0;background:#f4f6f9;color:#222}
.bar{position:sticky;top:0;z-index:1;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 16px;background:#fff;border-bottom:1px solid #e3e8ef}
.bar b{font-size:16px;margin-right:8px}
.bar button{font:inherit;padding:2px 12px;border:1px solid #c8d0dc;border-radius:4px;background:#fff;cursor:pointer}
.bar button.on{background:#15a589;border-color:#15a589;color:#fff}
.list{padding:4px 16px 24px}
.card{background:#fff;border:1px solid #e3e8ef;border-radius:8px;padding:10px 12px;margin:10px 0}
.card.review{border-color:#ffb37a;background:#fffaf5}
.card.diff{border-color:#f0c24b;background:#fffdf3}
.head{display:flex;flex-wrap:wrap;gap:12px;align-items:baseline}
.score{font-size:20px;font-weight:700;color:#15a589}
.tag{padding:0 6px;border-radius:3px;background:#eef8f5;color:#138a73}
.tag.bad{background:#fff1e6;color:#c2410c}
.pic{display:block;max-width:100%;margin-top:8px;border:1px solid #ddd}
table{border-collapse:collapse;margin-top:8px}
th,td{border:1px solid #e3e8ef;padding:3px 10px;text-align:left}
th{background:#f7f9fc}
tr.dispute td{background:#fff1e6}
.ok{color:#19a15f}.bad{color:#d4380d}.muted{color:#888}
.btab{padding:1px 12px;border:1px solid #c8d0dc;border-radius:14px;color:#333;text-decoration:none;white-space:nowrap}
.btab.on{background:#1f6fff;border-color:#1f6fff;color:#fff}
</style></head><body>
'''

HTML_TAIL = '''<script>
(function () {
  // 筛选：记在网址 # 后面，刷新后保持
  function apply(f) {
    document.querySelectorAll('.card').forEach(function (c) {
      c.style.display = (f === 'all' || c.getAttribute('data-flag').indexOf(f) >= 0) ? '' : 'none';
    });
    document.querySelectorAll('button[data-f]').forEach(function (x) { x.classList.toggle('on', x.getAttribute('data-f') === f); });
    if (location.hash.slice(1) !== f) history.replaceState(null, '', '#' + f);
  }
  document.querySelectorAll('button[data-f]').forEach(function (b) {
    b.onclick = function () { apply(b.getAttribute('data-f')); };
  });
  apply(location.hash.slice(1) || 'all');
  // 刷新 / 自动刷新（刷新后回到原来的滚动位置）
  function reload() {
    try { sessionStorage.setItem('a2log.y', String(window.scrollY)); } catch (e) {}
    location.reload();
  }
  try {
    var y = sessionStorage.getItem('a2log.y');
    if (y) { window.scrollTo(0, +y); sessionStorage.removeItem('a2log.y'); }
  } catch (e) {}
  document.getElementById('reload').onclick = reload;
  var auto = document.getElementById('auto');
  try { auto.checked = localStorage.getItem('a2log.auto') === '1'; } catch (e) {}
  auto.onchange = function () { try { localStorage.setItem('a2log.auto', auto.checked ? '1' : '0'); } catch (e) {} };
  setInterval(function () { if (auto.checked) reload(); }, 30000);
})();
</script></body></html>
'''


def _verdict(e, esc):
    rc = e.get('recheck')
    tag = ('<span class="tag">已回评：%s → %s 分</span>' % (esc(str(rc.get('from'))), esc(str(rc.get('to'))))) if isinstance(rc, dict) else ''
    if needs_review(e):
        return '<span class="tag bad">需人工审核：%s</span>' % esc(e.get('review') or '脚本判不了') + tag
    return tag


def _notes(e, ms, esc):
    notes = [('%s 出错：%s' % (m.get('label'), m['error'])) if m.get('error') else ('%s：%s' % (m.get('label'), m['reason']) if m.get('reason') else '')
             for m in ms] + [('备注：' + e['note']) if e.get('note') else '']
    return esc('　'.join(n for n in notes if n))


def _card(e, esc, cls, flags):
    """一份卷子的卡片：原图在上，AI 读到的识别表在下"""
    ms = entry_models(e)
    ai, final = e.get('aiScore'), e.get('finalScore')
    pics = ''.join('<img class="pic" loading="lazy" src="%s">' % esc(f) for f in e.get('imageFiles') or []) \
        or '<div class="muted">（这份没有保存原图）</div>'
    nos = next((m.get('blanks') for m in ms if m.get('blanks')), None) or []
    nos = [b.get('no') for b in nos]
    fin = {b.get('no'): b for b in e.get('final') or []}
    rows = []
    for no in nos:
        cells = []
        for m in ms:
            if m.get('error'):
                cells.append('<td class="bad">出错</td>')
                continue
            b = next((x for x in m.get('blanks') or [] if x.get('no') == no), None)
            if not b:
                cells.append('<td></td>')
                continue
            c = b.get('correct')  # None：写法特殊，脚本判不了，交给老师
            tip = '；'.join(x for x in (b.get('note') or '', ('划掉的：' + b['crossed']) if b.get('crossed') else '') if x)
            cells.append('<td%s>%s <span class="%s">%s</span></td>' % (
                ' title="%s"' % esc(tip) if tip else '', esc(b.get('read') or '（空）'), 'ok' if c else 'bad',
                '✓' if c is True else '✗' if c is False else '？'))
        f = fin.get(no)
        cells.append('<td><b class="%s">%s</b></td>' % ('ok' if f and f.get('correct') else 'bad', ('对' if f.get('correct') else '错') if f else ''))
        rows.append('<tr><td>%s</td>%s</tr>' % (esc(no), ''.join(cells)))
    table = ('<table><tr><th>题号</th>%s<th>最终</th></tr>%s</table>' % (
        '<th>AI 读到的</th>', ''.join(rows))) if rows else ''
    return ('<div class="card%s" data-flag="%s"><div class="head"><b>进度 %s</b><span class="muted">%s</span><span>第 %s 题</span>'
            '<span>AI <span class="score">%s</span> 分</span>%s%s</div>%s%s<div class="muted">%s</div></div>') % (
        cls, flags, esc(str(e.get('progress', ''))), esc(e.get('time', '')), esc(e.get('blockLabel') or e.get('block', '')),
        '—' if ai is None else esc(str(ai)), '' if final is None else '<span>提交 <b>%s</b> 分</span>' % esc(str(final)),
        _verdict(e, esc), pics, table, _notes(e, ms, esc))


def build_html(block=None, static=False):
    """带原图的网页版日志，每道题分开：只显示 block 这道题（没给就是最近在改的那道），最新的在最上面。
    static=True 是写成本地文件用的：顶部切换题目的链接指向各题的 html 文件"""
    esc = html.escape
    blocks = blocks_by_recent()
    if block not in blocks:
        block = blocks[0] if blocks else ''
    entries = [e for e in reversed(list(_entries.values())) if (e.get('block') or '') == block]
    cards, counts = [], {'review': 0, 'diff': 0}
    for e in entries:
        review = needs_review(e)
        ai, final = e.get('aiScore'), e.get('finalScore')
        diff = final is not None and ai is not None and str(final) != str(ai)
        flags = ' '.join(f for f, on in (('review', review), ('diff', diff)) if on)
        for f in flags.split():
            counts[f] += 1
        cls = (' review' if review else '') + (' diff' if diff else '')
        cards.append(_card(e, esc, cls, flags))
    n_by = {}
    for e in _entries.values():
        n_by[e.get('block') or ''] = n_by.get(e.get('block') or '', 0) + 1
    link = (lambda b: 'ai2k12_log_%s.html' % block_file_part(b)) if static else (lambda b: 'log.html?block=' + quote(b))
    tabs = ''.join('<a class="btab%s" href="%s">第 %s 题 · %d 份</a>' % (' on' if b == block else '', esc(link(b)), esc(block_title(b)), n_by.get(b, 0))
                   for b in blocks)
    bar = ('<div class="bar"><b>只有实验 AI 阅卷日志</b>%s<span class="muted">%d 份 · %s 生成</span>'
           '<button data-f="all">全部</button><button data-f="review">需人工审核 %d</button>'
           '<button data-f="diff">提交分≠AI %d</button>'
           '<span class="muted" style="margin-left:auto">橙色底的是需要你看一眼的</span><button id="reload">刷新</button>'
           '<label><input type="checkbox" id="auto"> 每 30 秒自动刷新</label></div>') % (
               tabs, len(entries), time.strftime('%H:%M:%S'), counts['review'], counts['diff'])
    return HTML_HEAD + bar + '<div class="list">' + '\n'.join(cards) + '</div>' + HTML_TAIL


def write_html(block=None):
    """每道题一个网页版日志 ai2k12_log_<题块>.html；ai2k12_log.html 是最近在改的那道题。block 给了就只更新这道题"""
    blocks = blocks_by_recent()
    for b in ([block] if block is not None else blocks):
        page = build_html(b, static=True)
        for name in ['ai2k12_log_%s.html' % block_file_part(b)] + (['ai2k12_log.html'] if blocks and b == blocks[0] else []):
            path = os.path.join(HERE, name)
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                f.write(page)
            os.replace(path + '.tmp', path)


def to_data_url(data, ctype, scale):
    """按倍数放大图片（手写小字更容易认）后转成 data URL；scale 为 1 就用原图"""
    if Image is not None and scale > 1:
        try:
            im = Image.open(io.BytesIO(data)).convert('RGB')
            im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, 'JPEG', quality=92)
            data, ctype = buf.getvalue(), 'image/jpeg'
        except Exception as e:
            log('[提示] 图片放大失败，改用原图：%s' % e)
    return 'data:%s;base64,%s' % (ctype, base64.b64encode(data).decode('ascii'))


def fetch_image(url):
    """下载答题图（交给本程序下载，网页脚本不用管跨域）"""
    host = urlparse(url).hostname or ''
    if not host.endswith(IMAGE_HOST_SUFFIXES):
        raise ValueError('不替这个网站下载图片：' + host)
    req = urlrequest.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': IMAGE_REFERER})
    with urlrequest.urlopen(req, timeout=IMAGE_TIMEOUT) as resp:
        return resp.read(), (resp.headers.get('Content-Type') or 'image/jpeg').split(';')[0]


# 同一张图会被几个模型用、还要存进日志：原图和放大后的图都缓存几分钟，只下载、放大一次
_img_cache = {}  # 指纹 -> (时间, 内容)
_img_lock = threading.Lock()


def _cached(key, make):
    with _img_lock:
        hit = _img_cache.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    value = make()
    with _img_lock:
        _img_cache[key] = (time.time(), value)
        for old in sorted(_img_cache, key=lambda x: _img_cache[x][0])[:-40]:
            del _img_cache[old]
    return value


def raw_image(url):
    """答题原图的 (内容, 类型)：网址就下载下来，data URL 直接解出来"""
    def make():
        if url.startswith(('http://', 'https://')):
            return fetch_image(url)
        head, b64 = url.split(',', 1)
        return base64.b64decode(b64), head[5:].split(';')[0]
    return _cached('raw|' + hashlib.sha1(url.encode('utf-8')).hexdigest(), make)


def prepared_image(url, scale):
    """交给模型的答题图：按这个模型的倍数放大"""
    if scale <= 1 and url.startswith('data:'):
        return url  # 原图就是现成的 data URL
    return _cached('%d|' % scale + hashlib.sha1(url.encode('utf-8')).hexdigest(), lambda: to_data_url(*raw_image(url), scale))


def save_images(entry, urls):
    """把这份卷子的答题原图存进 ai2k12_images，返回相对路径列表（网页版日志直接用）"""
    os.makedirs(IMAGE_DIR, exist_ok=True)
    stamp = re.sub(r'\D', '', entry.get('time') or time.strftime('%Y%m%d%H%M%S'))[:14]
    rec = re.sub(r'[^0-9A-Za-z]', '', (entry.get('imageId') or entry['id']))[-8:]
    files = []
    for i, url in enumerate(urls):
        data, ctype = raw_image(url)
        ext = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/jpg': '.jpg', 'image/webp': '.webp'}.get(ctype, '.jpg')
        name = '%s_%s%s%s' % (stamp, rec, '_%d' % (i + 1) if len(urls) > 1 else '', ext)
        with open(os.path.join(IMAGE_DIR, name), 'wb') as f:
            f.write(data)
        files.append(IMAGE_DIR_NAME + '/' + name)
    return files


def inline_images(body):
    """把请求里的答题图换成处理好的图片内容，返回 (请求内容, 图片张数)"""
    payload = json.loads(body.decode('utf-8'))
    scale = IMAGE_UPSCALE.get(payload.get('model'), 1)
    count = 0
    for msg in payload.get('messages') or []:
        content = msg.get('content')
        if not isinstance(content, list):
            continue
        for part in content:
            if not (isinstance(part, dict) and part.get('type') == 'image_url'):
                continue
            iu = part.get('image_url') or {}
            url = iu.get('url') or ''
            if url.startswith(('http://', 'https://')) or (url.startswith('data:image/') and ';base64,' in url):
                iu['url'] = prepared_image(url, scale)
                count += 1
    return payload, count


def store_entry(entry, urls=None):
    """把一条记录记进日志（合并进内存、追加到 jsonl），并更新这道题的 CSV 和网页版"""
    with _lock:
        old = _entries.get(entry['id']) or {}
        if urls and not old.get('imageFiles'):
            try:
                entry['imageFiles'] = save_images({**old, **entry}, urls)
            except Exception as ex:
                log('[提示] 保存原图失败：%s' % ex)
        _entries.setdefault(entry['id'], {}).update(entry)
        with open(LOG_JSONL, 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')
        blk = _entries[entry['id']].get('block') or ''  # 只更新这份所在的那道题的 CSV 和网页
        try:
            write_csv(blk)
        except Exception as ex:
            log('[提示] 写 CSV 失败：%s' % ex)
        try:
            write_html(blk)
        except Exception as ex:
            log('[提示] 写网页版日志失败：%s' % ex)


class Handler(BaseHTTPRequestHandler):
    server_version = 'Ai2k12GraderProxy/1.0'

    def log_message(self, fmt, *args):
        if os.environ.get('YJ_DEBUG'):   # 排查连接问题时才打开（环境变量 YJ_DEBUG=1）：每个请求打一行
            log('[请求] %s  来自 %s' % (fmt % args, self.headers.get('Origin') or '（没带 Origin）'))

    # ---------- 工具 ----------
    def _origin_ok(self):
        return origin_ok(self.headers.get('Origin'))

    def _cors(self):
        origin = self.headers.get('Origin')
        if origin and origin_ok(origin):
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Access-Control-Max-Age', '600')

    def _send(self, status, body, ctype='application/json; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(status)
        self._cors()
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False))

    # ---------- 请求处理 ----------
    def do_OPTIONS(self):
        if not self._origin_ok():
            self.send_response(403)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        self.send_response(204)
        self._cors()
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        if not self._origin_ok():
            return self._json(403, {'error': 'origin not allowed'})
        path = self.path.split('?')[0]
        if path == '/ping':
            try:
                ver = grader_script()[1]
            except OSError:
                ver = ''
            return self._json(200, {'ok': True, 'logCount': len(_entries), 'ver': ver})
        if path == '/grader.js':
            try:
                return self._send(200, grader_script()[0], 'application/javascript; charset=utf-8')
            except OSError as e:
                return self._json(500, {'error': str(e)})
        if path == '/log.html':  # 面板上"打开审阅页"按钮打开的就是这个（?block=三-12 只看这道题），每次现生成，总是最新的
            want = (parse_qs(urlparse(self.path).query).get('block') or [None])[0]
            with _lock:
                page = build_html(want)
            return self._send(200, page, 'text/html; charset=utf-8')
        m = re.match(r'^/(?:img|%s)/([\w.\-]+)$' % IMAGE_DIR_NAME, path)  # 面板和审阅页里的原图
        if m:
            fp = os.path.join(IMAGE_DIR, m.group(1))
            if os.path.isfile(fp):
                with open(fp, 'rb') as f:
                    ext = os.path.splitext(fp)[1].lower()
                    return self._send(200, f.read(), {'.png': 'image/png', '.webp': 'image/webp'}.get(ext, 'image/jpeg'))
        return self._json(404, {'error': 'not found'})

    def do_POST(self):
        if not self._origin_ok():
            return self._json(403, {'error': 'origin not allowed'})
        path = self.path.split('?')[0]
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else b''
        if path == '/v1/chat/completions':
            return self._forward(body)
        if path == '/log':
            return self._save_log(body)
        return self._json(404, {'error': 'not found'})

    def _forward(self, body):
        t0 = time.time()
        try:
            payload, n_img = inline_images(body)
        except urlerror.HTTPError as e:
            detail = e.read()[:600].decode('utf-8', 'replace')
            log('[下载答题图失败] HTTP %s  %s' % (e.code, ' '.join(detail.split())))
            msg = '下载答题图失败（HTTP %s）：%s' % (e.code, ' '.join(detail.split())[:200])
            return self._json(502, {'error': {'message': msg}})
        except Exception as e:
            log('[下载答题图失败] %s' % e)
            return self._json(502, {'error': {'message': '下载答题图失败：%s' % e}})
        if MODEL_OVERRIDE:   # 软件「设置」里选了模型：网页面板里写的是哪个，都换成它
            payload['model'] = MODEL_OVERRIDE
        model = payload.get('model') or ''
        if model not in MODELS:
            return self._json(400, {'error': {'message': '转发程序不认得模型 %s（见 ai2k12_proxy.py 的 MODELS）' % model}})
        base, key = MODELS[model]
        if not (base and key):
            log('[没有 API Key] 请打开 AI阅卷助手，在「设置」里填好接口地址和 API Key')
            return self._json(401, {'error': {'message': '还没有 API Key：请打开「AI阅卷助手」，在「设置」里填好接口地址和 API Key'}})
        req = urlrequest.Request(
            base + '/chat/completions', data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            method='POST', headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        try:
            with urlrequest.urlopen(req, timeout=UPSTREAM_TIMEOUT) as resp:
                status, data = resp.status, resp.read()
        except urlerror.HTTPError as e:
            status, data = e.code, e.read()
        except Exception as e:
            log('[转发失败] %s：%s' % (model, e))
            return self._json(502, {'error': {'message': '本地转发程序连不上大模型接口：%s' % e}})
        log('%s 返回 %s（%d 张图），用时 %.1f 秒' % (model, status, n_img, time.time() - t0))
        if status >= 400:
            log('  错误内容：%s' % data[:300].decode('utf-8', 'replace'))
        self._send(status, data)

    def _save_log(self, body):
        try:
            entry = json.loads(body.decode('utf-8'))
        except ValueError:
            return self._json(400, {'error': 'bad json'})
        actual_model(entry)   # 换了模型的话，日志里记实际用的那个
        # 回评的两个请求借用 /log 这个路径（浏览器扩展只放行固定的几个路径，借用它就不用让老师为了新功能再更新扩展）：
        #   {"op": "recheck-queue"} 取回评队列；{"op": "recheck-result", ...} 报告回评结果
        op = entry.get('op') if isinstance(entry, dict) else None
        if op == 'recheck-queue':
            with _lock:
                data = recheck_queue()
            return self._json(200, data)
        if op == 'recheck-result':
            return self._json(200, recheck_result(entry))
        if op == 'sample':
            return self._json(200, store_sample(entry))
        if op == 'paper':
            return self._json(200, store_paper(entry))
        if op == 'scores':
            return self._json(200, {'ok': True, 'items': manual_items()})
        if op == 'scores-done':
            with _lock, open(MANUAL_DONE, 'a', encoding='utf-8') as f:
                f.write(json.dumps({'imageId': str(entry.get('imageId')), 'score': entry.get('score'), 'pos': entry.get('pos'), 'at': time.strftime('%Y-%m-%d %H:%M:%S')}, ensure_ascii=False) + '\n')
            return self._json(200, {'ok': True})
        if not isinstance(entry, dict) or not entry.get('id'):
            return self._json(400, {'error': 'missing id'})
        urls = entry.pop('images', None) or []  # 网页第一次记这份时会带上答题图，存成文件后日志里只留路径
        store_entry(entry, urls)
        e = _entries[entry['id']]
        final = e.get('finalScore')
        parts = []
        for m in entry_models(e):
            if m.get('error'):
                parts.append('%s 出错' % m.get('label'))
            else:
                parts.append('%s[%s]' % (m.get('label'), ' '.join('%s:%s%s' % (b.get('no'), b.get('read') or '(空)', {True: '✓', False: '✗'}.get(b.get('correct'), '？'))
                                                               for b in m.get('blanks') or [])))
        verdict = ('需审核：' + (e.get('review') or '')) if needs_review(e) else '已判分'
        log('进度 %s  AI %s 分（%s）%s  %s' % (e.get('progress', '?'), '—' if e.get('aiScore') is None else e.get('aiScore'),
                                         verdict, '' if final is None else '，提交 %s 分' % final, '  '.join(parts) or e.get('note', '')))
        return self._json(200, {'ok': True, 'imageFiles': e.get('imageFiles') or []})


class Server(ThreadingHTTPServer):
    # Windows 默认允许两个程序占同一个端口：重复启动时第二个也"启动成功"，网页的请求会乱分给两个程序。
    # 这里改成独占端口：已经开着一个，再启动就直接报"端口被占用"
    allow_reuse_address = os.name != 'nt'

    def server_bind(self):
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def start():
    """读已有日志、占好端口，返回 server（由调用方 serve_forever）。端口被占用时抛 OSError"""
    load_existing_log()
    load_samples()
    server = Server((HOST, PORT), Handler)
    log('只有实验 AI 阅卷转发程序已启动：http://%s:%d' % (HOST, PORT))
    log('模型：%s' % '、'.join(MODELS))
    try:
        log('面板脚本版本：%s（网页上的面板和它对不上时，面板会提示你按 F5 刷新网页）' % grader_script()[1])
    except OSError:
        pass
    log('图片放大：%s' % ('、'.join('%s %d 倍' % kv for kv in IMAGE_UPSCALE.items()) + '，其余用原图'
                          if Image is not None else '未启用（没装 Pillow），全部用原图'))
    log('日志文件：%s（已有 %d 条）；带原图的网页版：%s' % (LOG_CSV, len(_entries), LOG_HTML))
    try:
        write_csv()
        write_html()
    except Exception as ex:
        log('[提示] 写日志文件失败：%s' % ex)
    return server


def use_app_settings():
    """单独运行（开发调试用）时：接口地址、Key、模型，还有记录的存放位置，都和「AI阅卷助手」软件用同一份（不往源码文件夹里写学生的数据）"""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'yuejuan-app'))
    import core
    if not core.run_alone('ai2k12', sys.modules[__name__]):
        log('还没有 API Key：请打开「AI阅卷助手」，在「设置」里填好接口地址和 API Key，再重新运行')


def main():
    use_app_settings()
    try:
        server = start()
    except OSError as e:
        log('启动失败：端口 %d 可能已被占用（是不是已经开着一个转发程序？）%s' % (PORT, e))
        input('按回车退出')
        return
    log('改卷期间不要关这个窗口，Ctrl+C 退出')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log('已退出')


if __name__ == '__main__':
    main()
