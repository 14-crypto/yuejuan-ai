// 扩展图标点开的小面板：第一行是「AI阅卷助手」软件开没开，下面是四个阅卷网站各自的服务开没开
const SITES = [
  { port: 8760, name: 'AI阅卷助手 软件', hub: true },
  { port: 8765, name: '新教育' },
  { port: 8766, name: '智学网' },
  { port: 8767, name: '阅小二' },
  { port: 8769, name: '只有实验' },
];

const list = document.getElementById('list');
for (const s of SITES) {
  const row = document.createElement('div');
  row.className = 'row';
  row.innerHTML =
    `<span class="dot" id="dot-${s.port}"></span>` +
    `<span class="name">${s.name}${s.hub ? '' : ' <small>端口 ' + s.port + '</small>'}</span>` +
    `<span class="state" id="state-${s.port}">检测中…</span>`;
  list.appendChild(row);
}

function ping(s) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 3500);
  fetch('http://127.0.0.1:' + s.port + '/ping', { cache: 'no-store', signal: ctrl.signal })
    .then(r => r.ok ? r.json() : Promise.reject())
    .then(d => set(s, true, s.hub ? '已打开'
      : '已运行' + (d && typeof d.logCount === 'number' ? '（' + d.logCount + ' 篇）' : '')))
    .catch(() => set(s, false, s.hub ? '未打开' : '未启动'))
    .finally(() => clearTimeout(t));
}

function set(s, on, text) {
  const dot = document.getElementById('dot-' + s.port);
  const st = document.getElementById('state-' + s.port);
  dot.className = 'dot ' + (on ? 'on' : 'off');
  st.className = 'state ' + (on ? 'on' : 'off');
  st.textContent = text;
}

SITES.forEach(ping);
