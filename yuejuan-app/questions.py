# -*- coding: utf-8 -*-
r"""
老师自己放的题：题目、答案、给分表、后来补充的规则，连同题目和答案的原图，都存在 阅卷记录\题目\ 下面，一道题一个文件夹。

  q-…\题目.json   一道题
  d-…\草稿.json   放进来、还没选要改哪道的一份（一张试卷里常有好几道题，AI 认出来以后老师再挑）

一道题怎么批（kind）由 AI 判断，老师不用管，想换也能换：
  points   按给分点：rows 一行一个给分点，做到了给 score 分（partial 的可以给一部分）；写了 answers 的，AI 只抄结果、由程序核对
  blanks   填空：rows 一行一个空，answers 是认可的写法（every：几个值都要写出来才对）
  levels   按等级：levels 一行一档（作文、开放论述），字数、错别字这些加减分写在 essay 里由程序算
"""
import copy
import json
import os
import random
import re
import shutil
import threading
import time

KINDS = ('points', 'blanks', 'levels')
KIND_NAMES = {'points': '按给分点批', 'blanks': '填空，按答案对错', 'levels': '按等级评分'}
Q_FILE, D_FILE = '题目.json', '草稿.json'


def now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def new_id(prefix):
    return '%s-%s-%04x' % (prefix, time.strftime('%Y%m%d-%H%M%S'), random.randrange(1 << 16))


# ---------------- 清理：界面、AI、文件里来的东西都先过一遍 ----------------
def text(v, limit=2000):
    return re.sub(r'\r\n?', '\n', str(v if v is not None else '')).strip()[:limit]


def number(v, lo=0.0, hi=1000.0):
    """分数：整数、半分；写得不对返回 None"""
    if isinstance(v, bool):
        return None
    try:
        f = float(str(v).replace('分', '').strip())
    except (TypeError, ValueError):
        return None
    if f != f or not lo <= f <= hi:
        return None
    f = round(f * 100) / 100
    return int(f) if f == int(f) else f


def _rid(v, used):
    s = re.sub('[^0-9a-z]', '', str(v or ''))[:8]
    while not s or s in used:
        s = '%06x' % random.randrange(1 << 24)
    used.add(s)
    return s


def clean_rows(rows):
    """给分表的行"""
    out, used = [], set()
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        a = r.get('answers')
        a = a if isinstance(a, list) else [a] if a else []
        out.append({'id': _rid(r.get('id'), used), 'part': text(r.get('part'), 30), 'what': text(r.get('what'), 1500), 'note': text(r.get('note'), 1500),
                    'score': number(r.get('score')) or 0, 'partial': bool(r.get('partial')), 'answers': [text(x, 200) for x in a if text(x, 200)][:12],
                    'every': bool(r.get('every')), 'hint': text(r.get('hint'), 300), 'unsure': text(r.get('unsure'), 200), 'fresh': bool(r.get('fresh'))})
    return out[:60]


def clean_levels(levels):
    out, used = [], set()
    for r in levels if isinstance(levels, list) else []:
        if not isinstance(r, dict):
            continue
        lo, hi = number(r.get('min')), number(r.get('max'))
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
        out.append({'id': _rid(r.get('id'), used), 'name': text(r.get('name'), 30), 'min': lo if lo is not None else 0, 'max': hi if hi is not None else 0,
                    'what': text(r.get('what'), 2000), 'unsure': text(r.get('unsure'), 200), 'fresh': bool(r.get('fresh'))})
    return out[:20]


