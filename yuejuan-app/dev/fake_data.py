# -*- coding: utf-8 -*-
r"""测试用的假阅卷记录：学生、密号、作文、答案、分数、"答题卡"图片全是编的，字段和转发程序真正写出来的一样。

    import fake_data
    fake_data.write(root)                        # 四个网站都写：新教育 357、智学网 630、阅小二 646、只有实验 6
    fake_data.write(root, ['zhixue'], n=20)      # 只写智学网、只要 20 份

同样的参数每次生成的都一样（随机数的种子是固定的）。图片画一次就存在 %TEMP%\yj_fake_pages 里，之后直接复制。
"""
import io
import json
import os
import random
import sys
import tempfile

COUNTS = {'xinjiaoyu': 357, 'zhixue': 630, 'haoyuejuan': 646, 'ai2k12': 6}
PAGES = 6            # 每种答题卡画几张不一样的
W, H = 900, 1240

TITLES = ['把灯留给后来的人', '慢一点，再慢一点', '在风里站稳', '一粒种子的重量', '我们都曾是追光的人', '桥的两端', '第二次开口', '听见自己的脚步声', '留白', '把难题拆开来',
          '从一张地图说起', '不急着回答', '向下扎根', '旧物新生', '平凡日子里的光', '先迈出左脚', '隔着一条河', '小事的分量', '走过那片麦田', '等一场雨']
ESSAY = ('清晨的操场上还有薄薄的雾，跑道边的梧桐落了一地叶子。我绕着操场慢慢地走，想起昨天老师在黑板上写下的那句话：把一件小事做好，就是不平凡。'
         '起初我并不明白。小事能有多大的分量呢？直到那天放学，我看见值日的同学蹲在楼梯口，一级一级地擦，连扶手背面的灰也没有放过。'
         '他说，反正每天都要有人走过。后来我常常想起这句话。桥是一块石头一块石头垒起来的，路是一步一步走出来的，'
         '那些没有人看见的地方，恰恰撑起了我们每天看见的一切。如果每个人都愿意把自己手里的那一点做好，灯就会一盏一盏地亮下去。'
         '雾慢慢散开，太阳从教学楼后面升起来。我弯下腰，捡起一片叶子，也捡起了这个早晨交给我的一点点道理。')
COMMENTS = ['立意明确，能扣住材料里的关键词展开，中间两段用身边的小事来说理，读起来真切。', '结构完整，开头由景入题，结尾有呼应；论证主要靠举例，分析略少。',
            '语言通顺，有几处比喻用得自然，但个别句子偏长，读起来有些绕。', '选材贴近生活，情感真实；第三段和第四段意思有重复，可以合并。', '字迹工整，卷面整洁，段落分明。',
            '对材料的理解基本准确，联系现实的部分还可以再具体一些。', '结尾的升华稍显突然，如果前文先埋一笔会更好。', '能从正反两面展开，思路清楚，论据和论点之间的联系还可以说得再透一些。']
POINTS = ['得出定义域', '求导正确', '判断单调性', '求出极值', '结论完整']
READS = {'12': ['2', '-1/2', '√3', '2√2', ''], '13': ['[1,3)', '(-∞,2]', '{1,2}', '3/4', ''], '14': ['5', '-1 或 2', 'π/6', '7/2', '']}
RIGHT = {'12': '√3', '13': '[1,3)', '14': '5'}

_rooms = {}


