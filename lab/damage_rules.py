"""Mandatory damage replacements with explicit timing (1.9, 6.5, 8.8).

Lilo's once-per-opponent-turn protection follows the official Winterspell notes:
references/winterspell-set-notes.pdf, section 'Lilo – Bundled Up'. A would-take
event exists only after damage modifiers leave a positive amount (1.9.5).
"""
import re
from copy import deepcopy


DAMAGE_STATIC_RULES={'first_damage_prevention','challenge_damage_stat'}
DAMAGE_OPERATORS={'damage_barrier','damage_choose_group','damage_banish_group','damage_banish_stat_group','damage_payment','damage_move_each'}
DAMAGE_RULE_SOURCES={
    'first_damage_prevention':{
        'url':'https://files.disneylorcana.com/Winterspell_SetReleaseNotes_EN.pdf',
        'local':'references/winterspell-set-notes.pdf',
        'section':'Lilo – Bundled Up','rules':['1.9.3','1.9.5','6.5.3','6.5.5'],
    },
    'challenge_damage_stat':{'rules':['6.5.1','6.6.1.2','8.5.1']},
    'next_dealt_prevention':{'local':'references/rules-2026-10.txt','rules':['1.9.5','6.5.3','6.5.4','6.5.7','6.5.8'],
                             'example':'Rapunzel – Ready for Adventure, repeated Act of Kindness instances'},
    'other_referents':{'local':'references/rules-2026-10.txt','rules':['6.1.2','6.1.6','1.9.2.4','6.7.2.3'],
                      'evidence_type':'rules_derived',
                      'interpretation':'Use the complete sentence to identify the other referent; a chosen move recipient is contrasted with all donors, including its ability source.'},
}


