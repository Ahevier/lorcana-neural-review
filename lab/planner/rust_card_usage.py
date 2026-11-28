"""How often each Core card comes up in Rust self-play: the per-card table behind
planner/rust_issue_frequency.py.

Reads the per-game card-usage lines that the Rust self-play driver writes with
`selfplay --card-usage FILE` (format lorcana-card-usage/1, crates/planner/src/usage.rs): per game
and seat, the engine's card indexes in the deck, played from hand, played from another zone
(discard, deck, under an item) and ever in play on that seat's board. `card-ids.json` beside each
run maps the indexes to the cards' exact full names (data/cards.json `full_name`).

  python3 -B -m planner.rust_card_usage table --run planner/runs/rust-card-usage-20261118

writes into the run folder:

  card-usage.csv   one row per Core card (all of them, unseen cards with 0), most touched first
  card-usage.json  the same rows, with the run's totals and the definitions
  summary.md       totals, the top cards, how concentrated usage is, and the limits

Per card, counted in games (a game counts once however often the card came up, by either seat):
  games_in_deck       either seat's decklist holds it
  games_played        a seat played it from hand (cast, shifted, sung, or played for free by an effect)
  games_played_elsewhere  a seat played it from its discard, its deck or from under an item
  games_in_play       it was in play on a seat's board at some point (actions and songs never are)
  games_touched       played (from hand or elsewhere) or in play
  touched_share       games_touched / games;  touched_per_1000 = 1000 * touched_share

load(paths) yields one dict per game; planner/rust_issue_frequency.py uses it.
"""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from planner import ROOT

FORMAT = 'lorcana-card-usage/1'
CARD_IDS_FORMAT = 'lorcana-card-ids/1'
LISTS = ('deck', 'played', 'played_elsewhere', 'in_play')
DEFAULT_RUN = ROOT / 'planner/runs/rust-card-usage-20261118'
# Where the engine's data files are looked for when not given: the run folder's own copy, the
# checkout the run was built from, the main engine checkout.
DATA_DIRS = [ROOT / 'worktrees/planner-freq/data', ROOT / 'engine-rs/data']


def data_file(name, run=None):
    for d in ([_path(run)] if run else []) + DATA_DIRS:
        if (d / name).exists():
            return d / name
    raise SystemExit(f'no {name} found (looked in {[str(d) for d in DATA_DIRS]}); pass it explicitly')


def _path(p):
    p = Path(p)
    return p if p.is_absolute() or p.exists() else ROOT / p


def usage_files(paths):
    """The usage files named, or every *.jsonl in the folders named (a run folder's usage/ too)."""
    for p in map(_path, paths):
        if p.is_dir():
            sub = p / 'usage'
            yield from sorted((sub if sub.is_dir() else p).glob('*.jsonl'))
        else:
            yield p


def load(paths, log=print):
    """One dict per game line: game, pair, start, seed, status, winner, engine, and `seats`, two
    dicts of frozensets (deck, played, played_elsewhere, in_play), plus `touched` (the game's
    played-or-in-play cards over both seats) and `decks` (both decklists' cards). A cut-off last
    line is skipped with a note; a game id seen twice is an error."""
    seen = set()
    for f in usage_files(paths):
        with open(f, encoding='utf-8') as fh:
            for k, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    g = json.loads(line)
                except json.JSONDecodeError:
                    if not line.endswith('\n'):
                        log(f'{f}: skipping the cut-off last line {k}')
                        continue
                    raise
                if g.get('format') != FORMAT:
                    raise ValueError(f"{f}:{k}: format {g.get('format')!r}, expected {FORMAT!r}")
                if g['game'] in seen:
                    raise ValueError(f"{f}:{k}: game {g['game']} appears twice")
                seen.add(g['game'])
                seats = [{name: frozenset(s[name]) for name in LISTS} for s in g['seats']]
                g['seats'] = seats
                g['touched'] = frozenset().union(*(s['played'] | s['played_elsewhere'] | s['in_play'] for s in seats))
                g['decks'] = seats[0]['deck'] | seats[1]['deck']
                g['_source'] = f'{f}:{k}'
                yield g


