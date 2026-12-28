'use strict';
function frameList(ws, cut) {
  return (cut.frames || []).map((path, i) => {
    const url = ws.images.get(path.split(/[\\/]/).pop());
    const {start, end} = cut;
    // Older reports sampled at +100 ms, midpoint and -100 ms.
    const inset = Math.min(.1, (end - start) / 2);
    const legacy = /_tail\./.test(path) ? end - inset : /_mid\./.test(path) ? (start + end) / 2 :
      /_head\./.test(path) ? start + inset : [start, (start + end)/2, end - inset][i];
    return {url, t:cut.frame_times?.[i] ?? legacy};
  }).concat((cut.keyframes || []).map(k => ({url:ws.images.get(k.frame.split('/').pop()), t:k.t})))
    .filter(f => f.url && Number.isFinite(f.t)).sort((a,b) => a.t - b.t);
}

/* 分镜预览：逐镜说明与本地模型草稿分开显示 */
function viewPreview(ws) {
  const cuts = ws.datasets.cuts?.cuts || [];
  if (!cuts.length) return `${hero(ws, '分镜预览')}${inlineEmpty('cuts.json')}`;
  const draft = ws.datasets.drafts;
  const model = ws.datasets.cuts.draft_model;
  const aligned = new Map();
  if (draft && draft.video === ws.meta?.video) {
    for (const row of draft.shots) {
      const c = cuts[row?.n];
      if (c && row.t === c.start && row.end === c.end && Array.isArray(c.frame_times) &&
          JSON.stringify(row.frame_times) === JSON.stringify(c.frame_times)) aligned.set(row.n, row);
    }
  }
  const compare = aligned.size > 0 && (!model || draft.model !== model || cuts.some(c => {
    const d = aligned.get(c.n);
    return d && (c.title !== d.title || c.desc !== d.desc);
  }));
  const useDraft = compare && ws.useDraft;
  const rows = useDraft ? cuts.map(c => aligned.get(c.n)) : cuts;
  const filled = r => [r?.title,r?.desc].every(x => typeof x === 'string' && /[\p{L}\p{N}]/u.test(x) &&
    !/TODO|待补|待填写|待生成|^(?:待定|待核对|待描述|暂无(?:说明)?|placeholder|N\/?A|无|略|同上|镜头\s*\d+)$/i.test(x.trim())) &&
    r.title.trim() !== r.desc.trim();
  const count = rows.filter(filled).length;
  if (!ws.url && ws.video) ws.url = mediaUrl(ws.video);
  if (!ws.video) return `${hero(ws, '分镜预览')}${inlineEmpty('无视频源')}`;
  return `${hero(ws, T('preview'))}
    ${compare ? `<div class="sumnav">
      <button data-story="main" class="${useDraft?'':'on'}">工作区分镜</button>
      <button data-story="draft" class="${useDraft?'on':''}">${shotText(draft.model)} 初稿</button>
    </div>` : ''}
    <div class="note-quote" style="margin-bottom:16px">${model || useDraft ? shotText(useDraft ? draft.model : model)+' · 待复核 · ' : ''}逐镜说明 ${count}/${cuts.length} · ${LANG === 'zh' ? '点击大图循环播放镜头，点击缩略图定位并暂停' : LANG === 'en' ? 'Click the preview to loop a shot or a thumbnail to pause on a frame' : 'プレビューでループ再生、サムネイルで一時停止'}</div>
    ${cuts.map((c, i) => {
      const row = rows[i];
      const imgs = frameList(ws, c);
      const poster = (imgs.find(f => f.t === c.frame_times?.[1]) || imgs[0])?.url;
      return `<div class="pv">
        <div class="pv-video" data-start="${c.start}" data-end="${c.end}">
          <video data-src="${ws.url}" muted playsinline preload="none" ${poster ? `poster="${poster}"` : ''}></video>
          <button class="pv-play" title="播放此镜头">${iconSvg('play', 13)}</button>
        </div>
        <div class="pv-main">
          <div class="pv-t">镜头 ${shotNo(i)} <span class="tchip num" data-t="${c.start}">${shotRange(c)}</span> ${shotText(row?.title)}</div>
          <div class="pv-desc num">${(c.end-c.start).toFixed(2)} 秒${c.transition?' · '+shotText(c.transition):''}${c.motion?' · 光流估计 '+shotText(c.motion):''}</div>
          <div class="pv-desc">${filled(row) ? shotText(row.desc) : '缺少逐镜标题或画面说明'}</div>
          <div class="pv-frames">${imgs.map(({url, t}) => `<img loading="lazy" src="${url}" data-t="${t}" title="${c.frame_times?.includes(t)?'定位帧':'变化帧'} · ${fmt(t)}">`).join('')}</div>
          ${useDraft ? '<small class="edit-hint">当前为模型初稿，切回工作区分镜查看校对后的拆解。</small>' : shotDetails(ws,c,i,cuts)}
        </div></div>`;
    }).join('')}`;
}
function bindPreviews() {
  document.querySelectorAll('.pv-video').forEach(box => {
    const v = box.querySelector('video');
    const start = parseFloat(box.dataset.start), end = parseFloat(box.dataset.end);
    const btn = box.querySelector('.pv-play');
    let timer;
    const monitor = () => {
      if (!v.isConnected || v.paused) return;
      if (!v.seeking && (v.currentTime >= end || v.currentTime < start)) v.currentTime = start;
      timer = requestAnimationFrame(monitor);
    };
    function playCut() {
      if (!v.src) v.src = v.dataset.src + '#t=' + start;
      v.currentTime = start;
      v.play().catch(() => {});
    }
    v.onplay = () => {
      btn.innerHTML = PAUSE_SVG;
      cancelAnimationFrame(timer);
      monitor();
    };
    v.onpause = () => { cancelAnimationFrame(timer); btn.innerHTML = PLAY_SVG; };
    v.onended = () => { if (v.isConnected) playCut(); };
    if (!v.poster) {
      v.preload = 'metadata';
      v.src = v.dataset.src;
      v.onloadedmetadata = () => { v.currentTime = start; };
    }
    box.onclick = () => v.paused ? playCut() : v.pause();
  });
}
function cueList(ws,cut) {
  const cues = ws.datasets.pitch?.edits?.accents || [];
  return cues.filter(a=>a.t>=cut.start && a.t<cut.end);
}
function foldHeader(icon, label, hint='') {
  return `<summary>${iconSvg(icon)}<span>${label}</span>${hint ? `<small>${shotText(hint)}</small>` : ''}</summary>`;
}
function shotDetails(ws,c,i,cuts) {
  const n = c.analysis || {};
  const prev = cuts[i-1];
  const timing = (c.end-c.start).toFixed(2)+' 秒';
  const pace = prev ? '，'+(Math.abs(c.dur-prev.dur)<.05?'与上一镜时长相近':'比上一镜'+(c.dur>prev.dur?'长':'短')+Math.abs(c.dur-prev.dur).toFixed(2)+' 秒') : '';
  const cues = cueList(ws,c);
  const times = cues.map(a=>`<button class="tchip" data-locate="${Number(a.t)}">${trackNames[a.track]} ${fmt(a.t)}</button>`).join(' ');
  const fields = [['画面来源',n.source],['角色、场景与道具',n.subjects],['视觉设计',n.design],
    ['剪辑包装',n.graphics],['剪辑节奏',timing+pace+(n.rhythm?'。'+n.rhythm:'')],['声画关系',n.sound]];
  return `<details class="fold shot-info">${foldHeader('clapperboard','镜头拆解',n.role || '待主 Agent 校对')}
    <dl class="fold-body">${fields.map(([k,v])=>`<dt>${k}</dt><dd>${shotText(v || '待核对')}</dd>`).join('')}
    <dt>音效与配乐卡点</dt><dd>${times || '暂无突出起音候选'}${times?' · 待试听':''}</dd></dl></details>`;
}
