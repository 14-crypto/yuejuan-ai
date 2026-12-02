# -*- coding: utf-8 -*-
r"""
填空题、最终结果的判分：AI 只照抄学生写的（看不到答案），对不对由这里按标准答案判。

  judge(answers, read, every=False)        判一个空 -> (True / False / None, 说明)
  judge_result(answers, read, every=False) 判解答题的最终结果：AI 抄来的常常是一整句话（“……存在点 M，BM=1”）
    answers  认可的写法，有几种写几种：['-1/2', '-0.5']
    every    几个答案要都写出来才对（比如“-1 或 -1/2”两个值都要有），顺序不管
    None     程序定不下来：写法特殊、没化简、不是数学式子……交给 AI 看意思，或者交给老师

判“对”和判“错”都要有把握，没把握的一律是 None。认得的写法：
  数        整数、小数、分数、根号、π、角度、乘方、四则运算。值一样、写法也一样（或者写成小数）才算对；值一样、没化简的不定
  范围      区间、集合 {x|a≤x≤b}、单边的 {x|x>a}、并集
  别的      字词、句子、式子、化学式：和标准答案写得一模一样才算对，其余不定
"""
import math
import re
import unicodedata

VAR = 'a-zα-ορ-ω'      # 变量名（希腊字母里去掉 π）
_OPEN, _CLOSE = '([{', ')]}'
_SUP = dict(zip('⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ', '0123456789+-n'))
_HAN = '一-鿿'
LEAD = '(?:答案?|解|结果|结论|原式|所求|故|所以|因此|即)'
NO_VALUE = re.compile('不存在.{0,6}|无解|无|没有|略|不会')      # 答案是数、范围的题，写这些就是错
NOTHING = re.compile('[（(]?(没写|没有写|未写|没答|未答|空白|未作答|没有作答|没作答|无作答)[)）]?')


# ---------------- 整理写法 ----------------
def norm_math(s):
    """把抄下来的内容整理成统一写法：全角转半角，各种负号、π、根号、度数统一，LaTeX 转普通写法，去掉空格和句末标点"""
    t = str(s or '')
    t = re.sub(r'\f(?=rac)', r'\\f', t)      # JSON 里的 \frac 会被解析成换页符 + rac
    t = re.sub(r'\\left|\\right|\\displaystyle|\$', '', t)
    for _ in range(4):                        # 分数套分数：从里往外
        n = re.sub(r'\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}', r'(\1)/(\2)', t)
        n = re.sub(r'\\sqrt\s*\{([^{}]*)\}', r'√(\1)', n)
        if n == t:
            break
        t = n
    t = re.sub(r'\\sqrt\s*', '√', t)
    for pat, rep in ((r'\\pi', 'π'), (r'\\alpha', 'α'), (r'\\theta', 'θ'), (r'\\cdot|\\times', '·'), (r'\\cup', '∪'), (r'\\cap', '∩'), (r'\\in(?![a-z])', '∈'),
                     (r'\\mid', '|'), (r'\\leq?(slant)?', '≤'), (r'\\geq?(slant)?', '≥'), (r'\\infty', '∞'), (r'\\pm', '±'), (r'\^\s*\{?\\circ\}?|\\circ', '°')):
        t = re.sub(pat, rep, t)
    t = re.sub(r'\\([{}])', r'\1', t)
    t = re.sub(r'\\[,;:!\s]', '', t).replace('\\', '')
    t = re.sub('[º˚度]', '°', t)              # 放在 NFKC 前面：º 会被 NFKC 变成字母 o
    t = re.sub('[%s]+' % ''.join(_SUP), lambda m: '^' + ''.join(_SUP[c] for c in m.group(0)), t)      # x² -> x^2，也要放在 NFKC 前面
    t = re.sub(r'\^\{([^{}]*)\}', r'^\1', t)
    t = unicodedata.normalize('NFKC', t)      # 全角括号逗号转半角，½ 拆成 1⁄2
    t = re.sub('[⁄÷]', '/', t)
    t = re.sub('[−–—‐‑‒―﹣]', '-', t)
    t = re.sub('[\x00-\x08\x0b\x0e-\x1f\x7f\u200b-\u200f\u2060\ufeff]', '', t)
    t = re.sub('[⋅•∙]', '·', t)
    t = re.sub('[∣│]', '|', t)
    t = re.sub('Π|丌|pi', 'π', t).replace('根号', '√').replace('sqrt', '√')
    t = re.sub('<=|≦|⩽', '≤', t)
    t = re.sub('>=|≧|⩾', '≥', t)
    t = re.sub('[【〔]', '[', t)
    t = re.sub('[】〕]', ']', t)
    t = re.sub(r'\s+', '', t)
    t = re.sub(r'([)\]])[Uu]([(\[])', r'\1∪\2', t)      # 并集写成字母 U
    # 去掉“（前面有划掉的……）”这类说明：括号里以汉字开头，按括号层数找到它的结尾（区间的 [ ) 混用也算一层）
    i = t.find('(')
    while i >= 0:
        if i + 1 < len(t) and '一' <= t[i + 1] <= '鿿':
            depth, j = 0, i
            while j < len(t):
                if t[j] in _OPEN:
                    depth += 1
                elif t[j] in _CLOSE:
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            t = t[:i] + t[j + 1:]
            i = t.find('(', max(i - 1, 0)) if i else t.find('(')
            continue
        i = t.find('(', i + 1)
    t = re.sub('^%s:' % LEAD, '', t)
    return re.sub(r'[.。,;:、]+$', '', t)


