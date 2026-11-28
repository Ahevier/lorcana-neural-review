"""Export collected tournament lists for local exhibitions, without gameplay.

Source event results remain attributed to InkDecks. This exporter changes no
training bank, held-out split, checkpoint, discovery score or source archive.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from planner import ROOT
from planner.native_play import NativeCatalog


SOURCE = Path('output/analysis/inkdecks-full-20261125/current-core/exported/engine-60.jsonl')
SOURCE_SUMMARY = SOURCE.parent / 'summary.json'
OUTPUT = Path('planner/play_tournament_decks.json')
SCHEMA = 'lorcana-play-tournament-decks/1'
INKS = ('Amber', 'Amethyst', 'Emerald', 'Ruby', 'Sapphire', 'Steel')
OCCURRENCE_FIELDS = ('source_url', 'source_deck_id', 'deck_name', 'player', 'player_url',
                     'event_name', 'event_url', 'event_date', 'event_players', 'event_format',
                     'placement', 'placement_raw', 'top_cut', 'wins', 'losses', 'draws')
NOTE = ('Collected current-Core tournament lists, as reported by InkDecks. '
        'Event placing describes the human source result, not this bot\'s strength. '
        'Exhibitions use the champion on both sides and do not train it.')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def occurrence_key(row):
    """Put documented winners first; missing results never become wins."""
    placement = row.get('placement')
    placed = type(placement) is int and placement > 0
    date = row.get('event_date') or ''
    date_rank = -int(date.replace('-', '')) if date and date.replace('-', '').isdigit() else 0
    return (placement if placed else 10**9, date_rank, row.get('source_url') or '')


def validate_source(row, catalog):
    if row.get('card_count') != 60 or row.get('validation', {}).get('engine_exactly_60_compatible') is not True:
        raise ValueError('Source is not a validated exact-60 list')
    by_label = {card['label']: cid for cid, card in catalog.cards.items()}
    counts, identities, colors = Counter(), Counter(), set()
    for item in row['cards']:
        cid = by_label.get(item.get('pinned_pool_label'))
        n = item.get('quantity')
        if cid is None or type(n) is not int or not 1 <= n <= 4:
            raise ValueError('Unknown pinned Core card or invalid count')
        if cid in counts:
            raise ValueError('Duplicate card row')
        card = catalog.cards[cid]
        counts[cid] = n
        identities[card.get('deck_building_id') or card['label']] += n
        colors.update(card['colors'])
    if sum(counts.values()) != 60 or any(n > 4 for n in identities.values()):
        raise ValueError('Invalid total or physical identity copy count')
    if len(colors) > 2 or colors != set(row['validation']['inks']):
        raise ValueError('Invalid or mismatched ink colors')
    return dict(sorted(counts.items())), sorted(colors, key=INKS.index)


def build_bank(lab=ROOT, catalog=None):
    lab = Path(lab)
    catalog = catalog or NativeCatalog()
    source, summary_file = lab / SOURCE, lab / SOURCE_SUMMARY
    source_summary = json.loads(summary_file.read_text())
    decks, excluded, seen = [], [], {}
    input_rows = 0
    for line in source.read_text().splitlines():
        if not line.strip():
            continue
        input_rows += 1
        row = json.loads(line)
        try:
            counts, colors = validate_source(row, catalog)
        except (ValueError, KeyError, TypeError) as exc:
            excluded.append({'source_composition_id': row.get('deck_id'), 'reason': str(exc)})
            continue
        occurrences = [{k: o[k] for k in OCCURRENCE_FIELDS if o.get(k) is not None}
                       for o in row.get('occurrences', [])]
        if not occurrences or any(not o.get('source_url') or not o.get('event_name') for o in occurrences):
            excluded.append({'source_composition_id': row.get('deck_id'),
                             'reason': 'Missing source deck or event provenance'})
            continue
        key = tuple(counts.items())
        if key in seen:
            existing = seen[key]
            existing['occurrences'].extend(occurrences)
            existing['source_composition_ids'].append(row['deck_id'])
            continue
        entry = {'counts': counts, 'colors': colors, 'occurrences': occurrences,
                 'source_composition_ids': [row['deck_id']],
                 'source_composition_sha256': row['composition_sha256']}
        seen[key] = entry
    for entry in seen.values():
        occurrences = sorted(entry['occurrences'], key=occurrence_key)
        first = occurrences[0]
        source_id = min(entry['source_composition_ids'])
        placement = first.get('placement')
        result = f' · #{placement}' if type(placement) is int and placement > 0 else ''
        label = (f"Tournament · {'/'.join(entry['colors'])} · {first.get('player') or first.get('deck_name') or source_id}"
                 f" · {first['event_name']}{result}")
        origin = {'kind': 'tournament', 'source': 'InkDecks', **first,
                  'source_composition_id': source_id,
                  'source_composition_sha256': entry['source_composition_sha256'],
                  'source_composition_ids': sorted(entry['source_composition_ids']),
                  'occurrence_count': len(occurrences), 'occurrences': occurrences,
                  'provenance': 'Collected event-linked third-party deck pages; public source results are attributed to InkDecks.',
                  'result_note': 'Source tournament placing, not a neural-bot win rate.'}
        decks.append({'id': 'tournament:inkdecks:' + source_id, 'label': label,
                      'colors': entry['colors'],
                      'cards': [{'id': cid, 'count': n} for cid, n in entry['counts'].items()],
                      'origin': origin})
    decks.sort(key=lambda d: (*occurrence_key(d['origin']), d['id']))
    if not decks:
        raise ValueError('No compatible tournament decks available')
    archive_compositions = source_summary['unique_source_compositions']
    archive_over60 = source_summary['over_60_source_compositions_preserved']
    summary = {'available_decks': len(decks), 'available_occurrences': sum(d['origin']['occurrence_count'] for d in decks),
               'by_pair': dict(sorted(Counter('/'.join(d['colors']) for d in decks).items())),
               'exact60_export_rows': input_rows, 'rejected_export_rows': len(excluded),
               'collected_source_pages': source_summary['source_complete_checkpoint_records'],
               'archive_unique_compositions': archive_compositions,
               'archive_over60_compositions': archive_over60,
               'archive_quarantined_compositions': source_summary['quarantined_compositions'],
               'archive_compositions_not_in_exact60_export': archive_compositions - input_rows,
               'restriction': 'The current table requires exactly 60 cards. Over-60 source lists are preserved unchanged in the archive; they are never trimmed.',
               'quarantine_overlap_note': 'Some quarantined source compositions also exceed 60; category counts overlap.'}
    return {'schema': SCHEMA, 'note': NOTE, 'role': 'human_requested_local_exhibitions_only',
            'catalog_sha256': catalog.catalog['catalog_sha256'],
            'default_deck': decks[0]['id'],
            'sort': 'Documented source placement ascending, event date descending, source URL; unplaced lists last. Not a bot ranking.',
            'sources': {str(SOURCE): digest(source), str(SOURCE_SUMMARY): digest(summary_file)},
            'summary': summary, 'excluded_export_rows': excluded, 'decks': decks}


def main():
    bank = build_bank()
    path = ROOT / OUTPUT
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(bank, ensure_ascii=False, separators=(',', ':')) + '\n')
    temp.replace(path)
    print(json.dumps({**bank['summary'], 'bytes': path.stat().st_size, 'default': bank['default_deck']}))


if __name__ == '__main__':
    main()
