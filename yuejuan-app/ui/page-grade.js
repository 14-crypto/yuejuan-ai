// 「改卷」页：放题目 → 放答案 → 先改几份 → 正常批，一条线走完。
//
// 后台每秒来问一次（desk/view）：没变就只更新计时；变了才重画变了的那一块。老师正在改的字不会被刷掉：
// 题目的内容有版本号（rev），自己存上去引起的变化不重画，AI 整理好了新的才重画。
import { api, el, button, setButton, icon, swap, setClass, when, toast, confirmBox, informBox, fmt, modalOpen, openModal, upload, qimgUrl, imgUrl, isTyping, pop, closePop, ptRow, shortExam } from './lib.js';
import { buildTable, essayBox, grow, scoreInput } from './grade-table.js';
import { viewImages, cropDialog } from './viewer.js';

const R = {}, KIND = { points: ['按给分点批', '答到一点给一点的分：解答题、材料题、简答题'], blanks: ['填空，按答案对错', '一个空一个空地看，只有对和错'], levels: ['按等级评分', '先定档再给分：作文、开放论述'] };
const S = { site: undefined, id: '', sig: '', qs: [], ds: [], it: null, q: null, rev: -1, jobs: {}, st: null, adding: false, loaded: false, picks: new Set(), open: {}, dirty: null, timer: 0, up: null, chosen: new Map() };
let active = false, pulling = false, again = false, ctx = null;
const NUMS = '一二三四五六七八九十';
const sp = t => (/^[!-~]/.test(t || '') ? ' ' : '') + (t || '');      // 中文后面接题号空一格（放到 17 题的…），接「作文」不空

// ======================= 页面骨架 =======================
export function init(root, c) {
  ctx = R.ctx = c;
  const inner = el('div', { class: 'page-inner grade' });
  root.append(inner);
  R.pill = el('button', { class: 'site-pill', type: 'button', id: 'g-site', on: { click: siteMenu } });
  inner.append(el('div', { class: 'page-head' }, el('div', { class: 'grow' }, el('h1', { text: '改卷' }), el('p', { class: 'sub', text: '把要改的题和答案放进来，AI 照着它批。一般一次改一道或者几道题。' })), R.pill));
  R.need = el('div', { id: 'g-need' });
  R.tabs = el('div', { class: 'qtabs', id: 'g-tabs' });
  R.flow = el('div', { class: 'flow' });
  R.none = el('div', { id: 'g-nosite' });
  inner.append(R.need, R.none, R.tabs, R.flow);
  R.fs = [1, 2, 3].map(n => {
    const f = { n, no: el('span', { class: 'fs-no' }), t: el('span'), s: el('div', { class: 'fs-s' }), acts: el('div', { class: 'fs-acts' }), body: el('div', { class: 'fs-body', id: 'g-b' + n }), saved: el('span', { class: 'saved' }, icon('check'), '已保存'), bar: el('i', { class: 'runbar' }) };
    f.head = el('div', { class: 'fs-head' }, el('div', { class: 'grow' }, el('div', { class: 'fs-t' }, f.t, f.saved), f.s), f.acts);
    f.card = el('section', { class: 'card fs-card' }, f.head, f.body);
    f.root = el('div', { class: 'fs later', data: { step: n } }, f.no, f.card);
    f.head.addEventListener('click', e => { if (f.head.classList.contains('fold') && !e.target.closest('button, input, a')) toggleFold(n); });
    R.flow.append(f.root);
    return f;
  });
  initLog(inner);
  initDrag();
  document.addEventListener('paste', onPaste);
  window.addEventListener('beforeunload', () => { if (S.dirty) flush(); });
}
export function onShow() { active = true; pull(); }
export function onHide() { active = false; flush(); closePop(); }

export function onState(st) {
  S.st = st;
  if (st.site !== S.site) {
    flush();
    Object.assign(S, { site: st.site, id: '', sig: '', qs: [], ds: [], it: null, q: null, rev: -1, jobs: {}, adding: false, loaded: false, picks: new Set(), open: {} });
    S.chosen.clear();
    for (const f of R.fs) f.body._key = f.body._k = null;
    render();
  }
  addLines(st.log);
  renderHead();
  renderNeed();
  if (!active) return;
  render();      // 服务启动了、面板连上了：题目没变，但第三步要跟着变
  pull();
}

// ======================= 和后台对一遍 =======================
async function pull() {
  if (!S.site) return render();
  if (pulling) { again = true; return; }
  pulling = true;
  const site = S.site, id = S.id;
  try {
    const v = await api('desk/view', { site, id, since: S.sig });
    if (site !== S.site || id !== S.id) again = true;
    else if (v.same) { S.jobs = v.jobs || {}; tick(); } else take(v);
  } catch (e) { /* 连不上软件：左下角会说 */ } finally {
    pulling = false;
    if (again) { again = false; pull(); }
  }
}
function take(v) {
  S.loaded = true;
  S.sig = v.sig; S.qs = v.questions; S.ds = v.drafts; S.it = v.it; S.jobs = v.jobs || {};
  const it = S.it;
  if (it && it.what === 'draft' && it.state === 'done') {      // 选好了题：转到那道题上
    const made = it.found.map(f => f.made).filter(Boolean);
    if (made.length) return go(made[0]);
  }
  if (!it) {
    if (S.id) { S.id = ''; S.sig = ''; }                        // 被删了
    if (!S.adding) {
      const want = [remembered(), (S.qs.find(q => q.active) || {}).id, (S.ds[S.ds.length - 1] || {}).id, (S.qs.filter(q => !q.archived).sort((a, b) => (a.used || a.created) < (b.used || b.created) ? 1 : -1)[0] || {}).id]
        .find(x => x && (S.qs.some(q => q.id === x && !q.archived) || S.ds.some(d => d.id === x)));
      if (want) return go(want, true);
    }
  }
  if (it && it.what === 'question') {
    if (!S.q || S.q.id !== it.id || it.rev !== S.rev) {      // 别处改了它（AI 整理好了表）：用新的，老师还没存的那几个字段留着老师的
      S.q = Object.assign(JSON.parse(JSON.stringify(it)), S.q && S.q.id === it.id ? S.dirty : null);
      S.rev = it.rev;
      S.k1 = JSON.stringify([it.text, it.pages, it.draft_pages.length, it.told, it.no, it.full, it.exam]);
      S.k2 = JSON.stringify([it.kind, it.rows, it.levels, it.essay, it.extra, it.rules, it.answer, it.told, it.step]);
    } else for (const k of ['counts', 'changed', 'suggest', 'retry', 'bind', 'used']) S.q[k] = it[k];
  } else S.q = null;
  render();
}
const remembered = () => { try { return sessionStorage.getItem('yj-q-' + S.site) || ''; } catch (e) { return ''; } };
function go(id, quiet) {
  flush();
  if (S.id !== id) { S.picks = new Set(); S.chosen.clear(); }
  Object.assign(S, { id, adding: !id, sig: '', it: null, q: null, rev: -1 });
  if (id) try { sessionStorage.setItem('yj-q-' + S.site, id); } catch (e) { /* 记不住就算了 */ }
  for (const f of R.fs) f.body._key = f.body._k = null;
  if (!quiet) { const p = R.flow.closest('.page'); if (p.scrollTop > 200) p.scrollTo({ top: 0 }); }
  renderTabs();
  if (!id) render();
  return pull();
}
// 改了字：攒半秒一起存；一直在打字的，最多攒 1.5 秒
function save(fields) {
  if (!S.q) return;
  Object.assign(S.q, fields);
  if (!S.dirty) S.since = Date.now();
  S.dirty = Object.assign(S.dirty || {}, fields);
  clearTimeout(S.timer);
  S.timer = setTimeout(flush, Math.max(0, Math.min(450, 1500 - (Date.now() - S.since))));
}
async function flush() {
  clearTimeout(S.timer);
  if (!S.dirty || !S.q) return;
  const fields = S.dirty, id = S.q.id;
  S.dirty = null;
  try {
    const r = await api('desk/patch', { id, fields });
    if (!r.ok) return void toast(r.error || '没能保存', 'bad');
    if (!S.q || S.q.id !== id) return;
    if (r.rev !== S.rev + 1) { S.rev = -1; S.sig = ''; pull(); }      // 存的这一会儿，AI 也改了它（比如给分表整理好了）：整个重新取
    else S.rev = r.rev;
    Object.assign(S.q, { problems: r.problems, total: r.total, label: r.label });
    const f = R.fs['text' in fields || 'no' in fields || 'exam' in fields || ('full' in fields) ? 0 : 1];
    f.saved.classList.add('show');
    clearTimeout(f._t);
    f._t = setTimeout(() => f.saved.classList.remove('show'), 1500);
    paintTotal();
    render();
  } catch (e) { toast('没能保存：' + e.message, 'bad', 4200); S.dirty = Object.assign(fields, S.dirty || {}); S.timer = setTimeout(flush, 3000); }
}
async function act(name, body, quiet) {
  await flush();
  let r;
  try { r = await api('desk/' + name, body); } catch (e) { r = { ok: false, error: e.message }; }
  if (!r.ok && r.error && !quiet) toast(r.error, 'bad', 4200);
  S.sig = '';
  pull();
  return r;
}

