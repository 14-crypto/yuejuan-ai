// 公共的小工具：和软件通话（api）、拼页面元素（el）、图标、对话框、提示条
const TOKEN = (() => {
  const m = location.hash.match(/[#&]t=([^&]+)/);
  if (m) sessionStorage.setItem('yjt', m[1]);
  return (m && m[1]) || sessionStorage.getItem('yjt') || '';
})();
export const START_PAGE = (() => { const m = location.hash.match(/[#&]p=([a-z]+)/); return m ? m[1] : ''; })();

export async function api(name, body = {}) {
  let r;
  try {
    r = await fetch('/api/' + name, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-YJ-Token': TOKEN }, body: JSON.stringify(body),
    });
  } catch (e) {
    throw new Error('连不上软件，请关掉重新打开');
  }
  let data = null;
  try { data = await r.json(); } catch (e) { /* 不是 JSON */ }
  if (!r.ok) throw new Error((data && data.error) || ('HTTP ' + r.status));
  return data || {};
}

// v 是图的版本（修改时间 + 大小）：图换了地址就变，网页才会重新取
export const imgUrl = (site, id, i, v) => `/img?site=${encodeURIComponent(site)}&id=${encodeURIComponent(id)}&i=${i}&v=${encodeURIComponent(v || '')}&t=${encodeURIComponent(TOKEN)}`;

// 题目、答案的图；w 给了就是缩略图（多宽）
export const qimgUrl = (id, f, w) => `/qimg?id=${encodeURIComponent(id)}&f=${encodeURIComponent(f)}${w ? '&w=' + w : ''}&t=${encodeURIComponent(TOKEN)}`;
// 放一个文件进来
export async function upload(site, id, slot, file) {
  const q = new URLSearchParams({ site, id, slot, name: file.name || '图片.png' });
  let r;
  try { r = await fetch('/upload?' + q, { method: 'POST', headers: { 'X-YJ-Token': TOKEN, 'Content-Type': 'application/octet-stream' }, body: file }); } catch (e) { throw new Error('连不上软件，请关掉重新打开'); }
  let d = null;
  try { d = await r.json(); } catch (e) { /* 不是 JSON */ }
  if (!r.ok) throw new Error((d && d.error) || 'HTTP ' + r.status);
  return d || {};
}

// Segoe Fluent Icons 的码位（Windows 自带的图标字体）
export const ICONS = {
  play: 'E768', stop: 'E71A', refresh: 'E72C', copy: 'E8C8', paste: 'E77F', cut: 'E8C6', folder: 'E8B7', folder_open: 'ED25', external: 'E8A7',
  eye: 'E7B3', eye_off: 'ED1A', check: 'E73E', close: 'E711', info: 'E946', warn: 'E7BA', error: 'E783', key: 'E192', search: 'E721',
  trash: 'E74D', left: 'E76B', right: 'E76C', down: 'E70D', up: 'E70E', doc: 'E8A5', list: 'E8FD', puzzle: 'EA86', gear: 'E713',
  globe: 'E774', pulse: 'E9D9', image: 'EB9F', zoom_in: 'E8A3', zoom_out: 'E71F', fit: 'E9A6', accept: 'E8FB', help: 'E897',
  download: 'E896', report: 'E9F9', back: 'E72B', forward: 'E72A', chev: 'E76C', sparkle: 'E945', loading: 'E895', sidebar: 'E8A0',
  select_all: 'E8B3', add: 'E710', upload: 'E898', camera: 'E722', crop: 'E7A8', edit: 'E70F', bulb: 'EA80', more: 'E712',
};
export const icon = (name, cls = '') => {
  const i = document.createElement('i');
  i.className = 'ic' + (cls ? ' ' + cls : '');
  i.dataset.g = String.fromCharCode(parseInt(ICONS[name] || 'E946', 16));   // 用 CSS 画（.ic::before），文字里不带图标字
  i.setAttribute('aria-hidden', 'true');
  return i;
};

// el('div', {class:'x', text:'…', on:{click:fn}, data:{…}, style:{…}}, 子元素…)：值是 null / false 的属性、子元素都跳过
export function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k === 'on') for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
    else if (k === 'style') Object.assign(e.style, v);
    else if (k === 'data') for (const [dk, dv] of Object.entries(v)) e.dataset[dk] = dv;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat()) {
    if (c == null || c === false || c === '') continue;
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// 界面每秒刷新一次状态：没变的地方一个字都不动——不打断正在点的按钮（按下和松开之间元素被换掉，点击就丢了）、选中的文字、转圈的动画
export function swap(node, text) { text = text == null ? '' : String(text); if (node.textContent !== text) node.textContent = text; }
export function setClass(node, cls) { if (node.className !== cls) node.className = cls; }
export function when(node, value, fn) { const key = JSON.stringify(value); if (node._key !== key) { node._key = key; fn(node); } }   // value 变了才调 fn 重画

// 按钮。opts: kind(primary/secondary/ghost/danger/danger-fill), size(sm/lg), icon, id, title, onClick
export function button(text, opts = {}) {
  const b = el('button', { class: ['btn', opts.kind || 'secondary', opts.size || ''].join(' ').trim(), type: 'button', title: opts.title || null, id: opts.id || null });
  setButton(b, text, opts.icon);
  if (opts.onClick) b.addEventListener('click', opts.onClick);
  return b;
}
export function setButton(b, text, iconName, loading = false) {
  const key = text + '|' + (iconName || '') + '|' + !!loading;
  if (b._btn === key) return;
  b._btn = key;
  b.replaceChildren();
  if (iconName && iconName !== 'loading') b.append(icon(iconName));
  b.append(el('span', { text }));
  b.classList.toggle('loading', !!loading || iconName === 'loading');
}

// ---------- 提示条 ----------
export function toast(text, kind = 'ok', ms = 2600) {
  const root = document.getElementById('toast-root');
  for (const t of root.children) if (t.textContent === text && !t.classList.contains('out')) return;   // 一样的话不叠好几条
  const t = el('div', { class: 'toast ' + kind }, icon(kind === 'ok' ? 'check' : kind === 'bad' ? 'error' : kind === 'warn' ? 'warn' : 'info'), el('span', { text }));
  root.append(t);
  setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 250); }, ms);
}

// 打开文件夹 / 文件：打不开就说一声
export async function openPath(what) {
  const res = await api('open', { what });
  if (!res.ok) informBox({ title: '没能打开', message: res.error || '原因不明', kind: 'warn' });
}

// ---------- 对话框 ----------
const stack = [];
export const modalOpen = () => stack.length > 0;
// build(close) 返回 { box, onKey(e, close), dismiss }；dismiss 为真时点对话框外面也能关（只给"选模型"用：确认框不行，免得手滑点一下就当成取消）
function modal(build) {
  return new Promise(resolve => {
    const app = document.getElementById('app'), before = document.activeElement;
    const back = el('div', { class: 'modal-back' });
    const me = {};
    const close = v => {
      const i = stack.indexOf(me);
      if (i < 0) return;
      stack.splice(i, 1);
      document.removeEventListener('keydown', onKey, true);
      back.remove();
      if (!stack.length) {
        app.inert = false;
        if (before && before !== document.body && before.isConnected) before.focus({ preventScroll: true });
      }
      resolve(v);
    };
    const { box, onKey: keyFn, dismiss } = build(close);
    const onKey = e => {
      if (stack[stack.length - 1] !== me) return;      // 上面还压着一个：键盘归上面那个
      if (e.key === 'Tab') {                           // Tab 只在对话框里转
        const f = [...back.querySelectorAll('button, input, textarea')].filter(x => !x.disabled && x.offsetParent);
        e.preventDefault();
        if (f.length) f[(f.indexOf(document.activeElement) + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus();
        return;
      }
      // 焦点停在对话框里的某个按钮上：回车 / 空格就是按那个按钮（比如「取消」），不能当成「确定」
      const a = document.activeElement;
      if ((e.key === 'Enter' || e.key === ' ') && a && a.tagName === 'BUTTON' && back.contains(a)) { e.stopPropagation(); return; }
      if (keyFn) keyFn(e, close);
      e.stopPropagation();
    };
    document.addEventListener('keydown', onKey, true);
    if (dismiss) back.addEventListener('mousedown', e => { if (e.target === back) close(null); });
    back.append(box);
    document.body.append(back);
    stack.push(me);
    app.inert = true;                                  // 对话框开着的时候，后面的界面点不了
    const f = box.querySelector('[data-autofocus]') || box.querySelector('.btn.primary, .btn.danger-fill');
    (f || box).focus({ preventScroll: true });
  });
}
const KIND_ICON = { info: 'info', warn: 'warn', bad: 'error', ok: 'check' };
function dialog(kind, title, message, ...buttons) {
  return el('div', { class: 'modal', role: 'dialog', 'aria-label': title, tabindex: '-1' },
    el('div', { class: 'm-body' }, el('div', { class: 'm-ic ' + kind }, icon(KIND_ICON[kind] || 'info')),
      el('div', { class: 'grow' }, el('div', { class: 'm-t', text: title }), el('div', { class: 'm-msg', text: message }))),
    el('div', { class: 'm-foot' }, ...buttons));
}
export function confirmBox({ title, message, ok = '确定', cancel = '取消', kind = 'warn', danger = false }) {
  return modal(close => ({
    box: dialog(kind, title, message, button(cancel, { kind: 'secondary', onClick: () => close(false) }),
      button(ok, { kind: danger ? 'danger-fill' : 'primary', onClick: () => close(true) })),
    onKey: (e, c) => { if (e.key === 'Escape') { e.preventDefault(); c(false); } else if (e.key === 'Enter') { e.preventDefault(); c(true); } },
  }));
}
export function informBox({ title, message, kind = 'info', ok = '知道了' }) {
  return modal(close => ({
    box: dialog(kind, title, message, button(ok, { kind: 'primary', onClick: () => close(true) })),
    onKey: (e, c) => { if (e.key === 'Escape' || e.key === 'Enter') { e.preventDefault(); c(true); } },
  }));
}
export const openModal = modal;

// ---------- 弹出的小菜单 ----------
// anchor：从哪个按钮弹出来；kids：菜单里的东西（.pop-i）；side：'right' 就和按钮右边对齐
let popEl = null;
export function closePop() { if (popEl) { popEl.anchor.classList.remove('open'); popEl.box.remove(); popEl = null; } }
export function pop(anchor, kids, side) {
  if (popEl && popEl.anchor === anchor) return closePop();
  closePop();
  const box = el('div', { class: 'pop', style: { maxHeight: '60vh', overflow: 'auto' } }, ...kids);
  document.body.append(box);
  const a = anchor.getBoundingClientRect(), b = box.getBoundingClientRect();
  box.style.left = Math.max(8, Math.min(side === 'right' ? a.right - b.width : a.left, innerWidth - b.width - 8)) + 'px';
  box.style.top = (a.bottom + 8 + b.height > innerHeight ? Math.max(8, a.top - b.height - 8) : a.bottom + 8) + 'px';
  anchor.classList.add('open');
  popEl = { anchor, box };
}
document.addEventListener('mousedown', e => { if (popEl && !popEl.box.contains(e.target) && !popEl.anchor.contains(e.target)) closePop(); }, true);
document.addEventListener('keydown', e => { if (popEl && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closePop(); } }, true);
window.addEventListener('resize', closePop);

// ---------- 零碎 ----------
// 考试的名字去掉学年、学期这些，地方小的时候用
export const shortExam = t => (t || '').replace(/\d{4} ?[～~—–-]+ ?\d{4} ?(学年)?度?/g, '').replace(/第?[一二上下]学期/g, '').replace(/^[\s·,，]+/, '').slice(0, 14) || t;
export const fmt = v => (v == null ? '—' : (Number.isInteger(v) ? String(v) : String(+(+v).toFixed(2))));
export const isTyping = e => { const t = e.target; return t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable); };

// 选中的文字。运行记录里一条是"时间 / 来源 / 内容"三格，直接复制会拆成三行：这里拼回一条一行
export function selectedText() {
  const sel = getSelection();
  if (!sel.rangeCount || sel.isCollapsed) return '';
  const range = sel.getRangeAt(0);
  const box = (range.commonAncestorContainer.nodeType === 1 ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement).closest('.log-lines');
  if (!box) return String(sel);
  const rows = [...box.querySelectorAll('.l')].filter(l => range.intersectsNode(l));
  if (rows.length < 2) return String(sel).replace(/\n+/g, '  ');
  return rows.map(l => [...l.children].map(x => x.textContent).join('  ')).join('\n');
}

// 一个给分点：哪一问、要答什么、得了几分、为什么（日志页、「看一份」共用）。all：要答什么写全，不然只留两行
export function ptRow(p, all) {
  const unknown = p.got == null && p.full != null, cls = p.add != null ? (p.add > 0 ? 'ok' : 'bad') : unknown ? 'doubt' : p.full == null ? '' : p.got >= p.full ? 'ok' : p.got > 0 ? 'part' : p.blank ? 'bad' : 'zero';      // 没得分的给分点用灰色，写错的空才用红色（和网页上的面板一样）
  const score = p.add != null ? [(p.add > 0 ? '+' : '−') + fmt(Math.abs(p.add))] : p.full == null ? null : [unknown ? '？' : fmt(p.got), el('small', { text: ' / ' + fmt(p.full) })];
  return el('div', { class: 'pt ' + cls + (all ? ' all' : '') },
    el('div', { class: 'pw' }, p.n ? el('b', { text: p.n }) : null, p.blank ? (p.read ? el('span', { class: 'pr', text: p.read }) : el('i', { text: '没写' })) : p.full == null ? null : p.what || null),
    score ? el('div', { class: 'ps num' }, ...score) : null,
    !p.blank && p.read ? el('div', { class: 'py', text: '写的是：' + p.read }) : null,
    p.why ? el('div', { class: 'py', text: p.why }) : null);
}
