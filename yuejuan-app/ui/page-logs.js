// 「阅卷日志」页：一屏看一份——左边列表（搜索、筛选、未读蓝点）/ 中间原卷（所有页用同一个比例缩到刚好放下，点开看大图）/
// 右边分数、AI 给分项、评语（评语多了只在评语框里滚）。←/→（↑/↓、PgUp/PgDn、Home/End）翻页。只有实验还有「人工审核（回评）」。
//
// 老师常常一边让 AI 阅卷、一边在这里看：每来一份新的，日志文件就变一次。所以刷新只动"变了的那一小块"——
// 正在看的这一份、评语滚到哪了、列表滚到哪了、回评框里打到一半的字、光标，都原样不动；原卷图没变就不换（不闪）。
import { api, el, button, setButton, icon, imgUrl, fmt, isTyping, modalOpen, toast, swap, when, openPath, pop, closePop, ptRow, shortExam } from './lib.js';

const R = {};       // 页面上的元素
const S = {
  site: null, sig: null, unit: '份', recheck: false,
  records: [], byId: new Map(), view: [], curId: null,      // view：筛选、搜索以后列表里的；curId：正在看的那一份
  group: '', pick: null, active: '', groups: [],             // group：只看哪道题的（空的是全部）；pick：老师自己选的（null 是没选过，软件替他定）
  filter: 'all', q: '', sticky: new Set(),                  // sticky：这次筛选时列出来过的，刷新时不会自己消失（比如「未读」里刚看过的）
  seen: new Set(),                                          // 这次打开以后看过的（后台还没来得及记下时，刷新不会又变回未读）
  listHidden: null, detail: null, images: [], imgKey: '', fresh: 0,
};
let active = false;
let ticket = 0;           // 每次要换右边的内容就加 1：先发后到的旧结果作废
let lightbox = null;       // 开着的大图：{ close, follow }
let loading = null;

export function init(root, ctx) {
  R.ctx = ctx;
  R.page = el('div', { class: 'logs' });
  root.append(R.page);
  R.stats = el('div', { class: 'stats', id: 'lg-stats' });
  R.toggle = button('隐藏列表', { kind: 'ghost', size: 'sm', icon: 'sidebar', id: 'lg-toggle', onClick: () => { S.listHidden = !isListHidden(); applyList(); } });
  R.refresh = button('刷新', { kind: 'ghost', size: 'sm', icon: 'refresh', id: 'lg-refresh', onClick: refreshClicked });
  R.page.append(el('div', { class: 'logs-head' },
    el('div', { class: 'grow' }, el('h1', { text: '阅卷日志' }), R.stats), R.toggle,
    button('打开记录文件夹', { kind: 'ghost', size: 'sm', icon: 'folder_open', id: 'lg-folder', onClick: () => openPath('logs_folder') }), R.refresh));
  initList();
  initStage();
  initDetail();
  R.body = el('div', { class: 'logs-body' }, R.list, R.viewer, R.right);
  R.eIc = el('div', { class: 'e-ic' });
  R.eT = el('h2');
  R.eP = el('p');
  R.eBtn = button('', { kind: 'primary', id: 'lg-empty-btn', onClick: () => ctx.go(R.eGo) });
  R.empty = el('section', { class: 'card logs-empty', id: 'lg-empty' }, el('div', {}, R.eIc, R.eT, R.eP, R.eBtn));
  R.page.append(R.body, R.empty);
  document.addEventListener('keydown', onKey);
  window.addEventListener('resize', () => { if (S.listHidden == null) applyList(); });
  clearDetail('');
}

function initList() {
  R.search = el('input', { placeholder: '搜编号、题目、第几份', spellcheck: 'false', id: 'lg-search' });
  R.searchClear = el('button', { class: 'clear', type: 'button', title: '清空', on: { click: () => { setSearch(''); R.search.focus(); } } }, icon('close'));
  R.search.addEventListener('input', () => setSearch(R.search.value));
  R.search.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.preventDefault(); if (R.search.value) setSearch(''); else R.search.blur(); }
    else if (e.key === 'Enter') { e.preventDefault(); R.search.blur(); if (S.q && S.view.length && curIndex() < 0) select(S.view[0].id); }   // 回车：看找到的第一份，接着就能用方向键翻
  });
  R.chips = el('div', { class: 'chips', id: 'lg-chips' });
  R.chip = {};
  for (const [k, t] of [['all', '全部'], ['unread', '未读'], ['flag', '需留意'], ['recheck', '回评']]) {
    const n = el('b', { text: '0' });
    const c = el('button', { class: 'chip', type: 'button', data: { k }, on: { click: () => setFilter(S.filter === k ? 'all' : k) } }, t, n);   // 再点一下同一个：恢复全部
    R.chip[k] = { c, n };
    R.chips.append(c);
  }
  R.group = el('button', { class: 'grp', type: 'button', id: 'lg-group', style: { display: 'none' }, on: { click: groupMenu } });
  R.rows = el('div', { class: 'rows', id: 'lg-rows', tabindex: '-1' });
  R.rows.addEventListener('click', e => { const row = e.target.closest('.row'); if (row) select(row._id); });
  R.rows.addEventListener('scroll', () => { if (S.fresh && R.rows.scrollTop < 30) setFresh(0); }, { passive: true });
  R.none = el('div', { class: 'll-empty' });
  R.freshBtn = el('button', { class: 'fresh', type: 'button', id: 'lg-fresh', on: { click: () => { R.rows.scrollTo({ top: 0, behavior: 'smooth' }); setFresh(0); } } }, icon('up'), el('span'));
  R.foot = el('div', { class: 'll-foot', id: 'lg-foot' });
  R.list = el('aside', { class: 'card loglist' },
    el('div', { class: 'll-head' }, R.group, el('div', { class: 'field' }, icon('search'), R.search, R.searchClear), R.chips),
    el('div', { class: 'll-main' }, R.rows, R.none, R.freshBtn), R.foot);
}

