/*
 * AI 阅卷助手 —— 后台"报到"（service worker）
 *
 * 作用：每隔一分钟向本机的「AI阅卷助手」软件报一次到，告诉它"扩展装好了、开着、能连上你"。
 *      软件据此在「浏览器扩展」页显示"运行正常"。软件没开时静默失败，不打扰。
 * 只发三样东西：浏览器名、扩展版本、扩展 ID。不读取、不发送任何网页内容、账号或阅卷数据，
 * 而且只发给本机（127.0.0.1），不出你的电脑。
 * 另外，「只有实验」的页面要连本机的转发程序时，由这里代为转发（见下面的 bridgeFetch）。
 */
'use strict';

const HUB = 'http://127.0.0.1:8760';

function browserName() {
  const ua = navigator.userAgent || '';
  if (/Edg\//.test(ua)) return 'Edge';
  if (/OPR\//.test(ua)) return 'Opera';
  if (/Chrome\//.test(ua)) return 'Chrome';
  return '其他';
}

async function hello() {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 4000);
  try {
    const q = new URLSearchParams({
      v: chrome.runtime.getManifest().version,
      b: browserName(),
      id: chrome.runtime.id,
    });
    await fetch(HUB + '/hello?' + q.toString(), { cache: 'no-store', signal: ctrl.signal });
  } catch (e) {
    /* 软件没开：下一分钟再试 */
  } finally {
    clearTimeout(t);
  }
}

// ---- 替「只有实验」的页面转发请求 ----
// 它的阅卷区是跨域 iframe，浏览器不让网页自己去连本机上的转发程序；扩展后台可以连（manifest 里声明了 127.0.0.1），
// 所以由 inject.js 把页面的请求递过来，这里代为发给本机的转发程序，再把结果交回去。
// 只替 ai2k12.com 的页面转发，只发到 8769 端口，只允许下面几个路径；不读也不改别的任何东西。
const BRIDGE_PORT = 8769;
const BRIDGE_HOST = /(^|\.)ai2k12\.com$/i;
const BRIDGE_PATHS = new Set(['/ping', '/grader.js', '/v1/chat/completions', '/log']);
const pending = new Map(); // 请求编号 -> AbortController（页面点了暂停，就把还没返回的请求掐掉）

async function bridgeFetch(m) {
  const ctrl = new AbortController();
  pending.set(m.id, ctrl);
  const post = m.method === 'POST';
  try {
    const resp = await fetch('http://127.0.0.1:' + BRIDGE_PORT + m.path, {
      method: post ? 'POST' : 'GET',
      headers: post ? { 'Content-Type': 'application/json' } : {},
      body: post ? String(m.body == null ? '' : m.body) : undefined,
      cache: 'no-store',
      signal: ctrl.signal,
    });
    return { status: resp.status, body: await resp.text() };
  } catch (e) {
    return { error: e && e.name === 'AbortError' ? '已取消' : '连不上本机的 AI 阅卷程序' };
  } finally {
    pending.delete(m.id);
  }
}

chrome.runtime.onMessage.addListener((m, sender, sendResponse) => {
  if (!m || (m.yj !== 'fetch' && m.yj !== 'cancel') || sender.id !== chrome.runtime.id) return false;
  let host = '';
  try { host = new URL(sender.url || '').hostname; } catch (e) { /* 取不到来源就当作不认识 */ }
  if (!BRIDGE_HOST.test(host) || typeof m.id !== 'string') { sendResponse({ error: '不认识的来源' }); return false; }
  if (m.yj === 'cancel') {
    const c = pending.get(m.id);
    if (c) c.abort();
    sendResponse({ ok: true });
    return false;
  }
  if (!BRIDGE_PATHS.has(m.path)) { sendResponse({ error: '不允许的路径' }); return false; }
  bridgeFetch(m).then(sendResponse);
  return true; // 异步回复
});

// 定时器可能在浏览器重启后丢失：每次 service worker 醒来都检查一下，没有就补上
function ensureAlarm() {
  chrome.alarms.get('yj-heartbeat', alarm => {
    if (!alarm) chrome.alarms.create('yj-heartbeat', { periodInMinutes: 1 });
  });
}

chrome.runtime.onInstalled.addListener(() => { ensureAlarm(); hello(); });
chrome.runtime.onStartup.addListener(() => { ensureAlarm(); hello(); });
chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name === 'yj-heartbeat') hello(); });

ensureAlarm();
hello();