def norm_text(s):
    """字词、句子、式子的统一写法：全角转半角，负号、比较号、下标统一，去掉开头的“答：”和末尾的标点。别的一概不动：
    大小写、负号、小数点、括号、比号都可能要紧（CO 和 Co、-2 和 2、1:2 和 12）"""
    t = str(s if s is not None else '')
    t = re.sub('[%s]+' % ''.join(_SUP), lambda m: '^' + ''.join(_SUP[c] for c in m.group(0)), t)
    t = unicodedata.normalize('NFKC', t)
    t = re.sub('[−–‐‑‒﹣]', '-', t)
    t = re.sub('[\x00-\x08\x0b\x0e-\x1f\x7f\u200b-\u200f\u2060\ufeff]', '', t)
    t = re.sub('[⁄÷]', '/', t)
    t = re.sub('[‘’′]', "'", t)
    t = re.sub('[“”″]', '"', t)
    t = re.sub('<=|≦|⩽', '≤', t)
    t = re.sub('>=|≧|⩾', '≥', t)
    t = re.sub(r'^\s*%s\s*:' % LEAD, '', t)
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'\s*[。，；、,;:]+$|(?<=[%s\d)\]}])\.+$' % _HAN, '', t)
    # 空格只在英文词之间有意义（may be 和 maybe），别处的都去掉
    return re.sub(r'(?<![A-Za-z\'.,!?]) | (?![A-Za-z\'"(])', '', t)


def same_text(form, read):
    """和标准答案写得一样"""
    a, b = norm_text(form), norm_text(read)
    if a and a == b:
        return True
    plain = re.compile(r'[%s\s,.;:!?，。；：！？、“”"‘’\'《》（）()·—…]+' % _HAN)      # 全是汉字和标点的：标点不要紧
    if plain.fullmatch(a) and plain.fullmatch(b):
        a, b = (re.sub('[^%s]' % _HAN, '', x) for x in (a, b))
        return bool(a) and a == b
    letters = re.compile(r'[A-Z①-⑳⑴-⒇、,，;；\s]+')      # 多选题、序号：ABD、A、B、D
    a, b = str(form).strip(), str(read).strip()
    if letters.fullmatch(a) and letters.fullmatch(b):
        a, b = (re.sub(r'[、,，;；\s]', '', x) for x in (a, b))
        return bool(a) and a == b
    ion = re.compile(r'(?:[A-Z][a-z]?\d*|[()]\d*)+\^?\d*[+-]')
    a, b = norm_text(form), norm_text(read)
    if ion.fullmatch(a) and ion.fullmatch(b):
        return a.replace('^', '') == b.replace('^', '')
    if re.search('[（(][%s]' % _HAN, str(form) + str(read)):      # 带括号说明的：括号里的要紧不要紧，程序说不准
        return False
    a, b = norm_math(form), norm_math(read)                       # 写法不同的同一个式子：LaTeX、全角、各种乘号
    return bool(a) and not re.search('[A-Za-z] +[A-Za-z]', str(form) + str(read)) and a == b


