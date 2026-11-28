"""Compile reviewed, complete card-text patterns into the executable ontology.

No named combos, decklists, popularity, prices, or external engine definitions.
Unknown abilities exclude the entire card from simulation.
"""
from collections import Counter
import gzip
import hashlib
import json
import re

import lab
from engine import validate_programs

VERSION = '0.7.0'
KEYWORDS = {'Rush', 'Evasive', 'Ward', 'Challenger', 'Resist', 'Reckless', 'Alert', 'Bodyguard', 'Singer', 'Shift', 'Boost', 'Support', 'Adventurous'}
KEYWORDS.add('Sing Together')
_SOURCE_CARDS=json.loads((lab.ROOT/'data/allCards.json').read_text())['cards']
CLASSIFICATIONS=frozenset(tag for card in _SOURCE_CARDS for tag in card.get('subtypes',[]))
COLORS=frozenset({'Amber','Amethyst','Emerald','Ruby','Sapphire','Steel'})
CARD_NAMES=frozenset(name for card in _SOURCE_CARDS for name in [card['name']]+card['name'].split(' & '))
del _SOURCE_CARDS


def official_ruling_sources():
    """Bind supplemental publisher rulings to the offline catalog checksum."""
    path=lab.ROOT/'references/takara-tomy-shift-locations-2026-11-14.json'
    evidence=json.loads(path.read_text())
    integrity=evidence['integrity']
    compressed=(lab.ROOT/integrity['html_gzip_path']).read_bytes()
    html=gzip.decompress(compressed)
    text=(lab.ROOT/integrity['text_path']).read_bytes()
    if (hashlib.sha256(compressed).hexdigest()!=integrity['html_gzip_sha256'] or
            hashlib.sha256(html).hexdigest()!=integrity['html_utf8_sha256'] or
            hashlib.sha256(text).hexdigest()!=integrity['text_utf8_sha256'] or
            evidence['faq']['faq_html_fragment'] not in html.decode('utf-8')):
        raise ValueError('Pinned official Shift-location ruling evidence does not match its source snapshot.')
    return [{'id':'duo_combo_shift_locations','source_url':evidence['source']['url'],
             'publisher':evidence['publisher'],'updated_on':evidence['source']['updated_on'],
             'applies_to':[evidence['card_identity']['canonical_id']]+evidence['applicability']['cards_reached_by_rules_bridge'],
             'local_evidence':str(path.relative_to(lab.ROOT)),
             'evidence_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
             'html_snapshot':integrity['html_gzip_path'],'html_sha256':integrity['html_utf8_sha256']}]


def effect(trigger, operations, optional=False, cost=None, alternative=None):
    return {'trigger': trigger, 'operations': operations, 'optional': optional,
            'cost': cost or {}, 'alternative': alternative}


def count_expression(text):
    from predicate_rules import compile_count
    extra=compile_count(text)
    if extra is not None:
        return extra
    text=text.strip()
    m=re.fullmatch(r'(other )?characters? with (Singer|Evasive|Support) you have in play',text)
    if m:
        return {'kind':'count','zone':'board','side':'own','other':bool(m[1]),'filter':{'type':'Character','keyword':m[2]}}
    if text in {"card in opponents' hands","cards in opponents' hands","card in your opponents' hands","cards in your opponents' hands"}:
        return {'kind':'count','zone':'hand','side':'opponent'}
    if text in {'cards in your hand','card in your hand'}:
        return {'kind':'count','zone':'hand','side':'own'}
    if text in {'cards in your inkwell','card in your inkwell'}:
        return {'kind':'count','zone':'inkwell','side':'own'}
    if text in {'cards in an opponent\x27s hand','card in an opponent\x27s hand'}:
        return {'kind':'count','zone':'hand','side':'opponent'}
    if text in {'cards under this character','card under this character','cards under him','card under him'}:
        return {'kind':'under_count'}
    m=re.fullmatch(r'(.+? cards?) in your discard',text)
    if m and (match:=card_filter(m[1])) is not None:
        return {'kind':'count','zone':'discard','side':'own','filter':match}
    if text=='different ink type of characters you have in play':
        return {'kind':'count','zone':'board','side':'own','filter':{'type':'Character'},'distinct':'color'}
    m=re.fullmatch(r'(other )?(?:(.+?) )?(characters?|items?|locations?) you have in play',text)
    if m:
        match=card_filter((m[2]+' ' if m[2] else '')+m[3].rstrip('s')+' card')
        if match is not None:
            return {'kind':'count','zone':'board','side':'own','filter':match,'other':bool(m[1])}
    m=re.fullmatch(r'opposing (damaged |exerted |ready )?(characters?|items?|locations?)',text)
    if m:
        return {'kind':'count','zone':'board','side':'opponent','state':m[1].strip() if m[1] else None,
                'filter':{'type':m[2].rstrip('s').capitalize()}}
    m=re.fullmatch(r'(characters?|items?|locations?) here',text)
    if m:
        return {'kind':'count','zone':'board','side':'own','at_source':True,'filter':{'type':m[1].rstrip('s').capitalize()}}
    return None