// ======================= 上面：网站、还差什么、题目标签 =======================
function renderHead() {
  const st = S.st, p = st.site && ctx.platform(st.site), s = p && st.services[st.site];
  when(R.pill, [st.site, s && s.state], () => {
    R.pill.style.display = p ? '' : 'none';
    if (!p) return;
    R.pill.replaceChildren(el('span', { class: 'avatar', style: { background: p.avatar[1], color: p.avatar[2] } }, p.avatar[0],
      el('span', { class: 'dot ' + ({ on: 'on', starting: 'wait', busy: 'bad', stale: 'warn', nokey: 'warn', error: 'bad' }[s.state] || '') })), el('span', { text: p.name }), icon('down'));
  });
}
function siteMenu() {
  pop(R.pill, ctx.boot.platforms.map(p => {
    const on = p.key === S.site, s = S.st.services[p.key];
    return el('button', { class: 'pop-i' + (on ? ' on' : ''), type: 'button', on: { click: () => { closePop(); if (!on) pickSite(p.key); } } },
      el('span', { class: 'avatar sm', style: { background: p.avatar[1], color: p.avatar[2] } }, p.avatar[0]), el('span', { class: 'grow' }, el('b', { text: p.name }), el('small', { text: s.state === 'on' ? '正在运行' : p.domain })), icon('check', 'ck'));
  }), 'right');
}
async function pickSite(key) {
  await flush();
  const r = await api('site', { key });
  await ctx.handle(r, confirmed => api('site', { key, confirmed }));
}
function renderNeed() {
  const c = S.st.checklist, rows = S.site ? c.rows.filter(r => (r.key === 'key' || r.key === 'ext') && r.state !== 'done' && r.chip_kind !== 'wait') : [];
  when(R.need, [S.site, rows], () => {
    R.need.style.display = rows.length ? '' : 'none';
    if (!rows.length) return R.need.replaceChildren();
    const btn = r => (r.key === 'key' ? button(r.chip === '要重新填' ? '重新填 AI 接口' : r.chip === '还差接口地址' ? '填接口地址' : '填 AI 接口', { kind: 'secondary', id: 'g-need-key', onClick: () => ctx.go('settings', { focus: S.st.ai.state === 'nobase' ? 'base' : 'key' }) })
      : button(r.chip === '还没有安装' ? '装浏览器扩展' : '处理浏览器扩展', { kind: 'secondary', id: 'g-need-ext', onClick: () => ctx.go('ext') }));
    R.need.replaceChildren(el('div', { class: 'need' }, icon('warn'), el('div', { class: 'grow' }, el('b', { text: '还差 ' + rows.length + ' 步才能开始阅卷：' }), rows.map(r => ({ key: 'AI 接口' + r.chip, ext: '浏览器扩展' + r.chip }[r.key])).join('，')), ...rows.map(btn)));
  });
}
// 标签上的考试名：去掉“2026～2027 学年第一学期”这些，留“期中考试”
// 题目开头那几个字：题号和分数已经写在前面了，不重复
const gist = t => (t || '').replace(/\s+/g, ' ').replace(/^ ?\d+ ?[．.、]?/, '').replace(/^ ?[（(](本题)?(满分)? ?\d+ ?分[）)]/, '').trim().slice(0, 60);
const tabState = q => (q.busy ? ['busy', null] : q.active && S.st.services[S.site].state === 'on' ? ['run', 'play'] : q.failed ? ['warn', 'warn'] : q.ready ? ['ok', 'check'] : ['', 'edit']);
const tabText = q => (q.busy ? { text: '正在抄题目', table: '正在整理给分表', rules: '正在归纳规则', retry: '正在试新规则' }[q.busy] || '请稍等'
  : q.counts.graded ? '已改 ' + q.counts.graded + ' 份' + (q.counts.changed ? '，改过分 ' + q.counts.changed : '') : !q.kind ? '还没放答案' : !q.ready ? q.why : (q.full ? fmt(q.full) + ' 分 · ' : '') + '准备好了');
function renderTabs() {
  const qs = S.qs.filter(q => !q.archived || q.id === S.id), SHOW = Math.max(2, Math.floor(((R.flow.parentElement.clientWidth || 1048) - 72 - 150 - 130 - S.ds.length * 170) / 178));
  let list = qs.slice().sort((a, b) => ((a.used || a.created) < (b.used || b.created) ? 1 : -1)).slice(0, SHOW);
  const cur = qs.find(q => q.id === S.id);
  if (cur && !list.includes(cur)) list[list.length - 1] = cur;
  list = S.qs.filter(q => list.includes(q));
  const rest = S.qs.length - list.length;
  when(R.tabs, [S.id, S.adding, S.site, list, S.ds, rest, S.st && S.st.services[S.site] && S.st.services[S.site].state], () => {
    if (!S.site || (!S.qs.length && !S.ds.length)) { R.tabs.style.display = 'none'; return R.tabs.replaceChildren(); }
    R.tabs.style.display = '';
    const multi = new Set(list.map(q => q.exam)).size > 1;
    const kids = list.map(q => {
      const [k, ic] = tabState(q);
      return el('button', { class: 'qtab' + (q.id === S.id ? ' sel' : ''), type: 'button', title: (q.exam ? q.exam + ' · ' : '') + q.label, data: { id: q.id }, on: { click: () => { if (q.id !== S.id) go(q.id); } } },
        el('span', { class: 'qs ' + k }, ic ? icon(ic) : null), el('span', { class: 'qn' }, el('b', {}, el('span', { text: q.label }), multi && q.exam ? el('em', { text: shortExam(q.exam) }) : null), el('small', { text: tabText(q) })));
    });
    for (const d of S.ds) kids.push(el('button', { class: 'qtab' + (d.id === S.id ? ' sel' : ''), type: 'button', data: { id: d.id }, on: { click: () => { if (d.id !== S.id) go(d.id); } } },
      el('span', { class: 'qs ' + (d.busy ? 'busy' : '') }, d.busy ? null : icon('doc')), el('span', { class: 'qn' }, el('b', { text: '新放的题目' }), el('small', { text: d.busy ? 'AI 正在认' : d.state === 'choose' ? '认出 ' + d.found + ' 道，等你选' : '还没选要改哪道' }))));
    kids.push(el('button', { class: 'qtab add' + (S.adding ? ' sel' : ''), type: 'button', id: 'g-add', on: { click: () => { if (!S.adding) go(''); } } }, icon('add'), el('span', { text: '再加一道题' })));
    if (rest > 0) { const b = el('button', { class: 'qtab more', type: 'button', id: 'g-all', on: { click: () => allMenu(b) } }, '全部 ' + S.qs.length + ' 道', icon('down')); kids.push(b); }
    R.tabs.replaceChildren(...kids);
  });
}
function allMenu(anchor) {
  const qs = S.qs.slice().sort((a, b) => ((a.used || a.created) < (b.used || b.created) ? 1 : -1));
  pop(anchor, qs.map(q => el('button', { class: 'pop-i' + (q.id === S.id ? ' on' : ''), type: 'button', on: { click: () => { closePop(); go(q.id); } } },
    el('span', { class: 'grow' }, el('b', { text: q.label + (q.archived ? '（收起来的）' : '') }), el('small', { text: [q.exam, q.counts.graded ? '已改 ' + q.counts.graded + ' 份' : '', (q.used || q.created).slice(5, 10)].filter(Boolean).join(' · ') })), icon('check', 'ck'))));
}

// ======================= 弹出的小菜单 =======================
const item = (ic, text, fn, cls = '', small) => el('button', { class: 'pop-i ' + cls, type: 'button', on: { click: () => { closePop(); fn(); } } }, icon(ic), el('span', { class: 'grow' }, el('b', { text }), small ? el('small', { text: small }) : null));

// ======================= 三步 =======================
function step(n, o) {
  const f = R.fs[n - 1], open = o.open !== false;
  setClass(f.root, 'fs ' + o.state + (open ? ' open' : ''));
  when(f.no, [o.state === 'done', n], () => f.no.replaceChildren(o.state === 'done' ? icon('check') : String(n)));
  swap(f.t, o.title);
  swap(f.s, o.sub || '');
  f.s.style.display = o.sub ? '' : 'none';
  f.head.classList.toggle('fold', !!o.fold);
  when(f.acts, [o.actsKey, !!o.fold], () => f.acts.replaceChildren(...(o.acts ? o.acts() : []), o.fold ? el('button', { class: 'fs-fold', type: 'button', title: '展开 / 收起', on: { click: () => toggleFold(n) } }, icon('down')) : ''));
  if (o.busy && !f.bar.isConnected) f.card.prepend(f.bar); else if (!o.busy) f.bar.remove();
  const key = open ? o.key : 'closed', k = open ? o.k : '';
  if (f.body._key !== key || (f.body._k !== k && !typingIn(n))) { f.body._key = key; f.body._k = k; keepFocus(f.body, () => f.body.replaceChildren(...(open && o.body ? [].concat(o.body()).filter(Boolean) : []))); }
  return f;
}
// 重画的时候，光标还在原来那一格
function keepFocus(box, fn) {
  const a = document.activeElement, row = a && a.closest && a.closest('[data-id]');
  if (!a || a === box || !box.contains(a) || !/INPUT|TEXTAREA/.test(a.tagName)) return fn();
  const sel = a.id ? '#' + a.id : a.dataset.paper ? '[data-paper="' + a.dataset.paper + '"]' : row && a.dataset.f ? '[data-id="' + row.dataset.id + '"] [data-f="' + a.dataset.f + '"]' : '', s = a.selectionStart, e = a.selectionEnd, y = a.scrollTop;
  fn();
  const b = sel && box.querySelector(sel);
  if (b) { b.focus({ preventScroll: true }); try { b.setSelectionRange(s, e); } catch (err) { /* 这种框不能选 */ } b.scrollTop = y; }
}
const typingIn = n => { const a = document.activeElement; return !!(a && /INPUT|TEXTAREA/.test(a.tagName) && R.fs[n - 1].body.contains(a)); };
const foldKey = n => S.id + ':' + n;
function toggleFold(n) { const k = foldKey(n), f = R.fs[n - 1]; S.open[k] = !f.root.classList.contains('open'); render(); }