# ---------------- 小算式求值 ----------------
def eval_math(s):
    """数字、π、√、°（换成弧度）、∞、加减乘除、括号、乘方，省略乘号的相乘（3π、2√3，和乘除同级、从左往右：3/4π = (3/4)π）。算不出来返回 None"""
    n = len(s or '')
    i = 0

    def peek():
        return s[i] if i < n else ''

    def post(v):
        nonlocal i
        if peek() == '°':
            i += 1
            return v * math.pi / 180
        return v

    def atom():
        nonlocal i
        c = peek()
        if c == '(':
            i += 1
            v = expr()
            if v is None or peek() != ')':
                return None
            i += 1
            return post(v)
        if c == 'π':
            i += 1
            return post(math.pi)
        if c == '∞':
            i += 1
            return math.inf
        if c == '√':
            i += 1
            v = atom()
            return None if v is None or v < 0 else math.sqrt(v)      # √ 只管紧跟着的数或括号
        m = re.match(r'\d+\.?\d*|\.\d+', s[i:])
        if not m:
            return None
        i += len(m.group(0))
        return post(float(m.group(0)))

    def power():
        nonlocal i
        v = atom()
        if v is None or peek() != '^':
            return v
        i += 1
        e = unary()
        try:
            r = None if e is None else v ** e
            return r if isinstance(r, (int, float)) else None
        except (OverflowError, ZeroDivisionError, ValueError):
            return None

    def unary():
        nonlocal i
        if peek() == '-':
            i += 1
            v = unary()
            return None if v is None else -v
        if peek() == '+':
            i += 1
            return unary()
        return power()

    def term():
        nonlocal i
        v = unary()
        while v is not None:
            c = peek()
            if c and c in '*·×':
                i += 1
                w = unary()
                v = None if w is None else v * w
            elif c == '/':
                i += 1
                w = unary()
                v = None if w is None or w == 0 else v / w
            elif c and re.match(r'[\d.π√(]', c):
                w = power()
                v = None if w is None else v * w
            else:
                break
        return v

    def expr():
        nonlocal i
        v = term()
        while v is not None and peek() and peek() in '+-':
            op = s[i]
            i += 1
            w = term()
            v = None if w is None else (v + w if op == '+' else v - w)
        return v

    if not s or len(s) > 200:
        return None
    try:
        v = expr()
    except RecursionError:
        return None
    return v if v is not None and i == n and not math.isnan(v) else None


def same(a, b):
    if a is None or b is None:
        return False
    if math.isinf(a) or math.isinf(b):
        return a == b
    return abs(a - b) <= 1e-9 * max(1, abs(b))


def _plain(t):
    return re.sub('[()·*×]', '', t)      # 比较写法时不管括号和乘号：(3/4)π 和 3/4π 算同一种写法


def _decimal(t):
    return re.fullmatch(r'-?\d*\.?\d+', t)


def _rounds(t, v):
    """t 写成小数，v 四舍五入到同样的位数正好是它：t 是 v 的近似值"""
    m = re.fullmatch(r'-?\d*\.(\d+)', t)
    return bool(m) and abs(round(v, len(m.group(1))) - float(t)) < 1e-9


def split_top(t, seps):
    """在最外层按分隔符切开（括号里的逗号不算）"""
    parts, depth, cur = [], 0, ''
    for c in t:
        if c in _OPEN:
            depth += 1
        elif c in _CLOSE:
            depth -= 1
        if depth <= 0 and c in seps:
            parts.append(cur)
            cur = ''
        else:
            cur += c
    return [x for x in parts + [cur] if x]


