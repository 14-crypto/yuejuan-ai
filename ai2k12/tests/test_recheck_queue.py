# -*- coding: utf-8 -*-
"""转发程序里回评队列的测试：不起服务器，直接调模块函数，数据放临时目录。
  1. "助手改分名单"（ai2k12_regrade.json）当回评队列：合格的进队列、不合格的筛掉、做完的消失、改了分数的回到队列；
  2. 软件里标的"审核后应该是多少分"按这份卷子所在那道题自己的满分查（17 分的题可以标 17，12~14 的 15 分题不能标 16），
     日志里没记满分的早先条目按 15 算。
用法：python tests\\test_recheck_queue.py"""
import importlib
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
m = importlib.import_module('ai2k12_proxy')
tmp = tempfile.mkdtemp(prefix='a2g_rg_')
old = m.HERE
for k, v in list(vars(m).items()):
    if k.isupper() and isinstance(v, str) and (v == old or v.startswith(old + os.sep)):
        setattr(m, k, tmp + v[len(old):])

bad = 0
total = 0


def check(name, cond, detail=''):
    global bad, total
    total += 1
    if not cond:
        bad += 1
    print(('  ok ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % detail))


def dump(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)


print('--- 助手改分名单')
q = m.recheck_queue()
check('没有名单、没有标记：队列是空的', q['items'] == [] and q['ok'] is True, str(q))

dump(m.REGRADE_FILE, {'full': 17, 'items': [
    {'imageId': 'A1', 'pos': 151, 'score': 0},
    {'imageId': 'A2', 'pos': 177, 'score': 3},
    {'imageId': 'BAD1', 'pos': 5, 'score': 18},        # 超过满分
    {'imageId': 'BAD2', 'pos': 0, 'score': 3},         # 位置不对
    {'imageId': 'BAD3', 'pos': 7, 'score': 2.5},       # 不是整数
    {'imageId': 'BAD4', 'pos': 7, 'score': True},      # 布尔
    {'imageId': '', 'pos': 7, 'score': 3},
    'junk',
]})
q = m.recheck_queue()
ids = [(i['imageId'], i['pos'], i['score'], i['id']) for i in q['items']]
check('名单里合格的 2 份进了队列，不合格的（超满分/位置错/小数/布尔/空编号/不是对象）都被筛掉', ids == [('A1', 151, 0, 'regrade:A1'), ('A2', 177, 3, 'regrade:A2')], str(ids))
check('队列项带着位置、markAt 是 regrade', all(i['markAt'] == 'regrade' and isinstance(i['pos'], int) for i in q['items']))
check('名单写了满分 17：队列报的满分是 17', q['full'] == 17, str(q['full']))

r = m.recheck_result({'id': 'regrade:A1', 'markAt': 'regrade', 'state': 'done', 'score': 0, 'note': ''})
check('报告 done 被接受（没有日志条目也行）', r.get('ok') is True, str(r))
m.recheck_result({'id': 'regrade:A2', 'markAt': 'regrade', 'state': 'failed', 'score': 3, 'note': '没找到'})
q = m.recheck_queue()
check('做完的从队列里消失，失败的还在', [i['imageId'] for i in q['items']] == ['A2'], str([i['imageId'] for i in q['items']]))
r = m.recheck_result({'id': 'regrade:A2', 'markAt': 'regrade', 'state': 'bogus', 'score': 3})
check('状态不对的被拒绝', r.get('ok') is False, str(r))
r = m.recheck_result({'id': 'nope|x', 'state': 'done', 'score': 3})
check('不是名单里的、日志里也没有的编号照旧被拒绝', r.get('ok') is False, str(r))

dump(m.REGRADE_FILE, {'full': 17, 'items': [{'imageId': 'A1', 'pos': 151, 'score': 2}]})
q = m.recheck_queue()
check('名单里换了新分数：这份重新回到队列', [(i['imageId'], i['score']) for i in q['items']] == [('A1', 2)], str(q['items']))

print('--- 软件里标的回评分数，按各道题自己的满分查')
os.remove(m.REGRADE_FILE)
os.remove(m.RECHECK_DONE)
m._entries.clear()
m._entries['p12'] = {'id': 'p12', 'imageId': 'I12', 'finalScore': 10, 'block': '三-12', 'full': 15, 'progress': '1/3'}
m._entries['p18'] = {'id': 'p18', 'imageId': 'I18', 'finalScore': 12, 'block': '四-18', 'full': 17, 'progress': '2/3'}
m._entries['old'] = {'id': 'old', 'imageId': 'IOLD', 'finalScore': 5, 'block': '三-12', 'progress': '3/3'}   # 早先的日志：没记满分
m._entries['p18b'] = {'id': 'p18b', 'imageId': 'I18B', 'finalScore': 12, 'block': '四-18', 'full': 17, 'progress': '4/3'}
dump(m.RECHECK_FILE, {
    'p12': {'score': 15, 'at': 1}, 'p18': {'score': 17, 'at': 2}, 'old': {'score': 15, 'at': 3}, 'p18b': {'score': 18, 'at': 4},
})
q = m.recheck_queue()
got = sorted((i['id'], i['score']) for i in q['items'])
check('15 分的题标 15、17 分的题标 17、没记满分的早先日志标 15 都收；17 分的题标 18 不收', got == [('old', 15), ('p12', 15), ('p18', 17)], str(got))
check('队列报的满分是队列里最大的（17）', q['full'] == 17, str(q['full']))

dump(m.RECHECK_FILE, {'p12': {'score': 16, 'at': 1}, 'old': {'score': 16, 'at': 3}, 'p18': {'score': 16, 'at': 2}})
q = m.recheck_queue()
got = sorted((i['id'], i['score']) for i in q['items'])
check('15 分的题标 16 不收（超满分）；17 分的题标 16 收', got == [('p18', 16)], str(got))
check('队列里只有 17 分的题，报的满分仍是 17', q['full'] == 17, str(q['full']))

dump(m.RECHECK_FILE, {'p12': {'score': 15, 'at': 1}})
q = m.recheck_queue()
check('只有 15 分的题时，报的满分是 15', q['full'] == 15 and len(q['items']) == 1, str(q))

dump(m.RECHECK_FILE, {'p18': {'score': -1, 'at': 2}, 'p12': {'score': True, 'at': 1}, 'old': {'score': 'x', 'at': 3}})
q = m.recheck_queue()
check('负数、布尔、非数字的分数都不收', q['items'] == [], str(q['items']))

print('共 %d 项，失败 %d 项' % (total, bad))
sys.exit(1 if bad else 0)
