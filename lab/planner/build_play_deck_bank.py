"""Export the latest common-field development top ten for human play.

This reads completed discovery outputs only. It never reads final evaluation
outcomes, proposes cards, plays games or changes a trained model.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from planner import ROOT
from planner.native_play import NativeCatalog

SOURCE_RUN = 'deck-transfer-20261126'
LANE = 'air'
SCOPE = ('Top 10 unique evolved decks in the last completed Air G8 development field: '
         'six opponents and 96 games per deck. Ordered by recorded score; tied scores use deck ID. '
         'This is a development ranking across three searched color pairs.')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text())


def composition(counts, catalog):
    identities = Counter()
    for cid, n in counts.items():
        card = catalog.cards[cid]
        identities[card.get('deck_building_id') or card['label']] += n
    return tuple(sorted(identities.items()))


def validate_counts(counts, pair, catalog):
    if (not isinstance(counts, dict) or sum(counts.values()) != 60
            or any(type(n) is not int or n < 1 or n > 4 for n in counts.values())
            or any(cid not in catalog.cards for cid in counts)):
        raise ValueError('Invalid Core deck count or card identity')
    identities = Counter()
    colors = set()
    for cid, n in counts.items():
        card = catalog.cards[cid]
        identities[card.get('deck_building_id') or card['label']] += n
        colors.update(card['colors'])
    if any(n > 4 for n in identities.values()) or len(colors) > 2 or colors != set(pair.split('/')):
        raise ValueError('Invalid copy/color restriction')


def summary(counts, catalog):
    types, curve = Counter(), Counter()
    inkable = total_cost = early = lore = songs = 0
    for cid, n in counts.items():
        card = catalog.cards[cid]
        cost = card['cost']
        types[card['type']] += n
        curve[str(cost) if cost < 10 else '10+'] += n
        total_cost += cost * n
        inkable += n if card['inkable'] else 0
        songs += n if card.get('song') else 0
        if card['type'] == 'Character':
            early += n if cost <= 2 else 0
            lore += n * card.get('lore', 0)
    return {'cards': 60, 'names': len(counts), 'inkable_copies': inkable,
            'uninkable_copies': 60 - inkable, 'average_ink_cost': round(total_cost / 60, 3),
            'types': dict(sorted(types.items())), 'songs': songs,
            'early_character_copies': early, 'printed_character_lore': lore,
            'ink_curve': {str(i): curve[str(i)] for i in range(10)} | {'10+': curve['10+']}}


def build_bank(lab=ROOT, catalog=None):
    lab = Path(lab)
    catalog = catalog or NativeCatalog()
    run = lab / 'planner/runs' / SOURCE_RUN
    lane = run / 'lane' / LANE
    paths = {name: lane / name for name in ('decks.json', 'status.json', 'comparisons.jsonl', 'manifest.json')}
    registry = load(paths['decks.json'])['decks']
    status = load(paths['status.json'])
    if status['stage'] != 'complete':
        raise ValueError('Discovery must be complete before exporting a fixed top ten')
    protocol = load(run / 'protocol.json')
    judge = next(j for j in protocol['judges']['judges'] if j['lane'] == LANE)
    for field, hash_field in [('header', 'header_sha256'), ('bin', 'bin_sha256')]:
        if digest(run / judge[field]) != judge[hash_field]:
            raise ValueError('Recorded frozen judging checkpoint changed')
    by_id = {d['id']: d for d in registry}
    if len(by_id) != len(registry):
        raise ValueError('Duplicate candidate identity')
    latest = max(d.get('last_round', -1) for d in registry)
    candidates = [d for d in registry if d.get('last_round') == latest and d.get('parents')
                  and d.get('source') == 'mutation' and d.get('score') is not None]
    candidates.sort(key=lambda d: (-d['score'], d['id']))
    comparisons = {}
    for line in paths['comparisons.jsonl'].read_text().splitlines():
        row = json.loads(line)
        if row['stage'] == 'development':
            if row['id'] in comparisons:
                raise ValueError('Duplicate development comparison identity')
            comparisons[row['id']] = row
    selected, seen, field = [], set(), None
    for deck in candidates:
        key = composition(deck['counts'], catalog)
        if key in seen:
            continue
        validate_counts(deck['counts'], deck['pair'], catalog)
        rows = [comparisons[mid] for mid in deck['development_match_ids']]
        if (len(rows) != 6 or sum(row['games'] for row in rows) != 96
                or any(row.get('valid') is not True or row.get('errors') or row.get('unfinished')
                       or row['deck_id'] != deck['id'] or row['round'] != latest
                       or row['judge_id'] != status['judge_id'] for row in rows)):
            raise ValueError('Invalid or differently judged development evidence')
        opponents = tuple(sorted(row['opponent_id'] for row in rows))
        field = opponents if field is None else field
        if opponents != field:
            raise ValueError('Cannot mix development opponent fields in one ranking')
        wins, draws, games = (sum(row[k] for row in rows) for k in ('wins', 'draws', 'games'))
        if abs((wins + .5 * draws) / games - deck['score']) > 1e-12:
            raise ValueError('Stored score differs from recorded outcomes')
        # Every root ancestor must be a self-generated rules-supported start.
        stack, roots, visited = [deck['id']], set(), set()
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            row = by_id[current]
            if row.get('parents'):
                stack.extend(row['parents'])
            else:
                if row.get('source') != 'rules_supported':
                    raise ValueError('Candidate has an external deck ancestor')
                roots.add(current)
        selected.append((deck, rows, wins, draws, games, sorted(roots)))
        seen.add(key)
        if len(selected) == 10:
            break
    if len(selected) != 10:
        raise ValueError('Fewer than ten measured, distinct evolved candidates')
    source_hashes = {str(path.relative_to(lab)): digest(path) for path in paths.values()}
    source_hashes[str((run / 'protocol.json').relative_to(lab))] = digest(run / 'protocol.json')
    decks = []
    for rank, (deck, rows, wins, draws, games, roots) in enumerate(selected, 1):
        did = SOURCE_RUN + ':' + deck['id']
        origin = {'rank': rank, 'run': SOURCE_RUN, 'lane': LANE, 'id': deck['id'],
                  'judge': 'Air G8', 'judge_id': status['judge_id'],
                  'judge_checkpoint': {'header_sha256': judge['header_sha256'],
                                       'weights_sha256': judge['bin_sha256']},
                  'score': deck['score'], 'recorded_score': deck['score'],
                  'interval': deck['interval'], 'recorded_score_95': deck['interval'],
                  'games': games, 'recorded_engine_games': games, 'wins': wins,
                  'losses': games - wins - draws, 'draws': draws, 'recorded_engine_errors': 0,
                  'round': latest, 'generation': deck['generation'], 'operator': deck['operator'],
                  'parents': deck['parents'], 'seed_ancestors': roots,
                  'ranking_scope': SCOPE, 'selection_basis': 'Development scores only; no final-test outcomes.',
                  'measurement': 'Physical candidate-deck score with the same frozen Air G8 pilot on both sides.',
                  'opponents': list(field), 'development_match_ids': [row['id'] for row in rows],
                  'composition': summary(deck['counts'], catalog),
                  'provenance': 'Self-generated rules-supported seed ancestry, followed by deck mutations.',
                  'source_bank': str(paths['decks.json'].relative_to(lab)),
                  'source_bank_sha256': digest(paths['decks.json']), 'source_hashes': source_hashes,
                  'measurement_engine': 'd28f5cb99c2e6f48c240e70579644b6a230042be',
                  'measurement_safeguard': 'Measured before the added winning-turn safeguard.'}
        decks.append({'id': did, 'label': f"Discovery #{rank} · {deck['pair']} · {deck['id']}",
                      'colors': deck['pair'].split('/'),
                      'cards': [{'id': cid, 'count': n} for cid, n in sorted(deck['counts'].items())],
                      'origin': origin})
    return {'schema': 'lorcana-play-discovery-decks/1',
            'description': 'The ten highest recorded development scores in the latest completed Air G8 discovery population.',
            'selection': SCOPE, 'default_deck': decks[0]['id'],
            'catalog_sha256': catalog.catalog['catalog_sha256'],
            'ranking': {'lane': LANE, 'round': latest, 'evolved_candidates_in_field': len(candidates),
                        'score_type': 'development', 'ties': 'deck ID', 'limit': 10,
                        'judge': 'Air G8', 'field': list(field), 'games_per_deck': 96},
            'sources': source_hashes, 'decks': decks}


def main():
    bank = build_bank()
    output = ROOT / 'planner/play_discovery_decks.json'
    backup = ROOT / 'output/analysis/website-champion-20261126/before/play_discovery_decks.json'
    backup.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and not backup.exists():
        backup.write_bytes(output.read_bytes())
    temp = output.with_name(output.name + '.tmp')
    temp.write_text(json.dumps(bank, ensure_ascii=False, indent=2) + '\n')
    temp.replace(output)
    print(json.dumps({'decks': len(bank['decks']), 'default': bank['default_deck'],
                      'scope': bank['selection'], 'candidates': bank['ranking']['evolved_candidates_in_field']}))


if __name__ == '__main__':
    main()
