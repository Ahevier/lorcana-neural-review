"""Explicit alternative play permissions; normal costs remain normal costs.

Rules 4.3.2/4.3.6: determine total cost in the origin zone, pay it, then play.
Rules 6.1.7/6.7.8: an instruction to play for free offers no Shift substitution.
Permissions to play from another zone retain all ordinary alternate-cost choices.
"""
from copy import deepcopy
from itertools import combinations
import re

import lab
from card_identity import discard_stay,same_stay

PLAY_OPERATORS={'playrule_permission','playrule_top','playrule_instruction'}


def compile_play_rule(a):
    import rules_catalog as rc
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    text=text[:1].upper()+text[1:]
    discarded=re.fullmatch(r'During your turn, when you discard this card, you may play (?:this character|it) from your discard\.',text)
    if a.get('type') in {'triggered','action'} and discarded:
        program=rc.effect('event',[{'op':'playrule_instruction','zone':'discard','filter':{},'free':False,
                                   'allow_play':True,'allow_shift':True,'instance_event_field':'source_instance'}],True)
        program['listen']={'events':['discarded'],'side':'own','during':'own','self':True,'in_discard':True}
        return program
    if a.get('type')=='triggered' and text=='During your turn, whenever you discard a character card, you may play that character from your discard.':
        program=rc.effect('event',[{'op':'playrule_instruction','zone':'discard','filter':{'type':'Character'},'free':False,
                                   'allow_play':True,'allow_shift':True,'instance_event_field':'event_instance'}],True)
        program['listen']={'events':['discarded'],'side':'own','during':'own','filter':{'type':'Character'}}
        return program
    entered=re.fullmatch(r'When this card is put into your discard from your deck, if (.+?), you may play this card from your discard for free\.',text)
    if a.get('type')=='triggered' and entered and (predicate:=rc.condition(entered[1])):
        program=rc.effect('event',[{'op':'playrule_instruction','zone':'discard','filter':{},'free':True,
                                   'allow_play':True,'instance_event_field':'source_instance'}],True)
        program.update(listen={'events':['discard_entered'],'side':'own','self':True,'in_discard':True,'origin_zone':'deck'},condition=predicate)
        return program
    # An Action can also have an explicitly out-of-play triggered ability. Its
    # generated Action program and its subscription are independent programs.
    compound=re.fullmatch(r'(.+?\.) (During your turn, when you discard this card, you may play it from your discard\.)',text)
    if a.get('type')=='action' and compound:
        first=rc.compile_effect({'type':'action','effect':compound[1]})
        second=compile_play_rule({'type':'triggered','effect':compound[2]})
        if first and first.get('trigger')=='action' and second:
            return {'multiple_effects':[first,second]}
    if a.get('type')=='static':
        match=re.fullmatch(r'If (.+?), you (?:may|can) play this (?:card|character|item|action) for free\.',text)
        if match and (predicate:=rc.condition(match[1])):
            return {'static':'play_rule','rule':'self_free','condition':predicate}
        if re.fullmatch(r'You (?:may|can) play this (?:card|character|item|action) for free\.',text):
            return {'static':'play_rule','rule':'self_free'}
        match=re.fullmatch(r'You may put (\d+) character cards from your discard on the bottom of your deck in any order to shift this character for free\.',text)
        if match and int(match[1])>0:
            return {'static':'play_rule','rule':'self_shift_free_cost','bottom_filter':{'type':'Character'},'count':int(match[1])}
        match=re.fullmatch(r'You may put (an? .+?) from your discard on the bottom of your deck to play this character for free\.',text)
        if match and (predicate:=rc.card_filter(match[1])) is not None:
            return {'static':'play_rule','rule':'self_free_cost','bottom_filter':predicate}
        if text=='While this character is exerted, you may play characters from your discard. If you do, they enter play exerted.':
            return {'static':'play_rule','rule':'zone_permission','zone':'discard','filter':{'type':'Character'},
                    'condition':{'kind':'source_exerted'},'forced_exerted':True}
        if text=='You may play characters from your discard. If you do, they enter play exerted.':
            return {'static':'play_rule','rule':'zone_permission','zone':'discard','filter':{'type':'Character'},'forced_exerted':True}
        return None
    if a.get('type')!='action':
        return None
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    match=re.fullmatch(r'[Pp]lay a location from your hand or discard with cost (\d+) or less for free\.',body)
    if match:
        return rc.effect('action',[{'op':'playrule_instruction','zones':['hand','discard'],
                                    'filter':{'type':'Location','max_cost':int(match[1])},'free':True,'allow_play':True}],optional)
    if text=='If you discarded a location card this way, you may play it from your discard for free.':
        return rc.effect('action',[{'op':'playrule_instruction','zone':'discard','filter':{'type':'Location'},
                                    'free':True,'allow_play':True,'instances_context_field':'discarded_cards'}],True)
    if text=='If any of the cards that were under them are character cards, you may play those characters from your discard for free.':
        return rc.effect('action',[{'op':'playrule_instruction','zone':'discard','filter':{'type':'Character'},
                                    'free':True,'allow_play':True,'instances_event_field':'under_instances','play_all':True}],True)
    if text in {'That player may play a character from their discard for free.','Their player may play a character from their discard for free.'}:
        return rc.effect('action',[{'op':'playrule_instruction','zone':'discard','filter':{'type':'Character'},
                                    'free':True,'allow_play':True,'recipient':'target_owner','optional_play':True}])
    if text=='Their player may reveal the top card of their deck. If that card is a character or item card, they may play it for free. Otherwise, they put it on the bottom of their deck.':
        return rc.effect('action',[{'op':'playrule_top','recipient':'target_owner','optional_reveal':True,
                                    'filter':{'any_of':[{'type':'Character'},{'type':'Item'}]},'free':True,'decline_destination':'bottom'}])
    if body[:1].upper()+body[1:]=="Play a character with cost 5 or less for free. They gain Rush. At the end of your turn, banish them.":
        return rc.effect('action',[{'op':'playrule_instruction','zone':'hand','filter':{'type':'Character','max_cost':5},
                                    'free':True,'allow_play':True,'after_play':'rush_end_banish'}],optional)
    if text=='Play a location from your hand or discard for free. If a character sang this song, you may move them to that location for free.':
        return rc.effect('action',[{'op':'playrule_instruction','zones':['hand','discard'],'filter':{'type':'Location'},
                                    'free':True,'allow_play':True,'after_play':'singers_move'}])
    if body[:1].upper()+body[1:]=="Play a song with cost equal to or less than the exerted character's cost for free.":
        return rc.effect('action',[{'op':'playrule_instruction','zone':'hand','filter':{'type':'Action','classification':'Song'},
                                    'free':True,'allow_play':True,'target_max_cost':0}],optional)
    if body[:1].upper()+body[1:]=='Play a character with the same name as that character for free.':
        return rc.effect('action',[{'op':'playrule_instruction','zone':'hand','filter':{'type':'Character'},
                                    'free':True,'allow_play':True,'target_names':True}],optional)
    match=re.fullmatch(r'[Pp]lay a character with cost up to (\d+) more than the banished character for free\.',body)
    if match:
        return rc.effect('action',[{'op':'playrule_instruction','zone':'hand','filter':{'type':'Character'},
                                    'free':True,'allow_play':True,'cost_card_max_cost':int(match[1])}],optional)
    match=re.fullmatch(r'If that character is named (.+?), you may play (?:him|her|them) for free\.',text)
    if match and match[1] in rc.CARD_NAMES:
        return rc.effect('action',[{'op':'playrule_instruction','zone':'hand','filter':{'type':'Character','names':[match[1]]},
                                    'free':True,'allow_play':True,'instance_context_field':'recovered_instance'}],True)
    if text=='Reveal the top card of your deck. You may play it as if it were in your hand. Otherwise, put it in your discard.':
        return rc.effect('action',[{'op':'playrule_top'}])
    if text=='You may reveal the top card of your deck. If you do, you may play it. Otherwise, put it into your discard.':
        # Dash Parr - Super Fast: the "may" is the reveal's alone (6.1.4, 6.2.5), not the ability's.
        # Revealed, the card may be played (a declined play takes "Otherwise", decision 6). Not
        # revealed, "If you do" is false (6.1.5.1) and "Otherwise" still puts the top card into the
        # discard: the declined `optional`'s `else`.
        return rc.effect('action',[{'op':'optional','operations':[{'op':'playrule_top'}],
                                    'else':[{'op':'zone_mill','amount':1}]}])
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    match=re.fullmatch(r'[Pp]lay (an? .+?) from your discard for free, then put (?:it|that action card) on the bottom of your deck instead of into your discard\.',body)
    if match and (predicate:=rc.card_filter(rc.card_subject(match[1]))) is not None and predicate.get('type')=='Action':
        return rc.effect('action',[{'op':'playrule_instruction','zone':'discard','filter':predicate,'free':True,
                                    'allow_play':True,'cleanup_bottom':True}],optional)
    match=re.fullmatch(r'[Ss]hift (an? .+?) from your discard for free\.',body)
    if match and (predicate:=rc.card_filter(rc.card_subject(match[1]))) is not None and predicate.get('type')=='Character':
        return rc.effect('action',[{'op':'playrule_instruction','zone':'discard','filter':predicate,'free':True,
                                    'allow_shift':True}],optional)
    match=re.fullmatch(r'[Pp]lay or shift (an? .+?) for free\.',body)
    if match and (predicate:=rc.card_filter(rc.card_subject(match[1]))) is not None and predicate.get('type')=='Character':
        return rc.effect('action',[{'op':'playrule_instruction','zone':'hand','filter':predicate,'free':True,
                                    'allow_play':True,'allow_shift':True}],optional)
    if text=='For the rest of this turn, you may play characters from your discard. If you do, they enter play exerted and you can\'t play characters with the same name as characters you played this way this turn.':
        return rc.effect('action',[{'op':'playrule_permission','zone':'discard','filter':{'type':'Character'},
                                    'forced_exerted':True,'name_lock':True}])
    if text=='This turn, you may play characters from under this item.':
        return rc.effect('action',[{'op':'playrule_permission','zone':'under','filter':{'type':'Character'}}])
    return None


