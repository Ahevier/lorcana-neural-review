"""Card-by-card rules audit, batch 25 (Poor Unfortunate Souls .. Quackerjack - Loony Toymaker).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings about the Rust engine are in data/audit-notes/25.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_25

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
import engine as engine_module
from engine import Engine
from rules_catalog import load_catalog

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
RUST_EXPORT = LAB / 'engine-rs/data/executable.min.json'
BATCH = BATCHES / '25.txt'
_ENGINE = None


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class AuditBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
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
    def prince_ali(self):  # Ward, 2-cost 2/2
        return self.c('Aladdin - Prince Ali')

    @property
    def baloo(self):  # Resist +1 only, 5/4
        return self.c('Baloo - Freight Pilot')

    @property
    def cove(self):  # location, cost 1, move cost 1, +1/+1 while here
        return self.c('Hidden Cove - Tranquil Haven')

    @staticmethod
    def at(card, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': card, 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

    def exerted(self, card, **extra):
        return self.at(card, ready=False, **extra)

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None, active=0):
        filler = [self.geese] * 6
        s = self.e.scenario(hands=hands, boards=boards, decks=decks or [filler, filler], ink=ink, lore=lore)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        s.active = active
        return s

    # ---- driving --------------------------------------------------------------------------
    def actions(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def step(self, s, pred):
        matches = [a for a in self.actions(s) if pred(a)]
        self.assertTrue(matches, f'no legal action matches; legal: {self.actions(s)}')
        return self.e.step(s, matches[0])

    def take(self, s, **fields):
        return self.step(s, lambda a: all(a.get(k) == v for k, v in fields.items()))

    def hand_label(self, s, a):
        return self.label(s.players[s.active].hand[a['index']])

    def play(self, s, label, **extra):
        return self.step(s, lambda a: a['kind'] == 'play' and self.hand_label(s, a) == label
                         and all(a.get(k) == v for k, v in extra.items()))

    def settle(self, s, pick=None):
        """Resolve everything pending, choosing with `pick` (default: the first option)."""
        for _ in range(80):
            if not (s.bag or s.pending or s.selection or s.singing):
                return s
            options = self.actions(s)
            s = self.e.step(s, pick(options) if pick else options[0])
        self.fail('did not settle')

    def end_turn(self, s):
        return self.settle(self.take(s, kind='end'))

    @staticmethod
    def accept(options):
        return next((a for a in options if not a.get('skip') and a.get('accept') is not False), options[0])

    @staticmethod
    def decline(options):
        return next((a for a in options if a.get('skip') or a.get('accept') is False), options[0])

    def label(self, cid):
        return self.e.cards[cid]['label']

    def labels(self, cards):
        return [self.label(cid) for cid in cards]

    def board(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.label(b.card) == label)

    def board_labels(self, s, seat):
        return [self.label(b.card) for b in s.players[seat].board]

    def uid_labels(self, s):
        return {b.uid: self.label(b.card) for p in s.players for b in p.board}

    def target_labels(self, s):
        names = self.uid_labels(s)
        return sorted(names[a['target']] for a in self.actions(s) if isinstance(a.get('target'), int))

    def stat(self, s, seat, label, name):
        return self.e.stat(self.board(s, seat, label), name, s)

    def kw(self, s, seat, label):
        return self.e.keywords(s, self.board(s, seat, label))


DOCS = ('source_text', 'ontology_effect', 'ruling')


def strip_docs(value):
    """Documentation fields (source text, ontology ids, cited rulings) at any depth."""
    if isinstance(value, dict):
        return {k: strip_docs(v) for k, v in value.items() if k not in DOCS}
    if isinstance(value, list):
        return [strip_docs(v) for v in value]
    return value


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

    SHIFT_VARIANTS = {  # printed keyword -> the shift_mode static both engines compile it to (8.10.8.6)
        'Posey - Vampire Potato': ({'Potato Shift': 5},
                                   {'variant': 'potato', 'amount': 5, 'temporary': False,
                                    'base_filter': {'type': 'Item', 'names': ['Potato']}}),
    }

    def test_printed_cost_ink_type_stats_classifications_keywords_match_both_engines(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        for label in [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]:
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
                self.assertEqual(rust[label]['type'], p['type'])
                if label in self.SHIFT_VARIANTS:
                    expected_kw, mode = self.SHIFT_VARIANTS[label]
                    self.assertEqual(keywords, expected_kw)
                    self.assertEqual((c['keywords'], rust[label]['keywords']), ({}, {}))
                    rows = [r for r in c['statics'] if r['static'] == 'shift_mode']
                    self.assertEqual(len(rows), 1)
                    self.assertEqual({k: rows[0].get(k) for k in mode}, mode)
                else:
                    self.assertEqual(c['keywords'], keywords)
                    self.assertEqual(rust[label]['keywords'], keywords)

    def test_rust_export_carries_the_same_programs_as_the_python_catalog(self):
        """Both engines read one compiled program per card; only documentation fields differ
        (Prophetic Vision's cited release-note ruling is one of them)."""
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        for label in [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]:
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual(rust[label]['effects'], strip_docs(c['effects']))
                self.assertEqual(rust[label]['statics'], strip_docs(c['statics']))

    def test_vanilla_and_keyword_only_cards_have_no_other_programs(self):
        """Five cards print no ability; Taking the Stage prints only Singer 4 (8.11), Dashing and Brave only
        Challenger +2 (8.5)."""
        expected = {'Prince Charming - Searching for Answers': {}, 'Prince Eric - Noble Swordsman': {},
                    'Prince Naveen - Bundled Up': {}, 'Prince Naveen - Penniless Royal': {},
                    'Pua - Disgruntled Pig': {}, 'Powerline - Taking the Stage': {'Singer': 4},
                    'Prince Eric - Dashing and Brave': {'Challenger': 2}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], keywords))


