"""Movement choices and fixed references from official 4.7 and 6.1/6.7.

All actual assignments in a group happen before moved triggers are emitted. An
already-occupied destination produces no moved event; the rest of the instruction
still happens, while an 'If you do' reward requires every required move.
"""
import re
import lab

MOVE_OPERATORS={'move_free','move_group','move_many','move_from_here','move_draw_location'}


def _character_selector(words):
    from rules_catalog import selector
    words=words.replace('one of your other characters','another character of yours')
    words=re.sub(r'^(?:chosen |a |one )','',words)
    return selector(words)


def compile_movement(a):
    if a['type']!='action':
        return None
    from rules_catalog import selector,effect,CLASSIFICATIONS,compile_effect,continuous_changes
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    body=body[:1].upper()+body[1:]
    many=re.fullmatch(r'Move up to (\d+) of your characters to the same location for free\. That location (.+?) (this turn|until the start of your next turn)\.',body)
    if many and (changes:=continuous_changes(many[2])):
        return effect('action',[{'op':'move_many','maximum':int(many[1]),'location_modifiers':changes,
                                'location_duration':'next_start' if many[3].startswith('until') else 'this_turn'}],optional)
    group=re.fullmatch(r'Move (?:this character|him|her|them) and (up to 1|one) of your other characters to (the same|that) location for free\.(?: (If you do, )?[Tt]he other character (gets? .+? this turn)\.)?',body)
    if group:
        changes=continuous_changes(group[4].removesuffix(' this turn')) if group[4] else {'changes':{},'keywords':{}}
        if changes is None:
            return None
        return effect('action',[{'op':'move_group','optional_other':group[1]=='up to 1','location_reference':'event' if group[2]=='that' else None,
                                'other_modifiers':changes,'other_requires_complete':bool(group[3])}],optional)
    m=re.fullmatch(r'Move chosen character from here to another location for free\.(?: If you do, (.+))?',body)
    if m:
        child=compile_effect({'type':'action','effect':m[1]}) if m[1] else None
        if m[1] and (not child or child.get('alternative') or child.get('condition') or child.get('cost')):
            return None
        rewards=[{'op':'optional','operations':child['operations']}] if child and child['optional'] else child['operations'] if child else []
        return effect('action',[{'op':'move_from_here','reward_operations':rewards}],optional)
    m=re.fullmatch(r'(.+? for free\.) (?:If you do, (.+)|Then, draw cards equal to that location\x27s ◊\.)',body)
    if m:
        first=compile_movement({'type':'action','effect':m[1]})
        if first and len(first['operations'])==1 and first['operations'][0]['op']=='move_free':
            op=first['operations'][0]
            if m[2]:
                child=compile_effect({'type':'action','effect':m[2]})
                if not child or child.get('alternative') or child.get('condition') or child.get('cost'):
                    return None
                op['reward_operations']=[{'op':'optional','operations':child['operations']}] if child['optional'] else child['operations']
            else:
                op['draw_location_lore']=True
            return effect('action',[op],optional)
    m=re.fullmatch(r'Move (.+?) to (?:a (?:(.+?) )?location|one of your locations|that location|this location|the location|another location) for free\.',body)
    if m and (target:=_character_selector(m[1])):
        if m[2] and m[2] not in CLASSIFICATIONS:
            return None
        if target.get('side')=='opponent':
            return None
        target['side']='own' # CR4.7.1 also limits an unqualified character choice.
        return effect('action',[{'op':'move_free','character_selector':target,'chosen_character':m[1].startswith('chosen '),'location_filter':{'classification':m[2]} if m[2] else {},
                                'different_location':'to another location' in body,
                                'location_reference':'event' if 'that location' in body or 'the location' in body else 'source' if 'this location' in body else None}],optional)
    if text=='this character may move there for free.':
        return effect('action',[{'op':'move_free','character_selector':selector('this character'),'location_reference':'event','location_filter':{}}],True)
    if body=="Draw cards equal to that location's ◊.":
        return effect('action',[{'op':'move_draw_location'}],optional)
    return None


