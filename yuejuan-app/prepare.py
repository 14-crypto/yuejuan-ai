# -*- coding: utf-8 -*-
r"""
阅卷之前请 AI 帮老师干的活：认题目、整理给分表（没有答案的先拟一份）、看过几份卷子以后归纳规则。
每个函数发一次请求，把 AI 写的整理成 questions.py 里那样的数据；AI 认错、写错都有可能，所以结果都摆在界面上让老师核对、修改。
"""
import json
import re

import aicall
import questions
from aicall import Bad, num, s, yes

JSON_RULE = '只输出一个 JSON 对象，不要输出别的文字。JSON 字符串里需要引号时用中文引号“”，不要用英文双引号；数学式子用普通文字写（分数 a/b、根号 √()、次方 x^2、希腊字母 π α θ），不要用 LaTeX。'
CHOICE = re.compile('选择|判断')


def _images(urls, what):
    """图片前面说一声是什么，模型才不会弄混"""
    return ([aicall.text('%s，一共 %d 张：' % (what, len(urls)))] + [aicall.image(u) for u in urls]) if urls else []


# ======================= 认题目 =======================
def recognize(conf, urls, text='', **kw):
    """放进来的图（或文字）里有哪些题。返回 {'exam', 'questions': [{no, type, full, brief, spots: [{page, top, bottom}], text}], 'note'}"""
    n = len(urls)
    prompt = '''一位老师把要批改的题目放了进来%s。请把里面的每一道大题认出来，给老师挑要改哪道。

【要求】
1. 一道大题算一项，题号照印的写（比如 17、三、22；作文题没有题号就写“作文”）。大题下面的 (1)(2)(3) 小问不拆开。
2. 连着的几道选择题、判断题合成一项，题号写成“1～16”。连着的几道填空题，如果是一起给分的（比如“12～14 题，每题 5 分”），也合成一项。
3. type 写题型，从这里面挑：选择题、填空题、解答题、材料分析题、简答题、阅读题、默写题、翻译题、作文、论述题、实验题、计算题、证明题、其他。
4. full 写这道题的满分（合并的写合计）。没有印分数就写 null，不要猜。
%s5. brief 用 20 个字以内说这道题考什么，方便老师认出来。
6. exam 写印着的考试名称（比如“2026～2027 学年高一上学期期中考试 历史”）；没有就写空字符串，不要编。
7. text：如果一共只认出一道题，就把这道题的题目（材料、设问、注释、分值都要）照原样完整抄下来，分段照原样；认出来不止一道的，text 都写空字符串。有图形、表格的地方写“［图］”，表格能写成文字的写成文字。
8. 如果里面根本没有题目（比如是答案、成绩单、学生的答卷），questions 写空数组，note 里用一句话告诉老师里面是什么。

【输出格式】%s
{"exam":"","questions":[{"no":"17","type":"材料分析题","full":12,%s"brief":"明代江南手工业的变化和原因","text":""}],"note":""}''' % (
        '（%d 张图，按顺序看，一道题可能跨两张图）' % n if n else '', '' if not n else
        '   spots 写这道题在图上的位置：page 是第几张图（从 1 开始），top、bottom 是它在那张图里的上下位置，用 0～1000 的数（0 是最上边、1000 是最下边），left、right 同样是左右位置。'
        '跨了几张图、几栏的，每一段写一项。位置宁可框大一点，不要漏掉题目的内容。\n', JSON_RULE,
        '"spots":[{"page":1,"top":120,"bottom":560,"left":60,"right":940}],' if n else '')
    content = [aicall.text(prompt)]
    if text:
        content.append(aicall.text('【老师放进来的文字】\n' + text[:20000]))
    content += _images(urls, '老师放进来的图')

    def parse(out):
        d = aicall.obj(out)
        qs = d.get('questions')
        if not isinstance(qs, list):
            raise Bad('缺少 questions')
        found = []
        for q in qs:
            if not isinstance(q, dict):
                continue
            spots = []
            for p in q.get('spots') if isinstance(q.get('spots'), list) else []:
                if not isinstance(p, dict):
                    continue
                pg, box = num(p.get('page')), [num(p.get(k)) for k in ('left', 'top', 'right', 'bottom')]
                if pg is None or not 1 <= pg <= n or box[1] is None or box[3] is None:
                    continue
                k = 1000.0 if max(x for x in box if x is not None) > 1.5 else 1.0        # 有的模型写 0～1
                l, t, r, b = [0 if x is None else min(1.0, max(0.0, x / k)) for x in box]
                r = 1.0 if box[2] is None or r <= l + 0.05 else r
                if b - t >= 0.01:
                    spots.append({'page': int(pg), 'rect': [round(x, 4) for x in (l if r > l else 0.0, t, r, b)]})
            full = num(q.get('full'))
            found.append({'no': s(q.get('no'), 20).strip('第题.．、 '), 'type': s(q.get('type'), 12) or '其他', 'full': full if full and 0 < full <= 300 else None,
                          'brief': s(q.get('brief'), 40), 'spots': spots, 'text': s(q.get('text'), 20000)})
        if not found and not s(d.get('note')):
            raise Bad('一道题也没认出来，也没有说明原因')
        if len(found) != 1:
            for q in found:
                q['text'] = ''
        return {'exam': s(d.get('exam'), 60), 'questions': found[:60], 'note': s(d.get('note'), 200)}
    return aicall.ask(conf, content, parse, max_tokens=12000, timeout=240, **kw)


