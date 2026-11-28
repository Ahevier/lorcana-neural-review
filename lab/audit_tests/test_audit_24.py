"""Batch 24 card audit (Pete - Created by the Vine .. Pongo - Determined Father).

Each test names the Core card and the official rule it pins, and drives the lab's Python engine
through Engine.scenario. Rule numbers refer to references/rules-2026-10.txt. Only
behaviour that follows the printed text and the rules is pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_24

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest
from pathlib import Path

from audit_tests import BATCHES, LAB
import engine as engine_module
from engine import Engine
from rules_catalog import load_catalog

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
EXECUTABLE_JSON = LAB / 'engine-rs/data/executable.min.json'
BATCH_FILE = BATCHES / '24.txt'
_ENGINE = None


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit24(unittest.TestCase):
    """Helpers first, then one section per card."""

    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
        cls.ids = {}
        for cid, card in cls.e.cards.items():
            cls.ids.setdefault(card['label'], cid)

    # ---- fixtures --------------------------------------------------------------------------
    def C(self, label):
        return self.ids[label]

    @property
    def GEESE(self):     # Abigail & Amelia - Gossiping Geese: vanilla 2-cost 2/2, lore 2
        return self.C('Abigail & Amelia - Gossiping Geese')

    @property
    def ABUELITA(self):  # Abuelita - Loving Grandmother: vanilla 3-cost 3/3, lore 2
        return self.C('Abuelita - Loving Grandmother')

    @property
    def BIG(self):       # Abigail Callaghan - Seasoned Test Pilot: vanilla 5-cost 7/6, lore 1
        return self.C('Abigail Callaghan - Seasoned Test Pilot')

    @property
    def FRED(self):      # Donald Duck - Nephew Fred: vanilla 1-cost 2/2, lore 1
        return self.C('Donald Duck - Nephew Fred')

    @property
    def ALI(self):       # Aladdin - Prince Ali: Ward only, 2/2
        return self.C('Aladdin - Prince Ali')

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None):
        filler = [self.GEESE] * 6
        s = self.e.scenario(hands=hands, boards=boards, decks=decks or [filler, filler], ink=ink, lore=lore)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    @staticmethod
    def exerted(cid, **more):
        return {'card': cid, 'ready': False, 'dry': True, **more}

    @staticmethod
    def damaged(cid, n, **more):
        return {'card': cid, 'dry': True, 'damage': n, **more}

    # ---- driving ---------------------------------------------------------------------------
    def legal(self, s):
        return self.e.legal_actions(s)

    def matching(self, s, **want):
        return [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]

    def has(self, s, **want):
        return bool(self.matching(s, **want))

    def pick(self, s, **want):
        """Take the first legal action whose fields match `want`."""
        matches = self.matching(s, **want)
        if not matches:
            raise AssertionError(f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def drain(self, s, chooser=None):
        """Resolve everything pending, with `chooser(options)` or the first option."""
        for _ in range(80):
            if s.winner is not None or not (s.selection or s.bag or s.pending or s.singing):
                return s
            options = self.legal(s)
            s = self.e.step(s, chooser(options) if chooser else options[0])
        self.fail('did not settle')

    def end_turn(self, s):
        return self.drain(self.pick(s, kind='end'))

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def uid(self, s, seat, label):
        return next(b.uid for b in s.players[seat].board if self.e.cards[b.card]['label'] == label)

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def board(self, s, seat):
        return self.labels([b.card for b in s.players[seat].board])

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def strength(self, s, uid):
        return self.e.stat(self.card(s, uid), 'strength', s)

    def lore(self, s, uid):
        return self.e.stat(self.card(s, uid), 'lore', s)

    def targets(self, s):
        return sorted(a['target'] for a in self.legal(s) if a.get('target') is not None)

    def can_skip(self, s):
        return any(a.get('skip') for a in self.legal(s))

    def challenges(self, s):
        return [(a['source'], a['target']) for a in self.legal(s) if a['kind'] == 'challenge']

    # ===========================================================================================
    # Step 1: card data, both engines
    # ===========================================================================================
    def test_printed_data_matches_both_engine_catalogs_for_every_batch_card(self):
        """Cost, inkable, type, stats, move cost, classifications and keywords (with numbers) match
        the printed card in the Python catalog and in the Rust export; both engines run one program."""
        printed = {c['full_name']: c for c in json.loads(Path(CARDS_JSON).read_text())['cards']}
        rust = {c['label']: c for c in json.loads(Path(EXECUTABLE_JSON).read_text())['cards']}

        def strip(x):
            if isinstance(x, dict):
                return {k: strip(v) for k, v in x.items() if k not in ('source_text', 'ontology_effect')}
            if isinstance(x, list):
                return [strip(v) for v in x]
            return x

        batch = [line.strip() for line in BATCH_FILE.read_text().splitlines() if line.strip()]
        self.assertEqual(len(batch), 35)
        for label in batch:
            with self.subTest(card=label):
                p, c, r = printed[label], self.e.cards[self.C(label)], rust[label]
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
                self.assertEqual(r['keywords'], keywords)
                self.assertEqual(r['type'], p['type'])
                self.assertEqual(strip(c['effects']), r['effects'])
                self.assertEqual(strip(c['statics']), r['statics'])

    def test_shift_names_of_the_batch_shift_cards(self):
        """8.10.1 and 5.2.6.1: Shift onto a character with the same name; a dual-name card has three names."""
        self.assertEqual(sorted(self.e.cards[self.C('Peter Pan & Tinker Bell - Fast Friends')]['shift_names']), ['Peter Pan', 'Tinker Bell'])
        self.assertEqual(sorted(self.e.cards[self.C('Pocahontas & Meeko - Adventurous Friends')]['shift_names']), ['Meeko', 'Pocahontas'])
        self.assertEqual(self.e.cards[self.C('Piglet - Cocoa Maker')]['shift_names'], ['Piglet'])
        self.assertEqual(self.e.cards[self.C('Pluto - Determined Defender')]['shift_names'], ['Pluto'])
        self.assertEqual(self.e.cards[self.C('Pocahontas - Peacekeeper')]['shift_names'], ['Pocahontas'])

    # ===========================================================================================
    # Pete - Created by the Vine: THORNY OVERGROWTH
    # ===========================================================================================
    def test_pete_created_by_the_vine_floodborn_challenger_applies_only_while_challenging(self):
        """8.5.1 Challenger +N while challenging; 8.5.2 not while being challenged; "Your Floodborn"."""
        pete, ppv = self.C('Pete - Created by the Vine'), self.C('Peter Pan - Created by the Vine')
        s = self.scenario(boards=[[pete, ppv, self.GEESE], [self.exerted(self.ABUELITA), self.exerted(pete)]])
        self.assertEqual(self.kw(s, self.uid(s, 0, 'Pete - Created by the Vine')), {'Challenger': 1})
        self.assertEqual(self.kw(s, self.uid(s, 0, 'Peter Pan - Created by the Vine')), {'Challenger': 1})
        self.assertEqual(self.kw(s, self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')), {}, 'not Floodborn')
        ab = self.uid(s, 1, 'Abuelita - Loving Grandmother')
        after = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, 'Pete - Created by the Vine'), target=ab))
        self.assertEqual(self.card(after, ab).damage, 2, '1 printed strength + Challenger 1')
        # Being challenged: no bonus.
        s = self.scenario(boards=[[self.ABUELITA], [self.exerted(pete)]])
        ab = self.uid(s, 0, 'Abuelita - Loving Grandmother')
        after = self.drain(self.pick(s, kind='challenge', source=ab, target=self.uid(s, 1, 'Pete - Created by the Vine')))
        self.assertEqual(self.card(after, ab).damage, 1)

    def test_pete_created_by_the_vine_two_copies_stack(self):
        """8.5.1: Challenger is a +N ability, so two THORNY OVERGROWTHs give Challenger +2."""
        pete, ppv = self.C('Pete - Created by the Vine'), self.C('Peter Pan - Created by the Vine')
        s = self.scenario(boards=[[pete, pete, ppv], [self.exerted(self.BIG)]])
        big = self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        after = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, 'Peter Pan - Created by the Vine'), target=big))
        self.assertEqual(self.card(after, big).damage, 3)

    # ===========================================================================================
    # Pete - Ghost of Christmas Future: Boost 1, FOREBODING GLANCE
    # ===========================================================================================
    def test_pete_ghost_foreboding_glance_looks_at_as_many_as_cards_under_him(self):
        """FOREBODING GLANCE: look at N = cards under him, one into hand, the rest on the bottom in any order."""
        pg, crossbow, plane = self.C('Pete - Ghost of Christmas Future'), self.C('Plunger Crossbow'), self.C('Pirate Plane')
        under = [{'card': self.GEESE, 'faceup': False}] * 3
        s = self.scenario(boards=[[{'card': pg, 'dry': True, 'under': under}], []],
                          decks=[[self.BIG, crossbow, plane, self.ABUELITA, self.GEESE], [self.GEESE] * 5])
        s = self.pick(s, kind='quest', source=self.uid(s, 0, 'Pete - Ghost of Christmas Future'))
        s = self.pick(s, kind='resolve')
        self.assertEqual(len(self.matching(s, kind='vm_reveal_take')), 3, 'three cards looked at')
        self.assertFalse(self.can_skip(s), 'putting one into the hand is not optional')
        s = self.pick(s, kind='vm_reveal_take', index=1)
        self.assertEqual(self.labels(s.players[0].hand), ['Plunger Crossbow'])
        s = self.drain(s, lambda options: options[-1])  # bottom order is the player's choice
        self.assertEqual(self.labels(s.players[0].deck),
                         ['Abuelita - Loving Grandmother', 'Abigail & Amelia - Gossiping Geese', 'Pirate Plane',
                          'Abigail Callaghan - Seasoned Test Pilot'])

    def test_pete_ghost_foreboding_glance_with_nothing_under_him_looks_at_nothing(self):
        pg = self.C('Pete - Ghost of Christmas Future')
        s = self.scenario(boards=[[pg], []])
        s = self.drain(self.pick(s, kind='quest', source=self.uid(s, 0, 'Pete - Ghost of Christmas Future')))
        self.assertEqual(s.players[0].hand, [])
        self.assertEqual(len(s.players[0].deck), 6)

    def test_pete_ghost_boost_1_then_glance_looks_at_one(self):
        """8.4.1 Boost 1: once during your turn pay 1 to put the top card under him; then the quest looks at 1."""
        pg = self.C('Pete - Ghost of Christmas Future')
        s = self.scenario(boards=[[pg], []], ink=(1, 0), decks=[[self.BIG, self.FRED, self.ABUELITA], [self.GEESE] * 5])
        pete = self.uid(s, 0, 'Pete - Ghost of Christmas Future')
        s = self.drain(self.pick(s, kind='boost', source=pete))
        self.assertEqual(len(self.card(s, pete).under), 1)
        self.assertFalse(self.has(s, kind='boost'), 'once during your turn')
        s = self.pick(s, kind='quest', source=pete)
        s = self.pick(s, kind='resolve')
        self.assertEqual(len(self.matching(s, kind='vm_reveal_take')), 1)
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Donald Duck - Nephew Fred'])

    # ===========================================================================================
    # Peter Pan & Tinker Bell - Fast Friends: Shift 4, YOU CAN FLY!
    # ===========================================================================================
    def test_fast_friends_your_characters_gain_evasive(self):
        """YOU CAN FLY!: your characters (itself included) gain Evasive (8.6.1); opposing ones don't."""
        ff = self.C('Peter Pan & Tinker Bell - Fast Friends')
        s = self.scenario(boards=[[ff, self.exerted(self.GEESE)], [self.ABUELITA]])
        self.assertIn('Evasive', self.kw(s, self.uid(s, 0, 'Peter Pan & Tinker Bell - Fast Friends')))
        self.assertIn('Evasive', self.kw(s, self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertNotIn('Evasive', self.kw(s, self.uid(s, 1, 'Abuelita - Loving Grandmother')))
        s.active = 1
        self.assertEqual(self.challenges(s), [], 'a non-Evasive character cannot challenge an Evasive one')

    def test_fast_friends_shifts_onto_peter_pan_or_tinker_bell_only(self):
        """8.10.1 with 5.2.6.1: Shift 4 onto a character named Peter Pan or Tinker Bell."""
        ff = self.C('Peter Pan & Tinker Bell - Fast Friends')
        for base in ('Peter Pan - Vine Duelist', 'Tinker Bell - Curious Fairy'):
            s = self.scenario(hands=[[ff], []], boards=[[self.C(base)], []], ink=(4, 0))
            self.assertTrue(self.has(s, kind='shift'), base)
        s = self.scenario(hands=[[ff], []], boards=[[self.GEESE], []], ink=(4, 0))
        self.assertFalse(self.has(s, kind='shift'))

    # ===========================================================================================
    # Peter Pan - Created by the Vine: CLEVER TRICK
    # ===========================================================================================
    def test_peter_pan_vine_clever_trick_challenging_player_chooses_and_discards(self):
        """4.6.5 "is challenged" trigger; the challenging player chooses the card to discard."""
        ppv = self.C('Peter Pan - Created by the Vine')
        s = self.scenario(hands=[[self.GEESE, self.BIG], [self.FRED]], boards=[[self.ABUELITA], [self.exerted(ppv)]])
        s = self.pick(s, kind='challenge', source=self.uid(s, 0, 'Abuelita - Loving Grandmother'),
                      target=self.uid(s, 1, 'Peter Pan - Created by the Vine'))
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.selection['player'], 0, 'the challenger chooses')
        self.assertEqual(sorted(a['indices'][0] for a in self.matching(s, kind='discard_choice')), [0, 1])
        s = self.drain(self.pick(s, kind='discard_choice', indices=[1]))
        self.assertEqual(self.labels(s.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(s.players[1].hand), ['Donald Duck - Nephew Fred'], 'its controller discards nothing')

    def test_peter_pan_vine_clever_trick_only_for_floodborn_and_two_copies_each_trigger(self):
        """"one of your Floodborn characters": Pete (Floodborn) triggers it, Fred does not; 6.1.13.2 each copy separately."""
        ppv, pete = self.C('Peter Pan - Created by the Vine'), self.C('Pete - Created by the Vine')
        s = self.scenario(hands=[[self.GEESE, self.BIG, self.FRED], []],
                          boards=[[self.ABUELITA], [ppv, self.exerted(pete), self.exerted(self.FRED)]])
        ab = self.uid(s, 0, 'Abuelita - Loving Grandmother')
        fred = self.drain(self.pick(s, kind='challenge', source=ab, target=self.uid(s, 1, 'Donald Duck - Nephew Fred')))
        self.assertEqual(len(fred.players[0].hand), 3)
        pete_hit = self.drain(self.pick(s, kind='challenge', source=ab, target=self.uid(s, 1, 'Pete - Created by the Vine')))
        self.assertEqual(len(pete_hit.players[0].hand), 2)
        s = self.scenario(hands=[[self.GEESE, self.BIG, self.FRED], []], boards=[[self.ABUELITA], [self.exerted(ppv), ppv]])
        s = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, 'Abuelita - Loving Grandmother'),
                                 target=s.players[1].board[0].uid))
        self.assertEqual(len(s.players[0].discard), 2, 'two copies, two discards')

    def test_peter_pan_vine_clever_trick_with_an_empty_hand_does_nothing(self):
        """1.2.3: nothing to discard."""
        ppv = self.C('Peter Pan - Created by the Vine')
        s = self.scenario(boards=[[self.ABUELITA], [self.exerted(ppv)]])
        s = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, 'Abuelita - Loving Grandmother'),
                                 target=self.uid(s, 1, 'Peter Pan - Created by the Vine')))
        self.assertEqual(s.players[0].discard, [])

    # ===========================================================================================
    # Peter Pan - Playful Prankster: STAY RIGHT THERE
    # ===========================================================================================
    def test_playful_prankster_target_skips_only_its_next_ready_step(self):
        """3.2.1.1 ready step; "can't ready at the start of their next turn"; 8.15.1 Ward can't be chosen."""
        pp = self.C('Peter Pan - Playful Prankster')
        s = self.scenario(hands=[[pp], []], boards=[[self.GEESE], [self.exerted(self.ABUELITA), self.exerted(self.ALI)]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        ab, ali = self.uid(s, 1, 'Abuelita - Loving Grandmother'), self.uid(s, 1, 'Aladdin - Prince Ali')
        self.assertEqual(self.targets(s), [ab], 'Ward excluded; own characters excluded')
        s = self.end_turn(self.drain(self.pick(s, kind='resolve', target=ab)))
        self.assertEqual((s.turn, s.active), (2, 1))
        self.assertFalse(self.card(s, ab).ready, 'did not ready at the start of its next turn')
        self.assertTrue(self.card(s, ali).ready)
        s = self.end_turn(self.end_turn(s))
        self.assertEqual((s.turn, s.active), (4, 1))
        self.assertTrue(self.card(s, ab).ready, 'the turn after, it readies normally')

    def test_playful_prankster_without_a_legal_target_does_nothing(self):
        """1.7.7: no legal choice, no effect."""
        pp = self.C('Peter Pan - Playful Prankster')
        s = self.scenario(hands=[[pp], []], boards=[[self.GEESE], [self.exerted(self.ALI)]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}])
        s = self.drain(s)
        self.assertEqual(s.timed, [])

    # ===========================================================================================
    # Peter Pan's Shadow - Elusive Prankster: FAVORITE TRICK
    # ===========================================================================================
    def test_elusive_prankster_may_exert_chosen_opposing_character(self):
        """6.1.4 may; 8.15.1 Ward; "opposing" only."""
        sh = self.C("Peter Pan's Shadow - Elusive Prankster")
        s = self.scenario(hands=[[sh], []], boards=[[self.GEESE], [self.ABUELITA, self.ALI]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        ab = self.uid(s, 1, 'Abuelita - Loving Grandmother')
        self.assertEqual(self.targets(s), [ab])
        self.assertTrue(self.can_skip(s))
        done = self.drain(self.pick(s, kind='resolve', target=ab))
        self.assertFalse(self.card(done, ab).ready)
        declined = self.drain(self.pick(s, kind='resolve', skip=True))
        self.assertTrue(self.card(declined, ab).ready)

    # ===========================================================================================
    # Peter Pan's Shadow - Not Sewn On: TIPTOE
    # ===========================================================================================
    def test_not_sewn_on_other_characters_with_rush_gain_evasive(self):
        """TIPTOE: your other characters with Rush (printed or gained) gain Evasive; others don't."""
        nso, audrey, taxi = (self.C("Peter Pan's Shadow - Not Sewn On"), self.C('Audrey Ramirez - Gutsy Mechanic'),
                             self.C('Donald Duck - Taxi Driver'))
        s = self.scenario(hands=[[taxi], []], boards=[[nso, audrey, self.GEESE], [audrey]], ink=(5, 0))
        self.assertIn('Evasive', self.kw(s, self.uid(s, 0, 'Audrey Ramirez - Gutsy Mechanic')))
        self.assertNotIn('Evasive', self.kw(s, self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertNotIn('Evasive', self.kw(s, self.uid(s, 1, 'Audrey Ramirez - Gutsy Mechanic')), 'opposing')
        geese = self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=geese))
        self.assertEqual(self.kw(s, geese), {'Rush': 1, 'Evasive': 1}, 'Rush gained this turn counts')

    # ===========================================================================================
    # Petrify
    # ===========================================================================================
    def test_petrify_exerts_chosen_opposing_character_not_a_ward_one(self):
        """8.15.1 Ward; 1.7.7: with only Ward opposing characters the action resolves with no effect."""
        pet = self.C('Petrify')
        s = self.scenario(hands=[[pet], []], boards=[[self.GEESE], [self.ABUELITA, self.ALI]], ink=(1, 0))
        s = self.pick(s, kind='play', index=0)
        ab = self.uid(s, 1, 'Abuelita - Loving Grandmother')
        self.assertEqual(self.targets(s), [ab])
        s = self.drain(self.pick(s, kind='resolve_action', target=ab))
        self.assertFalse(self.card(s, ab).ready)
        self.assertEqual(self.labels(s.players[0].discard), ['Petrify'])
        s = self.scenario(hands=[[pet], []], boards=[[self.GEESE], [self.ALI]], ink=(1, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertTrue(self.card(s, self.uid(s, 1, 'Aladdin - Prince Ali')).ready)
        self.assertTrue(self.card(s, self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')).ready)

    # ===========================================================================================
    # Philoctetes - No-Nonsense Instructor
    # ===========================================================================================
    def test_philoctetes_your_heroes_gain_challenger_1(self):
        """YOU GOTTA STAY FOCUSED: your Hero characters gain Challenger +1 (8.5.1); Phil is an Ally."""
        phil, hero = self.C('Philoctetes - No-Nonsense Instructor'), self.C('Peter Pan - Searching Far and Wide')
        s = self.scenario(boards=[[phil, hero], [self.exerted(self.BIG), hero]])
        self.assertEqual(self.kw(s, self.uid(s, 0, 'Peter Pan - Searching Far and Wide')), {'Challenger': 1})
        self.assertEqual(self.kw(s, self.uid(s, 0, 'Philoctetes - No-Nonsense Instructor')), {})
        self.assertEqual(self.kw(s, self.uid(s, 1, 'Peter Pan - Searching Far and Wide')), {}, 'opposing Hero')
        big = self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        s = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, 'Peter Pan - Searching Far and Wide'), target=big))
        self.assertEqual(self.card(s, big).damage, 4)

    def test_philoctetes_shameless_promoter_gains_1_lore_per_hero_you_play(self):
        """SHAMELESS PROMOTER: playing (or shifting, 8.10.1) a Hero gains 1; a non-Hero or an opponent's Hero doesn't."""
        phil, duelist = self.C('Philoctetes - No-Nonsense Instructor'), self.C('Peter Pan - Vine Duelist')
        s = self.scenario(hands=[[duelist, self.FRED], []], boards=[[phil], []], ink=(2, 0))
        self.assertEqual(self.drain(self.pick(s, kind='play', index=0)).players[0].lore, 1)
        self.assertEqual(self.drain(self.pick(s, kind='play', index=1)).players[0].lore, 0)
        s = self.scenario(hands=[[self.C('Peter Pan & Tinker Bell - Fast Friends')], []],
                          boards=[[phil, self.C('Peter Pan - Searching Far and Wide')], []], ink=(4, 0))
        self.assertEqual(self.drain(self.pick(s, kind='shift', index=0)).players[0].lore, 1)
        s = self.scenario(hands=[[duelist], []], boards=[[phil, phil], []], ink=(1, 0))
        self.assertEqual(self.drain(self.pick(s, kind='play', index=0)).players[0].lore, 2, 'two copies')
        s = self.scenario(hands=[[], [duelist]], boards=[[phil], []], ink=(0, 1))
        s.active = 1
        self.assertEqual(self.drain(self.pick(s, kind='play', index=0)).players[0].lore, 0, '"you play"')

    # ===========================================================================================
    # Piercing Attack
    # ===========================================================================================
    def test_piercing_attack_deals_2_through_resist(self):
        """1.2.1 card text over 8.8.1 Resist: Eeyore (Resist +1) takes the full 2; opposing Ward can't be chosen."""
        pa, eeyore = self.C('Piercing Attack'), self.C('Eeyore - Overstuffed Donkey')
        s = self.scenario(hands=[[pa], []], boards=[[self.GEESE], [eeyore, self.ALI]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        ey = self.uid(s, 1, 'Eeyore - Overstuffed Donkey')
        self.assertEqual(self.targets(s), sorted([ey, self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')]))
        s = self.drain(self.pick(s, kind='resolve_action', target=ey))
        self.assertEqual(self.kw(s, ey), {'Resist': 1})
        self.assertEqual(self.card(s, ey).damage, 2)

    # ===========================================================================================
    # Piglet - Cocoa Maker: SPECIAL RECIPE
    # ===========================================================================================
    def test_piglet_cocoa_maker_removes_up_to_2_from_each_of_your_characters_at_your_end(self):
        """3.4.1.1 end-of-turn trigger; 6.1.3 "up to" lets the player pick 0..2 for each character."""
        pcm = self.C('Piglet - Cocoa Maker')
        s = self.scenario(boards=[[self.damaged(pcm, 3), self.damaged(self.GEESE, 1), self.damaged(self.ABUELITA, 2)],
                                  [self.damaged(self.BIG, 3)]])
        s = self.pick(s, kind='end')
        s = self.pick(s, kind='resolve')
        seen = []
        while s.selection:
            amounts = sorted(a['amount'] for a in self.legal(s))
            seen.append(amounts)
            s = self.e.step(s, max(self.legal(s), key=lambda a: a['amount']))
        s = self.drain(s)
        self.assertEqual(seen, [[0, 1, 2], [0, 1], [0, 1, 2]])
        self.assertEqual([b.damage for b in s.players[0].board], [1, 0, 0])
        self.assertEqual(s.players[1].board[0].damage, 3, "the opponent's characters keep their damage")

    def test_piglet_cocoa_maker_does_nothing_at_the_end_of_an_opponents_turn(self):
        pcm = self.C('Piglet - Cocoa Maker')
        s = self.scenario(boards=[[self.damaged(pcm, 3)], [self.GEESE]])
        s.active = 1
        s = self.end_turn(s)
        self.assertEqual(s.players[0].board[0].damage, 3)

    # ===========================================================================================
    # Pirate Plane: DODGE THIS!, BARREL ROLL
    # ===========================================================================================
    def test_pirate_plane_dodge_this_may_deal_1_to_chosen_character(self):
        """6.1.4 may; 8.15.1 Ward: any character but an opposing Ward one."""
        plane = self.C('Pirate Plane')
        s = self.scenario(hands=[[plane], []], boards=[[self.GEESE], [self.ABUELITA, self.ALI]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        ab, geese = self.uid(s, 1, 'Abuelita - Loving Grandmother'), self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')
        self.assertEqual(self.targets(s), sorted([ab, geese]))
        self.assertTrue(self.can_skip(s))
        self.assertEqual(self.card(self.drain(self.pick(s, kind='resolve', target=ab)), ab).damage, 1)
        self.assertEqual(self.card(self.drain(self.pick(s, kind='resolve', skip=True)), ab).damage, 0)

    def test_pirate_plane_barrel_roll_grants_alert_this_turn(self):
        """⟳, 1 ⬡ (1.5.3, 4.4.2: usable the turn the item is played); 8.2.1 Alert ignores Evasive; 6.1.13.4 this turn."""
        plane, frozone = self.C('Pirate Plane'), self.C('Frozone - Super Slick')
        s = self.scenario(boards=[[plane, self.GEESE], [self.exerted(frozone)]], ink=(1, 0))
        geese, fz, pp = (self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.uid(s, 1, 'Frozone - Super Slick'),
                         self.uid(s, 0, 'Pirate Plane'))
        self.assertFalse(self.has(s, kind='challenge', source=geese, target=fz))
        s = self.drain(self.pick(self.pick(s, kind='activate', source=pp), kind='resolve_action', target=geese))
        self.assertEqual(self.kw(s, geese), {'Alert': 1})
        self.assertTrue(self.has(s, kind='challenge', source=geese, target=fz))
        self.assertFalse(self.has(s, kind='activate'), 'the plane is exerted')
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, geese), {})

    def test_pirate_plane_barrel_roll_needs_its_ink_and_works_the_turn_it_is_played(self):
        """1.5.3: the ⬡ cost must be paid in full; 4.4.2 / 6.3.1.2: an item's ability works the turn it's played."""
        s = self.scenario(boards=[[self.C('Pirate Plane'), self.GEESE], []], ink=(0, 0))
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scenario(hands=[[self.C('Pirate Plane')], []], boards=[[self.GEESE], []], ink=(3, 0))
        s = self.drain(self.pick(s, kind='play', index=0), lambda options: next(a for a in options if a.get('skip')))
        self.assertFalse(self.has(s, kind='activate'), 'all 3 ink spent on the plane')
        s = self.scenario(hands=[[self.C('Pirate Plane')], []], boards=[[self.GEESE], []], ink=(4, 0))
        s = self.drain(self.pick(s, kind='play', index=0), lambda options: next(a for a in options if a.get('skip')))
        self.assertTrue(self.has(s, kind='activate', source=self.uid(s, 0, 'Pirate Plane')))

    # ===========================================================================================
    # Pizza Planet - Spaceport
    # ===========================================================================================
    def test_pizza_planet_toys_move_here_for_free(self):
        """4.7.3.2: a "for free" move ignores the move cost (2); other characters pay it."""
        pz, woody = self.C('Pizza Planet - Spaceport'), self.C('Woody - Waiting for a Friend')
        s = self.scenario(boards=[[pz, woody, self.GEESE], []], ink=(0, 0))
        loc = self.uid(s, 0, 'Pizza Planet - Spaceport')
        moves = [(a['source'], a['target']) for a in self.legal(s) if a['kind'] == 'move']
        self.assertEqual(moves, [(self.uid(s, 0, 'Woody - Waiting for a Friend'), loc)])
        s = self.scenario(boards=[[pz, self.GEESE], []], ink=(2, 0))
        s = self.pick(s, kind='move', source=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese'), target=loc)
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_pizza_planet_heavily_guarded_opponent_loses_1_when_a_character_here_is_challenged(self):
        """HEAVILY GUARDED: only for a character challenged while here (6.1.13.5), not elsewhere or the location itself."""
        pz, woody = self.C('Pizza Planet - Spaceport'), self.C('Woody - Waiting for a Friend')
        s = self.scenario(boards=[[pz, self.exerted(woody, location=1), self.exerted(self.GEESE)], [self.ABUELITA]],
                          lore=(3, 5))
        self.assertEqual(s.players[0].board[0].uid, 1)
        s.active = 1
        attacker = self.uid(s, 1, 'Abuelita - Loving Grandmother')
        here = self.drain(self.pick(s, kind='challenge', source=attacker, target=self.uid(s, 0, 'Woody - Waiting for a Friend')))
        self.assertEqual((here.players[0].lore, here.players[1].lore), (3, 4))
        away = self.drain(self.pick(s, kind='challenge', source=attacker, target=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(away.players[1].lore, 5)
        itself = self.drain(self.pick(s, kind='challenge', source=attacker, target=self.uid(s, 0, 'Pizza Planet - Spaceport')))
        self.assertEqual(itself.players[1].lore, 5)

    # ===========================================================================================
    # Pleakley - Arctic Naturalist: SIGNS OF LIFE
    # ===========================================================================================
    def test_pleakley_draws_only_with_another_alien_of_yours(self):
        """6.2.4 "if" checked on resolution; 6.1.6 "another" excludes Pleakley (an Alien himself)."""
        plk, stitch = self.C('Pleakley - Arctic Naturalist'), self.C('Stitch - Alien Dancer')
        for boards, drawn in (([[stitch], []], 1), ([[self.GEESE], []], 0), ([[self.GEESE], [stitch]], 0), ([[plk], []], 1)):
            with self.subTest(boards=self.labels(boards[0] + boards[1])):
                s = self.scenario(hands=[[plk], []], boards=boards, ink=(3, 0))
                s = self.drain(self.pick(s, kind='play', index=0))
                self.assertEqual(len(s.players[0].hand), drawn)

    # ===========================================================================================
    # Plunger Crossbow: SUCTION TECHNOLOGY
    # ===========================================================================================
    def test_plunger_crossbow_draws_then_you_choose_the_discard(self):
        """⟳, 2 ⬡ (1.5.3); "Draw a card, then choose and discard a card" in order (6.1.2)."""
        pc = self.C('Plunger Crossbow')
        s = self.scenario(hands=[[self.BIG], []], boards=[[pc], []], ink=(1, 0))
        self.assertFalse(self.has(s, kind='activate'), 'needs 2 ink')
        s = self.scenario(hands=[[self.BIG], []], boards=[[pc], []], ink=(2, 0))
        s = self.pick(self.pick(s, kind='activate', source=self.uid(s, 0, 'Plunger Crossbow')), kind='resolve_action')
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot', 'Abigail & Amelia - Gossiping Geese'])
        s = self.drain(self.pick(s, kind='discard_choice', indices=[0]))
        self.assertEqual(self.labels(s.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_plunger_crossbow_with_an_empty_deck_still_discards(self):
        """1.2.3: do as much as possible."""
        s = self.scenario(hands=[[self.BIG], []], boards=[[self.C('Plunger Crossbow')], []], ink=(2, 0), decks=[[], [self.GEESE]])
        s = self.drain(self.pick(s, kind='activate'))
        self.assertEqual(self.labels(s.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])

    # ===========================================================================================
    # Pluto - Clever Cluefinder: ON THE TRAIL
    # ===========================================================================================
    def test_clever_cluefinder_item_to_hand_with_a_detective_otherwise_to_top_of_deck(self):
        """"If you have a Detective character in play … Otherwise" (6.1.16.2); an opposing Detective doesn't count."""
        pcf, dw, pc, plane = (self.C('Pluto - Clever Cluefinder'), self.C('Darkwing Duck - Crime Fighter'),
                              self.C('Plunger Crossbow'), self.C('Pirate Plane'))
        for boards, to_hand in (([[pcf, dw], []], True), ([[pcf], []], False), ([[pcf], [dw]], False)):
            with self.subTest(boards=self.labels(boards[0] + boards[1])):
                s = self.scenario(boards=boards, discards=[[self.GEESE, pc, plane], []])
                s = self.pick(self.pick(s, kind='activate', source=self.uid(s, 0, 'Pluto - Clever Cluefinder')), kind='resolve_action')
                self.assertEqual(sorted(a['index'] for a in self.legal(s)), [1, 2], 'item cards only, no skip')
                s = self.drain(self.pick(s, kind='vm_zone_pick', index=2))
                if to_hand:
                    self.assertEqual(self.labels(s.players[0].hand), ['Pirate Plane'])
                else:
                    self.assertEqual(s.players[0].hand, [])
                    self.assertEqual(self.labels(s.players[0].deck[:1]), ['Pirate Plane'])

    def test_clever_cluefinder_needs_to_be_dry(self):
        """6.3.1.1: a ⟳ ability on a character needs the character dry."""
        s = self.scenario(boards=[[{'card': self.C('Pluto - Clever Cluefinder'), 'dry': False}], []],
                          discards=[[self.C('Plunger Crossbow')], []])
        self.assertFalse(self.has(s, kind='activate'))

    # ===========================================================================================
    # Pluto - Determined Defender: GUARD DOG
    # ===========================================================================================
    def test_determined_defender_removes_up_to_3_from_himself_at_the_start_of_your_turn(self):
        """3.2.1.4 start-of-turn trigger; "this character" only; 6.1.3 up to 3."""
        pdd = self.C('Pluto - Determined Defender')
        s = self.scenario(boards=[[self.damaged(pdd, 5), self.damaged(self.GEESE, 1)], [self.damaged(pdd, 4)]])
        s.active = 1
        s = self.pick(s, kind='end')
        self.assertEqual((s.turn, s.active), (2, 0))
        mine = self.uid(s, 0, 'Pluto - Determined Defender')
        self.assertEqual(sorted((a['target'], a['amount']) for a in self.legal(s)), [(mine, n) for n in range(4)])
        s = self.drain(self.pick(s, kind='resolve', target=mine, amount=3))
        self.assertEqual([b.damage for b in s.players[0].board], [2, 1])
        self.assertEqual(s.players[1].board[0].damage, 4)

    # ===========================================================================================
    # Pluto - Friendly Pooch: GOOD DOG
    # ===========================================================================================
    def test_friendly_pooch_next_character_costs_1_less_once(self):
        """4.3.6: the next character this turn; an item in between doesn't use it; then full price."""
        pfp, pc = self.C('Pluto - Friendly Pooch'), self.C('Plunger Crossbow')
        s = self.scenario(hands=[[self.ABUELITA, self.ABUELITA, pc], []], boards=[[pfp], []], ink=(5, 0))
        s = self.drain(self.pick(s, kind='activate', source=self.uid(s, 0, 'Pluto - Friendly Pooch')))
        s = self.drain(self.pick(s, kind='play', index=2))
        self.assertEqual(s.players[0].ready_ink, 4)
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(s.players[0].ready_ink, 2, 'Abuelita cost 2')
        self.assertFalse(self.has(s, kind='play', index=0), 'the second Abuelita costs 3 again')

    def test_friendly_pooch_discount_applies_to_shift_and_is_used_by_a_free_play(self):
        """4.3.6: "even if you pay an alternate cost"; example A: a free play uses the discount."""
        pfp, pdd = self.C('Pluto - Friendly Pooch'), self.C('Pluto - Determined Defender')
        s = self.scenario(hands=[[pdd], []], boards=[[pfp], []], ink=(4, 0))
        self.assertFalse(self.has(s, kind='shift'))
        s = self.drain(self.pick(s, kind='activate', source=self.uid(s, 0, 'Pluto - Friendly Pooch')))
        self.assertTrue(self.has(s, kind='shift'), 'Shift 5 - 1 = 4')
        pm, duelist = self.C('Pocahontas & Meeko - Adventurous Friends'), self.C('Peter Pan - Vine Duelist')
        s = self.scenario(hands=[[self.ABUELITA], []], boards=[[pfp, pm, duelist], []], ink=(2, 0))
        s = self.drain(self.pick(s, kind='activate', source=self.uid(s, 0, 'Pluto - Friendly Pooch')))
        self.assertTrue(self.has(s, kind='play', index=0))
        s = self.pick(s, kind='quest', source=self.uid(s, 0, 'Pocahontas & Meeko - Adventurous Friends'))
        s = self.pick(self.pick(s, kind='resolve', target=self.uid(s, 0, 'Peter Pan - Vine Duelist')), kind='vm_optional', accept=True)
        s = self.drain(self.pick(s, kind='vm_play_free', index=self.labels(s.players[0].hand).index('Peter Pan - Vine Duelist')))
        self.assertFalse(self.has(s, kind='play', index=0), 'the free play used the discount')

    def test_friendly_pooch_two_copies_stack_and_the_discount_ends_with_the_turn(self):
        """Two payment modifiers both apply to the next character (4.3.6); 6.1.13.4 "this turn"."""
        pfp = self.C('Pluto - Friendly Pooch')
        s = self.scenario(hands=[[self.ABUELITA], []], boards=[[pfp, pfp], []], ink=(1, 0))
        for b in list(s.players[0].board):
            s = self.drain(self.pick(s, kind='activate', source=b.uid))
        self.assertTrue(self.has(s, kind='play', index=0))
        s = self.scenario(hands=[[self.ABUELITA], [self.GEESE]], boards=[[pfp], []], ink=(2, 0))
        s = self.drain(self.pick(s, kind='activate'))
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.turn, 3)
        self.assertFalse(self.has(s, kind='play', index=0))
        s = self.scenario(hands=[[self.ABUELITA], []], boards=[[{'card': pfp, 'dry': False}], []], ink=(2, 0))
        self.assertFalse(self.has(s, kind='activate'), '6.3.1.1: a ⟳ ability needs the character dry')

    # ===========================================================================================
    # Pluto - Rescue Dog: TO THE RESCUE
    # ===========================================================================================
    def test_rescue_dog_may_remove_up_to_3_from_one_of_your_characters(self):
        """6.1.4 may; 6.1.3 up to; "one of your characters" (the opponent's are not offered)."""
        prd = self.C('Pluto - Rescue Dog')
        s = self.scenario(hands=[[prd], []], boards=[[self.damaged(self.BIG, 5)], [self.damaged(self.BIG, 4)]], ink=(5, 0))
        s = self.pick(s, kind='play', index=0)
        mine, theirs = self.uid(s, 0, 'Abigail Callaghan - Seasoned Test Pilot'), self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        self.assertNotIn(theirs, self.targets(s))
        self.assertEqual(sorted(a['amount'] for a in self.matching(s, target=mine)), [0, 1, 2, 3])
        self.assertTrue(self.can_skip(s))
        self.assertEqual(self.card(self.drain(self.pick(s, kind='resolve', target=mine, amount=3)), mine).damage, 2)
        self.assertEqual(self.card(self.drain(self.pick(s, kind='resolve', skip=True)), mine).damage, 5)

    # ===========================================================================================
    # Pluto - Steel Champion: WINNER TAKE ALL, MAKE ROOM
    # ===========================================================================================
    def test_steel_champion_winner_take_all_2_lore_when_another_steel_banishes_in_a_challenge(self):
        """6.1.6 "other"; 1.8.1.4 banished by that character; 6.1.13.1 "During your turn"."""
        psc, koslov = self.C('Pluto - Steel Champion'), self.C('Koslov - Imposing Enforcer')
        s = self.scenario(boards=[[psc, koslov, self.ABUELITA], [self.exerted(self.GEESE), self.exerted(self.BIG)]])
        geese, big = self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese'), self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        cases = [('Koslov - Imposing Enforcer', geese, 2),      # another Steel character banishes: +2
                 ('Abuelita - Loving Grandmother', geese, 0),   # not Steel
                 ('Pluto - Steel Champion', geese, 0),          # Pluto himself is not "other"
                 ('Koslov - Imposing Enforcer', big, 0)]        # no banish
        for source, target, lore in cases:
            with self.subTest(source=source, target=target):
                after = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, source), target=target))
                self.assertEqual(after.players[0].lore, lore)

    def test_steel_champion_winner_take_all_edge_cases(self):
        """Both banished still counts (1.8.1.4); a location is not "another character"; not on the opponent's turn."""
        psc, heron, koslov = self.C('Pluto - Steel Champion'), self.C('Black Heron - Real Bad Egg'), self.C('Koslov - Imposing Enforcer')
        s = self.scenario(boards=[[psc, heron], [self.exerted(self.ABUELITA)]])
        s = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, 'Black Heron - Real Bad Egg'),
                                 target=self.uid(s, 1, 'Abuelita - Loving Grandmother')))
        self.assertEqual((self.board(s, 0), s.players[0].lore), (['Pluto - Steel Champion'], 2))
        loc = self.C('Zootopia - Tundratown')
        s = self.scenario(boards=[[psc, koslov], [{'card': loc, 'damage': 3}]])
        s = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 0, 'Koslov - Imposing Enforcer'),
                                 target=self.uid(s, 1, 'Zootopia - Tundratown')))
        self.assertEqual((self.board(s, 1), s.players[0].lore), ([], 0))
        s = self.scenario(boards=[[psc, self.exerted(koslov)], [self.GEESE]])
        s.active = 1
        s = self.drain(self.pick(s, kind='challenge', source=self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese'),
                                 target=self.uid(s, 0, 'Koslov - Imposing Enforcer')))
        self.assertEqual((self.board(s, 1), s.players[0].lore), ([], 0))

    def test_steel_champion_make_room_may_banish_chosen_item_when_you_play_another_steel(self):
        """MAKE ROOM: "another Steel character" you play; any item may be chosen; 6.1.4 may."""
        psc, koslov, pc, plane = (self.C('Pluto - Steel Champion'), self.C('Koslov - Imposing Enforcer'),
                                  self.C('Plunger Crossbow'), self.C('Pirate Plane'))
        s = self.scenario(hands=[[koslov, self.ABUELITA, psc], []], boards=[[psc, pc], [plane]], ink=(10, 0))
        played = self.pick(s, kind='play', index=0)
        mine, theirs = self.uid(played, 0, 'Plunger Crossbow'), self.uid(played, 1, 'Pirate Plane')
        self.assertEqual(self.targets(played), sorted([mine, theirs]))
        self.assertTrue(self.can_skip(played))
        self.assertEqual(self.labels(self.drain(self.pick(played, kind='resolve', target=theirs)).players[1].discard), ['Pirate Plane'])
        self.assertEqual(self.drain(self.pick(played, kind='resolve', skip=True)).players[1].board[0].uid, theirs)
        self.assertEqual(self.pick(s, kind='play', index=1).bag, [], 'not Steel: no trigger')
        self.assertEqual(len(self.pick(s, kind='play', index=2).bag), 1, 'the new Pluto triggers only the one in play')

    # ===========================================================================================
    # Pluto - Vigilant Traveler: BEWARE OF DOG
    # ===========================================================================================
    def test_vigilant_traveler_minus_1_strength_until_your_next_turn_if_you_played_a_character(self):
        """6.2.4 "if" on resolution; 6.1.13.3 until the start of your next turn; 8.15.1 Ward."""
        pvt = self.C('Pluto - Vigilant Traveler')
        s = self.scenario(hands=[[self.GEESE], []], boards=[[pvt], [self.BIG, self.ALI]], ink=(2, 0))
        pluto, big = self.uid(s, 0, 'Pluto - Vigilant Traveler'), self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        s = self.drain(self.pick(s, kind='play', index=0))
        s = self.pick(s, kind='quest', source=pluto)
        self.assertEqual(self.targets(s), [big])
        s = self.drain(self.pick(s, kind='resolve', target=big))
        self.assertEqual(self.strength(s, big), 6)
        s = self.end_turn(s)
        self.assertEqual((s.turn, self.strength(s, big)), (2, 6), "still during the opponent's turn")
        s = self.end_turn(s)
        self.assertEqual((s.turn, self.strength(s, big)), (3, 7))

    def test_vigilant_traveler_condition_false_without_another_character_played(self):
        """Playing an item is not playing a character; no play at all: the ability resolves with no effect."""
        pvt, pc = self.C('Pluto - Vigilant Traveler'), self.C('Plunger Crossbow')
        s = self.scenario(hands=[[pc], []], boards=[[pvt], [self.BIG]], ink=(1, 0))
        pluto = self.uid(s, 0, 'Pluto - Vigilant Traveler')
        quest = self.pick(s, kind='quest', source=pluto)
        self.assertEqual(self.legal(quest), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        item = self.pick(self.drain(self.pick(s, kind='play', index=0)), kind='quest', source=pluto)
        self.assertEqual(self.legal(item), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ===========================================================================================
    # Pocahontas & Meeko - Adventurous Friends: WELCOME RETURN
    # ===========================================================================================
    def test_pocahontas_and_meeko_return_a_cost_1_character_then_may_play_one_free(self):
        """6.1.5.1 "[A]. If you do, [B]"; 6.1.4.2 two "may"s; 6.1.7 for free; own Ward character can be chosen."""
        pm, duelist, piglet, lady = (self.C('Pocahontas & Meeko - Adventurous Friends'), self.C('Peter Pan - Vine Duelist'),
                                     self.C('Piglet - Hunny Mage Apprentice'), self.C('Lady - Relaxed and Rested'))
        s = self.scenario(hands=[[piglet, self.GEESE], []], boards=[[pm, duelist, lady, self.GEESE], [self.FRED]])
        s = self.pick(s, kind='quest', source=self.uid(s, 0, 'Pocahontas & Meeko - Adventurous Friends'))
        pvd, ld = self.uid(s, 0, 'Peter Pan - Vine Duelist'), self.uid(s, 0, 'Lady - Relaxed and Rested')
        self.assertEqual(self.targets(s), sorted([pvd, ld]), 'cost 1 characters of yours')
        self.assertTrue(self.can_skip(s))
        s = self.pick(s, kind='resolve', target=pvd)
        self.assertIn('Peter Pan - Vine Duelist', self.labels(s.players[0].hand))
        self.assertTrue(self.has(s, kind='vm_optional', accept=False), 'the second "may"')
        s = self.pick(s, kind='vm_optional', accept=True)
        hand = self.labels(s.players[0].hand)
        self.assertEqual(sorted(hand[a['index']] for a in self.matching(s, kind='vm_play_free')),
                         ['Peter Pan - Vine Duelist', 'Piglet - Hunny Mage Apprentice'])
        s = self.drain(self.pick(s, kind='vm_play_free', index=hand.index('Peter Pan - Vine Duelist')))
        self.assertIn('Peter Pan - Vine Duelist', self.board(s, 0))
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_pocahontas_and_meeko_without_a_cost_1_character_no_free_play(self):
        """6.1.5.1: [A] can't be done, so [B] doesn't happen."""
        pm, piglet = self.C('Pocahontas & Meeko - Adventurous Friends'), self.C('Piglet - Hunny Mage Apprentice')
        s = self.scenario(hands=[[piglet], []], boards=[[pm, self.GEESE], []])
        s = self.pick(s, kind='quest', source=self.uid(s, 0, 'Pocahontas & Meeko - Adventurous Friends'))
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'skip': True}])
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Piglet - Hunny Mage Apprentice'])

    # ===========================================================================================
    # Pocahontas - Finding the Way: DISCOVERY AWAITS
    # ===========================================================================================
    def test_finding_the_way_chosen_character_gets_1_lore_this_turn(self):
        """6.1.13.4 this turn; 8.15.1 Ward; the card itself can be chosen (6.1.6)."""
        ftw = self.C('Pocahontas - Finding the Way')
        s = self.scenario(hands=[[ftw], []], boards=[[self.GEESE], [self.ABUELITA, self.ALI]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        geese, poca, ab = (self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.uid(s, 0, 'Pocahontas - Finding the Way'),
                           self.uid(s, 1, 'Abuelita - Loving Grandmother'))
        self.assertEqual(self.targets(s), sorted([geese, poca, ab]))
        s = self.drain(self.pick(s, kind='resolve', target=geese))
        self.assertEqual(self.lore(s, geese), 3)
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=geese)).players[0].lore, 3)
        s = self.end_turn(s)
        self.assertEqual(self.lore(s, geese), 2)

    # ===========================================================================================
    # Pocahontas - Following the Wind: WHAT IS MY PATH?
    # ===========================================================================================
    def test_following_the_wind_gains_lore_equal_to_another_chosen_exerted_character(self):
        """"another chosen exerted character" (6.1.6, 8.15.1), either side, its current lore."""
        ftw = self.C('Pocahontas - Following the Wind')
        s = self.scenario(boards=[[ftw, self.exerted(self.GEESE), self.ABUELITA], [self.exerted(self.BIG), self.exerted(self.ALI)]])
        geese, big = self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        s = self.pick(s, kind='quest', source=self.uid(s, 0, 'Pocahontas - Following the Wind'))
        self.assertEqual(self.targets(s), sorted([geese, big]))
        self.assertEqual(self.drain(self.pick(s, kind='resolve', target=geese)).players[0].lore, 1 + 2)
        self.assertEqual(self.drain(self.pick(s, kind='resolve', target=big)).players[0].lore, 1 + 1)

    def test_following_the_wind_reads_modified_lore_and_needs_a_target(self):
        """The ◊ the character has now (+1 this turn from Finding the Way); 1.7.7 no exerted character, no lore."""
        ftw, find = self.C('Pocahontas - Following the Wind'), self.C('Pocahontas - Finding the Way')
        s = self.scenario(hands=[[find], []], boards=[[ftw, self.exerted(self.GEESE)], []], ink=(3, 0))
        geese = self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=geese))
        s = self.pick(s, kind='quest', source=self.uid(s, 0, 'Pocahontas - Following the Wind'))
        self.assertEqual(self.drain(self.pick(s, kind='resolve', target=geese)).players[0].lore, 1 + 3)
        s = self.scenario(boards=[[ftw, self.GEESE], [self.BIG]])
        s = self.pick(s, kind='quest', source=self.uid(s, 0, 'Pocahontas - Following the Wind'))
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}])
        self.assertEqual(self.drain(s).players[0].lore, 1)

    # ===========================================================================================
    # Pocahontas - Guiding the Tribe: STAY CLOSE
    # ===========================================================================================
    def test_guiding_the_tribe_may_play_a_cost_1_character_for_free(self):
        """6.1.7 for free; only a character card with cost 1; 6.1.4 may."""
        pgt, piglet, pc = self.C('Pocahontas - Guiding the Tribe'), self.C('Piglet - Hunny Mage Apprentice'), self.C('Plunger Crossbow')
        s = self.scenario(hands=[[pgt, piglet, self.GEESE, pc], []], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertTrue(self.can_skip(s))
        declined = self.drain(self.pick(s, kind='resolve', skip=True))
        self.assertEqual(self.board(declined, 0), ['Pocahontas - Guiding the Tribe'])
        s = self.e.step(s, next(a for a in self.legal(s) if not a.get('skip')))  # accept the "may"
        hand = self.labels(s.players[0].hand)
        self.assertEqual([hand[a['index']] for a in self.matching(s, kind='vm_play_free')], ['Piglet - Hunny Mage Apprentice'])
        s = self.drain(s)
        self.assertEqual(self.board(s, 0), ['Pocahontas - Guiding the Tribe', 'Piglet - Hunny Mage Apprentice'])
        self.assertEqual(s.players[0].ready_ink, 0)

    # ===========================================================================================
    # Pocahontas - Peacekeeper: CALMING WORDS
    # ===========================================================================================
    def test_peacekeeper_shifted_without_a_challenge_stops_all_challenges_until_your_next_turn(self):
        """6.2.4 both "if"s on resolution; "characters can't challenge" (both players) until the start of your next turn (6.1.13.3)."""
        ppk, find = self.C('Pocahontas - Peacekeeper'), self.C('Pocahontas - Finding the Way')
        s = self.scenario(hands=[[ppk], []], boards=[[find, self.ABUELITA, self.exerted(self.GEESE)], [self.exerted(self.FRED), self.BIG]], ink=(3, 0))
        self.assertTrue(self.challenges(s))
        s = self.drain(self.pick(s, kind='shift', index=0))
        self.assertEqual(self.challenges(s), [], 'your own characters, this turn')
        s = self.end_turn(s)
        self.assertEqual(self.challenges(s), [], "the opponent's characters, their turn")
        s = self.end_turn(self.drain(self.pick(s, kind='quest', source=self.uid(s, 1, 'Donald Duck - Nephew Fred'))))
        self.assertEqual(s.turn, 3)
        self.assertTrue(self.challenges(s), 'ended at the start of your next turn')

    def test_peacekeeper_condition_false_when_played_normally_or_after_a_challenge(self):
        ppk, find = self.C('Pocahontas - Peacekeeper'), self.C('Pocahontas - Finding the Way')
        s = self.scenario(hands=[[ppk], []], boards=[[self.ABUELITA], [self.exerted(self.FRED)]], ink=(5, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.scenario(hands=[[ppk], []], boards=[[find, self.ABUELITA, self.ABUELITA], [self.exerted(self.FRED), self.exerted(self.FRED)]], ink=(3, 0))
        s = self.drain(self.pick(s, kind='challenge', source=s.players[0].board[1].uid, target=s.players[1].board[0].uid))
        s = self.pick(s, kind='shift', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        self.assertTrue(self.challenges(self.drain(s)))

    # ===========================================================================================
    # Pocahontas - Steadfast Traveler: WANDERING SPIRIT
    # ===========================================================================================
    def test_steadfast_traveler_returns_a_location_card_if_you_played_another_character(self):
        """6.2.4 "if" on resolution; mandatory "return a location card" from your own discard."""
        pst, pz, loc, pc = (self.C('Pocahontas - Steadfast Traveler'), self.C('Pizza Planet - Spaceport'),
                            self.C('Zootopia - Tundratown'), self.C('Plunger Crossbow'))
        s = self.scenario(hands=[[self.GEESE], []], boards=[[pst], []], ink=(2, 0), discards=[[pz, pc, loc, self.GEESE], [loc]])
        poca = self.uid(s, 0, 'Pocahontas - Steadfast Traveler')
        self.assertEqual(self.legal(self.pick(s, kind='quest', source=poca)),
                         [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.pick(self.drain(self.pick(s, kind='play', index=0)), kind='quest', source=poca)
        s = self.pick(s, kind='resolve')
        self.assertEqual(self.legal(s), [{'kind': 'vm_recover', 'index': 0}, {'kind': 'vm_recover', 'index': 2}])
        s = self.drain(self.pick(s, kind='vm_recover', index=2))
        self.assertEqual(self.labels(s.players[0].hand), ['Zootopia - Tundratown'])
        self.assertEqual(self.labels(s.players[1].discard), ['Zootopia - Tundratown'])

    # ===========================================================================================
    # Pongo - Determined Father: TWILIGHT BARK
    # ===========================================================================================
    def test_pongo_twilight_bark_pays_2_and_reveals_the_top_card(self):
        """Alex's ink rule (1.5.3, 6.1.5, 6.1.4.1): usable only with 2 ⬡; character to hand, otherwise bottom."""
        pongo, pc = self.C('Pongo - Determined Father'), self.C('Plunger Crossbow')
        s = self.scenario(boards=[[pongo], []], ink=(1, 0))
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scenario(boards=[[{'card': pongo, 'dry': False}], []], ink=(2, 0))
        self.assertTrue(self.has(s, kind='activate'), '6.3.1.1: no ⟳ in the cost, so usable while drying')
        s = self.scenario(boards=[[pongo], []], ink=(4, 0), decks=[[self.BIG, self.GEESE], [self.GEESE]])
        s = self.drain(self.pick(s, kind='activate'))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].ready_ink), (['Abigail Callaghan - Seasoned Test Pilot'], 2))
        s = self.scenario(boards=[[pongo], []], ink=(4, 0), decks=[[pc, self.GEESE, self.BIG], [self.GEESE]])
        s = self.drain(self.pick(s, kind='activate'))
        self.assertEqual(s.players[0].hand, [])
        self.assertEqual(self.labels(s.players[0].deck),
                         ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot', 'Plunger Crossbow'])

    def test_pongo_twilight_bark_once_per_turn_for_each_copy(self):
        """6.1.13.2 and the card's clarification: each copy once per turn; available again next turn."""
        pongo = self.C('Pongo - Determined Father')
        s = self.scenario(boards=[[pongo, pongo], []], ink=(6, 0), decks=[[self.GEESE] * 6, [self.GEESE] * 6])
        first, second = [b.uid for b in s.players[0].board]
        s = self.drain(self.pick(s, kind='activate', source=first))
        self.assertEqual([a['source'] for a in self.matching(s, kind='activate')], [second])
        s = self.drain(self.pick(s, kind='activate', source=second))
        self.assertFalse(self.has(s, kind='activate'), 'both used, 2 ink still ready')
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(len(self.matching(s, kind='activate')), 2)


if __name__ == '__main__':
    unittest.main()
