import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import development_eval as D


class DevelopmentEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.result = self.root / 'result.json'
        self.fit = self.root / 'fit.json'
        self.fit.write_text('{}')
        self.identity = {'net_file': '/fixture/net.json', 'bin_sha256': 'weights'}
        self.report = dict(format=D.FORMAT, complete=True, valid=True, identity=self.identity,
                           candidate=self.identity, errors=0, unfinished=0, missing=0,
                           replay_failures=0, source_files=[],
                           fit_result={'path': str(self.fit), 'sha256': D.S.digest(self.fit)})

    def write(self):
        self.result.write_text(json.dumps(self.report))

    def test_wrong_model_identity_fails_before_native_read(self):
        self.report['identity'] = {'bin_sha256': 'different'}
        self.write()
        with mock.patch.object(D, '_native') as native:
            with self.assertRaisesRegex(ValueError, 'candidate identity'):
                D.read_score(self.result, self.identity, D.TASKS, D.MANIFEST)
        native.assert_not_called()

    def test_changed_source_evidence_is_rejected(self):
        self.report['source_files'] = [{'path': str(self.fit), 'sha256': 'wrong'}]
        self.write()
        with mock.patch.object(D, '_native') as native:
            with self.assertRaisesRegex(ValueError, 'source evidence changed'):
                D.read_score(self.result, self.identity, D.TASKS, D.MANIFEST)
        native.assert_not_called()

    def test_game_failure_cannot_be_relabelled_complete(self):
        self.report['replay_failures'] = 1
        self.write()
        with self.assertRaisesRegex(ValueError, 'has failures'):
            D.read_score(self.result, self.identity, D.TASKS, D.MANIFEST)

    def test_missing_cell_is_not_an_outcome_or_zero(self):
        cells = {(p, start, seat): (1., {'winner_side': 'a'})
                 for p in range(96) for start in (0, 1) for seat in (0, 1)}
        self.assertEqual(D.metrics(cells)['score'], 1.)
        cells.pop((0, 0, 0))
        with self.assertRaisesRegex(ValueError, 'all four cells'):
            D.metrics(cells)

    def test_development_statistics_never_claim_qualification(self):
        cells = {(p, start, seat): (.5, {'winner_side': None})
                 for p in range(96) for start in (0, 1) for seat in (0, 1)}
        result = D.metrics(cells)
        self.assertEqual(result['draws'], 384)
        self.assertEqual(result['score'], .5)
        self.assertNotIn('passed', result)
        self.assertNotIn('qualifies_for_collection', result)

    def test_fit_provenance_is_bound_before_native_read(self):
        self.report['fit_result']['sha256'] = 'wrong'
        self.write()
        with mock.patch.object(D, '_native') as native:
            with self.assertRaisesRegex(ValueError, 'fit provenance changed'):
                D.read_score(self.result, self.identity, D.TASKS, D.MANIFEST)
        native.assert_not_called()

    def test_reported_score_cannot_override_recomputed_games(self):
        tasks, manifest = self.root / 'tasks', self.root / 'manifest'
        tasks.write_text('fixed tasks')
        manifest.write_text('fixed manifest')
        computed = dict(games=384, deal_clusters=96, score=.5)
        self.report.update(computed)
        self.report.update(score=1., baseline=self.identity,
                           source_files=D.with_evidence([], [self.fit]), runtime_sha256='runtime',
                           tasks_sha256=D.S.digest(tasks), manifest_sha256=D.S.digest(manifest),
                           native=str(self.root / 'native'))
        self.write()
        with mock.patch.object(D, 'admitted_candidate', return_value=(self.identity, None, 'init')), \
             mock.patch.object(D, '_native', return_value=({}, computed, {'binary_sha256': 'runtime'}, [])) as native, \
             mock.patch.object(D.S, 'model_identity', return_value=self.identity):
            with self.assertRaisesRegex(ValueError, 'scalar/outcome counts differ'):
                D.read_score(self.result, self.identity, tasks, manifest)
        native.assert_called_once()


class HeadFreezeContractTests(unittest.TestCase):
    def fixture(self):
        frozen = dict(trainable_arrays=D.POLICY_ARRAYS, frozen_arrays=D.FROZEN_ARRAYS,
                      trainable_parameters=100, frozen_parameters=200,
                      baseline_frozen_sha256='a'*64, current_frozen_sha256='a'*64,
                      matches_baseline=True, hash_order=D.FREEZE_ORDER)
        return dict(trainable_arrays=D.POLICY_ARRAYS, parameter_freeze=frozen,
                    recipe=dict(parameter_freeze=dict(frozen)))

    def test_matching_complete_frozen_metadata_is_admitted(self):
        D.freeze_contract(self.fixture())

    def test_changed_nonpolicy_checksum_is_rejected(self):
        fit = self.fixture()
        fit['parameter_freeze']['current_frozen_sha256'] = 'b'*64
        with self.assertRaisesRegex(ValueError, 'frozen-array hash/count'):
            D.freeze_contract(fit)

    def test_adding_a_trainable_encoder_array_is_rejected(self):
        fit = self.fixture()
        fit['trainable_arrays'] = D.POLICY_ARRAYS + ['we']
        with self.assertRaisesRegex(ValueError, 'frozen-array hash/count'):
            D.freeze_contract(fit)
