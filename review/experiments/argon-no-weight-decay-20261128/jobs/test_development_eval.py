"""One-policy-candidate contract, not a new simulator or training test."""
import importlib.util
import math
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent
def module(name,path):
    s=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(s);s.loader.exec_module(v);return v
D=module('r8_development_test_subject',HERE/'development_eval.py')
M=module('r8_selection_test_subject',HERE/'select_games_candidate.py')

class Contract(unittest.TestCase):
    def test_strict_parent_and_half_conditions_are_both_required(self):
        self.assertTrue(M.eligibility(.54,.52,[])['eligible'])
        self.assertFalse(M.eligibility(.52,.52,[])['eligible'])
        self.assertFalse(M.eligibility(.5,.49,[])['eligible'])
        self.assertFalse(M.eligibility(math.nan,.49,[])['eligible'])
    def test_guarded_drop_blocks_and_pass12_difference_is_reporting_only(self):
        self.assertFalse(M.eligibility(.7,.52,['known-win'])['eligible'])
        v=M.eligibility(.54,.52,[])
        self.assertTrue(v['eligible']);self.assertTrue(v['pass12_control_is_diagnostic_only'])
    def test_only_predeclared_cached_controls_are_admitted(self):
        with self.assertRaisesRegex(ValueError,'three predeclared'):D.cached('pass04')
    def test_runtime_retains_g8_critic_and_exact_reused_tasks(self):
        argv=D.D6.eval_command(Path('/fixed/r7.json'),Path('/fixed/native'))
        self.assertEqual(argv[argv.index('--a-value-net')+1],D.D6.G8)
        self.assertEqual(argv[argv.index('--a-mulligan-net')+1],D.D6.G8)
        self.assertEqual(argv[argv.index('--tasks')+1],D.TASKS)

if __name__=='__main__':unittest.main()
