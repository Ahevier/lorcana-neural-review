'use strict';
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const palette={Amber:'#d7ad56',Amethyst:'#9b76b3',Emerald:'#4b987a',Ruby:'#b66066',Sapphire:'#5688b0',Steel:'#a4a6b0'};
let agentToken=window.PlayAgentRoom?(new URLSearchParams(location.hash.slice(1)).get('token')||sessionStorage.getItem('ink-lore-agent-token')||''):'';
if(agentToken){sessionStorage.setItem('ink-lore-agent-token',agentToken);history.replaceState(null,'',location.pathname);}
let colors=['Amber','Amethyst'], table=null, gameId=window.PlayAgentRoom?'agent-room':localStorage.getItem('ink-lore-table'), busy=false, timer=null, replacements=new Set(), held=false;
let gameBackend=localStorage.getItem('ink-lore-table-backend')||'local';
const sheet=$('sheet');
const UX=window.PlayInteraction;
let selectedRef=null, flow=null, autoTimer=null, lastTurn=null, drag=null, suppressClick=false;
let appView='play';
function setAppView(view){
 appView=view;const decks=view==='decks';
 $('builder').classList.toggle('hidden',!decks);$('welcome').classList.toggle('hidden',decks||!!table);$('game').classList.toggle('hidden',decks||!table);
 document.body.classList.toggle('in-game',!decks&&!!table);document.body.classList.toggle('in-builder',decks);
 $('nav-play').toggleAttribute('aria-current',!decks);if(!decks)$('nav-play').setAttribute('aria-current','page');
 $('nav-decks').toggleAttribute('aria-current',decks);if(decks)$('nav-decks').setAttribute('aria-current','page');
}
let autoResolve=!window.PlayAgentRoom&&localStorage.getItem('ink-lore-auto')!=='off';
const REF_HAND=i=>'hand:'+i, REF_BOARD=i=>'board:'+i;
function readyForInput(){return table&&table.access?.can_act!==false&&!table.opening&&!busy&&table.actor===0&&table.winner===null&&!table.error;}
function cancelFlow(){flow=null;selectedRef=null;render();}
function groupsFor(ref){return UX.group(UX.forCard(table.actions,ref));}
function hintFor(a){return a.label+(a.description?' · '+a.description:'');}
function startGroup(group){closeSheet();flow={actions:group.actions,used:[],verb:group.verb};advanceFlow();}
function advanceFlow(){
 if(!flow)return;
 const facet=UX.facet(flow.actions,flow.used);
 if(facet){flow.facet=facet;render();return;}
 if(flow.actions.length===1){const id=flow.actions[0].id;flow=null;selectedRef=null;act(id);return;}
 flow.facet=null;render();
}
function pickTarget(uid){if(!flow?.facet||!flow.facet.ids.includes(uid))return false;const key=flow.facet.key;flow.actions=UX.pick(flow.actions,key,uid);flow.used.push(key);advanceFlow();return true;}
function selectCard(cid,uid,index){
 if(flow?.facet){if(uid!==null&&pickTarget(uid))return;toast('Choose a highlighted card, or cancel.');return;}
 selectedRef=uid!==null?REF_BOARD(uid):REF_HAND(index);flow=null;render();
 if(!groupsFor(selectedRef).length)inspectCard(cid,uid,index);
}
function drawTargetLine(targetElement=null,point=null){
 const path=$('target-path');if(!path)return;
 const origin=document.querySelector('.card.selected-card')||document.querySelector('.card.effect-source');
 if(!origin||(!flow?.facet&&!drag)){path.setAttribute('d','');return;}
 const box=$('battlefield').getBoundingClientRect(),start=origin.getBoundingClientRect();
 let x2,y2;if(targetElement){const b=targetElement.getBoundingClientRect();x2=b.left+b.width/2;y2=b.top+b.height/2;}else if(point){x2=point.x;y2=point.y;}else{path.setAttribute('d','');return;}
 const x1=start.left+start.width/2-box.left,y1=start.top+start.height/2-box.top;x2-=box.left;y2-=box.top;
 path.setAttribute('d',`M ${x1} ${y1} Q ${(x1+x2)/2+25} ${(y1+y2)/2} ${x2} ${y2}`);
}
function renderInteraction(){
 const bar=$('interaction-bar');if(!table)return;
 let heading='',body='',buttons='';
 if(table.access?.can_act===false){heading='Watching · '+table.room.name;body='Read-only view from the AI’s seat. The board updates as it plays.';}
 else if(table.opening){heading='Your opening hand';body='Tap cards to replace them. Hold a card to read it.';}
 else if(table.winner!==null){heading=table.winner===0?'Victory':'Defeat';body='Every game tells you something. Try a new deck or another line.';buttons='<button class="primary" id="again">Play again ↗</button>';}
 else if(flow?.facet){heading=table.interaction?.required?table.effect?.title||flow.verb:flow.verb;body=flow.facet.key==='source'?(flow.actions[0]?.kind==='sing'?'Choose a highlighted singer.':'Choose a highlighted character to shift onto.'):'Choose a highlighted target on the board.';if(table.interaction?.required)body=table.effect?.step||body;buttons=flow.actions.filter(a=>a[flow.facet.key]==null).map(a=>`<button class="secondary" data-action="${a.id}">${esc(a.verb)}</button>`).join('')+'<button class="secondary" id="cancel-target">Cancel</button>';}
 else if(flow){heading=table.interaction?.required?table.effect?.title||flow.verb:flow.verb;body=table.interaction?.required?table.effect?.step:'Choose how to pay or how the card enters play.';buttons=flow.actions.map(a=>`<button class="intent" data-action="${a.id}">${esc(hintFor(a))}</button>`).join('')+'<button class="secondary" id="cancel-target">Cancel</button>';}
 else if(selectedRef){
 const [zone,i]=selectedRef.split(':');let cid;if(zone==='hand')cid=table.observation.players[0].hand[Number(i)];else cid=table.observation.players.flatMap(p=>p.board).find(b=>b.uid===Number(i))?.card;
 heading=cardInfo(cid).label;body='';const groups=groupsFor(selectedRef);
 buttons=groups.map((g,i)=>`<button class="intent ${g.kind==='ink'?'ink-intent':''}" data-group="${i}"><span>${esc(g.verb)}</span>${g.kind==='quest'?'<small>Gain lore ✦</small>':''}</button>`).join('');
 buttons+='<button class="info-intent" id="selected-info" aria-label="Read selected card">ⓘ</button><button class="info-intent" id="cancel-target" aria-label="Deselect card">×</button>';
 setTimeout(()=>{const info=$('selected-info');if(info)info.onclick=()=>inspectCard(cid,zone==='board'?Number(i):null,zone==='hand'?Number(i):null);},0);
 }
 else if(table.actor===0&&table.interaction?.required){heading=table.effect?.title||'Resolve the current effect';body=table.effect?.step||table.prompt;buttons='<button class="primary" id="effect-choose">Read effect & choices →</button>';}
 else if(table.actor===0){heading='Your turn';body='Tap a glowing card to play, quest, or challenge. Hold any card to read it.';}
 else{heading='Opponent’s turn';body='Watch the board. You’ll be prompted if a choice is yours.';}
 if(table.interaction?.required&&flow)buttons+='<button class="text-button" id="effect-review">Read effect & choices ↗</button>';
 bar.classList.remove('hidden');bar.innerHTML=`<div class="interaction-copy"><strong>${esc(heading)}</strong>${body?`<p>${esc(body)}</p>`:''}</div><div class="intent-row">${buttons}</div>`;
 if($('cancel-target'))$('cancel-target').onclick=cancelFlow;
 if($('effect-choose'))$('effect-choose').onclick=()=>openEffectChoices();
 if($('effect-review'))$('effect-review').onclick=()=>openEffectChoices();
 if($('again'))$('again').onclick=()=>$('menu').click();
 if(selectedRef&&!flow){const groups=groupsFor(selectedRef);bar.querySelectorAll('[data-group]').forEach(b=>b.onclick=()=>startGroup(groups[Number(b.dataset.group)]));}
 bindActions();drawTargetLine();
 const ink=$('you').querySelector('.resource');
 if(ink&&selectedRef?.startsWith('hand:')&&!flow){const group=groupsFor(selectedRef).find(g=>g.kind==='ink');if(group){ink.classList.add('ink-drop');ink.setAttribute('role','button');ink.setAttribute('tabindex','0');ink.setAttribute('aria-label','Ink selected card');ink.onclick=()=>startGroup(group);ink.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();startGroup(group);}};}}

}
function effectContextHTML(){
 const effect=table.effect||{},source=effect.source_card?cardInfo(effect.source_card):null;
 return `<div class="effect-context">${source?.image?`<img src="${esc(source.image)}" alt="${esc(source.label)}" class="effect-source-art">`:''}<div><span class="eyebrow">${table.observation.bag.length&&!table.observation.selection?'TRIGGERED ABILITIES':'CARD EFFECT'}</span><h2 class="sheet-title">${esc(effect.title||'Resolve the current effect')}</h2><p class="effect-step">${esc(effect.step||table.prompt)}</p></div></div>${effect.rules?`<details class="effect-card-text"><summary>Read the ability text</summary><p class="sheet-description">${esc(effect.rules)}</p></details>`:''}`;
}
function openEffectChoices(){
 if(!readyForInput()||!table.interaction?.required)return;
 const groups=UX.group(table.actions),boardGroups=groups.filter(g=>UX.facet(g.actions));
 openSheet(`${effectContextHTML()}${boardGroups.length?`<div class="board-choice-shortcuts">${boardGroups.map(g=>`<button class="secondary" data-effect-group="${groups.indexOf(g)}">${boardGroups.length===1?'Choose targets on the board':esc(g.actions[0].label)+' · choose on board'} ↗</button>`).join('')}</div>`:''}${table.actions.length>12?'<label class="sr-only" for="effect-search">Search effect choices</label><input type="search" id="effect-search" placeholder="Search card names or choices…">':''}<div class="effect-choices-heading"><h3>Your choices</h3><span id="effect-choice-count"></span></div><div id="effect-options"></div>`);
 let limit=60;
 const paint=()=>{
   const query=($('effect-search')?.value||'').toLocaleLowerCase(),matches=table.actions.filter(a=>(a.label+' '+(a.description||'')).toLocaleLowerCase().includes(query)),visible=matches.slice(0,limit);
   $('effect-choice-count').textContent=matches.length+' '+(matches.length===1?'choice':'choices');
   const cards=visible.filter(a=>a.choice_card),other=visible.filter(a=>!a.choice_card);
   $('effect-options').innerHTML=(cards.length?`<div class="effect-card-gallery">${cards.map(a=>`<button class="choice-card" data-action="${a.id}" aria-label="${esc(hintFor(a))}">${cardInfo(a.choice_card).image?`<img src="${esc(cardInfo(a.choice_card).image)}" alt="">`:''}<strong>${esc(cardInfo(a.choice_card).label)}</strong><span>${esc(a.label)}</span>${a.description?`<small>${esc(a.description)}</small>`:''}</button>`).join('')}</div>`:'')+actionList(other)+(matches.length>limit?`<button class="secondary full" id="more-effect-choices">Show more choices · ${matches.length-limit} remaining</button>`:'')+(!matches.length?'<p class="empty-hint">No choices match that search.</p>':'');
   bindActions();if($('more-effect-choices'))$('more-effect-choices').onclick=()=>{limit+=60;paint();};
 };
 paint();if($('effect-search'))$('effect-search').oninput=()=>{limit=60;paint();};
 document.querySelectorAll('[data-effect-group]').forEach(b=>b.onclick=()=>startGroup(groups[Number(b.dataset.effectGroup)]));
}
function syncInteraction(){
 if(!table)return;flow=null;selectedRef=null;
 if(lastTurn!==null&&lastTurn!==table.observation.turn){const banner=$('turn-banner');banner.textContent=table.observation.active===0?'YOUR TURN':'OPPONENT’S TURN';banner.classList.remove('hidden');setTimeout(()=>banner.classList.add('hidden'),1400);}
 lastTurn=table.observation.turn;
 const event=table.log[table.log.length-1];$('last-event').textContent=event?event.who+' · '+event.text:'';
 render();clearTimeout(autoTimer);
 if(appView!=='play'||!readyForInput()||table.opening)return;
 if(table.interaction?.required){
   const forced=autoResolve&&UX.forced(table);
   if(forced){autoTimer=setTimeout(()=>{if(!busy&&table.actions.some(a=>a.id===forced.id)&&!sheet.open)act(forced.id);},650);return;}
   openEffectChoices();
 }
}

