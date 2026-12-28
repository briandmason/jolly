(() => {
const fileNumber = (name) => (/^0*(\d+[a-z]?)(?![a-z0-9])/i.exec(name) || [])[1]?.toLowerCase();

// A line of the message that starts with the numbers of files ("03/04 Which hall?") belongs beside those files.
function takeQuestions(body, files) {
  const byNumber = new Map();
  for (const f of files) {
    const n = f.kind === 'audio' && fileNumber(f.name);
    if (n && !byNumber.has(n)) byNumber.set(n, f.rel);
  }
  const asked = [], rest = [];
  for (const line of String(body || '').split('\n')) {
    const m = /^\s*(?:[-*]\s+)?(\d+[a-z]?(?:\s*(?:\/|,|&|and|or|vs\.?)\s*\d+[a-z]?)*)[.:)]?\s+(\S.*)$/i.exec(line);
    const rels = m ? m[1].match(/\d+[a-z]?/gi).map((n) => byNumber.get(n.replace(/^0+(?=\d)/, '').toLowerCase())) : [];
    if (rels.length && rels.every(Boolean)) asked.push({ rels, numbers: m[1], text: m[2] });
    else rest.push(line);
  }
  return { asked, text: rest.join('\n') };
}

// The files that play as one: those a question names together, else those that are one performance.
function mixGroups(audios, asked) {
  const groups = [];
  const oneMusic = (a, b) => (a.music && b.music ? a.music === b.music : null);
  const left = new Set(audios);
  const gather = (first, joins) => {
    const g = { files: [first], asks: [] };
    left.delete(first);
    for (const f of [...left]) if (joins(f)) { g.files.push(f); left.delete(f); }
    groups.push(g);
  };
  for (const f of audios) {
    if (!left.has(f)) continue;
    const together = asked.find((q) => q.rels.length > 1 && q.rels.includes(f.rel));
    if (together) gather(f, (o) => together.rels.includes(o.rel) && oneMusic(f, o) !== false);
    else gather(f, (o) => !asked.some((q) => q.rels.length > 1 && q.rels.includes(o.rel)) && oneMusic(f, o));
  }
  for (const q of asked) groups.find((g) => g.files.some((f) => f.rel === q.rels[0]))?.asks.push(q);
  return groups;
}

// What tells a group's files apart: their names without what they share at the front.
function takeNames(files) {
  const names = files.map((f) => f.name.replace(/\.[^.]+$/, ''));
  if (names.length < 2) return names;
  const parts = names.map((n) => /^(\d+[a-z]?)?[\s._-]*(.*)$/i.exec(n));
  const words = parts.map((m) => m[2].split(/(?<=[\s,])/));
  let same = 0;
  while (words.every((w) => same < w.length - 1 && w[same] === words[0][same])) same++;
  return parts.map((m, i) => [m[1], words[i].slice(same).join('').replace(/^[\s,–-]+/, '')].filter(Boolean).join(' '));
}

function renderMix(group, postId) {
  const names = takeNames(group.files);
  const asks = group.asks.map((q) => `<div class="mix-ask"><span>${renderInlineMarkdown(q.text)
    .replace(/(?<![\d:])(\d{1,2}):([0-5]\d)(?![\d:]| [A-Z]{2,4}\b)/g, (t, m, sec) => `<button type="button" class="mix-at" data-at="${m * 60 + +sec}">${t}</button>`)}</span>
    ${LIVE ? `<button type="button" class="mix-answer" data-answer="${esc(q.numbers)}" data-answer-id="${postId}"><span class="btn">Answer</span></button>` : ''}</div>`).join('');
  return `<div class="mix" data-on="0">${asks}
    <div class="mix-takes">${group.files.map((f, i) => `<button type="button" class="mix-take ${i ? '' : 'on'}" data-take="${i}" title="${esc(f.name)}"><span>${esc(names[i])}</span></button>`).join('')}</div>
    <div class="mix-bar" data-media-controls><button type="button" class="mix-play" aria-label="Play or pause"><span></span></button>
      <input class="mix-seek" type="range" min="0" max="1000" value="0" aria-label="Place in the music"><span class="mix-time"></span></div>
    ${group.files.map((f) => `<audio preload="none" src="${fileHref(f.rel)}"></audio>`).join('')}
  </div>`;
}

document.addEventListener('play', (e) => {
  const mix = e.target.closest('.mix');
  document.querySelectorAll('audio, video').forEach((el) => {
    // Two takes of one mix overlap for a moment while one hands over to the other.
    if (el !== e.target && !el.paused && !(mix && el.closest('.mix') === mix)) el.pause();
  });
  document.querySelectorAll('.mix').forEach((m) => { if (m !== mix) cancelMixRetry(m); });
}, true);

// Takes of one performance play as one: the open take is `data-on`, and `heard` is the one sounding now.
const mixTakes = (mix) => [...mix.querySelectorAll('audio')];
const heard = (mix) => mix._heard || mixTakes(mix)[mix.dataset.on];
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const once = (el, event, most = 4000) => new Promise((done) => {
  const t = setTimeout(done, most);
  el.addEventListener(event, () => { clearTimeout(t); done(); }, { once: true });
});

function paintMix(mix) {
  const a = heard(mix);
  mix.classList.toggle('playing', !a.paused);
  if (!a.duration) return;
  mix.querySelector('.mix-seek').value = 1000 * a.currentTime / a.duration;
  mix.querySelector('.mix-time').textContent = `${clock(a.currentTime)} / ${clock(a.duration)}`;
}
for (const on of ['play', 'pause', 'ended', 'timeupdate', 'loadedmetadata']) {
  document.addEventListener(on, (e) => { const mix = e.target.closest?.('.mix'); if (mix) paintMix(mix); }, true);
}
document.addEventListener('error', (e) => {
  const mix = e.target.closest?.('.mix');
  if (mix && e.target === heard(mix) && mix._playWant) handleMixError(mix, e.target, mix._playWant);
}, true);

// `place` turns the length into seconds, for a take whose length is not known yet.
async function seekMix(a, place) {
  if (a.readyState < 1) {
    if (a.paused) { a.preload = 'metadata'; a.load(); }
    await once(a, 'loadedmetadata', 20000);
  }
  if (a.duration) a.currentTime = Math.min(place(a.duration), a.duration - 0.05);
}

function cancelMixRetry(mix) {
  mix._playWant = null;
  if (mix._retryTimer) { clearTimeout(mix._retryTimer); mix._retryTimer = null; }
}

function handleMixError(mix, a, want) {
  if (mix._playWant !== want || heard(mix) !== a || want.handled) return;
  want.handled = true;
  const timeEl = mix.querySelector('.mix-time');
  if (!want.retried) {
    if (timeEl && !a.duration) timeEl.textContent = 'Retrying…';
    mix._retryTimer = setTimeout(() => {
      mix._retryTimer = null;
      if (mix._playWant !== want || heard(mix) !== a) return;
      const next = mix._playWant = { retried: true, handled: false };
      a.muted = false;
      a.load();
      a.play().catch((err) => {
        if (err?.name !== 'AbortError' || a.error) handleMixError(mix, a, next);
      });
    }, 1500);
    return;
  }
  mix._playWant = null;
  mix.classList.remove('playing');
  if (timeEl) timeEl.textContent = 'Audio error — tap Play to retry';
}

function playMix(mix) {
  const a = heard(mix);
  cancelMixRetry(mix);
  const want = mix._playWant = { retried: false, handled: false };
  a.muted = false;
  if (a.error || a.networkState === HTMLMediaElement.NETWORK_NO_SOURCE) {
    const timeEl = mix.querySelector('.mix-time');
    if (timeEl && !a.duration) timeEl.textContent = 'Loading…';
    a.load();
  }
  a.play().catch((err) => {
    if (err?.name !== 'AbortError' || a.error) handleMixError(mix, a, want);
  });
}

function pauseMix(mix) {
  const at = heard(mix).currentTime;
  mix._turn = null;
  cancelMixRetry(mix);
  for (const a of mixTakes(mix)) a.pause();
  const open = mixTakes(mix)[mix.dataset.on];
  if (heard(mix) !== open) { mix._heard = open; seekMix(open, () => at); }
  const timeEl = mix.querySelector('.mix-time');
  if (timeEl && !heard(mix).duration) timeEl.textContent = '';
}

// The take in the ear goes on until the other runs beside it, silent and at the same moment. Then they trade.
async function openTake(mix, n) {
  if (Number(mix.dataset.on) === n) return;
  const from = heard(mix), to = mixTakes(mix)[n], turn = mix._turn = {};
  cancelMixRetry(mix);
  mix.dataset.on = n;
  mix.querySelectorAll('.mix-take').forEach((b, i) => b.classList.toggle('on', i === n));
  mix._heard = from;
  if (from === to) { for (const a of mixTakes(mix)) if (a !== to) a.pause(); return; }
  if (from.paused) {
    const at = from.currentTime;
    mix._heard = to;
    if (at || to.readyState) await seekMix(to, () => at);
    return paintMix(mix);
  }
  to.muted = true;
  if (to.error || to.networkState === HTMLMediaElement.NETWORK_NO_SOURCE) to.load();
  to.play().catch(() => {});  // now, inside the tap: later an iPhone refuses
  let lead = 0.05;
  for (let i = 0; i < 5; i++) {
    const sought = once(to, 'seeked', 20000);
    await seekMix(to, () => from.currentTime + lead);
    await sought;
    await new Promise((done) => setTimeout(done, 120));
    if (mix._turn !== turn || from.paused) break;
    const off = to.currentTime - from.currentTime;
    if (Math.abs(off) < 0.012) break;
    lead -= off;
  }
  if (mix._turn !== turn) { if (mixTakes(mix)[mix.dataset.on] !== to && heard(mix) !== to) to.pause(); return; }
  mix._turn = null;
  mix._heard = to;
  if (from.paused) { to.pause(); to.muted = false; return paintMix(mix); }
  to.muted = false;
  from.pause();
  paintMix(mix);
}

document.addEventListener('input', (e) => {
  const mix = e.target.matches('.mix-seek') && e.target.closest('.mix');
  if (mix) seekMix(heard(mix), (length) => length * e.target.value / 1000);
});

document.addEventListener('click', (e) => {
  const mix = e.target.closest('.mix');
  if (!mix) return;
  const take = e.target.closest('.mix-take'), at = e.target.closest('.mix-at'), answer = e.target.closest('[data-answer]');
  if (take) openTake(mix, Number(take.dataset.take));
  else if (e.target.closest('.mix-play')) { if (heard(mix).paused) playMix(mix); else pauseMix(mix); }
  else if (at) { playMix(mix); seekMix(heard(mix), () => Math.max(0, at.dataset.at - 2)); }
  else if (answer) {
    const post = DATA.posts.find((p) => p.id === Number(answer.dataset.answerId)), ta = $('msg-input');
    state.replyTo = { id: post.id, author: post.author, auto: false };
    state.replyCleared = false;
    renderReplyBanner();
    ta.value = `${ta.value.trim() ? `${ta.value.trimEnd()}\n` : ''}${answer.dataset.answer}: `;
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    ta.focus();
  }
});

attachmentUI.questions = takeQuestions;
attachmentUI.audio = (files, asked, postId) => mixGroups(files, asked).map((g) => renderMix(g, postId)).join('');
attachmentUI.handlesPlayback = true;
})();
