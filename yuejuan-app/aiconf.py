# -*- coding: utf-8 -*-
r"""
AI 接口设置：接口地址 + API Key + 模型

转发程序（各网站文件夹里的 *_proxy.py）自己不带地址和 Key，软件「设置」里填的那一份由这里交给它们：
  · 填好了 → 四个转发程序都用它（马上生效，不用重启服务）；没填好 → 服务启动不了，界面提示去「设置」填。
  · 模型：一把 Key 往往能调好多个模型，设置里选哪个就用哪个（转发程序把网页发来的请求里的 model 换成它，MODEL_OVERRIDE）；
         没选就是 DEFAULT_MODEL，也就是四个网站的面板脚本本来写的那个。
另外有「测试」：这把 Key 加这个模型能不能拿来阅卷——查模型列表（不花钱）、再让模型读一张写着四个数字的小图（阅卷靠看答题图，光能聊天不够）。

设置文件里的写法（settings.json）：  "ai": {"base": "https://…", "key_enc": "…", "model": "…"}
  key_enc 是用 Windows 自带的加密（DPAPI）加过密的 Key：只有这台电脑上的这个 Windows 账户解得开，文件被拷走也没用。
  老版本存的是明文的 "key"，migrate() 会换成加密的。
默认的接口地址是空的（每个人填自己的）。想打包一份预先填好地址的发给别人，在本文件旁边放一个 local.json（不进仓库，见 local.example.json）。
"""
import base64
import io
import json
import os
import random
import re
import socket
import ssl
import sys
import time
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import urlparse


def _local_defaults():
    """自己打包时预先填好的默认值：本文件旁边（打包后在 assets 里）的 local.json。没有就是空的。测试时 YJ_NO_LOCAL=1 不读它"""
    here = os.path.join(sys._MEIPASS, 'assets') if hasattr(sys, '_MEIPASS') else os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, 'local.json'), encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) and not os.environ.get('YJ_NO_LOCAL') else {}


_LOCAL = _local_defaults()
DEFAULT_BASE = str(_LOCAL.get('default_base') or '').strip().rstrip('/')
DEFAULT_MODEL = str(_LOCAL.get('default_model') or '').strip() or 'deepseek-v4.1-flash'   # 四个网站的面板脚本本来用的模型：设置里没选模型就用它
NEED_BASE = '先填接口地址（OpenAI 兼容接口的网址，向给你 Key 的人要）'
GRADING_MAX_TOKENS = {'haoyuejuan': 16000}   # 面板脚本阅卷时让模型最多写多少（作文要写评语，长一些）；测试时用同样的数，模型不接受就当场知道
GRADING_MAX_TOKENS_DEFAULT = 8000


# ======================= 填进来的文字：清理、检查 =======================
def _strip(text):
    return (text if isinstance(text, str) else '').strip().strip('"\'“”‘’`').strip()


def clean_key(text):
    """粘贴来的 key 常带空格、换行、引号，有时还连着 Bearer 一起复制。返回 (key, 出错提示)；空的返回 ('', '')"""
    s = _strip(text)
    if s[:7].lower() == 'bearer ':
        s = s[7:].strip()
    if not s:
        return '', ''
    if re.search(r'\s', s):
        return '', 'Key 中间有空格或换行，请重新复制（只要那一串，不要别的字）'
    if not s.isascii():
        return '', 'Key 里有中文或全角字符，请重新复制'
    return s, ''


def clean_base(text):
    """接口地址：补上 https://，去掉末尾的 /、/v1 和 /chat/completions（用的时候 api_root 会拼）。空的就是默认地址（没有默认的就是 ''）。返回 (地址, 出错提示)"""
    s = _strip(text)
    if not s:
        return DEFAULT_BASE, ''
    if '://' not in s:
        s = 'https://' + s
    s = s.rstrip('/')
    s = re.sub(r'/chat/completions$', '', s)
    s = re.sub(r'/v1$', '', s).rstrip('/')
    u = urlparse(s)
    if u.scheme not in ('http', 'https') or not u.netloc or not s.isascii() or re.search(r'\s', s):
        return '', '接口地址看起来不对（应该像 https://api.example.com）'
    return s, ''


def api_root(base):
    """接口地址 -> 真正去调的那一层，后面直接接 /models、/chat/completions。
    一般要补 /v1；地址末尾已经带着版本号的（有的平台是 …/v3、…/v4）就照它的来"""
    base = base.rstrip('/')
    return base if not base or re.search(r'/v\d+$', base) else base + '/v1'


def clean_model(text):
    """模型名：去掉两头的空格、引号；空的就用默认的。返回 (模型名, 出错提示)"""
    s = _strip(text)
    if not s:
        return DEFAULT_MODEL, ''
    if re.search(r'\s', s) or not s.isascii() or len(s) > 120:
        return '', '模型名不对：不能有空格、中文或全角字符（应该像 %s）' % DEFAULT_MODEL
    return s, ''


