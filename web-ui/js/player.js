'use strict';
function infoHtml(ws, mediaEl) {
  const m = ws.meta || {};
  const f = ws.video || ws.audio;
  const res = mediaEl && mediaEl.videoWidth ? `${mediaEl.videoWidth} × ${mediaEl.videoHeight}` :
    (ws.video ? '<span id="kvRes" style="color:var(--muted)">…</span>' : '—');
  const size = f && f.size ? (f.size / 1048576).toFixed(1) + ' MB' : '—';
  const row = (k, v) => `<div class="k">${k}</div><div class="v">${v}</div>`;
  return `<div class="kv">
    ${row(T('fFile'), f ? shotText(f.name) : '—')}
    ${row(T('fRes'), res)}
    ${row(T('fDur'), m.duration ? fmtS(m.duration) : '—')}
    ${row(T('fSize'), size)}
    ${row(T('fLang'), shotText(tabData(ws, 'sub')?.language) || '—')}
    ${row(T('fCreated'), (m.created || m.date) ? shotText((m.created || m.date).slice(0, 16).replace('T', ' ')) : '—')}
    ${(m.tags || []).length ? row(T('fTags'), shotText(m.tags.join(' / '))) : ''}
  </div>`;
}

/* ---------------- 章节数据 ---------------- */
function chapters(ws) {
  const shots = ws.datasets.cuts?.cuts || [];
  if (shots.length && shots.every(c => c.title && c.desc))
    return shots.map(c => ({t:c.start, end:c.end, title:c.title, desc:c.desc}));
  const ev = ws.reports.timeline?.events;
  if (ev && ev.length) return ev.map(e => ({ t: e.t || 0, end: e.end ?? e.t, title: e.title, desc: e.desc || '' }));
  const secs = ws.reports.minutes?.sections || [];
  return secs.map(s => ({ t: s.t_start ?? 0, end: s.t_end ?? (s.t_start ?? 0), title: s.heading, desc: '' }));
}

