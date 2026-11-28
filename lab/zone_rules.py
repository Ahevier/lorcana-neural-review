"""Exact zone selections and physical-reference transfers (official 6.1, 7.1, 7.2).

Selection preserves physical identity across duplicate printings. A zone is never
searched for an arbitrary equal-named substitute for a referenced physical card.
"""
from copy import deepcopy
import re
import random

import lab
from card_identity import same_stay

ZONE_OPERATORS={'zone_transform','zone_hand_bottom','zone_under_departed','zone_draw_bottom','zone_source_move','zone_shuffle_discards'}
ZONE_OPERATORS.add('zone_take_under')
ZONE_OPERATORS.add('zone_mill')
ZONE_OPERATORS |= {'zone_under_random','zone_move_all_damage','zone_permanent_choice','zone_mass_move'}
ZONE_OPERATORS.add('zone_under_to_ink')
ZONE_OPERATORS.add('zone_put_under')
ZONE_OPERATORS.add('zone_conditional_return')
ZONE_OPERATORS.add('zone_source_return')
ZONE_OPERATORS.add('zone_random_discard')
ZONE_OPERATORS.add('zone_mill_type')
ZONE_OPERATORS.add('zone_source_under')


def _child_operations(child):
    if child.get('alternative') or child.get('cost') or child.get('limit'):
        return None
    operations=child['operations']
    if child.get('optional'):
        operations=[{'op':'optional','operations':operations}]
    if child.get('condition'):
        operations=[{'op':'if','predicate':child['condition'],'then':operations}]
    return operations