function render() {
  if (!S.st) return;
  when(R.none, !S.site, () => R.none.replaceChildren(...(S.site ? [] : [el('section', { class: 'card empty' }, el('div', { class: 'e-ic' }, icon('globe')), el('h2', { text: '先选一个阅卷网站' }),
    el('p', { text: '你在哪个网站上阅卷就选哪个，选一次就记住了。' }), el('div', { class: 'tiles', style: { maxWidth: '640px', margin: '0 auto', textAlign: 'left' } }, ...ctx.boot.platforms.map(p => el('button', { class: 'tile', type: 'button', data: { key: p.key }, on: { click: () => pickSite(p.key) } },
      el('span', { class: 'avatar', style: { background: p.avatar[1], color: p.avatar[2] } }, p.avatar[0]), el('span', { class: 'grow' }, el('div', { class: 'tn', text: p.name }), el('div', { class: 'td', text: p.domain }))))))])));
  R.flow.style.display = S.site ? '' : 'none';
  if (!S.site) return renderTabs();
  if (!S.loaded || (S.id && !S.it)) return;      // 还没取到：先别画，不然会闪一下“放题目”
  renderTabs();
  const it = S.it;
  if (S.q) { step1Q(); step2Q(); step3Q(); } else if (it && it.what === 'draft') { step1Draft(it); later(); } else { step1None(); later(); }
  tick();
}
function later() {
  step(2, { state: 'later', title: '放答案和评分细则', sub: '和题目一样放进来，AI 整理成一张给分表，你核对、修改', open: false });
  step(3, { state: 'later', title: '开始阅卷', sub: '先少改几份看看准不准，再回来完善规则', open: false });
}
// 每秒更新一次的：AI 干了多久
function tick() {
  for (const n of document.querySelectorAll('#page-grade [data-job]')) {
    const j = S.jobs[n.dataset.job];
    if (j) swap(n, (j.note ? j.note + ' · ' : n.dataset.tip + ' · ') + '已经 ' + j.secs + ' 秒');
  }
}
const art = () => {
  const d = document.createElement('div');
  d.innerHTML = '<svg class="art" viewBox="0 0 148 100" fill="none"><g class="sl"><rect x="22" y="22" width="54" height="70" rx="7" fill="#fff" stroke="#C9D6EE" stroke-width="2" transform="rotate(-9 49 57)"/></g><g class="sr"><rect x="72" y="22" width="54" height="70" rx="7" fill="#fff" stroke="#C9D6EE" stroke-width="2" transform="rotate(9 99 57)"/></g>'
    + '<g class="sc"><rect x="43" y="10" width="62" height="82" rx="8" fill="#fff" stroke="#9DB6EE" stroke-width="2"/><path d="M54 26h30M54 37h40M54 48h36M54 59h22" stroke="#DCE6F8" stroke-width="5" stroke-linecap="round"/><circle cx="96" cy="78" r="17" fill="#2563EB"/><path d="M96 86V71M89.5 77 96 70.5 102.5 77" stroke="#fff" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/></g></svg>';
  return d.firstChild;
};
const chooseFiles = slot => { const i = el('input', { type: 'file', multiple: true, accept: '.jpg,.jpeg,.jfif,.png,.webp,.bmp,.gif,.tif,.tiff,.heic,.heif,.pdf,.docx,.txt' }); i.addEventListener('change', () => putFiles([...i.files], slot)); i.click(); };
const kbd = t => el('span', { class: 'kbd', text: t });
function work(title, job, tip, stop) {
  return el('div', { class: 'work' }, el('div', { class: 'w-ic' }, icon('sparkle')), el('div', { class: 'grow' }, el('b', { text: title }), el('small', { data: { job, tip }, text: tip })),
    stop ? button('停止', { kind: 'ghost', size: 'sm', onClick: stop }) : null);
}
const ghosts = (ws, cards) => el('div', { class: 'ghosts' + (cards ? ' cards' : '') }, ...ws.map(w => el('div', { class: 'ghost-b', style: cards ? {} : { width: w + '%' } })));
const failBox = (title, text, ...btns) => el('div', { class: 'fail' }, icon('error'), el('div', { class: 'grow' }, el('b', { text: title }), text), ...btns);
const thumbBox = (oid, p, i, opts = {}) => {
  const h = 148, w = Math.round(Math.min(230, Math.max(84, h * p.w / p.h)));
  return el('div', { class: 'thumb' + (opts.scan ? ' scan' : ''), style: { width: w + 'px', animationDelay: i * 0.1 + 's' }, title: p.name || '', data: { f: p.f }, on: { click: () => opts.view && opts.view(i) } },
    el('img', { src: qimgUrl(oid, p.f, 460), alt: '', draggable: 'false' }), opts.many ? el('span', { class: 'no', text: String(i + 1) }) : null,
    opts.drop ? el('button', { class: 'tx', type: 'button', title: '拿掉这张', on: { click: e => { e.stopPropagation(); opts.drop(p); } } }, icon('close')) : null);
};
const pagesOf = (oid, pages) => pages.map(p => ({ url: qimgUrl(oid, p.f), w: p.w, h: p.h, f: p.f, name: p.name || '' }));

// ---------- 第一步：还没有题 ----------
function dropHero() {
  return el('div', { class: 'drop', id: 'g-drop', data: { slot: 'question' } }, art(), el('div', { class: 'd1' }, '把题目拖到这里'), el('div', { class: 'd2', text: '整张试卷也可以：AI 会把每道题认出来，你再选要改哪道' }),
    el('div', { class: 'btn-row' }, button('选择文件', { kind: 'primary', size: 'lg', icon: 'folder_open', id: 'g-choose', onClick: () => chooseFiles('question') }), button('自己打字', { kind: 'secondary', size: 'lg', icon: 'edit', id: 'g-type', onClick: () => typeBox('question') })),
    el('div', { class: 'ways' }, el('span', {}, icon('cut'), '截图以后直接 ', kbd('Ctrl'), '+', kbd('V')), el('span', {}, icon('camera'), '手机拍的照片'), el('span', {}, icon('doc'), 'PDF、Word')));
}
function step1None() {
  const up = S.up && S.up.slot === 'question';
  step(1, { state: 'now', title: '放题目', sub: '截图、照片、PDF、Word 都行，一次放好几张也行', busy: up, key: 'none' + up, body: () => (up ? uploading() : dropHero()) });
}
const uploading = () => [el('div', { class: 'work' }, el('div', { class: 'w-ic' }, icon('upload')), el('div', { class: 'grow' }, el('b', { text: '正在读文件' }), el('small', { text: S.up.total > 1 ? '一共 ' + S.up.total + ' 个' : S.up.name || '' })))];

// ---------- 第一步：放进来了，认题目、选题目 ----------
function step1Draft(d) {
  const j = S.jobs.find || {}, busy = j.state === 'working' || (S.up && S.up.slot === 'question'), failed = j.state === 'failed';
  const sub = busy ? 'AI 正在看你放进来的题目' : failed ? '没认成' : d.state === 'choose' ? '认出 ' + d.found.length + ' 道题，选要改的' : d.state === 'none' ? '没认出题目' : '';
  step(1, { state: 'now', title: '放题目', sub, busy, key: JSON.stringify(['d', d.id, d.rev, d.state, j.state, j.error, !!S.up, d.pages.length]),
    actsKey: d.id, acts: () => [button('重新放', { kind: 'ghost', size: 'sm', icon: 'trash', onClick: () => dropDraft(d) })], body: () => draftBody(d, busy, failed, j) });
}
async function dropDraft(d) {
  if (!await confirmBox({ title: '不要这次放进来的题目了？', message: '放进来的图会删掉，重新放就行。已经选好的题不受影响。', ok: '删掉', danger: true })) return;
  await api('desk/remove', { id: d.id });
  go('');
}
function draftBody(d, busy, failed, j) {
  const view = i => viewImages(pagesOf(d.id, d.pages), i);
  const thumbs = el('div', { class: 'thumbs' }, ...d.pages.map((p, i) => thumbBox(d.id, p, i, { scan: busy, view, many: d.pages.length > 1, drop: busy ? null : x => act('drop_page', { id: d.id, f: x.f }).then(() => refind(d)) })));
  if (d.text) thumbs.prepend(el('div', { class: 'thumb text', text: d.text.slice(0, 260), title: '放进来的文字' }));
  if (!busy) thumbs.append(el('button', { class: 'thumb more', type: 'button', on: { click: () => chooseFiles('question') } }, el('span', {}, icon('add'), '继续添加')));
  if (busy) return [thumbs, el('div', { style: { height: '18px' } }), work('AI 正在认题目', 'find', d.pages.length > 2 ? '一般半分钟左右' : '一般 10～30 秒', () => act('stop', { id: d.id })), ghosts(new Array(Math.min(4, 1 + d.pages.length)).fill(1), true)];
  if (failed) return [thumbs, el('div', { style: { height: '18px' } }), failBox('没认成', j.error, button('再试一次', { kind: 'secondary', icon: 'refresh', onClick: () => act('find', { id: d.id }) }))];
  if (d.state === 'none') return [thumbs, el('div', { style: { height: '18px' } }), el('div', { class: 'fail amber' }, icon('warn'), el('div', { class: 'grow' }, el('b', { text: '没认出题目' }), d.note || '换一张清楚点的图试试'), button('再认一次', { kind: 'secondary', icon: 'refresh', onClick: () => act('find', { id: d.id }) }))];
  if (d.state !== 'choose') return [thumbs, el('div', { class: 'btn-row' }, button('认题目', { kind: 'primary', size: 'lg', icon: 'sparkle', onClick: () => act('find', { id: d.id }) }))];
  // 选要改哪道
  const spots = (f, on) => {
    for (const s of thumbs.querySelectorAll('.spot')) s.remove();
    if (on) for (const sp of f.spots) {
      const t = thumbs.querySelectorAll('.thumb[data-f]')[sp.page - 1], [l, top, r, b] = sp.rect;
      if (t) { const m = el('i', { class: 'spot', style: { left: l * 100 + '%', top: top * 100 + '%', width: (r - l) * 100 + '%', height: (b - top) * 100 + '%' } }); t.append(m); requestAnimationFrame(() => m.classList.add('on')); }
    }
  };
  const btn = button('', { kind: 'primary', size: 'lg', icon: 'check', id: 'g-pick', onClick: async () => {
    const r = await act('pick', { id: d.id, idx: [...S.picks] });
    if (r.ids && r.ids.length) { S.picks = new Set(); go(r.ids[0]); }
  } });
  const paint = () => { const n = S.picks.size; setButton(btn, n > 1 ? '就改这 ' + n + ' 道' : n ? '就改这道' : '先选要改的题', 'check'); btn.disabled = !n; };
  const cards = el('div', { class: 'picks', id: 'g-picks' }, ...d.found.map((f, i) => {
    const off = /选择|判断/.test(f.type) || !!f.made;
    const b = el('button', { class: 'pickq' + (S.picks.has(i) ? ' on' : ''), type: 'button', disabled: off, style: { animationDelay: i * 0.03 + 's' }, on: {
      click: () => { if (S.picks.has(i)) S.picks.delete(i); else S.picks.add(i); b.classList.toggle('on', S.picks.has(i)); paint(); }, mouseenter: () => spots(f, true), mouseleave: () => spots(f, false) } },
    el('span', { class: 'box' }, icon('check')), el('span', { class: 'grow' }, el('span', { class: 'pq1' }, el('b', { text: f.no || '没有题号' }), el('span', { text: f.type + (f.full ? ' · ' + fmt(f.full) + ' 分' : '') })),
      el('div', { class: 'pq2', text: f.made ? '已经选过了' : off ? '答题卡会自动判，不用放' : f.brief })));
    return b;
  }));
  paint();
  return [thumbs, el('div', { class: 'lab' }, '你要改哪道？', el('small', { text: '可以选几道' })), cards, el('div', { class: 'go' }, btn)];
}
const refind = async d => { const v = await api('desk/view', { site: S.site, id: d.id, since: '' }); if (v.it && v.it.state !== 'new') act('find', { id: d.id }); };

