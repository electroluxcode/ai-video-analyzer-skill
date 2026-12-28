'use strict';
/* 音频分析 */
function aggNotes(pitch) {
  if (!pitch.length) return [];
  const gap = Math.max(0.15, (pitch[pitch.length - 1].t - pitch[0].t) / pitch.length * 4);
  const TOL = 1.2;
  const out = []; let seg = null;
  for (const x of pitch) {
    if (seg && x.t - seg.end <= gap && Math.abs(x.midi - seg.sum / seg.n) <= TOL) {
      seg.end = x.t; seg.sum += x.midi; seg.n++;
    } else {
      if (seg && seg.end - seg.start >= 0.1) out.push(seg);
      seg = { start: x.t, end: x.t, sum: x.midi, n: 1 };
    }
  }
  if (seg && seg.end - seg.start >= 0.1) out.push(seg);
  return out.map(s => ({ start: s.start, end: s.end, midi: s.sum / s.n }));
}
const hsl = m => `hsl(${((Math.round(m) % 12) + 12) % 12 * 30},60%,62%)`;
function editReport(edits) {
  if (!edits) return '<p class="edit-hint">旧工作区仅有音高数据。重新分析音频可定位停顿。</p>';
  const rows = edits.events || [];
  const tips = {
    '全片近静音':'先确认原片是否有声，避免误删整段。',
    '片头留白':'检查开场画面，决定是否从声音进入处起剪。',
    '片尾留白':'检查片尾画面和淡出，再决定是否收紧结尾。',
    '片中停顿':'听一下前后衔接，保留必要的换气或停顿。',
    '人声进入前':'可用作片头。人声出现前可能已有伴奏。',
    '人声停顿':'可考虑切画面或加转场，注意保留伴奏。',
    '字幕空档':'两句字幕之间的间隔，可能仍有对白或环境声。'
  };
  const total = rows.length ? `${rows.length} 处间隔` : '没有达到最短时长的停顿';
  return `<details open class="fold edit-list">${foldHeader('clock','剪辑参考',total)}<div class="fold-body">
    <p class="edit-hint">最短停顿 ${Number(edits.minimum)} 秒 · ${edits.vocals?'原片与分离人声轨分别检测':'原片检测'}<br>点时间码定位并暂停，点「试听」连同前后各 0.8 秒播放。</p>
    ${rows.map(e => `<div class="edit-row">
      <div class="edit-copy"><b>${shotText(e.label)}</b><span class="num">${(e.end-e.start).toFixed(2)} 秒</span>
        <small>${shotText(tips[e.label])}</small></div>
      <span class="num"><button data-locate="${Number(e.start)}">${fmt(e.start)}</button> – <button data-locate="${Number(e.end)}">${fmt(e.end)}</button></span>
      <button class="listen" data-from="${Number(e.start)}" data-until="${Number(e.end)}">▶ 试听</button>
    </div>`).join('')}</div></details>`;
}
const trackNames = {original:'原片', vocals:'人声', music:'配乐', effects:'音效'};
const trackMeta = {
  original:['volume2','#97a8f9','原片混音。先定位画面，再切换分轨比较同一时刻。'],
  vocals:['mic','#65cbb6','单独听人声，核对进入时间、换气和停顿。'],
  music:['audioLines','#ceb0ff','单独听配乐，核对起音与切镜的先后。'],
  effects:['target','#ebac76','单独听音效，核对短促峰值与动作或花字是否同步。']
};
let stem = null;
function releaseStem() {
  if (!stem) return;
  const {player,master,muted,events,url} = stem;
  stem = null;
  events.abort();
  master.playbackRate=player.playbackRate;
  player.pause();
  player.removeAttribute('src');
  player.load();
  if (url) URL.revokeObjectURL(url);
  master.muted = muted;
}
function selectStem(name) {
  const ws=WSS[curWs], master=media, deck=$('#track-deck');
  const file=name==='original' ? ws.video || ws.audio : ws.stems?.[name];
  if (!master || !file || !deck || !trackMeta[name]) return;
  const edits=ws.datasets.pitch.edits, wave=edits.waveforms?.[name];
  const [icon,color,description]=trackMeta[name];
  const resume=!master.paused || (stem && !stem.player.paused), at=master.currentTime;
  if (resume) master.pause();
  const volume=stem?.player.volume ?? master.volume, silent=stem?.player.muted ?? master.muted;
  releaseStem();
  ws.listenTrack=name;
  document.querySelectorAll('button[data-track]').forEach(b=>{
    const active=b.dataset.track===name;
    b.classList.toggle('on',active);
    b.setAttribute('aria-pressed',String(active));
  });
  const url=name==='original' ? null : mediaUrl(file);
  const src=url || ws.url;
  deck.style.setProperty('--track',color);
  deck.innerHTML=`<div class="track-head">${iconSvg(icon)}<b>${trackNames[name]}</b>
    <small class="num">${shotText(file.name)}</small><a download>${name==='original'?'下载原片':'下载此轨'} ↓</a></div>
    ${wave?.bars?.length ? `<button class="track-wave" title="点击波形定位" aria-label="点击波形定位">
      <svg viewBox="0 0 ${wave.bars.length*5} 110" preserveAspectRatio="none" aria-hidden="true">
      <path d="${wave.bars.map((v,i)=>`M${i*5+2} ${55-Math.max(1,v)/2}v${Math.max(1,v)}`).join('')}"/></svg></button>` : ''}
    <audio controls preload="metadata" aria-label="${trackNames[name]}试听"></audio>
    <p class="edit-hint">${wave?.quiet?'这条分轨信号很弱，可能听不到清晰的'+trackNames[name]+'。':''}${description}</p>
    <p role="alert" class="track-error" hidden></p>`;
  const link=deck.querySelector('a');
  link.href=src; link.download=file.name;
  const player=deck.querySelector('audio'), events=new AbortController();
  const current=stem={master,player,url,events,muted:master.muted};
  const on=(node,event,fn)=>node.addEventListener(event,fn,{signal:events.signal});
  master.muted=true;
  player.volume=volume; player.muted=silent;
  player.playbackRate=master.playbackRate;
  function fail(err) {
    if (stem!==current || err?.name==='AbortError') return;
    master.pause(); player.pause();
    const hint=deck.querySelector('.track-error');
    hint.hidden=false;
    hint.textContent=trackNames[name]+'播放失败，请检查文件或使用本轨播放器重试。';
  }
  // Only the visible audio control outputs sound. Both transports operate the same timeline.
  const syncing = new Map();
  let switching=resume;
  function align(from,to,tolerance=.01) {
    if (!to.readyState || Math.abs(from.currentTime-to.currentTime)<=tolerance) return;
    syncing.set(to,from.currentTime);
    to.currentTime=from.currentTime;
  }
  function cursor() {
    const duration=master.duration || ws.meta?.duration;
    if (duration) deck.style.setProperty('--cursor',Math.min(100,master.currentTime/duration*100)+'%');
  }
  for (const [from,to] of [[master,player],[player,master]]) {
    on(from,from===master?'play':'playing',()=>{
      if (from===player) switching=false;
      if (from.paused || !to.paused) return;
      align(from,to);
      to.play().catch(fail);
    });
    on(from,'pause',()=>{
      if (switching && from===master) return;
      if (from.paused && !to.paused) to.pause();
    });
    on(from,'seeking',()=>{
      if (Math.abs((syncing.get(from) ?? -1)-from.currentTime)>.02) align(from,to);
    });
    on(from,'seeked',()=>syncing.delete(from));
    on(from,'ratechange',()=>{
      if (from===master && master.playbackRate===current.correctedRate) return;
      if (to.playbackRate!==from.playbackRate) to.playbackRate=from.playbackRate;
    });
  }
  on(master,'timeupdate',cursor);
  // Correct the muted picture, never repeatedly seek the audible stream.
  function followAudio() {
    if (player.paused || player.seeking || master.paused || master.seeking) return;
    const diff=player.currentTime-master.currentTime;
    if (Math.abs(diff)>.45) return align(player,master);
    const correction=Math.abs(diff)<.025 ? 0 : Math.max(-.12,Math.min(.12,diff*1.5));
    current.correctedRate=player.playbackRate*(1+correction);
    if (master.playbackRate!==current.correctedRate) master.playbackRate=current.correctedRate;
  }
  on(player,'playing',followAudio);
  on(player,'timeupdate',followAudio);
  on(player,'error',fail);
  on(player,'loadedmetadata',cursor);
  const bar=deck.querySelector('.track-wave');
  if (bar) bar.onclick=e=>{
    cancelPreview();
    const bounds=bar.getBoundingClientRect();
    master.currentTime=Math.max(0,Math.min(1,(e.clientX-bounds.left)/bounds.width))*(master.duration || ws.meta.duration);
    cursor();
  };
  player.src=src;
  if (at>0) {
    syncing.set(player,at);
    player.currentTime=at;
  }
  cursor();
  if (resume) player.play().catch(fail);
  $('#track-cues').innerHTML=trackCues(ws,edits,name);
}
function soundPanel(ws,edits) {
  const tracks=Object.keys(edits?.tracks || {}).filter(k=>ws.stems?.[k] && trackNames[k]);
  if (!tracks.length) return '';
  return `<section class="sound-panel"><h2>分轨试听</h2><div class="sumnav">
    ${['original',...tracks].map(k=>`<button data-track="${k}" aria-controls="track-deck">${trackNames[k]}</button>`).join('')}</div>
    <div class="track-deck" id="track-deck"></div><div id="track-cues"></div></section>`;
}
function trackCues(ws,edits,name) {
  const cuts=ws.datasets.cuts?.cuts || [];
  const [title,tip]={
    original:['声画卡点','汇总音效峰值及距切点 0.10 秒内的配乐起音。切换分轨可单独核对。'],
    vocals:['人声进出','根据人声轨的停顿定位进出点，试听前后各 0.8 秒。'],
    music:['配乐起音','按时间列出配乐中较突出的起音，可对照切镜与画面动作。'],
    effects:['音效峰值','逐处试听短促峰值，检查是否对应动作或花字。分离结果可能串音。']
  }[name];
  const events=name==='vocals' ? (edits.events || []).filter(e=>e.track==='vocals').flatMap(e=>[
    ...(e.start>.02 ? [{t:e.start,label:'人声停下'}] : []),
    ...(e.end < ws.meta.duration-.05 ? [{t:e.end,label:'人声进入'}] : [])
  ]) : (edits.accents || []).filter(a=>name==='original' || a.track===name);
  const rows=events.map(a=>{
    const cut=cuts.find(c=>c.start<=a.t && a.t<c.end);
    const near=cuts.filter(c=>c.n>0 && Math.abs(c.start-a.t)<=.1).sort((x,y)=>Math.abs(x.start-a.t)-Math.abs(y.start-a.t))[0];
    return {...a,cut,near};
  }).filter(a=>name!=='original' || a.near || a.track==='effects');
  const empty=name==='effects'?'没有检测到明显的独立音效峰值。':name==='vocals'?'人声轨没有可定位的明显进出点。':'没有达到筛选条件的起音。';
  return `<details open class="fold">${foldHeader(name==='vocals'?'mic':'audioLines',title,rows.length+' 处候选')}<div class="fold-body">
    <p class="edit-hint">${rows.length?tip:empty}</p>
    ${rows.map(a=>`<div class="edit-row"><div class="edit-copy"><b>${a.label || (a.track==='music'?'配乐起音':'音效峰值')}</b>
      ${a.cut?' · #'+shotNo(a.cut.n)+' '+shotText(a.cut.title):''}
      <small>${a.near?'距第 '+(a.near.n+1)+' 镜切点 '+Math.round(Math.abs(a.t-a.near.start)*1000)+' ms'+(a.t===a.near.start?'':a.t<a.near.start?'（提前）':'（滞后）'):'镜头内变化，待试听'}</small></div>
      <button data-locate="${a.t}">${fmt(a.t)}</button><button class="listen" data-from="${a.t}" data-until="${a.t}">▶ 试听</button></div>`).join('')}
    </div></details>`;
}
function viewAudio(ws, d) {
  const pitch = d.pitch || [];
  const heading = hero(ws, '音频分析') + soundPanel(ws,d.edits) + editReport(d.edits);
  if (!pitch.length) return heading;
  const notes = aggNotes(pitch);
  const chips = notes.map(n => `<span class="note" data-t="${n.start}" style="border-color:${hsl(n.midi)}">
      <b>${noteName(n.midi)}</b><span>${fmtS(n.start)}–${fmtS(n.end)}</span></span>`).join('');
  return `${heading}<details open class="fold pitch-detail">${foldHeader('chartColumn','查看音高变化')}<div class="fold-body">
    <div class="posbox" style="margin-bottom:12px"><canvas id="chart" class="full"></canvas><div class="tip" id="ctip"></div></div>
    <div class="notes">${chips}</div></div></details>`;
}
function drawChart() {
  const cv = $('#chart'); if (!cv || curWs < 0 || curTab !== 'audio') return;
  const pitch = WSS[curWs].datasets.pitch.pitch || [];
  if (!pitch.length) return;
  const dpr = devicePixelRatio || 1, w = cv.clientWidth, h = 240, pad = { l: 38, r: 10, t: 10, b: 20 };
  cv.width = w * dpr; cv.height = h * dpr;
  const ctx = cv.getContext('2d'); ctx.scale(dpr, dpr);
  const dur = Math.max(WSS[curWs].meta?.duration || 0, pitch[pitch.length - 1].t, .01);
  const mlo = Math.floor(pitch.reduce((lo,x) => Math.min(lo,x.midi), Infinity) - 2);
  const mhi = Math.ceil(pitch.reduce((hi,x) => Math.max(hi,x.midi), -Infinity) + 2);
  const X = t => pad.l + t / dur * (w - pad.l - pad.r);
  const Y = m => pad.t + (mhi - m) / (mhi - mlo) * (h - pad.t - pad.b);
  ctx.clearRect(0, 0, w, h);
  ctx.font = '9.5px ui-monospace,Consolas';
  for (let m = mlo; m <= mhi; m++) {
    if (((m % 12) + 12) % 12 !== 0) continue;
    ctx.strokeStyle = cssVar('--hairline'); ctx.beginPath();
    ctx.moveTo(pad.l, Y(m)); ctx.lineTo(w - pad.r, Y(m)); ctx.stroke();
    ctx.fillStyle = cssVar('--muted'); ctx.fillText(noteName(m), 8, Y(m) + 3);
  }
  const paths = [];
  for (const x of pitch) {
    if (!paths.length || x.t - paths.at(-1).at(-1).t > 0.5) paths.push([]);
    paths[paths.length - 1].push(x);
  }
  const ac = cssVar('--accent').split(' ').map(Number);
  for (const ln of paths) {
    const g = ctx.createLinearGradient(0, pad.t, 0, h - pad.b);
    g.addColorStop(0, `rgba(${ac.join(',')},.30)`);
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.beginPath();
    ln.forEach((x, i) => i ? ctx.lineTo(X(x.t), Y(x.midi)) : ctx.moveTo(X(x.t), Y(x.midi)));
    ctx.lineTo(X(ln[ln.length - 1].t), h - pad.b); ctx.lineTo(X(ln[0].t), h - pad.b);
    ctx.closePath(); ctx.fillStyle = g; ctx.fill();
    ctx.beginPath();
    ln.forEach((x, i) => i ? ctx.lineTo(X(x.t), Y(x.midi)) : ctx.moveTo(X(x.t), Y(x.midi)));
    ctx.strokeStyle = rgbv('--accent'); ctx.lineWidth = 1.8; ctx.lineJoin = 'round'; ctx.stroke();
  }
  cv.onmousemove = e => {
    const t = (e.offsetX - pad.l) / (w - pad.l - pad.r) * dur;
    let best = null, bd = 1e9;
    for (const x of pitch) { const d = Math.abs(x.t - t); if (d < bd) { bd = d; best = x; } }
    const tip = $('#ctip');
    if (!best || bd > dur / pitch.length * 8) { tip.style.opacity = 0; return; }
    tip.textContent = `${fmtS(best.t)}  ${best.hz}Hz  ${noteName(best.midi)}`;
    tip.style.opacity = 1;
    tip.style.left = Math.min(e.offsetX, w - 200) + 14 + 'px';
    tip.style.top = (e.offsetY + 14) + 'px';
  };
  cv.onmouseleave = () => $('#ctip').style.opacity = 0;
}