def clean_essay(e):
    """作文的加减分（程序算的）。没写的就是不管这一项"""
    e = e if isinstance(e, dict) else {}
    out = {}
    w = e.get('words') if isinstance(e.get('words'), dict) else None
    if w and number(w.get('full'), 1, 5000):
        d = {'full': number(w['full'], 1, 5000), 'per': number(w.get('per'), 1, 1000) or 50, 'minus': number(w.get('minus'), 0, 20)}
        d['minus'] = 1 if d['minus'] is None else d['minus']
        if number(w.get('cap')) is not None:
            d['cap'] = number(w['cap'])                    # 不够字数的最高几分
        if number(w.get('normal'), 1, 5000) and isinstance(w.get('short'), list):
            d['normal'] = number(w['normal'], 1, 5000)     # 不到这么多字的，按 short 的分数段：[从多少字起, 最低分, 最高分]
            d['short'] = [[number(x[0], 0, 5000) or 0, number(x[1]) or 0, number(x[2]) or 0] for x in w['short'] if isinstance(x, (list, tuple)) and len(x) == 3][:6]
        out['words'] = d
    for k in ('typo', 'punct'):
        t = e.get(k) if isinstance(e.get(k), dict) else None
        if t and number(t.get('max')):
            out[k] = {'each': number(t.get('each')) or 1, 'max': number(t['max'])}
    for k in ('title', 'unfinished', 'floor'):
        if number(e.get(k)) is not None:
            out[k] = number(e[k])                          # 没标题扣几分 / 没写完最高几分 / 符合题意的小扣分不扣到几分以下
    n = e.get('neat') if isinstance(e.get('neat'), dict) else None
    if n:
        out['neat'] = {k: number(n.get(k), -20, 20) or 0 for k in ('good', 'bad', 'mess')}
    if isinstance(e.get('parts'), list):
        out['parts'] = [text(x, 20) for x in e['parts'] if text(x, 20)][:8]
    if e.get('genre'):
        out['genre'] = text(e['genre'], 20)
    if e.get('grid'):
        out['grid'] = True                                 # 按答题卡的格子数写到了多少字
    return out


def clean_pages(pages):
    out = []
    for p in pages if isinstance(pages, list) else []:
        if isinstance(p, dict) and re.fullmatch(r'[\w.-]+', str(p.get('f') or '')):
            out.append({k: v for k, v in p.items() if k in ('f', 'w', 'h', 'src', 'rect', 'name')})
    return out


# ---------------- 这道题准备好了没有 ----------------
def total(q):
    """给分表的合计：按等级的是最高一档的上限"""
    if q.get('kind') == 'levels':
        return max([x['max'] for x in q.get('levels') or []] or [0])
    t = round(sum(r['score'] for r in q.get('rows') or []), 2)
    return int(t) if t == int(t) else t


def fmt(v):
    if v is None:
        return '—'
    return str(int(v)) if float(v) == int(v) else ('%g' % round(v, 2))


def has_rules(q):
    return bool(q.get('levels')) if q.get('kind') == 'levels' else bool(q.get('rows'))


def problems(q):
    """还差什么才能开始批：[(在哪一步, 给老师看的话)]。空的就是可以开始"""
    out = []
    if not (q.get('text') or q.get('pages')):
        out.append(('text', '题目还没放'))
    if not number(q.get('full'), 0.5):
        out.append(('full', '满分还没填'))
    if not has_rules(q):
        out.append(('rows', '给分表还没有'))
        return out
    if q['kind'] == 'levels':
        bad = [x['name'] or '没写名字的' for x in q['levels'] if x['max'] <= 0 and x['min'] <= 0 and len(q['levels']) > 1 and x is not q['levels'][-1]]
        if bad:
            out.append(('rows', '“%s”还没写分数段' % bad[0]))
    else:
        empty = [i + 1 for i, r in enumerate(q['rows']) if not (r['answers'] if q['kind'] == 'blanks' else (r['what'] or r['answers']))]
        if empty:
            out.append(('rows', '第 %d 行还没写%s' % (empty[0], '标准答案' if q['kind'] == 'blanks' else '给分点')))
        zero = [i + 1 for i, r in enumerate(q['rows']) if not r['score']]
        if zero:
            out.append(('rows', '第 %d 行还没写分值' % zero[0]))
    t, full = total(q), number(q.get('full'), 0.5)
    if full and t and t != full:
        out.append(('sum', '合计 %s 分，和满分 %s 分对不上' % (fmt(t), fmt(full))))
    return out


