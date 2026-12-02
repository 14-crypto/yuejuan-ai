# -*- coding: utf-8 -*-
r"""
老师放进来的文件 -> 图片和文字：图片（jpg、png、webp、bmp、gif、tif，装了系统解码器的还有 heic）、PDF、Word（docx）、文本。

  read(name, data) -> {'pages': [PIL 图…], 'text': '…', 'note': '给老师的提醒'}；读不了抛 Unreadable('为什么')

PDF 和 HEIC 用 Windows 自带的（Windows.Data.Pdf、Windows.Graphics.Imaging，经 pythonnet 调），不用另带一个库。
"""
import io
import os
import re
import zipfile
from xml.etree import ElementTree

MAX_PAGES = 20          # 一个文件最多要几页（一道题用不着更多；整本书放进来只会又慢又贵）
MAX_SIDE = 2200         # 页面最长边多少像素：A4 上的小五号字也看得清
IMAGE_EXT = ('.jpg', '.jpeg', '.jfif', '.png', '.webp', '.bmp', '.gif', '.tif', '.tiff')


class Unreadable(Exception):
    """读不了：给老师看的原因"""


def read(name, data):
    ext = os.path.splitext(name or '')[1].lower()
    if not data:
        raise Unreadable('「%s」是空的' % name)
    if data[:5] == b'%PDF-' or ext == '.pdf':
        return _pdf(name, data)
    if data[:4] == b'PK\x03\x04' and (ext in ('.docx', '.docm', '.dotx') or _is_docx(data)):
        return _docx(name, data)
    if ext in ('.doc', '.wps', '.rtf'):
        raise Unreadable('「%s」是老格式的 Word / WPS 文件，读不了。用 Word 或 WPS 打开它，另存为 .docx 或 PDF 再放进来；也可以直接截图粘贴' % name)
    if ext in ('.ppt', '.pptx', '.xls', '.xlsx'):
        raise Unreadable('「%s」这种文件读不了，截图粘贴进来就行' % name)
    if ext in ('.txt', '.md'):
        return {'pages': [], 'text': _decode(data), 'note': ''}
    if ext in ('.heic', '.heif') or data[4:12] in (b'ftypheic', b'ftypheix', b'ftypmif1', b'ftypheif'):
        try:
            data = _system_decode(data)
        except Exception:
            raise Unreadable('「%s」是 iPhone 的 HEIC 照片，这台电脑还不认这种格式。在手机上把它发给自己（微信选“原图”以外的方式会自动转成 jpg），或者截图粘贴进来' % name)
    return {'pages': _images(name, data), 'text': '', 'note': ''}


def _decode(data):
    for enc in ('utf-8-sig', 'gb18030', 'utf-16'):
        try:
            return data.decode(enc).strip()
        except UnicodeDecodeError:
            continue
    return data.decode('utf-8', 'replace').strip()


def shrink(im, side=MAX_SIDE):
    from PIL import Image
    m = max(im.size)
    return im if m <= side else im.resize((round(im.width * side / m), round(im.height * side / m)), Image.LANCZOS)


def _images(name, data):
    from PIL import Image, ImageSequence
    import aicall
    try:
        im = Image.open(io.BytesIO(data))
        many = im.format in ('TIFF',) and getattr(im, 'n_frames', 1) > 1
        if many:
            out = []
            for fr in ImageSequence.Iterator(im):
                out.append(shrink(fr.convert('RGB')))
                if len(out) >= MAX_PAGES:
                    break
            return out
        return [shrink(aicall.open_image(data))]
    except Exception:
        raise Unreadable('「%s」打不开，可能不是图片，或者文件坏了' % name)


