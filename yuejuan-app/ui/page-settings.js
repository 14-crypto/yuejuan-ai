// 「设置」页：阅卷网站、AI 接口（Key / 地址 / 模型 + 测试）、阅卷记录（位置、清理）、遇到问题、关于
import { api, el, button, setButton, icon, openModal, confirmBox, informBox, toast, openPath, swap, setClass, when } from './lib.js';

let R = {};
let passed = null;      // 最近一次测试通过的 "地址|key|模型"：保存的正是它就不用再测一遍
let testedOk = new Set();   // 这次打开软件以来测试通过的模型（选模型的列表里标"测过 · 能看图"）
let testSeq = 0;

const card = (...kids) => el('section', { class: 'card card-pad' }, ...kids);
const head = (ic, title, sub, cls = '') => el('div', { class: 'card-head' }, el('div', { class: 'ch-ic ' + cls }, icon(ic)),
  el('div', { class: 'grow' }, el('div', { class: 'ch-t', text: title }), sub ? el('div', { class: 'ch-s', text: sub }) : null));

export function init(root, ctx) {
  R.ctx = ctx;
  const inner = el('div', { class: 'page-inner', style: { maxWidth: '920px' } });
  root.append(inner);
  inner.append(el('div', { class: 'page-head' }, el('div', { class: 'grow' }, el('h1', { text: '设置' }),
    el('p', { class: 'sub', text: '选择你使用的阅卷网站、填好 AI 接口，以及阅卷记录放在哪、什么时候清理' }))));

  // —— 阅卷网站 ——
  R.tiles = el('div', { class: 'tiles' });
  for (const p of ctx.boot.platforms) {
    const t = el('button', { class: 'tile', type: 'button', data: { key: p.key }, on: { click: () => pickSite(p.key) } },
      el('div', { class: 'avatar', style: { background: p.avatar[1], color: p.avatar[2] } }, p.avatar[0]),
      el('div', { class: 'grow' }, el('div', { class: 'tn', text: p.name }), el('div', { class: 'td', text: p.domain })),
      el('span', { class: 'radio' }, icon('check')));
    R.tiles.append(t);
  }
  R.siteNote = el('div', { class: 'note', id: 'site-note' });
  inner.append(card(head('globe', '阅卷网站', '你在哪个平台阅卷就选哪个，只需选一次；以后随时可以更换。'), R.tiles, R.siteNote));

  // —— AI 接口 ——
  const ai = ctx.boot.ai;
  R.key = el('input', { type: 'password', id: 'ai-key', spellcheck: 'false', autocomplete: 'off', placeholder: ai.default_base ? 'sk- 开头的一串，向给你软件的人要' : '一般是 sk- 开头的一串' });
  R.key.value = ai.key || '';
  R.showBtn = el('button', { type: 'button', id: 'ai-show', text: '显示', on: { click: toggleShow } });
  R.base = el('input', { id: 'ai-base', spellcheck: 'false', placeholder: ai.default_base || '比如 https://api.example.com' });
  R.base.value = ai.base || '';
  R.model = el('input', { id: 'ai-model', spellcheck: 'false', placeholder: ai.default_model });
  R.model.value = ai.model || '';
  R.saveBtn = button('保存', { kind: 'primary', icon: 'accept', id: 'ai-save', onClick: save });
  R.testBtn = button('测试', { kind: 'secondary', icon: 'play', id: 'ai-test', onClick: () => test(false) });
  R.aiHint = el('span', { class: 'note', id: 'ai-hint', style: { marginTop: 0 } });
  R.result = el('div', { class: 'result', id: 'ai-result' });
  for (const inp of [R.key, R.base, R.model]) inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); save(); } });
  R.aiCard = card(head('key', 'AI 接口', ai.default_base
    ? '阅卷时软件把答题图交给 AI 批改，需要一个 API Key（向给你这个软件的人要）。它加密存在这台电脑上，别发给别人。'
    : '阅卷时软件把答题图交给 AI 批改，要填一个能看图的大模型的接口地址和 API Key（OpenAI 兼容的接口都行）。Key 加密存在这台电脑上，别发给别人。'),
    el('div', { class: 'form-row', style: { marginTop: '18px' } }, el('label', { text: 'API Key', for: 'ai-key' }),
      el('div', { class: 'field' }, R.key, el('span', { class: 'tail' }, R.showBtn, el('button', { type: 'button', id: 'ai-paste', text: '粘贴', on: { click: paste } })))),
    el('div', { class: 'form-row' }, el('label', { text: '接口地址', for: 'ai-base' }), el('div', { class: 'field' }, R.base, ai.default_base ? el('span', { class: 'tail' }, el('span', { style: { color: 'var(--text-3)', fontSize: '12.5px', paddingRight: '6px' }, text: '一般不用改' })) : null)),
    el('div', { class: 'form-row' }, el('label', { text: '模型', for: 'ai-model' }),
      el('div', { class: 'field' }, R.model, el('span', { class: 'tail' }, el('button', { type: 'button', id: 'ai-pick', text: '选择…', on: { click: pickModel } })))),
    el('div', { class: 'form-row' }, el('span'), el('div', { class: 'btn-row', style: { marginTop: '6px' } }, R.saveBtn, R.testBtn, R.aiHint)),
    el('div', { class: 'form-row', style: { marginTop: 0 } }, el('span'), R.result));
  inner.append(R.aiCard);

  // —— 阅卷记录：放在哪、清理 ——
  R.path = el('div', { class: 'path-box selectable', id: 'dd-path', text: ctx.boot.data_root });
  R.defNote = el('div', { class: 'note muted', id: 'dd-note' });
  inner.append(card(head('folder', '阅卷记录', '每份卷子的 AI 评分、评语和原卷图片都只存在这台电脑的这个文件夹里。改了位置，重启软件才生效。'), R.path, R.defNote,
    el('div', { class: 'btn-row' },
      R.ddBtn = button('更改位置…', { kind: 'primary', icon: 'folder_open', id: 'dd-change', onClick: changeDir }),
      button('打开文件夹', { kind: 'secondary', icon: 'external', id: 'dd-open', onClick: () => openPath('data_root') }),
      button('恢复默认', { kind: 'ghost', icon: 'back', id: 'dd-reset', onClick: resetDir })),
    el('div', { class: 'divider' }),
    el('div', { class: 'line' }, el('div', { class: 'grow' }, el('div', { class: 'ln-t', text: '清理阅卷记录' }), el('div', { class: 'ch-s', text: '里面有学生的答题图和分数。阅完卷、成绩核对好了，可以按网站、按日期删掉。' })),
      button('清理…', { kind: 'secondary', icon: 'trash', id: 'rec-clean', onClick: cleanRecords }))));
  refreshDir();

  // —— 遇到问题 ——
  R.diagBtn = button('导出诊断信息…', { kind: 'secondary', icon: 'download', id: 'diag-btn', onClick: exportDiag });
  inner.append(card(head('help', '遇到问题？', '软件用着不对劲时，点「导出诊断信息」，把生成的文件发给给你软件的人，就能看出哪里出了问题。里面没有学生的答题图片和分数，也没有你的 API Key。', 'amber'),
    el('div', { class: 'btn-row' }, R.diagBtn)));

  // —— 关于 ——
  const b = ctx.boot;
  inner.append(card(el('div', { class: 'about' }, el('img', { src: 'logo.svg', alt: '', draggable: 'false' }),
    el('div', { class: 'grow' }, el('h2', { text: b.title }), el('div', { class: 'ch-s', text: '版本 ' + b.version + (b.built ? '　·　' + b.built + ' 打包' : '') })),
    b.guide ? button('打开使用说明', { kind: 'secondary', icon: 'doc', id: 'guide-btn', onClick: () => openPath('guide') }) : null),
  el('p', { class: 'ch-s', style: { marginTop: '14px' }, text: '在新教育、智学网、阅小二、只有实验的网上阅卷页面里，让 AI 帮你批改指定的题目。配合浏览器扩展使用：装一次，打开阅卷网页就会自动出现 AI 面板。' })));
}

