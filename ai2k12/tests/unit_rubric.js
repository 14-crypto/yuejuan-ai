// 解答题（第 18 题，按采分点判分）的测试：解析、加总分、提示词、整条 decide。用法：node unit_rubric.js
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(require('path').join(__dirname, '..', 'ai2k12_grader.js'), 'utf8');
const any = new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? function* () {} : any),
  apply: () => any, construct: () => any, set: () => true,
});
const calls = [];
let script = [];
const fetchMock = async (url, init) => {
  calls.push(JSON.parse(init.body));
  const content = script.length ? script.shift() : '';
  const out = { choices: [{ message: { content } }] };
  return { ok: true, status: 200, text: async () => JSON.stringify(out), json: async () => out };
};
const sb = {
  document: any, console: { log() {}, warn() {}, error() {} }, URL, AbortController, DOMException, setTimeout, clearTimeout,
  localStorage: { getItem: () => null, setItem() {} }, ResizeObserver: function () { return { observe() {}, disconnect() {} }; },
  setInterval: () => 0, clearInterval() {}, addEventListener() {}, removeEventListener() {}, innerWidth: 1600, innerHeight: 900,
  fetch: fetchMock, Blob: function () {},
};
sb.window = sb;
vm.createContext(sb);
vm.runInContext(code, sb);
const g = sb.__a2Grader;
const block = g.CONFIG.BLOCKS['四-18'];
let bad = 0, n = 0;
const check = (name, cond, detail) => { n++; if (!cond) bad++; console.log((cond ? '  ok ' : 'FAIL ') + name + (cond ? '' : '   [' + detail + ']')); };

// 脚本判的两个采分点：2.4 距离的结果、3.3 BM 的长；其余是 AI 判的
const DEFAULT_READ = { '2.4': '2√2', '3.3': '1' };
// 一份"模型的回答"：给每个采分点的判断（ai 的：ok；脚本判的：学生写的最终结果）
const answer = (over = {}) => JSON.stringify({
  blanks: block.blanks.map(b => (b.kind === 'ai'
    ? { no: b.no, ok: over[b.no] === undefined || over[b.no] === 'unclear' ? true : over[b.no], read: '依据 ' + b.no, unclear: over[b.no] === 'unclear' }
    : { no: b.no, read: over[b.no] === undefined ? DEFAULT_READ[b.no] : over[b.no], crossed: '', unclear: false })),
});
const score = r => g.scoreOf(block, r.blanks.map(b => ({ no: b.no, correct: b.correct })));
const run = (over, name, want) => {
  try {
    const r = g.parseResult(answer(over), block);
    check(`${name}：${score(r)} 分`, score(r) === want, `得分 ${score(r)}，要 ${want}`);
    return r;
  } catch (e) { check(name, false, e.message); }
};
const NO_PART3 = { '3.1': false, '3.2': false, '3.3': '' };
const NO_PART2 = { '2.1': false, '2.2': false, '2.3': false, '2.4': '' };

console.log('--- 配置本身');
check('第 18 题满分 17 分（采分点分值加起来）', g.scoreOf(block, block.blanks.map(b => ({ no: b.no, correct: true }))) === 17);
check('三问分别是 6 / 6 / 5 分（照老师改过的 94 份归纳的）', ['1', '2', '3'].map(p => block.blanks.filter(b => b.no.startsWith(p + '.')).reduce((s, b) => s + b.points, 0)).join('/') === '6/6/5');
check('每个采分点都有编号、分值、标题；AI 判的有判定标准', block.blanks.every(b => b.no && b.points > 0 && b.title && (b.kind !== 'ai' || b.criterion)));
check('脚本判的只有 2.4（距离）和 3.3（BM 的长）', block.blanks.filter(b => b.kind !== 'ai').map(b => b.no).join() === '2.4,3.3');
check('参考解答里有几何法的证明（老师认几何法）', block.solution.includes('几何法') && block.solution.includes('中位线'));
check('页面上叫"四-18"，也认"五-18"这样的写法（题号在配置里是唯一的）', (() => {
  const nameOf = (typeNo, idx) => g.page.blockName({ questionData: { typeNo, questionIndex: idx } });
  return nameOf('四', '18') === '四-18' && nameOf('五', '18') === '四-18' && nameOf('三', '12') === '三-12' && nameOf('四', '19') === '四-19';
})());

console.log('--- 加总分：几种典型的情形（对照老师改过的卷子）');
run({}, '全对（第 5 份：17 分）', 17);
run(NO_PART3, '(1)(2) 全对、(3) 零分（第 9 份：12 分）', 12);
run({ ...NO_PART2, ...NO_PART3 }, '只做对第 (1) 问（第 2 份：6 分）', 6);
run({ '2.3': false, '2.4': '√2', ...NO_PART3 }, '(1) 对，(2) 建系和法向量对、距离错（第 8 份：8 分）', 6 + 1 + 1);
run({ '2.4': '2' }, '距离算错了（结果 2，别的都对）', 15);
run({ '1.1': false, '1.2': false, '1.3': false }, '(1) 全错', 11);
run({ '1.2': false, '1.3': false }, '(1) 只有准备工作（几何法、向量法都一样）', 13);
run({ '2.4': '4√2/2' }, '距离写成 4√2/2（认可的写法）', 17);
run({ '2.4': '4/√2' }, '距离写成 4/√2', 17);
run({ '2.4': 'd=2√2' }, '距离写成 d=2√2', 17);
run({ '3.3': 'BM=1' }, '写成 BM=1', 17);
run({ '3.3': '不存在' }, '结论写成"不存在"', 16);
run({ '3.3': '3' }, 'BM 写成 3', 16);
run({ '2.4': '' }, '距离没写', 15);

