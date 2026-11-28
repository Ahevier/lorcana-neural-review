"""Checks for the Rust learning pipeline's runner and statistics (planner/rust_learning.py,
planner/eval_stats.py). Fast: no Rust binary runs here, except in the opt-in end-to-end test
(PLANNER_RUST_E2E=1, a few minutes), which runs init, two rounds, eval and report on a tiny budget.

  python3 -B -m unittest planner.test_rust_learning -v
"""
import inspect
import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

from planner import ROOT
from planner import eval_stats as es
from planner import rust_learning as rl


def game(pair, a_seat, winner_side, status='completed', start=0):
    seats = ['a', 'b'] if a_seat == 0 else ['b', 'a']
    winner = seats.index(winner_side) if winner_side else None
    return {'format': es.FORMAT, 'game': pair * 4 + start * 2 + a_seat, 'pair': pair, 'start': start, 'a_seat': a_seat,
            'status': status, 'winner': winner, 'winner_side': winner_side, 'starting_player': start}


class Stats(unittest.TestCase):
    def test_wilson_known_values(self):
        lo, hi = es.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=4)
        self.assertAlmostEqual(hi, 0.5962, places=4)
        self.assertEqual(es.wilson(0, 0)[0] != es.wilson(0, 0)[0], True)      # nan without games

    def test_draws_count_half_and_errors_are_not_scored(self):
        g = [game(1, 0, 'a'), game(1, 1, 'b'), game(2, 0, None, 'draw'), game(2, 1, None, 'error'), game(3, 0, None, 'ply_limit')]
        t = es.tally(g)
        self.assertEqual((t['wins'], t['losses'], t['draws'], t['errors'], t['unfinished'], t['scored']), (1, 1, 1, 1, 1, 3))
        self.assertAlmostEqual(t['score'], 0.5)
        self.assertEqual(es.by_deal(g), {1: [1.0, 2], 2: [0.5, 1]})

    def test_bootstrap_is_reproducible_and_brackets_the_score(self):
        rng = np.random.default_rng(1)
        table = {d: [float(rng.integers(0, 5)), 4] for d in range(60)}
        a = es.bootstrap(table, 500, seed=3)
        self.assertEqual(a, es.bootstrap(table, 500, seed=3))
        s = es.pooled(table)
        self.assertLessEqual(a[0], s)
        self.assertGreaterEqual(a[1], s)

    def test_a_comparison_against_itself_differs_by_nothing(self):
        table = {d: [float(d % 5), 4] for d in range(40)}
        d = es.paired_difference(table, table, 300, seed=1)
        self.assertEqual(d['difference'], 0.0)
        self.assertEqual(d['interval'], [0.0, 0.0])
        better = {k: [min(4.0, v[0] + 1), 4] for k, v in table.items()}
        d2 = es.paired_difference(better, table, 300, seed=1)
        self.assertGreater(d2['interval'][0], 0)

    def test_eval_folders_must_be_marked(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'eval-00.jsonl').write_text(json.dumps(game(1, 0, 'a')) + '\n')
            with self.assertRaises(ValueError):
                es.load_games(d)
            (Path(d) / es.EVAL_ONLY).write_text('x')
            self.assertEqual(len(es.load_games(d)), 1)

    def test_the_seat_check_holds_the_deck_fixed(self):
        # fixed_deals gives seat 0 the lower-index deck of a pairing. Here the deck in seat 1 of every
        # two-deck deal always wins, and on mirror deals the starter wins (seat 0 and seat 1 equally).
        # A's score by seat over all deals then shows a 50-point "seat effect" that is all deck; the
        # mirror-deal check shows none.
        tally = seat_check_tally(self)
        self.assertEqual((tally['score_from_seat_0'], tally['score_from_seat_1']), (0.25, 0.75))
        self.assertEqual(tally['mirror_games'], 32)
        self.assertEqual(tally['seat1_win_rate_mirror'], 0.5)
        self.assertEqual(tally['score'], 0.5)
        self.assertTrue(es.is_mirror({'deck_kinds': ['fixed:d0', 'fixed:d0']}))
        self.assertFalse(es.is_mirror({'deck_kinds': ['fixed:d0', 'fixed:d1']}))
        self.assertFalse(es.is_mirror({}), 'a record that names no decks is not counted as a mirror')

    def test_the_calibration_line_names_the_mirror_seat_check(self):
        tally = seat_check_tally(self)
        P = {'name': 'x', 'disposable_test_data': True, 'created': 'now', 'build': {'engine': {'commit': '0' * 40, 'dirty': False}},
             'schema': {'id': 'c' * 64}, 'decks': {'list': [{'name': 'd0'}, {'name': 'd1'}]},
             'decision_rule': {'criteria': {}}, 'budget': {'wall_clock_seconds': 1}}
        throughput = {'selfplay_games_per_hour': [], 'eval_games_per_hour': [], 'train_seconds': [], 'round_seconds': [],
                      'ledger_seconds': 0}

        def line(cal):
            doc = {'verdict': {'verdict': 'v', 'criteria_all_hold': False, 'criteria': {}}, 'curves': [], 'training': [],
                   'calibration': cal, 'throughput': throughput, 'determinism': {}}
            return next(x for x in rl.markdown(P, 'h', doc, None).splitlines() if x.startswith('Calibration'))

        new = line(tally)
        self.assertIn('Seat check: seat 1 won 0.500 of 32 decided mirror-deal games', new)
        self.assertIn('A from seat 0 0.250, from seat 1 0.750 over all deals', new)
        self.assertIn('deck strength as much as seat', new)
        # A result written before the mirror check existed still renders.
        old = {k: v for k, v in tally.items() if k not in ('mirror_games', 'seat1_win_rate_mirror')}
        self.assertIn('Seat check: seat 1 won - of - decided mirror-deal games', line(old))


