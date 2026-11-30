# -*- coding: utf-8 -*-
r"""
清理阅卷记录：按网站、按日期，删掉这台电脑上存着的学生答题图、分数和评语（「设置」页的「清理阅卷记录…」）。

只动「阅卷记录」文件夹里软件自己写的东西：日志（jsonl）、原卷图、由日志生成的 csv / html、看过的标记、回评队列、
采集的卷子，还有运行记录里这个网站的那些行。文件夹里别的文件（比如老师自己放进去的表格）一概不碰。
阅卷网站上的成绩和这里无关，不受影响。删掉的不进回收站。

先算（plan）后删（clean），两步用同一个 _select：界面上说要删几份、几张，删的就是这几份、几张。
图片只删"这个网站自己的图片文件夹"里真实列得出来的图片文件：日志里写着别的路径的一律不理（不能让一份被改坏的日志删到别处的文件）。
"""
import json
import os
import re
import time

from logstore import PLATFORM_BY_KEY

IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp')
# 各网站文件夹里，除了日志、图片、csv / html 以外还有的东西
EXTRA_LINES = {'ai2k12': ('ai2k12_papers.jsonl', 'ai2k12_samples.jsonl', 'ai2k12_manual_done.jsonl')}   # 一行一份，按行里的时间（at）删
EXTRA_WHOLE = {'ai2k12': ('ai2k12_manual_scores.json', 'ai2k12_regrade.json')}                             # 没有时间，只在"全部删掉"时删
TEXT_LOGS = {'haoyuejuan': ('haoyuejuan_proxy.log',)}                                                      # 一行一条，行首是日期时间


def good_date(text):
    """'2026-11-01' 这样的日期原样返回；空的（全部）返回 ''；写得不对返回 None"""
    if not text:
        return ''
    try:
        return text if re.fullmatch(r'\d{4}-\d{2}-\d{2}', text) and time.strptime(text, '%Y-%m-%d') else None
    except (ValueError, TypeError):
        return None


def _old(t, before):
    """before 空着：全都要；不然只要这一天之前的（时间是 '2026-10-27 18:00:01' 这种写法，直接比大小就行）。没写时间的不知道是哪天的，留着"""
    return not before or (isinstance(t, str) and bool(t) and t < before)


def _lines(path):
    """[(原来的那一行字节, 解析出来的字典 或 None)]。文件不在就是空的；在、但读不出来就抛 OSError（不能当成空的：那样会把图片全删了、日志却还在）"""
    try:
        with open(path, 'rb') as f:
            rows = f.readlines()
    except FileNotFoundError:
        return []
    out = []
    for raw in rows:
        try:
            d = json.loads(raw.decode('utf-8', 'replace'))
        except ValueError:
            d = None
        out.append((raw, d if isinstance(d, dict) else None))
    return out


def _image_names(key, rec):
    """这条记录记着的原卷图的文件名。只认「这个网站的图片文件夹/文件名」这种写法"""
    rx = re.escape(PLATFORM_BY_KEY[key]['images']) + r'/([^/\\:]+)'
    found = (re.fullmatch(rx, rel) for rel in rec.get('imageFiles') or [] if isinstance(rel, str))
    return {os.path.normcase(m.group(1)) for m in found if m}


def _day_of(ent):
    """没有记录认领的图片是哪天的：文件名开头的 14 位时间；没有就看文件的修改时间"""
    m = re.match(r'(\d{4})(\d{2})(\d{2})\d{6}_', ent.name)
    return '-'.join(m.groups()) if m else time.strftime('%Y-%m-%d', time.localtime(ent.stat().st_mtime))


class _Selection:
    """要删的是哪些"""

    def __init__(self):
        self.ids, self.images, self.bytes, self.times, self.total = set(), [], 0, [], 0


def _select(store, key, before):
    sel = _Selection()
    rows = _lines(store.jsonl_path(key))
    merged = {}
    for _raw, d in rows:
        if d and d.get('id'):
            merged.setdefault(d['id'], {}).update(d)
    sel.total = len(merged)
    keep, drop = set(), set()          # 图片文件名：还有记录要用的 / 要删的记录用的
    for eid, e in merged.items():
        old = _old(e.get('time'), before)
        (drop if old else keep).update(_image_names(key, e))
        if old:
            sel.ids.add(eid)
            if isinstance(e.get('time'), str) and e['time']:
                sel.times.append(e['time'])
    sel.bytes = sum(len(raw) for raw, d in rows if not before or d and d.get('id') in sel.ids)
    for name in EXTRA_LINES.get(key, ()):   # 采集来的卷子也有自己的图
        for _raw, d in _lines(os.path.join(store.folder_dir(key), name)):
            if d:
                (drop if _old(d.get('at'), before) else keep).update(_image_names(key, d))
    try:
        ents = list(os.scandir(store.images_dir(key)))
    except FileNotFoundError:
        ents = []
    for ent in ents:
        n = os.path.normcase(ent.name)
        if not n.endswith(IMAGE_EXT) or not ent.is_file() or before and n in keep:
            continue
        if n in drop or _old(_day_of(ent), before):   # 后一半：没有记录认领的图（比如上次清理到一半断电了）
            sel.images.append(ent.path)
            sel.bytes += ent.stat().st_size
    return sel


