"""Generic action planning and public-information self-play deck search.

This module cannot load benchmark decks. Search starts from uniformly sampled
legal cards and is scored only on games against its own generated population.
"""
from collections import Counter
from copy import deepcopy
import hashlib
from itertools import combinations
import json
import random
from pathlib import Path

from engine import Engine


def plan(engine, initial, depth=8, width=60, objective='draw'):
    """Bounded, full-information, single-turn beam search for explicit scenarios.

    No bounce/ready/other combo motifs are encoded. Search branches over executable
    turn actions and choices. This is not the hidden-information match policy.
    """
    if depth < 1 or width < 1 or objective not in {'draw', 'lore'}:
        raise ValueError('Invalid planning budget/objective.')
    seat = initial.active
    base = initial.players[seat]

    def score(s):
        p = s.players[seat]
        if s.winner is not None:
            return 100000 if s.winner == seat else -100000
        if objective == 'draw':
            return 100 * (p.drawn - base.drawn) + (p.lore - base.lore)
        return 100 * (p.lore - base.lore) + (p.drawn - base.drawn)

    frontier = [(initial, [])]
    seen = {initial.key()}
    best = (initial, [])
    expanded = 0
    for _ in range(depth):
        next_states = []
        for state, path in frontier:
            if state.winner is not None:
                continue
            for action in engine.legal_actions(state):
                if action['kind'] == 'end':
                    continue
                child = engine.step(state, action, check_legal=False)
                expanded += 1
                key = child.key()
                if key in seen:
                    continue
                seen.add(key)
                pair = (child, path + [action])
                # A result must finish resolving its pending action and triggers.
                if not child.pending and not child.bag and not child.selection and not child.singing and not child.challenge and score(child) > score(best[0]):
                    best = pair
                next_states.append(pair)
        frontier = sorted(next_states, key=lambda pair: score(pair[0]), reverse=True)[:width]
        if not frontier:
            break
    return {'actions': best[1], 'score': score(best[0]),
            'draw_delta': best[0].players[seat].drawn - base.drawn,
            'lore_delta': best[0].players[seat].lore - base.lore,
            'expanded': expanded, 'depth': depth, 'width': width,
            'optimality_proven': False, 'scope': 'full_information_single_turn',
            'catalog_sha256': engine.catalog['catalog_sha256']}


def estimated_amount(operation):
    # The baseline policy uses a neutral one-unit estimate when a quantity needs
    # live game state. This is a scoring heuristic, never engine resolution.
    value=operation.get('amount',1)
    return value if type(value) is int else 1


def card_value(c):
    if c['type'] != 'Character':
        return sum(2 * estimated_amount(o) for e in c['effects'] for o in e['operations'])
    return 2 * c['lore'] + .6 * c['strength'] + .5 * c['willpower'] + .8 * ('Evasive' in c['keywords'])


