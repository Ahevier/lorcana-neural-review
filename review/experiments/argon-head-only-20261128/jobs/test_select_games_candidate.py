"""Artifact-only game-selection contract tests; no inference or games."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE=Path(__file__).resolve().parent

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

N=module('select_games_under_test',HERE/'select_games_candidate.py')
T=module('existing_artifact_fixture',HERE/'selection_fixture.py')
S=N.S

class GameSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.f=T.Fixture(Path(self.tmp.name).resolve())
        self.tasks=self.f.root/'tasks/development/all.jsonl';self.tasks.parent.mkdir(parents=True)
        self.tasks.write_text('fixed development task fixture\n')
        self.manifest=self.tasks.with_name('manifest.json');T.write(self.manifest,{'fixture':True})
        self.protocol=self.f.root/'SELECTION.md';self.protocol.write_text('fixed development games protocol fixture\n')
        wrapper=S.load(self.f.fit_wrapper/'result.json');command=S.load(wrapper['command'])
        for p in (Path(N.__file__),Path(N.G.__file__),self.protocol,self.tasks,self.manifest):
            command['input_hashes'][str(p.resolve())]=S.sha(p)
        self.f.refresh_command(self.f.fit_wrapper,command)
        self.scores={};self.validated={}
        engine=S.load(self.f.probe_native['g8']/'run.json')['identity']['engine']
        for tag,model,value in [('init',self.f.initial,.51),(32,self.f.snapshots[32],.56),(64,self.f.snapshots[64],.55)]:
            path=self.f.root/'outputs'/('development-'+str(tag))/'result.json'
            identity=S.model_identity(model,self.f.encoder)
            T.write(path,{'format':'lorcana-full-policy-development-games/1','identity':identity,
                          'complete':True,'valid':True,'score':1.0,'source_files':[]})
            self.scores[tag]=path
            self.validated[str(path)]={'identity':identity,'metrics':{'score':value,'games':384,'deal_clusters':96,
                                                    'standard_error':.02,'lower95':value-.04,'upper95':value+.04},
                'runtime':{'binary_sha256':'fixture frozen gameplay runtime','engine':engine,'settings':{'sims':64}},
                'evidence':[S.artifact(path)]}
        self.args=SimpleNamespace(**vars(self.f.args));self.args.protocol=self.protocol
        self.args.development_tasks=self.tasks;self.args.development_manifest=self.manifest
        self.args.initial_games_score=self.scores['init'];self.args.snapshot_games_score=[self.scores[32],self.scores[64]]
        self.reader=mock.patch.object(N.G,'read_score',side_effect=lambda p,expected,t,m:copy.deepcopy(self.validated[str(p)]))
        self.reader.start();self.addCleanup(self.reader.stop)
        for name,value in [('SOURCE_LABEL_SHA',S.sha(self.f.labels)),('G8_BIN_SHA256',self.f.g8id['bin_sha256']),('R1',self.f.root),
                           ('FIXED_CASE_SHA',S.sha(self.f.case_path)),('FIXED_MANIFEST_SHA',S.sha(str(self.f.case_path)+'.manifest.json'))]:
            patch=mock.patch.object(S,name,value);patch.start();self.addCleanup(patch.stop)
    def run_selection(self):return N.select(self.args)
    def test_actual_development_score_beats_pair_probability_and_scalar_report(self):
        result=self.run_selection()
        self.assertEqual(result['selected_step'],32)
        self.assertEqual(result['selected_metrics']['score'],.56)
        self.assertFalse(result['gameplay_strength_claim']);self.assertFalse(result['fresh_gate_started'])
        self.assertEqual(len(result['candidates']),2)
    def test_equal_game_scores_choose_earliest_archive(self):
        self.validated[str(self.scores[64])]['metrics']['score']=.56
        self.assertEqual(self.run_selection()['selected_step'],32)
    def test_scores_equal_to_initialization_do_not_qualify_despite_proof_and_pair_gain(self):
        for tag in (32,64):self.validated[str(self.scores[tag])]['metrics']['score']=.51
        result=self.run_selection();self.assertEqual(result['status'],'no_candidate');self.assertIsNone(result['candidate'])
    def test_fifty_percent_cannot_qualify_even_when_better_than_initialization(self):
        self.validated[str(self.scores['init'])]['metrics']['score']=.45
        for tag in (32,64):self.validated[str(self.scores[tag])]['metrics']['score']=.5
        self.assertEqual(self.run_selection()['status'],'no_candidate')
    def test_every_finite_archive_requires_games_even_if_disappointing(self):
        self.args.snapshot_games_score=[self.scores[32]]
        with self.assertRaisesRegex(ValueError,'every finite archive needs all'):self.run_selection()
    def test_duplicate_archive_game_report_is_refused(self):
        self.args.snapshot_games_score.append(self.scores[32])
        with self.assertRaisesRegex(ValueError,'unique finite archived'):self.run_selection()
    def test_game_runtime_must_match_control(self):
        self.validated[str(self.scores[64])]['runtime']['settings']={'sims':1024}
        with self.assertRaisesRegex(ValueError,'different runtime/task/settings'):self.run_selection()
    def test_incomplete_game_union_is_refused(self):
        self.validated[str(self.scores[64])]['metrics']['games']=383
        with self.assertRaisesRegex(ValueError,'all384games/96deals'):self.run_selection()
    def test_new_schedule_must_be_pinned_before_fit(self):
        wrapper=S.load(self.f.fit_wrapper/'result.json');command=S.load(wrapper['command'])
        command['input_hashes'].pop(str(self.tasks));self.f.refresh_command(self.f.fit_wrapper,command)
        with self.assertRaisesRegex(ValueError,'not pinned through fitting'):self.run_selection()
    def test_new_protocol_must_be_pinned_before_fit(self):
        wrapper=S.load(self.f.fit_wrapper/'result.json');command=S.load(wrapper['command'])
        command['input_hashes'].pop(str(self.protocol));self.f.refresh_command(self.f.fit_wrapper,command)
        with self.assertRaisesRegex(ValueError,'criteria were not pinned'):self.run_selection()
    def test_report_identity_cannot_substitute_an_unarchived_checkpoint(self):
        report=S.load(self.scores[64]);report['identity']=self.f.initialid;T.write(self.scores[64],report)
        with self.assertRaisesRegex(ValueError,'unique finite archived'):self.run_selection()
    def test_per_case_guarded_proof_regression_blocks_a_game_winner(self):
        c={'identity':{'bin_sha256':'candidate'},'probe':{'rows':{'p':{'score':0}}},
           'games':{'metrics':{'score':.8}}}
        base={'identity':{'bin_sha256':'g8'},'rows':{'p':{'score':1}}}
        init={'identity':{'bin_sha256':'init'},'metrics':{'score':.51}}
        result=N.eligibility(c,base,init,{'p':{'kind':'proof'}})
        self.assertFalse(result['eligible']);self.assertEqual(result['guarded_proof_drop_case_ids'],['p'])
    def test_existing_selection_is_never_overwritten(self):
        self.args.out.parent.mkdir(parents=True,exist_ok=True);self.args.out.write_text('old decision\n')
        with self.assertRaisesRegex(ValueError,'refuse to overwrite'):self.run_selection()
    def test_existing_gate_blocks_retrospective_selection(self):
        T.write(self.f.root/'analysis/gate-score.json',{'passed':False})
        with self.assertRaisesRegex(ValueError,'fresh gate results'):self.run_selection()

class FrozenArtifactTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.f=T.Fixture(Path(self.tmp.name).resolve())
    def test_frozen_report_names_counts_hash_and_bitwise_status_are_required(self):
        state=S.frozen_file_state(self.f.initial);S.validate_freeze_report(self.f.freeze,self.f.freeze,state)
        for key,value in [('matches_baseline',False),('frozen_parameters',999),('trainable_arrays',['um']),('current_frozen_sha256','0'*64)]:
            with self.subTest(key=key):
                bad=copy.deepcopy(self.f.freeze);bad[key]=value
                with self.assertRaises(ValueError):S.validate_freeze_report(bad,self.f.freeze,state)
    def test_serialized_frozen_chunks_detect_zero_sign_change(self):
        path=self.f.snapshots[32];h=S.load(path);bp=path.with_name(h['bin']);blob=bytearray(bp.read_bytes());blob[7]^=0x80;bp.write_bytes(blob);h['bin_sha256']=S.sha(bp);T.write(path,h)
        changed=S.frozen_file_state(path);original=S.frozen_file_state(self.f.initial)
        self.assertNotEqual(changed['chunks'],original['chunks'])
    def test_changed_policy_array_does_not_change_frozen_file_state(self):
        self.assertEqual(S.frozen_file_state(self.f.initial)['chunks'],S.frozen_file_state(self.f.snapshots[32])['chunks'])
        self.assertNotEqual(S.sha(self.f.initial.with_suffix('.bin')),S.sha(self.f.snapshots[32].with_suffix('.bin')))
    def test_legacy_full_actor_result_is_not_a_head_only_fit(self):
        fit=S.load(self.f.fit_result);fit['format']='lorcana-full-policy-actor-fit/1';T.write(self.f.fit_result,fit)
        with self.assertRaisesRegex(ValueError,'another recipe'):
            S.read_fit(self.f.fit_result,self.f.fit_wrapper,self.f.case_path,self.f.case_manifest,self.f.encoder,self.f.root,Path(S.__file__),self.f.protocol)

if __name__=='__main__':unittest.main()
