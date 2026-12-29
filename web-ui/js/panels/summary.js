'use strict';

// The agent writes the guide. Older projects can still use their verified chapters and ranked clips.
const GUIDE_TYPES = {
  learning: ['学习笔记', '知识点时间轴', '个知识点'],
  highlights: ['精彩集锦', '高光时间轴', '段高光'],
  mv: ['MV 拆解', '视觉段落', '个段落'],
  general: ['内容导读', '关键时间点', '个片段']
};
const guideList = value => Array.isArray(value) ? value : [];
const guideTime = t => Number.isFinite(t) && t >= 0;
const rankPrefix = /^(?:no\.?\s*\d+|第\s*[一二三四五六七八九十\d]+\s*名|top\s*\d+)/i;

function legacyGuide(ws) {
  const m = ws.reports.minutes || {};
  const sections = guideList(m.sections).filter(s => guideTime(s?.t_start) && reportText(s.heading));
  const cuts = guideList(ws.datasets.cuts?.cuts).filter(c => reportText(c?.title) && reportText(c.desc));
  const ranked = cuts.filter(c => rankPrefix.test(c.title));
  const cues = [ws.meta?.title, ws.meta?.tags, m.title, m.overview, ws.datasets.sub?.source?.mode,
    ...sections.map(s => s.heading)].join(' ');
  const kind = /教程|课程|讲解|教学|入门|知识点|学习|tutorial|lesson/i.test(cues) ? 'learning'
    : ranked.length || /集锦|十佳|精彩回顾|高光|top\s*\d+|highlights/i.test(cues) ? 'highlights'
    : /音乐视频|音乐短片|(?:^|[^a-z])mv(?![a-z])|music video/i.test(cues) ? 'mv' : 'general';
  const chapters = sections.map((s,i) => ({
    start:s.t_start, end:s.t_end ?? sections[i+1]?.t_start ?? ws.meta?.duration,
    title:s.heading, points:s.points
  }));
  const clips = (ranked.length ? ranked : cuts).map(c => {
    const label = c.title.match(rankPrefix)?.[0] || '';
    return {start:c.start, end:c.end, title:c.title.slice(label.length).trim() || c.title, label, points:[c.desc]};
  });
  const items = (kind === 'highlights' && ranked.length) || !chapters.length ? clips : chapters;
  const insights = guideList(m.aesthetics).filter(a => reportText(a?.observation) && reportText(a.effect))
    .map(a => ({title:a.aspect, body:[a.observation, a.effect].join(' '), t:a.t}));
  return {kind, title:reportText(m.title) || ws.meta?.title, overview:m.overview, items, insights};
}

