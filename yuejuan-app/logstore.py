# -*- coding: utf-8 -*-
"""
读「阅卷记录」文件夹里四个平台的改卷日志，合成统一结构，给桌面软件的「阅卷日志」页用。

- 不依赖转发程序在不在运行：直接读各平台文件夹下的 *_log.jsonl 和原图文件。
- 平台记的字段不一样（阅小二是作文评语+全文，智学网、只有实验是各空识别，新教育是要点对错+答案），
  这里各写一个解析函数，统一成下面这样一条记录（dict），日志页一屏看一份就靠这些字段：

  id / key        这份卷子的唯一标识 / 平台
  seq             第几份（从 progress 里取，取不到就按顺序编）
  code            编号（阅小二密号 / 智学网、新教育的图片号）
  label / title   列表里那一行的两段字：「密号 20260001」「《作文题目》」；智学网、新教育是「第 106 份」「第 19 题」
  time / mode     时间 / 全自动还是半自动
  ai / final      AI 给的分 / 实际提交的分（可能为 None）；full 满分（只有阅小二存了）
  images          原卷图的绝对路径列表（文件不在就跳过）
  meta            右上角那行小字：时间 · 几张原卷图 · 第几份
  items           「AI 给分」卡片里的各项：[{name, text, ok}]，ok 为 True 绿 / False 红 / None 不上色
  sections        「评语」卡片里的内容：[(小标题, 正文)]，最后一段通常是识别出的全文
  flag            需要人工留意的提示（没有就空）
  summary/detail  老字段：一行摘要 / 全部内容的纯文本（sections 拼起来的）
"""
import collections
import json
import os
import re
import time

PLATFORMS = [
    {'key': 'xinjiaoyu', 'name': '新教育', 'folder': '新教育', 'jsonl': 'ai_grader_log.jsonl', 'unit': '份', 'images': 'ai_grader_images'},
    {'key': 'zhixue', 'name': '智学网', 'folder': '智学网', 'jsonl': 'zhixue_log.jsonl', 'unit': '份', 'images': 'zhixue_images'},
    {'key': 'haoyuejuan', 'name': '阅小二', 'folder': '阅小二', 'jsonl': 'haoyuejuan_log.jsonl', 'unit': '篇', 'images': 'haoyuejuan_images'},
    # recheck：支持回评（日志页能填"人工审核后的分数"，加入回评队列，由阅卷网页上的面板回去改）：(标记文件, 结果文件)；full_default：满分
    {'key': 'ai2k12', 'name': '只有实验', 'folder': '只有实验', 'jsonl': 'ai2k12_log.jsonl', 'unit': '份', 'images': 'ai2k12_images',
     'recheck': ('ai2k12_recheck.json', 'ai2k12_recheck_done.json'), 'full_default': 15},
]
PLATFORM_BY_KEY = {p['key']: p for p in PLATFORMS}


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _fmt(v):
    """分数：整数不带小数点"""
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return str(v)


def _seq(entry, fallback):
    m = re.search(r'\d+', str(entry.get('progress') or ''))
    return int(m.group()) if m else fallback


def _mark(ok):
    return '✓' if ok else '✗'


def _read_json(path):
    """读一个 JSON 文件（里面是字典）；没有、坏了都当成空的"""
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_merged(path):
    """同一份卷子会写多行（先识别、后填分、再回评），按 id 合并成最新的一条，保持首次出现的顺序"""
    ents = collections.OrderedDict()
    with open(path, encoding='utf-8', errors='replace') as f:   # 断电时写了半个字之类：坏的只是那一行，别的照常读
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get('id'):
                ents.setdefault(e['id'], {}).update(e)
    return list(ents.values())


def _run_line(e, models):
    """「模式 全自动 · 2026-10-22 20:16:29 · 模型 DeepSeek，用时 64 秒」这一行"""
    bits = []
    if e.get('mode'):
        bits.append('模式 ' + e['mode'])
    if e.get('time'):
        bits.append(e['time'])
    names = '、'.join(m.get('label') for m in models if m.get('label'))
    secs = [m.get('ms') for m in models if _num(m.get('ms'))]
    tail = ''
    if names:
        tail = '模型 ' + names + ('，用时 %d 秒' % round(max(secs) / 1000) if secs else '')
    line = ' · '.join(bits + ([tail] if tail else []))
    if e.get('how'):
        line += '（%s）' % e['how']
    return line


