/*
 * 智学网 AI 阅卷助手 —— 数学题（填空题每空只分对错；解答题按给分点，每个给分点只分对错）
 *
 * 用法：
 *   1. 双击 start_zhixue_proxy.bat 启动本地转发程序，改卷期间窗口别关。
 *   2. 打开智学网阅卷页面，按 F12 → 控制台（Console），粘贴下面这一行后回车：
 *        (d=>{const s=d.createElement('script');s.src='http://127.0.0.1:8766/grader.js?'+Date.now();d.body.appendChild(s)})(document)
 *      刷新页面后要重新执行这一步。
 *   3. 页面左下角出现"智学网 AI 阅卷"面板，选好模式，点"开始"；随时可以点"暂停"。
 *
 * 换题时只需要改下面 CONFIG.BLOCKS 里的标准答案。
 */
(() => {
  'use strict';

  // ============================ 配置 ============================
  // 数学公式用 MathML 显示在面板上
  const frac = (a, b) => `<mfrac><mrow>${a}</mrow><mrow>${b}</mrow></mfrac>`;
  const PI = '<mi>π</mi>';

  const CONFIG = {
    PROXY: 'http://127.0.0.1:8766',
    // 判分流程（读和判分开：模型只负责照抄学生写的内容，看不到标准答案；对错由脚本按下面 BLOCKS 里的固定答案判）：
    //   现在只用 DeepSeek 一个模型（2026-09-23 老师定的：397～542 这 146 份里，只按 DeepSeek 判对 91%，
    //   三模型流程只对 83%，Luna 单独 72%，是 Luna 和 Sol 把 DeepSeek 判对的拉错了）：
    //     它抄的每道题脚本都判得出来，就按这个分数填分（全自动时直接提交）；有写法特殊判不了的，停下来等你审核；它出错就暂停
    //   想恢复三模型：把下面 Luna 那行的注释去掉（MODELS 里有两个模型时自动用回下面的流程）：
    //     1. 两个模型同时抄写；按抄写判出来的每道题对错都一致，就按这个分数填分
    //     2. 有题对错不一致：请 JUDGE 只重新抄写有分歧的那几道，按它抄的判分
    //     3. 前两个里有一个出错：JUDGE 顶上，和剩下那个核对，一致就给分
    //     4. 还是定不下来：停在这份等你审核，你提交后自动接着改下一份
    //   id 要和转发程序 zhixue_proxy.py 里 MODELS 的名字一样；params 是发给这个模型的额外参数
    MODELS: [
      // DeepSeek 会先"思考"再输出，涂改多的图思考很长：3000 不够用，思考完答案就被截掉了（返回空内容）
      { id: 'deepseek-v4.1-flash', label: 'DeepSeek', params: { temperature: 0, max_tokens: 8000 } },
      // { id: 'gpt-6-luna', label: 'Luna', params: { max_tokens: 3000 } },   // 一份约 6 秒
    ],
    // 裁判一份 10～80 秒，只在有分歧时用。中转站堵的时候它可能很久不返回：最多等 90 秒、不重试，超时就转人工审核
    JUDGE: { id: 'gpt-6-sol', label: 'Sol', params: { max_tokens: 3000 }, timeoutMs: 90000, attempts: 1 },
    BEEP_ON_REVIEW: true,         // 需要你审核时响一声
    // 各题块的标准答案（脚本按它判对错，不发给模型）。键名要和打分栏里题块的名字一样（比如 "12~14"、"19"）。
    // 每个给分点只分对错：对了给它的 points 分（没写就用题块的 points），错了 0 分；这份的分数是各给分点相加。
    //   kind: 'interval' 区间题，ends 是左右端点（按第一个写法算值）。写成区间或集合（[…]、α∈[…]、{α|…≤α≤…}）、
    //         两端都闭、端点的值一样就算对，角度制、几分之几 π、没化简都行；光写不等式 45°≤α≤135° 算错；
    //         没写 ° 的 [45,135] 交给你判
    //   kind: 'number' 数值题，forms 是认可的写法；写法不在里面、但算出来的值一样的（比如没化简的 2/√2），交给你判
    //   kind: 'check'  看方法的给分点（比如证明）：模型按 rule 检查学生的过程，符合就给分（这一项模型是知道要求的）
    //   type: 'solution' 解答题：ask 写"要模型抄哪个结果"，模型只抄每问最后的结果，不知道答案
    //   show：面板上显示的标准答案；answer：审阅页右边显示的标准答案（纯文字）
    BLOCKS: {
      '12~14': {
        points: 5,
        blanks: [
          {
            no: '12', kind: 'interval', ends: [['π/4', '1/4π', '45°'], ['3π/4', '3/4π', '135°']],
            show: `<math displaystyle="true"><mrow><mo>[</mo>${frac(PI, '<mn>4</mn>')}<mo>,</mo>${frac('<mn>3</mn>' + PI, '<mn>4</mn>')}<mo>]</mo></mrow></math>（或 [45°,135°]）`,
          },
          {
            no: '13', kind: 'number', forms: ['-1/2', '-0.5', '-.5'],
            show: `<math displaystyle="true"><mrow><mo>−</mo>${frac('<mn>1</mn>', '<mn>2</mn>')}</mrow></math>（或 −0.5）`,
          },
          {
            no: '14', kind: 'number', forms: ['√2'],
            show: '<math displaystyle="true"><msqrt><mn>2</mn></msqrt></math>',
          },
        ],
      },
      // 第 19 题（解答题，满分 17）：老师定的给分点 —— (1) 算对 m 给 3 分；(2) 先设点、列出 d=… 的公式并用这个方法证出来给 3 分，
      // 内切球半径、表面积两个数各 2 分；(3) 算出正确结果给满分 7 分
      '19': {
        type: 'solution',
        intro: '第 19 题是一道空间向量解答题，分 (1)(2)(3) 三问：(1) 求 m 的值；(2) 先证明点到平面的距离公式，再求一个几何体内切球的半径和表面积；(3) 求一个结果',
        blanks: [
          {
            no: '19(1)', points: 3, kind: 'number', forms: ['-2'], answer: 'm = −2', ask: '第 (1) 问学生最后求出的 m 的值',
            show: '<math><mi>m</mi><mo>=</mo><mo>−</mo><mn>2</mn></math>',
          },
          {
            no: '19(2)证明', points: 3, kind: 'check', answer: '先设平面上一点 Q，列出 d=|QP·n|/|n|，证出 d=|Ax₀+By₀+Cz₀+D|/√(A²+B²+C²)', ask: '第 (2) 问里学生证明点到平面距离公式的过程',
            rule: '先在平面 Ax+By+Cz+D=0 上设（取）一个点 Q（比如 Q(x₁,y₁,z₁)，或 Q(0,0,-D/C)），写出向量 QP，'
              + '再列出 d=|QP·n|/|n|（n=(A,B,C) 是平面的法向量），并由此推出 d=|Ax₀+By₀+Cz₀+D|/√(A²+B²+C²)。'
              + '三样都有才算符合；没设点、没列 d=|QP·n|/|n|、用了别的方法、或者没证到最后的公式，都算不符合',
            show: `先设平面上一点 Q，列出 <math><mi>d</mi><mo>=</mo>${frac('<mo>|</mo><mover><mi>QP</mi><mo>→</mo></mover><mo>·</mo><mover><mi>n</mi><mo>→</mo></mover><mo>|</mo>', '<mo>|</mo><mover><mi>n</mi><mo>→</mo></mover><mo>|</mo>')}</math> 并证出公式`,
          },
          {
            no: '19(2)r', points: 2, kind: 'number', forms: ['2√3/3', '2/3√3'], answer: 'r = 2√3/3', ask: '第 (2) 问学生求出的内切球半径',
            show: `<math><mi>r</mi><mo>=</mo>${frac('<mn>2</mn><msqrt><mn>3</mn></msqrt>', '<mn>3</mn>')}</math>`,
          },
          {
            no: '19(2)S', points: 2, kind: 'number', forms: ['16π/3', '16/3π'], answer: 'S = 16π/3', ask: '第 (2) 问学生求出的内切球表面积',
            show: `<math><mi>S</mi><mo>=</mo>${frac('<mn>16</mn>' + PI, '<mn>3</mn>')}</math>`,
          },
          {
            no: '19(3)', points: 7, kind: 'number', forms: ['16'], answer: '16', ask: '第 (3) 问学生最后求出的结果', // 老师给的答案
            show: '<math><mn>16</mn></math>',
          },
        ],
      },
    },
    AUTO_SUBMIT_DELAY_MS: 1500,   // 全自动：填好分后停多久再提交，方便你看一眼
    NEXT_PAPER_TIMEOUT_MS: 20000, // 全自动：提交后最多等多久切到下一份
    REQUEST_TIMEOUT_MS: 150000,   // 单次调用模型的超时（GPT 比较慢）
  };

  // 让模型只照抄学生写的内容：不给它标准答案，免得它把看不清的地方往答案上"脑补"（比如给 1/2 补上负号）。
  // 对错由脚本按 BLOCKS 里的答案判（judgeBlank）。
  // 提示词里的引号一律用中文引号“”：模型会照着用，英文双引号会把它输出的 JSON 弄坏
  function buildReadPrompt(blockName, block) {
    if (block.type === 'solution') return buildSolutionPrompt(blockName, block);
    const nos = block.blanks.map(b => b.no).join('、');
    const example = JSON.stringify({ blanks: block.blanks.map(b => ({ no: b.no, read: '照抄的内容', crossed: '', unclear: false })) });
    return `你负责把学生答题卡上的手写答案录入电脑。图片是一名学生第 ${blockName} 题这几道数学填空题的答案：每个题号（${nos}）后面横线上写的是这道题的答案。你只需要把学生写的内容一字不差地抄下来，不用判断对错，也不要自己解题。

【抄写要求】
1. 照原样抄，不要改正、化简、补全或换算：学生写 3/5 就抄 3/5，不要自己加负号或根号；写的是角度（比如 60°）就抄角度，不要换成弧度；区间的方括号、圆括号照原样抄。负号、根号、分子分母、括号开闭这些小地方要看仔细。
2. 用普通文字写数学符号，不要用 LaTeX：分数写成 a/b，分子或分母不止一个字符时加括号，比如 (3√5)/5、1/(2π)；分数后面还跟着别的，比如 ¾π，写成 (3/4)π；根号写成 √，根号下不止一个字符时加括号，比如 √(10)；圆周率写 π，负号写 -，角度写 °，并集写 ∪，小于等于写 ≤。
3. 被划掉、涂黑的内容不要抄进 read，写在 crossed 里；read 只写学生最后保留的答案。
4. 答案有一部分写到了横线上方或下方（比如分母写在横线下面），也是这道题的答案，要一起抄上。
5. 看不清的字符用 ? 代替，并把这道题的 unclear 设为 true。同一题写了两个答案、分不出哪个是最后的答案，就都抄上，中间用“或”隔开，unclear 设为 true。没写就填空字符串。
6. 题号、“三、填空题……”这类印刷文字不是学生写的；图上红色的勾、叉、分数是阅卷痕迹，都不要抄。
7. JSON 字符串里需要引号时用中文引号“”，不要用英文双引号。

【输出格式】只输出一个 JSON 对象，不要输出任何其他文字：
${example}`;
  }

  // 解答题：模型只抄每问最后得出的结果（不知道答案，对错由脚本判）；看方法的给分点（kind: 'check'）按 rule 检查过程
  function buildSolutionPrompt(blockName, block) {
    const reads = block.blanks.filter(b => b.kind !== 'check');
    const checks = block.blanks.filter(b => b.kind === 'check');
    const example = JSON.stringify({ blanks: block.blanks.map(b => (b.kind === 'check'
      ? { no: b.no, read: '学生这部分的关键步骤', ok: false, crossed: '', unclear: false }
      : { no: b.no, read: '照抄的结果', crossed: '', unclear: false })) });
    return `你负责把学生答题卡上的手写解答录入电脑。图片是一名学生第 ${blockName} 题的解答。${block.intro ? block.intro + '。' : ''}你不用自己解题，也不用判断结果对不对。

【要你照抄的结果】每一项抄学生最后得出的值：
${reads.map(b => `- ${b.no}：${b.ask}`).join('\n')}
${checks.length ? `
【要你检查的过程】
${checks.map(b => `- ${b.no}：${b.ask}。要求：${b.rule}。符合要求 ok 填 true，不符合填 false；read 里简要写出学生这部分的关键步骤`).join('\n')}
` : ''}
【抄写要求】
1. 只抄最后得出的结果，也就是等号最右边的那个值（比如学生写 V=4πr²/3=36π，就抄 36π）；照原样抄，不要改正、化简、补全或换算，没有负号就不要加负号。
2. 用普通文字写数学符号，不要用 LaTeX：分数写成 a/b，分子或分母不止一个字符时加括号，比如 (3√5)/5、1/(2π)；根号写成 √，根号下不止一个字符时加括号，比如 √(10)；圆周率写 π，负号写 -。
3. 被划掉、涂黑的内容不算，写在 crossed 里；read 只写学生最后保留的内容。
4. 看不清的字符用 ? 代替，并把这一项的 unclear 设为 true；学生没写到这一问、或者没求出这个值，read 填空字符串。
5. 图上红色的勾、叉、分数是阅卷痕迹，不要管。
6. JSON 字符串里需要引号时用中文引号“”，不要用英文双引号。

【输出格式】只输出一个 JSON 对象，blanks 里的 no 照下面原样写，不要输出任何其他文字：
${example}`;
  }

  // 前两个模型对有些题抄得不一样（判出来的对错不同）时，请裁判重新抄这几道。disputes：[{ no, reads: [{ label, read }] }]
  function buildJudgePrompt(blockName, block, disputes) {
    const sub = { ...block, blanks: block.blanks.filter(b => disputes.some(x => x.no === b.no)) };
    const lines = disputes.map(x => `${x.no}．` + x.reads.map(r => `${r.label} 抄成“${r.read || '（空）'}”`).join('；')).join('\n');
    return buildReadPrompt(blockName, sub) + `

【请你仔细核对】前两位老师对下面这几道题抄得不一样。请你仔细看图，重新抄写学生在这几道题横线上实际写的内容（可能和他们都不一样）。图里其他题不用管，只输出这几道题：
${lines}`;
  }
  // ==============================================================

  // 重复加载时先卸载旧的
  if (window.__zxGrader) { try { window.__zxGrader.destroy(); } catch (e) { console.warn(e); } }

  const LOG_KEY = 'zxGrader.log.v1';
  const UI_KEY = 'zxGrader.ui.v1';
  const cleanup = [];
  let shownBlock = null; // 当前页面上的题块（比如 "19"）：面板上的标准答案、日志表、审阅页都按它显示
  // 等待用 Worker 计时：阅卷页面在后台时（比如你切到审阅页看），浏览器会把页面里的 setTimeout 拖慢
  // （最少 1 秒，在后台待久了一分钟才跑一次），Worker 里的计时不受影响。开不了 Worker 就用普通的
  const sleep = (() => {
    const plain = ms => new Promise(r => setTimeout(r, ms));
    let w;
    try {
      w = new Worker(URL.createObjectURL(new Blob(['onmessage=e=>setTimeout(()=>postMessage(e.data.id),e.data.ms)'], { type: 'text/javascript' })));
    } catch (e) { return plain; }
    const waiting = new Map();
    let seq = 0, broken = false;
    const flush = () => { broken = true; waiting.forEach(r => r()); waiting.clear(); };
    w.onmessage = e => { const r = waiting.get(e.data); waiting.delete(e.data); if (r) r(); };
    w.onerror = flush;
    cleanup.push(() => { w.terminate(); flush(); });
    return ms => broken ? plain(ms) : new Promise(r => { const id = ++seq; waiting.set(id, r); w.postMessage({ id, ms }); });
  })();
  const p2 = n => String(n).padStart(2, '0');
  const nowStr = () => {
    const d = new Date();
    return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
  };
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const visible = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const ucHash = s => {
    let h = 2166136261;
    for (const ch of String(s)) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
    return h.toString(36);
  };

  // ---------------- 页面元素 ----------------
  // 阅卷区在一个同源的 iframe（/webmarking/）里；脚本从外层页面操作它
  const hostCache = new WeakMap(); // iframe 文档 -> 存卷子信息的 Vue 组件
  const page = {
    doc() {
      if (document.querySelector('#img_containter')) return document;
      for (const f of document.querySelectorAll('iframe')) {
        try {
          const d = f.contentDocument;
          if (d && d.querySelector('#img_containter')) return d;
        } catch (e) { /* 跨域 iframe，跳过 */ }
      }
      return null;
    },
    // 答题图有两种：
    //   页面刚打开时的第一份：阿里云 OSS 上带签名的临时链接（约 5 分钟过期），浏览器因为跨域读不到，交给本地转发程序下载
    //   之后的每一份：智学网提前加载好，图片直接以 data URL 嵌在页面里
    images: d => [...d.querySelectorAll('[id^="topicImg"]:not(#topicImgContent) img')]
      .filter(i => ((/^https?:/.test(i.src) && !/static\.zhixue\.com/.test(i.src)) || /^data:image\//.test(i.src))
        && !(i.complete && i.naturalWidth && i.naturalWidth < 100)), // 排除小图标
    // 存当前卷子信息的 Vue 组件：topicInfo.detail.scanRecordId 是这份答题卡的扫描记录编号
    topicHost(d) {
      const cached = hostCache.get(d);
      if (cached && !cached._isDestroyed && cached.$data.topicInfo) return cached;
      const app = d.querySelector('#app');
      let host = null;
      const walk = (vm, depth) => {
        if (!vm || host || depth > 15) return;
        if (vm.$data && vm.$data.topicInfo && vm.$data.topicInfo.detail) { host = vm; return; }
        vm.$children.forEach(c => walk(c, depth + 1));
      };
      walk(app && app.__vue__, 0);
      if (host) hostCache.set(d, host);
      return host;
    },
    recordId(d) {
      const det = page.detail(d);
      return det && det.scanRecordId ? String(det.scanRecordId) : '';
    },
    // 当前这份的信息：scanRecordId、paperImgIds（答题卡图片在 OSS 上的路径，答题图网址里带着它）等
    detail(d) {
      const h = page.topicHost(d);
      return (h && h.topicInfo && h.topicInfo.detail) || null;
    },
    // 考号的指纹（不记考号本身）：跳回某一份时，用它在"阅卷记录"里认出是哪一条
    userHash(d) {
      const h = page.topicHost(d);
      const det = h && h.topicInfo && h.topicInfo.detail;
      return det && det.userCode ? ucHash(det.userCode) : '';
    },
    inputs: d => [...d.querySelectorAll('#containter_topicTxt input.topictxt_input')].filter(visible),
    // 打分栏的 Vue 组件（scoreareaMultMarking），分数框 v-model 绑的是 topicTxtList[i].teacherScore
    vm(d) {
      const inp = d.querySelector('#containter_topicTxt input.topictxt_input');
      for (let e = inp; e; e = e.parentElement) {
        if (!e.__vue__) continue;
        let v = e.__vue__;
        while (v && !(v.$data && Array.isArray(v.$data.topicTxtList))) v = v.$parent;
        return v || null;
      }
      return null;
    },
    topicTxt(d) {
      const vm = page.vm(d);
      return vm && vm.topicTxtList && vm.topicTxtList[0] || null;
    },
    blockName(d) {
      const t = page.topicTxt(d);
      if (t && t.dipTitleCut) return String(t.dipTitleCut).trim();
      const l = d.querySelector('#containter_topicTxt .label');
      return l ? l.textContent.trim() : '';
    },
    teacherScore(d) {
      const t = page.topicTxt(d);
      if (t) return String(t.teacherScore ?? '').trim();
      const inp = page.inputs(d)[0];
      return inp ? inp.value.trim() : '';
    },
    submitBtn: d => d.querySelector('#bnt_save'),
    autoSubmitOn(d) {
      const s = d.querySelector('.auto_choose .el-switch');
      return !!(s && s.classList.contains('is-checked'));
    },
    progress(d) {
      const s = [...d.querySelectorAll('span')].find(e => e.childElementCount === 0 && /已阅量/.test(e.textContent));
      const m = s && s.parentElement.textContent.match(/(\d+)\s*\/\s*(\d+)/);
      return m ? `${m[1]}/${m[2]}` : '';
    },
    // 页面上的提示条和弹窗文字（提交后没切到下一份时，用来告诉你页面说了什么）
    toasts: d => [...d.querySelectorAll('.el-message, .el-message-box__message, .el-notification__content')]
      .filter(visible).map(n => n.textContent.trim()).filter(Boolean),
  };

  // 图片指纹：网址用文件路径 + 裁剪区域（签名、过期时间每次都变，不能算进去）；data URL 用长度 + 抽样哈希
  function imgSig(src) {
    if (!src.startsWith('data:')) {
      const u = new URL(src);
      return u.pathname + '#' + (u.searchParams.get('x-oss-process') || '');
    }
    let h = 2166136261;
    for (let i = 0; i < src.length; i += 97) h = Math.imul(h ^ src.charCodeAt(i), 16777619) >>> 0;
    return `data${src.length}:${h.toString(36)}`;
  }
  // 当前显示的是哪份卷子
  //   id：扫描记录编号 + 题块，用来记日志、记提交分
  //   key：id + 图片指纹，用来判断画面换没换（页面数据和图片不是同一瞬间更新的，两样都稳定了才算这份）
  function paperOf(d) {
    const imgs = page.images(d);
    if (!imgs.length) return null;
    if (imgs.some(i => !i.complete || !i.naturalWidth)) return { loading: true };
    const sig = imgs.map(i => imgSig(i.src)).join('|');
    const rec = page.recordId(d);
    const id = rec ? `${rec}|${page.blockName(d)}` : sig;
    return { id, key: `${id}|${sig}`, urls: imgs.map(i => i.src), imageId: rec };
  }

  // ---------------- 按固定答案判对错（模型只抄写，对错在这里判） ----------------
  // 把抄写的内容整理成统一写法：全角转半角、各种负号/π/根号/度数统一、LaTeX 转普通写法、去空格和句末标点
  function normMath(s) {
    let t = String(s || '')
      .replace(/\f(?=rac)/g, '\\f') // JSON 里的 \frac 会被解析成换页符 + rac
      .replace(/\\left|\\right|\\displaystyle|\$/g, '')
      .replace(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, '($1)/($2)')
      .replace(/\\sqrt\s*\{([^{}]*)\}/g, '√($1)').replace(/\\sqrt\s*/g, '√')
      .replace(/\\pi/g, 'π').replace(/\\alpha/g, 'α').replace(/\\theta/g, 'θ').replace(/\\cdot|\\times/g, '·')
      .replace(/\\cup/g, '∪').replace(/\\cap/g, '∩').replace(/\\in/g, '∈').replace(/\\mid/g, '|')
      .replace(/\\leq?(slant)?/g, '≤').replace(/\\geq?(slant)?/g, '≥').replace(/\^\s*\{?\\circ\}?|\\circ/g, '°')
      .replace(/\\[{}]/g, m => m[1]).replace(/\\[,;:!\s]/g, '').replace(/\\/g, '')
      .replace(/[º˚度]/g, '°'); // 放在 NFKC 前面：º 会被 NFKC 变成字母 o
    t = t.normalize('NFKC') // 全角括号逗号转半角，½ 拆成 1⁄2
      .replace(/[⁄÷]/g, '/').replace(/[−–—‐‑﹣]/g, '-').replace(/[⋅•∙]/g, '·')
      .replace(/Π|丌|pi/g, 'π').replace(/根号/g, '√').replace(/sqrt/g, '√')
      .replace(/<=|≦|⩽/g, '≤').replace(/>=|≧|⩾/g, '≥').replace(/[【〔]/g, '[').replace(/[】〕]/g, ']')
      .replace(/\s+/g, '');
    t = t.replace(/([)\]])[Uu]([(\[])/g, '$1∪$2'); // 并集写成字母 U
    // 去掉"（前面有划掉的[π/4,π/2)∪…）"这类说明：括号里以汉字开头，按括号层数找到它的结尾（区间的 [ ) 混用也算一层）
    for (let i = t.indexOf('('); i >= 0; i = t.indexOf('(', i + 1)) {
      if (!/[一-鿿]/.test(t[i + 1] || '')) continue;
      let depth = 0, j = i;
      for (; j < t.length; j++) {
        if ('([{'.includes(t[j])) depth++;
        else if (')]}'.includes(t[j]) && --depth === 0) break;
      }
      t = t.slice(0, i) + t.slice(j + 1);
      i--;
    }
    return t.replace(/^[一-鿿]+[:：]/, '').replace(/[.。,;:、]+$/, '');
  }
  const VAR = 'a-zα-ορ-ω'; // 变量名（希腊字母里去掉 π）
  // 小算式求值：数字、π、√、°（换成弧度）、加减乘除、括号、乘方，省略乘号的相乘（3π、2√3，和乘除同级、从左往右，所以 3/4π = (3/4)π）。
  // 算不出来返回 null
  function evalMath(s) {
    let i = 0;
    const post = v => { if (s[i] === '°') { i++; return v * Math.PI / 180; } return v; };
    function atom() {
      const c = s[i];
      if (c === '(') { i++; const v = expr(); if (v === null || s[i] !== ')') return null; i++; return post(v); }
      if (c === 'π') { i++; return post(Math.PI); }
      if (c === '√') { i++; const v = atom(); return v === null || v < 0 ? null : Math.sqrt(v); } // √ 只管紧跟着的数或括号
      const m = /^(\d+\.?\d*|\.\d+)/.exec(s.slice(i));
      if (!m) return null;
      i += m[0].length;
      return post(parseFloat(m[0]));
    }
    function power() {
      const v = atom();
      if (v === null || s[i] !== '^') return v;
      i++;
      const e = unary();
      return e === null ? null : Math.pow(v, e);
    }
    function unary() {
      if (s[i] === '-') { i++; const v = unary(); return v === null ? null : -v; }
      if (s[i] === '+') { i++; return unary(); }
      return power();
    }
    function term() {
      let v = unary();
      while (v !== null) {
        const c = s[i];
        if (c === '*' || c === '·' || c === '×') { i++; const w = unary(); v = w === null ? null : v * w; }
        else if (c === '/') { i++; const w = unary(); v = w === null || w === 0 ? null : v / w; }
        else if (c !== undefined && /[\d.π√(]/.test(c)) { const w = power(); v = w === null ? null : v * w; }
        else break;
      }
      return v;
    }
    function expr() {
      let v = term();
      while (v !== null && (s[i] === '+' || s[i] === '-')) {
        const op = s[i++];
        const w = term();
        v = w === null ? null : op === '+' ? v + w : v - w;
      }
      return v;
    }
    const v = s ? expr() : null;
    return v !== null && i === s.length && isFinite(v) ? v : null;
  }
  const same = (a, b) => a !== null && b !== null && Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b));
  const plain = t => t.replace(/[()·*]/g, ''); // 比较写法时不管括号和乘号：(3/4)π 和 3/4π 算同一种写法
  // 在最外层按分隔符切开（括号里的逗号不算）："√2，3/2"、"[…] 和 […]" 这种写了多个答案的
  function splitTop(t, seps) {
    const parts = [];
    let depth = 0, cur = '';
    for (const c of t) {
      if ('([{'.includes(c)) depth++;
      else if (')]}'.includes(c)) depth--;
      if (depth <= 0 && seps.includes(c)) { parts.push(cur); cur = ''; } else cur += c;
    }
    parts.push(cur);
    return parts.filter(Boolean);
  }
  // 一个区间 "[a,b)"：返回 { a, b, ca, cb（两端闭不闭）, sa, sb（端点原样） }；不是区间返回 null
  function parseInterval(t) {
    const m = /^([[(])(.+),(.+)([\])])$/.exec(t);
    if (m && splitTop(m[2] + ',' + m[3], ',').length === 2) {
      return { a: evalMath(m[2]), b: evalMath(m[3]), ca: m[1] === '[', cb: m[4] === ']', sa: m[2], sb: m[3] };
    }
    // 集合写法 {α|π/4≤α≤3π/4}；光写不等式 π/4≤α≤3π/4（不是区间也不是集合）另外标出来
    const q = new RegExp(`^(\\{[${VAR}]\\|)?(.+?)(≤|<)[${VAR}](≤|<)(.+?)(\\}?)$`, 'i').exec(t);
    if (q && !!q[1] === !!q[6]) return { a: evalMath(q[2]), b: evalMath(q[5]), ca: q[3] === '≤', cb: q[4] === '≤', sa: q[2], sb: q[5], set: !!q[1], ineq: !q[1] };
    return null;
  }
  // 判一个答案（已经整理过、只有一个答案）：{ correct: true | false | null, note }
  function judgeOne(k, t) {
    if (/[?？□]/.test(t)) return { correct: null, note: '有看不清的字' };
    if (k.kind === 'interval') {
      t = t.replace(new RegExp(`^[${VAR}]∈`, 'i'), ''); // α∈[…]
      const lo = evalMath(k.ends[0][0]), hi = evalMath(k.ends[1][0]);
      if (/[∪∩]/.test(t)) {
        // 并集：几段拼起来正好是答案区间（比如 [π/4,π/2)∪[π/2,3π/4]）的交给人判，其余算错
        const ps = t.split('∪').map(parseInterval);
        if (t.includes('∩') || ps.some(p => !p || p.a === null || p.b === null)) return { correct: false, note: '并集写法' };
        ps.sort((x, y) => x.a - y.a);
        let end = ps[0].b, cend = ps[0].cb, ok = same(ps[0].a, lo) && ps[0].ca;
        for (const p of ps.slice(1)) {
          if (p.a > end + 1e-9 || (same(p.a, end) && !cend && !p.ca)) ok = false; // 中间断开了
          if (p.b > end + 1e-9) { end = p.b; cend = p.cb; } else if (same(p.b, end)) cend = cend || p.cb;
        }
        return ok && same(end, hi) && cend ? { correct: true, note: '并集写法，拼起来和答案一样' } : { correct: false, note: '并集写法，范围不对' };
      }
      const p = parseInterval(t);
      if (!p || p.a === null || p.b === null) return { correct: false, note: '不是区间写法' };
      if (!same(p.a, lo) || !same(p.b, hi)) {
        // 没写 ° 的 [45,135]：意思说不准，交给你
        if (same(p.a, 45) && same(p.b, 135) && p.ca && p.cb && !p.ineq) return { correct: null, note: '像是角度但没写 °，需要你判' };
        return { correct: false, note: '端点不对' };
      }
      if (!p.ca || !p.cb) return { correct: false, note: '区间开闭不对' };
      if (p.ineq) return { correct: false, note: '只写了不等式，没写成区间或集合' }; // 你定的：45°≤α≤135° 不给分
      // 你定的：形式是区间或集合、意思一样就对，写成角度还是几分之几 π（没化简也行）都算
      const deg = p.sa.includes('°') || p.sb.includes('°');
      return { correct: true, note: [p.set ? '集合写法' : '', deg ? '角度制' : ''].filter(Boolean).join('、') };
    }
    // 数值题
    t = t.replace(new RegExp(`^[${VAR}]{1,3}=`, 'i'), ''); // k=-1/2
    const target = evalMath(k.forms[0]);
    const v = evalMath(t);
    if (v === null) return { correct: false, note: '写法认不出，按错算' };
    if (!same(v, target)) return { correct: false, note: '' };
    if (k.forms.map(plain).includes(plain(t)) || /^-?\d*\.?\d+$/.test(t)) return { correct: true, note: '' }; // 小数只要值完全相等（-0.50）
    return { correct: null, note: '值对，但写法和标准答案不一样（比如没化简），需要你判' };
  }
  // 这份的分数：各给分点对了就加上它的分值（给分点没写 points 就用题块的 points）
  const pointsOf = (block, no) => { const k = block.blanks.find(x => x.no === no); return (k && k.points) || block.points || 0; };
  const scoreOf = (block, final) => (final ? final.reduce((s, b) => s + (b.correct ? pointsOf(block, b.no) : 0), 0) : null);
  // 判一道题：read 是模型抄的原文。同一题写了多个答案：都不对就算错，有对的交给人判
  function judgeBlank(k, read) {
    if (k.kind === 'check') return { correct: null, note: '看方法的给分点由模型按要求检查' };
    const t = normMath(read);
    if (!t) return { correct: false, note: '没写' };
    const parts = splitTop(t, [',', ';', '和', '或', '及', '→']).filter(x => /[\dπ√°?□]/.test(x)); // 只有文字的部分（说明）不算答案
    if (parts.length > 1) {
      const rs = parts.map(x => judgeOne(k, x));
      if (rs.every(r => r.correct === false)) return { correct: false, note: '写了多个答案，都不对' };
      return { correct: null, note: '写了多个答案，其中有的可能是对的，需要你判' };
    }
    return judgeOne(k, parts[0] || t);
  }

  // ---------------- 调模型、算分 ----------------
  function looseParse(raw) { // JSON 不合法时按字段名抠：按 "no" 切成一段段，每段里各自找字段
    const str = (c, key) => { const m = new RegExp(`"${key}"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)"`).exec(c); return m ? m[1].replace(/\\(.)/g, '$1') : undefined; };
    const bool = (c, key) => { const m = new RegExp(`"${key}"\\s*:\\s*(true|false)`).exec(c); return m ? m[1] === 'true' : undefined; };
    const blanks = [];
    for (const c of raw.split(/(?="no"\s*:)/).slice(1)) {
      const no = /"no"\s*:\s*"?([^",}]+)"?/.exec(c), read = str(c, 'read');
      if (no && read !== undefined) blanks.push({ no: no[1], read, crossed: str(c, 'crossed') || '', ok: bool(c, 'ok'), unclear: !!bool(c, 'unclear') });
    }
    return { blanks };
  }
  function parseResult(text, block) {
    const s = text.indexOf('{'), e = text.lastIndexOf('}');
    if (s < 0 || e <= s) throw new Error('模型没有按格式返回：' + text.slice(0, 100));
    const raw = text.slice(s, e + 1).replace(/(?<!\\)\\(?=[a-zA-Z]{2,})/g, '\\\\'); // 模型还是写了 LaTeX（\frac、\sqrt）时别让 JSON 解析出错
    let o;
    try { o = JSON.parse(raw); } catch (err) { o = looseParse(raw); }
    if (!o || !Array.isArray(o.blanks)) throw new Error('模型返回缺少 blanks：' + raw.slice(0, 100));
    const yes = v => v === true || v === 'true' || v === 1 || v === '是';
    // 按题号对上：原样对（全角括号、空格不算）；纯数字题号也认"第12题"这种；都对不上但条数一样就按顺序
    const normNo = x => String(x ?? '').normalize('NFKC').replace(/\s+/g, '');
    const items = o.blanks.filter(Boolean);
    const pick = (k, i) => items.find(b => normNo(b.no) === normNo(k.no))
      || (/^\d+$/.test(k.no) ? items.find(b => String(b.no ?? '').replace(/\D/g, '') === k.no) : undefined)
      || (items.length === block.blanks.length ? items[i] : undefined);
    const blanks = block.blanks.map((k, i) => {
      const b = pick(k, i);
      if (!b || b.read === undefined) throw new Error(`模型没给出第 ${k.no} 题的抄写：` + raw.slice(0, 100)); // 缺了就重试
      const read = String(b.read ?? '').trim();
      const unclear = yes(b.unclear);
      let j;
      if (k.kind === 'check') { // 看方法的给分点：用模型检查的结果
        if (b.ok === undefined) throw new Error(`模型没给出第 ${k.no} 的检查结果：` + raw.slice(0, 100));
        j = unclear ? { correct: null, note: '模型看不清这部分过程' } : yes(b.ok) ? { correct: true, note: '' } : { correct: false, note: '过程不符合要求' };
      } else {
        j = judgeBlank(k, read);
      }
      return { no: k.no, read, crossed: String(b.crossed ?? '').trim(), unclear, correct: j.correct, note: j.note };
    });
    // reason：脚本判分时的说明（比如"区间开闭不对"），面板和日志里显示
    const reason = blanks.filter(b => b.note).map(b => `${b.no}：${b.note}`).join('；');
    return { blanks, unclear: blanks.some(b => b.unclear), reason };
  }
  // 一个模型的结果整理成日志里的样子
  const toRecord = x => (x.r
    ? { label: x.m.label, id: x.m.id, blanks: x.r.blanks, unclear: x.r.unclear, reason: x.r.reason }
    : { label: x.m.label, id: x.m.id, error: x.error.message });
  // 两个结果在哪几道题上对错不同（脚本判不了的 null 也算没定下来）
  const disputedNos = (a, b, block) => block.blanks
    .filter((k, i) => a.blanks[i].correct !== b.blanks[i].correct || a.blanks[i].correct === null).map(k => k.no);

  // 按 CONFIG 里说的流程定分。返回：
  //   { final: 每道题最后的对错（能定下来时）, review: 需要人工审核的原因, allFailed, agree, disputed, how, models, judge }
  async function decide(blockName, block, urls, signal, onStep) {
    const run = (m, prompt, blk) => callModel(m, prompt, blk, urls, signal).then(r => ({ m, r }), error => ({ m, error }));
    const judge = CONFIG.JUDGE;
    const first = await Promise.all(CONFIG.MODELS.map(m => run(m, buildReadPrompt(blockName, block), block)));
    if (signal.aborted) throw new DOMException('paused', 'AbortError');
    const ok = first.filter(x => x.r), failed = first.filter(x => x.error);
    const out = { models: first.map(toRecord), judge: null, agree: false, disputed: [], final: null, review: '', how: '', allFailed: false };
    if (!ok.length) { out.allFailed = true; return out; }
    const blankOf = (x, no) => x.r.blanks.find(b => b.no === no);
    const unsure = b => `第 ${b.no} 题写的是“${b.read}”，${b.note || '脚本判不了'}`;
    // 几个模型在某道题上抄成了同一个脚本判不了的写法（比如没化简的 2/√2）：再请别的模型也没用，直接交给你
    const stuckOn = (xs, nos) => nos.map(no => xs.map(x => blankOf(x, no)))
      .find(bs => bs.every(b => b.correct === null) && new Set(bs.map(b => normMath(b.read))).size === 1);

    // 只用一个模型：它抄的每道题都判得出来就定分，有判不了的交给你
    if (first.length === 1) {
      const x = ok[0];
      const b = x.r.blanks.find(y => y.correct === null);
      if (b) { out.review = unsure(b); return out; }
      out.agree = true;
      out.final = x.r.blanks.map(y => ({ no: y.no, correct: y.correct, by: '单独' }));
      out.how = `只用 ${x.m.label}`;
      return out;
    }

    if (ok.length === first.length) {
      out.disputed = disputedNos(ok[0].r, ok[1].r, block);
      if (!out.disputed.length) { // 前两个一致：直接定分
        out.agree = true;
        out.final = ok[0].r.blanks.map(b => ({ no: b.no, correct: b.correct, by: '一致' }));
        out.how = `${ok.map(x => x.m.label).join('、')} 一致`;
        return out;
      }
      const stuck = stuckOn(ok, out.disputed);
      if (stuck) { out.review = unsure(stuck[0]); return out; }
      // 有分歧：请裁判重新抄这几道
      onStep(`第 ${out.disputed.join('、')} 题有分歧，请 ${judge.label} 核对…`);
      const disputes = out.disputed.map(no => ({ no, reads: ok.map(x => ({ label: x.m.label, read: blankOf(x, no).read })) }));
      const sub = { ...block, blanks: block.blanks.filter(b => out.disputed.includes(b.no)) };
      const j = await run(judge, buildJudgePrompt(blockName, block, disputes), sub);
      if (signal.aborted) throw new DOMException('paused', 'AbortError');
      out.judge = toRecord(j);
      if (j.error) { out.review = `第 ${out.disputed.join('、')} 题 ${ok.map(x => x.m.label).join('、')} 判断不一致，${judge.label} 核对时出错`; return out; }
      const jn = j.r.blanks.find(b => b.correct === null);
      if (jn) { out.review = `${judge.label} 核对后，` + unsure(jn); return out; }
      out.final = ok[0].r.blanks.map(b => (out.disputed.includes(b.no)
        ? { no: b.no, correct: j.r.blanks.find(x => x.no === b.no).correct, by: judge.label }
        : { no: b.no, correct: b.correct, by: '一致' }));
      out.how = `第 ${out.disputed.join('、')} 题由 ${judge.label} 裁决`;
      return out;
    }

    // 前两个里有一个出错：裁判顶上，和剩下那个核对
    const alive = ok[0], dead = failed[0];
    onStep(`${dead.m.label} 出错，请 ${judge.label} 顶上核对…`);
    const j = await run(judge, buildReadPrompt(blockName, block), block);
    if (signal.aborted) throw new DOMException('paused', 'AbortError');
    out.judge = toRecord(j);
    if (j.error) { out.review = `${dead.m.label} 和 ${judge.label} 都出错了`; return out; }
    out.disputed = disputedNos(alive.r, j.r, block);
    if (out.disputed.length) {
      const stuck = stuckOn([alive, j], out.disputed);
      out.review = stuck ? unsure(stuck[0]) : `${dead.m.label} 出错，${alive.m.label} 和 ${judge.label} 在第 ${out.disputed.join('、')} 题判断不一致`;
      return out;
    }
    out.final = alive.r.blanks.map(b => ({ no: b.no, correct: b.correct, by: '一致' }));
    out.how = `${dead.m.label} 出错，${alive.m.label} 和 ${judge.label} 一致`;
    return out;
  }

  async function callModel(model, prompt, block, urls, pauseSignal) {
    const body = JSON.stringify({
      model: model.id,
      ...model.params,
      messages: [
        { role: 'system', content: prompt },
        { role: 'user', content: [
          { type: 'text', text: '请照原样抄写图片中学生写的填空题答案，只输出 JSON。' },
          ...urls.map(url => ({ type: 'image_url', image_url: { url } })), // 网址由本地转发程序下载成图片
        ] },
      ],
    });
    let lastErr = null, busy = false;
    const timeoutMs = model.timeoutMs || CONFIG.REQUEST_TIMEOUT_MS;
    for (let attempt = 0; attempt < (model.attempts || 3); attempt++) {
      if (attempt) await sleep(busy ? attempt * 6000 : attempt * 3000); // 被限流（429/503）时多等一会儿再试
      busy = false;
      if (pauseSignal.aborted) throw new DOMException('paused', 'AbortError');
      const ctrl = new AbortController();
      const onPause = () => ctrl.abort();
      pauseSignal.addEventListener('abort', onPause);
      let timedOut = false, settled = false;
      sleep(timeoutMs).then(() => { if (!settled) { timedOut = true; ctrl.abort(); } }); // 用 sleep：页面在后台时也准时
      let resp, raw;
      try {
        resp = await fetch(CONFIG.PROXY + '/v1/chat/completions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, signal: ctrl.signal });
        raw = await resp.text();
      } catch (e) {
        if (pauseSignal.aborted) throw e;
        lastErr = new Error(timedOut ? model.label + ' 超过 ' + timeoutMs / 1000 + ' 秒没返回' : '连不上本地转发程序（start_zhixue_proxy.bat 开着吗？）');
        continue;
      } finally {
        settled = true;
        pauseSignal.removeEventListener('abort', onPause);
      }
      if (resp.status === 429 || resp.status >= 500) {
        busy = resp.status === 429 || resp.status === 503;
        let msg = raw.slice(0, 150);
        try { msg = JSON.parse(raw).error.message || msg; } catch (e) { /* ignore */ }
        lastErr = new Error(msg);
        if (/过期/.test(msg)) break; // 链接过期，重试也没用
        continue;
      }
      if (!resp.ok) {
        let msg = raw.slice(0, 200);
        try { msg = JSON.parse(raw).error.message || msg; } catch (e) { /* ignore */ }
        throw new Error(`接口返回 ${resp.status}：${msg}`);
      }
      let data;
      try { data = JSON.parse(raw); } catch (e) { throw new Error('模型接口返回的不是 JSON：' + raw.slice(0, 150)); }
      let content = data && data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
      if (Array.isArray(content)) content = content.map(p => (typeof p === 'string' ? p : p.text || '')).join('');
      try { return parseResult(String(content || ''), block); } catch (e) { lastErr = e; } // 格式不对就重试
    }
    throw lastErr;
  }

  // ---------------- 填分 ----------------
  function fillScore(d, v) {
    const inputs = page.inputs(d);
    if (!inputs.length) throw new Error('找不到打分框');
    if (inputs.length > 1) throw new Error('打分栏里有多个分数框（可能开了“按步骤打分”），脚本只支持一个总分框');
    const inp = inputs[0], w = d.defaultView;
    const setter = Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype, 'value').set;
    inp.focus();
    setter.call(inp, String(v));
    inp.dispatchEvent(new w.Event('input', { bubbles: true })); // v-model 靠 input 事件更新 teacherScore
    inp.dispatchEvent(new w.Event('change', { bubbles: true }));
    const got = page.teacherScore(d);
    if (got !== String(v)) throw new Error(`分数没能填进平台（打分框显示 ${inp.value}，平台记录 ${got || '空'}）`);
  }

  // ---------------- 日志 ----------------
  let logs = [];
  try { logs = JSON.parse(localStorage.getItem(LOG_KEY) || '[]'); if (!Array.isArray(logs)) logs = []; } catch (e) { logs = []; }
  function saveLogs() {
    try { localStorage.setItem(LOG_KEY, JSON.stringify(logs.slice(-3000))); } catch (e) { /* ignore */ }
  }
  // 各模型的结果（含裁判）；只有一个模型时期的旧日志当成 DeepSeek 的结果
  const entryModels = e => {
    const ms = e.models && e.models.length ? e.models
      : (e.blanks && e.blanks.length ? [{ label: 'DeepSeek', blanks: e.blanks, reason: e.reason }] : []);
    return e.judge ? [...ms, { ...e.judge, isJudge: true }] : ms;
  };
  // 这份是不是需要人工审核（兼容旧日志）
  const needsReview = e => (e.review !== undefined ? !!e.review : (e.agree === false || !!e.unclear));
  // 日志表里的一行：每道题后面依次是各模型的 ✓/✗，裁判的放在括号里，最后是定下来的结果
  // 比如 12✓✓ 13✓✗(✗)→✗ 14✗✗
  const blanksText = e => {
    const ms = entryModels(e);
    if (!ms.length) return '';
    const nos = (ms.find(m => m.blanks) || { blanks: [] }).blanks.map(b => b.no);
    const mark = (m, no) => {
      if (m.error) return '？';
      const b = (m.blanks || []).find(x => x.no === no);
      return b ? (b.correct === null ? '？' : b.correct ? '✓' : '✗') : '';
    };
    return nos.map(no => {
      const fin = (e.final || []).find(x => x.no === no);
      const main = ms.filter(m => !m.isJudge).map(m => mark(m, no)).join('');
      const jm = ms.filter(m => m.isJudge).map(m => mark(m, no)).join('');
      return no + main + (jm ? `(${jm})` : '') + (fin && fin.by !== '一致' && fin.by !== '单独' ? '→' + (fin.correct ? '✓' : '✗') : '');
    }).join(' ');
  };
  // 第一次记某份卷子时，顺带把答题图发给转发程序存进 zhixue_images（浏览器里只记图片文件名，图本身太大）
  const pendingImages = new Map(); // 卷子 id -> 答题图地址
  function upsertLog(entry) {
    const i = logs.findIndex(e => e.id === entry.id);
    const merged = i >= 0 ? Object.assign(logs[i], entry) : entry;
    if (i < 0) logs.push(merged);
    saveLogs();
    ui.renderLog();
    const images = pendingImages.get(merged.id);
    pendingImages.delete(merged.id);
    fetch(CONFIG.PROXY + '/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(images ? { ...merged, images } : merged) })
      .then(r => { ui.setProxy(r.ok); return r.ok ? r.json() : null; })
      .then(res => {
        if (!res || !res.imageFiles || !res.imageFiles.length || merged.imageFiles) return;
        merged.imageFiles = res.imageFiles;
        saveLogs();
        if (state.shownId === merged.id) ui.showEntry(merged);
      })
      .catch(() => ui.setProxy(false));
    console.log('[智学网AI阅卷]', merged.progress, 'AI', merged.aiScore, '分', merged.finalScore != null ? '提交 ' + merged.finalScore + ' 分' : '', blanksText(merged) || merged.note || '');
    return merged;
  }

  // 你（或脚本）点"提交分数"/按回车时，记下实际提交的分数
  const finalSnap = new Map(); // 卷子 id -> 提交时平台记录的分数
  // 直接看页面上当前是哪份，所以暂停时（比如跳去回评改了分）也能记上
  function snapshotFinal() {
    const d = page.doc();
    const cur = d && paperOf(d);
    if (!cur || cur.loading) return;
    const v = page.teacherScore(d);
    if (v === '' || isNaN(Number(v))) return;
    const n = Number(v);
    finalSnap.set(cur.id, n);
    const e = logs.find(x => x.id === cur.id);
    if (e && e.finalScore !== n) { upsertLog({ id: cur.id, finalScore: n }); if (state.shownId === cur.id) ui.showEntry(e); }
  }
  const onDocClick = ev => {
    const t = ev.target;
    if (t && t.closest && t.closest('#bnt_save')) snapshotFinal();
  };
  const onDocKey = ev => {
    if (ev.key !== 'Enter') return;
    const t = ev.target;
    if (t && t.closest && t.closest('#zxg-root')) return; // 面板里的按键不算
    if (t && t.matches && !t.matches('input.topictxt_input') && t.matches('input, textarea, [contenteditable="true"]')) return; // 在别的输入框里回车不算
    snapshotFinal();
  };
  // 阅卷区在 iframe 里，事件要挂在 iframe 的文档上；iframe 重新加载后要重新挂
  let hookedDoc = null;
  function hookDoc(d) {
    if (d === hookedDoc) return;
    unhookDoc();
    if (!d) return;
    d.addEventListener('click', onDocClick, true);
    d.addEventListener('keydown', onDocKey, true);
    hookedDoc = d;
  }
  function unhookDoc() {
    if (!hookedDoc) return;
    try {
      hookedDoc.removeEventListener('click', onDocClick, true);
      hookedDoc.removeEventListener('keydown', onDocKey, true);
    } catch (e) { /* 旧文档已经没了 */ }
    hookedDoc = null;
  }
  const hookTimer = setInterval(() => hookDoc(page.doc()), 1000);
  hookDoc(page.doc());
  cleanup.push(() => { clearInterval(hookTimer); unhookDoc(); });

  // ---------------- 面板 ----------------
  const style = document.createElement('style');
  style.textContent = `
#zxg-root{position:fixed;left:16px;top:80px;width:680px;height:520px;min-width:420px;min-height:300px;max-width:calc(100vw - 8px);max-height:calc(100vh - 8px);resize:both;overflow:hidden;display:flex;flex-direction:column;z-index:2147483000;background:#fff;border:1px solid #d0d7e2;border-radius:8px 8px 2px 8px;box-shadow:0 6px 24px rgba(0,0,0,.15);font:13px/1.55 "Microsoft YaHei",-apple-system,sans-serif;color:#222}
#zxg-root.zxg-min{height:auto!important;min-height:0;resize:none}
#zxg-root *{box-sizing:border-box}
#zxg-root .zxg-head{flex:none;display:flex;align-items:center;gap:8px;padding:6px 10px;background:#f0f7f5;border-bottom:1px solid #dfece8;border-radius:8px 8px 0 0;cursor:move;user-select:none}
#zxg-root .zxg-dot{width:8px;height:8px;border-radius:50%;background:#aaa;flex:none}
#zxg-root.zxg-on .zxg-dot{background:#19a15f}
#zxg-root .zxg-state{color:#666}
#zxg-root .zxg-proxy{margin-left:auto;color:#999}
#zxg-root .zxg-proxy.ok{color:#19a15f}
#zxg-root .zxg-proxy.bad{color:#d4380d}
#zxg-root button{font:inherit;padding:2px 10px;border:1px solid #c8d0dc;border-radius:4px;background:#fff;color:#222;cursor:pointer}
#zxg-root button:hover{border-color:#15a589;color:#15a589}
#zxg-root button:disabled{opacity:.45;cursor:default;border-color:#c8d0dc;color:#222}
#zxg-root button.zxg-start{background:#15a589;border-color:#15a589;color:#fff}
#zxg-root button.zxg-start:disabled{color:#fff}
#zxg-root .zxg-body{flex:1;min-height:0;display:flex;flex-direction:column;padding:8px 10px 14px}
#zxg-root.zxg-min .zxg-body{display:none}
#zxg-root .zxg-row{flex:none;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#zxg-root .zxg-row label{display:flex;align-items:center;gap:3px;cursor:pointer}
#zxg-root .zxg-key{flex:none;margin-top:6px;padding:4px 8px;background:#f6fbfa;border:1px solid #dfece8;border-radius:4px}
#zxg-root .zxg-key .zxg-k{display:inline-flex;align-items:center;gap:4px;margin-right:18px;white-space:nowrap}
#zxg-root .zxg-key math{font-size:1.1em}
#zxg-root .zxg-alert{flex:none;display:none;margin-top:6px;padding:4px 8px;background:#fff4e5;border:1px solid #ffd591;border-radius:4px;color:#ad4e00}
#zxg-root .zxg-alert.show{display:block}
#zxg-root .zxg-cur{flex:2 1 0;min-height:70px;margin-top:6px;padding:6px 8px;background:#fafbfd;border:1px solid #eef1f6;border-radius:4px;overflow:auto}
#zxg-root .zxg-cur-head{font-weight:600}
#zxg-root .zxg-score{font-size:17px;color:#15a589;margin:0 3px}
#zxg-root .zxg-blank{margin-top:2px;padding:1px 4px;border-radius:3px}
#zxg-root .zxg-blank.zxg-dispute{background:#fff1e6;outline:1px solid #ffc89a}
#zxg-root .zxg-mlabel{color:#888;margin-left:6px}
#zxg-root .zxg-pic{display:block;max-width:100%;max-height:160px;margin-top:6px;border:1px solid #ddd}
#zxg-root a.zxg-jump{color:#1f6fff;cursor:pointer;text-decoration:underline}
#zxg-root button.zxg-jumpbtn{font-weight:400;padding:0 8px;border-color:#9ec5ff;color:#1f6fff}
#zxg-root .zxg-verdict-ok{color:#19a15f}
#zxg-root .zxg-verdict-bad{color:#d4380d}
#zxg-root .zxg-ok{color:#19a15f}
#zxg-root .zxg-bad{color:#d4380d}
#zxg-root .zxg-muted{color:#888}
#zxg-root .zxg-log-head{flex:none;display:flex;align-items:center;gap:8px;margin-top:6px}
#zxg-root .zxg-count{flex:1;min-width:0;color:#666;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#zxg-root .zxg-log-head button{flex:none;white-space:nowrap}
#zxg-root .zxg-log{flex:3 1 0;min-height:80px;margin-top:4px;overflow:auto;border:1px solid #eef1f6;border-radius:4px}
#zxg-root table{width:100%;border-collapse:collapse;table-layout:fixed}
#zxg-root th,#zxg-root td{padding:2px 6px;border-bottom:1px solid #f0f2f5;text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#zxg-root th{position:sticky;top:0;background:#f7f9fc;font-weight:600}
#zxg-root tbody tr{cursor:pointer}
#zxg-root tr.zxg-diff td{background:#fff7e6}
#zxg-root tr.zxg-review td{background:#fff1e6}
#zxg-root tbody tr:hover td{background:#eef4ff}
`;
  document.head.appendChild(style);
  cleanup.push(() => style.remove());

  const root = document.createElement('div');
  root.id = 'zxg-root';
  root.innerHTML = `
<div class="zxg-head"><span class="zxg-dot"></span><b>智学网 AI 阅卷</b><span class="zxg-state">已暂停</span><span class="zxg-proxy">转发程序：检测中…</span><button class="zxg-minbtn" title="收起/展开">—</button></div>
<div class="zxg-body">
  <div class="zxg-row">
    <button class="zxg-start">▶ 开始</button>
    <button class="zxg-pause" disabled>⏸ 暂停</button>
    <label><input type="radio" name="zxg-mode" value="semi" checked>半自动（AI 填分，你来提交）</label>
    <label><input type="radio" name="zxg-mode" value="auto">全自动（AI 填分并提交）</label>
  </div>
  <div class="zxg-key"></div>
  <div class="zxg-alert"></div>
  <div class="zxg-cur"><div class="zxg-cur-head zxg-muted">点"开始"后，AI 会识别当前这份答案并把分数填进打分框</div><div class="zxg-cur-blanks"></div><div class="zxg-cur-reason zxg-muted"></div></div>
  <div class="zxg-log-head"><span class="zxg-count"></span><button class="zxg-report" title="在新标签页打开带原图的审阅页，改卷的同时可以看；页面上可以筛选、刷新">📄 打开审阅页</button><button class="zxg-export">导出 CSV</button><button class="zxg-clear" title="只清空网页里的记录，本地 zhixue_log.csv 不受影响">清空日志</button></div>
  <div class="zxg-log"><table><colgroup><col style="width:70px"><col style="width:48px"><col style="width:40px"><col style="width:38px"><col></colgroup>
    <thead><tr><th>进度</th><th>时间</th><th>AI</th><th>提交</th><th>每题对错（依次 ${CONFIG.MODELS.map(m => esc(m.label)).join('、')}，括号里是裁判 ${esc(CONFIG.JUDGE.label)}，→ 后是最终判定；点一行看详情）</th></tr></thead><tbody></tbody></table></div>
</div>`;
  document.body.appendChild(root);
  cleanup.push(() => root.remove());
  const $ = sel => root.querySelector(sel);

  const ui = {
    setRunning(on) {
      root.classList.toggle('zxg-on', on);
      $('.zxg-state').textContent = on ? '运行中' : '已暂停';
      $('.zxg-start').disabled = on;
      $('.zxg-pause').disabled = !on;
      root.querySelectorAll('input[name=zxg-mode]').forEach(r => { r.disabled = on; });
    },
    setState(t) { $('.zxg-state').textContent = t; },
    // 跳转、补原图期间："开始"不能点，"暂停"用来叫停；text 为空表示做完了
    setBusy(text) {
      $('.zxg-state').textContent = text || (state.running ? '运行中' : '已暂停');
      $('.zxg-start').disabled = !!text || state.running;
      $('.zxg-pause').disabled = !text && !state.running;
    },
    setProxy(ok) {
      const e = $('.zxg-proxy');
      e.textContent = ok ? '转发程序：已连接' : '转发程序：没连上（先运行 start_zhixue_proxy.bat）';
      e.className = 'zxg-proxy ' + (ok ? 'ok' : 'bad');
    },
    alert(msg) {
      const e = $('.zxg-alert');
      e.textContent = msg || '';
      e.classList.toggle('show', !!msg);
    },
    // 标准答案用数学公式显示
    showKey(blockName) {
      const block = CONFIG.BLOCKS[blockName];
      if (!block) {
        $('.zxg-key').innerHTML = `<span class="zxg-bad">当前题块“${esc(blockName || '?')}”还没有配置标准答案</span>`;
        return;
      }
      const own = block.blanks.some(b => b.points); // 各给分点分值不一样（解答题）
      const full = block.blanks.reduce((s, b) => s + (b.points || block.points || 0), 0);
      $('.zxg-key').innerHTML = `<b>标准答案</b>（第 ${esc(blockName)} 题，${own ? `满分 ${full} 分，按给分点` : `每空 ${block.points} 分`}，只分对错）　`
        + block.blanks.map(b => `<span class="zxg-k">${esc(b.no)}．${b.show || esc(b.kind === 'interval' ? `[${b.ends[0][0]}, ${b.ends[1][0]}]` : (b.forms || [])[0] || '')}${own ? `（${b.points || block.points} 分）` : ''}</span>`).join('');
    },
    showWorking(entry) {
      state.shownId = entry.id;
      $('.zxg-cur-head').className = 'zxg-cur-head';
      $('.zxg-cur-head').textContent = `进度 ${entry.progress} · ${CONFIG.MODELS.map(m => m.label).join(' 和 ')} 识别中…`;
      $('.zxg-cur-blanks').innerHTML = '';
      $('.zxg-cur-reason').textContent = '';
    },
    showStep(text) { // 识别过程中的进展，比如"请裁判裁决…"
      $('.zxg-cur-head').textContent = text;
    },
    showEntry(e) {
      state.shownId = e.id;
      const ms = entryModels(e);
      const disputed = e.disputed || [];
      let verdict = '';
      if (needsReview(e)) verdict = `<span class="zxg-verdict-bad">需人工审核：${esc(e.review || '模型判断不一致')}</span>`;
      else if (e.how) verdict = `<span class="${e.agree ? 'zxg-verdict-ok' : 'zxg-verdict-bad'}">${esc(e.how)}</span>`;
      else if (e.agree) verdict = '<span class="zxg-verdict-ok">模型一致</span>';
      const extra = [verdict, e.finalScore != null ? `已提交 ${esc(e.finalScore)} 分` : ''].filter(Boolean).join(' · ');
      $('.zxg-cur-head').className = 'zxg-cur-head';
      const jumpBtn = e.finalScore != null ? `　<button class="zxg-jumpbtn" data-jump="${esc(e.id)}" title="在阅卷页面上打开这份（回评）">↩ 跳到这份</button>` : '';
      $('.zxg-cur-head').innerHTML = `进度 ${esc(e.progress)} · 第 ${esc(e.block)} 题 · AI<span class="zxg-score">${e.aiScore ?? '—'}</span>分${extra ? '　' + extra : ''}${jumpBtn}`;
      const nos = (ms.find(m => m.blanks) || { blanks: [] }).blanks.map(b => b.no);
      $('.zxg-cur-blanks').innerHTML = nos.map(no => {
        const cells = ms.map(m => {
          const tag = `<span class="zxg-mlabel">${m.isJudge ? '裁判 ' : ''}${esc(m.label)}：</span>`;
          if (m.error) return `${tag}<span class="zxg-bad">出错</span>`;
          const b = (m.blanks || []).find(x => x.no === no);
          if (!b) return ''; // 裁判只看有分歧的题
          const mark = b.correct === null ? '？' : b.correct ? '✓' : '✗';
          const tip = [b.note, b.crossed ? '划掉的：' + b.crossed : ''].filter(Boolean).join('；');
          return `${tag}<b${tip ? ` title="${esc(tip)}"` : ''}>${esc(b.read || '（空）')}</b> <span class="${b.correct ? 'zxg-ok' : 'zxg-bad'}">${mark}</span>`;
        }).filter(Boolean).join('　');
        const fin = (e.final || []).find(x => x.no === no);
        const finTxt = fin ? `　→ <span class="${fin.correct ? 'zxg-ok' : 'zxg-bad'}"><b>${fin.correct ? '对' : '错'}</b></span>` : '';
        return `<div class="zxg-blank${disputed.includes(no) ? ' zxg-dispute' : ''}">${esc(no)}．${cells}${finTxt}</div>`;
      }).join('');
      // 这份交给模型的答题原图（存在本机 zhixue_images 里，由转发程序提供），点一下在新标签页看大图
      $('.zxg-cur-blanks').insertAdjacentHTML('beforeend', (e.imageFiles || []).map(f => {
        const src = `${CONFIG.PROXY}/img/${encodeURIComponent(f.split('/').pop())}`;
        return `<a href="${esc(src)}" target="_blank" title="点开看大图"><img class="zxg-pic" src="${esc(src)}"></a>`;
      }).join(''));
      const reasons = ms.map(m => (m.error ? `${m.label} 出错：${m.error}` : m.reason ? `${m.label}：${m.reason}` : '')).filter(Boolean);
      $('.zxg-cur-reason').textContent = [...reasons, e.note ? '备注：' + e.note : ''].filter(Boolean).join('　');
    },
    renderLog() {
      // 只显示当前这道题的日志（不同题的日志分开）
      const mine = logs.filter(e => !shownBlock || e.block === shownBlock);
      const rows = mine.slice(-300).reverse();
      $('tbody').innerHTML = rows.map(e => {
        const diff = e.finalScore != null && e.aiScore != null && Number(e.finalScore) !== Number(e.aiScore);
        const review = needsReview(e);
        const txt = blanksText(e) || e.note || '';
        const prog = e.finalScore != null ? `<a class="zxg-jump" data-jump="${esc(e.id)}" title="跳到这份（回评）">${esc(e.progress)}</a>` : esc(e.progress);
        return `<tr data-id="${esc(e.id)}" class="${diff ? 'zxg-diff' : review ? 'zxg-review' : ''}"><td>${prog}</td><td>${esc((e.time || '').slice(11, 16))}</td><td>${e.aiScore ?? (review ? '审核' : '-')}</td><td>${e.finalScore ?? ''}</td><td title="${esc(txt)}">${esc(txt)}</td></tr>`;
      }).join('');
      const changed = mine.filter(e => e.finalScore != null && e.aiScore != null && Number(e.finalScore) !== Number(e.aiScore)).length;
      const reviewed = mine.filter(needsReview).length;
      const judged = mine.filter(e => e.judge && !needsReview(e)).length;
      $('.zxg-count').textContent = `${shownBlock ? `第 ${shownBlock} 题` : ''}日志 ${mine.length} 份` + (judged ? `，${judged} 份由裁判定分` : '')
        + (reviewed ? `，${reviewed} 份需人工审核（橙色）` : '') + (changed ? `，${changed} 份提交分和 AI 不同（黄色）` : '');
      $('.zxg-count').title = $('.zxg-count').textContent; // 面板窄时文字会被截断，鼠标移上去看全文
    },
  };

  // 点"进度"跳到那份卷子（回评），点这一行其他地方看详情
  const onJumpClick = ev => {
    const a = ev.target.closest('[data-jump]');
    if (!a) return false;
    const e = logs.find(x => x.id === a.dataset.jump);
    if (e) jumpTo(e);
    return true;
  };
  $('tbody').addEventListener('click', ev => {
    if (onJumpClick(ev)) return;
    const tr = ev.target.closest('tr');
    const e = tr && logs.find(x => x.id === tr.dataset.id);
    if (e) ui.showEntry(e);
  });
  $('.zxg-cur').addEventListener('click', onJumpClick);
  $('.zxg-start').addEventListener('click', () => start());
  $('.zxg-pause').addEventListener('click', () => pause('已暂停。点"开始"继续'));
  root.querySelectorAll('input[name=zxg-mode]').forEach(r => r.addEventListener('change', () => { if (r.checked) state.mode = r.value; }));
  $('.zxg-export').addEventListener('click', exportCsv);
  // 审阅页由本地转发程序提供（网页不能直接打开本机文件）；同一个名字，多次点击会复用同一个标签页
  $('.zxg-report').addEventListener('click', () => window.open(CONFIG.PROXY + '/log.html' + (shownBlock ? '?block=' + encodeURIComponent(shownBlock) : ''), 'zxg-review'));
  let clearArmedAt = 0;
  $('.zxg-clear').addEventListener('click', () => {
    const btn = $('.zxg-clear');
    if (Date.now() - clearArmedAt > 3000) {
      clearArmedAt = Date.now();
      btn.textContent = '再点一次确认';
      setTimeout(() => { btn.textContent = '清空日志'; }, 3000);
      return;
    }
    clearArmedAt = 0;
    logs = [];
    saveLogs();
    ui.renderLog();
    btn.textContent = '清空日志';
  });

  // ---- 面板位置和大小：拖标题栏移动，拖右下角调大小，收起/展开；都记在浏览器里，刷新后保持 ----
  let geo = {};
  try { geo = JSON.parse(localStorage.getItem(UI_KEY) || '{}') || {}; } catch (e) { geo = {}; }
  const saveGeo = () => { try { localStorage.setItem(UI_KEY, JSON.stringify(geo)); } catch (e) { /* ignore */ } };
  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), Math.max(lo, hi));
  let placing = false;
  function placePanel() {
    placing = true; // 程序自己调整尺寸时，不当成你拖出来的大小去保存
    setTimeout(() => { placing = false; }, 200);
    const vw = window.innerWidth, vh = window.innerHeight;
    const w = Math.min(geo.width || 680, vw - 8);
    const h = Math.min(geo.height || 520, vh - 8);
    root.style.width = w + 'px';
    root.style.height = h + 'px';
    root.style.left = clamp(geo.left ?? 16, 0, vw - w) + 'px';
    root.style.top = clamp(geo.top ?? vh - h - 16, 0, vh - 40) + 'px';
  }
  if (geo.min) root.classList.add('zxg-min');
  placePanel();
  window.addEventListener('resize', placePanel);
  cleanup.push(() => window.removeEventListener('resize', placePanel));

  let geoTimer = 0;
  const sizeWatcher = new ResizeObserver(() => {
    if (placing || root.classList.contains('zxg-min')) return; // 收起时高度是自动的，不记
    clearTimeout(geoTimer);
    geoTimer = setTimeout(() => {
      geo.width = Math.round(root.offsetWidth);
      geo.height = Math.round(root.offsetHeight);
      saveGeo();
    }, 300);
  });
  sizeWatcher.observe(root);
  cleanup.push(() => sizeWatcher.disconnect());

  $('.zxg-minbtn').addEventListener('click', () => {
    geo.min = root.classList.toggle('zxg-min');
    saveGeo();
  });

  (() => {
    let drag = null;
    $('.zxg-head').addEventListener('mousedown', ev => {
      if (ev.target.closest('button')) return;
      const r = root.getBoundingClientRect();
      drag = { x: ev.clientX, y: ev.clientY, left: r.left, top: r.top };
      ev.preventDefault();
    });
    const move = ev => {
      if (!drag) return;
      root.style.left = clamp(drag.left + ev.clientX - drag.x, 0, window.innerWidth - root.offsetWidth) + 'px';
      root.style.top = clamp(drag.top + ev.clientY - drag.y, 0, window.innerHeight - 40) + 'px';
    };
    const up = () => {
      if (!drag) return;
      drag = null;
      geo.left = parseFloat(root.style.left) || 0;
      geo.top = parseFloat(root.style.top) || 0;
      saveGeo();
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    cleanup.push(() => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); });
  })();

  function exportCsv() {
    const src = logs.filter(e => !shownBlock || e.block === shownBlock); // 只导出当前这道题
    const nos = [], labels = [];
    for (const e of src) {
      for (const m of entryModels(e)) {
        if (!labels.includes(m.label)) labels.push(m.label);
        for (const b of m.blanks || []) if (!nos.includes(b.no)) nos.push(b.no);
      }
    }
    const yn = v => (v === true ? '是' : v === false ? '否' : '');
    const head = ['题块', '进度', '时间', '图片ID', '模式', 'AI分', '提交分', '前两模型一致', '分歧题号', '定分方式', '需人工审核',
      ...nos.flatMap(no => [...labels.flatMap(lb => [`第${no}题${lb}识别`, `第${no}题${lb}对错`]), `第${no}题最终`]),
      ...labels.map(lb => `${lb}说明`), '备注'];
    const cell = v => { const s = String(v ?? ''); return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    const lines = [head.map(cell).join(',')];
    for (const e of src) {
      const byLabel = Object.fromEntries(entryModels(e).map(m => [m.label, m]));
      lines.push([e.block, e.progress, e.time, e.imageId, e.mode, e.aiScore, e.finalScore, yn(e.agree), (e.disputed || []).join('、'),
        e.how || '', needsReview(e) ? (e.review || '是') : '',
        ...nos.flatMap(no => [...labels.flatMap(lb => {
          const m = byLabel[lb];
          if (!m) return ['', ''];
          if (m.error) return ['出错', ''];
          const b = (m.blanks || []).find(x => x.no === no);
          return b ? [b.read, b.correct === null ? '？' : b.correct ? '对' : '错'] : ['', ''];
        }), (() => { const f = (e.final || []).find(x => x.no === no); return f ? (f.correct ? '对' : '错') : ''; })()]),
        ...labels.map(lb => { const m = byLabel[lb]; return m ? (m.error ? '出错：' + m.error : m.reason) : ''; }), e.note].map(cell).join(','));
    }
    const blob = new Blob([String.fromCharCode(0xFEFF) + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `智学网AI阅卷日志_${shownBlock ? '第' + shownBlock.replace(/[^0-9A-Za-z]+/g, '-') + '题_' : ''}${nowStr().replace(/[-: ]/g, '').slice(0, 12)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }

  async function pingProxy() {
    try {
      const r = await fetch(CONFIG.PROXY + '/ping', { cache: 'no-store' });
      ui.setProxy(r.ok);
      return r.ok;
    } catch (e) {
      ui.setProxy(false);
      return false;
    }
  }
  pingProxy();
  const pingTimer = setInterval(pingProxy, 30000);
  cleanup.push(() => clearInterval(pingTimer));

  // 标准答案、日志表随当前题块显示
  const keyTimer = setInterval(() => {
    const d = page.doc();
    const b = d ? page.blockName(d) : '';
    if (b && b !== shownBlock) { shownBlock = b; ui.showKey(b); ui.renderLog(); }
  }, 1000);
  cleanup.push(() => clearInterval(keyTimer));

  // ---------------- 主流程 ----------------
  const state = { running: false, gen: 0, mode: 'semi', paper: null, status: new Map(), ctrl: null, shownId: null };
  let busy = null; // 正在跳转或补原图时：{ what, stop }，点"暂停"会把 stop 设上

  function pause(msg) {
    state.running = false;
    state.gen++;
    if (state.ctrl) state.ctrl.abort();
    if (busy) busy.stop = true;
    ui.setRunning(false);
    if (msg !== undefined) ui.alert(msg);
  }

  function checkBlock(d) {
    const name = page.blockName(d);
    const block = CONFIG.BLOCKS[name];
    if (!block) return { error: `当前题块“${name || '?'}”还没有配置标准答案，请在 zhixue_grader.js 的 CONFIG.BLOCKS 里加上` };
    const readable = xs => Array.isArray(xs) && xs.length > 0 && xs.every(x => evalMath(normMath(x)) !== null);
    const bad = block.blanks.filter(b => (b.kind === 'interval' ? !(b.ends && b.ends.length === 2 && b.ends.every(readable))
      : b.kind === 'check' ? !String(b.rule || '').trim() : !readable(b.forms)))
      .map(b => b.no);
    if (bad.length) return { error: `第 ${bad.join('、')} 题的标准答案没填，或者写法脚本认不出（见 zhixue_grader.js 的 CONFIG.BLOCKS）` };
    return { name, block };
  }

  async function start() {
    if (state.running) return;
    if (busy) { ui.alert(`正在${busy.what}，等它做完再点开始`); return; }
    ui.alert('');
    const d = page.doc();
    if (!d) { ui.alert('没找到阅卷区。请确认在智学网的阅卷页面'); return; }
    if (page.autoSubmitOn(d)) { ui.alert('打分栏里的“自动提交”开着，会和脚本冲突，请先关掉再点开始'); return; }
    const chk = checkBlock(d);
    if (chk.error) { ui.alert(chk.error); return; }
    if (!(await pingProxy())) { ui.alert('连不上本地转发程序：请先双击 start_zhixue_proxy.bat，窗口别关'); return; }
    state.running = true;
    const gen = ++state.gen;
    ui.setRunning(true);
    mainLoop(gen).catch(e => { console.error(e); if (state.gen === gen) pause('脚本出错：' + e.message); });
  }

  // 等答题图加载好并且稳定，确定当前是哪份卷子
  async function waitStablePaper(alive) {
    let lastKey = null, since = 0, missingSince = 0;
    while (alive()) {
      const d = page.doc();
      const p = d && paperOf(d);
      if (!p) {
        missingSince = missingSince || Date.now();
        if (Date.now() - missingSince > CONFIG.NEXT_PAPER_TIMEOUT_MS) { pause('页面上没有答题图片了，可能已经改完'); return null; }
        await sleep(400);
        continue;
      }
      missingSince = 0;
      if (p.loading) { await sleep(300); continue; }
      if (p.key !== lastKey) { lastKey = p.key; since = Date.now(); await sleep(300); continue; }
      if (Date.now() - since < 500) { await sleep(200); continue; }
      if (state.paper && state.paper.key === p.key) return state.paper;
      p.preScore = page.teacherScore(d); // 刚出现时打分框里就有分：是回评或已经改过的卷子
      state.paper = p;
      return p;
    }
    return null;
  }

  // 等页面换成别的卷子；返回 true=换了，false=超时，null=已暂停
  async function waitPaperChange(key, timeoutMs, alive) {
    const t0 = Date.now();
    while (alive()) {
      const d = page.doc();
      const p = d && paperOf(d);
      if (p && !p.loading && p.key !== key) return true;
      if (Date.now() - t0 > timeoutMs) return false;
      await sleep(400);
    }
    return null;
  }

  async function mainLoop(gen) {
    const alive = () => state.running && state.gen === gen;
    while (alive()) {
      const paper = await waitStablePaper(alive);
      if (!paper) break;
      const st = state.status.get(paper.key);
      if (!st) {
        await gradePaper(paper, alive);
        continue;
      }
      if (st === 'submitted') {
        ui.setState('运行中 · 已提交，等下一份');
        const changed = await waitPaperChange(paper.key, CONFIG.NEXT_PAPER_TIMEOUT_MS, alive);
        if (changed === false) {
          const t = page.toasts(page.doc()).join('；');
          pause('提交后没有切到下一份' + (t ? '（页面提示：' + t + '）' : '') + '，已暂停。请看一下页面');
        }
        continue;
      }
      // filled / review / skipped：等你在页面上处理（提交后会自动切到下一份，全自动也会接着改）
      ui.setState(st === 'filled' ? '运行中 · 已填分，等你提交' : st === 'review' ? '运行中 · 等你审核这份' : '运行中 · 这份请你人工处理');
      await waitPaperChange(paper.key, Infinity, alive);
      if (alive()) ui.setState('运行中');
    }
  }

  async function gradePaper(paper, alive) {
    const auto = state.mode === 'auto';
    const d = page.doc();
    const chk = checkBlock(d);
    if (chk.error) { pause(chk.error); return; }
    const { name: blockName, block } = chk;
    const logged = logs.find(x => x.id === paper.id);
    const prev = logged && logged.finalScore != null ? logged : null;
    // AI 之前识别过、填好分还没交（中途暂停过，或跳去回评又回来了）：沿用之前的结果，不再调模型
    const ownFill = logged && !prev && logged.aiScore != null && paper.preScore === String(logged.aiScore);
    if (prev || (paper.preScore && !ownFill)) {
      // 已经交过分的卷子（回评、从日志跳过来的）：不重新识别，也不自动提交
      state.status.set(paper.key, 'skipped');
      if (logged) ui.showEntry(logged);
      const msg = `这份已经交过 ${prev ? prev.finalScore : paper.preScore} 分（回评），不自动识别。看完点页面上方的“继续阅卷”回到新卷子`;
      if (auto) pause(msg); else ui.alert(msg);
      return;
    }
    if (ownFill) {
      ui.showEntry(logged);
      if (needsReview(logged)) {
        state.status.set(paper.key, 'review');
        ui.alert(`${logged.review || '这份需要人工审核'}，请看图判分后点“提交分数”，提交后会自动接着改下一份`);
        return;
      }
      state.status.set(paper.key, 'filled');
      if (auto) await autoSubmit(paper, logged.aiScore, alive);
      return;
    }
    state.status.set(paper.key, 'grading');
    ui.alert('');
    ui.setState('运行中 · 识别中');
    const entry = {
      id: paper.id, block: blockName, imageId: paper.imageId, uc: page.userHash(d), progress: page.progress(d), time: nowStr(),
      mode: auto ? '全自动' : '半自动', aiScore: null, finalScore: null, agree: null, disputed: [], how: '', review: '',
      unclear: null, models: [], judge: null, final: null,
      note: paper.preScore ? `打开时已有 ${paper.preScore} 分` : '',
    };
    // 解答题：把各给分点的分值和标准答案一起记下，审阅页右边对照着显示
    if (block.type === 'solution') entry.key = block.blanks.map(b => ({ no: b.no, points: b.points || block.points, answer: b.answer || '' }));
    ui.showWorking(entry);
    if (!logs.some(x => x.id === paper.id && x.imageFiles)) pendingImages.set(paper.id, paper.urls);
    const ctrl = new AbortController();
    state.ctrl = ctrl;
    let res;
    try {
      res = await decide(blockName, block, paper.urls, ctrl.signal, text => { ui.showStep(`进度 ${entry.progress} · ${text}`); ui.setState('运行中 · 请裁判定分'); });
    } catch (e) {
      if (!ctrl.signal.aborted) throw e;
    } finally {
      if (state.ctrl === ctrl) state.ctrl = null;
    }
    if (ctrl.signal.aborted || !alive()) {
      state.status.delete(paper.key); // 继续后会重新识别这份
      ui.showEntry(Object.assign(entry, { note: '暂停时这份还没识别完，继续后会重新识别' }));
      return;
    }

    const score = scoreOf(block, res.final);
    Object.assign(entry, {
      aiScore: score, agree: res.agree, disputed: res.disputed, how: res.how, review: res.review, final: res.final,
      unclear: [...res.models, res.judge].some(m => m && m.unclear), models: res.models, judge: res.judge,
    });
    if (finalSnap.has(paper.id)) entry.finalScore = finalSnap.get(paper.id);
    else if (prev) entry.finalScore = prev.finalScore; // 回评时保留之前提交的分数

    if (res.allFailed) { // 模型都出错了（多半是网络或转发程序的问题）：暂停，检查后重试这份
      const who = res.models.length > 1 ? '前两个模型都' : res.models.map(m => m.label).join('');
      state.status.delete(paper.key);
      entry.review = `${who}出错`;
      upsertLog(entry);
      ui.showEntry(entry);
      pause(`${who}出错：` + res.models.map(m => `${m.label}：${m.error}`).join('；') + '。检查后点"开始"会重试这份');
      return;
    }

    // 识别期间卷子被换掉了（比如你手动提交了），就不填分
    const d2 = page.doc();
    const now = d2 && paperOf(d2);
    if (!now || now.key !== paper.key) {
      entry.note = (entry.note ? entry.note + '；' : '') + '识别完时卷子已经换了，没有填分';
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      return;
    }

    // 定不下来（裁判出错、或顶上后仍不一致）：不填分，停在这份等你看图判分；你提交后自动接着改下一份
    if (res.review) {
      state.status.set(paper.key, 'review');
      upsertLog(entry);
      ui.showEntry(entry);
      ui.alert(`${res.review}，需要你人工审核：请看图判分后点“提交分数”，提交后会自动接着改下一份`);
      beep();
      return;
    }

    if (page.autoSubmitOn(d2)) { // 运行中被打开了"自动提交"：填分可能直接交上去，不填，先暂停
      state.status.delete(paper.key);
      pause('打分栏里的“自动提交”被打开了，AI 填的分可能不经你确认就交上去，已暂停。请关掉后再点开始');
      return;
    }
    try {
      fillScore(d2, score);
    } catch (e) {
      entry.note = (entry.note ? entry.note + '；' : '') + e.message;
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      pause(e.message);
      return;
    }
    state.status.set(paper.key, 'filled');
    upsertLog(entry);
    ui.showEntry(entry);
    if (auto) await autoSubmit(paper, score, alive);
  }

  // 全自动：分数已经定下来，再核对一遍，然后提交
  async function autoSubmit(paper, score, alive) {
    ui.setState(`运行中 · ${CONFIG.AUTO_SUBMIT_DELAY_MS / 1000} 秒后提交`);
    await sleep(CONFIG.AUTO_SUBMIT_DELAY_MS);
    if (!alive()) return;
    const d3 = page.doc();
    const p3 = d3 && paperOf(d3);
    if (!p3 || p3.key !== paper.key) return; // 卷子已经变了
    if (page.teacherScore(d3) !== String(score)) { pause('打分框里的分数被改动过，这份没有自动提交'); return; }
    if (page.autoSubmitOn(d3)) { pause('打分栏里的“自动提交”被打开了，请关掉后再点开始'); return; }
    const btn = page.submitBtn(d3);
    if (!btn || btn.disabled) { pause('找不到可以点的“提交分数”按钮'); return; }
    btn.click();
    state.status.set(paper.key, 'submitted');
  }

  // 需要你审核时响一声（点"开始"时才能创建声音，浏览器不允许网页自己出声）
  let audioCtx = null;
  function beep() {
    if (!CONFIG.BEEP_ON_REVIEW || !audioCtx) return;
    try {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.frequency.value = 880;
      g.gain.value = 0.06;
      o.connect(g);
      g.connect(audioCtx.destination);
      o.start();
      o.stop(audioCtx.currentTime + 0.3);
    } catch (e) { /* ignore */ }
  }
  $('.zxg-start').addEventListener('click', () => {
    try { audioCtx = audioCtx || new AudioContext(); audioCtx.resume(); } catch (e) { /* ignore */ }
  });
  cleanup.push(() => { try { if (audioCtx) audioCtx.close(); } catch (e) { /* ignore */ } });

  // 只识别当前这份、不填分不提交（调试用：控制台运行 await __zxGrader.recognizeOnce()）
  async function recognizeOnce() {
    const d = page.doc();
    if (!d) throw new Error('没找到阅卷区');
    const p = paperOf(d);
    if (!p || p.loading) throw new Error('答题图还没加载好');
    const name = page.blockName(d);
    const block = CONFIG.BLOCKS[name];
    if (!block) throw new Error(`题块“${name}”没有配置标准答案`);
    const t0 = Date.now();
    const steps = [];
    const res = await decide(name, block, p.urls, new AbortController().signal, text => steps.push(text));
    const score = scoreOf(block, res.final);
    return { block: name, secs: Math.round((Date.now() - t0) / 1000), score, how: res.how, review: res.review, steps, final: res.final, models: res.models, judge: res.judge };
  }

  // ---------------- 跳到日志里的某一份、补原图 ----------------
  // 借用平台的"阅卷记录"：点列表里的某一条，就是回评那一份。列表里编号 1 是最近交的那份，
  // 日志里记的进度 P 是这份出现时已经改完的份数，所以它的编号大约是"总数 − P"；
  // 再用考号指纹（新日志）或扫描记录编号（旧日志）核对，对不上就在附近找。
  // 当时没存原图的，跳过去时顺手把页面上的答题图存进日志
  function findVm(d, test) {
    const app = d.querySelector('#app');
    let hit = null;
    const walk = (vm, depth) => {
      if (!vm || hit || depth > 15) return;
      if (test(vm)) { hit = vm; return; }
      vm.$children.forEach(c => walk(c, depth + 1));
    };
    walk(app && app.__vue__, 0);
    return hit;
  }
  const recordsList = d => findVm(d, vm => !!(vm.$options.methods || {}).toCherkItem && !!vm.pageInfo);
  function clickText(d, text) {
    const el = [...d.querySelectorAll('a, span, div, button')].find(e => e.childElementCount === 0 && e.textContent.trim() === text);
    if (el) el.click();
    return !!el;
  }
  async function waitFor(fn, ms = 8000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
      const v = fn();
      if (v) return v;
      await sleep(200);
    }
    return null;
  }
  async function openRecords(d) {
    let list = recordsList(d);
    if (!list) { clickText(d, '阅卷记录'); list = await waitFor(() => recordsList(d)); }
    if (list && await waitFor(() => list.pageInfo && list.pageInfo.totalCount)) return list;
    return null;
  }
  async function gotoPage(list, pageNo) {
    if (list.pageInfo.currentPage === pageNo) return true;
    list.pageInfo.nextPage = pageNo; // 平台的 nextPage() 是按 pageInfo.nextPage 去取那一页的
    list.nextPage();
    return !!await waitFor(() => list.pageInfo.currentPage === pageNo && list.pageList && list.pageList.length);
  }
  // 页面上现在这份：记录编号 + 答题图。答题图得是这份的（网址里带着这份答题卡的图片路径 paperImgIds）
  // 并且加载好了才算，免得页面数据换了、图还是上一份的时候存错图
  function shownPaper(d) {
    const det = page.detail(d);
    const p = paperOf(d);
    if (!det || !det.scanRecordId || !p || p.loading) return null;
    const ids = (det.paperImgIds || []).map(String).filter(Boolean);
    const mine = u => !/^https?:/.test(u) || !ids.length || ids.some(id => { try { return new URL(u).pathname.includes(id); } catch (e) { return false; } });
    return p.urls.every(mine) ? { rec: String(det.scanRecordId), urls: p.urls, det } : null;
  }
  // 日志里的这条是不是页面上这份：一般按扫描记录编号；最早几条记的是答题图路径（AfterCorrect_<编号>A），按路径里的编号认
  const UUID_RE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;
  function entryMatches(e, shown) {
    const id = String(e.imageId || '');
    if (!id || !shown) return false;
    if (id === shown.rec) return true;
    const m = id.length > 36 && id.match(UUID_RE);
    return !!m && [shown.rec, ...(shown.det.paperImgIds || []), ...shown.urls].some(s => String(s).includes(m[0]));
  }
  // 阅卷记录里一条的分数（score 是 {"12,-1":10.0} 这样的 JSON 字符串）
  function itemScore(it) {
    try {
      const o = typeof it.score === 'string' ? JSON.parse(it.score) : it.score;
      if (typeof o === 'number') return o;
      const vals = Object.values(o || {}).map(Number);
      return vals.length && vals.every(x => !isNaN(x)) ? vals.reduce((a, b) => a + b, 0) : null;
    } catch (e) { return null; }
  }
  const findLi = (list, k) => [...list.$el.querySelectorAll('li')].find(x => new RegExp('^' + k + '\\s').test(x.textContent.replace(/\s+/g, ' ').trim()));
  // 点开阅卷记录里编号为 k 的那条，等页面完全换成那份，返回页面上的这份 { rec, urls, det }；点不到或超时返回 null
  // （点的正好是页面上现在这份时页面不会变，也是返回 null）
  async function openItem(d, list, k) {
    const li = await waitFor(() => findLi(list, k), 5000);
    if (!li) return null;
    const before = page.recordId(d);
    li.click();
    return waitFor(() => { const s = shownPaper(d); return s && s.rec !== before ? s : null; }, 12000);
  }
  const near = (k0, total) => [0, -1, 1, -2, 2, -3, 3].map(x => k0 + x).filter(k => k >= 1 && k <= total);
  // 在阅卷记录里找到并点开日志里的这份，返回页面上的这份；找不到返回 null
  async function locate(d, entry) {
    const P = parseInt(String(entry.progress || ''), 10);
    let list = await openRecords(d);
    if (!list) throw new Error('打不开页面上的“阅卷记录”');
    const total = list.pageInfo.totalCount, size = list.pageInfo.pageSize || 10;
    const k0 = total - P;
    if (entry.uc) {
      // 有考号指纹：先看算出来的那页，没有再一页页找
      const pages = [...new Set([...near(k0, total).map(k => Math.ceil(k / size)), ...Array.from({ length: Math.ceil(total / size) }, (_, i) => i + 1)])];
      for (const pageNo of pages) {
        if (busy && busy.stop) return null;
        if (!await gotoPage(list, pageNo)) continue;
        const idx = list.pageList.findIndex(it => it && it.userCode && ucHash(it.userCode) === entry.uc);
        if (idx < 0) continue;
        const shown = await openItem(d, list, (pageNo - 1) * size + idx + 1);
        return shown && entryMatches(entry, shown) ? shown : null;
      }
      return null;
    }
    // 旧日志没有指纹：按编号点开，核对是不是这份，不对就试附近几条
    for (const k of near(k0, total)) {
      if (busy && busy.stop) return null;
      list = (await openRecords(d)) || list;
      if (!await gotoPage(list, Math.ceil(k / size))) continue;
      const shown = await openItem(d, list, k);
      if (shown && entryMatches(entry, shown)) return shown;
    }
    return null;
  }
  // 把页面上这份的答题图补存进日志（加原图功能以前改的卷子当时没存）；缺提交分的顺便补上
  // （回评时打分框里是当时交的分；和阅卷记录里的分数一致才记，免得读到上一份的）
  async function backfillEntry(entry, shown, d, listScore) {
    const target = logs.find(x => x.id === entry.id) || entry;
    const has = () => !!(target.imageFiles && target.imageFiles.length);
    const patch = { id: target.id };
    if (!has()) patch.images = shown.urls;
    const v = page.teacherScore(d);
    if (target.finalScore == null && listScore != null && v !== '' && Number(v) === listScore) patch.finalScore = listScore;
    if (!patch.images && patch.finalScore == null) return has();
    try {
      const r = await fetch(CONFIG.PROXY + '/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) });
      const res = r.ok ? await r.json() : null;
      if (res && res.imageFiles && res.imageFiles.length) target.imageFiles = res.imageFiles;
      if (res && patch.finalScore != null) target.finalScore = patch.finalScore;
      saveLogs();
      if (state.shownId === target.id) ui.showEntry(target);
    } catch (e) { ui.setProxy(false); }
    return has();
  }

  async function jumpTo(entry) {
    const d = page.doc();
    if (!d) return;
    if (busy) { ui.alert(`正在${busy.what}，等它做完再跳`); return; }
    const P = parseInt(String(entry.progress || ''), 10);
    if (!(P >= 0)) { ui.alert('这条日志没有记进度，没法跳'); return; }
    if (entry.finalScore == null) { ui.alert(`进度 ${entry.progress} 那份还没提交过分数，阅卷记录里还没有它`); return; }
    if (state.running) pause(''); // 跳过去是回评状态，AI 阅卷先停下
    const target = logs.find(x => x.id === entry.id) || entry;
    busy = { what: '跳转', stop: false };
    ui.setBusy('跳转中…');
    try {
      let shown = shownPaper(d);
      const here = !!shown && entryMatches(entry, shown);
      if (!here) {
        ui.alert(`正在跳到进度 ${entry.progress} 那份…`);
        shown = await locate(d, entry);
      }
      if (!shown) {
        const list = recordsList(d);
        ui.alert(`在阅卷记录里没找到进度 ${entry.progress} 那份。可以在页面的“阅卷记录”里编号 ${list ? list.pageInfo.totalCount - P : '（总数 − ' + P + '）'} 附近手动找`);
        return;
      }
      // 这份当时没存原图的话，页面上现在就是它的答题图，顺手存下来
      let extra = '';
      if (!(target.imageFiles && target.imageFiles.length)) {
        extra = (await backfillEntry(target, shown, d, null)) ? '这份当时没存原图，已补存进日志。' : '这份当时没存原图，补存没成功。';
      }
      ui.showEntry(target);
      ui.alert((here ? `页面上现在就是进度 ${entry.progress} 那份。` : `已跳到进度 ${entry.progress} 那份（回评状态，打分框里是当时交的 ${page.teacherScore(d) || entry.finalScore} 分）。`)
        + extra + '看完点页面上方的“继续阅卷”回到新卷子，再点“开始”接着 AI 阅卷');
    } catch (e) {
      ui.alert('跳转失败：' + e.message);
    } finally {
      busy = null;
      ui.setBusy('');
    }
  }

  // 批量补原图：日志里当时没存原图的旧卷子，借"阅卷记录"一份份点开，把答题图存进日志；缺提交分的顺便补上。
  // 从最近交的往前扫，每点开一份都按记录编号对日志，所以你在别处交了新卷子、编号往后挪了也不会存错。
  // 控制台运行 __zxGrader.backfillImages()，进度在面板上；中途点"暂停"就停下，再运行一次会接着补
  async function backfillImages() {
    const d = page.doc();
    if (!d) { ui.alert('没找到阅卷区'); return null; }
    if (busy) { ui.alert(`正在${busy.what}，等它做完再补`); return null; }
    const P = e => parseInt(String(e.progress || ''), 10);
    const left = new Set(logs.filter(e => e.imageId && P(e) >= 0 && (!(e.imageFiles && e.imageFiles.length) || e.finalScore == null)));
    const job = { what: '补原图', stop: false, total: left.size, done: 0, scanned: 0, missed: [], finished: false, returned: false };
    state.backfill = job;
    if (!left.size) { job.finished = true; ui.alert('日志里的卷子都有原图了'); return job; }
    if (state.running) pause('');
    busy = job;
    ui.setBusy('补原图中…');
    const report = () => ui.alert(`正在补原图：已补 ${job.done} / ${job.total} 份（已点开 ${job.scanned} 份）。要停下就点“暂停”`);
    const handle = async (shown, listScore) => {
      const e = [...left].find(x => entryMatches(x, shown));
      if (e && await backfillEntry(e, shown, d, listScore)) { left.delete(e); job.done++; }
    };
    try {
      let list = await openRecords(d);
      if (!list) throw new Error('打不开页面上的“阅卷记录”');
      const size = list.pageInfo.pageSize || 10;
      report();
      // 第一遍：从进度最大的那份往前，一条条点开
      let k = Math.max(1, list.pageInfo.totalCount - Math.max(...[...left].map(P)) - 3);
      while (left.size && !job.stop) {
        const total = list.pageInfo.totalCount; // 你在别处交了卷子，总数会变，每翻一页都会更新
        if (k > Math.min(total, total - Math.min(...[...left].map(P)) + 3)) break;
        const pageNo = Math.ceil(k / size);
        if (!await gotoPage(list, pageNo)) {
          list = await openRecords(d);
          if (!list || !await gotoPage(list, pageNo)) throw new Error(`阅卷记录翻不到第 ${pageNo} 页`);
        }
        const item = list.pageList[k - (pageNo - 1) * size - 1];
        const shown = (await openItem(d, list, k)) || shownPaper(d); // 点的正好是页面上现在这份时页面不会变
        if (shown) await handle(shown, item ? itemScore(item) : null);
        job.scanned++;
        k++;
        report();
        await sleep(300);
      }
      // 第二遍：第一遍漏掉的（比如那一下网络慢），按进度单独找
      for (const e of [...left]) {
        if (job.stop) break;
        const shown = await locate(d, e);
        if (shown && await backfillEntry(e, shown, d, null)) { left.delete(e); job.done++; report(); }
      }
      // 补完回到正常阅卷（新卷子）
      if (!job.stop && clickText(d, '继续阅卷')) { job.returned = true; await sleep(1500); }
    } catch (e) {
      job.error = e.message;
    } finally {
      job.missed = [...left].map(e => e.progress);
      job.finished = true;
      busy = null;
      ui.setBusy('');
      ui.renderLog();
      const head = job.stop ? `补原图已停下：补了 ${job.done} 份，还有 ${left.size} 份没补。`
        : job.error ? `补原图出错停下了（${job.error}）：补了 ${job.done} 份，还有 ${left.size} 份没补。`
        : `补原图完成：补了 ${job.done} 份` + (left.size ? `，有 ${left.size} 份在阅卷记录里没找到（进度 ${job.missed.join('、')}）` : '') + '。';
      ui.alert(head + (job.returned ? '页面已回到新卷子，点“开始”接着 AI 阅卷' : '页面现在是回评状态，点页面上方的“继续阅卷”回到新卷子，再点“开始”接着 AI 阅卷'));
    }
    return job;
  }

  // 审阅页（另一个标签页）上点"进度"时，经本地转发程序把要跳的那份传过来
  // （用 sleep 轮询不用 setInterval：在审阅页上点的时候阅卷页面在后台，setInterval 会被拖到一分钟一次）
  let cmdOn = true;
  cleanup.push(() => { cmdOn = false; });
  (async () => {
    while (cmdOn) {
      await sleep(1500);
      if (!cmdOn) break;
      try {
        const r = await fetch(CONFIG.PROXY + '/cmd', { cache: 'no-store' });
        const c = r.ok ? await r.json() : null;
        if (!cmdOn || !c || !c.jump || !c.jump.id) continue;
        const local = logs.find(x => x.id === c.jump.id);
        jumpTo(local ? { ...c.jump, ...local } : c.jump);
      } catch (e) { /* 转发程序没开 */ }
    }
  })();

  function destroy() {
    pause();
    while (cleanup.length) { try { cleanup.pop()(); } catch (e) { /* ignore */ } }
    delete window.__zxGrader;
  }

  ui.renderLog();
  window.__zxGrader = { destroy, start, pause, state, CONFIG, logs: () => logs, recognizeOnce, jumpTo, backfillImages };
  console.log('[智学网AI阅卷] 已加载。页面左下角是控制面板；卸载请运行 __zxGrader.destroy()');
})();
