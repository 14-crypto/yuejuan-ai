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
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('共 %d 项，%s' % (total, '全部通过' if not bad else '失败 %d 项' % bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
