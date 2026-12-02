# -*- coding: utf-8 -*-
r"""测试用的假 AI：本机的一个 OpenAI 兼容接口，看提示词认出软件要它干什么（认题、抄题、整理给分表、归纳规则、批改），回编好的内容。
测试里绝不碰真的接口。题目、答案、学生作答全是编的。

    ai = fake_ai.FakeAI()          # ai.base 填进设置里当接口地址
    ai.delay = 1.0                 # 每次等这么久再回
    ai.say('table', '不是 JSON')   # 下一次「整理给分表」回这一句（给几句就依次用掉几句）
    ai.fail('find', 429)           # 下一次「认题目」回 HTTP 429
"""
import base64
import io
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EXAM = '2026～2027 学年第一学期期中考试 高二历史'
TEXT17 = '''17．（12 分）阅读材料，回答问题。
材料一　明代中后期，苏州府盛泽镇“以机为田，以梭为耒”，“络纬机杼之声，通宵彻夜”。镇上居民千百家，皆以蚕桑为业，男女勤谨。“大户张机为生，小户趁织为活”，机户出资，机工出力，相依为命久矣。
材料二　嘉靖、万历以后，田赋、徭役逐步折银征收；美洲白银经由菲律宾大量输入；玉米、番薯传入并推广，江南地区桑争稻田、棉争粮田的现象日益突出，粮食多仰给于湖广。
（1）根据材料一，概括明代中后期江南手工业的变化。（4 分）
（2）根据材料一、二并结合所学知识，分析产生这些变化的原因。（8 分）'''
FOUND = [('1～16', '选择题', 48, '单项选择题', 1, (140, 930)), ('17', '材料分析题', 12, '明代江南手工业的变化和原因', 2, (95, 470)), ('18', '材料分析题', 13, '概括、评价清末新政', 2, (470, 780)),
         ('19', '论述题', 12, '开放与观念更新，自拟论题论述', 3, (40, 300)), ('20', '材料分析题', 15, '农村改革的成就和意义', 3, (300, 720))]
ROWS17 = [{'part': '(1)', 'what': '由官营手工业为主到民营手工业占据主导\n由农村家庭副业到出现专业化的手工业市镇\n出现雇佣关系（机户出资，机工出力）', 'note': '答到一点 2 分，最多 4 分', 'score': 4, 'partial': True},
          {'part': '(2)', 'what': '农业生产发展，经济作物种植扩大，高产作物推广\n商品经济活跃，国内市场扩大\n赋役折银，政府对手工业者的人身控制松弛\n白银大量流入，白银货币化\n江南人口增长，劳动力充足\n区域分工，粮食可由湖广供应',
           'note': '答到一点 2 分，最多 8 分；言之有理可酌情给分', 'score': 8, 'partial': True, 'unsure': '原件上“言之有理可酌情给分”没写怎么给，请核对'}]
ROWS18 = [{'part': '(1)', 'what': '军事上编练新军\n经济上奖励实业、颁布商律\n教育上废科举、兴学堂、派留学生\n政治上改革官制', 'note': '答到一点 2 分，最多 6 分', 'score': 6, 'partial': True},
          {'part': '(2)', 'what': '积极：推动资本主义经济发展和教育近代化，客观上为辛亥革命准备了条件', 'note': '', 'score': 4, 'partial': True},
          {'part': '(2)', 'what': '局限：目的是维护清朝统治，加重人民负担，激化社会矛盾', 'note': '', 'score': 3, 'partial': True}]
LEVELS19 = [{'name': '一等', 'min': 10, 'max': 12, 'what': '论题明确，史实准确丰富，史论结合紧密，逻辑清晰'}, {'name': '二等', 'min': 7, 'max': 9, 'what': '论题较明确，史实基本准确，有论证'},
            {'name': '三等', 'min': 4, 'max': 6, 'what': '论题不够明确，史实有误或单薄，论证不足'}, {'name': '四等', 'min': 0, 'max': 3, 'what': '没有论题，或史实错误严重'}]
BLANKS = [{'part': '12', 'what': '', 'note': '两个值都要写出来，写对一个不给分', 'score': 5, 'answers': ['1', '-2'], 'every': True}, {'part': '13', 'what': '', 'note': '写成角度制也给分；写成不等式不给分', 'score': 5, 'answers': ['[π/4,3π/4]', '[45°,135°]']},
          {'part': '14', 'what': '', 'note': '', 'score': 5, 'answers': ['7']}]
