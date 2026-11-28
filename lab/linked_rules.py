"""Effects with explicit player/card references retain those references (6.7)."""
import re
import random
import lab

LINKED_OPERATORS={'linked_draw','linked_player','linked_event_card','linked_shuffle','linked_shuffle_target','linked_random_discard','linked_apply_if','linked_banish_draw','linked_same_name_banish','linked_heal_spread','linked_family','linked_singers_ready'}
LINKED_OPERATORS.add('linked_family_resume')


def compile_linked(a):
    if a['type']!='action':
        return None
    from rules_catalog import compile_effect,effect,selector
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    if body=="Each player draws 2 cards and gains 2 lore. If 2 or more characters sang this song, ready them. They can't quest for the rest of this turn.":
        return effect('action',[{'op':'draw_both','amount':2},{'op':'lore','side':'both','amount':2},
                               {'op':'linked_singers_ready','minimum':2}],optional)
    if body=="Until the start of your next turn, chosen opposing character gains Reckless and, if you have 2 or more opponents, can't challenge your characters or locations.":
        return effect('action',[{'op':'apply','selector':selector('opposing character'),'duration':'next_start','keywords':{'Reckless':1}},
                               {'op':'linked_apply_if','minimum_opponents':2,'duration':'next_start','restrictions':{'challenge_owner':True}}],optional)
    if body=='If 2 or more characters sang this song, ready them. They can\'t quest for the rest of this turn.':
        return effect('action',[{'op':'linked_singers_ready','minimum':2}],optional)
    if body=='for each opposing player, you may choose a character of theirs. They can\'t ready at the start of their next turn.':
        return effect('action',[{'op':'apply','selector':selector('opposing character'),'duration':'target_next_ready','restrictions':{'ready':True}}],True)
    m=re.fullmatch(r'[Cc]hosen (.+?) gets ([+-]\d+) ([¤⛉◊]) (this turn|until the start of your next turn) for each (.+)\.',body)
    if m and (target:=selector(m[1])):
        from rules_catalog import count_expression
        if count:=count_expression(m[5]):
            return effect('action',[{'op':'apply','selector':target,'duration':'this_turn' if m[4]=='this turn' else 'next_start',
                'changes':{{'¤':'strength','⛉':'willpower','◊':'lore'}[m[3]]:{'kind':'multiply','factor':int(m[2]),'value':count}}}],optional)
    if body=='Remove up to 4 damage total from any number of your characters. You gain 1 lore for each 1 damage removed this way.':
        return effect('action',[{'op':'linked_heal_spread','maximum':4,'lore_per_damage':1}],optional)
    if body=='Chosen opponent chooses 3 of their characters and returns one of those cards to their hand, puts one on the bottom of their deck, and puts one on the top of their deck.':
        return effect('action',[{'op':'linked_family','maximum':3}],optional)
    if body=='Choose a character. Banish all other characters with the same name as that character.':
        return effect('action',[{'op':'linked_same_name_banish','selector':selector('character'),'types':['Character'],'exclude_target':True}],optional)
    if body=='Banish chosen item or location and all other items or locations with the same name.':
        return effect('action',[{'op':'linked_same_name_banish','selector':selector('item or location'),'types':['Item','Location']}],optional)
    m=re.fullmatch(r'[Bb]anish (chosen .+?|another chosen .+?|this item|this character|this location) to (.+)',body)
    if m and (target:=selector(m[1].removeprefix('chosen '))):
        following=compile_effect({'type':'action','effect':m[2]})
        def has_damage(value):
            if isinstance(value,list):
                return any(has_damage(v) for v in value)
            if not isinstance(value,dict):
                return False
            return value.get('op') in {'damage','batch_damage','damage_all','damage_choose_group'} or any(has_damage(v) for v in value.values())
        if following and not has_damage(following['operations']):
            from rules_catalog import _scoped_operations
            return effect('action',[{'op':'banish','selector':target},{'op':'effect_block','operations':_scoped_operations(following),'requires_previous':True}],optional)
    m=re.fullmatch(r'[Ee]ach player draws (\d+) cards, then discards (\d+) cards at random\. Choose an opposing character and deal (\d+) damage to them for each action card discarded this way\.',body)
    if m:
        return effect('action',[{'op':'draw_both','amount':int(m[1])},{'op':'linked_random_discard','side':'both','amount':int(m[2])},
            {'op':'effect_block','operations':[{'op':'damage','selector':selector('opposing character'),'amount':{'kind':'multiply','factor':int(m[3]),'value':{'kind':'context','key':'discarded_action_count'}}}]}],optional)
    m=re.fullmatch(r'[Bb]anish chosen (.+?) to draw (\d+) cards\. If that character had a card under them, draw (\d+) cards instead\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'linked_banish_draw','selector':target,'amount':int(m[2]),'under_amount':int(m[3])}],optional)
    m=re.fullmatch(r'⟳ chosen (.+?) to draw cards equal to that character\x27s ([¤⛉◊])\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'exert','selector':target},{'op':'linked_draw','ref':'last_target','stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[m[2]],'requires_previous':True}],optional)
    m=re.fullmatch(r'[Rr]emove up to (\d+) damage from chosen (.+?)\. If a character named (.+?) is chosen, remove up to (\d+) damage instead\.',body)
    if m and (target:=selector(m[2])):
        from rules_catalog import CARD_NAMES
        if m[3] in CARD_NAMES:
            return effect('action',[{'op':'heal','selector':target,'amount':int(m[1]),'name_amount':{'names':[m[3]],'amount':int(m[4])}}],optional)
    m=re.fullmatch(r'(.+?\.) If there\x27s a card under that character, they (gain .+?) (this turn|until the start of your next turn)\.',body)
    if m:
        from rules_catalog import continuous_changes
        first=compile_effect({'type':'action','effect':m[1]})
        changes=continuous_changes(m[2])
        if first and len(first['operations'])==1 and first['operations'][0].get('selector') and changes:
            return effect('action',first['operations']+[{'op':'linked_apply_if','under':True,'duration':'this_turn' if m[3]=='this turn' else 'next_start',**changes}],optional)
    # One Last Hope: "If a Hero character is chosen, they may also challenge ready characters this
    # turn."; its newest printing (1.1.5) says "they can also challenge": a permission the chosen
    # Hero has this turn either way, not a choice made as the effect resolves.
    m=re.fullmatch(r'(.+?\.) If a (.+?) character is chosen, they (?:may|can) also challenge ready characters this turn\.',body)
    if m:
        from rules_catalog import CLASSIFICATIONS
        first=compile_effect({'type':'action','effect':m[1]})
        if first and len(first['operations'])==1 and first['operations'][0].get('selector') and m[2] in CLASSIFICATIONS:
            return effect('action',first['operations']+[{'op':'linked_apply_if','filter':{'classification':m[2]},'duration':'this_turn','permissions':{'challenge_ready':True}}],optional)
    m=re.fullmatch(r'[Ff]or each 1 damage removed this way, you pay (\d+) ⬡ less for the next (character|item|action) you play this turn\.',body)
    if m:
        return effect('action',[{'op':'payment_modifier','filter':{'type':m[2].capitalize()},'amount':{'kind':'multiply','factor':int(m[1]),'value':{'kind':'context','key':'removed_damage'}}}],optional)
    m=re.fullmatch(r'[Dd]raw (a|\d+) cards? for each 1 lore lost this way\.',body)
    if m:
        return effect('action',[{'op':'draw','amount':{'kind':'multiply','factor':1 if m[1]=='a' else int(m[1]),'value':{'kind':'context','key':'lore_lost'}}}],optional)
    m=re.fullmatch(r'(.+\.) ((?:Whenever|The next time) .+)',body)
    if m:
        first=compile_effect({'type':'action','effect':m[1]})
        following=compile_effect({'type':'action','effect':m[2]})
        if first and following and len(following['operations'])==1 and following['operations'][0]['op']=='spawn_trigger':
            from rules_catalog import _scoped_operations
            return effect('action',_scoped_operations(first)+following['operations'],optional)
    m=re.fullmatch(r'(.+\.) They can\x27t ready at the start of their next turn\.',body)
    if m:
        first=compile_effect({'type':'action','effect':m[1]})
        if first and not first['optional'] and not first.get('condition'):
            final=first['operations'][-1]
            while final.get('op')=='effect_block':
                final=final['operations'][-1]
            if final.get('op')=='exert' and final.get('selector'):
                return effect('action',first['operations']+[{'op':'apply','ref':'last_target','duration':'target_next_ready','restrictions':{'ready':True}}],optional)
    m=re.fullmatch(r'[Ss]huffle chosen (.+?) into (?:their|its) player\x27s deck\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'linked_shuffle_target','selector':target}],optional)
    m=re.fullmatch(r'(.+\.) If you do, (.+)',body)
    if m:
        first=compile_effect({'type':'action','effect':m[1]})
        following=compile_effect({'type':'action','effect':m[2]})
        def final_operation(ops):
            last=ops[-1]
            while last.get('op') in {'effect_block','optional'}:
                last=last['operations'][-1]
            return last['op']
        if first and following and not first.get('condition') and not first.get('alternative') and final_operation(first['operations']) in {'banish','return_hand','linked_shuffle','linked_shuffle_target','exert','ready'}:
            tail=following['operations']
            if following['optional']:
                tail=[{'op':'optional','operations':tail}]
            if following.get('condition'):
                tail=[{'op':'if','predicate':following['condition'],'then':tail}]
            head=[{'op':'optional','operations':first['operations']}] if first['optional'] else first['operations']
            return effect('action',head+[{'op':'effect_block','operations':tail,'requires_previous':True}],optional)
    m=re.fullmatch(r'[Dd]iscard (a|\d+) cards? at random\.',body)
    if m:
        return effect('action',[{'op':'linked_random_discard','amount':1 if m[1]=='a' else int(m[1])}],optional)
    m=re.fullmatch(r'[Gg]ain lore equal to (?:her|his|their|this character\x27s) ([¤⛉◊]), to a maximum of (\d+) lore\.',body)
    if m:
        stat={'¤':'strength','⛉':'willpower','◊':'lore'}[m[1]]
        return effect('action',[{'op':'lore','amount':{'kind':'min','values':[int(m[2]),{'kind':'source_stat','stat':stat}]}}],optional)
    m=re.fullmatch(r'[Gg]ain lore equal to (.+?)\x27s ([¤⛉◊])\.',body)
    if m and (target:=selector(m[1].replace('chosen ',''))):
        stat={'¤':'strength','⛉':'willpower','◊':'lore'}[m[2]]
        return effect('action',[{'op':'lore','selector':target,'amount':{'kind':'context','key':'target_'+stat}}],optional)
    m=re.fullmatch(r'[Ee]ach opponent loses lore equal to the damage on chosen (.+?), to a maximum of (\d+) lore each\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'opponent_loses_lore','selector':target,'amount':{'kind':'min','values':[int(m[2]),{'kind':'context','key':'target_damage'}]}}],optional)
    m=re.fullmatch(r'[Cc]hosen (.+?) gets \+([¤⛉◊]) equal to their ([¤⛉◊]) this turn\.',body)
    if m and (target:=selector(m[1])):
        stat={'¤':'strength','⛉':'willpower','◊':'lore'}
        return effect('action',[{'op':'apply','selector':target,'duration':'this_turn','changes':{stat[m[2]]:{'kind':'context','key':'target_'+stat[m[3]]}}}],optional)
    m=re.fullmatch(r'[Aa]dd (?:his|her|their) ([¤⛉◊]) to (.+?)\x27s ([¤⛉◊]) this turn\.',body)
    if m and (target:=selector(m[2].replace('chosen ',''))):
        stat={'¤':'strength','⛉':'willpower','◊':'lore'}
        return effect('action',[{'op':'apply','selector':target,'duration':'this_turn','changes':{stat[m[3]]:{'kind':'source_stat','stat':stat[m[1]]}}}],optional)
    m=re.fullmatch(r'[Bb]anish (this item|this character|him|her) to draw (a|\d+) cards?\.',body)
    if m:
        return effect('action',[{'op':'banish','selector':selector(m[1])},{'op':'draw','amount':1 if m[2]=='a' else int(m[2]),'requires_previous':True}],optional)
    m=re.fullmatch(r'[Ss]huffle (this card|this character) into your deck to draw (\d+) cards\.',body)
    if m:
        return effect('action',[{'op':'linked_shuffle','selector':selector('this character')},{'op':'draw','amount':int(m[2]),'requires_previous':True}],optional)
    m=re.fullmatch(r'[Dd]raw cards equal to the ([¤⛉◊]) of chosen (.+?)(?:\. If you do, choose and discard (\d+) cards and banish that character)?\.',body)
    if m and (target:=selector(m[2])):
        operations=[{'op':'linked_draw','selector':target,'stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[m[1]]}]
        if m[3]:
            operations+=[{'op':'effect_block','operations':[{'op':'discard','amount':int(m[3])},{'op':'banish','ref':'last_target'}],'requires_previous':True}]
        return effect('action',operations,optional)
    m=re.fullmatch(r'(?:[Ii]ts|[Tt]heir|[Tt]hat) player (draws (a|\d+) cards?|puts the top card of their deck into their inkwell facedown( and exerted)?)\.',body)
    if m:
        return effect('action',[{'op':'linked_player','task':'draw' if m[2] else 'ramp','exerted':bool(m[3]),'amount':1 if not m[2] or m[2]=='a' else int(m[2])}],optional)
    if body in {'banish the challenging character.','Banish the challenging character.','banish that character.','Banish that character.'}:
        return effect('action',[{'op':'linked_event_card','task':'banish'}],optional)
    m=re.fullmatch(r'(.+?\.) If you do, ((?:its|their|that) player .+)',body)
    if m:
        first=compile_effect({'type':'action','effect':m[1]})
        next_effect=compile_linked({'type':'action','effect':m[2]})
        if first and next_effect and len(first['operations'])==1 and first['operations'][0]['op'] in {'banish','return_hand'}:
            return effect('action',first['operations']+[{'op':'effect_block','operations':next_effect['operations'],'requires_previous':True}],optional)
    return None


class LinkedMixin:
    def execute_linked(self,s,op,owner,source,context,target,remaining=None):
        kind=op['op']
        if kind=='linked_family_resume':
            q=op['selection'];q['context']=context
            s.selection=q
            return True
        elif kind=='linked_singers_ready':
            singers=context.get('event',{}).get('song_singers',[])
            if len(singers)>=op['minimum']:
                for uid in singers:
                    seat,b=self.find(s,uid)
                    if b:
                        self._ready(s,seat,b)
                        b.no_quest=True
        elif kind in {'linked_heal_spread','linked_family'}:
            self._suspend(s,kind,owner,source,remaining or [],context,operation=op,chosen=[],allocations={},budget=op['maximum'])
            if kind=='linked_family':
                pool=self.targets(s,{'type':'Character','side':'own'},1-owner,source,required=False)
                s.selection.update(player=1-owner,pool=pool,maximum=min(op['maximum'],len(pool)),stage='choose',mapping={})
                if not pool:
                    s.selection=None
                    return False
            return True
        elif kind=='linked_same_name_banish':
            from cost_patterns import printed_names
            names=printed_names(self.cards[target.card])
            entries=[(seat,b) for seat,p in enumerate(s.players) for b in p.board
                     if self.cards[b.card]['type'] in op['types'] and names & printed_names(self.cards[b.card])
                     and not (op.get('exclude_target') and b.uid==target.uid)]
            self.remove_batch(s,entries,'discard')
        elif kind=='linked_random_discard':
            discarded=[]
            for player in ([s.active,1-s.active] if op.get('side')=='both' else [owner]):
                s.shuffle_counter+=1
                rng=random.Random(f'{s.random_seed}:discard:{s.shuffle_counter}:{player}')
                indices=rng.sample(range(len(s.players[player].hand)),min(op['amount'],len(s.players[player].hand)))
                discarded.extend(self.discard_hand_cards(s,player,indices))
            context['discarded_cards']=discarded
            context['discarded_action_count']=sum(self.cards[cid]['type']=='Action' for cid in discarded)
        elif kind=='linked_apply_if':
            _,recipient=self.find(s,context.get('target'))
            if recipient and len(s.players)-1>=op.get('minimum_opponents',0) and (not op.get('under') or recipient.under) and (not op.get('filter') or self._pr_definition_matches(recipient.card,op['filter'],recipient,s)):
                self.add_timed(s,owner,recipient,op)
        elif kind=='linked_banish_draw':
            amount=op['under_amount'] if target.under else op['amount']
            seat,_=self.find(s,target.uid)
            self._remove(s,seat,target,'discard')
            context['success']=any(cid.instance==target.card.instance for cid in s.players[seat].discard)
            if context['success']:
                self._draw(s.players[owner],amount,s,owner)
        elif kind=='linked_draw':
            # "[A]. If you do, [B]" (Scar - Finally King, STICK WITH ME: "you may draw cards equal to
            # the ¤ of chosen Ally character of yours. If you do, choose and discard 2 cards and
            # banish that character"): [B] follows only a draw that was completely performed (rule
            # 6.1.5.1: "If [A] can't be completely performed, the effect can't continue in
            # sequence"). To draw is to put the top card of the deck into the hand (1.12.1), so a
            # deck with fewer cards than the stat draws fewer. `success` is "drew the full amount",
            # as in `choice_draw`; drawing no card (a stat of 0) didn't happen at all (6.1.1).
            amount=max(0,self.stat(target,op['stat'],s))
            player=s.players[owner];before=player.drawn
            self._draw(player,amount,s,owner)
            context['success']=amount>0 and player.drawn-before==amount
        elif kind in {'linked_shuffle','linked_shuffle_target'}:
            if kind=='linked_shuffle' and self.own_card(s,source,context.get('event')) is None:
                context['success']=False
                return
            seat,_=self.find(s,target.uid)
            self._remove(s,seat,target,'deck')
            self._shuffle(s,seat)
        elif kind=='linked_event_card':
            event=context.get('event',{})
            if event.get('event')=='banished_in_challenge':
                # "When this character is challenged and banished, you may banish the challenging
                # character" (Kuzco - Temperamental Emperor's NO TOUCHY!; Goofy - Emerald Champion's
                # EVEN THE SCORE): the challenging character is the one its player declared (4.6.1),
                # whatever banished the challenged one (4.6.9 Example B: Cheshire Cat - Not All
                # There), while it is still in the challenge (4.6.9). It isn't the banisher
                # (`by_uid`): that one is None for a banish no character is credited with. The
                # challenge lasts until the bag is empty (`_advance_phases`), so it is still named.
                # Rust lab_exec.rs `challenge_other`.
                uid=s.challenge.get('attacker') if s.challenge else None
            else:
                uid=event.get('by_uid') or event.get('other_uid')
            seat,b=self.find(s,uid)
            context['success']=b is not None
            if b:
                self._remove(s,seat,b,'discard')
        elif kind=='linked_player':
            player=context.get('target_owner')
            if player is None:
                context['success']=False
                return
            if op['task']=='draw':
                self._draw(s.players[player],op['amount'],s,player)
            elif s.players[player].deck:
                cid=s.players[player].deck.pop(0)
                self._put_inkwell(s,player,[cid],exerted=op.get('exerted',True),origin_zone='deck')
            else:
                context['success']=False

    def linked_choices(self,s):
        q=s.selection
        if q['kind']=='linked_heal_spread':
            actions=[{'kind':'vm_linked_finish'}]
            for b in s.players[q['owner']].board:
                if self.cards[b.card]['type']=='Character' and b.uid not in q['allocations']:
                    actions.extend({'kind':'vm_linked_heal','target':b.uid,'amount':amount}
                                   for amount in range(min(q['budget'],b.damage)+1))
            return actions
        if q['stage']=='choose':
            return [{'kind':'vm_linked_family','target':uid} for uid in q['pool'] if uid not in q['chosen']]
        return [{'kind':'vm_linked_destination','target':uid} for uid in q['chosen'] if uid not in q['mapping']]

    def resume_linked(self,s,action,q):
        owner,source,context=q['owner'],q['source'],q['context']
        if q['kind']=='linked_heal_spread':
            if action['kind']=='vm_linked_heal':
                self.record_chosen(s,owner,action['target'],source,context)
                q['allocations'][action['target']]=action['amount']
                q['budget']-=action['amount']
                s.selection=q
                return
            rows=[]
            for uid,amount in q['allocations'].items():
                _,b=self.find(s,uid)
                if b:
                    actual=min(amount,b.damage)
                    b.damage-=actual
                    rows.append((b,actual))
            for b,amount in rows:
                if amount:
                    self._emit(s,'healed',owner,b,amount=amount,by_owner=owner)
            removed=sum(amount for _,amount in rows)
            context['removed_damage']=removed
            s.players[owner].lore+=removed*q['operation']['lore_per_damage']
        else:
            if q['stage']=='choose':
                self.record_chosen(s,q['player'],action['target'],source,context)
                q['chosen'].append(action['target'])
                if len(q['chosen'])==q['maximum']:
                    q['stage']='destinations'
                s.selection=q
                return
            destination=('return_hand','bottom_deck','top_deck')[len(q['mapping'])]
            q['mapping'][action['target']]=destination
            continuation=q['remaining']
            if len(q['mapping'])<len(q['chosen']):
                continuation=[{'op':'linked_family_resume','selection':q}]
            self._run_program(s,[{'op':destination,'ref_uid':action['target']}]+continuation,owner,source,context)
            return
        self._run_program(s,q['remaining'],owner,source,context)
