"""Completed means logged, verified and frozen, even while training continues."""
import hashlib
from dataclasses import replace
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from planner import play_models as pm


class ModelRegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        enc = self.root / pm.ENCODER_PATH
        enc.parent.mkdir(parents=True)
        blob = b'enc!'
        (enc.parent / 'encoder.bin').write_bytes(blob)
        self.ehash = hashlib.sha256(blob).hexdigest()
        enc.write_text(json.dumps({'format': 'lorcana-encoder/1', 'schema_id': pm.SCHEMA,
            'dim': 1000, 'card_dim': 134, 'bin': {'file': 'encoder.bin', 'sha256': self.ehash}}))
        self.patch1 = patch.object(pm, 'ENCODER_SHA256', hashlib.sha256(enc.read_bytes()).hexdigest())
        self.patch2 = patch.object(pm, 'ENCODER_WEIGHTS_SHA256', self.ehash)
        self.patch1.start(); self.addCleanup(self.patch1.stop)
        self.patch2.start(); self.addCleanup(self.patch2.stop)
        run = self.root / pm.T11_RUN
        run.mkdir(parents=True)
        (run / 'identity.json').write_text(json.dumps({'commit': pm.T11_SOURCE, 'dirty': False}))

    def checkpoint(self, block, gen, log=True):
        folder = self.root / pm.T11_RUN / f'b{block}/loop'
        (folder / 'nets').mkdir(parents=True, exist_ok=True)
        model = folder / f'nets/net-{gen:03d}.json'
        blob = b'\0\0\0\0'
        model.with_suffix('.bin').write_bytes(blob)
        model.write_text(json.dumps({'format': 'lorcana-az-net/1', 'moves': 4,
            'dim': 1000, 'card_dim': 134, 'move_dim': 824, 'h1': 256, 'h2': 128, 'p': 64,
            'schema_id': pm.SCHEMA, 'generation': gen, 'encoder_sha256': pm.ENCODER_SHA256,
            'bin': model.with_suffix('.bin').name, 'bin_sha256': hashlib.sha256(blob).hexdigest(),
            'arrays': {'sample': [0, 1]}}))
        if log:
            with (folder / 'gens.jsonl').open('a') as stream:
                stream.write(json.dumps({'gen': gen - 1, 'next': str(model),
                    'training': {'steps': 8}, 'selfplay': {'completed': 8000, 'errors': 0}}) + '\n')
        return model

    def test_files_without_completion_are_never_selected(self):
        first = self.checkpoint(1, 8)
        self.checkpoint(2, 1, log=False)
        chosen = pm.resolve_model(pm.T11_TRACK, self.root)
        self.assertEqual(chosen.model, first.resolve())
        self.assertEqual(chosen.checkpoint_id, 'T11-b1-net-008')

    def test_partial_completion_tail_is_not_a_checkpoint(self):
        self.checkpoint(1, 8)
        newer = self.checkpoint(2, 1, log=False)
        (newer.parent.parent / 'gens.jsonl').write_text('{"gen":0,"next":')
        self.assertEqual(pm.resolve_model(pm.T11_TRACK, self.root).checkpoint_id, 'T11-b1-net-008')

    def test_new_completion_does_not_change_existing_game(self):
        self.checkpoint(1, 8)
        existing = pm.resolve_model(pm.T11_TRACK, self.root)
        self.checkpoint(2, 1)
        self.assertEqual(pm.resolve_model(pm.T11_TRACK, self.root).checkpoint_id, 'T11-b2-net-001')
        self.assertEqual(existing.verify()['checkpoint_id'], 'T11-b1-net-008')

    def test_corrupted_latest_weights_fail_instead_of_silent_old_fallback(self):
        self.checkpoint(1, 8)
        latest = self.checkpoint(2, 1)
        latest.with_suffix('.bin').write_bytes(b'bad')
        with self.assertRaises(pm.PlayModelError):
            pm.resolve_model(pm.T11_TRACK, self.root)

    def test_frozen_descriptor_refuses_mutated_artifact(self):
        p = self.checkpoint(1, 8)
        chosen = pm.resolve_model(pm.T11_TRACK, self.root)
        p.write_text(p.read_text() + ' ')
        with self.assertRaises(pm.PlayModelError):
            chosen.verify()

    def test_completion_cannot_select_an_unregistered_path(self):
        p = self.checkpoint(1, 8)
        log = p.parent.parent / 'gens.jsonl'
        row = json.loads(log.read_text())
        row['next'] = str(self.root / 'elsewhere.json')
        log.write_text(json.dumps(row) + '\n')
        with self.assertRaises(pm.PlayModelError):
            pm.resolve_model(pm.T11_TRACK, self.root)

    def test_public_choice_metadata_has_no_local_paths_or_hashes(self):
        self.checkpoint(1, 8)
        row = pm.resolve_model(pm.T11_TRACK, self.root).public()
        self.assertEqual(set(row), {'track', 'label', 'checkpoint_id', 'move_feature_version', 'available', 'note'})
        self.assertNotIn(str(self.root), json.dumps(row))

    def cardnet(self):
        model = self.root / pm.CARDNET_MODEL
        model.parent.mkdir(parents=True, exist_ok=True)
        blob = b'\0\0\0\0'
        model.with_suffix('.bin').write_bytes(blob)
        model.write_text(json.dumps({'format': 'lorcana-cardnet/3', 'generation': 8,
            'graph_sha256': pm.CARDNET_GRAPH_SHA256, 'tokens_sha256': pm.CARDNET_TOKENS_SHA256,
            'reader': {'kind': 'parts', 'parts_sha256': pm.CARDNET_PARTS_SHA256},
            'config': {'d_tok': 32, 'd_card': 48, 'd_ent': 64, 'd_known': 32,
                'd_pend': 48, 'd_pick': 32, 'h1': 256, 'h2': 128, 'p': 64,
                'n_scalars': 235, 'n_dyn': 40, 'n_zones': 5, 'n_kinds': 19,
                'move_nums': 135, 'vocab': 5231},
            'bin': model.with_suffix('.bin').name, 'bin_sha256': hashlib.sha256(blob).hexdigest(),
            'arrays': {'sample': [0, 1]}}))
        return pm.CardNetDescriptor(model, self.root / pm.ENCODER_PATH,
            model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
            weights_sha256=hashlib.sha256(blob).hexdigest(),
            encoder_sha256=pm.ENCODER_SHA256, encoder_weights_sha256=self.ehash)

    def test_cardnet_is_explicitly_pinned_and_preserves_meaning_identity(self):
        descriptor = self.cardnet()
        verified = descriptor.verify()
        self.assertEqual(verified['kind'], 'cardnet')
        self.assertEqual(verified['reader'], 'parts')
        self.assertEqual(verified['residual'], 'on')
        self.assertEqual(verified['tokens_sha256'], pm.CARDNET_TOKENS_SHA256)
        self.assertFalse(descriptor.public()['recommended'])
        self.assertNotIn(str(self.root), json.dumps(descriptor.public()))
        descriptor.model.with_suffix('.bin').write_bytes(b'bad!')
        with self.assertRaises(pm.PlayModelError):
            descriptor.verify()

    def test_cardnet_incompatible_reader_and_observation_fail_closed(self):
        descriptor = self.cardnet()
        original = json.loads(descriptor.model.read_text())
        for field, value in [('reader', {'kind': 'tokens'}),
                             ('config', {**original['config'], 'move_nums': 145}),
                             ('tokens_sha256', 'different-table')]:
            descriptor.model.write_text(json.dumps({**original, field: value}))
            changed = replace(descriptor, model_sha256=hashlib.sha256(descriptor.model.read_bytes()).hexdigest())
            with self.assertRaisesRegex(pm.PlayModelError, 'incompatible'):
                changed.verify()

    def champion(self):
        previous = self.cardnet()
        model = self.root / pm.CHAMPION_MODEL
        model.parent.mkdir(parents=True)
        shutil.copy2(previous.model, model)
        shutil.copy2(previous.model.with_suffix('.bin'), model.with_suffix('.bin'))
        header = json.loads(model.read_text())
        record = {'format': 'lorcana-play-champion/1', 'track': pm.CHAMPION_TRACK,
                  'checkpoint_id': 'Air-G8-net-008', 'model_file': model.name,
                  'model_sha256': hashlib.sha256(model.read_bytes()).hexdigest(),
                  'weights_sha256': header['bin_sha256'], 'generation': 8,
                  'source_commit': pm.CHAMPION_SOURCE,
                  'selection': {'kind': 'completed_development_checkpoint_comparison',
                                'games': 4032, 'selected': 'air-g8', 'score': .5208333333333334}}
        path = self.root / pm.CHAMPION_RECORD
        path.write_text(json.dumps(record))
        for name, value in [('CHAMPION_MODEL_SHA256', record['model_sha256']),
                            ('CHAMPION_WEIGHTS_SHA256', record['weights_sha256']),
                            ('CHAMPION_RECORD_SHA256', hashlib.sha256(path.read_bytes()).hexdigest())]:
            patcher = patch.object(pm, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return path

    def test_current_champion_is_pinned_and_default_with_selection_evidence(self):
        self.champion()
        selected = pm.resolve_model(pm.CHAMPION_TRACK, self.root)
        self.assertEqual(selected.checkpoint_id, 'Air-G8-net-008')
        self.assertEqual(selected.model, (self.root / pm.CHAMPION_MODEL).resolve())
        self.assertTrue(selected.public()['recommended'])
        self.assertTrue(selected.public()['default'])
        self.assertEqual(selected.verify()['completion_evidence']['games'], 4032)
        self.assertEqual(pm.list_models(self.root)[0]['track'], pm.CHAMPION_TRACK)
        self.assertNotIn(str(self.root), json.dumps(selected.public()))

    def test_champion_evidence_mutation_fails_without_falling_back(self):
        record = self.champion()
        selected = pm.resolve_model(pm.CHAMPION_TRACK, self.root)
        record.write_text(record.read_text() + ' ')
        with self.assertRaisesRegex(pm.PlayModelError, 'evidence changed'):
            selected.verify()
        row = pm.list_models(self.root)[0]
        self.assertEqual(row['track'], pm.CHAMPION_TRACK)
        self.assertFalse(row['available'])

    def test_champion_checkpoint_mutation_is_rejected(self):
        self.champion()
        selected = pm.resolve_model(pm.CHAMPION_TRACK, self.root)
        selected.model.with_suffix('.bin').write_bytes(b'bad!')
        with self.assertRaises(pm.PlayModelError):
            selected.verify()

    def test_historical_cardnet_descriptor_keeps_its_exact_model(self):
        self.champion()
        old = self.cardnet()
        current = pm.resolve_model(pm.CHAMPION_TRACK, self.root)
        self.assertNotEqual(old.model, current.model)
        self.assertFalse(old.public()['recommended'])
        self.assertEqual(old.verify()['completion_evidence']['strength_reference'], 'T11-b3-net-008')
        self.assertEqual(current.verify()['completion_evidence']['selected'], 'air-g8')


if __name__ == '__main__':
    unittest.main()