# ---------------- AI 有时把数学式子写成 LaTeX 代码（\\frac{1}{2}）：给人看的地方转成普通写法（1/2）。只改显示，日志文件里还是原样 ----------------
_MATH_WORDS = {'infty': '∞', 'pi': 'π', 'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'theta': 'θ', 'lambda': 'λ', 'mu': 'μ', 'omega': 'ω', 'phi': 'φ', 'varphi': 'φ',
               'cdot': '·', 'times': '×', 'div': '÷', 'pm': '±', 'mp': '∓', 'leq': '≤', 'le': '≤', 'leqslant': '≤', 'geq': '≥', 'ge': '≥', 'geqslant': '≥',
               'neq': '≠', 'ne': '≠', 'approx': '≈', 'in': '∈', 'notin': '∉', 'cup': '∪', 'cap': '∩', 'subset': '⊂', 'subseteq': '⊆', 'emptyset': '∅',
               'varnothing': '∅', 'forall': '∀', 'exists': '∃', 'angle': '∠', 'triangle': '△', 'perp': '⊥', 'parallel': '∥', 'circ': '°', 'degree': '°',
               'Rightarrow': '⇒', 'rightarrow': '→', 'to': '→', 'therefore': '∴', 'because': '∵', 'left': '', 'right': '', 'quad': ' ', 'qquad': ' ',
               'lbrace': '{', 'rbrace': '}', 'mid': '|', 'ldots': '…', 'cdots': '…', 'Delta': 'Δ', 'sin': 'sin', 'cos': 'cos', 'tan': 'tan', 'log': 'log', 'ln': 'ln', 'lg': 'lg'}
_SIMPLE = re.compile(r'\d+(?:\.\d+)?|[A-Za-zα-ω]|√\d+')      # 一个数、一个字母、√数：不用加括号
_TOP = re.compile(r'\d+(?:\.\d+)?(?:[A-Za-zα-ω]|√\d+)|' + _SIMPLE.pattern)      # 在分子上，3π、2√3 也不用
_GREEK = re.compile(r'\\(pi|alpha|beta|gamma|theta|lambda|mu|omega|phi|varphi)(?![A-Za-z])')
_SUP = str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹')


def plain_math(s):
    """\\frac{1}{2} -> 1/2，2\\sqrt{3} -> 2√3。没有反斜杠的原样返回；认不出来的写法留着原样，不乱猜"""
    if not isinstance(s, str) or '\\' not in s:
        return s

    def wrap(x):
        x = x.strip()
        return x if _SIMPLE.fullmatch(x) else '(%s)' % x

    def frac(m):
        a, b = m.group(1).strip(), m.group(2).strip()
        sign = '-' if a.startswith('-') and _TOP.fullmatch(a[1:]) else ''
        top = a[len(sign):].strip()
        text = sign + (top if _TOP.fullmatch(top) else wrap(top)) + '/' + wrap(b)
        before, after = m.string[:m.start()].rstrip('{')[-1:], m.string[m.end():][:1]
        if before.isdigit():                     # 带分数：-1\\frac{1}{2} 是"负一又二分之一"，不能连成 -11/2
            text = ' ' + text
        elif before.isalpha() and before.isascii() or before == ')':
            text = '(%s)' % text
        elif after.isalnum() and after.isascii() or after in ('(', '\\', '√', 'π'):
            text = '(%s)' % text                 # \\frac{1}{2}x -> (1/2)x
        return text
    s = re.sub(r'\\(?:text|mathrm|mathbf|mathbb|operatorname)\{([^{}]*)\}', r'\1', s)
    s = _GREEK.sub(lambda m: _MATH_WORDS[m.group(1)], re.sub(r'\\(?:left|right)(?![A-Za-z])', '', s))      # 先把 π 这些和 left、right 收拾掉，后面判断要不要加括号才准
    for _ in range(8):                           # 从最里面一层开始往外
        t = re.sub(r'\\sqrt\{([^{}]*)\}', lambda m: '√' + (m.group(1).strip() if re.fullmatch(r'\d+|[A-Za-zπ]', m.group(1).strip()) else '(%s)' % m.group(1).strip()), s)
        t = re.sub(r'\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}', frac, t)
        if t == s:
            break
        s = t
    s = re.sub(r'\^\{(\d)\}|\^(\d)(?!\d)', lambda m: (m.group(1) or m.group(2)).translate(_SUP), s)
    s = re.sub(r'\\([A-Za-z]+)', lambda m: _MATH_WORDS.get(m.group(1), m.group(0)), s)
    s = re.sub(r'\\[,;:! ]', ' ', s).replace('\\{', '{').replace('\\}', '}')
    return s.replace('$', '') if '$' in s else s


