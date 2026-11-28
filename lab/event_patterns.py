"""Complete event subscriptions and trigger-time tests (official rules 6.2).

Ordinal facts are tested when an event occurs, before an ability enters the bag.
Secondary 'if' conditions remain in the effect program for resolution-time checks.
"""
import re


def _subject_requirements(description):
    from predicate_rules import _board_description
    parsed=_board_description(description)
    if parsed is None:
        return None
    match=dict(parsed['filter']); result={}
    if 'keyword' in match:
        result['subject_keyword']=match.pop('keyword')
    result['filter']=match
    for key,new in [('under','subject_requires_under'),('state','subject_state'),('stat_test','subject_stat')]:
        if key in parsed:
            result[new]=parsed[key]
    if parsed.get('other'):
        result['other']=True
    if 'minimum_cost' in parsed:
        result['subject_minimum_cost']=parsed['minimum_cost']
    return result


def _event_actor(description):
    """Parse the full event actor, keeping ownership distinct from its traits."""
    if description=='this character':
        return {'side':'own','self':True,'filter':{'type':'Character'}}
    side='any'
    if description.startswith('one of your '):
        side='own';description=description[12:]
    elif description.startswith('an opposing '):
        side='opponent';description=description[12:]
    elif description.startswith('opposing '):
        side='opponent';description=description[9:]
    elif description.startswith('another '):
        description='other '+description[8:]
    elif description.startswith(('a ','an ')):
        description=re.sub(r'^an? ','',description)
    else:
        return None
    requirements=_subject_requirements(description)
    return {'side':side,**requirements} if requirements is not None else None


def _event_body(text,listen):
    from rules_catalog import compile_effect,effect,continuous_changes,selector
    if (listen.get('events')==['damage_dealt'] and listen.get('by_source')
            and listen.get('detail_equals',{}).get('origin')=='challenge'):
        # 6.1.2 requires the whole ability's context. Here the first 'another'
        # distinguishes the damaged character from the source; the following
        # 'other'/'another' distinguishes the extra recipient from that victim.
        # This is a rules-derived reading of 6.1.2/6.1.6, not a card-specific FAQ.
        m=re.fullmatch(r'[Dd]eal the same amount of damage to up to (\d+) other chosen characters\.',text)
        if m:
            return effect('action',[{'op':'damage_choose_group','target_filter':selector('another character'),
                'maximum':int(m[1]),'amount':{'kind':'context','key':'amount'},'exclude_event_subject':True}])
        if text=="deal damage equal to this character's ¤ to another chosen character.":
            return effect('action',[{'op':'damage_choose_group','target_filter':selector('another character'),
                'minimum':1,'maximum':1,'amount':{'kind':'source_stat','stat':'strength'},'exclude_event_subject':True}])
    # These pronouns refer to the character in the event, not the observer.
    # Fixed references preserve the same character UID across a Shift and make
    # no fresh choice (so neither Ward nor mandatory targeting redirects them).
    if not listen.get('self'):
        m=re.fullmatch(r'[Yy]ou may banish this location to gain (\d+) lore and give them (.+?) (this turn|until the start of your next turn)\.',text)
        if m and (changes:=continuous_changes(m[2])):
            return effect('action',[{'op':'banish','selector':selector('this location')},
                {'op':'effect_block','requires_previous':True,'operations':[{'op':'lore','amount':int(m[1])},
                    {'op':'apply','ref':'event_subject','duration':'this_turn' if m[3]=='this turn' else 'next_start',**changes}]}],True)
        m=re.fullmatch(r'([Yy]ou may )?[Dd]eal (\d+) damage to that character\.',text)
        if m:
            return effect('action',[{'op':'damage','ref':'event_subject','amount':int(m[2])}],bool(m[1]))
        m=re.fullmatch(r'([Yy]ou may )?[Dd]eal (\d+) damage to the challenging character\.',text)
        if m and listen.get('events')==['challenges']:
            return effect('action',[{'op':'damage','ref':'event_subject','amount':int(m[2])}],bool(m[1]))
        m=re.fullmatch(r'[Yy]ou may remove up to (\d+) damage from them\. Then, you may remove up to (\d+) damage from this location\.',text)
        if m:
            return effect('action',[{'op':'optional','operations':[{'op':'heal','ref':'event_subject','amount':int(m[1])}]},
                                    {'op':'optional','operations':[{'op':'self_op','operation':{'op':'heal','amount':int(m[2])}}]}])
        m=re.fullmatch(r'[Yy]ou may exert them to draw (a|\d+) cards?\.',text)
        if m:
            return effect('action',[{'op':'exert','ref':'event_subject'},
                                    {'op':'draw','amount':1 if m[1]=='a' else int(m[1]),'requires_previous':True}],True)
        m=re.fullmatch(r'([Yy]ou may )?[Pp]ut the top card of your deck (?:facedown under them|under them facedown)\.',text)
        if m:
            return effect('action',[{'op':'under_top','ref':'event_subject'}],bool(m[1]))
        # Mirabel Madrigal - Family Guardian: "you may ready them. If you do, they can't quest or
        # challenge …": "them" is the character the damage was removed from (6.1.11), and the
        # restriction follows only a ready that happened (6.1.5.1).
        m=re.fullmatch(r'[Yy]ou may ready them\. If you do, they can\x27t quest( or challenge)? for the rest of this turn\.',text)
        if m:
            return effect('action',[{'op':'ready','ref':'event_subject','no_quest':True,'no_challenge':bool(m[1]),
                                     'restriction_conditional':True}],True)
    return compile_effect({'type':'action','effect':text})