function initStage() {
  R.pages = el('div', { class: 'pages', id: 'lg-pages' });
  R.msg = el('div', { class: 'msg', id: 'lg-msg' });
  R.stage = el('div', { class: 'stage', id: 'lg-stage' }, R.pages, R.msg, el('div', { class: 'zoom-tip', text: '点图片看大图' }));
  R.recheckBox = el('section', { class: 'card recheck', id: 'lg-recheck', style: { display: 'none' } });
  R.viewer = el('section', { class: 'viewer' }, R.stage, R.recheckBox);
  new ResizeObserver(layoutStage).observe(R.stage);
}

function initDetail() {
  R.dTitle = el('div', { class: 'd-title selectable', id: 'lg-title' });
  R.dScore = el('div', { class: 'd-score', id: 'lg-score' });
  R.dFinal = el('div', { class: 'd-final', id: 'lg-final' });
  R.dBar = el('i');
  R.dMeta = el('div', { class: 'd-meta', id: 'lg-meta' });
  R.dFlag = el('div', { class: 'd-flag selectable', id: 'lg-flag', style: { display: 'none' } });
  R.prev = button('上一份', { kind: 'secondary', size: 'sm', icon: 'left', id: 'lg-prev', title: '键盘 ←', onClick: () => step(-1) });
  R.next = button('下一份', { kind: 'secondary', size: 'sm', icon: 'right', id: 'lg-next', title: '键盘 →', onClick: () => step(1) });
  R.next.append(R.next.firstChild);   // 「下一份」的箭头放在字后面
  R.pos = el('span', { class: 'pos', id: 'lg-pos' });
  R.items = el('div', { class: 'items', id: 'lg-items' });
  R.comments = el('div', { class: 'comments', id: 'lg-comments', tabindex: '0' });
  R.right = el('aside', { class: 'detail' },
    el('section', { class: 'card d-head' }, el('div', { class: 'd-nav' }, R.prev, R.pos, R.next),      // 翻页条放最上面：题目长短、有没有提醒，都不会让「下一份」在鼠标底下跑位
      R.dTitle, el('div', { class: 'd-score-row' }, R.dScore, R.dFinal), el('div', { class: 'd-bar' }, R.dBar), R.dMeta, R.dFlag),
    R.itemsCard = el('section', { class: 'card d-items' }, el('h3', { text: 'AI 给分' }), R.items),
    el('section', { class: 'card d-comments' }, R.cTitle = el('h3', { text: '评语' }), R.comments));
}

// ---------- 页面显示 / 状态 ----------
export function onShow() { active = true; load().then(() => { if (S.pick == null && autoGroup() !== S.group) setGroup(autoGroup(), true); }); applyList(); }
export function onHide() { active = false; closePop(); if (lightbox) lightbox.close(); }
// 从「改卷」页点「看这道题的阅卷日志」过来
export async function focus(what) {
  if (!what || !what.group) return;
  await load();
  if (S.groups.some(g => g.key === what.group)) setGroup(what.group);
}

export function onState(st) {
  if (active && (st.site !== S.site || (st.site && (st.logs_sig || null) !== S.sig))) load();
}

const isListHidden = () => (S.listHidden != null ? S.listHidden : R.page.clientWidth - 48 < 1180);      // 内容区放不下三栏：先保证中间的原卷够大
function applyList() {
  const hidden = isListHidden();
  R.body.classList.toggle('nolist', hidden);
  setButton(R.toggle, hidden ? '显示列表' : '隐藏列表', 'sidebar');
  const row = curRow();
  if (!hidden && row) row.scrollIntoView({ block: 'nearest' });
}

async function refreshClicked() {
  setButton(R.refresh, '刷新', 'refresh', true);
  if (loading) await loading;
  await Promise.all([load(true), new Promise(r => setTimeout(r, 350))]);
  setButton(R.refresh, '刷新', 'refresh');
}

// 读日志。没变就什么都不做（force 除外）；变了只更新变了的部分
function load(force) {
  if (loading) return loading;
  loading = reload(force).catch(e => { R.stats.textContent = '读日志出错：' + e.message; }).finally(() => { loading = null; });
  return loading;
}

async function reload(force) {
  const site = R.ctx.state.site;
  if (!site) return resetTo(null);
  const res = await api('logs/list', { site, force: !!force });
  if (R.ctx.state.site !== site) return;                         // 读的时候又换了网站：下一次轮询会重新读
  if (!force && site === S.site && res.sig === S.sig) return;
  if (site !== S.site) resetTo(site);
  if (!res.ok) {                                                 // 读不出来：说一声。日志文件不变就不再试（变了、或者点「刷新」再试）
    S.sig = res.sig;
    hideEmpty();
    R.stats.textContent = res.error || '读日志出错';
    if (!S.records.length) clearDetail(res.error || '读日志出错');
    return;
  }
  if (force) { cache.clear(); S.imgKey = ''; }
  const first = !S.records.length, before = S.byId, oldTop = S.view.length ? S.view[0].id : null;
  S.sig = res.sig; S.records = res.records; S.recheck = res.recheck; S.unit = res.unit;
  S.byId = new Map(S.records.map(r => [r.id, r]));
  for (const r of S.records) if (S.seen.has(r.id)) r.unread = false;
  S.active = res.active || ''; S.name = res.name;
  regroup();
  header();
  if (!S.records.length) {
    showEmpty('report', '「' + res.name + '」还没有阅卷记录', '在「改卷」页放好题目和答案、点「启动」，到阅卷网页上开始批以后，每一' + res.unit + '的分数、评语和原卷都会记在这里。', '去「改卷」页', 'grade');
    S.view = []; S.curId = null; renderList(); clearDetail('');
    return;
  }
  hideEmpty();
  const oldIndex = curIndex();
  computeView();
  renderList();
  if (!first && oldTop && R.rows.scrollTop > 30) {               // 列表往下滚着的时候，上面悄悄多了几份：给个提示，不动他的滚动位置
    const n = S.view.findIndex(r => r.id === oldTop);
    if (n > 0) setFresh(S.fresh + n);
  }
  if (S.curId != null && S.byId.has(S.curId)) {                  // 还在看的那一份：内容真的变了才去取（被搜索筛掉了也接着看，不自己翻走）
    updateNav();
    const a = before.get(S.curId), b = S.byId.get(S.curId);
    if (force || !a || sumKey(a) !== sumKey(b)) openDetail(S.curId, true);
  } else if (S.view.length) {
    select(S.view[Math.min(Math.max(oldIndex, 0), S.view.length - 1)].id);
  } else {
    nothingToShow();
  }
  storage(site, res);
}

