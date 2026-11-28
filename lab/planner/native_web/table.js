/* Ink & Lore table: tabletop and lab modes over the planner play server.
   The server records every move (planner/table_moves.py); this page replays them
   one at a time with captions and animations, then shows the live position. */
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
const CATALOG = (window.PlayCatalog && window.PlayCatalog.cards) || [];
const BY_ID = new Map(CATALOG.map(c => [c.id, c]));
const INKS = ['Amber', 'Amethyst', 'Emerald', 'Ruby', 'Sapphire', 'Steel'];
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private window */ } },
  del(k) { try { localStorage.removeItem(k); } catch { /* ignore */ } },
};

const S = {
  gameId: store.get('inklore-table-id', null), table: null, cards: {}, history: [], queue: [], lastQueued: 0,
  animating: false, skip: false, busy: false, thinking: false, speed: store.get('inklore-speed', 1),
  mode: store.get('inklore-mode', 'table'), menu: null, targeting: null, mulligan: new Set(), viewing: null,
  reviewShown: false, flagged: new Set(), colors: store.get('inklore-colors', ['Amber', 'Amethyst']), autoTimer: 0,
  current: null, replaying: false, zoneView: null,
  watchPaused: true, watchTimer: 0, setupOpen: false, experience: location.hash === '#watch' ? 'watch' : 'play',
  focus: null,       // a drill-down inside the current choice: {rev, uid, to} or {rev, hand}; dropped when the table changes
  nameQuery: null,   // what the player typed into the card-name search: {rev, q}
};
const PERMS = new Map();
let discoveryDecks = [], discoveryLoadError = false, deckListsFocus = null;
let discoveryBankNote = '';
let playModels = [], modelsLoadError = false;
let nativeSearch = {revision: -1, text: ''};
let localServerReady = null, watchSupported = false;
let watchDeckBanks = {discovered: [], tournament: []}, watchDeckBanksLoaded = false, watchTournamentNote = '';
const watchChoices = {
  left: {source:'discovered', id:null, query:''},
  right: {source:'tournament', id:null, query:''},
};
const watchSearchTimers = {};

function renderLocalStatus(ready = localServerReady) {
  localServerReady = ready;
  const status = $('local-status');
  status.classList.toggle('ready', ready === true);
  status.classList.toggle('unavailable', ready === false);
  status.textContent = ready === true ? (navigator.onLine === false ? 'Offline · local bot connected' : 'Local bot connected') : ready === false ? 'Local server unavailable' : 'Connecting to local bot…';
  status.title = ready === false ? 'Open the local play server, then reload this page. Internet access is not needed.' : 'The game and neural bot run on this Mac, without internet.';
}
window.addEventListener('online', () => renderLocalStatus());
window.addEventListener('offline', () => renderLocalStatus());

/* ---------- small helpers ---------- */
function info(cid) {
  return S.cards[cid] || BY_ID.get(cid) || {label: 'Card', type: 'Character', cost: 0, strength: 0, willpower: 0, lore: 0, source_text: '', image: null};
}
const baseName = cid => info(cid).label.split(' - ')[0];
const T = ms => (S.skip || S.speed === 0) ? 0 : ms / S.speed;
const nameOf = seat => (S.table && S.table.names ? S.table.names[seat] : (seat ? 'Bot' : 'You'));
let labelPairs = [];
// Base names shared by two or more versions the page has seen ("Mickey Mouse - True Friend" and
// "Mickey Mouse - Brave Little Prince"): those always keep their version, or two cards read the same.
const AMBIGUOUS = new Set();
function refreshLabels() {
  const byBase = new Map();
  for (const c of Object.values(S.cards)) {
    const l = c && c.label;
    if (!l || !l.includes(' - ')) continue;
    const base = l.split(' - ')[0];
    if (!byBase.has(base)) byBase.set(base, new Set());
    byBase.get(base).add(l);
  }
  AMBIGUOUS.clear();
  labelPairs = [];
  for (const [base, labels] of byBase) {
    if (labels.size > 1) AMBIGUOUS.add(base);
    else labelPairs.push([[...labels][0], base]);
  }
  labelPairs.sort((a, b) => b[0].length - a[0].length);
}
function shortText(text) {
  let out = String(text || '');
  for (const [full, short] of labelPairs) if (out.includes(full)) out = out.split(full).join(short);
  return out;
}
/* A card's name as the page shows it: the short name, or the full one when another version shares it. */
function displayName(cid) {
  const label = info(cid).label;
  const base = label.split(' - ')[0];
  return AMBIGUOUS.has(base) ? label : base;
}
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
/* What an action costs, from the server's payment: "2 ink + 1 ink drop", "Free", or '' when unknown. */
function pays(a) {
  if (S.table?.native_engine && a?.cost_text) return a.cost_text;
  if (S.table?.native_engine && Number.isFinite(a?.cost_total)) return a.cost_total ? `${a.cost_total} ink` : 'Free';
  if (!a || !a.payment) return '';
  const ink = a.payment.ready_ink || 0, drops = a.payment.ink_drops || 0;
  if (!ink && !drops) return 'Free';
  return [ink ? `${ink} ink` : '', drops ? plural(drops, 'ink drop') : ''].filter(Boolean).join(' + ');
}
/* Older servers send no payment for quests, challenges and moves; they still say when ink drops pay. */
const dropsText = a => (a && a.drops ? 'uses ' + plural(a.drops, 'ink drop') : '');
/* The cost line of a play: what you will actually pay, and the printed cost when it differs. */
function costLine(a, cid) {
  if (S.table?.native_engine) return Number.isFinite(a.cost_total) ? (a.cost_total ? `Costs ${a.cost_total} ink` : 'Free') : (a.cost_text || 'Payment follows the card’s rule');
  if (a.payment) {
    const p = pays(a);
    const total = (a.payment.ready_ink || 0) + (a.payment.ink_drops || 0);
    const printed = info(cid).cost;
    const normal = (a.kind === 'play' || a.method === 'paid') && !a.source && !a.sources;
    const note = normal && cid && typeof printed === 'number' && printed !== total ? ` (printed ${printed})` : '';
    return (p === 'Free' ? 'Free' : 'Costs ' + p) + note;
  }
  if (a.kind === 'play') return `Costs ${info(cid).cost} ink` + (a.drops ? ` · uses ${a.drops} ink drops` : '');
  return a.method === 'free' ? 'Free' : '';
}
/* Actions with equal keys do the same thing (copies of one card), so one control stands for all of them.
   The server says so in `same`; older servers don't, and then copies are told apart only by index. */
const SAME_IGNORE = new Set(['id', 'label', 'family', 'index', 'indices', 'choice_card', 'source_ref']);
function sameKey(a) {
  if (a.same != null) return a.same;
  return JSON.stringify(Object.keys(a).filter(k => !SAME_IGNORE.has(k)).sort().map(k => [k, a[k]]));
}
function distinct(list) {
  const seen = new Set();
  return list.filter(a => { const k = sameKey(a); if (seen.has(k)) return false; seen.add(k); return true; });
}
/* Outside a card's own tile an older server's actions are never folded: without `same`, two actions that
   differ only in a field the page doesn't receive (Raksha's discount, which trigger) would look equal. */
function distinctStrict(list) {
  const seen = new Set();
  return list.filter(a => { const k = a.same != null ? a.same : '#' + a.id; if (seen.has(k)) return false; seen.add(k); return true; });
}
/* The permanents an option is about, so hovering it lights them up on the board. */
function hlUids(a) {
  const out = [];
  for (const v of [a.source, ...(Array.isArray(a.sources) ? a.sources : []), a.target, a.to_target, a.subject, a.source_under]) {
    if (typeof v === 'number' && !out.includes(v)) out.push(v);
  }
  return out;
}
function hlAttr(a) {
  const uids = hlUids(a);
  return uids.length ? ` data-hl="${uids.join(',')}"` : '';
}
function setHighlight(list) {
  const want = new Set(String(list || '').split(',').filter(Boolean).map(Number));
  for (const [uid, el] of PERMS) el.classList.toggle('hl', want.has(uid));
}
function toast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(toast.t);
  toast.t = setTimeout(() => el.classList.remove('show'), 3200);
}
function rect(el) { return el ? el.getBoundingClientRect() : null; }
function center(r) { return {x: r.left + r.width / 2, y: r.top + r.height / 2}; }
function cardImg(cid, cls = '') {
  const c = info(cid);
  return c.image ? `<img class="${cls}" src="${esc(c.image)}" alt="" draggable="false" loading="lazy">` : '';
}
function setSpeed(v) {
  S.speed = Number(v);
  store.set('inklore-speed', S.speed);
  document.documentElement.style.setProperty('--t', S.speed ? String(1 / S.speed) : '0.001');
  $('speed').value = String(S.speed);
}
function setMode(m) {
  S.mode = m === 'lab' ? 'lab' : 'table';
  store.set('inklore-mode', S.mode);
  document.body.classList.toggle('mode-lab', S.mode === 'lab');
  document.body.classList.toggle('mode-table', S.mode === 'table');
  for (const b of document.querySelectorAll('.seg button')) b.classList.toggle('on', b.dataset.mode === S.mode);
  if (S.table) { if (S.viewing) showPast(S.viewing); else renderLive(); }
}

/* ---------- server ---------- */
async function api(path, data) {
  let r;
  try {
    r = await fetch(path, {method: data ? 'POST' : 'GET', headers: data ? {'Content-Type': 'application/json'} : {},
      body: data ? JSON.stringify(data) : undefined, credentials: 'same-origin', cache: 'no-store'});
  } catch {
    renderLocalStatus(false);
    throw Error('The local play server is unavailable. Keep it running and reload this page. Internet is not required.');
  }
  renderLocalStatus(true);
  let v;
  try { v = await r.json(); } catch { throw Error('The play page did not answer. Is it still running?'); }
  if (!r.ok) { const e = Error(v.error || 'The table could not be updated.'); e.status = r.status; throw e; }
  return v;
}
async function request(path, extra = {}) {
  if (S.busy || !S.gameId || !S.table) return;
  S.busy = true;
  if (S.table.watch && path !== '/api/advance') { S.busy = false; return; }
  S.thinking = path === '/api/advance';
  renderControls();
  if (S.thinking) caption(`<b>${esc(nameOf(S.table.watch ? (S.table.actor ?? S.table.view?.active ?? 0) : 1))}</b> is thinking`, 'thinking');
  try {
    accept(await api(path, {id: S.gameId, revision: S.table.revision, ...extra}));
  } catch (e) {
    toast(e.message);
    try { accept(await api('/api/table?id=' + encodeURIComponent(S.gameId))); } catch { /* keep what we have */ }
  } finally {
    S.busy = false;
    S.thinking = false;
    if (!S.animating) { renderLive(); maybeAdvance(); }
  }
}
// The discard viewer, a drill-down and a name search belong to the choice they were opened for.
function act(id) {
  S.zoneView = null;
  S.focus = null;
  S.nameQuery = null;
  closeMenu(); clearTargeting(); hideZoom(); setHighlight('');
  return request('/api/action', {action: id});
}

function mergeCards(cards) {
  if (cards) { Object.assign(S.cards, cards); refreshLabels(); }
}
async function accept(snap, initial = false) {
  mergeCards(snap.cards);
  S.table = snap;
  if (initial) {
    S.lastQueued = snap.move_count || 0;
    try { const all = await api(`/api/moves?id=${encodeURIComponent(S.gameId)}&since=0`); mergeCards(all.cards); S.history = all.moves; } catch { S.history = snap.moves || []; }
    renderLive();
    maybeAdvance();
    return;
  }
  let fresh = (snap.moves || []).filter(m => m.n > S.lastQueued);
  if (fresh.length && fresh[0].n > S.lastQueued + 1) {
    try { const gap = await api(`/api/moves?id=${encodeURIComponent(S.gameId)}&since=${S.lastQueued}`); mergeCards(gap.cards); fresh = gap.moves; } catch { /* animate what we have */ }
  }
  for (const m of fresh) { S.history.push(m); S.queue.push(m); S.lastQueued = m.n; }
  if (fresh.length) pump(); else if (!S.animating) renderLive();
}
function clearWatchTimer() { clearTimeout(S.watchTimer); S.watchTimer = 0; }
function watchActive() { return !!S.table?.watch; }
function watchCanMove() {
  const t = S.table;
  return !!t?.watch && t.winner === null && !t.finished && !t.error && !t.budget_exhausted;
}
function pauseWatch() {
  S.watchPaused = true;
  clearWatchTimer();
  if (watchActive()) renderControls();
}
function maybeAdvance() {
  const t = S.table;
  if (!t || S.busy || S.animating || S.queue.length || S.viewing || S.replaying) return;
  if (t.watch) {
    if (S.watchPaused || document.hidden || !$('setup').classList.contains('hidden') || !watchCanMove() || S.watchTimer) return;
    const game = S.gameId;
    S.watchTimer = setTimeout(() => {
      S.watchTimer = 0;
      if (game === S.gameId && !S.watchPaused && !document.hidden && !$('game').classList.contains('hidden') && !S.busy && !S.animating && !S.queue.length && !S.viewing && watchCanMove()) request('/api/advance');
    }, S.speed === 0 ? 60 : Math.max(180, T(900)));
    return;
  }
  if (t.actor === 1 && t.winner === null && !t.finished && !t.opening && !t.error && !t.budget_exhausted) request('/api/advance');
}

/* ---------- animation queue ---------- */
// Moves whose card is played: the bot's get a spotlight, since the card comes from a zone you can't see.
const PLAY_KINDS = ['play', 'shift', 'vm_play_free', 'vm_playrule', 'vm_reveal_play', 'play_rule', 'shift_variant'];
// Moves that already name and show their own card: the mover's reveal of that card adds nothing.
const OWN_CARD_KINDS = new Set([...PLAY_KINDS, 'ink', 'sing', 'begin_singing']);
/* [[seat, [card, ...]], ...]: the cards a move revealed, grouped by whose they are. */
function revealsOf(m) {
  const by = new Map();
  for (const ev of (m && m.events) || []) {
    if (ev.event !== 'reveal' || !ev.card) continue;
    if (OWN_CARD_KINDS.has(m.kind) && ev.card === m.card && ev.player === m.seat) continue;
    const seat = ev.player === 1 ? 1 : 0;
    if (!by.has(seat)) by.set(seat, []);
    by.get(seat).push(ev.card);
  }
  return [...by];
}
/* Cards revealed by `seat` during the current turn, newest last, each once. */
function revealedThisTurn(seat) {
  const t = S.table;
  if (!t || !t.view) return [];
  const out = [];
  for (const m of S.history) {
    if (m.turn !== t.view.turn) continue;
    for (const [who, cards] of revealsOf(m)) if (who === seat) for (const c of cards) { const i = out.indexOf(c); if (i >= 0) out.splice(i, 1); out.push(c); }
  }
  return out.slice(-8);
}
async function pump() {
  if (S.animating) return;
  S.animating = true;
  renderControls();
  closeMenu();
  hideZoom();
  try {
    while (S.queue.length) {
      const m = S.queue.shift();
      if (S.viewing) continue;
      await animateMove(m);
    }
  } finally {
    S.animating = false;
    S.skip = false;
    S.current = null;
    renderLive();
    maybeAdvance();
  }
}

async function animateMove(m, replay = false) {
  S.current = m.n;
  const mine = m.seat === 0 && !watchActive();
  const pace = mine ? 0.6 : 1;
  const ms = x => T(x * pace);
  captionMove(m, !replay);
  markRail(m.n);
  const k = m.kind;
  if (!S.skip && S.speed) {
    if (PLAY_KINDS.includes(k) && m.card && !mine) await spotlight(m.card, ms(1000), `${nameOf(m.seat)} plays`);
    if (k === 'sing' && m.card) await spotlight(m.card, ms(1000), `Sung by ${m.singer != null ? uidName(m.singer) : nameOf(m.seat)}`);
    if (k === 'begin_singing' && m.card && !mine) await spotlight(m.card, ms(1000), `${nameOf(m.seat)} sings it together`);
    // Cards this move revealed (a hand shown to everyone, a deck top): one at a time per player.
    for (const [seat, cards] of revealsOf(m)) {
      const who = seat === 0 && !watchActive() ? 'You reveal' : `${nameOf(seat)} reveals`;
      if (cards.length === 1) await spotlight(cards[0], ms(1000), who);
      else await revealRow(cards, ms(1200), who);
    }
    if (k === 'ink') await inkFly(m.seat, replay ? null : (m.card || null), ms(520));
    if (m.ability && ['resolve', 'resolve_action', 'activate'].includes(k) && (m.ability.name || (m.events && m.events.length))) await banner(m.ability, ms(1250));
    if (k === 'challenge') await lunge(m.source, m.target, ms(380));
    await pops(m, ms(520));
  }
  const animate = !S.skip && S.speed > 0;
  renderView(m.after, {animate, move: m, deferLore: animate && m.lore_delta.some(d => d)});
  if (animate) {
    await loreFloat(m, ms(700));
    if (k === 'end') await turnBanner(m.after, ms(900));
    await sleep(ms(mine ? 160 : 300));
  } else {
    renderHud(0, m.after.sides[0]);
    renderHud(1, m.after.sides[1]);
  }
}

