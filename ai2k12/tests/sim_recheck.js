// 回评流程的模拟测试：用假的"平台页面"（按真实页面上量到的行为做的：阅卷记录按提交先后排、跳转、重新提交会改分、提交后自动翻到下一份）
// 跑 ai2k12_grader.js 里真的回评代码（locate / openAt / recheckOne / runRecheck）。用法：node sim_recheck.js
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(require('path').join(__dirname, '..', 'ai2k12_grader.js'), 'utf8');

const any = new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? function* () {} : any),
  apply: () => any, construct: () => any, set: () => true,
});
const wait = ms => new Promise(r => setTimeout(r, ms));
let bad = 0, n = 0;
function check(name, cond, detail) {
  n++;
  if (!cond) bad++;
  console.log((cond ? '  ok ' : 'FAIL ') + name + (cond ? '' : '   [' + detail + ']'));
}

// platformPapers：平台里已阅的卷子（按提交先后）；logIds：日志里提交过的卷子编号（按提交先后）
function makeEnv(platformPapers, logIds, queue) {
  const papers = platformPapers.map(id => ({ id, checkScore: '5.0', checkStatus: 1, userAnwerImages: `https://m.ai2k12.com/p${id}_a.jpeg,https://m.ai2k12.com/p${id}_b.jpeg`, studentName: 'NAME-' + id, studentNo: 'NO-' + id }));
  const unchecked = [{ id: 'U1', checkScore: '0.0', checkStatus: 0 }, { id: 'U2', checkScore: '0.0', checkStatus: 0 }];
  const env = { jumps: [], submits: [], results: [], samples: [], returned: 0, mode: 'checked' };
  const input = { value: '' };
  const btn = {
    disabled: false, classList: { contains: () => false },
    click() {
      const idx = sp.currentPage - 1;
      if (sp.submitting || sp.loading || sp.score === undefined) return;
      sp.submitting = true;
      env.submits.push({ id: sp.studentAnswer.id, score: sp.score });
      setTimeout(() => {
        sp.studentAnswer.checkScore = Number(sp.score).toFixed(1);
        sp.submitting = false;
        if (sp.autoNext && idx + 2 <= papers.length) jump(idx + 2);
      }, 60);
    },
  };
  const spEl = { querySelector: sel => (sel === '.score-input-wrap input' ? input : sel === '.submit-btn' ? btn : null) };
  let score;
  const sp = {
    $options: { name: 'SingleProofreading' }, $el: spEl, $children: [], _isDestroyed: false,
    loading: false, submitting: false, currentPage: 1, totalPage: papers.length, autoNext: true, readonly: false, maxScore: 15, innerScoreMode: 'panel',
    questionData: { typeNo: '三', questionIndex: '12' },
    studentAnswerList: [papers[0]],
    get studentAnswer() { return this.studentAnswerList[0] || null; },
    get score() { return score; },
    set score(v) { score = v; input.value = v === undefined ? '' : String(v); },
  };
  sp.score = Number(papers[0].checkScore);
  function jump(pos) {
    sp.loading = true;
    setTimeout(() => {
      sp.currentPage = pos;
      sp.studentAnswerList = [papers[pos - 1]];
      sp.score = Number(papers[pos - 1].checkScore);
      sp.loading = false;
    }, 90);
  }
  const rec = {
    $options: { name: 'GradingRecordsDialog' }, $children: [], _isDestroyed: false,
    onlyUnchecked: false, pageNum: 1, pageSize: 10, total: 0, rows: [], visible: false, loading: false,
    fetchList() {   // 和平台真的一样：不返回等待用的东西，取回来以后 loading 才变 false
      this.loading = true;
      const start = (this.pageNum - 1) * this.pageSize;
      setTimeout(() => {
        const all = papers.map((p, i) => ({ rn: i + 1, checkScore: p.checkScore, checkStatus: 1, pageNum: i + 1 })).reverse(); // 新的在前
        this.rows = all.slice(start, start + this.pageSize);
        this.total = papers.length;
        this.loading = false;
      }, 40);
    },
    onCellClick(item) { this.visible = false; env.jumps.push(item.jumpPage); env.mode = 'checked'; sp.totalPage = papers.length; jump(item.jumpPage); },
    async goLastUnchecked() {
      env.returned++;
      env.mode = 'unchecked';
      sp.loading = true;
      await wait(80);
      sp.totalPage = papers.length + unchecked.length;
      sp.currentPage = papers.length + 1;
      sp.studentAnswerList = [unchecked[0]];
      sp.score = undefined;
      sp.loading = false;
    },
  };
  const root = { $options: { name: 'Root' }, $children: [{ $options: { name: 'App' }, $children: [sp, rec] }], $data: {} };
  const appEl = { __vue__: root };
  const document = new Proxy({}, {
    get: (t, k) => (k === 'querySelector' ? sel => (sel === '#app' ? appEl : any) : k === 'contains' ? () => true : any),
    set: () => true,
  });
  const queueItems = queue.map(q => ({ id: q.regrade ? 'regrade:' + q.imageId : q.imageId + '|三-12', imageId: q.imageId, score: q.score, markAt: 1000 + Number(String(q.imageId).replace(/\D/g, '')), prev: 5, progress: q.imageId, ...(q.pos ? { pos: q.pos } : {}) }));
  const fetchMock = async (url, init) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, '');
    const body = init && init.body ? JSON.parse(init.body) : {};
    let out = { ok: true };
    if (path === '/log' && body.op === 'recheck-queue') {
      const done = new Set(env.results.filter(r => r.state === 'done').map(r => r.id));
      out = { ok: true, items: queueItems.filter(i => !done.has(i.id)), order: logIds, full: 15 };
    } else if (path === '/log' && body.op === 'recheck-result') {
      env.results.push(body);
    } else if (path === '/log' && body.op === 'sample') {
      env.samples.push(body);
    } else if (path === '/log') {
      out = { ok: true, imageFiles: [] };
    }
    return { ok: true, status: 200, text: async () => JSON.stringify(out), json: async () => out };
  };
  const sb = {
    document, console: { log() {}, warn: console.warn, error: console.error }, URL, AbortController, DOMException, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    ResizeObserver: function () { return { observe() {}, disconnect() {} }; },
    setInterval: () => 0, clearInterval() {}, addEventListener() {}, removeEventListener() {}, innerWidth: 1600, innerHeight: 900,
    fetch: fetchMock, Blob: function () {},
  };
  sb.window = sb;
  vm.createContext(sb);
  vm.runInContext(code, sb);
  const g = sb.__a2Grader;
  g.CONFIG.AUTO_SUBMIT_DELAY_MS = 30;
  return { g, env, papers, sp, rec };
}

