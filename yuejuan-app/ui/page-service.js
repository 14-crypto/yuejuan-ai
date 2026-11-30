// 「服务」页：选中网站的大卡片（启动 / 停止）+「开始阅卷前」清单 + 运行记录
import { api, el, button, setButton, icon, swap, setClass, when } from './lib.js';

let R = {};          // 页面上的元素
let shownSite;       // 现在大卡片显示的是哪个网站

export function init(root, ctx) {
  const inner = el('div', { class: 'page-inner' });
  root.append(inner);
  R.change = el('a', { class: 'link', href: '#/settings', text: '更换阅卷网站 ›' });
  R.sub = el('p', { class: 'sub', id: 'svc-sub' });
  inner.append(el('div', { class: 'page-head' }, el('div', { class: 'grow' }, el('h1', { text: '服务' }), R.sub), R.change));
  R.heroWrap = el('div');
  inner.append(R.heroWrap);

  R.headline = el('span', { class: 'pill plain', id: 'svc-headline' });
  R.steps = el('ol', { class: 'steps', id: 'svc-steps' });
  R.check = el('section', { class: 'card card-pad' },
    el('div', { class: 'card-head' }, el('div', { class: 'grow' }, el('h3', { text: '开始阅卷前' })), R.headline), R.steps);
  inner.append(R.check);

  R.lines = el('div', { class: 'log-lines', tabindex: '0', id: 'svc-log' });
  R.empty = el('div', { class: 'log-empty', text: '软件和 AI 在做什么，都会写在这里。' });
  R.lines.append(R.empty);
  inner.append(el('section', { class: 'card logbox' },
    el('div', { class: 'lb-head' }, el('h3', { text: '运行记录' }), el('span', { class: 'hint', text: '软件和 AI 在做什么，这里都看得到' }), el('span', { style: { flex: 1 } }),
      button('清空', { kind: 'ghost', size: 'sm', icon: 'trash', id: 'svc-clear', onClick: async () => { await api('log/clear'); R.lines.replaceChildren(R.empty); } })),
    R.lines));
  R.ctx = ctx;
}

function hero(ctx, site) {
  R.heroWrap.replaceChildren();
  shownSite = site;
  if (!site) {
    R.sub.textContent = '先选择你使用的阅卷网站，再启动服务。';
    R.change.style.display = 'none';
    R.check.style.display = 'none';
    R.heroWrap.append(el('section', { class: 'card empty' },
      el('div', { class: 'e-ic' }, icon('globe')), el('h2', { text: '还没有选择阅卷网站' }),
      el('p', { text: '先去「设置」里选一个你使用的阅卷网站，再回来启动服务。' }),
      button('去选择', { kind: 'primary', icon: 'gear', id: 'svc-pick', onClick: () => ctx.go('settings') })));
    return;
  }
  const p = ctx.platform(site);
  R.sub.textContent = '阅卷期间请保持本窗口开启，可以最小化。';
  R.change.style.display = '';
  R.check.style.display = '';
  R.dot = el('span', { class: 'dot' });
  R.chip = el('span', { class: 'pill', id: 'svc-chip' });
  R.detail = el('div', { class: 'hero-sub', id: 'svc-detail' });
  R.btn = button('启动', { kind: 'primary', size: 'lg', icon: 'play', id: 'svc-btn', onClick: () => toggle(ctx) });
  R.heroWrap.append(el('section', { class: 'card hero' },
    el('div', { class: 'avatar xl', style: { background: p.avatar[1], color: p.avatar[2] } }, p.avatar[0], R.dot),
    el('div', { class: 'grow' }, el('div', { class: 'hero-title' }, el('h2', { text: p.name }), R.chip), R.detail),
    R.btn));
}

async function toggle(ctx) {
  const site = shownSite;
  if (R.btn.disabled) return;
  R.btn.disabled = true;
  try {
    const res = await api('service/toggle', { key: site });
    await ctx.handle(res, confirmed => api('service/replace', { key: site, confirmed }));
  } finally {
    R.btn.disabled = false;
  }
}

export function onState(st, ctx) {
  if (st.site !== shownSite || !R.heroWrap.firstChild) hero(ctx, st.site);
  if (st.site) {
    const s = st.services[st.site];
    const p = ctx.platform(st.site);
    setClass(R.dot, 'dot ' + ({ on: 'on', starting: 'wait', busy: 'bad', stale: 'warn', nokey: 'warn', error: 'bad' }[s.state] || ''));
    setClass(R.chip, 'pill ' + s.chip[0]);
    swap(R.chip, s.chip[1]);
    swap(R.detail, p.domain + '  ·  ' + s.detail);
    const [text, kind, ic] = s.button, busy = s.state === 'starting';
    setButton(R.btn, text, ic, busy);
    setClass(R.btn, 'btn lg ' + kind + (busy ? ' loading' : ''));
    checklist(st.checklist, ctx);
  }
  if (st.log && st.log.length) addLines(st.log, ctx);
}

function checklist(c, ctx) {
  setClass(R.headline, 'pill plain ' + (c.headline_kind === 'ok' ? 'ok' : 'warn'));
  swap(R.headline, c.headline);
  c.rows.forEach((row, i) => {
    let li = R.steps.children[i];
    if (!li) R.steps.append(li = el('li', { data: { key: row.key } }));
    when(li, row, () => li.replaceChildren(...stepRow(row, i, ctx)));      // 这一步的情况变了才重画它：不然一秒一次，按下和松开之间链接被换掉，点击就丢了
  });
}

function stepRow(row, i, ctx) {
  const no = el('span', { class: 'step-no ' + (row.state === 'todo' ? '' : row.state) });
  if (row.state === 'done') no.append(icon('check'));
  else if (row.state === 'warn' || row.state === 'bad') no.append(icon(row.state === 'bad' ? 'close' : 'warn'));
  else no.textContent = i + 1;
  const out = [no, el('div', { class: 'grow' }, el('div', { class: 'st', text: row.title }), el('div', { class: 'ss', text: row.sub }))];
  if (row.chip) out.push(el('span', { class: 'pill ' + row.chip_kind, text: row.chip }));
  if (row.link) out.push(el('a', { class: 'link', text: row.link + ' ›', on: { click: () => go(row.key, ctx) } }));
  return out;
}

function go(key, ctx) {
  if (key === 'key') ctx.go('settings', { focus: ctx.state.ai.state === 'nobase' ? 'base' : 'key' });
  else if (key === 'ext') ctx.go('ext');
  else if (key === 'run' && shownSite) toggle(ctx);
}

function addLines(lines, ctx) {
  const box = R.lines;
  const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 24;
  if (R.empty.isConnected) R.empty.remove();
  const root = ctx.boot.data_root;
  const frag = document.createDocumentFragment();
  for (const [, stamp, tag, msg, err] of lines) {
    const p = ctx.boot.platforms.find(x => x.name === tag);
    const text = tag === '程序' ? msg : msg.split(root).join('阅卷记录');
    frag.append(el('div', { class: 'l' + (err ? ' err' : '') },
      el('span', { class: 't', text: stamp }), el('span', { class: 's', text: tag === '程序' ? '系统' : tag, style: { color: p ? p.avatar[2] : '#64748B' } }),
      el('span', { class: 'm', text })));
  }
  box.append(frag);
  while (box.childElementCount > 2500) box.firstElementChild.remove();
  if (atEnd) box.scrollTop = box.scrollHeight;      // 他自己往上翻着看的时候不拉回底部
}