console.log('--- AI 判断的各种写法');
const flat = JSON.stringify(Object.fromEntries(block.blanks.map(b => [b.no, b.kind === 'ai' ? { ok: true, read: 'x' } : { read: DEFAULT_READ[b.no] }])));
try { check('题号当字段名（{"1.1":{"ok":true,…}}）：也认', score(g.parseResult(flat, block)) === 17); } catch (e) { check('题号当字段名', false, e.message); }
const strs = JSON.stringify({ blanks: block.blanks.map(b => (b.kind === 'ai' ? { no: b.no, ok: b.no === '1.1' ? '否' : 'true', read: 'x' } : { no: b.no, read: DEFAULT_READ[b.no] })) });
try { check('ok 写成 "true" / "否"：认', score(g.parseResult(strs, block)) === 15, score(g.parseResult(strs, block))); } catch (e) { check('ok 写成字符串', false, e.message); }
const fenced = '```json\n' + answer({ '1.2': false }) + '\n```';
try { check('带 ```json 围栏：认', score(g.parseResult(fenced, block)) === 14); } catch (e) { check('带围栏', false, e.message); }
const noOk = JSON.parse(answer()); delete noOk.blanks[1].ok;
try { g.parseResult(JSON.stringify(noOk), block); check('缺了某个采分点的 ok：要报格式错（让模型重来）', false, '没报错'); } catch (e) { check('缺了某个采分点的 ok：要报格式错（让模型重来）', e instanceof g.FormatError && /1\.2/.test(e.message), e.message); }
const missing = JSON.parse(answer()); missing.blanks.splice(4, 1);
try { g.parseResult(JSON.stringify(missing), block); check('少了一个采分点：要报错', false, '没报错'); } catch (e) { check('少了一个采分点：要报格式错', e instanceof g.FormatError, e.constructor.name + ' ' + e.message); }
const unc = g.parseResult(answer({ '3.2': 'unclear' }), block);
check('unclear 为 true 的采分点：判不了（correct 为 null），别的照常', unc.blanks.find(b => b.no === '3.2').correct === null && unc.blanks.filter(b => b.correct === null).length === 1);
check('记录里带着标题和分值（面板、日志上显示用）', unc.blanks.every(b => b.title && b.points > 0), JSON.stringify(unc.blanks[0]));

console.log('--- 提示词');
const prompt = g.buildRubricPrompt('四-18', block);
check('提示词里有题目、参考解答（含几何法）、17 分、每个采分点', prompt.includes(block.problem.slice(0, 20)) && prompt.includes('x²-35x+34=0') && prompt.includes('中位线') && prompt.includes('满分 17 分') && block.blanks.every(b => prompt.includes(b.no + '（' + b.points + ' 分）')), prompt.length);
check('脚本判的采分点标了"程序判"，AI 只抄结果', (prompt.match(/【程序判/g) || []).length === block.blanks.filter(b => b.kind !== 'ai').length);
check('输出格式示例里 AI 判的有 ok，脚本判的没有 ok', /\{"no":"1\.1","ok":true,"read":"依据","unclear":false\}/.test(prompt) && /\{"no":"2\.4","read":"学生写的最终结果"/.test(prompt));
check('判分原则里写明了：前面算错、后面用了错误结果也算没做到', prompt.includes('老师不因为“方法对”给分'));
check('填空题的提示词没受影响（还是抄写）', g.buildReadPrompt('三-12', g.CONFIG.BLOCKS['三-12']).includes('一字不差地抄下来'));

(async () => {
  console.log('--- callModel / decide：整条流程');
  calls.length = 0;
  script = [answer()];
  let res = await g.decide('四-18', block, ['https://m.ai2k12.com/x.jpg'], new AbortController().signal);
  check('全对：定分 17，不用审核，只发 1 次请求', !res.review && g.scoreOf(block, res.final) === 17 && calls.length === 1, JSON.stringify({ review: res.review, calls: calls.length }));
  const um = calls[0].messages[1].content[0].text;
  check('用户消息里是解答题的提示语和模板（有 ok、采分点编号）', um.includes('逐个采分点') && um.includes('"ok":true') && um.includes('"no":"3.3"'), um.slice(-200));
  check('系统提示词就是评分标准那份', calls[0].messages[0].content.includes('【评分标准】'));

  calls.length = 0;
  script = [answer({ '1.2': 'unclear', '3.2': 'unclear' })];
  res = await g.decide('四-18', block, ['https://m.ai2k12.com/x.jpg'], new AbortController().signal);
  check('有拿不准的采分点：不定分，原因里列出它们和"按没做到算"的分数', !res.final && /1\.2/.test(res.review) && /3\.2/.test(res.review) && /是 12 分/.test(res.review), res.review);

  calls.length = 0;
  script = ['我看不清这张图', answer()];
  res = await g.decide('四-18', block, ['https://m.ai2k12.com/x.jpg'], new AbortController().signal);
  check('第一次不是 JSON：带着错处重来，第二次成功（17 分）', calls.length === 2 && g.scoreOf(block, res.final) === 17 && calls[1].messages.length === 4, calls.length);

  console.log(`\n共 ${n} 项，失败 ${bad} 项`);
  process.exit(bad ? 1 : 0);
})();
