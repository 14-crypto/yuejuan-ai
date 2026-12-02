/*
 * 智学网：阅卷区在一个同源的 iframe（/webmarking/）里，从外层页面操作它。
 * 页面刚打开时的第一份，答题图是带签名的临时链接（约 5 分钟过期），交给软件下载；之后的每一份，图直接以 data URL 嵌在页面里。
 */
window.__yjPanel(tools => {
  'use strict';
  const { visible, setValue, cleanup } = tools;
  const hosts = new WeakMap();      // iframe 的文档 -> 存卷子信息的 Vue 组件
  function walk(d, test) {
    const app = d.querySelector('#app');
    let hit = null;
    const go = (vm, n) => { if (!vm || hit || n > 15) return; if (test(vm)) { hit = vm; return; } (vm.$children || []).forEach(c => go(c, n + 1)); };
    go(app && app.__vue__, 0);
    return hit;
  }
  const page = {
    doc() {
      if (document.querySelector('#img_containter')) return document;
      for (const f of document.querySelectorAll('iframe')) { try { const d = f.contentDocument; if (d && d.querySelector('#img_containter')) return d; } catch (e) { /* 跨域的 iframe */ } }
      return null;
    },
    images: d => [...d.querySelectorAll('[id^="topicImg"]:not(#topicImgContent) img')]
      .filter(i => ((/^https?:/.test(i.src) && !/static\.zhixue\.com/.test(i.src)) || /^data:image\//.test(i.src)) && !(i.complete && i.naturalWidth && i.naturalWidth < 100)),      // 小图标不算
    host(d) {
      const c = hosts.get(d);
      if (c && !c._isDestroyed && c.$data.topicInfo) return c;
      const hit = walk(d, vm => !!(vm.$data && vm.$data.topicInfo && vm.$data.topicInfo.detail));
      if (hit) hosts.set(d, hit);
      return hit;
    },
    recordId(d) { const x = page.host(d), det = x && x.topicInfo && x.topicInfo.detail; return det && det.scanRecordId ? String(det.scanRecordId) : ''; },
    inputs: d => [...d.querySelectorAll('#containter_topicTxt input.topictxt_input')].filter(visible),
    // 打分栏的组件：打分框绑的是 topicTxtList[0].teacherScore
    topic(d) {
      for (let e = d.querySelector('#containter_topicTxt input.topictxt_input'); e; e = e.parentElement) {
        if (!e.__vue__) continue;
        let v = e.__vue__;
        while (v && !(v.$data && Array.isArray(v.$data.topicTxtList))) v = v.$parent;
        return (v && v.topicTxtList && v.topicTxtList[0]) || null;
      }
      return null;
    },
    block(d) {
      const t = page.topic(d), l = d.querySelector('#containter_topicTxt .label');
      return t && t.dipTitleCut ? String(t.dipTitleCut).trim() : l ? l.textContent.trim() : '';
    },
    score(d) { const t = page.topic(d), i = page.inputs(d)[0]; return t ? String(t.teacherScore ?? '').trim() : i ? i.value.trim() : ''; },
    submit: d => d.querySelector('#bnt_save'),
    autoSubmit(d) { const s = d.querySelector('.auto_choose .el-switch'); return !!(s && s.classList.contains('is-checked')); },
  };
  // 图的指纹：网址用路径 + 裁剪区域（签名、过期时间每次都变），data URL 用长度 + 抽样
  function imgSig(src) {
    if (!src.startsWith('data:')) { const u = new URL(src); return u.pathname + '#' + (u.searchParams.get('x-oss-process') || ''); }
    let n = 2166136261;
    for (let i = 0; i < src.length; i += 97) n = Math.imul(n ^ src.charCodeAt(i), 16777619) >>> 0;
    return `data${src.length}:${n.toString(36)}`;
  }
  // 页面数据和图片不是同一瞬间更新的：两样合在一起当指纹，都稳定了才算这一份
  let hook = () => {};      // 把“老师提交了”的监听挂到阅卷区现在的文档上
  function paper() {
    const d = page.doc();
    if (!d) return null;
    hook();
    const imgs = page.images(d);
    if (!imgs.length) return null;
    if (imgs.some(i => !i.complete || !i.naturalWidth)) return { loading: true };
    const sig = imgs.map(i => imgSig(i.src)).join('|'), rec = page.recordId(d), key = `${rec}|${page.block(d)}|${sig}`;
    return { sig: key, key, id: rec || sig.slice(-60), images: imgs.map(i => i.src), imageId: rec, code: rec.slice(0, 8) };
  }
  const doc = () => page.doc();

  return {
    rootId: 'zxg-root', globalName: '__zxGrader',
    ready: () => (doc() ? '' : '没找到阅卷区。请确认在智学网的阅卷页面'),
    blocker: () => (doc() && page.autoSubmit(doc()) ? '打分栏里的“自动提交”开着，填的分会不经确认就交上去：请先关掉' : ''),
    info: () => ({ block: doc() ? page.block(doc()) : '', full: null }),
    paper,
    current() { const p = paper(); return p && !p.loading ? p : null; },
    score: () => (doc() ? page.score(doc()) : ''),
    fill(v) {
      const d = doc(), list = d ? page.inputs(d) : [];
      if (!list.length) throw new Error('找不到打分框');
      if (list.length > 1) throw new Error('打分栏里有好几个分数框（可能开了“按步骤打分”），只支持一个总分框');
      setValue(list[0], v, d.defaultView);
      const got = page.score(d);
      if (got !== String(v)) throw new Error(`分数没能填进去（打分框显示 ${list[0].value}，网页记的是 ${got || '空'}）`);
    },
    submit() { const b = doc() && page.submit(doc()); if (!b || b.disabled) return '找不到可以点的“提交分数”按钮'; b.click(); return ''; },
    progress() {
      const d = doc(), s = d && [...d.querySelectorAll('span')].find(e => e.childElementCount === 0 && /已阅量/.test(e.textContent)), m = s && s.parentElement.textContent.match(/(\d+)\s*\/\s*(\d+)/);
      return m ? `${m[1]}/${m[2]}` : '';
    },
    toasts: () => (doc() ? [...doc().querySelectorAll('.el-message, .el-message-box__message, .el-notification__content')].filter(visible).map(n => n.textContent.trim()).filter(Boolean) : []),
    nextTip: '看完点页面上方的“继续阅卷”回到新卷子',
    // 阅卷区在 iframe 里，事件要挂在 iframe 的文档上；iframe 重新加载以后要重新挂
    watch(done) {
      const click = e => { if (e.target && e.target.closest && e.target.closest('#bnt_save')) done(); };
      const key = e => {
        if (e.key !== 'Enter') return;
        const t = e.target;
        if (t && t.closest && t.closest('#zxg-root')) return;
        if (t && t.matches && !t.matches('input.topictxt_input') && t.matches('input, textarea, [contenteditable="true"]')) return;
        done();
      };
      let on = null;
      const off = () => { if (!on) return; try { on.removeEventListener('click', click, true); on.removeEventListener('keydown', key, true); } catch (e) { /* 旧文档已经没了 */ } on = null; };
      hook = () => { const d = doc(); if (d === on) return; off(); if (!d) return; d.addEventListener('click', click, true); d.addEventListener('keydown', key, true); on = d; };
      const timer = setInterval(() => hook(), 400);
      hook();
      return () => { clearInterval(timer); hook = () => {}; off(); };
    },
  };
});
