/*
 * 只有实验（q.ai2k12.com）AI 阅卷助手 —— 数学填空题（每空只分对错）
 *
 * 用法：
 *   1. 打开「AI阅卷助手」点启动（或双击 start_ai2k12_proxy.bat），改卷期间窗口别关。
 *   2. 装了浏览器扩展的话，打开阅卷页面，面板会自动出现；不用扩展、手动加载的话：
 *      阅卷区是嵌在页面里的一个小窗口（iframe）。按 F12 → 控制台，左上角的下拉框先选 qm.ai2k12.com，再粘贴这一行回车：
 *        (d=>{const s=d.createElement('script');s.src='http://127.0.0.1:8769/grader.js?'+Date.now();d.body.appendChild(s)})(document)
 *      （手动加载要浏览器允许这个网站访问本机程序；用扩展就没有这个问题）
 *   3. 进入一道题的阅卷页面，把右上角的“N份/页”切换成“1份/页”，打开“自动下一个”，
 *      页面左下角的“只有实验 AI 阅卷”面板里选好模式，点“开始”；随时可以点“暂停”。
 *
 * 换题时只需要改下面 CONFIG.BLOCKS 里的标准答案。
 */
(() => {
  'use strict';

  // ============================ 配置 ============================
  // 数学公式用 MathML 显示在面板上
  const frac = (a, b) => `<mfrac><mrow>${a}</mrow><mrow>${b}</mrow></mfrac>`;

  const CONFIG = {
    PROXY: 'http://127.0.0.1:8769',
    // 判分流程（读和判分分开：AI 只负责照抄学生写的内容，看不到标准答案；对错由脚本按下面 BLOCKS 里的固定答案判）：
    //   只用一个 AI（DeepSeek）读：它抄的每道题脚本都判得出来，就按这个分数填分（全自动时直接提交）；
    //   有写法特殊、看不清、脚本判不了的，停在这份等你审核，你提交后自动接着改下一份；AI 出错（重试几次还不行）就暂停。
    //   id 要和转发程序 ai2k12_proxy.py 里 MODELS 的名字一样；params 是发给它的额外参数
    //   （DeepSeek 会先"思考"再输出，涂改多的图思考很长：3000 不够用，思考完答案就被截掉了，返回空内容）
    MODEL: { id: 'deepseek-v4.1-flash', label: 'DeepSeek', params: { temperature: 0, max_tokens: 8000 } },
    BEEP_ON_REVIEW: true,         // 需要你审核时响一声
    // 各题的标准答案（脚本按它判对错，不发给模型）。键名是页面上这道题的名字："大题序号-题号"，比如第三大题的第 12 题是 "三-12"
    // （页面把第 12～14 题三道填空当成一道题来改，满分 15 分，每空 5 分）。每个空只分对错：对了给 points 分，错了 0 分；这份的分数是各空相加。
    //   kind: 'set'      有几个值要都写出来：values 是每个值认可的写法（第一个是标准写法）。值都对、一个不多一个不少、顺序随便才算对；
    //                    写法不在里面、但算出来的值一样的（比如没化简的 -2/4），交给你判
    //   kind: 'interval' 区间题，ends 是左右端点（按第一个写法算值）。写成区间或集合（[…]、x∈[…]、{x|…≤x≤…}）、
    //                    两端都闭、端点的值一样才算对；光写不等式 -21≤x≤39 算错
    //   kind: 'number'   数值题，forms 是认可的写法；写法不在里面、但算出来的值一样的（比如没化简的 √8+1），交给你判
    //   hint：只给模型看的抄写提示（不含答案）；show：面板上显示的标准答案
    // 解答题（rubric: true，比如 "四-18"）：blanks 里是一个个采分点，每个采分点要么拿满 points 分要么 0 分。kind: 'ai' 的由 AI 对着 criterion 判，
    // 其余 kind（'number' 等）的 AI 只抄学生写的最终结果、由脚本判。problem / solution 是交给 AI 看的题目和参考解答，timeoutMs 是这道题单次调用的超时。
    BLOCKS: {
      '三-12': {
        label: '12~14',
        points: 5,
        blanks: [
          {
            no: '12', kind: 'set', values: [['-1'], ['-1/2', '-0.5', '-.5']],
            hint: '这一题的答案本来就是两个值，学生一般写成“-1 或 -1/2”这样，两个值都要抄上，中间用“或”隔开；这种情况不算“分不出哪个是最后的答案”，unclear 保持 false',
            show: `<math><mrow><mo>−</mo><mn>1</mn><mtext> 或 </mtext><mo>−</mo>${frac('<mn>1</mn>', '<mn>2</mn>')}</mrow></math>`,
          },
          {
            no: '13', kind: 'interval', ends: [['-21'], ['39']],
            hint: '这一题的答案是一个区间，左右两边的括号是方括号还是圆括号要看仔细，照原样抄',
            show: '<math><mrow><mo>[</mo><mo>−</mo><mn>21</mn><mo>,</mo><mn>39</mn><mo>]</mo></mrow></math>',
          },
          {
            no: '14', kind: 'number', forms: ['2√2+1', '1+2√2'],
            hint: '这一题的答案是一个带根号的式子，根号、加号看仔细，照原样抄',
            show: '<math><mrow><mn>2</mn><msqrt><mn>2</mn></msqrt><mo>+</mo><mn>1</mn></mrow></math>',
          },
        ],
      },
      '四-18': {
        label: '18',
        rubric: true,      // 解答题：按采分点给分。kind 为 'ai' 的采分点由 AI 逐点判（ok），其余的（'number' 等）AI 只抄学生写的最终结果、由脚本判；这份的分数是做到了的采分点相加
        timeoutMs: 150000, // 解答题要读得多、想得多，单次调用的超时放宽
        // 老师的给分习惯：从老师已经改过的 94 份卷子（0/3/4/5/6/8/9/12/17 分）里归纳的，会写进给 AI 的提示词
        habits: [
          '1. 三问分值：(1) 6 分，(2) 6 分，(3) 5 分，合计 17 分。几份卷子的分数大多是 0、6、12、17：0 = 一点实质内容都没做对；6 = 只有第 (1) 问对；12 = (1)(2) 都对、(3) 不对；17 = 全对。',
          '2. 按“对没对”给分，不是按“写没写”给分：只建了坐标系、写了几个点或公式，但关键的坐标/向量/结果没写对或没求出来（比如棱台的高没求出来，坐标里一直带着未知数 h），一分不给。',
          '3. 第 (1) 问：几何法（中位线、平行四边形、面面平行）和向量法（建系、法向量）都认。推理必须没有逻辑错误才给分，比如：由“EF∥平面 DD1B1B”直接得出“EF∥BD1”、说“DD1∥C1E”这类不成立的关系、法向量求错——都算推理错，不给核心推理的分。',
          '4. 第 (2) 问：点到平面的距离，几何法（作垂线、等体积）也认；最后的结果必须是 2√2。向量或法向量写错了，后面代入公式算出来的距离也就不对，这一步不给分。',
          '5. 第 (3) 问：只要方程里哪一步写错（比如分母里把 (x-1)² 写成 (x+1)²），后面解出的结论就是错的，整问不给分；最后的结论必须是“存在，BM=1”。',
          '6. 前面算错、后面用了错误结果：后面的步骤不给分（老师不因为“方法对”给方法分）。',
        ].join('\n'),
        params: { thinking: { type: 'disabled' }, max_tokens: 4000 }, // 这道题单独的模型参数：关掉“思考”（开着思考要 50~170 秒，还常常思考到用完 8000 个 token 都没来得及写答案；关掉后 11 秒左右出结果）
        // 题目和参考解答是整理给 AI 看的。分值是照你已经改过的 94 份卷子里的给分归纳的：(1) 6 分、(2) 6 分、(3) 5 分
        problem: '第 18 题是立体几何解答题（正四棱台 ABCD-A1B1C1D1，AB=4，A1B1=2，O、O1 分别是下、上底面的中心，O1O⊥平面 ABCD，侧棱所在直线与 O1O 所成的角为 45°，E、F 分别是 DC、BC 的中点）。三问：(1) 证明 BD1∥平面 C1EF（6 分）；(2) 求点 A1 到平面 C1EF 的距离（6 分）；(3) 边 BC 上是否存在点 M，使直线 A1M 与平面 C1EF 所成角的正弦值为 3√22/22？若存在，求 BM；若不存在，说明理由（5 分）。',
        solution: `建系：因为 O1O⊥平面 ABCD，以 O 为原点，DA、OF、OO1 的方向分别为 x、y、z 轴正方向建立空间直角坐标系。因为侧棱所在直线与 O1O 所成的角为 45°，所以 B(2,2,0)，D1(-1,-1,√2)，C1(-1,1,√2)，F(0,2,0)，E(-2,0,0)，A1(1,-1,√2)。
(1) 向量法：BD1=(-3,-3,√2)，C1E=(-1,-1,-√2)（写成 EC1=(1,1,√2) 也一样），EF=(2,2,0)。设平面 C1EF 的一个法向量 n=(x,y,z)，则 n·EF=x+y=0，n·C1E=-x-y-√2z=0，令 x=1，得 n=(1,-1,0)。因为 n·BD1=-3+3+0=0，所以 n⊥BD1；又因为 BD1 不在平面 C1EF 内，所以 BD1∥平面 C1EF。
(1) 几何法（同样得分）：连接 D1C 交 EC1 于 G。因为 D1C1∥EC 且 D1C1=EC=2，所以四边形 D1C1CE 是平行四边形，G 是 D1C 的中点；又 F 是 BC 的中点，所以 GF∥BD1（GF 是三角形 CBD1 的中位线）；GF 在平面 C1EF 内，BD1 不在平面 C1EF 内，所以 BD1∥平面 C1EF。也可以证平面 BB1D1D ∥ 平面 C1EF（B1B∥C1F，EF∥BD）。
(2) A1E=(-3,1,-√2)，所以点 A1 到平面 C1EF 的距离 d=|A1E·n|/|n|=|-4|/√2=2√2。
(3) 存在，此时 BM=1。理由：假设边 BC 上存在点 M(x,2,0)，x∈[-2,2]，则 A1M=(x-1,3,-√2)。设直线 A1M 与平面 C1EF 所成的角为 θ，则 sinθ=|cos<A1M,n>|=|x-4|/(√2·√(x²-2x+12))=3√22/22，化简得 x²-35x+34=0，解得 x=1 或 x=34（舍去）。所以存在点 M 满足题意，此时 BM=1。`,
        blanks: [
          { no: '1.1', kind: 'ai', points: 2, title: '(1) 证明的准备',
            criterion: '第 (1) 问的准备工作做对了。几何法：作出了正确的辅助线，并且找到了关键的平行/中点关系（比如连 D1C 交 EC1 于 G 并说明 G 是中点、EF∥BD、B1C1∥BF 等），说理正确。向量法：建立了合理的空间直角坐标系（自选的也行，自洽即可），并正确写出需要的点或向量的坐标（参考：B(2,2,0)、D1(-1,-1,√2)、C1(-1,1,√2)、E(-2,0,0)、F(0,2,0)，BD1=(-3,-3,√2)）。关键关系没找到、坐标写错，算没做到。' },
          { no: '1.2', kind: 'ai', points: 3, title: '(1) 核心推理正确',
            criterion: '第 (1) 问的核心推理正确、没有逻辑错误。几何法：由中位线、平行四边形、面面平行等，正确推出 BD1 平行于平面 C1EF 内的一条直线（或者平面 BB1D1D∥平面 C1EF）。向量法：有列方程组求法向量的过程，法向量正确（参考 n=(1,-1,0)，和它平行的都行），并且算出 n·BD1=0。推理里有逻辑错误（比如由“EF∥平面 DD1B1B”就推出“EF∥BD1”）、或者法向量求错，算没做到。' },
          { no: '1.3', kind: 'ai', points: 1, title: '(1) 结论完整',
            criterion: '写出结论 BD1∥平面 C1EF，并且把证线面平行必须的条件交代全了（BD1 不在平面 C1EF 内，加上和平面内一条直线平行，或者 n⊥BD1）。缺“BD1 不在平面内”这类条件，或者结论是建立在错误推理上的，算没做到。' },
          { no: '2.1', kind: 'ai', points: 1, title: '(2) 建系并写出点坐标',
            criterion: '第 (2) 问用向量/坐标法：建立了合理的空间直角坐标系（第 (1) 问已经建好的可以沿用），并且正确写出这一问要用的点坐标，至少有 A1 和平面 C1EF 内的点（参考：A1(1,-1,√2)、C1(-1,1,√2)、E(-2,0,0)、F(0,2,0)；学生用别的坐标系，就是那个坐标系里的正确坐标）。只建了系、没写出这些点，或者坐标有错，算没做到。' },
          { no: '2.2', kind: 'ai', points: 1, title: '(2) 平面 C1EF 的法向量',
            criterion: '求出平面 C1EF 的一个法向量：有列方程组的过程，结果正确（参考 n=(1,-1,0)，和它平行的都行；自己的坐标系里正确的就行）。法向量求错了，或者没有求解过程，算没做到。' },
          { no: '2.3', kind: 'ai', points: 2, title: '(2) 距离公式列式、代入',
            criterion: '用点到平面的距离公式 d=|向量·n|/|n| 列式，并且代入的向量、法向量和数值都是正确的（参考：d=|A1E·n|/|n|=|-4|/√2；用 A1F、A1C1 等也行，方向相反也行）。公式写对了但代进去的向量或法向量是错的，算没做到。' },
          { no: '2.4', kind: 'number', points: 2, title: '(2) 距离的结果', forms: ['2√2', '4/√2', '4√2/2', '√8'],
            hint: '这一问的答案是一个距离，只抄学生最后写出的那个值，比如 2√2' },
          { no: '3.1', kind: 'ai', points: 2, title: '(3) 设 M、列出线面角的方程',
            criterion: '设出边 BC 上的点 M（参考 M(x,2,0)，x∈[-2,2]；设 BM=λBC 之类也行），写出正确的 A1M 坐标，并列出 sinθ=|cos<A1M,n>| 的方程（参考：|x-4|/(√2·√(x²-2x+12))=3√22/22，等价形式都行）。A1M 或方程里有错，算没做到。' },
          { no: '3.2', kind: 'ai', points: 2, title: '(3) 解方程并取舍',
            criterion: '把方程正确化简并解出 x=1（参考 x²-35x+34=0），舍去 x=34（或者说明 x 要在 [-2,2] 内）。方程是错的、解错了、没有取舍，算没做到。' },
          { no: '3.3', kind: 'number', points: 1, title: '(3) 结论：BM 的长', forms: ['1'],
            hint: '这一问问的是存不存在、BM 多长：学生的结论是存在，就只写 BM 的值（比如 1）；结论是不存在，就写“不存在”' },
        ],
      },
    },
    AUTO_SUBMIT_DELAY_MS: 1500,   // 全自动：填好分后停多久再提交，方便你看一眼
    NEXT_PAPER_TIMEOUT_MS: 20000, // 全自动：提交后最多等多久切到下一份
    REQUEST_TIMEOUT_MS: 75000,    // 单次调用模型的超时。中转站平时 4～35 秒，慢的 50 多秒，偶尔会卡住不返回：卡住了别干等，超时就重发（重发常常落到快的通道上）
    AI_ERROR_RETRY: { rounds: 2, waitSec: 15 }, // 全自动时 AI 出了小毛病（超时、断线、中转站 5xx）：隔 15 秒、30 秒自动再试一轮，别一出错就停下来等你
  };

  // 让模型只照抄学生写的内容：不给它标准答案，免得它把看不清的地方往答案上"脑补"（比如给 1/2 补上负号）。
  // 对错由脚本按 BLOCKS 里的答案判（judgeBlank）。
  // 提示词里的引号一律用中文引号“”：模型会照着用，英文双引号会把它输出的 JSON 弄坏
  function buildReadPrompt(blockName, block) {
    const nos = block.blanks.map(b => b.no).join('、');
    const example = JSON.stringify({ blanks: block.blanks.map(b => ({ no: b.no, read: '照抄的内容', crossed: '', unclear: false })) });
    const hints = block.blanks.filter(b => b.hint).map(b => `- 第 ${b.no} 题：${b.hint}`).join('\n');
    return `你负责把学生答题卡上的手写答案录入电脑。图片是一名学生第 ${nos} 题这几道数学填空题的答案：每个题号（${nos}）后面横线上写的是这道题的答案。你只需要把学生写的内容一字不差地抄下来，不用判断对错，也不要自己解题。

【抄写要求】
1. 照原样抄，不要改正、化简、补全或换算：学生写 3/5 就抄 3/5，不要自己加负号或根号；写的是角度（比如 60°）就抄角度，不要换成弧度；区间的方括号、圆括号照原样抄。负号、根号、分子分母、括号开闭这些小地方要看仔细。
2. 用普通文字写数学符号，不要用 LaTeX：分数写成 a/b，分子或分母不止一个字符时加括号，比如 (3√5)/5、1/(2π)；分数后面还跟着别的，比如 ¾π，写成 (3/4)π；根号写成 √，根号下不止一个字符时加括号，比如 √(10)；圆周率写 π，负号写 -，角度写 °，并集写 ∪，小于等于写 ≤。
3. 被划掉、涂黑的内容不要抄进 read，写在 crossed 里；read 只写学生最后保留的答案。
4. 答案有一部分写到了横线上方或下方（比如分母写在横线下面），也是这道题的答案，要一起抄上。
5. 看不清的字符用 ? 代替，并把这道题的 unclear 设为 true。同一题写了两个答案、分不出哪个是最后的答案，就都抄上，中间用“或”隔开，unclear 设为 true。没写就填空字符串。
6. 题号、“三、填空题……”这类印刷文字不是学生写的；图上红色的勾、叉、分数是阅卷痕迹，都不要抄。
7. JSON 字符串里需要引号时用中文引号“”，不要用英文双引号。
${hints ? `
【各题的提示】
${hints}
` : ''}
【输出格式】只输出一个 JSON 对象，不要输出任何其他文字：
${example}`;
  }

  // 解答题（rubric 的题）：把参考解答和采分点交给 AI，让它逐点判"做到了没有"并写依据；总分由脚本按采分点加起来（scoreOf）。
  // kind 不是 'ai' 的采分点（最终结果之类）：AI 只抄学生写的结果，对错由脚本判（judgeBlank），免得 AI 看着参考答案手软
  function buildRubricPrompt(blockName, block) {
    const full = block.blanks.reduce((s, b) => s + (b.points || 0), 0);
    const items = block.blanks.map(b => (b.kind === 'ai'
      ? `${b.no}（${b.points} 分）${b.title}：${b.criterion}`
      : `${b.no}（${b.points} 分）${b.title}【程序判：你不判断对错，只把学生写的最终结果抄到 read 里${b.hint ? '。' + b.hint : ''}】`)).join('\n');
    const example = JSON.stringify({ transcript: '学生解答的转写', blanks: block.blanks.map(b => (b.kind === 'ai'
      ? { no: b.no, ok: true, read: '依据', unclear: false }
      : { no: b.no, read: '学生写的最终结果', crossed: '', unclear: false })) });
    return `你是高中数学阅卷老师，正在批改一份解答题。图片是一名学生第 ${block.label || blockName} 题（满分 ${full} 分）的手写解答，可能有几张图，按顺序看。

你的工作分两步：
第一步，先把学生每一问写了什么，按顺序转写出来（transcript）：公式、坐标、向量、结果都照学生写的原样抄，不要改正、不要补全；没写的问就写“没写”；划掉的不抄。
第二步，对照下面的参考解答和评分标准，逐个采分点判断这份解答有没有做到，判断要以第一步转写出来的内容为准。你不用给总分：每个采分点要么做到（ok 为 true）、要么没做到（ok 为 false），不给半分；总分由程序按采分点加起来。

【题目】
${block.problem}

【参考解答】（只是参考；学生用别的正确方法也可以）
${block.solution}

【评分标准】共 ${block.blanks.length} 个采分点，满分 ${full} 分：
${items}

${block.habits ? '【老师的给分习惯（从老师已经改过的卷子里归纳的，请照这个尺度判）】\n' + block.habits + '\n\n' : ''}【判分原则】
1. 只看学生写出来的内容，不要替学生补充、不要替学生纠错；被划掉、涂黑的内容不算。
2. 学生的方法和参考解答不同（比如换了坐标系、用几何法证明）：只要方法正确、做到了这个采分点要求的内容，就算做到。
3. 采分点要求的步骤学生没写（只写了结论、跳过了关键步骤），就算没做到；字迹潦草但能认出来的，不算没做到。
4. 老师不因为“方法对”给分：采分点要求结果正确的，这一步的结果就必须真的正确。前面算错了、后面用了前面的错误结果，这一步也算没做到（比如向量坐标写错了，后面代进公式算出来的距离就不对）。
5. 没写这一问、或者只写了一两行和这个采分点无关的话，就是没做到（ok 为 false，read 写“没写”）。
6. 看不清、实在拿不准的采分点：不要猜，unclear 写 true（ok 仍写你倾向的判断）。能判断的不要写 unclear。
7. 图上红色的勾、叉、分数是阅卷痕迹，不是学生写的，不要当依据。

【输出格式】只输出一个 JSON 对象，不要输出任何其他文字。先写 transcript（第一步的转写，按“第(1)问：……第(2)问：……第(3)问：……”分段，总共 600 字以内），再写 blanks，每个采分点一项（编号照抄上面的）；字符串里需要引号时用中文引号“”，不要用英文双引号：
${example}
- 需要你判断的采分点：ok 写 true 或 false；read 写依据——引用转写里和这个采分点有关的具体内容（坐标、向量、结果、关键语句），并说明和参考解答一致还是不一致，40 字以内；转写里没有的内容不能当依据。
- 标了“程序判”的采分点：不要写 ok；read 只写学生最后保留的那个最终结果（没写就是空字符串），用普通文字写数学符号：分数写成 a/b，根号写 √，比如 2√2。`;
  }

  // ==============================================================

  // 这个面板脚本的版本号：转发程序把脚本交给网页时，会把下面的占位符换成脚本内容的指纹；/ping 里带着它现在提供的版本号。
  // 软件更新了、网页没刷新，页面上留着的就是旧面板：两边的版本对不上，面板就提醒你刷新网页（panelStale，见 checkVersion）
  const PANEL_VER = '__GRADER_VER__';
  let panelStale = false;

  // 重复加载时先卸载旧的
  if (window.__a2Grader) { try { window.__a2Grader.destroy(); } catch (e) { console.warn(e); } }

  const LOG_KEY = 'a2Grader.log.v1';
  const UI_KEY = 'a2Grader.ui.v1';
  const cleanup = [];
  let shownBlock = null; // 当前页面上的题（比如 "三-12"）：面板上的标准答案、日志表、审阅页都按它显示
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

  // ---------------- 和本地转发程序通话 ----------------
  // 阅卷区是嵌在 q.ai2k12.com 里的 iframe，浏览器不让这样的 iframe 直接访问本机上的程序，
  // 所以装了浏览器扩展时，请求改由扩展转交（网页 → 扩展 → 本机转发程序，window.__yjBridge 就是扩展装进来的标记）；
  // 没装扩展（比如在控制台里手动加载）就直接 fetch
  const bridge = window.__yjBridge || null;
  let bridgeSeq = 0;
  function proxyFetch(path, init = {}) {
    if (!bridge) return fetch(CONFIG.PROXY + path, init);
    return new Promise((resolve, reject) => {
      const id = 'b' + (++bridgeSeq) + '-' + Math.random().toString(36).slice(2, 8);
      const signal = init.signal;
      const finish = fn => {
        window.removeEventListener('message', onMsg);
        if (signal) signal.removeEventListener('abort', onAbort);
        fn();
      };
      const onMsg = ev => {
        const m = ev.data;
        if (ev.source !== window || !m || m.yj !== 'fetch-result' || m.id !== id) return;
        if (m.error) finish(() => reject(new TypeError(m.error)));
        else finish(() => resolve({ ok: m.status >= 200 && m.status < 300, status: m.status, text: async () => m.body, json: async () => JSON.parse(m.body) }));
      };
      const onAbort = () => { window.postMessage({ yj: 'fetch-cancel', id }, '*'); finish(() => reject(new DOMException('aborted', 'AbortError'))); };
      if (signal) {
        if (signal.aborted) { reject(new DOMException('aborted', 'AbortError')); return; }
        signal.addEventListener('abort', onAbort);
      }
      window.addEventListener('message', onMsg);
      window.postMessage({ yj: 'fetch', id, path, method: init.method || 'GET', headers: init.headers || {}, body: init.body === undefined ? null : String(init.body) }, '*');
    });
  }

  // ---------------- 页面元素 ----------------
  // 阅卷页面是 Vue2 + Element UI。一份一份改的"1份/页"模式下，页面里有一个叫 SingleProofreading 的组件：
  //   studentAnswer     当前这份：id、userAnwerImages（答题图地址）、checkStatus（0=还没改，1=改过了）、
  //                     sampleFlag / abnormalStatus（样卷、异常卷）……（里面还有学生的姓名、学号，脚本不读、不记、不发给 AI）
  //   score             打分框里的分数（打分框是 v-model 绑着它的；onSubmit 提交的就是它）
  //   maxScore          这道题的满分；questionData.typeNo + questionIndex 是题号（"三"+"12"）
  //   loading / submitting 正在加载 / 正在提交；currentPage / totalPage 第几份 / 一共几份；autoNext "自动下一个"开关
  // 点分数标签（打分板）会立刻提交，所以脚本不点标签，只往 score 里写分，提交由"确认并下一个"按钮做
  let spCache = null;
  const page = {
    single() { // 当前的 SingleProofreading 组件；不在"1份/页"模式时是 null
      if (spCache && !spCache._isDestroyed && spCache.$el && document.contains(spCache.$el)) return spCache;
      const app = document.querySelector('#app');
      let hit = null;
      const walk = (vm, depth) => {
        if (!vm || hit || depth > 30) return;
        if ((vm.$options.name || '') === 'SingleProofreading') { hit = vm; return; }
        (vm.$children || []).forEach(c => walk(c, depth + 1));
      };
      walk(app && app.__vue__, 0);
      spCache = hit;
      return hit;
    },
    blockName(sp) {
      const q = sp.questionData || {};
      const raw = q.questionIndex ? `${q.typeNo ? q.typeNo + '-' : ''}${q.questionIndex}` : '';
      if (!raw || CONFIG.BLOCKS[raw]) return raw;
      // 页面上的大题序号和配置里写的不一样（比如配置写的是 "四-18"，页面叫 "五-18"）：题号在配置里只有一道题时，按题号认；满分对不上时 checkBlock 会拦下
      const hit = Object.keys(CONFIG.BLOCKS).filter(k => k.split('-').pop() === String(q.questionIndex));
      return hit.length === 1 ? hit[0] : raw;
    },
    maxScore: sp => Number(sp.maxScore),
    score(sp) {
      const v = sp.score;
      return v === undefined || v === null || v === '' ? '' : String(v);
    },
    progress: sp => `${sp.currentPage}/${sp.totalPage}`,
    autoNextOn: sp => !!sp.autoNext,
    submitBtn: sp => sp.$el.querySelector('.submit-btn'),
    scoreInput: sp => sp.$el.querySelector('.score-input-wrap input'),
    // 翻页控件上的"下一页"（全自动时遇到已经改过的卷子，用它跳过）
    nextPageBtn: () => [...document.querySelectorAll('.page-control span')].find(e => e.childElementCount === 0 && e.textContent.trim() === '下一页'),
    // 页面上的提示条和弹窗文字（提交后没切到下一份时，用来告诉你页面说了什么）
    toasts: () => [...document.querySelectorAll('.el-message, .el-message-box__message, .el-notification__content')]
      .filter(visible).map(n => n.textContent.trim()).filter(Boolean),
  };
  const isUngraded = sa => sa.checkStatus === 0 || sa.checkStatus === null || sa.checkStatus === undefined;

  // 当前显示的是哪份卷子
  //   id：这份的编号 + 题，用来记日志、记提交分
  //   key：id + 答题图地址，用来判断画面换没换（页面数据换了但还在加载时返回 loading）
  function paperOf(sp) {
    const sa = sp.studentAnswer;
    if (!sa || !sa.id) return null;
    const urls = String(sa.userAnwerImages || '').split(/[,;\s]+/).filter(u => /^https?:\/\//.test(u));
    if (!urls.length) return null;
    if (sp.loading || sp.submitting || (sp.studentAnswerList || []).length !== 1) return { loading: true };
    const id = `${sa.id}|${page.blockName(sp)}`;
    return { id, key: `${id}|${urls.join('|')}`, urls, imageId: String(sa.id) };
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
  // 一个值写得对不对：值一样，并且写法在认可的写法里（或者是普通小数）才算对；值一样但写法不一样交给人
  function sameForm(forms, t) {
    return forms.map(plain).includes(plain(t)) || /^-?\d*\.?\d+$/.test(t);
  }
  // 判一个答案（已经整理过、只有一个答案）：{ correct: true | false | null, note }
  function judgeOne(k, t) {
    if (/[?？□]/.test(t)) return { correct: null, note: '有看不清的字' };
    if (k.kind === 'interval') {
      t = t.replace(new RegExp(`^[${VAR}]∈`, 'i'), ''); // x∈[…]
      const lo = evalMath(k.ends[0][0]), hi = evalMath(k.ends[1][0]);
      const p = parseInterval(t);
      if (!p || p.a === null || p.b === null) return { correct: false, note: '不是区间写法' };
      if (!same(p.a, lo) || !same(p.b, hi)) return { correct: false, note: '端点不对' };
      if (!p.ca || !p.cb) return { correct: false, note: '区间开闭不对' };
      if (p.ineq) return { correct: false, note: '只写了不等式，没写成区间或集合' }; // 光写 -21≤x≤39 不给分
      return { correct: true, note: p.set ? '集合写法' : '' };
    }
    // 数值题
    t = t.replace(new RegExp(`^[${VAR}]{1,3}=`, 'i'), ''); // k=-1/2
    const target = evalMath(k.forms[0]);
    const v = evalMath(t);
    if (v === null) return { correct: false, note: '写法认不出，按错算' };
    if (!same(v, target)) return { correct: false, note: '' };
    if (sameForm(k.forms, t)) return { correct: true, note: '' };
    return { correct: null, note: '值对，但写法和标准答案不一样（比如没化简），需要你判' };
  }
  // 要写出几个值的题：每个值都写了、没有多写不对的、顺序不管
  function judgeSet(k, t) {
    if (/^\{[^|]*\}$/.test(t)) t = t.slice(1, -1); // {-1,-1/2}
    const parts = splitTop(t, [',', ';', '和', '或', '及', '、'])
      .flatMap(x => x.split(new RegExp(`(?=[${VAR}]{1,3}=)`, 'i'))) // "k=-1k=-1/2"（中间的"或"被模型抄丢了）也按 k= 拆开
      .map(x => x.replace(new RegExp(`^[${VAR}]{1,3}=`, 'i'), '')).filter(Boolean);
    if (!parts.length) return { correct: false, note: '没写' };
    if (parts.some(x => /[?？□]/.test(x))) return { correct: null, note: '有看不清的字' };
    const want = k.values.map(forms => ({ forms, target: evalMath(forms[0]) }));
    const got = new Set();
    let unsure = '';
    for (const x of parts) {
      const v = evalMath(x);
      if (v === null) return { correct: false, note: `“${x}”写法认不出，按错算` };
      const i = want.findIndex(w => same(v, w.target));
      if (i < 0) return { correct: false, note: `“${x}”不是答案里的值` };
      if (!sameForm(want[i].forms, x) && !unsure) unsure = `“${x}”值对，但写法和标准答案不一样（比如没化简），需要你判`;
      got.add(i);
    }
    if (got.size < want.length) return { correct: false, note: `少写了 ${want.filter((w, i) => !got.has(i)).map(w => w.forms[0]).join('、')}` };
    return unsure ? { correct: null, note: unsure } : { correct: true, note: '' };
  }
  // 这份的分数：各空对了就加上它的分值（空没写 points 就用题的 points）
  const pointsOf = (block, no) => { const k = block.blanks.find(x => x.no === no); return (k && k.points) || block.points || 0; };
  const fullOf = block => block.blanks.reduce((s, b) => s + (b.points || block.points || 0), 0);
  const scoreOf = (block, final) => (final ? final.reduce((s, b) => s + (b.correct ? pointsOf(block, b.no) : 0), 0) : null);
  // 判一道题：read 是模型抄的原文。同一题写了多个答案（要写几个值的题除外）：都不对就算错，有对的交给人判
  function judgeBlank(k, read) {
    const t = normMath(read);
    if (!t) return { correct: false, note: '没写' };
    if (k.kind === 'set') return judgeSet(k, t);
    const parts = splitTop(t, [',', ';', '和', '或', '及', '→']).filter(x => /[\dπ√°?□]/.test(x)); // 只有文字的部分（说明）不算答案
    if (parts.length > 1) {
      const rs = parts.map(x => judgeOne(k, x));
      if (rs.every(r => r.correct === false)) return { correct: false, note: '写了多个答案，都不对' };
      return { correct: null, note: '写了多个答案，其中有的可能是对的，需要你判' };
    }
    return judgeOne(k, parts[0] || t);
  }


  // ---------------- 模型返回的整理 ----------------
  // 模型没按要求的格式返回，用这个错误告诉 callModel："格式不对，把错在哪告诉它再重来"（和网络出错区分开）
  class FormatError extends Error {}

  // true / false / 看不出（undefined）：模型写 ok 的各种写法
  function yesNo(v) {
    if (v === true || v === 1) return true;
    if (v === false || v === 0) return false;
    const s = String(v ?? '').trim().toLowerCase();
    if (['true', 'yes', 'y', '是', '对', '做到', '有'].includes(s)) return true;
    if (['false', 'no', 'n', '否', '错', '没做到', '没有'].includes(s)) return false;
    return undefined;
  }
  // 解答题里脚本判的最终结果：模型常常抄成一整句话（“……存在点M，BM=1”“距离为2√2”），取最后一个“=”或“为”后面的值再判
  function finalPart(s) {
    const t = String(s ?? '').trim();
    if (/不存在/.test(t)) return '不存在';
    const parts = t.split(/[=＝为：:]/).map(x => x.replace(/[。．.，,；;]+$/, '').trim()).filter(Boolean);
    return parts.length ? parts[parts.length - 1] : t;
  }
  // 解答题里让 AI 判的采分点：{ no, ok, read（依据）, unclear }。ok 缺了就当格式不对（让 callModel 带着错处重来）；unclear 为 true 交给人
  function parseJudged(k, b, raw) {
    if (!b) throw new FormatError(`模型没给出采分点 ${k.no} 的判断：` + raw.slice(0, 100));
    const read = String(Array.isArray(b.read) ? b.read.join('；') : (b.read ?? b.evidence ?? b.reason ?? '')).trim();
    const unclear = yesNo(b.unclear) === true;
    const ok = yesNo(b.ok !== undefined ? b.ok : b.correct !== undefined ? b.correct : typeof b.read === 'boolean' ? b.read : undefined);
    if (ok === undefined && !unclear) throw new FormatError(`模型没给出采分点 ${k.no} 的 ok（true 或 false）：` + raw.slice(0, 100));
    return { no: k.no, title: k.title, points: k.points, read, crossed: '', unclear, correct: unclear || ok === undefined ? null : ok, note: unclear ? '模型看不清或拿不准，请你看一眼' : '' };
  }

  // 要求的格式是 {"blanks":[{"no":"12","read":"…","crossed":"","unclear":false},…]}。模型有时不照做（2026-10-27 晚上起，中转站背后的模型换了，
  // 连续几十份都返回 {"12":"…","13":"…"}，把题号当字段名）。认得出的写法都收下来，整理成 { blanks: [...] }：
  //   {"blanks":[…]}（要求的）、{"blanks":{"12":…}}、{"12":"…","13":"…"}（题号当字段名）、{"12":{"read":"…"}}、[{"no":"12","read":"…"}]、
  //   光是字符串的数组（按顺序当各题的抄写）、套了一层 {"answers":[…]} / {"result":{…}} 等
  function coerceResult(o) {
    if (o === null || typeof o !== 'object') return o;
    if (Array.isArray(o)) return { blanks: o.map(x => (x && typeof x === 'object' && !Array.isArray(x) ? x : { read: x })) };
    if (Array.isArray(o.blanks)) return o;
    if (o.blanks && typeof o.blanks === 'object') return coerceResult(o.blanks);
    for (const k of ['answers', 'result', 'results', 'data', 'items', 'output']) {
      if (o[k] && typeof o[k] === 'object') return coerceResult(o[k]);
    }
    const blanks = [];
    for (const [k, v] of Object.entries(o)) {
      if (!/\d/.test(k)) continue; // 题号当字段名：键里得有数字
      blanks.push(v && typeof v === 'object' && !Array.isArray(v) ? { no: k, ...v } : { no: k, read: v });
    }
    return blanks.length ? { blanks } : o;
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
    const i1 = text.indexOf('{'), i2 = text.indexOf('[');
    const s = i1 < 0 ? i2 : (i2 < 0 ? i1 : Math.min(i1, i2)), e = Math.max(text.lastIndexOf('}'), text.lastIndexOf(']'));   // 对象或数组都收
    if (s < 0 || e <= s) throw new FormatError('模型没有按格式返回：' + text.slice(0, 100));
    const raw = text.slice(s, e + 1).replace(/(?<!\\)\\(?=[a-zA-Z]{2,})/g, '\\\\'); // 模型还是写了 LaTeX（\frac、\sqrt）时别让 JSON 解析出错
    let o;
    try { o = JSON.parse(raw); } catch (err) { o = looseParse(raw); }
    o = coerceResult(o); // 题号当字段名等写法也收下
    if (!o || !Array.isArray(o.blanks)) throw new FormatError('模型返回缺少 blanks：' + raw.slice(0, 100));
    const yes = v => v === true || v === 'true' || v === 1 || v === '是';
    // 按题号对上：原样对（全角括号、空格不算）；纯数字题号也认"第12题"这种；都对不上但条数一样就按顺序
    const normNo = x => String(x ?? '').normalize('NFKC').replace(/\s+/g, '');
    const items = o.blanks.filter(Boolean);
    const pick = (k, i) => items.find(b => normNo(b.no) === normNo(k.no))
      || (/^\d+$/.test(k.no) ? items.find(b => String(b.no ?? '').replace(/\D/g, '') === k.no) : undefined)
      || (items.length === block.blanks.length ? items[i] : undefined);
    const blanks = block.blanks.map((k, i) => {
      const b = pick(k, i);
      if (k.kind === 'ai') return parseJudged(k, b, raw);   // 解答题里让 AI 判的采分点
      if (!b || b.read === undefined) throw new FormatError(`模型没给出第 ${k.no} 题的抄写：` + raw.slice(0, 100)); // 缺了就重试
      const read = String(Array.isArray(b.read) ? b.read.join(' 或 ') : (b.read ?? '')).trim();
      const unclear = yes(b.unclear);
      let j = judgeBlank(k, block.rubric ? finalPart(read) : read);   // 解答题：抄成一句话的取最后的值
      if (block.rubric && j.correct === false && /认不出/.test(j.note)) j = { correct: null, note: '抄到的结果脚本认不出，请你看一眼' };
      return { no: k.no, ...(block.rubric ? { title: k.title, points: k.points } : {}), read, crossed: String(b.crossed ?? '').trim(), unclear, correct: j.correct, note: j.note };
    });
    // reason：脚本判分时的说明（比如"区间开闭不对"），面板和日志里显示
    const reason = blanks.filter(b => b.note).map(b => `${b.no}：${b.note}`).join('；');
    const tr = o.transcript ? '【AI 转写】' + String(o.transcript).slice(0, 1500) : '';   // 解答题：AI 先转写再判，转写放进说明里，方便你核对它读到了什么
    return { blanks, unclear: blanks.some(b => b.unclear), reason: [reason, tr].filter(Boolean).join('　') };
  }

  // AI 这一份的结果整理成日志里的样子
  const toRecord = x => (x.r
    ? { label: x.m.label, id: x.m.id, blanks: x.r.blanks, unclear: x.r.unclear, reason: x.r.reason }
    : { label: x.m.label, id: x.m.id, error: x.error.message, format: x.error instanceof FormatError });   // format：模型一直格式不对（再试没用）

  // 判一份：一个 AI 读（照抄学生写的），脚本按固定答案判对错。返回：
  //   { final: 每道题最后的对错（能定下来时）, review: 需要人工审核的原因, allFailed: AI 出错了, models: [这个 AI 的记录] }
  //   有一道题脚本判不了（写法特殊、看不清）就不定分，交给你审核
  async function decide(blockName, block, urls, signal) {
    const m = CONFIG.MODEL;
    const out = { models: [], final: null, review: '', allFailed: false };
    let r;
    try {
      r = await callModel(m, block.rubric ? buildRubricPrompt(blockName, block) : buildReadPrompt(blockName, block), block, urls, signal);
    } catch (error) {
      if (signal.aborted) throw new DOMException('paused', 'AbortError');
      out.models = [toRecord({ m, error })];
      out.allFailed = true;
      return out;
    }
    if (signal.aborted) throw new DOMException('paused', 'AbortError');
    out.models = [toRecord({ m, r })];
    const unsure = r.blanks.find(b => b.correct === null);
    if (unsure) {
      if (block.rubric) { // 解答题：把拿不准的采分点都列出来，再告诉你"拿不准的按没做到算"是多少分
        const all = r.blanks.filter(b => b.correct === null);
        const low = scoreOf(block, r.blanks.map(b => ({ no: b.no, correct: b.correct === true })));
        out.review = `采分点 ${all.map(b => `${b.no}（${b.title}）`).join('、')} 拿不准（${all.map(b => b.note).filter(Boolean)[0] || '判不了'}）；拿不准的按没做到算是 ${low} 分`;
      } else {
        out.review = `第 ${unsure.no} 题写的是“${unsure.read}”，${unsure.note || '脚本判不了'}`;
      }
      return out;
    }
    out.final = r.blanks.map(b => ({ no: b.no, correct: b.correct, by: 'AI' }));
    return out;
  }


  // 输出格式的模板（用这道题真实的题号）：每次请求都放进用户消息里。只写在系统提示词里的话，模型有时会不理
  const formatTemplate = block => JSON.stringify({ ...(block.rubric ? { transcript: '学生解答的转写' } : {}), blanks: block.blanks.map(b => (b.kind === 'ai'
    ? { no: b.no, ok: true, read: '依据', unclear: false }
    : { no: b.no, read: block.rubric ? '学生写的最终结果' : '照抄的内容', crossed: '', unclear: false })) });
  const formatHint = block => '\n\n输出必须严格是下面这个格式（字段名一个都不能改；' + (block.rubric ? '采分点的编号' : '题号') + '只能写在 no 里，不能当字段名；'
    + (block.rubric ? '每一个采分点都要有一项，需要判断的写 ok（true 或 false），没写的 read 填空字符串' : '每一道题都要有一项，没写的 read 填空字符串') + '）：\n' + formatTemplate(block);

  async function callModel(model, prompt, block, urls, pauseSignal) {
    const messages = [
      { role: 'system', content: prompt },
      { role: 'user', content: [
        { type: 'text', text: (block.rubric ? '请按评分标准，逐个采分点判断图片中学生的解答，只输出 JSON。' : '请照原样抄写图片中学生写的填空题答案，只输出 JSON。') + formatHint(block) },
        ...urls.map(url => ({ type: 'image_url', image_url: { url } })), // 网址由本地转发程序下载成图片
      ] },
    ];
    let lastErr = null, busy = false, fmtErr = false;
    const timeoutMs = model.timeoutMs || block.timeoutMs || CONFIG.REQUEST_TIMEOUT_MS;
    for (let attempt = 0; attempt < (model.attempts || 3); attempt++) {
      if (attempt && !fmtErr) await sleep(busy ? attempt * 6000 : attempt * 3000); // 被限流（429/503）时多等一会儿再试；格式不对不用等
      busy = false;
      fmtErr = false;
      if (pauseSignal.aborted) throw new DOMException('paused', 'AbortError');
      const ctrl = new AbortController();
      const onPause = () => ctrl.abort();
      pauseSignal.addEventListener('abort', onPause);
      let timedOut = false, settled = false;
      sleep(timeoutMs).then(() => { if (!settled) { timedOut = true; ctrl.abort(); } }); // 用 sleep：页面在后台时也准时
      let resp, raw;
      try {
        resp = await proxyFetch('/v1/chat/completions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model: model.id, ...model.params, ...(block.params || {}), messages }), signal: ctrl.signal });
        raw = await resp.text();
      } catch (e) {
        if (pauseSignal.aborted) throw e;
        lastErr = new Error(timedOut ? model.label + ' 超过 ' + timeoutMs / 1000 + ' 秒没返回' : '连不上本地转发程序（start_ai2k12_proxy.bat 开着吗？）');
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
      content = String(content || '');
      try {
        return parseResult(content, block);
      } catch (e) {
        lastErr = e;
        if (e instanceof FormatError) {
          // 格式不对：把它自己的输出和错在哪告诉它，让它按格式重来。（原样再问一遍没用：温度是 0，会得到一模一样的答案）
          fmtErr = true;
          messages.push({ role: 'assistant', content: content || '（空）' },
            { role: 'user', content: `你上面的输出不符合要求：${e.message.slice(0, 80)}。请重新看图，只输出一个 JSON 对象，格式必须严格是：\n${formatTemplate(block)}` });
        }
      }
    }
    throw lastErr;
  }

  // ---------------- 填分 ----------------
  // 分数写进组件的 score（打分框是 v-model 绑着它的），再核对打分框里真的显示出来了。
  // 只填分，不提交：提交（"确认并下一个"）由你点，全自动时由 autoSubmit 点
  async function fillScore(sp, v) {
    const input = page.scoreInput(sp);
    if (!input) throw new Error('找不到打分框');
    sp.score = Number(v);
    const ok = () => input.value.trim() !== '' && Number(input.value) === Number(v) && page.score(sp) === String(v);
    for (let i = 0; i < 8 && !ok(); i++) await sleep(100); // 等页面把分数画进打分框
    if (!ok()) throw new Error(`分数没能填进平台（打分框显示 ${input.value.trim() || '空'}，平台记录 ${page.score(sp) || '空'}）`);
  }


  // ---------------- 日志 ----------------
  let logs = [];
  try { logs = JSON.parse(localStorage.getItem(LOG_KEY) || '[]'); if (!Array.isArray(logs)) logs = []; } catch (e) { logs = []; }
  function saveLogs() {
    try { localStorage.setItem(LOG_KEY, JSON.stringify(logs.slice(-3000))); } catch (e) { /* ignore */ }
  }
  // 这份里 AI 读到的每道题（models 里只有一个 AI 的记录）
  const entryModels = e => (e.models && e.models.length ? e.models : []);
  // 这份是不是需要人工审核
  const needsReview = e => !!e.review;
  // 日志表里的一行：每道题后面是 AI 判的 ✓（对）/ ✗（错）/ ？（脚本判不了），比如 12✓ 13✗ 14✗
  const blanksText = e => {
    const m = entryModels(e)[0];
    if (!m) return '';
    if (m.error) return 'AI 出错';
    return (m.blanks || []).map(b => b.no + (b.correct === null ? '？' : b.correct ? '✓' : '✗')).join(' ');
  };
  // 第一次记某份卷子时，顺带把答题图的网址交给转发程序，由它下载存进 ai2k12_images（浏览器里只记网址，图本身太大）
  const pendingImages = new Map(); // 卷子 id -> 答题图地址
  function upsertLog(entry) {
    const i = logs.findIndex(e => e.id === entry.id);
    const merged = i >= 0 ? Object.assign(logs[i], entry) : entry;
    if (i < 0) logs.push(merged);
    saveLogs();
    ui.renderLog();
    const images = pendingImages.get(merged.id);
    pendingImages.delete(merged.id);
    const { imgUrls, ...sendable } = merged; // 答题图的网址只留在网页里，给面板显示用
    proxyFetch('/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(images ? { ...sendable, images } : sendable) })
      .then(r => { ui.setProxy(r.ok); return r.ok ? r.json() : null; })
      .then(res => {
        if (!res || !res.imageFiles || !res.imageFiles.length || merged.imageFiles) return;
        merged.imageFiles = res.imageFiles;
        saveLogs();
        if (state.shownId === merged.id) ui.showEntry(merged);
      })
      .catch(() => ui.setProxy(false));
    console.log('[只有实验AI阅卷]', merged.progress, 'AI', merged.aiScore, '分', merged.finalScore != null ? '提交 ' + merged.finalScore + ' 分' : '', blanksText(merged) || merged.note || '');
    return merged;
  }

  // 你（或脚本）点"确认并下一个"、在打分框里按回车、点分数标签（打分板模式下点标签就是提交）时，记下实际提交的分数
  const finalSnap = new Map(); // 卷子 id -> 提交时的分数
  function snapshotFinal(v) {
    const sp = page.single();
    const cur = sp && paperOf(sp);
    if (!cur || cur.loading) return;
    const s = v !== undefined ? v : ((page.scoreInput(sp) || {}).value || page.score(sp));
    if (s === '' || s === undefined || isNaN(Number(s))) return;
    const n = Number(s);
    finalSnap.set(cur.id, n);
    const e = logs.find(x => x.id === cur.id);
    if (e && e.finalScore !== n) { upsertLog(e.finalScore == null ? { id: cur.id, finalScore: n, finalAt: nowStr() } : { id: cur.id, finalScore: n });   // finalAt 只在第一次提交时记：回评改分不挪它在"提交先后"里的位置
       if (state.shownId === cur.id) ui.showEntry(e); }
  }
  const onDocClick = ev => {
    const t = ev.target;
    if (!t || !t.closest) return;
    if (t.closest('.submit-btn')) { snapshotFinal(); return; }
    const tag = t.closest('.score-tags .tag-item');
    const sp = tag && page.single();
    if (sp && sp.innerScoreMode === 'panel') snapshotFinal(tag.textContent.trim());
  };
  const onDocKey = ev => {
    if (ev.key !== 'Enter' || !ev.target || !ev.target.closest) return;
    if (ev.target.closest('#a2g-root')) return; // 面板里的按键不算
    if (ev.target.closest('.score-input-wrap')) snapshotFinal();
  };
  document.addEventListener('click', onDocClick, true);
  document.addEventListener('keydown', onDocKey, true);
  cleanup.push(() => { document.removeEventListener('click', onDocClick, true); document.removeEventListener('keydown', onDocKey, true); });

  // ---------------- 面板 ----------------
  const style = document.createElement('style');
  style.textContent = `
#a2g-root{position:fixed;left:16px;top:80px;width:680px;height:520px;min-width:420px;min-height:240px;max-width:calc(100vw - 8px);max-height:calc(100vh - 8px);resize:both;overflow:hidden;display:flex;flex-direction:column;z-index:2147483000;background:#fff;border:1px solid #d0d7e2;border-radius:8px 8px 2px 8px;box-shadow:0 6px 24px rgba(0,0,0,.15);font:13px/1.55 "Microsoft YaHei",-apple-system,sans-serif;color:#222}
#a2g-root.a2g-min{height:auto!important;min-height:0;resize:none}
#a2g-root *{box-sizing:border-box}
#a2g-root .a2g-head{flex:none;display:flex;align-items:center;gap:8px;padding:6px 10px;background:#f0f7f5;border-bottom:1px solid #dfece8;border-radius:8px 8px 0 0;cursor:move;user-select:none}
#a2g-root .a2g-dot{width:8px;height:8px;border-radius:50%;background:#aaa;flex:none}
#a2g-root.a2g-on .a2g-dot{background:#19a15f}
#a2g-root .a2g-state{color:#666}
#a2g-root .a2g-proxy{margin-left:auto;color:#999}
#a2g-root .a2g-proxy.ok{color:#19a15f}
#a2g-root .a2g-proxy.bad{color:#d4380d}
#a2g-root button{font:inherit;padding:2px 10px;border:1px solid #c8d0dc;border-radius:4px;background:#fff;color:#222;cursor:pointer}
#a2g-root button:hover{border-color:#15a589;color:#15a589}
#a2g-root button:disabled{opacity:.45;cursor:default;border-color:#c8d0dc;color:#222}
#a2g-root button.a2g-start{background:#15a589;border-color:#15a589;color:#fff}
#a2g-root button.a2g-start:disabled{color:#fff}
#a2g-root .a2g-body{flex:1;min-height:0;display:flex;flex-direction:column;padding:8px 10px 14px}
#a2g-root.a2g-min .a2g-body{display:none}
#a2g-root .a2g-row{flex:none;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#a2g-root .a2g-row label{display:flex;align-items:center;gap:3px;cursor:pointer}
#a2g-root .a2g-recheck{flex:none;display:none;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;padding:4px 8px;background:#f5f1fc;border:1px solid #e3daf4;border-radius:4px}
#a2g-root .a2g-recheck.show{display:flex}
#a2g-root .a2g-rc-msg{color:#6b3fb0}
#a2g-root button.a2g-rc-start{background:#7a3fc0;border-color:#7a3fc0;color:#fff}
#a2g-root button.a2g-rc-start:hover{border-color:#5f2fa0;color:#fff}
#a2g-root button.a2g-rc-start:disabled{color:#fff}
#a2g-root .a2g-key{flex:none;margin-top:6px;padding:4px 8px;background:#f6fbfa;border:1px solid #dfece8;border-radius:4px}
#a2g-root .a2g-key .a2g-k{display:inline-flex;align-items:center;gap:4px;margin-right:18px;white-space:nowrap}
#a2g-root .a2g-key math{font-size:1.1em}
#a2g-root .a2g-alert{flex:none;display:none;margin-top:6px;padding:4px 8px;background:#fff4e5;border:1px solid #ffd591;border-radius:4px;color:#ad4e00}
#a2g-root .a2g-alert.show{display:block}
#a2g-root .a2g-cur{flex:2 1 0;min-height:70px;margin-top:6px;padding:6px 8px;background:#fafbfd;border:1px solid #eef1f6;border-radius:4px;overflow:auto}
#a2g-root .a2g-cur-head{font-weight:600}
#a2g-root .a2g-score{font-size:17px;color:#15a589;margin:0 3px}
#a2g-root .a2g-blank{margin-top:2px;padding:1px 4px;border-radius:3px}
#a2g-root .a2g-blank.a2g-dispute{background:#fff1e6;outline:1px solid #ffc89a}
#a2g-root .a2g-mlabel{color:#888;margin-left:6px}
#a2g-root .a2g-pic{display:block;max-width:100%;max-height:160px;margin-top:6px;border:1px solid #ddd}
#a2g-root a.a2g-jump{color:#1f6fff;cursor:pointer;text-decoration:underline}
#a2g-root button.a2g-jumpbtn{font-weight:400;padding:0 8px;border-color:#9ec5ff;color:#1f6fff}
#a2g-root .a2g-verdict-ok{color:#19a15f}
#a2g-root .a2g-verdict-bad{color:#d4380d}
#a2g-root .a2g-ok{color:#19a15f}
#a2g-root .a2g-bad{color:#d4380d}
#a2g-root .a2g-muted{color:#888}
#a2g-root .a2g-log-head{flex:none;display:flex;align-items:center;gap:8px;margin-top:6px}
#a2g-root .a2g-count{flex:1;min-width:0;color:#666;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#a2g-root .a2g-log-head button{flex:none;white-space:nowrap}
#a2g-root .a2g-assist{display:none !important}
#a2g-root.a2g-assist-on .a2g-assist{display:inline-block !important}
#a2g-root.a2g-assist-on div.a2g-assist{display:block !important}
#a2g-root .a2g-log{flex:3 1 0;min-height:80px;margin-top:4px;overflow:auto;border:1px solid #eef1f6;border-radius:4px}
#a2g-root table{width:100%;border-collapse:collapse;table-layout:fixed}
#a2g-root th,#a2g-root td{padding:2px 6px;border-bottom:1px solid #f0f2f5;text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#a2g-root th{position:sticky;top:0;background:#f7f9fc;font-weight:600}
#a2g-root tbody tr{cursor:pointer}
#a2g-root tr.a2g-diff td{background:#fff7e6}
#a2g-root tr.a2g-review td{background:#fff1e6}
#a2g-root tbody tr:hover td{background:#eef4ff}
`;
  document.head.appendChild(style);
  cleanup.push(() => style.remove());

  const root = document.createElement('div');
  root.id = 'a2g-root';
  root.innerHTML = `
<div class="a2g-head"><span class="a2g-dot"></span><b>只有实验 AI 阅卷</b><span class="a2g-state">已暂停</span><span class="a2g-proxy">转发程序：检测中…</span><button class="a2g-minbtn" title="收起/展开">—</button></div>
<div class="a2g-body">
  <div class="a2g-row">
    <button class="a2g-start">▶ 开始</button>
    <button class="a2g-pause" disabled>⏸ 暂停</button>
    <label><input type="radio" name="a2g-mode" value="semi" checked>半自动（AI 填分，你来提交）</label>
    <label><input type="radio" name="a2g-mode" value="auto">全自动（AI 填分并提交）</label>
  </div>
  <div class="a2g-recheck">回评：队列里有 <b class="a2g-rc-n">0</b> 份　<button class="a2g-rc-start" title="把你在软件里审核后改过分数的卷子，回到平台里把分数改过来（半自动：填好分你来点确认；全自动：自动点确认）">▶ 开始回评</button><button class="a2g-rc-stop" disabled>⏹ 停止</button><span class="a2g-rc-msg"></span></div>
  <div class="a2g-key"></div>
  <div class="a2g-alert"></div>
  <div class="a2g-cur"><div class="a2g-cur-head a2g-muted">点"开始"后，AI 会识别当前这份答案并把分数填进打分框</div><div class="a2g-cur-blanks"></div><div class="a2g-cur-reason a2g-muted"></div></div>
  <div class="a2g-log-head"><span class="a2g-count"></span><button class="a2g-report" title="在新标签页打开带原图的审阅页，改卷的同时可以看；页面上可以筛选、刷新">📄 打开审阅页</button><button class="a2g-export">导出 CSV</button><button class="a2g-collect a2g-assist" title="把你在平台里已经改过的卷子（答题图 + 你给的分）一份份存到本地，给 AI 学你的给分规则用。只读，不会改任何分数；要在“1份/页”下用，几分钟">采集已改卷</button><button class="a2g-clear" title="只清空网页里的记录，本地 ai2k12_log.csv 不受影响">清空日志</button></div>
  <div class="a2g-tools a2g-assist" style="flex:none;margin-top:6px;color:#666;font-size:12px">助手工具（有人替你改卷用）：从第一份没改的开始取 <input class="a2g-tail-n" type="number" min="1" max="200" value="30" style="width:48px"> 份　<button class="a2g-collect-tail" title="把还没改的队列最前面的 n 份（答题图 + 编号）存到本地，只读，不改任何分数">采集未阅</button><button class="a2g-apply" title="按助手定好的分数名单，逐份核对卷子编号、对上了才填分并点确认并下一个">按名单评分</button></div>
  <div class="a2g-log"><table><colgroup><col style="width:70px"><col style="width:48px"><col style="width:40px"><col style="width:38px"><col></colgroup>
    <thead><tr><th>进度</th><th>时间</th><th>AI</th><th>提交</th><th>每题对错（✓ 对　✗ 错　？ 要你看一眼；点一行看详情）</th></tr></thead><tbody></tbody></table></div>
</div>`;
  document.body.appendChild(root);
  cleanup.push(() => root.remove());
  const $ = sel => root.querySelector(sel);
  // 「助手工具」（采集未阅、按名单评分、采集已改卷）是替你改卷的助手用的，不是给老师用的：默认藏起来。
  // 要用时在这个页面的控制台里运行 __a2Grader.assist(true)（记在这个网站的 localStorage 里，下次打开还在）；assist(false) 再藏起来
  const ASSIST_KEY = 'a2Grader.assist.v1';
  function setAssist(on) {
    root.classList.toggle('a2g-assist-on', !!on);
    try { localStorage.setItem(ASSIST_KEY, on ? '1' : '0'); } catch (e) { /* 存不了就只管这一次 */ }
    return !!on;
  }
  try { if (localStorage.getItem(ASSIST_KEY) === '1') root.classList.add('a2g-assist-on'); } catch (e) { /* 读不了就保持藏着 */ }
  const ui = {
    setRunning(on) {
      root.classList.toggle('a2g-on', on);
      $('.a2g-state').textContent = on ? '运行中' : '已暂停';
      $('.a2g-start').disabled = on;
      $('.a2g-pause').disabled = !on;
      root.querySelectorAll('input[name=a2g-mode]').forEach(r => { r.disabled = on; });
    },
    setState(t) { $('.a2g-state').textContent = t; },
    // 跳转、补原图期间："开始"不能点，"暂停"用来叫停；text 为空表示做完了
    setBusy(text) {
      $('.a2g-state').textContent = text || (state.running ? '运行中' : '已暂停');
      $('.a2g-start').disabled = !!text || state.running;
      $('.a2g-pause').disabled = !text && !state.running;
    },
    setProxy(ok) {
      const e = $('.a2g-proxy');
      const stale = ok && panelStale, known = !PANEL_VER.startsWith('__');   // panelStale：网页上留着旧面板（见 checkVersion）
      e.textContent = !ok ? '转发程序：没连上（先运行 start_ai2k12_proxy.bat）'
        : stale ? '⚠ 面板是旧版本，请按 F5 刷新网页'
        : '转发程序：已连接' + (known ? ' · 版本 ' + PANEL_VER.slice(0, 6) : '');
      e.title = stale ? '软件已经更新，网页上还是旧版面板：按 F5 刷新网页，再重新选“1份/页”、打开“自动下一个”' : (known ? '面板脚本版本 ' + PANEL_VER : '');
      e.className = 'a2g-proxy ' + (ok && !stale ? 'ok' : 'bad');
    },
    alert(msg) {
      const e = $('.a2g-alert');
      e.textContent = msg || '';
      e.classList.toggle('show', !!msg);
    },
    // 标准答案用数学公式显示
    showKey(blockName) {
      const block = CONFIG.BLOCKS[blockName];
      if (!block) {
        $('.a2g-key').innerHTML = `<span class="a2g-bad">当前这道题“${esc(blockName || '?')}”还没有配置标准答案</span>`;
        return;
      }
      if (block.rubric) { // 解答题：列出采分点和分值，鼠标移上去看判定标准
        $('.a2g-key').innerHTML = `<b>评分标准</b>（第 ${esc(block.label || blockName)} 题，满分 ${fullOf(block)} 分，按采分点给分：AI 逐点判，程序加总分）　`
          + block.blanks.map(b => `<span class="a2g-k" title="${esc(b.criterion || b.hint || '')}">${esc(b.no)} ${esc(b.title || '')}（${b.points}）</span>`).join('');
        return;
      }
      $('.a2g-key').innerHTML = `<b>标准答案</b>（第 ${esc(block.label || blockName)} 题，每空 ${block.points} 分，只分对错）　`
        + block.blanks.map(b => `<span class="a2g-k">${esc(b.no)}．${b.show || ''}</span>`).join('');
    },
    showWorking(entry) {
      state.shownId = entry.id;
      $('.a2g-cur-head').className = 'a2g-cur-head';
      $('.a2g-cur-head').textContent = `进度 ${entry.progress} · AI 识别中…`;
      $('.a2g-cur-blanks').innerHTML = '';
      $('.a2g-cur-reason').textContent = '';
    },
    showStep(text) { // 识别过程中的进展提示
      $('.a2g-cur-head').textContent = text;
    },
    showEntry(e) {
      state.shownId = e.id;
      const ms = entryModels(e);
      const verdict = needsReview(e) ? `<span class="a2g-verdict-bad">需人工审核：${esc(e.review || '脚本判不了')}</span>` : '';
      const extra = [verdict, e.finalScore != null ? `已提交 ${esc(e.finalScore)} 分` : ''].filter(Boolean).join(' · ');
      $('.a2g-cur-head').className = 'a2g-cur-head';
      $('.a2g-cur-head').innerHTML = `进度 ${esc(e.progress)} · 第 ${esc(e.blockLabel || e.block)} 题 · AI<span class="a2g-score">${e.aiScore ?? '—'}</span>分${extra ? '　' + extra : ''}`;
      const firstBlanks = (ms.find(m => m.blanks) || { blanks: [] }).blanks;
      const nos = firstBlanks.map(b => b.no);
      $('.a2g-cur-blanks').innerHTML = nos.map(no => {
        const meta = firstBlanks.find(x => x.no === no) || {};
        const label = meta.title ? `${no} ${meta.title}（${meta.points}分）` : no; // 解答题的采分点带上标题和分值
        const cells = ms.map(m => {
          if (m.error) return '<span class="a2g-bad">AI 出错</span>';
          const b = (m.blanks || []).find(x => x.no === no);
          if (!b) return '';
          const mark = b.correct === null ? '？' : b.correct ? '✓' : '✗';
          const tip = [b.note, b.crossed ? '划掉的：' + b.crossed : ''].filter(Boolean).join('；');
          return `<b${tip ? ` title="${esc(tip)}"` : ''}>${esc(b.read || '（空）')}</b> <span class="${b.correct ? 'a2g-ok' : 'a2g-bad'}">${mark}</span>`;
        }).filter(Boolean).join('　');
        const fin = (e.final || []).find(x => x.no === no);
        const finTxt = fin ? `　→ <span class="${fin.correct ? 'a2g-ok' : 'a2g-bad'}"><b>${fin.correct ? '对' : '错'}</b></span>` : '';
        return `<div class="a2g-blank">${esc(label)}．${cells}${finTxt}</div>`;
      }).join('');
      // 这份的答题原图：优先用答题图自己的网址（浏览器直接能显示）；没有就用转发程序存的那份（扩展转发时页面碰不到转发程序，就不显示）
      const srcs = e.imgUrls && e.imgUrls.length ? e.imgUrls
        : (bridge ? [] : (e.imageFiles || []).map(f => `${CONFIG.PROXY}/img/${encodeURIComponent(f.split('/').pop())}`));
      $('.a2g-cur-blanks').insertAdjacentHTML('beforeend', srcs.map(src =>
        `<a href="${esc(src)}" target="_blank" title="点开看大图"><img class="a2g-pic" src="${esc(src)}"></a>`).join(''));
      const reasons = ms.map(m => (m.error ? `AI 出错：${m.error}` : m.reason || '')).filter(Boolean);
      $('.a2g-cur-reason').textContent = [...reasons, e.note ? '备注：' + e.note : ''].filter(Boolean).join('　');
    },
    renderLog() {
      // 只显示当前这道题的日志（不同题的日志分开）
      const mine = logs.filter(e => !shownBlock || e.block === shownBlock);
      const rows = mine.slice(-300).reverse();
      $('tbody').innerHTML = rows.map(e => {
        const diff = e.finalScore != null && e.aiScore != null && Number(e.finalScore) !== Number(e.aiScore);
        const review = needsReview(e);
        const txt = blanksText(e) || e.note || '';
        return `<tr data-id="${esc(e.id)}" class="${diff ? 'a2g-diff' : review ? 'a2g-review' : ''}"><td>${esc(e.progress)}</td><td>${esc((e.time || '').slice(11, 16))}</td><td>${e.aiScore ?? (review ? '审核' : '-')}</td><td>${e.finalScore ?? ''}</td><td title="${esc(txt)}">${esc(txt)}</td></tr>`;
      }).join('');
      const changed = mine.filter(e => e.finalScore != null && e.aiScore != null && Number(e.finalScore) !== Number(e.aiScore)).length;
      const reviewed = mine.filter(needsReview).length;
      const label = shownBlock && ((CONFIG.BLOCKS[shownBlock] || {}).label || shownBlock);
      $('.a2g-count').textContent = `${label ? `第 ${label} 题` : ''}日志 ${mine.length} 份`
        + (reviewed ? `，${reviewed} 份需人工审核（橙色）` : '') + (changed ? `，${changed} 份提交分和 AI 不同（黄色）` : '');
      $('.a2g-count').title = $('.a2g-count').textContent; // 面板窄时文字会被截断，鼠标移上去看全文
    },
  };

  $('tbody').addEventListener('click', ev => {
    const tr = ev.target.closest('tr');
    const e = tr && logs.find(x => x.id === tr.dataset.id);
    if (e) ui.showEntry(e);
  });
  $('.a2g-start').addEventListener('click', () => start());
  $('.a2g-pause').addEventListener('click', () => pause('已暂停。点"开始"继续'));
  root.querySelectorAll('input[name=a2g-mode]').forEach(r => r.addEventListener('change', () => { if (r.checked) state.mode = r.value; }));
  $('.a2g-export').addEventListener('click', exportCsv);
  // 审阅页由本地转发程序提供（网页不能直接打开本机文件）；同一个名字，多次点击会复用同一个标签页
  $('.a2g-report').addEventListener('click', () => window.open(CONFIG.PROXY + '/log.html' + (shownBlock ? '?block=' + encodeURIComponent(shownBlock) : ''), 'a2g-review'));
  let clearArmedAt = 0;
  $('.a2g-clear').addEventListener('click', () => {
    const btn = $('.a2g-clear');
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
    const w = Math.min(geo.width || 640, vw - 8);
    const h = Math.min(geo.height || 280, vh - 8);
    root.style.width = w + 'px';
    root.style.height = h + 'px';
    root.style.left = clamp(geo.left ?? 16, 0, vw - w) + 'px';
    root.style.top = clamp(geo.top ?? vh - h - 16, 0, vh - 40) + 'px';
  }
  if (geo.min) root.classList.add('a2g-min');
  placePanel();
  window.addEventListener('resize', placePanel);
  cleanup.push(() => window.removeEventListener('resize', placePanel));

  let geoTimer = 0;
  const sizeWatcher = new ResizeObserver(() => {
    if (placing || root.classList.contains('a2g-min')) return; // 收起时高度是自动的，不记
    clearTimeout(geoTimer);
    geoTimer = setTimeout(() => {
      geo.width = Math.round(root.offsetWidth);
      geo.height = Math.round(root.offsetHeight);
      saveGeo();
    }, 300);
  });
  sizeWatcher.observe(root);
  cleanup.push(() => sizeWatcher.disconnect());

  $('.a2g-minbtn').addEventListener('click', () => {
    geo.min = root.classList.toggle('a2g-min');
    saveGeo();
  });

  (() => {
    let drag = null;
    $('.a2g-head').addEventListener('mousedown', ev => {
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
    const nos = [];
    for (const e of src) for (const m of entryModels(e)) for (const b of m.blanks || []) if (!nos.includes(b.no)) nos.push(b.no);
    const head = ['题', '进度', '时间', '卷子ID', '模式', 'AI分', '提交分', '需人工审核',
      ...nos.flatMap(no => [`第${no}题识别`, `第${no}题对错`]), '说明', '备注'];
    const cell = v => { const s = String(v ?? ''); return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    const mark = v => (v === true ? '对' : v === false ? '错' : '？');
    const lines = [head.map(cell).join(',')];
    for (const e of src) {
      const m = entryModels(e)[0] || {};
      lines.push([e.blockLabel || e.block, e.progress, e.time, e.imageId, e.mode, e.aiScore, e.finalScore, needsReview(e) ? (e.review || '是') : '',
        ...nos.flatMap(no => {
          if (m.error) return ['出错', ''];
          const b = (m.blanks || []).find(x => x.no === no);
          const f = (e.final || []).find(x => x.no === no);
          return b ? [b.read, mark(f ? f.correct : b.correct)] : ['', ''];
        }),
        m.error ? '出错：' + m.error : m.reason, e.note].map(cell).join(','));
    }
    const blob = new Blob([String.fromCharCode(0xFEFF) + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    const label = shownBlock && (((CONFIG.BLOCKS[shownBlock] || {}).label || shownBlock).replace(/[^0-9A-Za-z]+/g, '-'));
    a.download = `只有实验AI阅卷日志_${label ? '第' + label + '题_' : ''}${nowStr().replace(/[-: ]/g, '').slice(0, 12)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }

  const STALE_MSG = '软件已经更新了，但网页上还是旧版的面板（版本对不上）：请按 F5 刷新这个网页，再重新选“1份/页”、打开“自动下一个”，然后点开始';
  // 软件更新了、网页没刷新，页面上留着的是旧面板：/ping 带着转发程序现在提供的面板版本，和自己的对不上就提醒刷新。
  // 没带版本的（老的转发程序）、脚本里没换上版本号的（直接拿源文件加载）不比
  function checkVersion(served) {
    const stale = !!served && !PANEL_VER.startsWith('__') && served !== PANEL_VER;
    if (stale === panelStale) return;
    panelStale = stale;
    if (stale) { ui.alert(STALE_MSG); beep(); }
  }
  async function pingProxy() {
    try {
      const r = await proxyFetch('/ping', { cache: 'no-store' });
      let served = '';
      if (r.ok) { try { served = String(JSON.parse(await r.text()).ver || ''); } catch (e) { /* 老的转发程序没有版本号 */ } }
      checkVersion(served);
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

  // 标准答案、日志表随当前这道题显示
  const keyTimer = setInterval(() => {
    const sp = page.single();
    const b = sp ? page.blockName(sp) : '';
    if (b && b !== shownBlock) { shownBlock = b; ui.showKey(b); ui.renderLog(); }
  }, 1000);
  cleanup.push(() => clearInterval(keyTimer));

  // ---------------- 主流程 ----------------
  const state = { running: false, gen: 0, mode: 'semi', paper: null, status: new Map(), submittedAt: new Map(), ctrl: null, shownId: null };

  function pause(msg) {
    state.running = false;
    state.gen++;
    if (state.ctrl) state.ctrl.abort();
    ui.setRunning(false);
    if (msg !== undefined) ui.alert(msg);
  }

  function checkBlock(sp) {
    const name = page.blockName(sp);
    const block = CONFIG.BLOCKS[name];
    if (!block) return { error: `当前这道题“${name || '?'}”还没有配置标准答案，请在 ai2k12_grader.js 的 CONFIG.BLOCKS 里加上` };
    const readable = xs => Array.isArray(xs) && xs.length > 0 && xs.every(x => evalMath(normMath(x)) !== null);
    if (block.rubric && !(block.problem && block.solution)) return { error: `这道题“${name}”是解答题，但没填题目和参考解答（见 ai2k12_grader.js 的 CONFIG.BLOCKS）` };
    const bad = block.blanks.filter(b => (b.kind === 'ai' ? !(b.points > 0 && b.criterion)
      : b.kind === 'interval' ? !(b.ends && b.ends.length === 2 && b.ends.every(readable))
      : b.kind === 'set' ? !(Array.isArray(b.values) && b.values.length > 0 && b.values.every(readable))
      : !readable(b.forms)))
      .map(b => b.no);
    if (bad.length) return { error: `${block.rubric ? '采分点' : '第'} ${bad.join('、')} ${block.rubric ? '' : '题'}的标准答案没填，或者写法脚本认不出（见 ai2k12_grader.js 的 CONFIG.BLOCKS）` };
    const full = fullOf(block);
    if (page.maxScore(sp) !== full) return { error: `这道题在页面上满分 ${page.maxScore(sp)} 分，配置的标准答案满分 ${full} 分，对不上，请检查 CONFIG.BLOCKS` };
    return { name, block };
  }

  async function start() {
    if (state.running) return;
    if (rc.busy) { ui.alert('正在回评，等它做完（或点“停止”）再点开始'); return; }
    ui.alert('');
    if (panelStale) { ui.alert(STALE_MSG); return; }
    const sp = page.single();
    if (!sp) { ui.alert('没找到一份一份改的阅卷界面。请先进入一道题的阅卷页面，并把页面右上角的“N份/页”切换成“1份/页”'); return; }
    if (sp.readonly) { ui.alert('这个页面是只读的，不能打分'); return; }
    if (!page.autoNextOn(sp)) { ui.alert('页面右上角的“自动下一个”没开：请先打开它，提交分数后才会自动切到下一份'); return; }
    const chk = checkBlock(sp);
    if (chk.error) { ui.alert(chk.error); return; }
    if (!(await pingProxy())) { ui.alert('连不上本地转发程序：请先双击 start_ai2k12_proxy.bat，窗口别关'); return; }
    if (panelStale) { ui.alert(STALE_MSG); return; }
    state.running = true;
    const gen = ++state.gen;
    ui.setRunning(true);
    mainLoop(gen).catch(e => { console.error(e); if (state.gen === gen) pause('脚本出错：' + e.message); });
  }

  // 等答题图加载好并且稳定，确定当前是哪份卷子
  async function waitStablePaper(alive) {
    let lastKey = null, since = 0, missingSince = 0;
    while (alive()) {
      const sp = page.single();
      const p = sp && paperOf(sp);
      if (!p) {
        missingSince = missingSince || Date.now();
        if (Date.now() - missingSince > CONFIG.NEXT_PAPER_TIMEOUT_MS) { pause('页面上没有可以批改的卷子了（可能已经改完，或者切到了别的界面）'); return null; }
        await sleep(400);
        continue;
      }
      missingSince = 0;
      if (p.loading) { await sleep(300); continue; }
      if (p.key !== lastKey) { lastKey = p.key; since = Date.now(); await sleep(300); continue; }
      if (Date.now() - since < 500) { await sleep(200); continue; }
      if (state.paper && state.paper.key === p.key) return state.paper;
      p.preScore = page.score(sp); // 刚出现时打分框里就有分：不是 AI 填的话，说明你先填了
      state.paper = p;
      return p;
    }
    return null;
  }

  // 等页面换成别的卷子；返回 true=换了，false=超时，null=已暂停
  async function waitPaperChange(key, timeoutMs, alive) {
    const t0 = Date.now();
    while (alive()) {
      const sp = page.single();
      const p = sp && paperOf(sp);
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
      if (panelStale) { beep(); pause(STALE_MSG); break; } // 手上这份改完（提交了、页面切到下一份）、还没开始改下一份时才检查：不会改到一半被打断
      const st = state.status.get(paper.key);
      if (!st) {
        await gradePaper(paper, alive);
        continue;
      }
      if (st === 'submitted') {
        if (Date.now() - (state.submittedAt.get(paper.key) || 0) > 30000) { state.status.set(paper.key, 'skipped'); continue; } // 你自己翻回了这份，不管它
        ui.setState('运行中 · 已提交，等下一份');
        const changed = await waitPaperChange(paper.key, CONFIG.NEXT_PAPER_TIMEOUT_MS, alive);
        if (changed === false) {
          const t = page.toasts().join('；');
          pause('提交后没有切到下一份' + (t ? '（页面提示：' + t + '）' : '') + '，已暂停。请看一下页面');
        }
        continue;
      }
      // 半自动时 AI 填好、还没交的，暂停后切成全自动再开始：分数没被改过就直接提交
      if (st === 'filled' && state.mode === 'auto') {
        const logged = logs.find(x => x.id === paper.id);
        if (logged && logged.aiScore != null && !needsReview(logged)) { await autoSubmit(paper, logged.aiScore, alive); continue; }
      }
      // filled / review / skipped：等你在页面上处理（提交后会自动切到下一份，全自动也会接着改）
      ui.setState(st === 'filled' ? '运行中 · 已填分，等你提交' : st === 'review' ? '运行中 · 等你审核这份' : '运行中 · 这份请你人工处理');
      await waitPaperChange(paper.key, Infinity, alive);
      if (alive()) ui.setState('运行中');
    }
  }

  // 全自动遇到不归 AI 改的卷子（已经改过的）：点页面上的"下一页"跳过去
  async function skipToNext(paper, alive, msg) {
    const btn = page.nextPageBtn();
    if (!btn) { pause(msg + '，找不到“下一页”按钮，已暂停'); return; }
    ui.setState('运行中 · 这份不用改，跳到下一份');
    btn.click();
    const changed = await waitPaperChange(paper.key, 8000, alive);
    if (changed === false) pause(msg + '，点“下一页”后没有切过去（可能已经是最后一份），已暂停');
  }

  async function gradePaper(paper, alive) {
    const auto = state.mode === 'auto';
    const sp = page.single();
    if (!sp) return;
    const chk = checkBlock(sp);
    if (chk.error) { pause(chk.error); return; }
    const { name: blockName, block } = chk;
    const sa = sp.studentAnswer || {};
    const logged = logs.find(x => x.id === paper.id);
    // 这份不归 AI 改：已经改过的（回评）、平台标了样卷/异常卷的
    if (!isUngraded(sa)) {
      state.status.set(paper.key, 'skipped');
      if (logged) ui.showEntry(logged);
      const msg = `这份已经改过了（${sa.checkScore ?? '?'} 分），AI 不重新改`;
      if (auto) await skipToNext(paper, alive, msg); else ui.alert(msg + '。点页面上的“下一页”继续');
      return;
    }
    if (sa.sampleFlag || sa.abnormalStatus) {
      state.status.set(paper.key, 'review');
      ui.alert('平台把这份标成了样卷或异常卷，请你自己看图判分，提交后会自动接着改下一份');
      beep();
      return;
    }
    // AI 之前识别过、填好分还没交（中途暂停过）：沿用之前的结果，不再调模型
    const ownFill = logged && logged.aiScore != null && paper.preScore === String(logged.aiScore);
    if (paper.preScore && !ownFill) {
      // 打分框里已经有分、不是 AI 填的：你先填了，不覆盖
      state.status.set(paper.key, 'skipped');
      if (logged) ui.showEntry(logged);
      const msg = `这份打分框里已经有 ${paper.preScore} 分（不是 AI 填的），AI 不覆盖`;
      if (auto) pause(msg + '，已暂停。处理这份后点“开始”继续'); else ui.alert(msg + '。你提交后会接着改下一份');
      return;
    }
    if (ownFill) {
      ui.showEntry(logged);
      if (needsReview(logged)) {
        state.status.set(paper.key, 'review');
        ui.alert(`${logged.review || '这份需要人工审核'}，请看图判分后点“确认并下一个”，提交后会自动接着改下一份`);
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
      id: paper.id, block: blockName, blockLabel: block.label || '', full: fullOf(block), imageId: paper.imageId, progress: page.progress(sp), time: nowStr(),
      ver: PANEL_VER, mode: auto ? '全自动' : '半自动', aiScore: null, finalScore: null, review: '',
      unclear: null, models: [], final: null, imgUrls: paper.urls, note: '',
    };
    ui.showWorking(entry);
    if (!logs.some(x => x.id === paper.id && x.imageFiles)) pendingImages.set(paper.id, paper.urls);
    const ctrl = new AbortController();
    state.ctrl = ctrl;
    let res;
    try {
      for (let round = 0; ; round++) {
        res = await decide(blockName, block, paper.urls, ctrl.signal);
        const m0 = res.allFailed && res.models[0];
        // 全自动时遇到网络、中转站的小毛病（超时、断线、5xx）：等一会儿自动再试，别一出错就停下来等你；
        // 模型一直格式不对、Key 不对（接口返回 4xx）这类再试也没用的，直接停下来
        if (!m0 || !auto || round >= CONFIG.AI_ERROR_RETRY.rounds || m0.format || /^接口返回 4/.test(m0.error)) break;
        const wait = CONFIG.AI_ERROR_RETRY.waitSec * (round + 1);
        for (let t = wait; t > 0 && alive() && !ctrl.signal.aborted; t--) {
          ui.setState(`运行中 · AI 出错（${m0.error.slice(0, 24)}），${t} 秒后自动重试（第 ${round + 1}/${CONFIG.AI_ERROR_RETRY.rounds} 次）`);
          await sleep(1000);
        }
        if (!alive() || ctrl.signal.aborted) break;
        ui.setState('运行中 · 识别中');
      }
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
      aiScore: score, review: res.review, final: res.final, unclear: res.models.some(m => m.unclear), models: res.models,
    });
    if (finalSnap.has(paper.id)) entry.finalScore = finalSnap.get(paper.id);

    if (res.allFailed) { // AI 出错了（多半是网络、API Key 或转发程序的问题）：暂停，检查后重试这份
      state.status.delete(paper.key);
      entry.review = 'AI 出错';
      upsertLog(entry);
      ui.showEntry(entry);
      pause('AI 出错：' + res.models[0].error + '。检查后点"开始"会重试这份');
      return;
    }

    // 识别期间卷子被换掉了（比如你手动提交了），就不填分
    const sp2 = page.single();
    const now = sp2 && paperOf(sp2);
    if (!now || now.key !== paper.key) {
      entry.note = (entry.note ? entry.note + '；' : '') + '识别完时卷子已经换了，没有填分';
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      return;
    }

    // 脚本判不了（写法特殊、看不清）：不填分，停在这份等你看图判分；你提交后自动接着改下一份
    if (res.review) {
      state.status.set(paper.key, 'review');
      upsertLog(entry);
      ui.showEntry(entry);
      ui.alert(`${res.review}，需要你人工审核：请看图判分后点“确认并下一个”，提交后会自动接着改下一份`);
      beep();
      return;
    }

    if (!page.autoNextOn(sp2)) { // 运行中“自动下一个”被关了：提交后不会切到下一份，先暂停
      state.status.delete(paper.key);
      pause('页面右上角的“自动下一个”被关掉了，已暂停。请打开它再点开始');
      return;
    }
    if (page.score(sp2)) { // 识别期间你自己在打分框里填了分：不覆盖
      entry.note = (entry.note ? entry.note + '；' : '') + `识别完时打分框里已经有 ${page.score(sp2)} 分，没有覆盖`;
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      return;
    }
    try {
      await fillScore(sp2, score);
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

  // 全自动：分数已经定下来，再核对一遍，然后点"确认并下一个"
  async function autoSubmit(paper, score, alive) {
    ui.setState(`运行中 · ${CONFIG.AUTO_SUBMIT_DELAY_MS / 1000} 秒后提交`);
    await sleep(CONFIG.AUTO_SUBMIT_DELAY_MS);
    if (!alive()) return;
    const sp3 = page.single();
    const p3 = sp3 && paperOf(sp3);
    if (!p3 || p3.key !== paper.key) return; // 卷子已经变了
    if (page.score(sp3) !== String(score)) { pause('打分框里的分数被改动过，这份没有自动提交'); return; }
    if (!page.autoNextOn(sp3)) { pause('页面右上角的“自动下一个”被关掉了，请打开后再点开始'); return; }
    const btn = page.submitBtn(sp3);
    if (!btn || btn.disabled || btn.classList.contains('is-disabled')) { pause('找不到可以点的“确认并下一个”按钮'); return; }
    state.status.set(paper.key, 'submitted');
    state.submittedAt.set(paper.key, Date.now());
    btn.click(); // 点击会经过上面挂的监听，顺便记下提交的分数
  }


  // ---------------- 回评：你在软件「阅卷日志」页里审核后改过分数的卷子，回到平台里把分数改过来 ----------------
  // 软件日志页每份卷子有"人工审核"：填了审核后的分数，这份就进回评队列（不填就当 AI 判得对）。
  // 这里把队列里的卷子一份份找回来、改成新分数。找法借平台自己的"阅卷记录"：它按提交先后排"第几份"，跳过去后核对卷子编号，
  // 对上了才改（不会改错人）；改完再用阅卷记录核对平台里的分数真的变了，才算成功，结果报给转发程序（软件里就显示"已回评"）。
  const rc = { items: [], order: [], full: 15, busy: false, stop: false, msg: '' };

  // 在已阅列表里找一份：先看估计的位置，再从它两边一格格往外找（最多 16 个位置）；返回下一个要看的位置，没有了返回 null
  function nextProbe(guess, total, tried) {
    for (let k = 0; k <= 16; k++) {
      for (const c of k ? [guess + k, guess - k] : [guess]) {
        if (c >= 1 && c <= total && !tried.has(c)) return c;
      }
    }
    return null;
  }
  // 估计一份在平台已阅列表里排第几：日志里它是第 k 份（按提交先后），平台里已阅一共 total 份、日志里只有 n 份提交过，
  // 多出来的那些（你在页面上手动改的、别的老师改的）多半排在前面
  const guessPosition = (k, n, total) => (k >= 0 ? k + 1 + (total - n) : total);

  async function rpc(op, body) {
    const r = await proxyFetch('/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, ...body }) });
    if (!r.ok) throw new Error('转发程序返回 ' + r.status);
    return r.json();
  }
  async function refreshQueue() {
    try {
      const d = await rpc('recheck-queue', {});
      rc.items = d.items || [];
      rc.order = d.order || [];
      rc.full = d.full || 15;
    } catch (e) { /* 转发程序没开：先不管 */ }
    renderRecheck();
  }

  let recCache = null;
  function recordsDialog() { // 平台的"阅卷记录"窗口（点里面的一份就跳到那一份）
    if (recCache && !recCache._isDestroyed) return recCache;
    const app = document.querySelector('#app');
    let hit = null;
    const walk = (vm, depth) => {
      if (!vm || hit || depth > 30) return;
      if ((vm.$options.name || '') === 'GradingRecordsDialog') { hit = vm; return; }
      (vm.$children || []).forEach(c => walk(c, depth + 1));
    };
    walk(app && app.__vue__, 0);
    recCache = hit;
    return hit;
  }
  async function waitFor(cond, ms = 8000, step = 150) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
      if (cond()) return true;
      await sleep(step);
    }
    return false;
  }
  // 跳到已阅列表的第 pos 份（平台自己的跳转），等这一份加载好
  async function openAt(pos) {
    const rec = recordsDialog();
    if (!rec) throw new Error('找不到页面上的“阅卷记录”');
    rec.onlyUnchecked = false;
    rec.onCellClick({ jumpPage: pos });
    await sleep(250);
    const there = () => { const sp = page.single(); return !!(sp && !sp.loading && !sp.submitting && sp.currentPage === pos && (sp.studentAnswerList || []).length === 1 && sp.studentAnswer && sp.studentAnswer.checkStatus === 1); };
    const ok = await waitFor(() => there(), 10000);
    if (!ok) throw new Error(`跳不到已阅列表的第 ${pos} 份`);
    await sleep(350);
    if (!there()) throw new Error(`跳到第 ${pos} 份后页面又变了`);
  }
  // 让平台的"阅卷记录"重新取一页数据，等它取回来（它自己的 fetchList 不返回等待用的东西，只能看 loading）
  async function fetchRecords(rec) {
    rec.fetchList();
    await sleep(80);
    if (!(await waitFor(() => !rec.loading, 10000))) throw new Error('平台的阅卷记录取不回来');
  }
  // 平台的阅卷记录里，已阅一共多少份
  async function checkedTotal() {
    const rec = recordsDialog();
    if (!rec) throw new Error('找不到页面上的“阅卷记录”');
    rec.onlyUnchecked = false;
    rec.pageSize = 10;
    rec.pageNum = 1;
    await fetchRecords(rec);
    return Number(rec.total) || 0;
  }
  // 平台的阅卷记录里，已阅列表第 pos 份现在是多少分（记录是新的在前，先算它在第几页）
  async function platformScoreAt(pos) {
    const total = await checkedTotal();
    const rec = recordsDialog();
    rec.pageNum = Math.floor((total - pos) / 10) + 1;
    await fetchRecords(rec);
    const row = (rec.rows || []).find(r => Number(r.pageNum) === pos);
    return row ? Number(row.checkScore) : null;
  }
  // 找到这一份并跳过去：返回它在已阅列表里的位置，找不到返回 0
  async function locate(item) {
    const total = await checkedTotal();
    if (!total) throw new Error('平台的阅卷记录是空的');
    if (Number.isInteger(item.pos) && item.pos >= 1 && item.pos <= total) {   // 已经知道它是已阅列表里的第几份（助手改分名单里带着位置）：直接去，编号对上才算
      await openAt(item.pos);
      if (String(page.single().studentAnswer.id) === item.imageId) return item.pos;
    }
    const k = rc.order.indexOf(item.imageId);
    let guess = guessPosition(k, rc.order.length, total);
    const tried = new Set();
    for (let i = 0; i < 17; i++) {
      const pos = nextProbe(guess, total, tried);
      if (pos === null) break;
      tried.add(pos);
      await openAt(pos);
      const id = String(page.single().studentAnswer.id);
      if (id === item.imageId) return pos;
      const j = rc.order.indexOf(id);
      if (j >= 0 && k >= 0) guess = k + 1 + (pos - (j + 1)); // 看到的是日志里的另一份：用它校准，重新估一下
    }
    // 还没找到：平台可能把回评过的卷子挪到了已阅列表的最后，再看最后几份
    for (let pos = total; pos > Math.max(0, total - 6); pos--) {
      if (tried.has(pos)) continue;
      tried.add(pos);
      await openAt(pos);
      if (String(page.single().studentAnswer.id) === item.imageId) return pos;
    }
    return 0;
  }
  async function waitPlatformScore(pos, score, ms, step) {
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
  async function returnToUnchecked() { // 回评完回到没改完的那批（平台自己的"继续阅卷"）
    const rec = recordsDialog();
    if (!rec) return;
    await rec.goLastUnchecked();
    await waitFor(() => { const sp = page.single(); return !!(sp && !sp.loading && sp.studentAnswer && sp.studentAnswer.checkStatus === 0); }, 10000);
  }

  // 回评一份：返回 { state: 'done' | 'failed', note, score }
  async function recheckOne(item, auto, label) {
    const fail = note => ({ state: 'failed', note });
    let pos;
    try { pos = await locate(item); } catch (e) { return fail(e.message); }
    if (!pos) return fail('在平台的阅卷记录里没找到这一份（平台里的顺序和日志对不上）');
    if (rc.stop) return fail('已停止');
    const sp = page.single();
    if (String(sp.studentAnswer.id) !== item.imageId) return fail('页面上的卷子不是要回评的那一份，没有改');
    if (Math.abs(Number(sp.studentAnswer.checkScore) - Number(item.score)) < 1e-9) return { state: 'done', score: item.score, changed: false, note: '平台里已经是这个分数，不用再提交' };
    try { await fillScore(sp, item.score); } catch (e) { return fail(e.message); }
    if (auto) {
      rc.msg = `回评 ${label}：${CONFIG.AUTO_SUBMIT_DELAY_MS / 1000} 秒后提交 ${item.score} 分`;
      renderRecheck();
      await sleep(CONFIG.AUTO_SUBMIT_DELAY_MS);
      if (rc.stop) return fail('已停止');
      const sp3 = page.single();
      if (!sp3 || String(sp3.studentAnswer.id) !== item.imageId || page.score(sp3) !== String(item.score)) return fail('提交前页面上的卷子或分数变了，没有提交');
      const btn = page.submitBtn(sp3);
      if (!btn || btn.disabled || btn.classList.contains('is-disabled')) return fail('找不到可以点的“确认并下一个”按钮');
      btn.click(); // 点击会经过前面挂的监听，顺便把新分数记进日志
    } else {
      rc.msg = `回评 ${label}：已填好 ${item.score} 分，请核对后点页面上的“确认并下一个”`;
      renderRecheck();
      beep();
    }
    const ok = await waitPlatformScore(pos, item.score, auto ? 12000 : 15 * 60 * 1000, auto ? 800 : 2500);
    if (rc.stop) return fail('已停止');
    if (!ok) return fail(auto ? '提交后平台的阅卷记录里分数没有变' : '等了很久，平台里的分数还没变（没有点“确认并下一个”吗）');
    return { state: 'done', score: item.score, note: '' };
  }

  async function runRecheck() {
    if (rc.busy) return;
    if (state.running) { ui.alert('AI 阅卷正在运行：先点“暂停”，再开始回评'); return; }
    if (!page.single()) { ui.alert('没找到一份一份改的阅卷界面。请先进入这道题的阅卷页面，并把右上角的“N份/页”切换成“1份/页”'); return; }
    if (!recordsDialog()) { ui.alert('找不到页面上的“阅卷记录”，没法回评'); return; }
    if (!(await pingProxy())) { ui.alert('连不上本地转发程序：请先在「AI 阅卷助手」里启动「只有实验」的服务'); return; }
    if (panelStale) { ui.alert(STALE_MSG); return; }
    await refreshQueue();
    if (!rc.items.length) { ui.alert('回评队列是空的'); return; }
    ui.alert('');
    rc.busy = true;
    rc.stop = false;
    renderRecheck();
    const auto = state.mode === 'auto';
    const todo = rc.items.slice();
    let okN = 0, badN = 0;
    try {
      for (let i = 0; i < todo.length && !rc.stop; i++) {
        const item = todo[i], label = `${i + 1}/${todo.length}（进度 ${item.progress || '?'}）`;
        rc.msg = `回评 ${label}：正在找到这一份…`;
        renderRecheck();
        const res = await recheckOne(item, auto, label);
        if (res.state === 'failed' && res.note === '已停止') break;
        try { await rpc('recheck-result', { id: item.id, markAt: item.markAt, state: res.state, score: item.score, note: res.note }); } catch (e) { /* 转发程序没开：下次再报 */ }
        if (res.state === 'done') {
          okN++;
          if (res.changed !== false && !String(item.id).startsWith('regrade:')) upsertLog({ id: item.id, finalScore: item.score, recheck: { from: item.prev, to: item.score, at: nowStr() } });
        } else {
          badN++;
        }
      }
    } catch (e) {
      console.error(e);
      ui.alert('回评出错：' + e.message);
    } finally {
      try { await returnToUnchecked(); } catch (e) { /* 回不去就停在那儿，点页面上的"继续阅卷" */ }
      rc.busy = false;
      rc.msg = '';
      await refreshQueue();
      ui.alert(`回评结束：成功 ${okN} 份` + (badN ? `，失败 ${badN} 份（原因见软件「阅卷日志」里那一份的“人工审核”）` : '') + (rc.stop ? '（中途停止）' : '') + '。页面已回到没改完的那批，点“开始”接着 AI 阅卷');
      renderRecheck();
    }
  }

  function renderRecheck() {
    const n = rc.items.length;
    $('.a2g-recheck').classList.toggle('show', n > 0 || rc.busy);
    $('.a2g-rc-n').textContent = String(n);
    $('.a2g-rc-start').disabled = rc.busy || state.running || n === 0;
    $('.a2g-rc-stop').disabled = !rc.busy;
    $('.a2g-rc-msg').textContent = rc.msg || '';
  }
  { // AI 阅卷开始 / 暂停时，"开始回评"跟着变灰 / 可点
    const setRunning = ui.setRunning;
    ui.setRunning = on => { setRunning.call(ui, on); renderRecheck(); };
  }
  $('.a2g-rc-start').addEventListener('click', () => {
    try { audioCtx = audioCtx || new AudioContext(); audioCtx.resume(); } catch (e) { /* ignore */ }
    runRecheck();
  });
  $('.a2g-rc-stop').addEventListener('click', () => { rc.stop = true; rc.msg = '正在停止…'; renderRecheck(); });

  // ---------------- 采集你已经改过的卷子（给 AI 学你的给分规则用）----------------
  // 平台"阅卷记录"里你改过的每一份：跳过去，读出答题图的网址和你给的分，交给转发程序存到本地（原图 + 分数，不进日志）。
  // 只读：不改任何分数、不点提交；学生的姓名、学号不读。做完回到没改完的那批。要在"1份/页"下用（和回评一样靠平台自己的跳转）
  async function collectGraded() {
    if (rc.busy) return;
    if (state.running) { ui.alert('AI 阅卷正在运行：先点“暂停”，再采集'); return; }
    const sp0 = page.single();
    if (!sp0) { ui.alert('没找到一份一份改的阅卷界面。请先进入这道题的阅卷页面，并把右上角的“N份/页”切换成“1份/页”'); return; }
    if (!recordsDialog()) { ui.alert('找不到页面上的“阅卷记录”，没法采集'); return; }
    if (!(await pingProxy())) { ui.alert('连不上本地转发程序：请先在「AI 阅卷助手」里启动「只有实验」的服务'); return; }
    if (panelStale) { ui.alert(STALE_MSG); return; }
    const blockName = page.blockName(sp0);
    ui.alert('');
    rc.busy = true;
    rc.stop = false;
    renderRecheck();
    let okN = 0, badN = 0, total = 0;
    try {
      total = await checkedTotal();
      if (!total) { ui.alert('平台的阅卷记录是空的，没有可采集的'); return; }
      for (let pos = 1; pos <= total && !rc.stop; pos++) {
        rc.msg = `采集已改的卷子 ${pos}/${total}（成功 ${okN}${badN ? '，失败 ' + badN : ''}）`;
        renderRecheck();
        try {
          await openAt(pos);
          const sa = page.single().studentAnswer; // 只取编号、答题图、分数
          const urls = String(sa.userAnwerImages || '').split(/[,;\s]+/).filter(u => /^https?:\/\//.test(u));
          const r = await rpc('sample', { imageId: String(sa.id), block: blockName, pos, total, score: Number(sa.checkScore), images: urls });
          if (r && r.ok) okN++; else badN++;
        } catch (e) {
          badN++;
          console.warn('[只有实验AI阅卷]', '采集第', pos, '份失败：', e.message);
        }
      }
    } catch (e) {
      console.error(e);
      ui.alert('采集出错：' + e.message);
    } finally {
      try { await returnToUnchecked(); } catch (e) { /* 回不去就停在那儿，点页面上的"继续阅卷" */ }
      rc.busy = false;
      rc.msg = '';
      renderRecheck();
      if (total) ui.alert(`采集结束：存下了 ${okN} 份（原图 + 你给的分）` + (badN ? `，失败 ${badN} 份` : '') + (rc.stop ? '（中途停止）' : '') + '。页面已回到没改完的那批');
    }
  }
  $('.a2g-collect').addEventListener('click', () => { collectGraded(); });

  // ---------------- 采集还没改的卷子 / 按名单评分（有人替你改卷：把图交给他看，他定好分数，面板按名单提交）----------------
  // 平台不让直接跳到没改的卷子（阅卷记录里点没改的会跳回第 1 份），只能从第一份没改的开始，一份份点"下一页"（平台会问"本页有未阅试题，
  // 是否确认进入下一页"，点确认只是跳过这份、不会打分）。所以：
  //   采集：从第一份没改的开始，读出编号、位置和答题图网址存到本地，再点"下一页"+确认翻到下一份，共 n 份；做完回到第一份没改的。只读。
  //   评分：从第一份没改的开始，核对当前这份的编号在名单里，才填分、点"确认并下一个"（平台自动翻到下一份），一直做到当前这份不在名单里为止。
  async function manualGuard() {
    if (rc.busy) return null;
    if (state.running) { ui.alert('AI 阅卷正在运行：先点“暂停”'); return null; }
    const sp0 = page.single();
    if (!sp0) { ui.alert('没找到一份一份改的阅卷界面。请先进入这道题的阅卷页面，并把右上角的“N份/页”切换成“1份/页”'); return null; }
    if (!recordsDialog()) { ui.alert('找不到页面上的“阅卷记录”'); return null; }
    if (!(await pingProxy())) { ui.alert('连不上本地转发程序'); return null; }
    if (panelStale) { ui.alert(STALE_MSG); return null; }
    return sp0;
  }
  // 当前这份已经稳定显示出来了（加载完、有编号和答题图）
  const paperReady = () => { const sp = page.single(); return !!(sp && !sp.loading && !sp.submitting && (sp.studentAnswerList || []).length === 1 && sp.studentAnswer && sp.studentAnswer.id && sp.studentAnswer.userAnwerImages); };
  // 点"下一页"，平台问"本页有未阅试题…"就点确认；等翻到下一份
  // 平台弹出的确认框（“本页有未阅试题，是否确认进入下一页”之类）里的按钮
  const boxButton = re => [...document.querySelectorAll('.el-message-box__btns button')].find(b => visible(b) && re.test(b.textContent));
  const anyBox = () => [...document.querySelectorAll('.el-message-box__wrapper')].some(visible);
  async function goNextPaper(prevPos) {
    if (!page.nextPageBtn()) throw new Error('找不到“下一页”按钮');
    const t0 = Date.now();
    let clicks = 0, lastClick = 0;
    while (Date.now() - t0 < 30000) {
      const sp = page.single();
      if (sp && sp.currentPage !== prevPos) break;
      const ok = boxButton(/确\s*[认定]/);
      if (ok) { ok.click(); break; }
      // 点了"下一页"但页面没反应（平台有时正忙着，点击被吞掉）：隔 3 秒再点一次，最多 4 次；确认框开着的时候绝不再点（会叠出第二个框、一下翻两份）
      if (!anyBox() && clicks < 4 && Date.now() - lastClick > 3000) {
        const btn = page.nextPageBtn();
        if (btn) btn.click();
        clicks++;
        lastClick = Date.now();
      }
      await sleep(200);
    }
    const arrived = await waitFor(() => { const sp = page.single(); return paperReady() && sp.currentPage === prevPos + 1; }, 20000);
    if (!arrived) throw new Error('点了“下一页”，但没有翻到下一份');
    await sleep(300);
  }
  const dismissBox = () => { const c = boxButton(/取\s*消/); if (c) c.click(); };   // 出错停下时，别把确认框留在页面上
  async function collectNext(n) {
    const sp0 = await manualGuard();
    if (!sp0) return;
    const blockName = page.blockName(sp0);
    ui.alert('');
    rc.busy = true;
    rc.stop = false;
    renderRecheck();
    let okN = 0, badN = 0, first = 0, last = 0, why = '';
    try {
      await returnToUnchecked();   // 回到第一份没改的
      for (let i = 0; i < n && !rc.stop; i++) {
        if (!(await waitFor(paperReady, 10000))) throw new Error('这份没加载出来');
        const sp = page.single(), sa = sp.studentAnswer, pos = Number(sp.currentPage);
        if (sa.checkStatus !== 0) { ui.alert(`第 ${pos} 份已经改过了，没改的卷子到这里就没有了`); break; }
        first = first || pos;
        last = pos;
        rc.msg = `采集还没改的卷子 ${i + 1}/${n}（第 ${pos} 份，成功 ${okN}${badN ? '，失败 ' + badN : ''}）`;
        renderRecheck();
        const urls = String(sa.userAnwerImages || '').split(/[,;\s]+/).filter(u => /^https?:\/\//.test(u));
        try {
          const r = await rpc('paper', { imageId: String(sa.id), block: blockName, pos, total: Number(sp.totalPage) || 0, images: urls });
          if (r && r.ok) okN++; else badN++;
        } catch (e) { badN++; console.warn('[只有实验AI阅卷]', '采集第', pos, '份失败：', e.message); }
        if (i < n - 1) {
          if (pos >= (Number(sp.totalPage) || 0)) break;   // 已经是最后一份了
          await goNextPaper(pos);
        }
      }
    } catch (e) {
      console.error(e);
      why = e.message;
    } finally {
      dismissBox();
      try { await returnToUnchecked(); } catch (e) { /* 回不去就停在那儿 */ }
      rc.busy = false;
      rc.msg = '';
      renderRecheck();
      ui.alert(`采集结束：存下了第 ${first}~${last} 份里的 ${okN} 份` + (badN ? `，失败 ${badN} 份` : '') + (rc.stop ? '（中途停止）' : '') + (why ? '；中途出错：' + why : ''));
    }
  }
  async function applyList() {
    const sp0 = await manualGuard();
    if (!sp0) return;
    const blockName = page.blockName(sp0);
    const full = page.maxScore(sp0);
    ui.alert('');
    rc.busy = true;
    rc.stop = false;
    renderRecheck();
    let okN = 0, total = 0, why = '';
    try {
      const d = await rpc('scores', { block: blockName });
      const map = new Map((d.items || []).map(x => [String(x.imageId), x]));
      total = map.size;
      if (!total) { ui.alert('名单是空的（或者都已经做完了）'); return; }
      await returnToUnchecked();   // 从第一份没改的开始
      while (!rc.stop && map.size) {
        if (!(await waitFor(paperReady, 10000))) { why = '这份没加载出来'; break; }
        const sp = page.single(), sa = sp.studentAnswer, id = String(sa.id), pos = Number(sp.currentPage);
        const it = map.get(id);
        if (!it) { why = `当前这份（第 ${pos} 份）不在名单里`; break; }
        if (sa.checkStatus !== 0) { why = `第 ${pos} 份已经改过了`; break; }
        if (!(Number.isInteger(it.score) && it.score >= 0 && it.score <= full)) { why = `第 ${pos} 份的分数 ${it.score} 不在 0~${full} 之内`; break; }
        if (page.score(sp)) { why = `第 ${pos} 份打分框里已经有分了（${page.score(sp)}），没有覆盖`; break; }
        rc.msg = `按名单评分 ${okN + 1}/${total}（第 ${pos} 份 → ${it.score} 分）`;
        renderRecheck();
        await fillScore(sp, it.score);
        await sleep(CONFIG.AUTO_SUBMIT_DELAY_MS);
        const sp3 = page.single();
        if (!sp3 || String(sp3.studentAnswer.id) !== id || page.score(sp3) !== String(it.score)) { why = `第 ${pos} 份提交前卷子或分数变了，没有提交`; break; }
        const btn = page.submitBtn(sp3);
        if (!btn || btn.disabled || btn.classList.contains('is-disabled')) { why = '找不到可以点的“确认并下一个”'; break; }
        // 队列里最后一份：提交后没有"下一份"可翻，页面不会切走，改看阅卷记录里的已阅份数有没有 +1
        const isLast = pos >= (Number(sp3.totalPage) || 0);
        let before = null;
        if (isLast) { try { before = await checkedTotal(); } catch (e) { /* 取不到就按"页面要切走"判断 */ } }
        btn.click();   // 点击会经过前面挂的监听，顺便把提交的分数记进日志
        let changed = await waitFor(() => { const s = page.single(); return !s || s.loading || String(s.studentAnswer && s.studentAnswer.id) !== id; }, isLast && before !== null ? 6000 : 12000);
        if (!changed && isLast && before !== null) {
          await waitFor(() => { const s = page.single(); return !s || !s.submitting; }, 10000);
          for (let k = 0; k < 12 && !changed; k++) {
            try { changed = (await checkedTotal()) > before; } catch (e) { /* 再试 */ }
            if (!changed) await sleep(500);
          }
        }
        if (!changed) { why = `第 ${pos} 份点了提交，但页面没有切走（可能没提交成功）`; break; }
        okN++;
        map.delete(id);
        try { await rpc('scores-done', { imageId: id, score: it.score, pos }); } catch (e) { /* 转发程序没开：日志里也有 */ }
        await sleep(300);
      }
    } catch (e) {
      console.error(e);
      ui.alert('按名单评分出错：' + e.message);
      why = '出错：' + e.message;
    } finally {
      rc.busy = false;
      rc.msg = '';
      renderRecheck();
      if (total) ui.alert(`按名单评分结束：提交了 ${okN}/${total} 份` + (why ? '；停下的原因：' + why : '') + (rc.stop ? '（中途停止）' : ''));
    }
  }
  $('.a2g-collect-tail').addEventListener('click', () => { collectNext(Math.max(1, Math.min(200, Number($('.a2g-tail-n').value) || 30))); });
  $('.a2g-apply').addEventListener('click', () => { applyList(); });
  const rcTimer = setInterval(() => { if (!rc.busy) refreshQueue(); }, 8000);
  cleanup.push(() => clearInterval(rcTimer));
  refreshQueue();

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
  $('.a2g-start').addEventListener('click', () => {
    try { audioCtx = audioCtx || new AudioContext(); audioCtx.resume(); } catch (e) { /* ignore */ }
  });
  cleanup.push(() => { try { if (audioCtx) audioCtx.close(); } catch (e) { /* ignore */ } });

  // 只识别当前这份、不填分不提交（调试用：控制台运行 await __a2Grader.recognizeOnce()）
  async function recognizeOnce() {
    const sp = page.single();
    if (!sp) throw new Error('没找到“1份/页”的阅卷界面');
    const p = paperOf(sp);
    if (!p || p.loading) throw new Error('这份还没加载好');
    const name = page.blockName(sp);
    const block = CONFIG.BLOCKS[name];
    if (!block) throw new Error(`这道题“${name}”没有配置标准答案`);
    const t0 = Date.now();
    const res = await decide(name, block, p.urls, new AbortController().signal);
    const score = scoreOf(block, res.final);
    return { block: name, secs: Math.round((Date.now() - t0) / 1000), score, review: res.review, final: res.final, models: res.models };
  }

  function destroy() {
    pause();
    while (cleanup.length) { try { cleanup.pop()(); } catch (e) { /* ignore */ } }
    delete window.__a2Grader;
  }

  ui.renderLog();
  window.__a2Grader = { destroy, start, pause, state, CONFIG, get stale() { return panelStale; }, PANEL_VER, assist: setAssist,pingProxy, checkVersion, logs: () => logs, recognizeOnce, page, paperOf, judgeBlank, scoreOf, checkBlock, fillScore, decide, buildReadPrompt, buildRubricPrompt, parseResult, coerceResult, callModel, FormatError,
    recheck: { rc, nextProbe, guessPosition, locate, openAt, platformScoreAt, checkedTotal, recheckOne, runRecheck, returnToUnchecked, refreshQueue, recordsDialog, collectGraded, collectNext, applyList, goNextPaper } };
  console.log('[只有实验AI阅卷] 已加载。页面左下角是控制面板；卸载请运行 __a2Grader.destroy()');
})();
