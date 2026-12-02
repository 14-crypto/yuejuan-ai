// 给分表：按给分点的、填空的、按等级的，三种表都在这里画。改了就调 save({rows: …})，不等后台，界面上先改好
import { el, icon, fmt } from './lib.js';

const NO_SIZING = !CSS.supports('field-sizing', 'content');      // 老一点的 WebView2 不认 field-sizing：用脚本量
export function grow(t) {
  if (!NO_SIZING || t.tagName !== 'TEXTAREA') return;
  const f = () => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; };
  t.addEventListener('input', f);
  requestAnimationFrame(f);
}
export const newId = () => Math.random().toString(16).slice(2, 8);
const toNum = v => { const s = String(v).replace(/[分\s]/g, '').replace('．', '.').replace('。', '.'); return s === '' || isNaN(Number(s)) ? null : Math.round(Number(s) * 100) / 100; };

function input(cls, value, opts, onText) {
  const t = el(opts.area ? 'textarea' : 'input', { class: cls, placeholder: opts.ph || '', spellcheck: 'false', rows: opts.area ? '1' : null, maxlength: opts.max || null, inputmode: opts.num ? 'decimal' : null, title: opts.title || null, data: opts.data || {} });
  t.value = value == null ? '' : value;
  t.addEventListener('input', () => onText(t.value, t));
  grow(t);
  return t;
}
// 分数框：↑ ↓ 加减；写得不对的标出来
export function scoreInput(value, onNum, opts = {}) {
  const t = input('sin' + (opts.cls ? ' ' + opts.cls : ''), value == null || value === 0 && opts.zeroEmpty ? '' : fmt(value), { num: true, max: 6, ph: opts.ph, data: { f: 'score' }, title: opts.title }, v => {
    const n = toNum(v);
    t.classList.toggle('miss', (n == null && !opts.optional) || (n != null && n < 0) || (n === 0 && !!opts.zeroEmpty));
    onNum(n);
  });
  if (opts.zeroEmpty && !value) t.classList.add('miss');
  t.addEventListener('keydown', e => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
    e.preventDefault();
    const n = Math.max(0, (toNum(t.value) || 0) + (e.key === 'ArrowUp' ? 1 : -1) * (e.shiftKey ? 0.5 : 1));
    t.value = fmt(n);
    t.dispatchEvent(new Event('input'));
  });
  t.addEventListener('focus', () => t.select());
  t.addEventListener('wheel', e => { if (document.activeElement === t) e.preventDefault(); }, { passive: false });
  return t;
}

// 回车：跳到下一行的同一格；最后一行就加一行。Ctrl + 回车：在这一行下面加一行
function rowKeys(node, body, add) {
  node.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing) return;
    const t = e.target, f = t.dataset && t.dataset.f;
    if (e.ctrlKey) { e.preventDefault(); add(node); return; }
    if (t.tagName === 'TEXTAREA' && (e.shiftKey || f === 'what' || f === 'note')) return;      // 文字框里回车就是换行
    e.preventDefault();
    const rows = [...body.children], n = rows[rows.indexOf(node) + 1];
    if (n) { const x = f && n.querySelector('[data-f="' + f + '"]'); (x || n.querySelector('input, textarea')).focus(); } else add(node);
  });
}

const del = fn => el('div', { class: 'del' }, el('button', { class: 'xbtn', type: 'button', title: '删掉这一行', on: { click: fn } }, icon('trash')));
function unsureLine(r, changed) {
  if (!r.unsure) return null;
  const line = el('div', { class: 'warnline' }, icon('warn'), el('span', { class: 'grow', text: r.unsure }), el('button', { type: 'button', text: '核对过了', on: { click: () => { r.unsure = ''; line.closest('.gt-r').classList.remove('unsure'); line.remove(); changed(); } } }));
  return line;
}
const freshLine = r => (r.fresh ? el('div', { class: 'freshline' }, icon('sparkle'), el('span', { text: '新加了规则' })) : null);

