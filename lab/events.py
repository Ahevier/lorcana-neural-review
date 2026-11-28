"""Public event records and triggered-ability subscriptions (official 6.2)."""
from copy import deepcopy
from types import SimpleNamespace
from card_identity import discard_stay
from event_patterns import matches_extra_event

EVENT_TYPES={'played','quested','moved','under_put','exerted','readied','banished','leaves',
             'draw','discarded','inked','drop_removed','damage','healed','sung',
             'turn_start','turn_end','challenges','challenged','banish_in_challenge'}
EVENT_TYPES |= {'banished_in_challenge','discard_entered','support_chosen'}
EVENT_TYPES |= {'gain_drop','gain_drops','discard_left','drops_removed'}
EVENT_TYPES.add('inkwell_entered')
EVENT_TYPES.add('cards_discard_entered')
EVENT_TYPES.add('damage_dealt')
EVENT_TYPES.add('boost_used')
EVENT_TYPES.add('chosen')


class EventMixin:
    def _emit(self,s,event,actor,subject=None,extra_observers=None,**details):
        if event not in EVENT_TYPES:
            raise RuntimeError('Unregistered game event: '+event)
        if subject:
            details.setdefault('location',subject.location)
            details.setdefault('event_under_count',len(subject.under))
        if details.get('location') is not None:
            _,location=self.find(s,details['location'])
            if location:
                details.setdefault('location_lore',self.stat(location,'lore',s))
        card=self.cards[subject.card] if subject else self.cards.get(details.get('card'))
        if card:
            details.setdefault('card_classifications',sorted(self.classifications(s,subject)) if subject else list(card.get('classifications',[])))
        record={'event':event,'player':actor,'uid':subject.uid if subject else None,
                'turn':s.turn,'generation':subject.generation if subject else None,**details}
        if card and event!='draw':
            record['card']=card['id']
        if card and event!='draw':
            record['card_instance']=subject.card.instance if subject else getattr(details.get('card'),'instance',None)
        s.history.append(deepcopy(record))
        observers=[(seat,b,self.abilities(s,b),None) for seat,p in enumerate(s.players) for b in list(p.board)]
        if event in {'discarded','discard_entered'} and not subject and card and getattr(details.get('card'),'instance',None) is not None:
            cid=details['card']
            effects=[effect for effect in card['effects'] if effect.get('listen',{}).get('in_discard')]
            if effects:
                # Explicit discard-zone text functions outside play (6.1.12).
                # Observe only the physical card in THIS event, never every
                # matching definition in the discard or the card's other rules.
                observer=SimpleNamespace(uid=None,card=cid,generation=None)
                snapshot={'source_instance':cid.instance,'source_card':str(cid),'source_type':card['type'],
                          'source_classifications':list(card.get('classifications',[])),
                          **{'source_'+key:card.get(key,0) for key in ('strength','willpower','lore')}}
                observers.append((actor,observer,effects,snapshot))
        observers.extend(tuple(row)+(None,) if len(row)==3 else row for row in (extra_observers or []))
        for observer_owner,observer,effects,frozen_snapshot in observers:
            for index,effect in enumerate(effects):
                listen=effect.get('listen')
                if not listen or event not in listen['events']:
                    continue
                if not self.event_matches(s,listen,event,actor,subject,observer_owner,observer.uid,card,details,
                                          observer_generation=observer.generation,observer_instance=observer.card.instance):
                    continue
                event_card=subject.card if subject else details.get('card')
                context={**(frozen_snapshot if frozen_snapshot is not None else self.source_snapshot(s,observer)),
                         'event':event,'event_player':actor,'event_uid':record['uid'],
                         'event_instance':getattr(event_card,'instance',None),
                         # "That card" / "this card" in a discard is the card in the stay it has
                         # now or is entering: one that leaves and comes back is a new card (7.1.6,
                         # 6.1.11.1). card_identity.same_stay compares (instance, stay).
                         'event_stay':discard_stay(s,event_card),'source_stay':discard_stay(s,observer.card),
                         'event_card':card['id'] if card else None,**details}
                if frozen_snapshot is None and getattr(observer,'under',None) is not None:
                    context['under_stays']=[[getattr(u['card'],'instance',None),discard_stay(s,u['card'])] for u in observer.under]
                program=deepcopy(effect)
                program['event_context']=context
                program['limit_key']=self.ability_limit_key(s,effect,observer.uid,instance=observer.card.instance)
                s.bag.append({'controller':observer_owner,'source':observer.uid,
                              'card':observer.card,'effect':program})

        self.emit_floating(s,event,actor,subject,card,details)

    def event_matches(self,s,listen,event,actor,subject,owner,source,card,details,observer_generation=None,observer_instance=None):
        if listen.get('alternatives'):
            return any(self.event_matches(s,alternative,event,actor,subject,owner,source,card,details,
                                          observer_generation=observer_generation,observer_instance=observer_instance) for alternative in listen['alternatives'])
        uid=subject.uid if subject else None
        if event not in listen['events']:
            return False
        if listen.get('origin_zone') and listen['origin_zone']!=details.get('origin_zone'):
            return False
        if listen.get('choosing_source_types') and details.get('choosing_source_type') not in listen['choosing_source_types']:
            return False
        side=listen.get('side','own')
        if side=='own' and actor!=owner or side=='opponent' and actor==owner:
            return False
        same_source=(self.resolve_uid(s,uid)==self.resolve_uid(s,source)
                     and (observer_generation is None or not subject or subject.generation==observer_generation)
                     and (observer_instance is None or not subject or subject.card.instance==observer_instance))
        if listen.get('self') and not same_source or listen.get('other') and same_source:
            return False
        # A card is "played" once its cost is paid, before it enters play (4.3.3), and abilities
        # apply only while their card is in play (1.6.1). So the played card sees its own play
        # only through "When you play this [card]" (4.3.4.1, a `self` listener) or its own text's
        # "this or another": Babyhead's "Whenever you pay 2 or less to play a card" misses his own
        # play. A Shift's covered card is another observer (old generation, 4.3.4.2); a floating
        # ability (no observer card, 6.2.7.1) isn't the played card's ability.
        if (event=='played' and same_source and subject is not None and observer_instance is not None
                and not listen.get('self') and not listen.get('this_or_another')):
            return False
        if listen.get('fixed_uid') is not None and self.resolve_uid(s,uid)!=self.resolve_uid(s,listen['fixed_uid']):
            return False
        if listen.get('here') and details.get('location')!=source:
            return False
        for field,key in [('other_type','other_card'),('victim_type','victim_card')]:
            if listen.get(field) and self.cards.get(details.get(key),{}).get('type')!=listen[field]:
                return False
        if listen.get('together') and not details.get('together'):
            return False
        if listen.get('filter') and (not card or not self.classified_card_matches(card['id'],listen['filter'],details.get('card_classifications'))):
            return False
        if listen.get('not_type') and card and card['type']==listen['not_type']:
            return False
        if listen.get('max_paid') is not None and details.get('paid',float('inf'))>listen['max_paid']:
            return False
        if listen.get('by_owner') and details.get('by_owner')!=owner:
            return False
        if listen.get('during')=='own' and not self.during_turn(s,owner) or listen.get('during')=='opponent' and (not self.turn_effects_active(s) or s.active==owner):
            return False
        return matches_extra_event(s,listen,event,actor,subject,owner,source,card,details,engine=self,
                                   observer_generation=observer_generation)

    def _exert(self,s,owner,b):
        if b.ready:
            b.ready=False
            self._emit(s,'exerted',owner,b)

    def _spend(self,s,owner,cost,action):
        self._pay(s.players[owner],cost,action)
        if action.get('drops'):
            for _ in range(action['drops']):
                self._emit(s,'drop_removed',owner,amount=1)
            self._emit(s,'drops_removed',owner,amount=action['drops'])
