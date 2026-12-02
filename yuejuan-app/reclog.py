# -*- coding: utf-8 -*-
r"""
一个网站的阅卷记录：阅卷记录\<网站名>\ 里的 jsonl（一行一次变化，同一份卷子按 id 合并）和答题图。

3.0 起的记录带 "v": 3、qid（哪道题）、q（题目的名字、满分……），id 是“题目|卷子”：不同的题、不同的考试不会混到一起。
以前的记录（没有 v）原样留着，日志页照样能看。
"""
import collections
import json
import os
import re
import threading
import time

EXT = {'image/png': '.png', 'image/webp': '.webp', 'image/gif': '.gif', 'image/bmp': '.bmp'}


class SiteLog:
    def __init__(self, folder, jsonl, pictures):
        self.folder, self.path = folder, os.path.join(folder, jsonl)
        self.pictures = pictures
        self.lock = threading.RLock()
        self.entries = None
        self.rev = 0

    def load(self):
        """{id: 记录}，保持首次出现的顺序"""
        with self.lock:
            if self.entries is None:
                self.entries = collections.OrderedDict()
                try:
                    with open(self.path, encoding='utf-8', errors='replace') as f:      # 断电时写了半个字之类：坏的只是那一行
                        for line in f:
                            try:
                                e = json.loads(line)
                            except ValueError:
                                continue
                            if isinstance(e, dict) and isinstance(e.get('id'), str):
                                self.entries.setdefault(e['id'], {}).update(e)
                except OSError:
                    pass
            return self.entries

    def forget(self):
        """记录清理过了：内存里的也扔掉，下次重新读"""
        with self.lock:
            self.entries = None
            self.rev += 1

    def count(self):
        return len(self.load())

    def get(self, eid):
        with self.lock:
            e = self.load().get(eid)
            return dict(e) if e else None

    def of(self, qid):
        """某道题的记录，按先后"""
        with self.lock:
            return [dict(e) for e in self.load().values() if e.get('qid') == qid]

    def put(self, entry):
        """记一笔（合并进内存、追加到文件），返回合并后的这一条"""
        with self.lock:
            es = self.load()
            es.setdefault(entry['id'], {}).update(entry)
            os.makedirs(self.folder, exist_ok=True)
            with open(self.path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(entry, ensure_ascii=False) + '\n')
            self.rev += 1
            return dict(es[entry['id']])

    def next_no(self, qid):
        """这道题的下一份是第几份"""
        with self.lock:
            return 1 + max([e.get('n') or 0 for e in self.load().values() if e.get('qid') == qid] or [0])

    def save_images(self, stem, datas):
        """答题图存进文件夹，返回相对路径（日志里记的就是它）。datas：[(字节, 类型)]"""
        d = os.path.join(self.folder, self.pictures)
        os.makedirs(d, exist_ok=True)
        stem = '%s_%s' % (time.strftime('%Y%m%d%H%M%S'), re.sub('[^0-9A-Za-z]', '', stem)[-12:] or 'x')
        out = []
        for i, (data, ctype) in enumerate(datas, 1):
            name = '%s_%d%s' % (stem, i, EXT.get(ctype, '.jpg'))
            with open(os.path.join(d, name), 'wb') as f:
                f.write(data)
            out.append(self.pictures + '/' + name)
        return out

    def images(self, e):
        """这一份的答题图（字节）；文件不在的跳过"""
        out = []
        for rel in e.get('imageFiles') or []:
            try:
                with open(os.path.join(self.folder, *str(rel).split('/')), 'rb') as f:
                    out.append(f.read())
            except OSError:
                continue
        return out