export function onState(st, ctx) {
  for (const t of R.tiles.children) t.classList.toggle('selected', t.dataset.key === st.site);
  when(R.siteNote, st.site || '', () => {
    setClass(R.siteNote, 'note ' + (st.site ? 'ok' : 'warn'));
    R.siteNote.replaceChildren(...(st.site
      ? [icon('check'), el('span', { text: '已选择「' + ctx.platform(st.site).name + '」。' }), el('a', { class: 'link', href: '#/service', draggable: 'false', text: '去「服务」页启动 ›' })]
      : [icon('warn'), el('span', { text: '首次使用：请先点上面的一个，选好你要阅卷的网站' })]));
  });
  const ok = st.ai.state === 'ok';
  setClass(R.aiHint, 'note ' + (ok ? 'ok' : 'warn'));
  swap(R.aiHint, ok ? '已保存 · 阅卷用 ' + st.ai.model : st.ai.state === 'broken' ? st.ai.text : st.ai.text + '：不填的话不能阅卷');
}

export function focus(what) {
  const box = { key: R.key, base: R.base }[what];
  if (box) {
    R.aiCard.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(() => box.focus(), 200);
  }
}

async function pickSite(key) {
  const res = await api('site', { key });
  await R.ctx.handle(res, confirmed => api('site', { key, confirmed }));
}

