# -*- coding: utf-8 -*-
r"""
调大模型（OpenAI 兼容接口）：发请求、出错重试、把模型写的 JSON 读出来（写得不太规矩的也认），以及把图片整理成能发的样子。

  ask(conf, content, parse)   conf = (接口地址, Key, 模型)；content 是提示词和图片；parse 把模型写的字变成结果，
                              不对就抛 Bad('错在哪')：会把错在哪告诉模型，让它重来
出错都抛 AIError：kind 说明是哪一类（key / model / busy / timeout / net / bad / stop / image），text 是给老师看的话。

提示词一律放在用户消息里：有的中转站会把单独的 system 消息丢掉，模型收不到就自由发挥。
"""
import base64
import http.client
import io
import json
import re
import socket
import ssl
import time
from urllib import error as urlerror
from urllib import request as urlrequest

import aiconf

AGENT = 'AIYueJuan/3'      # 有的接口前面有防火墙，会拦 Python 默认的客户端名
_quirks = {}               # (接口, 模型) -> 这个模型不认哪些参数（试出来一次就记住）


class AIError(Exception):
    def __init__(self, kind, text):
        super().__init__(text)
        self.kind, self.text = kind, text


class Bad(Exception):
    """模型写的东西不符合要求：错在哪"""


# ---------------- 图片 ----------------
def open_image(data):
    """字节 -> PIL 图（按照片里记的方向转正）；打不开抛 ValueError"""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        im = ImageOps.exif_transpose(im)
    except Exception:
        raise ValueError('图片打不开')
    if im.mode in ('RGBA', 'LA', 'P'):      # 透明的地方垫成白的
        im = im.convert('RGBA')
        bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    return im.convert('RGB')


def to_url(data, small=1400, big=2600):
    """发给模型的图：小的放大两倍（手写的小字才看得清），太大的缩一缩。返回 data:image/jpeg;base64,…"""
    from PIL import Image
    im = open_image(data) if isinstance(data, (bytes, bytearray)) else data
    w, h = im.size
    m = max(w, h)
    k = 2 if m < small else big / m if m > big else 1
    if k != 1:
        im = im.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=92)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def text(s):
    return {'type': 'text', 'text': s}


def image(url):
    return {'type': 'image_url', 'image_url': {'url': url}}


# ---------------- 发一次请求 ----------------
def _post(url, key, body, timeout):
    req = urlrequest.Request(url, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), method='POST',
                             headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key, 'User-Agent': AGENT})
    try:
        with urlrequest.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(8_000_000)
    except urlerror.HTTPError as e:
        return e.code, e.read(20000)


def _once(conf, messages, max_tokens, timeout):
    """发一次，返回 (模型写的字, 结束原因)；出错抛 AIError"""
    base, key, model = conf
    quirk = _quirks.setdefault((base, model), {})
    for _ in range(4):
        body = {'model': model, 'messages': messages}
        if 'temperature' not in quirk:
            body['temperature'] = 0
        body[quirk.get('tokens', 'max_tokens')] = min(max_tokens, quirk.get('cap', max_tokens))
        try:
            st, data = _post(aiconf.api_root(base) + '/chat/completions', key, body, timeout)
        except (socket.timeout, TimeoutError):
            raise AIError('timeout', '等了 %d 秒，AI 没有回应' % timeout)
        except ssl.SSLError as e:
            raise AIError('net', '和 AI 接口的加密连接出错：%s' % str(e)[:60])
        except (urlerror.URLError, http.client.HTTPException, ConnectionError, OSError) as e:
            if 'timed out' in str(e):
                raise AIError('timeout', '等了 %d 秒，AI 没有回应' % timeout)
            raise AIError('net', '连不上 AI 接口：%s' % aiconf._why_failed(e, timeout))
        msg = aiconf._snippet(data, key) if st != 200 else ''
        low = msg.lower()
        if st == 400 and 'temperature' in low and 'temperature' not in quirk:
            quirk['temperature'] = True       # 这个模型不让改温度
            continue
        if st == 400 and 'max_completion_tokens' in low and 'tokens' not in quirk:
            quirk['tokens'] = 'max_completion_tokens'
            continue
        if st == 400 and re.search('max_tokens|max tokens|maximum.*token', low) and quirk.get('cap', 1 << 30) > 4096:
            quirk['cap'] = 8192 if quirk.get('cap', 1 << 30) > 8192 else 4096
            continue
        break
    if st == 200:
        try:
            ch = json.loads(data.decode('utf-8', 'replace'))['choices'][0]
            c = (ch.get('message') or {}).get('content')
            if isinstance(c, list):
                c = ''.join(x if isinstance(x, str) else x.get('text', '') for x in c if isinstance(x, (str, dict)))
            return str(c or ''), str(ch.get('finish_reason') or '')
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AIError('net', 'AI 接口返回的内容读不懂：%s' % data[:80].decode('utf-8', 'replace'))
    if st in (401, 403):
        raise AIError('key', 'API Key 不能用（HTTP %d：%s）' % (st, msg))
    if st == 402 or re.search('insufficient|quota|余额|额度', low):
        raise AIError('key', 'AI 接口说额度不够（HTTP %d：%s）' % (st, msg))
    if st == 429 or st == 503:
        raise AIError('busy', 'AI 接口忙（HTTP %d：%s）' % (st, msg))
    if st >= 500:
        raise AIError('net', 'AI 接口出错（HTTP %d：%s）' % (st, msg))
    if re.search('image|vision|multimodal|图', low):
        raise AIError('image', '现在用的模型 %s 看不了图。阅卷要看题目和答题图，请到「设置」里换一个能看图的模型' % model)
    raise AIError('model', 'AI 接口不接受这个请求（HTTP %d：%s）' % (st, msg))


