"""Collected-list export contracts; no gameplay or training."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from planner import ROOT
from planner.build_play_tournament_bank import (SOURCE, SOURCE_SUMMARY, build_bank,
                                               digest, occurrence_key, validate_source)
from planner.native_play import NativeCatalog


class TournamentBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = NativeCatalog()
        cls.bank = build_bank(catalog=cls.catalog)
        cls.first_source = json.loads((ROOT / SOURCE).read_text().splitlines()[0])

    def test_all_compatible_source_lists_and_occurrences_are_retained(self):
        b = self.bank
        self.assertEqual(b['schema'], 'lorcana-play-tournament-decks/1')
        self.assertEqual(len(b['decks']), 2335)
        self.assertEqual(sum(d['origin']['occurrence_count'] for d in b['decks']), 2607)
        self.assertEqual(len(b['summary']['by_pair']), 15)
        self.assertEqual(b['excluded_export_rows'], [])
        self.assertEqual(b['sources'][str(SOURCE)], digest(ROOT / SOURCE))
        self.assertEqual(b['sources'][str(SOURCE_SUMMARY)], digest(ROOT / SOURCE_SUMMARY))
        self.assertEqual(b['role'], 'human_requested_local_exhibitions_only')

    def test_all_output_decks_are_distinct_legal_exact60_core_lists(self):
        signatures, ids = set(), set()
        for d in self.bank['decks']:
            counts = {c['id']: c['count'] for c in d['cards']}
            self.assertEqual(sum(counts.values()), 60)
            self.assertEqual(len(counts), len(d['cards']))
            self.assertTrue(all(type(n) is int and 1 <= n <= 4 for n in counts.values()))
            identities = Counter()
            colors = set()
            for cid, n in counts.items():
                card = self.catalog.cards[cid]
                identities[card.get('deck_building_id') or card['label']] += n
                colors.update(card['colors'])
            self.assertLessEqual(max(identities.values()), 4)
            self.assertLessEqual(len(colors), 2)
            self.assertEqual(set(d['colors']), colors)
            signature = tuple(sorted(counts.items()))
            self.assertNotIn(signature, signatures)
            self.assertNotIn(d['id'], ids)
            self.assertTrue(d['id'].startswith('tournament:inkdecks:'))
            signatures.add(signature); ids.add(d['id'])

    def test_public_provenance_is_attributed_and_missing_results_stay_missing(self):
        missing = 0
        for d in self.bank['decks']:
            origin = d['origin']
            self.assertEqual(origin['kind'], 'tournament')
            self.assertEqual(origin['source'], 'InkDecks')
            self.assertNotIn('score', origin)
            self.assertNotIn('rank', origin)
            self.assertEqual(origin['occurrence_count'], len(origin['occurrences']))
            self.assertTrue(origin['source_url'].startswith('https://inkdecks.com/'))
            for occurrence in origin['occurrences']:
                self.assertTrue(occurrence['event_name'])
                self.assertNotIn('raw_file', occurrence)
                if 'placement' not in occurrence:
                    missing += 1
        self.assertEqual(missing, 430)
        default = self.bank['decks'][0]
        self.assertEqual(self.bank['default_deck'], default['id'])
        self.assertEqual(default['origin']['placement'], 1)
        self.assertEqual(default['origin']['event_date'], '2026-11-22')
        self.assertLess(occurrence_key({'placement': 1}), occurrence_key({'placement': None}))
        self.assertLess(occurrence_key({'placement': 3}), occurrence_key({'placement': True}))

    def test_invalid_card_counts_copies_or_colors_are_never_silently_changed(self):
        for kind in ('unknown', 'copies', 'total', 'colors'):
            row = deepcopy(self.first_source)
            if kind == 'unknown': row['cards'][0]['pinned_pool_label'] = 'Not a card'
            elif kind == 'copies': row['cards'][0]['quantity'] = 5
            elif kind == 'total': row['cards'][0]['quantity'] = 3
            else: row['validation']['inks'] = ['Ruby']
            with self.assertRaises(ValueError):
                validate_source(row, self.catalog)

    def test_composition_duplicates_merge_provenance_without_losing_occurrences(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / SOURCE
            source.parent.mkdir(parents=True)
            one = deepcopy(self.first_source)
            two = deepcopy(one)
            two['deck_id'] = 'another-source-composition'
            two['occurrences'][0]['source_url'] = 'https://inkdecks.com/another-event-list'
            source.write_text('\n'.join(json.dumps(d) for d in (one, two)) + '\n')
            (root / SOURCE_SUMMARY).write_bytes((ROOT / SOURCE_SUMMARY).read_bytes())
            b = build_bank(root, self.catalog)
            self.assertEqual(len(b['decks']), 1)
            self.assertEqual(b['decks'][0]['origin']['occurrence_count'], 2)
            self.assertEqual(len(b['decks'][0]['origin']['source_composition_ids']), 2)
            self.assertEqual(len({o['source_url'] for o in b['decks'][0]['origin']['occurrences']}), 2)


if __name__ == '__main__':
    unittest.main()