def seat_check_tally(case):
    """summarize() of 16 deals x 4 games: deals 1-8 of two decks, where seat 1's deck always wins; deals
    11-18 mirrors, where the starter wins."""
    games = []
    for pair, mirror in [(p, False) for p in range(1, 9)] + [(p, True) for p in range(11, 19)]:
        for start in (0, 1):
            for a_seat in (0, 1):
                won = start if mirror else 1
                g = game(pair, a_seat, (['a', 'b'] if a_seat == 0 else ['b', 'a'])[won], start=start)
                g['deck_ids'] = [[1, 2, 3], [1, 2, 3] if mirror else [4, 5, 6]]
                games.append(g)
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / 'eval-00.jsonl').write_text(''.join(json.dumps(g) + '\n' for g in games))
        (Path(d) / es.EVAL_ONLY).write_text('x')
        tally, _ = es.summarize(d, resamples=200, seed=1)
    case.assertEqual(tally['games'], 64)
    return tally


class Labels(unittest.TestCase):
    def test_shuffled_labels_are_a_permutation_independent_of_the_rows(self):
        rng = np.random.default_rng(0)
        y = (rng.random(5000) < 0.5).astype(np.float32)
        seat = np.tile([0, 1], 2500)
        y[seat == 1] = (rng.random(2500) < 0.7)          # seat 1 wins more often: a base rate to destroy
        y2, info = rl.shuffled_labels(y, seed=5)
        self.assertEqual(y2.sum(), y.sum(), 'the label rate is kept')
        self.assertGreater(info['rows_changed'], 1500)
        # The seat no longer predicts the label (it did before: 0.7 vs about 0.5).
        self.assertLess(abs(y2[seat == 1].mean() - y2[seat == 0].mean()), 0.05)
        np.testing.assert_array_equal(y2, rl.shuffled_labels(y, seed=5)[0])