// ---------- AI 接口 ----------
function toggleShow() {
  const hidden = R.key.type === 'password';
  R.key.type = hidden ? 'text' : 'password';
  R.showBtn.textContent = hidden ? '隐藏' : '显示';
}

async function paste() {
  const res = await api('ai/paste');
  if (!res.ok) return showResult('warn', res.error);
  R.key.value = res.key;
  showResult('info', '已粘贴。点「测试」看看能不能用，没问题再点「保存」（直接点「保存」也会顺便测一遍）');
}

function showResult(level, headText, lines) {
  R.result.className = 'result show ' + level;
  R.result.replaceChildren(el('div', { class: lines && lines.length ? 'r-head' : '', text: headText }),
    ...(lines || []).map(line => {
      const ok = line.startsWith('✓'), bad = line.startsWith('✗');
      return el('div', { class: 'r-line' }, icon(ok ? 'check' : bad ? 'close' : 'warn'), el('span', { text: line.replace(/^[✓✗！]\s*/, '') }));
    }));
}

const tuple = () => [R.base.value.trim(), R.key.value.trim(), R.model.value.trim()].join('|');

async function save() {
  const res = await api('ai/save', { base: R.base.value, key: R.key.value, model: R.model.value });
  if (!res.ok) return showResult('err', res.error);
  stopTest();                  // 正在测的是存之前的：作废，免得过一会儿拿旧结果盖掉新的提示
  const before = tuple();
  R.key.value = res.key; R.base.value = res.base; R.model.value = res.model;
  R.ctx.refresh();
  if (res.cleared) return showResult('warn', '已清除。没有 API Key 就不能阅卷');
  if (passed && (passed === before || passed === tuple())) {
    toast('已保存，阅卷会用 ' + res.model);
    return showResult('ok', '已保存。阅卷会用 ' + res.model + '（刚才测试过，能用、能看图）');
  }
  test(true);
}

function stopTest() {
  testSeq++;
  setButton(R.testBtn, '测试', 'play');
  R.saveBtn.disabled = false;
}

