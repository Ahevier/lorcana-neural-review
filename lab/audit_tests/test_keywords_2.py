"""Keyword audit 2: Alert, Bodyguard, Evasive, Ward and Adventurous (rules 8.2, 8.3, 8.6, 8.15, 8.16).

Each test runs real Core cards in the lab's Python engine and checks one rule case against the
official rules (references/rules-2026-10.txt): who can challenge whom (4.6.4.2-4.6.4.3, 4.6.8.1),
entering play exerted (4.3.3, 8.3.2, 8.10.3), choosing (1.7.7, 6.1.3, 6.7.3, 8.15) and the
end-of-turn obligation (8.16.3). Only behaviour that follows the rules is pinned; deviations are
described in data/keyword-notes/2.json, not pinned.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_keywords_2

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


class KeywordCase(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        ids = {d['label']: k for k, d in self.e.cards.items()}
        self.c = ids.__getitem__
        # Vanilla cards (no text but the keyword).
        self.WOODY = self.c('Woody - Waiting for a Friend')          # 2/2/1, no text, a Woody
        self.PLAIN = self.c('Woody - Waiting for a Friend')
        self.ALERT = self.c('Cri-Kee - Good Luck Charm')             # Alert, 3/2/1
        self.EVASIVE = self.c('Moana - Undeterred Voyager')          # Evasive, 3/4/1
        self.EVASIVE2 = self.c('Frozone - Super Slick')              # Evasive, 2/2/1
        self.GUARD = self.c('Rajah - Devoted Protector')             # Bodyguard, 3/4/1
        self.GUARD2 = self.c('Mrs. Beakley - Former S.H.U.S.H. Agent')  # Bodyguard, 2/6/1
        self.WARD = self.c('Aladdin - Prince Ali')                   # Ward, 2/2/1
        self.ADVENTUROUS = self.c('Mickey Mouse - Best in Town')     # Adventurous, 0/4/2
        self.filler = self.WOODY

    # ---------- helpers ----------
    def scen(self, hands=([], []), boards=([], []), ink=(0, 0), active=0, drops=(0, 0)):
        decks = [[self.filler] * 8 for _ in range(2)]
        s = self.e.scenario(hands=[list(h) for h in hands], boards=[list(b) for b in boards], decks=decks, ink=ink)
        s.active = active
        for i in range(2):
            s.players[i].ink_drops = drops[i]
        return s

    def acts(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def settle(self, s):
        for _ in range(60):
            if not (s.pending or s.bag or s.selection):
                return s
            s = self.e.step(s, self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def uid(self, s, seat, card, nth=0):
        found = [b.uid for b in s.players[seat].board if b.card == card]
        return found[nth]

    def perm(self, s, uid):
        for p in s.players:
            for b in p.board:
                if b.uid == uid:
                    return b
        return None

    def challenges(self, s, source=None):
        return sorted((a['source'], a['target']) for a in self.acts(s, 'challenge') if source is None or a['source'] == source)

    def targets_of(self, s, source):
        return sorted({a['target'] for a in self.acts(s, 'challenge') if a['source'] == source})

    def end_turn(self, s):
        return self.settle(self.e.step(s, {'kind': 'end'}))

    def pick(self, s, kind, **match):
        for a in self.acts(s, kind):
            if all(a.get(k) == v for k, v in match.items()):
                return self.e.step(s, a)
        self.fail(f'no {kind} {match} in {self.acts(s)}')

    def choice_targets(self, s):
        return sorted(a['target'] for a in self.e.legal_actions(s) if 'target' in a)


class Alert(KeywordCase):
    """8.2.1 Alert means "This character ignores the challenging limiters of Evasive."
    8.2.2 A character doesn't gain Evasive from having the Alert keyword."""

    def test_8_2_1_alert_character_can_challenge_an_evasive_character(self):
        s = self.scen(boards=([{'card': self.ALERT, 'dry': True}, {'card': self.PLAIN, 'dry': True}],
                              [{'card': self.EVASIVE, 'dry': True, 'ready': False}]))
        alert, plain = self.uid(s, 0, self.ALERT), self.uid(s, 0, self.PLAIN)
        moana = self.uid(s, 1, self.EVASIVE)
        self.assertEqual(self.targets_of(s, alert), [moana], 'Alert ignores Evasive\'s limiter')
        self.assertEqual(self.targets_of(s, plain), [], 'without Alert or Evasive: no challenge (8.6.1)')

    def test_8_2_2_alert_does_not_give_evasive_so_anyone_may_challenge_it(self):
        # Opponent's turn: the exerted Alert character is challengeable by a plain character.
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}], [{'card': self.ALERT, 'dry': True, 'ready': False}]))
        plain, crikee = self.uid(s, 0, self.PLAIN), self.uid(s, 1, self.ALERT)
        self.assertEqual(self.targets_of(s, plain), [crikee])
        self.assertNotIn('Evasive', self.e.keywords(s, self.perm(s, crikee)))

    def test_8_2_2_alert_character_is_not_a_character_with_evasive_for_effects(self):
        # Windstorm: "Deal 1 damage to each opposing character and location. Then, deal 2 damage to
        # each opposing character with Evasive ..." Cri-Kee (Alert, ⛉2) takes only the first 1.
        storm = self.c('Windstorm')
        s = self.scen(hands=([storm], []), boards=([], [{'card': self.ALERT, 'dry': True}, {'card': self.EVASIVE, 'dry': True}]), ink=(4, 0))
        crikee, moana = self.uid(s, 1, self.ALERT), self.uid(s, 1, self.EVASIVE)
        s = self.settle(self.pick(s, 'play', index=0))
        self.assertEqual(self.perm(s, crikee).damage, 1)
        self.assertEqual(self.perm(s, moana).damage, 3)

    def test_8_2_2_alert_character_can_still_gain_evasive_from_another_effect(self):
        # Peter Pan & Tinker Bell - Fast Friends: "Your characters gain Evasive." Cri-Kee keeps Alert
        # and now has Evasive: a plain attacker can't challenge her, an Evasive one can.
        friends = self.c('Peter Pan & Tinker Bell - Fast Friends')
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}, {'card': self.EVASIVE2, 'dry': True}],
                              [{'card': self.ALERT, 'dry': True, 'ready': False}, {'card': friends, 'dry': True}]))
        plain, frozone, crikee = self.uid(s, 0, self.PLAIN), self.uid(s, 0, self.EVASIVE2), self.uid(s, 1, self.ALERT)
        self.assertEqual(self.targets_of(s, plain), [])
        self.assertEqual(self.targets_of(s, frozone), [crikee])

    def test_8_2_1_granted_alert_this_turn_then_it_ends(self):
        # Angus - Mighty Horse: "When you play this character, chosen character gains Alert this turn."
        angus = self.c('Angus - Mighty Horse')
        s = self.scen(hands=([angus], []), boards=([{'card': self.PLAIN, 'dry': True}], [{'card': self.EVASIVE, 'dry': True, 'ready': False}]), ink=(3, 0))
        plain, moana = self.uid(s, 0, self.PLAIN), self.uid(s, 1, self.EVASIVE)
        self.assertEqual(self.targets_of(s, plain), [])
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve', target=plain))
        self.assertIn('Alert', self.e.keywords(s, self.perm(s, plain)))
        self.assertEqual(self.targets_of(s, plain), [moana])
        s = self.end_turn(s)
        self.assertNotIn('Alert', self.e.keywords(s, self.perm(s, plain)), '"this turn" ends with the turn')

    def test_8_2_1_static_alert_during_your_turn_only(self):
        # Judy Hopps - Lead Detective: "During your turn, your Detective characters gain Alert ..."
        judy = self.c('Judy Hopps - Lead Detective')
        s = self.scen(boards=([{'card': judy, 'dry': True}], [{'card': self.EVASIVE, 'dry': True, 'ready': False}]))
        j, moana = self.uid(s, 0, judy), self.uid(s, 1, self.EVASIVE)
        self.assertEqual(self.targets_of(s, j), [moana])
        s.active = 1
        self.assertNotIn('Alert', self.e.keywords(s, self.perm(s, j)), 'not during the opponent\'s turn')

    def test_8_2_1_alert_ignores_evasive_on_a_location(self):
        # Game Preserve - Protected Land: "While there's a character with Evasive here, this location
        # gains Evasive." Evasive's limiter covers "This [Type]" (8.6.1), so a location too.
        preserve = self.c('Game Preserve - Protected Land')
        s = self.scen(boards=([{'card': self.ALERT, 'dry': True}, {'card': self.PLAIN, 'dry': True}],
                              [{'card': preserve}, {'card': self.EVASIVE, 'dry': True, 'location': 3}]))
        alert, plain = self.uid(s, 0, self.ALERT), self.uid(s, 0, self.PLAIN)
        loc = self.uid(s, 1, preserve)
        self.assertEqual(self.perm(s, self.uid(s, 1, self.EVASIVE)).location, loc)
        self.assertIn('Evasive', self.e.keywords(s, self.perm(s, loc)))
        self.assertEqual(self.targets_of(s, alert), [loc])
        self.assertEqual(self.targets_of(s, plain), [])


