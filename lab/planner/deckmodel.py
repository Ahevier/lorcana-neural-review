"""Deck model: which cards win, and which pairs of cards win (or lose) together.

From game results alone it learns a strength for any deck:

    strength(deck) = sum over cards of  share(card) x value(card)
                   + sum over card pairs of  share(a) x share(b) x synergy(a, b)

    P(deck A beats deck B) = sigmoid(strength(A) - strength(B)
                                     + going-first bonus + pilot(A) - pilot(B))

share = copies / 60. The pilot terms soak up who was playing (the tuned planner, the
original planner or the heuristic), so a deck is not credited for its pilot.

Values and synergies are built from what each card does (planner/encode.py card
vectors, read from the ontology) plus a small per-card correction:

    value(c)      = w . features(c) + own(c)
    synergy(a, b) = v(a) . v(b),  v(c) = V features(c) + e(c)   (k = 8 numbers per card)

That second line is a factorization machine. It can estimate a synergy for two cards
that never shared a deck, by way of what each card does, which is the only way to say
anything about 752,151 pairs from a few thousand games. Per-card corrections are
penalised harder than the shared weights, so the model leans on card features
unless the games clearly say otherwise.

Every number here is a hypothesis from self-play on random decks. A pair should be
called a combo only after an ablation (swap one half for a plain stand-in and replay).

  python3 -B -m planner.deckmodel --data planner/runs/valuenet-1 --out planner/runs/valuenet-1/deckmodel.json
"""
import argparse
import json
from pathlib import Path

import numpy as np

from planner.valuenet import Adam, auc, log_loss, sigmoid

PILOTS = ['tuned', 'default', 'heuristic']


def load_games(folder):
    rows = []
    with open(Path(folder) / 'games.jsonl') as f:
        for line in f:
            r = json.loads(line)
            if r['status'] == 'completed' and r['winner'] is not None:
                rows.append(r)
    return rows


class DeckModel:
    def __init__(self, card_ids, feats, k=8, seed=0):
        rng = np.random.default_rng(seed)
        self.ids = card_ids
        self.F = feats.astype(np.float64)                  # cards x features
        n, d = self.F.shape
        self.w = np.zeros(d)                               # value of each card feature
        self.own = np.zeros(n)                             # per-card value correction
        self.V = rng.normal(0, 0.05, (k, d))               # feature -> synergy factors
        self.e = rng.normal(0, 0.01, (n, k))               # per-card synergy correction
        self.first = np.zeros(1)
        self.pilot = np.zeros(len(PILOTS))

    def params(self):
        return [self.w, self.own, self.V, self.e, self.first, self.pilot]

    def card_values(self):
        return self.F @ self.w + self.own

    def factors(self):
        return self.F @ self.V.T + self.e

    def strength(self, Q):
        vc = self.factors()
        S = Q @ vc
        lin = Q @ self.card_values()
        pair = 0.5 * ((S * S).sum(axis=1) - (Q * Q) @ (vc * vc).sum(axis=1))
        return lin + pair, S, vc

    def logits(self, Q, A, B, sign, pa, pb):
        f, S, vc = self.strength(Q)
        return f[A] - f[B] + self.first[0] * sign + self.pilot[pa] - self.pilot[pb], f, S, vc

    def grads(self, Q, Q2, A, B, sign, pa, pb, y, reg, pairs=True):
        z, f, S, vc = self.logits(Q, A, B, sign, pa, pb)
        p = sigmoid(z)
        n = len(y)
        dz = (p - y) / n
        df = np.zeros(len(f))
        np.add.at(df, A, dz)
        np.add.at(df, B, -dz)
        dcard = Q.T @ df                                   # value of each card
        g_w = self.F.T @ dcard + reg['w'] * self.w
        g_own = dcard + reg['own'] * self.own
        if pairs:
            dvc = Q.T @ (df[:, None] * S) - ((Q2.T @ df)[:, None] * vc)
        else:
            dvc = np.zeros_like(vc)
        g_V = dvc.T @ self.F + reg['V'] * self.V
        g_e = dvc + reg['e'] * self.e
        g_first = np.array([np.sum(dz * sign)])
        g_pilot = np.zeros(len(PILOTS))
        np.add.at(g_pilot, pa, dz)
        np.add.at(g_pilot, pb, -dz)
        return [g_w, g_own, g_V, g_e, g_first, g_pilot], p