class MovementMixin:
    def _movement_locations(self,s,owner,op,source,context):
        choices=[b.uid for b in s.players[owner].board if self.cards[b.card]['type']=='Location'
                 and self._pr_definition_matches(b.card,op.get('location_filter',{}),b,s)]
        if op.get('location_reference'):
            event=context.get('event',{})
            fixed=source if op['location_reference']=='source' else event.get('location') or event.get('event_uid')
            choices=[uid for uid in choices if uid==fixed]
        return choices

    def start_movement(self,s,op,remaining,owner,source,context,target):
        kind=op['op']
        if kind=='move_draw_location':
            event=context.get('event',{})
            moved=context.get('moved_location')
            uid=moved or event.get('location') or event.get('source_location')
            _,location=self.find(s,uid)
            if location:
                amount=self.stat(location,'lore',s)
            elif moved is not None:
                # Touch the Sky: "Move a character of yours to a location for free. Then, draw cards
                # equal to that location's ◊." A moved-to location that has left play counts its
                # last known ◊ (6.7.7): 'moved_location_lore', kept by `_movement_complete` as the
                # move completes and updated by engine.py `_remember_departure` as the location
                # leaves. This read the event's 'location_lore', which `_remember_departure` fills
                # only for an event's location, never for a moved-to one, so it drew 0 (D13 item 9;
                # Rust lab_exec.rs MoveDrawLocation reads `note_departed`'s snapshot). Touch the
                # Sky's draw follows its move at once, so no Core game reaches this; a move that
                # kept no ◊ stops here rather than drawing a wrong number.
                if 'moved_location_lore' not in context:
                    raise RuntimeError('D13: the moved-to location of a move_draw_location has left play and no last-known ◊ was kept (6.7.7)')
                amount=context['moved_location_lore']
            else:
                amount=event.get('location_lore',0)
            if uid is not None:
                self._draw(s.players[owner],max(0,amount),s,owner)
            return False
        locations=self._movement_locations(s,owner,op,source,context)
        if kind=='move_many':
            if not locations:
                context['success']=False
                return False
            pool=[b.uid for b in s.players[owner].board if self.cards[b.card]['type']=='Character' and not self.restricted(s,b,'move')]
            self._suspend(s,'move_many_character',owner,source,remaining,context,operation=op,locations=locations,pool=pool,characters=[])
            if not pool or not op['maximum']:
                s.selection['kind']='move_many_location'
            return True
        if kind=='move_group':
            if not locations:
                context['success']=False
                return False
            # "Him" is the ability's own card (`own_card`, B29); "one of your other characters" is
            # any other character of yours.
            live=self.own_card(s,source,context.get('event',{}))
            pool=[b.uid for b in s.players[owner].board if (live is None or b.uid!=live.uid) and self.cards[b.card]['type']=='Character' and not self.restricted(s,b,'move')]
            self._suspend(s,'move_group_other' if pool else 'move_group_location',owner,source,remaining,context,operation=op,locations=locations,pool=pool,other=None)
            # "move him and one of your other characters": he is chosen to move as well (4.7.3.1).
            if live and not self.restricted(s,live,'move'):
                self.record_move_choice(s,s.selection,live.uid)
            if not pool and op.get('location_reference'):
                q=s.selection;s.selection=None
                self.record_move_choice(s,q,locations[0])
                self._movement_complete(s,q,locations[0])
            return True
        if kind=='move_from_here':
            pool=[b.uid for b in s.players[owner].board if self.cards[b.card]['type']=='Character'
                  and b.location==source and not self.restricted(s,b,'move')]
            pool=self.filter_required_targets(s,pool,owner)
            locations=[uid for uid in locations if uid!=source]
            if not pool or not locations:
                context['success']=False
                return False
            self._suspend(s,'move_from_here_character',owner,source,remaining,context,operation=op,pool=pool,locations=locations)
            return True
        pool=[uid for uid in self.targets(s,op['character_selector'],owner,source,chosen=op.get('chosen_character',False),required=False)
              if not self.restricted(s,self.find(s,uid)[1],'move')]
        if op.get('chosen_character'):
            pool=self.filter_required_targets(s,pool,owner)
        if op['character_selector'].get('self'):
            live=self.own_card(s,source,context.get('event',{}))
            pool=[uid for uid in pool if live and uid==live.uid]
        if not pool:
            context['success']=False
            return False
        if not op['character_selector'].get('self'):
            self._suspend(s,'move_character',owner,source,remaining,context,operation=op,pool=pool,locations=locations)
            return True
        target=self.find(s,pool[0])[1]
        if op.get('different_location'):
            locations=[uid for uid in locations if uid!=target.location]
        if not locations:
            context['success']=False
            return False
        self._suspend(s,'move_location',owner,source,remaining,context,operation=op,character=target.uid,locations=locations)
        # "move him to a location": the character is chosen to move all the same (4.7.3.1).
        self.record_move_choice(s,s.selection,target.uid)
        if op.get('location_reference'):
            q=s.selection;s.selection=None
            self.record_move_choice(s,q,locations[0])
            self._movement_complete(s,q,locations[0])
        return True

    def movement_choices(self,s):
        q=s.selection;kind=q['kind']
        if kind in {'move_location','move_group_location','move_many_location'}:
            return [{'kind':'vm_move_location','target':uid} for uid in q['locations']]
        if kind in {'move_character','move_from_here_character','move_group_other'}:
            actions=[{'kind':'vm_move_character','target':uid} for uid in q['pool']]
            if kind=='move_group_other' and q['operation']['optional_other']:
                actions.append({'kind':'vm_move_skip_other'})
            return actions
        if kind=='move_many_character':
            return [{'kind':'vm_move_character','target':uid} for uid in q['pool'] if uid not in q['characters']]+[{'kind':'vm_move_finish'}]
        raise RuntimeError('Unknown movement selection: '+kind)

    def _movement_complete(self,s,q,location_uid,other_uid=None):
        owner,source,context,op=q['owner'],q['source'],q['context'],q['operation']
        _,location=self.find(s,location_uid)
        required=([source]+([other_uid] if other_uid is not None else []) if op['op']=='move_group'
                  else q['characters'] if op['op']=='move_many' else [q['character']])
        complete=bool(location)
        if op['op']=='move_group' and not op['optional_other'] and other_uid is None:
            complete=False
        moved=[]
        for index,uid in enumerate(required):
            seat,b=self.find(s,uid)
            if op['op']=='move_group' and index==0 and not self.own_card(s,source,context.get('event',{})):
                b=None
            if not b or seat!=owner or self.cards[b.card]['type']!='Character' or self.restricted(s,b,'move') or b.location==location_uid:
                complete=False
                continue
            if location:
                b.location=location_uid
                moved.append((seat,b))
        # No triggered effect or game-state check runs between these assignments.
        for seat,b in moved:
            self._emit(s,'moved',seat,b,location=location_uid)
        context.update(success=complete,moved_location=location_uid)
        if location:
            context['moved_location_lore']=self.stat(location,'lore',s)
            if op.get('location_modifiers'):
                self.add_timed(s,owner,location,{'duration':op['location_duration'],**op['location_modifiers']})
        _,other=self.find(s,other_uid)
        if other and (complete or not op.get('other_requires_complete')):
            modifiers=op.get('other_modifiers',{})
            if modifiers.get('changes') or modifiers.get('keywords'):
                self.add_timed(s,owner,other,{'duration':'this_turn',**modifiers})
        operations=q['remaining']
        if complete and op.get('reward_operations'):
            operations=[{'op':'effect_block','operations':op['reward_operations']}]+operations
        if location and op.get('draw_location_lore'):
            self._draw(s.players[owner],max(0,self.stat(location,'lore',s)),s,owner)
        self._run_program(s,operations,owner,source,context)

    def record_move_choice(self,s,q,uid):
        """A move chooses the character or characters that move and the location they move to,
        whether a turn action or an effect moves them and whatever words the effect uses (4.7.1:
        "A player can choose only their characters to move. A player can choose only their
        locations to move characters to"; 4.7.3.1: "the player chooses one of their characters and
        one of their locations"; 4.7.4: "the chosen character moves to the chosen location"). So
        Hyperia City Express's "Move a character of yours to a location", The Game's Afoot!'s
        "Move up to 2 of your characters to the same location" and Tuk Tuk - Lively Partner's
        "move him and one of your other characters" choose each character and the location, and a
        location or character the effect names ("that location", "him") is chosen as well. Tod -
        Knows All the Tricks moved by an item's ability or an action is chosen for it."""
        self.record_chosen(s,q['player'],uid,q['source'],q['context'],choice=True)

    def resume_movement(self,s,action,q):
        kind=q['kind'];owner,source=q['owner'],q['source']
        if kind=='move_many_character':
            if action['kind']=='vm_move_finish':
                q['kind']='move_many_location'
            else:
                self.record_move_choice(s,q,action['target'])
                q['characters'].append(action['target'])
                if len(q['characters'])==min(len(q['pool']),q['operation']['maximum']):
                    q['kind']='move_many_location'
            s.selection=q
            return
        if kind=='move_many_location':
            self.record_move_choice(s,q,action['target'])
            self._movement_complete(s,q,action['target'])
            return
        if kind=='move_group_location':
            self.record_move_choice(s,q,action['target'])
            self._movement_complete(s,q,action['target'],q.get('other'))
            return
        if kind=='move_group_other':
            q['other']=action.get('target')
            if q['other'] is not None:
                self.record_move_choice(s,q,q['other'])
            if q['operation'].get('location_reference'):
                self.record_move_choice(s,q,q['locations'][0])
                self._movement_complete(s,q,q['locations'][0],q['other'])
            else:
                q['kind']='move_group_location';s.selection=q
            return
        if kind in {'move_character','move_from_here_character'}:
            self.record_move_choice(s,q,action['target'])
            q.update(kind='move_location',character=action['target'])
            if q['operation'].get('different_location'):
                _,character=self.find(s,action['target'])
                q['locations']=[uid for uid in q['locations'] if uid!=character.location]
            if not q['locations']:
                q['context']['success']=False
                self._run_program(s,q['remaining'],q['owner'],q['source'],q['context'])
                return
            if q['operation'].get('location_reference'):
                self.record_move_choice(s,q,q['locations'][0])
                self._movement_complete(s,q,q['locations'][0])
                return
            s.selection=q
            return
        self.record_move_choice(s,q,action['target'])
        self._movement_complete(s,q,action['target'])
