"""Shift variants from official 8.10; no named-character implementations.

Specific ruling: Attack of the Vine release notes (2026-07-09), Temporary Shift
section. A covered Temporary card still returns from an active stack and damage
is removed from that stack's top character. This specific ruling refines the
general definition of 'in play' in 5.1.1.8.
"""
from copy import deepcopy
from itertools import permutations
import re


SHIFT_OPERATORS={'temporary_return'}
_UNSET_LOCATION=object()
SHIFT_RULINGS={
    'temporary_covered_card':{
        'source':'https://disneylorcana.com/en/news/2026/07/disney-lorcana-tcg-set-release-notes-attack-of-the-vine/',
        'section':'Temporary Shift','date':'2026-07-09',
        'interpretation':'A Temporary card can return from the middle or bottom of an active stack; clear top-character damage.',
    },
    'dual_shift_location':{
        'rules':['8.10.4.2','8.10.5','8.10.6','8.10.8.3','8.10.8.4'],
        'source':'https://www.takaratomy.co.jp/products/disneylorcana/rule-faq/qa/?anchor=true&search_sort=card_number&word=',
        'section':'Sulley & Boo – Scare Buddies: location Q&A','date':'2026-09-02',
        'interpretation':'Choose one of the two bases\' original positions, including no location if a base was unlocated. This is not movement.',
    },
}


def _reads_event_subject(value):
    """Whether a program has a part that looks for the event's card in play: `ref: event_subject`
    or `exclude_event_subject` (resolution.py `event_subject_uid`)."""
    if isinstance(value,dict):
        if value.get('ref')=='event_subject' or value.get('exclude_event_subject'):
            return True
        return any(_reads_event_subject(v) for v in value.values())
    if isinstance(value,list):
        return any(_reads_event_subject(v) for v in value)
    return False


def compile_shift_variant(a):
    if a['type']!='keyword':
        return None
    from rules_catalog import CLASSIFICATIONS
    keyword=a.get('keyword','')
    number=a.get('keywordValueNumber')
    if keyword=='Shift' and (m:=re.fullmatch(r'Remove (\d+) ink drops',a.get('keywordValue',''))):
        return {'static':'shift_mode','variant':'drop','amount':0,'required_drops':int(m[1]),'base':'same_name'}
    if type(number) is not int or number<0:
        return None
    if keyword in {'Duo Shift','Combo Shift'}:
        return {'static':'shift_mode','variant':'duo' if keyword=='Duo Shift' else 'combo','amount':number}
    temporary=keyword.startswith('Temporary ')
    main=keyword[len('Temporary '):] if temporary else keyword
    if main=='Shift' and temporary:
        mode={'variant':'temporary','base':'same_name'}
    elif main=='Potato Shift' and not temporary:
        mode={'variant':'potato','base_filter':{'type':'Item','names':['Potato']}}
    elif main=='Universal Shift':
        mode={'variant':'universal','base_filter':{'type':'Character'}}
    elif main.endswith(' Shift') and main[:-6] in CLASSIFICATIONS:
        mode={'variant':'classification','base_filter':{'type':'Character','classification':main[:-6]}}
    else:
        return None
    return {'static':'shift_mode','amount':number,'temporary':temporary,**mode}