def _ai_part(s):
    """settings 里的 "ai" 那一段；设置文件被手改坏了（不是字典）就当没填"""
    a = s.get('ai') if isinstance(s, dict) else None
    return a if isinstance(a, dict) else {}


# ---------- Key 的加密（Windows 自带的 DPAPI）----------
def _dpapi(name, data):
    """CryptProtectData / CryptUnprotectData；失败返回 None"""
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [('n', wintypes.DWORD), ('p', ctypes.POINTER(ctypes.c_char))]

    def blob(b):
        buf = ctypes.create_string_buffer(b, len(b))
        return Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf
    try:
        crypt, k32 = ctypes.WinDLL('crypt32'), ctypes.WinDLL('kernel32')
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        (src, _a), (salt, _b), out = blob(data), blob(b'AIYueJuanZhuShou'), Blob()
        if not getattr(crypt, name)(ctypes.byref(src), None, ctypes.byref(salt), None, None, 1, ctypes.byref(out)):   # 1：不弹任何界面
            return None
        try:
            return ctypes.string_at(out.p, out.n)
        finally:
            k32.LocalFree(out.p)
    except (OSError, AttributeError):
        return None


def protect(text):
    """加密成一串能放进 JSON 的字；加不了（不是 Windows 之类）返回 ''"""
    b = _dpapi('CryptProtectData', text.encode('utf-8'))
    return base64.b64encode(b).decode('ascii') if b else ''


_plain = {}   # 密文 -> 明文：界面每秒要看一次有没有 Key，别每次都解


def unprotect(text):
    """解密；解不开（换了电脑、换了 Windows 账户、文件被改坏）返回 None"""
    if text in _plain:
        return _plain[text]
    try:
        b = _dpapi('CryptUnprotectData', base64.b64decode(text, validate=True))
        out = b.decode('utf-8') if b else None
    except (ValueError, TypeError):
        out = None
    if len(_plain) > 20:
        _plain.clear()
    if out is not None:
        _plain[text] = out
    return out


def _stored_key(a):
    enc = a.get('key_enc')
    if isinstance(enc, str) and enc:
        return unprotect(enc) or ''
    return a.get('key')      # 老版本存的明文


def from_settings(s):
    """从 settings.json 的内容里取 (接口地址, key)；没填就是 ''"""
    a = _ai_part(s)
    base, err = clean_base(a.get('base'))
    key, _ = clean_key(_stored_key(a))
    return (base if not err else DEFAULT_BASE), key


def state_of(s):
    """AI 接口填好了没有：ok 可以阅卷 / nokey 没填 Key / nobase 没填接口地址 /
    broken 存着 Key，但在这台电脑上解不开（设置文件是从别的电脑拷来的、换过 Windows 账户）：要请用户重新填一次"""
    base, key = from_settings(s)
    if key:
        return 'ok' if base else 'nobase'
    return 'broken' if _ai_part(s).get('key_enc') else 'nokey'


def model_from_settings(s):
    """设置里选的模型；没选（或者写得不对）就是 DEFAULT_MODEL"""
    model, err = clean_model(_ai_part(s).get('model'))
    return model if not err else DEFAULT_MODEL


def to_settings(s, base, key, model=None):
    """把 (接口地址, key, 模型) 写进 settings 字典（key 是空的就清掉；模型是默认的就不写）。有 key 时地址一定写明：以后默认地址变了也不受影响"""
    ai = {}
    if base and (key or base != DEFAULT_BASE):
        ai['base'] = base
    if key:
        enc = protect(key)
        ai['key_enc' if enc else 'key'] = enc or key
    if model and model != DEFAULT_MODEL:
        ai['model'] = model
    if ai:
        s['ai'] = ai
    else:
        s.pop('ai', None)
    return s


def migrate(s):
    """老版本存的设置：Key 是明文、接口地址没写（用的是当时的默认地址）。换成加密的、地址写明。改了返回 True"""
    a = _ai_part(s)
    key, _ = clean_key(a.get('key'))
    if not key or a.get('key_enc'):
        return False
    before = json.dumps(s, sort_keys=True)
    base, err = clean_base(a.get('base'))
    to_settings(s, '' if err else base, key, model_from_settings(s))
    return json.dumps(s, sort_keys=True) != before


# ======================= 交给转发程序 =======================
def apply(platform_key, m, base, key, model=None):
    """把设置里的接口地址、key 和模型交给转发程序模块 m；缺一样就都清空（它会回"还没有 API Key"）。
    转发程序每次调用大模型时才去读 MODELS / API_KEY / MODEL_OVERRIDE，所以服务开着的时候换也马上生效。返回能不能用"""
    pair = (api_root(base), key) if base and key else ('', '')
    if platform_key == 'xinjiaoyu':
        m.API_BASE, m.API_KEY = pair
    else:   # 新建一个字典再整个换上去：别的线程正在读的时候也不会读到一半
        m.MODELS = dict.fromkeys(list(m.MODELS) + ([model] if model else []), pair)
    m.MODEL_OVERRIDE = model or ''   # 转发时把网页面板请求里的 model 换成它（空 = 不换）
    return bool(pair[1])


