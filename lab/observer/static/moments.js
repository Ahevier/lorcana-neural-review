/* Recorded public positions and checkpoint decisions. No simulations run here. */
(() => {
  'use strict';
  const memories = new Map(), pending = new Map(), cached = new Map();
  const list = value => Array.isArray(value) ? value : [];
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const object = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  const copy = value => typeof value === 'string' ? value : value == null ? '' : JSON.stringify(value);

  async function record(url) {
    const old = cached.get(url);
    if (old && Date.now() - old.at < 12000) return old.data;
    if (pending.has(url)) return pending.get(url);
    const request = get(url).then(data => { cached.set(url, {at: Date.now(), data}); return data; })
      .finally(() => pending.delete(url));
    pending.set(url, request);
    return request;
  }

  function moveName(value) {
    let text = copy(value);
    const shift = /\b(?:Duo|Combo)?\s*Shift\b/.test(text);
    text = text.replace(/\s*\((?:Cast|Shift|DuoShift|ComboShift)\s*\{.*\}\)\s*$/, '').trim();
    if (shift && /^play /i.test(text)) text = text.replace(/^play /i, 'Shift ');
    return text ? text[0].toUpperCase() + text.slice(1) : 'Not recorded';
  }

  function makeControl(label, handler, selected = false) {
    const control = button(label, handler, 'button small dark');
    control.setAttribute('aria-pressed', String(selected));
    return control;
  }

  function sourceNote(detail, requestedRun) {
    const source = detail.source_run || 'Saved experiment';
    const note = el('div', null, 'moment-source-note');
    note.append(el('span', detail.kind === 'paired_positions' ? 'Recorded paired positions' : 'Recorded game positions', 'badge training'));
    note.append(el('span', source + (source !== requestedRun ? ' · earlier experiment' : ''), 'moment-source-name'));
    if (detail.phase) note.append(el('span', String(detail.phase).replaceAll('_', ' '), 'moment-source-name'));
    return note;
  }

  function changedCard(card, frame, other) {
    if (!other) return false;
    const ix = card.display_index ?? card.slot;
    const before = list(other.board).find(c => c.player === card.player && (c.display_index ?? c.slot) === ix);
    return !before || ['card', 'name', 'damage', 'exerted', 'drying', 'strength', 'willpower', 'lore']
      .some(key => before[key] !== card[key]);
  }

  function boardCard(raw, frame, other) {
    const card = lookup({id: raw.card || raw.name, name: raw.name || raw.card});
    const wrap = el('div', null, 'moment-board-card' + (changedCard(raw, frame, other) ? ' changed' : '') + (raw.exerted ? ' exerted' : ''));
    const tile = cardTile(card, false), labels = [];
    if (raw.exerted) labels.push('exerted');
    if (raw.drying) labels.push('drying');
    if (finite(raw.damage) && raw.damage > 0) labels.push(raw.damage + ' damage');
    tile.setAttribute('aria-label', 'Read ' + (card.name || card.id) + (labels.length ? ', ' + labels.join(', ') : ', ready'));
    wrap.append(tile);
    if (finite(raw.damage) && raw.damage > 0) wrap.append(el('span', String(raw.damage), 'moment-damage'));
    const status = el('div', null, 'moment-card-status');
    status.append(el('span', raw.exerted ? 'Exerted' : 'Ready', raw.exerted ? 'is-exerted' : ''));
    if (raw.drying) status.append(el('span', 'Drying'));
    const stats = [['Strength', raw.strength], ['Willpower', raw.willpower], ['Lore', raw.lore]]
      .filter(([, value]) => finite(value));
    if (stats.length) {
      const text = el('span', stats.map(([, value]) => String(value)).join(' / '), 'moment-card-numbers');
      text.setAttribute('aria-label', stats.map(([name, value]) => `${name} ${value}`).join(', '));
      status.append(text);
    }
    if (finite(raw.under_count) && raw.under_count > 0) status.append(el('span', raw.under_count + ' underneath'));
    wrap.append(status);
    return wrap;
  }

  function publicBoard(parent, detail, frame) {
    const frames = list(detail.frames), other = frames.find(f => f !== frame);
    const table = el('section', null, 'moment-table');
    table.setAttribute('aria-label', frame.label || 'Recorded position');
    const me = frame.player ?? 0;
    [1 - me, me].forEach(player => {
      const lane = el('section', null, 'moment-lane' + (player === me ? ' own' : ' opposing'));
      const heading = el('div', null, 'moment-lane-heading'), who = player === me ? 'Player to act' : 'Opponent';
      heading.append(el('strong', who));
      const counters = el('div', null, 'moment-counters');
      const lore = list(frame.lore)[player], ink = list(frame.ink)[player];
      if (finite(lore)) counters.append(el('span', lore + ' lore', 'moment-lore'));
      if (finite(ink)) counters.append(el('span', ink + ' ink'));
      else if (ink && finite(ink.total)) counters.append(el('span', `${finite(ink.ready) ? ink.ready + ' / ' : ''}${ink.total} ink${finite(ink.ready) ? ' ready' : ''}`));
      if (player !== me && finite(frame.opponent_hand_count)) counters.append(el('span', frame.opponent_hand_count + ' cards in hand'));
      heading.append(counters);lane.append(heading);
      const cards = list(frame.board).filter(card => card.player === player), grid = el('div', null, 'moment-board-grid');
      if (!cards.length) grid.append(el('p', 'No permanents in this position.', 'moment-zone-empty'));
      cards.forEach(card => grid.append(boardCard(card, frame, other)));
      lane.append(grid);table.append(lane);
    });
    const hand = el('section', null, 'moment-hand'), heading = el('div', null, 'moment-lane-heading');
    heading.append(el('strong', 'Player’s hand'), el('span', 'Cards the acting player knows', 'subtle'));hand.append(heading);
    const grid = el('div', null, 'moment-hand-grid');
    list(frame.hand).forEach(raw => {
      const card = typeof raw === 'string' ? {id:raw,name:raw} : {id:raw.card || raw.name,name:raw.name || raw.card};
      grid.append(cardTile(card, false));
    });
    if (!grid.childNodes.length) grid.append(el('p', 'No hand identities in this saved position.', 'moment-zone-empty'));
    hand.append(grid);table.append(hand);parent.append(table);
    const legend = el('div', null, 'moment-board-legend');
    legend.append(el('span', 'Highlighted cards differ between situations'), el('span', 'Numbers: strength / willpower / lore'));
    parent.append(legend);
  }

  function allocation(parent, label, amount, cls) {
    const row = el('div', null, 'moment-allocation-row'), heading = el('div');
    heading.append(el('span', label), el('strong', finite(amount) ? pct(amount) : 'Not recorded'));
    row.append(heading);
    if (finite(amount)) {
      const track = el('div', null, 'moment-allocation-track'), fill = el('div', null, 'moment-allocation-fill ' + cls);
      fill.style.width = Math.max(0, Math.min(100, amount * 100)) + '%';track.append(fill);row.append(track);
    }
    parent.append(row);
  }

  function decisionEvidence(parent, detail, frame, memory, rerender) {
    const position = frame.id || frame.position || (list(detail.frames).indexOf(frame) === 0 ? 'A' : 'B');
    const all = list(detail.comparisons), checkpoints = [...new Set(all.map(row => row.checkpoint).filter(Boolean))];
    if (memory.checkpoint && !checkpoints.includes(memory.checkpoint)) memory.checkpoint = '';
    const box = panel('How the checkpoints handled this position', 'Search allocation shows where the look-ahead spent its effort. It is not a win rate or the network’s raw first instinct.', 'RECORDED DECISIONS', 'moment-decisions');
    const controls = el('div', null, 'moment-checkpoint-controls');
    controls.append(makeControl('Compare all', () => { memory.checkpoint = '';rerender(); }, !memory.checkpoint));
    checkpoints.forEach(checkpoint => controls.append(makeControl(checkpoint, () => {memory.checkpoint = checkpoint;rerender();}, memory.checkpoint === checkpoint)));
    box.append(controls);
    const rows = all.filter(row => String(row.position) === String(position) && (!memory.checkpoint || row.checkpoint === memory.checkpoint));
    if (!rows.length) empty(box, 'No checkpoint decision saved for this situation', 'The recorded board remains available above.');
    const grid = el('div', null, 'moment-checkpoint-grid');
    rows.forEach(row => {
      const entry = el('article', null, 'moment-checkpoint');entry.append(el('h3', row.checkpoint || 'Saved checkpoint'));
      const policy = list(row.policy), x = policy.find(p => p.group === 'X'), y = policy.find(p => p.group === 'Y');
      allocation(entry, x ? moveName(x.action) : 'Target move group X', row.search_share_x, 'target');
      allocation(entry, y ? moveName(y.action) : 'Alternative move group Y', row.search_share_y, 'alternative');
      const chosen = el('div', null, 'moment-chosen');chosen.append(el('span', 'Most frequent saved choice', 'moment-meta-label'), el('strong', moveName(row.action)));
      if (finite(row.search_samples)) chosen.append(el('span', fmt(row.search_samples) + ' saved searches', 'subtle'));
      entry.append(chosen);
      if (finite(row.prior)) entry.append(el('p', 'Network prior: ' + pct(row.prior), 'subtle'));
      if (finite(row.visits)) entry.append(el('p', 'Recorded visits: ' + fmt(row.visits), 'subtle'));
      if (row.note) entry.append(el('p', copy(row.note), 'moment-evidence-note'));
      const choices = list(row.chosen_actions);
      if (choices.length > 1) {
        const more = el('details');more.append(el('summary', 'All saved choices'));
        choices.forEach(choice => more.append(el('p', `${moveName(choice.action)}${finite(choice.count) ? ' · ' + choice.count + ' searches' : ''}`)));
        entry.append(more);
      }
      grid.append(entry);
    });
    box.append(grid);parent.append(box);
  }

  function showDetail(parent, detail, memory, requestedRun) {
    parent.replaceChildren();
    const box = panel(detail.title || 'Recorded learning moment', detail.description || 'Inspect a saved position and the recorded choices of different checkpoints.', 'WATCH A DECISION', 'moment-viewer');
    box.append(sourceNote(detail, requestedRun));
    const fact = detail.fact || list(detail.frames)[0]?.note;
    if (fact) {const note = el('div', null, 'moment-fact');note.append(el('strong', 'What changes between the situations'), el('p', copy(fact)));box.append(note);}
    const frames = list(detail.frames);
    if (!frames.some(frame => String(frame.id || frame.label) === memory.frame)) memory.frame = String(frames[0]?.id || frames[0]?.label || 'A');
    const frame = frames.find(f => String(f.id || f.label) === memory.frame) || frames[0];
    const controls = el('div', null, 'moment-frame-controls');
    frames.forEach((f, i) => {
      const key = String(f.id || f.label || i), label = detail.kind === 'paired_positions' ? 'Situation ' + (f.id || String.fromCharCode(65 + i)) : f.label || 'Step ' + (i + 1);
      controls.append(makeControl(label, () => {memory.frame = key;showDetail(parent, detail, memory, requestedRun);}, f === frame));
    });
    if (frame && finite(frame.turn)) controls.append(el('span', 'Turn ' + frame.turn, 'moment-turn'));
    box.append(controls);
    if (detail.kind === 'paired_positions') box.append(el('p', 'Two saved situations, not consecutive turns. Switch between them to inspect the changed fact.', 'moment-pair-caption'));
    if (frame) publicBoard(box, detail, frame);else empty(box, 'No public board was saved', 'Only the recorded decision evidence can be shown.');
    parent.append(box);
    if (frame) decisionEvidence(parent, detail, frame, memory, () => showDetail(parent, detail, memory, requestedRun));
    const evidence = panel('Read the evidence', null, 'SOURCE RECORDS', 'moment-records');
    if (detail.expect) evidence.append(el('p', copy(detail.expect), 'subtle'));
    const limitations = list(detail.limitations);
    if (limitations.length) {const notes = el('ul', null, 'moment-limitations');limitations.forEach(note => notes.append(el('li', copy(note))));evidence.append(notes);}
    const sources = list(detail.sources);
    if (sources.length) {
      const more = el('details');more.append(el('summary', 'Exact saved record locations'));
      sources.forEach(source => more.append(el('p', typeof source === 'string' ? source : [source.label, source.path || source.file || source.source].filter(Boolean).join(': '), 'moment-source-path')));evidence.append(more);
    }
    parent.append(evidence);
  }

  window.renderLearningMoments = function(parent, runId) {
    const requestedRun = runId || (typeof state !== 'undefined' ? state.run : '');
    const memory = memories.get(requestedRun) || {moment: '', frame: 'A', checkpoint: ''};memories.set(requestedRun, memory);
    const mount = el('div', null, 'moments-explorer');parent.append(mount);
    const selection = panel('Watch a learning moment', 'Saved public positions let you compare what the bot did across checkpoints.', 'GAME EVIDENCE', 'moment-selection');
    const body = el('div', null, 'moment-content');mount.append(selection, body);
    empty(body, 'Reading recorded positions…', 'No new games or search jobs are started.');
    let requestNumber = 0;

    async function selectMoment(id) {
      memory.moment = id;const version = ++requestNumber;
      body.replaceChildren();empty(body, 'Opening the saved position…', 'Reading the board and recorded search choices.');
      try {
        const detail = await record('/api/moment?id=' + encodeURIComponent(id));
        if (!mount.isConnected || version !== requestNumber) return;
        showDetail(body, detail, memory, requestedRun);
      } catch(error) {
        if (!mount.isConnected || version !== requestNumber) return;
        body.replaceChildren();empty(body, 'This position could not be opened', error.message || 'The saved record is temporarily unavailable.');
        body.append(button('Try again', () => selectMoment(id), 'button small dark'));
      }
    }

    record('/api/moments?run=' + encodeURIComponent(requestedRun)).then(index => {
      if (!mount.isConnected) return;
      const moments = list(index.moments);
      if (!moments.length) {
        body.replaceChildren();empty(body, 'No saved learning moments available yet', 'A replay requires an actual recorded public position and decision.');
        list(index.notes).forEach(note => selection.append(el('p', copy(note), 'subtle')));return;
      }
      if (!moments.some(moment => moment.id === memory.moment)) memory.moment = moments[0].id;
      const label = el('label', 'Recorded example', 'moment-picker-label'), picker = el('select');
      moments.forEach(moment => {const option = el('option', (moment.title || moment.id) + (moment.family ? ' · ' + String(moment.family).replaceAll('_',' ') : ''));option.value = moment.id;picker.append(option);});
      picker.value = memory.moment;picker.addEventListener('change', () => selectMoment(picker.value));label.append(picker);selection.append(label);
      list(index.notes).forEach(note => selection.append(el('p', copy(note), 'moment-index-note')));
      selectMoment(memory.moment);
    }).catch(error => {
      if (!mount.isConnected) return;
      body.replaceChildren();empty(body, 'Saved positions are temporarily unavailable', error.message || 'Try refreshing the dashboard.');
    });
    return mount;
  };
})();
