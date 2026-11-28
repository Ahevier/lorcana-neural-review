/* Bounded deck search and corrected, fixed-opponent learning evidence. */
(() => {
  'use strict';
  const list = x => Array.isArray(x) ? x : [], object = x => x && typeof x === 'object' && !Array.isArray(x) ? x : {};
  const numeric = x => typeof x === 'number' && Number.isFinite(x);
  const points = x => numeric(x) ? (x >= 0 ? '+' : '') + (100*x).toFixed(1) + ' pp' : 'Not measured';
  const runId = 'deck-transfer-20261126', queuedRun = 'air-deck-discovery-20261127', runIds = [runId, queuedRun];
  const nextRun = detail => detail.run.id === queuedRun;
  function reportLink(detail) {const a=el('a','Read the actual report','button dark');a.href='/api/run-report?id='+encodeURIComponent(detail?.run.id||runId);a.target='_blank';a.rel='noopener noreferrer';return a;}
  function intro(parent, detail) {
    const queued = nextRun(detail), data=object(detail.discovery_report), q=object(data.queue);
    const waiting=queued&&['queued','starting','blocked'].includes(detail.run.status);
    const box=panel(waiting?'Queued: Air deck discovery after G8 continuation':'Building decks with the trained players',queued?(q.message||'One frozen accepted Air checkpoint searches Amber/Sapphire, Amethyst/Emerald and Ruby/Steel after the current training and its final checks finish. This phase evolves decklists; neural weights stay fixed.'):'Two frozen pilots search Amber/Sapphire, Amethyst/Emerald and Ruby/Steel. Human lists from these pairs are reference opponents, never starting decks. This phase changes decklists; the neural weights stay fixed.',waiting?'WAITING FOR TRAINING TO FINISH':'BOUNDED DECK SEARCH');
    const actions=el('div',null,'transfer-actions');actions.append(reportLink(detail),button('Watch deck plays',()=>switchTab('watch'),'button dark'));
    const old=el('a','View last night’s training','button dark');old.textContent=queued?'View the current Air learning run':'View last night’s training';old.href='/?run='+(queued?'air-g8-continue-20261126':'meta-transfer-20261125')+'&view=learning';actions.append(old);box.append(actions);parent.append(box);
    const d=object(data.discovery_experiment), lanes=list(d.lanes);
    if(lanes.length){const grid=el('div',null,'transfer-lanes');for(const lane of lanes){const card=el('article',null,'transfer-lane'),s=object(lane.status);card.append(el('h3',lane.lane==='pro'?'MacBook Pro':'MacBook Air'),el('p',words(s.stage||s.status||'Preparing')),el('strong',fmt(lane.games)+' completed comparison games'),el('p',fmt(lane.decks)+' registered decks · '+fmt(lane.comparisons)+' completed comparisons','subtle'));grid.append(card);}const p=panel(queued?'One frozen judge, competing deck families':'The two discovery lanes',queued?'The two-hour allowance begins only when the parent is complete. Search gets 80 minutes; 40 minutes are reserved for fresh final comparisons. No final ranking exists before those games finish.':'Each lane retains its own pilot, candidate lineages and scores.',waiting?'QUEUED':'LIVE SEARCH');p.append(grid);parent.append(p);}
    const coverage=list(d.pair_coverage);
    if(coverage.length){const box=panel('Where each color pair fits',queued?'These three pairs generate new decks. Their development opponents and separate final references come from the declared tournament bank. This is a bounded deck-building trial, not a ranking of all fifteen pairs.':'Three pairs generate new decks; the other twelve supply tournament opponents. These are different roles, not equal training across fifteen pairs. Final checks cover fourteen pairs; Ruby/Sapphire has no independent qualifying final reference.','COLOR-PAIR COVERAGE');table(box,['Colors','Role','Candidate lists','Candidate games','Opponent games'],coverage.map(r=>[r.pair,r.searched_in_this_run?'Building decks':'Reference opponents',fmt(r.candidate_decks),fmt(r.comparison_games),fmt(r.opponent_games)]));parent.append(box);}
  }
  function finalChecks(parent, detail) {
    const data=object(detail.discovery_report), experiment=object(data.discovery_experiment), lanes=list(experiment.lanes), box=panel('Did the new decklists improve?','Each locked leader, its original parent and a same-color tournament reference face identical fresh cells. These games are excluded from deck selection.','FRESH FINAL GAMES');
    const rows=list(experiment.final_comparisons).map(r=>[r.pair,r.deck_id,r.opponent_id,pct(r.score),fmt(r.games),r.valid?'Valid':'Incomplete']);
    if(rows.length)table(box,['Colors','Deck','Opponent','Score','Games','Status'],rows);else empty(box,'Final comparisons have not finished','The current development leader is not yet a verified improvement.');
    const link=el('a','Follow how the accepted pilot learned','button dark');link.href='/?run=air-g8-continue-20261126&view=learning';box.append(link,reportLink(detail));parent.append(box);
  }
  function controls(parent, detail) {
    const evidence=object(object(detail.discovery_report).learning_evidence), controls=object(evidence.fixed_opponent_controls);
    const box=panel('Did last night’s learning transfer?','Each learner and A005 pilot the same decks against the same frozen A005 opponent. The result is a paired change from that baseline, so a weak deck does not need a 50% raw win rate.','CORRECTED FIXED-OPPONENT CONTROL');
    const rows=[];
    for(const lane of ['pro','air']){const result=object(object(controls[lane]).result);for(const [pair,s] of Object.entries(object(result.by_ink_pair))){const iv=list(s.interval);rows.push([lane==='pro'?'Pro · generation 14':'Air · generation 8',pair,pct(s.candidate_score),pct(s.control_score),points(s.delta),iv.length===2?points(iv[0])+' to '+points(iv[1]):'Not measured',fmt(s.games)]);}if(result.overall){const s=result.overall,iv=list(s.interval);rows.push([lane==='pro'?'Pro · generation 14':'Air · generation 8','All three',pct(s.candidate_score),pct(s.control_score),points(s.delta),iv.length===2?points(iv[0])+' to '+points(iv[1]):'Not measured',fmt(s.games)]);}}
    if(rows.length)table(box,['Learner','Deck pair','New bot','A005 baseline','Change','95% paired interval','Games each'],rows);else empty(box,'Controls are running','Completed results appear here when their source and paired deals have been checked.');
    box.append(el('p','Pair intervals are descriptive. These controls evaluate the final overnight learners; this deck search uses the separately accepted Pro generation 10 and Air generation 8 checkpoints.','transfer-note'));parent.append(box);
  }
  function combos(parent, detail) {
    const audit=object(object(detail.discovery_report).combo_evidence), packages=list(audit.packages);
    const names=new Map(list(detail.packages).map(p=>[p.id,list(p.cards).map(c=>c.name||c.id).join(' + ')]));
    const box=panel('What actually happened with the packages?','Card inclusion, seeing both pieces, using them in order, and a measured joint benefit are different observations. Replay evidence and card-access intervention results stay separate.','COMBO EVIDENCE');
    if(!packages.length)empty(box,'Waiting for recorded discovery games','No package is called successful merely because its cards occur in the same deck.');
    else table(box,['Package / deck','Sampled games','Both pieces seen','Both on board','Ordered uses','Verified interaction'],packages.slice(0,40).map(p=>[(names.get(p.package_id)||p.package_id||'Package')+' · '+p.deck_id,fmt(p.sampled_games),fmt(p.both_seen_games),fmt(p.both_on_board_games),fmt(p.ordered_use_games),p.verified_execution_games??'Not measured']));
    const effects=[];for(const [lane,r] of Object.entries(object(audit.interventions))){for(const x of list(r.results)){const e=object(x.effect),iv=list(e.interval);effects.push([lane,x.pair,names.get(x.package_id)||x.package_id,points(e.effect),iv.length===2?points(iv[0])+' to '+points(iv[1]):'Not measured',x.valid?'Valid intervention':'Not established']);}}
    if(effects.length)table(box,['Lane','Colors','Package','Joint access effect','95% paired interval','Evidence'],effects);
    else box.append(el('p',nextRun(detail)?'This bounded run records real sequences. No card-removal intervention is scheduled, so these observations are not labelled proven synergy.':'The reserved intervention phase will compare the same deck with both cards allowed, either one refused, and both refused. Results are not available yet.','transfer-note'));
    box.append(el('p','This measures access to the cards under the frozen bot. It does not by itself prove execution of their intended rules interaction.','transfer-note'));
    box.append(reportLink(detail),button('Replay observed sequences',()=>switchTab('watch'),'button dark'));parent.append(box);
  }
  function render(parent, detail, view) {
    if(view==='overview'){
      intro(parent,detail);
      const lanes=list(object(object(detail.discovery_report).discovery_experiment).lanes),decks=new Map(list(detail.decks).map(d=>[d.id,d])),rows=[];
      for(const lane of lanes)for(const [pair,id] of Object.entries(object(object(lane.status).leaders))){const d=object(decks.get(id)),score=numeric(d.score)?d.score:object(d.score).score;rows.push([lane.lane,pair,id,pct(score)]);}
      const box=panel('The leading deck in each search','These are current development leaders under each frozen pilot. Fresh final games compare the locked leaders with their starting decks and same-color tournament references before any improvement is claimed.','CURRENT CANDIDATES');
      if(rows.length)table(box,['Lane','Colors','Deck','Development score'],rows);
      const actions=el('div',null,'transfer-actions');actions.append(button('Open decklists and family trees',()=>switchTab('decks'),'button dark'),button('Inspect combo evidence',()=>switchTab('discoveries'),'button dark'));box.append(actions);parent.append(box);return true;
    }
    if(view==='watch'){const id=detail.run.id;window.TransferView.render(parent,{...detail,transfer:{run_id:id,report_url:'/api/run-report?id='+id}},'watch');return true;}
    if(view==='learning'){intro(parent,detail);if(nextRun(detail))finalChecks(parent,detail);else controls(parent,detail);return true;}
    if(view==='discoveries'){intro(parent,detail);combos(parent,detail);return true;}
    return false;
  }
  window.DeckTransferView={runId,runIds,intro,render};
})();
