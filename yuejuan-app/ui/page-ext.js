// 「浏览器扩展」页：检测结果横幅 + 五步安装 + 常见问题
import { api, el, button, setButton, icon, informBox, toast, openPath, swap, setClass, when } from './lib.js';

let R = {};
const FAQ = [
  ['点了“打开 Edge 并复制地址”，浏览器开了，可是没有进到扩展管理页',
    '这是正常的：浏览器不允许别的程序直接打开它自己的内部页面。照浏览器里那个提示页做就行：按 Ctrl+L，再按 Ctrl+V（地址已经复制好了），最后按回车。'],
  ['网页上方出现黄色提示“没连上本地的 AI 阅卷程序”',
    '说明本软件没开，或者没在「改卷」页点「启动」，或者「改卷」页右上角选的不是你正在用的网站。处理好后点提示里的「重试」。'],
  ['明明装好了，这里却一直显示“还没有检测到”',
    '先点上面的「重新检测」。软件目前认得 Edge 和 Chrome 的设置；只要扩展真的连上了软件，上面就会显示“运行正常”，不用管这一条。'],
  ['用 Chrome 时，每次启动浏览器都提示“请停用以开发者模式运行的扩展程序”',
    '这是 Chrome 对这类扩展的固定提醒，直接关掉这个提示就行，不要点“停用”。'],
];
const KIND = { ok: 'ok', installed: 'ok', old: 'warn', disabled: 'warn', moved: 'warn', missing: 'bad' };

function step(n, title, desc, ...extra) {
  return el('li', {}, el('div', { class: 'g-no', text: n }),
    el('div', { class: 'grow' }, el('div', { class: 'g-t', text: title }), desc ? el('div', { class: 'g-d', text: desc }) : null, ...extra));
}

export function init(root, ctx) {
  R.ctx = ctx;
  const inner = el('div', { class: 'page-inner', style: { maxWidth: '920px' } });
  root.append(inner);
  inner.append(el('div', { class: 'page-head' }, el('div', { class: 'grow' }, el('h1', { text: '浏览器扩展' }),
    el('p', { class: 'sub', text: '装好扩展后，打开阅卷网页，AI 阅卷面板会自动出现在页面上。' }))));

  R.bIc = el('div', { class: 'b-ic' }, icon('refresh'));
  R.bT = el('div', { class: 'b-t', id: 'ext-title', text: '正在检测…' });
  R.bD = el('div', { class: 'b-d' });
  R.bN = el('div', { class: 'b-n' });
  R.recheck = button('重新检测', { kind: 'secondary', icon: 'refresh', id: 'ext-recheck', onClick: recheck });
  R.banner = el('section', { class: 'banner', id: 'ext-banner' }, R.bIc, el('div', { class: 'grow' }, R.bT, R.bD, R.bN), R.recheck);
  inner.append(R.banner);

  const browsers = ctx.boot.browsers;
  const row1 = el('div', { class: 'btn-row', style: { marginTop: '12px' } });
  browsers.forEach((name, i) => row1.append(button('打开 ' + name + ' 并复制地址', { kind: i === 0 ? 'primary' : 'secondary', icon: 'external', id: 'ext-open-' + name.toLowerCase(), onClick: () => openBrowser(name) })));
  if (browsers.length) row1.append(button('只复制地址', { kind: 'secondary', icon: 'copy', id: 'ext-copy-addr', onClick: () => copyAddr(browsers[0]) }));
  else row1.append(el('span', { class: 'note warn', style: { marginTop: 0 }, text: '没有在这台电脑上找到 Edge 或 Chrome，请自己打开浏览器，在地址栏输入 edge://extensions 再回车。' }));
  R.openHint = el('div', { class: 'note', id: 'ext-hint', style: { display: 'none' } });
  R.copied = el('span', { class: 'note ok', id: 'ext-copied', style: { marginTop: 0 } });
  const path = el('div', { class: 'path-box selectable', id: 'ext-path', text: ctx.boot.ext_dir || '（扩展文件夹没能生成：请把软件放到一个可以写入的文件夹里再打开）' });
  inner.append(el('section', { class: 'card card-pad' },
    el('div', { class: 'card-head' }, el('div', { class: 'ch-ic' }, icon('list')), el('div', { class: 'grow' },
      el('div', { class: 'ch-t', text: '安装步骤（只需做一次，大约一分钟）' }),
      el('div', { class: 'ch-s', text: '按顺序做，每一步都在你自己的浏览器里点几下。装好后，上面的状态会自动变成绿色。' }))),
    el('ol', { class: 'guide' },
      step(1, '打开浏览器的“扩展管理页”', '浏览器不允许别的程序直接打开它自己的内部页面，所以要你自己进去一下，很简单：点下面的按钮，软件会帮你打开浏览器，并把地址复制好；然后在浏览器里按 Ctrl+L，再按 Ctrl+V，最后按回车。\n也可以在浏览器里点右上角的拼图图标，再点「管理扩展」。', row1, R.openHint),
      step(2, '打开「开发人员模式」开关', '把这个开关打开。\nEdge：在扩展管理页左侧栏的底部；Chrome：在页面右上角。'),
      step(3, '点「加载解压缩的扩展」', '开关打开后，页面上方会出现几个按钮，点「加载解压缩的扩展」。\nChrome 里这个按钮叫「加载已解压的扩展程序」。'),
      step(4, '在弹出的窗口里，选中下面这个文件夹，再点「选择文件夹」', null, path,
        el('div', { class: 'btn-row', style: { marginTop: '10px' } },
          button('复制路径', { kind: 'secondary', icon: 'copy', id: 'ext-copy-path', onClick: copyPath }),
          button('打开文件夹', { kind: 'secondary', icon: 'folder_open', id: 'ext-open-dir', onClick: () => openPath('ext_dir') }), R.copied),
        el('div', { class: 'g-d', style: { color: 'var(--text-3)', marginTop: '8px' }, text: '找不到的话：点「复制路径」，在弹出窗口最上面的地址栏里粘贴（Ctrl+V）并回车，再点「选择文件夹」。' })),
      step(5, '看到「AI 阅卷助手」，开关是打开的，就装好了', '回到这一页，上面的状态会在几秒内自动变成绿色。装好之后，这个文件夹不要删除，也不要移动。'))));

  const faq = el('section', { class: 'card card-pad' },
    el('div', { class: 'card-head' }, el('div', { class: 'ch-ic amber' }, icon('help')), el('div', { class: 'grow' },
      el('div', { class: 'ch-t', text: '常见问题' }), el('div', { class: 'ch-s', text: '点一下问题，看怎么解决。' }))));
  for (const [q, a] of FAQ) {
    const item = el('div', { class: 'faq-item' });
    item.append(el('div', { class: 'faq-q', on: { click: () => item.classList.toggle('open') } }, icon('chev'), el('span', { text: q })),
      el('div', { class: 'faq-a' }, el('div', { text: a })));
    faq.append(item);
  }
  inner.append(faq);
}

