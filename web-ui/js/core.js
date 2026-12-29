'use strict';
// Some file:// or private browsing contexts disable Web Storage.
function readSetting(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function saveSetting(key, value) {
  try { localStorage.setItem(key, value); return true; } catch { return false; }
}
const $ = s => document.querySelector(s);
const fmt = t => {
  const cs = Math.round(Number(t) * 100);
  return `${Math.floor(cs / 6000)}:${((cs % 6000) / 100).toFixed(2).padStart(5, '0')}`;
};
const fmtS = t => { const s = Math.round(Number(t) || 0); return `${String(Math.floor(s / 60)).padStart(2,'0')}:${String(s % 60).padStart(2,'0')}`; };
const cssVar = n => getComputedStyle(document.body).getPropertyValue(n).trim();
const rgbv = n => `rgb(${cssVar(n).trim()})`;
const noteName = m => ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'][((Math.round(m) % 12) + 12) % 12] + (Math.floor(Math.round(m) / 12) - 1);

/* ---------------- lucide 图标 (官方 path, 24 网格 stroke 2) ---------------- */
const LUCIDE = {
  demo: '<rect x="2" y="4" width="20" height="16" rx="3"/><path d="m10 8 6 4-6 4Z"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  pause: '<rect x="14" y="4" width="4" height="16" rx="1" fill="currentColor" stroke="none"/><rect x="6" y="4" width="4" height="16" rx="1" fill="currentColor" stroke="none"/>',
  skipBack: '<polygon points="19 20 9 12 19 4 19 20"/><line x1="5" x2="5" y1="19" y2="5"/>',
  skipForward: '<polygon points="5 4 15 12 5 20 5 4"/><line x1="19" x2="19" y1="5" y2="19"/>',
  volume2: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
  mic: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/>',
  fileText: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v5h5"/><path d="M16 13H8"/><path d="M16 17H8"/><path d="M10 9H8"/>',
  captions: '<rect width="18" height="14" x="3" y="5" rx="2" ry="2"/><path d="M7 15h4M15 15h2M7 11h2M13 11h4"/>',
  quote: '<path d="M3 21c3 0 7-1 7-8V5c0-1.25-.756-2.017-2-2H4c-1.25 0-2 .75-2 1.972V11c0 1.25.75 2 2 2 1 0 1 0 1 1v1c0 1-1 2-2 2s-1 .008-1 1.031V20c0 1 0 1 1 1z"/><path d="M15 21c3 0 7-1 7-8V5c0-1.25-.757-2.017-2-2h-4c-1.25 0-2 .75-2 1.972V11c0 1.25.75 2 2 2h.75c0 2.25.25 4-2.75 4v3c0 1 0 1 1 1z"/>',
  audioLines: '<path d="M2 10v3M6 6v11M10 3v18M14 8v7M18 5v13M22 10v3"/>',
  chartColumn: '<line x1="18" x2="18" y1="20" y2="10"/><line x1="12" x2="12" y1="20" y2="4"/><line x1="6" x2="6" y1="20" y2="14"/>',
  share2: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" x2="15.42" y1="13.51" y2="17.49"/><line x1="15.41" x2="8.59" y1="6.51" y2="10.49"/>',
  lightbulb: '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
  crown: '<path d="m2.5 6 4.5 3.5L12 3l5 6.5L21.5 6 19 18H5Z"/><path d="M5 21h14"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
  settings2: '<path d="M20 7h-9"/><path d="M14 17H5"/><circle cx="17" cy="17" r="3"/><circle cx="7" cy="7" r="3"/>',
  folderOpen: '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/>',
  copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
  clapperboard: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18M17 3v18M3 7.5h4M3 12h18M3 16.5h4M17 7.5h4M17 12h4M17 16.5h4"/>',
};
const iconSvg = (name, size=16) => `<svg class="ic" style="width:${size}px;height:${size}px" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${LUCIDE[name] || ''}</svg>`;

/* ---------------- 右栏模块 ---------------- */
const MODULES = [
  { key:'summary', icon:'fileText' },
  { key:'preview', icon:'clapperboard' },
  { key:'sub',     raw:true, icon:'captions' },
  { key:'quotes',  icon:'quote' },
  { key:'audio',   raw:true, icon:'audioLines' },
  { key:'mindmap', icon:'share2' },
];
const MODMAP = Object.fromEntries(MODULES.map(t => [t.key, t]));
const SKELETONS = {
  summary:{kind:'general',title:'TODO',overview:'TODO',picks:[],workflow:[],structure:[],items:[{start:0,end:1,title:'TODO',points:['TODO']}]},
  minutes:{title:'TODO',overview:'TODO',aesthetics:[{aspect:'TODO',t:0,observation:'TODO',effect:'TODO'}],
    sections:[{heading:'TODO',t_start:0,t_end:null,points:['TODO']}]},
  quotes:{items:[{t:0,end:null,quote:'TODO',speaker:'',why:'TODO',tag:'',tone:'accent'}]},
  mindmap:{root:{label:'TODO',children:[]}},
};

/* ---------------- state ---------------- */
const WSS = [];
let curWs = -1, curTab = 'summary', lastDlgSeg = -1, mountedWs = -1;
const dropPaths = new WeakMap();
let media = null;

function toast(msg) {
  const el = $('#toast'); el.textContent = msg; el.classList.add('show');
  clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove('show'), 2600);
}

const reportText = value => typeof value === 'string' && !value.includes('TODO') ? value.trim() : '';
const shotText = s => String(s || '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const shotNo = i => String(i + 1).padStart(2, '0');
const shotRange = c => `${fmt(c.start)}–${fmt(c.end)}`;
/* ---------------- 右栏视图 ---------------- */
const tchip = t => `<span class="tchip num" data-t="${t}">${fmtS(t)}</span>`;
const TONES = ['accent', 'positive', 'caution', 'negative'];
const toneSty = t => TONES.includes(t) ? `--tone:${t === 'accent' ? 'var(--accent)' : 'var(--' + t + ')'}` : '';
function hero(ws, eyebrow) {
  const m = ws.meta || {};
  return `<div class="mm-hero"><div class="mm-eyebrow">${eyebrow}</div>
    <h1 class="serif">${shotText(m.title || ws.name)}</h1>
    <ul class="mm-meta">${m.date ? `<li>日期<b>${shotText(m.date.slice(0, 10))}</b></li>` : ''}${m.duration ? `<li>时长<b>${fmtS(m.duration)}</b></li>` : ''}${(m.tags || []).length ? `<li>标签<b>${shotText(m.tags.join(' / '))}</b></li>` : ''}</ul></div>`;
}
function inlineEmpty(file) {
  return `<div class="modempty" style="padding:18px 10px"><span class="path">report/${file} 未生成</span></div>`;
}
