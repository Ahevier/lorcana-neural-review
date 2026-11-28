"""The feature schema is mandatory: every Python rejection path (planner/feature_schema.py).

  python3 -B -m unittest planner.test_feature_schema -v

Missing and mismatched schemas for: schema files themselves, models (pilot3, check_model, the npz's
own id, an old <model>.vocab.json), training folders (valuenet), self-play folders (selfplay.py),
Rust record conversion (rust_selfplay_data), and the Rust exports (weights, encoder). The known
answers are the ones crates/planner/src/schema.rs pins, so both languages hash the same bytes.
"""
import base64
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from planner import ROOT
from planner import feature_schema as fs
from planner.feature_schema import Schema, SchemaError

V4 = ROOT / 'planner/runs/night-20261117/v4/model.npz'
V4_SCHEMA = 'c0f664345fa4dbb4c6bc46ec1573f33df029275b3587a0fe7d813bf2d2fade7a'


def rust_encoder_file():
    for p in (ROOT / 'engine-rs/crates/planner/data/encoder-v4.json',
              ROOT / 'worktrees/planner-v4/crates/planner/data/encoder-v4.json',
              ROOT.parent / 'planner-v4/crates/planner/data/encoder-v4.json'):
        if p.exists():
            return p
    return None


class KnownAnswers(unittest.TestCase):
    def test_ids_match_the_rust_side(self):
        self.assertEqual(fs.schema_id(0, []), '6852c2fe9f4c323304ba02b6b1a0823103b3e8c69351656d6433c62d3ce57bf9')
        self.assertEqual(fs.schema_id(2, ['a', 'b']), 'f3eedaed48ef23c2db0052d82c97f6de0c80509a5893b8742ec816fafdb82b62')
        bs = chr(92)
        odd = ['a', chr(0xE9), '"q"', 'tab' + chr(9), chr(0x1F600), chr(0x7F), 'back' + bs + 'slash', 'nl' + chr(10), chr(1)]
        self.assertTrue(all(b < 128 for b in fs.canonical(len(odd), odd)), 'canonical JSON is ASCII only')
        self.assertEqual(fs.schema_id(len(odd), odd), 'd8559ce02454750b7aa3b9b93129ba31003825dda74cee41acc2851cfa11370a')

    def test_v4s_schema(self):
        s = fs.model_schema(V4)
        self.assertEqual(s.id, V4_SCHEMA)
        self.assertEqual(s.dim, 732)
        enc = rust_encoder_file()
        if enc is None:
            self.skipTest('no Rust worktree next to this lab')
        h = json.loads(enc.read_text())
        self.assertEqual(h['schema_id'], V4_SCHEMA, 'the Rust encoder file carries v4\'s schema id')
        self.assertEqual(fs.schema_id(h['dim'], h['names']), V4_SCHEMA)
        net = enc.with_name('v4-net.json')
        self.assertEqual(json.loads(net.read_text())['schema_id'], V4_SCHEMA, 'and so does the Rust network file')


class SchemaFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.s = Schema(['x', 'y', 'z'], None, 'test features')

    def tearDown(self):
        self.tmp.cleanup()

    def bad(self, change):
        d = self.s.as_dict()
        change(d)
        p = self.dir / 's.json'
        p.write_text(json.dumps(d))
        with self.assertRaises(SchemaError):
            fs.read(p)

    def test_round_trip(self):
        fs.write(self.dir / 's.json', self.s)
        self.assertEqual(fs.read(self.dir / 's.json').id, self.s.id)

    def test_missing_file(self):
        with self.assertRaises(SchemaError):
            fs.read(self.dir / 'nothing.json')

    def test_every_damage_is_refused(self):
        self.bad(lambda d: d.update(format='lorcana-feature-schema/0'))
        self.bad(lambda d: d.update(dim=4))
        self.bad(lambda d: d.update(names=['x', 'x', 'z'], schema_id=fs.schema_id(3, ['x', 'x', 'z'])))
        self.bad(lambda d: d.update(schema_id='0' * 64))
        self.bad(lambda d: d.pop('schema_id'))
        self.bad(lambda d: d['names'].reverse())          # same names, other order: other id

    def test_a_vocab_must_give_exactly_the_names(self):
        v4 = fs.model_schema(V4)
        d = v4.as_dict()
        d['names'][100], d['names'][101] = d['names'][101], d['names'][100]
        d['schema_id'] = fs.schema_id(len(d['names']), d['names'])
        p = self.dir / 'v.json'
        p.write_text(json.dumps(d))
        with self.assertRaises(SchemaError):
            fs.read(p)
        d = v4.as_dict()
        del d['vocab']['ops']
        p.write_text(json.dumps(d))
        with self.assertRaises(SchemaError):
            fs.read(p)

    def test_write_refuses_another_schema(self):
        fs.write(self.dir / 's.json', self.s)
        with self.assertRaises(SchemaError):
            fs.write(self.dir / 's.json', Schema(['x', 'y'], None, 'test'))