async function test(saved) {
  const seq = ++testSeq;
  const model = R.model.value.trim() || R.ctx.boot.ai.default_model;
  showResult('info', (saved ? '已保存，' : '') + '正在测试 ' + model + '：先看 Key，再让它读一张小图（十几秒）…');
  setButton(R.testBtn, '测试中…', 'play', true);
  R.saveBtn.disabled = true;
  let res;
  try {
    res = await api('ai/test', { base: R.base.value, key: R.key.value, model: R.model.value });
  } catch (e) {
    res = { ok: false, error: e.message };
  }
  if (seq !== testSeq) return;
  stopTest();
  if (!res.ok) return showResult(res.level || 'err', res.error);
  if (res.level === 'ok') { passed = [res.base, res.key, res.model].join('|'); testedOk.add(res.model); }
  const head = saved ? (res.level === 'ok' ? '已保存。' : '已保存，但测试没通过，阅卷可能会出错：')
    : (res.level === 'ok' ? '测试通过，点「保存」就用它阅卷：' : '测试没通过（还没保存）：');
  showResult(res.level, head, res.lines);
}

// ---------- 选模型 ----------
async function pickModel() {
  const pre = await api('ai/models', { base: R.base.value, key: R.key.value, check: true });      // Key、地址填得不对就直接说，不用先弹一个空列表
  if (!pre.ok) return showResult(pre.level || 'err', pre.error);
  const current = R.model.value.trim() || R.ctx.boot.ai.default_model;
  const saved = R.ctx.state.ai.model;
  let models = [];
  let chosen = current;
  openModal(close => {
    const q = el('input', { placeholder: '搜索模型名', spellcheck: 'false', 'data-autofocus': '1' });
    const sub = el('div', { class: 'sub', text: '正在问接口这把 Key 能用哪些模型…' });
    const list = el('div', { class: 'p-list' }, el('div', { class: 'skel' }), el('div', { class: 'skel' }), el('div', { class: 'skel' }));
    const ok = button('使用这个模型', { kind: 'primary', onClick: () => choose() });
    const shown = () => { const k = q.value.trim().toLowerCase(); return k ? models.filter(m => m.toLowerCase().includes(k)) : models; };
    const render = () => {
      if (!models.length) return;
      const items = shown();
      if (!items.length) { list.replaceChildren(el('div', { class: 'p-msg', text: '没有对得上的模型' })); return; }
      list.replaceChildren(...items.map(m => {
        const tags = [];
        if (m === saved) tags.push(el('span', { class: 'tag cur', text: '正在使用' }));
        if (testedOk.has(m)) tags.push(el('span', { class: 'tag ok', text: '测过 · 能看图' }));
        const row = el('div', { class: 'p-item' + (m === chosen ? ' sel' : ''), data: { model: m }, on: { click: () => { chosen = m; render(); }, dblclick: () => { chosen = m; choose(); } } },
          el('div', { class: 'avatar sm', style: { background: 'var(--surface-3)', color: 'var(--text-2)' } }, m.replace(/[^a-z0-9]/gi, '').charAt(0).toUpperCase() || '·'),
          el('div', { class: 'grow' }, el('div', { class: 'pn', text: m }), tags.length ? el('div', { class: 'pt' }, ...tags) : null),
          icon('check', 'check'));
        return row;
      }));
      const sel = list.querySelector('.p-item.sel');
      if (sel) sel.scrollIntoView({ block: 'nearest' });
    };
    const choose = async () => {
      const items = shown();
      let name = models.length ? (items.includes(chosen) ? chosen : (items.length === 1 ? items[0] : '')) : q.value.trim();
      if (!name) { sub.textContent = models.length ? '先在列表里点一个模型' : '在上面的框里写模型名（问给你 Key 的人要）'; sub.style.color = 'var(--amber)'; return; }
      const good = await api('ai/clean_model', { name });
      if (!good.ok) { sub.textContent = good.error; sub.style.color = 'var(--red)'; return; }
      R.model.value = good.model;
      passed = null;
      close(good.model);
      showResult('info', '选了 ' + good.model + '。点「测试」看看它能不能用、能不能看图，没问题再点「保存」');
    };
    q.addEventListener('input', () => { if (models.length) { const items = shown(); if (items.length === 1) chosen = items[0]; } render(); });
    const box = el('div', { class: 'modal wide picker', role: 'dialog' },
      el('div', { class: 'p-head' }, el('h2', { text: '选择阅卷用的模型' }), sub,
        el('div', { class: 'field' }, icon('search'), q)),
      list,
      el('div', { class: 'm-foot' }, el('div', { class: 'p-note' }, icon('info'), el('span', { text: '阅卷要看答题图，看不了图的模型不能用' })),
        button('取消', { kind: 'secondary', onClick: () => close(null) }), ok));
    api('ai/models', { base: R.base.value, key: R.key.value }).then(res => {
      if (!res.ok || !res.models.length) {
        sub.textContent = res.error || '接口没给模型列表';
        sub.style.color = 'var(--amber)';
        list.replaceChildren(el('div', { class: 'p-msg', text: '可以直接在上面的框里写模型名，再点「使用这个模型」' }));
        q.placeholder = '模型名，比如 ' + R.ctx.boot.ai.default_model;
        return;
      }
      models = res.models;
      sub.textContent = '这把 Key 能用 ' + models.length + ' 个模型';
      render();
    }).catch(e => { sub.textContent = e.message; });
    return { box, dismiss: true, onKey: (e, c) => {
      if (e.key === 'Escape') { e.preventDefault(); c(null); }
      else if (e.key === 'Enter') { e.preventDefault(); choose(); }
      else if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && models.length) {
        e.preventDefault();
        const items = shown(), i = items.indexOf(chosen);
        chosen = items[Math.max(0, Math.min(items.length - 1, (i < 0 ? 0 : i + (e.key === 'ArrowDown' ? 1 : -1))))];
        render();
      }
    } };
  });
}