def _result(summary, sections, title='', items=None, flag=''):
    detail = '\n\n'.join('%s\n%s' % (h, b) if h else b for h, b in sections if b)
    return {'summary': summary, 'sections': [(h, b) for h, b in sections if b], 'detail': detail,
            'title': title, 'items': items or [], 'flag': flag}


# ---------------- 各平台：原始日志条目 -> 日志页要显示的内容 ----------------
def _xinjiaoyu(e):
    pts = e.get('points') or {}
    text = (e.get('text') or '').strip()
    points_line = '　'.join('%s %s' % (k, _mark(v)) for k, v in pts.items())
    ai, final = _num(e.get('aiScore')), _num(e.get('finalScore'))
    score = ''
    if ai is not None:
        score = 'AI %s 分' % _fmt(ai) + ('　→　实际提交 %s 分' % _fmt(final) if final is not None else '')
    flags = []
    if e.get('mixed'):
        flags.append('结论有同有异，建议人工确认')
    if e.get('unclear'):
        flags.append('字迹潦草或图片不清，建议人工确认')
    if e.get('note'):
        flags.append(e['note'])
    sections = [
        ('AI 评分', score),
        ('AI 识别的作答', text),
        ('判分说明', (e.get('reason') or '').strip()),
        ('需要留意', '\n'.join(flags)),
        ('运行信息', _run_line(e, [])),
    ]
    items = [{'name': k, 'text': '', 'ok': bool(v)} for k, v in pts.items()]
    q = e.get('question')
    return _result(text or points_line or (e.get('note') or ''), sections, '第 %s 题' % q if q else '', items,
                   '；'.join(f for f in flags[:2]))


def _zhixue(e):
    model = (e.get('models') or [{}])[0]
    blanks = model.get('blanks') or []
    final = {b.get('no'): b for b in (e.get('final') or [])}
    parts, lines, items = [], [], []
    for b in blanks:
        no, read = b.get('no', ''), plain_math((b.get('read') or '').strip())
        ok = final.get(no, b).get('correct')
        parts.append('%s %s%s' % (no, read or '—', _mark(ok)))
        row = '%s　识别：%s　%s' % (no, read or '（空）', _mark(ok))
        if b.get('crossed'):
            row += '　划掉：' + plain_math(b['crossed'])
        if b.get('note'):
            row += '　' + plain_math(b['note'])
        lines.append(row)
        short = read if len(read) <= 14 else read[:13] + '…'
        items.append({'name': no, 'text': short or '空', 'ok': bool(ok)})
    ai, fin = _num(e.get('aiScore')), _num(e.get('finalScore'))
    score = ''
    if ai is not None:
        score = 'AI %s 分' % _fmt(ai) + ('　→　实际提交 %s 分' % _fmt(fin) if fin is not None else '')
    flag = ('需人工复核：' + plain_math(e['review'])) if e.get('review') else ('字迹不清，建议人工确认' if e.get('unclear') else '')
    sections = [
        ('AI 评分', score),
        ('AI 识别结果', '\n'.join(lines)),
        ('判定方式', e.get('how') or ''),
        ('AI 说明', plain_math((model.get('reason') or '').strip())),
        ('需要留意', flag),
        ('运行信息', _run_line(e, e.get('models') or [])),
    ]
    blk = e.get('block')
    return _result('　'.join(parts) or (e.get('note') or ''), sections, '第 %s 题' % blk if blk else '', items, flag)


