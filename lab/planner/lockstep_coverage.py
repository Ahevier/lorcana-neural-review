"""Which cards, in which roles, a lockstep run actually tested.

A checkpoint report on planner/lockstep.py needs to say exactly which cards and conditions the Rust
engine was compared on. This replays the recorded games with lockstep.py's own `record_for`, so the
segments are the ones the Rust program was given (one free main-phase move plus the choices and
triggers after it), reads the run's results.jsonl, and counts for every card the segments that
involve it, and how:

  * the segment's free move: ink, play, play_rule (played through a permission), shift and
    shift_variant (plus the character shifted onto), sing and begin_singing (the song; for sing also
    the singer), quest, challenge (attacker and defender), activate, move (character and location),
    boost;
  * the triggered abilities that resolved in the segment (the `resolve from:<card>` labels).

A segment is tested when its game matched to the end (status ok) or it comes before the game's first
divergence (index < passed). "Tested" means the Rust engine reproduced the Python engine's exact
position after the segment. It does not mean "checked against the rules": a mistake both engines
share still counts as tested.

  python3 -B -m planner.lockstep_coverage --runs planner/runs/corpus-1 planner/runs/guest-grok2-v4-20261117 \\
      planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge \\
      --results planner/runs/lockstep-39c735c --out <folder> --workers 6

Writes coverage.json and coverage.md to --out. Reads the trace and run folders and changes nothing.
"""
import argparse
import json
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from planner import ROOT
from planner.lockstep import record_for

CARDS_JSON = ROOT / 'engine-rs/data/cards.json'
MEANING = ('"Tested" means the Rust engine reproduced the Python engine\'s exact positions: every segment '
           'of a game that matched to the end, and every segment before a game\'s first divergence. It does '
           'not mean "checked against the rules". Where both engines make the same mistake, the segment '
           'still counts as tested.')

# Free-move kind -> (field of lockstep.free_move, role) for each card the move involves.
FIELDS = {
    'ink': (('hand', 'ink'),),
    'play': (('hand', 'play'),),
    'play_rule': (('hand', 'play_rule'), ('target', 'shift_base')),
    'shift': (('hand', 'shift'), ('target', 'shift_base')),
    'shift_variant': (('hand', 'shift_variant'),),
    'sing': (('hand', 'sing'), ('source', 'singer')),
    'begin_singing': (('hand', 'begin_singing'),),
    'quest': (('source', 'quest'),),
    'challenge': (('source', 'challenge_attacker'), ('target', 'challenge_defender')),
    'move': (('source', 'move_character'), ('target', 'move_location')),
    'activate': (('source', 'activate'),),
    'boost': (('source', 'boost'),),
    'end': (),
}
ROLES = {
    'ink': 'put into the inkwell by the free move ink (from hand, or from discard by a permission)',
    'play': 'played from hand',
    'play_rule': 'played through a permission (from discard, deck, under a card, ...)',
    'shift': 'shifted from hand',
    'shift_variant': 'shifted through a shift_mode static (which characters it may shift onto varies)',
    'shift_base': 'the character shifted onto (shift, or play_rule by a shift method)',
    'sing': 'the song in a sing move',
    'singer': 'the character that sang in a sing move',
    'begin_singing': 'the song in a begin_singing move (its singers are picked by later choices)',
    'quest': 'quested',
    'challenge_attacker': 'challenged (attacker)',
    'challenge_defender': 'was challenged (defender)',
    'activate': 'an activated ability of it was used',
    'move_character': 'moved to a location',
    'move_location': 'the location moved to',
    'boost': 'its boost was used',
    'resolve': 'a triggered ability of it resolved in the segment (a "resolve from:<card>" label)',
}
TAIL = ' (?:source|target|accept|indices|effect|method|amount|exerted):'   # what `describe` writes after from:
FROM = re.compile(r'p\d+ resolve from:(.*?)(?=' + TAIL + '|$)')

_E = None
_LABELS = None


def _init():
    global _E, _LABELS
    from planner import fastsim
    fastsim.enable()
    from planner.match import engine_and_cards
    _E, _ = engine_and_cards()
    _LABELS = {c['label'] for c in _E.cards.values()}


def resolved_card(text, labels):
    """The card a `p<seat> resolve from:<card> ...` label names, or None. '' when it names no known card."""
    m = FROM.match(text)
    if not m:
        return None
    if m.group(1) in labels:
        return m.group(1)
    rest = text[m.start(1):]                                       # a card name holding " target:" etc.
    fits = [c for c in labels if rest.startswith(c) and (len(rest) == len(c) or rest[len(c)] == ' ')]
    return max(fits, key=len) if fits else ''


