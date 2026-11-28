"""Behavioral checks for discovery boundaries, using the downloaded source snapshot."""
from copy import deepcopy
import json
import unittest

import lab


class DiscoveryChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((lab.ROOT / 'data/allCards.json').read_text())
        cls.cards = lab.normalize(cls.raw, 'Infinity', '2026-11-14')
        cls.found = lab.discover(cls.cards)

    def pair(self, first, second, family):
        return [c for c in self.found if c['cards'] == [first, second] and c['family'] == family]

    def test_bounce_finds_both_leave_and_replay_reward(self):
        hit, = self.pair('Madam Mim - Snake', 'Merlin - Rabbit', 'bounce_and_replay')
        self.assertEqual(hit['local_payoff']['target_reward_occurrences'], 2)
        self.assertTrue(any('4 available ink' in r for r in hit['requirements']))
        self.assertEqual(hit['novelty'], 'not_assessed')

    def test_quest_prohibition_still_allows_exert_draw(self):
        hit, = self.pair('LeFou - Instigator', 'The Queen - Wicked and Vain', 'ready_and_reuse')
        self.assertIn('target_cannot_quest_this_turn', hit['requirements'])
        self.assertTrue(any('dry' in r for r in hit['requirements']))

    def test_ready_does_not_bypass_quest_prohibition(self):
        self.assertFalse(self.pair('LeFou - Instigator', 'Merlin - Profoundly Curious', 'ready_and_reuse'))

    def test_unparsed_condition_is_not_silently_dropped(self):
        a = {'type': 'triggered', 'effect': 'When you play this character, if you have an item in play, draw a card.'}
        self.assertEqual(lab.interpret(a)['status'], 'unmodeled')

    def test_extra_cost_is_not_silently_dropped(self):
        a = {'type': 'activated', 'effect': 'Draw a card.', 'costs': ['⟳', '2 ⬡']}
        self.assertEqual(lab.interpret(a)['status'], 'unmodeled')

    def test_reprint_restores_legality_without_duplicate_identity(self):
        cards = lab.normalize(self.raw, 'Core', '2026-11-14')
        queen = [c for c in cards if c['name'] == 'The Queen - Wicked and Vain']
        self.assertEqual(len(queen), 1)
        self.assertEqual(len({c['name'] for c in cards}), len(cards))

    def test_future_unreleased_and_banned_printings_excluded(self):
        c = next(c for c in self.raw['cards'] if c['fullName'] == 'Merlin - Rabbit')
        self.assertTrue(lab.available(c, 'Infinity', '2026-11-14'))
        future = deepcopy(c)
        future['allowedInTournamentsFromDate'] = '2027-01-01'
        self.assertFalse(lab.available(future, 'Infinity', '2026-11-14'))
        banned = deepcopy(c)
        banned['allowedInFormats']['Infinity']['bannedSinceDate'] = '2026-01-01'
        self.assertFalse(lab.available(banned, 'Infinity', '2026-11-14'))
        self.assertFalse(lab.available(c, 'Core', '2026-11-14'))

    def test_three_color_candidate_excluded(self):
        cards = deepcopy(self.cards)
        for c in cards:
            if c['name'] == 'Madam Mim - Snake':
                c['colors'] = ['Amber', 'Steel']
        found = lab.discover(cards)
        self.assertFalse(any(c['cards'] == ['Madam Mim - Snake', 'Merlin - Rabbit'] for c in found))

    def test_graph_references_resolve(self):
        graph = lab.graph(self.cards, self.found)
        ids = {n['@id'] for n in graph['@graph']}
        self.assertEqual(len(ids), len(graph['@graph']))
        for node in graph['@graph']:
            for value in node.values():
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict) and '@id' in item:
                            self.assertIn(item['@id'], ids)


if __name__ == '__main__':
    unittest.main()
