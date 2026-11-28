"""Complete modal and hand-refill instructions (6.1.8.1,6.7.6)."""
import re
import lab

CONTROL_OPERATORS={'refill_hand'}


def compile_control(a):
    from rules_catalog import compile_effect,condition,effect,_scoped_operations
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a['type']=='triggered':
        m=re.fullmatch(r'At the end of each player\x27s turn, if they have more than (\d+) cards in their hand, they choose and discard cards until they have (\d+)\. If they have fewer than (\d+) cards in their hand, they draw until they have (\d+)\.',text)
        if m and len(set(m.groups()))==1:
            child=effect('event',[{'op':'refill_hand','limit':int(m[1]),'side':'active','discard_excess':True}])
            child['listen']={'events':['turn_end'],'side':'any'}
            return child
        return None
    if a['type']!='action':
        return None
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    m=re.fullmatch(r'[Tt]he player or players with the most cards in their hands choose and discard (\d+) cards\.',body)
    if m:
        return effect('action',[{'op':'refill_hand','side':'most','discard_only':int(m[1])}],optional)
    if body.lower()=='if chosen opponent has more cards in their hand than you, draw cards until you have the same number.':
        return effect('action',[{'op':'refill_hand','side':'own','opponent_limit':True}],optional)
    m=re.fullmatch(r'[Dd]raw until you have (\d+) cards in your hand\.',body)
    if m:
        return effect('action',[{'op':'refill_hand','limit':int(m[1]),'side':'own'}],optional)
    m=re.fullmatch(r'[Ee]ach player with fewer than (\d+) cards in their hand draws until they have (\d+)\.',body)
    if m and m[1]==m[2]:
        return effect('action',[{'op':'refill_hand','limit':int(m[1]),'side':'both'}],optional)
    m=re.fullmatch(r'[Cc]hoose one of the following\. If (.+?), choose both instead: • (.+)',body)
    if m and (predicate:=condition(m[1])):
        pieces=[compile_effect({'type':'action','effect':part}) for part in m[2].split(' • ')]
        if len(pieces)==2 and all(pieces):
            branches=[_scoped_operations(p) for p in pieces]
            return effect('action',[{'op':'if','predicate':predicate,'then':branches[0]+branches[1],
                                     'else':[{'op':'branch','branches':branches}]}],optional)
    return None


def freeze_refill(s,op,owner):
    if op['side']=='most':
        maximum=max(len(p.hand) for p in s.players)
        return [{'op':'refill_prepared','player':player,'draw':0,'discard':op['discard_only']}
                for player in (s.active,1-s.active) if len(s.players[player].hand)==maximum]
    limit=len(s.players[1-owner].hand) if op.get('opponent_limit') else op['limit']
    players=[s.active,1-s.active] if op['side']=='both' else [s.active] if op['side']=='active' else [owner]
    return [{**op,'op':'refill_prepared','player':player,
             'draw':max(0,limit-len(s.players[player].hand)),
             'discard':max(0,len(s.players[player].hand)-limit) if op.get('discard_excess') else 0} for player in players]
