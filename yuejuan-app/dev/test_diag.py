# -*- coding: utf-8 -*-
"""diag.py（导出诊断信息）的单元测试：遮 key、略去每份卷子的内容、截运行记录的结尾、排版、打 zip。不碰界面、不碰网络。用法：python dev\\test_diag.py"""
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import diag  # noqa: E402

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

bad = 0
total = 0


def check(name, cond, detail=''):
    global bad, total
    total += 1
    if not cond:
        bad += 1
    print(('OK   ' if cond else 'FAIL ') + name + ('' if cond else '   [%s]' % detail), flush=True)


KEY = 'sk-AbCd1234EfGh5678IjKl'
tmp = tempfile.mkdtemp(prefix='yj_diag_')
try:
    # —— 文件名 ——
    t = time.struct_time((2026, 10, 29, 21, 5, 0, 3, 302, -1))
    check('默认文件名：AI阅卷助手_诊断信息_日期_时分.zip', diag.default_name(t) == 'AI阅卷助手_诊断信息_20261029_2105.zip', diag.default_name(t))

    # —— 遮 key ——
    s = diag.scrub('请求头 Bearer %s 失败；另一个 sk-zzzzzzzz9999 也在；task-queue-abcdefghijklmnop 不是 key' % KEY, [KEY])
    check('scrub：给定的 key、像 sk-… 的内容都遮掉', KEY not in s and 'sk-zzzzzzzz9999' not in s and s.count('sk-****') >= 1 and '****' in s, s)
    check('scrub：不是 key 的词（task-queue-…）不动', 'task-queue-abcdefghijklmnop' in s, s)
    check('scrub：太短的"秘密"（空串、abc）不会被拿去替换（免得把正常的字都遮了）', diag.scrub('abc 123 abc', ['', 'abc', None]) == 'abc 123 abc')

    # —— 设置副本 ——
    st = {'platform': 'ai2k12', 'data_dir': 'D:\\x', 'ai': {'key': KEY, 'base': 'https://api.example.com'}, 'ext_ids': ['a' * 32], 'note': 'copy of ' + KEY}
    r = diag.redact_settings(st)
    check('设置副本：API Key 换成"已填，N 个字符"，一位都不留', r['ai']['key'] == '<已填，%d 个字符>' % len(KEY) and KEY[:6] not in json.dumps(r), str(r))
    check('设置副本：别的项原样、别处出现的 key 也遮掉', r['platform'] == 'ai2k12' and r['ai']['base'] == 'https://api.example.com' and r['ext_ids'] == ['a' * 32]
          and KEY not in r['note'], str(r))
    check('设置副本：原来的设置没被改动', st['ai']['key'] == KEY)
    check('设置副本：没有 ai 项、空 key、不是字典 都不出错', diag.redact_settings({}) == {} and diag.redact_settings({'ai': {'key': ''}})['ai']['key'] == '<没填>'
          and diag.redact_settings(None) == {})

    enc = {'ai': {'base': 'https://api.example.com', 'key_enc': 'AQAAANCMnd8BFdERjHoAwE' * 8}}
    r = diag.redact_settings(enc)
    check('设置副本：加密过的 Key 也不带出去（拿到它、又登着这台电脑的人就能解开）', r['ai'] == {'base': 'https://api.example.com', 'key_enc': '<已填，%d 个字符>' % len(enc['ai']['key_enc'])}, str(r))

    # —— 略去每份卷子的内容 ——
    SITES = ['新教育', '智学网', '阅小二', '只有实验']
    hide = lambda t: diag.hide_papers(t, SITES)   # noqa: E731
    secret = '学生写的字'
    for site, msg in (('新教育', '08:00:00 进度 3/40  AI 4 分，提交 4 分  %s' % secret), ('智学网', '08:00:00 进度 106  AI — 分（需审核：%s）  DeepSeek[12:√3✓]' % secret),
                      ('智学网', '08:00:00 补存 进度 7：原图 zhixue_images/%s.png，提交 5 分' % secret), ('智学网', '08:00:00 审阅页：跳到进度 %s 那份' % secret),
                      ('阅小二', '08:00:00 密号 %s  AI 47 分  DeepSeek 47 分（二类上）' % secret), ('阅小二', '8:00:00 密号 %s  提交 46 分（AI 47，差 -1）' % secret), ('阅小二', '08:00:00 [保存原图失败] 密号 %s：timed out（网页会再发一次）' % secret),
                      ('新教育', '08:00:00 [保存原图失败] %s：timed out' % secret), ('只有实验', '08:00:00 回评 进度 5/872：改成 10 分了（%s）' % secret), ('只有实验', '08:00:00 改分 %s：改成 8 分了' % secret),
                      ('只有实验', '08:00:00 [提示] 采集未阅：保存原图失败（%s）：x' % secret),
                      ('智学网', '08:00:00 17 题　%s：AI 12 分（deepseek，8 秒）' % secret), ('智学网', '08:00:00 17 题　%s：AI — 分（deepseek，8 秒）　要看一眼：x' % secret), ('阅小二', '08:00:00 作文　%s：没批成，等了 90 秒' % secret),
                      ('新教育', '08:00:00 17 题　第 3 份：提交 12 分（和 AI 一样）%s' % secret), ('只有实验', '08:00:00 回评 5/872：改成 10 分了 %s' % secret)):
        ln = '2026-10-27 08:00:00 [%s] %s' % (site, msg)
        check('略去：[%s] %s' % (site, msg[9:30].replace(secret, '…')), hide(ln) == '2026-10-27 08:00:00 [%s] %s' % (site, diag.HIDDEN), hide(ln))
    ln = '2026-10-27 08:00:00 [智学网] 08:00:00 进度 1  AI 5 分  DeepSeek[12:第一行\n2026-10-27 08:00:00 [智学网] %s 第二行\n2026-10-27 08:00:00 [阅小二] 08:00:00 模型：deepseek\n2026-10-27 08:00:00 [智学网] %s 第三行\n' % (secret, secret)
    got = hide(ln)
    check('略去：学生写的字里有换行，后面几行跟着一起略去；夹在中间的别的网站的行照留', secret not in got and got.count(diag.HIDDEN) == 1 and '模型：deepseek' in got, got)
    keep = ('2026-10-27 08:00:00 [智学网] 08:00:00 智学网 AI 阅卷转发程序已启动：http://127.0.0.1:8766', '2026-10-27 08:00:00 [智学网] 08:00:00 deepseek-v4.1-flash 返回 200（1 张图），用时 8.3 秒',
            '2026-10-27 08:00:00 [智学网] 08:00:00 [转发失败] deepseek-v4.1-flash：timed out', '2026-10-27 08:00:00 [程序] 08:00:00 AI 阅卷助手 2.1 已就绪', '2026-10-27 08:00:00 [程序] 智学网：说到“进度”的一句', '2026-10-27 08:00:00 [程序] 08:00:00 软件自己的一行，说到密号和进度',
            '2026-10-27 08:00:00 [智学网] 08:00:00   错误内容：{"error": "quota exceeded"}', '（运行记录比较长，下面只带最近的一段）', '')
    for k in keep:
        check('不略去（查问题要用）：' + k[20:60], hide(k) == k, hide(k))
    got = hide('2026-10-27 08:00:00 [智学网] 08:00:00 [下载答题图失败] <urlopen error https://yunxuexi.example.com/exam/%s/a.png?sign=1> <Key>exam/%s.png</Key>' % (secret, secret))
    check('答题图的网址只留域名（网址里有卷子的编号）', secret not in got and 'https://yunxuexi.example.com/…' in got and '下载答题图失败' in got, got)
    check('没给网站名：原样返回', diag.hide_papers('a\nb', []) == 'a\nb')
    check('Windows 的换行也认得', secret not in hide('2026-10-27 08:00:00 [阅小二] 08:00:00 密号 %s\r\n' % secret))

    # —— 用户名 ——
    home = 'C:\\Users\\张三'
    for path, want in (('设置文件位置：C:\\Users\\张三\\AppData\\Local', '设置文件位置：%USERPROFILE%\\AppData\\Local'), ('c:\\users\\张三\\x', '%USERPROFILE%\\x'), ('C:/Users/张三/x', '%USERPROFILE%/x'),
                    (json.dumps({'data_dir': 'C:\\Users\\张三\\记录'}, ensure_ascii=False), '{"data_dir": "%USERPROFILE%\\\\记录"}'), ('D:\\阅卷记录', 'D:\\阅卷记录')):
        check('路径里的用户名换掉：' + path[:30], diag.hide_home(path, home) == want, diag.hide_home(path, home))
    check('没有用户文件夹、或者它是盘符：不乱换', diag.hide_home('C:\\a', '') == 'C:\\a' and diag.hide_home('C:\\a', 'C:\\') == 'C:\\a')

    # —— 运行记录的结尾 ——
    p = os.path.join(tmp, '运行记录.log')
    check('运行记录不存在：返回空', diag.tail_text(p) == '')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('第一行\n第二行\n')
    check('运行记录不大：整份', diag.tail_text(p).replace('\r\n', '\n') == '第一行\n第二行\n', diag.tail_text(p))   # Windows 上文本模式写出来的换行是 \r\n
    with open(p, 'w', encoding='utf-8') as f:
        for i in range(2000):
            f.write('2026-10-29 21:%02d:%02d [程序] 第 %d 行，有中文和 emoji 😀\n' % (i // 60 % 60, i % 60, i))
    big = diag.tail_text(p, max_bytes=5000)
    check('运行记录很长：只带结尾，开头写明、从完整的一行开始、最后一行是最后一行',
          big.startswith('（运行记录比较长') and big.split('\n')[1].startswith('2026-10-29') and big.rstrip().endswith('第 1999 行，有中文和 emoji 😀') and len(big.encode('utf-8')) < 6000,
          big[:80])
    with open(p, 'wb') as f:
        f.write('中文'.encode('utf-8')[:4] + b'\xff\xfe\n' + '后面是好的\n'.encode('utf-8'))
    check('运行记录里有坏字节：不报错', '后面是好的' in diag.tail_text(p))

    # —— 排版 ——
    info = {'now': '2026-10-29 21:05:00', 'version': '1.1', 'built': '2026-10-29 20:00', 'exe': 'D:\\x\\AI阅卷助手.exe', 'site': '只有实验',
            'data_root': 'D:\\x\\阅卷记录', 'free': '55.2 GB', 'settings_dir': 'C:\\Users\\a\\AppData\\Local\\AI阅卷助手',
            'windows': 'Windows-11 (10.0.26100)', 'screen': '2560×1440，缩放 150%', 'python': '3.13.7', 'webview2': '158.0.4370.45', 'hub': '端口 8760，在运行',
            'services': [{'name': '只有实验', 'port': 8769, 'state': '运行中', 'ping': True, 'panel_ver': 'fc650040'},
                         {'name': '新教育', 'port': 8765, 'state': '没启动', 'ping': False, 'panel_ver': ''}],
            'ai_base': 'https://api.example.com', 'ai_model': 'Qwen-VL-Max', 'ai_key': '已填（22 个字符）',
            'ext': {'title': '运行正常', 'detail': '浏览器扩展已连接', 'browser': 'Edge', 'version': '1.3.1'}, 'ext_bundled': '1.3.1', 'ext_dir': 'D:\\x\\浏览器扩展',
            'records': {'只有实验': '436', '新教育': '0'}}
    txt = diag.render_summary(info)
    for w in ('诊断信息', '版本：1.1（打包时间：2026-10-29 20:00）', '选的阅卷网站：只有实验', '55.2 GB', 'Windows-11', '2560×1440，缩放 150%',
              '只有实验（端口 8769）：状态 运行中；端口上有回应：是；面板脚本版本：fc650040', '新教育（端口 8765）：状态 没启动；端口上有回应：否；面板脚本版本：（无）',
              '模型：Qwen-VL-Max', 'API Key：已填（22 个字符）', '检测结果：运行正常（浏览器 Edge，版本 1.3.1）', '只有实验：436 份'):
        check('排版里有：' + w[:34], w in txt, txt[:200])
    check('排版：什么都没收集到也不报错', '（不详）' in diag.render_summary({}) and '（还没有）' in diag.render_summary({}))

    # —— 打 zip ——
    dest = os.path.join(tmp, '导出', diag.default_name(t))
    os.makedirs(os.path.dirname(dest))
    with open(p, 'w', encoding='utf-8') as f:
        f.write('2026-10-29 21:00:00 [只有实验] 请求带着 %s 去了接口\n2026-10-29 21:00:01 [程序] 完\n' % KEY)
    with open(p, 'a', encoding='utf-8') as f:
        f.write('2026-10-29 21:00:02 [只有实验] 21:00:02 进度 5/872  AI 5 分  DeepSeek[12:%s✓]\n' % secret)
    with open(p, 'a', encoding='utf-8') as f:
        f.write('2026-10-29 21:00:03 [程序] 阅卷记录保存在：C:\\Users\\李四\\x\n')
    out = diag.write_zip(dest, dict(info, ai_key='已填；' + KEY, settings_dir='C:\\Users\\李四\\AppData'), dict(st, data_dir='C:\\Users\\李四\\记录'), p, [KEY], SITES, 'C:\\Users\\李四')
    check('write_zip：写出了文件、没留下 .tmp', out == dest and os.path.isfile(dest) and not os.path.exists(dest + '.tmp'))
    with zipfile.ZipFile(dest) as z:
        names = sorted(z.namelist())
        blobs = {n: z.read(n) for n in names}
    check('zip 里只有三样：诊断信息.txt、设置.json、运行记录.log（没有图片、没有卷子的记录）', names == ['设置.json', '诊断信息.txt', '运行记录.log'], str(names))
    allbytes = b'\n'.join(blobs.values())
    check('三个文件里都没有 Windows 用户名', '李四'.encode() not in allbytes and allbytes.count(b'%USERPROFILE%') == 3, allbytes.count(b'%USERPROFILE%'))
    check('三个文件里都没有某一份卷子的内容', secret.encode() not in allbytes and diag.HIDDEN.encode() in allbytes)
    check('三个文件里都找不到 API Key', KEY.encode() not in allbytes and KEY[:12].encode() not in allbytes)
    check('诊断信息.txt 是带 BOM 的 UTF-8（记事本直接打开不乱码）', blobs['诊断信息.txt'].startswith(b'\xef\xbb\xbf') and '版本：1.1'.encode() in blobs['诊断信息.txt'])
    check('设置.json 能解析、key 是"已填，N 个字符"', json.loads(blobs['设置.json'].decode('utf-8'))['ai']['key'] == '<已填，%d 个字符>' % len(KEY))
    log_txt = blobs['运行记录.log'].decode('utf-8-sig')
    check('运行记录.log 里那行还在、key 被遮成 ****', '请求带着 **** 去了接口' in log_txt and '完' in log_txt, log_txt)
    out2 = diag.write_zip(os.path.join(tmp, '没记录.zip'), info, {}, os.path.join(tmp, '不存在.log'))
    with zipfile.ZipFile(out2) as z:
        check('没有运行记录文件：照样能导出，里面写明没有', '没有运行记录' in z.read('运行记录.log').decode('utf-8-sig'))
    try:
        diag.write_zip(os.path.join(tmp, '不存在的文件夹', 'x.zip'), info, {}, p)
        check('目标文件夹不存在：抛 OSError（界面据此提示换个位置）', False)
    except OSError:
        check('目标文件夹不存在：抛 OSError（界面据此提示换个位置）', True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('\n共 %d 项，失败 %d 项' % (total, bad))
sys.exit(1 if bad else 0)