def choose_action(cards, observation, actions, rng):
    """A transparent generic baseline; receives no hidden state or card labels."""
    seat = observation['seat']
    own = observation['players'][seat]
    other = observation['players'][1 - seat]
    board = {b['uid']: (i, b) for i, p in enumerate(observation['players']) for b in p['board']}

    def effect_value(effect, target=None):
        value = 0
        for op in effect['operations']:
            amount=estimated_amount(op)
            if op['op'] == 'draw':
                value += 5 * amount if own['deck_size'] >= amount else -10000
            elif op['op'] == 'lore':
                value += 5 * amount
            elif op['op'] in {'banish', 'damage', 'return_hand', 'ready'} and target in board:
                owner, b = board[target]
                c = cards[b['card']]
                ours = owner == seat
                if op['op'] == 'banish':
                    value += (-1 if ours else 1) * card_value(c)
                elif op['op'] == 'damage':
                    damage = max(0, amount - c['keywords'].get('Resist', 0))
                    value += (-1 if ours else 1) * (card_value(c) if damage + b['damage'] >= c['willpower'] else damage)
                elif op['op'] == 'return_hand':
                    if ours:
                        rewards = sum(estimated_amount(o) for e in c['effects'] if e['trigger'] in {'leaves', 'played_or_leaves'} for o in e['operations'])
                        value += 4 * rewards - c['cost'] - (c['lore'] if b['ready'] and b['dry'] else 0)
                    else:
                        value += card_value(c) * .7
                elif op['op'] == 'ready':
                    activations = [e for e in c['effects'] if e['trigger'] == 'activate' and e['cost'].get('exert')]
                    value += (5 if activations and not b['ready'] and (b['dry'] or c['type'] == 'Item') else 0) * (1 if ours else -1)
            elif op['op'] in {'banish_all', 'damage_all'}:
                value += sum(card_value(cards[b['card']]) for b in other['board']) - sum(card_value(cards[b['card']]) for b in own['board'])
            elif op['op'] == 'draw_both':
                value += own['hand_size'] * -2 + other['hand_size'] * 2
        return value

    def score(a):
        k = a['kind']
        if k == 'end':
            return 0
        if k=='discard_choice':
            return -sum(card_value(cards[own['hand'][i]]) for i in a['indices'])
        if k in {'resolve', 'resolve_action'}:
            e = observation['pending'][0] if k == 'resolve_action' else observation['bag'][a['index']]
            if a.get('skip'):
                return 0
            if a.get('alternative'):
                return -card_value(cards[e['card']])
            return effect_value(e['effect'], a.get('target')) + .01
        if k == 'quest':
            c = cards[board[a['source']][1]['card']]
            return 100000 if own['lore'] + c['lore'] >= 20 else 8 * c['lore']
        if k == 'challenge':
            attacker = board[a['source']][1]
            defender = board[a['target']][1]
            ac, dc = cards[attacker['card']], cards[defender['card']]
            dealt = max(0, ac['strength'] + ac['keywords'].get('Challenger', 0) - dc['keywords'].get('Resist', 0))
            taken = max(0, dc['strength'] - ac['keywords'].get('Resist', 0))
            return ((card_value(dc) + 4 * dc['lore']) if defender['damage'] + dealt >= dc['willpower'] else dealt) - (card_value(ac) if attacker['damage'] + taken >= ac['willpower'] else taken) - 1
        if k == 'activate':
            b = board[a['source']][1]
            e = b.get('effects',cards[b['card']]['effects'])[a['effect']]
            targets = list(board) or [None]
            return max(effect_value(e, t) for t in targets) - 1 - e['cost'].get('ink', 0)
        if k == 'ink':
            source_zone=own['discard'] if a.get('zone')=='discard' else own['hand']
            c = cards[source_zone[a['index']]]
            max_cost = max([cards[cid]['cost'] for cid in own['hand']] + [0])
            return (12 if own['ink_size'] < min(max_cost, 8) else -4) - .3 * card_value(c)
        if k in {'play', 'sing', 'shift'}:
            c = cards[own['hand'][a['index']]]
            value = card_value(c) - .5 * c['cost']
            if c['type'] == 'Action':
                value = max([effect_value(e, t) for e in c['effects'] for t in list(board) or [None]] or [0]) - 1
            if k == 'sing':
                value -= 2 * cards[board[a['source']][1]['card']]['lore']
            return value
        return -100

    return max(actions, key=lambda a: (score(a), rng.random()))


