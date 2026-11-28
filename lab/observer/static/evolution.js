'use strict';

// Presentation state survives the observer's regular refresh. Only saved records
// enter these views; selecting a deck never changes a training population.
const deckEvolutionSelections = new Map();

function evolutionCardCounts(deck) {
 const counts=new Map();
 for(const card of Array.isArray(deck?.cards)?deck.cards:[]){
  if(typeof card?.id!=='string'||!Number.isInteger(card.count)||card.count<1)continue;
  const old=counts.get(card.id);
  counts.set(card.id,{...card,count:(old?.count||0)+card.count});
 }
 return counts;
}
function evolutionCardDifference(parent,child) {
 const before=evolutionCardCounts(parent),after=evolutionCardCounts(child),added=[],removed=[];
 for(const id of new Set([...before.keys(),...after.keys()])){
  const old=before.get(id),now=after.get(id),delta=(now?.count||0)-(old?.count||0);
  if(delta>0)added.push({...now,count:delta,delta});
  if(delta<0)removed.push({...old,count:-delta,delta});
 }
 const order=(a,b)=>(a.name||a.id).localeCompare(b.name||b.id);
 return {added:added.sort(order),removed:removed.sort(order)};
}
function evolutionMatchup(row,reverse=false) {
 if(!row||typeof row!=='object')return null;
 const finite=v=>typeof v==='number'&&Number.isFinite(v),count=v=>Number.isInteger(v)&&v>=0;
 const games=row.scored_games??row.games;
 if(!finite(games)||games<=0||!finite(row.score)||row.score<0||row.score>1)return null;
 if(reverse&&(!count(row.wins)||!count(row.losses)||row.wins+row.losses!==games))return null;
 const ci=Array.isArray(row.interval)&&row.interval.length===2&&row.interval.every(v=>finite(v)&&v>=0&&v<=1)&&row.interval[0]<=row.interval[1]?row.interval:null;
 return {...row,score:reverse?row.losses/games:row.score,games,
  wins:reverse?row.losses:row.wins,losses:reverse?row.wins:row.losses,
  interval:reverse&&ci?[1-ci[1],1-ci[0]]:ci,reversed:reverse,
  deck_a:reverse?row.deck_b:row.deck_a,deck_b:reverse?row.deck_a:row.deck_b};
}
function evolutionMeasurementKey(row) {
 return JSON.stringify([row.pilot_id||'Not recorded',row.phase||'Not recorded']);
}
function evolutionRecordedScore(deck) {
 const score=typeof deck?.score==='number'?deck.score:deck?.score?.score;
 return typeof score==='number'&&Number.isFinite(score)&&score>=0&&score<=1?score:null;
}
function evolutionOrdered(decks) {
 return decks.slice().sort((a,b)=>Number(b.active===true)-Number(a.active===true)
  ||(Number.isFinite(b.mix_weight)?b.mix_weight:0)-(Number.isFinite(a.mix_weight)?a.mix_weight:0)
  ||(b.generation??-1)-(a.generation??-1)||a.id.localeCompare(b.id));
}

