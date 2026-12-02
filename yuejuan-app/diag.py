# -*- coding: utf-8 -*-
r"""
诊断信息：老师遇到问题时，「设置」里点一下「导出诊断信息」，把"软件现在是什么情况"打成一个 zip，发给给软件的人看。

里面有：
  诊断信息.txt   软件版本和打包时间、电脑系统、四个网站的服务和端口、浏览器扩展检测、API Key 填没填（只写有没有，不写内容）、阅卷记录的位置和份数
  设置.json      软件的设置（API Key 已经隐藏）
  运行记录.log   软件的运行记录最近的一段（发现像 API Key 的内容也会遮掉）
没有：学生的答题图片、每份卷子的分数和识别结果——「阅卷记录」文件夹里的东西一概不带；运行记录里写着某一份卷子的行
（「进度 12  AI 3 分……」「密号 …」之类）只留下时间和网站，内容略去；路径里的 Windows 用户名（常常是真名）换成 %USERPROFILE%。

这个模块不碰界面：core.py 把收集到的情况（一个 dict）交进来，这里负责排版、遮 key、打包，方便单独测试。
"""
import copy
import json
import os
import re
import time
import zipfile

KEY_RX = re.compile(r'(?<![A-Za-z0-9_])sk-[A-Za-z0-9_-]{8,}')
LOG_TAIL_BYTES = 1_000_000   # 运行记录最多带最近这么多字节


def default_name(now=None):
    return 'AI阅卷助手_诊断信息_%s.zip' % time.strftime('%Y%m%d_%H%M', now or time.localtime())


def scrub(text, secrets=()):
    """把文字里像 API Key 的内容（sk-…）、以及给定的秘密串原样出现的地方遮掉"""
    for s in secrets:
        if isinstance(s, str) and len(s) >= 8:
            text = text.replace(s, '****')
    return KEY_RX.sub('sk-****', text)


def redact_settings(settings):
    """设置文件的副本：API Key 换成"已填，N 个字符"（不留任何一位），其余照旧；别处出现的 sk-… 也遮掉"""
    s = copy.deepcopy(settings) if isinstance(settings, dict) else {}
    ai = s.get('ai')
    for name in ('key', 'key_enc'):    # 老版本的明文 key、现在加密过的 key：都不带出去
        if isinstance(ai, dict) and name in ai:
            k = ai.get(name)
            ai[name] = ('<已填，%d 个字符>' % len(k)) if isinstance(k, str) and k.strip() else '<没填>'
    return json.loads(scrub(json.dumps(s, ensure_ascii=False)))


