"""Generic board evaluation for the turn planner.

The score is a weighted sum of public-board features seen from one player's
side. Nothing is card-specific: card effects matter only through what they do
to lore, board stats (read live from the engine, so auras count), cards and
ink. The weights are plain numbers so they can be tuned by self-play or fitted
to game outcomes.
"""
from dataclasses import asdict, dataclass, fields

FEATURES = ('lore', 'quest', 'body', 'hand', 'ink_early', 'ink_late', 'exposed_lore', 'exposed_body', 'race')
WIN_VALUE = 1e4


@dataclass
class Weights:
    lore: float = 1.0          # lore lead
    quest: float = 1.4         # lead in lore that can be quested for next turn
    body: float = 0.12         # lead in strength + remaining willpower on the board
    hand: float = 0.5          # lead in cards in hand
    ink_early: float = 0.8     # lead in ink, counting up to 7 each
    ink_late: float = 0.1      # lead in ink beyond 7
    exposed_lore: float = -0.7  # lore on my exerted characters the opponent can banish
    exposed_body: float = -0.06  # stats on those exposed characters
    race: float = 0.0          # (opponent turns to 20 lore) - (my turns to 20 lore), clipped

    def vector(self):
        return [getattr(self, k) for k in FEATURES]

    @classmethod
    def from_vector(cls, values):
        return cls(**dict(zip(FEATURES, (float(v) for v in values))))

    @classmethod
    def from_dict(cls, d):
        names = {f.name for f in fields(cls)}
        return cls(**{k: float(v) for k, v in d.items() if k in names})

    def as_dict(self):
        return asdict(self)


def _side(engine, s, seat):
    quest = body = 0.0
    chars = []
    for b in s.players[seat].board:
        if engine.cards[b.card]['type'] != 'Character':
            continue
        lore = engine.stat(b, 'lore', s)
        strength = engine.stat(b, 'strength', s)
        left = max(0, engine.stat(b, 'willpower', s) - b.damage)
        if not b.no_quest:
            quest += lore
        body += strength + left
        chars.append((b, lore, strength, left))
    return quest, body, chars


def features(engine, s, me):
    """Feature vector (tuple in FEATURES order) for player `me`, or None if the game is over."""
    if s.winner is not None:
        return None
    pm, po = s.players[me], s.players[1 - me]
    qm, bm, cm = _side(engine, s, me)
    qo, bo, co = _side(engine, s, 1 - me)
    threat = max((strength for _, _, strength, _ in co), default=0)
    exposed_lore = exposed_body = 0.0
    for b, lore, strength, left in cm:
        if not b.ready and threat >= left:
            exposed_lore += lore
            exposed_body += strength + left
    ink_m, ink_o = len(pm.inkwell), len(po.inkwell)
    my_turns = (20 - pm.lore) / max(qm, 0.5)
    opp_turns = (20 - po.lore) / max(qo, 0.5)
    race = max(-10.0, min(10.0, opp_turns - my_turns))
    return (pm.lore - po.lore, qm - qo, bm - bo, len(pm.hand) - len(po.hand),
            min(ink_m, 7) - min(ink_o, 7), max(0, ink_m - 7) - max(0, ink_o - 7),
            exposed_lore, exposed_body, race)


@dataclass
class StagedWeights:
    """Early-game weights blend linearly into late-game weights between turns t0 and t1.

    Positions compared inside one search share a turn number, so only the
    within-stage ratios matter; the two sets need not share a scale.
    """
    early: Weights
    late: Weights
    t0: float = 4.0
    t1: float = 12.0

    def vector_for(self, turn):
        a = min(1.0, max(0.0, (turn - self.t0) / max(1e-9, self.t1 - self.t0)))
        return [(1 - a) * e + a * l for e, l in zip(self.early.vector(), self.late.vector())]

    def vector(self):
        return self.vector_for(0)

    @classmethod
    def from_dict(cls, d):
        return cls(Weights.from_dict(d['early']), Weights.from_dict(d['late']),
                   float(d.get('t0', 4)), float(d.get('t1', 12)))

    def as_dict(self):
        return {'early': self.early.as_dict(), 'late': self.late.as_dict(), 't0': self.t0, 't1': self.t1}


def weights_from_spec(d):
    d = d or {}
    return StagedWeights.from_dict(d) if 'early' in d else Weights.from_dict(d)


def evaluate(engine, s, me, weights):
    if s.winner is not None:
        return WIN_VALUE if s.winner == me else -WIN_VALUE
    f = features(engine, s, me)
    w = weights.vector_for(s.turn) if isinstance(weights, StagedWeights) else weights.vector()
    return sum(a * b for a, b in zip(w, f))
