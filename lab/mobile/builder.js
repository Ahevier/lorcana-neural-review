/* Deck library UI. Persistence is local to this browser and this site. */
(()=>{
 'use strict';
 const M=window.DeckModel, pool=window.PlayCatalog.cards, byId=M.index(pool);
 const STORE='ink-lore-decks-v1';
 let library;try{library=M.read(localStorage.getItem(STORE),pool);}catch{library=M.read(null,pool);}
 let active=null,shown=40,filters={query:'',colors:[],type:'',cost:'',sort:'cost',inkable:false};
 let restore=null;
 const label=d=>d.name.trim()||'Untitled deck';
 const inkPips=inks=>inks.map(ink=>`<span class="ink-pip" style="--ink-color:${palette[ink]}" title="${esc(ink)}"></span>`).join('');
 function save(){
   if(active){active.updated=Date.now();library.active=active.id;}
   try{localStorage.setItem(STORE,JSON.stringify(library));$('deck-save-state').textContent='Saved on this device';}
   catch{$('deck-save-state').textContent='Storage is unavailable. Export your list to keep it.';}
   renderLibrary();refreshHome();
 }
 function create(){
   active={id:crypto.randomUUID(),name:'Untitled deck',cards:{},updated:Date.now()};
   library.decks.push(active);save();renderDeck();renderCatalog();
 }
 function choose(id){active=library.decks.find(d=>d.id===id)||null;if(!active)return;save();renderDeck();renderCatalog();}
 function open(){
   clearTimeout(timer);clearTimeout(autoTimer);setAppView('decks');closeSheet();
   if(!active)active=library.decks.find(d=>d.id===library.active)||library.decks[0];
   if(!active)create();else{renderLibrary();renderDeck();renderCatalog();}
 }
 function renderLibrary(){
   $('deck-library').innerHTML=library.decks.map(d=>{const s=M.summary(d,pool);return `<button class="deck-tab ${d.id===active?.id?'current':''}" data-deck-id="${esc(d.id)}" aria-pressed="${d.id===active?.id}"><span class="deck-tab-name">${esc(label(d))}</span><span class="deck-tab-meta">${inkPips(s.colors)}<span>${s.total} cards</span></span></button>`;}).join('');
   $('deck-library').querySelectorAll('[data-deck-id]').forEach(b=>b.onclick=()=>choose(b.dataset.deckId));
 }
 function refreshHome(){
   const select=$('saved-deck-select'),selected=select.value;
   select.innerHTML='<option value="">Random practice deck</option>'+library.decks.map(d=>`<option value="${esc(d.id)}">${esc(label(d))} · ${M.summary(d,pool).total} cards</option>`).join('');
   if(library.decks.some(d=>d.id===selected))select.value=selected;
   updateSelectedDeck();
 }
 function updateSelectedDeck(){
   const d=library.decks.find(d=>d.id===$('saved-deck-select').value);
   $('random-colors').classList.toggle('hidden',!!d);
   if(d){
     $('deck').value=M.exportText(d,pool);const s=M.summary(d,pool);
     $('selected-deck-note').textContent=s.legal?`${s.total} cards · ${s.colors.join(' / ')} · Ready to play`:s.errors.join(' ');
     $('start').disabled=busy||!s.legal;
     const inks=[...s.colors];for(const ink of Object.keys(palette))if(!inks.includes(ink)&&inks.length<2)inks.push(ink);
     if(inks.length===2){colors=inks;colorPicker();}
   }else{
     $('start').disabled=busy;
     $('selected-deck-note').textContent='Choose two ink colors for a random legal deck.';
     if($('deck').dataset.savedDeck)$('deck').value='';
   }
   $('deck').dataset.savedDeck=d?.id||'';
 }
 function change(id,delta){
   if(!active)return;
   try{
     const updated=M.change(active,id,delta,pool);active.cards=updated.cards;
     save();renderDeck();updateCardCounters();
   }catch(e){toast(e.message);}
 }
 function updateCardCounters(){
   $('catalog-grid').querySelectorAll('[data-card-count]').forEach(el=>el.textContent=active.cards[el.dataset.cardCount]||0);
   $('catalog-grid').querySelectorAll('[data-add-card]').forEach(b=>b.disabled=(active.cards[b.dataset.addCard]||0)>=4);
   $('catalog-grid').querySelectorAll('[data-remove-card]').forEach(b=>b.disabled=!active.cards[b.dataset.removeCard]);
 }
 function renderDeck(){
   if(!active)return;
   $('deck-name').value=active.name;
   const s=M.summary(active,pool),max=Math.max(1,...s.curve);
   $('mobile-deck-count').textContent=s.total;
   $('deck-overview').innerHTML=`<div class="deck-totals"><div><strong>${s.total}</strong><span> cards · 60 minimum</span></div><span class="deck-legality ${s.legal?'legal':''}">${s.legal?'Ready to play':'Draft'}</span></div><div class="deck-ink-line">${inkPips(s.colors)}<span>${esc(s.colors.join(' / ')||'Choose cards to find your colors')}</span></div><div class="ink-curve" aria-label="Ink cost distribution">${s.curve.map((count,cost)=>`<div class="curve-column" title="${cost===8?'8 or more':cost} ink: ${count} cards"><span class="curve-count">${count||''}</span><div class="curve-well"><span style="--bar-size:${count/max*100}%"></span></div><span>${cost===8?'8+':cost}</span></div>`).join('')}</div><div class="deck-facts"><span>${s.inkable} inkable</span><span>${s.total-s.inkable} uninkable</span><span>${s.unique} unique</span></div>`;
   const rows=M.entries(active,pool).sort((a,b)=>(a.card?.cost||0)-(b.card?.cost||0)||(a.card?.label||a.id).localeCompare(b.card?.label||b.id));
   $('deck-rows').innerHTML=rows.length?rows.map(r=>`<div class="deck-row" style="--row-ink:${palette[r.card?.colors?.[0]]||'#8f9a93'}"><button class="deck-row-card" data-preview-card="${esc(r.id)}" aria-label="Read ${esc(r.card?.label||r.id)}">${r.card?.image?`<img src="${esc(r.card.image)}" loading="lazy" alt="">`:''}<span class="row-cost">${esc(r.card?.cost??'?')}</span><span>${esc(r.card?.label||'Unavailable card')}</span></button><div class="quantity-control"><button data-minus="${esc(r.id)}" aria-label="Remove one ${esc(r.card?.label||r.id)}">−</button><span>${r.count}</span><button data-plus="${esc(r.id)}" ${r.count>=4?'disabled':''} aria-label="Add one ${esc(r.card?.label||r.id)}">+</button></div></div>`).join(''):'<div class="empty-deck"><span class="empty-deck-mark">✦</span><h3>Begin with a card.</h3><p>Browse the catalog and tap + to add it to your deck.</p></div>';
   $('deck-rows').querySelectorAll('[data-minus]').forEach(b=>b.onclick=()=>change(b.dataset.minus,-1));
   $('deck-rows').querySelectorAll('[data-plus]').forEach(b=>b.onclick=()=>change(b.dataset.plus,1));
   $('deck-rows').querySelectorAll('[data-preview-card]').forEach(b=>b.onclick=()=>preview(b.dataset.previewCard));
   $('deck-validation').textContent=s.legal?'Ready to play · Core format.':s.errors.join(' ');
   $('play-deck').disabled=!s.legal||busy;
   $('export-deck').disabled=!s.total;
   $('restore-deck').classList.toggle('hidden',!restore);
 }
 function renderCatalog(){
   const matches=M.filter(pool,filters),visible=matches.slice(0,shown);
   $('catalog-count').textContent=`${matches.length.toLocaleString()} card${matches.length===1?'':'s'}`;
   $('catalog-grid').innerHTML=visible.map(c=>`<article class="collection-card"><button class="catalog-art" data-preview-card="${esc(c.id)}" aria-label="Read ${esc(c.label)}">${c.image?`<img src="${esc(c.image)}" loading="lazy" alt="" draggable="false">`:'<span class="missing-art">Card art unavailable</span>'}<span class="catalog-cost">${c.cost}</span></button><div class="collection-card-name">${esc(c.label)}</div><div class="collection-card-bottom"><span class="catalog-card-type">${esc(c.song?'Song':c.type)}</span><div class="quantity-control"><button data-remove-card="${esc(c.id)}" aria-label="Remove one ${esc(c.label)}" ${active?.cards[c.id]?'':'disabled'}>−</button><span data-card-count="${esc(c.id)}">${active?.cards[c.id]||0}</span><button data-add-card="${esc(c.id)}" aria-label="Add one ${esc(c.label)}" ${(active?.cards[c.id]||0)>=4?'disabled':''}>+</button></div></div></article>`).join('')||'<div class="catalog-empty"><h3>No cards match.</h3><p>Try another name, ability, or ink filter.</p><button class="secondary" id="empty-reset">Clear filters</button></div>';
   $('catalog-grid').querySelectorAll('[data-preview-card]').forEach(b=>b.onclick=()=>preview(b.dataset.previewCard));
   $('catalog-grid').querySelectorAll('[data-add-card]').forEach(b=>b.onclick=()=>change(b.dataset.addCard,1));
   $('catalog-grid').querySelectorAll('[data-remove-card]').forEach(b=>b.onclick=()=>change(b.dataset.removeCard,-1));
   if($('empty-reset'))$('empty-reset').onclick=resetFilters;
   $('load-cards').classList.toggle('hidden',matches.length<=shown);$('catalog-grid').scrollTop=0;
   $('load-cards').textContent=`Show more cards · ${Math.max(0,matches.length-shown)} remaining`;
 }
 function preview(id){
   const c=byId.get(id);if(!c){toast('This card is not in the current catalog.');return;}
   const count=active?.cards[id]||0;
   openSheet(`<div class="builder-card-preview"><img class="preview-card-art" src="${esc(c.image||'')}" alt="${esc(c.label)}"><div><span class="eyebrow">${esc(c.colors.join(' / '))}</span><h2 class="sheet-title">${esc(c.label)}</h2><p class="sheet-meta">${c.cost} ink · ${esc(c.song?'Song':c.type)} · ${c.inkable?'Inkable':'Uninkable'}</p><p class="sheet-description rules-text">${esc(c.source_text||'No abilities.')}</p>${c.type==='Character'?`<p class="sheet-meta">${c.strength} strength · ${c.willpower} willpower · ${c.lore} lore</p>`:''}<p class="muted">${count} of 4 copies in ${esc(label(active))}</p><button class="primary full" id="preview-add" ${count>=4?'disabled':''}>${count>=4?'Four copies added':'Add to deck'} <span>+</span></button></div></div>`);
   $('preview-add').onclick=()=>{change(id,1);preview(id);};
 }
 function renderInkFilters(){
   $('catalog-inks').innerHTML=`<button class="ink-filter ${filters.colors.length?'':'selected'}" data-all-inks aria-pressed="${!filters.colors.length}">All inks</button>`+Object.entries(palette).map(([ink,color])=>`<button class="ink-filter ${filters.colors.includes(ink)?'selected':''}" data-filter-ink="${ink}" aria-pressed="${filters.colors.includes(ink)}"><span class="ink-pip" style="--ink-color:${color}"></span>${ink}</button>`).join('');
   $('catalog-inks').querySelector('[data-all-inks]').onclick=()=>{filters.colors=[];renderInkFilters();shown=40;renderCatalog();};
   $('catalog-inks').querySelectorAll('[data-filter-ink]').forEach(b=>b.onclick=()=>{const ink=b.dataset.filterInk;filters.colors=filters.colors.includes(ink)?filters.colors.filter(c=>c!==ink):[...filters.colors,ink];renderInkFilters();shown=40;renderCatalog();});
 }
 function resetFilters(){filters={query:'',colors:[],type:'',cost:'',sort:'cost',inkable:false};$('card-search').value='';$('filter-type').value='';$('filter-cost').value='';$('filter-sort').value='cost';$('filter-inkable').checked=false;shown=40;renderInkFilters();renderCatalog();}
 function importDeck(){
   openSheet(`<span class="eyebrow">BRING YOUR OWN IDEAS</span><h2 class="sheet-title">Import a deck</h2><p class="sheet-description">Paste one card per line, with its quantity and full name. This replaces the cards in ${esc(label(active))}. Short lists can be saved as drafts.</p><label class="sr-only" for="import-text">Deck list to import</label><textarea id="import-text" rows="9" placeholder="4 Character Name - Version&#10;4 Another Card - Version"></textarea><p class="import-error hidden" id="import-error" role="alert"></p><button class="primary full" id="confirm-import">Replace deck <span>↗</span></button>`);
   $('confirm-import').onclick=()=>{try{const parsed=M.parse($('import-text').value,pool);active.cards=parsed;save();renderDeck();renderCatalog();closeSheet();toast('Deck imported.');}catch(e){$('import-error').textContent=e.message;$('import-error').classList.remove('hidden');}};
 }
 function exportDeck(){
   openSheet(`<h2 class="sheet-title">${esc(label(active))}</h2><p class="sheet-description">Copy this list to another device or share it. Decks saved here stay in this browser.</p><label class="sr-only" for="export-text">Exported deck list</label><textarea id="export-text" rows="10" readonly>${esc(M.exportText(active,pool))}</textarea><button class="primary full" id="copy-deck">Copy deck list <span>↗</span></button>`);
   $('copy-deck').onclick=async()=>{try{await navigator.clipboard.writeText($('export-text').value);$('copy-deck').textContent='Copied';}catch{$('export-text').select();toast('Select and copy the deck list.');}};
 }
 function deleteDeck(){
   const target=active;
   openSheet(`<h2 class="sheet-title">Delete ${esc(label(target))}?</h2><p class="sheet-description">You can restore the most recently deleted deck until you leave this page.</p><div class="confirm-actions"><button class="secondary" id="keep-deck">Keep deck</button><button class="danger-button" id="confirm-delete">Delete deck</button></div>`);
   $('keep-deck').onclick=closeSheet;
   $('confirm-delete').onclick=()=>{restore=structuredClone(target);library.decks=library.decks.filter(d=>d.id!==target.id);active=library.decks[0];closeSheet();if(!active)create();else{save();renderDeck();renderCatalog();}toast('Deck deleted. Use Restore deleted deck to bring it back.');};
 }
 async function launch(){
   if(!active||!M.summary(active,pool).legal||busy)return;
   const deck=structuredClone(active),s=M.summary(deck,pool),inks=[...s.colors];
   for(const color of Object.keys(palette))if(inks.length<2&&!inks.includes(color))inks.push(color);
   closeSheet();busy=true;$('play-deck').disabled=true;$('play-deck').textContent='Shuffling…';
   try{
     const result=await api('/api/new',{colors:inks,deck:M.exportText(deck,pool)});
     clearTimeout(timer);clearTimeout(autoTimer);gameId=result.id;localStorage.setItem('ink-lore-table',gameId);table=result;flow=null;selectedRef=null;lastTurn=null;replacements.clear();$('last-event').textContent='';
     setAppView('play');render();
   }catch(e){toast(e.message);}finally{busy=false;$('play-deck').innerHTML='Play this deck <span>↗</span>';renderDeck();if(appView==='play')syncInteraction();}
 }
 function playDeck(){
   if(table){openSheet(`<h2 class="sheet-title">Play ${esc(label(active))}?</h2><p class="sheet-description">This opens a new game and replaces the current table in this browser.</p><div class="confirm-actions"><button class="secondary" id="keep-table">Keep current game</button><button class="primary" id="start-built-deck">Start new game</button></div>`);$('keep-table').onclick=closeSheet;$('start-built-deck').onclick=launch;}else launch();
 }
 $('nav-decks').onclick=open;$('home-build').onclick=open;
 $('nav-play').onclick=()=>{closeSheet();setAppView('play');if(table){syncInteraction();scheduleBot();}refreshHome();};
 $('new-deck').onclick=()=>{create();$('deck-name').focus();$('deck-name').select();};
 $('deck-name').oninput=()=>{active.name=$('deck-name').value;save();};
 $('saved-deck-select').onchange=updateSelectedDeck;
 $('card-search').oninput=()=>{filters.query=$('card-search').value;shown=40;renderCatalog();};
 for(const [id,key] of [['filter-type','type'],['filter-cost','cost'],['filter-sort','sort']])$(id).onchange=()=>{filters[key]=$(id).value;shown=40;renderCatalog();};
 $('filter-inkable').onchange=()=>{filters.inkable=$('filter-inkable').checked;shown=40;renderCatalog();};
 $('filter-toggle').onclick=()=>{const open=$('catalog-filters').classList.toggle('hidden')===false;$('filter-toggle').setAttribute('aria-expanded',String(open));};
 $('clear-filters').onclick=resetFilters;$('load-cards').onclick=()=>{const top=$('catalog-grid').scrollTop;shown+=40;renderCatalog();$('catalog-grid').scrollTop=top;};
 $('show-deck').onclick=()=>{$('builder').classList.add('deck-expanded');$('hide-deck').focus();};
 $('hide-deck').onclick=()=>{$('builder').classList.remove('deck-expanded');$('show-deck').focus();};
 $('import-deck').onclick=importDeck;$('export-deck').onclick=exportDeck;$('delete-deck').onclick=deleteDeck;$('play-deck').onclick=playDeck;
 $('restore-deck').onclick=()=>{if(!restore)return;library.decks.push(restore);active=restore;restore=null;save();renderDeck();renderCatalog();};
 $('home-art').innerHTML=['card:12','card:52','card:2988'].map(id=>byId.get(id)).filter(c=>c?.image).map(c=>`<img src="${esc(c.image)}" alt="" draggable="false">`).join('');
 renderInkFilters();refreshHome();
 window.DeckUI={open,refreshHome};
})();