def tail_text(path, max_bytes=LOG_TAIL_BYTES):
    """文本文件最后 max_bytes 字节（从完整的一行开始）；文件不存在返回 ''"""
    try:
        with open(path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read()
    except OSError:
        return ''
    text = data.decode('utf-8', 'replace')
    if size > max_bytes:
        text = text.split('\n', 1)[1] if '\n' in text else ''
        text = '（运行记录比较长，下面只带最近的一段）\n' + text
    return text


PAPER_RX = re.compile(r'进度|密号|改分|采集|保存原图失败|没批成|回评|AI\s*[\d—.]+\s*分|提交\s*[\d.]+\s*分')
HIDDEN = '（某一份卷子的阅卷记录，这里不带）'


def hide_papers(text, sites):
    """运行记录里，各网站的服务写的、说某一份卷子的行（第几份、AI 给几分、读到学生写了什么）：只留时间和网站名；
    别的行里的网址只留域名（答题图的网址里有卷子的编号）。
    一行的写法是「2026-10-27 18:00:01 [智学网] 18:00:01 进度 12 …」（core.emit 写的）；内容有好几行的，后面几行没有第二个时间，跟着第一行走"""
    if not sites:
        return text
    head = re.compile(r'^(\S+ \S+ \[(%s)\] )(.*)$' % '|'.join(map(re.escape, sites)))
    out, hidden = [], {}
    for line in text.split('\n'):
        m = head.match(line.rstrip('\r'))
        if not m:
            out.append(line)
            continue
        start, site, msg = m.groups()
        if re.match(r'\d{1,2}:\d{2}:\d{2} ', msg):
            hidden[site] = bool(PAPER_RX.search(msg))
            if hidden[site]:
                out.append(start + HIDDEN)
        if not hidden.get(site):
            msg = re.sub(r'(https?://)(?!127\.0\.0\.1)([^/\s]+)/\S*', r'\1\2/…', msg)
            out.append(start + re.sub(r'<Key>.*?</Key>', '<Key>…</Key>', msg))
    return '\n'.join(out)


def hide_home(text, home):
    """路径里的用户文件夹（C:\\Users\\张三）换成 %USERPROFILE%：Windows 用户名常常是真名，诊断信息可能会被贴到网上"""
    for form in (home, home.replace('\\', '\\\\'), home.replace('\\', '/')) if home and len(home) > 3 else ():
        text = re.sub(re.escape(form), '%USERPROFILE%', text, flags=re.I)
    return text


def _yes(v):
    return '是' if v else '否'


def render_summary(info):
    """把收集到的情况排成一页文字。缺的项不报错，写"（不详）" """
    g = lambda k, d='（不详）': info.get(k) if info.get(k) not in (None, '') else d   # noqa: E731
    L = []
    add = L.append
    add('AI 阅卷助手 诊断信息')
    add('=' * 40)
    add('导出时间：%s' % g('now'))
    add('')
    add('【软件】')
    add('版本：%s（打包时间：%s）' % (g('version'), g('built')))
    add('运行方式：%s' % g('exe'))
    add('选的阅卷网站：%s' % g('site', '还没选'))
    add('阅卷记录位置：%s（磁盘剩余 %s）' % (g('data_root'), g('free')))
    add('设置文件位置：%s' % g('settings_dir'))
    add('')
    add('【电脑】')
    add('系统：%s' % g('windows'))
    add('屏幕：%s' % g('screen'))
    add('Python %s，WebView2 %s' % (g('python'), g('webview2')))
    add('')
    add('【服务和端口】（软件自己的联络站：%s）' % g('hub'))
    for s in info.get('services') or []:
        add('%s（端口 %s）：状态 %s；端口上有回应：%s；面板脚本版本：%s' % (
            s.get('name', '?'), s.get('port', '?'), s.get('state', '?'), _yes(s.get('ping')), s.get('panel_ver') or '（无）'))
    add('')
    add('【AI 接口】')
    add('接口地址：%s' % g('ai_base'))
    add('模型：%s' % g('ai_model'))
    add('API Key：%s' % g('ai_key'))
    add('')
    add('【浏览器扩展】')
    ext = info.get('ext') or {}
    add('软件自带的扩展版本：%s；扩展文件夹：%s' % (g('ext_bundled'), g('ext_dir')))
    bits = [x for x in (('浏览器 ' + ext['browser']) if ext.get('browser') else '', ('版本 ' + ext['version']) if ext.get('version') else '') if x]
    add('检测结果：%s%s' % (ext.get('title') or '（还没检测）', ('（%s）' % '，'.join(bits)) if bits else ''))
    if ext.get('detail'):
        add('说明：%s' % ext['detail'])
    add('')
    add('【阅卷记录】（只数份数，不带内容）')
    recs = info.get('records') or {}
    if recs:
        for name, n in recs.items():
            add('%s：%s 份' % (name, n))
    else:
        add('（还没有）')
    add('')
    return '\n'.join(L) + '\n'


def write_zip(dest, info, settings, log_path, secrets=(), sites=(), home=''):
    """把诊断信息打成 zip 写到 dest；返回 dest。secrets：这台电脑上用到的秘密串（比如 API Key），出现在运行记录里也会遮掉；
    sites：各网站的名字，运行记录里它们写的、说某一份卷子的行只留时间和网站名；home：用户文件夹，路径里的它换成 %USERPROFILE%"""
    summary = scrub(render_summary(info), secrets)
    sett = json.dumps(redact_settings(settings), ensure_ascii=False, indent=2)
    log = hide_papers(scrub(tail_text(log_path), secrets), sites) if log_path else ''
    summary, sett, log = (hide_home(t, home) for t in (summary, sett, log))
    tmp = dest + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr('诊断信息.txt', summary.encode('utf-8-sig'))
        z.writestr('设置.json', sett.encode('utf-8'))
        z.writestr('运行记录.log', (log or '（没有运行记录）\n').encode('utf-8-sig'))
    os.replace(tmp, dest)
    return dest
