/*
 * AI 阅卷助手 —— 阅卷网页上的面板（四个网站共用：界面、流程、和软件通话）
 *
 * 怎么从网页上取答题图、填分、提交，每个网站不一样，写在同一个文件夹的 <网站>.js 里（下面叫“适配器”，用 A 表示）。
 * 题目、答案、怎么批都在软件里：面板只把答题图的地址交给软件，软件批好了，把分数和理由还给面板。
 *
 * 半自动：AI 批好就把分填进打分框，老师看过自己提交；全自动：填好以后过一会儿自动提交，拿不准的停下来等老师。
 * 每一步动手之前都先核对“页面上还是不是这一份”，对不上就不填、不交。
 */
(() => {
  'use strict';
  const SITE = window.__yjSite;
  const NEXT_MS = 20000;          // 提交以后最多等多久切到下一份
  const FEW = 5;                  // 看过不到这么多份，切全自动时提醒一次
  const WAIT = 5;                 // 问软件“批好没有”，一次最多等几秒（等的时候看一眼老师是不是已经翻到下一份了）
  const OLD = 3;                  // 这道题隔了这么多天没用：先问一句是不是同一场考试（题块的名字每场考试都一样）
  const RETRY = { rounds: 3, secs: 20 };      // 全自动遇到网络、接口的小毛病，等一会儿自动再试
  const STALE = '软件更新过了，网页上的面板还是旧的：请按 F5 刷新这个网页';

  window.__yjPanel = make => {
    if (window.__yjGrader) { try { window.__yjGrader.destroy(); } catch (e) { console.warn(e); } }      // 重复加载：先卸掉旧的
    const cleanup = [], TAG = '[AI 阅卷助手]';

    // ======================= 小工具 =======================
    // 等待用 Worker 计时：阅卷页面在后台时，浏览器会把页面里的 setTimeout 拖慢（久了一分钟才跑一次），Worker 不受影响
    const sleep = (() => {
      const plain = ms => new Promise(r => setTimeout(r, ms));
      let w;
      try { w = new Worker(URL.createObjectURL(new Blob(['onmessage=e=>setTimeout(()=>postMessage(e.data.id),e.data.ms)'], { type: 'text/javascript' }))); } catch (e) { return plain; }
      const waiting = new Map();
      let seq = 0, broken = false;
      const flush = () => { broken = true; waiting.forEach(r => r()); waiting.clear(); };
      w.onmessage = e => { const r = waiting.get(e.data); waiting.delete(e.data); if (r) r(); };
      w.onerror = flush;
      cleanup.push(() => { w.terminate(); flush(); });
      return ms => (broken ? plain(ms) : new Promise(r => { const id = ++seq; waiting.set(id, r); w.postMessage({ id, ms }); }));
    })();
    const visible = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
    const fmt = v => (v == null ? '—' : String(+(+v).toFixed(2)));
    async function waitFor(cond, ms = 8000, step = 150) {
      const t0 = Date.now();
      while (Date.now() - t0 < ms) { const v = cond(); if (v) return v; await sleep(step); }
      return null;
    }
    // 往输入框里写一个值，让页面的框架（Vue、React）知道
    function setValue(inp, v, win = window) {
      inp.focus();
      Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, 'value').set.call(inp, String(v));
      inp.dispatchEvent(new win.Event('input', { bubbles: true }));
      inp.dispatchEvent(new win.Event('change', { bubbles: true }));
    }
    const NS = 'http://www.w3.org/2000/svg';
    function h(tag, props, ...kids) {
      const e = document.createElement(tag);
      for (const [k, v] of Object.entries(props || {})) {
        if (v == null || v === false) continue;
        if (k === 'text') e.textContent = v;
        else if (k === 'on') for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
        else if (k === 'style') Object.assign(e.style, v);
        else e.setAttribute(k === 'cls' ? 'class' : k, v === true ? '' : v);
      }
      for (const c of kids.flat(3)) if (c != null && c !== false && c !== '') e.append(c instanceof Node ? c : document.createTextNode(String(c)));
      return e;
    }
    const PATHS = { play: 'M7 4.5v15l12-7.5z', pause: 'M7 5h3.6v14H7zM13.4 5H17v14h-3.6z', check: 'M5 12.5l4.5 4.5L19 7.5', down: 'M6 9.5l6 6 6-6', min: 'M5 12h14', warn: 'M12 4 2.8 20h18.4zM12 10v4.4M12 17.2v.2', info: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5.4M12 7.6v.2',
      bad: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7.4v5.4M12 16.2v.2', x: 'M6 6l12 12M18 6 6 18', refresh: 'M19.4 12a7.4 7.4 0 1 1-2.2-5.2M19.5 3.6v4.2h-4.2', pen: 'M4.5 19.5l1-4.2L16.4 4.4l3.2 3.2L8.7 18.5z' };
    function ic(name, fill) {
      const s = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path');
      s.setAttribute('viewBox', '0 0 24 24');
      s.setAttribute('class', 'ic');
      p.setAttribute('d', PATHS[name]);
      for (const [k, v] of Object.entries(fill ? { fill: 'currentColor' } : { fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })) p.setAttribute(k, v);
      s.append(p);
      return s;
    }

    // ======================= 和软件通话 =======================
    // 只有实验的阅卷区是跨域 iframe，浏览器不让它访问本机：请求交给浏览器扩展代为转发（window.__yjBridge 就是扩展装进来的标记）
    const bridge = window.__yjBridge || null, PROXY = 'http://127.0.0.1:' + SITE.port;
    let seq = 0;
    function ask(path, init = {}, ms = 45000) {
      const ctrl = new AbortController();
      let timer = null;
      const late = new Promise((_, no) => { timer = setTimeout(() => { ctrl.abort(); no(new Error('等了很久软件没有回应')); }, ms); });
      const go = !bridge ? fetch(PROXY + path, { ...init, cache: 'no-store', signal: ctrl.signal }) : new Promise((yes, no) => {
        const id = 'b' + (++seq) + '-' + Math.random().toString(36).slice(2, 8);
        const end = fn => { window.removeEventListener('message', on); fn(); };
        const on = ev => {
          const m = ev.data;
          if (ev.source !== window || !m || m.yj !== 'fetch-result' || m.id !== id) return;
          if (m.error) end(() => no(new TypeError(m.error)));
          else end(() => yes({ ok: m.status >= 200 && m.status < 300, status: m.status, json: async () => JSON.parse(m.body) }));
        };
        ctrl.signal.addEventListener('abort', () => { window.postMessage({ yj: 'fetch-cancel', id }, '*'); end(() => no(new Error('已取消'))); });
        window.addEventListener('message', on);
        window.postMessage({ yj: 'fetch', id, path, method: init.method || 'GET', headers: init.headers || {}, body: init.body === undefined ? null : String(init.body) }, '*');
      });
      go.catch(() => { /* 超时以后才失败的，没人等了 */ });
      return Promise.race([go, late]).finally(() => clearTimeout(timer));
    }
    async function rpc(op, body = {}, ms) {
      let r;
      try { r = await ask('/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, ...body }) }, ms); } catch (e) { online(false); throw Object.assign(new Error('连不上软件'), { local: true }); }
      online(true);
      if (!r.ok) throw new Error('软件那边出错了（' + r.status + '）');
      return r.json();
    }
    // 断一下不要紧的（记日志、记提交的分数）：多试几次
    async function rpcSure(op, body) {
      for (let n = 0; ; n++) {
        try { return await rpc(op, body); } catch (e) { if (n >= 4) { console.warn(TAG, op, e.message); return null; } await sleep(1500 * (n + 1)); }
      }
    }

    // ======================= 状态 =======================
    const S = { running: false, starting: false, gen: 0, mode: 'semi', q: null, choices: [], ai: true, info: { block: '', full: null }, paper: null, status: new Map(), submittedAt: new Map(), final: new Map(), done: 0, limit: 0, stale: false, online: null, busy: '', shown: null, sure: new Set() };
    const tools = { h, ic, sleep, waitFor, visible, setValue, rpc, rpcSure, SITE, cleanup, TAG, S, fmt, pause: t => pause(t), say: (t, k) => say(t, k), beep: () => beep(), refresh: () => refresh(), extra: n => extra(n), unlock: () => sound(), paint: () => paint() };
    const A = make(tools);

    let on = true;      // 面板还在（没被卸掉）
    function online(ok) { if (S.online !== ok) { S.online = ok; paint(); } }
    async function ping() {
      try {
        const r = await ask('/ping', {}, 8000), d = r.ok ? await r.json() : null;
        online(!!d);
        if (d && d.ver && d.ver !== SITE.ver && !S.stale) { S.stale = true; paint(); }
        return !!d;
      } catch (e) { online(false); return false; }
    }
    // 页面上是哪道题：告诉软件，问它该用哪道题批。顺便让软件知道网页开着
    let asking = null;
    function refresh() {
      if (!asking) asking = (async () => {
        try {
          const info = A.info() || { block: '', full: null };
          const d = await rpc('page', info, 9000);
          if (!d || !d.ok) return false;
          const old = S.q && S.q.id;
          Object.assign(S, { info, q: d.q, choices: d.choices || [], ai: d.ai });
          if (S.running && old && (!d.q || d.q.id !== old)) pause('页面上的题目换了，已经停下。看一下上面选的是不是这道题，再点「开始」');
          paint();
          return true;
        } catch (e) { return false; } finally { asking = null; }
      })();
      return asking;
    }

    // ======================= 流程 =======================
    function pause(text, kind) {
      const was = S.running;
      S.running = false;
      S.gen++;
      if (was && S.paper && S.status.get(S.paper.key) === 'grading' && S.q) rpc('cancel', { qid: S.q.id, paper: S.paper.id }).catch(() => {});
      if (text !== undefined) say(text, kind || (text ? 'warn' : ''));
      paint();
    }
    async function start() {
      if (S.running || S.starting) return;
      S.starting = true;
      paint();
      try { await begin(); } finally { S.starting = false; paint(); }
    }
    async function begin() {
      if (S.busy) return say('正在' + S.busy + '，等它做完再开始', 'warn');
      say('');
      if (S.stale) return say(STALE, 'bad');
      const bad = A.ready() || A.blocker();
      if (bad) return say(bad, 'warn');
      if (!(await refresh())) return say('连不上软件：请打开「AI 阅卷助手」，在「改卷」页点「启动」', 'bad');
      if (!(await ping()) || S.stale) return say(S.stale ? STALE : '连不上软件', 'bad');
      if (!S.ai) return say('软件里还没填好 AI 接口：请到「设置」页填好', 'bad');
      if (!S.q) { openList(true); return say(S.choices.length ? '先在上面选一下：这道题用软件里的哪一道' : '软件里还没有题目：请先在「改卷」页放好题目和答案', 'warn'); }
      if (S.q.why) return say('这道题还不能批：' + S.q.why + '。请回软件的「改卷」页看一下', 'warn');
      if (S.q.idle >= OLD && !S.sure.has(S.q.id)) {
        const v = await ask2(S.q.last ? `“${S.q.label}”上次用是 ${S.q.last}` : `“${S.q.label}”是 ${S.q.made} 放进来的`, `现在网页上改的，是${S.q.exam ? '「' + S.q.exam + '」' : '那一场'}的这道题吗？题号每场考试都一样，用错了就是拿上一场的答案批这一场。`, ['no', '换一道题'], ['yes', '就是这道题']);
        if (v !== 'yes') { if (v) openList(true); return; }
        S.sure.add(S.q.id);
      }
      if (S.mode === 'auto' && !S.q.auto_ok && S.q.counts.graded < FEW) {
        const v = await remind();
        if (!v) return;
        if (v === 'semi') setMode('semi');
        else { S.q.auto_ok = true; rpc('auto', { qid: S.q.id }).catch(() => {}); }
      }
      try { const d = await rpc('use', { qid: S.q.id, block: S.info.block, full: S.info.full }); if (!d.ok) return say(d.error, 'bad'); S.q = d.q || S.q; } catch (e) { return say('连不上软件', 'bad'); }
      if (S.paper && S.status.get(S.paper.key) === 'grading') S.status.delete(S.paper.key);      // 刚才暂停的那次还没收尾：这一份重新来
      S.limit = S.mode === 'auto' ? Math.max(0, Math.floor(Number(ui.limit.value) || 0)) : 0;
      S.done = 0;
      S.running = true;
      const gen = ++S.gen;
      if (S.shown && S.shown.kind !== 'entry') S.shown = null;
      paint();
      loop(gen).catch(e => { console.error(TAG, e); if (S.gen === gen) pause('面板出错了：' + e.message, 'bad'); });
    }

    // 等答题图加载好并且稳定，确定当前是哪一份
    async function stable(alive) {
      let sig = null, since = 0, missing = 0;
      while (alive()) {
        const hold = A.hold ? A.hold() : '';
        if (hold) { state(hold); sig = null; await sleep(600); continue; }
        const p = await A.paper();
        if (!p) {
          missing = missing || Date.now();
          if (Date.now() - missing > NEXT_MS) { pause('页面上没有答题图了，可能已经改完了', 'info'); return null; }
          await sleep(400);
          continue;
        }
        missing = 0;
        if (p.error) { pause(p.error); return null; }
        if (p.loading) { await sleep(300); continue; }
        if (p.sig !== sig) { sig = p.sig; since = Date.now(); await sleep(300); continue; }
        if (Date.now() - since < 500) { await sleep(200); continue; }
        if (S.paper && S.paper.sig === sig) return S.paper;
        const r = A.resolve ? await A.resolve(p) : p;
        if (!alive()) return null;
        if (S.paper && S.paper.key === r.key) { S.paper.sig = sig; return S.paper; }      // 画面变了（比如图上多了红色的分数），但还是这一份
        r.sig = sig;
        r.was = A.score();
        r.pre = A.pre ? A.pre() : r.was;      // 刚出现时打分框里就有分：是回评，或者老师先填了
        S.paper = r;
        return r;
      }
      return null;
    }
    // 页面上还是不是这一份
    async function still(paper) {
      const p = await A.paper();
      if (!p || p.loading || p.error) return false;
      if (p.sig === paper.sig) return true;
      const r = A.resolve ? await A.resolve(p) : p;
      if (!r || r.key !== paper.key) return false;
      paper.sig = p.sig;
      return true;
    }
    // 等画面变：true 变了，false 超时，null 已经停下
    async function changed(paper, ms, alive) {
      const t0 = Date.now();
      while (alive()) {
        const p = await A.paper();
        if (p && !p.loading && !p.error && p.sig !== paper.sig) return true;
        if (Date.now() - t0 > ms) return false;
        await sleep(400);
      }
      return null;
    }
    async function loop(gen) {
      const alive = () => S.running && S.gen === gen;
      while (alive()) {
        const paper = await stable(alive);
        if (!paper) break;
        if (S.stale) { beep(); pause(STALE, 'bad'); break; }      // 手上这份改完、还没开始下一份时才停：不会改到一半被打断
        const st = S.status.get(paper.key);
        if (S.limit && S.done >= S.limit && st !== 'submitted') { pause(`已经自动提交了 ${S.done} 份，到了你设的份数，停下了`, 'info'); beep(); break; }      // 页面已经切到下一份了，说明那一份真的交上去了
        if (!st) { await grade(paper, alive); continue; }
        ahead();
        if (st === 'submitted') {
          if (Date.now() - (S.submittedAt.get(paper.key) || 0) > 30000) { S.status.set(paper.key, 'skipped'); continue; }      // 老师自己翻回了这份：不管它
          state('已提交，等下一份');
          const ok = await changed(paper, NEXT_MS, alive);
          if (ok === false) pause('提交后没有切到下一份' + toasts() + '。看一下页面');
          continue;
        }
        if (st === 'filled' && S.mode === 'auto' && S.shown && S.shown.paper === paper && S.shown.entry) { await autoSubmit(paper, S.shown.entry.score, alive); continue; }      // 半自动填好、还没交的，换成全自动再开始
        state(st === 'filled' ? '填好了，等你提交' : st === 'review' ? '等你看这一份' : '这一份请你处理');
        await changed(paper, Infinity, alive);
        if (alive()) state('');
      }
    }
    const toasts = () => { const t = A.toasts ? A.toasts().join('；') : ''; return t ? '（页面提示：' + t.slice(0, 80) + '）' : ''; };
    function ahead() {
      if (!A.upcoming || !S.q) return;
      const list = A.upcoming().filter(x => !S.status.has('ahead:' + x.key));
      if (!list.length) return;
      list.forEach(x => S.status.set('ahead:' + x.key, 1));
      rpc('ahead', { qid: S.q.id, papers: list.map(x => x.images) }).catch(() => {});
    }

    async function grade(paper, alive) {
      const auto = S.mode === 'auto', q = S.q, gen = S.gen;
      const drop = () => { if (S.gen !== gen && S.running) return; S.status.delete(paper.key); if (S.shown && S.shown.kind === 'work') { S.shown = null; paint(); } };      // 暂停以后又开始了：是新一轮的事，旧的这轮不插手
      const skip = (text, mark = 'skipped') => { S.status.set(paper.key, mark); say(text, 'warn'); };
      const was = A.graded ? A.graded() : '';      // 已经改过的（回评）
      if (was) {
        S.status.set(paper.key, 'skipped');
        if (!auto) return skip(was + '，AI 不重新批。' + (A.nextTip || '处理好以后会接着批下一份'));
        if (!A.skip) return pause(was + '，全自动不动它，停下了。处理好这一份再点「开始」');
        state('这一份已经改过，跳到下一份');
        const why = A.skip();
        if (why || (await changed(paper, 8000, alive)) === false) pause(was + '，' + (why || '点了下一页，没有切过去（可能已经是最后一份）'));
        return;
      }
      const odd = A.odd ? A.odd() : '';
      if (odd) { skip(odd + '，请你自己判。提交以后会接着批下一份', 'review'); beep(); return; }
      S.status.set(paper.key, 'grading');
      paper.progress = A.progress();
      say('');
      state('AI 正在批');
      let old;
      try { old = await rpc('look', { qid: q.id, paper: paper.id }); } catch (e) { if (!alive()) return drop(); S.status.delete(paper.key); return pause('连不上软件：它是不是关掉了？打开以后再点「开始」', 'bad'); }
      if (!alive()) return drop();
      if (old.final != null) {
        S.status.set(paper.key, 'skipped');
        show(paper, old.entry, 'old', old.final);
        const t = `这一份已经交过 ${fmt(old.final)} 分了（回评）`;
        return auto ? pause(t + '，全自动不动它，停下了。处理好再点「开始」') : skip(t + '，AI 不重新批。提交以后会接着批下一份');
      }
      const own = old.ai != null && paper.pre !== '' && Number(paper.pre) === Number(old.ai);      // AI 填好、还没交的（中途停过）
      if (paper.pre !== '' && !own) {
        S.status.set(paper.key, 'skipped');
        if (old.known) show(paper, old.entry, 'old');
        const t = `打分框里已经有 ${paper.pre} 分（不是 AI 填的），AI 不覆盖`;
        return auto ? pause(t + '，停下了。处理好这一份再点「开始」') : skip(t + '。提交以后会接着批下一份');
      }
      if (own) {
        if (old.entry.review) { show(paper, old.entry, 'review'); return S.status.set(paper.key, 'review'); }
        S.status.set(paper.key, 'filled');
        show(paper, old.entry, 'filled');
        if (auto) await autoSubmit(paper, old.ai, alive);
        return;
      }
      S.shown = { paper, kind: 'work', t0: Date.now(), note: '' };
      paint();
      const r = await askAI(paper, q, alive, auto);
      if (!alive()) return drop();
      if (r.state === 'moved') { S.status.set(paper.key, 'skipped'); if (S.shown && S.shown.paper === paper) { S.shown = null; paint(); } return void later(paper, q, auto); }
      if (r.state !== 'done') {
        S.status.delete(paper.key);
        S.shown = null;
        return pause(r.error + '。' + (r.kind === 'q' || r.kind === 'key' || r.kind === 'model' ? '改好以后点「开始」' : '点「开始」会重新批这一份'), 'bad');
      }
      const e = r.result;
      const note = t => save(paper, q, auto, t);
      if (!(await still(paper))) { S.status.set(paper.key, 'skipped'); note('批完时卷子已经换了，没有填分'); return; }
      const now = A.score();
      if (now !== '' && (now !== paper.was || A.pre && A.pre() !== '')) { S.status.set(paper.key, 'skipped'); show(paper, e, 'old'); note(`批完时打分框里已经有 ${now} 分，没有覆盖`); return skip(`打分框里已经有 ${now} 分，AI 的 ${fmt(e.score)} 分没有填进去`); }
      if (e.score == null || e.review) {
        S.status.set(paper.key, 'review');
        state('等你看这一份');
        show(paper, e, 'review');
        save(paper, q, auto, '');
        beep();
        return;
      }
      const block = A.blocker();
      if (block) { S.status.delete(paper.key); show(paper, e, 'old'); return pause(block + '。改好以后点「开始」'); }
      try { await A.fill(e.score); } catch (err) { S.status.set(paper.key, 'skipped'); show(paper, e, 'old'); note(err.message); return pause(err.message, 'bad'); }
      S.status.set(paper.key, 'filled');
      state('填好了，等你提交');
      show(paper, e, 'filled');
      save(paper, q, auto, paper.note || '');
      if (!auto) return;
      const doubt = A.doubt ? A.doubt(paper) : '';
      if (doubt) { beep(); return pause(`${doubt}，需要你确认。AI 给的 ${fmt(e.score)} 分已经填好，看过再提交，然后点「开始」`); }
      await autoSubmit(paper, e.score, alive);
    }
    async function askAI(paper, q, alive, auto) {
      let images;
      try { images = A.images ? await A.images(paper) : paper.images; } catch (e) { return { state: 'failed', kind: 'image', error: e.message }; }
      let send = true, again = false, lost = 0;
      for (let round = 0; ;) {
        let r;
        const going = rpc('grade', { qid: q.id, paper: paper.id, images: send ? images : [], wait: WAIT, again }, 70000);
        if (send) sleep(300).then(() => { if (alive()) ahead(); });      // 这一份先排上，再提前批后面的
        try { r = await going; lost = 0; } catch (e) {
          if (!alive()) return { state: 'stopped' };
          if (++lost > 3) return { state: 'failed', kind: 'local', error: '连不上软件：它是不是关掉了' };
          await sleep(2000);
          continue;
        }
        if (!alive()) return { state: 'stopped' };
        again = false;
        if (r.state === 'working') {
          send = false;
          if (S.shown && S.shown.kind === 'work' && S.shown.note !== r.note) { S.shown.note = r.note || ''; paint(); }
          if (!(await still(paper)) && (await gone(paper))) return { state: 'moved' };
          continue;
        }
        if (r.state === 'failed' && (r.kind === 'lost' || r.kind === 'stop') && lost++ < 3) { send = true; await sleep(300); continue; }
        if (r.state === 'failed' && auto && ['net', 'busy', 'timeout'].includes(r.kind) && round < RETRY.rounds) {
          round++;
          for (let t = RETRY.secs * round; t > 0 && alive(); t--) { if (S.shown && S.shown.kind === 'work') { S.shown.note = `${r.error.slice(0, 26)}，${t} 秒后再试（第 ${round} 次，最多 ${RETRY.rounds} 次）`; paint(); } await sleep(1000); }
          if (!alive()) return { state: 'stopped' };
          if (S.shown && S.shown.kind === 'work') { S.shown.note = ''; S.shown.t0 = Date.now(); paint(); }
          send = again = true;
          continue;
        }
        return r;
      }
    }
    // 页面上已经稳稳地是另一份了（不是正在切、图还没加载好）
    async function gone(paper) {
      const p = await A.paper();
      return !!(p && !p.loading && !p.error && p.sig !== paper.sig && !(await still(paper)));
    }
    // 老师手快，AI 还没批完就翻到下一份了：接着批下一份，这一份批好了记进日志（老师交的分也在里面）
    async function later(paper, q, auto) {
      for (let n = 0; n < 60 && on; n++) {
        let r;
        try { r = await rpc('grade', { qid: q.id, paper: paper.id, images: [], wait: 20 }, 70000); } catch (e) { await sleep(4000); continue; }
        if (r.state === 'working') continue;
        if (r.state === 'done') save(paper, q, auto, '批完时卷子已经换了，没有填分');
        return;
      }
    }
    function save(paper, q, auto, note) {
      return rpcSure('save', { qid: q.id, paper: paper.id, code: paper.code || '', imageId: paper.imageId || '', progress: paper.progress || A.progress(), mode: auto ? 'auto' : 'semi', note, final: S.final.get(paper.id), ver: SITE.ver })
        .then(r => { if (r && r.counts && S.q && S.q.id === q.id) { S.q.counts = r.counts; paint(); } });
    }
    // 全自动：分数已经填好，过一会儿再核对一遍，然后提交
    async function autoSubmit(paper, score, alive) {
      if (S.shown) { S.shown.kind = 'entry'; S.shown.state = 'soon'; }
      state('马上提交');
      await sleep(A.delay || 1500);
      const back = () => { if (S.shown && S.shown.paper === paper) { S.shown.state = 'filled'; paint(); } };
      if (!alive() || S.mode !== 'auto') return back();
      if (!(await still(paper))) return;
      if (A.score() === '' || Number(A.score()) !== Number(score)) { back(); S.status.set(paper.key, 'skipped'); return pause('打分框里的分数被改过，这一份没有自动提交。你提交以后点「开始」'); }
      const block = A.blocker();
      if (block) { back(); return pause(block + '。改好以后点「开始」'); }
      if (!alive()) return back();
      S.status.set(paper.key, 'submitted');
      S.submittedAt.set(paper.key, Date.now());
      const why = await A.submit();
      if (why) { S.status.set(paper.key, 'filled'); back(); return pause(why, 'bad'); }
      S.done++;
      if (S.shown && S.shown.paper === paper) { S.shown.state = 'sent'; paint(); }
    }
    // 老师（或者全自动）提交了：记下交的是多少分。停着的时候改分（回评）也记
    function onSubmit(v) {
      const cur = A.current();
      if (!cur || !S.q) return;
      const s = v !== undefined ? String(v) : A.score();
      if (s === '' || isNaN(Number(s))) return;
      const n = Number(s), q = S.q;
      S.final.set(cur.id, n);
      if (S.shown && S.shown.paper && S.shown.paper.id === cur.id && S.shown.kind === 'entry') { S.shown.final = n; S.shown.state = 'sent'; paint(); }
      rpcSure('final', { qid: q.id, paper: cur.id, score: n }).then(r => { if (r && r.counts && S.q && S.q.id === q.id) { S.q.counts = r.counts; paint(); } });
      console.log(TAG, '提交', n, '分');
    }

    // ======================= 界面 =======================
    const CSS = `
:host{all:initial}
*{box-sizing:border-box;margin:0}
.p{--pri:#2563EB;--pri2:#1D4ED8;--soft:#EEF3FF;--line:#E6E9EF;--line2:#D7DCE5;--t:#0F172A;--t2:#475569;--t3:#94A3B8;--g:#16A34A;--gs:#EAF7EE;--a:#D97706;--as:#FFF6E5;--r:#DC2626;--rs:#FDEEEE;--s2:#F8FAFC;--s3:#F1F4F8;
position:fixed;left:16px;top:72px;width:384px;min-width:320px;max-width:calc(100vw - 12px);max-height:calc(100vh - 16px);display:flex;flex-direction:column;z-index:2147483000;background:#fff;border:1px solid var(--line2);border-radius:18px;overflow:hidden;
box-shadow:0 24px 60px rgba(15,23,42,.2),0 4px 14px rgba(15,23,42,.1);font:13.5px/1.55 "Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif;color:var(--t);text-align:left;resize:both;-webkit-font-smoothing:antialiased;letter-spacing:normal;animation:in .22s cubic-bezier(.2,.8,.2,1)}
@keyframes in{from{opacity:0;transform:translateY(8px) scale(.985)}to{opacity:1;transform:none}}
.ic{width:1em;height:1em;display:block;flex:none}
button,input{font:inherit;color:inherit;letter-spacing:inherit}
button{cursor:pointer;border:0;background:none;padding:0}
button:focus-visible,input:focus-visible{outline:none;box-shadow:0 0 0 3px rgba(37,99,235,.22)}
.hd{flex:none;display:flex;align-items:center;gap:9px;height:48px;padding:0 8px 0 14px;cursor:move;user-select:none}
.hd .logo{width:24px;height:24px;flex:none}
.hd b{font-size:14.5px;font-weight:650}
.hd .st{flex:1;min-width:0;display:flex;align-items:center;gap:7px;color:var(--t2);font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hd .st span{overflow:hidden;text-overflow:ellipsis}
.dot{width:8px;height:8px;border-radius:50%;background:var(--t3);flex:none}
.dot.on{background:var(--g);animation:beat 1.8s ease-out infinite}.dot.bad{background:var(--r)}.dot.warn{background:var(--a)}
@keyframes beat{0%{box-shadow:0 0 0 0 rgba(22,163,74,.4)}70%,100%{box-shadow:0 0 0 7px rgba(22,163,74,0)}}
.ib{width:32px;height:32px;border-radius:9px;display:grid;place-items:center;color:var(--t2);font-size:15px;flex:none}
.ib:hover{background:var(--s3);color:var(--t)}
.ib .ic{transition:transform .2s}
.bd{flex:1;min-height:0;display:flex;flex-direction:column;gap:11px;padding:0 14px 14px;overflow:auto;overscroll-behavior:contain}
.bd>*{flex:none}
.bd::-webkit-scrollbar,.list::-webkit-scrollbar{width:9px}.bd::-webkit-scrollbar-thumb,.list::-webkit-scrollbar-thumb{background:rgba(100,116,139,.28);border-radius:9px;border:2.5px solid transparent;background-clip:content-box}
.qb{display:flex;align-items:center;gap:10px;width:100%;min-height:50px;padding:7px 13px;border-radius:13px;background:var(--s2);border:1px solid var(--line);text-align:left;transition:border-color .14s,background .14s}
.qb:hover,.qb.open{border-color:#C2CFE8;background:#fff}
.qb .g{flex:1;min-width:0}
.qb b{display:block;font-size:14.5px;font-weight:650;line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.qb small{display:block;color:var(--t2);font-size:12px;line-height:1.45;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.qb .ic{color:var(--t3);font-size:14px;transition:transform .18s}.qb.open .ic{transform:rotate(180deg)}
.qb.none{background:var(--as);border-color:#F6D9A8}.qb.none b,.qb.none small{color:#92400E}
.list{border:1px solid var(--line);border-radius:13px;padding:5px;max-height:236px;overflow:auto;background:#fff;box-shadow:0 8px 24px rgba(15,23,42,.08)}
.li{display:flex;align-items:center;gap:10px;width:100%;padding:8px 10px;border-radius:9px;text-align:left}
.li:hover:not(:disabled){background:var(--s3)}.li.on{background:var(--soft)}.li:disabled{cursor:default;opacity:.55}
.li .g{flex:1;min-width:0}.li b{display:block;font-weight:600;font-size:13.5px}.li small{display:block;color:var(--t2);font-size:12px;line-height:1.4}
.li .ic{color:var(--pri);font-size:15px}
.ln{padding:9px 10px;color:var(--t2);font-size:12.5px}
.ctl{display:flex;align-items:center;gap:10px}
.seg{position:relative;display:flex;flex:1;height:40px;padding:3px;border-radius:12px;background:var(--s3)}
.seg i{position:absolute;top:3px;bottom:3px;left:3px;width:calc(50% - 3px);border-radius:9.5px;background:#fff;box-shadow:0 1px 4px rgba(15,23,42,.14);transition:transform .2s cubic-bezier(.2,.8,.2,1)}
.seg.auto i{transform:translateX(100%)}
.seg button{position:relative;flex:1;font-weight:600;font-size:13.5px;color:var(--t2);border-radius:9px}
.seg button.on{color:var(--pri)}
.go{display:inline-flex;align-items:center;justify-content:center;gap:8px;height:40px;min-width:112px;padding:0 20px;border-radius:12px;background:var(--pri);color:#fff;font-weight:650;font-size:14.5px;box-shadow:0 2px 8px rgba(37,99,235,.28);transition:background .14s,transform .08s}
.go:hover{background:var(--pri2)}.go:active{transform:scale(.98)}.go .ic{font-size:15px}
.go.run{background:#fff;color:var(--t);border:1px solid var(--line2);box-shadow:none}.go.run:hover{background:var(--s2)}
.go:disabled{opacity:.5;cursor:default}
.lim{display:flex;align-items:center;gap:7px;color:var(--t2);font-size:12.5px;margin-top:-3px}
.lim input{width:58px;height:28px;text-align:center;border:1px solid var(--line2);border-radius:8px;background:#fff;font-weight:600}
.lim input::placeholder{font-weight:400;color:var(--t3)}
.al{display:flex;gap:10px;padding:11px 13px;border-radius:12px;font-size:13px;line-height:1.6;background:var(--as);color:#92400E;animation:in .18s}
.al .ic{font-size:17px;margin-top:2px}.al .g{flex:1;min-width:0;overflow-wrap:anywhere}
.al.bad{background:var(--rs);color:#991B1B}.al.info{background:var(--soft);color:#1E40AF}
.idle{display:flex;gap:12px;padding:2px 2px 0;color:var(--t2);font-size:13px;line-height:1.65}
.idle b{color:var(--t);font-weight:650}
.work{display:flex;align-items:center;gap:14px;padding:15px 16px;border-radius:14px;background:linear-gradient(100deg,#EFF4FF,#F8FAFF);border:1px solid #DCE7FE}
.ring{width:34px;height:34px;border-radius:50%;flex:none;background:conic-gradient(from 0deg,rgba(37,99,235,.08),var(--pri));-webkit-mask:radial-gradient(farthest-side,transparent calc(100% - 4px),#000 calc(100% - 3.5px));mask:radial-gradient(farthest-side,transparent calc(100% - 4px),#000 calc(100% - 3.5px));animation:spin .9s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
.work b{display:block;font-weight:650;font-size:14px}.work small{display:block;color:var(--t2);font-size:12.5px;line-height:1.5}
.gh{height:12px;border-radius:7px;background:linear-gradient(90deg,#F1F4F9 0%,#F9FBFD 50%,#F1F4F9 100%);background-size:200% 100%;animation:sh 1.3s infinite}
@keyframes sh{from{background-position:200% 0}to{background-position:-200% 0}}
.res{border:1px solid var(--line);border-radius:14px;overflow:hidden;animation:in .2s}
.top{position:relative;display:flex;align-items:flex-end;gap:12px;padding:13px 16px 12px;background:var(--s2)}
.sc{font-size:38px;font-weight:700;line-height:1;letter-spacing:-.02em;color:var(--pri);font-variant-numeric:tabular-nums}
.sc small{font-size:15px;font-weight:600;color:var(--t3);margin-left:4px;letter-spacing:0}
.top .g{flex:1;min-width:0;text-align:right}
.chip{display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 11px;border-radius:99px;font-size:12.5px;font-weight:600;background:var(--soft);color:var(--pri);white-space:nowrap}
.chip.ok{background:var(--gs);color:var(--g)}.chip.warn{background:var(--as);color:#B45309}.chip.off{background:var(--s3);color:#64748B}.chip .ic{font-size:13px}
.top small.pg{display:block;color:var(--t2);font-size:12px;margin-top:5px;font-variant-numeric:tabular-nums}
.bar{position:absolute;left:0;bottom:0;height:3px;background:var(--pri);border-radius:0 3px 3px 0;animation:fill linear forwards}
@keyframes fill{from{width:0}to{width:100%}}
.rw{padding:10px 16px;border-top:1px solid var(--line);display:flex;gap:12px}
.rw .g{flex:1;min-width:0;overflow-wrap:anywhere}
.rw .w{font-size:13px;color:var(--t);line-height:1.5;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.rw .w b{font-weight:650;margin-right:5px}
.rw .y{font-size:12.5px;color:var(--t2);line-height:1.55;margin-top:1px}
.rw .n{font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:14px}.rw .n small{font-weight:500;color:var(--t3);font-size:12px}
.rw.full .n{color:var(--g)}.rw.part .n{color:#B45309}.rw.zero .n{color:var(--t3)}.rw.un .n{color:var(--a)}
.rd{display:inline-block;font:600 14px/1.5 "Cambria Math","Segoe UI","Microsoft YaHei UI",sans-serif;padding:1px 9px;border-radius:8px;background:var(--s3);overflow-wrap:anywhere}
.rw.full .rd{background:var(--gs);color:#166534}.rw.zero .rd{background:var(--rs);color:#991B1B}.rw.un .rd{background:var(--as);color:#92400E}
.nt{padding:9px 16px;border-top:1px solid var(--line);font-size:12.5px;color:var(--t2);line-height:1.6}
.nt.y{background:#FFFBF2;color:#92400E}
.fd{border-top:1px solid var(--line)}
.fd>button{display:flex;align-items:center;gap:8px;width:100%;padding:9px 16px;color:var(--t2);font-size:12.5px;font-weight:600;text-align:left}
.fd>button:hover{background:var(--s2);color:var(--t)}.fd>button .ic{font-size:12px;transition:transform .18s}.fd.open>button .ic{transform:rotate(180deg)}
.fd div{display:none;padding:0 16px 12px;font-size:13px;line-height:1.75;color:var(--t);white-space:pre-wrap;overflow-wrap:anywhere;user-select:text}
.fd.open div{display:block}
.rv{display:flex;align-items:center;gap:12px;padding:11px 16px;border-top:1px solid #F6D9A8;background:var(--as);color:#92400E;font-size:13px;line-height:1.6}
.rv .g{flex:1;min-width:0;overflow-wrap:anywhere}
.mini{height:32px;padding:0 13px;border-radius:9px;border:1px solid var(--line2);background:#fff;font-weight:600;font-size:13px;color:var(--t);white-space:nowrap;flex:none}
.mini:hover{border-color:#BFC9DA;background:var(--s2)}.mini.pri{background:var(--pri);border-color:var(--pri);color:#fff}.mini.pri:hover{background:var(--pri2)}
.rv .mini{border-color:#EBC88A;color:#92400E}.rv .mini:hover{background:#FFFBF2}
.mini:disabled{opacity:.5;cursor:default}
.ft{display:flex;align-items:center;gap:8px;color:var(--t2);font-size:12.5px;font-variant-numeric:tabular-nums;padding:0 2px}
.ft b{font-weight:650;color:var(--t)}
.tip{font-size:12.5px;line-height:1.6;color:#1E40AF;background:var(--soft);border-radius:11px;padding:8px 12px}
.ask{position:absolute;inset:0;background:rgba(15,23,42,.34);display:grid;place-items:center;padding:16px;z-index:3;animation:fade .16s}
@keyframes fade{from{opacity:0}to{opacity:1}}
.ask>div{background:#fff;border-radius:16px;padding:18px;box-shadow:0 18px 44px rgba(15,23,42,.28);max-width:340px}
.ask h4{font-size:15.5px;font-weight:650;line-height:1.45}.ask p{color:var(--t2);margin:7px 0 15px;font-size:13px;line-height:1.7}
.ask .bt{display:flex;gap:9px;flex-wrap:wrap}.ask .bt button{flex:1;height:38px}
.p.small{width:auto!important;height:auto!important;min-width:0;resize:none;border-radius:99px}
.p.small .bd{display:none}.p.small .hd{padding-right:7px;height:46px}.p.small .hd .st{max-width:230px}.p.small .hd b{display:none}
.x{border:1px solid #E3DAF4;background:#F8F5FD;border-radius:13px;padding:11px 13px;display:flex;align-items:center;gap:10px;color:#5B2FA0;font-size:13px;line-height:1.55}
.x .g{flex:1;min-width:0}.x .mini.pri{background:#7A3FC0;border-color:#7A3FC0}`;
    const LOGO = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-32 -32 1088 1088"><defs><path id="p" d="M610 512L780.1 455.6A274 274 0 0 1 780.1 568.4Z" fill="#FFA33A" stroke="#FFA33A" stroke-width="36" stroke-linejoin="round"/></defs><path d="M1024 512C1024 759.7 1029.8 885.7 957.7 957.7C885.7 1029.8 759.7 1024 512 1024C264.3 1024 138.3 1029.8 66.3 957.7C-5.8 885.7 0 759.7 0 512C0 264.3 -5.8 138.3 66.3 66.3C138.3 -5.8 264.3 0 512 0C759.7 0 885.7 -5.8 957.7 66.3C1029.8 138.3 1024 264.3 1024 512Z" fill="#3F9C78"/><circle cx="512" cy="512" r="378" fill="#FF8A1E"/><circle cx="512" cy="512" r="338" fill="#FFF1DA"/>'
      + [18, 54, 90, 126, 162, 198, 234, 270, 306, 342].map(a => `<use href="#p" transform="rotate(${a} 512 512)"/>`).join('') + '</svg>');
    const root = document.createElement('div'), sh = root.attachShadow({ mode: 'open' });
    root.id = A.rootId;
    const sheet = document.createElement('style');
    sheet.textContent = CSS;
    try { const s = new CSSStyleSheet(); s.replaceSync(CSS); sh.adoptedStyleSheets = [s]; } catch (e) { sh.append(sheet); }
    const ui = { dot: h('i', { cls: 'dot' }), st: h('span'), fold: h('button', { cls: 'ib fold', title: '收起 / 展开', type: 'button' }, ic('min')), q: h('button', { cls: 'qb', type: 'button' }), list: h('div', { cls: 'list' }), semi: h('button', { type: 'button', text: '半自动', title: 'AI 把分填好，你看过自己提交' }),
      auto: h('button', { type: 'button', text: '全自动', title: 'AI 填好就提交，拿不准的停下来等你' }), go: h('button', { cls: 'go', type: 'button' }), limit: h('input', { inputmode: 'numeric', placeholder: '不限', maxlength: '4' }), say: h('div'), stage: h('div'), ft: h('div', { cls: 'ft' }), extra: h('div') };
    ui.seg = h('div', { cls: 'seg' }, h('i'), ui.semi, ui.auto);
    ui.lim = h('label', { cls: 'lim' }, '自动提交', ui.limit, '份以后停下来让我看');
    ui.body = h('div', { cls: 'bd' }, ui.q, ui.list, h('div', { cls: 'ctl' }, ui.seg, ui.go), ui.lim, ui.extra, ui.say, ui.stage, ui.ft);
    ui.head = h('div', { cls: 'hd' }, h('img', { cls: 'logo', src: LOGO, alt: '', draggable: 'false' }), h('b', { text: 'AI 阅卷' }), h('div', { cls: 'st' }, ui.dot, ui.st), ui.fold);
    const card = h('div', { cls: 'p' }, ui.head, ui.body);
    sh.append(card);
    for (const ev of ['keydown', 'keyup', 'keypress', 'wheel']) root.addEventListener(ev, e => e.stopPropagation());      // 在面板里打字，别触发网页的快捷键
    (document.body || document.documentElement).append(root);
    cleanup.push(() => root.remove());

    let msg = { text: '', kind: '' }, line = '', small = false, listOpen = false, extraNode = null, folds = { text: false };
    function say(text, kind = 'warn') { msg = { text: text || '', kind }; paint(); }
    function state(t) { if (line !== t) { line = t; paint(); } }
    function show(paper, entry, st, final) { S.shown = { kind: 'entry', paper, entry, state: st, final, progress: A.progress() }; if (st !== 'old') msg = { text: '', kind: '' }; folds = { text: false }; paint(); }
    function extra(n) { if (extraNode === n) return; extraNode = n; ui.extra.replaceChildren(...(n ? [n] : [])); ui.extra.style.display = n ? '' : 'none'; }
    const last = new WeakMap();
    const when = (node, v, fn) => { const k = JSON.stringify(v); if (last.get(node) !== k) { last.set(node, k); fn(node); } };
    function setMode(m) {
      if (S.mode === m) return;
      S.mode = m;
      if (S.running && m === 'auto') pause('换成全自动了：点「开始」，AI 批好就会自动提交', 'info');      // 不能一点这个钮，手上填好的那份就交出去
      paint();
    }

    function paint() {
      if (!root.isConnected) return;
      const q = S.q, run = S.running;
      const dot = S.online === false ? 'bad' : S.stale ? 'warn' : run ? 'on' : '';
      const st = S.online === false ? '没连上软件' : S.stale ? '请刷新网页' : S.busy ? '正在' + S.busy : run ? line || '正在批' : '';
      when(ui.dot, dot, n => { n.className = 'dot ' + dot; });
      const brief = small ? [q ? q.label : '', S.shown && S.shown.kind === 'entry' && S.shown.entry && S.shown.entry.score != null ? fmt(S.shown.entry.score) + ' 分' : '', st || (run ? '' : '停着')].filter(Boolean).join(' · ') : st;
      when(ui.st, brief, n => { n.textContent = brief; });
      card.classList.toggle('small', small);
      when(ui.fold, small, n => n.replaceChildren(ic(small ? 'down' : 'min')));
      when(ui.q, [q && [q.id, q.label, q.exam, q.full, q.why, q.kindName, q.rules], S.choices.length, listOpen, S.info.block, S.online], n => {
        n.className = 'qb' + (q && !q.why ? '' : ' none') + (listOpen ? ' open' : '');
        n.replaceChildren(h('span', { cls: 'g' }, h('b', { text: q ? q.label + (q.full ? '　' + fmt(q.full) + ' 分' : '') : S.online === false ? '没连上软件' : S.choices.length ? '这道题用软件里的哪一道？' : '软件里还没有题目' }),
          h('small', { text: q ? q.why || [q.exam, q.kindName, q.rules ? '补充了 ' + q.rules + ' 条规则' : ''].filter(Boolean).join(' · ') : S.online === false ? '打开「AI 阅卷助手」，在「改卷」页点「启动」' : S.choices.length ? (S.info.block ? '网页上是“' + S.info.block + '”，' : '') + '点这里选一下，下次就记住了' : '请先在软件的「改卷」页放好题目和答案' })), ic('down'));
      });
      when(ui.list, [listOpen, S.choices, q && q.id], n => {
        n.style.display = listOpen ? '' : 'none';
        n.replaceChildren(...(listOpen ? [...S.choices.map(c => h('button', { cls: 'li' + (q && q.id === c.id ? ' on' : ''), type: 'button', disabled: !!c.why, on: { click: () => choose(c) } }, h('span', { cls: 'g' }, h('b', { text: c.label + (c.full ? '　' + fmt(c.full) + ' 分' : '') }), h('small', { text: c.why || [c.exam, c.last ? '上次用 ' + c.last : '还没用过'].filter(Boolean).join(' · ') })), q && q.id === c.id ? ic('check') : null)),
          h('div', { cls: 'ln', text: S.choices.length ? '要批别的题，先在软件的「改卷」页里放好' : '软件里还没有题目' })] : []));
      });
      when(ui.seg, S.mode, n => { n.className = 'seg ' + S.mode; ui.semi.className = S.mode === 'semi' ? 'on' : ''; ui.auto.className = S.mode === 'auto' ? 'on' : ''; });
      when(ui.go, [run, !!S.busy, S.starting], n => { n.className = 'go' + (run ? ' run' : ''); n.disabled = !!S.busy || S.starting; n.replaceChildren(ic(run ? 'pause' : 'play', true), run ? '暂停' : '开始'); });
      ui.lim.style.display = S.mode === 'auto' ? '' : 'none';
      ui.limit.disabled = run;
      const m = S.stale && !msg.text ? { text: STALE, kind: 'bad' } : msg;
      when(ui.say, m, n => { n.style.display = m.text ? '' : 'none'; n.className = 'al ' + m.kind; n.replaceChildren(ic({ bad: 'bad', info: 'info' }[m.kind] || 'warn'), h('span', { cls: 'g', text: m.text })); });
      paintStage();
      const c = q && q.counts;
      when(ui.ft, [c, q && q.id], n => {
        n.style.display = c && c.graded ? '' : 'none';
        n.replaceChildren(...(c ? [h('span', {}, '这道题已改 ', h('b', { text: String(c.graded) }), ' 份'), c.changed ? h('span', {}, '· 你改过 ', h('b', { text: String(c.changed) }), ' 份的分') : null].filter(Boolean) : []));
      });
    }
    function paintStage() {
      const x = S.shown;
      when(ui.stage, x ? [x.kind, x.state, x.paper && x.paper.key, x.entry, x.final, x.note, x.t0, folds, S.mode, tipOn()] : ['none', S.mode, S.running, S.q && S.q.id, tipOn()], n => {
        n.style.display = '';
        if (!x) { n.replaceChildren(...[tip(), S.running || msg.text ? null : idle()].filter(Boolean)); if (!n.firstChild) n.style.display = 'none'; return; }
        if (x.kind === 'work') {
          const t = h('small', { cls: 'secs' });
          n.replaceChildren(h('div', { cls: 'work' }, h('i', { cls: 'ring' }), h('span', {}, h('b', { text: 'AI 正在批这一份' }), t)), h('div', { cls: 'gh', style: { width: '58%', margin: '13px 0 9px' } }), h('div', { cls: 'gh', style: { width: '92%', marginBottom: '9px' } }), h('div', { cls: 'gh', style: { width: '74%' } }));
          tick();
          return;
        }
        n.replaceChildren(...[result(x), tip()].filter(Boolean));
      });
    }
    const idle = () => h('div', { cls: 'idle' }, h('span', {}, ...(S.mode === 'auto' ? ['点', h('b', { text: '「开始」' }), '：AI 批好一份就填分、提交，接着批下一份；拿不准的停下来等你看。'] : ['点', h('b', { text: '「开始」' }), '：AI 批好就把分填进打分框，你看过再提交，它接着批下一份。'])));
    // 改过几份分了：提醒回软件补规则
    const tipOn = () => !!(S.q && S.q.counts && S.q.counts.changed >= 2 && S.q.counts.changed >= S.q.counts.graded * 0.2);
    const tip = () => (tipOn() ? h('div', { cls: 'tip', style: { marginTop: S.shown ? '11px' : '0' }, text: '你改过几份 AI 的分了：回软件的「改卷」页，让 AI 照着这几份把规则补完整，后面会更准。' }) : null);
    function tick() { const x = S.shown, t = sh.querySelector('.secs'); if (t && x && x.kind === 'work') { const s = (x.note || [A.progress(), '已经 ' + Math.round((Date.now() - x.t0) / 1000) + ' 秒'].filter(Boolean).join(' · ')); if (t.textContent !== s) t.textContent = s; } }
    function result(x) {
      const e = x.entry || {}, rows = e.rows || [], full = e.full != null ? e.full : S.q && S.q.full;
      const chip = { filled: ['', 'pen', '填好了，等你提交'], soon: ['', null, '马上自动提交'], sent: ['ok', 'check', x.final != null && e.score != null && x.final !== e.score ? '你交的是 ' + fmt(x.final) + ' 分' : '已经提交'], review: ['warn', 'warn', '要你看一眼'], old: ['off', null, x.final != null ? '交过 ' + fmt(x.final) + ' 分' : 'AI 的结果'] }[x.state] || ['off', null, ''];
      const box = h('div', { cls: 'res' }, h('div', { cls: 'top' }, h('div', { cls: 'sc' }, e.score == null ? '—' : fmt(e.score), h('small', { text: full != null ? '/ ' + fmt(full) : '' })),
        h('div', { cls: 'g' }, h('span', { cls: 'chip ' + chip[0] }, chip[1] ? ic(chip[1]) : null, chip[2]), x.progress ? h('small', { cls: 'pg', text: x.progress }) : null), x.state === 'soon' ? h('i', { cls: 'bar', style: { animationDuration: (A.delay || 1500) + 'ms' } }) : null));
      if (e.review && x.state !== 'sent') box.append(h('div', { cls: 'rv' }, h('span', { cls: 'g', text: e.review }), e.score != null && x.state === 'review' && A.fill ? h('button', { cls: 'mini', type: 'button', text: '填入 ' + fmt(e.score) + ' 分', on: { click: () => fillIt(x) } }) : null));
      if (e.level) box.append(h('div', { cls: 'rw' }, h('div', { cls: 'g' }, h('div', { cls: 'w' }, h('b', { text: e.level }), '基准 ' + fmt(e.base) + ' 分'), e.essay && (e.essay.title || e.essay.words != null) ? h('div', { cls: 'y', text: [e.essay.title ? '《' + e.essay.title.replace(/[《》]/g, '') + '》' : '', e.essay.words != null ? '写了约 ' + e.essay.words + ' 字' : '', e.essay.finished === false ? '没写完' : ''].filter(Boolean).join(' · ') }) : null)));
      for (const a of e.adjust || []) box.append(h('div', { cls: 'rw ' + (a.points < 0 ? 'part' : 'full') }, h('div', { cls: 'g' }, h('div', { cls: 'w', text: a.item }), a.note ? h('div', { cls: 'y', text: a.note }) : null), h('div', { cls: 'n', text: (a.points > 0 ? '+' : '−') + fmt(Math.abs(a.points)) })));
      for (const r of rows) {
        const cls = r.got == null && r.full != null ? 'un' : r.full == null ? '' : r.got >= r.full ? 'full' : r.got > 0 ? 'part' : 'zero', blank = e.kind === 'blanks' || (r.read !== undefined && !r.what);
        box.append(h('div', { cls: 'rw ' + cls + (r.unsure ? ' un' : '') }, h('div', { cls: 'g' },
          e.kind === 'blanks' ? h('div', { cls: 'w', style: { display: 'block' } }, h('b', { text: r.part || '' }), h('span', { cls: 'rd', text: r.read || '没写' })) : h('div', { cls: 'w' }, r.part ? h('b', { text: r.part }) : null, String(r.what || '').split('\n')[0] + (String(r.what || '').includes('\n') ? '……' : '')),
          e.kind !== 'blanks' && r.read ? h('div', { cls: 'y' }, '写的结果：', h('span', { cls: 'rd', text: r.read })) : null, r.why ? h('div', { cls: 'y', text: r.why }) : null, r.crossed ? h('div', { cls: 'y', text: '划掉的：' + r.crossed }) : null),
        r.full == null ? null : h('div', { cls: 'n' }, r.got == null ? '?' : fmt(r.got), h('small', { text: ' / ' + fmt(r.full) }))));
      }
      for (const f of e.flags || []) box.append(h('div', { cls: 'nt y', text: f }));
      if (e.comment) box.append(h('div', { cls: 'nt', text: e.comment }));
      if (e.text) box.append(h('div', { cls: 'fd' + (folds.text ? ' open' : '') }, h('button', { type: 'button', on: { click: () => { folds = { text: !folds.text }; paint(); } } }, ic('down'), 'AI 抄下来的作答'), h('div', { text: e.text })));
      return box;
    }
    async function fillIt(x) {
      if (!(await still(x.paper))) return say('页面上已经不是这一份了', 'warn');
      const bad = A.blocker();
      if (bad) return say(bad, 'warn');
      try { await A.fill(x.entry.score); } catch (e) { return say(e.message, 'bad'); }
      x.state = 'filled';
      paint();
    }
    async function choose(c) {
      if (S.running) pause('');
      listOpen = false;
      say('');
      try { const d = await rpc('use', { qid: c.id, block: S.info.block, full: S.info.full }); if (!d.ok) return say(d.error, 'bad'); S.q = d.q; S.shown = null; S.status.clear(); S.paper = null; } catch (e) { return say('连不上软件', 'bad'); }
      paint();
    }
    function openList(v) { listOpen = v === undefined ? !listOpen : v; paint(); }
    // 第一次切到全自动：提醒一次
    function remind() {
      const n = S.q.counts.graded;
      return ask2(n ? `这道题才看过 ${n} 份，先多看几份？` : '这道题还没看过 AI 批得准不准', `建议先用半自动改 ${FEW}～10 份：不对的改成你的分再交，回软件让 AI 把规则补完整，然后再换全自动。全自动填好就提交，错了要一份份回评。`, ['auto', '就用全自动'], ['semi', '先半自动改几份']);
    }
    // 面板里的一句问话，两个按钮（后一个是主要的）。点旁边算没选（null）
    function ask2(title, body, a, b) {
      return new Promise(done => {
        const end = v => { box.remove(); done(v); };
        const btn = ([v, t], pri) => h('button', { cls: 'mini' + (pri ? ' pri' : ''), type: 'button', text: t, on: { click: () => end(v) } });
        const box = h('div', { cls: 'ask' }, h('div', {}, h('h4', { text: title }), h('p', { text: body }), h('div', { cls: 'bt' }, btn(a), btn(b, true))));
        box.addEventListener('mousedown', e => { if (e.target === box) end(null); });
        if (small) { small = false; paint(); }
        card.append(box);
        cleanup.push(() => end(null));
      });
    }
    // 要老师看的时候响一声（点过面板才能出声，浏览器不让网页自己出声）
    let audio = null;
    function sound() { try { audio = audio || new AudioContext(); audio.resume(); } catch (e) { /* 没有声音就算了 */ } }
    function beep() {
      if (!audio) return;
      try { const o = audio.createOscillator(), g = audio.createGain(); o.frequency.value = 880; g.gain.value = 0.06; o.connect(g); g.connect(audio.destination); o.start(); o.stop(audio.currentTime + 0.3); } catch (e) { /* 没有声音就算了 */ }
    }
    cleanup.push(() => { try { if (audio) audio.close(); } catch (e) { /* 已经关了 */ } });
    ui.q.addEventListener('click', () => { openList(); if (listOpen) refresh(); });
    ui.semi.addEventListener('click', () => setMode('semi'));
    ui.auto.addEventListener('click', () => setMode('auto'));
    ui.go.addEventListener('click', () => { sound(); if (S.running) pause(''); else start(); });
    ui.limit.addEventListener('input', () => { ui.limit.value = ui.limit.value.replace(/\D/g, ''); });
    ui.fold.addEventListener('click', () => { small = !small; keep(); paint(); fit(); });
    ui.extra.style.display = 'none';

    // 位置和大小：拖标题栏移动，拖右下角改大小，下次还在那儿
    const GEO = 'yjPanel.' + SITE.key;
    let geo = {};
    try { geo = JSON.parse(localStorage.getItem(GEO) || '{}') || {}; } catch (e) { geo = {}; }
    const keep = () => { try { localStorage.setItem(GEO, JSON.stringify({ ...geo, small })); } catch (e) { /* 记不住就算了 */ } };
    function fit() { const r = card.getBoundingClientRect(); card.style.left = Math.min(Math.max(4, r.left), Math.max(4, innerWidth - Math.min(r.width, 200))) + 'px'; card.style.top = Math.min(Math.max(4, r.top), Math.max(4, innerHeight - 48)) + 'px'; }
    if (geo.left != null) { card.style.left = geo.left + 'px'; card.style.top = geo.top + 'px'; }
    if (geo.w) card.style.width = geo.w + 'px';
    if (geo.h) card.style.height = geo.h + 'px';
    small = !!geo.small;
    ui.head.addEventListener('mousedown', e => {
      if (e.button || e.target.closest('button')) return;
      e.preventDefault();
      const r = card.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top;
      const mv = ev => { card.style.left = ev.clientX - dx + 'px'; card.style.top = ev.clientY - dy + 'px'; fit(); };
      const up = () => { window.removeEventListener('mousemove', mv, true); window.removeEventListener('mouseup', up, true); const b = card.getBoundingClientRect(); geo.left = b.left; geo.top = b.top; keep(); };
      window.addEventListener('mousemove', mv, true);
      window.addEventListener('mouseup', up, true);
    });
    card.addEventListener('mouseup', () => { if (!small && (card.style.width || card.style.height)) { if (card.style.width) geo.w = parseInt(card.style.width, 10); if (card.style.height) geo.h = parseInt(card.style.height, 10); keep(); } });
    window.addEventListener('resize', fit);
    cleanup.push(() => window.removeEventListener('resize', fit));

    // ======================= 开工 =======================
    cleanup.push(() => { on = false; });
    cleanup.push(A.watch(onSubmit));
    (async () => { await ping(); await refresh(); for (let n = 1; on; n++) { await sleep(2000); if (!on) break; const i = A.info() || {}; if (n % 5 === 0) await ping(); if (n % 5 === 0 || (i.block || '') !== (S.info.block || '')) await refresh(); } })();
    (async () => { while (on) { await sleep(1000); tick(); } })();
    function destroy() { pause(); on = false; cleanup.splice(0).reverse().forEach(f => { try { f(); } catch (e) { console.warn(e); } }); for (const k of ['__yjGrader', A.globalName]) delete window[k]; }
    const api = { destroy, start, pause, S, A, root, ui, refresh, ping, grade, still, rpc, RETRY, get ver() { return SITE.ver; }, set mode(m) { setMode(m); }, get message() { return msg.text; } };
    window.__yjGrader = api;
    if (A.globalName) window[A.globalName] = api;
    paint();
    if (A.mounted) A.mounted();
    console.log(TAG, SITE.name, '面板已加载，版本', SITE.ver);
  };
})();
