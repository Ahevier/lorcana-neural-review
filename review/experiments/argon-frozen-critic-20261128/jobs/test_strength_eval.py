"""Narrow R6 differences from the tested R5 strength wrapper; Air only."""
import copy
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('r6_strength_test_subject',HERE/'strength_eval.py')
M=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(M)

class Rules(unittest.TestCase):
    def test_both_original_strength_requirements_and_complete_sample_remain(self):
        self.assertTrue(M.strength_passes(4032,.52,math.nextafter(.5,1)))
        for values in ((4032,.5199,.51),(4032,.53,.5),(4031,.6,.55),(4032,math.nan,.6)):
            self.assertFalse(M.strength_passes(*values))
    def test_confirmation_requires_same_frozen_composition_and_separate_passing_gate(self):
        prior={'format':'lorcana-argon-repair-fresh-strength/1','campaign':'argon-frozen-critic-20261128',
            'complete':True,'phase':'gate','valid':True,'passed':True,'games':4032,'score':.53,
            'one_sided95_lower':.51,'candidate':{'id':'chosen'},'baseline':{'id':'G8'},
            'runtime_sha256':'runtime','critic_mode':'originalG8',
            'errors':0,'unfinished':0,'missing':0,'replay_failures':0,'knowledge_failures':0}
        M.validate_confirmation(prior,{'id':'chosen'},{'id':'G8'},'runtime')
        for key,value in (('critic_mode','candidate:self'),('campaign','argon-expert-selfplay-20261128'),
                          ('passed',False),('knowledge_failures',1),('candidate',{'id':'other'}),
                          ('runtime_sha256','changed')):
            with self.subTest(key=key):
                with self.assertRaises(RuntimeError):M.validate_confirmation(dict(prior,**{key:value}),{'id':'chosen'},{'id':'G8'},'runtime')
    def test_both_frozen_critic_and_openers_are_g8_with_unchanged_actor(self):
        actor=Path('/fixed/selected-r5.json');argv=M.eval_command(Path('/fixed/tasks'),Path('/fixed/out'),actor)
        self.assertEqual(argv[argv.index('--a-net')+1],actor)
        for flag in ('--a-value-net','--a-mulligan-net','--b-net','--b-value-net','--b-mulligan-net'):
            self.assertEqual(argv[argv.index(flag)+1],M.G8)
    def test_qualification_blocks_are_fresh_and_do_not_reuse_r5_gate_deals(self):
        self.assertEqual(M.PHASES['gate'],(98_280_000_000,'argon-frozen-critic:gate-001',1008))
        self.assertEqual(M.PHASES['confirmation'],(98_290_000_000,'argon-frozen-critic:confirmation-001',1008))
        self.assertEqual(M.CRITIC_MODE,'originalG8')
    def test_no_candidate_cannot_open_fresh_games(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'selected.json';path.write_text(json.dumps({'format':'lorcana-argon-frozen-critic-game-selection/1',
                'complete':True,'valid':True,'status':'no_candidate'}))
            with self.assertRaisesRegex(RuntimeError,'development selection'):M.read_selected(path)
    def test_ledger_root_is_original_r5_and_no_task_repreparation_stage(self):
        text=Path(M.__file__).read_text()
        self.assertIn("BudgetJob(a.out,a.max_seconds,category=a.phase,root=R5)",text)
        self.assertIn("choices=('eval','score')",text)

if __name__=='__main__':unittest.main()
