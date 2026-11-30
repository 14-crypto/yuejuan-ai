// 在 Node 里加载 ai2k12_grader.js（页面环境全部用空壳替身），只测判分函数
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(require('path').join(__dirname, '..', 'ai2k12_grader.js'), 'utf8');
const any = new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === Symbol.iterator ? function* () {} : any),
  apply: () => any, construct: () => any, set: () => true,
});
const sb = {
  document: any, console, URL, AbortController, DOMException, setTimeout, clearTimeout,
  localStorage: { getItem: () => null, setItem() {} },
  ResizeObserver: function () { return { observe() {}, disconnect() {} }; },
  setInterval: () => 0, clearInterval() {}, addEventListener() {}, removeEventListener() {}, innerWidth: 1600, innerHeight: 900,
  fetch: () => Promise.reject(new Error('no net')), Blob: function () {},
};
sb.window = sb;
vm.createContext(sb);
vm.runInContext(code, sb);
const g = sb.__a2Grader;
const block = g.CONFIG.BLOCKS['三-12'];
const K = Object.fromEntries(block.blanks.map(b => [b.no, b]));

let bad = 0, n = 0;
const show = v => (v === true ? '对' : v === false ? '错' : '？');
function t(no, read, want) {
  n++;
  const r = g.judgeBlank(K[no], read);
  const ok = r.correct === want;
  if (!ok) bad++;
  console.log((ok ? '  ok ' : 'FAIL ') + no + ' ' + JSON.stringify(read).padEnd(34) + ' → ' + show(r.correct) + (r.note ? '（' + r.note + '）' : '') + (ok ? '' : '   期望 ' + show(want)));
}
console.log('--- 第 12 题（-1 或 -1/2，两个值都要）');
t('12', '-1 或 -1/2', true);
t('12', '-1/2 或 -1', true);
t('12', '−1或−1/2', true);
t('12', '-1，-1/2', true);
t('12', '-1, -1/2', true);
t('12', 'k=-1或k=-1/2', true);
t('12', 'k = -1 或 k = -1/2', true);
t('12', '-1 或 -0.5', true);
t('12', '-1和-1/2', true);
t('12', '{-1,-1/2}', true);
t('12', '-1或-1/2.', true);
t('12', '(-1)或(-1/2)', true);
t('12', '-1 或 -½', true);
t('12', '-1', false);
t('12', '-1/2', false);
t('12', '-1 或 2', false);
t('12', '-1 或 -1/2 或 2', false);
t('12', '-1 或 -1', false);
t('12', '1 或 -1/2', false);
t('12', '', false);
t('12', '-1 或 -1/?', null);
t('12', '-1 或 -2/4', null);
t('12', '无解', false);
console.log('--- 第 13 题（[-21,39]）');
t('13', '[-21,39]', true);
t('13', '[-21, 39]', true);
t('13', '[−21，39]', true);
t('13', 'x∈[-21,39]', true);
t('13', '{x|-21≤x≤39}', true);
t('13', '[-21,39)', false);
t('13', '(-21,39]', false);
t('13', '(-21,39)', false);
t('13', '[-21,38]', false);
t('13', '[3/4,√3/2)', false);
t('13', '-21≤x≤39', false);
t('13', '[39,-21]', false);
t('13', '', false);
t('13', '[-21,3?]', null);
console.log('--- 第 14 题（2√2+1）');
t('14', '2√2+1', true);
t('14', '1+2√2', true);
t('14', '2√(2)+1', true);
t('14', '2*√2+1', true);
t('14', '2\\sqrt{2}+1', true);
t('14', '1+2√2.', true);
t('14', '(2√2+1)', true);
t('14', 'x=2√2+1', true);
t('14', '1', false);
t('14', '2√2', false);
t('14', '3.83', false);
t('14', '√8+1', null);
t('14', '1+√8', null);
t('14', '2√2-1', false);
t('14', '', false);
t('14', '2√2+?', null);
console.log('--- 算分');
const fin = (a, b, c) => [{ no: '12', correct: a }, { no: '13', correct: b }, { no: '14', correct: c }];
const s = (a, b, c) => g.scoreOf(block, fin(a, b, c));
[[true, true, true, 15], [true, false, true, 10], [false, false, false, 0], [false, true, false, 5], [true, true, false, 10]].forEach(([a, b, c, w]) => {
  n++;
  const got = s(a, b, c);
  if (got !== w) { bad++; console.log('FAIL 算分', a, b, c, got, '期望', w); } else console.log('  ok  算分', show(a) + show(b) + show(c), '→', got);
});
console.log(`\n共 ${n} 项，失败 ${bad} 项`);
process.exit(bad ? 1 : 0);