class Bodyguard(KeywordCase):
    """8.3.2 "This character may enter play with the exerted state rather than the ready state."
    (functions while the character is being played). 8.3.3 "If an opponent would choose one of
    your characters to challenge, they must choose this character or another character with
    Bodyguard if able." """

    def test_8_3_2_bodyguard_may_enter_play_exerted(self):
        s = self.scen(hands=([self.GUARD, self.PLAIN], []), ink=(5, 0))
        self.assertEqual(sorted(a['exerted'] for a in self.acts(s, 'play') if a['index'] == 0), [False, True])
        self.assertEqual([a['exerted'] for a in self.acts(s, 'play') if a['index'] == 1], [False])
        s = self.settle(self.pick(s, 'play', index=0, exerted=True))
        self.assertFalse(self.perm(s, self.uid(s, 0, self.GUARD)).ready)
        s2 = self.scen(hands=([self.GUARD], []), ink=(3, 0))
        s2 = self.settle(self.pick(s2, 'play', index=0, exerted=False))
        self.assertTrue(self.perm(s2, self.uid(s2, 0, self.GUARD)).ready)

    def test_8_3_2_bodyguard_played_for_free_may_enter_exerted(self):
        # Mickey Mouse - Trumpeter: "⟳, 2 ⬡ — Play a character for free." Playing for free is still
        # playing (1.5.5.3, 4.3.2.2), so Bodyguard's entry option applies.
        trumpeter = self.c('Mickey Mouse - Trumpeter')
        s = self.scen(hands=([self.GUARD], []), boards=([{'card': trumpeter, 'dry': True}], []), ink=(2, 0))
        s = self.e.step(s, self.acts(s, 'activate')[0])
        for _ in range(5):
            opts = [a for a in self.e.legal_actions(s) if a.get('kind') == 'vm_play_free']
            if opts:
                break
            s = self.e.step(s, self.e.legal_actions(s)[0])
        self.assertEqual(sorted(a['exerted'] for a in opts), [False, True])

    def test_8_3_2_bodyguard_granted_to_cards_in_play_gives_no_entry_option(self):
        # Bo Peep - Caring Shepherd: "Your characters named Woody gain Bodyguard." A card being played
        # is not yet a character (5.3.1: only a character card in the Play zone is a character), and
        # entry modifications apply before it enters the Play zone (4.3.3, 6.7.9).
        bo = self.c('Bo Peep - Caring Shepherd')
        s = self.scen(hands=([self.WOODY], []), boards=([{'card': bo, 'dry': True}], []), ink=(1, 0))
        self.assertEqual([a['exerted'] for a in self.acts(s, 'play')], [False])
        s = self.settle(self.pick(s, 'play', index=0))
        self.assertIn('Bodyguard', self.e.keywords(s, self.perm(s, self.uid(s, 0, self.WOODY))), 'in play it has Bodyguard')

    def test_8_3_2_8_10_3_shifted_bodyguard_may_enter_exerted_onto_a_ready_base(self):
        pluto = self.c('Pluto - Determined Defender')            # Shift 5, Bodyguard
        base = self.c('Pluto - Friendly Pooch')
        s = self.scen(hands=([pluto], []), boards=([{'card': base, 'dry': True}], []), ink=(5, 0))
        self.assertEqual(sorted(a['exerted'] for a in self.acts(s, 'shift')), [False, True])

    def test_8_3_3_must_challenge_an_exerted_bodyguard_if_able(self):
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}],
                              [{'card': self.GUARD, 'dry': True, 'ready': False}, {'card': self.WOODY, 'dry': True, 'ready': False}]))
        plain, rajah = self.uid(s, 0, self.PLAIN), self.uid(s, 1, self.GUARD)
        self.assertEqual(self.targets_of(s, plain), [rajah])

    def test_8_3_3_a_ready_bodyguard_cannot_be_challenged_so_it_does_not_restrict(self):
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}],
                              [{'card': self.GUARD, 'dry': True}, {'card': self.WOODY, 'dry': True, 'ready': False}]))
        plain, woody = self.uid(s, 0, self.PLAIN), self.uid(s, 1, self.WOODY)
        self.assertEqual(self.targets_of(s, plain), [woody])

    def test_8_3_3_two_bodyguards_either_may_be_chosen(self):
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}],
                              [{'card': self.GUARD, 'dry': True, 'ready': False}, {'card': self.GUARD2, 'dry': True, 'ready': False},
                               {'card': self.WOODY, 'dry': True, 'ready': False}]))
        plain = self.uid(s, 0, self.PLAIN)
        self.assertEqual(self.targets_of(s, plain), sorted([self.uid(s, 1, self.GUARD), self.uid(s, 1, self.GUARD2)]))

    def test_8_3_3_two_copies_of_the_same_bodyguard(self):
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}],
                              [{'card': self.GUARD, 'dry': True, 'ready': False}, {'card': self.GUARD, 'dry': True, 'ready': False},
                               {'card': self.WOODY, 'dry': True, 'ready': False}]))
        plain = self.uid(s, 0, self.PLAIN)
        self.assertEqual(self.targets_of(s, plain), sorted([self.uid(s, 1, self.GUARD, 0), self.uid(s, 1, self.GUARD, 1)]))

    def _evasive_bodyguard(self):
        # Dumbo - The Flying Elephant (played by the Bodyguard's player on their turn): "chosen character
        # gains Evasive until the start of your next turn." Then it is the attacker's turn.
        dumbo = self.c('Dumbo - The Flying Elephant')
        s = self.scen(hands=([], [dumbo]),
                      boards=([{'card': self.PLAIN, 'dry': True, 'ready': False}, {'card': self.EVASIVE2, 'dry': True, 'ready': False},
                               {'card': self.ALERT, 'dry': True, 'ready': False}],
                              [{'card': self.GUARD, 'dry': True, 'ready': False}, {'card': self.WOODY, 'dry': True, 'ready': False}]),
                      ink=(0, 3), active=1)
        rajah = self.uid(s, 1, self.GUARD)
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve', target=rajah))
        s = self.end_turn(s)
        self.assertEqual(s.active, 0)
        # The Bodyguard's player readied at their own turn's start only; set both exerted again.
        self.perm(s, rajah).ready = False
        self.perm(s, self.uid(s, 1, self.WOODY)).ready = False
        return s

    def test_8_3_3_evasive_bodyguard_is_not_able_for_a_non_evasive_attacker(self):
        s = self._evasive_bodyguard()
        rajah, woody = self.uid(s, 1, self.GUARD), self.uid(s, 1, self.WOODY)
        self.assertIn('Evasive', self.e.keywords(s, self.perm(s, rajah)))
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.PLAIN)), [woody], '"if able": it can\'t challenge Rajah')

    def test_8_3_3_evasive_bodyguard_binds_an_evasive_or_alert_attacker(self):
        s = self._evasive_bodyguard()
        rajah = self.uid(s, 1, self.GUARD)
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.EVASIVE2)), [rajah])
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.ALERT)), [rajah], 'Alert ignores only Evasive, not Bodyguard')

    def test_8_3_3_bodyguard_does_not_limit_challenging_a_location(self):
        # 4.6.8.1: the challenger chooses a location instead of a character; Bodyguard limits only
        # choosing "one of your characters".
        loc = self.c('Game Preserve - Protected Land')
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}],
                              [{'card': self.GUARD, 'dry': True, 'ready': False}, {'card': self.WOODY, 'dry': True, 'ready': False}, {'card': loc}]))
        plain = self.uid(s, 0, self.PLAIN)
        self.assertEqual(self.targets_of(s, plain), sorted([self.uid(s, 1, self.GUARD), self.uid(s, 1, loc)]))

    def test_8_3_3_granted_bodyguard_restricts_challenges(self):
        # Bo Peep - Caring Shepherd gives Woody Bodyguard while both are in play.
        bo = self.c('Bo Peep - Caring Shepherd')
        s = self.scen(boards=([{'card': self.EVASIVE, 'dry': True}],
                              [{'card': bo, 'dry': True, 'ready': False}, {'card': self.WOODY, 'dry': True, 'ready': False}]))
        moana, woody = self.uid(s, 0, self.EVASIVE), self.uid(s, 1, self.WOODY)
        self.assertEqual(self.targets_of(s, moana), [woody])

    def test_8_3_3_conditional_granted_bodyguard_the_vine(self):
        # The Vine - Towering Stalk: "Your other exerted Floodborn characters gain Bodyguard."
        vine = self.c('The Vine - Towering Stalk')
        floodborn = self.c('Robin Hood - Created by the Vine')       # Floodborn, 4/5/2
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}],
                              [{'card': vine, 'dry': True, 'ready': False}, {'card': floodborn, 'dry': True, 'ready': False},
                               {'card': self.WOODY, 'dry': True, 'ready': False}]))
        plain, fb = self.uid(s, 0, self.PLAIN), self.uid(s, 1, floodborn)
        self.assertEqual(self.targets_of(s, plain), [fb])

    def test_8_3_3_bodyguard_that_cant_be_challenged_is_not_able(self):
        # Khan Industries - Greenway Landmark: "Characters can't be challenged while here."
        khan = self.c('Khan Industries - Greenway Landmark')
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}],
                              [{'card': khan}, {'card': self.GUARD, 'dry': True, 'ready': False, 'location': 2},
                               {'card': self.WOODY, 'dry': True, 'ready': False}]))
        plain = self.uid(s, 0, self.PLAIN)
        self.assertEqual(self.targets_of(s, plain), sorted([self.uid(s, 1, self.WOODY), self.uid(s, 1, khan)]))

    def test_8_3_3_ready_bodyguard_binds_an_attacker_that_may_challenge_ready_characters(self):
        # Shere Khan - Khan Industries CEO: "chosen character can challenge ready characters this turn."
        # The ready Bodyguard can now be chosen, so "if able" holds and it must be chosen.
        ceo = self.c('Shere Khan - Khan Industries CEO')
        s = self.scen(hands=([ceo], []), boards=([{'card': self.PLAIN, 'dry': True}],
                                                [{'card': self.GUARD, 'dry': True}, {'card': self.WOODY, 'dry': True, 'ready': False}]), ink=(4, 0))
        plain, rajah = self.uid(s, 0, self.PLAIN), self.uid(s, 1, self.GUARD)
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve', target=plain))
        self.assertEqual(self.targets_of(s, plain), [rajah])

    def test_8_3_3_your_own_bodyguard_does_not_limit_your_challenges(self):
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}, {'card': self.GUARD, 'dry': True, 'ready': False}],
                              [{'card': self.WOODY, 'dry': True, 'ready': False}]))
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.PLAIN)), [self.uid(s, 1, self.WOODY)])


