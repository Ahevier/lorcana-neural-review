"""How many self-play games each known rules issue touches, from Rust self-play card usage.

  python3 -B -m planner.rust_issue_frequency --issues ISSUES.json [--run RUN | --usage FILE_OR_DIR ...]
                                             [--out PREFIX] [--threshold 1] [--lenient]

ISSUES.json is a list of issues (or an object holding one under "issues" or "items"):

  {"id": "A01", "description": "...", "cards": ["Andy's Room - Home Base", ...],
   "scope": "rust" | "python" | "both", "situation": "optional note"}

Card names must be exact Core full names (engine-rs data/core_pool.txt, data/cards.json
`full_name`). Also read: a card given as {"card": name} (or "name"), "title" for a missing
description, "engines_wrong" (a list) for a missing scope, "status" for a missing situation;
"section" and "kind" are kept when present.

The games come from `selfplay --card-usage` (planner/rust_card_usage.py `load`, format
lorcana-card-usage/1): per game and seat, the cards in the deck, played from hand, played from
another zone, and ever in play. Per issue:

  touched_per_1000  games in which ANY of the issue's cards was played or in play (by either
                    seat), per 1,000 games: the union over its cards, not the sum
  deck_per_1000     games in which any of its cards was in either deck, per 1,000 games
  above_threshold   touched_per_1000 > --threshold (default 1: more than 1 game in 1,000)

Issues are sorted by touched_per_1000. A card name that is not a Core card is flagged: unknown
names get the closest Core names as suggestions; a name that differs from a Core name only in
case, apostrophes, dashes or spaces is a "near match" and counts only with --lenient. An issue
with a flagged name is marked incomplete; one with no cards at all is listed apart, unranked.
The frequencies are the run's (random-deck self-play, v4 on both seats): see the run's
summary.md for what that does and does not say about real games.

--out PREFIX writes PREFIX.json, PREFIX.csv and PREFIX.md; otherwise the table is printed. --note puts a line
at the top of the report (say, which list the issues come from).
"""
import argparse
import csv
import difflib
import json
import re
import unicodedata
from pathlib import Path

from planner import ROOT
from planner.rust_card_usage import DEFAULT_RUN, core_names, ids_by_name, load, run_card_ids


def _path(p):
    p = Path(p)
    return p if p.is_absolute() or p.exists() else ROOT / p


def norm(name):
    """A name for near-matching only: no case, accents folded, straight quotes, plain hyphens."""
    s = unicodedata.normalize('NFKD', name)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = s.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    s = re.sub('[‐-―−]', '-', s)
    s = re.sub(r'\s+', ' ', s).strip().lower()
    return s


def read_issues(path):
    data = json.loads(_path(path).read_text(encoding='utf-8'))
    if isinstance(data, dict):
        for key in ('issues', 'items'):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            raise SystemExit(f'{path}: expected a list of issues (or an object with "issues" or "items")')
    out = []
    for k, it in enumerate(data):
        if not isinstance(it, dict):
            raise SystemExit(f'{path}: issue {k} is not an object')
        cards = []
        for c in it.get('cards') or []:
            if isinstance(c, str):
                cards.append(c)
            elif isinstance(c, dict) and isinstance(c.get('card') or c.get('name'), str):
                cards.append(c.get('card') or c.get('name'))
            else:
                raise SystemExit(f'{path}: issue {it.get("id", k)}: a card that is neither a name nor {{"card": name}}: {c!r}')
        scope = it.get('scope')
        if scope is None and isinstance(it.get('engines_wrong'), list):
            ew = sorted(it['engines_wrong'])
            scope = 'both' if ew == ['python', 'rust'] else (ew[0] if len(ew) == 1 else ('/'.join(ew) or None))
        out.append({'id': str(it.get('id', k)), 'description': it.get('description') or it.get('title') or '',
                    'cards': cards, 'scope': scope, 'situation': it.get('situation') or it.get('status'),
                    'section': it.get('section'), 'kind': it.get('kind')})
    ids = [i['id'] for i in out]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f'{path}: issue ids appear twice: {dup}')
    return out


def match_cards(issues, core, by_name, lenient=False):
    """Per issue: the matched card indexes and a list of flags for names that are not Core cards."""
    core_set = set(core)
    by_norm = {}
    for n in core:
        by_norm.setdefault(norm(n), []).append(n)
    for it in issues:
        ids, flags, per_card = set(), [], []
        for name in it['cards']:
            if name in core_set:
                ids.update(by_name[name])
                per_card.append((name, frozenset(by_name[name])))
                continue
            near = by_norm.get(norm(name), [])
            if len(near) == 1:
                flags.append({'name': name, 'problem': 'near match', 'core_name': near[0],
                              'counted': lenient})
                if lenient:
                    ids.update(by_name[near[0]])
                    per_card.append((near[0], frozenset(by_name[near[0]])))
                continue
            in_db = name in by_name
            sugg = difflib.get_close_matches(name, core, n=3, cutoff=0.6)
            flags.append({'name': name, 'problem': 'a card, but not in Core' if in_db else 'not a card name',
                          'suggestions': sugg, 'counted': False})
        it['_ids'] = frozenset(ids)
        it['_per_card'] = per_card
        it['flags'] = flags
    return issues