class Models(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from planner.encode import Encoder
        from planner.match import engine_and_cards
        cls.E, _ = engine_and_cards()
        cls.enc = Encoder(cls.E)

    def setUp(self):
        from planner.valuenet import Net
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / 'm.npz')
        self.net = Net([self.enc.dim, 4, 1], seed=1)
        self.net.mean = np.zeros(self.enc.dim, dtype=np.float32)
        self.net.std = np.ones(self.enc.dim, dtype=np.float32)

    def tearDown(self):
        self.tmp.cleanup()

    def pilot(self):
        from planner.pilot3 import ValuePlannerPilot
        return ValuePlannerPilot(self.E, [], 0, self.path)

    def test_a_model_without_a_schema_is_refused(self):
        self.net.save(self.path)
        with self.assertRaises(SchemaError):
            self.pilot()
        with self.assertRaises(SchemaError):
            fs.model_schema(self.path)

    def test_a_schema_of_another_width_is_refused(self):
        self.net.save(self.path)
        fs.save_model_schema(self.path, Schema(self.enc.names[:-1], None, 'short'))
        with self.assertRaises(SchemaError):
            self.pilot()
        with self.assertRaises(SchemaError):
            fs.check_model(self.path, self.enc.dim)

    def test_the_npz_naming_another_schema_is_refused(self):
        self.net.save(self.path, extra={'schema_id': 'f' * 64})
        fs.save_model_schema(self.path, Schema.from_vocab(self.enc.vocab))
        with self.assertRaises(SchemaError):
            self.pilot()

    def test_a_schema_without_vocabulary_cannot_drive_the_encoder(self):
        self.net.save(self.path)
        fs.save_model_schema(self.path, Schema(self.enc.names, None, 'names only'))
        with self.assertRaises(SchemaError):
            self.pilot()

    def test_an_old_vocab_file_that_disagrees_is_refused(self):
        self.net.save(self.path)
        fs.save_model_schema(self.path, Schema.from_vocab(self.enc.vocab))
        order = self.enc.vocab.as_dict()
        order['ops'][0], order['ops'][1] = order['ops'][1], order['ops'][0]
        fs.legacy_vocab_path(self.path).write_text(json.dumps(order))
        with self.assertRaises(SchemaError):
            self.pilot()
        fs.legacy_vocab_path(self.path).write_text(json.dumps(self.enc.vocab.as_dict()))
        self.assertEqual(self.pilot().schema.id, Schema.from_vocab(self.enc.vocab).id)

    def test_v4_loads_with_its_schema(self):
        from planner.pilot3 import ValuePlannerPilot
        p = ValuePlannerPilot(self.E, [], 0, V4)
        self.assertEqual(p.schema.id, V4_SCHEMA)
        self.assertEqual(p.enc.names, fs.model_schema(V4).names)

    def test_rust_exports_refuse_a_model_without_a_schema(self):
        from planner.rust_weights_export import export
        self.net.save(self.path)
        out = Path(self.tmp.name) / 'net'
        with self.assertRaises(SchemaError):
            export(self.path, out, log=lambda s: None)
        self.assertFalse(out.with_suffix('.json').exists(), 'nothing written')
        fs.save_model_schema(self.path, Schema.from_vocab(self.enc.vocab))
        meta = export(self.path, out, log=lambda s: None)
        self.assertEqual(meta['schema_id'], Schema.from_vocab(self.enc.vocab).id)
        self.assertEqual(json.loads(out.with_suffix('.json').read_text())['schema_id'], meta['schema_id'])

    def test_encoder_export_refuses_a_model_without_a_schema(self):
        from planner.rust_encoder_export import build
        self.net.save(self.path)
        with self.assertRaises(SystemExit):
            build(Path(self.path))