// 列表底下那行字：图片占了多少、磁盘还剩多少。图多时要数一会儿，单独取，10 秒里只取一次
let storageAt = 0;
async function storage(site, res) {
  const head = '共 ' + res.stats.count + ' ' + res.unit;
  if (!R.foot.textContent.startsWith(head + ' ')) R.foot.textContent = head + (R.foot._tail || '');
  if (Date.now() - storageAt < 10000 && R.foot._site === site) return;
  storageAt = Date.now();
  const d = await api('logs/storage', { site }).catch(() => ({}));
  if (!d.ok || S.site !== site) return;
  R.foot._site = site;
  R.foot._tail = ' · 图片 ' + d.images + (d.free ? ' · 磁盘剩余 ' + d.free : '');
  R.foot.textContent = '共 ' + S.records.length + ' ' + S.unit + R.foot._tail;
}

function resetTo(site) {
  ticket++;
  S.site = site; S.sig = null; S.records = []; S.byId = new Map(); S.view = []; S.curId = null;
  S.group = ''; S.pick = null; S.groups = []; S.active = ''; R.group.style.display = 'none';
  S.filter = 'all'; S.q = ''; R.search.value = ''; S.sticky.clear(); S.seen.clear();
  cache.clear(); rowCache.clear();
  R.rows.replaceChildren();
  R.none.style.display = 'none';
  R.searchClear.style.display = 'none';
  setFresh(0);
  R.foot.textContent = '';
  R.foot._tail = '';
  storageAt = 0;
  R.stats.textContent = '';
  if (lightbox) lightbox.close();
  clearDetail('');
  if (!site) showEmpty('globe', '还没有选择阅卷网站', '先在「改卷」页选一个你用的阅卷网站，阅卷记录会显示在这里。', '去选择', 'grade');
}

function header() {
  const mine = S.records.filter(inGroup), ai = mine.map(r => r.ai).filter(v => v != null), queued = mine.filter(r => r.recheck && r.recheck.state === 'queued').length;
  let txt = S.name + ' · 共 ' + mine.length + ' ' + S.unit;
  if (ai.length) txt += ' · 最低 ' + fmt(Math.min(...ai)) + ' 分 · 最高 ' + fmt(Math.max(...ai)) + ' 分';
  if (queued) txt += ' · 回评队列 ' + queued + ' 份';
  swap(R.stats, txt);
}

// ---------- 只看哪道题的 ----------
const inGroup = r => !S.group || r.group === S.group;
// 没自己选过的话：正在用的那道题有记录，就先看它的；不然全都列出来
const autoGroup = () => (S.groups.length > 1 && S.active && S.groups.some(g => g.key === S.active) ? S.active : '');
// 「哪场考试 · 哪道题」拆成两截：题号要紧，考试名可以省略
function newGroup(r) {
  const name = r.group_name || '没有题目', cut = name.lastIndexOf(' · ');
  return { key: r.group, name: cut < 0 ? name : name.slice(cut + 3), exam: cut < 0 ? '' : name.slice(0, cut), n: 0, time: '' };
}
function regroup() {
  const m = new Map();
  for (const r of S.records) {
    const g = m.get(r.group) || newGroup(r);
    g.n++;
    if ((r.time || '') > g.time) g.time = r.time || '';
    m.set(r.group, g);
  }
  S.groups = [...m.values()].sort((a, b) => (a.time < b.time ? 1 : -1));
  if (S.group && !m.has(S.group)) { S.group = ''; S.pick = null; }
  if (S.pick == null && !S.curId) S.group = autoGroup();
  groupButton();
}
function groupButton() {
  const g = S.groups.find(x => x.key === S.group);
  when(R.group, [S.groups.length > 1, S.group, g && g.n, S.records.length], n => {
    n.style.display = S.groups.length > 1 ? '' : 'none';
    n.replaceChildren(el('span', { class: 'grow', title: g && g.exam ? g.exam + ' · ' + g.name : '' }, el('span', { text: g ? g.name : '全部题目' }), g && g.exam ? el('em', { text: shortExam(g.exam) }) : null), el('b', { text: String(g ? g.n : S.records.length) }), icon('down'));
  });
}
function groupMenu() {
  const left = g => S.records.filter(r => r.unread && (!g || r.group === g.key)).length;      // 翻看的时候会变少，打开菜单时现数
  const row = (key, name, exam, n, unread) => el('button', { class: 'pop-i' + (S.group === key ? ' on' : ''), type: 'button', on: { click: () => { closePop(); setGroup(key); } } },
    el('span', { class: 'grow' }, el('b', { text: name }), el('small', { text: (exam ? exam + ' · ' : '') + n + ' ' + S.unit + (unread ? '，' + unread + ' ' + S.unit + '没看' : '') })), icon('check', 'ck'));
  pop(R.group, [row('', '全部题目', '', S.records.length, left()), el('div', { class: 'pop-sep' }), ...S.groups.map(g => row(g.key, g.name, g.exam, g.n, left(g)))]);
}
function setGroup(key, auto) {
  if (!auto) S.pick = key;
  if (S.group === key) return;
  S.group = key;
  groupButton();
  header();
  relist();
  if (!S.view.length) nothingToShow();
  else if (curIndex() < 0) select(S.view[0].id);
}

