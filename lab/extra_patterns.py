"""Additional exact card-text grammar, using already executable ontology nodes.

These patterns compile complete effects only. They add no new VM operations and
never discard an unmatched clause. Rules: 6.1.3 choices, 6.1.8 counts, 6.2 triggers,
6.4 modifiers, 6.7 resolution, 8.16 Adventurous.
"""
from copy import deepcopy
import re

import lab

_PARSING=set()
_TIMING={'this turn':'this_turn','until the start of your next turn':'next_start',
         'until the end of your next turn':'next_end','during their next turn':'target_next_turn'}


def _compile(a):
    import rules_catalog as rc
    result=rc.compile_effect(a)
    return result if result is not None else compile_extra(a)


def _condition(text):
    import rules_catalog as rc
    native=rc.condition(text)
    if native:
        return native
    if text=='an opposing damaged character is in play':
        return {'kind':'opponent_character','state':'damaged'}
    if text=='you played a character this turn':
        return {'kind':'history','event':'played','filter':{'type':'Character'}}
    if text=='an opponent has more characters in play than you':
        return {'kind':'compare','left':{'kind':'count','zone':'board','side':'opponent','filter':{'type':'Character'}},
                'right':{'kind':'count','zone':'board','side':'own','filter':{'type':'Character'}},'comparison':'gt'}
    m=re.fullmatch(r'you have (\d+) or more cards in your discard',text)
    if m:
        return {'kind':'compare','left':{'kind':'count','zone':'discard','side':'own'},
                'right':int(m[1]),'comparison':'ge'}
    m=re.fullmatch(r'you played (?:an? )?(.+?) character this turn',text)
    if m and m[1] in rc.CLASSIFICATIONS:
        return {'kind':'history','event':'played','filter':{'type':'Character','classification':m[1]}}
    m=re.fullmatch(r'one of your (.+?) characters was banished this turn',text)
    if m and m[1] in rc.CLASSIFICATIONS:
        return {'kind':'history','event':'banished','side':'own','filter':{'type':'Character','classification':m[1]}}
    m=re.fullmatch(r'a character named (.+?) was banished this turn',text)
    if m and m[1] in rc.CARD_NAMES:
        return {'kind':'history','event':'banished','side':'any','filter':{'type':'Character','names':[m[1]]}}
    m=re.fullmatch(r'you have an? (character|item|location) named (.+?) in play',text)
    if m and m[2] in rc.CARD_NAMES:
        return {'kind':'board_count','minimum':1,'type':m[1].capitalize(),'names':[m[2]]}
    m=re.fullmatch(r'you have characters named (.+?) and (.+?) in play',text)
    if m and m[1] in rc.CARD_NAMES and m[2] in rc.CARD_NAMES:
        return {'kind':'and','values':[{'kind':'board_count','minimum':1,'type':'Character','names':[name]}
                                     for name in [m[1],m[2]]]}
    m=re.fullmatch(r'you have only 1 character here',text)
    if m:
        return {'kind':'compare','left':{'kind':'count','zone':'board','side':'own','at_source':True,
                                        'filter':{'type':'Character'}},'right':1,'comparison':'eq'}
    return None


def _count(text):
    import rules_catalog as rc
    native=rc.count_expression(text)
    if native:
        return native
    if text=='exerted character in play':
        return {'kind':'count','zone':'board','side':'any','state':'exerted','filter':{'type':'Character'}}
    if text in {'card under it','cards under it','card under her','cards under her','card under them','cards under them'}:
        return {'kind':'under_count'}
    if text=='item with a different name you have in play':
        return {'kind':'count','zone':'board','side':'own','filter':{'type':'Item'},'distinct':'name'}
    m=re.fullmatch(r'(other )?items? named (.+?) you have in play',text)
    if m and m[2] in rc.CARD_NAMES:
        return {'kind':'count','zone':'board','side':'own','filter':{'type':'Item','names':[m[2]]},'other':bool(m[1])}
    return None


def _group_selector(words):
    """The wording itself determines side; chosen card filters remain strict."""
    import rules_catalog as rc
    words=words.strip()
    if words.startswith('your '):
        side='own'; words=words[5:]
    elif words.startswith('opposing '):
        side='opponent'; words=words[9:]
    else:
        side='any'
    other=words.startswith('other ')
    if other:
        words=words[6:]
    words=re.sub(r'\b(characters|items|locations)\b',lambda m:m[1][:-1],words)
    if words=='character and location':
        return {'type':'Character','types':['Character','Location'],'side':side,'other':other}
    parsed=rc.selector(words)
    if not parsed:
        return None
    parsed.update(side=side,other=other)
    return parsed