// ---------- 第一步：题目 ----------
function step1Q() {
  const q = S.q, j = S.jobs.text || {}, busy = j.state === 'working', failed = j.state === 'failed', has = !!(q.text || q.pages.length);
  const auto = !(q.kind && !q.problems.some(p => p[0] === 'text' || p[0] === 'full')) || (S.open[foldKey(1)] === undefined && !q.kind);
  const open = S.open[foldKey(1)] !== undefined ? S.open[foldKey(1)] : busy || failed || auto || typingIn(1);      // 正在改字：别自己收起来
  const sub = busy ? 'AI 正在把题目抄成文字' : open ? (q.pages.length || q.draft ? 'AI 认出来的，不对的地方直接改' : '批改的时候，题目会一起给 AI 看') : [q.label, q.full ? fmt(q.full) + ' 分' : '', q.exam, gist(q.text)].filter(Boolean).join(' · ');
  step(1, { state: has && q.full ? 'done' : 'now', title: '题目', sub, busy, fold: true, open, key: JSON.stringify(['q', q.id, j.state, j.error]), k: S.k1,
    actsKey: q.id, acts: () => { const b = button('', { kind: 'ghost', size: 'sm', icon: 'more', title: '更多', onClick: () => questionMenu(b) }); return [b]; }, body: () => questionBody(q, busy, failed, j) });
}
function questionMenu(anchor) {
  const q = S.q;
  pop(anchor, [
    q.pages.length ? item('refresh', '请 AI 重新抄一遍题目', () => act('text', { id: q.id }), '', '现在的文字会被换掉') : null,
    q.counts.graded ? item('report', '看这道题的阅卷日志', () => ctx.go('logs', { focus: { group: q.id } }), '', '已改 ' + q.counts.graded + ' 份') : null,
    item('folder_open', '换成别的题目图', () => chooseFiles('replace'), '', '题目的图换掉，文字重新抄'),
    item('down', q.archived ? '放回来' : '收起来', () => archive(q, !q.archived), '', q.archived ? '重新出现在上面一排' : '不在上面一排显示，日志都在'),
    el('div', { class: 'pop-sep' }), item('trash', '删掉这道题', () => removeQ(q), 'bad')].filter(Boolean), 'right');
}
async function archive(q, to) {
  save({ archived: to });
  await flush();
  if (to) leave();
}
// 这道题收起来、删掉了：换到别的题
function leave() {
  go('');
  S.adding = false;
  S.sig = '';
  pull();
}
async function removeQ(q) {
  const on = S.st.services[S.site].state === 'on' && (S.qs.find(x => x.id === q.id) || {}).active;
  if (on) return informBox({ title: '正在用这道题阅卷', message: '先点下面的「停止」，再来删。', kind: 'warn' });
  if (!await confirmBox({ title: '删掉「' + q.label + '」？', message: '题目、答案和给分表会从这台电脑上删掉，找不回来。\n已经批过的阅卷日志还在，不受影响。', ok: '删掉', danger: true })) return;
  S.dirty = null;
  await api('desk/remove', { id: q.id });
  toast('已经删掉「' + q.label + '」');
  leave();
}
function fact(label, cls, key, width, opts = {}) {
  const q = S.q, t = el('input', { class: cls, spellcheck: 'false', maxlength: opts.max || 60, placeholder: opts.ph || '', inputmode: opts.num ? 'decimal' : null, id: 'g-' + key });
  t.value = opts.num ? (q[key] ? fmt(q[key]) : '') : q[key] || '';
  const bad = () => t.classList.toggle('miss', !!opts.num && !(Number(t.value) > 0));
  bad();
  t.addEventListener('input', () => { bad(); save({ [key]: opts.num ? (Number(t.value) > 0 ? Number(t.value) : null) : t.value }); paintTotal(); });
  t.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) t.blur(); });
  return el('label', { class: 'fact' }, el('span', { text: label }), t, opts.tail ? el('span', { text: opts.tail }) : null);
}
function questionBody(q, busy, failed, j) {
  const facts = el('div', { class: 'facts' }, fact('题号', 'no', 'no', 0, { max: 20, ph: '17' }), fact('满分', 'full', 'full', 0, { num: true, max: 6, tail: '分' }), fact('哪场考试', 'exam', 'exam', 0, { ph: '高一期中（日志按它分开）' }));
  const view = i => viewImages(pagesOf(q.id, q.pages), i, { title: q.label + '的题目' });
  const orig = q.pages.length ? el('div', { class: 'orig' }, ...q.pages.slice(0, 2).map((p, i) => el('figure', { on: { click: () => view(i) } }, el('img', { src: qimgUrl(q.id, p.f, 700), alt: '', draggable: 'false' }),
    el('div', { class: 'fa' }, q.draft && q.draft_pages.length ? el('button', { class: 'pillbtn', type: 'button', on: { click: e => { e.stopPropagation(); recrop(q, i, p); } } }, icon('crop'), '调整范围') : null, q.pages.length > 2 && i === 1 ? el('span', { class: 'pillbtn', text: '一共 ' + q.pages.length + ' 张' }) : null)))) : null;
  const out = [facts];
  if (failed) out.push(failBox('题目没抄成', j.error, button('再试一次', { kind: 'secondary', icon: 'refresh', onClick: () => act('text', { id: q.id }) })), el('div', { style: { height: '14px' } }));
  if (busy) return [...out, el('div', { class: 'two' + (orig ? '' : ' solo') }, el('div', {}, work('AI 正在把题目抄成文字', 'text', '一般 20～30 秒', () => act('stop', { id: q.id })), ghosts([62, 96, 91, 98, 74, 88])), orig)];
  const ta = el('textarea', { class: 'ta', spellcheck: 'false', id: 'g-text', placeholder: '题目写在这里：题干、材料、每个小问和分值。也可以直接把截图拖进来。' });
  ta.value = q.text;
  ta.addEventListener('input', () => save({ text: ta.value }));
  if (!orig) grow(ta);
  out.push(el('div', { class: 'two' + (orig ? '' : ' solo') }, ta, orig));
  if (q.told && !q.kind) out.push(el('div', { class: 'tip amber', style: { marginTop: '14px' } }, icon('warn'), el('div', { class: 'grow' }, 'AI 看不太清的地方：' + q.told), el('button', { class: 'tx', type: 'button', title: '知道了', on: { click: e => { e.currentTarget.parentElement.remove(); save({ told: '' }); } } }, icon('close'))));
  return out;
}
async function recrop(q, k, p) {
  const r = await cropDialog(pagesOf(q.draft, q.draft_pages), p);
  if (r) act('recrop', { id: q.id, k, f: r.f, rect: r.rect });
}