# ---------------- 范围 ----------------
class Range:
    """一个范围：几段 (左端, 右端, 左闭, 右闭)，从左往右排好、连着的并起来。bare：光写了不等式，没写成区间或集合；how：写法"""

    def __init__(self, segs, bare, how):
        out = []
        for a, b, ca, cb in sorted(segs, key=lambda x: (x[0], not x[2])):
            if out and (a < out[-1][1] - 1e-9 or same(a, out[-1][1]) and (ca or out[-1][3])):
                p = out[-1]
                if b > p[1] + 1e-9:
                    p[1], p[3] = b, cb
                elif same(b, p[1]):
                    p[3] = p[3] or cb
                continue
            out.append([a, b, ca, cb])
        self.segs, self.bare, self.how = out, bare, how

    def ends(self):
        return [x for a, b, _ca, _cb in self.segs for x in (a, b)]

    def same_ends(self, o):
        return len(self.segs) == len(o.segs) and all(same(x, y) for x, y in zip(self.ends(), o.ends()))

    def same_kind(self, o):
        return [(ca, cb) for _a, _b, ca, cb in self.segs] == [(ca, cb) for _a, _b, ca, cb in o.segs]


def _seg_bracket(t):
    m = re.match(r'^([\[(])(.+),(.+)([\])])$', t)
    if not m or len(split_top(m.group(2) + ',' + m.group(3), ',')) != 2:
        return None
    a, b = eval_math(m.group(2)), eval_math(m.group(3))
    return None if a is None or b is None else (a, b, m.group(1) == '[', m.group(4) == ']')


def _seg_ineq(t):
    """a≤x≤b、x>a、a<x"""
    m = re.match(r'^(.+?)([≤<≥>])[%s]([≤<≥>])(.+)$' % VAR, t, re.I)
    if m:
        a, b, p, r = eval_math(m.group(1)), eval_math(m.group(4)), m.group(2), m.group(3)
        if a is None or b is None or (p in '≤<') != (r in '≤<'):
            return None
        return (a, b, p == '≤', r == '≤') if p in '≤<' else (b, a, r == '≥', p == '≥')
    m = re.match(r'^[%s]([≤<≥>])(.+)$' % VAR, t, re.I)
    v, op = (eval_math(m.group(2)), m.group(1)) if m else (None, '')
    if not m:
        m = re.match(r'^(.+)([≤<≥>])[%s]$' % VAR, t, re.I)
        v, op = (eval_math(m.group(1)), {'≤': '≥', '<': '>', '≥': '≤', '>': '<'}[m.group(2)]) if m else (None, '')
    if v is None:
        return None
    return (v, math.inf, op == '≥', False) if op in '≥>' else (-math.inf, v, False, op == '≤')


def parse_range(t):
    """区间、集合、不等式，用 ∪（不等式用“或”）连起来的几段；都不是返回 None"""
    t = _strip_var(t)
    if not t or '∩' in t:
        return None
    m = re.match(r'^\{[%s][|:]?(.+)\}$' % VAR, t, re.I)
    if m and re.search('[≤<≥>]', m.group(1)):
        segs = [_seg_ineq(x) for x in re.split('[或∪,]', m.group(1)) if x]
        return Range(segs, False, '集合写法') if segs and all(segs) else None
    parts = [x for x in t.split('∪') if x]
    segs = [_seg_bracket(x) for x in parts]
    if segs and all(segs):
        return Range(segs, False, '并集写法' if len(segs) > 1 else '')
    segs = [_seg_ineq(x) for x in re.split('[或∪]', t) if x]
    return Range(segs, True, '') if segs and all(segs) else None


def _strip_var(t):
    """k=-1/2 里的 k=、x1=2 里的 x1=、x∈[…] 里的 x∈、cosθ= |AB|= S△ABC= 这些"""
    t = re.sub('^[%s]∈' % VAR, '', t, flags=re.I)
    t = re.sub('^[%s]{1,3}_?\\d{0,2}=' % VAR, '', t, flags=re.I)
    return re.sub("^[A-Za-zα-ω△∠<>(),|']{1,12}=", '', t)


def _is_num(f):
    return eval_math(_strip_var(f)) is not None


def _scrap(t):
    """只剩一两个符号（“/”“(”“±”）：学生没写出结果"""
    return len(t) <= 3 and not re.search('[0-9π∞A-Za-zα-ω%s]' % _HAN, t)