def rows_folder(folder, dim, schema=None, games=((7, 0, 0, 1001), (7, 1, 1, 1001)), seed_shift=0):
    """A data folder like planner/selfplay.py's: rows-000.npz, games.jsonl and (if given) schema.json."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(len(str(folder)))
    X, y, game = [], [], []
    with open(folder / 'games.jsonl', 'w') as f:
        for pair, start, winner, seed in games:
            gid = pair * 2 + start
            f.write(json.dumps({'pair': pair, 'start': start, 'seed': seed + seed_shift, 'winner': winner,
                                'pilots': ['p', 'p'], 'status': 'completed'}) + '\n')
            for seat in (0, 1, 0, 1):
                X.append(rng.normal(0, 1, dim).astype(np.float32))
                y.append(int(seat == winner))
                game.append(gid)
    n = len(y)
    np.savez_compressed(folder / 'rows-000.npz', X=np.asarray(X), y=np.asarray(y, dtype=np.int8),
                        old=np.zeros((n, 9), np.float32), ended=np.ones(n, np.int8), game=np.asarray(game, np.int64))
    if schema is not None:
        fs.save_data_schema(folder, schema)
    return folder


class TrainingFolders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.s5 = Schema([f'f{i}' for i in range(5)], None, 'test')

    def tearDown(self):
        self.tmp.cleanup()

    def test_rows_without_a_schema_are_refused(self):
        from planner import valuenet
        f = rows_folder(self.dir / 'a', 5)
        with self.assertRaises(SchemaError):
            valuenet.load(f)
        with self.assertRaises(SchemaError):
            valuenet.load_many([f])

    def test_folders_of_two_schemas_are_refused(self):
        from planner import valuenet
        a = rows_folder(self.dir / 'a', 5, self.s5)
        b = rows_folder(self.dir / 'b', 5, Schema([f'g{i}' for i in range(5)], None, 'test'), games=((8, 0, 1, 1002),))
        with self.assertRaises(SchemaError):
            valuenet.load_many([a, b])
        arrays, schema = valuenet.load_many_with_schema([a])
        self.assertEqual(schema.id, self.s5.id)
        self.assertEqual(arrays[0].shape[1], 5)

    def test_rows_wider_than_their_schema_are_refused(self):
        from planner import valuenet
        f = rows_folder(self.dir / 'a', 6, self.s5)
        with self.assertRaises(SchemaError):
            valuenet.load(f)

    def test_an_evaluation_folder_is_refused(self):
        from planner import valuenet
        f = rows_folder(self.dir / 'a', 5, self.s5)
        (f / valuenet.EVAL_ONLY).write_text('evaluation')
        with self.assertRaises(valuenet.EvalDataError):
            valuenet.load_many([f])

    def test_games_from_forbidden_seeds_are_refused(self):
        from planner import valuenet
        f = rows_folder(self.dir / 'a', 5, self.s5)
        with self.assertRaises(valuenet.EvalDataError):
            valuenet.load_many([f], forbid_seeds=[(1000, 1002)])
        valuenet.load_many([f], forbid_seeds=[(0, 1000)])

    def test_saved_models_carry_their_schema(self):
        from planner import valuenet
        net = valuenet.Net([5, 3, 1], seed=0)
        path = self.dir / 'm.npz'
        valuenet.save_model(net, path, self.s5)
        self.assertEqual(fs.model_schema(path).id, self.s5.id)
        self.assertEqual(valuenet.Net.load(path).extra['schema_id'], self.s5.id)
        with self.assertRaises(SchemaError):          # another schema for the same model path
            valuenet.save_model(net, path, Schema([f'g{i}' for i in range(5)], None, 'test'))
        with self.assertRaises(SchemaError):          # a schema of another width
            valuenet.save_model(net, self.dir / 'n.npz', Schema(['a', 'b'], None, 'test'))

    def test_warm_start_keeps_the_standardisation(self):
        from planner import valuenet
        rng = np.random.default_rng(0)
        X = rng.normal(2, 3, (400, 5)).astype(np.float32)
        y = (X[:, 0] > 2).astype(np.float32)
        init = valuenet.Net([5, 4, 1], seed=3)
        init.mean, init.std = np.full(5, 7, np.float32), np.full(5, 0.5, np.float32)
        net, hist = valuenet.fit(X[:300], y[:300], X[300:], y[300:], hidden=(4,), epochs=3, init=init, log=lambda s: None)
        self.assertEqual(hist[0]['epoch'], 0, 'the starting weights are scored first')
        np.testing.assert_array_equal(net.mean, init.mean)
        np.testing.assert_array_equal(net.std, init.std)
        self.assertIn(net.chosen_epoch, [h['epoch'] for h in hist])
        with self.assertRaises(ValueError):
            valuenet.fit(X[:300], y[:300], X[300:], y[300:], hidden=(6,), epochs=1, init=init, log=lambda s: None)
        fresh, h2 = valuenet.fit(X[:300], y[:300], X[300:], y[300:], hidden=(4,), epochs=2, log=lambda s: None)
        self.assertEqual(h2[0]['epoch'], 1)
        self.assertFalse(np.array_equal(fresh.mean, init.mean))


class SelfplayFolders(unittest.TestCase):
    def test_a_folder_holds_one_schema(self):
        from planner.selfplay import claim_folder
        from planner.valuenet import DISPOSABLE
        with tempfile.TemporaryDirectory() as d:
            s = Schema([f'f{i}' for i in range(5)], None, 'test')
            claim_folder(d, s)
            self.assertTrue((Path(d) / DISPOSABLE).exists())
            claim_folder(d, s)                                   # the same schema again: fine
            with self.assertRaises(SchemaError):
                claim_folder(d, Schema(['a'], None, 'test'))
        with tempfile.TemporaryDirectory() as d:
            rows_folder(d, 5)                                   # old rows, no schema
            with self.assertRaises(SchemaError):
                claim_folder(d, Schema([f'f{i}' for i in range(5)], None, 'test'))

    def test_the_value_models_schema_is_required(self):
        from planner.selfplay import rows_schema
        with tempfile.TemporaryDirectory() as d:
            from planner.valuenet import Net
            path = Path(d) / 'm.npz'
            Net([732, 2, 1]).save(path)
            with self.assertRaises(SchemaError):
                rows_schema(value_model=path)
        self.assertEqual(rows_schema(value_model=V4).id, V4_SCHEMA)


def record(dim, schema_id, pair=5, start=0, seed=123, commit='a' * 40, dirty=False, fmt='lorcana-rust-selfplay/1',
           features=True):
    x = np.arange(dim, dtype='<f4') / 10
    g = {'format': fmt, 'engine': {'commit': commit, 'dirty': dirty}, 'pair': pair, 'start': start,
         'game': pair * 2 + start, 'seed': seed, 'pilots': ['t', 't'], 'deck_kinds': ['x', 'x'], 'status': 'completed',
         'winner': 0, 'turns': 9, 'seconds': 0.1, 'moves': [0, 1], 'decks': [[], []], 'opening': 'keep',
         'starting_player': start, 'seats': [{'name': 't', 'settings': {}, 'scorer': None}] * 2,
         'row_rule': {'mid_turn_rate': 0.15}, 'decisions': [],
         'rows': [{'ply': 1, 'seat': s, 'ended': 1, 'turn': 3,
                   'x': {'n': dim, 'd': base64.b64encode(x.tobytes()).decode()}} for s in (0, 1)],
         'features': {'dim': dim, 'dtype': 'f32-le', 'from': 'test'}}
    if features:
        g['features']['schema_id'] = schema_id
    return g


class Convert(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.s = Schema([f'f{i}' for i in range(4)], None, 'test')

    def tearDown(self):
        self.tmp.cleanup()

    def records(self, name, games, schema=True):
        d = self.dir / name
        d.mkdir()
        (d / 'worker-00.jsonl').write_text(''.join(json.dumps(g) + '\n' for g in games))
        if schema:
            fs.save_data_schema(d, self.s if schema is True else schema)
        return d

    def convert(self, recs, out='out', **kw):
        from planner.rust_selfplay_data import convert
        return convert([str(recs)], self.dir / out, log=lambda s: None, **kw)

    def test_good_records_convert_with_their_schema(self):
        from planner import valuenet
        d = self.records('r', [record(4, self.s.id)])
        st = self.convert(d)
        self.assertEqual(st['schema_id'], self.s.id)
        self.assertTrue(st['disposable_test_data'])
        self.assertTrue((self.dir / 'out' / valuenet.DISPOSABLE).exists())
        arrays, schema = valuenet.load_many_with_schema([self.dir / 'out'])
        self.assertEqual(schema.id, self.s.id)
        self.assertEqual(arrays[0].shape, (2, 4))

    def test_conversion_order_does_not_depend_on_which_worker_wrote_a_game(self):
        from planner import valuenet
        d = self.dir / 'r'
        d.mkdir()
        games = [record(4, self.s.id, pair=p) for p in (9, 3, 7, 1)]
        (d / 'worker-00.jsonl').write_text(''.join(json.dumps(g) + '\n' for g in games[:2]))
        (d / 'worker-01.jsonl').write_text(''.join(json.dumps(g) + '\n' for g in games[2:]))
        fs.save_data_schema(d, self.s)
        self.convert(d)
        order = [json.loads(line)['pair'] for line in (self.dir / 'out' / 'games.jsonl').read_text().splitlines()]
        self.assertEqual(order, [1, 3, 7, 9])
        self.assertTrue(np.all(np.diff(valuenet.load(self.dir / 'out')[4]) >= 0))

    def test_a_record_without_a_schema_id_is_refused(self):
        from planner.rust_selfplay_data import RecordError
        d = self.records('r', [record(4, None, features=False)])
        with self.assertRaises(RecordError):
            self.convert(d)

    def test_an_unknown_schema_is_refused(self):
        from planner.rust_selfplay_data import RecordError
        d = self.records('r', [record(4, self.s.id)], schema=False)
        with self.assertRaises(RecordError):
            self.convert(d)
        d2 = self.records('r2', [record(4, self.s.id)], schema=Schema(['a', 'b', 'c', 'd'], None, 'other'))
        with self.assertRaises(RecordError):
            self.convert(d2, out='out2')

    def test_a_damaged_schema_file_is_refused(self):
        d = self.records('r', [record(4, self.s.id)])
        bad = self.s.as_dict()
        bad['names'][0] = 'g0'
        (d / 'schema.json').write_text(json.dumps(bad))
        with self.assertRaises(SchemaError):
            self.convert(d)

    def test_two_schemas_in_one_conversion_are_refused(self):
        from planner.rust_selfplay_data import RecordError
        other = Schema(['a', 'b', 'c', 'd'], None, 'other')
        d = self.records('r', [record(4, self.s.id), record(4, other.id, pair=6)])
        with self.assertRaises(RecordError):
            self.convert(d)

    def test_records_of_another_width_are_refused(self):
        from planner.rust_selfplay_data import RecordError
        d = self.records('r', [record(5, self.s.id)])
        with self.assertRaises(RecordError):
            self.convert(d)

    def test_evaluation_games_never_become_rows(self):
        from planner.rust_selfplay_data import RecordError
        from planner.valuenet import EVAL_ONLY
        d = self.records('r', [record(4, self.s.id, fmt='lorcana-rust-eval/1')])
        with self.assertRaises(RecordError):
            self.convert(d)
        d2 = self.records('r2', [record(4, self.s.id)])
        (d2 / EVAL_ONLY).write_text('evaluation')
        with self.assertRaises(RecordError):
            self.convert(d2, out='out2')
        # An evaluation folder holds every task twice (side A in each seat): refused as evaluation games,
        # before any other check can fire.
        twice = [record(4, self.s.id, fmt='lorcana-rust-eval/1'), record(4, self.s.id, fmt='lorcana-rust-eval/1')]
        d3 = self.records('r3', twice)
        with self.assertRaisesRegex(RecordError, 'evaluation record'):
            self.convert(d3, out='out3')
        (d3 / EVAL_ONLY).write_text('evaluation')
        with self.assertRaisesRegex(RecordError, 'evaluation folder'):
            self.convert(d3, out='out4')

    def test_forbidden_seeds_are_refused(self):
        from planner.rust_selfplay_data import RecordError
        d = self.records('r', [record(4, self.s.id, seed=3_000_000_005)])
        with self.assertRaises(RecordError):
            self.convert(d, forbid_seeds=[(3_000_000_000, 3_000_000_050)])

    def test_the_final_engine_clears_the_disposable_flag_only_for_its_clean_commit(self):
        from planner import valuenet
        from planner.rust_selfplay_data import RecordError
        d = self.records('r', [record(4, self.s.id)])
        st = self.convert(d, final_engine='a' * 40)
        self.assertFalse(st['disposable_test_data'])
        self.assertFalse(valuenet.disposable(self.dir / 'out'))
        with self.assertRaises(RecordError):
            self.convert(d, out='out2', final_engine='b' * 40)
        d3 = self.records('r3', [record(4, self.s.id, dirty=True)])
        with self.assertRaises(RecordError):
            self.convert(d3, out='out3', final_engine='a' * 40)


if __name__ == '__main__':
    unittest.main()