function viewSummary(ws) {
  const duration = ws.meta?.duration || Infinity;
  const valid = x => guideTime(x?.start) && x.start < duration && reportText(x.title)
    && (x.end == null || (guideTime(x.end) && x.end > x.start && x.end <= duration + .05));
  let report = ws.reports.summary;
  if (!Object.hasOwn(GUIDE_TYPES,report?.kind) || !reportText(report.title) || !reportText(report.overview)
      || !guideList(report.items).length || !report.items.every(x => valid(x) && x.end != null && guideList(x.points).some(reportText))) {
    report = legacyGuide(ws);
  }
  const items = report.items.filter(valid);
  const overview = reportText(report.overview);
  if (!items.length && !overview) return viewEmpty(MODMAP.summary, ws);
  const [type, heading, unit] = GUIDE_TYPES[report.kind];
  const locate = (t,label) => guideTime(t) && t < duration
    ? `<button class="guide-focus" data-locate="${t}" title="定位并暂停">${label} <span class="num">${fmt(t)}</span></button>` : '';
  const notes = key => guideList(report[key]).filter(a => reportText(a?.title) && reportText(a.body));
  const section = (key, label) => {
    const entries = notes(key).filter(a => key !== 'picks' || (guideTime(a.t) && a.t < duration));
    if (!entries.length) return '';
    return `<section class="guide-section" data-section="${key}"><h2>${label}</h2>
      ${entries.map((a,i) => `<div class="guide-note">
        <h3>${key === 'workflow' ? `<span class="num">${shotNo(i)}</span>` : ''}${shotText(a.title)}
          ${locate(a.t,'定位')}</h3>
        <p>${shotText(a.body)}</p>
      </div>`).join('')}</section>`;
  };
  const insights = notes('insights');
  const frames = guideList(ws.datasets.cuts?.cuts).flatMap(c => frameList(ws,c));
  return `<article class="guide" data-kind="${report.kind}">
    <div class="guide-kicker">${type}${items.length ? `<span>${items.length} ${unit}</span>` : ''}</div>
    <h1>${shotText(reportText(report.title) || heading)}</h1>
    ${overview ? `<p class="guide-intro">${shotText(overview)}</p>` : ''}
    ${section('picks','最值得看的地方')}
    ${section('workflow','可复用的 SOP')}
    ${section('structure','构思与布局')}
    ${insights.length ? `<aside class="guide-insights">${insights.map((a,i) => `
      <details ${i === 0 ? 'open' : ''}><summary>${shotText(a.title)}</summary>
        <p>${shotText(a.body)} ${locate(a.t,'定位')}</p></details>`).join('')}</aside>` : ''}
    ${items.length ? `<div class="guide-head"><h2>${heading}</h2>
      ${items.length >= 5 ? `<select id="guideJump" aria-label="跳转到指定片段">
        <option value="">快速跳转</option>
        ${items.map((x,i) => `<option value="${i}">${fmt(x.start)}　${shotText(reportText(x.label))} ${shotText(x.title)}</option>`).join('')}
      </select>` : ''}</div>` : ''}
    <ol>${items.map((item,i) => {
      const {start,end,focus} = item;
      const points = guideList(item.points).map(reportText).filter(Boolean);
      const until = Math.min(end ?? duration, duration);
      const hasFocus = guideTime(focus) && focus >= start && focus < until;
      const target = hasFocus ? focus : Number.isFinite(until) ? (start + until) / 2 : start;
      // Only reuse a storyboard image if its displayed time belongs to this item.
      const frame = frames.reduce((best, f) => {
        if (f.t < start || f.t >= until || (hasFocus && f.t !== focus)) return best;
        return !best || Math.abs(f.t - target) < Math.abs(best.t - target) ? f : best;
      }, null);
      const thumb = ws.video || frame ? guideThumbnail(frame?.t ?? target, frame?.url, ws) : '';
      const range = end == null ? `data-t="${start}"` : `data-replay="${start}" data-end="${end}"`;
      return `<li class="guide-item" data-start="${start}" data-until="${end ?? duration}">
        ${thumb}
        <div class="guide-copy">
        <div class="guide-meta"><span>${shotText(reportText(item.label) || shotNo(i))}</span>
          <button class="guide-play num" ${range} title="从这里播放">${PLAY_SVG}${end == null ? fmt(start) : shotRange(item)}</button>
          ${!thumb && hasFocus ? locate(focus,'定格') : ''}</div>
        <h3>${shotText(item.title)}</h3>
        ${reportText(item.context) ? `<small>${shotText(item.context)}</small>` : ''}
        ${points.map(p => `<p>${shotText(p)}</p>`).join('')}
        </div>
      </li>`;
    }).join('')}</ol>
  </article>`;
}

function bindSummary(ws) {
  bindGuideFrames(ws);
  const select = $('#guideJump');
  if (select) select.onchange = () => {
    if (select.value === '') return;
    const row = document.querySelectorAll('.guide-item')[Number(select.value)];
    select.value = '';
    row.scrollIntoView({block:'start'});
    row.querySelector('.guide-play').focus({preventScroll:true});
  };
  syncSummary();
}

function syncSummary() {
  if (!media) return;
  const t = media.currentTime;
  for (const row of document.querySelectorAll('.guide-item')) {
    row.classList.toggle('is-current', t >= Number(row.dataset.start) && t < Number(row.dataset.until));
  }
}