// ---------- 阅卷记录存放位置 ----------
async function refreshDir() {
  const d = await api('datadir/info');
  R.path.textContent = d.changed ? d.saved : d.current;
  const lost = d.lost && !d.changed;
  setClass(R.defNote, 'note ' + (d.changed || lost ? 'warn' : 'muted'));
  R.defNote.textContent = d.changed ? '重启软件后生效，现在还在用：' + d.current : lost ? '设置里的位置现在用不了，这次先存到上面这里：' + d.lost
    : d.same ? '当前为默认位置' : '默认位置：' + d.default;
}

async function changeDir() {
  if (R.ddBtn.disabled) return;
  R.ddBtn.disabled = true;      // 选文件夹的窗口开着：别再点出第二个
  let res;
  try { res = await api('datadir/pick'); } finally { R.ddBtn.disabled = false; }
  if (res.cancelled) return;
  if (!res.ok) return informBox({ title: '没能保存', message: res.error, kind: 'bad' });
  await informBox({ title: '已保存', message: '新的存放位置已保存：\n' + res.path + '\n\n重启软件后生效。', kind: 'ok' });
  refreshDir();
}

async function resetDir() {
  const res = await api('datadir/reset');
  if (res.already) { toast('当前已经是默认位置', 'info'); return; }
  if (!res.ok) return informBox({ title: '没能保存', message: res.error, kind: 'bad' });
  await informBox({ title: '已恢复默认', message: '已恢复默认位置：\n' + res.path + '\n\n重启软件后生效。', kind: 'ok' });
  refreshDir();
}

