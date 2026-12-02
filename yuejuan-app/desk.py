# -*- coding: utf-8 -*-
r"""
改卷台：「改卷」页的后台。放题目 → AI 认 → 选要改哪道 → 放答案 → AI 整理成给分表 → 启动 → 看过几份以后归纳规则。

AI 干活都要十几秒到一分钟，放在后台线程里（Jobs），界面每秒来看一次 view()：没变就回 {'same': True}，变了才把内容带上。
"""
import io
import re
import threading
import time
import traceback
import unicodedata

import aicall
import aiconf
import docfiles
import prepare
import questions
import reclog
import sites
from questions import fmt, label, number, text

PAD = 0.05             # AI 框的题目位置上下各放宽这么多（它框得不太准，宁可多一点，不能漏）
RETRY_MAX = 8          # 一次最多拿几份试新规则


def numbers(no):
    """题号里的数：12～14 -> {12, 13, 14}，三-12 -> {12}，17(1) -> {17}，作文 -> 空的（看不出来）"""
    t = re.sub(r'\([^()]*\)', '', unicodedata.normalize('NFKC', no or ''))
    out = set()
    for a, b in re.findall(r'(\d{1,4})(?:\s*[~\-–—至到]\s*(\d{1,4}))?', t):
        a, b = int(a), int(b or a)
        out |= set(range(a, b + 1)) if a <= b <= a + 99 else {a, b}
    return out