// q：这道题；save(字段)：存；onTotal()：合计可能变了。返回整张表的节点
export function buildTable(q, save, onTotal) {
  if (q.kind === 'levels') return levelsTable(q, save, onTotal);
  return rowsTable(q, save, onTotal, q.kind === 'blanks');
}

function rowsTable(q, save, onTotal, blanks) {
  const body = el('div'), rows = q.rows;
  const box = el('div', { class: 'gt' }, el('div', { class: 'gt-h' }, el('span', { text: blanks ? '空' : '小问' }), el('span', { text: blanks ? '标准答案' : '答到什么给分' }), el('span', { text: '分值' }), el('span')), body);
  const changed = () => { save({ rows }); onTotal(); };
  const redraw = () => body.replaceChildren(...rows.map(draw));
  function add(after) {
    const i = after ? [...body.children].indexOf(after) + 1 : rows.length, prev = rows[i - 1];
    const part = blanks && prev && /^\d+$/.test(prev.part) ? String(Number(prev.part) + 1) : blanks ? '' : (prev ? prev.part : '');
    const r = { id: newId(), part, what: '', note: '', score: prev ? prev.score : 0, partial: false, answers: blanks ? [''] : [], every: false, hint: '', unsure: '', fresh: false };
    rows.splice(i, 0, r);
    const node = draw(r);
    node.classList.add('in');
    body.insertBefore(node, body.children[i] || null);
    (node.querySelector(blanks ? '.achip input' : '[data-f="what"]') || node.querySelector('input')).focus();
    changed();
  }
  function draw(r) {
    const main = el('div'), node = el('div', { class: 'gt-r' + (r.fresh ? ' fresh' : r.unsure ? ' unsure' : ''), data: { id: r.id } });
    const part = input('gi part', r.part, { ph: blanks ? '题号' : '(1)', max: 30, data: { f: 'part' } }, v => { r.part = v; changed(); });
    if (blanks) main.append(answerChips(r, changed));
    else main.append(input('gi', r.what, { area: true, ph: r.answers.length ? '说明（可以不写）' : '答到什么给分', data: { f: 'what' } }, v => { r.what = v; changed(); }));
    main.append(input('gi note', r.note, { area: true, ph: blanks ? '说明：什么写法算、什么写法不算（可以不写）' : '补充：什么算、什么不算，分怎么给（可以不写）', data: { f: 'note' } }, v => { r.note = v; changed(); }));
    if (!blanks) {
      if (r.answers.length) main.append(el('div', { class: 'rtags' }, el('span', { class: 'conj', text: '结果由程序核对：' }), answerChips(r, changed, () => { r.answers = []; body.replaceChild(draw(r), node); changed(); })));
      const on = (key, text, title, flip) => {
        const b = el('button', { class: 'rtag' + (r[key] ? ' on' : ''), type: 'button', title }, r[key] ? icon('check') : null, text);
        b.addEventListener('click', flip);
        return b;
      };
      const tags = el('div', { class: 'rtags' + (r.partial ? '' : ' auto') }, on('partial', '可以给部分分', '打开：答对一部分就给一部分的分；关着：要么给满，要么 0 分', () => { r.partial = !r.partial; body.replaceChild(draw(r), node); changed(); }));
      if (!r.answers.length) tags.append(el('button', { class: 'rtag', type: 'button', title: '这一点看的是最后算出来的结果：把标准结果写上，AI 只抄学生写的，对不对由程序核对', text: '核对最后结果', on: { click: () => { r.answers = ['']; const n = draw(r); body.replaceChild(n, node); n.querySelector('.achip input').focus(); } } }));
      main.append(tags);
    }
    for (const x of [unsureLine(r, changed), freshLine(r)]) if (x) main.append(x);
    const score = scoreInput(r.score, n => { r.score = n || 0; changed(); }, { zeroEmpty: true, title: '↑ ↓ 加减 1 分，按住 Shift 加减半分' });
    node.append(el('div', {}, part), main, el('div', { class: 'sc' }, score, el('span', { text: '分' })),
      del(() => { const i = rows.indexOf(r); rows.splice(i, 1); node.remove(); changed(); const n = body.children[Math.min(i, rows.length - 1)]; if (n) n.querySelector('input, textarea').focus({ preventScroll: true }); }));
    rowKeys(node, body, add);
    return node;
  }
  redraw();
  box._add = () => add(null);
  return box;
}