/* ---------- effects ---------- */
function fx(html, cls) {
  const el = document.createElement('div');
  el.className = cls;
  el.innerHTML = html;
  $('fx').appendChild(el);
  return el;
}
async function spotlight(cid, ms, who) {
  const c = info(cid);
  const el = fx((c.image ? `<img src="${esc(c.image)}" alt="">` : `<div class="alt">${esc(c.label)}</div>`) + `<span class="who">${esc(who)}</span>`, 'spot');
  await frame();
  el.classList.add('show');
  await sleep(ms);
  el.classList.remove('show');
  await sleep(T(260));
  el.remove();
}
async function revealRow(cids, ms, who) {
  const pics = cids.map(cid => { const c = info(cid); return c.image ? `<img src="${esc(c.image)}" alt="${esc(c.label)}">` : `<div class="alt">${esc(c.label)}</div>`; });
  const el = fx(`<div class="row">${pics.join('')}</div><span class="who">${esc(who)}</span>`, 'spot many');
  await frame();
  el.classList.add('show');
  await sleep(ms);
  el.classList.remove('show');
  await sleep(T(260));
  el.remove();
}
async function banner(ab, ms) {
  const c = ab.card ? info(ab.card) : null;
  const el = fx(`${c && c.image ? `<img src="${esc(c.image)}" alt="">` : ''}<div><div class="nm">${esc(c ? c.label : '')}</div>
    <div class="ab">${esc(ab.name || 'Ability')}</div><div class="tx">${esc((ab.text || '').replace(/^[A-Z0-9'’!?.,&:\s—-]+(?=[A-Z][a-z])/, ''))}</div></div>`, 'banner');
  await frame();
  el.classList.add('show');
  await sleep(ms);
  el.classList.remove('show');
  await sleep(T(260));
  el.remove();
}
async function turnBanner(view, ms) {
  if (view.winner !== null && view.winner !== undefined) return;
  const el = fx(view.active === 0 && !watchActive() ? 'Your turn' : `${esc(nameOf(view.active))}'s turn`, 'turnbanner');
  await frame();
  el.classList.add('show');
  await sleep(ms);
  el.classList.remove('show');
  await sleep(T(250));
  el.remove();
}
async function lunge(src, tgt, ms) {
  const a = PERMS.get(src), b = PERMS.get(tgt);
  if (!a || !b) return;
  const ca = center(rect(a)), cb = center(rect(b));
  const dx = (cb.x - ca.x) * 0.78, dy = (cb.y - ca.y) * 0.78;
  a.style.zIndex = 10;
  a.animate([{transform: 'none'}, {transform: 'translate(0,0) scale(1.08)', offset: 0.25},
    {transform: `translate(${dx}px,${dy}px) scale(1.1)`, offset: 0.6}, {transform: 'none'}],
    {duration: ms * 2.2, easing: 'cubic-bezier(.45,0,.25,1)'});
  await sleep(ms * 1.3);
  const f = fx('', 'flash');
  f.style.left = cb.x + 'px';
  f.style.top = cb.y + 'px';
  await frame();
  f.style.transform = 'translate(-50%,-50%) scale(1.6)';
  f.style.opacity = '0';
  b.classList.add('hit');
  await sleep(ms * 0.9);
  b.classList.remove('hit');
  a.style.zIndex = '';
  setTimeout(() => f.remove(), 400);
}
function floatText(text, cls, from, to) {
  const el = fx(esc(text), 'float ' + cls);
  el.style.left = (from.x - 14) + 'px';
  el.style.top = (from.y - 14) + 'px';
  requestAnimationFrame(() => {
    el.style.transform = `translate(${to.x - from.x}px,${to.y - from.y}px)`;
    el.style.opacity = to.fade === false ? '1' : '0';
  });
  return el;
}
async function pops(m, ms) {
  let any = false;
  const sum = {};
  for (const ev of m.events || []) {
    if ((ev.event === 'damage' || ev.event === 'healed') && ev.uid != null && ev.amount) {
      const key = ev.event + ':' + ev.uid;
      sum[key] = (sum[key] || 0) + ev.amount;
    }
  }
  for (const [key, amount] of Object.entries(sum)) {
    const [kind, uid] = key.split(':');
    const el = PERMS.get(Number(uid));
    if (!el) continue;
    const c = center(rect(el));
    const f = floatText((kind === 'damage' ? '−' : '+') + amount, kind === 'damage' ? 'dmg-f' : 'heal-f', c, {x: c.x, y: c.y - 46});
    setTimeout(() => f.remove(), ms + 900);
    any = true;
  }
  if (any) await sleep(ms);
}
async function loreFloat(m, ms) {
  const jobs = [];
  m.lore_delta.forEach((d, seat) => {
    const gem = document.querySelector(`#hud-${seat} .gem`);
    if (!d || !gem) return;
    let from;
    const src = m.kind === 'quest' ? PERMS.get(m.source) : null;
    from = src ? center(rect(src)) : center(rect($('board-' + seat)));
    const to = center(rect(gem));
    const f = floatText((d > 0 ? '+' : '−') + Math.abs(d) + ' ◆', 'lore-f', from, {x: to.x, y: to.y, fade: false});
    jobs.push(sleep(ms).then(() => {
      f.remove();
      const span = gem.querySelector('span');
      if (span) span.textContent = m.after.sides[seat].lore;
      gem.classList.remove('pulse');
      void gem.offsetWidth;
      gem.classList.add('pulse');
      renderHud(seat, m.after.sides[seat]);
    }));
  });
  await Promise.all(jobs);
}
async function inkFly(seat, cid, ms) {
  const from = seat === 0 ? center(rect($('hand'))) : center(rect(watchActive() ? $('watch-hand-1') : (document.querySelector('#hud-1 .backs') || $('hud-1'))));
  const well = document.querySelector(`#hud-${seat} .inkwell`);
  if (!well) return;
  const to = center(rect(well));
  const el = fx(cid ? cardImg(cid) : '', 'flyer');
  el.style.width = '46px';
  el.style.height = '64px';
  el.style.left = (from.x - 23) + 'px';
  el.style.top = (from.y - 32) + 'px';
  await frame();
  el.style.transform = `translate(${to.x - from.x}px,${to.y - from.y}px) rotate(-200deg) scale(.35)`;
  el.style.opacity = '.2';
  await sleep(ms);
  el.remove();
}
function exitGhost(el, seat, destination) {
  const r = rect(el);
  if (!r || !r.width) return;
  const img = el.querySelector('img');
  const g = fx(img ? `<img src="${esc(img.getAttribute('src'))}" alt="">` : '', 'ghost-card');
  Object.assign(g.style, {left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px'});
  let target = document.querySelector(`#hud-${seat} .pile.discard .stack`);
  if (destination === 'hand') target = seat === 0 ? $('hand') : watchActive() ? $('watch-hand-1') : document.querySelector('#hud-1 .backs');
  if (destination === 'deck') target = document.querySelector(`#hud-${seat} .pile.deck .stack`);
  const to = target ? center(rect(target)) : {x: r.left, y: r.top + 200};
  const c = center(r);
  requestAnimationFrame(() => {
    g.style.transform = `translate(${to.x - c.x}px,${to.y - c.y}px) scale(.25) rotate(${seat ? -25 : 25}deg)`;
    g.style.opacity = '0';
  });
  setTimeout(() => g.remove(), T(600) + 80);
}
function uidName(uid) {
  for (const m of [...S.history].reverse()) {
    for (const side of m.after.sides) for (const b of side.board) if (b.uid === uid) return displayName(b.card);
  }
  if (S.table) for (const side of S.table.view.sides) for (const b of side.board) if (b.uid === uid) return displayName(b.card);
  return 'a character';
}
/* A permanent's name on the live board, told apart from its twins the way the server's labels do:
   "(yours)" / "(Planner's)" when both players have one, "(copy 2)" for a player's second copy. */
function permName(uid) {
  const rows = [];
  if (S.table && S.table.view) S.table.view.sides.forEach((side, seat) => side.board.forEach(b => rows.push({seat, b})));
  const me = rows.find(r => r.b.uid === uid);
  if (!me) return uidName(uid);
  const twins = rows.filter(r => r.b.card === me.b.card);
  const name = displayName(me.b.card);
  if (twins.length < 2) return name;
  const tags = [];
  if (twins.some(r => r.seat !== me.seat)) tags.push(me.seat === 0 ? 'yours' : `${nameOf(1)}'s`);
  const mine = twins.filter(r => r.seat === me.seat);
  if (mine.length > 1) tags.push(`copy ${mine.indexOf(me) + 1}`);
  return `${name} (${tags.join(', ')})`;
}

/* ---------- rendering ---------- */
function caption(html, cls = '') {
  const el = $('caption');
  el.className = 'caption ' + cls;
  el.innerHTML = html;
}
function inkName(m, reveal) {
  return m.card && (watchActive() || reveal || (S.table && S.table.winner !== null)) ? displayName(m.card) : 'a card';
}
function captionMove(m, reveal = false) {
  const who = nameOf(m.seat);
  let text = m.kind === 'end' ? (m.seat === 0 && !watchActive() ? 'end your turn' : 'ends the turn') : shortText(m.text);
  if (m.kind === 'ink') text = (m.seat === 0 ? 'ink ' : 'inks ') + inkName(m, reveal);
  caption(`<b>${esc(who)}</b> · ${esc(text)}${m.summary ? ` <span class="sum">${esc(m.summary)}</span>` : ''}`);
}
function questPotential(side) {
  return side.board.filter(b => b.type === 'Character').reduce((n, b) => n + (b.lore || 0), 0);
}
/* What the discard's actions do with its cards: 'play', 'ink' (Moana - Curious Explorer), 'play or ink', or ''. */
function discardVerb(acts) {
  const kinds = new Set(acts.map(a => a.kind));
  if (!kinds.size) return '';
  if (kinds.has('ink')) return kinds.size === 1 ? 'ink' : 'play or ink';
  return 'play';
}
const DISCARD_PAST = {play: 'played', ink: 'inked', 'play or ink': 'played or inked'};
function renderHud(seat, side, opts = {}) {
  const el = $('hud-' + seat);
  if (!el || !side) return;
  const gemNow = el.querySelector('.gem span');
  const lore = opts.deferLore && gemNow ? Number(gemNow.textContent) : side.lore;
  const prevInk = Number(el.dataset.ink || 0);
  el.dataset.ink = side.ink;
  const drops = [];
  for (let i = 0; i < side.ink; i++) drops.push(`<span class="drop${i < side.ready_ink ? ' ready' : ''}${i >= prevInk && prevInk ? ' new' : ''}"></span>`);
  const top = side.discard_top ? info(side.discard_top) : null;
  const who = watchActive() ? esc(nameOf(seat)) : seat === 0 ? 'You' : esc(S.table && S.table.opponent ? S.table.opponent.label : nameOf(1));
  const deckOrigin = watchActive() ? S.table?.deck_origins?.[seat] : null;
  const sourceKind = deckOrigin?.kind === 'tournament' ? 'tournament' : deckOrigin && (deckOrigin.kind === 'discovery' || deckOrigin.rank != null) ? 'discovered' : '';
  const sourceText = sourceKind === 'tournament' ? `TOURNAMENT LIST${deckOrigin.player ? ' · ' + deckOrigin.player : ''}` : sourceKind === 'discovered' ? 'BOT-DISCOVERED' : 'SAVED DECK';
  const sourceBadge = deckOrigin ? `<small class="watch-hud-source ${sourceKind}" title="${esc(deckOrigin.label || sourceText)}">${esc(sourceText)}</small>` : '';
  const verb = seat === 0 && myTurn() && mainMode()
    ? discardVerb((S.table.actions || []).filter(a => (a.source_ref || '').startsWith('discard:'))) : '';
  const inkDrops = side.ink_drops || 0;
  // A rule can make a deck's top card public (Roz - Always Watching): draw it face up on the pile.
  const deckTop = side.deck_top || null, dt = deckTop ? info(deckTop) : null;
  // Only the live table shows what was revealed this turn; replays and earlier positions don't.
  const revealed = opts.live ? revealedThisTurn(seat) : [];
  el.innerHTML = `
    <div class="lore" title="Lore: first to 20 wins"><div class="gem"><span>${lore}</span></div>
      <div><div class="race"><i style="width:${Math.min(100, lore / 20 * 100)}%"></i></div>
      <div class="race-note">${lore} of 20 · can quest for ${questPotential(side)}</div></div></div>
    <div class="who"><b>${who}</b>${sourceBadge}${(seat === 1 || watchActive()) && S.table?.opponent?.checkpoint_id ? `<span class="who-checkpoint">Checkpoint: ${esc(S.table.opponent.checkpoint_id)}</span>` : ''}<span>${side.hand} in hand · ${side.deck} in deck</span>${seat === 1 && S.table?.opponent?.memory_version ? `<span title="${esc(S.table.opponent.knowledge_note || 'Uses the training engine’s card-memory rules.')}">Training memory rules</span>` : seat === 1 && S.table?.opponent?.knowledge_note ? `<span title="${esc(S.table.opponent.knowledge_note)}">Web preview · earlier reveals may be forgotten</span>` : ''}</div>
    <div class="inkwell" title="Ink: ${side.ready_ink} ready of ${side.ink}. Inked cards are face down and nobody may look at them (rule 5.1.1.10)">${drops.join('')}<span class="ink-label">${side.ready_ink}/${side.ink} ink${inkDrops ? `<span class="ink-drops" title="Each ink drop may be removed to pay 1 ink"> · ${plural(inkDrops, 'ink drop')}</span>` : ''}</span></div>
    ${seat === 1 && !watchActive() ? `<div class="backs" title="${side.hand} cards in hand">${'<span class="back"></span>'.repeat(Math.min(side.hand, 10))}</div>` : ''}
    ${revealed.length ? `<div class="revealed" title="Revealed this turn">${revealed.map(c => `<span data-card="${esc(c)}">${cardImg(c) || `<i>${esc(displayName(c))}</i>`}</span>`).join('')}</div>` : ''}
    <div class="piles">
      <div class="pile deck" title="${deckTop ? 'Top card is face up' : 'Deck'}"><span class="stack${dt && dt.image ? ' top' : ''}"${deckTop ? ` data-card="${esc(deckTop)}"` : ''}${dt && dt.image ? ` style="background-image:url('${esc(dt.image)}')"` : ''}></span>${side.deck}</div>
      <div class="pile discard${verb ? ' playable' : ''}" data-zone="discard" data-seat="${seat}" role="button" tabindex="0" title="${verb ? `You can ${verb} a card from your discard. Click to choose` : 'Discard pile. Click to see every card'}"><span class="stack${top && top.image ? ' top' : ''}" ${top && top.image ? `style="background-image:url('${esc(top.image)}')"` : ''}></span>${side.discard}</div>
    </div>`;
}
function makePerm(b, seat) {
  const el = document.createElement('div');
  el.className = 'perm';
  el.dataset.uid = b.uid;
  el.dataset.seat = seat;
  el.dataset.card = b.card;
  const c = info(b.card);
  el.innerHTML = `<div class="pcard">${c.image ? `<img src="${esc(c.image)}" alt="${esc(c.label)}" draggable="false">` : `<div class="alt"><b>${esc(c.label)}</b></div>`}
    <div class="tile"><b>${esc(displayName(b.card))}</b><span></span></div></div><div class="stats"></div>`;
  return el;
}
function statChip(cls, v, printed) {
  const dir = printed == null ? '' : v > printed ? ' up' : v < printed ? ' down' : '';
  return `<span class="stat ${cls}${dir}">${v}</span>`;
}
function updatePerm(el, b) {
  const c = info(b.card);
  el.dataset.statuses = (b.statuses || []).join(' · ');
  // A name can become ambiguous later (a second version of the card shows up): refresh it every time.
  const nm = el.querySelector('.tile b');
  if (nm) nm.textContent = displayName(b.card);
  el.classList.toggle('exerted', !b.ready);
  el.classList.toggle('drying', b.type === 'Character' && !b.dry);
  el.classList.toggle('item', b.type === 'Item');
  el.classList.toggle('location', b.type === 'Location');
  const stats = el.querySelector('.stats');
  if (b.type === 'Character') {
    stats.innerHTML = statChip('s', b.strength, c.strength) + statChip('w', b.willpower, c.willpower) + statChip('l', b.lore, c.lore);
  } else if (b.type === 'Location') {
    stats.innerHTML = statChip('w', b.willpower, c.willpower) + statChip('l', b.lore, c.lore);
  } else stats.innerHTML = '';
  const sub = el.querySelector('.tile span');
  if (sub) sub.textContent = b.type === 'Character' ? `${b.strength} str · ${Math.max(0, b.willpower - b.damage)}/${b.willpower} will · ${b.lore} lore${(b.keywords || []).length ? ' · ' + b.keywords.join(', ') : ''}` : b.type;
  let dmg = el.querySelector('.dmg');
  if (b.damage > 0) {
    if (!dmg) { dmg = document.createElement('span'); dmg.className = 'dmg'; el.appendChild(dmg); }
    dmg.textContent = b.damage;
  } else if (dmg) dmg.remove();
  let at = el.querySelector('.at');
  if (b.location != null) {
    if (!at) { at = document.createElement('span'); at.className = 'at'; el.appendChild(at); }
    at.textContent = 'at ' + uidName(b.location);
  } else if (at) at.remove();
  // Cards under it (shifted bases, Boost, The Black Cauldron): a count here, the cards in its zoom.
  let under = el.querySelector('.under');
  if (b.under > 0) {
    if (!under) { under = document.createElement('span'); under.className = 'under'; el.appendChild(under); }
    under.textContent = `${b.under} under`;
  } else if (under) under.remove();
  // One entry per card, in order: the card when face up, '' when face down.
  if (Array.isArray(b.under_cards) && b.under_cards.length) el.dataset.under = b.under_cards.map(c => c || '').join(',');
  else delete el.dataset.under;
}
function renderBoard(seat, side, opts = {}) {
  const root = $('board-' + seat);
  const chars = root.querySelector('.lane-chars'), other = root.querySelector('.lane-other');
  const want = new Set(side.board.map(b => b.uid));
  const before = new Map();
  if (opts.animate) for (const el of root.querySelectorAll('.perm')) before.set(Number(el.dataset.uid), rect(el));
  const leaves = {};
  for (const ev of (opts.move && opts.move.events) || []) if (ev.event === 'leaves' && ev.uid != null) leaves[ev.uid] = ev.destination;
  for (const el of [...root.querySelectorAll('.perm')]) {
    const uid = Number(el.dataset.uid);
    if (!want.has(uid)) {
      if (opts.animate) exitGhost(el, seat, leaves[uid]);
      el.remove();
      PERMS.delete(uid);
    }
  }
  for (const b of side.board) {
    let el = PERMS.get(b.uid);
    if (el && el.dataset.card !== b.card) { el.remove(); PERMS.delete(b.uid); el = null; }
    if (!el) {
      el = makePerm(b, seat);
      PERMS.set(b.uid, el);
      if (opts.animate) { el.classList.add('enter'); setTimeout(() => el.classList.remove('enter'), T(500) + 60); }
    }
    updatePerm(el, b);
    (b.type === 'Character' ? chars : other).appendChild(el);
  }
  if (opts.animate) {
    for (const [uid, r0] of before) {
      const el = PERMS.get(uid);
      if (!el || !el.isConnected) continue;
      const r1 = rect(el);
      const dx = r0.left - r1.left, dy = r0.top - r1.top;
      if (Math.abs(dx) + Math.abs(dy) > 1) el.animate([{transform: `translate(${dx}px,${dy}px)`}, {transform: 'none'}], {duration: T(380), easing: 'cubic-bezier(.3,.7,.3,1)'});
    }
  }
}
function renderView(view, opts = {}) {
  if (watchActive()) renderWatchHands(view);
  renderHud(0, view.sides[0], opts);
  renderHud(1, view.sides[1], opts);
  renderBoard(0, view.sides[0], opts);
  renderBoard(1, view.sides[1], opts);
}

function myTurn() {
  const t = S.table;
  return !!t && !t.watch && t.actor === 0 && !t.opening && t.winner === null && !t.finished && !t.error && !S.animating && !S.busy && !S.viewing && !S.replaying;
}
function actionsFor(ref) { return (S.table && S.table.actions || []).filter(a => a.source_ref === ref); }
function mainMode() { return S.table && S.table.interaction && S.table.interaction.mode === 'main'; }
function resolutionMode() { return !!(S.table && S.table.interaction && S.table.interaction.mode === 'resolution'); }
/* Cards under one of your permanents that a permission lets you play (The Black Cauldron's RISE AND JOIN ME!).
   Their source_ref ("under:0") repeats across permanents, so match the parent's uid too. */
function underActs(uid) {
  return (S.table && S.table.actions || []).filter(a => (a.source_ref || '').startsWith('under:') && a.source_under === uid);
}
function underCard(uid, i) {
  const t = S.table;
  if (!t) return null;
  for (const side of (t.view && t.view.sides) || []) for (const b of side.board) {
    if (b.uid === uid && Array.isArray(b.under_cards) && b.under_cards[i]) return b.under_cards[i];
  }
  for (const p of (t.observation && t.observation.players) || []) for (const b of p.board || []) {
    if (b.uid === uid) { const u = (b.under || [])[i]; return u && u.faceup !== false && u.card ? u.card : null; }
  }
  return null;
}
/* Quest actions by character: Map uid -> [actions]. A character with an ink tax payable two ways has two. */
function questGroups() {
  const by = new Map();
  for (const a of (S.table && S.table.actions) || []) {
    if (a.kind !== 'quest') continue;
    if (!by.has(a.source)) by.set(a.source, []);
    by.get(a.source).push(a);
  }
  return by;
}

function renderWatchHands(view = S.table?.view) {
  const t = S.table;
  for (const seat of [0,1]) {
    const hand = view?.sides?.[seat]?.hand_cards || t?.observation?.players?.[seat]?.hand || [];
    const rows = hand.map(cid => `<button type="button" class="watch-card" data-card="${esc(cid)}" aria-label="${esc(info(cid).label)}" title="${esc(info(cid).label)}">${cardImg(cid) || `<span>${esc(info(cid).label)}</span>`}</button>`).join('');
    const label = `${nameOf(seat)} · ${hand.length} in hand`;
    if (seat === 0) $('hand').innerHTML = `<span class="watch-hand-label">${esc(label)}</span><div class="watch-hand">${rows || '<span class="muted">Empty hand</span>'}</div>`;
    else { $('watch-hand-top-label').textContent = label; $('watch-hand-1').innerHTML = rows || '<span class="muted">Empty hand</span>'; }
  }
}
function renderHand() {
  const t = S.table, el = $('hand');
  if (t?.watch) { renderWatchHands(); return; }
  const hand = (t && t.observation && t.observation.players[0].hand) || [];
  const live = myTurn() && mainMode();
  const side = t ? t.view.sides[0] : null;
  const n = hand.length;
  const md = multiDiscard();          // "discard 2 cards": the cards are ticked right here
  el.innerHTML = hand.map((cid, i) => {
    const c = info(cid);
    const acts = live ? actionsFor('hand:' + i) : [];
    const playable = acts.some(a => a.kind !== 'ink');
    const inkOnly = !playable && acts.some(a => a.kind === 'ink');
    // What it would cost now (cost reductions apply), against ready ink plus ink drops.
    const nativeCosts = acts.filter(a => Number.isFinite(a.cost_total)).map(a => a.cost_total);
    const cost = nativeCosts.length ? Math.min(...nativeCosts) : t && Array.isArray(t.hand_costs) && typeof t.hand_costs[i] === 'number' ? t.hand_costs[i] : c.cost;
    const short = side ? cost > side.ready_ink + (side.ink_drops || 0) : false;
    const why = live && !playable && side ? [t.native_engine ? 'not playable now' : short ? `needs ${cost} ink` : '', c.inkable === false ? 'uninkable' : ''].filter(Boolean).join(' · ') : '';
    const off = i - (n - 1) / 2;
    const style = S.mode === 'table' && !t.opening ? `transform:rotate(${off * 3.2}deg) translateY(${Math.abs(off) * Math.abs(off) * 2.2}px)` : '';
    const focused = S.focus && S.focus.hand === i && t && S.focus.rev === t.revision;
    const ticked = !!md && md.picks.includes(i);
    const cls = ['hcard', playable ? 'playable' : '', inkOnly ? 'inkonly' : '', (S.menu && S.menu.ref === 'hand:' + i) || focused || ticked ? 'selected' : '',
      t.opening && S.mulligan.has(i) ? 'replace' : '', handPicks(i).length || (md && !ticked && discardPickable(md, i)) ? 'choice' : ''].join(' ');
    return `<div class="${cls}" data-hand="${i}" data-card="${esc(cid)}" style="${style}" role="button" tabindex="0" aria-label="${esc(c.label)}">
      ${c.image ? `<img src="${esc(c.image)}" alt="" draggable="false">` : `<div class="alt" style="padding:8px">${esc(c.label)}</div>`}
      ${why ? `<span class="why">${esc(why)}</span>` : ''}</div>`;
  }).join('');
}

function renderControls() {
  const t = S.table;
  if (!t) return;
  const live = myTurn();
  const end = $('end-turn'), qa = $('quest-all'), skip = $('skip');
  skip.classList.toggle('hidden', !S.animating);
  const watching = !!t.watch;
  document.body.classList.toggle('watch-game', watching);
  if (watching) document.documentElement.style.setProperty('--watch-header-h', `${document.querySelector('.top').getBoundingClientRect().height}px`);
  $('watch-controls').classList.toggle('hidden', !watching);
  $('watch-hand-top').classList.toggle('hidden', !watching);
  end.classList.toggle('hidden', watching);
  document.body.classList.toggle('opening', !!t.opening && !watching);
  if (watching) {
    qa.classList.add('hidden');
    end.disabled = true;
    $('watch-pause').textContent = S.watchPaused ? 'Resume' : 'Pause';
    $('watch-pause').setAttribute('aria-pressed', String(S.watchPaused));
    $('watch-pause').disabled = !watchCanMove();
    $('watch-step').disabled = !S.watchPaused || S.busy || S.animating || S.viewing !== null || !watchCanMove();
    $('watch-stop').disabled = S.busy || S.animating;
    let text = t.error || (t.finished && t.winner === null ? t.terminal_reason || 'Match stopped.' : t.winner !== null ? `${nameOf(t.winner)} wins.` : S.viewing ? 'Inspecting an earlier position. Playback is paused.' : S.watchPaused ? 'Paused. Next move advances one decision; hover a card to read it.' : S.busy ? `${nameOf(t.actor ?? t.view?.active ?? 0)} is thinking…` : S.animating ? 'Following the last move…' : `${nameOf(t.actor ?? t.view?.active ?? 0)} to act.`);
    $('prompt').textContent = text;
    return;
  }
  if (t.opening) {
    end.disabled = S.busy;
    end.title = '';
    end.textContent = S.mulligan.size ? `Replace ${S.mulligan.size} and keep` : 'Keep hand';
    end.classList.remove('spent');
    qa.classList.add('hidden');
    $('prompt').textContent = 'Opening hand: tap cards to replace them, then keep.';
    return;
  }
  end.textContent = 'End turn';
  const acts = live ? t.actions : [];
  const hasEnd = acts.some(a => a.kind === 'end');
  end.disabled = !hasEnd;
  // Characters, not actions: a character that can pay a quest tax two ways still quests once.
  const questers = live && mainMode() ? questGroups().size : 0;
  qa.classList.toggle('hidden', questers < 2);
  qa.textContent = `Quest with all (${questers})`;
  const useful = acts.filter(a => !['end', 'ink'].includes(a.kind));
  const inkLeft = acts.some(a => a.kind === 'ink');
  end.classList.toggle('spent', hasEnd && !useful.length && !inkLeft);
  // The rules can hold the turn open (a Reckless character able to challenge, an Adventurous one able
  // to quest): say why End turn is off, and mark the characters that must act.
  const blocked = live && mainMode() && !hasEnd && t.end_blocked ? t.end_blocked : null;
  end.title = blocked ? blocked.text : '';
  const must = new Set(blocked && Array.isArray(blocked.uids) ? blocked.uids : []);
  for (const [uid, el] of PERMS) el.classList.toggle('must', must.has(uid));
  let p = '';
  if (t.finished && t.winner === null) p = t.terminal_reason || t.error || 'Game stopped without a winner.';
  else if (t.winner !== null) p = t.winner === 0 ? 'You won.' : `${nameOf(1)} won.`;
  else if (t.error) p = t.error;
  else if (S.viewing) p = 'Looking at an earlier position.';
  else if (S.animating) p = 'Replaying moves. Press Space or tap the table to skip.';
  else if (t.actor === 1) p = `${nameOf(1)}'s turn.`;
  else if (S.targeting) p = 'Choose a character to challenge. Press Esc to cancel.';
  else if (t.interaction && t.interaction.mode === 'resolution') p = 'Finish resolving the effect.';
  else if (blocked) p = blocked.text;
  else if (live) p = 'Your turn. Tap a glowing card to act; hover any card to read it.';
  $('prompt').textContent = p;
}

/* ---------- panel: card menus and effect choices ---------- */
function openPanel(html, anchor, dock = false) {
  const p = $('panel');
  p.innerHTML = `<button class="close" aria-label="Close" data-close>×</button>` + html;
  p.classList.remove('hidden');
  p.classList.toggle('anchored', !!anchor);
  p.classList.toggle('dock', !!dock);
  p.style.left = p.style.top = '';
  if (anchor) {
    const r = rect(anchor);
    const w = Math.min(320, Math.max(220, p.offsetWidth));
    const left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2));
    let top = r.top - p.offsetHeight - 12;
    if (top < 60) top = r.bottom + 12;
    p.style.left = left + 'px';
    p.style.top = Math.min(top, window.innerHeight - p.offsetHeight - 8) + 'px';
  }
}
function closeMenu() {
  S.menu = null;
  if (S.zoneView) { renderZone(); return; }
  if (!(S.table && S.table.interaction && S.table.interaction.mode === 'resolution' && myTurn())) $('panel').classList.add('hidden');
  for (const el of document.querySelectorAll('.perm.selected')) el.classList.remove('selected');
}
/* After a menu, the discard viewer or a dialog closes, bring back the choice you still have to make. */
function restoreChoice() {
  if (!S.zoneView && !S.menu && resolutionMode() && myTurn()) renderResolution();
}
function optionButton(a, text, extra = '') {
  const thumb = a.choice_card ? cardImg(a.choice_card) : '';
  const card = a.choice_card ? ` data-card="${esc(a.choice_card)}"` : '';      // hover to read the card
  return `<button class="opt" data-act="${a.id}"${card}${hlAttr(a)}>${thumb}<span>${esc(text)}${extra ? `<small>${esc(extra)}</small>` : ''}</span></button>`;
}
/* Rows of [action, title, sub-line]. Two rows that would read the same get "(option 1)", "(option 2)". */
function optionRows(rows) {
  const key = (t, sub) => t + '\u0000' + sub;
  const count = new Map();
  for (const [, t, sub] of rows) count.set(key(t, sub), (count.get(key(t, sub)) || 0) + 1);
  const seen = new Map();
  return rows.map(([a, t, sub]) => {
    const k = key(t, sub);
    if (count.get(k) < 2) return optionButton(a, t, sub);
    seen.set(k, (seen.get(k) || 0) + 1);
    return optionButton(a, `${t} (option ${seen.get(k)})`, sub);
  }).join('');
}
function describeAction(a, cid) {
  const label = shortText(a.label);
  const from = word => (label.includes(word) ? label.slice(label.indexOf(word) + 1) : '');   // "onto Mickey Mouse …"
  if (a.kind === 'ink') return ['Ink this card', 'Add it face down to your inkwell'];
  if (a.kind === 'quest') {
    const b = findView(a.source);
    return [`Quest for ${b ? b.lore : ''} lore`, ['Exerts this character', pays(a) || dropsText(a)].filter(Boolean).join(' · ')];
  }
  if (a.kind === 'play') return [a.exerted ? 'Play it exerted' : 'Play', costLine(a, cid)];
  if (a.kind === 'shift') return [from(' onto ') ? 'Shift ' + from(' onto ') : label, costLine(a, cid)];
  if (a.kind === 'sing') return [from(' with ') ? 'Sing ' + from(' with ') : label, 'Free'];
  if (a.kind === 'play_rule' || a.kind === 'shift_variant') return [label, costLine(a, cid)];
  return [label, pays(a) || dropsText(a)];
}
function findView(uid) {
  if (!S.table) return null;
  for (const side of S.table.view.sides) for (const b of side.board) if (b.uid === uid) return b;
  return null;
}
/* The card a move reference points at when its anchor isn't the card itself (a card in the discard). */
function refCard(ref) {
  const [kind, v] = ref.split(':');
  if (kind === 'discard' && S.table) return ((S.table.observation.players[0] || {}).discard || [])[Number(v)] || null;
  return null;
}
function openCardMenu(ref, anchor) {
  const acts = actionsFor(ref);
  // A permanent's menu also lists the cards under it that you may play (The Black Cauldron).
  const under = ref.startsWith('board:') ? underActs(Number(ref.slice(6))) : [];
  const cid = refCard(ref) || anchor.dataset.card;
  const c = info(cid);
  if (!acts.length && !under.length) { showZoom(anchor, true); return; }
  hideZoom();
  S.menu = {ref};
  const challenges = acts.filter(a => a.kind === 'challenge');
  // One row per result: actions the server marks as the same result (copies of a card) fold into one.
  const rows = distinctStrict(acts.filter(a => a.kind !== 'challenge')).map(a => [a, ...describeAction(a, cid)]);
  for (const a of distinctStrict(under)) {
    const card = a.choice_card || underCard(a.source_under, a.index);
    rows.push([{...a, choice_card: card}, shortText(a.label), costLine(a, card)]);
  }
  let html = `<h3>${esc(c.label)}</h3>`;
  html += `<div class="opts">${optionRows(rows)}`;
  const targets = new Set(challenges.map(a => a.target)).size;
  if (challenges.length) html += `<button class="opt" data-challenge="${esc(ref)}"><span>Challenge<small>${plural(targets, 'target')}: pick one on the board</small></span></button>`;
  html += `</div><p class="sub" style="margin-top:10px">${esc(c.source_text || '')}</p>`;
  openPanel(html, anchor);
  renderHand();
  for (const el of document.querySelectorAll('.perm.selected')) el.classList.remove('selected');
  if (anchor.classList.contains('perm')) anchor.classList.add('selected');
}
function startTargeting(ref) {
  const opts = actionsFor(ref).filter(a => a.kind === 'challenge');
  closeMenu();
  S.targeting = {ref, options: opts};
  const src = Number(ref.split(':')[1]);
  PERMS.get(src)?.classList.add('selected');
  const marked = new Set();      // one preview per target, even when it can be paid for two ways
  for (const a of opts) {
    const el = PERMS.get(a.target);
    if (!el || marked.has(a.target)) continue;
    marked.add(a.target);
    el.classList.add('target');
    const p = a.preview;
    if (p) {
      const tip = document.createElement('span');
      tip.className = 'preview';
      const who = uidName(src);
      const tgt = p.target_banished ? 'Banishes it' : `Deals ${p.target_damage}`;
      const self = p.attacker_banished ? `${who} is banished` : p.attacker_damage ? `${who} takes ${p.attacker_damage}` : 'No damage back';
      tip.innerHTML = `<b>${esc(tgt)}</b><span class="self"><br>${esc(self)}</span>`;
      el.title = `${tgt}. ${self}.`;
      tip.classList.toggle('good', p.target_banished && !p.attacker_banished);
      el.appendChild(tip);
    }
  }
  renderControls();
}
function clearTargeting() {
  S.targeting = null;
  for (const el of document.querySelectorAll('.perm.target')) { el.classList.remove('target', 'choice'); el.removeAttribute('title'); }
  for (const el of document.querySelectorAll('.preview')) el.remove();
  for (const el of document.querySelectorAll('.perm.selected')) el.classList.remove('selected');
}
/* ---------- effect choices ---------- */
const DISCARD_KINDS = new Set(['discard_choice', 'vm_discard_payment', 'vm_choice_discard', 'vm_reveal_hand_discard']);
const BY_LABEL = new Map(CATALOG.map(c => [c.label, c.id]));
/* The drill-down the player made inside the current choice, while the table is still at that revision. */
function focusNow() {
  if (S.focus && (!S.table || S.focus.rev !== S.table.revision)) S.focus = null;
  return S.focus || {};
}
const namesUid = (a, uid) => a.target === uid || a.to_target === uid || a.subject === uid;
/* An amount choice about a character: move N damage from one to another, remove N damage from one. */
const isAmount = a => a.amount != null && (a.target ?? a.subject) != null;
const amountUid = a => a.target ?? a.subject;
/* Which trigger an action resolves: the server's `trigger` ("Gurgi - Apple Lover's Happy Day"), or for an older
   server the bag entry it comes from. Choices that are not a waiting trigger share ''. */