class Seeds(unittest.TestCase):
    def test_training_and_evaluation_ranges_are_disjoint(self):
        arms = [rl.ARM_PRESETS['main'], rl.ARM_PRESETS['rep2']]
        train, ev, gate = rl.check_seeds(arms, rounds=10, deals=5000, eval_deals=2000)
        for lo, hi in train.values():
            self.assertTrue(hi <= ev[0] or lo >= ev[1])
        self.assertEqual(ev, [rl.EVAL_SEED_BASE, rl.EVAL_SEED_BASE + 2000])
        self.assertEqual(gate, {}, 'no gate deals without gating')

    def test_gate_deals_are_training_side_and_clear_of_everything_else(self):
        arms = [rl.ARM_PRESETS['main'], rl.ARM_PRESETS['rep2'], rl.ARM_PRESETS['shuffled']]
        train, ev, gate = rl.check_seeds(arms, rounds=6, deals=5000, eval_deals=1000, eval_offset=100_000, gate_deals=1000)
        self.assertEqual(ev, [rl.EVAL_SEED_BASE + 100_000, rl.EVAL_SEED_BASE + 101_000])
        self.assertEqual(set(gate), set(train), 'one gate range per seed block and round')
        spans = sorted(list(train.values()) + list(gate.values()))
        for (lo1, hi1), (lo2, hi2) in zip(spans, spans[1:]):
            self.assertLessEqual(hi1, lo2)
        for lo, hi in spans:
            self.assertTrue(hi <= ev[0] or lo >= ev[1])
            self.assertGreaterEqual(lo, rl.TRAIN_SEED_BASE, 'gate deals come from the training seeds')
        self.assertEqual(gate['block 0 round 2'][0], train['block 0 round 2'][0] + rl.GATE_OFFSET)
        b = rl.gate_block(2, 3, 1000)
        self.assertEqual(b['seed_base'] - rl.TRAIN_SEED_BASE, b['pair_base'] - rl.TRAIN_PAIR_BASE)

    def test_too_many_deals_or_rounds_are_refused(self):
        with self.assertRaises(rl.ProtocolError):
            rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=rl.ROUND + 1, eval_deals=10)
        with self.assertRaises(rl.ProtocolError):
            rl.check_seeds([rl.ARM_PRESETS['main']], rounds=rl.BLOCK // rl.ROUND, deals=10, eval_deals=10)
        with self.assertRaises(rl.ProtocolError):          # with gating, self-play deals would run into the gate deals
            rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=rl.GATE_OFFSET + 1, eval_deals=10, gate_deals=10)
        rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=rl.ROUND, eval_deals=10)   # without gating, the whole slot
        with self.assertRaises(rl.ProtocolError):          # gate deals would run into the next round
            rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=10, eval_deals=10,
                           gate_deals=rl.ROUND - rl.GATE_OFFSET + 1)
        rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=10, eval_deals=10, gate_deals=rl.ROUND - rl.GATE_OFFSET)
        # The evaluation offset keeps the evaluation deals within one block of the base: the boundary is allowed.
        _, ev, _ = rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=10, eval_deals=10, eval_offset=rl.BLOCK - 10)
        self.assertEqual(ev, [rl.EVAL_SEED_BASE + rl.BLOCK - 10, rl.EVAL_SEED_BASE + rl.BLOCK])
        with self.assertRaises(rl.ProtocolError):
            rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=10, eval_deals=10, eval_offset=rl.BLOCK - 9)
        with self.assertRaises(rl.ProtocolError):
            rl.check_seeds([rl.ARM_PRESETS['main']], rounds=2, deals=10, eval_deals=10, eval_offset=-1)

    def test_a_final_experiment_is_judged_on_fresh_evaluation_deals(self):
        with tempfile.TemporaryDirectory() as d:
            runs = Path(d)
            for name, disposable, rng in (('first', False, [3_000_000_000, 3_000_001_000]),
                                          ('a-dry-run', True, [3_000_100_000, 3_000_100_010])):
                (runs / name).mkdir()
                rl.write_json(runs / name / 'protocol.json', {'format': rl.FORMAT, 'disposable_test_data': disposable,
                                                              'seeds': {'eval': {'range': rng}}})
            (runs / 'not-an-experiment').mkdir()
            (runs / 'not-an-experiment' / 'protocol.json').write_text('{not json')
            self.assertEqual(rl.eval_range_clashes(runs, [3_000_000_500, 3_000_001_500]), {'first': [3_000_000_000, 3_000_001_000]})
            self.assertEqual(rl.eval_range_clashes(runs, [3_000_001_000, 3_000_002_000]), {}, 'adjacent ranges do not overlap')
            self.assertEqual(rl.eval_range_clashes(runs, [3_000_100_000, 3_000_101_000]), {}, 'dry runs do not count')
            self.assertEqual(rl.eval_range_clashes(runs, [3_000_000_000, 3_000_001_000], exclude=runs / 'first'), {})

    def test_a_threshold_below_one_half_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(rl.ProtocolError):
                rl.init(Path(d) / 'exp', {'decision_rule': {'threshold': 0.45}}, log=lambda s: None)

    def test_windows(self):
        self.assertEqual(rl.window_rounds('all', 3), [1, 2, 3])
        self.assertEqual(rl.window_rounds(2, 3), [2, 3])
        self.assertEqual(rl.window_rounds(5, 2), [1, 2])