// 认可的答案，一个一个的小块：直接改、回车加一个、空着就删掉
function answerChips(r, changed, onEmpty) {
  const wrap = el('div', { class: 'chipsin' });
  const write = () => { r.answers = [...wrap.querySelectorAll('.achip input')].map(x => x.value.trim()).filter(Boolean); changed(); };
  const every = () => wrap.querySelectorAll('.achip').length > 1;
  function chip(v, i) {
    const t = el('input', { spellcheck: 'false', placeholder: i ? '另一种写法' : '标准答案', maxlength: '200' });
    t.value = v;
    if (NO_SIZING) { const f = () => { t.style.width = Math.min(420, Math.max(44, [...t.value].reduce((a, c) => a + (c.charCodeAt(0) > 255 ? 15 : 9), 18))) + 'px'; }; t.addEventListener('input', f); f(); }
    const c = el('span', { class: 'achip' + (i && !r.every ? ' alt' : '') }, t, el('button', { type: 'button', tabindex: '-1', title: '去掉', on: { click: () => { c.remove(); write(); paint(); if (!wrap.querySelector('.achip') && onEmpty) onEmpty(); } } }, icon('close')));
    t.addEventListener('input', write);
    t.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.ctrlKey && !e.isComposing) { e.preventDefault(); e.stopPropagation(); if (t.value.trim()) addChip(); }
      else if (e.key === 'Backspace' && !t.value && wrap.querySelectorAll('.achip').length > 1) { e.preventDefault(); const p = c.previousElementSibling && c.previousElementSibling.closest('.achip') || wrap.querySelector('.achip'); c.remove(); write(); paint(); if (p && p.isConnected) p.querySelector('input').focus(); }
    });
    t.addEventListener('blur', () => setTimeout(() => { if (!t.value.trim() && !c.contains(document.activeElement) && wrap.querySelectorAll('.achip').length > 1) { c.remove(); write(); paint(); } }, 120));
    return c;
  }
  const more = el('button', { class: 'addchip', type: 'button', on: { click: () => addChip() } }, icon('add'), el('span', { text: '另一种写法' }));
  const all = el('button', { class: 'rtag', type: 'button', title: '比如“-1 或 -1/2”两个值都要写出来才对', on: { click: () => { r.every = !r.every; write(); paint(); } } });
  function addChip() { const c = chip('', wrap.querySelectorAll('.achip').length); wrap.insertBefore(c, more); paint(); c.querySelector('input').focus(); }
  function paint() {
    if (!every()) r.every = false;
    [...wrap.querySelectorAll('.conj')].forEach(x => x.remove());
    const cs = [...wrap.querySelectorAll('.achip')];
    cs.forEach((c, i) => { c.className = 'achip' + (i && !r.every ? ' alt' : ''); if (i) wrap.insertBefore(el('span', { class: 'conj', text: r.every ? '和' : '或' }), c); });
    more.lastChild.textContent = r.every ? '再加一个值' : '另一种写法';
    all.style.display = every() ? '' : 'none';
    all.className = 'rtag' + (r.every ? ' on' : '');
    all.replaceChildren(...(r.every ? [icon('check')] : []), '都写出来才对');
  }
  (r.answers.length ? r.answers : ['']).forEach((v, i) => wrap.append(chip(v, i)));
  wrap.append(more, all);
  paint();
  return wrap;
}