export function onShow() { api('ext/recheck'); }

export function onState(st) {
  const r = st.ext || {};
  const kind = KIND[r.level] || '';
  setClass(R.banner, 'banner ' + kind);
  when(R.bIc, kind, () => R.bIc.replaceChildren(icon(kind === 'ok' ? 'check' : kind === 'warn' ? 'warn' : kind === 'bad' ? 'close' : 'refresh')));
  swap(R.bT, r.title || '正在检测…');
  swap(R.bD, r.detail || '');
  swap(R.bN, st.hub_error && r.level !== 'ok' ? '提示：' + st.hub_error : '');
}

async function recheck() {
  setButton(R.recheck, '检测中…', 'refresh', true);
  try {
    await api('ext/recheck');
    await new Promise(r => setTimeout(r, 900));
  } finally {
    setButton(R.recheck, '重新检测', 'refresh');
  }
  R.ctx.refresh();
}

function hint(res, browser) {
  if (!res) return;
  R.openHint.style.display = '';
  const keys = '请到浏览器里：按 Ctrl+L → 按 Ctrl+V → 按回车。';
  if (!res.copied) {      // 剪贴板正被别的程序占着，没复制成：让他自己输地址
    setClass(R.openHint, 'note warn');
    swap(R.openHint, (res.opened ? '已打开 ' + browser + '，但' : '') + '地址没能复制（剪贴板被别的程序占着）：请在浏览器地址栏里自己输入 ' + res.address + ' 再按回车，或者再点一次。');
  } else if (res.failed) {
    setClass(R.openHint, 'note warn');
    swap(R.openHint, '没能自动打开 ' + browser + '，但地址「' + res.address + '」已经复制好了：请自己打开浏览器，按 Ctrl+L，再按 Ctrl+V，最后按回车。');
  } else {
    setClass(R.openHint, 'note ok');
    swap(R.openHint, (res.opened ? '已打开 ' + browser + '，' : '') + '地址「' + res.address + '」已复制。' + keys);
  }
}

async function openBrowser(name) {
  const res = await api('ext/open', { browser: name });
  if (res.inform) return informBox(res.inform);
  hint(res, name);
}

async function copyAddr(name) { hint(await api('ext/copy_address', { browser: name }), name); }

async function copyPath() {
  const res = await api('ext/copy_path');
  if (res.ok) { R.copied.textContent = '已复制 ✓'; setTimeout(() => { R.copied.textContent = ''; }, 2500); }
  else toast('没能复制：剪贴板被别的程序占着，再试一次', 'warn');
}
