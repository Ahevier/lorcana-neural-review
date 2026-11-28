"""Batch 08 card audit: each test names the Core card and the official rule it pins.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_08

Rule numbers refer to references/rules-2026-10.txt. Only behaviour that follows the printed text and
the rules is pinned here.

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import LAB
import engine as engine_module
from engine import Engine
from rules_catalog import load_catalog

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
EXECUTABLE_JSON = LAB / 'engine-rs/data/executable.min.json'
_ENGINE = None

BATCH = ['Donald Duck - Sleepwalker', 'Donald Duck - Taxi Driver', 'Donald Duck - Vineling Rider', 'Dopey - Drawn to Music',
         'Doug - Lying in Wait', 'Dr. Bushroot - Evil Botanist', 'Dr. Hamsterviel - Evil Observer',
         'Dr. Hamsterviel - Infamous Scientist', 'Dr. Sara Bellum - Head of Research', 'Dragon Fire',
         'Duchess - Cosmopolitan Cat', "Duckburg - Funso's Funzone", 'Duckworth - Ghost Butler', 'Dug - Good Boy',
         'Duke Weaselton - Surly Crook', 'Dumbo - Ninth Wonder of the Universe', 'Dumbo - The Flying Elephant',
         'DunBroch Family Tapestry', 'Edgar Balthazar - Long-Suffering Butler', 'Edna Mode - Fashion Designer',
         'Edna Mode - Super Suit Designer', 'Education or Elimination', 'Eeyore - Hunny Scholar', 'Eeyore - In the Way',
         'Eeyore - Overstuffed Donkey', 'Eilonwy - Princess of Llyr', 'Elinor - Bespelled Queen', 'Elinor - Renowned Diplomat',
         'Elisa Maza - Hardworking Detective', 'Elisa Maza - Intrepid Investigator', 'Elisa Maza - Transformed Gargoyle',
         'Ellie Fredricksen - Adventure Partner']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit08(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
        cls.ids = {}
        for cid, card in cls.e.cards.items():
            cls.ids.setdefault(card['label'], cid)

    # ---- helpers -------------------------------------------------------------------------
    def C(self, label):
        return self.ids[label]

    def legal(self, s):
        return self.e.legal_actions(s)

    def pick(self, s, **want):
        """Take the first legal action whose fields match `want`."""
        matches = [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]
        self.assertTrue(matches, f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def has(self, s, **want):
        return any(all(a.get(k) == v for k, v in want.items()) for a in self.legal(s))

    def play(self, s, index=0):
        return self.e.step(s, {'kind': 'play', 'index': index, 'exerted': False})

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def strength(self, s, uid):
        return self.e.stat(self.card(s, uid), 'strength', s)

    def lore(self, s, uid):
        return self.e.stat(self.card(s, uid), 'lore', s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def drain(self, s):
        """Finish pending selections and the bag with the first legal option (used where only one option matters)."""
        while s.selection or s.bag or any(a['kind'] == 'resolve_action' for a in self.legal(s)):
            s = self.e.step(s, self.legal(s)[0])
        return s

    def end_turn(self, s):
        return self.pick(s, kind='end')

    def targets(self, s, kind):
        return sorted(a['target'] for a in self.legal(s) if a['kind'] == kind and a.get('target') is not None)

    def can_skip(self, s):
        return any(a.get('skip') for a in self.legal(s))

    def scenario(self, discards=None, **kw):
        """Engine.scenario plus optional discard piles (card conservation is re-baselined)."""
        s = self.e.scenario(**kw)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def board_labels(self, s, seat):
        return self.labels([b.card for b in s.players[seat].board])

    # fillers (vanilla or near-vanilla)
    @property
    def FRED(self):          # Donald Duck - Nephew Fred: vanilla 1-cost 2/2/1
        return self.C('Donald Duck - Nephew Fred')

    @property
    def RAVEN(self):         # Diablo - Watchful Raven: vanilla 2-cost 3/3/2
        return self.C('Diablo - Watchful Raven')

    @property
    def BIG(self):           # Abigail Callaghan - Seasoned Test Pilot: vanilla 7/6
        return self.C('Abigail Callaghan - Seasoned Test Pilot')

    @property
    def DISTRACT(self):      # action, 2 ink: "Chosen character gets -2 strength this turn. Draw a card."
        return self.C('Distract')

    @property
    def WARD(self):          # Aladdin - Prince Ali has Ward
        return self.C('Aladdin - Prince Ali')

    def exerted(self, cid):
        return {'card': cid, 'ready': False, 'dry': True}

    # ---- card data ---------------------------------------------------------------------------
    def test_printed_data_matches_both_engine_catalogs_for_every_batch_card(self):
        with open(CARDS_JSON) as f:
            printed = {c['full_name']: c for c in json.load(f)['cards']}
        with open(EXECUTABLE_JSON) as f:
            rust = {c['label']: c for c in json.load(f)['cards']}
        for label in BATCH:
            with self.subTest(card=label):
                p, d, r = printed[label], self.e.cards[self.C(label)], rust[label]
                self.assertEqual((d['cost'], d['inkable'], d['type'], d['colors']), (p['cost'], p['inkable'], p['type'], p['colors']))
                self.assertEqual(d['classifications'], p['subtypes'])
                if p['type'] == 'Character':
                    self.assertEqual((d['strength'], d['willpower'], d['lore']), (p['strength'], p['willpower'], p['lore']))
                if p['type'] == 'Location':
                    self.assertEqual((d['willpower'], d['lore'], d['move_cost']), (p['willpower'], p['lore'], p['move_cost']))
                printed_keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(d['keywords'], printed_keywords)
                self.assertEqual((r['type'], r['keywords'], r['printed_names']), (p['type'], printed_keywords, p['names']))

    def test_keyword_only_cards_have_exactly_their_printed_keywords(self):
        expected = {'Donald Duck - Vineling Rider': {'Rush': 1}, 'Doug - Lying in Wait': {'Ward': 1},
                    'Dr. Hamsterviel - Evil Observer': {'Alert': 1}, 'Eeyore - Overstuffed Donkey': {'Resist': 1},
                    'Eilonwy - Princess of Llyr': {'Support': 1}, 'Elinor - Bespelled Queen': {'Challenger': 2}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['keywords'], d['effects'], d['statics']), (keywords, [], []))

    def test_education_or_elimination_is_a_cost_4_song(self):
        # 5.4.4.2: "A character with cost 4 or more can exert to sing this song for free."
        ee = self.C('Education or Elimination')
        self.assertTrue(self.e.cards[ee]['song'])
        s = self.e.scenario(hands=[[ee], []], boards=[[self.C('Dumbo - Ninth Wonder of the Universe'), self.RAVEN], []])
        self.assertEqual([a['source'] for a in self.legal(s) if a['kind'] == 'sing'], [1])     # cost 4 Dumbo, not cost 2 Raven

    # ---- Donald Duck - Sleepwalker -------------------------------------------------------------
    def test_sleepwalker_startled_awake_plus_2_strength_this_turn_when_you_play_an_action(self):
        # "Whenever you play an action, this character gets +2 strength this turn" (6.1.13.4: ends at end of turn).
        s = self.e.scenario(hands=[[self.DISTRACT], []], boards=[[self.C('Donald Duck - Sleepwalker')], [self.RAVEN]],
                            ink=(2, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        self.assertEqual(self.strength(s, 1), 0)
        s = self.drain(self.pick(self.play(s), kind='resolve_action', target=2))
        self.assertEqual(self.strength(s, 1), 2)
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 1), 0)

    def test_sleepwalker_triggers_on_a_sung_song(self):
        # A song is an action; singing it is playing it with an alternate cost (1.5.5.1, 5.4.4.2).
        s = self.e.scenario(hands=[[self.C('Be Our Guest')], []], boards=[[self.C('Donald Duck - Sleepwalker')], []],
                            decks=[[self.FRED] * 6, []])
        s = self.drain(self.pick(s, kind='sing', source=1))
        self.assertFalse(self.card(s, 1).ready)
        self.assertEqual(self.strength(s, 1), 2)

    def test_sleepwalker_ignores_an_opponents_action(self):
        # "you play": an opponent's action does not trigger it.
        s = self.e.scenario(hands=[[], [self.DISTRACT]], boards=[[self.C('Donald Duck - Sleepwalker')], [self.RAVEN]],
                            ink=(0, 2), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(self.end_turn(s))
        self.assertEqual(s.bag, [])

    # ---- Donald Duck - Taxi Driver -------------------------------------------------------------
    def test_taxi_driver_rush_hour_may_choose_himself_and_then_challenge(self):
        # 6.1.6: only "another"/"other" excludes the source, so Donald can choose himself (RULES-CHECK B18);
        # Rush lets a drying character challenge (8.9); "this turn" (6.1.13.4).
        s = self.e.scenario(hands=[[self.C('Donald Duck - Taxi Driver')], []],
                            boards=[[{'card': self.FRED, 'dry': False}], [self.exerted(self.RAVEN), self.WARD]], ink=(3, 0),
                            decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(s)                                  # uids: Fred 1, Raven 2, Ward 3, Donald 4
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 4])     # any character except the opposing Ward one (8.15)
        self.assertFalse(self.can_skip(s))                # mandatory
        s = self.pick(s, kind='resolve', target=4)
        self.assertEqual(self.kw(s, 4).get('Rush'), 1)
        self.assertTrue(self.has(s, kind='challenge', source=4, target=2))
        self.assertFalse(self.has(s, kind='challenge', source=1))   # Fred is still drying without Rush
        s = self.end_turn(s)
        self.assertNotIn('Rush', self.kw(s, 4))

    # ---- Dopey - Drawn to Music ----------------------------------------------------------------
    def test_dopey_tongue_tied_cannot_sing_alone_or_in_sing_together(self):
        # "This character can't exert to sing songs": no solo sing (5.4.4.2) and no Sing Together share (8.12).
        dopey = self.C('Dopey - Drawn to Music')
        s = self.e.scenario(hands=[[self.C('Be Our Guest')], []], boards=[[dopey], []])
        self.assertFalse(self.has(s, kind='sing'))
        together = self.C("I'm Never Not by Your Side")             # Sing Together 5
        s = self.e.scenario(hands=[[together], []],
                            boards=[[dopey, self.C('Dr. Hamsterviel - Evil Observer'), self.FRED], []])   # 3 + 1 without Dopey
        self.assertFalse(self.has(s, kind='begin_singing'))
        s = self.e.scenario(hands=[[together], []],
                            boards=[[dopey, self.C('Dr. Hamsterviel - Evil Observer'), self.C('Duckworth - Ghost Butler')], []])
        s = self.pick(s, kind='begin_singing')
        self.assertNotIn(1, [a.get('source') for a in self.legal(s)])

    def test_dopey_distant_melody_once_per_turn_plus_1_lore_when_you_play_a_song(self):
        # "Once during your turn, whenever you play a song, ... +1 lore this turn" (6.1.13.2, 6.1.13.4).
        song = self.C('Be Our Guest')
        s = self.e.scenario(hands=[[song, song], []], boards=[[self.C('Dopey - Drawn to Music')], []], ink=(4, 0),
                            decks=[[self.FRED] * 9, [self.FRED] * 3])
        self.assertEqual(self.lore(s, 1), 2)
        s = self.drain(self.play(s))
        self.assertEqual(self.lore(s, 1), 3)
        s = self.drain(self.play(s))
        self.assertEqual(self.lore(s, 1), 3)                        # second song: once per turn
        s = self.end_turn(s)
        self.assertEqual(self.lore(s, 1), 2)

    # ---- Dr. Bushroot - Evil Botanist ------------------------------------------------------------
    def test_bushroot_fair_is_fair_challenging_player_chooses_and_discards_before_damage(self):
        # 4.6.5: "is challenged" triggers resolve before the Challenge Damage step; "chosen opponent chooses and discards".
        s = self.e.scenario(hands=[[self.DISTRACT], [self.DISTRACT, self.RAVEN]],
                            boards=[[self.exerted(self.C('Dr. Bushroot - Evil Botanist'))], [self.RAVEN]],
                            decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(self.end_turn(s), kind='challenge', source=2, target=1)
        self.assertEqual((self.card(s, 1).damage, self.card(s, 2).damage), (0, 0))
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.selection['player'], 1)                  # the opponent chooses
        self.assertEqual(sorted(a['indices'][0] for a in self.legal(s)), [0, 1, 2])
        s = self.drain(self.pick(s, kind='discard_choice', indices=[1]))
        self.assertEqual(self.labels(s.players[1].hand), ['Distract', 'Donald Duck - Nephew Fred'])   # the Raven card was discarded
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'] * 2)     # plus the challenger, banished by 4 damage
        self.assertEqual(self.labels(s.players[0].hand), ['Distract'])

    def test_bushroot_fair_is_fair_with_an_empty_hand_discards_nothing(self):
        s = self.e.scenario(boards=[[self.exerted(self.C('Dr. Bushroot - Evil Botanist'))], [self.RAVEN]],
                            decks=[[self.FRED] * 3, []])
        s = self.pick(self.pick(self.end_turn(s), kind='challenge', source=2, target=1), kind='resolve')
        self.assertEqual(self.legal(s), [{'kind': 'discard_choice', 'indices': []}])

    # ---- Dr. Hamsterviel - Infamous Scientist ------------------------------------------------------
    def test_hamsterviel_controlled_variables_pays_1_less_per_alien_character_card_in_your_discard(self):
        # 1.5.3 / 4.3.6 payment modifier; only YOUR discard counts (the opponent's Aliens don't).
        ham, alien = self.C('Dr. Hamsterviel - Infamous Scientist'), self.C('Alien - True Believer')
        for n in range(4):
            with self.subTest(aliens=n):
                for ink, playable in [(8 - n, True), (7 - n, False)]:
                    s = self.scenario(discards=[[alien] * n + [self.FRED], [alien] * 3], hands=[[ham], []], ink=(ink, 0))
                    self.assertEqual(self.has(s, kind='play'), playable)

    def test_hamsterviel_awestruck_chosen_opposing_character_cannot_challenge_during_their_next_turn(self):
        ham, alien = self.C('Dr. Hamsterviel - Infamous Scientist'), self.C('Alien - True Believer')
        s = self.scenario(discards=[[alien, alien], []], hands=[[ham], []],
                          boards=[[self.exerted(self.FRED)], [self.RAVEN, self.C('Donald Duck - Vineling Rider'), self.WARD]],
                          ink=(6, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(s)                                            # Fred 1, Raven 2, Vineling 3, Ward 4, Hamsterviel 5
        self.assertEqual(self.targets(s, 'resolve'), [2, 3])        # opposing only, Ward excluded (8.15)
        s = self.pick(s, kind='resolve', target=2)
        s = self.end_turn(s)
        challengers = [a['source'] for a in self.legal(s) if a['kind'] == 'challenge']
        self.assertNotIn(2, challengers)
        self.assertIn(3, challengers)
        s = self.pick(self.end_turn(s), kind='quest', source=1)     # Fred is exerted again
        s = self.end_turn(s)
        self.assertTrue(self.has(s, kind='challenge', source=2, target=1))   # only "their next turn"

    # ---- Dr. Sara Bellum - Head of Research ----------------------------------------------------------
    def test_sara_bellum_scientific_scrutiny_puts_top_card_on_top_or_bottom(self):
        for bottom, deck in [(False, ['Diablo - Watchful Raven', 'Donald Duck - Nephew Fred', 'Distract']),
                             (True, ['Donald Duck - Nephew Fred', 'Distract', 'Diablo - Watchful Raven'])]:
            with self.subTest(bottom=bottom):
                s = self.e.scenario(hands=[[self.C('Dr. Sara Bellum - Head of Research')], []], ink=(3, 0),
                                    decks=[[self.RAVEN, self.FRED, self.DISTRACT], []])
                s = self.pick(self.pick(self.play(s), kind='resolve'), kind='vm_look_finish')
                self.assertEqual(sorted(a['bottom'] for a in self.legal(s)), [False, True])
                s = self.drain(self.pick(s, kind='vm_look_either', bottom=bottom))
                self.assertEqual(self.labels(s.players[0].deck), deck)
                self.assertEqual(s.players[0].hand, [])

    def test_sara_bellum_with_an_empty_deck_does_nothing(self):
        s = self.e.scenario(hands=[[self.C('Dr. Sara Bellum - Head of Research')], []], ink=(3, 0))
        s = self.drain(self.play(s))
        self.assertIsNone(s.winner)
        self.assertEqual(self.board_labels(s, 0), ['Dr. Sara Bellum - Head of Research'])

    # ---- Dragon Fire -----------------------------------------------------------------------------
    def test_dragon_fire_banishes_chosen_character_of_either_player_except_opposing_ward(self):
        s = self.e.scenario(hands=[[self.C('Dragon Fire')], []], boards=[[self.FRED], [self.BIG, self.WARD]], ink=(5, 0))
        s = self.play(s)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2])
        s = self.drain(self.pick(s, kind='resolve_action', target=2))
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(s.players[0].discard), ['Dragon Fire'])
        s = self.e.scenario(hands=[[self.C('Dragon Fire')], []], boards=[[], []], ink=(4, 0))
        self.assertFalse(self.has(s, kind='play'))                  # 5 ink, paid in full (1.5.3)

    # ---- Duchess - Cosmopolitan Cat -------------------------------------------------------------------
    def test_duchess_upper_crust_needs_your_character_with_the_highest_or_tied_cost_in_play(self):
        duchess, ham = self.C('Duchess - Cosmopolitan Cat'), self.C('Dr. Hamsterviel - Infamous Scientist')
        cases = [([duchess], [], 2), ([duchess], [self.RAVEN], 1), ([duchess, self.RAVEN], [self.RAVEN], 2),
                 ([duchess, ham], [self.RAVEN], 2), ([duchess], [self.C('DunBroch Family Tapestry')], 2)]   # items don't count
        for mine, theirs, lore in cases:
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                s = self.e.scenario(boards=[mine, theirs])
                self.assertEqual(self.lore(s, 1), lore)

    def test_duchess_proper_etiquette_quest_looks_at_top_card_top_or_bottom(self):
        for destination, deck in [('top', ['Diablo - Watchful Raven', 'Donald Duck - Nephew Fred']),
                                  ('bottom', ['Donald Duck - Nephew Fred', 'Diablo - Watchful Raven'])]:
            with self.subTest(destination=destination):
                s = self.e.scenario(boards=[[self.C('Duchess - Cosmopolitan Cat')], [self.RAVEN]], decks=[[self.RAVEN, self.FRED], []])
                s = self.pick(self.pick(s, kind='quest', source=1), kind='resolve')
                self.assertEqual(sorted(a['destination'] for a in self.legal(s)), ['bottom', 'top'])
                s = self.drain(self.pick(s, kind='vm_reveal_place', destination=destination))
                self.assertEqual(self.labels(s.players[0].deck), deck)
                self.assertEqual(s.players[0].lore, 1)

    # ---- Duckburg - Funso's Funzone ------------------------------------------------------------------
    def duckburg(self, hand, ink, here=1, elsewhere=0, opponent_hand=()):
        db = self.C("Duckburg - Funso's Funzone")
        board = [db] + [{'card': self.FRED, 'dry': True, 'location': 1}] * here + [self.FRED] * elsewhere
        return self.e.scenario(hands=[list(hand), list(opponent_hand)], boards=[board, []], ink=(ink, 0),
                               decks=[[self.FRED] * 5, [self.FRED] * 5])

    def test_duckburg_quest_here_makes_the_next_character_you_play_this_turn_cost_2_less(self):
        # 4.3.6: applies to the next character only; an action played first doesn't use it up.
        ham = self.C('Dr. Hamsterviel - Evil Observer')                     # cost 3
        s = self.duckburg([ham, self.RAVEN, self.DISTRACT], ink=3)
        s = self.drain(self.pick(s, kind='quest', source=2))
        s = self.drain(self.pick(self.play(s, 2), kind='resolve_action', target=2))   # Distract: 3 -> 1 ink
        self.assertEqual(s.players[0].ready_ink, 1)
        s = self.drain(self.play(s, 0))                                     # Hamsterviel for 1
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertIn('Dr. Hamsterviel - Evil Observer', self.board_labels(s, 0))
        self.assertFalse(self.has(s, kind='play'))                          # Raven (2) is full price again

    def test_duckburg_discount_lasts_only_this_turn_and_needs_the_quester_here(self):
        s = self.duckburg([self.RAVEN], ink=0, here=0, elsewhere=1)
        s = self.pick(s, kind='quest', source=2)
        self.assertEqual(s.bag, [])
        self.assertFalse(self.has(s, kind='play'))
        s = self.duckburg([self.RAVEN], ink=0)
        s = self.drain(self.pick(s, kind='quest', source=2))
        self.assertTrue(self.has(s, kind='play'))
        s = self.end_turn(self.end_turn(s))
        self.assertFalse(self.has(s, kind='play'))

    def test_duckburg_two_quests_both_apply_to_the_next_character(self):
        dumbo = self.C('Dumbo - Ninth Wonder of the Universe')                # cost 4
        s = self.duckburg([dumbo, self.RAVEN], ink=0, here=2)
        s = self.drain(self.pick(s, kind='quest', source=2))
        s = self.drain(self.pick(s, kind='quest', source=3))
        s = self.drain(self.play(s, 0))
        self.assertIn('Dumbo - Ninth Wonder of the Universe', self.board_labels(s, 0))
        self.assertFalse(self.has(s, kind='play'))

    # ---- Duckworth - Ghost Butler ----------------------------------------------------------------------
    def test_duckworth_final_act_on_your_turn_puts_top_card_facedown_under_your_boost_character(self):
        alice = self.C('Alice - Well-Read Whisper')                         # Boost 2
        s = self.e.scenario(boards=[[self.C('Duckworth - Ghost Butler'), alice], [self.exerted(self.RAVEN), alice]],
                            decks=[[self.DISTRACT, self.FRED], []])
        s = self.pick(s, kind='challenge', source=1, target=3)              # 3/1 into 3/3: Duckworth is banished
        self.assertEqual(self.targets(s, 'resolve'), [2])                   # your Boost character only
        self.assertTrue(self.can_skip(s))                                   # "you may"
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.card(s, 2).under, [{'card': self.DISTRACT, 'faceup': False}])
        self.assertEqual(self.labels(s.players[0].deck), ['Donald Duck - Nephew Fred'])

    def test_duckworth_final_act_can_use_a_location_with_boost(self):
        house = self.C("Scrooge's Counting House - Ebenezer's Office")
        s = self.e.scenario(boards=[[self.C('Duckworth - Ghost Butler'), house], [self.exerted(self.RAVEN)]],
                            decks=[[self.DISTRACT], []])
        s = self.pick(self.pick(s, kind='challenge', source=1, target=3), kind='resolve', target=2)
        self.assertEqual(len(self.card(s, 2).under), 1)

    def test_duckworth_final_act_not_during_opponents_turn(self):
        # 6.1.13.1 "During your turn".
        alice = self.C('Alice - Well-Read Whisper')
        s = self.e.scenario(boards=[[self.exerted(self.C('Duckworth - Ghost Butler')), alice], [self.RAVEN]],
                            decks=[[self.DISTRACT, self.FRED], [self.FRED]])
        s = self.pick(self.end_turn(s), kind='challenge', source=3, target=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Duckworth - Ghost Butler'])
        self.assertEqual(s.bag, [])
        self.assertEqual(self.card(s, 2).under, [])

    # ---- Dug - Good Boy -----------------------------------------------------------------------------
    def test_dug_fetch_draws_only_if_you_have_an_item_in_play(self):
        # 6.2.4: the "if" is checked as the ability resolves; an opponent's item doesn't count.
        tapestry = self.C('DunBroch Family Tapestry')
        for boards, drawn in [([[tapestry], []], 1), ([[], []], 0), ([[], [tapestry]], 0)]:
            with self.subTest(boards=boards):
                s = self.e.scenario(hands=[[self.C('Dug - Good Boy')], []], boards=boards, ink=(3, 0),
                                    decks=[[self.FRED] * 3, [self.FRED] * 3])
                s = self.drain(self.play(s))
                self.assertEqual(len(s.players[0].hand), drawn)

    # ---- Duke Weaselton - Surly Crook ------------------------------------------------------------------
    def test_duke_weaselton_apprehended_plays_a_character_cost_2_or_less_for_free(self):
        # 1.5.5.3 "for free"; only characters with cost 2 or less; "you may".
        s = self.e.scenario(hands=[[self.RAVEN, self.FRED, self.C('Dumbo - The Flying Elephant'), self.DISTRACT], []],
                            boards=[[self.C('Duke Weaselton - Surly Crook')], [self.exerted(self.C('Dr. Hamsterviel - Infamous Scientist'))]],
                            ink=(1, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertTrue(self.can_skip(s))
        s = self.pick(s, kind='resolve', target=None)
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 1])      # Raven (2), Fred (1); not Dumbo (3) or the action
        s = self.drain(self.pick(s, kind='vm_play_free', index=0))
        self.assertEqual(self.board_labels(s, 0), ['Diablo - Watchful Raven'])
        self.assertEqual(s.players[0].ready_ink, 1)

    def test_duke_weaselton_apprehended_also_works_on_opponents_turn(self):
        # No "during your turn": it triggers whenever he is banished.
        s = self.e.scenario(hands=[[self.RAVEN], []],
                            boards=[[self.exerted(self.C('Duke Weaselton - Surly Crook'))], [self.C('Dr. Hamsterviel - Infamous Scientist')]],
                            decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(self.end_turn(s), kind='challenge', source=2, target=1)
        s = self.drain(self.pick(self.pick(s, kind='resolve', target=None), kind='vm_play_free', index=0))
        self.assertEqual(self.board_labels(s, 0), ['Diablo - Watchful Raven'])
        self.assertEqual(s.active, 1)

    # ---- Dumbo - Ninth Wonder of the Universe ------------------------------------------------------------
    def test_dumbo_breaking_records_needs_exert_and_1_ink_and_a_dry_dumbo(self):
        # 1.5.3 ink paid in full; 6.3.1.1 an exert cost needs a dry character.
        dumbo = self.C('Dumbo - Ninth Wonder of the Universe')
        self.assertFalse(self.has(self.e.scenario(boards=[[dumbo], []], ink=(0, 0)), kind='activate'))
        self.assertFalse(self.has(self.e.scenario(boards=[[{'card': dumbo, 'dry': False}], []], ink=(1, 0)), kind='activate'))
        s = self.e.scenario(boards=[[dumbo], []], ink=(1, 0), decks=[[self.FRED] * 3, []])
        s = self.drain(self.pick(s, kind='activate', source=1))
        self.assertEqual((len(s.players[0].hand), s.players[0].lore, s.players[0].ready_ink, self.card(s, 1).ready), (1, 1, 0, False))

    def test_dumbo_making_history_gives_your_other_evasive_characters_the_ability(self):
        dumbo, flying = self.C('Dumbo - Ninth Wonder of the Universe'), self.C('Dumbo - The Flying Elephant')
        s = self.e.scenario(boards=[[dumbo, flying, self.FRED], []], ink=(3, 0), decks=[[self.FRED] * 3, []])
        self.assertEqual(sorted(a['source'] for a in self.legal(s) if a['kind'] == 'activate'), [1, 2])   # one each; not Fred
        s = self.drain(self.pick(s, kind='activate', source=2))
        self.assertEqual((len(s.players[0].hand), s.players[0].lore, s.players[0].ready_ink), (1, 1, 2))

    # ---- Dumbo - The Flying Elephant ------------------------------------------------------------------
    def test_dumbo_aerial_duo_chosen_character_gains_evasive_until_start_of_your_next_turn(self):
        # Any character incl. himself, not an opposing Ward one (8.15); 6.1.13.3 duration.
        s = self.e.scenario(hands=[[self.C('Dumbo - The Flying Elephant')], []],
                            boards=[[self.C('Dumbo - Ninth Wonder of the Universe'), self.FRED], [self.RAVEN, self.WARD]],
                            ink=(4, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(s)                                                      # Dumbo9 1, Fred 2, Raven 3, Ward 4, Flying 5
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 3, 5])
        self.assertFalse(self.can_skip(s))
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.kw(s, 2), {'Evasive': 1})
        self.assertTrue(self.has(s, kind='activate', source=2))               # MAKING HISTORY sees the granted Evasive
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2), {})

    # ---- DunBroch Family Tapestry ------------------------------------------------------------------
    def test_tapestry_torn_apart_enters_exerted_so_mend_the_bond_waits_a_turn(self):
        s = self.e.scenario(hands=[[self.C('DunBroch Family Tapestry')], []], ink=(2, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.drain(self.play(s))
        self.assertFalse(self.card(s, 1).ready)
        self.assertFalse(self.has(s, kind='activate'))
        s = self.end_turn(self.end_turn(s))
        self.assertTrue(self.has(s, kind='activate', source=1))

    def test_tapestry_mend_the_bond_each_player_shuffles_character_cards_from_discard_into_deck(self):
        s = self.scenario(discards=[[self.RAVEN, self.DISTRACT, self.FRED], [self.RAVEN, self.DISTRACT]],
                          boards=[[self.C('DunBroch Family Tapestry')], []], decks=[[self.DISTRACT] * 2, [self.DISTRACT] * 2])
        s = self.drain(self.pick(s, kind='activate', source=1))
        self.assertEqual(self.labels(s.players[0].discard), ['Distract', 'DunBroch Family Tapestry'])
        self.assertEqual(self.labels(s.players[1].discard), ['Distract'])
        self.assertEqual(sorted(self.labels(s.players[0].deck)),
                         ['Diablo - Watchful Raven', 'Distract', 'Distract', 'Donald Duck - Nephew Fred'])
        self.assertEqual(sorted(self.labels(s.players[1].deck)), ['Diablo - Watchful Raven', 'Distract', 'Distract'])

    # ---- Edgar Balthazar - Long-Suffering Butler ---------------------------------------------------------
    def test_edgar_trusty_umbrella_resist_2_only_while_undamaged(self):
        # Resist +N reduces damage dealt (8.8); the static stops once he has damage.
        s = self.e.scenario(boards=[[self.RAVEN], [self.exerted(self.C('Edgar Balthazar - Long-Suffering Butler'))]])
        self.assertEqual(self.kw(s, 2), {'Resist': 2})
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual(self.card(s, 2).damage, 1)
        self.assertEqual(self.kw(s, 2), {})
        s = self.e.scenario(boards=[[self.RAVEN], [{**self.exerted(self.C('Edgar Balthazar - Long-Suffering Butler')), 'damage': 1}]])
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual(self.card(s, 2).damage, 4)

    # ---- Edna Mode - Fashion Designer ------------------------------------------------------------------
    def edna_no_capes(self):
        s = self.e.scenario(hands=[[self.C('Edna Mode - Fashion Designer')], []],
                            boards=[[self.C("Detective's Badge")], [self.C('DunBroch Family Tapestry'), self.C('Club Door')]],
                            ink=(3, 0), decks=[[self.FRED] * 3, [self.RAVEN] * 3])
        return self.play(s)                                     # Badge 1 (cost 1), Tapestry 2 (cost 2), Club Door 3 (cost 3)

    def test_edna_no_capes_returns_item_cost_2_or_less_and_its_player_draws(self):
        # 6.1.5.1 "[A]. If you do, [B]"; "its player" draws.
        s = self.edna_no_capes()
        self.assertEqual(self.targets(s, 'resolve'), [1, 2])
        s = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual(self.labels(s.players[1].hand), ['DunBroch Family Tapestry', 'Diablo - Watchful Raven'])
        self.assertEqual(s.players[0].hand, [])
        s = self.drain(self.pick(self.edna_no_capes(), kind='resolve', target=1))
        self.assertEqual(self.labels(s.players[0].hand), ["Detective's Badge", 'Donald Duck - Nephew Fred'])
        self.assertEqual(s.players[1].hand, [])

    def test_edna_no_capes_declined_or_without_an_item_draws_nothing(self):
        # 6.1.4: declining "may" performs none of the sentence, so no draw either.
        s = self.drain(self.pick(self.edna_no_capes(), kind='resolve', skip=True))
        self.assertEqual((s.players[0].hand, s.players[1].hand), ([], []))
        s = self.e.scenario(hands=[[self.C('Edna Mode - Fashion Designer')], []], boards=[[], [self.C('Club Door')]],
                            ink=(3, 0), decks=[[self.FRED] * 3, [self.RAVEN] * 3])
        s = self.drain(self.play(s))
        self.assertEqual((s.players[0].hand, s.players[1].hand), ([], []))

    def test_edna_no_capes_cannot_choose_opposing_items_with_ward(self):
        # 8.15.1 "can't choose this card": four Leaning Tower of Cheese-a give their player's items Ward.
        tower = self.C('Leaning Tower of Cheese-a')
        s = self.e.scenario(hands=[[self.C('Edna Mode - Fashion Designer')], []],
                            boards=[[], [tower, tower, tower, tower, self.C('DunBroch Family Tapestry')]], ink=(3, 0))
        s = self.play(s)
        self.assertEqual(self.targets(s, 'resolve'), [])

    def test_edna_making_supers_fabulous_gives_your_supers_in_play_plus_1_lore_this_turn(self):
        # 6.4.2.2 applied static: only Supers in play when it resolves; opposing Supers excluded; ends this turn.
        bush = self.C('Dr. Bushroot - Evil Botanist')                         # Super, 3 lore
        s = self.e.scenario(hands=[[bush], []], boards=[[self.C('Edna Mode - Fashion Designer'), bush, self.FRED], [bush]],
                            ink=(5, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(self.pick(s, kind='quest', source=1), kind='resolve')
        self.assertEqual((self.lore(s, 2), self.lore(s, 3), self.lore(s, 4)), (4, 1, 3))
        s = self.drain(self.play(s))
        self.assertEqual(self.lore(s, 5), 3)                                  # played afterwards: not affected
        s = self.end_turn(s)
        self.assertEqual(self.lore(s, 2), 3)

    # ---- Edna Mode - Super Suit Designer ------------------------------------------------------------------
    def test_edna_key_accessory_readies_chosen_item_of_either_player(self):
        tapestry = self.C('DunBroch Family Tapestry')
        s = self.e.scenario(boards=[[self.C('Edna Mode - Super Suit Designer'), {'card': tapestry, 'ready': False}],
                                    [{'card': tapestry, 'ready': False}]])
        s = self.pick(s, kind='activate', source=1)
        self.assertFalse(self.card(s, 1).ready)                                # exert is the cost
        self.assertEqual(self.targets(s, 'resolve_action'), [2, 3])
        s = self.pick(s, kind='resolve_action', target=3)
        self.assertTrue(self.card(s, 3).ready)
        s = self.e.scenario(boards=[[{'card': self.C('Edna Mode - Super Suit Designer'), 'dry': False}, {'card': tapestry, 'ready': False}], []])
        self.assertFalse(self.has(s, kind='activate'))                         # 6.3.1.1

    def test_edna_all_the_basics_ward_only_with_your_item_named_super_suit(self):
        edna, suit = self.C('Edna Mode - Super Suit Designer'), self.C('Super Suit')
        self.assertEqual(self.kw(self.e.scenario(boards=[[edna, suit], []]), 1), {'Ward': 1})
        self.assertEqual(self.kw(self.e.scenario(boards=[[edna], [suit]]), 1), {})
        self.assertEqual(self.kw(self.e.scenario(boards=[[edna], []]), 1), {})
        s = self.e.scenario(hands=[[], [self.DISTRACT]], boards=[[edna, suit], [self.RAVEN]], ink=(0, 2), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(self.end_turn(s))
        self.assertEqual(self.targets(s, 'resolve_action'), [3])               # 8.15: the opponent can't choose Edna

    # ---- Education or Elimination -----------------------------------------------------------------------
    def education(self):
        s = self.e.scenario(hands=[[self.C('Education or Elimination')], []],
                            boards=[[self.FRED, {'card': self.RAVEN, 'damage': 1, 'dry': True}],
                                    [{'card': self.RAVEN, 'damage': 1}, {'card': self.WARD, 'damage': 1}, self.RAVEN]],
                            ink=(4, 0), decks=[[self.DISTRACT] * 3, [self.FRED] * 3])
        return self.pick(self.play(s), kind='resolve_action')        # Fred 1, own damaged Raven 2, opp damaged Raven 3, Ward 4, Raven 5

    def test_education_mode_draws_then_your_chosen_character_gets_lore_and_evasive_until_your_next_turn(self):
        s = self.pick(self.education(), kind='vm_branch', index=0)
        self.assertEqual(self.labels(s.players[0].hand), ['Distract'])
        self.assertEqual(self.targets(s, 'vm_target'), [1, 2])                 # "of yours"
        s = self.drain(self.pick(s, kind='vm_target', target=1))
        self.assertEqual((self.lore(s, 1), self.kw(s, 1)), (2, {'Evasive': 1}))
        s = self.end_turn(s)
        self.assertEqual((self.lore(s, 1), self.kw(s, 1)), (2, {'Evasive': 1}))
        s = self.end_turn(s)
        self.assertEqual((self.lore(s, 1), self.kw(s, 1)), (1, {}))

    def test_elimination_mode_banishes_chosen_damaged_character_not_an_opposing_ward_one(self):
        s = self.pick(self.education(), kind='vm_branch', index=1)
        self.assertEqual(self.targets(s, 'vm_target'), [2, 3])
        s = self.drain(self.pick(s, kind='vm_target', target=3))
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'])
        self.assertEqual(s.players[0].hand, [])

    # ---- Eeyore - Hunny Scholar ----------------------------------------------------------------------
    def test_eeyore_hunny_tactics_chosen_hunny_of_yours_gets_lore_and_ward_until_your_next_turn(self):
        piglet = self.C('Piglet - Hunny Mage Apprentice')
        s = self.e.scenario(boards=[[self.C('Eeyore - Hunny Scholar'), piglet, self.FRED], [piglet]], decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.targets(s, 'resolve'), [1, 2])                   # your Hunny characters, himself included
        self.assertFalse(self.can_skip(s))
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual((self.lore(s, 2), self.kw(s, 2)), (2, {'Ward': 1}))
        s = self.end_turn(s)
        self.assertEqual((self.lore(s, 2), self.kw(s, 2)), (2, {'Ward': 1}))
        s = self.end_turn(s)
        self.assertEqual((self.lore(s, 2), self.kw(s, 2)), (1, {}))

    # ---- Eeyore - In the Way ------------------------------------------------------------------------
    def test_eeyore_thanks_for_noticin_me_costs_1_less_per_exerted_character_on_either_side(self):
        eeyore, tapestry = self.C('Eeyore - In the Way'), self.C('DunBroch Family Tapestry')
        for mine, theirs in [(0, 0), (1, 2), (2, 2)]:
            for ink, playable in [(9 - mine - theirs, True), (8 - mine - theirs, False)]:
                with self.subTest(exerted=(mine, theirs), ink=ink):
                    boards = [[self.exerted(self.FRED)] * mine + [self.FRED],
                              [self.exerted(self.RAVEN)] * theirs + [{'card': tapestry, 'ready': False}]]   # an exerted item doesn't count
                    s = self.e.scenario(hands=[[eeyore], []], boards=boards, ink=(ink, 0))
                    self.assertEqual(self.has(s, kind='play'), playable)

    def test_eeyore_sorry_about_that_chosen_opposing_character_does_not_ready_at_their_next_turn(self):
        s = self.e.scenario(hands=[[self.C('Eeyore - In the Way')], []],
                            boards=[[self.exerted(self.FRED)], [self.exerted(self.RAVEN), self.exerted(self.WARD), self.C('Donald Duck - Vineling Rider')]],
                            ink=(7, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(s)
        self.assertEqual(self.targets(s, 'resolve'), [2, 4])                   # "choose": Ward can't be chosen (8.15)
        self.assertTrue(self.can_skip(s))                                       # "you may"
        s = self.drain(self.pick(s, kind='resolve', target=2))
        s = self.end_turn(s)
        self.assertEqual((self.card(s, 2).ready, self.card(s, 3).ready), (False, True))
        s = self.end_turn(self.end_turn(s))
        self.assertTrue(self.card(s, 2).ready)

    def test_eeyore_sorry_about_that_only_stops_the_start_of_turn_ready(self):
        # "can't ready at the start of their next turn": a ready effect later that turn still works.
        s = self.e.scenario(hands=[[self.C('Eeyore - In the Way')], [self.C("It's Gonna Be Great!")]],
                            boards=[[self.exerted(self.FRED)], [self.exerted(self.RAVEN)]], ink=(8, 2),
                            decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.drain(self.pick(self.play(s), kind='resolve', target=2))
        s = self.end_turn(s)
        self.assertFalse(self.card(s, 2).ready)
        s = self.drain(self.pick(self.play(s, 0), kind='resolve_action', target=2))
        self.assertTrue(self.card(s, 2).ready)

    # ---- Elinor - Renowned Diplomat ------------------------------------------------------------------
    def test_elinor_coordinated_efforts_with_3_exerted_characters_damages_gains_lore_and_draws(self):
        x = self.exerted(self.FRED)
        s = self.e.scenario(boards=[[self.C('Elinor - Renowned Diplomat'), x, x, x], [self.RAVEN, self.WARD]],
                            decks=[[self.DISTRACT] * 3, [self.FRED] * 3])
        s = self.end_turn(s)
        self.assertEqual(self.targets(s, 'resolve'), [5])                      # chosen opposing, not Ward
        s = self.pick(s, kind='resolve', target=5)
        self.assertEqual((self.card(s, 5).damage, s.players[0].lore, self.labels(s.players[0].hand)), (1, 1, ['Distract']))

    def test_elinor_coordinated_efforts_counts_only_your_exerted_characters(self):
        # 6.2.4: the "if" is checked on resolution; Elinor herself counts once exerted; opposing ones never.
        x = self.exerted(self.FRED)
        for boards, quest_elinor, fires in [([[None, x, x], [self.RAVEN]], False, False),
                                            ([[None, x, x], [self.RAVEN]], True, True),
                                            ([[None, x], [self.exerted(self.RAVEN)] * 3], False, False)]:
            with self.subTest(boards=boards, quest_elinor=quest_elinor):
                boards[0][0] = self.C('Elinor - Renowned Diplomat')
                s = self.e.scenario(boards=boards, decks=[[self.DISTRACT] * 3, [self.FRED] * 3])
                if quest_elinor:
                    s = self.pick(s, kind='quest', source=1)
                lore_before = s.players[0].lore
                s = self.drain(self.end_turn(s))
                self.assertEqual(s.players[0].lore - lore_before, 1 if fires else 0)
                self.assertEqual(len(s.players[0].hand), 1 if fires else 0)

    def test_elinor_coordinated_efforts_still_gains_lore_and_draws_with_no_choosable_opponent(self):
        # 1.2.3: do as much as possible; the damage has no legal choice.
        x = self.exerted(self.FRED)
        s = self.e.scenario(boards=[[self.C('Elinor - Renowned Diplomat'), x, x, x], [self.WARD]], decks=[[self.DISTRACT] * 3, [self.FRED] * 3])
        s = self.drain(self.end_turn(s))
        self.assertEqual((s.players[0].lore, len(s.players[0].hand), self.card(s, 5).damage), (1, 1, 0))

    def test_elinor_coordinated_efforts_not_at_the_end_of_opponents_turn(self):
        x = self.exerted(self.FRED)
        s = self.e.scenario(boards=[[self.C('Elinor - Renowned Diplomat'), x, x, x], [self.RAVEN]], decks=[[self.DISTRACT] * 3, [self.FRED] * 3])
        s = self.drain(self.end_turn(s))
        s = self.end_turn(s)
        self.assertEqual((s.active, s.bag, s.players[0].lore), (0, [], 1))

    # ---- Elisa Maza - Hardworking Detective --------------------------------------------------------------
    def test_elisa_follow_the_trail_you_choose_a_non_character_card_the_opponent_discards(self):
        badge = self.C("Detective's Badge")
        s = self.e.scenario(hands=[[self.C('Elisa Maza - Hardworking Detective')], [self.DISTRACT, self.FRED, badge]],
                            boards=[[self.C('Elisa Maza - Intrepid Investigator')], []], ink=(4, 0))
        s = self.pick(self.play(s), kind='resolve')
        self.assertEqual(s.selection['player'], 0)                             # "of your choice"
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 2])    # non-character cards only, no skip
        s = self.drain(self.pick(s, kind='vm_reveal_hand_discard', index=2))
        self.assertEqual(self.labels(s.players[1].discard), ["Detective's Badge"])
        self.assertEqual(self.labels(s.players[1].hand), ['Distract', 'Donald Duck - Nephew Fred'])

    def test_elisa_follow_the_trail_needs_another_detective_of_yours(self):
        # "another Detective character": herself and an opposing Detective don't count; another copy of her does.
        elisa = self.C('Elisa Maza - Hardworking Detective')
        for boards, fires in [([[self.FRED], [elisa]], False), ([[elisa], []], True)]:
            with self.subTest(boards=boards):
                s = self.e.scenario(hands=[[elisa], [self.DISTRACT]], boards=boards, ink=(4, 0))
                s = self.drain(self.play(s))
                self.assertEqual(self.labels(s.players[1].discard), ['Distract'] if fires else [])

    def test_elisa_follow_the_trail_sees_a_granted_detective_classification(self):
        # Chief Bogo - Calling the Shots: "Your other characters gain the Detective classification."
        s = self.e.scenario(hands=[[self.C('Elisa Maza - Hardworking Detective')], [self.DISTRACT]],
                            boards=[[self.C('Chief Bogo - Calling the Shots'), self.FRED], []], ink=(4, 0))
        s = self.drain(self.play(s))
        self.assertEqual(self.labels(s.players[1].discard), ['Distract'])

    # ---- Elisa Maza - Intrepid Investigator ------------------------------------------------------------
    def test_elisa_special_detail_plus_2_lore_with_two_other_characters_of_5_strength(self):
        elisa, ham = self.C('Elisa Maza - Intrepid Investigator'), self.C('Dr. Hamsterviel - Infamous Scientist')   # Ham 5/5
        cases = [([elisa, ham, self.BIG], [], 3), ([elisa, ham], [], 1), ([elisa, ham], [self.BIG], 1),
                 ([elisa, ham, self.C('Elisa Maza - Transformed Gargoyle')], [], 1)]   # 4 strength isn't enough
        for mine, theirs, lore in cases:
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                self.assertEqual(self.lore(self.e.scenario(boards=[mine, theirs]), 1), lore)

    def test_elisa_special_detail_reads_current_strength(self):
        s = self.e.scenario(hands=[[self.DISTRACT], []],
                            boards=[[self.C('Elisa Maza - Intrepid Investigator'), self.C('Dr. Hamsterviel - Infamous Scientist'), self.BIG], []],
                            ink=(2, 0), decks=[[self.FRED] * 3, []])
        self.assertEqual(self.lore(s, 1), 3)
        s = self.drain(self.pick(self.play(s), kind='resolve_action', target=2))
        self.assertEqual((self.strength(s, 2), self.lore(s, 1)), (3, 1))

    # ---- Elisa Maza - Transformed Gargoyle ------------------------------------------------------------
    def test_elisa_forever_strong_your_characters_strength_not_below_printed(self):
        s = self.e.scenario(hands=[[self.DISTRACT], []],
                            boards=[[self.C('Elisa Maza - Transformed Gargoyle'), self.RAVEN], [self.RAVEN]],
                            ink=(2, 0), decks=[[self.FRED] * 9, []])
        for target, strength in [(1, 4), (2, 3), (3, 1)]:                       # opposing Raven isn't protected
            with self.subTest(target=target):
                t = self.drain(self.pick(self.play(s), kind='resolve_action', target=target))
                self.assertEqual(self.strength(t, target), strength)

    def test_elisa_stone_by_day_blocks_readying_with_3_or_more_cards_in_hand(self):
        # Ready step (3.2.1.1) counts the hand before the Draw step; a ready effect is blocked too.
        elisa = self.C('Elisa Maza - Transformed Gargoyle')
        for hand, readies in [(3, False), (2, True)]:
            with self.subTest(hand=hand):
                s = self.e.scenario(hands=[[self.DISTRACT] * hand, []], boards=[[self.exerted(elisa)], []],
                                    decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
                s = self.end_turn(self.end_turn(s))
                self.assertEqual(self.card(s, 1).ready, readies)
                s = self.e.scenario(hands=[[self.C("It's Gonna Be Great!")] + [self.DISTRACT] * hand, []],
                                    boards=[[self.exerted(elisa)], []], ink=(2, 0))
                s = self.drain(self.pick(self.play(s), kind='resolve_action', target=1))
                self.assertEqual(self.card(s, 1).ready, readies)

    # ---- Ellie Fredricksen - Adventure Partner ------------------------------------------------------------
    def test_ellie_always_with_you_puts_this_card_into_inkwell_facedown_exerted(self):
        ellie = self.C('Ellie Fredricksen - Adventure Partner')
        s = self.scenario(discards=[[ellie, self.FRED], []],
                          boards=[[ellie], [self.exerted(self.C('Dr. Hamsterviel - Infamous Scientist'))]], ink=(2, 0),
                          decks=[[self.FRED] * 3, [self.FRED] * 3])
        source = self.card(s, 1).card.instance
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertTrue(self.can_skip(s))
        s = self.pick(s, kind='resolve', target=None)
        self.assertEqual(len(self.legal(s)), 1)                                  # only this card, not the other copy
        s = self.drain(s)
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink), (3, 2))                  # exerted: no extra ink this turn
        self.assertIn(source, [c.instance for c in p.inkwell])
        self.assertEqual(self.labels(p.discard), ['Ellie Fredricksen - Adventure Partner', 'Donald Duck - Nephew Fred'])
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.players[0].ready_ink, 3)

    def test_ellie_always_with_you_declined_stays_in_discard_and_works_on_opponents_turn(self):
        ellie = self.C('Ellie Fredricksen - Adventure Partner')
        s = self.e.scenario(boards=[[ellie], [self.exerted(self.C('Dr. Hamsterviel - Infamous Scientist'))]], ink=(2, 0))
        s = self.drain(self.pick(self.pick(s, kind='challenge', source=1, target=2), kind='resolve', skip=True))
        self.assertEqual((len(s.players[0].inkwell), self.labels(s.players[0].discard)), (2, ['Ellie Fredricksen - Adventure Partner']))
        s = self.e.scenario(boards=[[self.exerted(ellie)], [self.C('Dr. Hamsterviel - Infamous Scientist')]], ink=(2, 0),
                            decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(self.end_turn(s), kind='challenge', source=2, target=1)
        s = self.drain(self.pick(s, kind='resolve', target=None))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].discard), (3, []))


if __name__ == '__main__':
    unittest.main()
