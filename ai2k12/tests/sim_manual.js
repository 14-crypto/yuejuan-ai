// 「采集未阅」和「按名单评分」的模拟测试。假平台按真实页面量到的行为做：
//   已阅在前（按提交先后）、没改的在后；点"下一页"：当前这份没改就弹"本页有未阅试题，是否确认进入下一页"，点确认才翻页（不打分）；
//   提交一份，它排到"已阅"的最后面，它前面没改的位置 +1、后面的不变；"自动下一个"翻到下一页；"最后未阅试题"回到第一份没改的。
// 跑 ai2k12_grader.js 里真的 collectNext / applyList。用法：node sim_manual.js
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(require('path').join(__dirname, '..', 'ai2k12_grader.js'), 'utf8');
const any = new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? function* () {} : any),
  apply: () => any, construct: () => any, set: () => true,
});
const wait = ms => new Promise(r => setTimeout(r, ms));
let bad = 0, n = 0;
const check = (name, cond, detail) => { n++; if (!cond) bad++; console.log((cond ? '  ok ' : 'FAIL ') + name + (cond ? '' : '   [' + detail + ']')); };

function makeEnv(gradedIds, uncheckedIds, opts = {}) {
  const mk = (id, st) => ({ id, checkStatus: st, checkScore: st ? '5.0' : '0.0', userAnwerImages: `https://m.ai2k12.com/p${id}.jpeg`, studentName: 'NAME-' + id });
  const all = [...gradedIds.map(id => mk(id, 1)), ...uncheckedIds.map(id => mk(id, 0))];
  const env = { submits: [], papers: [], done: [], items: [], returned: 0, nexts: 0, confirms: 0, all };
  const input = { value: '' };
  let score;
  const btn = {
    disabled: false, classList: { contains: () => false },
    click() {
      if (sp.submitting || sp.loading || score === undefined) return;
      if (opts.dropSubmitAt && sp.studentAnswer && sp.studentAnswer.id === opts.dropSubmitAt) return;   // 这一下点击没有生效
      sp.submitting = true;
      const paper = sp.studentAnswer, page0 = sp.currentPage;
      env.submits.push({ id: paper.id, score });
      setTimeout(() => {
        paper.checkStatus = 1; paper.checkScore = Number(score).toFixed(1);
        const i = all.indexOf(paper); all.splice(i, 1);
        const g = all.filter(p => p.checkStatus === 1).length;
        all.splice(g, 0, paper);                       // 排到"已阅"的最后面
        sp.submitting = false;
        if (opts.failSubmitAt === paper.id) { sp.currentPage = page0; return; }
        if (sp.autoNext && page0 + 1 <= all.length) jump(page0 + 1);
      }, 50);
    },
  };
  const sp = {
    $options: { name: 'SingleProofreading' }, $el: { querySelector: sel => (sel === '.score-input-wrap input' ? input : sel === '.submit-btn' ? btn : null) }, $children: [], _isDestroyed: false,
    loading: false, submitting: false, currentPage: 1, totalPage: all.length, autoNext: true, readonly: false, maxScore: 17, innerScoreMode: 'panel',
    questionData: { typeNo: '四', questionIndex: '18' }, studentAnswerList: [all[0]],
    get studentAnswer() { return this.studentAnswerList[0] || null; },
    get score() { return score; }, set score(v) { score = v; input.value = v === undefined ? '' : String(v); },
  };
  function jump(pos) {
    sp.loading = true;
    setTimeout(() => {
      sp.currentPage = pos; sp.studentAnswerList = [all[pos - 1]];
      sp.score = all[pos - 1].checkStatus ? Number(all[pos - 1].checkScore) : undefined;
      sp.loading = false;
    }, 60);
  }
  // 平台的"下一页"和确认框
  let boxOpen = false;
  const nextSpan = {
    childElementCount: 0, textContent: '下一页',
    click() {
      env.nexts++;
      if (opts.swallowNext > 0) { opts.swallowNext--; return; }          // 平台正忙，这一下点击被吞掉
      if (sp.loading || sp.submitting || sp.currentPage >= all.length) return;
      if (sp.studentAnswer.checkStatus === 0) boxOpen = true;     // 没改的：先问"本页有未阅试题，是否确认进入下一页"
      else jump(sp.currentPage + 1);
    },
  };
  const confirmBtn = { textContent: ' 确 定 ', offsetWidth: 80, offsetHeight: 30, getClientRects: () => [1], click() { if (!boxOpen) return; boxOpen = false; env.confirms++; jump(sp.currentPage + 1); } };
  const wrapperEl = { offsetWidth: 400, offsetHeight: 200, getClientRects: () => [1] };
  const cancelBtn = { textContent: ' 取 消 ', offsetWidth: 80, offsetHeight: 30, getClientRects: () => [1], click() { boxOpen = false; } };
  const rec = {
    $options: { name: 'GradingRecordsDialog' }, $children: [], _isDestroyed: false, onlyUnchecked: false, pageNum: 1, pageSize: 10, total: 0, rows: [], visible: false, loading: false,
    fetchList() { this.loading = true; setTimeout(() => { this.total = all.filter(p => p.checkStatus === 1).length; this.rows = []; this.loading = false; }, 30); },
    onCellClick(item) { jump(item.jumpPage); },
    async goLastUnchecked() { env.returned++; boxOpen = false; sp.loading = true; await wait(60); const k = all.findIndex(p => p.checkStatus === 0); sp.currentPage = k + 1; sp.studentAnswerList = [all[k]]; sp.score = undefined; sp.loading = false; },
  };
  const root = { $options: { name: 'Root' }, $children: [{ $options: { name: 'App' }, $children: [sp, rec] }], $data: {} };
  const appEl = { __vue__: root };
  const document = new Proxy({}, {
    get: (t, k) => {
      if (k === 'querySelector') return sel => (sel === '#app' ? appEl : any);
      if (k === 'querySelectorAll') return sel => (sel === '.page-control span' ? [nextSpan] : sel === '.el-message-box__btns button' ? (boxOpen ? [cancelBtn, confirmBtn] : []) : sel === '.el-message-box__wrapper' ? (boxOpen ? [wrapperEl] : []) : []);
      if (k === 'contains') return () => true;
      return any;
    },
    set: () => true,
  });
  const fetchMock = async (url, init) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, '');
    const body = init && init.body ? JSON.parse(init.body) : {};
    let out = { ok: true };
    if (path === '/log' && body.op === 'paper') env.papers.push(body);
    else if (path === '/log' && body.op === 'scores') { const d = new Set(env.done.map(x => x.imageId)); out = { ok: true, items: env.items.filter(x => !d.has(x.imageId)).sort((a, b) => a.pos - b.pos) }; }
    else if (path === '/log' && body.op === 'scores-done') env.done.push(body);
    else if (path === '/log' && body.op === 'recheck-queue') out = { ok: true, items: [], order: [], full: 17 };
    else if (path === '/log') out = { ok: true, imageFiles: [] };
    return { ok: true, status: 200, text: async () => JSON.stringify(out), json: async () => out };
  };
  const sb = {
    document, console: { log() {}, warn() {}, error: console.error }, URL, AbortController, DOMException, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} }, ResizeObserver: function () { return { observe() {}, disconnect() {} }; },
    setInterval: () => 0, clearInterval() {}, addEventListener() {}, removeEventListener() {}, innerWidth: 1600, innerHeight: 900, fetch: fetchMock, Blob: function () {},
  };
  sb.window = sb;
  vm.createContext(sb);
  vm.runInContext(code, sb);
  const g = sb.__a2Grader;
  g.CONFIG.AUTO_SUBMIT_DELAY_MS = 30;
  // 启动时面板停在第 1 份；测试里模拟"用户停在第一份没改的"
  (async () => { const k = all.findIndex(p => p.checkStatus === 0); sp.currentPage = k + 1; sp.studentAnswerList = [all[k]]; sp.score = undefined; })();
  return { g, env, sp };
}