def frequency(issues, games):
    """Counts per issue over the games (an iterable of rust_card_usage.load dicts)."""
    n = 0
    cards = {c for it in issues for _, c in it['_per_card']}
    per_card = {c: [0, 0] for c in cards}
    for it in issues:
        it['games_touched'] = 0
        it['games_in_deck'] = 0
    live = [it for it in issues if it['_ids']]
    for g in games:
        n += 1
        touched, decks = g['touched'], g['decks']
        for it in live:
            ids = it['_ids']
            if not ids.isdisjoint(touched):
                it['games_touched'] += 1
            if not ids.isdisjoint(decks):
                it['games_in_deck'] += 1
        for c in cards:
            if not c.isdisjoint(touched):
                per_card[c][0] += 1
            if not c.isdisjoint(decks):
                per_card[c][1] += 1
    return n, per_card


def report(issues, games, per_card, threshold, sources):
    rows = []
    for it in issues:
        has_cards = bool(it['cards'])
        r = {
            'id': it['id'], 'description': it['description'], 'scope': it['scope'], 'situation': it['situation'],
            'section': it['section'], 'kind': it['kind'],
            'cards': it['cards'],
            'cards_counted': [n for n, _ in it['_per_card']],
            'games_touched': it['games_touched'] if has_cards else None,
            'touched_per_1000': 1000 * it['games_touched'] / games if has_cards and games else None,
            'games_in_deck': it['games_in_deck'] if has_cards else None,
            'deck_per_1000': 1000 * it['games_in_deck'] / games if has_cards and games else None,
            'above_threshold': (1000 * it['games_touched'] / games > threshold) if has_cards and games else None,
            'complete': not any(not f['counted'] for f in it['flags']),
            'flags': it['flags'],
            'per_card_touched_per_1000': {n: 1000 * per_card[c][0] / games for n, c in it['_per_card']} if games else {},
        }
        rows.append(r)
    ranked = [r for r in rows if r['games_touched'] is not None]
    ranked.sort(key=lambda r: (-r['games_touched'], -r['games_in_deck'], r['id']))
    unranked = [r for r in rows if r['games_touched'] is None]
    for k, r in enumerate(ranked, 1):
        r['rank'] = k
    return {
        'format': 'lorcana-issue-frequency/1', 'games': games, 'threshold_per_1000': threshold, 'sources': sources,
        'issues': len(rows), 'ranked': len(ranked), 'above_threshold': sum(bool(r['above_threshold']) for r in ranked),
        'with_flagged_names': sum(bool(r['flags']) for r in rows), 'without_cards': len(unranked),
        'definitions': {
            'touched_per_1000': 'games in which any of the issue\'s cards was played (from hand or another zone) or in play, by either seat, per 1,000 games (the union over its cards, not the sum)',
            'deck_per_1000': 'games in which any of its cards was in either deck, per 1,000 games',
            'above_threshold': 'touched_per_1000 > threshold_per_1000',
            'complete': 'false when a card name is not a Core card and was not counted (see flags)',
        },
        'rows': ranked + unranked,
    }