class ProtocolGuards(unittest.TestCase):
    def make(self, d):
        exp = rl.Experiment(d)
        exe = Path(d) / 'fake-bin'
        exe.write_text('#!/bin/sh\n')
        P = {'format': rl.FORMAT, 'build': {'binaries': {'selfplay': {'path': str(exe), 'sha256': rl.sha256_file(exe)}}}}
        rl.write_json(exp.p('protocol.json'), P)
        h = rl.sha256_file(exp.p('protocol.json'))
        exp.p('protocol.sha256').write_text(f'{h}  protocol.json\n')
        exp.log_step({'step': 'init', 'protocol_sha256': h, 'seconds': 1})
        return exp, exe

    def test_a_changed_protocol_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            exp, _ = self.make(d)
            P, h = rl.load_protocol(exp)
            P['budget'] = {'rounds': 99}
            rl.write_json(exp.p('protocol.json'), P)
            with self.assertRaises(rl.ProtocolError):
                rl.load_protocol(exp)
            # ...even when protocol.sha256 is rewritten to match: the ledger's init line still disagrees.
            exp.p('protocol.sha256').write_text(rl.sha256_file(exp.p('protocol.json')) + '  protocol.json\n')
            with self.assertRaises(rl.ProtocolError):
                rl.load_protocol(exp)

    def test_a_changed_build_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            exp, exe = self.make(d)
            P, _ = rl.load_protocol(exp)
            rl.check_build(P)
            exe.write_text('#!/bin/sh\necho rebuilt\n')
            with self.assertRaises(rl.ProtocolError):
                rl.check_build(P)

    def test_changed_pipeline_sources_are_refused(self):
        P = {'code': {'sha256': rl.source_hashes()}}
        rl.check_sources(P)
        P['code']['sha256']['planner/valuenet.py'] = '0' * 64
        with self.assertRaises(rl.ProtocolError):
            rl.check_sources(P)

    def test_an_occupied_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'x').write_text('x')
            with self.assertRaises(rl.ProtocolError):
                rl.init(d, {})


class Decks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        E, _ = engine_and_cards()
        cls.header = {'cards': [{'id': cid, 'label': c['label']} for cid, c in E.cards.items()]}

    def test_held_out_decks_are_refused(self):
        with self.assertRaises(rl.ProtocolError):
            rl.resolve_decks('planner/data/eval-decks-8.json', None, self.header)
        held = json.loads((ROOT / 'planner/data/eval-decks-8.json').read_text())[3]['deck']
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'bank.json'
            f.write_text(json.dumps({'decks': [held]}))
            with self.assertRaises(rl.ProtocolError):
                rl.resolve_decks(str(f), None, self.header)

    def test_training_decks_resolve_to_names(self):
        decks, sha = rl.resolve_decks('planner/data/tune-decks-32.json', [0, 1], self.header)
        self.assertEqual(len(decks), 2)
        self.assertEqual(len(decks[0]['cards']), 60)
        self.assertTrue(all(isinstance(c, str) and ' ' in c for c in decks[0]['cards'][:5]))
        with self.assertRaises(rl.ProtocolError):
            rl.resolve_decks('planner/data/tune-decks-32.json', [0, 0], self.header)


