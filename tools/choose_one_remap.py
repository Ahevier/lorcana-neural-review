"""Re-record the corpus games that pass a "choose one" the new rule (6.1.5.2) restricts, so the
lockstep harness can replay them under the corrected rules: follow the recorded moves (mapping a
mode that is still open to its new index); where the record took a mode that can't be chosen any
more (or the branch no longer stops), take the first open mode, play first legal moves up to the
next free move, and end the record there.

Run from a Python engine copy that has the 6.1.5.2 change (its directory is put on sys.path):
    cd <python copy> && python3 -B <engine-rs>/tools/choose_one_remap.py <corpus>/traces.jsonl games.json out.jsonl
games.json is a JSON list of game ids (for example the python_error games of a lockstep compare);
out.jsonl holds those games re-recorded, each marked remap "full" (every move kept) or "cut". A game
that can't be replayed even with every mode offered (a record made by an older engine) is left out,
and named on stderr."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, '.')


def work(lines):
    from planner.match import engine_and_cards
    from planner.lockstep import MAIN
    from experiment_core import acting_seat
    import copy
    E, _ = engine_and_cards()
    E_old = copy.copy(E)
    E_old.open_modes = lambda s, branches, *a: list(range(len(branches)))
    assert 'open_modes' not in vars(E)
    out = []
    for line in lines:
        t = json.loads(line)
        try:
            out.append(replay(E, E_old, t, MAIN, acting_seat))
        except Exception as e:
            print(f"left out {t['game']}: {e!r}", file=sys.stderr)
    return out


def replay(E, E_old, t, MAIN, acting_seat):
    """One game re-recorded: the recorded moves while they can be followed, then the cut."""
    s_old = E_old.new_game(t['decks'], t['seed'], t['start'], t['mulligans'])
    s_new = E.new_game(t['decks'], t['seed'], t['start'], t['mulligans'])
    moves, how = [], 'full'
    for seat, index in t['moves']:
        a = E_old.legal_actions(s_old)[index]
        legal = E.legal_actions(s_new)
        if a in legal:
            moves.append([acting_seat(s_new), legal.index(a)])
            s_old = E_old.step(s_old, a, check_legal=True)
            s_new = E.step(s_new, a, check_legal=True)
            continue
        how = 'cut'
        break
    if how == 'cut':
        while s_new.winner is None:
            legal = E.legal_actions(s_new)
            if all(x['kind'] in MAIN for x in legal):
                break
            moves.append([acting_seat(s_new), 0])
            s_new = E.step(s_new, legal[0], check_legal=True)
    return {**t, 'moves': moves, 'replay_sha256': E.replay_digest(s_new), 'remap': how}

if __name__ == '__main__':
    games = set(json.load(open(sys.argv[2])))
    lines = [l for l in open(sys.argv[1]).read().splitlines() if json.loads(l)['game'] in games]
    parts = [lines[i::4] for i in range(4)]
    with ProcessPoolExecutor(4) as pool:
        rows = [r for part in pool.map(work, parts) for r in part]
    rows.sort(key=lambda r: r['game'])
    with open(sys.argv[3], 'w') as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')
    from collections import Counter
    print(Counter(r['remap'] for r in rows))