class ShiftMixin:
    def variant_shift_bases(self,s,owner,card,mode):
        """Distinct physical bases, with the covered stack order explicit."""
        board=s.players[owner].board
        variant=mode.get('variant')
        if variant not in {'duo','combo'}:
            match=mode.get('base_filter',{'type':'Character','names':card.get('names',[card['base_name']])})
            return [(b.uid,) for b in board if self.shift_base_matches(s,b,match)]
        names=card['base_name'].split(' & ')
        if len(names)!=2:
            raise ValueError('A two-base Shift needs two printed component names.')
        matches=[{b.uid for b in board if self.shift_base_matches(s,b,{'type':'Character','names':[name]})} for name in names]
        result=[]
        if variant=='combo':
            result.extend((b.uid,) for b in board if b.uid in matches[0] | matches[1])
        for first,second in permutations(board,2):
            if not ((first.uid in matches[0] and second.uid in matches[1]) or
                    (first.uid in matches[1] and second.uid in matches[0])):
                continue
            result.append((first.uid,second.uid))
        return result

    def shift_location_options(self,bases):
        """The official location Q&A preserves a choice of original positions.

        Stack order does not choose the position. In particular, unlocated is
        available only when at least one base was unlocated before the Shift.
        """
        return sorted({b.location for b in bases},key=lambda uid:(uid is not None,uid or 0))

    def shift_location(self,bases,choice=_UNSET_LOCATION):
        positions=self.shift_location_options(bases)
        if choice is _UNSET_LOCATION:
            if len(positions)!=1:
                raise ValueError('A two-base Shift location choice is required.')
            return positions[0]
        if choice not in positions:
            raise ValueError('Shift location must be an original base position.')
        return choice

    def shift_action_location(self,s,owner,action):
        """Validate a location declaration before any part of a play cost."""
        bases=self.checked_shift_bases(s,owner,action.get('sources',[action['source']]))
        return bases,self.shift_location(bases,action.get('location',_UNSET_LOCATION))

    def variant_shift_targets(self,s,owner,card,mode):
        """One action descriptor per stack order and independent location choice."""
        result=[]
        for uids in self.variant_shift_bases(s,owner,card,mode):
            bases=self.checked_shift_bases(s,owner,uids)
            common={'source':uids[0],**({'sources':list(uids)} if len(uids)>1 else {})}
            positions=self.shift_location_options(bases)
            result.extend({**common,**({'location':location} if len(positions)>1 else {})} for location in positions)
        return result

    def checked_shift_bases(self,s,owner,uids):
        if len(uids) not in {1,2} or len({self.resolve_uid(s,uid) for uid in uids})!=len(uids):
            raise ValueError('Shift requires distinct physical characters.')
        bases=[]
        for uid in uids:
            seat,b=self.find(s,uid)
            if seat!=owner or b is None:
                raise ValueError('Shift bases must be in their controller\'s play zone.')
            bases.append(b)
        return bases

    def refuse_event_card_back(self,s,cid,bases):
        """Stop loudly where this engine can't follow 7.1.6 (known issue D23 (c)).

        "Them" (6.1.11) is the event's card while it stays in its stack; once it leaves the stack it
        is a new card (7.1.6), even if the same physical card is put back (6.1.11.1). resolution.py
        `event_subject_uid` tells that card by its instance and its discard stay, so it sees only a
        trip through a discard. A card that left the stack another way (to the hand or the deck) and
        is shifted back onto that stack while an ability that looks for it waits would still be
        taken as "them"; Rust's per-entry names (`Trail::lim_top`) tell it apart. So the engine
        refuses that Shift rather than ready, exert or protect the wrong card.

        No Core sequence gets here. The card would have to leave its stack, which stays in play,
        without a discard, and come back by a Shift from the hand or the deck, all in the bag where
        the ability waits. The exits that keep the stack in play:
        - a Temporary Shift return (8.10.8.5) to the hand, only in the end-of-turn bag;
        - the take-under exits to the hand: Omnidroid - Ultimate Iteration's RETURN ON INVESTMENT
          ("When you shift this character, you may return all cards under it to your hand"), itself
          a Shift onto the stack; Alice - Well-Read Whisper's MYSTICAL INSIGHT ("put all cards from
          under her into your hand"), and only facedown Boost cards are ever under her (she has no
          Shift, so no card in play goes under her); Graveyard of Christmas Future - Lonely Resting
          Place, a location's facedown cards;
        - Come Out and Fight! (the bottom of the deck, in a random order) and Visiting Christmas Past
          (the inkwell).
        The only Shift from the hand inside a bag is Syndrome - Out for Revenge's GOT ME MONOLOGUING!
        ("you may play or shift a Robot character with cost 8 or less for free"), one per Syndrome
        quest bag, and the only play from the deck is Dash Parr - Super Fast's FOLLOW ME! (the top
        card, in Dash's own quest bag), which can't bring back a card that went to the hand; neither
        is in the end-of-turn bag. So the shift back would be Syndrome's, and the card would first
        have to be covered and taken from under its stack in that same bag, which needs another
        Shift there before Syndrome's: Omnidroid - Ultimate Iteration's RETURN ON INVESTMENT is
        itself one, and the only others there would be plays from the discard (FRESH START, Mother
        Gothel - Evil as Ever), which need a card discarded in that bag: no Core trigger on another
        character's quest makes its player discard, and no Core Robot does when played. So the shift
        back would need a second Shift from the hand in the same bag, and no Core bag has one."""
        instance=getattr(cid,'instance',None)
        if instance is None:
            return
        # The stay `cid` names once in play (card_identity.discard_stay of a card not in a discard).
        stay=getattr(cid,'stay',0)+1
        stacks={self.resolve_uid(s,b.uid) for b in bases}
        for item in s.bag+s.pending:
            program=item.get('effect') or {}
            facts=program.get('event_context') or {}
            if facts.get('event_instance')!=instance or facts.get('event_stay') not in (None,stay):
                continue
            if self.resolve_uid(s,facts.get('event_uid')) not in stacks or not _reads_event_subject(program.get('operations',[])):
                continue
            raise RuntimeError('Unsupported (known issue D23 (c)): the card an ability waiting in the bag names as "them" '
                               'left its stack without going through a discard and is being shifted back onto it; this '
                               'engine would take the new card as "them" (7.1.6, 6.1.11.1)')

    def cover_shift_bases(self,s,owner,cid,bases,exerted=False,spent_drops=0,location=_UNSET_LOCATION):
        """Combine the inheritance explicitly specified by CR 8.10.

        A UID anchor represents logical references, independent of the location
        chosen under the official Takara Tomy September 2 location Q&A.
        """
        bases=self.checked_shift_bases(s,owner,[b.uid for b in bases])
        self.refuse_event_card_back(s,cid,bases)
        location=self.shift_location(bases,location)
        observers=[];covered=[];under=[]
        for base in bases:
            effects=[deepcopy(e) for e in self.abilities(s,base)
                     if e.get('listen') and 'played' in e['listen']['events'] and not e['listen'].get('self')]
            observers.append((owner,deepcopy(base),effects,self.source_snapshot(s,base)))
            covered.append({'uid':base.uid,'generation':base.generation,'card_instance':base.card.instance})
            self._remember_departure(s,base,expire_source=False)
            under.append({'card':base.card,'faceup':True,'shift_restore':{
                'played_with_drop':base.played_with_drop,'played_shift':base.played_shift,'boosted':base.boosted}})
            under.extend(deepcopy(base.under))
        # Every LKI snapshot and pre-entry observer sees both physical sources
        # before any source-bound grant expires.
        for base in bases:
            self.end_source_durations(s,base.uid,base.card.instance)
        anchor=bases[0]
        damage=sum(b.damage for b in bases)
        ready=all(b.ready for b in bases) and not exerted
        dry=all(b.dry for b in bases)
        no_quest=any(b.no_quest for b in bases)
        no_challenge=any(b.no_challenge for b in bases)
        modifiers={};granted={}
        for base in bases:
            for key,value in base.modifiers.items():
                modifiers[key]=modifiers.get(key,0)+value
            for key,value in base.granted.items():
                granted[key]=granted.get(key,0)+value if key in {'Resist','Challenger'} else max(granted.get(key,0),value)
        for base in bases[1:]:
            s.players[owner].board.remove(base)
            s.uid_aliases[base.uid]=anchor.uid
        counts={}
        for key,value in s.resolved_counts.items():
            canonical=self.canonical_limit_key(s,key)
            counts[canonical]=max(counts.get(canonical,0),value)
        s.resolved_counts=counts
        if s.challenge:
            for field in ('attacker','defender'):
                s.challenge[field]=self.resolve_uid(s,s.challenge[field])
            if s.challenge.get('damage_pending'):
                s.challenge['damage_pending']={self.resolve_uid(s,uid):row for uid,row in s.challenge['damage_pending'].items()}
        anchor.card=cid
        anchor.under=under
        anchor.location=location
        anchor.generation+=1
        anchor.damage=damage;anchor.ready=ready;anchor.dry=dry
        anchor.no_quest=no_quest;anchor.no_challenge=no_challenge
        anchor.modifiers=modifiers;anchor.granted=granted
        anchor.played_shift=True;anchor.boosted=False;anchor.played_with_drop=bool(spent_drops)
        return anchor,observers,covered

    def variant_shift_cost(self,s,card,mode,onto):
        # Chosen alternate cost, followed by the SAME payment modifiers as a
        # standard Shift (4.3.2.3, 4.3.6). Other optional Shift abilities are not
        # a payment modifier and cannot replace the cost of this selected mode.
        proxy={**card,'keywords':{**card['keywords'],'Shift':mode['amount']},
               'statics':[r for r in card.get('statics',[]) if r['static']!='shift_option']}
        return self.play_cost(s,proxy,True,onto)

    def variant_shift_actions(self,s,index,card):
        result=[]; owner=s.active; p=s.players[owner]
        for mode_index,mode in enumerate(card.get('statics',[])):
            if mode['static']!='shift_mode':
                continue
            if mode.get('condition') and not self.condition_holds(s,mode['condition'],owner,None):
                continue
            required=mode.get('required_drops',0)
            if required>p.ink_drops:
                continue
            for target in self.variant_shift_targets(s,owner,card,mode):
                amount=self.variant_shift_cost(s,card,mode,target.get('sources',[target['source']]))
                for payment in self.payments(p,amount):
                    if payment.get('drops',0)+required>p.ink_drops:
                        continue
                    for exerted in self.entry_options(card):
                        result.append({'kind':'shift_variant','index':index,**target,
                                       'mode':mode_index,'exerted':exerted,**payment})
        return result

    def perform_variant_shift(self,s,action,zone='hand',forced_exerted=False,source_under=None,free=False,owner=None,deferred=False,prepared=False):
        owner=s.active if owner is None else owner; p=s.players[owner]
        rows=self.find(s,source_under)[1].under if zone=='under' else getattr(p,zone)
        entry=rows[action['index']]
        cid=entry['card'] if zone=='under' else entry
        card=self.cards[cid]
        mode=card['statics'][action['mode']]
        bases,location=self.shift_action_location(s,owner,action)
        amount=0 if free else self.variant_shift_cost(s,card,mode,[b.uid for b in bases])
        if not prepared:
            consumed=self.payment_modifiers(s,card,True,owner)
            self.consume_static_payments(s,owner,card)
            s.timed=[r for r in s.timed if r not in consumed]
        entry=rows.pop(action['index'])
        cid=entry['card'] if zone=='under' else entry
        if zone=='discard':
            self._emit(s,'discard_left',owner,card=cid)
        # A drop-based alternate cost and any optional drop-for-ink payments
        # form one total cost: singular removals trigger per drop, plural once.
        if not free:
            self._pay(p,amount,action)
        required=0 if free else mode.get('required_drops',0)
        p.ink_drops-=required
        total_drops=0 if free else action.get('drops',0)+required
        for _ in range(total_drops):
            self._emit(s,'drop_removed',owner,amount=1)
        if total_drops:
            self._emit(s,'drops_removed',owner,amount=total_drops)
        b,old,covered=self.cover_shift_bases(s,owner,cid,bases,
            exerted=bool(action.get('exerted') or forced_exerted),spent_drops=total_drops,location=location)
        self.apply_entry(s,b)
        if mode.get('temporary'):
            # 8.10.8.5: this play creates its own delayed return (6.2.7.2) for this card as it
            # entered play: the stack it joined (source b.uid) and the physical card in it.
            from rules_catalog import effect
            delayed=effect('event',[{'op':'temporary_return','source_instance':cid.instance}])
            delayed['listen']={'events':['turn_end'],'side':'own'}
            self.spawn_trigger(s,{'effect':delayed,'duration':None,'once':True},owner,b.uid,
                               {'event':{'source_instance':cid.instance}})
        self._queue(s,owner,b,'played')
        self._emit(s,'played',owner,b,paid=amount,extra_observers=old,shifted=True,covered=covered)
        self.queue_entry_reward(s,owner,b,bool(action.get('exerted')),deferred=deferred)
        return b

    def resolve_temporary_return(self,s,owner,source,operation,context):
        """8.10.8.5's delayed ability: "At the end of your turn, if this card is in play, remove all
        damage from it and return only that card to your hand."

        "This card" is the card as it was played with Temporary Shift: the physical card in the
        stack it joined, the permanent `source` (followed through merged stacks by `find`). A card
        that has left play since is a new card (7.1.6), so the check for it fails and the ability
        resolves with no effect (6.1.11.1; the "if" is checked as it resolves, 6.2.4), even if the
        card was played again this turn: a fresh permanent has a fresh UID. Only that stack is
        searched: on top, or in the middle or at the bottom (official Attack of the Vine ruling)."""
        instance=operation['source_instance']
        seat,b=self.find(s,source)
        if b is None:
            return  # The stack left play (hand, discard, inkwell, deck): not an active stack.
        if b.card.instance==instance:
            index=None
        else:
            index=next((i for i,u in enumerate(b.under) if u['card'].instance==instance),None)
            if index is None:
                return  # The card left that stack, and play, since: a replay is a new card.
        damage=b.damage
        b.damage=0
        if damage:
            self._emit(s,'healed',seat,b,amount=damage,by_owner=owner)
        if index is not None:
            cid=b.under.pop(index)['card']
            s.players[owner].hand.append(cid)
            return
        cid=b.card
        self._remember_departure(s,b)
        self._queue(s,seat,b,'leaves')
        self._emit(s,'leaves',seat,b,destination='hand')
        s.players[owner].hand.append(cid)
        if b.under and b.under[0]['faceup']:
            restored=b.under.pop(0)
            b.card=restored['card']
            b.generation+=1
            flags=restored.get('shift_restore',{})
            b.played_with_drop=flags.get('played_with_drop',False)
            b.played_shift=flags.get('played_shift',False)
            b.boosted=flags.get('boosted',False)
        else:
            # Returning only the top card does not turn Boost cards faceup or
            # send them to a different zone. With no faceup card on top, the
            # remaining stack is facedown and inactive in the Play zone.
            s.players[seat].board.remove(b)
            if b.under:
                group=s.next_group;s.next_group+=1
                s.limbo.extend({'owner':seat,'group':group,'zone':'play',**u} for u in b.under)
