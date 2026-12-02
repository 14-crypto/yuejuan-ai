# -*- coding: utf-8 -*-
r"""
一个阅卷网站的本机服务（http://127.0.0.1:端口）：把阅卷面板交给网页，替它下载答题图、请 AI 批、记日志。四个网站共用这一份，
差别都写在 sites.py 和 ..\panel\ 里。

  GET  /ping         在不在、面板的版本、有多少条记录
  GET  /grader.js    面板：panel\core.js（界面和流程）+ panel\<网站>.js（怎么从网页上取图、填分、提交）
  POST /log          面板的所有请求，body 里的 op 说明要干什么（都走这一个路径：只有实验的请求要经浏览器扩展转发，扩展只放行固定的几个路径）
    page             页面上是哪道题、多少分 -> 软件里用哪道题批
    use              老师在面板上选定用哪道题
    look             这一份以前批过没有、交过多少分
    ahead            提前批后面几份（网页预先加载好的），轮到它时直接拿结果
    grade            批一份：第一次带上答题图；AI 还没批完就回 working，面板再来问（同一份不会重复批）
    save / final     记一份 / 记老师最后提交的分数
    auto             老师看过提醒，确认直接用全自动
    recheck-queue / recheck-result   回评：去哪几份改分、改成了没有

只接受这个网站自己的页面发来的请求；接口地址、API Key 只在软件里，网页上没有。
"""
import base64
import hashlib
import json
import os
import re
import socket
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import parse_qs, urlparse

import aicall
import grader
import questions

HOST = '127.0.0.1'
IMAGE_TIMEOUT = 30
KEEP = 2 * 3600        # 批好的结果留多久（面板刷新了、暂停了，回来不用重新批）
AT_ONCE = 3            # 同时最多批几份


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, d):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(path + '.tmp', path)


class Job:
    def __init__(self, qid, paper, sig):
        self.qid, self.paper, self.sig = qid, paper, sig
        self.state, self.result, self.error, self.kind, self.note = 'working', None, '', '', ''
        self.t = time.time()
        self.images = []
        self.done = threading.Event()
        self.stop = False