class Evasive(KeywordCase):
    """8.6.1 Evasive means "This [Type] can't be challenged except by a character with Evasive." """

    def test_8_6_1_non_evasive_character_cannot_challenge_an_evasive_one(self):
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}], [{'card': self.EVASIVE, 'dry': True, 'ready': False}]))
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.PLAIN)), [])

    def test_8_6_1_evasive_character_can_challenge_an_evasive_one(self):
        s = self.scen(boards=([{'card': self.EVASIVE2, 'dry': True}], [{'card': self.EVASIVE, 'dry': True, 'ready': False}]))
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.EVASIVE2)), [self.uid(s, 1, self.EVASIVE)])

    def test_8_6_1_evasive_does_not_limit_what_its_character_challenges(self):
        s = self.scen(boards=([{'card': self.EVASIVE, 'dry': True}], [{'card': self.WOODY, 'dry': True, 'ready': False}]))
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.EVASIVE)), [self.uid(s, 1, self.WOODY)])

    def test_8_6_1_during_your_turn_evasive_is_off_on_the_opponents_turn(self):
        # Jasmine - Fearless Princess: "During your turn, this character gains Evasive."
        jasmine = self.c('Jasmine - Fearless Princess')
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}], [{'card': jasmine, 'dry': True, 'ready': False}]))
        j = self.uid(s, 1, jasmine)
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.PLAIN)), [j], 'not Evasive on the opponent\'s turn')
        s2 = self.scen(boards=([{'card': jasmine, 'dry': True}], [{'card': self.EVASIVE, 'dry': True, 'ready': False}]))
        self.assertEqual(self.targets_of(s2, self.uid(s2, 0, jasmine)), [self.uid(s2, 1, self.EVASIVE)], 'Evasive on her turn')

    def test_8_6_1_evasive_location(self):
        # Game Preserve gains Evasive while an Evasive character is there; without one it doesn't.
        preserve = self.c('Game Preserve - Protected Land')
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}, {'card': self.EVASIVE2, 'dry': True}],
                              [{'card': preserve}, {'card': self.EVASIVE, 'dry': True, 'location': 3}]))
        plain, frozone, loc = self.uid(s, 0, self.PLAIN), self.uid(s, 0, self.EVASIVE2), self.uid(s, 1, preserve)
        self.assertEqual(self.targets_of(s, plain), [])
        self.assertEqual(self.targets_of(s, frozone), [loc])
        self.perm(s, self.uid(s, 1, self.EVASIVE)).location = None
        self.assertEqual(self.targets_of(s, plain), [loc])

    def test_8_6_1_conditional_evasive_follows_its_condition(self):
        # Madam Mim - Bauble Chaser: "While you have an ink drop, this character gains Evasive."
        mim = self.c('Madam Mim - Bauble Chaser')
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}], [{'card': mim, 'dry': True, 'ready': False}]), drops=(0, 1))
        plain, m = self.uid(s, 0, self.PLAIN), self.uid(s, 1, mim)
        self.assertEqual(self.targets_of(s, plain), [])
        s.players[1].ink_drops = 0
        self.assertEqual(self.targets_of(s, plain), [m])

    def test_8_6_1_timed_evasive_lasts_until_the_start_of_its_givers_next_turn(self):
        # Dumbo - The Flying Elephant: "chosen character gains Evasive until the start of your next turn."
        dumbo = self.c('Dumbo - The Flying Elephant')
        s = self.scen(hands=([], [dumbo]), boards=([{'card': self.PLAIN, 'dry': True, 'ready': False}], [{'card': self.WOODY, 'dry': True}]),
                      ink=(0, 3), active=1)
        woody = self.uid(s, 1, self.WOODY)
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve', target=woody))
        s = self.end_turn(s)
        self.perm(s, woody).ready = False
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.PLAIN)), [], 'Evasive through the opponent\'s turn')
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        self.assertNotIn('Evasive', self.e.keywords(s, self.perm(s, woody)), 'gone at the start of the giver\'s next turn')

    def test_1_2_2_cant_gain_evasive_beats_static_and_timed_grants(self):
        # Buzz Lightyear - Grounded: "This character can't gain Evasive." 1.2.2: an effect that prevents
        # something supersedes effects that allow it (Fast Friends' static, You Can Fly!'s grant).
        buzz = self.c('Buzz Lightyear - Grounded')
        friends = self.c('Peter Pan & Tinker Bell - Fast Friends')
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}], [{'card': buzz, 'dry': True, 'ready': False}, {'card': friends, 'dry': True}]))
        b = self.uid(s, 1, buzz)
        self.assertNotIn('Evasive', self.e.keywords(s, self.perm(s, b)))
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.PLAIN)), [b])
        s = self.scen(hands=([self.c('You Can Fly!')], []), boards=([{'card': buzz, 'dry': True}], []), ink=(2, 0))
        b = self.uid(s, 0, buzz)
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve_action', target=b))
        self.assertNotIn('Evasive', self.e.keywords(s, self.perm(s, b)))

    def test_8_1_2_printed_evasive_survives_the_end_of_a_timed_evasive(self):
        dumbo = self.c('Dumbo - The Flying Elephant')
        s = self.scen(hands=([], [dumbo]), boards=([], [{'card': self.EVASIVE, 'dry': True}]), ink=(0, 3), active=1)
        moana = self.uid(s, 1, self.EVASIVE)
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve', target=moana))
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.active, 1)
        self.assertIn('Evasive', self.e.keywords(s, self.perm(s, moana)))


