'use strict';
/* 思维导图: mermaid iframe */
function mindmapCode(root) {
  const clean = t => String(t).replace(/[()（）:;]/g, ' ').trim() || '-';
  const walk = (n, depth, out) => {
    out.push('  '.repeat(depth) + clean(n.label));
    (n.children || []).forEach(c => walk(c, depth + 1, out));
  };
  const lines = ['mindmap'];
  walk(root, 1, lines);
  return lines.join('\n');
}
function viewMindmapTab(ws, r) {
  mmZoom = 1;
  const root = (r && r.root) || { label: '(空)' };
  const code = mindmapCode(root).replace(/</g, '&lt;');
  const doc = `<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
  body { margin:0; background:#1a1b1e; height:100vh; overflow:hidden; }
  #vp { position:fixed; inset:0; overflow:hidden; cursor:grab; display:flex;
        justify-content:center; align-items:center; }
  #vp.drag { cursor:grabbing; }
  #vp svg { transform-origin:0 0; }
  #mini { position:fixed; left:12px; bottom:12px; width:150px; height:96px;
          background:rgba(255,255,255,.05); border:1px solid rgba(255,255,255,.18);
          border-radius:6px; overflow:hidden; z-index:10; }
  #mini-inner { position:absolute; left:0; top:0; transform-origin:0 0; }
  #mini-view { position:absolute; border:1px solid #e8975a; background:rgba(232,151,90,.18);
               pointer-events:none; }
  #mmerr { color:#8a8f99; font:12px sans-serif; padding:20px; display:none; }
</style></head><body>
<div id="vp"><pre class="mermaid">${code}</pre></div>
<div id="mini"><div id="mini-inner"></div><div id="mini-view"></div></div>
<div id="mmerr">mermaid CDN 加载失败，请检查网络后刷新</div>
<script>
  let S = 1, TX = 0, TY = 0;
  const vp = document.getElementById('vp');
  const inner = document.getElementById('mini-inner');
  const view = document.getElementById('mini-view');
  function apply() {
    const svg = vp.querySelector('svg'); if (!svg) return;
    svg.style.transformOrigin = '0 0';
    svg.style.transform = 'translate(' + TX + 'px,' + TY + 'px) scale(' + S + ')';
    updateMini();
  }
  function updateMini() {
    const svg = vp.querySelector('svg'); if (!svg) return;
    let w = 800, h = 600;
    try { const bb = svg.getBBox(); if (bb.width) { w = bb.width; h = bb.height; } } catch (err) {}
    const k = Math.min(134 / w, 84 / h);
    let c = inner.querySelector('svg');
    if (!c) { c = svg.cloneNode(true); inner.appendChild(c); }
    c.style.transformOrigin = '0 0';
    c.style.transform = 'scale(' + k + ')';
    const vw = vp.clientWidth / S, vh = vp.clientHeight / S;
    const vx = -TX / S, vy = -TY / S;
    view.style.left = (8 + vx * k) + 'px';
    view.style.top = (6 + vy * k) + 'px';
    view.style.width = Math.max(8, vw * k) + 'px';
    view.style.height = Math.max(6, vh * k) + 'px';
  }
  document.body.addEventListener('wheel', function (e) {
    e.preventDefault();
    S = Math.max(0.3, Math.min(4, S + (e.deltaY > 0 ? -0.25 : 0.25)));
    apply();
    parent.postMessage({ type: 'mmzoom', z: S }, '*');
  }, { passive: false });
  let drag = null;
  vp.addEventListener('mousedown', function (e) {
    drag = { x: e.clientX, y: e.clientY, tx: TX, ty: TY }; vp.classList.add('drag');
  });
  window.addEventListener('mousemove', function (e) {
    if (!drag) return;
    TX = drag.tx + e.clientX - drag.x; TY = drag.ty + e.clientY - drag.y; apply();
  });
  window.addEventListener('mouseup', function () { drag = null; vp.classList.remove('drag'); });
  new MutationObserver(function () {
    if (vp.querySelector('svg')) { apply(); updateMini(); }
  }).observe(vp, { childList: true, subtree: true });
  window.addEventListener('message', function (e) {
    if (e.data && e.data.type === 'mmzoomset') { S = e.data.z; apply(); }
  });
  (function loadMermaid(urls, i) {
    if (i >= urls.length) { document.getElementById('mmerr').style.display = 'block'; return; }
    const sc = document.createElement('script');
    sc.src = urls[i];
    sc.onload = function () { mermaid.initialize({ startOnLoad: true, theme: 'dark', securityLevel: 'loose' }); };
    sc.onerror = function () { loadMermaid(urls, i + 1); };
    document.head.appendChild(sc);
  })([
    'https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js',
    'https://unpkg.com/mermaid@10.9.1/dist/mermaid.min.js',
    'https://cdnjs.cloudflare.com/ajax/libs/mermaid/10.9.1/mermaid.min.js'
  ], 0);
<\/script></body></html>`;

  return `${hero(ws, '思维导图')}
    <div class="note-quote" style="margin-bottom:14px">report/mindmap.json → mermaid 渲染（需联网加载 CDN）· 滚轮或按钮缩放</div>
    <div class="mm-wrap">
      <iframe class="mm-frame" id="mmFrame" sandbox="allow-scripts" srcdoc="${doc.replaceAll('&', '&amp;').replace(/"/g, '&quot;')}"></iframe>
      <div class="zoom-ctl">
        <button id="mmZoomOut" title="缩小">−</button>
        <span class="num" id="mmZoomVal">100%</span>
        <button id="mmZoomIn" title="放大">＋</button>
        <button id="mmZoomReset" title="重置">1:1</button>
      </div>
    </div>`;
}
let mmZoom = 1;
function setMmZoom(z) {
  mmZoom = Math.max(0.3, Math.min(4, z));
  const v = document.getElementById('mmZoomVal');
  if (v) v.textContent = Math.round(mmZoom * 100) + '%';
}
window.addEventListener('message', e => {
  if (e.source === $('#mmFrame')?.contentWindow && e.data?.type === 'mmzoom' && Number.isFinite(e.data.z))
    setMmZoom(e.data.z);
});

function bindMindmap() {
  const zoom = z => {
    setMmZoom(z);
    $('#mmFrame').contentWindow.postMessage({type:'mmzoomset', z:mmZoom}, '*');
  };
  $('#mmZoomIn').onclick = () => zoom(mmZoom + .25);
  $('#mmZoomOut').onclick = () => zoom(mmZoom - .25);
  $('#mmZoomReset').onclick = () => zoom(1);
}
