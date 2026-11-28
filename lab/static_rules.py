"""Exact static rule modifiers from official card text.

Card text is compiled to typed rule nodes. Hooks inspect current game state and
never execute source strings. Rules 6.1.1, 6.4, 6.6.4, 6.7.3, 8.11.3 govern the
restrictions, printed-value floor, target requirements, and singing adjustment.
"""
import re

import lab
import expressions


RULE_MODIFIER_KINDS={'printed_floor','cannot_gain','lose_and_cannot_gain','singing_bonus','restriction',
                     'challenge_cost_limit','one_challenger','play_unless','play_forbidden','hand_inkable'}
RULE_MODIFIER_KINDS |= {'challenge_ready_filter','shift_alias','shift_any','deck_ink_exception'}
RULE_MODIFIER_KINDS |= {'public_deck_top','optional_move_discount'}


def compile_static_rule(a):
    import rules_catalog as rc
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    def rule(kind,scope='self',**fields):
        return {'static':'rule_modifier','rule':kind,'scope':scope,**fields}
    # The pinned upstream labels Raksha's optional cost modifier activated; the
    # official text has no activation cost or generated effect (6.3.1/6.4.1).
    match=re.fullmatch(r'Once during your turn, you may pay (\d+) ⬡ less to move this character to a location\.',text)
    if match and a.get('type') in {'static','activated'} and not a.get('costs'):
        return rule('optional_move_discount',amount=int(match[1]),limit=1)
    if a.get('type')!='static':
        return None
    if text=='Each opponent plays with the top card of their deck faceup.':
        return rule('public_deck_top','opposing')
    match=re.fullmatch(r'Opposing characters with Singer enter play with (\d+) damage\.',text)
    if match:
        return {'static':'entry','scope':'opposing','filter':{'type':'Character','keyword':'Singer'},'optional':False,'exerted':False,'damage':int(match[1])}
    match=re.fullmatch(r'This character may enter play exerted to (.+)\.',text)
    if match:
        child=rc.compile_effect({'type':'action','effect':match[1][:1].upper()+match[1][1:]+'.'})
        if child and not any(child.get(key) for key in ('optional','condition','alternative','cost','limit')):
            return {'static':'entry','optional':True,'exerted':True,'damage':0,'entry_reward':True,'effects':[child],
                    'ruling':{'source':'https://disneylorcana.com/en/news/2026/07/disney-lorcana-tcg-set-release-notes-attack-of-the-vine/',
                              'section':'Merida – Wisp Conjurer','rules':['6.7.8','6.7.9'],
                              'interpretation':'Choose exerted entry as card is put into play. Generated reward waits for an instructing action or ability to finish when applicable.'}}
    match=re.fullmatch(r'This character can challenge ready (.+?) characters\.',text)
    if match and match[1] in rc.CLASSIFICATIONS:
        return rule('challenge_ready_filter',target_filter={'type':'Character','classification':match[1]})
    match=re.fullmatch(r'This character also counts as being named (.+?) for Shift\.',text)
    if match and match[1] in rc.CARD_NAMES:
        return rule('shift_alias',names=[match[1]])
    if text=='You can shift any character on top of this character.':
        return rule('shift_any')
    match=re.fullmatch(r'You can have other (.+?) characters in your deck regardless of ink type\.',text)
    if match and match[1] in rc.CLASSIFICATIONS:
        return rule('deck_ink_exception',filter={'type':'Character','classification':match[1]},other=True)
    match=re.fullmatch(r'Your (other )?([A-Za-z]+) characters with (\d+) ([¤⛉◊]) or more (gets? .+|gains? .+)\.',text)
    if match and match[2] in rc.COLORS and (changes:=rc.continuous_changes(match[5])):
        return {'static':'continuous','scope':'friendly','type':'Character','other':bool(match[1]),
                'filter':{'color':match[2],'minimum_stat':{'stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[match[4]],'value':int(match[3])}},**changes}
    match=re.fullmatch(r'Your (other )?exerted (.+?) characters (gets? .+|gains? .+)\.',text)
    if match and match[2] in rc.CLASSIFICATIONS and (changes:=rc.continuous_changes(match[3])):
        return {'static':'continuous','scope':'friendly','type':'Character','other':bool(match[1]),
                'state':'exerted','classification':match[2],**changes}
    match=re.fullmatch(r'Your (other )?characters at locations (gets? .+|gains? .+)\.',text)
    if match and (changes:=rc.continuous_changes(match[2])):
        return {'static':'continuous','scope':'friendly','type':'Character','other':bool(match[1]),'filter':{'at_location':True},**changes}
    match=re.fullmatch(r'If (.+?), this character gains Rush this turn\.',text)
    if match and (predicate:=rc.condition(match[1])):
        return {'static':'continuous','scope':'self','changes':{},'keywords':{'Rush':1},'condition':predicate}
    if text=="Your characters' ¤ can't be reduced below their printed value.":
        return rule('printed_floor','friendly',filter={'type':'Character'},stat='strength')
    m=re.fullmatch(r'This character can\x27t gain (Rush|Evasive)\.',text)
    if m:
        return rule('cannot_gain',keyword=m[1])
    if text=="All characters lose Rush and can't gain Rush.":
        return rule('lose_and_cannot_gain','any',filter={'type':'Character'},keyword='Rush')
    m=re.fullmatch(r'Characters count as having \+(\d+) cost to sing songs while here\.',text)
    if m:
        return rule('singing_bonus','here',filter={'type':'Character'},amount=int(m[1]))
    if text=="Opposing items can't ready at the start of their players' turns.":
        return rule('restriction','opposing',filter={'type':'Item'},key='ready_start')
    m=re.fullmatch(r'Your characters not named (.+?) can\x27t ready at the start of your turn\.',text)
    if m and m[1] in rc.CARD_NAMES:
        return rule('restriction','friendly',filter={'type':'Character'},except_names=[m[1]],key='ready_start')
    if text=="King and Queen characters can't quest.":
        return rule('restriction','any',filter={'type':'Character','any_of':[{'classification':'King'},{'classification':'Queen'}]},key='quest')
    if text=="Characters can't be challenged while here.":
        return rule('restriction','here',filter={'type':'Character'},key='be_challenged')
    m=re.fullmatch(r'Your (.+?) characters can\x27t be challenged\.',text)
    if m and m[1] in rc.CLASSIFICATIONS:
        return rule('restriction','friendly',filter={'type':'Character','classification':m[1]},key='be_challenged')
    m=re.fullmatch(r'Your locations can\x27t be challenged by characters with cost (\d+) or less\.',text)
    if m:
        return rule('challenge_cost_limit','friendly',filter={'type':'Location'},maximum_cost=int(m[1]))
    if text=='Each turn, only one character can challenge.':
        return rule('one_challenger','any')
    m=re.fullmatch(r'You can\x27t play this (character|action) unless (.+)\.',text)
    if m and (predicate:=rc.condition(m[2])):
        return rule('play_unless',condition=predicate)
    m=re.fullmatch(r'Opponents can\x27t play actions with cost (\d+) or more\.',text)
    if m:
        return rule('play_forbidden','opposing',filter={'type':'Action'},minimum_cost=int(m[1]))
    if text=='All cards in your hand count as having ◉.':
        return rule('hand_inkable','friendly')
    # Mandatory targeting is intentionally not admitted yet: up-to-N choices need
    # a requirement on the complete selection, not a permanently pruned pool.
    return None


class RuleModifierMixin:
    def _rule_rows(self,s):
        for owner,player in enumerate(s.players):
          for source in player.board:
            for row in self.cards[source.card].get('statics',[]):
                if row.get('static')!='rule_modifier':
                    continue
                if row.get('rule') not in RULE_MODIFIER_KINDS:
                    raise ValueError('Unknown static rule modifier: '+str(row.get('rule')))
                if row.get('condition') and not self.condition_holds(s,row['condition'],owner,source.uid):
                    continue
                yield owner,source,row

    def _rule_applies(self,s,owner,source,row,b):
        target_owner,_=self.find(s,b.uid)
        scope=row.get('scope','self')
        if scope=='self' and b.uid!=source.uid:
            return False
        if scope=='friendly' and target_owner!=owner or scope=='opposing' and target_owner==owner:
            return False
        if scope=='here' and b.location!=source.uid:
            return False
        if row.get('except_names') and set(row['except_names']) & set(self.cards[b.card].get('names',[])):
            return False
        return self._pr_definition_matches(b.card,row.get('filter',{}),b,s)

    def rule_restricted(self,s,b,key):
        if any(row.get('global_restriction')==key for row in s.timed):
            return True
        for owner,source,row in self._rule_rows(s):
            if not self._rule_applies(s,owner,source,row,b):
                continue
            kind=row['rule']
            if kind=='restriction' and (row['key']==key or row['key']=='ready_start' and key=='ready' and s.starting_stage=='ready'):
                return True
            if kind in {'cannot_gain','lose_and_cannot_gain'} and key=='gain_'+row['keyword']:
                return True
        return False

    def rule_permitted(self,s,b,key):
        return False

    def rule_stat(self,s,b,name,value):
        for owner,source,row in self._rule_rows(s):
            if row['rule']=='printed_floor' and row['stat']==name and self._rule_applies(s,owner,source,row,b):
                value=max(value,self.cards[b.card].get(name,0))
        return value

    def rule_keywords(self,s,b,result):
        result=dict(result)
        for owner,source,row in self._rule_rows(s):
            if not self._rule_applies(s,owner,source,row,b):
                continue
            if row['rule']=='lose_and_cannot_gain':
                result.pop(row['keyword'],None)
            elif row['rule']=='cannot_gain':
                # Existing applied abilities survive a newly active 'can't gain'
                # rule, but continuously granted abilities cannot be gained.
                # Grant sites must consult rule_restricted('gain_'+keyword).
                key=row['keyword']; retained=self.cards[b.card]['keywords'].get(key,0)
                retained=max(retained,b.granted.get(key,0))
                for applied in self.timed_for(s,b):
                    retained=max(retained,applied.get('keywords',{}).get(key,0))
                if retained:
                    result[key]=retained
                else:
                    result.pop(key,None)
        return result

    def rule_singing_value(self,s,b,base):
        # Singer N and +N singing bonuses combine (8.11.3); printed cost is
        # unchanged, as is the numeric Singer keyword itself.
        return base+sum(row['amount'] for owner,source,row in self._rule_rows(s)
                        if row['rule']=='singing_bonus' and self._rule_applies(s,owner,source,row,b))+sum(row.get('singing_bonus',0) for row in self.timed_for(s,b))

    def rule_challenge_ready(self,s,attacker,defender):
        return any(row['rule']=='challenge_ready_filter' and self._rule_applies(s,owner,source,row,attacker)
                   and self._pr_definition_matches(defender.card,row['target_filter'],defender,s)
                   for owner,source,row in self._rule_rows(s))

    def shift_base_matches(self,s,base,predicate):
        if self._pr_definition_matches(base.card,predicate,base,s):
            return True
        for owner,source,row in self._rule_rows(s):
            if row['rule'] not in {'shift_alias','shift_any'} or not self._rule_applies(s,owner,source,row,base):
                continue
            if row['rule']=='shift_any':
                return True
            if set(row['names']) & set(predicate.get('names',[])) and self._pr_definition_matches(base.card,{k:v for k,v in predicate.items() if k!='names'},base,s):
                return True
        return False

    def deck_ink_colors(self,deck):
        exceptions=[(cid,row) for cid in set(deck) for row in self.cards[cid].get('statics',[])
                    if row.get('static')=='rule_modifier' and row.get('rule')=='deck_ink_exception']
        return {color for cid in deck if not any((not row.get('other') or cid!=source) and self.card_matches(cid,row['filter'])
                                                 for source,row in exceptions) for color in self.cards[cid]['colors']}

    def public_deck_top(self,s,player):
        return any(row['rule']=='public_deck_top' and owner!=player for owner,_,row in self._rule_rows(s))

    def optional_move_discounts(self,s,owner,b):
        if not self.during_turn(s,owner):
            return []
        result=[]
        for index,row in enumerate(self.cards[b.card].get('statics',[])):
            if row.get('static')!='rule_modifier' or row.get('rule')!='optional_move_discount':
                continue
            if row.get('condition') and not self.condition_holds(s,row['condition'],owner,b.uid):
                continue
            key=f'move:{b.uid}:{b.card.instance}:{index}'
            if s.resolved_counts.get(key,0)<row['limit']:
                result.append({'index':index,'key':key,'amount':row['amount']})
        return result

    def move_payment_options(self,s,owner,b,location):
        # Each way to pay for the move: its total cost (4.7.3.3), and that total less each group of the
        # character's open optional discounts (Raksha - Fearless Mother's ON PATROL). A discount is a
        # payment modifier and affects only the amount paid (1.5.4), so a group is offered only when each
        # of its discounts lowers that amount. One that takes nothing off (a move that already costs 0)
        # would resolve with no effect: the ability isn't fully resolved (6.1.1) and its once isn't used
        # up (6.1.13.2; engine-rs docs/RULES-DECISIONS.md section 16). Offering it would only spend it.
        from itertools import combinations
        base=self.move_cost(s,owner,b,location)
        rows=self.optional_move_discounts(s,owner,b)
        result=[(base,{})]
        for count in range(1,len(rows)+1):
            for group in combinations(rows,count):
                total=sum(row['amount'] for row in group)
                paid=max(0,base-total)
                if all(max(0,base-total+row['amount'])>paid for row in group):
                    result.append((paid,{'move_discounts':[row['index'] for row in group]}))
        return result

    def consume_move_discounts(self,s,owner,b,location,action):
        selected=set(action.get('move_discounts',[]))
        discount=0
        for row in self.optional_move_discounts(s,owner,b):
            if row['index'] in selected:
                discount+=row['amount']
                s.resolved_counts[row['key']]=s.resolved_counts.get(row['key'],0)+1
        return max(0,self.move_cost(s,owner,b,location)-discount)

    def rule_target_filter(self,s,targets,controller):
        return targets

    def rule_can_play(self,s,owner,cid):
        if not self.play_rule_can_play(s,owner,cid):
            return False
        card=self.cards[cid]
        if any(row.get('play_forbidden') and row['owner']!=owner and self.card_matches(cid,row['filter']) for row in s.timed):
            return False
        for row in card.get('statics',[]):
            if row.get('static')=='rule_modifier' and row['rule']=='play_unless':
                if not self.condition_holds(s,row['condition'],owner,None):
                    return False
        for source_owner,source,row in self._rule_rows(s):
            if row['rule']!='play_forbidden' or source_owner==owner:
                continue
            if self.card_matches(cid,row.get('filter',{})) and card['cost']>=row.get('minimum_cost',0):
                return False
        return True

    def challenged_this_turn(self,s,uid,prior):
        # Prince Charming - Protector of the Realm's "Each turn, only one character can challenge." (A52): the character
        # that challenged this turn is its stack (uid; a card that left play and came back is another character, 7.1.6).
        # A card shifted onto it keeps the stack (decision 21, 8.10.5); whether the stack is still the character that
        # challenged follows B29's interim reading (expressions.SHIFTED_ONTO_SOURCE_IS_STACK; engine-rs `stack_read`):
        # with reading (b) only the top card that challenged is.
        uid=self.resolve_uid(s,uid)
        rows=[inst for u,inst in prior if u==uid]
        if not rows:
            return False
        if expressions.SHIFTED_ONTO_SOURCE_IS_STACK:
            return True
        _,b=self.find(s,uid)
        return getattr(b.card,'instance',None) in rows if b else False

    def rule_action_filter(self,s,actions):
        result=[]
        prior={(self.resolve_uid(s,r['uid']),r.get('card_instance')) for r in s.history if r['event']=='challenges'}
        challenge_limit=any(row['rule']=='one_challenger' for _,_,row in self._rule_rows(s))
        for action in actions:
            kind=action['kind']
            if kind in {'play','shift','shift_variant','sing','begin_singing'}:
                if not self.rule_can_play(s,s.active,s.players[s.active].hand[action['index']]):
                    continue
            elif kind=='vm_play_free':
                q=s.selection; owner=q['owner']
                cid=getattr(s.players[owner],q['zone'])[action['index']]
                if not self.rule_can_play(s,owner,cid):
                    continue
            elif kind=='challenge':
                if challenge_limit and prior and not self.challenged_this_turn(s,action['source'],prior):
                    continue
                owner,attacker=self.find(s,action['source'])
                defender_owner,defender=self.find(s,action['target'])
                if any(row.get('restrictions',{}).get('challenge_owner') and defender_owner==row['owner'] for row in self.timed_for(s,attacker)):
                    continue
                if any(row['rule']=='challenge_cost_limit' and self._rule_applies(s,source_owner,source,row,defender)
                       and self.cards[attacker.card]['cost']<=row['maximum_cost'] for source_owner,source,row in self._rule_rows(s)):
                    continue
            result.append(action)
        normal=(s.phase=='main' and not s.selection and not s.pending and not s.bag and not s.singing and not s.challenge and s.winner is None)
        if normal:
            inkable=any(row['rule']=='hand_inkable' and owner==s.active for owner,_,row in self._rule_rows(s))
            if inkable and self.can_ink(s,s.active):
                for index in range(len(s.players[s.active].hand)):
                    action={'kind':'ink','index':index}
                    if action not in result:
                        result.append(action)
            # A filtered challenge cannot make Reckless create a deadlock. The
            # obligation applies only while a legal challenge remains possible.
            if not any(a['kind']=='end' for a in result):
                forced_challenge=any(a['kind']=='challenge' and 'Reckless' in self.keywords(s,self.find(s,a['source'])[1]) for a in result)
                forced_quest=any(a['kind']=='quest' and 'Adventurous' in self.keywords(s,self.find(s,a['source'])[1]) for a in result)
                if not forced_challenge and not forced_quest:
                    result.append({'kind':'end'})
        return result
