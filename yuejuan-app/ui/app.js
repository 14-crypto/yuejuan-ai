// 界面的总入口：开机取一次 boot，之后每隔一秒左右取一次 state；左边导航切页面；关窗口前确认；右键菜单
import { api, el, $, $$, icon, START_PAGE, confirmBox, informBox, toast, swap, setClass, selectedText, modalOpen } from './lib.js';
import * as grade from './page-grade.js';
import * as logs from './page-logs.js';
import * as ext from './page-ext.js';
import * as settings from './page-settings.js';

const PAGES = { grade, logs, ext, settings };
const ctx = {
  boot: null, state: null, page: null,
  platform: key => ctx.boot.platforms.find(p => p.key === key),
  go(page, opts) { location.hash = '#/' + page; if (opts && opts.focus) setTimeout(() => PAGES[page].focus && PAGES[page].focus(opts.focus), 260); },
  refresh: () => poll(),
  // 后端回来的 {confirm:{…}} / {inform:{…}} / {goto:…}：统一在这里处理。confirm 通过后用 again(true) 再调一次
  async handle(res, again) {
    if (!res) return res;
    if (res.inform) await informBox({ kind: 'warn', ...res.inform });
    if (res.confirm) {
      const c = res.confirm;
      if (await confirmBox({ title: c.title, message: c.message, ok: c.ok || '确定', cancel: c.cancel || '取消', danger: !!c.danger }) && again) return ctx.handle(await again(true), again);
      return res;
    }
    if (res.error && !res.ok && !res.inform) toast(res.error, 'bad', 4200);
    if (res.goto) ctx.go(res.goto, { focus: res.focus });
    poll();
    return res;
  },
};
window.yj = ctx;   // 测试和排查时用

// ---------- 没接住的错：告诉用户一声（别点了没反应），也写进运行记录（「导出诊断信息」里看得到）----------
function report(what, err) {
  const text = what + '：' + ((err && (err.stack || err.message)) || err || '');
  console.warn(text);
  api('client/error', { text }).catch(() => { /* 连软件都连不上，没处写 */ });
}
window.addEventListener('error', e => report('网页出错', e.error || e.message));
window.addEventListener('unhandledrejection', e => {
  report('操作没有成功', e.reason);
  toast('操作没有成功：' + ((e.reason && e.reason.message) || e.reason), 'bad', 4200);
});

// ---------- 轮询 ----------
let logSeq = 0;
let polling = false;
let again = false;
let timer = null;
async function poll() {
  if (polling) { again = true; return; }        // 正在取：取完马上再取一次，别漏掉刚发生的变化
  clearTimeout(timer);
  polling = true;
  let st = null;
  try {
    st = await api('state', { since: logSeq });
  } catch (e) {
    setClass($('#ss-dot'), 'dot bad');
    swap($('#ss-t'), '连不上软件');
    swap($('#ss-s'), '请关掉重新打开');
  }
  if (st) {
    logSeq = st.log_seq;
    ctx.state = st;
    applyState(st);
  }
  polling = false;
  const busy = ctx.state && Object.values(ctx.state.services).some(s => s.state === 'starting');
  timer = setTimeout(poll, again ? 30 : busy ? 350 : (document.hidden ? 2500 : 900));
  again = false;
}

function applyState(st) {
  const nav = st.nav, lvl = (st.ext || {}).level;
  setClass($('#ss-dot'), 'dot ' + nav.kind);
  swap($('#ss-t'), nav.title);
  swap($('#ss-s'), nav.sub);
  setClass($('#nav [data-page=ext] .badge-dot'), 'badge-dot' + (lvl === 'missing' ? ' bad' : ['old', 'disabled', 'moved'].includes(lvl) ? ' warn' : ''));
  setClass($('#nav [data-page=settings] .badge-dot'), 'badge-dot' + (!st.site || st.ai.state !== 'ok' ? ' warn' : ''));
  for (const [k, m] of Object.entries(PAGES)) {
    try { m.onState(st, ctx); } catch (e) { report('「' + k + '」页刷新出错', e); }     // 一页出错不连累别的页
  }
}

