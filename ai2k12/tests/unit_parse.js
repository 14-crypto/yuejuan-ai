// 模型返回格式的容错测试：各种写法能不能认出来；格式不对时 callModel 会不会把错处告诉模型再重来。用法：node unit_parse.js
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(require('path').join(__dirname, '..', 'ai2k12_grader.js'), 'utf8');
const any = new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? function* () {} : any),
  apply: () => any, construct: () => any, set: () => true,
});
const calls = [];            // callModel 发出的每次请求
let script = [];             // 每次请求依次返回什么（模型的内容）
const fetchMock = async (url, init) => {
  const body = JSON.parse(init.body);
  calls.push(body);
  const content = script.length ? script.shift() : '';
  const out = { choices: [{ message: { content } }] };
  return { ok: true, status: 200, text: async () => JSON.stringify(out), json: async () => out };
};
const sb = {
  document: any, console: { log() {}, warn() {}, error() {} }, URL, AbortController, DOMException, setTimeout, clearTimeout,
  localStorage: { getItem: () => null, setItem() {} },
  ResizeObserver: function () { return { observe() {}, disconnect() {} }; },
  setInterval: () => 0, clearInterval() {}, addEventListener() {}, removeEventListener() {}, innerWidth: 1600, innerHeight: 900,
  fetch: fetchMock, Blob: function () {},
};
sb.window = sb;
vm.createContext(sb);
vm.runInContext(code, sb);
const g = sb.__a2Grader;
const block = g.CONFIG.BLOCKS['三-12'];
let bad = 0, n = 0;
const check = (name, cond, detail) => { n++; if (!cond) bad++; console.log((cond ? '  ok ' : 'FAIL ') + name + (cond ? '' : '   [' + detail + ']')); };
const score = r => g.scoreOf(block, r.blanks.map(b => ({ no: b.no, correct: b.correct })));
const ok3 = (text, want, name) => {
  try {
    const r = g.parseResult(text, block);
    check(name + '：' + JSON.stringify(r.blanks.map(b => b.correct)) + ' → ' + score(r) + ' 分', score(r) === want, '得分 ' + score(r) + '，要 ' + want);
  } catch (e) { check(name, false, e.message); }
};

console.log('--- 要求的格式和各种不规范的写法（全对的答案：-1 或 -1/2、[-21,39]、2√2+1，应该都得 15 分）');
ok3('{"blanks":[{"no":"12","read":"-1 或 -1/2","crossed":"","unclear":false},{"no":"13","read":"[-21,39]","crossed":"","unclear":false},{"no":"14","read":"2√2+1","crossed":"","unclear":false}]}', 15, '要求的格式');
ok3('{"12":"-1 或 -1/2","13":"[-21,39]","14":"2√2+1"}', 15, '题号当字段名（这几天模型返回的）');
ok3('```json\n{\n  "12": "-1 或 -1/2",\n  "13": "[-21,39]",\n  "14": "2√2+1"\n}\n```', 15, '题号当字段名 + 带 ```json 代码块');
ok3('好的，结果如下：\n{"12":"-1 或 -1/2","13":"[-21,39]","14":"2√2+1"}\n以上。', 15, '前后有说明文字');
ok3('{"12":"-\\\\frac{1}{2} 或 -1","13":"[-21,39]","14":"2\\\\sqrt{2}+1"}', 15, '用了 LaTeX（\\frac、\\sqrt）');
ok3('{"12":{"read":"-1 或 -1/2","crossed":"","unclear":false},"13":{"read":"[-21,39]"},"14":{"read":"2√2+1"}}', 15, '每题是一个小对象');
ok3('[{"no":"12","read":"-1 或 -1/2"},{"no":"13","read":"[-21,39]"},{"no":"14","read":"2√2+1"}]', 15, '直接是数组');
ok3('["-1 或 -1/2","[-21,39]","2√2+1"]', 15, '只有字符串的数组（按顺序）');
ok3('{"answers":[{"no":"12","read":"-1 或 -1/2"},{"no":"13","read":"[-21,39]"},{"no":"14","read":"2√2+1"}]}', 15, '套了一层 answers');
ok3('{"result":{"12":"-1 或 -1/2","13":"[-21,39]","14":"2√2+1"}}', 15, '套了一层 result');
ok3('{"blanks":{"12":"-1 或 -1/2","13":"[-21,39]","14":"2√2+1"}}', 15, 'blanks 是对象');
ok3('{"第12题":"-1 或 -1/2","13题":"[-21,39]","14.":"2√2+1"}', 15, '题号写成"第12题"、"13题"、"14."');
ok3('{"12":["-1","-1/2"],"13":"[-21,39]","14":"2√2+1"}', 15, '12 题的两个值写成数组');
ok3('{"12":"k=-1 k=-1/2","13":"[-21,39]","14":"2√2+1"}', 15, '两个值中间的“或”丢了（k=-1 k=-1/2）');
console.log('--- 这几天真正出错的几份（模型返回的原文）');
ok3('{"12":"-\\\\frac{1}{2} 或 -1","13":"[-2\\\\sqrt{3}, -1]","14":"\\\\frac{\\\\sqrt{3}}{2}"}', 5, '第 88 份');
ok3('{\n  "12": "/",\n  "13": "",\n  "14": ""\n}', 0, '第 89 份');
ok3('{"12":"-1 或 -1/2","13":"[-24, 39]","14":""}', 5, '第 90 份');