class SiteService:
    """desk：改卷台（desk.py），题目、记录、AI 接口都向它要；log(字) 写运行记录"""

    def __init__(self, site, desk, log, panel_dir):
        self.site, self.desk, self.log, self.panel_dir = site, desk, log, panel_dir
        self.records = desk.records(site['key'])
        self.lock = threading.RLock()
        self.jobs = {}             # (题目, 版本, 答题图的指纹) -> Job：认图不认编号，提前批的、同一份再来问的，都是同一个
        self.sigs = {}             # (题目, 版本, 卷子编号) -> 答题图的指纹
        self.slots = threading.Semaphore(AT_ONCE)
        self.cache = {}            # 下载过的答题图：指纹 -> (时间, 字节, 类型)
        self.server = None
        self.seen = 0              # 面板最近一次来联系的时间（界面上显示“阅卷网页已连上”）
        self.page = {}             # 面板上一次报来的：题名、满分

    # ---------- 面板脚本 ----------
    def script(self):
        out = []
        for name in ('core.js', self.site['key'] + '.js'):
            with open(os.path.join(self.panel_dir, name), encoding='utf-8') as f:
                out.append(f.read())
        text = '\n'.join(out)
        ver = hashlib.sha1(text.encode('utf-8')).hexdigest()[:8]
        conf = {'key': self.site['key'], 'name': self.site['name'], 'port': self.site['port'], 'ver': ver, 'unit': self.site['unit'], 'step': self.site['step']}
        return 'window.__yjSite = %s;\n%s' % (json.dumps(conf, ensure_ascii=False), text), ver

    def origin_ok(self, origin):
        """哪些来源可以用：这个网站自己的页面、浏览器扩展；没有 Origin 的是扩展后台或者本机程序"""
        if origin is None or origin.startswith('chrome-extension://'):
            return True
        host = re.sub('^https://', '', origin) if origin.startswith('https://') else ''
        return any(host == d or host.endswith('.' + d) for d in self.site['origins']) or origin in self.site.get('test_origins', ())

    # ---------- 答题图 ----------
    @staticmethod
    def image_key(url):
        """一张图的身份：网址取 主机 + 路径 + 裁剪参数（签名、过期时间每次都变，不算）；data URL 取内容"""
        if url.startswith(('http://', 'https://')):
            u = urlparse(url)
            url = '%s%s#%s' % (u.netloc, u.path, (parse_qs(u.query).get('x-oss-process') or [''])[0])
        return hashlib.sha1(url.encode('utf-8')).hexdigest()

    def fetch(self, url):
        """答题图的 (字节, 类型)"""
        key = self.image_key(url)
        with self.lock:
            hit = self.cache.get(key)
        if hit and time.time() - hit[0] < 900:
            return hit[1], hit[2]
        if url.startswith('data:image/') and ';base64,' in url:
            head, b64 = url.split(',', 1)
            data, ctype = base64.b64decode(b64), head[5:].split(';')[0]
        elif url.startswith(('http://', 'https://')):
            host = urlparse(url).hostname or ''
            if not any(host == s.lstrip('.') or host.endswith(s) for s in self.site['images']):
                raise ValueError('不替这个网站下载图片：%s' % host)
            data, ctype, last = None, '', None
            for n in range(3):
                if n:
                    time.sleep(2 * n)
                try:
                    req = urlrequest.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': self.site['referer']})
                    with urlrequest.urlopen(req, timeout=IMAGE_TIMEOUT) as r:
                        data, ctype = r.read(30_000_000), (r.headers.get('Content-Type') or 'image/jpeg').split(';')[0]
                    break
                except urlerror.HTTPError as e:
                    if e.code < 500:
                        raise ValueError('答题图下载不了（HTTP %d）%s' % (e.code, '：链接过期了，刷新一下网页' if e.code == 403 else ''))
                    last = e
                except Exception as e:      # 超时、断线、TLS 握手失败：再试
                    last = e
            if data is None:
                raise ValueError('答题图下载失败：%s' % last)
        else:
            raise ValueError('认不得的答题图地址')
        with self.lock:
            self.cache[key] = (time.time(), data, ctype)
            for k in sorted(self.cache, key=lambda k: self.cache[k][0])[:-60]:
                del self.cache[k]
        return data, ctype

    # ---------- 批 ----------
    def _run(self, job, q, urls):
        with self.slots:
            try:
                if job.stop:
                    raise aicall.AIError('stop', '已停止')
                try:
                    job.images = [self.fetch(u) for u in urls]
                except ValueError as e:
                    raise aicall.AIError('image', str(e))
                r = grader.grade(self.desk.conf(), self.desk.for_grading(q), [d for d, _ in job.images], self.desk.question_images(q), stopped=lambda: job.stop, note=lambda t: setattr(job, 'note', t))
                job.result, job.state = r, 'done'
                self.log('%s　%s：AI %s 分（%s，%.0f 秒）%s' % (questions.label(q), job.paper[-8:], questions.fmt(r['score']), r['model'], r['ms'] / 1000, '　要看一眼：' + r['review'] if r['review'] else ''))
            except aicall.AIError as e:
                job.state, job.error, job.kind = 'failed', e.text, e.kind
                if e.kind != 'stop':
                    self.log('%s　%s：没批成，%s' % (questions.label(q), job.paper[-8:], e.text))
            except Exception as e:
                job.state, job.error, job.kind = 'failed', '软件内部出错了：%s' % e, 'bug'
                self.log('批改出错：\n' + traceback.format_exc())
            finally:
                job.t = time.time()
                job.done.set()

    def grade(self, d):
        qid, paper = str(d.get('qid') or ''), str(d.get('paper') or '')
        urls = [u for u in d.get('images') or [] if isinstance(u, str)]
        q = self.desk.store.get(qid)
        if not q or q.get('site') != self.site['key'] or not paper:
            return {'state': 'failed', 'kind': 'q', 'error': '软件里没有这道题了，请回到「改卷」页看一下'}
        bad = questions.problems(q)
        if bad:
            return {'state': 'failed', 'kind': 'q', 'error': '这道题还没准备好：%s' % bad[0][1]}
        with self.lock:
            sig = self.sig_of(urls) if urls else self.sigs.get((qid, q['ver'], paper))
            if not sig:
                return {'state': 'failed', 'kind': 'lost', 'error': '没有收到这份的答题图'}
            self.sigs[(qid, q['ver'], paper)] = sig
            job = self.jobs.get((qid, q['ver'], sig))
            if job and urls and (job.state == 'failed' or d.get('again') and job.state != 'working'):
                job = None
            if job and urls:
                job.stop = False      # 刚点了暂停、马上又点开始：AI 还没批完的话，接着用这一次
            if not job:
                if not urls:
                    return {'state': 'failed', 'kind': 'lost', 'error': '没有收到这份的答题图'}
                job = self._start(q, paper, sig, urls)
            job.paper = paper
        try:
            wait = min(25.0, max(0.0, float(d.get('wait') or 0)))
        except (TypeError, ValueError):
            wait = 0
        job.done.wait(wait)
        if job.state == 'working':
            return {'state': 'working', 'note': job.note, 'secs': round(time.time() - job.t)}
        if job.state == 'failed':
            return {'state': 'failed', 'error': job.error, 'kind': job.kind}
        return {'state': 'done', 'result': job.result, 'qver': q['ver']}

    @classmethod
    def sig_of(cls, urls):
        return hashlib.sha1('|'.join(cls.image_key(u) for u in urls).encode('ascii')).hexdigest()

    def _start(self, q, paper, sig, urls):
        for k in [k for k, j in self.jobs.items() if j.state != 'working' and time.time() - j.t > KEEP]:
            del self.jobs[k]
        for k in list(self.sigs)[:-500]:
            del self.sigs[k]
        job = self.jobs[(q['id'], q['ver'], sig)] = Job(q['id'], paper, sig)
        threading.Thread(target=self._run, args=(job, q, urls), daemon=True).start()
        return job

    def ahead(self, d):
        """提前批后面几份：papers 是一份一组答题图的网址"""
        q = self.desk.store.get(str(d.get('qid') or ''))
        if not q or q.get('site') != self.site['key'] or questions.problems(q):
            return {'ok': False}
        n = 0
        for urls in (d.get('papers') if isinstance(d.get('papers'), list) else [])[:3]:
            urls = [u for u in urls if isinstance(u, str)] if isinstance(urls, list) else []
            if not urls:
                continue
            sig = self.sig_of(urls)
            with self.lock:
                if (q['id'], q['ver'], sig) not in self.jobs and sum(j.state == 'working' for j in self.jobs.values()) < AT_ONCE:
                    self._start(q, '提前批', sig, urls)
                    n += 1
        return {'ok': True, 'n': n}

    def look(self, d):
        """这一份以前批过没有"""
        e = self.records.get('%s|%s' % (d.get('qid'), d.get('paper')))
        if not e:
            return {'ok': True, 'known': False, 'ai': None, 'final': None}
        keep = ('rows', 'text', 'comment', 'review', 'flags', 'level', 'base', 'adjust', 'essay', 'model', 'full', 'n')
        return {'ok': True, 'known': True, 'ai': e.get('aiScore'), 'final': e.get('finalScore'), 'entry': dict({k: e[k] for k in keep if k in e}, score=e.get('aiScore'), kind=(e.get('q') or {}).get('kind') or '')}

    def cancel(self, d):
        with self.lock:
            for (qid, _v, _sig), job in list(self.jobs.items()):
                if qid == d.get('qid') and job.paper == d.get('paper') and job.state == 'working':
                    job.stop = True
        return {'ok': True}

    def _job_of(self, qid, paper):
        """这一份批好了的结果（题目改过规则的，以最近批的为准）"""
        with self.lock:
            got = [j for (q, _v, _s), j in self.jobs.items() if q == qid and j.paper == paper and j.state == 'done']
            return max(got, key=lambda j: j.t) if got else None

    # ---------- 记日志 ----------
    def save(self, d):
        """面板批完一份（填好分，或者要老师看一眼）：记进日志"""
        qid, paper = str(d.get('qid') or ''), str(d.get('paper') or '')
        q = self.desk.store.get(qid)
        if not q or not paper:
            return {'ok': False, 'error': '软件里没有这道题了'}
        eid = '%s|%s' % (qid, paper)
        job = self._job_of(qid, paper)
        with self.records.lock:
            old = self.records.get(eid) or {}
            e = {'id': eid, 'v': 3, 'qid': qid, 'q': {'no': q['no'], 'label': questions.label(q), 'exam': q['exam'], 'full': q['full'], 'kind': q['kind']}, 'full': q['full'],
                 'paper': paper, 'code': str(d.get('code') or old.get('code') or ''), 'imageId': str(d.get('imageId') or old.get('imageId') or ''),
                 'progress': str(d.get('progress') or old.get('progress') or ''), 'time': old.get('time') or questions.now(), 'mode': '全自动' if d.get('mode') == 'auto' else '半自动',
                 'n': old.get('n') or self.records.next_no(qid), 'note': questions.text(d.get('note'), 300), 'ver': str(d.get('ver') or '')}
            if job:
                r = job.result
                e.update({k: r[k] for k in ('rows', 'text', 'comment', 'review', 'flags', 'level', 'base', 'adjust', 'essay', 'model', 'ms', 'qver') if k in r})
                e['aiScore'] = r['score']
            elif 'aiScore' not in old:
                e['aiScore'] = None
                e['review'] = questions.text(d.get('review'), 200)
            final = questions.number(d.get('final'))
            if final is not None and old.get('finalScore') is None:
                e.update(finalScore=final, finalAt=questions.now())
            elif 'finalScore' not in old:
                e['finalScore'] = None
            if job and job.images and not old.get('imageFiles'):
                try:
                    e['imageFiles'] = self.records.save_images(e['code'] or paper, job.images)
                    job.images = []      # 存好了就不占着内存（批几百份，几百张图）
                except OSError as ex:
                    self.log('[提示] 答题图没存上：%s' % ex)
            e = self.records.put(e)
        self.desk.graded(q)
        return {'ok': True, 'counts': self.desk.counts(qid)}

    def final(self, d):
        """老师（或全自动）提交的分数"""
        eid, score = '%s|%s' % (d.get('qid'), d.get('paper')), questions.number(d.get('score'))
        old = self.records.get(eid)
        if score is None:
            return {'ok': False}
        if not old:      # AI 还没批完老师就交了：先记着，批完存的时候带上
            return {'ok': True, 'later': True}
        if old.get('finalScore') != score:
            e = {'id': eid, 'finalScore': score}
            if old.get('finalScore') is None:      # 只在第一次提交时记：回评改分不挪它在“提交先后”里的位置
                e['finalAt'] = questions.now()
            self.records.put(e)
            ai = old.get('aiScore')
            self.log('%s　第 %s 份：提交 %s 分%s' % ((old.get('q') or {}).get('label') or '', old.get('n') or '?', questions.fmt(score),
                                              '' if ai is None else '（和 AI 一样）' if ai == score else '（AI 给 %s）' % questions.fmt(ai)))
        self.desk.graded(None)
        return {'ok': True, 'counts': self.desk.counts(str(d.get('qid')))}

    # ---------- 回评（只有实验）：软件日志页里填了审核后的分数，网页上的面板回去把分数改过来 ----------
    def _recheck_files(self):
        return tuple(os.path.join(self.records.folder, '%s_%s.json' % (self.site['key'], x)) for x in ('recheck', 'recheck_done'))

    def recheck_queue(self):
        marks, done = (read_json(p) for p in self._recheck_files())
        with self.records.lock:
            es = list(self.records.load().values())
        given = [e for e in es if e.get('finalScore') is not None and e.get('imageId')]
        given.sort(key=lambda e: e.get('finalAt') or e.get('time') or '')
        order = [str(e['imageId']) for e in given]      # 平台的“已阅”列表是按提交先后排的，面板靠它估计一份排第几
        pos, by, items, fulls = {v: i for i, v in enumerate(order)}, {e['id']: e for e in es}, [], []
        for eid, m in marks.items():
            e = by.get(eid)
            if not e or e.get('finalScore') is None or not isinstance(m, dict):
                continue
            full, sc = questions.number(e.get('full'), 1) or 15, questions.number(m.get('score'))
            if sc is None or not 0 <= sc <= full or isinstance(done.get(eid), dict) and done[eid].get('markAt') == m.get('at'):
                continue
            fulls.append(full)
            items.append({'id': eid, 'imageId': str(e.get('imageId')), 'score': sc, 'markAt': m.get('at'), 'prev': e.get('finalScore'), 'progress': e.get('progress', '')})
        items.sort(key=lambda it: pos.get(it['imageId'], 10 ** 9))
        return {'ok': True, 'items': items, 'order': order, 'full': max(fulls or [15])}

    def recheck_result(self, d):
        eid, state = d.get('id'), d.get('state')
        e = self.records.get(eid) if isinstance(eid, str) else None
        if not e or state not in ('done', 'failed'):
            return {'ok': False, 'error': 'bad request'}
        path, score = self._recheck_files()[1], questions.number(d.get('score'))
        with self.lock:
            done = read_json(path)
            done[eid] = {'markAt': d.get('markAt'), 'state': state, 'score': score, 'note': str(d.get('note') or '')[:300], 'doneAt': questions.now()}
            write_json(path, done)
        if state == 'done' and score is not None and score != e.get('finalScore'):
            self.records.put({'id': eid, 'finalScore': score, 'recheck': {'from': e.get('finalScore'), 'to': score, 'at': questions.now()}})
        self.log('回评 %s：%s' % (e.get('progress') or e.get('n') or '', '改成 %s 分了' % questions.fmt(score) if state == 'done' else '没成功（%s）' % done[eid]['note']))
        self.desk.graded(None)
        return {'ok': True}

    # ---------- 分派 ----------
    def handle(self, d):
        op = d.get('op')
        self.seen = time.time()
        if op == 'page':
            self.page = {'block': questions.text(d.get('block'), 60), 'full': questions.number(d.get('full'))}
            return self.desk.for_page(self.site['key'], self.page['block'], self.page['full'])
        if op == 'use':
            return self.desk.bind(self.site['key'], str(d.get('qid') or ''), questions.text(d.get('block'), 60), questions.number(d.get('full')))
        if op == 'look':
            return self.look(d)
        if op == 'ahead':
            return self.ahead(d)
        if op == 'grade':
            return self.grade(d)
        if op == 'cancel':
            return self.cancel(d)
        if op == 'save':
            return self.save(d)
        if op == 'final':
            return self.final(d)
        if op == 'auto':
            return self.desk.auto_ok(str(d.get('qid') or ''))
        if op == 'recheck-queue':
            return self.recheck_queue()
        if op == 'recheck-result':
            return self.recheck_result(d)
        return {'ok': False, 'error': 'unknown op'}

    # ---------- 起停 ----------
    def start(self):
        """占好端口，返回 server（由调用方 serve_forever）。端口被占用时抛 OSError"""
        svc = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body, ctype='application/json; charset=utf-8'):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body, ensure_ascii=False)
                if isinstance(body, str):
                    body = body.encode('utf-8')
                self.send_response(status)
                origin = self.headers.get('Origin')
                if origin and svc.origin_ok(origin):
                    for k, v in (('Access-Control-Allow-Origin', origin), ('Vary', 'Origin'), ('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'),
                                 ('Access-Control-Allow-Headers', 'Content-Type'), ('Access-Control-Allow-Private-Network', 'true'), ('Access-Control-Max-Age', '600')):
                        self.send_header(k, v)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                self._send(204 if svc.origin_ok(self.headers.get('Origin')) else 403, b'')

            def do_GET(self):
                if not svc.origin_ok(self.headers.get('Origin')):
                    return self._send(403, {'error': 'origin not allowed'})
                path = self.path.split('?')[0]
                try:
                    if path == '/ping':
                        return self._send(200, {'ok': True, 'logCount': svc.records.count(), 'ver': svc.script()[1]})
                    if path == '/grader.js':
                        return self._send(200, svc.script()[0], 'application/javascript; charset=utf-8')
                except OSError as e:
                    return self._send(500, {'error': str(e)})
                self._send(404, {'error': 'not found'})

            def do_POST(self):
                if not svc.origin_ok(self.headers.get('Origin')):
                    return self._send(403, {'error': 'origin not allowed'})
                n = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(n) if 0 < n <= 80_000_000 else b''
                if self.path.split('?')[0] != '/log':
                    return self._send(404, {'error': 'not found'})
                try:
                    d = json.loads(body.decode('utf-8'))
                except ValueError:
                    d = None
                if not isinstance(d, dict):
                    return self._send(400, {'error': 'bad json'})
                try:
                    out = svc.handle(d)
                except Exception:
                    svc.log('处理面板的请求出错：\n' + traceback.format_exc())
                    return self._send(500, {'ok': False, 'error': '软件内部出错了，详情见「改卷」页底下的运行记录'})
                self._send(200, out)

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            # Windows 默认允许两个程序占同一个端口，网页的请求会乱分给两个程序；改成独占：占不到就直接报错
            allow_reuse_address = os.name != 'nt'

            def server_bind(self):
                if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                    self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                super().server_bind()

            def handle_error(self, request, client_address):
                pass      # 网页那边先断开了连接（刷新、关页面）：正常

        self.server = Server((HOST, self.site['port']), Handler)
        self.log('服务已启动（端口 %d）。打开阅卷网页，或者在已经打开的阅卷网页上按 F5' % self.site['port'])
        return self.server