def _haoyuejuan(e):
    model = (e.get('models') or [{}])[0]
    ai, final = _num(e.get('aiScore')), _num(e.get('finalScore'))
    score_line = ''
    if ai is not None:
        lv = '（%s%s）' % (model['level'], '，基准分 %s' % _fmt(model['base']) if _num(model.get('base')) is not None else '') \
            if model.get('level') else ''
        score_line = 'AI %s 分%s' % (_fmt(ai), lv)
        if final is not None:
            score_line += '　→　实际提交 %s 分' % _fmt(final)
    rr = e.get('rereview')
    if isinstance(rr, dict) and rr:
        score_line += '\n已按审阅站复核分回评：%s → %s 分（%s）' % (_fmt(rr.get('from')), _fmt(rr.get('to')), rr.get('at') or '')

    bits = []
    if _num(model.get('words')) is not None:
        bits.append('写到约 %s 字（按%s）' % (_fmt(model['words']), '格子数' if model.get('wordsBy') == '格子' else 'AI 抄写'))
    if _num(model.get('textWords')) is not None:
        bits.append('AI 抄出 %s 字' % _fmt(model['textWords']))
    line2 = []
    if model.get('genre'):
        line2.append('文体：' + model['genre'])
    if model.get('handwriting'):
        line2.append('字迹：' + model['handwriting'])
    if model.get('erasures'):
        line2.append('涂改：' + model['erasures'])
    words = '　'.join(bits) + ('\n' if bits and line2 else '') + '　'.join(line2)

    items = []
    for p in model.get('parts') or []:
        items.append({'name': p.get('name', ''), 'text': '%s 分' % _fmt(p.get('score')), 'ok': None})
    ded, ded_lines = collections.OrderedDict(), []
    for d in model.get('deduct') or []:
        if isinstance(d, dict):
            ded[d.get('item') or '扣分'] = ded.get(d.get('item') or '扣分', 0) + (_num(d.get('points')) or 0)
            ded_lines.append('%s −%s：%s' % (d.get('item') or '扣分', _fmt(d.get('points') or 0), d.get('note') or ''))
    for k, v in ded.items():
        items.append({'name': k, 'text': '−%s 分' % _fmt(v), 'ok': False})

    notes = []
    for x in (e.get('review'), model.get('abnormal'), e.get('note')):
        if x and x not in notes:
            notes.append(x)
    for x in (e.get('flags') or []) + (model.get('flags') or []):
        if x and x not in notes:
            notes.append(x)
    part_notes = '\n'.join('%s %s 分：%s' % (p.get('name', ''), _fmt(p.get('score')), p.get('note') or '') for p in model.get('parts') or [])
    typos = model.get('typos') or []
    text = (model.get('text') or '').strip()
    sections = [
        ('AI 评分', score_line),
        ('AI 评语', (model.get('comment') or '').strip()),
        ('各部分', part_notes),
        ('字数与文体', words),
        ('错别字', '、'.join(t if isinstance(t, str) else str(t) for t in typos)),
        ('扣分明细', '\n'.join(ded_lines)),
        ('需要留意', '\n'.join(notes)),
        ('运行信息', _run_line(e, e.get('models') or [])),
        ('AI 抄录的全文（看它有没有读错）', text),
    ]
    summary = (model.get('comment') or '').strip() or (model.get('level') or '') or text[:40]
    flag = '需人工复核：' + e['review'] if e.get('review') else ('；'.join(notes[:1]) if notes else '')
    if isinstance(rr, dict) and rr:
        flag = (flag + '；' if flag else '') + '已按复核分回评'
    t = (model.get('title') or '').strip()
    return _result(summary, sections, '《%s》' % t if t else '', items, flag)


