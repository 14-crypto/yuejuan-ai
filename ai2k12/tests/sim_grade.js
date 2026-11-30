// AI 阅卷主流程里"AI 出错"的处理：用假的页面和假的模型接口，跑 ai2k12_grader.js 里真的 start / gradePaper / callModel。用法：node sim_grade.js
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

const GOOD = '{"blanks":[{"no":"12","read":"-1 或 -1/2","crossed":"","unclear":false},{"no":"13","read":"[-21,39]","crossed":"","unclear":false},{"no":"14","read":"","crossed":"","unclear":false}]}';

// replies：模型接口依次怎么回：数字 = HTTP 状态码（错误）；字符串 = 模型返回的内容
// ver：脚本里的版本号（像转发程序交给网页时那样把占位符换掉，不给就不换）；served：转发程序 /ping 里报的版本（不给就像老的转发程序一样不带版本）
function makeEnv(replies, { mode = 'auto', attempts = 3, ver = null, served = undefined } = {}) {
  const papers = [0, 1, 2].map(i => ({ id: 'U' + i, userAnwerImages: 'https://m.ai2k12.com/p' + i + '.jpg', checkStatus: 0, checkScore: '0.0', sampleFlag: 0, abnormalStatus: 0 }));
  const env = { posts: 0, submits: [], bodies: [], served, onSubmit: null };
  const input = { value: '' };
  let score, cur = 0;
  const btn = {
    disabled: false, classList: { contains: () => false },
    click() {
      if (sp.submitting || sp.loading || score === undefined) return;
      sp.submitting = true;
      env.submits.push({ id: sp.studentAnswer.id, score });
      if (env.onSubmit) env.onSubmit();
      setTimeout(() => { papers[cur].checkStatus = 1; sp.submitting = false; sp.loading = true; setTimeout(() => { cur++; sp.studentAnswerList = cur < papers.length ? [papers[cur]] : []; sp.currentPage = cur + 1; sp.score = undefined; sp.loading = false; }, 80); }, 40);
    },
  };
  const sp = {
    $options: { name: 'SingleProofreading' }, $el: { querySelector: sel => (sel === '.score-input-wrap input' ? input : sel === '.submit-btn' ? btn : null) }, $children: [], _isDestroyed: false,
    loading: false, submitting: false, currentPage: 1, totalPage: 3, autoNext: true, readonly: false, maxScore: 15, innerScoreMode: 'panel',
    questionData: { typeNo: '三', questionIndex: '12' }, studentAnswerList: [papers[0]],
    get studentAnswer() { return this.studentAnswerList[0] || null; },
    get score() { return score; }, set score(v) { score = v; input.value = v === undefined ? '' : String(v); },
  };
  const root = { $options: { name: 'Root' }, $children: [{ $options: { name: 'App' }, $children: [sp] }], $data: {} };
  const appEl = { __vue__: root };
  const document = new Proxy({}, { get: (t, k) => (k === 'querySelector' ? sel => (sel === '#app' ? appEl : any) : k === 'contains' ? () => true : any), set: () => true });
  const queue = replies.slice();
  const fetchMock = async (url, init) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, '');
    let out = { ok: true }, status = 200;
    if (path === '/v1/chat/completions') {
      env.posts++;
      env.bodies.push(JSON.parse(init.body));
      const r = queue.length ? queue.shift() : GOOD;
      if (typeof r === 'number') { status = r; out = { error: { message: 'HTTP ' + r } }; } else out = { choices: [{ message: { content: r } }] };
    } else if (path === '/log') out = { ok: true, imageFiles: [] };
    else if (path === '/ping') out = env.served === undefined ? { ok: true, logCount: 0 } : { ok: true, logCount: 0, ver: env.served };
    return { ok: status < 400, status, text: async () => JSON.stringify(out), json: async () => out };
  };
  const sb = {
    document, console: { log() {}, warn() {}, error() {} }, URL, AbortController, DOMException, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} }, ResizeObserver: function () { return { observe() {}, disconnect() {} }; },
    setInterval: () => 0, clearInterval() {}, addEventListener() {}, removeEventListener() {}, innerWidth: 1600, innerHeight: 900,
    fetch: fetchMock, Blob: function () {},
  };
  sb.window = sb;
  vm.createContext(sb);
  vm.runInContext(ver ? code.replace("'__GRADER_VER__'", "'" + ver + "'") : code, sb);
  const g = sb.__a2Grader;
  g.CONFIG.AUTO_SUBMIT_DELAY_MS = 30;
  g.CONFIG.AI_ERROR_RETRY.waitSec = 1;
  g.CONFIG.MODEL.attempts = attempts;
  g.state.mode = mode;
  return { g, env, papers, sp };
}

const until = async (cond, ms) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (cond()) return true; await wait(100); } return false; };

