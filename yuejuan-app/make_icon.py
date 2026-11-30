# -*- coding: utf-8 -*-
"""
画「AI 阅卷助手」的图标：纯平面、单色，不用渐变、光效、星光。

三个方案（--variant 选）：
  paper  蓝底 + 白色答题纸 + 红勾
  tick   白底 + 一笔红勾（像老师批改时打的勾，起笔细、转折处粗、收笔渐细）
  seal   红底白字的"阅"（像批改用的印章，楷体）
输出：app.ico（exe、窗口标题栏、任务栏用，16～256 各尺寸）和 ..\\yuejuan-ext\\icons\\icon16/32/48/128.png（浏览器扩展用）
小尺寸（≤24px）单独画简化版：去掉细节、笔画加粗。

用法：python make_icon.py --variant paper        生成图标
      python make_icon.py --preview 输出.png      三个方案并排预览
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
EXT_ICONS = os.path.join(os.path.dirname(HERE), 'yuejuan-ext', 'icons')
FONTS = r'C:\Windows\Fonts'
M = 2048  # 在 2048×2048 上画，缩小后边缘自然平滑
DEFAULT = 'paper'

BLUE = (37, 99, 235)
RED = (226, 54, 48)
SEAL_RED = (196, 43, 36)
WHITE = (255, 255, 255)
LINE = (203, 213, 236)     # 纸上的字行
BORDER = (214, 219, 226)   # 白底方案的描边


def squircle(size, inset, n=4.6):
    """圆角方块的蒙版（超椭圆，比普通圆角矩形的拐角更顺）"""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    c, a = (size - 1) / 2, size / 2 - inset
    v = np.abs((xx - c) / a) ** n + np.abs((yy - c) / a) ** n
    return Image.fromarray(((v <= 1) * 255).astype(np.uint8), 'L')


def base(color, border=None, border_w=0.0):
    inset = 0.035 * M
    img = Image.new('RGBA', (M, M), (border or color) + (255,))
    img.putalpha(squircle(M, inset))
    if border:
        face = Image.new('RGBA', (M, M), color + (255,))
        face.putalpha(squircle(M, inset + border_w * M))
        img.alpha_composite(face)
    return img


def stroke(d, pts, w, color):
    """粗细均匀、两头圆的线"""
    pts = [(x * M, y * M) for x, y in pts]
    w *= M
    d.line(pts, fill=color, width=int(w), joint='curve')
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=color)


def brush_tick(d, color, bold):
    """手写的红勾：短短往右下一笔，再长长往右上挑出去"""
    def bez(p0, p1, p2, n):
        t = np.linspace(0, 1, n)[:, None]
        return (1 - t) ** 2 * np.array(p0) + 2 * (1 - t) * t * np.array(p1) + t ** 2 * np.array(p2)
    a = bez((0.24, 0.50), (0.32, 0.57), (0.41, 0.70), 400)
    b = bez((0.41, 0.70), (0.53, 0.46), (0.79, 0.27), 900)
    pts = np.vstack([a, b[1:]]) * M
    n, k = len(pts), 400 / len(pts)
    t = np.linspace(0, 1, n)
    wmax, w0, w1 = (0.15, 0.08, 0.05) if bold else (0.115, 0.05, 0.028)
    w = np.where(t < k, w0 + (wmax - w0) * (t / k).clip(0, 1) ** 0.6,
                 wmax - (wmax - w1) * ((t - k) / (1 - k)).clip(0, 1) ** 1.15) * M
    for (x, y), r in zip(pts, w / 2):
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)


def draw_paper(level):
    img = base(BLUE)
    d = ImageDraw.Draw(img)
    box = (0.25, 0.18, 0.75, 0.82) if level >= 2 else (0.21, 0.15, 0.79, 0.85)
    d.rounded_rectangle([v * M for v in box], radius=0.05 * M, fill=WHITE + (255,))
    if level >= 2:
        lw = 0.036 * M
        for y, x0, x1 in [(0.29, 0.34, 0.66), (0.375, 0.34, 0.57)]:
            d.rounded_rectangle([x0 * M, y * M - lw / 2, x1 * M, y * M + lw / 2], radius=lw / 2, fill=LINE + (255,))
        stroke(d, [(0.355, 0.59), (0.45, 0.685), (0.645, 0.48)], 0.072, RED)
    else:
        stroke(d, [(0.33, 0.52), (0.46, 0.65), (0.68, 0.39)], 0.11, RED)
    return img


def draw_tick(level):
    img = base(WHITE, BORDER, 0.013 if level >= 2 else 0.05)
    brush_tick(ImageDraw.Draw(img), RED, bold=level == 1)
    return img


def draw_seal(level):
    img = base(SEAL_RED)
    d = ImageDraw.Draw(img)
    path = os.path.join(FONTS, 'STKAITI.TTF')
    if not os.path.exists(path):
        path = os.path.join(FONTS, 'simkai.ttf')
    if level >= 3:  # 印章的内框（32px 以下画了也看不清）
        f, w = 0.12 * M, 0.024 * M
        d.rounded_rectangle([f, f, M - f, M - f], radius=0.09 * M, outline=WHITE + (255,), width=int(w))
        size, sw = 0.58 * M, int(0.004 * M)
    elif level == 2:
        size, sw = 0.74 * M, int(0.012 * M)
    else:
        size, sw = 0.80 * M, int(0.022 * M)
    font = ImageFont.truetype(path, int(size))
    x0, y0, x1, y1 = d.textbbox((0, 0), '阅', font=font, stroke_width=sw)
    d.text(((M - (x1 - x0)) / 2 - x0, (M - (y1 - y0)) / 2 - y0), '阅', font=font,
           fill=WHITE + (255,), stroke_width=sw, stroke_fill=WHITE + (255,))
    return img


VARIANTS = {'paper': ('方案一：答题纸 + 红勾', draw_paper),
            'tick': ('方案二：一笔红勾', draw_tick),
            'seal': ('方案三："阅"字印章', draw_seal)}


def render(variant, sizes):
    masters, out = {}, {}
    for s in sizes:
        level = 3 if s >= 48 else 2 if s >= 32 else 1
        if level not in masters:
            masters[level] = VARIANTS[variant][1](level)
        out[s] = masters[level].resize((s, s), Image.LANCZOS)
    return out


def preview(path):
    """三个方案并排：大图、浅色和深色背景上各尺寸原大、小尺寸放大 5 倍"""
    sizes = [16, 20, 24, 32, 48, 64, 128]
    colw, pad = 460, 24
    rows_y = {'cap': pad, 'big': pad + 44, 'light': pad + 44 + 256 + pad, 'dark': pad + 44 + 256 + pad + 128 + pad}
    zoom_y = rows_y['dark'] + 128 + pad
    sheet = Image.new('RGBA', (pad + colw * 3, zoom_y + 32 * 5 + pad), (243, 243, 243, 255))
    d = ImageDraw.Draw(sheet)
    d.rectangle([0, rows_y['dark'] - pad // 2, sheet.width, rows_y['dark'] + 128 + pad // 2], fill=(32, 32, 32, 255))
    cap = ImageFont.truetype(os.path.join(FONTS, 'msyh.ttc'), 22)
    for i, v in enumerate(VARIANTS):
        x0 = pad + i * colw
        icons = render(v, sizes + [256])
        d.text((x0, rows_y['cap']), VARIANTS[v][0], font=cap, fill=(40, 40, 40, 255))
        sheet.alpha_composite(icons[256], dest=(x0, rows_y['big']))
        for row in ('light', 'dark'):
            x = x0
            for s in sizes:
                sheet.alpha_composite(icons[s], dest=(x, rows_y[row] + 128 - s))
                x += s + 12
        x = x0
        for s in (16, 24, 32):
            sheet.alpha_composite(icons[s].resize((s * 5, s * 5), Image.NEAREST), dest=(x, zoom_y + 32 * 5 - s * 5))
            x += s * 5 + 16
    sheet.save(path)


def main():
    if '--preview' in sys.argv:
        preview(sys.argv[sys.argv.index('--preview') + 1])
        return
    variant = sys.argv[sys.argv.index('--variant') + 1] if '--variant' in sys.argv else DEFAULT
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    icons = render(variant, sizes)
    ico = os.path.join(HERE, 'app.ico')
    icons[256].save(ico, format='ICO', sizes=[(s, s) for s in sizes],
                    append_images=[icons[s] for s in sizes if s != 256])
    os.makedirs(EXT_ICONS, exist_ok=True)
    for s in (16, 32, 48, 128):
        icons[s].save(os.path.join(EXT_ICONS, 'icon%d.png' % s))
    print('已生成（%s）：%s，以及扩展图标 icon16/32/48/128.png' % (VARIANTS[variant][0], ico))


if __name__ == '__main__':
    main()