def compile_damage_rule(a):
    import lab
    from rules_catalog import compile_effect,continuous_changes,condition,effect,selector
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a['type'] in {'static','triggered'} and re.fullmatch(r'During each opponent\x27s turn, the first time this character would take damage, (?:she|he|they) takes? no damage instead\.',text):
        return {'static':'first_damage_prevention','during':'opponent','scope':'self','limit':1}
    if a['type']=='static' and text=='During challenges, your characters deal damage with their ⛉ instead of their ¤.':
        return {'static':'challenge_damage_stat','scope':'friendly','stat':'willpower'}
    if a['type']=='static' and text=='This character takes no damage from challenges.':
        return {'static':'continuous','scope':'self','changes':{},'keywords':{},'restrictions':{'challenge_damage':True}}
    if a['type']!='action':
        return None
    if text.startswith(('Then, ','then, ')):
        return compile_effect({'type':'action','effect':text[6:]})
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    m=re.fullmatch(r'[Cc]hoose an opposing character and move (\d+) damage from each other character to them\.',body)
    if m:
        # The already chosen recipient is the immediate referent of 'other'.
        # Do not apply the ordinary source-relative selector to this donor set:
        # a damaged source character also contributes (6.1.2, 6.1.6).
        return effect('action',[{'op':'damage_move_each','target_filter':selector('opposing character'),
                                'amount':int(m[1])}],optional)
    m=re.fullmatch(r'[Pp]ay (\d+) ⬡ and banish this item to deal (\d+) damage to chosen (.+)\.',body)
    if m and (target:=selector(m[3])):
        return effect('action',[{'op':'damage_payment','ink':int(m[1]),'amount':int(m[2]),'target_filter':target}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to this character\. If you do, draw (a|\d+) cards?\.',body)
    if m:
        return effect('action',[{'op':'self_op','operation':{'op':'damage','amount':int(m[1])}},
                                {'op':'draw','amount':1 if m[2]=='a' else int(m[2]),'requires_previous':True}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to chosen (.+?)\. If (.+?), deal (\d+) damage instead\.',body)
    if m and (target:=selector(m[2])) and (predicate:=condition(m[3])):
        return effect('action',[{'op':'if','predicate':predicate,
                                'then':[{'op':'damage','selector':target,'amount':int(m[4])}],
                                'else':[{'op':'damage','selector':target,'amount':int(m[1])}]}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to chosen (.+?), gain (\d+) lore, and draw (a|\d+) cards?\.',body)
    if m and (target:=selector(m[2])):
        return effect('action',[{'op':'damage','selector':target,'amount':int(m[1])},
                                {'op':'lore','amount':int(m[3])},{'op':'draw','amount':1 if m[4]=='a' else int(m[4])}],optional)
    m=re.fullmatch(r'[Bb]anish any number of chosen (.+?) with total ¤ (\d+) or less\.',body)
    if m and (target:=selector(re.sub(r'\bcharacters\b','character',m[1]))):
        return effect('action',[{'op':'damage_banish_group','target_filter':target,'budget':int(m[2])}],optional)
    if re.fullmatch(r'[Bb]anish all characters with ¤ equal to or less than the ¤ (?:he|she|they) had in play\.',body):
        return effect('action',[{'op':'damage_banish_stat_group','stat':'strength','maximum':{'kind':'source_stat','stat':'strength'}}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to up to (\d+) (other )?chosen (.+)\.',body)
    if m:
        words=re.sub(r'\b(characters|locations|items)\b',lambda x:x[1][:-1],m[4]).replace(' and/or ',' or ')
        target=selector(('another ' if m[3] else '')+words)
        if target:
            return effect('action',[{'op':'damage_choose_group','target_filter':target,'maximum':int(m[2]),'amount':int(m[1])}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to each opposing character and location\.',body)
    if m:
        return effect('action',[{'op':'batch_damage','selector':{'type':'Character','types':['Character','Location'],'side':'opponent'},'amount':int(m[1]),'method':'deal'}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to each opposing character with Evasive and each opposing location with Evasive\.',body)
    if m:
        return effect('action',[{'op':'batch_damage','selector':{'type':'Character','types':['Character','Location'],'side':'opponent','keyword':'Evasive'},'amount':int(m[1]),'method':'deal'}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to each of your other characters\.',body)
    if m:
        return effect('action',[{'op':'batch_damage','selector':{'type':'Character','side':'own','other':True},'amount':int(m[1]),'method':'deal'}],optional)
    m=re.fullmatch(r'[Ee]ach opponent chooses one of their characters and deals (\d+) damage to them\.',body)
    if m:
        return effect('action',[{'op':'player_choose','side':'opponent','selector':{'type':'Character','side':'own'},
                                'operations':[{'op':'damage','amount':int(m[1]),'by_side':'opponent'}]}],optional)
    m=re.fullmatch(r'[Dd]eal damage equal to this character\x27s ([¤⛉◊]) to chosen (.+)\.',body)
    if m and (target:=selector(m[2])):
        return effect('action',[{'op':'damage','selector':target,'amount':{'kind':'source_stat','stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[m[1]]}}],optional)
    if re.fullmatch(r'[Uu]ntil the start of your next turn, the next time (?:they|that character) would be dealt damage[,]? (?:they take|it takes) no damage instead\.',body):
        return effect('action',[{'op':'damage_barrier','ref':'event_subject','duration':'next_start'}],optional)
    m=re.fullmatch(r'(.+?\.) This damage can\x27t be reduced by Resist\.',body)
    if m:
        child=compile_effect({'type':'action','effect':m[1]})
        if child and len(child['operations'])==1 and child['operations'][0]['op'] in {'damage','damage_all','batch_damage'}:
            child['operations'][0]['ignore_resist']=True
            child['optional']=optional
            return child
    m=re.fullmatch(r'[Pp]ut (\d+) damage counters? on (?:chosen )?(.+)\.',body)
    if m and (target:=selector(m[2])):
        return effect('action',[{'op':'damage','selector':target,'amount':int(m[1]),'method':'put'}],optional)
    m=re.fullmatch(r'[Cc]hosen (.+?) takes no damage while challenging this turn\.',body)
    if m and (target:=selector(m[1])):
        return effect('action',[{'op':'apply','selector':target,'duration':'this_turn','restrictions':{'damage_while_challenging':True}}],optional)
    m=re.fullmatch(r'(?:[Tt]his character|[Hh]e|[Ss]he|[Tt]hey) takes? no damage from challenges this turn\.',body)
    if m:
        return effect('action',[{'op':'self_op','operation':{'op':'apply','duration':'this_turn','restrictions':{'challenge_damage':True}}}],optional)
    m=re.fullmatch(r'[Cc]hosen (.+?) (gets? .+?|gains? .+?) and gains “This character takes no damage from challenges” this turn\.',body)
    if m and (target:=selector(m[1])) and (changes:=continuous_changes(m[2])):
        return effect('action',[{'op':'apply','selector':target,'duration':'this_turn','restrictions':{'challenge_damage':True},**changes}],optional)
    return None


class DamageMixin:
    def start_damage(self,s,op,remaining,owner,source,context):
        if op['op']=='damage_move_each':
            pool=self.targets(s,op['target_filter'],owner,source)
            if not pool:
                context['success']=False
                return False
            self._suspend(s,'damage_move_each',owner,source,remaining,context,operation=op,pool=pool)
            return True
        if op['op']=='damage_payment':
            origin=self.live_source(s,source,context.get('event'))
            if origin is None or self.cards[origin.card]['type']!='Item' or not self.payments(s.players[owner],op['ink']):
                context['success']=False
                return False
            pool=self.targets(s,op['target_filter'],owner,source)
            if not pool:
                context['success']=False
                return False
            self._suspend(s,'damage_payment',owner,source,remaining,context,operation=op,pool=pool)
            return True
        if op['op']=='damage_banish_group':
            pool=self.targets(s,op['target_filter'],owner,source,required=False)
            values={uid:self.stat(self.find(s,uid)[1],'strength',s) for uid in pool}
            pool=[uid for uid in pool if values[uid]<=op['budget']]
            if not pool:
                context['success']=False
                return False
            self._suspend(s,'damage_banish_group',owner,source,remaining,context,operation=op,pool=pool,
                          chosen=[],values=values,budget=op['budget'])
            return True
        if op['op']=='damage_banish_stat_group':
            maximum=self.quantity(s,op['maximum'],owner,source,{**context,**context.get('event',{})})
            rows=[(seat,b) for seat,p in enumerate(s.players) for b in p.board
                  if self.cards[b.card]['type']=='Character' and self.stat(b,op['stat'],s)<=maximum]
            self.remove_batch(s,rows,'discard')
            context['success']=bool(rows)
            return False
        if op['op']=='damage_choose_group':
            pool=self.targets(s,op['target_filter'],owner,source,required=False)
            if op.get('exclude_event_subject'):
                # Only the event's own card is left out ("other chosen characters": Wasabi - Called
                # into Battle, Mulan - Elite Archer), while it is still in its stack: a card a
                # Temporary return uncovered in that stack was never that character (5.1.1.5,
                # 5.1.1.8, 7.1.6; `event_subject_uid`, as Rust's `dg_pool` reads `event_subject`).
                # This used to leave out whatever card held the stack's uid (D23 (b)).
                victim=self.resolve_uid(s,self.event_subject_uid(s,context))
                pool=[uid for uid in pool if uid!=victim]
            maximum=max(0,min(op['maximum'],len(pool)))
            if not maximum:
                context['success']=True
                return False
            self._suspend(s,'damage_group',owner,source,remaining,context,operation=op,pool=pool,chosen=[],maximum=maximum)
            return True
        if op['op']!='damage_barrier':
            raise RuntimeError('Unknown damage operation.')
        # Rapunzel - Ready for Adventure's ACT OF KINDNESS: "the next time they would be dealt
        # damage". "They" is the character chosen for Support while that card is still in its
        # stack (`event_subject_uid`, as Rust's `ref_subject` reads `event_subject`); once it has
        # left, no barrier is made, not even for a card a Temporary return uncovered under the same
        # uid (6.1.11, 6.1.11.1, 7.1.6; this used to take the uid alone, D23 (b)).
        if 'ref_uid' in op:
            uid=op['ref_uid']
        elif op.get('ref')=='event_subject':
            uid=self.event_subject_uid(s,context)
        else:
            uid=source
        _,target=self.find(s,uid)
        context['success']=target is not None
        if target is not None:
            s.timed.append({'target':uid,'owner':owner,'changes':{},'keywords':{},'restrictions':{},'permissions':{},
                            'damage_replacement':'next_dealt_prevention','replacement_id':s.next_group,
                            'expires_phase':'start','expires_turn':s.turn+(2 if s.active==owner else 1)})
            s.next_group+=1
        return False

    def _damage_immunity(self,s,target):
        return bool(s.challenge and s.challenge.get('attacker')==target.uid and self.restricted(s,target,'damage_while_challenging'))

    def damage_replacement_options(self,s,target,amount,method,dealt_amount=None):
        dealt_amount=amount if dealt_amount is None else dealt_amount
        owner,_=self.find(s,target.uid)
        if owner is None:
            return []
        result=[]
        for index,rule in enumerate(self.cards[target.card].get('statics',[])):
            if rule['static']!='first_damage_prevention':
                continue
            if amount<=0 or self._damage_immunity(s,target):
                continue
            if rule.get('during')=='opponent' and (not self.turn_effects_active(s) or s.active==owner):
                continue
            if rule.get('condition') and not self.condition_holds(s,rule['condition'],owner,target.uid):
                continue
            key=f'prevent_damage:{target.uid}:{target.card.instance}:{index}:{s.turn}'
            if s.resolved_counts.get(key,0)<rule['limit']:
                result.append({'replacement':'first_damage_prevention','target':target.uid,'rule_index':index})
        # A would-be-DEALT effect does not replace putting/moving counters.
        if method not in {'put','move'} and dealt_amount>0:
            result.extend({'replacement':'next_dealt_prevention','target':target.uid,'id':row['replacement_id']}
                          for row in self.timed_for(s,target) if row.get('damage_replacement')=='next_dealt_prevention')
        return result

    def _apply_damage_replacement(self,s,target,option,offered=()):
        """Apply `option` to the damage event `target` would take, and use up every replacement
        in `offered` (the options of the event's 6.5.7 choice) with it.

        Each names one occasion (1.2.1): Lilo - Bundled Up's "the first time this character would
        take damage" in each opponent's turn, a damage barrier's "the next time they would be dealt
        damage". The event they could all replace is that occasion for each, whichever the affected
        player applies (6.5.7.2): it waited for its stated condition, which occurred (6.5.1; the
        official Winterspell Q&A on Lilo - Bundled Up: "It doesn't apply to damage she would take
        after that"). 6.5.7.3 asks only whether another applies to the modified event, which deals
        no damage; it gives none a later occasion (known issue B01, decided by the text).
        """
        for used in [option]+[o for o in offered if o!=option]:
            if used['replacement']=='first_damage_prevention':
                index=used['rule_index']
                key=f'prevent_damage:{target.uid}:{target.card.instance}:{index}:{s.turn}'
                s.resolved_counts[key]=s.resolved_counts.get(key,0)+1
            elif used['replacement']=='next_dealt_prevention':
                # 6.5.8: apply one instance; the other instances of this same
                # replacement effect on the affected character cease to exist.
                s.timed=[row for row in s.timed if not (row.get('target')==target.uid and row.get('damage_replacement')=='next_dealt_prevention')]
            else:
                raise RuntimeError('Unknown damage replacement.')

    def modify_damage(self,s,target,amount,origin):
        """Apply would-TAKE replacements after normal damage modifiers.

        `origin` distinguishes dealt/put/moved placement for future replacement
        families. First-would-take prevention applies to every placement method.
        This method does not place counters or run a game state check.
        """
        if amount<=0:
            return 0
        if self._damage_immunity(s,target):
            return 0
        options=self.damage_replacement_options(s,target,amount,origin)
        if len(options)>1:
            raise RuntimeError('Damage with replacement choices must use start_damage_batch.')
        if options:
            self._apply_damage_replacement(s,target,options[0])
            return 0
        return amount

    def damage_dealer(self,s,source,context=None):
        """Rule 1.8.1.4, second clause: "A character or location banished as a result of ... taking
        damage from a character's ability since the last game state check is considered banished by
        that character." The uid of the character whose ability is resolving from `source`, while
        it is in play; None for an action's, an item's or a location's ability. A card takes damage
        "whenever damage is placed on it, by any means" (1.9.3): dealt, put or moved, so every place
        an ability puts damage on a card records it in `s.damage_credit` (`credit_damage`), and
        engine.py `_check` reads it."""
        origin=self.own_card(s,source,(context or {}).get('event'))
        return origin.uid if origin is not None and self.cards[origin.card]['type']=='Character' else None

    def credit_damage(self,s,target,source,context=None):
        """Record that `target` just took damage from the ability resolving from `source` (rule
        1.8.1.4; `damage_dealer`), for the moves that place counters outside a damage batch."""
        dealer=self.damage_dealer(s,source,context)
        if dealer is not None:
            s.damage_credit[target.uid]=dealer

    def damage_vm_continuation(self,remaining,owner,source,context):
        return {'kind':'vm','remaining':deepcopy(remaining),'owner':owner,'source':source,'context':deepcopy(context)}

    def ability_damage_rows(self,s,op,owner,target=None,context=None):
        context=context or {}
        facts=context['event'] if isinstance(context.get('event'),dict) else context
        source_type=facts.get('source_type')
        targets=[target] if op['op']=='damage' else [b for b in s.players[1-owner].board if self.cards[b.card]['type']=='Character']
        rows=[]
        for recipient in targets:
            if recipient is None:
                continue
            method=op.get('method','deal')
            amount=op['amount']
            dealt_amount=op.get('dealt_amount',amount) if method=='deal' else 0
            if method=='deal':
                if self.restricted(s,recipient,'damage_dealt'):
                    amount=0;dealt_amount=0
                elif not op.get('prepared') and not op.get('ignore_resist'):
                    amount=max(0,amount-self.keywords(s,recipient).get('Resist',0))
            rows.append({'target':recipient.uid,'amount':amount,'dealt_amount':dealt_amount,'method':method,
                         'by_owner':1-owner if op.get('by_side')=='opponent' else owner,'origin':'ability',
                         'damage_source_type':source_type,'damage_source_owner':owner})
        return rows

    def start_damage_batch(self,s,rows,continuation=None):
        """Resolve replacements, then place every prepared counter together.

        Callers calculate all damage modifiers before calling this method. No
        damage or damage trigger occurs while a replacement choice is pending.
        """
        merged=[];positions={}
        for original in rows:
            row=deepcopy(original)
            row.setdefault('method','deal');row.setdefault('origin','ability')
            row.setdefault('dealt_amount',row['amount'] if row['method']=='deal' else 0)
            # 1.9.4.2-1.9.4.3, 4.6.6.2, 8.8.1: the amount of damage dealt is the total after
            # damage modifiers (Resist), before replacements; callers pass rows with modifiers
            # applied, or this total explicitly.
            row.setdefault('total',row['amount'] if row['method']=='deal' else 0)
            key=tuple(row.get(k) for k in ('target','method','origin','by_owner','by_uid','damage_source_type','damage_source_owner'))
            if key in positions:
                merged[positions[key]]['amount']+=row['amount']
                merged[positions[key]]['dealt_amount']+=row['dealt_amount']
                merged[positions[key]]['total']+=row['total']
            else:
                positions[key]=len(merged);merged.append(row)
        order=sorted(range(len(merged)),key=lambda i:self.find(s,merged[i]['target'])[0]!=s.active)
        frame={'rows':merged,'order':order,'cursor':0,'continuation':deepcopy(continuation)}
        self._continue_damage_batch(s,frame)

    def _continue_damage_batch(self,s,frame):
        while frame['cursor']<len(frame['order']):
            row=frame['rows'][frame['order'][frame['cursor']]]
            seat,target=self.find(s,row['target'])
            if target is None:
                row['amount']=row['dealt_amount']=0
            elif self._damage_immunity(s,target):
                # "Takes no damage while challenging" (Pushing Boundaries): rule 4.6.9 Example C reads
                # "takes no damage" as "won't be dealt any damage", so nothing is dealt: no
                # "damage_dealt", and no "would be dealt damage" replacement applies (RULES-CHECK B14).
                row['amount']=row['dealt_amount']=0
            options=self.damage_replacement_options(s,target,row['amount'],row['method'],row['dealt_amount']) if target is not None else []
            if len(options)>1:
                continuation=frame['continuation'] or {}
                s.selection={'vm':True,'kind':'damage_replacement','player':seat,'owner':continuation.get('owner',s.active),
                             'source':continuation.get('source'),'remaining':[],'context':deepcopy(continuation.get('context',{})),
                             'frame':frame,'options':options}
                return
            if options:
                self._apply_damage_replacement(s,target,options[0]);row['amount']=0;row['replaced']=True
            frame['cursor']+=1
        # Commit the complete prepared batch before any event observer runs.
        for row in frame['rows']:
            _,target=self.find(s,row['target'])
            if target is not None:
                target.damage+=row['amount']
        if s.challenge:
            s.challenge.setdefault('damage_pending',{})
        # Rule 1.8.1.4, second clause (`damage_dealer`); a cost's damage has no continuation.
        continuation=frame['continuation'] or {}
        dealer=self.damage_dealer(s,continuation.get('source'),continuation.get('context')) if continuation.get('kind')=='vm' else None
        for row in frame['rows']:
            seat,target=self.find(s,row['target'])
            if target is None:
                continue
            details={k:v for k,v in row.items() if k not in {'target','amount','dealt_amount','replaced','total'}}
            # 1.9.5: damage reduced to 0 by modifiers is still dealt (the base decides); the
            # event's amount is the damage dealt, the total after modifiers (1.9.4.3, 8.8.1):
            # Mulan - Elite Archer's "the same amount of damage".
            if row['method']=='deal' and row['dealt_amount']>0 and not row.get('replaced'):
                self._emit(s,'damage_dealt',seat,target,amount=row.get('total',row['amount']),taken_amount=row['amount'],**details)
            if row['amount']<=0:
                continue
            if row['origin']=='challenge' and row.get('by_uid') is not None and s.challenge:
                s.challenge['damage_pending'][target.uid]=row['by_uid']
            elif row['origin']=='ability' and dealer is not None:
                s.damage_credit[target.uid]=dealer
            self._emit(s,'damage',seat,target,amount=row['amount'],**details)
        continuation=frame['continuation']
        if continuation and continuation['kind']=='vm':
            continuation['context']['success']=any((row['dealt_amount']>0 and not row.get('replaced')) if row['method']=='deal' else row['amount']>0 for row in frame['rows'])
            continuation['context']['dealt_damage']=sum(row['dealt_amount'] for row in frame['rows'] if row['method']=='deal' and not row.get('replaced'))
            continuation['context']['taken_damage']=sum(row['amount'] for row in frame['rows'])
            self._run_program(s,continuation['remaining'],continuation['owner'],continuation['source'],continuation['context'])
        elif continuation and continuation['kind']=='challenge':
            self._check(s)

    def damage_choices(self,s):
        q=s.selection
        if q['kind']=='damage_payment':
            return [{'kind':'vm_damage_pay','target':uid,**payment} for uid in q['pool']
                    for payment in self.payments(s.players[q['player']],q['operation']['ink'])]
        if q['kind']=='damage_banish_group':
            required=self.required_target_ids(s,q['pool'],q['player'])
            satisfied=not required or bool(required & set(q['chosen']))
            last=q['chosen'][-1] if q['chosen'] else -1
            remaining=q['budget']-sum(q['values'][uid] for uid in q['chosen'])
            candidates=[]
            for uid in q['pool']:
                if uid<=last or q['values'][uid]>remaining:
                    continue
                if satisfied or uid in required or any(other>uid and q['values'][other]<=remaining-q['values'][uid] for other in required):
                    candidates.append(uid)
            return ([{'kind':'vm_damage_finish'}] if satisfied else [])+[{'kind':'vm_damage_choose','target':uid} for uid in candidates]
        if q['kind']=='damage_group':
            candidates,finish=self.required_group_choices(s,q['pool'],q['player'],q['chosen'],q['maximum'])
            finish=finish and len(q['chosen'])>=q['operation'].get('minimum',0)
            return ([{'kind':'vm_damage_finish'}] if finish else [])+[{'kind':'vm_damage_choose','target':uid} for uid in candidates]
        if q['kind']=='damage_move_each':
            return [{'kind':'vm_damage_move_target','target':uid} for uid in q['pool']]
        return [{'kind':'vm_damage_replacement','index':index} for index in range(len(s.selection['options']))]

    def resume_damage(self,s,action,q):
        if q['kind']=='damage_move_each':
            owner,source,context=q['owner'],q['source'],q['context']
            _,recipient=self.find(s,action['target'])
            self.record_chosen(s,owner,recipient.uid,source,context)
            donors=[(seat,b,min(q['operation']['amount'],b.damage)) for seat,p in enumerate(s.players)
                    for b in p.board if self.cards[b.card]['type']=='Character' and b.uid!=recipient.uid and b.damage>0]
            amount=sum(n for _,_,n in donors)
            # 1.9.2.4 removes counters from each donor and puts their total on
            # the single recipient. Commit all removals before observers run;
            # no state check or bag resolution interrupts this resolving effect.
            for _,donor,n in donors:
                donor.damage-=n
            for seat,donor,n in donors:
                self._emit(s,'healed',seat,donor,amount=n,by_owner=owner)
            rows=self.ability_damage_rows(s,{'op':'damage','amount':amount,'method':'move'},owner,recipient,context)
            context['removed_damage']=amount
            self.start_damage_batch(s,rows,self.damage_vm_continuation(q['remaining'],owner,source,context))
            return
        if q['kind']=='damage_payment':
            owner,source,context=q['owner'],q['source'],q['context'];op=q['operation']
            _,target=self.find(s,action['target'])
            self.record_chosen(s,owner,target.uid,source,context)
            # 6.7.2.2: choose the damage recipient and prepare its modifiers
            # before paying A can remove a drop or the granting item.
            rows=self.ability_damage_rows(s,{'op':'damage','amount':op['amount']},owner,target,context)
            self._spend(s,owner,op['ink'],action)
            origin=self.live_source(s,source,context.get('event'))
            if origin is None:
                raise RuntimeError('Sequential damage payment lost its physical source.')
            context.setdefault('event',{}).update(self.source_snapshot(s,origin))
            seat,_=self.find(s,source)
            self._remove(s,seat,origin,'discard')
            self.start_damage_batch(s,rows,self.damage_vm_continuation(q['remaining'],owner,source,context))
            return
        if q['kind']=='damage_banish_group':
            if action['kind']=='vm_damage_choose':
                q['chosen'].append(action['target'])
                self.record_chosen(s,q['player'],action['target'],q['source'],q['context'])
                s.selection=q
                return
            self.remove_batch(s,[self.find(s,uid) for uid in q['chosen']],'discard')
            q['context']['success']=bool(q['chosen'])
            self._run_program(s,q['remaining'],q['owner'],q['source'],q['context'])
            return
        if q['kind']=='damage_group':
            if action['kind']=='vm_damage_choose':
                q['chosen'].append(action['target'])
                self.record_chosen(s,q['player'],action['target'],q['source'],q['context'])
                if len(q['chosen'])<q['maximum']:
                    s.selection=q
                    return
            op=q['operation'];context=q['context'];owner=q['owner'];source=q['source']
            amount=self.quantity(s,op['amount'],owner,source,{**context,**context.get('event',{})})
            rows=[]
            for uid in q['chosen']:
                rows.extend(self.ability_damage_rows(s,{'op':'damage','amount':amount,'method':op.get('method','deal')},owner,self.find(s,uid)[1],context))
            self.start_damage_batch(s,rows,self.damage_vm_continuation(q['remaining'],owner,source,context))
            return
        frame=q['frame'];row=frame['rows'][frame['order'][frame['cursor']]]
        _,target=self.find(s,row['target'])
        if target is None:
            raise RuntimeError('Replacement target left during its uninterrupted choice.')
        self._apply_damage_replacement(s,target,q['options'][action['index']],q['options'])
        row['amount']=0;row['replaced']=True;frame['cursor']+=1
        self._continue_damage_batch(s,frame)

    def challenge_base_damage(self,s,character,base):
        """Change combat damage's source value without changing Strength."""
        owner,_=self.find(s,character.uid)
        if owner is None or self.cards[character.card]['type']!='Character':
            return base
        for source in s.players[owner].board:
            for rule in self.cards[source.card].get('statics',[]):
                if rule['static']!='challenge_damage_stat':
                    continue
                if rule.get('condition') and not self.condition_holds(s,rule['condition'],owner,source.uid):
                    continue
                return max(0,self.stat(character,rule['stat'],s))
        return base
