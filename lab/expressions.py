from predicate_rules import QUANTITY_KINDS

# The events of a card leaving play (6.2: "When this character is banished", "… leaves play").
DEPARTURE_EVENTS=frozenset({'banished','banished_in_challenge','leaves'})

# The interim reading of "this character" for an ability whose card was covered by a card shifted
# onto it while the ability waited in the bag (known issue D05 part (3), site 5). An open question,
# not a ruling: the text doesn't decide between (a) the stack (8.10.5: the shifted card performs the
# turn actions of the card it was put on and keeps its effects; B26's reading for "them") and (b) the
# covered card, which isn't in play (5.1.1.8) but changed no zone (7.1.6). The main session, for Alex,
# chose (a) on 2026-11-20. True reads (a): every card of the stack is "this character", and "another"
# leaves all of their rows out; False reads (b): only the covered card and the cards under it.
# Its readers: `history_source_rows` (the history counts) and `own_card` (B29: a resolving ability's
# reads of its own card: its state and stats, "this character" and "other" selectors and counts,
# "him", `self_op`, and its instructions on this card), and static_rules.py `challenged_this_turn` (A52: is a
# stack shifted onto the character that challenged still that character). Not covered: "if / while this item is in
# play" (5.1.1.8; B29's open part) and the readings listed in `own_card`. The Rust engine's
# `stack_read` is the same switch.
SHIFTED_ONTO_SOURCE_IS_STACK=True

