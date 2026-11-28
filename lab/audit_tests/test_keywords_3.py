"""Keyword audit 3: Challenger, Resist, Reckless, Rush and Vanish (rules 8.5, 8.7, 8.8, 8.9, 8.14).

Each test runs real Core cards in the lab's Python engine and checks one rule case against the
official rules (references/rules-2026-10.txt). Only behaviour that follows the rules is pinned.
Deviations (Python or Rust) are described in data/keyword-notes/3.json, not pinned.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_keywords_3

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import LAB
from engine import Engine, UnsupportedCard, validate_programs
from rules_catalog import load_catalog

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


def exerted(card):
    """An exerted, dry permanent (a scenario dict defaults to ready and drying)."""
    return {'card': card, 'ready': False, 'dry': True}


def drying(card, ready=True):
    """A permanent played this turn (not dry, rule 1.7.5)."""
    return {'card': card, 'ready': ready, 'dry': False}


class KeywordCase(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        ids = {d['label']: k for k, d in self.e.cards.items()}
        self.c = ids.__getitem__
        self.filler = self.c('Li Shang - Seasoned Strategist')       # vanilla 2/4
        # Vanilla bodies.
        self.MANNY = self.c('Headless Manhorse - Manny')             # 5 str / 10 wp, no text
        self.PC = self.c('Prince Charming - Searching for Answers')  # 1 / 5, Hero, no text
        self.TOMAGO = self.c('Go Go Tomago - Working Late')           # 2 / 6, Hero, no text
        self.CLUB = self.c("Fat Cat's Club - Seedy Headquarters")    # location, 6 wp, no text
        self.PEGASUS = self.c('Pegasus - Searching High and Low')    # Evasive 6 / 7

    # ---------- helpers ----------
    def scen(self, hands=([], []), boards=([], []), ink=(0, 0)):
        decks = [[self.filler] * 8, [self.filler] * 8]
        return self.e.scenario(hands=[list(h) for h in hands], boards=[list(b) for b in boards], decks=decks, ink=ink)

    def acts(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def settle(self, s):
        for _ in range(60):
            if not (s.pending or s.bag or s.selection):
                return s
            s = self.e.step(s, self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def pick(self, s, **match):
        for a in self.e.legal_actions(s):
            if all(a.get(k) == v for k, v in match.items()):
                return self.e.step(s, a)
        self.fail(f'no {match} in {self.e.legal_actions(s)}')

    def play(self, s, index=0, **target):
        s = self.e.step(s, {'kind': 'play', 'index': index, 'exerted': False})
        if target:
            s = self.pick(s, **target)
        return self.settle(s)

    def challenge(self, s, source, target):
        return self.settle(self.e.step(s, {'kind': 'challenge', 'source': source, 'target': target}))

    def end_turn(self, s):
        return self.settle(self.e.step(s, {'kind': 'end'}))

    def can_end(self, s):
        return bool(self.acts(s, 'end'))

    def challenges_of(self, s, uid):
        return sorted(a['target'] for a in self.acts(s, 'challenge') if a['source'] == uid)

    def quests_of(self, s, uid):
        return [a for a in self.acts(s, 'quest') if a['source'] == uid]

    def perm(self, s, uid):
        return self.e.find(s, uid)[1]

    def damage(self, s, uid):
        return self.perm(s, uid).damage


class ChallengerKeyword(KeywordCase):
    """8.5.1 "While this character is challenging, they get +N ¤." 8.5.2, 8.1.2, 4.6.6.1, 4.6.8, 6.6.1.2."""

    def setUp(self):
        super().setUp()
        self.LI = self.c('Li Shang - Solemn Son')               # 2 / 5, Challenger +2, no other text
        self.CLAW = self.c('Clawhauser - Donut Detective')       # 5 / 6, Challenger +2
        self.IAGO = self.c("Iago - Stompin' Mad")                # 0 / 2, Challenger +5
        self.SWORD = self.c('Swordplay')                         # action 1: chosen character gains Challenger +3 this turn
        self.PHIL = self.c('Philoctetes - No-Nonsense Instructor')  # Your Hero characters gain Challenger +1
        self.DISTRACT = self.c('Distract')                       # action 2: chosen character gets -2 ¤ this turn
        self.WYVERN = self.c('Castle Wyvern - Above the Clouds')  # Characters gain Challenger +1 and Resist +1 while here
        self.ANGELA = self.c('Angela - Night Warrior')           # may give chosen character Challenger +2 and Resist +2 until the start of your next turn

    def test_8_5_1_printed_challenger_adds_to_the_damage_the_challenger_deals(self):
        s = self.scen(boards=[[self.LI], [exerted(self.MANNY)]])
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 4, 'Li Shang deals 2 + Challenger 2')

    def test_8_5_1_challenger_is_not_part_of_strength_outside_a_challenge(self):
        s = self.scen(boards=[[self.LI], []])
        li = self.perm(s, 1)
        self.assertEqual(self.e.keywords(s, li).get('Challenger'), 2)
        self.assertEqual(self.e.stat(li, 'strength', s), 2, 'only "while this character is challenging"')

    def test_8_5_2_a_character_being_challenged_gets_no_challenger_bonus(self):
        s = self.scen(boards=[[self.MANNY], [exerted(self.CLAW)]])
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 1), 5, "Clawhauser deals his 5 ¤ only; Challenger +2 doesn't apply to the challenged")

    def test_8_1_2_printed_and_granted_challenger_stack(self):
        s = self.scen(hands=[[self.SWORD], []], boards=[[self.LI], [exerted(self.MANNY)]], ink=(1, 0))
        s = self.play(s, target=1)
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)).get('Challenger'), 5)
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 7, '2 ¤ + Challenger 2 + Challenger 3')

    def test_8_1_2_two_granted_instances_stack(self):
        s = self.scen(hands=[[self.SWORD, self.SWORD], []], boards=[[self.TOMAGO], [exerted(self.MANNY)]], ink=(2, 0))
        s = self.play(s, target=1)
        s = self.play(s, target=1)
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 8, '2 ¤ + Challenger 3 + Challenger 3')

    def test_8_1_2_two_copies_of_a_static_grant_stack(self):
        s = self.scen(boards=[[self.TOMAGO, self.PHIL, self.PHIL], [exerted(self.MANNY)]])
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)).get('Challenger'), 2)
        s = self.challenge(s, 1, 4)
        self.assertEqual(self.damage(s, 4), 4, 'Go Go Tomago (Hero) 2 ¤ + Challenger 1 + Challenger 1')

    def test_6_4_2_3_static_challenger_ends_when_its_source_leaves_play(self):
        s = self.scen(hands=[[self.c('Smash')], []], boards=[[self.TOMAGO, self.PHIL], [exerted(self.MANNY)]], ink=(3, 0))
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)).get('Challenger'), 1)
        s = self.play(s, target=2)   # Smash: deal 3 damage to Philoctetes (3 wp): banished
        self.assertIsNone(self.perm(s, 2))
        self.assertNotIn('Challenger', self.e.keywords(s, self.perm(s, 1)))
        s = self.challenge(s, 1, 3)
        self.assertEqual(self.damage(s, 3), 2)

    def test_4_6_4_5_challenger_applies_for_the_whole_challenge_and_ends_with_it(self):
        # "While challenging" starts at 4.6.4.5 and ends at 4.6.7: with Beast's Castle - Winter
        # Gardens' SNOWBALL STANDOFF waiting in the bag, Li Shang already has 2 + 2 ¤; after the
        # challenge he is back to 2.
        gardens = self.c("Beast's Castle - Winter Gardens")
        s = self.scen(boards=[[gardens, {'card': self.LI, 'location': 1, 'dry': True}], [exerted(self.PC)]])
        s = self.e.step(s, {'kind': 'challenge', 'source': 2, 'target': 3})
        self.assertTrue(s.bag and s.challenge)
        self.assertEqual(self.e.stat(self.perm(s, 2), 'strength', s), 4)
        s = self.settle(s)
        self.assertIsNone(s.challenge)
        self.assertEqual(self.damage(s, 3), 4)
        self.assertEqual(self.e.stat(self.perm(s, 2), 'strength', s), 2)

    def test_4_6_8_challenger_applies_when_challenging_a_location(self):
        s = self.scen(boards=[[self.LI], [self.CLUB]])
        self.assertEqual(self.challenges_of(s, 1), [2])
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 4)

    def test_6_6_1_2_challenger_combines_with_a_negative_strength_modifier(self):
        # Iago 0 ¤, Challenger +5, gets -2 ¤: all modifiers combine (6.6.1.2) to 3; 4.6.6.1 counts
        # only a negative total as 0.
        s = self.scen(hands=[[self.DISTRACT], []], boards=[[self.IAGO], [exerted(self.MANNY)]], ink=(2, 0))
        s = self.play(s, target=1)
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 3)

    def test_6_1_13_5_challenger_while_here_from_a_location(self):
        s = self.scen(boards=[[self.WYVERN, {'card': self.TOMAGO, 'location': 1, 'dry': True}], [exerted(self.MANNY)]])
        s = self.challenge(s, 2, 3)
        self.assertEqual(self.damage(s, 3), 3, '2 ¤ + Challenger 1 while here')
        self.assertEqual(self.damage(s, 2), 4, '5 - Resist 1 while here')

    def test_6_1_13_4_challenger_this_turn_ends_with_the_turn(self):
        s = self.scen(hands=[[self.SWORD], []], boards=[[self.LI], [self.MANNY]], ink=(1, 0))
        s = self.play(s, target=1)
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        s = self.settle(self.pick(s, kind='quest', source=2))   # exert Manny
        s = self.end_turn(s)
        self.assertEqual(s.active, 0)
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)).get('Challenger'), 2)
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 4, 'Swordplay\'s +3 ended with the turn')

    def test_6_1_13_3_challenger_until_the_start_of_your_next_turn(self):
        # Angela - Night Warrior SHADOW POWER on Li Shang: Challenger +2 and Resist +2.
        s = self.scen(hands=[[self.ANGELA], []], boards=[[self.LI], [exerted(self.MANNY)]], ink=(4, 0))
        s = self.play(s, target=1)
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)), {'Challenger': 4, 'Resist': 2})
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 6, '2 ¤ + Challenger 2 + Challenger 2')
        self.assertEqual(self.damage(s, 1), 3, '5 - Resist 2')


class ResistKeyword(KeywordCase):
    """8.8.1 "Damage that would be dealt to this character or location is reduced by N." 8.8.2, 8.8.3, 1.9.4, 1.9.5."""

    def setUp(self):
        super().setUp()
        self.MAUDIE = self.c('Maudie - Exasperated Nursemaid')   # 2 / 5, Resist +1, no other text
        self.FIRE = self.c('Fire the Cannons!')                  # action 1: deal 2 damage to chosen character
        self.PIERCE = self.c('Piercing Attack')                  # deal 2 ... can't be reduced by Resist
        self.POTION = self.c('Potion of Malice')                 # ⟳, 1 ⬡ — Put 1 damage counter on chosen character
        self.BELLE = self.c('Belle - Untrained Mystic')          # move up to 1 damage counter from chosen character to chosen opposing character
        self.MERIDA = self.c('Merida - Formidable Archer')       # Whenever one of your actions deals damage to an opposing character, deal 2 damage to that character
        self.NEARLY = self.c('Nearly Indestructible')            # chosen character of yours gains Resist +2 until the start of your next turn
        self.MRSI = self.c('Mrs. Incredible - Determined Rescuer')  # Your characters gain Resist +1
        self.FATCAT = self.c('Fat Cat - Criminal Businessman')   # Your locations gain Resist +1

    def test_8_8_1_resist_reduces_challenge_damage_to_the_challenged_character(self):
        s = self.scen(boards=[[self.MANNY], [exerted(self.MAUDIE)]])
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 4)

    def test_8_8_1_resist_reduces_challenge_damage_to_the_challenger(self):
        s = self.scen(boards=[[self.MAUDIE], [exerted(self.MANNY)]])
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 1), 4)
        self.assertEqual(self.damage(s, 2), 2, "Resist doesn't change the damage Maudie deals")

    def test_8_8_1_resist_reduces_damage_an_effect_deals(self):
        s = self.scen(hands=[[self.FIRE], []], boards=[[], [self.MAUDIE]], ink=(1, 0))
        s = self.play(s, target=1)
        self.assertEqual(self.damage(s, 1), 1)

    def test_1_2_1_damage_that_cant_be_reduced_by_resist(self):
        s = self.scen(hands=[[self.PIERCE], []], boards=[[], [self.MAUDIE]], ink=(2, 0))
        s = self.play(s, target=1)
        self.assertEqual(self.damage(s, 1), 2)

    def test_8_8_3_put_damage_counters_are_not_reduced(self):
        s = self.scen(boards=[[self.POTION], [self.MAUDIE]], ink=(1, 0))
        s = self.e.step(s, {'kind': 'activate', 'source': 1, 'effect': 0})
        s = self.settle(self.pick(s, target=2))
        self.assertEqual(self.damage(s, 2), 1)

    def test_8_8_3_moved_damage_counters_are_not_reduced(self):
        s = self.scen(hands=[[self.BELLE], []], boards=[[{'card': self.PC, 'dry': True, 'damage': 1}], [self.MAUDIE]], ink=(3, 0))
        s = self.e.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.settle(self.pick(s, target=1, to_target=2, amount=1))
        self.assertEqual(self.damage(s, 1), 0)
        self.assertEqual(self.damage(s, 2), 1)

    def test_8_1_2_printed_and_granted_resist_stack(self):
        s = self.scen(hands=[[self.NEARLY], []], boards=[[exerted(self.MAUDIE)], [self.MANNY]], ink=(1, 0))
        s = self.play(s, target=1)
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)).get('Resist'), 3)
        s = self.end_turn(s)
        self.assertEqual(self.challenges_of(s, 2), [1])
        s = self.challenge(s, 2, 1)
        self.assertEqual(self.damage(s, 1), 2, '5 - Resist 3 during the opponent\'s turn')

    def test_8_1_2_two_copies_of_a_static_resist_grant_stack(self):
        s = self.scen(boards=[[self.MANNY], [exerted(self.MAUDIE), self.MRSI, self.MRSI]])
        self.assertEqual(self.e.keywords(s, self.perm(s, 2)).get('Resist'), 3)
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 2)

    def test_8_8_1_resist_on_a_location(self):
        s = self.scen(boards=[[self.MANNY], [self.CLUB, self.FATCAT]])
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 4)

    def test_8_8_1_timed_resist_on_a_location(self):
        # The Game's Afoot!: two characters move to Fat Cat's Club; "That location gains Resist +2
        # until the start of your next turn." The opponent's Manny (5 ¤) challenges it: 3.
        afoot = self.c("The Game's Afoot!")
        s = self.scen(hands=[[afoot], []], boards=[[self.CLUB, {'card': self.TOMAGO, 'dry': True}, {'card': self.TOMAGO, 'dry': True}], [self.MANNY]], ink=(4, 0))
        s = self.e.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.pick(s, kind='resolve_action')
        s = self.pick(s, kind='vm_move_character', target=2)
        s = self.pick(s, kind='vm_move_character', target=3)
        s = self.settle(self.pick(s, kind='vm_move_location', target=1))
        self.assertEqual([self.perm(s, 2).location, self.perm(s, 3).location], [1, 1])
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)).get('Resist'), 2)
        s = self.end_turn(s)
        s = self.challenge(s, 4, 1)
        self.assertEqual(self.damage(s, 1), 3)

    def test_8_8_2_damage_reduced_below_zero_places_no_counters(self):
        s = self.scen(boards=[[self.PC], [{'card': self.MAUDIE, 'ready': False, 'dry': True, 'damage': 1}, self.MRSI]])
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 1, '1 ¤ against Resist 2: no damage, and no damage removed')

    def test_1_9_5_resisted_damage_still_counts_as_dealt(self):
        # The 1.9.5 example: an action's damage reduced by Resist still "deals" damage, so Merida's
        # STEADY AIM triggers. Maudie (Resist +1) takes 2 - 1 = 1, then STEADY AIM's 2 - 1 = 1.
        s = self.scen(hands=[[self.FIRE], []], boards=[[self.MERIDA], [self.MAUDIE]], ink=(1, 0))
        s = self.play(s, target=2)
        self.assertEqual(self.damage(s, 2), 2)

    def test_1_9_5_damage_reduced_to_zero_is_still_dealt(self):
        # Maudie with Resist 2 (Mrs. Incredible): Fire the Cannons! deals 2, she takes 0; the
        # action still dealt damage, so STEADY AIM triggers (its 2 is reduced to 0 too).
        s = self.scen(hands=[[self.FIRE], []], boards=[[self.MERIDA], [self.MAUDIE, self.MRSI]], ink=(1, 0))
        s = self.e.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.pick(s, target=2)
        self.assertTrue(s.bag, "STEADY AIM is in the bag although Maudie took no damage")
        s = self.settle(s)
        self.assertEqual(self.damage(s, 2), 0)
        dealt = [h for h in s.history if h.get('event') == 'damage_dealt' and h.get('uid') == 2]
        # Expectation changed at checkpoint 2 (a rules correction merged on main): both rows are still
        # dealt (1.9.5), and the amount dealt is the total after Resist, 2 - 2 = 0 (1.9.4.2-1.9.4.3,
        # 8.8.1). Checkpoint 2 rules decision 5, "the amount of damage dealt is the total after
        # modifiers", merged in main 2204038 (RULES-CHECK B14, "The amount dealt"), which changed
        # test_event_patterns' 1.9.5 Merida example the same way. The audit had pinned the base, (2, 0).
        self.assertEqual([(h['amount'], h['taken_amount']) for h in dealt], [(0, 0), (0, 0)])


class RecklessKeyword(KeywordCase):
    """8.7.2 "This character can't quest." 8.7.3 "You can't declare the end of your turn if this
    character is ready and can challenge an opposing character or location." 8.7.4."""

    def setUp(self):
        super().setUp()
        self.GASTON = self.c('Gaston - Arrogant Hunter')        # 4 / 2, Reckless, no other text
        self.JEB = self.c('Jebidiah Farnsworth - Cookie')       # Evasive, Reckless
        self.COPPER = self.c('Copper - On the Scent')           # Rush, Reckless
        self.JUMP = self.c('One Jump Ahead')                    # song cost 2
        self.STITCH = self.c('Stitch - Naughty Experiment')     # ⟳ — chosen opposing character gains Reckless until the start of your next turn
        self.SILVER = self.c('John Silver - Alien Pirate')      # chosen opposing character gains Reckless during their next turn

    def test_8_7_2_reckless_character_cant_quest(self):
        s = self.scen(boards=[[self.GASTON], []])
        self.assertEqual(self.quests_of(s, 1), [])
        self.assertTrue(self.can_end(s), 'nothing to challenge')

    def test_8_7_3_cant_end_turn_while_ready_and_able_to_challenge(self):
        s = self.scen(boards=[[self.GASTON], [exerted(self.MANNY)]])
        self.assertFalse(self.can_end(s))
        self.assertEqual(self.challenges_of(s, 1), [2])

    def test_8_7_3_may_end_turn_after_challenging(self):
        s = self.scen(boards=[[self.GASTON, self.TOMAGO], [exerted(self.MANNY)]])
        s = self.challenge(s, 1, 3)
        self.assertTrue(self.can_end(s))

    def test_8_7_3_other_turn_actions_stay_open_before_the_challenge(self):
        s = self.scen(boards=[[self.GASTON, self.TOMAGO], [exerted(self.MANNY)]])
        self.assertTrue(self.quests_of(s, 2), 'Reckless limits only ending the turn, not the order of actions')
        s = self.settle(self.pick(s, kind='quest', source=2))
        self.assertFalse(self.can_end(s))

    def test_8_7_3_no_opposing_exerted_character_or_location_lets_the_turn_end(self):
        s = self.scen(boards=[[self.GASTON], [self.MANNY]])
        self.assertTrue(self.can_end(s))

    def test_8_7_3_an_opposing_location_must_be_challenged(self):
        s = self.scen(boards=[[self.GASTON], [self.CLUB]])
        self.assertFalse(self.can_end(s))
        self.assertEqual(self.challenges_of(s, 1), [2])

    def test_8_7_3_a_drying_reckless_character_cant_challenge_so_the_turn_may_end(self):
        s = self.scen(boards=[[drying(self.GASTON)], [exerted(self.MANNY)]])
        self.assertTrue(self.can_end(s))

    def test_8_7_3_with_rush_a_drying_reckless_character_must_challenge(self):
        s = self.scen(boards=[[drying(self.COPPER)], [exerted(self.MANNY)]])
        self.assertFalse(self.can_end(s))
        self.assertEqual(self.challenges_of(s, 1), [2])

    def test_8_7_3_an_exerted_reckless_character_doesnt_block_the_end(self):
        s = self.scen(boards=[[exerted(self.GASTON)], [exerted(self.MANNY)]])
        self.assertTrue(self.can_end(s))

    def test_8_7_4_a_reckless_character_can_still_sing_and_then_the_turn_may_end(self):
        s = self.scen(hands=[[self.JUMP], []], boards=[[self.GASTON], [exerted(self.MANNY)]])
        self.assertFalse(self.can_end(s))
        s = self.settle(self.pick(s, kind='sing', source=1))
        self.assertFalse(self.perm(s, 1).ready)
        self.assertTrue(self.can_end(s))

    def test_8_7_3_evasive_targets_it_cant_challenge_dont_block_the_end(self):
        s = self.scen(boards=[[self.GASTON], [exerted(self.PEGASUS)]])
        self.assertEqual(self.challenges_of(s, 1), [])
        self.assertTrue(self.can_end(s))

    def test_8_7_3_an_evasive_reckless_character_must_challenge_an_evasive_one(self):
        s = self.scen(boards=[[self.JEB], [exerted(self.PEGASUS)]])
        self.assertFalse(self.can_end(s))

    def test_8_7_3_each_reckless_character_must_challenge(self):
        s = self.scen(boards=[[self.GASTON, self.JEB], [exerted(self.MANNY), exerted(self.MANNY)]])
        s = self.challenge(s, 1, 3)
        self.assertFalse(self.can_end(s), 'Jebidiah can still challenge')
        s = self.challenge(s, 2, 4)
        self.assertTrue(self.can_end(s))

    def test_8_7_granted_until_the_start_of_your_next_turn(self):
        # Stitch - Naughty Experiment I DARE YOU! on the opponent's Prince Charming.
        s = self.scen(boards=[[self.STITCH, exerted(self.MANNY)], [self.TOMAGO]])
        s = self.e.step(s, {'kind': 'activate', 'source': 1, 'effect': 0})
        s = self.settle(self.pick(s, target=3))
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        self.assertEqual(self.quests_of(s, 3), [], "can't quest")
        self.assertFalse(self.can_end(s), 'must challenge if able')
        s = self.challenge(s, 3, 2)
        self.assertTrue(self.can_end(s))
        s = self.end_turn(s)
        self.assertEqual(s.active, 0)
        self.assertNotIn('Reckless', self.e.keywords(s, self.perm(s, 3)), 'ended at the start of the granter\'s next turn')
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        self.assertTrue(self.quests_of(s, 3))
        self.assertTrue(self.can_end(s))

    def test_8_7_granted_during_their_next_turn(self):
        # John Silver - Alien Pirate PICK YOUR FIGHTS: "gains Reckless during their next turn".
        s = self.scen(hands=[[self.SILVER], []], boards=[[exerted(self.MANNY)], [self.TOMAGO]], ink=(6, 0))
        s = self.play(s, target=2)
        self.assertNotIn('Reckless', self.e.keywords(s, self.perm(s, 2)), 'not yet: during their next turn')
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        self.assertEqual(self.quests_of(s, 2), [])
        self.assertFalse(self.can_end(s))
        s = self.challenge(s, 2, 1)
        s = self.end_turn(s)
        self.assertNotIn('Reckless', self.e.keywords(s, self.perm(s, 2)))
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        self.assertTrue(self.quests_of(s, 2), 'their next turn is over')
        self.assertTrue(self.can_end(s))