class PlayMixin:
    def start_play_rule(self,s,op,remaining,owner,source,context):
        if op['op'] in {'playrule_top','playrule_instruction'}:
            player=context.get(op['recipient']) if op.get('recipient') else owner
            if player is None:
                context['success']=False
                return False
            if op['op']=='playrule_top':
                if not s.players[player].deck:
                    context['success']=False
                    return False
                if op.get('optional_reveal'):
                    self._suspend(s,'playrule_reveal_optional',owner,source,remaining,context,operation=deepcopy(op))
                else:
                    cid=s.players[player].deck[0]
                    s.public_events.append({'event':'reveal','player':player,'card':cid})
                    self._suspend(s,'playrule_top',owner,source,remaining,context,operation=deepcopy(op),card_instance=cid.instance)
            else:
                op=deepcopy(op)
                if 'target_max_cost' in op or op.get('target_names'):
                    cid=context.get('target_card')
                    if cid is None:
                        context['success']=False
                        return False
                    if op.get('target_names'):
                        from cost_patterns import printed_names
                        op['filter']['names']=sorted(printed_names(self.cards[cid]))
                    if 'target_max_cost' in op:
                        op['filter']['max_cost']=self.cards[cid]['cost']+op['target_max_cost']
                if 'cost_card_max_cost' in op:
                    cid=context.get('event',{}).get('banished_cost_card')
                    if cid is None:
                        context['success']=False
                        return False
                    op['filter']['max_cost']=self.cards[cid]['cost']+op['cost_card_max_cost']
                # A card named in a discard ("that character", "those characters", "this card")
                # is the card in the stay its reference recorded: one that left the discard and came
                # back is a new card, not offered (7.1.6, 6.1.11.1; card_identity.same_stay).
                in_discard=op.get('zone')=='discard' and not op.get('zones')
                if op.get('instance_event_field') or op.get('instance_context_field'):
                    field=op.get('instance_context_field') or op['instance_event_field']
                    facts=context if op.get('instance_context_field') else context.get('event',{})
                    op['exact_instance']=facts.get(field)
                    if op['exact_instance'] is None:
                        context['success']=False
                        return False
                    stay=facts.get(field[:-len('instance')]+'stay') if field.endswith('_instance') else None
                    if in_discard and stay is not None:
                        op['exact_stay']=stay
                if op.get('instances_context_field') or op.get('instances_event_field'):
                    values=(context.get(op['instances_context_field'],[]) if op.get('instances_context_field')
                            else context.get('event',{}).get(op['instances_event_field'],[]))
                    op['exact_instances']=[getattr(value,'instance',value) for value in values]
                    if in_discard:
                        # Instances an event recorded (Sulley & Boo's "cards that were under them")
                        # carry their stays beside them; cards this resolving effect just put into
                        # the discard (Tiana - Party Hostess) are in the stay they have now.
                        recorded={}
                        field=op.get('instances_event_field') or ''
                        if not op.get('instances_context_field') and field.endswith('_instances'):
                            name=field[:-len('instances')]+'stays'
                            recorded={instance:stay for instance,stay in context.get('event',{}).get(name,[])}
                        op['exact_stays']=[[getattr(value,'instance',value),
                                            discard_stay(s,value) if hasattr(value,'instance') else recorded.get(value)]
                                           for value in values]
                choices=self._instruction_choices(s,player,op)
                if not choices:
                    context['success']=False
                    return False
                self._suspend(s,'playrule_instruction',owner,source,remaining,context,operation=deepcopy(op))
            s.selection.update(player=player,play_owner=player)
            return True
        if op['op']!='playrule_permission':
            raise RuntimeError('Unknown play-permission operation.')
        source_instance=None
        if op['zone']=='under':
            _,b=self.find(s,source)
            if b is None:
                context['success']=False
                return False
            source_instance=b.card.instance
        token=s.next_group; s.next_group+=1
        s.timed.append({'target':None,'owner':owner,'play_permission':True,'permission_id':token,
                        'zone':op['zone'],'filter':op['filter'],'forced_exerted':op.get('forced_exerted',False),
                        'name_lock':op.get('name_lock',False),'used_names':[],
                        'source':source,'source_instance':source_instance,
                        'expires_phase':'end','expires_turn':s.turn})
        return False

    def play_rule_choices(self,s):
        q=s.selection;owner=q.get('play_owner',q['owner'])
        if q['kind']=='playrule_reveal_optional':
            return [{'kind':'vm_playrule','reveal':value} for value in (False,True)]
        if q['kind']=='playrule_shift_bottom_cost':
            return [{'kind':'vm_playrule','index':index} for index,cid in enumerate(s.players[owner].discard)
                    if cid.instance!=q['card_instance'] and self.card_matches(cid,q['filter'])]
        if q['kind']=='playrule_top':
            op=q['operation'];free=op.get('free',False)
            choices=self._instruction_choices(s,owner,{'zone':'deck','filter':op.get('filter',{}),'allow_play':True,'allow_shift':not free,'free':free,'top_only':True})
            return [{'kind':'vm_playrule','decline':True}]+[{'kind':'vm_playrule',**choice} for choice in choices]
        if q['kind']=='playrule_instruction':
            choices=[{'kind':'vm_playrule',**choice} for choice in self._instruction_choices(s,owner,q['operation'])]
            return ([{'kind':'vm_playrule','decline_play':True}]+choices) if q['operation'].get('optional_play') else choices
        if q['kind']=='playrule_singer_move':
            return [{'kind':'vm_playrule','move':False},{'kind':'vm_playrule','move':True}]
        raise RuntimeError('Unknown play-rule selection.')

    def resume_play_rule(self,s,action,q):
        owner,source,context=q['owner'],q['source'],q['context']
        player=q.get('play_owner',owner)
        if q['kind']=='playrule_shift_bottom_cost':
            cid=s.players[owner].discard.pop(action['index'])
            s.players[owner].deck.append(cid)
            q['bottom_cards'].append(cid)
            self._emit(s,'discard_left',owner,card=cid)
            if len(q['bottom_cards'])<q['count']:
                s.selection=q
                return
            s.public_events.append({'event':'known_bottom_order','player':owner,'cards':list(q['bottom_cards'])})
            announced=q['action']
            origin=(self.find(s,announced['source_under'])[1].under if q['zone']=='under' else getattr(s.players[owner],q['zone']))
            announced['index']=next(index for index,entry in enumerate(origin)
                if (entry['card'] if q['zone']=='under' else entry).instance==q['card_instance'])
            if announced['shift_method']=='shift':
                self.perform_standard_shift(s,announced,zone=q['zone'],source_under=announced.get('source_under'),
                                            free=True,owner=owner,prepared=True,deferred=q['deferred'],forced_exerted=q['forced_exerted'])
            else:
                self.perform_variant_shift(s,announced,zone=q['zone'],source_under=announced.get('source_under'),
                                           free=True,owner=owner,prepared=True,deferred=q['deferred'],forced_exerted=q['forced_exerted'])
            if q.get('name_lock'):
                row=self._play_rule_permission(s,announced,owner)
                row['used_names']=sorted(set(row['used_names'])|set(self.cards[q['announced_card']].get('names',[])))
            context['success']=True
            self._run_program(s,q['remaining'],owner,source,context)
            return
        if q['kind']=='playrule_reveal_optional':
            cid=s.players[player].deck[0]
            if action['reveal']:
                s.public_events.append({'event':'reveal','player':player,'card':cid})
            # Declined, nothing is revealed (6.1.4), but that "may" is its own sentence's only: the
            # others resolve as normal (6.1.4, 6.2.5). Fairy Godmother - Magical Benefactor's "If
            # that card is a character or item card, they may play it for free. Otherwise, they put
            # it on the bottom of their deck." still checks the top card and plays or moves it.
            q.update(kind='playrule_top',card_instance=cid.instance)
            if not action['reveal']:
                # Not revealed, the card is shown to no other player (6.1.14.1), but those sentences
                # direct its player to check it and to play it or put it on the bottom, so that player
                # looks at it (7.1.3); nothing directs the other player to. `public` False is
                # reveal_rules.py's mark for such a private choice (`reveal_top_choice`), and
                # resolution.py `selection_observation` shows the card to its player alone. Accepted,
                # the reveal event above shows it to everyone, as before.
                q['public']=False
            s.selection=q
            return
        if q['kind']=='playrule_singer_move':
            _,singer=self.find(s,q['singer'])
            _,location=self.find(s,q['location'])
            if action['move'] and singer and location and not self.restricted(s,singer,'move') and singer.location!=location.uid:
                # A move chooses its character and its location, whatever the effect's words ("them",
                # "that location"): 4.7.1 "A player can choose only their characters to move. A player
                # can choose only their locations to move characters to"; 4.7.3.1; 4.7.4;
                # docs/RULES-DECISIONS.md section 17. Recorded as every other move records them
                # (`record_move_choice`): the character, then the location. Tod - Knows All the Tricks
                # moved by People Gonna Come Here is chosen for an action.
                self.record_move_choice(s,q,singer.uid)
                self.record_move_choice(s,q,location.uid)
                singer.location=location.uid
                self._emit(s,'moved',owner,singer,location=location.uid)
            if self._offer_singer_move(s,q['singers'],q['location'],q['remaining'],owner,source,context):
                return
            self._run_program(s,q['remaining'],owner,source,context)
            return
        if action.get('decline_play'):
            context['success']=False
        elif action.get('decline'):
            cid=s.players[player].deck.pop(0)
            if q['operation'].get('decline_destination')=='bottom':
                s.players[player].deck.append(cid)
            else:
                self._to_discard(s,player,[cid],'deck')
            context['success']=False
        else:
            op=q['operation']
            if q['kind']=='playrule_top':
                op={'zone':'deck','free':op.get('free',False)}
            chosen_zone=action.get('zone') or op['zone']
            chosen_card=getattr(s.players[player],chosen_zone)[action['index']]
            if action['method']=='shift_bottom_cost':
                row=self.cards[chosen_card]['statics'][action['shift_rule_index']]
                self._begin_shift_bottom_cost(s,player,chosen_card,chosen_zone,action,row,q['remaining'],source,context,deferred=True)
                return
            played=self._perform_instruction(s,player,op,action)
            context['success']=True
            if op.get('play_all'):
                op['exact_instances']=[value for value in op['exact_instances'] if value!=chosen_card.instance]
                if self._instruction_choices(s,player,op):
                    s.selection=q
                    return
            if played and op.get('after_play')=='rush_end_banish':
                if not self.rule_restricted(s,played,'gain_Rush'):
                    played.granted['Rush']=1
                import rules_catalog as rc
                from floating import compile_floating
                delayed=compile_floating({'type':'action','effect':'At the end of your turn, banish them.'})
                self.spawn_trigger(s,delayed['operations'][0],owner,source,{**context,'target':played.uid})
            if played and op.get('after_play')=='singers_move':
                singers=context.get('event',{}).get('song_singers',[])
                if self._offer_singer_move(s,singers,played.uid,q['remaining'],owner,source,context):
                    return
        self._run_program(s,q['remaining'],owner,source,context)

    def _offer_singer_move(self,s,singers,location,remaining,owner,source,context):
        singers=list(singers)
        while singers:
            uid=singers.pop(0);seat,b=self.find(s,uid)
            if b and seat==owner and not self.restricted(s,b,'move') and b.location!=location:
                self._suspend(s,'playrule_singer_move',owner,source,remaining,context,singer=uid,singers=singers,location=location)
                return True
        return False

    def _instruction_songs(self,s,owner,card):
        if not card.get('song'):
            return []
        singers=[b for b in s.players[owner].board if self.cards[b.card]['type']=='Character'
                 and b.ready and b.dry and not self.restricted(s,b,'sing')]
        options=[{'method':'sing','singers':[b.uid],'together':False} for b in singers
                 if not self.restricted(s,b,'sing_alone') and self.singing_value(s,b)>=card['cost']]
        needed=card['keywords'].get('Sing Together')
        if needed is not None:
            for count in range(1,len(singers)+1):
                for group in combinations(singers,count):
                    if sum(self.singing_value(s,b) for b in group)>=needed:
                        options.append({'method':'sing','singers':[b.uid for b in group],'together':True})
        return options

    def _instruction_choices(self,s,owner,op):
        """All allowed costs in the actual origin; no temporary hand transfer."""
        p=s.players[owner];result=[]
        if op.get('zones'):
            for zone in op['zones']:
                result.extend({**choice,'zone':zone} for choice in self._instruction_choices(s,owner,{**op,'zones':None,'zone':zone}))
            return result
        cards=list(enumerate(getattr(p,op['zone'])))
        if op.get('top_only'):
            cards=cards[:1]
        for index,cid in cards:
            card=self.cards[cid]
            if op.get('exact_instance') is not None and not same_stay(cid,op['exact_instance'],op.get('exact_stay')):
                continue
            if 'exact_instances' in op and cid.instance not in op['exact_instances']:
                continue
            # The named cards' discard stays (7.1.6, 6.1.11.1): a card back in the discard is a new card.
            if op.get('exact_stays') is not None and not any(same_stay(cid,instance,stay) for instance,stay in op['exact_stays']):
                continue
            if not self.card_matches(cid,op['filter']) or not self.rule_can_play(s,owner,cid):
                continue
            options=self.entry_choice_options(card)
            common={'index':index}
            if op.get('allow_play'):
                if op['free']:
                    result.extend({**common,'method':'free','exerted':exerted} for exerted in options)
                else:
                    for payment in self.payments(p,self.play_cost(s,card)):
                        result.extend({**common,'method':'paid','exerted':exerted,**payment} for exerted in options)
                    result.extend({**common,**choice,'exerted':False} for choice in self._instruction_songs(s,owner,card))
                    result.extend({**common,**choice} for choice in self._card_self_free_options(s,owner,cid,options))
            if not op.get('allow_shift') or card['type']!='Character':
                continue
            if not op['free']:
                for rule_index,row in enumerate(card.get('statics',[])):
                    if row.get('static')!='play_rule' or row['rule']!='self_shift_free_cost':
                        continue
                    if sum(c.instance!=cid.instance and self.card_matches(c,row['bottom_filter']) for c in p.discard)<row['count']:
                        continue
                    if row.get('condition') and not self.condition_holds(s,row['condition'],owner,None):
                        continue
                    free_options=self._instruction_choices(s,owner,{'zone':op['zone'],'filter':{'type':'Character'},
                        'exact_instance':cid.instance,'allow_shift':True,'free':True})
                    result.extend({**choice,'method':'shift_bottom_cost','shift_method':choice['method'],
                                   'shift_rule_index':rule_index} for choice in free_options)
            mode=self.shift_rule(s,card)
            if mode:
                for base in p.board:
                    if not self.shift_base_matches(s,base,mode['filter']):
                        continue
                    payments=[{}] if op['free'] else self.payments(p,self.play_cost(s,card,True,base.uid))
                    for payment in payments:
                        result.extend({**common,'method':'shift','source':base.uid,'exerted':exerted,**payment} for exerted in options)
            for mode_index,mode in enumerate(card.get('statics',[])):
                if mode['static']!='shift_mode' or mode.get('condition') and not self.condition_holds(s,mode['condition'],owner,None):
                    continue
                required=0 if op['free'] else mode.get('required_drops',0)
                if required>p.ink_drops:
                    continue
                for target in self.variant_shift_targets(s,owner,card,mode):
                    payments=[{}] if op['free'] else self.payments(p,self.variant_shift_cost(s,card,mode,target.get('sources',[target['source']])))
                    for payment in payments:
                        if payment.get('drops',0)+required<=p.ink_drops:
                            result.extend({**common,'method':'shift_variant',**target,'mode':mode_index,
                                           'exerted':exerted,**payment} for exerted in options)
        return result

    def _card_self_free_options(self,s,owner,cid,options):
        result=[]
        for rule_index,row in enumerate(self.cards[cid].get('statics',[])):
            if row.get('static')!='play_rule' or row['rule'] not in {'self_free','self_free_cost'}:
                continue
            if row.get('condition') and not self.condition_holds(s,row['condition'],owner,None):
                continue
            costs=[None] if row['rule']=='self_free' else [i for i,c in enumerate(s.players[owner].discard)
                if c.instance!=cid.instance and self.card_matches(c,row['bottom_filter'])]
            for cost in costs:
                for exerted in options:
                    choice={'method':'free','exerted':exerted,'self_rule':rule_index}
                    if cost is not None:
                        choice['bottom_cost_index']=cost
                    result.append(choice)
        return result

    def _perform_instruction(self,s,owner,op,action):
        p=s.players[owner];zone=action.get('zone') or op['zone'];entries=getattr(p,zone);cid=entries[action['index']]
        if not self.rule_can_play(s,owner,cid):
            raise ValueError('Card is prohibited from being played.')
        method=action['method'];free=op['free']
        if method=='shift':
            self.perform_standard_shift(s,action,zone=zone,free=free,owner=owner,deferred=True)
            return self.find(s,action['source'])[1]
        if method=='shift_variant':
            self.perform_variant_shift(s,action,zone=zone,free=free,owner=owner,deferred=True)
            return self.find(s,action['source'])[1]
        amount=self.play_cost(s,self.cards[cid]) if method=='paid' else 0
        consumed=self.payment_modifiers(s,self.cards[cid],owner=owner)
        self.consume_static_payments(s,owner,self.cards[cid])
        s.timed=[r for r in s.timed if r not in consumed]
        if method=='paid':
            self._spend(s,owner,amount,action)
        if 'bottom_cost_index' in action:
            cost=p.discard.pop(action['bottom_cost_index']);p.deck.append(cost)
            self._emit(s,'discard_left',owner,card=cost)
        if method=='sing':
            singers=[self.find(s,uid)[1] for uid in action['singers']]
            # Exert the entire group before any event observers inspect it.
            for singer in singers:
                singer.ready=False
            for singer in singers:
                self._emit(s,'exerted',owner,singer)
                self._emit(s,'sung',owner,singer,song=cid,together=action['together'])
        origin_index=next(i for i,entry in enumerate(entries) if entry.instance==cid.instance)
        cid=entries.pop(origin_index)
        if zone=='discard':
            self._emit(s,'discard_left',owner,card=cid)
        if op.get('cleanup_bottom'):
            s.timed.append({'target':None,'owner':owner,'cleanup_instance':cid.instance,
                            'expires_phase':'action','expires_turn':s.turn})
        self.enter_played(s,owner,cid,paid=amount,spent_drops=action.get('drops',0),
                          exerted=action.get('exerted',False),deferred=True,entry_choice=bool(action.get('exerted')))
        if method=='sing' and self.cards[cid]['type']=='Action':
            entry=next(row for row in reversed(s.action_queue) if row.get('card') is not None and row['card'].instance==cid.instance)
            entry['source_context']['sang_this_song']=True
            entry['source_context']['song_singers']=list(action['singers'])
        return next((b for b in p.board if b.card.instance==cid.instance),None)

    def route_play_cleanup(self,s,owner,cid,origin_zone):
        """Return True after applying an exact replayed-Action replacement."""
        if origin_zone!='play':
            return False
        row=next((row for row in s.timed if row.get('cleanup_instance')==cid.instance and row['owner']==owner),None)
        if row is None:
            return False
        s.timed.remove(row)
        s.players[owner].deck.append(cid)
        return True

    def _play_permissions(self,s,owner):
        for source in s.players[owner].board:
            for index,row in enumerate(self.cards[source.card].get('statics',[])):
                if row.get('static')!='play_rule' or row['rule']!='zone_permission':
                    continue
                if row.get('condition') and not self.condition_holds(s,row['condition'],owner,source.uid):
                    continue
                yield {'type':'static','source':source.uid,'generation':source.generation,'rule':index},row
        for row in s.timed:
            if row.get('play_permission') and row['owner']==owner:
                yield {'type':'timed','id':row['permission_id']},row

    def _play_under_origin(self,s,row):
        # The Black Cauldron, RISE AND JOIN ME!: "This turn, you may play characters from under this
        # item." "This item" is the card that used the ability, and only while it stays in play: a
        # card that enters another zone from play becomes a new card (7.1.6), so a Cauldron banished
        # and played again the same turn, the same physical card, isn't it. The permission keeps the
        # permanent the ability came from (`source`, as Rust's PlayPerm::source_seq keeps the slot's
        # seq): a card that enters play again gets a fresh uid (`resolve_uid`), while a Shift keeps
        # the uid of the stack it covers, the item still in the Play zone (5.1.1.5, 5.1.1.7), so the
        # permission follows the item in that stack (`find` follows a merged stack). Within it, the
        # item is that physical card (`source_instance`): the top card, or one under it, and cards
        # above the item aren't under it.
        if row.get('source') is None:
            return None,None
        _,b=self.find(s,row['source'])
        if b is None:
            return None,None
        instance=row.get('source_instance')
        if b.card.instance==instance:
            return b,0
        index=next((i for i,u in enumerate(b.under) if u['card'].instance==instance),None)
        if index is not None:
            return b,index+1
        return None,None

    def play_rule_can_play(self,s,owner,cid):
        if self.cards[cid]['type']!='Character':
            return True
        names=set(self.cards[cid].get('names',[self.cards[cid]['base_name']]))
        return not any(row.get('play_permission') and row['owner']==owner and row.get('name_lock')
                       and names.intersection(row['used_names']) for row in s.timed)

    def _play_rule_rows(self,s,owner,row):
        if row['zone']!='under':
            return [(i,c,None) for i,c in enumerate(getattr(s.players[owner],row['zone']))]
        b,start=self._play_under_origin(s,row)
        if b is None:
            return []
        # Facedown cards have no inspectable character identity (5.1.1.10,
        # 8.4.2). Never expose which hidden under-cards happen to be characters.
        return [(i,u['card'],b.uid) for i,u in enumerate(b.under) if i>=start and u['faceup']]

    def extra_play_actions(self,s):
        if s.phase!='main' or s.pending or s.bag or s.selection or s.singing or s.challenge or s.winner is not None:
            return []
        owner=s.active; p=s.players[owner]; result=[]
        for index,cid in enumerate(p.hand):
            card=self.cards[cid]
            if not self.rule_can_play(s,owner,cid):
                continue
            for rule_index,row in enumerate(card.get('statics',[])):
                if row.get('static')!='play_rule' or row['rule'] not in {'self_free','self_free_cost','self_shift_free_cost'}:
                    continue
                if row.get('condition') and not self.condition_holds(s,row['condition'],owner,None):
                    continue
                if row['rule']=='self_shift_free_cost':
                    if sum(c.instance!=cid.instance and self.card_matches(c,row['bottom_filter']) for c in p.discard)<row['count']:
                        continue
                    options=self._instruction_choices(s,owner,{'zone':'hand','filter':{'type':'Character'},'exact_instance':cid.instance,
                                                              'allow_shift':True,'free':True})
                    for option in options:
                        result.append({**option,'kind':'play_rule','permission':{'type':'self','rule':rule_index},
                                       'zone':'hand','method':'shift_bottom_cost','shift_method':option['method']})
                    continue
                costs=[None] if row['rule']=='self_free' else [i for i,c in enumerate(p.discard) if self.card_matches(c,row['bottom_filter'])]
                for cost in costs:
                    for exerted in self.entry_choice_options(card):
                        action={'kind':'play_rule','permission':{'type':'self','rule':rule_index},'zone':'hand',
                                'index':index,'method':'free','exerted':exerted}
                        if cost is not None:
                            action['bottom_cost_index']=cost
                        result.append(action)
        for permission,row in self._play_permissions(s,owner):
            for index,cid,source_under in self._play_rule_rows(s,owner,row):
                card=self.cards[cid]
                if not self.card_matches(cid,row['filter']) or not self.rule_can_play(s,owner,cid):
                    continue
                common={'kind':'play_rule','permission':permission,'zone':row['zone'],'index':index}
                if source_under is not None:
                    common['source_under']=source_under
                options=self.entry_choice_options(card,forced_exerted=row.get('forced_exerted',False))
                for payment in self.payments(p,self.play_cost(s,card)):
                    for exerted in options:
                        result.append({**common,'method':'paid','exerted':exerted,**payment})
                mode=self.shift_rule(s,card)
                if mode is not None:
                    for base in p.board:
                        if not self.shift_base_matches(s,base,mode['filter']):
                            continue
                        for payment in self.payments(p,self.play_cost(s,card,True,base.uid)):
                            for exerted in options:
                                result.append({**common,'method':'shift','source':base.uid,'exerted':exerted,**payment})
                for variant in self.variant_shift_actions(s,index,card):
                    child={k:v for k,v in variant.items() if k not in {'kind','index'}}
                    if child.get('exerted',False) not in options:
                        child['exerted']=options[0]
                    candidate={**common,'method':'shift_variant',**child}
                    if candidate not in result:
                        result.append(candidate)
                # A permission to play from another zone retains the card's own
                # alternate Shift costs as well as its printed ink Shift cost.
                if row['zone']!='under':
                    cost_options=self._instruction_choices(s,owner,{'zone':row['zone'],'filter':row['filter'],
                        'exact_instance':cid.instance,'allow_shift':True,'allow_play':True,'free':False})
                    for option in cost_options:
                        if option['method'] in {'shift_bottom_cost','free'}:
                            candidate={**common,**option}
                            if candidate.get('exerted',False) not in options:
                                candidate['exerted']=options[0]
                            if candidate not in result:
                                result.append(candidate)
                else:
                    result.extend({**common,**choice} for choice in self._card_self_free_options(s,owner,cid,options))
                    for rule_index,rule in enumerate(card.get('statics',[])):
                        if rule.get('static')!='play_rule' or rule['rule']!='self_shift_free_cost':
                            continue
                        if sum(c.instance!=cid.instance and self.card_matches(c,rule['bottom_filter']) for c in p.discard)<rule['count']:
                            continue
                        # Only the origin index differs from an ordinary Shift
                        # option; enumerate bases without fabricating a hand.
                        mode=self.shift_rule(s,card)
                        if mode:
                            for base in p.board:
                                if self.shift_base_matches(s,base,mode['filter']):
                                    result.extend({**common,'method':'shift_bottom_cost','shift_method':'shift',
                                        'shift_rule_index':rule_index,'source':base.uid,'exerted':exerted} for exerted in options)
                        for mode_index,variant in enumerate(card.get('statics',[])):
                            if variant.get('static')!='shift_mode' or variant.get('condition') and not self.condition_holds(s,variant['condition'],owner,None):
                                continue
                            for target in self.variant_shift_targets(s,owner,card,variant):
                                result.extend({**common,'method':'shift_bottom_cost','shift_method':'shift_variant',
                                    'shift_rule_index':rule_index,'mode':mode_index,**target,'exerted':exerted} for exerted in options)
        return result

    def _play_rule_permission(self,s,action,owner):
        descriptor=action['permission']
        if descriptor['type']=='self':
            cid=s.players[owner].hand[action['index']]
            return self.cards[cid]['statics'][descriptor['rule']]
        return next(row for key,row in self._play_permissions(s,owner) if key==descriptor)

    def _begin_shift_bottom_cost(self,s,owner,cid,zone,action,row,remaining,source,context,deferred=False,name_lock=False,forced_exerted=False):
        if action.get('shift_method')=='shift_variant':
            self.shift_action_location(s,owner,action)
        consumed=self.payment_modifiers(s,self.cards[cid],True,owner)
        self.consume_static_payments(s,owner,self.cards[cid])
        s.timed=[r for r in s.timed if r not in consumed]
        self._suspend(s,'playrule_shift_bottom_cost',owner,source,remaining,context,
                      action=deepcopy(action),announced_card=cid,card_instance=cid.instance,zone=zone,
                      filter=deepcopy(row['bottom_filter']),count=row['count'],bottom_cards=[],
                      deferred=deferred,name_lock=name_lock,forced_exerted=forced_exerted)

    def perform_play_rule(self,s,action):
        owner=s.active; p=s.players[owner]
        row=self._play_rule_permission(s,action,owner)
        if action['zone']=='under':
            entries=self.find(s,action['source_under'])[1].under
            cid=entries[action['index']]['card']
        else:
            entries=getattr(p,action['zone']); cid=entries[action['index']]
        if not self.rule_can_play(s,owner,cid):
            raise ValueError('Card is prohibited from being played.')
        method=action['method']
        if method=='shift_bottom_cost':
            rule=self.cards[cid]['statics'][action.get('shift_rule_index',action['permission'].get('rule',0))]
            self._begin_shift_bottom_cost(s,owner,cid,action['zone'],action,rule,[],action['source'],{'event':{}},
                                          name_lock=row.get('name_lock',False),forced_exerted=row.get('forced_exerted',False))
            return
        if method not in {'free','paid','shift','shift_variant'}:
            raise ValueError('Unknown play-permission method: '+str(method))
        if method=='shift':
            self.perform_standard_shift(s,action,zone=action['zone'],forced_exerted=row.get('forced_exerted',False),source_under=action.get('source_under'))
        elif method=='shift_variant':
            self.perform_variant_shift(s,action,zone=action['zone'],forced_exerted=row.get('forced_exerted',False),source_under=action.get('source_under'))
        else:
            amount=0 if method=='free' else self.play_cost(s,self.cards[cid])
            consumed=self.payment_modifiers(s,self.cards[cid],owner=owner)
            self.consume_static_payments(s,owner,self.cards[cid])
            s.timed=[r for r in s.timed if r not in consumed]
            if method=='paid':
                self._spend(s,owner,amount,action)
            if 'bottom_cost_index' in action:
                cost=p.discard.pop(action['bottom_cost_index']); p.deck.append(cost)
                self._emit(s,'discard_left',owner,card=cost)
            origin_index=next(i for i,entry in enumerate(entries)
                if (entry['card'] if action['zone']=='under' else entry).instance==cid.instance)
            entry=entries.pop(origin_index)
            cid=entry['card'] if action['zone']=='under' else entry
            if action['zone']=='discard':
                self._emit(s,'discard_left',owner,card=cid)
            self.enter_played(s,owner,cid,paid=amount,spent_drops=action.get('drops',0),
                              exerted=bool(action['exerted'] or row.get('forced_exerted')),deferred=False,
                              entry_choice=bool(action.get('exerted')))
        if row.get('name_lock'):
            row['used_names']=sorted(set(row['used_names'])|set(self.cards[cid].get('names',[self.cards[cid]['base_name']])))