function levelsTable(q, save, onTotal) {
  const body = el('div'), rows = q.levels, changed = () => { save({ levels: rows }); onTotal(); };
  const box = el('div', { class: 'gt lv' }, el('div', { class: 'gt-h' }, el('span', { text: '档次' }), el('span', { text: '分数段' }), el('span', { text: '什么样的卷子属于这一档' }), el('span')), body);
  function add(after) {
    const i = after ? [...body.children].indexOf(after) + 1 : rows.length;
    const r = { id: newId(), name: '', min: 0, max: rows[i - 1] ? Math.max(0, rows[i - 1].min - 1) : 0, what: '', unsure: '', fresh: false };
    rows.splice(i, 0, r);
    const node = draw(r);
    node.classList.add('in');
    body.insertBefore(node, body.children[i] || null);
    node.querySelector('input').focus();
    changed();
  }
  function draw(r) {
    const node = el('div', { class: 'gt-r' + (r.fresh ? ' fresh' : r.unsure ? ' unsure' : ''), data: { id: r.id } });
    const main = el('div', {}, input('gi', r.what, { area: true, ph: '写得好坏的标准，AI 照着它定档', data: { f: 'what' } }, v => { r.what = v; changed(); }));
    const u = unsureLine(r, changed);
    if (u) main.append(u);
    node.append(el('div', {}, input('gi part', r.name, { ph: '一类文', max: 30, data: { f: 'part' } }, v => { r.name = v; changed(); })),
      el('div', { class: 'range' }, scoreInput(r.min, n => { r.min = n || 0; changed(); }, { title: '最低分' }), '～', scoreInput(r.max, n => { r.max = n || 0; changed(); }, { title: '最高分', zeroEmpty: true })),
      main, del(() => { rows.splice(rows.indexOf(r), 1); node.remove(); changed(); }));
    rowKeys(node, body, add);
    return node;
  }
  body.append(...rows.map(draw));
  box._add = () => add(null);
  return box;
}

// 作文的加减分：开关 + 几个数，打开哪项就管哪项
export function essayBox(q, save) {
  const e = q.essay;
  const box = el('div', { class: 'essay' });
  const write = () => save({ essay: e });
  const n = (obj, key, opts = {}) => scoreInput(obj[key], v => { if (v == null && opts.optional) delete obj[key]; else obj[key] = v == null ? 0 : v; write(); }, opts);
  function line(key, name, make, parts) {
    const row = el('div', { class: 'es-r' }), b = el('div', { class: 'es-b' }), sw = el('button', { class: 'switch', type: 'button', role: 'switch', title: name });
    const paint = () => { const on = e[key] !== undefined; row.classList.toggle('off', !on); sw.classList.toggle('on', on); sw.setAttribute('aria-checked', on); b.replaceChildren(...parts(on ? e[key] : make())); };
    sw.addEventListener('click', () => { if (e[key] !== undefined) delete e[key]; else e[key] = make(); paint(); write(); });
    row.append(el('div', { class: 'es-n', text: name }), b, sw);
    paint();
    box.append(row);
  }
  line('words', '字数', () => ({ full: 800, per: 50, minus: 1 }), w => ['不少于', n(w, 'full'), '字，每少', n(w, 'per'), '字扣', n(w, 'minus'), '分；不够字数的最高', n(w, 'cap', { optional: true, ph: '不限' }), '分']);
  line('typo', '错别字', () => ({ each: 1, max: 5 }), w => ['每个扣', n(w, 'each'), '分，最多扣', n(w, 'max'), '分']);
  line('title', '没写标题', () => 2, v => ['扣', scoreInput(v, x => { e.title = x || 0; write(); }), '分']);
  line('unfinished', '没写完', () => Math.round((q.full || 60) * 2 / 3), v => ['最高', scoreInput(v, x => { e.unfinished = x || 0; write(); }), '分']);
  line('neat', '卷面', () => ({ good: 1, bad: -1, mess: -1 }), w => ['字迹优美加', n(w, 'good'), '分，潦草扣', scoreInput(Math.abs(w.bad), x => { w.bad = -(x || 0); write(); }), '分，涂改多扣', scoreInput(Math.abs(w.mess), x => { w.mess = -(x || 0); write(); }), '分']);
  return box;
}
