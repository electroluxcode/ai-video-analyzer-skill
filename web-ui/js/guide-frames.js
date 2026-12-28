'use strict';

function guideThumbnail(t, url, ws) {
  const src = url || ws.guideFrames?.get(t);
  return `<button class="guide-thumb guide-focus" data-locate="${t}" title="定位并暂停 · ${fmt(t)}">
    <img alt="" ${src ? `src="${src}"` : ''}>
    <span class="num">定格 ${fmt(t)}</span>
  </button>`;
}

let releaseGuideFrames = () => {};

// One detached decoder handles visible rows, so thumbnail seeks never move the player.
function bindGuideFrames(ws) {
  const buttons = [...document.querySelectorAll('.guide-thumb')];
  if (!buttons.length) return;
  const cache = ws.guideFrames ||= new Map();
  const pending = new Set();
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  let decoder, current, timer;

  function discardDecoder() {
    clearTimeout(timer);
    if (!decoder) return;
    decoder.onloadedmetadata = decoder.onseeked = decoder.onerror = null;
    decoder.removeAttribute('src');
    decoder.load();
    decoder = null;
  }

  function fail(button) {
    // Leave the time button usable even when the browser cannot decode this video.
    button.classList.add('no-image');
    button.querySelector('img')?.remove();
  }

  function next() {
    if (current) return;
    for (const button of pending) {
      pending.delete(button);
      observer.unobserve(button);
      const t = Number(button.dataset.locate);
      if (cache.has(t)) {
        button.querySelector('img').src = cache.get(t);
        continue;
      }
      current = button;
      timer = setTimeout(onError, 10000);
      if (decoder) decoder.currentTime = t;
      else {
        decoder = document.createElement('video');
        decoder.muted = true;
        decoder.preload = 'auto';
        decoder.onloadedmetadata = () => { decoder.currentTime = t; };
        decoder.onseeked = capture;
        decoder.onerror = onError;
        decoder.src = ws.url;
      }
      return;
    }
    discardDecoder();
  }

  function onError() {
    discardDecoder();
    fail(current);
    current = null;
    next();
  }

  function capture() {
    clearTimeout(timer);
    const t = Number(current.dataset.locate);
    if (!decoder.videoWidth || t >= decoder.duration || decoder.readyState < 2) return onError();
    try {
      const scale = Math.min(1, 480 / decoder.videoWidth, 360 / decoder.videoHeight);
      canvas.width = Math.round(decoder.videoWidth * scale);
      canvas.height = Math.round(decoder.videoHeight * scale);
      ctx.drawImage(decoder, 0, 0, canvas.width, canvas.height);
      const src = canvas.toDataURL('image/jpeg', .86);
      if (cache.size >= 100) cache.delete(cache.keys().next().value);
      cache.set(t, src);
      current.querySelector('img').src = src;
    } catch {
      fail(current);
    }
    current = null;
    next();
  }

  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (entry.isIntersecting) pending.add(entry.target);
      else pending.delete(entry.target);
    }
    next();
  }, {root: $('#rcontent'), rootMargin:'360px 0px'});
  for (const button of buttons) {
    const image = button.querySelector('img');
    image.onerror = () => fail(button);
    if (!image.hasAttribute('src')) observer.observe(button);
  }
  releaseGuideFrames = () => {
    observer.disconnect();
    pending.clear();
    discardDecoder();
    releaseGuideFrames = () => {};
  };
}