def _md(rep):
    lines = []
    w = lines.append
    t = rep['threshold_per_1000']
    w(f"# Known issues by games touched ({rep['games']:,} self-play games)")
    w('')
    if rep.get('note'):
        w(f"**{rep['note']}**")
        w('')
    n = lambda k, one, many: f'{k} {one if k == 1 else many}'
    w(f"Sources: {', '.join(rep['sources']['usage'])}; issues from `{rep['sources']['issues']}`. "
      f"{rep['above_threshold']} of {rep['ranked']} issues with cards touch more than {t:g} game in 1,000; "
      f"{n(rep['with_flagged_names'], 'has', 'have')} a card name that is not a Core card; "
      f"{n(rep['without_cards'], 'names', 'name')} no cards.")
    w('')
    w('Random-deck self-play with v4 on both seats: see the run\'s summary.md for the limits.')
    w('')
    flagged = [r for r in rep['rows'] if r['flags']]
    if flagged:
        w('## Card names that are not Core cards')
        w('')
        for r in flagged:
            for f in r['flags']:
                hint = f" (did you mean {f['core_name']!r}? {'counted' if f['counted'] else 'not counted; --lenient counts it'})" if f['problem'] == 'near match' \
                    else (f" (closest Core names: {f['suggestions']})" if f.get('suggestions') else '')
                w(f"- {r['id']}: {f['name']!r}: {f['problem']}{hint}")
        w('')
    w('| # | id | touched /1000 | deck /1000 | > threshold | scope | cards | description | situation |')
    w('|---:|---|---:|---:|---|---|---|---|---|')
    for r in rep['rows']:
        if r['games_touched'] is None:
            continue
        mark = ('**yes**' if r['above_threshold'] else 'no') + ('' if r['complete'] else ' (incomplete)')
        desc = (r['description'] or '').replace('|', '\\|')
        sit = (r['situation'] or '').replace('|', '\\|').replace('\n', ' ')
        sit = sit if len(sit) <= 100 else sit[:97] + '...'
        w(f"| {r['rank']} | {r['id']} | {r['touched_per_1000']:.2f} | {r['deck_per_1000']:.2f} | {mark} | {r['scope'] or ''} | "
          f"{'; '.join(r['cards']).replace('|', '/')} | {desc} | {sit} |")
    rest = [r for r in rep['rows'] if r['games_touched'] is None]
    if rest:
        w('')
        w('## Issues that name no cards (not ranked)')
        w('')
        for r in rest:
            w(f"- {r['id']}: {r['description']}")
    w('')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--issues', required=True, help='the issues JSON file')
    ap.add_argument('--run', default=None, help=f'a card-usage run folder (default {DEFAULT_RUN.relative_to(ROOT)})')
    ap.add_argument('--usage', nargs='+', help='usage files or folders instead of --run (needs --card-ids)')
    ap.add_argument('--card-ids', help="the run's card-ids.json (with --usage)")
    ap.add_argument('--core', help='Core pool, one full name per line (default: the run\'s or the engine\'s data/core_pool.txt)')
    ap.add_argument('--threshold', type=float, default=1.0, help='games per 1,000 above which an issue is marked (default 1)')
    ap.add_argument('--lenient', action='store_true', help='also count near-match names (case, apostrophes, dashes)')
    ap.add_argument('--out', help='write PREFIX.json, PREFIX.csv and PREFIX.md instead of printing')
    ap.add_argument('--note', help='a line to put at the top of the report (what the issues file is)')
    a = ap.parse_args()
    if a.usage:
        if not a.card_ids:
            raise SystemExit('--usage needs --card-ids (the card-ids.json the run wrote)')
        from planner.rust_card_usage import card_ids
        ids, _ = card_ids(_path(a.card_ids))
        usage, run = a.usage, None
    else:
        run = _path(a.run) if a.run else DEFAULT_RUN
        ids, _, _ = run_card_ids(run)
        usage = [run]
    core, core_file = core_names(a.core, run)
    by_name = ids_by_name(ids)
    missing = [n for n in core if n not in by_name]
    if missing:
        raise SystemExit(f'{len(missing)} Core names are not in the card index map, e.g. {missing[:3]}')
    issues = match_cards(read_issues(a.issues), core, by_name, a.lenient)
    games, per_card = frequency(issues, load(usage))
    if not games:
        raise SystemExit('no games in the usage files')
    sources = {'issues': str(a.issues), 'usage': [str(u) for u in usage], 'core_pool': str(core_file)}
    rep = report(issues, games, per_card, a.threshold, sources)
    rep['note'] = a.note
    if a.out:
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.with_suffix('.json').write_text(json.dumps(rep, indent=1, ensure_ascii=False) + '\n')
        cols = ['rank', 'id', 'touched_per_1000', 'deck_per_1000', 'above_threshold', 'games_touched', 'games_in_deck', 'complete',
                'scope', 'section', 'kind', 'cards', 'description', 'situation', 'flags']
        with open(out.with_suffix('.csv'), 'w', newline='', encoding='utf-8') as fh:
            wr = csv.DictWriter(fh, fieldnames=cols)
            wr.writeheader()
            for r in rep['rows']:
                row = {k: r.get(k) for k in cols}
                row['cards'] = '; '.join(r['cards'])
                row['flags'] = '; '.join(f"{f['name']}: {f['problem']}" for f in r['flags'])
                for k in ('touched_per_1000', 'deck_per_1000'):
                    row[k] = '' if row[k] is None else f'{row[k]:.3f}'
                wr.writerow(row)
        out.with_suffix('.md').write_text(_md(rep))
        print(f"{rep['issues']} issues over {games:,} games: {rep['above_threshold']} above {a.threshold:g} per 1,000; "
              f"{rep['with_flagged_names']} with flagged names; wrote {out.with_suffix('.json')}, .csv, .md")
    else:
        print(_md(rep))


if __name__ == '__main__':
    main()