// ---------- 第二步：答案和给分表 ----------
const hasTable = q => (q.kind === 'levels' ? q.levels.length : q.rows.length) > 0;
function step2Q() {
  const q = S.q, j = S.jobs.table || {}, busy = j.state === 'working', up = S.up && S.up.slot === 'answer', failed = j.state === 'failed', t = hasTable(q);
  const bad = q.problems.filter(p => p[0] === 'rows' || p[0] === 'sum'), done = t && !bad.length && !busy;
  const open = S.open[foldKey(2)] !== undefined ? S.open[foldKey(2)] : !(done && q.counts.graded) || typingIn(2);
  const n = q.kind === 'levels' ? q.levels.length + ' 个档次' : q.rows.length + (q.kind === 'blanks' ? ' 个空' : ' 个给分点');
  const sub = busy ? (q.answer.pages.length || q.answer.text ? 'AI 正在按你放的答案整理' : 'AI 正在做题、拟答案') : !t ? '和题目一样放进来，AI 整理成一张给分表，你核对、修改'
    : open ? (q.answer.by === 'ai' ? 'AI 自己拟的，请逐条核对，每一格都能改' : 'AI 按你放的答案整理的，每一格都能改') : n + (q.kind === 'levels' ? '' : '，合计 ' + fmt(q.total) + ' 分') + (q.rules.length ? '，补充了 ' + q.rules.length + ' 条规则' : '') + (bad.length ? ' · ' + bad[0][1] : '');
  step(2, { state: done ? 'done' : 'now', title: t ? '答案和给分表' : '放答案和评分细则', sub, busy: busy || up, fold: t && !busy, open, key: JSON.stringify(['t', q.id, j.state, j.error, up, t, q.kind]), k: S.k2,
    actsKey: [q.id, t, busy], acts: () => (t && !busy ? [button('换一份答案', { kind: 'ghost', size: 'sm', icon: 'upload', id: 'g-reans', onClick: e => answerMenu(e.currentTarget) })] : []), body: () => answerBody(q, busy, up, failed, j, t) });
  paintTotal();
}
function answerMenu(anchor) {
  const q = S.q;
  pop(anchor, [item('folder_open', '选别的答案文件', () => chooseFiles('reanswer'), '', '给分表按新的重新整理'), item('edit', '自己打字', () => typeBox('answer')), item('refresh', '照现在的答案再整理一遍', () => remake({})), item('sparkle', '让 AI 自己拟一份', () => remake({ blank: true }))]
    .slice(0, q.answer.pages.length || q.answer.text ? 4 : 2).concat(q.answer.pages.length || q.answer.text ? [] : [item('sparkle', '让 AI 自己拟一份', () => remake({ blank: true }))]), 'right');
}
async function remake(opts) {
  if (hasTable(S.q) && !await confirmBox({ title: '重新整理给分表？', message: '现在这张表（包括你改过的字、补充的规则）会被新的换掉。', ok: '重新整理' })) return;
  act('table', { id: S.q.id, ...opts });
}
function answerDrop(q) {
  const opt = (ic, b, s, fn, id) => el('button', { class: 'optcard', type: 'button', id, on: { click: fn } }, el('span', { class: 'o-ic' }, icon(ic)), el('span', { class: 'grow' }, el('b', { text: b }), el('small', { text: s })));
  return [el('div', { class: 'drop slim', data: { slot: 'answer' } }, el('div', { class: 'd-ic' }, icon('upload')), el('div', { class: 'grow' }, el('div', { class: 'd1' }, '把参考答案、评分细则拖到这里，或者 ', kbd('Ctrl'), ' ', kbd('V'), ' 粘贴'),
    el('div', { class: 'd2', text: '整份答案也行，AI 只取' + (q.no ? '第 ' + q.no + ' 题' : '这道题') + '的' })), el('div', { class: 'btn-row' }, button('选择文件', { kind: 'primary', icon: 'folder_open', id: 'g-ans', onClick: () => chooseFiles('answer') }))),
  el('div', { class: 'optcards' }, opt('edit', '自己打字', '把答案、怎么给分写成几句话', () => typeBox('answer'), 'g-ans-type'), opt('sparkle', '没有答案，让 AI 先拟一份', 'AI 先做一遍题，拟好了你来核对', () => act('table', { id: q.id, blank: true }), 'g-ans-ai'))];
}
function answerBody(q, busy, up, failed, j, t) {
  if (up) return uploading();
  if (busy) return [work(q.answer.pages.length || q.answer.text ? 'AI 正在整理给分表' : 'AI 正在做这道题，拟一份答案', 'table', '一般半分钟左右，长的题一分钟', () => act('stop', { id: q.id })), ghosts([34, 100, 100, 100, 46])];
  const out = [];
  if (failed) out.push(failBox('没整理成', j.error, button('再试一次', { kind: 'secondary', icon: 'refresh', onClick: () => act('table', { id: q.id, blank: !(q.answer.pages.length || q.answer.text) }) })), el('div', { style: { height: '14px' } }));
  if (!t) return [...out, ...answerDrop(q)];
  return [...out, ...tableParts(q)];
}
function tableParts(q) {
  const out = [];
  if (q.told) out.push(el('div', { class: 'tip amber' }, icon('bulb'), el('div', { class: 'grow' }, q.told), el('button', { class: 'tx', type: 'button', title: '知道了', on: { click: e => { e.currentTarget.parentElement.remove(); save({ told: '' }); } } }, icon('close'))));
  const table = buildTable(q, save, paintTotal);
  table.id = 'g-table';
  const kindBtn = el('button', { class: 'kindbtn', type: 'button', id: 'g-kind', title: '这道题怎么批，由 AI 判断；不对可以换', on: { click: () => pop(kindBtn, Object.entries(KIND).map(([k, [n, s]]) => el('button', { class: 'pop-i' + (k === q.kind ? ' on' : ''), type: 'button', on: { click: () => { closePop(); if (k !== q.kind) changeKind(k); } } }, el('span', { class: 'grow' }, el('b', { text: n }), el('small', { text: s })), icon('check', 'ck'))), 'right') } }, KIND[q.kind][0], icon('down'));
  const src = el('div', { class: 'srcs' }, ...q.answer.pages.slice(0, 4).map((p, i) => el('button', { class: 's-im', type: 'button', title: '看你放的答案', on: { click: () => viewImages(pagesOf(q.id, q.answer.pages), i, { title: '你放的答案' }) } }, el('img', { src: qimgUrl(q.id, p.f, 120), alt: '' }))),
    q.answer.text ? el('a', { class: 'link', text: q.answer.by === 'ai' ? '看 AI 拟的答案' : '看参考答案', on: { click: () => typeBox('look') } }) : null);
  out.push(el('div', { class: 'gbar', style: q.told ? {} : { marginTop: '2px' } }, el('b', { text: q.kind === 'levels' ? '评分标准' : '给分表' }), el('span', { class: 'grow' }), src, kindBtn), table);
  R.total = el('span', { class: 'pill', id: 'g-total' });
  R.roundBox = el('div', { class: 'srcs' });
  out.push(el('div', { class: 'gfoot' }, button(q.kind === 'levels' ? '加一档' : q.kind === 'blanks' ? '加一个空' : '加一行', { kind: 'secondary', size: 'sm', icon: 'add', id: 'g-addrow', onClick: () => table._add() }), el('span', { class: 'grow' }), R.roundBox, R.total));
  if (q.kind === 'levels') out.push(el('div', { class: 'lab' }, '加分、扣分', el('small', { text: '打开的由程序算，AI 只管看内容' })), essayBox(q, save));
  if (q.rules.length) {
    const box = el('div', { class: 'rules', id: 'g-rules' });
    const draw = () => box.replaceChildren(...q.rules.map(r => {
      const t = el('textarea', { class: 'gi', rows: '1', spellcheck: 'false' });
      t.value = r.text;
      grow(t);
      t.addEventListener('input', () => { r.text = t.value; save({ rules: q.rules }); });
      return el('div', { class: 'rule' }, icon('sparkle'), el('div', { class: 'grow' }, t), el('button', { class: 'xbtn', type: 'button', title: '不要这条', on: { click: () => { q.rules.splice(q.rules.indexOf(r), 1); draw(); save({ rules: q.rules }); } } }, icon('trash')));
    }));
    draw();
    out.push(el('div', { class: 'lab' }, '看过几份以后补充的规则', el('small', { text: '和上面不一致的，以这里为准' })), box);
  }
  const extra = el('textarea', { class: 'ta', id: 'g-extra', spellcheck: 'false', placeholder: '比如：意思对就给分，不抠字眼；史实写错的那一点不给分；缺单位扣 1 分；写成“有同有异”的停下来让我看。' });
  extra.value = q.extra;
  grow(extra);
  extra.addEventListener('input', () => save({ extra: extra.value }));
  out.push(el('div', { class: 'lab' }, '还有什么要求', el('small', { text: '可以不写，整道题都按它来' })), extra);
  return out;
}
async function changeKind(k) {
  if (!await confirmBox({ title: '换成「' + KIND[k][0] + '」？', message: 'AI 会按这种批法重新整理给分表，现在这张表（包括你改过的字）会被换掉。', ok: '换' })) return;
  act('table', { id: S.q.id, kind: k, blank: !(S.q.answer.pages.length || S.q.answer.text) });
}
// 合计对不对得上：不等后台，界面上先算
function paintTotal() {
  const q = S.q;
  if (!q || !R.total || !R.total.isConnected) return;
  const rows = q.kind === 'levels' ? q.levels : q.rows, t = q.kind === 'levels' ? Math.max(0, ...rows.map(r => r.max)) : Math.round(rows.reduce((a, r) => a + (r.score || 0), 0) * 100) / 100, full = q.full;
  const what = q.kind === 'levels' ? '最高 ' + fmt(t) + ' 分' : '合计 ' + fmt(t) + ' 分';
  setClass(R.total, 'pill ' + (!full ? 'off' : t === full ? 'ok' : 'warn'));
  swap(R.total, what + (!full ? '，满分还没填' : t === full ? '，和满分一致' : t < full ? '，比满分 ' + fmt(full) + ' 分少 ' + fmt(Math.round((full - t) * 100) / 100) : '，比满分 ' + fmt(full) + ' 分多 ' + fmt(Math.round((t - full) * 100) / 100)));
  const half = q.kind === 'points' && q.rows.some(r => r.score % 1), one = q.step >= 1;
  when(R.roundBox, [half, one, q.round], () => {
    R.roundBox.replaceChildren();
    if (!half) return;
    const cur = q.round && !(one && q.round === 'half') ? q.round : one ? 'floor' : 'half', opts = [['floor', '舍去'], ['round', '四舍五入']].concat(one ? [] : [['half', '保留']]);
    R.roundBox.append('合计有半分时', el('div', { class: 'chips', style: { margin: 0 } }, ...opts.map(([k, n]) => el('button', { class: 'chip' + (k === cur ? ' active' : ''), type: 'button', text: n, on: { click: () => { save({ round: k }); R.roundBox._key = null; paintTotal(); } } }))));
  });
}

