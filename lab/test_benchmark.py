from copy import deepcopy
import hashlib
import json
import unittest

import lab
from benchmark import evaluate, inspect_references, overlap
from engine import Engine
from rules_catalog import compile_catalog
from search import evolve, implementation_hashes


class BenchmarkChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = compile_catalog()
        cls.engine = Engine(cls.catalog)
        cls.references = json.loads((lab.ROOT / 'evaluation/current-core.json').read_text())
        cls.protocol = json.loads((lab.ROOT / 'evaluation/protocol.json').read_text())
        # An empty result is enough to exercise readiness; no match data invented.
        cls.search_run = {'seed': 20261114, 'population': 4, 'generations': 1,
                   'games_per_pair_per_starting_seat': 1, 'decks': [],
                   'catalog_sha256': cls.catalog['catalog_sha256'],
                   'implementation_sha256': implementation_hashes(),
                   'input_sources': ['executable-graph.jsonld']}
        cls.search_run['run_sha256'] = hashlib.sha256(json.dumps(cls.search_run, sort_keys=True).encode()).hexdigest()

    def test_references_have_sixty_copies_and_names_exist(self):
        reports = inspect_references(self.catalog, self.references)
        self.assertEqual([r['total_copies'] for r in reports], [60, 60, 60])
        self.assertTrue(all(not r['unknown_names'] and not r['count_errors'] for r in reports))

    def test_partial_support_cannot_pass_meta_benchmark(self):
        result = evaluate(self.engine, self.search_run, self.references, self.protocol)
        self.assertEqual(result['status'], 'NOT_READY')
        self.assertFalse(result['meta_discovery_passed'])
        self.assertNotIn('match_games', result)

    def test_conflicting_legality_is_reported_not_silently_fixed(self):
        resolved=self.catalog['resolved_legality_conflicts']['Strike a Good Match']
        self.assertEqual(resolved['upstream_conflict']['allowedUntilDate'],'2025-09-05')
        self.assertEqual(resolved['official_evidence']['rotation_state'],'CoreConstructed')
        self.assertIn('Strike a Good Match',resolved['official_evidence']['official_record'])
        self.assertNotIn('Strike a Good Match',self.catalog['legality_conflicts'])
        conflicted=deepcopy(self.catalog)
        conflicted['legality_conflicts']['Strike a Good Match']={'unresolved':True}
        report = inspect_references(conflicted, self.references)[1]
        self.assertIn('Strike a Good Match', report['ineligible_or_unresolved_names'])
        self.assertNotIn('Strike a Good Match', report['unknown_names'])

    def test_copy_overlap_accounts_for_multiplicity(self):
        self.assertEqual(overlap(['a'] * 4 + ['b'] * 2, ['a'] * 2 + ['c'] * 4), 2 / 6)
        self.assertEqual(overlap([], []), 0)

    def test_tampered_training_result_is_rejected(self):
        run = deepcopy(self.search_run)
        run['seed'] += 1
        report = evaluate(self.engine, run, self.references, self.protocol)
        self.assertIn('Training run checksum mismatch.', report['blockers'])

    def test_changed_implementation_is_rejected(self):
        run = deepcopy(self.search_run)
        run['implementation_sha256'] = {}
        report = evaluate(self.engine, run, self.references, self.protocol)
        self.assertIn('Training implementation differs from evaluation implementation.', report['blockers'])

    def test_training_and_evaluation_seed_overlap_is_rejected(self):
        run = deepcopy(self.search_run)
        run['seed'] = self.protocol['performance']['seed_base']
        report = evaluate(self.engine, run, self.references, self.protocol)
        self.assertIn('Training and evaluation shuffle seeds overlap.', report['blockers'])

    def test_training_function_has_no_reference_input(self):
        import inspect
        source = inspect.getsource(evolve)
        self.assertNotIn('open(', source)
        self.assertNotIn('read_text(', source)
        self.assertNotIn('benchmark', source)
        self.assertNotIn('references', inspect.signature(evolve).parameters)


if __name__ == '__main__':
    unittest.main()