def label(q):
    """这道题怎么称呼：17 题 / 12～14 题 / 作文"""
    no = text(q.get('no'), 20)
    if not no:
        return '没写题号'
    return no + ' 题' if re.search(r'\d$', no) or re.fullmatch('[一二三四五六七八九十]+', no) else no


def blank(site):
    return {'id': new_id('q'), 'v': 1, 'site': site, 'exam': '', 'no': '', 'type': '', 'full': None, 'kind': '', 'text': '', 'figure': False, 'pages': [], 'draft': '',
            'answer': {'text': '', 'pages': [], 'by': ''}, 'rows': [], 'levels': [], 'essay': {}, 'extra': '', 'rules': [], 'round': '', 'notes': {}, 'told': '',
            'bind': [], 'auto_ok': False, 'ver': 1, 'dealt': {}, 'suggest': None, 'retry': None, 'archived': False, 'created': now(), 'updated': now(), 'used': ''}


# 老师在界面上能改的：字段 -> 怎么清理
EDITABLE = {
    'exam': lambda v: text(v, 60), 'no': lambda v: text(v, 20), 'type': lambda v: text(v, 20), 'full': lambda v: number(v, 0.5), 'text': lambda v: text(v, 20000),
    'kind': lambda v: v if v in KINDS else 'points', 'rows': clean_rows, 'levels': clean_levels, 'essay': clean_essay, 'extra': lambda v: text(v, 6000),
    'round': lambda v: v if v in ('floor', 'round', 'half') else '', 'archived': bool, 'told': lambda v: text(v, 500),
    'rules': lambda v: [{'id': text(r.get('id'), 12) or '%06x' % random.randrange(1 << 24), 'text': text(r.get('text'), 600), 'at': text(r.get('at'), 20) or now(), 'n': int(r.get('n') or 0)}
                        for r in (v if isinstance(v, list) else []) if isinstance(r, dict) and text(r.get('text'), 600)][:60],
}
# 改了这些，批改的标准就变了：版本加一（日志里记着每份是按哪一版批的）
MATTERS = ('full', 'text', 'kind', 'rows', 'levels', 'essay', 'extra', 'round', 'rules')