def build(games, encoder):
    """Unique decks as rows of card shares, and per-game indices into them."""
    ids = sorted(encoder.cards)
    col = {cid: i for i, cid in enumerate(ids)}
    feats = np.stack([encoder.cards[cid] for cid in ids])
    deck_index, decks = {}, []
    A, B, sign, pa, pb, y, pair = [], [], [], [], [], [], []
    for g in games:
        idx = []
        for d in g['decks']:
            key = tuple(sorted(d))
            if key not in deck_index:
                deck_index[key] = len(decks)
                decks.append(key)
            idx.append(deck_index[key])
        A.append(idx[0]); B.append(idx[1])
        sign.append(1.0 if g['start'] == 0 else -1.0)
        pa.append(PILOTS.index(g['pilots'][0])); pb.append(PILOTS.index(g['pilots'][1]))
        y.append(1.0 if g['winner'] == 0 else 0.0)
        pair.append(g['pair'])
    Q = np.zeros((len(decks), len(ids)))
    for r, key in enumerate(decks):
        for cid in key:
            Q[r, col[cid]] += 1 / 60
    arr = lambda v, t=np.int64: np.asarray(v, dtype=t)
    return ids, feats, Q, arr(A), arr(B), arr(sign, float), arr(pa), arr(pb), arr(y, float), arr(pair), decks