ANSWER17 = '''（1）变化：①由官营手工业为主到民营手工业占据主导；②由农村家庭副业到出现专业化的手工业市镇；③出现雇佣关系（“机户出资，机工出力”）。
（2）原因：①农业生产发展，经济作物种植扩大，高产作物推广；②商品经济活跃，国内市场扩大；③赋役折银，政府对手工业者的人身控制松弛；④白银大量流入，白银货币化；⑤江南人口增长，劳动力充足；⑥区域分工，粮食可由湖广供应。'''
RULES = [{'row': 1, 'text': '只写“手工业发展”“织布的人多了”不给分，要写出性质或组织形式的变化', 'from': []},
         {'row': 2, 'text': '只写“经济发展”不给分，要写清楚是农业、商品经济还是别的', 'from': []}, {'row': 0, 'text': '答非所问、只抄材料原文的，这一小问最多给 2 分', 'from': []}]


def kind_of(prompt):
    if '请把里面的每一道大题认出来' in prompt:
        return 'find'
    if '题目照原样完整抄下来，批改的时候要用' in prompt:
        return 'text'
    if '你在帮一位老师准备批改一道题' in prompt:
        return 'table'
    if '归纳成可以写进评分标准的规则' in prompt:
        return 'rules'
    if '录入电脑' in prompt:
        return 'blanks'
    if '先判断整篇属于哪一档，再在这一档的分数段里给分' in prompt:
        return 'levels'
    if '正在批改一道题' in prompt:
        return 'points'
    if '{"items":[{"id":1,"ok":true' in prompt:
        return 'second'
    if '加印了一行校验码' in prompt:
        return 'sure'
    return 'other'


def size_of(url):
    from PIL import Image
    try:
        return Image.open(io.BytesIO(base64.b64decode(url.split(',', 1)[1]))).size
    except Exception:
        return None


