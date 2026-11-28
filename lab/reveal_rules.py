"""Reveal and private look instructions, derived from official 6.7 and 7.1.

Cards stay in their deck until an instruction moves them. Revealing is public;
looking is private. The module admits only completely represented sentences.
"""
from copy import deepcopy
import json
import re

import lab

REVEAL_OPERATORS={'reveal_top','reveal_many','reveal_look','reveal_both'}
REVEAL_OPERATORS |= {'reveal_hand','reveal_search','reveal_name'}
REVEAL_OPERATORS.add('reveal_inkwell')
REVEAL_OPERATORS.add('reveal_partition')
REVEAL_OPERATORS.add('reveal_name_pair')


def _official_names():
    """Every name a printed card has (official 5.2.6: the name line, never the version; 5.2.6.1 to
    5.2.6.3: a character's singular names too)."""
    from cost_patterns import singular_names
    names=set()
    for c in json.loads((lab.ROOT/'data/allCards.json').read_text())['cards']:
        names.add(c['name'])
        if c.get('type')=='Character':
            names.update(singular_names(c['name'],c['fullName']))
    return frozenset(names)


OFFICIAL_NAMES=_official_names()


def _filter(words):
    from rules_catalog import card_filter,card_subject,CLASSIFICATIONS
    words=re.sub(r'^(?:an? |the )','',words)
    compound=re.fullmatch(r'(.+? card) with cost (\d+) or less or named (.+)',words)
    if compound:
        base=_filter(compound[1]); named=card_filter('card named '+compound[3])
        if base is not None and named is not None:
            return {**base,'any_of':[{'max_cost':int(compound[2])},named]}
    cost=re.search(r' with cost (\d+) or less$',words)
    if cost:
        match=_filter(words[:cost.start()])
        return {**match,'max_cost':int(cost[1])} if match is not None else None
    if ' or ' in words and ' or less' not in words:
        parts=words.split(' or ')
        if len(parts)==2:
            left,right=map(_filter,parts)
            if left is not None and right is not None:
                return {'any_of':[left,right]}
    # These forms omit a repeated noun before a final type.
    if words=='character or item card':
        return {'any_of':[{'type':'Character'},{'type':'Item'}]}
    if words=='character, item, or location card':
        return {'any_of':[{'type':t} for t in ('Character','Item','Location')]}
    if words in CLASSIFICATIONS or words.removesuffix(' card') in CLASSIFICATIONS:
        return {'classification':words.removesuffix(' card')}
    return card_filter(words if re.search(r'\bcards?\b',words) else card_subject(words))


