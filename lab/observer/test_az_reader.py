import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from observer import az_reader as az


class AlphaZeroReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs/az-test'
        self.folder.mkdir(parents=True)
        self.config = {'gens': 3, 'games': 100, 'sims': 256, 'fast_sims': 64, 'full_prob': .25,
                       'h1': 256, 'h2': 128, 'p': 64, 'eval_every': 2, 'eval_pairs': 10,
                       'monitor_v4': ['/never/read/net', '/never/read/encoder']}
        self.write('loop/loop.json', self.config)
        self.write('loop/nets/net-000.json', {'format': 'lorcana-az-net/1', 'dim': 1000, 'h1': 256,
            'h2': 128, 'p': 64, 'move_dim': 295, 'card_dim': 134})

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, relative, data, raw=False):
        p = self.folder / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if raw else json.dumps(data))

    def generation(self, g):
        return {'gen': g, 'selfplay': {'format': 'lorcana-az-selfplay-summary/1', 'games': 100,
                'completed': 98, 'errors': 1, 'draws': 0, 'ply_limit': 1,
                'decisions_recorded': 2000, 'wall_seconds': 12, 'verify_failed': 0},
                'training': {'steps': 20, 'seconds': 2, 'validation_start': {'value_loss': 1},
                    'validation_end': {'value_loss': .8, 'policy_loss': 1.5, 'top1_agree': .4}},
                'eval': [{'opponent': 'v4', 'games': 40, 'score': .35, 'bootstrap': [.2, .5]}],
                'seconds': 15}

    def test_running_progress_has_no_inferred_process_liveness(self):
        row = self.generation(0)
        self.write('loop/gens.jsonl', json.dumps(row) + '\n', raw=True)
        self.write('loop/gen-000/selfplay/summary.json', row['selfplay'])
        self.write('loop/gen-001/selfplay.log', '  30/100 games  [80000 games/hour]\n', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['run']['status'], 'incomplete')
        self.assertNotIn('process', d['run'])
        p = d['run']['progress']
        self.assertEqual(p['generations_completed'], 1)
        self.assertEqual(p['selfplay_games_completed'], 100)
        self.assertEqual(p['selfplay_games_observed'], 130)
        self.assertEqual(p['current_step'], 'selfplay')
        self.assertEqual(d['az']['architecture']['input_dim'], 1000)
        self.assertEqual(d['az']['architecture']['hidden_layers'], [256, 128])

    def test_complete_requires_all_planned_generations_not_stale_results(self):
        self.write('results.json', {'primary': 'LEARNS'})
        self.write('loop/gens.jsonl', '\n'.join(json.dumps(self.generation(g)) for g in range(2)) + '\n', raw=True)
        self.assertEqual(az.az_detail(self.root, self.folder)['run']['status'], 'incomplete')
        self.write('loop/gens.jsonl', '\n'.join(json.dumps(self.generation(g)) for g in range(3)) + '\n', raw=True)
        pending = az.az_detail(self.root, self.folder)
        self.assertEqual(pending['run']['status'], 'incomplete')
        self.assertTrue(pending['az']['loop_completed'])
        self.assertEqual(pending['az']['current_step']['phase'], 'final_evaluation')
        self.write('results.json', {'primary': 'LEARNS'})
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['run']['status'], 'completed')
        self.assertEqual(d['run']['progress']['selfplay_games_completed'], 300)

    def test_partial_journal_and_log_do_not_invent_completed_generation(self):
        self.write('loop/gens.jsonl', json.dumps(self.generation(0)) + '\n{"gen":1,', raw=True)
        self.write('loop/gen-001/selfplay/summary.json', self.generation(1)['selfplay'])
        self.write('loop/gen-001/train.log', 'step 12/20: value 0.33 policy 1.44 (target entropy 1.2)\n', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['run']['progress']['generations_completed'], 1)
        self.assertEqual(d['run']['progress']['selfplay_games_completed'], 200)
        self.assertEqual(d['az']['current_step']['phase'], 'training')
        self.assertEqual(d['az']['current_step']['completed'], 12)
        self.assertTrue(any('partial' in s for s in d['warnings']))

    def test_monitoring_and_final_results_never_become_training_rows(self):
        self.write('loop/gens.jsonl', json.dumps(self.generation(0)) + '\n', raw=True)
        self.write('results.json', {'primary': 'LEARNS', 'confirm': {
            'net-001__vs__standin': {'games': 80, 'score': .65, 'bootstrap': [.55, .75]}}})
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(len(d['training']), 1)
        self.assertTrue(all(r['phase'] == 'training' and 'opponent' not in r and 'eval' not in r for r in d['training']))
        self.assertEqual({r['phase'] for r in d['curves']}, {'monitoring', 'held_out'})
        self.assertEqual([r['score'] for r in d['curves'] if r['phase'] == 'monitoring'], [.35])

    def test_no_monitoring_configuration_does_not_fabricate_curve(self):
        self.config['eval_every'] = 0
        self.write('loop/loop.json', self.config)
        self.write('loop/gen-000/selfplay.log', '1/100 games\n', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertFalse(d['capabilities']['learning_curves'])
        self.assertEqual(d['curves'], [])

    def test_v4_finished_monitor_summary_visible_before_journal_append(self):
        self.write('loop/eval/monitor-net-000__vs__v4/summary.json', {
            'format': 'lorcana-rust-eval-summary/1', 'games': 40, 'a_score': .3, 'wins': {'a': 12, 'b': 28}})
        d = az.az_detail(self.root, self.folder)
        row = d['az']['evaluations'][0]
        self.assertEqual((row['opponent'], row['phase'], row['score']), ('v4', 'monitoring', .3))
        self.assertEqual((row['wins'], row['losses']), (12, 28))
        self.assertIsNone(row['interval'])

    def test_symlink_and_oversized_inputs_are_confined(self):
        outside = self.root / 'outside.json'
        outside.write_text(json.dumps(self.generation(0)['selfplay']))
        path = self.folder / 'loop/gen-000/selfplay/summary.json'
        path.parent.mkdir(parents=True)
        path.symlink_to(outside)
        self.write('loop/gens.jsonl', '{}\n', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['run']['progress']['selfplay_games_completed'], 0)
        self.assertTrue(any('unsafe' in s for s in d['warnings']))
        with patch.object(az, 'MAX_JSON', 8):
            d = az.az_detail(self.root, self.folder)
            self.assertTrue(any('oversized' in s for s in d['warnings']))

    def test_run_directory_and_schema_detection(self):
        self.assertTrue(az.is_az_run(self.folder))
        alien = self.root / 'az-outside'
        (alien / 'loop').mkdir(parents=True)
        (alien / 'loop/loop.json').write_text('{}')
        with self.assertRaises(ValueError):
            az.az_detail(self.root, alien)
        link = self.folder.parent / 'az-link'
        link.symlink_to(self.folder)
        self.assertFalse(az.is_az_run(link))

    def test_actual_sample_decks_are_not_ranked_or_deck_search(self):
        ids = [f'card:{i}' for i in range(15) for _ in range(4)]
        names = [f'Card {i}' for i in range(15) for _ in range(4)]
        task = {'pair': 42, 'decks': [names, names], 'deck_ids_python': [ids, ids]}
        self.write('loop/gen-000/tasks.jsonl', json.dumps(task) + '\n' + '{partial', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(len(d['decks']), 2)
        self.assertEqual(sum(c['count'] for c in d['decks'][0]['cards']), 60)
        self.assertEqual(d['decks'][0]['cards'][0]['id'], 'card:0')
        self.assertEqual(d['decks'][0]['status'], 'sample_only')
        self.assertIsNone(d['decks'][0]['score'])
        self.assertTrue(d['capabilities']['deck_compositions'])
        self.assertFalse(d['run']['deck_search'])
        self.assertFalse(d['capabilities']['deck_evolution'])

    def test_final_evaluation_log_progress_stays_outside_training(self):
        self.write('loop/gens.jsonl', '\n'.join(json.dumps(self.generation(g)) for g in range(3)) + '\n', raw=True)
        self.write('final/net-003-s64__vs__v4.log', '400/8064 games  [60000 games/hour]\n', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['run']['status'], 'incomplete')
        self.assertEqual(d['az']['current_step']['phase'], 'final_evaluation')
        self.assertEqual(d['az']['current_step']['completed'], 400)
        self.assertEqual(d['run']['progress']['selfplay_games_completed'], 300)
        self.assertEqual(len(d['training']), 3)

    def final_stage(self, container, number, previous, source, explicit=None):
        report = {'validity': {'no replay failure': True, 'engine errors at most 1%': True},
                  'primary': 'BEATS V4', 'secondary': 'BEATS V4', 'progress': 'NOT DISTINGUISHABLE',
                  'results': {}}
        if explicit is not None:
            report['final'] = explicit
        for test_id, sims, opponent, score in [('primary', 64, 'v4', .55),
            ('secondary', 256, 'v4', .6), ('progress', 64, f'net-{previous:03d}', 409/799)]:
            raw = {'games': 800, 'wins': 409, 'losses': 390, 'unfinished': 1,
                   'score': score, 'bootstrap': [.48, .54] if test_id == 'progress' else [.53, .57]}
            report['results'][test_id] = raw
            name = f'net-{number:03d}' + (f'-s{sims}' if opponent == 'v4' else '') + '__vs__' + opponent
            self.write(f'{container}/{name}/run.json', {'settings': {'az': {'sims': sims}}})
        self.write(source, report)

    def test_final_stages_keep_checkpoint_budget_scope_and_opponents(self):
        self.config['gens'] = 76
        self.write('loop/loop.json', self.config)
        self.write('loop/gens.jsonl', '\n'.join(json.dumps(self.generation(g)) for g in range(76)) + '\n', raw=True)
        self.write('README.md', 'The benchmark uses 8 held-out decks.', raw=True)
        self.final_stage('final', 48, 12, 'results.json')
        self.final_stage('cont', 76, 48, 'cont/results.json', explicit='076')
        d = az.az_detail(self.root, self.folder)
        rows = d['az']['final_tests']
        self.assertEqual(len(rows), 6)
        self.assertEqual(len({r['id'] for r in rows}), 6)
        self.assertEqual({r['generation'] for r in rows if r['source'] == 'results.json'}, {48})
        self.assertEqual({r['generation'] for r in rows if r['source'] == 'cont/results.json'}, {76})
        benchmarks = d['az']['benchmarks']
        self.assertEqual({(r['generation'], r['simulations']) for r in benchmarks}, {(48,64), (48,256), (76,64), (76,256)})
        self.assertTrue(all(r['opponent'] == 'v4' and r['scope_decks'] == 8 and r['benchmark_reused'] for r in benchmarks))
        self.assertTrue(all(r['phase'] == 'held_out' and r['verdict'] == 'BEATS V4' for r in benchmarks))
        progress = d['az']['progress_tests']
        self.assertEqual({(r['generation'],r['opponent']) for r in progress}, {(48,'net-012'),(76,'net-048')})
        self.assertTrue(all(r['phase'] == 'evaluation' and r['scope'] == 'fresh_random_decks' for r in progress))
        self.assertTrue(all(r['unfinished'] == 1 and r['score_denominator'] == 799 for r in progress))
        self.assertFalse(any('opponent' in r for r in d['training']))

    def test_partial_new_stage_does_not_hide_previous_final_results(self):
        self.final_stage('final', 48, 12, 'results.json')
        self.write('cont/results.json', '{"final":"076",', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(len(d['az']['final_tests']), 3)
        self.assertEqual({r['generation'] for r in d['az']['final_tests']}, {48})
        self.assertTrue(any('partial' in s and 'cont/results' in s for s in d['warnings']))

    def test_missing_final_identity_is_unknown_not_latest_training_generation(self):
        self.write('loop/gens.jsonl', json.dumps(self.generation(0)) + '\n', raw=True)
        self.write('results.json', {'results': {'primary': {'games': 40, 'score': .6}}, 'primary': 'BEATS V4'})
        d = az.az_detail(self.root, self.folder)
        row = d['az']['final_tests'][0]
        self.assertIsNone(row['generation'])
        self.assertIsNone(row['checkpoint'])
        self.assertTrue(any('identity is missing' in s for s in d['warnings']))

    def test_timecheck_remains_checkpoint48_estimate_not_checkpoint76_result(self):
        self.write('README.md', '8 held-out decks', raw=True)
        self.final_stage('cont', 76, 48, 'cont/results.json', explicit='076')
        timecheck = {'chosen_sims': 24, 'chosen_time_ratio': 1.057, 'time_matched': True,
            'equal_time': 'LEVEL WITH V4 AT EQUAL TIME', 'validity': {'no replay failure': True},
            'time_seconds_per_game_per_side': {'v4': .036, 'net-048 s24': .038},
            'results': {'T1 net-048 s24 vs v4': {'games': 8064, 'score': .499, 'bootstrap': [.489,.510]},
                        'T2 net-048 s64 vs v4 3 samples': {'games': 8064, 'score': .541, 'bootstrap': [.531,.551]}}}
        self.write('timecheck/results.json', timecheck)
        os.utime(self.folder/'timecheck/results.json', (2000000000,2000000000))
        d = az.az_detail(self.root, self.folder)
        t = d['az']['timecheck']
        self.assertEqual(t['checkpoint'], 'net-048')
        self.assertEqual(t['chosen_sims'], 24)
        self.assertEqual(t['time_method'], 'estimated aggregate worker-time')
        self.assertEqual({(r['generation'],r['simulations'],r['opponent_samples']) for r in t['rows']}, {(48,24,1),(48,64,3)})
        self.assertEqual({r['generation'] for r in d['az']['benchmarks']}, {76})
        self.assertNotIn('cpu_ratio', d['az']['benchmarks'][0])
        self.assertTrue(d['run']['updated_at'].startswith('2033-05-18'))

    def published_match(self, name, candidate, opponent, generation=8):
        self.write('tests/' + name + '/run.json', {
            'settings': {'az': {'sims': 64}}, 'sides': {
                'a': {'name': candidate, 'redeal': 'known', 'mulligan': 'value', 'scorer': {
                    'moves': 2, 'net_file': f'/planner/runs/az-test/loop/nets/net-{generation:03d}.json'}},
                'b': {'name': opponent, 'redeal': 'known', 'scorer': {
                    'net_file': '/planner/runs/az-upstream/loop/nets/net-024.json'}}}})
        self.write('tests/' + name + '/summary.json', {
            'games': 8000, 'wins': {'a': 4400, 'b': 3600}, 'a_score': .55,
            'errors': 0, 'unfinished': 0})
        return {'match': name, 'kind': 'progress', 'point': .55, 'interval95': [.53, .57],
                'finished_games': 8000, 'pairs': 2000, 'verdict': 'STRONGER',
                'validity': {'games': 8000, 'errors': 0, 'unfinished': 0, 'replay_failed': 0, 'ok': True}}

    def test_v3_promotions_are_selection_gates_and_preserve_upstream_identity(self):
        name = 'P1-v3-net-008__vs__net-024'
        raw = self.published_match(name, 'v3-net-008', 'net-024')
        self.write('tests/' + name + '.result.json', raw)
        d = az.az_detail(self.root, self.folder)
        row = d['az']['promotions'][0]
        self.assertEqual((row['checkpoint'], row['opponent'], row['generation']), ('v3-net-008', 'net-024', 8))
        self.assertEqual((row['phase'], row['measurement_kind'], row['selection_used']), ('training_gate', 'promotion', True))
        self.assertEqual(row['opponent_identity']['run_id'], 'az-upstream')
        self.assertEqual(row['candidate_identity']['move_feature_version'], 2)
        self.assertEqual(row['score_denominator'], 8000)
        self.assertEqual((row['wins'], row['losses']), (4400, 3600))
        self.assertTrue(row['passed_gate'])
        self.assertIsNone(row['promoted'])
        self.assertEqual(d['champions'], [])
        self.assertEqual(d['training'], [])

    def test_recorded_champion_is_not_the_latest_net_or_merely_a_gate_result(self):
        name = 'P1-v3-net-008__vs__net-024'
        raw = self.published_match(name, 'v3-net-008', 'net-024')
        self.write('tests/' + name + '.result.json', raw)
        self.write('champion.json', {'name': 'v3-net-008', 'net': '/never/read/champion.json',
                                    'stopped_because': 'plateau after second segment', 'progress_tests': [raw]})
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['az']['champion']['name'], 'v3-net-008')
        self.assertEqual(d['champions'][0]['checkpoint'], 'v3-net-008')
        self.assertTrue(d['az']['promotions'][0]['promoted'])
        self.assertTrue(d['capabilities']['champions'])
        self.assertEqual(d['run']['progress']['latest_checkpoint'], 'net-000')

    def test_v2_nested_scores_and_benchmark_keep_different_scopes(self):
        progress_name, benchmark_name = 'P-net-024__vs__A2', 'S-net-024__vs__v4'
        p = self.published_match(progress_name, 'net-024', 'A2', generation=24)
        s = self.published_match(benchmark_name, 'net-024', 'v4', generation=24)
        p['point'], p['interval95'] = [.55], [[.53, .57]]
        self.write('README.md', 'The benchmark uses 8 held-out decks.', raw=True)
        self.write('results.json', {'primary': p, 'secondary': s})
        d = az.az_detail(self.root, self.folder)
        rows = {r['test_id']: r for r in d['az']['final_tests']}
        self.assertEqual(rows['primary']['score'], .55)
        self.assertEqual(rows['primary']['interval'], [.53, .57])
        self.assertEqual(rows['primary']['phase'], 'evaluation')
        self.assertEqual(rows['primary']['scope'], 'fresh_random_decks')
        self.assertFalse(rows['primary']['selection_used'])
        self.assertEqual(rows['secondary']['phase'], 'held_out')
        self.assertEqual(rows['secondary']['scope_decks'], 8)
        self.assertTrue(rows['secondary']['benchmark_reused'])

    def test_published_v2_match_logs_are_not_treated_as_pending_tests(self):
        name = 'P-net-024__vs__A2'
        raw = self.published_match(name, 'net-024', 'A2', generation=24)
        self.write('loop/gens.jsonl', '\n'.join(json.dumps(self.generation(g)) for g in range(3)) + '\n', raw=True)
        self.write('tests/' + name + '.log', '8000/8000 games\n', raw=True)
        self.write('results.json', {'primary': raw})
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['run']['status'], 'completed')
        self.assertEqual(d['az']['current_step']['phase'], 'finished')

    def test_training_data_provenance_is_not_an_invented_intermediate_model_origin(self):
        self.config['init'] = '/planner/runs/az-test/start/A2-widened.json'
        self.write('loop/loop.json', self.config)
        self.write('loop/nets/net-000.json', {'format': 'lorcana-az-net/1',
            'source': {'generation': None, 'trained_on': ['/planner/runs/older-data/loop/gen-023/selfplay']}})
        identity = az.az_detail(self.root, self.folder)['az']['source_identity']
        self.assertIsNone(identity['run_id'])
        self.assertEqual(identity['training_data_runs'], ['older-data'])

    def test_segment_progress_log_does_not_mark_new_champion_or_complete_run(self):
        self.write('loop/gens.jsonl', '\n'.join(json.dumps(self.generation(g)) for g in range(3)) + '\n', raw=True)
        self.write('tests/P1-v3-net-008__vs__net-024.log', '400/8000 games [60000 games/hour]\n', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['az']['current_step']['phase'], 'promotion_test')
        self.assertEqual(d['az']['current_step']['completed'], 400)
        self.assertEqual(d['run']['status'], 'incomplete')
        self.assertEqual(d['champions'], [])

    def test_move_version_and_initialization_lineage_do_not_offset_local_generations(self):
        self.config.update(init='/planner/runs/az-test/start/net-024.json', opening='mulligan', mulligan='value')
        self.write('loop/loop.json', self.config)
        self.write('loop/nets/net-000.json', {'format': 'lorcana-az-net/1', 'moves': 2, 'move_dim': 752,
            'source': {'generation': 24, 'trained_on': ['/planner/runs/az-upstream/loop/gen-023/selfplay']}})
        self.write('loop/gens.jsonl', json.dumps(self.generation(0)) + '\n', raw=True)
        d = az.az_detail(self.root, self.folder)
        self.assertEqual(d['az']['architecture']['move_feature_version'], 2)
        self.assertEqual(d['az']['source_identity']['run_id'], 'az-upstream')
        self.assertEqual(d['az']['source_identity']['generation'], 24)
        self.assertEqual(d['az']['history'][0]['generation'], 1)
        self.assertEqual(d['az']['config']['opening'], 'mulligan')

    def test_symlinked_promotion_record_and_champion_are_not_followed(self):
        external = self.root / 'outside-result.json'
        external.write_text(json.dumps({'name': 'outside', 'net': '/outside'}))
        (self.folder/'champion.json').symlink_to(external)
        self.write('tests/placeholder.json', {})
        (self.folder/'tests/P1-v3-net-008__vs__net-024.result.json').symlink_to(external)
        d = az.az_detail(self.root, self.folder)
        self.assertIsNone(d['az']['champion'])
        self.assertEqual(d['az']['promotions'], [])
        self.assertTrue(any('unsafe' in x for x in d['warnings']))


if __name__ == '__main__':
    unittest.main()
