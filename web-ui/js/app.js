'use strict';
/* ---------------- render ---------------- */
function viewEmpty(tab, ws) {
  const need = { summary: 'report/summary.json', mindmap: 'report/mindmap.json', sub: 'report/subtitles.json', quotes: 'report/quotes.json', audio: 'report/pitch.json' }[tab.key];
  return `<div class="modempty">${iconSvg(tab.icon)}
    <h3>${T(tab.key)} · ${T('notGen')}</h3>
    <p><span class="path">${need}</span></p>
    <p>在模块设置中打开分析配置，或生成对应报告后重新导入。</p></div>`;
}
function render() {
  releaseGuideFrames();
  const tabs = visibleModules();
  if (!tabs.some(t => t.key === curTab)) curTab = tabs[0].key;
  if (curTab !== 'summary' && $('#content .guide')) cancelPreview();
  if (stem && (curTab!=='audio' || curWs!==mountedWs)) {
    cancelPreview();
    stem.master.pause();
  }
  releaseStem();
  document.body.classList.toggle('bootmode', !WSS.length);
  const c = $('#content'), rc = $('#rcontent');
  if (curWs < 0 || !WSS.length) {
    $('#rtabs').innerHTML = '';
    $('#leftcol').innerHTML = '';
    return;
  }
  const ws = WSS[curWs];
  const tab = MODMAP[curTab] || MODULES[0];
  const m = ws.meta || {};
  document.title = (m.title || ws.name) + ' · AI Video Analyzer Skill';
  if (mountedWs !== curWs) { mountPlayer(ws); mountedWs = curWs; }
  renderTabs();
  let html;
  if (tab.key === 'summary') html = viewSummary(ws);
  else if (tab.key === 'preview') html = viewPreview(ws);
  else if (tab.key === 'mindmap') html = tabData(ws, 'mindmap') ? viewMindmapTab(ws, ws.reports.mindmap) : viewEmpty(tab, ws);
  else {
    const d = tabData(ws, tab.key);
    if (!d) html = viewEmpty(tab, ws);
    else html = (tab.raw
      ? (tab.key === 'sub' ? viewSub : viewAudio)(ws, d)
      : { quotes: viewQuotes }[tab.key](ws, d));
  }
  c.querySelectorAll(".pv-video video").forEach(v => v.pause());
  c.innerHTML = html;
  if (tab.key==='audio' && $('#track-deck')) selectStem(ws.stems?.[ws.listenTrack] ? ws.listenTrack : 'original');
  const detail = c.querySelector('.pitch-detail');
  if (detail) {
    detail.ontoggle = () => { if (detail.open) drawChart(); };
    requestAnimationFrame(drawChart);
  }
  bindPreviews();
  if (curTab === 'summary') bindSummary(ws);
  if ($('#mmFrame')) bindMindmap();
  rc.classList.remove('editing');
  syncDlg();
  rc.scrollTop = 0;
}
function tabData(ws, key) {
  if (!MODMAP[key].raw) {
    const report = ws.reports[key];
    if (key === 'mindmap' && !reportText(report?.root?.label)) return null;
    if (key === 'quotes' && !report?.items?.some(q => reportText(q?.quote))) return null;
    return report;
  }
  if (key === 'sub') return ws.datasets[ws.captionKey || 'sub'] || ws.datasets.asr;
  return key === 'audio' ? ws.datasets.pitch : ws.datasets.cuts;
}

/* ---------------- 右栏 tabs ---------------- */
function renderTabs() {
  const el = $('#rtabs'); el.innerHTML = '';
  visibleModules().forEach(t => {
    const b = document.createElement('button');
    b.dataset.module = t.key;
    b.className = 'rtab' + (curTab === t.key ? ' on' : '');
    b.innerHTML = `${iconSvg(t.icon)}<span>${T(t.key)}</span>`;
    b.onclick = () => { curTab = t.key; lastDlgSeg = -1; render(); };
    el.appendChild(b);
  });
}