def _sleep(sec, stopped):
    end = time.time() + sec
    while time.time() < end:
        if stopped and stopped():
            raise AIError('stop', '已停止')
        time.sleep(min(0.2, max(0.01, end - time.time())))


def ask(conf, content, parse, max_tokens=8000, timeout=180, tries=3, stopped=None, note=None):
    """问模型，直到 parse 认可它写的东西。stopped()：老师点了停止；note(字)：告诉界面现在在干什么"""
    base, key, _model = conf
    if not (base and key):
        raise AIError('key', '还没有填 AI 接口：请到「设置」里填好接口地址和 API Key')
    messages = [{'role': 'user', 'content': content if isinstance(content, list) else [text(content)]}]
    last, wait = None, 0
    for n in range(tries):
        if n and wait:
            _sleep(wait, stopped)
        if stopped and stopped():
            raise AIError('stop', '已停止')
        try:
            out, why = _once(conf, messages, max_tokens, timeout)
        except AIError as e:
            if e.kind not in ('busy', 'net', 'timeout'):
                raise
            last, wait = e, (n + 1) * (6 if e.kind == 'busy' else 3)
            if note:
                note('%s，过一会儿再试（第 %d 次）' % (e.text[:40], n + 2))
            continue
        if stopped and stopped():
            raise AIError('stop', '已停止')
        if not out.strip():
            last = AIError('bad', 'AI 什么也没写' + ('（想得太长，字数用完了）' if why == 'length' else ''))
            wait = 1
            max_tokens = min(32000, max_tokens * 2) if why == 'length' else max_tokens
            continue
        try:
            return parse(out)
        except Bad as e:
            last, wait = AIError('bad', 'AI 没有按要求的格式回答：%s' % str(e)[:80]), 0
            if why == 'length':                # 写到一半被截断了：给它多一点地方，重来
                max_tokens = min(32000, max_tokens * 2)
                last = AIError('bad', 'AI 写到一半被截断了')
                continue
            # 把它自己的输出和错在哪告诉它，让它按格式重来（原样再问一遍没用：温度是 0，会得到一模一样的回答）
            messages = messages[:1] + [{'role': 'assistant', 'content': out[:6000]},
                                       {'role': 'user', 'content': '你上面的输出不符合要求：%s。请重新看前面的要求，只输出一个 JSON 对象，不要写别的。' % str(e)[:120]}]
    raise last


# ---------------- 读模型写的 JSON ----------------
# 这些 LaTeX 命令的头一个字母正好是 JSON 的转义（\f \t \n \r \b），不补反斜杠会被悄悄读成换页、制表、换行
_LATEX = re.compile(r'(?<!\\)((?:\\\\)*)\\(?=(?:bar|begin|beta|bigcap|bigcup|binom|boldsymbol|bot|bullet|because|frac|forall|flat|nabla|ne|neq|neg|not|notin|nu|ni|nmid|nparallel'
                    r'|rho|right|rightarrow|rangle|rm|rfloor|rceil|tan|tanh|tau|text|textbf|textrm|tfrac|theta|therefore|times|to|top|triangle|tilde)(?![a-z]))')


