"""Artifact-only selection contract tests. No model inference or game play."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('argon_select_candidate', HERE / 'select_candidate.py')
S = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(S)


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + '\n')


def jsonlines(path, values):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(v, sort_keys=True) + '\n' for v in values))


def digest_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Fixture:
    def __init__(self, root, kinds=('proof', 'verified_teacher')):
        self.root = Path(root).resolve()
        self.binary = self.root / 'bin/chain_repair_probe'
        self.fit_binary = self.root / 'bin/chain_full_policy_fit'
        for p, data in ((self.binary, b'fixed probe runtime'), (self.fit_binary, b'fixed fitter runtime')):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        self.encoder = self.root / 'assets/encoder.json'
        write(self.encoder, {'schema': 'fixture'})
        self.g8 = self.model('g8', 135, b'fixture original G8')
        self.initial = self.model('init', 188, b'fixture migrated initialization')
        self.snapshots = {32: self.model('step0032', 188, b'fixture step32'),
                          64: self.model('step0064', 188, b'fixture step64')}
        self.g8id = S.model_identity(self.g8, self.encoder)
        self.initialid = S.model_identity(self.initial, self.encoder)
        self.original = self.root / 'original'
        write(self.original / 'run.json', {'training_data': True, 'policy_updates': 0})
        write(self.original / 'summary.json', {'valid': True})
        self.original_identity = {'directory': str(self.original),
                                  'run_sha256': S.sha(self.original / 'run.json'),
                                  'summary_sha256': S.sha(self.original / 'summary.json'),
                                  'game_files': []}
        games = [g for g in range(1000) if S.mix64(g // 2) % 5 == 0]
        self.cases = []
        for i, kind in enumerate(kinds):
            game, ply = games[i], 17 + i
            self.cases.append({'format': 'lorcana-repair-development-case/1',
                               'case_id': f'case-{i}', 'game': game, 'ply': ply,
                               'kind': kind, 'validation': True, 'mover': 0,
                               'ink_pair': 'Amber/Amethyst',
                               'case_seed': S.seed_for(game, ply),
                               'record_payload_sha256': digest_text(f'V6 case {i}'),
                               'source_cnr_payload_sha256': digest_text(f'old case {i}'),
                               'legal_index': [0, 1, 2],
                               'acceptable_rows': [0, 2] if kind == 'proof' else [0],
                               'compared_rows': None if kind == 'proof' else [0, 1]})
        self.data = self.root / 'data'
        self.labels = self.data / 'labels.jsonl'
        jsonlines(self.labels, self.cases)
        self.cnr = self.data / 'obs.cnr'
        self.cnr.write_bytes(b'fixture canonical CNR payloads')
        self.tasks = self.data / 'tasks.jsonl'
        self.tasks.write_text('fixture immutable task schedule\n')
        self.native_initial = {**S.probe_model(self.initialid), 'net': str(self.initial)}
        write(self.data / 'run.json', {'format': 'lorcana-full-policy-data/1', 'complete': True,
                                      'training_data': True, 'actor_initialization': self.native_initial,
                                      'source_original': self.original_identity})
        write(self.data / 'summary.json', {'format': 'lorcana-full-policy-data/1', 'complete': True, 'valid': True})
        self.case_path = self.root / 'inputs/development-cases.jsonl'
        jsonlines(self.case_path, self.cases)
        self.case_manifest = {'format': 'lorcana-repair-development-cases/1',
                              'complete': True, 'case_seed': S.CASE_SEED,
                              'case_file': str(self.case_path),
                              'case_file_sha256': S.sha(self.case_path),
                              'cases': len(self.cases), 'labels_file': str(self.labels),
                              'labels_file_sha256': S.sha(self.labels),
                              'source_run': str(self.data / 'run.json'),
                              'source_run_sha256': S.sha(self.data / 'run.json'),
                              'original_source': self.original_identity,
                              'actor_initialization': self.native_initial,
                              'checkpoint': {**S.probe_model(self.g8id), 'net': str(self.g8)},
                              'deck_mutations': False, 'deck_search': False, 'promotion': False}
        write(str(self.case_path) + '.manifest.json', self.case_manifest)
        self.protocol = self.root / 'SELECTION.md'
        self.protocol.write_text('Fixed synthetic selection protocol fixture.\n')
        self.source_v6 = self.root / 'source-v6'
        write(self.source_v6 / 'run.json', {'format': 'lorcana-cardnet-repair-data/1'})
        write(self.source_v6 / 'summary.json', {'record_files': [{'path': str(self.cnr), 'sha256': S.sha(self.cnr), 'records': len(self.cases)}],
                                               'labels_file': {'path': str(self.labels), 'sha256': S.sha(self.labels)}})
        source = {'source_data': {'directory': str(self.source_v6),
                                  'run_sha256': S.sha(self.source_v6 / 'run.json'),
                                  'summary_sha256': S.sha(self.source_v6 / 'summary.json'),
                                  'labels_sha256': S.sha(self.labels)}, 'shard_inputs': [],
                  'directory': str(self.data),
                  'run_sha256': S.sha(self.data / 'run.json'),
                  'summary_sha256': S.sha(self.data / 'summary.json'),
                  'tasks': str(self.tasks), 'tasks_sha256': S.sha(self.tasks),
                  'labels_file': {'path': str(self.labels), 'sha256': S.sha(self.labels), 'records': len(self.cases)},
                  'record_files': [{'path': str(self.cnr), 'sha256': S.sha(self.cnr), 'records': len(self.cases)}],
                  'source_original': self.original_identity}
        weights = []
        snapshots = []
        for step, path in self.snapshots.items():
            identity = S.model_identity(path, self.encoder)
            w = {'path': str(path), 'header_sha256': identity['net_sha256'],
                 'bin_sha256': identity['bin_sha256'], 'step': step}
            weights.append(w)
            snapshots.append({'step': step, 'admissible': True, 'weights': w,
                              'validation': {'full_teacher': {'records': 10, 'kl_from_initial_v6': 2., 'fit_target_ce': .3, 'row_max_agreement': .5}, 'proof': {'records': 0}}})
        recipe = {'move_contract': 'role-participants/6', 'steps_maximum': 1024,
                  'batch': 128, 'learning_rate': .0001, 'threads': 2,
                  'checkpoints': S.CHECKPOINTS, 'deck_mutations': False, 'deck_search': False,
                  'preservation_rule': {'baseline_kl_diagnostic_only': True, 'stop_at_first_kl_breach': False,
                                        'raw_top1_retention_stops_training': False},
                  'source': source,
                  'initialization': {'path': str(self.initial),
                                     'header_sha256': self.initialid['net_sha256'],
                                     'bin_sha256': self.initialid['bin_sha256']}}
        self.fit_native = self.root / 'outputs/fit-001'
        self.fit_result = self.fit_native / 'result.json'
        write(self.fit_result, {'format': 'lorcana-full-policy-actor-fit/1', 'implementation_version': 1,
                                'complete': True, 'promotion': False, 'automatic_long_run': False,
                                'recipe': recipe, 'snapshots': snapshots,
                                'admissible_snapshots': weights, 'optimizer_steps': 64,
                                'frozen_value_head_unchanged': True,
                                'training_draws_total': 8192,
                                'training_draws_by_kind': {'full_teacher': 4096, 'proof': 4096}})
        fit_argv = [str(self.fit_binary), '--init', str(self.initial), '--source', str(self.data),
                    '--labels', str(self.labels), '--out', str(self.fit_native), '--max-steps', '1024', '--seed', '98320000000', '--threads', '2', '--max-seconds', '1600']
        pins = [self.case_path, Path(str(self.case_path) + '.manifest.json'), Path(S.__file__),
                self.protocol, self.initial, self.initial.with_suffix('.bin'), self.encoder,
                self.data / 'run.json', self.data / 'summary.json', self.source_v6 / 'run.json', self.source_v6 / 'summary.json', self.tasks, self.cnr, self.labels]
        self.fit_wrapper = self.wrap('fit-001-check', fit_argv, pins)
        self.probe_dirs = {}
        self.probe_native = {}
        self.probe_dirs['g8'] = self.make_probe('g8', self.g8, pair_selected=1, pair_probability=.4, proof_original=1)
        self.probe_dirs['init'] = self.make_probe('init', self.initial, pair_selected=1, pair_probability=.45, proof_original=1)
        self.probe_dirs[32] = self.make_probe('step0032', self.snapshots[32], pair_selected=0, pair_probability=.6, proof_original=2)
        self.probe_dirs[64] = self.make_probe('step0064', self.snapshots[64], pair_selected=0, pair_probability=.7, proof_original=0)
        self.args = SimpleNamespace(fit_result=self.fit_result, fit_wrapper=self.fit_wrapper,
                                    cases=self.case_path, g8_probe=[self.probe_dirs['g8']],
                                    initial_probe=[self.probe_dirs['init']],
                                    snapshot_probe=[self.probe_dirs[32], self.probe_dirs[64]],
                                    encoder=self.encoder, probe_binary=self.binary, protocol=self.protocol,
                                    run_root=self.root, out=self.root / 'analysis/selected-candidate.json')

    def model(self, name, width, contents):
        path = self.root / 'assets' / name / 'net.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        binary = path.with_suffix('.bin')
        binary.write_bytes(contents)
        write(path, {'bin': 'net.bin', 'bin_sha256': S.sha(binary), 'graph_sha256': 'fixture-graph',
                     'config': {'n_move': width}, 'move_contract': 'role-participants/6' if width == 188 else None})
        return path

    def wrap(self, name, argv, pins):
        folder = self.root / 'outputs' / name
        folder.mkdir(parents=True, exist_ok=True)
        command = {'format': 'lorcana-argon-native-command/1', 'stage': name,
                   'argv': argv, 'input_hashes': {str(Path(p).resolve()): S.sha(p)
                                                for p in [Path(argv[0]), *pins]},
                   'deck_mutations': False, 'deck_search': False, 'promote': False,
                   'automatic_long_run': False}
        command_path = self.root / 'commands' / (name + '.json')
        write(command_path, command)
        write(folder / 'result.json', {'format': 'lorcana-argon-native-stage/1', 'complete': True,
                                      'command': str(command_path), 'command_sha256': S.sha(command_path),
                                      'binary_sha256': S.sha(argv[0]), 'stage': name,
                                      'deck_mutations': False, 'deck_search': False,
                                      'promotion': False, 'automatic_long_run': False})
        return folder

    def refresh_command(self, wrapper, command):
        result = S.load(wrapper / 'result.json')
        path = Path(result['command'])
        write(path, command)
        result['command_sha256'] = S.sha(path)
        write(wrapper / 'result.json', result)

    def make_probe(self, name, model, pair_selected, pair_probability, proof_original):
        native = self.root / 'outputs' / ('probe-' + name + '-00')
        self.probe_native[name] = native
        identity = {'candidate': S.probe_model(S.model_identity(model, self.encoder)),
                    'g8': S.probe_model(self.g8id), 'initialization': S.probe_model(self.initialid),
                    'case_file_sha256': S.sha(self.case_path),
                    'case_manifest_sha256': S.sha(str(self.case_path) + '.manifest.json'),
                    'original_source_run_sha256': self.original_identity['run_sha256'],
                    'original_source_summary_sha256': self.original_identity['summary_sha256'],
                    'shard_index': 0, 'shards': 1, 'settings': copy.deepcopy(S.SETTINGS),
                    'engine': {'commit': 'fixture-commit', 'dirty': True, 'rustc': 'fixture-rustc',
                               'profile': 'release', 'crate': 'lorcana-planner fixture'}}
        write(native / 'run.json', {'format': 'lorcana-repair-development-probe/1',
                                    'identity': identity, 'expected_cases': len(self.cases),
                                    'selection_development': True, 'training_started': False,
                                    'deck_mutations': False, 'deck_search': False,
                                    'promotion': False, 'automatic_long_run': False})
        write(native / 'summary.json', {'format': 'lorcana-repair-development-probe/1',
                                        'identity': identity, 'complete': True, 'valid': True,
                                        'errors': 0, 'replay_failures': 0,
                                        'expected_cases': len(self.cases), 'completed_cases': len(self.cases),
                                        'deck_mutations': False, 'deck_search': False,
                                        'promotion': False, 'automatic_long_run': False})
        result = []
        for c in self.cases:
            proof = c['kind'] == 'proof'
            selected = (proof_original if proof_original in (0, 2) else 0) if proof else pair_selected
            original = proof_original if proof else pair_selected
            accepted = c['acceptable_rows']
            score = int(selected in accepted) if proof else 1 if selected == 0 else -1 if selected == 1 else 0
            before = int(original in accepted) if proof else score
            raw = ({'certified_set_probability_mass': .6} if proof else
                   {'preferred_pair_conditional_probability': pair_probability,
                    'preferred_pair_logodds': math.log(pair_probability) - math.log(1 - pair_probability),
                    'preferred_pair_order': 1.0 if pair_probability > .5 else .5 if pair_probability == .5 else 0.0,
                    'preferred_probability': pair_probability, 'other_pair_probability': 1 - pair_probability})
            row = {k: c[k] for k in ('case_id', 'game', 'ply', 'kind', 'ink_pair', 'case_seed',
                                    'record_payload_sha256', 'source_cnr_payload_sha256')}
            row.update({'format': 'lorcana-repair-development-probe/1', 'legal': 3,
                        'selected_legal_index': selected, 'unguarded_legal_index': original,
                        'acceptable_legal_indices': accepted, 'compared_rows': c['compared_rows'],
                        'score': score, 'unguarded_score': before,
                        'outside_pair_untested_neutral': not proof and selected == 2,
                        'unguarded_outside_pair_untested_neutral': not proof and original == 2,
                        'canonical_raw': raw, 'live_raw': raw,
                        'gameplay_strength_claim': False,
                        'guard': {'original_pick': original, 'selected_pick': selected,
                                  'winning_indices': [0, 2]} if proof else None})
            result.append(row)
        jsonlines(native / 'cases.jsonl', result)
        argv = [str(self.binary), '--cases', str(self.case_path), '--original-source', str(self.original),
                '--net', str(model), '--g8', str(self.g8), '--encoder', str(self.encoder), '--out', str(native)]
        pins = [self.case_path, Path(str(self.case_path) + '.manifest.json'), model, model.with_suffix('.bin'),
                self.g8, self.g8.with_suffix('.bin'), self.initial, self.initial.with_suffix('.bin'), self.encoder]
        return self.wrap('probe-' + name + '-00-check', argv, pins)


class SelectionContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(Path(self.tmp.name))
        patch = mock.patch.object(S, 'G8_BIN_SHA256', self.f.g8id['bin_sha256'])
        patch.start()
        self.addCleanup(patch.stop)

    def run_selection(self):
        with mock.patch.object(S, 'R1', self.f.root), mock.patch.object(S, 'FIXED_CASE_SHA', S.sha(self.f.case_path)), mock.patch.object(S, 'FIXED_MANIFEST_SHA', S.sha(str(self.f.case_path)+'.manifest.json')):
            return S.select(self.f.args)

    def test_selects_by_pair_score_then_probability_not_loss(self):
        result = self.run_selection()
        self.assertEqual(result['status'], 'selected')
        self.assertEqual(result['selected_step'], 64)
        self.assertEqual(result['candidate'], S.model_identity(self.f.snapshots[64], self.f.encoder))
        self.assertFalse(result['fresh_gate_started'])
        self.assertFalse(result['gameplay_strength_claim'])
        self.assertTrue(result['decision_before_fresh_gate'])

    def test_tie_uses_earliest_step(self):
        self.f.make_probe('step0064', self.f.snapshots[64], 0, .6, 0)
        self.assertEqual(self.run_selection()['selected_step'], 32)

    def test_no_eligible_snapshot_reports_no_candidate_with_evidence(self):
        for step in (32, 64):
            self.f.make_probe(f'step{step:04}', self.f.snapshots[step], 1, .45, 1)
        result = self.run_selection()
        self.assertEqual(result['status'], 'no_candidate')
        self.assertIsNone(result['candidate'])
        self.assertEqual(len(result['candidates']), 2)
        self.assertTrue(all(not c['eligibility']['eligible'] for c in result['candidates']))

    def test_all_admissible_snapshots_must_have_complete_probes(self):
        self.f.args.snapshot_probe = [self.f.probe_dirs[32]]
        with self.assertRaisesRegex(ValueError, 'every admissible'):
            self.run_selection()

    def test_missing_or_duplicate_case_is_rejected(self):
        native = self.f.probe_native['step0032']
        values = S.rows(native / 'cases.jsonl')
        jsonlines(native / 'cases.jsonl', [values[0], values[0]])
        with self.assertRaisesRegex(ValueError, 'duplicate/extra'):
            self.run_selection()

    def test_claimed_score_cannot_override_actual_selected_action(self):
        native = self.f.probe_native['step0032']
        values = S.rows(native / 'cases.jsonl')
        values[1]['score'] = -1
        jsonlines(native / 'cases.jsonl', values)
        with self.assertRaisesRegex(ValueError, 'score does not match'):
            self.run_selection()

    def test_guard_trace_must_follow_preserve_existing_winner_rule(self):
        native = self.f.probe_native['step0032']
        values = S.rows(native / 'cases.jsonl')
        values[0]['selected_legal_index'] = 0
        values[0]['guard']['selected_pick'] = 0
        jsonlines(native / 'cases.jsonl', values)
        with self.assertRaisesRegex(ValueError, 'guard selection differs'):
            self.run_selection()

    def test_raw_pair_logodds_are_checked_against_probabilities(self):
        native = self.f.probe_native['step0032']
        values = S.rows(native / 'cases.jsonl')
        values[1]['canonical_raw']['preferred_pair_logodds'] += .1
        jsonlines(native / 'cases.jsonl', values)
        with self.assertRaisesRegex(ValueError, 'log-odds diagnostic differs'):
            self.run_selection()

    def test_guarded_proof_drop_is_ineligible_even_with_pair_improvement(self):
        candidate, g8, initial = self.groups_for_policy()
        candidate['rows']['proof']['score'] = 0
        result = S.eligibility(candidate, g8, initial,
                               {'proof': {'kind': 'proof'}, 'pair': {'kind': 'verified_teacher'}})
        self.assertFalse(result['eligible'])
        self.assertIn('proof', result['guarded_proof_drop_case_ids'])

    def groups_for_policy(self):
        def group(bin_id, pair_score, probability, proof_raw):
            return {'identity': {'bin_sha256': bin_id},
                    'rows': {'proof': {'score': 1}, 'pair': {'score': pair_score}},
                    'metrics': {'pair_cases': 1, 'proof_cases': 1,
                                'guarded_pair_score_sum': pair_score,
                                'pair_conditional_probability_mean': probability,
                                'unguarded_proof_score_sum': proof_raw}}
        return group('candidate', 1, .8, 1), group('G8', 0, .5, 0), group('init', 0, .6, 0)

    def test_controls_cannot_be_selected_as_trained_candidates(self):
        candidate, g8, initial = self.groups_for_policy()
        candidate['identity'] = initial['identity'].copy()
        result = S.eligibility(candidate, g8, initial,
                               {'proof': {'kind': 'proof'}, 'pair': {'kind': 'verified_teacher'}})
        self.assertFalse(result['eligible'])

    def test_candidate_pair_score_must_match_both_controls(self):
        candidate, g8, initial = self.groups_for_policy()
        initial['metrics']['guarded_pair_score_sum'] = 2
        result = S.eligibility(candidate, g8, initial,
                               {'proof': {'kind': 'proof'}, 'pair': {'kind': 'verified_teacher'}})
        self.assertFalse(result['eligible'])
        self.assertTrue(any('migrated initialization' in r for r in result['reasons']))

    def test_empty_pair_cohort_is_valid_but_proof_only_cannot_qualify(self):
        f = Fixture(Path(self.tmp.name) / 'proof-only', kinds=('proof',))
        with mock.patch.object(S, 'G8_BIN_SHA256', f.g8id['bin_sha256']), mock.patch.object(S, 'R1', f.root), mock.patch.object(S, 'FIXED_CASE_SHA', S.sha(f.case_path)), mock.patch.object(S, 'FIXED_MANIFEST_SHA', S.sha(str(f.case_path)+'.manifest.json')):
            result = S.select(f.args)
        self.assertEqual(result['status'], 'no_candidate')
        self.assertIsNone(result['candidate'])

    def test_equal_pair_score_cannot_qualify_despite_raw_or_proof_gain(self):
        candidate, g8, initial = self.groups_for_policy()
        candidate['metrics']['guarded_pair_score_sum'] = 0
        result = S.eligibility(candidate, g8, initial, {'proof': {'kind': 'proof'}, 'pair': {'kind': 'verified_teacher'}})
        self.assertFalse(result['eligible'])
        self.assertTrue(any('strictly exceed' in r for r in result['reasons']))

    def test_changed_runtime_or_engine_is_rejected(self):
        native = self.f.probe_native['step0032']
        for filename in ('run.json', 'summary.json'):
            data = S.load(native / filename)
            data['identity']['engine']['commit'] = 'different-runtime'
            write(native / filename, data)
        with self.assertRaisesRegex(ValueError, 'different runtime/source/RNG'):
            self.run_selection()

    def test_changed_case_seed_is_rejected(self):
        native = self.f.probe_native['step0032']
        values = S.rows(native / 'cases.jsonl')
        values[0]['case_seed'] += 1
        jsonlines(native / 'cases.jsonl', values)
        with self.assertRaisesRegex(ValueError, 'case identity differs: case_seed'):
            self.run_selection()

    def test_changed_snapshot_weights_fail_closed(self):
        self.f.snapshots[32].with_suffix('.bin').write_bytes(b'not archived weights')
        with self.assertRaisesRegex(ValueError, 'sidecar differs'):
            self.run_selection()

    def test_baseline_kl_is_diagnostic_and_all_finite_archives_are_admissible(self):
        fit = S.load(self.f.fit_result)
        fit['snapshots'][0]['validation']['full_teacher']['kl_from_initial_v6'] = 100.
        write(self.f.fit_result, fit)
        self.assertEqual(self.run_selection()['status'], 'selected')
        self.f.args.out = self.f.root / 'analysis/negative-archive-selection.json'
        fit['snapshots'][0]['admissible'] = False
        write(self.f.fit_result, fit)
        with self.assertRaisesRegex(ValueError, 'all finite full-policy archives'):
            self.run_selection()

    def test_selection_criteria_and_cases_must_be_pinned_through_fit(self):
        result = S.load(self.f.fit_wrapper / 'result.json')
        command = S.load(result['command'])
        command['input_hashes'].pop(str(self.f.protocol))
        self.f.refresh_command(self.f.fit_wrapper, command)
        with self.assertRaisesRegex(ValueError, 'criteria were not pinned'):
            self.run_selection()

    def test_changed_training_labels_invalidate_selection(self):
        with self.f.labels.open('a') as f:
            f.write('\n')
        with self.assertRaisesRegex(ValueError, 'development labels changed'):
            self.run_selection()

    def test_existing_fresh_gate_prevents_retrospective_selection(self):
        write(self.f.root / 'analysis/gate-score.json', {'passed': True})
        with self.assertRaisesRegex(ValueError, 'fresh gate results already exist'):
            self.run_selection()

    def test_existing_selection_is_not_overwritten(self):
        self.f.args.out.parent.mkdir(parents=True, exist_ok=True)
        self.f.args.out.write_text('old decision\n')
        with self.assertRaisesRegex(ValueError, 'refuse to overwrite'):
            self.run_selection()
        self.assertEqual(self.f.args.out.read_text(), 'old decision\n')


class ProductionPolicyTests(unittest.TestCase):
    def test_accepted_control_hash_and_criteria_are_fixed(self):
        self.assertEqual(S.G8_BIN_SHA256,
                         'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab')
        self.assertEqual(S.CHECKPOINTS, [32, 64, 128, 256, 512, 1024])
        self.assertEqual(S.SETTINGS['sims'], 64)


if __name__ == '__main__':
    unittest.main()
