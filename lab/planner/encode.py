"""Turn cards and positions into numbers for the learned board score and the deck model.

Cards are described by what they do, read from the compiled card programs (the
ontology): type, cost and stats, inkability, ink colors, keywords, classifications,
what each ability listens for, what it does (draw, lore, damage, banish...), and its
static rules. Two cards that do similar things get similar vectors, so a lesson
learned about one carries over to the other.

`position(E, s, me)` describes a position from player `me`'s side using only what
`me` can know: both boards, lore, ink, deck and discard sizes, its own hand, and the
opponent's hand SIZE, never its contents. That matters because the planner scores
re-dealt copies of the game, in which the opponent's hand is a guess.

The vocabulary (which keywords, events and operations get a slot) is built from the
pinned card catalog in a fixed order, so the same catalog always gives the same layout.
"""
from collections import Counter

import numpy as np

TYPES = ['Character', 'Action', 'Item', 'Location']
INKS = ['Amber', 'Amethyst', 'Emerald', 'Ruby', 'Sapphire', 'Steel']
KEYWORD_SCALE = {'Shift': 10, 'Boost': 5, 'Singer': 10, 'Challenger': 5, 'Sing Together': 10, 'Resist': 5}
SLOTS = 8                      # characters described one by one, per side
SLOT_KW = ['Evasive', 'Ward', 'Bodyguard', 'Rush', 'Support', 'Reckless']
SCALAR_NAMES = (
    'lore_me', 'lore_opp', 'lore_diff', 'quest_me', 'quest_opp', 'race_me', 'race_opp',
    'ink_me', 'ink_opp', 'ready_ink_me', 'ready_ink_opp', 'hand_me', 'hand_opp', 'deck_me', 'deck_opp',
    'discard_me', 'discard_opp', 'hand_cost_le_ink', 'hand_cost_ink_plus_1', 'hand_cost_beyond',
    'hand_inkable', 'hand_max_cost', 'hand_mean_cost', 'hand_characters', 'hand_actions', 'hand_items',
    'hand_locations', 'hand_songs', 'inked_this_turn', 'turn', 'turn_ended', 'went_first',
    'chars_me', 'ready_me', 'exerted_me', 'drying_me', 'chars_opp', 'ready_opp', 'exerted_opp', 'drying_opp',
    'strength_me', 'will_left_me', 'strength_opp', 'will_left_opp',
    'their_free_kills', 'their_free_kill_lore', 'their_trades', 'their_trade_lore',
    'my_free_kills', 'my_free_kill_lore', 'my_trades', 'my_trade_lore',
    'items_me', 'items_opp', 'locations_me', 'locations_opp', 'location_lore_me', 'location_lore_opp')


class Vocab:
    """Which card properties get a slot, in a fixed order, from the catalog itself."""
    def __init__(self, cards, n_class=24, n_events=24, n_ops=40, n_statics=10):
        kw, cls, ev, ops, st, trig = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
        for c in cards.values():
            kw.update(c['keywords'])
            cls.update(c['classifications'])
            st.update(s.get('static') for s in c.get('statics', []))
            for e in c['effects']:
                trig[e.get('trigger')] += 1
                ev.update((e.get('listen') or {}).get('events', []))
                ops.update(o.get('op') for o in e.get('operations', []))
        top = lambda counter, n: [k for k, _ in sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))[:n] if k]
        self.keywords = top(kw, 30)
        self.classes = top(cls, n_class)
        self.events = top(ev, n_events)
        self.ops = top(ops, n_ops)
        self.statics = top(st, n_statics)
        self.triggers = top(trig, 10)
        self._name_slots()

    FIELDS = ('keywords', 'classes', 'events', 'ops', 'statics', 'triggers')

    def _name_slots(self):
        self.card_names = (['cost', 'strength', 'willpower', 'lore', 'inkable', 'song'] + ['type:' + t for t in TYPES]
                           + ['ink:' + i for i in INKS] + ['kw:' + k for k in self.keywords]
                           + ['class:' + c for c in self.classes] + ['trigger:' + t for t in self.triggers]
                           + ['listens:' + e for e in self.events] + ['does:' + o for o in self.ops]
                           + ['static:' + s for s in self.statics])
        self.card_dim = len(self.card_names)

    def as_dict(self):
        return {k: list(getattr(self, k)) for k in self.FIELDS}     # copies: editing one can't move an encoder's slots

    @classmethod
    def from_dict(cls, d):
        """A vocabulary saved with a model's feature schema (planner/feature_schema.py), so the model
        keeps reading its inputs in the order it was trained on. Building one from the catalog ranks
        properties by how many cards use them, so a catalog change can reorder ties (it did, after
        v4 trained)."""
        v = cls.__new__(cls)
        for k in cls.FIELDS:
            setattr(v, k, list(d[k]))
        v._name_slots()
        return v