def condition(text):
    from predicate_rules import compile_condition
    extra=compile_condition(text)
    if extra is not None:
        return extra
    if text in {"there's a card under him","there's a card under her",'he had a card under him'}:
        return {'kind':'source_has_under'}
    if text in {'you used Shift to play her','you used Shift to play him','you used Shift to play them'}:
        return {'kind':'source_shifted'}
    m=re.fullmatch(r'you have (an? |another |(\d+) or more (other )?)(?:(.+?) )?characters? with (Singer|Evasive|Support) in play',text)
    if m and (not m[4] or m[4] in CLASSIFICATIONS or m[4] in COLORS):
        count={'kind':'count','zone':'board','side':'own','other':m[1]=='another ' or bool(m[3]),
               'filter':{'type':'Character','keyword':m[5],**({'color' if m[4] in COLORS else 'classification':m[4]} if m[4] else {})}}
        return {'kind':'compare','left':count,'right':int(m[2] or 1),'comparison':'ge'}
    if text=='being challenged':
        return {'kind':'source_challenged'}
    if text in {'you played an action this turn',"you've played a song this turn",'you discarded a card this turn'}:
        return {'kind':'history','event':'discarded' if 'discarded' in text else 'played',
                **({'filter':{'type':'Action',**({'classification':'Song'} if 'song' in text else {})}} if 'discarded' not in text else {})}
    if text in {"an opponent has more lore than you","an opponent has more cards in their inkwell than you"}:
        return {'kind':'player_compare','field':'lore' if 'lore' in text else 'inkwell','comparison':'gt','side':'opponent'}
    if text in {'you have a song card in your discard',"an opponent has a song card in their discard"}:
        return {'kind':'compare','left':{'kind':'count','zone':'discard','side':'opponent' if text.startswith('an opponent') else 'own','filter':{'classification':'Song'}},'right':1,'comparison':'ge'}
    if text=="1 or more cards have left a player's discard this turn":
        return {'kind':'history','event':'discard_left','side':'any'}
    if text=='a character was banished this turn':
        # Only a banished character counts, either player's (Mother Gothel - Underhanded Schemer,
        # Marching Off to Battle): the card text asks about "a character" (1.2.1), and an item or a
        # location is not one (5.3.1, 5.5.1, 5.6.1; glossary "banish/banished").
        return {'kind':'history','event':'banished','side':'any','filter':{'type':'Character'}}
    if text in {'this character is at a location',"he's at a location"}:
        return {'kind':'source_at_location'}
    if text in {'you have an ink drop','all cards in your inkwell are exerted'}:
        return {'kind':'has_drop' if text=='you have an ink drop' else 'ink_exerted'}
    if text in {'this character has a card under him','this character has a card under her'}:
        return {'kind':'source_has_under'}
    if text=='you have a character here':
        return {'kind':'compare','left':count_expression('characters here'),'right':1,'comparison':'ge'}
    m=re.fullmatch(r'you have (\d+) or more (.+? cards?) in your discard',text)
    if m and (count:=count_expression(m[2]+' in your discard')):
        return {'kind':'compare','left':count,'right':int(m[1]),'comparison':'ge'}
    if text=='this character is exerted':
        return {'kind':'source_exerted'}
    if text=='none of your characters challenged this turn':
        return {'kind':'not','value':{'kind':'history','event':'challenges','filter':{'type':'Character'}}}
    if text=='this character is challenging':
        return {'kind':'source_challenging'}
    if text=='this character is being challenged':
        return {'kind':'source_challenged'}
    if ' and ' in text:
        children=[condition(p) for p in text.split(' and ')]
        if all(children):
            return {'kind':'and','values':children}
    m=re.fullmatch(r'you have (no|only 1|\d+ or more|\d+ or fewer) (cards in your hand|cards in your inkwell|characters here)',text)
    if m:
        value=0 if m[1]=='no' else int(m[1].split()[-1] if m[1].startswith('only') else m[1].split()[0])
        return {'kind':'compare','left':count_expression(m[2]),'right':value,
                'comparison':'eq' if m[1] in {'no','only 1'} else 'ge' if m[1].endswith('more') else 'le'}
    m=re.fullmatch(r'this character has (\d+) ([¤⛉◊]) or (more|less)',text)
    if m:
        return {'kind':'compare','left':{'kind':'source_stat','stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[m[2]]},
                'right':int(m[1]),'comparison':'ge' if m[3]=='more' else 'le'}
    histories={
        'you played another character this turn':{'event':'played','other':True,'filter':{'type':'Character'}},
        'you played a song this turn':{'event':'played','filter':{'type':'Action','classification':'Song'}},
        'a character was banished in a challenge this turn':{'event':'banished_in_challenge','side':'any','filter':{'type':'Character'}},
        'an opposing character was banished in a challenge this turn':{'event':'banished_in_challenge','side':'opponent','filter':{'type':'Character'}},
        "a card left a player's discard this turn":{'event':'discard_left','side':'any'},
        'you got an ink drop this turn':{'event':'gain_drop'},
        'you put a card under this character this turn':{'event':'under_put','source':True},
    }
    if text in histories:
        return {'kind':'history',**histories[text]}
    if re.fullmatch(r'you removed an ink drop to play (?:him|her|them|this character|this action|this item)',text):
        return {'kind':'source_played_with_drop'}
    if text == "there's a card under this character":
        return {'kind':'source_has_under'}
    if text in {'this character has no damage','this character has no damage on them'}:
        return {'kind':'source_undamaged'}
    if text == 'this character has damage':
        return {'kind':'source_damaged'}
    if text == 'an opponent has more cards in their hand than you':
        return {'kind':'opponent_hand_larger'}
    if text == "there's a song card in your discard":
        return {'kind':'discard_song'}
    m = re.fullmatch(r'you have (an? |another |(\d+) or more (other )?)(?:(.+?) )?(characters?|items?|locations?) in play', text)
    if m:
        if m[4] and m[4] not in CLASSIFICATIONS and m[4] not in COLORS:
            return None
        return {'kind':'board_count', 'minimum': int(m[2] or 1), 'other': 'another' in m[1] or bool(m[3]),
                'type':m[5].rstrip('s').capitalize(), 'classification':m[4] if m[4] not in COLORS else None,
                'color':m[4] if m[4] in COLORS else None}
    m = re.fullmatch(r'you have a character named (.+) in play', text)
    if m:
        names=m[1].split(' or ')
        if not all(name in CARD_NAMES for name in names):
            return None
        return {'kind':'board_count','minimum':1,'type':'Character','names':names}
    m = re.fullmatch(r'an opponent has an? (exerted|damaged) character in play', text)
    if m:
        return {'kind':'opponent_character','state':m[1]}
    return None


def continuous_changes(text):
    # Only explicit supported keywords may carry reminder text. Stat-only text
    # does not discard arbitrary parenthetical requirements.
    if 'gain' in text:
        text=re.sub(r' \([^()]*\)','',text)
    stats,keywords={},{}
    text=text.replace(', and ',' and ').replace(', ',' and ')
    for part in text.split(' and '):
        part=re.sub(r'^(?:gets?|gains?) ','',part)
        m=re.fullmatch(r'([+-]\d+) ([¤⛉◊])',part)
        if m:
            key={'¤':'strength','⛉':'willpower','◊':'lore'}[m[2]]
            stats[key]=stats.get(key,0)+int(m[1])
            continue
        m=re.fullmatch(r'(Evasive|Rush|Ward|Support|Alert|Resist|Challenger|Reckless|Bodyguard|Adventurous|Singer)(?: [\+]?(\d+))?',part)
        if not m or (m[1] in {'Resist','Challenger','Singer'} and m[2] is None):
            return None
        value=int(m[2] or 1)
        keywords[m[1]]=keywords.get(m[1],0)+value if m[1] in {'Resist','Challenger'} else max(keywords.get(m[1],0),value)
    return {'changes':stats,'keywords':keywords}


def selector(text):
    text=text.strip()
    text=re.sub(r'^an? ','',text)
    text=text.replace(' and/or ',' or ')
    unnamed=re.fullmatch(r'(.+?) not named (.+)',text)
    if unnamed and unnamed[2] in CARD_NAMES and (parsed:=selector(unnamed[1])):
        return {**parsed,'not_names':[unnamed[2]]}
    text=re.sub(r'\b(characters|items|locations)\b',lambda m:m[1][:-1],text)
    text=text.replace('another chosen ','another ')
    if text.startswith('one of your '):
        parsed=selector(text[len('one of your '):])
        return {**parsed,'side':'own'} if parsed else None
    if text.startswith('your '):
        parsed=selector(text[5:])
        return {**parsed,'side':'own'} if parsed else None
    exact=re.fullmatch(r'(.+?) with cost (\d+)',text)
    if exact and (parsed:=selector(exact[1])):
        return {**parsed,'filter':{'stat':'cost','value':int(exact[2]),'comparison':'equal'}}
    if text in {'this character','him','her','them','he','she','they','this item','this location'}:
        return {'type':'Item' if text=='this item' else 'Location' if text=='this location' else 'Character','side':'own','self':True}
    for suffix,fields in [(' with a card under them',{'under':True}),(' with a card under it',{'under':True}),
                           (' at a location',{'at_location':True}),(' here',{'at_source':True})]:
        if text.endswith(suffix):
            child=selector(text[:-len(suffix)])
            return {**child,**fields} if child else None
    for wording,types in [('character, item, or location',['Character','Item','Location']),
                          ('character or location',['Character','Location']),('item or location',['Item','Location']),
                          ('character or item',['Character','Item'])]:
        if wording in text:
            child=selector(text.replace(wording,'character',1))
            return {**child,'types':types} if child else None
    if ' or ' in text and re.fullmatch(r'.+? or (?:character|item|location)(?: of yours)?',text):
        children=[selector(part) for part in text.split(' or ')]
        if all(children):
            if text.endswith(' of yours'):
                children=[{**child,'side':'own'} for child in children]
            elif text.startswith('opposing '):
                children=[{**child,'side':'opponent'} for child in children]
            if text.startswith('another '):
                children=[{**child,'other':True} for child in children]
            return {'type':'Character','side':'any','alternatives':children}
    shared=re.fullmatch(r'(.*?)([^ ]+) or ([^ ]+) character(.*)',text)
    if shared and shared[2] in CLASSIFICATIONS and shared[3] in CLASSIFICATIONS:
        children=[selector(shared[1]+tag+' character'+shared[4]) for tag in (shared[2],shared[3])]
        if all(children):
            return {'type':'Character','side':'any','alternatives':children}
    for tag in sorted(CLASSIFICATIONS,key=len,reverse=True):
        needle=tag+' character'
        if needle in text:
            parsed=selector(text.replace(needle,'character',1))
            return {**parsed,'classification':tag} if parsed and not parsed.get('classification') else None
    m=re.fullmatch(r'(.+) with (Boost|Singer|Evasive|Bodyguard|Support|Ward|Rush|Reckless|Alert|Resist|Challenger|Adventurous)',text)
    if m:
        parsed=selector(m[1])
        return {**parsed,'keyword':m[2]} if parsed else None
    m = re.fullmatch(r'(another )?(?:(opposing) )?(?:(damaged|ready|exerted) )?(character|item|location)( of yours)?(?: with (cost )?(\d+) ([¤⛉◊] )?or (less|more))?', text)
    if not m:
        return None
    result = {'type':m[4].capitalize(), 'side':'opponent' if m[2] else 'own' if m[5] else 'any',
              'other':bool(m[1]), 'state':m[3]}
    if m[7]:
        result['filter'] = {'stat':'cost' if m[6] else {'¤':'strength','⛉':'willpower','◊':'lore'}[(m[8] or '¤').strip()], 'value':int(m[7]), 'comparison':m[9]}
    return result


def card_subject(text):
    text=re.sub(r'\b(characters|items|locations|actions|songs)\b',lambda m:m[1][:-1],text)
    return re.sub(r'\b(character|item|location|action|song)\b(?! cards?\b)',r'\1 card',text,count=1)


def card_filter(text):
    text=re.sub(r'^(?:an? |one )','',text).rstrip('.')
    exact=re.search(r' with cost (\d+)$',text)
    if exact:
        child=card_filter(text[:exact.start()])
        return {**child,'exact_cost':int(exact[1])} if child is not None else None
    cost=re.search(r' with cost (\d+) or less$',text)
    if cost:
        child=card_filter(text[:cost.start()])
        return {**child,'max_cost':int(cost[1])} if child is not None else None
    named=re.search(r' named (.+)$',text)
    if named:
        # "X or a Y named N": the name belongs to the noun phrase it follows, not to X (Woody -
        # Leader of the Toys: "a Toy character card or a location card named Andy's Room").
        phrases=re.split(r' or (?=an? )',text[:named.start()])
        if len(phrases)>1:
            children=[card_filter(p) for p in phrases[:-1]]+[card_filter(phrases[-1]+text[named.start():])]
            return {'any_of':children} if all(c is not None for c in children) else None
        names=named[1].split(' or ')
        child=card_filter(text[:named.start()])
        return {**child,'names':names} if child is not None and all(n in CARD_NAMES for n in names) else None
    if ' or ' in text:
        parts=text.split(' or ')
        # The shared noun can be omitted in a keyword-or-type expression.
        if parts[0]=='character card with Singer' and parts[1]=='song card':
            return {'any_of':[{'type':'Character','keyword':'Singer'},{'type':'Action','classification':'Song'}]}
        if len(parts)==2 and parts[0] in CLASSIFICATIONS and parts[1].endswith(' character card'):
            parts[0]+=' character card'
        children=[card_filter(p+' card' if p in {'character','item','location','action','song'} else p) for p in parts]
        return {'any_of':children} if all(c is not None for c in children) else None
    result={}
    named=re.search(r' named (.+)$',text)
    if named:
        if named[1] not in CARD_NAMES:
            return None
        result['names']=[named[1]]; text=text[:named.start()]
    cost=re.search(r' with cost (\d+) or less$',text)
    if cost:
        result['max_cost']=int(cost[1]); text=text[:cost.start()]
    keyword=re.search(r' with (Singer|Evasive|Ward|Rush|Boost|Support|Bodyguard|Reckless|Alert|Resist|Challenger|Adventurous)$',text)
    if keyword:
        result['keyword']=keyword[1]; text=text[:keyword.start()]
    if text in {'card','cards'}:
        return result
    m=re.fullmatch(r'(?:(.+?) )?(character|item|location|song|action) cards?',text)
    if not m or m[1] and m[1] not in CLASSIFICATIONS and m[1] not in COLORS:
        return None
    result['type']='Action' if m[2]=='song' else m[2].capitalize()
    if m[2]=='song':
        result['classification']='Song'
    elif m[1]:
        result['color' if m[1] in COLORS else 'classification']=m[1]
    return result


def event_trigger(text):
    limit=None; during=None
    m=re.match(r'(Once|Twice) (?:during your turn|per turn), ',text)
    if m:
        limit=1 if m[1]=='Once' else 2
        during='own' if 'during your turn' in m[0] else None
        text=text[m.end():]
    for prefix,value in [('During your turn, ','own'),("During opponents' turns, ",'opponent')]:
        if text.startswith(prefix):
            during=value; text=text[len(prefix):]
    prefixes={
        'Whenever a card is put into your inkwell, ':('inkwell_entered',{}),
        'Whenever you put a card into your inkwell, ':('inkwell_entered',{}),
        'When you play this character and whenever he quests, ':('played_quested',{'self':True}),
        'Whenever you play a song, ':('played',{'filter':{'type':'Action','classification':'Song'}}),
        'Whenever you play an action, ':('played',{'filter':{'type':'Action'}}),
        'Whenever you play an item, ':('played',{'filter':{'type':'Item'}}),
        'Whenever you play a character, ':('played',{'filter':{'type':'Character'}}),
        'Whenever an opponent plays a song, ':('played',{'side':'opponent','filter':{'type':'Action','classification':'Song'}}),
        'Whenever one of your characters challenges another character, ':('challenges',{'filter':{'type':'Character'},'other_type':'Character'}),
        'Whenever a character quests while here, ':('quested',{'here':True,'side':'any'}),
        'Whenever you put a card under this character, ':('under_put',{'self':True}),
        'Whenever an opposing character becomes exerted, ':('exerted',{'side':'opponent','filter':{'type':'Character'}}),
        'Whenever you draw a card, ':('draw',{}),
        'Whenever this character exerts, ':('exerted',{'self':True}),
        'Whenever this character sings a song, ':('sung',{'self':True}),
        'Whenever this character sings a song with Sing Together, ':('sung',{'self':True,'together':True}),
        'Whenever this character moves to a location, ':('moved',{'self':True}),
        'Whenever a character moves here, ':('moved',{'here':True}),
        # The card goes under one of your characters or locations, never an item (The Black
        # Cauldron, "Put a character card from your discard under this item faceup"): Tamatoa -
        # Seeker of Shine, Webby's Diary, Ares - God of War, Magica De Spell - Spiteful Sorceress.
        # The card text names the hosts (1.2.1).
        'Whenever you put a card under one of your characters or locations, ':('under_put',{'filter':{'any_of':[{'type':'Character'},{'type':'Location'}]}}),
        'Whenever one of your characters quests, ':('quested',{'filter':{'type':'Character'}}),
        'Whenever one of your other characters is banished, ':('banished',{'other':True,'filter':{'type':'Character'}}),
        'Whenever one of your characters is banished, ':('banished',{'filter':{'type':'Character'}}),
        'When this character is banished, ':('banished',{'self':True}),
        'When this item is banished, ':('banished',{'self':True}),
        'When this location is banished, ':('banished',{'self':True}),
        'When this item leaves play, ':('leaves',{'self':True}),
        'When this location leaves play, ':('leaves',{'self':True}),
        'When this character quests, ':('quested',{'self':True}),
        'When this character is banished in a challenge, ':('banished_in_challenge',{'self':True}),
        'Whenever this character challenges another character, ':('challenges',{'self':True,'other_type':'Character'}),
        'Whenever this character challenges, ':('challenges',{'self':True}),
        'Whenever this character is challenged, ':('challenged',{'self':True}),
        'Whenever this character banishes another character in a challenge, ':('banish_in_challenge',{'self':True,'victim_type':'Character'}),
        'At the start of your turn, ':('turn_start',{}),
        'At the end of your turn, ':('turn_end',{}),
        'At the end of the turn, ':('turn_end',{'side':'any'}),
        'Whenever you remove an ink drop, ':('drop_removed',{}),
        'Whenever you remove 1 or more ink drops, ':('drops_removed',{}),
        'Whenever you get an ink drop, ':('gain_drop',{}),
        'Whenever you get 1 or more ink drops, ':('gain_drops',{}),
        'Whenever you remove 1 or more damage from one of your characters, ':('healed',{'by_owner':True,'filter':{'type':'Character'}}),
    }
    # Once/During prefixes can leave a lower-case "whenever" in printed text.
    text=text[:1].upper()+text[1:]
    for prefix,(event,extra) in prefixes.items():
        if text.startswith(prefix):
            return {'events':['played','quested'] if event=='played_quested' else [event],'side':'own','during':during,**extra},limit,text[len(prefix):]
    m=re.match(r'Whenever you play an? (.+?) character, ',text)
    if m and m[1] in CLASSIFICATIONS:
        return {'events':['played'],'side':'own','during':during,'filter':{'type':'Character','classification':m[1]}},limit,text[m.end():]
    m=re.match(r'Whenever you pay (\d+) ⬡ or less to play a (card|character|non-character), ',text)
    if m:
        return {'events':['played'],'side':'own','during':during,'max_paid':int(m[1]),
                **({'filter':{'type':'Character'}} if m[2]=='character' else {'not_type':'Character'} if m[2]=='non-character' else {})},limit,text[m.end():]
    m=re.match(r'Whenever you play another (.+?) character, ',text)
    if m and m[1] in CLASSIFICATIONS:
        return {'events':['played'],'side':'own','during':during,'other':True,'filter':{'type':'Character','classification':m[1]}},limit,text[m.end():]
    m=re.match(r'Whenever one of your (.+?) characters quests, ',text)
    if m and m[1] in CLASSIFICATIONS:
        return {'events':['quested'],'side':'own','during':during,'filter':{'type':'Character','classification':m[1]}},limit,text[m.end():]
    return None


def compile_effect(a):
    if a.get('type')=='action':
        a={**a,'effect':re.sub(r'^[Tt]hen, ','',lab.clean(a.get('effect','')))}
        a['effect']=re.sub(r'^([Yy]ou may )?[Dd]iscard a card to ',lambda m:(m[1] or '')+'choose and discard a card to ',a['effect'])
    if a.get('type')=='triggered':
        from event_patterns import compile_event_pattern
        preferred=compile_event_pattern(a)
        if preferred is not None:
            return preferred
    result=_compile_native(a)
    if result is not None:
        return result
    if a['type']=='activated' and a.get('costs'):
        shell=_compile_native({**a,'effect':'Draw a card.'})
        child=compile_effect({'type':'action','effect':a.get('effect','')})
        if shell and child:
            child.update(trigger='activate',cost=shell['cost'])
            return child
    from reveal_rules import compile_reveal
    from floating import compile_floating
    from extra_patterns import compile_extra
    from batch_rules import compile_batch
    from replacement_rules import compile_replacement
    from event_patterns import compile_event_pattern
    from movement_rules import compile_movement
    from static_rules import compile_static_rule
    from zone_rules import compile_zone
    from control_rules import compile_control
    from classification_rules import compile_classification
    from shift_rules import compile_shift_variant
    from play_rules import compile_play_rule
    from damage_rules import compile_damage_rule
    from linked_rules import compile_linked
    from choice_rules import compile_choice
    from cost_patterns import compile_cost_pattern
    from ink_rules import compile_ink
    from applied_rules import compile_applied
    from chosen_rules import compile_chosen
    from target_rules import compile_target_rule
    return compile_reveal(a) or compile_floating(a) or compile_extra(a) or compile_batch(a) or compile_replacement(a) or compile_event_pattern(a) or compile_movement(a) or compile_static_rule(a) or compile_zone(a) or compile_control(a) or compile_classification(a) or compile_shift_variant(a) or compile_play_rule(a) or compile_damage_rule(a) or compile_linked(a) or compile_choice(a) or compile_cost_pattern(a) or compile_ink(a) or compile_applied(a) or compile_target_rule(a) or compile_chosen(a)


def _compile_native(a):
    t = re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect', '')))
    kind = a['type']
    if kind=='action':
        t=re.sub(r'^[Tt]hen, ','',t)
    if kind=='static':
        t=re.sub(r'^(?:It|He|She|They) (?=gets?|gains?|can)', 'This character ',t)
    if kind=='activated' and not a.get('costs') and (limited:=re.fullmatch(r'(Once|Twice) (?:during your turn|per turn), (.+)',t)):
        child=compile_effect({'type':'action','effect':limited[2]})
        if child:
            child.update(trigger='activate',limit=1 if limited[1]=='Once' else 2)
            return child
    if kind=='triggered' and (subscription:=event_trigger(t)):
        listen,limit,body=subscription
        child=compile_effect({'type':'action','effect':body})
        if child:
            child.update(trigger='event',listen=listen)
            if limit:
                child['limit']=limit
            return child
    if kind == 'static':
        m=re.fullmatch(r'This character (gains? .+?) and can challenge ready characters(?: this turn)?\.',t)
        if m and (changes:=continuous_changes(m[1])):
            return {'static':'continuous','scope':'self',**changes,'permissions':{'challenge_ready':True}}
        if t=="This character can't be challenged.":
            return {'static':'continuous','scope':'self','changes':{},'keywords':{},'restrictions':{'be_challenged':True}}
        m=re.fullmatch(r'All characters at that location (.+)\.',t)
        if m and (changes:=continuous_changes(m[1])):
            return {'static':'continuous','scope':'same_location',**changes}
        # Anna - Soothing Sister's UNUSUAL TRANSFORMATION: "If a card left a player's discard this
        # turn, this card gains Shift 0 ⬡. (You may pay 0 ⬡ to play this on top of one of your
        # characters named Anna.)"; her newest printing (1.1.5) reads "this character gains Shift
        # 0 ⬡." with no reminder. "This character" names the card where the ability applies, in
        # hand too (6.1.12, Example A: "to play this character"). Shift goes onto a character
        # with the same name as this card (8.10.1), and reminder text isn't rules text (1.1.7):
        # without a reminder the names are the card's own, which compile_catalog fills in
        # (`default_names`, as for a keyword "Shift N ⬡" printed without one).
        m=re.fullmatch(r'If (.+?), this (?:card|character) gains Shift (\d+) ⬡\.',t)
        if m and (predicate:=condition(m[1])):
            reminder=lab.clean(a.get('fullText',''))
            onto=re.search(r'on top of one of your characters named (.+?)\.',reminder)
            if onto and all(n in CARD_NAMES for n in onto[1].split(' or ')):
                return {'static':'shift_option','condition':predicate,'amount':int(m[2]),'names':onto[1].split(' or ')}
            if not re.search(r'\([^()]*\)',reminder):
                return {'static':'shift_option','condition':predicate,'amount':int(m[2]),'names':[],'default_names':True}
        m=re.fullmatch(r'Once during your turn, you pay (\d+) ⬡ less for the next (character|item|action) you play this turn\.',t)
        if m:
            return {'static':'payment_modifier','scope':'friendly','filter':{'type':m[2].capitalize()},'amount':int(m[1]),'limit':1}
        m=re.fullmatch(r'This character can\x27t (quest or challenge|quest) unless (.+)\.',t)
        if m and (predicate:=condition(m[2].replace('you put a card under him','you put a card under this character'))):
            return {'static':'continuous','scope':'self','changes':{},'keywords':{},
                    'condition':{'kind':'not','value':predicate},
                    'restrictions':{k:True for k in (['quest','challenge'] if m[1]=='quest or challenge' else ['quest'])}}
        m=re.fullmatch(r'(This character|Your other (.+?) characters) can\x27t be dealt damage(?: unless (?:he\x27s|they\x27re) being challenged)?\.',t)
        if m and (not m[2] or m[2] in CLASSIFICATIONS):
            return {'static':'continuous','scope':'friendly' if m[2] else 'self','other':bool(m[2]),'classification':m[2],
                    'changes':{},'keywords':{},'restrictions':{'damage_dealt':True},
                    **({'target_not_challenged':True} if 'unless' in t else {})}
        granted=re.fullmatch(r'(.+?) gains? “(.+?)”(?: while here)?\.?',t)
        if granted:
            subject,words=granted[1],granted[2]
            words=words if words.endswith('.') else words+'.'
            if ' — ' in words:
                costs,body=words.split(' — ',1)
                child=compile_effect({'type':'activated','costs':costs.split(', '),'effect':body})
            else:
                child=compile_effect({'type':'triggered','effect':words})
            if child:
                if t.endswith(' while here.') and subject=='Characters':
                    return {'static':'continuous','scope':'here','changes':{},'keywords':{},'effects':[child]}
                m=re.fullmatch(r'Your (other )?(.+)',subject)
                if m and (match:=card_filter(card_subject(m[2]))) is not None:
                    return {'static':'continuous','scope':'friendly','type':match.get('type','Character'),
                            'filter':match,'other':bool(m[1]),'changes':{},'keywords':{},'effects':[child]}
                m=re.fullmatch(r'(?:This character|[Hh]e|[Ss]he|[Tt]hey)(?: (gets? .+?) and)?',subject)
                if m and (changes:=continuous_changes(m[1]) if m[1] else {'changes':{},'keywords':{}}) is not None:
                    return {'static':'continuous','scope':'self',**changes,'effects':[child]}
        if t=='You pay 1 ⬡ less to shift a character on top of this character.':
            return {'static':'shift_discount','amount':1}
        m=re.fullmatch(r'Your (exerted|Toy) characters can move here for free\.',t)
        if m:
            return {'static':'move_payment','free':True,'filter':{'classification':'Toy'} if m[1]=='Toy' else {},'state':'exerted' if m[1]=='exerted' else None}
        if t=='You pay 1 ⬡ less to move your characters to a location.':
            return {'static':'move_payment','amount':1,'global':True}
        if t=='You pay 2 ⬡ less to move a character of yours here.':
            return {'static':'move_payment','amount':2}
        m=re.fullmatch(r'This (?:character|item) (enters|may enter) play (exerted|with (\d+) damage)\.',t)
        if m and (m[1]=='enters' or m[2]=='exerted'):
            return {'static':'entry','exerted':m[2]=='exerted','optional':m[1]=='may enter','damage':int(m[3] or 0)}
        m=re.fullmatch(r'This character can\x27t (quest|challenge|move to locations|⟳ to sing songs|sing songs without Sing Together|ready at the start of your turn)\.',t)
        if m:
            key={'move to locations':'move','⟳ to sing songs':'sing','sing songs without Sing Together':'sing_alone',
                 'ready at the start of your turn':'ready_start'}.get(m[1],m[1])
            return {'static':'continuous','scope':'self','changes':{},'keywords':{},'restrictions':{key:True}}
        if t=="This character can quest the turn he's played.":
            return {'static':'continuous','scope':'self','changes':{},'keywords':{},'permissions':{'quest_drying':True}}
        m=re.fullmatch(r'Your (other )?(.+?) (get|gain) (.+)\.',t)
        if m and (match:=card_filter(card_subject(m[2]))) is not None and (changes:=continuous_changes(m[3]+' '+m[4])):
            # A keyword cannot grant itself through its own filter. Such patterns
            # require dependency handling rather than recursive evaluation.
            if match.get('keyword') not in changes['keywords']:
                return {'static':'continuous','scope':'friendly','type':match.get('type','Character'),
                        'other':bool(m[1]),'filter':match,**changes}
        m=re.fullmatch(r'[Ee]ach opposing (damaged )?character(?: with cost (\d+) or less)? (gets .+)\.',t)
        if m and (changes:=continuous_changes(m[3])):
            return {'static':'continuous','scope':'opposing','state':'damaged' if m[1] else None,
                    'filter':{'max_cost':int(m[2])} if m[2] else {},**changes}
        m=re.fullmatch(r'(?:While|If) (.+?), (.+)',t)
        if m and (predicate:=condition(m[1])):
            body=m[2]
            # After a condition about the characters here, "they" are those characters, not this
            # card (6.1.13.5 "while here" and its Example B): Andy's Room - Home Base, "While you
            # have only 1 character here, they get +2 ⛉ and +1 ◊."
            here=re.fullmatch(r'(?:they|he|she) (.+?)\.?',body) if re.search(r'\bcharacters? here$',m[1]) else None
            if here:
                body='Characters '+here[1]+' while here.'
            child=compile_effect({'type':'static','effect':body[:1].upper()+body[1:]})
            if child:
                child['condition']={'kind':'and','values':[predicate,child['condition']]} if child.get('condition') else predicate
                return child
        m=re.fullmatch(r'During (your turn|opponents\x27 turns|each opponent\x27s turn), (.+)',t)
        if m:
            child=compile_effect({'type':'static','effect':m[2][:1].upper()+m[2][1:]})
            if child:
                predicate={'kind':'your_turn' if m[1]=='your turn' else 'opponent_turn'}
                child['condition']={'kind':'and','values':[predicate,child['condition']]} if child.get('condition') else predicate
                return child
        m=re.fullmatch(r'This (?:character|location) (.+?) for each (.+)\.',t)
        if m and (count:=count_expression(m[2])) and (changes:=continuous_changes(m[1])):
            return {'static':'continuous','scope':'self',
                    'changes':{k:{'kind':'multiply','factor':v,'value':count} for k,v in changes['changes'].items()},
                    'keywords':{k:{'kind':'multiply','factor':v,'value':count} for k,v in changes['keywords'].items()}}
        m=re.fullmatch(r'This (?:character|location) (gets? .+|gains? .+|has .+)\.',t)
        if m and (changes:=continuous_changes(re.sub(r'^has ','gains ',m[1]))):
            return {'static':'continuous','scope':'self',**changes}
        m=re.fullmatch(r'(?:(.+?) )?[Cc]haracters (.+?) while here\.',t)
        if m and (not m[1] or m[1] in CLASSIFICATIONS) and (changes:=continuous_changes(m[2])):
            return {'static':'continuous','scope':'here','classification':m[1],**changes}
        m=re.fullmatch(r'Your (other )?(?:(.+?) )?(characters|locations|items)(?: named (.+?))? (get|gain) (.+)\.',t)
        if m and (not m[2] or m[2] in CLASSIFICATIONS) and (not m[4] or m[4] in CARD_NAMES) and (changes:=continuous_changes(m[5]+' '+m[6])):
            return {'static':'continuous','scope':'friendly','other':bool(m[1]),'type':m[3].rstrip('s').capitalize(),
                    'classification':m[2],'names':[m[4]] if m[4] else [],**changes}
        m=re.fullmatch(r'(?:(If|While) (.+?), )?[Yy]ou pay (\d+) ⬡ less to play (.+)\.',t)
        if m:
            predicate=condition(m[2]) if m[2] else None
            subject=m[4]
            own=subject in {'this character','this item','this action','this location'}
            match={} if own else card_filter(card_subject(subject))
            if (not m[2] or predicate) and match is not None:
                return {'static':'payment_modifier','scope':'self' if own else 'friendly',
                        'amount':int(m[3]),'filter':match,'condition':predicate}
        m=re.fullmatch(r'For each (.+), you pay (\d+) ⬡ less to play this (character|item|action|location)( using (?:her|his|their) Shift ability)?\.',t)
        if m and (count:=count_expression(m[1])):
            return {'static':'payment_modifier','scope':'self','filter':{},'shift_only':bool(m[4]),
                    'amount':{'kind':'multiply','factor':int(m[2]),'value':count}}
        m=re.fullmatch(r'This character gets ([+-]\d+) ([¤⛉◊]) for each (.+)\.',t)
        if m and (count:=count_expression(m[3])):
            return {'static':'continuous','scope':'self','changes':{
                {'¤':'strength','⛉':'willpower','◊':'lore'}[m[2]]:{'kind':'multiply','factor':int(m[1]),'value':count}},'keywords':{}}
        if t == "If you have 3 or more cards in your hand, this character can't ready.":
            return {'static':'cannot_ready_hand_at_least', 'amount':3}
        if t == "If this is your first turn and you're not the first player, you pay 1 ⬡ less to play this character.":
            return {'static':'underdog_discount', 'amount':1}
        m=re.fullmatch(r'(?:While|If) (.+?), (?:this character|he|she|they) (.+?)\.(?: (\([^()]*\)))?',t)
        if m:
            predicate=condition(m[1])
            changes=continuous_changes(m[2]+(' '+m[3] if m[3] else ''))
            if predicate and changes:
                return {'static':'continuous','scope':'self','condition':predicate,**changes}
        m=re.fullmatch(r'During (your turn|opponents\x27 turns), this character (.+?)\.(?: (\([^()]*\)))?',t)
        if m:
            changes=continuous_changes(m[2]+(' '+m[3] if m[3] else ''))
            if changes:
                return {'static':'continuous','scope':'self','condition':{'kind':'your_turn' if m[1]=='your turn' else 'opponent_turn'},**changes}
        m=re.fullmatch(r'Your (other )?(?:(.+?) )?characters (get|gain) (.+?)\.(?: (\([^()]*\)))?',t)
        if m:
            if m[2] and m[2] not in CLASSIFICATIONS:
                return None
            changes=continuous_changes(m[3]+' '+m[4]+(' '+m[5] if m[5] else ''))
            if changes:
                return {'static':'continuous','scope':'friendly','other':bool(m[1]),'classification':m[2],**changes}
    if kind == 'keyword':
        k = a.get('keyword')
        if isinstance(k,str) and k.endswith(' Shift') and k[:-6] in CLASSIFICATIONS and type(a.get('keywordValueNumber')) is int:
            return {'static':'shift_option','filter':{'type':'Character','classification':k[:-6]},
                    'amount':a['keywordValueNumber'],'names':[]}
        if k in KEYWORDS:
            numeric = {'Challenger', 'Resist', 'Singer', 'Shift', 'Boost','Sing Together'}
            number = a.get('keywordValueNumber') if k in numeric else 1
            if k in numeric and (type(number) is not int or number < 0):
                return None
            result={'keyword': k, 'value': number}
            if k=='Shift':
                target=re.fullmatch(r'You may pay (\d+) ⬡ to play this on top of one of your characters named (.+)\.',lab.clean(a.get('reminderText','')))
                # A keyword line with no reminder: "Shift 5 ⬡", or "Shift 5" as Mulan - Elite
                # Archer's newest printing (1.1.5) prints it. Its number is the Shift cost and it
                # goes onto a character with the same name as this card (8.10.1); reminder text
                # isn't rules text (1.1.7), so the names come from the card's name.
                printed=re.fullmatch(r'Shift (\d+)(?: ⬡)?',lab.clean(a.get('fullText','')))
                if not target and not a.get('reminderText') and printed and int(printed[1])==number:
                    result['default_names']=True
                    result['onto_names']=[]
                    return result
                if not target or int(target[1])!=number:
                    return None
                result['onto_names']=target[2].split(' or ')
            return result
        return None
    cost = {}
    trigger = 'action' if kind == 'action' else None
    if kind == 'activated':
        trigger = 'activate'
        for c in a.get('costs', []):
            if c == '⟳':
                cost['exert'] = True
            elif re.fullmatch(r'\d+ ⬡', c):
                cost['ink'] = int(c.split()[0])
            elif c in {'Banish this item','Banish this character'}:
                cost.setdefault('extra',[]).append({'kind':'banish','self':True})
            elif (m:=re.fullmatch(r'(?:Choose and discard|Discard) a( character|n item)? card',c)):
                match=card_filter((m[1].strip().removeprefix('n ')+' ' if m[1] else '')+'card')
                cost.setdefault('extra',[]).append({'kind':'discard','filter':match})
            elif (m:=re.fullmatch(r'Banish (?:one|2) of your (other )?(items|characters)',c)):
                cost.setdefault('extra',[]).append({'kind':'banish','count':2 if c.startswith('Banish 2') else 1,
                    'other':bool(m[1]),'filter':{'type':m[2].rstrip('s').capitalize()}})
            elif c=='Banish chosen character of yours':
                cost.setdefault('extra',[]).append({'kind':'banish','filter':{'type':'Character'}})
            elif (m:=re.fullmatch(r'⟳ one of your (?:(.+?) )?(characters|items)',c)) and (not m[1] or m[1] in CLASSIFICATIONS):
                cost.setdefault('extra',[]).append({'kind':'exert','filter':{'type':m[2].rstrip('s').capitalize(),
                    **({'classification':m[1]} if m[1] else {})}})
            elif c=='Deal 1 damage to this character':
                cost.setdefault('extra',[]).append({'kind':'damage','self':True,'amount':1})
            else:
                return None
        if not a.get('costs'):
            return None
    if kind == 'triggered':
        dual = re.fullmatch(r'When you play this character and when (?:he|she|they) leaves play, (.+)', t)
        if dual:
            trigger, t = 'played_or_leaves', dual[1]
        else:
            for prefix, event in [('When you play this character, ', 'played'),
                                  ('When you play this item, ', 'played'),
                                  ('When you play this location, ', 'played'),
                                  ('Whenever this character quests, ', 'quests'),
                                  ('When this character leaves play, ', 'leaves')]:
                if t.startswith(prefix):
                    trigger, t = event, t[len(prefix):]
                    break
    if not trigger:
        return None
    if kind=='triggered':
        child=compile_effect({'type':'action','effect':t})
        if child:
            child.update(trigger=trigger,cost=cost)
            return child
    # A leading condition belongs to its sentence, not to later independent
    # effects. References such as "If you do" require their dedicated grammar.
    leading_parts=re.split(r'(?<=\.) (?=[A-Z])',t)
    if t.startswith(('If ','if ')) and len(leading_parts)>1 and not any(
            part.startswith(('If you do','They ','He ','She ','Put the rest','Otherwise')) for part in leading_parts[1:]):
        combined=_sentence_sequence(leading_parts,trigger,cost)
        if combined:
            return combined
    conditional = re.fullmatch(r'[Ii]f (.+?), (.+)', t)
    if conditional:
        predicate = condition(conditional[1])
        child = compile_effect({'type':'action', 'effect':conditional[2]})
        if predicate and child:
            child.update(trigger=trigger, cost=cost, condition=predicate)
            return child
    optional = t[:8].lower()=='you may '
    body = t[8:] if optional else t
    body=re.sub(r'^[Tt]hen, ','',body)
    body=re.sub(r'^[Yy]ou gain ','Gain ',body)
    body=re.sub(r'^[Aa]nother chosen ','Chosen another ',body)
    m=re.fullmatch(r'[Cc]hoose and discard (an? .+?) to (.+)',body)
    if m and (match:=card_filter(m[1])) is not None:
        child=compile_effect({'type':'action','effect':m[2]})
        if child:
            if len(child['operations'])==1 and child['operations'][0]['op']=='damage':
                return effect(trigger,[{**child['operations'][0],'op':'discard_for_damage','filter':match}],optional,cost)
            if not any(op['op'] in {'damage','damage_all'} for op in child['operations']):
                return effect(trigger,[{'op':'discard_payment','filter':match,'operations':child['operations']}],optional,cost)
    m=re.fullmatch(r'[Ee]ach player may draw (a|\d+) cards?\.',body)
    if m:
        return effect(trigger,[{'op':'player_draw','side':side,'amount':1 if m[1]=='a' else int(m[1]),'optional':True} for side in ['active','nonactive']],optional,cost)
    m=re.fullmatch(r'[Cc]hosen player draws (a|\d+) cards?\.',body)
    if m:
        return effect(trigger,[{'op':'player_draw','side':'any','amount':1 if m[1]=='a' else int(m[1])}],optional,cost)
    m=re.fullmatch(r'[Ee]ach opponent draws (a|\d+) cards?\.',body)
    if m:
        return effect(trigger,[{'op':'player_draw','side':'opponent','amount':1 if m[1]=='a' else int(m[1])}],optional,cost)
    m=re.fullmatch(r'[Yy]ou and another chosen player each get (\d+) ink drops?\.',body)
    if m:
        return effect(trigger,[{'op':'gain_drops','amount':int(m[1]),'side':'both'}],optional,cost)
    m=re.fullmatch(r'[Gg]ain lore equal to the ◊ of (.+?) in your discard\. If you do, put that card on the bottom of your deck\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'zone_card','zone':'discard','filter':match,'destination':'deck','reward_lore':True}],optional,cost)
    m=re.fullmatch(r'[Pp]ut the top card of your deck facedown under (.+)\.',body)
    if m and (target:=selector(m[1])):
        return effect(trigger,[{'op':'under_top','selector':target}],optional,cost)
    if body in {'return this card to your hand.','Return this card to your hand.'}:
        return effect(trigger,[{'op':'zone_source_return'}],optional,cost)
    m=re.fullmatch(r'[Pp]ut that card(?: from your discard)? into your inkwell facedown( and exerted)?\.',body)
    if m:
        return effect(trigger,[{'op':'recover_event','reference':'event','destination':'inkwell','exerted':bool(m[1])}],optional,cost)
    m=re.fullmatch(r'[Pp]ut (.+?) from your discard under this item faceup\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'zone_card','zone':'discard','filter':match,'destination':'under','faceup':True}],optional,cost)
    if body in {'this character takes no damage from the challenge.','he takes no damage from the challenge.',
                'she takes no damage from the challenge.'}:
        return effect(trigger,[{'op':'self_op','operation':{'op':'apply','duration':'this_challenge','restrictions':{'challenge_damage':True}}}],optional,cost)
    m=re.fullmatch(r'[Pp]ut (.+?) from chosen player\x27s discard on the bottom of their deck\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'zone_card','zone':'discard','side':'any','filter':match,'destination':'deck'}],optional,cost)
    m=re.fullmatch(r'[Ss]huffle (.+?) from chosen player\x27s discard into their deck\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'zone_card','zone':'discard','side':'any','filter':match,'destination':'deck','shuffle':True}],optional,cost)
    m=re.fullmatch(r'[Pp]ut (.+?) from your hand into your inkwell facedown( and exerted)?\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'zone_card','zone':'hand','filter':match,'destination':'inkwell','exerted':bool(m[2])}],optional,cost)
    m=re.fullmatch(r'[Pp]ut (.+?) from your discard on the top of your deck\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'zone_card','zone':'discard','filter':match,'destination':'top'}],optional,cost)
    m=re.fullmatch(r'[Pp]ut all (.+?) from your discard on the bottom of your deck in any order\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'zone_card','zone':'discard','filter':match,'destination':'deck','all':True}],optional,cost)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to chosen (.+?)\. If that character has damage, deal (\d+) damage instead\.',body)
    if m and (target:=selector(m[2])):
        return effect(trigger,[{'op':'damage','selector':target,'amount':int(m[1]),'damaged_amount':int(m[3])}],optional,cost)
    m=re.fullmatch(r'(.+?\.) If you do, (.+)',body)
    if m:
        first=compile_effect({'type':'action','effect':m[1]})
        following=compile_effect({'type':'action','effect':m[2]})
        if first and following and first['operations'][-1]['op'] in {'gain_drops','heal','return_hand','ready','move_free'}:
            continuation=[{'op':'optional','operations':following['operations']}] if following['optional'] else following['operations']
            return effect(trigger,first['operations']+[{**o,'requires_previous':True} for o in continuation],optional,cost)
    m=re.fullmatch(r'[Ee]ach opponent chooses and (banishes|exerts) one of their (ready )?characters\.',body)
    if m:
        return effect(trigger,[{'op':'player_choose','side':'opponent','selector':{'type':'Character','side':'own','state':'ready' if m[2] else None},
                                'operations':[{'op':'banish' if m[1]=='banishes' else 'exert'}]}],optional,cost)
    m=re.fullmatch(r'[Ee]xert up to (\d+) chosen (.+?)\. They can\x27t ready at the start of their next turn\.',body)
    if m and (target:=selector(m[2].rstrip('s'))):
        return effect(trigger,[{'op':'choose_group','selector':target,'maximum':int(m[1]),'operations':[
            {'op':'exert'},{'op':'apply','duration':'target_next_ready','restrictions':{'ready':True}}]}],optional,cost)
    m=re.fullmatch(r'[Bb]anish up to (\d+) chosen (.+?)\.',body)
    if m and (target:=selector(m[2])):
        return effect(trigger,[{'op':'choose_group','selector':target,'maximum':int(m[1]),'operations':[{'op':'banish'}]}],optional,cost)
    m=re.fullmatch(r'[Uu]p to (\d+) chosen (.+?) (gets? .+?|gains? .+?) (this turn|until the start of your next turn)\.',body)
    if m and (target:=selector(m[2])) and (changes:=continuous_changes(m[3])):
        return effect(trigger,[{'op':'choose_group','selector':target,'maximum':int(m[1]),'operations':[
            {'op':'apply','duration':'this_turn' if m[4]=='this turn' else 'next_start',**changes}]}],optional,cost)
    m=re.fullmatch(r'(.+?\.) If you removed damage this way, (.+)',body)
    if m:
        first=compile_effect({'type':'action','effect':m[1]})
        following=compile_effect({'type':'action','effect':m[2]})
        if first and following and first['operations'][-1]['op']=='heal':
            continuation=[{'op':'optional','operations':following['operations']}] if following['optional'] else following['operations']
            return effect(trigger,first['operations']+[{**o,'requires_previous':True} for o in continuation],optional,cost)
    m=re.fullmatch(r'[Ll]ook at the top (\d+) cards of your deck and put them back in any order\.',body)
    if m:
        return effect(trigger,[{'op':'look','count':int(m[1]),'take':0,'rest':'top'}],optional,cost)
    m=re.fullmatch(r'[Rr]eady (?:chosen )?(.+?)\. (?:If you do, (?:they|he|she|that character)|They|He|She) can\x27t quest( or challenge)? for the rest of this turn\.',body)
    if m and (target:=selector(m[1].lower() if m[1].startswith('This') else m[1])):
        return effect(trigger,[{'op':'ready','selector':target,'no_quest':True,'no_challenge':bool(m[2]),
                                'restriction_conditional':'If you do' in body}],optional,cost)
    # "Ready your other Princess characters. They can't quest for the rest of this turn." (Moana -
    # Of Motunui's WE CAN FIX IT, oldest printing): every match is readied and each is restricted,
    # the second sentence being independent. Her newest printing (1.1.5): "ready your other exerted
    # Princess characters. If you do, they can't quest for the rest of this turn." selects only the
    # exerted ones, and "[A]. If you do, [B]" restricts a character only if [A] readied it (6.1.5.1).
    m=re.fullmatch(r'[Rr]eady your (other )?(exerted )?(?:(.+?) )?characters\. (They|If you do, they) can\x27t quest for the rest of this turn\.',body)
    if m and (not m[3] or m[3] in CLASSIFICATIONS):
        return effect(trigger,[{'op':'group','selector':{'type':'Character','side':'own','other':bool(m[1]),'classification':m[3],
                                                         **({'state':'exerted'} if m[2] else {})},
                                'operations':[{'op':'ready','no_quest':True,
                                               **({'restriction_conditional':True} if m[4]!='They' else {})}]}],optional,cost)
    m=re.fullmatch(r'[Dd]raw cards equal to the damage on chosen (.+?), then banish them\.',body)
    if m and (target:=selector(m[1])):
        return effect(trigger,[{'op':'draw','selector':target,'amount':{'kind':'context','key':'target_damage'}},
                               {'op':'banish','ref':'last_target'}],optional,cost)
    m=re.fullmatch(r'[Ee]ach (opponent|player) (?:chooses and discards|discards) (a|\d+) cards?\.',body)
    if m:
        amount=1 if m[2]=='a' else int(m[2])
        return effect(trigger,[{'op':'discard_player','side':'opponent','amount':amount}] if m[1]=='opponent' else
                      [{'op':'discard_player','side':'active','amount':amount},{'op':'discard_player','side':'nonactive','amount':amount}],optional,cost)
    m=re.fullmatch(r'(?:[Cc]hosen opponent|[Tt]he challenging player|[Tt]hey) chooses? and discards? (a|\d+) cards?\.',body)
    if m:
        return effect(trigger,[{'op':'discard_player','side':'opponent','amount':1 if m[1]=='a' else int(m[1])}],optional,cost)
    m=re.fullmatch(r'[Ee]ach opponent chooses and discards a card for each card that was under (him|her|them)\.',body)
    if m:
        return effect(trigger,[{'op':'discard_player','side':'opponent','amount':{'kind':'under_count'}}],optional,cost)
    if body=='Each player draws a card.':
        return effect(trigger,[{'op':'draw_both','amount':1}],optional,cost)
    m=re.fullmatch(r'[Yy]ou and another chosen player each draw (a|\d+) cards?\.',body)
    if m:
        return effect(trigger,[{'op':'draw_both','amount':1 if m[1]=='a' else int(m[1])}],optional,cost)
    m=re.fullmatch(r'[Ee]ach player draws (\d+) cards? and gains (\d+) lore\.',body)
    if m:
        return effect(trigger,[{'op':'draw_both','amount':int(m[1])},{'op':'lore','amount':int(m[2]),'side':'both'}],optional,cost)
    m=re.fullmatch(r'[Ee]ach player gets (\d+) ink drops? and gains (\d+) lore\.',body)
    if m:
        return effect(trigger,[{'op':'gain_drops','amount':int(m[1]),'side':'both'},
                               {'op':'lore','amount':int(m[2]),'side':'both'}],optional,cost)
    m=re.fullmatch(r'[Ee]ach player gets (\d+) ink drops?\.',body)
    if m:
        return effect(trigger,[{'op':'gain_drops','amount':int(m[1]),'side':'both'}],optional,cost)
    m=re.fullmatch(r'[Ee]ach player loses (\d+) lore\.',body)
    if m:
        return effect(trigger,[{'op':'opponent_loses_lore','amount':int(m[1]),'side':'both'}],optional,cost)
    if body=='Ready all cards in your inkwell.' or body=='ready all cards in your inkwell.':
        return effect(trigger,[{'op':'ready_ink'}],optional,cost)
    m=re.fullmatch(r'[Pp]lay (?:an? )?(.+?)(?: from your (discard|hand))? for free\.',body)
    if m:
        subject=m[1]
        if not re.search(r'\bcards?\b',subject):
            subject=re.sub(r' (with cost|named) ',r' card \1 ',subject,count=1) if re.search(r' (with cost|named) ',subject) else subject+' card'
        match=card_filter(subject)
        if match is not None:
            return effect(trigger,[{'op':'play_free','filter':match,'zone':m[2] or 'hand'}],optional,cost)
    m=re.fullmatch(r'[Mm]ove (up to (\d+)|(\d+)|all) damage(?: counters?)? from (chosen .+?|this character) to (chosen .+?|this character)\.',body)
    if m and (origin:=selector(m[4].removeprefix('chosen '))) and (destination:=selector(m[5].removeprefix('chosen '))):
        # "Move all damage from X": every damage counter on X, the card the damage moves from
        # (1.9.2.4), as `heal` `all` removes all of it; not this card's damage (Isabela Madrigal -
        # Perfectly in Control: "move all damage from chosen character of yours to this character").
        amount={'amount':0,'all':True} if m[1]=='all' else {'amount':int(m[2] or m[3])}
        return effect(trigger,[{'op':'move_damage',**amount,
                                'exact':not m[2],'selector':origin,'destination':destination}],optional,cost)
    m=re.fullmatch(r'[Yy]ou pay (\d+) ⬡ less for the next (.+?) you (play|shift) this turn\.',body)
    if m and (match:=card_filter(card_subject(m[2]))) is not None:
        return effect(trigger,[{'op':'payment_modifier','amount':int(m[1]),'filter':match,'shift_only':m[3]=='shift'}],optional,cost)
    m=re.fullmatch(r'[Pp]ay (\d+) ⬡ to (.+)',body)
    if m:
        child=compile_effect({'type':'action','effect':m[2]})
        if child:
            return effect(trigger,[{'op':'pay','amount':int(m[1]),'operations':child['operations'],'optional':optional}],False,cost)
    timing={'this turn':'this_turn','until the start of your next turn':'next_start',
            'until the end of your next turn':'next_end','during their next turn':'target_next_turn'}
    m=re.fullmatch(r'([Cc]hosen (.+?)|[Tt]his character|[Hh]e|[Ss]he|[Tt]hey) (gets? .+?|gains? .+?) (this turn|until the start of your next turn|until the end of your next turn|during their next turn)\.',body)
    if m:
        changes=continuous_changes(m[3]); target=selector(m[2]) if m[2] else None
        if changes and (target or not m[2]):
            op={'op':'apply','duration':timing[m[4]],**changes}
            if target:
                op['selector']=target
            else:
                op={'op':'self_op','operation':op}
            return effect(trigger,[op],optional,cost)
    m=re.fullmatch(r'[Yy]our (other )?(?:(.+?) )?characters (get|gain) (.+?) (this turn|until the start of your next turn)\.',body)
    if m and (not m[2] or m[2] in CLASSIFICATIONS) and (changes:=continuous_changes(m[3]+' '+m[4])):
        return effect(trigger,[{'op':'group','selector':{'type':'Character','side':'own','other':bool(m[1]),'classification':m[2]},
                                'operations':[{'op':'apply','duration':timing[m[5]],**changes}]}],optional,cost)
    m=re.fullmatch(r'[Cc]hosen (.+?) can\x27t ready at the start of their next turn\.',body)
    if m and (target:=selector(m[1])):
        return effect(trigger,[{'op':'apply','selector':target,'duration':'target_next_ready','restrictions':{'ready':True}}],optional,cost)
    m=re.fullmatch(r'[Cc]hosen (.+?) can\x27t be challenged until the start of your next turn\.',body)
    if m and (target:=selector(m[1])):
        return effect(trigger,[{'op':'apply','selector':target,'duration':'next_start','restrictions':{'be_challenged':True}}],optional,cost)
    # Independent sentences retain their order. Conditional connective wording is
    # not split: it must have its own complete semantic representation.
    parts = re.split(r'(?<=\.) (?=[A-Z])', body)
    dependent = any(s.startswith(('If you do', 'They ', 'He ', 'She ', 'Put the rest', 'Otherwise')) for s in parts[1:])
    if len(parts) > 1 and not dependent:
        combined=_sentence_sequence(parts,trigger,cost,optional)
        if combined:
            return combined
    # Nor is a body with such a sentence split at an "and", which would cut across the sentence.
    # Nor is a sequential effect split inside its [B]: in "[A] to [B]" and "[A]. If you do, [B]",
    # both [A] and [B] can have multiple parts (6.1.5), and all of [B] waits on all of [A]
    # (6.1.5.1). So an "and" right after a conjunct whose last step waits on the step before it
    # (`requires_previous`) joins another part of that [B], not a new effect. Split there, Honey
    # Lemon - Testing the Limits' ADVANCED CHEMISTRY ("banish chosen item of yours. If you do, draw
    # a card and get 1 ink drop.") got its ink drop, and Syndrome's Remote's LEARN FROM THEIR
    # LOSSES ("banish this item to discard your hand and draw 2 cards.") its 2 cards, after the
    # block; the sequential grammars (linked_rules.py) keep every part of [B] in the block.
    if ' and ' in body and not dependent:
        conjuncts=body.rstrip('.').split(' and ')
        children=[compile_effect({'type':'action','effect':part+'.'}) for part in conjuncts]
        if all(child and not child['optional'] and not child['alternative'] for child in children) \
                and not any(child['operations'] and child['operations'][-1].get('requires_previous') for child in children[:-1]):
            # Damage in a later conjunct needs upfront damage choices/calculation.
            if not any(o['op'] in {'damage','damage_all'} for child in children[1:] for o in child['operations']):
                return effect(trigger,[o for child in children for o in child['operations']],optional,cost)
    m = re.fullmatch(r'[Dd]raw (a|\d+) cards?\.', body)
    if m:
        return effect(trigger, [{'op': 'draw', 'amount': 1 if m[1] == 'a' else int(m[1])}], optional, cost)
    m=re.fullmatch(r'[Cc]hoose and discard (a|\d+) cards?\.',body)
    if m:
        return effect(trigger,[{'op':'discard','amount':1 if m[1]=='a' else int(m[1])}],optional,cost)
    m=re.fullmatch(r'[Dd]raw (a|\d+) cards? for each (.+)\.',body)
    if m and (count:=count_expression(m[2])):
        return effect(trigger,[{'op':'draw','amount':{'kind':'multiply','factor':1 if m[1]=='a' else int(m[1]),'value':count}}],optional,cost)
    m = re.fullmatch(r'[Gg]ain (\d+) lore\.', body)
    if m:
        return effect(trigger, [{'op': 'lore', 'amount': int(m[1])}], optional, cost)
    m=re.fullmatch(r'[Gg]ain (\d+) lore for each (.+)\.',body)
    if m and (count:=count_expression(m[2])):
        return effect(trigger,[{'op':'lore','amount':{'kind':'multiply','factor':int(m[1]),'value':count}}],optional,cost)
    if body == 'banish her or return another chosen character of yours to your hand.':
        return effect(trigger, [{'op': 'return_hand', 'selector': 'another_friendly'}],
                      cost=cost, alternative='banish_source')
    m = re.fullmatch(r'return another chosen character of yours to your hand(?: to draw a card| to gain (\d+) lore|\. If you do, gain (\d+) lore)\.', body)
    if m:
        reward = {'op': 'draw', 'amount': 1} if 'draw' in body else {'op': 'lore', 'amount': int(m[1] or m[2])}
        reward['requires_previous'] = True
        return effect(trigger, [{'op': 'return_hand', 'selector': 'another_friendly'}, reward], optional, cost)
    if body == 'return chosen character of yours to your hand.':
        return effect(trigger, [{'op': 'return_hand', 'selector': 'friendly'}], optional, cost)
    m = re.fullmatch(r'[Rr]eady chosen character\. (?:If you do, they|They) can\x27t quest( or challenge)? for the rest of this turn\.', body)
    if m:
        if optional and 'If you do' not in body:
            # Independent mandatory sentences after a "may" need separate choices.
            # Never make the whole ability optional as a shortcut.
            return None
        return effect(trigger, [{'op': 'ready', 'selector': 'character',
                                  'no_quest': True, 'no_challenge': bool(m[1]),
                                  'restriction_conditional':'If you do' in body}], optional, cost)
    m=re.fullmatch(r'[Cc]hosen character gains (.+?) this turn\.(?: (\([^()]*\)))?',body)
    if m:
        changes=continuous_changes('gains '+m[1]+(' '+m[2] if m[2] else ''))
        if changes and not changes['changes']:
            return effect(trigger,[{'op':'grant','selector':'character','keywords':changes['keywords']}],optional,cost)
    m = re.fullmatch(r'[Dd]eal (\d+) damage to chosen (opposing )?character\.', body)
    if m:
        return effect(trigger, [{'op': 'damage', 'amount': int(m[1]),
                                  'selector': 'opposing' if m[2] else 'character'}], optional, cost)
    m=re.fullmatch(r'[Dd]eal (\d+) damage to (another )?chosen (.+)\.',body)
    if m and (target:=selector(('another ' if m[2] else '')+m[3])):
        return effect(trigger,[{'op':'damage','amount':int(m[1]),'selector':target}],optional,cost)
    if body in {'Banish chosen character.', 'banish chosen character.'}:
        return effect(trigger, [{'op': 'banish', 'selector': 'character'}], optional, cost)
    if body in {"Return chosen character to their player's hand.", "return chosen character to their player's hand."}:
        return effect(trigger, [{'op': 'return_hand', 'selector': 'character'}], optional, cost)
    m=re.fullmatch(r'[Rr]eturn chosen (.+) to (?:their|its) player\x27s hand\.',body)
    if m and (target:=selector(m[1])):
        return effect(trigger,[{'op':'return_hand','selector':target}],optional,cost)
    m=re.fullmatch(r'[Rr]eturn chosen (.+?) to your hand\.',body)
    if m and (target:=selector(m[1])) and target.get('side')=='own':
        return effect(trigger,[{'op':'return_hand','selector':target}],optional,cost)
    m = re.fullmatch(r'[Dd]eal (\d+) damage to each opposing character\.', body)
    if m:
        return effect(trigger, [{'op': 'damage_all', 'amount': int(m[1]), 'side': 'opponent'}], optional, cost)
    if body == 'Banish all characters.':
        return effect(trigger, [{'op': 'banish_all'}], cost=cost)
    if body == 'Each player discards their hand and draws 7 cards.':
        return effect(trigger, [{'op': 'discard_hands'}, {'op': 'draw_both', 'amount': 7}], cost=cost)
    m = re.fullmatch(r'[Rr]emove up to (\d+) damage from chosen character\.', body)
    if m:
        return effect(trigger, [{'op': 'heal', 'amount': int(m[1]), 'selector': 'character'}], optional, cost)
    m=re.fullmatch(r'[Rr]emove up to (\d+) damage from (?:chosen )?(.+)\.',body)
    if m and (target:=selector(m[2])):
        return effect(trigger,[{'op':'heal','amount':int(m[1]),'selector':target}],optional,cost)
    m=re.fullmatch(r'[Rr]eturn (this item|this character) to your hand\.',body)
    if m:
        return effect(trigger,[{'op':'return_hand','selector':selector(m[1])}],optional,cost)
    m = re.fullmatch(r'[Ee]xert chosen (opposing )?character\.', body)
    if m:
        return effect(trigger, [{'op': 'exert', 'selector': 'opposing' if m[1] else 'character'}], optional, cost)
    m = re.fullmatch(r'[Cc]hosen character gets ([+-]\d+) ([¤⛉◊]) this turn\.', body)
    if m:
        return effect(trigger, [{'op': 'modify', 'stat': {'¤':'strength', '⛉':'willpower', '◊':'lore'}[m[2]],
                                 'amount': int(m[1]), 'selector': 'character'}], optional, cost)
    if body in {'banish this item.', 'Banish this item.', 'banish him.', 'banish this character.'}:
        return effect(trigger, [{'op': 'banish_source'}], optional, cost)
    m=re.fullmatch(r'[Rr]eady (this character|him|her|them|chosen .+)\.',body)
    if m and (target:=selector(m[1].removeprefix('chosen '))):
        return effect(trigger,[{'op':'ready','selector':target}],optional,cost)
    m = re.fullmatch(r'[Dd]raw (a|\d+) cards?, then choose and discard (a|\d+) cards?\.', body)
    if m:
        return effect(trigger, [{'op':'draw','amount':1 if m[1]=='a' else int(m[1])},
                                {'op':'discard','amount':1 if m[2]=='a' else int(m[2])}], optional, cost)
    if body in {'Discard your hand.', 'discard your hand.'}:
        return effect(trigger,[{'op':'discard_own_hand'}],optional,cost)
    m = re.fullmatch(r'(?:[Ee]ach opponent|[Cc]hosen opponent) loses (\d+) lore\.', body)
    if m:
        return effect(trigger,[{'op':'opponent_loses_lore','amount':int(m[1])}],optional,cost)
    m = re.fullmatch(r'([Bb]anish|[Ee]xert) (another )?chosen (.+)\.', body)
    if m and (target := selector(('another ' if m[2] else '')+m[3])):
        return effect(trigger,[{'op':m[1].lower(),'selector':target}],optional,cost)
    m=re.fullmatch(r'[Gg]et (\d+) ink drops?\.(?: \((?:You may remove an ink drop to pay 1 ⬡|Each ink drop may be removed to pay 1 ⬡)\.\))?',body)
    if m:
        return effect(trigger,[{'op':'gain_drops','amount':int(m[1])}],optional,cost)
    m=re.fullmatch(r'[Pp]ut the top card of your deck into your inkwell facedown( and exerted)?\.',body)
    if m:
        return effect(trigger,[{'op':'ramp_top','exerted':bool(m[1])}],optional,cost)
    m=re.fullmatch(r'[Pp]ut chosen (.+) into (?:their|its) player\x27s inkwell facedown( and exerted)?\.',body)
    if m and (target := selector(m[1])):
        return effect(trigger,[{'op':'to_ink','selector':target,'exerted':bool(m[2])}],optional,cost)
    m=re.fullmatch(r'[Ll]ook at the top (\d+) cards of your deck\. You may reveal (an? .+?|up to (\d+) .+?) and put (?:it|them) into your hand\. Put the rest on the bottom of your deck in any order\.',t)
    if m:
        specification=re.sub(r'^up to \d+ ','',m[2])
        match=card_filter(specification)
        if match is not None:
            return effect(trigger,[{'op':'look','count':int(m[1]),'take':int(m[3] or 1),
                                    'filter':match,'optional':True,'reveal':True,'rest':'bottom'}],False,cost)
    if body in {'look at the top card of your deck. Put it on either the top or the bottom of your deck.',
                'Look at the top card of your deck. Put it on either the top or the bottom of your deck.'}:
        return effect(trigger,[{'op':'look','count':1,'take':0,'rest':'either'}],optional,cost)
    if body in {'look at the top 2 cards of your deck. Put one on the top of your deck and the other on the bottom.',
                'Look at the top 2 cards of your deck. Put one on the top of your deck and the other on the bottom.'}:
        return effect(trigger,[{'op':'look','count':2,'take':0,'rest':'choose_top'}],optional,cost)
    m=re.fullmatch(r'[Rr]eturn (another )?(.+) from your discard to your hand\.',body)
    if m and (match:=card_filter(m[2])) is not None:
        return effect(trigger,[{'op':'recover','filter':match,'other':bool(m[1])}],optional,cost)
    m=re.fullmatch(r'[Pp]ut chosen (.+) on the bottom of their player\x27s deck\.',body)
    if m and (match:=selector(m[1])):
        return effect(trigger,[{'op':'bottom_deck','selector':match}],optional,cost)
    m=re.fullmatch(r'[Pp]ut (.+) from your discard on the bottom of your deck\.',body)
    if m and (match:=card_filter(m[1])) is not None:
        return effect(trigger,[{'op':'recover','filter':match,'destination':'deck'}],optional,cost)
    m=re.fullmatch(r'(?:[Tt]his character|[Hh]e|[Ss]he|[Tt]hey) gets? ([+-]\d+) ([¤⛉◊]) this turn\.',body)
    if m:
        return effect(trigger,[{'op':'self_op','operation':{'op':'modify','stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[m[2]],'amount':int(m[1])}}],optional,cost)
    m=re.fullmatch(r'[Pp]ut all cards from under (?:this character|him|her|them) into your hand\.',body)
    if m:
        return effect(trigger,[{'op':'take_under','destination':'hand'}],optional,cost)
    if body in {'put a card from your hand facedown under this character.','Put a card from your hand facedown under this character.'}:
        return effect(trigger,[{'op':'put_hand_under'}],optional,cost)
    m=re.fullmatch(r'[Cc]hoose one(?: of the following)?: • (.+)',body)
    if m:
        branches=[compile_effect({'type':'action','effect':part}) for part in m[1].split(' • ')]
        if all(b for b in branches):
            return effect(trigger,[{'op':'branch','branches':[_scoped_operations(b) for b in branches]}],optional,cost)
    return None


def _scoped_operations(piece,optional=False):
    children=piece['operations']
    if piece['optional'] or optional:
        children=[{'op':'optional','operations':children}]
    if piece.get('condition'):
        children=[{'op':'if','predicate':piece['condition'],'then':children}]
    return children


def _sentence_sequence(parts,trigger,cost,first_optional=False):
    pieces=[compile_effect({'type':'action','effect':part}) for part in parts]
    # A sentence that compiles to an ability with its own trigger ("During your turn, when you
    # discard this card, you may play it from your discard": Look What You've Done) is a separate
    # triggered ability (rules 1.6.1, 6.1.12), not a step of this effect: its trigger and listen
    # would be lost here, so the compiler that keeps both programs (play_rules.py) takes it.
    if not all(piece and not piece.get('static') and not piece['alternative'] and piece.get('trigger')=='action' for piece in pieces):
        return None
    operations=[]
    for index,piece in enumerate(pieces):
        children=_scoped_operations(piece,index==0 and first_optional)
        operations.append({'op':'effect_block','operations':children})
    return effect(trigger,operations,False,cost)


def compile_catalog(format_name='Core', as_of='2026-11-14'):
    data_path = lab.ROOT / 'data/allCards.json'
    raw_bytes = data_path.read_bytes()
    raw = json.loads(raw_bytes)
    if as_of < raw['metadata']['generatedOn'][:10]:
        raise ValueError('Cannot reconstruct historical legality from this snapshot.')
    by_id = {c['id']: c for c in raw['cards']}
    conflicts = {}
    for c in raw['cards']:
        f = c.get('allowedInFormats', {}).get(format_name, {})
        if f.get('allowed') and f.get('allowedUntilDate', '9999') <= as_of:
            conflicts[c['fullName']] = {'allowed': True, 'allowedUntilDate': f['allowedUntilDate'],
                                         'release_date': c.get('allowedInTournamentsFromDate')}
    corrections=json.loads((lab.ROOT/'data/legality-corrections.json').read_text())
    resolved={}
    if format_name==corrections['format'] and as_of==corrections['as_of']:
        official=gzip.decompress((lab.ROOT/corrections['source_path']).read_bytes())
        if hashlib.sha256(official).hexdigest()!=corrections['source_uncompressed_sha256']:
            raise ValueError('Official legality evidence checksum mismatch.')
        for name,evidence in corrections['records'].items():
            if name not in conflicts:
                continue
            if evidence['official_record'].encode() not in official or 'set_rotation_state:"CoreConstructed"' not in evidence['official_record']:
                raise ValueError('Official legality record does not match its source.')
            for c in raw['cards']:
                f=c.get('allowedInFormats',{}).get(format_name,{})
                if c['fullName']==name and f.get('allowed') and f.get('allowedUntilDate')==evidence['contradictory_allowed_until']:
                    f.pop('allowedUntilDate')
            resolved[name]={'upstream_conflict':conflicts.pop(name),'official_evidence':evidence}
    cards = lab.normalize(raw, format_name, as_of)
    identity_evidence=None;printing_aliases={'ids':{},'labels':{}}
    if format_name==corrections['format'] and as_of==corrections['as_of']:
        from official_identity import canonicalize_official_cards
        cards,printing_aliases,identity_evidence=canonicalize_official_cards(cards,by_id,official,corrections)
    supported, excluded = {}, []
    for n in cards:
        # The card's identity (id, label, names) is its canonical printing `c`; its text and printed
        # characteristics are its current printing `t` (rule 1.1.5: "The most current updated
        # information is the official version for gameplay"), lab.current_printing.
        c = by_id[int(n['id'].split(':')[1])]
        t = by_id[n['current_source_id']]
        reasons, effects, keywords, statics, shift_names = [], [], {}, [], []
        if t['type'] not in {'Character', 'Action', 'Item', 'Location'}:
            reasons.append('unsupported_card_type:' + t['type'])
        if t.get('errata'):
            reasons.append('errata_requires_review')
        originals = list(t.get('abilities', []))
        entries = list(enumerate(originals))
        # A song's standard singing reminder is implemented by the song turn action.
        entries = [(i,a) for i,a in entries if not (
            'Song' in t.get('subtypes', []) and a['type'] == 'static'
            and re.fullmatch(r'A character with cost \d+ or more can ⟳ to sing this song for free\.', lab.clean(a.get('effect', ''))))]
        entries += [(len(originals)+i, {'type': 'action', 'effect': s, 'fullText': s}) for i,s in enumerate(t.get('effects', []))]
        if t.get('fullText') and not t.get('abilities') and not t.get('effects'):
            reasons.append('unstructured_rules_text')
        for i, a in entries:
            result = compile_effect(a)
            # Printed Action text may additionally define an explicit ability
            # that functions in discard. Each is a separately validated program
            # with its own trigger/identity; neither is run as the other.
            programs=result.get('multiple_effects',[result]) if result else [None]
            for subindex,compiled in enumerate(programs):
                if compiled is None:
                    reasons.append('unmodeled:' + lab.clean(a['fullText']))
                elif 'static' in compiled:
                    if compiled.pop('default_names',False):
                        # A gained Shift printed without its reminder goes onto a character with
                        # this card's name (8.10.1), as for the keyword below.
                        compiled['names']=c['name'].split(' & ')
                    compiled.setdefault('ability_name',a.get('name'))
                    statics.append(compiled)
                elif 'keyword' in compiled:
                    key = compiled['keyword']
                    if key=='Shift':
                        shift_names=c['name'].split(' & ') if compiled.get('default_names') else compiled['onto_names']
                    if key in {'Challenger', 'Resist'}:
                        keywords[key] = keywords.get(key, 0) + compiled['value']
                    else:
                        keywords[key] = max(keywords.get(key, 0), compiled['value'])
                else:
                    compiled['source_text'] = a['fullText']
                    compiled['ontology_effect'] = f"effect:{c['id']}:{i}"+(f':{subindex}' if len(programs)>1 else '')
                    effects.append(compiled)
        if reasons:
            excluded.append({'id': n['id'], 'name': n['name'], 'reasons': reasons})
            continue
        supported[n['id']] = {
            'id': n['id'], 'label': n['name'], 'type': t['type'], 'cost': t['cost'],
            'base_name': c['name'], 'move_cost': t.get('moveCost', 0),
            'classifications': t.get('subtypes', []), 'statics':statics,
            'names':list(dict.fromkeys([c['name']]+c['name'].split(' & '))), 'shift_names':shift_names,
            'colors': n['colors'], 'inkable': t.get('inkwell', False),
            'strength': t.get('strength', 0), 'willpower': t.get('willpower', 0),
            'lore': t.get('lore', 0), 'song': 'Song' in t.get('subtypes', []),
            'keywords': keywords, 'effects': effects,
            'source_text': t['fullText'],
            'clarifications': lab.current_clarifications([by_id[i] for i in n['source_ids']])}
        if identity_evidence:
            supported[n['id']].update(deck_building_id=n['deck_building_id'],
                printing_aliases=n['printing_aliases'],printed_name_aliases=n['printed_name_aliases'])
            supported[n['id']]['names']=list(dict.fromkeys(name for printed in [c['name']]+n['printed_name_aliases']
                                                          for name in [printed]+printed.split(' & ')))
    payload = {'schema_version': VERSION, 'format': format_name, 'as_of': as_of,
               'data_sha256': hashlib.sha256(raw_bytes).hexdigest(), 'snapshot': raw['metadata'],
               'definitions': supported, 'excluded': excluded,
               'legality_conflicts': conflicts,'resolved_legality_conflicts':resolved,
               'legality_corrections_sha256':hashlib.sha256((lab.ROOT/'data/legality-corrections.json').read_bytes()).hexdigest(),
               'counts': {'eligible_cards': len(cards), 'executable_cards': len(supported),
                          'excluded_cards': len(excluded)},
               'rules_source': lab.RULES,
               'rules_sha256': hashlib.sha256((lab.ROOT / 'references/rules-2026-10.pdf').read_bytes()).hexdigest(),
               'official_rulings':official_ruling_sources(),
               'ontology_sha256': hashlib.sha256((lab.ROOT / 'ontology.ttl').read_bytes()).hexdigest(),
               'rules_scope': 'Two-player execution of complete compiled card programs; unsupported legal cards stay in the eligible denominator. Recognition and transition tests are not independent tournament-rules certification.'}
    if identity_evidence:
        payload.update(official_card_identity=identity_evidence,printing_aliases=printing_aliases)
    validate_programs(supported)
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    payload['catalog_sha256'] = hashlib.sha256(canonical).hexdigest()
    return payload


def save_catalog(catalog):
    folder = lab.ROOT / 'output' / catalog['format'].lower()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'executable.json').write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + '\n')
    # Runtime loads the program literals from this graph, not an independent card table.
    nodes = [{'@id': cid, '@type': 'ExecutableCard',
              'program': {'@value': program, '@type': '@json'}}
             for cid, program in catalog['definitions'].items()]
    nodes.append({'@id': 'catalog', '@type': 'ExecutableCatalog',
                  'manifest': {'@value': {k: v for k, v in catalog.items() if k != 'definitions'}, '@type': '@json'}})
    graph = {'@context': {'@vocab': lab.NS, 'card': lab.NS + 'card/'}, '@graph': nodes}
    (folder / 'executable-graph.jsonld').write_text(json.dumps(graph, indent=2, ensure_ascii=False) + '\n')
    return folder / 'executable-graph.jsonld'


def load_catalog(path):
    data = json.loads(path.read_text())
    manifest = next(n['manifest']['@value'] for n in data['@graph'] if n['@type'] == 'ExecutableCatalog')
    definitions = {n['@id']: n['program']['@value'] for n in data['@graph'] if n['@type'] == 'ExecutableCard'}
    payload = {**manifest, 'definitions': definitions}
    digest = payload.pop('catalog_sha256')
    actual = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if digest != actual or payload['schema_version'] != VERSION:
        raise ValueError('Catalog checksum or schema mismatch.')
    payload['catalog_sha256'] = digest
    return payload