def replay(job):
    """One game cut into segments by lockstep.record_for: per segment the free-move kind and the
    (card, role) pairs, the cards in either deck, and the segment the run says first diverged."""
    gid, t, first = job
    try:
        rec = record_for(_E, t, 0)
    except Exception as e:                                         # the Python replay itself failed
        return {'game': gid, 'error': repr(e)}
    segments, unparsed, empty = [], [], Counter()
    for seg in rec['segments']:
        a = seg['action']
        pairs = set()
        for field, role in FIELDS.get(a['kind'], ()):
            if a.get(field):
                pairs.add((a[field], role))
            elif (a['kind'], field) != ('play_rule', 'target'):       # only a shift method names a base
                empty[role] += 1
        for text in seg['labels'][1:]:
            card = resolved_card(text, _LABELS)
            if card:
                pairs.add((card, 'resolve'))
            elif card == '':
                unparsed.append(text)
        segments.append((a['kind'], sorted(pairs)))
    setup = rec['setup']
    deck = sorted({c for p in setup['decks'] + setup['hands'] for c in p})
    at = None
    if first is not None and first < len(rec['segments']):
        at = {'labels': rec['segments'][first]['labels'], 'action': rec['segments'][first]['action']}
    return {'game': gid, 'segments': segments, 'deck': deck, 'at': at, 'unparsed': unparsed, 'empty': dict(empty)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', nargs='+', required=True, help='trace folders holding traces.jsonl (as given to lockstep)')
    ap.add_argument('--results', required=True, help='the lockstep run folder (results.jsonl, summary.json)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--max-games', type=int, help='only the first N games (a quick check; totals will not match)')
    a = ap.parse_args()
    started = time.time()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    run = Path(a.results)
    results = {}
    for line in (run / 'results.jsonl').read_text().splitlines():
        r = json.loads(line)
        results[r['game']] = r
    summary = json.loads((run / 'summary.json').read_text()) if (run / 'summary.json').exists() else {}
    games = []
    for folder in a.runs:
        for line in (Path(folder) / 'traces.jsonl').read_text().splitlines():
            t = json.loads(line)
            games.append((f"{Path(folder).name}/{t['game']}", t))
    games = games[:a.max_games] if a.max_games else games
    jobs = []
    for gid, t in games:
        r = results.get(gid) or {}
        jobs.append((gid, t, r.get('passed') if r.get('status') == 'diverged' else None))

    from planner.match import engine_and_cards
    E, _ = engine_and_cards()
    ctype = {c['label']: c.get('type') for c in E.cards.values()}
    catalog = sorted(ctype)
    cards_json = {c['full_name'] for c in json.loads(CARDS_JSON.read_text())['cards']}

    blank = lambda: [0, 0, 0]                                     # all, tested, first divergence
    seg_by_card = defaultdict(blank)
    role_by_card = defaultdict(lambda: defaultdict(blank))
    games_by_card = defaultdict(lambda: [0, 0, 0, 0])             # involved, involved in a tested segment, ok, in a deck
    kinds = defaultdict(blank)
    roles = defaultdict(blank)
    role_cards = defaultdict(lambda: [set(), set()])              # cards in the role, in a tested segment
    status = Counter()
    checks = {'replay_errors': [], 'not_in_results': [], 'segment_count_mismatch': [], 'ok_passed_not_segments': [],
              'divergence_matches': 0, 'divergence_mismatch': [], 'unparsed_resolve_labels': Counter(),
              'free_move_card_missing': Counter()}
    total = tested_total = 0
    with ProcessPoolExecutor(a.workers, initializer=_init) as pool:
        for g in pool.map(replay, jobs, chunksize=8):
            gid = g['game']
            r = results.get(gid)
            if r is None:
                checks['not_in_results'].append(gid)
                continue
            st = r.get('status')
            status[st] += 1
            if 'error' in g:
                checks['replay_errors'].append(f"{gid}: {g['error']}")
                continue
            n = len(g['segments'])
            if n != r.get('segments'):
                checks['segment_count_mismatch'].append(f"{gid}: replayed {n}, run reports {r.get('segments')}")
            if st == 'ok' and r.get('passed') != r.get('segments'):
                checks['ok_passed_not_segments'].append(gid)
            passed = r.get('passed') or 0
            if st == 'diverged':
                at = r.get('at') or {}
                if g['at'] and g['at']['labels'] == at.get('labels') and g['at']['action'] == at.get('action'):
                    checks['divergence_matches'] += 1
                else:
                    checks['divergence_mismatch'].append(gid)
            checks['unparsed_resolve_labels'].update(g['unparsed'])
            checks['free_move_card_missing'].update(g['empty'])
            involved, involved_tested = set(), set()
            for k, (kind, pairs) in enumerate(g['segments']):
                tested = st == 'ok' or (st == 'diverged' and k < passed)
                first = st == 'diverged' and k == passed
                flags = (1, tested, first)
                total += 1
                tested_total += tested
                for i, f in enumerate(flags):
                    kinds[kind][i] += f
                cards = {c for c, _ in pairs}
                for c in cards:
                    for i, f in enumerate(flags):
                        seg_by_card[c][i] += f
                for c, role in pairs:
                    for i, f in enumerate(flags):
                        role_by_card[c][role][i] += f
                    role_cards[role][0].add(c)
                    if tested:
                        role_cards[role][1].add(c)
                for role in {role for _, role in pairs}:
                    for i, f in enumerate(flags):
                        roles[role][i] += f
                involved |= cards
                if tested:
                    involved_tested |= cards
            for c in involved:
                games_by_card[c][0] += 1
                games_by_card[c][2] += st == 'ok'
            for c in involved_tested:
                games_by_card[c][1] += 1
            for c in g['deck']:
                games_by_card[c][3] += 1

    replayed = sum(status.values()) - len(checks['replay_errors'])
    trace_ids = {gid for gid, _ in games}
    checks['results_not_in_traces'] = sorted(set(results) - trace_ids) if not a.max_games else []
    unknown = sorted((set(seg_by_card) | set(games_by_card)) - set(ctype))
    cards_out = {}
    for c in sorted(set(catalog) | set(seg_by_card) | set(games_by_card)):
        s, gm = seg_by_card.get(c, [0, 0, 0]), games_by_card.get(c, [0, 0, 0, 0])
        cards_out[c] = {
            'type': ctype.get(c),
            'segments': {'all': s[0], 'tested': s[1], 'first_divergence': s[2]},
            'roles': {role: {'all': v[0], 'tested': v[1], 'first_divergence': v[2]}
                      for role in ROLES for v in [role_by_card[c].get(role)] if v},
            'games': {'involved': gm[0], 'involved_in_a_tested_segment': gm[1], 'identical_to_the_end': gm[2],
                      'in_a_deck': gm[3]},
        }
    untested = [c for c in catalog if cards_out[c]['segments']['tested'] == 0]
    never_tested = {
        'involved_only_in_untested_segments': [c for c in untested if cards_out[c]['segments']['all']],
        'in_a_deck_but_never_involved': [c for c in untested if not cards_out[c]['segments']['all']
                                         and cards_out[c]['games']['in_a_deck']],
        'in_no_deck': [c for c in untested if not cards_out[c]['games']['in_a_deck']],
    }
    totals = {
        'games': sum(status.values()), 'status': dict(status), 'games_replayed': replayed,
        'segments': total, 'segments_tested': tested_total,
        'first_divergences': sum(v[2] for v in kinds.values()),
        'catalog_cards': len(catalog),
        'catalog_cards_in_a_deck': sum(1 for c in catalog if cards_out[c]['games']['in_a_deck']),
        'catalog_cards_involved': sum(1 for c in catalog if cards_out[c]['segments']['all']),
        'catalog_cards_tested': len(catalog) - len(untested),
        'catalog_cards_never_tested': len(untested),
        'cards_json_cards': len(cards_json),
        'cards_json_cards_not_in_the_engine_catalog': len(cards_json - set(catalog)),
        'catalog_cards_not_in_cards_json': len(set(catalog) - cards_json),
        'labels_not_in_the_catalog': unknown,
        'seconds': round(time.time() - started, 1),
    }
    want = {'games': summary.get('games'), 'status': summary.get('status'), 'segments': summary.get('segments'),
            'segments_tested': summary.get('segments_passed_before_first_divergence')}
    checks['summary_json'] = {k: {'run': v, 'here': totals[k], 'equal': v == totals[k]} for k, v in want.items()}
    checks['unparsed_resolve_labels'] = dict(checks['unparsed_resolve_labels'].most_common(20))
    checks['free_move_card_missing'] = dict(checks['free_move_card_missing'])
    report = {
        'meaning': MEANING,
        'inputs': {'runs': [str(Path(r)) for r in a.runs], 'results': str(run), 'max_games': a.max_games,
                   'catalog': 'Python engine catalog (output/core/executable-graph.jsonld; the same labels as '
                              'engine-rs/data/executable.min.json)', 'cards_json': str(CARDS_JSON)},
        'totals': totals,
        'checks': checks,
        'roles': ROLES,
        'kinds': {k: {'all': v[0], 'tested': v[1], 'first_divergence': v[2]} for k, v in sorted(kinds.items())},
        'role_totals': {r: {'segments': roles[r][0], 'tested': roles[r][1], 'first_divergence': roles[r][2],
                            'cards': len(role_cards[r][0]), 'cards_tested': len(role_cards[r][1])}
                        for r in ROLES},
        'never_tested': never_tested,
        'cards': cards_out,
    }
    (out / 'coverage.json').write_text(json.dumps(report, indent=1, ensure_ascii=False))
    (out / 'coverage.md').write_text(markdown(report, run.name))
    print(json.dumps({k: v for k, v in totals.items() if k != 'labels_not_in_the_catalog'}, indent=1))
    print(json.dumps({k: (v if not isinstance(v, list) else len(v)) for k, v in checks.items()}, indent=1))


def markdown(rep, name):
    n = lambda v: f'{v:,}'
    pct = lambda a, b: f'{100 * a / b:.1f}%' if b else '-'
    cell = lambda s: str(s).replace('|', '\\|')
    t, ch, cards = rep['totals'], rep['checks'], rep['cards']
    L = [f'# Lockstep coverage: {name}', '',
         f'**What "tested" means.** {rep["meaning"]}', '',
         'A segment is one free main-phase move plus every choice and triggered ability after it, as '
         '`planner/lockstep.py` cuts a game. A card is *involved* in a segment when it is the card of the free '
         'move (in one of the roles below) or one of its triggered abilities resolved in the segment. Choices and '
         'targets inside a segment (other than the free move\'s own target) are not counted, and neither are a '
         'card\'s static abilities or keywords acting on other cards\' moves (a Bodyguard, a location\'s lore, a cost '
         'reduction) unless the card is also involved as above. An action\'s effect resolves in the segment that '
         'plays or sings it, so it counts under play or sing.', '',
         f'Run: `{rep["inputs"]["results"]}`. Traces: ' + ', '.join(f'`{r}`' for r in rep['inputs']['runs']) + '.', '']
    if rep['inputs']['max_games']:
        L += [f'**Partial: only the first {rep["inputs"]["max_games"]} games.**', '']
    st = t['status']
    L += ['## Totals', '',
          '| | |', '|---|---|',
          f'| Games | {n(t["games"])} ({", ".join(f"{k} {n(v)}" for k, v in sorted(st.items()))}) |',
          f'| Segments | {n(t["segments"])} |',
          f'| Segments tested | {n(t["segments_tested"])} ({pct(t["segments_tested"], t["segments"])}) |',
          f'| First divergences (one per diverged game) | {n(t["first_divergences"])} |',
          f'| Segments never compared (after a first divergence) | '
          f'{n(t["segments"] - t["segments_tested"] - t["first_divergences"])} |',
          f'| Catalog cards (Python engine = engine-rs/data/executable.min.json) | {n(t["catalog_cards"])} |',
          f'| ... in at least one deck | {n(t["catalog_cards_in_a_deck"])} |',
          f'| ... involved in at least one segment | {n(t["catalog_cards_involved"])} |',
          f'| ... involved in at least one tested segment | {n(t["catalog_cards_tested"])} |',
          f'| ... never involved in a tested segment | {n(t["catalog_cards_never_tested"])} |',
          f'| engine-rs/data/cards.json cards | {n(t["cards_json_cards"])} '
          f'({n(t["cards_json_cards_not_in_the_engine_catalog"])} are not in the engine catalog, so no game can '
          f'contain them) |', '']
    L += ['## Checks', '',
          '| Check | Result |', '|---|---|']
    show = lambda v: ', '.join(f'{k} {n(x)}' for k, x in sorted(v.items())) if isinstance(v, dict) else \
        n(v) if isinstance(v, int) else str(v)
    for k, v in ch['summary_json'].items():
        L.append(f'| {k} matches the run\'s summary.json | {"yes" if v["equal"] else "NO"}: run {show(v["run"])}, '
                 f'here {show(v["here"])} |')
    L += [f'| Every game replayed (Python replay errors) | {len(ch["replay_errors"])} errors |',
          f'| Games in the traces but not in results.jsonl | {len(ch["not_in_results"])} |',
          f'| Games in results.jsonl but not in the traces | {len(ch["results_not_in_traces"])} |',
          f'| Replayed segment count equals the run\'s, per game | {len(ch["segment_count_mismatch"])} mismatches |',
          f'| ok games with passed = segments | {len(ch["ok_passed_not_segments"])} exceptions |',
          f'| Diverged games whose replayed segment at `passed` has the run\'s labels and action | '
          f'{n(ch["divergence_matches"])} yes, {len(ch["divergence_mismatch"])} no |',
          f'| "resolve from:" labels naming no catalog card | {sum(ch["unparsed_resolve_labels"].values())} |',
          f'| Free-move cards the replay could not name (role: count) | '
          f'{", ".join(f"{k} {v}" for k, v in ch["free_move_card_missing"].items()) or "none"} |', '']
    for key in ('replay_errors', 'segment_count_mismatch', 'divergence_mismatch', 'not_in_results'):
        if ch[key]:
            L += [f'{key} (first 10): ' + '; '.join(cell(x) for x in ch[key][:10]), '']
    if t['labels_not_in_the_catalog']:
        L += ['Labels seen that are not in the catalog: ' + ', '.join(t['labels_not_in_the_catalog']), '']
    L += ['## Segments by free-move kind', '',
          '| Kind | Segments | Tested | First divergences |', '|---|---:|---:|---:|']
    for k, v in sorted(rep['kinds'].items(), key=lambda kv: -kv[1]['all']):
        L.append(f'| {k} | {n(v["all"])} | {n(v["tested"])} ({pct(v["tested"], v["all"])}) | {n(v["first_divergence"])} |')
    L += ['', '## Roles', '',
          '| Role | Meaning | Segments | Tested | First divergences | Cards | Cards tested |',
          '|---|---|---:|---:|---:|---:|---:|']
    for r, v in rep['role_totals'].items():
        L.append(f'| {r} | {rep["roles"][r]} | {n(v["segments"])} | {n(v["tested"])} | {n(v["first_divergence"])} | '
                 f'{n(v["cards"])} | {n(v["cards_tested"])} |')
    nt = rep['never_tested']
    L += ['', f'## Catalog cards never involved in a tested segment ({n(t["catalog_cards_never_tested"])} of '
              f'{n(t["catalog_cards"])})', '',
          f'### Involved only in untested segments ({len(nt["involved_only_in_untested_segments"])})', '',
          'Every segment involving these came at or after its game\'s first divergence.', '',
          '| Card | Type | Segments | First divergences | Games in a deck |', '|---|---|---:|---:|---:|']
    for c in nt['involved_only_in_untested_segments']:
        v = cards[c]
        L.append(f'| {cell(c)} | {v["type"]} | {v["segments"]["all"]} | {v["segments"]["first_divergence"]} | '
                 f'{v["games"]["in_a_deck"]} |')
    L += ['', f'### In some deck but never involved in a segment ({len(nt["in_a_deck_but_never_involved"])})', '',
          'Drawn or not, these were never the card of a free move and none of their triggered abilities resolved.', '',
          '| Card | Type | Games in a deck |', '|---|---|---:|']
    for c in nt['in_a_deck_but_never_involved']:
        L.append(f'| {cell(c)} | {cards[c]["type"]} | {cards[c]["games"]["in_a_deck"]} |')
    L += ['', f'### In no deck of any replayed game ({len(nt["in_no_deck"])})', '',
          ', '.join(cell(c) for c in nt['in_no_deck']), '']
    L += ['## Per card', '',
          'Cards involved in at least one segment, alphabetically. *Tested / all* counts segments; one segment '
          'can involve a card in several roles. *Games identical to the end*: games with status ok in which the '
          'card was involved.', '',
          '| Card | Type | Tested | All | First div. | Games involved | Games identical to the end | Games in a deck | '
          'By role (tested/all) |', '|---|---|---:|---:|---:|---:|---:|---:|---|']
    for c, v in cards.items():
        s, g = v['segments'], v['games']
        if not s['all']:
            continue
        by_role = ', '.join(f'{r} {x["tested"]}/{x["all"]}' for r, x in v['roles'].items())
        L.append(f'| {cell(c)} | {v["type"] or "?"} | {n(s["tested"])} | {n(s["all"])} | {s["first_divergence"]} | '
                 f'{n(g["involved"])} | {n(g["identical_to_the_end"])} | {n(g["in_a_deck"])} | {by_role} |')
    L += ['', f'Generated by `python3 -B -m planner.lockstep_coverage` in {t["seconds"]} s.', '']
    return '\n'.join(L)


if __name__ == '__main__':
    main()
