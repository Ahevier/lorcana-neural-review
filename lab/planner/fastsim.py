"""Opt-in faster game-state copies for simulation-heavy pilots.

engine.Engine.step() deep-copies the whole State on every action, and that
copy is about three quarters of a step's cost. A pickle round trip produces
the same object graph (shared references included; CardRef defines
__reduce__) about 3-4x faster. enable() rebinds the `deepcopy` name inside
the engine module only, for the current process. Nothing is written to
engine.py, and disable() restores the original.

verify() replays seeded games with and without the fast copy and checks that
every action trace and final replay digest is identical.
"""
import pickle
import random

from planner import ROOT  # noqa: F401  (sets sys.path)
import engine as _engine_module

_ORIGINAL = _engine_module.deepcopy


def _fast_deepcopy(value, memo=None):
    if memo is not None:
        return _ORIGINAL(value, memo)
    try:
        return pickle.loads(pickle.dumps(value, pickle.HIGHEST_PROTOCOL))
    except Exception:
        return _ORIGINAL(value)


def enable():
    _engine_module.deepcopy = _fast_deepcopy


def disable():
    _engine_module.deepcopy = _ORIGINAL


def enabled():
    return _engine_module.deepcopy is _fast_deepcopy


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
    """Differential test: identical traces and digests with and without fastsim."""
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
