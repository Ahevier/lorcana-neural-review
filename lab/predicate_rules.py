"""Count and condition programs from card text and rules 6.1.8/6.2.4/6.6.

No card-specific implementations occur here. Public history is a record of actual
events; a card being absent from a zone is never evidence that an event occurred.
"""
import re

from card_identity import same_stay


PREDICATE_KINDS={'pr_source_present','pr_unique_event_name','pr_event_name_in_discard'}
PREDICATE_KINDS |= {'pr_highest_cost','pr_source_sung'}
PREDICATE_KINDS.add('pr_had_exerted_here')
QUANTITY_KINDS={'pr_board_count','pr_board_sum','pr_history_count','pr_player_value'}
COUNTED_QUANTITY_KINDS={'pr_board_count','pr_board_sum','pr_history_count'}


def _compare(left,right=1,comparison='ge'):
    return {'kind':'compare','left':left,'right':right,'comparison':comparison}


def _board_description(text):
    """Return exact board requirements; reject any unparsed qualification."""
    from rules_catalog import card_filter,card_subject,KEYWORDS
    result={}
    if text.startswith('other '):
        result['other']=True; text=text[6:]
    state=re.match(r'(ready|exerted|damaged) ',text)
    if state:
        result['state']=state[1]; text=text[state.end():]
    if text.endswith(' with damage'):
        result['state']='damaged'; text=text[:-12]
    for ending in (' with a card under them',' with cards under them'):
        if text.endswith(ending):
            result['under']=True; text=text[:-len(ending)]
            break
    threshold=re.search(r' with (\d+) ([¤⛉◊]) or (more|less)$',text)
    if threshold:
        result['stat_test']={'stat':{'¤':'strength','⛉':'willpower','◊':'lore'}[threshold[2]],
                             'value':int(threshold[1]),'comparison':'ge' if threshold[3]=='more' else 'le'}
        text=text[:threshold.start()]
    cost=re.search(r' with cost (\d+) or more$',text)
    if cost:
        result['minimum_cost']=int(cost[1]); text=text[:cost.start()]
    keyword=re.fullmatch(r'(characters? or locations?) with (\w+)',text)
    if keyword and keyword[2] in KEYWORDS:
        return {**result,'filter':{'any_of':[{'type':'Character'},{'type':'Location'}],'keyword':keyword[2]}}
    if text in {'character or location','characters or locations'}:
        match={'any_of':[{'type':'Character'},{'type':'Location'}]}
    else:
        match=card_filter(card_subject(text))
    if match is None:
        return None
    return {**result,'filter':match}


def _board_count(description,side='own',**details):
    parsed=_board_description(description)
    return {'kind':'pr_board_count','side':side,**parsed,**details} if parsed is not None else None


def _history_count(event,side='own',**details):
    return {'kind':'pr_history_count','event':event,'side':side,**details}


def compile_count(text):
    """Compile only fully recognized noun phrases used by 'for each'."""
    text=text.strip()
    if text in {'card under it','cards under it','card under them','cards under them'}:
        return {'kind':'under_count'}
    if text in {'1 damage removed','1 damage removed this way'}:
        return {'kind':'context','key':'removed_damage'}
    if text in {'card that was under them','cards that were under them'}:
        return {'kind':'context','key':'event_under_count'}
    if text in {'card that was under him','card that was under her','card that was under this character'}:
        return {'kind':'under_count'}
    if text in {'1 damage on opposing characters','damage on opposing characters'}:
        return {'kind':'pr_board_sum','side':'opponent','filter':{'type':'Character'},'value':'damage'}
    if text in {'opposing character banished in a challenge this turn','opposing characters banished in a challenge this turn'}:
        return _history_count('banished_in_challenge','opponent',filter={'type':'Character'})
    if text in {'card in your discard','cards in your discard'}:
        return {'kind':'count','zone':'discard','side':'own'}
    m=re.fullmatch(r'(.+?) with a different name you have in play',text)
    if m and (count:=_board_count(m[1])):
        return {**count,'distinct':'name'}
    m=re.fullmatch(r'(.+?) (you have in play|opponents have in play|in play|here)',text)
    if m:
        side='own' if m[2] in {'you have in play','here'} else 'opponent' if m[2]=='opponents have in play' else 'any'
        return _board_count(m[1],side,**({'at_source':True} if m[2]=='here' else {}))
    m=re.fullmatch(r'(damaged|ready|exerted) (characters?|items?|locations?) you have in play',text)
    if m:
        return _board_count(m[1]+' '+m[2])
    return None


