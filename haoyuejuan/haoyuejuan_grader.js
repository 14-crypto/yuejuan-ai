/*
 * 阅小二（haoyuejuan.com）作文 AI 阅卷助手 —— 语文 23 写作（满分 60）
 *
 * 用法：
 *   1. 双击 start_haoyuejuan_proxy.bat 启动本地转发程序，改卷期间窗口别关。
 *   2. 打开阅小二的阅卷页面（23写作），按 F12 → 控制台（Console），粘贴下面这一行后回车：
 *        (d=>{const s=d.createElement('script');s.src='http://127.0.0.1:8767/grader.js?'+Date.now();d.body.appendChild(s)})(document)
 *      Edge 第一次会问"是否允许访问本地网络上的设备"，点允许。刷新页面后要重新执行这一步。
 *   3. 页面左下角出现"阅小二作文 AI 阅卷"面板，选好模式，点"开始"；随时可以点"暂停"。
 *
 * 换题目或评分细则时只需要改下面 CONFIG 里的 TOPIC / RUBRIC / LEVELS / SAMPLES。
 */
(() => {
  'use strict';

  // ============================ 配置 ============================
  const CONFIG = {
    PROXY: 'http://127.0.0.1:8767',
    BLOCK: '23写作',  // 只在这道题上运行（页面顶部显示的题名）
    FULL: 60,         // 满分；分数只能是整数（平台步长 1 分）
    // 评分用的模型。id 要和转发程序 haoyuejuan_proxy.py 里 MODELS 的名字一样；params 是发给这个模型的额外参数。
    // 放两个模型时：两边都给出分数就取平均；相差 REVIEW_GAP 分以上（或者有一个出错）就停下来等你审核
    MODELS: [
      // DeepSeek 先"思考"再输出：作文要整篇抄一遍再评分，max_tokens 给足，不然思考完答案就被截掉了
      { id: 'deepseek-v4.1-flash', label: 'DeepSeek', params: { temperature: 0, max_tokens: 16000 } },
    ],
    REVIEW_GAP: 6,
    X_SPLIT: 1,       // 每张答题图横着切成几条再发给模型（字太小认不清时改成 2）
    PREFETCH: 1,      // 你看当前这篇时，提前让 AI 评后面几篇（平台已经预加载好的），0 = 不提前
    TRANSCRIBE: true, // 让模型先把全文抄一遍再评分（逼它真的读完；审阅页能看到它读成了什么，字数也按抄的算）
    BEEP_ON_REVIEW: true,
    AUTO_SUBMIT_DELAY_MS: 2000,   // 全自动：填好分后停多久再提交，方便你看一眼
    NEXT_PAPER_TIMEOUT_MS: 20000, // 全自动：提交后最多等多久切到下一篇
    REQUEST_TIMEOUT_MS: 300000,   // 单次调用模型的超时

    // 作文题目和审题要点（据《26秋10月高一自主练习作文评分细则》的审题指导整理）。空着不能开始
    TOPIC: `题目：以“这，才是青春的模样”为题，写一篇记叙文（不少于 800 字）。
材料由三层构成：
第一层：课文引述——青春的多元内涵。《沁园春·长沙》“同学少年，风华正茂”：理想、意气、胸怀天下；《红烛》“莫问收获，但问耕耘”：奉献、燃烧、默默付出；《峨日朵雪峰之侧》“小心地探出前额”：攀登、坚韧、卑微中的不屈。
第二层：拓展延伸——青春的多彩形态。材料列举了闻一多的担当、毛泽东的胸怀，并指出青春也可以是“平凡日子里一次倔强的坚持、一回温暖的伸手、一段沉默的跋涉”，把“青春”从伟人叙事拉向日常叙事。
第三层：写作指向——从“他者”回到“自我”。“或许是你自己，或许是你身边的人”：必须写真实、具体、可感的人与事，不能通篇空谈道理或堆砌名人素材。

【阅卷组的审题指导】
标题“这，才是青春的模样”包含三个关键信息：
1.“这”——要求指向一个具体的、已发生的场景或事件，不能泛泛而谈，文章必须呈现一个“定格画面”，让读者看到青春的具体形态。
2.“才是”——含有对比、辨正的意味，暗示“这”之前可能存在误解、偏见或迷茫，经过某个事件后有了新的认识，是文章“转折”与“升华”的发力点。
3.“青春的模样”——“模样”即可视化的形态，要通过外貌、神态、动作、场景等细节描写，让“青春”变得可感可触，而非抽象概念。
文体要求：必须是记叙文。以记叙为主要表达方式，情节完整（起因—经过—结果）；有具体的场景描写和人物刻画；有细节（动作、语言、神态、心理、环境）；议论抒情为辅，起画龙点睛作用，不可喧宾夺主。
高分作文关键要素：“这”要具体（有一个核心场景或事件）；“才”要有转折（写出从“不觉得”到“恍然明白”的认知变化）；细节要传神；课文要化用（不是贴标签，而是让课文精神自然融入叙事肌理）；情感要真诚（不刻意拔高，不煽情）；结尾要升华（用精当的议论抒情点出“青春模样”的深意，但不宜过长）。
评价标准：核心要求是记叙文，有具体场景/事件，把“这”定格在某一天、某一次比赛、某一场大雨中；标题的“才”是得分点，写出认知的“反转”，有反差才有深度；“青春模样”需具象化，多用描写（动作、神态、环境）塑造人物，细节生动传神。`,

    // 评分细则（发给模型）：分类表 + 其他规则，照细则原文
    RUBRIC: `本题满分 60 分，按类别评分：先判断整篇属于哪一类，再在这一类的分数段内给分。内容、表达、发展等级三项的描述用来帮助判断类别。
【一类文一档】54—60 分
内容（20—25 分）：紧扣“这才是青春的模样”题意，中心突出；选取真实、具体、典型的自身或身边人经历；事件完整，场景集中，细节丰富传神；能自然关联课文精神（如理想、奉献、坚韧），但非生硬贴标签；情感真挚，有打动人心之处。
表达（20—25 分）：记叙文文体特征鲜明，以记叙为主；情节有波澜，有“认知转变”的过程；人物刻画生动，有动作、语言、神态、心理等多角度描写；环境描写烘托氛围；语言流畅有表现力，议论抒情精当。
发展等级（14—15 分）：立意深刻，能透过具体事件提炼出对青春本质的独特理解；构思巧妙，如运用对比、悬念、以小见大等手法；有文采，语言富有个性化表达。
【一类文二档】48—53 分
内容（16—19 分）：符合题意，中心明确；有具体事件，有典型性；有细节，但不够丰富细腻；能联系课文；情感真实自然，有一定的感染力。
表达（16—19 分）：记叙文文体特征鲜明；情节完整，有波澜；有人物多角度描写，但不够细腻；语言通顺流畅，议论抒情恰当。
发展等级（10—13 分）：立意明确，有一定思考；结构完整，但构思较平；语言自然流畅。
【二类卷】42—47 分（二类一档 45—47，二类二档 42—44）
内容（12—15 分）：符合题意，中心明确；有具体事件，但典型性一般或素材陈旧；以概述代替叙事；能联系课文，但关联较浅；情感真实，感染力不够。
表达（12—15 分）：有记叙文文体特征，情节基本完整但逻辑不清；人物形象模糊；语言基本通顺但平淡。议论抒情基本恰当。
发展等级（8—9 分）：立意一般，无深入思考；结构较平实。语言准确自然。
【三类卷】36—41 分
内容（8—11 分）：偏离题意，未写“青春”或未体现“模样”；无具体事件，通篇抒情议论，情感较空泛。不关联课文。
表达（8—11 分）：记叙文特征不鲜明，有写成议论文或散文倾向；结构较混乱；语病较多。
发展等级（5—7 分）：无立意深度；无构思；语言贫乏。
【四类卷】35 分以下：严重偏离题意、文体完全不符、字数严重不足、抄袭套作。
【其他】
1. 写满 600 字且结构完整的作文才可以按常规评分。
2. 500—590 字评 25—35 分；300—500 字评 16—24 分；300 字以内的，加标题 2 分，不超 15 分。
3. 文章结构完整，够 600 字，少于 800 字的，每少 50 个字扣 1 分。
4. 缺标题扣 2 分，有标题但另拟题的不给分。
5. 套作的文章不能超过 38 分。
6. 抄袭作文材料、本试卷阅读材料或其他文字的，如有自己的议论的文章，扣除所抄内容，按所写的行数评分，两行 1 分，加标题 2 分。完全照抄本试卷阅读材料或其他文字的，按抄袭评分，5 分以下。
7. 错别字每 1 个扣 1 分，最多扣 5 分，重复不计。标点错误较多者酌情扣 1—2 分。`,

    // 类别和分数段（和 RUBRIC 一致）。模型先定类别，再在分数段里给基准分 base；base 超出分数段时按分数段截断
    LEVELS: [
      { name: '一类一档', min: 54, max: 60 },
      { name: '一类二档', min: 48, max: 53 },
      { name: '二类卷', min: 42, max: 47 },
      { name: '三类卷', min: 36, max: 41 },
      { name: '四类卷', min: 0, max: 35 },
    ],
    // 内容、表达、发展三项：模型各判一个档次和分数，只用来说明理由，不相加（细则里三项分数段加起来和总分对不上）
    PARTS: ['内容', '表达', '发展'],
    // 字数：转发程序按答题卡格子数"写到第几格"（和老师看格子旁 ▲ 标记一个数法，标题行、段末空格都算）；数不了才用 AI 抄写的字数。
    //   够 full 字不扣；normal～full 之间每少 per 个字扣 1 分，不满 per 也扣 1 分（老师定的：差 13 字扣 1 分，差 60 字扣 2 分）；
    //   没写完的照常按内容评分、照样扣字数分（老师定的）；
    //   不到 normal 字的按细则第 2 条的分数段：short 里每项是 [从多少字起, 最低分, 最高分]（500—599 字 25—35 分，300—499 字 16—24 分，300 字以内最多 15 分）
    //   不到 full 字的最高 belowFullCap 分（老师："字数不够 800 不能超过 42 分"）
    WORDS: { full: 800, normal: 600, per: 50, belowFullCap: 42, short: [[500, 25, 35], [300, 16, 24], [0, 0, 15]] },
    // 本次阅卷老师定的给分尺度（10-22 老师复核前 20 份后定的，以这个为准）。
    // 之前按细则样卷总结的尺度（好的记叙文给 48 以上）比老师实际给分高，已经不用
    SCALE: `写够 800 字、立意没有偏的作文，基本在 44 分左右，再看选取的事例和写法上下调。老师复核过的作文里，大约三分之一给了 46—47 分，三分之一 44—45 分，其余 42—43 分或更低，所以不要都给 44，要按下面的标准拉开：
- 46—47 分：主体事件完整具体，转变或受启发的过程写得清楚；或者选材有新意；或者能化用课文、选的事例都紧扣主题。有点小毛病（转变稍显突然、事例略普通、语言有小瑕疵）也照样给 46—47。
- 44—45 分：符合题意、有具体事件，但事例老套、立意普通、无功无过。
- 42—43 分：事件单薄（转变只靠一次聊天、一句话）、事件混乱、叙述不清、口语化表达多。
- 48 分以上很少：立意深刻、细节传神、构思巧妙都出众的才给。
- 没写完、结构不完整的 40 分左右；偏离题意、没有具体事件、写成议论文或散文的 36—41 分；符合题意的尽量不低于 40 分。
字迹潦草、涂改多不多，在 handwriting、erasures 里如实写，程序会统一加减，基准分里不要算卷面。`,
    // 卷面加减（老师定的）：字体优美 +1，字迹潦草 −1，涂改多 −1；合计在 −2～+1 之间
    NEATNESS: { beautiful: 1, messy: -1, erasures: -1, min: -2, max: 1 },
    TYPO_MAX: 1,           // 错别字最多扣几分（细则写 5，老师说"错别字不用太过于计较"：只有明显错字很多时扣 1 分）
    PUNCT_MAX: 1,          // 标点最多扣几分（老师没提标点，从轻）
    ON_TOPIC_FLOOR: 40,    // 基准分 ≥ 40（符合题意）的，错别字、标点、卷面这些小扣分不会把它扣到 40 以下（老师："符合题意尽量给 40 分以上"）
    UNFINISHED_CAP: 40,    // 没写完、结构不完整的最高 40 分（老师："结构不完整，应得 40 左右"）
    SAMPLES_IN_PROMPT: false, // 细则样卷的分数（53、50…）比老师实际给分高，放进提示词会把分拉高，先不放
    // 阅卷组的样卷（细则里的 5 篇和点评），放进提示词帮模型把握尺度。text 是样卷全文（可选）
    SAMPLES: [
      { score: 53, level: '一类二档', comment: '内容与立意：非常经典的校园叙事——害怕800米长跑，经过挣扎与练习，在比赛中摔倒但坚持跑完。素材虽然有些陈旧，但完全符合记叙文的标准，情节完整。表达与细节：心理描写极其细腻真实，“体育老师的哨声如雷般劈在所有女生心里”“腿软像踩在棉花上”“大脑一片空白”等将恐惧感写得入木三分；比赛中“摔倒”的意外设计让“坚持”的主题落地，有波澜。不足：素材过于大众化，缺乏新意；结尾的议论抒情情感较平实。' },
      { score: 50, level: '一类二档', comment: '内容与立意：以班长为核心人物，通过“带头打扫废弃教室”和“关心低血糖同学”两件事，刻画了一个默默奉献、关爱他人的青春榜样，切合“平凡日子里一回温暖的伸手”。表达与细节：细节描写较为出色，废弃教室的环境描写烘托了劳动的不易，班长“抱着破旧工具跑来”“汗水如雨般往下流”生动传神，画面感强。不足：结构上是两个事件的拼接；开头提及的课文素材在后文没有自然呼应，只是贴标签；缺少“我”的个人反思与成长，“才”的体现稍显不足，结尾直接拔高。' },
      { score: 46, level: '二类一档', comment: '内容与立意：写“我”从迷茫无目标，到受同桌感染开始奋斗，并参与历史演讲活动，立意积极向上。表达与细节：有叙事脉络，同桌的细节为“我”的转变提供了合理契机；但后半段“讲解员”的经历写得过于简略，与前半段“学习上的奋斗”连接生硬，像两个独立的故事。不足：叙事重心不够突出，对“我”如何转变、如何克服困难描写太少，多为概括性语言；缺少个人反思与成长；议论部分略显空洞。' },
      { score: 43, level: '二类二档', comment: '内容与立意：通过“排球比赛”“800米测试”“同学互助”三个片段诠释青春，扣题较准，但属于“并列式”结构，缺乏一个核心的、贯穿始终的具体事件，标题中的“这”被分散成三个，“模样”不够聚焦。表达与细节：细节描写尚可，但第三个事件略显单薄，像硬凑上去的。不足：更像叙事散文而非标准记叙文；开头和结尾的议论略显套话化；没有体现“才”字要求的认知转折。' },
      { score: 40, level: '三类卷', comment: '内容与立意：试图探讨青春的多元形态，提到打扫卫生、足球赛等，但最大问题是严重偏题——写成了纯议论性的散文，没有“具体场景或事件”，全是宏大叙事和空泛的抒情。表达与细节：语言流畅，甚至词藻华丽，但缺乏记叙文需要的真实细节，人物模糊，事件概括。不足：文体不符，全是“我们”“青年人”的群像口号，没有“我”或某个具体的人的切实经历。' },
    ],
  };

  // 提示词里的引号一律用中文引号“”：模型会照着用，英文双引号会把它输出的 JSON 弄坏
  function buildPrompt(nImages) {
    const W = CONFIG.WORDS;
    const example = {
      title: '作文标题（没写标题就填空字符串）',
      handwriting: '工整',
      erasures: '少',
      finished: true,
      genre: '记叙文',
      parts: CONFIG.PARTS.map(n => ({ name: n, level: '二类卷', score: 13, note: '一句话理由' })),
      level: '二类卷',
      base: 45,
      deduct: [{ item: '错别字', points: 1, note: '“已经”写成“以经”' }],
      score: 44,
      typos: ['以经→已经'],
      abnormal: '',
      comment: '60 字以内的评语：主要优点和主要不足',
    };
    const samples = (CONFIG.SAMPLES_IN_PROMPT ? CONFIG.SAMPLES || [] : []).map(s => `- ${s.score} 分（${s.level}）：${s.comment}${s.text ? `\n  【样卷全文】${s.text}` : ''}`).join('\n');
    return `你是一位经验丰富的高中语文阅卷老师，正在参加高一作文网上阅卷。图片是一名学生的作文答题卡，一共 ${nImages} 张，按顺序拼起来是一篇完整的作文（先看第 1 张，从上到下，再接着看下一张）。

【作文题目】
${CONFIG.TOPIC}

【评分细则】
${CONFIG.RUBRIC}
${CONFIG.SCALE ? `
【本次阅卷的给分尺度（阅卷老师定的，和细则不一致的地方以这个为准）】
${CONFIG.SCALE}
` : ''}${samples ? `
【阅卷组的样卷评分】用来把握分数尺度：
${samples}
` : ''}
【你要做的事】
${CONFIG.TRANSCRIBE ? `第一步：通读全文，把学生写的作文照原样抄下来（标题单独一行写在最前面）。错别字照原样抄，不要改正；被划掉、涂黑的字不抄；看不清的字用 □ 代替；分段照原文分段。
第二步：` : ''}对照评分细则评分：
1. 先看文体是不是记叙文、有没有具体的场景或事件、有没有写完（结尾是否完整），finished 填有没有写完。
2. ${CONFIG.PARTS.join('、')}三项，各自判断落在哪一类、在那一类的分数段里给个分，写一句理由（这三项只用来说明理由，不相加）。
3. 综合判断整篇属于哪一类（${CONFIG.LEVELS.map(l => `${l.name} ${l.min}—${l.max}`).join('、')}），在这一类的分数段里给一个基准分 base（不含扣分）。
4. 按细则“其他”里的规则在 deduct 里列出扣分：缺标题或另拟题目扣 2 分；错别字不要太计较，一般不扣，只有明显写错的字很多（5 个以上）时扣 ${CONFIG.TYPO_MAX} 分，typos 里照样列出你看到的错别字；标点错误特别多时扣 ${CONFIG.PUNCT_MAX} 分；套作的总分不超过 38 分。字数不足、没写完的扣分和封顶，以及卷面加减，都由程序处理，你不要扣字数和卷面的分。
5. 卷面：handwriting 填字迹是“优美”“工整”“一般”还是“潦草”；erasures 填涂改是“多”“少”还是“无”。
6. 总分 score = base 减去 deduct 里的扣分，是 0 到 ${CONFIG.FULL} 之间的整数。
写得很少（明显不到 ${W.normal} 字）、空白、大段抄写题目材料或阅读材料、字迹无法辨认、明显不是这道题的作文时，在 abnormal 里写明是哪种情况；正常的作文（包括只是没写完、不足 ${W.full} 字的）abnormal 填空字符串。
图上可能有红色的阅卷痕迹，不用管。

【输出格式】${CONFIG.TRANSCRIBE ? `
先输出一行“【全文】”，下面是你抄的全文；
然后输出一行“【评分】”，下面只写一个 JSON 对象，不要再写别的文字。JSON 的格式：` : `只输出一个 JSON 对象，不要输出任何其他文字。格式：`}
${JSON.stringify(example)}
JSON 字符串里需要引号时用中文引号“”，不要用英文双引号。parts 里的 name 照上面原样写；level 写 ${CONFIG.LEVELS.map(l => `“${l.name}”`).join('、')} 之一。`;
  }
  // ==============================================================

  // 重复加载时先卸载旧的
  if (window.__hyGrader) { try { window.__hyGrader.destroy(); } catch (e) { console.warn(e); } }

  const TAG = '[阅小二AI阅卷]';
  const LOG_KEY = 'hyGrader.log.v1';
  const UI_KEY = 'hyGrader.ui.v1';
  const cleanup = [];
  // 等待用 Worker 计时：阅卷页面在后台时，浏览器会把页面里的 setTimeout 拖慢（最少 1 秒，久了一分钟才跑一次），
  // Worker 里的计时不受影响。开不了 Worker 就用普通的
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
  const isNum = v => typeof v === 'number' && isFinite(v);

  // ---------------- 页面元素 ----------------
  const page = {
    header: () => document.querySelector('header.header'),
    blockName() {
      const e = document.querySelector('header.header .queTitle');
      return e ? e.textContent.trim() : '';
    },
    secret() {
      const h = page.header();
      const m = h && h.textContent.match(/密号[:：]\s*(\d+)/);
      return m ? m[1] : '';
    },
    progress() { // 顶部"正在评卷：x / 效率优先"
      const e = document.querySelector('header.header .headerType');
      return e ? e.textContent.replace(/\s+/g, ' ').trim() : '';
    },
    // 当前这篇在没有 hideBox 的 .outBox 里；带 hideBox 的是平台预加载好的后面几篇
    boxes: () => [...document.querySelectorAll('.outBox')],
    currentBox: () => page.boxes().find(b => !b.classList.contains('hideBox')) || null,
    input: () => document.querySelector('#inputOne') || document.querySelector('.cardCompute input.el-input__inner'),
    score: () => ((page.input() || {}).value || '').trim(),
    submitBtn: () => document.querySelector('.cardCompute button.btnSubmit')
      || [...document.querySelectorAll('button')].find(b => /提交得分/.test(b.textContent)),
    switchOn(re) {
      const s = [...document.querySelectorAll('.cardCompute .el-switch')].find(x => re.test(x.parentElement ? x.parentElement.textContent : ''));
      return !!(s && s.classList.contains('is-checked'));
    },
    autoSubmitOn: () => page.switchOn(/自动提交/),
    // 回评模式：页头显示"正在回评"，给分板上有"取消回评"
    inReview() {
      const h = page.header();
      return !!(h && /正在回评/.test(h.textContent));
    },
    cancelReviewBtn: () => [...document.querySelectorAll('.giveHandleCard button')].find(b => /取消回评/.test(b.textContent)),
    historyBtn: () => document.querySelector('header.header .btnPjls')
      || [...document.querySelectorAll('header.header *')].find(e => e.childElementCount === 0 && e.textContent.trim() === '评卷历史'),
    historyDialog: () => [...document.querySelectorAll('.el-dialog')].find(e => visible(e) && /评卷历史/.test(e.textContent)),
    fullScore() {
      const c = document.querySelector('.giveHandleCard');
      const m = c && c.textContent.replace(/\s+/g, '').match(/满分(\d+)分/);
      return m ? Number(m[1]) : null;
    },
    toasts: () => [...document.querySelectorAll('.el-message, .el-message-box__message, .el-notification__content')]
      .filter(visible).map(n => n.textContent.trim()).filter(Boolean),
  };

  // 一张答题图的指纹：文件路径 + 裁剪区域（签名、过期时间每次都变，不能算进去）
  function imgSig(src) {
    try {
      const u = new URL(src);
      return u.pathname + '#' + (u.searchParams.get('x-oss-process') || '');
    } catch (e) { return src; }
  }
  // 一个 .outBox 里的作文：urls（交给转发程序下载）、sig（认是不是同一篇）、loading（图还没加载好）
  function boxPaper(box) {
    const imgs = box ? [...box.querySelectorAll('.imgSection img')] : [];
    const urls = imgs.map(i => i.src).filter(s => /^https?:/.test(s));
    if (!urls.length) return null;
    let sheet = '';
    try { sheet = decodeURIComponent(new URL(urls[0]).pathname).split('/').pop().replace(/\.\w+$/, ''); } catch (e) { /* ignore */ }
    return {
      urls, sheet, sig: urls.map(imgSig).join(','),
      loading: urls.length !== imgs.length || imgs.some(i => !i.complete || !i.naturalWidth),
    };
  }
  // 当前页面上这篇：再加上密号
  function currentPaper() {
    const p = boxPaper(page.currentBox());
    if (!p) return null;
    p.secret = page.secret();
    if (!p.secret) p.loading = true;
    p.key = p.secret + '|' + p.sig;
    p.id = `${page.blockName()}|${p.secret}`;
    return p;
  }

  // ---------------- 调模型 ----------------
  // 模型输出：【全文】抄写 + 【评分】JSON。JSON 不合法时按字段名抠
  function looseParse(raw) {
    const str = key => { const m = new RegExp(`"${key}"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)"`).exec(raw); return m ? m[1].replace(/\\(.)/g, '$1') : undefined; };
    const n = key => { const m = new RegExp(`"${key}"\\s*:\\s*(-?\\d+(?:\\.\\d+)?)`).exec(raw); return m ? Number(m[1]) : undefined; };
    const b = key => { const m = new RegExp(`"${key}"\\s*:\\s*(true|false)`).exec(raw); return m ? m[1] === 'true' : undefined; };
    // level、score 在 parts 里每项也有：最外层的写在 parts 后面，取最后一个
    const last = re => { const all = [...raw.matchAll(re)]; return all.length ? all[all.length - 1][1] : undefined; };
    const sc = last(/"score"\s*:\s*(-?\d+(?:\.\d+)?)/g);
    const o = {
      title: str('title'), genre: str('genre'), abnormal: str('abnormal'), comment: str('comment'), finished: b('finished'), base: n('base'),
      score: sc === undefined ? undefined : Number(sc), level: last(/"level"\s*:\s*"([^"]*)"/g),
    };
    o.parts = [...raw.matchAll(/\{\s*"name"\s*:\s*"([^"]*)"\s*,\s*"level"\s*:\s*"([^"]*)"\s*,\s*"score"\s*:\s*(-?\d+(?:\.\d+)?)/g)]
      .map(m => ({ name: m[1], level: m[2], score: Number(m[3]) }));
    o.deduct = [...raw.matchAll(/\{\s*"item"\s*:\s*"([^"]*)"\s*,\s*"points"\s*:\s*(-?\d+(?:\.\d+)?)/g)].map(m => ({ item: m[1], points: Number(m[2]) }));
    const ty = /"typos"\s*:\s*\[([^\]]*)\]/.exec(raw);
    o.typos = ty ? [...ty[1].matchAll(/"((?:[^"\\]|\\.)*)"/g)].map(m => m[1]) : [];
    return o;
  }
  // 抄的全文按作文的算法数字数：汉字、标点、字母数字都算，空白不算；第一行是标题就不算
  function countWords(text, title) {
    const lines = String(text || '').split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    const strip = s => s.replace(/[\s《》【】（）()“”"'：:]/g, '');
    const hasTitle = lines.length > 1 && title && strip(lines[0]) === strip(title);
    return (hasTitle ? lines.slice(1) : lines).join('').replace(/\s+/g, '').length;
  }
  // 模型写的类别名对到 CONFIG.LEVELS 上（"一类文二档""二类一档""三类"这些写法都认）
  function levelOf(s) {
    const t = String(s || '').replace(/\s+/g, '');
    if (!t) return null;
    const exact = CONFIG.LEVELS.find(l => l.name === t);
    if (exact) return exact;
    const cls = (t.match(/([一二三四五])类/) || [])[1];
    if (!cls) return null;
    const same = CONFIG.LEVELS.filter(l => l.name.includes(cls + '类'));
    if (same.length <= 1) return same[0] || null;
    const tier = (t.match(/([一二三])档/) || [])[1];
    return same.find(l => tier && l.name.includes(tier + '档')) || null; // 一类没说哪一档：按基准分找
  }
  // 解析模型输出并按细则算分：总分 = 基准分（截在类别的分数段里）− 模型列的扣分（错别字最多 5、标点最多 2、标题最多 2）− 程序算的字数扣分。
  // flags：要你审核的原因（没写完、不到 600 字、模型认为异常）
  function parseResult(content, extra) {
    let text = '', jsonPart = content;
    const k = content.search(/【评分】/);
    if (k >= 0) {
      text = content.slice(0, k).replace(/^[\s\S]*?【全文】/, '').trim();
      jsonPart = content.slice(k);
    }
    const s = jsonPart.indexOf('{'), e = jsonPart.lastIndexOf('}');
    if (s < 0 || e <= s) throw new Error('模型没有按格式返回：' + content.slice(-120));
    const raw = jsonPart.slice(s, e + 1);
    let o;
    try { o = JSON.parse(raw); } catch (err) { o = looseParse(raw); }
    const num = v => (v === null || v === undefined || v === '' || !isNum(Number(v)) ? null : Number(v));
    if (!o || (num(o.base) === null && num(o.score) === null)) throw new Error('模型没给出分数：' + raw.slice(0, 120));
    const W = CONFIG.WORDS;
    const r = {
      title: String(o.title ?? '').trim(),
      finished: !(o.finished === false || o.finished === 'false'),
      genre: String(o.genre ?? '').trim(),
      typos: Array.isArray(o.typos) ? o.typos.map(String).filter(Boolean).slice(0, 15) : [],
      abnormal: String(o.abnormal ?? '').trim(),
      level: '', base: null, parts: [], deduct: [], score: null,
      comment: String(o.comment ?? '').trim(),
      text, textWords: null, words: null, wordsBy: '', note: '', flags: [],
    };
    if (/^(无|没有|正常|否|none|null)$/i.test(r.abnormal)) r.abnormal = '';
    r.textWords = text ? countWords(text, r.title) : null;
    const notes = [];
    r.parts = (Array.isArray(o.parts) ? o.parts : []).filter(p => p && p.name)
      .map(p => ({ name: String(p.name).trim(), level: String(p.level ?? '').trim(), score: num(p.score), note: String(p.note ?? '').trim() }));

    // 模型列的扣分：字数的不要（程序按抄写算）；错别字合计最多 5 分、标点最多 2 分、标题最多 2 分
    const caps = [[/错别字/, CONFIG.TYPO_MAX], [/标点/, CONFIG.PUNCT_MAX], [/标题/, 2]];
    const used = caps.map(() => 0);
    for (const d of Array.isArray(o.deduct) ? o.deduct : []) {
      const pts = d ? num(d.points) : null;
      if (!pts || pts <= 0) continue;
      const item = String(d.item ?? '').trim(), note = String(d.note ?? '').trim();
      if (/字数/.test(item)) { notes.push('模型自己扣的字数分没算（字数由程序按答题卡格子算）'); continue; }
      if (/卷面|字迹|书写|涂改/.test(item)) continue; // 卷面由程序按 handwriting / erasures 统一加减
      const ci = caps.findIndex(([re]) => re.test(item));
      let p = pts;
      if (ci >= 0) {
        p = Math.min(pts, caps[ci][1] - used[ci]);
        if (p < pts) notes.push(`${item}扣分超过上限 ${caps[ci][1]} 分，按上限算`);
        used[ci] += Math.max(0, p);
      }
      if (p > 0) r.deduct.push({ item, points: p, note });
    }
    const modelDeduct = r.deduct.reduce((a, d) => a + d.points, 0);

    // 类别 + 基准分
    let base = num(o.base);
    if (base === null) base = num(o.score) + modelDeduct; // 没给基准分：由总分倒推
    const lv = levelOf(o.level) || CONFIG.LEVELS.find(l => base >= l.min && base <= l.max) || null;
    r.level = lv ? lv.name : String(o.level ?? '').trim();
    if (lv && (base < lv.min || base > lv.max)) {
      notes.push(`基准分 ${base} 不在${lv.name}的分数段 ${lv.min}—${lv.max} 里，按分数段截断`);
      base = Math.min(lv.max, Math.max(lv.min, base));
    }
    r.base = Math.round(base);
    const ms = num(o.score);
    if (ms !== null && Math.round(ms) !== r.base - modelDeduct) notes.push(`模型给的总分 ${ms} 和“基准分 − 扣分”${r.base - modelDeduct} 不一致，按后者`);

    // 空白卷（老师定的：直接 0 分，不用审核）：格子里一个字都没有，或者模型说空白/未作答；两种情况都要 AI 抄出来不到 50 字
    // （空白卷它一般会写一句"（空白）"之类的说明）
    const gridRaw = extra && isNum(extra.gridWords) ? extra.gridWords : null;
    const saysBlank = /空白|未作答|没有作答|没作答|无.{0,8}(手写|内容|作答|文字)|一字未写|只字未写/.test(r.abnormal);
    if ((gridRaw === 0 || saysBlank) && (r.textWords === null || r.textWords < 50)) {
      r.blank = true;
      r.words = gridRaw === 0 ? 0 : r.textWords;
      r.wordsBy = gridRaw === 0 ? '格子' : '抄写';
      r.deduct = [];
      r.score = 0;
      r.note = '空白卷，按 0 分';
      return r;
    }
    // 字数：优先用转发程序按格子数的"写到第几格"（和格子旁的 ▲ 标记一个数法）；数不了才用 AI 抄写的字数。
    // 两种数法对不上（正常作文"抄写字数 ÷ 格子数"在 0.80～0.97，104 篇实测）时，多半是格子数错了（印刷标记、边框、学生画的横线干扰），
    // 按老师说的直接用 AI 抄写的字数，不用停下来审核
    let grid = gridRaw !== null && gridRaw > 0 ? gridRaw : null;
    if (grid !== null && r.textWords !== null && (r.textWords < 0.75 * grid || r.textWords > 1.05 * grid)) {
      notes.push(`格子数写到约 ${grid} 字，和 AI 抄出的 ${r.textWords} 字对不上，按抄写的字数算`);
      grid = null;
    }
    r.words = grid !== null ? grid : r.textWords;
    r.wordsBy = grid !== null ? '格子' : '抄写';
    // 卷面（老师定的）：字体优美 +1，潦草 −1，涂改多 −1
    const N = CONFIG.NEATNESS;
    r.handwriting = String(o.handwriting ?? '').trim();
    r.erasures = String(o.erasures ?? '').trim();
    let neat = 0;
    if (/优美|漂亮|美观|秀丽/.test(r.handwriting)) neat += N.beautiful;
    if (/潦草|凌乱|难认|难辨/.test(r.handwriting)) neat += N.messy;
    if (/多/.test(r.erasures)) neat += N.erasures;
    neat = Math.max(N.min, Math.min(N.max, neat));
    if (neat) r.deduct.push({ item: neat > 0 ? '卷面加分' : '卷面', points: -neat, note: [r.handwriting && `字迹${r.handwriting}`, r.erasures && `涂改${r.erasures}`].filter(Boolean).join('，'), auto: true });
    let total = r.base - modelDeduct + neat;
    // 符合题意（基准分 ≥ 40）的，错别字、标点、卷面这些小扣分不把它扣到 40 以下
    if (r.base >= CONFIG.ON_TOPIC_FLOOR && total < CONFIG.ON_TOPIC_FLOOR) {
      notes.push(`符合题意，小扣分不扣到 ${CONFIG.ON_TOPIC_FLOOR} 分以下（原来 ${total} 分）`);
      total = CONFIG.ON_TOPIC_FLOOR;
    }
    if (r.words !== null && r.words >= W.normal && r.words < W.full) { // 600～799：每少 50 字扣 1 分，不满 50 也扣（没写完的同样处理）
      const n = Math.ceil((W.full - r.words) / W.per);
      r.deduct.push({ item: '字数不足', points: n, note: `写到约 ${r.words} 字（按${r.wordsBy}数），差 ${W.full - r.words} 字`, auto: true });
      total -= n;
      if (total > W.belowFullCap) { notes.push(`不到 ${W.full} 字，最高 ${W.belowFullCap} 分（原来 ${total} 分）`); total = W.belowFullCap; }
    } else if (r.words !== null && r.words < W.normal) { // 不到 600 字：按细则第 2 条的分数段
      const [, lo, hi] = W.short.find(b => r.words >= b[0]) || W.short[W.short.length - 1];
      const t = Math.max(lo, Math.min(hi, total));
      notes.push(`写到约 ${r.words} 字（按${r.wordsBy}数），不到 ${W.normal} 字，按细则评 ${lo}—${hi} 分${t !== total ? `（原来 ${total} 分）` : ''}`);
      total = t;

    }
    // 没写完、结构不完整的最高 40 分（不到 600 字的已经按细则分段给分，更低）
    if (!r.finished && total > CONFIG.UNFINISHED_CAP) { notes.push(`没写完，最高 ${CONFIG.UNFINISHED_CAP} 分（原来 ${total} 分）`); total = CONFIG.UNFINISHED_CAP; }
    // 模型说的"异常"：只是没写完、字数不够的由上面的规则处理，不算异常
    if (r.abnormal && !/没写完|未写完|未完|不完整|结尾|字数|篇幅|不足\s*\d+\s*字|约\s*\d+\s*字|字左右|几行|很少|极少|寥寥|过短|太短/.test(r.abnormal)) r.flags.push('模型认为异常：' + r.abnormal);

    r.score = Math.max(0, Math.min(CONFIG.FULL, Math.round(total)));
    r.note = [...new Set(notes)].join('；');
    return r;
  }

  async function callModel(model, urls, pauseSignal, extra) {
    const body = JSON.stringify({
      model: model.id,
      ...model.params,
      x_split: CONFIG.X_SPLIT,
      // 提示词和图片一起放在用户消息里：10-22 晚中转站换了线路，单独的 system 消息会被丢掉
      // （输入 token 只剩两千多），模型收不到提示词就自由发挥、不按格式输出
      messages: [
        { role: 'user', content: [
          { type: 'text', text: buildPrompt(urls.length) + '\n\n' + (CONFIG.TRANSCRIBE ? '请先抄写全文，再按评分标准评分。' : '请按评分标准评分，只输出 JSON。') },
          ...urls.map(url => ({ type: 'image_url', image_url: { url } })), // 网址由本地转发程序下载成图片
        ] },
      ],
    });
    let lastErr = null, busy = false;
    const timeoutMs = model.timeoutMs || CONFIG.REQUEST_TIMEOUT_MS;
    for (let attempt = 0; attempt < (model.attempts || 3); attempt++) {
      if (attempt) await sleep(busy ? attempt * 8000 : attempt * 3000); // 被限流（429/503）时多等一会儿再试
      busy = false;
      if (pauseSignal.aborted) throw new DOMException('paused', 'AbortError');
      const ctrl = new AbortController();
      const onPause = () => ctrl.abort();
      pauseSignal.addEventListener('abort', onPause);
      let timedOut = false, settled = false;
      sleep(timeoutMs).then(() => { if (!settled) { timedOut = true; ctrl.abort(); } }); // 用 sleep：页面在后台时也准时
      const t0 = Date.now();
      let resp, raw;
      try {
        resp = await fetch(CONFIG.PROXY + '/v1/chat/completions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, signal: ctrl.signal });
        raw = await resp.text();
      } catch (e) {
        if (pauseSignal.aborted) throw e;
        lastErr = new Error(timedOut ? `${model.label} 超过 ${timeoutMs / 1000} 秒没返回` : '连不上本地转发程序（start_haoyuejuan_proxy.bat 开着吗？）');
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
      const choice = data && data.choices && data.choices[0];
      let content = choice && choice.message && choice.message.content;
      if (Array.isArray(content)) content = content.map(p => (typeof p === 'string' ? p : p.text || '')).join('');
      if (!content && choice && choice.finish_reason === 'length') { lastErr = new Error(`${model.label} 的输出被截断（max_tokens 不够）`); continue; }
      try {
        const r = parseResult(String(content || ''), extra);
        r.ms = Date.now() - t0;
        return r;
      } catch (e) { lastErr = e; } // 格式不对就重试
    }
    throw lastErr;
  }

  // 按 CONFIG.MODELS 评一篇：一个模型就用它的分；两个模型取平均，相差太大或有一个出错就交给你
  // 转发程序按答题卡格子数这篇写到第几格；数不了返回 null（改用 AI 抄写的字数）
  async function countGrid(urls, signal) {
    try {
      const r = await fetch(CONFIG.PROXY + '/count', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ urls }), signal });
      const j = await r.json();
      return isNum(j.cells) ? j.cells : null; // 0 = 数了，一个字都没写（空白卷）
    } catch (e) {
      if (signal.aborted) throw e;
      return null;
    }
  }

  async function decide(urls, signal) {
    const gridWords = await countGrid(urls, signal); // 顺便让转发程序先把图下载好，模型那边直接用缓存
    const runs = await Promise.all(CONFIG.MODELS.map(m => callModel(m, urls, signal, { gridWords }).then(r => ({ m, r }), error => ({ m, error }))));
    if (signal.aborted) throw new DOMException('paused', 'AbortError');
    const models = runs.map(x => (x.r ? { label: x.m.label, id: x.m.id, ...x.r } : { label: x.m.label, id: x.m.id, error: x.error.message }));
    const ok = models.filter(m => !m.error);
    const out = { models, score: null, review: '', how: '', allFailed: !ok.length };
    if (!ok.length) return out;
    // 没写完、不到 600 字、模型认为异常：交给你判（AI 的分只作参考）
    const flags = [...new Set(ok.flatMap(m => (m.flags || []).map(f => (ok.length > 1 ? `${m.label}：${f}` : f))))];
    if (flags.length) out.review = flags.join('；');
    if (models.length === 1) {
      out.score = ok[0].score;
      out.how = `只用 ${ok[0].label}`;
      return out;
    }
    if (ok.length < models.length) {
      out.score = ok[0].score;
      out.review = out.review || `${models.filter(m => m.error).map(m => m.label).join('、')} 出错，只有 ${ok[0].label} 的分`;
      return out;
    }
    const scores = ok.map(m => m.score);
    const gap = Math.max(...scores) - Math.min(...scores);
    out.score = Math.round(scores.reduce((a, b) => a + b, 0) / scores.length);
    out.how = `${ok.map(m => `${m.label} ${m.score}`).join('、')}，取平均`;
    if (gap >= CONFIG.REVIEW_GAP) out.review = out.review || `两个模型相差 ${gap} 分（${ok.map(m => `${m.label} ${m.score}`).join('、')}）`;
    return out;
  }

  // 提前评：你看当前这篇时，后台先评平台预加载好的后面几篇（按图片指纹记结果，轮到它时直接用）
  const prefetched = new Map(); // sig -> { promise, result, error, t }
  function prefetch(sig, urls) {
    const hit = prefetched.get(sig);
    if (hit) return hit;
    const ctrl = new AbortController();
    const rec = { ctrl, t: Date.now(), done: false };
    rec.promise = decide(urls, ctrl.signal)
      .then(res => { rec.result = res; return res; }, err => { rec.error = err; throw err; })
      .finally(() => { rec.done = true; });
    rec.promise.catch(() => { /* 用到时再处理 */ });
    prefetched.set(sig, rec);
    for (const [k, v] of prefetched) { if (Date.now() - v.t > 50 * 60000) { v.ctrl.abort(); prefetched.delete(k); } } // 图片签名大约一小时过期
    return rec;
  }
  function prefetchAhead() {
    if (!CONFIG.PREFETCH || !state.running) return;
    page.boxes().filter(b => b.classList.contains('hideBox')).slice(0, CONFIG.PREFETCH).forEach(b => {
      const p = boxPaper(b);
      if (p && !p.loading && !prefetched.has(p.sig) && !logs.some(e => e.sig === p.sig)) prefetch(p.sig, p.urls);
    });
  }
  cleanup.push(() => { prefetched.forEach(v => v.ctrl.abort()); prefetched.clear(); });

  // ---------------- 填分 ----------------
  async function fillScore(v) {
    const inp = page.input();
    if (!inp) throw new Error('找不到打分框');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    inp.focus();
    setter.call(inp, String(v));
    inp.dispatchEvent(new Event('input', { bubbles: true })); // 平台靠 input 事件更新分数（实测会把非数字过滤掉再写回打分框）
    inp.dispatchEvent(new Event('change', { bubbles: true }));
    await sleep(150);
    if (inp.value.trim() !== String(v)) throw new Error(`分数没能填进平台（填 ${v}，打分框显示 ${inp.value || '空'}）`);
  }

  // ---------------- 日志 ----------------
  let logs = [];
  try { logs = JSON.parse(localStorage.getItem(LOG_KEY) || '[]'); if (!Array.isArray(logs)) logs = []; } catch (e) { logs = []; }
  function saveLogs() {
    try { localStorage.setItem(LOG_KEY, JSON.stringify(logs.slice(-2000).map(e => ({ ...e, models: (e.models || []).map(m => ({ ...m, text: undefined })) })))); } catch (e) { /* ignore */ }
  }
  // 第一次记某篇时，顺带把答题图发给转发程序存进 haoyuejuan_images（浏览器里只记文件名，图本身太大）
  const pendingImages = new Map(); // id -> 答题图地址
  function upsertLog(entry) {
    const i = logs.findIndex(e => e.id === entry.id);
    const merged = i >= 0 ? Object.assign(logs[i], entry) : entry;
    if (i < 0) logs.push(merged);
    saveLogs();
    ui.renderLog();
    const images = pendingImages.get(merged.id);
    pendingImages.delete(merged.id);
    const send = i >= 0 ? { ...entry, id: merged.id } : merged; // 已有的记录只发这次变了的字段
    fetch(CONFIG.PROXY + '/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(images ? { ...send, images } : send) })
      .then(r => { ui.setProxy(r.ok); return r.ok ? r.json() : null; })
      .then(res => {
        if (res && res.imageFiles && res.imageFiles.length) {
          if (!merged.imageFiles) { merged.imageFiles = res.imageFiles; saveLogs(); }
        } else if (images) {
          resendImages(merged, images, 1);
        }
      })
      .catch(() => { ui.setProxy(false); if (images) resendImages(merged, images, 1); });
    console.log(TAG, '密号', merged.secret, 'AI', merged.aiScore, '分', merged.finalScore != null ? '提交 ' + merged.finalScore + ' 分' : '', merged.review || '');
    return merged;
  }

  // 原图没存上（转发程序下载失败或者没连上）：过一会儿只把原图再发一次，最多两次
  function resendImages(entry, images, n) {
    if (n > 2 || (entry.imageFiles && entry.imageFiles.length)) return;
    sleep(n === 1 ? 5000 : 20000).then(() => fetch(CONFIG.PROXY + '/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: entry.id, images }) }))
      .then(r => r.json())
      .then(res => {
        if (res && res.imageFiles && res.imageFiles.length) { entry.imageFiles = res.imageFiles; saveLogs(); console.log(TAG, '原图补存上了', entry.secret); }
        else resendImages(entry, images, n + 1);
      })
      .catch(() => resendImages(entry, images, n + 1));
  }

  // 你（或脚本）点"提交得分"/按回车时，记下实际提交的分数
  function snapshotFinal() {
    const cur = currentPaper();
    if (!cur || cur.loading) return;
    const v = page.score();
    if (v === '' || isNaN(Number(v))) return;
    const n = Number(v);
    const e = logs.find(x => x.id === cur.id);
    if (e && e.finalScore !== n) { upsertLog({ id: cur.id, finalScore: n }); if (state.shownId === cur.id) ui.showEntry(e); }
    else if (!e) finalSnap.set(cur.id, n);
  }
  const finalSnap = new Map(); // AI 还没评完你就提交了：先记着，评完写日志时带上
  const onDocClick = ev => { if (ev.target && ev.target.closest && ev.target.closest('button.btnSubmit')) snapshotFinal(); };
  const onDocKey = ev => {
    if (ev.key !== 'Enter') return;
    const t = ev.target;
    if (t && t.closest && t.closest('#hyg-root')) return; // 面板里的按键不算
    if (t && t.matches && t.matches('input, textarea, [contenteditable="true"]') && t !== page.input()) return; // 在别的输入框里回车不算
    snapshotFinal();
  };
  document.addEventListener('click', onDocClick, true);
  document.addEventListener('keydown', onDocKey, true);
  cleanup.push(() => { document.removeEventListener('click', onDocClick, true); document.removeEventListener('keydown', onDocKey, true); });

  // ---------------- 面板 ----------------
  const style = document.createElement('style');
  style.textContent = `
#hyg-root{position:fixed;left:16px;top:80px;width:600px;height:540px;min-width:420px;min-height:300px;max-width:calc(100vw - 8px);max-height:calc(100vh - 8px);resize:both;overflow:hidden;display:flex;flex-direction:column;z-index:2147483000;background:#fff;border:1px solid #d0d7e2;border-radius:8px 8px 2px 8px;box-shadow:0 6px 24px rgba(0,0,0,.15);font:13px/1.55 "Microsoft YaHei",-apple-system,sans-serif;color:#222}
#hyg-root.hyg-min{height:auto!important;min-height:0;resize:none}
#hyg-root *{box-sizing:border-box}
#hyg-root .hyg-head{flex:none;display:flex;align-items:center;gap:8px;padding:6px 10px;background:#eef3ff;border-bottom:1px solid #dde6f7;border-radius:8px 8px 0 0;cursor:move;user-select:none}
#hyg-root .hyg-dot{width:8px;height:8px;border-radius:50%;background:#aaa;flex:none}
#hyg-root.hyg-on .hyg-dot{background:#19a15f}
#hyg-root .hyg-state{color:#666}
#hyg-root .hyg-proxy{margin-left:auto;color:#999}
#hyg-root .hyg-proxy.ok{color:#19a15f}
#hyg-root .hyg-proxy.bad{color:#d4380d}
#hyg-root button{font:inherit;padding:2px 10px;border:1px solid #c8d0dc;border-radius:4px;background:#fff;color:#222;cursor:pointer}
#hyg-root button:hover{border-color:#2f6bff;color:#2f6bff}
#hyg-root button:disabled{opacity:.45;cursor:default;border-color:#c8d0dc;color:#222}
#hyg-root button.hyg-start{background:#2f6bff;border-color:#2f6bff;color:#fff}
#hyg-root button.hyg-start:disabled{color:#fff}
#hyg-root .hyg-body{flex:1;min-height:0;display:flex;flex-direction:column;padding:8px 10px 14px}
#hyg-root.hyg-min .hyg-body{display:none}
#hyg-root .hyg-row{flex:none;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#hyg-root .hyg-row label{display:flex;align-items:center;gap:3px;cursor:pointer}
#hyg-root .hyg-key{flex:none;margin-top:6px;padding:4px 8px;background:#f6f8fd;border:1px solid #e1e8f5;border-radius:4px;color:#555}
#hyg-root .hyg-alert{flex:none;display:none;margin-top:6px;padding:4px 8px;background:#fff4e5;border:1px solid #ffd591;border-radius:4px;color:#ad4e00}
#hyg-root .hyg-alert.show{display:block}
#hyg-root .hyg-cur{flex:3 1 0;min-height:90px;margin-top:6px;padding:6px 8px;background:#fafbfd;border:1px solid #eef1f6;border-radius:4px;overflow:auto}
#hyg-root .hyg-cur-head{font-weight:600}
#hyg-root .hyg-score{font-size:20px;color:#2f6bff;margin:0 3px}
#hyg-root .hyg-m{margin-top:4px;padding-top:4px;border-top:1px dashed #e3e8ef}
#hyg-root .hyg-m:first-child{border-top:0}
#hyg-root .hyg-parts span{display:inline-block;margin-right:12px;white-space:nowrap}
#hyg-root .hyg-ok{color:#19a15f}
#hyg-root .hyg-bad{color:#d4380d}
#hyg-root .hyg-muted{color:#888}
#hyg-root .hyg-log-head{flex:none;display:flex;align-items:center;gap:8px;margin-top:6px}
#hyg-root .hyg-count{flex:1;min-width:0;color:#666;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#hyg-root .hyg-log-head button{flex:none;white-space:nowrap}
#hyg-root .hyg-log{flex:2 1 0;min-height:80px;margin-top:4px;overflow:auto;border:1px solid #eef1f6;border-radius:4px}
#hyg-root table{width:100%;border-collapse:collapse;table-layout:fixed}
#hyg-root th,#hyg-root td{padding:2px 6px;border-bottom:1px solid #f0f2f5;text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#hyg-root th{position:sticky;top:0;background:#f7f9fc;font-weight:600}
#hyg-root tbody tr{cursor:pointer}
#hyg-root tr.hyg-diff td{background:#fff7e6}
#hyg-root tr.hyg-review td{background:#fff1e6}
#hyg-root tbody tr:hover td{background:#eef4ff}
`;
  document.head.appendChild(style);
  cleanup.push(() => style.remove());

  const root = document.createElement('div');
  root.id = 'hyg-root';
  root.innerHTML = `
<div class="hyg-head"><span class="hyg-dot"></span><b>阅小二作文 AI 阅卷</b><span class="hyg-state">已暂停</span><span class="hyg-proxy">转发程序：检测中…</span><button class="hyg-minbtn" title="收起/展开">—</button></div>
<div class="hyg-body">
  <div class="hyg-row">
    <button class="hyg-start">▶ 开始</button>
    <button class="hyg-pause" disabled>⏸ 暂停</button>
    <label><input type="radio" name="hyg-mode" value="semi" checked>半自动（AI 填分，你来提交）</label>
    <label><input type="radio" name="hyg-mode" value="auto">全自动（AI 填分并提交）</label>
    <label title="全自动时，脚本自己提交满这么多篇就暂停；0 = 一直改">改 <input type="number" class="hyg-limit" min="0" step="1" value="0" style="width:52px"> 篇后暂停</label>
  </div>
  <div class="hyg-key"></div>
  <div class="hyg-alert"></div>
  <div class="hyg-cur"><div class="hyg-cur-head hyg-muted">点"开始"后，AI 会读当前这篇作文、按评分标准打分，把分数填进打分框</div><div class="hyg-cur-body"></div></div>
  <div class="hyg-log-head"><span class="hyg-count"></span><button class="hyg-report" title="在新标签页打开带原图的审阅页：每篇一屏，左边原图、右边 AI 的评分理由和抄录的全文">📄 打开审阅页</button><button class="hyg-export">导出 CSV</button><button class="hyg-clear" title="只清空网页里的记录，本地 haoyuejuan_log.csv 不受影响">清空日志</button></div>
  <div class="hyg-log"><table><colgroup><col style="width:46px"><col style="width:82px"><col style="width:40px"><col style="width:40px"><col></colgroup>
    <thead><tr><th>时间</th><th>密号</th><th>AI</th><th>提交</th><th>评语（点一行看详情）</th></tr></thead><tbody></tbody></table></div>
</div>`;
  document.body.appendChild(root);
  cleanup.push(() => root.remove());
  const $ = sel => root.querySelector(sel);

  const ui = {
    setRunning(on) {
      root.classList.toggle('hyg-on', on);
      $('.hyg-state').textContent = on ? '运行中' : '已暂停';
      $('.hyg-start').disabled = on;
      $('.hyg-pause').disabled = !on;
      root.querySelectorAll('input[name=hyg-mode], .hyg-limit').forEach(r => { r.disabled = on; });
    },
    setState(t) { $('.hyg-state').textContent = t; },
    setProxy(ok) {
      const e = $('.hyg-proxy');
      e.textContent = ok ? '转发程序：已连接' : '转发程序：没连上（先运行 start_haoyuejuan_proxy.bat）';
      e.className = 'hyg-proxy ' + (ok ? 'ok' : 'bad');
    },
    alert(msg) {
      const e = $('.hyg-alert');
      e.textContent = msg || '';
      e.classList.toggle('show', !!msg);
    },
    showKey() {
      const models = CONFIG.MODELS.map(m => m.label).join('、');
      $('.hyg-key').innerHTML = `<b>${esc(CONFIG.BLOCK)}</b> · 满分 ${CONFIG.FULL}，按类别给分（${CONFIG.LEVELS.map(l => `${esc(l.name)} ${l.min}—${l.max}`).join('，')}） · 评分模型 ${esc(models)}`
        + (CONFIG.TOPIC.trim() ? '' : ' · <span class="hyg-bad">还没填作文题目（CONFIG.TOPIC）</span>')
        + (CONFIG.PREFETCH ? ` · 提前评后 ${CONFIG.PREFETCH} 篇` : '');
    },
    showWorking(entry, text) {
      state.shownId = entry.id;
      $('.hyg-cur-head').className = 'hyg-cur-head';
      $('.hyg-cur-head').textContent = `密号 ${entry.secret} · ${text || CONFIG.MODELS.map(m => m.label).join(' 和 ') + ' 正在读作文、评分…'}`;
      $('.hyg-cur-body').innerHTML = '';
    },
    showEntry(e) {
      state.shownId = e.id;
      const verdict = e.review ? `<span class="hyg-bad">需人工审核：${esc(e.review)}</span>` : e.how ? `<span class="hyg-muted">${esc(e.how)}</span>` : '';
      const sub = e.finalScore != null ? `已提交 <b>${esc(e.finalScore)}</b> 分` + (isNum(e.aiScore) && e.finalScore !== e.aiScore ? `（${e.finalScore > e.aiScore ? '+' : ''}${e.finalScore - e.aiScore}）` : '') : '';
      $('.hyg-cur-head').className = 'hyg-cur-head';
      $('.hyg-cur-head').innerHTML = `密号 ${esc(e.secret)} · AI<span class="hyg-score">${e.aiScore ?? '—'}</span>分　${[verdict, sub].filter(Boolean).join(' · ')}`;
      $('.hyg-cur-body').innerHTML = (e.models || []).map(m => {
        if (m.error) return `<div class="hyg-m"><b>${esc(m.label)}</b> <span class="hyg-bad">出错：${esc(m.error)}</span></div>`;
        const parts = (m.parts || []).map(p => `<span title="${esc(p.note || '')}">${esc(p.name)} <b>${esc(p.score ?? '')}</b>${p.level ? `<span class="hyg-muted">（${esc(p.level)}）</span>` : ''}</span>`).join('');
        const ded = (m.deduct || []).map(d => `<span class="${d.points < 0 ? 'hyg-ok' : 'hyg-bad'}" title="${esc(d.note || '')}">${esc(d.item)} ${d.points < 0 ? '+' + esc(-d.points) : '−' + esc(d.points)}${d.auto ? '<span class="hyg-muted">（程序算）</span>' : ''}</span>`).join('');
        const facts = [m.title ? `标题《${esc(m.title)}》` : '<span class="hyg-bad">没写标题</span>',
          m.words != null ? `写到约 ${m.words} 字（按${esc(m.wordsBy)}数）` : '',
          m.blank ? '<span class="hyg-bad">空白卷</span>' : m.finished === false ? '<span class="hyg-bad">没写完</span>' : '',
          m.genre && !/记叙/.test(m.genre) ? `<span class="hyg-bad">文体：${esc(m.genre)}</span>` : '',
          (m.typos || []).length ? `错别字：${esc(m.typos.join('、'))}` : '',
          m.ms ? `${Math.round(m.ms / 1000)} 秒` : ''].filter(Boolean).join('　');
        return `<div class="hyg-m"><b>${esc(m.label)}</b> ${esc(m.score)} 分 <span class="hyg-muted">（${esc(m.level || '?')}，基准分 ${esc(m.base ?? '?')}）</span>
          <div class="hyg-parts">${parts}${ded}</div><div class="hyg-muted">${facts}</div><div>${esc(m.comment || '')}</div>${m.note ? `<div class="hyg-muted">${esc(m.note)}</div>` : ''}</div>`;
      }).join('') + (e.note ? `<div class="hyg-muted">备注：${esc(e.note)}</div>` : '');
    },
    renderLog() {
      const rows = logs.slice(-300).reverse();
      $('tbody').innerHTML = rows.map(e => {
        const diff = e.finalScore != null && isNum(e.aiScore) && Number(e.finalScore) !== Number(e.aiScore);
        const m = (e.models || []).find(x => !x.error) || {};
        const txt = e.review ? '审核：' + e.review : (m.level ? `【${m.level}】` : '') + (m.comment || e.note || '');
        return `<tr data-id="${esc(e.id)}" class="${e.review ? 'hyg-review' : diff ? 'hyg-diff' : ''}"><td>${esc((e.time || '').slice(11, 16))}</td><td>${esc(e.secret)}</td><td>${e.aiScore ?? '-'}</td><td>${e.finalScore ?? ''}</td><td title="${esc(txt)}">${esc(txt)}</td></tr>`;
      }).join('');
      const done = logs.filter(e => e.finalScore != null && isNum(e.aiScore));
      const mad = done.length ? done.reduce((a, e) => a + Math.abs(e.finalScore - e.aiScore), 0) / done.length : null;
      const bias = done.length ? done.reduce((a, e) => a + (e.finalScore - e.aiScore), 0) / done.length : null;
      const reviewed = logs.filter(e => e.review).length;
      $('.hyg-count').textContent = `日志 ${logs.length} 篇` + (done.length ? `，已提交 ${done.length} 篇：和 AI 平均相差 ${mad.toFixed(1)} 分（你比 AI ${bias >= 0 ? '高' : '低'} ${Math.abs(bias).toFixed(1)} 分）` : '')
        + (reviewed ? `，${reviewed} 篇需人工审核（橙色）` : '');
      $('.hyg-count').title = $('.hyg-count').textContent;
    },
  };

  $('tbody').addEventListener('click', ev => {
    const tr = ev.target.closest('tr');
    const e = tr && logs.find(x => x.id === tr.dataset.id);
    if (e) ui.showEntry(e);
  });
  $('.hyg-start').addEventListener('click', () => start());
  $('.hyg-pause').addEventListener('click', () => pause('已暂停。点"开始"继续'));
  root.querySelectorAll('input[name=hyg-mode]').forEach(r => r.addEventListener('change', () => { if (r.checked) state.mode = r.value; }));
  $('.hyg-export').addEventListener('click', exportCsv);
  $('.hyg-report').addEventListener('click', () => window.open(CONFIG.PROXY + '/log.html', 'hyg-review'));
  let clearArmedAt = 0;
  $('.hyg-clear').addEventListener('click', () => {
    const btn = $('.hyg-clear');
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
    placing = true;
    setTimeout(() => { placing = false; }, 200);
    const vw = window.innerWidth, vh = window.innerHeight;
    const w = Math.min(geo.width || 600, vw - 8);
    const h = Math.min(geo.height || 540, vh - 8);
    root.style.width = w + 'px';
    root.style.height = h + 'px';
    root.style.left = clamp(geo.left ?? 16, 0, vw - w) + 'px';
    root.style.top = clamp(geo.top ?? vh - h - 16, 0, vh - 40) + 'px';
  }
  if (geo.min) root.classList.add('hyg-min');
  placePanel();
  window.addEventListener('resize', placePanel);
  cleanup.push(() => window.removeEventListener('resize', placePanel));
  let geoTimer = 0;
  const sizeWatcher = new ResizeObserver(() => {
    if (placing || root.classList.contains('hyg-min')) return;
    clearTimeout(geoTimer);
    geoTimer = setTimeout(() => { geo.width = Math.round(root.offsetWidth); geo.height = Math.round(root.offsetHeight); saveGeo(); }, 300);
  });
  sizeWatcher.observe(root);
  cleanup.push(() => sizeWatcher.disconnect());
  $('.hyg-minbtn').addEventListener('click', () => { geo.min = root.classList.toggle('hyg-min'); saveGeo(); });
  (() => {
    let drag = null;
    $('.hyg-head').addEventListener('mousedown', ev => {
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
    const labels = [];
    for (const e of logs) for (const m of e.models || []) if (!labels.includes(m.label)) labels.push(m.label);
    const head = ['时间', '密号', '答题卡', '模式', 'AI分', '提交分', '提交−AI', '定分方式', '需人工审核',
      ...labels.flatMap(lb => [`${lb}分`, `${lb}类别`, `${lb}基准分`, `${lb}分项`, `${lb}扣分`, `${lb}字数`, `${lb}写完`, `${lb}文体`, `${lb}错别字`, `${lb}标题`, `${lb}评语`]), '备注'];
    const cell = v => { const s = String(v ?? ''); return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    const lines = [head.map(cell).join(',')];
    for (const e of logs) {
      const by = Object.fromEntries((e.models || []).map(m => [m.label, m]));
      lines.push([e.time, e.secret, e.sheet, e.mode, e.aiScore, e.finalScore,
        e.finalScore != null && isNum(e.aiScore) ? e.finalScore - e.aiScore : '', e.how, e.review,
        ...labels.flatMap(lb => {
          const m = by[lb];
          if (!m) return Array(11).fill('');
          if (m.error) return ['出错', ...Array(9).fill(''), m.error];
          return [m.score, m.level, m.base, (m.parts || []).map(p => `${p.name}${p.score ?? ''}${p.level ? '(' + p.level + ')' : ''}`).join(' '),
            (m.deduct || []).map(d => `${d.item}${d.points < 0 ? '+' + -d.points : '-' + d.points}`).join(' '), m.words, m.finished === false ? '否' : '是', m.genre,
            (m.typos || []).join('、'), m.title, m.comment];
        }), e.note].map(cell).join(','));
    }
    const blob = new Blob([String.fromCharCode(0xFEFF) + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `阅小二作文AI阅卷日志_${nowStr().replace(/[-: ]/g, '').slice(0, 12)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }

  async function pingProxy() {
    try {
      const ctrl = new AbortController();
      sleep(8000).then(() => ctrl.abort()); // Edge 在问"是否允许访问本地网络"时请求会一直挂着
      const r = await fetch(CONFIG.PROXY + '/ping', { cache: 'no-store', signal: ctrl.signal });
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

  // ---------------- 主流程 ----------------
  const state = { running: false, gen: 0, mode: 'semi', status: new Map(), ctrl: null, shownId: null, paper: null, limit: 0, done: 0 };

  function pause(msg) {
    state.running = false;
    state.gen++;
    if (state.ctrl) state.ctrl.abort();
    ui.setRunning(false);
    if (msg !== undefined) ui.alert(msg);
  }

  function checkPage() {
    const name = page.blockName();
    if (name !== CONFIG.BLOCK) return `当前题目是“${name || '?'}”，这个脚本只改“${CONFIG.BLOCK}”`;
    if (!CONFIG.TOPIC.trim()) return '还没填作文题目：请在 haoyuejuan_grader.js 的 CONFIG.TOPIC 里贴上题目原文';
    const full = page.fullScore();
    if (full && full !== CONFIG.FULL) return `页面上的满分是 ${full}，脚本里写的是 ${CONFIG.FULL}，请核对 CONFIG.FULL`;
    if (page.autoSubmitOn()) return '给分板上的“自动提交”开着，会和脚本冲突，请先关掉再点开始';
    return '';
  }

  async function start() {
    if (state.running) return;
    ui.alert('');
    const bad = checkPage();
    if (bad) { ui.alert(bad); return; }
    if (!(await pingProxy())) { ui.alert('连不上本地转发程序：请先双击 start_haoyuejuan_proxy.bat（窗口别关）；Edge 问是否允许访问本地网络时点“允许”'); return; }
    state.limit = Math.max(0, Math.floor(Number(root.querySelector('.hyg-limit').value) || 0));
    state.done = 0; // 这一轮全自动已经提交了几篇（到 limit 就暂停）
    state.running = true;
    const gen = ++state.gen;
    ui.setRunning(true);
    mainLoop(gen).catch(e => { console.error(e); if (state.gen === gen) pause('脚本出错：' + e.message); });
  }

  // 等答题图加载好并且稳定，确定当前是哪篇
  async function waitStablePaper(alive) {
    let lastKey = null, since = 0, missingSince = 0;
    while (alive()) {
      const p = currentPaper();
      if (!p) {
        missingSince = missingSince || Date.now();
        if (Date.now() - missingSince > CONFIG.NEXT_PAPER_TIMEOUT_MS) { pause('页面上没有作文图片了，可能已经改完'); return null; }
        await sleep(400);
        continue;
      }
      missingSince = 0;
      if (p.loading) { await sleep(300); continue; }
      if (page.inReview()) { ui.setState('运行中 · 页面在回评，等你处理完'); lastKey = null; await sleep(600); continue; } // 你手动点进回评的，不碰
      if (p.key !== lastKey) { lastKey = p.key; since = Date.now(); await sleep(300); continue; }
      if (Date.now() - since < 500) { await sleep(200); continue; }
      if (state.paper && state.paper.key === p.key) return state.paper;
      p.preScore = page.score(); // 刚出现时打分框里就有分：是回评或已经改过的
      state.paper = p;
      return p;
    }
    return null;
  }

  // 等页面换成别的作文；返回 true=换了，false=超时，null=已暂停
  async function waitPaperChange(key, timeoutMs, alive) {
    const t0 = Date.now();
    while (alive()) {
      const p = currentPaper();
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
      if (page.blockName() !== CONFIG.BLOCK) { pause(`题目换成了“${page.blockName()}”，已暂停`); break; }
      const st = state.status.get(paper.key);
      if (!st) {
        await gradePaper(paper, alive);
        continue;
      }
      prefetchAhead();
      if (st === 'submitted') {
        ui.setState('运行中 · 已提交，等下一篇');
        const changed = await waitPaperChange(paper.key, CONFIG.NEXT_PAPER_TIMEOUT_MS, alive);
        if (changed === false) {
          const t = page.toasts().join('；');
          pause('提交后没有切到下一篇' + (t ? '（页面提示：' + t + '）' : '') + '，已暂停。请看一下页面');
        } else if (changed) {
          state.done++;
          if (state.limit && state.done >= state.limit) { pause(`全自动已经提交了 ${state.done} 篇，到了设定的篇数，已暂停`); break; }
          ui.setState(`运行中 · 已提交 ${state.done} 篇${state.limit ? ' / ' + state.limit : ''}`);
        }
        continue;
      }
      // filled / review / skipped：等你在页面上处理（提交后会自动切到下一篇，全自动也会接着改）
      ui.setState(st === 'filled' ? '运行中 · 已填分，等你提交' : st === 'review' ? '运行中 · 等你审核这篇' : '运行中 · 这篇请你人工处理');
      await waitPaperChange(paper.key, Infinity, alive);
      if (alive()) ui.setState('运行中');
    }
  }

  async function gradePaper(paper, alive) {
    const auto = state.mode === 'auto';
    const logged = logs.find(x => x.id === paper.id);
    const prev = logged && logged.finalScore != null ? logged : null;
    // AI 之前评过、填好分还没交（中途暂停过）：沿用之前的结果，不再调模型
    const ownFill = logged && !prev && isNum(logged.aiScore) && paper.preScore === String(logged.aiScore);
    if (prev || (paper.preScore && !ownFill)) {
      state.status.set(paper.key, 'skipped');
      if (logged) ui.showEntry(logged);
      const msg = `这篇已经交过 ${prev ? prev.finalScore : paper.preScore} 分（回评），不再让 AI 评。看完提交后会接着改新的`;
      if (auto) pause(msg); else ui.alert(msg);
      return;
    }
    if (ownFill) {
      ui.showEntry(logged);
      if (logged.review) { state.status.set(paper.key, 'review'); ui.alert(`${logged.review}，请你看一下再提交`); return; }
      state.status.set(paper.key, 'filled');
      if (auto) await autoSubmit(paper, logged.aiScore, alive);
      return;
    }
    state.status.set(paper.key, 'grading');
    ui.alert('');
    const entry = {
      id: paper.id, block: CONFIG.BLOCK, secret: paper.secret, sheet: paper.sheet, sig: paper.sig, progress: page.progress(), time: nowStr(),
      mode: auto ? '全自动' : '半自动', full: CONFIG.FULL, aiScore: null, finalScore: null, how: '', review: '', models: [],
      note: paper.preScore ? `打开时已有 ${paper.preScore} 分` : '',
    };
    if (!logs.some(x => x.id === paper.id && x.imageFiles)) pendingImages.set(paper.id, paper.urls);
    // 提前评过的直接拿结果（还在评就等它评完）
    let rec = prefetched.get(paper.sig);
    ui.setState('运行中 · AI 评分中');
    ui.showWorking(entry, rec ? (rec.done ? '提前评好了' : 'AI 已经提前在评这篇，等它评完…') : '');
    prefetchAhead(); // 同时提前评后面的
    const ctrl = new AbortController();
    state.ctrl = ctrl;
    let res;
    try {
      if (rec) {
        res = await Promise.race([rec.promise, new Promise((_, rej) => ctrl.signal.addEventListener('abort', () => rej(new DOMException('paused', 'AbortError'))))]);
      } else {
        res = await decide(paper.urls, ctrl.signal);
      }
    } catch (e) {
      if (ctrl.signal.aborted) {
        // 暂停：提前评的那个不打断（继续后接着用）
      } else if (rec) { // 提前评的失败了：当场重评一次
        prefetched.delete(paper.sig);
        try { res = await decide(paper.urls, ctrl.signal); } catch (e2) { if (!ctrl.signal.aborted) throw e2; }
      } else {
        throw e;
      }
    } finally {
      if (state.ctrl === ctrl) state.ctrl = null;
    }
    if (ctrl.signal.aborted || !alive() || !res) {
      state.status.delete(paper.key); // 继续后会重新评这篇
      ui.showWorking(entry, '暂停时这篇还没评完，继续后接着评');
      return;
    }
    prefetched.delete(paper.sig);

    Object.assign(entry, { aiScore: res.score, how: res.how, review: res.review, models: res.models });
    if (finalSnap.has(paper.id)) { entry.finalScore = finalSnap.get(paper.id); finalSnap.delete(paper.id); }

    if (res.allFailed) { // 模型都出错了（多半是网络或转发程序的问题）：暂停，检查后重试这篇
      state.status.delete(paper.key);
      entry.review = '模型出错';
      upsertLog(entry);
      ui.showEntry(entry);
      pause('模型出错：' + res.models.map(m => `${m.label}：${m.error}`).join('；') + '。检查后点"开始"会重试这篇');
      return;
    }

    // 评分期间作文被换掉了（比如你手动提交了），就不填分
    const now = currentPaper();
    if (!now || now.key !== paper.key) {
      entry.note = (entry.note ? entry.note + '；' : '') + 'AI 评完时作文已经换了，没有填分';
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      return;
    }
    if (page.score() !== '' && page.score() !== paper.preScore) { // AI 评分期间你自己填了分：不覆盖
      entry.note = (entry.note ? entry.note + '；' : '') + `AI 评完时你已经填了 ${page.score()} 分，没有覆盖`;
      state.status.set(paper.key, 'skipped');
      upsertLog(entry);
      ui.showEntry(entry);
      return;
    }

    // 需要审核（模型认为异常、两个模型相差太大等）：不填分，停在这篇等你判；你提交后自动接着改下一篇
    if (res.review) {
      state.status.set(paper.key, 'review');
      upsertLog(entry);
      ui.showEntry(entry);
      ui.alert(`${res.review}。AI 给 ${res.score} 分仅供参考，没有填进去，请你看一下再打分提交；提交后会自动接着改下一篇`);
      beep();
      if (auto) { /* 全自动也停在这里等你 */ }
      return;
    }
    if (page.autoSubmitOn()) { // 运行中被打开了"自动提交"：填分可能直接交上去，不填，先暂停
      state.status.delete(paper.key);
      pause('给分板上的“自动提交”被打开了，AI 填的分可能不经你确认就交上去，已暂停。请关掉后再点开始');
      return;
    }
    try {
      await fillScore(res.score);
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
    if (auto) await autoSubmit(paper, res.score, alive);
  }

  // 全自动：再核对一遍，然后提交
  async function autoSubmit(paper, score, alive) {
    ui.setState(`运行中 · ${CONFIG.AUTO_SUBMIT_DELAY_MS / 1000} 秒后提交`);
    await sleep(CONFIG.AUTO_SUBMIT_DELAY_MS);
    if (!alive()) return;
    const p3 = currentPaper();
    if (!p3 || p3.key !== paper.key) return; // 作文已经变了
    if (page.score() !== String(score)) { pause('打分框里的分数被改动过，这篇没有自动提交'); return; }
    if (page.autoSubmitOn()) { pause('给分板上的“自动提交”被打开了，请关掉后再点开始'); return; }
    const btn = page.submitBtn();
    if (!btn || btn.disabled) { pause('找不到可以点的“提交得分”按钮'); return; }
    btn.click(); // 点击会被 onDocClick 记下提交分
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
  $('.hyg-start').addEventListener('click', () => {
    try { audioCtx = audioCtx || new AudioContext(); audioCtx.resume(); } catch (e) { /* ignore */ }
  });
  cleanup.push(() => { try { if (audioCtx) audioCtx.close(); } catch (e) { /* ignore */ } });


  // ---------------- 回评（到平台的评卷历史里改分）----------------
  // 没有自动触发的地方（以前是按审阅站的复核分自动回评，审阅站的联动已经删了）。要回评一篇，控制台运行：
  //   await __hyGrader.rereview('密号', 新分数, 平台上现在的分数)
  // 下面打开回评界面的这些函数，backfillImages（给没存上原图的卷子补图）也要用
  const waitUntil = async (fn, ms) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { const v = fn(); if (v) return v; await sleep(250); } return null; };
  // 评卷历史表格里的行：{ secret, score, btn }
  const historyRows = dlg => [...dlg.querySelectorAll('.el-table__body tr')].map(tr => {
    const cells = [...tr.querySelectorAll('td')].map(td => td.textContent.trim());
    const secret = cells.find(c => /^\d{6,}$/.test(c)) || '';
    const sc = cells.find(c => /^\d+(\.\d+)?\s*\(/.test(c));
    return { secret, score: sc ? parseFloat(sc) : null, btn: [...tr.querySelectorAll('span, a, button')].find(x => x.childElementCount === 0 && x.textContent.trim() === '回评') };
  });
  // 等表格换内容（搜索、翻页之后）
  async function tableChanged(dlg, before) {
    await sleep(400);
    await waitUntil(() => !dlg.querySelector('.el-loading-mask') || !visible(dlg.querySelector('.el-loading-mask')), 8000);
    await waitUntil(() => historyRows(dlg).map(r => r.secret).join(',') !== before, 3000);
  }
  // 评卷历史的分数筛选（最低分、最高分），然后点搜索
  async function filterHistory(dlg, lo, hi) {
    const ins = [...dlg.querySelectorAll('input')];
    const lowIn = ins.find(i => /最低分/.test(i.placeholder)), highIn = ins.find(i => /最高分/.test(i.placeholder));
    const search = [...dlg.querySelectorAll('button')].find(b => /搜索/.test(b.textContent));
    if (!lowIn || !highIn || !search) return false;
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    for (const [inp, v] of [[lowIn, lo], [highIn, hi]]) { setter.call(inp, String(v)); inp.dispatchEvent(new Event('input', { bubbles: true })); }
    const before = historyRows(dlg).map(r => r.secret).join(',');
    search.click();
    await tableChanged(dlg, before);
    return true;
  }
  // 回评一篇：打开评卷历史 → 找到这个密号 → 回评 → 填分 → 提交 → 确认平台退出了回评
  async function rereview(secret, to, from) {
    if (!(isNum(to) && to >= 0 && to <= CONFIG.FULL && Number.isInteger(to))) throw new Error(`复核分 ${to} 不对（要 0—${CONFIG.FULL} 的整数）`);
    await openReview(secret, from);
    await sleep(500);
    try {
      await fillScore(to);
    } catch (e) { await leaveReview(); throw e; }
    const btn = page.submitBtn();
    if (!btn || btn.disabled) { await leaveReview(); throw new Error('找不到可以点的“提交得分”'); }
    btn.click(); // 提交分会被 onDocClick 记进日志
    const left = await waitUntil(() => !page.inReview() || page.secret() !== String(secret), 15000);
    if (!left) {
      const t = page.toasts().join('；');
      await leaveReview();
      throw new Error('提交后没有离开这篇' + (t ? '（页面提示：' + t + '）' : ''));
    }
    await leaveReview(); // 按"全部已评试卷"回评时，交完会跳到下一份继续回评：退出来
  }
  // 打开某篇已经交过分的卷子的回评界面（from 是平台上现在的分数，用来在评卷历史里筛选），返回这篇（含答题图网址）
  async function openReview(secret, from) {
    closeModes();
    if (page.inReview()) throw new Error('页面正在回评别的卷子');
    const hb = page.historyBtn();
    if (!hb) throw new Error('找不到“评卷历史”');
    hb.click();
    const dlg = await waitUntil(() => page.historyDialog(), 8000);
    if (!dlg) throw new Error('评卷历史打不开');
    await waitUntil(() => historyRows(dlg).length || /暂无数据/.test(dlg.textContent), 8000);
    const close = () => { const x = dlg.querySelector('.el-dialog__headerbtn'); if (x && visible(dlg)) x.click(); };
    let row = null;
    // 先按原来的分数筛一下（快），找不到再不筛、一页页翻
    for (const useFilter of isNum(from) ? [true, false] : [false]) {
      if (!(await filterHistory(dlg, useFilter ? from : '', useFilter ? from : '')) && useFilter) continue;
      for (let pg = 0; pg < 200 && !row; pg++) {
        row = historyRows(dlg).find(r => r.secret === String(secret));
        if (row) break;
        const next = dlg.querySelector('.el-pagination .btn-next');
        if (!next || next.disabled) break;
        const before = historyRows(dlg).map(r => r.secret).join(',');
        next.click();
        await tableChanged(dlg, before);
      }
      if (row) break;
    }
    if (!row || !row.btn) { close(); throw new Error('评卷历史里没找到这篇'); }
    row.btn.click();
    // 有筛选条件时平台先弹"回评方式"：选"符合条件的已评试卷"（只在筛出来的这几份里回评，交完这份就退出回评）
    const modeDlg = await waitUntil(() => modeDialog() || (page.inReview() ? 'review' : null), 8000);
    if (modeDlg && modeDlg !== 'review') {
      const starts = [...modeDlg.querySelectorAll('button')].filter(b => /开始回评/.test(b.textContent));
      const optionText = b => { for (let e = b.parentElement; e && e !== modeDlg; e = e.parentElement) if (/已评试卷/.test(e.textContent)) return e.textContent; return ''; };
      const pick = starts.find(b => /符合条件/.test(optionText(b))) || starts.find(b => /全部已评/.test(optionText(b)));
      if (!pick) { closeModes(); close(); throw new Error('“回评方式”对话框里找不到“开始回评”'); }
      pick.click();
    }
    const opened = await waitUntil(() => { const p = currentPaper(); return page.inReview() && page.secret() === String(secret) && p && !p.loading ? p : null; }, 15000);
    if (!opened) { closeModes(); close(); await leaveReview(); throw new Error('没能打开这篇的回评'); }
    return opened;
  }
  // 给日志里交过分、但没存上原图的卷子补原图：在回评界面读出答题图网址交给转发程序存，然后取消回评（不改分）
  async function backfillImages() {
    if (state.running) throw new Error('先暂停再补原图');
    const todo = logs.filter(e => e.finalScore != null && !(e.imageFiles && e.imageFiles.length) && e.secret);
    const out = [];
    for (const e of todo) {
      ui.setState(`补原图：密号 ${e.secret}`);
      try {
        const p = await openReview(e.secret, e.finalScore);
        const res = await fetch(CONFIG.PROXY + '/log', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: e.id, images: p.urls }) }).then(r => r.json());
        if (res && res.imageFiles && res.imageFiles.length) { e.imageFiles = res.imageFiles; saveLogs(); out.push(`${e.secret} 补上了`); }
        else out.push(`${e.secret} 没存上`);
      } catch (err) {
        out.push(`${e.secret} 失败：${err.message}`);
      } finally {
        await leaveReview();
      }
      await sleep(800);
    }
    ui.setState('已暂停');
    return out.length ? out : ['没有缺原图的'];
  }
  // 平台的"回评方式"对话框
  const modeDialog = () => [...document.querySelectorAll('.el-dialog')].find(e => visible(e) && /回评方式/.test(e.textContent));
  const closeModes = () => { const d = modeDialog(); const x = d && d.querySelector('.el-dialog__headerbtn'); if (x) x.click(); };
  // 还在回评状态就点"取消回评"，等回到正常阅卷
  async function leaveReview() {
    if (!page.inReview()) return;
    const c = page.cancelReviewBtn();
    if (c) c.click();
    await waitUntil(() => !page.inReview(), 10000);
  }
  // 只评当前这篇（或者预加载的第 n 篇）、不填分不提交：调试用，控制台运行 await __hyGrader.recognizeOnce()
  async function recognizeOnce(boxIndex = 0) {
    const box = boxIndex ? page.boxes().filter(b => b.classList.contains('hideBox'))[boxIndex - 1] : page.currentBox();
    const p = boxPaper(box);
    if (!p || p.loading) throw new Error('作文图片还没加载好');
    const t0 = Date.now();
    const res = await decide(p.urls, new AbortController().signal);
    return { secs: Math.round((Date.now() - t0) / 1000), sheet: p.sheet, ...res };
  }

  function destroy() {
    pause();
    cleanup.splice(0).reverse().forEach(f => { try { f(); } catch (e) { console.warn(e); } });
    delete window.__hyGrader;
  }

  ui.showKey();
  ui.renderLog();
  window.__hyGrader = { CONFIG, state, page, currentPaper, boxPaper, buildPrompt, parseResult, recognizeOnce, rereview, openReview, backfillImages, start, pause, destroy, get logs() { return logs; } };
  console.log(TAG, '已加载。点面板上的"开始"');
})();