# =====================================================================================================
class Songs(AuditBase):
    def test_poor_unfortunate_souls_returns_chosen_character_item_or_location_cost_2_or_less_to_its_players_hand(self):
        """'cost 2 or less' includes 2; character, item or location; Ward stops an opponent's choice (8.15.1);
        'their player's hand'; a location leaving play leaves its characters at no location; song (5.4.4.2)."""
        pus, honey, potion = self.c('Poor Unfortunate Souls'), self.c('Pot of Honey'), self.c('Potion of Malice')
        s = self.scenario(hands=[[pus], []], boards=[[self.geese, honey],
                                                     [self.abuelita, self.prince_ali, self.cove, potion, self.at(self.geese, 5)]], ink=(2, 0))
        s = self.play(s, 'Poor Unfortunate Souls')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 5, 7], 'cost 3 and Ward excluded')
        cove = self.settle(self.take(s, target=5))
        self.assertEqual(self.labels(cove.players[1].hand), ['Hidden Cove - Tranquil Haven'])
        geese = cove.players[1].board[-1]
        self.assertEqual((geese.location, self.e.stat(geese, 'willpower', cove)), (None, 2))
        item = self.settle(self.take(s, target=2))
        self.assertEqual(self.labels(item.players[0].hand), ['Pot of Honey'])
        # sung by a cost-2 character, not by a cost-1 one; with no legal target it resolves with no effect
        self.assertTrue(self.actions(self.scenario(hands=[[pus], []], boards=[[self.geese], []]), 'sing'))
        self.assertEqual(self.actions(self.scenario(hands=[[pus], []], boards=[[self.c('Pua - Disgruntled Pig')], []]), 'sing'), [])
        s = self.play(self.scenario(hands=[[pus], []], boards=[[], [self.abuelita, self.prince_ali]], ink=(2, 0)), 'Poor Unfortunate Souls')
        self.assertEqual(self.actions(s), [{'kind': 'resolve_action', 'no_target': True}])

    def test_put_that_thing_back_returns_chosen_character_or_item_to_its_players_hand(self):
        """Character or item of any player (no location); Ward excluded (8.15.1); song cost 4 (5.4.4.2)."""
        back, honey, potion = self.c('Put That Thing Back'), self.c('Pot of Honey'), self.c('Potion of Malice')
        s = self.scenario(hands=[[back], []], boards=[[self.geese, honey], [self.callaghan, self.prince_ali, self.cove, potion]], ink=(4, 0))
        s = self.play(s, 'Put That Thing Back')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot',
                                                 'Pot of Honey', 'Potion of Malice'])
        s = self.settle(self.take(s, target=3))
        self.assertEqual(self.labels(s.players[1].hand), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.actions(self.scenario(hands=[[back], []], boards=[[self.abuelita], []]), 'sing'), [])
        self.assertTrue(self.actions(self.scenario(hands=[[back], []], boards=[[self.callaghan], []]), 'sing'))


class Locations(AuditBase):
    def test_port_authority_welcome_to_town_once_during_your_turn_each_player_gets_a_drop_and_a_lore(self):
        """6.1.13.2 once per turn; 'moves here' only (a move to another location doesn't count); each player
        (6.7.6); ink drops stay in the inkwell (1.13.1.2); next turn it works again."""
        port = self.c('Port Authority - Center Hub')
        s = self.scenario(boards=[[port, self.geese, self.abuelita, self.cove], [self.geese]], ink=(3, 0), lore=(2, 5))
        first = self.settle(self.take(s, kind='move', source=2, target=1))
        self.assertEqual([(p.lore, p.ink_drops) for p in first.players], [(3, 1), (6, 1)])
        second = self.take(first, kind='move', source=3, target=1)
        self.assertEqual(len(second.bag), 1, 'it triggers, then checks its once on resolution (6.1.13.2)')
        second = self.settle(second)
        self.assertEqual([(p.lore, p.ink_drops) for p in second.players], [(3, 1), (6, 1)], 'resolves with no effect')
        elsewhere = self.settle(self.take(s, kind='move', source=2, target=4))
        self.assertEqual([(p.lore, p.ink_drops) for p in elsewhere.players], [(2, 0), (5, 0)])
        later = self.end_turn(self.end_turn(first))  # turn 3: Port Authority's 2 lore at Set, then a new move
        later = self.settle(self.take(later, kind='move', source=3, target=1))
        self.assertEqual([(p.lore, p.ink_drops) for p in later.players], [(6, 2), (7, 2)])


