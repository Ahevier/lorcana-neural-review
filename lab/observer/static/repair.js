/* Fixed-deck repair: current saved evidence, no run controls or model adoption. */
(() => {
  'use strict';
  const list = v => Array.isArray(v) ? v : [];
  const obj = v => v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  const num = v => typeof v === 'number' && Number.isFinite(v);
  const label = value => String(value || 'preparing').replaceAll('_', ' ');
  const score = s => s.score ?? s.win_rate;
  const ci = s => s.interval || s.interval95 || [s.lower, s.upper];
  const interval = s => list(ci(s)).every(num) ? list(ci(s)).map(pct).join(' to ') : 'Pending';

  function reportLink(data) {
    const a = el('a', 'Read the actual report', 'button light');
    a.href = data.report_url;a.target = '_blank';a.rel = 'noopener noreferrer';return a;
  }
  function openMoment(id) {
    const url = new URL(location.href);url.searchParams.set('moment', id);history.replaceState(null, '', url);switchTab('watch');
  }
  function header(parent, data) {
    const box = el('header', null, 'transfer-hero'), copy = el('div'), side = el('div', null, 'transfer-hero-side');
    copy.append(el('span', 'FIX THE PLAYER, KEEP THE DECKS', 'eyebrow'), el('h1', 'Learning to use a coherent deck.'),
      el('p', 'The provided meta decks stay fixed. Two candidates start from G8 and test whether cleaner lessons improve their play.'));
    if (data.followup) copy.append(el('p', 'Conditional follow-up: repair only the move-selection head while retaining G8’s value and opening choices. This is separate from the original two-arm comparison.', 'subtle'));
    if (data.sharp_followup) copy.append(el('p', 'Conditional follow-up: best-move targets with G8 value and opening behavior preserved. No additional self-play.', 'subtle'));
    side.append(badge('Deck mutation OFF', 'training'), el('p', data.deadline ? (data.closeout?.stage==='complete_no_promotion'?'Bounded trial ended ':'Bounded trial ends ') + date(data.deadline) : 'Preparation: the bounded trial has not started.', 'subtle'), reportLink(data));
    if(data.closeout?.stage==='complete_no_promotion')side.append(badge('Finished · G8 retained','neutral'),el('p','No candidate demonstrated a stronger full pilot. No long run started.','subtle'));
    if(data.findings_available){const link=el('a','Read findings and next steps','button light');link.href=data.findings_url;link.target='_blank';link.rel='noopener noreferrer';side.append(link);}
    box.append(copy, side);parent.append(box);
  }
  function arms(parent, data) {
    const panelNode = panel('What each candidate is learning from', data.followup ? 'The original two-arm comparison is preserved. The conditional follow-up reuses its saved clean-teacher games; it adds no deck mutations or self-play.' : 'Same starting network, fixed decks and total search budget. Only the lesson-producing search changes.', 'CONTROL AND CORRECTION');
    const grid = el('div', null, 'transfer-lanes');
    list(data.arms).forEach(a => {
      const s = obj(a.status), process = obj(a.process), card = el('article', null, 'transfer-lane'), top = el('div', null, 'transfer-lane-top');
      top.append(el('h3', a.name || (a.id === 'control' ? 'Current teacher' : 'Clean multi-world teacher')),
        badge(process.state === 'running' ? 'Working' : label(s.phase || s.stage), process.state === 'running' ? 'training' : 'neutral'));
      card.append(top, el('p', a.id === 'sharp_head' ? 'Conditional follow-up: best-move targets, with G8 value and opening choices retained.' : a.id === 'policy_head' ? 'Conditional follow-up: fit move selection and retain G8 value/opening behavior.' : a.id === 'control' ? 'One sampled hidden world, with exploration noise in the lessons.' : 'Four possible hidden worlds, with clean search targets.', 'transfer-stage'));
      const sp = obj(a.selfplay), progress = obj(a.progress), scored = obj(a.score);
      const isGate = num(scored.games) || progress.stage === 'promotion_gate';
      const games = num(scored.games) ? scored.games : isGate ? progress.games_completed : sp.games ?? sp.completed ?? progress.games_completed ?? s.selfplay_completed;
      card.append(el('strong', ['policy_head','sharp_head'].includes(a.id) && !isGate ? 'Reuses completed clean-teacher games' : num(games) ? fmt(games) + ' completed ' + (isGate ? 'comparison' : 'practice') + ' games' : 'Practice games not committed yet'));
      if (num(progress.games_planned) && num(games)) {const bar=el('progress');bar.max=progress.games_planned;bar.value=games;bar.setAttribute('aria-label',a.name+' current-stage games');card.append(bar);}
      if (num(progress.games_per_hour)) card.append(el('p',fmt(Math.round(progress.games_per_hour))+' games/hour observed','subtle'));
      const result = obj(a.score);card.append(el('p', num(score(result)) ? pct(score(result)) + ' against G8 · ' + interval(result) : s.stage==='complete'&&s.reason ? 'Gate not run — training-side criterion failed.' : 'Fresh matched-game strength check is pending.'));
      if (s.error) card.append(el('p', String(s.error), 'notice'));
      grid.append(card);
    });panelNode.append(grid);parent.append(panelNode);
  }
  function checks(parent, data) {
    const box = panel('Does it actually play better?', data.followup ? 'Original-arm results and the separately declared conditional follow-up remain labelled. Each uses fresh matched games against G8; the follow-up is not a third preplanned arm.' : 'Both candidates face frozen G8 on matching fresh deals, with deck assignments and starting seats balanced.', 'GAME OUTCOMES');
    const measured = list(data.arms).filter(a => num(score(obj(a.score))));
    if (!measured.length) {empty(box, 'The strength checks have not finished', 'The chart will fill from completed games. Fitting a training target is shown separately below.');parent.append(box);return;}
    const wrap = el('div', null, 'transfer-experiment');
    measured.forEach(a => {
      const s = obj(a.score), line = el('div', null, 'transfer-fact'), val = score(s);
      line.append(el('span', a.name), el('strong', pct(val)), el('small', interval(s) + ' · ' + fmt(s.games) + ' games'));
      const bar = el('progress');bar.max = 1;bar.value = val;bar.setAttribute('aria-label', a.name + ' score against G8');line.append(bar);wrap.append(line);
    });box.append(wrap);
    table(box, ['Candidate', 'Games', 'Score vs G8', 'Paired interval', 'Promoted?'], measured.map(a => [a.name, fmt(a.score.games), pct(score(a.score)), interval(a.score), obj(a.result).promoted === true || obj(a.status).promotion === true ? 'Yes' : 'No automatic adoption']));
    measured.forEach(a => {
      for (const [key, name] of [['by_ink_pair', 'Color pair'], ['by_starting_seat', 'Going first or second']]) {
        const rows = Object.entries(obj(a.score[key]));if (!rows.length) continue;
        box.append(el('h3', a.name + ' · ' + name.toLowerCase()));
        table(box, [name, 'Games', 'Score', 'Interval'], rows.map(([k,s]) => [k, fmt(s.games), pct(score(s)), interval(s)]));
      }
    });parent.append(box);
  }
  function fits(parent, data) {
    const box = panel('Can it learn the lessons it receives?', 'Policy loss measures fit to search choices. Match results above measure playing strength.', 'TRAINING FIT');
    const rows = list(data.arms).filter(a => Object.keys(obj(a.training)).length);
    if (!rows.length) empty(box, 'Network fitting has not committed its metrics', 'Before-and-after values will appear after each candidate has trained.');
    else table(box, ['Candidate', 'Choice agreement before', 'After', 'Policy loss before', 'After'], rows.map(a => {
      const t = obj(a.training), b = obj(t.held_out_start), e = obj(t.held_out_end);
      return [a.name, pct(b.top1_agree), pct(e.top1_agree), num(b.policy_loss) ? b.policy_loss.toFixed(4) : '—', num(e.policy_loss) ? e.policy_loss.toFixed(4) : '—'];
    }));parent.append(box);
  }
  function openingDiagnostic(parent, data) {
    if (!data.frozen_opening) return;
    const d=obj(data.frozen_opening),s=obj(d.status),p=obj(d.progress),box=panel('Same trained models, G8 opening chooser','Reporting-only diagnostic. The trained models are unchanged; G8 chooses both opening hands. This adds no training and does not replace the original results.','OPENING-CHOICE DIAGNOSTIC');
    if(s.stage==='running') {
      box.append(badge(obj(d.process).state==='running'?'Working':'Checking worker','training'),el('p',(s.current_arm==='control'?'Current teacher':'Clean multi-world teacher')+' · '+fmt(p.games_completed)+' of '+fmt(p.games_planned||4032)+' fresh games'));
      if(num(p.games_completed)){const bar=el('progress');bar.max=p.games_planned||4032;bar.value=p.games_completed;box.append(bar);}
    }
    const measured=list(d.results).filter(r=>num(score(obj(r.score))));
    if(measured.length)table(box,['Same trained model','Games','Score vs G8','Paired interval','Use'],measured.map(r=>[r.arm==='control'?'Current teacher':'Clean multi-world teacher',fmt(r.score.games),pct(score(r.score)),interval(r.score),'Diagnostic only']));
    else if(s.stage!=='running')empty(box,'No complete diagnostic result yet',label(s.stage));
    if(s.error)box.append(el('p',s.error,'notice'));
    parent.append(box);
  }
  function rawFinish(parent,data){
    const d=obj(data.raw_finish),models=list(d.models);if(!models.length)return;
    const n=models[0].certified_quest_opportunities,base=models[0].baseline_hits,box=panel('Does its first instinct spot a finishing quest?','Raw network only: no search or win guard. These are observed, correlated positions in 256 saved games; recognising a finishing quest does not establish a stronger full pilot.','CERTIFIED RAW FINISH RECOGNITION');
    const facts=el('div',null,'transfer-experiment');
    for(const [name,hits]of[['Starting G8',base],...models.map(m=>[m.model==='head'?'Policy repair':m.model==='sharp'?'Best-move targets':m.model==='clean'?'Clean teacher':'Current teacher',m.candidate_hits])]){const f=el('div',null,'transfer-fact');f.append(el('span',name),el('strong',hits+' / '+n),el('small',pct(hits/n)+' selected a certified winning quest'));const b=el('progress');b.max=n;b.value=hits;f.append(b);facts.append(f);}box.append(facts);
    table(box,['Model','Selected winning quest','New hits vs G8','Regressions vs G8'],models.map(m=>[m.model,m.candidate_hits+' / '+m.certified_quest_opportunities,fmt(m.improved_recognition),fmt(m.regressed_recognition)]));
    box.append(el('p','The policy-only candidate adds 37 recognised finishes and loses 5 in this sample. Missing the quest may merely delay a win; the alternative action is not proved losing.','subtle'));parent.append(box);
  }
  function instinctDiagnostic(parent,data){
    const d=obj(data.instinct),rows=list(d.results);if(!rows.length)return;
    const box=panel('Minimal-search gameplay check','Two simulations per move, with the same frozen G8 opening chooser. This is a separate diagnostic using unchanged trained models; it does not replace the original 64-simulation results.','MINIMAL SEARCH');
    table(box,['Model','Fresh games','Score vs G8','Ordinary paired interval','Adjusted lower bound'],rows.map(r=>[r.arm,fmt(r.score.games),pct(score(r.score)),interval(r.score),pct(r.family_lower)]));
    box.append(el('p','None cleared the adjusted threshold across all three comparisons. No model was adopted from this diagnostic.','subtle'));parent.append(box);
  }
  function teacherQuality(parent,data){
    const d=obj(data.teacher_quality);if(!d.run_id)return;
    const s=obj(d.status),summary=obj(d.summary),p=obj(d.progress),plan=obj(d.plan),box=panel('Follow-up: are the teachers actually stronger?','Separate 15-minute diagnostic, with no training, adoption or deck mutation. The same frozen G8 network searches 1,024 simulations against G8 at 64; both use cpuct 1.5 and the same opening chooser.','TEACHER-QUALITY FOLLOW-UP');
    const phase=s.stage||summary.stage||'preparing';
    box.append(badge(phase==='running'?'Diagnostic in progress':label(phase),'neutral'));
    const done=p.games_completed??p.completed,goal=p.games_planned??p.planned??plan.games_each;
    if(num(done)){box.append(el('p',fmt(done)+' / '+fmt(goal)+' current-condition games'));const b=el('progress');b.max=goal||576;b.value=done;box.append(b);}
    const results=list(summary.results).length?list(summary.results):list(s.results);
    if(results.length)table(box,['Teacher search','Games','Score vs 64-sim G8','Paired interval'],results.map(r=>[obj(r.condition).id==='deep_multi'?'1,024 simulations · four hidden worlds':'1,024 simulations · one hidden world',fmt(obj(r.score).games),pct(score(obj(r.score))),interval(obj(r.score))]));
    else box.append(el('p','Each condition is scheduled for 576 fresh games. No teacher-strength result is committed yet.','subtle'));
    if(s.error)box.append(el('p',s.error,'notice'));
    box.append(el('p','The completed repair experiment above remains closed without promotion. This follow-up tests the lesson-producing search; it is not a new training run.','subtle'));parent.append(box);
  }
  function marginRepair(parent,data){
    const d=obj(data.margin_repair);if(!d.run_id)return;
    const s=obj(d.status),r=obj(d.result),selection=obj(d.selection),p=obj(d.progress),plan=obj(d.plan),box=panel('Follow-up: teach the network to rank the better move','Three learning rates, eight passes each, using the saved clean-teacher games. The card reader, G8 value and opening chooser stay frozen. No new self-play or deck mutation.','MOVE-RANKING REPAIR');
    const phase=s.stage||r.status||'preparing';box.append(badge(label(phase),'neutral'));
    if(num(s.deadline_epoch))box.append(el('p','Bounded check ends '+date(new Date(s.deadline_epoch*1000).toISOString()),'subtle'));
    const fits=list(s.fits).length?list(s.fits):list(selection.fits).length?list(selection.fits):list(r.fits);
    if(fits.length)table(box,['Learning rate','Ranking accuracy before → after','Margin violations before → after','Rank examples'],fits.map(f=>{
      const rank=obj(f.rank),before=obj(rank.start),after=obj(rank.end);
      return[f.lr,[before.expected_accuracy,after.expected_accuracy].map(pct).join(' → '),[before.margin_violation_rate,after.margin_violation_rate].map(pct).join(' → '),fmt(after.rank_examples)];
    }));else box.append(el('p','Waiting for the first committed fit. Training loss is not presented as a match result.','subtle'));
    const chosen=obj(selection.selected||s.selected_fit||r.selected_fit);
    if(num(chosen.lr))box.append(el('p','Selected learning rate: '+chosen.lr+' · selected from reserved training-side ranking metrics, before match outcomes.','subtle'));
    const gate=obj(r.score||s.evaluation),done=p.games_completed??p.completed,goal=p.games_planned??p.planned??plan.gate_games;
    if(num(gate.score)){table(box,['Fresh 64-simulation gate','Games','Score vs G8','Paired interval','Promoted?'],[['Fixed meta decks; G8 opening/value retained',fmt(gate.games),pct(gate.score),interval(gate),r.promotion===true?'Yes':r.promotion===false?'No':'Not recorded']]);}
    else if(num(done)){box.append(el('p',fmt(done)+' / '+fmt(goal||4032)+' fresh gate games'));const b=el('progress');b.max=goal||4032;b.value=done;box.append(b);}
    else if(r.status&&r.status!=='running')box.append(el('p','Gate not run: '+label(r.reason||r.status),'subtle'));
    else box.append(el('p','A qualifying fit must pass the separate fresh 4,032-game gate at 64 simulations and cpuct .75. No promotion is assumed.','subtle'));
    if(s.error)box.append(el('p',s.error,'notice'));
    const condition=obj(d.deployment_condition),confirmation=obj(d.deployment_summary);
    if(Object.keys(condition).length){
      box.append(el('h3','Conditional confirmation with the winning-turn guard enabled'));
      const cs=obj(confirmation.score||obj(confirmation.result).score);
      if(num(cs.score)&&cs.valid===true){table(box,['Guard-enabled confirmation','Games','Score','Paired interval'],[['Recorded outcome',fmt(cs.games),pct(cs.score),interval(cs)]]);box.append(el('p',confirmation.accepted===true||confirmation.passed===true?'The recorded confirmation passed its declared condition. Website deployment is a separate step.':'No successful confirmation or website deployment is inferred.','subtle'));}
      else box.append(el('p',r.promotion===false?'Not run: the primary gate did not qualify.':'Planned only if the primary gate passes; no guard-enabled confirmation result is recorded yet.','subtle'));
    }
    box.append(el('p','This is a separate repair attempt. The original experiment remains closed, and no long run starts automatically.','subtle'));parent.append(box);
  }
  function actorCritic(parent,data){
    const d=obj(data.actor_critic);if(!d.run_id)return;
    const s=obj(d.status),r=obj(d.result),selection=obj(d.selection),p=obj(d.progress),plan=obj(d.plan),box=panel('Current repair: let the policy learn its representations','The full move-selection network can learn card and board representations. A separate frozen G8 model supplies search values and opening choices. No new self-play or deck mutations.','ACTOR / FROZEN CRITIC');
    const phase=s.stage||r.status||'preparing';box.append(badge(label(phase),'neutral'));
    if(num(s.deadline_epoch))box.append(el('p','Bounded repair ends '+date(new Date(s.deadline_epoch*1000).toISOString()),'subtle'));
    const fits=list(s.fits).length?list(s.fits):list(selection.fits).length?list(selection.fits):list(r.fits);
    if(fits.length)table(box,['Learning rate','Policy CE before → after','Choice agreement before → after','Reserved decisions'],fits.map(f=>{
      const v=obj(f.validation||f.fit||f.metrics),before=obj(v.start),after=obj(v.end);
      return[f.lr,[before.policy_loss,after.policy_loss].map(x=>num(x)?x.toFixed(4):'—').join(' → '),[before.expected_accuracy,after.expected_accuracy].map(pct).join(' → '),fmt(after.decisions)];
    }));
    else box.append(el('p','Three learning rates are planned, eight passes each, using only the saved clean-teacher games. Waiting for a committed fit.','subtle'));
    const chosen=obj(selection.selected||s.selected_fit||r.selected_fit);
    if(num(chosen.lr))box.append(el('p','Selected learning rate: '+chosen.lr+' · lowest reserved policy CE among fits improving CE by at least .001. Choice agreement is reported, not a qualification gate.','subtle'));
    const gate=obj(r.score||s.evaluation),done=p.games_completed??p.completed,goal=p.games_planned??p.planned??4032;
    if(num(gate.score)){table(box,['Fresh public-setting gate','Games','Score vs G8','Paired interval','Promotion'],[['64 simulations · guard ON · G8 critic/openers',fmt(gate.games),pct(gate.score),interval(gate),r.promotion===true?'Passed':r.promotion===false?'G8 retained':'Not recorded']]);}
    else if(num(done)){box.append(el('p',fmt(done)+' / '+fmt(goal)+' fresh guard-enabled gate games'));const b=el('progress');b.max=goal;b.value=done;box.append(b);}
    else if(r.status&&r.status!=='running')box.append(el('p','Gate not run: '+label(r.reason||r.status),'subtle'));
    else box.append(el('p','The selected fit must pass 4,032 fresh games at 64 simulations, cpuct .75 and the public winning-turn guard enabled (1,024 nodes, depth 32). Qualification requires at least 52% and the declared lower bound above 50%.','subtle'));
    if(s.error)box.append(el('p',s.error,'notice'));
    box.append(el('p','No automatic deployment or long run follows. All earlier rounds below retain their original results.','subtle'));parent.append(box);
  }
  function examples(parent, data, combosOnly = false) {
    const rows = list(data.examples).filter(e => !combosOnly || /combo|setup|follow|sing|ability/i.test(e.concept || e.title || ''));
    const box = panel(combosOnly ? 'Card interactions in actual positions' : 'Show me the better moves', 'Each comparison uses the same position. Supported advantages have paired continuation outcomes or an exact winning proof.', 'REPLAYABLE GAMEPLAY');
    if (!rows.length) empty(box, 'Current-run comparisons are being prepared', 'The reporter will show actual cards and alternatives from these candidates. Earlier experiments are not substituted.');
    const grid = el('div', null, 'transfer-examples');
    rows.slice(0, 12).forEach(e => {
      const card = el('article', null, 'transfer-example'), adv = obj(e.advantage), comp = obj(e.comparison);
      const recog=obj(e.recognition),evidenceLabel=recog.change==='improved_recognition'?'Raw finish recognised':recog.change==='regressed_recognition'?'Raw finish missed':adv.supported?'Supported advantage here':comp.changed?'Different choice':'Recorded choice';
      card.append(badge(evidenceLabel, adv.supported || recog.change==='improved_recognition' ? 'training' : 'neutral'), el('h3', e.title || label(e.concept)), el('p', e.summary || e.description || 'Inspect the saved position and alternatives.'));
      if (adv.kind === 'paired_continuations' && num(adv.difference)) card.append(el('p', (adv.difference >= 0 ? '+' : '') + (100 * adv.difference).toFixed(1) + ' points from this action · ' + list(adv.interval95).map(x => (100*x).toFixed(1)).join(' to ') + ' · ' + fmt(adv.games_each) + ' continuations each', 'subtle'));
      const cards = el('div', null, 'transfer-preview-cards');list(e.cards).slice(0, 3).forEach(c => cards.append(cardTile(typeof c === 'string' ? {id: c, name: c} : c, false)));if (cards.children.length) card.append(cards);
      const actions = [obj(comp.baseline).action, obj(comp.candidate).action];if (actions.some(Boolean)) card.append(el('p', 'G8: ' + (actions[0] || '—') + ' → Candidate: ' + (actions[1] || '—')));
      card.append(button('Replay this position', () => openMoment(e.id), 'button small dark'));grid.append(card);
    });box.append(grid);parent.append(box);
  }
  function render(parent, detail, tab) {
    if (!detail.repair || !['overview', 'learning', 'watch', 'discoveries'].includes(tab)) return false;
    if (tab === 'watch') {
      if (!window.TransferView) return false;
      window.TransferView.render(parent, {...detail, transfer: {run_id: detail.run.id, report_url: detail.repair.report_url}}, 'watch');
      return true;
    }
    const data = detail.repair;header(parent, data);
    if (tab === 'overview') {actorCritic(parent,data);marginRepair(parent,data);arms(parent, data);checks(parent, data);rawFinish(parent,data);teacherQuality(parent,data);openingDiagnostic(parent,data);instinctDiagnostic(parent,data);examples(parent, data);}
    else if (tab === 'learning') {actorCritic(parent,data);marginRepair(parent,data);arms(parent, data);checks(parent, data);rawFinish(parent,data);teacherQuality(parent,data);openingDiagnostic(parent,data);instinctDiagnostic(parent,data);fits(parent, data);examples(parent, data);}
    else examples(parent, data, true);
    return true;
  }
  window.RepairView = {render};
})();