def _judge_range(forms, t):
    """forms 里至少有一种是范围"""
    want = [w for w in (parse_range(f) for f in forms) if w]
    p = parse_range(t)
    if not p:
        v = eval_math(_strip_var(t))
        if v is not None and not any(same(v, x) for w in want for x in w.ends()):
            return False, '写的不是范围'
        return (False, '没写出结果') if _scrap(t) else (None, '写法程序认不出')
    hit = [w for w in want if p.same_ends(w)]
    good = [w for w in hit if p.same_kind(w)]
    if good:
        if p.bare and not any(w.bare for w in good):
            return None, '只写了不等式，没写成区间或集合'
        return True, '' if any(p.how == w.how for w in good) else p.how
    if hit:
        return False, '区间开闭不对'
    if '°' not in t and any(len(p.ends()) == len(w.ends()) and all(same(x, math.degrees(y)) for x, y in zip(p.ends(), w.ends())) for w in want if not any(map(math.isinf, w.ends()))):
        return None, '像是角度但没写 °'
    if any(_rounds(x, y) for w in want for x, y in zip(re.findall(r'-?\d*\.\d+', t), w.ends())):
        return None, '端点像是近似值'
    return False, '范围不对' if len(p.segs) > 1 or any(len(w.segs) > 1 for w in want) else '端点不对'


# ---------------- 数 ----------------
def _judge_number(forms, t):
    t = _strip_var(t)
    v = eval_math(t)
    if v is None:
        return (False, '没写出结果') if _scrap(t) else (None, '写法程序认不出')
    fs = [_strip_var(f) for f in forms]
    vals = [(f, eval_math(f)) for f in fs]
    hit = [f for f, x in vals if same(v, x)]
    if not hit:
        deg = eval_math(t.replace('°', ''))
        if ('°' in t or any('°' in f for f in fs)) and any(same(deg, eval_math(f.replace('°', ''))) for f in fs):
            return None, '数一样，只差一个度的符号'
        if any(_rounds(t, x) or _rounds(f, v) for f, x in vals):
            return None, '和标准答案很接近，像是近似值'
        return False, ''
    if _plain(t) in [_plain(f) for f in fs]:
        return True, ''
    if _decimal(t) and not any('10^' in f for f in hit):      # 小数只要值完全相等；标准答案是科学计数法的，不替老师做主
        return True, ''
    return None, '值对，但写法和标准答案不一样（比如没化简）'


def _judge_set(answers, t):
    """几个值都要写出来：一个不多、一个不少，顺序不管"""
    want = [norm_math(a) for a in answers]
    if not all(_is_num(f) for f in want):
        return None, ''
    if re.match(r'^\{[^|]*\}$', t):
        t = t[1:-1]
    parts = []
    for x in split_top(t, ',;和或及、'):
        for y in re.split('(?=[%s]{1,3}=)' % VAR, x, flags=re.I):      # “k=-1k=-1/2”（中间的“或”抄丢了）也按 k= 拆开
            y = _strip_var(y)
            if y.startswith('±') and len(y) > 1:
                parts += [y[1:], '-' + y[1:]]
            elif y:
                parts.append(y)
    if not parts:
        return None, '写法程序认不出'
    got, unsure = set(), ''
    for x in parts:
        v = eval_math(x)
        if v is None:
            return (False, '“%s”不是结果' % x) if _scrap(x) else (None, '“%s”写法程序认不出' % x)
        i = next((k for k, f in enumerate(want) if same(v, eval_math(_strip_var(f)))), None)
        if i is None:
            if any(_rounds(x, eval_math(_strip_var(f))) for f in want):
                return None, '“%s”像是近似值' % x
            return False, '“%s”不是答案里的值' % x
        if not (_plain(x) == _plain(_strip_var(want[i])) or _decimal(x)) and not unsure:
            unsure = '“%s”值对，但写法和标准答案不一样（比如没化简）' % x
        got.add(i)
    if len(got) < len(want):
        return False, '少写了 %s' % '、'.join(str(a) for k, a in enumerate(answers) if k not in got)
    return (None, unsure) if unsure else (True, '')


