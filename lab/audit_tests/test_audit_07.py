"""Batch 07 card audit: each test names the Core card and the official rule it pins.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_07

Rule numbers refer to references/rules-2026-10.txt. Only behaviour that follows the printed text and
the rules is pinned here.

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import LAB
from engine import Engine
from rules_catalog import load_catalog

_ENGINE = None


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit07(unittest.TestCase):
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
        """Take the one legal action whose fields match `want`."""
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
        """Finish pending selections and the bag with the first legal option (used where only one option exists)."""
        while s.selection or s.bag or any(a['kind'] == 'resolve_action' for a in self.legal(s)):
            s = self.e.step(s, self.legal(s)[0])
        return s

    def end_turn(self, s):
        return self.pick(s, kind='end')

    def target_uids(self, s, kind):
        return sorted(a['target'] for a in self.legal(s) if a['kind'] == kind and a.get('target') is not None)

    # fillers
    @property
    def FRED(self):          # Donald Duck - Nephew Fred: vanilla 1-cost 2/2/1 Ruby Storyborn Ally
        return self.C('Donald Duck - Nephew Fred')

    @property
    def RAVEN(self):         # Diablo - Watchful Raven: vanilla 2-cost 3/3/2 Ruby Storyborn Ally
        return self.C('Diablo - Watchful Raven')

    @property
    def DISTRACT(self):
        return self.C('Distract')

    @property
    def WARD(self):          # Aladdin - Prince Ali has Ward
        return self.C('Aladdin - Prince Ali')

    # ---- card data ---------------------------------------------------------------------------
    def test_printed_data_matches_engine_catalog_for_every_batch_card(self):
        with open(LAB / 'engine-rs/data/cards.json') as f:
            printed = json.load(f)['cards']
        batch = ['David Xanatos - Arcane Industrialist', 'David Xanatos - Charismatic Leader', 'David Xanatos - Steel Clan Leader',
                 'Della Duck - Returning Mother', "Della's Moon Lullaby", 'Demona - Betrayer of the Clan',
                 'Demona - Imperious Spellcaster', 'Demona - Scourge of the Wyvern Clan', "Detective's Badge", 'Develop Your Brain',
                 'Dewey - Showy Nephew', 'Diablo - Protecting His Mistress', 'Diablo - Stone Servant', 'Diablo - Watchful Raven',
                 'Dig a Little Deeper', 'Dinky - Has the Brains', 'Dinner Bell', 'Discarded Armor', 'Distract',
                 'Do You Want to Build A Snowman?', 'Doc - Taking Notes', 'Dolores Madrigal - Easy Listener',
                 'Dolores Madrigal - Hears Everything', 'Don Karnage - Debonair Pirate', "Don Karnage - Khan's Courier",
                 "Don't Be Nervous", 'Donald Duck - Along for the Ride', 'Donald Duck - Distracted Traveler',
                 'Donald Duck - Fred Honeywell', 'Donald Duck - Ghost Hunter', 'Donald Duck - Nephew Fred',
                 'Donald Duck - Perfect Gentleman', 'Donald Duck - Ruby Champion']
        by_name = {c['full_name']: c for c in printed}
        for label in batch:
            with self.subTest(card=label):
                p, d = by_name[label], self.e.cards[self.C(label)]
                self.assertEqual((d['cost'], d['inkable'], d['type'], d['colors']), (p['cost'], p['inkable'], p['type'], p['colors']))
                self.assertEqual(d['classifications'], p['subtypes'])
                if p['type'] == 'Character':
                    self.assertEqual((d['strength'], d['willpower'], d['lore']), (p['strength'], p['willpower'], p['lore']))
                printed_keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(d['keywords'], printed_keywords)

    def test_vanilla_cards_have_no_abilities(self):
        for label in ['David Xanatos - Arcane Industrialist', 'Diablo - Watchful Raven', "Don Karnage - Khan's Courier",
                      'Donald Duck - Nephew Fred']:
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics'], d['keywords']), ([], [], {}))

    # ---- David Xanatos - Charismatic Leader --------------------------------------------------
    def xanatos_board(self, extra_own=(), opponent=()):
        return [[self.C('David Xanatos - Charismatic Leader'), *extra_own], list(opponent)]

    def test_xanatos_learn_from_everything_draws_when_your_character_is_banished_on_your_turn(self):
        # 6.1.13.1 "During your turn"; trigger "whenever one of your characters is banished" -> draw a card.
        s = self.e.scenario(boards=[[self.C('David Xanatos - Charismatic Leader'), self.FRED],
                                    [{'card': self.RAVEN, 'ready': False}]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='challenge', source=2, target=3)        # Fred (2/2) challenges Raven (3/3) and is banished
        self.assertEqual(self.labels(s.players[0].discard), ['Donald Duck - Nephew Fred'])
        s = self.pick(s, kind='resolve')
        self.assertEqual(len(s.players[0].hand), 1)

    def test_xanatos_learn_from_everything_not_during_opponents_turn(self):
        # 6.1.13.1: "During your turn" - an opponent banishing your character on their turn draws nothing.
        s = self.e.scenario(boards=[[self.C('David Xanatos - Charismatic Leader'), {'card': self.FRED, 'ready': False}],
                                    [self.RAVEN]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.end_turn(s)                                          # p1's turn; p1 drew 1
        s = self.pick(s, kind='challenge', source=3, target=2)
        self.assertEqual(self.labels(s.players[0].discard), ['Donald Duck - Nephew Fred'])
        self.assertEqual(s.bag, [])
        self.assertEqual(len(s.players[0].hand), 0)

    def test_xanatos_learn_from_everything_ignores_opposing_characters(self):
        # "one of your characters": an opposing character banished on your turn does not trigger it.
        s = self.e.scenario(boards=[[self.C('David Xanatos - Charismatic Leader')], [{'card': self.FRED, 'ready': False}]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual(self.labels(s.players[1].discard), ['Donald Duck - Nephew Fred'])
        self.assertEqual(s.bag, [])
        self.assertEqual(len(s.players[0].hand), 0)

    def test_xanatos_learn_from_everything_sees_himself_banished_on_your_turn(self):
        # 7.4.3: leaves-play triggers "see" the source card leaving; Xanatos is "one of your characters".
        s = self.e.scenario(boards=[[self.C('David Xanatos - Charismatic Leader')],
                                    [{'card': self.C('David Xanatos - Arcane Industrialist'), 'ready': False}]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='challenge', source=1, target=2)        # 5/5 into 6/5: both banished
        s = self.drain(s)
        self.assertEqual(len(s.players[0].hand), 1)

    def test_xanatos_learn_from_everything_two_copies_draw_two(self):
        xan = self.C('David Xanatos - Charismatic Leader')
        s = self.e.scenario(boards=[[xan, xan, self.FRED], [{'card': self.RAVEN, 'ready': False}]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='challenge', source=3, target=4)
        self.assertEqual(len(s.bag), 2)
        s = self.drain(s)
        self.assertEqual(len(s.players[0].hand), 2)

    def test_xanatos_what_are_you_waiting_for_gives_chosen_character_rush_this_turn(self):
        # Trigger on quest; "chosen character" (any character, mandatory, 6.1.3); Rush lets a drying
        # character challenge (8.9); "this turn" ends in the End-of-Turn Phase (6.1.13.4).
        s = self.e.scenario(boards=[[self.C('David Xanatos - Charismatic Leader'), {'card': self.FRED, 'dry': False}],
                                    [{'card': self.RAVEN, 'ready': False}]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        self.assertFalse(self.has(s, kind='challenge', source=2))
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(sorted(a.get('target') for a in self.legal(s)), [1, 2, 3])   # any character, no skip
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.kw(s, 2).get('Rush'), 1)
        self.assertTrue(self.has(s, kind='challenge', source=2, target=3))
        s = self.end_turn(s)
        self.assertNotIn('Rush', self.kw(s, 2))

    def test_xanatos_rush_target_respects_ward(self):
        # 8.15 Ward: opponents can't choose a Ward character.
        s = self.e.scenario(boards=[[self.C('David Xanatos - Charismatic Leader')], [self.WARD, self.RAVEN]])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(sorted(a.get('target') for a in self.legal(s)), [1, 3])

    # ---- David Xanatos - Steel Clan Leader -------------------------------------------------
    def test_steel_clan_leader_discards_to_deal_2_damage_to_chosen_character(self):
        # "you may choose and discard a card to deal 2 damage to chosen character" (6.1.5.1 [A] to [B]).
        s = self.e.scenario(hands=[[self.C('David Xanatos - Steel Clan Leader'), self.DISTRACT], []],
                            boards=[[], [self.C('David Xanatos - Arcane Industrialist')]], ink=(3, 0))
        s = self.play(s)
        s = self.pick(s, kind='resolve', target=1)
        s = self.pick(s, kind='vm_discard_payment', index=0)
        self.assertEqual(self.labels(s.players[0].discard), ['Distract'])
        self.assertEqual(self.card(s, 1).damage, 2)

    def test_steel_clan_leader_may_is_declined(self):
        # 6.1.4: declining "may" performs no part of the sentence: no discard, no damage.
        s = self.e.scenario(hands=[[self.C('David Xanatos - Steel Clan Leader'), self.DISTRACT], []],
                            boards=[[], [self.C('David Xanatos - Arcane Industrialist')]], ink=(3, 0))
        s = self.play(s)
        s = self.pick(s, kind='resolve', skip=True)
        self.assertEqual(self.labels(s.players[0].hand), ['Distract'])
        self.assertEqual(self.card(s, 1).damage, 0)

    def test_steel_clan_leader_with_empty_hand_deals_no_damage(self):
        # 6.1.4.1 / 6.1.5.1: with no card to discard, [A] can't be done, so [B] (the damage) doesn't happen.
        s = self.e.scenario(hands=[[self.C('David Xanatos - Steel Clan Leader')], []],
                            boards=[[], [self.C('David Xanatos - Arcane Industrialist')]], ink=(3, 0))
        s = self.play(s)
        for a in list(self.legal(s)):
            if a['kind'] != 'resolve':
                continue
            t = self.e.step(s, a)
            while t.selection or t.bag:
                t = self.e.step(t, self.legal(t)[0])
            self.assertEqual(self.card(t, 1).damage, 0, a)

    # ---- Della Duck - Returning Mother -------------------------------------------------------
    def test_della_duck_readies_boost_character_which_then_cannot_quest_or_challenge(self):
        # "you may ready chosen character with Boost. If you do, they can't quest or challenge for the rest of this turn."
        alice = self.C('Alice - Well-Read Whisper')              # has Boost 2
        s = self.e.scenario(hands=[[self.C('Della Duck - Returning Mother')], []],
                            boards=[[{'card': alice, 'ready': False, 'dry': True}, self.FRED], [{'card': self.RAVEN, 'ready': False}]],
                            ink=(4, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s)
        self.assertEqual(sorted(a.get('target') for a in self.legal(s) if not a.get('skip')), [1])   # only the Boost character
        s = self.pick(s, kind='resolve', target=1)
        self.assertTrue(self.card(s, 1).ready)
        self.assertFalse(self.has(s, kind='quest', source=1))
        self.assertFalse(self.has(s, kind='challenge', source=1))
        s = self.end_turn(s)
        s = self.end_turn(s)
        self.assertTrue(self.has(s, kind='quest', source=1))     # "for the rest of this turn" only

    def test_della_duck_without_boost_character_does_nothing(self):
        s = self.e.scenario(hands=[[self.C('Della Duck - Returning Mother')], []],
                            boards=[[{'card': self.FRED, 'ready': False}], []], ink=(4, 0))
        s = self.play(s)
        while s.bag:
            s = self.e.step(s, self.legal(s)[0])
        self.assertFalse(self.card(s, 1).ready)

    # ---- Della's Moon Lullaby ---------------------------------------------------------------
    def test_moon_lullaby_minus_2_strength_until_start_of_your_next_turn_and_draw(self):
        # 6.1.13.3 "until the start of your next turn" (ends in your Ready step, 3.2.1.3); song sung by cost >= 2 (5.4).
        s = self.e.scenario(hands=[[self.C("Della's Moon Lullaby")], []], boards=[[self.RAVEN], [self.FRED]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='sing', source=1)
        self.assertEqual(self.target_uids(s, 'resolve_action'), [2])   # opposing only
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(self.strength(s, 2), 0)
        self.assertEqual(self.labels(s.players[0].hand), ['Distract'])
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 0)                 # still applies on the opponent's turn
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 2)

    def test_moon_lullaby_still_draws_without_an_opposing_target(self):
        s = self.e.scenario(hands=[[self.C("Della's Moon Lullaby")], []], boards=[[self.RAVEN], [self.WARD]],
                            decks=[[self.DISTRACT] * 3, []])
        s = self.pick(s, kind='sing', source=1)
        while s.selection or s.bag or any(a['kind'] == 'resolve_action' for a in self.legal(s)):
            s = self.e.step(s, self.legal(s)[0])
        self.assertEqual(self.labels(s.players[0].hand), ['Distract'])
        self.assertEqual(self.strength(s, 2), 2)                 # Ward character can't be chosen (8.15)

    def test_moon_lullaby_cannot_be_sung_by_cost_1_character(self):
        s = self.e.scenario(hands=[[self.C("Della's Moon Lullaby")], []], boards=[[self.FRED], []])
        self.assertFalse(self.has(s, kind='sing'))

    # ---- Demona: STONE BY DAY (all three) and Challenger +2 -----------------------------------
    def test_demona_stone_by_day_cannot_ready_with_3_or_more_cards_in_hand(self):
        # Static "If you have 3 or more cards in your hand, this character can't ready." The Ready step (3.2.1.1)
        # comes before the Draw step (3.2.3), so the hand is counted before the turn's draw.
        for label in ['Demona - Betrayer of the Clan', 'Demona - Imperious Spellcaster', 'Demona - Scourge of the Wyvern Clan']:
            with self.subTest(card=label):
                for hand, readies in [(3, False), (2, True)]:
                    s = self.e.scenario(hands=[[self.DISTRACT] * hand, []], boards=[[{'card': self.C(label), 'ready': False}], []],
                                        decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
                    s = self.end_turn(self.end_turn(s))
                    self.assertEqual(self.card(s, 1).ready, readies, hand)

    def test_demona_betrayer_has_challenger_2(self):
        s = self.e.scenario(boards=[[self.C('Demona - Betrayer of the Clan')], [{'card': self.RAVEN, 'ready': False}]])
        self.assertEqual(self.kw(s, 1), {'Challenger': 2})
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'])

    # ---- Demona - Imperious Spellcaster -----------------------------------------------------
    def test_imperious_spellcaster_discard_cost_gives_chosen_gargoyle_rush_and_evasive(self):
        # Cost "Choose and discard a card" (1.5.3: paid in full or not at all); no exert, so usable while drying (6.3.1.1);
        # "chosen Gargoyle character" (any side); "until the start of your next turn" (6.1.13.3).
        s = self.e.scenario(hands=[[self.DISTRACT], []],
                            boards=[[{'card': self.C('Demona - Imperious Spellcaster'), 'dry': False}, self.FRED],
                                    [self.C('Demona - Betrayer of the Clan')]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Distract'])
        self.assertEqual(self.target_uids(s, 'resolve_action'), [1, 3])     # Gargoyles only, not Fred
        s = self.pick(s, kind='resolve_action', target=1)
        self.assertEqual({k: self.kw(s, 1).get(k) for k in ('Rush', 'Evasive')}, {'Rush': 1, 'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1).get('Evasive'), 1)                     # still there on the opponent's turn
        s = self.end_turn(s)
        self.assertNotIn('Evasive', self.kw(s, 1))

    def test_imperious_spellcaster_cannot_activate_with_empty_hand(self):
        s = self.e.scenario(boards=[[self.C('Demona - Imperious Spellcaster')], []])
        self.assertFalse(self.has(s, kind='activate'))

    # ---- Demona - Scourge of the Wyvern Clan ------------------------------------------------
    def test_scourge_exerts_all_opposing_including_ward_then_refills_hands_to_3(self):
        # No choice is made (8.15.2 Ward doesn't stop it); "Then" sequences the refill; a player with 3+ draws nothing.
        s = self.e.scenario(hands=[[self.C('Demona - Scourge of the Wyvern Clan')], [self.DISTRACT] * 4],
                            boards=[[self.FRED], [self.RAVEN, self.WARD]],
                            decks=[[self.DISTRACT] * 5, [self.DISTRACT] * 5], ink=(6, 0))
        s = self.play(s)
        s = self.pick(s, kind='resolve')
        self.assertEqual([b.ready for b in s.players[1].board], [False, False])
        self.assertTrue(self.card(s, 1).ready)
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (3, 4))
        self.assertFalse([r for r in s.history if r['event'] == 'chosen'])

    def test_scourge_refill_tops_up_partial_hands_and_survives_short_deck(self):
        # "draws until they have 3": 1 card -> draws 2; an empty deck draws nothing and doesn't end the game (1.8.1.2).
        s = self.e.scenario(hands=[[self.C('Demona - Scourge of the Wyvern Clan'), self.DISTRACT, self.DISTRACT], [self.DISTRACT]],
                            boards=[[], [self.FRED]], decks=[[], [self.DISTRACT] * 5], ink=(6, 0))
        s = self.play(s)
        s = self.pick(s, kind='resolve')
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (2, 3))
        self.assertIsNone(s.winner)

    # ---- Detective's Badge ------------------------------------------------------------------
    def test_detectives_badge_needs_exert_and_1_ink(self):
        # 1.5.3 / 6.1.5: an ink cost must be paid in full; items can be used the turn they're played (6.3.1.2).
        s = self.e.scenario(hands=[[self.C("Detective's Badge")], []], boards=[[self.FRED], []], ink=(1, 0))
        s = self.play(s)
        self.assertFalse(self.has(s, kind='activate'))
        s = self.e.scenario(hands=[[self.C("Detective's Badge")], []], boards=[[self.FRED], []], ink=(2, 0))
        s = self.play(s)
        self.assertTrue(self.has(s, kind='activate', source=2))

    def test_detectives_badge_grants_resist_and_detective_until_start_of_your_next_turn(self):
        s = self.e.scenario(boards=[[self.C("Detective's Badge"), self.FRED], [self.RAVEN]], ink=(1, 0),
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.target_uids(s, 'resolve_action'), [2, 3])     # any character
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertFalse(self.card(s, 1).ready)
        self.assertEqual(s.players[0].ready_ink, 0)
        fred = self.card(s, 2)
        self.assertEqual(self.kw(s, 2).get('Resist'), 1)
        self.assertIn('Detective', self.e.classifications(s, fred))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2).get('Resist'), 1)
        s = self.end_turn(s)
        self.assertNotIn('Resist', self.kw(s, 2))
        self.assertNotIn('Detective', self.e.classifications(s, self.card(s, 2)))


    # ---- Develop Your Brain -----------------------------------------------------------------
    def test_develop_your_brain_one_of_top_2_to_hand_other_to_bottom(self):
        s = self.e.scenario(hands=[[self.C('Develop Your Brain')], []], decks=[[self.FRED, self.RAVEN, self.DISTRACT], []], ink=(1, 0))
        s = self.play(s)
        s = self.pick(s, kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.legal(s) if a['kind'] == 'vm_reveal_take'), [0, 1])   # no "take none"
        s = self.drain(self.pick(s, kind='vm_reveal_take', index=1))
        self.assertEqual(self.labels(s.players[0].hand), ['Diablo - Watchful Raven'])
        self.assertEqual(self.labels(s.players[0].deck), ['Distract', 'Donald Duck - Nephew Fred'])

    # ---- Diablo - Protecting His Mistress ----------------------------------------------------
    def test_diablo_flurry_of_feathers_gives_your_maleficent_resist_1_only(self):
        mal = next(c for c, d in self.e.cards.items() if d['type'] == 'Character' and 'Maleficent' in d['names']
                   and not d['keywords'] and not d['statics'])
        s = self.e.scenario(boards=[[self.C('Diablo - Protecting His Mistress'), mal, self.FRED], [mal]])
        self.assertEqual(self.kw(s, 2).get('Resist'), 1)
        self.assertNotIn('Resist', self.kw(s, 1))
        self.assertNotIn('Resist', self.kw(s, 3))
        self.assertNotIn('Resist', self.kw(s, 4))                 # opposing Maleficent: "Your characters"

    # ---- Diablo - Stone Servant ----------------------------------------------------------------
    def test_stone_servant_cruel_intent_needs_a_villain_in_play(self):
        # 6.1.13.5 "While you have a Villain character in play": +2 strength and +1 lore.
        s = self.e.scenario(boards=[[self.C('Diablo - Stone Servant')], [self.C('David Xanatos - Arcane Industrialist')]])
        self.assertEqual((self.strength(s, 1), self.lore(s, 1)), (1, 1))  # an opposing Villain doesn't count
        s = self.e.scenario(boards=[[self.C('Diablo - Stone Servant'), self.C('David Xanatos - Arcane Industrialist')], []])
        self.assertEqual((self.strength(s, 1), self.lore(s, 1)), (3, 2))

    def test_stone_servant_villainous_bond_only_while_exerted(self):
        xan = self.C('David Xanatos - Arcane Industrialist')     # Villain
        for diablo_ready, challengeable in [(False, False), (True, True)]:
            s = self.e.scenario(boards=[[{'card': self.C('Diablo - Stone Servant'), 'ready': diablo_ready},
                                         {'card': xan, 'ready': False}, {'card': self.FRED, 'ready': False}],
                                        [self.C('Demona - Betrayer of the Clan')]],
                                decks=[[self.DISTRACT] * 2, [self.DISTRACT] * 2])
            s = self.end_turn(s)
            s.players[0].board[0].ready = diablo_ready              # p0's cards ready only in p0's own Ready step
            self.assertEqual(self.has(s, kind='challenge', source=4, target=2), challengeable, diablo_ready)
            self.assertTrue(self.has(s, kind='challenge', source=4, target=3))   # non-Villain still challengeable

    # ---- Dig a Little Deeper ----------------------------------------------------------------
    def test_dig_a_little_deeper_puts_2_of_top_7_in_hand_rest_on_bottom(self):
        deck = [self.FRED, self.RAVEN, self.DISTRACT, self.FRED, self.RAVEN, self.DISTRACT, self.FRED, self.C('Dinner Bell')]
        s = self.e.scenario(hands=[[self.C('Dig a Little Deeper')], []], decks=[deck, []], ink=(8, 0))
        s = self.play(s)
        s = self.pick(s, kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.legal(s) if a['kind'] == 'vm_reveal_take'), list(range(7)))
        s = self.pick(s, kind='vm_reveal_take', index=1)              # Raven
        s = self.pick(s, kind='vm_reveal_take', index=1)              # then Distract (the looked list closes up)
        s = self.drain(s)
        self.assertEqual(sorted(self.labels(s.players[0].hand)), ['Diablo - Watchful Raven', 'Distract'])
        self.assertEqual(len(s.players[0].deck), 6)
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Dinner Bell')     # 8th card stays on top; 5 others went under it

    def test_dig_a_little_deeper_has_sing_together_8(self):
        cheap = self.e.scenario(hands=[[self.C('Dig a Little Deeper')], []], boards=[[self.C('Demona - Scourge of the Wyvern Clan')], []])
        self.assertFalse(self.has(cheap, kind='begin_singing'))          # total cost 6 < 8
        s = self.e.scenario(hands=[[self.C('Dig a Little Deeper')], []],
                            boards=[[self.C('Demona - Scourge of the Wyvern Clan'), self.RAVEN], []])
        self.assertTrue(self.has(s, kind='begin_singing'))              # 6 + 2 = 8

    # ---- Dinky - Has the Brains ---------------------------------------------------------------
    def test_dinky_opponent_chooses_their_own_character_and_deals_1_damage(self):
        # "each opponent chooses one of their characters": the opponent makes the choice (6.1.3), so Ward is irrelevant.
        s = self.e.scenario(hands=[[self.C('Dinky - Has the Brains')], []], boards=[[self.FRED], [self.WARD, self.RAVEN]], ink=(2, 0))
        s = self.play(s)
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.selection['player'], 1)
        self.assertEqual(self.target_uids(s, 'vm_choose'), [2, 3])
        s = self.pick(s, kind='vm_choose', target=2)
        self.assertEqual(self.card(s, 2).damage, 1)
        self.assertEqual(self.card(s, 1).damage, 0)

    def test_dinky_with_no_opposing_characters_does_nothing(self):
        s = self.e.scenario(hands=[[self.C('Dinky - Has the Brains')], []], boards=[[self.FRED], []], ink=(2, 0))
        s = self.play(s)
        while s.bag or s.selection:
            s = self.e.step(s, self.legal(s)[0])
        self.assertEqual(self.card(s, 1).damage, 0)

    # ---- Dinner Bell ---------------------------------------------------------------------------
    def test_dinner_bell_draws_equal_to_damage_then_banishes_chosen_own_character(self):
        s = self.e.scenario(boards=[[self.C('Dinner Bell'), {'card': self.C('David Xanatos - Arcane Industrialist'), 'damage': 3}],
                                    [self.RAVEN]], decks=[[self.DISTRACT] * 5, []], ink=(2, 0))
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.target_uids(s, 'resolve_action'), [2])     # "of yours"
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(len(s.players[0].hand), 3)
        self.assertEqual(self.labels(s.players[0].discard), ['David Xanatos - Arcane Industrialist'])
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_dinner_bell_undamaged_target_draws_nothing_but_is_banished(self):
        s = self.e.scenario(boards=[[self.C('Dinner Bell'), self.FRED], []], decks=[[self.DISTRACT] * 5, []], ink=(2, 0))
        s = self.pick(s, kind='activate', source=1)
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(len(s.players[0].hand), 0)
        self.assertEqual(self.labels(s.players[0].discard), ['Donald Duck - Nephew Fred'])

    def test_dinner_bell_needs_2_ink(self):
        s = self.e.scenario(boards=[[self.C('Dinner Bell'), self.FRED], []], ink=(1, 0))
        self.assertFalse(self.has(s, kind='activate'))

    # ---- Discarded Armor -----------------------------------------------------------------------
    def test_discarded_armor_resist_only_if_you_discarded_this_turn(self):
        imperious = self.C('Demona - Imperious Spellcaster')
        s = self.e.scenario(hands=[[self.DISTRACT], []], boards=[[self.C('Discarded Armor'), imperious], [self.RAVEN]],
                            decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        if self.has(s, kind='activate', source=1):                     # condition false: activation does nothing
            t = self.pick(s, kind='activate', source=1)
            while t.selection or t.bag or any(a['kind'] == 'resolve_action' for a in self.legal(t)):
                t = self.e.step(t, self.legal(t)[0])
            self.assertNotIn('Resist', self.kw(t, 2))
        s = self.pick(s, kind='activate', source=2)                     # Demona's cost discards a card
        s = self.pick(s, kind='resolve_action', target=2)
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.target_uids(s, 'resolve_action'), [2])     # "chosen character of yours"
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(self.kw(s, 2).get('Resist'), 1)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2).get('Resist'), 1)
        s = self.end_turn(s)
        self.assertNotIn('Resist', self.kw(s, 2))

    # ---- Distract -------------------------------------------------------------------------------
    def test_distract_minus_2_strength_this_turn_and_draw(self):
        s = self.e.scenario(hands=[[self.DISTRACT], []], boards=[[self.FRED], [self.RAVEN]],
                            decks=[[self.RAVEN] * 2, [self.FRED] * 2], ink=(2, 0))
        s = self.play(s)
        self.assertEqual(self.target_uids(s, 'resolve_action'), [1, 2])
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(self.strength(s, 2), 1)
        self.assertEqual(self.labels(s.players[0].hand), ['Diablo - Watchful Raven'])
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 3)

    # ---- Do You Want to Build A Snowman? ----------------------------------------------------------
    def test_snowman_opponent_picks_yes_and_you_gain_3_lore(self):
        s = self.e.scenario(hands=[[self.C('Do You Want to Build A Snowman?')], []], boards=[[], [self.FRED]], ink=(3, 0))
        s = self.pick(self.play(s), kind='resolve_action')
        self.assertEqual(s.selection['player'], 1)
        s = self.pick(s, kind='vm_choice_mode', index=0)
        self.assertEqual((s.players[0].lore, len(s.players[1].board)), (3, 1))

    def test_snowman_opponent_picks_no_and_bottoms_a_character_they_choose(self):
        s = self.e.scenario(hands=[[self.C('Do You Want to Build A Snowman?')], []], boards=[[], [self.FRED, self.RAVEN]],
                            decks=[[], [self.DISTRACT]], ink=(3, 0))
        s = self.pick(self.play(s), kind='resolve_action')
        s = self.pick(s, kind='vm_choice_mode', index=1)
        self.assertEqual(s.selection['player'], 1)
        s = self.drain(self.pick(s, kind='vm_choose', target=2))
        self.assertEqual(self.labels(s.players[1].deck), ['Distract', 'Diablo - Watchful Raven'])
        self.assertEqual(s.players[0].lore, 0)

    # ---- Doc - Taking Notes ---------------------------------------------------------------------
    def test_doc_draws_with_another_seven_dwarfs_or_a_princess(self):
        dwarf = next(c for c, d in self.e.cards.items() if 'Seven Dwarfs' in d['classifications'] and d['label'] != 'Doc - Taking Notes'
                     and not d['effects'] and not d['statics'])
        princess = next(c for c, d in self.e.cards.items() if 'Princess' in d['classifications'] and d['type'] == 'Character'
                        and not d['effects'] and not d['statics'])
        for board, draws in [([], 0), ([self.FRED], 0), ([dwarf], 1), ([princess], 1)]:
            s = self.e.scenario(hands=[[self.C('Doc - Taking Notes')], []], boards=[board, []], decks=[[self.DISTRACT] * 2, []], ink=(4, 0))
            s = self.play(s)
            while s.bag:
                s = self.e.step(s, self.legal(s)[0])
            self.assertEqual(len(s.players[0].hand), draws, self.labels(board))

    def test_doc_second_copy_counts_the_first_as_another_seven_dwarfs(self):
        # Two copies: the first Doc alone draws nothing ("another"); the second sees the first and draws.
        doc = self.C('Doc - Taking Notes')
        s = self.e.scenario(hands=[[doc, doc], []], decks=[[self.FRED] * 4, []], ink=(8, 0))
        s = self.drain(self.play(s))
        self.assertEqual(self.labels(s.players[0].hand), ['Doc - Taking Notes'])
        s = self.drain(self.play(s))
        self.assertEqual(self.labels(s.players[0].hand), ['Donald Duck - Nephew Fred'])

    # ---- Dolores Madrigal - Easy Listener --------------------------------------------------------
    def test_dolores_easy_listener_may_draw_if_opponent_has_exerted_character(self):
        dol = self.C('Dolores Madrigal - Easy Listener')
        s = self.e.scenario(hands=[[dol], []], boards=[[], [{'card': self.FRED, 'ready': False}]], decks=[[self.DISTRACT] * 2, []], ink=(4, 0))
        s = self.play(s)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', skip=None)
        while s.selection:
            s = self.e.step(s, [a for a in self.legal(s) if a.get('accept', True)][0])
        self.assertEqual(len(s.players[0].hand), 1)
        s = self.e.scenario(hands=[[dol], []], boards=[[], [self.FRED]], decks=[[self.DISTRACT] * 2, []], ink=(4, 0))
        s = self.play(s)
        while s.bag or s.selection:
            s = self.e.step(s, [a for a in self.legal(s) if not a.get('skip')][0])
        self.assertEqual(len(s.players[0].hand), 0)              # no exerted opposing character: no draw

    # ---- Dolores Madrigal - Hears Everything -----------------------------------------------------
    def test_dolores_hears_everything_looks_at_opponents_hand_without_changing_it(self):
        s = self.e.scenario(hands=[[self.C('Dolores Madrigal - Hears Everything')], [self.FRED, self.RAVEN]], ink=(5, 0))
        s = self.pick(self.play(s), kind='resolve')
        self.assertEqual((s.selection['kind'], s.selection['player'], s.selection['zone_owner'], s.selection['public']),
                         ('reveal_hand_choice', 0, 1, False))
        seen = self.e.observation(s, 0)['selection']['visible_cards']
        self.assertEqual(self.labels(seen), ['Donald Duck - Nephew Fred', 'Diablo - Watchful Raven'])
        s = self.pick(s, kind='vm_reveal_done')
        self.assertEqual(self.labels(s.players[1].hand), ['Donald Duck - Nephew Fred', 'Diablo - Watchful Raven'])

    # ---- Don Karnage - Debonair Pirate ----------------------------------------------------------
    def test_don_karnage_lasting_impression_ignores_resist_and_ward(self):
        # "deal 1 damage to each opposing character. This damage can't be reduced by Resist." No choice, so Ward is irrelevant.
        s = self.e.scenario(hands=[[self.C('Don Karnage - Debonair Pirate')], []],
                            boards=[[self.FRED], [self.WARD, {'card': self.RAVEN}]], ink=(6, 0))
        s.players[1].board[1].granted = {'Resist': 2}
        s = self.play(s)
        s = self.pick(s, kind='resolve')
        self.assertEqual([b.damage for b in s.players[1].board], [1, 1])
        self.assertEqual(self.card(s, 1).damage, 0)

    def test_don_karnage_so_suave_minus_1_lore_to_damaged_opposing_characters_while_exerted(self):
        karnage = self.C('Don Karnage - Debonair Pirate')
        for exerted in (True, False):
            s = self.e.scenario(boards=[[{'card': karnage, 'ready': not exerted}, {'card': self.RAVEN, 'damage': 1}],
                                        [{'card': self.RAVEN, 'damage': 1}, self.FRED]])
            self.assertEqual(self.lore(s, 3), 1 if exerted else 2)
            self.assertEqual(self.lore(s, 4), 1)                   # undamaged: unchanged
            self.assertEqual(self.lore(s, 2), 2)                   # your own damaged character: unchanged

    def test_don_karnage_shift_4_onto_don_karnage(self):
        s = self.e.scenario(hands=[[self.C('Don Karnage - Debonair Pirate')], []],
                            boards=[[self.C("Don Karnage - Khan's Courier")], []], ink=(4, 0))
        self.assertTrue(self.has(s, kind='shift', source=1))
        s = self.e.scenario(hands=[[self.C('Don Karnage - Debonair Pirate')], []], boards=[[self.FRED], []], ink=(4, 0))
        self.assertFalse(self.has(s, kind='shift'))

    # ---- Don't Be Nervous ------------------------------------------------------------------------
    def dwarfs(self):
        return [c for c, d in self.e.cards.items() if 'Seven Dwarfs' in d['classifications'] and not d['effects'] and not d['statics']
                and d['type'] == 'Character' and not d['keywords']]

    def test_dont_be_nervous_finds_princess_and_with_2_dwarfs_draws_2_and_gains_2_lore(self):
        princess = next(c for c, d in self.e.cards.items() if 'Princess' in d['classifications'] and d['type'] == 'Character'
                        and not d['effects'] and not d['statics'])
        d1 = self.dwarfs()[0]
        for dwarfs, bonus in [([d1, d1], True), ([d1], False)]:
            s = self.e.scenario(hands=[[self.C("Don't Be Nervous")], []], boards=[dwarfs, []],
                                decks=[[self.FRED, princess, self.DISTRACT, self.DISTRACT], []], ink=(5, 0))
            s = self.pick(self.play(s), kind='resolve_action')
            self.assertEqual(sorted(a['index'] for a in self.legal(s) if a['kind'] == 'vm_reveal_search_take'), [1])   # Princess characters only
            s = self.pick(s, kind='vm_reveal_search_take', index=1)
            while s.selection:
                s = self.e.step(s, self.legal(s)[0])
            hand = self.labels(s.players[0].hand)
            self.assertIn(self.e.cards[princess]['label'], hand)
            self.assertEqual((len(hand), s.players[0].lore), (3, 2) if bonus else (1, 0))

    # ---- Donald Duck - Along for the Ride -------------------------------------------------------
    def test_along_for_the_ride_may_banish_any_chosen_item(self):
        s = self.e.scenario(hands=[[self.C('Donald Duck - Along for the Ride')], []],
                            boards=[[self.C('Dinner Bell')], [self.C("Detective's Badge")]], ink=(5, 0))
        s = self.play(s)
        self.assertEqual(sorted(a.get('target') for a in self.legal(s) if not a.get('skip')), [1, 2])
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.labels(s.players[1].discard), ["Detective's Badge"])

    # ---- Donald Duck - Distracted Traveler -------------------------------------------------------
    def test_distracted_traveler_opponent_discards_if_you_played_another_character(self):
        trav = self.C('Donald Duck - Distracted Traveler')
        s = self.e.scenario(hands=[[self.FRED], [self.DISTRACT, self.RAVEN]], boards=[[trav], []], ink=(1, 0))
        s = self.play(s)
        s = self.pick(s, kind='quest', source=1)
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.selection['player'], 1)               # "each opponent chooses"
        s = self.pick(s, kind='discard_choice', indices=[1])
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'])

    def test_distracted_traveler_no_discard_without_another_character_played(self):
        s = self.e.scenario(hands=[[], [self.DISTRACT]], boards=[[self.C('Donald Duck - Distracted Traveler')], []])
        s = self.pick(s, kind='quest', source=1)
        while s.bag or s.selection:
            s = self.e.step(s, self.legal(s)[0])
        self.assertEqual(self.labels(s.players[1].hand), ['Distract'])

    # ---- Donald Duck - Fred Honeywell -------------------------------------------------------------
    def test_fred_honeywell_spirit_of_giving_puts_top_card_under_boosted_character(self):
        alice = self.C('Alice - Well-Read Whisper')   # Boost 2
        s = self.e.scenario(boards=[[self.C('Donald Duck - Fred Honeywell'), alice], []],
                            decks=[[self.FRED, self.RAVEN, self.DISTRACT], []], ink=(2, 0))
        s = self.pick(s, kind='boost', source=2)
        self.assertEqual(len(self.card(s, 2).under), 1)
        self.assertTrue(self.has(s, kind='resolve', skip=True))   # "you may"
        s = self.pick(s, kind='resolve', skip=None)
        self.assertEqual(len(self.card(s, 2).under), 2)
        self.assertEqual(len(s.players[0].deck), 1)

    def test_fred_honeywell_well_wishes_draws_per_card_under_on_opponents_turn_only(self):
        honey = self.C('Donald Duck - Fred Honeywell')
        under = [{'card': self.FRED, 'faceup': False}, {'card': self.FRED, 'faceup': False}]
        s = self.e.scenario(boards=[[honey, {'card': self.RAVEN, 'ready': False, 'under': under}], [self.C('David Xanatos - Arcane Industrialist')]],
                            decks=[[self.DISTRACT] * 4, [self.DISTRACT] * 4])
        s = self.end_turn(s)
        s = self.pick(s, kind='challenge', source=3, target=2)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', skip=None)
        self.assertEqual(len(s.players[0].hand), 2)
        # on your own turn it doesn't trigger
        s = self.e.scenario(boards=[[honey, {'card': self.FRED, 'under': under, 'dry': True}], [{'card': self.C('David Xanatos - Arcane Industrialist'), 'ready': False}]],
                            decks=[[self.DISTRACT] * 4, [self.DISTRACT] * 4])
        s = self.pick(s, kind='challenge', source=2, target=3)
        self.assertEqual(s.bag, [])

    # ---- Donald Duck - Ghost Hunter --------------------------------------------------------------
    def test_ghost_hunter_gives_chosen_detective_challenger_2_this_turn(self):
        s = self.e.scenario(hands=[[self.C('Donald Duck - Ghost Hunter')], []], boards=[[self.FRED], [{'card': self.RAVEN, 'ready': False}]],
                            ink=(4, 0), decks=[[self.DISTRACT] * 2, [self.DISTRACT] * 2])
        s = self.play(s)
        self.assertEqual([a.get('target') for a in self.legal(s)], [3])      # only Detectives (himself here); no skip
        s = self.pick(s, kind='resolve', target=3)
        self.assertEqual(self.kw(s, 3).get('Challenger'), 2)
        s = self.end_turn(s)
        self.assertNotIn('Challenger', self.kw(s, 3))

    # ---- Donald Duck - Perfect Gentleman ---------------------------------------------------------
    def test_perfect_gentleman_each_player_may_draw_at_start_of_your_turn(self):
        # 3.2.1.4 / 3.2.2.3: added in the Ready step, resolved in the Set step before the Draw step;
        # 6.7.6: active player decides first, then the other player.
        s = self.e.scenario(boards=[[self.C('Donald Duck - Perfect Gentleman')], []], decks=[[self.DISTRACT] * 4, [self.FRED] * 4])
        s = self.end_turn(self.end_turn(s))
        hand_before = (len(s.players[0].hand), len(s.players[1].hand))
        s = self.pick(s, kind='resolve')
        s = self.pick(s, kind='vm_player_draw', player=0, accept=True)
        self.assertTrue(self.has(s, kind='vm_player_draw', player=1))
        s = self.pick(s, kind='vm_player_draw', player=1, accept=False)
        while s.phase != 'main':
            s = self.e.step(s, self.legal(s)[0])
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (hand_before[0] + 2, hand_before[1]))

    def test_perfect_gentleman_has_shift_3_onto_donald_duck(self):
        s = self.e.scenario(hands=[[self.C('Donald Duck - Perfect Gentleman')], []], boards=[[self.FRED], []], ink=(3, 0))
        self.assertTrue(self.has(s, kind='shift', source=1))

    # ---- Donald Duck - Ruby Champion -------------------------------------------------------------
    def test_ruby_champion_high_energy_and_powerful_reward(self):
        ruby6 = next(c for c, d in self.e.cards.items() if d['type'] == 'Character' and d['colors'] == ['Ruby'] and d['strength'] == 6
                     and not d['effects'] and not d['statics'] and not d['keywords'])
        s = self.e.scenario(boards=[[self.C('Donald Duck - Ruby Champion'), self.FRED, ruby6, self.C('David Xanatos - Arcane Industrialist')],
                                    [self.RAVEN]])
        self.assertEqual(self.strength(s, 1), 4)                    # not himself ("other")
        self.assertEqual(self.strength(s, 2), 3)                    # other Ruby +1
        self.assertEqual((self.strength(s, 3), self.lore(s, 3)), (7, self.e.cards[ruby6]['lore'] + 1))   # 6+1 = 7 -> +1 lore
        self.assertEqual(self.strength(s, 4), 6)                    # Amethyst: unchanged
        self.assertEqual(self.strength(s, 5), 3)                    # opposing Ruby: unchanged
        self.assertEqual(self.lore(s, 2), 1)                        # under 7 strength: no lore


if __name__ == '__main__':
    unittest.main()
