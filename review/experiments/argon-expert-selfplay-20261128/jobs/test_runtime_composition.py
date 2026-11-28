import copy
import unittest
import teacher_check as T


class RuntimeCompositionTests(unittest.TestCase):
    def identity(self, name):
        return dict(net_file='/' + name + '.json', net_sha256=name + '-header',
                    bin_sha256=name + '-weights', encoder_file='/encoder.json',
                    encoder_sha256='encoder', graph_sha256='same-graph', config={'fixture': True})

    def side(self, actor, critic, opener):
        return dict(kind='az', mulligan=T.S.NATIVE_VALUE_MULLIGAN, redeal='known',
                    redeals=1, gumbel=0, sims=None, scorer=dict(kind='cardnet', **actor),
                    value_scorer=dict(kind='cardnet', extra_hidden_information=False, **critic),
                    mulligan_scorer=dict(kind='cardnet', **opener))

    def setUp(self):
        self.candidate, self.g8 = self.identity('candidate'), self.identity('g8')
        self.run = dict(format='lorcana-rust-eval-run/1', eval_only=True,
                        tasks_sha256='fixed', games=384, verify=True, tasks_with_forbid=0,
                        identical_search_settings=True, pilot_seeds=T.S.SEED_RULE,
                        command=[str(T.BIN)], engine={'fixture': 'frozen'}, workers=4,
                        settings=dict(max_plies=3000, az=dict(sims=64, cpuct=.75,
                            fpu=T.S.NATIVE_FPU, noise=False, move='most visited',
                            immediate_win_guard=dict(enabled=True, version='certified-winning-turn/2',
                                                     max_nodes=1024, max_depth=32))),
                        sides=dict(a=self.side(self.candidate,self.candidate,self.g8),
                                   b=self.side(self.g8,self.g8,self.g8)))

    def validate(self):
        T.validate_composed_run(self.run,'fixed',384,self.candidate,self.g8,T.BIN,{'fixture':'frozen'})

    def test_actual_self_critic_and_g8_openers_are_accepted(self):
        self.validate()

    def test_silent_g8_critic_on_candidate_is_rejected(self):
        self.run['sides']['a']['value_scorer'] = self.side(self.candidate,self.g8,self.g8)['value_scorer']
        with self.assertRaisesRegex(ValueError, 'delegate identity'):
            self.validate()

    def test_candidate_opening_model_is_rejected(self):
        self.run['sides']['a']['mulligan_scorer'] = dict(kind='cardnet', **self.candidate)
        with self.assertRaisesRegex(ValueError, 'delegate identity'):
            self.validate()

    def test_extra_hidden_critic_information_is_rejected(self):
        self.run['sides']['a']['value_scorer']['extra_hidden_information'] = True
        with self.assertRaisesRegex(ValueError, 'visibility/graph'):
            self.validate()

    def test_per_side_search_budget_override_is_rejected(self):
        self.run['sides']['a']['sims'] = 1024
        with self.assertRaisesRegex(ValueError, 'search override'):
            self.validate()

    def test_stale_critic_weights_are_rejected(self):
        self.run['sides']['a']['value_scorer']['bin_sha256'] = 'other-checkpoint'
        with self.assertRaisesRegex(ValueError, 'delegate identity'):
            self.validate()