class Ward(KeywordCase):
    """8.15.1 Ward means "Your opponents can't choose this card when resolving an effect."
    8.15.2 Effects that don't require the player to choose still affect a character with Ward."""

    def test_8_15_1_opponent_cannot_choose_a_ward_character(self):
        cannons = self.c('Fire the Cannons!')
        s = self.scen(hands=([cannons], []), boards=([{'card': self.PLAIN, 'dry': True}], [{'card': self.WARD, 'dry': True}, {'card': self.WOODY, 'dry': True}]), ink=(1, 0))
        s = self.e.step(s, self.acts(s, 'play')[0])
        self.assertEqual(self.choice_targets(s), sorted([self.uid(s, 0, self.PLAIN), self.uid(s, 1, self.WOODY)]))

    def test_8_15_1_the_ward_characters_own_player_can_choose_it(self):
        cannons = self.c('Fire the Cannons!')
        s = self.scen(hands=([cannons], []), boards=([{'card': self.WARD, 'dry': True}], []), ink=(1, 0))
        s = self.e.step(s, self.acts(s, 'play')[0])
        self.assertEqual(self.choice_targets(s), [self.uid(s, 0, self.WARD)])

    def test_8_15_1_opposing_triggered_ability_cannot_choose_ward(self):
        # Mushu - Sneaky Dragon: "When you play this character, deal 2 damage to chosen character."
        mushu = self.c('Mushu - Sneaky Dragon')
        s = self.scen(hands=([mushu], []), boards=([], [{'card': self.WARD, 'dry': True}, {'card': self.WOODY, 'dry': True}]), ink=(5, 0))
        s = self.e.step(s, self.acts(s, 'play')[0])
        self.assertNotIn(self.uid(s, 1, self.WARD), self.choice_targets(s))
        self.assertIn(self.uid(s, 1, self.WOODY), self.choice_targets(s))

    def test_8_15_2_effect_without_a_choice_still_affects_ward(self):
        storm = self.c('Windstorm')
        s = self.scen(hands=([storm], []), boards=([], [{'card': self.c('Hades - Meticulous Schemer'), 'dry': True}]), ink=(4, 0))
        hades = self.uid(s, 1, self.c('Hades - Meticulous Schemer'))
        s = self.settle(self.pick(s, 'play', index=0))
        self.assertEqual(self.perm(s, hades).damage, 1)

    def test_8_15_1_ward_does_not_stop_a_challenge(self):
        # A challenge is a turn action (4.6), not an effect; reminder: "except to challenge".
        s = self.scen(boards=([{'card': self.PLAIN, 'dry': True}], [{'card': self.WARD, 'dry': True, 'ready': False}]))
        self.assertEqual(self.targets_of(s, self.uid(s, 0, self.PLAIN)), [self.uid(s, 1, self.WARD)])

    def test_1_7_7_no_legal_choice_the_rest_of_the_effect_still_resolves(self):
        # Della's Moon Lullaby: "Chosen opposing character gets -2 ¤ until the start of your next turn.
        # Draw a card." Only a Ward character opposes: no legal choice, the draw still happens.
        lullaby = self.c("Della's Moon Lullaby")
        s = self.scen(hands=([lullaby], []), boards=([], [{'card': self.WARD, 'dry': True}]), ink=(2, 0))
        aladdin = self.uid(s, 1, self.WARD)
        before = len(s.players[0].hand)
        s = self.settle(self.pick(s, 'play', index=0))
        self.assertEqual(len(s.players[0].hand), before - 1 + 1, 'the action left the hand and a card was drawn')
        self.assertEqual(self.e.stat(self.perm(s, aladdin), 'strength', s), 2)

    def test_8_15_1_ward_on_an_item(self):
        # Leaning Tower of Cheese-a: "While you have 4 items named Leaning Tower of Cheese-a in play,
        # your items gain Ward." Benja - Guardian of the Dragon Gem: "you may banish chosen item."
        tower = self.c('Leaning Tower of Cheese-a')
        benja = self.c('Benja - Guardian of the Dragon Gem')
        s = self.scen(hands=([benja], []), boards=([], [{'card': tower} for _ in range(4)]), ink=(3, 0))
        s = self.e.step(s, self.acts(s, 'play')[0])
        self.assertEqual(self.choice_targets(s), [], 'four towers: every item has Ward')
        s = self.scen(hands=([benja], []), boards=([], [{'card': tower} for _ in range(3)]), ink=(3, 0))
        s = self.e.step(s, self.acts(s, 'play')[0])
        self.assertEqual(len(self.choice_targets(s)), 3, 'three towers: no Ward')

    def test_8_15_1_ward_does_not_stop_its_own_player_choosing_it_for_an_opponents_effect(self):
        # Be King Undisputed: "Each opponent chooses and banishes one of their characters." The
        # chooser is the Ward character's own player, not an opponent of it.
        king = self.c('Be King Undisputed')
        s = self.scen(hands=([king], []), boards=([], [{'card': self.WARD, 'dry': True}, {'card': self.WOODY, 'dry': True}]), ink=(4, 0))
        s = self.e.step(s, self.acts(s, 'play')[0])
        for _ in range(4):
            opts = [a for a in self.e.legal_actions(s) if a.get('kind') == 'vm_choose']
            if opts:
                break
            s = self.e.step(s, self.e.legal_actions(s)[0])
        self.assertEqual(sorted(a['target'] for a in opts), sorted([self.uid(s, 1, self.WARD), self.uid(s, 1, self.WOODY)]))

    def test_8_15_1_granted_ward_from_a_static(self):
        # Aurora - Dreaming Guardian: "Your other characters gain Ward." She herself has none.
        aurora = self.c('Aurora - Dreaming Guardian')
        cannons = self.c('Fire the Cannons!')
        s = self.scen(hands=([cannons], []), boards=([], [{'card': aurora, 'dry': True}, {'card': self.WOODY, 'dry': True}]), ink=(1, 0))
        s = self.e.step(s, self.acts(s, 'play')[0])
        self.assertEqual(self.choice_targets(s), [self.uid(s, 1, aurora)])

    def test_8_15_1_timed_ward_blue_smoke(self):
        # Blue Smoke: "⟳, 1 ⬡, Banish this item — Chosen character gains Ward until the start of your next turn."
        smoke = self.c('Blue Smoke')
        cannons = self.c('Fire the Cannons!')
        s = self.scen(hands=([], [cannons]), boards=([{'card': smoke}, {'card': self.WOODY, 'dry': True}], [{'card': self.PLAIN, 'dry': True}]), ink=(1, 1))
        woody = self.uid(s, 0, self.WOODY)
        s = self.e.step(s, self.acts(s, 'activate')[0])
        s = self.settle(self.pick(s, 'resolve_action', target=woody) if any(a.get('target') == woody and a['kind'] == 'resolve_action' for a in self.e.legal_actions(s)) else self.pick(s, 'resolve', target=woody))
        self.assertIn('Ward', self.e.keywords(s, self.perm(s, woody)))
        s = self.end_turn(s)
        s = self.e.step(s, self.acts(s, 'play')[0])
        self.assertNotIn(woody, self.choice_targets(s))