function toast(message){$('toast').textContent=message;$('toast').classList.remove('hidden');setTimeout(()=>$('toast').classList.add('hidden'),6500);}
async function api(path,data){
 if(window.PlayAgentRoom){
  const route={'/api/table':'/agent/state','/api/action':'/agent/action','/api/mulligan':'/agent/mulligan','/api/advance':'/agent/advance'}[path.split('?')[0]];
  if(!route)throw Error('This private link controls only its assigned AI room.');
  const r=await fetch(route,{method:data?'POST':'GET',headers:{Authorization:'Bearer '+agentToken,...(data?{'Content-Type':'application/json'}:{})},body:data?JSON.stringify(data):undefined,credentials:'omit',cache:'no-store'});
  const v=await r.json();if(!r.ok)throw Error(v.error||'The AI room could not be updated.');return v.observation?UX.normalize(v):v;
 }
 const deployment=window.PlaytestBackend,remote=!!deployment&&location.origin===deployment.origin&&(path==='/api/new'||gameBackend===deployment.url),url=remote?deployment.url+path:path;
 const headers=data?{'Content-Type':'application/json'}:{};if(remote)headers.Authorization='Bearer '+deployment.key;
 const r=await fetch(url,{method:data?'POST':'GET',headers,body:data?JSON.stringify(data):undefined,credentials:remote?'omit':'same-origin',cache:'no-store'});
 let v;try{v=await r.json();}catch{throw Error('The server did not return a game. Refresh this page and try again.');}
 if(!r.ok)throw Error(v.error||'The table could not be updated.');
 if(path==='/api/new'&&v.id){gameBackend=remote?deployment.url:'local';localStorage.setItem('ink-lore-table-backend',gameBackend);}
 return v.observation?UX.normalize(v):v;
}
function colorPicker(){ $('colors').innerHTML=Object.entries(palette).map(([name,color])=>`<button type="button" class="color-dot ${colors.includes(name)?'selected':''}" style="--color:${color}" aria-label="${name}" aria-pressed="${colors.includes(name)}" data-color="${name}"></button>`).join('');$('colors').querySelectorAll('button').forEach(b=>b.onclick=()=>{const c=b.dataset.color;if(colors.includes(c)){if(colors.length>1)colors=colors.filter(v=>v!==c);}else{colors=[...colors.slice(-1),c];}colorPicker();});$('color-caption').textContent=colors.join(' + ');}
function openSheet(html){$('sheet-content').innerHTML=html;if(!sheet.open)sheet.showModal();}
function closeSheet(){if(sheet.open)sheet.close();}
$('close-sheet').onclick=closeSheet;sheet.addEventListener('click',e=>{if(e.target===sheet){const r=sheet.getBoundingClientRect();if(e.clientY<r.top||e.clientX<r.left||e.clientX>r.right)closeSheet();}});
function cardInfo(cid){return table?.cards[cid]||window.EffectPresentation?.context(table||{},window.PlayCatalog).card(cid)||{label:'Unknown card',type:'Card',source_text:'',cost:'?',colors:[]};}
function shortName(label){return label.split(' - ')[0];}
function cardHTML(cid,permanent=null,index=null){
 const c=cardInfo(cid),ref=permanent?REF_BOARD(permanent.uid):REF_HAND(index);
 const playable=readyForInput()&&UX.forCard(table.actions,ref).length>0;
 const target=flow?.facet&&permanent&&flow.facet.ids.includes(permanent.uid);
 const outcome=target?flow.actions.filter(a=>a[flow.facet.key]===permanent.uid).map(hintFor).join('; '):'';
 const faded=flow?.facet&&!target&&ref!==selectedRef;
 const damage=permanent?.damage||0,remaining=(permanent?.willpower??c.willpower??0)-damage;
 const stats=c.type==='Character'?`<span class="stat attack" title="Strength">${permanent?.strength??c.strength??0}</span><span class="stat health ${damage?'damage':''}" title="Remaining willpower">${Math.max(0,remaining)}</span><span class="stat lore" title="Lore">✦ ${permanent?.lore??c.lore??0}</span>`:c.type==='Location'?`<span class="stat health ${damage?'damage':''}">♥ ${Math.max(0,remaining)}</span><span class="stat lore">✦ ${permanent?.lore??c.lore??0}</span>`:`<span>${esc(c.type)}</span>`;
 const cls=['card',permanent?'board-card':'hand-card',c.type==='Character'&&permanent?'character-token':'',permanent&&!permanent.ready?'exerted':'',playable?'playable':'',target?'valid-target':'',faded?'unavailable-target':'',ref===selectedRef?'selected-card':'',index!==null&&replacements.has(index)?'selected-mulligan':''].filter(Boolean).join(' ');
 return `<button class="${cls}" data-card="${esc(cid)}" data-ref="${ref}" ${permanent?`data-uid="${permanent.uid}"`:`data-index="${index}"`} style="--card-color:${palette[c.colors?.[0]]||'#302744'}" aria-label="${esc(c.label)}${damage?', '+damage+' damage':''}${permanent&&!permanent.ready?', exerted':''}${target?', legal target: '+esc(outcome):''}" ${outcome?`title="${esc(outcome)}"`:''} aria-pressed="${ref===selectedRef||!!target}">${c.image?`<img src="${esc(c.image)}" loading="lazy" draggable="false" alt="" onerror="this.remove()">`:''}<span class="shade"></span>${!permanent?`<span class="card-cost">${esc(c.cost)}</span>`:''}${permanent&&!permanent.dry&&c.type==='Character'?'<span class="card-tag">Drying</span>':''}${permanent?.under?.length?`<span class="under-count">▱ ${permanent.under.length}</span>`:''}<span class="card-name">${esc(shortName(c.label))}</span><span class="card-stats">${stats}</span>${target?'<span class="target-reticle">⌖</span>':''}${permanent&&!permanent.ready?'<span class="resting-label">Exerted</span>':''}</button>`;
}
function playerHTML(p,seat){return `<div class="avatar">${seat?'☾':'✦'}</div><div><div class="player-name">${seat?'Practice bot':'You'}</div><div class="player-sub">${p.deck_size} in deck · ${p.hand_size} in hand <button class="text-button discard-link" data-seat="${seat}" style="padding:0 0 0 5px;min-height:20px">${p.discard.length} discarded ↗</button></div></div><div class="lore-counter"><strong>${p.lore}</strong><span>LORE<br>/ 20</span></div><div class="resource" aria-label="${p.ready_ink} ready ink of ${p.ink_size}">◈ ${p.ready_ink}<small>/ ${p.ink_size}</small>${p.ink_drops?`<span title="Ink drops"> · ${p.ink_drops}●</span>`:''}</div>`;}
function bindCards(container){container.querySelectorAll('.card').forEach((b,position)=>{
 if(container.id==='hand')b.style.setProperty('--tilt',((position-(container.children.length-1)/2)*2.3)+'deg');
 let hold,start=null,moved=false;
 const uid=b.dataset.uid?Number(b.dataset.uid):null,index=b.dataset.index!==undefined?Number(b.dataset.index):null;
 b.onpointerdown=e=>{b.setPointerCapture?.(e.pointerId);held=false;moved=false;start={x:e.clientX,y:e.clientY};hold=setTimeout(()=>{if(!moved){held=true;inspectCard(b.dataset.card,uid,index);}},550);};
 b.onpointermove=e=>{
  if(!start)return;const dx=e.clientX-start.x,dy=e.clientY-start.y;
  if(Math.hypot(dx,dy)>12){clearTimeout(hold);moved=true;}
  if(!drag&&moved&&Math.abs(dy)>30&&readyForInput()){
    const actions=UX.forCard(table.actions,b.dataset.ref);
    const kind=uid!==null?'challenge':'play',group=UX.group(actions).find(g=>g.kind===kind)||(uid===null?UX.group(actions).find(g=>g.kind==='ink'):null);
    if(group){selectedRef=b.dataset.ref;flow={actions:group.actions,used:[],verb:group.verb,facet:UX.facet(group.actions)};drag={group,uid,ref:b.dataset.ref};b.classList.add('selected-card');renderInteraction();document.querySelectorAll('.card[data-uid]').forEach(el=>el.classList.toggle('valid-target',!!flow.facet?.ids.includes(Number(el.dataset.uid))));}
  }
  if(drag){e.preventDefault();drawTargetLine(null,{x:e.clientX,y:e.clientY});}
 };
 b.onpointerup=e=>{clearTimeout(hold);start=null;
  if(drag){suppressClick=true;setTimeout(()=>{suppressClick=false;},300);const hit=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-uid]');const field=$('own-board').getBoundingClientRect();const within=e.clientX>=field.left&&e.clientX<=field.right&&e.clientY>=field.top&&e.clientY<=field.bottom;const drop=drag;drag=null;
   if(drop.uid!==null&&hit&&pickTarget(Number(hit.dataset.uid)))return;
   if(drop.uid===null&&within&&drop.group.kind==='play'){advanceFlow();return;}
   const ink=$('you').querySelector('.resource')?.getBoundingClientRect();
   if(drop.uid===null&&ink&&e.clientX>=ink.left&&e.clientX<=ink.right&&e.clientY>=ink.top&&e.clientY<=ink.bottom){const g=groupsFor(drop.ref).find(g=>g.kind==='ink');if(g){startGroup(g);return;}}
   cancelFlow();return;
  }
 };
 b.onpointerleave=()=>clearTimeout(hold);
 b.onpointercancel=()=>{clearTimeout(hold);start=null;if(drag){drag=null;cancelFlow();}};
 b.onclick=()=>{if(suppressClick){suppressClick=false;return;}if(held){held=false;return;}if(moved)return;
  if(table.opening&&index!==null){replacements.has(index)?replacements.delete(index):replacements.add(index);render();}else selectCard(b.dataset.card,uid,index);
 };
 b.onmouseenter=()=>{if(flow?.facet&&uid!==null&&flow.facet.ids.includes(uid))drawTargetLine(b);};
 b.onmouseleave=()=>{if(!drag)drawTargetLine();};
});}
function render(){if(!table)return;document.body.classList.add('in-game');const o=table.observation;const ours=o.players[0],theirs=o.players[1];$('welcome').classList.add('hidden');$('game').classList.remove('hidden');$('opponent').innerHTML=playerHTML(theirs,1);$('you').innerHTML=playerHTML(ours,0);$('hand').innerHTML=ours.hand.map((c,i)=>cardHTML(c,null,i)).join('')||'<p class="empty-hint">Your hand is empty.</p>';$('enemy-board').innerHTML=theirs.board.map(b=>cardHTML(b.card,b)).join('')||'<div class="board-empty">A story waiting to unfold</div>';$('own-board').innerHTML=ours.board.map(b=>cardHTML(b.card,b)).join('')||'<div class="board-empty">Your next chapter starts here</div>';[$('hand'),$('enemy-board'),$('own-board')].forEach(bindCards);$('hand-count').textContent=ours.hand_size;$('turn-label').textContent='TURN '+o.turn;$('hand-hint').textContent=table.opening?'Tap to replace · hold to read':'Tap to select · hold to read';const yourMove=table.access?.can_act!==false&&table.actor===0&&!busy&&!table.error;let status=table.access?.can_act===false?'Watching AI':table.opening?'Choose your opening hand':yourMove?'Your turn':'Opponent’s turn';if(table.winner!==null)status=table.winner===0?'Victory':'Defeat';if(table.budget_exhausted)status='Practice limit reached';$('status').textContent=status;$('status').classList.toggle('active',yourMove);$('undo').disabled=busy||!table.can_undo;$('choices').disabled=busy||table.opening||!yourMove||table.winner!==null;$('choices').firstChild.textContent=o.selection||o.pending.length||o.bag.length?'Choose effect ':'More ';$('action-count').textContent=table.actions.length;$('end-turn').textContent=table.opening?(replacements.size?`Replace ${replacements.size} →`:'Keep hand →'):'End turn →';$('end-turn').disabled=table.access?.can_act===false||busy||table.winner!==null||(!table.opening&&!table.actions.some(a=>a.kind==='end'));$('notice').textContent=table.error|| (table.budget_exhausted?'This practice game reached its move limit. Start a new table.':'');$('notice').classList.toggle('hidden',!table.error&&!table.budget_exhausted);document.querySelectorAll('.discard-link').forEach(b=>b.onclick=()=>showDiscard(Number(b.dataset.seat)));renderInteraction();setAppView(appView);}
function actionList(actions){return `<div class="action-list">${actions.map(a=>`<button class="action-choice ${a.kind==='end'?'end':''}" data-action="${a.id}"><span class="action-copy"><strong>${esc(a.label)}</strong>${a.description?`<small>${esc(a.description)}</small>`:''}</span><span class="arrow">↗</span></button>`).join('')}</div>`;}
function bindActions(){document.querySelectorAll('[data-action]').forEach(b=>{b.disabled=table?.access?.can_act===false;b.onclick=()=>act(Number(b.dataset.action));});}
function showActions(filter=null){if(!table)return;const all=filter||table.actions;openSheet(`<h2 class="sheet-title">${table.observation.selection||table.observation.pending.length||table.observation.bag.length?'Your choice':'Find your next move'}</h2><p class="sheet-description">${esc(table.prompt)}</p><input type="search" class="search" id="action-search" placeholder="Filter choices…" aria-label="Filter legal choices"><div id="filtered-actions"></div>`);const update=()=>{const query=$('action-search').value.toLowerCase();const matches=all.filter(a=>a.label.toLowerCase().includes(query));let count=80;const paint=()=>{$('filtered-actions').innerHTML=actionList(matches.slice(0,count))+(matches.length>count?`<button id="more-actions" class="secondary full" style="margin-top:12px">Show more (${matches.length-count} remaining)</button>`:'')+(!matches.length?'<p class="empty-hint">No matching legal choices.</p>':'');bindActions();if($('more-actions'))$('more-actions').onclick=()=>{count+=80;paint();};};paint();};$('action-search').oninput=update;update();}
function inspectCard(cid,uid,index){const c=cardInfo(cid);let actions=[];if(!table.opening){actions=table.actions.filter(a=>uid!==null?(a.source===uid||a.target===uid):index!==null&&a.index===index&&['ink','play','sing','shift','begin_singing'].includes(a.kind)&&a.zone!=='discard');}openSheet(`<div class="inspect-top">${c.image?`<img class="inspect-art" src="${esc(c.image)}" alt="${esc(c.label)}">`:''}<div><h2 class="sheet-title">${esc(c.label)}</h2><span class="chip">${esc(c.type)}</span><span class="chip">${esc(c.cost)} ink</span>${(c.colors||[]).map(x=>`<span class="chip">${esc(x)}</span>`).join('')}<p class="muted">${(c.classifications||[]).map(esc).join(' · ')}</p></div></div><p class="sheet-description">${esc(c.source_text||'No abilities. Let the story unfold.')}</p>${actions.length?actionList(actions.slice(0,40)):`<p class="empty-hint">${table.opening?'Close this card and tap it in your hand to mark it for replacement.':'No legal actions involving this card right now.'}</p>`}${actions.length>40?'<button class="secondary full" id="all-card-actions">See all choices</button>':''}`);bindActions();if($('all-card-actions'))$('all-card-actions').onclick=()=>showActions(actions);}
function showDiscard(seat){const p=table.observation.players[seat];openSheet(`<h2 class="sheet-title">${seat?'Opponent’s':'Your'} discard</h2>${p.discard.length?p.discard.map(cid=>`<div class="log-entry"><strong>${esc(cardInfo(cid).label)}</strong><p class="muted">${esc(cardInfo(cid).source_text||'No abilities.')}</p></div>`).join(''):'<p class="empty-hint">No cards here yet.</p>'}`);}
function showLog(){openSheet(`<h2 class="sheet-title">The story so far</h2><p class="sheet-meta">Core snapshot · ${table.counts.executable_cards} / ${table.counts.eligible_cards} complete cards · catalog ${esc(table.catalog)}</p>${[...table.log].reverse().map(row=>`<div class="log-entry"><small>TURN ${row.turn} · ${esc(row.who).toUpperCase()} · LORE ${row.lore.join(' / ')}</small>${esc(row.text)}</div>`).join('')||'<p class="empty-hint">Your first move starts the story.</p>'}`);}
async function request(path,extra={}){if(busy||!gameId||table?.access?.can_act===false)return;busy=true;clearTimeout(timer);render();try{const result=await api(path,{id:gameId,revision:table.revision,...extra});table=result;render();}catch(e){toast(e.message);try{table=await api('/api/table?id='+encodeURIComponent(gameId));render();}catch{}}finally{busy=false;syncInteraction();scheduleBot();}}
async function act(id){closeSheet();flow=null;selectedRef=null;await request('/api/action',{action:id});}
function scheduleBot(){clearTimeout(timer);if(appView==='play'&&table&&table.access?.can_act!==false&&!table.opening&&table.actor===1&&table.winner===null&&!table.error&&!table.budget_exhausted)timer=setTimeout(()=>request('/api/advance'),250);}
$('end-turn').onclick=()=>{if(table.opening)request('/api/mulligan',{indices:[...replacements]});else{const end=table.actions.find(a=>a.kind==='end');if(end)act(end.id);}};
$('undo').onclick=()=>{closeSheet();request('/api/undo');};$('choices').onclick=()=>table.interaction?.required?openEffectChoices():showActions();$('log-toggle').onclick=showLog;
function leaveTable(){clearTimeout(timer);clearTimeout(autoTimer);flow=null;selectedRef=null;gameId=null;table=null;replacements.clear();localStorage.removeItem('ink-lore-table');closeSheet();setAppView('play');window.DeckUI?.refreshHome();}
function confirmNewTable(){
 if(!table){leaveTable();return;}
 openSheet('<h2 class="sheet-title">Start a new table?</h2><p class="sheet-description">Return to deck selection and leave this game.</p><div class="confirm-actions"><button class="secondary" id="keep-game">Keep playing</button><button class="primary" id="leave-game">Choose a deck</button></div>');
 $('keep-game').onclick=closeSheet;$('leave-game').onclick=leaveTable;
}
$('menu').onclick=()=>{openSheet(`<h2 class="sheet-title">Your playtest table</h2><p class="sheet-description">Unofficial Lorcana practice. Play against a basic practice bot using the rules engine’s legal moves.</p>${table?`<p class="sheet-meta">${table.counts.executable_cards} of ${table.counts.eligible_cards} Core cards available in this game.</p><button class="action-choice full" id="menu-log">Game log <span>↗</span></button>`:''}<button class="action-choice full" id="menu-decks">Deck library <span>↗</span></button><label class="auto-setting"><input type="checkbox" id="auto-resolve" ${autoResolve?'checked':''}> Automatically resolve forced effects</label><button class="action-choice full" id="menu-new">New game <span>↗</span></button><p class="muted">Add to Home Screen for a full-screen table. Your game resumes in this browser while the Mac is online.</p>`);if($('menu-log'))$('menu-log').onclick=showLog;$('menu-decks').onclick=()=>window.DeckUI.open();$('auto-resolve').onchange=e=>{autoResolve=e.target.checked;localStorage.setItem('ink-lore-auto',autoResolve?'on':'off');};$('menu-new').onclick=confirmNewTable;};
$('new-game').onsubmit=async e=>{e.preventDefault();if(busy)return;if(colors.length!==2){toast('Choose two ink colors.');return;}busy=true;$('start').disabled=true;$('start').textContent='Shuffling…';try{const result=await api('/api/new',{colors,deck:$('deck').value});gameId=result.id;localStorage.setItem('ink-lore-table',gameId);table=result;setAppView('play');lastTurn=null;flow=null;selectedRef=null;clearTimeout(autoTimer);$('last-event').textContent='';replacements.clear();render();}catch(e){toast(e.message);}finally{busy=false;$('start').disabled=false;$('start').innerHTML='Shuffle & play <span>↗</span>';render();}};
async function resume(){colorPicker();if(gameId){try{table=await api('/api/table?id='+encodeURIComponent(gameId));syncInteraction();scheduleBot();}catch(e){if(window.PlayAgentRoom){$('welcome').classList.add('hidden');openSheet(`<h2 class="sheet-title">AI room unavailable</h2><p class="sheet-description">${esc(e.message)}</p>`);}else localStorage.removeItem('ink-lore-table');gameId=null;}}}
document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(timer);clearTimeout(autoTimer);}else if(gameId&&!busy){api('/api/table?id='+encodeURIComponent(gameId)).then(v=>{table=v;syncInteraction();scheduleBot();}).catch(e=>toast(e.message));}});
resume();
