"""Play one game between any two pilots described by plain dict specs.

Spec examples:
  {'kind': 'planner', 'weights': {...}, 'width': 8, 'depth': 10, 'record': True}
  {'kind': 'heuristic'}   {'kind': 'quest_first'}   {'kind': 'random'}
  {'kind': 'legacy_net', 'snapshot': '<path to a NeuralPilot checkpoint.json>'}
"""
import gzip
import json
import random
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from planner import ROOT
from engine import Engine
from rules_catalog import load_catalog
from experiment_core import GameRunner
from experiment_models import HeuristicPilot, NeuralPilot, RandomPilot, public_cards
from planner.baselines import QuestFirstPilot
from planner.evaluation import Weights, weights_from_spec
from planner.pilot import TurnPlannerPilot


@lru_cache(maxsize=1)
def engine_and_cards():
    engine = Engine(load_catalog(ROOT / 'output/core/executable-graph.jsonld'))
    return engine, public_cards(engine.catalog)


@lru_cache(maxsize=8)
def _snapshot(path):
    raw = Path(path).read_bytes()
    return json.loads(gzip.decompress(raw) if str(path).endswith('.gz') else raw)


def make_pilot(spec, engine, cards, deck, seed):
    kind = spec['kind']
    if kind == 'planner':
        return TurnPlannerPilot(engine, deck, seed, weights_from_spec(spec.get('weights')),
                                spec.get('width', 8), spec.get('depth', 10), spec.get('record', False))
    if kind == 'planner2':
        from planner.pilot2 import FixedPlannerPilot
        opts = {k: spec[k] for k in ('lethal', 'dedupe', 'quiesce', 'lethal_width', 'lethal_depth', 'always_ink') if k in spec}
        return FixedPlannerPilot(engine, deck, seed, weights_from_spec(spec.get('weights')),
                                 spec.get('width', 8), spec.get('depth', 12), spec.get('record', False), **opts)
    if kind == 'planner_value':
        from planner.pilot3 import ValuePlannerPilot
        opts = {k: spec[k] for k in ('lethal', 'dedupe', 'quiesce', 'lethal_width', 'lethal_depth', 'always_ink') if k in spec}
        return ValuePlannerPilot(engine, deck, seed, spec['model'], spec.get('width', 8), spec.get('depth', 12),
                                 spec.get('record', False), **opts)
    if kind == 'reply_planner':
        from planner.reply import ReplyPlannerPilot
        return ReplyPlannerPilot(engine, deck, seed, weights_from_spec(spec.get('weights')),
                                 spec.get('width', 8), spec.get('depth', 10), spec.get('record', False),
                                 spec.get('reply_top', 3), spec.get('reply_width', 4), spec.get('reply_depth', 8))
    if kind == 'heuristic':
        return HeuristicPilot(cards, deck, seed)
    if kind == 'quest_first':
        return QuestFirstPilot(cards, deck, seed)
    if kind == 'random':
        return RandomPilot(cards, deck, seed)
    if kind == 'legacy_net':
        p = NeuralPilot.from_snapshot(cards, deepcopy(_snapshot(spec['snapshot'])))
        p.rng = random.Random(seed)
        return p
    raise ValueError('Unknown pilot kind: ' + kind)


def play(specs, decks, seed, starting_player, max_wall_seconds=1800):
    """Seat 0 uses specs[0] and decks[0]. Returns a compact result dict."""
    engine, cards = engine_and_cards()
    pilots = [make_pilot(specs[i], engine, cards, decks[i], seed * 10 + i) for i in (0, 1)]
    runner = GameRunner(engine, [list(decks[0]), list(decks[1])], pilots, seed, starting_player=starting_player,
                        max_actions=3000, max_turns=240, max_wall_seconds=max_wall_seconds,
                        max_cpu_seconds=max_wall_seconds, decision_wall_seconds=600)
    for p in pilots:
        if isinstance(p, TurnPlannerPilot):   # includes ReplyPlannerPilot
            p.attach(runner)
    r = runner.run()
    out = {'status': r['status'], 'winner': r['winner'], 'turns': r['turns'], 'actions': r['actions'],
           'error': r['error'], 'replay_sha256': r['replay_sha256'], 'budget': r['budget']['stop_reason'],
           'planner_stats': [getattr(p, 'stats', None) for p in pilots]}
    records = []
    for seat, p in enumerate(pilots):
        for rec in getattr(p, 'records', []):
            if r['status'] == 'completed':
                records.append({**rec, 'won': int(r['winner'] == seat)})
    out['records'] = records
    return out