# A model's input order travels with it as a feature schema (planner/feature_schema.py: the ordered
# names, their count and this vocabulary, with an id), beside the weights, beside every folder of
# rows and in the Rust encoder and network files. A network reads its inputs by position, so every
# reader refuses a missing or mismatched schema; nothing rebuilds an order from today's catalog
# behind a model's back.
SLOT_NAMES = ['strength', 'will_left', 'willpower', 'lore', 'damage', 'ready', 'dry', 'at_location',
              'resist', 'challenger', 'singer'] + ['kw:' + k for k in SLOT_KW]


def feature_names(vocab):
    """Encoder.names for a vocabulary: the scalars, both sides' character slots, then the three card
    sums (own hand, own board, opponent's board) over the vocabulary's card properties."""
    return (list(SCALAR_NAMES)
            + [f'{side}_slot{i}_{n}' for side in ('me', 'opp') for i in range(SLOTS) for n in SLOT_NAMES]
            + [f'{part}:{n}' for part in ('hand_me', 'board_me', 'board_opp') for n in vocab.card_names])


def card_vector(c, v):
    x = [c['cost'] / 10, (c.get('strength') or 0) / 10, (c.get('willpower') or 0) / 10, (c.get('lore') or 0) / 5,
         float(bool(c['inkable'])), float(bool(c['song']))]
    x += [float(c['type'] == t) for t in TYPES]
    x += [float(i in c['colors']) for i in INKS]
    for k in v.keywords:
        val = c['keywords'].get(k)
        x.append(0.0 if val is None else (float(val) / KEYWORD_SCALE[k] if k in KEYWORD_SCALE and isinstance(val, (int, float)) else 1.0))
    x += [float(k in c['classifications']) for k in v.classes]
    trig = Counter(e.get('trigger') for e in c['effects'])
    x += [min(2, trig[t]) / 2 for t in v.triggers]
    ev = Counter(e2 for e in c['effects'] for e2 in (e.get('listen') or {}).get('events', []))
    x += [min(2, ev[e]) / 2 for e in v.events]
    ops = Counter(o.get('op') for e in c['effects'] for o in e.get('operations', []))
    x += [min(3, ops[o]) / 3 for o in v.ops]
    st = Counter(s.get('static') for s in c.get('statics', []))
    x += [min(2, st[s]) / 2 for s in v.statics]
    return np.asarray(x, dtype=np.float32)