def days_ago(when):
    """这个时间是几天前（看不懂就是 0）"""
    try:
        return max(0, int((time.time() - time.mktime(time.strptime(when[:19], '%Y-%m-%d %H:%M:%S'))) // 86400))
    except (TypeError, ValueError, OverflowError):
        return 0


def day(when):
    """给老师看的日子：9 月 24 日（不是今年的带上年份）"""
    m = re.match(r'(\d{4})-(\d\d)-(\d\d)', when or '')
    return '' if not m else ('' if m.group(1) == time.strftime('%Y') else m.group(1) + ' 年 ') + '%d 月 %d 日' % (int(m.group(2)), int(m.group(3)))


class Job:
    def __init__(self, oid, kind, what):
        self.oid, self.kind, self.what = oid, kind, what
        self.state, self.error, self.note, self.t0, self.stop = 'working', '', '', time.time(), False


class Jobs:
    def __init__(self, changed, log):
        self.all, self.lock, self.changed, self.log, self.rev = {}, threading.RLock(), changed, log, 0

    def start(self, oid, kind, what, fn):
        """后台跑 fn(job)；同一个东西上同一件事正在跑就不再起一个"""
        with self.lock:
            j = self.all.get((oid, kind))
            if j and j.state == 'working':
                return j
            j = self.all[(oid, kind)] = Job(oid, kind, what)
            self.rev += 1

        def work():
            try:
                fn(j)
                j.state = 'done'
            except aicall.AIError as e:
                j.state, j.error = ('stopped', '') if e.kind == 'stop' or j.stop else ('failed', e.text)
                if j.state == 'failed':
                    self.log('%s没成功：%s' % (what, e.text))
            except Exception as e:
                j.state, j.error = 'failed', '软件内部出错了：%s' % e
                self.log('%s出错：\n%s' % (what, traceback.format_exc()))
            if j.stop and j.state == 'done':
                j.state = 'stopped'
            with self.lock:
                self.rev += 1
            self.changed()
        threading.Thread(target=work, daemon=True).start()
        self.changed()
        return j

    def get(self, oid, kind):
        return self.all.get((oid, kind))

    def working(self, oid, kind=None):
        return any(j.state == 'working' for (o, k), j in list(self.all.items()) if o == oid and kind in (None, k))

    def stop(self, oid):
        with self.lock:
            for (o, _k), j in self.all.items():
                if o == oid and j.state == 'working':
                    j.stop, j.state = True, 'stopped'
                    self.rev += 1
        self.changed()

    def clear(self, oid, kind=None):
        with self.lock:
            for k in [k for k in self.all if k[0] == oid and kind in (None, k[1])]:
                self.all.pop(k)
            self.rev += 1

    def info(self, oid):
        """给界面的：{种类: {state, secs, note, error}}"""
        return {k: {'state': j.state, 'secs': round(time.time() - j.t0), 'note': j.note, 'error': j.error} for (o, k), j in list(self.all.items()) if o == oid}


class Desk:
    def __init__(self, data_root, conf, log, changed):
        """conf() -> (接口地址, Key, 模型)；log(网站名, 字) 写运行记录；changed() 告诉界面有变化"""
        self.data_root, self.conf, self.log, self.changed = data_root, conf, log, changed
        self.store = questions.Store(data_root)
        self.jobs = Jobs(changed, lambda t: log('', t))
        self.logs = {}
        self.lock = threading.RLock()
        self.active = {}            # 网站 -> 现在用哪道题批
        self.on_active = lambda: None      # active 变了：存进设置（core 交进来）
        self._count_cache = {}

    # ---------- 记录 ----------
    def records(self, key):
        with self.lock:
            if key not in self.logs:
                import os
                s = sites.BY_KEY[key]
                self.logs[key] = reclog.SiteLog(os.path.join(self.data_root, s['name']), s['jsonl'], s['pictures'])
            return self.logs[key]

    def forget_papers(self, site):
        """阅卷记录清理过了：内存里的重新读；题目里记着的、已经删掉的那些卷子的东西（老师写的备注、归纳到一半的规则）也去掉"""
        log = self.records(site)
        log.forget()
        self._count_cache.clear()
        for q in self.store.all('q-', site):
            gone = lambda e: log.get(e) is None      # noqa: E731
            if any(gone(e) for e in list(q['notes']) + list(q['dealt'])) or q['suggest'] or q['retry']:
                self.store.edit(q['id'], lambda o: o.update(notes={k: v for k, v in o['notes'].items() if not gone(k)}, dealt={k: v for k, v in o['dealt'].items() if not gone(k)}, suggest=None, retry=None))
        self.changed()

    def graded(self, q):
        """又批了一份。题目“最近用过”的时间一分钟记一次就够了，别每批一份都写一遍文件"""
        if q and q['used'][:16] != questions.now()[:16]:
            self.store.edit(q['id'], lambda o: o.update(used=questions.now()), quiet=True)
        self.changed()

    def counts(self, qid):
        """批了几份、老师没改 AI 的分几份、改过几份、要看一眼的几份"""
        q = self.store.get(qid)
        if not q or q['site'] not in sites.BY_KEY:
            return {'graded': 0, 'same': 0, 'changed': 0, 'review': 0, 'wait': 0}
        log = self.records(q['site'])
        hit = self._count_cache.get(qid)
        if hit and hit[0] == log.rev and hit[2] is log.entries:
            return dict(hit[1])
        c = {'graded': 0, 'same': 0, 'changed': 0, 'review': 0, 'wait': 0}
        for e in log.of(qid):
            ai, fin = e.get('aiScore'), e.get('finalScore')
            if ai is None and fin is None:
                continue
            c['graded'] += 1
            if fin is None:
                c['wait'] += 1
            elif ai is not None:
                c['same' if ai == fin else 'changed'] += 1
            if e.get('review'):
                c['review'] += 1
        self._count_cache[qid] = (log.rev, c, log.entries)
        return dict(c)

    # ---------- 界面要的 ----------
    def brief(self, q):
        """题目列表里的一项"""
        jobs = self.jobs.info(q['id'])
        busy = next((k for k, j in jobs.items() if j['state'] == 'working'), '')
        bad = questions.problems(q)
        return {'id': q['id'], 'label': label(q), 'no': q['no'], 'exam': q['exam'], 'full': q['full'], 'kind': q['kind'], 'ready': not bad, 'why': bad[0][1] if bad else '', 'busy': busy,
                'failed': any(j['state'] == 'failed' for j in jobs.values()), 'counts': self.counts(q['id']), 'active': self.active.get(q['site']) == q['id'],
                'archived': q['archived'], 'created': q['created'], 'used': q['used'], 'updated': q['updated']}

    def listing(self, site):
        qs = [self.brief(q) for q in self.store.all('q-', site)]
        qs.sort(key=lambda q: (q['created'], [int(x) for x in re.findall(r'\d+', q['no'])] or [0], q['no'], q['id']))
        ds = [{'id': d['id'], 'state': d['state'], 'found': len(d['found']), 'pages': len(d['pages']), 'created': d['created'], 'busy': self.jobs.working(d['id'])}
              for d in self.store.all('d-', site) if d['state'] != 'done']
        return qs, ds

    def view(self, site, oid='', since=''):
        """界面每秒来取一次。oid：正看着的题或草稿；since：上次拿到的指纹，没变就不用再给一遍"""
        if site not in sites.BY_KEY:
            return {'ok': True, 'sig': '', 'questions': [], 'drafts': [], 'it': None}
        log = self.records(site)
        sig = '%s|%s|%d|%d|%d|%s' % (site, oid, self.store.rev, self.jobs.rev, log.rev, self.active.get(site, ''))
        if since == sig:
            return {'ok': True, 'same': True, 'sig': sig, 'jobs': self.jobs.info(oid)}
        qs, ds = self.listing(site)
        out = {'ok': True, 'sig': sig, 'questions': qs, 'drafts': ds, 'it': None, 'jobs': self.jobs.info(oid)}
        it = self.store.get(oid) if oid else None
        if it and it.get('site') == site:
            out['it'] = self.full(it)
        return out

    def full(self, it):
        if it['id'].startswith('d-'):
            d = {k: it[k] for k in ('id', 'site', 'pages', 'text', 'found', 'state', 'error', 'note', 'exam')}
            d.update(what='draft', rev=it.get('rev') or 0)
            made = {q['no']: q['id'] for q in self.store.all('q-', it['site']) if q.get('draft') == it['id']}
            d['found'] = [dict(f, made=made.get(f['no'], '')) for f in d['found']]
            return d
        q = {k: it[k] for k in ('id', 'site', 'exam', 'no', 'type', 'full', 'kind', 'text', 'pages', 'answer', 'rows', 'levels', 'essay', 'extra', 'rules', 'round', 'bind', 'auto_ok', 'ver',
                                'suggest', 'retry', 'archived', 'told', 'created', 'used', 'draft', 'updated')}
        q.update(what='question', rev=it.get('rev') or 0, label=label(it), total=questions.total(it), problems=questions.problems(it), counts=self.counts(it['id']), changed=self.changed_list(it),
                 half=it['kind'] != 'levels' and any(r['score'] != int(r['score']) or r['partial'] for r in it['rows']), step=sites.BY_KEY[it['site']]['step'])
        d = self.store.get(it['draft']) if it.get('draft') else None
        q['draft_pages'] = d['pages'] if d else []
        return q

    def changed_list(self, q):
        """老师改过分、还没归纳进规则的几份（新的在前）"""
        out = []
        for e in self.records(q['site']).of(q['id']):
            ai, fin = e.get('aiScore'), e.get('finalScore')
            if fin is None or ai == fin or (ai is None and not e.get('rows')):
                continue
            if q['dealt'].get(e['id']) == fin:
                continue
            rows = [{'part': r.get('part'), 'what': r.get('what'), 'got': r.get('got'), 'full': r.get('full'), 'why': r.get('why'), 'read': r.get('read')} for r in e.get('rows') or []]
            out.append({'id': e['id'], 'n': e.get('n'), 'ai': ai, 'final': fin, 'comment': e.get('comment') or '', 'review': e.get('review') or '', 'rows': rows,
                        'note': q['notes'].get(e['id'], ''), 'images': len(e.get('imageFiles') or []), 'time': e.get('time') or ''})
        out.sort(key=lambda x: x['n'] or 0, reverse=True)
        return out[:40]

    # ---------- 放题目 ----------
    def upload(self, site, oid, slot, name, data):
        """放进来一个文件。slot：question 放到草稿（oid 空着就新开一个）或者给一道题换题目的图，answer 放到一道题的答案里"""
        if site not in sites.BY_KEY:
            return {'ok': False, 'error': '先选好阅卷网站'}
        try:
            got = docfiles.read(name, data)
        except docfiles.Unreadable as e:
            return {'ok': False, 'error': str(e), 'id': oid}
        except Exception:
            self.log('', '读文件出错：\n' + traceback.format_exc())
            return {'ok': False, 'error': '「%s」读不出来' % name, 'id': oid}
        it = self.store.get(oid) if oid else None
        if not it and slot == 'question':
            it = self.store.put({'id': questions.new_id('d'), 'v': 1, 'site': site, 'pages': [], 'text': '', 'found': [], 'state': 'new', 'error': '', 'note': '', 'exam': '',
                                 'created': questions.now(), 'updated': questions.now()})
        if not it:
            return {'ok': False, 'error': '找不到这道题了'}
        oid = it['id']
        have = len(it['answer']['pages'] if slot == 'answer' else it['pages'])
        if have + len(got['pages']) > 40:
            return {'ok': False, 'error': '图太多了：一次最多放 40 张', 'id': oid}
        pages = [dict(self.store.add_image(oid, im, 'a' if slot == 'answer' else 'p'), name=text(name, 80)) for im in got['pages']]

        def go(o):
            if slot == 'answer':
                o['answer']['pages'] = o['answer']['pages'] + pages
                if got['text']:
                    o['answer']['text'] = (o['answer']['text'] + '\n' + got['text']).strip() if o['answer']['by'] == 'typed' else got['text']
                    o['answer']['by'] = 'typed'
            else:
                o['pages'] = o['pages'] + pages
                if got['text']:
                    o['text'] = (o['text'] + '\n' + got['text']).strip()[:30000]
                    if oid.startswith('q-'):
                        o['ver'] += 1
        self.store.edit(oid, go)
        self.changed()
        return {'ok': True, 'id': oid, 'pages': len(pages), 'text': bool(got['text']), 'note': got['note']}

    def paste_text(self, site, oid, slot, words):
        """粘贴进来一段文字（不是图）"""
        words = text(words, 30000)
        if not words:
            return {'ok': False, 'error': '没有内容'}
        return self.upload(site, oid, slot, '粘贴的文字.txt', words.encode('utf-8'))

    def _url(self, oid, f, side=2200):
        with open(self.store.path(oid, f), 'rb') as fh:
            return aicall.to_url(fh.read(), small=0, big=side)

    def find(self, oid):
        """认出草稿里有哪些题"""
        d = self.store.get(oid)
        if not d or not oid.startswith('d-') or not (d['pages'] or d['text']):
            return {'ok': False, 'error': '还没放题目'}
        self.store.edit(oid, lambda o: o.update(state='finding', error='', note='', found=[]))

        def go(job):
            urls = [self._url(oid, p['f']) for p in d['pages'][:12]]
            r = prepare.recognize(self.conf(), urls, d['text'], stopped=lambda: job.stop, note=lambda t: setattr(job, 'note', t))
            if job.stop:
                return
            self.store.edit(oid, lambda o: o.update(found=r['questions'], exam=r['exam'], note=r['note'], state='choose' if r['questions'] else 'none'))
            if len(r['questions']) == 1 and not prepare.CHOICE.search(r['questions'][0]['type']):
                self.pick(oid, [0])
        self.jobs.start(oid, 'find', '认题目', go)
        return {'ok': True}

    def pick(self, oid, idxs):
        """选好要改哪几道：一道题建一个，题目的图裁出来，题目的文字另外请 AI 抄"""
        d = self.store.get(oid)
        if not d:
            return {'ok': False, 'error': '找不到这份题目了'}
        made = []
        for i in idxs:
            if not isinstance(i, int) or not 0 <= i < len(d['found']):
                continue
            f = d['found'][i]
            q = questions.blank(d['site'])
            q.update(no=f['no'], type=f['type'], full=f['full'], exam=d.get('exam') or time.strftime('%#m 月 %#d 日' if __import__('os').name == 'nt' else '%-m 月 %-d 日'), draft=oid)
            spots = f.get('spots') or [{'page': k + 1, 'rect': [0, 0, 1, 1]} for k in range(len(d['pages']))]
            for sp in spots:
                page = d['pages'][sp['page'] - 1] if 1 <= sp['page'] <= len(d['pages']) else None
                if page:
                    r = sp['rect']
                    rect = [max(0.0, r[0] - 0.03), max(0.0, r[1] - PAD), min(1.0, r[2] + 0.03), min(1.0, r[3] + PAD)]
                    q['pages'].append(self._crop(q['id'], oid, page['f'], rect))
            if f.get('text'):
                q['text'], q['figure'] = f['text'], '［图］' in f['text']
            elif not d['pages']:
                q['text'] = ''
            self.store.put(q)
            made.append(q['id'])
            if not q['text']:
                self.read_text(q['id'])
        if made:
            self.store.edit(oid, lambda o: o.update(state='done'))
        self.changed()
        return {'ok': bool(made), 'ids': made, 'error': '' if made else '还没选要改哪道'}

    def _crop(self, qid, oid, f, rect):
        """从 oid 的图 f 上裁一块，存到 qid 里"""
        from PIL import Image
        with Image.open(self.store.path(oid, f)) as im:
            w, h = im.size
            box = (round(rect[0] * w), round(rect[1] * h), round(rect[2] * w), round(rect[3] * h))
            part = im.convert('RGB').crop(box) if box[2] - box[0] > 20 and box[3] - box[1] > 20 else im.convert('RGB')
        return dict(self.store.add_image(qid, part), src=f, rect=[round(x, 4) for x in rect])

    def recrop(self, qid, k, f, rect):
        """老师自己调了题目图的范围（k 是第几张；f 是草稿里的哪一页）"""
        q = self.store.get(qid)
        rect = [number(x, 0, 1) for x in rect] if isinstance(rect, list) and len(rect) == 4 else []
        if not q or None in rect or not rect or not 0 <= k < len(q['pages']) or rect[2] - rect[0] < 0.02 or rect[3] - rect[1] < 0.02:
            return {'ok': False, 'error': '范围不对'}
        if not self.store.path(q['draft'], f):
            return {'ok': False, 'error': '原图找不到了'}
        new = self._crop(qid, q['draft'], f, [float(x) for x in rect])
        old = q['pages'][k]

        def go(o):
            o['pages'][k] = new
        self.store.edit(qid, go)
        self.store.drop_images(qid, [old])
        self.changed()
        return {'ok': True}

    def read_text(self, qid):
        """请 AI 把题目抄成文字"""
        q = self.store.get(qid)
        d = self.store.get(q['draft']) if q and q.get('draft') else None
        if not q or not (q['pages'] or d and d['text']):
            return {'ok': False, 'error': '还没有题目的图'}

        def go(job):
            urls = [self._url(qid, p['f']) for p in q['pages'][:6]]
            r = prepare.transcribe(self.conf(), q['no'] or '这道', urls, (d or {}).get('text') or '', stopped=lambda: job.stop, note=lambda t: setattr(job, 'note', t))
            if not job.stop:
                self.store.edit(qid, lambda o: o.update(text=r['text'], figure=r['figure'], full=o['full'] or r['full'], told='；'.join(r['unsure']), ver=o['ver'] + 1))
        self.jobs.start(qid, 'text', '抄题目', go)
        return {'ok': True}

    def question_images(self, q):
        """批改时一起发给 AI 的题目图：题目里有图形、或者还没有文字的才发（文字能说清楚的，发图只会更慢）"""
        if not q.get('figure') and q.get('text'):
            return []
        out = []
        for p in q['pages'][:4]:
            path = self.store.path(q['id'], p['f'])
            if path:
                with open(path, 'rb') as f:
                    out.append(f.read())
        return out

    def for_grading(self, q):
        """批改用的那一份：合计有半分、网站只能打整数、老师又没说怎么办的，舍去"""
        if sites.BY_KEY[q['site']]['step'] >= 1 and q.get('round') in ('', 'half'):
            q = dict(q, round='floor')
        return q

    # ---------- 放答案 ----------
    def table(self, qid, kind='', blank=False):
        """请 AI 把答案整理成给分表。blank：老师没有答案，请 AI 先拟一份"""
        q = self.store.get(qid)
        if not q:
            return {'ok': False, 'error': '找不到这道题了'}
        a = q['answer']
        if not blank and not (a['pages'] or a['text'].strip()):
            return {'ok': False, 'error': '还没放答案'}
        self._table(qid, kind, blank)
        if not blank and not kind and a['pages'] and q['draft']:      # 同一张试卷上的别的题还没有答案：同一份答案，一起整理了
            for o in self.store.all('q-', q['site']):
                if o['id'] != qid and o['draft'] == q['draft'] and not questions.has_rules(o) and not o['answer']['pages'] and not o['answer']['text'] and not self.jobs.working(o['id'], 'table'):
                    pages = [dict(self._copy(o['id'], qid, p['f']), name=p.get('name', '')) for p in a['pages']]
                    self.store.edit(o['id'], lambda x, pages=pages: x['answer'].update(pages=pages))
                    self._table(o['id'], '', False)
        return {'ok': True}

    def _copy(self, to, frm, f):
        from PIL import Image
        with Image.open(self.store.path(frm, f)) as im:
            return self.store.add_image(to, im, 'a')

    def _table(self, qid, kind, blank):
        def go(job):
            t0 = time.time()
            while self.jobs.working(qid, 'text') and time.time() - t0 < 240:      # 题目还在抄：等它抄完，整理给分表要用
                job.note = '等题目抄完'
                time.sleep(0.2)
                if job.stop:
                    return
            job.note = ''
            q = self.store.get(qid)
            a = q['answer']
            urls = [] if blank else [self._url(qid, p['f']) for p in a['pages'][:10]]
            words = '' if blank else a['text'] if a['by'] in ('typed', 'teacher') or not urls else ''
            q_urls = [self._url(qid, p['f'], 1800) for p in q['pages'][:4]] if q['figure'] or not q['text'] else []
            r = prepare.structure(self.conf(), q, words, urls, q_urls, kind, stopped=lambda: job.stop, note=lambda t: setattr(job, 'note', t))
            if job.stop:
                return

            def put(o):
                o.update(kind=r['kind'], rows=r['rows'], levels=r['levels'], essay=r['essay'], told=r['told'], full=o['full'] or r['full'], ver=o['ver'] + 1, rules=[], suggest=None, retry=None)
                o['extra'] = r['extra'] if not o['extra'] or not kind else o['extra']
                o['answer']['text'], o['answer']['by'] = r['answer'] or o['answer']['text'], r['by']
            self.store.edit(qid, put)
        self.jobs.start(qid, 'table', '拟答案' if blank else '整理给分表', go)

    def drop_answer(self, qid):
        """换一份答案：原来放的答案图拿掉（给分表留着，新的整理好才换）"""
        q = self.store.get(qid)
        if not q:
            return {'ok': False}
        self.store.edit(qid, lambda o: o['answer'].update(pages=[], text='', by=''))
        self.store.drop_images(qid, q['answer']['pages'])
        self.changed()
        return {'ok': True}

    def drop_page(self, oid, f):
        """从草稿里拿掉一张图"""
        it = self.store.get(oid)
        hit = [p for p in (it or {}).get('pages', []) if p['f'] == f]
        if not hit:
            return {'ok': False}
        self.store.edit(oid, lambda o: o.update(pages=[p for p in o['pages'] if p['f'] != f]))
        self.store.drop_images(oid, hit)
        it = self.store.get(oid)
        if oid.startswith('d-') and not it['pages'] and not it['text']:
            self.store.remove(oid)
        self.changed()
        return {'ok': True}

    # ---------- 改、删 ----------
    def patch(self, qid, fields):
        q = self.store.patch(qid, fields if isinstance(fields, dict) else {})
        self.changed()
        return {'ok': bool(q), 'ver': q['ver'] if q else 0, 'rev': (q.get('rev') or 0) if q else 0, 'total': questions.total(q) if q else 0, 'problems': questions.problems(q) if q else [],
                'label': label(q) if q else '', 'error': '' if q else '找不到这道题了'}

    def remove(self, oid):
        it = self.store.get(oid)
        if not it:
            return {'ok': True}
        self.jobs.stop(oid)
        self.jobs.clear(oid)
        with self.lock:
            for k, v in list(self.active.items()):
                if v == oid:
                    self.active.pop(k)
        draft = it.get('draft') or ''
        self.store.remove(oid)
        if draft and not any(q['draft'] == draft for q in self.store.all('q-')):
            self.store.remove(draft)
        self.changed()
        return {'ok': True}

    def new_question(self, site):
        """不放图，自己打字：建一道空的题"""
        if site not in sites.BY_KEY:
            return {'ok': False, 'error': '先选好阅卷网站'}
        q = questions.blank(site)
        q['exam'] = time.strftime('%#m 月 %#d 日') if __import__('os').name == 'nt' else time.strftime('%-m 月 %-d 日')
        self.store.put(q)
        self.changed()
        return {'ok': True, 'id': q['id']}

    def stop(self, oid):
        self.jobs.stop(oid)
        it = self.store.get(oid)
        if it and oid.startswith('d-') and it['state'] == 'finding':
            self.store.edit(oid, lambda o: o.update(state='new'))
        return {'ok': True}

    def ok_error(self, oid, kind):
        """界面上的错误提示点掉了"""
        self.jobs.clear(oid, kind)
        self.changed()
        return {'ok': True}

    # ---------- 看过几份以后 ----------
    def note(self, qid, eid, words):
        """老师写的“为什么这么给”"""
        def go(q):
            if text(words, 300):
                q['notes'][eid] = text(words, 300)
            else:
                q['notes'].pop(eid, None)
        self.store.edit(qid, go, quiet=True)
        return {'ok': True}

    def suggest(self, qid, ids):
        """根据老师改过分的几份，请 AI 归纳规则"""
        q = self.store.get(qid)
        pick = [x for x in self.changed_list(q) if x['id'] in ids][:12] if q else []
        if not pick:
            return {'ok': False, 'error': '先勾上要归纳的那几份'}
        log = self.records(q['site'])

        def go(job):
            papers = []
            for x in sorted(pick, key=lambda x: x['n'] or 0):
                e = log.get(x['id']) or {}
                papers.append({'n': x['n'], 'ai': x['ai'], 'final': x['final'], 'note': x['note'], 'comment': x['comment'], 'text': e.get('text') or '；'.join(
                    '%s：%s' % (r.get('part'), r.get('read')) for r in e.get('rows') or [] if r.get('read')),
                    'rows': [{'n': '%d %s' % (r.get('n') or 0, r.get('part') or ''), 'got': r.get('got'), 'why': r.get('why') or ''} for r in e.get('rows') or [] if r.get('got') is not None]})
            rules = prepare.suggest(self.conf(), q, papers, stopped=lambda: job.stop, note=lambda t: setattr(job, 'note', t))
            if job.stop:
                return
            by_n = {x['n']: x['id'] for x in pick}
            items = [dict(r, id='s%d' % i, on=True, ids=[by_n[n] for n in r['from'] if n in by_n]) for i, r in enumerate(rules, 1)]
            self.store.edit(qid, lambda o: o.update(suggest={'at': questions.now(), 'items': items, 'ids': [x['id'] for x in pick], 'n': [x['n'] for x in pick]}))
        self.jobs.start(qid, 'rules', '归纳规则', go)
        return {'ok': True}

    def apply(self, qid, items):
        """把归纳出来的规则加进去：属于某一行的补在那一行后面，别的加到“补充的规则”里。items：[{row, text}]（老师可能改过字）"""
        q = self.store.get(qid)
        if not q or not q.get('suggest'):
            return {'ok': False, 'error': '没有要加的规则'}
        ids, log = q['suggest']['ids'], self.records(q['site'])
        good = [{'row': text(x.get('row'), 12), 'text': text(x.get('text'), 400)} for x in items if isinstance(x, dict) and text(x.get('text'), 400)]

        def go(o):
            for r in o['rows']:
                r['fresh'] = False
            for x in good:
                r = next((r for r in o['rows'] if r['id'] == x['row']), None)
                if r and o['kind'] == 'points':
                    r['note'] = (r['note'].rstrip('。；; ') + '；' if r['note'] else '') + x['text'].rstrip('。')
                    r['fresh'] = True
                elif r:
                    r['note'] = (r['note'].rstrip('。；; ') + '；' if r['note'] else '') + x['text'].rstrip('。')
                    r['fresh'] = True
                else:
                    o['rules'].append({'id': '%06x' % __import__('random').randrange(1 << 24), 'text': x['text'], 'at': questions.now(), 'n': len(ids)})
            for e in ids:
                got = log.get(e)
                if got:
                    o['dealt'][e] = got.get('finalScore')
            o['suggest'] = None
            o['retry'] = {'ids': ids[:RETRY_MAX], 'state': 'ask', 'items': [], 'ver': o['ver'] + (1 if good else 0)} if good else None
            if good:
                o['ver'] += 1
        self.store.edit(qid, go)
        self.changed()
        return {'ok': True, 'n': len(good)}

    def dismiss(self, qid):
        """不要这几条规则。那几份也不再提了"""
        q = self.store.get(qid)
        if not q:
            return {'ok': False}
        ids, log = (q.get('suggest') or {}).get('ids') or [], self.records(q['site'])

        def go(o):
            for e in ids:
                got = log.get(e)
                if got:
                    o['dealt'][e] = got.get('finalScore')
            o['suggest'] = None
        self.store.edit(qid, go)
        self.changed()
        return {'ok': True}

    def dismiss_all(self, qid, ids):
        """这几份不用归纳了：从“改过分的”里去掉"""
        q = self.store.get(qid)
        if not q:
            return {'ok': False}
        log = self.records(q['site'])

        def go(o):
            for e in ids:
                got = log.get(e) if isinstance(e, str) else None
                if got and got.get('qid') == qid:
                    o['dealt'][e] = got.get('finalScore')
        self.store.edit(qid, go, quiet=True)
        self.changed()
        return {'ok': True}

    def retry(self, qid, skip=False):
        """拿老师改过分的那几份，用新规则再批一遍，看看和老师给的一样不一样（只看，不改平台上的分）"""
        q = self.store.get(qid)
        rt = q.get('retry') if q else None
        if not rt:
            return {'ok': False}
        if skip:
            self.store.edit(qid, lambda o: o.update(retry=None))
            self.changed()
            return {'ok': True}
        log = self.records(q['site'])

        def go(job):
            import grader
            items = []
            for k, eid in enumerate(sorted(rt['ids'], key=lambda i: (log.get(i) or {}).get('n') or 0)):
                e = log.get(eid)
                pics = log.images(e) if e else []
                if not pics:
                    continue
                job.note = '第 %d 份，一共 %d 份' % (k + 1, len(rt['ids']))
                now = self.store.get(qid)
                r = grader.grade(self.conf(), self.for_grading(now), pics, self.question_images(now), stopped=lambda: job.stop)
                if job.stop:
                    return
                items.append({'id': eid, 'n': e.get('n'), 'old': e.get('aiScore'), 'new': r['score'], 'final': e.get('finalScore')})
                self.store.edit(qid, lambda o: o.update(retry={'ids': rt['ids'], 'state': 'run', 'items': list(items), 'ver': now['ver']}))
            self.store.edit(qid, lambda o: o.update(retry={'ids': rt['ids'], 'state': 'done', 'items': items, 'ver': rt['ver']}))
        self.jobs.start(qid, 'retry', '试新规则', go)
        return {'ok': True}

    def again(self, qid):
        """试过新规则、和老师给的还不一样的几份：放回“改过分的”里，再归纳一次"""
        q = self.store.get(qid)
        rt = q.get('retry') if q else None
        if not rt:
            return {'ok': False}

        def go(o):
            for x in rt['items']:
                if x.get('new') != x.get('final'):
                    o['dealt'].pop(x['id'], None)
            o['retry'] = None
        self.store.edit(qid, go)
        self.changed()
        return {'ok': True}

    def paper(self, qid, eid):
        """老师点开改过分的一份：答题图、AI 逐项给的分"""
        q = self.store.get(qid)
        e = self.records(q['site']).get(eid) if q else None
        if not e or e.get('qid') != qid:
            return {'ok': False, 'error': '找不到这一份了'}
        return {'ok': True, 'n': e.get('n'), 'ai': e.get('aiScore'), 'final': e.get('finalScore'), 'rows': e.get('rows') or [], 'text': e.get('text') or '', 'comment': e.get('comment') or '',
                'images': len(e.get('imageFiles') or []), 'review': e.get('review') or ''}

    # ---------- 面板那头 ----------
    def choice(self, q, full):
        """面板上选题用的一项"""
        bad = questions.problems(q)
        why = bad[0][1] if bad else '满分 %s 分，网页上是 %s 分' % (fmt(q['full']), fmt(full)) if full and q['full'] and q['full'] != full else ''
        return {'id': q['id'], 'label': label(q), 'exam': q['exam'], 'full': q['full'], 'kind': q['kind'], 'why': why, 'used': q['used'] or q['created'], 'last': day(q['used']), 'made': day(q['created']), 'idle': days_ago(q['used'] or q['created'])}

    def for_page(self, site, block, full):
        """网页上是题块 block、满分 full：软件里该用哪道题批。
        题块的名字每场考试都一样（“12~14”“19”），不能只认以前绑定过的：新放的、题号对得上的题优先，别拿上一场的答案批这一场"""
        qs, nums = [q for q in self.store.all('q-', site) if not q['archived']], numbers(block)
        sure = lambda q: bool(nums & numbers(q['no']))                                    # 题号对得上  # noqa: E731
        may = lambda q: sure(q) or not nums or not numbers(q['no'])                       # ……或者看不出来  # noqa: E731
        fits = lambda q: not full or not q['full'] or q['full'] == full                   # noqa: E731
        last = lambda q: q['used'] or q['created']                                        # noqa: E731
        act = next((q for q in qs if q['id'] == self.active.get(site)), None)
        if act and (block in act['bind'] if block and act['bind'] else may(act) and fits(act)):
            hit = act
        else:
            hit = max((q for q in qs if block and (block in q['bind'] or not q['bind'] and sure(q) and fits(q))), key=lambda q: (block in q['bind'] or not questions.problems(q), last(q)), default=None)
        if hit:
            newer = [q for q in qs if q['id'] != hit['id'] and not q['bind'] and sure(q) and fits(q) and q['created'] > last(hit) and not questions.problems(q)]
            hit = max(newer, key=lambda q: q['created'], default=hit)
        choices = sorted((self.choice(q, full) for q in qs), key=lambda c: (bool(c['why']), c['used']), reverse=False)
        choices = [c for c in choices if not c['why']][::-1] + [c for c in choices if c['why']]
        return {'ok': True, 'q': self.for_panel(hit, full) if hit else None, 'choices': choices[:30], 'ai': self.conf()[1] != ''}

    def for_panel(self, q, full=None):
        c = self.choice(q, full)
        rows = [{'n': i, 'part': r['part'], 'what': (r['what'] or '；'.join(r['answers']))[:80], 'full': r['score']} for i, r in enumerate(q['rows'], 1)] if q['kind'] != 'levels' \
            else [{'n': i, 'part': x['name'], 'what': '%s～%s 分' % (fmt(x['min']), fmt(x['max'])), 'full': None} for i, x in enumerate(q['levels'], 1)]
        return dict(c, rows=rows, kindName=questions.KIND_NAMES.get(q['kind'], ''), ver=q['ver'], auto_ok=q['auto_ok'], bind=q['bind'], counts=self.counts(q['id']), rules=len(q['rules']))

    def bind(self, site, qid, block, full):
        """老师在面板上选定（或者点了开始）：这个题块以后就用这道题"""
        q = self.store.get(qid)
        if not q or q['site'] != site:
            return {'ok': False, 'error': '软件里没有这道题了'}
        if block:
            for o in self.store.all('q-', site):
                if o['id'] != qid and block in o['bind']:
                    self.store.edit(o['id'], lambda x: x.update(bind=[b for b in x['bind'] if b != block]))
            if block not in q['bind']:
                self.store.edit(qid, lambda x: x.update(bind=x['bind'] + [block]))
        if self.active.get(site) != qid:
            self.active[site] = qid
            self.on_active()
        self.store.edit(qid, lambda x: x.update(used=questions.now()), quiet=True)
        self.changed()
        return {'ok': True, 'q': self.for_panel(self.store.get(qid), full)}

    def auto_ok(self, qid):
        self.store.edit(qid, lambda o: o.update(auto_ok=True))
        return {'ok': True}


def conf_of(load_settings):
    """从设置里取 (接口地址, Key, 模型)"""
    s = load_settings()
    return (*aiconf.from_settings(s), aiconf.model_from_settings(s))


def thumb(path, width):
    """缩略图（字节）：界面上的小图用，原图一张几百 KB，几十张一起放会卡"""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert('RGB')
        if im.width > width:
            im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=86)
    return buf.getvalue()
