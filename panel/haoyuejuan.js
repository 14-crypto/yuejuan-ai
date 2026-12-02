/*
 * 阅小二：当前这份在没有 hideBox 的 .outBox 里，带 hideBox 的是网页预先加载好的后面几份——趁老师看这一份的时候，先请 AI 批后面两份。
 */
window.__yjPanel(tools => {
  'use strict';
  const { visible, setValue, sleep } = tools;
  const page = {
    header: () => document.querySelector('header.header'),
    block() { const e = document.querySelector('header.header .queTitle'); return e ? e.textContent.trim() : ''; },
    secret() { const x = page.header(), m = x && x.textContent.match(/密号[:：]\s*(\d+)/); return m ? m[1] : ''; },
    boxes: () => [...document.querySelectorAll('.outBox')],
    input: () => document.querySelector('#inputOne') || document.querySelector('.cardCompute input.el-input__inner'),
    submit: () => document.querySelector('.cardCompute button.btnSubmit') || [...document.querySelectorAll('button')].find(b => /提交得分/.test(b.textContent)),
    switchOn(re) { const s = [...document.querySelectorAll('.cardCompute .el-switch')].find(x => re.test(x.parentElement ? x.parentElement.textContent : '')); return !!(s && s.classList.contains('is-checked')); },
    review() { const x = page.header(); return !!(x && /正在回评/.test(x.textContent)); },
    full() { const c = document.querySelector('.giveHandleCard'), m = c && c.textContent.replace(/\s+/g, '').match(/满分(\d+(?:\.\d+)?)分/); return m ? Number(m[1]) : null; },
  };
  const imgSig = src => { try { const u = new URL(src); return u.pathname + '#' + (u.searchParams.get('x-oss-process') || ''); } catch (e) { return src; } };      // 签名、过期时间每次都变，不算
  function inBox(box) {
    const imgs = box ? [...box.querySelectorAll('.imgSection img')] : [], urls = imgs.map(i => i.src).filter(s => /^https?:/.test(s));
    if (!urls.length) return null;
    return { images: urls, sig: urls.map(imgSig).join(','), loading: urls.length !== imgs.length || imgs.some(i => !i.complete || !i.naturalWidth) };
  }
  function paper() {
    const p = inBox(page.boxes().find(b => !b.classList.contains('hideBox')));
    if (!p) return null;
    const secret = page.secret();
    if (p.loading || !secret) return { loading: true };
    const key = secret + '|' + p.sig;
    return { sig: key, key, id: secret, images: p.images, code: secret, imageId: '' };
  }

  return {
    rootId: 'hyg-root', globalName: '__hyGrader', delay: 2000,
    ready: () => (page.block() ? '' : '没找到阅卷区。请确认在阅小二的阅卷页面'),
    blocker: () => (page.switchOn(/自动提交/) ? '给分板上的“自动提交”开着，填的分会不经确认就交上去：请先关掉' : ''),
    hold: () => (page.review() ? '页面在回评，等你处理完' : ''),      // 老师自己点进回评的：不碰
    info: () => ({ block: page.block(), full: page.full() }),
    paper,
    current() { const p = paper(); return p && !p.loading ? p : null; },
    upcoming: () => page.boxes().filter(b => b.classList.contains('hideBox')).slice(0, 2).map(inBox).filter(p => p && !p.loading).map(p => ({ key: p.sig, images: p.images })),
    score: () => ((page.input() || {}).value || '').trim(),
    async fill(v) {
      const inp = page.input();
      if (!inp) throw new Error('找不到打分框');
      setValue(inp, v);
      await sleep(150);      // 平台会把非数字过滤掉再写回打分框
      if (inp.value.trim() !== String(v)) throw new Error(`分数没能填进去（填 ${v}，打分框显示 ${inp.value || '空'}）`);
    },
    submit() { const b = page.submit(); if (!b || b.disabled) return '找不到可以点的“提交得分”按钮'; b.click(); return ''; },
    progress() { const e = document.querySelector('header.header .headerType'); return e ? e.textContent.replace(/\s+/g, ' ').trim() : ''; },      // “正在评卷：x / 效率优先”
    toasts: () => [...document.querySelectorAll('.el-message, .el-message-box__message, .el-notification__content')].filter(visible).map(n => n.textContent.trim()).filter(Boolean),
    watch(done) {
      const click = e => { if (e.target && e.target.closest && e.target.closest('button.btnSubmit')) done(); };
      const key = e => {
        if (e.key !== 'Enter') return;
        const t = e.target;
        if (t && t.closest && t.closest('#hyg-root')) return;
        if (t && t.matches && t.matches('input, textarea, [contenteditable="true"]') && t !== page.input()) return;
        done();
      };
      document.addEventListener('click', click, true);
      document.addEventListener('keydown', key, true);
      return () => { document.removeEventListener('click', click, true); document.removeEventListener('keydown', key, true); };
    },
  };
});
