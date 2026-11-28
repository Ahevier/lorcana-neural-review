"""Keep the public top ten faithful to common-field development evidence."""
from collections import Counter
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from planner import ROOT
from planner.build_play_deck_bank import SOURCE_RUN, build_bank, composition, validate_counts
from planner.native_play import NativeCatalog


class PlayDeckBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = NativeCatalog()
        cls.bank = build_bank(catalog=cls.catalog)

    def copied_source(self, temp):
        base = Path(temp)
        run = Path('planner/runs') / SOURCE_RUN
        paths = [run / 'protocol.json', run / 'assets/judge-air/net-008.json',
                 run / 'assets/judge-air/net-008.bin']
        paths += [run / 'lane/air' / name for name in
                  ('decks.json', 'status.json', 'comparisons.jsonl', 'manifest.json')]
        for rel in paths:
            dest = base / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dest)
        return base, base / run

    def test_ten_distinct_legal_evolved_decks_with_consistent_evidence(self):
        decks = self.bank['decks']
        self.assertEqual(len(decks), 10)
        self.assertEqual([d['origin']['rank'] for d in decks], list(range(1, 11)))
        self.assertEqual(self.bank['default_deck'], decks[0]['id'])
        seen, opponents = set(), None
        for deck in decks:
            counts = {c['id']: c['count'] for c in deck['cards']}
            validate_counts(counts, '/'.join(deck['colors']), self.catalog)
            key = composition(counts, self.catalog)
            self.assertNotIn(key, seen)
            seen.add(key)
            origin = deck['origin']
            self.assertTrue(origin['parents'])
            self.assertTrue(origin['seed_ancestors'])
            self.assertEqual(origin['round'], 12)
            self.assertEqual(origin['judge'], 'Air G8')
            self.assertEqual(origin['games'], 96)
            self.assertEqual(origin['recorded_engine_errors'], 0)
            self.assertAlmostEqual((origin['wins'] + .5 * origin['draws']) / 96, origin['score'])
            self.assertEqual(sum(origin['composition']['ink_curve'].values()), 60)
            opponents = origin['opponents'] if opponents is None else opponents
            self.assertEqual(origin['opponents'], opponents)
            self.assertEqual(len(opponents), 6)
        self.assertEqual([d['origin']['score'] for d in decks],
                         sorted([d['origin']['score'] for d in decks], reverse=True))

    def test_native_loader_preserves_playable_lists_and_rank_metrics(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'bank.json'
            path.write_text(json.dumps(self.bank))
            loaded = self.catalog.discovery(path)
        self.assertEqual(len(loaded), 10)
        for original, row in zip(self.bank['decks'], loaded):
            self.assertEqual(original['id'], row['id'])
            self.assertEqual(original['cards'], row['cards'])
            for key in ('rank', 'score', 'games', 'judge', 'ranking_scope', 'composition'):
                self.assertEqual(original['origin'][key], row['origin'][key])

    def test_final_test_files_cannot_change_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            base, run = self.copied_source(temp)
            # Deliberately contradictory final-test results must never choose the play bank.
            final = run / 'lane/air/final.json'
            final.write_text(json.dumps({'results': [{'deck_id': 'air-D00001', 'score': 1.0}],
                                         'status': 'not-a-valid-final-output'}))
            exported = build_bank(base, self.catalog)
            self.assertEqual(exported, self.bank)
            final.write_text('unreadable final data must not matter')
            self.assertEqual(build_bank(base, self.catalog), self.bank)

    def test_changed_judge_weights_are_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            base, run = self.copied_source(temp)
            weights = run / 'assets/judge-air/net-008.bin'
            weights.chmod(weights.stat().st_mode | 0o200)
            with weights.open('ab') as stream:
                stream.write(b'changed')
            with self.assertRaisesRegex(ValueError, 'checkpoint changed'):
                build_bank(base, self.catalog)

    def test_different_development_fields_cannot_be_mixed(self):
        with tempfile.TemporaryDirectory() as temp:
            base, run = self.copied_source(temp)
            path = run / 'lane/air/comparisons.jsonl'
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            affected = self.bank['decks'][1]['origin']['development_match_ids'][0]
            next(row for row in rows if row['id'] == affected)['opponent_id'] = 'different-field'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            with self.assertRaisesRegex(ValueError, 'opponent fields'):
                build_bank(base, self.catalog)


if __name__ == '__main__':
    unittest.main()