def has_key(platform_key, m):
    """转发程序现在手里有没有能用的地址和 key"""
    if platform_key == 'xinjiaoyu':
        return bool(m.API_BASE and m.API_KEY)
    return any(b and k for b, k in m.MODELS.values())


# ======================= 测试 =======================
def _why_failed(e, timeout):
    reason = getattr(e, 'reason', e)
    if isinstance(reason, (socket.timeout, TimeoutError)) or 'timed out' in str(reason):
        return '等了 %d 秒没有回应' % timeout
    if isinstance(reason, socket.gaierror):
        return '找不到这个地址，请检查接口地址和网络'
    if isinstance(reason, ssl.SSLError):
        return '加密连接出错：%s' % str(reason)[:60]
    if isinstance(reason, ConnectionRefusedError):
        return '对方拒绝了连接'
    if isinstance(e, ValueError):
        return '接口地址的格式不对'
    return str(reason)[:100] or e.__class__.__name__


def _http(method, url, key, body=None, timeout=12):
    """返回 (状态码, 响应内容, 连不上的原因)；连不上时状态码是 None"""
    try:
        headers = {'Authorization': 'Bearer ' + key}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urlrequest.Request(url, data=data, method=method, headers=headers)
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(2000000), ''
    except urlerror.HTTPError as e:
        return e.code, e.read(20000), ''
    except Exception as e:
        return None, b'', _why_failed(e, timeout)


def _snippet(data, key=''):
    """接口返回的错误信息里挑出那句话（最多 100 字），key 如果被原样回显就遮掉"""
    text = ''
    try:
        d = json.loads(data.decode('utf-8', 'replace'))
        if isinstance(d, dict):
            e = d.get('error')
            text = (e.get('message') if isinstance(e, dict) else e) or d.get('message') or ''
    except ValueError:
        pass
    text = ' '.join(str(text or data[:200].decode('utf-8', 'replace')).split())
    if key and len(key) >= 8:
        text = text.replace(key, key[:6] + '…')
    return text[:100]


def _model_ids(data):
    try:
        d = json.loads(data.decode('utf-8', 'replace'))
        return {str(x.get('id')) for x in (d.get('data') or []) if isinstance(x, dict) and x.get('id')}
    except (ValueError, AttributeError):
        return set()


def _reply_text(data):
    """聊天接口回复里模型写的那段话（content 可能是字符串，也可能是分段的列表）"""
    try:
        msg = json.loads(data.decode('utf-8', 'replace'))['choices'][0]['message']
        c = msg.get('content')
        if isinstance(c, list):
            c = ''.join(x.get('text', '') for x in c if isinstance(x, dict))
        return str(c or '')
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return ''


def test_image(digits):
    """测试用的小图：白底黑字写着几个数字（模型要真的看得见图才读得出来），返回 data:image/png;base64,… 网址"""
    from PIL import Image, ImageDraw, ImageFont
    font = None
    for name in ('arial.ttf', 'segoeui.ttf', 'DejaVuSans.ttf'):
        try:
            font = ImageFont.truetype(name, 60)
            break
        except OSError:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=60)
        except TypeError:
            font = ImageFont.load_default()
    im = Image.new('RGB', (360, 120), 'white')
    ImageDraw.Draw(im).text((30, 24), '  '.join(digits), fill='black', font=font)
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def _chat(base, key, model, content, max_tokens, timeout):
    """按阅卷时一样的参数（temperature 0、同样的 max_tokens）发一次聊天请求"""
    body = {'model': model, 'temperature': 0, 'max_tokens': max_tokens, 'messages': [{'role': 'user', 'content': content}]}
    return _http('POST', api_root(base) + '/chat/completions', key, body, timeout)


def list_models(base, key, timeout=12):
    """这把 Key 能用哪些模型（问接口的模型列表，不花钱）。返回 (排好序的模型名列表 或 None, 拿不到时的原因)"""
    host = urlparse(base).netloc or base
    st, data, why = _http('GET', api_root(base) + '/models', key, None, timeout)
    if st is None:
        return None, '连不上 %s：%s' % (host, why)
    if st == 200:
        ids = sorted(_model_ids(data), key=str.lower)
        return ids, ('' if ids else '接口返回的模型列表是空的，请直接在框里填模型名')
    if st in (401, 403):
        return None, '这把 Key 不能用（HTTP %d：%s）' % (st, _snippet(data, key))
    if st in (404, 405, 501):
        return None, '这个接口不提供模型列表，请直接在框里填模型名（问给你 Key 的人要）'
    return None, '没拿到模型列表（HTTP %d：%s）' % (st, _snippet(data, key))