def run_match(engine, decks, seed, starting_player=0, max_actions=1200, max_turns=100, keep_trace=False):
    state = engine.new_game(decks, seed, starting_player)
    rngs = [random.Random(seed * 104729 + seat) for seat in (0, 1)]
    # Labels and raw text are unnecessary to the policy and deliberately removed.
    cards = {cid: {k: v for k, v in c.items() if k not in {'label', 'source_text', 'clarifications'}} for cid, c in engine.cards.items()}
    for _ in range(max_actions):
        if state.winner is not None or state.turn > max_turns:
            break
        seat = state.selection['player'] if state.selection else state.pending[0]['controller'] if state.pending else state.bag_owner if state.bag else state.active
        actions = engine.legal_actions(state)
        obs = engine.observation(state, seat)
        action = choose_action(cards, obs, actions, rngs[seat])
        state = engine.step(state, action, check_legal=False)
    result = {'winner': state.winner, 'resolved': state.winner is not None,
              'lore': [p.lore for p in state.players], 'turns': state.turn,
              'actions': len(state.trace) - 1, 'seed': seed, 'starting_player': starting_player,
              'replay_sha256': engine.replay_digest(state)}
    if keep_trace:
        result['trace'] = state.trace
        result['decks'] = decks
    return result


def _deck_filter_matches(card,predicate):
    """Printed deck-construction characteristics, with no game-state inputs."""
    from cost_patterns import printed_names
    allowed={'any_of','type','classification','color','names','keyword','max_cost','exact_cost'}
    if set(predicate)-allowed:
        raise ValueError('Unsupported deck-construction sampling filter.')
    return (not predicate.get('any_of') or any(_deck_filter_matches(card,p) for p in predicate['any_of'])) and (
        not predicate.get('type') or card['type']==predicate['type']) and (
        not predicate.get('classification') or predicate['classification'] in card.get('classifications',[])) and (
        not predicate.get('color') or predicate['color'] in card['colors']) and (
        not predicate.get('names') or bool(set(predicate['names']) & printed_names(card))) and (
        not predicate.get('keyword') or predicate['keyword'] in card['keywords']) and (
        predicate.get('max_cost') is None or card['cost']<=predicate['max_cost']) and (
        predicate.get('exact_cost') is None or card['cost']==predicate['exact_cost'])


def _deck_exceptions(cards,deck):
    return [(cid,row) for cid in sorted(set(deck)) for row in cards[cid].get('statics',[])
            if row.get('static')=='rule_modifier' and row.get('rule')=='deck_ink_exception']


def _deck_colors(cards,deck):
    exceptions=_deck_exceptions(cards,deck)
    return {color for cid in deck if not any((not row.get('other') or cid!=source)
            and _deck_filter_matches(cards[cid],row['filter']) for source,row in exceptions)
            for color in cards[cid]['colors']}


def _deck_pool(cards,colors):
    colors=set(colors)
    base=[cid for cid,c in sorted(cards.items()) if set(c['colors'])<=colors]
    exceptions=_deck_exceptions(cards,base)
    return [cid for cid,card in sorted(cards.items()) if cid in base or (
        # A permission card must itself match the deck's ink types; it cannot
        # bootstrap its own inclusion through the exception it supplies.
        not _deck_exceptions(cards,[cid]) and any((not row.get('other') or cid!=source)
        and _deck_filter_matches(card,row['filter']) for source,row in exceptions))]


def random_deck(cards, colors, rng):
    colors=set(colors)
    if len(colors)>2:
        raise ValueError('A deck sampler requires at most two base ink colors.')
    pool=_deck_pool(cards,colors)
    if len(pool) < 15:
        raise ValueError('Not enough fully supported cards for a legal deck.')
    # Rejection sampling is uniform over legal copy samples from this pool.
    # Off-color cards require an applicable permission in the sampled deck.
    for _ in range(512):
        deck=sorted(rng.sample(pool*4,60))
        if _deck_colors(cards,deck)<=colors:
            return deck
    # Sparse synthetic pools can make permission draws unlikely. Fall back to
    # the ordinary ink pool while preserving legality and the caller's budget.
    base=[cid for cid in pool if set(cards[cid]['colors'])<=colors]
    if len(base)<15:
        raise ValueError('Could not sample a legal deck with the available ink permissions.')
    return sorted(rng.sample(base*4,60))