def compile_event_pattern(a):
    if a['type']!='triggered':
        return None
    import lab
    from rules_catalog import compile_effect,condition
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    limit=None; source_conditions=[]; shared={}
    limited=re.match(r'(Once|Twice) (during your turn|per turn), ',text)
    if limited:
        limit=1 if limited[1]=='Once' else 2
        if limited[2]=='during your turn':
            shared['during']='own'
        text=text[limited.end():]
    during=re.match(r'During (your turn|opponents\x27 turns|each opponent\x27s turn), ',text)
    if during:
        shared['during']='own' if during[1]=='your turn' else 'opponent'
        text=text[during.end():]
    while_prefix=re.match(r'While (.+?), ((?:whenever|when) .+)',text)
    if while_prefix:
        predicate=condition(while_prefix[1])
        if predicate is None:
            return None
        source_conditions.append(predicate); text=while_prefix[2]
    text=text[:1].upper()+text[1:]
    text=re.sub(r'^Whenever (?:he|she|they) ', 'Whenever this character ',text)
    text=re.sub(r'^When this character is challenged, ', 'Whenever this character is challenged, ',text)
    listen=None; body=None
    m=re.fullmatch(r'When you play this character and whenever (?:he|she|they|this character) quests, (.+)',text)
    if m:
        listen={'events':['played','quested'],'side':'own','self':True};body=m[1]
    m=re.fullmatch(r'When you shift a character on top of (?:this character|him|her|them), (.+)',text)
    if m:
        listen={'events':['played'],'side':'own','shifted_onto':True};body=m[1]
    m=re.fullmatch(r'When you shift this character, (.+)',text)
    if m:
        listen={'events':['played'],'side':'own','self':True,'shifted_self':True};body=m[1]
    m=re.fullmatch(r'When you play this character and whenever you play (an? .+?), (.+)',text)
    if m and (requirements:=_subject_requirements(re.sub(r'^an? ','',m[1]))) is not None:
        listen={'events':['played'],'alternatives':[{'events':['played'],'side':'own','self':True},
                {'events':['played'],'side':'own',**requirements}]};body=m[2]
    m=re.fullmatch(r'Whenever this character quests and whenever (?:he|she|they) sings a song for the first time each turn, (.+)',text)
    if m:
        listen={'events':['quested','sung'],'alternatives':[{'events':['quested'],'side':'own','self':True},
                {'events':['sung'],'side':'own','self':True,'ordinal':{'event':'sung','number':1,'source':True}}]};body=m[1]
    m=re.fullmatch(r'Whenever you play a (second|third) action(?: in a turn)?, (.+)',text)
    if m:
        listen={'events':['played'],'side':'own','filter':{'type':'Action'},
                'ordinal':{'number':2 if m[1]=='second' else 3,'event':'played','filter':{'type':'Action'}}}
        body=m[2]
    m=re.fullmatch(r'Whenever an opponent draws a card during their turn, if it\x27s the second card they\x27ve drawn this turn, (.+)',text)
    if m:
        listen={'events':['draw'],'side':'opponent','during':'opponent','ordinal':{'event':'draw','number':2}}
        body=m[1]
    m=re.fullmatch(r'Whenever one of your characters challenges another character, if it\x27s the second challenge this turn, (.+)',text)
    if m:
        listen={'events':['challenges'],'side':'own','other_type':'Character',
                'ordinal':{'event':'challenges','number':2,'side':'any'}}
        body=m[1]
    m=re.fullmatch(r'The first time (an? .+?) moves here each turn, (.+)',text)
    if m and (requirements:=_subject_requirements(re.sub(r'^an? ','',m[1]))) is not None:
        if any(k in requirements for k in ['subject_keyword','subject_stat','subject_minimum_cost','subject_requires_under','subject_state']):
            return None  # historical live characteristics require event snapshots
        listen={'events':['moved'],'side':'any','here':True,**requirements,
                'ordinal':{'event':'moved','number':1,'side':'any','here':True,'filter':requirements['filter']}}
        body=m[2]
    m=re.fullmatch(r'When this character is challenged and banished, (.+)',text)
    if m:
        listen={'events':['banished_in_challenge'],'side':'own','self':True,'defending':True};body=m[1]
    m=re.fullmatch(r'Whenever (?:one of your (other )?(.+?) characters|a location) is challenged and banished, (.+)',text)
    if m:
        requirements=_subject_requirements((m[2]+' character') if m[2] else 'location')
        if requirements:
            listen={'events':['banished_in_challenge'],'side':'own' if m[2] else 'any',
                    'other':bool(m[1]),'defending':True,**requirements};body=m[3]
    m=re.fullmatch(r'Whenever (a character) (is banished|is challenged) while here, (.+)',text)
    if m:
        listen={'events':['banished' if m[2]=='is banished' else 'challenged'],'side':'any','here':True,'filter':{'type':'Character'}};body=m[3]
    m=re.fullmatch(r'Whenever a character here challenges another character, (.+)',text)
    if m:
        listen={'events':['challenges'],'side':'any','here':True,'filter':{'type':'Character'},'other_type':'Character'};body=m[1]
    m=re.fullmatch(r'Whenever this character challenges (another )?(.+?), (.+)',text)
    if m and (requirements:=_subject_requirements(m[2])) is not None:
        listen={'events':['challenges'],'side':'own','self':True,
                'other_requirements':{k:v for k,v in requirements.items() if k!='other'}};body=m[3]
    m=re.fullmatch(r'Whenever one of your (other )?(.+?) (quests|challenges another character|is challenged|is banished in a challenge|is banished), (.+)',text)
    if listen is None and m and (requirements:=_subject_requirements(m[2])) is not None:
        event={'quests':'quested','challenges another character':'challenges','is challenged':'challenged',
               'is banished in a challenge':'banished_in_challenge','is banished':'banished'}[m[3]]
        listen={'events':[event],'side':'own','other':bool(m[1]),**requirements}
        if event=='challenges':
            listen['other_type']='Character'
        body=m[4]
    m=re.fullmatch(r'Whenever you play (this or another|another|an?|a) (.+?), (.+)',text)
    if m and (requirements:=_subject_requirements(m[2])) is not None:
        # "this or another": the card's own play counts too, as "When you play this" does
        # (4.3.4.1); "a"/"an" plays don't include the card's own, which isn't in play yet (1.6.1, 4.3.3).
        listen={'events':['played'],'side':'own','other':m[1]=='another',**requirements,
                **({'this_or_another':True} if m[1]=='this or another' else {})};body=m[3]
    m=re.fullmatch(r'Whenever (an? .+?) is banished, (.+)',text)
    if m and (requirements:=_subject_requirements(re.sub(r'^an? ','',m[1]))) is not None:
        listen={'events':['banished'],'side':'any',**requirements};body=m[2]
    m=re.fullmatch(r'Whenever this character quests or challenges, (.+)',text)
    if m:
        listen={'events':['quested','challenges'],'side':'own','self':True};body=m[1]
    m=re.fullmatch(r'Whenever this character quests while at a location, (.+)',text)
    if m:
        listen={'events':['quested'],'side':'own','self':True};body=m[1]
        source_conditions.append({'kind':'source_at_location'})
    m=re.fullmatch(r'Whenever you remove damage from one of your characters, (.+)',text)
    if m:
        listen={'events':['healed'],'side':'own','by_owner':True,'filter':{'type':'Character'}};body=m[1]
    m=re.fullmatch(r'Whenever one of your characters is chosen for Support, (.+)',text)
    if m:
        listen={'events':['support_chosen'],'side':'own','filter':{'type':'Character'}};body=m[1]
    m=re.fullmatch(r'Whenever you move a character here, (.+)',text)
    if m:
        listen={'events':['moved'],'side':'own','here':True,'filter':{'type':'Character'}};body=m[1]
    m=re.fullmatch(r'Whenever you move (an? .+?) here, (.+)',text)
    if m and (requirements:=_subject_requirements(re.sub(r'^an? ','',m[1]))) is not None:
        listen={'events':['moved'],'side':'own','here':True,**requirements};body=m[2]
    m=re.fullmatch(r'Whenever you use the Boost ability of a character, (.+)',text)
    if m:
        listen={'events':['boost_used'],'side':'own','filter':{'type':'Character'}};body=m[1]
    m=re.fullmatch(r'Whenever another character of yours enters play exerted, (.+)',text)
    if m:
        listen={'events':['played'],'side':'own','other':True,'filter':{'type':'Character'},'subject_state':'exerted'};body=m[1]
    m=re.fullmatch(r'Whenever you put a card under one of your (other )?characters, (.+)',text)
    if m:
        listen={'events':['under_put'],'side':'own','other':bool(m[1]),'filter':{'type':'Character'}};body=m[2]
    m=re.fullmatch(r'Whenever (?:a card leaves your discard|you put 1 or more cards into your discard from your deck), (.+)',text)
    if m:
        batch='from your deck' in text
        listen={'events':['cards_discard_entered' if batch else 'discard_left'],'side':'own',
                **({'detail_equals':{'origin_zone':'deck'}} if batch else {})};body=m[1]
    m=re.fullmatch(r'Whenever this character deals damage to another character in a challenge, (.+)',text)
    if m:
        listen={'events':['damage_dealt'],'side':'any','other':True,'filter':{'type':'Character'},'by_source':True,
                'detail_equals':{'origin':'challenge'}};body=m[1]
    m=re.fullmatch(r'Whenever one of your actions deals damage to an opposing character, (.+)',text)
    if m:
        listen={'events':['damage_dealt'],'side':'opponent','filter':{'type':'Character'},'damage_source_owner':True,
                'detail_equals':{'damage_source_type':'Action'}};body=m[1]
    m=re.fullmatch(r'Whenever another character is banished in a challenge, (.+)',text)
    if m:
        listen={'events':['banished_in_challenge'],'side':'any','other':True,'filter':{'type':'Character'}};body=m[1]
    m=re.fullmatch(r'Whenever (.+?) (quests|challenges|challenges another character|is challenged|becomes exerted|is banished|is banished in a challenge|banishes another character in a challenge)( while here)?, (.+)',text)
    if listen is None and m:
        actor=m[1];here=bool(m[3])
        if actor.endswith(' here'):
            actor=actor[:-5];here=True
        requirements=_event_actor(actor)
        if requirements is not None:
            event={'quests':'quested','challenges':'challenges','challenges another character':'challenges','is challenged':'challenged',
                   'becomes exerted':'exerted','is banished':'banished','is banished in a challenge':'banished_in_challenge',
                   'banishes another character in a challenge':'banish_in_challenge'}[m[2]]
            listen={'events':[event],**requirements,**({'here':True} if here else {})}
            if m[2]=='challenges another character':
                listen['other_type']='Character'
            if m[2]=='banishes another character in a challenge':
                listen['victim_type']='Character'
            body=m[4]
    m=re.fullmatch(r'At the start of your turn, if you have a character here (gain \d+ lore\.)',text)
    if m:
        listen={'events':['turn_start'],'side':'own'}
        body='If you have a character here, '+m[1]
    if listen is None:
        # A While-prefix can refine a natively recognized trigger.
        from rules_catalog import event_trigger
        native=event_trigger(text) if source_conditions else None
        if native:
            listen,inner_limit,body=native
            limit=limit or inner_limit
    if listen is None:
        return None
    child=_event_body(body,listen)
    if child is None:
        return None
    def refine(subscription):
        subscription={**shared,**subscription}
        if source_conditions:
            subscription['source_condition']=source_conditions[0] if len(source_conditions)==1 else {'kind':'and','values':source_conditions}
        if subscription.get('alternatives'):
            subscription['alternatives']=[refine(part) for part in subscription['alternatives']]
        return subscription
    listen=refine(listen)
    child.update(trigger='event',listen=listen)
    if limit is not None:
        child['limit']=limit
    return child