class NoSelection(unittest.TestCase):
    def test_a_round_never_reads_evaluation_results(self):
        """Structural: the round code never opens the eval/ folder, the results or the report. (It reads
        the protocol's evaluation seed range, P['seeds']['eval'], only to refuse those seeds.)"""
        src = inspect.getsource(rl.run_round) + inspect.getsource(rl.round_cmd)
        for word in ('load_results', 'results.jsonl', "p('eval'", 'p("eval"', "'eval/", '"eval/', 'report',
                     'eval_stats', 'comparisons(', 'load_games', 'summary.json\')'):
            self.assertNotIn(word, src.replace("'selfplay' / 'summary.json'", ''), f'run_round mentions {word}')
        self.assertIn("forbid_seeds=[tuple(ev)]", src, 'and it refuses the evaluation seeds when it loads rows')

    def test_the_gate_never_reads_evaluation_results(self):
        """Structural: the gate plays and reads only its own round folder's gate games, dealt from the
        arm's training block (gate_block), never eval/, the results or the report."""
        src = inspect.getsource(rl.run_gate)
        for word in ('load_results', 'results.jsonl', "p('eval'", 'p("eval"', "'eval/", '"eval/', "/ 'eval'", '/ "eval"',
                     "['seeds']['eval']", '["seeds"]["eval"]', 'report', 'comparisons(', 'eval_block', 'EVAL_SEED_BASE',
                     'EVAL_PAIR_BASE'):
            self.assertNotIn(word, src, f'run_gate mentions {word}')
        self.assertIn("gate_block(arm['seed_block'], r, G['deals'])", src)
        self.assertIn("out = rd / 'gate'", src)

    def test_the_decision_rule_is_written_before_training(self):
        rule = rl.decision_rule(rl.deep_merge(rl.DEFAULTS, {}))
        self.assertEqual(set(rule['criteria']), {'C1', 'C2', 'C3', 'C4', 'C5', 'C6'})
        gated = rl.decision_rule(rl.deep_merge(rl.DEFAULTS, {'gating': {'enabled': True}}))
        self.assertIn('final champion', gated['checkpoint'])


