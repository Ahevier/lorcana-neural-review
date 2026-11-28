"""Batch 14 card audit (Infra-Pink Ultra Scan Specs .. Jock - Enjoying the Sights).

Each test names the Core card and the official rule it pins. Only behaviour that follows the printed
text and references/rules-2026-10.txt is pinned; known Python errors found by this audit are NOT pinned
(Isabela Madrigal - Caring Cultivator DO NO WRONG, Isabela Madrigal - Perfectly in Control FEEL BETTER
amount, Jessie - Lively Cowgirl YODEL-AY-HEE-HOO! on her own play; see data/audit-notes/14.json). All three
are fixed on main since: DO NO WRONG lab 61acb05 (A20), FEEL BETTER lab 892c654 (A21), Jessie's own play
lab 490d911 (A31); rules_tests/test_port_a24.py, test_port_a21.py and test_port_a31.py pin them.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_14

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

_ENGINE = None

BATCH = ['Infra-Pink Ultra Scan Specs', 'Ingenious Device', 'Ink Amplifier', 'Ink Explosion', 'Inkcaster Skates', 'Inkrunner',
         'Inner Strength', 'Inscrutable Map', 'Inspector Tezuka - Resolute Officer',
         "Institute of Technology - Honey Lemon's Lab", 'Intense Research', 'Intimidation Tactics',
         'Isabela Madrigal - Caring Cultivator', 'Isabela Madrigal - Kind Cultivator', 'Isabela Madrigal - Perfectly in Control',
         'Isabela Madrigal - Such a Lovely Voice', 'Isis Vanderchill - Ice Queen of St. Canard', "It's Gonna Be Great!",
         'Jack-Jack Parr - Incredible Potential', 'Jafar - Keeper of Secrets', 'Jafar - Lamp Thief', 'Jafar - Royal Vizier',
         'Jasmine - Fearless Princess', 'Jasmine - Heir of Agrabah', 'Jasmine - Soothing Princess', 'Jasmine - Vine Expert',
         'Jasper - Dodgy Boater', 'Jebidiah Farnsworth - Cookie', 'Jessie - Lively Cowgirl', 'Jetsam - Opportunistic Eel',
         'Jiminy Cricket - Ghost of Christmas Past', "Jingle Joe - Sid's Toy", 'Jock - Enjoying the Sights']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit14(unittest.TestCase):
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

    def scen(self, discards=None, **kw):
        s = self.e.scenario(**kw)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, c) for c in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def labels(self, cards):
        return [self.e.cards[self.e.canonical_card_id(c)]['label'] for c in cards]

    def stat(self, s, uid, name):
        return self.e.stat(self.card(s, uid), name, s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def drain(self, s, prefer=None):
        """Finish pending selections and the bag; `prefer(options)` may pick, else the first option."""
        for _ in range(50):
            options = self.legal(s)
            if not (s.selection or s.bag or any(a['kind'] == 'resolve_action' for a in options)):
                return s
            choice = prefer(options) if prefer else None
            s = self.e.step(s, choice or options[0])
        self.fail('drain did not settle')

    def end_turn(self, s):
        return self.pick(s, kind='end')

    def targets(self, s, kind):
        return sorted(a['target'] for a in self.legal(s) if a['kind'] == kind and a.get('target') is not None)

    def deck(self, n=4):
        return [[self.DISTRACT] * n, [self.DISTRACT] * n]

    # fillers (all vanilla unless noted)
    @property
    def FRED(self):      # Donald Duck - Nephew Fred: 1-cost 2/2/1
        return self.C('Donald Duck - Nephew Fred')

    @property
    def RAVEN(self):     # Diablo - Watchful Raven: 2-cost 3/3/2
        return self.C('Diablo - Watchful Raven')

    @property
    def GOGO(self):      # Go Go Tomago - Working Late: 3-cost 2/6/1 Super
        return self.C('Go Go Tomago - Working Late')

    @property
    def DISTRACT(self):  # Distract: an action card
        return self.C('Distract')

    @property
    def WARD(self):      # Aladdin - Prince Ali has Ward
        return self.C('Aladdin - Prince Ali')

    @property
    def EVASIVE(self):   # Jasper - Dodgy Boater: Evasive only
        return self.C('Jasper - Dodgy Boater')

    # ---- card data -------------------------------------------------------------------------
    def test_printed_data_matches_engine_catalog_for_every_batch_card(self):
        with open(LAB / 'engine-rs/data/cards.json') as f:
            printed = {c['full_name']: c for c in json.load(f)['cards']}
        for label in BATCH:
            with self.subTest(card=label):
                p, d = printed[label], self.e.cards[self.C(label)]
                self.assertEqual((d['cost'], d['inkable'], d['type'], d['colors']), (p['cost'], p['inkable'], p['type'], p['colors']))
                self.assertEqual(d['classifications'], p['subtypes'])
                self.assertEqual(d['song'], 'Song' in p['subtypes'])
                if p['type'] == 'Character':
                    self.assertEqual((d['strength'], d['willpower'], d['lore']), (p['strength'], p['willpower'], p['lore']))
                if p['type'] == 'Location':
                    self.assertEqual((d['willpower'], d['lore'], d['move_cost']), (p['willpower'], p['lore'], p['move_cost']))
                printed_keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(d['keywords'], printed_keywords)

    def test_rust_export_carries_the_same_programs_as_the_python_catalog(self):
        with open(LAB / 'engine-rs/data/executable.min.json') as f:
            rust = {c['label']: c for c in json.load(f)['cards']}
        strip = lambda rows: [{k: v for k, v in r.items() if k not in ('source_text', 'ontology_effect')} for r in rows]
        for label in BATCH:
            with self.subTest(card=label):
                d, r = self.e.cards[self.C(label)], rust[label]
                self.assertEqual((strip(d['effects']), strip(d['statics']), d['keywords'], d['type']),
                                 (r['effects'], r['statics'], r['keywords'], r['type']))

    def test_vanilla_and_keyword_only_cards_have_no_other_abilities(self):
        expected = {'Isabela Madrigal - Kind Cultivator': {}, 'Inspector Tezuka - Resolute Officer': {'Bodyguard': 1},
                    'Jasper - Dodgy Boater': {'Evasive': 1}, 'Jock - Enjoying the Sights': {'Evasive': 1},
                    'Jebidiah Farnsworth - Cookie': {'Evasive': 1, 'Reckless': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics'], d['keywords']), ([], [], keywords))

    # ---- Infra-Pink Ultra Scan Specs -----------------------------------------------------------
    def test_infra_pink_detecting_evidence_draws_then_chooses_a_discard(self):
        # 6.1.2: "draw a card, then choose and discard a card" in order; with an empty deck the discard still happens.
        specs = self.C('Infra-Pink Ultra Scan Specs')
        s = self.scen(hands=[[specs, self.DISTRACT], []], decks=[[self.RAVEN, self.FRED], []], ink=(1, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        self.assertEqual(sorted(tuple(a['indices']) for a in self.legal(s)), [(0,), (1,)])   # chosen from Distract + drawn Raven
        s = self.pick(s, kind='discard_choice', indices=[1])
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)), (['Distract'], ['Diablo - Watchful Raven']))
        s = self.scen(hands=[[specs, self.DISTRACT], []], decks=[[], []], ink=(1, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], ['Distract']))

    def test_infra_pink_follow_the_clues_banish_cost_gives_chosen_character_alert_this_turn(self):
        # Cost "Banish this item" (no exert, usable the turn it is played, 6.3); Alert (8.2.1) ignores Evasive's limiter;
        # Ward (8.15.1) can't be chosen by an opponent; "this turn" (6.1.13.4).
        s = self.scen(boards=[[self.C('Infra-Pink Ultra Scan Specs'), self.FRED],
                              [{'card': self.EVASIVE, 'ready': False}, self.WARD]], decks=self.deck())
        self.assertFalse(self.has(s, kind='challenge'))
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Infra-Pink Ultra Scan Specs'])
        self.assertEqual(self.targets(s, 'resolve_action'), [2, 3])            # any character, not the Ward one
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(self.kw(s, 2), {'Alert': 1})
        self.assertTrue(self.has(s, kind='challenge', source=2, target=3))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2), {})

    # ---- Ingenious Device ------------------------------------------------------------------------
    def test_ingenious_device_surprise_package_needs_exert_and_2_ink(self):
        # 1.5.3 / 6.1.5: the 2 ink must be paid in full; ⟳ needs a ready item.
        device = self.C('Ingenious Device')
        for ink, ready, offered in [(1, True, False), (2, False, False), (2, True, True)]:
            with self.subTest(ink=ink, ready=ready):
                s = self.scen(boards=[[{'card': device, 'ready': ready}, self.FRED], []], decks=self.deck(), ink=(ink, 0))
                self.assertEqual(self.has(s, kind='activate', source=1), offered)

    def test_ingenious_device_draw_discard_then_time_grows_short_deals_3_to_chosen_character_or_location(self):
        # The banish cost triggers "During your turn, when this item is banished" (6.1.13.1); the activated effect resolves
        # first (4.4.4), then the trigger: chosen character or location; Resist +1 reduces it (8.8.1).
        baloo, loc = self.C('Baloo - Freight Pilot'), self.C('Zootopia - Tundratown')
        s = self.scen(boards=[[self.C('Ingenious Device'), self.FRED], [baloo, loc]],
                      decks=[[self.RAVEN, self.DISTRACT], []], ink=(2, 0))
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(len(s.bag), 1)
        s = self.pick(s, kind='resolve_action')
        s = self.pick(s, kind='discard_choice', indices=[0])
        self.assertEqual(self.labels(s.players[0].discard), ['Ingenious Device', 'Diablo - Watchful Raven'])
        self.assertEqual(self.targets(s, 'resolve'), [2, 3, 4])                 # Fred, Baloo and the location
        s = self.pick(s, kind='resolve', target=3)
        self.assertEqual(self.card(s, 3).damage, 2)

    def test_ingenious_device_time_grows_short_not_on_opponents_turn(self):
        # 6.1.13.1 "During your turn": banished by the opponent (Make the Potion) on their turn -> no trigger.
        s = self.scen(hands=[[], [self.C('Make the Potion')]], boards=[[self.C('Ingenious Device'), self.FRED], [self.RAVEN]],
                      decks=self.deck(), ink=(0, 2))
        s = self.pick(self.end_turn(s), kind='play', index=0)
        s = self.pick(self.pick(s, kind='resolve_action'), kind='vm_branch', index=0)
        s = self.pick(s, kind='vm_target', target=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Ingenious Device'])
        self.assertEqual((s.bag, self.card(s, 2).damage, self.card(s, 3).damage), ([], 0, 0))

    # ---- Ink Amplifier ---------------------------------------------------------------------------
    def test_ink_amplifier_triggers_only_on_opponents_second_card_drawn_in_their_turn(self):
        # The Draw-step draw (3.2.3) is the first card; Inner Strength's draw is the second -> "you may" ink the top card
        # facedown and exerted; the third card drawn does not trigger.
        inner = self.C('Inner Strength')
        s = self.scen(hands=[[], [inner, inner]], boards=[[self.C('Ink Amplifier')], [self.FRED]],
                      decks=[[self.RAVEN, self.DISTRACT], [self.DISTRACT] * 4], ink=(0, 2))
        s = self.end_turn(s)
        self.assertEqual(s.bag, [])
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', target=None)
        self.assertEqual((self.labels(s.players[0].inkwell), s.players[0].ready_ink), (['Diablo - Watchful Raven'], 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)
        self.assertEqual(s.bag, [])

    def test_ink_amplifier_ignores_draws_on_your_own_turn_and_may_be_declined(self):
        amp, vine = self.C('Ink Amplifier'), self.C('Jasmine - Vine Expert')
        s = self.scen(hands=[[vine], []], boards=[[amp], []], decks=self.deck(), ink=(4, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')    # opponent draws during MY turn
        self.assertEqual((len(s.players[1].hand), s.bag), (1, []))
        s = self.scen(hands=[[], [vine]], boards=[[amp], []], decks=self.deck(), ink=(0, 4))
        s = self.pick(self.pick(self.end_turn(s), kind='play', index=0), kind='resolve')
        s = self.pick(s, kind='resolve', skip=True)
        self.assertEqual((s.players[0].inkwell, len(s.players[0].deck)), ([], 3))

    # ---- Ink Explosion ---------------------------------------------------------------------------
    def test_ink_explosion_deals_4_to_chosen_character_and_gets_1_ink_drop(self):
        # Not inkable, cost 4 (1.5.3); "chosen character" any side except Ward (8.15.1); then 1 ink drop.
        explosion = self.C('Ink Explosion')
        s = self.scen(hands=[[explosion], []], boards=[[self.FRED], [self.GOGO, self.WARD]], decks=self.deck(), ink=(3, 0))
        self.assertFalse(self.has(s, kind='play') or self.has(s, kind='ink'))
        s = self.scen(hands=[[explosion], []], boards=[[self.FRED], [self.GOGO, self.WARD]], decks=self.deck(), ink=(4, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2])
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual((self.card(s, 2).damage, s.players[0].ink_drops), (4, 1))

    def test_ink_explosion_still_gets_the_drop_without_a_legal_target(self):
        # 6.1.2 / 1.7.7: the damage can't happen, the next sentence still does.
        s = self.scen(hands=[[self.C('Ink Explosion')], []], boards=[[], [self.WARD]], decks=self.deck(), ink=(4, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual((self.card(s, 1).damage, s.players[0].ink_drops), (0, 1))

    # ---- Inkcaster Skates ------------------------------------------------------------------------
    def test_inkcaster_skates_gets_a_drop_only_if_a_character_quested_this_turn(self):
        # "⟳ — If a character quested this turn, get 1 ink drop": the cost can always be paid, the "if" is checked as it
        # resolves; a quest on an earlier turn doesn't count.
        skates = self.C('Inkcaster Skates')
        s = self.scen(boards=[[skates, self.FRED], [self.RAVEN]], decks=self.deck())
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual((s.players[0].ink_drops, self.card(s, 1).ready), (0, False))
        s = self.scen(boards=[[skates, self.FRED], [self.RAVEN]], decks=self.deck())
        s = self.pick(s, kind='quest', source=2)
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.scen(boards=[[skates, self.FRED], [self.RAVEN]], decks=self.deck())
        s = self.end_turn(self.pick(self.end_turn(s), kind='quest', source=3))
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual(s.players[0].ink_drops, 0)

    # ---- Inkrunner ---------------------------------------------------------------------------------
    def test_inkrunner_preflight_check_draws_and_ready_to_ride_gives_alert_for_exert_and_1_ink(self):
        runner = self.C('Inkrunner')
        s = self.scen(hands=[[runner], []], boards=[[self.FRED], [{'card': self.EVASIVE, 'ready': False}]],
                      decks=[[self.RAVEN], [self.DISTRACT]], ink=(2, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        self.assertEqual(self.labels(s.players[0].hand), ['Diablo - Watchful Raven'])
        self.assertFalse(self.has(s, kind='activate'))                      # 0 ink left: 1.5.3
        s = self.scen(boards=[[runner, self.FRED], [{'card': self.EVASIVE, 'ready': False}]], decks=self.deck(), ink=(1, 0))
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.targets(s, 'resolve_action'), [2, 3])
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual((self.card(s, 1).ready, s.players[0].ready_ink, self.kw(s, 2)), (False, 0, {'Alert': 1}))
        self.assertTrue(self.has(s, kind='challenge', source=2, target=3))
        self.assertEqual(self.kw(self.end_turn(s), 2), {})

    # ---- Inner Strength ----------------------------------------------------------------------------
    def test_inner_strength_gives_plus_1_strength_this_turn_and_draws(self):
        s = self.scen(hands=[[self.C('Inner Strength')], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], decks=self.deck(), ink=(1, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2])
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual((self.stat(s, 2, 'strength'), self.labels(s.players[0].hand)), (4, ['Distract']))
        self.assertEqual(self.stat(self.end_turn(s), 2, 'strength'), 3)

    # ---- Inscrutable Map -----------------------------------------------------------------------------
    def test_inscrutable_map_gives_chosen_opposing_character_minus_1_lore_until_start_of_your_next_turn(self):
        # 6.1.13.3 "until the start of your next turn"; opposing only; Ward excluded; cost ⟳ + 1 ink paid in full.
        map_ = self.C('Inscrutable Map')
        s = self.scen(boards=[[map_, self.FRED], [self.RAVEN]], decks=self.deck(), ink=(0, 0))
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scen(boards=[[map_, self.FRED], [self.RAVEN, self.WARD]], decks=self.deck(), ink=(1, 0))
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.targets(s, 'resolve_action'), [3])
        s = self.end_turn(self.pick(s, kind='resolve_action', target=3))
        s = self.pick(s, kind='quest', source=3)
        self.assertEqual(s.players[1].lore, 1)
        self.assertEqual(self.stat(self.end_turn(s), 3, 'lore'), 2)

    # ---- Institute of Technology - Honey Lemon's Lab ------------------------------------------------
    def lab_board(self):
        lab, dw, mri = self.C("Institute of Technology - Honey Lemon's Lab"), self.C('Darkwing Duck - Crime Fighter'), self.C('Mr. Incredible - Bob Parr')
        return [[lab, {'card': dw, 'location': 1, 'dry': True}, {'card': mri, 'location': 1, 'dry': True},
                 {'card': self.FRED, 'location': 1, 'dry': True}, {'card': mri, 'dry': True},
                 self.C('Infra-Pink Ultra Scan Specs')], [self.RAVEN]]

    def test_honey_lemons_lab_super_questing_here_returns_an_item_once_per_turn(self):
        # Only a Super character at this location triggers it; "an item card"; "Once during your turn" (6.1.13.2: the
        # second trigger goes in the bag and resolves with no effect).
        s = self.scen(boards=self.lab_board(), decks=self.deck(),
                      discards=[[self.C('Inkrunner'), self.FRED, self.C('Ingenious Device')], []])
        s = self.pick(s, kind='quest', source=4)                           # Fred at the lab: not Super
        s = self.pick(s, kind='quest', source=5)                           # Super, but not here
        self.assertEqual(s.bag, [])
        s = self.pick(self.pick(s, kind='quest', source=2), kind='resolve')
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 2])     # item cards only
        s = self.pick(s, kind='vm_recover', index=2)
        self.assertEqual(self.labels(s.players[0].hand), ['Ingenious Device'])
        s = self.pick(s, kind='quest', source=3)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])

    def test_honey_lemons_lab_use_with_no_item_to_return_does_not_spend_the_once(self):
        # 6.1.1 / 6.1.13.2 (fix B1): with no item in the discard it resolves with no effect, so it isn't used up.
        s = self.scen(boards=self.lab_board(), decks=self.deck(), discards=[[self.FRED], []])
        s = self.drain(self.pick(s, kind='quest', source=2))
        self.assertEqual(s.players[0].hand, [])
        s = self.pick(self.pick(s, kind='activate', source=6), kind='resolve_action', target=2)   # Specs to the discard
        s = self.pick(self.pick(s, kind='quest', source=3), kind='resolve')
        s = self.pick(s, kind='vm_recover', index=1)
        self.assertEqual(self.labels(s.players[0].hand), ['Infra-Pink Ultra Scan Specs'])

    # ---- Intense Research ------------------------------------------------------------------------------
    def test_intense_research_looks_at_2_puts_one_in_hand_and_the_other_on_the_bottom(self):
        deck = [self.FRED, self.RAVEN, self.DISTRACT, self.GOGO]
        s = self.scen(hands=[[self.C('Intense Research')], []], decks=[deck, []], ink=(2, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.legal(s) if a['kind'] == 'vm_reveal_take'), [0, 1])   # one is mandatory
        s = self.drain(self.pick(s, kind='vm_reveal_take', index=1))
        self.assertEqual(self.labels(s.players[0].hand), ['Diablo - Watchful Raven'])
        self.assertEqual(self.labels(s.players[0].deck), ['Distract', 'Go Go Tomago - Working Late', 'Donald Duck - Nephew Fred'])

    def test_intense_research_paid_with_an_ink_drop_looks_at_5(self):
        # "If you removed an ink drop to play this action, look at the top 5 cards of your deck instead"; the rest go to
        # the bottom in an order the player picks ("in any order").
        deck = [self.FRED, self.RAVEN, self.DISTRACT, self.EVASIVE, self.GOGO, self.WARD, self.FRED]
        s = self.scen(hands=[[self.C('Intense Research')], []], decks=[deck, []], ink=(2, 0))
        s.players[0].ink_drops = 1
        s = self.e.step(s, {'kind': 'play', 'index': 0, 'exerted': False, 'drops': 1})
        s = self.pick(s, kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 1, 2, 3, 4])
        s = self.pick(s, kind='vm_reveal_take', index=4)
        self.assertEqual(len([a for a in self.legal(s) if a['kind'] == 'vm_reveal_order']), 4)
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Go Go Tomago - Working Late'])
        self.assertEqual(self.labels(s.players[0].deck[:2]), ['Aladdin - Prince Ali', 'Donald Duck - Nephew Fred'])

    # ---- Intimidation Tactics ----------------------------------------------------------------------------
    def test_intimidation_tactics_banishes_chosen_character_with_2_strength_or_less(self):
        # "2 ¤ or less" includes 2; current strength counts; Ward (8.15.1) excluded; own characters are legal choices.
        tactics = self.C('Intimidation Tactics')
        s = self.scen(hands=[[tactics], []], boards=[[self.FRED], [self.RAVEN, self.GOGO, self.WARD]], decks=self.deck(), ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 3])
        s = self.pick(s, kind='resolve_action', target=3)
        self.assertEqual(self.labels(s.players[1].discard), ['Go Go Tomago - Working Late'])
        s = self.scen(hands=[[self.C('Inner Strength'), tactics], []], boards=[[self.FRED], [self.RAVEN]], decks=self.deck(), ink=(3, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1)    # Fred now 3 strength
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'no_target': True}])

    # ---- Isabela Madrigal - Perfectly in Control (SELF-CARE only; FEEL BETTER has a Python error) ---------
    def test_perfectly_in_control_self_care_may_remove_all_damage_at_end_of_your_turn(self):
        pic = self.C('Isabela Madrigal - Perfectly in Control')
        s = self.end_turn(self.scen(boards=[[{'card': pic, 'damage': 3}], []], decks=self.deck()))
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        self.assertEqual(self.card(self.pick(s, kind='resolve', target=1, amount=3), 1).damage, 0)
        self.assertEqual(self.card(self.pick(s, kind='resolve', skip=True), 1).damage, 3)

    # ---- Isabela Madrigal - Such a Lovely Voice ------------------------------------------------------------
    def test_such_a_lovely_voice_new_motif_needs_damage_removed_from_your_character_this_turn(self):
        # "if you removed 1 or more damage from one of your characters this turn" (6.2.4, checked as it resolves).
        voice, heir = self.C('Isabela Madrigal - Such a Lovely Voice'), self.C('Jasmine - Heir of Agrabah')
        for amount, lore in [(1, 1), (0, 0)]:
            with self.subTest(removed=amount):
                s = self.scen(hands=[[heir, voice], []], boards=[[{'card': self.RAVEN, 'damage': 2}], []], decks=self.deck(), ink=(4, 0))
                s = self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=1, amount=amount)
                s = self.drain(self.pick(s, kind='play', index=0))
                self.assertEqual(s.players[0].lore, lore)
        s = self.scen(hands=[[voice], []], boards=[[{'card': self.RAVEN, 'damage': 2}], []], decks=self.deck(), ink=(3, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(s.players[0].lore, 0)

    # ---- Isis Vanderchill - Ice Queen of St. Canard -----------------------------------------------------------
    def test_isis_chill_out_exerts_chosen_opposing_character(self):
        isis = self.C('Isis Vanderchill - Ice Queen of St. Canard')
        s = self.scen(hands=[[isis], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], decks=self.deck(), ink=(4, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': 2}])   # mandatory, opposing, not Ward
        s = self.pick(s, kind='resolve', target=2)
        self.assertFalse(self.card(s, 2).ready)
        s = self.scen(hands=[[isis], []], boards=[[], [self.WARD]], decks=self.deck(), ink=(4, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertTrue(self.card(s, 1).ready)

    # ---- It's Gonna Be Great! ------------------------------------------------------------------------------------
    def test_its_gonna_be_great_readies_chosen_character_that_cant_quest_this_turn(self):
        # Song (cost 2): a cost-2 character can sing it, a cost-1 one can't (5.4 / 8.11 by cost); the second sentence
        # applies even to an already ready character (6.1.2); "for the rest of this turn".
        song = self.C("It's Gonna Be Great!")
        s = self.scen(hands=[[song], []], boards=[[self.RAVEN, self.FRED], [{'card': self.FRED, 'ready': False}]], decks=self.deck())
        self.assertEqual([a['source'] for a in self.legal(s) if a['kind'] == 'sing'], [1])
        s = self.pick(s, kind='sing', source=1)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2, 3])
        s = self.pick(s, kind='resolve_action', target=1)                   # the singer readies
        self.assertTrue(self.card(s, 1).ready)
        self.assertFalse(self.has(s, kind='quest', source=1))
        self.assertTrue(self.has(s, kind='challenge', source=1, target=3))
        self.assertTrue(self.has(self.end_turn(self.end_turn(s)), kind='quest', source=1))
        s = self.scen(hands=[[song], []], boards=[[self.RAVEN, self.FRED], []], decks=self.deck(), ink=(2, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)   # Fred was already ready
        self.assertFalse(self.has(s, kind='quest', source=2))

    # ---- Jack-Jack Parr - Incredible Potential --------------------------------------------------------------------
    def test_jack_jack_weird_things_branch_on_the_milled_card_type(self):
        # Start of turn (3.2.1.x) is before the Draw step: the milled card is the top card, then the draw happens.
        jj = self.C('Jack-Jack Parr - Incredible Potential')
        cases = [(self.RAVEN, (6, 1)), (self.DISTRACT, (4, 3)), (self.C('Inkrunner'), (4, 3))]
        for top, (strength, lore) in cases:
            with self.subTest(top=self.e.cards[top]['label']):
                s = self.scen(boards=[[jj, self.FRED], [self.RAVEN]], decks=[[top, self.FRED], self.deck()[1]])
                s = self.end_turn(self.end_turn(s))
                s = self.drain(self.pick(s, kind='resolve', target=None))
                self.assertEqual((self.stat(s, 1, 'strength'), self.stat(s, 1, 'lore')), (strength, lore))
                self.assertEqual((self.labels(s.players[0].discard), self.labels(s.players[0].hand)),
                                 ([self.e.cards[top]['label']], ['Donald Duck - Nephew Fred']))
        s = self.scen(boards=[[jj, self.FRED], [self.RAVEN, self.WARD]], decks=[[self.C('Zootopia - Tundratown'), self.FRED], self.deck()[1]])
        s = self.pick(self.end_turn(self.end_turn(s)), kind='resolve', target=None)
        self.assertEqual(self.targets(s, 'vm_target'), [1, 2, 3])          # location: banish chosen character (not Ward)
        s = self.pick(s, kind='vm_target', target=3)
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'])

    def test_jack_jack_may_decline_and_does_nothing_with_an_empty_deck(self):
        jj = self.C('Jack-Jack Parr - Incredible Potential')
        s = self.scen(boards=[[jj], []], decks=[[self.RAVEN, self.FRED], self.deck()[1]])
        s = self.pick(self.end_turn(self.end_turn(s)), kind='resolve', skip=True)
        self.assertEqual((s.players[0].discard, self.stat(s, 1, 'strength')), ([], 4))
        # Empty deck at the start of the turn: the opponent's Jasmine - Vine Expert draws p0's last card on their turn.
        s = self.scen(hands=[[], [self.C('Jasmine - Vine Expert')]], boards=[[jj], []], decks=[[self.FRED], self.deck()[1]], ink=(0, 4))
        s = self.pick(self.pick(self.end_turn(s), kind='play', index=0), kind='resolve')
        self.assertEqual(s.players[0].deck, [])
        s = self.drain(self.end_turn(s))
        self.assertEqual((s.players[0].discard, self.stat(s, 1, 'strength'), self.stat(s, 1, 'lore')), ([], 4, 1))

    # ---- Jafar ---------------------------------------------------------------------------------------------------
    def test_jafar_keeper_of_secrets_gets_plus_1_strength_per_card_in_your_hand(self):
        kos = self.C('Jafar - Keeper of Secrets')
        s = self.scen(hands=[[self.DISTRACT] * 3, [self.DISTRACT] * 5], boards=[[kos], [kos]], decks=self.deck())
        self.assertEqual((self.stat(s, 1, 'strength'), self.stat(s, 2, 'strength')), (3, 5))

    def test_jafar_lamp_thief_puts_one_of_top_2_on_top_and_the_other_on_the_bottom(self):
        s = self.scen(hands=[[self.C('Jafar - Lamp Thief')], []], decks=[[self.FRED, self.RAVEN, self.DISTRACT, self.GOGO], []], ink=(3, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        s = self.pick(s, kind='vm_look_finish')
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 1])
        s = self.drain(self.pick(s, kind='vm_look_top', index=1))
        self.assertEqual(self.labels(s.players[0].deck),
                         ['Diablo - Watchful Raven', 'Distract', 'Go Go Tomago - Working Late', 'Donald Duck - Nephew Fred'])

    def test_royal_vizier_and_fearless_princess_have_evasive_only_during_your_turn(self):
        # 6.1.13.1 (During; Triton - Young Prince example), 8.6.1 Evasive.
        vizier, jasmine = self.C('Jafar - Royal Vizier'), self.C('Jasmine - Fearless Princess')
        s = self.scen(boards=[[vizier, jasmine], [{'card': self.EVASIVE, 'ready': False}, self.RAVEN]], decks=self.deck())
        self.assertEqual((self.kw(s, 1), self.kw(s, 2)), ({'Evasive': 1}, {'Evasive': 1}))
        self.assertEqual([(a['source'], a['target']) for a in self.legal(s) if a['kind'] == 'challenge'], [(1, 3), (2, 3)])
        s = self.scen(boards=[[{'card': vizier, 'ready': False}, {'card': jasmine, 'ready': False}], [self.RAVEN]], decks=self.deck())
        s = self.end_turn(s)
        self.assertEqual((self.kw(s, 1), self.kw(s, 2)), ({}, {}))
        self.assertTrue(self.has(s, kind='challenge', source=3, target=1))
        self.assertTrue(self.has(s, kind='challenge', source=3, target=2))

    # ---- Jasmine ---------------------------------------------------------------------------------------------------
    def test_fearless_princess_nows_my_chance_discard_cost_gives_challenger_3_this_turn(self):
        # 4.4 / 1.5.3: the discard is the cost (not offered with an empty hand); no ⟳, so usable while drying;
        # Challenger +N stacks (8.5.1); "this turn".
        jasmine = self.C('Jasmine - Fearless Princess')
        self.assertFalse(self.has(self.scen(boards=[[jasmine], []], decks=self.deck()), kind='activate'))
        s = self.scen(hands=[[self.DISTRACT, self.FRED], []], boards=[[{'card': jasmine, 'dry': False}], []], decks=self.deck())
        self.assertEqual(sorted(a['extra_costs'][0]['values'][0] for a in self.legal(s) if a['kind'] == 'activate'), [0, 1])
        s = self.drain(self.pick(s, kind='activate', source=1))
        self.assertEqual((self.labels(s.players[0].discard), self.kw(s, 1).get('Challenger')), (['Distract'], 3))
        s = self.drain(self.pick(s, kind='activate', source=1))
        self.assertEqual(self.kw(s, 1).get('Challenger'), 6)
        self.assertNotIn('Challenger', self.kw(self.end_turn(s), 1))

    def test_heir_of_agrabah_removes_up_to_1_damage_from_chosen_character_of_yours(self):
        # "chosen character of yours" (own side, herself included); "up to" includes 0 (6.1.3).
        s = self.scen(hands=[[self.C('Jasmine - Heir of Agrabah')], []],
                      boards=[[{'card': self.RAVEN, 'damage': 2}], [{'card': self.FRED, 'damage': 1}]], decks=self.deck(), ink=(1, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(sorted((a['target'], a['amount']) for a in self.legal(s)), [(1, 0), (1, 1), (3, 0)])
        s = self.pick(s, kind='resolve', target=1, amount=1)
        self.assertEqual((self.card(s, 1).damage, self.card(s, 2).damage), (1, 1))

    def test_soothing_princess_uplifting_aura_removes_up_to_3_from_each_of_yours_if_a_card_is_under_her(self):
        soothing = self.C('Jasmine - Soothing Princess')
        s = self.scen(boards=[[{'card': soothing, 'dry': True, 'under': [{'card': self.FRED, 'faceup': False}]},
                               {'card': self.GOGO, 'damage': 5}, {'card': self.FRED, 'damage': 1}],
                              [{'card': self.RAVEN, 'damage': 1}]], decks=self.deck())
        s = self.pick(self.pick(s, kind='quest', source=1), kind='resolve')
        maxima = []
        while s.selection:
            amounts = [a['amount'] for a in self.legal(s)]
            maxima.append(max(amounts))
            s = self.pick(s, kind='vm_heal_amount', amount=max(amounts))
        self.assertEqual(maxima, [0, 3, 1])                                # each of yours, at most 3, "up to"
        self.assertEqual((self.card(s, 2).damage, self.card(s, 3).damage, self.card(s, 4).damage), (2, 0, 1))
        s = self.scen(boards=[[{'card': soothing, 'dry': True}, {'card': self.GOGO, 'damage': 2}], []], decks=self.deck())
        s = self.drain(self.pick(s, kind='quest', source=1))
        self.assertEqual(self.card(s, 2).damage, 2)                        # no card under her: the "if" is false

    def test_vine_expert_each_player_draws_and_an_empty_deck_is_not_a_loss(self):
        # 1.8.1.2: a player loses only when their own turn ends with an empty deck.
        vine = self.C('Jasmine - Vine Expert')
        s = self.scen(hands=[[vine], []], decks=[[self.FRED, self.RAVEN], [self.DISTRACT]], ink=(4, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[1].hand)), (['Donald Duck - Nephew Fred'], ['Distract']))
        s = self.scen(hands=[[vine], []], decks=[[self.FRED], []], ink=(4, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        self.assertEqual((len(s.players[0].hand), s.players[1].hand, s.winner), (1, [], None))

    # ---- Jessie - Lively Cowgirl ------------------------------------------------------------------------------------
    def test_jessie_part_of_a_family_may_draw_with_2_other_toys_of_yours(self):
        jessie, buzz, woody = self.C('Jessie - Lively Cowgirl'), self.C('Buzz Lightyear - Space Ranger'), self.C('Woody - Waiting for a Friend')
        s = self.pick(self.scen(boards=[[jessie, buzz, woody], []], decks=self.deck()), kind='quest', source=1)
        self.assertEqual(len(self.pick(s, kind='resolve', target=None).players[0].hand), 1)
        self.assertEqual(len(self.pick(s, kind='resolve', skip=True).players[0].hand), 0)
        for own, opp in [([buzz], [woody, buzz]), ([buzz, self.FRED], [])]:
            s = self.pick(self.scen(boards=[[jessie] + own, opp], decks=self.deck()), kind='quest', source=1)
            self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_jessie_yodel_when_you_pay_2_or_less_chosen_opposing_character_gets_minus_1_until_your_next_turn(self):
        # Pins only the rules-following cases (paying 2: yes; paying 3: no; the opponent's plays: no). Her own play at a
        # discount was a known Python error (data/audit-notes/14.json), fixed since lab 490d911 (A31; pinned by
        # rules_tests/test_port_a31.py), and is not pinned here.
        jessie = self.C('Jessie - Lively Cowgirl')
        s = self.scen(hands=[[self.RAVEN, self.GOGO], []], boards=[[jessie], [self.FRED, self.WARD]], decks=self.deck(), ink=(5, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': 2}])   # mandatory, opposing, not Ward
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.stat(s, 2, 'strength'), 1)
        s = self.pick(s, kind='play', index=0)                             # Go Go Tomago: paid 3
        self.assertEqual(s.bag, [])
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 2, 'strength'), 1)
        self.assertEqual(self.stat(self.end_turn(s), 2, 'strength'), 2)
        s = self.scen(hands=[[], [self.RAVEN]], boards=[[jessie], [self.FRED]], decks=self.deck(), ink=(0, 2))
        self.assertEqual(self.pick(self.end_turn(s), kind='play', index=0).bag, [])

    # ---- Jetsam - Opportunistic Eel ----------------------------------------------------------------------------------
    def test_jetsam_deals_3_damage_to_chosen_opposing_damaged_character(self):
        jetsam = self.C('Jetsam - Opportunistic Eel')
        s = self.scen(hands=[[jetsam], []],
                      boards=[[{'card': self.RAVEN, 'damage': 1}],
                              [{'card': self.FRED, 'damage': 1}, self.RAVEN, {'card': self.WARD, 'damage': 1}, {'card': self.GOGO, 'damage': 2}]],
                      decks=self.deck(), ink=(7, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [2, 5])
        self.assertEqual(self.card(self.pick(s, kind='resolve', target=5), 5).damage, 5)
        s = self.scen(hands=[[jetsam], []], boards=[[{'card': self.RAVEN, 'damage': 1}], [self.RAVEN]], decks=self.deck(), ink=(7, 0))
        self.assertEqual(self.legal(self.pick(s, kind='play', index=0)), [{'kind': 'resolve', 'index': 0, 'no_target': True}])

    # ---- Jiminy Cricket - Ghost of Christmas Past ---------------------------------------------------------------------
    def test_jiminy_look_into_your_past_after_boost_may_ink_a_discard_card_exerted(self):
        # Boost 2 (8.4.1) needs 2 ink; putting a card under him triggers "you may put a card from your discard into your
        # inkwell facedown and exerted" (any card; the inkable symbol is not required by the text).
        jiminy = self.C('Jiminy Cricket - Ghost of Christmas Past')
        self.assertFalse(self.has(self.scen(boards=[[jiminy], []], decks=self.deck(), ink=(1, 0)), kind='boost'))
        s = self.scen(boards=[[jiminy], []], decks=self.deck(), ink=(2, 0), discards=[[self.DISTRACT, self.RAVEN], []])
        s = self.pick(s, kind='boost', source=1)
        self.assertEqual(len(self.card(s, 1).under), 1)
        self.assertEqual(len(self.pick(s, kind='resolve', skip=True).players[0].inkwell), 2)
        s = self.pick(self.pick(s, kind='resolve', target=None), kind='vm_zone_pick', index=1)
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink, self.labels(s.players[0].discard)), (3, 0, ['Distract']))
        s = self.scen(boards=[[jiminy], []], decks=self.deck(), ink=(2, 0))
        s = self.drain(self.pick(self.pick(s, kind='boost', source=1), kind='resolve', target=None))
        self.assertEqual(len(s.players[0].inkwell), 2)

    # ---- Jingle Joe - Sid's Toy ---------------------------------------------------------------------------------------
    def test_jingle_joe_other_toy_banished_on_your_turn_gives_chosen_character_of_yours_evasive(self):
        # 6.1.13.1 During; "chosen character of yours" (mandatory, himself included); 6.1.13.3 until the start of your next turn.
        joe, woody = self.C("Jingle Joe - Sid's Toy"), self.C('Woody - Waiting for a Friend')
        s = self.scen(boards=[[joe, woody, self.FRED], [{'card': self.RAVEN, 'ready': False}, self.RAVEN]], decks=self.deck())
        s = self.pick(s, kind='challenge', source=2, target=4)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': 1}, {'kind': 'resolve', 'index': 0, 'target': 3}])
        s = self.end_turn(self.pick(s, kind='resolve', target=3))
        self.assertEqual(self.kw(s, 3), {'Evasive': 1})
        self.assertEqual(self.kw(self.end_turn(s), 3), {})

    def test_jingle_joe_ignores_opponents_turn_non_toys_himself_and_opposing_toys(self):
        joe, woody = self.C("Jingle Joe - Sid's Toy"), self.C('Woody - Waiting for a Friend')
        s = self.pick(self.scen(boards=[[joe, self.FRED], [{'card': self.RAVEN, 'ready': False}]], decks=self.deck()),
                      kind='challenge', source=2, target=3)
        self.assertEqual(s.bag, [])                                        # not a Toy
        s = self.pick(self.end_turn(self.scen(boards=[[joe, {'card': woody, 'ready': False}], [self.RAVEN]], decks=self.deck())),
                      kind='challenge', source=3, target=2)
        self.assertEqual((s.bag, self.labels(s.players[0].discard)), ([], ['Woody - Waiting for a Friend']))   # opponent's turn
        s = self.pick(self.scen(boards=[[joe, woody], [{'card': self.RAVEN, 'ready': False}]], decks=self.deck()),
                      kind='challenge', source=1, target=3)
        self.assertEqual(s.bag, [])                                        # "other"
        s = self.pick(self.scen(boards=[[joe, self.RAVEN], [{'card': woody, 'ready': False}]], decks=self.deck()),
                      kind='challenge', source=2, target=3)
        self.assertEqual(s.bag, [])                                        # "your"


if __name__ == '__main__':
    unittest.main()