function triggerOf(a) {
  if (typeof a.trigger === 'string') return a.trigger;
  if (a.kind === 'resolve') return 'resolve:' + a.index;
  return a.kind === 'resolve_action' ? 'pending' : '';
}
function triggerName(key, list) {
  const a = list.find(x => triggerOf(x) === key) || {};
  if (typeof a.trigger === 'string') return shortText(a.trigger);
  const decline = (S.table.actions || []).find(x => x.skip && triggerOf(x) === key);
  if (decline) return shortText(decline.label).replace(/^Decline /, '');
  return shortText(String(a.label || '').split(':')[0]);
}
/* Amounts are picked step by step only when a character offers more than one (Belle's ENHANCED HEALING);
   one amount per character is just a list of buttons ("Remove 2 damage from Daisy Duck"). */
function needsDrill(amounts) {
  const kept = distinctStrict(amounts);
  const per = new Map();
  for (const a of kept) { const k = amountUid(a) + '>' + (a.to_target ?? ''); per.set(k, (per.get(k) || 0) + 1); }
  return kept.length > 10 || [...per.values()].some(n => n > 1);
}
/* What the panel offers now:
   {kind: 'trigger', picks, rest}: amounts of several triggers wait together (Coconut Basket and Gurgi): pick one;
   {kind: 'amount', step: 'target'|'to'|'amount', uid, to, picks, amounts, direct, rest}: the character, the
     other character, then the amount, so Belle's ENHANCED HEALING isn't a wall of near-identical buttons;
   {kind: 'all'|'focus', acts}: 'focus' after a click on a character or hand card named by several.
   Every view carries `trigger` (the trigger picked first, or null) and `amountsOf` (the choices are amounts). */
