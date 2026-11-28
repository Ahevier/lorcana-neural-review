"""Focused artifact/API tests; never runs native probes or models."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import frozen_probe as F


class FrozenProbeTests(unittest.TestCase):
    def test_frozen_source_binary_and_original_critic_contract(self):
        self.assertEqual(F.PROBE_BINARY_SHA256,'edefa35500f58fd30f0bc3d57163024c8ab554a777725162fe980facaeb32764')
        self.assertEqual(F.PROBE_SOURCE_SHA256,'113794e70ad92a3abcd88868b3e939aabe7ac90cfc81d7f7f5c3e6585e1eb083')
        self.assertEqual(F.S.SETTINGS['critic'],'originalG8')
        self.assertEqual(F.S.SETTINGS['mulligan'],'originalG8 value:4,4,32')
        self.assertEqual(F.S.SETTINGS['known_worlds'],1)
        self.assertIs(F.read_cases,F.S.read_cases)
        self.assertIs(F.model_identity,F.S.model_identity)

    def test_self_probe_cannot_replace_archived_probe(self):
        with self.assertRaisesRegex(ValueError,'SELF or rebuilt'):
            F.read_probe_group([],{},[],{},'unused',{}, {},{},F.R,F.R5/'bin/chain_value_head_probe')

    def test_same_path_with_changed_binary_fails_before_using_cases(self):
        with patch.object(F,'sha',return_value='changed'):
            with self.assertRaisesRegex(ValueError,'SELF or rebuilt'):
                F.read_probe_group([],{},[],{},'unused',{}, {},{},F.R,F.PROBE_BINARY)

    def test_wrong_or_partial_fixed_cases_fail_before_probe_parser(self):
        with patch.object(F,'sha',side_effect=[F.PROBE_BINARY_SHA256,F.FIXED_CASE_SHA,F.FIXED_MANIFEST_SHA]),\
             patch.object(F.S,'read_probe_group') as parser:
            with self.assertRaisesRegex(ValueError,'full179'):
                F.read_probe_group([],{},[{}]*178,{},'unused',{}, {},{},F.R,F.PROBE_BINARY)
            parser.assert_not_called()

    def test_unchanged_R5_core_is_validated_without_frozen_mode_relabelling(self):
        class StopAfterBase(Exception):pass
        value={'format':F.FORMAT,'complete':True,'valid':True,'critic_mode':'originalG8',
               'base_binding':{'path':str(F.R5/'inputs/core-runtime-binding.json'),'sha256':'fixture'}}
        with patch.object(F,'load',return_value=value),\
             patch.object(F,'checked',return_value=(F.R5/'inputs/core-runtime-binding.json').resolve()),\
             patch.object(F.V5,'runtime_core_binding',side_effect=StopAfterBase) as base:
            with self.assertRaises(StopAfterBase):
                F.runtime_core_binding(game_runtime={'critic_mode':'originalG8'},probe_common={'settings':F.S.SETTINGS})
            base.assert_called_once_with(str(F.R5/'inputs/core-runtime-binding.json'))

    def test_fixed_R5_actor_requires_its_actual_completed_fit_result(self):
        model=F.R5/'outputs/fit-pass04/net.json';expected=({'net_file':str(model)},4,'pass04')
        with patch.object(F.V5,'admitted_candidate',return_value=expected) as admit:
            self.assertEqual(F.admitted_model(model),expected)
            admit.assert_called_once_with(model.resolve(),F.R5/'outputs/fit-pass04-check/result.json',F.ENC)
        with self.assertRaisesRegex(ValueError,'exact unchanged'):
            F.admitted_model(F.R/'outputs/new-model/net.json')

    def test_G8_control_is_explicit_and_never_sent_as_a_generic_fit(self):
        identity={'bin_sha256':F.V5.G8_BIN_SHA256,'encoder_sha256':F.V5.F.A.ENC,'graph_sha256':F.V5.F.A.GRAPH}
        with patch.object(F,'model_identity',return_value=identity),patch.object(F.V5,'admitted_candidate') as admit:
            self.assertEqual(F.admitted_model(F.G8),(identity,None,'g8'));admit.assert_not_called()

    def test_undeclared_resume_or_budget_changes_never_reach_native_runner(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();p=root/'command.json'
            base=[str(F.PROBE_BINARY),'--cases',str(F.CASE_PATH),'--original-source','/fixed/source',
                  '--net','/fixed/actor.json','--g8',str(F.G8),'--encoder',str(F.ENC),'--out',str(root/'native'),
                  '--max-seconds','8','--shard-index','0','--shards','1']
            for argv in (base+['--resume'],[('1600' if x=='8' else x) for x in base]):
                p.write_text(json.dumps(dict(format='lorcana-argon-native-command/1',argv=argv,
                    resource_category='development',deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)))
                with patch.object(F,'BudgetJob') as job:
                    with self.assertRaisesRegex(ValueError,'full-case/budget/output'):
                        F.run_command(p,root/'wrapper')
                    job.assert_not_called()


if __name__=='__main__':unittest.main()
