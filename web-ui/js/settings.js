'use strict';
/* ---------------- 分析配置 (状态 + 导出骨架) ---------------- */
function openCfg() {
  if (curWs < 0) return toast('先打开一个工作区');
  const ws = WSS[curWs];
  const box = $('#cfgbox');
  const REPORTS = ['summary', 'minutes', 'mindmap', 'quotes'];
  const stLabel = k => {
    const r = ws.reports[k];
    if (!r) return '无 JSON';
    return JSON.stringify(r).includes('TODO') ? '骨架' : '已生成';
  };
  const DATA = [['subtitles', '字幕'], ['pitch', '音频分析'], ['cuts', '镜头']];
  box.innerHTML = `<h3>分析配置</h3>
    <p class="sub">勾选报告模块 → 导出骨架 JSON → AI 填充后放回 report/，重新拖入即可。</p>
    <div class="cfg-grp">报告模块</div>
    <div class="cfg-rows">${REPORTS.map(k => `<label class="cfgrow"><input type="checkbox" data-gen="${k}">
      <span class="t mono">${k}</span><span class="st">${stLabel(k)}</span></label>`).join('')}</div>
    <div class="cfg-grp">数据文件 (extract 脚本产物)</div>
    <div class="cfg-rows">${DATA.map(([k, zh]) => {
      const has = k === 'subtitles' ? tabData(ws, 'sub') : k === 'pitch' ? ws.datasets.pitch : ws.datasets.cuts;
      return `<div class="cfgrow"><span class="t">${zh} <span class="mono st">${k}.json</span></span>
        <span class="st">${has ? '✓ 已生成' : '未生成'}</span></div>`;
    }).join('')}</div>
    <div style="display:flex;gap:8px;margin-top:16px;justify-content:flex-end">
      <button class="btn out" id="cfgCancel">取消</button>
      <button class="btn pri" id="cfgGen" disabled>导出骨架 (0)</button></div>`;
  $('#cfgmask').classList.add('show');
  const upd = () => {
    const n = box.querySelectorAll('input[data-gen]:checked').length;
    const gb = $('#cfgGen');
    gb.disabled = !n;
    gb.textContent = `导出骨架 (${n})`;
  };
  box.querySelectorAll('input[data-gen]').forEach(cb => cb.onchange = upd);
  $('#cfgCancel').onclick = () => $('#cfgmask').classList.remove('show');
  $('#cfgGen').onclick = () => {
    const keys = [...box.querySelectorAll('input[data-gen]:checked')].map(cb => cb.dataset.gen);
    if (!keys.length) return;
    const payload = { workspace: ws.name, generated_at: new Date().toISOString(),
      modules: keys.map(k => ({ key: k, file: `report/${k}.json`, skeleton: SKELETONS[k] })) };
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 1)], { type: 'application/json' }));
    a.download = `report_todo_${keys.length}.json`;
    a.click();
    toast(`✓ 已导出 ${keys.length} 个模块骨架`);
    $('#cfgmask').classList.remove('show');
  };
};
$('#cfgmask').addEventListener('click', e => { if (e.target.id === 'cfgmask') e.target.classList.remove('show'); });