function resolutionView() {
  const t = S.table, f = focusNow(), all = t.actions || [];
  let scope = all, trigger = null;
  // Amount choices while other triggers wait too: the trigger first (its character and amount after).
  const triggers = [...new Set(all.filter(isAmount).map(triggerOf))];
  if (triggers.length && new Set(all.map(triggerOf)).size > 1) {
    if (!triggers.includes(f.trigger)) return {kind: 'trigger', picks: triggers, rest: all.filter(a => !isAmount(a)), trigger: null};
    trigger = f.trigger;
    scope = all.filter(a => triggerOf(a) === trigger);
  }
  const amounts = scope.filter(isAmount);
  if (amounts.length && needsDrill(amounts)) {
    const rest = scope.filter(a => !isAmount(a));
    const targets = [...new Set(amounts.map(amountUid))];
    if (targets.length > 1 && !targets.includes(f.uid)) return {kind: 'amount', step: 'target', picks: targets, amounts, direct: [], rest, trigger};
    const uid = targets.length > 1 ? f.uid : targets[0];
    const mine = amounts.filter(a => amountUid(a) === uid);
    const tos = [...new Set(mine.map(a => a.to_target).filter(x => x != null))];
    if (tos.length > 1 && !tos.includes(f.to)) {
      return {kind: 'amount', step: 'to', uid, picks: tos, amounts: mine, direct: mine.filter(a => a.to_target == null), rest, trigger};
    }
    const to = tos.length > 1 ? f.to : tos[0];
    return {kind: 'amount', step: 'amount', uid, to, picks: [], amounts: mine.filter(a => a.to_target == null || a.to_target === to), direct: [], rest, trigger};
  }
  const amountsOf = amounts.length > 0;
  if (f.uid != null) { const acts = scope.filter(a => namesUid(a, f.uid)); if (acts.length) return {kind: 'focus', acts, trigger, amountsOf}; }
  if (f.hand != null) { const acts = scope.filter(a => handIdx(a) === f.hand); if (acts.length) return {kind: 'focus', acts, trigger, amountsOf}; }
  return {kind: 'all', acts: scope, trigger, amountsOf};
}
/* One level back inside a choice: the other character, then the character, then the trigger. */
function focusUp() {
  const f = focusNow();
  if (f.to != null) S.focus = {rev: f.rev, trigger: f.trigger, uid: f.uid};
  else if (f.uid != null || f.hand != null || (f.picks && f.picks.length)) S.focus = f.trigger != null ? {rev: f.rev, trigger: f.trigger} : null;
  else S.focus = null;
}
/* "Discard 2 cards" with a full hand is one action per pair (28 for 8 cards). Past a dozen, the player ticks
   the cards in their hand instead, and the one button for exactly those cards appears. */
function multiDiscard() {
  const t = S.table;
  if (!t || !(myTurn() && resolutionMode()) || t.interaction.auto_action != null) return null;
  const acts = (t.actions || []).filter(a => a.kind === 'discard_choice' && Array.isArray(a.indices) && a.indices.length > 1);
  if (acts.length <= 12) return null;
  const f = focusNow();
  const picks = Array.isArray(f.picks) ? f.picks : [];
  const need = Math.max(...acts.map(a => a.indices.length));
  const match = acts.find(a => a.indices.length === picks.length && a.indices.every(i => picks.includes(i))) || null;
  return {acts, picks, need, match};
}
function discardPickable(md, i) {
  if (md.picks.includes(i)) return true;
  const want = [...md.picks, i];
  return md.picks.length < md.need && md.acts.some(a => want.every(x => a.indices.includes(x)));
}
/* Button text of an action: the server's label (short names where unambiguous), or the card it names. */
function optText(a) {
  if (a.kind === 'vm_reveal_name') return a.name || a.label;      // a shortened name could be another card's
  return shortText(a.label);
}
/* Bruno Madrigal - Undetected Uncle can name any card, over a thousand names: search instead of a button per name.
   Accents don't matter: "hector" finds Héctor Rivera, "mama imelda" Mamá Imelda. */
const fold = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
function nameMatches(query) {
  const q = fold(query).trim();
  if (!q || !S.table) return [];
  const exact = [], prefix = [], inside = [];
  for (const a of S.table.actions || []) {
    if (a.kind !== 'vm_reveal_name' || typeof a.name !== 'string') continue;
    const n = fold(a.name);
    if (n === q) exact.push(a); else if (n.startsWith(q)) prefix.push(a); else if (n.includes(q)) inside.push(a);
  }
  return [...exact, ...prefix, ...inside];
}
function nameResults(query) { return nameMatches(query).slice(0, 12); }
function nameRows(query) {
  if (!String(query || '').trim()) return '';
  const all = nameMatches(query);
  if (!all.length) return '<p class="sub">No card has that name.</p>';
  const rows = all.slice(0, 12).map(a => optionButton({...a, choice_card: BY_LABEL.get(a.name) || null}, a.name)).join('');
  return rows + (all.length > 12 ? `<p class="sub">${all.length - 12} more. Keep typing to narrow it down.</p>` : '');
}
/* What an amount choice does to damage: 'move', 'remove', or '' (from the server's wording). */
function amountVerb(list) {
  const text = list.map(a => `${a.choice_text || ''} ${a.label || ''}`).join(' ');
  return /\bmove \d+ damage/i.test(text) ? 'move' : /\bremove \d+ damage/i.test(text) ? 'remove' : '';
}
/* An older server appended "(On Planner's card, “you” means Planner.)" to the step; it belongs under the card text. */
function splitNote(step) {
  const m = / ?\((On [^()]*card, “you” means [^()]*\.)\)$/.exec(step || '');
  return m ? [step.slice(0, m.index), m[1]] : [step || '', ''];
}
function renderResolution() {
  const t = S.table;
  for (const el of PERMS.values()) {
    if (el.classList.contains('choice')) el.classList.remove('target', 'choice');
    el.classList.remove('picked');
  }
  if (!(myTurn() && resolutionMode())) {
    if (!S.menu) $('panel').classList.add('hidden');
    return;
  }
  if (t.native_engine) { renderNativeResolution(); return; }
  if (t.interaction.auto_action !== null && t.interaction.auto_action !== undefined) {
    const rev = t.revision, id = t.interaction.auto_action;
    clearTimeout(S.autoTimer);
    S.autoTimer = setTimeout(() => { if (S.table && S.table.revision === rev && myTurn()) act(id); }, T(350) + 60);
    return;
  }
  const ctx = t.context || null;
  const v = resolutionView();
  const f = focusNow();
  const md = multiDiscard();
  // Light up the characters the offered choices name (target, other character, the one it is about);
  // characters already picked for this effect get their own ring. At the amount step the character(s) the
  // amounts are about are already chosen: they get the picked ring, not the "click me" glow.
  const glow = new Set();
  if (v.kind === 'amount') { if (v.step !== 'amount') v.picks.forEach(u => glow.add(u)); }
  else if (v.kind !== 'trigger') for (const a of v.acts) for (const u of [a.target, a.to_target, a.subject]) if (u != null) glow.add(u);
  for (const u of glow) PERMS.get(u)?.classList.add('target', 'choice');
  const picked = new Set(ctx && Array.isArray(ctx.chosen) ? ctx.chosen : []);
  if (v.kind === 'amount') { if (v.uid != null && v.step !== 'target') picked.add(v.uid); if (v.to != null) picked.add(v.to); }
  for (const u of picked) PERMS.get(u)?.classList.add('picked');
  // The character a click narrowed the choices to keeps a ring while the panel shows only its options.
  for (const [u, el] of PERMS) el.classList.toggle('selected', v.kind === 'focus' && f.uid === u);
  if (S.zoneView) return;      // the discard viewer stays open; closing it brings the choice back
  // Whose effect this is and what this step does (from the server); older servers send only a prompt.
  let head = '', sub = '', note = '', step = '';
  if (ctx) {
    if (ctx.card) {
      const whose = ctx.owner === 1 ? `${nameOf(1)}'s` : 'Your';
      head = `<div class="ctx" data-card="${esc(ctx.card)}">${cardImg(ctx.card)}<div><b>${esc(whose)} ${esc(displayName(ctx.card))}</b>${ctx.ability ? `<span>${esc(ctx.ability)}</span>` : ''}</div></div>`;
    }
    sub = shortText(ctx.text || '');
    [step, note] = splitNote(ctx.step);
    if (ctx.note) note = ctx.note;
    // The note explains the quoted card text ("you" is the bot there); without that text it has nothing to explain.
    if (!sub) note = '';
    if (!head && !sub && !step) sub = 'Finish resolving this effect.';
  } else {
    let prompt = shortText(t.prompt || '').replace('Make a choice to finish resolving this effect.', '')
      .replace('Resolve the next card or triggered ability.', '').trim();
    const last = [...S.history].reverse().find(m => m.ability && (m.ability.text || m.ability.name));
    if (!prompt && last) prompt = `${displayName(last.ability.card)}: ${last.ability.text}`;
    sub = prompt || 'Finish resolving this effect.';
  }
  // Options that are cards become card tiles (hover to read). Copies of one card fold into one tile;
  // when one card offers different results (top or bottom, enter exerted, which base to shift onto,
  // how to pay) each result gets its own row, so every legal choice can be picked.
  const tiles = [], other = [], byCard = new Map();
  if (v.kind !== 'amount' && v.kind !== 'trigger') {
    for (const a of v.acts) {
      if (md && md.acts.includes(a)) continue;          // picked in the hand, below
      const c = choiceCard(a);
      if (!c) { other.push(a); continue; }
      if (!byCard.has(c)) { const o = {cid: c, acts: []}; byCard.set(c, o); tiles.push(o); }
      byCard.get(c).acts.push(a);
    }
  }
  for (const o of tiles) o.variants = distinct(o.acts);
  const tileHtml = tiles.filter(o => o.variants.length === 1).map(o => {
    const a = o.variants[0];
    return `<button class="ctile" data-act="${a.id}" data-card="${esc(o.cid)}"${hlAttr(a)}>${cardImg(o.cid)}
    <span>${esc(displayName(o.cid))}${o.acts.length > 1 ? ` ×${o.acts.length}` : ''}</span>${a.choice_text ? ` <span class="act">${esc(a.choice_text)}</span>` : ''}</button>`;
  }).join('');
  const variantRows = tiles.filter(o => o.variants.length > 1)
    .flatMap(o => o.variants.map(a => [{...a, choice_card: o.cid}, `${displayName(o.cid)}: ${a.choice_text || shortText(a.label)}`, '']));
  // Everything else is a button. The card-name search replaces Bruno's thousands of names.
  const names = other.filter(a => a.kind === 'vm_reveal_name');
  const search = names.length > 20;
  const listed = search ? other.filter(a => a.kind !== 'vm_reveal_name') : other;
  const back = label => `<div class="opts"><button class="opt" data-pick-reset><span>${label}</span></button></div>`;
  const restRows = list => list.length ? `<div class="opts">${optionRows(distinctStrict(list).map(a => [a, optText(a), '']))}</div>` : '';
  const trigLine = v.trigger != null ? `<p class="sub">${esc(triggerName(v.trigger, t.actions || []))}</p>` : '';
  let body = '';
  if (tileHtml) body += `<div class="ctiles">${tileHtml}</div>`;
  if (variantRows.length) body += `<div class="opts">${optionRows(variantRows)}</div>`;
  if (v.kind === 'trigger') {
    // Several triggers each remove (or move) damage: which one first? Then its character and amount.
    const all = t.actions || [];
    const button = key => {
      const a = all.find(x => isAmount(x) && triggerOf(x) === key) || {};
      const entry = a.kind === 'resolve' ? ((t.observation && t.observation.bag) || [])[a.index] || {} : {};
      const hl = typeof entry.source === 'number' ? ` data-hl="${entry.source}"` : '';
      const card = typeof entry.card === 'string' ? entry.card : null;
      return `<button class="opt" data-pick-trigger="${esc(key)}"${hl}${card ? ` data-card="${esc(card)}"` : ''}>${card ? cardImg(card) : ''}<span>${esc(triggerName(key, all))}</span></button>`;
    };
    body += `<div class="opts">${v.picks.map(button).join('')}</div>` + restRows(v.rest);
  } else if (v.kind === 'amount') {
    const pick = (attr, uid, arrow) => `<button class="opt" ${attr}="${uid}" data-hl="${uid}">${cardImg((findView(uid) || {}).card)}<span>${arrow ? '→ ' : ''}${esc(permName(uid))}</span></button>`;
    const amountRows = list => optionRows(distinctStrict(list).map(a => [a, a.choice_text || shortText(a.label), '']));
    body += trigLine;
    if (v.step === 'target') body += `<div class="opts">${v.picks.map(u => pick('data-pick-target', u, false)).join('')}</div>`;
    else {
      const which = v.step === 'to' ? `${permName(v.uid)} →` : permName(v.uid) + (v.to != null ? ` → ${permName(v.to)}` : '');
      body += `<p class="sub">${esc(which)}</p>`;
      // A character to move it to with one amount only (Violet Parr's DEFLECT moves exactly 1) is the move itself.
      const toRow = u => {
        const only = distinctStrict(v.amounts.filter(a => a.to_target === u));
        return only.length === 1 ? optionButton(only[0], `→ ${permName(u)}: ${only[0].choice_text || shortText(only[0].label)}`) : pick('data-pick-to', u, true);
      };
      if (v.step === 'to') body += `<div class="opts">${v.picks.map(toRow).join('')}${amountRows(v.direct)}</div>`;
      else body += `<div class="opts">${amountRows(v.amounts)}</div>`;
    }
    if (f.uid != null || f.to != null || v.trigger != null) body += back('Back');
    body += restRows(v.rest);
  } else if (md) {
    // Tick the cards in your hand; the button for exactly those cards appears.
    const hand = (t.observation.players[0] || {}).hand || [];
    body += `<p class="sub">Click cards in your hand to choose them: ${md.picks.length} of ${md.need} chosen.</p>`;
    if (md.picks.length) body += `<div class="ctiles">${md.picks.map(i => zoneTile(hand[i])).join('')}</div>`;
    if (md.match) body += `<div class="opts">${optionButton(md.match, shortText(md.match.label))}</div>`;
    if (md.picks.length) body += back('Clear');
    body += restRows(listed);
  } else {
    body += trigLine + restRows(listed);
  }
  if (search) {
    const q = S.nameQuery && S.nameQuery.rev === t.revision ? S.nameQuery.q : '';
    body += `<input type="search" id="name-search" data-name-search placeholder="Type a card name" autocomplete="off" value="${esc(q)}">
      <div class="opts" id="name-results">${nameRows(q)}</div>`;
  }
  if (v.kind === 'focus') body += back('Show all choices');
  else if (v.kind === 'all' && v.trigger != null) body += back('Back');
  // Cards this player is looking at (deck top, a revealed hand) that aren't themselves choices:
  // "look at the top card of your deck, then put it on the top or the bottom" needs to show it.
  const sel = (t.observation && t.observation.selection) || {};
  const choices = new Set((t.actions || []).map(choiceCard).filter(Boolean));
  const looking = (Array.isArray(sel.visible_cards) ? sel.visible_cards : []).filter(c => c && !choices.has(c));
  // Name the zone: a hand or an inkwell has no top, and a deck search shows the whole deck.
  const owner = sel.zone_owner ?? sel.owner;
  const where = sel.kind === 'playrule_top' ? 'Your revealed top card'
    : sel.zone === 'hand' ? (owner === 1 ? `${nameOf(1)}'s hand` : 'Your hand')
    : sel.zone === 'inkwell' ? 'Your inkwell'
    : String(sel.kind || '').startsWith('reveal_search') ? (tiles.length ? 'The rest of your deck' : 'Your deck')
    : looking.length > 1 ? 'The cards you are looking at (top first)' : 'The card you are looking at';
  const lookTiles = `<div class="ctiles">${looking.map(c => zoneTile(c)).join('')}</div>`;
  const lookHtml = !looking.length ? '' : looking.length > 8
    ? `<details><summary class="sub">${esc(where)} (${looking.length} cards)</summary>${lookTiles}</details>`
    : `<p class="sub">${esc(where)}:</p>${lookTiles}`;
  const discard = (t.actions || []).some(a => DISCARD_KINDS.has(a.kind));
  let title = step || (discard ? 'Choose a card to discard' : tiles.length ? 'Choose a card' : 'Choose');
  if (v.kind === 'trigger') title = step || 'Choose which triggered ability to resolve first.';
  else if (v.kind === 'amount') {
    // A heading per step: from which character, to which, then how much.
    const verb = amountVerb(v.amounts.length ? v.amounts : v.direct);
    if (v.step === 'target' && verb) title = `Choose the character to ${verb} damage from.`;
    else if (v.step === 'to') title = 'Choose the character to move the damage to.';
    // The server's own amount step names the character and the most you can remove; keep that one.
    else if (v.step === 'amount' && verb && !/^Choose how much/.test(step)) title = `Choose how much damage to ${verb}.`;
  } else if (v.amountsOf && (!step || /^Choose a target\.?$/.test(step) || v.trigger != null)) {
    // One amount per character: each button says it all ("Remove 2 damage from Daisy Duck").
    const verb = amountVerb(v.acts.filter(isAmount));
    if (verb) title = verb === 'move' ? 'Choose the damage to move: from which character, to which.' : 'Choose the character to remove damage from.';
  }
  const fromHand = (t.actions || []).some(a => handIdx(a) != null);
  const hint = fromHand ? 'Hover a card to read it, or click it right in your hand.' : tiles.length ? 'Hover a card to read it.' : '';
  // Choices first when there are card choices; cards you are only looking at go below them.
  openPanel(`${head}<h3>${esc(shortText(title))}</h3>${sub ? `<p class="sub">${esc(sub)}</p>` : ''}${note ? `<p class="sub note">${esc(note)}</p>` : ''}
    ${tiles.length ? '' : lookHtml}
    ${body}
    ${tiles.length ? lookHtml : ''}
    ${hint ? `<p class="sub">${hint}</p>` : ''}`,
    null, true);
  if (search && !(S.nameQuery && S.nameQuery.rev === t.revision)) setTimeout(() => { const box = $('name-search'); if (box) box.focus(); }, 30);
}
/* A click on a character during a choice: act when it names one result, narrow the panel when it names several. */
function pickPerm(uid) {
  const t = S.table, v = resolutionView();
  if (v.kind === 'trigger') return false;
  if (v.kind === 'amount' && v.step !== 'amount' && v.picks.includes(uid)) {
    const c = distinctStrict(v.step === 'target' ? v.amounts.filter(a => amountUid(a) === uid) : v.amounts.filter(a => a.to_target === uid));
    if (c.length === 1) { act(c[0].id); return true; }
    S.zoneView = null;
    S.focus = v.step === 'target' ? {rev: t.revision, trigger: v.trigger, uid} : {rev: t.revision, trigger: v.trigger, uid: v.uid, to: uid};
    renderResolution();
    return true;
  }
  const c = distinctStrict((v.kind === 'amount' ? v.rest : v.acts).filter(a => namesUid(a, uid)));
  if (c.length === 1) { act(c[0].id); return true; }
  if (c.length < 2 || v.kind === 'amount') return false;
  S.zoneView = null;
  S.focus = {rev: t.revision, trigger: v.trigger, uid};
  renderResolution();
  return true;
}
function choiceCard(a) {
  if (a.choice_card) return a.choice_card;
  if (a.kind === 'discard_choice' && Array.isArray(a.indices) && a.indices.length === 1) {
    const hand = (S.table.observation.players[0].hand) || [];
    return hand[a.indices[0]] || null;
  }
  return null;
}
/* The hand card an action picks: the server's hand_index (a discard payment, a card to put on the bottom);
   older servers mark only a one-card discard. */