// ---------- 第三步：开始阅卷 ----------
function step3Q() {
  const q = S.q, s = S.st.services[S.site], mine = (S.qs.find(x => x.id === q.id) || {}).active, on = s.state === 'on' && mine, ready = !q.problems.length;
  const c = q.counts, p = ctx.platform(S.site);
  const started = on || c.graded > 0;
  step(3, { state: !hasTable(q) ? 'later' : on ? 'now' : 'now', title: '开始阅卷', sub: !hasTable(q) ? '先少改几份看看准不准，再回来完善规则' : !ready ? '上面还有没填好的' : on ? (c.graded < 5 ? '先用半自动看几份，准了再换全自动' : '改过分的会列在下面，随时可以让 AI 补规则') : started ? '没有在阅卷，规则随时可以改' : '先少改几份看看准不准，再回来完善规则', open: !!hasTable(q),
    key: JSON.stringify(['s', q.id]), body: () => [el('div', { id: 'g-s3a' }), el('div', { id: 'g-s3b' }), el('div', { id: 'g-s3c' })] });
  if (!hasTable(q)) return;
  const making = (S.jobs.table || {}).state === 'working';
  const A = R.fs[2].body.querySelector('#g-s3a'), B = R.fs[2].body.querySelector('#g-s3b'), C = R.fs[2].body.querySelector('#g-s3c');
  const panel = S.st.panel || {}, other = S.qs.find(x => x.active && x.id !== q.id);
  when(A, [s.state, s.detail, mine, q.problems, panel.on, started, other && other.label, p.name, c.graded > 0, making], () => A.replaceChildren(...startParts(q, s, mine, on, ready, p, panel, other, c, making)));
  when(B, [c, on], () => B.replaceChildren(...(c.graded ? statParts(q, c, on) : [])));
  learn(C, q);
}
function startParts(q, s, mine, on, ready, p, panel, other, c, making) {
  const start = (text, ic = 'play') => button(text, { kind: 'primary', size: 'xl', icon: ic, id: 'g-start', onClick: () => startUp(q) });
  if (on) {
    const linked = panel.on, stop = button('停止', { kind: 'danger', icon: 'stop', id: 'g-stop', onClick: stopIt });
    return [el('div', { class: 'live' + (linked ? '' : ' wait'), id: 'g-live' }, el('span', { class: 'dot ' + (linked ? 'on' : 'wait') }),
      el('div', { class: 'grow' }, el('b', { text: linked ? '正在' + p.name + '上批 ' + q.label : '已经启动，等你打开' + p.name + '的阅卷网页' }),
        el('small', { text: linked ? '阅卷面板在网页上：点「开始」就批。这个窗口别关，可以最小化' : '已经打开的，在网页上按 F5 刷新一下，页面上会出现 AI 阅卷面板' })),
      linked ? null : button('打开' + p.name, { kind: 'secondary', icon: 'external', id: 'g-open', onClick: () => act('open_site', {}) }), stop)];
  }
  if (making) return [el('div', { class: 'tip' }, icon('info'), el('div', { text: '给分表正在重新整理，整理好再开始。' }))];
  if (!ready) return [el('div', { class: 'tip amber' }, icon('warn'), el('div', { class: 'grow' }, el('b', { text: '还不能开始：' }), q.problems.map(x => x[1]).join('；')))];
  const out = [];
  if (['busy', 'error', 'stale'].includes(s.state)) out.push(el('div', { class: 'fail amber' }, icon('warn'), el('div', { class: 'grow' }, el('b', { text: s.chip[1] }), s.detail), s.state === 'stale' ? button('替换并启动', { kind: 'secondary', icon: 'refresh', id: 'g-stale', onClick: () => startUp(q) }) : null), el('div', { style: { height: '14px' } }));
  if (!c.graded) out.push(el('div', { class: 'tip' }, icon('info'), el('div', {}, '建议', el('b', { text: '先用半自动改 5～10 份' }), '：AI 给出分数和理由，你看对不对，不对就改成你的分数再提交。改完回到这一页，软件会把你改过的几份列出来，', el('b', { text: '帮你把规则补完整' }), '，然后就可以放心批了。')));
  if (s.state === 'on' && other) return [...out, el('div', { class: 'go', style: out.length ? {} : { marginTop: 0 } }, start('改用这道题批', 'check'), el('div', { class: 'hint', text: '现在' + p.name + '上用的是 ' + other.label + '。换过来以后，在阅卷网页上进到这道题就行' }))];
  const b = start(s.state === 'starting' ? '正在启动' : c.graded ? '启动，接着批' : '启动');
  if (s.state === 'starting') { b.classList.add('loading'); }
  return [...out, el('div', { class: 'go', style: out.length ? {} : { marginTop: 0 } }, b, el('div', { class: 'hint', text: '启动以后，到' + p.name + '的阅卷网页上批：网页上会出现面板，自动用这道题' }))];
}
async function startUp(q) {
  await flush();
  const r = await api('desk/start', { id: q.id });
  await ctx.handle(r, confirmed => api('service/replace', { key: S.site, confirmed }));
  S.sig = '';
  pull();
}
async function stopIt() {
  const r = await api('service/toggle', { key: S.site });
  await ctx.handle(r);
  S.sig = '';
  pull();
}
function statParts(q, c, on) {
  const s = (cls, t, n) => el('div', { class: 'stat3 ' + cls + (n ? '' : ' zero') }, el('span', { text: t }), el('b', {}, String(n), el('small', { text: '份' })));
  const sure = c.same + c.changed, k = sure ? Math.round(c.same * 100 / sure) : 0;
  const out = [el('div', { class: 'stats3', style: on ? {} : { marginTop: '18px' } }, s('', '已经改了', c.graded), s('same', '你没改 AI 的分', c.same), s('diff', '你改过分的', c.changed))];
  if (sure) out.push(el('div', { class: 'agree' }, el('div', { class: 'track' }, el('i', { class: 'g', style: { width: k + '%' } }), el('i', { class: 'a', style: { width: 100 - k + '%' } })), el('span', { class: 'num', text: k + '% 和你给的一样' })));
  return out;
}
// 看过几份以后：改过分的、归纳规则、试新规则
function learn(C, q) {
  const ch = q.changed || [], sg = q.suggest, rt = q.retry, jr = S.jobs.rules || {}, jt = S.jobs.retry || {}, c = q.counts;
  for (const x of ch) if (!S.chosen.has(x.id)) S.chosen.set(x.id, true);
  if (!C.firstChild) C.append(el('div'), el('div'), el('div'));
  const [C1, C2, C3] = C.children, work1 = jr.state === 'working';
  when(C1, [q.id, jr.state, jr.error, work1 ? 0 : sg ? sg : ch.map(x => [x.id, x.ai, x.final])], () => keepFocus(C1, () => {
    for (const t of C1.querySelectorAll('[data-paper]')) { const x = ch.find(y => y.id === t.dataset.paper); if (x) x.note = t.value; }      // 正在写的原因：别被刷掉
    const out = [];
    if (work1) out.push(el('div', { style: { height: '18px' } }), work('AI 正在对照你改过的几份，归纳规则', 'rules', '一般半分钟到一分钟', () => act('stop', { id: q.id })));
    else {
      if (jr.state === 'failed') out.push(el('div', { style: { height: '18px' } }), failBox('没归纳成', jr.error, button('知道了', { kind: 'secondary', onClick: () => act('ok', { id: q.id, kind: 'rules' }) })));
      if (sg) out.push(el('div', { style: { height: '18px' } }), suggestBox(q, sg));
      else if (ch.length) out.push(...changedParts(q, ch));
    }
    C1.replaceChildren(...out);
  }));
  when(C2, [q.id, rt, jt.state, jt.error], () => C2.replaceChildren(...(rt ? retryParts(q, rt, jt) : [])));
  const quiet = !sg && !ch.length && !rt && !work1;
  when(C3, [q.id, quiet, c.graded, c.same, c.changed], () => {
    const out = [];
    if (quiet && c.graded >= 5) {
      const sure = c.same + c.changed, ok = sure >= 5 && c.same / sure >= 0.8;
      out.push(el('div', { class: 'tip' + (ok ? ' green' : ''), style: { marginTop: '16px' } }, icon(ok ? 'check' : 'info'), el('div', {}, ok ? ['AI 给的和你给的差不多了，', el('b', { text: '可以在阅卷面板上换成全自动' }), '。全自动时拿不准的卷子还是会停下来等你。'] : '再用半自动看几份，改过分的会列在这里。')));
    } else if (quiet && c.graded > 0) out.push(el('div', { class: 'tip', style: { marginTop: '16px' } }, icon('info'), el('div', {}, '再用半自动看几份。你改了 AI 的分，那几份会列在这里，软件帮你把规则补完整。')));
    C3.replaceChildren(...out);
  });
}
function changedParts(q, ch) {
  const btn = button('', { kind: 'primary', icon: 'sparkle', id: 'g-learn', onClick: () => act('suggest', { id: q.id, papers: ch.filter(x => S.chosen.get(x.id)).map(x => x.id) }) });
  const paint = () => { const n = ch.filter(x => S.chosen.get(x.id)).length; setButton(btn, n ? '让 AI 把这 ' + n + ' 份归纳成规则' : '先勾上要归纳的', 'sparkle'); btn.disabled = !n; };
  const list = el('div', { class: 'chg', id: 'g-changed' }, ...ch.map(x => {
    const row = el('div', { class: 'chg-r' + (S.chosen.get(x.id) ? ' on' : '') });
    const note = el('input', { class: 'mini', placeholder: '为什么这么给？（可以不写）', maxlength: '300', spellcheck: 'false', data: { paper: x.id } });
    note.value = x.note;
    let t = 0;
    note.addEventListener('input', () => { x.note = note.value; clearTimeout(t); t = setTimeout(() => api('desk/note', { id: q.id, paper: x.id, text: note.value }), 400); });
    note.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) note.blur(); });
    row.append(el('button', { class: 'box', type: 'button', title: '让 AI 学这一份', on: { click: () => { S.chosen.set(x.id, !S.chosen.get(x.id)); row.classList.toggle('on', S.chosen.get(x.id)); paint(); } } }, icon('check')),
      x.images ? el('button', { class: 'pic', type: 'button', title: '看这一份', on: { click: () => paper(q, x) } }, el('img', { src: imgUrl(S.site, x.id, 0, '') + '&w=220', alt: '', loading: 'lazy' })) : el('span'),
      el('span', { class: 'nn', text: '第 ' + (x.n || '?') + ' 份' }), el('div', { class: 'ar' }, el('span', {}, el('small', { text: 'AI' }), el('b', { text: fmt(x.ai) })), icon('forward'), el('span', { class: 'me' }, el('small', { text: '你' }), el('b', { text: fmt(x.final) }))),
      el('div', { class: 'why', text: why(q, x), title: why(q, x) }), note);
    return row;
  }));
  paint();
  return [el('div', { class: 'lab' }, '你改过分的', el('small', { text: '软件帮你对照这几份，把规则补完整；写一句原因会更准' })), list, el('div', { class: 'go' }, btn, el('div', { class: 'hint' }, el('a', { class: 'link', text: '这几份不用管', on: { click: () => act('dismiss_all', { id: q.id, papers: ch.map(x => x.id) }) } })))];
}
function why(q, x) {
  if (x.review && x.ai == null) return x.review;
  const rs = x.rows.filter(r => r.why && (x.ai > x.final ? r.got > 0 : r.got < r.full));
  return rs.length ? rs.slice(0, 2).map(r => (r.part ? r.part + ' ' : '') + r.why.trim().replace(/[。；;，,.]+$/, '')).join('；') : x.comment || (x.ai > x.final ? 'AI 给高了' : 'AI 给低了');
}
async function paper(q, x) {
  const d = await api('desk/paper', { id: q.id, paper: x.id });
  if (!d.ok) return toast(d.error, 'bad');
  const full = r => { const x = q.rows.find(y => y.id === r.id); return (x && (x.what || x.answers.join('；'))) || r.what || ''; };
  const side = el('div', {}, el('h3', {}, '第 ' + (d.n || '?') + ' 份', el('span', { style: { fontSize: '14px', fontWeight: 400, color: 'var(--text-2)' }, text: 'AI ' + fmt(d.ai) + ' 分，你给 ' + fmt(d.final) + ' 分' })),
    d.review ? el('div', { class: 'tip amber', style: { marginBottom: '12px' } }, icon('warn'), el('div', { text: d.review })) : null,
    d.rows.length ? el('div', { class: 'pts' }, ...d.rows.map(r => { const blank = q.kind === 'blanks'; return ptRow({ n: r.part, what: full(r), read: r.read || '', got: r.got, full: r.full, blank, why: [blank && full(r) ? '标准答案：' + full(r) : '', r.why || ''].filter(Boolean).join('\n') }, true); })) : null,
    d.comment ? [el('h4', { text: 'AI 的评语' }), el('div', { text: d.comment })] : null, d.text ? [el('h4', { text: 'AI 抄下来的作答' }), el('div', { style: { whiteSpace: 'pre-wrap' }, text: d.text })] : null);
  viewImages(Array.from({ length: d.images }, (_, i) => ({ url: imgUrl(S.site, x.id, i, ''), name: '第 ' + (d.n || '?') + ' 份' })), 0, { side });
}
function suggestBox(q, sg) {
  const list = sg.items.map(x => ({ ...x }));
  const where = x => { if (!x.row) return '整道题'; const i = q.rows.findIndex(r => r.id === x.row); return i < 0 ? '整道题' : q.rows[i].part || '第 ' + (i + 1) + ' 行'; };
  const add = button('', { kind: 'primary', icon: 'check', id: 'g-apply', onClick: () => act('apply', { id: q.id, items: list.filter(x => x.on).map(x => ({ row: x.row, text: x.text })) }).then(r => { if (r.ok) { toast('加好了，后面的卷子按新规则批'); S.open[foldKey(2)] = undefined; } }) });
  const paint = () => { const n = list.filter(x => x.on && x.text.trim()).length; setButton(add, n ? '加进规则' + (n < list.length ? '（' + n + ' 条）' : '') : '先勾上要加的', 'check'); add.disabled = !n; };
  if (!list.length) return el('div', { class: 'sug' }, el('h4', {}, icon('bulb'), 'AI 没看出规律'), el('div', { class: 'sg-s', text: '这 ' + sg.n.length + ' 份看不出你为什么这样改。写一句原因再归纳，或者直接在上面的给分表里改。' }), el('div', { class: 'btn-row', style: { marginTop: 0 } }, button('知道了', { kind: 'secondary', onClick: () => act('dismiss', { id: q.id }) })));
  const rows = list.map(x => {
    const t = el('textarea', { class: 'gi', rows: '1', spellcheck: 'false' }), row = el('div', { class: 'sg-i' + (x.on ? ' on' : '') });
    t.value = x.text;
    grow(t);
    t.addEventListener('input', () => { x.text = t.value; paint(); });
    row.append(el('button', { class: 'box', type: 'button', on: { click: () => { x.on = !x.on; row.classList.toggle('on', x.on); paint(); } } }, icon('check')), el('span', { class: 'where', text: where(x) }), el('div', { class: 'grow' }, t));
    return row;
  });
  paint();
  return el('div', { class: 'sug', id: 'g-sug' }, el('h4', {}, icon('sparkle'), '根据第 ' + sg.n.slice().sort((a, b) => a - b).join('、') + ' 份，建议把规则改成这样'), el('div', { class: 'sg-s', text: '不对的可以直接改字，不想要的去掉勾。' }), ...rows,
    el('div', { class: 'btn-row' }, add, button('不用', { kind: 'secondary', id: 'g-dismiss', onClick: () => act('dismiss', { id: q.id }) }), el('span', { style: { color: 'var(--text-2)', fontSize: '13px' }, text: '加进去以后，后面的卷子按新规则批' })));
}
function retryParts(q, rt, jt) {
  if (jt.state === 'failed') return [el('div', { style: { height: '16px' } }), failBox('没试成', jt.error, button('再试一次', { kind: 'secondary', icon: 'refresh', onClick: () => act('retry', { id: q.id }) }), button('不试了', { kind: 'secondary', onClick: () => act('retry', { id: q.id, skip: true }) }))];
  if (rt.state === 'ask' && jt.state !== 'working') {
    return [el('div', { class: 'tip green', style: { marginTop: '16px', alignItems: 'center' } }, icon('check'), el('div', { class: 'grow' }, el('b', { text: '规则加好了。' }), '要不要拿你改过的 ' + rt.ids.length + ' 份按新规则再批一遍，看看对不对得上？只是试，不动网站上的分数。'),
      button('试一下', { kind: 'primary', size: 'sm', id: 'g-try', onClick: () => act('retry', { id: q.id }) }), button('不用', { kind: 'ghost', size: 'sm', onClick: () => act('retry', { id: q.id, skip: true }) }))];
  }
  const same = rt.items.filter(x => x.new === x.final).length, left = rt.items.length - same, done = rt.state === 'done' && jt.state !== 'working';
  return [el('div', { class: 'lab' }, '按新规则再批一遍', el('small', { text: done ? (rt.items.length ? rt.items.length + ' 份里有 ' + same + ' 份和你给的一样了' : '这几份的答题图找不到了，试不了') : '' }), ),
    done ? null : work('正在按新规则批', 'retry', '', () => act('stop', { id: q.id })),
    el('div', { class: 'tryrow' }, ...rt.items.map(x => el('div', { class: 'tryc ' + (x.new === x.final ? 'ok' : 'bad') }, el('b', { text: '第 ' + x.n + ' 份' }), 'AI ', el('span', { class: 'num', text: fmt(x.old) + ' → ' + fmt(x.new) }), '，你给 ', el('span', { class: 'num', text: fmt(x.final) }), el('div', { class: 'v', text: x.new === x.final ? '和你一样了' : x.new == null ? 'AI 拿不准' : '还差 ' + fmt(Math.abs(x.new - x.final)) + ' 分' })))),
    done ? el('div', { class: 'go', style: { marginTop: '14px' } }, left ? button('还差的 ' + left + ' 份再归纳一次', { kind: 'secondary', icon: 'refresh', id: 'g-again', onClick: () => act('again', { id: q.id }) }) : null, button(left ? '先这样' : '好，知道了', { kind: left ? 'ghost' : 'secondary', id: 'g-retry-ok', onClick: () => act('retry', { id: q.id, skip: true }) })) : null].filter(Boolean);
}

