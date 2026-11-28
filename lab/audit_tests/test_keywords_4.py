"""Keyword audit 4: Boost (8.4), Support (8.13) and the general keyword rules of 8.1
(granting, losing, stacking, "can't gain").

Each test runs real Core cards in the lab's Python engine and checks one rule case against the
official rules (references/rules-2026-10.txt). Only behaviour that follows the rules is pinned.
Known deviations are described in data/keyword-notes/4.json, not pinned. Boost with an empty deck (Python used up
its "once", Rust didn't offer it) is fixed in both engines since engine d9c69b0 and lab 69c8ac3 (known issue A27;
rules_tests/test_boost_empty_deck.py pins it).

Run from the lab root:
    python3 -B -m unittest audit_tests.test_keywords_4

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest

from audit_tests import LAB
from engine import Engine
from rules_catalog import load_catalog

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Base(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        ids = {d['label']: k for k, d in self.e.cards.items()}
        c = ids.__getitem__
        # Boost cards and their observers.
        self.GASTON = c('Gaston - Frightful Bully')                      # Boost 2, 3/3, cost 2
        self.HOUSE = c("Scrooge's Counting House - Ebenezer's Office")   # location, Boost 2
        self.JOHN = c('Little John - Impermanent Outlaw')                # Boost 3; put a card under him: ready him
        self.FRED = c('Donald Duck - Fred Honeywell')                    # whenever you use the Boost ability of a character
        self.SCROOGE = c('Scrooge McDuck - Cavern Prospector')           # whenever you play a character or location with Boost
        self.STITCH = c('Stitch - Carefree Surfer')                      # when played, if 2 or more other characters, may draw 2
        # Support cards and their observers.
        self.MULAN = c('Mulan - Free Spirit')                            # Support, 2/3
        self.DEWEY = c('Dewey - Showy Nephew')                           # Support, 2/3
        self.RAPUNZEL = c('Rapunzel - Ready for Adventure')              # Support; ACT OF KINDNESS
        self.GENIE = c('Genie - Supportive Friend')                      # 3 str; quests: may shuffle this card in, draw 3
        self.PLANE = c('Ranger Plane')                                   # Your characters gain Support
        self.ALICE = c('Alice - Growing Girl')                           # Your other characters gain Support
        self.LEAD = c('Promising Lead')                                  # +1 lore and gains Support this turn
        self.NICK = c('Nick Wilde - Providing Backup')                   # while another Detective: gains Support
        self.DETECTIVE = c('Darkwing Duck - Crime Fighter')              # a plain Detective
        self.GADGET = c('Gadget Hackwrench - Resourceful Mechanic')      # Your characters with Support get +1 lore
        # Other keywords for 8.1.
        self.FLASH = c('Flash - Efficient Clerk')                        # All characters lose Rush and can't gain Rush
        self.DUCKWORTH = c('Duckworth - Ghost Butler')                   # Rush
        self.ROCKET = c("Mushu's Rocket")                                # when played: chosen character gains Rush this turn
        self.BUZZ = c('Buzz Lightyear - Grounded')                       # This character can't gain Evasive
        self.FAST_FRIENDS = c('Peter Pan & Tinker Bell - Fast Friends')  # Your characters gain Evasive
        self.YOU_CAN_FLY = c('You Can Fly!')                             # chosen character gains Evasive
        self.LILO_STITCH = c('Lilo & Stitch - Fun-Loving Friends')       # Resist +1, Support
        self.EGGS = c('Four Dozen Eggs')                                 # Your characters gain Resist +2
        self.SON = c('Li Shang - Solemn Son')                            # Challenger +2, 2/5
        self.SWORDPLAY = c('Swordplay')                                  # chosen character gains Challenger +3 this turn
        # Plain cards and actions.
        self.TOD = c('Tod - All Alone')                                  # 2/2/1, no text
        self.SS = c('Li Shang - Seasoned Strategist')                    # 2/4/2, no text
        self.WARD = c('Aladdin - Prince Ali')                            # Ward, 2/2
        self.RAHR = c('Rahr!')                                           # chosen character gets +3 str this turn
        self.STARTLE = c('Startle')                                      # chosen character gets -3 str this turn
        self.BEGONE = c('Begone!')                                       # return chosen cost<=3 to hand
        self.SMASH = c('Smash')                                          # deal 3 damage to chosen character
        self.FIRE = c('Fire the Cannons!')                               # deal 2 damage to chosen character

    # ---------- helpers ----------
    def scen(self, hands=([], []), boards=([], []), ink=(0, 0), decks=None):
        decks = decks or ([self.TOD] * 8, [self.TOD] * 8)
        return self.e.scenario(hands=[list(h) for h in hands], boards=[list(b) for b in boards],
                               decks=[list(d) for d in decks], ink=ink)

    def acts(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def boosts(self, s):
        return [a['source'] for a in self.acts(s, 'boost')]

    def settle(self, s):
        for _ in range(60):
            if not (s.pending or s.bag or s.selection):
                return s
            s = self.e.step(s, self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def boost(self, s, uid):
        for a in self.acts(s, 'boost'):
            if a['source'] == uid:
                return self.e.step(s, a)
        self.fail(f'no boost for {uid}')

    def quest(self, s, uid):
        for a in self.acts(s, 'quest'):
            if a['source'] == uid:
                return self.e.step(s, a)
        self.fail(f'no quest for {uid}')

    def play(self, s, cid, target=None):
        hand = s.players[s.active].hand
        index = hand.index(cid)
        play = [a for a in self.acts(s, 'play') if a['index'] == index]
        self.assertTrue(play, f'{cid} not playable')
        s = self.e.step(s, play[0])
        for _ in range(12):
            if not (s.pending or s.bag or s.selection):
                break
            choices = self.e.legal_actions(s)
            pick = [x for x in choices if target is not None and x.get('target') == target] or choices
            s = self.e.step(s, pick[0])
        return s

    def end_turn(self, s):
        return self.settle(self.e.step(s, {'kind': 'end'}))

    def find(self, s, uid):
        return self.e.find(s, uid)[1]

    def strength(self, s, uid):
        return self.e.stat(self.find(s, uid), 'strength', s)

    def keywords(self, s, uid):
        return self.e.keywords(s, self.find(s, uid))

    def support_entries(self, s):
        return [x for x in s.bag if any(o.get('source_strength') for o in x['effect']['operations'])]

    def support_choices(self, s):
        return [a.get('target') for a in self.e.legal_actions(s) if a['kind'] == 'resolve'
                and not a.get('skip') and any(o.get('source_strength') for o in s.bag[a['index']]['effect']['operations'])]

    def choose_support(self, s, target):
        for a in self.e.legal_actions(s):
            if a['kind'] == 'resolve' and a.get('target') == target and \
                    any(o.get('source_strength') for o in s.bag[a['index']]['effect']['operations']):
                return self.settle(self.e.step(s, a))
        self.fail(f'cannot choose {target} for Support')


class BoostKeyword(Base):
    """8.4.1: Boost N ⬡ means "Once during your turn, you may pay N ⬡ to put the top card of your
    deck facedown under this card." It is used any time an activated ability could be (4.4)."""

    def test_8_4_1_boost_pays_n_ink_and_puts_the_top_card_facedown_under(self):
        s = self.scen(boards=([self.GASTON], []), ink=(2, 0), decks=([self.SS, self.TOD, self.TOD], [self.TOD] * 3))
        self.assertEqual(self.boosts(s), [1])
        s = self.settle(self.boost(s, 1))
        p, gaston = s.players[0], s.players[0].board[0]
        self.assertEqual(p.ready_ink, 0, 'Boost 2 spends 2 ink')
        self.assertEqual([u['card'] for u in gaston.under], [self.SS], 'the top card of the deck goes under')
        self.assertEqual([u['faceup'] for u in gaston.under], [False], '8.4.1/8.4.2: facedown')
        self.assertEqual(p.deck, [self.TOD, self.TOD])
        self.assertEqual(len(p.board), 1, '8.4.3: the card under is not a card in play')

    def test_1_5_3_boost_needs_its_ink_payable_in_full(self):
        s = self.scen(boards=([self.GASTON], []), ink=(1, 0))
        self.assertEqual(self.boosts(s), [], 'Boost 2 with 1 ink (1.5.3, 4.4.3.4)')

    def test_6_1_13_2_once_during_your_turn_then_again_on_your_next_turn(self):
        s = self.scen(boards=([self.GASTON], []), ink=(4, 0))
        s = self.settle(self.boost(s, 1))
        self.assertEqual(self.boosts(s), [], 'once per turn, though 2 ink are left')
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        s = self.end_turn(s)
        self.assertEqual(s.active, 0)
        self.assertEqual(self.boosts(s), [1], 'a new turn: Boost again')

    def test_6_1_13_2_each_copy_checks_its_own_once(self):
        s = self.scen(boards=([self.GASTON, self.GASTON], []), ink=(4, 0))
        self.assertEqual(self.boosts(s), [1, 2])
        s = self.settle(self.boost(s, 1))
        self.assertEqual(self.boosts(s), [2], 'the second copy has not used its Boost')

    def test_8_4_1_only_during_your_turn_and_only_by_the_active_player(self):
        s = self.scen(boards=([self.GASTON], [self.GASTON]), ink=(4, 4))
        self.assertEqual(self.boosts(s), [1], "the opponent's Boost is not usable on my turn (4.4.3)")
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        self.assertEqual(self.boosts(s), [2], 'on their turn only their own Boost')

    def test_6_3_1_1_boost_has_no_exert_cost_so_drying_or_exerted_characters_can_use_it(self):
        s = self.scen(boards=([{'card': self.GASTON, 'dry': False, 'ready': False}], []), ink=(2, 0))
        self.assertEqual(self.boosts(s), [1], '6.3.1.1, 5.1.1.2')

    def test_6_3_1_2_a_location_can_boost_the_turn_it_is_played(self):
        s = self.scen(boards=([{'card': self.HOUSE, 'dry': False}], []), ink=(2, 0))
        self.assertEqual(self.boosts(s), [1])

    def test_6_3_2_no_boost_while_an_effect_waits_to_resolve(self):
        s = self.scen(boards=([self.GASTON, self.MULAN, self.TOD], []), ink=(2, 0))
        s = self.quest(s, 2)
        self.assertEqual(len(self.support_entries(s)), 1, 'Support waits in the bag')
        self.assertEqual(self.boosts(s), [])
        s = self.settle(s)
        self.assertEqual(self.boosts(s), [1], 'once the bag is empty')

    def test_8_4_3_putting_a_card_under_with_boost_is_not_playing_it(self):
        # The top card is Gaston, a character with Boost: Scrooge's SPECULATION ("Whenever you play
        # a character or location with Boost") must not see it.
        s = self.scen(boards=([self.GASTON, self.SCROOGE], []), ink=(2, 0),
                      decks=([self.GASTON, self.TOD, self.TOD], [self.TOD] * 3))
        s = self.boost(s, 1)
        self.assertEqual(s.bag, [], 'no play triggers')
        self.assertEqual([u['card'] for u in s.players[0].board[0].under], [self.GASTON])
        self.assertEqual(len(s.players[0].board), 2)

    def test_8_4_3_a_card_under_is_not_in_play(self):
        # Stitch - Carefree Surfer: "if you have 2 or more other characters in play, you may draw 2".
        # Gaston holds a character card under him; that card does not count.
        s = self.scen(hands=([self.STITCH], []), boards=([self.GASTON], []), ink=(9, 0),
                      decks=([self.SS] * 6, [self.TOD] * 3))
        s = self.settle(self.boost(s, 1))
        self.assertEqual(len(s.players[0].board[0].under), 1)
        hand_before = len(s.players[0].hand)
        s = self.play(s, self.STITCH)
        self.assertEqual(len(s.players[0].hand), hand_before - 1, 'no draw: only one other character in play')

    def test_boost_counts_as_putting_a_card_under_this_character(self):
        # Little John - Impermanent Outlaw READY TO RASSLE: "Whenever you put a card under this
        # character, ready him."
        s = self.scen(boards=([{'card': self.JOHN, 'ready': False}], []), ink=(3, 0))
        s = self.boost(s, 1)
        self.assertEqual([str(x['card']) for x in s.bag], [self.JOHN])
        s = self.settle(s)
        self.assertTrue(s.players[0].board[0].ready)

    def test_using_boost_triggers_fred_honeywell_for_characters_only(self):
        # "Whenever you use the Boost ability of a character, you may put the top card of your deck
        # under them facedown."
        s = self.scen(boards=([self.GASTON, self.FRED], []), ink=(2, 0))
        s = self.boost(s, 1)
        self.assertEqual([x['card'] for x in s.bag], [self.FRED])
        yes = [a for a in self.e.legal_actions(s) if not a.get('skip')][0]
        s = self.settle(self.e.step(s, yes))
        self.assertEqual(len(s.players[0].board[0].under), 2)
        self.assertEqual([u['faceup'] for u in s.players[0].board[0].under], [False, False])
        s = self.scen(boards=([{'card': self.HOUSE, 'dry': False}, self.FRED], []), ink=(2, 0))
        s = self.boost(s, 1)
        self.assertEqual(s.bag, [], 'a location is not a character')

    def test_5_1_1_7_boost_cards_follow_the_top_card_to_its_new_zone(self):
        # Banished: the Boost card goes to the discard with him.
        s = self.scen(hands=([self.SMASH], []), boards=([self.GASTON], []), ink=(5, 0),
                      decks=([self.SS, self.TOD, self.TOD], [self.TOD] * 3))
        s = self.settle(self.boost(s, 1))
        s = self.play(s, self.SMASH, target=1)
        self.assertEqual(s.players[0].board, [])
        self.assertCountEqual(s.players[0].discard, [self.SMASH, self.GASTON, self.SS])
        # Returned to the hand: the Boost card goes to the hand too.
        s = self.scen(hands=([self.BEGONE], []), boards=([self.GASTON], []), ink=(5, 0),
                      decks=([self.SS, self.TOD, self.TOD], [self.TOD] * 3))
        s = self.settle(self.boost(s, 1))
        s = self.play(s, self.BEGONE, target=1)
        self.assertEqual(s.players[0].board, [])
        self.assertCountEqual(s.players[0].hand, [self.GASTON, self.SS])

    def test_6_1_2_boost_with_an_empty_deck_can_be_paid_and_puts_nothing_under(self):
        # The cost (2 ink) can be paid in full (1.5.3, 4.4.3.4); the effect resolves as much as
        # possible (6.1.2) and puts nothing under. Whether its "once" is then used up is not pinned
        # here: by 6.1.1 and 6.1.13.2 it is not (RULES-DECISIONS section 15; rules_tests/test_boost_empty_deck.py pins it).
        s = self.scen(boards=([self.GASTON], []), ink=(4, 0), decks=([], [self.TOD] * 3))
        self.assertEqual(self.boosts(s), [1])
        s = self.settle(self.boost(s, 1))
        self.assertEqual(s.players[0].ready_ink, 2)
        self.assertEqual(s.players[0].board[0].under, [])
        self.assertEqual(s.players[0].deck, [])