function handIdx(a) {
  if (typeof a.hand_index === 'number') return a.hand_index;
  if (a.kind === 'discard_choice' && Array.isArray(a.indices) && a.indices.length === 1) return a.indices[0];
  return null;
}
function handPicks(i) {
  const t = S.table;
  if (!(myTurn() && resolutionMode()) || t.interaction.auto_action != null) return [];
  return (t.actions || []).filter(a => handIdx(a) === i);
}
function handChoice(i) { return handPicks(i)[0] || null; }

/* ---------- discard viewer (face up, so either player may look: rule 5.1.1.9) ---------- */
function zoneTile(cid, note = '') {
  if (!cid) return `<div class="ctile back"><span class="cback"></span><span>Face down${note ? '<br>' + esc(note) : ''}</span></div>`;
  return `<div class="ctile" data-card="${esc(cid)}">${cardImg(cid)}<span>${esc(displayName(cid))}${note ? '<br><small>' + esc(note) + '</small>' : ''}</span></div>`;
}
function renderZone() {
  const z = S.zoneView;
  if (!z || !S.table) return;
  const who = z.seat === 0 ? 'Your' : `${nameOf(1)}'s`;
  let html;
  if (z.zone === 'discard') {
    const raw = (S.table.observation.players[z.seat] || {}).discard || [];
    const live = z.seat === 0 && myTurn() && mainMode();
    // Newest first; each card keeps its index in the pile, which its moves refer to ("discard:3").
    const cards = raw.map((c, i) => ({c, i})).reverse();
    const playable = cards.filter(({i}) => live && actionsFor('discard:' + i).length);
    // Moana - Curious Explorer inks from the discard: say ink, not play, when that is what the card does.
    const verb = discardVerb(playable.flatMap(({i}) => actionsFor('discard:' + i)));
    const tile = ({c, i}) => live && actionsFor('discard:' + i).length
      ? `<button class="ctile playable" data-discard="${i}" data-card="${esc(c)}">${cardImg(c)}<span>${esc(displayName(c))}<br><small>Click to ${discardVerb(actionsFor('discard:' + i))}</small></span></button>`
      : zoneTile(c);
    html = `<h3>${who} discard pile (${raw.length})</h3><p class="sub">Face up, so either player can look at it any time. Newest first; hover a card to read it.${verb ? ` Glowing cards can be ${DISCARD_PAST[verb]} from here.` : ''}</p>
      ${raw.length ? `<div class="ctiles">${cards.map(tile).join('')}</div>` : '<p class="sub">Empty.</p>'}`;
  } else return;
  openPanel(html, null, true);
}

/* ---------- Native rules choices ---------- */
function nativeOptionRows() {
  const t = S.table, q = nativeSearch.text.trim().toLocaleLowerCase();
  const all = t.actions || [], matches = q ? all.filter(a => String(a.label || '').toLocaleLowerCase().includes(q)) : all;
  const visible = matches.slice(0, 100);
  return `<p class="muted native-result-count">${matches.length} legal option${matches.length === 1 ? '' : 's'}${matches.length > visible.length ? ' · Showing the first 100; search to narrow the list.' : ''}</p><div class="native-options">${visible.map(a => `<button class="opt native-option" data-act="${a.id}"${a.choice_card ? ` data-card="${esc(a.choice_card)}"` : ''}${hlAttr(a)}>${a.choice_card ? cardImg(a.choice_card) : ''}<span>${esc(a.label)}</span></button>`).join('')}</div>`;
}
function renderNativeResolution() {
  const t = S.table;
  if (nativeSearch.revision !== t.revision) nativeSearch = {revision: t.revision, text: ''};
  for (const a of t.actions || []) if (a.target != null) PERMS.get(a.target)?.classList.add('target', 'choice');
  const ctx = t.context || {}, source = ctx.card;
  const header = source ? `<div class="ctx" data-card="${esc(source)}">${cardImg(source)}<div><b>${esc(info(source).label)}</b><span>${esc(t.interaction.title || t.prompt || 'Choose an option')}</span></div></div>` : `<h3>${esc(t.interaction.title || t.prompt || 'Choose an option')}</h3>`;
  const seen = [];
  (t.observation?.players || []).forEach((p, owner) => {
    for (const [field, title] of [['shown_deck', 'Deck cards you are looking at, top first'], ['shown_hand', 'Hand you are looking at'], ['shown_ink', 'Inkwell you are looking at']]) {
      const cards = p[field];
      if (!Array.isArray(cards) || !cards.length) continue;
      seen.push(`<section class="native-shown"><h4>${esc(owner === 0 ? 'Your' : nameOf(1) + '’s')} · ${esc(title)}</h4><div>${cards.map((cid, i) => `<span data-card="${esc(cid)}" title="${esc(info(cid).label)}">${cardImg(cid)}<small>${field === 'shown_deck' ? i + 1 + ' · ' : ''}${esc(displayName(cid))}</small></span>`).join('')}</div></section>`);
    }
  });
  const search = (t.actions || []).length > 20 ? `<label class="native-search">Find an option<input type="search" data-native-search placeholder="Type a card name or choice" value="${esc(nativeSearch.text)}" autocomplete="off"></label>` : '';
  openPanel(`${header}${source ? `<details class="native-source"><summary>Read the card text</summary><p>${esc(info(source).source_text || '')}</p></details>` : ''}${seen.join('')}${search}<div id="native-choice-results">${nativeOptionRows()}</div>`, null, true);
}
function showSeenCards() {
  const groups = new Map();
  for (const row of S.table?.observed_knowledge || []) {
    const owner = row.owner === 0 ? 'Your' : nameOf(1) + '’s';
    const places = [[1,'deck'], [2,'hand'], [4,'inkwell']].filter(([bit]) => row.zones & bit).map(([,name]) => name);
    const place = row.zone === 'deck' ? `deck · ${row.from_top === 0 ? 'top card' : 'card ' + (row.from_top + 1) + ' from top'}` : row.zone === 'floating' ? `remembered among ${places.join(' / ')}` : row.zone === 'ink' ? 'inkwell · remembered copies' : 'hand · remembered copies';
    const key = `${owner} ${place}`;
    if (!groups.has(key)) groups.set(key, new Map());
    const cards = groups.get(key); cards.set(row.card, (cards.get(row.card) || 0) + 1);
  }
  showDeckLists('Cards you have seen', [...groups].map(([label, counts]) => ({label, cards: [...counts].map(([id,count]) => ({id,count}))})), 'Only information recorded for your player is shown. Uncertain locations stay uncertain. This uses the same memory rules as the bot’s training.');
}
document.addEventListener('input', e => {
  if (!e.target.matches('[data-native-search]') || !S.table?.native_engine) return;
  nativeSearch.text = e.target.value;
  if ($('native-choice-results')) $('native-choice-results').innerHTML = nativeOptionRows();
});

/* ---------- live render ---------- */
function renderLive() {
  const t = S.table;
  if (!t) return;
  if (t.watch && S.setupOpen) { renderWatchSetup(); return; }
  $('setup').classList.add('hidden');
  $('game').classList.remove('hidden');
  $('deck-lists-btn').classList.toggle('hidden', !Array.isArray(t.public_open_decklists) || !t.public_open_decklists.length);
  $('seen-cards-btn').classList.toggle('hidden', !!t.watch || !t.native_engine || !(t.observed_knowledge || []).length);
  $('save-your-deck').classList.toggle('hidden', !!t.watch);
  if (S.viewing) return;
  clearTargeting();
  setHighlight('');
  renderView(t.view, {animate: false, live: true});
  if (!S.animating) {
    if (t.finished && t.winner === null) caption(`<b>Game stopped</b> · ${esc(t.terminal_reason || t.error || 'No winner was recorded.')}`);
    else if (t.winner !== null) caption(`<b>${t.winner === 0 && !t.watch ? 'You win' : esc(nameOf(t.winner)) + ' wins'}</b>`);
    else if (t.actor === 0 && !t.opening && !S.current) {
      const last = S.history[S.history.length - 1];
      if (last) captionMove(last); else caption('');
    }
  }
  renderHand();
  renderControls();
  renderRail();
  if (S.menu && myTurn()) {
    const [kind, v] = S.menu.ref.split(':');
    const anchor = kind === 'hand' ? document.querySelector(`.hcard[data-hand="${v}"]`)
      : kind === 'discard' ? document.querySelector('.pile.discard[data-seat="0"]') : PERMS.get(Number(v));
    const open = actionsFor(S.menu.ref).length || (kind === 'board' && underActs(Number(v)).length);
    if (anchor && open) openCardMenu(S.menu.ref, anchor); else closeMenu();
  } else if (!myTurn()) closeMenu();
  renderResolution();
  if (S.zoneView && !(t.interaction && t.interaction.mode === 'resolution' && myTurn())) renderZone();
  if (myTurn() && mainMode()) {
    for (const b of t.view.sides[0].board) PERMS.get(b.uid)?.classList.toggle('actable', actionsFor('board:' + b.uid).length + underActs(b.uid).length > 0);
  } else for (const el of document.querySelectorAll('.perm.actable')) el.classList.remove('actable');
  if ((t.finished || t.winner !== null) && !S.reviewShown && !S.queue.length && !S.animating) showReview();
}

/* ---------- lab rail ---------- */
const ICON = {play: '▶', shift: '⇪', ink: '◆', quest: '◇', challenge: '⚔', sing: '♪', begin_singing: '♪', end: '⏎', move: '➜', activate: '✧', resolve: '✧', resolve_action: '✧'};
function renderRail() {
  const ol = $('moves');
  if (!ol || (S.mode !== 'lab' && !watchActive())) return;
  let html = '', turn = null;
  for (const m of S.history) {
    if (m.turn !== turn) {
      turn = m.turn;
      const who = m.kind === 'end' ? m.seat : (m.after.active === m.seat ? m.seat : m.seat);
      html += `<li class="turn">Turn ${m.turn} · ${esc(nameOf(who))}</li>`;
    }
    const text = m.kind === 'ink' ? (m.seat === 0 ? 'Ink ' : 'Inks ') + inkName(m, false) : m.kind === 'end' ? 'Ends the turn' : shortText(m.text);
    html += `<li class="mv ${m.seat ? 'bot' : 'you'}${S.current === m.n || S.viewing === m.n ? ' now' : ''}" data-n="${m.n}">
      <span class="ic">${ICON[m.kind] || '•'}</span><span class="txt">${esc(text)}${m.summary ? `<small>${esc(m.summary)}</small>` : ''}</span>
      <span class="tools"><button data-view="${m.n}" title="Show the board after this move">View</button>${m.seat && !S.table?.native_engine ? `<button data-flag="${m.n}" class="${S.flagged.has(m.n) ? 'flagged' : ''}" title="Save this position for the bot's test suite">${S.flagged.has(m.n) ? 'Flagged' : 'Flag'}</button>` : ''}</span></li>`;
  }
  ol.innerHTML = html || '<li class="muted" style="padding:10px">Moves appear here as the game is played.</li>';
  if (!S.viewing) ol.scrollTop = ol.scrollHeight;
}
function markRail(n) {
  if (S.mode !== 'lab' && !watchActive()) return;
  if (!document.querySelector(`.mv[data-n="${n}"]`)) renderRail();
  for (const el of document.querySelectorAll('.mv.now')) el.classList.remove('now');
  const el = document.querySelector(`.mv[data-n="${n}"]`);
  if (el) { el.classList.add('now'); el.scrollIntoView({block: 'nearest'}); }
}
/* Rings that belong to the live position (a choice's picks and targets, Reckless characters, playable glow):
   an earlier board reuses the same permanents, so it drops them; renderLive puts them back. */
function clearMarks() {
  for (const el of PERMS.values()) el.classList.remove('picked', 'hl', 'target', 'choice', 'selected', 'must', 'actable');
}
function showPast(n) {
  const m = S.history.find(x => x.n === n);
  if (!m) return;
  if (watchActive()) pauseWatch();
  S.viewing = n;
  closeMenu();
  clearTargeting();
  document.body.classList.add('viewing-past');
  renderView(m.after, {animate: false});
  clearMarks();
  captionMove(m);
  const bar = $('viewing');
  bar.innerHTML = `Board after move ${m.n} (turn ${m.turn}) <button type="button" data-live>Back to live</button>`;
  bar.classList.remove('hidden');
  renderRail();
  renderControls();
}
function backToLive() {
  S.viewing = null;
  document.body.classList.remove('viewing-past');
  $('viewing').classList.add('hidden');
  renderLive();
  maybeAdvance();
}
async function replayBotTurn() {
  if (S.animating || S.busy || S.replaying) return;
  const last = [...S.history].reverse().find(m => m.seat === 1);
  if (!last) { toast('The bot has not moved yet.'); return; }
  const turnMoves = S.history.filter(m => m.turn === last.turn);
  const firstIdx = S.history.indexOf(turnMoves[0]);
  const before = firstIdx > 0 ? S.history[firstIdx - 1].after : null;
  if (!before) { toast('Nothing to replay yet.'); return; }
  if (S.viewing) backToLive();
  S.replaying = true;
  S.animating = true;
  closeMenu();
  renderControls();
  try {
    renderView(before, {animate: false});
    clearMarks();
    await sleep(T(300));
    for (const m of turnMoves) await animateMove(m, true);
  } finally {
    S.replaying = false;
    S.animating = false;
    S.skip = false;
    S.current = null;
    renderLive();
    maybeAdvance();
  }
}
function flagMove(n) {
  const m = S.history.find(x => x.n === n);
  if (!m) return;
  openPanel(`<h3>Flag this move</h3><p class="sub">${esc(nameOf(m.seat))}: ${esc(shortText(m.text))}${m.summary ? ' (' + esc(m.summary) + ')' : ''}</p>
    <textarea id="flag-note" rows="3" placeholder="What should it have done? (optional)"></textarea>
    <div style="display:flex;gap:8px;margin-top:10px"><button class="primary" data-save-flag="${n}">Save flag</button><button class="ghost" data-close>Cancel</button></div>
    <p class="sub" style="margin-top:10px">Saves the whole game up to this move, so the position can be replayed in the bot's tests.</p>`);
  setTimeout(() => $('flag-note') && $('flag-note').focus(), 30);
}
async function saveFlag(n) {
  const note = ($('flag-note') && $('flag-note').value) || '';
  try {
    const r = await api('/api/flag', {id: S.gameId, n, note});
    S.flagged.add(n);
    $('panel').classList.add('hidden');
    restoreChoice();
    renderRail();
    toast(`Flagged. ${r.count} position${r.count === 1 ? '' : 's'} saved for the bot's tests.`);
  } catch (e) { toast(e.message); }
}

