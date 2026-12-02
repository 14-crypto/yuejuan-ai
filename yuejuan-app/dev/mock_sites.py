# -*- coding: utf-8 -*-
r"""四个阅卷网站的假页面（测面板用）：只模拟面板会读、会写的那些东西，长相随便。页面和"学生作答"的图都由本机的小服务器给。

    web = mock_sites.Web()             # 起服务器
    web.url('zhixue', port, n=5)       # 智学网的假页面：面板从 http://127.0.0.1:port/grader.js 加载，一共 5 份
页面上都有 window.__mock：papers（每一份：id、score、done）、submitted（交上去的 [id, 分数]）、at（现在第几份）。
"""
import io
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HEAD = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>%(name)s（模拟阅卷页，测试用）</title>
<style>body{font:14px/1.6 "Microsoft YaHei",sans-serif;margin:0;background:#EEF1F5;color:#333}.bar{display:flex;gap:18px;align-items:center;height:52px;padding:0 20px;background:#fff;border-bottom:1px solid #ddd}
.main{display:flex;gap:16px;padding:16px;justify-content:center}.paper{background:#fff;box-shadow:0 1px 6px rgba(0,0,0,.1)}.side{width:250px;background:#fff;padding:16px;border:1px solid #e3e3e3}
.side button{padding:7px 18px;background:#2D8CF0;color:#fff;border:0;border-radius:4px}.hideBox{display:none}img{display:block}</style></head><body>'''
LOAD = '''<script>if(!new URLSearchParams(location.search).get('nopanel')){const s=document.createElement('script');s.src='http://127.0.0.1:%(port)d/grader.js?'+Date.now();document.body.appendChild(s)}</script></body></html>'''
COMMON = '''
const Q = new URLSearchParams(location.search), N = Number(Q.get('n') || 5), V = Q.get('v') || '0';
const mock = window.__mock = { papers: [], submitted: [], at: 0, clicks: 0, stuck: false };
for (let i = 1; i <= N; i++) mock.papers.push({ id: 'paper' + V + String(i).padStart(3, '0'), img: location.origin + '/img/' + V + '/' + i + '.png', score: '', done: false });
'''

XINJIAOYU = HEAD + '''<div class="bar"><b>新教育（模拟）</b><span class="fw-600" id="pg">进度：</span><label class="auto-submit-text"><input type="checkbox" id="auto">自动提交</label></div>
<div class="main"><div class="textAlign paper"><canvas id="cv" width="861" height="300"></canvas></div><div class="side scoreBox"><div class="ant-input-number"><input class="ant-input-number-input" id="inp"></div><br><button id="ok"><span>提 交</span><span>分 数</span></button></div></div>
<script>''' + COMMON + '''
const cv = document.querySelector('#cv'), inp = document.querySelector('#inp'), ctx = cv.getContext('2d');
// 原图的地址像真的一样：…/<卷子编号>_page/write_question_16.png
for (const p of mock.papers) p.img = location.origin + '/img/' + V + '/' + Number(p.id.slice(-3)) + '/' + p.id + '_page/write_question_16.png';
let im = null;
function draw(red) { ctx.clearRect(0, 0, cv.width, cv.height); ctx.drawImage(im, 0, 0, cv.width, cv.height); if (red) { ctx.fillStyle = '#E02020'; ctx.font = 'bold 40px sans-serif'; ctx.fillText(red, 780, 60); } }
function show() {
  const p = mock.papers[mock.at];
  document.querySelector('#pg').textContent = '进度：' + (mock.at + 1) + '/' + N;
  if (!p) { document.querySelector('.textAlign').innerHTML = ''; return; }
  const i = new Image();
  i.crossOrigin = 'anonymous';
  i.onload = () => { im = i; inp.value = ''; draw(''); };
  i.src = p.img + '?sign=' + Date.now();
}
inp.addEventListener('input', () => { inp.value = inp.value.replace(/[^0-9.]/g, ''); draw(inp.value); });
function submit() {
  mock.clicks++;
  const p = mock.papers[mock.at];
  if (!p || inp.value === '' || mock.stuck) return;
  mock.submitted.push([p.id, Number(inp.value)]);
  p.done = true;
  setTimeout(() => { mock.at++; show(); }, 160);
}
document.querySelector('#ok').onclick = submit;
inp.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
mock.goto = i => { mock.at = i; show(); };
show();
</script>''' + LOAD

ZHIXUE = HEAD + '''<div class="bar"><b>智学网（模拟）</b></div><iframe id="f" style="width:100%%;height:calc(100vh - 60px);border:0"></iframe>
<script>''' + COMMON + '''
const f = document.querySelector('#f');
f.srcdoc = '<!doctype html><meta charset="utf-8"><body style="font:14px sans-serif;margin:0"><div id="app"><div style="padding:10px"><span><span>已阅量</span> <b id="pg"></b></span> <span class="auto_choose"><span class="el-switch" id="sw">自动提交</span></span></div><div style="display:flex;gap:16px;padding:10px"><div id="img_containter"><div id="topicImg_0"></div></div><div id="containter_topicTxt"><span class="label"></span><input class="topictxt_input"><button id="bnt_save">提交分数</button></div></div></div></body>';
f.onload = () => {
  const d = f.contentDocument, inp = d.querySelector('.topictxt_input'), box = d.querySelector('#topicImg_0');
  const topic = { dipTitleCut: Q.get('block') || '17', get teacherScore() { return this._s; }, set teacherScore(v) { this._s = v; }, _s: '' };
  const bar = { $data: { topicTxtList: [topic] }, topicTxtList: [topic], $children: [], $parent: null };
  const host = { $data: { topicInfo: { detail: {} } }, topicInfo: { detail: {} }, $children: [], $options: {} };
  d.querySelector('#app').__vue__ = { $data: {}, $children: [host], $options: {} };
  inp.__vue__ = bar;
  inp.addEventListener('input', () => { topic.teacherScore = inp.value; });
  function show() {
    const p = mock.papers[mock.at];
    d.querySelector('#pg').textContent = mock.at + '/' + N;
    box.innerHTML = '';
    if (!p) return;
    host.topicInfo = host.$data.topicInfo = { detail: { scanRecordId: p.id } };
    inp.value = topic.teacherScore = p.score;
    const i = d.createElement('img');
    i.width = 860;
    i.src = p.img + '?Expires=' + Date.now();
    box.append(i);
  }
  function submit() {
    mock.clicks++;
    const p = mock.papers[mock.at];
    if (!p || topic.teacherScore === '' || mock.stuck) return;
    mock.submitted.push([p.id, Number(topic.teacherScore)]);
    p.done = true; p.score = String(topic.teacherScore);
    setTimeout(() => { mock.at++; show(); }, 160);
  }
  d.querySelector('#bnt_save').onclick = submit;
  d.querySelector('#sw').onclick = e => e.target.classList.toggle('is-checked');
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
  Object.assign(mock, { inp, doc: d, topic, goto: i => { mock.at = i; show(); } });
  show();
};
</script>''' + LOAD

HAOYUEJUAN = HEAD + '''<header class="header bar"><b>阅小二（模拟）</b><span class="queTitle">23写作</span><span id="sec"></span><span class="headerType" id="pg"></span></header>
<div class="main"><div id="boxes"></div><div class="side"><div class="giveHandleCard">满 分 <b>12</b> 分</div><div class="cardCompute"><input id="inputOne"><div>自动提交 <span class="el-switch" id="sw"></span></div><br><button class="btnSubmit" id="ok">提交得分</button></div></div></div>
<script>''' + COMMON + '''
const inp = document.querySelector('#inputOne'), boxes = document.querySelector('#boxes');
mock.papers.forEach((p, i) => { p.secret = '2026' + V + String(i + 1).padStart(4, '0'); p.id = p.secret; });
function show() {
  const p = mock.papers[mock.at];
  document.querySelector('#sec').textContent = p ? '密号：' + p.secret : '';
  document.querySelector('#pg').textContent = '正在评卷：' + mock.at + ' / 效率优先';
  inp.value = p ? p.score : '';
  boxes.innerHTML = '';
  mock.papers.slice(mock.at, mock.at + 3).forEach((x, k) => { const b = document.createElement('div'); b.className = 'outBox paper' + (k ? ' hideBox' : ''); b.innerHTML = '<div class="imgSection"><img width="700"></div>'; b.querySelector('img').src = x.img + '?sign=' + Date.now(); boxes.append(b); });
}
inp.addEventListener('input', () => { inp.value = inp.value.replace(/[^0-9.]/g, ''); });
function submit() {
  mock.clicks++;
  const p = mock.papers[mock.at];
  if (!p || inp.value === '' || mock.stuck) return;
  mock.submitted.push([p.id, Number(inp.value)]);
  p.done = true; p.score = '';
  setTimeout(() => { mock.at++; show(); }, 160);
}
document.querySelector('#ok').onclick = submit;
document.querySelector('#sw').onclick = e => e.target.classList.toggle('is-checked');
inp.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
mock.goto = i => { mock.at = i; show(); };
show();
</script>''' + LOAD

AI2K12 = HEAD + '''<div id="app"><div class="bar"><b>只有实验（模拟）</b><div class="page-control"><span id="prev">上一页</span> <span id="pgt"></span> <span id="next">下一页</span></div></div>
<div class="main" id="sp"><div class="paper"><img id="im" width="700"></div><div class="side"><div class="score-input-wrap"><input></div><div class="score-tags"></div><br><button class="submit-btn">确认并下一个</button></div></div></div>
<script>''' + COMMON + '''
const root = document.querySelector('#app'), el = document.querySelector('#sp'), inp = el.querySelector('.score-input-wrap input');
mock.papers.forEach((p, i) => Object.assign(p, { id: '9' + V + '0000000000' + String(i + 1).padStart(3, '0'), checkStatus: 0, checkScore: '0', sampleFlag: 0, abnormalStatus: 0 }));
const full = Number(Q.get('full') || 12);
let score;
const sp = { $options: { name: 'SingleProofreading' }, $el: el, $children: [], studentAnswerList: [], loading: false, submitting: false, currentPage: 1, totalPage: N, autoNext: true, readonly: false, maxScore: full, innerScoreMode: 'panel',
  questionData: { typeNo: '四', questionIndex: '17' },
  get studentAnswer() { return this.studentAnswerList[0] || null; }, get score() { return score; }, set score(v) { score = v; inp.value = v == null ? '' : String(v); },
  onSubmit() {
    mock.clicks++;
    if (sp.submitting || sp.loading || score == null || mock.stuck) return;
    const p = mock.papers[mock.at];
    sp.submitting = true;
    mock.submitted.push([p.id, Number(score)]);
    p.checkScore = String(score); p.checkStatus = 1; p.done = true;
    if (!mock.order.includes(p)) mock.order.push(p);
    setTimeout(() => { sp.submitting = false; if (sp.autoNext) go(mock.at + 1); }, 150);
  } };
const rec = { $options: { name: 'GradingRecordsDialog' }, $children: [], rows: [], total: 0, pageNum: 1, pageSize: 10, loading: false, onlyUnchecked: false,
  fetchList() { rec.loading = true; setTimeout(() => { rec.total = mock.order.length; const list = mock.order.map((p, i) => ({ pageNum: i + 1, checkScore: p.checkScore })).reverse(); rec.rows = list.slice((rec.pageNum - 1) * 10, rec.pageNum * 10); rec.loading = false; }, 60); },
  onCellClick({ jumpPage }) { const p = mock.order[jumpPage - 1]; if (p) go(mock.papers.indexOf(p), jumpPage); },
  async goLastUnchecked() { const i = mock.papers.findIndex(p => !p.checkStatus); go(i < 0 ? N : i); } };
mock.order = [];
root.__vue__ = { $options: {}, $data: {}, $children: [sp, rec] };
function go(i, pos) {
  sp.loading = true; sp.score = undefined;
  setTimeout(() => {
    mock.at = i;
    const p = mock.papers[i];
    sp.studentAnswerList = p ? [{ id: p.id, userAnwerImages: p.img, checkStatus: p.checkStatus, checkScore: p.checkScore, sampleFlag: p.sampleFlag, abnormalStatus: p.abnormalStatus, userName: '（不该被读）' }] : [];
    sp.currentPage = pos || i + 1;
    sp.score = p && p.checkStatus ? Number(p.checkScore) : undefined;
    document.querySelector('#im').src = p ? p.img : '';
    document.querySelector('#pgt').textContent = sp.currentPage + '/' + N;
    sp.loading = false;
  }, 140);
}
document.querySelector('#next').onclick = () => go(mock.at + 1);
document.querySelector('#prev').onclick = () => go(mock.at - 1);
el.querySelector('.submit-btn').onclick = () => sp.onSubmit();
inp.addEventListener('input', () => { score = inp.value === '' ? undefined : Number(inp.value); });
inp.addEventListener('keydown', e => { if (e.key === 'Enter') sp.onSubmit(); });
for (let i = 0; i <= full; i++) { const t = document.createElement('span'); t.className = 'tag-item'; t.textContent = i; t.style.cssText = 'display:inline-block;padding:2px 8px;border:1px solid #ccc;margin:2px'; t.onclick = () => { sp.score = i; sp.onSubmit(); }; el.querySelector('.score-tags').append(t); }
Object.assign(mock, { sp, rec, goto: i => go(i), inp });
go(0);
</script>''' + LOAD

PAGES = {'xinjiaoyu': (XINJIAOYU, '新教育'), 'zhixue': (ZHIXUE, '智学网'), 'haoyuejuan': (HAOYUEJUAN, '阅小二'), 'ai2k12': (AI2K12, '只有实验')}
WRITE = ['(1) 民营手工业超过官营，成为主流。', '出现了专门从事丝织业的市镇。', '(2) 农业发展，桑、棉种得多了；', '商品经济发展，市场大了；白银流进来。', '赋税折银，束缚少了。']


def answer_image(v, i):
    """第 i 份"学生作答"的图：每一份都不一样"""
    from PIL import Image, ImageDraw
    import fake_data
    im = Image.new('RGB', (861, 430), '#FDFDFB')
    d = ImageDraw.Draw(im)
    d.text((30, 18), '17．（测试用，内容是编的）　%s-%d' % (v, i), fill='#777777', font=fake_data._font(20))
    for k, line in enumerate(WRITE):
        d.text((40 + (i * 7 + k * 11) % 40, 66 + k * 66), line[(i + k) % 3:], fill='#1B2A55', font=fake_data._font(38, True))
    for k in range(i % 9 + 1):
        d.rectangle((760, 30 + k * 14, 780, 38 + k * 14), fill='#445566')
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return buf.getvalue()


class Web:
    def __init__(self):
        self.got = []             # 被要过的答题图
        self.broken = set()       # 这几份的图给 403
        self.cache = {}
        web = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                u = urlparse(self.path)
                part = u.path.strip('/').split('/')
                if part[0] == 'img' and len(part) >= 3:
                    v, i = part[1], int(part[2].split('.')[0])
                    web.got.append((v, i, self.headers.get('Referer') or ''))
                    if (v, i) in web.broken:
                        return self._send(403, b'expired', 'text/plain')
                    data = web.cache.get((v, i)) or web.cache.setdefault((v, i), answer_image(v, i))
                    return self._send(200, data, 'image/png')
                if part[0] in PAGES:
                    html, name = PAGES[part[0]]
                    port = int((parse_qs(u.query).get('port') or ['0'])[0])
                    return self._send(200, (html % {'name': name, 'port': port}).encode('utf-8'), 'text/html; charset=utf-8')
                self._send(404, b'', 'text/plain')

            def _send(self, code, body, ctype):
                self.send_response(code)
                self.send_header('Content-Type', ctype)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

        class S(ThreadingHTTPServer):
            daemon_threads = True
        self.srv = S(('127.0.0.1', 0), H)
        self.port = self.srv.server_address[1]
        self.origin = 'http://127.0.0.1:%d' % self.port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, key, port, **kw):
        return '%s/%s?port=%d%s' % (self.origin, key, port, ''.join('&%s=%s' % x for x in kw.items()))

    def allow(self, site):
        """让一个网站的服务接受假页面发来的请求、下载假页面上的图"""
        site['test_origins'] = (self.origin,)
        site['images'] = tuple(site['images']) + ('127.0.0.1',)

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()
