/*
 * AI 阅卷助手 —— 新教育阅卷页面（单份模式）
 *
 * 用法：
 *   1. 双击 start_proxy.bat 启动本地转发程序，改卷期间窗口别关。
 *   2. 打开阅卷页面，按 F12 → 控制台（Console），粘贴下面这一行后回车：
 *        (d=>{const s=d.createElement('script');s.src='http://127.0.0.1:8765/grader.js?'+Date.now();d.body.appendChild(s)})(document)
 *      也可以把本文件的全部内容直接粘进控制台。刷新页面后要重新执行这一步。
 *   3. 页面左下角出现"AI 阅卷助手"面板，选好模式，点"开始"；随时可以点"暂停"。
 *
 * 换题时只需要改下面的 CONFIG 和 SYSTEM_PROMPT。
 */
(() => {
  'use strict';

  // ============================ 配置 ============================
  const CONFIG = {
    PROXY: 'http://127.0.0.1:8765',
    MODEL: 'deepseek-v4.1-flash',
    // 四个要点每点 1.5 分，平台只能打整数，按老师的习惯舍去半分（前 10 份里答中 3 点老师都给 4 分）：
    // 答中 0 / 1 / 2 / 3 / 4 个要点 → 0 / 1 / 3 / 4 / 6 分
    SCORE_BY_HITS: [0, 1, 3, 4, 6],
    // key 对应模型输出 JSON 里的字段，name 用于面板和日志显示
    POINTS: [
      { key: 'A', name: '毛词·形象' },
      { key: 'B', name: '毛词·情感' },
      { key: 'C', name: '杜诗·形象' },
      { key: 'D', name: '杜诗·情感' },
    ],
    UPSCALE: 2,                   // 原图放大几倍再发给模型，小字更容易认
    AUTO_SUBMIT_DELAY_MS: 1500,   // 全自动：填好分后停多久再提交，方便你看一眼
    NEXT_PAPER_TIMEOUT_MS: 20000, // 全自动：提交后最多等多久切到下一份
    REQUEST_TIMEOUT_MS: 90000,    // 单次调用模型的超时
    MAX_TOKENS: 4000,
  };

  // 提示词里的引号一律用中文引号“”：模型会照着用，英文双引号会把它输出的 JSON 弄坏
  const SYSTEM_PROMPT = `你是高中语文阅卷老师，批改一道古诗词阅读题，满分 6 分。图片是一名学生的手写答案（左上角印的“16.”是题号，不是答案内容）。

【诗歌】杜甫《秋兴八首》（其三）
千家山郭静朝晖，日日江楼坐翠微。
信宿渔人还泛泛，清秋燕子故飞飞。
匡衡抗疏功名薄，刘向传经心事违。
同学少年多不贱，五陵衣马自轻肥。

【题目】毛泽东《沁园春·长沙》里也有“同学少年”这一意象（“恰同学少年，风华正茂；书生意气，挥斥方遒”），它与这首诗中的“同学少年”相同还是不同？（6 分）

【参考答案】不相同。
杜诗：①“同学少年”指杜甫往日的同窗、同辈，如今大多已富贵发达，地位不再低贱，住在长安附近的五陵，穿轻裘、乘肥马，独享富贵；②借这些已经发达、轻裘肥马的同学少年的得意，反衬诗人自己不得意的处境，表达自己抑郁不得志、壮志难酬的悲愤与哀伤。
毛词：①同学们正值青春年少，风华正茂，意气奔放；②通过回忆青年时代的革命斗争生活，表现早期革命者雄姿英发的战斗风貌和豪迈气概。

【评分要点】逐条判断学生是否答到。意思对就算，不要求用词和参考答案一致；但要点必须对应到正确的那首诗、正确的对象，张冠李戴或对象搞错都不算。
A 毛词·形象：写出毛词中同学少年青春年少、风华正茂、意气风发（奔放）、昂扬向上、朝气蓬勃、雄姿英发一类的精神面貌。
B 毛词·情感：写出毛词表达的豪迈情怀（豪迈气概、豪情壮志、凌云壮志、以天下为己任、改变旧世界的抱负、革命热情等都算）。
C 杜诗·形象：写出本诗中的同学少年是杜甫往日的同窗、同辈，如今富贵发达、地位显赫、衣轻裘乘肥马、处境优越一类的形象。
  对象搞错不得分：把同学少年理解成杜甫自己（比如说“五陵衣马自轻肥”写的是作者年少时的生活），或者说成郁郁不得志、怀才不遇、心怀大志却无用武之地的人，C 都判 false。
D 杜诗·情感：核心是“看到昔日同学光鲜得意，反衬出自己抑郁不得志”，要写出杜甫本人失意、不得志一类的情感。
  算 D：写到下面这类词，并且说的是杜甫自己：郁郁（抑郁）不得志、抑郁不平、苦闷、愁苦、失意、落魄、壮志难酬（未酬）、怀才不遇、仕途坎坷、功名无成、不被重用。不要求出现“不得志”原词；同时还写了别的不对的情感也不影响。
    例：“借同学少年表达自身苦闷愁凉”“与如今的自己形成对比，抒发心中的苦闷”“自己却怀才不遇，功业未就”“诗人忧国伤时、不得志的苦闷”都算。
    “悲愤”“悲伤”“哀伤”“感慨”这类笼统的词，要明确是看到同学得意、自己却失意而生的才算。
  不算 D：
  - 只写忧国忧民、忧国伤时、忧国忧时一类（本诗主要表达的不是这个）；
  - 对同学少年的憎恨、鄙视、不屑、讽刺、不满一类，例：“表达了作者对他们的憎恨，以及对国家命运的担忧”；
  - 把情感的来由说成追慕前贤、仰慕古人、思乡、景物引起的孤独悲秋，例：“表达了作者追慕前贤的苦闷、忧伤”；
  - 把同学少年的富贵当成杜甫自己往日的生活，拿自己的过去和现在对比，只得出悲愤、悲伤一类，例：“通过对往日生活的追念与现在人生境遇形成对比，表达了诗人满腔悲愤与忧国伤时的悲伤”；
  - 只写满怀抱负、渴望建功，没写出失意；
  - 把情感安在同学少年身上，而不是杜甫自己身上。
same：学生的结论是两处“同学少年”相同，或者把两者写成同一种形象，判为 true（此时整题 0 分）。
mixed：学生的结论是“有同有异”“既相同又不同”这一类，判为 true（same 仍判 false，照常逐条判断 A～D，老师会人工确认）。

【无效内容】本题只考“同学少年”这一意象，下面这些内容不算任何要点，写得再多也不给分：
- 分析景物描写（山郭、朝晖、江楼、翠微、渔人、燕子等）、写景手法、意境氛围；
- 由景物引出的孤独、思乡、悲秋一类情绪（D 只认诗人自己失意、不得志一类的情感）；
- 毛词里写景的部分（如湘江秋景）。

【注意】
1. 先逐字转写学生答案，看不清的字用□代替，不要补全、改写或润色；涂改掉的字不算。
2. 空白、只写“不相同”几个字、只写了无效内容、答非所问：A、B、C、D 都判 false。
3. 字迹太潦草或图片不完整、无法可靠判断时，unclear 判 true，交给老师人工确认。
4. 只看学生实际写了什么，宽严适中。
5. 图上如果有红色的分数或批改记号，那是阅卷痕迹，不是学生写的，忽略。
6. text 和 reason 里需要引号时一律用中文引号“”，不要用英文双引号，保证输出是合法的 JSON。
7. reason 里只说明各要点得失，不要写总分，总分由程序按要点计算。

【输出格式】只输出一个 JSON 对象，不要输出任何其他文字：
{"text":"逐字转写的学生答案","same":false,"mixed":false,"A":false,"B":false,"C":false,"D":false,"unclear":false,"reason":"一两句话说明各要点得失"}`;
  // ==============================================================

  // 重复加载时先卸载旧的
  if (window.__aiGrader) { try { window.__aiGrader.destroy(); } catch (e) { console.warn(e); } }

  const LOG_KEY = 'aiGrader.log.v1';
  const IMG_RE = /write_question/i;
  const cleanup = [];
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const p2 = n => String(n).padStart(2, '0');
  const nowStr = () => {
    const d = new Date();
    return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
  };
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  // ---------------- 页面元素 ----------------
  const page = {
    canvases: () => [...document.querySelectorAll('.textAlign canvas')],
    input: () => document.querySelector('.scoreBox input.ant-input-number-input') || document.querySelector('input.ant-input-number-input'),
    submitBtn: () => [...document.querySelectorAll('button')].find(b => b.textContent.replace(/\s/g, '') === '提交分数'),
    autoSubmitChecked: () => {
      const c = document.querySelector('label.auto-submit-text input[type=checkbox]');
      return !!(c && c.checked);
    },
    progress: () => {
      const s = [...document.querySelectorAll('span.fw-600')].find(e => /进度/.test(e.textContent));
      return s ? s.textContent.replace(/进度[:：]?\s*/, '').trim() : '';
    },
    // 页面上的提示条和弹窗文字（提交后没切到下一份时，用来告诉你页面说了什么）
    toasts: () => [...document.querySelectorAll('.ant-message-notice, .ant-modal-wrap .ant-modal-body, .ant-modal-confirm-content')]
      .filter(n => n.offsetParent !== null).map(n => n.textContent.trim()).filter(Boolean),
  };

  // ---------------- 记录页面加载过的答题原图 ----------------
  // 页面把原图（861 像素宽）压扁画在 canvas 上，直接截 canvas 字会变形，所以要找到原图发给模型。
  const candidates = new Map(); // url -> { t, promise }
  function noteImage(url) {
    if (typeof url !== 'string' || !IMG_RE.test(url)) return;
    const c = candidates.get(url);
    if (c) { c.t = Date.now(); return; }
    candidates.set(url, { t: Date.now(), promise: null });
    if (candidates.size > 30) {
      let oldest = null;
      for (const [u, v] of candidates) if (!oldest || v.t < oldest[1].t) oldest = [u, v];
      candidates.delete(oldest[0]);
    }
  }
  function loadImage(url) {
    if (!candidates.has(url)) noteImage(url); // 只补登记，不刷新"最近出现"时间
    const c = candidates.get(url);
    if (!c.promise) {
      c.promise = new Promise((resolve, reject) => {
        const im = new Image();
        im.crossOrigin = 'anonymous';
        im.onload = () => resolve(im);
        im.onerror = () => { c.promise = null; reject(new Error('原图加载失败')); };
        im.src = url;
      });
    }
    return c.promise;
  }
  try { performance.setResourceTimingBufferSize(5000); } catch (e) { /* ignore */ }
  performance.getEntriesByType('resource').forEach(e => noteImage(e.name));
  let perfObserver = null;
  try {
    perfObserver = new PerformanceObserver(list => list.getEntries().forEach(e => noteImage(e.name)));
    perfObserver.observe({ type: 'resource', buffered: true });
  } catch (e) { /* ignore */ }

  // 记下每个 canvas 最近画上去的是哪张原图
  const drawnOn = new WeakMap();
  const origDrawImage = CanvasRenderingContext2D.prototype.drawImage;
  const hookedDrawImage = function (src, ...rest) {
    try {
      const u = src && src.src;
      if (typeof u === 'string' && IMG_RE.test(u)) {
        noteImage(u);
        if (this.canvas) drawnOn.set(this.canvas, u);
      }
    } catch (e) { /* ignore */ }
    return origDrawImage.call(this, src, ...rest);
  };
  CanvasRenderingContext2D.prototype.drawImage = hookedDrawImage;
  cleanup.push(() => {
    if (CanvasRenderingContext2D.prototype.drawImage === hookedDrawImage) CanvasRenderingContext2D.prototype.drawImage = origDrawImage;
  });

  // ---------------- 画面指纹：判断是不是换了一份 ----------------
  // 必须按原尺寸读像素：把 canvas 缩小再比，细笔画会失真，同一张图也对不上
  function readCanvas(c) {
    const ctx = c.getContext('2d');
    return ctx ? ctx.getImageData(0, 0, c.width, c.height).data : null;
  }
  function canvasSig(c) {
    if (!c || !c.width || !c.height) return '';
    try {
      const d = readCanvas(c);
      if (!d) return 'X:' + (drawnOn.get(c) || '') + '|' + page.progress();
      let h = 2166136261, opaque = 0;
      for (let i = 0; i < d.length; i += 20) { // 每隔 5 个像素取一个
        if (d[i + 3]) opaque++;
        h = Math.imul(h ^ ((d[i] + d[i + 1] + d[i + 2]) >> 4), 16777619) >>> 0;
      }
      if (!opaque) return ''; // 全透明：还没画好
      return `${c.width}x${c.height}:${h.toString(36)}`;
    } catch (e) {
      return 'X:' + (drawnOn.get(c) || '') + '|' + page.progress();
    }
  }

  // ---------------- 找出 canvas 上显示的是哪张原图 ----------------
  const cmpCanvas = document.createElement('canvas');
  function imageDiff(pageData, W, H, img) {
    cmpCanvas.width = W; cmpCanvas.height = H;
    const x = cmpCanvas.getContext('2d', { willReadFrequently: true });
    x.clearRect(0, 0, W, H);
    origDrawImage.call(x, img, 0, 0, W, H); // 页面也是把原图拉伸到整个 canvas
    const b = x.getImageData(0, 0, W, H).data;
    let s = 0, n = 0;
    for (let i = 0; i < b.length; i += 12) { s += Math.abs(b[i] - pageData[i]); n++; }
    return s / n;
  }
  // 记住原图尺寸。加载脚本时正显示的那份卷子，如果浏览器已经没有它的加载记录（页面开久了会这样），
  // 就找不到原图，只能用页面上压扁的 canvas；这时按记住的尺寸把它拉回原比例再发给模型
  const SIZE_KEY = 'aiGrader.imgSize.v1';
  let knownSize = null;
  try { knownSize = JSON.parse(localStorage.getItem(SIZE_KEY) || 'null'); } catch (e) { knownSize = null; }
  function rememberSize(img) {
    if (!img || !img.naturalWidth) return;
    if (knownSize && knownSize.w === img.naturalWidth && knownSize.h === img.naturalHeight) return;
    knownSize = { w: img.naturalWidth, h: img.naturalHeight };
    try { localStorage.setItem(SIZE_KEY, JSON.stringify(knownSize)); } catch (e) { /* ignore */ }
  }
  function canvasToModelImage(c) {
    const s = Math.max(1, CONFIG.UPSCALE);
    const h = knownSize && knownSize.w === c.width ? knownSize.h : c.height; // 宽度对得上才按原比例拉回
    const out = document.createElement('canvas');
    out.width = Math.round(c.width * s);
    out.height = Math.round(h * s);
    const x = out.getContext('2d');
    x.fillStyle = '#fff';
    x.fillRect(0, 0, out.width, out.height);
    x.imageSmoothingEnabled = true;
    x.imageSmoothingQuality = 'high';
    origDrawImage.call(x, c, 0, 0, out.width, out.height);
    return out.toDataURL('image/jpeg', 0.92);
  }

  function makePaper(url, img) {
    rememberSize(img);
    const path = url.split('?')[0];
    const seg = path.split('/');
    const m = path.match(/write_question_(\d+)/i);
    return { key: path, url, img, imageId: (seg[seg.length - 2] || '').replace(/_page$/, ''), question: m ? m[1] : '' };
  }
  async function resolvePaper(canvas) {
    const urls = [...candidates.keys()].sort((a, b) => candidates.get(b).t - candidates.get(a).t);
    const hookUrl = drawnOn.get(canvas);
    if (hookUrl) {
      const i = urls.indexOf(hookUrl);
      if (i >= 0) urls.splice(i, 1);
      urls.unshift(hookUrl);
    }
    let pageData;
    try { pageData = readCanvas(canvas); } catch (e) { pageData = null; }
    if (!pageData) {
      if (!hookUrl) return null;
      const img = await loadImage(hookUrl).catch(() => null);
      return img ? makePaper(hookUrl, img) : null;
    }
    const W = canvas.width, H = canvas.height;
    let best = null, second = Infinity;
    for (const url of urls.slice(0, 12)) {
      let img;
      try { img = await loadImage(url); } catch (e) { continue; }
      const d = imageDiff(pageData, W, H, img);
      if (d < 4) return makePaper(url, img); // 基本一模一样
      if (!best || d < best.d) { if (best) second = Math.min(second, best.d); best = { url, img, d }; } else second = Math.min(second, d);
    }
    if (best && best.d < 15 && best.d < second * 0.5) return makePaper(best.url, best.img);
    return null;
  }
  function toModelImage(img) {
    const s = Math.max(1, CONFIG.UPSCALE);
    const c = document.createElement('canvas');
    c.width = Math.round(img.naturalWidth * s);
    c.height = Math.round(img.naturalHeight * s);
    const x = c.getContext('2d');
    x.fillStyle = '#fff';
    x.fillRect(0, 0, c.width, c.height);
    x.imageSmoothingEnabled = true;
    x.imageSmoothingQuality = 'high';
    origDrawImage.call(x, img, 0, 0, c.width, c.height);
    return c.toDataURL('image/jpeg', 0.92);
  }

  // ---------------- 调模型、算分 ----------------
  // 模型偶尔在字符串里混进英文双引号，JSON 就不合法了。这时按字段名把各项抠出来：
  // 算分只看几个 true/false，抠得出来就不影响分数
  function looseParse(raw) {
    const o = {};
    for (const k of ['same', 'unclear', ...CONFIG.POINTS.map(p => p.key)]) {
      const m = raw.match(new RegExp('"' + k + '"\\s*:\\s*(true|false)'));
      if (!m) throw new Error('模型返回的 JSON 解析失败：' + raw.slice(0, 100));
      o[k] = m[1] === 'true';
    }
    const mx = raw.match(/"mixed"\s*:\s*(true|false)/);
    o.mixed = mx ? mx[1] === 'true' : false;
    const t = raw.match(/"text"\s*:\s*"([\s\S]*?)"\s*,\s*"same"\s*:/);
    const r = raw.match(/"reason"\s*:\s*"([\s\S]*)"\s*\}\s*$/);
    o.text = t ? t[1] : '';
    o.reason = r ? r[1] : '';
    return o;
  }
  function parseResult(text) {
    const s = text.indexOf('{'), e = text.lastIndexOf('}');
    if (s < 0 || e <= s) throw new Error('模型没有按格式返回：' + text.slice(0, 100));
    const raw = text.slice(s, e + 1);
    let o;
    try { o = JSON.parse(raw); } catch (err) { o = looseParse(raw); }
    if (!o || typeof o !== 'object') throw new Error('模型返回的不是 JSON 对象：' + raw.slice(0, 100));
    const missing = ['same', 'unclear', ...CONFIG.POINTS.map(p => p.key)].filter(k => o[k] === undefined);
    if (missing.length) throw new Error('模型返回缺少字段 ' + missing.join('、') + '：' + raw.slice(0, 100)); // 缺字段就重试，不当成没答到
    const yes = v => v === true || v === 'true' || v === 1 || v === '是';
    const r = { text: String(o.text ?? '').trim(), same: yes(o.same), mixed: yes(o.mixed), unclear: yes(o.unclear), reason: String(o.reason ?? '').trim(), points: {} };
    for (const p of CONFIG.POINTS) r.points[p.name] = yes(o[p.key]);
    return r;
  }
  function scoreOf(r) {
    if (r.same) return 0;
    const hits = Object.values(r.points).filter(Boolean).length;
    return CONFIG.SCORE_BY_HITS[hits];
  }
  async function callModel(dataUrl, pauseSignal) {
    const body = JSON.stringify({
      model: CONFIG.MODEL,
      temperature: 0,
      max_tokens: CONFIG.MAX_TOKENS,
      messages: [
        { role: 'system', content: SYSTEM_PROMPT },
        { role: 'user', content: [
          { type: 'text', text: '请批改图片中的学生答案，只输出 JSON。' },
          { type: 'image_url', image_url: { url: dataUrl } },
        ] },
      ],
    });
    let lastErr = null;
    for (let attempt = 0; attempt < 3; attempt++) {
      if (attempt) await sleep(attempt * 3000);
      if (pauseSignal.aborted) throw new DOMException('paused', 'AbortError');
      const ctrl = new AbortController();
      const onPause = () => ctrl.abort();
      pauseSignal.addEventListener('abort', onPause);
      let timedOut = false;
      const timer = setTimeout(() => { timedOut = true; ctrl.abort(); }, CONFIG.REQUEST_TIMEOUT_MS);
      let resp, raw;
      try {
        resp = await fetch(CONFIG.PROXY + '/v1/chat/completions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, signal: ctrl.signal });
        raw = await resp.text();
      } catch (e) {
        if (pauseSignal.aborted) throw e;
        lastErr = new Error(timedOut ? '模型超过 ' + CONFIG.REQUEST_TIMEOUT_MS / 1000 + ' 秒没返回' : '连不上本地转发程序（start_proxy.bat 开着吗？）');
        continue;
      } finally {
        clearTimeout(timer);
        pauseSignal.removeEventListener('abort', onPause);
      }
      if (resp.status === 429 || resp.status >= 500) { lastErr = new Error(`模型接口返回 ${resp.status}：${raw.slice(0, 150)}`); continue; }
      if (!resp.ok) throw new Error(`模型接口返回 ${resp.status}：${raw.slice(0, 200)}`);
      let data;
      try { data = JSON.parse(raw); } catch (e) { throw new Error('模型接口返回的不是 JSON：' + raw.slice(0, 150)); }
      let content = data && data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
      if (Array.isArray(content)) content = content.map(p => (typeof p === 'string' ? p : p.text || '')).join('');
      try { return parseResult(String(content || '')); } catch (e) { lastErr = e; } // 格式不对就重试
    }
    throw lastErr;
  }

  // ---------------- 填分 ----------------
  const valueSetter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  function fillScore(v) {
    const inp = page.input();
    if (!inp) throw new Error('找不到打分输入框');
    inp.focus();
    valueSetter.call(inp, String(v));
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    inp.dispatchEvent(new Event('change', { bubbles: true }));
    if (inp.value.trim() !== String(v)) throw new Error('分数没能填进打分框');
  }

  // ---------------- 日志 ----------------
  let logs = [];
  try { logs = JSON.parse(localStorage.getItem(LOG_KEY) || '[]'); if (!Array.isArray(logs)) logs = []; } catch (e) { logs = []; }
  function saveLogs() {
    try { localStorage.setItem(LOG_KEY, JSON.stringify(logs.slice(-3000))); } catch (e) { /* ignore */ }
  }
  function upsertLog(entry) {
    const img = entry._img; delete entry._img;  // 原图只发给转发程序存档，不写进 localStorage（太大）
    const i = logs.findIndex(e => e.id === entry.id);
    const merged = i >= 0 ? Object.assign(logs[i], entry) : entry;
    if (i < 0) logs.push(merged);
    saveLogs();
    ui.renderLog();
    const body = (img && !merged.imageFiles) ? Object.assign({}, merged, { images: [img] }) : merged;
    fetch(CONFIG.PROXY + '/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(r => { ui.setProxy(r.ok); return r.ok ? r.json().catch(() => null) : null; })
      .then(d => { if (d && d.imageFiles && d.imageFiles.length) { merged.imageFiles = d.imageFiles; saveLogs(); } })
      .catch(() => ui.setProxy(false));
    console.log('[AI阅卷]', merged.progress, 'AI', merged.aiScore, '分', merged.finalScore != null ? '提交 ' + merged.finalScore + ' 分' : '', merged.text || merged.note || '');
    return merged;
  }

  // 你（或脚本）点"提交分数"/在打分框按回车时，记下实际提交的分数
  const finalSnap = new Map(); // 卷子 key -> 提交时打分框里的分数
  function snapshotFinal() {
    const p = state.paper;
    const c = page.canvases()[0];
    const inp = page.input();
    if (!p || !c || !inp) return;
    // 填分后图上会多一个红色分数，画面指纹变了，所以再直接跟原图比一次
    let sameShown = canvasSig(c) === p.sig || (drawnOn.get(c) || '').split('?')[0] === p.key;
    if (!sameShown && p.img) {
      try { sameShown = imageDiff(readCanvas(c), c.width, c.height, p.img) < 15; } catch (e) { /* ignore */ }
    }
    const v = inp.value.trim();
    if (!sameShown || v === '' || isNaN(Number(v))) return;
    const n = Number(v);
    finalSnap.set(p.key, n);
    const e = logs.find(x => x.id === p.key);
    if (e && e.finalScore !== n) { upsertLog({ id: p.key, finalScore: n }); if (state.shownId === p.key) ui.showEntry(e); }
  }
  const onDocClick = ev => {
    const t = ev.target;
    const btn = t instanceof Element ? t.closest('button') : null;
    if (btn && btn.textContent.replace(/\s/g, '') === '提交分数') snapshotFinal();
  };
  // 平台"键盘打分"时光标不在打分框里按回车也能提交，所以回车不限定在打分框里
  const onDocKey = ev => {
    if (ev.key !== 'Enter') return;
    const t = ev.target;
    if (t instanceof Element && t.closest('#aig-root')) return; // 面板里的按键不算
    if (t instanceof Element && t !== page.input() && t.matches('input, textarea, [contenteditable="true"]')) return; // 在别的输入框里回车不算
    snapshotFinal();
  };
  document.addEventListener('click', onDocClick, true);
  document.addEventListener('keydown', onDocKey, true);
  cleanup.push(() => {
    document.removeEventListener('click', onDocClick, true);
    document.removeEventListener('keydown', onDocKey, true);
  });

  // ---------------- 面板 ----------------
  const style = document.createElement('style');
  style.textContent = `
#aig-root{position:fixed;left:16px;top:80px;width:680px;height:500px;min-width:420px;min-height:280px;max-width:calc(100vw - 8px);max-height:calc(100vh - 8px);resize:both;overflow:hidden;display:flex;flex-direction:column;z-index:2147483000;background:#fff;border:1px solid #d0d7e2;border-radius:8px 8px 2px 8px;box-shadow:0 6px 24px rgba(0,0,0,.15);font:13px/1.55 "Microsoft YaHei",-apple-system,sans-serif;color:#222}
#aig-root.aig-min{height:auto!important;min-height:0;resize:none}
#aig-root *{box-sizing:border-box}
#aig-root .aig-head{flex:none;display:flex;align-items:center;gap:8px;padding:6px 10px;background:#f3f6fb;border-bottom:1px solid #e3e8f0;border-radius:8px 8px 0 0;cursor:move;user-select:none}
#aig-root .aig-dot{width:8px;height:8px;border-radius:50%;background:#aaa;flex:none}
#aig-root.aig-on .aig-dot{background:#19a15f}
#aig-root .aig-state{color:#666}
#aig-root .aig-proxy{margin-left:auto;color:#999}
#aig-root .aig-proxy.ok{color:#19a15f}
#aig-root .aig-proxy.bad{color:#d4380d}
#aig-root button{font:inherit;padding:2px 10px;border:1px solid #c8d0dc;border-radius:4px;background:#fff;color:#222;cursor:pointer}
#aig-root button:hover{border-color:#1f6fff;color:#1f6fff}
#aig-root button:disabled{opacity:.45;cursor:default;border-color:#c8d0dc;color:#222}
#aig-root button.aig-start{background:#1f6fff;border-color:#1f6fff;color:#fff}
#aig-root button.aig-start:disabled{color:#fff}
#aig-root .aig-body{flex:1;min-height:0;display:flex;flex-direction:column;padding:8px 10px 14px}
#aig-root.aig-min .aig-body{display:none}
#aig-root .aig-row{flex:none;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#aig-root .aig-row label{display:flex;align-items:center;gap:3px;cursor:pointer}
#aig-root .aig-alert{flex:none;display:none;margin-top:6px;padding:4px 8px;background:#fff4e5;border:1px solid #ffd591;border-radius:4px;color:#ad4e00}
#aig-root .aig-alert.show{display:block}
#aig-root .aig-cur{flex:2 1 0;min-height:70px;margin-top:6px;padding:6px 8px;background:#fafbfd;border:1px solid #eef1f6;border-radius:4px;overflow:auto}
#aig-root .aig-cur-head{font-weight:600}
#aig-root .aig-score{font-size:17px;color:#1f6fff;margin:0 3px}
#aig-root .aig-hit{color:#19a15f;font-weight:400}
#aig-root .aig-miss{color:#bbb;font-weight:400}
#aig-root .aig-muted{color:#888}
#aig-root .aig-log-head{flex:none;display:flex;align-items:center;gap:8px;margin-top:6px}
#aig-root .aig-count{margin-right:auto;color:#666}
#aig-root .aig-log{flex:3 1 0;min-height:80px;margin-top:4px;overflow:auto;border:1px solid #eef1f6;border-radius:4px}
#aig-root table{width:100%;border-collapse:collapse;table-layout:fixed}
#aig-root th,#aig-root td{padding:2px 6px;border-bottom:1px solid #f0f2f5;text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#aig-root th{position:sticky;top:0;background:#f7f9fc;font-weight:600}
#aig-root tbody tr{cursor:pointer}
#aig-root tr.aig-diff td{background:#fff7e6}
#aig-root tbody tr:hover td{background:#eef4ff}
`;
  document.head.appendChild(style);
  cleanup.push(() => style.remove());

  const root = document.createElement('div');
  root.id = 'aig-root';
  root.innerHTML = `
<div class="aig-head"><span class="aig-dot"></span><b>AI 阅卷助手</b><span class="aig-state">已暂停</span><span class="aig-proxy">转发程序：检测中…</span><button class="aig-minbtn" title="收起/展开">—</button></div>
<div class="aig-body">
  <div class="aig-row">
    <button class="aig-start">▶ 开始</button>
    <button class="aig-pause" disabled>⏸ 暂停</button>
    <label><input type="radio" name="aig-mode" value="semi" checked>半自动（AI 填分，你来提交）</label>
    <label><input type="radio" name="aig-mode" value="auto">全自动（AI 填分并提交）</label>
  </div>
  <div class="aig-alert"></div>
  <div class="aig-cur"><div class="aig-cur-head aig-muted">点"开始"后，AI 会识别当前这份答案并把分数填进打分框</div><div class="aig-cur-text"></div><div class="aig-cur-reason aig-muted"></div></div>
  <div class="aig-log-head"><span class="aig-count"></span><button class="aig-export">导出 CSV</button><button class="aig-clear" title="只清空网页里的记录，本地 ai_grader_log.csv 不受影响">清空日志</button></div>
  <div class="aig-log"><table><colgroup><col style="width:82px"><col style="width:48px"><col style="width:34px"><col style="width:38px"><col></colgroup>
    <thead><tr><th>进度</th><th>时间</th><th>AI</th><th>提交</th><th>识别文本（点一行看详情）</th></tr></thead><tbody></tbody></table></div>
</div>`;
  document.body.appendChild(root);
  cleanup.push(() => root.remove());
  const $ = sel => root.querySelector(sel);

  const ui = {
    setRunning(on) {
      root.classList.toggle('aig-on', on);
      $('.aig-state').textContent = on ? '运行中' : '已暂停';
      $('.aig-start').disabled = on;
      $('.aig-pause').disabled = !on;
      root.querySelectorAll('input[name=aig-mode]').forEach(r => { r.disabled = on; });
    },
    setState(t) { $('.aig-state').textContent = t; },
    setProxy(ok) {
      const e = $('.aig-proxy');
      e.textContent = ok ? '转发程序：已连接' : '转发程序：没连上（先运行 start_proxy.bat）';
      e.className = 'aig-proxy ' + (ok ? 'ok' : 'bad');
    },
    alert(msg) {
      const e = $('.aig-alert');
      e.textContent = msg || '';
      e.classList.toggle('show', !!msg);
    },
    showWorking(entry) {
      state.shownId = entry.id;
      $('.aig-cur-head').className = 'aig-cur-head';
      $('.aig-cur-head').textContent = `进度 ${entry.progress} · AI 识别中…`;
      $('.aig-cur-text').textContent = '';
      $('.aig-cur-reason').textContent = '';
    },
    showEntry(e) {
      state.shownId = e.id;
      const pts = CONFIG.POINTS.map(p => {
        const hit = !!(e.points && e.points[p.name]);
        return `<span class="${hit ? 'aig-hit' : 'aig-miss'}">${esc(p.name)}${hit ? '✓' : '✗'}</span>`;
      }).join(' ');
      const extra = [
        e.same ? '<b style="color:#d4380d">判为"相同"，0 分</b>' : '',
        e.mixed ? '<b style="color:#d48806">结论有同有异，需人工确认</b>' : '',
        e.unclear ? '<b style="color:#d48806">字迹不清，需人工确认</b>' : '',
        e.finalScore != null ? `已提交 ${esc(e.finalScore)} 分` : '',
      ].filter(Boolean).join(' · ');
      $('.aig-cur-head').className = 'aig-cur-head';
      $('.aig-cur-head').innerHTML = `进度 ${esc(e.progress)} · AI<span class="aig-score">${e.aiScore ?? '-'}</span>分　${pts}${extra ? '　' + extra : ''}`;
      $('.aig-cur-text').textContent = '识别：' + (e.text || '（空）');
      $('.aig-cur-reason').textContent = [e.reason ? '理由：' + e.reason : '', e.note ? '备注：' + e.note : ''].filter(Boolean).join('　');
    },
    renderLog() {
      const rows = logs.slice(-300).reverse();
      $('tbody').innerHTML = rows.map(e => {
        const diff = e.finalScore != null && e.aiScore != null && Number(e.finalScore) !== Number(e.aiScore);
        const txt = e.text || e.note || '';
        return `<tr data-id="${esc(e.id)}" class="${diff ? 'aig-diff' : ''}"><td>${esc(e.progress)}</td><td>${esc((e.time || '').slice(11, 16))}</td><td>${e.aiScore ?? '-'}</td><td>${e.finalScore ?? ''}</td><td title="${esc(txt)}">${esc(txt)}</td></tr>`;
      }).join('');
      const changed = logs.filter(e => e.finalScore != null && e.aiScore != null && Number(e.finalScore) !== Number(e.aiScore)).length;
      $('.aig-count').textContent = `日志 ${logs.length} 份` + (changed ? `，${changed} 份提交分和 AI 不同（黄色）` : '');
    },
  };

  $('tbody').addEventListener('click', ev => {
    const tr = ev.target.closest('tr');
    const e = tr && logs.find(x => x.id === tr.dataset.id);
    if (e) ui.showEntry(e);
  });
  $('.aig-start').addEventListener('click', () => start());
  $('.aig-pause').addEventListener('click', () => pause('已暂停。点"开始"继续'));
  root.querySelectorAll('input[name=aig-mode]').forEach(r => r.addEventListener('change', () => { if (r.checked) state.mode = r.value; }));
  $('.aig-export').addEventListener('click', exportCsv);
  let clearArmedAt = 0;
  $('.aig-clear').addEventListener('click', () => {
    const btn = $('.aig-clear');
    if (Date.now() - clearArmedAt > 3000) {
      clearArmedAt = Date.now();
      btn.textContent = '再点一次确认';
      setTimeout(() => { btn.textContent = '清空日志'; }, 3000);
      return;
    }
    clearArmedAt = 0;
    logs = [];
    saveLogs();
    ui.renderLog();
    btn.textContent = '清空日志';
  });
  // ---- 面板位置和大小：拖标题栏移动，拖右下角调大小，收起/展开；都记在浏览器里，刷新后保持 ----
  const UI_KEY = 'aiGrader.ui.v1';
  let geo = {};
  try { geo = JSON.parse(localStorage.getItem(UI_KEY) || '{}') || {}; } catch (e) { geo = {}; }
  const saveGeo = () => { try { localStorage.setItem(UI_KEY, JSON.stringify(geo)); } catch (e) { /* ignore */ } };
  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), Math.max(lo, hi));
  let placing = false;
  function placePanel() {
    placing = true; // 程序自己调整尺寸时，不当成你拖出来的大小去保存
    setTimeout(() => { placing = false; }, 200);
    const vw = window.innerWidth, vh = window.innerHeight;
    const w = Math.min(geo.width || 680, vw - 8);
    const h = Math.min(geo.height || 500, vh - 8);
    root.style.width = w + 'px';
    root.style.height = h + 'px';
    root.style.left = clamp(geo.left ?? 16, 0, vw - w) + 'px';
    root.style.top = clamp(geo.top ?? vh - h - 56, 0, vh - 40) + 'px';
  }
  if (geo.min) root.classList.add('aig-min');
  placePanel();
  window.addEventListener('resize', placePanel);
  cleanup.push(() => window.removeEventListener('resize', placePanel));

  let geoTimer = 0;
  const sizeWatcher = new ResizeObserver(() => {
    if (placing || root.classList.contains('aig-min')) return; // 收起时高度是自动的，不记
    clearTimeout(geoTimer);
    geoTimer = setTimeout(() => {
      geo.width = Math.round(root.offsetWidth);
      geo.height = Math.round(root.offsetHeight);
      saveGeo();
    }, 300);
  });
  sizeWatcher.observe(root);
  cleanup.push(() => sizeWatcher.disconnect());

  $('.aig-minbtn').addEventListener('click', () => {
    geo.min = root.classList.toggle('aig-min');
    saveGeo();
  });

  (() => {
    let drag = null;
    $('.aig-head').addEventListener('mousedown', ev => {
      if (ev.target.closest('button')) return;
      const r = root.getBoundingClientRect();
      drag = { x: ev.clientX, y: ev.clientY, left: r.left, top: r.top };
      ev.preventDefault();
    });
    const move = ev => {
      if (!drag) return;
      root.style.left = clamp(drag.left + ev.clientX - drag.x, 0, window.innerWidth - root.offsetWidth) + 'px';
      root.style.top = clamp(drag.top + ev.clientY - drag.y, 0, window.innerHeight - 40) + 'px';
    };
    const up = () => {
      if (!drag) return;
      drag = null;
      geo.left = parseFloat(root.style.left) || 0;
      geo.top = parseFloat(root.style.top) || 0;
      saveGeo();
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    cleanup.push(() => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); });
  })();

  function exportCsv() {
    const names = CONFIG.POINTS.map(p => p.name);
    const head = ['题号', '进度', '时间', '图片ID', '模式', 'AI分', '提交分', '判相同', '有同有异', '字迹不清', ...names, '识别文本', '理由', '备注'];
    const yn = v => (v === true ? '是' : v === false ? '否' : '');
    const cell = v => { const s = String(v ?? ''); return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    const lines = [head.map(cell).join(',')];
    for (const e of logs) {
      lines.push([e.question, e.progress, e.time, e.imageId, e.mode, e.aiScore, e.finalScore, yn(e.same), yn(e.mixed), yn(e.unclear),
        ...names.map(n => yn((e.points || {})[n])), e.text, e.reason, e.note].map(cell).join(','));
    }
    const blob = new Blob([String.fromCharCode(0xFEFF) + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `AI阅卷日志_${nowStr().replace(/[-: ]/g, '').slice(0, 12)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }

  async function pingProxy() {
    try {
      const r = await fetch(CONFIG.PROXY + '/ping', { cache: 'no-store' });
      ui.setProxy(r.ok);
      return r.ok;
    } catch (e) {
      ui.setProxy(false);
      return false;
    }
  }
  pingProxy();
  const pingTimer = setInterval(pingProxy, 30000);
  cleanup.push(() => clearInterval(pingTimer));

  // ---------------- 主流程 ----------------
  const state = { running: false, gen: 0, mode: 'semi', paper: null, status: new Map(), ctrl: null, shownId: null };

  function pause(msg) {
    state.running = false;
    state.gen++;
    if (state.ctrl) state.ctrl.abort();
    ui.setRunning(false);
    if (msg !== undefined) ui.alert(msg);
  }

  async function start() {
    if (state.running) return;
    ui.alert('');
    if (page.autoSubmitChecked()) { ui.alert('页面打分栏里勾选了"自动提交"，会和脚本冲突，请先取消勾选再点开始'); return; }
    if (!page.canvases().length) { ui.alert('没找到答题图片。请确认在阅卷页面，并且是"单份"模式'); return; }
    if (!(await pingProxy())) { ui.alert('连不上本地转发程序：请先双击 start_proxy.bat，窗口别关'); return; }
    state.running = true;
    const gen = ++state.gen;
    ui.setRunning(true);
    mainLoop(gen).catch(e => { console.error(e); if (state.gen === gen) pause('脚本出错：' + e.message); });
  }

  // 等画面稳定，确定当前是哪份卷子
  async function waitStablePaper(alive) {
    let lastSig = null, stableSince = 0, missingSince = 0;
    while (alive()) {
      const cs = page.canvases();
      if (cs.length > 1) { pause('检测到"多份"模式，请切回"单份"再点开始'); return null; }
      const c = cs[0];
      if (!c) {
        missingSince = missingSince || Date.now();
        if (Date.now() - missingSince > CONFIG.NEXT_PAPER_TIMEOUT_MS) { pause('页面上没有答题图片了，可能已经改完'); return null; }
        await sleep(400);
        continue;
      }
      missingSince = 0;
      const sig = canvasSig(c);
      if (!sig) { await sleep(300); continue; }
      if (sig !== lastSig) { lastSig = sig; stableSince = Date.now(); await sleep(300); continue; }
      if (Date.now() - stableSince < 500) { await sleep(200); continue; }
      const p = await resolveCurrent(c, sig);
      return alive() ? p : null;
    }
    return null;
  }

  // 确定 canvas 上现在是哪份卷子。填分后页面会在图上画一个红色分数，画面变了但卷子没变，
  // 所以核对"是不是同一份"一律比原图 key，不比画面指纹。
  async function resolveCurrent(c, sig = canvasSig(c)) {
    if (state.paper && state.paper.sig === sig) return state.paper;
    const p = await resolvePaper(c);
    state.paper = p ? Object.assign(p, { sig })
      : { key: 'canvas:' + sig, url: null, img: null, imageId: '（没匹配到原图）', question: '', sig, canvas: c };
    return state.paper;
  }

  // 等画面换成别的卷子；返回 true=换了，false=超时，null=已暂停
  async function waitPaperChange(sig, timeoutMs, alive) {
    const t0 = Date.now();
    while (alive()) {
      const c = page.canvases()[0];
      const s = c ? canvasSig(c) : '';
      if (s && s !== sig) return true;
      if (Date.now() - t0 > timeoutMs) return false;
      await sleep(400);
    }
    return null;
  }

  async function mainLoop(gen) {
    const alive = () => state.running && state.gen === gen;
    while (alive()) {
      const paper = await waitStablePaper(alive);
      if (!paper) break;
      const st = state.status.get(paper.key);
      if (!st) {
        await gradePaper(paper, alive);
        continue;
      }
      if (st === 'submitted') {
        ui.setState('运行中 · 已提交，等下一份');
        const changed = await waitPaperChange(paper.sig, CONFIG.NEXT_PAPER_TIMEOUT_MS, alive);
        if (changed === false) {
          const t = page.toasts().join('；');
          pause('提交后没有切到下一份' + (t ? '（页面提示：' + t + '）' : '') + '，已暂停。请看一下页面');
        }
        continue;
      }
      // filled / skipped：等你在页面上处理（提交后会自动切到下一份）
      ui.setState(st === 'filled' ? '运行中 · 已填分，等你提交' : '运行中 · 这份请你人工处理');
      await waitPaperChange(paper.sig, Infinity, alive);
      if (alive()) ui.setState('运行中');
    }
  }

  async function gradePaper(paper, alive) {
    const auto = state.mode === 'auto';
    const prev = logs.find(x => x.id === paper.key && x.finalScore != null);
    if (auto && prev) {
      state.status.set(paper.key, 'skipped');
      pause(`这份之前已经提交过 ${prev.finalScore} 分（可能是回评），全自动模式不会动它。请你手动处理后再点开始`);
      return;
    }
    state.status.set(paper.key, 'grading');
    ui.setState('运行中 · AI 识别中');
    const entry = {
      id: paper.key, question: paper.question, imageId: paper.imageId, progress: page.progress(), time: nowStr(),
      mode: auto ? '全自动' : '半自动', aiScore: null, finalScore: null, same: null, mixed: null, unclear: null, points: {}, text: '', reason: '', note: '',
    };
    ui.showWorking(entry);
    const ctrl = new AbortController();
    state.ctrl = ctrl;
    let r, imgDataUrl = null;
    try {
      imgDataUrl = paper.img ? toModelImage(paper.img) : canvasToModelImage(paper.canvas);
      r = await callModel(imgDataUrl, ctrl.signal);
    } catch (e) {
      state.status.delete(paper.key); // 继续后会重新识别这份
      if (ctrl.signal.aborted) { ui.showEntry(Object.assign(entry, { note: '暂停时这份还没识别完，继续后会重新识别' })); return; }
      entry.note = '出错：' + e.message;
      upsertLog(entry);
      ui.showEntry(entry);
      pause('调用模型出错：' + e.message + '。检查后点"开始"会重试这份');
      return;
    } finally {
      if (state.ctrl === ctrl) state.ctrl = null;
    }
    if (!alive()) { state.status.delete(paper.key); return; }

    const score = scoreOf(r);
    Object.assign(entry, { aiScore: score, same: r.same, mixed: r.mixed, unclear: r.unclear, points: r.points, text: r.text, reason: r.reason });
    if (imgDataUrl) entry._img = imgDataUrl;  // 随这份的日志把原卷图发给转发程序存档（阅卷日志页里能看）
    if (!paper.img) {
      entry.note = knownSize && knownSize.w === paper.canvas.width
        ? '没匹配到原图，用的是页面上的图（已拉回原比例）' : '没匹配到原图，用的是页面上压扁的图';
    }
    if (finalSnap.has(paper.key)) entry.finalScore = finalSnap.get(paper.key);
    else if (prev) entry.finalScore = prev.finalScore; // 回评时保留之前提交的分数

    // 识别期间卷子被换掉了（比如你手动提交了），就不填分
    const c = page.canvases()[0];
    const nowPaper = c ? await resolveCurrent(c) : null;
    if (!nowPaper || nowPaper.key !== paper.key) {
      entry.note = (entry.note ? entry.note + '；' : '') + '识别完时卷子已经换了，没有填分';
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      return;
    }

    if (page.autoSubmitChecked()) { // 运行中被勾上了"自动提交"：填分可能直接交上去，不填，先暂停
      state.status.delete(paper.key);
      pause('页面打分栏里勾选了"自动提交"，AI 填的分可能不经你确认就交上去，已暂停。请取消勾选后再点开始');
      return;
    }
    try {
      fillScore(score);
    } catch (e) {
      entry.note = (entry.note ? entry.note + '；' : '') + e.message;
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      pause(e.message);
      return;
    }
    state.status.set(paper.key, 'filled');
    upsertLog(entry);
    ui.showEntry(entry);
    if (!auto) return;

    // ---- 全自动：再核对一遍，然后提交 ----
    if (r.mixed || r.unclear || !paper.img) {
      const why = r.mixed ? '结论写的是“有同有异”' : r.unclear ? '字迹潦草或图片不完整' : '没匹配到原图';
      pause(`这份${why}，需要你人工确认。AI 给了 ${score} 分并已填好，请确认或修改后点"提交分数"，再点"开始"继续`);
      return;
    }
    ui.setState(`运行中 · ${CONFIG.AUTO_SUBMIT_DELAY_MS / 1000} 秒后提交`);
    await sleep(CONFIG.AUTO_SUBMIT_DELAY_MS);
    if (!alive()) return;
    const c2 = page.canvases()[0];
    const p2 = c2 ? await resolveCurrent(c2) : null;
    if (!alive()) return;
    if (!p2 || p2.key !== paper.key) return; // 卷子已经变了
    const inp = page.input();
    if (!inp || inp.value.trim() !== String(score)) { pause('打分框里的分数被改动过，这份没有自动提交'); return; }
    if (page.autoSubmitChecked()) { pause('页面打分栏里勾选了"自动提交"，请取消后再点开始'); return; }
    const btn = page.submitBtn();
    if (!btn || btn.disabled) { pause('找不到可以点的"提交分数"按钮'); return; }
    inp.blur();
    await sleep(150);
    if (!alive()) return;
    btn.click();
    state.status.set(paper.key, 'submitted');
  }

  function destroy() {
    pause();
    while (cleanup.length) { try { cleanup.pop()(); } catch (e) { /* ignore */ } }
    try { if (perfObserver) perfObserver.disconnect(); } catch (e) { /* ignore */ }
    delete window.__aiGrader;
  }

  ui.renderLog();
  window.__aiGrader = {
    destroy, start, pause, state, CONFIG,
    logs: () => logs,
    debug: () => {
      const c = page.canvases()[0];
      return { candidates: candidates.size, hookSeen: !!(c && drawnOn.get(c)), sig: c ? canvasSig(c) : '', paperKey: state.paper && state.paper.key };
    },
  };
  console.log('[AI阅卷] 已加载。页面左下角是控制面板；卸载请运行 __aiGrader.destroy()');
})();