class SupportKeyword(Base):
    """8.13.1: Support means "Whenever this character quests, you may add this character's ¤ to
    another chosen character's ¤ this turn." """

    def test_8_13_1_support_adds_its_strength_to_another_chosen_character_this_turn(self):
        s = self.scen(boards=([self.MULAN, self.TOD], []))
        s = self.quest(s, 1)
        self.assertEqual(len(self.support_entries(s)), 1, 'triggers on quest (6.2.1)')
        s = self.choose_support(s, 2)
        self.assertEqual(self.strength(s, 2), 4)
        self.assertEqual(self.strength(s, 1), 2, 'the supporter keeps its own strength')
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 2, '"this turn" ends at the end of the turn (6.1.13.4, 3.4.1.2)')

    def test_6_1_4_support_is_optional(self):
        s = self.scen(boards=([self.MULAN, self.TOD], []))
        s = self.quest(s, 1)
        skip = [a for a in self.e.legal_actions(s) if a.get('skip')]
        self.assertEqual(len(skip), 1)
        s = self.settle(self.e.step(s, skip[0]))
        self.assertEqual(self.strength(s, 2), 2)

    def test_6_1_6_another_chosen_character_any_side_not_itself_and_ward_respected(self):
        s = self.scen(boards=([self.MULAN, self.TOD], [self.SS, self.WARD]))
        s = self.quest(s, 1)
        self.assertEqual(self.support_choices(s), [2, 3],
                         'Tod and the opposing Li Shang; not Mulan herself (6.1.6), '
                         'not the opposing Ward character (8.15.1)')
        s = self.choose_support(s, 3)
        self.assertEqual(self.strength(s, 3), 4, 'an opposing character may be chosen')

    def test_support_adds_the_strength_the_supporter_has_as_it_resolves(self):
        s = self.scen(hands=([self.RAHR], []), boards=([self.MULAN, self.TOD], []), ink=(1, 0))
        s = self.play(s, self.RAHR, target=1)
        self.assertEqual(self.strength(s, 1), 5)
        s = self.choose_support(self.quest(s, 1), 2)
        self.assertEqual(self.strength(s, 2), 7, '2 + Mulan\'s 5 (6.6.1.2 modifiers count)')

    def test_support_bonus_is_fixed_once_it_resolved(self):
        s = self.scen(hands=([self.RAHR], []), boards=([self.MULAN, self.TOD], []), ink=(1, 0))
        s = self.choose_support(self.quest(s, 1), 2)
        s = self.play(s, self.RAHR, target=1)
        self.assertEqual(self.strength(s, 1), 5)
        self.assertEqual(self.strength(s, 2), 4, 'the +2 was set when Support resolved (6.4.2.2)')

    def test_6_6_2_a_negative_strength_supports_as_zero(self):
        s = self.scen(hands=([self.STARTLE], []), boards=([self.MULAN, self.TOD], []), ink=(1, 0))
        s = self.play(s, self.STARTLE, target=1)
        s = self.choose_support(self.quest(s, 1), 2)
        self.assertEqual(self.strength(s, 2), 2, 'Mulan has -1: she counts as 0, so nothing is subtracted')

    def test_6_7_7_support_uses_last_known_strength_when_the_supporter_left_play(self):
        # Genie (3 str) has Support from Ranger Plane. His THREE WISHES shuffles him into the deck
        # first; Support then adds his last known strength.
        s = self.scen(boards=([self.GENIE, self.PLANE, self.TOD], []))
        s = self.quest(s, 1)
        self.assertEqual(len(self.support_entries(s)), 1)
        shuffle = [a for a in self.e.legal_actions(s) if a.get('target') == 1 and not a.get('skip')]
        self.assertEqual(len(shuffle), 1)
        s = self.e.step(s, shuffle[0])
        self.assertIsNone(self.find(s, 1), 'Genie left play')
        s = self.choose_support(s, 3)
        self.assertEqual(self.strength(s, 3), 5)

    def test_8_1_2_printed_and_granted_support_trigger_once(self):
        s = self.scen(boards=([self.MULAN, self.PLANE, self.TOD], []))
        self.assertEqual(len(self.support_entries(self.quest(s, 1))), 1)
        s = self.scen(boards=([self.TOD, self.PLANE, self.PLANE, self.MULAN], []))
        self.assertEqual(len(self.support_entries(self.quest(s, 1))), 1, 'two Ranger Planes: still one Support')

    def test_8_1_1_granted_support_works_like_printed_support(self):
        s = self.scen(boards=([self.TOD, self.PLANE, self.SS], []))
        s = self.choose_support(self.quest(s, 1), 3)
        self.assertEqual(self.strength(s, 3), 4)
        s = self.scen(boards=([self.TOD, self.ALICE], []))
        self.assertEqual(len(self.support_entries(self.quest(s, 1))), 1, "Alice's other characters gain Support")
        self.assertEqual(len(self.support_entries(self.quest(s, 2))), 0, 'not Alice herself ("other", 6.1.6)')

    def test_6_1_13_4_support_gained_this_turn_ends_with_the_turn(self):
        s = self.scen(hands=([self.LEAD], []), boards=([self.TOD, self.MULAN], []), ink=(2, 0))
        s = self.play(s, self.LEAD, target=1)
        self.assertIn('Support', self.keywords(s, 1))
        self.assertEqual(len(self.support_entries(self.quest(s, 1))), 1)
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.active, 0)
        self.assertNotIn('Support', self.keywords(s, 1))

    def test_6_1_13_5_while_support_follows_its_condition(self):
        s = self.scen(hands=([self.BEGONE], []), boards=([self.NICK, self.DETECTIVE, self.TOD], []), ink=(3, 0))
        self.assertIn('Support', self.keywords(s, 1), 'another Detective in play')
        s = self.play(s, self.BEGONE, target=2)
        self.assertNotIn('Support', self.keywords(s, 1), 'no other Detective: no Support')
        self.assertEqual(len(self.support_entries(self.quest(s, 1))), 0)

    def test_8_1_1_characters_with_support_include_granted_support(self):
        s = self.scen(boards=([self.TOD, self.PLANE, self.GADGET], []))
        self.assertEqual(self.e.stat(self.find(s, 1), 'lore', s), 2, 'WELL SUPPLIED sees Support from Ranger Plane')
        s = self.scen(boards=([self.TOD, self.GADGET], []))
        self.assertEqual(self.e.stat(self.find(s, 1), 'lore', s), 1)

    def test_choosing_for_support_triggers_act_of_kindness(self):
        # Rapunzel - Ready for Adventure: "Whenever one of your characters is chosen for Support,
        # until the start of your next turn, the next time they would be dealt damage they take no
        # damage instead."
        s = self.scen(hands=([self.FIRE], []), boards=([self.MULAN, self.TOD, self.RAPUNZEL], []), ink=(1, 0))
        s = self.quest(s, 1)
        choose = [a for a in self.e.legal_actions(s) if a.get('target') == 2][0]
        s = self.e.step(s, choose)
        self.assertEqual([x['card'] for x in s.bag], [self.RAPUNZEL])
        s = self.settle(s)
        s = self.play(s, self.FIRE, target=2)
        self.assertEqual(self.find(s, 2).damage, 0)

    def test_6_5_8_two_instances_of_act_of_kindness_apply_once(self):
        # The rules' own example (6.5.8): two Support characters choose the same character; the
        # first damage is prevented once, the other instance ceases to exist.
        s = self.scen(hands=([self.FIRE], []), boards=([self.MULAN, self.DEWEY, self.TOD, self.RAPUNZEL],
                                                        [{'card': self.SS, 'ready': False}]), ink=(1, 0))
        for supporter in (1, 2):
            s = self.choose_support(self.quest(s, supporter), 3)
        self.assertEqual(self.strength(s, 3), 6)
        challenge = [a for a in self.acts(s, 'challenge') if a['source'] == 3]
        s = self.settle(self.e.step(s, challenge[0]))
        self.assertEqual(self.find(s, 3).damage, 0, 'the challenge damage is prevented')
        self.assertEqual(s.players[1].board, [], 'Li Shang took 6')
        s = self.play(s, self.FIRE, target=3)
        self.assertIsNone(self.find(s, 3), 'the second instance ceased to exist: 2 damage banishes Tod')