def _fix_escapes(s):
    """不合法的转义（\\sqrt、\\( ）补一个反斜杠"""
    return re.sub(r'(?<!\\)((?:\\\\)*)\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})', r'\1\\\\', s)


def _fix_quotes(s):
    """字符串里混进了没转义的英文双引号：后面跟着的不是 , : } ] 的，就不是字符串的结尾，换成中文引号"""
    out, inside, i, n, left = [], False, 0, len(s), True
    while i < n:
        c = s[i]
        if c == '\\' and inside:
            out.append(s[i:i + 2])
            i += 2
            continue
        if c == '"':
            if not inside:
                inside, left = True, True
                out.append(c)
            else:
                rest = s[i + 1:].lstrip()
                if not rest or rest[0] in ',:}]':
                    inside = False
                    out.append(c)
                else:
                    out.append('“' if left else '”')
                    left = not left
        elif inside and c in '\r\n\t':
            out.append({'\r': '', '\n': '\\n', '\t': ' '}[c])
        else:
            out.append(c)
        i += 1
    return ''.join(out)


def _close(s):
    """写到一半断了：把没关上的引号、括号补上"""
    stack, inside, i = [], False, 0
    while i < len(s):
        c = s[i]
        if inside:
            if c == '\\':
                i += 1
            elif c == '"':
                inside = False
        elif c == '"':
            inside = True
        elif c in '{[':
            stack.append('}' if c == '{' else ']')
        elif c in '}]' and stack:
            stack.pop()
        i += 1
    s = s + ('"' if inside else '')
    s = re.sub(r'[,:\s]+$', '', s)
    s = re.sub(r',\s*"[^"]*"$', '', s) if stack and stack[-1] == '}' and re.search(r',\s*"[^"]*"$', s) and not re.search(r':\s*"[^"]*"$', s) else s
    return s + ''.join(reversed(stack))


def loads(out):
    """从模型写的一段话里读出 JSON；读不出来抛 Bad"""
    s = re.sub(r'<think>[\s\S]*?</think>', '', out)
    starts = [k for k in (s.find('{'), s.find('[')) if k >= 0]
    if not starts:
        raise Bad('没有 JSON')
    s = s[min(starts):]
    s = _LATEX.sub(r'\1\\\\', s)
    cut = max(s.rfind('}'), s.rfind(']'))
    body = s[:cut + 1] if cut > 0 else s
    tries = [body, _fix_escapes(body), _fix_quotes(_fix_escapes(body)), _close(_fix_quotes(_fix_escapes(s)))]
    tries.append(re.sub(r',(\s*[}\]])', r'\1', tries[2]))      # 多写的逗号
    for t in tries:
        try:
            d = json.loads(t, strict=False)
        except ValueError:
            continue
        if isinstance(d, (dict, list)):
            return d
    raise Bad('JSON 写得不对')


def obj(out):
    """要一个 JSON 对象"""
    d = loads(out)
    if isinstance(d, list):
        if len(d) == 1 and isinstance(d[0], dict):
            return d[0]
        raise Bad('要一个 JSON 对象，不是数组')
    return d


def yes(v):
    """模型写的是 / 否：True / False / None（看不出来）"""
    if v in (True, 1):
        return True
    if v in (False, 0):
        return False
    s = str(v if v is not None else '').strip().lower()
    if s in ('true', 'yes', 'y', '是', '对', '有', '做到'):
        return True
    if s in ('false', 'no', 'n', '否', '错', '没有', '没做到', ''):
        return False
    return None


def num(v):
    """模型写的数：'2 分'、'2.5'、2 -> 数；不是数返回 None"""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    m = re.match(r'^\s*(-?\d+(?:\.\d+)?)', str(v if v is not None else ''))
    if not m:
        return None
    f = float(m.group(1))
    return int(f) if f == int(f) else f


def s(v, limit=4000):
    """模型写的字：数组连起来、None 当空的；字面上的 \\n 换成真的换行"""
    if isinstance(v, (list, tuple)):
        v = '\n'.join(s(x) for x in v)
    elif isinstance(v, dict):
        v = '；'.join('%s：%s' % (k, s(x)) for k, x in v.items())
    return re.sub(r'\\n(?![a-zA-Z])', '\n', str('' if v is None else v)).strip()[:limit]