def _brief(sel):
    return {'count': len(sel.ids), 'images': len(sel.images), 'bytes': sel.bytes, 'total': sel.total,
            'oldest': min(sel.times)[:10] if sel.times else '', 'newest': max(sel.times)[:10] if sel.times else ''}


def plan(store, key, before=''):
    """要删掉多少：{count 几份, images 几张原卷图, bytes 共多大, total 这个网站一共几份, oldest / newest 从哪天到哪天}。什么也不动"""
    return _brief(_select(store, key, before))


def _replace(path, data):
    """先写到旁边再换上去，中途断电也不会剩半个文件；data 是空的就把文件删掉"""
    if not data:
        os.remove(path)
        return
    tmp = path + '.tmp'
    try:
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _keep_lines(path, keep):
    """只留下 keep(原来的行, 字典) 为真的行；一行也不剩就把文件删掉；没有要删的就不动它"""
    rows = _lines(path)
    left = [raw for raw, d in rows if keep(raw, d)]
    if len(left) < len(rows):
        if left and not left[-1].endswith(b'\n'):
            left[-1] += b'\n'
        _replace(path, b''.join(left))


def _keep_dict(path, change):
    """JSON 文件里只留下 change(字典) 返回的；返回空的就把文件删掉。内容坏了的不动它（change 为 None：不看内容，直接删）"""
    if change is None:
        os.remove(path)
        return
    with open(path, 'rb') as f:
        try:
            d = json.loads(f.read().decode('utf-8'))
        except ValueError:
            return
    new = change(d) if isinstance(d, dict) else d
    if new != d:
        _replace(path, json.dumps(new, ensure_ascii=False, indent=1).encode('utf-8') if new else b'')


def clean(store, key, before=''):
    """真的删。返回 {…和 plan 一样…, failed: [没删掉的文件名]}（比如 csv 正在 Excel 里开着）。
    日志文件读不出来、改不了就抛 OSError，这时什么都还没删"""
    sel = _select(store, key, before)
    folder = store.folder_dir(key)
    failed = []

    def attempt(path, fn, *args):
        try:
            fn(path, *args)
        except FileNotFoundError:
            pass
        except OSError:
            failed.append(os.path.basename(path))

    # 日志先改：改成了，这些记录就算删了；后面的图片万一没删完，下次清理会当成"没有记录认领的图"再删一次
    _keep_lines(store.jsonl_path(key), lambda raw, d: bool(before) and (d is None or d.get('id') not in sel.ids))
    for p in sel.images:
        attempt(p, os.remove)
    # csv、html 是由日志生成的，下次启动这个网站的服务时会照剩下的记录重新生成
    base = os.path.splitext(PLATFORM_BY_KEY[key]['jsonl'])[0]
    if sel.ids or not before:
        for n in (os.listdir(folder) if os.path.isdir(folder) else []):
            if re.fullmatch(re.escape(base) + r'(_[0-9A-Za-z-]+)?\.(csv|html)(\.tmp)?', n):
                attempt(os.path.join(folder, n), os.remove)
    attempt(store.viewed_path(key), _keep_dict, (lambda d: dict(d, ids=[i for i in d.get('ids') or [] if i not in sel.ids])) if before else None)
    for p in store.recheck_paths(key) or ():
        attempt(p, _keep_dict, (lambda d: {k: v for k, v in d.items() if k not in sel.ids}) if before else None)
    for name in EXTRA_LINES.get(key, ()):
        attempt(os.path.join(folder, name), _keep_lines, lambda raw, d: bool(before) and (d is None or not _old(d.get('at'), before)))
    for name in EXTRA_WHOLE.get(key, ()) if not before else ():
        attempt(os.path.join(folder, name), os.remove)
    for name in TEXT_LOGS.get(key, ()):
        attempt(os.path.join(folder, name), _keep_lines, lambda raw, d: bool(before) and raw[:10] >= before.encode('ascii'))
    return dict(_brief(sel), failed=failed)


def trim_run_log(path, names, before=''):
    """运行记录里，这几个网站的那些行（里面有每份卷子的分数和 AI 读到的字）也一起删掉。
    一行的写法是「2026-10-27 18:00:01 [智学网] …」（core.emit 写的）。返回改成了没有"""
    tags = tuple(('[%s] ' % n).encode('utf-8') for n in names)
    try:
        _keep_lines(path, lambda raw, d: not (raw[20:].startswith(tags) and (not before or raw[:10] < before.encode('ascii'))))
        return True
    except OSError:
        return False
