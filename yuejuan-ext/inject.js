/*
 * AI 阅卷助手 —— 自动注入版（content script）
 *
 * 作用：在四个阅卷平台的页面上，自动把本地转发程序提供的阅卷面板脚本加载进来，
 *      完全等同于以前在 F12 控制台里粘贴那一行代码，只是现在不用手动做了。
 *
 * 每个平台对应一个本地转发程序（端口不同）。先 ping 一下转发程序：
 *   - 连上了（说明你正要阅卷、程序开着）：注入面板脚本；
 *   - 没连上：页面上方弹一个小提示，告诉你先启动哪个程序，带“重试”按钮，不打扰。
 *
 * 「只有实验」(ai2k12.com) 的阅卷区是嵌在 q.ai2k12.com 里的 iframe（qm.ai2k12.com）。
 * 浏览器不让这种 iframe 里的网页直接访问本机上的程序，所以这一站不能让网页自己去连本机，
 * 改成由扩展后台代它转发：面板脚本 →(window.postMessage)→ 这个脚本 →(扩展消息)→ background.js → 本机转发程序。
 * 面板脚本也是由这里取回来、直接放进页面里的（页面里的 window.__yjBridge 就是"走扩展转发"的标记）。
 */
(() => {
  'use strict';

  const SITES = [
    { re: /(^|\.)xinjiaoyu\.(cn|com)$/i, port: 8765, name: '新教育' },
    { re: /(^|\.)zhixue\.com$/i,          port: 8766, name: '智学网' },
    { re: /(^|\.)haoyuejuan\.com$/i,      port: 8767, name: '阅小二' },
    // frame：只在这一层的页面里注入（q. 是外壳，阅卷区在 qm. 里）
    { re: /(^|\.)ai2k12\.com$/i,          port: 8769, name: '只有实验', bridge: true, frame: /^qm\./i },
  ];

  const site = SITES.find(s => s.re.test(location.hostname));
  if (!site) return;
  if (site.frame && !site.frame.test(location.hostname)) return;
  const PROXY = 'http://127.0.0.1:' + site.port;

  // 防止同一个页面重复注入（SPA 偶尔会二次执行 content script）
  if (window.__yjAssistantInjected) return;

  // ---------- 走扩展转发（只有实验） ----------
  function say(msg) { window.postMessage(Object.assign({ yj: 'fetch-result' }, msg), '*'); }
  function toBackground(m) {
    return new Promise(resolve => {
      try {
        chrome.runtime.sendMessage(m, r => {
          if (chrome.runtime.lastError) resolve({ error: '扩展刚更新过，请刷新这个页面' });
          else resolve(r || { error: '扩展没有回应' });
        });
      } catch (e) {
        resolve({ error: '扩展刚更新过，请刷新这个页面' });
      }
    });
  }
  if (site.bridge) {
    // 面板脚本通过 window.postMessage 发来请求（{ yj: 'fetch', id, path, method, headers, body }），这里转给后台，再把结果发回去
    window.addEventListener('message', ev => {
      const m = ev.data;
      if (ev.source !== window || !m || typeof m !== 'object' || typeof m.id !== 'string') return;
      if (m.yj === 'fetch') {
        toBackground({ yj: 'fetch', id: m.id, path: m.path, method: m.method, body: m.body })
          .then(r => say({ id: m.id, status: r.status, body: r.body, error: r.error }));
      } else if (m.yj === 'fetch-cancel') {
        toBackground({ yj: 'cancel', id: m.id });
      }
    });
  }
  // 向本机转发程序要点东西：返回 { ok, status, body }；连不上 ok 为 false
  function ask(path) {
    if (site.bridge) {
      return toBackground({ yj: 'fetch', id: 'inject-' + Date.now() + Math.random().toString(36).slice(2, 6), path, method: 'GET' })
        .then(r => ({ ok: !r.error && r.status >= 200 && r.status < 300, status: r.status, body: r.body }));
    }
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 4000);
    return fetch(PROXY + path, { cache: 'no-store', signal: ctrl.signal })
      .then(r => { clearTimeout(t); return { ok: r.ok, status: r.status }; })
      .catch(() => { clearTimeout(t); return { ok: false }; });
  }

  // 排查用：把走到了哪一步记在 <html data-yj-trace> 上（页面里能看到），不涉及任何内容
  function trace(step) {
    try {
      const el = document.documentElement;
      el.setAttribute('data-yj-trace', ((el.getAttribute('data-yj-trace') || '') + ' ' + step).trim().slice(-200));
    } catch (e) { /* 不影响正常功能 */ }
  }

  // 注入面板脚本（和以前控制台粘贴那一行完全一样：加一个 <script src=本地转发程序/grader.js>）
  function inject() {
    if (window.__yjAssistantInjected) return;
    window.__yjAssistantInjected = true;
    const s = document.createElement('script');
    if (site.bridge) {
      // 取回面板脚本的内容，交给页面主环境里的 main.js 执行（页面不能自己去连本机程序）。
      // 页面刚打开时页面自己的脚本还在忙，偶尔没执行成功：面板没出现就隔几秒再交一次
      ask('/grader.js').then(r => {
        trace('grader:' + (r.ok ? r.body.length : 'fail'));
        if (!r.ok || !r.body) { window.__yjAssistantInjected = false; banner('load'); return; }
        let tries = 0;
        const give = () => {
          if (document.getElementById('a2g-root') || tries >= 12) { trace(document.getElementById('a2g-root') ? 'panel-ok' : 'panel-missing'); return; }
          tries++;
          window.postMessage({ yj: 'load-grader', code: r.body, port: site.port }, '*');
          setTimeout(give, 2500);
        };
        give();
      });
      return;
    }
    s.src = PROXY + '/grader.js?' + Date.now();
    s.onerror = () => { window.__yjAssistantInjected = false; banner('load'); };
    (document.body || document.documentElement).appendChild(s);
  }

  // 没连上转发程序时的提示条
  let barEl = null;
  function banner(kind) {
    if (barEl) barEl.remove();
    barEl = document.createElement('div');
    barEl.id = 'yj-assistant-banner';
    barEl.style.cssText =
      'position:fixed;left:50%;top:10px;transform:translateX(-50%);z-index:2147483647;' +
      'max-width:92vw;padding:9px 14px;background:#fff7e6;border:1px solid #ffd591;border-radius:8px;' +
      'box-shadow:0 4px 16px rgba(0,0,0,.14);font:13px/1.5 "Microsoft YaHei",sans-serif;color:#ad4e00;' +
      'display:flex;align-items:center;gap:10px;white-space:nowrap';
    const text = kind === 'load'
      ? `AI 阅卷助手：连上了${site.name}的本地程序，但面板脚本没加载成功，点重试再试一次`
      : `AI 阅卷助手：没连上本地的 AI 阅卷程序 —— 请先打开「AI阅卷助手」，确认选的是「${site.name}」并点「启动」，再点重试`;
    const msg = document.createElement('span');
    msg.textContent = text;
    msg.style.whiteSpace = 'normal';
    const retry = document.createElement('button');
    retry.textContent = '重试';
    retry.style.cssText = 'flex:none;padding:2px 12px;border:1px solid #d48806;border-radius:4px;background:#fff;color:#ad4e00;cursor:pointer;font:inherit';
    retry.onclick = () => { barEl.remove(); barEl = null; check(); };
    const close = document.createElement('button');
    close.textContent = '×';
    close.title = '关闭';
    close.style.cssText = 'flex:none;padding:0 6px;border:0;background:transparent;color:#ad4e00;cursor:pointer;font-size:18px;line-height:1';
    close.onclick = () => { barEl.remove(); barEl = null; };
    barEl.append(msg, retry, close);
    (document.body || document.documentElement).appendChild(barEl);
  }

  // ping 转发程序：通了注入，不通提示
  function check() {
    trace('start');
    ask('/ping').then(r => { trace('ping:' + (r.ok ? 'ok' : 'fail')); if (r.ok) inject(); else banner('conn'); });
  }

  check();
})();