class Items(AuditBase):
    def test_pot_of_honey_im_stuck_chosen_exerted_character_skips_its_next_ready(self):
        """Banish-this-item cost (6.3.1.2: usable the turn it's played); exerted characters only, Ward excluded;
        'their next turn' is the chosen character's player's next turn (3.2.1.1); with no legal choice the
        effect resolves with no effect (1.7.7)."""
        honey = self.c('Pot of Honey')
        s = self.scenario(boards=[[honey, self.exerted(self.geese), self.abuelita],
                                  [self.exerted(self.abuelita), self.geese, self.exerted(self.prince_ali)]])
        s = self.take(s, kind='activate')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [2, 4])
        theirs = self.settle(self.take(s, target=4))
        self.assertEqual(self.labels(theirs.players[0].discard), ['Pot of Honey'])
        theirs = self.end_turn(theirs)
        self.assertFalse(self.board(theirs, 1, 'Abuelita - Loving Grandmother').ready, 'stuck at their next turn')
        self.assertTrue(self.board(theirs, 1, 'Aladdin - Prince Ali').ready)
        theirs = self.end_turn(self.end_turn(theirs))
        self.assertTrue(self.board(theirs, 1, 'Abuelita - Loving Grandmother').ready, 'only that one turn')
        mine = self.end_turn(self.end_turn(self.settle(self.take(s, target=2))))
        self.assertFalse(self.board(mine, 0, 'Abigail & Amelia - Gossiping Geese').ready, 'your own: your next turn')
        empty = self.scenario(boards=[[honey, self.geese], [self.geese]])
        self.assertEqual(len(self.actions(empty, 'activate')), 1, 'legal with no target (1.7.7)')

    def test_potato_full_of_potential_enters_play_exerted(self):
        """6.7.9: it enters exerted (one plain play move); a character Potato Shifted onto it this turn enters
        exerted and drying (8.10.2, 8.10.8.6); it readies normally at the start of your next turn."""
        potato, posey = self.c('Potato'), self.c('Posey - Vampire Potato')
        s = self.scenario(hands=[[potato, posey], []], ink=(6, 0))
        self.assertEqual(self.actions(s, 'play'), [{'kind': 'play', 'index': 0, 'exerted': False}])
        s = self.settle(self.play(s, 'Potato'))
        self.assertFalse(self.board(s, 0, 'Potato').ready)
        shifted = self.settle(self.take(s, kind='shift_variant'))
        posey_now = self.board(shifted, 0, 'Posey - Vampire Potato')
        self.assertEqual((posey_now.ready, posey_now.dry), (False, False))
        self.assertTrue(self.board(self.end_turn(self.end_turn(s)), 0, 'Potato').ready)

    def test_potion_of_malice_suppressed_anger_puts_one_damage_counter_and_needs_1_ink(self):
        """Put, not dealt: Resist doesn't reduce it (8.8.3); exert + 1 ink paid in full (1.5.3, 4.4.3.4; an ink
        drop counts); usable the turn it's played (6.3.1.2); Ward excluded (8.15.1)."""
        potion = self.c('Potion of Malice')
        s = self.scenario(hands=[[potion], []], boards=[[self.geese], [self.abuelita, self.prince_ali, self.baloo]], ink=(4, 0))
        s = self.settle(self.play(s, 'Potion of Malice'))
        s = self.take(s, kind='activate', effect=0)
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 4])
        s = self.settle(self.take(s, target=4))
        self.assertEqual((self.board(s, 1, 'Baloo - Freight Pilot').damage, s.players[0].ready_ink), (1, 0))
        self.assertEqual(self.actions(s, 'activate'), [], 'exerted')
        broke = self.settle(self.play(self.scenario(hands=[[potion], []], boards=[[], [self.geese]], ink=(3, 0)), 'Potion of Malice'))
        self.assertEqual([a['effect'] for a in self.actions(broke, 'activate')], [1], 'no ink left for effect 0')
        drop = self.scenario(hands=[[potion], []], boards=[[], [self.geese]], ink=(3, 0))
        drop.players[0].ink_drops = 1
        drop = self.settle(self.play(drop, 'Potion of Malice'))
        self.assertIn({'effect': 0, 'drops': 1}, [{k: a.get(k) for k in ('effect', 'drops')} for a in self.actions(drop, 'activate')])

    def test_potion_of_malice_suppressed_anger_is_not_an_action_dealing_damage_for_merida_steady_aim(self):
        """Merida - Formidable Archer: 'Whenever one of your actions deals damage to an opposing character,
        deal 2 damage to that character.' An item's ability putting a counter is neither (8.8.3), so 1 counter
        only, whoever owns Merida (Rust adds 2 here: corpus-1/c06215, corpus-2/c06142, corpus-2/c09343)."""
        potion, merida = self.c('Potion of Malice'), self.c('Merida - Formidable Archer')
        for own, opposing, target in (([potion, merida], [self.callaghan], 3), ([potion], [merida], 2), ([potion], [merida, self.callaghan], 3)):
            with self.subTest(own=self.labels(own), opposing=self.labels(opposing)):
                s = self.scenario(boards=[own, opposing], ink=(1, 0))
                s = self.settle(self.take(self.take(s, kind='activate', effect=0), target=target))
                damaged = [b.damage for p in s.players for b in p.board if b.uid == target]
                self.assertEqual(damaged, [1])

    def test_potion_of_malice_mindless_rage_damaged_opposing_characters_gain_reckless_until_your_next_turn(self):
        """Each (not chosen: Ward doesn't stop it, 8.15.2) opposing damaged character at resolution (6.4.2.2);
        Reckless can't quest (8.7.2); gone at the start of your next turn (6.1.13.3); exert + banish cost."""
        potion = self.c('Potion of Malice')
        s = self.scenario(boards=[[potion, self.at(self.geese, damage=1)],
                                  [self.at(self.abuelita, damage=1), self.geese, self.at(self.prince_ali, damage=1), self.exerted(self.callaghan)]])
        s = self.settle(self.take(s, kind='activate', effect=1))
        self.assertEqual(self.labels(s.players[0].discard), ['Potion of Malice'])
        self.assertEqual([('Reckless' in self.e.keywords(s, b)) for b in s.players[1].board], [True, False, True, False])
        self.assertNotIn('Reckless', self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'))
        theirs = self.end_turn(s)
        self.assertEqual(sorted(a['source'] for a in self.actions(theirs, 'quest')), [4, 6])
        mine = self.end_turn(theirs)
        self.assertFalse(any('Reckless' in self.e.keywords(mine, b) for b in mine.players[1].board))

    def test_powhatans_staff_step_forward_next_character_enters_exerted_with_bodyguard_until_your_next_turn(self):
        """Exert + 1 ink (1.5.3); 'the next character you play this turn': an item played first doesn't use it,
        the character after it is normal; Bodyguard (8.3.3) lasts until the start of your next turn."""
        staff, honey = self.c("Powhatan's Staff"), self.c('Pot of Honey')
        self.assertEqual(self.actions(self.scenario(boards=[[staff], []]), 'activate'), [], 'needs 1 ink')
        s = self.scenario(hands=[[self.geese, self.abuelita, honey], []], boards=[[staff], [self.callaghan]], ink=(7, 0))
        s = self.settle(self.take(s, kind='activate'))
        self.assertEqual(s.players[0].ready_ink, 6)
        s = self.settle(self.play(s, 'Pot of Honey'))
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        geese = self.board(s, 0, 'Abigail & Amelia - Gossiping Geese')
        self.assertEqual((geese.ready, self.e.keywords(s, geese)), (False, {'Bodyguard': 1}))
        s = self.settle(self.play(s, 'Abuelita - Loving Grandmother'))
        abuelita = self.board(s, 0, 'Abuelita - Loving Grandmother')
        self.assertEqual((abuelita.ready, self.e.keywords(s, abuelita)), (True, {}))
        theirs = self.end_turn(s)
        self.assertEqual(self.kw(theirs, 0, 'Abigail & Amelia - Gossiping Geese'), {'Bodyguard': 1})
        self.assertEqual(self.kw(self.end_turn(theirs), 0, 'Abigail & Amelia - Gossiping Geese'), {})
        unused = self.end_turn(self.end_turn(self.settle(self.take(
            self.scenario(hands=[[], []], boards=[[staff], [self.callaghan]], decks=[[self.geese] * 4, [self.geese] * 4], ink=(2, 0)),
            kind='activate'))))
        unused = self.settle(self.play(unused, 'Abigail & Amelia - Gossiping Geese'))
        self.assertTrue(self.board(unused, 0, 'Abigail & Amelia - Gossiping Geese').ready, 'expired with the turn')

    def test_prototype_chem_ball_destabilize_needs_exert_and_2_ink_and_banishes_it(self):
        """[Cost] — Banish this item: exert + 2 ink paid in full (1.5.3); the banish happens as the effect."""
        ball = self.c('Prototype Chem Ball')
        self.assertEqual(self.actions(self.scenario(boards=[[ball, self.geese], []], ink=(1, 0)), 'activate'), [])
        s = self.settle(self.take(self.scenario(boards=[[ball, self.geese], []], ink=(2, 0)), kind='activate'), self.decline)
        self.assertEqual((self.labels(s.players[0].discard), s.players[0].ready_ink), (['Prototype Chem Ball'], 0))

    def test_prototype_chem_ball_enigma_burst_may_get_a_drop_if_you_do_your_character_gains_resist_1(self):
        """'During your turn, when this item is banished' (6.1.13.1); 'you may' (6.1.4); 'If you do' (6.1.5.1);
        'chosen character of yours'; until the start of your next turn (6.1.13.3)."""
        ball, flatten = self.c('Prototype Chem Ball'), self.c("I Find 'Em, I Flatten 'Em")
        s = self.take(self.take(self.scenario(boards=[[ball, self.geese, self.abuelita], [self.callaghan]], ink=(2, 0)),
                                kind='activate'), kind='resolve_action')
        self.assertEqual([a.get('skip', False) for a in self.actions(s)], [False, True])
        taken = self.take(s, kind='resolve', skip=None)
        self.assertEqual(sorted(a['target'] for a in self.actions(taken)), [2, 3], 'yours only')
        taken = self.settle(self.take(taken, target=2))
        self.assertEqual((taken.players[0].ink_drops, self.kw(taken, 0, 'Abigail & Amelia - Gossiping Geese')), (1, {'Resist': 1}))
        theirs = self.end_turn(taken)
        self.assertEqual(self.kw(theirs, 0, 'Abigail & Amelia - Gossiping Geese'), {'Resist': 1})
        self.assertEqual(self.kw(self.end_turn(theirs), 0, 'Abigail & Amelia - Gossiping Geese'), {})
        declined = self.settle(self.take(s, kind='resolve', skip=True))
        self.assertEqual((declined.players[0].ink_drops, declined.timed), (0, []))
        opposing_turn = self.scenario(hands=[[], [flatten]], boards=[[ball, self.geese], [self.callaghan]], ink=(0, 4), active=1)
        opposing_turn = self.play(opposing_turn, "I Find 'Em, I Flatten 'Em")
        self.assertEqual(opposing_turn.bag, [])
        opposing_turn = self.settle(opposing_turn)
        self.assertEqual((self.labels(opposing_turn.players[0].discard), opposing_turn.players[0].ink_drops), (['Prototype Chem Ball'], 0))


class Actions(AuditBase):
    def test_power_surge_each_player_puts_their_top_2_cards_into_their_inkwell_exerted(self):
        """Each player (6.7.6); facedown and exerted: ready ink unchanged; a 1-card deck gives as much as
        possible (6.7.2.3)."""
        surge = self.c('Power Surge')
        s = self.scenario(hands=[[surge], []], decks=[[self.abuelita, self.callaghan, self.geese], [self.prince_ali]], ink=(4, 2))
        s = self.settle(self.play(s, 'Power Surge'))
        inked = [[self.label(c) for c in p.inkwell if c != 'fixture:ink'] for p in s.players]
        self.assertEqual(inked, [['Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot'], ['Aladdin - Prince Ali']])
        self.assertEqual([(p.ready_ink, len(p.deck)) for p in s.players], [(0, 1), (2, 0)])

    def test_promising_lead_chosen_character_gets_plus1_lore_and_support_this_turn(self):
        """Chosen character (any player's, Ward excluded); Support (8.13.1) triggers when it quests;
        6.1.13.4 this turn."""
        lead = self.c('Promising Lead')
        s = self.scenario(hands=[[lead], []], boards=[[self.geese, self.abuelita], [self.callaghan, self.prince_ali]], ink=(2, 0))
        s = self.play(s, 'Promising Lead')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 3])
        s = self.settle(self.take(s, target=1))
        self.assertEqual((self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.stat(s, 0, 'Abigail & Amelia - Gossiping Geese', 'lore')),
                         ({'Support': 1}, 3))
        quested = self.take(s, kind='quest', source=1)
        self.assertEqual(quested.players[0].lore, 3)
        quested = self.settle(self.take(quested, kind='resolve', target=2))
        self.assertEqual(self.stat(quested, 0, 'Abuelita - Loving Grandmother', 'strength'), 5)
        theirs = self.end_turn(s)
        self.assertEqual((self.kw(theirs, 0, 'Abigail & Amelia - Gossiping Geese'), self.stat(theirs, 0, 'Abigail & Amelia - Gossiping Geese', 'lore')), ({}, 2))

    def _vision(self, deck, lore=(3, 3)):
        s = self.scenario(hands=[[self.c('Prophetic Vision')], []], boards=[[self.geese], [self.abuelita]],
                          decks=[deck, [self.geese] * 3], ink=(2, 0), lore=lore)
        return self.take(self.play(s, 'Prophetic Vision'), kind='resolve_action')

    def test_prophetic_vision_non_action_goes_to_the_bottom_then_drain_1_lore(self):
        """'Otherwise, put it on the bottom of your deck, then each opponent loses 1 lore and you gain 1 lore';
        a player can't go below 0 lore (1.11.1)."""
        s = self.settle(self._vision([self.abuelita, self.abuelita, self.callaghan]))
        revealed = s.public_events[-1]['card']
        self.assertEqual(s.players[0].deck[-1].instance, revealed.instance, 'on the bottom')
        self.assertEqual((s.players[0].lore, s.players[1].lore, s.shuffle_counter), (4, 2, 1))
        floor = self.settle(self._vision([self.abuelita] * 3, lore=(3, 0)))
        self.assertEqual((floor.players[0].lore, floor.players[1].lore), (4, 0))

    def test_prophetic_vision_revealed_action_may_be_played_for_free_and_then_no_lore_changes(self):
        """6.1.7 for free; the action resolves (6.7.8.1); release notes (Attack of the Vine!): no lore change
        when you play the revealed action."""
        faster = self.c("But I'm Much Faster")
        s = self._vision([faster] * 3)
        self.assertEqual(sorted(a['kind'] for a in self.actions(s)), ['vm_reveal_decline', 'vm_reveal_play'])
        played = self.settle(self.take(s, kind='vm_reveal_play'))
        self.assertEqual((played.players[0].lore, played.players[1].lore), (3, 3))
        self.assertEqual((self.labels(played.players[0].discard), len(played.players[0].deck)),
                         (['Prophetic Vision', "But I'm Much Faster"], 2))

    def test_prophetic_vision_declining_a_revealed_action_puts_it_on_the_bottom_and_drains(self):
        """Release notes (Attack of the Vine!), Prophetic Vision Q&A: 'If the revealed card isn't an action card or
        you reveal an action card and choose not to play it, that's when the lore gain and loss occur.'"""
        faster, chomp = self.c("But I'm Much Faster"), self.c('Chomp!')
        s = self._vision([faster, chomp, faster])
        revealed = s.public_events[-1]['card']
        declined = self.settle(self.take(s, kind='vm_reveal_decline'))
        self.assertEqual(declined.players[0].deck[-1].instance, revealed.instance)
        self.assertEqual((declined.players[0].lore, declined.players[1].lore, declined.players[0].hand), (4, 2, []))

    def test_protective_aura_your_floodborn_characters_gain_evasive_until_your_next_turn(self):
        """Your Floodborn only; applied to those in play at resolution (6.4.2.2): one played afterwards doesn't
        gain it; Evasive (8.6.1) stops a non-Evasive challenger on the opponent's turn; ends at the start of
        your next turn (6.1.13.3)."""
        aura, rock = self.c('Protective Aura'), self.c("Powerline - World's Greatest Rock Star")
        s = self.scenario(hands=[[aura, rock], []], boards=[[self.exerted(rock), self.geese], [self.exerted(rock), self.callaghan]], ink=(8, 0))
        s = self.settle(self.play(s, 'Protective Aura'))
        self.assertEqual([('Evasive' in self.e.keywords(s, b)) for p in s.players for b in p.board], [True, False, False, False])
        s = self.settle(self.play(s, "Powerline - World's Greatest Rock Star"))
        self.assertNotIn('Evasive', self.e.keywords(s, s.players[0].board[-1]))
        theirs = self.end_turn(s)
        self.assertEqual(self.actions(theirs, 'challenge'), [])
        mine = self.end_turn(theirs)
        self.assertNotIn('Evasive', self.e.keywords(mine, mine.players[0].board[0]))

    def test_pushing_boundaries_chosen_character_of_yours_takes_no_damage_while_challenging_and_get_a_drop(self):
        """'Chosen character of yours'; no damage while it challenges this turn (another challenger still takes
        damage); 'Get 1 ink drop' is a separate sentence (6.1.2), so it happens even with no character."""
        push = self.c('Pushing Boundaries')
        s = self.scenario(hands=[[push], []], boards=[[self.geese, self.callaghan],
                                                      [self.exerted(self.callaghan), self.exerted(self.abuelita)]], ink=(2, 0))
        s = self.play(s, 'Pushing Boundaries')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2])
        s = self.settle(self.take(s, target=1))
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.settle(self.take(s, kind='challenge', source=1, target=3))
        self.assertEqual((self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').damage, self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage), (0, 2))
        s = self.settle(self.take(s, kind='challenge', source=2, target=4))
        self.assertEqual(self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 3, 'only the chosen character')
        alone = self.settle(self.play(self.scenario(hands=[[push], []], boards=[[], [self.geese]], ink=(2, 0)), 'Pushing Boundaries'))
        self.assertEqual(alone.players[0].ink_drops, 1)

    def test_putting_it_all_together_chosen_opposing_character_cant_challenge_during_their_next_turn_draw(self):
        """Opposing, Ward excluded (8.15.1); the restriction covers their next turn only; 'Draw a card.' happens
        even without a legal choice (6.1.2, 1.7.7)."""
        together = self.c('Putting It All Together')
        s = self.scenario(hands=[[together], []], boards=[[self.exerted(self.geese)], [self.callaghan, self.abuelita, self.prince_ali]], ink=(2, 0))
        s = self.play(s, 'Putting It All Together')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [2, 3])
        s = self.settle(self.take(s, target=2))
        self.assertEqual(len(s.players[0].hand), 1)
        theirs = self.end_turn(s)
        self.assertEqual(sorted(a['source'] for a in self.actions(theirs, 'challenge')), [3, 4])
        later = self.end_turn(self.settle(self.take(self.end_turn(theirs), kind='quest', source=1)))
        self.assertIn(2, [a['source'] for a in self.actions(later, 'challenge')])
        nobody = self.play(self.scenario(hands=[[together], []], boards=[[], [self.prince_ali]], ink=(2, 0)), 'Putting It All Together')
        self.assertEqual(len(self.settle(nobody).players[0].hand), 1)


class PowerlineCards(AuditBase):
    def test_powerline_megastar_perfect_harmony_plus1_lore_per_other_own_singer(self):
        """'for each' in a static is counted continuously (6.1.8); other (6.1.6); only 'you have in play'."""
        mega, stage = self.c('Powerline - Megastar'), self.c('Powerline - Taking the Stage')
        cases = [([mega], [], [1]), ([mega, stage], [], [2, 1]), ([mega, stage, self.geese], [stage], [2, 1, 2]),
                 ([mega, mega], [], [2, 2]), ([mega, stage, stage], [], [3, 1, 1])]
        for own, opposing, lore in cases:
            with self.subTest(own=self.labels(own), opposing=self.labels(opposing)):
                s = self.scenario(boards=[own, opposing])
                self.assertEqual([self.e.stat(b, 'lore', s) for b in s.players[0].board], lore)

    def test_powerline_megastar_backup_singers_returns_a_singer_character_card_once_per_turn(self):
        """'whenever you play a song' (singing is playing it, 1.5.5.1); not the opponent's; mandatory; only
        character cards with Singer; resolves after the song (1.7.2); once during your turn (6.1.13.2)."""
        mega, stage = self.c('Powerline - Megastar'), self.c('Powerline - Taking the Stage')
        faster, chill, strike = self.c("But I'm Much Faster"), self.c('Sudden Chill'), self.c('Strike a Good Match')
        s = self.scenario(hands=[[faster, chill], [self.geese, self.geese]], boards=[[mega, self.geese], [self.abuelita]],
                          ink=(6, 0), discards=[[stage, self.abuelita, mega], []])
        s = self.take(self.play(s, "But I'm Much Faster"), kind='resolve_action', target=1)
        s = self.take(s, kind='resolve')
        offered = sorted(self.label(s.players[0].discard[a['index']]) for a in self.actions(s))
        self.assertEqual(offered, ['Powerline - Megastar', 'Powerline - Taking the Stage'])
        self.assertTrue(all(a['kind'] == 'vm_recover' for a in self.actions(s)), 'no "may"')
        s = self.settle(self.step(s, lambda a: self.label(s.players[0].discard[a['index']]) == 'Powerline - Taking the Stage'))
        self.assertEqual(self.labels(s.players[0].hand), ['Sudden Chill', 'Powerline - Taking the Stage'])
        s = self.settle(self.play(s, 'Sudden Chill'))
        self.assertEqual(self.labels(s.players[0].hand), ['Powerline - Taking the Stage'], 'once during your turn')
        sung = self.scenario(hands=[[strike], [self.geese]], boards=[[mega, self.geese], [self.abuelita]], discards=[[stage], []])
        sung = self.settle(self.take(sung, kind='sing', source=2))
        self.assertIn('Powerline - Taking the Stage', self.labels(sung.players[0].hand))
        theirs = self.scenario(hands=[[], [faster]], boards=[[mega], [self.abuelita]], ink=(0, 2), discards=[[stage], []], active=1)
        self.assertEqual(self.play(theirs, "But I'm Much Faster").bag, [])

    def test_powerline_megastar_backup_singers_without_a_singer_card_is_not_used_up(self):
        """6.1.13.2 and 6.1.1: with no Singer card in the discard it resolves with no effect, so a later song that
        turn can still return one (here Strike a Good Match discards the card before the trigger resolves)."""
        mega, stage = self.c('Powerline - Megastar'), self.c('Powerline - Taking the Stage')
        faster, strike = self.c("But I'm Much Faster"), self.c('Strike a Good Match')
        s = self.scenario(hands=[[faster, strike], [self.geese]], boards=[[mega, self.geese], [self.abuelita]], ink=(6, 0),
                          decks=[[stage, self.geese, self.geese, self.geese], [self.geese] * 4])
        s = self.settle(self.take(self.play(s, "But I'm Much Faster"), kind='resolve_action', target=1))
        self.assertEqual((self.labels(s.players[0].hand), s.resolved_counts), (['Strike a Good Match'], {}))
        s = self.take(self.play(s, 'Strike a Good Match'), kind='resolve_action')
        s = self.take(s, kind='discard_choice', indices=[0])  # discard the drawn Powerline - Taking the Stage
        self.assertIn('Powerline - Taking the Stage', self.labels(s.players[0].discard))
        s = self.settle(s)
        self.assertEqual(sorted(self.labels(s.players[0].hand)), ['Abigail & Amelia - Gossiping Geese', 'Powerline - Taking the Stage'])

    def test_powerline_musical_superstar_electric_move_rush_this_turn_only_after_you_played_a_song(self):
        """6.1.16.2 'If [condition], [effect]': a song played before or after he enters gives Rush (8.9.1, 4.6.4.1);
        a non-song action doesn't; 6.1.13.4 gone next turn."""
        star, faster, chomp = self.c('Powerline - Musical Superstar'), self.c("But I'm Much Faster"), self.c('Chomp!')
        s = self.scenario(hands=[[star, faster, chomp], []], boards=[[self.geese], [self.at(self.abuelita, ready=False, damage=1)]], ink=(6, 0))
        s = self.settle(self.play(s, 'Powerline - Musical Superstar'))
        self.assertEqual((self.kw(s, 0, 'Powerline - Musical Superstar'), [a['source'] for a in self.actions(s, 'challenge')]), ({}, [1]))
        not_song = self.settle(self.take(self.play(s, 'Chomp!'), kind='resolve_action'), self.decline)
        self.assertEqual(self.kw(not_song, 0, 'Powerline - Musical Superstar'), {})
        sung = self.settle(self.take(s, kind='sing', source=1))  # singing is playing the song (1.5.5.1)
        self.assertEqual(self.kw(sung, 0, 'Powerline - Musical Superstar'), {'Rush': 1})
        after = self.settle(self.play(s, "But I'm Much Faster"))
        self.assertEqual(self.kw(after, 0, 'Powerline - Musical Superstar'), {'Rush': 1})
        self.assertEqual(sorted(a['source'] for a in self.actions(after, 'challenge')), [1, 3])
        before = self.scenario(hands=[[star, faster], []], boards=[[self.geese], [self.exerted(self.abuelita)]], ink=(6, 0))
        before = self.settle(self.play(self.settle(self.play(before, "But I'm Much Faster")), 'Powerline - Musical Superstar'))
        self.assertEqual(self.kw(before, 0, 'Powerline - Musical Superstar'), {'Rush': 1})
        self.assertEqual(self.kw(self.end_turn(self.end_turn(before)), 0, 'Powerline - Musical Superstar'), {})

    def _mash_up(self, deck, hand=None):
        rock = self.c("Powerline - World's Greatest Rock Star")
        s = self.scenario(hands=[hand or [self.c("But I'm Much Faster")], [self.geese]], boards=[[rock, self.geese], [self.abuelita]],
                          decks=[deck, [self.geese] * 5])
        return s

    def test_powerline_worlds_greatest_rock_star_mash_up_plays_a_song_cost_9_or_less_from_the_top_4_for_free(self):
        """Only when he sings (another singer doesn't trigger it); look at 4; reveal a song with cost 9 or less
        (The Mob Song, cost 10, isn't offered) and play it for free (6.1.7); its effect resolves after MASH-UP
        finishes (6.7.8.1); the rest go on the bottom in any order."""
        faster, chill, mob = self.c("But I'm Much Faster"), self.c('Sudden Chill'), self.c('The Mob Song')
        s = self._mash_up([chill, mob, faster, self.geese, self.abuelita])
        self.assertEqual(self.take(s, kind='sing', source=2).bag, [], 'another singer')
        s = self.take(self.take(s, kind='sing', source=1), kind='resolve_action', target=2)
        s = self.take(s, kind='resolve')
        offered = sorted(self.label(s.players[0].deck[a['index']]) for a in self.actions(s, 'vm_reveal_play'))
        self.assertEqual(offered, ["But I'm Much Faster", 'Sudden Chill'])
        s = self.step(s, lambda a: a['kind'] == 'vm_reveal_play' and self.label(s.players[0].deck[a['index']]) == 'Sudden Chill')
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].discard), ["But I'm Much Faster", 'Sudden Chill'])
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail & Amelia - Gossiping Geese'], 'Sudden Chill resolved')
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Abuelita - Loving Grandmother')
        self.assertEqual(sorted(self.labels(s.players[0].deck)[1:]),
                         ['Abigail & Amelia - Gossiping Geese', "But I'm Much Faster", 'The Mob Song'])

    def test_powerline_worlds_greatest_rock_star_mash_up_declined_puts_all_4_on_the_bottom_and_is_not_used_up(self):
        """6.1.4 'may' declined: no song played; 'Put the rest on the bottom' still happens; not fully resolved,
        so the once-per-turn isn't used (6.1.13.2, 6.1.1)."""
        faster, chill, mob = self.c("But I'm Much Faster"), self.c('Sudden Chill'), self.c('The Mob Song')
        s = self._mash_up([chill, mob, faster, self.geese, self.abuelita])
        s = self.take(self.take(self.take(s, kind='sing', source=1), kind='resolve_action', target=2), kind='resolve')
        s = self.settle(self.take(s, kind='vm_reveal_decline'))
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Abuelita - Loving Grandmother')
        self.assertEqual((len(s.players[0].deck), s.resolved_counts), (5, {}))


