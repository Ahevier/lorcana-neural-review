"""Replay corpus traces with the old mode offering (every mode) and list the "choose one"
decisions where rule 6.1.5.2 (`open_modes`; docs/RULES-DECISIONS.md section 8) offers fewer modes.

Run from a Python engine copy that has the 6.1.5.2 change (its directory is put on sys.path):
    cd <python copy> && python3 -B <engine-rs>/tools/choose_one_scan.py <corpus>/traces.jsonl > scan.jsonl
One JSON row per restricted decision: game, turn, source card, the open modes, the mode taken. A
record that can't be replayed even with every mode offered (it was made by an older engine) stops
there, with one row {"game", "error"}."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, '.')

CARDS = {'Little John - Sir Reginald', 'Baloo - Carefree Bear', 'Buzz Lightyear - Providing Cover',
         'Woody - Helping a Friend', 'Camilo Madrigal - Prankster', 'Mrs. Incredible - Super Stretchy',
         'Education or Elimination', 'Firefly Swarm', 'Hidden Trap', 'Kit Cloudkicker - Sure Shot',
         'Make the Potion', 'Rivera Family Photo', 'Tod - Playful Kit', 'Tramp - Quick on His Feet',
         'Trust In Me', 'Do You Want to Build A Snowman?', 'This Is Business'}


def work(lines):
    from planner.match import engine_and_cards
    import resolution
    E, _ = engine_and_cards()
    real = resolution.ResolutionMixin.open_modes
    resolution.ResolutionMixin.open_modes = lambda self, s, branches, *a: list(range(len(branches)))
    ids = {cid for cid, c in E.cards.items() if c['label'] in CARDS}
    out = []
    for line in lines:
        t = json.loads(line)
        if not any(c in ids for d in t['decks'] for c in d):
            continue
        s = E.new_game(t['decks'], t['seed'], t['start'], t['mulligans'])
        try:
            for seat, index in t['moves']:
                legal = E.legal_actions(s)
                q = s.selection
                if q and q.get('kind') in ('branch', 'choice_mode'):
                    branches = q['branches'] if q['kind'] == 'branch' else q['operation']['branches']
                    opened = real(E, s, branches, q['owner'], q['source'], q['context'])
                    if len(opened) < len(branches):
                        _, b = E.find(s, q['source'])
                        card = E.cards[b.card]['label'] if b else str(q.get('context', {}).get('event', {}).get('source_card'))
                        out.append({'game': t['game'], 'turn': s.turn, 'source': card, 'open': opened,
                                    'chosen': legal[index].get('index')})
                s = E.step(s, legal[index], check_legal=True)
        except Exception as e:
            out.append({'game': t['game'], 'error': repr(e)})
    return out


if __name__ == '__main__':
    lines = open(sys.argv[1]).read().splitlines()
    parts = [lines[i::4] for i in range(4)]
    with ProcessPoolExecutor(4) as pool:
        rows = [r for part in pool.map(work, parts) for r in part]
    rows.sort(key=lambda r: r['game'])
    for r in rows:
        print(json.dumps(r))
