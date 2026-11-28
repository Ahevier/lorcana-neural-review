"""Card-by-card rules audit, batch 32 (The Weedwhacker .. Tramp - Quick on His Feet).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings about the Rust engine are in data/audit-notes/32.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_32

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
BATCH = BATCHES / '32.txt'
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
    def prince_ali(self):  # Ward, 2/2
        return self.c('Aladdin - Prince Ali')

    @property
    def cove(self):  # location, move cost 1, willpower 6
        return self.c('Hidden Cove - Tranquil Haven')

    @property
    def wanderer(self):  # Robin Hood - Desert Wanderer: vanilla 1-cost 1/3, lore 1 (Dreamborn Hero)
        return self.c('Robin Hood - Desert Wanderer')

    @property
    def daydreamer(self):  # Robin Hood - Daydreamer: vanilla 6-cost 4/5, lore 4
        return self.c('Robin Hood - Daydreamer')

    @staticmethod
    def at(card, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': card, 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

    def exerted(self, card, **extra):
        return self.at(card, ready=False, **extra)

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

    def resolve_pick(self, s, **fields):
        """Take the one pending/bag option whose fields match."""
        return self.take(s, **fields)

    # ---- extra fixtures used in this batch ------------------------------------------------
    @property
    def agrabah(self):  # Agrabah - Marketplace: vanilla location, lore 2, move cost 1
        return self.c('Agrabah - Marketplace')

    @property
    def dash(self):  # Dash Parr - Dodgeball Dynamo: vanilla 1-cost 1/1 Evasive
        return self.c('Dash Parr - Dodgeball Dynamo')

    @property
    def aurora(self):  # Aurora - Tranquil Princess: vanilla 1/3 Ward
        return self.c('Aurora - Tranquil Princess')

    @property
    def piglet(self):  # Piglet - Hunny Mage Apprentice: vanilla 1-cost 2/2 Hunny
        return self.c('Piglet - Hunny Mage Apprentice')

    @property
    def rahr(self):  # Rahr!: 1-cost action, "Chosen character gets +3 strength this turn."
        return self.c('Rahr!')

    def skip_option(self, s):
        return self.take(s, kind='resolve', skip=True)

    def use(self, s):
        """Resolve the triggered ability on top of the bag without declining its 'may'."""
        return self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip'))

    def targets(self, s):
        return sorted(self.label(self.e.find(s, a['target'])[1].card) for a in self.actions(s) if a.get('target'))


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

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
                self.assertEqual(sorted(c['classifications']), sorted(p['subtypes']))
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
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
        """Vanilla: Thomas - Wide-Eyed Recruit, Tiana - Diligent Waitress, Tick-Tock - Canal Croc, Tinker Bell -
        Curious Fairy / Fancy Footwork / Finding a Way, Tod - All Alone. Keyword only: Tiana - Warm and Happy
        (Support), Tick-Tock - Ever-Present Pursuer (Evasive), Tod - Nimble Fox (Evasive), Tod & Copper - Best of
        Friends (Shift 2, Evasive)."""
        expected = {
            'Thomas - Wide-Eyed Recruit': {}, 'Tiana - Diligent Waitress': {}, 'Tick-Tock - Canal Croc': {},
            'Tinker Bell - Curious Fairy': {}, 'Tinker Bell - Fancy Footwork': {}, 'Tinker Bell - Finding a Way': {},
            'Tod - All Alone': {},
            'Tiana - Warm and Happy': {'Support': 1},
            'Tick-Tock - Ever-Present Pursuer': {'Evasive': 1},
            'Tod - Nimble Fox': {'Evasive': 1},
            'Tod & Copper - Best of Friends': {'Shift': 2, 'Evasive': 1},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], keywords))

    def test_keyword_numbers_on_cards_with_other_abilities(self):
        """Shift 5 (Party Hostess, Knows All the Tricks), Shift 4 (Giant Fairy), Shift 3 (Temperamental Fairy),
        Reckless (Hunny Barbarian), Evasive (Most Helpful, Knows All the Tricks)."""
        expected = {
            'Tiana - Party Hostess': {'Shift': 5},
            'Tod - Knows All the Tricks': {'Shift': 5, 'Evasive': 1},
            'Tinker Bell - Giant Fairy': {'Shift': 4},
            'Tinker Bell - Temperamental Fairy': {'Shift': 3},
            'Tigger - Hunny Barbarian': {'Reckless': 1},
            'Tinker Bell - Most Helpful': {'Evasive': 1},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                self.assertEqual(self.e.cards[self.c(label)]['keywords'], keywords)


# =====================================================================================================
class WeedwhackerToTimon(AuditBase):

    # ---- The Weedwhacker --------------------------------------------------------------------------
    def test_the_weedwhacker_full_power_needs_1_ink_and_gives_a_chosen_non_ward_character_challenger_2_this_turn(self):
        """FULL POWER '⟳, 1 ⬡ — Chosen character gains Challenger +2 this turn.' Ink paid in full (1.5.3, 4.4.3.4);
        Ward can't be chosen (8.15.1); Challenger +2 while challenging (8.5.1); this turn (6.1.13.4)."""
        weed = self.c('The Weedwhacker')
        s = self.scenario(boards=[[self.at(weed), self.at(self.geese)], [self.exerted(self.abuelita)]], ink=(0, 0))
        self.assertEqual(self.actions(s, 'activate'), [])
        s = self.scenario(boards=[[self.at(weed), self.at(self.geese)],
                                  [self.exerted(self.abuelita), self.at(self.prince_ali)]], ink=(1, 0))
        s = self.take(s, kind='activate', effect=0)
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertFalse(self.board(s, 0, 'The Weedwhacker').ready)
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {'Challenger': 2})
        # 2-strength geese with Challenger +2 banish the 3-willpower Abuelita.
        s = self.settle(self.take(s, kind='challenge'))
        self.assertIn('Abuelita - Loving Grandmother', self.labels(s.players[1].discard))
        s = self.end_turn(s)
        self.assertEqual(s.timed, [])

    def test_the_weedwhacker_clear_cut_needs_2_ink_and_banishes_itself_and_a_chosen_vineling(self):
        """CLEAR-CUT '2 ⬡, Banish this item — Banish chosen Vineling character.' Not offered with 1 ink (1.5.3);
        only Vineling characters are choices (6.1.3.1)."""
        weed, pete = self.c('The Weedwhacker'), self.c('Pete - Created by the Vine')
        s = self.scenario(boards=[[self.at(weed)], [self.at(pete)]], ink=(1, 0))
        self.assertEqual([a['effect'] for a in self.actions(s, 'activate')], [0])
        s = self.scenario(boards=[[self.at(weed)], [self.at(pete), self.at(self.abuelita)]], ink=(2, 0))
        s = self.take(s, kind='activate', effect=1)
        self.assertEqual(self.labels(s.players[0].discard), ['The Weedwhacker'])
        self.assertEqual(self.targets(s), ['Pete - Created by the Vine'])
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[1].discard), ['Pete - Created by the Vine'])
        self.assertEqual(self.board_labels(s, 1), ['Abuelita - Loving Grandmother'])

    # ---- The Witch - Wily Woodcarver ----------------------------------------------------------------
    def test_the_witch_unsatisfied_customers_each_opponent_loses_1_lore_when_she_is_challenged(self):
        """'Whenever this character is challenged, each opponent loses 1 lore.' It triggers even though she is
        banished by the challenge; lore can't go below 0 (1.11.1); attacking with her triggers nothing."""
        witch = self.c('The Witch - Wily Woodcarver')
        s = self.scenario(boards=[[self.exerted(witch)], [self.at(self.callaghan)]], lore=(5, 3), active=1)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertIn('The Witch - Wily Woodcarver', self.labels(s.players[0].discard))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (5, 2))
        s = self.scenario(boards=[[self.exerted(witch)], [self.at(self.callaghan)]], lore=(5, 0), active=1)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(s.players[1].lore, 0)
        s = self.scenario(boards=[[self.at(witch)], [self.exerted(self.geese)]], lore=(5, 3))
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (5, 3))

    # ---- This Growing Pressure ----------------------------------------------------------------------
    def test_this_growing_pressure_chosen_opposing_character_cant_challenge_and_must_quest_during_their_next_turn(self):
        """'Chosen opposing character can't challenge and must quest during their next turn if able. Draw a card.'
        Compiled as Adventurous (8.16.2, 8.16.3) for their next turn only; Ward can't be chosen (8.15.1)."""
        song = self.c('This Growing Pressure')
        s = self.scenario(hands=[[song], []], boards=[[self.at(self.geese)],
                                                      [self.at(self.callaghan), self.at(self.abuelita), self.at(self.prince_ali)]],
                          ink=(3, 0))
        s = self.play(s, 'This Growing Pressure')
        self.assertEqual(self.targets(s), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')))
        self.assertEqual(len(s.players[0].hand), 1)                       # Draw a card.
        s = self.settle(self.take(s, kind='quest'))                        # my geese exert, so they can be challenged
        s = self.end_turn(s)
        callaghan = self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        self.assertFalse([a for a in self.actions(s, 'challenge') if a['source'] == callaghan])
        self.assertTrue([a for a in self.actions(s, 'challenge') if a['source'] != callaghan])
        self.assertEqual(self.actions(s, 'end'), [])                      # must quest first
        s = self.settle(self.take(s, kind='quest', source=callaghan))
        self.assertEqual(len(self.actions(s, 'end')), 1)
        s = self.end_turn(s)
        self.assertEqual(s.timed, [])

    def test_this_growing_pressure_still_draws_with_no_opposing_character(self):
        """6.1.2 / 1.7.7: with no legal choice the first effect does nothing and 'Draw a card.' still resolves."""
        s = self.scenario(hands=[[self.c('This Growing Pressure')], []], boards=[[], []], ink=(3, 0))
        s = self.settle(self.play(s, 'This Growing Pressure'))
        self.assertEqual(len(s.players[0].hand), 1)

    # ---- This Is Business ---------------------------------------------------------------------------
    def test_this_is_business_the_opponent_chooses_the_mode_and_you_choose_the_discard(self):
        """'Chosen opponent chooses one: • They reveal their hand and discard a card of your choice. They get 2 ink
        drops. • You draw a card and get 2 ink drops.'"""
        tib, arrows = self.c('This Is Business'), self.c('Three Arrows')
        s = self.scenario(hands=[[tib], [self.abuelita, arrows]], ink=(3, 0))
        s = self.take(self.play(s, 'This Is Business'), kind='resolve_action')
        self.assertEqual(s.selection['player'], 1)                        # the opponent picks the mode
        first = self.take(s, kind='vm_choice_mode', index=0)
        self.assertEqual(first.selection['player'], 0)                    # "of your choice"
        first = self.settle(self.take(first, kind='vm_reveal_hand_discard', index=1))
        self.assertEqual(self.labels(first.players[1].discard), ['Three Arrows'])
        self.assertEqual((first.players[1].ink_drops, first.players[0].ink_drops), (2, 0))
        second = self.settle(self.take(s, kind='vm_choice_mode', index=1))
        self.assertEqual((len(second.players[0].hand), second.players[0].ink_drops, second.players[1].ink_drops), (1, 2, 0))

    # ---- Thomas O'Malley - Savvy Vagabond ------------------------------------------------------------
    def test_thomas_omalley_lucky_break_puts_the_highest_cost_revealed_card_into_hand_and_the_rest_on_the_bottom(self):
        """'each player reveals the top card of their deck. Put the card with the highest cost revealed this way, or
        each card tied for highest cost, into its player's hand. Put the rest on the bottom of their players' decks.'"""
        tom = self.c("Thomas O'Malley - Savvy Vagabond")
        g, a = self.geese, self.abuelita
        s = self.settle(self.take(self.scenario(boards=[[self.at(tom)], []], decks=[[a, g, g], [g, a, a]]), kind='quest'))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[1].hand)), (['Abuelita - Loving Grandmother'], []))
        self.assertEqual(self.labels(s.players[1].deck)[-1], 'Abigail & Amelia - Gossiping Geese')
        s = self.settle(self.take(self.scenario(boards=[[self.at(tom)], []], decks=[[a, g], [a, g]]), kind='quest'))
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (1, 1))     # tie: both
        s = self.settle(self.take(self.scenario(boards=[[self.at(tom)], []], decks=[[g, a], []]), kind='quest'))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese'])  # empty deck reveals nothing

    # ---- Though I Have to Say Goodbye ---------------------------------------------------------------
    def test_though_i_have_to_say_goodbye_mills_3_then_counts_song_cards_in_your_discard_but_not_itself(self):
        """'Put the top 3 cards of your deck into your discard. Chosen character gets +1 ¤ this turn for each song
        card in your discard.' Counted once as it resolves (6.1.8); the song is in the Play zone while it resolves
        (4.3.3.2), so it doesn't count itself."""
        bye, song = self.c('Though I Have to Say Goodbye'), self.c('Be Our Guest')
        g, a = self.geese, self.abuelita
        s = self.scenario(hands=[[bye], []], boards=[[self.at(g)], [self.at(self.prince_ali)]],
                          decks=[[song, g, a, song, g], [g]], discards=[[song], []], ink=(2, 0))
        s = self.take(self.play(s, 'Though I Have to Say Goodbye'), kind='resolve_action')
        self.assertEqual(len(s.players[0].discard), 4)                    # 1 + 3 milled
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese'])   # Ward excluded
        s = self.settle(self.take(s, kind='vm_target', target=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(self.stat(s, 0, 'Abigail & Amelia - Gossiping Geese', 'strength'), 2 + 2)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 0, 'Abigail & Amelia - Gossiping Geese', 'strength'), 2)

    # ---- Three Arrows ---------------------------------------------------------------------------------
    def test_three_arrows_deals_2_then_you_may_deal_1_to_another_chosen_character(self):
        """'Deal 2 damage to chosen character. Then, you may deal 1 damage to another chosen character.' 'another'
        excludes the first choice (6.1.6); Ward can't be chosen (8.15.1); the 'may' can be declined (6.1.4)."""
        arrows = self.c('Three Arrows')
        board = [[self.at(self.geese)], [self.at(self.prince_ali), self.at(self.abuelita), self.at(self.callaghan)]]
        s = self.play(self.scenario(hands=[[arrows], []], boards=board, ink=(3, 0)), 'Three Arrows')
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot',
                                           'Abuelita - Loving Grandmother'])
        s = self.take(s, kind='resolve_action', target=self.uid(s, 1, 'Abuelita - Loving Grandmother'))
        accepted = self.take(s, kind='vm_optional', accept=True)
        self.assertEqual(self.targets(accepted), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot'])
        accepted = self.settle(self.take(accepted, kind='vm_target', target=self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')))
        self.assertEqual([b.damage for b in accepted.players[1].board], [0, 2, 1])
        declined = self.settle(self.take(s, kind='vm_optional', accept=False))
        self.assertEqual([b.damage for b in declined.players[1].board], [0, 2, 0])

    # ---- Tiana - Party Hostess ----------------------------------------------------------------------
    def test_tiana_party_hostess_ideal_venue_can_play_a_location_discarded_this_way_for_free(self):
        """'you may draw 2 cards, then choose and discard a card. If you discarded a location card this way, you may
        play it from your discard for free.' A location already in the discard is not 'this way' (6.1.11)."""
        hostess, agrabah, tundra = self.c('Tiana - Party Hostess'), self.agrabah, self.c('Zootopia - Tundratown')
        s = self.scenario(hands=[[hostess, agrabah], []], decks=[[self.geese, self.abuelita, self.geese], [self.geese]],
                          discards=[[tundra], []], ink=(7, 0))
        s = self.take(self.play(s, 'Tiana - Party Hostess'), kind='resolve')
        s = self.take(self.take(s, kind='vm_optional', accept=True), kind='discard_choice', indices=[0])   # Agrabah
        s = self.take(s, kind='vm_optional', accept=True)
        self.assertEqual(self.actions(s), [{'kind': 'vm_playrule', 'index': 1, 'method': 'free', 'exerted': False}])
        s = self.settle(self.take(s, kind='vm_playrule'))
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertEqual(self.board_labels(s, 0), ['Tiana - Party Hostess', 'Agrabah - Marketplace'])
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'])

    def test_tiana_party_hostess_declined_ideal_venue_draws_nothing_and_shift_costs_5(self):
        hostess = self.c('Tiana - Party Hostess')
        s = self.scenario(hands=[[hostess], []], decks=[[self.geese, self.abuelita], [self.geese]], ink=(7, 0))
        s = self.settle(self.take(self.take(self.play(s, 'Tiana - Party Hostess'), kind='resolve'),
                                  kind='vm_optional', accept=False))
        self.assertEqual((s.players[0].hand, len(s.players[0].deck)), ([], 2))
        waitress = self.c('Tiana - Diligent Waitress')
        for ink, offered in ((5, 1), (4, 0)):
            s = self.scenario(hands=[[hostess], []], boards=[[self.at(waitress)], []], ink=(ink, 0))
            self.assertEqual(len(self.actions(s, 'shift')), offered)

    # ---- Tiana - Restauranteur ----------------------------------------------------------------------
    def test_tiana_restauranteur_handpicked_may_draw_a_card_then_choose_and_discard(self):
        """'you may draw a card, then choose and discard a card.' Declining does neither (6.1.4); with an empty deck
        the discard still happens (6.1.2)."""
        tiana = self.c('Tiana - Restauranteur')
        s = self.play(self.scenario(hands=[[tiana, self.abuelita], []], decks=[[self.geese], [self.geese]], ink=(2, 0)),
                      'Tiana - Restauranteur')
        declined = self.settle(self.skip_option(s))
        self.assertEqual(self.labels(declined.players[0].hand), ['Abuelita - Loving Grandmother'])
        accepted = self.use(s)
        self.assertEqual(len(accepted.players[0].hand), 2)
        accepted = self.settle(self.take(accepted, kind='discard_choice', indices=[0]))
        self.assertEqual(self.labels(accepted.players[0].discard), ['Abuelita - Loving Grandmother'])
        s = self.play(self.scenario(hands=[[tiana, self.abuelita], []], decks=[[], [self.geese]], ink=(2, 0)),
                      'Tiana - Restauranteur')
        s = self.settle(self.use(s))
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], ['Abuelita - Loving Grandmother']))

    # ---- Tigger - Bouncing All the Way --------------------------------------------------------------
    def test_tigger_bouncing_all_the_way_may_return_a_chosen_cost_2_or_less_character_item_or_location(self):
        """'you may return chosen character, item, or location with cost 2 or less to their player's hand.'"""
        tigger, crutch, tundra = self.c('Tigger - Bouncing All the Way'), self.c("Tiny Tim's Crutch"), self.c('Zootopia - Tundratown')
        s = self.scenario(hands=[[tigger], []],
                          boards=[[self.at(self.geese), self.at(self.abuelita), self.at(crutch)],
                                  [self.at(self.prince_ali), self.at(tundra), self.at(self.agrabah), self.at(self.c('Big Book of Hunny'))]],
                          ink=(4, 0))
        s = self.play(s, 'Tigger - Bouncing All the Way')
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Big Book of Hunny', "Tiny Tim's Crutch",
                                           'Zootopia - Tundratown'])
        self.assertTrue([a for a in self.actions(s) if a.get('skip')])
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 1, 'Zootopia - Tundratown')))
        self.assertEqual(self.labels(s.players[1].hand), ['Zootopia - Tundratown'])

    # ---- Tigger - Hunny Barbarian -------------------------------------------------------------------
    def test_tigger_hunny_barbarian_protective_charge_readies_a_chosen_hunny_that_then_cant_quest(self):
        """'Once during your turn, whenever this character challenges another character, you may ready chosen Hunny
        character. If you do, that character can't quest for the rest of this turn.' Any Hunny (Tigger himself
        too), not Ward (8.15.1); once (6.1.13.2); not when he challenges a location."""
        tigger = self.c('Tigger - Hunny Barbarian')
        s = self.scenario(boards=[[self.at(tigger), self.exerted(self.piglet)],
                                  [self.exerted(self.geese), self.exerted(self.callaghan), self.at(self.c('Roo - Hunny Rogue'))]])
        s = self.take(s, kind='challenge', source=self.uid(s, 0, 'Tigger - Hunny Barbarian'),
                      target=self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(self.targets(s), ['Piglet - Hunny Mage Apprentice', 'Tigger - Hunny Barbarian'])
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 0, 'Tigger - Hunny Barbarian')))
        self.assertTrue(self.board(s, 0, 'Tigger - Hunny Barbarian').ready)
        s = self.take(s, kind='challenge', source=self.uid(s, 0, 'Tigger - Hunny Barbarian'))
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])

    def test_tigger_hunny_barbarian_readied_hunny_cant_quest_this_turn_only(self):
        tigger = self.c('Tigger - Hunny Barbarian')
        s = self.scenario(boards=[[self.at(tigger), self.exerted(self.piglet)], [self.exerted(self.geese)]])
        s = self.take(s, kind='challenge', source=self.uid(s, 0, 'Tigger - Hunny Barbarian'))
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 0, 'Piglet - Hunny Mage Apprentice')))
        self.assertTrue(self.board(s, 0, 'Piglet - Hunny Mage Apprentice').ready)
        self.assertEqual(self.actions(s, 'quest'), [])
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(len(self.actions(s, 'quest')), 1)
        loc = self.scenario(boards=[[self.at(tigger), self.exerted(self.piglet)], [self.at(self.c('Zootopia - Tundratown'))]])
        loc = self.take(loc, kind='challenge')
        self.assertEqual(loc.bag, [])

    # ---- Time to Go! --------------------------------------------------------------------------------
    def test_time_to_go_banishes_a_chosen_character_of_yours_to_draw_2_or_3_if_it_had_a_card_under(self):
        """'Banish chosen character of yours to draw 2 cards. If that character had a card under them, draw 3 cards
        instead.' [A] to [B] (6.1.5.1): no character of yours, no draw."""
        go, a, g = self.c('Time to Go!'), self.abuelita, self.geese
        s = self.scenario(hands=[[go], []], boards=[[self.at(g)], [self.at(a)]], decks=[[a] * 4, [g]], ink=(3, 0))
        s = self.play(s, 'Time to Go!')
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese'])
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 2)
        s = self.scenario(hands=[[go], []], boards=[[self.at(g, under=[{'card': a, 'facedown': True}])], []],
                          decks=[[a] * 4, [g]], ink=(3, 0))
        s = self.settle(self.play(s, 'Time to Go!'))
        self.assertEqual(len(s.players[0].hand), 3)
        s = self.scenario(hands=[[go], []], boards=[[], [self.at(a)]], decks=[[a] * 4, [g]], ink=(3, 0))
        s = self.settle(self.play(s, 'Time to Go!'))
        self.assertEqual((s.players[0].hand, self.board_labels(s, 1)), ([], ['Abuelita - Loving Grandmother']))

    # ---- Timon - Snowball Swiper --------------------------------------------------------------------
    def test_timon_get_rid_of_that_you_choose_a_non_character_card_the_opponent_discards(self):
        """'chosen opponent reveals their hand and discards a non-character card of your choice.'"""
        timon, arrows, crutch = self.c('Timon - Snowball Swiper'), self.c('Three Arrows'), self.c("Tiny Tim's Crutch")
        s = self.scenario(hands=[[timon], [self.abuelita, arrows, crutch, self.agrabah]], ink=(3, 0))
        s = self.take(self.play(s, 'Timon - Snowball Swiper'), kind='resolve')
        self.assertEqual(s.selection['player'], 0)
        self.assertEqual([a['index'] for a in self.actions(s)], [1, 2, 3])
        s = self.settle(self.take(s, kind='vm_reveal_hand_discard', index=2))
        self.assertEqual(self.labels(s.players[1].discard), ["Tiny Tim's Crutch"])
        s = self.settle(self.play(self.scenario(hands=[[timon], [self.abuelita]], ink=(3, 0)), 'Timon - Snowball Swiper'))
        self.assertEqual((self.labels(s.players[1].hand), s.players[1].discard), (['Abuelita - Loving Grandmother'], []))