// ---------- 清理阅卷记录 ----------
const size = n => { for (const [u, k] of [['GB', 2 ** 30], ['MB', 2 ** 20], ['KB', 2 ** 10]]) if (n >= k) return (u === 'GB' ? (n / k).toFixed(1) : Math.round(n / k)) + ' ' + u; return n + ' B'; };
const day = ago => { const d = new Date(); d.setDate(d.getDate() - ago); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
const RANGES = [['all', '全部', null], ['d30', '30 天前的', 30], ['d90', '90 天前的', 90], ['d180', '半年前的', 180], ['date', '某天之前的', null]];

async function cleanRecords() {
  const ctx = R.ctx, picked = new Set();
  let range = 'all', data = null, seq = 0, loading = true, busy = false;      // data：最近一次算出来的；loading：选的范围刚变、数字还没算回来
  const res = await openModal(close => {
    const sub = el('div', { class: 'sub', text: '只删这台电脑上的记录和原卷图片，阅卷网站上的成绩不受影响。' });
    const list = el('div', { class: 'ck-list', id: 'cl-sites' }, el('div', { class: 'skel' }), el('div', { class: 'skel' }));
    const date = el('input', { type: 'date', id: 'cl-date', max: day(0) });
    date.value = day(30);
    const dateBox = el('div', { class: 'field', style: { display: 'none' } }, date);
    const chips = el('div', { class: 'chips', id: 'cl-range' }, ...RANGES.map(([k, text]) => el('button', { class: 'chip', type: 'button', data: { k }, text, on: { click: () => { range = k; load(); } } })), dateBox);
    const sum = el('div', { class: 'cl-sum', id: 'cl-sum' });
    const del = button('删除…', { kind: 'danger-fill', icon: 'trash', id: 'cl-del', onClick: () => remove() });
    const before = () => range === 'all' ? '' : range === 'date' ? date.value : day(RANGES.find(r => r[0] === range)[2]);
    const noDate = () => range === 'date' && !date.value;
    const some = d => d.count > 0 || d.images > 0;
    const chosen = () => (data ? data.sites : []).filter(d => picked.has(d.key) && some(d) && !d.running);
    const total = ds => ds.reduce((a, d) => ({ count: a.count + d.count, images: a.images + d.images, bytes: a.bytes + d.bytes }), { count: 0, images: 0, bytes: 0 });
    const what = t => [t.count ? t.count + ' 份记录' : '', t.images ? t.images + ' 张原卷图' : ''].filter(Boolean).join('、') + '，共 ' + size(t.bytes);

    const render = () => {
      for (const c of chips.querySelectorAll('.chip')) c.classList.toggle('active', c.dataset.k === range);
      chips.querySelector('[data-k=date]').textContent = range === 'date' && date.value ? date.value + ' 之前的' : '某天之前的';      // 日期框里的写法跟着系统走（月 / 日的先后不一定），这里写清楚
      dateBox.style.display = range === 'date' ? '' : 'none';
      if (!data) return;
      list.replaceChildren(...data.sites.map(d => {
        const p = ctx.platform(d.key), none = !d.total && !some(d);
        const info = d.running ? '正在运行，先到「服务」页停止再清理' : none ? '没有记录'
          : !some(d) ? '一共 ' + d.total + ' ' + p.unit + '，这个范围里没有' : (data.before ? '一共 ' + d.total + ' ' + p.unit + '，这个范围里 ' + d.count + ' ' + p.unit : d.count + ' ' + p.unit) + ' · ' + d.images + ' 张图 · ' + d.size;
        const on = picked.has(d.key) && some(d) && !d.running;
        return el('button', { class: 'ck-row' + (on ? ' on' : ''), type: 'button', role: 'checkbox', 'aria-checked': on ? 'true' : 'false', disabled: d.running || !some(d), data: { key: d.key },
          on: { click: () => { picked.has(d.key) ? picked.delete(d.key) : picked.add(d.key); render(); list.querySelector('[data-key=' + d.key + ']').focus(); } } },
        el('span', { class: 'ck' }, icon('check')), el('div', { class: 'avatar sm', style: { background: p.avatar[1], color: p.avatar[2] } }, p.avatar[0]),
        el('div', { class: 'grow' }, el('div', { class: 'pn', text: p.name }), el('div', { class: 'pi', text: info })));
      }));
      const ds = chosen(), t = total(ds);
      const from = ds.map(d => d.oldest).filter(Boolean).sort()[0], to = ds.map(d => d.newest).filter(Boolean).sort().pop();
      setClass(sum, 'cl-sum' + (ds.length ? ' some' : ''));
      sum.textContent = noDate() ? '先选一个日期' : ds.length ? '要删掉 ' + what(t) + (from ? '\n' + from + (to !== from ? ' ～ ' + to : '') + ' 的' : '')
        : data.sites.some(d => some(d) && !d.running) ? '先在上面点要清理的网站' : '这个范围里没有可以清理的记录';
      del.disabled = !ds.length || busy || loading || noDate();        // 数字还没算出来之前不让删：删的和看到的要对得上
    };
    const load = async () => {
      const mine = ++seq;
      loading = true;
      render();
      del.disabled = true;
      if (noDate()) { data = data && { ...data, sites: data.sites.map(d => ({ ...d, count: 0, images: 0, bytes: 0 })) }; render(); return; }
      let got;
      try { got = await api('records/overview', { before: before() }); } catch (e) { got = { ok: false, error: e.message }; }
      if (mine !== seq) return;
      if (!got.ok) { list.replaceChildren(el('div', { class: 'p-msg bad', text: got.error })); sum.textContent = ''; return; }
      data = got;
      loading = false;
      render();
    };
    const remove = async () => {
      const ds = chosen(), cut = data ? data.before : '', everything = range === 'all';
      if (!ds.length || busy || loading || noDate() || everything !== !cut) return;
      const names = ds.map(d => '「' + ctx.platform(d.key).name + '」').join('');
      if (!await confirmBox({ title: '删掉这些阅卷记录？', message: names + (cut ? cut + ' 之前的' : '的全部记录') + '：' + what(total(ds)) + '。\n\n删掉就找不回来了（不进回收站）。', ok: '删除', danger: true })) return;
      busy = true;
      setButton(del, '正在删除…', 'trash', true);
      let out;
      try { out = await api('records/clean', { sites: ds.map(d => d.key), before: cut, all: everything }); } catch (e) { out = { ok: false, error: e.message }; }
      busy = false;
      close(out);
    };
    date.addEventListener('change', load);
    render();
    load();
    return { box: el('div', { class: 'modal wide picker cleaner', role: 'dialog', 'aria-label': '清理阅卷记录', tabindex: '-1' },
      el('div', { class: 'p-head' }, el('h2', { text: '清理阅卷记录' }), sub), list, el('div', { class: 'cl-opts' }, el('div', { class: 'cl-t', text: '删哪些' }), chips), sum,
      el('div', { class: 'm-foot' }, button('取消', { kind: 'secondary', onClick: () => { if (!busy) close(null); } }), del)),
    onKey: e => { if (e.key === 'Escape') { e.preventDefault(); if (!busy) close(null); } } };
  });
  if (!res) return;
  ctx.refresh();
  if (!res.ok) return informBox({ title: '没能清理', message: res.error || '原因不明', kind: 'bad' });
  const done = '已删掉 ' + res.count + ' 份记录、' + res.images + ' 张原卷图，腾出 ' + res.size;
  if (res.failed.length) return informBox({ title: '基本清理好了', message: done + '。\n\n下面这些正被别的程序开着（比如 Excel），没能删掉，关掉它们再清理一次：\n' + res.failed.slice(0, 8).join('\n'), kind: 'warn' });
  toast(done, 'ok', 4200);
}

async function exportDiag() {
  if (R.diagBtn.classList.contains('loading')) return;
  setButton(R.diagBtn, '正在导出…', 'download', true);
  try {
    const res = await api('diag/export');
    if (res.cancelled) return;
    if (!res.ok) return informBox({ title: '没能导出', message: res.error, kind: 'bad' });
    informBox({ title: '已导出', message: '诊断信息已保存到：\n' + res.path + '\n\n把这个文件发给给你软件的人就行。里面没有学生的答题图片和分数，也没有你的 API Key。', kind: 'ok' });
  } finally {
    setButton(R.diagBtn, '导出诊断信息…', 'download');
  }
}
