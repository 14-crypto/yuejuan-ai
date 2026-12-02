# -*- coding: utf-8 -*-
r"""logstore.py（读阅卷日志）的单元测试：公式代码转成普通写法、坏掉的日志、成百上千份的记录有没有读错。不碰界面。
用法：python -X utf8 dev\test_logstore.py"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC  # noqa: E402
sys.path.insert(0, APP_SRC)
import fake_data  # noqa: E402
import logstore  # noqa: E402

bad = total = 0


def check(name, cond, detail=''):
    global bad, total
    total += 1
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (detail,)), flush=True)


CASES = [   # (AI 写的, 给人看的)
    (r'\frac{1}{2}', '1/2'), (r'-1或-\frac{1}{2}', '-1或-1/2'), (r'k=-1 或 k=-\frac{1}{2}', 'k=-1 或 k=-1/2'), (r'-\frac{1}{2}-1', '-1/2-1'),
    (r'-1\frac{1}{2}', '-1 1/2'), (r'2\frac{3}{4}', '2 3/4'),                       # 带分数：绝不能变成 -11/2、23/4
    (r'\frac{1}{2}x', '(1/2)x'), (r'x\frac{1}{2}', 'x(1/2)'), (r'\frac{1}{2}(x+1)', '(1/2)(x+1)'), (r'\frac{x+1}{2}', '(x+1)/2'), (r'\frac{1}{2x}', '1/(2x)'),
    (r'\frac{-1}{2}', '-1/2'), (r'\frac{\sqrt{3}}{2}', '√3/2'), (r'\dfrac{3}{4}', '3/4'), (r'[\frac{3}{4},1)', '[3/4,1)'),
    (r'2\sqrt{3}', '2√3'), (r'2+2\sqrt{2}', '2+2√2'), (r'\sqrt{a+b}', '√(a+b)'), (r'\sqrt{12}', '√12'),
    (r'\left[\frac{\pi}{4},\frac{3\pi}{4}\right]', '[π/4,3π/4]'), (r'\frac{2\sqrt{3}}{3}', '2√3/3'), (r'\frac{-3\pi}{4}', '-3π/4'), (r'\frac{1}{2\pi}', '1/(2π)'), (r'\frac{2\pi}{3}x', '(2π/3)x'),
    (r'\frac{1}{\frac{1}{2}}', '1/(1/2)'), (r'-|x-\frac{1}{2}|', '-|x-1/2|'),
    (r'(-\infty,-1]', '(-∞,-1]'), (r'x\geq 1', 'x≥ 1'), (r'A\cup B', 'A∪ B'), (r'\left(0,1\right)', '(0,1)'), (r'30^\circ', '30^°'), (r'x^2+\pi', 'x²+π'), (r'x^{2}\le4', 'x²≤4'),
    (r'$\frac{1}{2}$', '1/2'), (r'\{1,2\}', '{1,2}'), (r'\text{或}\pi', '或π'),
    (r'\foo{1}', r'\foo{1}'), (r'k=-\fr', r'k=-\fr'),                                # 认不出来的：留着原样，不乱猜
    ('x^2', 'x^2'), ('没有公式 $5', '没有公式 $5'), ('', ''), (None, None),              # 没有反斜杠的：一个字都不动
]


def main():
    for src, want in CASES:
        got = logstore.plain_math(src)
        check('公式 %s → %s' % (src, want), got == want, got)

    tmp = tempfile.mkdtemp(prefix='yj_logstore_')
    try:
        d = os.path.join(tmp, '只有实验')
        os.makedirs(d)
        e = {'id': '1|三-12', 'block': '三-12', 'blockLabel': '12~14', 'time': '2026-11-30 10:00:00', 'aiScore': 5, 'finalScore': 5, 'full': 15, 'review': r'13 空写的是 \frac{1}{2} 还是 2',
             'final': [{'no': '12', 'correct': True}], 'models': [{'label': 'A', 'reason': r'12：\sqrt{3} 对', 'blanks': [{'no': '12', 'read': r'-1或-\frac{1}{2}', 'correct': True, 'crossed': r'\frac{1}{3}', 'note': r'写成 \frac{1}{2}'}]}]}
        raw = json.dumps(e, ensure_ascii=False)
        p = os.path.join(d, 'ai2k12_log.jsonl')
        with open(p, 'wb') as f:
            f.write(raw.encode('utf-8') + b'\n' + b'\xff\xfe\x80 broken\n' + '{"id": "2|三-12", "models": "坏的格式", "aiScore": 1}\n{"没写完'.encode('utf-8'))
        st = logstore.LogStore(tmp)
        rs = st.records('ai2k12')
        check('坏的字节、写了一半的行：跳过，别的照常读出来', [r['id'] for r in rs] == ['2|三-12', '1|三-12'], [r['id'] for r in rs])
        check('格式不对的那一条：只影响它自己，写明读不出来', rs[0]['ai'] == 1 and '读不出来' in rs[0]['sections'][0][1], rs[0]['sections'])
        r = rs[1]
        text = json.dumps([r['items'], r['sections'], r['flag']], ensure_ascii=False)
        check('给分项、识别结果、说明、提醒里都是普通写法，没有公式代码', r['items'][0]['text'] == '-1或-1/2' and '\\\\' not in text and '√3' in text and '1/3' in text and '13 空写的是 1/2 还是 2' in r['flag'], text)
        check('日志文件本身一个字都没动', open(p, 'rb').read().startswith(raw.encode('utf-8')))
        sig = st.signature('ai2k12')
        with open(p, 'ab') as f:
            f.write(b'\n')
        check('日志文件变了，指纹就变', st.signature('ai2k12') != sig)
        fake_data.write(tmp)
        for k, n in fake_data.COUNTS.items():     # 成百上千份：每一份都读得出来
            rs = st.records(k)
            check('%s：%d 条全读出来，没有一条报"格式不对"' % (k, n), len(rs) == n and not any('格式不对' in json.dumps(r['sections'], ensure_ascii=False) for r in rs), len(rs))
            check('%s：每条都有分数、有评语' % k, all(r['ai'] is not None and r['sections'] for r in rs))
        # ---------- 3.0 起的记录：四个网站、各种题都是一个样子，按题目分组 ----------
        q = lambda qid, label, kind, full, exam='期中': {'qid': qid, 'v': 3, 'q': {'no': label, 'label': label, 'exam': exam, 'full': full, 'kind': kind}, 'full': full}      # noqa: E731
        new = [dict(q('q-a', '17 题', 'points', 12), id='q-a|p1', n=1, time='2026-12-01 10:00:00', mode='半自动', code='K1', imageId='i1', progress='1/400', aiScore=10, finalScore=4, text='(1) 民营', comment='还行', review='', flags=['最多 10 分'], model='m', ms=8000,
                    rows=[{'n': 1, 'part': '(1)', 'what': '要点', 'full': 4, 'got': 4, 'why': '写了民营'}, {'n': 2, 'part': '(2)', 'what': '要点', 'full': 8, 'got': 6, 'why': '写了白银'}]),
               dict(q('q-b', '12～14 题', 'blanks', 15), id='q-b|p1', n=1, time='2026-12-01 11:00:00', mode='全自动', code='K2', aiScore=None, finalScore=None, review='第 12 空看不清',
                    rows=[{'n': 1, 'part': '12', 'what': '1', 'full': 5, 'got': None, 'read': '1 或 ?', 'why': '有看不清的字'}, {'n': 2, 'part': '13', 'what': '2', 'full': 5, 'got': 5, 'read': '\\frac{1}{2}', 'why': '写的是 \\frac{1}{2}'}]),
               dict(q('q-c', '作文', 'levels', 60, '月考'), id='q-c|p1', n=1, time='2026-12-02 09:00:00', mode='半自动', code='K3', aiScore=46, finalScore=46, level='二类文', base=48, comment='立意明确', text='走慢一点\n正文',
                    rows=[{'n': 1, 'part': '内容', 'why': '切题'}], adjust=[{'item': '错别字', 'points': -2, 'note': '以经'}], essay={'title': '走慢一点', 'words': 820, 'words_by': '格子', 'typos': ['以经→已经'], 'handwriting': '工整', 'finished': True}),
               dict(q('q-a', '17 题', 'points', 12), id='q-a|bad', n=2, time='2026-12-02 10:00:00', aiScore='坏的', rows='坏的', q='坏的')]
        p = st.jsonl_path('zhixue')
        with open(p, 'a', encoding='utf-8') as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + '\n' for e in new)
        rs = {r['id']: r for r in st.records('zhixue')}
        a, b, c = rs['q-a|p1'], rs['q-b|p1'], rs['q-c|p1']
        txt = lambda r: json.dumps([r['items'], r['sections'], r['flag'], r['title']], ensure_ascii=False)      # noqa: E731
        check('[新] 给分点：分数、逐点给分、AI 评语、抄下来的作答都在', a['ai'] == 10 and a['final'] == 4 and a['items'][0]['text'] == '4 / 4 分' and '写了民营' in txt(a) and '还行' in txt(a) and '(1) 民营' in txt(a) and '最多 10 分' in txt(a), txt(a))
        check('[新] 填空：没判出来的写“？”，有提醒，公式是普通写法', b['ai'] is None and '看不清' in b['flag'] and b['items'][0]['ok'] is None and '写的是 1/2' in txt(b), txt(b))
        check('[新] 作文：档次、基准分、加减分、字数、错别字、标题', all(w in txt(c) for w in ('二类文', '48 分', '错别字', '820', '以经→已经', '走慢一点')), txt(c))
        check('[新] 明细表：一行一个给分点，要答什么、得分、理由', [(x['n'], x['what'], x['got'], x['full'], x['why']) for x in a['pts']] == [('(1)', '要点', 4, 4, '写了民营'), ('(2)', '要点', 6, 8, '写了白银')], a['pts'])
        check('[新] 明细表：填空有读到的写法（公式是普通写法），没判出来的没有分', [(x['n'], x['read'], x['got'], x['blank']) for x in b['pts']] == [('12', '1 或 ?', None, True), ('13', '1/2', 5, True)], b['pts'])
        check('[新] 明细表：作文是各方面和加减分，档次单列', c['level'] == '二类文 · 基准 48 分' and [(x['n'], x['why'], x.get('add')) for x in c['pts']] == [('内容', '切题', None), ('错别字', '以经', -2)], (c['level'], c['pts']))
        check('[新] 以前的记录没有明细表，照旧显示', not any(r['pts'] or r['level'] for k, r in rs.items() if not k.startswith('q-')))
        check('[新] 按题目分组：考试 + 题号', (a['group'], a['group_name']) == ('q-a', '期中 · 17 题') and c['group_name'] == '月考 · 作文', (a['group_name'], c['group_name']))
        check('[新] 第几份按这道题自己数', a['label'] == '第 1 份' and b['label'] == '第 1 份')
        check('[新] 以前的记录也分组，标明是 3.0 以前的', all(r['group'].startswith('old:') and '3.0 以前批的' in r['group_name'] for k, r in rs.items() if not k.startswith('q-')))
        check('[新] 内容坏了的那一条：只影响它自己', rs['q-a|bad']['ai'] is None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('共 %d 项，%s' % (total, '全部通过' if not bad else '失败 %d 项' % bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