// ======================= 打字 =======================
function typeBox(slot) {
  const look = slot === 'look', q = S.q;
  return openModal(close => {
    const t = el('textarea', { class: 'ta', spellcheck: 'false', style: { minHeight: '260px', maxHeight: '46vh' }, data: { autofocus: '' },
      placeholder: slot === 'question' ? '把题目写在这里：题干、材料、每个小问和分值。\n\n从别处复制的文字直接粘贴就行。' : '把参考答案、怎么给分写在这里，想怎么写就怎么写，比如：\n\n(1) 民营为主、出现专业市镇、出现雇佣关系，答到一点 2 分，最多 4 分。\n(2) 农业发展、商品经济活跃、赋役折银、白银流入、人口增长，答到一点 2 分，最多 8 分。' });
    t.value = look ? q.answer.text : slot === 'answer' && ['typed', 'teacher'].includes(q.answer.by) ? q.answer.text : '';
    t.readOnly = look;
    const ok = button(slot === 'question' ? '放进去' : '整理成给分表', { kind: 'primary', icon: 'check', onClick: () => done() });
    async function done() {
      const v = t.value.trim();
      if (!v) return toast('还没写字', 'warn');
      if (slot === 'answer' && hasTable(q) && !await confirmBox({ title: '重新整理给分表？', message: '现在这张表（包括你改过的字、补充的规则）会被新的换掉。', ok: '重新整理' })) return;
      close(v);
    }
    return { dismiss: look, box: el('div', { class: 'modal', style: { width: 'min(680px, calc(100vw - 48px))' }, role: 'dialog', tabindex: '-1' }, el('div', { style: { padding: '22px 24px 14px' } }, el('h2', { text: look ? (q.answer.by === 'ai' ? 'AI 拟的答案' : '参考答案') : slot === 'question' ? '打字放题目' : '打字放答案' }), look ? el('div', { class: 'ch-s', style: { color: 'var(--text-2)', fontSize: '13px', marginTop: '4px' }, text: '批改的时候会一起给 AI 参考' }) : null),
      el('div', { style: { padding: '0 24px 22px' } }, t), el('div', { class: 'm-foot' }, look ? button('关闭', { kind: 'primary', onClick: () => close(null) }) : button('取消', { kind: 'secondary', onClick: () => close(null) }), look ? null : ok)),
    onKey: (e, c) => { if (e.key === 'Escape') { e.preventDefault(); c(null); } else if (e.key === 'Enter' && e.ctrlKey && !look) { e.preventDefault(); done(); } } };
  }).then(v => { if (v) putText(v, slot); });
}
async function putText(text, slot) {
  if (slot === 'answer') {
    await flush();
    await api('desk/drop_answer', { id: S.q.id });
    const r = await act('paste', { site: S.site, id: S.q.id, slot: 'answer', text });
    if (r.ok) act('table', { id: S.q.id });
    return;
  }
  const r = await act('paste', { site: S.site, id: S.it && S.it.what === 'draft' ? S.it.id : '', slot: 'question', text });
  if (r.ok) { await api('desk/find', { id: r.id }); go(r.id); }
}