(async () => {
  const ids = (from, k) => Array.from({ length: k }, (_, i) => String(from + i));

  console.log('--- 纯函数：从估计的位置往两边找');
  {
    const { g } = makeEnv(ids(1, 5), ids(1, 5), []);
    const { nextProbe, guessPosition } = g.recheck;
    const tried = new Set();
    const seq = [];
    for (let i = 0; i < 7; i++) { const p = nextProbe(5, 9, tried); if (p === null) break; tried.add(p); seq.push(p); }
    check('从 5 开始，先 5，再 6、4，再 7、3……不越界（最大 9）', JSON.stringify(seq) === '[5,6,4,7,3,8,2]', JSON.stringify(seq));
    const t2 = new Set(); const all = []; for (let i = 0; i < 40; i++) { const p = nextProbe(1, 3, t2); if (p === null) break; t2.add(p); all.push(p); }
    check('只有 3 份时：最多看 3 个位置，然后没有了（返回 null）', JSON.stringify(all) === '[1,2,3]', JSON.stringify(all));
    check('估计位置：日志第 4 份、日志里 10 份、平台 13 份 → 4+3=7', guessPosition(3, 10, 13) === 7);
    check('估计位置：日志里没有这份 → 平台最后一份', guessPosition(-1, 10, 13) === 13);
  }

  console.log('--- 平台比日志多 3 份（前 3 份是手动改的）：每份都一次跳准');
  {
    const platform = ids(100, 3).concat(ids(1, 20));          // 前 3 份日志里没有
    const { g, env, papers } = makeEnv(platform, ids(1, 20), [{ imageId: '5', score: 10 }, { imageId: '12', score: 0 }, { imageId: '20', score: 15 }]);
    g.state.mode = 'auto';
    await g.recheck.refreshQueue();
    check('取到了回评队列：3 份', g.recheck.rc.items.length === 3, String(g.recheck.rc.items.length));
    await g.recheck.runRecheck();
    const score = id => papers.find(p => p.id === id).checkScore;
    check('第 5 份改成 10、第 12 份改成 0、第 20 份改成 15', score('5') === '10.0' && score('12') === '0.0' && score('20') === '15.0', [score('5'), score('12'), score('20')].join());
    check('没动别的卷子（其余的还是 5 分）', papers.filter(p => !['5', '12', '20'].includes(p.id)).every(p => p.checkScore === '5.0'));
    check('提交了 3 次，每次提交的都是对的那一份', JSON.stringify(env.submits.map(s => s.id + ':' + s.score)) === '["5:10","12:0","20:15"]', JSON.stringify(env.submits));
    check('估计准确：每份只跳了一次（加上核对分数时不跳）', env.jumps.length === 3, JSON.stringify(env.jumps));
    check('结果都报回去了：3 条 done，带着标记时间', env.results.length === 3 && env.results.every(r => r.state === 'done' && r.markAt > 1000 && r.note === ''), JSON.stringify(env.results));
    check('做完回到了没改完的那批', env.returned === 1 && env.mode === 'unchecked');
    check('队列清空了', g.recheck.rc.items.length === 0 && !g.recheck.rc.busy);
  }

  console.log('--- 助手改分名单（带着已阅列表里的位置，日志里一份都没有）：每份直接跳到位置，一次跳准');
  {
    const { g, env, papers } = makeEnv(ids(1, 30), [], [{ imageId: '7', score: 0, pos: 7, regrade: true }, { imageId: '23', score: 3, pos: 23, regrade: true }]);
    g.state.mode = 'auto';
    await g.recheck.refreshQueue();
    await g.recheck.runRecheck();
    const score = id => papers.find(p => p.id === id).checkScore;
    check('第 7 份改成 0、第 23 份改成 3，别的没动', score('7') === '0.0' && score('23') === '3.0' && papers.filter(p => !['7', '23'].includes(p.id)).every(p => p.checkScore === '5.0'), [score('7'), score('23')].join());
    check('每份只跳了一次（直接去名单里写的位置）', JSON.stringify(env.jumps) === '[7,23]', JSON.stringify(env.jumps));
    check('结果报回去了：2 条 done，编号带 regrade:', env.results.length === 2 && env.results.every(r => r.state === 'done' && r.id.startsWith('regrade:')), JSON.stringify(env.results));
  }
  console.log('--- 名单里的位置写错了（那个位置上不是这份）：退回去按原来的办法找，不会改错人');
  {
    const { g, env, papers } = makeEnv(ids(1, 30), ids(1, 30), [{ imageId: '10', score: 0, pos: 12, regrade: true }]);
    g.state.mode = 'auto';
    await g.recheck.refreshQueue();
    await g.recheck.runRecheck();
    const score = id => papers.find(p => p.id === id).checkScore;
    check('改的是 10 号，12 号没动', score('10') === '0.0' && score('12') === '5.0', [score('10'), score('12')].join());
    check('先去了名单里写的第 12 份，发现不是，再按日志找到第 10 份', JSON.stringify(env.jumps) === '[12,10]', JSON.stringify(env.jumps));
  }

  console.log('--- 平台里有别人改的穿插在中间：估计偏了，靠核对编号往两边找');
  {
    // 平台顺序：1..6、手动改的 X1、X2、7..12、X3、13..20：日志第 k 份实际位置会比估计的靠后
    const platform = ids(1, 6).concat(['X1', 'X2']).concat(ids(7, 6)).concat(['X3']).concat(ids(13, 8));
    const { g, env, papers } = makeEnv(platform, ids(1, 20), [{ imageId: '3', score: 15 }, { imageId: '10', score: 10 }, { imageId: '18', score: 0 }]);
    g.state.mode = 'auto';
    await g.recheck.refreshQueue();
    await g.recheck.runRecheck();
    const score = id => papers.find(p => p.id === id).checkScore;
    check('三份都找对、改对了', score('3') === '15.0' && score('10') === '10.0' && score('18') === '0.0', [score('3'), score('10'), score('18')].join());
    check('别的卷子（包括手动改的 X1~X3）没动', papers.filter(p => !['3', '10', '18'].includes(p.id)).every(p => p.checkScore === '5.0'));
    check('每份都先核对了卷子编号：提交的就是目标那一份', JSON.stringify(env.submits.map(s => s.id)) === '["3","10","18"]', JSON.stringify(env.submits));
    check('跳转次数不多（每份 ≤ 4 次）', env.jumps.length <= 12, JSON.stringify(env.jumps));
    check('结果 3 条 done', env.results.filter(r => r.state === 'done').length === 3, JSON.stringify(env.results.map(r => r.state)));
  }

  console.log('--- 找不到的、本来就是这个分数的');
  {
    const platform = ids(1, 10);
    const { g, env, papers } = makeEnv(platform, ids(1, 10).concat(['999']), [{ imageId: '999', score: 10 }, { imageId: '4', score: 5 }]);
    g.state.mode = 'auto';
    await g.recheck.refreshQueue();
    await g.recheck.runRecheck();
    const r999 = env.results.find(r => r.id === '999|三-12'), r4 = env.results.find(r => r.id === '4|三-12');
    check('平台里没有的那份：报告 failed，说明原因，没有提交任何东西', r999 && r999.state === 'failed' && /没找到/.test(r999.note) && env.submits.length === 0, JSON.stringify(env.results));
    check('平台里已经是这个分数的：报告 done、不重复提交', r4 && r4.state === 'done' && /不用再提交/.test(r4.note), JSON.stringify(r4));
    check('卷子分数都没变', papers.every(p => p.checkScore === '5.0'));
    check('失败的还会留在队列里让你看到（done 的不在）', g.recheck.rc.items.every(i => i.id !== '4|三-12'));
  }

  console.log('--- 点了停止');
  {
    const { g, env, papers } = makeEnv(ids(1, 15), ids(1, 15), [{ imageId: '3', score: 15 }, { imageId: '8', score: 15 }, { imageId: '12', score: 15 }]);
    g.state.mode = 'auto';
    await g.recheck.refreshQueue();
    const run = g.recheck.runRecheck();
    await wait(900);
    g.recheck.rc.stop = true;
    await run;
    const changed = papers.filter(p => p.checkScore !== '5.0').map(p => p.id);
    check('停止后不再改后面的：最多改了前面做完的几份，且回到了没改完的那批', changed.length < 3 && env.returned === 1, JSON.stringify({ changed, returned: env.returned }));
  }

  console.log('--- 半自动：AI 把分填好，等你点“确认并下一个”');
  {
    const { g, env, papers, sp } = makeEnv(ids(1, 12), ids(1, 12), [{ imageId: '6', score: 10 }]);
    g.state.mode = 'semi';
    await g.recheck.refreshQueue();
    const run = g.recheck.runRecheck();
    await wait(1800);
    check('半自动：分数填进了打分框、没有自己提交', sp.studentAnswer.id === '6' && sp.score === 10 && env.submits.length === 0, JSON.stringify({ id: sp.studentAnswer.id, score: sp.score, submits: env.submits }));
    check('半自动：这时候提示在等你点确认', /请核对后点/.test(g.recheck.rc.msg), g.recheck.rc.msg);
    sp.$el.querySelector('.submit-btn').click();   // 老师点“确认并下一个”
    await run;
    check('老师点了确认以后：平台里改成了 10，结果报回 done', papers.find(p => p.id === '6').checkScore === '10.0' && env.results.length === 1 && env.results[0].state === 'done', JSON.stringify(env.results));
  }


  console.log('--- 采集已改卷：逐份跳过去，读出答题图网址和分数，交给转发程序存起来（只读）');
  {
    const { g, env, papers } = makeEnv(ids(1, 7), ids(1, 7), []);
    const scores = [0, 12, 17, 6, 9, 0, 3];
    papers.forEach((p, i) => { p.checkScore = scores[i].toFixed(1); });
    await g.recheck.collectGraded();
    check('7 份都采集了，按平台里已阅的顺序（第 1 份到第 7 份）', env.samples.length === 7 && env.samples.every((x, i) => x.pos === i + 1), JSON.stringify(env.samples.map(x => x.pos)));
    check('每份：卷子编号、总份数、你给的分、两张答题图的网址都对', env.samples.every((x, i) => x.imageId === String(i + 1) && x.total === 7 && x.score === scores[i] && x.images.length === 2 && x.images[0] === `https://m.ai2k12.com/p${i + 1}_a.jpeg` && x.block === '三-12'), JSON.stringify(env.samples[1]));
    check('只读：没有提交，也没有改任何分数', env.submits.length === 0 && papers.every((p, i) => p.checkScore === scores[i].toFixed(1)));
    check('学生的姓名、学号没有发出去（发的只有编号、分数、图片网址这几样）', !JSON.stringify(env.samples).includes('NAME-') && !JSON.stringify(env.samples).includes('NO-')
      && env.samples.every(x => Object.keys(x).sort().join() === 'block,imageId,images,op,pos,score,total'), JSON.stringify(Object.keys(env.samples[0])));
    check('做完回到了没改完的那批，没有留着"忙"的状态', env.returned === 1 && env.mode === 'unchecked' && !g.recheck.rc.busy);
  }
  {
    const { g, env } = makeEnv(ids(1, 30), ids(1, 30), []);
    const run = g.recheck.collectGraded();
    await wait(900);
    g.recheck.rc.stop = true;
    await run;
    check('点停止：不再采后面的，也回到了没改完的那批', env.samples.length > 0 && env.samples.length < 30 && env.returned === 1, JSON.stringify({ n: env.samples.length, returned: env.returned }));
  }
  {
    const { g, env, papers } = makeEnv(ids(1, 5), ids(1, 5), []);
    papers[2].userAnwerImages = '';   // 有一份没有答题图网址
    await g.recheck.collectGraded();
    check('某一份读不到答题图：只算它失败，别的照常采集', env.samples.filter(x => x.images.length).length === 4 && env.samples.length === 5, JSON.stringify(env.samples.map(x => x.images.length)));
  }

  console.log(`\n共 ${n} 项，失败 ${bad} 项`);
  process.exit(bad ? 1 : 0);
})();