# ---------------- Windows 自带的 PDF、图片解码 ----------------
def _winrt():
    """(取 WinRT 类型, 等异步操作, 等异步动作, 流转成字节)"""
    import clr
    clr.AddReference('System.Runtime.WindowsRuntime')
    import System
    from System import Array, Object, Type

    def get(name):
        t = Type.GetType('%s, %s, ContentType=WindowsRuntime' % (name, name.rsplit('.', 1)[0]))
        if t is None:
            raise OSError('系统里没有 %s' % name)
        return t
    tail = ', System.Runtime.WindowsRuntime, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089'
    tasks = [m for m in Type.GetType('System.WindowsRuntimeSystemExtensions' + tail).GetMethods() if m.Name == 'AsTask' and len(m.GetParameters()) == 1]
    of_op = [m for m in tasks if m.IsGenericMethod and m.GetParameters()[0].ParameterType.Name == 'IAsyncOperation`1'][0]
    of_act = [m for m in tasks if not m.IsGenericMethod][0]
    as_stream = [m for m in Type.GetType('System.IO.WindowsRuntimeStreamExtensions' + tail).GetMethods() if m.Name == 'AsStream'][0]

    def wait(task):
        if not task.GetType().GetMethod('Wait', Array[Type]([Type.GetType('System.Int32')])).Invoke(task, Array[Object]([System.Int32(60000)])):
            raise OSError('等太久了')

    def op(o, t):
        task = of_op.MakeGenericMethod(Array[Type]([t])).Invoke(None, Array[Object]([o]))
        wait(task)
        return task.GetType().GetProperty('Result').GetValue(task)

    def act(o):
        wait(of_act.Invoke(None, Array[Object]([o])))

    def call(t, obj, name, *args):
        m = [m for m in t.GetMethods() if m.Name == name and len(m.GetParameters()) == len(args)][0]
        return m.Invoke(obj, Array[Object](list(args)))

    def stream(data=b''):
        """内存里的流；给了 data 就先写进去"""
        st = System.Activator.CreateInstance(get('Windows.Storage.Streams.InMemoryRandomAccessStream'))
        if data:
            net = as_stream.Invoke(None, Array[Object]([st]))
            net.Write(System.Array[System.Byte](data), 0, len(data))
            net.Flush()
            net.Position = 0
        return st

    def bytes_of(st):
        net = as_stream.Invoke(None, Array[Object]([st]))
        net.Position = 0
        ms = System.IO.MemoryStream()
        net.CopyTo(ms)
        return bytes(ms.ToArray())
    return System, get, op, act, call, stream, bytes_of


def _pdf(name, data):
    from PIL import Image
    try:
        System, get, op, act, call, stream, bytes_of = _winrt()
        PD, RO = get('Windows.Data.Pdf.PdfDocument'), get('Windows.Data.Pdf.PdfPageRenderOptions')
    except Exception:
        raise Unreadable('这台电脑打不开 PDF，把要用的那几页截图粘贴进来就行')
    try:
        doc = op(call(PD, None, 'LoadFromStreamAsync', stream(data)), PD)
    except Exception as e:
        if 'password' in str(e).lower() or '密码' in str(e):
            raise Unreadable('「%s」有密码，打不开。截图粘贴进来就行' % name)
        raise Unreadable('「%s」打不开：PDF 文件坏了，或者有密码' % name)
    n = int(str(PD.GetProperty('PageCount').GetValue(doc)))
    pages = []
    for i in range(min(n, MAX_PAGES)):
        page = call(PD, doc, 'GetPage', System.UInt32(i))
        P = page.GetType()
        size = P.GetProperty('Size').GetValue(page)
        w, h = (float(str(size.GetType().GetProperty(k).GetValue(size))) for k in ('Width', 'Height'))
        k = MAX_SIDE / max(w, h, 1)
        opt = System.Activator.CreateInstance(RO)
        RO.GetProperty('DestinationWidth').SetValue(opt, System.UInt32(max(1, round(w * k))))
        RO.GetProperty('DestinationHeight').SetValue(opt, System.UInt32(max(1, round(h * k))))
        out = stream()
        act(call(P, page, 'RenderToStreamAsync', out, opt))
        pages.append(shrink(Image.open(io.BytesIO(bytes_of(out))).convert('RGB')))      # 系统会按屏幕缩放再放大一些，缩回来
    if not pages:
        raise Unreadable('「%s」里没有页' % name)
    return {'pages': pages, 'text': '', 'note': '「%s」有 %d 页，只用了前 %d 页' % (name, n, MAX_PAGES) if n > MAX_PAGES else ''}


def _system_decode(data):
    """用系统的图片解码器打开（HEIC 要装了「HEIF 图像扩展」才行），转成 PNG 的字节"""
    System, get, op, act, call, stream, bytes_of = _winrt()
    BD, BE, SB = get('Windows.Graphics.Imaging.BitmapDecoder'), get('Windows.Graphics.Imaging.BitmapEncoder'), get('Windows.Graphics.Imaging.SoftwareBitmap')
    dec = op(call(BD, None, 'CreateAsync', stream(data)), BD)
    fmt = get('Windows.Graphics.Imaging.BitmapPixelFormat')
    alpha = get('Windows.Graphics.Imaging.BitmapAlphaMode')
    bmp = op(call(BD, dec, 'GetSoftwareBitmapAsync', System.Enum.Parse(fmt, 'Bgra8'), System.Enum.Parse(alpha, 'Premultiplied')), SB)
    out = stream()
    enc = op(call(BE, None, 'CreateAsync', BE.GetProperty('PngEncoderId').GetValue(None), out), BE)
    call(BE, enc, 'SetSoftwareBitmap', bmp)
    act(call(BE, enc, 'FlushAsync'))
    return bytes_of(out)


# ---------------- Word ----------------
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
V = '{urn:schemas-microsoft-com:vml}'