(async () => {
  console.log('--- 全自动：中转站偶尔 502 / 超时 → 自动再试，不用你点开始');
  {
    const { g, env } = makeEnv([502, 502, GOOD], { attempts: 1 });   // 第一轮 1 次请求失败；第二轮（等 1 秒后）也失败；第三轮（再等 2 秒）成功
    await g.start();
    const ok = await until(() => env.submits.length >= 1, 15000);
    check('第一份：前两轮 502，第三轮成功，自动提交了（没有停下来）', ok && env.submits[0].id === 'U0' && env.submits[0].score === 10 && g.state.running, JSON.stringify({ ok, submits: env.submits, posts: env.posts, running: g.state.running }));
    check('第一份一共发了 3 次请求（失败 2 次 + 成功 1 次）', env.posts >= 3, String(env.posts));
    g.pause();
  }
  console.log('--- 全自动：连续出错超过 2 轮 → 才停下来');
  {
    const { g, env } = makeEnv([502, 502, 502, 502, 502], { attempts: 1 });
    await g.start();
    const stopped = await until(() => !g.state.running, 12000);
    check('3 轮（1 次 + 再试 2 轮）都 502：暂停了，没有提交', stopped && env.submits.length === 0 && env.posts === 3, JSON.stringify({ stopped, posts: env.posts, submits: env.submits.length }));
  }
  console.log('--- Key 不对（接口返回 401）：再试没用，马上停下来');
  {
    const { g, env } = makeEnv([401, 401, 401], { attempts: 1 });
    await g.start();
    const stopped = await until(() => !g.state.running, 8000);
    check('401：只发 1 次请求就暂停了', stopped && env.posts === 1 && env.submits.length === 0, JSON.stringify({ stopped, posts: env.posts }));
  }
  console.log('--- 模型一直格式不对：带着错处重试 3 次，还不行就停下来（不会白等再试好几轮）');
  {
    const { g, env } = makeEnv(['不是 JSON', '还是不是', '{"a":1}', '{"a":1}', '{"a":1}', '{"a":1}'], { attempts: 3 });
    await g.start();
    const stopped = await until(() => !g.state.running, 8000);
    check('格式不对：只发 3 次请求（带着错处重试），然后暂停；没有再等几轮重试', stopped && env.posts === 3 && env.submits.length === 0, JSON.stringify({ stopped, posts: env.posts }));
    check('第 2、3 次请求里带着模型上一次的输出和"不符合要求"', env.bodies[1].messages.length === 4 && env.bodies[2].messages.length === 6 && /不符合要求/.test(env.bodies[2].messages[5].content), JSON.stringify(env.bodies.map(b => b.messages.length)));
  }
  console.log('--- 半自动：出错就停下来（让你看到），不自己等几轮');
  {
    const { g, env } = makeEnv([502, 502, 502], { mode: 'semi', attempts: 1 });
    await g.start();
    const stopped = await until(() => !g.state.running, 6000);
    check('半自动：1 次失败就暂停', stopped && env.posts === 1, JSON.stringify({ stopped, posts: env.posts }));
  }
  console.log('--- 模型返回题号当字段名：一次就过，照常自动提交下一份');
  {
    const { g, env } = makeEnv(['{"12":"-1 或 -1/2","13":"[-21,39]","14":"2√2+1"}', '{"12":"1","13":"","14":""}'], { attempts: 3 });
    await g.start();
    const ok = await until(() => env.submits.length >= 2, 15000);
    check('连续两份都是这种写法：都一次读出来，分别提交 15 分和 0 分', ok && env.submits[0].score === 15 && env.submits[1].score === 0 && env.posts === 2, JSON.stringify({ submits: env.submits, posts: env.posts }));
    g.pause();
  }

  console.log('--- 软件更新了、网页没刷新：面板的版本和转发程序的对不上');
  {
    const { g, env } = makeEnv([], { ver: 'aaaa1111', served: 'bbbb2222' });
    await wait(300);   // 面板一加载就 ping 了一次
    check('版本对不上：面板标成旧版', g.stale === true, String(g.stale));
    await g.start();
    check('旧面板点开始：不开工（没发请求、没提交、没在运行）', !g.state.running && env.posts === 0 && env.submits.length === 0, JSON.stringify({ running: g.state.running, posts: env.posts, submits: env.submits.length }));
  }
  {
    const { g, env } = makeEnv([], { ver: 'aaaa1111', served: 'aaaa1111' });
    await wait(300);
    check('版本一样：不是旧面板', g.stale === false, String(g.stale));
    env.onSubmit = () => { env.served = 'bbbb2222'; g.pingProxy(); };   // 刚提交完第一份，软件被换成了新版
    await g.start();
    const stopped = await until(() => !g.state.running, 15000);
    check('改卷中发现软件换了新版：面板标成旧版', g.stale === true, String(g.stale));
    check('手上这份提交完就暂停了，没有接着改后面的', stopped && env.submits.length === 1 && env.submits[0].id === 'U0', JSON.stringify({ stopped, submits: env.submits }));
    env.served = 'aaaa1111';
    await g.pingProxy();
    check('版本又一样了（比如软件换回来）：不再是旧面板', g.stale === false, String(g.stale));
  }
  {
    const { g, env } = makeEnv([], { ver: 'aaaa1111' });   // 老的转发程序：/ping 不带版本
    await wait(300);
    check('转发程序没报版本（老版本）：不比，不当成旧面板', g.stale === false, String(g.stale));
    await g.start();
    const ok = await until(() => env.submits.length >= 1, 10000);
    check('转发程序没报版本：照常改卷', ok, JSON.stringify(env.submits));
    g.pause();
  }
  {
    const { g, env } = makeEnv([], { served: 'bbbb2222' });   // 直接拿源文件加载的：脚本里的版本号还是占位符
    await wait(300);
    check('脚本里没换上版本号（直接拿源文件加载）：不比', g.stale === false && g.PANEL_VER.startsWith('__'), String(g.stale));
    await g.start();
    const ok = await until(() => env.submits.length >= 1, 10000);
    check('脚本里没换上版本号：照常改卷', ok, JSON.stringify(env.submits));
    g.pause();
  }
  console.log(`\n共 ${n} 项，失败 ${bad} 项`);
  process.exit(bad ? 1 : 0);
})();
