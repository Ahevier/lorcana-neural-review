/* Read-only account of measured learning, with source-linked decisions. */
(() => {
  'use strict';
  const A = v => Array.isArray(v) ? v : [], O = v => v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  const N = v => typeof v === 'number' && Number.isFinite(v);
  const P = v => N(v) ? (100 * v).toFixed(1) + '%' : 'Not measured';
  const PP = v => N(v) ? (v >= 0 ? '+' : '') + (100 * v).toFixed(1) + ' points' : 'Not measured';
  const F = v => N(v) ? v.toLocaleString('en-US') : 'Not recorded';
  const colour = {pro: '#346e59', air: '#ae7739'};
  const laneName = v => v === 'pro' ? 'MacBook Pro' : v === 'air' ? 'MacBook Air' : String(v || 'Learner');
  const memory = {series: 'vs_a005', lane: 'both', example: 0};
  const NS = 'http://www.w3.org/2000/svg';
  function svg(tag, attrs = {}, text) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function link(label, href, cls = 'ls-text-link') {
    const a = el('a', label, cls);a.href = href;return a;
  }
  function reportSection(title, description, cls = '') {
    return panel(title, description, null, 'ls-panel ' + cls);
  }
  function sources(parent, rows) {
    const list = [...new Set(rows.filter(x => typeof x === 'string' && x))];
    if (!list.length) return;
    const d = el('details', null, 'ls-sources');d.append(el('summary', 'Source records'));
    for (const row of list) d.append(el('p', row));parent.append(d);
  }
  function legend(parent) {
    const n = el('div', null, 'ls-legend');
    for (const lane of ['pro', 'air']) {const item = el('span');item.append(el('i', null, 'ls-dot ls-' + lane), document.createTextNode(laneName(lane)));n.append(item);}
    parent.append(n);
  }
  function intervalText(interval) {return A(interval).length === 2 ? P(interval[0]) + ' to ' + P(interval[1]) : 'Interval not recorded';}
  function inference(r) {
    const iv = A(r.interval);
    return iv.length === 2 ? iv[0] > 0 ? 'Improvement supported' : iv[1] < 0 ? 'Decline supported' : 'Inconclusive' : 'Uncertainty not recorded';
  }
  function choiceLabel(v) {
    const label = String(v || '').replace(/\s*\((?:Cast|Shift|DuoShift|ComboShift)\s*\{.*\}\)\s*$/, '');
    return label ? label[0].toUpperCase() + label.slice(1) : 'Move not recorded';
  }
  function hero(parent, story, compact) {
    const head = el('header', null, 'ls-lead');
    const sapphire=A(story.transfers).filter(r=>r.pair==='Amber/Sapphire'),replicated=sapphire.length===2&&sapphire.every(r=>A(r.interval)[0]>0);
    const title=replicated?'Amber/Sapphire improved on both Macs.':O(story.headline).title||'What changed after practice?';
    head.append(el('span', 'Overnight neural training · November 25–26', 'ls-kicker'), el('h1', title), el('p', O(story.headline).summary || 'Measured playing strength and actual checkpoint decisions, drawn from the completed run.'));
    const facts = el('div', null, 'ls-headline-facts');
    for (const lane of ['air', 'pro']) {
      const r = A(story.transfers).find(x => x.lane === lane && x.pair === 'Overall');
      if (!r) continue;
      const card = el('article', null, 'ls-outcome ' + (inference(r) === 'Improvement supported' ? 'positive' : 'uncertain'));
      card.append(el('span', laneName(lane) + ' · unfamiliar color pairs'), el('strong', PP(r.delta)), el('p', inference(r)), el('small', 'Same decks and opponent · ' + F(r.games) + ' games per pilot'));
      facts.append(card);
    }
    head.append(facts);
    const note = el('p', 'These findings concern overnight neural training. The current deck search keeps those trained pilots frozen.', 'ls-context');head.append(note);
    if (compact) {const actions=el('div',null,'ls-lead-actions');actions.append(button('Explore the full learning story', () => switchTab('learning'), 'button dark'),link('Read the findings report','/api/learning-report','ls-report-link'));head.append(actions);}
    else {
      const nav = el('nav', null, 'ls-section-nav');nav.setAttribute('aria-label', 'Explore the learning report');
      for (const [label, id] of [['Strength over time', 'ls-strength'], ['Transfer to other decks', 'ls-transfer'], ['Changed decisions', 'ls-decisions'], ['Skills and combos', 'ls-skills']]) {
        nav.append(button(label, () => document.getElementById(id)?.scrollIntoView({block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'}), 'ls-nav-link'));
      }
      head.append(nav);
    }
    parent.append(head);
  }
  function previews(parent, story) {
    const examples=A(story.examples),box=reportSection('See the decisions change.', 'Actual checkpoints, the same game position, and an equal search budget. Open a decision to inspect its alternatives or replay the recorded board.');
    const grid=el('div',null,'ls-decision-previews');
    const ordered=[...examples.filter(e=>e.concept==='inking'),...examples.filter(e=>e.concept!=='inking')].slice(0,3);
    for(const e of ordered){const c=el('article',null,'ls-decision-preview');c.append(el('h3',e.title));const art=el('div',null,'ls-preview-art');for(const card of A(e.cards).slice(0,2))art.append(cardTile(card,false));if(art.children.length)c.append(art);
      const before=el('div',null,'ls-preview-choice'),after=el('div',null,'ls-preview-choice after');before.append(el('span','Starting bot'),el('p',choiceLabel(O(e.before).label||O(e.before).action)));after.append(el('span','Trained bot'),el('p',choiceLabel(O(e.after).label||O(e.after).action)));c.append(before,after,button('Inspect this decision →',()=>{memory.example=examples.findIndex(x=>x.id===e.id);switchTab('learning');document.getElementById('ls-decisions')?.scrollIntoView({block:'start'});},'ls-text-button'));grid.append(c);}
    box.append(grid,el('p','These are changed decisions, not proof that each new move is better. The full view includes matched-seed repeatability, search visits and source-game provenance.','ls-note'));parent.append(box);
  }
  function combo(parent, story) {
    const c=O(story.combo_walkthrough);if(!c.observed_execution)return;
    const box=reportSection(c.title||'An observed combo: damage first, then finish.', c.summary||'A recorded game shows two cards working together to cross a damage threshold.');box.id='ls-observed-combo';
    const art=el('div',null,'ls-combo-art');for(const card of A(c.cards).slice(0,3))art.append(cardTile(card,false));box.append(art);
    const flow=el('ol',null,'ls-combo-flow');
    A(c.steps).forEach((step,i)=>{const row=el('li'),banished=i===A(c.steps).length-1&&N(step.damage)&&N(step.willpower)&&step.damage>=step.willpower,d=banished?'Banished':N(step.damage)&&N(step.willpower)?step.damage+' / '+step.willpower:step.damage===null?'Banished':'Recorded state';row.append(el('span',step.label||'Step '+(i+1),'ls-combo-step'),el('strong',d),el('p',step.description));flow.append(row);});box.append(flow);
    const a=O(c.arithmetic);if(N(a.total)&&N(a.willpower))box.append(el('p',`${a.initial_damage} existing damage + ${a.ability_damage} ability damage + ${a.challenge_damage} challenge damage = ${a.total}, reaching ${a.willpower} willpower. Without the setup, the challenge reaches only ${a.without_setup}.`,'ls-combo-arithmetic'));
    if(c.replay_url)box.append(link('Replay the whole combination →',c.replay_url,'button dark'));
    box.append(el('p',c.limitation||'Both the old and trained checkpoints already choose the finishing challenge. This verifies execution in a game, not newly learned combo setup.','ls-decision-limit'));
    if(c.game_won===false)box.append(el('p','The recorded player ultimately lost this game. The successful local combination is not being presented as a winning overall strategy.','ls-note'));parent.append(box);
  }
  function strength(parent, story) {
    const box = reportSection('Practice made the player stronger on familiar decks.', 'Each point is a fresh-deal match check at 64 search simulations per move. Training checks could select checkpoints; they are separate from the final transfer tests.');box.id = 'ls-strength';
    const controls = el('div', null, 'ls-chart-controls'), buttons = el('div', null, 'ls-segmented');
    for (const [key, label] of [['vs_a005', 'Against starting bot'], ['vs_incumbent', 'Against accepted bot']]) {
      const b = button(label, () => {memory.series = key;draw();}, 'ls-segment');b.dataset.series = key;buttons.append(b);
    }
    const label = el('label', 'Show '), select = el('select');select.setAttribute('aria-label', 'Choose learning lane');
    for (const [key, name] of [['both', 'Both learners'], ['pro', 'MacBook Pro'], ['air', 'MacBook Air']]) {const option = el('option', name);option.value = key;option.selected = key === memory.lane;select.append(option);}
    select.addEventListener('change', () => {memory.lane = select.value;draw();});label.append(select);controls.append(buttons, label);box.append(controls);
    const plot = el('div', null, 'ls-chart-scroll'), selected = el('p', null, 'ls-chart-selection');selected.setAttribute('aria-live', 'polite');box.append(plot, selected);legend(box);
    const note = el('p', null, 'ls-note');box.append(note);
    const exact = el('details', null, 'ls-exact');exact.append(el('summary', 'Read the exact points'));const rows = el('div');exact.append(rows);box.append(exact);
    function draw() {
      plot.replaceChildren();rows.replaceChildren();
      for (const b of buttons.children) b.setAttribute('aria-pressed', String(b.dataset.series === memory.series));
      const data = A(story.training_curves).filter(r => r.series === memory.series && (memory.lane === 'both' || memory.lane === r.lane));
      if (!data.length) {plot.append(el('p', 'No source measurements for this selection.'));selected.textContent = '';return;}
      const width = 760, height = 320, left = 57, right = 29, top = 22, bottom = 48, xmax = Math.max(2, ...data.map(r => r.generation));
      const lows = data.map(r => A(r.interval)[0]).filter(N), highs = data.map(r => A(r.interval)[1]).filter(N);
      const ymin = Math.floor(Math.min(.45, ...lows) * 20) / 20, ymax = Math.ceil(Math.max(.70, ...highs) * 20) / 20;
      const x = v => left + v / xmax * (width - left - right), y = v => height - bottom - (v - ymin) / (ymax - ymin) * (height - top - bottom);
      const chart = svg('svg', {viewBox: `0 0 ${width} ${height}`, class: 'ls-strength-chart', role: 'img', 'aria-label': 'Win rate by training generation, with 95 percent intervals. Exact data in the table below.'});
      for (let t = Math.ceil(ymin * 10); t <= Math.floor(ymax * 10); t++) {const v = t / 10;chart.append(svg('line', {x1:left, x2:width-right, y1:y(v), y2:y(v), class: v === .5 ? 'ls-zero' : 'ls-grid'}),svg('text', {x:left-12, y:y(v)+5, 'text-anchor':'end', class:'ls-axis'}, Math.round(v*100)+'%'));}
      for (let gen = 0; gen <= xmax; gen += xmax > 10 ? 2 : 1) chart.append(svg('text', {x:x(gen), y:height-24, 'text-anchor':'middle', class:'ls-axis'}, gen));
      chart.append(svg('text', {x:(left+width-right)/2, y:height-4, 'text-anchor':'middle', class:'ls-axis-title'}, 'Training generation'));
      const description = r => `${laneName(r.lane)} · generation ${r.generation}: ${P(r.score)} · 95% interval ${intervalText(r.interval)} · ${F(r.games)} games`;
      for (const lane of ['pro','air']) {
        const points = data.filter(r => r.lane === lane).sort((a,b) => a.generation - b.generation);if (!points.length) continue;
        chart.append(svg('path', {d:points.map((r,i) => (i?'L':'M')+x(r.generation)+' '+y(r.score)).join(' '), fill:'none', stroke:colour[lane], 'stroke-width':3}));
        for (const r of points) {
          const iv = A(r.interval);
          if (iv.length === 2) chart.append(svg('line', {x1:x(r.generation),x2:x(r.generation),y1:y(iv[0]),y2:y(iv[1]),stroke:colour[lane],'stroke-width':1.5,opacity:.45}));
          const dot = svg('circle', {cx:x(r.generation),cy:y(r.score),r:6,fill:colour[lane],stroke:'#f7f5ed','stroke-width':2,tabindex:0,role:'button','aria-label':description(r)});dot.append(svg('title', {}, description(r)));
          const show = () => {selected.textContent = description(r);};dot.addEventListener('mouseenter',show);dot.addEventListener('focus',show);dot.addEventListener('click',show);dot.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();show();}});chart.append(dot);
        }
      }
      plot.append(chart);selected.textContent = description(data[data.length-1]);
      note.textContent = memory.series === 'vs_a005' ? '50% means level with the starting bot on these matchups. No generation-zero measurement is invented. These are familiar training pairs with fresh deals.' : 'The opponent changes when a stronger checkpoint is accepted. A flat line here does not mean a flat skill level. Compare with the fixed starting-bot chart.';
      table(rows,['Learner','Generation','Win rate','95% interval','Games'],data.map(r=>[laneName(r.lane),r.generation,P(r.score),intervalText(r.interval),F(r.games)]));
    }
    draw();parent.append(box);
  }
  function transfer(parent, story) {
    const box = reportSection('Did the improvements carry into other color pairs?', 'Both pilots use the same decks against the same frozen opponent. The chart shows improvement over A005 on that matched task, rather than comparing every deck with an arbitrary 50% win rate.');box.id = 'ls-transfer';
    const all = A(story.transfers), pairs = [...new Set(all.map(r=>r.pair).filter(p=>p!=='Overall'))], data = pairs.flatMap(pair=>['pro','air'].map(lane=>all.find(r=>r.pair===pair&&r.lane===lane)).filter(Boolean));
    const plot = el('div', null, 'ls-chart-scroll');
    if (data.length) {
      const width=780,height=365,left=194,right=106,top=37,bottom=50;
      const bound = Math.max(.12, ...data.flatMap(r=>A(r.interval)).filter(N).map(Math.abs)), xmin=-Math.ceil(bound*20)/20, xmax=Math.ceil(bound*20)/20;
      const x=v=>left+(v-xmin)/(xmax-xmin)*(width-left-right), y=i=>top+20+i*43;
      const chart=svg('svg',{viewBox:`0 0 ${width} ${height}`,class:'ls-transfer-chart',role:'img','aria-label':'Change in win rate by held-out color pair. Dots show estimates and lines show 95 percent paired intervals. Exact data follows.'});
      for(let v=xmin;v<=xmax+.0001;v+=.05){const n=Math.round(v*100);chart.append(svg('line',{x1:x(v),x2:x(v),y1:top-14,y2:height-bottom,class:Math.abs(v)<.0001?'ls-zero':'ls-grid'}),svg('text',{x:x(v),y:height-bottom+24,'text-anchor':'middle',class:'ls-axis'},(n>0?'+':'')+n));}
      chart.append(svg('text',{x:(left+width-right)/2,y:height-3,'text-anchor':'middle',class:'ls-axis-title'},'Win-rate change in percentage points'));
      data.forEach((r,i)=>{
        const yy=y(i),iv=A(r.interval),description=`${r.pair}, ${laneName(r.lane)}: ${PP(r.delta)}, 95% interval ${iv.length===2?PP(iv[0])+' to '+PP(iv[1]):'not recorded'}, ${F(r.games)} games per pilot`;
        if(i%2===0)chart.append(svg('text',{x:left-17,y:yy-2,'text-anchor':'end',class:'ls-pair-label'},r.pair));
        chart.append(svg('text',{x:left-17,y:yy+16,'text-anchor':'end',class:'ls-axis'},r.lane==='pro'?'Pro':'Air'));
        if(iv.length===2){chart.append(svg('line',{x1:x(iv[0]),x2:x(iv[1]),y1:yy,y2:yy,stroke:colour[r.lane],'stroke-width':3}));for(const v of iv)chart.append(svg('line',{x1:x(v),x2:x(v),y1:yy-6,y2:yy+6,stroke:colour[r.lane],'stroke-width':2}));}
        const dot=svg('circle',{cx:x(r.delta),cy:yy,r:7,fill:colour[r.lane],tabindex:0,role:'button','aria-label':description});dot.append(svg('title',{},description));const show=()=>{selected.textContent=description;};dot.addEventListener('mouseenter',show);dot.addEventListener('focus',show);dot.addEventListener('click',show);dot.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();show();}});chart.append(dot,svg('text',{x:width-right+15,y:yy+5,class:'ls-result-number',fill:colour[r.lane]},PP(r.delta)));
      });plot.append(chart);
    }
    const selected=el('p','Lines crossing zero leave the direction uncertain. Hover, focus or tap a dot for its sample and interval.','ls-chart-selection');selected.setAttribute('aria-live','polite');box.append(plot,selected);legend(box);
    const notes=el('div',null,'ls-transfer-findings');
    for(const pair of pairs){const rs=data.filter(r=>r.pair===pair),both=rs.length===2&&rs.every(r=>A(r.interval)[0]>0);const n=el('article',null,both?'positive':'uncertain');n.append(el('h3',pair),el('p',both?'Improvement appeared in both learners.':rs.some(r=>A(r.interval)[1]<0)?'Results differ between learners; one declined.':'No clear improvement across both learners.'));notes.append(n);}
    box.append(notes,el('p','These follow-up controls are reporting-only and were added after the original final comparison. Pair-specific intervals are descriptive and unadjusted for multiple comparisons. Earlier random-deck exposure to all fifteen pairs is accepted.','ls-note'));
    const exact=el('details',null,'ls-exact');exact.append(el('summary','Compare baseline and trained scores'));table(exact,['Learner','Colors','A005 baseline','Trained bot','Change','95% paired interval','Games each'],all.map(r=>[laneName(r.lane),r.pair,P(r.control_score),P(r.candidate_score),PP(r.delta),A(r.interval).length===2?PP(r.interval[0])+' to '+PP(r.interval[1]):'Not recorded',F(r.games)]));box.append(exact);parent.append(box);
  }
  function skills(parent, story, choose) {
    const box=reportSection('What the bot can do, and what training changed', 'Recorded games establish which tools it uses. Separate comparisons measure whether training made it better at using them. Earlier controlled results stay visible here.');box.id='ls-skills';
    const grid=el('div',null,'ls-skill-grid');
    const labels={changed_choice:'Decision changed after training',observed:'Demonstrated in games',previously_measured:'Measured in an earlier test',not_measured:'Improvement not measured'};
    for(const s of A(story.skills)){
      const card=el('article',null,'ls-skill '+(s.status==='not_measured'?'unmeasured':s.status==='changed_choice'?'changed':'observed'));
      card.append(el('span',labels[s.status]||'Evidence recorded','ls-evidence-label'),el('h3',s.title||s.id),el('p',s.summary));
      const id=A(s.examples)[0];if(id)card.append(button('Inspect the decision →',()=>choose(id),'ls-text-button'));
      const recorded=O(O(story.capability_examples)[s.id]);
      if(recorded.replay_url)card.append(link('Open the recorded game →',recorded.replay_url));
      grid.append(card);
    }
    box.append(grid);parent.append(box);
  }
  function moveShares(parent, value) {
    const recorded=A(value.top_moves).filter(r=>N(r.share)),inkCopies=new Map(),grouped=[];
    for(const r of recorded){const label=String(r.label||r.action||'');if(/^ink /i.test(label)){if(inkCopies.has(label)){const row=inkCopies.get(label);row.share+=r.share;row.visits=(row.visits||0)+(r.visits||0);}else{const row={...r};inkCopies.set(label,row);grouped.push(row);}}else grouped.push(r);}
    const rows=grouped.sort((a,b)=>b.share-a.share).slice(0,3);if(!rows.length)return;
    const n=el('div',null,'ls-move-shares');
    for(const r of rows){const row=el('div',null,'ls-move-share'),top=el('div');top.append(el('span',choiceLabel(r.label||r.action)),el('strong',P(r.share)));const track=el('div',null,'ls-share-track'),fill=el('span');fill.style.width=Math.max(0,Math.min(100,100*r.share))+'%';track.append(fill);row.append(top,track);n.append(row);}
    parent.append(n);
  }
  function decisions(parent, story) {
    const examples=A(story.examples),box=reportSection('Watch what changed in the very same position.', 'The old and trained checkpoints were each asked to choose at 64 simulations. These comparisons reveal a policy change; the recorded game provides the board context.');box.id='ls-decisions';
    const navigation=el('div',null,'ls-example-nav'),body=el('div',null,'ls-example-body');box.append(navigation,body);
    function draw(){
      navigation.replaceChildren();body.replaceChildren();
      if(!examples.length){body.append(el('p','No paired decisions have been exported from this training run.'));return;}
      memory.example=Math.max(0,Math.min(examples.length-1,memory.example));const e=examples[memory.example],prev=button('← Previous',()=>{memory.example=(memory.example+examples.length-1)%examples.length;draw();},'button dark'),next=button('Next decision →',()=>{memory.example=(memory.example+1)%examples.length;draw();},'button dark');
      const position=el('span',`${memory.example+1} of ${examples.length} decisions`,'ls-example-count');position.setAttribute('aria-live','polite');navigation.append(prev,position,next);
      const title=el('h3',e.title||'A changed decision');body.append(title,el('p',e.summary,'ls-example-summary'));
      const art=el('div',null,'ls-decision-art');for(const c of A(e.cards).slice(0,4))art.append(cardTile(c,false));if(art.children.length)body.append(art);
      const compare=el('div',null,'ls-before-after');
      for(const [key,label]of[['before','Starting bot'],['after','Trained bot']]){const v=O(e[key]),c=el('section',null,'ls-checkpoint '+key);c.append(el('span',label,'ls-checkpoint-label'),el('h4',choiceLabel(v.label||v.action)));if(v.checkpoint)c.append(el('p',v.checkpoint,'ls-model-label'));moveShares(c,v);compare.append(c);}
      body.append(compare,el('p','Bars show search-visit shares, not win probabilities. Identically named ink copies are combined across the recorded alternatives; other actions stay separate.','ls-note'));
      const facts=el('ul',null,'ls-decision-facts');for(const f of A(e.facts).slice(0,4))facts.append(el('li',f));if(facts.children.length)body.append(facts);
      const footer=el('div',null,'ls-decision-footer');footer.append(el('span',e.repeat_stable?'Both choices repeated on a second matched search seed.':'Choice repeatability is not established.','ls-repeat'));
      if(e.replay_url)footer.append(link('Replay the recorded game →',e.replay_url,'button dark'));body.append(footer);
      const source=O(e.source);body.append(el('p',`Recorded game: ${source.played_checkpoint||source.lane+' learner'} · game ${source.game??'not recorded'}${N(source.focus_ply)?' · decision '+source.focus_ply:''}. The replay follows the recorded player, not a new rollout of both choices.`,'ls-note'));
      body.append(el('p',e.limitation||'A changed choice alone does not establish a better move or mastery of a general concept.','ls-decision-limit'));
    }
    draw();parent.append(box);return id=>{const i=examples.findIndex(x=>x.id===id);if(i>=0){memory.example=i;draw();box.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}};
  }
  function method(parent, story) {
    const m=O(story.method),box=reportSection('How the learning happened', 'The human contribution was coherent decklists. The bot generated its own moves, search targets and game outcomes.');
    const flow=el('ol',null,'ls-method-flow');
    const steps=A(m.steps).length?m.steps:[{title:'Coherent decks',description:F(m.training_decks)+' source lists across twelve pairs.'},{title:'Self-play and search',description:F(m.training_sims)+' search simulations per training move.'},{title:'Fit the network',description:F(m.fitting_passes)+' fitting passes on a '+F(m.replay_window)+'-generation replay window.'},{title:'Check fresh games',description:F(m.evaluation_sims)+' simulations for both compared pilots.'}];
    steps.forEach((s,i)=>{const n=el('li');n.append(el('span',String(i+1),'ls-flow-number'),el('h3',s.title),el('p',s.description));flow.append(n);});box.append(flow);
    const totals=el('div',null,'ls-practice-totals');for(const l of A(story.lanes)){const c=el('article');c.append(el('h3',l.name||laneName(l.lane)),el('strong',F(l.games)+' practice games'),el('p',F(l.generations)+' generations · '+F(l.decisions)+' recorded decisions'));totals.append(c);}box.append(totals);
    if(m.direct_mulligan_policy_training===false)box.append(el('p','Mulligans were enabled and selected through the value model. A direct mulligan policy was not trained in this run.','ls-method-note'));
    if(m.prior_exposure)box.append(el('p',m.prior_exposure,'ls-note'));
    const coverage=A(story.pair_coverage);if(coverage.length){const coverageBox=el('details',null,'ls-exact');coverageBox.append(el('summary','See the role of all fifteen color pairs'));const grid=el('div',null,'ls-pair-coverage');for(const p of coverage){const c=el('article',null,p.role==='withheld'?'heldout':'training');c.append(el('h4',p.pair),el('span',p.role==='withheld'?'Withheld from coherent training':'Practised'),el('p',F(p.decks)+' source decks'));grid.append(c);}coverageBox.append(grid);box.append(coverageBox);}
    sources(box,['planner/runs/'+story.source_run+'/protocol.json','planner/runs/deck-transfer-20261126/control/{pro,air}/results.json']);parent.append(box);
  }
  function render(parent, detail, view) {
    const story=O(detail.learning_story);if(story.format!=='lorcana-learning-story/1')return false;
    if(!['learning','overview'].includes(view))return false;
    const root=el('div',null,'ls-root');hero(root,story,view==='overview');
    if(view==='overview'){
      transfer(root,story);previews(root,story);combo(root,story);
      const box=reportSection('Deck discovery is a separate, live experiment.', 'The current search changes decklists while keeping its trained pilots frozen. Follow those lists without mistaking deck evolution for new neural training.');
      const lanes=A(O(O(detail.discovery_report).discovery_experiment).lanes);if(lanes.length){const status=el('div',null,'ls-live-lanes');for(const lane of lanes){const s=O(lane.status),c=el('article');c.append(el('h3',laneName(lane.lane)),el('p',String(s.stage||'State not recorded').replaceAll('_',' ')),el('strong',F(lane.games)+' completed games'));status.append(c);}box.append(status);}
      box.append(link('Explore generated decks and family trees →','/?run=deck-transfer-20261126&view=decks','button dark'));root.append(box);
    }
    if(view==='learning'){
      strength(root,story);transfer(root,story);
      const skillHost=el('div'),decisionHost=el('div');root.append(skillHost,decisionHost);const choose=decisions(decisionHost,story);skills(skillHost,story,choose);combo(root,story);method(root,story);
    }
    parent.append(root);return true;
  }
  window.LearningStoryView={render};
})();
