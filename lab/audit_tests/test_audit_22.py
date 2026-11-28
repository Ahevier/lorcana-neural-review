"""Card-by-card rules audit, batch 22 (Mufasa - King of the Pride Lands .. Nick Wilde - Persistent Investigator).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
rules is pinned. Open questions and Rust divergences found by this audit are described in
data/audit-notes/22.json and deliberately not pinned here (for example, the amount TRIPLE SHOT deals when
the challenged character has Resist; decision 5, engine-rs/docs/RULES-DECISIONS.md section 9, has since decided
it: the amount after Resist, on main since 2204038).

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_22

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
import engine as engine_module
from planner.match import engine_and_cards

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
EXECUTABLE_JSON = LAB / 'engine-rs/data/executable.min.json'
BATCH = BATCHES / '22.txt'


def exerted(card, **extra):
    return {'card': card, 'ready': False, 'dry': True, **extra}


def damaged(card, damage, **extra):
    return {'card': card, 'damage': damage, 'dry': True, **extra}


class AuditBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, _ = engine_and_cards()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}

    # ---- fixtures -------------------------------------------------------------------------
    def c(self, label):
        return self.by[label]

    @property
    def geese(self):  # vanilla 2-cost 2/2, lore 2
        return self.c('Abigail & Amelia - Gossiping Geese')

    @property
    def abuelita(self):  # vanilla 3-cost 3/3, lore 2
        return self.c('Abuelita - Loving Grandmother')

    @property
    def callaghan(self):  # vanilla 5-cost 7/6, lore 1
        return self.c('Abigail Callaghan - Seasoned Test Pilot')

    @property
    def prince_ali(self):  # Ward, 2/2
        return self.c('Aladdin - Prince Ali')

    @property
    def tink(self):  # vanilla 1-cost 0/4
        return self.c('Tinker Bell - Curious Fairy')

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None):
        filler = [self.geese] * 6
        s = self.e.scenario(hands=hands, boards=boards, decks=decks or [filler, filler], ink=ink, lore=lore)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    # ---- driving --------------------------------------------------------------------------
    def actions(self, s):
        return self.e.legal_actions(s)

    def step(self, s, pred):
        matches = [a for a in self.actions(s) if pred(a)]
        self.assertTrue(matches, f'no legal action matches; legal: {self.actions(s)}')
        return self.e.step(s, matches[0])

    def play(self, s, label, **extra):
        hand = s.players[s.active].hand
        return self.step(s, lambda a: a['kind'] == 'play' and self.e.cards[hand[a['index']]]['label'] == label
                         and all(a.get(k) == v for k, v in extra.items()))

    def settle(self, s, pick=None):
        """Resolve everything pending, choosing with `pick` (default: the first option)."""
        for _ in range(80):
            if not (s.bag or s.pending or s.selection or s.singing):
                return s
            options = self.actions(s)
            s = self.e.step(s, pick(options) if pick else options[0])
        self.fail('did not settle')

    def labels(self, cards):
        return [self.e.cards[cid]['label'] for cid in cards]

    def uid_of(self, s, seat, label):
        return next(b.uid for b in s.players[seat].board if self.e.cards[b.card]['label'] == label)

    def board(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.e.cards[b.card]['label'] == label)

    def on_board(self, s, seat):
        return sorted(self.e.cards[b.card]['label'] for b in s.players[seat].board)

    def target_labels(self, s):
        """Labels of the permanents offered as targets by the current choice."""
        out = []
        for a in self.actions(s):
            if a.get('target') is not None:
                _, b = self.e.find(s, a['target'])
                out.append(self.e.cards[b.card]['label'])
        return sorted(out)

    def target(self, s, seat, label):
        uid = self.uid_of(s, seat, label)
        return self.step(s, lambda a: a.get('target') == uid and not a.get('skip'))

    def kinds(self, s, kind):
        return [a for a in self.actions(s) if a['kind'] == kind]

    def end_turn(self, s):
        s = self.step(s, lambda a: a['kind'] == 'end')
        return self.settle(s)

    def challenge(self, s, attacker, defender, attacker_seat=None, defender_seat=None):
        attacker_seat = s.active if attacker_seat is None else attacker_seat
        defender_seat = 1 - s.active if defender_seat is None else defender_seat
        a_uid, d_uid = self.uid_of(s, attacker_seat, attacker), self.uid_of(s, defender_seat, defender)
        return self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == a_uid and a['target'] == d_uid)


class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the engine catalog for every batch card."""

    def batch(self):
        return [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]

    def test_printed_cost_ink_type_stats_classifications_keywords_match_catalog(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        for label in self.batch():
            with self.subTest(card=label):
                p, c = printed[label], self.e.cards[self.by[label]]
                for key in ('cost', 'inkable', 'type', 'willpower', 'lore'):
                    if p[key] is not None:
                        self.assertEqual(c[key], p[key], key)
                if p['type'] == 'Character':
                    self.assertEqual(c['strength'], p['strength'])
                if p['type'] == 'Location':
                    self.assertEqual(c['move_cost'], p['move_cost'])
                self.assertEqual(sorted(c['classifications']), sorted(p['subtypes']))
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(c['keywords'], keywords)

    def test_python_catalog_and_rust_export_hold_the_same_programs(self):
        """Both engines read one compiled program per card; only the Python metadata keys differ."""
        exported = json.loads(EXECUTABLE_JSON.read_text())['cards']
        exported = {v['label']: v for v in (exported.values() if isinstance(exported, dict) else exported)}
        strip = lambda effects: [{k: v for k, v in e.items() if k not in ('ontology_effect', 'source_text')} for e in effects]
        for label in self.batch():
            with self.subTest(card=label):
                c, x = self.e.cards[self.by[label]], exported[label]
                self.assertEqual((x['type'], x['keywords']), (c['type'], c['keywords']))
                self.assertEqual(strip(c['effects']), x['effects'])
                self.assertEqual(c['statics'], x['statics'])

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        """Cards whose only text is keyword reminder text (or nothing) compile to no effects or statics."""
        expected = {'Mufasa - King of the Pride Lands': {}, "Mushu - Braggin' Dragon": {},
                    'Nakoma - Waiting Out the Storm': {}, 'Negaduck - Evil Doppelganger': {},
                    'Mulan - Free Spirit': {'Support': 1}, 'Nani - Protective Sister': {'Bodyguard': 1},
                    'Napoleon - Patient Watchdog': {'Alert': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual((c['keywords'], c['effects'], c['statics']), (keywords, [], []))

    def test_shift_costs_are_the_printed_numbers(self):
        """8.10.1: Shift N lets you pay N onto a same-named character (numbers only; Shift itself is audited elsewhere)."""
        cases = (('Mulan - Elite Archer', 'Mulan - Injured Soldier', 5), ('Negaduck - Public Enemy Number One', 'Negaduck - Evil Doppelganger', 3),
                 ('Nick Wilde - Inquisitive Harbormaster', 'Nick Wilde - Sly Fox Sleuth', 4),
                 ('Nick Wilde - Persistent Investigator', 'Nick Wilde - Sly Fox Sleuth', 3))
        for card, base, n in cases:
            with self.subTest(card=card):
                short = self.scenario(hands=[[self.c(card)], []], boards=[[self.c(base)], []], ink=(n - 1, 0))
                enough = self.scenario(hands=[[self.c(card)], []], boards=[[self.c(base)], []], ink=(n, 0))
                self.assertEqual(self.kinds(short, 'shift'), [])
                self.assertEqual(len(self.kinds(enough, 'shift')), 1)


class MulanCards(AuditBase):
    def test_mulan_considerate_diplomat_quest_looks_at_top_4_and_may_take_a_princess_character(self):
        """IMPERIAL INVITATION; 6.1.14.1 (reveal only from the 4 looked at), 6.1.4 (may): rest to the bottom in any order."""
        aurora, tiana = self.c('Aurora - Regal Princess'), self.c('Tiana - Diligent Waitress')
        deck = [self.geese, aurora, self.abuelita, tiana, self.c('Aurora - Tranquil Princess'), self.geese]
        s = self.scenario(boards=[[self.c('Mulan - Considerate Diplomat')], []], decks=[deck, [self.geese] * 3])
        s = self.step(self.step(s, lambda a: a['kind'] == 'quest'), lambda a: a['kind'] == 'resolve')
        # Only the two Princess character cards among the top 4 (the 5th card, also a Princess, isn't looked at).
        self.assertEqual(self.actions(s), [{'kind': 'vm_look_take', 'index': 1}, {'kind': 'vm_look_take', 'index': 3},
                                           {'kind': 'vm_look_finish'}])
        s = self.step(s, lambda a: a.get('kind') == 'vm_look_take' and a['index'] == 1)
        self.assertEqual(len(self.kinds(s, 'vm_look_order')), 3, 'the player orders the rest')
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Aurora - Regal Princess'])
        self.assertEqual(self.labels(s.players[0].deck)[:2], ['Aurora - Tranquil Princess', 'Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(sorted(self.labels(s.players[0].deck)[2:]),
                         ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother', 'Tiana - Diligent Waitress'])

    def test_mulan_considerate_diplomat_decline_or_no_princess_puts_all_four_on_the_bottom(self):
        deck = [self.geese, self.c('Aurora - Regal Princess'), self.abuelita, self.callaghan, self.tink]
        s = self.scenario(boards=[[self.c('Mulan - Considerate Diplomat')], []], decks=[deck, [self.geese] * 3])
        s = self.step(self.step(s, lambda a: a['kind'] == 'quest'), lambda a: a['kind'] == 'resolve')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_look_finish'))
        self.assertEqual(s.players[0].hand, [])
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Tinker Bell - Curious Fairy')
        deck = [self.geese, self.abuelita, self.callaghan, self.geese, self.c('Aurora - Regal Princess')]
        s = self.scenario(boards=[[self.c('Mulan - Considerate Diplomat')], []], decks=[deck, [self.geese] * 3])
        s = self.step(self.step(s, lambda a: a['kind'] == 'quest'), lambda a: a['kind'] == 'resolve')
        self.assertEqual(self.actions(s), [{'kind': 'vm_look_finish'}])

    def test_mulan_created_by_the_vine_demolish_on_playing_this_or_another_floodborn(self):
        """DEMOLISH; 6.1.4 (may), 6.1.6 ('this or another'), 8.10 (shifting is playing): any item, yours or not."""
        vine, potato, crossbow = self.c('Mulan - Created by the Vine'), self.c('Potato'), self.c('Plunger Crossbow')
        s = self.play(self.scenario(hands=[[vine], []], boards=[[crossbow], [potato]], ink=(4, 0)), 'Mulan - Created by the Vine')
        self.assertEqual(self.target_labels(s), ['Plunger Crossbow', 'Potato'])
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), 'may')
        s = self.settle(self.target(s, 1, 'Potato'))
        self.assertEqual(self.labels(s.players[1].discard), ['Potato'])
        # Another Floodborn character, hard-played or shifted.
        nick_pi, sly = self.c('Nick Wilde - Persistent Investigator'), self.c('Nick Wilde - Sly Fox Sleuth')
        s = self.play(self.scenario(hands=[[nick_pi], []], boards=[[vine], [potato]], ink=(5, 0)), 'Nick Wilde - Persistent Investigator')
        self.assertEqual(self.target_labels(s), ['Potato'])
        s = self.step(self.scenario(hands=[[nick_pi], []], boards=[[vine, sly], [potato]], ink=(3, 0)), lambda a: a['kind'] == 'shift')
        self.assertEqual(self.target_labels(s), ['Potato'])
        # Declined: nothing is banished.
        s = self.settle(s, lambda o: next(a for a in o if a.get('skip')))
        self.assertIn('Potato', self.on_board(s, 1))
        # Two copies: playing the second triggers both ("this" and "another").
        s = self.play(self.scenario(hands=[[vine], []], boards=[[vine], [potato, crossbow]], ink=(4, 0)), 'Mulan - Created by the Vine')
        self.assertEqual(len(s.bag), 2)

    def test_mulan_created_by_the_vine_ignores_non_floodborn_and_opponents_floodborn(self):
        vine, potato = self.c('Mulan - Created by the Vine'), self.c('Potato')
        s = self.play(self.scenario(hands=[[self.abuelita], []], boards=[[vine], [potato]], ink=(3, 0)), 'Abuelita - Loving Grandmother')
        self.assertEqual(s.bag, [])
        s = self.end_turn(self.scenario(hands=[[], [self.c('Nick Wilde - Persistent Investigator')]], boards=[[vine, potato], []], ink=(0, 5)))
        s = self.play(s, 'Nick Wilde - Persistent Investigator')
        self.assertEqual(s.bag, [], '"whenever you play": the opponent playing a Floodborn does not trigger it')
        # No item in play: the "may" can only be declined (nothing to choose).
        s = self.play(self.scenario(hands=[[vine], []], ink=(4, 0)), 'Mulan - Created by the Vine')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'skip': True}])

    def test_mulan_elite_archer_straight_shooter_only_when_shifted(self):
        """STRAIGHT SHOOTER; 6.2.4 ('if you used Shift' checked on resolution), 6.1.13.4 (this turn)."""
        archer, injured = self.c('Mulan - Elite Archer'), self.c('Mulan - Injured Soldier')
        s = self.settle(self.step(self.scenario(hands=[[archer], []], boards=[[injured], []], ink=(5, 0)), lambda a: a['kind'] == 'shift'))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Mulan - Elite Archer'), 'strength', s), 5)
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Mulan - Elite Archer'), 'strength', s), 2, 'gone after this turn')
        s = self.play(self.scenario(hands=[[archer], []], boards=[[injured], []], ink=(6, 0)), 'Mulan - Elite Archer')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.settle(s)
        self.assertEqual(self.e.stat(self.board(s, 0, 'Mulan - Elite Archer'), 'strength', s), 2)

    def test_mulan_elite_archer_triple_shot_up_to_2_other_chosen_characters(self):
        """TRIPLE SHOT; 6.1.6 ('other': not Mulan, not the character she damaged), 6.1.3 (up to 2, 0 allowed, no repeats),
        8.15.1 (no opposing Ward). Characters of either side can be chosen."""
        archer = self.c('Mulan - Elite Archer')
        s = self.scenario(boards=[[archer, self.abuelita], [exerted(self.tink), self.geese, self.prince_ali, self.c('Baloo - Laid-Back Bear')]])
        s = self.step(self.challenge(s, 'Mulan - Elite Archer', 'Tinker Bell - Curious Fairy'), lambda a: a['kind'] == 'resolve')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother', 'Baloo - Laid-Back Bear'])
        self.assertIn({'kind': 'vm_damage_finish'}, self.actions(s))
        s = self.target(s, 1, 'Abigail & Amelia - Gossiping Geese')
        self.assertNotIn('Abigail & Amelia - Gossiping Geese', self.target_labels(s), 'no repeat')
        s = self.settle(self.target(s, 1, 'Baloo - Laid-Back Bear'))
        self.assertEqual(self.board(s, 1, 'Baloo - Laid-Back Bear').damage, 2, 'the same amount Mulan dealt (2)')
        self.assertIn('Abigail & Amelia - Gossiping Geese', self.labels(s.players[1].discard))
        self.assertEqual(self.board(s, 1, 'Tinker Bell - Curious Fairy').damage, 2)
        # Up to 2 includes 0.
        s = self.scenario(boards=[[archer], [exerted(self.tink), self.geese]])
        s = self.settle(self.step(self.challenge(s, 'Mulan - Elite Archer', 'Tinker Bell - Curious Fairy'), lambda a: a['kind'] == 'resolve'),
                        lambda o: next(a for a in o if a['kind'] == 'vm_damage_finish'))
        self.assertEqual(self.board(s, 1, 'Abigail & Amelia - Gossiping Geese').damage, 0)

    def test_mulan_elite_archer_triple_shot_still_resolves_when_she_is_banished_in_that_challenge(self):
        """6.2.3/7.7.3.1: the trigger was met when damage was dealt; Mulan leaving play afterwards doesn't remove it."""
        s = self.scenario(boards=[[self.c('Mulan - Elite Archer')], [exerted(self.callaghan), self.geese]])
        s = self.challenge(s, 'Mulan - Elite Archer', 'Abigail Callaghan - Seasoned Test Pilot')
        self.assertEqual(self.labels(s.players[0].discard), ['Mulan - Elite Archer'])
        s = self.settle(self.target(self.step(s, lambda a: a['kind'] == 'resolve'), 1, 'Abigail & Amelia - Gossiping Geese'))
        self.assertIn('Abigail & Amelia - Gossiping Geese', self.labels(s.players[1].discard))

    def test_mulan_elite_archer_triple_shot_only_during_your_turn_and_only_against_characters(self):
        """6.1.13.1 ('During your turn'); 'another character' excludes locations (4.6.8)."""
        archer = self.c('Mulan - Elite Archer')
        s = self.end_turn(self.scenario(boards=[[exerted(archer), self.abuelita], [self.geese, self.abuelita]]))
        s = self.challenge(s, 'Abigail & Amelia - Gossiping Geese', 'Mulan - Elite Archer')
        self.assertEqual(s.bag, [], 'Mulan dealt damage on the opponent\'s turn: no trigger')
        s = self.scenario(boards=[[archer, self.abuelita], [self.c('Zootopia - Tundratown'), self.geese]])
        s = self.challenge(s, 'Mulan - Elite Archer', 'Zootopia - Tundratown')
        self.assertEqual(s.bag, [], 'a location is not a character')
        self.assertEqual(self.board(s, 1, 'Zootopia - Tundratown').damage, 2)

    def test_mulan_injured_soldier_enters_play_with_2_damage(self):
        """BATTLE WOUND; 6.7.9: applied as she enters play; the damage is not dealt (no damage_dealt event)."""
        s = self.settle(self.play(self.scenario(hands=[[self.c('Mulan - Injured Soldier')], []], ink=(1, 0)), 'Mulan - Injured Soldier'))
        self.assertEqual(self.board(s, 0, 'Mulan - Injured Soldier').damage, 2)
        self.assertFalse(any(r['event'] == 'damage_dealt' for r in s.history))

    def test_mulan_martial_arts_master_way_of_the_hero_this_turn(self):
        """WAY OF THE HERO: chosen character (Ward respected, 8.15.1) gets +2 strength and draws when it challenges
        another character, this turn only (6.1.13.4); challenging a location draws nothing."""
        master = self.c('Mulan - Martial Arts Master')
        s = self.play(self.scenario(hands=[[master], []], boards=[[self.geese], [exerted(self.tink), self.prince_ali]], ink=(4, 0)),
                      'Mulan - Martial Arts Master')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Mulan - Martial Arts Master', 'Tinker Bell - Curious Fairy'])
        self.assertFalse(any(a.get('skip') for a in self.actions(s)), 'not a "may"')
        s = self.settle(self.target(s, 0, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese'), 'strength', s), 4)
        s = self.settle(self.challenge(s, 'Abigail & Amelia - Gossiping Geese', 'Tinker Bell - Curious Fairy'))
        self.assertEqual(len(s.players[0].hand), 1, 'drew a card')
        self.assertIn('Tinker Bell - Curious Fairy', self.labels(s.players[1].discard), '4 damage banished the 0/4')
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese'), 'strength', s), 2)
        s = self.play(self.scenario(hands=[[master], []], boards=[[self.geese], [self.c('Zootopia - Tundratown')]], ink=(4, 0)),
                      'Mulan - Martial Arts Master')
        s = self.settle(self.challenge(self.settle(self.target(s, 0, 'Abigail & Amelia - Gossiping Geese')),
                                       'Abigail & Amelia - Gossiping Geese', 'Zootopia - Tundratown'))
        self.assertEqual(s.players[0].hand, [])

    def test_mulan_martial_arts_master_warrior_spirit_gives_rush_this_turn(self):
        """WARRIOR SPIRIT; 8.9 (Rush: challenge the turn played), 6.1.13.4."""
        s = self.scenario(hands=[[self.geese], []], boards=[[self.c('Mulan - Martial Arts Master')], [exerted(self.tink), self.prince_ali]], ink=(2, 0))
        s = self.play(s, 'Abigail & Amelia - Gossiping Geese')
        fresh = next(b.uid for b in s.players[0].board if not b.dry)
        self.assertFalse(any(a['source'] == fresh for a in self.kinds(s, 'challenge')))
        s = self.step(s, lambda a: a['kind'] == 'quest')
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        s = self.settle(self.step(s, lambda a: a.get('target') == fresh))
        self.assertTrue(any(a['source'] == fresh for a in self.kinds(s, 'challenge')))
        s = self.end_turn(s)
        self.assertEqual(s.timed, [])

    def test_mulan_ready_for_battle_each_condition_takes_1_off_her_cost(self):
        """NOBLE SPIRIT, FIGHTING SPIRIT; 6.1.16.2 (if [condition]), 4.3.6 (payment modifiers stack); only your characters."""
        ready = self.c('Mulan - Ready for Battle')
        cost = lambda boards: self.e.play_cost(self.scenario(hands=[[ready], []], boards=boards), self.e.cards[ready])
        self.assertEqual(cost([[self.geese], []]), 4)
        self.assertEqual(cost([[damaged(self.geese, 1)], []]), 3)
        self.assertEqual(cost([[self.geese], [damaged(self.geese, 1)]]), 4, "an opponent's damaged character doesn't count")
        self.assertEqual(cost([[self.callaghan], []]), 3)
        self.assertEqual(cost([[], [self.callaghan]]), 4, "an opponent's 7-strength character doesn't count")
        self.assertEqual(cost([[damaged(self.callaghan, 1)], []]), 2, 'one character can meet both conditions')
        nakoma, fort = self.c('Nakoma - Waiting Out the Storm'), self.c('Snow Fort')
        self.assertEqual((cost([[nakoma], []]), cost([[nakoma, fort], []])), (4, 3), '5 strength counts modifiers (Snow Fort +1)')
        s = self.scenario(hands=[[ready], []], boards=[[damaged(self.callaghan, 1)], []], ink=(2, 0))
        self.assertEqual(len(self.kinds(s, 'play')), 1)
        s = self.scenario(hands=[[ready], []], boards=[[damaged(self.geese, 1)], []], ink=(2, 0))
        self.assertEqual(self.kinds(s, 'play'), [], '1.5.3: 3 ink owed, 2 available')

    def test_mulan_resourceful_recruit_gains_lore_equal_to_current_strength_up_to_6(self):
        """RIGOROUS TRAINING: her strength as it is on resolution (modifiers included), capped at 6; 0 strength gains 0."""
        recruit = self.c('Mulan - Resourceful Recruit')

        def gained(hand=(), ink=0, extra_board=()):
            s = self.scenario(hands=[list(hand), []], boards=[[recruit, *extra_board], []], ink=(ink, 0), lore=(5, 0))
            for cid in hand:
                s = self.settle(self.play(s, self.e.cards[cid]['label']),
                                lambda o: next((a for a in o if a.get('target') == self.uid_of(s, 0, 'Mulan - Resourceful Recruit')), o[0]))
            s = self.settle(self.step(s, lambda a: a['kind'] == 'quest'))
            return s.players[0].lore - 5

        rahr, typhoon, startle = self.c('Rahr!'), self.c('Force of a Great Typhoon'), self.c('Startle')
        self.assertEqual(gained(), 1)
        self.assertEqual(gained(extra_board=[self.c('Snow Fort')]), 2, 'Snow Fort: your characters get +1 strength')
        self.assertEqual(gained([rahr], 1), 4)
        self.assertEqual(gained([rahr, typhoon], 3), 6, '9 strength, capped at 6')
        self.assertEqual(gained([startle], 1), 0)

    def test_mulan_standing_her_ground_takes_no_challenge_damage_after_a_card_went_under_this_turn(self):
        """FLOWING BLADE; 8.4.1 (Boost puts a card under), 6.1.13.6 (during your turn + this turn condition)."""
        mulan = self.c('Mulan - Standing Her Ground')
        for helper, ink in ((self.c('Genie - Magical Researcher'), 1), (self.c("Scrooge's Counting House - Ebenezer's Office"), 2)):
            with self.subTest(under=self.e.cards[helper]['label']):
                s = self.scenario(boards=[[mulan, helper], [exerted(self.abuelita)]], ink=(ink, 0))
                s = self.settle(self.step(s, lambda a: a['kind'] == 'boost'))
                s = self.settle(self.challenge(s, 'Mulan - Standing Her Ground', 'Abuelita - Loving Grandmother'))
                self.assertEqual(self.board(s, 0, 'Mulan - Standing Her Ground').damage, 0)
                self.assertIn('Abuelita - Loving Grandmother', self.labels(s.players[1].discard))
        s = self.scenario(boards=[[mulan, self.c('Genie - Magical Researcher')], [exerted(self.abuelita)]], ink=(1, 0))
        s = self.settle(self.challenge(s, 'Mulan - Standing Her Ground', 'Abuelita - Loving Grandmother'))
        self.assertIn('Mulan - Standing Her Ground', self.labels(s.players[0].discard), 'no card under this turn: 3 damage')

    def test_mulan_standing_her_ground_only_on_your_turn_and_only_challenge_damage(self):
        mulan, genie = self.c('Mulan - Standing Her Ground'), self.c('Genie - Magical Researcher')
        s = self.scenario(boards=[[exerted(mulan), genie], [self.abuelita]], ink=(1, 0))
        s = self.end_turn(self.step(s, lambda a: a['kind'] == 'boost'))
        s = self.settle(self.challenge(s, 'Abuelita - Loving Grandmother', 'Mulan - Standing Her Ground'))
        self.assertIn('Mulan - Standing Her Ground', self.labels(s.players[0].discard), "opponent's turn: no protection")
        s = self.scenario(hands=[[self.c('Smash')], []], boards=[[mulan, genie], []], ink=(4, 0))
        s = self.play(self.step(s, lambda a: a['kind'] == 'boost'), 'Smash')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Mulan - Standing Her Ground')))
        self.assertIn('Mulan - Standing Her Ground', self.labels(s.players[0].discard), 'an action is not a challenge')


class ItemsAndMushu(AuditBase):
    def test_munchings_and_crunchings_exert_to_remove_up_to_2_damage_from_chosen_character(self):
        """WHAT A JUICY APPLE; 6.3.1.2 (usable the turn the item is played), 6.1.3 (up to: 0, 1 or 2), 8.15.1."""
        item = self.c('Munchings and Crunchings')
        s = self.scenario(hands=[[item], []], boards=[[damaged(self.callaghan, 4)], [damaged(self.abuelita, 2), damaged(self.prince_ali, 1)]], ink=(2, 0))
        s = self.step(self.play(s, 'Munchings and Crunchings'), lambda a: a['kind'] == 'activate')
        options = {(self.e.find(s, a['target'])[1].card, a['amount']) for a in self.actions(s)}
        self.assertEqual(options, {(self.callaghan, n) for n in range(3)} | {(self.abuelita, n) for n in range(3)})
        s = self.settle(self.step(s, lambda a: a['target'] == self.uid_of(s, 0, 'Abigail Callaghan - Seasoned Test Pilot') and a['amount'] == 2))
        self.assertEqual(self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 2)
        self.assertEqual(self.kinds(s, 'activate'), [], 'exerted: used')

    def test_munchings_and_crunchings_come_on_out_gurgi_costs_1_less_per_copy(self):
        """COME ON OUT; 4.3.6 (each copy is its own payment modifier); only characters named Gurgi, only yours."""
        item, gurgi = self.c('Munchings and Crunchings'), self.c('Gurgi - Apple Lover')
        cost = lambda boards, card: self.e.play_cost(self.scenario(hands=[[card], []], boards=boards), self.e.cards[card])
        self.assertEqual([cost(b, gurgi) for b in ([[], []], [[item], []], [[item, item], []], [[], [item]])], [2, 1, 0, 2])
        self.assertEqual(cost([[item], []], self.abuelita), 3)

    def test_mushu_sneaky_dragon_deals_2_damage_to_chosen_character(self):
        """SNOWY SURPRISE: mandatory; opposing Ward excluded (8.15.1); with only himself to choose he takes it (6.1.3)."""
        mushu = self.c('Mushu - Sneaky Dragon')
        s = self.play(self.scenario(hands=[[mushu], []], boards=[[self.geese], [self.abuelita, self.prince_ali]], ink=(5, 0)), 'Mushu - Sneaky Dragon')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother', 'Mushu - Sneaky Dragon'])
        self.assertFalse(any(a.get('skip') for a in self.actions(s)))
        s = self.settle(self.target(s, 1, 'Abuelita - Loving Grandmother'))
        self.assertEqual(self.board(s, 1, 'Abuelita - Loving Grandmother').damage, 2)
        s = self.play(self.scenario(hands=[[mushu], []], boards=[[], [self.prince_ali]], ink=(5, 0)), 'Mushu - Sneaky Dragon')
        self.assertEqual(self.target_labels(s), ['Mushu - Sneaky Dragon'])
        self.assertEqual(self.labels(self.settle(s).players[0].discard), ['Mushu - Sneaky Dragon'])

    def test_mushu_stealthy_dragon_may_draw_only_while_an_opponent_has_more_cards_in_hand(self):
        """TIP THE SCALES; 6.2.4 (the 'if' is checked on resolution), 6.1.4 (may)."""
        mushu = self.c('Mushu - Stealthy Dragon')
        for mine, theirs, offered in ((1, 3, True), (0, 1, True), (2, 2, False), (3, 1, False)):
            with self.subTest(mine=mine, theirs=theirs):
                s = self.scenario(hands=[[self.geese] * mine, [self.geese] * theirs], boards=[[mushu], []])
                s = self.step(s, lambda a: a['kind'] == 'quest')
                if offered:
                    self.assertTrue(any(a.get('skip') for a in self.actions(s)))
                    s = self.settle(self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip')))
                    self.assertEqual(len(s.players[0].hand), mine + 1)
                else:
                    self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
                    self.assertEqual(len(self.settle(s).players[0].hand), mine)

    def test_mushus_rocket_i_need_firepower_gives_chosen_character_rush(self):
        """I NEED FIREPOWER; 8.9, 8.15.1."""
        s = self.scenario(hands=[[self.geese, self.c("Mushu's Rocket")], []], boards=[[], [exerted(self.tink), self.prince_ali]], ink=(3, 0))
        s = self.play(self.play(s, 'Abigail & Amelia - Gossiping Geese'), "Mushu's Rocket")
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Tinker Bell - Curious Fairy'])
        s = self.settle(self.target(s, 0, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(len(self.kinds(s, 'challenge')), 1)

    def test_mushus_rocket_hitch_a_ride_costs_2_ink_and_banishing_the_item(self):
        """HITCH A RIDE; 1.5.3 / 6.1.4.1 ink paid in full, 6.3.3 (banish is part of the cost)."""
        rocket = self.c("Mushu's Rocket")
        self.assertEqual(self.kinds(self.scenario(boards=[[rocket, self.geese], []], ink=(1, 0)), 'activate'), [])
        s = self.scenario(hands=[[self.geese], []], boards=[[rocket], [exerted(self.tink)]], ink=(4, 0))
        s = self.step(self.play(s, 'Abigail & Amelia - Gossiping Geese'), lambda a: a['kind'] == 'activate')
        self.assertEqual(self.labels(s.players[0].discard), ["Mushu's Rocket"])
        self.assertEqual(s.players[0].ready_ink, 0)
        s = self.settle(self.target(s, 0, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(len(self.kinds(s, 'challenge')), 1)

    def test_mystical_inkcaster_plays_a_cost_5_or_less_character_free_with_rush_then_banishes_it(self):
        """SPECIAL SUMMONS; 6.1.7 (free, no Shift alternative), 8.9 Rush, 6.2.7.2 (delayed end-of-turn banish)."""
        caster = self.c('Mystical Inkcaster')
        s = self.scenario(hands=[[self.c('Mufasa - King of the Pride Lands'), self.callaghan, self.c('Nick Wilde - Persistent Investigator')], []],
                          boards=[[caster, self.c('Nick Wilde - Sly Fox Sleuth')], [exerted(self.tink)]], ink=(3, 0))
        s = self.step(self.step(s, lambda a: a['kind'] == 'activate'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'vm_playrule', 'index': 1, 'method': 'free', 'exerted': False},
                                           {'kind': 'vm_playrule', 'index': 2, 'method': 'free', 'exerted': False}])
        s = self.settle(self.step(s, lambda a: a['index'] == 1))
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertIn('Rush', self.e.keywords(s, self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot')))
        s = self.settle(self.challenge(s, 'Abigail Callaghan - Seasoned Test Pilot', 'Tinker Bell - Curious Fairy'))
        self.assertIn('Tinker Bell - Curious Fairy', self.labels(s.players[1].discard), 'Rush: challenged the turn it was played')
        s = self.end_turn(s)
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', self.labels(s.players[0].discard))

    def test_mystical_inkcaster_needs_3_ink_and_its_delayed_banish_outlives_the_item(self):
        """1.5.3 (cost in full); 6.2.7.2: the delayed trigger exists on its own, so banishing the item first changes nothing."""
        caster = self.c('Mystical Inkcaster')
        self.assertEqual(self.kinds(self.scenario(hands=[[self.abuelita], []], boards=[[caster], []], ink=(2, 0)), 'activate'), [])
        s = self.scenario(hands=[[self.callaghan, self.c('Mulan - Created by the Vine')], []], boards=[[caster], []], ink=(7, 0))
        s = self.step(self.step(s, lambda a: a['kind'] == 'activate'), lambda a: a['kind'] == 'resolve_action')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_playrule'))
        s = self.play(s, 'Mulan - Created by the Vine')
        s = self.settle(self.target(s, 0, 'Mystical Inkcaster'))
        s = self.end_turn(s)
        self.assertEqual(self.labels(s.players[0].discard), ['Mystical Inkcaster', 'Abigail Callaghan - Seasoned Test Pilot'])


class NCards(AuditBase):
    def test_nala_romping_in_the_snow_evasive_until_the_start_of_your_next_turn(self):
        """PLAYFUL SLIDE; 6.1.13.3 (until), 8.6 Evasive. Control: without the grant the exerted Geese can be challenged."""
        s = self.end_turn(self.scenario(boards=[[exerted(self.geese)], [self.abuelita]]))
        self.assertEqual(len(self.kinds(s, 'challenge')), 1)
        s = self.play(self.scenario(hands=[[self.c('Nala - Romping in the Snow')], []], boards=[[exerted(self.geese)], [self.abuelita, self.geese]], ink=(2, 0)),
                      'Nala - Romping in the Snow')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Nala - Romping in the Snow'])
        s = self.end_turn(self.settle(self.target(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(self.kinds(s, 'challenge'), [])
        s = self.end_turn(s)
        self.assertNotIn('Evasive', self.e.keywords(s, self.board(s, 0, 'Abigail & Amelia - Gossiping Geese')))

    def test_nala_undaunted_lioness_lore_and_resist_while_undamaged(self):
        """DETERMINED DIVERSION; 6.1.13.5 (while), 8.8 Resist."""
        nala = self.c('Nala - Undaunted Lioness')
        s = self.scenario(boards=[[nala], []])
        b = self.board(s, 0, 'Nala - Undaunted Lioness')
        self.assertEqual((self.e.stat(b, 'lore', s), self.e.keywords(s, b).get('Resist')), (3, 1))
        s = self.settle(self.challenge(self.scenario(boards=[[self.geese], [exerted(nala)]]), 'Abigail & Amelia - Gossiping Geese', 'Nala - Undaunted Lioness'))
        b = self.board(s, 1, 'Nala - Undaunted Lioness')
        self.assertEqual((b.damage, self.e.stat(b, 'lore', s), self.e.keywords(s, b).get('Resist')), (1, 2, None))

    def test_nani_no_worries_plus_1_lore_while_undamaged(self):
        """TAKE IT EASY; 6.1.13.5."""
        s = self.scenario(boards=[[self.c('Nani - No Worries')], []])
        self.assertEqual(self.settle(self.step(s, lambda a: a['kind'] == 'quest')).players[0].lore, 2)
        s = self.scenario(boards=[[damaged(self.c('Nani - No Worries'), 1)], []])
        self.assertEqual(self.settle(self.step(s, lambda a: a['kind'] == 'quest')).players[0].lore, 1)

    def test_nana_canine_caregiver_discards_to_return_a_cost_2_or_less_character(self):
        """HELPFUL INSTINCTS; 6.1.5.1 ([A] then [B]), 6.1.4 (may); 'their player's hand'; Ward and cost 3 excluded."""
        nana = self.c('Nana - Canine Caregiver')
        s = self.play(self.scenario(hands=[[nana, self.geese, self.abuelita], []], boards=[[self.geese], [self.tink, self.prince_ali, self.abuelita]], ink=(3, 0)),
                      'Nana - Canine Caregiver')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip'))
        self.assertEqual(self.actions(s), [{'kind': 'vm_discard_payment', 'index': 0}, {'kind': 'vm_discard_payment', 'index': 1}])
        s = self.step(s, lambda a: a['index'] == 1)
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Tinker Bell - Curious Fairy'])
        s = self.settle(self.target(s, 1, 'Tinker Bell - Curious Fairy'))
        self.assertEqual((self.labels(s.players[0].discard), self.labels(s.players[1].hand)),
                         (['Abuelita - Loving Grandmother'], ['Tinker Bell - Curious Fairy']))
        # Declined: nothing is discarded or returned.
        s = self.play(self.scenario(hands=[[nana, self.geese], []], boards=[[], [self.tink]], ink=(3, 0)), 'Nana - Canine Caregiver')
        s = self.settle(s, lambda o: next(a for a in o if a.get('skip')))
        self.assertEqual((len(s.players[0].hand), self.on_board(s, 1)), (1, ['Tinker Bell - Curious Fairy']))

    def test_nana_canine_caregiver_with_no_card_to_discard_returns_nothing(self):
        """6.1.4.1: a 'may' whose cost can't be paid is treated as declined; [B] can't happen (6.1.5.1)."""
        s = self.play(self.scenario(hands=[[self.c('Nana - Canine Caregiver')], []], boards=[[], [self.tink]], ink=(3, 0)), 'Nana - Canine Caregiver')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip')))
        self.assertEqual(self.on_board(s, 1), ['Tinker Bell - Curious Fairy'])

    def test_nani_stage_manager_may_take_a_character_card_with_cost_2_or_less_from_the_top_4(self):
        """THAT'S YOUR CUE; 6.1.14.1; items, actions, cost 3 and the 5th card are not choices."""
        deck = [self.abuelita, self.c('Potato'), self.geese, self.c('Distract'), self.tink, self.geese]
        s = self.play(self.scenario(hands=[[self.c('Nani - Stage Manager')], []], decks=[deck, [self.geese] * 3], ink=(3, 0)), 'Nani - Stage Manager')
        s = self.step(s, lambda a: a['kind'] == 'resolve')
        self.assertEqual(self.actions(s), [{'kind': 'vm_look_take', 'index': 2}, {'kind': 'vm_look_finish'}])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_look_take'))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(self.labels(s.players[0].deck)[:2], ['Tinker Bell - Curious Fairy', 'Abigail & Amelia - Gossiping Geese'])

    def test_nanis_payback_opponent_loses_lore_equal_to_damage_up_to_4_then_draw(self):
        """6.1.2 (both sentences resolve; the draw happens even with no character to choose); lore can't go below 0."""
        payback = self.c("Nani's Payback")

        def run(boards, opp_lore=10, pick=None):
            s = self.play(self.scenario(hands=[[payback], []], boards=boards, ink=(4, 0), lore=(0, opp_lore)), "Nani's Payback")
            s = self.settle(s, pick)
            return s.players[1].lore, len(s.players[0].hand)

        self.assertEqual(run([[damaged(self.callaghan, 3)], []]), (7, 1))
        self.assertEqual(run([[damaged(self.callaghan, 5)], []]), (6, 1), 'maximum of 4')
        self.assertEqual(run([[damaged(self.callaghan, 5)], []], opp_lore=2), (0, 1))
        self.assertEqual(run([[self.callaghan], []]), (10, 1))
        self.assertEqual(run([[], [damaged(self.callaghan, 3)]]), (10, 1), 'chosen character of yours only')

    def test_narrow_escape_returns_up_to_2_characters_items_or_locations_with_cost_2_or_less(self):
        """6.1.3 (up to 2 includes 0; no repeats), 8.15.1, 'their player's hand'."""
        escape, potato, castle = self.c('Narrow Escape'), self.c('Potato'), self.c('Castle Wyvern - Above the Clouds')

        def start():
            s = self.scenario(hands=[[escape], []], boards=[[self.geese, self.abuelita], [self.tink, self.prince_ali, potato, castle, self.c('Mystical Inkcaster')]], ink=(4, 0))
            return self.step(self.play(s, 'Narrow Escape'), lambda a: a['kind'] == 'resolve_action')

        s = start()
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Castle Wyvern - Above the Clouds', 'Potato', 'Tinker Bell - Curious Fairy'])
        self.assertIn({'kind': 'vm_zone_finish'}, self.actions(s))
        s = self.settle(self.target(self.target(s, 1, 'Potato'), 1, 'Castle Wyvern - Above the Clouds'))
        self.assertEqual(sorted(self.labels(s.players[1].hand)), ['Castle Wyvern - Above the Clouds', 'Potato'])
        s = self.settle(self.target(start(), 0, 'Abigail & Amelia - Gossiping Geese'), lambda o: next(a for a in o if a['kind'] == 'vm_zone_finish'))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese'])
        s = self.settle(start(), lambda o: next(a for a in o if a['kind'] == 'vm_zone_finish'))
        self.assertEqual((s.players[0].hand, s.players[1].hand), ([], []))

    def test_nearly_indestructible_resist_2_until_the_start_of_your_next_turn(self):
        """6.1.13.3, 8.8.1: a 3-strength challenger deals 1 during the opponent's turn; gone at your next turn."""
        s = self.play(self.scenario(hands=[[self.c('Nearly Indestructible')], []], boards=[[exerted(self.geese)], [self.abuelita, self.prince_ali]], ink=(1, 0)),
                      'Nearly Indestructible')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese'], 'chosen character of yours')
        s = self.end_turn(self.settle(s))
        s = self.settle(self.challenge(s, 'Abuelita - Loving Grandmother', 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').damage, 1)
        s = self.end_turn(s)
        self.assertNotIn('Resist', self.e.keywords(s, self.board(s, 0, 'Abigail & Amelia - Gossiping Geese')))

    def test_negaduck_public_enemy_sticky_fingers_when_challenging_a_character(self):
        """STICKY FINGERS; 4.6.5 (resolves before challenge damage); a location is not 'another character'."""
        negaduck = self.c('Negaduck - Public Enemy Number One')
        s = self.challenge(self.scenario(boards=[[negaduck], [exerted(self.geese), self.c('Zootopia - Tundratown')]], lore=(3, 5)),
                           'Negaduck - Public Enemy Number One', 'Abigail & Amelia - Gossiping Geese')
        self.assertEqual(self.board(s, 1, 'Abigail & Amelia - Gossiping Geese').damage, 0, 'trigger waits before the damage step')
        s = self.settle(s)
        self.assertEqual((s.players[0].lore, s.players[1].lore), (4, 4))
        s = self.settle(self.challenge(self.scenario(boards=[[negaduck], [exerted(self.geese)]], lore=(3, 0)),
                                       'Negaduck - Public Enemy Number One', 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (4, 0))
        s = self.challenge(self.scenario(boards=[[negaduck], [self.c('Zootopia - Tundratown')]], lore=(3, 5)),
                           'Negaduck - Public Enemy Number One', 'Zootopia - Tundratown')
        self.assertEqual((s.bag, s.players[0].lore, s.players[1].lore), ([], 3, 5))

    def test_never_gonna_let_you_cry_returns_up_to_2_cheap_character_cards_from_your_discard(self):
        """6.1.3 (up to 2), 7.6 (your discard only); items and cost 3 excluded. Sing Together 5 by 3 + 2 (8.12)."""
        song, potato = self.c('Never Gonna Let You Cry'), self.c('Potato')
        s = self.scenario(hands=[[song], []], ink=(5, 0), discards=[[self.geese, self.abuelita, potato, self.tink, self.geese], [self.tink]])
        s = self.step(self.play(s, 'Never Gonna Let You Cry'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'vm_zone_pick', 'index': 0}, {'kind': 'vm_zone_pick', 'index': 3},
                                           {'kind': 'vm_zone_pick', 'index': 4}, {'kind': 'vm_zone_finish'}])
        s = self.settle(self.step(self.step(s, lambda a: a.get('index') == 0), lambda a: a['kind'] == 'vm_zone_pick'))
        self.assertEqual(sorted(self.labels(s.players[0].hand)), ['Abigail & Amelia - Gossiping Geese', 'Tinker Bell - Curious Fairy'])
        self.assertEqual(self.labels(s.players[1].discard), ['Tinker Bell - Curious Fairy'])
        s = self.scenario(hands=[[song], []], boards=[[self.abuelita, self.geese], []], discards=[[self.tink], []])
        s = self.step(s, lambda a: a['kind'] == 'begin_singing')
        s = self.step(self.step(s, lambda a: a['kind'] == 'choose_singer'), lambda a: a['kind'] == 'choose_singer')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'finish_singing'))
        self.assertEqual(self.labels(s.players[0].hand), ['Tinker Bell - Curious Fairy'])

    def test_never_too_far_apart_reveals_up_to_3_singer_characters_from_the_top_9(self):
        """6.1.14.1 (only the 9 looked at), 6.1.3 (up to 3, 0 allowed); the rest go to the bottom."""
        alan, peg, gazelle, kanga, shanti = (self.c(x) for x in ('Alan-a-Dale - Loyal Bard', 'Peg - Late-Night Vocalist', 'Gazelle - Pop Diva',
                                                                    'Kanga - Hunny Bard', 'Shanti - Village Girl'))
        deck = [alan, self.geese, peg, self.abuelita, gazelle, kanga, self.geese, self.abuelita, self.geese, shanti, self.geese]

        def start():
            s = self.scenario(hands=[[self.c('Never Too Far Apart')], []], decks=[deck, [self.geese] * 3], ink=(9, 0))
            return self.step(self.play(s, 'Never Too Far Apart'), lambda a: a['kind'] == 'resolve_action')

        s = start()
        self.assertEqual(self.actions(s), [{'kind': 'vm_reveal_take', 'index': i} for i in (0, 2, 4, 5)] + [{'kind': 'vm_reveal_decline'}])
        for _ in range(3):
            s = self.step(s, lambda a: a['kind'] == 'vm_reveal_take')
        self.assertEqual(self.kinds(s, 'vm_reveal_take'), [], 'at most 3')
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Alan-a-Dale - Loyal Bard', 'Peg - Late-Night Vocalist', 'Gazelle - Pop Diva'])
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Shanti - Village Girl')
        s = self.settle(self.step(start(), lambda a: a['kind'] == 'vm_reveal_decline'))
        self.assertEqual((s.players[0].hand, len(s.players[0].deck)), ([], 11))

    def test_next_stop_olympus_discount_ready_no_quest_and_one_lore_on_the_next_challenge(self):
        """6.1.16.2 + 4.3.6 Example C (self discount); 6.2.7.1 floating trigger 'the next time' (once, this turn)."""
        olympus = self.c('Next Stop, Olympus')
        cost = lambda boards: self.e.play_cost(self.scenario(hands=[[olympus], []], boards=boards), self.e.cards[olympus])
        self.assertEqual([cost([[self.geese], []]), cost([[self.callaghan], []]), cost([[], [self.callaghan]])], [2, 0, 2])
        s = self.scenario(hands=[[olympus, olympus], []], boards=[[self.abuelita], [exerted(self.tink), exerted(self.geese), self.prince_ali]], ink=(4, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest'))
        s = self.play(s, 'Next Stop, Olympus')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother', 'Tinker Bell - Curious Fairy'])
        s = self.settle(self.target(s, 0, 'Abuelita - Loving Grandmother'))
        self.assertTrue(self.board(s, 0, 'Abuelita - Loving Grandmother').ready)
        self.assertEqual(self.kinds(s, 'quest'), [], "can't quest for the rest of this turn")
        s = self.settle(self.challenge(s, 'Abuelita - Loving Grandmother', 'Tinker Bell - Curious Fairy'))
        self.assertEqual(s.players[0].lore, 3)
        # A second copy readies her again: only its own floating trigger pays (the first one was used up).
        s = self.settle(self.target(self.play(s, 'Next Stop, Olympus'), 0, 'Abuelita - Loving Grandmother'))
        s = self.settle(self.challenge(s, 'Abuelita - Loving Grandmother', 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(s.players[0].lore, 4)

    def test_nibs_returns_to_hand_only_when_banished_in_a_challenge(self):
        """LOOK WHO'S BACK: attacking or defending; banished by an action, he stays in the discard."""
        nibs = self.c('Nibs - Lost Boy')
        s = self.settle(self.challenge(self.scenario(boards=[[nibs], [exerted(self.callaghan)]]), 'Nibs - Lost Boy', 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].discard), (['Nibs - Lost Boy'], []))
        s = self.end_turn(self.scenario(boards=[[exerted(nibs)], [self.callaghan]]))
        s = self.settle(self.challenge(s, 'Abigail Callaghan - Seasoned Test Pilot', 'Nibs - Lost Boy'))
        self.assertEqual(self.labels(s.players[0].hand), ['Nibs - Lost Boy'])
        s = self.play(self.scenario(hands=[[self.c('Smash')], []], boards=[[nibs], []], ink=(3, 0)), 'Smash')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Nibs - Lost Boy')))
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], ['Smash', 'Nibs - Lost Boy']))

    def test_nick_wilde_inquisitive_harbormaster_gives_adventurous_until_the_start_of_your_next_turn(self):
        """RESTRICTED ROUTE; 6.1.4 (may), 8.15.1, 8.16.2-8.16.3 (can't challenge; can't end the turn while it can quest)."""
        s = self.scenario(boards=[[self.c('Nick Wilde - Inquisitive Harbormaster'), exerted(self.geese)], [self.abuelita, self.prince_ali]])
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == self.uid_of(s, 0, 'Nick Wilde - Inquisitive Harbormaster'))
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.end_turn(self.settle(self.target(s, 1, 'Abuelita - Loving Grandmother')))
        abuelita = self.uid_of(s, 1, 'Abuelita - Loving Grandmother')
        self.assertFalse(any(a['source'] == abuelita for a in self.kinds(s, 'challenge')))
        self.assertEqual(self.kinds(s, 'end'), [])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == abuelita))
        self.assertEqual(len(self.kinds(s, 'end')), 1)
        s = self.end_turn(s)
        self.assertNotIn('Adventurous', self.e.keywords(s, self.board(s, 1, 'Abuelita - Loving Grandmother')))

    def _drawn(self, boards, attacker, defender):
        s = self.scenario(boards=boards)
        s = self.settle(self.challenge(s, attacker, defender))
        return len(s.players[0].hand)

    def test_nick_wilde_persistent_investigator_draws_when_your_detective_banishes_in_a_challenge(self):
        """CASE CLOSED; 7.4.3 (abilities see cards leaving play together: a Detective banished in the same challenge
        still banished the other character), 6.1.13.2 n/a (no once); each copy triggers."""
        nick, sly, prince = self.c('Nick Wilde - Persistent Investigator'), self.c('Nick Wilde - Sly Fox Sleuth'), self.c('The Prince - Searching for His Love')
        self.assertEqual(self._drawn([[nick], [exerted(self.geese)]], 'Nick Wilde - Persistent Investigator', 'Abigail & Amelia - Gossiping Geese'), 1)
        self.assertEqual(self._drawn([[nick, sly], [exerted(prince)]], 'Nick Wilde - Sly Fox Sleuth', 'The Prince - Searching for His Love'), 1)
        self.assertEqual(self._drawn([[nick, sly], [exerted(self.geese)]], 'Nick Wilde - Sly Fox Sleuth', 'Abigail & Amelia - Gossiping Geese'), 1,
                         'mutual banish')
        self.assertEqual(self._drawn([[nick], [exerted(self.c("Mushu - Braggin' Dragon"))]], 'Nick Wilde - Persistent Investigator',
                                     "Mushu - Braggin' Dragon"), 1, 'Nick himself banished in the same challenge')
        self.assertEqual(self._drawn([[nick, nick], [exerted(self.geese)]], 'Nick Wilde - Persistent Investigator', 'Abigail & Amelia - Gossiping Geese'), 2)

    def test_nick_wilde_persistent_investigator_no_draw_for_non_detectives_locations_or_on_the_opponents_turn(self):
        nick, sly, prince = self.c('Nick Wilde - Persistent Investigator'), self.c('Nick Wilde - Sly Fox Sleuth'), self.c('The Prince - Searching for His Love')
        self.assertEqual(self._drawn([[nick, self.geese], [exerted(prince)]], 'Abigail & Amelia - Gossiping Geese', 'The Prince - Searching for His Love'), 0)
        self.assertEqual(self._drawn([[nick, sly], [exerted(self.abuelita)]], 'Nick Wilde - Sly Fox Sleuth', 'Abuelita - Loving Grandmother'), 0,
                         'no banish')
        self.assertEqual(self._drawn([[nick], [self.c('Central Station - Transportation Hub')]], 'Nick Wilde - Persistent Investigator',
                                     'Central Station - Transportation Hub'), 0, 'a location is not another character')
        s = self.end_turn(self.scenario(boards=[[nick, exerted(sly)], [self.geese]]))
        s = self.settle(self.challenge(s, 'Abigail & Amelia - Gossiping Geese', 'Nick Wilde - Sly Fox Sleuth'))
        self.assertEqual((len(s.players[0].hand), self.labels(s.players[1].discard)), (0, ['Abigail & Amelia - Gossiping Geese']),
                         "6.1.13.1: during the opponent's turn the Detective's banish draws nothing")


if __name__ == '__main__':
    unittest.main()