class Adventurous(KeywordCase):
    """8.16.2 "This character can't challenge." 8.16.3 "You can't declare the end of your turn if
    this character is ready and can quest." 8.16.4 It can still exert to use abilities or sing."""

    def test_8_16_2_adventurous_character_cannot_challenge(self):
        s = self.scen(boards=([{'card': self.ADVENTUROUS, 'dry': True}], [{'card': self.WOODY, 'dry': True, 'ready': False}]))
        self.assertEqual(self.acts(s, 'challenge'), [])

    def test_8_16_3_cannot_end_the_turn_while_ready_and_able_to_quest(self):
        s = self.scen(boards=([{'card': self.ADVENTUROUS, 'dry': True}], []))
        mickey = self.uid(s, 0, self.ADVENTUROUS)
        self.assertEqual(self.acts(s, 'end'), [])
        self.assertEqual([a['source'] for a in self.acts(s, 'quest')], [mickey])
        s = self.settle(self.e.step(s, self.acts(s, 'quest')[0]))
        self.assertEqual(len(self.acts(s, 'end')), 1, 'exerted after questing: the turn can end')

    def test_8_16_3_a_drying_adventurous_character_cannot_quest_so_the_turn_can_end(self):
        s = self.scen(hands=([self.ADVENTUROUS], []), ink=(1, 0))
        s = self.settle(self.pick(s, 'play', index=0))
        self.assertEqual(self.acts(s, 'quest'), [])
        self.assertEqual(len(self.acts(s, 'end')), 1)

    def test_8_16_3_ready_but_unable_to_quest_does_not_block_the_end(self):
        # LeFou - Instigator: "ready chosen character. They can't quest for the rest of this turn."
        lefou = self.c('LeFou - Instigator')
        s = self.scen(hands=([lefou], []), boards=([{'card': self.ADVENTUROUS, 'dry': True}], []), ink=(2, 0))
        mickey = self.uid(s, 0, self.ADVENTUROUS)
        s = self.settle(self.e.step(s, self.acts(s, 'quest')[0]))
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve', target=mickey))
        self.assertTrue(self.perm(s, mickey).ready)
        self.assertEqual(self.acts(s, 'quest'), [])
        self.assertEqual(len(self.acts(s, 'end')), 1)

    def test_8_16_4_exerting_to_sing_releases_the_obligation(self):
        # Mickey (cost 1) sings But I'm Much Faster (cost 1).
        song = self.c("But I'm Much Faster")
        s = self.scen(hands=([song], []), boards=([{'card': self.ADVENTUROUS, 'dry': True}, {'card': self.PLAIN, 'dry': True}], []))
        mickey = self.uid(s, 0, self.ADVENTUROUS)
        s = self.pick(s, 'sing', source=mickey)
        s = self.settle(s)
        self.assertFalse(self.perm(s, mickey).ready)
        self.assertEqual(len(self.acts(s, 'end')), 1)

    def test_8_16_reckless_and_adventurous_together_neither_quests_nor_challenges(self):
        # Flippant Taunt (opponent's action): "Until the start of your next turn, chosen opposing
        # character gains Reckless ..." Reckless: can't quest (8.7.2); Adventurous: can't challenge
        # (8.16.2). Neither obligation (8.7.3, 8.16.3) can apply, so the turn can end.
        taunt = self.c('Flippant Taunt')
        s = self.scen(hands=([], [taunt]), boards=([{'card': self.ADVENTUROUS, 'dry': True}], [{'card': self.WOODY, 'dry': True}]), ink=(0, 1), active=1)
        mickey = self.uid(s, 0, self.ADVENTUROUS)
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.settle(self.pick(s, 'resolve_action', target=mickey))
        s = self.end_turn(s)
        self.assertEqual(s.active, 0)
        self.perm(s, self.uid(s, 1, self.WOODY)).ready = False
        kws = self.e.keywords(s, self.perm(s, mickey))
        self.assertIn('Reckless', kws)
        self.assertEqual(self.acts(s, 'quest'), [])
        self.assertEqual(self.acts(s, 'challenge'), [])
        self.assertEqual(len(self.acts(s, 'end')), 1)

    def test_8_16_granted_adventurous_binds_the_opponent_on_their_turn(self):
        # Nick Wilde - Inquisitive Harbormaster: "Whenever this character quests, you may give chosen
        # character Adventurous until the start of your next turn."
        nick = self.c('Nick Wilde - Inquisitive Harbormaster')
        s = self.scen(boards=([{'card': nick, 'dry': True}], [{'card': self.WOODY, 'dry': True}]))
        n, woody = self.uid(s, 0, nick), self.uid(s, 1, self.WOODY)
        s = self.e.step(s, self.acts(s, 'quest')[0])
        for _ in range(6):
            opts = [a for a in self.e.legal_actions(s) if a.get('target') == woody]
            if opts:
                s = self.e.step(s, opts[0])
                break
            s = self.e.step(s, [a for a in self.e.legal_actions(s) if not a.get('skip') and a.get('accept', True)][0])
        s = self.settle(s)
        self.assertIn('Adventurous', self.e.keywords(s, self.perm(s, woody)))
        s = self.end_turn(s)
        self.assertEqual(s.active, 1)
        self.assertFalse(self.perm(s, n).ready, 'Nick stays exerted on the opponent\'s turn')
        self.assertEqual(self.acts(s, 'challenge'), [], 'Adventurous: Woody can\'t challenge the exerted Nick')
        self.assertEqual(self.acts(s, 'end'), [], 'Woody is ready and can quest: no end')
        s = self.settle(self.e.step(s, self.acts(s, 'quest')[0]))
        self.assertEqual(len(self.acts(s, 'end')), 1)
        s = self.end_turn(s)
        self.assertEqual(s.active, 0)
        self.assertNotIn('Adventurous', self.e.keywords(s, self.perm(s, woody)), 'ends at the start of the giver\'s next turn')


if __name__ == '__main__':
    unittest.main()
