/*
 * 新教育：答题图画在 canvas 上（被压扁过，直接截下来字会变形），所以要找到原图发给 AI。
 * 填分以后页面会在图上画一个红色的分数，画面变了但卷子没变，所以“是不是同一份”一律比原图，不比画面。
 */
window.__yjPanel(tools => {
  'use strict';
  const { S, sleep, setValue, cleanup } = tools;
  const IMG = /write_question/i;
  const page = {
    canvases: () => [...document.querySelectorAll('.textAlign canvas')],
    input: () => document.querySelector('.scoreBox input.ant-input-number-input') || document.querySelector('input.ant-input-number-input'),
    submit: () => [...document.querySelectorAll('button')].find(b => b.textContent.replace(/\s/g, '') === '提交分数'),
    autoSubmit: () => { const c = document.querySelector('label.auto-submit-text input[type=checkbox]'); return !!(c && c.checked); },
    progress: () => { const s = [...document.querySelectorAll('span.fw-600')].find(e => /进度/.test(e.textContent)); return s ? s.textContent.replace(/进度[:：]?\s*/, '').trim() : ''; },
    toasts: () => [...document.querySelectorAll('.ant-message-notice, .ant-modal-wrap .ant-modal-body, .ant-modal-confirm-content')].filter(n => n.offsetParent !== null).map(n => n.textContent.trim()).filter(Boolean),
  };

  // ---------------- 记住页面加载过哪些答题原图、每个 canvas 上画的是哪张 ----------------
  const seen = new Map();          // 网址 -> { t, promise }
  function noteImage(url) {
    if (typeof url !== 'string' || !IMG.test(url)) return;
    const c = seen.get(url);
    if (c) { c.t = Date.now(); return; }
    seen.set(url, { t: Date.now(), promise: null });
    if (seen.size > 30) seen.delete([...seen.entries()].sort((a, b) => a[1].t - b[1].t)[0][0]);
  }
  function loadImage(url) {
    if (!seen.has(url)) noteImage(url);
    const c = seen.get(url);
    if (!c.promise) c.promise = new Promise((yes, no) => {
      const im = new Image();
      im.crossOrigin = 'anonymous';
      im.onload = () => yes(im);
      im.onerror = () => { c.promise = null; no(new Error('原图加载失败')); };
      im.src = url;
    });
    return c.promise;
  }
  try { performance.setResourceTimingBufferSize(5000); } catch (e) { /* 老浏览器没有 */ }
  performance.getEntriesByType('resource').forEach(e => noteImage(e.name));
  try {
    const ob = new PerformanceObserver(list => list.getEntries().forEach(e => noteImage(e.name)));
    ob.observe({ type: 'resource', buffered: true });
    cleanup.push(() => ob.disconnect());
  } catch (e) { /* 老浏览器没有 */ }
  let typed = false, filling = false;      // 老师在这一份的打分框里自己打过字没有：提交了、换了一个学生的图，都清掉
  const drawnOn = new WeakMap(), proto = CanvasRenderingContext2D.prototype, orig = proto.drawImage;
  const hooked = function (src, ...rest) {
    try {
      const u = src && src.src;
      if (typeof u === 'string' && IMG.test(u)) {
        noteImage(u);
        if (this.canvas) {
          const was = drawnOn.get(this.canvas);
          if (was && was.split('?')[0] !== u.split('?')[0]) typed = false;      // 第一次看到这个画布（面板比图晚加载）不算换
          drawnOn.set(this.canvas, u);
        }
      }
    } catch (e) { /* 不影响页面 */ }
    return orig.call(this, src, ...rest);
  };
  proto.drawImage = hooked;
  cleanup.push(() => { if (proto.drawImage === hooked) proto.drawImage = orig; });

  // ---------------- 画面的指纹、找原图 ----------------
  // 必须按原尺寸读像素：缩小了再比，细笔画会失真，同一张图也对不上
  const read = c => { const x = c.getContext('2d'); return x ? x.getImageData(0, 0, c.width, c.height).data : null; };
  function sigOf(c) {
    if (!c || !c.width || !c.height) return '';
    const other = () => 'X:' + (drawnOn.get(c) || '') + '|' + page.progress();
    try {
      const d = read(c);
      if (!d) return other();
      let hash = 2166136261, opaque = 0;
      for (let i = 0; i < d.length; i += 20) { if (d[i + 3]) opaque++; hash = Math.imul(hash ^ ((d[i] + d[i + 1] + d[i + 2]) >> 4), 16777619) >>> 0; }
      return opaque ? `${c.width}x${c.height}:${hash.toString(36)}` : '';      // 全透明：还没画好
    } catch (e) { return other(); }
  }
  const pad = document.createElement('canvas');
  function diff(data, W, H, img) {
    pad.width = W;
    pad.height = H;
    const x = pad.getContext('2d', { willReadFrequently: true });
    x.clearRect(0, 0, W, H);
    orig.call(x, img, 0, 0, W, H);      // 页面也是把原图拉伸到整个 canvas
    const b = x.getImageData(0, 0, W, H).data;
    let s = 0, n = 0;
    for (let i = 0; i < b.length; i += 12) { s += Math.abs(b[i] - data[i]); n++; }
    return s / n;
  }
  // 记住原图的尺寸：找不到原图、只能用页面上压扁的画面时，按它拉回原来的比例
  const SIZE = 'yjPanel.xinjiaoyu.size';
  let size = null;
  try { size = JSON.parse(localStorage.getItem(SIZE) || 'null'); } catch (e) { size = null; }
  const pathOf = url => url.split('?')[0];
  const questionOf = url => (pathOf(url).match(/write_question_(\d+)/i) || [])[1] || '';
  function made(url, img) {
    if (img.naturalWidth && !(size && size.w === img.naturalWidth && size.h === img.naturalHeight)) { size = { w: img.naturalWidth, h: img.naturalHeight }; try { localStorage.setItem(SIZE, JSON.stringify(size)); } catch (e) { /* 记不住就算了 */ } }
    const path = pathOf(url), seg = path.split('/'), image = (seg[seg.length - 2] || '').replace(/_page$/, '');
    return { key: path, id: path, img, imageId: image, code: image, question: questionOf(url) };
  }
  async function original(canvas) {
    const urls = [...seen.keys()].sort((a, b) => seen.get(b).t - seen.get(a).t), hook = drawnOn.get(canvas);
    if (hook) { const i = urls.indexOf(hook); if (i >= 0) urls.splice(i, 1); urls.unshift(hook); }
    let data;
    try { data = read(canvas); } catch (e) { data = null; }
    if (!data) { const img = hook && await loadImage(hook).catch(() => null); return img ? made(hook, img) : null; }
    let best = null, second = Infinity;
    for (const url of urls.slice(0, 12)) {
      let img;
      try { img = await loadImage(url); } catch (e) { continue; }
      const d = diff(data, canvas.width, canvas.height, img);
      if (d < 4) return made(url, img);
      if (!best || d < best.d) { if (best) second = Math.min(second, best.d); best = { url, img, d }; } else second = Math.min(second, d);
    }
    return best && best.d < 15 && best.d < second * 0.5 ? made(best.url, best.img) : null;
  }
  function shot(src, w, hgt) {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = hgt;
    const x = c.getContext('2d');
    x.fillStyle = '#fff';
    x.fillRect(0, 0, w, hgt);
    x.imageSmoothingQuality = 'high';
    orig.call(x, src, 0, 0, w, hgt);
    return c.toDataURL('image/jpeg', 0.93);
  }

  return {
    rootId: 'aig-root', globalName: '__aiGrader',
    ready: () => (page.canvases().length ? '' : '没找到答题图。请确认在阅卷页面，并且是“单份”模式'),
    blocker: () => (page.autoSubmit() ? '打分栏里勾选了“自动提交”，填的分会不经确认就交上去：请先取消勾选' : ''),
    info() {
      const c = page.canvases()[0], url = c && drawnOn.get(c), newest = [...seen.entries()].sort((a, b) => b[1].t - a[1].t)[0];
      return { block: (url && questionOf(url)) || (S.paper && S.paper.question) || (newest && questionOf(newest[0])) || '', full: null };
    },
    paper() {
      const cs = page.canvases();
      if (cs.length > 1) return { error: '页面是“多份”模式，请切回“单份”再点「开始」' };
      if (!cs[0]) return null;
      const sig = sigOf(cs[0]);
      return sig ? { sig, canvas: cs[0] } : { loading: true };
    },
    async resolve(p) {
      const found = await original(p.canvas);
      if (found) return found;
      const cur = S.paper;      // 没有原图可比：刚填过分、进度也没变，就是图上多了红色的分数，还是这一份
      if (cur && !cur.img && cur.filledAt !== undefined && cur.filledAt === page.progress()) return cur;
      return { key: 'canvas:' + p.sig, id: 'canvas:' + p.sig, img: null, canvas: p.canvas, imageId: '', code: '', question: '', note: size && size.w === p.canvas.width ? '没找到原图，用的是页面上的图（已拉回原比例）' : '没找到原图，用的是页面上压扁的图' };
    },
    images: p => [p.img ? shot(p.img, p.img.naturalWidth, p.img.naturalHeight) : shot(p.canvas, p.canvas.width, size && size.w === p.canvas.width ? size.h : p.canvas.height)],
    doubt: p => (p.img ? '' : '这份没找到原图'),
    // 页面上现在显示的这一份（老师提交的那一刻要知道是谁的）
    current() {
      const p = S.paper, c = page.canvases()[0];
      if (!p || !c) return null;
      if (sigOf(c) === p.sig || pathOf(drawnOn.get(c) || '') === p.key) return p;
      try { if (p.img && diff(read(c), c.width, c.height, p.img) < 15) return p; } catch (e) { /* 读不了就当不是 */ }
      return null;
    },
    score: () => ((page.input() || {}).value || '').trim(),
    pre: () => (typed ? ((page.input() || {}).value || '').trim() : ''),      // 打分框会留着上一份的分：老师自己打的才算
    fill(v) {
      const inp = page.input();
      if (!inp) throw new Error('找不到打分框');
      filling = true;
      try { setValue(inp, v); } finally { filling = false; }
      typed = false;
      if (inp.value.trim() !== String(v)) throw new Error(`分数没能填进打分框（填 ${v}，显示 ${inp.value || '空'}）`);
      if (S.paper && !S.paper.img) S.paper.filledAt = page.progress();
    },
    async submit() {
      const b = page.submit(), inp = page.input();
      if (!b || b.disabled) return '找不到可以点的“提交分数”按钮';
      if (inp) inp.blur();
      await sleep(150);
      b.click();
      return '';
    },
    progress: page.progress,
    toasts: page.toasts,
    watch(done) {
      const click = e => { const b = e.target instanceof Element ? e.target.closest('button') : null; if (b && b.textContent.replace(/\s/g, '') === '提交分数') { done(); typed = false; } };
      const key = e => {      // “键盘打分”时光标不在打分框里按回车也能提交
        if (e.key !== 'Enter') return;
        const t = e.target;
        if (t instanceof Element && (t.closest('#aig-root') || (t !== page.input() && t.matches('input, textarea, [contenteditable="true"]')))) return;
        done();
        typed = false;
      };
      const input = e => { if (!filling && e.target === page.input()) typed = true; };
      document.addEventListener('click', click, true);
      document.addEventListener('keydown', key, true);
      document.addEventListener('input', input, true);
      return () => { document.removeEventListener('click', click, true); document.removeEventListener('keydown', key, true); document.removeEventListener('input', input, true); };
    },
  };
});