class Gating(unittest.TestCase):
    """The champion an arm continues from, and the checkpoint the decision rule judges."""

    def make(self, d, gates):
        exp = rl.Experiment(d)
        for r, accepted in enumerate(gates, 1):
            c = exp.ckpt_dir(rl.ckpt_id('main', r))
            c.mkdir(parents=True)
            rl.write_json(c / 'checkpoint.json', {'id': rl.ckpt_id('main', r), 'gate': None if accepted is None else
                                                  {'accepted': accepted}})
        return exp

    def test_the_champion_is_the_last_accepted_checkpoint(self):
        on, off = {'gating': {'enabled': True}}, {'gating': {'enabled': False}}
        with tempfile.TemporaryDirectory() as d:
            exp = self.make(d, [False, True, False])
            self.assertEqual(rl.champion(exp, on, 'main'), 'main/ckpt-002')
            self.assertEqual(rl.champion(exp, on, 'main', upto=1), 'start')
            self.assertEqual(rl.champion(exp, on, 'main', upto=0), 'start')
            self.assertEqual(rl.champion(exp, off, 'main'), 'main/ckpt-003', 'without gating: the latest checkpoint')
            self.assertEqual(rl.champion(exp, {}, 'main'), 'main/ckpt-003', 'an older protocol has no gating')
        with tempfile.TemporaryDirectory() as d:
            exp = self.make(d, [False, False])
            self.assertEqual(rl.champion(exp, on, 'other'), 'start')
            self.assertEqual(rl.champion(exp, on, 'main'), 'start', 'nothing accepted: the start stays the champion')

    def test_a_round_follows_the_champion_or_the_latest_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            exp = self.make(d, [False, True, False])
            on = {'gating': {'enabled': True}}
            self.assertEqual(rl.round_parent(exp, on, 'main'), ('main/ckpt-002', 'main/ckpt-002'))
            latest = {'gating': {'enabled': True, 'follow': 'latest'}}
            self.assertEqual(rl.round_parent(exp, latest, 'main'), ('main/ckpt-003', 'main/ckpt-002'),
                             'follow latest: self-play and warm start from ckpt-003, the gate still plays ckpt-002')
            self.assertEqual(rl.round_parent(exp, latest, 'other'), ('start', 'start'))
            off = {'gating': {'enabled': False, 'follow': 'latest'}}
            self.assertEqual(rl.round_parent(exp, off, 'main'), ('main/ckpt-003', 'main/ckpt-003'))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(rl.ProtocolError):
                rl.init(Path(d) / 'exp', {'gating': {'enabled': True, 'follow': 'best'}}, log=lambda s: None)

    def test_the_decision_rule_judges_the_final_champion(self):
        def tally(score, lo, hi):
            return {'tally': {'score': score, 'bootstrap': [lo, hi], 'errors': 0, 'games': 400}}
        P = {'gating': {'enabled': True}, 'budget': {'rounds': 3}, 'disposable_test_data': False,
             'arms': [{'name': 'main'}], 'evaluation': {'opponents': ['start']},
             'decision_rule': {'parameters': {'threshold': 0.5, 'regression_margin': 0.05, 'max_error_rate': 0.01,
                                              'treatment_arm': 'main', 'control_arm': None, 'replicate_arms': []}}}
        res = {'start__vs__start': tally(0.5, 0.49, 0.51), 'main.ckpt-002__vs__start': tally(0.54, 0.53, 0.55),
               'main.ckpt-003__vs__start': tally(0.44, 0.43, 0.45)}
        with tempfile.TemporaryDirectory() as d:
            exp = self.make(d, [False, True, False])
            v = rl.decide(exp, P, res, lambda a, b: None)
            self.assertEqual(v['final_checkpoints'], {'main': 'main/ckpt-002'})
            self.assertTrue(v['criteria']['C1']['holds'], 'the accepted ckpt-002 is judged, not the rejected ckpt-003')
            P['gating']['enabled'] = False
            v = rl.decide(exp, P, res, lambda a, b: None)
            self.assertEqual(v['final_checkpoints'], {'main': 'main/ckpt-003'})
            self.assertFalse(v['criteria']['C1']['holds'])

    def test_an_arm_that_stayed_at_the_start_fails_outright(self):
        """Even when the start-against-start calibration happens to land above 0.5, an arm whose gate
        accepted nothing neither passes C1 (treatment) nor C6 (replicate); C3 fails with it."""
        def tally(score, lo, hi):
            return {'tally': {'score': score, 'bootstrap': [lo, hi], 'errors': 0, 'games': 400}}

        def paired(c1, c2):
            return {'difference': 0.0, 'interval': [0.01, 0.02]}     # would pass C3 if it were read
        P = {'gating': {'enabled': True}, 'budget': {'rounds': 2}, 'disposable_test_data': False,
             'arms': [{'name': 'main'}, {'name': 'rep2'}, {'name': 'shuffled'}], 'evaluation': {'opponents': ['start']},
             'decision_rule': {'parameters': {'threshold': 0.5, 'regression_margin': 0.05, 'max_error_rate': 0.01,
                                              'treatment_arm': 'main', 'control_arm': 'shuffled',
                                              'replicate_arms': ['rep2']}}}
        res = {'start__vs__start': tally(0.53, 0.51, 0.55), 'main.ckpt-002__vs__start': tally(0.6, 0.55, 0.65)}
        with tempfile.TemporaryDirectory() as d:
            exp = rl.Experiment(d)
            for arm, gates in (('main', [False, True]), ('rep2', [False, False]), ('shuffled', [False, False])):
                for r, accepted in enumerate(gates, 1):
                    c = exp.ckpt_dir(rl.ckpt_id(arm, r))
                    c.mkdir(parents=True)
                    rl.write_json(c / 'checkpoint.json', {'gate': {'accepted': accepted}})
            v = rl.decide(exp, P, res, paired)
            self.assertEqual(v['final_checkpoints'], {'main': 'main/ckpt-002', 'rep2': 'start', 'shuffled': 'start'})
            self.assertTrue(v['criteria']['C1']['holds'])
            self.assertTrue(v['criteria']['C3']['holds'], 'a control that stayed at the start is compared as start vs start')
            self.assertFalse(v['criteria']['C6']['holds'], 'a replicate that stayed at the start is not an improvement')
            self.assertIn('start', v['criteria']['C6']['value']['rep2'])
            self.assertEqual(v['verdict'], 'NOT SHOWN')
            P['decision_rule']['parameters']['treatment_arm'] = 'rep2'
            v = rl.decide(exp, P, res, paired)
            self.assertFalse(v['criteria']['C1']['holds'], 'a treatment that stayed at the start fails C1')
            self.assertFalse(v['criteria']['C3']['holds'], 'and C3')


