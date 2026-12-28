'use strict';

const MODULE_KEY = 'video-analyze.hidden-modules.v1';
const moduleDialog = $('#moduleDialog');
const hiddenModules = new Set();

try {
  const saved = JSON.parse(readSetting(MODULE_KEY));
  if (Array.isArray(saved)) {
    for (const key of saved) if (MODMAP[key]) hiddenModules.add(key);
    if (MODULES.every(m => hiddenModules.has(m.key))) hiddenModules.clear();
  }
} catch { /* An invalid cache should never block the viewer. */ }

function visibleModules() {
  return MODULES.filter(t => !hiddenModules.has(t.key));
}

function updateSettingsButtons() {
  for (const button of [$('#btnSettings'), $('#bootSettings')]) {
    button.innerHTML = iconSvg('settings2');
    button.title = T('settings');
    button.setAttribute('aria-label', button.title);
    button.onclick = showModules;
  }
}

function showModules() {
  moduleDialog.innerHTML = `
    <h2 id="moduleTitle">${T('visible')}</h2>
    <p id="prefNote" role="status">${T('remember')}</p>
    <div class="module-rows">${MODULES.map(t => `
      <label>${iconSvg(t.icon)}<span>${T(t.key)}</span>
        <input type="checkbox" role="switch" data-show="${t.key}">
      </label>`).join('')}
    </div>
    <div class="module-actions">
      <button class="btn out" id="resetModules">${T('reset')}</button>
      ${curWs >= 0 ? `<button class="btn out" id="reportConfig">${T('cfg')}</button>` : ''}
      <button class="btn pri" id="finishModules">${T('done')}</button>
    </div>`;
  const refresh = () => {
    const last = visibleModules().length === 1;
    moduleDialog.querySelectorAll('[data-show]').forEach(input => {
      input.checked = !hiddenModules.has(input.dataset.show);
      input.disabled = last && input.checked;
      input.parentElement.title = input.disabled ? T('keep') : '';
    });
  };
  function apply() {
    const saved = saveSetting(MODULE_KEY, JSON.stringify([...hiddenModules]));
    refresh();
    $('#prefNote').textContent = saved ? (visibleModules().length === 1 ? T('keep') : T('remember')) : T('temporary');
    // Keep playback, focus and scroll position when changing unrelated tabs.
    if (hiddenModules.has(curTab)) render();
    else if (curWs >= 0) renderTabs();
  }
  moduleDialog.onchange = e => {
    const key = e.target.dataset.show;
    if (!key) return;
    if (e.target.checked) hiddenModules.delete(key);
    else if (visibleModules().length > 1) hiddenModules.add(key);
    apply();
  };
  $('#resetModules').onclick = () => { hiddenModules.clear(); apply(); };
  $('#finishModules').onclick = () => moduleDialog.close();
  if ($('#reportConfig')) $('#reportConfig').onclick = () => { moduleDialog.close(); openCfg(); };
  moduleDialog.onclick = e => {
    if (e.target === moduleDialog && !moduleDialog.matches(':hover')) moduleDialog.close();
  };
  refresh();
  moduleDialog.showModal();
}