def compile_zone(a):
    if a['type']!='action':
        return None
    from rules_catalog import effect,card_filter,selector,compile_effect,condition
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    body=body[:1].upper()+body[1:]
    if body=='Put this character facedown under one of your characters or locations with Boost.':
        # Rules-derived, not a Roo-specific FAQ: 5.1.1.7 carries the whole
        # departing stack; 5.1.1.8 makes the explicit under/facedown move leave
        # play, even though all physical cards remain in the Play zone.
        return effect('action',[{'op':'zone_source_under','target_filter':{
            'type':'Character','types':['Character','Location'],'side':'own','keyword':'Boost'}}],optional)
    m=re.fullmatch(r'Put the top card of your deck into your discard\. If its card type is: (.+)',body)
    if m:
        branches={}
        for bullet in m[1].split('• '):
            if not bullet:
                continue
            part=re.fullmatch(r'(character|action|item|location)(?: or (character|action|item|location))?, (.+)',bullet.strip())
            child=compile_effect({'type':'action','effect':part[3][:1].upper()+part[3][1:]}) if part else None
            operations=_child_operations(child) if child else None
            if operations is None:
                return None
            for name in (part[1],part[2]):
                if name:
                    key=name.capitalize()
                    if key in branches:
                        return None
                    branches[key]=operations
        if set(branches)=={'Character','Action','Item','Location'}:
            return effect('action',[{'op':'zone_mill_type','branches_by_type':branches}],optional)
        return None
    if body=='Return this card from your discard to your hand.':
        return effect('action',[{'op':'zone_transform','zone':'discard','reference':'source','filter':{},'count':1,'destination':'hand'}],optional)
    if body=='Return that card to your hand, then choose and discard a card.':
        return effect('action',[{'op':'zone_transform','zone':'discard','reference':'event','filter':{},'count':1,'destination':'hand'},
                                {'op':'effect_block','operations':[{'op':'discard','amount':1}]}],optional)
    m=re.fullmatch(r'(?:Then, )?[Dd]iscard (a|\d+) cards? at random\.',body)
    if m:
        return effect('action',[{'op':'zone_random_discard','count':1 if m[1]=='a' else int(m[1])}],optional)
    if body=='Return this card to your hand.':
        return effect('action',[{'op':'zone_source_return'}],optional)
    m=re.fullmatch(r'If (.+?), return (.+?) from your discard to your hand\. Otherwise, put it on the top of your deck\.',body)
    if m and (predicate:=condition(m[1])) and (match:=card_filter(m[2])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':match,'count':1,'destination':'top',
                                'destination_if':{'predicate':predicate,'then':'hand','else':'top'}}],optional)
    m=re.fullmatch(r'Choose (\d+) characters of yours\. If one of them is cost (\d+) or less, return both to your hand\.',body)
    if m and int(m[1])==2:
        return effect('action',[{'op':'zone_conditional_return','count':2,'max_any_cost':int(m[2])}],optional)
    if re.fullmatch(r'Put the top card of your deck (?:facedown under (?:this character|this location)|under (?:this character|this location) facedown)\.',body):
        return effect('action',[{'op':'zone_put_under','mode':'source'}],optional)
    if body=='Put the top card of your deck facedown under one of your characters or locations with Boost. If you do, draw a card.':
        return effect('action',[{'op':'zone_put_under','mode':'choose','target_filter':{'type':'Character','types':['Character','Location'],'side':'own','keyword':'Boost'},
                                'reward_operations':[{'op':'draw','amount':1}]}],optional)
    if body=='Put a card from the top of your deck facedown under each of your other characters. If you do, those characters gain Ward until the start of your next turn.':
        return effect('action',[{'op':'zone_put_under','mode':'each_other','ward':True}],optional)
    m=re.fullmatch(r'Put (\d+) (.+? cards) from your discard on the bottom of your deck(?: in any order)?(?:\. If you do, | to )(.+)',body)
    if m and (match:=card_filter(m[2])) is not None:
        child=compile_effect({'type':'action','effect':m[3]})
        give=re.fullmatch(r'give this character (.+?) (this turn|until the start of your next turn)\.',m[3])
        if child is None and give:
            from rules_catalog import continuous_changes
            changes=continuous_changes(give[1])
            if changes:
                child=effect('action',[{'op':'self_op','operation':{'op':'apply','duration':'this_turn' if give[2]=='this turn' else 'next_start',**changes}}])
        if child and (rewards:=_child_operations(child)) is not None:
            return effect('action',[{'op':'zone_transform','zone':'discard','filter':match,'destination':'bottom','count':int(m[1]),
                                    'reward_operations':[{'op':'effect_block','operations':rewards}]}],optional)
    if re.fullmatch(r'Return all cards under (?:it|this character|this location) to your hand\.',body):
        return effect('action',[{'op':'zone_take_under'}],optional)
    if body=='Put any number of cards from under your characters and locations into your inkwell facedown and exerted.':
        return effect('action',[{'op':'zone_under_to_ink'}],optional)
    if body=='Each player may put up to 5 cards from their discard into their inkwell facedown and exerted.':
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':{},'destination':'inkwell','exerted':True,
                                'count':5,'up_to':True,'chooser_side':side} for side in ['active','nonactive']],optional)
    m=re.fullmatch(r'Return up to (\d+) (.+? cards) with cost (\d+) or less each from your discard to your hand\.',body)
    if m and (match:=card_filter(m[2])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':{**match,'max_cost':int(m[3])},
                                'destination':'hand','count':int(m[1]),'up_to':True}],optional)
    m=re.fullmatch(r'Put all cards from under chosen (.+?) on the bottom of their player\x27s deck in a random order\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'zone_under_random','target_filter':target}],optional)
    if body=='Move all damage counters from all other characters to that character.':
        return effect('action',[{'op':'zone_move_all_damage','destination':'last_target','origin':'all_other'}],optional)
    m=re.fullmatch(r'Move all damage from chosen (.+?) to this character\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'zone_move_all_damage','destination':'source','target_filter':target}],optional)
    m=re.fullmatch(r'Return up to (\d+) chosen (.+?) to their player\x27s hand\.',body)
    if m:
        wording=m[2].replace('characters','character').replace('items','item').replace('locations','location').removesuffix(' each')
        if target:=selector(wording):
            return effect('action',[{'op':'zone_permanent_choice','target_filter':target,'count':int(m[1]),'up_to':True,'destination':'hand'}],optional)
    m=re.fullmatch(r'Return chosen (.+?) to your hand to gain (\d+) lore\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'zone_permanent_choice','target_filter':target,'count':1,'destination':'hand','reward_lore':int(m[2])}],optional)
    m=re.fullmatch(r'Return chosen (.+?) to your hand\. If you returned a Hero character this way, draw (\d+) cards\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'zone_permanent_choice','target_filter':target,'count':1,'destination':'hand',
                                'reward_if_hero':[{'op':'draw','amount':int(m[2])}]}],optional)
    m=re.fullmatch(r'Put chosen (.+?) into your inkwell facedown( and exerted)?\.',body)
    if m and (target:=selector(m[1])) and target.get('side')=='own':
        return effect('action',[{'op':'zone_permanent_choice','target_filter':target,'count':1,'destination':'inkwell','exerted':bool(m[2])}],optional)
    m=re.fullmatch(r'Put all (.+?) (on the bottom of their players\x27 decks in any order|into their players\x27 inkwells facedown and exerted)\.',body)
    if m:
        wording=m[1].replace('characters','character').replace('items','item').replace('locations','location')
        if target:=selector(wording):
            return effect('action',[{'op':'zone_mass_move','target_filter':target,'destination':'bottom' if m[2].startswith('on') else 'inkwell','exerted':True}],optional)
    if body=='Each player chooses 2 of their characters and puts them into their inkwell facedown and exerted.':
        return effect('action',[{'op':'zone_permanent_choice','target_filter':{'type':'Character','side':'own'},'count':2,
                                'destination':'inkwell','exerted':True,'chooser_side':side} for side in ['active','nonactive']],optional)
    m=re.fullmatch(r'Put the top (card|\d+ cards) of your deck into your discard\.',body)
    if m:
        return effect('action',[{'op':'zone_mill','amount':1 if m[1]=='card' else int(m[1].split()[0])}],optional)
    m=re.fullmatch(r'(Put the top (?:card|\d+ cards) of your deck into your discard\.) (?:Then, )?(.+)',body)
    if m:
        first=compile_zone({'type':'action','effect':m[1]})
        linked_damage=re.fullmatch(r'You may deal (\d+) damage to chosen character for each item card put into your discard this way\.',m[2])
        if first and linked_damage:
            damage={'op':'damage','selector':'character','amount':{'kind':'multiply','factor':int(linked_damage[1]),'value':{'kind':'context','key':'milled_item_count'}}}
            return effect('action',first['operations']+[{'op':'effect_block','operations':[{'op':'optional','operations':[damage]}]}],optional)
        child=compile_effect({'type':'action','effect':m[2]})
        if first and child and not any(o['op'] in {'damage','damage_all','batch_damage'} for o in child['operations']):
            operations=_child_operations(child)
            if operations is not None:
                return effect('action',([{'op':'optional','operations':first['operations']}] if optional else first['operations'])+[{'op':'effect_block','operations':operations}])
    m=re.fullmatch(r'Put all cards from under (?:this location|this character|him|her|it) into your hand(?:\. If you do, banish (?:this location|this character|him|her|it))?\.',body)
    if m:
        return effect('action',[{'op':'zone_take_under','banish_source':'If you do' in body}],optional)
    m=re.fullmatch(r'Put (an? .+?) from your hand into your inkwell facedown( and exerted)? to draw (a|\d+) cards?\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'hand','filter':match,'destination':'inkwell','count':1,
                                'exerted':bool(m[2]),'reward_operations':[{'op':'draw','amount':1 if m[3]=='a' else int(m[3])}]}],optional)
    m=re.fullmatch(r'(Return .+? from your discard to your hand|Put .+? from your discard on the bottom of your deck)\. If you do, (.+)',body)
    if m:
        first=m[1]
        words=first.removeprefix('Return ').removeprefix('Put ')
        words=re.sub(r' from your discard (?:to your hand|on the bottom of your deck)$','',words)
        match=card_filter(words)
        child=compile_effect({'type':'action','effect':m[2]})
        if match is not None and child and not any(o['op'] in {'damage','damage_all','batch_damage'} for o in child['operations']):
            rewards=_child_operations(child)
            if rewards is not None:
                return effect('action',[{'op':'zone_transform','zone':'discard','filter':match,
                                        'destination':'hand' if first.startswith('Return') else 'bottom','count':1,'reward_operations':rewards}],optional)
    m=re.fullmatch(r'Put any number of cards from your hand on the bottom of your deck in any order\. If you do, draw that number of cards plus (\d+)\.',body)
    if m:
        return effect('action',[{'op':'zone_hand_bottom','draw_plus':int(m[1])}],optional)
    m=re.fullmatch(r'Put all cards that were under (?:him|her|them|this character) under another chosen (character or location of yours)( facedown)?\.',body)
    if m and (target:=selector(m[1])):
        target['other']=True
        return effect('action',[{'op':'zone_under_departed','target_filter':target,'faceup':not bool(m[2]),
                                'ruling':{'rules':['7.6.2','1.1.1'],'current_official_text':'https://cards.disneylorcana.com/en-US/',
                                          'older_notes':'references/winterspell-set-notes.txt',
                                          'interpretation':'Older notes quote no orientation and preserve faceup discard state; explicit facedown in current official gallery/pinned text controls when present.'}}],optional)
    m=re.fullmatch(r'Return (.+? card) you played this turn with cost (\d+) or less from your discard to your hand\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':{**match,'max_cost':int(m[2])},
                                'played_this_turn':True,'destination':'hand','count':1}],optional)
    m=re.fullmatch(r'Return (.+? card) with (\d+) ([¤⛉◊]) or more from your discard to your hand\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':match,
                                'minimum_stat':{'stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[m[3]],'value':int(m[2])},
                                'destination':'hand','count':1}],optional)
    m=re.fullmatch(r'Put (this card)(?: from your discard)? (?:on the bottom of your deck|into your inkwell facedown( and exerted)?)\.',body)
    if m:
        return effect('action',[{'op':'zone_transform','zone':'discard','reference':'source','filter':{},
                                'destination':'bottom' if 'bottom' in body else 'inkwell','exerted':bool(m[2]),'count':1}],optional)
    m=re.fullmatch(r'Put (an? .+?) from your discard into your inkwell facedown( and exerted)?\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':match,'destination':'inkwell','count':1,'exerted':bool(m[2])}],optional)
    m=re.fullmatch(r'Put up to (\d+) cards from chosen player\x27s discard on the bottom of their deck in any order\.',body)
    if m:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':{},'side':'any','destination':'bottom','count':int(m[1]),'up_to':True}],optional)
    m=re.fullmatch(r'Put (\d+) (cards|.+? cards) from your discard on the bottom of your deck(?: in any order)? or banish (?:him|her|this character)\.',body)
    if m and (match:=card_filter(m[2])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':match,'destination':'bottom','count':int(m[1]),'fallback_banish_source':True}],optional,alternative='banish_source')
    m=re.fullmatch(r'Put (an? .+?) from chosen player\x27s discard on the bottom of their deck to gain (\d+) lore\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect('action',[{'op':'zone_transform','zone':'discard','filter':match,'side':'any','destination':'bottom','count':1,'reward_lore':int(m[2])}],optional)
    m=re.fullmatch(r'(?:Draw a card|draw a card) from the bottom of your deck\.',body)
    if m:
        return effect('action',[{'op':'zone_draw_bottom'}],optional)
    if body=='Put this card on the top of your deck.':
        return effect('action',[{'op':'zone_source_move','destination':'top'}],optional)
    if body=='Each player shuffles all character cards from their discard into their deck.':
        return effect('action',[{'op':'zone_shuffle_discards','filter':{'type':'Character'},'side':side} for side in ['active','nonactive']],optional)
    return None


class ZoneMixin:
    def _zone_seat(self,s,op,owner):
        if 'zone_owner' in op:
            return op['zone_owner']
        if op.get('chooser_side'):
            return s.active if op['chooser_side']=='active' else 1-s.active
        side=op.get('side','own')
        return owner if side=='own' else 1-owner if side=='opponent' else s.active if side=='active' else 1-s.active

    def _zone_pool(self,s,op,owner,source,context,player):
        rows=getattr(s.players[player],op['zone'])
        played={r['card_instance'] for r in s.history if r['event']=='played' and r['player']==owner and r.get('card_instance') is not None}
        event=context.get('event',{})
        source_instance=event.get('source_instance')
        # "This card" / "that card" in a discard: the card in the stay the reference names. One that
        # left the discard and came back is a new card (7.1.6), and the part fails (6.1.11.1).
        in_discard=op['zone']=='discard'
        result=[]
        for index,card in enumerate(rows):
            if op.get('reference')=='source' and not same_stay(card,source_instance,event.get('source_stay') if in_discard else None):
                continue
            if op.get('reference')=='event' and not same_stay(card,event.get('event_instance'),event.get('event_stay') if in_discard else None):
                continue
            if op.get('played_this_turn') and card.instance not in played:
                continue
            if not self.card_matches(card,op.get('filter',{})):
                continue
            minimum=op.get('minimum_stat')
            if minimum and self.cards[card].get(minimum['stat'],0)<minimum['value']:
                continue
            result.append(index)
        return result

    def _zone_continue(self,s,q):
        self._run_program(s,q['remaining'],q['owner'],q['source'],q['context'])

    def start_zone(self,s,op,remaining,owner,source,context):
        kind=op['op']
        if kind=='zone_source_under':
            origin=self.own_card(s,source,context.get('event',{}))
            if origin is None or self.cards[origin.card]['type']!='Character':
                context['success']=False
                return False
            pool=[uid for uid in self.targets(s,op['target_filter'],owner,source,required=False)
                  if uid!=origin.uid]
            pool=self.filter_required_targets(s,pool,owner)
            if not pool:
                context['success']=False
                return False
            self._suspend(s,'zone_source_under_target',owner,source,remaining,context,operation=op,pool=pool)
            return True
        if kind=='zone_mill_type':
            p=s.players[owner]
            if not p.deck:
                context['success']=False
                return False
            cid=p.deck.pop(0)
            self._to_discard(s,owner,[cid],'deck')
            context['milled_cards']=[cid]
            context['success']=True
            self._run_program(s,[{'op':'effect_block','operations':op['branches_by_type'][self.cards[cid]['type']]}]+remaining,owner,source,context)
            return True
        if kind=='zone_random_discard':
            p=s.players[owner]
            s.shuffle_counter+=1
            indices=random.Random(f'{s.random_seed}:{s.shuffle_counter}:discard-random:{owner}').sample(range(len(p.hand)),min(len(p.hand),op['count']))
            cards=[p.hand[i] for i in indices]
            for index in sorted(indices,reverse=True):
                p.hand.pop(index)
            self._to_discard(s,owner,cards,'hand')
            for cid in cards:
                self._emit(s,'discarded',owner,card=cid)
            context['success']=len(cards)>=op['count']
            return False
        if kind=='zone_source_return':
            event=context.get('event',{})
            target=self.own_card(s,source,event)
            if target:
                seat,_=self.find(s,target.uid)
                self._remove(s,seat,target,'hand')
                context['success']=True
            else:
                p=s.players[owner]
                # "Return this card": the card in the discard stay its event named (7.1.6, 6.1.11.1).
                index=next((i for i,c in enumerate(p.discard) if same_stay(c,event.get('source_instance'),event.get('source_stay'))),None)
                context['success']=index is not None
                if index is not None:
                    cid=p.discard.pop(index);p.hand.append(cid)
                    self._emit(s,'discard_left',owner,card=cid)
            return False
        if kind=='zone_conditional_return':
            pool=self.targets(s,{'type':'Character','side':'own'},owner,source,required=False)
            if not pool:
                context['success']=False
                return False
            self._suspend(s,'zone_conditional_return',owner,source,remaining,context,operation=op,pool=pool,
                          chosen_uids=[],maximum=min(op['count'],len(pool)))
            return True
        if kind=='zone_put_under':
            p=s.players[owner]
            if op['mode']=='source':
                target=self.own_card(s,source,context.get('event',{}))
                if not target or not p.deck:
                    context['success']=False
                    return False
                target.under.append({'card':p.deck.pop(0),'faceup':False})
                self._emit(s,'under_put',owner,target)
                context['success']=True
                return False
            if op['mode']=='each_other':
                card=self.own_card(s,source,context.get('event',{}))
                pool=[b.uid for b in p.board if (card is None or b.uid!=card.uid) and self.cards[b.card]['type']=='Character']
                maximum=min(len(pool),len(p.deck))
                if not maximum:
                    context['success']=not pool
                    return False
                self._suspend(s,'zone_put_under_order',owner,source,remaining,context,operation=op,pool=pool,
                              chosen_uids=[],maximum=maximum,required=len(pool))
                return True
            pool=self.targets(s,op['target_filter'],owner,source,chosen=False)
            if not pool or not p.deck:
                context['success']=False
                return False
            self._suspend(s,'zone_put_under_target',owner,source,remaining,context,operation=op,pool=pool)
            return True
        if kind=='zone_under_to_ink':
            self._suspend(s,'zone_under_to_ink',owner,source,remaining,context,operation=op,selected_under=[])
            return True
        if kind=='zone_mass_move':
            rows=[self.find(s,uid) for uid in self.targets(s,op['target_filter'],owner,source,chosen=False)]
            if op['destination']=='bottom':
                return self._zone_prepare_mass_bottom(s,rows,op,remaining,owner,source,context)
            self.remove_batch(s,rows,'inkwell',ink_exerted=op['exerted'])
            return False
        if kind=='zone_move_all_damage' and op.get('origin')=='all_other':
            _,target=self.find(s,context.get('target'))
            if target:
                origins=[(seat,b) for seat,p in enumerate(s.players) for b in p.board if b.uid!=target.uid and self.cards[b.card]['type']=='Character']
                self._zone_move_damage(s,origins,target,owner,context,source)
            return False
        if kind in {'zone_under_random','zone_permanent_choice','zone_move_all_damage'}:
            player=owner
            if op.get('chooser_side'):
                player=s.active if op['chooser_side']=='active' else 1-s.active
            pool=self.targets(s,op['target_filter'],player,source,required=False)
            if kind=='zone_move_all_damage':
                card=self.own_card(s,source,context.get('event',{}))
                pool=[uid for uid in pool if card is not None and uid!=card.uid]
            if not pool:
                context['success']=False
                return False
            maximum=max(0,min(op.get('count',1),len(pool)))
            if not maximum:
                context['success']=True
                return False
            self._suspend(s,'zone_permanent_pick',owner,source,remaining,context,operation=op,
                          pool=pool,chosen_uids=[],maximum=maximum,chooser=player)
            s.selection['player']=player
            return True
        if kind=='zone_mill':
            p=s.players[owner]
            amount=min(op['amount'],len(p.deck))
            cards=p.deck[:amount];del p.deck[:amount]
            self._to_discard(s,owner,cards,'deck')
            context['milled_cards']=list(cards)
            context['milled_item_count']=sum(self.cards[c]['type']=='Item' for c in cards)
            context['success']=bool(cards)
            return False
        if kind=='zone_take_under':
            b=self.own_card(s,source,context.get('event',{}));seat=self.find(s,source)[0]
            if b is None:
                context['success']=False
                return False
            cards=[u['card'] for u in b.under]
            b.under=[]
            s.players[owner].hand.extend(cards)
            # "Put all cards from under this location into your hand" with no card under it moves
            # no card: that effect resolved with no effect, so [A] didn't happen (6.1.1) and "If
            # you do, banish this location" doesn't follow (6.1.5.1; decision 2, RULES-DECISIONS
            # section 6). The glossary's empty-hand exception is for "discard your hand" only.
            context['success']=bool(cards)
            if op.get('banish_source') and cards:
                self._remove(s,seat,b,'discard')
            return False
        if kind=='zone_draw_bottom':
            p=s.players[owner]
            if p.deck:
                p.hand.append(p.deck.pop());p.drawn+=1
                self._emit(s,'draw',owner)
            else:
                p.failed_draw=True
            return False
        if kind=='zone_shuffle_discards':
            player=self._zone_seat(s,op,owner);p=s.players[player]
            cards=[c for c in p.discard if self.card_matches(c,op['filter'])]
            instances={c.instance for c in cards}
            p.discard=[c for c in p.discard if c.instance not in instances]
            p.deck.extend(cards)
            for card in cards:
                self._emit(s,'discard_left',player,card=card)
            self._shuffle(s,player)
            return False
        if kind=='zone_source_move':
            b=self.own_card(s,source,context.get('event',{}));seat=self.find(s,source)[0]
            if b is None:
                context['success']=False
                return False
            entries=[{'card':b.card,'faceup':True}]+deepcopy(b.under)
            self._remove(s,seat,b,'deck')
            del s.players[seat].deck[-len(entries):]
            group=s.next_group;s.next_group+=1
            s.limbo.extend({'owner':seat,'group':group,**entry} for entry in entries)
            self._suspend(s,'zone_stack_order',owner,source,remaining,context,operation=op,zone_owner=seat,group=group,offset=0)
            s.selection['player']=seat
            return True
        if kind=='zone_hand_bottom':
            self._suspend(s,'zone_hand_bottom',owner,source,remaining,context,operation=op,zone_owner=owner,moved=0)
            return True
        if kind=='zone_under_departed':
            event=context.get('event',{})
            recorded={instance:stay for instance,stay in event.get('under_stays',[])}
            # "All cards that were under him": each in the discard stay it entered with him. One that
            # left the discard and came back is a new card, not one of them (7.1.6, 6.1.11.1).
            instances=[instance for instance in event.get('under_instances',[])
                       if any(same_stay(c,instance,recorded.get(instance)) for c in s.players[owner].discard)]
            pool=[b for b in self.targets(s,op['target_filter'],owner,source)]
            if not pool or not instances:
                context['success']=False
                return False
            self._suspend(s,'zone_under_target',owner,source,remaining,context,operation=op,
                          zone_owner=owner,pool=pool,remaining_instances=list(instances))
            return True
        if kind=='zone_transform':
            if op.get('destination_if'):
                branch=op['destination_if']
                op={**op,'destination':branch['then'] if self.condition_holds(s,branch['predicate'],owner,source,context.get('event')) else branch['else']}
            if op.get('side')=='any' and 'zone_owner' not in op:
                self._suspend(s,'zone_player',owner,source,remaining,context,operation=op)
                return True
            player=self._zone_seat(s,op,owner)
            pool=self._zone_pool(s,op,owner,source,context,player)
            # Fewer cards than the count are all taken: the player does as much as possible (1.2.3,
            # 6.1.2). Mamá Imelda - No-Nonsense Ancestor's "put 3 cards from your discard on the
            # bottom of your deck in any order or banish her" with 1 or 2 cards puts those on the
            # bottom and she stays; "banish her" is the effect's other mode, chosen in `_choices`
            # (6.1.5.2; decision 4, engine-rs/docs/RULES-DECISIONS.md section 8). Too few cards used
            # to banish her (`fallback_banish_source`, no longer read).
            maximum=min(op['count'],len(pool))
            if not maximum and not op.get('up_to'):
                context['success']=False
                return False
            self._suspend(s,'zone_transform',owner,source,remaining,context,operation=op,zone_owner=player,
                          maximum=maximum,selected_instances=[])
            if op.get('chooser_side'):
                s.selection['player']=player
            return True
        raise RuntimeError('Unknown zone operation: '+kind)

    def zone_choices(self,s):
        q=s.selection;kind=q['kind'];op=q['operation'];player=q.get('zone_owner',q['owner']);p=s.players[player]
        if kind=='zone_source_under_target':
            return [{'kind':'vm_zone_source_under','target':uid} for uid in q['pool']]
        if kind=='zone_source_under_position':
            _,target=self.find(s,q['target'])
            return [{'kind':'vm_zone_under_position','index':i} for i in range(len(target.under)+1)]
        if kind=='zone_conditional_return':
            targets,_=self.required_group_choices(s,q['pool'],q['player'],q['chosen_uids'],q['maximum'],canonical=False)
            return [{'kind':'vm_zone_return_character','target':uid} for uid in targets]
        if kind in {'zone_put_under_target','zone_put_under_order'}:
            return [{'kind':'vm_zone_under_recipient','target':uid} for uid in q['pool'] if uid not in q.get('chosen_uids',[])]
        if kind=='zone_under_to_ink':
            selected={entry['instance'] for entry in q['selected_under']}
            return [{'kind':'vm_zone_finish'}]+[{'kind':'vm_zone_under_ink','target':b.uid,'index':index}
                for b in p.board if self.cards[b.card]['type'] in {'Character','Location'}
                for index,entry in enumerate(b.under) if entry['card'].instance not in selected]
        if kind=='zone_permanent_pick':
            candidates,finish=self.required_group_choices(s,q['pool'],q['player'],q['chosen_uids'],q['maximum'],canonical=bool(op.get('up_to')))
            actions=[{'kind':'vm_zone_permanent','target':uid} for uid in candidates]
            if op.get('up_to') and finish:
                actions.append({'kind':'vm_zone_finish'})
            return actions
        if kind=='zone_mass_order':
            return [{'kind':'vm_zone_mass_order','index':i} for i,e in enumerate(s.limbo) if e['group']==q['group']]
        if kind=='zone_player':
            return [{'kind':'vm_zone_player','player':i} for i in (0,1)]
        if kind=='zone_hand_bottom':
            return [{'kind':'vm_zone_finish'}]+[{'kind':'vm_zone_bottom','index':i} for i in range(len(p.hand))]
        if kind=='zone_under_target':
            return [{'kind':'vm_zone_target','target':uid} for uid in q['pool']]
        if kind=='zone_under_order':
            return [{'kind':'vm_zone_under_order','index':i} for i,c in enumerate(p.discard) if c.instance in q['remaining_instances']]
        if kind=='zone_stack_order':
            return [{'kind':'vm_zone_stack_order','index':i} for i,e in enumerate(s.limbo) if e['group']==q['group']]
        if kind=='zone_transform':
            pool=self._zone_pool(s,op,q['owner'],q['source'],q['context'],player)
            selected=set(q['selected_instances'])
            actions=[{'kind':'vm_zone_pick','index':i} for i in pool if getattr(p,op['zone'])[i].instance not in selected] if len(selected)<q['maximum'] else []
            if op.get('up_to') or len(selected)>=q['maximum']:
                actions.append({'kind':'vm_zone_finish'})
            return actions
        raise RuntimeError('Unknown zone selection: '+kind)

    def _zone_commit_transform(self,s,q):
        op=q['operation'];owner=q['owner'];player=q['zone_owner'];p=s.players[player]
        source_zone=getattr(p,op['zone'])
        cards=[]
        for instance in q['selected_instances']:
            index=next((i for i,c in enumerate(source_zone) if c.instance==instance),None)
            if index is not None:
                cards.append(source_zone.pop(index))
        destination=op['destination']
        if destination=='bottom':
            p.deck.extend(cards)
            if op['zone']=='discard' and cards:
                s.public_events.append({'event':'known_bottom_order','player':player,'cards':list(cards)})
        elif destination=='top':
            p.deck[0:0]=cards
            if op['zone']=='discard' and cards:
                s.public_events.append({'event':'known_top_order','player':player,'cards':list(cards)})
        elif destination=='inkwell':
            self._put_inkwell(s,player,cards,exerted=op.get('exerted',False),origin_zone=op['zone'])
        else:
            getattr(p,destination).extend(cards)
        if op['zone']=='discard' and destination!='inkwell':
            for card in cards:
                self._emit(s,'discard_left',player,card=card)
        complete=len(cards)>=op['count'] or op.get('up_to',False)
        q['context']['success']=complete
        if complete and op.get('reward_lore'):
            s.players[owner].lore+=op['reward_lore']
        if complete and op.get('reward_operations'):
            q['remaining']=list(op['reward_operations'])+q['remaining']
        self._zone_continue(s,q)

    def resume_zone(self,s,action,q):
        kind=q['kind'];op=q['operation'];owner,source,context=q['owner'],q['source'],q['context']
        player=q.get('zone_owner',owner);p=s.players[player]
        if kind=='zone_source_under_target':
            self.record_chosen(s,q['player'],action['target'],source,context)
            q.update(kind='zone_source_under_position',target=action['target'])
            _,target=self.find(s,q['target'])
            if target.under:
                s.selection=q
            else:
                self._zone_commit_source_under(s,q,0)
            return
        if kind=='zone_source_under_position':
            self._zone_commit_source_under(s,q,action['index'])
            return
        if kind=='zone_conditional_return':
            self.record_chosen(s,q['player'],action['target'],source,context)
            q['chosen_uids'].append(action['target'])
            if len(q['chosen_uids'])<q['maximum']:
                s.selection=q
                return
            rows=[self.find(s,uid) for uid in q['chosen_uids']]
            rows=[(seat,b) for seat,b in rows if b]
            if any(self.cards[b.card]['cost']<=op['max_any_cost'] for _,b in rows):
                self.remove_batch(s,rows,'hand')
                context['success']=True
            else:
                context['success']=False
            self._zone_continue(s,q)
            return
        if kind in {'zone_put_under_target','zone_put_under_order'}:
            if kind=='zone_put_under_target':
                self.record_chosen(s,q['player'],action['target'],source,context)
            selected=q.setdefault('chosen_uids',[])
            selected.append(action['target'])
            if kind=='zone_put_under_order' and len(selected)<q['maximum']:
                s.selection=q
                return
            recipients=[]
            for uid in selected:
                _,target=self.find(s,uid)
                if target and p.deck:
                    target.under.append({'card':p.deck.pop(0),'faceup':False})
                    recipients.append(target)
            for target in recipients:
                self._emit(s,'under_put',owner,target)
            complete=len(recipients)>=q.get('required',1)
            context['success']=complete
            if complete and op.get('ward'):
                for target in recipients:
                    self.add_timed(s,owner,target,{'duration':'next_start','keywords':{'Ward':1}})
            if complete and op.get('reward_operations'):
                q['remaining']=[{'op':'effect_block','operations':op['reward_operations']}]+q['remaining']
            self._zone_continue(s,q)
            return
        if kind=='zone_under_to_ink':
            if action['kind']=='vm_zone_under_ink':
                _,b=self.find(s,action['target'])
                q['selected_under'].append({'parent':b.uid,'instance':b.under[action['index']]['card'].instance})
                s.selection=q
                return
            cards=[]
            for chosen in q['selected_under']:
                _,b=self.find(s,chosen['parent'])
                if b:
                    index=next((i for i,entry in enumerate(b.under) if entry['card'].instance==chosen['instance']),None)
                    if index is not None:
                        cards.append(b.under.pop(index)['card'])
            self._put_inkwell(s,owner,cards,exerted=True,origin_zone='under')
            context['success']=True
            self._zone_continue(s,q)
            return
        if kind=='zone_permanent_pick':
            if action['kind']=='vm_zone_permanent':
                self.record_chosen(s,q['player'],action['target'],source,context)
                q['chosen_uids'].append(action['target'])
                if len(q['chosen_uids'])<q['maximum']:
                    s.selection=q
                    return
            rows=[self.find(s,uid) for uid in q['chosen_uids']]
            rows=[(seat,b) for seat,b in rows if b]
            if op['op']=='zone_under_random':
                seat,b=rows[0]
                cards=[u['card'] for u in b.under];b.under=[]
                s.shuffle_counter+=1
                random.Random(f'{s.random_seed}:{s.shuffle_counter}:under-bottom:{seat}').shuffle(cards)
                s.players[seat].deck.extend(cards)
            elif op['op']=='zone_move_all_damage':
                target=self.own_card(s,source,context.get('event',{}))
                self._zone_move_damage(s,rows,target,owner,context,source)
            elif op['destination']=='bottom':
                if self._zone_prepare_mass_bottom(s,rows,op,q['remaining'],owner,source,context):
                    return
            else:
                hero=any('Hero' in self.classifications(s,b) for _,b in rows)
                self.remove_batch(s,rows,op['destination'],ink_exerted=op.get('exerted',False))
                context['success']=bool(rows)
                if rows and op.get('reward_lore'):
                    s.players[owner].lore+=op['reward_lore']
                if hero and op.get('reward_if_hero'):
                    q['remaining']=[{'op':'effect_block','operations':op['reward_if_hero']}]+q['remaining']
            self._zone_continue(s,q)
            return
        if kind=='zone_mass_order':
            entry=s.limbo.pop(action['index'])
            s.players[entry['owner']].deck.append(entry['card'])
            if entry['faceup']:
                s.public_events.append({'event':'known_bottom_order','player':entry['owner'],'card':entry['card'],'position':q['ordered']})
            q['ordered']+=1
            if any(e['group']==q['group'] for e in s.limbo):
                s.selection=q
                return
            if q['groups']:
                next_group=q['groups'].pop(0)
                q.update(group=next_group['group'],player=next_group['owner'],ordered=0)
                s.selection=q
                return
            self._zone_continue(s,q)
            return
        if kind=='zone_player':
            child={**op,'zone_owner':action['player']}
            if not self.start_zone(s,child,q['remaining'],owner,source,context):
                self._zone_continue(s,q)
            return
        if kind=='zone_hand_bottom':
            if action['kind']=='vm_zone_bottom':
                p.deck.append(p.hand.pop(action['index']));q['moved']+=1
                s.selection=q
                return
            # Finishing with no card put on the bottom moves no card: that effect
            # resolved with no effect, so [A] wasn't done (6.1.1) and "If you do,
            # draw that number of cards plus 1" doesn't happen (6.1.5.1 and its
            # Example B; decision 10, RULES-DECISIONS section 14). Choosing zero
            # isn't doing [A]: it ends as a declined "may" does (6.1.4).
            if q['moved']:
                self._draw(p,q['moved']+op['draw_plus'],s,player)
            context['success']=bool(q['moved'])
        elif kind=='zone_under_target':
            self.record_chosen(s,q['player'],action['target'],source,context)
            q.update(kind='zone_under_order',target=action['target'])
            s.selection=q
            return
        elif kind=='zone_under_order':
            _,target=self.find(s,q['target'])
            cid=p.discard.pop(action['index'])
            target.under.append({'card':cid,'faceup':op['faceup']})
            q['remaining_instances'].remove(cid.instance)
            self._emit(s,'discard_left',player,card=cid)
            self._emit(s,'under_put',player,target)
            if any(c.instance in q['remaining_instances'] for c in p.discard):
                s.selection=q
                return
            context['success']=True
        elif kind=='zone_stack_order':
            entry=s.limbo.pop(action['index'])
            p.deck.insert(q['offset'],entry['card']);q['offset']+=1
            if entry['faceup']:
                s.public_events.append({'event':'known_top_order','player':player,'card':entry['card'],'position':q['offset']-1})
            if any(e['group']==q['group'] for e in s.limbo):
                s.selection=q
                return
        elif kind=='zone_transform':
            if action['kind']=='vm_zone_pick':
                cid=getattr(p,op['zone'])[action['index']]
                q['selected_instances'].append(cid.instance)
                if len(q['selected_instances'])<q['maximum']:
                    s.selection=q
                    return
            self._zone_commit_transform(s,q)
            return
        else:
            raise RuntimeError('Unknown zone continuation: '+kind)
        self._zone_continue(s,q)

    def _zone_commit_source_under(self,s,q,position):
        """Transfer one entire old stack into a receiver's stack, in Play.

        The old stack dissolves (5.1.1.7), and its ordered physical cards join
        the receiver's new stack. Every transferred card gains the departing
        top's explicit facedown state. No ordinary zone-change reset, playing,
        banishment, or discard happens. Damage nevertheless ceases on leaving
        play (1.9.6). The whole transfer precedes per-card under-put events.
        """
        owner,source,context=q['owner'],q['source'],q['context']
        origin=self.own_card(s,source,context.get('event',{}))
        seat,target=self.find(s,q['target'])
        if origin is None or target is None or origin.uid==target.uid or seat!=owner:
            context['success']=False
            self._zone_continue(s,q)
            return
        # Capture the original public source/LKI and departing observers before
        # any card becomes private. Prior under cards were already not in play.
        self._remember_departure(s,origin,expire_source=False)
        self._queue(s,owner,origin,'leaves')
        self._emit(s,'leaves',owner,origin,destination='play',destination_position='under',under_target=target.uid)
        self.end_source_durations(s,origin.uid,origin.card.instance)
        block=[{'card':origin.card,'faceup':False}]+[{**deepcopy(entry),'faceup':False} for entry in origin.under]
        origin.damage=0
        origin.under=[]
        s.players[owner].board.remove(origin)
        target.under[position:position]=block
        for _ in block:
            # The recipient is public; transferred faces/physical identities
            # are private to both players (7.4.2.1), even if formerly faceup.
            self._emit(s,'under_put',owner,target,origin_zone='play')
        context['success']=True
        self._zone_continue(s,q)

    def zone_observation(self,s,q,seat):
        result=deepcopy(q)
        if q['kind']=='zone_under_to_ink':
            result.pop('selected_under',None)
            result['selected_count']=len(q['selected_under'])
        for key in ('remaining_instances','selected_instances'):
            result.pop(key,None)
        if q['kind']=='zone_under_order':
            result['visible_cards']=[c for c in s.players[q['zone_owner']].discard if c.instance in q['remaining_instances']]
        elif q['kind']=='zone_stack_order':
            result['visible_cards']=[e['card'] if e['faceup'] else None for e in s.limbo if e['group']==q['group']]
        elif q['kind']=='zone_mass_order':
            result['visible_cards']=[e['card'] if e['faceup'] else None for e in s.limbo if e['group']==q['group']]
        elif q['kind']=='zone_transform':
            result['selected_count']=len(q['selected_instances'])
            if q['operation']['zone']=='hand' and seat!=q['player']:
                result['visible_cards']=None
        return result

    def _zone_move_damage(self,s,origins,target,owner,context,source=None):
        total=sum(b.damage for _,b in origins)
        removed=[(seat,b,b.damage) for seat,b in origins]
        for _,b in origins:
            b.damage=0
        incoming=self.modify_damage(s,target,total,'move')
        target_owner,_=self.find(s,target.uid)
        target.damage+=incoming
        if incoming:
            # Rule 1.8.1.4 with 1.9.3: moved damage is damage the target takes from the ability.
            self.credit_damage(s,target,source,context)
        for seat,b,amount in removed:
            if amount:
                self._emit(s,'healed',seat,b,amount=amount,by_owner=owner)
        if incoming:
            self._emit(s,'damage',target_owner,target,amount=incoming,by_owner=owner,method='move')
        context.update(success=total>0,removed_damage=total)

    def _zone_prepare_mass_bottom(self,s,rows,op,remaining,owner,source,context):
        grouped={}
        for seat,b in rows:
            grouped.setdefault(seat,[]).extend([{'card':b.card,'faceup':True}]+deepcopy(b.under))
        self.remove_batch(s,rows,'deck')
        groups=[]
        for seat in [s.active,1-s.active]:
            entries=grouped.get(seat,[])
            if not entries:
                continue
            del s.players[seat].deck[-len(entries):]
            group=s.next_group;s.next_group+=1
            s.limbo.extend({'group':group,'owner':seat,**entry} for entry in entries)
            groups.append({'group':group,'owner':seat})
        if not groups:
            return False
        first=groups.pop(0)
        self._suspend(s,'zone_mass_order',owner,source,remaining,context,operation=op,group=first['group'],groups=groups,ordered=0)
        s.selection['player']=first['owner']
        return True
