"""Non-chosen simultaneous effects preserve every observer (1.9.4,6.7.2)."""
import re
import lab

BATCH_OPERATORS={'batch_banish','batch_damage','batch_exert'}


def compile_batch(a):
    if a['type']!='action':
        return None
    from rules_catalog import effect,selector
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    m=re.fullmatch(r'[Ee]xert all (.+)\.',body)
    if m and (match:=selector(m[1])):
        return effect('action',[{'op':'batch_exert','selector':match}],optional)
    m=re.fullmatch(r'[Bb]anish (?:all|each) (.+)\.',body)
    if m and (match:=selector(m[1].rstrip('s'))):
        return effect('action',[{'op':'batch_banish','selector':match}],optional)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to (?:all|each) (.+)\.',body)
    if m and (match:=selector(m[2].rstrip('s'))):
        return effect('action',[{'op':'batch_damage','selector':match,'amount':int(m[1]),'method':'deal'}],optional)
    m=re.fullmatch(r'[Pp]ut (\d+) damage counters? on each (.+)\.',body)
    if m and (match:=selector(m[2].rstrip('s'))):
        return effect('action',[{'op':'batch_damage','selector':match,'amount':int(m[1]),'method':'put'}],optional)
    return None


class BatchMixin:
    def banish_destination(self,s,owner,b):
        for rule in self.cards[b.card].get('statics',[]):
            if rule['static']=='banish_replacement' and (not rule.get('condition') or self.condition_holds(s,rule['condition'],owner,b.uid)):
                return rule['destination']
        return 'discard'

    def remove_batch(self,s,entries,destination,attribution=None,ink_exerted=True,credit=None):
        entries=list(entries)
        routes=[(seat,b,self.banish_destination(s,seat,b) if destination=='discard' else destination) for seat,b in entries]
        for seat,b,routed in routes:
            # Simultaneous departures see the complete pre-departure state.
            # A giver leaving in this batch still supplies its duration while
            # every departing source's LKI and departure triggers are captured.
            self._remember_departure(s,b,expire_source=False)
        # Rule 4.6.2 and the glossary ("challenging/challenged character"): the two characters in
        # the challenge are "in a challenge" for the duration of the challenge. Rule 4.6.9, example
        # B: one banished while the challenge goes on is banished in a challenge, whatever banished
        # it. Rule 1.8.1.4 says who banished it: the other combatant whose challenge damage did
        # (`attribution`), or the character whose ability's damage did since the last game state
        # check (`credit`, from `_continue_damage_batch`).
        fighting={s.challenge.get('attacker'),s.challenge.get('defender')} if s.challenge else set()
        for seat,b,routed in routes:
            self._queue(s,seat,b,'leaves')
            self._emit(s,'leaves',seat,b,destination=routed)
            if routed=='discard':
                self._emit(s,'banished',seat,b)
                killer=(attribution or {}).get(b.uid)
                # "Banishes another character in a challenge": the card banished is in the
                # challenge (4.6.2, the glossary), the character banished it (1.8.1.4) and isn't it
                # ("another", 6.1.6). An ability's damage credits its character here when that
                # character is in the challenge too. A banisher outside the challenge (Fergus -
                # Outpost Builder damaging the challenger) gets no such credit: the text doesn't say
                # whether the banisher must be in the challenge, and this keeps the behaviour there.
                dealer=(credit or {}).get(b.uid)
                if killer is None and dealer is not None and dealer!=b.uid and b.uid in fighting and dealer in fighting:
                    killer=dealer
                if killer is not None or b.uid in fighting:
                    self._emit(s,'banished_in_challenge',seat,b,by_uid=killer)
                if killer is not None:
                    killer_owner,killer_card=self.find(s,killer)
                    if killer_card:
                        self._emit(s,'banish_in_challenge',killer_owner,killer_card,victim_uid=b.uid,victim_card=b.card)
        for seat,b,routed in routes:
            self.end_source_durations(s,b.uid,b.card.instance)
        leaving={b.uid for _,b in entries}
        for seat,b in entries:
            s.players[seat].board.remove(b)
        for player in s.players:
            for b in player.board:
                if b.location in leaving:
                    b.location=None
        ink_entries=[]
        for seat,b,routed in routes:
            cards=[b.card]+[u['card'] for u in b.under]
            if routed=='discard':
                self._to_discard(s,seat,cards,'play')
            elif routed=='inkwell':
                self._put_inkwell(s,seat,cards,exerted=ink_exerted,origin_zone='play',notify=False)
                ink_entries.append((seat,len(cards)))
            else:
                getattr(s.players[seat],routed).extend(cards)
        for seat,count in ink_entries:
            self._notify_inkwell(s,seat,count)

    def execute_batch(self,s,operation,owner,source,context,continuation=None):
        targets=[self.find(s,uid) for uid in self.targets(s,operation['selector'],owner,source,chosen=False)]
        if operation['op']=='batch_banish':
            self.remove_batch(s,targets,'discard')
            return
        if operation['op']=='batch_exert':
            changed=[(seat,b) for seat,b in targets if b.ready]
            for seat,b in changed:
                b.ready=False
            for seat,b in changed:
                self._emit(s,'exerted',seat,b)
            return
        amount=self.quantity(s,operation['amount'],owner,source,context)
        rows=[]
        for seat,b in targets:
            actual=amount
            dealt_amount=amount if operation['method']=='deal' else 0
            if operation['method']=='deal':
                actual=0 if self.restricted(s,b,'damage_dealt') else amount if operation.get('ignore_resist') else max(0,amount-self.keywords(s,b).get('Resist',0))
                if self.restricted(s,b,'damage_dealt'):
                    dealt_amount=0
            rows.append({'target':b.uid,'amount':actual,'dealt_amount':dealt_amount,'method':operation['method'],'by_owner':owner,'origin':'ability',
                         'damage_source_type':context.get('source_type'),'damage_source_owner':owner})
        self.start_damage_batch(s,rows,continuation)