def compile_reveal(a):
    """Compile a whole action-body pattern; trigger/cost wrappers remain upstream."""
    if a['type']!='action':
        return None
    from rules_catalog import effect,compile_effect
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    body=body[:1].upper()+body[1:]
    if body=="Each player shuffles their deck and then reveals the top card. Each player who reveals a character card may play that character for free. Otherwise, put the revealed cards on the bottom of their player's deck.":
        return effect('action',[{'op':'reveal_both','shuffle':True,'filter':{'type':'Character'},'destination':'play',
                                'optional_take':True,'on_miss':'bottom','on_decline':'bottom'}],optional)
    if body=="Shuffle your deck, then reveal the top card. If it's an action card, you may play it for free. Otherwise, put it on the bottom of your deck, then each opponent loses 1 lore and you gain 1 lore.":
        return effect('action',[{'op':'reveal_top','shuffle_before':True,'filter':{'type':'Action'},'destination':'play',
                                'optional_take':True,'on_miss':'bottom','on_decline':'bottom',
                                'otherwise_operations':[{'op':'opponent_loses_lore','amount':1},{'op':'lore','amount':1}],
                                'ruling':{'source':'https://disneylorcana.com/en/news/2026/07/disney-lorcana-tcg-set-release-notes-attack-of-the-vine/',
                                          'section':'Prophetic Vision','interpretation':'Both a non-Action reveal and declining to play a revealed Action perform the bottom/lore branch.'}}],optional)
    if body=='Choose another character and reveal a character card in your hand. If they have the same name, draw a card.':
        return effect('action',[{'op':'reveal_name_pair'}],optional)
    if body=='Chosen opponent reveals their hand and discards each non-character card revealed this way.':
        return effect('action',[{'op':'reveal_hand','side':'opponent','filter':{'not_type':'Character'},'discard_all':True}],optional)
    if body in {'Shuffle your deck.','Then, shuffle your deck.'}:
        return effect('action',[{'op':'shuffle_deck','side':'own'}],optional)
    m=re.fullmatch(r'Search your deck for (.+?), reveal that card to all players, and put it into your hand\.',body)
    if m and (match:=_filter(m[1])) is not None:
        return effect('action',[{'op':'reveal_search','filter':match}],optional)
    m=re.fullmatch(r'Look at the top (\d+) cards of your deck, then put one into your hand and the rest on the bottom of your deck in any order\. If you removed an ink drop to play this action, look at the top (\d+) cards of your deck instead\.',body)
    if m:
        return effect('action',[{'op':'reveal_look','count':int(m[1]),'count_if_drop':int(m[2]),'filter':{},
                                'destination':'hand','optional_take':False,'rest':'bottom'}],optional)
    if body=='Look at the top 3 cards of your deck. Put one into your inkwell facedown and exerted, one on the top of your deck, and one on the bottom of your deck.':
        return effect('action',[{'op':'reveal_partition','count':3}],optional)
    if body=='Look at the cards in your inkwell and then you may return one to your hand. If you do either, exert all cards in your inkwell.':
        # Official Hyperia City set notes: either may can be declined separately;
        # declining only the first still permits a blind return, then all exert.
        # https://disneylorcana.com/en/news/2026/10/disney-lorcana-tcg-set-release-notes-hyperia-city/
        return effect('action',[{'op':'reveal_inkwell','optional_look':optional}],False)
    # Dig a Little Deeper: "Look at the top 7 cards of your deck. Put 2 into your hand. Put the rest
    # on the bottom of your deck in any order."; its newest printing (1.1.5) joins the last two
    # sentences ("Put 2 into your hand and the rest on the bottom ..."), the same instruction.
    # (The joined "Put one into your hand and the rest ..." keeps its own pattern below.)
    m=(re.fullmatch(r'Look at the top (\d+) cards of your deck\. Put (one|\d+) into your hand\. Put the rest on the bottom of your deck in any order\.',body)
       or re.fullmatch(r'Look at the top (\d+) cards of your deck\. Put (\d+) into your hand and the rest on the bottom of your deck in any order\.',body))
    if m:
        return effect('action',[{'op':'reveal_look','count':int(m[1]),'take':1 if m[2]=='one' else int(m[2]),
                                'filter':{},'destination':'hand','optional_take':False,'rest':'bottom'}],optional)
    m=re.fullmatch(r'Look at the top (\d+) cards of your deck\. You may reveal up to 1 character card and up to 1 item card and put them into your hand\. Put the rest on the bottom of your deck in any order\.',body)
    if m:
        return effect('action',[{'op':'reveal_look','count':int(m[1]),'take':2,'filter':{},'destination':'hand','optional_take':True,
                                'take_quotas':[{'filter':{'type':'Character'},'count':1},{'filter':{'type':'Item'},'count':1}],
                                'reveal_take':True,'rest':'bottom'}],optional)
    m=re.fullmatch(r'Look at the top (\d+) cards of your deck\. (You may reveal |Reveal )(?:up to (\d+) )?(.+?) and put (?:it|them) into your hand\. Put the rest (on the bottom of your deck in any order|into your discard)\.',body)
    if m and (match:=_filter(m[4])) is not None:
        return effect('action',[{'op':'reveal_look','count':int(m[1]),'take':int(m[3] or 1),'filter':match,'destination':'hand',
                                'optional_take':True,'reveal_take':True,'rest':'discard' if m[5].startswith('into') else 'bottom'}],optional)
    m=re.fullmatch(r'Look at the top (\d+) cards of your deck\. Put (?:one|1) on the top of your deck and the rest on the bottom(?: of your deck)? in any order\.',body)
    if m:
        return effect('action',[{'op':'reveal_look','count':int(m[1]),'take':1,'filter':{},'destination':'deck_top','optional_take':False,'rest':'bottom'}],optional)
    m=re.fullmatch(r'Look at the top 2 cards of your deck\. Put one into your hand and the other on either the top or the bottom of your deck\.',body)
    if m:
        return effect('action',[{'op':'reveal_look','count':2,'filter':{},'destination':'hand','optional_take':False,'rest':'either'}],optional)
    m=re.fullmatch(r'[Cc]hosen opponent reveals their hand and discards (.+?) of (your|their) choice\.',body)
    if m:
        match={'not_type':'Character'} if m[1]=='a non-character card' else _filter(m[1])
        if match is not None:
            return effect('action',[{'op':'reveal_hand','side':'opponent','filter':match,
                                    'discard':True,'chooser':'owner' if m[2]=='your' else 'recipient'}],optional)
    if body in {"Look at chosen opponent's hand.","look at chosen opponent's hand."}:
        return effect('action',[{'op':'reveal_hand','side':'opponent','private':True}],optional)
    if body in {'Chosen player reveals their hand.','chosen player reveals their hand.'}:
        return effect('action',[{'op':'reveal_hand','side':'any'}],optional)
    m=re.fullmatch(r'[Ss]earch your deck for (.+?), reveal it, and put it (?:in|into) your hand\. If you do, shuffle your deck\.',body)
    if m and (match:=_filter(m[1])) is not None:
        return effect('action',[{'op':'reveal_search','filter':match,'shuffle':'success'}],optional)
    # Bruno Madrigal - Undetected Uncle's YOU JUST HAVE TO SEE IT: "put that card into your hand";
    # its newest printing (1.1.5) says "put it into your hand", as rule 5.2.6.2 Example B quotes it.
    m=re.fullmatch(r'[Nn]ame a card, then reveal the top card of your deck\. If it\x27s the named card, put (?:that card|it) into your hand and gain (\d+) lore\. Otherwise, put it on the top of your deck\.',body)
    if m:
        return effect('action',[{'op':'reveal_name','lore':int(m[1])}],optional)
    m=re.fullmatch(r'[Ll]ook at the top card of your deck\. If it\x27s (.+?), you may reveal it and put it into your hand to gain (\d+) lore\. Otherwise, put it on either the top or the bottom of your deck\.',body)
    if m and (match:=_filter(m[1])) is not None:
        # "Otherwise" covers a declined "may" too (decision 6, from the official Prophetic Vision
        # ruling, 1.1.4): a card left untaken, of the named kind or not, goes on either the top or
        # the bottom, its player choosing (1.4.3) -- the look's ordinary "rest".
        return effect('action',[{'op':'reveal_look','count':1,'filter':match,'destination':'hand',
                                'optional_take':True,'reveal_take':True,'reward_lore':int(m[2]),'rest':'either'}],optional)
    m=re.fullmatch(r'[Ll]ook at the top 2 cards of your deck\. Put one on either the top or the bottom of your deck and the other into your inkwell facedown and exerted\.',body)
    if m:
        return effect('action',[{'op':'reveal_look','count':2,'filter':{},'destination':'deck_either',
                                'optional_take':False,'rest':'inkwell'}],optional)
    # "If it's X, you may [take or play] it. Otherwise, put it on the [top or bottom]": a declined
    # "may" takes "Otherwise" too (decision 6: the official Prophetic Vision ruling, 1.1.4), so a
    # declined card goes where "Otherwise" says (`on_decline` = `on_miss`).
    def top_card(op):
        # "You may reveal the top card of your deck. If it's X, ...": that "may" is the first
        # sentence's alone (6.1.4: "the choice applies only to that specific effect; the others
        # resolve as normal"; 6.2.5: "each effect is independent of the other"), not the ability's.
        # Declined, no part of it is performed: nothing is revealed (6.1.14.1). The later sentences
        # still check the top card, which is there either way (6.7.2.1; an effect directs the look,
        # 7.1.3), and take, play or move it as written: the `else` copy is `private`, seen by its
        # player only (Monterey Jack - Watchful Ranger, Simba - King in the Making).
        if not optional:
            return effect('action',[op])
        return effect('action',[{'op':'optional','operations':[op],'else':[{**op,'private':True}]}])
    m=re.fullmatch(r'[Rr]eveal the top card of your deck\. If (?:it\x27s|that card is) (.+?), (you may )?put (?:it|that card) into your hand\. Otherwise, put it on the (top|bottom) of your deck\.',body)
    if m and (match:=_filter(m[1])) is not None:
        return top_card({'op':'reveal_top','filter':match,'destination':'hand',
                         'optional_take':bool(m[2]),'on_miss':m[3],'on_decline':m[3]})
    m=re.fullmatch(r'[Rr]eveal the top card of your deck\. If (?:it\x27s|that card is) (.+?), (you may )?play (?:it|that character|that card) for free( and they enter play exerted)?\. Otherwise, put it on the (top|bottom) of your deck\.',body)
    if m and (match:=_filter(m[1])) is not None:
        return top_card({'op':'reveal_top','filter':match,'destination':'play',
                         'optional_take':bool(m[2]),'exerted':bool(m[3]),'on_miss':m[4],'on_decline':m[4]})
    m=re.fullmatch(r'[Rr]eveal (?:the top (\d+) cards|a number of cards from the top) of your deck(?: equal to the number of cards under (?:him|her|this character))?\. Put (?:all )?revealed (.+?) into your hand\. Put the rest on the bottom of your deck in any order\.',body)
    if m and (match:=_filter(m[2])) is not None:
        # The dynamic form is accepted only with its full quantity phrase.
        if not m[1] and 'equal to the number of cards under ' not in body:
            return None
        count=int(m[1]) if m[1] else {'kind':'under_count'}
        return effect('action',[{'op':'reveal_many','count':count,'filter':match,'destination':'hand','take_all':True,'rest':'bottom'}],optional)
    m=re.fullmatch(r'[Ll]ook at the top (\d+) cards of your deck\. You may reveal (.+?) and play it for free\. Put the rest on the bottom of your deck in any order\.',body)
    if m and (match:=_filter(m[2])) is not None:
        return effect('action',[{'op':'reveal_look','count':int(m[1]),'filter':match,'destination':'play','optional_take':True,'rest':'bottom','reveal_take':True}],optional)
    m=re.fullmatch(r'[Ll]ook at (?:the top (\d+) cards|a number of cards from the top) of your deck(?: equal to the number of cards under (?:him|her|this character))?\. Put one into your hand and (?:put )?(?:the rest|the other) (on the bottom of your deck in any order|on the bottom of (?:your|the) deck|into your inkwell facedown and exerted)\.',body)
    if m:
        if not m[1] and 'equal to the number of cards under ' not in body:
            return None
        return effect('action',[{'op':'reveal_look','count':int(m[1]) if m[1] else {'kind':'under_count'},
                                'filter':{},'destination':'hand','optional_take':False,
                                'rest':'inkwell' if m[2].startswith('into') else 'bottom'}],optional)
    m=re.fullmatch(r'[Ll]ook at the top card of (your deck|chosen player\x27s deck)\. (?:You may put it|Put (?:it|that card)) on either the top (?:of your deck or into your discard|or the bottom of (?:your|their) deck)\.',body)
    if m:
        return effect('action',[{'op':'reveal_look','count':1,'filter':{},'destination':None,
                                'side':'any' if m[1].startswith('chosen') else 'own',
                                'rest':'top_or_discard' if 'discard' in body else 'either'}],optional)
    m=re.fullmatch(r'[Ee]ach player reveals the top card of their deck\. If it\x27s (.+?), they may put it into their hand\. Otherwise, put it on the bottom of their deck\.',body)
    if m and (match:=_filter(m[1])) is not None:
        # Each player decides for their own card; a declined one takes "Otherwise" (decision 6).
        return effect('action',[{'op':'reveal_both','filter':match,'destination':'hand','optional_take':True,'on_miss':'bottom','on_decline':'bottom'}],optional)
    # Colors of the Wind: "a card for each different ink type of cards revealed this way"; its newest
    # printing (1.1.5) says "each different ink symbol on cards revealed this way". The Winterspell
    # Q&A (1.1.4) counts "the number of unique ink type symbols" either way.
    if body in {'Each player reveals the top card of their deck. Draw a card for each different ink type of cards revealed this way.',
                'Each player reveals the top card of their deck. Draw a card for each different ink symbol on cards revealed this way.'}:
        return effect('action',[{'op':'reveal_both','draw_colors':True}],optional)
    if body=="Each player reveals the top card of their deck. Put the card with the highest cost revealed this way, or each card tied for highest cost, into its player's hand. Put the rest on the bottom of their players' decks.":
        return effect('action',[{'op':'reveal_both','highest_cost':True}],optional)
    # A final independent instruction is permitted only after a fully compiled
    # reveal/look instruction, rather than dropping the tail of an ability.
    suffix=re.fullmatch(r'(.+? Put the rest (?:on the bottom of your deck in any order|into your discard)\.) (.+)',body)
    if not suffix:
        suffix=re.fullmatch(r'(Look at the top 2 cards of your deck\. Put one into your hand and the other into your inkwell facedown and exerted\.) (If a character sang this song, .+)',body)
    if suffix:
        first=compile_reveal({'type':'action','effect':suffix[1]})
        second=compile_effect({'type':'action','effect':suffix[2]})
        if suffix[2]=='Put this card into your inkwell facedown and exerted.':
            second=effect('action',[{'op':'self_op','operation':{'op':'to_ink','exerted':True}}])
        if first and second:
            if second.get('cost') or second.get('alternative') or second.get('limit'):
                return None
            tail=[{'op':'optional','operations':second['operations']}] if second['optional'] else second['operations']
            if second.get('condition'):
                tail=[{'op':'if','predicate':second['condition'],'then':tail}]
            initial=[{'op':'optional','operations':first['operations']}] if optional or first['optional'] else first['operations']
            return effect('action',initial+[{'op':'effect_block','operations':tail}])
    return None


