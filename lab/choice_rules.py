"""Player-controlled alternatives and sequential costs (6.1.4/6.1.5/6.7.3).

The ability controller, the choosing player, and the paying player are distinct.
Choices stay inside the current resolution; paying never opens a turn-action gap.
"""
import re


CHOICE_OPERATORS={'choice_unless_pay','choice_pay_for_player','choice_refusal_draw',
                  'choice_discard_or_banish','choice_opponent_discard','choice_lore',
                  'choice_optional_player','choice_ramp','choice_draw','choice_mode'}
CHOICE_STATIC_RULES={'action_tax'}


def _simple_player_operations(child):
    if child is None or child.get('optional') or child.get('condition') or child.get('alternative'):
        return None
    if any(op['op'] not in {'draw','lore','discard'} or type(op.get('amount')) is not int for op in child['operations']):
        return None
    return child['operations']


def compile_choice(a):
    import lab
    from rules_catalog import compile_effect,condition,effect,selector
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a['type']=='static' and text=="This character can't quest or challenge unless you pay 1 ⬡.":
        return {'static':'action_tax','actions':['quest','challenge'],'amount':1}
    if a['type']=='triggered':
        m=re.fullmatch(r'Whenever an opposing character quests, (.+)',text)
        if m and (child:=compile_choice({'type':'action','effect':m[1]})):
            child.update(trigger='event',listen={'events':['quested'],'side':'opponent','filter':{'type':'Character'}})
            return child
        return None
    if a['type']!='action':
        return None
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    body=re.sub(r'^[Tt]hen, ','',body)
    if body=='Chosen opponent chooses YES! or NO!: • YES! You gain 3 lore. • NO! They choose a character of theirs and put that card on the bottom of their deck.':
        return effect('action',[{'op':'choice_mode','branches':[[{'op':'lore','amount':3}],
            [{'op':'player_choose','side':'opponent','selector':selector('character of yours'),'operations':[{'op':'bottom_deck'}]}]]}],optional)
    if body=='Chosen opponent chooses one: • They reveal their hand and discard a card of your choice. They get 2 ink drops. • You draw a card and get 2 ink drops.':
        return effect('action',[{'op':'choice_mode','branches':[[{'op':'reveal_hand','side':'opponent','discard':True,'filter':{}},
            {'op':'gain_drops','side':'opponent','amount':2}],[{'op':'draw','amount':1},{'op':'gain_drops','amount':2}]]}],optional)
    if body=='Each opponent chooses and banishes one of their characters.':
        return effect('action',[{'op':'player_choose','side':'opponent','selector':selector('character of yours'),'operations':[{'op':'banish'}]}],optional)
    if body=='each player draws a card.':
        # The triggered shell lowercases its body; retain the native draw_both
        # program rather than creating a second simultaneous-player mechanism.
        child=compile_effect({'type':'action','effect':'Each player draws a card.'})
        child['optional']=optional
        return child
    m=re.fullmatch(r'[Cc]hosen opponent may put the top card of their deck into their inkwell facedown( and exerted)?\.',body)
    if m:
        return effect('action',[{'op':'choice_optional_player','payer':'opponent',
                                'operations':[{'op':'ramp_top','exerted':bool(m[1])}]}],optional)
    m=re.fullmatch(r'[Dd]raw (a|\d+) cards?\. If you do, each opponent gains (\d+) lore\.',body)
    if m:
        return effect('action',[{'op':'choice_draw','amount':1 if m[1]=='a' else int(m[1])},
                                {'op':'choice_lore','side':'opponent','amount':int(m[2]),'requires_previous':True}],optional)
    m=re.fullmatch(r'[Dd]iscard your hand\. If you do, (.+)',body)
    if m:
        child=compile_effect({'type':'action','effect':m[1]})
        if child and len(child['operations'])==1 and child['operations'][0]['op']=='recover' and not any(child.get(k) for k in ['optional','condition','alternative','cost']):
            # Discarding an empty hand is explicitly permitted by the glossary.
            # The outer optional flag still requires accepting the full sequence.
            return effect('action',[{'op':'discard_own_hand'},*child['operations']],optional)
    m=re.fullmatch(r'(?:[Yy]ou gain|[Gg]ain) (\d+) lore unless (their player|an opponent|chosen opponent) pays (\d+) ⬡\.',body)
    if m:
        return effect('action',[{'op':'choice_unless_pay','payer':'linked' if m[2]=='their player' else 'opponent',
                                'amount':int(m[3]),'operations':[{'op':'lore','amount':int(m[1])}]}],optional)
    m=re.fullmatch(r'([Cc]hosen player|[Ee]ach opponent) may pay (\d+) ⬡ to (.+)',body)
    if m:
        child=compile_effect({'type':'action','effect':m[3]})
        if (operations:=_simple_player_operations(child)) is not None:
            return effect('action',[{'op':'choice_pay_for_player','payer':'chosen' if m[1].lower()=='chosen player' else 'opponent',
                                    'amount':int(m[2]),'operations':operations}],optional)
    m=re.fullmatch(r'[Cc]hoose an opposing character\. If you do, draw (\d+) cards? unless that character\x27s player puts that card on the bottom of their deck\.',body)
    if m:
        return effect('action',[{'op':'choice_refusal_draw','target_selector':selector('opposing character'),'amount':int(m[1])}],optional)
    m=re.fullmatch(r'[Cc]hoose and discard a card or banish (?:him|her|this character|this item)\.',body)
    if m:
        return effect('action',[{'op':'choice_discard_or_banish','filter':{}}],optional)
    m=re.fullmatch(r'[Ee]ach opponent may choose and discard a card\. For each opponent who doesn\x27t, get (\d+) ink drops?\.',body)
    if m:
        return effect('action',[{'op':'choice_opponent_discard','filter':{},'operations':[{'op':'gain_drops','amount':int(m[1])}]}],optional)
    m=re.fullmatch(r'[Cc]hoose and discard a card unless (.+)\.',body)
    if m and (predicate:=condition(m[1])):
        return effect('action',[{'op':'if','predicate':{'kind':'not','value':predicate},'then':[{'op':'discard','amount':1}]}],optional)
    m=re.fullmatch(r'[Cc]hoose and discard (an? .+?)\. If you do, (.+)',body)
    if m:
        words=m[1].removesuffix(' from your hand')
        # Reuse the existing sequential-payment program, including its upfront
        # damage calculation before discarding can change continuous modifiers.
        child=compile_effect({'type':'action','effect':('you may ' if optional else '')+'choose and discard '+words+' to '+m[2]})
        return child
    return None


