/*
 * AI 阅卷助手 —— 页面主环境里的小加载器（只给「只有实验」用，manifest 里声明 world: MAIN）
 *
 * inject.js 在扩展自己的隔离环境里，从本机转发程序取回阅卷面板脚本后，用 window.postMessage 交给这里；
 * 这里把它当成页面自己的一段脚本执行（等同于以前在 F12 控制台里粘贴那一行代码）。
 * 只做这一件事：不读页面内容，不连任何网络。
 */
(() => {
  'use strict';
  if (window.__yjLoaderReady) return;
  window.__yjLoaderReady = true;
  window.addEventListener('message', ev => {
    const m = ev.data;
    if (ev.source !== window || !m || m.yj !== 'load-grader' || typeof m.code !== 'string') return;
    if (window.__a2Grader) return; // 已经有面板了（重复发来的）
    const s = document.createElement('script');
    s.textContent = 'window.__yjBridge = { v: 1, port: ' + (Number(m.port) || 0) + ' };\n' + m.code;
    (document.head || document.documentElement).appendChild(s);
    s.remove();
  });
})();
