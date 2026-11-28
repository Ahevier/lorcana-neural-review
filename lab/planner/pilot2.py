"""Turn planner with three search fixes (no game knowledge added):

1. Win check first. Before the normal search, a wide lore-first search looks for a
   line that reaches 20 lore this turn in the re-dealt copy. If one exists, play it.
   (The plain planner missed about one available win in five because its beam was
   full of lines that challenged first and spent a quester.)
2. No duplicate lines. Different orders that reach the same position count once,
   so the beam's slots hold genuinely different plans.
3. Score finished moves. A position in the middle of resolving a card (choices
   still open) is scored as if its open choices were made greedily, so playing a
   song that pumps a character is not judged before the pump lands.

Everything else (re-dealing hidden cards, the board score, the plan-following
logic) is inherited from TurnPlannerPilot.
"""
import math

from planner import ROOT  # noqa: F401
from experiment_core import acting_seat
from planner.evaluation import WIN_VALUE, features
from planner.pilot import TurnPlannerPilot, signature


def _open(st):
    return bool(st.pending or st.bag or st.selection or st.singing or st.challenge)


class FixedPlannerPilot(TurnPlannerPilot):
    def __init__(self, engine, own_deck=None, seed=0, weights=None, width=8, depth=12, record=False,
                 lethal=True, dedupe=True, quiesce=True, lethal_width=32, lethal_depth=20, always_ink=False):
        super().__init__(engine, own_deck, seed, weights, width, depth, record)
        self.lethal, self.dedupe, self.quiesce = lethal, dedupe, quiesce
        # Experiment switch: when it can ink, holds 2+ cards and has under 7 ink, its turn starts by inking
        # (the search still picks which card). Used to test whether the score undervalues ink.
        self.always_ink = always_ink
        self.lethal_width, self.lethal_depth = lethal_width, lethal_depth
        self.stats.update({'lethal_found': 0, 'lethal_searches': 0})

    @property
    def policy_id(self):
        flags = ''.join(c for c, on in (('L', self.lethal), ('D', self.dedupe), ('Q', self.quiesce)) if on)
        return f'fixed-{flags}-' + super().policy_id

    # helpers ----------------------------------------------------------------------
    def _key(self, st, me):
        E = self.engine
        def side(p):
            return (p.lore, tuple(str(c) for c in p.hand), len(p.inkwell), p.ready_ink, p.inked, len(p.deck),
                    len(p.discard),
                    tuple((b.uid, str(b.card), b.ready, b.dry, b.damage, b.location, b.no_quest, b.no_challenge,
                           b.boosted, len(b.under), E.stat(b, 'lore', st), E.stat(b, 'strength', st),
                           E.stat(b, 'willpower', st)) for b in p.board))
        return (st.active, st.turn, st.phase, _open(st), len(st.floating), side(st.players[0]), side(st.players[1]))

    def _quiet_value(self, st, me, budget=8):
        """Static value after making my open choices greedily (opponent's: worst for me)."""
        E = self.engine
        steps = 0
        while (st.winner is None and st.active == me and _open(st) and acting_seat(st) == me and steps < budget):
            best = None
            for a in E.legal_actions(st):
                try:
                    child = E.step(st, a, check_legal=False)
                except Exception:
                    continue
                self.stats['nodes'] += 1
                if child.winner is None and child.active == me:
                    child = self._settle_opponent(child, me)
                v = self._value(child, me)
                if best is None or v > best[0]:
                    best = (v, child)
            if best is None:
                break
            st = best[1]
            steps += 1
        return self._value(st, me)

    def _score(self, st, me):
        if self.quiesce and st.winner is None and st.active == me and _open(st):
            return self._quiet_value(st, me)
        return self._value(st, me)

    # 1. win check -----------------------------------------------------------------
    def _win_line(self, root, me):
        E = self.engine
        p = root.players[me]
        reach = sum(E.stat(b, 'lore', root) for b in p.board
                    if E.cards[b.card]['type'] == 'Character' and not b.no_quest)
        if 20 - p.lore > reach + 6:
            return None
        self.stats['lethal_searches'] += 1

        def score(st):
            q = st.players[me]
            ready = sum(E.stat(b, 'lore', st) for b in q.board
                        if E.cards[b.card]['type'] == 'Character' and b.ready and not b.no_quest)
            return 10 * q.lore + ready + 0.01 * len(q.hand)

        frontier = [(root, [])]
        seen = set()
        for _ in range(self.lethal_depth):
            nxt = []
            for st, path in frontier:
                before = signature(st, me)
                for a in E.legal_actions(st):
                    if a['kind'] == 'end':
                        continue
                    try:
                        child = E.step(st, a, check_legal=False)
                    except Exception:
                        continue
                    self.stats['nodes'] += 1
                    if child.winner is None and child.active == me:
                        child = self._settle_opponent(child, me)
                    plan = path + [(a, before)]
                    if child.winner == me:
                        self.stats['lethal_found'] += 1
                        return plan
                    if child.winner is not None or child.active != me:
                        continue
                    k = self._key(child, me)
                    if k in seen:
                        continue
                    seen.add(k)
                    nxt.append((score(child), child, plan))
            if not nxt:
                break
            nxt.sort(key=lambda t: -t[0])
            frontier = [(c, pl) for _, c, pl in nxt[:self.lethal_width]]
        return None

    # main search ------------------------------------------------------------------
    def search(self, s, me):
        E = self.engine
        self.stats['searches'] += 1
        root = self._settle_opponent(self.determinize(s, me), me)
        if root.winner is None and root.active == me and self.lethal:
            line = self._win_line(root, me)
            if line:
                return line
        if self.record and root.winner is None and root.active == me:
            self.records.append({'kind': 'turn_start', 'turn': root.turn, 'features': features(E, root, me)})
        frontier = [(root, [])]
        best_value, best_plan, best_end = -math.inf, [], None
        seen = set()
        force_ink = False
        if self.always_ink and root.winner is None and root.active == me:
            p = root.players[me]
            force_ink = (not p.inked and len(p.hand) >= 2 and len(p.inkwell) < 7
                         and any(a['kind'] == 'ink' for a in E.legal_actions(root)))
        for depth in range(self.depth):
            nxt = []
            for st, path in frontier:
                before = signature(st, me)
                legal = E.legal_actions(st)
                if force_ink and depth == 0:
                    legal = [a for a in legal if a['kind'] == 'ink']
                for a in legal:
                    child = E.step(st, a, check_legal=False)
                    self.stats['nodes'] += 1
                    plan = path + [(a, before)]
                    if child.winner is None and child.active == me:
                        child = self._settle_opponent(child, me)
                    if child.winner is not None or child.active != me:
                        value = self._value(child, me)
                        if value > best_value:
                            best_value, best_plan, best_end = value, plan, child
                        continue
                    if self.dedupe:
                        k = self._key(child, me)
                        if k in seen:
                            continue
                        seen.add(k)
                    nxt.append((self._score(child, me), child, plan))
            nxt.sort(key=lambda t: -t[0])
            frontier = [(c, p) for _, c, p in nxt[:self.width]]
            if not frontier:
                break
        if not best_plan and frontier:
            best_plan = frontier[0][1]
        if self.record and best_end is not None and best_end.winner is None:
            self.records.append({'kind': 'turn_end', 'turn': best_end.turn, 'features': features(E, best_end, me)})
        return best_plan
