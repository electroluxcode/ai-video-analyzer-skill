'use strict';
/* 金句 */
function viewQuotes(ws, r) {
  return `${hero(ws, T('quotes'))}` +
    (r.items || []).map(q => `<article class="mm-hl-lead" style="${toneSty(q.tone)}">
      <div class="mm-hl-tc"><span class="mm-hl-tc-num num" data-t="${q.t}">${fmtS(q.t)}</span>
        ${q.speaker ? `<span class="spk">${shotText(q.speaker)}</span>` : ''}
        ${q.tag ? `<span style="font-size:10px;color:var(--muted)">${shotText(q.tag)}</span>` : ''}</div>
      <div class="mm-hl-quote-col">
        <p class="serif">「${shotText(q.quote)}」</p>
        <p class="mm-quote-sub">${shotText(q.why)}</p>
        <div class="mm-hl-quote-foot">${tchip(q.t)} ${T('playThis')}</div>
      </div></article>`).join('');
}
