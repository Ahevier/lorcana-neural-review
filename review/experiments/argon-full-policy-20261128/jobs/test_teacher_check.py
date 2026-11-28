import copy
import unittest
from teacher_check import validate_teacher_side, teacher_passes, cluster_result


def side(sims):
    identity = dict(net_file='/fixture/g8.json', net_sha256='header', bin_sha256='weights',
                    encoder_file='/fixture/encoder.json', encoder_sha256='encoder', graph_sha256='graph', config={})
    actor = dict(kind='cardnet', **identity)
    delegate = dict(actor, extra_hidden_information=False)
    return identity, dict(kind='az', redeal='known', redeals=1, gumbel=0, sims=sims,
                         mulligan='value:4,4,32', scorer=actor, value_scorer=delegate,
                         mulligan_scorer=copy.deepcopy(delegate))


class TeacherContractTests(unittest.TestCase):
    def test_explicit_teacher_and_student_budgets_are_accepted(self):
        for sims in (64, 1024):
            model, player = side(sims)
            validate_teacher_side(player, model, sims)

    def test_equal64_cannot_masquerade_as1024_teacher(self):
        model, player = side(64)
        with self.assertRaises(ValueError):
            validate_teacher_side(player, model, 1024)

    def test_different_critic_weights_are_rejected(self):
        model, player = side(1024)
        player['value_scorer']['bin_sha256'] = 'other'
        with self.assertRaises(ValueError):
            validate_teacher_side(player, model, 1024)

    def test_hidden_information_delegate_is_rejected(self):
        model, player = side(1024)
        player['value_scorer']['extra_hidden_information'] = True
        with self.assertRaises(ValueError):
            validate_teacher_side(player, model, 1024)

    def test_pass_requires_complete_budget_and_both_thresholds(self):
        self.assertTrue(teacher_passes(384, .52, .50001))
        for values in ((383, .6, .55), (384, .5199, .51), (384, .6, .5), (384, float('nan'), .6)):
            self.assertFalse(teacher_passes(*values))

    def test_cluster_score_requires_all_four_cells(self):
        cells = {(p, start, seat): (1., {}) for p in range(96) for start in (0, 1) for seat in (0, 1)}
        result = cluster_result(cells)
        self.assertEqual(result['score'], 1.)
        self.assertTrue(result['qualifies_for_collection'])
        cells.pop((0, 0, 0))
        with self.assertRaises(ValueError):
            cluster_result(cells)


if __name__ == '__main__':
    unittest.main()