def _ai2k12(e):
    """只有实验：每空识别的记法和智学网一样，只是这道题在页面上叫「三-12」，给人看的名字（blockLabel）是「12~14」"""
    r = _zhixue(e)
    label = e.get('blockLabel') or e.get('block')
    r['title'] = '第 %s 题' % label if label else ''
    return r


def _v3(e):
    """3.0 起的记录：四个网站、各种题都是一个样子"""
    q = e.get('q') if isinstance(e.get('q'), dict) else {}
    kind, rows = q.get('kind'), [r for r in e.get('rows') or [] if isinstance(r, dict)]
    ai, final = _num(e.get('aiScore')), _num(e.get('finalScore'))
    items, lines, pts = [], [], []
    one = lambda t: (lambda a: a[0] + ('……' if len(a) > 1 else ''))([x for x in plain_math(str(t or '')).strip().split('\n') if x.strip()] or [''])      # noqa: E731
    for i, r in enumerate(rows, 1):
        got, full = _num(r.get('got')), _num(r.get('full'))
        name = r.get('part') or ('第 %d 点' % i if kind != 'levels' else '')
        pts.append({'n': name, 'what': '' if kind in ('levels', 'blanks') else one(r.get('what')), 'read': plain_math(str(r.get('read') or '').strip()), 'got': got, 'full': full,
                    'why': plain_math(str(r.get('why') or '').strip()), 'blank': kind == 'blanks'})
        if kind == 'levels':
            lines.append('%s：%s' % (name, r.get('why') or ''))
            continue
        if kind == 'blanks':
            read = (r.get('read') or '').strip()
            read = plain_math(read)
            items.append({'name': name, 'text': (read if len(read) <= 14 else read[:13] + '…') or '空', 'ok': None if got is None else got > 0})
            lines.append('%s　写的是：%s　%s%s' % (name, read or '（空）', '？' if got is None else _mark(got > 0), '　' + r['why'] if r.get('why') else ''))
        else:
            items.append({'name': name, 'text': '%s / %s 分' % ('？' if got is None else _fmt(got), _fmt(full or 0)), 'ok': None if got is None or full is None or 0 < got < full else got >= full})
            lines.append('%s（%s）%s / %s 分%s%s' % (name, r.get('what') or '', '？' if got is None else _fmt(got), _fmt(full or 0), '　写的是：' + r['read'] if r.get('read') else '',
                                                 '\n　' + r['why'] if r.get('why') else ''))
    es = e.get('essay') if isinstance(e.get('essay'), dict) else {}
    if kind == 'levels' and e.get('level'):
        items.append({'name': '档次', 'text': str(e['level']), 'ok': None})
        if _num(e.get('base')) is not None:
            items.append({'name': '基准分', 'text': '%s 分' % _fmt(e['base']), 'ok': None})
        for a in e.get('adjust') or []:
            p = _num(a.get('points')) or 0
            items.append({'name': a.get('item') or '', 'text': ('+%s 分' if p > 0 else '−%s 分') % _fmt(abs(p)), 'ok': p > 0})
            pts.append({'n': a.get('item') or '', 'why': str(a.get('note') or ''), 'add': p})
    words = []
    if es.get('words') is not None:
        words.append('写到约 %s 字（按%s）' % (_fmt(es['words']), '格子数' if es.get('words_by') == '格子' else ' AI 抄写'))
    words += [t for t in ('文体：' + es['genre'] if es.get('genre') else '', '字迹：' + es['handwriting'] if es.get('handwriting') else '', '涂改：' + es['erasures'] if es.get('erasures') else '',
                          '没写完' if es.get('finished') is False else '') if t]
    score = '' if ai is None else 'AI %s 分' % _fmt(ai) + ('　→　实际提交 %s 分' % _fmt(final) if final is not None else '')
    rc = e.get('recheck') if isinstance(e.get('recheck'), dict) else None
    if rc:
        score += '\n回评改过：%s → %s 分' % (_fmt(rc.get('from')), _fmt(rc.get('to')))
    adjust = '\n'.join('%s %s%s：%s' % (a.get('item'), '+' if (_num(a.get('points')) or 0) > 0 else '−', _fmt(abs(_num(a.get('points')) or 0)), a.get('note') or '') for a in e.get('adjust') or [])
    sections = [
        ('AI 评分', score), ('AI 评语', plain_math((e.get('comment') or '').strip())), ('需要留意', '\n'.join([e['review']] if e.get('review') else [])),
        ('逐项给分' if kind != 'levels' else '各方面', plain_math('\n'.join(lines))), ('加减分', adjust), ('字数与书写', '　'.join(words) if es.get('words') is None else '\n'.join(x for x in (words[0], '　'.join(words[1:])) if x)), ('错别字', '、'.join(es.get('typos') or [])),
        ('说明', '\n'.join(list(e.get('flags') or []) + ([e['note']] if e.get('note') else []))),
        ('运行信息', ' · '.join(x for x in ('模式 ' + e['mode'] if e.get('mode') else '', e.get('time') or '', ('模型 %s，用时 %d 秒' % (e['model'], round((e.get('ms') or 0) / 1000))) if e.get('model') else '') if x)),
        ('AI 抄下来的作答（看它有没有读错）', plain_math((e.get('text') or '').strip())),
    ]
    title = '《%s》' % es['title'] if es.get('title') else q.get('label') or ''
    res = _result((e.get('comment') or '').strip() or '　'.join('%s %s' % (x['name'], x['text']) for x in items), sections, title, items, e.get('review') or '')
    return dict(res, pts=pts, level=' · '.join(x for x in (str(e['level']), '基准 %s 分' % _fmt(e['base']) if _num(e.get('base')) is not None else '') if x) if kind == 'levels' and e.get('level') else '')


