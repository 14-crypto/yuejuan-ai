/*
 * 只有实验：一份一份改的“1份/页”模式下，页面里有一个叫 SingleProofreading 的 Vue2 组件：
 *   studentAnswer   当前这份：id、userAnwerImages（答题图的地址）、checkStatus（0 没改，1 改过了）、sampleFlag / abnormalStatus（样卷、异常卷）……
 *                   （里面还有学生的姓名、学号：不读、不记、不发给 AI）
 *   score           打分框里的分数；maxScore 满分；questionData.typeNo + questionIndex 是题号（“三”+“12”）
 * 点分数标签（打分板）会立刻提交，所以不点标签，只往 score 里写分；提交由“确认并下一个”做。
 * 分组阅卷时，上面说的“没改”“改过”都以平台为准。
 */
window.__yjPanel(tools => {
  'use strict';
  const { h, S, visible, sleep, waitFor, rpc, rpcSure, pause, say, beep, refresh, extra, unlock, paint, cleanup, fmt, TAG } = tools;
  function find(name, cache) {
    if (cache.vm && !cache.vm._isDestroyed && (!cache.vm.$el || document.contains(cache.vm.$el))) return cache.vm;
    const app = document.querySelector('#app');
    let hit = null;
    const go = (vm, n) => { if (!vm || hit || n > 30) return; if ((vm.$options.name || '') === name) { hit = vm; return; } (vm.$children || []).forEach(c => go(c, n + 1)); };
    go(app && app.__vue__, 0);
    cache.vm = hit;
    return hit;
  }
  const c1 = {}, c2 = {}, single = () => find('SingleProofreading', c1), records = () => find('GradingRecordsDialog', c2);
  const page = {
    block(sp) { const q = sp.questionData || {}; return q.questionIndex ? `${q.typeNo ? q.typeNo + '-' : ''}${q.questionIndex}` : ''; },
    score(sp) { const v = sp.score; return v === undefined || v === null || v === '' ? '' : String(v); },
    submit: sp => sp.$el.querySelector('.submit-btn'),
    input: sp => sp.$el.querySelector('.score-input-wrap input'),
    next: () => [...document.querySelectorAll('.page-control span')].find(e => e.childElementCount === 0 && e.textContent.trim() === '下一页'),
  };
  const ungraded = sa => sa.checkStatus === 0 || sa.checkStatus === null || sa.checkStatus === undefined;
  const off = b => !b || b.disabled || b.classList.contains('is-disabled');
  function paper() {
    const sp = single(), sa = sp && sp.studentAnswer;
    if (!sa || !sa.id) return null;
    const urls = String(sa.userAnwerImages || '').split(/[,;\s]+/).filter(u => /^https?:\/\//.test(u));
    if (!urls.length) return null;
    if (sp.loading || sp.submitting || (sp.studentAnswerList || []).length !== 1) return { loading: true };
    const id = String(sa.id), key = `${id}|${page.block(sp)}|${urls.join('|')}`;
    return { sig: key, key, id, images: urls, imageId: id, code: id };
  }
  async function fill(v) {
    const sp = single(), inp = sp && page.input(sp);
    if (!inp) throw new Error('找不到打分框');
    sp.score = Number(v);
    const ok = () => inp.value.trim() !== '' && Number(inp.value) === Number(v) && page.score(sp) === String(v);
    for (let i = 0; i < 8 && !ok(); i++) await sleep(100);      // 等页面把分数画进打分框
    if (!ok()) throw new Error(`分数没能填进去（打分框显示 ${inp.value.trim() || '空'}，网页记的是 ${page.score(sp) || '空'}）`);
  }

  // ======================= 回评：软件「阅卷日志」里审核后改过分数的卷子，回到平台把分数改过来 =======================
  // 找法借平台自己的“阅卷记录”：它按提交先后排“第几份”，跳过去核对卷子编号，对上了才改（不会改错人）；
  // 改完再用阅卷记录核对平台里的分数真的变了，才算成功，结果报给软件（日志页里就显示“已回评”）。
  const rc = { items: [], order: [], stop: false, msg: '' };
  // 先看估计的位置，再从它两边一格格往外找（最多 16 格）
  function nextProbe(guess, total, tried) {
    for (let k = 0; k <= 16; k++) for (const c of k ? [guess + k, guess - k] : [guess]) if (c >= 1 && c <= total && !tried.has(c)) return c;
    return null;
  }
  // 日志里它是第 k 份（按提交先后），平台里已阅一共 total 份、日志里只有 n 份；多出来的（老师手动改的、别人改的）多半排在前面
  const guessPosition = (k, n, total) => (k >= 0 ? k + 1 + (total - n) : total);
  async function openAt(pos) {
    const rec = records();
    if (!rec) throw new Error('找不到页面上的“阅卷记录”');
    rec.onlyUnchecked = false;
    rec.onCellClick({ jumpPage: pos });
    await sleep(250);
    const there = () => { const sp = single(); return !!(sp && !sp.loading && !sp.submitting && sp.currentPage === pos && (sp.studentAnswerList || []).length === 1 && sp.studentAnswer && sp.studentAnswer.checkStatus === 1); };
    if (!(await waitFor(there, 10000))) throw new Error(`跳不到已阅列表的第 ${pos} 份`);
    await sleep(350);
    if (!there()) throw new Error(`跳到第 ${pos} 份后页面又变了`);
  }
  async function fetchPage(rec, n) {
    rec.pageNum = n;
    rec.fetchList();
    await sleep(80);
    if (!(await waitFor(() => !rec.loading, 10000))) throw new Error('平台的阅卷记录取不回来');
  }
  async function checkedTotal() {
    const rec = records();
    if (!rec) throw new Error('找不到页面上的“阅卷记录”');
    rec.onlyUnchecked = false;
    rec.pageSize = 10;
    await fetchPage(rec, 1);
    return Number(rec.total) || 0;
  }
  async function platformScoreAt(pos) {      // 记录是新的在前，先算第 pos 份在第几页
    const total = await checkedTotal(), rec = records();
    await fetchPage(rec, Math.floor((total - pos) / 10) + 1);
    const row = (rec.rows || []).find(r => Number(r.pageNum) === pos);
    return row ? Number(row.checkScore) : null;
  }
  async function locate(item) {
    const total = await checkedTotal();
    if (!total) throw new Error('平台的阅卷记录是空的');
    const k = rc.order.indexOf(item.imageId), tried = new Set();
    let guess = guessPosition(k, rc.order.length, total);
    for (let i = 0; i < 17; i++) {
      const pos = nextProbe(guess, total, tried);
      if (pos === null) break;
      tried.add(pos);
      await openAt(pos);
      const id = String(single().studentAnswer.id);
      if (id === item.imageId) return pos;
      const j = rc.order.indexOf(id);
      if (j >= 0 && k >= 0) guess = k + 1 + (pos - (j + 1));      // 看到的是日志里的另一份：用它校准
    }
    for (let pos = total; pos > Math.max(0, total - 6); pos--) {      // 平台可能把回评过的挪到了最后：再看最后几份
      if (tried.has(pos)) continue;
      tried.add(pos);
      await openAt(pos);
      if (String(single().studentAnswer.id) === item.imageId) return pos;
    }
    return 0;
  }
  async function waitScore(pos, score, ms, step) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
      if (rc.stop) return false;
      let v = null;
      try { v = await platformScoreAt(pos); } catch (e) { /* 再试 */ }
      if (v !== null && Math.abs(v - Number(score)) < 1e-9) return true;
      await sleep(step);
    }
    return false;
  }
  async function backToUnchecked() {      // 平台自己的“继续阅卷”
    const rec = records();
    if (!rec) return;
    await rec.goLastUnchecked();
    await waitFor(() => { const sp = single(); return !!(sp && !sp.loading && sp.studentAnswer && sp.studentAnswer.checkStatus === 0); }, 10000);
  }
  async function recheckOne(item, auto, label) {
    const fail = note => ({ state: 'failed', note });
    let pos;
    try { pos = await locate(item); } catch (e) { return fail(e.message); }
    if (!pos) return fail('在平台的阅卷记录里没找到这一份（平台里的顺序和日志对不上）');
    if (rc.stop) return fail('已停止');
    const sp = single();
    if (String(sp.studentAnswer.id) !== item.imageId) return fail('页面上的卷子不是要回评的那一份，没有改');
    if (Math.abs(Number(sp.studentAnswer.checkScore) - Number(item.score)) < 1e-9) return { state: 'done', note: '平台里已经是这个分数，不用再提交' };
    try { await fill(item.score); } catch (e) { return fail(e.message); }
    if (auto) {
      note(`${label}：马上提交 ${fmt(item.score)} 分`);
      await sleep(1500);
      if (rc.stop) return fail('已停止');
      const s3 = single();
      if (!s3 || String(s3.studentAnswer.id) !== item.imageId || page.score(s3) !== String(item.score)) return fail('提交前页面上的卷子或分数变了，没有提交');
      const b = page.submit(s3);
      if (off(b)) return fail('找不到可以点的“确认并下一个”按钮');
      b.click();
    } else {
      note(`${label}：已填好 ${fmt(item.score)} 分，请核对后点页面上的“确认并下一个”`);
      beep();
    }
    const ok = await waitScore(pos, item.score, auto ? 12000 : 15 * 60 * 1000, auto ? 800 : 2500);
    if (rc.stop) return fail('已停止');
    return ok ? { state: 'done', note: '' } : fail(auto ? '提交后平台的阅卷记录里分数没有变' : '等了很久，平台里的分数还没变（没有点“确认并下一个”吗）');
  }
  async function runRecheck() {
    if (S.busy) return;
    if (S.running) return say('AI 正在阅卷：先点「暂停」，再开始回评', 'warn');
    if (!single()) return say('没找到一份一份改的阅卷界面。请先进入这道题的阅卷页面，并把右上角的“N份/页”切换成“1份/页”', 'warn');
    if (!records()) return say('找不到页面上的“阅卷记录”，没法回评', 'warn');
    if (S.stale) return say('软件更新过了：请按 F5 刷新这个网页', 'bad');
    await queue();
    if (!rc.items.length) return say('没有要回评的', 'info');
    say('');
    S.busy = '回评';
    rc.stop = false;
    note('');
    const auto = S.mode === 'auto', todo = rc.items.slice();
    let okN = 0, badN = 0;
    try {
      for (let i = 0; i < todo.length && !rc.stop; i++) {
        const item = todo[i], label = `第 ${i + 1} 份，一共 ${todo.length} 份`;
        note(`${label}：正在找到这一份…`);
        const res = await recheckOne(item, auto, label);
        if (res.state === 'failed' && res.note === '已停止') break;
        await rpcSure('recheck-result', { id: item.id, markAt: item.markAt, state: res.state, score: item.score, note: res.note });
        if (res.state === 'done') okN++; else badN++;
      }
    } catch (e) { console.error(TAG, e); say('回评出错：' + e.message, 'bad'); } finally {
      try { await backToUnchecked(); } catch (e) { /* 回不去就停在那儿，点页面上的“继续阅卷” */ }
      S.busy = '';
      rc.msg = '';
      await queue();
      say(`回评结束：改好 ${okN} 份` + (badN ? `，没改成 ${badN} 份（原因见软件「阅卷日志」）` : '') + (rc.stop ? '，中途停止' : '') + '。页面已经回到没改完的那批', badN ? 'warn' : 'info');
      draw();
    }
  }
  function note(t) { rc.msg = t; draw(); }
  function draw() {
    const n = rc.items.length;
    if (!n && S.busy !== '回评') return extra(null), paint();
    extra(h('div', { cls: 'x' }, h('span', { cls: 'g', text: rc.msg || `你在软件里改过 ${n} 份的分，要回到网页上改过来` }),
      S.busy === '回评' ? h('button', { cls: 'mini', type: 'button', text: '停止', on: { click: () => { rc.stop = true; note('正在停止…'); } } }) : h('button', { cls: 'mini pri', type: 'button', text: '开始回评', on: { click: () => { unlock(); runRecheck(); } } })));
    paint();
  }
  async function queue() {
    try { const d = await rpc('recheck-queue', {}); const was = JSON.stringify(rc.items); rc.items = d.items || []; rc.order = d.order || []; if (was !== JSON.stringify(rc.items)) draw(); } catch (e) { /* 软件没开：先不管 */ }
  }

  return {
    rootId: 'a2g-root', globalName: '__a2Grader',
    ready() {
      const sp = single();
      if (!sp) return '没找到一份一份改的阅卷界面。请先进入一道题的阅卷页面，并把页面右上角的“N份/页”切换成“1份/页”';
      return sp.readonly ? '这个页面是只读的，不能打分' : '';
    },
    blocker() { const sp = single(); return sp && !sp.autoNext ? '页面右上角的“自动下一个”没开，提交以后不会切到下一份：请先打开它' : ''; },
    info() { const sp = single(); return sp ? { block: page.block(sp), full: Number(sp.maxScore) || null } : { block: '', full: null }; },
    paper,
    current() { const p = paper(); return p && !p.loading ? p : null; },
    graded() { const sp = single(), sa = (sp && sp.studentAnswer) || {}; return ungraded(sa) ? '' : `这一份已经改过了（${sa.checkScore ?? '?'} 分）`; },
    odd() { const sp = single(), sa = (sp && sp.studentAnswer) || {}; return sa.sampleFlag || sa.abnormalStatus ? '平台把这份标成了样卷或异常卷' : ''; },
    skip() { const b = page.next(); if (!b) return '找不到“下一页”按钮'; b.click(); return ''; },
    nextTip: '点页面上的“下一页”继续',
    score() { const sp = single(); return sp ? page.score(sp) : ''; },
    fill,
    submit() { const sp = single(), b = sp && page.submit(sp); if (off(b)) return '找不到可以点的“确认并下一个”按钮'; b.click(); return ''; },
    progress() { const sp = single(); return sp ? `${sp.currentPage}/${sp.totalPage}` : ''; },
    toasts: () => [...document.querySelectorAll('.el-message, .el-message-box__message, .el-notification__content')].filter(visible).map(n => n.textContent.trim()).filter(Boolean),
    watch(done) {
      const click = e => {
        const t = e.target;
        if (!t || !t.closest) return;
        if (t.closest('.submit-btn')) { const sp = single(), i = sp && page.input(sp); return done((i && i.value.trim()) || undefined); }
        const tag = t.closest('.score-tags .tag-item'), sp = tag && single();
        if (sp && sp.innerScoreMode === 'panel') done(tag.textContent.trim());      // 打分板模式下点标签就是提交
      };
      const key = e => { if (e.key === 'Enter' && e.target && e.target.closest && !e.target.closest('#a2g-root') && e.target.closest('.score-input-wrap')) done(); };
      document.addEventListener('click', click, true);
      document.addEventListener('keydown', key, true);
      return () => { document.removeEventListener('click', click, true); document.removeEventListener('keydown', key, true); };
    },
    mounted() {
      const timer = setInterval(() => { if (!S.busy) queue(); }, 8000);
      cleanup.push(() => clearInterval(timer));
      queue();
    },
    recheck: { rc, nextProbe, guessPosition, locate, runRecheck, queue },
  };
});