def compile_condition(text):
    """Return an exact predicate, or None rather than guessing a referent."""
    from rules_catalog import CARD_NAMES,card_filter,card_subject
    text=text.strip()
    if text=='you have a character in play with the highest cost, or tied for highest cost':
        # Official Hyperia City notes, Duchess FAQ: compare characters only.
        return {'kind':'pr_highest_cost'}
    if text=='a character sang this song':
        return {'kind':'pr_source_sung'}
    if text=='there was an exerted character here':
        return {'kind':'pr_had_exerted_here'}
    if text=='you used Shift to play it':
        return {'kind':'source_shifted'}
    if text in {'this character has no damage','this character has no damage on them','it has no damage'}:
        return {'kind':'source_undamaged'}
    if text in {"there's a card under this character","there's a card under him","there's a card under her",'this character has a card under it'}:
        return {'kind':'source_has_under'}
    if text=='at a location':
        return {'kind':'source_at_location'}
    if text=='this item is in play':
        return {'kind':'pr_source_present'}
    if text=='the item you played has a different name than each other item you have in play':
        return {'kind':'pr_unique_event_name','type':'Item'}
    if text=='it has the same name as another card in your discard':
        return {'kind':'pr_event_name_in_discard'}
    if text=='none of your characters challenged this turn':
        return _compare(_history_count('challenges',filter={'type':'Character'}),0,'eq')
    histories={
        'a character of yours challenged this turn':('challenges','own'),
        'a character of yours quested this turn':('quested','own'),
        'a character quested this turn':('quested','any'),
        'an opposing character took damage this turn':('damage','opponent'),
    }
    if text in histories:
        event,side=histories[text]
        return _compare(_history_count(event,side,filter={'type':'Character'}))
    if text in {'you removed 1 or more damage from one of your characters this turn','you removed damage from a character this turn'}:
        return _compare(_history_count('healed','own' if 'one of your' in text else 'any',
                                       filter={'type':'Character'},by_owner=True))
    if text in {"you've put a card under her this turn","you've put a card under him this turn"}:
        return _compare(_history_count('under_put',source=True))
    if text=="you've put a card under one of your characters or locations this turn":
        # A card put under an item (The Black Cauldron) doesn't count, only one under a character or
        # location (1.2.1, the card text names the hosts): Mulan - Standing Her Ground.
        return _compare(_history_count('under_put',filter={'any_of':[{'type':'Character'},{'type':'Location'}]}))
    if text=='one of your Toy characters was banished this turn':
        return _compare(_history_count('banished',filter={'type':'Character','classification':'Toy'}))
    m=re.fullmatch(r'a character named (.+) was banished this turn',text)
    if m and m[1] in CARD_NAMES:
        return _compare(_history_count('banished','any',filter={'type':'Character','names':[m[1]]}))
    m=re.fullmatch(r'(?:you|you\x27ve) played (?:(\d+) or more )?(.+?) this turn',text)
    if m:
        subject=m[2]
        if subject=='cards':
            match={}
        else:
            match=card_filter(card_subject(subject))
            if match is None and (parsed:=_board_description(subject)) and set(parsed)<= {'filter','minimum_cost'}:
                match={**parsed['filter'],**({'minimum_cost':parsed['minimum_cost']} if 'minimum_cost' in parsed else {})}
        if match is not None:
            return _compare(_history_count('played',filter=match),int(m[1] or 1))
    if text=='2 or more cards were put into your discard this turn':
        return _compare(_history_count('discard_entered'),2)
    if text=='2 or more other cards were put into your discard this turn':
        return _compare(_history_count('discard_entered',other=True),2)
    m=re.fullmatch(r'(this character) has (\d+) or more damage',text)
    if m:
        return _compare({'kind':'source_damage'},int(m[2]))
    if text=='an opposing damaged character is in play':
        return _compare(_board_count('damaged character','opponent'))
    if text=="there's a character with Evasive here":
        return _compare(_board_count('character with Evasive','any',at_source=True))
    m=re.fullmatch(r'(?:an opponent|chosen opponent) has (\d+) lore',text)
    if m:
        return _compare({'kind':'pr_player_value','side':'opponent','field':'lore'},int(m[1]),'eq')
    if text=='chosen opponent has more cards in their hand than you':
        return {'kind':'opponent_hand_larger'}
    if text=='you have more cards in your inkwell than each opposing player':
        return _compare({'kind':'count','zone':'inkwell','side':'own'},
                        {'kind':'count','zone':'inkwell','side':'opponent'},'gt')
    m=re.fullmatch(r'you have (\d+) or more (cards|.+? cards?) in your discard',text)
    if m:
        match={} if m[2]=='cards' else card_filter(m[2])
        if match is not None:
            return _compare({'kind':'count','zone':'discard','side':'own','filter':match},int(m[1]))
    m=re.fullmatch(r'you have (an? .+?) in your discard',text)
    if m and (match:=card_filter(m[1])) is not None:
        return _compare({'kind':'count','zone':'discard','side':'own','filter':match})
    m=re.fullmatch(r'you have characters named (.+) and (.+) in play',text)
    if m and m[1] in CARD_NAMES and m[2] in CARD_NAMES:
        return {'kind':'and','values':[_compare(_board_count('character named '+m[i])) for i in (1,2)]}
    m=re.fullmatch(r'you have (an? .+? character) and (an? .+? character) in play',text)
    if m:
        children=[compile_condition('you have '+part+' in play') for part in m.groups()]
        if all(children):
            return {'kind':'and','values':children}
    # Both sides of an explicit conjunction must be complete conditions. Names
    # and shared nouns are parsed above so 'and' inside those isn't discarded.
    if ' and ' in text:
        from rules_catalog import condition
        pieces=[compile_condition(p) or condition(p) for p in text.split(' and ')]
        if all(pieces):
            return {'kind':'and','values':pieces}
    m=re.fullmatch(r'you have (another .+? character) or (an? .+? character) in play',text)
    if m:
        children=[compile_condition('you have '+p+' in play') for p in m.groups()]
        if all(children):
            return {'kind':'or','values':children}
    # Move post-"in play" qualifiers next to their noun before parsing them.
    normalized=re.sub(r' in play (with .+)$',r' \1 in play',text)
    m=re.fullmatch(r'(you have|an opponent has) (an? |another |only (\d+) |(\d+)( or more| or fewer)? )(.+?) (in play|here)',normalized)
    if m:
        description=m[6]
        if m[2]=='another ':
            description='other '+description
        count=_board_count(description,'own' if m[1]=='you have' else 'opponent',**({'at_source':True} if m[7]=='here' else {}))
        if count:
            return _compare(count,int(m[3] or m[4] or 1),'eq' if m[3] else 'le' if m[5]==' or fewer' else 'ge')
    m=re.fullmatch(r'(an? .+?) is in play',text)
    if m and (count:=_board_count(re.sub(r'^an? ','',m[1]),'any')):
        return _compare(count)
    return None


