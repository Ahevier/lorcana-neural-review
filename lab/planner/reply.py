"""Turn planner that also looks at the opponent's reply ("2-ply").

Same as TurnPlannerPilot, except that the best few end-of-turn positions are
re-scored after simulating the opponent's whole next turn: the opponent's
hand in the re-dealt copy is sampled from their remaining cards, and their
turn is chosen by the same beam search from their side. The position that is
best for me after their reply wins. This catches lines that look good now but
leave a character exposed or hand the opponent a big turn.

Costs roughly reply_top x (one opponent search) extra per turn.
"""
import math

from planner import ROOT  # noqa: F401
from planner.evaluation import Weights, evaluate
from planner.pilot import TurnPlannerPilot, signature


class ReplyPlannerPilot(TurnPlannerPilot):
    def __init__(self, engine, own_deck=None, seed=0, weights=None, width=8, depth=10, record=False,
                 reply_top=3, reply_width=4, reply_depth=8, opponent_weights=None):
        super().__init__(engine, own_deck, seed, weights, width, depth, record)
        self.reply_top, self.reply_width, self.reply_depth = reply_top, reply_width, reply_depth
        self.opponent_weights = opponent_weights or self.weights

    @property
    def policy_id(self):
        return 'reply-' + super().policy_id + f':k{self.reply_top}'

    def _beam(self, root, actor, weights, width, depth, keep):
        """Beam search over `actor`'s own turn. Returns the top `keep` finished lines."""
        E = self.engine
        frontier = [(root, [])]
        done = []
        for _ in range(depth):
            nxt = []
            for st, path in frontier:
                before = signature(st, actor)
                for a in E.legal_actions(st):
                    child = E.step(st, a, check_legal=False)
                    self.stats['nodes'] += 1
                    plan = path + [(a, before)]
                    if child.winner is None and child.active == actor:
                        child = self._settle(child, actor, weights)
                    value = evaluate(E, child, actor, weights)
                    if child.winner is not None or child.active != actor:
                        done.append((value, plan, child))
                        continue
                    nxt.append((value, child, plan))
            nxt.sort(key=lambda t: -t[0])
            frontier = [(c, p) for _, c, p in nxt[:width]]
            if not frontier:
                break
        done.sort(key=lambda t: -t[0])
        if not done and frontier:
            st, plan = frontier[0]
            done = [(evaluate(E, st, actor, weights), plan, st)]
        return done[:keep]

    def _settle(self, st, actor, weights):
        """Choices the other player must make during `actor`'s turn: worst for `actor`."""
        from experiment_core import acting_seat
        E = self.engine
        while st.winner is None and st.active == actor and acting_seat(st) != actor:
            options = []
            for a in E.legal_actions(st):
                child = E.step(st, a, check_legal=False)
                self.stats['nodes'] += 1
                options.append((evaluate(E, child, actor, weights), child))
            st = min(options, key=lambda t: t[0])[1]
        return st

    def _after_reply(self, end_state, me):
        """Play the opponent's next turn in the re-dealt copy and score the result for me."""
        from experiment_core import acting_seat
        E = self.engine
        opp = 1 - me
        st = end_state
        # Resolve anything pending at the start of their turn with my greedy choices.
        guard = 0
        while st.winner is None and acting_seat(st) == me and guard < 20:
            options = [(evaluate(E, E.step(st, a, check_legal=False), me, self.weights), a)
                       for a in E.legal_actions(st)]
            st = E.step(st, max(options, key=lambda t: t[0])[1], check_legal=False)
            guard += 1
        if st.winner is not None or st.active != opp:
            return evaluate(E, st, me, self.weights)
        lines = self._beam(st, opp, self.opponent_weights, self.reply_width, self.reply_depth, keep=1)
        return evaluate(E, lines[0][2], me, self.weights) if lines else evaluate(E, st, me, self.weights)

    def search(self, s, me):
        self.stats['searches'] += 1
        root = self._settle(self.determinize(s, me), me, self.weights)
        lines = self._beam(root, me, self.weights, self.width, self.depth, keep=self.reply_top)
        if not lines:
            return []
        best_value, best_plan = -math.inf, lines[0][1]
        for value, plan, end_state in lines:
            if end_state.winner is not None:
                reply_value = value
            else:
                reply_value = self._after_reply(end_state, me)
            if reply_value > best_value:
                best_value, best_plan = reply_value, plan
        return best_plan