/* ---------------- 播放器 + 摘要 (左栏) ---------------- */
const PLAY_SVG = iconSvg('play'), PAUSE_SVG = iconSvg('pause');
const CH_COLORS = ['rgb(var(--accent))', 'rgb(var(--positive))', 'rgb(var(--caution))', 'rgb(var(--negative))'];
function mountPlayer(ws) {
  releaseStem();
  cancelPreview();
  const lc = $('#leftcol');
  if (media) {
    media.onplay = media.onpause = media.ontimeupdate = media.onloadedmetadata = null;
    media.pause();
    media = null;
  }
  if (!ws.video && !ws.audio) {
    lc.innerHTML = `<div class="modempty">${T('noMedia')}</div>`;
    mountedWs = WSS.indexOf(ws);
      return;
  }
  if (!ws.url) ws.url = mediaUrl(ws.video || ws.audio);
  const isVideo = !!ws.video;
  const chs = chapters(ws);
  const mediaEl = isVideo ? `<video src="${ws.url}" playsinline></video>`
    : `<div style="color:var(--muted);display:flex;align-items:center;gap:10px;padding:26px 16px;justify-content:center">${iconSvg('volume2')}<b style="color:var(--ink)">${ws.audio.name}</b></div><audio class="hidden-audio" src="${ws.url}" style="display:none"></audio>`;
  lc.innerHTML = `<div class="pcard">${mediaEl}
      <div class="prow2">
        <button class="playbtn" title="播放/暂停">${PLAY_SVG}</button>
        <span class="time-display num"><b id="tcur">0:00.00</b> / ${fmtS(ws.meta?.duration || 0)}</span>
        <div class="ptrack">${chs.map((c, i) =>
          `<div class="pseg" style="width:${Math.max(0, (c.end - c.t) / (ws.meta?.duration || c.end || 1) * 100)}%;background:${CH_COLORS[i % 4]}"></div>`).join('')}<div class="pfill"></div></div>
        <button class="iconbtn" id="btnPrev" title="上一章节">${iconSvg('skipBack')}</button>
        <button class="iconbtn" id="btnNext" title="下一章节">${iconSvg('skipForward')}</button>
        <div class="speed-controls">${[1, 1.5, 2].map(sp => `<button class="speed-button${sp === 1 ? ' active' : ''}" data-s="${sp}">${sp}x</button>`).join('')}</div>
      </div></div>
    <div class="ltabwrap">
      <div class="ltabs">
        <button class="ltab on" data-lt="info">${T('infoLabel')}</button>
        <button class="ltab" data-lt="md">${T('summaryLabel')}</button>
      </div>
      <div class="md-body" id="ltinfo">${infoHtml(ws, media)}</div>
      <div class="md-body" id="ltmd" style="display:none">${summaryMd(ws)}</div>
    </div>`;
  lc.querySelectorAll('.ltab').forEach(b => b.onclick = () => {
    lc.querySelectorAll('.ltab').forEach(x => x.classList.toggle('on', x === b));
    $('#ltmd').style.display = b.dataset.lt === 'md' ? '' : 'none';
    $('#ltinfo').style.display = b.dataset.lt === 'info' ? '' : 'none';
  });
  mountedWs = WSS.indexOf(ws);
  media = lc.querySelector(isVideo ? 'video' : 'audio');
  media.onloadedmetadata = () => {
    const el = $('#kvRes');
    if (el && media.videoWidth) el.textContent = `${media.videoWidth} × ${media.videoHeight}`;
  };
  media.ontimeupdate = () => {
    const dur = media.duration || ws.meta?.duration || 1;
    const tc = lc.querySelector('#tcur');
    if (tc) tc.textContent = fmt(media.currentTime);
    const fill = lc.querySelector('.pfill');
    if (fill) fill.style.width = Math.min(100, media.currentTime / dur * 100) + '%';
    if (curTab === 'sub') syncDlg();
    if (curTab === 'summary') syncSummary();
  };
  lc.querySelector('.playbtn').onclick = () => {
    const player=stem?.player || media;
    if (player.paused) player.play().catch(()=>toast('音视频未能播放，请重试'));
    else player.pause();
  };
  media.onplay = () => lc.querySelector('.playbtn').innerHTML = PAUSE_SVG;
  media.onpause = () => lc.querySelector('.playbtn').innerHTML = PLAY_SVG;
  lc.querySelector('#btnPrev').onclick = () => stepChapter(ws, chs, -1);
  lc.querySelector('#btnNext').onclick = () => stepChapter(ws, chs, 1);
  lc.querySelector('.ptrack').onclick = e => {
    const r = e.currentTarget.getBoundingClientRect();
    cancelPreview();
    media.currentTime = (e.clientX - r.left) / r.width * (media.duration || ws.meta?.duration || 0);
  };
  lc.querySelectorAll('.speed-button').forEach(b => b.onclick = () => {
    media.playbackRate = parseFloat(b.dataset.s);
    lc.querySelectorAll('.speed-button').forEach(x => x.classList.toggle('active', x === b));
  });
}
let stopPreview = null;
function cancelPreview() {
  if (stopPreview) stopPreview();
  stopPreview = null;
}
function listenAround(from, until) {
  replayItem(Math.max(0, from - .8), until + .8);
}
function replayItem(from, until) {
  if (!media) return toast('该工作区没有视频/音频');
  cancelPreview();
  const player = stem?.player || media;
  player.currentTime = from;
  let raf;
  const check = () => {
    if (player.currentTime < until) return;
    cancelPreview();
    player.pause();
    player.currentTime = until;
  };
  function tick() {
    raf = requestAnimationFrame(tick);
    check();
  }
  player.play().then(() => {
    if (stopPreview === cleanup) tick();
  }).catch(() => {
    if (stopPreview === cleanup) {
      cancelPreview();
      toast('音视频未能播放，请重试');
    }
  });
  player.addEventListener('timeupdate', check);
  player.addEventListener('pause', cancelPreview);
  stopPreview = cleanup;
  function cleanup() {
    cancelAnimationFrame(raf);
    player.removeEventListener('timeupdate', check);
    player.removeEventListener('pause', cancelPreview);
  }
}
function seek(t) {
  cancelPreview();
  if (!media) return toast('该工作区没有视频/音频');
  const player=stem?.player || media;
  player.currentTime=t;
  player.play().catch(()=>toast('音视频未能播放，请重试'));
}
function stepChapter(ws, chs, dir) {
  if (!chs.length || !media) return;
  const cur = chs.findIndex((c, i) => media.currentTime >= (c.t || 0) && media.currentTime < (c.end ?? chs[i + 1]?.t ?? 1e9));
  const ni = Math.max(0, Math.min(chs.length - 1, (cur < 0 ? 0 : cur) + dir));
  seek(chs[ni].t);
}

