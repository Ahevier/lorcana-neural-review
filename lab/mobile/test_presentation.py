"""Check that interaction hints preserve the rules engine's choices."""
from pathlib import Path
from types import SimpleNamespace
import unittest

from build import bundle, ROOT
from presentation import action_view, interaction_view
from server import App, Table


class PresentationChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = App()

    def test_bundled_client_is_current(self):
        self.assertTrue((ROOT / 'app.js').read_text()==bundle(), 'Client bundle is stale; run python3 mobile/build.py.')

    def test_targets_and_payments_preserve_exact_legal_actions(self):
        t = Table(self.app.engine, self.app.images, ['Amber', 'Steel'], seed=7)
        t.state = self.app.engine.scenario(
            hands=[['card:197', 'card:12'], []],
            boards=[['card:12'], [{'card': 'card:52', 'ready': False}]],
            decks=[['card:12'] * 4, ['card:12'] * 4], ink=(4, 4))
        t.opening = False
        snap = t.snapshot()
        legal = t.engine.legal_actions(t.state)
        self.assertTrue(any(a['kind'] == 'challenge' for a in legal))
        self.assertEqual([v['id'] for v in snap['actions']], list(range(len(legal))))
        for action, view in zip(legal, snap['actions']):
            self.assertEqual(view['kind'], action['kind'])
            self.assertEqual(view['target'], action.get('target'))
            self.assertEqual(view['to_target'], action.get('to_target'))
        # Play a targeted action, then verify its effect is offered as a target
        # choice rather than silently resolved by the presentation layer.
        play = next(a for a in legal if a['kind'] == 'play' and a['index'] == 0)
        t.apply(play, 0)
        resolution = t.snapshot()
        self.assertTrue(resolution['interaction']['required'])
        self.assertIsNone(resolution['interaction']['auto_action'])
        self.assertTrue(resolution['interaction']['target_ids'])

    def test_optional_decisions_are_never_auto_accepted(self):
        state = SimpleNamespace(selection=None, pending=[{}], bag=[], singing=None)
        for action in [{'kind': 'resolve', 'accept': True}, {'kind': 'resolve', 'target': 8},
                       {'kind': 'resolve', 'amount': 0}, {'kind': 'vm_pay', 'accept': True}]:
            self.assertIsNone(interaction_view(state, [action], [{'family': 'x', 'target': None}], False)['auto_action'])
        self.assertEqual(interaction_view(state, [{'kind': 'resolve_action'}], [{'family': 'x', 'target': None}], False)['auto_action'], 0)

    def test_choice_art_only_uses_observed_cards(self):
        obs = {'selection': {'zone': 'hand', 'zone_owner': 1},
               'players': [{'hand': ['card:12'], 'discard': []}, {'hand': None, 'discard': []}]}
        hidden = action_view({'kind': 'vm_discard', 'index': 0}, 0, 'Choose card', obs)
        self.assertIsNone(hidden['choice_card'])
        obs['selection']['visible_cards'] = ['card:52']
        shown = action_view({'kind': 'vm_discard', 'index': 0}, 0, 'Choose card', obs)
        self.assertEqual(shown['choice_card'], 'card:52')

    def test_additional_costs_are_flagged_for_explicit_display(self):
        view = action_view({'kind': 'play', 'index': 0, 'extra_costs': [{'kind': 'discard', 'values': [1]}]}, 0,
                           'Play card · discard another card', {})
        self.assertTrue(view['has_extra_costs'])


if __name__ == '__main__':
    unittest.main()