def transcribe(conf, no, urls, text='', **kw):
    """把一道题的题目完整抄下来。返回 {'text', 'full', 'figure', 'unsure': [...]}"""
    prompt = '''图片里有第 %s 题（可能还有别的题，只管这一道）。请把这道题的题目照原样完整抄下来，批改的时候要用。

【要求】
1. 题干、材料、每个小问、分值、注释都要抄，分段照原样；不要解题，不要改写，不要省略。
2. 有图形的地方写“［图］”，后面用括号简单说一句图上是什么；表格写成一行一行的文字。
3. 看不清的字用 □ 代替，并在 unsure 里说明是哪里。
4. full 写这道题的满分，没有印就写 null。
5. figure：题目里有没有离了图就看不懂的图形、图表、示意图，有写 true，没有写 false。

【输出格式】%s
{"text":"题目全文","full":12,"figure":false,"unsure":[]}''' % (no, JSON_RULE)
    content = [aicall.text(prompt)]
    if text:
        content.append(aicall.text('【老师放进来的文字】\n' + text[:20000]))
    content += _images(urls, '题目的图')

    def parse(out):
        d = aicall.obj(out)
        t = s(d.get('text'), 20000)
        if not t:
            raise Bad('text 是空的')
        full = num(d.get('full'))
        return {'text': t, 'full': full if full and 0 < full <= 300 else None, 'figure': yes(d.get('figure')) is True,
                'unsure': [s(x, 100) for x in d.get('unsure') or [] if s(x)][:6] if isinstance(d.get('unsure'), list) else []}
    return aicall.ask(conf, content, parse, max_tokens=12000, timeout=240, **kw)


# ======================= 整理给分表 =======================
KIND_GUIDE = '''【批法】先判断这道题该怎么批，kind 三选一：
- "blanks"：填空、默写、一两个词或一个数就答完的，一个空一个空地看，每个空只有对和错。
- "points"：解答题、计算题、证明题、材料分析题、简答题、翻译题、实验题这些，一个给分点一个给分点地看，答到了给分。
- "levels"：作文、开放论述这些，先看整体属于哪一档，再在那一档的分数段里给分。'''