// ---------- 切页面 ----------
function route() {
  const m = location.hash.match(/^#\/([a-z]+)/);
  const page = m && PAGES[m[1]] ? m[1] : 'grade';
  if (!m || m[1] !== page) history.replaceState(null, '', '#/' + page);
  if (page === ctx.page) return;
  const old = ctx.page;
  ctx.page = page;
  for (const a of $$('#nav a')) a.classList.toggle('active', a.dataset.page === page);
  for (const [k, mod] of Object.entries(PAGES)) {
    $('#page-' + k).classList.toggle('active', k === page);
    if (k === old && mod.onHide) mod.onHide(ctx);
    if (k === page && mod.onShow) mod.onShow(ctx);
  }
}

async function boot() {
  try {
    ctx.boot = await api('boot');
  } catch (e) {
    document.body.append(el('div', { class: 'boot-fail' }, el('div', {}, icon('error'), el('h2', { text: '界面没能打开' }), el('p', { text: e.message }),
      el('p', { text: '请关掉软件重新打开。还不行的话，把「阅卷记录」文件夹里的「运行记录.log」发给给你软件的人。' }))));
    return;
  }
  ctx.state = ctx.boot.state;
  logSeq = ctx.state.log_seq;
  $('#brand-ver').textContent = '版本 ' + ctx.boot.version;
  $('#side-ver').textContent = ctx.boot.built ? ctx.boot.built + ' 打包' : '';
  $('#side-status').addEventListener('click', () => ctx.go('grade'));
  for (const [k, mod] of Object.entries(PAGES)) mod.init($('#page-' + k), ctx);
  applyState(ctx.state);
  history.replaceState(null, '', '#/' + (START_PAGE === 'service' ? 'grade' : START_PAGE && PAGES[START_PAGE] ? START_PAGE : 'grade'));
  window.addEventListener('hashchange', route);
  route();
  poll();
  if (ctx.boot.data_dir_lost) {
    informBox({ title: '阅卷记录的位置现在用不了', kind: 'warn', message: '设置里的位置：\n' + ctx.boot.data_dir_lost + '\n\n可能是移动硬盘没插上，或者那个文件夹写不进去。这次先存到：\n' + ctx.boot.data_root
      + '\n\n最好先关掉软件，把它接好再打开；不然这次阅卷的记录会和以前的分在两处。' });
  }
}

// ---------- 关窗口 ----------
// 点了窗口右上角的叉、还有网站在阅卷：窗口那边调这个，先问一声（别的对话框开着也问，压在最上面）
let asking = false;
window.yjAskClose = async () => {
  if (asking) return;
  asking = true;
  try {
    await ctx.handle(await api('quit', {}), async confirmed => {
      document.body.append(el('div', { class: 'veil' }, el('div', { class: 'veil-box' }, el('i', { class: 'spinner' }), el('span', { text: '正在关闭…' }))));
      return api('quit', { confirmed });
    });
  } finally {
    asking = false;
  }
};

// ---------- 右键菜单 ----------
// 输入框里是剪切 / 复制 / 粘贴 / 全选；选中了文字的地方（评语、运行记录、路径）是复制。别的地方什么也不弹
// （窗口里浏览器自己的右键菜单是关掉的，所以要自己画一个）
let menu = null;
function closeMenu() { if (menu) { menu.remove(); menu = null; } }
function openMenu(x, y, items) {
  closeMenu();
  menu = el('div', { class: 'ctxmenu' }, ...items.map(([text, ic, fn, off]) => el('button', { type: 'button', disabled: !!off, on: {
    mousedown: e => e.preventDefault(),          // 别让输入框丢了光标和选中的文字
    click: () => { closeMenu(); fn(); } } }, icon(ic), el('span', { text }))));
  document.body.append(menu);
  const r = menu.getBoundingClientRect();
  menu.style.left = Math.max(6, Math.min(x, innerWidth - r.width - 6)) + 'px';
  menu.style.top = Math.max(6, Math.min(y, innerHeight - r.height - 6)) + 'px';
}
const toClipboard = async text => { if (!(await api('clipboard/set', { text })).ok) toast('没能复制：剪贴板被别的程序占着，再试一次', 'warn'); };
document.addEventListener('contextmenu', e => {
  e.preventDefault();
  closeMenu();
  const t = e.target;
  if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') {
    if (t.disabled) return;
    t.focus();
    const a = t.selectionStart, b = t.selectionEnd, some = b > a && t.type !== 'password';     // Key 遮着的时候不给复制
    const put = text => { t.focus(); t.setRangeText(text, a, b, 'end'); t.dispatchEvent(new Event('input', { bubbles: true })); };
    openMenu(e.clientX, e.clientY, [
      ['剪切', 'cut', async () => { await toClipboard(t.value.slice(a, b)); put(''); }, !some],
      ['复制', 'copy', () => toClipboard(t.value.slice(a, b)), !some],
      ['粘贴', 'paste', async () => { const r = await api('clipboard/get'); if (r.text) put(t.tagName === 'TEXTAREA' ? r.text.replace(/\r\n?/g, '\n') : r.text.replace(/[\r\n]+/g, ' ').trim()); }],
      ['全选', 'select_all', () => { t.focus(); t.select(); }, !t.value],
    ]);
    return;
  }
  const text = t.closest && t.closest('.selectable, .log-lines, .comments, .path-box') ? selectedText() : '';
  if (text) openMenu(e.clientX, e.clientY, [['复制', 'copy', () => toClipboard(text)]]);
});
document.addEventListener('copy', e => {          // Ctrl+C 复制运行记录：一条一行
  if (isInput(document.activeElement)) return;
  const text = selectedText();
  if (text) { e.clipboardData.setData('text/plain', text); e.preventDefault(); }
});
const isInput = t => !!t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA');
document.addEventListener('mousedown', e => { if (menu && !menu.contains(e.target)) closeMenu(); }, true);
document.addEventListener('keydown', e => { if (menu) { if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); } closeMenu(); } }, true);
for (const ev of ['wheel', 'resize', 'blur']) window.addEventListener(ev, closeMenu, { passive: true });

