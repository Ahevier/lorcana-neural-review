'use strict';
window.AirEvaluationView = (() => {
  let chosenCase = '', chosenVariant = 'solution', step = 0;
  const list = value => Array.isArray(value) ? value : [];
  const human = value => String(value || '').replaceAll('_', ' ').replaceAll('-', ' ');
  const models = {'air-g8':'Air G8','pro-g10':'Pro G10','a005':'A005 control',
                  'air-g8-full':'Air G8 · full safeguard','air-g8-quest':'Air G8 · quest safeguard'};
  const model = value => models[value] || value;
  const mode = value => ({raw:'Network alone',64:'64 simulations',1024:'1,024 simulations',guard64:'64 + safeguard'})[value] || value;
  function render(parent, detail, tab, ui) {
    const {el,panel,table,stat,progressBar,pct,fmt,date,badge,empty,cardTile} = ui;
    const data = detail.air_evaluation, run = detail.run, progress = run.progress, status = data.status;
    const rerender = () => { parent.replaceChildren(); render(parent, detail, tab, ui); };
    const head = el('div',null,'hero'), copy = el('div',null,'hero-copy');
    copy.append(el('span','AIR · CHECKPOINT COMPARISON','eyebrow'),el('h1','Which player should we keep?'),
      el('p','Frozen checkpoints play the same coherent decks. The primary comparison chooses the next checkpoint; separate tactical tests inspect what each player can finish. No network or deck is being trained here.'));
    const live = el('div',null,'hero-status');
    live.append(badge('Air reports: '+human(status.stage || 'not started')),el('p','Latest Air record: '+date(run.updated_at)),
      el('p','Hard stop: '+date(run.deadline_eastern),'muted'));
    head.append(copy,live);parent.append(head);
    if (tab === 'decks') {
      const scope = panel('Coherent decks, fixed for the comparison','Fresh deals use twelve training color pairs. The three withheld pairs never select the checkpoint.','DECK SCOPE');
      scope.append(el('p',fmt(data.protocol.deck_data?.compositions)+' source deck compositions; no deck evolution in this job.'));
      table(scope,['Included color combinations'],list(data.protocol.deck_data?.pairs).map(pair=>[pair]));
      scope.append(el('p','Withheld: '+list(data.protocol.deck_data?.withheld_pairs_excluded).join(', '),'subtle'));
      parent.append(scope);return;
    }
    if (tab === 'watch') { examples(parent, data, ui, rerender); return; }
    if (tab === 'discoveries') { skills(parent,data,ui); return; }
    if (tab === 'activity') {
      const activity = panel('Recorded Air activity','This page reads the mirrored Air status. A saved “running” record is not a live remote-process probe.','ACTIVITY');
      table(activity,['Comparison','State','Recorded games','Elapsed'],data.jobs.map(job=>[
        model(job.a)+' vs '+model(job.b),job.active?'Running':human(job.status),fmt(job.games_recorded)+' / '+fmt(job.games_planned),
        typeof job.wall_seconds==='number'?(job.wall_seconds/60).toFixed(1)+' min':'Not started']));
      const skill = data.skill_progress;
      activity.append(el('p',skill.completed_case!==undefined?'Finish assessment: '+fmt(skill.completed_case)+' / '+fmt(skill.cases)+' constructed positions.':'Finish assessment has not published progress yet.'));
      parent.append(activity);return;
    }
    const stats = el('div',null,'stats');
    stats.append(stat('Comparison games',fmt(progress.games_completed),'of '+fmt(progress.games_planned)+' planned',true),
      stat('Comparisons complete',fmt(progress.comparisons_completed),'of '+fmt(progress.comparisons_planned)),
      stat('Normal search',fmt(data.protocol.settings?.sims),'simulations per move'),
      stat('Weight updates','0','This experiment compares frozen networks'));
    parent.append(stats);
    const blocks = panel('The comparison queue','Each game is counted once. Starting positions, decks and pilot roles are paired.','LIVE PROGRESS');
    for (const job of data.jobs) {
      const row = el('div',null,'air-eval-job');
      row.append(el('strong',model(job.a)+' vs '+model(job.b)),badge(job.active?'Running':human(job.status)),
        el('p',fmt(job.games_recorded)+' / '+fmt(job.games_planned)+' recorded games','subtle'));
      progressBar(row,job.games_recorded,job.games_planned);blocks.append(row);
    }
    parent.append(blocks);
    const decision = panel('Checkpoint decision','Only a completed, valid primary comparison can promote Pro G10. Controls and skill examples do not choose the winner.','THE DECISION');
    if (data.recommendation) {const pending=data.recommendation.status==='retain_incumbent_pending_complete_test';decision.append(el('h3',pending?'Waiting for the primary result':model(data.recommendation.checkpoint)),el('p',pending?'Air G8 remains the incumbent. A winner will be declared only after the complete primary comparison passes its validity checks.':data.recommendation.reason));}
    else empty(decision,'Primary result pending','Air G8 remains the incumbent while the comparison runs.');
    parent.append(decision);
    const measured = data.jobs.filter(job=>job.measurement?.a_score?.games);
    const results = panel('Paired match results','Intervals are grouped by the original deal. Partial results remain visible but cannot select a checkpoint.','SCORECARD');
    if (!measured.length) empty(results,'No completed scorecard yet','Results appear after a comparison finishes and is scored.');
    else table(results,['A','B','Paired games','A score','B score','A 95% interval','Validity'],measured.map(job=>{
      const m=job.measurement,a=m.a_score,b=m.b_score,ci=a.interval95;
      return [model(job.a),model(job.b),fmt(a.games),pct(a.score),pct(b?.score),ci?ci.map(pct).join('–'):'Not recorded',m.completed_planned_target?'Complete':'Partial / invalid'];
    }));
    parent.append(results);
    if (tab === 'learning') {
      for (const job of measured) {
        const m=job.measurement, breakdown=panel(model(job.a)+' versus '+model(job.b),'These describe the pilot playing each color pair; they are not a deck-strength ranking.','COLOR PAIRS');
        const rows=[];
        for(const side of ['a','b']) for(const [pair,value] of Object.entries(m.by_ink_pair?.[side] || {}))
          rows.push([model(job[side]),pair,fmt(value.games),pct(value.score),value.interval95?value.interval95.map(pct).join('–'):'Not recorded']);
        table(breakdown,['Pilot','Colors played','Games','Score','95% interval'],rows);
        table(breakdown,[model(job.a)+' starts','Games','Score'],Object.entries(m.a_by_position || {}).map(([position,value])=>[human(position),fmt(value.games),pct(value.score)]));
        if(job.purpose==='guard') breakdown.append(el('p','Identical neural weights on both sides. This measures the added winning-turn safeguard, not learning. Total thinking time need not match.','subtle'));
        parent.append(breakdown);
      }
    }
    skills(parent,data,ui);
  }
  function skills(parent,data,ui) {
    const {panel,el,table,fmt,empty}=ui;
    const box=panel('Can it recognise a finish?','Constructed tactical positions use real Core cards. Network-only choices, ordinary search and safeguard-assisted play are scored separately. These tests do not select the checkpoint.','FINISH CHECKS');
    if(!list(data.skills.rows).length) empty(box,'Assessment pending','The fixed skill job will publish its results and saved move sequences here.');
    else {
      box.append(el('p',fmt(data.skills.positions)+' distinct constructed positions. Each row below is one player, search mode and mechanism family.'));
      table(box,['Pilot','Thinking','Family','Positions','Immediate win chosen','Sequence finished','Safeguard used'],data.skills.rows.map(row=>[
        model(row.model),mode(row.mode),human(row.family),fmt(row.positions),fmt(row.first_move_verified_terminal_wins),
        fmt(row.won_before_turn_or_control_passed),fmt(row.guard_used_on_sequence)]));
      box.append(el('p','Choosing a non-winning first action is not automatically a missed turn win: the bot may play another card and then finish. These two counts are kept separate. Small family samples do not establish mastery.','subtle'));
    }
    parent.append(box);
  }
  function examples(parent,data,ui,rerender) {
    const {panel,el,empty,table,cardTile,fmt,badge}=ui;
    const box=panel('Inspect the actual move sequence','These are constructed tactical tests, not tournament-game replays. Step through the saved bot choices or the independently verified winning line.','FINISH EXAMPLES');
    const cases=list(data.examples);
    if(!cases.length){empty(box,'Examples have not arrived yet','Saved positions and choices appear after the Air completes the tactical assessment.');parent.append(box);return;}
    if(!cases.some(row=>row.case===chosenCase)){chosenCase=cases[0].case;step=0;}
    box.append(el('p','Showing '+cases.length+' representative positions, one per recorded mechanism family.','subtle'));const current=cases.find(row=>row.case===chosenCase),controls=el('div',null,'filterbar');
    const choose=(title,options,value,change)=>{const label=el('label',title),select=el('select');for(const option of options){const o=el('option',option.label);o.value=option.value;select.append(o);}select.value=value;select.addEventListener('change',()=>change(select.value));label.append(select);controls.append(label);};
    choose('Position',cases.map(row=>({value:row.case,label:human(row.family)+' · '+row.case})),chosenCase,value=>{chosenCase=value;chosenVariant='solution';step=0;rerender();});
    const variants=[{value:'solution',label:'Verified winning line'},...current.decisions.map((row,index)=>({value:String(index),label:model(row.model)+' · '+mode(row.mode)}))];
    if(!variants.some(row=>row.value===chosenVariant))chosenVariant='solution';
    choose('Play to inspect',variants,chosenVariant,value=>{chosenVariant=value;step=0;rerender();});
    box.append(controls,badge('Constructed test'),el('p',current.construction,'subtle'));
    const selected=chosenVariant==='solution'?null:current.decisions[Number(chosenVariant)];
    const actions=chosenVariant==='solution'?current.verified_witness.filter(row=>row.action||row.move):selected.trace;
    step=Math.min(step,actions.length);
    const shown=step===0?current.initial_snapshot:actions[step-1]?.snapshot;
    const nav=el('div',null,'filterbar');
    for(const [label,delta] of [['Previous',-1],['Next',1]]){const button=el('button',label,'button small');button.type='button';button.disabled=step+delta<0||step+delta>actions.length;button.addEventListener('click',()=>{step+=delta;rerender();});nav.append(button);}
    nav.append(el('strong','Step '+step+' / '+actions.length));box.append(nav,el('h3',step===0?'Starting position':actions[step-1].label||actions[step-1].action||actions[step-1].move));
    if(selected)box.append(el('p',selected.won_before_control_or_turn_passed?'This saved continuation reached a win.':'This saved continuation did not reach a win before the test stopped. Another untested continuation may remain.','subtle'));
    if(shown){const board=el('div',null,'air-eval-players');for(const [seat,p] of shown.players.entries()){
      const player=el('section',null,'air-eval-player');player.append(el('h3',(seat===shown.viewer?'Bot viewpoint':'Opponent')+' · '+fmt(p.lore)+' lore'),
        el('p',fmt(p.ready_ink)+' ready ink · '+fmt(p.deck_count)+' cards in deck · '+fmt(p.hand_count)+' in hand','subtle'));
      const cards=el('div',null,'air-eval-cards');for(const card of list(p.board)){const parts=card.split('|'),item=el('div');item.append(cardTile({name:parts[0]},false),el('p',parts.slice(1).join(' · '),'subtle'));cards.append(item);}player.append(cards);
      if(p.public_deck_top)player.append(el('p','Faceup deck top: '+p.public_deck_top));
      if(Array.isArray(p.hand)){player.append(el('h4','Known hand'));const hand=el('div',null,'air-eval-cards');for(const name of p.hand)hand.append(cardTile({name},false));player.append(hand);}
      else player.append(el('p','Opponent hand identities remain hidden.','subtle'));
      board.append(player);
    }box.append(board);}
    table(box,['Step','Saved action'],actions.map((row,index)=>[index+1,row.label||row.action||row.move]));parent.append(box);
  }
  return {render};
})();