ROWS_GUIDE = '''【给分表怎么写】
kind 是 "blanks" 时，rows 一行一个空：
- part 写空的编号（12、13，或者 ①②，照题目上的写）；score 写这个空的分值。
- answers 写认可的答案，标准写法放第一个；同一个答案还有别的写法也都算对的（1/2 和 0.5、[π/4,3π/4] 和 [45°,135°]），都列上。
- every：一个空里本来就要写出几个值（比如“-1 或 -1/2”两个值都要有），把每个值各写成 answers 的一项，every 写 true；其余写 false。
- note 写老师交代过的：什么写法算、什么写法不算（比如“没化简不给分”“写成不等式不算”）；没有就空着，不要自己编规定。

kind 是 "points" 时，rows 一行一个给分点：
- part 写它属于哪个小问，比如 (1)、(2)①；没有小问就空着。
- what 写答到什么给分，用参考答案里的原话，写具体，让人一看就知道学生写了什么算、没写什么不算。
- score 写这个给分点的分值。参考答案里标了分的照标的来；没有标的，按满分和各小问的分值合理分配。
- partial：这个给分点可以给一部分分的（比如“答到一点 2 分，答出四点即可”）写 true，并在 note 里写清楚怎么给；要么全给要么不给的写 false。
- 几个要点任意答几个就给满的，写成一行：what 里一个要点写一行（用换行隔开），partial 写 true，note 里写“答到一点几分，最多几分”。
- note 写意思相近也算对的说法、明确不算的说法（参考答案里有的才写，不要自己编）。
- answers：只有计算题、解答题的“最后结果”才写（一个数、一个式子、一个区间），写了就由程序核对学生的结果；过程、文字要点都写空数组。

kind 是 "levels" 时，rows 写空数组，levels 从高到低一行一档：
- name 写这一档叫什么（一类文、二等……），min、max 写分数段，what 写什么样的卷子属于这一档（评分标准里的原话）。
- essay 写能由程序算的加减分（评分标准里有的才写，没有的不写）：words 是字数要求 {"full":不少于多少字,"per":每少多少字,"minus":扣几分}，typo 是错别字 {"each":每个扣几分,"max":最多扣几分}，title 是没写标题（缺标题）扣几分，unfinished 是没写完（未完篇）的最高几分。例如 {"words":{"full":800,"per":50,"minus":1},"typo":{"each":1,"max":5},"title":2,"unfinished":40}。写进 essay 的，extra 里不用再写。'''