def matches_extra_event(s,listen,event,actor,subject,owner,source,card,details,engine=None,observer_generation=None):
    """Only check added fields; the engine keeps side/self/type/basic filters."""
    if listen.get('defending') and (subject is None or not s.challenge or s.challenge['defender']!=subject.uid):
        return False
    if listen.get('source_condition'):
        if engine is None or not engine.condition_holds(s,listen['source_condition'],owner,source):
            return False
    resolve=(lambda uid:engine.resolve_uid(s,uid)) if engine is not None else (lambda uid:uid)
    if listen.get('by_source') and resolve(details.get('by_uid'))!=resolve(source):
        return False
    if listen.get('damage_source_owner') and details.get('damage_source_owner')!=owner:
        return False
    if listen.get('shifted_self') and not details.get('shifted'):
        return False
    if listen.get('shifted_onto') and not any(row.get('uid')==source and row.get('generation')==observer_generation
                                            for row in details.get('covered',[])):
        return False
    if any(details.get(key)!=value for key,value in listen.get('detail_equals',{}).items()):
        return False
    def requirements_match(requirements,b,definition):
        if definition is None:
            return False
        if requirements.get('filter') and (engine is None or not engine._pr_definition_matches(definition['id'],requirements['filter'],b,s)):
            return False
        if requirements.get('subject_requires_under') and (b is None or not b.under):
            return False
        if requirements.get('subject_keyword') and (b is None or engine is None or requirements['subject_keyword'] not in engine.keywords(s,b,only=requirements['subject_keyword'])):
            return False
        state=requirements.get('subject_state')
        if state and (b is None or state=='damaged' and not b.damage or state=='exerted' and b.ready or state=='ready' and not b.ready):
            return False
        if requirements.get('subject_minimum_cost') is not None and definition['cost']<requirements['subject_minimum_cost']:
            return False
        test=requirements.get('subject_stat')
        if test:
            if b is None or engine is None:
                return False
            value=engine.stat(b,test['stat'],s)
            if test['comparison']=='ge' and value<test['value'] or test['comparison']=='le' and value>test['value']:
                return False
        return True
    extra={k:v for k,v in listen.items() if k.startswith('subject_')}
    if extra and not requirements_match(extra,subject,card):
        return False
    if listen.get('other_requirements'):
        if engine is None:
            return False
        _,b=engine.find(s,details.get('other_uid'))
        definition=engine.cards.get(details.get('other_card'))
        if not requirements_match(listen['other_requirements'],b,definition):
            return False
    ordinal=listen.get('ordinal')
    if ordinal:
        count=0
        for row in s.history:
            if row['event']!=ordinal['event'] or row.get('turn')!=s.turn:
                continue
            if ordinal.get('side','actor')!='any' and row['player']!=actor:
                continue
            if ordinal.get('here') and row.get('location')!=source:
                continue
            if ordinal.get('source') and resolve(row.get('uid'))!=resolve(source):
                continue
            if ordinal.get('filter') and (engine is None or not row.get('card') or not engine.classified_card_matches(row['card'],ordinal['filter'],row.get('card_classifications'))):
                continue
            count+=1
        if count!=ordinal['number']:
            return False
    return True
