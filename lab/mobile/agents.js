/* Private AI rooms are separate from the phone table and its browser storage. */
(function(){
 'use strict';
 if(window.PlayAgentRoom){
  $('nav-decks').hidden=true;$('undo').hidden=true;
  $('menu').onclick=()=>openSheet(`<h2 class="sheet-title">${esc(table?.room?.name||'AI playtest room')}</h2><p class="sheet-description">${table?.access?.can_act===false?'Read-only watch link. You can see the AI player’s hand and the public board.':'This play link controls one isolated game against the practice bot.'}</p><p class="sheet-meta">The opponent’s hand and deck order stay hidden. Links expire after 24 hours.</p><a class="action-choice full" href="/agent-guide" target="_blank" rel="noopener noreferrer">Agent instructions ↗</a><a class="action-choice full" href="/agent/rules" target="_blank" rel="noopener noreferrer">Pinned official rules ↗</a>${table?'<button class="action-choice full" id="agent-room-log">Game log ↗</button>':''}`);
  $('menu').addEventListener('click',()=>{if($('agent-room-log'))$('agent-room-log').onclick=showLog;});
  setInterval(async()=>{if(document.hidden||busy||!gameId)return;try{const next=await api('/api/table');if(!table||next.revision!==table.revision){table=next;syncInteraction();scheduleBot();}}catch(e){clearTimeout(timer);toast(e.message);}},2000);
  return;
 }
 const config=window.PlaytestAgents;
 if(!config)return;
 async function roomAPI(path,data){
  const r=await fetch(config.url+path,{method:data?'POST':'GET',headers:{Authorization:'Bearer '+config.key,...(data?{'Content-Type':'application/json'}:{})},body:data?JSON.stringify(data):undefined,credentials:'omit',cache:'no-store'});
  const v=await r.json();if(!r.ok)throw Error(v.error||'The AI room service is unavailable.');return v;
 }
 function links(room){
  return `<article class="agent-room"><div class="agent-room-heading"><h3>${esc(room.name)}</h3><button class="text-button" data-revoke="${esc(room.id)}">Revoke links</button></div><p class="muted">Own game · expires ${esc(new Date(room.expires_at*1000).toLocaleString())}</p><label>AI play link<input readonly value="${esc(room.play_url)}" aria-label="${esc(room.name)} AI play link"></label><div class="agent-link-actions"><button class="secondary" data-copy-play="${esc(room.id)}">Copy play link</button><button class="secondary" data-copy-instructions="${esc(room.id)}">Copy AI instructions</button></div><label>Read-only watch link<input readonly value="${esc(room.watch_url)}" aria-label="${esc(room.name)} watch link"></label><a class="text-link" href="${esc(room.watch_url)}" target="_blank" rel="noopener noreferrer">Watch this AI ↗</a><p class="muted">Play links allow moves in this room. Watch links show the AI’s hand and public board, with no move access.</p></article>`;
 }
 async function copy(text){try{await navigator.clipboard.writeText(text);toast('Copied.');}catch{openSheet(`<h2 class="sheet-title">Copy for your AI</h2><textarea class="agent-copy" readonly aria-label="AI instructions to copy">${esc(text)}</textarea>`);$('sheet-content').querySelector('textarea').select();}}
 async function open(){
  openSheet(`<span class="eyebrow">INVITE A PILOT</span><h2 class="sheet-title">AI playtest rooms</h2><p class="sheet-description">Give each AI a separate game. Browser agents use the board; HTTP agents use the game API. No MCP is required.</p><form id="agent-create" class="agent-create"><label>Room name<input id="agent-name" required maxlength="80" value="AI playtest"></label><div class="agent-inks">${['First ink','Second ink'].map((label,i)=>`<label>${label}<select id="agent-ink-${i}">${Object.keys(palette).map(color=>`<option ${color===colors[i]?'selected':''}>${color}</option>`).join('')}</select></label>`).join('')}</div><details><summary>Use a specific deck</summary><p class="muted">Paste a legal list, or leave empty for a random practice deck. No competitive deck is supplied.</p><label class="sr-only" for="agent-deck">AI deck list</label><textarea id="agent-deck" placeholder="4 Card Name - Version" rows="5">${esc($('deck').value||'')}</textarea></details><button class="primary full" id="agent-create-button">Create private room ↗</button><p class="muted">Rooms last 24 hours while this Mac is online. Creating a room does not change your current game or saved decks.</p><p id="agent-error" role="alert"></p></form><div id="agent-rooms" aria-live="polite">Loading rooms…</div>`);
  let rooms=[];
  async function paint(){
   const result=await roomAPI('/admin/rooms');rooms=result.rooms;
   if(!$('agent-rooms'))return;
   $('agent-rooms').innerHTML=rooms.map(links).join('')||'<p class="empty-hint">Your first AI room will appear here.</p>';
   const byId=id=>rooms.find(r=>r.id===id);
   document.querySelectorAll('[data-copy-play]').forEach(b=>b.onclick=()=>copy(byId(b.dataset.copyPlay).play_url));
   document.querySelectorAll('[data-copy-instructions]').forEach(b=>b.onclick=()=>{const r=byId(b.dataset.copyInstructions);copy(`Play Lorcana in this private room. Your objective is to win.\n\nBrowser link: ${r.play_url}\nInstructions: ${r.instructions_url}\n\nFor HTTP tools, base URL: ${r.api_url}\nAuthorization: Bearer ${r.play_token}\nGET /state first. POST /mulligan with {"revision":N,"indices":[]} to keep the opening hand. When actor=0, POST /action with {"revision":N,"action":ID} from the offered actions. When actor=1, POST /advance with {"revision":N}; repeat as needed. Read /rules and /catalog for official rules and public card text. Stop on winner, error, or budget_exhausted. Re-read state after a timeout or 409; never blindly repeat a move. Do not share your private play token.`);});
   document.querySelectorAll('[data-revoke]').forEach(b=>b.onclick=async()=>{b.disabled=true;try{await roomAPI('/admin/rooms/'+encodeURIComponent(b.dataset.revoke)+'/revoke',{});await paint();toast('Room links revoked.');}catch(e){toast(e.message);b.disabled=false;}});
  }
  $('agent-create').onsubmit=async e=>{e.preventDefault();const button=$('agent-create-button');button.disabled=true;$('agent-error').textContent='';try{await roomAPI('/admin/rooms',{name:$('agent-name').value,colors:[$('agent-ink-0').value,$('agent-ink-1').value],deck:$('agent-deck').value});await paint();}catch(err){if($('agent-error'))$('agent-error').textContent=err.message;}finally{if($('agent-create-button'))$('agent-create-button').disabled=false;}};
  try{await paint();}catch(e){if($('agent-rooms'))$('agent-rooms').textContent=e.message;}
 }
 const menu=$('menu').onclick;
 $('menu').onclick=()=>{menu();$('menu-new').insertAdjacentHTML('beforebegin','<button class="action-choice full" id="menu-agents">AI playtest rooms <span>↗</span></button>');$('menu-agents').onclick=open;};
 window.AgentRooms={open};
})();
