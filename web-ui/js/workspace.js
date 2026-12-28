'use strict';
/* ---------------- ingest ---------------- */
const VIDEO_EXT = /\.(mp4|mkv|webm|mov|m4v|avi)$/i, AUDIO_EXT = /\.(mp3|wav|m4a|flac)$/i;
const mediaUrl = file => file instanceof Blob ? URL.createObjectURL(file) : file.url;
let importId = 0;

// Only the bundled example uses static paths. User projects still go through the local API.
const DEMO_PROJECT = 'examples/demo';

async function projectManifest(project) {
  if (project === DEMO_PROJECT) return DEMO_DATA;
  if (!project || location.protocol === 'file:') throw new Error('需要本机预览链接');
  const response = await fetch('/api/project?' + new URLSearchParams({project}));
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

async function openLinkedProject(project = new URLSearchParams(location.search).get('project')) {
  if (project === null) return;
  const id = ++importId;
  try {
    const {reports, files, name} = await projectManifest(project);
    const entry = path => ({name:path.split('/').pop(), webkitRelativePath:project + '/' + path});
    const sources = Object.entries(reports).map(([path, data]) => ({...entry(path), data}));
    for (const [path, size] of Object.entries(files)) {
      const url = project === DEMO_PROJECT
        ? `../${DEMO_PROJECT}/${path}`
        : '/api/asset?' + new URLSearchParams({project, path});
      sources.push({...entry(path), size, url});
    }
    if (id === importId) await ingestFiles(sources, id, {project, name});
  } catch (error) {
    if (id !== importId) return;
    console.warn('Project preview', error);
    if (WSS.length) return toast(T('linkError'));
    $('#bootCardTitle').textContent = T('linkError');
    $('#bootCardDesc').textContent = project + ' · ' + T('bootFoot');
  }
}

function classify(ws, fname, obj) {
  if (fname === 'shot_drafts.json' && Array.isArray(obj.shots)) { ws.datasets.drafts = obj; return 'data'; }
  if (Array.isArray(obj.segments)) {
    const key = fname === 'subtitles_asr.json' ? 'asr' : 'sub';
    ws.datasets[key] = obj;
    return 'data';
  }
  if (Array.isArray(obj.pitch)) { ws.datasets.pitch = obj; return 'data'; }
  if (Array.isArray(obj.cuts)) { ws.datasets.cuts = obj; return 'data'; }
  if (fname === 'project.json') { ws.meta = obj; return 'meta'; }
  const m = fname.match(/^(summary|minutes|mindmap|quotes)\.json$/i);
  if (m) { ws.reports[m[1].toLowerCase()] = obj; return 'report'; }
  return null;
}
function releaseWorkspace(ws) {
  if (ws.url?.startsWith('blob:')) URL.revokeObjectURL(ws.url);
  ws.images.forEach(url => { if (url.startsWith('blob:')) URL.revokeObjectURL(url); });
}

function selectWorkspace(index) {
  curWs = index;
  lastDlgSeg = -1;
  $('#wsDrop').classList.remove('show');
  // A manual folder selection cannot be reopened by the previous project's URL.
  if (location.protocol === 'http:' || location.protocol === 'https:') {
    const url = new URL(location.href);
    const project = WSS[index].linkedProject;
    if (project) url.searchParams.set('project', project);
    else url.searchParams.delete('project');
    if (url.href !== location.href) history.replaceState(null, '', url);
  }
  renderSide();
  render();
}

async function ingestFiles(files, id = ++importId, linked = null) {
  const paths = [...files].map(f => [f, dropPaths.get(f) || f.webkitRelativePath || f.name]);
  const roots = new Set(paths.filter(([f]) => f.name === 'project.json')
    .map(([, path]) => path.slice(0, path.lastIndexOf('/') + 1)));
  const incoming = new Map();
  await Promise.all(paths.map(async ([f, path]) => {
    if (!/\.(json|jpe?g|png)$/i.test(f.name) && !VIDEO_EXT.test(f.name) && !AUDIO_EXT.test(f.name)) return;
    let dir = path.slice(0, path.lastIndexOf('/') + 1);
    while (dir && !roots.has(dir)) dir = dir.slice(0, dir.lastIndexOf('/', dir.length - 2) + 1);
    if (roots.size && !roots.has(dir)) return;
    const key = dir || path.replace(/(?:report\/)?(?:frames\/)?[^/]+$/, '') || '当前文件夹';
    let ws = incoming.get(key);
    if (!ws) {
      ws = {key, name:linked?.name || key.split('/').filter(Boolean).pop(), linkedProject:linked?.project,
        images:new Map(), datasets:{}, reports:{}};
      incoming.set(key, ws);
    }
    if (/\.(jpe?g|png)$/i.test(f.name)) ws.images.set(f.name, mediaUrl(f));
    else if (VIDEO_EXT.test(f.name)) ws.video ||= f;
    else if (/\/stems\/(vocals|music|effects)\.wav$/i.test(path)) (ws.stems ||= {})[f.name.split('.')[0]] = f;
    else if (AUDIO_EXT.test(f.name)) ws.audio ||= f;
    else {
      try { classify(ws, f.name, f.data ?? JSON.parse(await f.text())); }
      catch (err) { console.warn(path, err); }
    }
  }));
  if (id !== importId) {
    incoming.forEach(releaseWorkspace);
    return;
  }
  for (const [key, ws] of incoming) {
    if (!ws.meta && !ws.video && !ws.audio && !Object.keys(ws.reports).length && !Object.keys(ws.datasets).length) {
      releaseWorkspace(ws);
      incoming.delete(key);
    }
  }
  if (!incoming.size) return toast(T('emptyFolder'));
  const current = WSS[curWs]?.key;
  const selected = incoming.has(current) ? current : incoming.keys().next().value;
  for (const [key, ws] of incoming) {
    const i = WSS.findIndex(w => w.key === key);
    if (i < 0) WSS.push(ws);
    else {
      releaseWorkspace(WSS[i]);
      WSS[i] = ws;
      if (i === mountedWs) mountedWs = -1;
    }
  }
  if (selected !== current) curTab = 'summary';
  selectWorkspace(WSS.findIndex(w => w.key === selected));
  toast('✓ ' + WSS[curWs].name);
}
async function walkEntry(en, out) {
  if (en.isFile) {
    const file = await new Promise((resolve, reject) => en.file(resolve, reject));
    dropPaths.set(file, en.fullPath.replace(/^\//, ''));
    out.push(file);
  }
  else if (en.isDirectory) {
    const rd = en.createReader();
    for (;;) {
      const batch = await new Promise((resolve, reject) => rd.readEntries(resolve, reject));
      if (!batch.length) break;
      for (const b of batch) await walkEntry(b, out);
    }
  }
}
$('#dir').addEventListener('change', e => { ingestFiles([...e.target.files]); e.target.value = ''; });
$('#btnOpen').onclick = () => document.getElementById('dir').click();
document.addEventListener('click', e => {
  const zf = document.getElementById('mmFrame');
  if (!zf || !zf.contentWindow) return;
  if (e.target.id === 'mmZoomIn') zf.contentWindow.postMessage({type:'mmzoomset', z: Math.min(4, mmZoom + 0.25)}, '*');
  if (e.target.id === 'mmZoomOut') zf.contentWindow.postMessage({type:'mmzoomset', z: Math.max(0.3, mmZoom - 0.25)}, '*');
  if (e.target.id === 'mmZoomReset') zf.contentWindow.postMessage({type:'mmzoomset', z: 1}, '*');
});
$('#logoBtn').onclick = e => { e.stopPropagation(); renderSide(); $('#wsDrop').classList.toggle('show'); };
document.addEventListener('click', e => {
  if (!e.target.closest('#wsDrop') && !e.target.closest('#logoBtn')) $('#wsDrop').classList.remove('show');
});
document.addEventListener('dragover', e => { e.preventDefault(); document.body.classList.add('drag'); });
document.addEventListener('dragleave', e => { if (!e.relatedTarget) document.body.classList.remove('drag'); });
document.addEventListener('drop', async e => {
  e.preventDefault(); document.body.classList.remove('drag');
  const items = [...(e.dataTransfer.items || [])];
  if (items.length && items[0].webkitGetAsEntry) {
    const id = ++importId, out = [];
    const entries = items.map(it => it.webkitGetAsEntry()).filter(Boolean);
    try {
      for (const entry of entries) await walkEntry(entry, out);
      await ingestFiles(out, id);
    } catch (err) {
      console.warn(err);
      if (id === importId) toast(T('emptyFolder'));
    }
  } else ingestFiles(e.dataTransfer.files);
});

/* ---------------- 工作区下拉 ---------------- */
function renderSide() {
  const wl = $('#wsDrop'); if (!wl) return;
  wl.innerHTML = '';
  WSS.forEach((w, i) => {
    const n = Object.keys(w.reports).length + Object.keys(w.datasets).length;
    const b = document.createElement('button');
    b.className = 'wsitem' + (i === curWs ? ' on' : '');
    b.innerHTML = `${iconSvg('folderOpen', 14)}<span class="t">${shotText(w.name)}</span><span class="k">${n}</span>`;
    b.onclick = () => selectWorkspace(i);
    wl.appendChild(b);
  });

}