def train(model, data, idx, reg, steps, lr, pairs, val=None, trainable=None):
    """Adam on the training games; keeps the parameters that did best on validation games.
    trainable: one flag per parameter block (w, own, V, e, first, pilot); frozen blocks stay put."""
    Q, A, B, sign, pa, pb, y = data
    Q2 = Q * Q
    opt = Adam(model.params(), lr)
    best, best_state, bad = np.inf, None, 0
    for step in range(1, steps + 1):
        grads, _ = model.grads(Q, Q2, A[idx], B[idx], sign[idx], pa[idx], pb[idx], y[idx], reg, pairs)
        if trainable is not None:
            grads = [g if on else np.zeros_like(g) for g, on in zip(grads, trainable)]
        opt.step(model.params(), grads)
        if val is not None and step % 25 == 0:
            z = model.logits(Q, A[val], B[val], sign[val], pa[val], pb[val])[0]
            loss = log_loss(sigmoid(z), y[val])
            if loss < best - 1e-5:
                best, bad = loss, 0
                best_state = [p.copy() for p in model.params()]
            else:
                bad += 1
                if bad >= 6:
                    break
    if best_state is not None:
        for p, b in zip(model.params(), best_state):
            p[...] = b
    return model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--steps', type=int, default=3000)
    a = ap.parse_args()
    from planner.encode import Encoder
    from planner.match import engine_and_cards
    E, _ = engine_and_cards()
    enc = Encoder(E)
    games = load_games(a.data)
    ids, feats, Q, A, B, sign, pa, pb, y, pair, decks = build(games, enc)
    h = (pair * 2654435761) % 1000                      # same pairing split as the board score
    tr, va, te = np.where(h < 800)[0], np.where((h >= 800) & (h < 900))[0], np.where(h >= 900)[0]
    data = (Q, A, B, sign, pa, pb, y)
    print(f'{len(games):,} games, {len(decks):,} distinct decks, {len(ids):,} cards; train {len(tr):,}, validation {len(va):,}, test {len(te):,}')
    reg = {'w': 1e-3, 'own': 3e-2, 'V': 1e-3, 'e': 3e-2}
    results = {}

    def report(name, m):
        z = m.logits(Q, A[te], B[te], sign[te], pa[te], pb[te])[0]
        p = sigmoid(z)
        results[name] = {'test_auc': auc(p, y[te]), 'test_loss': log_loss(p, y[te])}
        print(f"{name:<40} test AUC {results[name]['test_auc']:.4f}  loss {results[name]['test_loss']:.4f}")

    base = DeckModel(ids, feats)
    base.V[...] = 0
    base.e[...] = 0
    train(base, data, tr, reg, 400, 0.05, pairs=False, val=va, trainable=[False, False, False, False, True, True])
    report('who went first + who piloted only', base)
    lin = DeckModel(ids, feats)
    lin.V[...] = 0
    lin.e[...] = 0
    train(lin, data, tr, reg, a.steps, 0.02, pairs=False, val=va)
    report('+ card values', lin)
    fm = DeckModel(ids, feats)
    train(fm, data, tr, reg, a.steps, 0.02, pairs=True, val=va)
    report('+ card values + pair synergies', fm)

    # Readouts. Appearance counts say how much evidence sits behind each card.
    # Readouts in win-rate points (near 50%, one logit point is about 25 win-rate points).
    # A card's effect is shown for 4 copies, against an average card; a pair's for 4 copies of each.
    games_with = (Q[A] > 0).sum(axis=0) + (Q[B] > 0).sum(axis=0)
    vals = fm.card_values()
    name = lambda i: E.cards[ids[i]]['label']
    seen = np.where(games_with >= 200)[0]
    centre = float(np.mean(vals[seen])) if len(seen) else 0.0
    points = lambda v: round(25 * (4 / 60) * (float(v) - centre), 2)
    order = seen[np.argsort(-vals[seen])]
    top_cards = [{'card': name(i), 'points_per_4_copies': points(vals[i]), 'games': int(games_with[i])} for i in order[:20]]
    bottom_cards = [{'card': name(i), 'points_per_4_copies': points(vals[i]), 'games': int(games_with[i])} for i in order[-20:][::-1]]
    vc = fm.factors()
    syn = vc[seen] @ vc[seen].T
    np.fill_diagonal(syn, 0)
    co = (Q[:, seen] > 0).astype(np.float64)
    together = co.T @ co                               # decks that held both cards
    iu = np.triu_indices(len(seen), 1)
    enough = together[iu] >= 20                        # only pairs the games actually tested together
    flat = np.where(enough, syn[iu], 0.0)
    pairs_out = {'note': 'pairs shared by at least 20 decks; points are for 4 copies of each, beyond their separate values'}
    for label, sel in (('together', np.argsort(-flat)[:25]), ('clash', np.argsort(flat)[:25])):
        pairs_out[label] = [{'a': name(seen[iu[0][k]]), 'b': name(seen[iu[1][k]]),
                             'points': round(25 * (4 / 60) ** 2 * float(flat[k]), 2),
                             'decks_with_both': int(together[iu[0][k], iu[1][k]])} for k in sel if enough[k]]
    feat_names = enc.vocab.card_names
    FF = fm.V.T @ fm.V                                 # which kinds of cards go together
    np.fill_diagonal(FF, 0)
    fi = np.triu_indices(len(feat_names), 1)
    ff = FF[fi]
    feature_pairs = {label: [{'a': feat_names[fi[0][k]], 'b': feat_names[fi[1][k]], 'synergy': round(float(ff[k]), 3)}
                             for k in sel] for label, sel in (('together', np.argsort(-ff)[:20]), ('clash', np.argsort(ff)[:20]))}
    feature_values = sorted(({'feature': n, 'value': round(float(v), 3)} for n, v in zip(feat_names, fm.w)),
                            key=lambda r: -r['value'])
    out = {'games': len(games), 'decks': len(decks), 'split': [len(tr), len(va), len(te)], 'results': results,
           'going_first_logit': round(float(fm.first[0]), 3),
           'pilot_logits': dict(zip(PILOTS, [round(float(x), 3) for x in fm.pilot])),
           'top_cards': top_cards, 'bottom_cards': bottom_cards, 'card_pairs': pairs_out,
           'feature_pairs': feature_pairs, 'feature_values_top': feature_values[:20],
           'feature_values_bottom': feature_values[-20:][::-1]}
    Path(a.out).write_text(json.dumps(out, indent=1))
    np.savez(Path(a.out).with_suffix('.npz'), ids=np.asarray(ids), w=fm.w, own=fm.own, V=fm.V, e=fm.e,
             first=fm.first, pilot=fm.pilot)
    print(f'saved {a.out}')


if __name__ == '__main__':
    main()
