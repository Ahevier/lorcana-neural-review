/* Presentation of observed instructions and already-legal choices.
 * This module never creates moves, searches hidden zones, or predicts outcomes.
 */
(function(root){
 'use strict';
 const CHOICES=new Set('vm_applied_ready vm_applied_target vm_branch vm_choice_banish vm_choice_bottom vm_choice_discard vm_choice_mode vm_choice_optional vm_choice_pay vm_choice_player vm_choice_refuse vm_choice_target vm_choose vm_choose_finish vm_damage_choose vm_damage_finish vm_damage_move_target vm_damage_pay vm_damage_replacement vm_discard_payment vm_heal_amount vm_ink_drop_replacement vm_linked_destination vm_linked_family vm_linked_finish vm_linked_heal vm_look_either vm_look_finish vm_look_order vm_look_take vm_look_top vm_move_character vm_move_finish vm_move_location vm_move_skip_other vm_optional vm_order vm_pay vm_play_free vm_player_draw vm_playrule vm_put_under vm_recover vm_reveal_character vm_reveal_deck_either vm_reveal_decline vm_reveal_done vm_reveal_hand_discard vm_reveal_hand_player vm_reveal_inkwell_finish vm_reveal_inkwell_look vm_reveal_inkwell_take vm_reveal_name vm_reveal_name_pair vm_reveal_name_pair_fail vm_reveal_order vm_reveal_partition vm_reveal_place vm_reveal_play vm_reveal_player vm_reveal_search_fail vm_reveal_search_take vm_reveal_take vm_target vm_zone_bottom vm_zone_card vm_zone_finish vm_zone_mass_order vm_zone_owner vm_zone_permanent vm_zone_pick vm_zone_player vm_zone_return_character vm_zone_source_under vm_zone_stack_order vm_zone_target vm_zone_under_ink vm_zone_under_order vm_zone_under_position vm_zone_under_recipient'.split(' '));
 const number=(n,fallback='the required amount')=>typeof n==='number'?String(n):fallback;
 const clean=s=>String(s||'').replace(/\s+/g,' ').trim();
 const join=list=>list.filter(Boolean).join('; then ');
 const plural=(n,word)=>`${number(n)} ${word}${n===1?'':'s'}`;
 const capital=s=>s?s[0].toUpperCase()+s.slice(1):'';
 function context(table,catalog={cards:[]}){
   const o=table.observation||{},q=o.selection||{},op=q.operation||{},seat=o.seat??0;
   const cards=new Map((catalog.cards||[]).map(c=>[c.id,c]));
   for(const [id,c] of Object.entries(table.cards||{}))cards.set(id,{...cards.get(id),...c,id});
   const board=new Map((o.players||[]).flatMap((p,owner)=>(p.board||[]).map(b=>[b.uid,{...b,owner}])));
   const pending=o.pending||[],bag=o.bag||[],entry=pending[0]||null;
   const event=q.context?.event||{};
   const sourceUid=q.source??entry?.source??null;
   const sourceCard=event.source_card||board.get(sourceUid)?.card||entry?.card||q.announced_card||o.singing?.card||null;
   const card=id=>cards.get(id)||{id,label:'Unrevealed card',source_text:''};
   const cardName=id=>id?card(id).label:'an unrevealed card';
   const ref=uid=>{
     const b=board.get(uid);if(!b)return 'the chosen character';
     const copies=[...board.values()].filter(other=>other.owner===b.owner&&other.card===b.card);
     return cardName(b.card)+(copies.length>1?` (copy ${copies.findIndex(other=>other.uid===uid)+1})`:'');
   };
   const who=i=>i===seat?'you':'your opponent';
   const whose=i=>i===seat?'your':"your opponent’s";
   const owner=q.owner??entry?.controller??o.active??seat;
   return {table,o,q,op,seat,cards,board,entry,bag,sourceUid,sourceCard,card,cardName,ref,who,whose,owner,
     source:sourceCard?cardName(sourceCard):q.kind==='applied_ready_cap'?'Ready step':'Card effect',
     rules:(!q.kind?entry?.effect?.source_text:'')||card(sourceCard).source_text||''};
 }
 function destination(where,c,owner=c.q.zone_owner??c.owner,target=c.q.target??c.sourceUid){
   return ({hand:`${c.whose(owner)} hand`,discard:`${c.whose(owner)} discard pile`,deck:`the bottom of ${c.whose(owner)} deck`,
     bottom:`the bottom of ${c.whose(owner)} deck`,top:`the top of ${c.whose(owner)} deck`,deck_top:`the top of ${c.whose(owner)} deck`,inkwell:`${c.whose(owner)} inkwell`,
     play:'play',under:`under ${c.ref(target)}`})[where]||'the destination specified by the card text';
 }
 function filterDescription(s={}){
   if(s.any_of)return s.any_of.map(filterDescription).join(' or ');
   let text=[s.classification||'',(s.type||'card').toLowerCase()].filter(Boolean).join(' ');
   if(s.keyword)text+=' with '+s.keyword;
   if(s.names?.length)text+=' named '+s.names.join(' or ');
   if(s.max_cost!=null)text+=` costing ${s.max_cost} or less`;
   if(s.minimum_cost!=null)text+=` costing ${s.minimum_cost} or more`;
   if(s.exact_cost!=null)text+=` costing ${s.exact_cost}`;
   if(s.stat&&s.value!=null)text+=` with ${s.value} ${s.stat}${s.comparison==='less'?' or less':s.comparison==='more'?' or more':''}`;
   return text;
 }
 function selector(s,c){
   if(typeof s==='string')return s==='self'?c.source:'the chosen '+s;
   if(!s)return 'the chosen character';
   const side=s.side==='own'?`${c.whose(c.owner)} `:s.side==='opponent'?`${c.whose(1-c.owner)} `:'';
   const tags=[['exerted','ready','damaged','undamaged'].includes(s.state)?s.state:'',s.other?'other':'',filterDescription({...s,...s.filter,type:s.type||'Character'})].filter(Boolean).join(' ');
   return `${side}${tags}`;
 }
 function condition(p,c){
   if(!p)return '';
   if(p.kind==='in_challenge')return 'this is a challenge';
   if(p.kind==='played_song')return 'a song was played';
   if(p.kind==='compare'&&p.left?.kind==='count'&&p.left.zone==='discard'&&typeof p.right==='number'){
     const player=p.left.side==='opponent'?1-c.owner:c.owner;
     return `${c.who(player)} ${player===c.seat?'have':'has'} ${p.comparison==='ge'?'at least ':p.comparison==='le'?'at most ':''}${p.right} cards in ${c.whose(player)} discard pile`;
   }
   if(p.kind==='compare'&&p.left?.kind==='pr_history_count'&&p.left.event==='discard_entered')return `${p.right} or more ${p.left.other?'other ':''}cards were put into ${c.whose(p.left.side==='opponent'?1-c.owner:c.owner)} discard pile this turn`;
   return 'the condition in the card text is met';
 }
 function modifications(op,c,target){
   const out=[];
   for(const [stat,value] of Object.entries(op.changes||op.modify||{}))out.push(`${target} gets ${typeof value==='number'&&value>=0?'+':''}${number(value)} ${stat}`);
   for(const [key,value] of Object.entries(op.keywords||{}))out.push(`${target} gains ${key}${value===1?'':' '+number(value)}`);
   const restrictions={quest:'cannot quest',challenge:'cannot challenge',ready:'cannot ready',move:'cannot move',sing:'cannot sing',exert:'cannot exert'};
   for(const [key,value] of Object.entries(op.restrictions||{}))if(value&&restrictions[key])out.push(`${target} ${restrictions[key]}`);
   if(op.must_challenge)out.push(`${target} must challenge if able`);
   const durations={this_turn:'for this turn',turn:'for this turn',end:'for this turn',next_end:'until the end of your next turn',next_turn:'until the end of your next turn',target_next_turn:'during that character’s next turn',target_next_ready:'during that character’s next ready step',while_source:`while ${c.source} remains in play`,next_start:'until the start of your next turn'};
   return (out.length?out.join('; '):`Apply the card text to ${target}`)+(durations[op.duration]?' '+durations[op.duration]:'');
 }
 function operation(op,c,chosen){
   if(!op)return '';
   const target=chosen||((op.ref==='self'||op.op==='self_op')?c.source:op.ref_uid!=null?c.ref(op.ref_uid):selector(op.selector,c));
   const owner=op.player??(op.side==='opponent'?1-c.owner:op.side==='active'?c.o.active:op.side==='nonactive'?1-c.o.active:c.owner),you=owner===c.seat;
   const n=number(op.amount),name=op.op;
   let text='';
   switch(name){
     case 'effect_block':return operations(op.operations,c,chosen);
     case 'optional':return 'You may '+operations(op.operations,c,chosen);
     case 'self_op':return operation(op.operation,c,c.source);
     case 'if':return `If ${condition(op.predicate,c)}, ${operations(op.then,c,chosen)}`+(op.else?.length?`; otherwise ${operations(op.else,c,chosen)}`:'');
     case 'group':return `For each ${selector(op.selector,c)}: ${operations(op.operations,c,chosen)}`;
     case 'player_choose':case 'choose_group':return `${capital(c.who(owner))} choose${you?'':'s'} ${op.maximum?'up to '+number(op.maximum)+' ':''}${selector(op.selector,{...c,owner})}; ${operations(op.operations,c,chosen)}`;
     case 'draw':case 'choice_draw':text=`${you?'Draw':"Your opponent draws"} ${plural(op.amount,'card')}`;break;
     case 'draw_both':text=`Each player draws ${plural(op.amount,'card')}`;break;
     case 'lore':case 'choice_lore':text=`${you?'Gain':'Your opponent gains'} ${n} lore`;break;
     case 'opponent_loses_lore':text=`${capital(c.who(1-c.owner))} lose${1-c.owner===c.seat?'':'s'} ${n} lore`;break;
     case 'discard':case 'discard_player':text=`${you?'Discard':'Your opponent discards'} ${plural(op.amount,'card')}`;break;
     case 'discard_own_hand':text=`Discard your hand`;break;
     case 'damage':case 'damage_all':text=`${op.method==='move'?'Move':'Deal'} ${n} damage to ${name==='damage_all'?'each '+selector(op.selector,c):target}`;break;
     case 'move_damage':text=`Move ${n} damage from ${target} to ${c.moveTarget!=null?c.ref(c.moveTarget):'the chosen destination character'}`;break;
     case 'heal':text=`Remove ${op.all?'all':n} damage from ${target}`;break;
     case 'banish':text=`Banish ${target}`;break;
     case 'banish_source':text=`Banish ${c.source}`;break;
     case 'banish_all':text=`Banish each ${selector(op.selector,c)}`;break;
     case 'return_hand':text=`Return ${target} to its player’s hand`;break;
     case 'bottom_deck':text=`Put ${target} on the bottom of its player’s deck`;break;
     case 'top_deck':text=`Put ${target} on the top of its player’s deck`;break;
     case 'exert':case 'ready':text=`${capital(name)} ${target}`;break;
     case 'apply':case 'source_bound_apply':case 'modify':case 'grant':return modifications(op,c,target);
     case 'gain_drops':text=`${you?'Gain':'Your opponent gains'} ${plural(op.amount,'ink drop')}`;break;
     case 'ramp_top':case 'choice_ramp':text=`Put the top card of ${c.whose(owner)} deck into ${c.whose(owner)} inkwell${op.exerted?', exerted':''}`;break;
     case 'to_ink':text=`Put ${target} into its player’s inkwell${op.exerted?', exerted':''}`;break;
     case 'ready_ink':text='Ready all your ink';break;
     case 'ink_exert':text=`Exert ${n} ink`;break;
     case 'zone_card':case 'zone_transform':text=`Put ${chosen||selector(op.filter,c)} from ${destination(op.zone,c,owner)} into ${destination(op.destination,c,owner)}${op.exerted?', exerted':''}`;break;
     case 'recover':text=`Return ${chosen||'a '+filterDescription(op.filter)} from ${c.whose(owner)} discard pile to ${destination(op.destination||'hand',c,owner)}`;break;
     case 'play_free':text=`Play ${chosen||'a '+filterDescription(op.filter)} from ${destination(op.zone,c,owner)} for free`;break;
     case 'playrule_instruction':text=`Play ${chosen||'a matching card'} from ${destination(op.zone,c,owner)}${op.free?' for free':''}`;break;
     case 'pay':return `Pay ${n} ink to ${operations(op.operations,c,chosen)}`;
     case 'zone_mill':text=`Put the top ${plural(op.count??op.amount,'card')} of ${c.whose(owner)} deck into ${c.whose(owner)} discard pile`;break;
     case 'reveal_hand':text=`Look at ${c.whose(op.side==='opponent'?1-c.owner:owner)} hand${op.discard?'; choose a matching card to discard':''}`;break;
     case 'look':case 'reveal_look':text=`Look at the top ${plural(op.count,'card')} of ${c.whose(owner)} deck`;break;
     case 'reveal_top':text=`Reveal the top card of ${c.whose(owner)} deck`;break;
     case 'shuffle_deck':text=`Shuffle ${c.whose(owner)} deck`;break;
     case 'zone_draw_bottom':text=`Draw ${plural(op.amount,'card')} from the bottom of ${c.whose(owner)} deck`;break;
     case 'move_free':case 'move_group':case 'move_many':text=`Move ${chosen||target} to a location for free`;break;
     default:text=clean(op.source_text)||clean(c.rules)||'Apply the instruction shown in the card text';
   }
   if(op.requires_previous)text='If the previous instruction succeeded, '+text;
   if(op.condition)text=`If ${condition(op.condition,c)}, `+text;
   return text;
 }
 function operations(ops,c,chosen){return join((ops||[]).map(op=>operation(op,c,chosen)));}
 function selectedOperations(ops,amount){
   if(amount==null)return ops;
   let used=false;
   const visit=list=>(list||[]).map(op=>{
     if(used)return op;
     if(op.op==='effect_block'||op.op==='optional')return {...op,operations:visit(op.operations)};
     used=true;return {...op,amount};
   });
   return visit(ops);
 }
 // Older live servers omitted a handful of literal choice fields. Decode only
 // their fixed wire orders, never additional moves or unobserved card identities.
 function restoreFields(actions,c,catalog){
   return actions.map((original,position)=>{
     const a={...original},kind=a.kind,like=actions.filter(v=>v.kind===kind),rank=like.indexOf(original);
     if(a.player==null&&['vm_zone_owner','vm_zone_player','vm_choice_player','vm_reveal_player','vm_reveal_hand_player'].includes(kind)&&like.length===2)a.player=rank;
     if(kind==='vm_player_draw'&&a.player==null){const same=like.filter(v=>v.accept===a.accept);a.player=c.op.side==='any'?same.indexOf(original):c.q.recipient??(c.op.side==='opponent'?1-c.owner:c.owner);}
     if(kind==='vm_choice_pay'&&a.pay==null)a.pay=rank!==0;
     if(kind==='vm_reveal_place'&&!a.destination&&like.length===2)a.destination=rank===0?'top':c.op.rest==='top_or_discard'?'discard':'bottom';
     if(kind==='vm_reveal_deck_either'&&!a.destination){const same=like.filter(v=>v.index===a.index);if(same.length===2)a.destination=same.indexOf(original)===0?'top':'bottom';}
     if(kind==='vm_reveal_name'&&!a.name&&like.length===catalog.official_names?.length)a.name=catalog.official_names[rank];
     if(kind==='vm_playrule'){
       if(c.q.kind==='playrule_reveal_optional'&&a.reveal==null&&like.length===2)a.reveal=rank===1;
       if(c.q.kind==='playrule_singer_move'&&a.move==null&&like.length===2)a.move=rank===1;
       if(a.index==null&&c.q.kind==='playrule_top')a.decline=true;
       if(a.index==null&&c.q.kind==='playrule_instruction')a.decline_play=true;
     }
     return a;
   });
 }
 const HAND_CHOICES=new Set(['vm_put_under','vm_discard_payment','vm_choice_discard','vm_zone_bottom','vm_reveal_name_pair']);
 const ORDER_CHOICES=new Set(['vm_order','vm_zone_mass_order','vm_zone_stack_order']);
 const CARD_CHOICES=new Set([...HAND_CHOICES,...ORDER_CHOICES,'vm_zone_card','vm_recover','vm_zone_pick','vm_zone_under_order','vm_zone_under_ink','vm_look_take','vm_look_top','vm_look_order','vm_reveal_take','vm_reveal_search_take','vm_reveal_play','vm_play_free','vm_reveal_order','vm_reveal_deck_either','vm_reveal_partition','vm_reveal_hand_discard','vm_reveal_inkwell_take','vm_playrule','play_rule','shift_variant']);
 function chosenCard(a,c,actions){
   const q=c.q,kind=a.kind,owner=q.zone_owner??q.play_owner??q.player??c.seat;
   if(!CARD_CHOICES.has(kind))return null;
   let zone=a.zone||q.zone||q.operation?.zone,index=a.index;
   if(kind==='vm_zone_under_ink')return c.board.get(a.target)?.under?.[index]?.card||null;
   if(kind==='play_rule'&&zone==='under')return c.board.get(a.source_under)?.under?.[index]?.card||null;
   if(HAND_CHOICES.has(kind))zone='hand';
   if(['vm_recover','vm_zone_under_order'].includes(kind)||kind==='vm_playrule'&&q.kind==='playrule_shift_bottom_cost')zone='discard';
   // Zone-under ordering uses absolute discard indices; its visible_cards list
   // is filtered and cannot be indexed with those absolute indices.
   if(kind==='vm_zone_under_order')return c.o.players?.[owner]?.discard?.[index]||null;
   if(ORDER_CHOICES.has(kind)){
     const indices=[...new Set(actions.filter(v=>v.kind===kind&&v.index!=null).map(v=>v.index))].sort((a,b)=>a-b);
     return q.visible_cards?.length===indices.length?q.visible_cards[indices.indexOf(index)]||null:null;
   }
   if(Object.hasOwn(q,'visible_cards')){
     if(!Array.isArray(q.visible_cards))return null;
     return q.visible_cards[(index??0)-(q.offset||0)]||null;
   }
   if(['hand','discard'].includes(zone)&&Number.isInteger(index))return c.o.players?.[owner]?.[zone]?.[index]||null;
   if(zone==='deck'&&index===0&&c.o.players?.[owner]?.public_deck_top)return c.o.players[owner].public_deck_top;
   if(kind==='vm_playrule'&&q.kind==='playrule_top'&&index!=null){
     return [...(c.o.public_events||[])].reverse().find(e=>e.event==='reveal'&&e.player===owner)?.card||c.o.players?.[owner]?.public_deck_top||null;
   }
   if(kind==='vm_reveal_play'&&index==null&&q.visible_cards)return q.visible_cards[0]||null;
   return null;
 }
 function payment(a,amount){
   const drops=a.drops||0,ink=typeof amount==='number'?Math.max(0,amount-drops):null;
   return ink==null?`Pay ${number(amount)} ink${drops?` (${plural(drops,'ink drop')})`:''}`:
     drops?`Pay ${ink} ready ink and ${plural(drops,'ink drop')}`:`Pay ${amount} ink`;
 }
 function selectedNames(c){return (c.q.chosen_uids||c.q.chosen||c.q.characters||[]).map(uid=>c.ref(uid)).join(', ');}
 function choice(a,c,actions){
   const q=c.q,op=c.op,k=a.kind,cid=chosenCard(a,c,actions),selected=cid?c.cardName(cid):'the unrevealed card';
   const owner=q.zone_owner??q.play_owner??q.player??c.owner,zone=a.zone||q.zone||op.zone||'hand';
   const target=c.ref(a.target??q.target??q.context?.target),source=c.source;
   const dest=where=>destination(where,c,owner),follow=ops=>operations(ops,c),after=q.offered||op.operations||[];
   const moveCard=(where)=>`Put ${selected} from ${destination(zone,c,owner)} ${['top','bottom','deck'].includes(where)?'on':'into'} ${dest(where)}${op.exerted?', exerted':''}${op.shuffle?'; shuffle the deck':''}`;
   let text='',detail='',verb='Choose';
   switch(k){
     case 'resolve':case 'resolve_action':{
       const entry=k==='resolve'?c.bag[a.index]:c.o.pending?.[0];
       const rules=entry?.effect?.source_text||c.rules,name=c.cardName(entry?.card||c.sourceCard);
       const local={...c,source:name,rules,owner:entry?.controller??c.owner,sourceUid:entry?.source??c.sourceUid,moveTarget:a.to_target};
       if(a.skip){text=`Decline ${name}’s optional ability`;detail='Do not apply this ability.';}
       else if(a.alternative){text=`Banish ${name} instead of applying its ability`;}
       else if(a.no_target){text=`Continue ${name}’s ability — no eligible target`;detail='Continue with the remaining instructions in the ability text.';}
       else{text=`Resolve ${name}${a.target!=null?' → '+target:''}`;detail=operations(selectedOperations(entry?.effect?.operations||[],a.amount),local,a.target!=null?target:undefined)||clean(rules);}
       verb='Resolve';break;
     }
     case 'discard_choice':text=a.indices?.length?`Discard ${a.indices.map(i=>c.cardName(c.o.players?.[q.player??c.seat]?.hand?.[i])).join(', ')}`:'Continue without discarding any cards';verb='Discard';break;
     case 'vm_zone_card':text=moveCard(op.destination);if(op.destination==='under')text=`Put ${selected} from ${destination(zone,c,owner)} under ${source}${op.faceup?' face up':' face down'}`;if(op.reward_lore)detail=`Gain lore equal to ${selected}’s lore value.`;break;
     case 'vm_recover':text=`Return ${selected} from ${c.whose(owner)} discard pile to ${dest(q.destination||'hand')}`;break;
     case 'vm_zone_pick':text=`Select ${selected} from ${destination(zone,c,owner)} to put ${['top','bottom'].includes(op.destination)?'on':'into'} ${dest(op.destination)}${op.exerted?', exerted':''}`;detail=`${q.selected_count||0} selected; ${op.up_to?'up to ':''}${q.maximum??op.count} required before finishing.`;break;
     case 'vm_zone_bottom':text=`Put ${selected} on the bottom of your deck`;detail='You will draw after you finish choosing cards.';break;
     case 'vm_put_under':text=`Put ${selected} from your hand under ${source} face down`;break;
     case 'vm_zone_under_order':text=`Put ${selected} from ${c.whose(owner)} discard pile under ${c.ref(q.target)}${op.faceup?' face up':' face down'}`;detail='Choose the next card in the stack’s order.';break;
     case 'vm_zone_source_under':text=`Put ${source} and its stack under ${target} face down`;break;
     case 'vm_zone_under_position':text=`Insert ${source} and its stack under ${c.ref(q.target)} at position ${a.index+1}`;detail='Position 1 is the first slot in the existing under-card order.';break;
     case 'vm_zone_under_recipient':text=`Put a card from your discard pile under ${target}`;detail=q.kind==='zone_put_under_order'?'Choose the next recipient in order.':'Choose the character that will receive the card.';break;
     case 'vm_zone_under_ink':text=`Select ${cid?selected:'a face-down card'} under ${target} for your inkwell`;detail='Selected cards enter the inkwell exerted when you finish.';break;
     case 'vm_zone_target':text=`Choose ${target} to receive the cards that were under ${source}`;detail='Next, choose the eligible cards from your discard pile to put beneath this character.';break;
     case 'vm_zone_permanent':text=`Select ${target} to put ${['top','bottom'].includes(op.destination)?'on':'into'} ${destination(op.destination,c,c.board.get(a.target)?.owner??c.owner)}`;break;
     case 'vm_zone_return_character':text=`Select ${target} to return to its player’s hand`;detail=`The completed group must include a character costing ${op.max_any_cost} or less.`;break;
     case 'vm_order':case 'vm_zone_stack_order':case 'vm_zone_mass_order':{
       const where=k==='vm_zone_mass_order'?'bottom':q.destination||'top';
       text=`Put ${selected} ${k==='vm_zone_mass_order'?'next on the bottom':`in the next ${where}-of-deck position`} of ${c.whose(owner)} deck`;detail='Order is preserved as you choose each card.';break;
     }
     case 'vm_zone_finish':
       if(q.kind==='zone_hand_bottom')text=`Finish choosing cards; draw ${(q.moved||0)+(op.draw_plus||0)} cards`;
       else if(q.kind==='zone_under_to_ink')text='Finish choosing; put the selected under-cards into your inkwell exerted';
       else if(q.kind==='zone_permanent_pick')text=`Finish choosing${selectedNames(c)?': '+selectedNames(c):' without selecting a card'}`;
       else text=`Finish choosing; move ${q.selected_count||0} selected cards to ${dest(op.destination)}`;
       detail=join([q.kind==='zone_permanent_pick'?`Move the selected cards to ${dest(op.destination)}.`:'',op.reward_lore?`Gain ${op.reward_lore} lore.`:'',follow(op.reward_operations)]);break;
     case 'vm_zone_owner':text=`Choose ${c.whose(a.player)} ${op.zone==='hand'?'hand':'discard pile'} for this effect`;detail=`The selected card will go to ${destination(op.destination,c,a.player)}.`;break;
     case 'vm_zone_player':text=`Apply ${source}’s effect to ${c.who(a.player)}`;detail=operation({...op,side:a.player===c.owner?'own':'opponent'},c);break;
     case 'vm_branch':case 'vm_choice_mode':text=capital(follow((q.branches||op.branches||[])[a.index]));verb='Choose mode';break;
     case 'vm_optional':case 'vm_choice_optional':text=a.accept?capital(operations(after,k==='vm_choice_optional'?{...c,owner:q.player}:c)):'Decline this optional effect';if(!a.accept)detail='Do not perform the optional instruction. Continue resolving any remaining instructions.';verb=a.accept?'Accept':'Decline';break;
     case 'vm_pay':text=a.accept?`${payment(a,q.amount)} to ${follow(q.offered)}`:'Do not pay';if(!a.accept)detail='Skip the paid instruction and continue resolving the ability.';verb=a.accept?'Pay':'Decline';break;
     case 'vm_choice_pay':{
       const unless=op.op==='choice_unless_pay',result=operations(op.operations,unless?c:{...c,owner:q.payer??c.owner});
       text=a.pay?payment(a,op.amount):'Do not pay';detail=unless?(a.pay?`Prevent this instruction: ${result}`:`Apply this instruction: ${result}`):(a.pay?`Then ${result}`:'Skip the paid instruction.');verb=a.pay?'Pay':'Decline';break;
     }
     case 'vm_choice_player':text=`Choose ${c.who(a.player)} to decide whether to pay ${op.amount} ink`;detail=follow(op.operations);break;
     case 'vm_choice_target':text=`Choose ${target} for the return-to-deck decision`;detail=`Its player may put it on the bottom of their deck; otherwise ${c.who(c.owner)} draw${c.owner===c.seat?'':'s'} ${plural(op.amount,'card')}.`;break;
     case 'vm_choice_bottom':text=a.accept?`Put ${c.ref(q.target)} on the bottom of its player’s deck`:`Keep ${c.ref(q.target)} in play`;detail=a.accept?'The draw instruction is avoided.':`${capital(c.who(c.owner))} draw${c.owner===c.seat?'':'s'} ${plural(op.amount,'card')}.`;break;
     case 'vm_choice_discard':text=`Discard ${selected}`;break;
     case 'vm_choice_banish':text=`Banish ${source} instead of discarding a card`;break;
     case 'vm_choice_refuse':text='Do not discard a card';detail=follow(op.operations);break;
     case 'vm_discard_payment':text=`Discard ${selected} to ${follow(q.offered)}`;break;
     case 'vm_player_draw':text=a.accept?`${capital(c.who(a.player))} draw${a.player===c.seat?'':'s'} ${plural(op.amount,'card')}`:`Do not have ${c.who(a.player)} draw`;break;
     case 'vm_heal_amount':text=`Remove ${plural(a.amount,'damage counter')} from ${c.ref(q.remaining?.[0]?.ref_uid??q.target)}`;verb='Remove damage';break;
     case 'vm_target':text=q.remaining?.[0]?.op==='move_damage'?`Move ${number(a.amount??q.remaining[0].amount)} damage from ${target} to ${c.ref(a.to_target)}`:capital(operations(selectedOperations(q.remaining?.slice(0,1),a.amount),c,target));break;
     case 'vm_choose':text=`Choose ${target}: ${operations(q.offered,c,target)}`;detail=q.maximum?`Choose up to ${q.maximum} characters; ${(q.chosen||[]).length} selected.`:'';break;
     case 'vm_choose_finish':text=`Finish choosing${selectedNames(c)?': '+selectedNames(c):' without selecting a character'}`;detail=follow(q.offered);break;
     case 'vm_applied_ready':text=`Ready ${target} during your ready step`;detail=`Choose ${q.maximum} characters to ready; ${(q.chosen||[]).length} chosen.`;break;
     case 'vm_applied_target':text=modifications(op,c,target);break;
     case 'vm_damage_pay':text=`${payment(a,op.ink)} and banish ${source}; deal ${number(op.amount)} damage to ${target}`;break;
     case 'vm_damage_move_target':text=`Move damage from the eligible characters to ${target}`;detail=`Move up to ${number(op.amount)} damage from each character named by the card text.`;break;
     case 'vm_damage_choose':text=q.kind==='damage_banish_group'?`Select ${target} to banish`:`Select ${target} to ${op.method==='move'?'move':'deal'} ${number(op.amount)} damage to`;detail='Finish selecting to apply the instruction to the selected group.';break;
     case 'vm_damage_finish':text=q.kind==='damage_banish_group'?`Banish the selected characters${selectedNames(c)?': '+selectedNames(c):' (none selected)'}`:`Finish selecting; ${op.method==='move'?'move':'deal'} ${number(op.amount)} damage to the selected group${selectedNames(c)?': '+selectedNames(c):' (none selected)'}`;break;
     case 'vm_damage_replacement':{
       const replacement=q.options?.[a.index],row=q.frame?.rows?.[q.frame?.order?.[q.frame?.cursor]],victim=c.ref(replacement?.target??row?.target);
       text=replacement?.replacement==='first_damage_prevention'?`Prevent the damage to ${victim} using its printed prevention ability`:`Prevent the damage to ${victim} using the next-damage prevention effect`;
       detail='Use this replacement before damage is placed.';break;
     }
     case 'vm_linked_heal':text=`Allocate ${plural(a.amount,'damage counter')} to remove from ${target}`;detail='Healing and its lore reward are applied when you finish allocating.';break;
     case 'vm_linked_finish':text=`Finish allocating damage removal`;detail=`Remove the allocated damage and gain ${q.operation?.lore_per_damage??1} lore per damage removed.`;break;
     case 'vm_linked_family':text=`Select ${target} for ${source}’s return-and-order effect`;detail=`Choose ${q.maximum} characters, then assign the selected characters to return to hand, the bottom of their deck, and the top, in that order.`;break;
     case 'vm_linked_destination':{const where=['hand','bottom','top'][Object.keys(q.mapping||{}).length];text=`${where==='hand'?'Return':'Put'} ${target} ${where==='hand'?'to':'on'} ${destination(where,c,c.board.get(a.target)?.owner??c.owner)}`;break;}
     case 'vm_move_character':text=`Choose ${target} to move${q.locations?.length===1?' to '+c.ref(q.locations[0]):' to a location'}`;detail='Movement from this effect is free.';break;
     case 'vm_move_location':{const names=q.characters?.map(c.ref).join(', ')||c.ref(q.character??q.source);text=`Move ${names}${q.other!=null?', '+c.ref(q.other):''} to ${target} for free`;break;}
     case 'vm_move_skip_other':text=`Move ${source} without another character`;break;
     case 'vm_move_finish':text=`Finish choosing characters to move${selectedNames(c)?': '+selectedNames(c):' (none selected)'}`;break;
     case 'vm_look_take':text=`${q.reveal?'Reveal and take':'Take'} ${selected} into your hand`;detail=`Remaining cards go ${q.rest==='either'?'on the top or bottom of your deck':q.rest==='top'?'on top of your deck':q.rest==='bottom'?'on the bottom of your deck':'to the destination stated by the card'}.`;break;
     case 'vm_look_finish':text=q.stage==='take'?'Do not take another card; continue arranging the remaining cards':'Finish arranging the cards';break;
     case 'vm_look_either':text=`Put the remaining cards on the ${a.bottom?'bottom':'top'} of your deck`;break;
     case 'vm_look_top':text=`Keep ${selected} on top of your deck; put the other looked-at cards on the bottom`;break;
     case 'vm_look_order':case 'vm_reveal_order':{
       const rest=k==='vm_reveal_order'?op.rest:q.rest;
       text=rest==='inkwell'?`Put ${selected} into ${c.whose(owner)} inkwell, exerted`:rest==='discard'?`Put ${selected} into ${c.whose(owner)} discard pile`:`Put ${selected} in the next ${rest==='top'?'top':'bottom'}-of-deck position of ${c.whose(owner)} deck`;
       break;
     }
     case 'vm_reveal_take':case 'vm_reveal_search_take':
       text=`${k==='vm_reveal_search_take'||op.reveal_take?'Reveal and take':'Take'} ${selected} ${op.destination==='hand'||!op.destination?'into '+c.whose(owner)+' hand':'to '+dest(op.destination)}`;
       detail=join([op.reward_lore?`Gain ${op.reward_lore} lore.`:'',k==='vm_reveal_search_take'&&['always','success'].includes(op.shuffle)?`Shuffle ${c.whose(owner)} deck.`:'']);break;
     case 'vm_reveal_play':case 'vm_play_free':
       text=`Play ${selected} for free`;
       if(c.card(cid).type!=='Action')text+=(a.exerted||op.exerted||op.forced_exerted)?', exerted':', ready';
       break;
     case 'vm_reveal_decline':{
       text='Do not take or play another card';const rest=q.kind==='reveal_top_choice'?op.on_decline:op.rest;
       detail=rest==='discard'?`Put the remaining cards into ${c.whose(owner)} discard pile.`:rest==='top'?`Keep the remaining cards on top of ${c.whose(owner)} deck.`:rest==='bottom'?`Put the remaining cards on the bottom of ${c.whose(owner)} deck.`:rest==='inkwell'?`Put the remaining cards into ${c.whose(owner)} inkwell, exerted.`:'Next, choose where to put the remaining cards.';
       break;
     }
     case 'vm_reveal_place':text=`Put the remaining revealed cards ${a.destination==='discard'?'into '+c.whose(owner)+' discard pile':'on the '+a.destination+' of '+c.whose(owner)+' deck'}`;break;
     case 'vm_reveal_deck_either':text=`Put ${selected} on the ${a.destination} of ${c.whose(owner)} deck`;break;
     case 'vm_reveal_partition':text=q.kind==='reveal_partition_ink'?`Put ${selected} into your inkwell, exerted`:`Keep ${selected} on top of your deck; put the other card on the bottom`;break;
     case 'vm_reveal_character':text=`Choose ${target} for the name comparison`;detail='Next, reveal a character from your hand. Draw a card if their names match.';break;
     case 'vm_reveal_name_pair':text=`Reveal ${selected} from your hand`;detail=`Draw a card if its name matches ${c.ref(q.target)}.`;break;
     case 'vm_reveal_name_pair_fail':text='Do not reveal a character; do not draw for this comparison';break;
     case 'vm_reveal_name':text=a.name?`Name “${a.name}”`:'Card-name details are unavailable';detail=`Reveal the top card of ${c.whose(c.owner)} deck. If its name matches, put it into ${c.whose(c.owner)} hand and ${c.owner===c.seat?'gain':'your opponent gains'} ${number(op.lore)} lore; otherwise, leave it on top.`;break;
     case 'vm_reveal_hand_player':text=`Look at ${c.whose(a.player)} hand`;detail=op.discard?'Then choose a matching card to discard.':'Finish after looking.';break;
     case 'vm_reveal_hand_discard':text=`Discard ${selected} from ${c.whose(owner)} hand`;break;
     case 'vm_reveal_player':text=`Choose ${c.who(a.player)} for the reveal-and-take effect`;break;
     case 'vm_reveal_done':text='Finish looking at the revealed hand';break;
     case 'vm_reveal_search_fail':text='Finish searching without taking a card';detail=op.shuffle==='always'?`Shuffle ${c.whose(owner)} deck.`:'';break;
     case 'vm_reveal_inkwell_look':text=a.accept?'Look at the face-down cards in your inkwell':'Do not look at your inkwell';detail=a.accept?'You may return an ink card to your hand; exert all your ink when finished.':'You may still choose an unrevealed ink card to return; doing so exerts all your ink.';break;
     case 'vm_reveal_inkwell_take':text=`Return ${cid?selected:'the unrevealed ink card '+(a.index+1)} from your inkwell to your hand`;detail='Then exert all ink remaining in your inkwell.';break;
     case 'vm_reveal_inkwell_finish':text='Finish without returning an ink card';detail=q.did_action?'Exert all ink in your inkwell.':'Keep your ink’s current ready/exerted state.';break;
     case 'vm_ink_drop_replacement':text=a.skip?`Gain ${plural(q.amount,'ink drop')} without using the replacement`:`Use ${c.ref(a.source)}: put the top card of your deck into your inkwell exerted instead of gaining one ink drop`;if(!a.skip&&q.amount>1)detail=`Gain the remaining ${plural(q.amount-1,'ink drop')}.`;break;
     case 'play_rule':case 'shift_variant':case 'vm_playrule':{
       const method=a.method||(k==='shift_variant'?'shift_variant':null);
       verb=method?.startsWith('shift')?'Shift':'Play';
       if(a.reveal!=null)text=a.reveal?'Reveal the top card of your deck to check whether you can play it':'Do not reveal or play the top card';
       else if(a.move!=null)text=a.move?`Move ${c.ref(q.singer)} to ${c.ref(q.location)} for free`:`Leave ${c.ref(q.singer)} at its current location`;
       else if(a.decline||a.decline_play)text='Do not play a card with this effect';
       else if(q.kind==='playrule_shift_bottom_cost'){text=`Put ${selected} from your discard pile on the bottom of your deck to pay for ${c.cardName(q.announced_card)}`;detail=`Choose ${q.count} cards; ${(q.bottom_cards||[]).length} already chosen.`;}
       else if(method==='sing'){
         const singers=(a.singers||[]).map(c.ref).join(', ');
         text=`${a.together?'Sing together':'Sing'} ${selected} with ${singers}`;detail=`Exert ${singers}; play the song without paying its ink cost.`;
       }
       else{
         const shifted=method?.startsWith('shift'),bases=(a.sources||(a.source!=null?[a.source]:[])).map(c.ref).join(', ');
         text=`${shifted?'Shift':'Play'} ${selected}${bases?' onto '+bases:''}${op.free||method==='free'?' for free':' using this effect'}`;
         if(c.card(cid).type!=='Action'){
           if(a.exerted||op.exerted||op.forced_exerted)text+='; choose exerted entry';
           else if(shifted)detail='Inherit the base characters’ ready/exerted state and damage.';
           else if(actions.some(other=>other.kind===k&&other.index===a.index&&other.exerted))text+='; choose normal entry';
         }
         if(Object.hasOwn(a,'location'))detail=join([detail,a.location==null?'Keep the shifted stack at no location.':`Keep the shifted stack at ${c.ref(a.location)}.`]);
         if(a.bottom_cost_index!=null)detail=join([detail,`Put ${c.cardName(c.o.players?.[q.play_owner??c.owner]?.discard?.[a.bottom_cost_index])} on the bottom of your deck as the cost.`]);
       }
       break;
     }
     case 'choose_singer':text=`Select ${c.ref(a.source)} to help sing ${c.cardName(c.o.singing?.card)}`;detail='This character will be exerted when you finish singing.';break;
     case 'finish_singing':text=`Finish singing ${c.cardName(c.o.singing?.card)} with ${(c.o.singing?.selected||[]).map(c.ref).join(', ')}`;detail='Exert the selected singers and play the song without paying its ink cost.';break;
     default:return null;
   }
   if(a.no_target&&k==='vm_target')text='Continue this instruction; no eligible target is available';
   if(a.target!=null&&a.to_target!=null&&!['resolve','resolve_action','vm_target'].includes(k))text+=`; move the damage to ${c.ref(a.to_target)}`;
   if(a.amount!=null&&!['vm_heal_amount','vm_linked_heal'].includes(k)&&!text.includes(String(a.amount)))text+=` — ${a.amount}`;
   if(a.extra_costs?.length)detail=join([detail,...a.extra_costs.map(cost=>`${capital(cost.kind)} ${cost.values.map(v=>cost.kind==='discard'?c.cardName(c.o.players?.[c.seat]?.hand?.[v]):c.ref(v)).join(', ')}`)]);
   else if(a.has_extra_costs&&(a.original_label||a.label)?.includes(' · ')){const original=a.original_label||a.label;detail=join([detail,original.slice(original.indexOf(' · ')+3)]);}
   if(a.payment)detail=join([detail,a.payment.ready_ink||a.payment.ink_drops?`Pay ${a.payment.ready_ink} ready ink${a.payment.ink_drops?' and '+plural(a.payment.ink_drops,'ink drop'):''}.`:'No ink payment.']);
   else if(a.drops&&!['vm_pay','vm_choice_pay','vm_damage_pay'].includes(k))detail=join([detail,`Spend ${plural(a.drops,'ink drop')}.`]);
   return {label:clean(text),description:clean(detail),choice_card:cid,verb,explained:!!text};
 }
 function step(c){
   const q=c.q,op=c.op;
   if(!q.kind){if(c.o.singing)return 'Choose which characters will sing, then finish singing.';if(c.bag.length)return 'Choose the next triggered ability to resolve.';return 'Resolve the card’s effect.';}
   const stages={zone_card:`Choose a card from ${destination(op.zone,c)} to put ${['top','bottom','deck'].includes(op.destination)?'on':'into'} ${destination(op.destination,c)}.`,
     recover:`Choose a card from ${c.whose(q.zone_owner??c.owner)} discard pile to return to ${destination(q.destination||'hand',c)}.`,
     branch:'Choose one of the effects below.',choice_mode:'Choose which of these effects will happen.',
     optional:'Choose whether to perform this optional instruction.',choice_optional:'Choose whether to perform this optional instruction.',
     pay:`Choose whether to pay ${q.amount} ink for the following instruction.`,choice_pay:`Choose whether to pay ${op.amount} ink; the choices explain what happens in each case.`,
     discard:`Choose ${plural(Math.max(0,...c.table.actions.filter(a=>a.kind==='discard_choice').map(a=>a.indices?.length||0)),'card')} to discard.`,discard_payment:'Choose the card to discard as the cost for the follow-up effect.',
     look:q.stage==='take'?`Choose ${q.optional?'up to ':''}${plural(q.take||0,'card')} to take from the ${q.count} looked-at cards.`:`Arrange the ${q.count} remaining looked-at cards ${q.rest==='top'?'on the top of your deck':q.rest==='either'?'on the top or bottom of your deck':'on the bottom of your deck'}.`,
     reveal_take:`Choose ${q.take_remaining||1} cards from the ${q.count} remaining revealed or looked-at cards to ${op.destination==='play'?'play':'take'}.`,
     reveal_order:`Arrange the ${q.count} remaining cards ${op.rest==='inkwell'?'in your inkwell, exerted':op.rest==='discard'?'in your discard pile':'on the bottom of your deck'}.`,
     reveal_search:'Search the permitted cards and choose one to reveal and take, or finish searching.',
     reveal_name:'Name a card, then reveal the top card as instructed.',reveal_hand_choice:'Choose a card from the revealed hand to discard.',
     reveal_inkwell_look:'Choose whether to look at your face-down ink cards.',reveal_inkwell_take:'Choose an ink card to return to your hand, or finish.',
     applied_ready_cap:`Choose ${plural(q.maximum,'character')} to ready during this ready step.`,
     zone_under_order:`Choose the next card from the discard pile to put under ${c.ref(q.target)}.`,
     zone_stack_order:'Choose the next card in the top-of-deck order.',zone_mass_order:'Choose the next card in the bottom-of-deck order.',
     order_limbo:'Choose the next card in the order specified by the effect.',
     heal_amount:`Choose how many damage counters to remove, from 0 to ${q.maximum}.`,
     damage_replacement:'Choose which damage-prevention effect to apply before damage is placed.'};
   if(stages[q.kind])return stages[q.kind];
   if(op.op)return capital(operation(op,c))+'.';
   if(q.offered?.length)return 'Choose how to '+operations(q.offered,c)+'.';
   if(q.remaining?.length&&q.kind==='target')return 'Choose a target: '+operations(q.remaining.slice(0,1),c)+'.';
   return 'Choose the named card or instruction below to continue this effect.';
 }
 function decorate(table,catalog={cards:[]}){
   if(!table.observation)return table;
   const c=context(table,catalog),actions=restoreFields(table.actions||[],c,catalog);
   let contextCard=c.sourceCard,rules=c.rules,title=c.source;
   // Select the printed ability when exactly one public ability contains this
   // instruction. If several match, retain the complete card text instead.
   if(c.q.kind&&c.sourceCard){
     const wanted=c.op.op?c.op:c.q.remaining?.[0];
     const contains=node=>Array.isArray(node)?node.some(contains):node&&typeof node==='object'?(
       wanted&&node.op===wanted.op&&['zone','destination','side','amount'].every(key=>!Object.hasOwn(wanted,key)||JSON.stringify(node[key])===JSON.stringify(wanted[key]))||Object.values(node).some(contains)):false;
     const abilities=[...(c.board.get(c.sourceUid)?.effects||[]),...(c.card(c.sourceCard).effects||[])];
     const matches=[...new Set(abilities.filter(e=>contains(e.operations)).map(e=>e.source_text).filter(Boolean))];
     if(matches.length===1)rules=matches[0];
   }
   if(c.q.kind==='damage_replacement'){
     const row=c.q.frame?.rows?.[c.q.frame?.order?.[c.q.frame?.cursor]],victim=c.board.get(row?.target);
     if(victim){contextCard=victim.card;title='Damage prevention · '+c.ref(victim.uid);rules=c.card(victim.card).source_text||'';}
   }
   if(!c.q.kind&&!c.entry&&c.bag.length){
     const cards=[...new Set(c.bag.map(e=>e.card))];
     if(cards.length===1){contextCard=cards[0];title=c.cardName(contextCard);rules=c.card(contextCard).source_text||'';}
     else title='Triggered abilities';
   }
   const result=actions.map(a=>{
     const view=choice(a,c,actions);
     return view?{...a,...view,original_label:a.original_label||a.label}:a;
   });
   const instruction=step(c),required=!!(c.q.kind||c.entry||c.bag.length||c.o.singing);
   return {...table,actions:result,prompt:required?instruction:table.prompt,effect:{source_card:contextCard,source_uid:c.sourceUid,title,rules:clean(rules),step:instruction,
     required,selection_kind:c.q.kind||null}};
 }
 const api={decorate,context,choice,operation,operations,chosenCard,restoreFields,knownKinds:[...CHOICES]};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.EffectPresentation=api;
})(typeof window!=='undefined'?window:globalThis);
