"""Evaluation-only yardsticks. None of these feed the planner's tuning inputs
except as opponents in measured games."""
from planner import ROOT  # noqa: F401
from experiment_models import RandomPilot


class QuestFirstPilot(RandomPilot):
    """Deliberately crude script: quest with the highest-lore character, else play
    the most expensive card, else ink the first offered card, else resolve the
    first engine prompt, else end the turn. Never challenges unless forced."""
    def choose(self, view):
        actions = view['legal_actions']
        obs = view['observation']
        board = {b['uid']: b for p in obs['players'] for b in p['board']}
        hand = obs['players'][view['seat']].get('hand') or []

        def lore(a):
            return (board.get(a.get('source')) or {}).get('current_stats', {}).get('lore', 0)

        def cost(a):
            i = a.get('index')
            cid = hand[i] if isinstance(i, int) and 0 <= i < len(hand) else None
            return self.cards[cid]['cost'] if cid in self.cards else 0

        by_kind = {}
        for i, a in enumerate(actions):
            by_kind.setdefault(a['kind'], []).append(i)
        if 'quest' in by_kind:
            return max(by_kind['quest'], key=lambda i: lore(actions[i]))
        if 'play' in by_kind:
            return max(by_kind['play'], key=lambda i: cost(actions[i]))
        if 'ink' in by_kind:
            return by_kind['ink'][0]
        if 'end' in by_kind:
            forced = [i for i, a in enumerate(actions)
                      if a['kind'].startswith(('vm_', 'resolve')) or a['kind'] in {'discard_choice', 'finish_singing'}]
            return forced[0] if forced else by_kind['end'][0]
        return 0