class PredicateMixin:
    def _pr_definition_matches(self,cid,predicate,b=None,s=None):
        """Use live keywords/stats only for cards currently in play."""
        c=self.cards[cid]
        if predicate.get('any_of') and not any(self._pr_definition_matches(cid,p,b,s) for p in predicate['any_of']):
            return False
        if predicate.get('minimum_cost') is not None and c['cost']<predicate['minimum_cost']:
            return False
        minimum=predicate.get('minimum_stat')
        if minimum:
            value=self.stat(b,minimum['stat'],s) if b is not None else c.get(minimum['stat'],0)
            if value<minimum['value']:
                return False
        if predicate.get('at_location') and (b is None or b.location is None):
            return False
        if predicate.get('keyword') and b is not None:
            if predicate['keyword'] not in self.keywords(s,b,only=predicate['keyword']):
                return False
            predicate={k:v for k,v in predicate.items() if k!='keyword'}
        if predicate.get('classification') and b is not None and hasattr(self,'classifications'):
            if predicate['classification'] not in self.classifications(s,b):
                return False
            predicate={k:v for k,v in predicate.items() if k!='classification'}
        plain={k:v for k,v in predicate.items() if k not in {'any_of','minimum_cost','minimum_stat','at_location'}}
        return self.card_matches(cid,plain)

    def _pr_board(self,s,spec,owner,source,context=None):
        seats=[owner] if spec.get('side','own')=='own' else [1-owner] if spec['side']=='opponent' else [0,1]
        # "Other": not the ability's own card (`own_card`, B29).
        card=self.own_card(s,source,context) if spec.get('other') else None
        result=[]
        for seat in seats:
          for b in s.players[seat].board:
            if spec.get('other') and card is not None and b.uid==card.uid or spec.get('at_source') and b.location!=self.resolve_uid(s,source):
                continue
            if spec.get('under') and not b.under:
                continue
            if spec.get('state')=='damaged' and not b.damage or spec.get('state')=='ready' and not b.ready or spec.get('state')=='exerted' and b.ready:
                continue
            if spec.get('minimum_cost') is not None and self.cards[b.card]['cost']<spec['minimum_cost']:
                continue
            if not self._pr_definition_matches(b.card,spec.get('filter',{}),b,s):
                continue
            test=spec.get('stat_test')
            if test:
                value=self.stat(b,test['stat'],s)
                if test['comparison']=='ge' and value<test['value'] or test['comparison']=='le' and value>test['value']:
                    continue
            result.append(b)
        return result

    def extra_quantity(self,s,spec,owner,source,context=None):
        kind=spec['kind']
        if kind in {'pr_board_count','pr_board_sum'}:
            values=self._pr_board(s,spec,owner,source,context)
            if kind=='pr_board_sum':
                return sum(b.damage if spec['value']=='damage' else self.stat(b,spec['value'],s) for b in values)
            if spec.get('distinct')=='name':
                return len({self.cards[b.card]['base_name'] for b in values})
            return len(values)
        if kind=='pr_player_value':
            player=s.players[owner if spec.get('side','own')=='own' else 1-owner]
            value=getattr(player,spec['field'])
            return len(value) if isinstance(value,list) else value
        if kind=='pr_history_count':
            result=0
            # The source's own rows and its stack's (`history_source_rows`, D05 part (3)); a source with
            # no stack in play (an action's) reads as before.
            found=None
            if spec.get('source') or spec.get('other'):
                found=self.history_source_rows(s,source,self.live_source(s,source,context or {}),context or {})
            this_rows,own_rows=found if found else (None,None)
            for index,row in enumerate(s.history):
                if row['event']!=spec['event']:
                    continue
                side=spec.get('side','own')
                if side!='any' and row['player']!=(owner if side=='own' else 1-owner):
                    continue
                if spec.get('by_owner') and row.get('by_owner')!=owner:
                    continue
                if spec.get('source') and (index not in this_rows if this_rows is not None else self.resolve_uid(s,row.get('uid'))!=self.resolve_uid(s,source)):
                    continue
                if spec.get('other') and own_rows is not None:
                    if index in own_rows:
                        continue
                elif spec.get('other'):
                    facts=context or {}
                    origin=self.live_source(s,source,facts)
                    instance=facts.get('source_instance',origin.card.instance if origin else None)
                    if instance is not None and row.get('card_instance')==instance:
                        continue
                if spec.get('filter') and (not row.get('card') or not self.classified_card_matches(row['card'],spec['filter'],row.get('card_classifications'))):
                    continue
                result+=1
            return result
        raise RuntimeError('Unknown extra quantity: '+kind)

    def extra_condition(self,s,predicate,owner,source,context=None):
        context=context or {}
        kind=predicate['kind']
        if kind=='pr_source_sung':
            return bool(context.get('sang_this_song'))
        if kind=='pr_had_exerted_here':
            return bool(context.get('source_exerted_here'))
        if kind=='pr_highest_cost':
            characters=[(seat,b) for seat,p in enumerate(s.players) for b in p.board if self.cards[b.card]['type']=='Character']
            highest=max((self.cards[b.card]['cost'] for _,b in characters),default=-1)
            return any(seat==owner and self.cards[b.card]['cost']==highest for seat,b in characters)
        if kind=='pr_source_present':
            _,b=self.find(s,source)
            return bool(b and (not context.get('source_instance') or b.card.instance==context['source_instance']))
        if kind in {'pr_unique_event_name','pr_event_name_in_discard'}:
            cid=context.get('event_card')
            if cid not in self.cards:
                return False
            name=self.cards[cid]['base_name']
            if kind=='pr_unique_event_name':
                return all(self.cards[b.card]['base_name']!=name for b in s.players[owner].board
                           if self.cards[b.card]['type']==predicate['type'] and b.uid!=context.get('event_uid'))
            instance=context.get('event_instance')
            if instance is None:
                return False
            # "Another card in your discard": not the event's card in the stay it entered. If that
            # card left the discard and came back, it is a new card (7.1.6), so it is another card.
            return any(not same_stay(c,instance,context.get('event_stay')) and self.cards[c]['base_name']==name
                       for c in s.players[owner].discard)
        raise RuntimeError('Unknown extra predicate: '+kind)