function showEmpty(ic, title, text, btn, go) {
  R.page.classList.add('is-empty');
  R.eIc.replaceChildren(icon(ic));
  R.eT.textContent = title;
  R.eP.textContent = text;
  setButton(R.eBtn, btn, go === 'settings' ? 'gear' : 'edit');
  R.eGo = go;
}
function hideEmpty() { R.page.classList.remove('is-empty'); }

// ---------- 列表 ----------
const sumKey = r => JSON.stringify([r.ai, r.final, r.full, r.flag, r.images, r.title, r.time, r.recheck]);     // 这一份的内容变没变
const rowKey = r => JSON.stringify([r.label, r.title, r.time, r.ai, r.final, r.full, !!r.flag, r.images > 0, r.unread, r.recheck && r.recheck.state]);
const rowCache = new Map();      // 记录 id -> {el, key}：同一份一直用同一个元素，只有内容变了才重填

function rowFor(r) {
  let c = rowCache.get(r.id);
  if (!c) { c = { el: el('div', { class: 'row' }), key: '' }; c.el._id = r.id; rowCache.set(r.id, c); }
  const key = rowKey(r);
  if (c.key !== key) { c.key = key; fillRow(c.el, r); }
  c.el.classList.toggle('sel', r.id === S.curId);
  return c.el;
}

const scoreText = r => (r.ai == null ? '—' : (r.full ? fmt(r.ai) + ' / ' + fmt(r.full) : fmt(r.ai)));
function fillRow(row, r) {
  const t = r.time || '';
  const tags = [];
  if (r.flag) tags.push(el('span', { class: 'r-flag', text: '需留意' }));
  if (r.final != null && r.final !== r.ai) tags.push(el('span', { class: 'r-mod', title: '你提交的是 ' + fmt(r.final) + ' 分', text: '你给 ' + fmt(r.final) }));
  if (r.recheck) tags.push(el('span', { class: 'r-rc ' + r.recheck.state, text: { queued: '回评中', done: '已回评', failed: '回评失败' }[r.recheck.state] || '' }));
  row.classList.toggle('unread', r.unread);
  row.replaceChildren(el('span', { class: 'udot' }),
    el('div', { class: 'r-main' },
      el('div', { class: 'r-top' }, el('span', { class: 'r-label', text: r.label }), ...tags, el('span', { class: 'r-score', text: scoreText(r) })),
      el('div', { class: 'r-sub' }, el('span', { class: 'r-title', text: r.title || '' }), el('time', { text: (t.length >= 16 ? t.slice(5, 16) : t) + (r.images ? '' : ' · 无图') }))));
}

const curRow = () => { const c = rowCache.get(S.curId); return c && c.el.isConnected ? c.el : null; };

// 搜索用的一串字：第几份、编号、题目（去掉空格，"第106份"也找得到"第 106 份"）
const hay = r => r._hay || (r._hay = [r.label, r.code, r.title, r.seq].join('|').toLowerCase().replace(/\s+/g, ''));
function matches(r) {
  if (S.filter === 'unread' && !r.unread) return false;
  if (S.filter === 'flag' && !r.flag) return false;
  if (S.filter === 'recheck' && !r.recheck) return false;
  return !S.q || hay(r).includes(S.q.replace(/\s+/g, ''));
}
function computeView() {
  S.view = S.records.filter(r => inGroup(r) && (matches(r) || S.sticky.has(r.id)));
  S.sticky = S.filter === 'all' ? new Set() : new Set(S.view.map(r => r.id));
  updateChips();
}

function updateChips() {
  const n = { all: 0, unread: 0, flag: 0, recheck: 0 };
  for (const r of S.records) { if (!inGroup(r)) continue; n.all++; if (r.unread) n.unread++; if (r.flag) n.flag++; if (r.recheck) n.recheck++; }
  for (const [k, { c, n: b }] of Object.entries(R.chip)) {
    swap(b, n[k]);
    c.classList.toggle('active', S.filter === k);
    c.style.display = k === 'recheck' && !S.recheck ? 'none' : '';
  }
}

function renderList() {
  for (const id of [...rowCache.keys()]) if (!S.byId.has(id)) { rowCache.get(id).el.remove(); rowCache.delete(id); }
  let ref = R.rows.firstElementChild;
  for (const r of S.view) {
    const e = rowFor(r);
    if (e === ref) ref = ref.nextElementSibling;
    else R.rows.insertBefore(e, ref);
  }
  while (ref) { const n = ref.nextElementSibling; ref.remove(); ref = n; }
  R.none.style.display = S.view.length || !S.records.length ? 'none' : '';
  R.none.textContent = S.filter === 'unread' && !S.q ? '都看过了' : '没有符合条件的';
}

function setFresh(n) {
  S.fresh = n;
  R.freshBtn.classList.toggle('show', n > 0);
  R.freshBtn.lastChild.textContent = n + ' ' + S.unit + '新的';
}

function setFilter(k) {         // 点上面的「未读 / 需留意 / 回评」：正在看的不在里面就看第一份；一份都没有就说一声
  S.filter = k;
  relist();
  if (!S.view.length) nothingToShow();
  else if (curIndex() < 0) select(S.view[0].id);
}
function setSearch(v) {
  if (R.search.value !== v) R.search.value = v;
  R.searchClear.style.display = v ? '' : 'none';
  const q = v.trim().toLowerCase();
  if (q !== S.q) { S.q = q; relist(); }
}
// 换了筛选 / 搜索词：列表重新算一遍；正在看的那一份还在列表里就滚到它
function relist() {
  S.sticky.clear();
  computeView();
  renderList();
  setFresh(0);
  updateNav();
  const row = curRow();
  if (row) row.scrollIntoView({ block: 'center' });
  else R.rows.scrollTop = 0;
}
function nothingToShow() {
  ticket++;
  S.curId = null;
  clearDetail(S.filter === 'unread' && !S.q ? '没有未读的了，全都看过了' : '没有符合条件的记录');
}

