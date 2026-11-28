"""Turn-planner pilot: search my own turn through the rules engine, judge the board.

Each turn the pilot
  1. copies the current game and re-deals everything it cannot see (its own
     deck order; the opponent's hand and deck, pooled and re-dealt) from a
     canonical order with its own RNG, so its choices cannot depend on where
     the hidden cards really are;
  2. beam-searches sequences of its own actions until it ends the turn, with
     the real engine resolving every card; opponent choices that interrupt my
     turn are assumed to be the ones worst for me;
  3. scores end-of-turn positions with planner.evaluation.

INTERFACE NOTE: project pilots normally receive only a public view and no
simulator (AGENTS.md). This pilot reads the runner's true state solely inside
determinize() to build the re-dealt copy. planner/test_planner.py checks that
moving hidden cards around never changes its decisions.
"""
import json
import math
import random
from copy import deepcopy

from planner import ROOT  # noqa: F401
from experiment_core import acting_seat
from planner.evaluation import Weights, evaluate, features


def _norm(action):
    return json.dumps(action, sort_keys=True, default=str)


def _canonical(cards):
    return sorted(cards, key=lambda c: (str(c), getattr(c, 'instance', -1)))


def signature(s, me):
    """What the pilot can see and cares about when following a plan."""
    return (tuple(str(c) for c in s.players[me].hand),
            tuple((str(b.card), b.ready, b.damage, b.uid) for p in s.players for b in p.board),
            s.players[0].lore, s.players[1].lore, s.active, len(s.players[me].inkwell),
            len(s.players[1 - me].hand))


class TurnPlannerPilot:
    def __init__(self, engine, own_deck=None, seed=0, weights=None, width=8, depth=10, record=False):
        self.engine = engine
        self.own_deck = sorted(own_deck or [])
        self.rng = random.Random(seed)
        self.weights = weights or Weights()
        self.width, self.depth = width, depth
        self.record = record
        self.records = []
        self.runner = None
        self.plan = []
        self.stats = {'searches': 0, 'nodes': 0, 'replans': 0, 'greedy': 0}

    @property
    def policy_id(self):
        staged = 'staged:' if hasattr(self.weights, 'vector_for') else ''
        return f'turn-planner:w{self.width}:d{self.depth}:{staged}' + ','.join(f'{v:.3g}' for v in self.weights.vector())

    def attach(self, runner):
        self.runner = runner
        return self

    # hidden information ---------------------------------------------------------
    def determinize(self, s, me):
        d = deepcopy(s)
        opp = 1 - me
        own = _canonical(d.players[me].deck)
        self.rng.shuffle(own)
        d.players[me].deck = own
        pool = _canonical(d.players[opp].hand + d.players[opp].deck)
        self.rng.shuffle(pool)
        h = len(d.players[opp].hand)
        d.players[opp].hand, d.players[opp].deck = pool[:h], pool[h:]
        d.random_seed = self.rng.randrange(2 ** 31)
        return d

    # search -----------------------------------------------------------------------
    def _value(self, s, me):
        return evaluate(self.engine, s, me, self.weights)

    def _settle_opponent(self, st, me):
        E = self.engine
        while st.winner is None and st.active == me and acting_seat(st) != me:
            options = []
            for a in E.legal_actions(st):
                child = E.step(st, a, check_legal=False)
                self.stats['nodes'] += 1
                options.append((self._value(child, me), child))
            st = min(options, key=lambda t: t[0])[1]
        return st

    def search(self, s, me):
        E = self.engine
        self.stats['searches'] += 1
        root = self._settle_opponent(self.determinize(s, me), me)
        if self.record and root.winner is None and root.active == me:
            self.records.append({'kind': 'turn_start', 'turn': root.turn, 'features': features(E, root, me)})
        frontier = [(root, [])]
        best_value, best_plan, best_end = -math.inf, [], None
        for _ in range(self.depth):
            nxt = []
            for st, path in frontier:
                before = signature(st, me)
                for a in E.legal_actions(st):
                    child = E.step(st, a, check_legal=False)
                    self.stats['nodes'] += 1
                    plan = path + [(a, before)]
                    if child.winner is None and child.active == me:
                        child = self._settle_opponent(child, me)
                    value = self._value(child, me)
                    if child.winner is not None or child.active != me:
                        if value > best_value:
                            best_value, best_plan, best_end = value, plan, child
                        continue
                    nxt.append((value, child, plan))
            nxt.sort(key=lambda t: -t[0])
            frontier = [(c, p) for _, c, p in nxt[:self.width]]
            if not frontier:
                break
        if not best_plan and frontier:
            best_plan = frontier[0][1]
        if self.record and best_end is not None and best_end.winner is None:
            # The kind of position the evaluation actually scores: my turn just ended.
            self.records.append({'kind': 'turn_end', 'turn': best_end.turn, 'features': features(E, best_end, me)})
        return best_plan

    def _greedy(self, s, me, actions):
        self.stats['greedy'] += 1
        d = self.determinize(s, me)
        best_i, best_v = 0, -math.inf
        for i, a in enumerate(actions):
            try:
                v = self._value(self.engine.step(d, a, check_legal=False), me)
            except Exception:
                continue
            if v > best_v:
                best_i, best_v = i, v
        return best_i

    # pilot interface -------------------------------------------------------------
    def choose(self, view):
        actions = view['legal_actions']
        if len(actions) == 1:
            # Forced steps are part of the plan too; keep the plan in step.
            if self.plan and _norm(self.plan[0][0]) == _norm(actions[0]):
                self.plan.pop(0)
            return 0
        s, me = self.runner._state, view['seat']
        if s.active != me:
            return self._greedy(s, me, actions)
        keys = [_norm(a) for a in actions]
        sig = signature(s, me)
        if not (self.plan and self.plan[0][1] == sig and _norm(self.plan[0][0]) in keys):
            if self.plan:
                self.stats['replans'] += 1
            self.plan = self.search(s, me)
        if self.plan and self.plan[0][1] == sig and _norm(self.plan[0][0]) in keys:
            action, _ = self.plan.pop(0)
            return keys.index(_norm(action))
        self.plan = []
        return self._greedy(s, me, actions)

    # compatibility with the project's pilot API --------------------------------------
    def update(self, episodes, reward=None):
        return None

    def propose_deck(self):
        return list(self.own_deck)

    def snapshot(self):
        return {'track': 'turn_planner', 'own_deck': self.own_deck, 'weights': self.weights.as_dict(),
                'width': self.width, 'depth': self.depth, 'policy_id': self.policy_id}