/* ---------------- 左栏拖拽调宽 ---------------- */
(function initGrip() {
  const grip = $('#grip'), lc = $('#leftcol');
  const saved = parseInt(readSetting('va-leftw') || '0');
  if (saved >= 300 && saved <= 760) lc.style.width = saved + 'px';
  grip.addEventListener('mousedown', e => {
    e.preventDefault();
    grip.classList.add('dragging'); document.body.classList.add('col-drag');
    const move = ev => {
      const w = Math.max(300, Math.min(760, ev.clientX - lc.getBoundingClientRect().left));
      lc.style.width = w + 'px';
    };
    const up = () => {
      grip.classList.remove('dragging'); document.body.classList.remove('col-drag');
      saveSetting('va-leftw', String(Math.round(lc.getBoundingClientRect().width)));
      document.removeEventListener('mousemove', move); document.removeEventListener('mouseup', up);
      if (curTab === 'audio') drawChart();
    };
    document.addEventListener('mousemove', move); document.addEventListener('mouseup', up);
  });
})();

/* 左侧摘要 */
function chapterNotes(r, index, compact=false) {
  const sections = r.sections || [];
  const rows = (Array.isArray(r.aesthetics) ? r.aesthetics : []).filter(a => {
    if (!Number.isFinite(a?.t) || a.t < 0 ||
        ![a.aspect,a.observation,a.effect].every(x => typeof x==='string' && x.trim() && !x.includes('TODO'))) return false;
    const owner = sections.findLastIndex(s => s.t_start <= a.t && (s.t_end == null || a.t < s.t_end));
    return owner === index;
  }).sort((a,b) => a.t - b.t);
  if (!rows.length) return '';
  return `<aside class="look-notes"><b>美学拆解</b>${rows.map(a => `<div class="look-row">
    <strong>${shotText(a.aspect)}<button class="tchip" data-locate="${a.t}" title="定位并暂停">${fmt(a.t)}</button></strong>
    ${shotText(a.effect)}${compact ? '' : `<small>${shotText(a.observation)}</small>`}
  </div>`).join('')}</aside>`;
}

function summaryMd(ws) {
  const r = ws.reports.minutes;
  if (!r || r.overview?.startsWith('TODO')) return `<div class="modempty">report/minutes.json · ${T('notGen')}</div>`;
  const html = [mdRender(r.overview || '')];
  (r.sections || []).forEach((s, i) => {
    const tm = s.t_start != null ? ` [[t:${s.t_start}|▶ ${fmt(s.t_start)}${s.t_end != null ? '-' + fmt(s.t_end) : ''}]]` : '';
    html.push(mdRender([`### ${s.heading}${tm}`, ...(s.points || []).map(x => '- ' + x)].join('\n')), chapterNotes(r,i,true));
  });
  return html.join('') + chapterNotes(r,-1,true);
}
function mdRender(md) {
  const esc = t => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const inline = t => esc(t)
    .replace(/\[\[t:([0-9.]+)\|([^\]]+)\]\]/g, '<span class="md-tchip" data-t="$1">$2</span>')
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/`([^`]+)`/g, '<code>$1</code>');
  const out = [];
  let inUl = false;
  for (const raw of md.split('\n')) {
    const line = raw.trimEnd();
    if (/^#{2,4}\s/.test(line)) { if (inUl) { out.push('</ul>'); inUl = false; } out.push(`<h3>${inline(line.replace(/^#{2,4}\s/, ''))}</h3>`); }
    else if (/^[-*]\s/.test(line)) { if (!inUl) { out.push('<ul>'); inUl = true; } out.push(`<li>${inline(line.slice(2))}</li>`); }
    else if (line.trim() === '') { if (inUl) { out.push('</ul>'); inUl = false; } }
    else { if (inUl) { out.push('</ul>'); inUl = false; } out.push(`<p>${inline(line)}</p>`); }
  }
  if (inUl) out.push('</ul>');
  return out.join('');
}