# =====================================================================================================
class TimothyToTramp(AuditBase):

    # ---- Timothy Q. Mouse - Flight Instructor -------------------------------------------------------
    def test_timothy_q_mouse_gets_plus_1_lore_while_you_have_a_character_with_evasive(self):
        """LET'S SHOW 'EM, DUMBO! 'While you have a character with Evasive in play, this character gets +1 ◊.'
        Only your characters count (6.1.13.5); an Evasive granted to Timothy himself counts too."""
        tim = self.c('Timothy Q. Mouse - Flight Instructor')
        lore = lambda s: self.stat(s, 0, 'Timothy Q. Mouse - Flight Instructor', 'lore')
        self.assertEqual(lore(self.scenario(boards=[[self.at(tim), self.at(self.geese)], [self.at(self.dash)]])), 1)
        s = self.scenario(boards=[[self.at(tim), self.at(self.dash)], []])
        self.assertEqual(lore(s), 2)
        self.assertEqual(self.settle(self.take(s, kind='quest', source=self.uid(s, 0, 'Timothy Q. Mouse - Flight Instructor'))).players[0].lore, 2)
        kit = self.c('Tod - Playful Kit')
        s = self.scenario(boards=[[self.at(tim), self.at(kit)], []])
        s = self.take(self.use(self.take(s, kind='quest', source=self.uid(s, 0, 'Tod - Playful Kit'))), kind='vm_branch', index=1)
        s = self.settle(self.take(s, kind='vm_target', target=self.uid(s, 0, 'Timothy Q. Mouse - Flight Instructor')))
        self.assertEqual(lore(s), 2)

    # ---- Tinker Bell - Generous Fairy ---------------------------------------------------------------
    def test_tinker_bell_generous_fairy_may_take_a_character_from_the_top_4_and_bottoms_the_rest(self):
        """MAKE A NEW FRIEND: 'look at the top 4 cards of your deck. You may reveal a character card and put it into
        your hand. Put the rest on the bottom of your deck in any order.' (6.1.14.1: only from those 4)"""
        fairy, arrows, crutch = self.c('Tinker Bell - Generous Fairy'), self.c('Three Arrows'), self.c("Tiny Tim's Crutch")
        deck = [arrows, self.abuelita, crutch, self.geese, self.agrabah, self.callaghan]
        s = self.take(self.play(self.scenario(hands=[[fairy], []], decks=[deck, [self.geese]], ink=(4, 0)),
                                'Tinker Bell - Generous Fairy'), kind='resolve')
        self.assertEqual(self.actions(s), [{'kind': 'vm_look_take', 'index': 1}, {'kind': 'vm_look_take', 'index': 3},
                                           {'kind': 'vm_look_finish'}])
        taken = self.settle(self.take(s, kind='vm_look_take', index=1))
        self.assertEqual(self.labels(taken.players[0].hand), ['Abuelita - Loving Grandmother'])
        self.assertEqual(self.labels(taken.players[0].deck)[:2], ['Agrabah - Marketplace', 'Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(sorted(self.labels(taken.players[0].deck)[2:]), sorted(['Three Arrows', "Tiny Tim's Crutch",
                                                                                 'Abigail & Amelia - Gossiping Geese']))
        none = self.settle(self.take(s, kind='vm_look_finish'))
        self.assertEqual((none.players[0].hand, len(none.players[0].deck)), ([], 6))
        self.assertEqual(self.labels(none.players[0].deck)[:2], ['Agrabah - Marketplace', 'Abigail Callaghan - Seasoned Test Pilot'])

    # ---- Tinker Bell - Giant Fairy ------------------------------------------------------------------
    def test_tinker_bell_giant_fairy_rock_the_boat_deals_1_damage_to_each_opposing_character_ward_included(self):
        """'deal 1 damage to each opposing character.' No choice, so Ward characters are hit (8.15.2); your own
        characters and locations are not."""
        giant = self.c('Tinker Bell - Giant Fairy')
        s = self.scenario(hands=[[giant], []], boards=[[self.at(self.geese)],
                                                       [self.at(self.abuelita), self.at(self.prince_ali), self.at(self.c('Zootopia - Tundratown'))]],
                          ink=(6, 0))
        s = self.settle(self.play(s, 'Tinker Bell - Giant Fairy'))
        self.assertEqual([b.damage for b in s.players[1].board], [1, 1, 0])
        self.assertEqual(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').damage, 0)
        s = self.scenario(hands=[[giant], []], boards=[[self.at(self.c('Tinker Bell - Curious Fairy'))], []], ink=(4, 0))
        self.assertEqual(len(self.actions(s, 'shift')), 1)                 # Shift 4

    def test_tinker_bell_giant_fairy_puny_pirate_may_deal_2_to_a_chosen_opposing_character_after_a_challenge_banish(self):
        """'During your turn, whenever this character banishes another character in a challenge, you may deal 2
        damage to chosen opposing character.' It also triggers when she is banished in the same challenge
        (1.8.1.4, 7.4.3); not on the opponent's turn (6.1.13.1); Ward can't be chosen (8.15.1)."""
        giant = self.c('Tinker Bell - Giant Fairy')
        s = self.scenario(boards=[[self.at(giant)], [self.exerted(self.geese), self.at(self.abuelita), self.at(self.prince_ali)]])
        s = self.take(s, kind='challenge', source=self.uid(s, 0, 'Tinker Bell - Giant Fairy'))
        self.assertEqual(self.targets(s), ['Abuelita - Loving Grandmother'])
        self.assertEqual(self.board(self.settle(self.skip_option(s)), 1, 'Abuelita - Loving Grandmother').damage, 0)
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 1, 'Abuelita - Loving Grandmother')))
        self.assertEqual(self.board(s, 1, 'Abuelita - Loving Grandmother').damage, 2)
        s = self.scenario(boards=[[self.at(giant, damage=4)], [self.exerted(self.geese), self.at(self.abuelita)]])
        s = self.take(s, kind='challenge', source=self.uid(s, 0, 'Tinker Bell - Giant Fairy'))
        self.assertEqual(self.labels(s.players[0].discard), ['Tinker Bell - Giant Fairy'])
        s = self.settle(self.use(s))
        self.assertEqual(self.board(s, 1, 'Abuelita - Loving Grandmother').damage, 2)
        s = self.scenario(boards=[[self.exerted(giant)], [self.at(self.geese), self.at(self.abuelita)]], active=1)
        s = self.take(s, kind='challenge', source=self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(s.bag, [])

    # ---- Tinker Bell - Most Helpful -----------------------------------------------------------------
    def test_tinker_bell_most_helpful_pixie_dust_chosen_character_gains_evasive_this_turn(self):
        """'When you play this character, chosen character gains Evasive this turn.' Any character but an opposing
        Ward one (8.15.1); this turn (6.1.13.4)."""
        s = self.scenario(hands=[[self.c('Tinker Bell - Most Helpful')], []],
                          boards=[[self.at(self.geese)], [self.at(self.abuelita), self.at(self.prince_ali)]], ink=(4, 0))
        s = self.play(s, 'Tinker Bell - Most Helpful')
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother',
                                           'Tinker Bell - Most Helpful'])
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {})

    # ---- Tinker Bell - Snowflake Collector ----------------------------------------------------------
    def test_tinker_bell_snowflake_collector_evasive_at_4_cards_in_hand_and_plus_3_lore_at_7(self):
        """FLURRY OF DELIGHT 'While you have 4 or more cards in your hand, this character gains Evasive.'
        SPECTACULAR FIND 'While you have 7 or more cards in your hand, this character gets +3 ◊.' (6.1.13.5)"""
        collector = self.c('Tinker Bell - Snowflake Collector')
        for cards, keywords, lore in ((3, {}, 1), (4, {'Evasive': 1}, 1), (6, {'Evasive': 1}, 1), (7, {'Evasive': 1}, 4)):
            with self.subTest(cards=cards):
                s = self.scenario(hands=[[self.geese] * cards, []], boards=[[self.at(collector)], []])
                self.assertEqual(self.kw(s, 0, 'Tinker Bell - Snowflake Collector'), keywords)
                self.assertEqual(self.stat(s, 0, 'Tinker Bell - Snowflake Collector', 'lore'), lore)
        s = self.scenario(hands=[[], [self.geese] * 7], boards=[[self.at(collector)], []])     # "your" hand only
        self.assertEqual(self.kw(s, 0, 'Tinker Bell - Snowflake Collector'), {})

    # ---- Tinker Bell - Temperamental Fairy ----------------------------------------------------------
    def test_tinker_bell_temperamental_fairy_exerts_a_chosen_opposing_character_with_2_strength_or_less(self):
        """HARMLESS DIVERSION: 'exert chosen opposing character with 2 ¤ or less.' Mandatory; Ward excluded."""
        fairy = self.c('Tinker Bell - Temperamental Fairy')
        s = self.scenario(hands=[[fairy], []], boards=[[self.at(self.geese)],
                                                       [self.at(self.abuelita), self.at(self.dash), self.at(self.aurora), self.at(self.geese)]],
                          ink=(5, 0))
        s = self.play(s, 'Tinker Bell - Temperamental Fairy')
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Dash Parr - Dodgeball Dynamo'])
        self.assertFalse([a for a in self.actions(s) if a.get('skip')])
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 1, 'Dash Parr - Dodgeball Dynamo')))
        self.assertFalse(self.board(s, 1, 'Dash Parr - Dodgeball Dynamo').ready)
        s = self.scenario(hands=[[fairy], []], boards=[[self.at(self.c('Tinker Bell - Curious Fairy'))], []], ink=(3, 0))
        self.assertEqual(len(self.actions(s, 'shift')), 1)                 # Shift 3

    # ---- Tinker Bell - Tiny Tactician ---------------------------------------------------------------
    def test_tinker_bell_tiny_tactician_battle_plans_needs_her_dry_and_draws_then_discards(self):
        """'⟳ — Draw a card, then choose and discard a card.' An ⟳ cost needs a dry character (6.3.1.1)."""
        tactician = self.c('Tinker Bell - Tiny Tactician')
        self.assertEqual(self.actions(self.scenario(boards=[[self.at(tactician, dry=False)], []], hands=[[self.abuelita], []]),
                                      'activate'), [])
        s = self.scenario(boards=[[self.at(tactician)], []], hands=[[self.abuelita], []], decks=[[self.geese] * 2, [self.geese]])
        s = self.take(self.take(s, kind='activate'), kind='resolve_action')
        self.assertEqual(len(s.players[0].hand), 2)
        s = self.settle(self.take(s, kind='discard_choice', indices=[0]))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)),
                         (['Abigail & Amelia - Gossiping Geese'], ['Abuelita - Loving Grandmother']))
        self.assertFalse(self.board(s, 0, 'Tinker Bell - Tiny Tactician').ready)

    # ---- Tiny Tim's Crutch --------------------------------------------------------------------------
    def test_tiny_tims_crutch_at_your_side_gives_a_chosen_character_support_this_turn(self):
        """'⟳ — Chosen character gains Support this turn.' Usable the turn the item is played (5.5.4); Support
        (8.13.1) then adds the quester's strength to another chosen character this turn."""
        crutch = self.c("Tiny Tim's Crutch")
        s = self.scenario(hands=[[crutch], []], boards=[[self.at(self.geese), self.at(self.abuelita)],
                                                        [self.at(self.prince_ali)]], ink=(1, 0))
        s = self.take(self.play(s, "Tiny Tim's Crutch"), kind='activate')
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {'Support': 1})
        s = self.take(s, kind='quest', source=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese'))
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 0, 'Abuelita - Loving Grandmother')))
        self.assertEqual(self.stat(s, 0, 'Abuelita - Loving Grandmother', 'strength'), 3 + 2)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {})

    # ---- To Wither a Flower -------------------------------------------------------------------------
    def test_to_wither_a_flower_deals_2_damage_to_each_opposing_damaged_character(self):
        """'Deal 2 damage to each opposing damaged character.' Ward is hit (8.15.2); undamaged, own characters and
        locations are not. Sung by a cost 4 character, not cost 3 (5.4.4)."""
        song = self.c('To Wither a Flower')
        s = self.scenario(hands=[[song], []],
                          boards=[[self.at(self.geese, damage=1)],
                                  [self.at(self.callaghan, damage=1), self.at(self.c('Scuttle - Birdbrained'), damage=1),
                                   self.at(self.abuelita), self.at(self.agrabah, damage=1)]], ink=(4, 0))
        s = self.settle(self.play(s, 'To Wither a Flower'))
        self.assertEqual([b.damage for b in s.players[1].board], [3, 3, 0, 1])
        self.assertEqual(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').damage, 1)
        for singer, offered in (('Tinker Bell - Most Helpful', 1), ('Tinker Bell - Snowflake Collector', 0)):
            s = self.scenario(hands=[[song], []], boards=[[self.at(self.c(singer))], []])
            self.assertEqual(len(self.actions(s, 'sing')), offered, singer)

    # ---- Tod & Copper - Best of Friends -------------------------------------------------------------
    def test_tod_and_copper_shift_2_onto_a_character_named_tod_or_copper(self):
        """Shift 2 (8.10.1). The card is named Tod & Copper, Tod and Copper (5.2.6.1)."""
        pals = self.c('Tod & Copper - Best of Friends')
        for base, ink, offered in (('Tod - All Alone', 2, 1), ('Copper - Hound Pup', 2, 1), ('Tod - All Alone', 1, 0),
                                   ('Abigail & Amelia - Gossiping Geese', 4, 0)):
            with self.subTest(base=base, ink=ink):
                s = self.scenario(hands=[[pals], []], boards=[[self.at(self.c(base))], []], ink=(ink, 0))
                self.assertEqual(len(self.actions(s, 'shift')), offered)

    # ---- Tod - Clever Fox ---------------------------------------------------------------------------
    def test_tod_clever_fox_problem_solving_draws_2_then_discards_1(self):
        """'When you play this character, draw 2 cards, then choose and discard a card.' Mandatory."""
        fox = self.c('Tod - Clever Fox')
        s = self.play(self.scenario(hands=[[fox, self.abuelita], []], decks=[[self.geese] * 3, [self.geese]], ink=(3, 0)),
                      'Tod - Clever Fox')
        self.assertFalse([a for a in self.actions(s) if a.get('skip')])
        s = self.take(s, kind='resolve')
        self.assertEqual(len(s.players[0].hand), 3)
        s = self.settle(self.take(s, kind='discard_choice', indices=[0]))
        self.assertEqual((len(s.players[0].hand), self.labels(s.players[0].discard)), (2, ['Abuelita - Loving Grandmother']))

    # ---- Tod - Knows All the Tricks -----------------------------------------------------------------
    def test_tod_knows_all_the_tricks_impressive_leaps_may_ready_him_twice_per_turn(self):
        """'Twice during your turn, whenever this character is chosen for an action or an item's ability, you may
        ready him.' A third time resolves with no effect (6.1.13.2); a declined use is not counted (6.1.1)."""
        tod = self.c('Tod - Knows All the Tricks')
        s = self.scenario(hands=[[self.rahr] * 4, []], boards=[[self.exerted(tod)], [self.at(self.geese)]], ink=(4, 0))
        s = self.play(s, 'Rahr!')
        s = self.settle(self.skip_option(self.take(s, kind='resolve_action', target=self.uid(s, 0, 'Tod - Knows All the Tricks'))))
        self.assertEqual(s.resolved_counts, {})
        for _ in range(2):
            s = self.play(s, 'Rahr!')
            s = self.settle(self.use(self.take(s, kind='resolve_action', target=self.uid(s, 0, 'Tod - Knows All the Tricks'))))
            self.assertTrue(self.board(s, 0, 'Tod - Knows All the Tricks').ready)
            s = self.settle(self.take(s, kind='quest', source=self.uid(s, 0, 'Tod - Knows All the Tricks')))
        s = self.play(s, 'Rahr!')
        s = self.take(s, kind='resolve_action', target=self.uid(s, 0, 'Tod - Knows All the Tricks'))
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])

    def test_tod_knows_all_the_tricks_triggers_for_an_item_but_not_a_character_ability_or_the_opponents_turn(self):
        tod = self.c('Tod - Knows All the Tricks')
        s = self.scenario(boards=[[self.exerted(tod), self.at(self.c('The Weedwhacker'))], []], ink=(1, 0))
        s = self.take(self.take(s, kind='activate', effect=0), kind='resolve_action', target=self.uid(s, 0, 'Tod - Knows All the Tricks'))
        self.assertTrue(self.board(self.settle(self.use(s)), 0, 'Tod - Knows All the Tricks').ready)
        s = self.scenario(hands=[[self.c('Tinker Bell - Most Helpful')], []], boards=[[self.exerted(tod)], []], ink=(4, 0))
        s = self.take(self.play(s, 'Tinker Bell - Most Helpful'), kind='resolve', target=self.uid(s, 0, 'Tod - Knows All the Tricks'))
        self.assertEqual(s.bag, [])
        s = self.scenario(hands=[[], [self.rahr]], boards=[[self.exerted(tod)], [self.at(self.geese)]], ink=(0, 1), active=1)
        s = self.take(self.play(s, 'Rahr!'), kind='resolve_action', target=self.uid(s, 0, 'Tod - Knows All the Tricks'))
        self.assertEqual(s.bag, [])

    # ---- Tod - Playful Kit --------------------------------------------------------------------------
    def test_tod_playful_kit_look_at_this_gains_1_lore_or_gives_your_character_evasive_until_your_next_turn(self):
        """'Whenever this character quests, choose one: • Gain 1 lore. • Chosen character of yours gains Evasive
        until the start of your next turn.' (6.1.13.3)"""
        kit = self.c('Tod - Playful Kit')
        s = self.scenario(boards=[[self.at(kit), self.at(self.geese)], [self.at(self.callaghan)]])
        s = self.use(self.take(s, kind='quest', source=self.uid(s, 0, 'Tod - Playful Kit')))
        self.assertEqual(self.settle(self.take(s, kind='vm_branch', index=0)).players[0].lore, 3)
        s = self.take(s, kind='vm_branch', index=1)
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Tod - Playful Kit'])
        s = self.settle(self.take(s, kind='vm_target', target=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(s.players[0].lore, 2)
        s = self.settle(self.take(s, kind='quest', source=self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {'Evasive': 1})
        self.assertEqual({a['target'] for a in self.actions(s, 'challenge')}, {self.uid(s, 0, 'Tod - Playful Kit')})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {})

    # ---- Touch the Sky ------------------------------------------------------------------------------
    def test_touch_the_sky_moves_a_character_of_yours_for_free_and_draws_that_locations_lore(self):
        """'Move a character of yours to a location for free. Then, draw cards equal to that location's ◊.' Only
        your characters and your locations (4.7.1); an exerted character can move; no location, no draw."""
        sky, fat_cat = self.c('Touch the Sky'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(hands=[[sky], []], boards=[[self.at(self.geese), self.exerted(self.abuelita), self.at(self.agrabah),
                                                      self.at(self.c('Zootopia - Tundratown'))],
                                                     [self.at(fat_cat), self.at(self.callaghan)]],
                          decks=[[self.geese] * 4, [self.geese]], ink=(2, 0))
        s = self.take(self.play(s, 'Touch the Sky'), kind='resolve_action')
        self.assertEqual(self.targets(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'])
        s = self.take(s, kind='vm_move_character', target=self.uid(s, 0, 'Abuelita - Loving Grandmother'))
        self.assertEqual(self.targets(s), ['Agrabah - Marketplace', 'Zootopia - Tundratown'])
        s = self.settle(self.take(s, kind='vm_move_location', target=self.uid(s, 0, 'Agrabah - Marketplace')))
        self.assertEqual(self.board(s, 0, 'Abuelita - Loving Grandmother').location, self.uid(s, 0, 'Agrabah - Marketplace'))
        self.assertEqual((len(s.players[0].hand), s.players[0].ready_ink), (2, 0))
        s = self.scenario(hands=[[sky], []], boards=[[self.at(self.abuelita)], []], decks=[[self.geese] * 4, [self.geese]], ink=(2, 0))
        s = self.settle(self.play(s, 'Touch the Sky'))
        self.assertEqual(s.players[0].hand, [])

    # ---- Toulouse - Rough and Tumble ----------------------------------------------------------------
    def test_toulouse_unbecoming_behavior_stops_opponents_playing_actions_until_the_start_of_your_next_turn(self):
        """'opponents can't play actions until the start of your next turn.' You still can; songs can't be sung
        either (singing plays the song, 5.4.4); it ends at the start of your next turn (6.1.13.3)."""
        toulouse, song = self.c('Toulouse - Rough and Tumble'), self.c('Be Our Guest')
        s = self.scenario(hands=[[toulouse, self.rahr], [self.rahr, song, self.geese]], boards=[[], [self.at(self.abuelita)]],
                          ink=(3, 3))
        s = self.settle(self.play(s, 'Toulouse - Rough and Tumble'))
        self.assertEqual([self.hand_label(s, a) for a in self.actions(s, 'play')], ['Rahr!'])
        s = self.end_turn(s)
        s.players[1].ready_ink = 3
        self.assertEqual({self.hand_label(s, a) for a in self.actions(s) if a['kind'] in ('play', 'sing')},
                         {'Abigail & Amelia - Gossiping Geese'})
        s = self.end_turn(self.end_turn(s))
        s.players[1].ready_ink = 3
        self.assertTrue({'Rahr!', 'Be Our Guest'} <= {self.hand_label(s, a) for a in self.actions(s) if a['kind'] in ('play', 'sing')})

    # ---- Tramp - Quick on His Feet ------------------------------------------------------------------
    def test_tramp_give_chase_exerts_a_chosen_character_with_1_strength_or_less_or_gains_rush_this_turn(self):
        """'choose one: • Exert chosen character with 1 ¤ or less. • This character gains Rush this turn.'"""
        tramp, curious = self.c('Tramp - Quick on His Feet'), self.c('Tinker Bell - Curious Fairy')
        s = self.scenario(hands=[[tramp], []], boards=[[self.at(curious)], [self.at(self.dash), self.at(self.aurora),
                                                                            self.at(self.geese), self.exerted(self.abuelita)]],
                          ink=(2, 0))
        s = self.take(self.play(s, 'Tramp - Quick on His Feet'), kind='resolve')
        exert = self.take(s, kind='vm_branch', index=0)
        self.assertEqual(self.targets(exert), ['Dash Parr - Dodgeball Dynamo', 'Tinker Bell - Curious Fairy'])
        exert = self.settle(self.take(exert, kind='vm_target', target=self.uid(s, 1, 'Dash Parr - Dodgeball Dynamo')))
        self.assertFalse(self.board(exert, 1, 'Dash Parr - Dodgeball Dynamo').ready)
        rush = self.settle(self.take(s, kind='vm_branch', index=1))
        self.assertEqual(self.kw(rush, 0, 'Tramp - Quick on His Feet'), {'Rush': 1})
        tramp_uid = self.uid(rush, 0, 'Tramp - Quick on His Feet')       # Rush: he can challenge the turn he's played
        self.assertEqual([a['target'] for a in self.actions(rush, 'challenge') if a['source'] == tramp_uid],
                         [self.uid(rush, 1, 'Abuelita - Loving Grandmother')])
        rush = self.end_turn(rush)
        self.assertEqual(self.kw(rush, 0, 'Tramp - Quick on His Feet'), {})


if __name__ == '__main__':
    unittest.main()
