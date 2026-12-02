// 看图（缩放、拖动、翻页，右边可以带一栏说明）、调题目图的范围
import { el, icon, button, openModal } from './lib.js';

// images: [{url, w, h, name}]；opts.side：右边那一栏的内容；opts.title：左上角的字
export function viewImages(images, index = 0, opts = {}) {
  if (!images.length) return;
  const off = new AbortController(), sig = { signal: off.signal };
  let i = index, s = 1, x = 0, y = 0, fitS = 1, drag = null, zoomed = false;
  const img = el('img', { draggable: 'false', alt: '' });
  const canvas = el('div', { class: 'lb-canvas' }, img, el('div', { class: 'lb-hint', text: images.length > 1 ? '滚轮缩放 · 拖动移动 · ← → 换一张 · Esc 关闭' : '滚轮缩放 · 拖动移动 · 双击 适合窗口 / 原始大小 · Esc 关闭' }));
  const title = el('span', { class: 'lb-title' }), pct = el('span', { style: { minWidth: '48px', textAlign: 'center' } });
  const prev = el('button', { title: '上一张（←）', on: { click: () => turn(-1) } }, icon('left')), next = el('button', { title: '下一张（→）', on: { click: () => turn(1) } }, icon('right'));
  const box = el('div', { class: 'vw' + (opts.side ? ' side' : '') },
    el('div', { class: 'lb-bar' }, title, el('span', { class: 'grow' }), prev, next,
      el('button', { title: '缩小（-）', on: { click: () => zoomTo(s / 1.25) } }, icon('zoom_out')), pct, el('button', { title: '放大（+）', on: { click: () => zoomTo(s * 1.25) } }, icon('zoom_in')),
      el('button', { on: { click: fit } }, '适合窗口'), el('button', { title: '关闭（Esc）', class: 'vw-x', on: { click: close } }, icon('close'))),
    canvas, opts.side ? el('aside', { class: 'vw-side' }, opts.side) : null);
  const apply = () => { img.style.transform = `translate(${x}px, ${y}px) scale(${s})`; pct.textContent = Math.round(s * 100) + '%'; };
  const size = () => [images[i].w || img.naturalWidth || 1000, images[i].h || img.naturalHeight || 1400];
  function fit() {
    const [w, h] = size(), W = canvas.clientWidth, H = canvas.clientHeight;
    fitS = Math.max(0.02, Math.min((W - 56) / w, (H - 48) / h, 2));
    s = fitS; x = (W - w * s) / 2; y = Math.max(20, (H - h * s) / 2); zoomed = false; apply();
  }
  function zoomTo(ns, cx, cy) {
    ns = Math.max(Math.min(fitS, 1) * 0.5, Math.min(ns, 6));
    if (cx == null) { cx = canvas.clientWidth / 2; cy = canvas.clientHeight / 2; }
    x = cx - (cx - x) * ns / s; y = cy - (cy - y) * ns / s; s = ns; zoomed = true; apply();
  }
  function show() {
    const im = images[i], many = images.length > 1;
    title.textContent = (opts.title || im.name || '') + (many ? '　第 ' + (i + 1) + ' / ' + images.length + ' 张' : '');
    prev.style.display = next.style.display = many ? '' : 'none';
    prev.disabled = i <= 0; next.disabled = i >= images.length - 1;
    img.style.visibility = 'hidden';
    img.src = im.url;
    const mine = im.url;
    img.decode().then(() => { if (images[i].url !== mine) return; const [w, h] = size(); img.style.width = w + 'px'; img.style.height = h + 'px'; img.style.visibility = ''; fit(); }, () => { title.textContent += '　（这张图打不开）'; });
  }
  function turn(d) { const n = i + d; if (n >= 0 && n < images.length) { i = n; show(); } }
  function close() { off.abort(); ro.disconnect(); box.remove(); document.getElementById('app').inert = false; if (opts.onClose) opts.onClose(); }
  const ro = new ResizeObserver(() => { if (!zoomed) fit(); });
  document.addEventListener('keydown', e => {
    if (e.target && /INPUT|TEXTAREA/.test(e.target.tagName)) return;
    if (e.key === 'Escape') close();
    else if (e.key === 'ArrowLeft') turn(-1);
    else if (e.key === 'ArrowRight') turn(1);
    else if (e.key === '+' || e.key === '=') zoomTo(s * 1.25);
    else if (e.key === '-') zoomTo(s / 1.25);
    else return;
    e.preventDefault(); e.stopPropagation();
  }, { capture: true, signal: off.signal });
  const at = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  canvas.addEventListener('wheel', e => { e.preventDefault(); zoomTo(s * 1.18 ** (-e.deltaY / 120), ...at(e)); }, { passive: false, signal: off.signal });
  canvas.addEventListener('dblclick', e => { if (Math.abs(s - 1) < 0.02) fit(); else zoomTo(1, ...at(e)); }, sig);
  canvas.addEventListener('mousedown', e => { if (e.button === 0) { e.preventDefault(); drag = { mx: e.clientX, my: e.clientY, x, y, moved: false }; canvas.classList.add('drag'); } }, sig);
  window.addEventListener('mousemove', e => { if (drag) { drag.moved = drag.moved || Math.hypot(e.clientX - drag.mx, e.clientY - drag.my) > 4; x = drag.x + e.clientX - drag.mx; y = drag.y + e.clientY - drag.my; zoomed = true; apply(); } }, sig);
  window.addEventListener('mouseup', e => { const d = drag; drag = null; canvas.classList.remove('drag'); if (d && !d.moved && e.target === canvas) close(); }, sig);      // 点图外面的空处：关掉
  document.body.append(box);
  document.getElementById('app').inert = true;
  ro.observe(canvas);
  show();
}