// ---------- 选一份 ----------
function select(id) {
  const r = S.byId.get(id);
  if (!r) return;
  const old = curRow();
  if (old) old.classList.remove('sel');
  S.curId = id;
  const row = curRow();
  if (row) { row.classList.add('sel'); row.scrollIntoView({ block: 'nearest' }); }
  if (r.unread) {
    r.unread = false;
    S.seen.add(id);
    if (S.filter !== 'all') S.sticky.add(id);
    rowFor(r);
    updateChips();
    api('logs/viewed', { site: S.site, ids: [id] }).catch(() => { /* 软件那边没记上，下次打开会再显示成未读 */ });
  }
  updateNav();
  if (!S.detail || S.detail.id !== id) R.recheckBox.inert = true;      // 新的还没取回来：回评框先锁住，这时打的字、按的回车都不算（不能记到上一份头上）
  openDetail(id, false);
}

const curIndex = () => S.view.findIndex(r => r.id === S.curId);
function updateNav() {
  const i = curIndex(), n = S.view.length;
  swap(R.pos, i >= 0 ? (i + 1) + ' / ' + n : S.curId != null && n ? '– / ' + n : '');
  R.pos.title = i < 0 ? '' : '第 ' + (i + 1) + ' ' + S.unit + '，共 ' + n + ' ' + S.unit + '（键盘 ← → 翻页，Home / End 到头 / 到尾）';
  R.prev.disabled = i <= 0;
  R.next.disabled = !n || i >= n - 1;
}

function step(d) {
  const n = S.view.length, i = curIndex();
  if (!n) return;
  const j = i < 0 ? (d > 0 && d < 1e6 ? 0 : d > 0 ? n - 1 : 0) : Math.min(Math.max(i + d, 0), n - 1);
  if (j !== i) select(S.view[j].id);
}

function onKey(e) {
  if (!active || modalOpen() || lightbox || isTyping(e) || e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey) return;
  const map = { ArrowLeft: -1, ArrowUp: -1, PageUp: -1, ArrowRight: 1, ArrowDown: 1, PageDown: 1, Home: -1e9, End: 1e9 };
  if (!(e.key in map)) return;
  if (document.activeElement === R.comments && !/^Arrow(Left|Right)$/.test(e.key)) return;      // 点进评语里了：上下、翻页键滚评语；左右还是翻份
  e.preventDefault();
  step(map[e.key]);
}

// ---------- 取一份的内容（有缓存，提前取前后几份，翻页不用等）----------
const cache = new Map();         // 记录 id -> {key, p}
function getDetail(id) {
  const r = S.byId.get(id), key = r ? sumKey(r) : '';
  const hit = cache.get(id);
  if (hit && hit.key === key) return hit.p;
  const p = api('logs/detail', { site: S.site, id });
  p.catch(() => cache.delete(id));
  cache.delete(id);
  cache.set(id, { key, p });
  while (cache.size > 30) cache.delete(cache.keys().next().value);
  return p;
}

async function openDetail(id, soft) {
  const my = ++ticket;
  let res;
  try { res = await getDetail(id); } catch (e) { res = { ok: false, error: e.message }; }
  if (my !== ticket) return;
  if (!res.ok) { cache.delete(id); return clearDetail(res.error || '读不到这一份'); }
  const imgKey = S.site + '|' + id + '|' + res.images.map(i => i.v + (i.bad ? '!' : '')).join(',');
  let fresh = null;
  if (imgKey !== S.imgKey) {       // 换了一份（或者这份的图变了）：先把新图在背后解码好再一起换上，不会先闪一下空白
    fresh = res.images.map(im => makePage(id, im));
    await Promise.race([Promise.all(fresh.map(p => p._ready)), new Promise(r => setTimeout(r, 160))]);
    if (my !== ticket) return;
  }
  showDetail(res.record, res.images, fresh, imgKey);
  if (!soft) prefetch();
}

let ahead = [];
function prefetch() {
  const i = curIndex(), mine = ticket, site = S.site;
  setTimeout(async () => {
    const keep = [];
    for (const j of [i + 1, i + 2, i - 1]) {
      const r = S.view[j];
      if (!r || mine !== ticket || site !== S.site) continue;
      try {
        const d = await getDetail(r.id);
        if (d.ok) for (const im of d.images.slice(0, 4)) { if (im.bad) continue; const x = new Image(); x.src = imgUrl(site, r.id, im.i, im.v); keep.push(x); }
      } catch (e) { /* 提前取的，取不到就算了 */ }
    }
    if (mine === ticket) ahead = keep;
  }, 40);
}

// ---------- 右边 ----------
function clearDetail(msg) {
  S.detail = null; S.images = []; S.imgKey = '';
  R.pages.replaceChildren();
  R.stage.classList.remove('has-img');
  R.msg.textContent = msg;
  R.dTitle.textContent = '';
  R.dScore.replaceChildren('—');
  R.dFinal.textContent = '';
  R.dBar.parentElement.style.display = 'none';
  R.dMeta.textContent = '';
  R.dFlag.style.display = 'none';
  R.items.className = 'items';
  R.items.replaceChildren(el('span', { class: 'd-meta', style: { marginTop: 0 }, text: '—' }));
  R.items._key = R.comments._key = null;
  R.itemsCard.style.display = '';
  R.cTitle.textContent = '评语';
  R.comments.replaceChildren();
  R.recheckBox.style.display = 'none';
  R.recheckBox._key = null;
  R.recheckBox.inert = false;
  if (lightbox) lightbox.close();
  updateNav();
}