def compile_extra(a):
    key=(a.get('type'),lab.clean(a.get('effect','')),tuple(a.get('costs',[])))
    if key in _PARSING:
        return None
    _PARSING.add(key)
    try:
        return _compile_extra(a)
    finally:
        _PARSING.remove(key)


def _compile_extra(a):
    import rules_catalog as rc
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    kind=a['type']
    # Exact alternate syntax, with all remaining text preserved for compilation.
    rewritten=re.sub(r'\bThen (?=[a-z])','Then, ',text)
    if rewritten!=text:
        result=_compile({**a,'effect':rewritten})
        if result:
            return result
    if kind in {'triggered','static'}:
        rewritten=re.sub(r'^During an opponent\x27s turn, ',"During opponents' turns, ",text)
        if kind=='triggered':
            rewritten=re.sub(r'^(Whenever|When) (he|she|they) ',r'\1 this character ',rewritten)
            rewritten=re.sub(r'^(When you play this character and whenever) (she|they) quests, ',r'\1 he quests, ',rewritten)
        if rewritten!=text:
            result=_compile({**a,'effect':rewritten})
            if result:
                return result
    if kind=='triggered':
        # A single effect with alternative events, not two effect instances.
        match=re.fullmatch(r'Whenever this character (quests or challenges), (.+)',text)
        if match and (child:=_compile({'type':'action','effect':match[2]})):
            child.update(trigger='event',listen={'events':['quested','challenges'],'side':'own','self':True})
            return child
        during=None; limit=None; event_text=text
        match=re.match(r'(Once|Twice) during your turn, ',event_text)
        if match:
            limit=1 if match[1]=='Once' else 2; during='own'; event_text=event_text[match.end():]
        for prefix,seat in [('During your turn, ','own'),("During opponents' turns, ",'opponent')]:
            if event_text.startswith(prefix):
                during=seat; event_text=event_text[len(prefix):]
        event_text=event_text[:1].upper()+event_text[1:]
        subscriptions=[
            (r'Whenever a character here challenges another character, (.+)','challenges',{'here':True,'side':'any','other_type':'Character'}),
            (r'Whenever an item is banished, (.+)','banished',{'side':'any','filter':{'type':'Item'}}),
            (r'Whenever an opposing character is banished, (.+)','banished',{'side':'opponent','filter':{'type':'Character'}}),
            (r'Whenever one of your other characters is banished in a challenge, (.+)','banished_in_challenge',{'side':'own','other':True,'filter':{'type':'Character'}}),
            (r'Whenever you remove damage from one of your characters, (.+)','healed',{'side':'own','by_owner':True,'filter':{'type':'Character'}}),
        ]
        for pattern,event,extra in subscriptions:
            match=re.fullmatch(pattern,event_text)
            if match and (child:=_compile({'type':'action','effect':match[1]})):
                child.update(trigger='event',listen={'events':[event],'during':during,**extra})
                if limit:
                    child['limit']=limit
                return child
        match=re.fullmatch(r'Whenever one of your (other )?(.+?) characters (quests|is banished|is banished in a challenge), (.+)',event_text)
        if match and (match[2] in rc.CLASSIFICATIONS or match[2] in rc.COLORS):
            child=_compile({'type':'action','effect':match[4]})
            if child:
                child.update(trigger='event',listen={'events':[{'quests':'quested','is banished':'banished','is banished in a challenge':'banished_in_challenge'}[match[3]]],
                     'side':'own','other':bool(match[1]),'during':during,
                     'filter':{'type':'Character','color' if match[2] in rc.COLORS else 'classification':match[2]}})
                if limit:
                    child['limit']=limit
                return child
        # Native triggers with an extended but executable secondary condition.
        subscription=rc.event_trigger(text)
        if subscription:
            listen,limit,body=subscription
            match=re.fullmatch(r'[Ii]f (.+?), (.+)',body)
            if match and (predicate:=_condition(match[1])) and (child:=_compile({'type':'action','effect':match[2]})):
                child.update(trigger='event',listen=listen,condition=predicate)
                if limit:
                    child['limit']=limit
                return child
        # Self-play/leaves triggers are represented by the existing legacy path.
        for prefix,event in [('When you play this character, ','played'),('When you play this item, ','played'),('When this character leaves play, ','leaves'),('Whenever this character quests, ','quests')]:
            if text.startswith(prefix):
                body=text[len(prefix):]
                match=re.fullmatch(r'[Ii]f (.+?), (.+)',body)
                if match and (predicate:=_condition(match[1])) and (child:=_compile({'type':'action','effect':match[2]})):
                    child.update(trigger=event,condition=predicate)
                    return child
        return None
    if kind=='activated':
        # Let the native cost parser certify every cost before reusing the body.
        payment=rc.compile_effect({**a,'effect':'Gain 0 lore.'})
        body=_compile({'type':'action','effect':text})
        if payment and body:
            body.update(trigger='activate',cost=payment['cost'])
            return body
        return None
    if kind=='static':
        match=re.fullmatch(r'(?:While|If) (.+?), (.+)',text)
        if match and (predicate:=_condition(match[1])):
            body=match[2]
            if body.rstrip('.') in {'they get +2 ⛉ and +1 ◊','They get +2 ⛉ and +1 ◊'}:
                # 'they' refers to the sole resident of the location, not source.
                if match[1]=='you have only 1 character here':
                    return {'static':'continuous','scope':'here','condition':predicate,'changes':{'willpower':2,'lore':1},'keywords':{}}
            body=re.sub(r'^(?:he|she|they) ', 'This character ',body)
            child=_compile({'type':'static','effect':body[:1].upper()+body[1:]})
            if child and child.get('static') in {'continuous','payment_modifier','move_payment'}:
                child['condition']={'kind':'and','values':[predicate,child['condition']]} if child.get('condition') else predicate
                return child
        match=re.fullmatch(r'This (character|location) (.+?) for each (.+)\.',text)
        if match and (count:=_count(match[3])) and (changes:=rc.continuous_changes(match[2])):
            return {'static':'continuous','scope':'self','changes':{k:{'kind':'multiply','factor':v,'value':count} for k,v in changes['changes'].items()},
                    'keywords':{k:{'kind':'multiply','factor':v,'value':count} for k,v in changes['keywords'].items()}}
        match=re.fullmatch(r'For each (.+?), this (character|location) (.+)\.',text)
        if match and (count:=_count(match[1])) and (changes:=rc.continuous_changes(match[3])):
            return {'static':'continuous','scope':'self','changes':{k:{'kind':'multiply','factor':v,'value':count} for k,v in changes['changes'].items()},
                    'keywords':{k:{'kind':'multiply','factor':v,'value':count} for k,v in changes['keywords'].items()}}
        match=re.fullmatch(r'For each (.+?), you pay (\d+) ⬡ less to play this character\.',text)
        if match and (count:=_count(match[1])):
            return {'static':'payment_modifier','scope':'self','filter':{},'amount':{'kind':'multiply','factor':int(match[2]),'value':count}}
        return None
    if kind!='action':
        return None
    match=re.fullmatch(r'[Ii]f (.+?), (.+)',text)
    if match and (predicate:=_condition(match[1])) and (child:=_compile({'type':'action','effect':match[2]})):
        child['condition']={'kind':'and','values':[predicate,child['condition']]} if child.get('condition') else predicate
        return child
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    match=re.fullmatch(r'[Rr]emove all damage from (?:chosen )?(.+)\.',body)
    if match and (target:=rc.selector(match[1])):
        return rc.effect('action',[{'op':'heal','selector':target,'all':True,'amount':0}],optional)
    match=re.fullmatch(r'[Rr]emove (all|up to (\d+)) damage from each of your (.+)\.',body)
    if match and (target:=_group_selector('your '+match[3])):
        return rc.effect('action',[{'op':'group','selector':target,'operations':[
            {'op':'heal','amount':int(match[2] or 0),'all':match[1]=='all'}]}],optional)
    # "give chosen ..." is the imperative form of the same explicit modifier.
    match=re.fullmatch(r'[Gg]ive (this character|him|her|them) (.+?) (this turn|until the start of your next turn|until the end of your next turn)\.',body)
    if match and (changes:=rc.continuous_changes(match[2])):
        return rc.effect('action',[{'op':'self_op','operation':{'op':'apply','duration':_TIMING[match[3]],**changes}}],optional)
    match=re.fullmatch(r'[Gg]ive chosen (.+?) ((?:[+-]\d+ [¤⛉◊]|Evasive|Rush|Ward|Support|Alert|Bodyguard|Reckless|Adventurous|(?:Resist|Challenger|Singer) \+?\d+)(?: and .+)?) (this turn|until the start of your next turn|until the end of your next turn)\.',body)
    if match and (target:=rc.selector(match[1])) and (changes:=rc.continuous_changes(match[2])):
        return rc.effect('action',[{'op':'apply','selector':target,'duration':_TIMING[match[3]],**changes}],optional)
    match=re.fullmatch(r'[Cc]hosen (.+?) can\x27t (quest|challenge|quest or challenge|challenge or quest) (this turn|until the start of your next turn|until the end of your next turn|during their next turn)\.',body)
    if match and (target:=rc.selector(match[1])):
        return rc.effect('action',[{'op':'apply','selector':target,'duration':_TIMING[match[3]],
                                   'restrictions':{key:True for key in match[2].split(' or ')}}],optional)
    match=re.fullmatch(r'[Cc]hosen (.+?) can challenge ready characters (this turn|until the start of your next turn)\.',body)
    if match and (target:=rc.selector(match[1])):
        return rc.effect('action',[{'op':'apply','selector':target,'duration':_TIMING[match[2]],'permissions':{'challenge_ready':True}}],optional)
    match=re.fullmatch(r'(?:[Cc]hosen (.+?) can\x27t challenge and must quest (?:during their next turn if able|if able during their next turn)|[Cc]hosen (.+?) can\x27t challenge and must quest if able)\.',body)
    if match:
        target=rc.selector(match[1] or match[2])
        if target and match[1]:
            return rc.effect('action',[{'op':'apply','selector':target,'duration':'target_next_turn','keywords':{'Adventurous':1}}],optional)
    match=re.fullmatch(r'[Uu]ntil the start of your next turn, chosen (.+?) can\x27t challenge and must quest if able\.',body)
    if match and (target:=rc.selector(match[1])):
        return rc.effect('action',[{'op':'apply','selector':target,'duration':'next_start','keywords':{'Adventurous':1}}],optional)
    match=re.fullmatch(r'[Uu]p to (\d+) chosen (.+?) can\x27t (quest|challenge) (until the start of your next turn|during their next turn)\.',body)
    if match and (target:=rc.selector(match[2].rstrip('s'))):
        return rc.effect('action',[{'op':'choose_group','selector':target,'maximum':int(match[1]),'operations':[
            {'op':'apply','duration':_TIMING[match[4]],'restrictions':{match[3]:True}}]}],optional)
    # Applied group modifiers snapshot matching cards at resolution (6.4.2.2).
    match=re.fullmatch(r'([Yy]our .+?|[Ee]ach of your .+?|[Ee]ach opposing .+?|[Aa]ll .+?) (gets?|gains?) (.+?) (this turn|until the start of your next turn)\.',body)
    if match:
        words=match[1]
        words=re.sub(r'^[Ee]ach of your ','your ',words)
        words=re.sub(r'^[Ee]ach opposing ','opposing ',words)
        words=re.sub(r'^[Aa]ll ','',words)
        words=words[:1].lower()+words[1:]
        target=_group_selector(words)
        changes=rc.continuous_changes(match[2]+' '+match[3])
        permissions={}
        if changes is None and match[3].endswith(' and can challenge ready characters'):
            changes=rc.continuous_changes(match[2]+' '+match[3].removesuffix(' and can challenge ready characters'))
            permissions={'challenge_ready':True}
        if target and changes:
            return rc.effect('action',[{'op':'group','selector':target,'operations':[
                {'op':'apply','duration':_TIMING[match[4]],**changes,'permissions':permissions}]}],optional)
    match=re.fullmatch(r'[Ee]xert all (opposing )?characters\.',body)
    if match:
        return rc.effect('action',[{'op':'batch_exert','selector':{'type':'Character','side':'opponent' if match[1] else 'any'}}],optional)
    match=re.fullmatch(r'[Rr]eturn chosen (.+?) to your hand to draw (a|\d+) cards?\.',body)
    if match and (target:=rc.selector(match[1])) and target.get('side')=='own':
        return rc.effect('action',[{'op':'return_hand','selector':target},{'op':'draw','amount':1 if match[2]=='a' else int(match[2]),'requires_previous':True}],optional)
    match=re.fullmatch(r'[Bb]anish chosen (.+?) to draw (a|\d+) cards?\.',body)
    if match and (target:=rc.selector(match[1])):
        return rc.effect('action',[{'op':'banish','selector':target},{'op':'draw','amount':1 if match[2]=='a' else int(match[2]),'requires_previous':True}],optional)
    match=re.fullmatch(r'[Dd]eal damage to chosen (.+?) equal to the number of (.+)\.',body)
    if match and (target:=rc.selector(match[1])) and (count:=_count(match[2].replace('characters ','character ',1)) or _count(match[2])):
        return rc.effect('action',[{'op':'damage','selector':target,'amount':count}],optional)
    match=re.fullmatch(r'[Cc]hosen player draws a card for each (.+)\.',body)
    if match and (count:=_count(match[1])):
        return rc.effect('action',[{'op':'player_draw','side':'any','amount':count}],optional)
    return None
