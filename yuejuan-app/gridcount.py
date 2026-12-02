# -*- coding: utf-8 -*-
r"""
数作文写到了答题卡的第几格（和老师看格子旁印的 ▲200 / ▲400… 标记一个数法：标题那一行、段末的空格都算）。
只认一种答题卡：每栏 24 行、每行 22 格，一张图一栏。认不出来返回 None，改用 AI 抄写的字数。
"""
ROWS, COLS, H_RATIO, W_RATIO = 24, 22, 0.927, 0.901      # 格子区高度约是图高的 0.927、宽度约是图宽的 0.901
TOP_RATIO = 0.041      # 格子顶边离图片上沿约是图高的 4.1%
GAP_ROWS = 4           # 连续空了这么多行以后又出现的墨迹不算字（作文是连着写的；多半是边框、杂点）
MARKS = (200, 400, 600, 800, 900, 1000)      # 印着 ▲ 标记的格：数的时候跳过


def _page_rows(d, k):
    """第 k 张图每一行写了字的格子：[(行号, [格号…])]；认不出格子返回 None"""
    import numpy as np
    h, w = d.shape
    if not (1.1 < h / w < 1.5):      # 不是一栏答题卡的样子（比如两栏拼成一张的照片）
        return None
    prof = d[:, int(w * 0.05):int(w * 0.95)].mean(axis=1)
    longy = np.where(prof > 0.5)[0]
    longx = np.where(d.mean(axis=0) > 0.5)[0]
    tops = [y for y in longy if y < 0.1 * h]
    lefts, rights = [x for x in longx if x < 0.1 * w], [x for x in longx if x > 0.9 * w]
    if not tops or not (lefts or rights):
        return None
    # 取离“图高 4.1%”最近的长横线当格子顶边；不能取最靠下的那条：学生写的一道长横线（破折号、下划线）会被当成顶边，整张格子往下错一行
    expect_top = TOP_RATIO * h
    near_top = [y for y in longy if abs(y - expect_top) <= 25]
    top = min(near_top, key=lambda y: abs(y - expect_top)) if near_top else max(tops)
    # 左右边框有一边扫得淡、断断续续时，用另一边加格子区宽度推出来
    gx0 = max(lefts) if lefts else min(rights) - W_RATIO * w
    gx1 = min(rights) if rights else max(lefts) + W_RATIO * w
    expect = top + H_RATIO * h
    near = [y for y in longy if abs(y - expect) <= 15]
    bot = min(near, key=lambda y: abs(y - expect)) if near else expect
    pitch = (bot - top) / ROWS
    if not 40 <= pitch <= 140:
        return None
    s = np.zeros_like(d)      # 只留笔画：十字腐蚀，去掉 1～2 像素粗的格子虚线
    s[1:-1, 1:-1] = d[1:-1, 1:-1] & d[:-2, 1:-1] & d[2:, 1:-1] & d[1:-1, :-2] & d[1:-1, 2:]
    cw, masked = (gx1 - gx0) / COLS, set()
    for n in MARKS:           # 第 n 格的 ▲ 印在这一行和下一行的交界处，扫描后可能落在任一行：同一列两行都跳过
        g, col = (n - 1) // COLS, (n - 1) % COLS
        for gr in (g, g + 1):
            if gr // ROWS == k:
                masked.add((gr % ROWS, col))
    rows = []
    for r in range(ROWS):
        band = s[int(top + r * pitch + 0.12 * pitch):int(top + (r + 1) * pitch - 0.12 * pitch)]
        rows.append((r, [c for c in range(COLS) if (r, c) not in masked and band[:, int(gx0 + c * cw) + 3:int(gx0 + (c + 1) * cw) - 3].sum() > 60]))
    return rows


def cells(files):
    """写到了第几格（几张图按顺序接起来数）；一个字都没写是 0，数不了是 None"""
    import numpy as np
    from PIL import Image
    last, prev, empty = None, [], 0
    for k, f in enumerate(files):
        rows = _page_rows(np.asarray(Image.open(f).convert('L')) < 128, k)
        if rows is None:
            return None
        for r, cs in rows:
            # 前一行是空的、这一行只有一格有墨迹：多半是杂点；已经连续空了好几行、后面又冒出来的也不算
            if cs and not (len(cs) == 1 and not prev) and not (last is not None and empty >= GAP_ROWS):
                last = k * ROWS * COLS + r * COLS + cs[-1] + 1
            empty = 0 if cs else empty + 1
            prev = cs
    return last or 0