def ids_by_name(ids):
    """full name -> every engine index with that name. A name can have two indexes (the engine's
    card database holds two entries for "Let It Go" and for "Can't Hold It Back Anymore");
    `CardDb::get`, which the self-play tasks go through, gives the last one."""
    out = {}
    for i in sorted(ids):
        out.setdefault(ids[i]['name'], []).append(i)
    return out


def card_ids(path):
    """index -> card dict (id, name, type, song, ...) from a card-ids.json."""
    d = json.loads(Path(path).read_text())
    if d.get('format') != CARD_IDS_FORMAT:
        raise ValueError(f'{path}: format {d.get("format")!r}, expected {CARD_IDS_FORMAT!r}')
    return {c['id']: c for c in d['cards']}, d


def run_card_ids(run):
    """The card index map of a run folder: every chunk's card-ids.json must be the same."""
    run = _path(run)
    files = sorted(run.glob('selfplay/*/card-ids.json')) or sorted(run.glob('card-ids.json'))
    if not files:
        raise SystemExit(f'{run}: no card-ids.json')
    digests = {hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    if len(digests) > 1:
        raise SystemExit(f'{run}: the chunks were made by builds with different card indexes ({len(digests)} card-ids.json versions)')
    ids, meta = card_ids(files[0])
    return ids, meta, files[0]


def core_names(path=None, run=None):
    path = _path(path) if path else data_file('core_pool.txt', run)
    names = [l.strip() for l in path.read_text(encoding='utf-8').splitlines() if l.strip()]
    if len(set(names)) != len(names):
        raise SystemExit(f'{path}: a name appears twice')
    return names, path


def card_facts(path=None, run=None):
    """full name -> cards.json entry (cost, colors, type), for the table's descriptive columns."""
    path = _path(path) if path else data_file('cards.json', run)
    return {c['full_name']: c for c in json.loads(path.read_text(encoding='utf-8'))['cards']}, path


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _run_facts(run):
    """Self-play totals from the run's chunk summaries, chunks.jsonl and run.log."""
    sums = [json.loads(f.read_text()) for f in sorted(run.glob('selfplay/chunk-*/summary.json'))]
    runs = [json.loads(f.read_text()) for f in sorted(run.glob('selfplay/chunk-*/run.json'))]
    chunks = [json.loads(l) for l in (run / 'chunks.jsonl').read_text().splitlines() if l.strip()] if (run / 'chunks.jsonl').exists() else []
    log = (run / 'run.log').read_text() if (run / 'run.log').exists() else ''
    m = re.search(r'^end .*wall ([0-9.]+) s', log, re.M)
    st = re.search(r'^start (.*?)  ', log, re.M)
    en = re.search(r'^end (.*?)  ', log, re.M)
    keys = ('games', 'completed', 'draws', 'errors', 'unfinished', 'replaced_workers')
    tot = {k: sum(s[k] for s in sums) for k in keys}
    wins = [sum(s['wins_by_seat'][i] for s in sums) for i in (0, 1)]
    starter = sum(s['wins_by_starting_player']['starter'] for s in sums)
    selfplay_wall = sum(s['wall_seconds'] for s in sums)
    notes = Counter()
    beyond = Counter()
    failed = []
    for s in sums:
        cu = s.get('card_usage') or {}
        notes.update(cu.get('notes_total', {}))
        beyond.update(cu.get('games_beyond_moves', {}))
        failed += cu.get('check_failed', [])
    engines = sorted({json.dumps(r['engine'], sort_keys=True) for r in runs})
    pilots = sorted({json.dumps(r['pilot'], sort_keys=True) for r in runs})
    scorers = sorted({json.dumps(r['scorer'], sort_keys=True) for r in runs})
    return {
        'chunks': len(sums), 'totals': tot, 'wins_by_seat': wins, 'starter_wins': starter,
        'selfplay_wall_seconds': selfplay_wall,
        'games_per_hour_selfplay': tot['games'] * 3600 / selfplay_wall if selfplay_wall else None,
        'tasks_seconds': sum(c['tasks_seconds'] for c in chunks),
        'run_wall_seconds': float(m.group(1)) if m else None,
        'started': st.group(1) if st else None, 'ended': en.group(1) if en else None,
        'workers': sorted({s['workers'] for s in sums}),
        'error_list': [e for s in sums for e in s['error_list']],
        'verify_failed': [e for s in sums for e in s['verify']['failed']],
        'usage_check_failed': failed,
        'usage_checked': sum((s.get('card_usage') or {}).get('checked', 0) for s in sums),
        'notes_total': dict(notes), 'games_beyond_moves': dict(beyond),
        'engines': [json.loads(e) for e in engines], 'pilots': [json.loads(p) for p in pilots],
        'scorers': [json.loads(s) for s in scorers],
        'pairs': [min(c['offset'] for c in chunks), max(c['offset'] + c['pairs'] for c in chunks) - 1] if chunks else None,
        'task_files': [{'chunk': c['chunk'], 'offset': c['offset'], 'pairs': c['pairs'], 'sha256': c['tasks_sha256'],
                        'bytes': c['tasks_bytes']} for c in chunks],
    }


def table(run, core=None, cards=None, log=print):
    run = _path(run)
    ids, ids_meta, ids_file = run_card_ids(run)
    names, core_file = core_names(core, run)
    facts, cards_file = card_facts(cards, run)
    by_name = ids_by_name(ids)
    missing = [n for n in names if n not in by_name]
    if missing:
        raise SystemExit(f'{len(missing)} Core names are not in the run\'s card index map, e.g. {missing[:5]}')
    # Counted by name: a game counts once for a card whichever of its indexes it saw.
    name_of = {i: n for n in names for i in by_name[n]}

    counts = {k: Counter() for k in ('deck', 'played', 'played_elsewhere', 'in_play', 'touched')}
    seen_ids = Counter()
    games, statuses, outside = 0, Counter(), Counter()
    per_game_touched = []
    for g in load([run]):
        games += 1
        statuses[g['status']] += 1
        lists = {'deck': g['decks'], 'touched': g['touched'],
                 'played': frozenset().union(*(s['played'] for s in g['seats'])),
                 'played_elsewhere': frozenset().union(*(s['played_elsewhere'] for s in g['seats'])),
                 'in_play': frozenset().union(*(s['in_play'] for s in g['seats']))}
        for k, cards in lists.items():
            counts[k].update({name_of[c] for c in cards if c in name_of})
        seen_ids.update(g['decks'])
        per_game_touched.append(len({name_of[c] for c in g['touched'] if c in name_of}))
        for c in g['decks'] | g['touched']:
            if c not in name_of:
                outside[c] += 1
    if not games:
        raise SystemExit(f'{run}: no usage lines')

    rows = []
    for name in names:
        all_ids = by_name[name]
        # The index the games use (the one seen in decks most; CardDb::get's, the last, if none).
        cid = max(all_ids, key=lambda i: (seen_ids[i], i))
        f = facts.get(name, {})
        t = counts['touched'][name]
        d = counts['deck'][name]
        rows.append({
            'id': cid, 'other_ids': ' '.join(str(i) for i in all_ids if i != cid), 'name': name, 'type': ids[cid]['type'],
            'song': ids[cid]['song'],
            'cost': f.get('cost'), 'inks': '/'.join(f.get('colors', [])), 'set': f.get('set'),
            'games_in_deck': d, 'games_played': counts['played'][name], 'games_played_elsewhere': counts['played_elsewhere'][name],
            'games_in_play': counts['in_play'][name], 'games_touched': t,
            'touched_share': t / games, 'touched_per_1000': 1000 * t / games, 'deck_per_1000': 1000 * d / games,
            'touched_when_in_deck': t / d if d else None,
            'above_1_per_1000': 1000 * t / games > 1,
        })
    rows.sort(key=lambda r: (-r['games_touched'], -r['games_in_deck'], r['name']))
    for k, r in enumerate(rows, 1):
        r['rank'] = k

    cols = ['rank', 'id', 'other_ids', 'name', 'type', 'song', 'cost', 'inks', 'set', 'games_in_deck', 'games_played', 'games_played_elsewhere',
            'games_in_play', 'games_touched', 'touched_share', 'touched_per_1000', 'deck_per_1000', 'touched_when_in_deck',
            'above_1_per_1000']
    with open(run / 'card-usage.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            out = dict(r)
            for k in ('touched_share', 'touched_when_in_deck'):
                out[k] = '' if out[k] is None else f'{out[k]:.6f}'
            for k in ('touched_per_1000', 'deck_per_1000'):
                out[k] = f'{out[k]:.3f}'
            w.writerow({k: out[k] for k in cols})

    facts_run = _run_facts(run)
    total_touches = sum(r['games_touched'] for r in rows)
    ordered = [r['games_touched'] for r in rows]

    def cover(share):
        acc = 0
        for k, v in enumerate(ordered, 1):
            acc += v
            if acc >= share * total_touches:
                return k
        return len(ordered)

    def top_share(n):
        return sum(ordered[:n]) / total_touches if total_touches else 0.0

    srt = sorted(ordered)
    n = len(srt)
    gini = (2 * sum((k + 1) * v for k, v in enumerate(srt)) / (n * sum(srt)) - (n + 1) / n) if sum(srt) else 0.0
    above = [r for r in rows if r['above_1_per_1000']]
    by_type = {}
    for t in sorted({r['type'] for r in rows}):
        rs = [r for r in rows if r['type'] == t]
        by_type[t] = {'cards': len(rs), 'above_1_per_1000': sum(r['above_1_per_1000'] for r in rs),
                      'never_touched': sum(r['games_touched'] == 0 for r in rs),
                      'median_touched_per_1000': sorted(r['touched_per_1000'] for r in rs)[len(rs) // 2]}
    conc = {
        'core_cards': len(rows), 'games': games, 'card_game_touches': total_touches,
        'mean_core_cards_touched_per_game': total_touches / games,
        'cards_touched_above_1_per_1000': len(above),
        'cards_touched_above_10_per_1000': sum(r['touched_per_1000'] > 10 for r in rows),
        'cards_touched_above_100_per_1000': sum(r['touched_per_1000'] > 100 for r in rows),
        'cards_never_touched': sum(r['games_touched'] == 0 for r in rows),
        'cards_never_in_a_deck': sum(r['games_in_deck'] == 0 for r in rows),
        'cards_in_a_deck_never_touched': sum(r['games_in_deck'] > 0 and r['games_touched'] == 0 for r in rows),
        'top_10_share_of_touches': top_share(10), 'top_50_share_of_touches': top_share(50),
        'top_100_share_of_touches': top_share(100), 'top_250_share_of_touches': top_share(250),
        'cards_for_50pct_of_touches': cover(0.5), 'cards_for_80pct_of_touches': cover(0.8),
        'cards_for_90pct_of_touches': cover(0.9), 'cards_for_99pct_of_touches': cover(0.99),
        'gini_of_games_touched': gini,
        'by_type': by_type,
    }
    meta = {
        'format': 'lorcana-card-usage-table/1', 'run': str(run.relative_to(ROOT)) if run.is_relative_to(ROOT) else str(run),
        'run_folder': str(run),
        'games': games, 'statuses': dict(statuses), 'concentration': conc, 'selfplay': facts_run,
        'card_ids': {'file': str(ids_file), 'sha256': _sha(ids_file), 'engine': ids_meta.get('engine')},
        'core_pool': {'file': str(core_file), 'sha256': _sha(core_file), 'cards': len(names)},
        'cards_json': {'file': str(cards_file), 'sha256': _sha(cards_file)},
        'non_core_cards_seen': {ids[c]['name']: k for c, k in outside.most_common()},
        'definitions': {
            'games_in_deck': "games where either seat's decklist holds the card",
            'games_played': 'games where a seat played it from hand (cast, Shift / Duo / Combo Shift, sung by one or more characters or Sing Together, or played from hand for free by an effect)',
            'games_played_elsewhere': 'games where a seat played it from another zone (discard or under an item by a permission, the top of the deck by an effect)',
            'games_in_play': "games where it was in play on a seat's board at some point (every permanent entering play, the card on top after a Shift; actions and songs never)",
            'games_touched': 'games where it was played (from hand or elsewhere) or in play, by either seat',
            'touched_share': 'games_touched / games', 'touched_per_1000': '1000 * games_touched / games',
            'deck_per_1000': '1000 * games_in_deck / games', 'touched_when_in_deck': 'games_touched / games_in_deck',
            'above_1_per_1000': 'touched_per_1000 > 1',
            'id': "the engine's card index the games use for this name (card-ids.json); other_ids: other indexes with the same name, counted with it",
        },
        'rows': [{k: r[k] for k in cols} for r in rows],
    }
    (run / 'card-usage.json').write_text(json.dumps(meta, indent=1) + '\n')
    (run / 'summary.md').write_text(_summary_md(meta, rows, per_game_touched))
    log(f"{run}: {games:,} games, {len(rows)} Core cards; {len(above)} touched in more than 1 game in 1,000; "
        f"wrote card-usage.csv, card-usage.json, summary.md")
    return meta


def _corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / (sxx * syy) ** 0.5 if sxx and syy else 0.0


def _fmt_secs(s):
    if s is None:
        return 'n/a'
    m, sec = divmod(round(s), 60)
    return f'{m} min {sec:02d} s' if m else f'{sec} s'


def _summary_md(meta, rows, per_game_touched):
    c, sp, games = meta['concentration'], meta['selfplay'], meta['games']
    tot = sp['totals']
    pct = lambda x: f'{100 * x:.1f}%'
    onoff = lambda b: 'on' if b else 'off'
    eng = sp['engines'][0] if len(sp['engines']) == 1 else None
    pilot = sp['pilots'][0] if len(sp['pilots']) == 1 else None
    lines = []
    w = lines.append
    w('# Core card usage in Rust self-play, 2026-11-18')
    w('')
    w(f'How often each of the {c["core_cards"]:,} Core cards comes up in {games:,} games of v4 against v4 on random decks, so that '
      'the engine\'s known rules issues can be fixed in order of how many games they touch. Files: `card-usage.csv` (one row per '
      'Core card, most touched first), `card-usage.json` (the same rows with totals and definitions), `usage/usage-NN.jsonl` '
      '(one line per game: per seat the card indexes in the deck, played from hand, played elsewhere, in play), '
      '`selfplay/chunk-NN/` (each chunk\'s run.json, summary.json, card-ids.json and log), `run.sh`, `run.log`, `chunks.jsonl`, '
      '`core_pool.txt` (the Core list used), `check-1000/` (the small check run), and the per-issue reports below.')
    w('')
    w('## Limits')
    w('')
    w('- These are **random-deck self-play frequencies with v4 piloting both seats**. The decks are the deck source of v4\'s '
      'training (planner/selfplay.py `tasks`: half random legal piles, half random cores of 15 to 30 cards from one or two inks, '
      'drawn uniformly from the full Core pool). Real tournament decks concentrate on fewer, stronger cards, so a card\'s '
      'real-world frequency can be far higher or far lower than here: a staple of a strong deck is under-counted, a card no one '
      'plays is over-counted.')
    w('- How often a card is touched also follows how v4 plays (what it casts, sings, shifts, activates), and v4 is not a strong '
      'player. **Measure again once training produces stronger decks** (and pilots).')
    bt = c['by_type']
    conv_t = {}
    for t in bt:
        rs = [r for r in rows if r['type'] == t and r['games_in_deck']]
        conv_t[t] = sum(r['games_touched'] for r in rs) / max(1, sum(r['games_in_deck'] for r in rs))
    order = sorted(conv_t, key=lambda t: -conv_t[t])
    parts = [f'{100 * conv_t[t]:.0f}% for {t.lower()}s' for t in order]
    w('- v4 plays the card types at different rates: of the games in which a card is in a deck, it is touched in '
      + (', '.join(parts[:-1]) + ' and ' + parts[-1] if len(parts) > 1 else parts[0])
      + '. Issues on the rarely played types rank low here partly because of how v4 plays, not only because of the cards.')
    w('- "Touched" means played or in play. An issue that only bites in another zone (a card\'s text in hand or in the discard, '
      'a legality check that keeps a card from being played at all) can matter in games where the card is only in a deck: '
      '`games_in_deck` is the upper bound for those. Inking a card does not count.')
    w('- The engine plays the cards as it does now, known issues included: a card the engine mishandles may be played more or '
      'less often than a correct engine would play it.')
    w('- Counts are games, not plays: a game counts once per card, whichever seat and however many times.')
    w('')
    w('## The run')
    w('')
    w(f'- Games: {tot["games"]:,} ({tot["completed"]:,} completed, {tot["draws"]} draws, {tot["unfinished"]} stopped at the ply '
      f'limit, **{tot["errors"]} errors/panics**, {tot["replaced_workers"]} worker threads replaced), pairs '
      f'{sp["pairs"][0]:,} to {sp["pairs"][1]:,} (game ids pair*2+start) in {sp["chunks"]} chunk{"s" if sp["chunks"] != 1 else ""}'
      + (f', each set up by `python3 -B -m planner.rust_selfplay_data tasks --pairs N --offset K` (the same games as one task file '
         f'for all pairs, which would have been {sum(t["bytes"] for t in sp["task_files"]) / 1e9:.2f} GB; each chunk\'s file was deleted '
         'once played, its sha256 kept in chunks.jsonl and run.json).' if sp['chunks'] > 1 else '.') if sp['pairs'] else
      f'- Games: {tot["games"]:,}.')
    w(f'- Self-play wall time {_fmt_secs(sp["selfplay_wall_seconds"])} ({sp["games_per_hour_selfplay"]:,.0f} games/hour) with '
      f'{"/".join(map(str, sp["workers"]))} worker threads at `nice -n 15`; with task generation '
      f'({_fmt_secs(sp["tasks_seconds"])}) the whole run took {_fmt_secs(sp["run_wall_seconds"])} '
      f'({games * 3600 / sp["run_wall_seconds"]:,.0f} games/hour), {sp["started"]} to {sp["ended"]}.' if sp['run_wall_seconds'] else
      f'- Self-play wall time {_fmt_secs(sp["selfplay_wall_seconds"])}.')
    if pilot:
        w(f'- Pilots: `search::Pilot` on both seats, scorer `{pilot["scorer"]}` (v4\'s learned board score, '
          f'crates/planner/data/v4-net with encoder-v4.json), width {pilot["width"]}, depth {pilot["depth"]}, win check '
          f'{onoff(pilot["lethal"])}, duplicate removal {onoff(pilot["dedupe"])}, settled scores {onoff(pilot["quiesce"])}, '
          f'{pilot["samples"]} re-deal per search (v4\'s defaults); at most {pilot["max_plies"]:,} moves a game.')
    if eng:
        w(f'- Engine and planner build: commit `{eng["commit"]}` of engine-rs (dirty: {eng["dirty"]}), `cargo build --offline '
          f'--profile planner` (cargo reports it as "{eng["profile"]}"), {eng["rustc"]}.')
    w(f'- Card-usage check: every game was replayed from its moves and the lists the moves alone show (the card each play '
      f'move names, every card on a board after every move) had to lie inside the tracked lists: {sp["usage_checked"]:,} checked, '
      f'{len(sp["usage_check_failed"])} failed; replay verify failures {len(sp["verify_failed"])}.')
    nt = sp['notes_total']
    gb = sp['games_beyond_moves']
    w(f'- Beyond what the moves alone show, the tracker found plays made by effects ({nt.get("effect_plays_from_hand", 0):,} from '
      f'hand, e.g. Mystical Inkcaster; {nt.get("effect_plays_elsewhere", 0):,} from elsewhere, e.g. Kristoff\'s Lute) and '
      f'{nt.get("sung_together", 0):,} Sing Together songs; games where the lists hold more than the moves show: played '
      f'{gb.get("played", 0):,}, played elsewhere {gb.get("played_elsewhere", 0):,}, in play {gb.get("in_play", 0):,}. Things it '
      f'could not account for: {nt.get("unseen_entries", 0)} entries whose played row was lost, {nt.get("unknown_entries", 0)} '
      f'unknown entries, {nt.get("moves_without_row", 0)} play moves without a played row, {nt.get("history_resets", 0)} history '
      'resets.')
    w(f'- Sanity only (not a bot comparison): seat 0 won {sp["wins_by_seat"][0]:,} and seat 1 {sp["wins_by_seat"][1]:,}; the '
      f'starting player won {sp["starter_wins"]:,} of {tot["completed"]:,} completed games.')
    if meta['non_core_cards_seen']:
        w(f'- Non-Core cards seen in decks or play: {meta["non_core_cards_seen"]}.')
    twins = [r for r in rows if r['other_ids']]
    if twins:
        w('- Two indexes for one name in this build\'s card database (card-ids.json): '
          + '; '.join(f'"{r["name"]}" is {r["id"]} and {r["other_ids"]}' for r in twins)
          + '. The decks use the first of each (the index `CardDb::get` returns, through which the self-play tasks map names), '
          'and the table counts each name over all its indexes.')
    w('')
    w('## How concentrated usage is')
    w('')
    w(f'- **{c["cards_touched_above_1_per_1000"]:,} of the {c["core_cards"]:,} Core cards are touched in more than 1 game in '
      f'1,000**; {c["cards_touched_above_10_per_1000"]:,} in more than 10 in 1,000, {c["cards_touched_above_100_per_1000"]:,} in more '
      f'than 100 in 1,000. {c["cards_never_touched"]} were never touched ({c["cards_never_in_a_deck"]} never even in a deck).')
    pg = sorted(per_game_touched)
    w(f'- A game touches {c["mean_core_cards_touched_per_game"]:.1f} Core cards on average (median {pg[len(pg) // 2]}, '
      f'10th-90th percentile {pg[len(pg) // 10]}-{pg[9 * len(pg) // 10]}), out of the {sum(r["games_in_deck"] for r in rows) / games:.1f} '
      'distinct Core cards its two decks hold.')
    w(f'- The top 10 cards take {pct(c["top_10_share_of_touches"])} of all card-game touches, the top 50 {pct(c["top_50_share_of_touches"])}, '
      f'the top 100 {pct(c["top_100_share_of_touches"])}, the top 250 {pct(c["top_250_share_of_touches"])}. Half of all touches come from '
      f'{c["cards_for_50pct_of_touches"]} cards, 80% from {c["cards_for_80pct_of_touches"]}, 90% from {c["cards_for_90pct_of_touches"]}, '
      f'99% from {c["cards_for_99pct_of_touches"]}. Gini coefficient of games touched over the Core cards: {c["gini_of_games_touched"]:.3f}.')
    conv = sorted(r['touched_when_in_deck'] for r in rows if r['touched_when_in_deck'] is not None)
    q = lambda xs, f: xs[min(len(xs) - 1, int(f * len(xs)))]
    decks = sorted(r['deck_per_1000'] for r in rows)
    top = rows[:100]
    chars = lambda rs: sum(r['type'] == 'Character' for r in rs)
    costs = lambda rs: sorted(r['cost'] for r in rs if r['cost'] is not None)
    w(f'- A Core card is in a deck in {q(decks, 0.1):.0f} to {q(decks, 0.9):.0f} games per 1,000 (10th to 90th percentile over '
      f'the Core cards), and is touched in {100 * q(conv, 0.1):.0f}% to {100 * q(conv, 0.9):.0f}% of the games where it is in a '
      f'deck (median {100 * q(conv, 0.5):.0f}%). Correlation of games touched with games in a deck over the Core cards: '
      f'{_corr([r["games_in_deck"] for r in rows], [r["games_touched"] for r in rows]):.2f}.')
    w(f'- The top 100 by games touched are {chars(top)} characters ({100 * chars(rows) / len(rows):.0f}% of the pool are), '
      f'median cost {q(costs(top), 0.5)} (the pool\'s: {q(costs(rows), 0.5)}).')
    w('')
    w('| type | Core cards | touched > 1 in 1,000 | never touched | median touched per 1,000 |')
    w('|---|---:|---:|---:|---:|')
    for t, v in c['by_type'].items():
        w(f'| {t} | {v["cards"]} | {v["above_1_per_1000"]} | {v["never_touched"]} | {v["median_touched_per_1000"]:.1f} |')
    w('')
    w('## Top 30 cards by games touched')
    w('')
    w('| # | card | type | cost | in deck /1000 | played | played elsewhere | in play | touched | touched /1000 |')
    w('|---:|---|---|---:|---:|---:|---:|---:|---:|---:|')
    for r in rows[:30]:
        w(f'| {r["rank"]} | {r["name"]} | {r["type"]}{" (song)" if r["song"] else ""} | {r["cost"]} | {r["deck_per_1000"]:.1f} | '
          f'{r["games_played"]:,} | {r["games_played_elsewhere"]:,} | {r["games_in_play"]:,} | {r["games_touched"]:,} | '
          f'{r["touched_per_1000"]:.1f} |')
    w('')
    low = [r for r in rows if 0 < r['touched_per_1000'] <= 1]
    w('## The bottom of the table')
    w('')
    w(f'- {len(low)} Core cards are touched in at most 1 game in 1,000 but at least once; {c["cards_never_touched"]} never.')
    never = [r for r in rows if r['games_touched'] == 0]
    if never:
        w(f'- Never touched: ' + '; '.join(f'{r["name"]} (in {r["games_in_deck"]:,} decks)' for r in never[:40])
          + (f'; and {len(never) - 40} more' if len(never) > 40 else '') + '.')
    least = [r for r in rows if r['games_touched'] > 0 and r['touched_when_in_deck'] is not None]
    least.sort(key=lambda r: (r['touched_when_in_deck'], -r['games_in_deck']))
    w('- Touched at least once but least often when in a deck: ' + '; '.join(
        f'{r["name"]} (touched in {r["games_touched"]:,} of the {r["games_in_deck"]:,} games it was in a deck)' for r in least[:12]) + '.')
    w('')
    w('## Per issue')
    w('')
    w('`python3 -B -m planner.rust_issue_frequency --issues <issues.json> --run planner/runs/rust-card-usage-20261118 --out <prefix>` '
      'ranks issues by the games any of their cards touched (the union over the issue\'s cards, not the sum), per 1,000, marks those '
      'above 1 in 1,000, and flags any card name that is not a Core card.')
    w('')
    for stem, what in (('issue-frequency', 'the known-issues list'), ('issue-frequency-test', 'the hand-made test list')):
        f = Path(meta['run_folder']) / f'{stem}.json'
        if not f.exists():
            continue
        rep = json.loads(f.read_text())
        ranked = [r for r in rep['rows'] if r['games_touched'] is not None]
        w(f'- `{stem}.md` / `.csv` / `.json`, {what}: {rep["issues"]} issues, {len(ranked)} name cards; '
          f'**{rep["above_threshold"]} of those touch more than {rep["threshold_per_1000"]:g} game in 1,000**; '
          f'{rep["with_flagged_names"]} with a card name that is not a Core card; {rep["without_cards"]} name no cards (not ranked). '
          + (rep.get('note') or 'Issues: ' + rep['sources']['issues']).rstrip('.') + '.')
        if stem == 'issue-frequency' and ranked:
            w('')
            w('| # | issue | touched /1000 | deck /1000 | scope | title |')
            w('|---:|---|---:|---:|---|---|')
            for r in ranked[:15]:
                w(f'| {r["rank"]} | {r["id"]} | {r["touched_per_1000"]:.1f} | {r["deck_per_1000"]:.1f} | {r["scope"] or ""} | '
                  f'{(r["description"] or "").replace("|", "/")} |')
            low = [r for r in ranked if not r['above_threshold']]
            if low:
                w('')
                w('At or below 1 in 1,000: ' + '; '.join(f'{r["id"]} ({r["touched_per_1000"]:.2f})' for r in low) + '.')
            w('')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    t = sub.add_parser('table', help='the per-card table, card-usage.csv/json and summary.md, in the run folder')
    t.add_argument('--run', default=str(DEFAULT_RUN), help='the run folder (usage/*.jsonl, selfplay/chunk-*/)')
    t.add_argument('--core', help='Core pool, one full name per line (default: the engine checkout\'s data/core_pool.txt)')
    t.add_argument('--cards', help='cards.json for cost and inks (default: the engine checkout\'s data/cards.json)')
    a = ap.parse_args()
    if a.cmd == 'table':
        table(a.run, a.core, a.cards)


if __name__ == '__main__':
    main()