class GeneralKeywordRules(Base):
    """8.1: keywords from any source; non-stacking keywords; +N keywords stack; losing and
    "can't gain"."""

    def test_8_1_2_a_shorter_duplicate_of_a_non_stacking_keyword_ceases_to_exist(self):
        # Alice gives Tod Support (indefinite); Promising Lead's "Support this turn" is the shorter
        # duplicate and ceases to exist. When Alice leaves, Tod has no Support; the +1 lore stays.
        for order in ('alice first', 'lead first'):
            with self.subTest(order=order):
                if order == 'alice first':
                    s = self.scen(hands=([self.LEAD, self.BEGONE], []), boards=([self.TOD, self.ALICE], []), ink=(5, 0))
                    s = self.play(s, self.LEAD, target=1)
                else:
                    s = self.scen(hands=([self.LEAD, self.ALICE, self.BEGONE], []), boards=([self.TOD], []), ink=(8, 0))
                    s = self.play(s, self.LEAD, target=1)
                    s = self.play(s, self.ALICE)
                alice = [b for b in s.players[0].board if b.card == self.ALICE][0]
                self.assertIn('Support', self.keywords(s, 1))
                s = self.play(s, self.BEGONE, target=alice.uid)
                self.assertNotIn('Support', self.keywords(s, 1))
                self.assertEqual(self.e.stat(self.find(s, 1), 'lore', s), 2)
                self.assertEqual(len(self.support_entries(self.quest(s, 1))), 0)

    def test_8_1_2_plus_n_keywords_stack_resist(self):
        s = self.scen(hands=([self.EGGS, self.SMASH], []), boards=([self.LILO_STITCH], []), ink=(7, 0))
        s = self.play(s, self.EGGS)
        self.assertEqual(self.keywords(s, 1)['Resist'], 3, 'Resist +1 and Resist +2: Resist +3')
        s = self.play(s, self.SMASH, target=1)
        self.assertEqual(self.find(s, 1).damage, 0, '3 damage reduced by 3')

    def test_8_1_2_plus_n_keywords_stack_challenger(self):
        s = self.scen(hands=([self.SWORDPLAY], []), boards=([self.SON], [{'card': self.SS, 'ready': False}]), ink=(1, 0))
        s = self.play(s, self.SWORDPLAY, target=1)
        self.assertEqual(self.keywords(s, 1)['Challenger'], 5)
        s = self.settle(self.e.step(s, [a for a in self.acts(s, 'challenge') if a['source'] == 1][0]))
        self.assertEqual(s.players[1].board, [], '2 + 5 damage banishes the 4-willpower defender')

    def test_losing_a_keyword_lasts_while_the_static_applies(self):
        # Flash - Efficient Clerk: "All characters lose Rush and can't gain Rush."
        s = self.scen(hands=([self.BEGONE], []),
                      boards=([{'card': self.DUCKWORTH, 'dry': False}, self.FLASH], [{'card': self.SS, 'ready': False}]),
                      ink=(3, 0))
        self.assertNotIn('Rush', self.keywords(s, 1))
        self.assertEqual([a for a in self.acts(s, 'challenge') if a['source'] == 1], [], 'a drying character without Rush')
        s = self.play(s, self.BEGONE, target=2)
        self.assertIn('Rush', self.keywords(s, 1), 'Flash left play: its effect ends (6.4.2.3)')
        self.assertEqual(len([a for a in self.acts(s, 'challenge') if a['source'] == 1]), 1)

    def test_cant_gain_rush_blocks_a_grant_while_the_static_applies(self):
        s = self.scen(hands=([self.ROCKET], []),
                      boards=([{'card': self.TOD, 'dry': False}, self.FLASH], [{'card': self.SS, 'ready': False}]),
                      ink=(1, 0))
        s = self.play(s, self.ROCKET, target=1)
        self.assertNotIn('Rush', self.keywords(s, 1))
        self.assertEqual([a for a in self.acts(s, 'challenge') if a['source'] == 1], [])

    def test_cant_gain_evasive_blocks_static_and_resolved_grants(self):
        s = self.scen(hands=([self.YOU_CAN_FLY], []), boards=([self.BUZZ, self.FAST_FRIENDS, self.TOD], []), ink=(2, 0))
        self.assertNotIn('Evasive', self.keywords(s, 1), "Buzz can't gain Evasive from Fast Friends")
        self.assertIn('Evasive', self.keywords(s, 3), 'Tod does')
        s = self.play(s, self.YOU_CAN_FLY, target=1)
        self.assertNotIn('Evasive', self.keywords(s, 1), "nor from You Can Fly!")


if __name__ == '__main__':
    unittest.main()
