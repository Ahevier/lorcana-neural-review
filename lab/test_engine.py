from copy import deepcopy
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from engine import Engine, IllegalAction, UnsupportedCard
from rules_catalog import compile_catalog, compile_effect, load_catalog, save_catalog
from search import plan, random_deck, run_match
import random


class EngineChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = compile_catalog()
        cls.engine = Engine(cls.catalog)
        cls.ids = {c['label']: cid for cid, c in cls.engine.cards.items()}
        cls.queen = cls.ids['The Queen - Wicked and Vain']
        cls.lefou = cls.ids['LeFou - Instigator']
        cls.elsa = cls.ids['Elsa - Exploring the Unknown']
        cls.filler = next(cid for cid, c in cls.engine.cards.items() if not c['effects'] and not c['keywords'] and c['type'] == 'Character' and c['inkable'])

    def resolve(self, s, target=None, skip=False):
        candidates = self.engine.legal_actions(s)
        a = next(a for a in candidates if (a.get('skip', False) if skip else not a.get('skip') and not a.get('alternative')) and (target is None or a.get('target') == target))
        return self.engine.step(s, a)

    def test_new_characters_cannot_quest_or_exert_activate(self):
        s = self.engine.scenario(hands=[[self.queen], []], ink=(5, 0))
        s = self.engine.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        self.assertFalse(any(a['kind'] in {'quest', 'activate'} for a in self.engine.legal_actions(s)))

    def test_ink_is_once_per_turn_and_ready_immediately(self):
        s = self.engine.scenario(hands=[[self.filler, self.filler], []])
        s = self.engine.step(s, {'kind': 'ink', 'index': 0})
        self.assertEqual(s.players[0].ready_ink, 1)
        self.assertFalse(any(a['kind'] == 'ink' for a in self.engine.legal_actions(s)))

    def test_illegal_action_leaves_input_unchanged(self):
        s = self.engine.scenario(hands=[[self.queen], []])
        before = s.key()
        with self.assertRaises(IllegalAction):
            self.engine.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        self.assertEqual(before, s.key())

    def test_ready_allows_second_activation_but_not_quest(self):
        s = self.engine.scenario(hands=[[self.lefou], []], boards=[[self.queen], []],
                                 decks=[[self.filler] * 5, []], ink=(2, 0))
        s = self.engine.step(s, {'kind': 'activate', 'source': 1, 'effect': 0})
        self.assertTrue(s.pending)
        self.assertFalse(s.bag)
        s = self.resolve(s)
        s = self.engine.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.resolve(s, target=1)
        actions = self.engine.legal_actions(s)
        self.assertIn({'kind': 'activate', 'source': 1, 'effect': 0}, actions)
        self.assertNotIn({'kind': 'quest', 'source': 1}, actions)
        s = self.engine.step(s, {'kind': 'activate', 'source': 1, 'effect': 0})
        s = self.resolve(s)
        self.assertEqual(s.players[0].drawn, 2)

    def test_ready_does_not_remove_drying(self):
        s = self.engine.scenario(hands=[[self.lefou], []],
                                 boards=[[{'card': self.queen, 'dry': False, 'ready': False}], []], ink=(2, 0))
        s = self.engine.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.resolve(s, target=1)
        self.assertFalse(any(a['kind'] == 'activate' and a['source'] == 1 for a in self.engine.legal_actions(s)))

    def test_optional_draw_can_be_declined(self):
        s = self.engine.scenario(hands=[[self.elsa], []], ink=(3, 0))
        s = self.engine.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.resolve(s, skip=True)
        self.assertIsNone(s.winner)

    def test_empty_deck_loses_at_own_turn_end_under_current_rules(self):
        s = self.engine.scenario(boards=[[self.queen], []])
        s = self.engine.step(s, {'kind': 'activate', 'source': 1, 'effect': 0})
        s = self.resolve(s)
        self.assertIsNone(s.winner)
        s = self.engine.step(s, {'kind': 'end'})
        self.assertEqual(s.winner, 1)

    def test_twenty_lore_wins_before_quest_triggers(self):
        s = self.engine.scenario(boards=[[self.queen], []], lore=(19, 0))
        s = self.engine.step(s, {'kind': 'quest', 'source': 1})
        self.assertEqual(s.winner, 0)
        self.assertEqual(self.engine.legal_actions(s), [])

    def test_ward_prevents_opposing_selection_but_not_own(self):
        ward = next(cid for cid, c in self.engine.cards.items() if 'Ward' in c['keywords'])
        s = self.engine.scenario(boards=[[self.queen], [ward]])
        self.assertNotIn(2, self.engine.targets(s, 'character', 0, 1))
        self.assertIn(2, self.engine.targets(s, 'character', 1, 2))

    def keyword_engine(self, left=None, right=None, third=None):
        """Synthetic semantic fixtures, not claims about printed card keywords."""
        catalog = deepcopy(self.catalog)
        for cid, keywords in [(self.queen, left), (self.lefou, right), (self.filler, third)]:
            if keywords is not None:
                catalog['definitions'][cid]['keywords'] = keywords
        return Engine(catalog)

    def test_rush_allows_challenge_while_drying_but_not_quest(self):
        e = self.keyword_engine(left={'Rush': 1})
        s = e.scenario(boards=[[{'card': self.queen, 'dry': False}], [{'card': self.lefou, 'ready': False}]])
        actions = e.legal_actions(s)
        self.assertIn({'kind': 'challenge', 'source': 1, 'target': 2}, actions)
        self.assertNotIn({'kind': 'quest', 'source': 1}, actions)

    def test_evasive_and_alert_challenge_filter(self):
        e = self.keyword_engine(left={}, right={'Evasive': 1})
        s = e.scenario(boards=[[self.queen], [{'card': self.lefou, 'ready': False}]])
        self.assertFalse(any(a['kind'] == 'challenge' for a in e.legal_actions(s)))
        e = self.keyword_engine(left={'Alert': 1}, right={'Evasive': 1})
        self.assertIn({'kind': 'challenge', 'source': 1, 'target': 2}, e.legal_actions(s))

    def test_bodyguard_redirects_only_when_exerted_and_eligible(self):
        e = self.keyword_engine(third={'Bodyguard': 1}, right={})
        s = e.scenario(boards=[[self.queen], [{'card': self.lefou, 'ready': False}, {'card': self.filler, 'ready': False}]])
        targets = [a['target'] for a in e.legal_actions(s) if a['kind'] == 'challenge']
        self.assertEqual(targets, [3])
        s.players[1].board[1].ready = True
        self.assertIn({'kind': 'challenge', 'source': 1, 'target': 2}, e.legal_actions(s))

    def test_reckless_blocks_quest_and_end_when_challenge_possible(self):
        e = self.keyword_engine(left={'Reckless': 1}, right={})
        s = e.scenario(boards=[[self.queen], [{'card': self.lefou, 'ready': False}]])
        actions = e.legal_actions(s)
        self.assertFalse(any(a['kind'] in {'quest', 'end'} for a in actions))
        s.players[1].board[0].ready = True
        self.assertIn({'kind': 'end'}, e.legal_actions(s))

    def test_resist_reduces_damage_and_challenger_only_applies_attacking(self):
        e = self.keyword_engine(left={'Challenger': 2}, right={'Resist': 2, 'Challenger': 9})
        # Use high willpower to inspect simultaneous damage before either leaves.
        e.cards[self.lefou]['willpower'] = 20
        e.cards[self.queen]['willpower'] = 20
        s = e.scenario(boards=[[self.queen], [{'card': self.lefou, 'ready': False}]])
        s = e.step(s, {'kind': 'challenge', 'source': 1, 'target': 2})
        self.assertEqual(s.players[1].board[0].damage, 4)
        self.assertEqual(s.players[0].board[0].damage, 2)

    def test_compiler_rejects_unparsed_conditions_and_missing_keyword_values(self):
        self.assertIsNone(compile_effect({'type': 'triggered', 'effect': 'When you play this character, if you have exactly 3 cards with the same cost in your hand, draw a card.'}))
        self.assertIsNone(compile_effect({'type': 'keyword', 'keyword': 'Resist'}))
        self.assertIsNone(compile_effect({'type': 'activated', 'effect': 'Draw a card.', 'costs': ['Banish an item']}))

    def test_combat_damage_is_simultaneous_and_persists(self):
        s = self.engine.scenario(boards=[[self.queen], [{'card': self.queen, 'dry': True, 'ready': False, 'damage': 1}]])
        s = self.engine.step(s, {'kind': 'challenge', 'source': 1, 'target': 2})
        self.assertEqual(s.players[0].board[0].damage, 4)
        self.assertFalse(s.players[1].board)
        self.assertEqual(s.players[1].discard, [self.queen])

    def test_leaves_trigger_survives_source_departure(self):
        olaf = self.ids['Olaf - Helping Hand']
        fire = self.ids['Dragon Fire']
        s = self.engine.scenario(hands=[[fire], []], boards=[[olaf, self.queen], []], ink=(5, 0))
        s = self.engine.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.resolve(s, target=1)
        self.assertTrue(s.bag)
        s = self.resolve(s, target=2)
        self.assertIn(self.queen, s.players[0].hand)
        self.assertEqual(s.players[0].discard, [olaf, fire])

    def test_starting_player_skips_only_first_draw(self):
        deck = random_deck(self.engine.cards, ['Amethyst', 'Ruby'], random.Random(2))
        s = self.engine.new_game([deck, deck], seed=42)
        self.assertEqual([len(p.hand) for p in s.players], [7, 7])
        s = self.engine.step(s, {'kind': 'end'})
        self.assertEqual([len(p.hand) for p in s.players], [7, 8])
        s = self.engine.step(s, {'kind': 'end'})
        self.assertEqual([len(p.hand) for p in s.players], [8, 8])

    def test_can_win_before_turn_end_with_empty_deck(self):
        s = self.engine.scenario(boards=[[self.queen], []], lore=(19, 0))
        s = self.engine.step(s, {'kind': 'quest', 'source': 1})
        self.assertEqual(s.winner, 0)

    def test_unknown_effect_excludes_whole_card(self):
        # Today's complete pool must still reject a card if any one clause
        # becomes unrecognized; do not require today's real pool to have gaps.
        source=self.engine.cards[self.queen]['effects'][0]['source_text']
        original=compile_effect
        def unrecognized(ability):
            return None if ability.get('fullText')==source else original(ability)
        with patch('rules_catalog.compile_effect',side_effect=unrecognized):
            catalog=compile_catalog()
        self.assertNotIn(self.queen,catalog['definitions'])
        self.assertIn(self.queen,{c['id'] for c in catalog['excluded']})
        self.assertEqual(catalog['counts']['eligible_cards'],self.catalog['counts']['eligible_cards'])
        with self.assertRaises(UnsupportedCard):
            Engine(catalog).scenario(boards=[[self.queen],[]])
        with self.assertRaises(UnsupportedCard):
            self.engine.new_game([['not-supported'] * 60] * 2)

    def test_deck_construction_rejects_duplicate_limit_and_colors(self):
        self.assertTrue(self.engine.validate_deck([self.queen] * 60))
        deck = random_deck(self.engine.cards, ['Amethyst', 'Ruby'], random.Random(3))
        self.assertEqual(self.engine.validate_deck(deck), [])
        amber = next(cid for cid, c in self.engine.cards.items() if c['colors'] == ['Amber'])
        deck[0] = amber
        self.assertTrue(self.engine.validate_deck(deck))

    def test_planner_discovers_sequence_without_combo_templates(self):
        s = self.engine.scenario(hands=[[self.lefou], []], boards=[[self.queen], []],
                                 decks=[[self.filler] * 10, []], ink=(2, 0))
        result = plan(self.engine, s, depth=6, width=80)
        self.assertEqual(result['draw_delta'], 2)
        for a in result['actions']:
            s = self.engine.step(s, a)
        self.assertFalse(s.bag or s.pending)
        self.assertEqual(s.players[0].drawn, 2)

    def test_observation_hides_private_information(self):
        s = self.engine.scenario(hands=[[self.queen], [self.lefou]], decks=[[self.filler], [self.queen]])
        obs = self.engine.observation(s, 0)
        self.assertIsNone(obs['players'][1]['hand'])
        self.assertNotIn('deck', obs['players'][0])
        self.assertNotIn('deck', obs['players'][1])
        self.assertNotIn('inkwell', obs['players'][0])

    def test_ontology_export_round_trip_and_tamper_detection(self):
        path = save_catalog(self.catalog)
        self.assertEqual(load_catalog(path), self.catalog)
        data = json.loads(path.read_text())
        data['@graph'][0]['program']['@value']['cost'] += 1
        with tempfile.TemporaryDirectory() as folder:
            corrupt = Path(folder) / 'graph.jsonld'
            corrupt.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                load_catalog(corrupt)

    def test_seeded_matches_replay_exactly_and_ignore_labels(self):
        deck = random_deck(self.engine.cards, ['Amethyst', 'Ruby'], random.Random(6))
        first = run_match(self.engine, [deck, deck], 17)
        second = run_match(self.engine, [deck, deck], 17)
        self.assertEqual(first, second)
        renamed = deepcopy(self.catalog)
        for c in renamed['definitions'].values():
            c['label'] = 'unrelated label'
        third = run_match(Engine(renamed), [deck, deck], 17)
        self.assertEqual(first, third)


if __name__ == '__main__':
    unittest.main()
