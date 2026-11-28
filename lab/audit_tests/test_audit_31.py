"""Card-by-card rules audit, batch 31 (The Frozen Vine - Monstrous Plant .. The Vine - Towering Stalk).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings about the Rust engine are in data/audit-notes/31.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_31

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
BATCH = BATCHES / '31.txt'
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
    def baloo(self):  # vanilla 2-cost 2/4, lore 1
        return self.c('Baloo - Laid-Back Bear')

    @property
    def prince_ali(self):  # Ward, 2/2
        return self.c('Aladdin - Prince Ali')

    @property
    def frozone(self):  # Frozone - Super Slick: Evasive only, 2/2
        return self.c('Frozone - Super Slick')

    @property
    def li_shang(self):  # Li Shang - Valiant Leader: Floodborn, only Shift 4, 9/5
        return self.c('Li Shang - Valiant Leader')

    @property
    def agrabah(self):  # Agrabah - Marketplace: vanilla location, move cost 1, willpower 5
        return self.c('Agrabah - Marketplace')

    @property
    def tundratown(self):  # Zootopia - Tundratown: vanilla location, move cost 1, willpower 5
        return self.c('Zootopia - Tundratown')

    @property
    def cannons(self):  # Fire the Cannons!: 1-cost action, deal 2 damage to chosen character
        return self.c('Fire the Cannons!')

    @property
    def smash(self):  # Smash: 3-cost action, deal 3 damage to chosen character
        return self.c('Smash')

    @staticmethod
    def at(card, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': card, 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

    def exerted(self, card, location_uid=None, **extra):
        return self.at(card, location_uid, ready=False, **extra)

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None, active=0,
                 filler=True):
        fill = [self.geese] * 6 if filler else []
        s = self.e.scenario(hands=hands, boards=boards, decks=decks if decks is not None else [fill, list(fill)],
                            ink=ink, lore=lore)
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

    def plays(self, s, label):
        return [a for a in self.actions(s, 'play') if self.hand_label(s, a) == label]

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

    def stat(self, s, seat, label, name):
        return self.e.stat(self.board(s, seat, label), name, s)

    def kw(self, s, seat, label):
        return self.e.keywords(s, self.board(s, seat, label))

    def uid(self, s, seat, label):
        return self.board(s, seat, label).uid

    def damage(self, s, seat, label):
        return self.board(s, seat, label).damage

    def strengths(self, s, seat):
        return [self.e.stat(b, 'strength', s) for b in s.players[seat].board]


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

    # [Classification] Shift is compiled as a shift_option static (8.10.8.1), not as a keyword entry.
    CLASSIFICATION_SHIFT = {'The Madrigal Family - Every Generation': ('Madrigal', 3),
                            'The Vine - Towering Stalk': ('Floodborn', 7)}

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
                if label in self.CLASSIFICATION_SHIFT:
                    classification, amount = self.CLASSIFICATION_SHIFT[label]
                    self.assertEqual(keywords.pop(f'{classification} Shift'), amount)
                    rule = next(r for r in c['statics'] if r['static'] == 'shift_option')
                    self.assertEqual((rule['filter'], rule['amount']),
                                     ({'type': 'Character', 'classification': classification}, amount))
                self.assertEqual(rust[label]['type'], p['type'])
                self.assertEqual(c['keywords'], keywords)
                self.assertEqual(rust[label]['keywords'], keywords)

    def test_rust_export_carries_the_same_programs_as_the_python_catalog(self):
        """Both engines read one compiled program per card; only documentation fields differ."""
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        docs = ('source_text', 'ontology_effect', 'ruling')
        strip = lambda rows: [{k: v for k, v in r.items() if k not in docs} for r in rows]
        for label in [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]:
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual(rust[label]['effects'], strip(c['effects']))
                self.assertEqual(rust[label]['statics'], strip(c['statics']))

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        """Vanilla: Heartless Devil, Irate Chef, The Prince, Regal Monarch, The Sultan.
        Keyword only: Relentless Spirit (Bodyguard), The Huntsman (Ward)."""
        expected = {
            'The Horned King - Heartless Devil': {},
            'The Irate Chef - Meat Hut Cook': {},
            'The Prince - Searching for His Love': {},
            'The Queen - Regal Monarch': {},
            'The Sultan - Playful Monarch': {},
            'The Headless Horseman - Relentless Spirit': {'Bodyguard': 1},
            "The Huntsman - On the Queen's Orders": {'Ward': 1},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], keywords))

    def test_keyword_numbers_on_cards_with_other_abilities(self):
        """Shift 5 (Cursed Rider), Shift 2 (Wicked Ruler), Support (Conceited Ruler), Sing Together 10 (The Mob Song)."""
        expected = {
            'The Headless Horseman - Cursed Rider': {'Shift': 5},
            'The Horned King - Wicked Ruler': {'Shift': 2},
            'The Queen - Conceited Ruler': {'Support': 1},
            'The Mob Song': {'Sing Together': 10},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                self.assertEqual(self.e.cards[self.c(label)]['keywords'], keywords)


# =====================================================================================================
class Locations(AuditBase):
    def test_the_frozen_vine_persistent_problem_returns_to_hand_only_with_an_exerted_character_here(self):
        """'When this location is banished, if there was an exerted character here, return this card from
        your discard to your hand.' The 'if' is checked on resolution (6.2.4) against the location as it left
        play (6.7.7, 7.4.3): an exerted character here counts; a ready one here, or an exerted one elsewhere,
        does not."""
        vine = self.c('The Frozen Vine - Monstrous Plant')
        cases = (([vine, self.exerted(self.geese, 1)], True),
                 ([vine, self.at(self.geese, 1)], False),
                 ([vine, self.exerted(self.geese)], False))
        for board, returned in cases:
            with self.subTest(board=board[1:]):
                s = self.scenario(boards=[board, [self.callaghan]], active=1)
                s = self.settle(self.take(s, kind='challenge', target=1))
                self.assertNotIn('The Frozen Vine - Monstrous Plant', self.board_labels(s, 0))
                self.assertEqual(self.labels(s.players[0].hand), ['The Frozen Vine - Monstrous Plant'] if returned else [])
                self.assertEqual(self.labels(s.players[0].discard), [] if returned else ['The Frozen Vine - Monstrous Plant'])

    def test_the_great_illuminary_characters_here_gain_exert_to_draw_a_card(self):
        """'Characters gain "⟳ — Draw a card" while here' (6.1.13.5): only characters at this location; a
        character's ⟳ ability needs it dry and ready (6.3.1.1, 4.4); an empty deck draws nothing."""
        lab = self.c('The Great Illuminary - Abandoned Laboratory')
        s = self.scenario(boards=[[lab, self.at(self.abuelita, 1), self.abuelita, self.exerted(self.baloo, 1),
                                   {'card': self.callaghan, 'dry': False, 'location': 1}], []],
                          decks=[[self.callaghan, self.baloo], [self.geese]], ink=(1, 0))
        self.assertEqual(self.actions(s, 'activate'), [{'kind': 'activate', 'source': 2, 'effect': 0}])
        used = self.settle(self.take(s, kind='activate', source=2))
        self.assertEqual(self.labels(used.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertFalse(used.players[0].board[1].ready)
        self.assertEqual(self.actions(used, 'activate'), [])
        moved = self.settle(self.take(s, kind='move', source=3, target=1))
        self.assertEqual(sorted(a['source'] for a in self.actions(moved, 'activate')), [2, 3])
        empty = self.scenario(boards=[[], [lab, self.at(self.geese, 1)]], decks=[[self.geese], []], active=1)
        empty = self.settle(self.take(empty, kind='activate', source=2))
        self.assertEqual((empty.players[1].hand, empty.winner), ([], None))

    def test_the_island_of_nomanisan_research_and_development_robots_here_get_plus1_strength_and_willpower(self):
        """'Robot characters get +1 ¤ and +1 ⛉ while here': Robots here only (6.1.13.5), on either player's copy."""
        island, v8 = self.c("The Island of Nomanisan - Syndrome's Headquarters"), self.c('Omnidroid - V.8')
        s = self.scenario(boards=[[island, self.at(v8, 1), v8, self.at(self.geese, 1)], [island, self.at(v8, 5)]])
        mine = [(self.e.stat(b, 'strength', s), self.e.stat(b, 'willpower', s)) for b in s.players[0].board[1:]]
        self.assertEqual(mine, [(3, 3), (2, 2), (2, 2)])
        opposing = s.players[1].board[1]
        self.assertEqual((self.e.stat(opposing, 'strength', s), self.e.stat(opposing, 'willpower', s)), (3, 3))

    def nomanisan_board(self):
        island, big_nose = self.c("The Island of Nomanisan - Syndrome's Headquarters"), self.c('Big Nose - Lovesick Poet')
        return self.scenario(boards=[[island, self.at(self.callaghan, 1), self.at(self.abuelita, 1), self.geese],
                                     [self.exerted(self.geese), self.exerted(self.geese), self.baloo, self.prince_ali,
                                      self.exerted(big_nose), self.agrabah]])

    def test_the_island_of_nomanisan_cheap_shot_may_deal_2_to_chosen_character_once_during_your_turn(self):
        """CHEAP SHOT: a character here banishes another character in a challenge -> 'you may deal 2 damage to
        chosen character' (any side; Ward excluded, 8.15.1). 'Once during your turn' (6.1.13.2) counts only a
        fully resolved use: a declined use leaves it available (6.1.1, 6.1.4)."""
        s = self.take(self.nomanisan_board(), kind='challenge', source=2, target=5)
        options = self.actions(s)
        self.assertEqual(sorted(a['target'] for a in options if 'target' in a), [2, 3, 4, 6, 7, 9])  # not Ward (8)
        self.assertIn({'kind': 'resolve', 'index': 0, 'skip': True}, options)
        s = self.settle(self.take(s, kind='resolve', index=0, target=7))
        self.assertEqual(self.damage(s, 1, 'Baloo - Laid-Back Bear'), 2)
        s = self.take(s, kind='challenge', source=3, target=6)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        self.assertEqual(self.damage(self.settle(s), 1, 'Baloo - Laid-Back Bear'), 2)
        declined = self.take(self.nomanisan_board(), kind='challenge', source=2, target=5)
        declined = self.settle(self.take(declined, kind='resolve', index=0, skip=True))
        declined = self.take(declined, kind='challenge', source=3, target=6)
        self.assertIn({'kind': 'resolve', 'index': 0, 'target': 7}, self.actions(declined))

    def test_the_island_of_nomanisan_cheap_shot_needs_your_turn_a_banisher_here_and_a_character_victim(self):
        """'while here' is the banishing character (6.1.13.6, the Thebes example); the victim must be a
        character; on the opponent's turn the controller's copy does not trigger. A challenger here that is
        banished together with its victim still triggers it (7.4.3)."""
        island = self.c("The Island of Nomanisan - Syndrome's Headquarters")
        not_here = self.take(self.nomanisan_board(), kind='challenge', source=4, target=5)
        self.assertEqual(not_here.bag, [])
        location = self.take(self.nomanisan_board(), kind='challenge', source=2, target=10)
        self.assertNotIn('Agrabah - Marketplace', self.board_labels(location, 1))
        self.assertEqual(location.bag, [])
        both = self.scenario(boards=[[island, self.at(self.abuelita, 1)], [self.exerted(self.abuelita), self.baloo]])
        both = self.take(both, kind='challenge', source=2, target=3)
        self.assertEqual((self.board_labels(both, 0)[1:], self.board_labels(both, 1)), ([], ['Baloo - Laid-Back Bear']))
        self.assertEqual(self.labels(q['card'] for q in both.bag), ["The Island of Nomanisan - Syndrome's Headquarters"])
        their_turn = self.scenario(boards=[[island, self.exerted(self.callaghan, 1)], [self.geese]], active=1)
        their_turn = self.take(their_turn, kind='challenge', source=3, target=2)
        self.assertEqual((self.board_labels(their_turn, 1), their_turn.bag), ([], []))


# =====================================================================================================
class Actions(AuditBase):
    def test_the_games_afoot_moves_up_to_2_of_your_characters_free_and_that_location_gains_resist_2(self):
        """Up to 2 of your characters (exerted ones too) to one of your locations (4.7.1) for free (no ink,
        4.7.3.2); 'That location gains Resist +2 until the start of your next turn' (6.1.13.3, 8.8.1): it
        reduces a challenge on the opponent's turn and is gone at the start of yours. No location: nothing."""
        afoot, bagheera = self.c("The Game's Afoot!"), self.c('Bagheera - Cautious Explorer')
        s = self.scenario(hands=[[afoot], []], ink=(2, 0),
                          boards=[[self.agrabah, self.tundratown, self.geese, self.abuelita, self.at(self.baloo, 2),
                                   self.exerted(self.prince_ali)], [self.agrabah, bagheera]])
        s = self.take(self.play(s, "The Game's Afoot!"), kind='resolve_action')
        self.assertEqual([a.get('target') for a in self.actions(s)], [3, 4, 5, 6, None])  # your characters, then finish
        s = self.take(self.take(s, kind='vm_move_character', target=3), kind='vm_move_character', target=6)
        self.assertEqual(self.actions(s), [{'kind': 'vm_move_location', 'target': 1}, {'kind': 'vm_move_location', 'target': 2}])
        s = self.settle(self.take(s, kind='vm_move_location', target=1))
        self.assertEqual([b.location for b in s.players[0].board[2:]], [1, None, 2, 1])
        self.assertEqual(s.players[0].ready_ink, 0)  # 2 for the action, 0 for the moves
        self.assertEqual((self.kw(s, 0, 'Agrabah - Marketplace'), self.kw(s, 0, 'Zootopia - Tundratown'),
                          self.kw(s, 1, 'Agrabah - Marketplace')), ({'Resist': 2}, {}, {}))
        s = self.end_turn(s)
        challenged = self.settle(self.take(s, kind='challenge', source=8, target=1))
        self.assertEqual(self.damage(challenged, 0, 'Agrabah - Marketplace'), 2)  # 4 - 2
        self.assertEqual(self.kw(self.end_turn(s), 0, 'Agrabah - Marketplace'), {})
        no_location = self.scenario(hands=[[afoot], []], boards=[[self.geese], [self.agrabah]], ink=(2, 0))
        no_location = self.settle(self.play(no_location, "The Game's Afoot!"))
        self.assertEqual((no_location.players[0].board[0].location, self.kw(no_location, 1, 'Agrabah - Marketplace')), (None, {}))

    def test_the_horseman_strikes_draws_then_may_banish_chosen_character_with_evasive(self):
        """6.1.2: draw first; 'You may' (6.1.4) banish 'chosen character with Evasive': either side, only
        Evasive (granted Evasive counts), never an opposing Ward character (8.15.1)."""
        strikes, feather = self.c('The Horseman Strikes!'), self.c('The Magic Feather')
        s = self.scenario(hands=[[strikes], []], boards=[[self.frozone, self.geese], [self.frozone, self.abuelita]],
                          decks=[[self.callaghan], [self.geese]], ink=(3, 0))
        s = self.take(self.play(s, 'The Horseman Strikes!'), kind='resolve_action')
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot'])
        declined = self.settle(self.take(s, kind='vm_optional', accept=False))
        self.assertEqual(len(declined.players[0].board) + len(declined.players[1].board), 4)
        s = self.take(s, kind='vm_optional', accept=True)
        self.assertEqual(self.actions(s), [{'kind': 'vm_target', 'target': 1}, {'kind': 'vm_target', 'target': 3}])
        s = self.settle(self.take(s, kind='vm_target', target=3))
        self.assertEqual(self.board_labels(s, 1), ['Abuelita - Loving Grandmother'])
        ward = self.scenario(hands=[[strikes], [feather]], boards=[[self.geese], [self.prince_ali, self.abuelita]],
                             decks=[[self.callaghan] * 3, [self.geese] * 3], ink=(3, 2), active=1)
        ward = self.end_turn(self.settle(self.play(ward, 'The Magic Feather')))
        self.assertEqual(self.kw(ward, 1, 'Aladdin - Prince Ali'), {'Ward': 1, 'Evasive': 1})
        ward = self.take(self.take(self.play(ward, 'The Horseman Strikes!'), kind='resolve_action'), kind='vm_optional', accept=True)
        self.assertEqual(self.actions(ward), [{'kind': 'vm_target', 'no_target': True}])

    def test_the_mob_song_deals_3_damage_to_up_to_3_chosen_characters_and_or_locations(self):
        """'up to 3 chosen' (6.1.3: distinct, 0 allowed) characters and/or locations of either player; opposing
        Ward can't be chosen (8.15.1); cost 10 paid in full when not sung (1.5.3)."""
        song = self.c('The Mob Song')
        self.assertEqual(self.plays(self.scenario(hands=[[song], []], ink=(9, 0)), 'The Mob Song'), [])
        s = self.scenario(hands=[[song], []], ink=(10, 0),
                          boards=[[self.geese, self.agrabah], [self.callaghan, self.prince_ali, self.tundratown, self.baloo]])
        s = self.take(self.play(s, 'The Mob Song'), kind='resolve_action')
        self.assertEqual([a.get('target') for a in self.actions(s)], [None, 1, 2, 3, 5, 6])  # finish, then no Ward (4)
        for target in (2, 3, 5):
            s = self.take(s, kind='vm_damage_choose', target=target)
        s = self.settle(s)
        self.assertEqual([b.damage for b in s.players[0].board], [0, 3])
        self.assertEqual([b.damage for b in s.players[1].board], [3, 0, 3, 0])
        none = self.scenario(hands=[[song], []], boards=[[self.geese], [self.callaghan]], ink=(10, 0))
        none = self.settle(self.take(self.take(self.play(none, 'The Mob Song'), kind='resolve_action'), kind='vm_damage_finish'))
        self.assertEqual(none.players[1].board[0].damage, 0)

    def test_the_terror_that_flaps_in_the_night_deals_2_or_3_with_your_darkwing_duck(self):
        """'chosen opposing character' (Ward excluded); 'If you have a character named Darkwing Duck in play,
        deal 3 damage instead' (6.5.1.1): your own Darkwing Duck of any version, a dual name counts, an opposing
        one does not."""
        terror = self.c('The Terror That Flaps in the Night')
        crime_fighter = self.c('Darkwing Duck - Crime Fighter')
        duo = self.c("Darkwing Duck & Launchpad - St. Canard's Finest")
        cases = (([self.geese], [self.callaghan, self.prince_ali], 2), ([crime_fighter], [self.callaghan], 3),
                 ([self.geese], [crime_fighter, self.callaghan], 2), ([duo], [self.callaghan], 3))
        for mine, theirs, amount in cases:
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                s = self.scenario(hands=[[terror], []], boards=[mine, theirs], ink=(2, 0))
                s = self.take(self.play(s, 'The Terror That Flaps in the Night'), kind='resolve_action')
                pilot = self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
                self.assertIn({'kind': 'vm_target', 'target': pilot}, self.actions(s))
                self.assertNotIn(self.prince_ali, [self.e.find(s, a['target'])[1].card for a in self.actions(s)])
                s = self.settle(self.take(s, kind='vm_target', target=pilot))
                self.assertEqual(self.damage(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'), amount)


# =====================================================================================================
class HeadlessHorseman(AuditBase):
    def test_cursed_rider_witching_hour_draw_3_discard_3_at_random_then_2_damage_per_action_discarded(self):
        """Each player draws 3, then discards 3 at random (6.7.6.1: active player first, effect by effect);
        'Choose an opposing character' (a choice: Ward excluded, 8.15.1) takes 2 damage for each action card
        discarded by either player this way (6.1.8, counted once)."""
        rider, manny = self.c('The Headless Horseman - Cursed Rider'), self.c('Headless Manhorse - Manny')
        s = self.scenario(hands=[[rider], []], boards=[[], [manny, self.prince_ali, self.geese]], ink=(8, 0),
                          decks=[[self.smash, self.cannons, self.geese, self.abuelita],
                                 [self.smash, self.geese, self.geese, self.abuelita]])
        s = self.take(self.play(s, 'The Headless Horseman - Cursed Rider'), kind='resolve', index=0)
        self.assertEqual((s.players[0].hand, s.players[1].hand), ([], []))
        self.assertEqual(self.labels(s.players[0].discard), ['Smash', 'Fire the Cannons!', 'Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(self.labels(s.players[1].discard), ['Smash'] + ['Abigail & Amelia - Gossiping Geese'] * 2)
        self.assertEqual(self.actions(s), [{'kind': 'vm_target', 'target': 1}, {'kind': 'vm_target', 'target': 3}])
        s = self.settle(self.take(s, kind='vm_target', target=1))
        self.assertEqual(self.damage(s, 1, 'Headless Manhorse - Manny'), 6)  # 3 actions x 2

    def test_terror_of_sleepy_hollow_leaves_no_trace_banishes_chosen_opposing_character_with_2_strength_or_less(self):
        """'chosen opposing character with 2 ¤ or less' (6.1.3.1 limiter, 2 included); Ward excluded; with no
        legal target it resolves with no effect (6.1.2)."""
        horseman, big_nose = self.c('The Headless Horseman - Terror of Sleepy Hollow'), self.c('Big Nose - Lovesick Poet')
        s = self.scenario(hands=[[horseman], []], boards=[[self.geese], [self.geese, self.abuelita, self.prince_ali, big_nose]],
                          ink=(5, 0))
        s = self.play(s, 'The Headless Horseman - Terror of Sleepy Hollow')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'target': 2}, {'kind': 'resolve', 'index': 0, 'target': 5}])
        s = self.settle(self.take(s, kind='resolve', index=0, target=2))
        self.assertEqual(self.board_labels(s, 1), ['Abuelita - Loving Grandmother', 'Aladdin - Prince Ali', 'Big Nose - Lovesick Poet'])
        none = self.scenario(hands=[[horseman], []], boards=[[], [self.abuelita, self.prince_ali]], ink=(5, 0))
        none = self.play(none, 'The Headless Horseman - Terror of Sleepy Hollow')
        self.assertEqual(self.actions(none), [{'kind': 'resolve', 'index': 0, 'no_target': True}])
        self.assertEqual(len(self.settle(none).players[1].board), 2)

    def test_terror_of_sleepy_hollow_gathering_strength_your_characters_get_plus1_this_turn(self):
        """'During your turn, whenever an opposing character is banished, each of your characters gets +1 ¤
        this turn': its own LEAVES NO TRACE banish counts; only characters in play on resolution (6.4.2.2); ends
        with the turn (6.1.13.4); two copies give +2; nothing on the opponent's turn (6.1.13.1)."""
        horseman = self.c('The Headless Horseman - Terror of Sleepy Hollow')
        s = self.scenario(hands=[[horseman, self.geese], []], boards=[[self.geese], [self.geese]], ink=(7, 0))
        s = self.settle(self.take(self.play(s, 'The Headless Horseman - Terror of Sleepy Hollow'), kind='resolve', index=0, target=2))
        self.assertEqual(self.strengths(s, 0), [3, 5])
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(self.strengths(s, 0), [3, 5, 2])
        self.assertEqual(self.strengths(self.end_turn(s), 0), [2, 4, 2])
        two = self.settle(self.take(self.scenario(boards=[[horseman, horseman, self.geese], [self.exerted(self.geese)]]),
                                    kind='challenge', source=3, target=4))
        self.assertEqual(self.strengths(two, 0), [6, 6])
        theirs = self.scenario(boards=[[horseman, self.exerted(self.callaghan)], [self.geese]], active=1)
        theirs = self.take(theirs, kind='challenge', source=3, target=2)
        self.assertEqual((self.board_labels(theirs, 1), theirs.bag), ([], []))

    def test_terror_of_sleepy_hollow_gathering_strength_resolves_after_the_horseman_left_in_the_same_challenge(self):
        """7.4.3: a leaving card sees the cards leaving with it, so the Horseman banished together with its
        victim still triggers; the ability then resolves from the bag (6.2.3, 7.7.4)."""
        horseman = self.c('The Headless Horseman - Terror of Sleepy Hollow')
        s = self.scenario(boards=[[horseman, self.geese], [self.exerted(self.abuelita)]])
        s = self.take(s, kind='challenge', source=1, target=3)
        self.assertEqual((self.board_labels(s, 0), self.board_labels(s, 1)), (['Abigail & Amelia - Gossiping Geese'], []))
        self.assertEqual(self.labels(q['card'] for q in s.bag), ['The Headless Horseman - Terror of Sleepy Hollow'])
        self.assertEqual(self.strengths(self.settle(s), 0), [3])


class HornedKing(AuditBase):
    def test_merciless_master_while_exerted_plays_characters_from_your_discard_exerted_paying_all_costs(self):
        """1.2.1 overrides 4.3.2's hand-only rule while he is exerted (6.1.13.5); character cards only; all
        costs paid in full (1.5.3), Shift included as an alternate cost (4.3.2.2); they enter exerted."""
        master, ruler = self.c('The Horned King - Merciless Master'), self.c('The Horned King - Wicked Ruler')
        discard = [self.abuelita, self.callaghan, self.cannons, ruler, self.c('The Robot Queen')]
        s = self.scenario(boards=[[self.exerted(master)], []], ink=(3, 0), discards=[discard, [self.geese]])
        offered = [(self.label(s.players[0].discard[a['index']]), a['method'], a['exerted']) for a in self.actions(s, 'play_rule')]
        self.assertEqual(offered, [('Abuelita - Loving Grandmother', 'paid', True), ('The Horned King - Wicked Ruler', 'shift', True)])
        s = self.settle(self.take(s, kind='play_rule', index=0))
        self.assertEqual([(self.label(b.card), b.ready) for b in s.players[0].board],
                         [('The Horned King - Merciless Master', False), ('Abuelita - Loving Grandmother', False)])
        self.assertEqual(s.players[0].ready_ink, 0)
        ready = self.scenario(boards=[[master], []], ink=(3, 0), discards=[[self.abuelita], []])
        self.assertEqual(self.actions(ready, 'play_rule'), [])

    def test_triumphant_ghoul_plus2_lore_during_your_turn_once_a_card_left_a_discard(self):
        """'During your turn, if 1 or more cards have left a player's discard this turn' (6.1.13.1,
        6.1.16.2): +2 ◊ (questing gains 3); the opponent's copy is unaffected on your turn; resets next turn."""
        ghoul, rewrite = self.c('The Horned King - Triumphant Ghoul'), self.c('Or Rewrite History!')
        label = 'The Horned King - Triumphant Ghoul'
        s = self.scenario(hands=[[rewrite], [rewrite]], boards=[[ghoul], [ghoul]], ink=(3, 3),
                          discards=[[self.abuelita], [self.abuelita]])
        self.assertEqual(self.stat(s, 0, label, 'lore'), 1)
        s = self.settle(self.play(s, 'Or Rewrite History!'))
        self.assertEqual((self.stat(s, 0, label, 'lore'), self.stat(s, 1, label, 'lore')), (3, 1))
        self.assertEqual(self.settle(self.take(s, kind='quest', source=1)).players[0].lore, 3)
        theirs = self.end_turn(s)
        self.assertEqual((self.stat(theirs, 0, label, 'lore'), self.stat(theirs, 1, label, 'lore')), (1, 1))
        theirs = self.settle(self.play(theirs, 'Or Rewrite History!'))
        self.assertEqual((self.stat(theirs, 0, label, 'lore'), self.stat(theirs, 1, label, 'lore')), (1, 3))

    def test_wicked_ruler_arise_may_return_your_other_character_banished_in_a_challenge_then_discard(self):
        """'Whenever one of your other characters is banished in a challenge' (attacker, or defender on the
        opponent's turn): 'you may return that card to your hand, then choose and discard a card' (any card,
        the returned one included). Declining skips the whole sentence (6.1.4)."""
        ruler = self.c('The Horned King - Wicked Ruler')
        s = self.scenario(hands=[[self.cannons, self.baloo], []], boards=[[ruler, self.geese], [self.exerted(self.abuelita)]])
        s = self.take(self.take(s, kind='challenge', source=2, target=3), kind='resolve', index=0, target=None)
        s = self.take(s, kind='vm_zone_pick', index=0)
        self.assertEqual(self.labels(s.players[0].hand), ['Fire the Cannons!', 'Baloo - Laid-Back Bear', 'Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(self.actions(s), [{'kind': 'discard_choice', 'indices': [i]} for i in range(3)])
        s = self.settle(self.take(s, kind='discard_choice', indices=[1]))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)),
                         (['Fire the Cannons!', 'Abigail & Amelia - Gossiping Geese'], ['Baloo - Laid-Back Bear']))
        declined = self.scenario(hands=[[self.baloo], []], boards=[[ruler, self.geese], [self.exerted(self.abuelita)]])
        declined = self.settle(self.take(self.take(declined, kind='challenge', source=2, target=3), kind='resolve', index=0, skip=True))
        self.assertEqual((self.labels(declined.players[0].hand), self.labels(declined.players[0].discard)),
                         (['Baloo - Laid-Back Bear'], ['Abigail & Amelia - Gossiping Geese']))
        defender = self.scenario(hands=[[self.baloo], []], boards=[[ruler, self.exerted(self.geese)], [self.abuelita]], active=1)
        defender = self.take(defender, kind='challenge', source=3, target=2)
        self.assertEqual(self.labels(q['card'] for q in defender.bag), ['The Horned King - Wicked Ruler'])

    def test_wicked_ruler_arise_ignores_itself_and_banishes_outside_a_challenge(self):
        """'other' (6.1.6) and 'in a challenge': Wicked Ruler itself, or a character banished by an action,
        does not trigger it."""
        ruler = self.c('The Horned King - Wicked Ruler')
        itself = self.scenario(hands=[[self.baloo], []], boards=[[ruler, self.geese], [self.exerted(self.callaghan)]])
        itself = self.take(itself, kind='challenge', source=1, target=3)
        self.assertEqual((self.labels(itself.players[0].discard), itself.bag), (['The Horned King - Wicked Ruler'], []))
        action = self.scenario(hands=[[self.cannons, self.baloo], []], boards=[[ruler, self.geese], []], ink=(1, 0))
        action = self.take(self.play(action, 'Fire the Cannons!'), kind='resolve_action', target=2)
        self.assertEqual((self.labels(action.players[0].discard), action.bag),
                         (['Fire the Cannons!', 'Abigail & Amelia - Gossiping Geese'], []))

    def test_wicked_ruler_arise_second_copy_still_discards_when_that_card_already_left_the_discard(self):
        """6.1.11.1: 'that card' has changed zones, so returning it does nothing, but the player does as much
        as they can: having accepted the 'may', they still choose and discard a card."""
        ruler = self.c('The Horned King - Wicked Ruler')
        s = self.scenario(hands=[[self.baloo, self.cannons], []], boards=[[ruler, ruler, self.geese], [self.exerted(self.abuelita)]])
        s = self.take(self.take(s, kind='challenge', source=3, target=4), kind='resolve', index=0, target=None)
        s = self.take(self.take(s, kind='vm_zone_pick', index=0), kind='discard_choice', indices=[1])
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.actions(s), [{'kind': 'discard_choice', 'indices': [0]}, {'kind': 'discard_choice', 'indices': [1]}])
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 1)
        self.assertEqual(self.labels(s.players[0].discard)[0], 'Fire the Cannons!')