// ---------- 别让浏览器内核自作主张 ----------
for (const ev of ['dragenter', 'dragover', 'drop']) window.addEventListener(ev, e => e.preventDefault());            // 把文件拖进窗口：默认会打开那个文件，界面就没了
document.addEventListener('dragstart', e => e.preventDefault());
document.addEventListener('auxclick', e => { if (e.target.closest && e.target.closest('a')) e.preventDefault(); });   // 链接只认左键直接点：中键、Ctrl / Shift + 点会另开浏览器窗口
document.addEventListener('click', e => { if ((e.ctrlKey || e.shiftKey || e.metaKey) && e.target.closest && e.target.closest('a')) e.preventDefault(); }, true);
document.addEventListener('wheel', e => { if (e.ctrlKey) e.preventDefault(); }, { passive: false });      // Ctrl + 滚轮会缩放整个界面（看原卷有自己的放大）
document.addEventListener('keydown', e => {
  if (e.ctrlKey && ['+', '-', '=', '0', 'p', 'f', 'r', 'g'].includes(e.key.toLowerCase())) e.preventDefault();
  else if (e.key === 'F5' || e.key === 'F3' || e.key === 'F7' || e.key === 'BrowserBack') e.preventDefault();
  else if (e.key === 'Escape' && !modalOpen() && isInput(e.target) && !e.defaultPrevented) e.target.blur();   // 输入框里按 Esc：松开输入框，接着就能用方向键翻页
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });

window.yjToast = toast;
boot();
