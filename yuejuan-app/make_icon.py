# -*- coding: utf-8 -*-
r"""
软件的图标：绿底上的一片橙子。改图标就改这个脚本，再跑一遍（在 PowerShell 里跑，Git Bash 里起的无头 Edge 会空手退出）：

  python -X utf8 make_icon.py                   生成下面这些文件
  python -X utf8 make_icon.py --preview 图.png   各个尺寸排在一起看：浅底、深底，小的再放大

  app.ico                                   exe、窗口、任务栏
  ui\logo.svg                               界面左上角和「关于」
  ..\yuejuan-ext\icons\icon16～128.png       浏览器扩展
  ..\docs\img\logo.png                      README

图是矢量的，用 Edge 画成位图。48 像素以上都是同一张图；再小的一个尺寸一套数：瓣数少一点、不要高光，
圆的边压在整像素上——直接把大图缩小，细的地方会糊成一团。
"""
import base64
import io
import math
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXT_ICONS = os.path.join(ROOT, 'yuejuan-ext', 'icons')

GREEN, SHADE = '#3F9C78', '#368C6A'                        # 底板、橙子的影子
PEEL, PITH, FLESH, LIGHT = '#FF8A1E', '#FFF1DA', '#FFA33A', '#FFC173'   # 皮、白瓤、果肉、果肉上的高光

ICO_SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 56, 60, 64, 72, 80, 96, 128, 256)   # Windows 各种缩放比例下会用到的
EXT_SIZES = (16, 24, 32, 48, 128)

# 画布 1024×1024，底板占满。peel 皮多厚，pith 果肉离皮多远，core 果肉的尖离圆心多远，soft 果肉的角有多圆，
# n 几瓣，first 第一瓣朝哪（0 是正右），share 一瓣占它那一格的几成
LARGE = dict(R=378, peel=40, pith=46, core=80, soft=18, n=10, first=18, share=.66, light=True, shade=20)

# 小尺寸：边长 -> 一套数（单位是像素，底板的边长是 边长 - 2 × margin(边长)）
SMALL = {
    16: dict(R=7, peel=1, pith=1, core=1.6, soft=.35, n=8, first=0, share=.5),
    20: dict(R=8, peel=1, pith=1, core=1.6, soft=.35, n=8, first=22.5, share=.5),
    24: dict(R=9, peel=1, pith=1, core=1.6, soft=.35, n=8, first=22.5, share=.5),
    28: dict(R=10, peel=1, pith=1.1, core=1.8, soft=.4, n=10, first=18, share=.6),
    30: dict(R=11, peel=1.1, pith=1.2, core=2, soft=.45, n=10, first=18, share=.62),
    32: dict(R=12, peel=1.2, pith=1.3, core=2, soft=.45, n=10, first=18, share=.62),
    36: dict(R=13, peel=1.3, pith=1.4, core=2.3, soft=.5, n=10, first=18, share=.64),
    40: dict(R=15, peel=1.5, pith=1.6, core=2.6, soft=.6, n=10, first=18, share=.64),
    42: dict(R=15, peel=1.5, pith=1.6, core=2.6, soft=.6, n=10, first=18, share=.64),
}


def margin(size):
    """图标四周留几个像素（Windows 的图标一般都不贴边）：取整，底板的四条边才不会糊"""
    return round(size * 0.03)


def tile():
    """底板：超椭圆（n = 5），每个象限用两段三次贝塞尔（离真的超椭圆最多差 0.16）"""
    a, k, c, s = 512.0, 445.72, 247.67, 72.05
    d, quarter = '', [(a, c), (k + s, k - s), (k, k), (k - s, k + s), (c, a), (0, a)]
    for cos, sin in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        pts = ['%g %g' % (round(512 + x * cos - y * sin, 1), round(512 + x * sin + y * cos, 1)) for x, y in quarter]
        d += 'C' + ' '.join(pts[:3]) + 'C' + ' '.join(pts[3:])
    return 'M1024 512' + d + 'Z'