function renderDeckEvolution(parent,detail=state.detail) {
 const decks=arr(detail?.decks).filter(d=>d&&typeof d.id==='string');
 const sourceID=detail?.run?.id||'saved-records';
 const host=el('div',null,'evolution-explorer');
 parent.append(host);
 if(!decks.length){const box=panel('Deck evolution has not published lists yet','Actual ancestors, card changes and matchups appear when this run saves them.','DECK FAMILY TREE');empty(box,'No saved deck registry','There are no deck nodes to draw for this experiment.');host.append(box);return host;}
 const indexed=new Map(decks.map(d=>[d.id,d]));
 let ui=deckEvolutionSelections.get(sourceID);
 if(!ui){ui={deck:indexed.has(state.deck)?state.deck:evolutionOrdered(decks)[0].id,search:'',inks:'all',parent:'',cell:null,context:''};deckEvolutionSelections.set(sourceID,ui);}
 if(!indexed.has(ui.deck))ui.deck=evolutionOrdered(decks)[0].id;
 const setDeck=id=>{if(!indexed.has(id))return;ui.deck=id;ui.parent='';draw();};
 const pairs=[...new Set(decks.map(d=>deckInks(d).join('/')).filter(Boolean))].sort();

 function deckNode(deck,relation,small=false){
  const node=button('',()=>setDeck(deck.id),'ev-deck-node'+(deck.id===ui.deck?' selected':'')+(small?' compact':''));
  node.setAttribute('aria-pressed',String(deck.id===ui.deck));
  node.setAttribute('aria-label',`Inspect ${deck.id}, ${relation}${number(deck.generation)?', generation '+deck.generation:''}`);
  const head=el('div',null,'ev-node-head');head.append(el('span',relation,'ev-relation'),el('span',deck.active?'In current population':'Historical list','ev-population'));
  node.append(head,el('strong',deck.id,'ev-deck-id'),inkChips(deckInks(deck)));
  const art=el('div',null,'ev-node-cards');
  arr(deck.cards).slice().sort((a,b)=>(b.count||0)-(a.count||0)||(a.name||a.id).localeCompare(b.name||b.id)).slice(0,small?2:3).forEach(c=>art.append(picture(lookup(c))));
  if(art.childNodes.length)node.append(art);
  const facts=el('span',null,'ev-node-facts');
  if(number(deck.generation))facts.append(el('span','Generation '+fmt(deck.generation)));
  if(deck.active&&number(deck.mix_weight))facts.append(el('span',pct(deck.mix_weight)+' mix share'));
  node.append(facts);
  return node;
 }

 function draw(){
  host.replaceChildren();
  const selected=indexed.get(ui.deck);
  const tree=panel('Follow a deck’s family','Select a saved list to see its ancestors, nearby branches and exact card changes.','DECK EVOLUTION','ev-family-panel');
  const source=el('p',null,'ev-source');source.append(el('strong',sourceID));
  const judge=detail?.meta?.judge?.name||detail?.meta?.judge?.id;
  if(judge)source.append(document.createTextNode(' · judging player '+judge));
  source.append(document.createTextNode(' · '+fmt(decks.length)+' saved lists'));
  tree.append(source);
  const filters=el('div',null,'ev-filters');
  const searchLabel=el('label','Find a deck or card'),search=el('input');search.type='search';search.placeholder='Deck ID or card name';search.value=ui.search;
  search.addEventListener('change',()=>{ui.search=search.value;draw();});searchLabel.append(search);filters.append(searchLabel);
  select(filters,'Ink pair',[{value:'all',label:'Every ink pair'},...pairs.map(p=>({value:p,label:p.replaceAll('/',' / ')}))],ui.inks,v=>{ui.inks=v;draw();});
  let candidates=evolutionOrdered(decks).filter(d=>(ui.inks==='all'||deckInks(d).join('/')===ui.inks)&&(!ui.search||[d.id,d.name,...arr(d.cards).map(c=>c.name)].join(' ').toLowerCase().includes(ui.search.toLowerCase())));
  const options=candidates.slice(0,200);
  if(!options.some(d=>d.id===selected.id))options.unshift(selected);
  select(filters,'Inspect a saved list',options.map(d=>({value:d.id,label:d.id+' · '+deckInks(d).join('/')+(d.active?' · current':'')})),ui.deck,setDeck);
  tree.append(filters);
  if(!candidates.length)tree.append(el('p','No lists match the filter. The selected family remains visible.','subtle'));
  else if(candidates.length>200)tree.append(el('p',`Showing 200 of ${fmt(candidates.length)} matching lists in the picker. Search an exact deck ID to find any saved list.`,'subtle'));

  const path=[],seen=new Set([selected.id]);let cursor=selected;
  for(let depth=0;depth<3;depth++){
   const id=arr(cursor.parent_ids)[0],ancestor=indexed.get(id);
   if(!ancestor||seen.has(id))break;path.unshift(ancestor);seen.add(id);cursor=ancestor;
  }
  path.push(selected);
  const pathList=el('ol',null,'ev-lineage-path');pathList.setAttribute('aria-label','Recorded parent path to the selected deck');pathList.style.setProperty('--ev-path-columns',String(path.length));
  path.forEach((deck,i)=>{const li=el('li');li.append(deckNode(deck,deck.id===selected.id?'Selected deck':i===path.length-2?'Direct parent':'Earlier ancestor'));pathList.append(li);});
  tree.append(pathList);
  if(path.length===1)tree.append(el('p',arr(selected.parent_ids).length?'This snapshot does not contain the recorded parent.':'This list has no recorded parent.','subtle'));
  if(path.length===4&&arr(path[0].parent_ids).length)tree.append(el('p','Showing the nearest 3 ancestors. Select an earlier node to continue back through the saved history.','subtle'));
  const primaryParent=arr(selected.parent_ids)[0];
  const otherParents=arr(selected.parent_ids).slice(1).map(id=>indexed.get(id)).filter(Boolean);
  if(otherParents.length){const group=el('div',null,'ev-branch-group');group.append(el('h3','Additional recorded parents'));const row=el('div',null,'ev-neighbours');otherParents.slice(0,4).forEach(d=>row.append(deckNode(d,'Additional parent',true)));group.append(row);tree.append(group);}
  const siblings=primaryParent?evolutionOrdered(decks.filter(d=>d.id!==selected.id&&arr(d.parent_ids).includes(primaryParent))):[];
  const children=evolutionOrdered(decks.filter(d=>arr(d.parent_ids).includes(selected.id)));
  const branches=el('div',null,'ev-branches');
  for(const [title,items,label,limit] of [['Other children of this parent',siblings,'Sibling branch',3],['Children of the selected deck',children,'Child branch',4]]){
   const section=el('section',null,'ev-branch-group');section.append(el('h3',title+' · '+fmt(items.length)));
   if(items.length){const list=el('div',null,'ev-neighbours');items.slice(0,limit).forEach(d=>list.append(deckNode(d,label,true)));section.append(list);if(items.length>limit)section.append(el('p',`Showing ${limit} branches. Search another deck ID to inspect the rest.`,'subtle'));}
   else section.append(el('p','No such branch is present in this snapshot.','subtle'));
   branches.append(section);
  }
  tree.append(branches);
  tree.append(linkTo(sourceID,'decks','Open the selected deck’s full card list',selected.id));
  host.append(tree);
  renderChanges(selected);
  const full=el('details',null,'ev-full-deck panel');
  full.append(el('summary',`Read ${selected.id} · ${arr(selected.cards).reduce((n,c)=>n+(c.count||0),0)} cards`));
  full.open=sourceID===state.run&&state.deck===selected.id;
  const completeCards=arr(selected.cards).map(lookup).sort((a,b)=>(a.cost??99)-(b.cost??99)||(a.name||a.id).localeCompare(b.name||b.id));
  const fullCharts=el('div',null,'deck-charts'),curve=el('section'),types=el('section');
  deckCurve(curve,completeCards);deckComposition(types,completeCards);fullCharts.append(curve,types);full.append(fullCharts);
  const fullGrid=el('div',null,'card-grid');completeCards.forEach(c=>fullGrid.append(cardTile(c)));full.append(fullGrid);host.append(full);
  renderMatchups(selected);
 }

 function renderChanges(selected){
  const parents=arr(selected.parent_ids),valid=parents.filter(id=>indexed.has(id));
  if(!valid.includes(ui.parent))ui.parent=valid[0]||'';
  const box=panel('What changed in this list?','Card counts are compared directly with its saved parent.','EXACT CARD CHANGES','ev-changes-panel');
  if(valid.length>1){const controls=el('div',null,'ev-filters');select(controls,'Compare with parent',valid.map(id=>({value:id,label:id})),ui.parent,id=>{ui.parent=id;draw();});box.append(controls);}
  const prior=indexed.get(ui.parent);
  if(!prior){empty(box,parents.length?'The parent list is missing from this snapshot':'This is a starting list',parents.length?'Its card changes cannot be reconstructed from the saved deck registry.':'Select a child to see additions and removals.');host.append(box);return;}
  box.append(el('p',prior.id+' → '+selected.id,'ev-change-source'));
  const delta=evolutionCardDifference(prior,selected),columns=el('div',null,'ev-change-columns');
  for(const [label,cards,cls] of [['Removed',delta.removed,'removed'],['Added',delta.added,'added']]){
   const section=el('section',null,'ev-change-side '+cls),copies=cards.reduce((n,c)=>n+c.count,0);
   section.append(el('h3',label+' · '+fmt(copies)+' '+(copies===1?'copy':'copies')));
   if(cards.length){const grid=el('div',null,'ev-change-cards');cards.forEach(c=>grid.append(cardTile(c)));section.append(grid);}else section.append(el('p','No cards '+label.toLowerCase()+'.','subtle'));
   columns.append(section);
  }
  box.append(columns);
  if(selected.description)box.append(el('p',selected.description,'ev-recorded-description'));
  const measurements=el('div',null,'ev-parent-measurements');
  for(const deck of [prior,selected]){
   const item=el('div');item.append(el('strong',deck.id));
   const score=evolutionRecordedScore(deck),raw=obj(deck.score);
   item.append(el('span',score===null?'No recorded score':pct(score)+' recorded score'));
   if(raw.pilot_id||number(raw.generation))item.append(el('small',[raw.pilot_id,number(raw.generation)?'generation '+fmt(raw.generation):''].filter(Boolean).join(' · ')));
   measurements.append(item);
  }
  box.append(measurements,el('p','Scores from different generations or fields do not isolate the effect of this card change. The matchup map below keeps each recorded opponent visible.','subtle'));
  host.append(box);
 }

 function renderMatchups(selected){
  const raw=arr(detail.matchups).filter(r=>typeof r.deck_a==='string'&&typeof r.deck_b==='string'&&evolutionMatchup(r));
  const box=panel('Who beats whom?','Read across a row: that deck’s recorded win share against each column opponent. Select a cell for its sample and judging player.','MATCHUP MAP','ev-matchup-panel');
  if(!raw.length){empty(box,'No recorded deck matchups in this snapshot','Saved lists remain available above. Unknown matchups are never filled with a 50% guess.');host.append(box);return;}
  const contexts=new Map();raw.forEach(r=>{const key=evolutionMeasurementKey(r);if(!contexts.has(key))contexts.set(key,{label:[r.pilot_id||'Player not recorded',words(r.phase)].join(' · '),rows:[]});contexts.get(key).rows.push(r);});
  if(!contexts.has(ui.context))ui.context=[...contexts.keys()].sort((a,b)=>contexts.get(b).rows.length-contexts.get(a).rows.length)[0];
  const controls=el('div',null,'ev-filters');
  if(contexts.size>1)select(controls,'Separate measurement', [...contexts].map(([key,v])=>({value:key,label:v.label})),ui.context,v=>{ui.context=v;ui.cell=null;draw();});
  else controls.append(el('p',contexts.get(ui.context).label,'ev-source'));
  box.append(controls);
  const rows=contexts.get(ui.context).rows,index=new Map();
  rows.forEach(r=>{const key=r.deck_a+'\t'+r.deck_b,old=index.get(key);if(!old||(r.games||0)>(old.games||0))index.set(key,r);});
  const incident=new Set(rows.flatMap(r=>[r.deck_a,r.deck_b]));
  let shown=evolutionOrdered(decks.filter(d=>incident.has(d.id))).slice(0,8);
  if(!shown.some(d=>d.id===selected.id))shown=[selected,...shown.slice(0,7)];
  const cell=(a,b)=>a===b?null:evolutionMatchup(index.get(a+'\t'+b))||evolutionMatchup(index.get(b+'\t'+a),true);
  const visiblePairs=[];
  shown.forEach(a=>shown.forEach(b=>{const r=cell(a.id,b.id);if(r)visiblePairs.push({key:a.id+'\t'+b.id,record:r});}));
  if(!visiblePairs.some(c=>c.key===ui.cell))ui.cell=(visiblePairs.filter(c=>c.record.deck_a===selected.id).sort((a,b)=>b.record.games-a.record.games)[0]||visiblePairs[0])?.key||null;
  const scope=el('p',`Showing ${shown.length} decks with the selected list included. Other deck pairs remain in the original records.`,'subtle');box.append(scope);
  const scroll=el('div',null,'ev-matrix-scroll'),matrix=el('table',null,'ev-matrix');
  matrix.append(el('caption','Row deck versus column opponent · scored wins / (wins + losses) where recorded'));
  const head=el('thead'),hr=el('tr');hr.append(el('th','Row deck ↓ / opponent →'));
  shown.forEach(d=>{const th=el('th');th.scope='col';th.append(button(d.id,()=>setDeck(d.id),'ev-axis-button'));hr.append(th);});head.append(hr);matrix.append(head);
  const body=el('tbody');
  const available=[];
  shown.forEach(a=>{const tr=el('tr'),th=el('th');th.scope='row';const label=button(a.id,()=>setDeck(a.id),'ev-axis-button'+(a.id===selected.id?' selected':''));label.append(inkChips(deckInks(a)));th.append(label);tr.append(th);
   shown.forEach(b=>{const td=el('td'),record=cell(a.id,b.id),key=a.id+'\t'+b.id;
    if(record){available.push({key,record});const selectedCell=ui.cell===key,b=button(pct(record.score),()=>{ui.cell=key;draw();},'ev-heat-cell '+(record.score>=.5?'favourable':'unfavourable')+(selectedCell?' selected':''));
     b.style.setProperty('--ev-heat',Math.round(8+Math.abs(record.score-.5)*100)+'%');b.setAttribute('aria-label',a.id+' versus '+record.deck_b+': '+pct(record.score)+', '+fmt(record.games)+' scored games');b.setAttribute('aria-pressed',String(selectedCell));td.append(b);
    }else{const n=el('span',a.id===b.id?'·':'—','ev-unknown-cell');n.setAttribute('aria-label',a.id===b.id?'Same deck; no recorded matchup':'No recorded matchup for '+a.id+' versus '+b.id);td.append(n);}tr.append(td);
   });body.append(tr);
  });matrix.append(body);scroll.append(matrix);box.append(scroll);
  const legend=el('div',null,'ev-map-legend');legend.append(el('span','Below 50%','low'),el('span','50% = even among scored wins and losses'),el('span','Above 50%','high'),el('span','— Not recorded'));box.append(legend);
  let chosen=available.find(c=>c.key===ui.cell);
  if(!chosen){chosen=available.filter(c=>c.record.deck_a===selected.id).sort((a,b)=>b.record.games-a.record.games)[0]||available[0];if(chosen)ui.cell=chosen.key;}
  if(chosen){const r=chosen.record,notes=el('div',null,'ev-matchup-detail');notes.setAttribute('aria-live','polite');notes.append(el('h3',r.deck_a+' versus '+r.deck_b));
   const stats=el('div',null,'ev-matchup-stats');
   for(const [name,value] of [['Recorded win share',pct(r.score)],['Scored games',fmt(r.games)],['Wins / losses',number(r.wins)&&number(r.losses)?fmt(r.wins)+' / '+fmt(r.losses):'Not recorded'],['95% interval',Array.isArray(r.interval)?r.interval.map(pct).join('–'):'Not recorded']]){const item=el('div');item.append(el('span',name),el('strong',value));stats.append(item);}notes.append(stats);
   notes.append(el('p','Judging player: '+(r.pilot_id||'Not recorded')+' · purpose: '+words(r.phase),'subtle'));
   if(r.denominator)notes.append(el('p',r.denominator,'subtle'));
   if(r.reversed)notes.append(el('p','This direction reverses the recorded wins and losses; it does not add new games.','subtle'));
   if(r.draws==null||r.errors==null||r.unfinished==null)notes.append(el('p','Draw, error or unfinished totals are not supplied by this matchup record.','subtle'));
   const links=el('div',null,'ev-matchup-links');links.append(linkTo(sourceID,'decks','Open row deck',r.deck_a),linkTo(sourceID,'decks','Open opponent',r.deck_b));notes.append(links);box.append(notes);
  }
  host.append(box);
 }
 draw();
 return host;
}