class RushKeyword(KeywordCase):
    """8.9.1 "This character can challenge as though they were in play at the beginning of your turn." 1.7.5."""

    def setUp(self):
        super().setUp()
        self.FOX = self.c('Fox Xanatos - Charismatic Outlaw')   # 5 / 6, Rush, no other text
        self.WATCH = self.c("White Rabbit's Pocket Watch")      # ⟳, 1 ⬡ — chosen character gains Rush this turn
        self.FLASH = self.c('Flash - Efficient Clerk')          # All characters lose Rush and can't gain Rush
        self.PUNCH = self.c("You've Got Some Punch")            # song 2: chosen character gains Rush and Challenger +2 this turn
        self.JUMP = self.c('One Jump Ahead')                    # song cost 2

    def test_8_9_1_a_drying_character_with_rush_can_challenge(self):
        s = self.scen(boards=[[drying(self.FOX)], [exerted(self.MANNY), self.CLUB]])
        self.assertEqual(self.challenges_of(s, 1), [2, 3], 'characters and locations alike')

    def test_1_7_5_a_drying_character_without_rush_cant_challenge(self):
        s = self.scen(boards=[[drying(self.TOMAGO)], [exerted(self.MANNY)]])
        self.assertEqual(self.challenges_of(s, 1), [])

    def test_1_7_5_rush_doesnt_let_a_drying_character_quest_or_sing(self):
        s = self.scen(hands=[[self.JUMP], []], boards=[[drying(self.FOX)], [exerted(self.MANNY)]])
        self.assertEqual(self.quests_of(s, 1), [])
        self.assertEqual(self.acts(s, 'sing'), [])

    def test_4_6_4_1_rush_doesnt_let_an_exerted_character_challenge(self):
        s = self.scen(boards=[[drying(self.FOX, ready=False)], [exerted(self.MANNY)]])
        self.assertEqual(self.challenges_of(s, 1), [])

    def test_8_9_1_granted_rush_this_turn(self):
        s = self.scen(boards=[[drying(self.TOMAGO), self.WATCH], [exerted(self.MANNY)]], ink=(1, 0))
        s = self.e.step(s, {'kind': 'activate', 'source': 2, 'effect': 0})
        s = self.settle(self.pick(s, target=1))
        self.assertEqual(self.challenges_of(s, 1), [3])
        self.assertEqual(self.quests_of(s, 1), [])

    def test_8_9_1_granted_rush_and_challenger_from_a_song(self):
        s = self.scen(hands=[[self.PUNCH], []], boards=[[drying(self.TOMAGO)], [exerted(self.MANNY)]], ink=(2, 0))
        s = self.play(s, target=1)
        s = self.challenge(s, 1, 2)
        self.assertEqual(self.damage(s, 2), 4)

    def test_8_9_lost_rush(self):
        # Flash - Efficient Clerk TAKE...YOUR...TIME on either side.
        for boards in ([[drying(self.FOX), self.FLASH], [exerted(self.MANNY)]],
                       [[drying(self.FOX)], [exerted(self.MANNY), self.FLASH]]):
            s = self.scen(boards=boards)
            self.assertNotIn('Rush', self.e.keywords(s, self.perm(s, 1)))
            self.assertEqual(self.challenges_of(s, 1), [])

    def test_8_9_rush_cant_be_gained_while_flash_is_in_play(self):
        s = self.scen(boards=[[drying(self.TOMAGO), self.WATCH, self.FLASH], [exerted(self.MANNY)]], ink=(1, 0))
        s = self.e.step(s, {'kind': 'activate', 'source': 2, 'effect': 0})
        s = self.settle(self.pick(s, target=1))
        self.assertEqual(self.challenges_of(s, 1), [])

    def test_8_1_2_rush_doesnt_stack(self):
        s = self.scen(boards=[[drying(self.FOX), self.WATCH], [exerted(self.MANNY)]], ink=(1, 0))
        s = self.e.step(s, {'kind': 'activate', 'source': 2, 'effect': 0})
        s = self.settle(self.pick(s, target=1))
        self.assertEqual(self.e.keywords(s, self.perm(s, 1)).get('Rush'), 1)
        self.assertEqual(self.challenges_of(s, 1), [3])


class VanishKeyword(KeywordCase):
    """8.14: no Core card has or grants Vanish; the Python engine refuses the keyword at load."""

    def test_8_14_no_core_program_has_or_grants_vanish(self):
        self.assertFalse([d['label'] for d in self.e.cards.values() if 'Vanish' in json.dumps(d)])

    def test_8_14_unknown_keyword_is_refused_not_misplayed(self):
        card = dict(next(iter(self.e.cards.values())))
        card['keywords'] = {'Vanish': 1}
        with self.assertRaises(UnsupportedCard):
            validate_programs({'x': card})


if __name__ == '__main__':
    unittest.main()
