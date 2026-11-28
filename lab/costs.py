"""Explicit additional-cost choices, paid in full before ability resolution (4.4)."""
from itertools import combinations
from cost_patterns import printed_names


class CostMixin:
    @staticmethod
    def cost_atom_chooses(atom):
        """Whether paying this cost atom chooses a card (1.7.3, 6.1.3: "choose" or "chosen").

        Only "Banish chosen character of yours" (Lonely Grave, Retro Evolution Device) says
        chosen. "Banish one of your (other) characters/items" (The Claw, Upgraded Chem Purse) and
        "⟳ one of your …" pick a card without choosing it; costs on this card choose nothing.
        rules_catalog.py compiles the "one of your" forms with an explicit `count`."""
        if 'chosen' in atom:
            return bool(atom['chosen'])
        return atom['kind']=='banish' and not atom.get('self') and 'count' not in atom

    def extra_cost_choices(self,s,owner,source,cost):
        rows=[[]]
        for atom in cost.get('extra',[]):
            kind=atom['kind']; p=s.players[owner]
            if kind=='reveal_name_pair':
                choices=[{'kind':kind,'values':list(pair),'name':name}
                         for pair in combinations(range(len(p.hand)),2)
                         for name in sorted(printed_names(self.cards[p.hand[pair[0]]]) & printed_names(self.cards[p.hand[pair[1]]]))]
                rows=[row+[choice] for row in rows for choice in choices]
                continue
            if kind=='discard':
                pool=[i for i,c in enumerate(p.hand) if self.card_matches(c,atom.get('filter',{}))]
            elif kind in {'banish','exert'}:
                pool=[b.uid for b in p.board if (not atom.get('self') or b.uid==source)
                      and (not atom.get('other') or b.uid!=source)
                      and self._pr_definition_matches(b.card,atom.get('filter',{}),b,s)
                      and (kind!='exert' or b.ready and (self.cards[b.card]['type']!='Character' or b.dry))
                      and (kind!='exert' or not cost.get('exert') or b.uid!=source)]
            elif kind=='damage':
                _,target=self.find(s,source)
                pool=[source] if target is not None and not self.restricted(s,target,'damage_dealt') else []
            else:
                raise RuntimeError('Unknown cost kind: '+kind)
            choices=[list(c) for c in combinations(pool,atom.get('count',1))]
            next_rows=[]
            for row in rows:
                for values in choices:
                    # A physical resource cannot pay two costs of the same kind.
                    used={v for previous in row if previous['kind']==kind for v in previous['values']}
                    if used.intersection(values):
                        continue
                    next_rows.append(row+[{'kind':kind,'values':values}])
            rows=next_rows
        return [{'extra_costs':r} if r else {} for r in rows]

    def pay_extra_costs(self,s,owner,source,cost,action):
        p=s.players[owner]
        facts={}
        banished_characters=[]
        damage_rows=[]
        _,damage_source=self.find(s,source)
        damage_source_type=self.cards[damage_source.card]['type'] if damage_source else None
        paired=list(zip(cost.get('extra',[]),action.get('extra_costs',[])))
        _,origin=self.find(s,source)
        selection_context={'event':self.source_snapshot(s,origin) if origin else {}}
        for atom,choice in paired:
            if self.cost_atom_chooses(atom):
                for uid in choice['values']:
                    self.record_chosen(s,owner,uid,source,selection_context)
        if selection_context.get('selected_targets'):
            facts['selected_targets']=selection_context['selected_targets']
        # Revealing is non-consuming and can be paid before any discard cost.
        # Its positions refer to the original hand used to declare all costs.
        for atom,choice in paired:
            if atom['kind']=='reveal_name_pair':
                facts['revealed_name']=choice['name']
                for index in choice['values']:
                    s.public_events.append({'event':'reveal','player':owner,'card':p.hand[index]})
        for atom,choice in paired:
            if atom['kind']=='reveal_name_pair':
                continue
            if atom['kind']=='discard':
                for index in sorted(choice['values'],reverse=True):
                    cid=p.hand.pop(index); self._to_discard(s,owner,[cid],'hand')
                    self._emit(s,'discarded',owner,card=cid)
            else:
                for uid in choice['values']:
                    _,b=self.find(s,uid)
                    if atom['kind']=='banish':
                        if self.cards[b.card]['type']=='Character':
                            banished_characters.append(b.card)
                        self._remove(s,owner,b,'discard')
                    elif atom['kind']=='exert':
                        self._exert(s,owner,b)
                    elif atom['kind']=='damage':
                        # Costs that deal damage still use damage modifiers.
                        amount=0 if self.restricted(s,b,'damage_dealt') else max(0,atom['amount']-self.keywords(s,b).get('Resist',0))
                        damage_rows.append({'target':b.uid,'amount':amount,'dealt_amount':0 if self.restricted(s,b,'damage_dealt') else atom['amount'],
                                            'method':'deal','origin':'cost','by_owner':owner,
                                            'damage_source_type':damage_source_type,'damage_source_owner':owner})

        if len(banished_characters)==1:
            facts['banished_cost_card']=banished_characters[0]
        if damage_rows:
            # No kill credit (1.8.1.4) for a cost's damage: it is paid before the ability is
            # activated (4.4.3.4, 4.4.4). Whether it is "from a character's ability" is an open
            # question the text doesn't decide (D13 residuals review); no Core game can read it
            # (6.1.6, 6.3.2). Rust game.rs `activate` is the same.
            self.start_damage_batch(s,damage_rows)
        return facts