"""Explicit, non-evaluated arithmetic and count expressions for card effects."""
class ExpressionMixin:
    def live_source(self,s,source,context=None):
        """A source reference is physical; inherited target effects use UIDs."""
        _,b=self.find(s,source)
        context=context or {}
        if b is not None and context.get('source_instance') is not None and b.card.instance!=context['source_instance']:
            return None
        return b

    def history_source_rows(self,s,source,origin,context=None):
        """(this, own): the indexes of this turn's history rows that are "this character's", and of
        those "another"/"other" leaves out, for the card `source` names while its stack is in play;
        None for no source or a stack that has left play (the callers read those as before).

        The rows are those of the source's stack (its uid, followed through merged stacks). The
        ability's own card is the one it was put in the bag for (`source_instance`), else the card
        on top. A row written by a card that has left the stack since (a returned Temporary card) is
        another card's (7.1.6): never "this character's". "This character" is the stack's other
        rows: a Shift keeps the stack, and the card on top keeps the rows of the cards it was put
        on. "Another" leaves out the own card's rows, and for an ability whose card was covered by a
        Shift onto it while it waited, the reading `SHIFTED_ONTO_SOURCE_IS_STACK` names. An ability
        whose own card has left the stack reads that card's rows alone (D05 part (3), sites 4-5)."""
        if source is None:
            return None
        _,b=self.find(s,source)
        if b is None:
            return None
        context=context or {}
        target=self.resolve_uid(s,source)
        rows=[i for i,r in enumerate(s.history) if r.get('uid') is not None and self.resolve_uid(s,r['uid'])==target]
        instance=context.get('source_instance')
        if instance is None:
            instance=(origin or b).card.instance
        def written_by(i):
            return s.history[i].get('card_instance')
        stack=[b.card.instance]+[u['card'].instance for u in b.under]
        own={i for i in rows if written_by(i)==instance}
        if instance not in stack:
            return own,own
        in_stack={i for i in rows if written_by(i) is None or written_by(i) in stack}
        if instance==b.card.instance:
            return in_stack,own
        if SHIFTED_ONTO_SOURCE_IS_STACK:
            return in_stack,in_stack
        below=set(stack[stack.index(instance)+1:])
        return {i for i in rows if written_by(i)==instance or written_by(i) in below},own

    def own_card(self,s,source,context=None):
        """The resolving ability's own card in play ("this character", "this item", "him", "her"):
        the stack `source` names, or None.

        `context` is the ability's event context; its `source_instance` is the card the ability
        belongs to. A card that leaves play becomes a new card (7.1.6) and a permanent entering
        later gets a fresh uid, so once that card has left play, with its stack or alone (a
        Temporary Shift card returning from the stack, 8.10.8.5), this is None. A card shifted onto
        it doesn't make it leave play (decision 21; 8.10.5): it stays in the stack under the
        shifted card, and the stack is still this card while SHIFTED_ONTO_SOURCE_IS_STACK holds
        (B29's interim reading (a)); with it False the covered card is no longer this card
        (reading (b)). With no `source_instance` (a static ability's reads) it is the stack.

        Its readers: the source-state conditions, stats and counts ("other" ones included), the
        "this character" and "other" selectors (`targets()`), `self_op`, discard or banish him,
        "move him", the zone instructions on this card, "shuffle this card", the kill credit
        (`damage_dealer`) and "or banish her". Not through it: the history counts
        (`history_source_rows`, the same switch); the snapshot writers (`_run_program_steps`,
        `_remember_departure`, `spawn_trigger`, which keep the ability's own `source_instance`);
        and reads no Core Shift can reach: The Robot Queen's damage payment and The Black
        Cauldron's play permission (items; only Potato can be covered), "if / while this item is in
        play" (5.1.1.8; B29's open part) and two fallbacks a permanent's resolving ability never
        reaches (`record_chosen`'s, `start_applied`'s)."""
        _,b=self.find(s,source)
        instance=(context or {}).get('source_instance')
        if b is None or instance is None or b.card.instance==instance:
            return b
        if SHIFTED_ONTO_SOURCE_IS_STACK and any(getattr(u['card'],'instance',None)==instance for u in b.under):
            return b
        return None

    def departed_state(self,context):
        """The state the source had as it left play, for an ability its own leaving triggered.

        Rule 6.7.7 gives last-known detail only for characteristics (cost, name, ¤, ⛉, ◊ and the
        rest of its list). Exerted, damaged, at a location and the cards under it are states
        (5.1.1.x), and an "if" is checked as the effect resolves (6.2.4). By then a card that left
        play is no character (5.3.1), its damage is gone (1.9.6), its stack is no stack (5.1.1.7)
        and it is a new card (7.1.6), so a present-tense state read ("if this character is
        exerted", "for each card under him") finds nothing. Only the texts of abilities triggered by
        the source's own leaving read the state it had in play, in the past tense ("for each card
        that was under him", Goofy - Ghost of Jacob Marley; "if he had a card under him", Merlin -
        Completing His Research). Empty for every other ability."""
        context=context or {}
        facts=context['event'] if isinstance(context.get('event'),dict) else context
        if (facts.get('event') in DEPARTURE_EVENTS and facts.get('event_instance') is not None
                and facts.get('event_instance')==facts.get('source_instance')):
            return facts
        return {}

    def source_snapshot(self,s,b):
        _,location=self.find(s,b.location)
        return {'source_instance':b.card.instance,'source_generation':b.generation,
                'source_card':str(b.card),'source_type':self.cards[b.card]['type'],
                'source_strength':self.stat(b,'strength',s),'source_willpower':self.stat(b,'willpower',s),
                'source_lore':self.stat(b,'lore',s),'damage':b.damage,'under_count':len(b.under),
                'under_instances':[u['card'].instance for u in b.under],
                'played_with_drop':b.played_with_drop,'played_shift':b.played_shift,
                'source_ready':b.ready,'source_location':b.location,
                'source_exerted_here':any(resident.location==b.uid and not resident.ready and self.cards[resident.card]['type']=='Character'
                                         for player in s.players for resident in player.board),
                'source_location_lore':self.stat(location,'lore',s) if location else 0}

    def quantity(self,s,spec,owner,source,context=None):
        context=context or {}
        if type(spec) is int:
            return spec
        kind=spec['kind']
        if kind in QUANTITY_KINDS:
            return self.extra_quantity(s,spec,owner,source,context)
        if kind=='add':
            return sum(self.quantity(s,x,owner,source,context) for x in spec['values'])
        if kind=='min':
            return min(self.quantity(s,x,owner,source,context) for x in spec['values'])
        if kind=='multiply':
            return spec['factor']*self.quantity(s,spec['value'],owner,source,context)
        if kind=='source_stat':
            b=self.own_card(s,source,context)
            return self.stat(b,spec['stat'],s) if b else context.get('source_'+spec['stat'],0)
        if kind=='source_damage':
            b=self.own_card(s,source,context)
            return b.damage if b else self.departed_state(context).get('damage',0)
        if kind=='under_count':
            b=self.own_card(s,source,context)
            return len(b.under) if b else self.departed_state(context).get('under_count',0)
        if kind=='context':
            return context.get(spec['key'],0)
        if kind=='count':
            seats=[owner] if spec.get('side','own')=='own' else [1-owner] if spec['side']=='opponent' else [0,1]
            values=[]
            for seat in seats:
                p=s.players[seat]
                if spec['zone']=='board':
                    card=self.own_card(s,source,context) if spec.get('other') else None
                    for b in p.board:
                        if spec.get('other') and card is not None and b.uid==card.uid:
                            continue
                        if spec.get('at_source') and b.location!=source:
                            continue
                        if spec.get('state')=='damaged' and not b.damage:
                            continue
                        if spec.get('state')=='exerted' and b.ready:
                            continue
                        if spec.get('state')=='ready' and not b.ready:
                            continue
                        match=spec.get('filter',{})
                        if match.get('keyword') and not self.keywords(s,b,only=match['keyword']).get(match['keyword']):
                            continue
                        if self._pr_definition_matches(b.card,{k:v for k,v in match.items() if k!='keyword'},b,s):
                            values.append(b.card)
                else:
                    cards=getattr(p,spec['zone'])
                    values.extend(c for c in cards if not spec.get('filter') or self.card_matches(c,spec['filter']))
            if spec.get('distinct')=='name':
                return len({self.cards[c]['base_name'] for c in values})
            if spec.get('distinct')=='color':
                return len({color for c in values for color in self.cards[c]['colors']})
            return len(values)
        raise RuntimeError('Unknown quantity expression: '+kind)