class Store:
    def __init__(self, data_root):
        self.root = os.path.join(data_root, '题目')
        self.lock = threading.RLock()
        self._all = None
        self.rev = 0              # 改一次加一：界面靠它知道要不要重新取

    # ---------- 存取 ----------
    def _file(self, oid):
        return os.path.join(self.root, oid, Q_FILE if oid.startswith('q-') else D_FILE)

    def _load(self):
        if self._all is None:
            self._all = {}
            try:
                names = sorted(os.listdir(self.root))
            except OSError:
                names = []
            for name in names:
                if not re.fullmatch(r'[qd]-[\w-]+', name):
                    continue
                try:
                    with open(self._file(name), encoding='utf-8') as f:
                        o = json.load(f)
                except (OSError, ValueError):
                    continue
                if isinstance(o, dict):
                    o['id'] = name
                    self._all[name] = self._mend(o)
        return self._all

    @staticmethod
    def _mend(o):
        """老文件、手改过的文件：少了的补上，不对的清掉"""
        if o['id'].startswith('d-'):
            for k, v in (('site', ''), ('pages', []), ('text', ''), ('found', []), ('state', 'new'), ('error', ''), ('note', ''), ('exam', '')):
                o.setdefault(k, v)
            o['pages'] = clean_pages(o['pages'])
            return o
        base = blank(o.get('site') or '')
        base.update(o)
        for k, fn in EDITABLE.items():
            base[k] = fn(base.get(k))
        if not o.get('kind'):
            base['kind'] = ''
        base['pages'] = clean_pages(base.get('pages'))
        a = base['answer'] if isinstance(base.get('answer'), dict) else {}
        base['answer'] = {'text': text(a.get('text'), 20000), 'pages': clean_pages(a.get('pages')), 'by': text(a.get('by'), 10)}
        for k in ('notes', 'dealt'):
            base[k] = base[k] if isinstance(base.get(k), dict) else {}
        base['bind'] = [text(x, 60) for x in base['bind'] if text(x, 60)] if isinstance(base.get('bind'), list) else []
        base['ver'] = base['ver'] if isinstance(base.get('ver'), int) else 1
        return base

    def _save(self, o):
        path = self._file(o['id'])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(o, f, ensure_ascii=False, indent=1)
        for n in range(6):           # 杀毒软件、同步盘偶尔会占着文件一小会儿
            try:
                os.replace(path + '.tmp', path)
                break
            except OSError:
                if n == 5:
                    raise
                time.sleep(0.03 * (n + 1))
        self.rev += 1

    def get(self, oid):
        with self.lock:
            o = self._load().get(oid)
            return copy.deepcopy(o) if o else None

    def all(self, prefix='q-', site=None):
        with self.lock:
            return [copy.deepcopy(o) for k, o in self._load().items() if k.startswith(prefix) and (site is None or o.get('site') == site)]

    def put(self, o):
        with self.lock:
            self._save(o)
            self._load()[o['id']] = copy.deepcopy(o)
            return copy.deepcopy(o)

    def edit(self, oid, fn, quiet=False):
        """读出来交给 fn 改，改完存回去（整个过程不让别的线程插进来）。fn 返回 False 就不存。没有这一个返回 None。
        rev 是内容的版本，界面靠它知道要不要重画；quiet：改的是界面自己知道的、不影响内容的（老师写的备注），rev 不变"""
        with self.lock:
            o = self.get(oid)
            if not o:
                return None
            if fn(o) is False:
                return o
            o['updated'] = now()
            if not quiet:
                o['rev'] = (o.get('rev') or 0) + 1
            return self.put(o)

    def patch(self, oid, d):
        """界面改了几个字段"""
        def go(q):
            changed = False
            for k, v in d.items():
                if k not in EDITABLE:
                    continue
                v = EDITABLE[k](v)
                if q.get(k) != v:
                    changed = changed or k in MATTERS
                    q[k] = v
            if changed:
                q['ver'] += 1
        return self.edit(oid, go)

    def remove(self, oid):
        with self.lock:
            self._load().pop(oid, None)
            shutil.rmtree(os.path.join(self.root, oid), ignore_errors=True)
            self.rev += 1

    # ---------- 图 ----------
    def add_image(self, oid, im, prefix='p', quality=90):
        """存一张图，返回 {'f': 文件名, 'w', 'h'}"""
        folder = os.path.join(self.root, oid)
        os.makedirs(folder, exist_ok=True)
        with self.lock:
            f = ''
            while not f or os.path.exists(os.path.join(folder, f)):      # 名字不重复用：界面会把图存一阵子，同名换了内容它看不出来
                f = '%s-%06x.jpg' % (prefix, random.randrange(1 << 24))
            im.convert('RGB').save(os.path.join(folder, f), 'JPEG', quality=quality)
        return {'f': f, 'w': im.width, 'h': im.height}

    def path(self, oid, f):
        """图的路径；名字不对、文件不在返回 None"""
        if not re.fullmatch(r'[qd]-[\w-]+', str(oid or '')) or not re.fullmatch(r'[\w-]+\.(jpg|png)', str(f or '')):
            return None
        p = os.path.join(self.root, oid, f)
        return p if os.path.isfile(p) else None

    def drop_images(self, oid, pages):
        for p in pages or []:
            path = self.path(oid, p.get('f'))
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