def structure(conf, q, answer_text, answer_urls, question_urls, kind='', **kw):
    """把老师放的答案整理成给分表；answer 是空的就请 AI 自己做一遍题、先拟一份。
    返回 {'kind', 'answer', 'rows', 'levels', 'essay', 'extra', 'full', 'told'}"""
    have = bool(answer_text.strip() or answer_urls)
    full = q.get('full')
    prompt = '''你在帮一位老师准备批改一道题。下面是题目%s。

【题目】%s题%s
%s

%s%s

%s

【别的】
- 每一行的 unsure：这一行你拿不准的（原件看不清、答案和题目对不上、分值没有标是你分配的、这条规定是你补的），用一句话说明哪里要老师核对；拿得准的写空字符串。不要每一行都写。
- extra 写整道题通用的要求（比如“意思对就给分”“史实错误不给分”“缺单位扣 1 分”），参考答案、评分标准里有的才写；没有就空着。
- answer：把这道题的参考答案照原样抄下来（原件里还有别的题的，只抄这一道），批改的时候要参考。
- full 写这道题的满分；rows 的 score 加起来必须等于满分（kind 是 levels 时，最高一档的 max 等于满分）。
- told：有什么一定要提醒老师的，用一两句话写；没有就空着。

【输出格式】%s
{"kind":"points","full":%s,"answer":"参考答案","rows":[{"part":"(1)","what":"答到什么给分","note":"","score":2,"partial":false,"answers":[],"every":false,"unsure":""}],"levels":[],"essay":{},"extra":"","told":""}
kind 是 levels 时：rows 写 []，levels 写 [{"name":"一类文","min":54,"max":60,"what":"……","unsure":""}]。''' % (
        '，和老师给的参考答案、评分细则（可能是图片，里面可能还有别的题的答案，只看这一道的）' if have else '。老师没有给答案',
        '第 %s ' % q['no'] if q.get('no') else '', '，满分 %s 分' % questions.fmt(full) if full else '', q.get('text') or '（见图片）',
        KIND_GUIDE if not kind else '【批法】老师已经定了：kind 写 "%s"（%s）。' % (kind, questions.KIND_NAMES[kind]),
        '' if have else '\n\n【没有答案怎么办】请你先认真把这道题做一遍，拟一份参考答案和给分表。你拟的不一定对，拿不准的地方一定要在 unsure 里写清楚，老师会逐条核对。',
        ROWS_GUIDE, JSON_RULE, questions.fmt(full) if full else 12)
    content = [aicall.text(prompt)] + _images(question_urls, '题目的图')
    if answer_text.strip():
        content.append(aicall.text('【老师给的参考答案、评分细则】\n' + answer_text.strip()[:20000]))
    content += _images(answer_urls, '老师给的参考答案、评分细则')

    def parse(out):
        d = aicall.obj(out)
        k = s(d.get('kind'), 10)
        k = kind or (k if k in questions.KINDS else 'levels' if d.get('levels') and not d.get('rows') else 'points')
        rows, levels = [], []
        for r in d.get('rows') if isinstance(d.get('rows'), list) else []:
            if not isinstance(r, dict):
                continue
            ans = r.get('answers', r.get('answer'))
            ans = [s(x, 200) for x in (ans if isinstance(ans, list) else [ans] if ans else []) if s(x)]
            what = s(r.get('what', r.get('text')), 1500)
            if k == 'blanks' and not ans and what:
                ans, what = [what], ''
            rows.append({'part': s(r.get('part', r.get('no')), 30), 'what': what, 'note': s(r.get('note'), 1500), 'score': num(r.get('score', r.get('points'))) or 0,
                         'partial': yes(r.get('partial')) is True, 'answers': ans, 'every': yes(r.get('every')) is True and len(ans) > 1, 'unsure': s(r.get('unsure'), 200)})
        for r in d.get('levels') if isinstance(d.get('levels'), list) else []:
            if isinstance(r, dict):
                levels.append({'name': s(r.get('name'), 30), 'min': num(r.get('min')), 'max': num(r.get('max')), 'what': s(r.get('what'), 2000), 'unsure': s(r.get('unsure'), 200)})
        rows, levels = questions.clean_rows(rows), questions.clean_levels(levels)
        if k == 'levels':
            if not levels:
                raise Bad('kind 是 levels，但 levels 是空的')
            rows = []
        else:
            rows = [r for r in rows if r['what'] or r['answers']]
            if not rows:
                raise Bad('rows 是空的')
            levels = []
        f = num(d.get('full'))
        return {'kind': k, 'answer': s(d.get('answer'), 20000), 'rows': rows, 'levels': levels, 'essay': questions.clean_essay(d.get('essay')) if k == 'levels' else {},
                'extra': s(d.get('extra'), 3000), 'full': f if f and 0 < f <= 300 else None, 'told': s(d.get('told'), 300), 'by': 'teacher' if have else 'ai'}
    return aicall.ask(conf, content, parse, max_tokens=16000, timeout=300, **kw)


# ======================= 看过几份以后，归纳规则 =======================
def table_text(q):
    """给分表写成文字（给 AI 看的）"""
    if q['kind'] == 'levels':
        return '\n'.join('%s（%s～%s 分）：%s' % (x['name'], questions.fmt(x['min']), questions.fmt(x['max']), x['what']) for x in q['levels'])
    out = []
    for i, r in enumerate(q['rows'], 1):
        what = r['what'] or '；'.join(r['answers'])
        out.append('%d（%s%s 分%s）%s%s' % (i, r['part'] + '，' if r['part'] else '', questions.fmt(r['score']), '，可以给一部分' if r['partial'] else '', what,
                                         '。补充：' + r['note'] if r['note'] else ''))
    return '\n'.join(out)


