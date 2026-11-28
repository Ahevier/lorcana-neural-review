"""Unit loader_lasting_state (known issue D10, parts 1-4): the guest protocol's `state` carries the lasting
state a position loader needs to rebuild the game the referee has (planner/guest_match.py `state_view`).

A loaded position must be that game's state. The rules name the state that has to survive a rebuild:
- rule 6.1.13.4: a triggered ability a character gained "this turn" is that character's for the turn
  (Mulan - Martial Arts Master's WAY OF THE HERO, Hero Work). The compiled granted ability has no text,
  so `lasting_effects[].abilities` was [""]: the row now names the ability that gave it (`source_ability`);
- rule 6.7.9: an effect that modifies how a card enters play applies as it is played (Powhatan's Staff's
  STEP FORWARD): its `next_entry` row names its ability;
- this turn's play permissions (Remember Me, The Black Cauldron's RISE AND JOIN ME!) name theirs;
- rule 6.2.7.1: floating triggered abilities "exist outside of the bag" until their duration expires
  (Medallion Weights, Next Stop, Olympus, Wisdom of the Willow): `floating` lists them, with the ability
  that created each, the card it came from and the character it is tied to.
`source_ability` is {"card": name, "index": i}, `i` the ability's position in the card's compiled program
(as `used_this_turn` gives it). Each position here is reached by playing the real cards through the
referee's engine. Rules references are to references/rules-2026-10.txt.

Run from the lab root: python3 -B -m unittest rules_tests.test_loader_lasting_state
"""
import unittest

from planner.match import engine_and_cards
from planner.guest_match import state_view

FILLER = 'Abigail & Amelia - Gossiping Geese'


class LoaderLastingState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E, _ = engine_and_cards()
        cls.by = {}
        for cid, c in cls.E.cards.items():
            cls.by.setdefault(c['label'], cid)

    def scen(self, mine, hand=()):
        return self.E.scenario(hands=[[self.by[n] for n in hand], []],
                               boards=[[self.by[n] for n in mine], [self.by[FILLER]]], ink=(9, 9))

    def settle(self, s, target=None):
        E = self.E
        for _ in range(16):
            if not (s.selection or s.bag or s.pending):
                return s
            acts = E.legal_actions(s)
            s = E.step(s, next((a for a in acts if target is not None and a.get('target') == target), acts[0]))
        self.fail('the position did not settle')

    def run_first(self, s, kind, target=None, last=False):
        acts = [a for a in self.E.legal_actions(s) if a['kind'] == kind]
        return self.settle(self.E.step(s, acts[-1] if last else acts[0]), target)

    def lasting(self, s, uid):
        board = state_view(self.E, s, 0, 0)['players'][0]['board']
        return next(b for b in board if b['uid'] == uid)['lasting_effects']

    def test_mulan_granted_ability_names_its_ability(self):
        """Mulan - Martial Arts Master, WAY OF THE HERO: "chosen character gets +2 ¤ and gains
        'Whenever this character challenges another character, draw a card' this turn" (6.1.13.4)."""
        s = self.run_first(self.scen([FILLER], hand=['Mulan - Martial Arts Master']), 'play', target=1)
        row, = self.lasting(s, 1)
        self.assertEqual(row['abilities'], [''])
        self.assertEqual(row['source_ability'], {'card': 'Mulan - Martial Arts Master', 'index': 0})
        self.assertEqual((row['changes'], row['until']), ({'strength': 2}, {'turn': s.turn, 'phase': 'end'}))

    def test_hero_work_granted_ability_names_its_ability(self):
        """Hero Work: "Your Hero characters gain 'Whenever this character challenges another character,
        each opponent loses 1 lore and you gain 1 lore' this turn" (6.1.13.4)."""
        hero = 'Aladdin & Genie - Mischievous Pals'
        self.assertIn('Hero', self.E.cards[self.by[hero]]['classifications'])
        s = self.run_first(self.scen([hero], hand=['Hero Work']), 'play')
        granted = [r for r in self.lasting(s, 1) if r['abilities']]
        self.assertEqual([r['source_ability'] for r in granted], [{'card': 'Hero Work', 'index': 0}])

    def test_powhatans_staff_next_entry_names_its_ability(self):
        """Powhatan's Staff, STEP FORWARD: "The next character you play this turn enters play exerted
        and gains Bodyguard until the start of your next turn" (6.7.9)."""
        s = self.run_first(self.scen(["Powhatan's Staff", FILLER]), 'activate')
        row, = state_view(self.E, s, 0, 0)['player_effects']
        self.assertEqual(row['kind'], 'next_entry')
        self.assertEqual(row['source_ability'], {'card': "Powhatan's Staff", 'index': 0})

    def test_play_permissions_name_their_ability(self):
        """Remember Me: "For the rest of this turn, you may play characters from your discard"; The Black
        Cauldron, RISE AND JOIN ME! (its second ability): "This turn, you may play characters from under
        this item"."""
        s = self.run_first(self.scen([FILLER], hand=['Remember Me']), 'play')
        row, = state_view(self.E, s, 0, 0)['player_effects']
        self.assertEqual((row['kind'], row['zone']), ('play_permission', 'discard'))
        self.assertEqual(row['source_ability'], {'card': 'Remember Me', 'index': 0})
        s = self.run_first(self.scen(['The Black Cauldron', FILLER]), 'activate', last=True)
        row, = state_view(self.E, s, 0, 0)['player_effects']
        self.assertEqual((row['kind'], row['zone'], row['source']), ('play_permission', 'under', 1))
        self.assertEqual(row['source_ability'], {'card': 'The Black Cauldron', 'index': 1})

    def test_floating_abilities_are_listed(self):
        """Medallion Weights, DISCIPLINE AND STRENGTH: "Chosen character gets +2 ¤ this turn. Whenever
        they challenge another character this turn, you may draw a card." Rule 6.2.7.1: the floating
        triggered ability exists until the turn ends, tied to the chosen character (`bound`)."""
        s = self.run_first(self.scen(['Medallion Weights', FILLER]), 'activate', target=2)
        float_, = state_view(self.E, s, 0, 0)['floating']
        self.assertEqual(float_, {'controller': 0, 'source': 1, 'bound': 2, 'once': False,
                                  'source_ability': {'card': 'Medallion Weights', 'index': 0},
                                  'until': {'turn': s.turn, 'phase': 'end'}})

    def test_floating_abilities_of_actions(self):
        """Next Stop, Olympus ("The next time they challenge a character this turn …": once, tied to the
        chosen character) and Wisdom of the Willow (not tied to a character): an action's floating
        ability comes from no card in play (`source` None)."""
        s = self.run_first(self.scen([FILLER], hand=['Next Stop, Olympus']), 'play', target=1)
        float_, = state_view(self.E, s, 0, 0)['floating']
        self.assertEqual((float_['source_ability'], float_['source'], float_['bound'], float_['once']),
                         ({'card': 'Next Stop, Olympus', 'index': 0}, None, 1, True))
        s = self.run_first(self.scen([FILLER], hand=['Wisdom of the Willow']), 'play')
        float_, = state_view(self.E, s, 0, 0)['floating']
        self.assertEqual((float_['source_ability'], float_['bound'], float_['once']),
                         ({'card': 'Wisdom of the Willow', 'index': 0}, None, False))


if __name__ == '__main__':
    unittest.main()