class OtherCharacters(AuditBase):
    def test_leviathan_may_banish_chosen_opposing_characters_with_total_strength_10_or_less(self):
        """'if 2 or more cards were put into your discard this turn' (6.2.4, checked on resolution: two
        resolved actions and a banished character count); 'you may banish any number of chosen opposing
        characters with total ¤ 10 or less': distinct, Ward excluded, the running total never above 10."""
        leviathan, chef = self.c('The Leviathan - Guardian of Atlantis'), self.c('The Irate Chef - Meat Hut Cook')
        big_nose = self.c('Big Nose - Lovesick Poet')
        s = self.scenario(hands=[[self.cannons, self.cannons, leviathan], []], ink=(12, 0),
                          boards=[[self.baloo], [self.callaghan, chef, self.abuelita, self.geese, self.prince_ali, big_nose]])
        for _ in range(2):
            s = self.settle(self.take(self.play(s, 'Fire the Cannons!'), kind='resolve_action', target=1))
        self.assertEqual(len(s.players[0].discard), 3)
        s = self.take(self.play(s, 'The Leviathan - Guardian of Atlantis'), kind='resolve', index=0, target=None)
        self.assertEqual([a.get('target') for a in self.actions(s)], [None, 2, 3, 4, 5, 7])  # finish; no Ward (6)
        s = self.take(s, kind='vm_damage_choose', target=2)  # 7
        self.assertEqual([a.get('target') for a in self.actions(s)], [None, 4, 5, 7])  # not the 5-strength chef
        s = self.settle(self.take(self.take(s, kind='vm_damage_choose', target=5), kind='vm_damage_finish'))
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail Callaghan - Seasoned Test Pilot', 'Abigail & Amelia - Gossiping Geese'])

    def test_leviathan_does_nothing_unless_2_cards_entered_your_own_discard_this_turn(self):
        """Cards put into the opponent's discard don't count ('your discard'); last turn's don't ('this turn')."""
        leviathan = self.c('The Leviathan - Guardian of Atlantis')
        s = self.scenario(hands=[[self.cannons, leviathan], []], boards=[[], [self.geese, self.abuelita]], ink=(11, 0))
        s = self.settle(self.take(self.play(s, 'Fire the Cannons!'), kind='resolve_action', target=1))
        s = self.play(s, 'The Leviathan - Guardian of Atlantis')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        self.assertEqual(self.board_labels(self.settle(s), 1), ['Abuelita - Loving Grandmother'])
        old = self.scenario(hands=[[self.cannons, self.cannons], []], boards=[[], [self.geese, self.abuelita, self.baloo]],
                            decks=[[leviathan] * 3, [self.geese] * 3], ink=(12, 0))
        for _ in range(2):
            old = self.settle(self.take(self.play(old, 'Fire the Cannons!'), kind='resolve_action', target=3))
        old = self.play(self.end_turn(self.end_turn(old)), 'The Leviathan - Guardian of Atlantis')
        self.assertEqual(self.actions(old), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_madrigal_family_madrigal_shift_3_onto_any_of_your_madrigal_characters(self):
        """8.10.8.1: [Classification] Shift onto a character with that classification, any name; 3 ink."""
        family = self.c('The Madrigal Family - Every Generation')
        isabela, alma = self.c('Isabela Madrigal - Kind Cultivator'), self.c('Alma Madrigal - Heart of the Family')
        s = self.scenario(hands=[[family], []], boards=[[isabela, self.geese, alma], []], ink=(3, 0))
        self.assertEqual(sorted(a['source'] for a in self.actions(s, 'shift')), [1, 3])
        s = self.settle(self.take(s, kind='shift', source=1))
        top = s.players[0].board[0]
        self.assertEqual((self.label(top.card), len(top.under), top.played_shift, s.players[0].ready_ink),
                         ('The Madrigal Family - Every Generation', 1, True, 0))

    def test_madrigal_family_family_blessings_inks_the_top_card_exerted_once_during_your_turn(self):
        """'Once during your turn, whenever you remove 1 or more damage from one of your characters, put the
        top card of your deck into your inkwell facedown and exerted': after the action resolves (6.7.4); a
        second removal that turn does nothing (6.1.13.2); removing 0, healing an opposing character, the
        opponent healing yours on their turn, or an empty deck: no ink."""
        family, heal = self.c('The Madrigal Family - Every Generation'), self.c('Heal What Has Been Hurt')

        def board():
            return self.scenario(hands=[[heal, heal], [heal]], ink=(6, 3),
                                 boards=[[family, self.at(self.baloo, damage=2), self.at(self.abuelita, damage=1)],
                                         [self.at(self.geese, damage=1)]],
                                 decks=[[self.callaghan, self.smash, self.geese, self.geese], [self.geese] * 3])
        s = self.take(self.play(board(), 'Heal What Has Been Hurt'), kind='resolve_action', target=2, amount=2)
        s = self.settle(s)
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, self.label(p.inkwell[-1])), (7, 3, 'Smash'))
        self.assertEqual(self.labels(p.hand), ['Heal What Has Been Hurt', 'Abigail Callaghan - Seasoned Test Pilot'])
        s = self.take(self.play(s, 'Heal What Has Been Hurt'), kind='resolve_action', target=3, amount=1)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        self.assertEqual(len(self.settle(s).players[0].inkwell), 7)
        for target, amount in ((4, 1), (2, 0)):
            with self.subTest(target=target, amount=amount):
                other = self.take(self.play(board(), 'Heal What Has Been Hurt'), kind='resolve_action', target=target, amount=amount)
                self.assertEqual(other.bag, [])
        theirs = board()
        theirs.active = 1
        theirs = self.take(self.play(theirs, 'Heal What Has Been Hurt'), kind='resolve_action', target=2, amount=2)
        self.assertEqual(theirs.bag, [])
        empty = self.scenario(hands=[[heal], []], boards=[[family, self.at(self.baloo, damage=2)], []], decks=[[], [self.geese]], ink=(3, 0))
        empty = self.settle(self.take(self.play(empty, 'Heal What Has Been Hurt'), kind='resolve_action', target=2, amount=2))
        self.assertEqual(len(empty.players[0].inkwell), 3)

    def test_conceited_ruler_royal_summons_discard_a_princess_or_queen_to_return_a_character_card(self):
        """'At the start of your turn' (3.2.1.4/3.2.2.3: before the draw), 'you may choose and discard a
        Princess or Queen character card to return a character card from your discard to your hand': [A] is
        paid first (6.1.5.1), so the discarded card can be the one returned; actions can't be returned; no
        Princess or Queen in hand means nothing happens (6.1.4.1); declining does nothing."""
        ruler, aurora, monarch = self.c('The Queen - Conceited Ruler'), self.c('Aurora - Regal Princess'), self.c('The Queen - Regal Monarch')

        def start(hand, discard):
            s = self.scenario(hands=[hand, []], boards=[[ruler], []], decks=[[aurora, self.geese, self.geese], [self.geese] * 4],
                              discards=[discard, []], active=1)
            return self.take(s, kind='end')
        s = start([aurora, monarch, self.geese], [self.callaghan, self.cannons])
        self.assertEqual(len(s.players[0].hand), 3)  # the turn's draw has not happened yet
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.actions(s), [{'kind': 'vm_discard_payment', 'index': 0}, {'kind': 'vm_discard_payment', 'index': 1}])
        s = self.take(s, kind='vm_discard_payment', index=1)
        self.assertEqual([self.label(s.players[0].discard[a['index']]) for a in self.actions(s)],
                         ['Abigail Callaghan - Seasoned Test Pilot', 'The Queen - Regal Monarch'])
        s = self.settle(self.take(s, kind='vm_recover', index=0))
        self.assertEqual(self.labels(s.players[0].hand), ['Aurora - Regal Princess', 'Abigail & Amelia - Gossiping Geese',
                                                          'Abigail Callaghan - Seasoned Test Pilot', 'Aurora - Regal Princess'])
        self.assertEqual(self.labels(s.players[0].discard), ['Fire the Cannons!', 'The Queen - Regal Monarch'])
        only_itself = self.take(self.take(start([aurora], [self.cannons]), kind='resolve', index=0, target=None),
                                kind='vm_discard_payment', index=0)
        self.assertEqual([self.label(only_itself.players[0].discard[a['index']]) for a in self.actions(only_itself)],
                         ['Aurora - Regal Princess'])
        unpaid = self.settle(start([self.geese], [self.callaghan]), self.accept)
        self.assertEqual(self.labels(unpaid.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        declined = self.settle(self.take(start([aurora], [self.callaghan]), kind='resolve', index=0, skip=True))
        self.assertEqual(self.labels(declined.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])

    def test_devious_disguise_evil_scheme_may_draw_and_if_you_do_each_opponent_gains_2_lore(self):
        """6.1.5 '[A]. If you do, [B]': accepting draws and the opponent gains 2; declining does neither; with
        an empty deck nothing is drawn, so the opponent gains nothing."""
        queen, label = self.c('The Queen - Devious Disguise'), 'The Queen - Devious Disguise'
        s = self.settle(self.take(self.play(self.scenario(hands=[[queen], []], decks=[[self.callaghan], [self.geese]],
                                                          ink=(4, 0), lore=(3, 2)), label), kind='resolve', index=0, target=None))
        self.assertEqual((self.labels(s.players[0].hand), s.players[1].lore), (['Abigail Callaghan - Seasoned Test Pilot'], 4))
        declined = self.settle(self.take(self.play(self.scenario(hands=[[queen], []], decks=[[self.callaghan], [self.geese]],
                                                                 ink=(4, 0), lore=(3, 2)), label), kind='resolve', index=0, skip=True))
        self.assertEqual((declined.players[0].hand, declined.players[1].lore), ([], 2))
        empty = self.settle(self.play(self.scenario(hands=[[queen], []], decks=[[], [self.geese]], ink=(4, 0), lore=(3, 2)), label),
                            self.accept)
        self.assertEqual(empty.players[1].lore, 2)

    def test_devious_disguise_jealous_heart_plus2_lore_while_an_opponent_has_more_lore(self):
        """6.1.13.5: strictly more lore than you; equal is not enough; each copy compares its own controller."""
        queen, label = self.c('The Queen - Devious Disguise'), 'The Queen - Devious Disguise'
        self.assertEqual(self.stat(self.scenario(boards=[[queen], []], lore=(5, 5)), 0, label, 'lore'), 1)
        s = self.scenario(boards=[[queen], [queen]], lore=(5, 6))
        self.assertEqual((self.stat(s, 0, label, 'lore'), self.stat(s, 1, label, 'lore')), (3, 1))

    def test_evil_ruler_plus2_strength_while_an_opposing_damaged_character_is_in_play(self):
        """Only an opposing damaged character turns it on (not your own, not a damaged opposing location)."""
        queen, label = self.c('The Queen - Evil Ruler'), 'The Queen - Evil Ruler'
        cases = (([queen], [self.geese], 2), ([queen], [self.at(self.baloo, damage=1)], 4),
                 ([queen, self.at(self.baloo, damage=1)], [self.geese], 2), ([queen], [self.at(self.agrabah, damage=1)], 2))
        for mine, theirs, strength in cases:
            with self.subTest(mine=mine, theirs=theirs):
                self.assertEqual(self.stat(self.scenario(boards=[mine, theirs]), 0, label, 'strength'), strength)

    def test_mirror_seeker_may_look_at_the_top_3_and_put_them_back_in_any_order_when_questing(self):
        """'Whenever this character quests, you may look at the top 3 cards of your deck and put them back in
        any order' (6.1.4: optional); the 4th card stays where it is."""
        seeker = self.c('The Queen - Mirror Seeker')
        deck = [self.geese, self.abuelita, self.callaghan, self.baloo]
        s = self.take(self.scenario(boards=[[seeker], []], decks=[deck, [self.geese]]), kind='quest', source=1)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'target': None}, {'kind': 'resolve', 'index': 0, 'skip': True}])
        declined = self.settle(self.take(s, kind='resolve', index=0, skip=True))
        self.assertEqual(self.labels(declined.players[0].deck), self.labels(deck))
        s = self.settle(self.take(s, kind='resolve', index=0, target=None), lambda options: options[-1])
        self.assertEqual(self.labels(s.players[0].deck), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother',
                                                          'Abigail & Amelia - Gossiping Geese', 'Baloo - Laid-Back Bear'])
        self.assertEqual(s.players[0].lore, 1)

    def test_wicked_and_vain_i_summon_thee_exert_to_draw_needs_a_dry_ready_character(self):
        """⟳ on a character: dry and ready only (6.3.1.1); a copy played this turn or an exerted one can't."""
        queen = self.c('The Queen - Wicked and Vain')
        s = self.scenario(hands=[[queen], []], boards=[[queen, self.exerted(queen)], []], decks=[[self.callaghan, self.geese], [self.geese]],
                          ink=(5, 0))
        s = self.settle(self.play(s, 'The Queen - Wicked and Vain'))
        self.assertEqual(self.actions(s, 'activate'), [{'kind': 'activate', 'source': 1, 'effect': 0}])
        s = self.settle(self.take(s, kind='activate', source=1))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].board[0].ready), (['Abigail Callaghan - Seasoned Test Pilot'], False))

    def test_the_twins_two_for_one_may_deal_2_to_chosen_character_if_you_have_a_location(self):
        """6.2.4: 'if you have a location in play' (yours) is checked on resolution; 'you may deal 2 damage to
        chosen character': either side, itself included, opposing Ward excluded."""
        twins, label = self.c('The Twins - Lost Boys'), 'The Twins - Lost Boys'
        s = self.play(self.scenario(hands=[[twins], []], boards=[[self.agrabah, self.geese], [self.callaghan, self.prince_ali]], ink=(6, 0)), label)
        self.assertEqual(sorted(a['target'] for a in self.actions(s) if 'target' in a), [2, 3, 5])
        s = self.settle(self.take(s, kind='resolve', index=0, target=3))
        self.assertEqual(self.damage(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'), 2)
        theirs = self.play(self.scenario(hands=[[twins], []], boards=[[self.geese], [self.callaghan, self.agrabah]], ink=(6, 0)), label)
        self.assertEqual(self.actions(theirs), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_the_vine_floodborn_shift_7_onto_any_of_your_floodborn_characters(self):
        """8.10.8.1 [Classification] Shift: any Floodborn of yours, 7 ink; not a non-Floodborn."""
        vine, isabela = self.c('The Vine - Towering Stalk'), self.c('Isabela Madrigal - Caring Cultivator')
        s = self.scenario(hands=[[vine], []], boards=[[self.li_shang, self.geese, isabela], []], ink=(7, 0))
        self.assertEqual(sorted(a['source'] for a in self.actions(s, 'shift')), [1, 3])
        s = self.settle(self.take(s, kind='shift', source=1))
        self.assertEqual((self.label(s.players[0].board[0].card), s.players[0].board[0].played_shift, s.players[0].ready_ink),
                         ('The Vine - Towering Stalk', True, 0))

    def test_the_vine_saturate_your_other_exerted_floodborn_characters_gain_bodyguard(self):
        """Other (6.1.6), exerted, Floodborn, yours: such a character gains Bodyguard, so an opposing challenger
        must choose it (8.3.3)."""
        vine = self.c('The Vine - Towering Stalk')
        s = self.scenario(boards=[[self.exerted(vine), self.exerted(self.li_shang), self.exerted(self.geese), self.li_shang],
                                  [self.exerted(self.li_shang), self.callaghan]], active=1)
        self.assertEqual(['Bodyguard' in self.e.keywords(s, b) for b in s.players[0].board], [False, True, False, False])
        self.assertNotIn('Bodyguard', self.e.keywords(s, s.players[1].board[0]))
        self.assertEqual(self.actions(s, 'challenge'), [{'kind': 'challenge', 'source': 6, 'target': 2}])

    def test_the_vine_hostile_swarm_on_an_opponents_turn_1_damage_to_each_opposing_character(self):
        """'During an opponent's turn, whenever one of your Floodborn characters is banished' (The Vine
        itself included, 7.4.3) -> 1 damage to each opposing character (not locations); nothing for a
        non-Floodborn or on your own turn."""
        vine = self.c('The Vine - Towering Stalk')
        s = self.scenario(boards=[[vine, self.exerted(self.li_shang)], [self.callaghan, self.baloo, self.agrabah]], active=1)
        s = self.settle(self.take(s, kind='challenge', source=3, target=2))
        self.assertEqual([(self.label(b.card), b.damage) for b in s.players[1].board],
                         [('Baloo - Laid-Back Bear', 1), ('Agrabah - Marketplace', 0)])  # Callaghan: 9 + 1
        itself = self.scenario(boards=[[self.exerted(vine, damage=4)], [self.callaghan, self.baloo]], active=1)
        itself = self.take(itself, kind='challenge', source=2, target=1)
        self.assertEqual(self.labels(q['card'] for q in itself.bag), ['The Vine - Towering Stalk'])
        self.assertEqual([b.damage for b in self.settle(itself).players[1].board], [1])
        other = self.take(self.scenario(boards=[[vine, self.exerted(self.geese)], [self.callaghan, self.baloo]], active=1),
                          kind='challenge', source=3, target=2)
        self.assertEqual(other.bag, [])
        mine = self.take(self.scenario(boards=[[vine, self.li_shang], [self.exerted(self.callaghan), self.baloo]]),
                         kind='challenge', source=2, target=3)
        self.assertEqual((self.board_labels(mine, 0), mine.bag), (['The Vine - Towering Stalk'], []))


# =====================================================================================================
class Items(AuditBase):
    def test_the_magic_feather_chosen_character_of_yours_has_evasive_while_the_item_stays(self):
        """'choose a character of yours' (yours only); 'While this item is in play, that character gains
        Evasive' (6.1.13.5): it ends when GROUNDED returns the item. With no character it does nothing."""
        feather = self.c('The Magic Feather')
        s = self.scenario(hands=[[feather], []], boards=[[self.geese, self.abuelita], [self.prince_ali]], ink=(5, 0))
        s = self.take(self.play(s, 'The Magic Feather'), kind='resolve', index=0)
        self.assertEqual(self.actions(s), [{'kind': 'vm_applied_target', 'target': 1}, {'kind': 'vm_applied_target', 'target': 2}])
        s = self.settle(self.take(s, kind='vm_applied_target', target=2))
        self.assertEqual((self.kw(s, 0, 'Abuelita - Loving Grandmother'), self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese')),
                         ({'Evasive': 1}, {}))
        s = self.settle(self.take(s, kind='activate'))
        self.assertEqual((self.labels(s.players[0].hand), self.kw(s, 0, 'Abuelita - Loving Grandmother')), (['The Magic Feather'], {}))
        alone = self.settle(self.play(self.scenario(hands=[[feather], []], boards=[[], [self.geese]], ink=(2, 0)), 'The Magic Feather'))
        self.assertEqual((self.board_labels(alone, 0), self.kw(alone, 1, 'Abigail & Amelia - Gossiping Geese')), (['The Magic Feather'], {}))

    def test_the_magic_feather_grounded_needs_3_ink_in_full(self):
        """'3 ⬡ — Return this item to your hand': 1.5.3 / 4.4.3.4; usable the turn it is played (6.3.1.2)."""
        feather = self.c('The Magic Feather')
        self.assertEqual(self.actions(self.scenario(boards=[[feather, self.geese], []], ink=(2, 0)), 'activate'), [])
        s = self.settle(self.take(self.scenario(boards=[[feather, self.geese], []], ink=(3, 0)), kind='activate'))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].ready_ink), (['The Magic Feather'], 0))

    def test_the_robot_queen_may_pay_1_ink_and_banish_itself_to_deal_2_to_chosen_character(self):
        """'Whenever you play a character, you may pay 1 ⬡ and banish this item to deal 2 damage to chosen
        character': [A] (1 ink and the banish) must be paid in full (6.1.5, 6.1.4.1); the played character can
        be chosen, opposing Ward can't; the opponent's plays don't trigger it; each copy pays for itself."""
        queen = self.c('The Robot Queen')
        s = self.play(self.scenario(hands=[[self.geese], []], boards=[[queen], [self.baloo, self.prince_ali]], ink=(3, 0)),
                      'Abigail & Amelia - Gossiping Geese')
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.actions(s), [{'kind': 'vm_damage_pay', 'target': 4}, {'kind': 'vm_damage_pay', 'target': 2}])
        s = self.settle(self.take(s, kind='vm_damage_pay', target=2))
        self.assertEqual((self.board_labels(s, 0), self.labels(s.players[0].discard), s.players[0].ready_ink),
                         (['Abigail & Amelia - Gossiping Geese'], ['The Robot Queen'], 0))
        self.assertEqual(self.damage(s, 1, 'Baloo - Laid-Back Bear'), 2)
        broke = self.play(self.scenario(hands=[[self.geese], []], boards=[[queen], [self.baloo]], ink=(2, 0)), 'Abigail & Amelia - Gossiping Geese')
        broke = self.settle(broke, self.accept)
        self.assertEqual((self.board_labels(broke, 0)[0], self.damage(broke, 1, 'Baloo - Laid-Back Bear')), ('The Robot Queen', 0))
        theirs = self.play(self.scenario(hands=[[], [self.geese]], boards=[[queen], []], ink=(3, 3), active=1), 'Abigail & Amelia - Gossiping Geese')
        self.assertEqual(theirs.bag, [])
        two = self.play(self.scenario(hands=[[self.geese], []], boards=[[queen, queen], [self.callaghan]], ink=(4, 0)),
                        'Abigail & Amelia - Gossiping Geese')
        for _ in range(2):
            two = self.take(self.take(two, kind='resolve', index=0, target=None), kind='vm_damage_pay', target=3)
        two = self.settle(two)
        self.assertEqual((self.board_labels(two, 0), two.players[0].ready_ink, self.damage(two, 1, 'Abigail Callaghan - Seasoned Test Pilot')),
                         (['Abigail & Amelia - Gossiping Geese'], 0, 4))

    def test_the_sword_of_hercules_mighty_hit_banishes_chosen_opposing_deity_character(self):
        """'banish chosen opposing Deity character': opposing Deity only (yours and non-Deity not offered);
        with none it resolves with no effect."""
        sword, hermes, maui = self.c('The Sword of Hercules'), self.c('Hermes - Harried Messenger'), self.c('Maui - Snow Slider')
        s = self.play(self.scenario(hands=[[sword], []], boards=[[hermes], [hermes, maui, self.geese]], ink=(2, 0)), 'The Sword of Hercules')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'target': 2}, {'kind': 'resolve', 'index': 0, 'target': 3}])
        s = self.settle(self.take(s, kind='resolve', index=0, target=3))
        self.assertEqual(self.board_labels(s, 1), ['Hermes - Harried Messenger', 'Abigail & Amelia - Gossiping Geese'])
        none = self.play(self.scenario(hands=[[sword], []], boards=[[hermes], [self.geese]], ink=(2, 0)), 'The Sword of Hercules')
        self.assertEqual(self.actions(none), [{'kind': 'resolve', 'index': 0, 'no_target': True}])

    def test_the_sword_of_hercules_hand_to_hand_gains_1_lore_when_your_character_banishes_another_in_a_challenge(self):
        """'During your turn, whenever one of your characters banishes another character in a challenge':
        +1 lore when your character's damage banishes a character (also if both are banished); nothing when
        only your character dies, for a banished location, or on the opponent's turn; two copies give 2."""
        sword, bagheera = self.c('The Sword of Hercules'), self.c('Bagheera - Cautious Explorer')

        def board():
            return self.scenario(boards=[[sword, self.callaghan, self.geese, self.abuelita],
                                         [self.exerted(self.geese), self.exerted(bagheera), self.agrabah, self.exerted(self.abuelita)]])
        for source, target, lore in ((2, 5, 1), (3, 6, 0), (4, 8, 1), (2, 7, 0)):
            with self.subTest(source=source, target=target):
                s = self.settle(self.take(board(), kind='challenge', source=source, target=target))
                self.assertEqual(s.players[0].lore, lore)
        theirs = self.scenario(boards=[[sword, self.exerted(self.callaghan)], [self.geese]], active=1)
        theirs = self.settle(self.take(theirs, kind='challenge', source=3, target=2))
        self.assertEqual((self.board_labels(theirs, 1), theirs.players[0].lore), ([], 0))
        two = self.settle(self.take(self.scenario(boards=[[sword, sword, self.callaghan], [self.exerted(self.geese)]]),
                                    kind='challenge', source=3, target=4))
        self.assertEqual(two.players[0].lore, 2)

    def test_the_thunderquack_vigilante_justice_all_opposing_characters_gain_villain(self):
        """Opposing characters gain the Villain classification while it is in play; yours don't."""
        quack = self.c('The Thunderquack')
        s = self.scenario(hands=[[quack], []], boards=[[self.geese], [self.geese, self.abuelita]], ink=(3, 0))
        self.assertNotIn('Villain', self.e.classifications(s, s.players[1].board[0]))
        s = self.settle(self.play(s, 'The Thunderquack'))
        self.assertEqual([('Villain' in self.e.classifications(s, b)) for b in s.players[1].board], [True, True])
        self.assertNotIn('Villain', self.e.classifications(s, s.players[0].board[0]))

    def test_the_thunderquack_lay_of_the_land_gains_1_lore_if_a_character_was_banished_in_a_challenge_this_turn(self):
        """'⟳ — If a character was banished in a challenge this turn, gain 1 lore': usable the turn it is played
        (6.3.1.2); the 'If' is part of the effect (6.1.16.2), so it can be used with nothing banished and gains
        nothing; a banish on the previous turn doesn't count."""
        quack = self.c('The Thunderquack')
        s = self.settle(self.play(self.scenario(hands=[[quack], []], boards=[[self.callaghan], [self.exerted(self.geese)]], ink=(3, 0)),
                                  'The Thunderquack'))
        early = self.settle(self.take(s, kind='activate'))
        self.assertEqual((early.players[0].lore, early.players[0].board[-1].ready), (0, False))
        s = self.settle(self.take(self.settle(self.take(s, kind='challenge', source=1, target=2)), kind='activate'))
        self.assertEqual(s.players[0].lore, 1)
        last_turn = self.scenario(boards=[[quack, self.exerted(self.geese)], [self.callaghan]], active=1)
        last_turn = self.end_turn(self.settle(self.take(last_turn, kind='challenge', source=3, target=2)))
        self.assertEqual(self.settle(self.take(last_turn, kind='activate')).players[0].lore, 0)

    def test_the_torn_corner_fond_memories_draws_with_10_cards_in_your_discard(self):
        """'⟳, 1 ⬡ — If you have 10 or more cards in your discard, draw a card': both costs paid in full
        (1.5.3); with 9 the cost is still paid and nothing is drawn (6.1.16.2)."""
        corner = self.c('The Torn Corner')
        for count, hand in ((10, ['Abigail Callaghan - Seasoned Test Pilot']), (9, [])):
            with self.subTest(discard=count):
                s = self.scenario(boards=[[corner], []], decks=[[self.callaghan, self.geese], [self.geese]], ink=(1, 0),
                                  discards=[[self.geese] * count, []])
                s = self.settle(self.take(s, kind='activate'))
                self.assertEqual((self.labels(s.players[0].hand), s.players[0].ready_ink, s.players[0].board[0].ready), (hand, 0, False))
        self.assertEqual(self.actions(self.scenario(boards=[[corner], []], discards=[[self.geese] * 10, []]), 'activate'), [])

    def test_the_torn_corner_mend_the_photo_may_play_it_free_when_put_into_your_discard_from_your_deck(self):
        """'When this card is put into your discard from your deck, if you have an item named Rivera Family
        Photo in play, you may play this card from your discard for free' (6.1.12: it works from the discard;
        6.1.7 free). Declined, without the Photo, or discarded from hand: it stays in the discard."""
        corner, photo = self.c('The Torn Corner'), self.c('Rivera Family Photo')
        inklands, ruler = self.c('Remote Inklands - Desert Ruins'), self.c('The Horned King - Wicked Ruler')
        s = self.scenario(boards=[[photo], []], decks=[[self.geese, corner, self.callaghan], [self.geese]], ink=(1, 0))
        s = self.take(self.take(self.take(s, kind='activate'), kind='resolve_action'), kind='vm_branch', index=0)
        self.assertEqual(self.labels(q['card'] for q in s.bag), ['The Torn Corner'])
        played = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.actions(played), [{'kind': 'vm_playrule', 'index': 1, 'method': 'free', 'exerted': False}])
        played = self.settle(self.take(played, kind='vm_playrule', index=1))
        self.assertEqual((self.board_labels(played, 0), played.players[0].ready_ink), (['Rivera Family Photo', 'The Torn Corner'], 0))
        declined = self.settle(self.take(s, kind='resolve', index=0, skip=True))
        self.assertEqual(self.labels(declined.players[0].discard), ['Abigail & Amelia - Gossiping Geese', 'The Torn Corner'])
        no_photo = self.settle(self.take(self.scenario(boards=[[inklands], []], decks=[[corner, self.geese, self.geese], [self.geese]], active=1),
                                         kind='end'), self.accept)
        self.assertEqual((self.labels(no_photo.players[0].discard), self.board_labels(no_photo, 0)),
                         (['The Torn Corner'], ['Remote Inklands - Desert Ruins']))
        from_hand = self.scenario(hands=[[corner], []], boards=[[photo, ruler, self.geese], [self.exerted(self.abuelita)]])
        from_hand = self.take(self.take(self.take(from_hand, kind='challenge', source=3, target=4), kind='resolve', index=0, target=None),
                              kind='vm_zone_pick', index=0)
        from_hand = self.take(from_hand, kind='discard_choice', indices=[0])
        self.assertEqual((self.labels(from_hand.players[0].discard), from_hand.bag), (['The Torn Corner'], []))
