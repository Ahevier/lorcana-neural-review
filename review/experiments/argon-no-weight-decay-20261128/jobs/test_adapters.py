"""Narrow R8 adapter contracts; no native jobs, models or inference."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent

def read_module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
F=read_module('r8_probe_adapter_test',HERE/'frozen_probe.py')
G=read_module('r8_strength_adapter_test',HERE/'strength_eval.py')


class AdapterTests(unittest.TestCase):
    def test_archived_probe_cases_and_binding_are_reused_without_new_native(self):
        self.assertEqual(F.PROBE_BINARY,F.F.PROBE_BINARY)
        self.assertEqual(F.PROBE_BINARY_SHA256,'edefa35500f58fd30f0bc3d57163024c8ab554a777725162fe980facaeb32764')
        self.assertIs(F.runtime_core_binding,F.F.runtime_core_binding)
        self.assertIs(F.read_cases,F.F.read_cases)
        self.assertEqual(F.S.SETTINGS['critic'],'originalG8')

    def test_probe_parser_keeps_existing_allcase_validation(self):
        args=(['wrapper'],{'model':'fixture'},['case'],{'case':{}},'cases',{},'g8','v6')
        with patch.object(F.F,'read_probe_group',return_value={'fixture':True}) as old:
            self.assertEqual(F.read_probe_group(*args),{'fixture':True})
            old.assert_called_once_with(*args,F.R,F.PROBE_BINARY)

    def test_probe_preparation_admits_only_one_fixed12pass_fit(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            with patch.object(F,'module',return_value=SimpleNamespace(read_fit=lambda *args:{'passes':4})):
                with self.assertRaisesRegex(ValueError,'one fixed12-pass'):
                    F.prepare_command('fit',root/'command.json',root/'native','resource','r7-fixture')
            self.assertFalse((root/'command.json').exists())

    def test_strength_selection_is_delegated_to_onefit_validator(self):
        selection=SimpleNamespace(read_selection=lambda path,encoder:{'fixture':str(path),'encoder':encoder})
        with patch.object(G,'module',return_value=selection) as selected:
            result=G.read_selected('selected.json')
            self.assertEqual(result['fixture'],'selected.json')
            self.assertEqual(selected.call_args.args[1],G.R/'jobs/select_games_candidate.py')

    def test_strength_preserves_existing_R6_core_binding_and_single_selected_fit(self):
        with tempfile.TemporaryDirectory() as temp:
            r6=Path(temp).resolve();binding=r6/'inputs/core-runtime-binding.json';binding.parent.mkdir();binding.write_text('{}')
            identity={'graph_sha256':'fixture-graph'}
            selected={'format':'lorcana-argon-no-weight-decay-game-selection/1','complete':True,'valid':True,
                'status':'selected','decision_before_fresh_gate':True,'selected_passes':12,'candidate':identity,'promotion':False,
                'runtime_contract':{'critic':'originalG8','mulligan':'originalG8','sims':64},
                'actual_engine_identities':{'games':{'engine':'fixture'}},
                'core_runtime_binding':{'path':str(binding),'sha256':G.sha(binding)}}
            core=SimpleNamespace(runtime_core_binding=lambda *args,**kwargs:None)
            selected_file=G.R/'analysis/selected-candidate.json'
            def digest(path):return 'selection' if Path(path)==selected_file else original_sha(path)
            original_sha=G.sha
            with patch.object(G,'R6',r6),patch.object(G,'read_selected',return_value=selected),\
                 patch.object(G,'recheck_lineage'),patch.object(G,'frozen_engine',return_value={'engine':'fixture'}),\
                 patch.object(G,'module',return_value=core),patch.object(G,'sha',side_effect=digest):
                value,_=G.selected_identity('model.json',SimpleNamespace(model_identity=lambda *args:identity))
                self.assertEqual(value,identity)
                selected['selected_passes']=4
                with self.assertRaisesRegex(RuntimeError,'no-weight-decay candidate'):
                    G.selected_identity('model.json',SimpleNamespace(model_identity=lambda *args:identity))

    def test_actual_runtime_uses_originalG8_critic_and_openers(self):
        argv=list(map(str,G.eval_command('tasks','native','candidate.json')))
        self.assertEqual(argv[argv.index('--a-net')+1],'candidate.json')
        self.assertEqual(argv[argv.index('--a-value-net')+1],str(G.G8))
        self.assertEqual(argv[argv.index('--a-mulligan-net')+1],str(G.G8))
        self.assertEqual(argv[argv.index('--b-value-net')+1],str(G.G8))
        self.assertEqual(argv[argv.index('--az-sims')+1],'64')

    def test_two_fresh_blocks_and_strength_rule_are_unchanged(self):
        self.assertEqual(G.PHASES,{'gate':(98340000000,'argon-no-weight-decay:gate-001',1008),
                                 'confirmation':(98350000000,'argon-no-weight-decay:confirmation-001',1008)})
        self.assertTrue(G.strength_passes(4032,.52,.50001))
        self.assertFalse(G.strength_passes(4032,.51999,.51))
        self.assertFalse(G.strength_passes(4032,.55,.5))
        self.assertFalse(G.strength_passes(4031,.60,.55))

    def test_confirmation_cannot_reuse_R6_or_switch_actor(self):
        prior={'format':'lorcana-argon-repair-fresh-strength/1','campaign':'argon-no-weight-decay-20261128',
            'complete':True,'phase':'gate','valid':True,'passed':True,'games':4032,'score':.53,'one_sided95_lower':.51,
            'candidate':{'id':'actor'},'baseline':{'id':'G8'},'runtime_sha256':'runtime','critic_mode':'originalG8',
            **{k:0 for k in ('errors','unfinished','missing','replay_failures','knowledge_failures')}}
        G.validate_confirmation(prior,{'id':'actor'},{'id':'G8'},'runtime')
        with self.assertRaises(RuntimeError):G.validate_confirmation(dict(prior,campaign='argon-frozen-critic-20261128'),{'id':'actor'},{'id':'G8'},'runtime')
        with self.assertRaises(RuntimeError):G.validate_confirmation(prior,{'id':'other'},{'id':'G8'},'runtime')

    def test_new_R8_budget_and_existing_savedgame_auditor_are_explicit(self):
        self.assertEqual(G.BUDGET.R,G.R);self.assertEqual(F.B.R,F.R)
        self.assertEqual(G.AUDIT_BIN,G.R5/'bin/chain_eval_knowledge')
        self.assertEqual(G.BUDGET.GLOBAL_SECONDS,10800)
        self.assertEqual(G.BUDGET.CATEGORY_SECONDS['gate'],1500)


if __name__=='__main__':unittest.main()