const ids = (p, k) => Array.from({ length: k }, (_, i) => p + (i + 1));

(async () => {
  console.log('--- 采集未阅：从第一份没改的开始，顺着"下一页"+确认框取 5 份（前面已经改了 3 份）');
  {
    const { g, env, sp } = makeEnv(ids('G', 3), ids('U', 12));
    await g.recheck.collectNext(5);
    check('存下了 5 份：编号 U1~U5、位置 4~8、一共 15 份', env.papers.length === 5 && env.papers.every((p, i) => p.imageId === 'U' + (i + 1) && p.pos === 4 + i && p.total === 15 && p.block === '四-18'), JSON.stringify(env.papers.map(p => [p.imageId, p.pos])));
    check('每份带着答题图网址', env.papers.every((p, i) => p.images.length === 1 && p.images[0] === `https://m.ai2k12.com/pU${i + 1}.jpeg`));
    check('只读：没提交、分数没变；学生姓名没发出去', env.submits.length === 0 && env.all.every(p => p.checkStatus === (p.id[0] === 'G' ? 1 : 0)) && !JSON.stringify(env.papers).includes('NAME-'));
    check('只发了编号、位置、图片这几样', env.papers.every(p => Object.keys(p).sort().join() === 'block,imageId,images,op,pos,total'), JSON.stringify(Object.keys(env.papers[0])));
    check('翻了 4 页（最后一份不用再翻），每次都点了确认框', env.nexts === 4 && env.confirms === 4, JSON.stringify({ nexts: env.nexts, confirms: env.confirms }));
    check('做完回到了第一份没改的，不再"忙"', env.returned >= 1 && sp.currentPage === 4 && !g.recheck.rc.busy, JSON.stringify({ returned: env.returned, page: sp.currentPage }));
  }
  console.log('--- 采集未阅：平台忙，第一下"下一页"被吞掉：隔几秒再点，不会一下翻两份');
  {
    const { g, env, sp } = makeEnv(ids('G', 2), ids('U', 6), { swallowNext: 1 });
    await g.recheck.collectNext(3);
    check('照样存下了 U1~U3 三份', env.papers.map(p => p.imageId).join() === 'U1,U2,U3', JSON.stringify(env.papers.map(p => p.imageId)));
    check('确认框只确认了 2 次（没有一下翻两份），点"下一页"共 3 次（含被吞掉的一次）', env.confirms === 2 && env.nexts === 3, JSON.stringify({ confirms: env.confirms, nexts: env.nexts }));
    check('做完回到第一份没改的', sp.currentPage === 3 && !g.recheck.rc.busy, String(sp.currentPage));
  }
  console.log('--- 采集未阅：要的比剩下的多，取到最后一份就停');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 3));
    await g.recheck.collectNext(10);
    check('只有 3 份没改的：存了 3 份，不报错', env.papers.length === 3 && env.papers.map(p => p.imageId).join() === 'U1,U2,U3', JSON.stringify(env.papers.map(p => p.imageId)));
    check('没有在最后一页之后乱翻', env.nexts === 2, String(env.nexts));
  }
  console.log('--- 按名单评分：5 份，各自分数不同，按平台自然的顺序提交');
  {
    const { g, env, sp } = makeEnv(ids('G', 3), ids('U', 12));
    const scores = [12, 0, 17, 6, 9];
    env.items = scores.map((s, i) => ({ imageId: 'U' + (i + 1), pos: 4 + i, score: s }));
    await g.recheck.applyList();
    check('提交了 5 份，编号和分数一一对上、顺序是 U1~U5', JSON.stringify(env.submits.map(s => s.id + ':' + s.score)) === '["U1:12","U2:0","U3:17","U4:6","U5:9"]', JSON.stringify(env.submits));
    check('平台里这 5 份改成了对应的分数（已阅）', scores.every((s, i) => { const p = env.all.find(x => x.id === 'U' + (i + 1)); return p.checkStatus === 1 && p.checkScore === s.toFixed(1); }));
    check('别的卷子没动（原来已改的还是 5 分，后面的 U6~U12 还没改）', ['G1', 'G2', 'G3'].every(id => env.all.find(x => x.id === id).checkScore === '5.0') && ids('U', 12).slice(5).every(id => env.all.find(x => x.id === id).checkStatus === 0));
    check('每份提交后都报回去了（5 条）', env.done.length === 5 && env.done.every((d, i) => d.imageId === 'U' + (i + 1) && d.score === scores[i]), JSON.stringify(env.done));
    check('不用点"下一页"（平台提交后自己翻），也没碰确认框', env.nexts === 0 && env.confirms === 0, JSON.stringify({ nexts: env.nexts, confirms: env.confirms }));
    check('停在名单后的第一份（U6），不再"忙"', sp.studentAnswer.id === 'U6' && !g.recheck.rc.busy, sp.studentAnswer.id);
    await g.recheck.applyList();
    check('再点一次不会重复提交（名单里的都已经做过）', env.submits.length === 5, String(env.submits.length));
  }
  console.log('--- 名单里有最后一份（提交后没有下一份可翻，页面不切走）：靠已阅份数 +1 确认成功');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 3));
    env.items = ids('U', 3).map((id, i) => ({ imageId: id, pos: 3 + i, score: 8 }));
    await g.recheck.applyList();
    check('三份都提交了，最后一份也记成"做完"（3 条）', env.submits.length === 3 && env.done.map(d => d.imageId).join() === 'U1,U2,U3', JSON.stringify({ s: env.submits.length, d: env.done.map(d => d.imageId) }));
    check('不再"忙"', !g.recheck.rc.busy);
  }
  console.log('--- 最后一份点了提交但没生效：不能算成功');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 3), { dropSubmitAt: 'U3' });
    env.items = ids('U', 3).map((id, i) => ({ imageId: id, pos: 3 + i, score: 8 }));
    await g.recheck.applyList();
    check('只算做完了 U1、U2，U3 没有记成"做完"', env.done.map(d => d.imageId).join() === 'U1,U2' && env.submits.length === 2, JSON.stringify({ s: env.submits.length, d: env.done.map(d => d.imageId) }));
  }
  console.log('--- 名单和当前这份对不上：一份都不提交');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 8));
    env.items = [{ imageId: 'U3', pos: 5, score: 10 }, { imageId: 'U4', pos: 6, score: 10 }];   // 第一份没改的是 U1，不在名单里
    await g.recheck.applyList();
    check('第一份(U1)不在名单里 → 一份都没提交', env.submits.length === 0, JSON.stringify(env.submits));
  }
  console.log('--- 名单里有不能提交的：分数越界、不是整数 → 到它就停，前面的已经提交');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 8));
    env.items = [
      { imageId: 'U1', pos: 3, score: 10 },
      { imageId: 'U2', pos: 4, score: 8 },
      { imageId: 'U3', pos: 5, score: 18 },               // 分数超过满分 17
      { imageId: 'U4', pos: 6, score: 6 },
    ];
    await g.recheck.applyList();
    check('提交了 U1、U2，到 U3（分数 18）停下，U4 没有动', JSON.stringify(env.submits.map(s => s.id + ':' + s.score)) === '["U1:10","U2:8"]' && env.all.find(x => x.id === 'U4').checkStatus === 0, JSON.stringify(env.submits));
  }
  console.log('--- 名单里漏了一份：到它就停，不会跳过去提交后面的');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 8));
    env.items = [{ imageId: 'U1', pos: 3, score: 10 }, { imageId: 'U3', pos: 5, score: 4 }];   // 没有 U2
    await g.recheck.applyList();
    check('只提交了 U1；U2 不在名单里，停下，U3 没动', JSON.stringify(env.submits.map(s => s.id)) === '["U1"]' && env.all.find(x => x.id === 'U3').checkStatus === 0, JSON.stringify(env.submits));
  }
  console.log('--- 提交没成功（页面没切走）：停下，不继续');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 6), { failSubmitAt: 'U2' });
    env.items = ids('U', 4).map((id, i) => ({ imageId: id, pos: 3 + i, score: 5 }));
    await g.recheck.applyList();
    check('U2 点了提交但页面没翻：不再继续（U3 没提交）', env.submits.every(s => s.id === 'U1' || s.id === 'U2') && !env.submits.some(s => s.id === 'U3'), JSON.stringify(env.submits));
  }
  console.log('--- 点了停止');
  {
    const { g, env } = makeEnv(ids('G', 2), ids('U', 20));
    env.items = ids('U', 20).map((id, i) => ({ imageId: id, pos: 3 + i, score: 6 }));
    const run = g.recheck.applyList();
    await wait(1500);
    g.recheck.rc.stop = true;
    await run;
    check('停止后不再提交后面的，不再"忙"', env.submits.length > 0 && env.submits.length < 20 && !g.recheck.rc.busy, JSON.stringify({ n: env.submits.length }));
  }
  console.log(`\n共 ${n} 项，失败 ${bad} 项`);
  process.exit(bad ? 1 : 0);
})();