/* ---------- review ---------- */
function loreChart() {
  const pts = [[0, 0, 0], ...S.history.map((m, i) => [i + 1, m.after.sides[0].lore, m.after.sides[1].lore])];
  const W = 680, H = 200, P = 26, n = Math.max(1, pts.length - 1);
  const x = i => P + (W - 2 * P) * i / n, y = v => H - P - (H - 2 * P) * Math.min(v, 20) / 20;
  const line = k => pts.map(p => `${x(p[0]).toFixed(1)},${y(p[k]).toFixed(1)}`).join(' ');
  let ticks = '';
  let lastTurn = null;
  S.history.forEach((m, i) => { if (m.turn !== lastTurn) { lastTurn = m.turn; ticks += `<line x1="${x(i)}" x2="${x(i)}" y1="${P}" y2="${H - P}" stroke="#ffffff12"/>`; } });
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Lore over the game">
    ${ticks}<line x1="${P}" x2="${W - P}" y1="${y(20)}" y2="${y(20)}" stroke="#e8c46a55" stroke-dasharray="4 4"/>
    <text x="${W - P}" y="${y(20) - 6}" fill="#a3b0cc" font-size="11" text-anchor="end">20 lore</text>
    <polyline fill="none" stroke="#5aa9ff" stroke-width="2.5" points="${line(1)}"/>
    <polyline fill="none" stroke="#e8c46a" stroke-width="2.5" points="${line(2)}"/></svg>
    <div class="legend"><span><i style="background:#5aa9ff"></i>${esc(watchActive() ? nameOf(0) : 'You')}</span><span><i style="background:#e8c46a"></i>${esc(nameOf(1))}</span></div>`;
}
function showReview() {
  const t = S.table;
  S.reviewShown = true;
  if (t.winner === null) {
    $('review').innerHTML = `<div class="box"><h2 id="review-title">Game stopped</h2><p>${esc(t.terminal_reason || t.error || 'This game ended without a winner.')}</p><p class="muted">No win or loss was recorded.</p>${loreChart()}<div class="actions"><button data-lab-review>Review moves</button><button class="primary" data-newgame>New game</button><button class="ghost" data-close-review>Close</button></div></div>`;
    $('review').classList.remove('hidden');
    return;
  }
  if (t.watch) {
    $('review').innerHTML = `<div class="box"><h2 id="review-title">${esc(nameOf(t.winner))} wins</h2><div class="stats-row"><span>${t.view.turn} turns</span><span>Lore ${t.view.sides[0].lore} to ${t.view.sides[1].lore}</span><span>Air G8 self-play exhibition</span></div>${loreChart()}<p class="muted">Both sides used the same frozen checkpoint and their own legal information. This match does not train the bot or change your play record.</p><div class="actions"><button type="button" class="primary" data-rematch>Watch again, swap first player</button><button type="button" data-lab-review>Review all moves</button><button type="button" data-newgame>Choose decks</button><button type="button" data-close-review>Close</button></div></div>`;
    $('review').classList.remove('hidden');
    return;
  }
  const won = t.winner === 0;
  const rec = store.get('inklore-record', {});
  const key = t.opponent?.model_track ? [t.mode, t.opponent.checkpoint_id, t.opponent.memory_version || 'earlier-preview'].join('|') : (t.mode || 'planner_mirror');
  const counted = store.get('inklore-counted', []);
  if (!counted.includes(S.gameId)) {
    rec[key] = rec[key] || {w: 0, l: 0};
    rec[key][won ? 'w' : 'l']++;
    store.set('inklore-record', rec);
    store.set('inklore-counted', [...counted.slice(-50), S.gameId]);
  }
  const r = rec[key] || {w: 0, l: 0};
  const turns = t.view.turn;
  const botHand = (t.reveal && t.reveal[1]) || [];
  const bots = S.history.filter(m => m.seat === 1 && !['end', 'ink'].includes(m.kind)).length;
  $('review').innerHTML = `<div class="box">
    <h2 id="review-title" class="result ${won ? 'win' : ''}">${won ? 'You win' : esc(nameOf(1)) + ' wins'}</h2>
    <div class="stats-row"><span>${turns} turns</span><span>Lore ${t.view.sides[0].lore} to ${t.view.sides[1].lore}</span><span>Your record here: ${r.w} won, ${r.l} lost</span>${t.native_engine ? '' : `<span>${S.flagged.size} move${S.flagged.size === 1 ? '' : 's'} flagged</span>`}</div>
    ${loreChart()}
    ${t.native_engine ? '' : `<h3 style="margin:16px 0 4px;font:17px var(--serif)">${esc(nameOf(1))}'s hand at the end</h3><div class="reveal">${botHand.length ? botHand.map(cid => `<span data-card="${esc(cid)}" title="${esc(displayName(cid))}">${cardImg(cid) || esc(displayName(cid))}</span>`).join('') : '<span class="muted">Empty</span>'}</div>`}
    <p class="muted" style="margin-top:12px">Open the lab view to step through all ${S.history.length} moves (${bots} by the bot) ${t.native_engine ? 'and review the board after each move.' : 'and flag any you think were mistakes.'}</p>
    <div class="actions"><button class="primary" data-rematch>Rematch, swap who goes first</button><button data-lab-review>Review in the lab</button><button data-newgame>New game</button><button class="ghost" data-close-review>Close</button></div></div>`;
  $('review').classList.remove('hidden');
}
async function rematch() {
  const t = S.table;
  const first = t.first_player === 0 ? 'bot' : 'you';
  $('review').classList.add('hidden');
  await newGame({rematch_of: S.gameId, first, colors: S.colors});
}

/* ---------- public decklists ---------- */
function renderOpponentSetup() {
  const mode = $('opponent').value;
  const neural = mode.startsWith('az_');
  $('strongest-note').classList.toggle('hidden', !neural);
  $('model-controls').classList.toggle('hidden', !neural);
  renderModelSetup();
  $('discovery-controls').classList.toggle('hidden', mode !== 'az_discovery');
  const selected = $('discovery-deck').value;
  $('discovery-deck').innerHTML = discoveryDecks.length ? discoveryDecks.map(d => `<option value="${esc(d.id)}">${esc(d.label || d.id)}</option>`).join('') : `<option value="">${discoveryLoadError ? 'Saved discovery decks unavailable' : 'Loading saved decks…'}</option>`;
  if (discoveryDecks.some(d => d.id === selected)) $('discovery-deck').value = selected;
  $('preview-discovery').disabled = !discoveryDecks.length;
  renderDiscoveryNote();
}
function discoveryNote(deck) {
  if (!deck) return discoveryLoadError ? 'Saved discovery decks could not be loaded. Your existing match is unaffected.' : 'Loading the saved discovery finalists.';
  const origin = deck.origin || {};
  return [origin.judge ? `Played by ${origin.judge}.` : '',
    origin.ranking_scope || origin.provenance || 'A saved deck produced by the discovery league.',
    'Decklists and card pictures are stored locally.'].filter(Boolean).join(' ');
}
function renderDiscoveryNote() {
  $('discovery-note').textContent = discoveryNote(discoveryDecks.find(d => d.id === $('discovery-deck').value));
}
async function refreshDiscoveryDecks() {
  try {
    const bank = await api('/api/discovery-decks');
    discoveryDecks = bank.decks || [];
    discoveryBankNote = bank.note || '';
    discoveryLoadError = !!bank.error;
  } catch { discoveryLoadError = true; }
  renderOpponentSetup();
  renderDiscoveryGallery();
  renderWatchSetup();
}
function recommendedModel() {
  return playModels.find(m => (m.default || m.recommended) && m.available) || playModels.find(m => m.available);
}
function selectRecommendedModel() {
  const model = recommendedModel();
  if (!model) throw Error('The current champion is unavailable. Refresh the local server connection.');
  store.set('inklore-model-track', model.track);
  renderModelSetup();
  return model;
}
function renderModelSetup() {
  const select = $('model-track');
  const saved = store.get('inklore-model-track', null);
  const selected = playModels.find(m => m.track === saved && m.available)?.track || playModels.find(m => (m.default || m.recommended) && m.available)?.track || playModels.find(m => m.available)?.track;
  select.innerHTML = playModels.length ? playModels.map(m => `<option value="${esc(m.track)}"${m.available ? '' : ' disabled'}>${esc(m.label)}</option>`).join('') : '<option value="champion">Model information unavailable</option>';
  if (playModels.some(m => m.track === selected && m.available)) select.value = selected;
  const model = playModels.find(m => m.track === select.value);
  $('model-note').textContent = model ? `${model.checkpoint_id ? 'Checkpoint: ' + model.checkpoint_id + '. ' : ''}${model.note || ''}` : (modelsLoadError ? 'Model information could not be loaded. Open the local play server and reload this page.' : 'Loading model information…');
  const champion = recommendedModel();
  $('champion-title').textContent = champion?.label || (modelsLoadError ? 'Champion unavailable' : 'Loading the current champion…');
  $('champion-evidence').textContent = champion ? `${champion.checkpoint_id ? champion.checkpoint_id + '. ' : ''}${champion.note || 'The recommended completed checkpoint.'}` : 'Refresh the local connection to load the verified checkpoint.';
  $('use-recommended-model').disabled = !champion;
  $('use-recommended-model').textContent = champion && model?.track === champion.track ? 'Strongest bot selected ✓' : 'Use strongest bot';
  const earlierServer = location.port === '8773' && playModels.length && !playModels.some(m => /Air-G8|air_g8/i.test(`${m.track} ${m.checkpoint_id}`));
  $('play-upgrade').classList.toggle('hidden', !earlierServer);
  $('champion-card').classList.toggle('earlier-champion', !!earlierServer);
  $('champion-card').querySelector('.setup-eyebrow').textContent = earlierServer ? 'THIS TABLE’S SELECTED BOT' : 'STRONGEST VALIDATED BOT';
  if (earlierServer) $('use-recommended-model').textContent = model?.track === champion?.track ? 'Selected on this table ✓' : 'Select this table’s bot';
}

function discoveryDeckText(deck) {
  return [...(deck.cards || [])].sort((a,b) => info(a.id).cost - info(b.id).cost || info(a.id).label.localeCompare(info(b.id).label))
    .map(card => `${card.count} ${info(card.id).label}`).join('\n');
}
function discoveryMetrics(deck) {
  const cards = deck.cards || [], origin = deck.origin || {};
  const count = cards.reduce((n,c) => n + c.count, 0);
  const score = origin.score ?? origin.recorded_score ?? origin.field_score;
  const interval = origin.interval || origin.recorded_score_95;
  const games = origin.games ?? origin.games_played;
  const inkable = cards.reduce((n,c) => n + (info(c.id).inkable === true ? c.count : 0), 0);
  const curve = Array(8).fill(0);
  let totalCost = 0, knownCosts = 0;
  for (const card of cards) {
    const cost = info(card.id).cost;
    if (typeof cost !== 'number' || !Number.isFinite(cost)) continue;
    totalCost += cost * card.count; knownCosts += card.count;
    curve[Math.min(7,Math.max(0,Math.floor(cost)))] += card.count;
  }
  return {count, score, interval, games, inkable, curve, average: knownCosts === count && count ? totalCost / count : null};
}
function renderDiscoveryGallery() {
  const grid = $('discovery-gallery-grid');
  const decks = discoveryDecks.slice(0,10);
  $('discovery-gallery-count').textContent = decks.length ? `${decks.length} saved lists · 60 cards each` : 'No saved lists';
  $('discovery-gallery-note').textContent = decks.length ? (decks[0].origin?.ranking_scope || discoveryBankNote || 'Recorded discovery results. Each deck keeps its original judge and field.') : (discoveryLoadError ? 'The saved deck bank could not be loaded. Refresh to try again.' : 'Reading the saved discovery field…');
  if (!decks.length) { grid.innerHTML = ''; return; }
  grid.innerHTML = decks.map((deck,index) => {
    const origin = deck.origin || {}, metric = discoveryMetrics(deck);
    const rank = origin.rank ?? index + 1;
    const images = [...deck.cards].sort((a,b) => b.count - a.count || info(b.id).cost - info(a.id).cost || info(a.id).label.localeCompare(info(b.id).label)).slice(0,5);
    const score = typeof metric.score === 'number' && Number.isFinite(metric.score) ? `${(metric.score * 100).toFixed(1)}%` : 'Not recorded';
    const ci = Array.isArray(metric.interval) && metric.interval.length === 2 ? metric.interval.map(v => `${(v*100).toFixed(1)}%`).join('–') : '';
    const max = Math.max(...metric.curve,1);
    return `<article class="discovery-deck-card">
      <div class="discovery-deck-head"><span class="deck-rank">#${esc(rank)}</span><div><p class="deck-colors">${(deck.colors || []).map(c => `<span class="ink-name ink-${esc(c.toLowerCase())}">${esc(c)}</span>`).join('')}</p><h3>${esc(deck.label || deck.id)}</h3></div></div>
      <button type="button" class="deck-preview-strip" data-deck-view="${esc(deck.id)}" aria-label="View all cards in ${esc(deck.label || deck.id)}">${images.map(card => `<span class="deck-preview-card">${cardImg(card.id) || `<span class="deck-preview-noart">${esc(info(card.id).label)}</span>`}<b>${esc(card.count)}×</b></span>`).join('')}</button>
      <div class="discovery-score"><div><span>Recorded match score</span><strong>${esc(score)}</strong></div><p>${typeof metric.games === 'number' ? `${metric.games.toLocaleString()} games` : 'Game count not recorded'}${origin.judge ? ` · ${esc(origin.judge)}` : ''}${ci ? `<small>Recorded 95% interval: ${esc(ci)}</small>` : ''}</p></div>
      <div class="deck-curve" role="img" aria-label="Printed ink costs: ${metric.curve.map((n,cost) => `${cost === 7 ? '7 or more' : cost} ink, ${n} cards`).join('; ')}">${metric.curve.map((n,cost) => `<span><i style="height:${Math.round(n/max*38)}px" title="${n} cards"></i><small>${cost === 7 ? '7+' : cost}</small></span>`).join('')}</div>
      <p class="deck-composition">${metric.average !== null ? `Average cost ${metric.average.toFixed(1)} · ` : ''}${metric.inkable} inkable · ${metric.count} cards</p>
      <div class="discovery-deck-actions"><button type="button" class="primary" data-deck-play="${esc(deck.id)}">Play against</button><button type="button" data-deck-view="${esc(deck.id)}">View all cards</button><button type="button" class="ghost" data-deck-use="${esc(deck.id)}">Use as my deck</button><button type="button" class="ghost" data-deck-copy="${esc(deck.id)}">Copy list</button></div>
    </article>`;
  }).join('');
}
function chooseDeckSource(value) {
  const input = document.querySelector(`input[name="deck-source"][value="${value}"]`);
  if (input) input.checked = true;
  for (const pane of ['random','saved','paste']) $('deck-'+pane).classList.toggle('hidden', pane !== value);
}
function selectDiscoveredOpponent(deck) {
  $('opponent').value = 'az_discovery';
  selectRecommendedModel();
  renderOpponentSetup();
  $('discovery-deck').value = deck.id;
  renderDiscoveryNote();
}
async function copyDiscoveryDeck(deck) {
  const text = discoveryDeckText(deck);
  try {
    if (!navigator.clipboard?.writeText) throw Error('Clipboard unavailable');
    await navigator.clipboard.writeText(text);
    toast('Copied the 60-card decklist.');
  } catch {
    openPanel(`<h3>Copy this decklist</h3><textarea id="copy-discovery-list" rows="12" readonly>${esc(text)}</textarea><p class="muted">Select and copy this list.</p>`);
    $('copy-discovery-list').select();
  }
}
function closeDeckLists() {
  $('deck-lists').classList.add('hidden');
  hideZoom();
  if (deckListsFocus && document.contains(deckListsFocus)) deckListsFocus.focus();
  deckListsFocus = null;
}
function showDeckLists(title, lists, note) {
  deckListsFocus = document.activeElement;
  $('deck-lists').innerHTML = `<div class="box"><div class="deck-inspect-head"><h2 id="deck-lists-title">${esc(title)}</h2><button type="button" data-close-decks class="ghost">Close</button></div><p class="muted">${esc(note)}</p>${lists.map(list => {
    const cards = [...(list.cards || [])].sort((a,b) => info(a.id).cost - info(b.id).cost || info(a.id).label.localeCompare(info(b.id).label));
    return `<section><h3>${esc((list.seat === 1 && S.table?.opponent?.deck_origin?.label) || list.label || (list.seat === 0 ? 'Your deck' : 'Bot’s deck'))} · ${cards.reduce((n,c) => n + c.count, 0)} cards</h3><div class="deck-inspect-grid">${cards.map(c => `<button type="button" class="deck-inspect-card" data-card="${esc(c.id)}" title="${esc(info(c.id).label)}"><span class="deck-inspect-count">${c.count}×</span>${cardImg(c.id) || '<span class="deck-inspect-noart">'+esc(info(c.id).label)+'</span>'}<span>${esc(info(c.id).label)}</span></button>`).join('')}</div></section>`;
  }).join('')}</div>`;
  $('deck-lists').classList.remove('hidden');
  $('deck-lists').querySelector('[data-close-decks]').focus();
}
$('deck-lists').onclick = e => {
  e.stopPropagation();
  if (e.target === $('deck-lists') || e.target.closest('[data-close-decks]')) closeDeckLists();
  else { const card = e.target.closest('[data-card]'); if (card) showZoom(card, true); }
};
document.addEventListener('keydown', e => {
  if ($('deck-lists').classList.contains('hidden')) return;
  if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closeDeckLists(); }
  else if (e.key === 'Tab') {
    const items = [...$('deck-lists').querySelectorAll('button')], first = items[0], last = items[items.length-1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
  e.stopImmediatePropagation();
}, true);

/* ---------- setup ---------- */
function savedDecks() {
  const lib = store.get('ink-lore-decks-v1', null);
  return lib && Array.isArray(lib.decks) ? lib.decks : [];
}
function deckText(deck) {
  return Object.entries(deck.cards || {}).map(([id, n]) => BY_ID.get(id) ? `${n} ${BY_ID.get(id).label}` : null).filter(Boolean).join('\n');
}
function renderSetup() {
  renderOpponentSetup();
  renderExperienceMode();
  renderWatchSetup();
  $('colors').innerHTML = INKS.map(c => `<button type="button" data-color="${c}" class="${S.colors.includes(c) ? 'on' : ''}">${c}</button>`).join('');
  const decks = savedDecks();
  $('saved-deck').innerHTML = decks.length ? decks.map(d => `<option value="${esc(d.id)}">${esc(d.name)} (${Object.values(d.cards || {}).reduce((a, b) => a + b, 0)} cards)</option>`).join('') : '<option value="">No saved decks yet</option>';
  const rec = store.get('inklore-record', {});
  const names = {az_mirror: 'Strongest bot, mirror', az_random: 'Strongest bot, random deck', az_discovery: 'Strongest bot, discovery deck', practice: 'Practice bot', planner_random: 'Planner, random deck', planner_mirror: 'Planner, mirror',
    learned_random: 'Legacy v4, random deck', learned_mirror: 'Legacy v4, mirror'};
  const parts = Object.entries(rec).map(([k, r]) => { const [mode, checkpoint] = k.split('|'); const label = checkpoint ? `${checkpoint}, ${(names[mode] || mode).replace('Strongest bot, ', '')}` : (mode.startsWith('az_') ? `Earlier T7 preview, ${(names[mode] || mode).replace('Strongest bot, ', '')}` : (names[k] || k)); return `${label}: ${r.w} won, ${r.l} lost`; });
  $('record-line').textContent = parts.length ? 'Your record on this page. ' + parts.join(' · ') : 'Choose a local neural bot. Each match keeps its chosen checkpoint fixed.';
  $('resume').classList.toggle('hidden', !(S.table && S.table.winner === null && !S.table.finished));
}
function showSetup() {
  S.setupOpen = true;
  if (watchActive()) pauseWatch();
  $('review').classList.add('hidden');
  $('deck-lists-btn').classList.add('hidden');
  $('seen-cards-btn').classList.add('hidden');
  $('save-your-deck').classList.add('hidden');
  closeDeckLists();
  $('game').classList.add('hidden');
  $('setup').classList.remove('hidden');
  closeMenu();
  renderSetup();
  refreshDiscoveryDecks();
}
function scrollDiscoveryGallery() {
  $('discovery-gallery').scrollIntoView({behavior: 'smooth', block: 'start'});
}
function showChampionDecks(e) {
  if (location.port === '8773') return; // Open the new table; leave this match intact.
  e.preventDefault();
  showSetup();
  scrollDiscoveryGallery();
}
async function newGame(extra) {
  if (S.busy || S.animating) return;
  clearWatchTimer();
  S.busy = true;
  $('start').disabled = true;
  $('start').textContent = 'Shuffling';
  try {
    // Watch processes are disposable; human matches are retained on the server.
    if (S.table?.watch && !extra.rematch_of) await api('/api/close', {id:S.gameId, revision:S.table.revision});
    if (S.table && !S.table.watch && S.gameId) store.set('inklore-human-table-id', S.gameId);
    const snap = await api('/api/new', extra);
    S.setupOpen = false;
    if (snap.watch) { setSpeed(1); S.experience = 'watch'; S.watchPaused = false; }
    else { S.experience = 'play'; S.watchPaused = true; }
    S.gameId = snap.id;
    store.set('inklore-table-id', S.gameId);
    Object.assign(S, {history: [], queue: [], lastQueued: snap.move_count || 0, reviewShown: false, flagged: new Set(),
      mulligan: new Set(), viewing: null, menu: null, targeting: null, current: null});
    for (const el of document.querySelectorAll('.perm')) el.remove();
    PERMS.clear();
    S.busy = false;
    await accept(snap);
    if (snap.watch) window.scrollTo({top:0,left:0,behavior:'instant'});
    const firstLabel = extra.first === 'random' ? 'Coin flip' : 'First player';
    caption(`<b>${firstLabel}</b> · ${snap.first_player === 0 && !snap.watch ? 'You go first' : esc(nameOf(snap.first_player)) + ' goes first'}`);
  } catch (e) {
    toast(e.message);
  } finally {
    S.busy = false;
    $('start').disabled = false;
    $('start').textContent = 'Shuffle and play';
    $('start-watch').disabled = false;
    $('start-watch').textContent = 'Watch this match';
    renderControls();
    maybeAdvance();
  }
}
function renderExperienceMode() {
  const watching = S.experience === 'watch';
  $('setup-form').classList.toggle('hidden', watching);
  $('watch-setup').classList.toggle('hidden', !watching);
  $('mode-play').setAttribute('aria-pressed', String(!watching));
  $('mode-watch').setAttribute('aria-pressed', String(watching));
}
function watchDeckSearchText(deck) {
  const o = deck.origin || {};
  return [deck.label, ...(deck.colors || []), o.player, o.event_name, o.event_date, o.deck_name,
    ...(o.occurrences || []).flatMap(x => [x.player, x.event_name, x.event_date])]
    .filter(Boolean).join(' ').toLocaleLowerCase().replace(/[\/–—,]/g,' ');
}
function watchDeckPool(source) {
  return source === 'tournament' ? watchDeckBanks.tournament : discoveryDecks;
}
function selectedWatchDeck(side) {
  const state = watchChoices[side];
  return watchDeckPool(state.source).find(d => d.id === state.id);
}
function watchDeckDescription(deck) {
  const o = deck.origin || {};
  if (o.kind !== 'tournament') return discoveryNote(deck);
  return [
    'Collected tournament deck · ' + (deck.colors || []).join('/'),
    o.player ? 'Player: ' + o.player : '',
    o.event_name ? 'Event: ' + o.event_name : '',
    o.event_date ? 'Date: ' + o.event_date : '',
    o.placement != null ? 'Recorded placing: ' + o.placement : (o.placement_raw ? 'Recorded placing: ' + o.placement_raw : ''),
    o.occurrence_count > 1 ? `This exact list appears in ${o.occurrence_count} collected event entries.` : '',
    'This exhibition uses Air G8 to pilot the list; it does not reproduce the human player’s decisions.'
  ].filter(Boolean).join(' · ');
}
function safeSourceURL(value) {
  try { const url = new URL(value); return ['https:','http:'].includes(url.protocol) ? url.href : ''; }
  catch { return ''; }
}
function renderWatchDeckPreview(side) {
  const deck = selectedWatchDeck(side), prefix = 'watch-' + side;
  $(prefix + '-view').disabled = !deck;
  if (!deck) { $(prefix + '-provenance').textContent = ''; $(prefix + '-cards').innerHTML = ''; return; }
  const origin = deck.origin || {}, tournament = origin.kind === 'tournament';
  const sourceURL = safeSourceURL(origin.source_url);
  const details = tournament ? [
    origin.player ? `<span>Player <strong>${esc(origin.player)}</strong></span>` : '',
    origin.event_name ? `<span>${esc(origin.event_name)}</span>` : '',
    origin.event_date ? `<span>${esc(origin.event_date)}</span>` : '',
    origin.placement != null ? `<span>Recorded placing <strong>#${esc(origin.placement)}</strong></span>` : (origin.placement_raw ? `<span>Recorded placing ${esc(origin.placement_raw)}</span>` : ''),
  ].filter(Boolean).join('') : `<span>${esc(origin.judge || 'Discovery league')}${origin.recorded_engine_games ? ' · ' + origin.recorded_engine_games + ' recorded games' : ''}</span>`;
  $(prefix + '-provenance').innerHTML = `<span class="watch-source-tag ${tournament ? 'tournament' : 'discovered'}">${tournament ? 'TOURNAMENT LIST' : 'BOT-DISCOVERED LIST'}</span><p>${(deck.colors || []).map(c => `<span class="ink-name ink-${esc(c.toLowerCase())}">${esc(c)}</span>`).join(' ')} · 60 cards</p><div class="watch-source-details">${details}</div>${sourceURL ? `<a href="${esc(sourceURL)}" target="_blank" rel="noopener noreferrer">View collected source ↗</a>` : ''}`;
  const cards = [...deck.cards].sort((a,b) => b.count-a.count || info(a.id).cost-info(b.id).cost || info(a.id).label.localeCompare(info(b.id).label)).slice(0,5);
  $(prefix + '-cards').innerHTML = cards.map(c => `<button type="button" class="watch-preview-card" data-watch-card="${esc(c.id)}" data-card="${esc(c.id)}" title="${esc(info(c.id).label)}" aria-label="${esc(c.count + '× ' + info(c.id).label)}">${cardImg(c.id) || `<span>${esc(info(c.id).label)}</span>`}<b>${c.count}×</b></button>`).join('');
}
function renderWatchDeckChoices(side) {
  const state = watchChoices[side], prefix = 'watch-' + side;
  const pool = watchDeckPool(state.source);
  const terms = state.query.toLocaleLowerCase().replace(/[\/–—,]/g,' ').split(/\s+/).filter(Boolean);
  const matches = terms.length ? pool.filter(d => terms.every(t => watchDeckSearchText(d).includes(t))) : pool;
  const select = $(prefix + '-deck');
  select.innerHTML = matches.length ? matches.map(d => `<option value="${esc(d.id)}">${esc(d.label || d.id)}</option>`).join('') : '<option value="">No matching decks</option>';
  if (matches.some(d => d.id === state.id)) select.value = state.id;
  else state.id = matches[0]?.id || null;
  if (state.id) select.value = state.id;
  select.disabled = !matches.length;
  $(prefix + '-results').textContent = `${matches.length.toLocaleString()} of ${pool.length.toLocaleString()} ${state.source === 'tournament' ? 'tournament lists' : 'discovered decks'}${terms.length ? ' match your search' : ''}`;
  renderWatchDeckPreview(side);
}
function renderWatchStartState() {
  $('start-watch').disabled = !watchSupported || !selectedWatchDeck('left') || !selectedWatchDeck('right') || S.busy || S.animating;
}
async function refreshWatchDecks() {
  try {
    const bank = await api('/api/watch-decks');
    watchDeckBanks = {discovered:bank.discovered || discoveryDecks, tournament:bank.tournament || []};
    watchTournamentNote = bank.note || '';
    watchDeckBanksLoaded = true;
  } catch {
    // Earlier services retain their existing discovered-deck watch mode.
    watchDeckBanks = {discovered:discoveryDecks, tournament:[]};
    watchTournamentNote = 'Tournament lists are unavailable on this table. Existing discovered-deck exhibitions still work.';
    watchDeckBanksLoaded = true;
  }
  renderWatchSetup();
}
function renderWatchSetup() {
  $('watch-form').classList.toggle('hidden', !watchSupported);
  $('watch-unavailable').classList.toggle('hidden', watchSupported);
  for (const side of ['left','right']) {
    const state = watchChoices[side], source = $('watch-' + side + '-source');
    const tournamentOption = source.querySelector('option[value="tournament"]');
    tournamentOption.disabled = watchDeckBanksLoaded && !watchDeckBanks.tournament.length;
    if (watchDeckBanksLoaded && state.source === 'tournament' && !watchDeckBanks.tournament.length) state.source = 'discovered';
    source.value = state.source;
    if ($('watch-' + side + '-search').value !== state.query) $('watch-' + side + '-search').value = state.query;
    renderWatchDeckChoices(side);
  }
  renderWatchStartState();
  $('watch-bank-note').textContent = watchDeckBanksLoaded ? `${discoveryDecks.length} bot-discovered decks · ${watchDeckBanks.tournament.length.toLocaleString()} collected tournament lists. ${watchTournamentNote}` : 'Loading collected tournament lists…';
  $('watch-resume').classList.toggle('hidden', !(S.table && !S.table.finished && S.table.winner === null));
  const champion = recommendedModel();
  $('watch-model-note').textContent = `${champion?.checkpoint_id || 'Air G8'} pilots both lists with 64 simulations. New exhibitions start at Normal speed. Pause or step through each decision; games run only while this page is being watched.`;
}