def _is_docx(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return 'word/document.xml' in z.namelist()
    except zipfile.BadZipFile:
        return False


def _math(e):
    """Word 的公式 -> 普通文字：分数 a/b、根号 √()、上下标 ^ _"""
    tag = e.tag.replace(M, '') if e.tag.startswith(M) else ''
    inner = lambda x: ''.join(_math(c) for c in x) if x is not None else ''      # noqa: E731
    wrap = lambda t: t if len(t) <= 1 or re.fullmatch(r'[\dπ.]+|[A-Za-z]', t) else '(%s)' % t      # noqa: E731
    if tag == 't':
        return e.text or ''
    if tag == 'f':
        return '%s/%s' % (wrap(inner(e.find(M + 'num'))), wrap(inner(e.find(M + 'den'))))
    if tag == 'rad':
        deg = inner(e.find(M + 'deg'))
        return '%s√%s' % ('' if not deg.strip() else '(%s次)' % deg, wrap(inner(e.find(M + 'e'))))
    if tag in ('sSup', 'sSub', 'sSubSup'):
        out = wrap(inner(e.find(M + 'e')))
        if e.find(M + 'sub') is not None:
            out += '_' + wrap(inner(e.find(M + 'sub')))
        if e.find(M + 'sup') is not None:
            out += '^' + wrap(inner(e.find(M + 'sup')))
        return out
    if tag == 'd':
        pr = e.find(M + 'dPr')
        get = lambda n, d: (pr.find(M + n).get(M + 'val', d) if pr is not None and pr.find(M + n) is not None else d)      # noqa: E731
        return get('begChr', '(') + ','.join(inner(x) for x in e.findall(M + 'e')) + get('endChr', ')')
    if tag == 'acc':
        pr = e.find(M + 'accPr')
        ch = pr.find(M + 'chr').get(M + 'val', '') if pr is not None and pr.find(M + 'chr') is not None else ''
        return ('向量' if ch in ('⃗', '→') else '') + inner(e.find(M + 'e'))
    if tag.endswith('Pr'):
        return ''
    return inner(e)


def _docx(name, data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        root = ElementTree.fromstring(z.read('word/document.xml'))
        try:
            rels = ElementTree.fromstring(z.read('word/_rels/document.xml.rels'))
        except KeyError:
            rels = []
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        raise Unreadable('「%s」打不开：Word 文件坏了，或者有密码' % name)
    target = {r.get('Id'): r.get('Target', '') for r in rels}
    pages, odd, formulas = [], 0, 0

    def picture(rid):
        nonlocal odd
        from PIL import Image
        path = 'word/' + target.get(rid, '').lstrip('/').replace('word/', '', 1)
        try:
            raw = z.read(path)
            im = Image.open(io.BytesIO(raw))
            im.load()
        except Exception:
            odd += 1                      # wmf / emf 之类（老的公式编辑器），打不开
            return ''
        if max(im.size) < 24 or len(pages) >= MAX_PAGES:
            return ''
        import aicall
        pages.append(shrink(aicall.open_image(raw)))
        return '［图 %d］' % len(pages)

    def run(e):
        nonlocal odd, formulas
        out = ''
        for c in e:
            t = c.tag
            if t == W + 't':
                out += c.text or ''
            elif t == W + 'tab':
                out += '　'
            elif t in (W + 'br', W + 'cr'):
                out += '\n'
            elif t in (M + 'oMath', M + 'oMathPara'):
                formulas += 1
                out += _math(c)
            elif t == A + 'blip':
                out += picture(c.get(R + 'embed'))
            elif t == V + 'imagedata':
                out += picture(c.get(R + 'id'))
            elif t in (W + 'rPr', W + 'pPr', W + 'instrText', W + 'del'):
                continue
            elif t == W + 'tbl':
                out += table(c)
            elif t == '{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent':
                out += run(c[0]) if len(c) else ''
            else:
                out += run(c)
        return out

    def table(e):
        rows = []
        for tr in e.iter(W + 'tr'):
            rows.append(' | '.join(' '.join(run(p).strip() for p in tc.iter(W + 'p')).strip() for tc in tr.findall(W + 'tc')))
        return '\n'.join(rows) + '\n'

    lines = []
    body = root.find(W + 'body')
    for block in (body if body is not None else []):
        if block.tag == W + 'p':
            lines.append(run(block))
        elif block.tag == W + 'tbl':
            lines.append(table(block))
        elif block.tag == W + 'sdt':
            lines.append(run(block))
    out = re.sub(r'\n{3,}', '\n\n', '\n'.join(x.rstrip() for x in lines)).strip()
    if not out and not pages:
        raise Unreadable('「%s」里没有读到内容，截图粘贴进来就行' % name)
    note = ''
    if odd:
        note = '「%s」里有 %d 处公式或图是老格式的，读不出来。那几处请截图补上，或者整道题截图粘贴' % (name, odd)
    elif formulas >= 6:
        note = '「%s」里公式比较多，转成文字容易走样，截图粘贴更稳' % name
    return {'pages': pages, 'text': out[:30000], 'note': note}
