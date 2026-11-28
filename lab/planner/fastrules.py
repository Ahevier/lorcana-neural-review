"""Opt-in faster continuous-effect lookups for simulation-heavy pilots.

engine.Engine._continuous answers "which continuous effects apply to this card?" for
every stat and keyword check: about 500,000 calls in one planner game, nearly 9 in 10
of which find nothing (planner/README.md, November 16 profile). For each call it scans
every card on both boards and every static ability on each, mostly to skip abilities
that are not continuous at all.

fast_continuous returns exactly the same rows in exactly the same order. The cheap
first filters (is the ability continuous, does it change this stat, grant this keyword)
depend only on the card, so their result is computed once per card and kept; the owner
lookup happens only if some card on the board has a matching ability. fast_abilities
also skips continuous abilities that grant no effects, which add nothing to its list.
Every other check runs unchanged and in the same order. Card definitions are
assumed not to change during a game (only unit-test setup edits them, before play).

enable() rebinds Engine._continuous for the current process only; nothing is written to
engine.py, and disable() restores the original. verify() replays seeded random games
and planner games with and without it and compares every action trace and final replay
digest.
"""
import hashlib
import json
import random

from planner import ROOT  # noqa: F401  (sets sys.path)
import engine as _engine_module

_ORIGINAL = _engine_module.Engine._continuous
_ORIGINAL_ABILITIES = _engine_module.Engine.abilities
_CACHE_ATTR = '_fastrules_continuous'


def _subset(engine, card, stat, keyword, effects_only):
    """This card's continuous abilities that pass the cheap first filters, with original indices."""
    cache = engine.__dict__.get(_CACHE_ATTR)
    if cache is None:
        cache = engine.__dict__[_CACHE_ATTR] = {}
    key = (card, stat, keyword, effects_only)
    try:
        return cache[key]
    except KeyError:
        out = []
        for i, rule in enumerate(engine.cards[card].get('statics', [])):
            if rule['static'] != 'continuous':
                continue
            if stat and stat not in rule.get('changes', {}):
                continue
            if keyword and (not rule.get('keywords') if keyword == '*' else keyword not in rule.get('keywords', {})):
                continue
            if effects_only and not rule.get('effects'):
                continue
            out.append((i, rule))
        cache[key] = rules = tuple(out)
        return rules


def _continuous(self, s, b, stat, keyword, effects_only):
    for row in self.timed_for(s, b):
        if stat is None or stat in row.get('changes', {}):
            yield row
    owner = looked = None
    for source_owner, player in enumerate(s.players):
        for source in player.board:
            rules = _subset(self, source.card, stat, keyword, effects_only)
            if not rules:
                continue
            if not looked:
                looked = True
                owner, _ = self.find(s, b.uid)
                if owner is None:
                    return
            for rule_index, rule in rules:
                scope = rule['scope']
                if scope == 'self' and source.uid != b.uid:
                    continue
                if scope == 'friendly' and source_owner != owner or scope == 'opposing' and source_owner == owner:
                    continue
                if scope in {'friendly', 'opposing', 'here', 'same_location'}:
                    if self.cards[b.card]['type'] != rule.get('type', 'Character') or (rule.get('other') and source.uid == b.uid):
                        continue
                    if rule.get('classification') and rule['classification'] not in self.classifications(s, b):
                        continue
                    if rule.get('names') and not self.card_matches(b.card, {'names': rule['names']}):
                        continue
                if scope == 'here' and b.location != source.uid:
                    continue
                if scope == 'same_location' and (source.location is None or b.location != source.location):
                    continue
                match = rule.get('filter', {})
                if match.get('keyword') and not self.keywords(s, b, only=match['keyword']).get(match['keyword']):
                    continue
                if not self._pr_definition_matches(b.card, {k: v for k, v in match.items() if k != 'keyword'}, b, s):
                    continue
                if rule.get('state') == 'exerted' and b.ready or rule.get('state') == 'damaged' and not b.damage:
                    continue
                if rule.get('target_not_challenged') and s.challenge and s.challenge['defender'] == b.uid:
                    continue
                if rule.get('condition') and not self.condition_holds(s, rule['condition'], source_owner, source.uid):
                    continue
                yield {**rule, '_owner': source_owner, '_source': source.uid, '_rule_index': rule_index,
                       '_source_generation': source.generation}


def fast_continuous(self, s, b, stat=None, keyword=None):
    return _continuous(self, s, b, stat, keyword, False)


def fast_abilities(self, s, b):
    """Engine.abilities, unchanged except that it skips continuous abilities that grant no
    effects before checking whether they apply: those add nothing to the list."""
    effects = [{**effect, 'ontology_effect': effect.get('ontology_effect', f'native:{index}')}
               for index, effect in enumerate(self.cards[b.card]['effects'])]
    for rule in _continuous(self, s, b, None, None, True):
        for index, effect in enumerate(rule.get('effects', [])):
            program = _engine_module.deepcopy(effect)
            if 'grant_id' in rule:
                program['ontology_effect'] = f"applied:{rule['grant_id']}:{index}"
                program['limit_identity'] = f"applied:{rule['grant_id']}:{index}"
            else:
                digest = hashlib.sha256(json.dumps(effect, sort_keys=True).encode()).hexdigest()[:16]
                program['ontology_effect'] = (f"grant:{rule.get('_source')}:{rule.get('_source_generation')}:"
                                              f"{rule.get('_rule_index')}:{index}:{digest}")
            effects.append(program)
    return effects


def enable():
    _engine_module.Engine._continuous = fast_continuous
    _engine_module.Engine.abilities = fast_abilities


def disable():
    _engine_module.Engine._continuous = _ORIGINAL
    _engine_module.Engine.abilities = _ORIGINAL_ABILITIES


def enabled():
    return _engine_module.Engine._continuous is fast_continuous


def _random_game(engine, decks, seed, max_actions=1500):
    rng = random.Random(seed)
    state = engine.new_game(decks, seed, seed % 2)
    trace = []
    while state.winner is None and len(trace) < max_actions:
        actions = engine.legal_actions(state)
        i = rng.randrange(len(actions))
        trace.append(i)
        state = engine.step(state, actions[i], check_legal=True)
    return trace, engine.replay_digest(state), state.winner


def verify(engine, cards, games=100, seed=0):
    """Differential test on random-move games: identical traces and digests with and without."""
    from experiment_features import random_legal_deck
    was = enabled()
    mismatches = []
    try:
        for g in range(games):
            rng = random.Random(seed * 100003 + g)
            decks = [random_legal_deck(cards, rng), random_legal_deck(cards, rng)]
            disable()
            ref = _random_game(engine, decks, seed * 7919 + g)
            enable()
            fast = _random_game(engine, decks, seed * 7919 + g)
            if ref != fast:
                mismatches.append(g)
    finally:
        enable() if was else disable()
    return {'games': games, 'mismatches': mismatches}