function showWatchSetup(e) {
  if (e) e.preventDefault();
  if (!watchSupported) { window.open('http://127.0.0.1:8775/#watch', '_blank', 'noopener'); return; }
  S.experience = 'watch';
  showSetup();
  $('watch-setup').scrollIntoView({behavior:'smooth',block:'start'});
}
async function stopWatching() {
  if (!watchActive() || S.busy || S.animating) return;
  pauseWatch();
  try {
    await api('/api/close', {id:S.gameId,revision:S.table.revision});
    S.gameId = null; S.table = null;
    store.del('inklore-table-id');
    document.body.classList.remove('watch-game');
    showSetup();
  } catch (err) { toast(err.message); }
}
function setupPayload() {
  const source = document.querySelector('input[name="deck-source"]:checked').value;
  const first = document.querySelector('input[name="first"]:checked').value;
  const payload = {opponent: $('opponent').value, first, colors: S.colors};
  if (payload.opponent.startsWith('az_')) {
    const model = playModels.find(m => m.track === $('model-track').value);
    if (!model?.available) throw Error('That model is unavailable. Refresh or choose another model.');
    payload.model_track = model.track;
  }
  if (payload.opponent === 'az_discovery') {
    payload.discovery_deck = $('discovery-deck').value;
    if (!payload.discovery_deck) throw Error('No saved discovery deck is available. Choose another opponent.');
  }
  if (source === 'saved') {
    const deck = savedDecks().find(d => d.id === $('saved-deck').value);
    if (!deck) throw Error('Paste a deck list or play a random deck, then save it using Save your deck.');
    payload.deck = deckText(deck);
  } else if (source === 'paste') {
    payload.deck = $('deck-text').value;
    if (!payload.deck.trim()) throw Error('Paste a deck list first.');
  }
  if (S.colors.length !== 2) throw Error('Pick two ink colors.');
  return payload;
}

/* ---------- zoom ---------- */
let zoomTimer = 0;
function showZoom(el, pinned = false) {
  const cid = el && el.dataset.card;
  if (!cid) return;
  const c = info(cid);
  const z = $('zoom');
  // A permanent's zoom lists the cards under it: face-up ones by picture, face-down ones as card backs.
  const under = el.classList && el.classList.contains('perm') && el.dataset.under != null ? el.dataset.under.split(',') : [];
  const underHtml = under.length ? `<div class="under-note">Under it:</div><div class="under-list">${under.map(u => u
    ? (info(u).image ? `<img src="${esc(info(u).image)}" alt="${esc(info(u).label)}" title="${esc(info(u).label)}">` : `<span class="uname">${esc(displayName(u))}</span>`)
    : '<span class="cback" title="Face down"></span>').join('')}</div>` : '';
  z.innerHTML = `${c.image ? `<img src="${esc(c.image)}" alt="">` : ''}<h4>${esc(c.label)}</h4><div class="ztext">${esc(c.source_text || '')}</div>${el.dataset.statuses ? `<p class="under-note">Current effects: ${esc(el.dataset.statuses)}</p>` : ''}${underHtml}`;
  z.classList.remove('hidden');
  const r = rect(el);
  const w = 300;
  let left = r.right + 14;
  if (left + w > window.innerWidth - 8) left = r.left - w - 14;
  if (left < 8) left = Math.max(8, (window.innerWidth - w) / 2);
  const top = Math.max(64, Math.min(window.innerHeight - z.offsetHeight - 8, r.top + r.height / 2 - z.offsetHeight / 2));
  z.style.left = left + 'px';
  z.style.top = top + 'px';
  z.dataset.pinned = pinned ? '1' : '';
}
function hideZoom() { clearTimeout(zoomTimer); $('zoom').classList.add('hidden'); }