// 调题目图的范围。pages: [{url, f, w, h}]；cur: {src, rect: [左, 上, 右, 下]（0～1）}。返回 {f, rect} 或 null（取消）
export function cropDialog(pages, cur) {
  return openModal(close => {
    let k = Math.max(0, pages.findIndex(p => p.f === cur.src)), r = cur.src === pages[k].f ? cur.rect.slice() : [0.03, 0.05, 0.97, 0.95];
    const img = el('img', { alt: '', draggable: 'false' }), rect = el('div', { class: 'crop-r' }, el('i', { class: 'n' }), el('i', { class: 's' }), el('i', { class: 'w' }), el('i', { class: 'e' }));
    const inner = el('div', { class: 'crop-in' }, img, rect), stage = el('div', { class: 'crop-box' }, inner);
    const label = el('span', { class: 'p-note' });
    const draw = () => Object.assign(rect.style, { left: r[0] * 100 + '%', top: r[1] * 100 + '%', width: (r[2] - r[0]) * 100 + '%', height: (r[3] - r[1]) * 100 + '%' });
    function show() {
      const p = pages[k], W = stage.clientWidth - 48, H = stage.clientHeight - 40, s = Math.min(W / p.w, H / p.h);
      inner.style.width = Math.round(p.w * s) + 'px'; inner.style.height = Math.round(p.h * s) + 'px';
      img.src = p.url;
      label.textContent = pages.length > 1 ? '第 ' + (k + 1) + ' / ' + pages.length + ' 张' : '';
      draw();
    }
    const turn = d => { const n = k + d; if (n < 0 || n >= pages.length) return; k = n; r = pages[k].f === cur.src ? cur.rect.slice() : [0.03, 0.05, 0.97, 0.95]; show(); };
    rect.addEventListener('mousedown', e => {
      e.preventDefault();
      const kind = e.target.tagName === 'I' ? e.target.className : 'move', b = inner.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY, r0 = r.slice();
      const move = ev => {
        const dx = (ev.clientX - x0) / b.width, dy = (ev.clientY - y0) / b.height, c = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
        if (kind === 'move') { const w = r0[2] - r0[0], h = r0[3] - r0[1], l = c(r0[0] + dx, 0, 1 - w), t = c(r0[1] + dy, 0, 1 - h); r = [l, t, l + w, t + h]; }
        else if (kind === 'n') r[1] = c(r0[1] + dy, 0, r0[3] - 0.03);
        else if (kind === 's') r[3] = c(r0[3] + dy, r0[1] + 0.03, 1);
        else if (kind === 'w') r[0] = c(r0[0] + dx, 0, r0[2] - 0.05);
        else r[2] = c(r0[2] + dx, r0[0] + 0.05, 1);
        draw();
      };
      const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
      window.addEventListener('mousemove', move);
      window.addEventListener('mouseup', up);
    });
    const foot = el('div', { class: 'm-foot', style: { alignItems: 'center' } }, label);
    if (pages.length > 1) foot.append(button('上一张', { kind: 'ghost', size: 'sm', onClick: () => turn(-1) }), button('下一张', { kind: 'ghost', size: 'sm', onClick: () => turn(1) }));
    foot.append(button('取消', { kind: 'secondary', onClick: () => close(null) }), button('就用这块', { kind: 'primary', icon: 'check', onClick: () => close({ f: pages[k].f, rect: r }) }));
    const box = el('div', { class: 'modal crop-m', role: 'dialog', tabindex: '-1' },
      el('div', { class: 'p-head' }, el('h2', { text: '调整题目的范围' }), el('div', { class: 'sub', text: '拖四条边上的圆点，把这道题完整框进去。批改的时候，题目里的图就是从这里来的。' })), stage, foot);
    requestAnimationFrame(show);
    return { box, onKey: (e, c) => { if (e.key === 'Escape') { e.preventDefault(); c(null); } } };
  });
}