/* ---------------- 全局事件 ---------------- */
document.addEventListener('click', e => {
  const part = e.target.closest('button[data-replay]');
  if (part) return replayItem(Number(part.dataset.replay), Number(part.dataset.end));
  const track = e.target.closest('button[data-track]');
  if (track && !track.classList.contains('on')) return selectStem(track.dataset.track);
  const listen = e.target.closest('.listen[data-from]');
  if (listen) return listenAround(Number(listen.dataset.from), Number(listen.dataset.until));
  const locate = e.target.closest('button[data-locate]');
  if (locate && media) {
    cancelPreview();
    media.pause();
    media.currentTime = Number(locate.dataset.locate);
    return;
  }
  const story = e.target.closest('button[data-story]');
  if (story && curTab === 'preview') {
    WSS[curWs].useDraft = story.dataset.story === 'draft';
    render();
    return;
  }
  const caption = e.target.closest('button[data-caption]');
  if (caption && curTab === 'sub') {
    WSS[curWs].captionKey = caption.dataset.caption;
    render();
    return;
  }
  const g = e.target.closest('[data-goto]');
  if (g) { const el = document.getElementById(g.dataset.goto);
    if (el) { const rc = document.getElementById('rcontent');
      rc.scrollTop += el.getBoundingClientRect().top - rc.getBoundingClientRect().top - 18; }
    return; }
  const fig = e.target.closest('.fig');
  if (fig && fig.dataset.alts) {
    const alts = fig.dataset.alts.split('|');
    fig.dataset.rot = ((+fig.dataset.rot || 0) + 1) % alts.length;
    fig.querySelector('img').src = alts[fig.dataset.rot];
    return;
  }
  // Freeze the selected frame, especially the last frame before a cut.
  const thumb = e.target.closest('.pv-frames img[data-t]');
  if (thumb && media) {
    media.pause();
    media.currentTime = Number(thumb.dataset.t);
    return;
  }
  const tEl = e.target.closest('[data-t]');
  if (tEl && !e.target.closest('.dlg-row')) { seek(parseFloat(tEl.dataset.t)); return; }
  const dlg = e.target.closest('.dlg-row');
  if (dlg) seek(parseFloat(dlg.dataset.t));
});

window.addEventListener('resize', () => { if (curTab) render(); });

/* ---------------- 启动页 i18n ---------------- */
function renderBoot() {
  updateSettingsButtons();
  for (const button of [$('#btnDemo'), $('#bootDemo')]) {
    button.innerHTML = iconSvg('demo');
    button.title = T('openDemo');
    button.setAttribute('aria-label', button.title);
    button.onclick = () => openLinkedProject(DEMO_PROJECT);
  }
  const t = k => T(k);
  const el = id => document.getElementById(id);
  if (!el('bootEyebrow')) return;
  el('bootEyebrow').textContent = t('bootEyebrow');
  el('bootTitle').innerHTML = `${t('bootTitle1')}<br><span>${t('bootTitle2')}</span>`;
  el('bootDesc').textContent = t('bootDesc');
  el('bootCardTitle').textContent = t('bootCardTitle');
  el('bootCardDesc').textContent = t('bootCardDesc');
  el('bootOpenBtn').textContent = t('bootBtn');
  el('bootFoot').textContent = t('bootFoot');
  el('bootOpenBtn').onclick = () => document.getElementById('dir').click();
  const ld = el('bootLangDrop');
  if (ld) {
    ld.innerHTML = [['zh','中文'],['en','English'],['ja','日本語']].map(([v, n]) =>
      `<button class="boot-lang-item${LANG === v ? ' on' : ''}" data-lang="${v}">${n}${LANG === v ? ' <span style="color:rgb(var(--accent))">✓</span>' : ''}</button>`).join('');
    ld.querySelectorAll('.boot-lang-item').forEach(b => b.onclick = e => {
      e.stopPropagation();
      LANG = b.dataset.lang;
      saveSetting('va-lang', LANG);
      $('#bootLangDrop').classList.remove('show');
      renderBoot(); if (WSS.length) { renderTabs(); render(); }
    });
  }
}

/* boot */
$('#bootLangBtn').onclick = e => { e.stopPropagation(); renderLangDrop(); $('#bootLangDrop').classList.toggle('show'); };
document.addEventListener('click', e => {
  if (!e.target.closest('#bootLangDrop') && !e.target.closest('#bootLangBtn')) {
    const ld = document.getElementById('bootLangDrop');
    if (ld) ld.classList.remove('show');
  }
});
renderBoot();
render();
openLinkedProject();