def suggest(conf, q, papers, **kw):
    """papers：老师改过分的几份 [{'n': 第几份, 'ai', 'final', 'rows': [{'n','got','why'}], 'text', 'comment', 'note'}]。
    返回 [{'row': 行的 id 或 '', 'text': 加的一句话, 'from': [第几份]}]"""
    ps = []
    for p in papers:
        rows = '\n'.join('  %s：AI 给 %s 分%s' % (r['n'], questions.fmt(r['got']), '，理由：' + r['why'] if r['why'] else '') for r in p['rows'])
        ps.append('〖第 %s 份〗AI 一共给 %s 分，老师改成 %s 分%s\n学生写的：%s\nAI 逐项给的分：\n%s%s' % (
            p['n'], questions.fmt(p['ai']), questions.fmt(p['final']), '；老师说：' + p['note'] if p['note'] else '', (p['text'] or '（没有转写）')[:1500], rows,
            '\n  AI 的评语：' + p['comment'] if p['comment'] else ''))
    prompt = '''一位老师在用 AI 批改一道题。AI 批了几份以后，老师把其中几份的分数改了，说明 AI 掌握的给分尺度和老师不一样。请你对照这几份，想明白老师为什么这样改，归纳成可以写进评分标准的规则，让 AI 以后按老师的尺度批。

【题目】%s满分 %s 分
%s

【现在的给分表】
%s
%s%s
【老师改过分的几份】
%s

【要求】
1. 规则要写成以后每一份卷子都能照着判的一句话，具体、可操作：写清楚学生写了什么给、写了什么不给、给几分。不要写“要更严格一点”“注意审题”这种没法照着判的话。
2. 一条规则只说一件事，一共 1～4 条；能用一条说明白几份的，合成一条。
3. 只归纳这几份能看出来的，不要自己发挥；老师写了理由的，以老师的理由为准。看不出原因的那份不要硬编。
4. row 写这条规则补充在给分表的第几行（写数字）；不属于哪一行的（整道题通用的），写 0。
5. from 写这条规则是从哪几份看出来的（写第几份的数字）。

【输出格式】%s
{"rules":[{"row":2,"text":"只写“经济发展”不给分，要写出具体是农业、商品经济还是别的","from":[4]}]}
一条也归纳不出来，rules 写空数组。''' % ('第 %s 题，' % q['no'] if q.get('no') else '', questions.fmt(q.get('full')), (q.get('text') or '')[:4000], table_text(q),
                                     '\n【老师的要求】\n%s\n' % q['extra'] if q.get('extra') else '',
                                     '\n【已经补充过的规则】\n%s\n' % '\n'.join('- ' + r['text'] for r in q['rules']) if q.get('rules') else '', '\n\n'.join(ps), JSON_RULE)

    def parse(out):
        d = aicall.obj(out)
        if not isinstance(d.get('rules'), list):
            raise Bad('缺少 rules')
        got, ids = [], [r['id'] for r in (q['levels'] if q['kind'] == 'levels' else q['rows'])]
        for r in d['rules']:
            if not isinstance(r, dict) or not s(r.get('text')):
                continue
            n = num(r.get('row'))
            frm = [int(x) for x in (num(y) for y in (r.get('from') if isinstance(r.get('from'), list) else [])) if x is not None]
            got.append({'row': ids[int(n) - 1] if n and 1 <= n <= len(ids) and q['kind'] != 'levels' else '', 'text': s(r.get('text'), 400).strip('。 ') + '。', 'from': frm})
        return got[:6]
    return aicall.ask(conf, prompt, parse, max_tokens=8000, timeout=240, **kw)


def dumps(o):
    return json.dumps(o, ensure_ascii=False)