def svg(R, peel, pith, core, soft, n, first, share, light=False, shade=0, pad=0):
    """一张 SVG。pad：四周留多少（同样的单位）"""
    def at(r, a):
        return '%g %g' % (round(512 + r * math.cos(a), 1), round(512 + r * math.sin(a), 1))
    outer, half = R - peel - pith - soft, math.radians(180.0 / n * share)
    piece = '<path d="M%sL%sA%g %g 0 0 1 %sZ" fill="%s" stroke="%s" stroke-width="%g" stroke-linejoin="round"/>' % (
        at(core + soft, 0), at(outer, -half), outer, outer, at(outer, half), FLESH, FLESH, soft * 2)
    if light:
        piece += '<path d="M%sL%s" stroke="%s" stroke-width="21" stroke-linecap="round"/>' % (at(159, -.06), at(246, -.07), LIGHT)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="%g %g %g %g">' % (-pad, -pad, 1024 + 2 * pad, 1024 + 2 * pad),
           '<defs><g id="p">%s</g></defs>' % piece, '<path d="%s" fill="%s"/>' % (tile(), GREEN)]
    if shade:
        out.append('<circle cx="512" cy="%g" r="%g" fill="%s"/>' % (512 + shade, R, SHADE))
    out.append('<circle cx="512" cy="512" r="%g" fill="%s"/>' % (R, PEEL))
    out.append('<circle cx="512" cy="512" r="%g" fill="%s"/>' % (R - peel, PITH))
    out += ['<use href="#p" transform="rotate(%g 512 512)"/>' % (first + 360.0 / n * i) for i in range(n)]
    return '\n'.join(out + ['</svg>']) + '\n'


def svg_for(size):
    if size not in SMALL:
        return svg(**LARGE)
    unit = 1024.0 / (size - 2 * margin(size))
    return svg(**{k: v * unit if k in ('R', 'peel', 'pith', 'core', 'soft') else v for k, v in SMALL[size].items()})


def raster(page, text, px):
    """在网页里把 SVG 画成 px×px 的位图"""
    url = page.js('''(async () => { const img = new Image(), c = document.createElement('canvas'); img.src = 'data:image/svg+xml;base64,%s'; await img.decode();
        c.width = c.height = %d; c.getContext('2d').drawImage(img, 0, 0, %d, %d); return c.toDataURL('image/png'); })()'''
                  % (base64.b64encode(text.encode('utf-8')).decode(), px, px, px))
    return Image.open(io.BytesIO(base64.b64decode(url.split(',')[1]))).convert('RGBA')


def render(sizes):
    """{边长: 图}。先画大好几倍再缩小，边缘才平滑"""
    sys.path.insert(0, os.path.join(HERE, 'dev'))
    import cdp
    page, out = cdp.Edge(400, 300), {}
    try:
        page.goto('about:blank')
        for s in sizes:
            m = margin(s)
            t = s - 2 * m
            big = raster(page, svg_for(s), t * (16 if t <= 128 else 8 if t <= 256 else 4))
            out[s] = Image.new('RGBA', (s, s), (0, 0, 0, 0))
            out[s].paste(big.resize((t, t), Image.BOX), (m, m))
    finally:
        page.close()
    return out


def preview(path):
    sizes = [s for s in ICO_SIZES if s <= 128]
    icons, gap, zoom = render(sizes), 16, {16: 10, 20: 9, 24: 8, 28: 7, 30: 7, 32: 6, 36: 6, 42: 5, 48: 5}
    w = max(sum(s + gap for s in sizes), sum(s * z + gap for s, z in zoom.items())) + gap
    sheet = Image.new('RGB', (w, 2 * (128 + 2 * gap) + 250 + 2 * gap), (255, 255, 255))
    ImageDraw.Draw(sheet).rectangle([0, 128 + 2 * gap, w, 2 * (128 + 2 * gap)], fill=(32, 35, 41))
    for row in (0, 1):
        x = gap
        for s in sizes:
            sheet.paste(icons[s], (x, row * (128 + 2 * gap) + gap + 128 - s), icons[s])
            x += s + gap
    x = gap
    for s, z in zoom.items():
        big = icons[s].resize((s * z, s * z), Image.NEAREST)
        sheet.paste(big, (x, 2 * (128 + 2 * gap) + gap), big)
        x += s * z + gap
    sheet.save(path)


def main():
    if '--preview' in sys.argv:
        preview(sys.argv[sys.argv.index('--preview') + 1])
        return
    icons = render(sorted({*ICO_SIZES, *EXT_SIZES}))
    icons[256].save(os.path.join(HERE, 'app.ico'), format='ICO', sizes=[(s, s) for s in ICO_SIZES],
                    append_images=[icons[s] for s in ICO_SIZES if s != 256])
    for s in EXT_SIZES:
        icons[s].save(os.path.join(EXT_ICONS, 'icon%d.png' % s), optimize=True)
    icons[256].save(os.path.join(ROOT, 'docs', 'img', 'logo.png'), optimize=True)
    with open(os.path.join(HERE, 'ui', 'logo.svg'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(svg(**LARGE, pad=32))
    print('图标都画好了')


if __name__ == '__main__':
    main()