class Characters(AuditBase):
    def test_preston_whitmore_price_of_progress_may_put_top_2_cards_into_your_discard(self):
        """6.1.4 may; as much as possible with a short deck (6.7.2.3)."""
        preston = self.c('Preston Whitmore - Expedition Financier')
        s = self.play(self.scenario(hands=[[preston], []], ink=(5, 0), decks=[[self.abuelita, self.callaghan, self.geese], [self.geese] * 3]),
                      'Preston Whitmore - Expedition Financier')
        milled = self.settle(s, self.accept)
        self.assertEqual((self.labels(milled.players[0].discard), self.labels(milled.players[0].deck)),
                         (['Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot'], ['Abigail & Amelia - Gossiping Geese']))
        self.assertEqual(self.settle(s, self.decline).players[0].discard, [])
        short = self.play(self.scenario(hands=[[preston], []], ink=(5, 0), decks=[[self.abuelita], [self.geese] * 3]),
                          'Preston Whitmore - Expedition Financier')
        self.assertEqual(self.labels(self.settle(short, self.accept).players[0].discard), ['Abuelita - Loving Grandmother'])

    def test_prince_charming_protector_of_the_realm_protective_presence_one_character_challenges_each_turn(self):
        """A static rule for every player (scope any): after one character has challenged this turn, no other
        character can (the same one, readied, still can); it counts a challenge made before he entered play;
        the next turn starts fresh."""
        charming, great = self.c('Prince Charming - Protector of the Realm'), self.c("It's Gonna Be Great!")
        s = self.scenario(hands=[[great], []], boards=[[self.callaghan, self.abuelita],
                                                       [charming, self.exerted(self.geese), self.exerted(self.geese), self.exerted(self.geese)]], ink=(2, 0))
        self.assertEqual(len(self.actions(s, 'challenge')), 6)
        s = self.settle(self.take(s, kind='challenge', source=1, target=4))
        self.assertEqual(self.actions(s, 'challenge'), [])
        again = self.settle(self.take(self.play(s, "It's Gonna Be Great!"), target=1))
        self.assertEqual(sorted({a['source'] for a in self.actions(again, 'challenge')}), [1])
        theirs = self.end_turn(s)
        self.assertEqual(len({a['source'] for a in self.actions(theirs, 'challenge')}), 3, 'a new turn: each ready character')
        late = self.scenario(hands=[[charming], []], boards=[[self.callaghan, self.abuelita], [self.exerted(self.geese), self.exerted(self.geese)]], ink=(7, 0))
        late = self.settle(self.play(self.settle(self.take(late, kind='challenge', source=1, target=3)), 'Prince Charming - Protector of the Realm'))
        self.assertEqual(self.actions(late, 'challenge'), [])

    def test_prince_phillip_vanquisher_of_foes_swift_and_sure_banishes_all_opposing_damaged_characters(self):
        """Not chosen, so Ward doesn't protect (8.15.2); characters only (a damaged location stays); yours stay;
        also when shifted (Shift 6 onto Prince Phillip)."""
        vanquisher, warden = self.c('Prince Phillip - Vanquisher of Foes'), self.c('Prince Phillip - Warden of the Woods')
        s = self.scenario(hands=[[vanquisher], []], boards=[[self.at(self.geese, damage=1), warden],
                                                            [self.at(self.abuelita, damage=1), self.at(self.prince_ali, damage=1),
                                                             self.callaghan, self.at(self.cove, damage=1)]], ink=(9, 0))
        played = self.settle(self.play(s, 'Prince Phillip - Vanquisher of Foes'))
        self.assertEqual(sorted(self.labels(played.players[1].discard)), ['Abuelita - Loving Grandmother', 'Aladdin - Prince Ali'])
        self.assertEqual(self.board_labels(played, 1), ['Abigail Callaghan - Seasoned Test Pilot', 'Hidden Cove - Tranquil Haven'])
        self.assertEqual(self.board(played, 0, 'Abigail & Amelia - Gossiping Geese').damage, 1)
        shifted = self.scenario(hands=[[vanquisher], []], boards=[[warden], [self.at(self.abuelita, damage=1)]], ink=(6, 0))
        shifted = self.settle(self.take(shifted, kind='shift'))
        self.assertEqual(self.labels(shifted.players[1].discard), ['Abuelita - Loving Grandmother'])

    def test_prince_phillip_warden_of_the_woods_shining_beacon_your_other_heroes_gain_ward(self):
        """Your other Hero characters (not himself, not a non-Hero, not the opponent's Hero) gain Ward: the
        opponent can't choose them (8.15.1), you still can."""
        warden, eric = self.c('Prince Phillip - Warden of the Woods'), self.c('Prince Eric - Dashing and Brave')
        naveen, pus = self.c('Prince Naveen - Penniless Royal'), self.c('Poor Unfortunate Souls')
        s = self.scenario(hands=[[pus], [pus]], boards=[[warden, eric, naveen, self.geese], [eric]], ink=(2, 2))
        self.assertEqual([('Ward' in self.e.keywords(s, b)) for p in s.players for b in p.board], [False, True, False, False, False])
        mine = self.play(s, 'Poor Unfortunate Souls')
        self.assertEqual(self.target_labels(mine), ['Abigail & Amelia - Gossiping Geese', 'Prince Eric - Dashing and Brave',
                                                    'Prince Eric - Dashing and Brave'])
        s.active = 1
        theirs = self.play(s, 'Poor Unfortunate Souls')
        self.assertEqual(sorted(a['target'] for a in self.actions(theirs)), [4, 5], "their own Eric and your Geese only")

    def test_priscilla_not_so_secret_crush_enters_play_exerted(self):
        """6.7.9 / 4.3.3: applied as she enters (one plain play move, RULES-CHECK A2)."""
        s = self.scenario(hands=[[self.c('Priscilla - Efficient Clerk')], []], ink=(3, 0))
        self.assertEqual(self.actions(s, 'play'), [{'kind': 'play', 'index': 0, 'exerted': False}])
        self.assertFalse(self.board(self.settle(self.play(s, 'Priscilla - Efficient Clerk')), 0, 'Priscilla - Efficient Clerk').ready)

    def test_priscilla_filing_system_may_look_at_2_one_to_hand_the_other_into_the_inkwell_exerted(self):
        """6.1.4 may; your choice of which card goes to hand; the other is inked facedown and exerted, which isn't
        the once-per-turn ink action (4.2.3.2); one card left: it goes to hand."""
        priscilla = self.c('Priscilla - Efficient Clerk')
        s = self.scenario(hands=[[self.geese], []], boards=[[priscilla], []], decks=[[self.abuelita, self.callaghan, self.geese], [self.geese] * 3], ink=(1, 0))
        s = self.take(s, kind='quest')
        self.assertEqual([a.get('skip', False) for a in self.actions(s)], [False, True])
        self.assertEqual(self.settle(self.take(s, kind='resolve', skip=True)).players[0].deck[0], s.players[0].deck[0])
        s = self.take(s, kind='resolve', skip=None)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_reveal_take' and self.label(s.players[0].deck[a['index']]) == 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual([self.label(c) for c in s.players[0].inkwell if c != 'fixture:ink'], ['Abuelita - Loving Grandmother'])
        self.assertEqual((s.players[0].ready_ink, s.players[0].inked, len(self.actions(s, 'ink'))), (1, False, 2))
        short = self.scenario(boards=[[priscilla], []], decks=[[self.abuelita], [self.geese] * 3])
        short = self.settle(self.take(self.take(short, kind='quest'), kind='resolve', skip=None))
        self.assertEqual((self.labels(short.players[0].hand), len(short.players[0].inkwell)), (['Abuelita - Loving Grandmother'], 0))

    def test_priya_mangal_immovable_fan_back_off_may_give_chosen_character_minus2_strength_until_your_next_turn(self):
        """6.1.4 may; any chosen character (herself included), Ward excluded; until the start of your next turn
        (6.1.13.3); strength shows as 0 at most (6.6.2)."""
        fan = self.c('Priya Mangal - Immovable Fan')
        s = self.play(self.scenario(hands=[[fan], []], boards=[[self.geese], [self.callaghan, self.prince_ali]], ink=(2, 0)), 'Priya Mangal - Immovable Fan')
        self.assertEqual(sorted((a.get('target') or 0, a.get('skip', False)) for a in self.actions(s)),
                         [(0, True), (1, False), (2, False), (4, False)])
        hit = self.settle(self.take(s, kind='resolve', target=2))
        self.assertEqual(self.stat(hit, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 5)
        hit = self.end_turn(hit)
        self.assertEqual(self.stat(hit, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 5, 'through their turn')
        self.assertEqual(self.stat(self.end_turn(hit), 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 7)
        self.assertEqual(self.settle(self.take(s, kind='resolve', skip=True)).timed, [])

    def test_priya_mangal_serious_music_lover_this_is_my_jam_gain_1_lore_if_a_song_is_in_your_discard(self):
        """6.2.4 secondary 'if' checked on resolution; your discard only; an action that isn't a song doesn't count."""
        lover, strike, chomp = self.c('Priya Mangal - Serious Music Lover'), self.c('Strike a Good Match'), self.c('Chomp!')
        for own, opposing, lore in (([strike], [], 4), ([chomp, self.geese], [strike], 3), ([], [], 3)):
            with self.subTest(own=self.labels(own), opposing=self.labels(opposing)):
                s = self.scenario(hands=[[lover], []], ink=(2, 0), lore=(3, 3), discards=[own, opposing])
                s = self.settle(self.play(s, 'Priya Mangal - Serious Music Lover'))
                self.assertEqual((s.players[0].lore, s.players[1].lore), (lore, 3))

    def test_pterodactyl_janie_doll_double_transplant_drains_1_lore_only_when_banished_during_your_turn(self):
        """6.1.13.1 'During your turn'; each opponent loses 1 (not below 0, 1.11.1), you gain 1."""
        janie = self.c("Pterodactyl Janie Doll - Sid's Toy")
        s = self.take(self.scenario(boards=[[janie], [self.exerted(self.abuelita)]], lore=(3, 3)), kind='challenge')
        self.assertEqual(len(s.bag), 1)
        s = self.settle(s)
        self.assertEqual((s.players[0].lore, s.players[1].lore), (4, 2))
        theirs = self.settle(self.take(self.scenario(boards=[[self.exerted(janie)], [self.abuelita]], lore=(3, 3), active=1), kind='challenge'))
        self.assertEqual((theirs.players[0].lore, theirs.players[1].lore, self.labels(theirs.players[0].discard)),
                         (3, 3, ["Pterodactyl Janie Doll - Sid's Toy"]))
        floor = self.settle(self.take(self.scenario(boards=[[janie], [self.exerted(self.abuelita)]], lore=(3, 0)), kind='challenge'))
        self.assertEqual((floor.players[0].lore, floor.players[1].lore), (4, 0))

    def test_pudge_controls_the_weather_good_friend_free_play_with_your_character_named_lilo(self):
        """6.1.16.2; for free is an alternate cost (1.5.5.3) next to the normal one; 'you have' (an opposing
        Lilo doesn't count); a dual-name card counts as named Lilo (5.2.6.1)."""
        pudge, lilo, duo = self.c('Pudge - Controls the Weather'), self.c('Lilo - Bundled Up'), self.c('Lilo & Stitch - Fun-Loving Friends')
        kinds = lambda s: sorted(a['kind'] for a in self.actions(s) if a['kind'] in ('play', 'play_rule'))
        self.assertEqual(kinds(self.scenario(hands=[[pudge], []], boards=[[lilo], []])), ['play_rule'])
        self.assertEqual(kinds(self.scenario(hands=[[pudge], []], boards=[[duo], []])), ['play_rule'])
        self.assertEqual(kinds(self.scenario(hands=[[pudge], []], boards=[[], [lilo]])), [])
        self.assertEqual(kinds(self.scenario(hands=[[pudge], []], boards=[[lilo], []], ink=(2, 0))), ['play', 'play_rule'])
        free = self.settle(self.take(self.scenario(hands=[[pudge], []], boards=[[lilo], []], ink=(2, 0)), kind='play_rule'))
        self.assertEqual((self.board_labels(free, 0), free.players[0].ready_ink), (['Lilo - Bundled Up', 'Pudge - Controls the Weather'], 2))

    def test_pumbaa_winter_warthog_shake_things_up_each_opponent_chooses_and_discards_a_card(self):
        """The opponent makes the choice (6.1.1 example: 'each opponent chooses and discards'); an empty hand
        discards nothing."""
        pumbaa = self.c('Pumbaa - Winter Warthog')
        s = self.take(self.play(self.scenario(hands=[[pumbaa], [self.abuelita, self.callaghan]], ink=(6, 0)), 'Pumbaa - Winter Warthog'), kind='resolve')
        self.assertEqual((s.selection['player'], self.actions(s)), (1, [{'kind': 'discard_choice', 'indices': [0]},
                                                                        {'kind': 'discard_choice', 'indices': [1]}]))
        s = self.settle(self.take(s, indices=[1]))
        self.assertEqual((self.labels(s.players[1].hand), self.labels(s.players[1].discard)),
                         (['Abuelita - Loving Grandmother'], ['Abigail Callaghan - Seasoned Test Pilot']))
        empty = self.settle(self.play(self.scenario(hands=[[pumbaa], []], ink=(6, 0)), 'Pumbaa - Winter Warthog'))
        self.assertEqual(empty.players[1].discard, [])

    def test_quackerjack_evil_design_mills_4_then_may_deal_1_damage_per_item_milled_to_chosen_character(self):
        """6.2.6 two trigger conditions (play and quest); 'for each' counted once (6.1.8) into one damage amount
        that Resist reduces once (6.7.2.2, 8.8.1); may (6.1.4); a short deck mills as much as possible."""
        jack, honey, potato = self.c('Quackerjack - Loony Toymaker'), self.c('Pot of Honey'), self.c('Potato')
        s = self.scenario(hands=[[jack], []], boards=[[], [self.callaghan, self.baloo, self.prince_ali]],
                          decks=[[honey, self.geese, potato, honey, self.abuelita], [self.geese] * 3], ink=(5, 0))
        s = self.take(self.play(s, 'Quackerjack - Loony Toymaker'), kind='resolve')
        self.assertEqual(self.labels(s.players[0].discard), ['Pot of Honey', 'Abigail & Amelia - Gossiping Geese', 'Potato', 'Pot of Honey'])
        self.assertEqual(self.settle(self.take(s, kind='vm_optional', accept=False)).players[1].board[1].damage, 0)
        s = self.take(s, kind='vm_optional', accept=True)
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 4], 'Ward excluded')
        s = self.settle(self.take(s, target=2))
        self.assertEqual(self.board(s, 1, 'Baloo - Freight Pilot').damage, 2, '3 items, Resist +1')
        quest = self.scenario(boards=[[jack], [self.callaghan]], decks=[[honey, potato], [self.geese] * 3])
        quest = self.settle(self.take(self.take(self.take(quest, kind='quest'), kind='resolve'), kind='vm_optional', accept=True))
        self.assertEqual((self.labels(quest.players[0].discard), quest.players[0].lore), (['Pot of Honey', 'Potato'], 2))


if __name__ == '__main__':
    unittest.main()