def test_ai(base, key, model, max_tokens=GRADING_MAX_TOKENS_DEFAULT, digits=None, timeout=90):
    """「测试」：这把 Key 加这个模型能不能拿来阅卷。按顺序查：
      1. Key：问一下模型列表（不花钱）。连不上、Key 不对就到此为止；拿到列表就顺便看看这个模型在不在里面；
      2. 模型 + 看图：用阅卷时一样的参数发一张写着四个数字的小图，让它把数字读出来（阅卷靠看答题图，光能聊天不够）；
      3. 带图的请求被拒了：再发一句纯文字，分清是"模型用不了"还是"模型能用、但看不了图"。
    返回 dict：level（ok 能用 / warn 连得上但有问题 / err 不能用）、lines（逐项结果，行首 ✓ ✗ ！）、models（模型列表，拿不到是 None）"""
    host = urlparse(base).netloc or base
    lines, models = [], None

    def done(level, line):
        return {'level': level, 'lines': lines + [line], 'models': models}

    st, data, why = _http('GET', api_root(base) + '/models', key, None, 12)
    if st is None:
        return done('err', '✗ 连不上 %s：%s' % (host, why))
    if st in (401, 403):
        return done('err', '✗ 这把 Key 不能用（HTTP %d：%s）。可能是复制错了、被停用了，或者额度用完了' % (st, _snippet(data, key)))
    if st == 200:
        models = sorted(_model_ids(data), key=str.lower)
        lines.append('✓ Key 有效' + ('，能用 %d 个模型' % len(models) if models else ''))
        if models and model not in models:
            lines.append('！ 这把 Key 的模型列表里没有 %s，下面直接调用一次试试' % model)
    elif st == 429:
        lines.append('！ 接口说请求太多或额度不够（HTTP 429：%s）' % _snippet(data, key))
    elif st not in (404, 405, 501):   # 404/405/501：接口没有"模型列表"这个功能，不算错
        lines.append('！ 没拿到模型列表（HTTP %d：%s），下面直接调用一次试试' % (st, _snippet(data, key)))

    digits = digits or ''.join(random.sample('23456789', 4))
    prompt = '图片上写着一个四位数。请只回复这四个数字，不要写别的字。'
    t0 = time.time()
    st, data, why = _chat(base, key, model, [{'type': 'text', 'text': prompt}, {'type': 'image_url', 'image_url': {'url': test_image(digits)}}],
                          max_tokens, timeout)
    secs = time.time() - t0
    if st is None:
        return done('err', '✗ 调用 %s 没有结果：%s' % (model, why))
    if st == 200:
        reply = _reply_text(data)
        if digits in ''.join(re.findall(r'\d', reply)):
            return done('ok', '✓ 模型 %s 能用、能看图：测试图上写的 %s，它读出来了（用时 %.0f 秒）' % (model, digits, secs))
        said = ' '.join(reply.split())[:60] or '（什么也没写）'
        return done('warn', '！ 模型 %s 能用，但没读对测试图：图上写的是 %s，它回答“%s”。阅卷要看答题图，这个模型可能看不了图，建议换一个' % (
            model, digits, said))
    msg = _snippet(data, key)
    low = msg.lower()
    if st in (401, 403):
        return done('err', '✗ 这把 Key 不能用 %s（HTTP %d：%s）' % (model, st, msg))
    if st == 429:
        return done('warn', '！ 接口说请求太多或额度不够（HTTP 429：%s），过一会儿再测' % msg)
    if 'temperature' in low:
        return done('err', '✗ 模型 %s 不接受阅卷用的参数 temperature=0（HTTP %d：%s），换一个模型' % (model, st, msg))
    if 'max_tokens' in low or 'max_completion_tokens' in low or 'max tokens' in low:
        return done('err', '✗ 模型 %s 一次最多写不到阅卷要的 %d 个 token（HTTP %d：%s），换一个模型' % (model, max_tokens, st, msg))
    st2, _, _ = _chat(base, key, model, '只回复 OK', max_tokens, 30)   # 再试一句纯文字：分清"不能看图"和"模型用不了"
    if st2 == 200:
        return done('err', '✗ 模型 %s 能聊天，但带图片的请求被拒绝了（HTTP %d：%s）。阅卷要看答题图，不能用它' % (model, st, msg))
    if st in (400, 404) and 'model' in low:
        return done('err', '✗ 接口说没有 %s 这个模型，或者这把 Key 不能用它（HTTP %d：%s）' % (model, st, msg))
    return done('err', '✗ 调用 %s 出错（HTTP %d：%s）' % (model, st, msg))
