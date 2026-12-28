'use strict';
/* 字幕 */
function captionModel(source={}) {
  const name = String(source?.model || '').trim();
  if (!name) return '';
  return source.backend==='faster' && !/whisper/i.test(name) ? 'faster-whisper '+name : name;
}
function viewSub(ws, d) {
  const escape = x => String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const segs = d.segments || [];
  const compare = ws.datasets.asr && ws.datasets.sub;
  const primary = d === ws.datasets.sub;
  const labels = LANG === 'zh' ? ['主字幕','初稿','未记录模型'] : LANG === 'ja' ? ['メイン字幕','初稿','モデル不明'] : ['Main subtitles','draft','Unknown model'];
  const draft = captionModel(ws.datasets.asr?.source) || labels[2];
  setTimeout(() => syncDlg(), 0);
  return `${hero(ws, T('sub'))}
    ${compare ? `<div class="sumnav">
      <button data-caption="sub" class="${primary ? 'on' : ''}">${ws.datasets.sub.source?.backend === 'lrc' ? 'LRC' : labels[0]}</button>
      <button data-caption="asr" class="${primary ? '' : 'on'}">${escape(draft)} ${labels[1]}</button>
    </div>` : ''}
    <div class="note-quote" style="margin-bottom:24px">${segs.length} ${T('segs')} · ${LANG === 'zh' ? '点击行跳转播放' : LANG === 'en' ? 'Click a row to seek' : 'クリックで再生'}</div>
    ${d.source ? '<div class="num" style="color:var(--muted);margin-bottom:12px">' +
      (d.source.backend === 'lrc' ? 'LRC · 已有歌词时间轴' :
      escape(captionModel(d.source) || labels[2]) + (d.source.backend && d.source.backend!=='faster'?' · '+escape(d.source.backend):'') + (d.source.mode === 'mv' ? ' · 演唱' : '')) + '</div>' : ''}
    ${d.diarization === 'unavailable' ? '<p>说话人识别不可用</p>' : ''}
    ${segs.map(s => `<div class="dlg-row" data-t="${s.start}">
      <div class="r"><span class="tchip num">${fmt(s.start)}</span>${s.speaker ? `<span class="spk">${escape(s.speaker)}</span>` : ''}
        <span class="num" style="font-size:10px;color:var(--muted)">${fmt(s.end)}</span></div>
      <div class="tx">${escape(s.text)}</div></div>`).join('')}`;
}
function syncDlg() {
  if (!media || curTab !== 'sub' || curWs < 0) return;
  const segs = tabData(WSS[curWs], 'sub')?.segments || [];
  let act = -1;
  segs.forEach((s, i) => { if (media.currentTime >= s.start && media.currentTime < (s.end ?? 1e9)) act = i; });
  document.querySelectorAll('#content .dlg-row').forEach((el, i) => {
    const on = i === act;
    el.classList.toggle('active', on);
    if (on && el._at !== act) { el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); el._at = act; }
  });
}