class ChoiceMixin:
    def turn_action_tax(self,s,b,kind):
        owner,_=self.find(s,b.uid)
        return sum(rule['amount'] for rule in self.cards[b.card].get('statics',[])
                   if rule['static']=='action_tax' and kind in rule['actions']
                   and (not rule.get('condition') or self.condition_holds(s,rule['condition'],owner,b.uid)))

    def turn_action_payments(self,s,b,kind):
        owner,_=self.find(s,b.uid)
        return self.payments(s.players[owner],self.turn_action_tax(s,b,kind))

    def spend_turn_action_tax(self,s,b,kind,action):
        owner,_=self.find(s,b.uid)
        self._spend(s,owner,self.turn_action_tax(s,b,kind),action)

    def _choice_payer(self,op,owner,context):
        payer=op['payer']
        if type(payer) is int:
            return payer
        if payer=='own':
            return owner
        if payer=='opponent':
            return 1-owner
        if payer=='linked':
            return context.get('target_owner',context.get('event',{}).get('event_player'))
        return None

    def start_choice(self,s,op,remaining,owner,source,context):
        kind=op['op']
        if kind=='choice_mode':
            # "Chosen opponent chooses one": the opponent makes the "[A] or [B]" choice, and only
            # between the modes that can be chosen (6.1.5.2, `open_modes`); with none, the effect
            # resolves with no effect (1.7.7).
            modes=self.open_modes(s,op['branches'],owner,source,context)
            if not modes:
                context['success']=False
                self.limit_unresolved(context)
                return False
            self._suspend(s,'choice_mode',owner,source,remaining,context,operation=op,modes=modes)
            s.selection['player']=1-owner
            return True
        if kind=='choice_lore':
            player=op.get('player',owner if op.get('side','own')=='own' else 1-owner)
            s.players[player].lore+=op['amount']
            return False
        if kind=='choice_draw':
            player=s.players[owner];before=player.drawn
            self._draw(player,op['amount'],s,owner)
            context['success']=player.drawn-before==op['amount']
            return False
        if kind=='choice_ramp':
            player=op['player'];p=s.players[player]
            context['success']=bool(p.deck)
            if p.deck:
                self._put_inkwell(s,player,[p.deck.pop(0)],exerted=op['exerted'],origin_zone='deck')
            return False
        if kind=='choice_optional_player':
            self._suspend(s,'choice_optional',owner,source,remaining,context,operation=op)
            s.selection['player']=self._choice_payer(op,owner,context)
            return True
        if kind in {'choice_unless_pay','choice_pay_for_player'}:
            if op['payer']=='chosen':
                self._suspend(s,'choice_player',owner,source,remaining,context,operation=op)
                return True
            payer=self._choice_payer(op,owner,context)
            if payer not in (0,1):
                raise RuntimeError('A player-payment instruction has no bound player.')
            self._suspend(s,'choice_pay',owner,source,remaining,context,operation=op,payer=payer)
            s.selection['player']=payer
            return True
        if kind=='choice_refusal_draw':
            pool=self.targets(s,op['target_selector'],owner,source)
            if not pool:
                context['success']=False
                return False
            self._suspend(s,'choice_refusal_target',owner,source,remaining,context,operation=op,pool=pool)
            return True
        if kind=='choice_discard_or_banish':
            # "Or banish him": the ability's own card, its stack also after a card was shifted onto
            # it (B29's interim reading, `own_card`); none once it has left play (7.1.6).
            b=self.own_card(s,source,context.get('event'))
            eligible=any(self.card_matches(c,op['filter']) for c in s.players[owner].hand)
            if not eligible and b is None:
                context['success']=False
                return False
            self._suspend(s,'choice_discard_or_banish',owner,source,remaining,context,operation=op)
            return True
        if kind=='choice_opponent_discard':
            self._suspend(s,'choice_opponent_discard',owner,source,remaining,context,operation=op)
            s.selection['player']=1-owner
            return True
        raise RuntimeError('Unknown choice operation: '+kind)

    def choice_choices(self,s):
        q=s.selection;kind=q['kind'];op=q['operation'];player=q['player']
        if kind=='choice_mode':
            return [{'kind':'vm_choice_mode','index':index} for index in q.get('modes',range(len(op['branches'])))]
        if kind=='choice_player':
            return [{'kind':'vm_choice_player','player':i} for i in (0,1)]
        if kind=='choice_optional':
            return [{'kind':'vm_choice_optional','accept':value} for value in (False,True)]
        if kind=='choice_pay':
            return [{'kind':'vm_choice_pay','pay':False}]+[{'kind':'vm_choice_pay','pay':True,**p}
                                                        for p in self.payments(s.players[player],op['amount'])]
        if kind=='choice_refusal_target':
            return [{'kind':'vm_choice_target','target':uid} for uid in q['pool']]
        if kind=='choice_bottom':
            _,b=self.find(s,q['target'])
            available=b is not None and b.card.instance==q['card_instance']
            return [{'kind':'vm_choice_bottom','accept':False}]+([{'kind':'vm_choice_bottom','accept':True}] if available else [])
        if kind in {'choice_discard_or_banish','choice_opponent_discard'}:
            choices=[{'kind':'vm_choice_discard','index':i} for i,c in enumerate(s.players[player].hand) if self.card_matches(c,op['filter'])]
            if kind=='choice_opponent_discard':
                choices.append({'kind':'vm_choice_refuse'})
            elif self.own_card(s,q['source'],q['context'].get('event')) is not None:
                choices.append({'kind':'vm_choice_banish'})
            return choices
        raise RuntimeError('Unknown choice selection: '+kind)

    def _choice_owned_operations(self,operations,player,owner):
        side='own' if player==owner else 'opponent'
        result=[]
        for op in operations:
            if op['op']=='draw':
                result.append({'op':'player_draw','side':side,'amount':op['amount']})
            elif op['op']=='lore':
                result.append({'op':'choice_lore','player':player,'amount':op['amount']})
            elif op['op']=='discard':
                result.append({'op':'discard_player','side':side,'amount':op['amount']})
            elif op['op']=='ramp_top':
                result.append({'op':'choice_ramp','player':player,'exerted':op['exerted']})
            else:
                raise RuntimeError('Unsupported subordinate player operation.')
        return result

    def resume_choice(self,s,action,q):
        owner,source,context=q['owner'],q['source'],q['context']
        kind=q['kind'];op=q['operation'];remaining=q['remaining']
        if kind=='choice_mode':
            self._run_program(s,list(op['branches'][action['index']])+remaining,owner,source,context)
            return
        if kind=='choice_player':
            child={**op,'payer':action['player']}
            self.start_choice(s,child,remaining,owner,source,context)
            return
        if kind=='choice_optional':
            context['success']=action['accept']
            if action['accept']:
                remaining=self._choice_owned_operations(op['operations'],q['player'],owner)+remaining
        elif kind=='choice_pay':
            paid=action['pay']
            if paid:
                self._spend(s,q['payer'],op['amount'],action)
            if op['op']=='choice_unless_pay':
                context['success']=not paid
                if not paid:
                    remaining=op['operations']+remaining
            else:
                context['success']=paid
                if paid:
                    remaining=self._choice_owned_operations(op['operations'],q['payer'],owner)+remaining
        elif kind=='choice_refusal_target':
            seat,b=self.find(s,action['target'])
            self.record_chosen(s,q['player'],b.uid,source,context)
            context.update(target=b.uid,target_owner=seat,target_card=b.card)
            self._suspend(s,'choice_bottom',owner,source,remaining,context,operation=op,target=b.uid,card_instance=b.card.instance)
            s.selection['player']=seat
            return
        elif kind=='choice_bottom':
            if action['accept']:
                remaining=[{'op':'bottom_deck','ref_uid':q['target']}]+remaining
            else:
                self._draw(s.players[owner],op['amount'],s,owner)
            context['success']=True
        elif kind in {'choice_discard_or_banish','choice_opponent_discard'}:
            if action['kind']=='vm_choice_discard':
                player=q['player'];cid=s.players[player].hand.pop(action['index'])
                self._to_discard(s,player,[cid],'hand')
                self._emit(s,'discarded',player,card=cid)
                context['success']=True
            elif action['kind']=='vm_choice_banish':
                b=self.own_card(s,source,context.get('event'))
                seat,_=self.find(s,source)
                self._remove(s,seat,b,'discard')
                context['success']=True
            else:
                remaining=op['operations']+remaining
                context['success']=False
        else:
            raise RuntimeError('Unknown choice continuation: '+kind)
        self._run_program(s,remaining,owner,source,context)