function showDetail(rec, images, fresh, imgKey) {
  const other = !S.detail || S.detail.id !== rec.id;        // 换了一份
  S.detail = rec; S.images = images;
  swap(R.dTitle, rec.label + (rec.title ? '　' + rec.title : ''));
  R.dScore.replaceChildren(rec.ai == null ? '—' : fmt(rec.ai), rec.full ? el('small', { text: '/ ' + fmt(rec.full) }) : '');
  swap(R.dFinal, rec.final == null ? '还没提交' : rec.final !== rec.ai ? '提交 ' + fmt(rec.final) + ' 分' : '');
  const pct = rec.ai != null && rec.full ? Math.max(0, Math.min(1, rec.ai / rec.full)) : null;
  R.dBar.parentElement.style.display = pct == null ? 'none' : '';
  R.dBar.style.width = (pct || 0) * 100 + '%';
  swap(R.dMeta, rec.meta || '');
  R.dFlag.style.display = rec.flag ? '' : 'none';
  swap(R.dFlag, rec.flag ? '留意：' + rec.flag : '');
  const one = !!((rec.pts || []).length || rec.level);      // 3.0 起批的：逐点给分和评语放在一张卡片里，一起滚
  R.itemsCard.style.display = one ? 'none' : '';
  R.cTitle.textContent = one ? 'AI 给分' : '评语';
  renderItems(rec.items || [], rec.id);
  renderComments(one ? shortSections(rec.sections || []) : rec.sections || [], rec.id, other, one ? rec : null);
  if (fresh) {
    S.imgKey = imgKey;
    R.pages.replaceChildren(...fresh);
    R.stage.classList.toggle('has-img', fresh.length > 0);
    R.msg.textContent = fresh.length ? '' : '这一份没有存原卷图';
    layoutStage();
  }
  renderRecheck();
  if (lightbox) lightbox.follow(!!fresh);
}

function renderItems(items, id) {
  const key = id + JSON.stringify(items);
  if (R.items._key === key) return;
  R.items._key = key;
  if (!items.length) {
    R.items.className = 'items';
    R.items.replaceChildren(el('span', { class: 'd-meta', style: { marginTop: 0 }, text: 'AI 没有给分项' }));
    return;
  }
  const shown = items.slice(0, 12);
  R.items.className = 'items' + (shown.some(it => String(it.text || '').length > 8 || String(it.name || '').length > 6) ? ' one' : '');
  const kids = shown.map(it => {
    const text = (it.ok == null ? '' : it.ok ? '✓ ' : '✗ ') + (it.text || '');
    return el('div', { class: 'item', title: it.name + (it.text ? '：' + it.text : '') }, el('span', { class: 'in', text: it.name }),
      el('span', { class: 'iv' + (it.ok === true ? ' ok' : it.ok === false ? ' bad' : ''), text }));
  });
  if (items.length > shown.length) kids.push(el('div', { class: 'items-more', text: '…共 ' + items.length + ' 项，全部见下面的评语' }));
  R.items.replaceChildren(...kids);
}

// 明细表里已经有的就不再重复；AI 给了几分、提交了几分写在最上面的卡片里，这里只留“回评改过”
const IN_TABLE = new Set(['逐项给分', '各方面', '加减分']);
function shortSections(secs) {
  const last = secs.filter(([t]) => t === '运行信息');      // 用的模型、时间这些放最后，字淡一点
  return [...secs.filter(([t]) => t !== '运行信息'), ...last].filter(([t]) => !IN_TABLE.has(t)).map(([t, b]) => t === 'AI 评分' ? ['回评', b.split('\n').slice(1).join('\n')] : t === 'AI 评语' ? ['评语', b] : [t, b]).filter(([, b]) => b);
}

function renderComments(secs, id, other, rec) {
  const pts = rec && rec.pts || [];
  const key = id + JSON.stringify(secs) + JSON.stringify(pts) + (rec && rec.level || '');
  if (R.comments._key === key) return;
  const top = R.comments.scrollTop;
  R.comments._key = key;
  R.comments.replaceChildren(...(rec && rec.level ? [el('div', { class: 'p-level', text: rec.level })] : []), ...(pts.length ? [el('div', { class: 'pts', id: 'lg-pts' }, ...pts.map(ptRow))] : []), ...(secs.length
    ? secs.map(([t, b]) => el('div', { class: 'sec' + (t === '需要留意' ? ' warn' : rec && t === '运行信息' ? ' dim' : '') }, t && !(rec && t === '运行信息') ? el('div', { class: 'sec-t', text: t }) : null, el('div', { class: 'sec-b', text: b })))
    : rec ? [] : [el('div', { class: 'd-meta', text: '没有评语' })]));
  R.comments.scrollTop = other ? 0 : top;      // 同一份的评语更新了（比如刚提交了分数）：滚到哪还在哪
}

// ---------- 原卷 ----------
function makePage(id, im) {
  const img = el('img', { alt: '', draggable: 'false' });
  const box = el('div', { class: 'pg loading', data: { w: im.w, h: im.h }, on: { click: () => { if (!box.classList.contains('bad')) openLightbox(im.i); } } }, img);
  const bad = () => {
    box.className = 'pg bad';
    box.replaceChildren(icon('image'), el('span', { text: '这张图读不出来（文件坏了，或者被删掉了）' }));
  };
  if (im.bad) { bad(); box._ready = Promise.resolve(); return box; }
  img.src = imgUrl(S.site, id, im.i, im.v);
  box._ready = img.decode().then(() => box.classList.remove('loading'), bad);
  return box;
}

// 所有页用同一个比例缩到刚好放下。几页怎么排：试 1 列到 n 列，挑能放得最大的（两页作文竖着排常常比横着排大）
function layoutStage() {
  const pgs = [...R.pages.children], n = pgs.length;
  if (!n) return;
  const gap = 12, pad = 14;
  const W = R.stage.clientWidth - 2 * pad, H = R.stage.clientHeight - 2 * pad;
  if (W < 40 || H < 40) return;
  const ws = pgs.map(p => +p.dataset.w), hs = pgs.map(p => +p.dataset.h);
  let best = { s: -1, c: n };
  for (let c = n; c >= 1; c--) {
    const r = Math.ceil(n / c);
    let sumW = 0, sumH = 0;
    for (let j = 0; j < c; j++) { let m = 0; for (let i = j; i < n; i += c) m = Math.max(m, ws[i]); sumW += m; }
    for (let i = 0; i < r; i++) sumH += Math.max(...hs.slice(i * c, i * c + c));
    const s = Math.min((W - gap * (c - 1)) / sumW, (H - gap * (r - 1)) / sumH, 1);
    if (s > best.s * 1.04) best = { s, c };   // 差不多大时宁可横着排（先试的是横排）
  }
  R.pages.style.gridTemplateColumns = 'repeat(' + best.c + ', auto)';
  const s = Math.max(0.03, best.s);
  pgs.forEach((p, i) => { p.style.width = Math.floor(ws[i] * s) + 'px'; p.style.height = Math.floor(hs[i] * s) + 'px'; });
}