class RevealMixin:
    def _reveal_matches(self,cid,predicate):
        if predicate.get('not_type') and self.cards[cid]['type']==predicate['not_type']:
            return False
        return self.card_matches(cid,{k:v for k,v in predicate.items() if k!='not_type'})

    def _reveal_public(self,s,player,cards):
        for card in cards:
            s.public_events.append({'event':'reveal','player':player,'card':card})

    def _reveal_finish(self,s,q):
        self._run_program(s,q['remaining'],q['owner'],q['source'],q['context'])

    def _reveal_start_player(self,s,op,remaining,owner,source,context,player):
        p=s.players[player]
        if op.get('shuffle_before'):
            self._shuffle(s,player)
        quantity=op.get('count_if_drop') if op.get('count_if_drop') is not None and context.get('event',{}).get('played_with_drop') else op.get('count',1)
        # Fewer cards than the text names is as much as possible (1.2.3, the Reflection example);
        # none is `success` False, an effect that didn't happen (6.1.1).
        count=min(max(0,self.quantity(s,quantity,owner,source,context.get('event',{}))),len(p.deck))
        if not count:
            context['success']=False
            if op.get('otherwise_operations'):
                self._run_program(s,[{'op':'effect_block','operations':op['otherwise_operations']}]+remaining,owner,source,context)
                return True
            return False
        # `private`: a declined "you may reveal" (compile_reveal): the card is not revealed (6.1.4),
        # only its player looks at it as the later sentences direct (7.1.3).
        public=op['op'] in {'reveal_top','reveal_many'} and not op.get('private')
        if public and not op.get('already_revealed'):
            self._reveal_public(s,player,p.deck[:count])
        if op['op']=='reveal_top':
            card=p.deck[0]
            matched=self.card_matches(card,op['filter'])
            if not matched:
                if op['on_miss']=='bottom':
                    p.deck.append(p.deck.pop(0))
                context['success']=False
                if op['on_miss']=='bottom' or op.get('otherwise_operations'):
                    # "If it's X, put it into your hand. Otherwise, put it on the bottom": the
                    # "otherwise" alternative was performed, so this effect fully resolved (6.1.1).
                    context['limit_alternative']=True
                if op.get('otherwise_operations'):
                    self._run_program(s,[{'op':'effect_block','operations':op['otherwise_operations']}]+remaining,owner,source,context)
                    return True
                return False
            if not op.get('optional_take') and op['destination']=='hand':
                p.hand.append(p.deck.pop(0))
                context['success']=True
                return False
            if op['destination']=='play' and not op.get('optional_take') and not self.rule_can_play(s,player,card):
                context['success']=False
                return False
            self._suspend(s,'reveal_top_choice',owner,source,remaining,context,
                          operation=op,zone_owner=player,public=public,count=1)
            s.selection['player']=player
            return True
        if op['op']=='reveal_many':
            # Revealing and taking are separate instructions; first reveal the
            # complete group, then move matching cards without treating it as draw.
            selected=[i for i,c in enumerate(p.deck[:count]) if self.card_matches(c,op['filter'])]
            taken=[]
            for i in reversed(selected):
                taken.append(p.deck.pop(i))
            p.hand.extend(reversed(taken))
            count-=len(selected)
            if not count:
                context['success']=bool(selected)
                return False
            self._suspend(s,'reveal_order',owner,source,remaining,context,
                          operation=op,zone_owner=player,public=True,count=count,offset=0)
            return True
        if op.get('destination') is None:
            self._suspend(s,'reveal_place',owner,source,remaining,context,
                          operation=op,zone_owner=player,public=False,count=count)
            return True
        self._suspend(s,'reveal_take',owner,source,remaining,context,
                      operation=op,zone_owner=player,public=False,count=count,take_remaining=op.get('take',1),
                      quota_remaining=[row['count'] for row in op.get('take_quotas',[])])
        return True

    def start_reveal(self,s,op,remaining,owner,source,context):
        kind=op['op']
        if kind=='reveal_name_pair':
            pool=self.targets(s,{'type':'Character','side':'any','other':True},owner,source)
            if not pool:
                context['success']=False
                return False
            self._suspend(s,'reveal_name_pair_character',owner,source,remaining,context,operation=op,pool=pool)
            return True
        if kind=='reveal_partition':
            count=min(op['count'],len(s.players[owner].deck))
            if not count:
                return False
            self._suspend(s,'reveal_partition_ink',owner,source,remaining,context,operation=op,
                          zone_owner=owner,public=False,count=count)
            return True
        if kind=='reveal_inkwell':
            self._suspend(s,'reveal_inkwell_look' if op['optional_look'] else 'reveal_inkwell_take',owner,source,remaining,context,
                          operation=op,zone_owner=owner,zone='inkwell',public=False,count=len(s.players[owner].inkwell),
                          looked=not op['optional_look'],did_action=not op['optional_look'])
            return True
        if kind=='reveal_name':
            self._suspend(s,'reveal_name',owner,source,remaining,context,operation=op)
            return True
        if kind=='reveal_search':
            self._suspend(s,'reveal_search',owner,source,remaining,context,operation=op,zone_owner=owner,
                          public=False,count=len(s.players[owner].deck))
            return True
        if kind=='reveal_hand':
            if op.get('side')=='any' and 'player' not in op:
                self._suspend(s,'reveal_hand_player',owner,source,remaining,context,operation=op)
                return True
            player=op.get('player',owner if op.get('side')=='own' else 1-owner)
            p=s.players[player]
            if not op.get('private'):
                self._reveal_public(s,player,p.hand)
            indices=[i for i,c in enumerate(p.hand) if self._reveal_matches(c,op.get('filter',{}))]
            if op.get('discard_all'):
                selected=set(indices)
                cards=[c for i,c in enumerate(p.hand) if i in selected]
                p.hand=[c for i,c in enumerate(p.hand) if i not in selected]
                self._to_discard(s,player,cards,'hand')
                for cid in cards:
                    self._emit(s,'discarded',player,card=cid)
                context['success']=True
                return False
            if op.get('discard') and not indices or not op.get('discard') and not op.get('private'):
                return False
            self._suspend(s,'reveal_hand_choice',owner,source,remaining,context,operation=op,
                          zone_owner=player,public=not op.get('private'),zone='hand',count=len(p.hand))
            if op.get('chooser')=='recipient':
                s.selection['player']=player
            return True
        if kind=='reveal_both':
            players=[s.active,1-s.active]
            if op.get('shuffle'):
                for player in players:
                    self._shuffle(s,player)
            cards={player:s.players[player].deck[0] for player in players if s.players[player].deck}
            for player,card in cards.items():
                self._reveal_public(s,player,[card])
            if op.get('draw_colors'):
                count=len({color for card in cards.values() for color in self.cards[card]['colors']})
                self._draw(s.players[owner],count,s,owner)
                context['success']=bool(count)
                return False
            if op.get('highest_cost'):
                maximum=max((self.cards[c]['cost'] for c in cards.values()),default=None)
                for player,card in cards.items():
                    p=s.players[player]
                    cid=p.deck.pop(0)
                    if self.cards[card]['cost']==maximum:
                        p.hand.append(cid)
                    else:
                        p.deck.append(cid)
                context['success']=bool(cards)
                return False
            children=[{**op,'op':'reveal_top','already_revealed':True,'player':player} for player in players if player in cards]
            self._run_program(s,children+remaining,owner,source,context)
            return True  # the child continuation owns the complete remainder
        if op.get('side')=='any' and 'player' not in op:
            self._suspend(s,'reveal_player',owner,source,remaining,context,operation=op)
            return True
        return self._reveal_start_player(s,op,remaining,owner,source,context,op.get('player',owner))

    def nameable_names(self):
        """The names offered for "Name a card": every card name, once (official 5.2.6: a name,
        never a version; 5.2.6.1: an ampersand character's singular names too), whatever the deck
        holds. Printings that capitalize a name differently are the same name; the catalog's
        spelling is kept."""
        from cost_patterns import printed_names
        names={}
        for card in self.cards.values():
            for name in [card['base_name'],*sorted(printed_names(card))]:
                names.setdefault(name.casefold(),name)
        for name in sorted(OFFICIAL_NAMES):
            names.setdefault(name.casefold(),name)
        return sorted(names.values())

    def reveal_choices(self,s):
        q=s.selection; kind=q['kind']; op=q['operation']; p=s.players[q.get('zone_owner',q['owner'])]
        if kind=='reveal_name_pair_character':
            return [{'kind':'vm_reveal_character','target':uid} for uid in q['pool']]
        if kind=='reveal_name_pair_hand':
            return [{'kind':'vm_reveal_name_pair','index':i} for i,cid in enumerate(p.hand) if self.cards[cid]['type']=='Character']+[{'kind':'vm_reveal_name_pair_fail'}]
        if kind in {'reveal_partition_ink','reveal_partition_top'}:
            return [{'kind':'vm_reveal_partition','index':index} for index in range(q['count'])]
        if kind=='reveal_inkwell_look':
            return [{'kind':'vm_reveal_inkwell_look','accept':accept} for accept in (False,True)]
        if kind=='reveal_inkwell_take':
            return [{'kind':'vm_reveal_inkwell_finish'}]+[{'kind':'vm_reveal_inkwell_take','index':i} for i in range(len(p.inkwell))]
        if kind=='reveal_name':
            return [{'kind':'vm_reveal_name','name':name} for name in self.nameable_names()]
        if kind=='reveal_search':
            return [{'kind':'vm_reveal_search_take','index':i} for i,c in enumerate(p.deck) if self._reveal_matches(c,op['filter'])]+[{'kind':'vm_reveal_search_fail'}]
        if kind=='reveal_hand_player':
            return [{'kind':'vm_reveal_hand_player','player':player} for player in (0,1)]
        if kind=='reveal_hand_choice':
            if op.get('discard'):
                return [{'kind':'vm_reveal_hand_discard','index':i} for i,c in enumerate(p.hand) if self._reveal_matches(c,op['filter'])]
            return [{'kind':'vm_reveal_done'}]
        if kind=='reveal_player':
            return [{'kind':'vm_reveal_player','player':i} for i in (0,1)]
        if kind=='reveal_top_choice':
            actions=[]
            if op.get('optional_take'):
                actions.append({'kind':'vm_reveal_decline'})
            if op['destination']=='play':
                if self.rule_can_play(s,q['zone_owner'],p.deck[0]):
                    options=self.entry_choice_options(self.cards[p.deck[0]],forced_exerted=op.get('exerted',False))
                    actions.extend({'kind':'vm_reveal_play','exerted':value} for value in options)
                elif not actions:
                    actions.append({'kind':'vm_reveal_decline'})
            else:
                actions.append({'kind':'vm_reveal_take','index':0})
            return actions
        if kind=='reveal_take':
            indices=[i for i,c in enumerate(p.deck[:q['count']]) if self.card_matches(c,op['filter'])]
            if op.get('take_quotas'):
                indices=[i for i in indices if any(q['quota_remaining'][j] and self.card_matches(p.deck[i],row['filter']) for j,row in enumerate(op['take_quotas']))]
            actions=[]
            for index in indices:
                if op['destination']=='play':
                    if not self.rule_can_play(s,q['zone_owner'],p.deck[index]):
                        continue
                    options=self.entry_choice_options(self.cards[p.deck[index]],forced_exerted=op.get('exerted',False))
                    actions.extend({'kind':'vm_reveal_play','index':index,'exerted':value} for value in options)
                else:
                    actions.append({'kind':'vm_reveal_take','index':index})
            if op.get('optional_take') or not indices or not actions:
                actions.append({'kind':'vm_reveal_decline'})
            if op['destination']=='deck_either':
                return [{'kind':'vm_reveal_deck_either','index':index,'destination':destination}
                        for index in indices for destination in ('top','bottom')]
            return actions
        if kind=='reveal_order':
            return [{'kind':'vm_reveal_order','index':i} for i in range(q.get('offset',0),q.get('offset',0)+q['count'])]
        if kind=='reveal_place':
            destinations=['top','discard'] if op['rest']=='top_or_discard' else ['top','bottom']
            return [{'kind':'vm_reveal_place','destination':destination} for destination in destinations]
        raise RuntimeError('Unknown reveal selection: '+kind)

    def resume_reveal(self,s,action,q):
        kind=q['kind']; op=q['operation']; owner,source,context=q['owner'],q['source'],q['context']
        if kind=='reveal_name_pair_character':
            self.record_chosen(s,q['player'],action['target'],source,context)
            q.update(kind='reveal_name_pair_hand',target=action['target'],zone_owner=owner,zone='hand',public=False,count=len(s.players[owner].hand))
            s.selection=q
            return
        if kind=='reveal_name_pair_hand':
            from cost_patterns import printed_names
            context['success']=False
            if action['kind']=='vm_reveal_name_pair':
                cid=s.players[owner].hand[action['index']]
                self._reveal_public(s,owner,[cid])
                _,target=self.find(s,q['target'])
                if target and printed_names(self.cards[target.card]) & printed_names(self.cards[cid]):
                    self._draw(s.players[owner],1,s,owner)
                    context['success']=True
            self._reveal_finish(s,q)
            return
        if kind in {'reveal_partition_ink','reveal_partition_top'}:
            p=s.players[q['zone_owner']]
            cid=p.deck.pop(action['index']);q['count']-=1
            if kind=='reveal_partition_ink':
                self._put_inkwell(s,q['zone_owner'],[cid],exerted=True,origin_zone='deck')
                if q['count']:
                    q['kind']='reveal_partition_top';s.selection=q
                    return
            else:
                p.deck.insert(0,cid)
                if q['count']:
                    p.deck.append(p.deck.pop(1))
            self._reveal_finish(s,q)
            return
        if kind=='reveal_inkwell_look':
            q.update(kind='reveal_inkwell_take',looked=action['accept'],did_action=action['accept'])
            s.selection=q
            return
        if kind=='reveal_inkwell_take':
            p=s.players[q['zone_owner']]
            if action['kind']=='vm_reveal_inkwell_take':
                p.hand.append(p.inkwell.pop(action['index']))
                q['did_action']=True
            if q['did_action']:
                p.ready_ink=0
            self._reveal_finish(s,q)
            return
        if kind=='reveal_name':
            # Official 5.2.6: the named card is matched on its name line only, never its version;
            # 5.2.6.1 and 5.2.6.2 Example B: the name named must be exactly one of its names
            # (naming Flotsam matches Flotsam & Jetsam; naming Flotsam & Jetsam doesn't match Flotsam).
            from cost_patterns import printed_names
            p=s.players[owner]
            s.public_events.append({'event':'name_card','player':owner,'name':action['name']})
            if p.deck:
                cid=p.deck[0]
                self._reveal_public(s,owner,[cid])
                named=action['name'].casefold()
                if any(name.casefold()==named for name in printed_names(self.cards[cid])):
                    p.hand.append(p.deck.pop(0))
                    p.lore+=op['lore']
                    context['success']=True
                else:
                    context['success']=False
            else:
                context['success']=False
            self._reveal_finish(s,q)
            return
        if kind=='reveal_hand_player':
            child={**op,'player':action['player']}
            if not self.start_reveal(s,child,q['remaining'],owner,source,context):
                self._reveal_finish(s,q)
            return
        if kind=='reveal_search':
            if action['kind']=='vm_reveal_search_take':
                p=s.players[q['zone_owner']]
                cid=p.deck.pop(action['index']);p.hand.append(cid)
                self._reveal_public(s,q['zone_owner'],[cid])
                if op.get('shuffle')=='success':
                    self._shuffle(s,q['zone_owner'])
                context['success']=True
            else:
                context['success']=False
            if op.get('shuffle')=='always':
                self._shuffle(s,q['zone_owner'])
            self._reveal_finish(s,q)
            return
        if kind=='reveal_hand_choice':
            if action['kind']=='vm_reveal_hand_discard':
                p=s.players[q['zone_owner']]
                cid=p.hand.pop(action['index'])
                self._to_discard(s,q['zone_owner'],[cid],'hand')
                self._emit(s,'discarded',q['zone_owner'],card=cid)
            self._reveal_finish(s,q)
            return
        if kind=='reveal_player':
            child={**op,'player':action['player']}
            if not self._reveal_start_player(s,child,q['remaining'],owner,source,context,action['player']):
                self._reveal_finish(s,q)
            return
        player=q['zone_owner']; p=s.players[player]
        if kind in {'reveal_top_choice','reveal_take'}:
            if action['kind']=='vm_reveal_decline':
                # A declined card of the named kind takes "Otherwise" like any other (decision 6):
                # `on_decline` for a revealed top card, the look's "rest" placement for the others
                # (Charles Muntz - Obsessive Explorer: either the top or the bottom, 1.4.3).
                if kind=='reveal_top_choice':
                    if op.get('on_decline')=='bottom':
                        p.deck.append(p.deck.pop(0))
                    context['success']=False
                    if op.get('otherwise_operations'):
                        self._run_program(s,[{'op':'effect_block','operations':op['otherwise_operations']}]+q['remaining'],owner,source,context)
                        return
                    self._reveal_finish(s,q)
                    return
                if q.get('take_remaining',1)>=op.get('take',1):
                    # 6.1.1/6.1.4: nothing taken (a declined "may", or no card that qualifies): the
                    # effect isn't fully resolved. Taking fewer than the text names is as much as
                    # possible (1.2.3), a normal resolution.
                    self.limit_unresolved(context)
            else:
                index=action.get('index',0)
                if op['destination']=='play':
                    self.prepare_free_play(s,player,p.deck[index])
                cid=p.deck.pop(index); q['count']-=1
                q['take_remaining']=q.get('take_remaining',1)-1
                if op.get('take_quotas'):
                    quota=next(j for j,row in enumerate(op['take_quotas']) if q['quota_remaining'][j] and self.card_matches(cid,row['filter']))
                    q['quota_remaining'][quota]-=1
                if op.get('reveal_take') and not q.get('public'):
                    self._reveal_public(s,player,[cid])
                if op['destination']=='play':
                    self.enter_played(s,player,cid,exerted=bool(action['exerted'] or op.get('exerted')),deferred=True,entry_choice=action['exerted'])
                elif op['destination']=='deck_either':
                    if action['destination']=='top':
                        p.deck.insert(0,cid)
                        q['offset']=1
                    else:
                        p.deck.append(cid)
                elif op['destination']=='deck_top':
                    p.deck.insert(0,cid)
                    q['offset']=1
                else:
                    p.hand.append(cid)
                    p.lore+=op.get('reward_lore',0)
                context['success']=True
                if kind=='reveal_take' and q['count'] and q['take_remaining']>0:
                    s.selection=q
                    return
            if q['count'] and op.get('rest')=='discard':
                cards=p.deck[:q['count']];del p.deck[:q['count']]
                self._to_discard(s,player,cards,'deck')
                q['count']=0
            if q['count']:
                if op.get('rest')=='either':
                    q.update(kind='reveal_place')
                else:
                    q.update(kind='reveal_order',offset=q.get('offset',0))
                s.selection=q
                return
        elif kind=='reveal_order':
            cid=p.deck.pop(action['index'])
            if op.get('rest')=='inkwell':
                self._put_inkwell(s,player,[cid],exerted=True,origin_zone='deck')
            elif op.get('rest')=='discard':
                self._to_discard(s,player,[cid],'deck')
            else:
                p.deck.append(cid)
            q['count']-=1
            if q['count']:
                s.selection=q
                return
        elif kind=='reveal_place':
            destination=action['destination']
            if destination=='top' and op.get('destination') is None:
                # "Look at the top card of your deck. You may put it on either the top or the
                # bottom" (Chief Tui - Weaving a Tale): putting it back on top changes nothing, the
                # same as declining the "may" (6.1.4), so that effect resolved with no effect and
                # the ability isn't fully resolved (6.1.1).
                self.limit_unresolved(context)
            if destination=='bottom':
                p.deck.append(p.deck.pop(0))
            elif destination=='discard':
                self._to_discard(s,player,[p.deck.pop(0)],'deck')
            elif destination!='top':
                raise RuntimeError('Unrecognized deck placement.')
        else:
            raise RuntimeError('Unknown reveal continuation: '+kind)
        self._reveal_finish(s,q)

    def reveal_observation(self,s,q,seat):
        result=deepcopy(q)
        if 'zone_owner' in q:
            p=s.players[q['zone_owner']]
            offset=q.get('offset',0)
            cards=p.hand if q.get('zone')=='hand' else p.inkwell if q.get('zone')=='inkwell' else p.deck[offset:offset+q['count']]
            result['visible_cards']=list(cards) if q.get('public') or seat==q['player'] else None
            if q.get('zone')=='inkwell' and not q['looked']:
                result['visible_cards']=None
        return result
