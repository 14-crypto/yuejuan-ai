# -*- coding: utf-8 -*-
r"""批改这一块的单元测试：程序核对答案（judge）、读 AI 写的 JSON、问 AI 时的重试（aicall）、三种批法的算分（grader）、
认题 / 整理给分表 / 归纳规则（prepare）、读各种文件（docfiles）、题目的存取（questions）。AI 是假的，不联网。用法：python -X utf8 dev\test_grading.py"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
import types
import zipfile

os.environ['YJ_NO_LOCAL'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC  # noqa: E402
sys.path.insert(0, APP_SRC)
import aicall  # noqa: E402
import docfiles  # noqa: E402
import fake_ai  # noqa: E402
import grader  # noqa: E402
import judge  # noqa: E402
import prepare  # noqa: E402
import questions  # noqa: E402

bad = 0


def check(name, cond, detail=''):
    global bad
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (detail,)), flush=True)
    return cond


def raises(fn, kind=None):
    try:
        fn()
    except aicall.AIError as e:
        return e if kind is None or e.kind == kind else None
    except Exception as e:
        return e if kind == 'any' else None
    return None


# ======================= 程序核对 =======================
I, N, T = ['[π/4,3π/4]', '[45°,135°]'], ['2√3/3'], ['李白']
CASES = [
    (I, False, '[π/4,3π/4]', True), (I, False, '［π/4，3π/4］', True), (I, False, '[1/4π, 3/4π]', True), (I, False, '[(π)/4,(3π)/4]', True), (I, False, '[0.25π,0.75π]', True), (I, False, 'α∈[π/4,3π/4]', True),
    (I, False, '{α|π/4≤α≤3π/4}', True), (I, False, '[45°,135°]', True), (I, False, '(π/4,3π/4)', False), (I, False, '[π/4,3π/4)', False), (I, False, 'π/4≤α≤3π/4', None), (I, False, '[π/3,3π/4]', False), (I, False, '[45,135]', None),
    (I, False, '', False), (I, False, '[π/4,?]', None), (I, False, '[\\frac{\\pi}{4},\\frac{3\\pi}{4}]', True),
    (N, False, '2√3/3', True), (N, False, '(2√3)/3', True), (N, False, '2/3√3', None), (N, False, '2√(3)/3', True), (N, False, '2/√3', None), (N, False, '√3', False), (N, False, 'r=2√3/3', True), (N, False, '4√3/6', None),
    (['-1/2', '-0.5'], False, '−1/2', True), (['-1/2', '-0.5'], False, '-0.5', True), (['-1/2', '-0.5'], False, '1/2', False), (['-1/2', '-0.5'], False, '-2/4', None), (['7'], False, '5+2', None), (['7'], False, '7', True), (['7'], False, '７', True), (['7'], False, '7.0', True), (['7'], False, '8', False),
    (['1', '-2'], True, '1 或 -2', True), (['1', '-2'], True, '-2或1', True), (['1', '-2'], True, '1，-2', True), (['1', '-2'], True, '1', False), (['1', '-2'], True, '1或2', False), (['1', '-2'], True, '1或-2或3', False), (['1', '-2'], True, '', False),
    (T, False, '李白', True), (T, False, '李 白', True), (T, False, '杜甫', None), (T, False, '', False),
]
for answers, every, read, want in CASES:
    got = judge.judge(answers, read, every)[0]
    check('判 %s%s：“%s” → %s' % ('/'.join(answers), '（都要写出来）' if every else '', read, {True: '对', False: '错', None: '请 AI 或老师看'}[want]), got is want, judge.judge(answers, read, every))
# 各科常见的写法。T 可以判对、F 可以判错、N 可以说定不下来：不在里面的就是判错了（少负号、比号、大小写、空格这些，绝不能当成一样）
LOOSE = [
    (['y=-2x+1'], False, 'y=2x+1', 'FN'), (['y=-2x+1'], False, 'y=-2x+1', 'T'), (['-a'], False, 'a', 'FN'), (['2-√3i'], False, '2√3i', 'FN'), (['1:2'], False, '12', 'FN'),
    (['1:2'], False, '1.2', 'FN'), (['1:2'], False, '1：2', 'T'), (['(-∞,-1]∪[1,+∞)'], False, '(-∞,1]∪[1,+∞)', 'FN'), (['(-∞,-1]∪[1,+∞)'], False, '(-∞,-1]∪[1,+∞)', 'T'),
    (['(-∞,-1]∪[1,+∞)'], False, '[1,+∞)∪(-∞,-1]', 'TN'), (['(-∞,-1]∪[1,+∞)'], False, '(-∞,-1)∪(1,+∞)', 'FN'), (['(1,+∞)'], False, '{x|x>1}', 'TN'), (['(1,+∞)'], False, '{x∣x>1}', 'TN'),
    (['(1,+∞)'], False, 'x>1', 'FN'), (['(1,+∞)'], False, '(1,∞)', 'TN'), (['(1,+∞)'], False, '[1,+∞)', 'F'), (['(1,+∞)'], False, '(1,+∞]', 'FN'), (['[1,2]'], False, '3', 'F'),
    (['(1,2)'], False, 'M(1,2)', 'TN'), (['(1,2)'], False, 'x=1,y=2', 'N'), (['(1,2)'], False, '(1，2)', 'T'), (['(1,2)'], False, '1,2', 'FN'), (['(1,-2,3)'], False, '(1,2,3)', 'FN'),
    (['(1,-2,3)'], False, '(1,-2,3)', 'T'), (['2'], False, '二', 'TN'), (['2'], False, '两个', 'TN'), (['2'], False, '2个', 'TN'), (['1000'], False, '1,000', 'TN'), (['60'], False, '60°', 'TN'),
    (['60°'], False, '60', 'FN'), (['60°'], False, 'π/3', 'N'), (['π/3'], False, '60°', 'N'), (['√2'], False, '1.414', 'FN'), (['0.33'], False, '1/3', 'N'), (['1/3'], False, '0.33', 'FN'),
    (['20%'], False, '0.2', 'TN'), (['0.2'], False, '20%', 'TN'), (['10m/s'], False, '10', 'FN'), (['10m/s'], False, '10 m/s', 'T'), (['10'], False, '10N', 'TN'), (['CO'], False, 'Co', 'FN'),
    (['NaCl'], False, 'NACL', 'FN'), (['H2SO4'], False, 'H₂SO₄', 'T'), (['Fe3+'], False, 'Fe³⁺', 'T'), (['Fe3+'], False, 'Fe2+', 'FN'), (['may be'], False, 'maybe', 'FN'),
    (['are playing'], False, 'are playing', 'T'), (['are playing'], False, 'is playing', 'FN'), (['China'], False, 'china', 'FN'), (['How are you?'], False, 'How are you?', 'T'),
    (["don't"], False, 'dont', 'FN'), (['水（蒸气）'], False, '水', 'FN'), (['不相同'], False, '相同', 'FN'), (['充分不必要'], False, '充分不必要条件', 'TN'), (['充分不必要'], False, '充分、不必要', 'TN'),
    (['民营、白银'], False, '民营，白银', 'TN'), (['①③'], False, '①②③', 'FN'), (['①③'], False, '①③', 'T'), (['ABD'], False, 'ABD', 'T'), (['ABD'], False, 'AB', 'FN'), (['B'], False, 'b', 'TN'),
    (['3/4'], False, '4/3', 'F'), (['3/4'], False, '-3/4', 'F'), (['3/4'], False, '0.75', 'T'), (['3/4'], False, '6/8', 'N'), (['-1/2'], False, '(-1)/2', 'TN'), (['-1/2'], False, '-½', 'T'),
    (['√5/5'], False, '1/√5', 'N'), (['2√3/3'], False, '2/√3', 'N'), (['2√3'], False, '√12', 'N'), (['2'], False, 'x=2或x=3', 'FN'), (['2'], False, 'x=3或x=2', 'FN'), (['2', '3'], True, 'x=2或x=3', 'T'),
    (['2', '3'], True, 'x=3，x=2', 'T'), (['2', '3'], True, '2', 'F'), (['2', '3'], True, '2,3,4', 'F'), (['1', '-1'], True, '±1', 'TN'), (['±1'], False, '1或-1', 'TN'), (['±1'], False, '1', 'FN'),
    (['±1'], False, '±1', 'T'), (['{1,2}'], False, '{1,2}', 'T'), (['{1,2}'], False, '{2,1}', 'TN'), (['{1,2}'], False, '(1,2)', 'FN'), (['{1,2}'], False, '1,2', 'FN'), (['e'], False, '1', 'FN'),
    (['e^2'], False, 'e^2', 'T'), (['e^2'], False, 'e^-2', 'FN'), (['ln2'], False, 'ln 2', 'T'), (['ln2'], False, '-ln2', 'FN'), (['2n-1'], False, '2n+1', 'FN'), (['2n-1'], False, '2n-1', 'T'),
    (['x^2+y^2=4'], False, 'x²+y²=4', 'T'), (['x^2+y^2=4'], False, 'x^2-y^2=4', 'FN'), (['1.5×10^3'], False, '1500', 'TN'), (['1.5×10^3'], False, '1.5×10³', 'T'), (['0.5'], False, '.5', 'TN'),
    (['0.5'], False, '0.50', 'T'), (['5'], False, '5.', 'T'), (['5'], False, '', 'F'), (['5'], False, '/', 'F'), (['5'], False, '无', 'FN'), (['5'], False, '略', 'FN'), (['5'], False, '答：5', 'T'),
    (['5'], False, '5（题）', 'TN'), (['a>b'], False, 'a<b', 'FN'), (['a>b'], False, 'a＞b', 'T'), (['>'], False, '<', 'FN'), (['>'], False, '＞', 'T'), (['-2'], False, '2', 'F'),
    (['-2'], False, '—2', 'TN'), (['-2'], False, '负2', 'TN'),
    (['-1', '-1/2'], True, '-1或-\x041/2', 'T'), (['甲：2'], False, '乙：2', 'FN'), (['x>1'], False, 'x>1', 'T'), (['x>1', '(1,+∞)'], False, 'x＞1', 'T'), (['(-∞,-1]∪[1,+∞)'], False, '{x|x≤-1或x≥1}', 'T'), (['[1,2]'], False, '2≥x≥1', 'N'),
    (['|a|'], False, 'a', 'FN'), (['|AB|=5'], False, '5', 'NT'), (['P(A|B)'], False, 'P(A)', 'FN'), (['李白'], False, '（李白）', 'T'), (['增大'], False, '（增大）', 'T'), (['5'], False, '没写', 'F'), (['5'], False, '（空白）', 'F'), (['空白'], False, '空白', 'T'),
    (['√2'], False, '1.4', 'FN'), (['2'], False, '[1,2]', 'FN'), (['Aa'], False, 'AA', 'FN'), (['AA'], False, 'aa', 'FN'), (['CABD'], False, 'ABCD', 'FN'), (['2'], False, 'k1=2', 'T'), (['1/2'], False, 'cosθ=1/2', 'T'), (['2'], False, 'x+y=2', 'FN'),
]
for answers, every, read, want in LOOSE:
    got = judge.judge(answers, read, every)
    check('判 %s%s：“%s”' % ('/'.join(answers), '（都要写出来）' if every else '', read), {True: 'T', False: 'F', None: 'N'}[got[0]] in want, got)
RESULT = [
    (['1'], False, '存在点 M，BM=1', 'TN'), (['2√2'], False, '距离为 2√2', 'T'), (['√10/10'], False, 'sin<m,n>=√10/10', 'T'), (['√3'], False, 'S=1/2·2·√3=√3', 'T'), (['2', '3'], True, 'x=2或x=3', 'T'),
    (['2', '3'], True, 'x1=2，x2=3', 'T'), (['2', '3'], True, 'x=3', 'F'), (['2'], False, 'x=2或x=3', 'FN'), (['2'], False, 'x=3或x=2', 'FN'), (['2'], False, 'x=2（舍去x=-3）', 'TN'),
    (['1:2'], False, 'V1:V2=1:2', 'TN'), (['1:2'], False, '体积比为1：2', 'TN'), (['2'], False, 'V1:V2=1:2', 'FN'), (['y=2x+1'], False, 'y=2x+1', 'T'), (['y=2x+1'], False, '直线方程为 y=2x+1', 'TN'),
    (['y=2x+1'], False, '直线方程为 y=-2x+1', 'FN'), (['[1,2]'], False, 'a的取值范围是[1,2]', 'TN'), (['[1,2]'], False, 'a∈[1,2]', 'T'), (['[1,2]'], False, '1≤a≤2', 'FN'), (['(1,2)'], False, 'M(1,2)', 'TN'),
    (['不存在'], False, '不存在这样的点', 'T'), (['60°'], False, '∠A=60°', 'T'), (['30'], False, '最大利润为30元', 'TN'), (['5'], False, '由 a=2，b=3，得 c=5', 'TN'),
    (['x^2/4+y^2/3=1'], False, '椭圆方程为 x²/4+y²/3=1', 'TN'), (['x^2/4+y^2/3=1'], False, '椭圆方程为 x²/4-y²/3=1', 'FN'),
    (['1'], False, '不存在', 'F'), (['1'], False, '不存在这样的点 M', 'F'), (['不存在'], False, 'BM=1', 'FN'), (['[1,2]'], False, '无解', 'F'), (['2', '3'], True, '无解', 'F'), (['无解'], False, '无解', 'T'), (['没有'], False, '没有', 'T'),
    (['5'], False, 'x²/4+y²/3=5', 'FN'), (['0'], False, 'x+2y=0', 'FN'), (['2'], False, 'm=-2', 'F'), (['√2'], False, 'd=|AB·n|/|n|=2/√2=√2', 'T'), (['2', '3'], True, 'x=2或x=3（x=-1不合题意，舍去）', 'T'), (['5'], False, '', 'F'), (['5'], False, '没写', 'F'),
]
for answers, every, read, want in RESULT:
    got = judge.judge_result(answers, read, every)
    check('最后结果 %s%s：“%s”' % ('/'.join(answers), '（都要写出来）' if every else '', read), {True: 'T', False: 'F', None: 'N'}[got[0]] in want, got)
check('没填标准答案：定不下来，不会判成错', judge.judge([], '7')[0] is None)
for src, want in (('所以存在点 M，BM=1', '1'), ('距离为 2√2', '2√2'), ('m＝-2', '-2'), ('不存在这样的点', '不存在'), ('2√2', '2√2')):
    check('最后结果：“%s” → %s' % (src, want), judge.final_part(src) == want, judge.final_part(src))

# ======================= 读 AI 写的 JSON =======================
for name, src, want in (
        ('普通的', '{"a":1}', {'a': 1}), ('包在代码块里、前后有话', '好的：\n```json\n{"a":[1,2]}\n```\n以上', {'a': [1, 2]}), ('先想了一通', '<think>{"a":9}</think>{"a":1}', {'a': 1}),
        ('多了逗号', '{"a":[1,2,],"b":3,}', {'a': [1, 2], 'b': 3}), ('字符串里有没转义的引号', '{"why":"写了"民营"二字","n":1}', {'why': '写了“民营”二字', 'n': 1}), ('字符串里直接换行', '{"a":"第一行\n第二行"}', {'a': '第一行\n第二行'}),
        ('LaTeX 的反斜杠', '{"read":"\\frac{1}{2}\\sqrt{3}\\theta"}', {'read': '\\frac{1}{2}\\sqrt{3}\\theta'}), ('写到一半断了', '{"a":"x","rows":[{"n":1,"why":"写了', {'a': 'x', 'rows': [{'n': 1, 'why': '写了'}]}),
        ('正常的转义不动', '{"a":"一\\n二\\"三\\""}', {'a': '一\n二"三"'})):
    try:
        got = aicall.obj(src)
    except aicall.Bad as e:
        got = str(e)
    check('JSON：' + name, got == want, got)
check('JSON：不是 JSON 就说不是', raises(lambda: aicall.obj('我看不清这张图'), 'any') is not None)
for v, want in ((True, True), ('true', True), ('是', True), (1, True), (False, False), ('否', False), ('没有', False), ('', False), ('也许', None)):
    check('是 / 否：%r' % (v,), aicall.yes(v) is want, aicall.yes(v))
for v, want in ((2, 2), ('2 分', 2), ('2.5', 2.5), ('-1', -1), ('两分', None), (None, None), (True, None)):
    check('数：%r' % (v,), aicall.num(v) == want and (want is not None or aicall.num(v) is None), aicall.num(v))

# ======================= 问 AI =======================
ai = fake_ai.FakeAI()
conf = (ai.base, 'sk-test-0000000000000000', 'deepseek-v4.1-flash')
real_sleep, aicall._sleep = aicall._sleep, lambda sec, stopped: (stopped and stopped() and (_ for _ in ()).throw(aicall.AIError('stop', '已停止')))


def ask(**kw):
    return aicall.ask(conf, '测试', aicall.obj, **kw)


def fresh():
    ai.next.clear()
    ai.hits.clear()


fresh()
ai.say('other', '我不会', '{"ok":1}')
check('没按格式写：告诉它错在哪，再要一次', ask() == {'ok': 1} and len(ai.hits) == 2 and '不符合要求' in ai.hits[1][1])
fresh()
ai.say('other', '不', '不', '不', '不')
check('一直不按格式：三次以后报“没按格式”', raises(ask, 'bad') is not None and len(ai.hits) == 3, len(ai.hits))
fresh()
ai.fail('other', 429, 500)
ai.say('other', '{"ok":2}')
check('接口忙、出错：等一会儿再试', ask() == {'ok': 2} and len(ai.hits) == 3)
fresh()
ai.fail('other', 401)
e = raises(ask, 'key')
check('Key 不能用：不重试，说明白', e and 'Key' in e.text and len(ai.hits) == 1, e and e.text)
fresh()
ai.fail('other', 402)
check('额度不够：归到“去看一下 Key”', raises(ask, 'key') is not None)
fresh()
ai.say('other', {'error': 1})
ai.next['other'] = [{'error': {'message': 'Image input is not supported for this model'}}]
e = raises(ask, 'image')
check('模型看不了图：说清楚要换模型', e and '看不了图' in e.text, e and e.text)
fresh()
check('没填接口：说“还没有填 AI 接口”，不发请求', '还没有填' in raises(lambda: aicall.ask(('', '', 'x'), '测试', aicall.obj), 'key').text and not ai.hits)
fresh()
check('老师点了停止：不再问', raises(lambda: ask(stopped=lambda: True), 'stop') is not None and not ai.hits)
fresh()
ai.next['other'] = [{'error': {'message': "Unsupported value: 'temperature' does not support 0 with this model."}}]
ai.next['other'].append('{"ok":3}')
check('模型不让改温度：去掉再发', ask() == {'ok': 3})
e = raises(lambda: aicall.ask(('http://127.0.0.1:9', 'sk-test-0000000000000000', 'x'), '测试', aicall.obj, tries=1), 'net')
check('连不上：说连不上', e and '连不上' in e.text, e and e.text)
check('报错里不带 Key', 'sk-test' not in (e.text if e else ''))
ai.next.clear()


def q_of(kind, rows=None, levels=None, full=12, **kw):
    q = questions.blank('zhixue')
    q.update({'no': '17', 'full': full, 'kind': kind, 'text': '题目', 'rows': questions.clean_rows(rows or []), 'levels': questions.clean_levels(levels or [])}, **kw)
    return q


PIC = fake_ai.paper_image()


def grade(q, out=None, *more):
    fresh()
    k = {'points': 'points', 'blanks': 'blanks', 'levels': 'levels'}[q['kind']]
    if out is not None:
        ai.say(k, *[x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in (out,) + more])
    return grader.grade(conf, q, [PIC])


# ======================= 按给分点 =======================
P = q_of('points', fake_ai.ROWS17)
pt = lambda *got, **kw: dict({'transcript': '抄下来的', 'points': [dict({'id': i, 'got': g, 'why': '写了', 'unsure': False}) for i, g in enumerate(got, 1)], 'limit': None, 'review': '', 'comment': '评语'}, **kw)  # noqa: E731
r = grade(P, pt(4, 6))
check('给分点：分数由程序相加', r['score'] == 10 and [x['got'] for x in r['rows']] == [4, 6] and r['text'] == '抄下来的' and not r['review'], r)
check('给分点：提示词里有题目、给分表、参考答案，没有 system 消息', '题目' in ai.hits[0][1] and '民营手工业' in ai.hits[0][1] and ai.hits[0][2] == 1)
check('给分点：超过这一行的分值，按分值算，并写明', grade(P, pt(9, 2))['rows'][0]['got'] == 4 and '超出范围' in grade(P, pt(9, 2))['rows'][0]['why'])
check('给分点：负数按 0 分', grade(P, pt(-1, 2))['score'] == 2)
r = grade(P, {'points': [{'id': 1, 'got': 2}]}, pt(2, 2))
check('给分点：少写了一行，再要一次，不当成 0 分', r['score'] == 4 and len(ai.hits) == 2, r['score'])
ONE = q_of('points', [{'what': '甲', 'score': 3}, {'what': '乙', 'score': 3}], full=6)
r = grade(ONE, pt(1.5, 3))
check('要么给满要么 0 分的行，AI 给了一半：请老师看', r['review'] and r['rows'][0]['unsure'], r['review'])
r = grade(P, pt(4, 4, limit={'max': 2, 'why': '只抄材料'}))
check('老师写了“某种情况最多几分”：封顶', r['score'] == 2 and '最多 2 分' in r['flags'][0], (r['score'], r['flags']))
r = grade(P, pt(4, 4, limit={'max': 0, 'why': '写成相同，整题 0 分'}))
check('整题 0 分', r['score'] == 0 and not r['review'])
check('AI 要老师看的：写明原因', grade(P, pt(4, 4, review='写的是“有同有异”'))['review'] == '写的是“有同有异”')
check('“无”“正常”不算要看', all(not grade(P, pt(4, 4, review=w))['review'] for w in ('无', '正常', 'null', '')))
u = pt(4, 4)
u['points'][1]['unsure'] = True
r = grade(P, u)
check('拿不准：停下来，写明不给这一行是几分', '拿不准' in r['review'] and '4 分' in r['review'], r['review'])
R = q_of('points', [{'part': '(1)', 'what': '过程', 'score': 3}, {'part': '(2)', 'what': '结果', 'score': 4, 'answers': ['2√2', '√8']}], full=7)
ans = lambda read, got=3: {'transcript': '', 'points': [{'id': 1, 'got': got, 'why': ''}, {'id': 2, 'read': read, 'why': ''}], 'limit': None, 'review': '', 'comment': ''}  # noqa: E731
check('写了标准结果的行：AI 只抄，程序核对——对', grade(R, ans('d=2√2'))['score'] == 7)
check('…错', grade(R, ans('√2'))['score'] == 3)
check('…没写', grade(R, ans(''))['score'] == 3)
r = grade(R, {'transcript': '过程', 'points': [{'id': 1, 'got': 3, 'why': ''}, {'id': 2, 'why': ''}], 'limit': None, 'review': '', 'comment': ''}, ans('2√2'))
check('…AI 漏写了 read：再要一次，不当成没写', r['score'] == 7 and len(ai.hits) == 2, r)
check('…提示词里不告诉 AI 标准结果', '√8' not in ai.hits[0][1].split('【给分表】')[1] if grade(R, ans('2√2')) else False)
M = q_of('points', [{'part': '(1)', 'what': 'x 的值', 'score': 4, 'answers': ['2', '3'], 'every': True}], full=4)
r = grade(M, {'transcript': '', 'points': [{'id': 1, 'read': 'x=2或x=3', 'why': ''}], 'limit': None, 'review': '', 'comment': ''})
check('…要写出几个值的（x=2或x=3）：不会只看最后一个', r['score'] == 4 and ai.count('second') == 0, r)
r = grade(R, ans('4/√2'))
check('…程序核对不了（没化简）：再请 AI 对着标准结果看一次', ai.count('second') == 1 and r['score'] == 7, (ai.count('second'), r['score']))
for how, want in (('floor', [1, 3, 4, 6]), ('round', [2, 3, 5, 6]), ('half', [1.5, 3, 4.5, 6])):
    q = q_of('points', [{'what': str(i), 'score': 1.5} for i in range(4)], full=6, round=how)
    got = [grade(q, pt(*([1.5] * n + [0] * (4 - n))))['score'] for n in (1, 2, 3, 4)]
    check('合计有半分：%s' % how, got == want, got)
real_rand, grader.random = grader.random, types.SimpleNamespace(randrange=lambda *a: 4827)      # 校验码固定下来，假 AI 才答得出
SEEN, LOST, WROTE = {'code': '4827', 'written': False, 'what': ''}, {'code': '', 'written': False, 'what': ''}, {'code': 'CODE 4827', 'written': True, 'what': '解：设'}


def blank(q, sure, *outs):
    fresh()
    ai.say('sure', *sure)
    ai.say(q['kind'], *[x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in outs])
    try:
        r = grader.grade(conf, q, [PIC])
    except aicall.AIError as e:
        return e
    return r


empty_p, lost_p = pt(0, 0, transcript='（1）没写；（2）没写', comment='空白卷'), pt(0, 0, transcript='看不到答题图', review='看不到答题图')
r = blank(P, [SEEN], empty_p)
check('空白卷：核对图送到了、确实没写，0 分，不用老师看', r['score'] == 0 and not r['review'] and ai.count('sure') == 1 and ai.count('points') == 1, r)
check('空白卷：核对时发的图带着校验码（比原图高一截），提示词里没有校验码', ai.sizes[-1][0] == (1000, 1300 + 70) and '4827' not in [h[1] for h in ai.hits if h[0] == 'sure'][0], ai.sizes)
r = blank(P, [WROTE], empty_p)
check('AI 说没写、再看又说写了：请老师看', r['score'] == 0 and '解：设' in r['review'], r)
r = blank(P, [LOST, SEEN], empty_p, empty_p)
check('AI 说没写、其实图没送到：重新发一次', r['score'] == 0 and not r['review'] and ai.count('points') == 2, r)
r = blank(P, [LOST, LOST], empty_p, empty_p)
check('一直收不到图：报错（全自动会过一会儿再试），不当成 0 分', isinstance(r, aicall.AIError) and r.kind == 'net' and '看不到答题图' in r.text, r)
r = blank(P, [LOST], lost_p, pt(4, 6))
check('AI 说看不到图：重新发一次就好了', r['score'] == 10 and not r['review'], r)
r = blank(P, [SEEN], lost_p)
check('AI 说看不到图、其实是张白卷：0 分', r['score'] == 0 and not r['review'] and [x['got'] for x in r['rows']] == [0, 0] and r['comment'] == '空白卷', r)
r = blank(P, [WROTE, WROTE], lost_p, lost_p)
check('AI 说看不到图、图上明明写了：再批一次，还不行就请老师判', r['score'] is None and '解：设' in r['review'] and ai.count('points') == 2, r)
check('学生写了东西、只是得 0 分：不多问', (lambda r: r['score'] == 0 and not r['review'] and ai.count('sure') == 0)(grade(P, pt(0, 0, transcript='(1) 手工业发展 (2) 没写'))))
check('老师要看的、AI 说缺一张图的：照样停下来，不当成没收到', (lambda r: '第 2 张' in r['review'] and ai.count('sure') == 0)(grade(P, pt(4, 0, review='第 2 张图片未显示'))))
for w in ('未提供答题图，无法转录', '图片未显示，无法转写', '答题图未提供或无法显示，无法辨认学生作答', '图片缺失，无法辨认作答', '未接收到答题图片，无法辨认学生作答', '看不到图', '没有收到学生的答题图', '无法查看图片', '缺少答题图'):
    check('认得出 AI 在说看不到图：%s' % w, grader._lost(w))
for w in ('没有画图', '图上没有写单位', '字迹潦草，无法辨认', '第二问没写', '空白', '没有看到第 2 问的作答', '作图不规范', '未写出图象的性质', '图中辅助线没画'):
    check('别的话不会当成看不到图：%s' % w, not grader._lost(w))
for w in ('(1) 没写 (2) 没写', '没写', '', '（1）空白；（2）未作答', '17. 没写', '①没写②没写', '全部没写', '第17题 未答', '本题未作答'):
    check('整份没写：%s' % (w or '（空的）'), grader._nothing(w))
for w in ('?', '□', '/', '（1）', '(1)没写(2)没写', '没有作答', '学生没有写任何内容', '无手写内容'):
    check('整份没写：%s' % w, grader._nothing(w))
for w in ('(1) 民营手工业 (2) 没写', '7', '-1/2', 'x=2', '解', '没写完', '无', '略', '12', '17', '(1) 12', '①②', '√2', '第3题 5', '没写出来的原因是'):
    check('写了东西：%s' % w, not grader._nothing(w, labels=w != '①②'), grader._nothing(w))
check('没有答题图：说没拿到图', raises(lambda: grader.grade(conf, P, []), 'bad') is not None)
check('答题图是坏的：说打不开', raises(lambda: grader.grade(conf, P, [b'xx']), 'bad') is not None)
rules = dict(P, extra='意思对就给分', rules=[{'id': '1', 'text': '只写“经济发展”不给分', 'at': '', 'n': 1}])
grade(rules, pt(4, 4))
check('老师的要求、补充的规则都告诉 AI', '意思对就给分' in ai.hits[0][1] and '只写“经济发展”不给分' in ai.hits[0][1])

# ======================= 填空 =======================
B = q_of('blanks', fake_ai.BLANKS, full=15)
bl = lambda *reads: {'blanks': [{'no': n, 'read': x, 'crossed': '', 'unclear': False} for n, x in zip(('12', '13', '14'), reads)]}  # noqa: E731
r = grade(B, bl('1 或 -2', '[45°,135°]', '7'))
check('填空：全对', r['score'] == 15 and not r['review'], r)
check('填空：提示词里没有标准答案', '45°,135' not in ai.hits[0][1] and '[π/4' not in ai.hits[0][1])
check('填空：少写一个值算错', grade(B, bl('1', '[45°,135°]', '7'))['score'] == 10)
check('填空：没写算错', grade(B, bl('1 或 -2', '', '7'))['score'] == 10)
r = grade(B, bl('1 或 ?', '[45°,135°]', '7'))
check('填空：有看不清的字，停下来让老师看，不再问 AI', r['score'] is None and '12' in r['review'] and ai.count('second') == 0, (r['score'], r['review']))
r = grade(B, bl('1 或 -2', '[45°,135°]', '5+2'))
check('填空：程序定不下来的（没算完），请 AI 对着答案看一次', ai.count('second') == 1 and r['score'] == 15, (ai.count('second'), r['score']))
for name, shape in (('直接一个数组', [{'no': '12', 'read': '1或-2'}, {'no': '13', 'read': '[π/4,3π/4]'}, {'no': '14', 'read': '7'}]), ('题号当键', {'12': '1或-2', '13': '[π/4,3π/4]', '14': '7'}), ('多包一层', {'result': {'blanks': bl('1或-2', '[π/4,3π/4]', '7')['blanks']}}),
                    ('题号写成“第12题”', {'blanks': [{'no': '第12题', 'read': '1或-2'}, {'no': '第13题', 'read': '[π/4,3π/4]'}, {'no': '第14题', 'read': '7'}]}), ('读到的是数组', {'blanks': [{'no': '12', 'read': ['1', '-2']}, {'no': '13', 'read': '[π/4,3π/4]'}, {'no': '14', 'read': '7'}]})):
    r = grade(B, shape)
    check('填空：AI 写成“%s”也认' % name, r['score'] == 15, r['score'])
r = grade(B, {'blanks': [{'no': '12', 'read': '1或-2'}]}, bl('1或-2', '[π/4,3π/4]', '7'))
check('填空：少抄了一个空，再要一次', r['score'] == 15 and len(ai.hits) == 2)
two = bl('1 或 -2', '[45°,135°]', '7或8')
two['blanks'][2]['unclear'] = True
r = grade(B, two)
check('填空：写了两个答案、AI 分不出哪个是最后的，停下来让老师看，不再问 AI', r['score'] is None and '14' in r['review'] and '看不太清' in r['review'] and ai.count('second') == 0, (r['score'], r['review']))
two['blanks'][2]['read'] = '7'
r = grade(B, two)
check('填空：AI 说看不太清、但是读得出来的，照判，写明', r['score'] == 15 and '看不太清' in r['rows'][2]['why'] and not r['review'], r['rows'][2])
Z = q_of('blanks', [{'part': '(1)', 'answers': ["How old are you?"], 'score': 2}], full=2)
r = grade(Z, {'blanks': [{'no': '(1)', 'read': 'How old are you?'}]})
check('填空：答案本来就有问号的，不当成看不清', r['score'] == 2 and not r['review'], r)
fresh()
ai.say('blanks', {'blanks': [{'no': '(1)', 'read': 'How are you?'}]})
ai.say('second', {'items': [{'id': 1, 'ok': False, 'why': '少了 old'}]})
r = grader.grade(conf, Z, [PIC])
check('填空：…写得不一样的，请 AI 判', r['score'] == 0 and not r['review'], r)
r = blank(B, [SEEN], bl('', '', ''))
check('填空：三个空都没写，核对过才算 0 分', r['score'] == 0 and not r['review'] and ai.count('sure') == 1, r)
r = blank(B, [WROTE], bl('', '', ''))
check('填空：…再看又说写了，请老师看', r['score'] == 0 and '解：设' in r['review'], r)
r = blank(B, [LOST], '{"error":"看不到答题图"}', bl('1或-2', '[π/4,3π/4]', '7'))
check('填空：看不到图，重新发一次', r['score'] == 15 and ai.count('blanks') == 2, r)
r = blank(B, [SEEN], '{"error":"看不到答题图"}')
check('填空：说看不到图、其实是白卷，0 分', r['score'] == 0 and [x['read'] for x in r['rows']] == ['', '', ''] and [x['part'] for x in r['rows']] == ['12', '13', '14'], r)
r = blank(B, [WROTE], bl('?', '?', '?'))
check('填空：全看不清（图送到了），请老师看', r['score'] is None and '看不清' in r['review'], r)
r = grade(B, bl('7', '', ''))
check('填空：只写了一个数，不算没写，不多问', r['score'] == 0 and ai.count('sure') == 0, r)
W = q_of('blanks', [{'part': '(1)', 'answers': ['李白'], 'score': 2}], full=2)
fresh()
ai.say('blanks', {'blanks': [{'no': '(1)', 'read': '诗仙李白'}]})
ai.say('second', {'items': [{'id': 1, 'ok': False, 'why': '多写了'}]})
r = grader.grade(conf, W, [PIC])
check('填空：文字答案不一样的，请 AI 判，AI 说错就错', r['score'] == 0 and r['rows'][0]['why'], r)

# ======================= 按等级 =======================
L = q_of('levels', levels=[{'name': '一类文', 'min': 53, 'max': 60, 'what': 'a'}, {'name': '二类文', 'min': 45, 'max': 52, 'what': 'b'}, {'name': '三类文', 'min': 36, 'max': 44, 'what': 'c'}, {'name': '四类文', 'min': 0, 'max': 35, 'what': 'd'}], full=60,
         essay=questions.clean_essay({'words': {'full': 800, 'per': 50, 'minus': 1, 'cap': 42}, 'typo': {'each': 1, 'max': 5}, 'title': 2, 'unfinished': 40, 'floor': 40, 'neat': {'good': 1, 'bad': -1, 'mess': -1}}), no='作文')
d0 = {'title': '走慢一点', 'finished': True, 'handwriting': '工整', 'erasures': '少', 'level': '二类文', 'base': 48, 'deduct': [], 'score': 48, 'typos': [], 'abnormal': ''}
for name, kw, words, want in (
        ('基准分就是总分', {}, 850, 48), ('错别字扣分不超过上限', {'deduct': [{'item': '错别字', 'points': 9}]}, 850, 43), ('没写标题扣 2 分', {'deduct': [{'item': '没写标题', 'points': 2}]}, 850, 46),
        ('不够字数：封顶，再多扣也不重复', {}, 790, 42), ('基准分不高、不够字数：每少 50 字扣 1 分', {'base': 44, 'level': '三类文'}, 690, 41), ('没写完：最高 40 分', {'finished': False}, 850, 40), ('字迹潦草、涂改多各扣 1 分', {'handwriting': '潦草', 'erasures': '多'}, 850, 46),
        ('字迹优美加 1 分', {'handwriting': '优美'}, 850, 49), ('符合题意的，小扣分不扣到 40 以下', {'base': 41, 'level': '三类文', 'deduct': [{'item': '错别字', 'points': 5}]}, 850, 40), ('AI 自己扣了字数、卷面：不算（程序来算）', {'deduct': [{'item': '字数不足', 'points': 6}, {'item': '卷面', 'points': 2}]}, 850, 48),
        ('基准分超出这一档：按这一档的分数段算', {'base': 58}, 850, 52), ('没写 base：用总分加回扣分', {'base': None, 'score': 46, 'deduct': [{'item': '错别字', 'points': 2}]}, 850, 46), ('档次写法不一样也对得上', {'level': '二类', 'base': 48}, 850, 48),
        ('空白卷 0 分', {'abnormal': '空白卷，未作答', 'base': 30, 'level': '四类文'}, 0, 0)):
    d = dict(d0, **kw)
    r = grader.essay_score(L, d, '字' * words)
    check('作文：' + name, r['score'] == want, (r['score'], r['notes']))
check('作文：AI 认为有异常，要老师看', grader.essay_score(L, dict(d0, abnormal='像是抄了阅读材料'), '字' * 850)['flags'])
check('作文：只是没写完、字数少，不算异常', not grader.essay_score(L, dict(d0, abnormal='没写完，字数不足'), '字' * 850)['flags'])
check('数字数：标题不算，标点算', grader.count_words('走慢一点\n　　春天来了。\n花开了。', '走慢一点') == 9, grader.count_words('走慢一点\n　　春天来了。\n花开了。', '走慢一点'))
r = grade(L, '【全文】\n走慢一点\n%s\n【评分】\n%s' % ('字' * 820, json.dumps(d0, ensure_ascii=False)))
check('作文：先抄全文再评分，两段都读得出来', r['score'] == 48 and r['text'].startswith('走慢一点') and r['level'] == '二类文' and r['essay']['words'] == 820, (r['score'], r['level'], r['essay']))
for ab in ('图片缺失，无法辨认作答', '未接收到答题图片，无法辨认学生作答', '看不到答题图'):
    r = blank(L, [LOST, LOST], *['【全文】\n【评分】\n' + json.dumps(dict(d0, base=0, level='四类文', abnormal=ab), ensure_ascii=False)] * 2)
    check('作文：图丢了（%s），不会当成空白卷给 0 分' % ab, isinstance(r, aicall.AIError) and r.kind == 'net', r)
r = blank(L, [SEEN], '【全文】\n\n【评分】\n' + json.dumps(dict(d0, base=0, level='四类文', abnormal='空白卷'), ensure_ascii=False))
check('作文：真的空白卷，核对过给 0 分', r['score'] == 0 and not r['review'] and ai.count('sure') == 1, r)
r = blank(L, [SEEN], '【全文】\n\n【评分】\n' + json.dumps(dict(d0, base=0, level='四类文', abnormal='看不到答题图'), ensure_ascii=False))
check('作文：说看不到图、其实是白卷，0 分', r['score'] == 0 and r['level'] == '四类文' and r['essay']['words'] == 0, r)
check('作文：“字迹潦草，无法辨认作答”不是空白卷，要老师看', (lambda r: r['flags'] and not r['blank'])(grader.essay_score(L, dict(d0, abnormal='字迹潦草，无法辨认作答'), '字' * 30)))
check('作文：“通篇无文字”是空白卷', grader.essay_score(L, dict(d0, abnormal='通篇无文字'), '')['blank'])
r = grade(L, '【评分】\n' + json.dumps(d0, ensure_ascii=False), '【全文】\n走慢一点\n%s\n【评分】\n%s' % ('字' * 820, json.dumps(d0, ensure_ascii=False)))
check('作文：忘了抄全文（字数就没法算），再要一次', r['score'] == 48 and r['essay']['words'] == 820 and ai.count('levels') == 2, r)
grader.random = real_rand
r = grade(q_of('levels', levels=fake_ai.LEVELS19), '【全文】\n论题：……\n【评分】\n{"level":"二等","base":8,"deduct":[],"score":8,"comment":"还行"}')
check('论述题：没有加减分的等级题', r['score'] == 8 and r['comment'] == '还行', r)

# ======================= 认题、整理、归纳 =======================
fresh()
ai.say('find', {'exam': '期中', 'questions': [{'no': '第17题', 'type': '材料题', 'full': '12分', 'brief': 'x', 'spots': [{'page': 1, 'top': 100, 'bottom': 500, 'left': 50, 'right': 950}, {'page': 9, 'top': 0, 'bottom': 10}]}, {'no': '18.', 'type': '', 'full': None, 'spots': [{'page': 2, 'top': 0.1, 'bottom': 0.5}]}], 'note': ''})
r = prepare.recognize(conf, [fake_ai.data_url(PIC)] * 2)
check('认题：题号、满分、位置（0～1000 和 0～1 两种写法）都读对', [x['no'] for x in r['questions']] == ['17', '18'] and r['questions'][0]['full'] == 12 and r['questions'][1]['full'] is None and r['questions'][0]['spots'] == [{'page': 1, 'rect': [0.05, 0.1, 0.95, 0.5]}]
      and r['questions'][1]['spots'][0]['rect'][1:] == [0.1, 1.0, 0.5], r)
fresh()
ai.say('find', {'exam': '', 'questions': [], 'note': '这是成绩单'})
check('认题：里面没有题，告诉老师是什么', prepare.recognize(conf, [fake_ai.data_url(PIC)])['note'] == '这是成绩单')
fresh()
ai.say('table', {'kind': 'points', 'full': 12, 'answer': 'A', 'rows': [{'part': '(1)', 'text': '要点', 'points': '4分', 'partial': 'true'}, {'part': '', 'what': '', 'score': 2}, {'no': '(2)', 'what': '要点二', 'score': 8, 'unsure': '分值没标'}], 'extra': '意思对就给', 'told': ''})
q = q_of('points', text='题')
r = prepare.structure(conf, q, '答案', [], [])
check('整理：字段名写法不一样也认，空行去掉', [(x['part'], x['what'], x['score'], x['partial']) for x in r['rows']] == [('(1)', '要点', 4, True), ('(2)', '要点二', 8, False)] and r['rows'][1]['unsure'] == '分值没标', r['rows'])
check('整理：记下答案是老师给的', r['by'] == 'teacher' and r['extra'] == '意思对就给')
r = prepare.structure(conf, q, '', [], [])
check('没有答案：请 AI 自己拟，标明是 AI 拟的', r['by'] == 'ai' and '老师没有给答案' in ai.hits[-1][1] and any(x['unsure'] for x in r['rows']))
fresh()
ai.say('table', {'kind': 'levels', 'levels': []}, {'kind': 'levels', 'full': 12, 'answer': '', 'rows': [], 'levels': [{'name': '一等', 'min': 12, 'max': 10, 'what': 'x'}]})
r = prepare.structure(conf, q, '答案', [], [])
check('整理：等级表是空的，再要一次；上下限写反了换过来', len(ai.hits) == 2 and (r['levels'][0]['min'], r['levels'][0]['max']) == (10, 12), r['levels'])
fresh()
prepare.structure(conf, q, '答案', [], [], kind='blanks')
check('老师指定了批法：照老师的来', '老师已经定了：kind 写 "blanks"' in ai.hits[0][1])
fresh()
ai.say('rules', {'rules': [{'row': 2, 'text': '只写“经济发展”不给分', 'from': [4, '6']}, {'row': 0, 'text': '抄材料最多 2 分。', 'from': []}, {'row': 99, 'text': '越界的行', 'from': []}, {'text': ''}]})
r = prepare.suggest(conf, P, [{'n': 4, 'ai': 8, 'final': 4, 'rows': [], 'text': '', 'comment': '', 'note': '太笼统'}])
check('归纳：属于第几行、从哪几份看出来的', [x['row'] for x in r] == [P['rows'][1]['id'], '', ''] and r[0]['from'] == [4, 6] and r[1]['text'] == '抄材料最多 2 分。', r)
check('归纳：老师写的原因告诉 AI', '太笼统' in ai.hits[0][1])
aicall._sleep = real_sleep
ai.stop()

# ======================= 读文件 =======================
from PIL import Image  # noqa: E402


def img(fmt, size=(300, 200), mode='RGB', **kw):
    b = io.BytesIO()
    Image.new(mode, size, 'white').save(b, fmt, **kw)
    return b.getvalue()


for fmt, name in (('PNG', 'a.png'), ('JPEG', 'a.jpg'), ('WEBP', 'a.webp'), ('BMP', 'a.bmp'), ('GIF', 'a.gif'), ('TIFF', 'a.tif')):
    r = docfiles.read(name, img(fmt))
    check('读图：' + name, len(r['pages']) == 1 and r['pages'][0].size == (300, 200))
check('读图：太大的缩小', max(docfiles.read('a.jpg', img('JPEG', (5000, 3000)))['pages'][0].size) == docfiles.MAX_SIDE)
ex = Image.Exif()
ex[0x0112] = 6
b = io.BytesIO()
Image.new('RGB', (300, 200), 'white').save(b, 'JPEG', exif=ex)
check('读图：手机照片按拍的方向转正', docfiles.read('a.jpg', b.getvalue())['pages'][0].size == (200, 300))
check('读图：透明底铺成白的', docfiles.read('a.png', img('PNG', mode='RGBA'))['pages'][0].convert('RGB').getpixel((5, 5)) == (255, 255, 255))
b = io.BytesIO()
Image.new('RGB', (300, 400), 'white').save(b, 'TIFF', save_all=True, append_images=[Image.new('RGB', (300, 400), 'white')])
check('读图：几页的 TIFF', len(docfiles.read('a.tif', b.getvalue())['pages']) == 2)
for enc in ('utf-8', 'utf-8-sig', 'gb18030', 'utf-16'):
    check('读文本：' + enc, docfiles.read('a.txt', '参考答案：民营'.encode(enc))['text'] == '参考答案：民营')
b = io.BytesIO()
Image.new('RGB', (800, 1100), 'white').save(b, 'PDF', save_all=True, append_images=[Image.new('RGB', (800, 1100), 'white')] * 2)
r = docfiles.read('卷子.pdf', b.getvalue())
check('读 PDF：三页都画出来，够清楚', len(r['pages']) == 3 and max(r['pages'][0].size) >= 1600, [p.size for p in r['pages']])
W1 = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
doc = '<w:document %s><w:body><w:p><w:r><w:t>17．（12 分）</w:t></w:r></w:p><w:p><w:r><w:t>求 </w:t></w:r><m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:rad><m:deg/><m:e><m:r><m:t>2</m:t></m:r></m:e></m:rad></m:den></m:f></m:oMath></w:p>' % W1 \
      + '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>年份</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>产量</w:t></w:r></w:p></w:tc></w:tr></w:tbl><w:p><w:r><a:blip r:embed="rId1"/></w:r></w:p></w:body></w:document>'
b = io.BytesIO()
with zipfile.ZipFile(b, 'w') as z:
    z.writestr('word/document.xml', doc)
    z.writestr('word/_rels/document.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="media/i.png"/></Relationships>')
    z.writestr('word/media/i.png', img('PNG'))
r = docfiles.read('题.docx', b.getvalue())
check('读 Word：文字、公式、表格、图', '17．（12 分）' in r['text'] and '1/√2' in r['text'].replace('(', '').replace(')', '') and '年份 | 产量' in r['text'] and len(r['pages']) == 1, r['text'])
check('读 Word：后缀名写错了也认得出', len(docfiles.read('题.zip', b.getvalue())['text']) > 5)
for name, data, word in (('a.doc', b'\xd0\xcf\x11\xe0abc', '另存为'), ('a.pptx', b'PK\x03\x04xx', '截图'), ('a.png', b'not an image', '打不开'), ('a.jpg', b'', '空的'), ('a.pdf', b'%PDF-1.4 broken', '打不开'), ('a.docx', b'PK\x03\x04broken', '打不开'), ('a.rtf', b'{\\rtf1}', '另存为')):
    try:
        docfiles.read(name, data)
        got = '没报错'
    except docfiles.Unreadable as e:
        got = str(e)
    check('读不了的 %s：说清楚怎么办' % name, word in got, got)

# ======================= 题目的存取 =======================
root = tempfile.mkdtemp(prefix='yj_q_')
try:
    st = questions.Store(root)
    q = st.put(questions.blank('zhixue'))
    check('新建的题：还差什么说得清楚', [x[0] for x in questions.problems(q)] == ['text', 'full', 'rows'])
    st.patch(q['id'], {'no': '17', 'full': '12分', 'text': '题目', 'kind': 'points', 'rows': [{'what': '甲', 'score': '4 分'}, {'what': '乙', 'score': 'abc'}], 'id': 'q-hack', 'dealt': {'x': 1}})
    q = st.get(q['id'])
    check('改字段：写法清理过，不该改的改不了', q['full'] == 12 and q['rows'][0]['score'] == 4 and q['rows'][1]['score'] == 0 and q['dealt'] == {}, q['rows'])
    check('分值没写：提醒第几行', any('第 2 行还没写分值' in x[1] for x in questions.problems(q)), questions.problems(q))
    st.patch(q['id'], {'rows': [{'what': '甲', 'score': 4}, {'what': '乙', 'score': 7}]})
    check('合计和满分不一致：提醒', any(x[0] == 'sum' for x in questions.problems(st.get(q['id']))))
    v = st.get(q['id'])['ver']
    st.patch(q['id'], {'exam': '期中'})
    check('改考试名不算换标准（版本不变），改给分点算', st.get(q['id'])['ver'] == v)
    st.patch(q['id'], {'rows': [{'what': '甲', 'score': 4}, {'what': '乙', 'score': 8}]})
    check('…改给分点：版本加一，可以开始了', st.get(q['id'])['ver'] == v + 1 and questions.problems(st.get(q['id'])) == [])
    p = st.add_image(q['id'], Image.new('RGB', (40, 30)))
    p2 = st.add_image(q['id'], Image.new('RGB', (50, 30)))
    check('图：存得下、名字不重复', st.path(q['id'], p['f']) and p['f'] != p2['f'])
    check('图：名字里带 .. 的、别的文件夹的一概不给', st.path(q['id'], '../x.jpg') is None and st.path('..', p['f']) is None and st.path(q['id'], '题目.json') is None)
    st.drop_images(q['id'], [p])
    check('图：删得掉', st.path(q['id'], p['f']) is None)
    st2 = questions.Store(root)
    check('关了再开：都还在', st2.get(q['id'])['rows'][1]['score'] == 8 and st2.get(q['id'])['text'] == '题目')
    f = os.path.join(root, '题目', q['id'], '题目.json')
    with open(f, encoding='utf-8') as fh:
        d = json.load(fh)
    d.update(rows='坏了', answer=None, bind='x', notes=[], ver='a', full='abc')
    with open(f, 'w', encoding='utf-8') as fh:
        json.dump(d, fh)
    q3 = questions.Store(root).get(q['id'])
    check('文件被改坏了：照样打得开，坏的当没有', q3['rows'] == [] and q3['answer']['text'] == '' and q3['bind'] == [] and q3['full'] is None and q3['ver'] == 1, q3)
    with open(f, 'w', encoding='utf-8') as fh:
        fh.write('{坏的')
    check('文件整个坏了：跳过它，别的不受影响', questions.Store(root).get(q['id']) is None)
    st.remove(q['id'])
    check('删题：文件夹也没了', not os.path.exists(os.path.dirname(f)))
    for no, want in (('17', '17 题'), ('12～14', '12～14 题'), ('三', '三 题'), ('作文', '作文'), ('', '没写题号'), ('23写作', '23写作')):
        check('称呼：%s → %s' % (no, want), questions.label({'no': no}) == want)
    for v, want in (('12', 12), ('1.5', 1.5), ('12 分', 12), ('', None), ('abc', None), (-1, None), (True, None), (float('nan'), None)):
        check('分数：%r' % (v,), questions.number(v) == want and type(questions.number(v)) is type(want), questions.number(v))
finally:
    shutil.rmtree(root, ignore_errors=True)

print('\n%s' % ('全部通过' if not bad else '有 %d 项没通过' % bad))
sys.exit(1 if bad else 0)