// ---------- 人工审核（回评）----------
function renderRecheck() {
  const rec = S.detail, box = R.recheckBox;
  box.inert = false;
  if (!S.recheck || !rec) { box.style.display = 'none'; box._key = null; return; }
  const key = JSON.stringify([rec.id, rec.recheck, rec.final, rec.full]);
  box.style.display = '';
  if (box._key === key) return;                              // 没变：不动它（可能正在里面打字）
  const old = box._input, sameRec = box._rec === rec.id;
  const typed = sameRec && old && old.value !== old._init ? old.value : null;      // 打到一半的字：重画时还给他
  const focused = sameRec && old && document.activeElement === old;
  box._key = key; box._rec = rec.id;
  const rc = rec.recheck, can = rec.final != null;
  const tag = rc ? el('span', { class: 'pill ' + { queued: 'warn', done: 'ok', failed: 'bad' }[rc.state], text: { queued: '在回评队列里', done: '已回评', failed: '回评失败' }[rc.state] }) : null;
  const input = el('input', { inputmode: 'numeric', placeholder: '分数', spellcheck: 'false', id: 'lg-rc-input', maxlength: '4' });
  input._init = rc ? fmt(rc.mark) : '';
  input.value = typed != null ? typed : input._init;
  input.disabled = !can;
  const msg = el('div', { class: 'rc-msg', id: 'lg-rc-msg' });
  const add = button(rc && rc.state === 'done' ? '再改一次' : rc && rc.state === 'failed' ? '重试' : rc ? '改一下' : '加入回评',
    { kind: rc && rc.state !== 'failed' ? 'secondary' : 'primary', size: 'sm', id: 'lg-rc-add', onClick: () => doRecheck(rec, input.value) });
  add.disabled = !can;
  const undo = rc && rc.state !== 'done' ? button('撤销', { kind: 'ghost', size: 'sm', id: 'lg-rc-undo', onClick: () => doRecheck(rec, null) }) : null;
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); doRecheck(rec, input.value); }
    else if (e.key === 'Escape') { e.preventDefault(); input.value = input._init; input.blur(); }
  });
  const say = (cls, text) => { msg.className = 'rc-msg ' + cls; msg.textContent = text; };
  if (!can) say('muted', '这份还没有提交过分数（AI 没给分，或者在等你审核），没有什么可回评的：直接在阅卷网页上判分就行。');
  else if (!rc) say('', '现在提交 ' + fmt(rec.final) + ' 分。AI 判错了就填审核后的分数，不填 = 判得对。');
  else if (rc.state === 'queued') say('warn', '已加入队列：改成 ' + fmt(rc.mark) + ' 分（现在 ' + fmt(rec.final) + ' 分）。到阅卷网页点「开始回评」。');
  else if (rc.state === 'done') say('ok', '已回评：平台里改成了 ' + fmt(rc.mark) + ' 分' + (rc.doneAt ? '（' + rc.doneAt.slice(5, 16) + '）' : '') + '。');
  else say('bad', '没成功：' + (rc.note || '原因不明') + '。点「重试」或「撤销」。');
  box.replaceChildren(el('div', { class: 'rc-head' }, el('h3', { text: '人工审核（回评）' }), tag || ''),
    el('div', { class: 'rc-row' }, el('div', { class: 'field' }, input), el('span', { class: 'd-meta', style: { margin: 0 }, text: '分' }), add, undo || '', msg));
  box._input = input;
  if (focused && can) input.focus();
}

function rcSay(cls, text) { const m = document.getElementById('lg-rc-msg'); if (m) { m.className = 'rc-msg ' + cls; m.textContent = text; } }

let rcBusy = false;
// rec 是卡片画出来时的那一份：分数只能记到它头上。这会儿要是已经翻到别的份了，就不算
async function doRecheck(rec, score) {
  if (rcBusy || !S.detail || S.detail.id !== rec.id || S.curId !== rec.id) return;
  if (score !== null && !String(score).trim()) return rcSay('warn', '还没有填分数。不填 = AI 判得对，不用回评。');
  rcBusy = true;
  let res;
  try { res = await api('logs/recheck', { site: S.site, id: rec.id, score }); } catch (e) { res = { ok: false, error: e.message }; } finally { rcBusy = false; }
  if (!res.ok) return rcSay('bad', res.error || '没能保存');
  const r = S.byId.get(rec.id);
  if (r) { r.recheck = res.recheck; rowFor(r); updateChips(); }
  cache.delete(rec.id);
  rec.recheck = res.recheck;
  if (!S.detail || S.detail.id !== rec.id) return;           // 等结果的时候翻走了
  const inp = R.recheckBox._input;
  if (inp && (score === null || inp.value === String(score))) { inp._init = inp.value; inp.blur(); }      // 等结果的时候又改了字：留着
  R.recheckBox._key = null;
  renderRecheck();
  if (res.same) rcSay('', '和现在提交的分数一样（' + res.score + ' 分），不用回评。');
  else if (res.recheck) toast('已加入回评队列：改成 ' + res.score + ' 分');
}