def mutate(deck, cards, rng, changes=6):
    from official_identity import canonical_card_id
    aliases={printing['id']:cid for cid,card in cards.items() for printing in card.get('printing_aliases',[])}
    result=[canonical_card_id({'printing_aliases':{'ids':aliases}},cid) for cid in deck]
    colors=_deck_colors(cards,result)
    if len(result)!=60 or len(colors)>2 or max(Counter(result).values(),default=0)>4:
        raise ValueError('Mutation requires a legal 60-card starting deck.')
    pool=_deck_pool(cards,colors)
    for _ in range(changes):
        index = rng.randrange(60)
        counts = Counter(result)
        choices=[cid for cid in pool if counts[cid]-(cid==result[index])<4
                 and _deck_colors(cards,result[:index]+[cid]+result[index+1:])<=colors]
        result[index] = rng.choice(choices)
    return sorted(result)


def evolve(engine, seed=20261114, population=16, generations=4, games_per_pair=2):
    if population < 4 or generations < 1 or games_per_pair < 1:
        raise ValueError('Need population >=4, generations >=1, games_per_pair >=1.')
    rng = random.Random(seed)
    colors = sorted({color for c in engine.cards.values() for color in c['colors']})
    color_pairs = list(combinations(colors, 2))
    decks = [random_deck(engine.cards, color_pairs[i % len(color_pairs)], rng) for i in range(population)]
    history = []
    games = 0
    unresolved = 0
    ranked = []
    for generation in range(generations):
        scores = [0.] * population
        for i in range(population):
            j = (i + 1) % population
            for trial in range(games_per_pair):
                match_seed = seed + generation * 100000 + i * 100 + trial
                for start in (0, 1):
                    result = run_match(engine, [decks[i], decks[j]], match_seed, start)
                    games += 1
                    if not result['resolved']:
                        unresolved += 1
                        # Unresolved games do not count as wins for either deck.
                        continue
                    scores[i if result['winner'] == 0 else j] += 1
        ranked = sorted(zip(scores, decks), key=lambda pair: pair[0], reverse=True)
        history.append({'generation': generation, 'best_training_wins': ranked[0][0]})
        if generation + 1 < generations:
            elites = [d for _, d in ranked[:max(2, population // 4)]]
            decks = list(elites)
            # Retain exploration across all color pairs; no meta color labels.
            while len(decks) < population:
                if len(decks) % 4 == 0:
                    decks.append(random_deck(engine.cards, rng.choice(color_pairs), rng))
                else:
                    decks.append(mutate(rng.choice(elites), engine.cards, rng))
    payload = {'experiment': 'supported_subset_self_play', 'meta_discovery_claim': False,
               'implementation_sha256': implementation_hashes(),
               'seed': seed, 'population': population, 'generations': generations,
               'games_per_pair_per_starting_seat': games_per_pair, 'games': games,
               'unresolved_games': unresolved, 'catalog_sha256': engine.catalog['catalog_sha256'],
               'input_sources': ['executable-graph.jsonld'],
               'initialization': 'legal card-copy sampling across ink pairs and typed deck ink permissions; no decklist seeds',
               'policy': 'public_information_heuristic_v1',
               'history': history,
               'decks': [{'training_wins': score, 'cards': dict(sorted(Counter(deck).items()))}
                         for score, deck in ranked]}
    payload['run_sha256'] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return payload


def implementation_hashes():
    folder = Path(__file__).resolve().parent
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
            for name in ['engine.py','resolution.py','events.py','durations.py','expressions.py','card_identity.py','official_identity.py','costs.py','floating.py','batch_rules.py','replacement_rules.py','movement_rules.py','static_rules.py','zone_rules.py','control_rules.py','classification_rules.py','shift_rules.py','play_rules.py','damage_rules.py','ink_rules.py','choice_rules.py','cost_patterns.py','linked_rules.py','reveal_rules.py','predicate_rules.py','event_patterns.py','extra_patterns.py','applied_rules.py','target_rules.py','chosen_rules.py','search.py','rules_catalog.py','ontology.ttl']}