_PARSERS = {'xinjiaoyu': _xinjiaoyu, 'zhixue': _zhixue, 'haoyuejuan': _haoyuejuan, 'ai2k12': _ai2k12}


def _images(entry, folder_dir):
    out = []
    for rel in entry.get('imageFiles') or []:
        p = os.path.join(folder_dir, *str(rel).split('/'))
        if os.path.exists(p):
            out.append(p)
    return out


class LogStore:
    def __init__(self, data_root):
        self.data_root = data_root

    def folder_dir(self, key):
        return os.path.join(self.data_root, PLATFORM_BY_KEY[key]['folder'])

    def jsonl_path(self, key):
        return os.path.join(self.folder_dir(key), PLATFORM_BY_KEY[key]['jsonl'])

    def images_dir(self, key):
        return os.path.join(self.folder_dir(key), PLATFORM_BY_KEY[key]['images'])

    def viewed_path(self, key):
        """「看过了」的记录放这里（日志页左边列表的蓝点就靠它）"""
        return os.path.join(self.folder_dir(key), '已查看.json')

    def signature(self, key):
        """日志文件的（修改时间，大小）：转发程序每记一份就会往里追加，这个变了才需要重新读；文件不存在返回 None"""
        try:
            st = os.stat(self.jsonl_path(key))
        except OSError:
            return None
        extra = []
        for path in self.recheck_paths(key) or ():   # 回评的标记 / 结果变了，日志页也要重新读
            try:
                s2 = os.stat(path)
                extra.append((s2.st_mtime_ns, s2.st_size))
            except OSError:
                extra.append(None)
        return (st.st_mtime_ns, st.st_size) + tuple(extra)

    # ---------- 回评：人工审核后的分数 ----------
    def supports_recheck(self, key):
        return bool(PLATFORM_BY_KEY[key].get('recheck'))

    def recheck_paths(self, key):
        """(标记文件, 结果文件)：标记只有软件写（你填的分数），结果只有转发程序写（回评做完没有）；不支持回评的网站是 None"""
        files = PLATFORM_BY_KEY[key].get('recheck')
        if not files:
            return None
        return tuple(os.path.join(self.folder_dir(key), f) for f in files)

    def recheck_state(self, key):
        """{记录 id: {mark: 审核后的分数, at: 标记时间, state: queued 在队列里 / done 回评好了 / failed 失败了, note, doneAt}}"""
        paths = self.recheck_paths(key)
        if not paths:
            return {}
        marks, done = _read_json(paths[0]), _read_json(paths[1])
        out = {}
        for eid, m in marks.items():
            if not isinstance(m, dict) or not isinstance(m.get('score'), (int, float)) or isinstance(m.get('score'), bool):
                continue
            d = done.get(eid) if isinstance(done.get(eid), dict) else None
            state, note, done_at = 'queued', '', ''
            if d and d.get('markAt') == m.get('at'):   # 结果是针对这一次标记的才算（改了分数再标记，就又回到队列里）
                state = 'done' if d.get('state') == 'done' else 'failed'
                note, done_at = str(d.get('note') or ''), str(d.get('doneAt') or '')
            out[eid] = {'mark': m['score'], 'at': m.get('at'), 'state': state, 'note': note, 'doneAt': done_at}
        return out

    def set_recheck(self, key, entry_id, score):
        """标上"这份审核后应该是 score 分"，加入回评队列"""
        path = self.recheck_paths(key)[0]
        marks = _read_json(path)
        marks[entry_id] = {'score': score, 'at': int(time.time() * 1000)}
        self._write_json(path, marks)

    def clear_recheck(self, key, entry_id):
        path = self.recheck_paths(key)[0]
        marks = _read_json(path)
        if marks.pop(entry_id, None) is not None:
            self._write_json(path, marks)

    @staticmethod
    def _write_json(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(path + '.tmp', path)

    def summary(self):
        """每个平台有多少条；没有日志文件的平台算 0"""
        out = []
        for p in PLATFORMS:
            n = 0
            path = self.jsonl_path(p['key'])
            if os.path.exists(path):
                try:
                    n = len(_load_merged(path))
                except OSError:
                    n = 0
            out.append({**p, 'count': n})
        return out

    def records(self, key, limit=None):
        """某平台的记录，最新的在前。limit 只取最近多少条"""
        path = self.jsonl_path(key)
        if not os.path.exists(path):
            return []
        folder_dir = self.folder_dir(key)
        parse = _PARSERS[key]
        rows = _load_merged(path)
        rechecks = self.recheck_state(key)
        full_default = PLATFORM_BY_KEY[key].get('full_default')
        out = []
        for i, e in enumerate(rows, 1):
            new = e.get('v') == 3
            try:
                r = _v3(e) if new else parse(e)
            except Exception:   # 这一条的格式不对：只影响它自己
                r = _result('', [('', '这一条记录的格式不对，读不出来')])
            seq = e['n'] if new and isinstance(e.get('n'), int) else _seq(e, i)
            images = _images(e, folder_dir)
            code = str(e.get('code') or e.get('secret') or e.get('imageId') or e.get('paper') or e.get('id') or '—')
            q = e.get('q') if new and isinstance(e.get('q'), dict) else {}
            old_title = '作文' if key == 'haoyuejuan' else r['title'] or '没有题号的'
            group, name = (e.get('qid') or '', '%s%s' % (q.get('exam') + ' · ' if q.get('exam') else '', q.get('label') or '')) if new else ('old:' + old_title, old_title + '（3.0 以前批的）')
            t = e.get('time') or ''
            out.append({
                'key': key, 'id': e.get('id'), 'seq': seq, 'code': code,
                'group': group, 'group_name': name, 'progress': e.get('progress') or '',
                'label': ('密号 ' + code) if key == 'haoyuejuan' else '第 %s 份' % seq,
                'title': r['title'], 'time': t, 'mode': e.get('mode') or '',
                'ai': _num(e.get('aiScore')), 'final': _num(e.get('finalScore')), 'full': _num(e.get('full')) or full_default,
                'recheck': rechecks.get(e.get('id')), 'images': images,
                'meta': ' · '.join(x for x in (t[:16], ('%d 张原卷图' % len(images)) if images else '没有原卷图', '第 %s %s' % (seq, PLATFORM_BY_KEY[key]['unit'])) if x),
                'items': r['items'], 'sections': r['sections'], 'flag': r['flag'], 'pts': r.get('pts') or [], 'level': r.get('level') or '',
                'summary': ' '.join((r['summary'] or '').split()), 'detail': r['detail'].strip(),
            })
        out.reverse()
        return out[:limit] if limit else out
