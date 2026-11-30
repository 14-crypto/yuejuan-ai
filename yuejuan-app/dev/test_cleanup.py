# -*- coding: utf-8 -*-
r"""cleanup.py（清理阅卷记录）的单元测试：只删该删的。全部在临时文件夹里，用现造的假记录，不碰界面、不碰真实记录。
用法：python -X utf8 dev\test_cleanup.py"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP_SRC  # noqa: E402
sys.path.insert(0, APP_SRC)
import cleanup  # noqa: E402
import fake_data  # noqa: E402
import logstore  # noqa: E402

bad = total = 0


def check(name, cond, detail=''):
    global bad, total
    total += 1
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % (str(detail)[:600],)), flush=True)


def snapshot(root):
    """整个文件夹里每个文件的 (路径, 内容)"""
    out = {}
    for d, _ds, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            with open(p, 'rb') as h:
                out[os.path.relpath(p, root)] = h.read()
    return out


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(text if isinstance(text, bytes) else text.encode('utf-8'))


def line(**kw):
    return json.dumps(kw, ensure_ascii=False) + '\n'


def main():
    for t, want in (('', ''), (None, ''), ('2026-11-01', '2026-11-01'), ('2026-02-30', None), ('2026-13-01', None), ('2026-1-1', None), ('20261101', None), ('2026-11-01 x', None), (5, None), ('../..', None)):
        check('日期 %r → %r' % (t, want), cleanup.good_date(t) == want, cleanup.good_date(t))

    tmp = tempfile.mkdtemp(prefix='yj_cleanup_')
    try:
        # —— 四个网站：按日期清理，逐份对 ——
        root = os.path.join(tmp, 'a')
        fake_data.write(root, n=40)
        st = logstore.LogStore(root)
        for k, (name, jl, _m) in fake_data.SITES.items():
            before = snapshot(root)
            recs = st.records(k)
            cut = sorted(r['time'] for r in recs)[17][:10]
            old, new = [r for r in recs if r['time'] < cut], [r for r in recs if r['time'] >= cut]
            plan = cleanup.plan(st, k, cut)
            check('%s：先算——份数、图片数和日志页看到的一样' % name, plan['count'] == len(old) and plan['images'] == sum(len(r['images']) for r in old) and plan['total'] == 40 and 0 < len(old) < 40, (plan, len(old)))
            check('%s：先算——从哪天到哪天也对' % name, (plan['oldest'], plan['newest']) == (min(r['time'] for r in old)[:10], max(r['time'] for r in old)[:10]), plan)
            check('%s：算的时候什么都不动' % name, snapshot(root) == before)
            got = cleanup.clean(st, k, cut)
            check('%s：删——报的数和算的一样，没有删不掉的' % name, got == dict(plan, failed=[]), got)
            left = st.records(k)
            check('%s：删——留下的正好是那一天以后的，内容一个字没变' % name, [r['id'] for r in left] == [r['id'] for r in new] and [r['sections'] for r in left] == [r['sections'] for r in new] and [r['ai'] for r in left] == [r['ai'] for r in new])
            check('%s：删——留下的份的图都在，删掉的份的图都没了' % name, all(os.path.exists(p) for r in new for p in r['images']) and not any(os.path.exists(p) for r in old for p in r['images']))
            after = snapshot(root)
            sub = logstore.PLATFORM_BY_KEY[k]['images']
            mine = {os.path.join(name, jl)} | {p for p in before if p.startswith(os.path.join(name, sub))}
            check('%s：删——别的文件一个字节都没动' % name, {p: v for p, v in after.items() if p not in mine} == {p: v for p, v in before.items() if p not in mine})
            check('%s：日志里留下的行是原样的' % name, all(x in before[os.path.join(name, jl)] for x in after[os.path.join(name, jl)].splitlines(True)))
            again = cleanup.plan(st, k, cut)
            check('%s：再算一次——那一天之前的没有了' % name, again['count'] == 0 and again['images'] == 0, again)

        # —— 各种零碎的文件 ——
        root = os.path.join(tmp, 'b')
        fake_data.write(root, ['ai2k12', 'haoyuejuan', 'zhixue'], n=10)
        st = logstore.LogStore(root)
        d = os.path.join(root, '只有实验')
        recs = sorted(st.records('ai2k12'), key=lambda r: r['time'])
        cut = recs[4]['time'][:10]
        old = [r['id'] for r in recs if r['time'] < cut]
        new = [r['id'] for r in recs if r['time'] >= cut]
        ids = old + new
        put(os.path.join(d, '已查看.json'), json.dumps({'ids': ids}))
        put(os.path.join(d, 'ai2k12_recheck.json'), json.dumps({i: {'score': 5, 'at': 1} for i in ids}))
        put(os.path.join(d, 'ai2k12_recheck_done.json'), json.dumps(dict({i: {'state': 'done', 'markAt': 1} for i in ids}, **{'regrade:9': {'state': 'done'}})))
        put(os.path.join(d, 'ai2k12_images', '20261001080000_paper1.png'), b'p1')
        put(os.path.join(d, 'ai2k12_images', '20261027080000_paper2.png'), b'p2')
        put(os.path.join(d, 'ai2k12_papers.jsonl'), line(id='p1', imageFiles=['ai2k12_images/20261001080000_paper1.png'], at='2026-10-01 08:00:00') + line(id='p2', imageFiles=['ai2k12_images/20261027080000_paper2.png'], at='2026-10-27 08:00:00'))
        put(os.path.join(d, 'ai2k12_manual_scores.json'), '{"items": []}')
        for n in ('ai2k12_log.csv', 'ai2k12_log_12.csv', 'ai2k12_log.html', 'ai2k12_log_12.html'):
            put(os.path.join(d, n), 'x')
        for n in ('ai2k12_log备份.csv', '我的表.csv', 'ai2k12_log.csv.bak', 'ai2k12_logs.csv', '说明.txt'):
            put(os.path.join(d, n), '老师自己的')
        put(os.path.join(d, 'ai2k12_images', '老师放的.txt'), '老师自己的')
        os.makedirs(os.path.join(d, 'ai2k12_images', '子文件夹.png'))
        put(os.path.join(d, 'ai2k12_images', '子文件夹.png', 'a.png'), b'x')
        put(os.path.join(d, 'ai2k12_images', '20261001090000_orphan.png'), b'o1')       # 没有记录认领的图：老的
        put(os.path.join(d, 'ai2k12_images', '20261030090000_orphan.png'), b'o2')       # 没有记录认领的图：新的
        got = cleanup.clean(st, 'ai2k12', cut)
        js = lambda n: json.load(open(os.path.join(d, n), encoding='utf-8'))   # noqa: E731
        have = lambda *p: os.path.exists(os.path.join(d, *p))   # noqa: E731
        check('（按日期）看过的标记只留下没删的', js('已查看.json')['ids'] == new, js('已查看.json'))
        check('（按日期）回评标记、结果只留下没删的', sorted(js('ai2k12_recheck.json')) == sorted(new) and sorted(js('ai2k12_recheck_done.json')) == sorted(new + ['regrade:9']))
        check('（按日期）采集的卷子：老的连图一起删，新的留着', have('ai2k12_images', '20261027080000_paper2.png') and not have('ai2k12_images', '20261001080000_paper1.png')
              and [json.loads(x)['id'] for x in open(os.path.join(d, 'ai2k12_papers.jsonl'), encoding='utf-8')] == ['p2'])
        check('（按日期）没有记录认领的图：那一天之前的删，之后的留', not have('ai2k12_images', '20261001090000_orphan.png') and have('ai2k12_images', '20261030090000_orphan.png'))
        check('（按日期）没有时间的名单留着', have('ai2k12_manual_scores.json'))
        check('（按日期）csv、html 删掉（下次启动会重新生成）', not any(have(n) for n in ('ai2k12_log.csv', 'ai2k12_log_12.csv', 'ai2k12_log.html', 'ai2k12_log_12.html')))
        mine = ('ai2k12_log备份.csv', '我的表.csv', 'ai2k12_log.csv.bak', 'ai2k12_logs.csv', '说明.txt')
        check('（按日期）老师自己放的文件都在', all(have(n) for n in mine) and have('ai2k12_images', '老师放的.txt') and have('ai2k12_images', '子文件夹.png', 'a.png'))
        check('（按日期）数目对', got['count'] == len(old) and got['images'] == len(old) + 2 and not got['failed'], got)

        with open(os.path.join(d, 'ai2k12_log.jsonl'), 'ab') as f:
            f.write(b'\xff\xfe broken\n{"no id": 1}\n')
        got = cleanup.clean(st, 'ai2k12', '')
        check('（全部）日志、看过的标记、回评、采集、名单都没了', not any(have(n) for n in ('ai2k12_log.jsonl', '已查看.json', 'ai2k12_recheck.json', 'ai2k12_recheck_done.json', 'ai2k12_papers.jsonl', 'ai2k12_manual_scores.json')), os.listdir(d))
        check('（全部）没有删不掉的，数目也对（名字像图片的文件夹不算图）', not got['failed'] and got['images'] == len(new) + 2, got)
        check('（全部）图片文件夹里只剩老师自己放的', sorted(os.listdir(os.path.join(d, 'ai2k12_images'))) == ['子文件夹.png', '老师放的.txt'], os.listdir(os.path.join(d, 'ai2k12_images')))
        check('（全部）老师自己放的文件都在', all(have(n) for n in mine))
        check('（全部）没有留下 .tmp', not [f for _d, _s, fs in os.walk(root) for f in fs if f.endswith('.tmp')])
        check('（全部）再清一次：没有东西可删，不出错', cleanup.clean(st, 'ai2k12', '')['count'] == 0)
        check('（全部）文件夹根本不存在：不出错', cleanup.clean(logstore.LogStore(os.path.join(tmp, '没有')), 'zhixue', '') == {'count': 0, 'images': 0, 'bytes': 0, 'total': 0, 'oldest': '', 'newest': '', 'failed': []})

        hd = os.path.join(root, '阅小二')
        put(os.path.join(hd, 'haoyuejuan_proxy.log'), '2026-09-25 08:00:00 密号 1\n2026-10-20 08:00:00 密号 2\n')
        put(os.path.join(hd, '已查看.json'), '坏的')
        cleanup.clean(st, 'haoyuejuan', '2026-10-01')
        check('（按日期）转发程序自己的记录只留下之后的；标记文件内容坏了的不动它', open(os.path.join(hd, 'haoyuejuan_proxy.log'), encoding='utf-8').read() == '2026-10-20 08:00:00 密号 2\n'
              and open(os.path.join(hd, '已查看.json'), encoding='utf-8').read() == '坏的')
        cleanup.clean(st, 'haoyuejuan', '')
        check('（全部）转发程序自己的记录也删掉', not os.path.exists(os.path.join(hd, 'haoyuejuan_proxy.log')) and not os.path.exists(os.path.join(hd, '已查看.json')))

        # —— 一份被改坏的日志，不能让它删到别处 ——
        root = os.path.join(tmp, 'c')
        st = logstore.LogStore(root)
        zd = os.path.join(root, '智学网')
        victims = [os.path.join(root, '外面.png'), os.path.join(zd, '同级.png'), os.path.join(zd, 'zhixue_images', '深', 'x.png'), os.path.join(root, '阅小二', 'haoyuejuan_images', 'y.png')]
        for p in victims:
            put(p, b'keep me')
        put(os.path.join(zd, 'zhixue_images', '20261001000000_a.png'), b'mine')
        evil = ['../../外面.png', '../外面.png', '同级.png', 'zhixue_images/../同级.png', 'zhixue_images/深/x.png', '../阅小二/haoyuejuan_images/y.png', victims[0], victims[0].replace('\\', '/'),
                'zhixue_images/..\\同级.png', 'zhixue_images/C:x.png', '', None, 5, 'zhixue_images/20261001000000_a.png']
        put(os.path.join(zd, 'zhixue_log.jsonl'), line(id='1', time='2026-10-01 00:00:00', imageFiles=evil))
        check('日志里写着别处的路径：只认自己图片文件夹里的那一张', cleanup.plan(st, 'zhixue', '2026-10-02')['images'] == 1, cleanup.plan(st, 'zhixue', '2026-10-02'))
        cleanup.clean(st, 'zhixue', '2026-10-02')
        check('日志里写着别处的路径：别处的文件一个都没删', all(os.path.exists(p) for p in victims) and not os.path.exists(os.path.join(zd, 'zhixue_images', '20261001000000_a.png')))
        put(os.path.join(zd, 'zhixue_log.jsonl'), line(id='1', time='2026-10-01 00:00:00', imageFiles=evil))
        cleanup.clean(st, 'zhixue', '')
        check('全部清理也一样', all(os.path.exists(p) for p in victims))

        # —— 同一张图被两份用着；时间写得怪的 ——
        put(os.path.join(zd, 'zhixue_images', 's.png'), b'shared')
        put(os.path.join(zd, 'zhixue_log.jsonl'), line(id='1', time='2026-10-01 00:00:00', imageFiles=['zhixue_images/s.png']) + line(id='2', time='2026-10-20 00:00:00', imageFiles=['zhixue_images/s.png'])
            + line(id='3', imageFiles=[]) + line(id='4', time=20261001) + '写了一半{\n' + line(id='1', finalScore=3))
        got = cleanup.clean(st, 'zhixue', '2026-10-10')
        text = open(os.path.join(zd, 'zhixue_log.jsonl'), encoding='utf-8').read()
        check('还有别的份要用的图不删', os.path.exists(os.path.join(zd, 'zhixue_images', 's.png')) and got['count'] == 1 and got['images'] == 0, got)
        check('同一份的几行（先识别、后填分）一起删', '"id": "1"' not in text, text)
        check('没写时间的、时间格式不对的、写坏了的行：不知道是哪天的，留着', '"id": "3"' in text and '"id": "4"' in text and '写了一半' in text, text)

        # —— 读不出来 / 改不了：什么都不删 ——
        before = snapshot(root)
        real_open = open

        def no_read(p, *a, **k):
            if str(p).endswith('zhixue_log.jsonl'):
                raise PermissionError(13, '被占用')
            return real_open(p, *a, **k)
        cleanup.open = no_read
        try:
            for f in (cleanup.plan, cleanup.clean):
                try:
                    f(st, 'zhixue', '')
                    check('日志读不出来：报错', False)
                except OSError:
                    check('日志读不出来：报错，不当成"没有记录"把图片全删了', snapshot(root) == before)
        finally:
            del cleanup.open
        real_replace = os.replace
        cleanup.os.replace = lambda a, b: (_ for _ in ()).throw(PermissionError(13, '被占用'))
        try:
            put(os.path.join(zd, 'zhixue_images', '20260901000000_z.png'), b'old')
            before = snapshot(root)
            try:
                cleanup.clean(st, 'zhixue', '2026-10-25')
                check('日志改不了：报错', False)
            except OSError:
                check('日志改不了：报错，什么都没删，也没留下 .tmp', snapshot(root) == before, set(before) ^ set(snapshot(root)))
        finally:
            cleanup.os.replace = real_replace
        # 图片删不掉（正被别的程序开着）：记下来，别的照删；下次再清理会补上
        held = os.path.join(zd, 'zhixue_images', '20260901000000_z.png')
        real_remove = os.remove
        cleanup.os.remove = lambda p: (_ for _ in ()).throw(PermissionError(13, '被占用')) if p == held else real_remove(p)
        try:
            got = cleanup.clean(st, 'zhixue', '')
        finally:
            cleanup.os.remove = real_remove
        check('有一张图正被别的程序开着：写明是哪个，别的都删了', got['failed'] == ['20260901000000_z.png'] and os.path.exists(held) and not os.path.exists(os.path.join(zd, 'zhixue_images', 's.png')), got)
        got = cleanup.clean(st, 'zhixue', '')
        check('再清理一次：补删掉', got['images'] == 1 and not os.path.exists(held), got)

        # —— 运行记录 ——
        p = os.path.join(root, '运行记录.log')
        put(p, '2026-10-01 08:00:00 [智学网] 08:00:00 进度 1 AI 5 分\n2026-10-01 08:00:01 [阅小二] 08:00:01 密号 1\n2026-10-01 08:00:02 [程序] 已就绪\n2026-10-20 08:00:00 [智学网] 08:00:00 进度 2\n'
               '2026-10-20 08:00:01 [程序] 说到 [智学网] 的一行\n')
        check('运行记录：按日期，只去掉这个网站那一天之前的行', cleanup.trim_run_log(p, ['智学网'], '2026-10-10') and open(p, encoding='utf-8').read().count('\n') == 4 and '进度 1' not in open(p, encoding='utf-8').read())
        check('运行记录：全部，去掉这几个网站的行，软件自己的行都留着', cleanup.trim_run_log(p, ['智学网', '阅小二']) and open(p, encoding='utf-8').read() == '2026-10-01 08:00:02 [程序] 已就绪\n2026-10-20 08:00:01 [程序] 说到 [智学网] 的一行\n', open(p, encoding='utf-8').read())
        check('运行记录：没有这个文件也不出错', cleanup.trim_run_log(os.path.join(root, '没有.log'), ['智学网']) is True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('共 %d 项，%s' % (total, '全部通过' if not bad else '失败 %d 项' % bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