def _font(size, hand=False):
    from PIL import ImageFont
    for name in (('simkai.ttf', 'STXINGKA.TTF') if hand else ()) + ('msyh.ttc', 'simhei.ttf', 'simsun.ttc', 'NotoSansCJK-Regular.ttc', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _page(kind, no):
    """画一页"答题卡"：kind 是 essay（作文格）/ math（填空题）。返回图片文件的内容"""
    from PIL import Image, ImageDraw
    rnd = random.Random('%s-%d' % (kind, no))
    im = Image.new('RGB', (W, H), '#FDFDFB')
    d = ImageDraw.Draw(im)
    ink = rnd.choice(['#1F2A44', '#20242C', '#23305C'])
    small, hand = _font(20), _font(34, True)
    d.rectangle((40, 40, W - 40, H - 40), outline='#C96A6A', width=2)
    d.text((60, 56), '答题卡（测试用，内容是虚构的）    第 %d 页' % (no % 2 + 1), fill='#8A4B4B', font=small)
    if kind == 'essay':
        cols, cell = 20, 38
        text = ''.join(rnd.sample([s + '。' for s in ESSAY.split('。') if s], k=min(9, ESSAY.count('。')))) if no else ESSAY
        text = '　　' + (text * 2)
        chars, k = rnd.choice([380, 460, 520]), 0
        for r in range(26):
            y = 110 + r * (cell + 3)
            for c in range(cols):
                x = 70 + c * cell
                d.rectangle((x, y, x + cell, y + cell), outline='#E2B9B9')
                if k < chars and k < len(text):
                    d.text((x + 2 + rnd.randint(-1, 2), y + 1 + rnd.randint(-2, 2)), text[k], fill=ink, font=hand)
                    k += 1
    else:
        for i, q in enumerate(('12', '13', '14')):
            y = 130 + i * 360
            d.text((70, y), '%s．（5 分）' % q, fill='#444444', font=small)
            d.line((190, y + 120, W - 120, y + 120), fill='#777777', width=2)
            d.text((230 + rnd.randint(0, 120), y + 70 + rnd.randint(-4, 4)), rnd.choice([x for x in READS[q] if x]), fill=ink, font=_font(46, True))
            for n in range(rnd.randint(1, 3)):
                d.text((230 + rnd.randint(-40, 40), y + 160 + n * 44), rnd.choice(['∵ a＋b＝2，∴ ab≤1', '2x＋3＝7，x＝2', '由题意得 k＝－1', '令 t＝x＋1，则 t≥0']), fill=ink, font=_font(30, True))
    for _ in range(26):    # 扫描件上的小杂点，顺便让图里的颜色丰富些
        x, y = rnd.randint(50, W - 60), rnd.randint(100, H - 60)
        g = rnd.randint(150, 235)
        d.ellipse((x, y, x + rnd.randint(1, 3), y + rnd.randint(1, 3)), fill=(g, g - rnd.randint(0, 20), g - rnd.randint(0, 40)))
    buf = io.BytesIO()
    im.quantize(40).save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def pages(kind):
    if kind not in _rooms:
        room = os.path.join(tempfile.gettempdir(), 'yj_fake_pages')
        os.makedirs(room, exist_ok=True)
        out = []
        for i in range(PAGES):
            p = os.path.join(room, '%s_v4_%d.png' % (kind, i))
            if not os.path.exists(p):
                data = _page(kind, i)
                with open(p + '.%d.tmp' % os.getpid(), 'wb') as f:
                    f.write(data)
                os.replace(p + '.%d.tmp' % os.getpid(), p)
            with open(p, 'rb') as f:
                out.append(f.read())
        _rooms[kind] = out
    return _rooms[kind]


def when(i, n, rnd):
    """第 i 份（一共 n 份）是什么时候改的：从 2026-09-20 到 2026-10-27，每天 8 点到 22 点，越往后越新"""
    import datetime
    days = 38 * (i - 1) / max(1, n)
    t = datetime.datetime(2026, 9, 20, 8) + datetime.timedelta(days=int(days), minutes=int((days - int(days)) * 14 * 60), seconds=rnd.randint(0, 50))
    return t.strftime('%Y-%m-%d %H:%M:%S')


def _save(folder, sub, stamp, name, kind, i):
    d = os.path.join(folder, sub)
    os.makedirs(d, exist_ok=True)
    fn = '%s_%s.png' % (stamp.replace('-', '').replace(':', '').replace(' ', ''), name)
    with open(os.path.join(d, fn), 'wb') as f:
        f.write(pages(kind)[i % PAGES])
    return '%s/%s' % (sub, fn)


def xinjiaoyu(folder, n):
    rnd, rows = random.Random(1), []
    for i in range(1, n + 1):
        got = [rnd.random() < 0.7 for _ in POINTS]
        score = sum(got)
        e = {'id': 'img-%06d' % i, 'question': '16', 'imageId': '%06d' % (500000 + i), 'progress': '%d/%d' % (i, n), 'time': when(i, n, rnd), 'mode': rnd.choice(['半自动', '全自动']),
             'aiScore': score, 'finalScore': None, 'same': rnd.random() < 0.8, 'mixed': rnd.random() < 0.05, 'unclear': rnd.random() < 0.04, 'points': dict(zip(POINTS, got)),
             'text': '由题意得 f(x) 的定义域为 (0,+∞)，f′(x)＝1/x－a。当 a≤0 时单调递增；当 a>0 时在 (0,1/a) 上递增。', 'reason': '前 %d 个要点都写到了，第 %d 步没有说明理由。' % (max(1, score - 1), min(5, score + 1)), 'note': ''}
        rows += [e, dict(e, finalScore=score)]
    return rows


def zhixue(folder, n):
    rnd, rows = random.Random(2), []
    for i in range(1, n + 1):
        solution = i > n * 0.85          # 后面一部分是解答题（第 19 题，按给分点给分）
        block = '19' if solution else '12~14'
        t = when(i, n, rnd)
        uid = '%08x-%04x-4%03x-a%03x-%012x' % (rnd.getrandbits(32), rnd.getrandbits(16), rnd.getrandbits(12), rnd.getrandbits(12), rnd.getrandbits(48))
        if solution:
            blanks = [{'no': '19(%d)' % k, 'read': rnd.choice(['证明过程完整', '缺少一步推理', '只写了结论', '计算有误']), 'correct': rnd.random() < 0.6, 'note': ''} for k in (1, 2, 3, 4)]
            score, full = sum(3 for b in blanks if b['correct']), 12
        else:
            blanks = [{'no': q, 'read': rnd.choice(READS[q]), 'note': ''} for q in ('12', '13', '14')]
            for b in blanks:
                b['correct'] = b['read'] == RIGHT[b['no']]
                if rnd.random() < 0.06:
                    b['crossed'] = rnd.choice(READS[b['no']][:4])
            score, full = sum(5 for b in blanks if b['correct']), 15
        review = '第 %s 题的字迹看不清' % blanks[0]['no'] if rnd.random() < 0.07 else ''
        e = {'id': '%s|%s' % (uid, block), 'block': block, 'imageId': uid, 'progress': '%d/%d' % (i, n), 'time': t, 'mode': rnd.choice(['半自动', '全自动']), 'aiScore': score,
             'finalScore': None, 'full': full, 'unclear': False, 'note': '', 'agree': True, 'disputed': [], 'how': '两次识别一致', 'review': review, 'judge': None,
             'final': [{'no': b['no'], 'correct': b['correct']} for b in blanks],
             'models': [{'label': 'DeepSeek', 'id': 'deepseek-v4.1-flash', 'ms': rnd.randint(4000, 30000), 'unclear': False, 'reason': '逐空和标准答案对照。', 'blanks': blanks}]}
        if i % 9 or not solution:        # 少数几份没有原卷图
            e['imageFiles'] = [_save(folder, 'zhixue_images', t, '%s_%s' % (uid[:8], block.replace('~', '-')), 'math', i)]
        rows.append(e)
        if i < n:                        # 最后一行留成完整的一份（测试照着它追加新的）
            rows.append({'id': e['id'], 'finalScore': score})
    return rows


def haoyuejuan(folder, n):
    rnd, rows = random.Random(3), []
    for i in range(1, n + 1):
        t = when(i, n, rnd)
        secret = '%08d' % (20260000 + i)
        parts = [{'name': '内容', 'score': rnd.randint(13, 19), 'note': '立意明确，材料选得贴切', 'level': '二类'}, {'name': '表达', 'score': rnd.randint(13, 19), 'note': '语言通顺，层次清楚', 'level': '二类'},
                 {'name': '特征', 'score': rnd.randint(8, 18), 'note': '有一定的思考深度', 'level': '三类'}]
        deduct = [{'item': '错别字', 'points': 1, 'note': '“的”“地”混用', 'auto': False}] if rnd.random() < 0.4 else []
        words = rnd.randint(620, 980)
        if words < 800:
            deduct.append({'item': '字数不足', 'points': (800 - words + 49) // 50, 'note': '写到约 %d 字，不足 800 字' % words, 'auto': True})
        score = max(10, sum(p['score'] for p in parts) - sum(x['points'] for x in deduct))
        title = rnd.choice(TITLES)
        model = {'label': 'DeepSeek', 'id': 'deepseek-v4.1-flash', 'ms': rnd.randint(20000, 90000), 'score': score, 'level': rnd.choice(['一类下', '二类上', '二类中', '三类上']), 'base': score + 1, 'parts': parts,
                 'deduct': deduct, 'words': words, 'wordsBy': '格子', 'textWords': words - rnd.randint(0, 20), 'finished': True, 'genre': rnd.choice(['记叙文', '议论文', '散文']),
                 'handwriting': rnd.choice(['工整', '一般', '偏潦草']), 'erasures': rnd.choice(['', '较少', '有几处']), 'typos': rnd.sample(['“幅射”应为“辐射”', '“既使”应为“即使”', '“在接再厉”应为“再接再厉”'], rnd.randint(0, 2)),
                 'title': title, 'comment': ''.join(rnd.sample(COMMENTS, 5)), 'text': title + '\n' + (ESSAY + '\n') * 2, 'note': '', 'flags': ['字迹偏潦草，建议人工看一眼'] if rnd.random() < 0.08 else []}
        e = {'id': '22作文|%s' % secret, 'block': '22作文', 'secret': secret, 'sheet': 'S%06d' % i, 'sig': '%016x' % rnd.getrandbits(64), 'progress': '%d/%d' % (i, n), 'time': t, 'mode': rnd.choice(['半自动', '全自动']),
             'full': 60, 'aiScore': score, 'how': '', 'review': '两页的字迹不像同一个人写的' if rnd.random() < 0.02 else '', 'note': '', 'models': [model],
             'imageFiles': [_save(folder, 'haoyuejuan_images', t, '%s_%d' % (secret, k + 1), 'essay', i * 2 + k) for k in range(2)]}
        rows.append(e)
        if i < n:
            rows.append({'id': e['id'], 'finalScore': score + rnd.choice([0, 0, 0, 1, -1])})
    return rows


def ai2k12_entry(i, ai, final, **kw):
    e = {'id': '%d|三-12' % i, 'block': '三-12', 'blockLabel': '12~14', 'imageId': str(i), 'progress': '%d/872' % i,
         'time': '2026-10-27 18:00:%02d' % i, 'mode': '半自动', 'aiScore': ai, 'finalScore': final, 'review': '', 'full': 15,
         'final': [{'no': '12', 'correct': True}, {'no': '13', 'correct': False}, {'no': '14', 'correct': False}],
         'models': [{'label': 'DeepSeek', 'id': 'deepseek-v4.1-flash', 'unclear': False, 'reason': '',
                     'blanks': [{'no': '12', 'read': '-1 或 -1/2', 'correct': True, 'note': ''},
                                {'no': '13', 'read': '[3/4,1)', 'correct': False, 'note': '端点不对'},
                                {'no': '14', 'read': '', 'correct': False, 'note': '没写'}]}]}
    e.update(kw)
    return e


def ai2k12(folder, n):
    rows = []
    for i in range(1, n + 1):
        e = ai2k12_entry(i, 5, 5, time='2026-10-%02d 18:00:00' % (20 + i % 9))
        e['imageFiles'] = [_save(folder, 'ai2k12_images', e['time'], '%08d' % i, 'math', i)]
        rows.append(e)
    return rows


SITES = {'xinjiaoyu': ('新教育', 'ai_grader_log.jsonl', xinjiaoyu), 'zhixue': ('智学网', 'zhixue_log.jsonl', zhixue),
         'haoyuejuan': ('阅小二', 'haoyuejuan_log.jsonl', haoyuejuan), 'ai2k12': ('只有实验', 'ai2k12_log.jsonl', ai2k12)}


def write(root, keys=None, n=None):
    """往 root（一个「阅卷记录」文件夹）里写假记录。keys 不给就是四个网站；n 不给就用 COUNTS 里的份数"""
    for k in keys or SITES:
        name, jl, make = SITES[k]
        folder = os.path.join(root, name)
        os.makedirs(folder, exist_ok=True)
        rows = make(folder, n or COUNTS[k])
        with open(os.path.join(folder, jl), 'w', encoding='utf-8', newline='\n') as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + '\n' for e in rows)


if __name__ == '__main__':     # python fake_data.py 文件夹：单独生成一份看看
    write(sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), 'yj_fake_data'))