class FakeAI:
    MODELS = ['deepseek-v4.1-flash', 'gpt-6-luna', 'Qwen-VL-Max']

    def __init__(self):
        self.delay = 0.0
        self.delays = {}              # 某一种活单独等多久
        self.hits = []                # [(种类, 提示词, 图的张数)]
        self.sizes = []               # 每次请求里各张图的 (宽, 高)
        self.next = {}                # 种类 -> 接下来要回的话（先用这些，用完了才回编好的）
        self.graded = 0
        self.grades = []              # 接下来几份各得多少（points：[第一行, 第二行…]；blanks：[抄到的…]；levels：基准分）
        self.lock = threading.Lock()
        ai = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, obj):
                data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:
                    pass

            def do_GET(self):
                self._reply(200 if self.path.endswith('/models') else 404, {'object': 'list', 'data': [{'id': i} for i in ai.MODELS]})

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)).decode('utf-8'))
                words, images = '', []
                for m in req.get('messages') or []:
                    c = m.get('content')
                    for x in c if isinstance(c, list) else [{'type': 'text', 'text': c}]:
                        if x.get('type') == 'text':
                            words += (x.get('text') or '') + '\n'
                        elif x.get('type') == 'image_url':
                            images.append(x['image_url']['url'])
                k = kind_of(words)
                with ai.lock:
                    ai.hits.append((k, words, len(images)))
                    ai.sizes.append([size_of(u) for u in images])
                    queue = ai.next.get(k) or []
                    out = queue.pop(0) if queue else None
                time.sleep(ai.delays.get(k, ai.delay))
                if isinstance(out, int):
                    return self._reply(out, {'error': {'message': {429: 'rate limit exceeded', 401: 'Invalid API key', 402: 'insufficient balance'}.get(out, 'server error')}})
                if isinstance(out, dict):
                    return self._reply(400, out)
                if out is None:
                    out = ai.make(k, words, images)
                self._reply(200, {'choices': [{'message': {'role': 'assistant', 'content': out}, 'finish_reason': 'stop'}]})

        class S(ThreadingHTTPServer):
            daemon_threads = True
        self.srv = S(('127.0.0.1', 0), H)
        self.base = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()

    def say(self, kind, *words):
        self.next.setdefault(kind, []).extend(w if isinstance(w, str) else json.dumps(w, ensure_ascii=False) for w in words)

    def fail(self, kind, *codes):
        self.next.setdefault(kind, []).extend(codes)

    def count(self, kind):
        return sum(1 for h in self.hits if h[0] == kind)

    # ---------- 编好的回答 ----------
    def make(self, kind, words, images):
        d = lambda o: json.dumps(o, ensure_ascii=False)      # noqa: E731
        if kind == 'find':
            n = len(images)
            if n >= 3:
                qs = [{'no': a, 'type': b, 'full': f, 'brief': c, 'text': '', 'spots': [{'page': p, 'left': 50, 'top': y[0], 'right': 950, 'bottom': y[1]}]} for a, b, f, c, p, y in FOUND]
            elif n:
                qs = [{'no': '17', 'type': '材料分析题', 'full': 12, 'brief': FOUND[1][3], 'text': TEXT17, 'spots': [{'page': 1, 'left': 40, 'top': 20, 'right': 960, 'bottom': 980}]}]
            else:
                m = re.search('【老师放进来的文字】\n(.+)', words, re.S)
                t = (m.group(1) if m else '').strip()
                no, full = re.match(r'\s*(\d+)', t), re.search(r'（(\d+) ?分）', t)
                qs = [{'no': no.group(1) if no else '', 'type': '简答题', 'full': int(full.group(1)) if full else None, 'brief': t[:18], 'text': t, 'spots': []}]
            return '好的，下面是认出来的题目：\n```json\n%s\n```' % d({'exam': EXAM if n >= 3 else '', 'questions': qs, 'note': ''})
        if kind == 'text':
            m = re.search('图片里有第 (.+?) 题', words)
            no = m.group(1) if m else ''
            t = {'17': TEXT17, '18': '18．（13 分）阅读材料，完成下列要求。\n材料　1901 年清政府宣布实行“新政”：编练新军，裁撤绿营；奖励实业，颁布《商人通例》《公司律》；废除科举，兴办学堂，派遣留学生；改革官制。然而财政拮据，各项新政经费多摊派于民，“民怨沸腾”。\n（1）根据材料，概括清末新政的主要内容。（6 分）\n（2）结合所学知识，评价清末新政。（7 分）',
                 '19': '19．（12 分）有学者认为“近代中国的每一次开放，都伴随着一次观念的更新”。请结合中国近代史的史实，围绕上述观点自拟论题并加以论述。（要求：论题明确，史实准确，论证充分，表述清晰。）'}.get(no, no + '．（15 分）阅读材料，回答问题。\n材料　1978 年以后，我国农村普遍推行家庭联产承包责任制。\n（1）指出农村改革取得的成就。（5 分）\n（2）说明农村改革的历史意义。（10 分）')
            return d({'text': t, 'full': None, 'figure': False, 'unsure': []})
        if kind == 'table':
            no = re.search('【题目】第 (.+?) 题', words)
            no = no.group(1) if no else ''
            fixed = re.search('老师已经定了：kind 写 "(\\w+)"', words)
            k = fixed.group(1) if fixed else 'levels' if no == '19' or '作文' in no or '写作' in no else 'blanks' if '～14' in no or '~14' in no else 'points'
            full = re.search('满分 ([\\d.]+) 分', words)
            full = float(full.group(1)) if full else 12
            o = {'kind': k, 'full': full, 'answer': ANSWER17, 'rows': [], 'levels': [], 'essay': {}, 'extra': '', 'told': ''}
            if k == 'levels':
                o['levels'] = [dict(x) for x in LEVELS19]
                if full == 60:
                    o['levels'] = [{'name': n, 'min': a, 'max': b, 'what': w} for n, a, b, w in (('一类文', 53, 60, '切合题意，中心突出，内容充实，感情真挚；结构严谨，语言流畅；深刻、有文采或有创新'), ('二类文', 45, 52, '符合题意，中心明确，内容较充实；结构完整，语言通顺；略显深刻或较有文采'),
                                                                                         ('三类文', 36, 44, '基本符合题意，中心基本明确，内容单薄；结构基本完整，语言基本通顺'), ('四类文', 0, 35, '偏离题意，或中心不明确，或文体不清，语病多'))]
                    o['essay'] = {'words': {'full': 800, 'per': 50, 'minus': 1}, 'typo': {'each': 1, 'max': 5}, 'title': 2, 'unfinished': 40}
                    o['extra'] = '套作、宿构不超过 25 分。'
            elif k == 'blanks':
                o['rows'] = [dict(x) for x in BLANKS]
                if full != 15:
                    o['rows'] = [dict(x, score=full / 3) for x in o['rows']]
            elif no == '18':
                o['rows'], o['answer'] = [dict(x) for x in ROWS18], '（1）军事上编练新军……（2）积极……局限……'
            elif full == 12:
                o['rows'] = [dict(x) for x in ROWS17]
                o['extra'] = '意思对就给分，不要求和参考答案一字不差。史实错误的那一点不给分。'
            else:
                o['rows'] = [{'part': '(1)', 'what': '答到要点一', 'note': '', 'score': full // 2, 'partial': True}, {'part': '(2)', 'what': '答到要点二', 'note': '', 'score': full - full // 2, 'partial': True}]
            if '老师没有给答案' in words:
                o['told'] = '答案是我自己拟的，第 (2) 问的要点可能不全，请逐条核对。'
                for r in o['rows'][:1]:
                    r['unsure'] = '这一问的三点是我归纳的，分值也是我分配的'
            return '```json\n%s\n```' % d(o)
        if kind == 'rules':
            ns = [int(x) for x in re.findall('〖第 (\\d+) 份〗', words)]
            rows = len(re.findall('^\\d+（', words, re.M)) or 2
            return d({'rules': [dict(r, **{'from': ns[i:i + 1] or ns[:1]}) for i, r in enumerate(RULES) if r['row'] <= rows]})
        if kind == 'second':
            return d({'items': [{'id': int(i), 'ok': True, 'why': '意思一样'} for i in re.findall('^(\\d+)\\. 标准答案', words, re.M)]})
        with self.lock:
            self.graded += 1
            n = self.graded
            mine = self.grades.pop(0) if self.grades else None
        if kind == 'points':
            rows = re.findall('^(\\d+)（(?:(.{1,12}?)，)?([\\d.]+) 分，(可以给一部分|要么给满要么 0 分)）(.*)', words, re.M)
            out = []
            for k, (i, _part, full, _how, rest) in enumerate(rows):
                full = float(full)
                if '程序核对' in rest:
                    out.append({'id': int(i), 'read': '√2', 'why': '最后写出的结果'})
                    continue
                got = mine[k] if isinstance(mine, (list, tuple)) and k < len(mine) else full - (2 * ((n + k) % 3) if full >= 4 else 0)
                out.append({'id': int(i), 'got': max(0, got), 'why': '写了“民营手工业超过官营”“出现了专门从事丝织业的市镇”' if k == 0 else '写了“白银流进来”“赋税折银，束缚少了”', 'unsure': False})
            return d({'transcript': '(1) ① 民营手工业超过官营，成为主流。② 出现了像盛泽镇这样专门从事丝织业的市镇。\n(2) ① 农业发展，桑、棉等经济作物种得多了。② 商品经济发展，市场大了。③ 赋税折银，束缚少了。④ 美洲白银流进来。',
                      'points': out, 'limit': None, 'review': '', 'comment': '变化答到两点，原因答得比较全，人口和区域分工没有写到。'})
        if kind == 'blanks':
            nos = re.findall('"no":"([^"]+)"', words[words.rfind('"blanks"'):])
            reads = mine if isinstance(mine, (list, tuple)) else (['1 或 -2', '[45°,135°]', '7'], ['1', 'π/4 ≤ α ≤ 3π/4', '7'], ['1 或 -2', '[π/4,3π/4]', '5+2'])[n % 3]
            return d({'blanks': [{'no': b, 'read': reads[k] if k < len(reads) else '', 'crossed': '', 'unclear': False} for k, b in enumerate(nos)]})
        if kind == 'levels':
            lv = re.findall('“([^”]+)”', words[words.rfind('level 写'):])
            base = mine if isinstance(mine, (int, float)) else 46 if '60 分' in words else 8
            title = '走慢一点' if '标题' in words else ''
            body = '\n'.join(['　　清晨的操场上还有薄薄的雾，跑道边的梧桐落了一地叶子。我绕着操场慢慢地走，想起昨天老师在黑板上写下的那句话：把一件小事做好，就是不平凡。'] * 13)
            o = {'title': title, 'genre': '记叙文', 'finished': True, 'handwriting': '工整', 'erasures': '少', 'parts': [], 'level': lv[1] if len(lv) > 1 else lv[0] if lv else '', 'base': base, 'deduct': [], 'score': base,
                 'typos': ['以经→已经'], 'abnormal': '', 'comment': '立意明确，结构完整，语言通顺；论证略单薄，结尾稍显仓促。'}
            return '【全文】\n%s\n%s\n【评分】\n%s' % (title, body, d(o))
        if kind == 'sure':      # “图送到了没有、写没写”：假 AI 认不出校验码，按没送到算；测试自己用 say('sure', …) 交代
            return d({'code': '', 'written': False, 'what': ''})
        if images:      # 设置页「测试」：读图上的四个数字——假 AI 看不了图，测试自己用 say('other', …) 交代
            return '0000'
        return 'OK'


def paper_image(title='17．', lines=None, w=1000, h=1300):
    """画一张"试卷 / 答案 / 学生作答"的图（PNG 字节）"""
    from PIL import Image, ImageDraw
    import fake_data
    im = Image.new('RGB', (w, h), '#FFFFFF')
    d = ImageDraw.Draw(im)
    f, y = fake_data._font(28), 60
    for line in [title] + list(lines or TEXT17.split('\n')):
        while line:
            d.text((60, y), line[:30], fill='#1A1A1A', font=f)
            line, y = line[30:], y + 46
        y += 6
        if y > h - 60:
            break
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return buf.getvalue()


def data_url(data, ctype='image/png'):
    return 'data:%s;base64,%s' % (ctype, base64.b64encode(data).decode('ascii'))