class Encoder:
    """Precomputes every card's vector once; then encodes positions quickly."""
    def __init__(self, engine, vocab=None):
        self.E = engine
        self.vocab = vocab or Vocab(engine.cards)
        self.cards = {cid: card_vector(c, self.vocab) for cid, c in engine.cards.items()}
        self.zero_card = np.zeros(self.vocab.card_dim, dtype=np.float32)
        self.scalar_names = list(SCALAR_NAMES)
        self.slot_names = list(SLOT_NAMES)
        self.names = feature_names(self.vocab)
        self.dim = len(self.names)

    # -- pieces --------------------------------------------------------------------
    def _chars(self, s, seat):
        E = self.E
        out = []
        for b in s.players[seat].board:
            c = E.cards[str(b.card)]
            if c['type'] != 'Character':
                continue
            kw = E.keywords(s, b)
            st, wp, lo = E.stat(b, 'strength', s), E.stat(b, 'willpower', s), E.stat(b, 'lore', s)
            out.append({'b': b, 'str': st, 'wp': wp, 'left': max(0, wp - b.damage), 'lore': lo, 'kw': kw,
                        'ready': b.ready, 'dry': b.dry})
        return out

    @staticmethod
    def _threats(attackers, defenders):
        """Exerted defenders that some attacker can banish: (free kills, their lore, trades, their lore)."""
        free = free_lore = trade = trade_lore = 0
        for d in defenders:
            if d['ready']:
                continue
            best = None
            for a in attackers:
                if 'Evasive' in d['kw'] and not ({'Evasive', 'Alert'} & set(a['kw'])):
                    continue
                dmg = max(0, a['str'] + int(a['kw'].get('Challenger', 0) or 0) - int(d['kw'].get('Resist', 0) or 0))
                if dmg < d['left'] or d['left'] <= 0:
                    continue
                back = max(0, d['str'] - int(a['kw'].get('Resist', 0) or 0))
                survives = back < a['left']
                best = 'free' if survives else (best or 'trade')
                if best == 'free':
                    break
            if best == 'free':
                free += 1
                free_lore += d['lore']
            elif best == 'trade':
                trade += 1
                trade_lore += d['lore']
        return free, free_lore, trade, trade_lore

    def _slots(self, chars):
        rows = sorted(chars, key=lambda r: (-r['lore'], -(r['str'] + r['left']), r['b'].uid))[:SLOTS]
        out = []
        for r in rows:
            kw = r['kw']
            out += [r['str'] / 10, r['left'] / 10, r['wp'] / 10, r['lore'] / 5, r['b'].damage / 10, float(r['ready']),
                    float(r['dry']), float(r['b'].location is not None),
                    int(kw.get('Resist', 0) or 0) / 5, int(kw.get('Challenger', 0) or 0) / 5, int(kw.get('Singer', 0) or 0) / 10]
            out += [float(k in kw) for k in SLOT_KW]
        out += [0.0] * (SLOTS * len(self.slot_names) - len(out))
        return out

    def _sum(self, cids):
        acc = self.zero_card.copy()
        for cid in cids:
            acc += self.cards.get(str(cid), self.zero_card)
        return acc

    # -- the position ------------------------------------------------------------------
    def position(self, s, me):
        E = self.E
        opp = 1 - me
        pm, po = s.players[me], s.players[opp]
        cm, co = self._chars(s, me), self._chars(s, opp)
        qm = sum(r['lore'] for r in cm)
        qo = sum(r['lore'] for r in co)
        hand = [E.cards[str(c)] for c in pm.hand]
        ink = len(pm.inkwell)
        costs = [c['cost'] for c in hand]
        turn_ended = s.active != me
        # Whoever acts next can attack with everything that will be ready on their turn.
        if turn_ended:
            their_attackers = [r for r in co if r['ready'] and (r['dry'] or 'Rush' in r['kw'])]
            mine = [r for r in cm]
        else:
            their_attackers = co
            mine = [r for r in cm if r['ready'] and (r['dry'] or 'Rush' in r['kw'])]
        t_free, t_free_l, t_trade, t_trade_l = self._threats(their_attackers, cm)
        m_free, m_free_l, m_trade, m_trade_l = self._threats(mine, co)
        others = lambda p, t: [b for b in p.board if E.cards[str(b.card)]['type'] == t]
        locs_m, locs_o = others(pm, 'Location'), others(po, 'Location')
        scal = [
            pm.lore / 20, po.lore / 20, (pm.lore - po.lore) / 20, qm / 10, qo / 10,
            min(20.0, (20 - pm.lore) / max(qm, 0.5)) / 20, min(20.0, (20 - po.lore) / max(qo, 0.5)) / 20,
            ink / 10, len(po.inkwell) / 10, pm.ready_ink / 10, po.ready_ink / 10,
            len(pm.hand) / 10, len(po.hand) / 10, len(pm.deck) / 60, len(po.deck) / 60,
            len(pm.discard) / 30, len(po.discard) / 30,
            sum(c <= ink for c in costs) / 10, sum(c == ink + 1 for c in costs) / 10, sum(c > ink + 1 for c in costs) / 10,
            sum(bool(c['inkable']) for c in hand) / 10, (max(costs) if costs else 0) / 10,
            (sum(costs) / len(costs) if costs else 0) / 10,
            sum(c['type'] == 'Character' for c in hand) / 10, sum(c['type'] == 'Action' for c in hand) / 10,
            sum(c['type'] == 'Item' for c in hand) / 10, sum(c['type'] == 'Location' for c in hand) / 10,
            sum(bool(c['song']) for c in hand) / 10,
            float(pm.inked), s.turn / 40, float(turn_ended), float(s.starting_player == me),
            len(cm) / 10, sum(r['ready'] for r in cm) / 10, sum(not r['ready'] for r in cm) / 10, sum(not r['dry'] for r in cm) / 10,
            len(co) / 10, sum(r['ready'] for r in co) / 10, sum(not r['ready'] for r in co) / 10, sum(not r['dry'] for r in co) / 10,
            sum(r['str'] for r in cm) / 30, sum(r['left'] for r in cm) / 30, sum(r['str'] for r in co) / 30, sum(r['left'] for r in co) / 30,
            t_free / 5, t_free_l / 10, t_trade / 5, t_trade_l / 10, m_free / 5, m_free_l / 10, m_trade / 5, m_trade_l / 10,
            len(others(pm, 'Item')) / 5, len(others(po, 'Item')) / 5, len(locs_m) / 5, len(locs_o) / 5,
            sum(E.stat(b, 'lore', s) for b in locs_m) / 5, sum(E.stat(b, 'lore', s) for b in locs_o) / 5,
        ]
        x = np.empty(self.dim, dtype=np.float32)
        n = len(scal)
        x[:n] = scal
        slots = self._slots(cm) + self._slots(co)
        x[n:n + len(slots)] = slots
        n += len(slots)
        d = self.vocab.card_dim
        x[n:n + d] = self._sum(pm.hand)
        x[n + d:n + 2 * d] = self._sum(b.card for b in pm.board)
        x[n + 2 * d:n + 3 * d] = self._sum(b.card for b in po.board)
        return x

    def deck(self, deck):
        """Card counts (out of 4) for the deck model."""
        return Counter(str(c) for c in deck)