/* ---------- events ---------- */
document.addEventListener('click', e => {
  const t = e.target;
  if (t.closest('[data-close]')) { S.zoneView = null; S.focus = null; closeMenu(); clearTargeting(); renderControls(); renderHand(); restoreChoice(); return; }
  const zone = t.closest('[data-zone]');
  if (zone && S.table) { S.zoneView = {zone: zone.dataset.zone, seat: Number(zone.dataset.seat)}; renderZone(); return; }
  if (t.closest('[data-live]')) { backToLive(); return; }
  const actBtn = t.closest('[data-act]');
  if (actBtn) { act(Number(actBtn.dataset.act)); return; }
  const fromDiscard = t.closest('[data-discard]');
  if (fromDiscard && myTurn() && mainMode()) {
    openCardMenu('discard:' + fromDiscard.dataset.discard, document.querySelector('.pile.discard[data-seat="0"]') || fromDiscard);
    return;
  }
  const ch = t.closest('[data-challenge]');
  if (ch) { startTargeting(ch.dataset.challenge); return; }
  const view = t.closest('[data-view]');
  if (view) { showPast(Number(view.dataset.view)); return; }
  const flag = t.closest('[data-flag]');
  if (flag) { flagMove(Number(flag.dataset.flag)); return; }
  const save = t.closest('[data-save-flag]');
  if (save) { saveFlag(Number(save.dataset.saveFlag)); return; }
  // Steps inside a choice: which trigger, which character, which other character, one step back.
  const pickTrigger = t.closest('[data-pick-trigger]');
  if (pickTrigger && S.table) { S.focus = {rev: S.table.revision, trigger: pickTrigger.dataset.pickTrigger}; renderResolution(); return; }
  const pickTarget = t.closest('[data-pick-target]');
  if (pickTarget && S.table) {
    S.focus = {rev: S.table.revision, trigger: resolutionView().trigger, uid: Number(pickTarget.dataset.pickTarget)};
    renderResolution();
    return;
  }
  const pickTo = t.closest('[data-pick-to]');
  if (pickTo && S.table) {
    const v = resolutionView();
    S.focus = {rev: S.table.revision, trigger: v.trigger, uid: v.uid, to: Number(pickTo.dataset.pickTo)};
    renderResolution();
    return;
  }
  if (t.closest('[data-pick-reset]')) { focusUp(); renderResolution(); renderHand(); return; }
  if (t.closest('#panel')) return;
  if (t.closest('[data-rematch]')) { rematch(); return; }
  if (t.closest('[data-newgame]')) { showSetup(); return; }
  if (t.closest('[data-close-review]')) { $('review').classList.add('hidden'); return; }
  if (t.closest('[data-lab-review]')) { $('review').classList.add('hidden'); setMode('lab'); return; }
  const color = t.closest('[data-color]');
  if (color) {
    const c = color.dataset.color;
    S.colors = S.colors.includes(c) ? S.colors.filter(x => x !== c) : [...S.colors, c].slice(-2);
    store.set('inklore-colors', S.colors);
    renderSetup();
    return;
  }
  if (!t.closest('#arena')) {
    if (!t.closest('#panel') && !t.closest('#rail') && !t.closest('.top')) { closeMenu(); }
    return;
  }
  if (S.animating) { S.skip = true; return; }
  const tbl = S.table;
  if (!tbl) return;
  if (tbl.watch) { const card = t.closest('[data-card]'); if (card) { pauseWatch(); showZoom(card,true); } return; }
  const hc = t.closest('.hcard');
  if (hc) {
    const i = Number(hc.dataset.hand);
    if (tbl.opening) {
      if (S.mulligan.has(i)) S.mulligan.delete(i); else S.mulligan.add(i);
      renderHand();
      renderControls();
      return;
    }
    // "Discard 2 cards": a click ticks or unticks the card; the button for the ticked cards is in the panel.
    const md = multiDiscard();
    if (md) {
      if (discardPickable(md, i)) {
        const picks = md.picks.includes(i) ? md.picks.filter(x => x !== i) : [...md.picks, i].sort((x, y) => x - y);
        S.zoneView = null;
        S.focus = {rev: tbl.revision, picks};
        renderResolution();
        renderHand();
      } else showZoom(hc, true);
      return;
    }
    // During a choice a hand card is picked right here: one result acts, several narrow the panel.
    const picks = distinctStrict(handPicks(i));
    if (picks.length === 1) { act(picks[0].id); return; }
    if (picks.length > 1) { S.zoneView = null; S.focus = {rev: tbl.revision, hand: i}; renderResolution(); renderHand(); return; }
    if (mainMode()) clearTargeting();      // a pending choice keeps its glowing targets
    if (myTurn() && mainMode() && actionsFor('hand:' + i).length) openCardMenu('hand:' + i, hc);
    else showZoom(hc, true);
    return;
  }
  const perm = t.closest('.perm');
  if (perm) {
    const uid = Number(perm.dataset.uid);
    if (S.targeting) {
      // One challenge payable two ways (an ink tax paid with ink or an ink drop): let the player pick.
      const opts = distinctStrict(S.targeting.options.filter(o => o.target === uid));
      if (opts.length === 1) { act(opts[0].id); return; }
      if (opts.length > 1) {
        const rows = opts.map(o => [o, 'Challenge', pays(o) || dropsText(o) || shortText(o.label)]);
        openPanel(`<h3>Challenge ${esc(permName(uid))}</h3><div class="opts">${optionRows(rows)}</div>`, perm);
        return;
      }
      clearTargeting();
      renderControls();
    }
    if (myTurn() && resolutionMode() && pickPerm(uid)) return;
    if (myTurn() && mainMode() && (actionsFor('board:' + uid).length || underActs(uid).length)) { openCardMenu('board:' + uid, perm); return; }
    showZoom(perm, true);
    return;
  }
  if (S.targeting) { clearTargeting(); renderControls(); }
  closeMenu();
  hideZoom();
  renderHand();
});
document.addEventListener('mouseover', e => {
  // An option about a character (a shift base, a singer, a target) lights it up on the board.
  const hl = e.target.closest('[data-hl]');
  setHighlight(hl ? hl.dataset.hl : '');
  const el = e.target.closest('[data-card]');
  if (!el || (el.closest('#panel') && !['ctile', 'ctx', 'opt'].some(c => el.classList.contains(c)))) return;
  clearTimeout(zoomTimer);
  zoomTimer = setTimeout(() => {
    if (!S.menu && !S.targeting) showZoom(el);
  }, el.classList.contains('hcard') ? 500 : 300);
});
document.addEventListener('mouseout', e => {
  const el = e.target.closest('[data-card]');
  if (el && !(e.relatedTarget && el.contains(e.relatedTarget)) && !$('zoom').dataset.pinned) hideZoom();
  clearTimeout(zoomTimer);
});
document.addEventListener('keydown', e => {
  const box = e.target.closest('[data-name-search]');
  if (box && e.key === 'Enter') {
    // Enter names the card when the typed text is a full name, or when only one name matches.
    const found = nameMatches(box.value);
    const exact = found.filter(a => fold(a.name) === fold(box.value).trim());
    if (exact.length === 1 || found.length === 1) { e.preventDefault(); act((exact[0] || found[0]).id); }
    return;
  }
  if (e.target.closest('input,textarea,select')) return;
  if (e.key === ' ' && S.animating) { e.preventDefault(); S.skip = true; }
  else if (e.key === 'Escape') { S.zoneView = null; S.focus = null; clearTargeting(); closeMenu(); hideZoom(); renderControls(); renderHand(); restoreChoice(); }
  else if ((e.key === 'e' || e.key === 'E') && myTurn()) {
    const end = S.table.actions.find(a => a.kind === 'end');
    if (end) act(end.id); else toast((S.table.end_blocked && S.table.end_blocked.text) || "You can't end your turn yet.");
  }
});
$('end-turn').onclick = () => {
  const t = S.table;
  if (!t) return;
  if (t.watch) return;
  if (t.opening) { request('/api/mulligan', {indices: [...S.mulligan]}); S.mulligan = new Set(); return; }
  const end = t.actions.find(a => a.kind === 'end');
  if (end && myTurn()) act(end.id);
};
$('quest-all').onclick = async () => {
  for (let guard = 0; guard < 14; guard++) {
    while (S.busy || S.animating) await sleep(60);
    if (!myTurn() || !mainMode()) break;
    // A character with one way to quest goes now. One that can pay a quest tax two ways (with ink or
    // an ink drop) is left to the player: its menu opens once nobody else is left.
    const groups = [...questGroups()];
    if (!groups.length) break;
    const easy = groups.find(([, list]) => distinctStrict(list).length === 1);
    if (!easy) {
      // Open its menu once this click is over: the click goes on to the page's own listener, which closes
      // any menu on a click in the arena (where this button sits).
      const [uid] = groups[0];
      setTimeout(() => { const el = PERMS.get(uid); if (el && myTurn() && mainMode()) openCardMenu('board:' + uid, el); }, 0);
      break;
    }
    await act(easy[1][0].id);
  }
};
// The card-name search (Bruno Madrigal - Undetected Uncle) redraws only its results, so typing keeps focus.
document.addEventListener('input', e => {
  const box = e.target && e.target.closest ? e.target.closest('[data-name-search]') : null;
  if (!box || !S.table) return;
  S.nameQuery = {rev: S.table.revision, q: box.value};
  $('name-results').innerHTML = nameRows(box.value);
});
$('skip').onclick = () => { S.skip = true; };
$('replay-bot').onclick = replayBotTurn;
$('new-game').onclick = showSetup;
$('watch-bots').onclick = e => { if (watchSupported) showWatchSetup(e); };
$('mode-play').onclick = () => { S.experience = 'play'; renderExperienceMode(); };
$('mode-watch').onclick = showWatchSetup;
$('watch-pause').onclick = e => {
  e.stopPropagation();
  if (!watchCanMove()) return;
  S.watchPaused = !S.watchPaused; clearWatchTimer(); renderControls(); maybeAdvance();
};
$('watch-step').onclick = e => {
  e.stopPropagation();
  if (!S.watchPaused || S.busy || S.animating || S.viewing !== null || !watchCanMove() || document.hidden) return;
  clearWatchTimer(); request('/api/advance');
};
$('watch-stop').onclick = e => { e.stopPropagation(); stopWatching(); };
$('watch-resume').onclick = () => { S.setupOpen = false; $('setup').classList.add('hidden'); renderLive(); };
for (const side of ['left','right']) {
  $('watch-' + side + '-source').onchange = e => {
    clearTimeout(watchSearchTimers[side]);
    Object.assign(watchChoices[side], {source:e.target.value, id:null, query:''});
    $('watch-' + side + '-search').value = '';
    renderWatchDeckChoices(side); renderWatchStartState();
  };
  $('watch-' + side + '-search').oninput = e => {
    watchChoices[side].query = e.target.value;
    clearTimeout(watchSearchTimers[side]);
    watchSearchTimers[side] = setTimeout(() => { renderWatchDeckChoices(side); renderWatchStartState(); }, 150);
  };
  $('watch-' + side + '-deck').onchange = e => {
    watchChoices[side].id = e.target.value || null;
    renderWatchDeckPreview(side); renderWatchStartState();
  };
  $('watch-' + side + '-view').onclick = () => {
    const d = selectedWatchDeck(side);
    if (d) showDeckLists(d.label || 'Selected deck', [{label:d.label, cards:d.cards}], watchDeckDescription(d));
  };
  $('watch-' + side + '-cards').onclick = e => {
    const card = e.target.closest('[data-watch-card]');
    if (card) { e.stopPropagation(); showZoom(card,true); }
  };
}
$('watch-form').onsubmit = e => {
  e.preventDefault();
  for (const side of ['left','right']) { clearTimeout(watchSearchTimers[side]); renderWatchDeckChoices(side); }
  if (!watchSupported || !selectedWatchDeck('left') || !selectedWatchDeck('right')) return;
  $('start-watch').disabled = true; $('start-watch').textContent = 'Shuffling';
  newGame({watch:true,left_deck:$('watch-left-deck').value,right_deck:$('watch-right-deck').value,model_track:'cardnet',first:$('watch-first').value});
};
document.addEventListener('visibilitychange', () => { if (document.hidden && watchActive()) pauseWatch(); });
window.addEventListener('resize', () => { if (watchActive()) document.documentElement.style.setProperty('--watch-header-h', `${document.querySelector('.top').getBoundingClientRect().height}px`); });
$('champion-decks').onclick = showChampionDecks;
$('jump-discovery').onclick = e => { e.preventDefault(); scrollDiscoveryGallery(); };
$('resume').onclick = () => { S.setupOpen = false; $('setup').classList.add('hidden'); renderLive(); };
$('speed').onchange = e => { setSpeed(e.target.value); clearWatchTimer(); maybeAdvance(); };
for (const b of document.querySelectorAll('.seg button')) b.onclick = () => setMode(b.dataset.mode);
for (const r of document.querySelectorAll('input[name="deck-source"]')) r.onchange = () => {
  const v = document.querySelector('input[name="deck-source"]:checked').value;
  chooseDeckSource(v);
};
$('setup-form').onsubmit = e => {
  e.preventDefault();
  let payload;
  try { payload = setupPayload(); } catch (err) { toast(err.message); return; }
  newGame(payload);
};

$('opponent').addEventListener('change', renderOpponentSetup);
$('discovery-deck').addEventListener('change', renderDiscoveryNote);
$('seen-cards-btn').onclick = showSeenCards;
$('save-your-deck').onclick = () => {
  const rows = S.table?.public_open_decklists?.find(d => d.seat === 0)?.cards;
  if (!rows?.length) return;
  openPanel(`<h3>Save your deck</h3><label>Deck name <input id="save-deck-name" maxlength="80" value="My deck"></label><button type="button" class="primary" id="confirm-save-deck">Save deck</button>`);
  $('confirm-save-deck').onclick = () => {
    const name = $('save-deck-name').value.trim() || 'My deck';
    const lib = store.get('ink-lore-decks-v1', {version: 1, decks: [], active: null});
    const id = 'native-' + Date.now();
    lib.decks = Array.isArray(lib.decks) ? lib.decks : [];
    lib.decks.push({id, name, cards: Object.fromEntries(rows.map(c => [c.id, c.count]))});
    lib.active = id; store.set('ink-lore-decks-v1', lib);
    $('panel').classList.add('hidden'); toast('Deck saved on this page.');
  };
  $('save-deck-name').focus();
};
$('model-track').addEventListener('change', () => { store.set('inklore-model-track', $('model-track').value); renderModelSetup(); });
$('use-recommended-model').onclick = () => {
  try { const model = selectRecommendedModel(); toast(`${model.label} selected for your next match.`); }
  catch (err) { toast(err.message); }
};
$('discovery-gallery-grid').onclick = async e => {
  const button = e.target.closest('[data-deck-view],[data-deck-play],[data-deck-use],[data-deck-copy]');
  if (!button || S.busy) return;
  const id = button.dataset.deckView || button.dataset.deckPlay || button.dataset.deckUse || button.dataset.deckCopy;
  const deck = discoveryDecks.find(row => row.id === id);
  if (!deck) return;
  if (button.dataset.deckView) {
    showDeckLists(deck.label || 'Discovered deck', [{label:deck.label,cards:deck.cards}], discoveryNote(deck));
  } else if (button.dataset.deckCopy) {
    await copyDiscoveryDeck(deck);
  } else if (button.dataset.deckUse) {
    $('deck-text').value = discoveryDeckText(deck);
    chooseDeckSource('paste');
    if (deck.colors?.length === 2) { S.colors = [...deck.colors]; store.set('inklore-colors',S.colors); }
    renderSetup();
    $('deck-text').focus();
    $('setup-form').scrollIntoView({behavior:'smooth',block:'start'});
    toast('This 60-card list is ready as your deck.');
  } else {
    try {
      selectDiscoveredOpponent(deck);
      if (S.table && S.table.winner === null && !S.table.finished) {
        $('setup-form').scrollIntoView({behavior:'smooth',block:'start'});
        toast('Opponent selected. Shuffle and play starts a new match; Back to your game keeps the current one.');
        return;
      }
      await newGame(setupPayload());
    } catch (err) { toast(err.message); }
  }
};
$('preview-discovery').onclick = () => {
  const d = discoveryDecks.find(d => d.id === $('discovery-deck').value);
  if (d) showDeckLists(d.label || 'Saved discovery deck', [{label: d.label, cards: d.cards}], discoveryNote(d));
};
$('deck-lists-btn').onclick = () => { if (watchActive()) pauseWatch(); showDeckLists('This match’s decklists', S.table?.public_open_decklists || [], watchActive() ? 'The viewer sees both hands. Each bot still uses only information its player may know; deck order stays hidden.' : 'You both know these lists. Cards in hand and deck order stay hidden.'); };

/* ---------- start ---------- */
(async function start() {
  setSpeed(S.speed);
  setMode(S.mode);
  renderSetup();
  try { const health = await api('/api/health'); watchSupported = health.watch_mode === true; } catch { /* Older native tables keep human play. */ }
  renderWatchSetup();
  try { const data = await api('/api/models'); playModels = data.models || []; } catch { modelsLoadError = true; }
  try {
    const offline = await api('/api/offline');
    const note = $('offline-art-note');
    if (offline.art_missing > 0) {
      note.textContent = `${offline.art_available} card pictures are stored on this Mac; ${offline.art_missing} cards use their name and rules instead. All card rules remain available offline.`;
      note.classList.remove('hidden');
    }
  } catch { /* Earlier local servers do not expose asset readiness. */ }
  await refreshDiscoveryDecks();
  await refreshWatchDecks();
  if (S.gameId) {
    try {
      const snap = await api('/api/table?id=' + encodeURIComponent(S.gameId));
      await accept(snap, true);
      if (snap.finished || snap.winner !== null) S.reviewShown = true;
      if (location.hash === '#discovery-gallery') { showSetup(); scrollDiscoveryGallery(); }
      else if (location.hash === '#watch') { S.experience = 'watch'; showSetup(); }
      return;
    } catch (e) {
      // A dropped local connection must not discard a still-running match.
      if (e.status === 404) { store.del('inklore-table-id'); S.gameId = null; }
      else toast(e.message);
    }
  }
  showSetup();
  if (location.hash === '#discovery-gallery') scrollDiscoveryGallery();
  if (location.hash === '#watch') { S.experience = 'watch'; renderExperienceMode(); }
})();