# ---------------- 判一个空 ----------------
def judge(answers, read, every=False):
    """判一个空。answers 是空的就定不下来（没填标准答案）"""
    answers = [str(a) for a in answers or [] if str(a).strip()]
    raw = str(read if read is not None else '').strip()
    if not raw:
        return False, '没写'
    if not answers:
        return None, '没有标准答案'
    every = every and len(answers) > 1
    if not every and any(same_text(a, raw) for a in answers):
        return True, ''
    if NOTHING.fullmatch(re.sub(r'\s', '', raw)):
        return False, '没写'
    if re.search('[□]', raw) or re.search('[?？]', raw) and not any(re.search('[?？]', a) for a in answers):
        return None, '有看不清的字'
    t = norm_math(raw)
    if not t:
        return (None, '写法程序认不出') if re.search(r'\w', raw) else (False, '没写出结果')
    forms = [f for f in (norm_math(a) for a in answers) if f]
    ranges, nums = any(parse_range(f) for f in forms), bool(forms) and all(_is_num(f) for f in forms)
    if (ranges or nums) and NO_VALUE.fullmatch(t):
        return False, '写的是“%s”' % t
    if every:
        return _judge_set(answers, t)
    if ranges:
        if parse_range(t):
            return _judge_range(forms, t)
        kind = _judge_range
    elif nums:
        kind = _judge_number
        if re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d+)?', t):      # 1,000 是一千，不是两个数
            return _judge_number(forms, t.replace(',', ''))
    else:
        return None, ''                       # 字词、句子、式子：写得不一样，意思一样不一样程序说不准
    # 同一题写了几个答案：都不对就算错，有对的交给人判
    parts = [x for x in split_top(t, ',;和或及→') if re.search(r'[\dπ√°∞]', x)]      # 只有文字的部分（说明）不算答案
    if len(parts) > 1:
        rs = [kind(forms, x) for x in parts]
        if all(r[0] is False for r in rs):
            return False, '写了几个答案，都不对'
        return None, '写了几个答案，其中有的可能是对的' if any(r[0] for r in rs) else '写法程序认不出'
    return kind(forms, parts[0] if parts else t)


def _final(s, eq):
    t = re.sub('[（(][^（()）]*[%s][^（()）]*[)）]' % _HAN, '', str(s or '').strip())      # （舍去）（x=-1 不合题意）
    t = re.sub('(?<=[%s])[:：]' % _HAN, '为', t)                                           # “体积：5”，但是 1:2 的比号不动
    out = []
    for x in split_top(t, '或和及、，,；;'):
        x = [y.strip(' .。．') for y in re.split('[为是]', x) if y.strip(' .。．')]
        x = x[-1] if x else ''
        sides = [y.strip() for y in re.split('[=＝]', x) if y.strip()]
        # 一个等号、左边是带字母的算式（x²/4+y²/3=1、x+2y=0）：是方程，不是“谁等于几”，整个留着
        if eq and len(sides) > 1 and not (len(sides) == 2 and re.search('[A-Za-zα-ω]', sides[0]) and re.search('[-+−/^²³√·×*]', sides[0])):
            x = sides[-1]
        if x:
            out.append(x)
    nums = [x for x in out if re.search(r'[\dπ√∞½⅓⅔¼¾]', x)]
    return '或'.join(nums or out[-1:]) or t


def final_part(s):
    """解答题的最终结果，AI 常常抄成一整句话（“……存在点 M，BM=1”“距离为 2√2”）：取“=”“为”“是”后面的值。
    写了几个结果的（“x=2 或 x=3”）都留着，不能只看最后一个"""
    return '不存在' if '不存在' in str(s or '') else _final(s, True)


def judge_result(answers, read, every=False):
    """判最终结果：先按整句判；定不下来再取“为”“是”后面的、“=”后面的值判"""
    tried = []
    for t in (str(read if read is not None else '').strip(), '不存在' if '不存在' in str(read) else _final(read, False), final_part(read)):
        if t in tried or tried and not t:
            continue
        r = judge(answers, t, every)
        if r[0] is not None:
            return r
        tried.append(t)
        first = r if len(tried) == 1 else first      # noqa: F821
    return first
