"""Batch 18 card audit: each test names the Core card and the official rule it pins.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_18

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

BATCH = ['Lyle Tiberius Rourke - Looking for His Moment', 'Madam Mim - Bauble Chaser', 'Madam Mim - Hummingbird',
         'Madam Mim - Nosy Neighbor', 'Madam Mim - Resourceful Trickster', 'Magic Mirror',
         'Magica De Spell - Conniving Sorceress', 'Magica De Spell - Shadowy and Sinister',
         'Magica De Spell - Spiteful Sorceress', 'Magical Hunny Staff', 'Magnificent, Marvelous',
         'Maid Marian - Created by the Vine', 'Maid Marian - Delightful Dreamer', 'Make the Potion',
         'Maleficent & Diablo - Evil Incarnate', 'Maleficent - Exultant Spellcaster', 'Maleficent - Imperious Traveler',
         'Maleficent - Monstrous Dragon', 'Malicious, Mean, and Scary', 'Mama Odie - Mystical Maven',
         'Mama Odie - Voice of Wisdom', 'Mamá Coco - Visiting the Park', 'Mamá Imelda - No-Nonsense Ancestor',
         "Mamá Imelda's Blessing", 'Marching Off to Battle', 'Marie - Caught in the Act', 'Marshmallow - Cranky Climber',
         'Mata - Meat Hut Waitress', 'Maudie - Exasperated Nursemaid', 'Maui - Snow Slider', 'Maui - Whale',
         "Maui's Place of Exile - Hidden Island", 'Max Goof - Chart Topper', 'Max Goof - Karaoke Star']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Helpers:
    """Scenario helpers shared by the tests (and usable from a scratch session)."""

    def setup_engine(self):
        self.e = shared_engine()
        self.ids = {}
        for cid, card in self.e.cards.items():
            self.ids.setdefault(card['label'], cid)

    def C(self, label):
        return self.ids[label]

    def legal(self, s):
        return self.e.legal_actions(s)

    def matching(self, s, **want):
        return [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]

    def pick(self, s, **want):
        """Take the first legal action whose fields match `want`."""
        matches = self.matching(s, **want)
        if not matches:
            raise AssertionError(f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def has(self, s, **want):
        return bool(self.matching(s, **want))

    def play(self, s, index=0, **extra):
        return self.e.step(s, {'kind': 'play', 'index': index, 'exerted': False, **extra})

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def strength(self, s, uid):
        return self.e.stat(self.card(s, uid), 'strength', s)

    def willpower(self, s, uid):
        return self.e.stat(self.card(s, uid), 'willpower', s)

    def lore(self, s, uid):
        return self.e.stat(self.card(s, uid), 'lore', s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def drain(self, s):
        """Finish pending selections and the bag with the first legal option (used where only one option matters)."""
        while s.winner is None and (s.selection or s.bag or s.pending or s.singing
                                    or any(a['kind'] == 'resolve_action' for a in self.legal(s))):
            s = self.e.step(s, self.legal(s)[0])
        return s

    def end_turn(self, s):
        return self.pick(s, kind='end')

    def targets(self, s, kind):
        return sorted(a['target'] for a in self.legal(s) if a['kind'] == kind and a.get('target') is not None)

    def can_skip(self, s):
        return any(a.get('skip') for a in self.legal(s))

    def kinds(self, s):
        return sorted({a['kind'] for a in self.legal(s)})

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

    def exerted(self, cid, **more):
        return {'card': cid, 'ready': False, 'dry': True, **more}

    def damaged(self, cid, n, **more):
        return {'card': cid, 'dry': True, 'damage': n, **more}

    # fillers (vanilla or near-vanilla)
    @property
    def FRED(self):          # Donald Duck - Nephew Fred: vanilla 1-cost 2/2/1
        return self.C('Donald Duck - Nephew Fred')

    @property
    def RAVEN(self):         # Diablo - Watchful Raven: vanilla 2-cost 3/3/2, named Diablo
        return self.C('Diablo - Watchful Raven')

    @property
    def BIG(self):           # Abigail Callaghan - Seasoned Test Pilot: vanilla 5-cost 7/6/1
        return self.C('Abigail Callaghan - Seasoned Test Pilot')

    @property
    def DISTRACT(self):      # action, 2 ink: "Chosen character gets -2 strength this turn. Draw a card."
        return self.C('Distract')

    @property
    def WARD(self):          # Aladdin - Prince Ali: 2-cost 2/2/1 with Ward only
        return self.C('Aladdin - Prince Ali')

    @property
    def PETE(self):          # Pete - Created by the Vine: Floodborn, no abilities
        return self.C('Pete - Created by the Vine')


class Audit18(Helpers, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Helpers.setup_engine(cls)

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
                self.assertEqual((r['type'], r['keywords']), (p['type'], printed_keywords))
                strip = lambda effects: [{k: v for k, v in e.items() if k not in ('source_text', 'ontology_effect')} for e in effects]
                self.assertEqual((strip(d['effects']), d['statics']), (r['effects'], r['statics']))   # both engines run one program


    def test_vanilla_and_keyword_only_cards_have_exactly_their_printed_keywords(self):
        # Lyle, Maleficent - Exultant Spellcaster and Mata print no text; Maudie has only Resist +1 (8.8),
        # Maui - Snow Slider only Rush (8.9).
        expected = {'Lyle Tiberius Rourke - Looking for His Moment': {}, 'Maleficent - Exultant Spellcaster': {},
                    'Mata - Meat Hut Waitress': {}, 'Maudie - Exasperated Nursemaid': {'Resist': 1},
                    'Maui - Snow Slider': {'Rush': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['keywords'], d['effects'], d['statics']), (keywords, [], []))

    def test_maleficent_and_diablo_has_three_names(self):
        # 5.2.6.1: a character with an ampersand has both singular names and its printed name.
        with open(EXECUTABLE_JSON) as f:
            rust = {c['label']: c for c in json.load(f)['cards']}
        label = 'Maleficent & Diablo - Evil Incarnate'
        self.assertEqual(sorted(self.e.cards[self.C(label)]['names']), ['Diablo', 'Maleficent', 'Maleficent & Diablo'])
        self.assertEqual(sorted(rust[label]['printed_names']), ['Diablo', 'Maleficent', 'Maleficent & Diablo'])

    # ---- Madam Mim - Bauble Chaser ----------------------------------------------------------------
    def test_bauble_chaser_hard_to_handle_evasive_only_while_you_have_an_ink_drop(self):
        # 6.1.13.5 "While": only your own ink drops (1.13.1.2) count; Evasive (8.6) stops a non-Evasive challenger.
        mim = self.C('Madam Mim - Bauble Chaser')
        s = self.scenario(boards=[[self.exerted(mim)], [self.FRED]], decks=[[self.FRED] * 3, [self.FRED] * 3])
        self.assertEqual(self.kw(s, 1), {})
        s.players[1].ink_drops = 1                                  # the opponent's drop doesn't count
        self.assertEqual(self.kw(s, 1), {})
        self.assertTrue(self.has(self.end_turn(s), kind='challenge', source=2, target=1))
        s = self.scenario(boards=[[self.exerted(mim)], [self.FRED]], decks=[[self.FRED] * 3, [self.FRED] * 3])
        s.players[0].ink_drops = 1
        self.assertEqual(self.kw(s, 1), {'Evasive': 1})
        self.assertFalse(self.has(self.end_turn(s), kind='challenge'))

    def test_bauble_chaser_loses_evasive_when_the_drop_is_spent(self):
        mim, khan = self.C('Madam Mim - Bauble Chaser'), self.C('Khan Transport Delivery')   # "Draw a card. Get 1 ink drop."
        s = self.scenario(hands=[[khan, self.FRED], []], boards=[[mim], []], ink=(3, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.drain(self.play(s, 0))
        self.assertEqual((s.players[0].ink_drops, self.kw(s, 1)), (1, {'Evasive': 1}))
        s = self.play(s, 0, drops=1)                                # remove the drop to pay for Fred (4.3.2.4)
        self.assertEqual((s.players[0].ink_drops, self.kw(s, 1)), (0, {}))

    # ---- Madam Mim - Hummingbird -------------------------------------------------------------------
    def test_hummingbird_just_how_i_like_it_makes_cards_in_your_hand_inkable_not_the_opponents(self):
        # "All cards in your hand count as having the inkwell symbol" (4.2.1.1); Magic Mirror is uninkable.
        hum, mirror = self.C('Madam Mim - Hummingbird'), self.C('Magic Mirror')
        self.assertFalse(self.e.cards[mirror]['inkable'])
        self.assertEqual(self.kw(self.scenario(boards=[[hum], []]), 1), {'Evasive': 1})
        s = self.scenario(hands=[[mirror], [mirror, self.FRED]], boards=[[hum], []], decks=[[self.FRED] * 3, [self.FRED] * 3])
        self.assertTrue(self.has(s, kind='ink', index=0))
        s = self.pick(s, kind='ink', index=0)
        self.assertEqual(len(s.players[0].inkwell), 1)
        s = self.end_turn(s)
        self.assertEqual([a['index'] for a in self.legal(s) if a['kind'] == 'ink'], [1, 2])   # the two Freds; the opponent's Mirror stays uninkable
        s = self.scenario(hands=[[mirror], []], decks=[[self.FRED] * 3, [self.FRED] * 3])
        self.assertFalse(self.has(s, kind='ink'))                   # without Hummingbird in play

    # ---- Madam Mim - Nosy Neighbor -----------------------------------------------------------------
    def test_nosy_neighbor_no_hiding_looks_at_the_opponents_hand_and_changes_nothing(self):
        s = self.scenario(hands=[[self.C('Madam Mim - Nosy Neighbor')], [self.FRED, self.RAVEN]], ink=(5, 0),
                          decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(s)
        self.assertEqual(len(s.bag), 1)
        self.assertFalse(self.can_skip(s))                          # mandatory "look at"
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[1].hand), ['Donald Duck - Nephew Fred', 'Diablo - Watchful Raven'])
        self.assertEqual((s.players[0].hand, len(s.players[1].deck)), ([], 3))

    # ---- Madam Mim - Resourceful Trickster ----------------------------------------------------------
    def test_resourceful_trickster_upper_hand_draws_2_only_if_a_drop_paid_for_her(self):
        # 6.2.4: the "if" is checked on resolution. Her own BAUBLE GAME doesn't see the drops paid to play her:
        # costs are paid (4.3.2.4) before she enters play (4.3.3).
        mim = self.C('Madam Mim - Resourceful Trickster')
        for drops, hand in [(0, 0), (1, 2), (2, 2)]:
            with self.subTest(drops=drops):
                s = self.scenario(hands=[[mim], []], ink=(8, 0), decks=[[self.FRED] * 6, [self.FRED] * 3])
                s.players[0].ink_drops = 2
                s = self.play(s, 0, **({'drops': drops} if drops else {}))
                self.assertEqual(len(s.bag), 1)                     # UPPER HAND only
                s = self.drain(s)
                self.assertEqual(len(s.players[0].hand), hand)
                self.assertEqual(s.players[0].ready_ink, drops)

    def test_resourceful_trickster_bauble_game_draws_once_per_turn_when_you_remove_a_drop(self):
        # "Once during your turn" (6.1.13.2) "whenever you remove an ink drop": resets next turn.
        mim = self.C('Madam Mim - Resourceful Trickster')
        s = self.scenario(hands=[[self.FRED, self.FRED, self.FRED], []], boards=[[mim], []], ink=(0, 0),
                          decks=[[self.RAVEN] * 6, [self.FRED] * 6])
        s.players[0].ink_drops = 3
        s = self.drain(self.play(s, 0, drops=1))
        self.assertEqual(self.labels(s.players[0].hand), ['Donald Duck - Nephew Fred'] * 2 + ['Diablo - Watchful Raven'])
        s = self.drain(self.play(s, 0, drops=1))
        self.assertEqual(len(s.players[0].hand), 2)                 # second removal this turn: no draw
        s = self.end_turn(self.end_turn(s))                         # my next turn (drew 1 in the draw step)
        n = len(s.players[0].hand)
        s = self.drain(self.play(s, 0, drops=1))
        self.assertEqual(len(s.players[0].hand), n)                 # -1 played, +1 drawn

    # ---- Magic Mirror --------------------------------------------------------------------------------
    def test_magic_mirror_speak_exerts_and_pays_4_to_draw_usable_the_turn_it_is_played(self):
        # 6.3.1.2: an item's activated ability can be used the turn it's played; 1.5.3 cost paid in full.
        mirror = self.C('Magic Mirror')
        for ink, usable in [(6, True), (5, False)]:
            with self.subTest(ink=ink):
                s = self.scenario(hands=[[mirror], []], ink=(ink, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
                s = self.drain(self.play(s))
                self.assertEqual(self.has(s, kind='activate', source=1), usable)
        s = self.scenario(boards=[[mirror], []], ink=(8, 0), decks=[[self.RAVEN] * 3, [self.FRED] * 3])
        s = self.drain(self.pick(s, kind='activate', source=1))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].ready_ink, self.card(s, 1).ready),
                         (['Diablo - Watchful Raven'], 4, False))
        self.assertFalse(self.has(s, kind='activate'))              # exerted

    # ---- Magica De Spell - Conniving Sorceress --------------------------------------------------------
    def test_conniving_sorceress_shadows_grasp_may_draw_4_only_when_shifted(self):
        # 8.10.1 Shift 7 onto a Magica De Spell; 6.2.4 "if you used Shift"; "may" (6.1.4).
        conn, shad = self.C('Magica De Spell - Conniving Sorceress'), self.C('Magica De Spell - Shadowy and Sinister')
        deck = [[self.FRED] * 6, [self.FRED] * 3]
        s = self.scenario(hands=[[conn], []], boards=[[shad], []], ink=(7, 0), decks=deck)
        s = self.pick(s, kind='shift', source=1)
        self.assertTrue(self.can_skip(s))
        self.assertEqual(len(self.drain(self.pick(s, kind='resolve', target=None)).players[0].hand), 4)
        self.assertEqual(len(self.pick(s, kind='resolve', skip=True).players[0].hand), 0)
        s = self.scenario(hands=[[conn], []], ink=(7, 0), decks=deck)                     # played for 7 ink
        self.assertEqual(len(self.drain(self.play(s)).players[0].hand), 0)
        s = self.scenario(hands=[[conn], []], boards=[[shad], [self.FRED]], ink=(6, 0), decks=deck)
        self.assertFalse(self.has(s, kind='shift'))                 # Shift 7 needs 7 ink
        s = self.scenario(hands=[[conn], []], boards=[[self.FRED], []], ink=(7, 0), decks=deck)
        self.assertFalse(self.has(s, kind='shift'))                 # only onto a Magica De Spell

    # ---- Magica De Spell - Shadowy and Sinister --------------------------------------------------------
    def test_shadowy_and_sinister_dark_incantation_shuffles_a_card_from_chosen_players_discard_into_their_deck(self):
        shad = self.C('Magica De Spell - Shadowy and Sinister')
        s = self.scenario(discards=[[self.RAVEN, self.BIG], [self.DISTRACT]], hands=[[shad], []], ink=(3, 0),
                          decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(s)
        self.assertTrue(self.can_skip(s))                           # "may"
        s = self.pick(s, kind='resolve', target=None)
        self.assertEqual(sorted(a['player'] for a in self.legal(s)), [0, 1])     # either player
        t = self.drain(self.pick(self.pick(s, kind='vm_zone_owner', player=1), kind='vm_zone_card', index=0))
        self.assertEqual((t.players[1].discard, sorted(self.labels(t.players[1].deck))),
                         ([], ['Distract'] + ['Donald Duck - Nephew Fred'] * 3))
        self.assertEqual(t.shuffle_counter, s.shuffle_counter + 1)
        t = self.drain(self.pick(self.pick(s, kind='vm_zone_owner', player=0), kind='vm_zone_card', index=1))
        self.assertEqual(self.labels(t.players[0].discard), ['Diablo - Watchful Raven'])
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', self.labels(t.players[0].deck))

    # ---- Magica De Spell - Spiteful Sorceress -----------------------------------------------------------
    def test_spiteful_sorceress_mystical_manipulation_on_boost_moves_1_counter_to_chosen_opposing_character(self):
        # Boost puts a card under (8.4.1); move = remove + put on ANOTHER character (1.9.2.4); Ward (8.15).
        spite, genie = self.C('Magica De Spell - Spiteful Sorceress'), self.C('Genie - Magical Researcher')
        s = self.scenario(boards=[[spite, genie, self.damaged(self.FRED, 1)], [self.damaged(self.RAVEN, 2), self.BIG, self.WARD]],
                          ink=(1, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(s, kind='boost', source=2)
        self.assertTrue(self.can_skip(s))
        moves = {(a['target'], a['to_target']) for a in self.legal(s) if a['kind'] == 'resolve' and 'to_target' in a}
        self.assertEqual({t for _, t in moves}, {4, 5})             # opposing, not the Ward Aladdin (6)
        self.assertNotIn(6, {f for f, _ in moves})
        self.assertNotIn((4, 4), moves)
        self.assertEqual({a['amount'] for a in self.legal(s) if a.get('target') == 3}, {1})
        s = self.drain(self.pick(s, kind='resolve', target=3, to_target=4))
        self.assertEqual(self.card(s, 3).damage, 0)
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'])   # 3 counters on a 3-willpower

    def test_spiteful_sorceress_ignores_shift_and_an_opponents_boost_but_sees_a_location_boost(self):
        # "you put a card under one of your characters or locations": Shift puts the new card ON TOP (8.10.1).
        spite, conn, shad = (self.C('Magica De Spell - Spiteful Sorceress'), self.C('Magica De Spell - Conniving Sorceress'),
                             self.C('Magica De Spell - Shadowy and Sinister'))
        genie, house = self.C('Genie - Magical Researcher'), self.C("Scrooge's Counting House - Ebenezer's Office")
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(hands=[[conn], []], boards=[[spite, shad], [self.damaged(self.RAVEN, 1)]], ink=(7, 0), decks=deck)
        s = self.pick(s, kind='shift', source=2)
        self.assertEqual([b['effect']['trigger'] for b in s.bag], ['played'])     # SHADOW'S GRASP only
        s = self.scenario(boards=[[spite], [genie, self.damaged(self.RAVEN, 1)]], ink=(0, 1), decks=deck)
        s = self.pick(self.end_turn(s), kind='boost', source=2)
        self.assertEqual(s.bag, [])
        s = self.scenario(boards=[[spite, house], [self.damaged(self.RAVEN, 1)]], ink=(2, 0), decks=deck)
        s = self.pick(s, kind='boost', source=2)
        self.assertEqual(len(s.bag), 1)

    # ---- Magical Hunny Staff --------------------------------------------------------------------------
    def test_hunny_staff_gift_of_the_hive_pays_1_once_per_turn_for_hunny_until_your_next_turn(self):
        # OPEN-RULINGS 1: "you may pay 1 to" is the cost of an activated ability, so it needs 1 ink (1.5.3);
        # 6.1.13.2 once; 6.1.13.3 until the start of your next turn; "of yours".
        staff = self.C('Magical Hunny Staff')
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(boards=[[staff, self.FRED], [self.RAVEN]], ink=(0, 0), decks=deck)
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scenario(boards=[[staff, self.FRED], [self.RAVEN]], ink=(3, 0), decks=deck)
        s = self.pick(self.pick(s, kind='activate', source=1, effect=0), kind='resolve_action')
        s = self.pick(s, kind='vm_pay', accept=True)
        self.assertEqual((self.targets(s, 'vm_target'), s.players[0].ready_ink), ([2], 2))
        s = self.drain(self.pick(s, kind='vm_target', target=2))
        self.assertIn('Hunny', self.e.classifications(s, self.card(s, 2)))
        self.assertFalse(self.has(s, kind='activate', effect=0))    # once during your turn
        s = self.end_turn(s)
        self.assertIn('Hunny', self.e.classifications(s, self.card(s, 2)))
        s = self.end_turn(s)
        self.assertNotIn('Hunny', self.e.classifications(s, self.card(s, 2)))
        self.assertTrue(self.has(s, kind='activate', effect=0))

    def test_hunny_staff_spell_of_swiftness_gives_a_chosen_hunny_character_of_yours_evasive(self):
        staff = self.C('Magical Hunny Staff')
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(boards=[[staff, self.FRED, self.RAVEN], [self.BIG]], ink=(3, 0), decks=deck)
        s = self.pick(self.pick(s, kind='activate', source=1, effect=0), kind='resolve_action')
        s = self.drain(self.pick(self.pick(s, kind='vm_pay', accept=True), kind='vm_target', target=2))
        s = self.pick(s, kind='activate', source=1, effect=1)       # exert + 2 ink
        self.assertEqual(self.targets(s, 'resolve_action'), [2])    # only the Hunny character, not Raven
        s = self.drain(self.pick(s, kind='resolve_action', target=2))
        self.assertEqual((self.kw(s, 2), self.kw(s, 3), s.players[0].ready_ink, self.card(s, 1).ready), ({'Evasive': 1}, {}, 0, False))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2), {})                         # until the start of your next turn
        s = self.scenario(boards=[[staff, self.FRED], []], ink=(1, 0), decks=deck)
        self.assertFalse(self.has(s, kind='activate', effect=1))    # 2 ink paid in full

    # ---- Magnificent, Marvelous ----------------------------------------------------------------------
    def test_magnificent_marvelous_gains_2_lore_and_draws_singable_by_cost_4_or_more(self):
        song = self.C('Magnificent, Marvelous')
        s = self.scenario(hands=[[song], []], boards=[[self.BIG, self.RAVEN], []], decks=[[self.FRED] * 3, [self.FRED] * 3])
        self.assertEqual([a['source'] for a in self.legal(s) if a['kind'] == 'sing'], [1])     # cost 5 Abigail, not cost 2 Raven
        s = self.drain(self.pick(s, kind='sing', source=1))
        self.assertEqual((s.players[0].lore, self.labels(s.players[0].hand), self.labels(s.players[0].discard)),
                         (2, ['Donald Duck - Nephew Fred'], ['Magnificent, Marvelous']))
        s = self.scenario(hands=[[song], []], ink=(3, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        self.assertFalse(self.has(s, kind='play'))

    # ---- Maid Marian - Created by the Vine --------------------------------------------------------------
    def test_maid_marian_inkflow_may_ink_the_top_card_exerted_when_your_floodborn_is_banished(self):
        # 7.4.3: her own banishment triggers it too (she is one of your Floodborn characters).
        marian, fire = self.C('Maid Marian - Created by the Vine'), self.C('Dragon Fire')
        deck = [[self.RAVEN, self.BIG], [self.FRED] * 3]
        for target, mine in [(2, [marian, self.PETE]), (1, [marian])]:
            with self.subTest(banished=target):
                s = self.scenario(hands=[[fire], []], boards=[mine, [self.FRED]], ink=(5, 0), decks=deck)
                s = self.pick(self.play(s), kind='resolve_action', target=target)
                self.assertTrue(self.can_skip(s))
                s = self.drain(self.pick(s, kind='resolve', target=None))
                self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (6, 0))
                self.assertEqual(self.labels(s.players[0].deck), ['Abigail Callaghan - Seasoned Test Pilot'])
        for mine, theirs, target in [([marian, self.FRED], [self.RAVEN], 2), ([marian], [self.PETE], 2)]:
            with self.subTest(not_triggered=self.labels([c for c in mine + theirs])):
                s = self.scenario(hands=[[fire], []], boards=[mine, theirs], ink=(5, 0), decks=deck)
                self.assertEqual(self.pick(self.play(s), kind='resolve_action', target=target).bag, [])

    # ---- Maid Marian - Delightful Dreamer --------------------------------------------------------------
    def test_delightful_dreamer_highborn_lady_chosen_character_gets_minus_2_strength_this_turn(self):
        s = self.scenario(hands=[[self.C('Maid Marian - Delightful Dreamer')], []], boards=[[self.FRED], [self.RAVEN, self.WARD]],
                          ink=(5, 0), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.play(s)                                            # Fred 1, Raven 2, Ward 3, Marian 4
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 4])     # any character, herself too, not the opposing Ward
        self.assertFalse(self.can_skip(s))
        s = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual(self.strength(s, 2), 1)
        self.assertEqual(self.strength(self.end_turn(s), 2), 3)     # 6.1.13.4

    # ---- Make the Potion --------------------------------------------------------------------------------
    def test_make_the_potion_choose_one_banish_chosen_item_or_2_damage_to_chosen_damaged_character(self):
        potion, mirror = self.C('Make the Potion'), self.C('Magic Mirror')
        board = [[self.damaged(self.FRED, 1)], [mirror, self.damaged(self.RAVEN, 1), self.BIG, self.damaged(self.WARD, 1)]]
        s = self.pick(self.play(self.scenario(hands=[[potion], []], boards=board, ink=(2, 0))), kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 1])
        t = self.pick(s, kind='vm_branch', index=0)
        self.assertEqual(self.targets(t, 'vm_target'), [2])
        t = self.drain(self.pick(t, kind='vm_target', target=2))
        self.assertEqual(self.labels(t.players[1].discard), ['Magic Mirror'])
        t = self.pick(s, kind='vm_branch', index=1)
        self.assertEqual(self.targets(t, 'vm_target'), [1, 3])      # damaged only, opposing Ward excluded
        t = self.drain(self.pick(t, kind='vm_target', target=3))
        self.assertEqual(self.labels(t.players[1].discard), ['Diablo - Watchful Raven'])   # 1 + 2 on a 3-willpower

    # ---- Maleficent & Diablo - Evil Incarnate ------------------------------------------------------------
    def test_maleficent_and_diablo_shift_5_onto_a_maleficent_or_a_diablo(self):
        md = self.C('Maleficent & Diablo - Evil Incarnate')
        for base, ok in [(self.C('Maleficent - Exultant Spellcaster'), True), (self.RAVEN, True), (self.FRED, False)]:
            with self.subTest(base=self.e.cards[base]['label']):
                s = self.scenario(hands=[[md], []], boards=[[base], []], ink=(5, 0))
                self.assertEqual(self.has(s, kind='shift', source=1), ok)
                self.assertFalse(self.has(s, kind='play'))
        s = self.scenario(hands=[[md], []], boards=[[self.RAVEN], []], ink=(4, 0))
        self.assertFalse(self.has(s, kind='shift'))

    def test_maleficent_and_diablo_fools_shifts_for_free_by_putting_5_character_cards_on_the_bottom(self):
        md, base = self.C('Maleficent & Diablo - Evil Incarnate'), self.C('Maleficent - Exultant Spellcaster')
        chars = [self.FRED, self.RAVEN, self.BIG, self.FRED, self.WARD]
        s = self.scenario(discards=[[self.DISTRACT] + chars[:4], []], hands=[[md], []], boards=[[base], []], ink=(0, 0))
        self.assertFalse(self.has(s, kind='play_rule'))             # only 4 character cards
        s = self.scenario(discards=[[self.DISTRACT] + chars, []], hands=[[md], []], boards=[[base], []], ink=(0, 0),
                          decks=[[self.FRED], []])
        s = self.pick(s, kind='play_rule', method='shift_bottom_cost', source=1)
        self.assertEqual(len(self.legal(s)), 5)                     # the action card can't be picked
        s = self.drain(s)
        self.assertEqual(self.board_labels(s, 0), ['Maleficent & Diablo - Evil Incarnate'])
        self.assertEqual(self.labels(s.players[0].discard), ['Distract'])
        self.assertEqual(self.labels(s.players[0].deck)[1:], self.labels(chars))      # under the old deck, in the picked order
        self.assertEqual(self.labels([u['card'] for u in self.card(s, 1).under]), ['Maleficent - Exultant Spellcaster'])

    def test_maleficent_and_diablo_ravens_call_draws_when_it_exerts_during_your_turn_only(self):
        md = self.C('Maleficent & Diablo - Evil Incarnate')
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(hands=[[self.C('Be Our Guest')], []], boards=[[md], [self.exerted(self.RAVEN)]], decks=deck)
        for move in [dict(kind='quest', source=1), dict(kind='challenge', source=1, target=2)]:
            with self.subTest(move=move['kind']):
                t = self.pick(s, **move)
                self.assertEqual(len(t.bag), 1)
                self.assertEqual(len(self.drain(t).players[0].hand), 2)
        hold = self.C("Can't Hold It Back Anymore")                 # "Exert chosen opposing character."
        s = self.scenario(hands=[[], [hold]], boards=[[md], []], ink=(0, 4), decks=deck)
        s = self.drain(self.pick(self.play(self.end_turn(s)), kind='resolve_action', target=1))
        self.assertEqual((self.card(s, 1).ready, s.players[0].hand, s.bag), (False, [], []))

    # ---- Maleficent - Imperious Traveler ------------------------------------------------------------------
    def test_imperious_traveler_heed_my_words_needs_another_character_played_this_turn(self):
        imp = self.C('Maleficent - Imperious Traveler')
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(hands=[[self.FRED, self.C('Magic Mirror')], []], boards=[[imp], [self.BIG, self.WARD]], ink=(3, 0), decks=deck)
        t = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(t), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        t = self.pick(self.play(s, 1), kind='quest', source=1)      # an item doesn't count
        self.assertTrue(self.has(t, kind='resolve', condition_false=True))
        t = self.pick(self.play(s, 0), kind='quest', source=1)
        self.assertEqual(self.targets(t, 'resolve'), [2])           # chosen opposing, not Ward
        self.assertTrue(self.can_skip(t))
        t = self.drain(self.pick(t, kind='resolve', target=2))
        self.assertFalse(self.card(t, 2).ready)

    # ---- Maleficent - Monstrous Dragon ---------------------------------------------------------------------
    def test_monstrous_dragon_dragon_fire_may_banish_any_chosen_character(self):
        s = self.scenario(hands=[[self.C('Maleficent - Monstrous Dragon')], []], boards=[[self.FRED], [self.BIG, self.WARD]], ink=(9, 0))
        s = self.play(s)                                            # Fred 1, Abigail 2, Ward 3, Maleficent 4
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 4])
        self.assertTrue(self.can_skip(s))
        t = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual(self.labels(t.players[1].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        t = self.drain(self.pick(s, kind='resolve', skip=True))
        self.assertEqual(len(t.players[1].board), 2)
        s = self.scenario(hands=[[self.C('Maleficent - Monstrous Dragon')], []], ink=(8, 0))
        self.assertFalse(self.has(s, kind='play'))

    # ---- Malicious, Mean, and Scary ---------------------------------------------------------------------------
    def test_malicious_mean_and_scary_puts_1_counter_on_each_opposing_character(self):
        # 1.9.2.2 put, not dealt: Resist doesn't reduce it (8.8.3); "each" chooses nothing, so Ward doesn't matter.
        mal, maudie = self.C('Malicious, Mean, and Scary'), self.C('Maudie - Exasperated Nursemaid')
        s = self.scenario(hands=[[mal], []], boards=[[self.FRED], [maudie, self.RAVEN, self.WARD, self.damaged(self.FRED, 1)]],
                          ink=(3, 0))
        s = self.drain(self.play(s))
        self.assertEqual([b.damage for b in s.players[1].board], [1, 1, 1])
        self.assertEqual(self.labels(s.players[1].discard), ['Donald Duck - Nephew Fred'])   # 2 counters on 2 willpower
        self.assertEqual(self.card(s, 1).damage, 0)
        s = self.scenario(hands=[[mal], []], boards=[[maudie], [self.RAVEN]])
        self.assertTrue(self.has(s, kind='sing', source=1))          # cost 3 sings it

    def test_malicious_mean_and_scary_does_not_trigger_the_opponents_formidable_archer(self):
        # Merida's STEADY AIM needs "one of your actions" that "deals damage"; this is the opponent's song and it
        # puts counters (1.9.2.2). Lockstep corpus-1 c05191: Rust adds Merida's 2 damage to each of her characters.
        mal, merida = self.C('Malicious, Mean, and Scary'), self.C('Merida - Formidable Archer')
        s = self.scenario(hands=[[], [mal]], boards=[[merida, self.BIG], []], ink=(0, 3), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.drain(self.play(self.end_turn(s)))
        self.assertEqual([b.damage for b in s.players[0].board], [1, 1])

    # ---- Mama Odie - Mystical Maven -----------------------------------------------------------------------------
    def test_mystical_maven_this_going_to_be_good_may_ink_the_top_card_exerted_when_you_play_a_song(self):
        maven, song = self.C('Mama Odie - Mystical Maven'), self.C('Magnificent, Marvelous')
        deck = [[self.RAVEN, self.FRED, self.BIG], [self.FRED] * 3]
        s = self.scenario(hands=[[song], []], boards=[[maven, self.BIG], []], decks=deck)
        s = self.pick(s, kind='sing', source=2)                     # singing is playing the song (5.4.4)
        while s.pending:
            s = self.e.step(s, self.legal(s)[0])
        self.assertTrue(self.can_skip(s))
        s = self.drain(self.pick(s, kind='resolve', target=None))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (1, 0))
        self.assertEqual(self.labels(s.players[0].deck), ['Abigail Callaghan - Seasoned Test Pilot'])
        s = self.scenario(hands=[[self.DISTRACT], [song]], boards=[[maven], [self.FRED]], ink=(2, 4), decks=deck)
        s = self.drain(self.pick(self.play(s), kind='resolve_action', target=2))
        self.assertEqual(len(s.players[0].inkwell), 2)              # a non-song action: nothing
        s = self.drain(self.play(self.end_turn(s)))
        self.assertEqual(len(s.players[0].inkwell), 2)              # the opponent's song: nothing

    # ---- Mama Odie - Voice of Wisdom ------------------------------------------------------------------------------
    def test_voice_of_wisdom_moves_up_to_2_counters_from_chosen_character_to_another_chosen_opposing_one(self):
        # 1.9.2.4: moved damage goes to another character; "up to" includes 0 (6.1.3); Ward (8.15).
        odie = self.C('Mama Odie - Voice of Wisdom')
        s = self.scenario(boards=[[odie, self.damaged(self.FRED, 1)], [self.damaged(self.BIG, 3), self.RAVEN, self.WARD]],
                          decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.pick(s, kind='quest', source=1)
        self.assertTrue(self.can_skip(s))
        options = {(a['target'], a['to_target'], a['amount']) for a in self.legal(s) if 'to_target' in a}
        self.assertEqual({(f, t, n) for f, t, n in options if f == 3}, {(3, 4, 0), (3, 4, 1), (3, 4, 2)})
        self.assertEqual({(f, t, n) for f, t, n in options if f == 2}, {(2, 3, 0), (2, 3, 1), (2, 4, 0), (2, 4, 1)})
        self.assertFalse({5} & {x for f, t, _ in options for x in (f, t)})
        t = self.drain(self.pick(s, kind='resolve', target=3, to_target=4, amount=2))
        self.assertEqual((self.card(t, 3).damage, self.card(t, 4).damage), (1, 2))

    # ---- Mamá Coco - Visiting the Park ------------------------------------------------------------------------------
    def test_mama_coco_distant_memory_plus_1_lore_this_turn_when_you_put_cards_from_deck_to_discard(self):
        coco, preston = self.C('Mamá Coco - Visiting the Park'), self.C('Preston Whitmore - Expedition Financier')
        s = self.scenario(hands=[[preston, self.DISTRACT], []], boards=[[coco], [self.FRED]], ink=(9, 0),
                          decks=[[self.FRED] * 8, [self.FRED] * 8])
        s = self.drain(self.pick(self.play(s, 1), kind='resolve_action', target=2))
        self.assertEqual(self.lore(s, 1), 1)                        # an action going to the discard from play: no
        s = self.drain(self.pick(self.play(s, 0), kind='resolve', target=None))      # "put the top 2 cards ... into your discard"
        self.assertEqual((len(s.players[0].discard), self.lore(s, 1)), (3, 2))       # one trigger for 2 cards
        self.assertEqual(self.lore(self.end_turn(s), 1), 1)         # this turn

    # ---- Mamá Imelda - No-Nonsense Ancestor ---------------------------------------------------------------------------
    def test_mama_imelda_let_me_through_puts_3_discard_cards_on_the_bottom_or_banishes_her(self):
        # 6.1.5.2 "[A] or [B]": if [A] can't be chosen, [B] has to be, and vice versa. A mode can't be chosen only when it
        # can't be done at all (decision 4); one that can be done in part is done as far as possible (1.2.3, 6.1.2).
        imelda = self.C('Mamá Imelda - No-Nonsense Ancestor')
        s = self.scenario(discards=[[self.RAVEN, self.BIG, self.WARD, self.DISTRACT], []], hands=[[imelda], []], ink=(4, 0),
                          decks=[[self.FRED], []])
        s = self.play(s)
        t = self.pick(s, kind='resolve', target=None)
        for index in (1, 0, 2):                                     # discard positions: Abigail, then Raven, then Aladdin
            t = self.pick(t, kind='vm_zone_pick', index=index)
        t = self.drain(t)
        self.assertEqual(self.board_labels(t, 0), ['Mamá Imelda - No-Nonsense Ancestor'])
        self.assertEqual(self.labels(t.players[0].discard), ['Distract'])
        self.assertEqual(self.labels(t.players[0].deck), ['Donald Duck - Nephew Fred', 'Abigail Callaghan - Seasoned Test Pilot',
                                                          'Diablo - Watchful Raven', 'Aladdin - Prince Ali'])
        t = self.drain(self.pick(s, kind='resolve', alternative=True))
        self.assertEqual((self.board_labels(t, 0), len(t.players[0].discard)), ([], 5))
        s = self.scenario(discards=[[self.RAVEN, self.BIG], []], hands=[[imelda], []], ink=(4, 0), decks=[[self.FRED], []])
        # Only 2 cards: [A] can be done in part, so it can be chosen (6.1.5.2, decision 4); both go on the bottom and she
        # stays (1.2.3). [B] banishes her. Rules correction: with fewer than 3 cards she used to be banished either way.
        t = self.drain(self.pick(self.play(s), kind='resolve', target=None))
        self.assertEqual(self.board_labels(t, 0), ['Mamá Imelda - No-Nonsense Ancestor'])
        self.assertEqual(t.players[0].discard, [])
        self.assertEqual(self.labels(t.players[0].deck), ['Donald Duck - Nephew Fred', 'Diablo - Watchful Raven',
                                                          'Abigail Callaghan - Seasoned Test Pilot'])
        t = self.drain(self.pick(self.play(s), kind='resolve', alternative=True))
        self.assertEqual(self.board_labels(t, 0), [])
        self.assertEqual(self.labels(t.players[0].discard), ['Diablo - Watchful Raven', 'Abigail Callaghan - Seasoned Test Pilot',
                                                             'Mamá Imelda - No-Nonsense Ancestor'])
        # No card in the discard: [A] can't be done at all, so only [B] is offered (6.1.5.2, decision 4).
        s = self.scenario(hands=[[imelda], []], ink=(4, 0), decks=[[self.FRED], []])
        self.assertEqual([a.get('alternative') for a in self.legal(self.play(s))], [True])

    # ---- Mamá Imelda's Blessing ---------------------------------------------------------------------------------------
    def test_mama_imeldas_blessing_minus_1_strength_and_cannot_sing_until_your_next_turn(self):
        blessing, song = self.C("Mamá Imelda's Blessing"), self.C('Be Our Guest')
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(boards=[[blessing, self.FRED], [self.RAVEN]], ink=(0, 0), decks=deck)
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scenario(hands=[[], [song]], boards=[[blessing, self.FRED], [self.RAVEN, self.WARD, self.BIG]], ink=(1, 0), decks=deck)
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.targets(s, 'resolve_action'), [2, 3, 5])
        s = self.drain(self.pick(s, kind='resolve_action', target=3))
        self.assertEqual((self.strength(s, 3), s.players[0].ready_ink, self.card(s, 1).ready), (2, 0, False))
        s = self.end_turn(s)
        self.assertEqual([a['source'] for a in self.legal(s) if a['kind'] == 'sing'], [4, 5])
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 3), 3)
        self.assertIn(3, [a['source'] for a in self.legal(self.end_turn(s)) if a['kind'] == 'sing'])

    # ---- Marching Off to Battle --------------------------------------------------------------------------------------
    def test_marching_off_to_battle_draws_2_only_if_a_character_was_banished_this_turn(self):
        march, fire = self.C('Marching Off to Battle'), self.C('Dragon Fire')
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(hands=[[march], []], boards=[[self.BIG], [self.FRED]], ink=(4, 0), decks=deck)
        self.assertEqual(len(self.drain(self.play(s)).players[0].hand), 0)
        s = self.scenario(hands=[[fire, march], []], boards=[[self.BIG], [self.FRED]], ink=(5, 0), decks=deck)
        s = self.drain(self.pick(self.play(s, 0), kind='resolve_action', target=2))
        self.assertEqual(len(self.drain(self.pick(s, kind='sing', source=1)).players[0].hand), 2)

    # ---- Marie - Caught in the Act ----------------------------------------------------------------------------------
    def test_marie_a_little_treat_gets_a_drop_only_if_an_opposing_character_took_damage_this_turn(self):
        # 1.9.3 any placed damage counts (put or dealt, even if it was then banished); 1.9.5 Resist to 0 = no damage taken.
        marie, maudie, maven = self.C('Marie - Caught in the Act'), self.C('Maudie - Exasperated Nursemaid'), self.C('Mama Odie - Mystical Maven')
        deck = [[self.FRED] * 6, [self.FRED] * 6]
        s = self.scenario(boards=[[marie], [self.RAVEN]], decks=deck)
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=1)).players[0].ink_drops, 0)
        s = self.scenario(boards=[[marie, self.FRED], [self.exerted(self.FRED)]], decks=deck)
        s = self.drain(self.pick(s, kind='challenge', source=2, target=3))     # both banished
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=1)).players[0].ink_drops, 1)
        s = self.scenario(hands=[[self.C('Malicious, Mean, and Scary')], []], boards=[[marie], [self.BIG]], ink=(3, 0), decks=deck)
        s = self.drain(self.play(s))
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=1)).players[0].ink_drops, 1)
        s = self.scenario(boards=[[marie, maven], [self.exerted(maudie)]], decks=deck)
        s = self.drain(self.pick(s, kind='challenge', source=2, target=3))     # 1 damage, Resist +1
        self.assertEqual(self.card(s, 3).damage, 0)
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=1)).players[0].ink_drops, 0)

    # ---- Marshmallow - Cranky Climber -------------------------------------------------------------------------------
    def test_marshmallow_icy_blast_opponent_readies_only_1_character_of_their_choice_next_turn(self):
        mirror = self.C('Magic Mirror')
        s = self.scenario(boards=[[self.C('Marshmallow - Cranky Climber')],
                                  [self.exerted(self.FRED), self.exerted(self.RAVEN), self.exerted(self.BIG),
                                   {'card': mirror, 'ready': False, 'dry': True}]],
                          ink=(0, 3), decks=[[self.FRED] * 6, [self.FRED] * 6])
        s.players[1].ready_ink = 0
        s = self.end_turn(self.drain(self.pick(s, kind='quest', source=1)))
        self.assertEqual(s.selection['player'], 1)                  # the opponent picks
        self.assertEqual(self.targets(s, 'vm_applied_ready'), [2, 3, 4])
        s = self.pick(s, kind='vm_applied_ready', target=3)
        self.assertEqual([b.ready for b in s.players[1].board], [False, True, False, True])   # items still ready
        self.assertEqual(s.players[1].ready_ink, 3)
        s = self.end_turn(self.end_turn(s))
        self.assertTrue(all(b.ready for b in s.players[1].board))   # only "their next turn"

    # ---- Maui - Whale -------------------------------------------------------------------------------------------------
    def test_maui_whale_cannot_ready_at_start_and_i_got_your_back_readies_him_without_questing(self):
        whale = self.C('Maui - Whale')
        s = self.scenario(boards=[[self.exerted(whale)], [self.FRED]], ink=(2, 0), decks=[[self.FRED] * 6, [self.FRED] * 6])
        self.assertFalse(self.has(self.scenario(boards=[[self.exerted(whale)], []], ink=(1, 0)), kind='activate'))
        s = self.end_turn(self.drain(self.pick(self.end_turn(s), kind='quest', source=2)))
        self.assertFalse(self.card(s, 1).ready)                     # THIS MISSION IS CURSED
        s = self.drain(self.pick(s, kind='activate', source=1))
        self.assertEqual((self.card(s, 1).ready, s.players[0].ready_ink), (True, 0))
        self.assertFalse(self.has(s, kind='quest', source=1))       # "can't quest for the rest of this turn"
        self.assertTrue(self.has(s, kind='challenge', source=1, target=2))
        s = self.scenario(hands=[[whale], []], ink=(9, 0))
        self.assertTrue(self.has(self.play(s), kind='activate', source=1))   # no exert cost: usable while drying (6.3.1.1)
        s = self.scenario(boards=[[whale], []], ink=(2, 0), decks=[[self.FRED] * 6, [self.FRED] * 6])
        s = self.drain(self.pick(s, kind='activate', source=1))
        self.assertFalse(self.has(s, kind='quest', source=1))
        self.assertTrue(self.has(self.end_turn(self.end_turn(s)), kind='quest', source=1))

    # ---- Maui's Place of Exile - Hidden Island ------------------------------------------------------------------------
    def test_maui_place_of_exile_isolated_characters_here_gain_resist_1(self):
        # 6.1.13.5 "while here"; Resist reduces dealt damage (8.8.1), not put counters (8.8.3); move cost 1.
        exile, fire, mal = self.C("Maui's Place of Exile - Hidden Island"), self.C('Fire the Cannons!'), self.C('Malicious, Mean, and Scary')
        s = self.scenario(boards=[[exile, self.RAVEN], []], ink=(1, 0))
        s = self.pick(s, kind='move', source=2, target=1)
        self.assertEqual((self.kw(s, 2), s.players[0].ready_ink), ({'Resist': 1}, 0))
        s = self.scenario(hands=[[], [fire, mal]], boards=[[exile, {'card': self.RAVEN, 'dry': True, 'location': 1}, self.RAVEN], [self.BIG]],
                          ink=(0, 4), decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 3), {})
        t = self.drain(self.pick(self.play(s, 0), kind='resolve_action', target=2))
        self.assertEqual(self.card(t, 2).damage, 1)
        t = self.drain(self.play(s, 1))
        self.assertEqual((self.card(t, 2).damage, self.card(t, 3).damage), (1, 1))
        s = self.scenario(boards=[[exile], [self.FRED]], decks=[[self.FRED] * 3, [self.FRED] * 3])
        s = self.drain(self.pick(self.end_turn(s), kind='challenge', source=2, target=1))
        self.assertEqual(self.card(s, 1).damage, 2)                 # the location itself has no Resist

    # ---- Max Goof - Chart Topper ------------------------------------------------------------------------------------------
    def test_chart_topper_number_one_hit_plays_a_song_of_cost_4_or_less_from_discard_free_then_bottom(self):
        # 6.1.7 for free; 6.5 "instead": the song goes to the bottom of the deck, not the discard.
        chart, mm, big_song = self.C('Max Goof - Chart Topper'), self.C('Magnificent, Marvelous'), self.C('Higitus Figitus')
        s = self.scenario(discards=[[big_song, mm, self.DISTRACT], []], boards=[[chart], []], decks=[[self.RAVEN, self.FRED], []])
        s = self.pick(s, kind='quest', source=1)
        self.assertTrue(self.can_skip(s))
        s = self.pick(s, kind='resolve', target=None)
        self.assertEqual(self.legal(s), [{'kind': 'vm_playrule', 'index': 1, 'method': 'free', 'exerted': False}])   # discard index of the 4-cost song
        s = self.drain(self.pick(s, kind='vm_playrule'))
        self.assertEqual((s.players[0].lore, s.players[0].ready_ink), (4, 0))
        self.assertEqual(self.labels(s.players[0].hand), ['Diablo - Watchful Raven'])
        self.assertEqual(self.labels(s.players[0].discard), ['Higitus Figitus', 'Distract'])
        self.assertEqual(self.labels(s.players[0].deck), ['Donald Duck - Nephew Fred', 'Magnificent, Marvelous'])
        s = self.scenario(hands=[[chart], []], boards=[[self.C('Max Goof - Karaoke Star')], []], ink=(4, 0))
        self.assertTrue(self.has(s, kind='shift', source=1))        # Shift 4

    # ---- Max Goof - Karaoke Star -------------------------------------------------------------------------------------------
    def test_karaoke_star_sweet_remix_may_discard_a_song_card_to_draw_2(self):
        # 6.1.5.1 "[A]. If you do, [B]": no song card, no draw.
        kara, song = self.C('Max Goof - Karaoke Star'), self.C('Magnificent, Marvelous')
        s = self.scenario(hands=[[kara, self.DISTRACT, song, self.RAVEN], []], ink=(3, 0), decks=[[self.FRED] * 3, []])
        s = self.play(s)
        self.assertTrue(self.can_skip(s))
        s = self.pick(s, kind='resolve', target=None)
        self.assertEqual(self.legal(s), [{'kind': 'vm_discard_payment', 'index': 1}])   # the song only
        s = self.drain(self.pick(s, kind='vm_discard_payment', index=1))
        self.assertEqual(self.labels(s.players[0].discard), ['Magnificent, Marvelous'])
        self.assertEqual(len(s.players[0].hand), 4)
        s = self.scenario(hands=[[kara, self.DISTRACT], []], ink=(3, 0), decks=[[self.FRED] * 3, []])
        s = self.drain(self.pick(self.play(s), kind='resolve', target=None))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].discard), (['Distract'], []))

    def test_karaoke_star_brand_new_playlist_plus_3_lore_while_5_song_cards_in_your_discard(self):
        kara, song = self.C('Max Goof - Karaoke Star'), self.C('Be Our Guest')
        for discards, lore in [([[song] * 4 + [self.DISTRACT] * 3, []], 1), ([[song] * 5, []], 4), ([[], [song] * 5], 1)]:
            with self.subTest(discards=[len(d) for d in discards], lore=lore):
                self.assertEqual(self.lore(self.scenario(discards=discards, boards=[[kara], []]), 1), lore)


if __name__ == '__main__':
    unittest.main()
