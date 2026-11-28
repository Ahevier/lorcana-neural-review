"""Keyword audit 0: Shift (rules 8.10, 1.5.5.2, 4.3.2-4.3.6, 6.1.7) and every Shift variant Core uses.

Each test runs real Core cards in the lab's Python engine and checks one rule case against the
official rules (references/rules-2026-10.txt). Only behaviour that follows the rules is pinned.
Known deviations are described in data/keyword-notes/0.json, not pinned.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_keywords_0

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest
from copy import deepcopy

from audit_tests import LAB
from engine import Engine
from rules_catalog import load_catalog
from shift_rules import compile_shift_variant

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class ShiftKeyword(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        ids = {d['label']: k for k, d in self.e.cards.items()}
        self.c = ids.__getitem__
        # Plain cards.
        self.VL = self.c('Li Shang - Valiant Leader')            # cost 7, Shift 4, 9/5/2, no other text
        self.SS = self.c('Li Shang - Seasoned Strategist')       # cost 3, 2/4/2, no text
        self.SON = self.c('Li Shang - Solemn Son')               # Challenger +2
        self.TOD = self.c('Tod - All Alone')                     # cost 1, no text
        self.filler = self.SS

    # ---------- helpers ----------
    def scen(self, hands=([], []), boards=([], []), ink=(0, 0), discards=([], [])):
        decks = [list(discards[i]) + [self.filler] * 6 for i in range(2)]
        s = self.e.scenario(hands=[list(h) for h in hands], boards=[list(b) for b in boards], decks=decks, ink=ink)
        for i in range(2):
            n = len(discards[i])
            s.players[i].discard = s.players[i].deck[:n]
            s.players[i].deck = s.players[i].deck[n:]
        return s

    def acts(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def settle(self, s):
        for _ in range(40):
            if not (s.pending or s.bag or s.selection):
                return s
            s = self.e.step(s, self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def shift(self, s, **match):
        for a in self.acts(s, 'shift') + self.acts(s, 'shift_variant'):
            if all(a.get(k) == v for k, v in match.items()):
                return self.settle(self.e.step(s, a))
        self.fail(f'no shift {match} in {self.acts(s)}')

    def top(self, s, seat=0):
        return s.players[seat].board[0]

    def under(self, b):
        return [u['card'] for u in b.under]

    def end_turn(self, s):
        return self.settle(self.e.step(s, {'kind': 'end'}))

    # ---------- 8.10.1 / 1.5.5.2 / 4.3.2: what Shift lets you do ----------
    def test_8_10_1_shift_onto_own_same_named_character_for_the_shift_cost(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True}], []), ink=(4, 0))
        self.assertEqual(self.acts(s, 'play'), [], 'ink cost 7 is not payable with 4')
        s = self.shift(s, source=1)
        b = self.top(s)
        self.assertEqual(b.card, self.VL)
        self.assertEqual(self.under(b), [self.SS])
        self.assertEqual(s.players[0].ready_ink, 0, 'paid Shift 4, not ink cost 7')
        self.assertTrue(b.played_shift)

    def test_8_10_1_no_shift_onto_an_opposing_or_differently_named_character(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.TOD, 'dry': True}], [{'card': self.SS, 'dry': True}]), ink=(7, 0))
        self.assertEqual(self.acts(s, 'shift'), [])
        self.assertEqual(len(self.acts(s, 'play')), 1)

    def test_1_5_3_shift_cost_must_be_paid_in_full(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True}], []), ink=(3, 0))
        self.assertEqual(self.acts(s, 'shift'), [])

    def test_4_3_2_2_player_chooses_ink_cost_or_shift_cost(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True}], []), ink=(7, 0))
        self.assertEqual(len(self.acts(s, 'shift')), 1)
        self.assertEqual(len(self.acts(s, 'play')), 1)
        played = self.settle(self.e.step(s, self.acts(s, 'play')[0]))
        self.assertEqual(sorted(b.card for b in played.players[0].board), sorted([self.SS, self.VL]))
        self.assertEqual(played.players[0].ready_ink, 0)

    def test_1_5_5_2_shift_cost_above_ink_cost_is_still_an_option(self):
        brave = self.c('Mickey Mouse - Brave Little Prince')      # cost 3, Shift 5
        base = self.c('Mickey Mouse - Inquisitive Explorer')
        s = self.scen(hands=([brave], []), boards=([{'card': base, 'dry': True}], []), ink=(5, 0))
        self.assertEqual(len(self.acts(s, 'play')), 1)
        self.assertEqual(len(self.acts(s, 'shift')), 1)
        s = self.shift(s, source=1)
        self.assertEqual(s.players[0].ready_ink, 0, 'Shift 5 paid in full')

    # ---------- 8.10.2-8.10.4: entering states ----------
    def test_8_10_2_shift_onto_exerted_card_enters_exerted_and_keeps_dry(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True, 'ready': False}], []), ink=(4, 0))
        self.assertEqual(len(self.acts(s, 'shift')), 1, 'one entry option: exerted either way')
        s = self.shift(s, source=1)
        b = self.top(s)
        self.assertFalse(b.ready)
        self.assertTrue(b.dry)
        self.assertEqual(self.acts(s, 'quest'), [])

    def test_8_10_3_may_enter_exerted_effect_applies_on_a_ready_base(self):
        pluto = self.c('Pluto - Determined Defender')           # Shift 5, Bodyguard
        base = self.c('Pluto - Friendly Pooch')
        s = self.scen(hands=([pluto], []), boards=([{'card': base, 'dry': True}], []), ink=(5, 0))
        self.assertEqual(sorted(a['exerted'] for a in self.acts(s, 'shift')), [False, True])
        s = self.shift(s, source=1, exerted=True)
        self.assertFalse(self.top(s).ready)

    def test_8_10_4_dry_base_shifted_character_can_quest_and_challenge(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True}], [{'card': self.TOD, 'ready': False}]), ink=(4, 0))
        s = self.shift(s, source=1)
        self.assertTrue(self.top(s).dry)
        self.assertEqual(self.acts(s, 'quest'), [{'kind': 'quest', 'source': 1}])
        self.assertEqual(len(self.acts(s, 'challenge')), 1)

    def test_8_10_4_drying_base_shifted_character_is_drying(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': False}], [{'card': self.TOD, 'ready': False}]), ink=(4, 0))
        s = self.shift(s, source=1)
        self.assertFalse(self.top(s).dry)
        self.assertEqual(self.acts(s, 'quest'), [])
        self.assertEqual(self.acts(s, 'challenge'), [])

    # ---------- 8.10.5 ----------
    def test_8_10_5_can_sing_only_if_base_was_dry(self):
        song = self.c('Strike a Good Match')                     # cost 2 song
        for dry in (True, False):
            s = self.scen(hands=([self.VL, song], []), boards=([{'card': self.SS, 'dry': dry}], []), ink=(4, 0))
            s = self.shift(s, source=1)
            self.assertEqual(bool(self.acts(s, 'sing')), dry)

    def test_8_10_5_shifted_character_does_not_gain_base_text(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SON, 'dry': True}], []), ink=(4, 0))
        s = self.shift(s, source=1)
        self.assertNotIn('Challenger', self.e.keywords(s, self.top(s)))

    def test_8_10_5_shifted_character_keeps_effects_applied_to_base(self):
        rahr = self.c('Rahr!')                                   # chosen character gets +3 strength this turn
        s = self.scen(hands=([rahr, self.VL], []), boards=([{'card': self.SS, 'dry': True}], []), ink=(5, 0))
        s = self.settle(self.e.step(s, [a for a in self.acts(s, 'play') if a['index'] == 0][0]))
        self.assertEqual(self.e.stat(self.top(s), 'strength', s), 5)
        s = self.shift(s, source=1)
        self.assertEqual(self.e.stat(self.top(s), 'strength', s), 12, 'printed 9 + 3 kept from the base')

    # ---------- 8.10.6 ----------
    def test_8_10_6_shifted_character_retains_damage(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True, 'damage': 3}], []), ink=(4, 0))
        s = self.shift(s, source=1)
        self.assertEqual(self.top(s).damage, 3)

    def test_8_10_6_retained_damage_at_willpower_banishes_the_whole_stack(self):
        tc = self.c('Tod & Copper - Best of Friends')            # Shift 2 onto Tod or Copper, willpower 3
        big = self.c('Copper - Big Dog')                         # willpower 6
        s = self.scen(hands=([tc], []), boards=([{'card': big, 'dry': True, 'damage': 5}], []), ink=(2, 0))
        s = self.shift(s, source=1)
        self.assertEqual(s.players[0].board, [])
        self.assertEqual(sorted(s.players[0].discard), sorted([tc, big]))

    # ---------- 8.10.7 ----------
    def test_8_10_7_banished_stack_of_three_goes_to_discard_together(self):
        fire = self.c('Dragon Fire')
        s = self.scen(hands=([self.VL, self.VL, fire], []), boards=([{'card': self.SS, 'dry': True}], []), ink=(13, 0))
        s = self.shift(s, source=1)
        s = self.shift(s, source=1)
        self.assertEqual(self.under(self.top(s)), [self.VL, self.SS])
        s = self.settle(self.e.step(s, self.acts(s, 'play')[0]))
        self.assertEqual(s.players[0].board, [])
        self.assertEqual(sorted(s.players[0].discard), sorted([self.VL, self.VL, self.SS, fire]))

    def test_8_10_7_returned_stack_goes_to_hand_together(self):
        srp = self.c('Super Relocation Program')                 # return chosen character of yours to your hand
        s = self.scen(hands=([self.VL, srp], []), boards=([{'card': self.SS, 'dry': True}], []), ink=(8, 0))
        s = self.shift(s, source=1)
        s = self.settle(self.e.step(s, self.acts(s, 'play')[0]))
        self.assertEqual(s.players[0].board, [])
        self.assertIn(self.VL, s.players[0].hand)
        self.assertIn(self.SS, s.players[0].hand)

    # ---------- 4.3.2.3 / 4.3.6: payment modifiers ----------
    def test_4_3_6_next_character_discount_applies_to_a_shift_and_is_used_up(self):
        lantern = self.c('Lantern')
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True}, {'card': lantern}], []), ink=(3, 0))
        self.assertEqual(self.acts(s, 'shift'), [])
        s = self.settle(self.e.step(s, self.acts(s, 'activate')[0]))
        s = self.shift(s, source=1)
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertFalse([r for r in s.timed if r.get('payment_modifier')])

    def test_shift_only_discount_waits_for_a_shift(self):
        mrs = self.c('Mrs. Incredible - Created by the Vine')    # Floodborn quests: 1 less for the next character you shift
        s = self.scen(hands=([self.VL, self.TOD], []), boards=([{'card': mrs, 'dry': True}, {'card': self.SS, 'dry': True}], []), ink=(4, 0))
        s = self.settle(self.e.step(s, {'kind': 'quest', 'source': 1}))
        s = self.settle(self.e.step(s, [a for a in self.acts(s, 'play') if a['index'] == 1][0]))
        self.assertEqual(s.players[0].ready_ink, 3, 'normal play paid in full')
        s = self.shift(s, source=2)
        self.assertEqual(s.players[0].ready_ink, 0, 'Shift 4 less 1')

    def test_base_shift_discount_applies_only_onto_that_base(self):
        mystic = self.c('Belle - Accomplished Mystic')           # Shift 3
        reading = self.c('Belle - Always Reading')               # pay 1 less to shift onto this character
        other = self.c('Belle - Inventive Engineer')
        s = self.scen(hands=([mystic], []), boards=([{'card': reading, 'dry': True}, {'card': other, 'dry': True}], []), ink=(2, 0))
        self.assertEqual([a['source'] for a in self.acts(s, 'shift')], [1])
        s.players[0].ready_ink = 3
        self.assertEqual(sorted(a['source'] for a in self.acts(s, 'shift')), [1, 2])

    # ---------- 8.10.8.1 [Classification] Shift ----------
    def test_8_10_8_1_madrigal_shift_onto_a_madrigal_character_only(self):
        family = self.c('The Madrigal Family - Every Generation')
        mirabel = self.c('Mirabel Madrigal - Resourceful Daughter')
        s = self.scen(hands=([family], []), boards=([{'card': mirabel, 'dry': True}, {'card': self.TOD, 'dry': True}], []), ink=(3, 0))
        self.assertEqual([a['source'] for a in self.acts(s, 'shift')], [1])
        s = self.shift(s, source=1)
        self.assertEqual(self.under(self.top(s)), [mirabel])

    def test_8_10_8_1_floodborn_shift_onto_a_floodborn_character_only(self):
        vine = self.c('The Vine - Towering Stalk')               # Floodborn Shift 7
        s = self.scen(hands=([vine], []), boards=([{'card': self.VL, 'dry': True}, {'card': self.TOD, 'dry': True}], []), ink=(7, 0))
        self.assertEqual([a['source'] for a in self.acts(s, 'shift')], [1])

    # ---------- 8.10.8.2 Universal Shift (no Core card prints it) ----------
    def test_8_10_8_2_universal_shift_onto_any_own_character(self):
        e = Engine(deepcopy(self.e.catalog))
        card = e.cards[self.VL]
        card['keywords'] = {}
        card['statics'] = [compile_shift_variant({'type': 'keyword', 'keyword': 'Universal Shift', 'keywordValueNumber': 4})]
        item = self.c('Lantern')
        s = e.scenario(hands=[[self.VL], []], boards=[[{'card': self.TOD, 'dry': True}, {'card': item}], [{'card': self.SS, 'dry': True}]],
                       decks=[[self.filler] * 3, [self.filler] * 3], ink=(4, 0))
        self.assertEqual([a['source'] for a in e.legal_actions(s) if a['kind'] == 'shift_variant'], [1])

    # ---------- 8.10.8.3 Duo Shift ----------
    def test_8_10_8_3_duo_shift_needs_one_character_of_each_name(self):
        duo = self.c('Mickey Mouse & Minnie Mouse - Adventuring Duo')   # Duo Shift 0
        mickey = self.c('Mickey Mouse - Inquisitive Explorer')
        minnie = self.c('Minnie Mouse - Spinning Skater')
        s = self.scen(hands=([duo], []), boards=([{'card': mickey, 'dry': True}], []))
        self.assertEqual(self.acts(s, 'shift_variant'), [])
        s = self.scen(hands=([duo], []), boards=([{'card': mickey, 'dry': True}, {'card': minnie, 'dry': True}], []))
        self.assertEqual({tuple(sorted(a['sources'])) for a in self.acts(s, 'shift_variant')}, {(1, 2)})

    def test_8_10_4_2_and_8_10_6_duo_shift_adds_damage_and_takes_drying_and_exerted(self):
        duo = self.c('Mickey Mouse & Minnie Mouse - Adventuring Duo')
        mickey = self.c('Mickey Mouse - Inquisitive Explorer')
        minnie = self.c('Minnie Mouse - Spinning Skater')
        s = self.scen(hands=([duo], []), boards=([{'card': mickey, 'dry': True, 'damage': 1},
                                                 {'card': minnie, 'dry': False, 'ready': False, 'damage': 2}], []))
        s = self.shift(s, sources=[1, 2])
        self.assertEqual(len(s.players[0].board), 1)
        b = self.top(s)
        self.assertEqual(b.card, duo)
        self.assertEqual(b.damage, 3)
        self.assertFalse(b.ready)
        self.assertFalse(b.dry)
        self.assertEqual(sorted(self.under(b)), sorted([mickey, minnie]))

    # ---------- 8.10.8.4 Combo Shift ----------
    def test_8_10_8_4_combo_shift_onto_one_name_or_one_of_each(self):
        combo = self.c('Sulley & Boo - Scare Buddies')            # Combo Shift 4
        sulley = self.c('Sulley - Strategic Scarer')
        boo = self.c('Boo - Human Child')
        s = self.scen(hands=([combo], []), boards=([{'card': sulley, 'dry': True}, {'card': boo, 'dry': True}], []), ink=(4, 0))
        options = {(a['source'], tuple(sorted(a.get('sources', [a['source']])))) for a in self.acts(s, 'shift_variant')}
        self.assertEqual({o[1] for o in options}, {(1,), (2,), (1, 2)})
        s.players[0].ready_ink = 3
        self.assertEqual(self.acts(s, 'shift_variant'), [])

    # ---------- 8.10.8.5 Temporary Shift and 4.3.4.2 ----------
    def test_8_10_8_5_temporary_shift_returns_only_that_card_and_removes_damage(self):
        fierce = self.c('Grandma Wu - Fierce Red Panda')         # Temporary Shift 4
        wise = self.c('Grandma Wu - Wise Grandmother')           # when you shift onto this character, gain 1 lore
        s = self.scen(hands=([fierce], []), boards=([{'card': wise, 'dry': True, 'damage': 2}], []), ink=(4, 0))
        s = self.shift(s, source=1)
        self.assertEqual(s.players[0].lore, 1, '4.3.4.2: the covered base sees the shift')
        self.assertEqual(self.top(s).damage, 2)
        s = self.end_turn(s)
        b = self.top(s)
        self.assertEqual(b.card, wise)
        self.assertEqual(b.damage, 0)
        self.assertEqual(s.players[0].hand, [fierce])

    def test_1_9_2_3_temporary_shift_damage_removal_is_removing_damage(self):
        fierce = self.c('Grandma Wu - Fierce Red Panda')
        wise = self.c('Grandma Wu - Wise Grandmother')
        pabbie = self.c('Grand Pabbie - Oldest and Wisest')      # whenever you remove damage from your characters, gain 2 lore
        for damage, gained in ((0, 0), (2, 2)):
            s = self.scen(hands=([fierce], []), boards=([{'card': wise, 'dry': True, 'damage': damage}, {'card': pabbie, 'dry': True}], []), ink=(4, 0))
            s = self.shift(s, source=1)
            before = s.players[0].lore
            s = self.end_turn(s)
            self.assertEqual(s.players[0].lore - before, gained)

    def test_8_10_8_5_banished_temporary_card_stays_in_discard(self):
        fierce = self.c('Grandma Wu - Fierce Red Panda')
        wise = self.c('Grandma Wu - Wise Grandmother')
        fire = self.c('Dragon Fire')
        s = self.scen(hands=([fierce, fire], []), boards=([{'card': wise, 'dry': True}], []), ink=(9, 0))
        s = self.shift(s, source=1)
        s = self.settle(self.e.step(s, self.acts(s, 'play')[0]))
        s = self.end_turn(s)
        self.assertEqual(s.players[0].hand, [])
        self.assertIn(fierce, s.players[0].discard)

    def test_8_10_8_5_temporary_card_played_for_its_ink_cost_stays(self):
        fierce = self.c('Grandma Wu - Fierce Red Panda')
        wise = self.c('Grandma Wu - Wise Grandmother')
        s = self.scen(hands=([fierce], []), boards=([{'card': wise, 'dry': True}], []), ink=(7, 0))
        s = self.settle(self.e.step(s, self.acts(s, 'play')[0]))
        s = self.end_turn(s)
        self.assertEqual(sorted(b.card for b in s.players[0].board), sorted([wise, fierce]))

    def test_8_10_9_temporary_red_panda_shift_needs_a_red_panda_and_returns(self):
        sun = self.c('Sun Yee - Red Panda Spirit')               # Temporary Red Panda Shift 2
        meilin = self.c('Meilin Lee - Superficially Obedient')   # Red Panda
        s = self.scen(hands=([sun], []), boards=([{'card': meilin, 'dry': True}, {'card': self.TOD, 'dry': True}], []), ink=(2, 0))
        self.assertEqual([a['source'] for a in self.acts(s, 'shift_variant')], [1])
        s = self.shift(s, source=1)
        s = self.end_turn(s)
        self.assertEqual(s.players[0].hand, [sun])
        self.assertEqual(sorted(b.card for b in s.players[0].board), sorted([meilin, self.TOD]))

    def test_8_10_8_5_two_temporary_cards_in_one_stack_both_return_top_first(self):
        popular = self.c('Meilin Lee - Popular Red Panda')       # Temporary Shift 3
        sun = self.c('Sun Yee - Red Panda Spirit')
        meilin = self.c('Meilin Lee - Superficially Obedient')
        s = self.scen(hands=([popular, sun], []), boards=([{'card': meilin, 'dry': True}], []), ink=(5, 0))
        s = self.shift(s, index=0, source=1)
        s = self.shift(s, source=1)
        self.assertEqual(self.top(s).card, sun)
        s = self.e.step(s, {'kind': 'end'})
        top_first = next(a for a in self.e.legal_actions(s) if a['kind'] == 'resolve'
                         and s.bag[a['index']]['effect']['operations'][0].get('source_instance') == self.top(s).card.instance)
        s = self.settle(self.e.step(s, top_first))
        self.assertEqual(sorted(s.players[0].hand), sorted([popular, sun]))
        self.assertEqual([b.card for b in s.players[0].board], [meilin])

    # ---------- 8.10.8.6 Potato Shift ----------
    def test_8_10_8_6_potato_shift_dry_only_if_potato_was_in_play_at_turn_start(self):
        posey = self.c('Posey - Vampire Potato')                  # Potato Shift 5
        potato = self.c('Potato')
        for dry in (True, False):
            s = self.scen(hands=([posey], []), boards=([{'card': potato, 'dry': dry}], []), ink=(5, 0))
            s = self.shift(s, source=1)
            self.assertEqual(self.top(s).dry, dry)
            self.assertEqual(bool(self.acts(s, 'quest')), dry)

    def test_8_10_2_potato_shift_onto_exerted_potato_enters_exerted(self):
        posey = self.c('Posey - Vampire Potato')
        potato = self.c('Potato')
        s = self.scen(hands=([posey], []), boards=([{'card': potato, 'dry': True, 'ready': False}], []), ink=(5, 0))
        s = self.shift(s, source=1)
        self.assertFalse(self.top(s).ready)

    # ---------- alternate Shift costs and granted Shift ----------
    def test_1_5_3_shift_by_removing_ink_drops_needs_both_drops(self):
        amped = self.c('Baymax - Amped Up')                       # Shift: remove 2 ink drops
        base = self.c('Baymax - Lab Assistant')
        for drops, offered in ((1, False), (2, True)):
            s = self.scen(hands=([amped], []), boards=([{'card': base, 'dry': True}], []))
            s.players[0].ink_drops = drops
            self.assertEqual(bool(self.acts(s, 'shift_variant')), offered)
        s = self.shift(s, source=1)
        self.assertEqual(s.players[0].ink_drops, 0)
        self.assertEqual(self.under(self.top(s)), [base])

    def test_gained_shift_exists_only_while_its_condition_holds(self):
        soothing = self.c('Anna - Soothing Sister')               # gains Shift 0 if a card left a discard this turn
        anna = self.c('Anna - Making Snow Plans')
        s = self.scen(hands=([soothing], []), boards=([{'card': anna, 'dry': True}], []))
        self.assertEqual(self.acts(s, 'shift'), [])
        s.history.append({'event': 'discard_left', 'player': 1, 'turn': s.turn})
        self.assertEqual(len(self.acts(s, 'shift')), 1)
        s = self.end_turn(s)
        s = self.end_turn(s)
        self.assertEqual(s.active, 0)
        self.assertEqual(self.acts(s, 'shift'), [], 'the condition is "this turn"')

    def test_counts_as_named_for_shift(self):
        inc = self.c('Incrediboy - Buddy Pine')                   # counts as named Syndrome for Shift
        syndrome = self.c('Syndrome - Out for Revenge')
        s = self.scen(hands=([syndrome, self.VL], []), boards=([{'card': inc, 'dry': True}], []), ink=(7, 0))
        self.assertEqual([a['index'] for a in self.acts(s, 'shift')], [0])

    def test_morph_takes_every_shift_variant(self):
        morph = self.c('Morph - Little Imitator')
        family = self.c('The Madrigal Family - Every Generation')
        posey = self.c('Posey - Vampire Potato')
        sun = self.c('Sun Yee - Red Panda Spirit')
        combo = self.c('Sulley & Boo - Scare Buddies')
        hand = [self.VL, family, posey, sun, combo]
        s = self.scen(hands=(hand, []), boards=([{'card': morph, 'dry': True}], []), ink=(9, 0))
        shifted = {s.players[0].hand[a['index']] for a in self.acts(s, 'shift') + self.acts(s, 'shift_variant')}
        self.assertEqual(shifted, set(hand))
        s = self.scen(hands=([self.VL], []), boards=([], [{'card': morph, 'dry': True}]), ink=(9, 0))
        self.assertEqual(self.acts(s, 'shift'), [], 'only your own Morph')

    # ---------- what playing with Shift means for other text ----------
    def test_used_shift_condition_is_true_only_for_a_shift(self):
        archer = self.c('Mulan - Elite Archer')                   # if you used Shift to play her, +3 strength this turn
        base = self.c('Mulan - Free Spirit')
        for kind, strength in (('shift', 5), ('play', 2)):
            s = self.scen(hands=([archer], []), boards=([{'card': base, 'dry': True}], []), ink=(6, 0))
            s = self.settle(self.e.step(s, self.acts(s, kind)[0]))
            b = next(x for x in s.players[0].board if x.card == archer)
            self.assertEqual(self.e.stat(b, 'strength', s), strength)

    def test_shift_onto_base_keeps_cards_under_it(self):
        s = self.scen(hands=([self.VL], []), boards=([{'card': self.SS, 'dry': True, 'under': [{'card': self.TOD, 'faceup': False}]}], []), ink=(4, 0))
        s = self.shift(s, source=1)
        self.assertEqual(sorted(self.under(self.top(s))), sorted([self.SS, self.TOD]))

    # ---------- shifting through instructions ----------
    def test_shift_from_discard_for_free_includes_two_base_variants(self):
        meta = self.c('Metamorphosis')
        combo = self.c('Sulley & Boo - Scare Buddies')
        sulley = self.c('Sulley - Strategic Scarer')
        boo = self.c('Boo - Human Child')
        s = self.scen(hands=([meta], []), boards=([{'card': sulley, 'dry': True}, {'card': boo, 'dry': True}], []), ink=(3, 0), discards=([combo], []))
        s = self.e.step(s, self.acts(s, 'play')[0])
        s = self.e.step(s, self.e.legal_actions(s)[0])
        options = self.e.legal_actions(s)
        self.assertTrue(any(a.get('sources') for a in options), options)
        s = self.settle(self.e.step(s, next(a for a in options if a.get('sources'))))
        self.assertEqual(len(s.players[0].board), 1)
        self.assertEqual(sorted(self.under(self.top(s))), sorted([sulley, boo]))
        self.assertEqual(s.players[0].ready_ink, 0, 'Metamorphosis 3, the shift free')

    def test_6_1_7_play_for_free_cannot_choose_shift(self):
        inkcaster = self.c('Mystical Inkcaster')                  # play a character with cost 5 or less for free
        tc = self.c('Tod & Copper - Best of Friends')
        s = self.scen(hands=([tc], []), boards=([{'card': inkcaster}, {'card': self.TOD, 'dry': True}], []), ink=(3, 0))
        s = self.e.step(s, self.acts(s, 'activate')[0])
        s = self.e.step(s, self.e.legal_actions(s)[0])
        methods = {a.get('method') for a in self.e.legal_actions(s)}
        self.assertEqual(methods, {'free'})


if __name__ == '__main__':
    unittest.main()
