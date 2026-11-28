/* Frozen opponent copies; only the human table receives browser moves. */
(function(){
 'use strict';
 const select=document.createElement('select');select.id='checkpoint-opponent';
 for(const [value,label] of [['neural','Neural · latest checkpoint'],['pps','Program search · latest checkpoint'],['voyager','Voyager · latest checkpoint'],['practice','Practice bot']]){
  const option=document.createElement('option');option.value=value;option.textContent=label;select.append(option);
 }
 const label=document.createElement('label');label.htmlFor=select.id;label.textContent='Opponent';
 const hint=document.createElement('p');hint.className='muted';hint.textContent='Each new game loads the latest checkpoint. Your current opponent stays fixed for the match.';
 $('start').before(label,select,hint);
 const intro=document.querySelector('#welcome .intro p');if(intro)intro.textContent='Choose a trained opponent, build your deck, and play.';
 const apiOriginal=api;
 api=async function(path,data){
  if(path==='/api/new')data={...data,opponent:select.value};
  return apiOriginal(path,data);
 };
 const playerOriginal=playerHTML;
 playerHTML=function(player,seat){
  const html=playerOriginal(player,seat);
  return seat&&table?.opponent?html.replace('Practice bot',esc(table.opponent.label)):html;
 };
 const menuOriginal=$('menu').onclick;
 $('menu').onclick=()=>{
  menuOriginal();const description=document.querySelector('#sheet-content .sheet-description');
  if(description)description.textContent=table?.opponent?`${table.opponent.label} · ${table.opponent.training_games.toLocaleString()} training games · checkpoint ${table.opponent.checkpoint_id}. This opponent stays fixed for your match. Your games do not change training. Undo is off for checkpoint matches.`:'Choose Neural, Program search, Voyager, or the practice bot. Training continues separately.';
 };
})();
