/* Current coherent-deck training: recorded progress and replay evidence only. */
(() => {
  'use strict';
  const memories = new Map(), cache = new Map();
  const list = v => Array.isArray(v) ? v : [];
  const obj = v => v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  const num = v => typeof v === 'number' && Number.isFinite(v);
  const text = v => typeof v === 'string' ? v : v == null ? '' : JSON.stringify(v);
  const evidenceNames = {observed_sequence: 'Observed in a real game', changed_decision: 'Choice changed after training', validated: 'Supported improvement', recognition_improved: 'Raw finish recognition improved', recognition_regressed: 'Raw finish recognition regressed'};

  async function read(url) {
    const old = cache.get(url);
    if (old && Date.now() - old.at < 12000) return old.data;
    const data = await get(url);
    cache.set(url, {at: Date.now(), data});
    return data;
  }

  function moveLabel(value) {
    let label = text(value), shift = /\b(?:Duo|Combo)?\s*Shift\b/.test(label);
    const mulligan = /^mulligan mask ([01]+)$/i.exec(label);
    if (mulligan) {const count = [...mulligan[1]].filter(c => c === '1').length;return count ? 'Replace ' + count + ' opening card' + (count === 1 ? '' : 's') : 'Keep the opening hand';}
    label = label.replace(/\s*\((?:Cast|Shift|DuoShift|ComboShift)\s*\{.*\}\)\s*$/, '').trim();
    if (shift && /^play /i.test(label)) label = label.replace(/^play /i, 'Shift ');
    return label ? label[0].toUpperCase() + label.slice(1) : 'Move not recorded';
  }

  function memory(run) {
    if (!memories.has(run)) memories.set(run, {selected: new URL(location.href).searchParams.get('moment') || '', frame: 0, playing: false});
    return memories.get(run);
  }

  function evidence(value) {
    return badge(evidenceNames[value] || 'Observed in a real game', value === 'changed_decision' || value === 'validated' ? 'training' : 'neutral');
  }

  function openMoment(id) {
    const m = memory(state.run);m.selected = id;m.frame = 0;m.playing = false;
    switchTab('watch');
    const url = new URL(location.href);url.searchParams.set('moment', id);history.replaceState(null, '', url);
  }

  function reportLink(transfer) {
    const link = el('a', 'Read the morning report', 'button light');
    link.href = transfer.report_url || '/api/run-report?id=' + encodeURIComponent(transfer.run_id);
    link.target = '_blank';link.rel = 'noopener noreferrer';
    return link;
  }

  function header(parent, detail, title, description) {
    const t = detail.transfer, head = el('header', null, 'transfer-hero');
    const copy = el('div');copy.append(el('span', 'TONIGHT’S COHERENT-DECK TEST', 'eyebrow'), el('h1', title), el('p', description));
    const side = el('div', null, 'transfer-hero-side');
    side.append(badge('Fixed-deck learning', 'training'), el('p', 'Training ends ' + date(t.training_deadline), 'subtle'), el('p', 'Final checks by ' + date(t.deadline), 'subtle'), reportLink(t));
    head.append(copy, side);parent.append(head);
  }

  function fact(label, value, note) {
    const box = el('div', null, 'transfer-fact');box.append(el('span', label), el('strong', value), el('small', note));return box;
  }

  function laneCard(lane) {
    const card = el('article', null, 'transfer-lane'), p = obj(lane.progress), proc = obj(lane.process);
    const top = el('div', null, 'transfer-lane-top');
    top.append(el('h3', lane.name || lane.id || 'Training lane'), badge(proc.state === 'running' ? 'Working' : proc.state === 'not_running' ? 'No worker observed' : 'Status unverified', proc.state === 'running' ? 'training' : 'neutral'));
    card.append(top, el('p', lane.stage_label || words(lane.stage), 'transfer-stage'));
    const gen = p.current_generation ?? p.completed_generations;
    const completed = p.current_games_completed, planned = p.current_games_planned;
    const amount = el('div', null, 'transfer-lane-amount');
    amount.append(el('strong', num(completed) ? fmt(completed) : '—'), el('span', num(planned) ? 'of ' + fmt(planned) + ' games in generation ' + fmt(gen) : 'Current-game progress not published'));
    card.append(amount);
    if (num(completed) && num(planned) && planned > 0) {
      const progress = el('progress');progress.max = planned;progress.value = Math.min(completed, planned);progress.setAttribute('aria-label', (lane.name || lane.id) + ' current generation games');card.append(progress);
    }
    const stats = el('dl', null, 'transfer-lane-facts');
    const gamesCompleted = num(p.games_completed_total) ? p.games_completed_total + (num(gen) && num(p.completed_generations) && gen > p.completed_generations && num(completed) ? completed : 0) : null;
    [['Generations learned', p.completed_generations], ['Completed games', gamesCompleted], ['Decisions studied', p.decisions_total]].forEach(([label, value]) => {stats.append(el('dt', label), el('dd', num(value) ? fmt(value) : 'Awaiting record'));});
    card.append(stats);
    if (num(p.selfplay_games_per_hour) && p.selfplay_games_per_hour > 0) {
      const remaining = num(completed) && num(planned) ? Math.max(0, planned - completed) / p.selfplay_games_per_hour * 60 : null;
      card.append(el('p', fmt(Math.round(p.selfplay_games_per_hour)) + ' games/hour' + (remaining !== null ? ' · about ' + Math.ceil(remaining) + ' minutes remaining in this generation' : ''), 'subtle'));
    }
    const footer = el('div', null, 'transfer-lane-footer');
    footer.append(el('span', (lane.branch || 'Original') + ' branch' + (num(lane.learning_rate) ? ' · learning rate ' + lane.learning_rate : '')));
    const method = /remote|ssh|air/i.test(proc.method || '') ? 'Air worker observed' : 'Local worker checked';
    footer.append(el('span', proc.verified_at ? method + ' ' + date(proc.verified_at) : 'A saved heartbeat alone does not verify a live worker.'));
    card.append(footer);return card;
  }

  function lanes(parent, transfer) {
    const one = list(transfer.lanes).length === 1;
    const box = panel(one ? 'The Air is training its next challenger' : 'Two independent learners', one ? 'The accepted Air G8 stays frozen while a challenger practices on fresh coherent-deck games.' : 'Each Mac starts from the same checkpoint, uses different deals, and keeps its own learning history.', 'LIVE WORK');
    const grid = el('div', null, 'transfer-lanes');list(transfer.lanes).forEach(lane => grid.append(laneCard(lane)));
    if (!grid.children.length) empty(grid, 'Waiting for lane records', 'The dashboard will show the next observed status from each Mac.');
    box.append(grid);parent.append(box);
  }

  function experiment(parent, transfer) {
    const grid = el('div', null, 'transfer-experiment');
    const training = panel('Practice with coherent plans', 'Both players draw from the same source deck bank. Color pairs receive equal practice; a family is sampled before a particular list.', '12 TRAINING PAIRS');
    const heldout = panel('Three-pair matchups', 'Final games pair these existing decks against decks from the training field, then swap pilot assignments. These results cannot change training.', 'FINAL MIXED-DECK CHECK');
    const pairs = list(transfer.pairs);
    for (const [box, split] of [[training, 'training'], [heldout, 'held_out']]) {
      const wrap = el('div', null, 'transfer-pairs');
      pairs.filter(p => p.split === split).forEach(p => {
        const row = el('div', null, 'transfer-pair');row.append(inkChips(p.inks), el('span', fmt(p.decks) + ' source decks'));
        wrap.append(row);
      });box.append(wrap);
    }
    heldout.append(el('p', fmt(transfer.final?.per_withheld_pair) + ' games per pair where each candidate plays that pair.', 'transfer-note'));
    heldout.append(el('p', transfer.final_control_planned ? 'The accepted challenger and starting Air G8 will pilot identical withheld decks against the same frozen Air G8 opponent. Their paired difference measures transfer; these results never select or train the challenger.' : 'The balanced final score measures overall playing strength across both assignments. Generalization to these pairs remains unisolated. Building new decks is a separate experiment.', 'transfer-note'));
    grid.append(training, heldout);parent.append(grid);
  }

  function checks(parent, detail) {
    const t = detail.transfer, box = panel('Is practice changing playing strength?', 'New and accepted checkpoints get equal thinking time, fresh deals and balanced seats. Training-side checks can select a checkpoint; final tests only report results.', 'MEASURED PROGRESS');
    const prepared = list(t.lanes).flatMap(lane => list(lane.checks).map(c => {
      const r = c.phase === 'held_out' ? {...c, name: t.final_control_planned ? (/control/.test(c.name) ? 'Starting Air G8 control on withheld decks' : 'Accepted checkpoint on withheld decks') : 'Final mixed-deck comparison (both deck assignments)'} : c;
      const source = text(c.opponent), reference = source.includes('/models/air-g8/') ? 'Air G8' : source.endsWith('assets/net-010.json') ? 'A005' : source.includes('/recovery/') ? 'recovery ' + source.split('/').pop() : source.split('/').pop() || 'accepted checkpoint';
      return {...r, lane: lane.name || lane.id, series: (lane.name || lane.id) + ' · ' + (r.phase === 'held_out' ? 'balanced mixed-deck final vs ' + reference : 'vs ' + reference), x: r.generation};
    }));
    const rows = prepared;
    if (rows.length) {
      chart(box, rows, {xLabel: 'Learning generation'});
      table(box, ['Learner', 'Check', 'Games', 'Score', 'Interval', 'Accepted?'], prepared.map(c => [c.lane, c.name, fmt(c.games), pct(c.score), interval(c), c.accepted === true ? 'Yes' : c.accepted === false ? 'No' : 'Reporting only']));
    } else empty(box, 'The first strength check is still ahead', 'The first comparison follows two completed learning generations. Games played and lower training losses do not by themselves establish stronger play.');
    if (!t.final_control_planned && prepared.some(c => c.phase === 'held_out')) box.append(el('p', 'The final comparison uses both deck assignments, balancing their strength. It supports overall pilot improvement on this mixed deck test; generalization to the withheld pairs is not isolated.', 'transfer-note'));
    parent.append(box);
    const controls = list(t.fixed_opponent_controls);
    if (controls.length) {
      const transfer = panel('Did the improvement transfer?', 'The accepted challenger and starting Air G8 pilot identical withheld decks against the same frozen Air G8 opponent. The paired change separates pilot improvement from deck strength.', 'FIXED-OPPONENT TRANSFER');
      const signed = v => num(v) ? (v >= 0 ? '+' : '') + v.toFixed(1) + ' pp' : 'Not recorded';
      const values = controls.flatMap(c => [{pair:'All three withheld pairs', ...c}, ...Object.entries(obj(c.by_ink_pair)).map(([pair,r]) => ({pair,...r}))]);
      table(transfer, ['Deck pair','Games each','Change from starting Air G8','95% paired interval'], values.map(r => [r.pair,fmt(r.games_each),signed(r.change_pp),list(r.interval95_pp).map(signed).join(' to ')]));
      parent.append(transfer);
    }
    const rawPairs = list(t.lanes).flatMap(lane => list(lane.checks).filter(c => c.phase === 'held_out').flatMap(c => Object.entries(obj(c.candidate_plays_withheld?.by_ink_pair)).map(([pair, row]) => ({...row, interval: row.interval || [row.lower, row.upper], lane: lane.name || lane.id, pair}))));
    if (rawPairs.length) {
      const raw = panel('Deck-versus-field win rates', 'Fixed-opponent baseline: see follow-up controls. These raw matchup rates combine deck strength and pilot behavior; they do not isolate learning on an individual color pair.', 'DESCRIPTIVE MATCHUPS');
      table(raw, ['Learner', 'Deck pair', 'Games', 'Win rate', 'Interval'], rawPairs.map(r => [r.lane, r.pair, fmt(r.games), pct(r.score), interval(r)]));
      raw.append(el('p', 'For these filtered matchups, 50% is not a learning baseline. A rate below 50% does not establish regression, and a rate above 50% does not establish learning.', 'transfer-note'));parent.append(raw);
    }
  }

  function decisions(parent, transfer) {
    const entries = list(transfer.lanes).flatMap(lane => list(lane.decisions).map(d => ({...d, lane: lane.name || lane.id})));
    const box = panel('How the plan responds', 'A clear regression or two unsuccessful checks triggers one rollback and a lower learning rate. An unsuccessful recovery stops that branch.', 'ADAPTIVE SUPERVISION');
    if (!entries.length) empty(box, 'No recovery has been triggered', 'The supervisor is waiting for enough measured checks to act.');
    else {
      const journal = el('ol', null, 'transfer-decisions');
      entries.forEach(d => {const row = el('li');row.append(el('span', d.lane + ' · ' + date(d.at), 'subtle'), el('strong', words(d.action)), el('p', d.reason || d.explanation || 'See the saved decision record.'));journal.append(row);});box.append(journal);
    }
    parent.append(box);
  }

  function examplePreview(parent, detail) {
    const box = panel('See what happened on the table', 'Replay actual positions and card sequences. Comparisons show whether the starting and later checkpoints choose differently on the same position.', 'CONCEPT NOTEBOOK');
    const body = el('div', null, 'transfer-examples');box.append(body);
    empty(body, 'Reading real game examples…', 'Only saved games from this experiment belong here.');
    const actions = el('div', null, 'transfer-actions');actions.append(button('Watch real examples', () => switchTab('watch'), 'button dark'), reportLink(detail.transfer));box.append(actions);parent.append(box);
    read('/api/moments?run=' + encodeURIComponent(detail.run.id)).then(index => {
      if (!body.isConnected) return;body.replaceChildren();
      const examples = list(index.moments);
      if (!examples.length) {empty(body, 'Current-run examples are being prepared', 'Completed training games are being replayed and checked. Examples appear as they are exported.');return;}
      examples.slice(0, 3).forEach(row => {
        const item = el('article', null, 'transfer-example');item.append(evidence(row.status), el('h3', row.title || words(row.concept || row.family)), el('p', row.summary || row.description || 'Inspect the recorded setup, action and resulting position.'));
        const source = obj(row.source);const cards = el('div', null, 'transfer-preview-cards');list(row.cards).slice(0, 3).forEach(c => cards.append(cardTile(typeof c === 'string' ? {id: c, name: c} : c, false)));if (cards.children.length) item.append(cards);
        item.append(el('span', [source.lane, num(source.generation) ? 'generation ' + source.generation : '', num(source.game) ? 'game ' + source.game : ''].filter(Boolean).join(' · '), 'subtle'));
        item.append(button('Replay this example', () => openMoment(row.id), 'button small dark'));body.append(item);
      });
    }).catch(error => {if (body.isConnected) {body.replaceChildren();empty(body, 'Examples are temporarily unavailable', error.message);}});
  }

  function overview(parent, detail) {
    const t = detail.transfer;
    header(parent, detail, 'Learning to play a plan.', list(t.lanes).length === 1 ? 'Follow the Air G8 challenger practising coherent decks, testing its progress, and leaving a record of its decisions.' : 'Follow two neural players practising coherent decks, testing their progress, and leaving a record of their decisions.');
    const facts = el('div', null, 'transfer-facts');
    facts.append(fact('Practice deck bank', fmt(t.training_decks), 'Existing coherent source lists'), fact('Search per training move', fmt(t.training_sims), 'Simulations generating the lessons'), fact('Strength-check thinking', fmt(t.match_sims), 'Equal budget for both checkpoints'));
    parent.append(facts);lanes(parent, t);examplePreview(parent, detail);checks(parent, detail);experiment(parent, t);decisions(parent, t);
  }

  function learning(parent, detail) {
    header(parent, detail, 'Follow the evidence for learning.', 'Playing strength, fitting the training targets, and behaving differently are separate observations. Each keeps its own evidence.');
    checks(parent, detail);
    const grid = el('div', null, 'transfer-loss-grid');
    for (const lane of list(detail.transfer.lanes)) {
      const box = panel((lane.name || lane.id) + ' · training targets', 'Reserved decisions from the training pairs measure fit to the saved targets. These are separate from the final three-pair test; match checks measure playing strength.', 'FIT TO RECORDED LESSONS');
      const values = list(lane.losses);
      if (!values.length) empty(box, 'Waiting for a learned checkpoint', 'Loss before and after training appears after a generation finishes.');
      else {
        chart(box, values.flatMap(r => [{...r, x: r.generation, loss: r.policy_loss_before, series: 'Policy loss before'}, {...r, x: r.generation, loss: r.policy_loss_after, series: 'Policy loss after'}]), {xLabel: 'Generation', score: false, field: 'loss', height: 220});
        box.append(el('p', 'Each generation has its own reserved replay window. Compare before and after within a row; changes between generations also reflect the positions sampled.', 'subtle'));
        table(box, ['Generation', 'Policy before → after', 'Value before → after'], values.map(r => [r.generation, [r.policy_loss_before, r.policy_loss_after].map(v => num(v) ? v.toFixed(4) : '—').join(' → '), [r.value_loss_before, r.value_loss_after].map(v => num(v) ? v.toFixed(4) : '—').join(' → ')]));
      }grid.append(box);
    }parent.append(grid);examplePreview(parent, detail);decisions(parent, detail.transfer);experiment(parent, detail.transfer);
  }

  function cardKey(c) {return (c.player ?? '') + ':' + (c.entity ?? c.slot ?? c.display_index ?? c.name ?? c.card);}

  function replayBoard(parent, frame, previous, action) {
    const me = frame.player ?? 0, board = el('div', null, 'transfer-replay-board');
    const prior = new Map(list(previous?.board).map(c => [cardKey(c), c]));
    [1 - me, me].forEach(seat => {
      const lane = el('section', null, 'transfer-board-lane' + (seat === me ? ' own' : ''));
      const p = list(frame.players).find(p => p.player === seat) || {}, lore = p.lore ?? list(frame.lore)[seat], ink = obj(list(frame.ink)[seat]);
      const head = el('div', null, 'transfer-board-heading');head.append(el('h3', seat === me ? 'Recorded player' : 'Opponent'));
      head.append(el('span', [num(lore) ? lore + ' lore' : '', num(p.ink_ready ?? ink.ready) ? (p.ink_ready ?? ink.ready) + '/' + (p.ink_total ?? ink.total ?? '?') + ' ink ready' : '', num(p.hand_count) ? p.hand_count + ' cards in hand' : ''].filter(Boolean).join(' · ')));
      lane.append(head);const cards = el('div', null, 'transfer-board-cards');
      const boardCards = list(frame.board).filter(c => c.player === seat);
      boardCards.forEach(c => {
        const old = prior.get(cardKey(c)), changed = !!previous && (!old || ['card', 'name', 'damage', 'exerted', 'drying', 'strength', 'willpower', 'lore', 'under_count'].some(k => old[k] !== c[k]));
        const name = c.name || c.card, raw = {id: c.id || c.card || name, name};
        const wrap = el('div', null, 'transfer-replay-card' + (changed ? ' changed' : '') + (c.exerted ? ' exerted' : ''));
        wrap.append(cardTile(raw, false));
        if (num(c.damage) && c.damage > 0) wrap.append(el('span', c.damage + ' damage', 'transfer-damage'));
        const tags = el('div', null, 'transfer-card-state');tags.append(el('span', c.exerted === true ? 'Exerted' : c.exerted === false ? 'Ready' : 'State not recorded'));
        if (c.drying) tags.append(el('span', 'Drying'));
        if (num(c.under_count) && c.under_count) tags.append(el('span', c.under_count + ' underneath'));
        const stats = [c.strength, c.willpower, c.lore];if (stats.every(num)) tags.append(el('span', stats.join(' / '), 'transfer-card-stats'));
        wrap.append(tags);cards.append(wrap);
      });
      if (!boardCards.length) empty(cards, 'No permanents in play', 'This is the recorded board at this step.');
      lane.append(cards);board.append(lane);
    });
    const hand = el('section', null, 'transfer-replay-hand');hand.append(el('h3', 'Visible hand'));
    const cards = el('div', null, 'transfer-hand-cards');
    list(frame.hand).forEach(c => cards.append(cardTile(typeof c === 'string' ? {name: c, id: c} : {id: c.id || c.card || c.name, name: c.name || c.card}, false)));
    if (!cards.children.length) cards.append(el('p', 'No visible hand cards in this recorded frame.', 'subtle'));
    hand.append(cards, el('p', 'Opponent hidden cards stay hidden. Highlights mark changes from the previous replay step.', 'subtle'));board.append(hand);parent.append(board);
  }

  function comparisonBox(parent, detail) {
    if (['deck-transfer-20261126','air-deck-discovery-20261127'].includes(detail.source_run) && !detail.comparison?.available) {const queued=detail.source_run==='air-deck-discovery-20261127',box=panel('A frozen pilot played this deck',queued?'This replay records an actual candidate deck sequence under the accepted Air checkpoint. Deck selection changes lists; no neural weights change during this phase.':'This replay records deck behavior under a fixed trained checkpoint. The corrected controls in the Learning view measure earlier neural learning. No neural weights change during this deck search.','DECK BEHAVIOR');box.append(button(queued?'See fresh deck comparisons':'See the learning controls',()=>switchTab('learning'),'button light'));parent.append(box);return;}
    const comparisons = list(detail.comparisons).length ? detail.comparisons : detail.comparison?.available === true ? [detail.comparison] : [];
    const box = panel('What changed after training?', 'Both checkpoints are asked to choose in the same saved position, with the recorded search settings.', 'CHECKPOINT COMPARISON');
    if (!comparisons.length) empty(box, 'A checkpoint comparison is not available yet', detail.comparison?.reason || 'The replay shows an observed sequence. It does not yet establish that training taught this concept.');
    comparisons.forEach(c => {
      if(c.interpretation)box.append(el('p',c.interpretation,'transfer-note'));
      const base = obj(c.baseline), later = obj(c.candidate), grid = el('div', null, 'transfer-choices');
      [[base, 'Starting checkpoint'], [later, 'Later checkpoint']].forEach(([who, title]) => {
        const choice = el('article');choice.append(el('span', title, 'small-label'), el('h3', who.checkpoint || 'Recorded checkpoint'), el('strong', moveLabel(who.move || who.action), 'transfer-choice'));
        if (num(who.probability ?? who.prob)) choice.append(el('span', pct(who.probability ?? who.prob) + ' recorded search share', 'subtle'));
        const moves = list(who.top_moves).slice(0, 3);
        if (moves.length) {
          const options = el('ol', null, 'transfer-search-moves');
          moves.forEach(move => {const row = el('li');row.append(el('span', moveLabel(move.label || move.action)), el('strong', num(move.share) ? pct(move.share) : num(move.visits) ? move.visits + ' visits' : ''));options.append(row);});
          choice.append(options);
        }
        grid.append(choice);
      });
      if (c.source_recorded_action) box.append(el('p', 'Original game move: ' + moveLabel(c.source_recorded_action), 'transfer-note'));
      box.append(grid, el('p', c.changed === true ? 'The checkpoints chose different moves here.' : c.changed === false ? 'Both checkpoints chose the same move here.' : 'Choice-change status has not been recorded.', 'transfer-note'));
      if (typeof c.repeat_stable === 'boolean') box.append(el('p', c.repeat_stable ? 'The chosen moves were stable on a second search seed.' : 'At least one checkpoint changed its choice on a second search seed; this example has search variability.', 'transfer-note'));
      if (c.repeat?.baseline && c.repeat?.candidate) table(box, ['Repeat search', 'Recorded choice'], [['Starting checkpoint', moveLabel(c.repeat.baseline.action || c.repeat.baseline.label)], ['Later checkpoint', moveLabel(c.repeat.candidate.action || c.repeat.candidate.label)]]);
      box.append(el('p', [num(c.simulations) ? c.simulations + ' simulations each' : '', num(c.cpuct) ? 'cpuct ' + c.cpuct : '', c.noise === false ? 'no exploration noise' : '', num(c.position_ply) ? 'decision ' + c.position_ply : ''].filter(Boolean).join(' · '), 'subtle'));
    });
    const adv = obj(detail.advantage);
    if (detail.source_run === 'meta-learning-repair-20261127' && adv.supported === true) {
      box.append(el('p', 'The paired continuation outcomes support the candidate action in this position. The source-game timeline above remains separate from those alternative continuations.', 'transfer-note'));
      table(box, ['Continuation evidence', 'Measured result'], [
        ['G8 action', pct(adv.baseline_score)], ['Candidate action', pct(adv.candidate_score)],
        ['Paired difference', num(adv.difference) ? (adv.difference >= 0 ? '+' : '') + (100 * adv.difference).toFixed(1) + ' points' : '—'],
        ['Family-adjusted interval', list(adv.interval95).map(v => (100 * v).toFixed(1)).join(' to ') + ' points'],
        ['Completed pairs', fmt(adv.paired_deals)]
      ]);
    } else box.append(el('p', 'A changed choice is evidence of a policy change. Establishing that it is a better choice requires an outcome or intervention comparison.', 'transfer-note'));
    parent.append(box);
  }

  function showReplay(parent, detail, m) {
    parent.replaceChildren();const frames = list(detail.frames), actions = list(detail.actions);
    const focusPly = detail.focus_ply ?? detail.source?.focus_ply ?? detail.comparison?.position_ply;
    const frameAt = ply => {const index = frames.findIndex(f => f.ply === ply);return index >= 0 ? index : Math.max(0, Math.min(num(ply) ? ply : 0, frames.length - 1));};
    const focus = frameAt(focusPly), setup = frameAt(detail.setup_ply ?? Math.max(0, (focusPly ?? 0) - 2)), result = frameAt((detail.effect_ply ?? focusPly ?? 0) + 1);
    const clipStart = Math.max(0, Math.min(setup, focus)), clipEnd = Math.min(frames.length - 1, Math.max(focus + 4, result + 2));
    if (m.lastMoment !== detail.id) {m.frame = clipStart;m.fullGame = false;m.lastMoment = detail.id;}
    m.frame = Math.max(0, Math.min(m.frame, frames.length - 1));
    const box = panel(detail.title || 'Recorded concept example', detail.summary || detail.description || 'Step through the recorded setup, decision and resulting position.', 'REAL GAME REPLAY');
    const source = obj(detail.source), line = el('div', null, 'transfer-source');
    line.append(evidence(detail.status), el('span', [source.lane, num(source.generation) ? 'source generation ' + source.generation : '', source.replay_verified === true ? 'engine replay verified' : 'verification status not recorded'].filter(Boolean).join(' · ')));
    const provenance = el('div', null, 'transfer-provenance-line');
    if (source.played_checkpoint) provenance.append(el('span', 'Game played by ' + source.played_checkpoint));
    if (source.compared_checkpoint) provenance.append(el('span', 'Compared with ' + source.compared_checkpoint));
    if (typeof detail.outcome?.won === 'boolean') provenance.append(el('span', detail.outcome.won ? 'Recorded player won' : 'Recorded player lost'));
    if (provenance.children.length) line.append(provenance);
    box.append(line);
    const facts = list(detail.facts);
    if (facts.length) {const note = el('div', null, 'transfer-situation-facts');note.append(el('strong', 'What to notice'));const rows = el('ul');facts.forEach(f => rows.append(el('li', text(f))));note.append(rows);box.append(note);}
    if (detail.explanation && detail.explanation !== detail.summary) box.append(el('p', detail.explanation, 'transfer-note'));
    if (!frames.length) {empty(box, 'No board frames were recorded', 'The source record may still contain the action evidence.');parent.append(box);comparisonBox(parent, detail);return;}
    const jump = el('div', null, 'transfer-replay-jumps');
    const recordedWindow = detail.replay_scope === 'recorded_decision_window';
    const mode = button(m.fullGame ? 'Show concept clip' : recordedWindow ? 'Explore recorded window' : 'Explore full game', () => {m.fullGame = !m.fullGame;m.playing = false;change(m.fullGame ? 0 : clipStart);}, 'button small light');
    jump.append(button('Setup', () => {m.playing = false;change(setup);}, 'button small light'), button('Key decision', () => {m.playing = false;change(focus);}, 'button small dark'), button(recordedWindow ? 'See later source position' : detail.recognition?.scope === 'RAW_NETWORK_NO_SEARCH' ? 'See source-game result' : 'See result', () => {m.playing = false;change(result);}, 'button small light'), mode);box.append(jump);
    const controls = el('div', null, 'transfer-play-controls'), previous = button('← Previous', () => change(m.frame - 1), 'button light'), play = button(m.playing ? 'Pause' : '▶ Play sequence', () => {m.playing = !m.playing;syncPlay();}, 'button dark'), next = button('Next →', () => change(m.frame + 1), 'button light');
    const sliderLabel = el('label', null, 'transfer-slider-label'), caption = el('span');
    const slider = el('input');slider.type = 'range';slider.min = String(m.fullGame ? 0 : clipStart);slider.max = String(m.fullGame ? frames.length - 1 : clipEnd);slider.step = '1';slider.value = String(m.frame);slider.setAttribute('aria-label', 'Replay step');
    slider.addEventListener('input', () => {m.playing = false;change(Number(slider.value));});sliderLabel.append(caption, slider);
    controls.append(previous, play, next, sliderLabel);box.append(controls);
    const actionLine = el('div', null, 'transfer-current-action');actionLine.setAttribute('aria-live', 'polite');
    const board = el('div');box.append(actionLine, board);parent.append(box);
    const sequence = panel('The recorded sequence', 'Select a move to jump to its resulting position.', 'STEP BY STEP');
    const steps = el('ol', null, 'transfer-replay-steps');
    actions.forEach((a, i) => {
      const row = el('li'), target = num(a.after_frame) ? a.after_frame : Math.min(i + 1, frames.length - 1);
      row.append(button((num(a.ply) ? 'Decision ' + (a.ply + 1) + ' · ' : '') + moveLabel(a.label || a.description || words(a.kind)), () => {m.playing = false;change(target);}, 'transfer-step'));
      steps.append(row);
    });
    if (!actions.length) empty(sequence, 'Action labels have not been published', 'You can still inspect the chronological board frames.');else sequence.append(steps);
    parent.append(sequence);comparisonBox(parent, detail);
    const sources = panel('Where this example comes from', 'This evidence belongs to one recorded position and its continuations. It does not establish general mastery of a concept.', 'SOURCE AND LIMITS');
    table(sources, ['Record', 'Value'], Object.entries(source).filter(([k]) => ['lane', 'generation', 'game', 'focus_ply', 'played_checkpoint', 'compared_checkpoint', 'played_model_sha256', 'model_sha256', 'record_sha256', 'task_sha256', 'replay_verified'].includes(k)).map(([k, v]) => [words(k), text(v)]));
    const limitations = list(detail.limitations);if (limitations.length) {const notes = el('ul');limitations.forEach(v => notes.append(el('li', text(v))));sources.append(notes);}parent.append(sources);
    let timer = null;
    function syncPlay() {
      clearInterval(timer);timer = null;
      play.textContent = m.playing ? 'Pause' : '▶ Play sequence';
      play.setAttribute('aria-pressed', String(m.playing));
      if (m.playing) {
        if (m.frame >= (m.fullGame ? frames.length - 1 : clipEnd)) m.frame = m.fullGame ? 0 : clipStart;
        draw();timer = setInterval(() => {
          if (!box.isConnected) {clearInterval(timer);return;}
          if (m.frame >= (m.fullGame ? frames.length - 1 : clipEnd)) {m.playing = false;syncPlay();return;}
          m.frame++;draw();
        }, 1800);
      }
    }
    function change(index) {m.frame = Math.max(m.fullGame ? 0 : clipStart, Math.min(index, m.fullGame ? frames.length - 1 : clipEnd));draw();if (!m.playing) syncPlay();}
    function draw() {
      const f = frames[m.frame], action = actions.find(a => a.after_frame === m.frame || a.after_frame === f.id) || actions[m.frame - 1];
      const start = m.fullGame ? 0 : clipStart, end = m.fullGame ? frames.length - 1 : clipEnd;
      slider.min = String(start);slider.max = String(end);slider.value = String(m.frame);caption.textContent = (m.fullGame ? recordedWindow ? 'Recorded window' : 'Full game' : 'Concept clip') + ' · step ' + (m.frame - start + 1) + ' of ' + (end - start + 1) + (num(f.turn) ? ' · turn ' + f.turn : '');
      mode.textContent = m.fullGame ? 'Show concept clip' : recordedWindow ? 'Explore recorded window' : 'Explore full game';
      previous.disabled = m.frame === start;next.disabled = m.frame === end;
      [...steps.children].forEach((node, i) => {const target = num(actions[i]?.after_frame) ? actions[i].after_frame : i + 1;node.hidden = !m.fullGame && (target < start || target > end);});
      const atDecision = m.frame === focus;
      const actionTitle = m.frame === 0 ? 'Starting position' : atDecision ? 'Key decision · before this move' : !m.fullGame && m.frame === clipStart ? 'Setup position' : 'Recorded action';
      const actionCopy = atDecision ? moveLabel(detail.comparison?.source_recorded_action || actions.find(a => a.ply === focusPly)?.label) : m.frame === 0 || !m.fullGame && m.frame === clipStart ? f.label || 'Before the sequence' : action ? moveLabel(action.label) : f.label || 'Next saved position';
      actionLine.replaceChildren(el('span', actionTitle, 'small-label'), el('strong', actionCopy));
      board.replaceChildren();replayBoard(board, f, m.frame ? frames[m.frame - 1] : null, action);
      [...steps.children].forEach((node, i) => node.classList.toggle('active', actions[i]?.after_frame === m.frame || i === m.frame - 1));
    }
    draw();syncPlay();
  }

  function watch(parent, detail) {
    const head = el('header', null, 'transfer-watch-hero'), copy = el('div');
    copy.append(el('span', ['deck-transfer-20261126','air-deck-discovery-20261127'].includes(detail.run.id) ? 'DECKBUILDING GAME REPLAYS' : 'TONIGHT’S RECORDED GAMES', 'eyebrow'), el('h1', 'See the bot’s decisions.'), el('p', ['deck-transfer-20261126','air-deck-discovery-20261127'].includes(detail.run.id)?'Replay the exact cards and moves in recorded deck-building games.':'Replay the cards in play, then compare checkpoints on the same decision.'));
    head.append(copy, reportLink(detail.transfer));parent.append(head);
    const m = memory(detail.run.id), selection = panel('Choose a recorded concept', null, null, 'transfer-watch-selection');
    const layout = el('div', null, 'transfer-watch-layout'), rail = el('nav', null, 'transfer-moment-rail'), viewer = el('div', null, 'transfer-moment-detail');
    rail.setAttribute('aria-label', 'Current-run replay examples');layout.append(rail, viewer);parent.append(selection, layout);
    empty(viewer, 'Reading current-run examples…', 'No older experiment is substituted.');
    let requestId = 0;
    async function choose(id) {
      m.selected = id;const version = ++requestId;viewer.replaceChildren();empty(viewer, 'Opening the replay…', 'Reading saved board frames and checkpoint decisions.');
      [...rail.children].forEach(n => n.setAttribute('aria-current', n.dataset.moment === id ? 'true' : 'false'));
      try {const record = await read('/api/moment?id=' + encodeURIComponent(id));if (!viewer.isConnected || version !== requestId) return;showReplay(viewer, record, m);}
      catch(error) {if (viewer.isConnected && version === requestId) {viewer.replaceChildren();empty(viewer, 'This replay could not be opened', error.message);viewer.append(button('Try again', () => choose(id), 'button light'));}}
    }
    read('/api/moments?run=' + encodeURIComponent(detail.run.id)).then(index => {
      if (!viewer.isConnected) return;const examples = list(index.moments);
      const archived = /^mt26-[0-9a-f]{20}$/.test(m.selected) && !examples.some(e => e.id === m.selected);
      if (!examples.length && !archived) {viewer.replaceChildren();empty(viewer, 'Current-run examples are being prepared', 'Completed training games are being replayed and checked. Examples appear as they are exported.');list(index.notes).forEach(n => selection.append(el('p', text(n), 'subtle')));return;}
      if (archived) {
        const note = el('div', null, 'transfer-archive-note');note.append(el('strong', 'Saved example from an earlier export'), el('p', 'This replay belongs to the same experiment and remains available after the current selection changes.'));
        if (examples.length) note.append(button('Back to the latest examples', () => {m.selected = examples[0].id;m.frame = 0;m.playing = false;choose(m.selected);}, 'button small light'));
        selection.append(note);
      }
      const counts = el('div', null, 'transfer-evidence-counts');
      counts.append(el('span', examples.length + ' recorded examples'), el('span', examples.filter(r => ['changed_decision', 'recognition_improved', 'recognition_regressed'].includes(r.status)).length + ' with a changed checkpoint choice'));
      if (detail.run.id === 'meta-learning-repair-20261127') counts.append(el('span', examples.filter(r => r.status === 'validated').length + ' with supported action advantages'));
      selection.append(counts);
      examples.forEach(row => {
        const b = el('button', null, 'transfer-moment-option');b.type = 'button';b.dataset.moment = row.id;
        b.append(evidence(row.status), el('strong', row.title || words(row.concept || row.family)), el('span', row.summary || row.description || 'Open the recorded sequence.'));
        b.addEventListener('click', () => {m.frame = 0;m.playing = false;choose(row.id);const url = new URL(location.href);url.searchParams.set('moment', row.id);history.replaceState(null, '', url);});rail.append(b);
      });
      if (!examples.some(e => e.id === m.selected) && !archived) {m.selected = examples[0].id;m.frame = 0;}
      choose(m.selected);
    }).catch(error => {if (viewer.isConnected) {viewer.replaceChildren();empty(viewer, 'Current examples are temporarily unavailable', error.message);}});
  }

  function interactions(parent, detail) {
    header(parent, detail, 'Follow the interactions in play.', 'Tonight’s interaction evidence comes from actual sequences inside coherent decks. Each clip keeps its source game and its checkpoint comparison.');
    examplePreview(parent, detail);
    const guide = panel('What an example can tell us', 'The label states the evidence available for that example.', 'READ THE EVIDENCE');
    table(guide, ['Label', 'What it establishes'], [
      ['Observed in a real game', 'The sequence occurred in a recorded game and can be replayed.'],
      ['Choice changed after training', 'Starting and later checkpoints made different choices on the same position at the same search budget.'],
      ['Supported improvement', 'A separate outcome or intervention comparison supports the later choice. This label requires that evidence.']
    ]);parent.append(guide);
  }

  window.TransferView = {render(parent, detail, view) {
    const mount = el('div', null, 'transfer-view' + (view === 'watch' ? ' transfer-watch' : ''));parent.append(mount);
    ({overview, learning, watch, discoveries: interactions}[view] || overview)(mount, detail);
  }};
})();