console.log('--- 格式真的不对的：要报 FormatError（让 callModel 带着错处重来）');
for (const [name, text] of [['完全不是 JSON', '我看不清这张图'], ['缺了第 14 题', '{"12":"-1","13":"[-21,39]"}'], ['没有题号', '{"a":"1","b":"2"}'], ['空', '']]) {
  try { g.parseResult(text, block); check(name + '：不该通过', false, '通过了'); } catch (e) { check(name + '：报 FormatError（' + e.message.slice(0, 22) + '…）', e instanceof g.FormatError, e.constructor.name); }
}

(async () => {
  const run = () => g.callModel(g.CONFIG.MODEL, g.buildReadPrompt('三-12', block), block, ['https://m.ai2k12.com/x.jpg'], new AbortController().signal);
  console.log('--- callModel：请求和重试');
  calls.length = 0;
  script = ['{"12":"-1 或 -1/2","13":"[-21,39]","14":"2√2+1"}'];
  let r = await run();
  check('模型返回题号当字段名：第一次就收下，只发了 1 次请求', calls.length === 1 && score(r) === 15, 'calls ' + calls.length);
  const userMsg = calls[0].messages[1].content[0].text;
  check('用户消息里带着输出模板：真实的题号、blanks、no、read、crossed、unclear', /"blanks":\[\{"no":"12"/.test(userMsg) && userMsg.includes('"no":"13"') && userMsg.includes('"no":"14"') && userMsg.includes('"unclear":false'), userMsg.slice(-160));
  check('系统提示词和图片都在', calls[0].messages[0].role === 'system' && calls[0].messages[1].content.some(p => p.type === 'image_url'));

  calls.length = 0;
  const t0 = Date.now();
  script = ['抱歉，图片太模糊了', '{"blanks":[{"no":"12","read":"-1 或 -1/2","crossed":"","unclear":false},{"no":"13","read":"[-21,39]","crossed":"","unclear":false},{"no":"14","read":"2√2+1","crossed":"","unclear":false}]}'];
  r = await run();
  check('第一次不是 JSON：重试，第二次成功', calls.length === 2 && score(r) === 15, 'calls ' + calls.length);
  const m2 = calls[1].messages;
  check('重试时把模型自己的上一次输出和错在哪告诉它（不是原样再问一遍）',
    m2.length === 4 && m2[2].role === 'assistant' && m2[2].content === '抱歉，图片太模糊了' && m2[3].role === 'user' && m2[3].content.includes('不符合要求') && m2[3].content.includes('"blanks":[{"no":"12"'), JSON.stringify(m2.map(x => x.role)));
  check('格式不对的重试不用等（没有白等几秒）', Date.now() - t0 < 1500, (Date.now() - t0) + ' ms');

  calls.length = 0;
  script = ['{"12":"1"}', 'x', '{"a":1}'];
  try { await run(); check('三次都不对：应该报错', false, '没报错'); } catch (e) { check('三次都格式不对：发了 3 次请求，最后报 FormatError', calls.length === 3 && e instanceof g.FormatError, 'calls ' + calls.length + ' ' + e.constructor.name); }

  console.log(`\n共 ${n} 项，失败 ${bad} 项`);
  process.exit(bad ? 1 : 0);
})();