@unittest.skipUnless(os.environ.get('PLANNER_RUST_E2E'), 'set PLANNER_RUST_E2E=1 to run the end-to-end pipeline')
class EndToEnd(unittest.TestCase):
    def test_init_round_eval_report(self):
        with tempfile.TemporaryDirectory() as d:
            exp = Path(d) / 'exp'
            cfg = {'decks': {'source': 'planner/data/tune-decks-32.json', 'indices': [0, 1]}, 'workers': 2,
                   'selfplay': {'deals_per_round': 20, 'keep_records': False}, 'evaluation': {'deals': 6, 'resamples': 200},
                   'budget': {'rounds': 2, 'wall_clock_seconds': 1800}, 'training': {'epochs': 3},
                   'search': {'width': 4, 'depth': 6}, 'arms': ['main', 'shuffled']}
            rl.init(exp, cfg, log=lambda s: None)
            rl.round_cmd(exp, log=lambda s: None)
            rl.round_cmd(exp, log=lambda s: None)
            rl.eval_cmd(exp, log=lambda s: None)
            doc = rl.report_cmd(exp, log=lambda s: None)
            self.assertTrue(doc['verdict']['verdict'].startswith('NOT INTERPRETABLE'))
            self.assertTrue((exp / 'report' / 'report.md').exists())
            sp = exp / 'arms' / 'main' / 'round-001' / 'selfplay'
            self.assertFalse(list(sp.glob('worker-*.jsonl')), 'keep_records false removes the raw records')
            self.assertTrue(json.loads((sp / 'MANIFEST.json').read_text())['records_removed'])
            ck = json.loads((exp / 'arms' / 'shuffled' / 'ckpt-002' / 'checkpoint.json').read_text())
            self.assertEqual(ck['training']['labels']['labels'], 'shuffled')
            self.assertTrue(ck['disposable_test_data'])

    def test_gated_rounds(self):
        with tempfile.TemporaryDirectory() as d:
            exp = Path(d) / 'exp'
            cfg = {'decks': {'source': 'planner/data/tune-decks-32.json', 'indices': [0, 1]}, 'workers': 2,
                   'selfplay': {'deals_per_round': 20, 'keep_records': False},
                   'evaluation': {'deals': 6, 'resamples': 200, 'seed_offset': 1000},
                   'gating': {'enabled': True, 'deals': 6}, 'budget': {'rounds': 2, 'wall_clock_seconds': 1800},
                   'training': {'epochs': 3, 'window': 'all'}, 'search': {'width': 4, 'depth': 6}, 'arms': ['main'],
                   'decision_rule': {'control_arm': None}}
            rl.init(exp, cfg, log=lambda s: None)
            P = json.loads((exp / 'protocol.json').read_text())
            self.assertEqual(P['seeds']['eval']['range'], [rl.EVAL_SEED_BASE + 1000, rl.EVAL_SEED_BASE + 1006])
            self.assertIn('block 0 round 1', P['seeds']['gate']['ranges'])
            rl.round_cmd(exp, log=lambda s: None)
            ck1 = json.loads((exp / 'arms' / 'main' / 'ckpt-001' / 'checkpoint.json').read_text())
            self.assertEqual(ck1['gate']['opponent'], 'start')
            self.assertEqual(ck1['gate']['games'], 24, 'each gate deal played 4 times')
            self.assertEqual(ck1['gate']['seeds'], P['seeds']['gate']['ranges']['block 0 round 1'])
            rl.round_cmd(exp, log=lambda s: None)
            ck2 = json.loads((exp / 'arms' / 'main' / 'ckpt-002' / 'checkpoint.json').read_text())
            first = 'main/ckpt-001' if ck1['gate']['accepted'] else 'start'
            self.assertEqual(ck2['parent']['id'], first, 'round 2 continues from the champion')
            self.assertEqual(ck2['gate']['opponent'], first)
            self.assertEqual(ck2['selfplay']['pilot'], first)
            rl.eval_cmd(exp, log=lambda s: None)
            deals = json.loads((exp / 'eval' / 'deals.json').read_text())
            self.assertEqual(deals['seed_base'], rl.EVAL_SEED_BASE + 1000)
            doc = rl.report_cmd(exp, log=lambda s: None)
            self.assertEqual(doc['verdict']['final_checkpoints']['main'], ck2['gate']['champion_after'])
            self.assertEqual(ck2['gate']['champion_after'], 'main/ckpt-002' if ck2['gate']['accepted'] else first)
            self.assertEqual(sorted({c['round'] for c in doc['champions']}), [0, 1, 2], 'a champion row for every round')
            self.assertIn('## Gate per round', (exp / 'report' / 'report.md').read_text())
            self.assertTrue((exp / 'report' / 'champions.csv').exists())

    def test_gated_rounds_that_follow_the_latest_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            exp = Path(d) / 'exp'
            cfg = {'decks': {'source': 'planner/data/tune-decks-32.json', 'indices': [0, 1]}, 'workers': 2,
                   'selfplay': {'deals_per_round': 20, 'keep_records': False},
                   'evaluation': {'deals': 6, 'resamples': 200, 'seed_offset': 2000},
                   'gating': {'enabled': True, 'deals': 6, 'follow': 'latest'},
                   'budget': {'rounds': 2, 'wall_clock_seconds': 1800}, 'training': {'epochs': 3, 'window': 'all'},
                   'search': {'width': 4, 'depth': 6}, 'arms': ['main'], 'decision_rule': {'control_arm': None}}
            rl.init(exp, cfg, log=lambda s: None)
            rl.round_cmd(exp, log=lambda s: None)
            rl.round_cmd(exp, log=lambda s: None)
            ck1 = json.loads((exp / 'arms' / 'main' / 'ckpt-001' / 'checkpoint.json').read_text())
            ck2 = json.loads((exp / 'arms' / 'main' / 'ckpt-002' / 'checkpoint.json').read_text())
            champ1 = 'main/ckpt-001' if ck1['gate']['accepted'] else 'start'
            self.assertEqual(ck2['parent']['id'], 'main/ckpt-001', 'round 2 follows ckpt-001, accepted or not')
            self.assertEqual(ck2['selfplay']['pilot'], 'main/ckpt-001')
            self.assertEqual(ck2['gate']['opponent'], champ1, 'the gate plays the champion')
            P = json.loads((exp / 'protocol.json').read_text())
            self.assertIn('latest', P['selection'])


if __name__ == '__main__':
    unittest.main()