// ---------- 看大图 ----------
// 盖住左边和中间，右边的分数和评语留着（对着评语看原卷）；← → 换页，↑ ↓ 换上一份 / 下一份，翻到别的份时大图跟着换
function openLightbox(index) {
  if (!S.detail || !S.images.length || lightbox) return;
  const off = new AbortController(), sig = { signal: off.signal };
  let rec, images, site, idx = 0, s = 1, x = 0, y = 0, fitS = 1, drag = null, zoomed = false;
  const img = el('img', { draggable: 'false', alt: '' });
  const bad = el('div', { class: 'lb-bad', text: '这张图打不开', style: { display: 'none' } });
  const canvas = el('div', { class: 'lb-canvas', id: 'lb-canvas' }, img, bad, el('div', { class: 'lb-hint', text: '滚轮缩放 · 拖动移动 · 双击 适合窗口 / 原始大小 · ← → 换页 · ↑ ↓ 换一份 · Esc 关闭' }));
  const title = el('span', { class: 'lb-title' });
  const label = el('span', { id: 'lb-label', style: { whiteSpace: 'nowrap' } });
  const pct = el('span', { id: 'lb-pct', style: { minWidth: '48px', textAlign: 'center' } });
  const prev = el('button', { title: '上一页（←）', id: 'lb-prev', on: { click: () => turn(-1) } }, icon('left'));
  const next = el('button', { title: '下一页（→）', id: 'lb-next', on: { click: () => turn(1) } }, icon('right'));
  const bar = el('div', { class: 'lb-bar' }, title, el('span', { class: 'grow' }), label, prev, next,
    el('button', { title: '缩小（-）', on: { click: () => zoomBy(1 / 1.25) } }, icon('zoom_out')), pct,
    el('button', { title: '放大（+）', on: { click: () => zoomBy(1.25) } }, icon('zoom_in')),
    el('button', { on: { click: fit } }, '适合窗口'), el('button', { on: { click: () => zoomTo(1) } }, '原始大小'),
    el('button', { title: '关闭（Esc）', id: 'lb-close', on: { click: close } }, icon('close')));
  const box = el('div', { class: 'lightbox' }, bar, canvas);
  const apply = () => { img.style.transform = `translate(${x}px, ${y}px) scale(${s})`; pct.textContent = Math.round(s * 100) + '%'; };
  function fit() {
    const W = canvas.clientWidth, H = canvas.clientHeight, { w, h } = images[idx];
    fitS = Math.max(0.02, Math.min((W - 40) / w, (H - 40) / h, 2));
    s = fitS; x = (W - w * s) / 2; y = (H - h * s) / 2; zoomed = false; apply();
  }
  function zoomTo(ns, cx, cy) {
    ns = Math.max(Math.min(fitS, 1) * 0.5, Math.min(ns, 6));
    if (cx == null) { cx = canvas.clientWidth / 2; cy = canvas.clientHeight / 2; }
    x = cx - (cx - x) * ns / s; y = cy - (cy - y) * ns / s; s = ns; zoomed = true; apply();
  }
  function zoomBy(k) { zoomTo(s * k); }
  function show() {
    const im = images[idx], many = images.length > 1;
    swap(title, rec.label + (rec.title ? '　' + rec.title : ''));
    label.textContent = many ? '第 ' + (idx + 1) + ' / ' + images.length + ' 页' : '';
    prev.style.display = next.style.display = many ? '' : 'none';
    prev.disabled = idx <= 0;
    next.disabled = idx >= images.length - 1;
    img.style.width = im.w + 'px'; img.style.height = im.h + 'px';
    img.style.visibility = 'hidden';                       // 解码好了再露出来：不会先闪一下上一张
    bad.style.display = im.bad ? '' : 'none';
    img.removeAttribute('src');
    if (!im.bad) {
      const url = imgUrl(site, rec.id, im.i, im.v);
      img.src = url;
      const mine = () => img.getAttribute('src') === url;
      img.decode().then(() => { if (mine()) img.style.visibility = ''; }, () => { if (mine()) bad.style.display = ''; });
    }
    fit();
  }
  function bind(i) { rec = S.detail; images = S.images; site = S.site; idx = i; show(); }
  function turn(d) { const n = idx + d; if (n >= 0 && n < images.length) { idx = n; show(); } }
  function close() { off.abort(); ro.disconnect(); box.remove(); lightbox = null; }
  const ro = new ResizeObserver(() => { if (rec && !zoomed) fit(); });      // 窗口大小变了：没自己缩放过就跟着适合窗口，缩放过就不动
  lightbox = {
    close,
    follow(changed) {                                      // 右边换成了另一份（或者这一份的图变了）
      if (!S.detail || !S.images.length) return close();
      const other = S.detail.id !== rec.id;
      if (other || changed) bind(other ? 0 : Math.min(idx, S.images.length - 1));
    },
  };
  document.addEventListener('keydown', e => {
    if (modalOpen() || isTyping(e)) return;
    const k = e.key;
    if (k === 'Escape') close();
    else if (k === 'ArrowLeft') turn(-1);
    else if (k === 'ArrowRight') turn(1);
    else if (k === 'ArrowUp' || k === 'PageUp') step(-1);
    else if (k === 'ArrowDown' || k === 'PageDown') step(1);
    else if (k === '+' || k === '=') zoomBy(1.25);
    else if (k === '-') zoomBy(1 / 1.25);
    else return;
    e.preventDefault();
    e.stopPropagation();
  }, { capture: true, signal: off.signal });
  const at = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  canvas.addEventListener('wheel', e => { e.preventDefault(); zoomTo(s * 1.18 ** (-e.deltaY / 120), ...at(e)); }, { passive: false, signal: off.signal });
  canvas.addEventListener('dblclick', e => { if (Math.abs(s - 1) < 0.02) fit(); else zoomTo(1, ...at(e)); }, sig);
  canvas.addEventListener('mousedown', e => { if (e.button === 0) { e.preventDefault(); drag = { mx: e.clientX, my: e.clientY, x, y }; canvas.classList.add('drag'); } }, sig);
  window.addEventListener('mousemove', e => { if (drag) { x = drag.x + e.clientX - drag.mx; y = drag.y + e.clientY - drag.my; zoomed = true; apply(); } }, sig);
  window.addEventListener('mouseup', () => { drag = null; canvas.classList.remove('drag'); }, sig);
  document.body.append(box);
  ro.observe(canvas);
  if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
  bind(Math.max(0, S.images.findIndex(i => i.i === index)));
}