// ======================= 放文件：选、拖、粘贴 =======================
async function putFiles(files, slot) {
  if (!files.length) return;
  if (!S.site) return toast('先选好阅卷网站', 'warn');
  await flush();
  const q = S.q;
  if (slot === 'reanswer') {
    if (hasTable(q) && !await confirmBox({ title: '换一份答案？', message: '给分表会按新放的答案重新整理，现在这张表（包括你改过的字、补充的规则）会被换掉。', ok: '换' })) return;
    await api('desk/drop_answer', { id: q.id });
  }
  if (slot === 'replace' && q.text && !await confirmBox({ title: '换成别的题目图？', message: '题目的文字会按新的图重新抄，现在的文字会被换掉。', ok: '换' })) return;
  const ans = slot === 'answer' || slot === 'reanswer', to = ans || slot === 'replace' ? q.id : S.it && S.it.what === 'draft' ? S.it.id : '';
  if (slot === 'answer' && hasTable(q) && !await confirmBox({ title: '重新整理给分表？', message: '加上这份答案，给分表重新整理一遍，现在这张表（包括你改过的字）会被换掉。', ok: '重新整理' })) return;
  S.up = { slot: ans ? 'answer' : 'question', total: files.length, name: files[0].name };
  render();
  let id = to, good = 0;
  const errs = [], notes = [], old = slot === 'replace' ? q.pages.map(p => p.f) : [];
  for (const f of files.slice(0, 20)) {
    try {
      const r = await upload(S.site, id, ans ? 'answer' : 'question', f);
      if (r.ok) { good++; id = r.id; if (r.note) notes.push(r.note); } else { errs.push(r.error); id = r.id || id; }
    } catch (e) { errs.push(f.name + '：' + e.message); }
  }
  S.up = null;
  if (errs.length) informBox({ title: good ? '有的文件没放进来' : '没放进来', message: errs.join('\n'), kind: 'warn' });
  else if (notes.length) toast(notes.join('\n'), 'warn', 6000);
  S.sig = '';
  if (!good) return pull();
  if (slot === 'replace') { for (const f of old) await api('desk/drop_page', { id, f }); return act('text', { id }); }
  if (ans) { S.open[foldKey(2)] = undefined; return act('table', { id }); }
  await api('desk/find', { id });
  go(id);
}
// 粘贴、拖进来的东西放到哪：没有题就是题目；题还没有答案就是答案；都有了就问一句
async function route(files, text) {
  const put = slot => (files.length ? putFiles(files, slot) : putText(text, slot));
  if (!S.site) return toast('先选好阅卷网站', 'warn');
  if (!S.q) return put('question');
  if (!hasTable(S.q) && !(S.jobs.table && S.jobs.table.state === 'working')) return put('answer');
  const q = S.q, to = await openModal(close => {
    const opt = (ic, b, s, v) => el('button', { class: 'optcard', type: 'button', on: { click: () => close(v) } }, el('span', { class: 'o-ic' }, icon(ic)), el('span', { class: 'grow' }, el('b', { text: b }), el('small', { text: s })));
    return { dismiss: true, box: el('div', { class: 'modal ask', role: 'dialog', tabindex: '-1' }, el('div', { class: 'p-head' }, el('h2', { text: '这份东西放到哪？' })), el('div', { class: 'opts' }, opt('doc', '当作新的题目', '认出里面的题，选要改哪道', 'question'), opt('list', '当作' + sp(q.label) + '的答案', '给分表重新整理', 'reanswer'))),
      onKey: (e, c) => { if (e.key === 'Escape') { e.preventDefault(); c(null); } } };
  });
  if (to === 'question') { await go(''); put('question'); } else if (to) (files.length ? putFiles(files, to) : putText(text, 'answer'));
}
function onPaste(e) {
  if (!active || modalOpen() || document.querySelector('.vw')) return;
  const files = [...(e.clipboardData ? e.clipboardData.files : [])];
  if (!files.length && isTyping(e)) return;
  const text = files.length ? '' : (e.clipboardData.getData('text/plain') || '').trim();
  if (!files.length && text.length < 6) return;
  e.preventDefault();
  route(files.map((f, i) => (f.name && f.name !== 'image.png' ? f : new File([f], '截图' + (files.length > 1 ? i + 1 : '') + '.' + (f.type.split('/')[1] || 'png'), { type: f.type }))), text);
}
function initDrag() {
  let veil = null, timer = 0;
  const hide = () => { clearTimeout(timer); if (veil) { veil.remove(); veil = null; } };
  const isFile = e => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
  window.addEventListener('dragover', e => {
    if (!active || !S.site || !isFile(e) || modalOpen() || document.querySelector('.vw')) return;
    clearTimeout(timer);
    timer = setTimeout(hide, 220);                // 没有 dragover 了：拖出去了，或者松手了
    e.dataTransfer.dropEffect = 'copy';
    if (!veil) {
      const q = S.q, t = (slot, ic, b, s) => el('div', { class: 'dv-t', data: { slot } }, icon(ic), el('b', { text: b }), el('span', { text: s }));
      const two = q ? [t(hasTable(q) ? 'reanswer' : 'answer', 'list', '放到' + sp(q.label) + '的答案里', hasTable(q) ? '给分表重新整理' : 'AI 整理成给分表'), t('question', 'doc', '当作新的题目', '认出里面的题，选要改哪道')] : [t('question', 'doc', '松手，放进来', S.it ? '加到这份题目里' : 'AI 会把里面的题认出来')];
      veil = el('div', { class: 'dragveil' }, el('div', { class: 'dv' }, ...two));
      document.body.append(veil);
    }
    const over = document.elementFromPoint(e.clientX, e.clientY), box = over && over.closest('.dv-t');
    for (const b of veil.querySelectorAll('.dv-t')) b.classList.toggle('over', b === box || veil.querySelectorAll('.dv-t').length === 1);
  });
  window.addEventListener('drop', async e => {
    if (!veil) return;
    const box = veil.querySelector('.dv-t.over');
    const files = [...e.dataTransfer.files];
    hide();
    if (!box || !files.length) return;
    if (box.dataset.slot === 'question' && S.q) await go('');
    putFiles(files, box.dataset.slot);
  });
}

// ======================= 运行记录（收在最底下） =======================
function initLog(inner) {
  R.lines = el('div', { class: 'log-lines', tabindex: '0', id: 'run-log' });
  R.empty = el('div', { class: 'log-empty', text: '软件和 AI 在做什么，都会写在这里。' });
  R.lines.append(R.empty);
  R.last = el('span', { class: 'last' });
  R.rl = el('section', { class: 'card rl', id: 'g-run' },
    el('div', { class: 'rl-head', on: { click: e => { if (!e.target.closest('#run-clear')) { R.rl.classList.toggle('open'); R.lines.scrollTop = R.lines.scrollHeight; } } } }, el('h3', { text: '运行记录' }), R.last,
      button('清空', { kind: 'ghost', size: 'sm', icon: 'trash', id: 'run-clear', onClick: async () => { await api('log/clear'); R.lines.replaceChildren(R.empty); swap(R.last, ''); } }), el('button', { class: 'fs-fold', type: 'button', title: '展开 / 收起' }, icon('down'))),
    R.lines);
  inner.append(R.rl);
}
function addLines(lines) {
  if (!lines || !lines.length) return;
  const box = R.lines, atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 24;
  if (R.empty.isConnected) R.empty.remove();
  const root = ctx.boot.data_root, frag = document.createDocumentFragment();
  for (const [, stamp, tag, msg, err] of lines) {
    const p = ctx.boot.platforms.find(x => x.name === tag), text = tag === '程序' ? msg : msg.split(root).join('阅卷记录');
    frag.append(el('div', { class: 'l' + (err ? ' err' : '') }, el('span', { class: 't', text: stamp }), el('span', { class: 's', text: tag === '程序' ? '系统' : tag, style: { color: p ? p.avatar[2] : '#64748B' } }), el('span', { class: 'm', text })));
    swap(R.last, stamp + '　' + text.split('\n')[0]);
  }
  box.append(frag);
  while (box.childElementCount > 2500) box.firstElementChild.remove();
  if (atEnd) box.scrollTop = box.scrollHeight;      // 他自己往上翻着看的时候不拉回底部
}
export function focus() { R.rl.classList.add('open'); R.rl.scrollIntoView({ block: 'end' }); }
