"""Audit batch 02: Core cards Babyhead through Bellwether, card by card, against the official rules.

Rule numbers refer to references/rules-2026-10.txt (Comprehensive Rules 2.3.0). Every test pins
behaviour of the lab's Python engine that follows the printed text and the rules. Behaviour
that breaks the rules is reported in data/audit-notes/02.json and is deliberately not pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_02

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
from engine import Engine
from rules_catalog import load_catalog

PRINTED = LAB / 'engine-rs/data/cards.json'
BATCH = BATCHES / '02.txt'

FILLER = 'Baloo - Laid-Back Bear'           # vanilla: cost 2, 2 strength, 4 willpower, 1 lore
FILLER3 = 'Bagheera - Cautious Explorer'    # vanilla: cost 3, 4 strength, 4 willpower, 1 lore
WARD = 'Darkwing Duck - Drake Mallard'      # cost 2 Detective with Ward


class Batch02Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
        cls.ids = {c['label']: cid for cid, c in cls.e.cards.items()}

    # helpers -------------------------------------------------------------------------------
    def c(self, label):
        return self.ids[label]

    def options(self, s, kind, **match):
        return [a for a in self.e.legal_actions(s)
                if a['kind'] == kind and all(a.get(k) == v for k, v in match.items())]

    def act(self, s, kind, **match):
        found = self.options(s, kind, **match)
        self.assertTrue(found, f'no legal {kind} {match}: {self.e.legal_actions(s)}')
        return self.e.step(s, found[0])

    def settle(self, s, look_finish=True):
        """Resolve pending choices with the first legal option (finishing a look when offered)."""
        for _ in range(60):
            if not (s.pending or s.selection or s.bag) or s.winner is not None:
                return s
            legal = self.e.legal_actions(s)
            finish = [a for a in legal if a['kind'] == 'vm_look_finish']
            s = self.e.step(s, finish[0] if finish and look_finish else legal[0])
        self.fail('position did not settle')

    def pass_turn(self, s):
        me = s.active
        s = self.act(s, 'end')
        for _ in range(60):
            if s.active != me and not (s.bag or s.pending or s.selection):
                return s
            s = self.e.step(s, self.e.legal_actions(s)[0])
        self.fail('turn did not pass')

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def strength(self, s, seat, i):
        return self.e.stat(s.players[seat].board[i], 'strength', s)

    def deck(self, n=4):
        return [[self.c(FILLER)] * n, [self.c(FILLER)] * n]

    # card data ---------------------------------------------------------------------------
    def test_batch_card_data_matches_printed_cards(self):
        """Printed cost, ink, type, classifications, stats, move cost and keywords (5.2, 8.1)."""
        printed = {c['full_name']: c for c in json.loads(PRINTED.read_text())['cards']}
        batch = [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]
        for label in batch:
            p, d = printed[label], self.e.cards[self.c(label)]
            with self.subTest(card=label):
                self.assertEqual((d['cost'], d['inkable'], d['type']), (p['cost'], p['inkable'], p['type']))
                self.assertEqual(d['classifications'], p['subtypes'])
                for stat in ('strength', 'willpower', 'lore'):
                    self.assertEqual(d.get(stat) or 0, p.get(stat) or 0, stat)
                self.assertEqual(d.get('move_cost') or 0, p.get('move_cost') or 0)
                keywords = {a['k']: a['num'] if a['num'] is not None else 1
                            for a in p['abilities'] if a['t'] == 'keyword'}
                if label == 'Baymax - Amped Up':
                    # "Shift: Remove 2 ink drops" is compiled as a shift_mode static (tested below).
                    self.assertEqual(keywords, {'Shift': 1})
                    self.assertEqual(d['keywords'], {})
                else:
                    self.assertEqual(d['keywords'], keywords)

    def test_belle_and_beast_counts_as_named_belle_and_beast_for_shift_and_names(self):
        """Belle & Beast - Certain as the Sun: Shift 6 onto a character named Belle or Beast (8.10.1)."""
        d = self.e.cards[self.c('Belle & Beast - Certain as the Sun')]
        self.assertEqual(set(d['names']), {'Belle & Beast', 'Belle', 'Beast'})
        self.assertEqual(set(d['shift_names']), {'Belle', 'Beast'})
        s = self.e.scenario(hands=[[self.c('Belle & Beast - Certain as the Sun')], []],
                            boards=[[self.c('Beast - Fierce Defender'), self.c('Belle - Untrained Mystic'), self.c(FILLER)], []],
                            ink=(6, 0))
        self.assertEqual(sorted(a['source'] for a in self.options(s, 'shift')), [1, 2])

    # Babyhead - Leader of Sid's Toys -------------------------------------------------------
    def test_babyhead_tighten_the_bolts_pay_2_or_less_gives_chosen_character_2_strength_this_turn(self):
        """Babyhead: "Whenever you pay 2 ⬡ or less to play a card, chosen character gets +2 ¤ this turn" (6.2, 6.1.13.4)."""
        s = self.e.scenario(hands=[[self.c(FILLER)], []],
                            boards=[[self.c("Babyhead - Leader of Sid's Toys")], [self.c(FILLER3)]],
                            decks=self.deck(), ink=(2, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(len(s.bag), 1)
        self.assertEqual(sorted(a['target'] for a in self.options(s, 'resolve')), [1, 2, 3], 'any character, either side')
        s = self.act(s, 'resolve', target=2)
        self.assertEqual(self.strength(s, 1, 0), 6)
        s = self.pass_turn(s)
        self.assertEqual(self.strength(s, 1, 0), 4, 'the +2 ends with the turn')

    def test_babyhead_tighten_the_bolts_does_not_trigger_when_paying_3(self):
        s = self.e.scenario(hands=[[self.c(FILLER3)], []],
                            boards=[[self.c("Babyhead - Leader of Sid's Toys")], []], ink=(3, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(s.bag, [])

    def test_babyhead_replacement_parts_draws_only_during_your_turn(self):
        """Babyhead: "During your turn, whenever one of your other characters is banished, draw a card" (6.1.13.1)."""
        babyhead = self.c("Babyhead - Leader of Sid's Toys")
        s = self.e.scenario(boards=[[babyhead, {'card': self.c(FILLER), 'dry': True, 'damage': 3}],
                                    [{'card': self.c(FILLER3), 'ready': False}]], decks=self.deck())
        s = self.act(s, 'challenge', source=2, target=3)
        self.assertEqual(len(s.bag), 1)
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 1)
        # The opponent's turn: the same banish draws nothing.
        s = self.e.scenario(boards=[[babyhead, {'card': self.c(FILLER), 'ready': False, 'damage': 3}],
                                    [self.c(FILLER3)]], decks=self.deck())
        s.active = 1
        s = self.act(s, 'challenge', source=3, target=2)
        self.assertEqual(s.bag, [])
        self.assertEqual(s.players[0].hand, [])

    # Baloo - Carefree Bear -----------------------------------------------------------------
    def test_baloo_carefree_bear_roll_with_it_draw_mode_each_player_draws(self):
        """Baloo - Carefree Bear: "choose one: Each player draws a card" (6.7.6). Both players hold a
        card, so the discard mode can be chosen too under every reading of 6.1.5.2 (with both hands
        empty it couldn't; one hand empty is an open question, RULES-DECISIONS section 2)."""
        s = self.e.scenario(hands=[[self.c('Baloo - Carefree Bear'), self.c(FILLER)], [self.c(FILLER)]], decks=self.deck(), ink=(5, 0))
        s = self.act(s, 'play', index=0)
        s = self.act(s, 'resolve', index=0)
        self.assertEqual(self.options(s, 'vm_branch'), [{'kind': 'vm_branch', 'index': 0}, {'kind': 'vm_branch', 'index': 1}])
        s = self.act(s, 'vm_branch', index=0)
        self.assertEqual([len(p.hand) for p in s.players], [2, 2])

    def test_baloo_carefree_bear_roll_with_it_discard_mode_active_player_first_each_chooses(self):
        """Each player chooses and discards a card: the active player acts first, then the opponent (6.7.6, 7.3.4)."""
        s = self.e.scenario(hands=[[self.c('Baloo - Carefree Bear'), self.c(FILLER), self.c(FILLER3)],
                                   [self.c(FILLER3), self.c(FILLER)]], decks=self.deck(), ink=(5, 0))
        s = self.act(s, 'play', index=0)
        s = self.act(s, 'resolve', index=0)
        s = self.act(s, 'vm_branch', index=1)
        self.assertEqual(s.selection['player'], 0)
        s = self.act(s, 'discard_choice', indices=[1])
        self.assertEqual(s.selection['player'], 1, 'the opponent chooses their own discard')
        s = self.act(s, 'discard_choice', indices=[0])
        self.assertEqual(self.labels(s.players[0].discard), [FILLER3])
        self.assertEqual(self.labels(s.players[1].discard), [FILLER3])

    # Baloo - Delivery Pilot ----------------------------------------------------------------
    def test_baloo_delivery_pilot_quests_and_challenges_only_after_an_ink_drop_this_turn(self):
        """Baloo - Delivery Pilot: can't quest or challenge "unless you got an ink drop this turn" (6.1.16.1)."""
        s = self.e.scenario(hands=[[self.c('Baymax - Lab Assistant')], []],
                            boards=[[self.c('Baloo - Delivery Pilot'), self.c('Battering Ram'), self.c("Beast's Mirror")],
                                    [{'card': self.c(FILLER3), 'ready': False}]], decks=self.deck(), ink=(4, 0))
        self.assertEqual(self.options(s, 'quest', source=1) + self.options(s, 'challenge', source=1), [])
        s = self.settle(self.act(s, 'play', index=0))
        self.assertEqual(s.players[0].ink_drops, 2)
        self.assertTrue(self.options(s, 'quest', source=1))
        self.assertTrue(self.options(s, 'challenge', source=1, target=4))
        s = self.pass_turn(self.pass_turn(s))
        self.assertEqual(s.players[0].ink_drops, 2)
        self.assertEqual(self.options(s, 'quest', source=1), [], 'drops kept from last turn are not "got this turn"')

    # Bambi - Ethereal Fawn -----------------------------------------------------------------
    def test_bambi_come_see_reveals_cards_equal_to_cards_under_him(self):
        """Bambi - Ethereal Fawn: reveal as many as are under him; characters to hand, rest to the bottom (6.1.14)."""
        under = [{'card': self.c(FILLER), 'faceup': False}] * 2
        s = self.e.scenario(boards=[[{'card': self.c('Bambi - Ethereal Fawn'), 'dry': True, 'under': under}], []],
                            decks=[[self.c(FILLER3), self.c('Battering Ram'), self.c(FILLER), self.c("Beast's Mirror")], []])
        s = self.settle(self.act(s, 'quest', source=1))
        self.assertEqual(self.labels(s.players[0].hand), [FILLER3])
        self.assertEqual(self.labels(s.players[0].deck), [FILLER, "Beast's Mirror", 'Battering Ram'])

    def test_bambi_come_see_counts_the_boost_card_put_under_this_turn(self):
        s = self.e.scenario(boards=[[{'card': self.c('Bambi - Ethereal Fawn'), 'dry': True}], []],
                            decks=[[self.c(FILLER3), self.c('Battering Ram'), self.c(FILLER)], []], ink=(2, 0))
        s = self.act(s, 'boost', source=1)
        s = self.settle(self.act(s, 'quest', source=1))
        self.assertEqual(s.players[0].hand, [], 'one card under: Battering Ram revealed, not a character')
        self.assertEqual(self.labels(s.players[0].deck), [FILLER, 'Battering Ram'])

    # Basil - Tenacious Mouse ---------------------------------------------------------------
    def test_basil_hold_your_ground_resist_stacks_until_the_start_of_your_next_turn(self):
        """Basil: each other Detective played gives Resist +1 until the start of your next turn (8.8.1, 6.1.13.3)."""
        detective = self.c(WARD)
        s = self.e.scenario(hands=[[detective, detective], []], boards=[[self.c('Basil - Tenacious Mouse')], []],
                            decks=self.deck(6), ink=(4, 0))
        s = self.settle(self.act(s, 'play', index=0))
        s = self.settle(self.act(s, 'play', index=0))
        self.assertEqual(self.e.keywords(s, s.players[0].board[0]).get('Resist'), 2)
        s = self.pass_turn(s)
        self.assertEqual(self.e.keywords(s, s.players[0].board[0]).get('Resist'), 2)
        s = self.pass_turn(s)
        self.assertNotIn('Resist', self.e.keywords(s, s.players[0].board[0]))

    def test_basil_hold_your_ground_ignores_non_detectives(self):
        s = self.e.scenario(hands=[[self.c(FILLER)], []], boards=[[self.c('Basil - Tenacious Mouse')], []], ink=(2, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(s.bag, [])

    # Battering Ram -------------------------------------------------------------------------
    def test_battering_ram_full_force_targets_only_damaged_characters(self):
        """Battering Ram: "⟳ — Deal 1 damage to chosen damaged character"; items may ⟳ the turn played (6.3.1.2)."""
        s = self.e.scenario(hands=[[self.c('Battering Ram')], []],
                            boards=[[{'card': self.c(FILLER), 'damage': 1}],
                                    [{'card': self.c(FILLER3), 'damage': 2}, self.c(FILLER3)]], ink=(4, 0))
        s = self.act(s, 'play', index=0)
        s = self.act(s, 'activate', source=4, effect=0)
        self.assertEqual(sorted(a['target'] for a in self.options(s, 'resolve_action')), [1, 2])
        s = self.act(s, 'resolve_action', target=2)
        self.assertEqual(s.players[1].board[0].damage, 3)

    def test_battering_ram_break_through_banishes_itself_as_cost_and_chosen_location(self):
        """BREAK THROUGH: the "Banish this item" cost is paid even when no location can be chosen (1.5.2, 1.7.7)."""
        location = self.c("Beast's Castle - Winter Gardens")
        s = self.e.scenario(boards=[[self.c('Battering Ram')], [self.c(FILLER3), location]])
        s = self.act(s, 'activate', source=1, effect=1)
        s = self.act(s, 'resolve_action', target=3)
        self.assertEqual(self.labels(s.players[0].discard), ['Battering Ram'])
        self.assertEqual(self.labels(s.players[1].discard), ["Beast's Castle - Winter Gardens"])
        s = self.e.scenario(boards=[[self.c('Battering Ram')], [self.c(FILLER3)]])
        s = self.act(s, 'activate', source=1, effect=1)
        s = self.act(s, 'resolve_action', no_target=True)
        self.assertEqual(self.labels(s.players[0].discard), ['Battering Ram'])

    # Baymax - Amped Up ---------------------------------------------------------------------
    def test_baymax_amped_up_shift_needs_two_ink_drops_removed_in_full(self):
        """Baymax - Amped Up: "Shift: Remove 2 ink drops" onto a Baymax, paid in full (1.5.3, 8.10.1)."""
        amped = self.c('Baymax - Amped Up')
        s = self.e.scenario(hands=[[amped], []], boards=[[self.c('Baymax - Qualified Physician')], []])
        s.players[0].ink_drops = 1
        self.assertEqual(self.options(s, 'shift_variant'), [])
        s.players[0].ink_drops = 2
        s = self.act(s, 'shift_variant', index=0, source=1)
        self.assertEqual(s.players[0].ink_drops, 0)
        self.assertEqual(self.labels([b.card for b in s.players[0].board]), ['Baymax - Amped Up'])
        s = self.e.scenario(hands=[[amped], []], boards=[[self.c(FILLER)], []])
        s.players[0].ink_drops = 2
        self.assertEqual(self.options(s, 'shift_variant'), [], 'only onto a character named Baymax')

    def test_baymax_amped_up_supercharge_may_ink_the_top_card_exerted_instead_of_a_drop(self):
        """SUPERCHARGE: a "may" replacement (6.5.1, 6.1.4); the card enters facedown and exerted (7.5.6)."""
        board = [[self.c('Baymax - Amped Up'), self.c('Battering Ram'), self.c("Beast's Mirror")], []]
        decks = [[self.c(FILLER), self.c(FILLER3)], [self.c(FILLER)]]
        s = self.e.scenario(hands=[[self.c('Baymax - Lab Assistant')], []], boards=board, decks=decks, ink=(4, 0))
        s = self.act(self.act(s, 'play', index=0), 'resolve', index=0)
        self.assertTrue(self.options(s, 'vm_ink_drop_replacement', skip=True))
        accepted = self.act(s, 'vm_ink_drop_replacement', source=1)
        self.assertEqual((accepted.players[0].ink_drops, len(accepted.players[0].inkwell), accepted.players[0].ready_ink), (1, 5, 0))
        self.assertEqual(self.labels(accepted.players[0].deck), [FILLER3])
        declined = self.act(s, 'vm_ink_drop_replacement', skip=True)
        self.assertEqual((declined.players[0].ink_drops, len(declined.players[0].inkwell)), (2, 4))

    # Baymax - Lab Assistant ----------------------------------------------------------------
    def test_baymax_lab_assistant_resupply_checks_two_items_on_resolution(self):
        """Baymax - Lab Assistant: "if you have 2 or more items in play, get 2 ink drops" (6.2.4)."""
        lab = self.c('Baymax - Lab Assistant')
        s = self.e.scenario(hands=[[lab], []], boards=[[self.c('Battering Ram'), self.c("Beast's Mirror")], []], ink=(4, 0))
        s = self.settle(self.act(s, 'play', index=0))
        self.assertEqual(s.players[0].ink_drops, 2)
        s = self.e.scenario(hands=[[lab], []], boards=[[self.c('Battering Ram')], []], ink=(4, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(self.options(s, 'resolve'), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.settle(s)
        self.assertEqual(s.players[0].ink_drops, 0)

    # Baymax - Qualified Physician ----------------------------------------------------------
    def test_baymax_qualified_physician_removes_up_to_2_from_chosen_character(self):
        """MEDICAL ASSISTANCE: "remove up to 2 damage from chosen character" (6.1.3 up to, 8.15.1 Ward)."""
        s = self.e.scenario(boards=[[self.c('Baymax - Qualified Physician'), {'card': self.c(FILLER3), 'damage': 3}],
                                    [{'card': self.c(FILLER), 'damage': 1}, {'card': self.c(WARD), 'damage': 0}]],
                            decks=self.deck())
        s = self.act(s, 'quest', source=1)
        choices = {(a['target'], a['amount']) for a in self.options(s, 'resolve')}
        self.assertEqual(choices, {(1, 0), (2, 0), (2, 1), (2, 2), (3, 0), (3, 1)}, 'opposing Ward character excluded')
        s = self.act(s, 'resolve', target=2, amount=2)
        self.assertEqual(s.players[0].board[1].damage, 1)

    # Be King Undisputed --------------------------------------------------------------------
    def test_be_king_undisputed_each_opponent_chooses_and_banishes_one_of_theirs(self):
        """Be King Undisputed: the opponent chooses (1.4.3); Ward doesn't stop their own choice (8.15.1)."""
        s = self.e.scenario(hands=[[self.c('Be King Undisputed')], []], boards=[[], [self.c(FILLER), self.c(WARD)]],
                            decks=self.deck(), ink=(4, 0))
        s = self.act(self.act(s, 'play', index=0), 'resolve_action')
        self.assertEqual(s.selection['player'], 1)
        self.assertEqual(sorted(a['target'] for a in self.options(s, 'vm_choose')), [1, 2])
        s = self.act(s, 'vm_choose', target=2)
        self.assertEqual(self.labels(s.players[1].discard), [WARD])
        self.assertEqual(self.labels([b.card for b in s.players[1].board]), [FILLER])

    def test_be_king_undisputed_is_sung_only_by_cost_4_or_more(self):
        """Song cost 4: a character with cost 4 or more can ⟳ to sing it (5.4.4.2)."""
        song = self.c('Be King Undisputed')
        s = self.e.scenario(hands=[[song], []], boards=[[self.c(FILLER3)], []])
        self.assertEqual(self.options(s, 'sing'), [])
        s = self.e.scenario(hands=[[song], []], boards=[[self.c('Baymax - Lab Assistant')], []])
        self.assertEqual(self.options(s, 'sing'), [{'kind': 'sing', 'index': 0, 'source': 1}])

    # Be Our Guest --------------------------------------------------------------------------
    def test_be_our_guest_looks_at_4_may_reveal_a_character_rest_to_bottom(self):
        """Be Our Guest: only characters among the top 4 may be taken (6.1.14.1); the rest go to the bottom."""
        deck = [self.c('Battering Ram'), self.c(FILLER), self.c("Beast's Mirror"), self.c(FILLER3), self.c(FILLER)]
        s = self.e.scenario(hands=[[self.c('Be Our Guest')], []], decks=[deck, []], ink=(2, 0))
        s = self.act(self.act(s, 'play', index=0), 'resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.options(s, 'vm_look_take')), [1, 3])
        self.assertTrue(self.options(s, 'vm_look_finish'), 'the take is optional')
        s = self.settle(self.act(s, 'vm_look_take', index=1), look_finish=False)
        self.assertEqual(self.labels(s.players[0].hand), [FILLER])
        self.assertEqual(self.labels(s.players[0].deck)[0], FILLER, 'the fifth card stays on top')
        self.assertEqual(len(s.players[0].deck), 4)
        self.assertEqual(s.public_events[-1]['event'], 'reveal')

    # Beast - Aggressive Lord ---------------------------------------------------------------
    def test_beast_aggressive_lord_thats_mine_needs_a_card_under_him(self):
        """THAT'S MINE: "if there's a card under this character" is checked on resolution (6.2.4); lore can't go below 0 (1.11.1)."""
        beast = self.c('Beast - Aggressive Lord')
        under = [{'card': self.c(FILLER), 'faceup': False}]
        s = self.e.scenario(boards=[[{'card': beast, 'dry': True, 'under': under}], [{'card': self.c(FILLER), 'ready': False}]],
                            decks=self.deck(), lore=(3, 0))
        s = self.settle(self.act(s, 'challenge', source=1, target=2))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (4, 0))
        s = self.e.scenario(boards=[[{'card': beast, 'dry': True}], [{'card': self.c(FILLER), 'ready': False}]],
                            decks=self.deck(), lore=(3, 2))
        s = self.act(s, 'challenge', source=1, target=2)
        self.assertEqual(self.options(s, 'resolve'), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_beast_aggressive_lord_thats_mine_not_when_challenging_a_location(self):
        """"Whenever he challenges another character": a location isn't a character (4.6.8)."""
        under = [{'card': self.c(FILLER), 'faceup': False}]
        s = self.e.scenario(boards=[[{'card': self.c('Beast - Aggressive Lord'), 'dry': True, 'under': under}],
                                    [self.c("Beast's Castle - Winter Gardens")]], decks=self.deck(), lore=(3, 2))
        s = self.act(s, 'challenge', source=1, target=2)
        self.assertEqual(s.bag, [])

    # Beast - Fierce Defender ---------------------------------------------------------------
    def test_beast_fierce_defender_gets_2_strength_while_you_have_a_belle(self):
        """FORMIDABLE LOVE: a "while" static (6.1.13.5); Belle & Beast is named Belle; an opposing Belle doesn't count."""
        fd = self.c('Beast - Fierce Defender')
        self.assertEqual(self.strength(self.e.scenario(boards=[[fd], []]), 0, 0), 3)
        self.assertEqual(self.strength(self.e.scenario(boards=[[fd, self.c('Belle - Untrained Mystic')], []]), 0, 0), 5)
        self.assertEqual(self.strength(self.e.scenario(boards=[[fd, self.c('Belle & Beast - Certain as the Sun')], []]), 0, 0), 5)
        self.assertEqual(self.strength(self.e.scenario(boards=[[fd], [self.c('Belle - Untrained Mystic')]]), 0, 0), 3)

    # Beast - Gracious Prince ---------------------------------------------------------------
    def test_beast_gracious_prince_gives_your_princesses_1_strength_and_1_willpower(self):
        """FULL DANCE CARD: only your Princess characters (6.4.2.3)."""
        s = self.e.scenario(boards=[[self.c('Beast - Gracious Prince'), self.c('Belle - Untrained Mystic'), self.c(FILLER)],
                                    [self.c('Belle - Untrained Mystic')]])
        own_belle, filler, their_belle = s.players[0].board[1], s.players[0].board[2], s.players[1].board[0]
        self.assertEqual((self.e.stat(own_belle, 'strength', s), self.e.stat(own_belle, 'willpower', s)), (4, 4))
        self.assertEqual((self.e.stat(filler, 'strength', s), self.e.stat(filler, 'willpower', s)), (2, 4))
        self.assertEqual((self.e.stat(their_belle, 'strength', s), self.e.stat(their_belle, 'willpower', s)), (3, 3))

    # Beast - Snowfield Troublemaker --------------------------------------------------------
    def test_beast_snowfield_troublemaker_takes_no_challenge_damage_at_a_location(self):
        """DYNAMIC MANEUVER: "if he's at a location, he takes no damage from the challenge" (6.2.4, 4.6.6)."""
        beast = self.c('Beast - Snowfield Troublemaker')
        s = self.e.scenario(boards=[[{'card': beast, 'dry': True, 'location': 2}, self.c("Beast's Castle - Winter Gardens")],
                                    [{'card': self.c(FILLER3), 'ready': False}]], decks=self.deck())
        s = self.settle(self.act(s, 'challenge', source=1, target=3))
        self.assertEqual(s.players[0].board[0].damage, 0)
        self.assertEqual(s.players[1].board[0].damage, 3)
        s = self.e.scenario(boards=[[{'card': beast, 'dry': True}], [{'card': self.c(FILLER), 'ready': False}]], decks=self.deck())
        s = self.settle(self.act(s, 'challenge', source=1, target=2))
        self.assertEqual(self.labels(s.players[0].discard), ['Beast - Snowfield Troublemaker'], 'not at a location: 2 damage banishes him')

    def test_beast_snowfield_troublemaker_rush_challenges_the_turn_he_is_played(self):
        """Rush (8.9.1)."""
        s = self.e.scenario(hands=[[self.c('Beast - Snowfield Troublemaker')], []],
                            boards=[[], [{'card': self.c(FILLER), 'ready': False}]], ink=(2, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(self.options(s, 'challenge'), [{'kind': 'challenge', 'source': 2, 'target': 1}])

    # Beast's Castle - Overrun by the Vine --------------------------------------------------
    def test_beasts_castle_overrun_by_the_vine_gives_your_floodborn_characters_rush(self):
        """IMMINENT THREAT: your Floodborn characters gain Rush, wherever they are (6.4.2.3, 8.9.1)."""
        castle = self.c("Beast's Castle - Overrun by the Vine")
        opponent = [{'card': self.c(FILLER), 'ready': False}]
        s = self.e.scenario(hands=[[self.c('Baloo - Carefree Bear')], []], boards=[[castle], opponent],
                            decks=self.deck(), ink=(5, 0))
        s = self.settle(self.act(s, 'play', index=0))
        self.assertEqual(self.options(s, 'challenge', source=3), [{'kind': 'challenge', 'source': 3, 'target': 2}])
        s = self.e.scenario(hands=[[self.c(FILLER)], []], boards=[[castle], opponent], ink=(2, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(self.options(s, 'challenge'), [], 'a Storyborn character gets no Rush')
        s = self.e.scenario(hands=[[self.c('Baloo - Carefree Bear')], []], boards=[[], [castle] + opponent],
                            decks=self.deck(), ink=(5, 0))
        s = self.settle(self.act(s, 'play', index=0))
        self.assertEqual(self.options(s, 'challenge'), [], "the opponent's castle gives you nothing")

    # Beast's Castle - Winter Gardens -------------------------------------------------------
    def test_beasts_castle_winter_gardens_lore_when_a_character_here_challenges_a_character(self):
        """SNOWBALL STANDOFF: only a character here, only against another character (6.1.13.5 "while here")."""
        gardens = self.c("Beast's Castle - Winter Gardens")
        s = self.e.scenario(boards=[[{'card': self.c(FILLER3), 'dry': True, 'location': 2}, gardens],
                                    [{'card': self.c(FILLER), 'ready': False}]], decks=self.deck())
        s = self.settle(self.act(s, 'challenge', source=1, target=3))
        self.assertEqual(s.players[0].lore, 1)
        s = self.e.scenario(boards=[[{'card': self.c(FILLER3), 'dry': True, 'location': 2}, gardens],
                                    [self.c("Beast's Castle - Overrun by the Vine")]], decks=self.deck())
        s = self.act(s, 'challenge', source=1, target=3)
        self.assertEqual((s.bag, s.players[0].lore), ([], 0), 'challenging a location: no lore')
        s = self.e.scenario(boards=[[self.c(FILLER3), gardens], [{'card': self.c(FILLER), 'ready': False}]], decks=self.deck())
        s = self.act(s, 'challenge', source=1, target=3)
        self.assertEqual(s.bag, [], 'a character not here: no trigger')

    # Beast's Mirror ------------------------------------------------------------------------
    def test_beasts_mirror_show_me_costs_3_ink_and_draws_only_with_an_empty_hand(self):
        """SHOW ME: "⟳, 3 ⬡ — If you have no cards in your hand, draw a card" (1.5.3, 6.1.16.2)."""
        mirror = self.c("Beast's Mirror")
        s = self.e.scenario(boards=[[mirror], []], decks=self.deck(), ink=(2, 0))
        self.assertEqual(self.options(s, 'activate'), [], '2 ink: the 3 ⬡ cost cannot be paid in full')
        s.players[0].ink_drops = 1
        self.assertEqual(self.options(s, 'activate'), [{'kind': 'activate', 'source': 1, 'effect': 0, 'drops': 1}])
        s = self.e.scenario(boards=[[mirror], []], decks=self.deck(), ink=(3, 0))
        s = self.settle(self.act(s, 'activate', source=1))
        self.assertEqual(len(s.players[0].hand), 1)
        s = self.e.scenario(hands=[[self.c(FILLER)], []], boards=[[mirror], []], decks=self.deck(), ink=(3, 0))
        s = self.act(s, 'activate', source=1)
        self.assertEqual(self.options(s, 'resolve_action'), [{'kind': 'resolve_action', 'condition_false': True}])
        s = self.settle(s)
        self.assertEqual((len(s.players[0].hand), s.players[0].ready_ink), (1, 0), 'cost paid, nothing drawn')

    # Begone! -------------------------------------------------------------------------------
    def test_begone_returns_a_chosen_character_item_or_location_with_cost_3_or_less(self):
        """Begone!: cost 3 or less, any of the three types, either side, no opposing Ward (8.15.1)."""
        s = self.e.scenario(hands=[[self.c('Begone!')], []],
                            boards=[[self.c(FILLER), self.c('Belle - Exceptional Writer'), self.c("Beast's Mirror")],
                                    [self.c(FILLER3), self.c(WARD), self.c('Battering Ram'),
                                     self.c("Beast's Castle - Winter Gardens"), self.c('Baymax - Lab Assistant')]],
                            ink=(3, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(sorted(a['target'] for a in self.options(s, 'resolve_action')), [1, 3, 4, 7])
        s = self.act(s, 'resolve_action', target=7)
        self.assertEqual(self.labels(s.players[1].hand), ["Beast's Castle - Winter Gardens"], "to their player's hand")

    # Belle & Beast - Certain as the Sun ----------------------------------------------------
    def test_belle_and_beast_inspiring_dance_readies_all_your_ink_when_questing(self):
        """INSPIRING DANCE: "Whenever this character quests, ready all cards in your inkwell"."""
        s = self.e.scenario(boards=[[self.c('Belle & Beast - Certain as the Sun')], []], decks=self.deck(), ink=(5, 0))
        s.players[0].ready_ink = 1
        s = self.settle(self.act(s, 'quest', source=1))
        self.assertEqual(s.players[0].ready_ink, 5)

    def test_belle_and_beast_appreciative_audience_readies_others_who_then_cant_quest(self):
        """APPRECIATIVE AUDIENCE: 6 ⬡ paid in full (1.5.3); "They" are all your other characters (6.1.2)."""
        bb = self.c('Belle & Beast - Certain as the Sun')
        s = self.e.scenario(boards=[[bb], []], ink=(5, 0))
        self.assertEqual(self.options(s, 'activate'), [])
        s = self.e.scenario(boards=[[bb, {'card': self.c(FILLER), 'ready': False, 'dry': True}, self.c(FILLER3)], []],
                            decks=self.deck(), ink=(6, 0))
        s = self.settle(self.act(s, 'activate', source=1, effect=1))
        self.assertTrue(all(b.ready for b in s.players[0].board))
        self.assertEqual([a['source'] for a in self.options(s, 'quest')], [1], 'neither the readied nor the already-ready one quests')

    # Belle - Accomplished Mystic / Belle - Untrained Mystic --------------------------------
    def test_belle_accomplished_mystic_moves_up_to_3_counters_to_chosen_opposing_character(self):
        """ENHANCED HEALING: up to 3 (6.1.3); a destination must exist (1.7.7); moved damage (1.9.2.4)."""
        mystic = self.c('Belle - Accomplished Mystic')
        s = self.e.scenario(hands=[[mystic], []],
                            boards=[[{'card': self.c(FILLER3), 'damage': 3}], [{'card': self.c('Baloo - Friend and Guardian'), 'damage': 1}]],
                            ink=(5, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(sorted(a['amount'] for a in self.options(s, 'resolve', target=1, to_target=2)), [0, 1, 2, 3])
        s = self.act(s, 'resolve', target=1, to_target=2, amount=3)
        self.assertEqual((s.players[0].board[0].damage, s.players[1].board[0].damage), (0, 4))
        s = self.e.scenario(hands=[[mystic], []], boards=[[{'card': self.c(FILLER3), 'damage': 3}], []], ink=(5, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(self.options(s, 'resolve'), [{'kind': 'resolve', 'index': 0, 'no_target': True}])

    def test_belle_untrained_mystic_moves_up_to_1_counter_and_ward_blocks_the_choice(self):
        """HERE NOW, DON'T DO THAT: up to 1; opposing Ward can't be chosen as source or destination (8.15.1)."""
        s = self.e.scenario(hands=[[self.c('Belle - Untrained Mystic')], []],
                            boards=[[{'card': self.c(FILLER3), 'damage': 2}], [{'card': self.c(FILLER), 'damage': 1}, self.c(WARD)]],
                            ink=(3, 0))
        s = self.act(s, 'play', index=0)
        choices = {(a['target'], a['to_target'], a['amount']) for a in self.options(s, 'resolve')}
        self.assertEqual(choices, {(1, 2, 0), (1, 2, 1), (4, 2, 0)})
        s = self.act(s, 'resolve', target=1, to_target=2, amount=1)
        self.assertEqual((s.players[0].board[0].damage, s.players[1].board[0].damage), (1, 2))

    # Belle - Always Reading ----------------------------------------------------------------
    def test_belle_always_reading_shifting_onto_her_costs_1_less(self):
        """DREAMING OF MORE: a payment modifier for shifting onto this character only (1.5.4)."""
        s = self.e.scenario(hands=[[self.c('Belle - Accomplished Mystic')], []],
                            boards=[[self.c('Belle - Always Reading'), self.c('Belle - Untrained Mystic')], []], ink=(2, 0))
        self.assertEqual(self.options(s, 'shift'), [{'kind': 'shift', 'index': 0, 'source': 1, 'exerted': False}])
        s = self.act(s, 'shift', source=1)
        self.assertEqual(s.players[0].ready_ink, 0)

    # Belle - Exceptional Writer ------------------------------------------------------------
    def test_belle_exceptional_writer_tips_next_action_costs_2_less_and_a_sung_song_uses_it(self):
        """HYPERIA CITY TIPS: "the next action you play this turn" applies even to a sung song (4.3.6)."""
        writer = self.c('Belle - Exceptional Writer')
        s = self.e.scenario(hands=[[self.c('Begone!')], []], boards=[[writer], []], decks=self.deck(), ink=(1, 0))
        self.assertEqual(self.options(s, 'play'), [])
        s = self.settle(self.act(s, 'quest', source=1))
        self.assertTrue(self.options(s, 'play', index=0), 'Begone! (3) for 1 ink')
        s = self.e.scenario(hands=[[self.c('Be Our Guest'), self.c('Begone!')], []], boards=[[writer, self.c(FILLER)], []],
                            decks=self.deck(6), ink=(1, 0))
        s = self.settle(self.act(s, 'quest', source=1))
        s = self.settle(self.act(s, 'sing', index=0, source=2))
        self.assertEqual(self.options(s, 'play'), [], 'the discount went to the sung song')

    def test_belle_exceptional_writer_secrets_gain_3_lore_on_the_third_action_only(self):
        """HYPERIA CITY SECRETS: the third action this turn, counting those played before she arrived."""
        guest = self.c('Be Our Guest')
        s = self.e.scenario(hands=[[guest, guest, self.c('Belle - Exceptional Writer'), guest, guest], []],
                            decks=[[self.c(FILLER)] * 20, [self.c(FILLER)] * 4], ink=(13, 0))
        s = self.settle(self.act(s, 'play', index=0))
        s = self.settle(self.act(s, 'play', index=0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(s.players[0].lore, 0)
        s = self.settle(self.act(s, 'play', index=0))
        self.assertEqual(s.players[0].lore, 3)
        s = self.settle(self.act(s, 'play', index=0))
        self.assertEqual(s.players[0].lore, 3, 'the fourth action is not a third action')

    # Belle - Inventive Engineer ------------------------------------------------------------
    def test_belle_inventive_engineer_tinker_next_item_costs_1_less_once(self):
        """TINKER: "you pay 1 ⬡ less for the next item you play this turn" (4.3.6)."""
        s = self.e.scenario(hands=[[self.c("Beast's Mirror"), self.c('Battering Ram')], []],
                            boards=[[self.c('Belle - Inventive Engineer')], []], decks=self.deck(), ink=(1, 0))
        self.assertEqual(self.options(s, 'play'), [])
        s = self.settle(self.act(s, 'quest', source=1))
        s = self.act(s, 'play', index=0)
        self.assertEqual((s.players[0].ready_ink, s.timed), (0, []), 'the modifier is used up')

    # Belle - Reflective Writer -------------------------------------------------------------
    def test_belle_reflective_writer_city_adventures(self):
        """CITY ADVENTURES: a matching card may go to hand (to the bottom if declined); otherwise to the bottom."""
        writer = self.c('Belle - Reflective Writer')
        for top in ('Begone!', "Belle's City Guide"):
            with self.subTest(top=top):
                s = self.e.scenario(hands=[[writer], []], decks=[[self.c(top), self.c(FILLER3)], []], ink=(2, 0))
                s = self.act(self.act(s, 'play', index=0), 'resolve', index=0)
                taken = self.act(s, 'vm_reveal_take', index=0)
                self.assertEqual(self.labels(taken.players[0].hand), [top])
                declined = self.act(s, 'vm_reveal_decline')
                # Decision 6 (the official Prophetic Vision ruling, rule 1.1.4): a declined "may" takes
                # "Otherwise", so the declined card goes to the bottom (it used to stay on top).
                self.assertEqual(self.labels(declined.players[0].deck), [FILLER3, top])
        for top in ("Beast's Mirror", FILLER):
            with self.subTest(top=top):
                s = self.e.scenario(hands=[[writer], []], decks=[[self.c(top), self.c(FILLER3)], []], ink=(2, 0))
                s = self.settle(self.act(s, 'play', index=0))
                self.assertEqual(self.labels(s.players[0].deck), [FILLER3, top])

    # Belle - Snowfield Strategist ----------------------------------------------------------
    def test_belle_snowfield_strategist_may_ink_your_banished_character_exerted(self):
        """WINTER STOCKPILE: "may" (6.1.4); facedown and exerted (7.5.6); she sees her own banish (7.4.3)."""
        belle = self.c('Belle - Snowfield Strategist')
        s = self.e.scenario(boards=[[belle, {'card': self.c(FILLER), 'damage': 3, 'dry': True}],
                                    [{'card': self.c(FILLER3), 'ready': False}]], decks=self.deck())
        s = self.act(s, 'challenge', source=2, target=3)
        self.assertTrue(self.options(s, 'resolve', skip=True))
        inked = self.act(s, 'resolve', index=0, target=None)
        self.assertEqual((len(inked.players[0].inkwell), inked.players[0].ready_ink, inked.players[0].discard), (1, 0, []))
        declined = self.act(s, 'resolve', skip=True)
        self.assertEqual(self.labels(declined.players[0].discard), [FILLER])
        s = self.e.scenario(boards=[[{'card': belle, 'ready': False, 'damage': 2}], [self.c(FILLER3)]], decks=self.deck())
        s.active = 1
        s = self.settle(self.act(s, 'challenge', source=2, target=1))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].discard), (1, []))

    def test_belle_snowfield_strategist_inks_only_the_top_card_of_a_shifted_stack(self):
        """"that card": the stack goes to the discard together (8.10.7), only the banished card is inked (6.1.11)."""
        stack = {'card': self.c('Baloo - Carefree Bear'), 'dry': True, 'damage': 4, 'under': [{'card': self.c(FILLER), 'faceup': True}]}
        s = self.e.scenario(boards=[[self.c('Belle - Snowfield Strategist'), stack], [{'card': self.c(FILLER3), 'ready': False}]],
                            decks=self.deck())
        s = self.act(self.act(s, 'challenge', source=2, target=3), 'resolve', index=0, target=None)
        self.assertEqual(len(s.players[0].inkwell), 1)
        self.assertEqual(self.labels(s.players[0].discard), [FILLER])

    def test_belle_snowfield_strategist_ignores_opposing_characters(self):
        s = self.e.scenario(boards=[[self.c('Belle - Snowfield Strategist'), self.c(FILLER3)],
                                    [{'card': self.c(FILLER), 'ready': False, 'damage': 3}]], decks=self.deck())
        s = self.act(s, 'challenge', source=2, target=3)
        self.assertEqual(s.bag, [])

    # Belle's City Guide --------------------------------------------------------------------
    def test_belles_city_guide_insider_info_needs_an_action_played_this_turn(self):
        """INSIDER INFO: the "if" is checked on resolution (6.1.16.2); the item may ⟳ the turn played (6.3.1.2)."""
        s = self.e.scenario(hands=[[self.c("Belle's City Guide"), self.c('Be Our Guest')], []], decks=self.deck(6), ink=(4, 0))
        s = self.act(s, 'play', index=0)
        early = self.act(s, 'activate', source=1)
        self.assertEqual(self.options(early, 'resolve_action'), [{'kind': 'resolve_action', 'condition_false': True}])
        self.assertEqual(self.settle(early).players[0].lore, 0)
        s = self.settle(self.act(s, 'play', index=0))
        s = self.settle(self.act(s, 'activate', source=1))
        self.assertEqual(s.players[0].lore, 1)

    # Bellwether - Highly Qualified ---------------------------------------------------------
    def test_bellwether_clever_plan_inks_a_chosen_opposing_cost_2_or_less_character_exerted(self):
        """CLEVER PLAN: "may" (6.1.4); opposing, cost 2 or less, no Ward (8.15.1); facedown and exerted (7.5.6)."""
        s = self.e.scenario(hands=[[self.c('Bellwether - Highly Qualified')], []],
                            boards=[[self.c(FILLER)], [self.c(FILLER), self.c(FILLER3), self.c(WARD), self.c('Baloo - Carefree Bear')]],
                            decks=self.deck(), ink=(4, 0))
        s = self.act(s, 'play', index=0)
        self.assertEqual(self.options(s, 'resolve'), [{'kind': 'resolve', 'index': 0, 'target': 2},
                                                      {'kind': 'resolve', 'index': 0, 'skip': True}])
        s = self.act(s, 'resolve', target=2)
        self.assertEqual((len(s.players[1].inkwell), s.players[1].ready_ink), (1, 0))
        self.assertEqual(len(s.players[1].board), 3)


if __name__ == '__main__':
    unittest.main()
