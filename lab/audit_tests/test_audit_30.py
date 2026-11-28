"""Card-by-card rules audit, batch 30 (Stitch - Naughty Experiment .. The Family Scattered).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
rules is pinned. Problems and Rust divergences found by this audit are described in
data/audit-notes/30.json and deliberately not pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_30

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
import engine as engine_module
from experiment_core import acting_seat
from planner.match import engine_and_cards

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
EXECUTABLE_JSON = LAB / 'engine-rs/data/executable.min.json'
BATCH = BATCHES / '30.txt'


def exerted(card, **extra):
    return {'card': card, 'ready': False, 'dry': True, **extra}


def drying(card, **extra):
    return {'card': card, 'dry': False, **extra}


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
    def geese(self):  # vanilla 2-cost 2/2, lore 2, Storyborn Ally (not a Hero)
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

    @property
    def crime_fighter(self):  # vanilla 1-cost 2/2 Hero
        return self.c('Darkwing Duck - Crime Fighter')

    @property
    def omnidroid(self):  # vanilla 1-cost 2/2 Robot
        return self.c('Omnidroid - V.8')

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

    def take(self, s, **match):
        return self.step(s, lambda a: all(a.get(k) == v for k, v in match.items()))

    def kinds(self, s, kind):
        return [a for a in self.actions(s) if a['kind'] == kind]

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

    def skip(self, options):
        return next(a for a in options if a.get('skip'))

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
            if a.get('target') is not None and not a.get('skip'):
                _, b = self.e.find(s, a['target'])
                out.append(self.e.cards[b.card]['label'])
        return sorted(out)

    def target(self, s, seat, label):
        uid = self.uid_of(s, seat, label)
        return self.step(s, lambda a: a.get('target') == uid and not a.get('skip'))

    def end_turn(self, s):
        s = self.step(s, lambda a: a['kind'] == 'end')
        return self.settle(s)

    def challenge(self, s, attacker, defender, attacker_seat=None, defender_seat=None):
        attacker_seat = s.active if attacker_seat is None else attacker_seat
        defender_seat = 1 - s.active if defender_seat is None else defender_seat
        a_uid, d_uid = self.uid_of(s, attacker_seat, attacker), self.uid_of(s, defender_seat, defender)
        return self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == a_uid and a['target'] == d_uid)

    def can_challenge(self, s, attacker, seat=None):
        uid = self.uid_of(s, s.active if seat is None else seat, attacker)
        return any(a['kind'] == 'challenge' and a['source'] == uid for a in self.actions(s))

    def can_quest(self, s, label):
        uid = self.uid_of(s, s.active, label)
        return any(a['kind'] == 'quest' and a['source'] == uid for a in self.actions(s))

    def activations(self, s, label):
        uid = self.uid_of(s, s.active, label)
        return [a for a in self.actions(s) if a['kind'] == 'activate' and a['source'] == uid]

    def activate(self, s, label, effect=0):
        uid = self.uid_of(s, s.active, label)
        return self.step(s, lambda a: a['kind'] == 'activate' and a['source'] == uid and a.get('effect') == effect)

    def strength(self, s, seat, label):
        return self.e.stat(self.board(s, seat, label), 'strength', s)

    def kw(self, s, seat, label):
        return self.e.keywords(s, self.board(s, seat, label))


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

    SHIFT_VARIANTS = {  # printed keyword -> the shift_mode static both engines compile it to (8.10.8)
        'Sulley & Boo - Scare Buddies': ({'Combo Shift': 4}, {'variant': 'combo', 'amount': 4}),
        'Sun Yee - Red Panda Spirit': ({'Temporary Red Panda Shift': 2},
                                       {'variant': 'classification', 'amount': 2, 'temporary': True,
                                        'base_filter': {'type': 'Character', 'classification': 'Red Panda'}}),
    }

    def batch(self):
        return [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]

    def test_printed_cost_ink_type_stats_classifications_keywords_match_both_engines(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        exported = json.loads(EXECUTABLE_JSON.read_text())['cards']
        rust = {v['label']: v for v in (exported.values() if isinstance(exported, dict) else exported)}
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
                self.assertEqual(rust[label]['type'], p['type'])
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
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
        """Both engines read one compiled program per card; only documentation fields differ."""
        exported = json.loads(EXECUTABLE_JSON.read_text())['cards']
        rust = {v['label']: v for v in (exported.values() if isinstance(exported, dict) else exported)}
        docs = ('source_text', 'ontology_effect', 'ruling')
        strip = lambda rows: [{k: v for k, v in r.items() if k not in docs} for r in rows]
        for label in self.batch():
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual(rust[label]['effects'], strip(c['effects']))
                self.assertEqual(rust[label]['statics'], strip(c['statics']))

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        expected = {'Stitch - Protector of Frogs': {}, 'Sven - Official Ice Deliverer': {},
                    'Taurus Bulba - Steerminator': {}, 'Syndrome - Evil Inventor': {'Alert': 1},
                    'Sven - Leaping Reindeer': {'Rush': 1, 'Challenger': 3, 'Evasive': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual((c['keywords'], c['effects'], c['statics']), (keywords, [], []))

    def test_shift_4_costs_are_the_printed_numbers(self):
        """8.10.1: Shift N lets you pay N onto a same-named character (numbers only; Shift itself is audited elsewhere)."""
        cases = (('Stitch - Rock Star', 'Stitch - Protector of Frogs', 4),
                 ('Syndrome - Out for Revenge', 'Syndrome - Evil Inventor', 4))
        for card, base, n in cases:
            with self.subTest(card=card):
                short = self.scenario(hands=[[self.c(card)], []], boards=[[self.c(base)], []], ink=(n - 1, 0))
                enough = self.scenario(hands=[[self.c(card)], []], boards=[[self.c(base)], []], ink=(n, 0))
                self.assertEqual(self.kinds(short, 'shift'), [])
                self.assertEqual(len(self.kinds(enough, 'shift')), 1)
                self.assertEqual(self.kinds(enough, 'play'), [], 'printed cost 6 is not affordable with 4 ink')


# =====================================================================================================
class StitchCards(AuditBase):
    def test_stitch_naughty_experiment_i_dare_you_reckless_until_the_start_of_your_next_turn(self):
        """I DARE YOU: 6.3.1.1 (exert cost: dry only), 8.15.1 (no opposing Ward), 8.7.2-8.7.3 (Reckless: can't quest,
        can't end the turn while it can challenge), 6.1.13.3 (until the start of the caster's next turn)."""
        stitch = self.c('Stitch - Naughty Experiment')
        self.assertEqual(self.activations(self.scenario(boards=[[drying(stitch)], [self.abuelita]]), 'Stitch - Naughty Experiment'), [])
        s = self.scenario(boards=[[stitch, exerted(self.tink)], [self.abuelita, self.prince_ali]])
        s = self.activate(s, 'Stitch - Naughty Experiment')
        self.assertEqual(self.target_labels(s), ['Abuelita - Loving Grandmother'], 'opposing only, Ward excluded')
        s = self.settle(self.target(s, 1, 'Abuelita - Loving Grandmother'))
        self.assertFalse(self.board(s, 0, 'Stitch - Naughty Experiment').ready, 'the exert cost was paid')
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1, 'Abuelita - Loving Grandmother'), {'Reckless': 1})
        self.assertFalse(self.can_quest(s, 'Abuelita - Loving Grandmother'))
        self.assertEqual(self.kinds(s, 'end'), [], 'Reckless: must challenge while able')
        s = self.settle(self.challenge(s, 'Abuelita - Loving Grandmother', 'Tinker Bell - Curious Fairy'))
        self.assertEqual(len(self.kinds(s, 'end')), 1)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1, 'Abuelita - Loving Grandmother'), {}, 'gone at the start of your next turn')

    def test_stitch_naughty_experiment_only_ward_opponents_cost_paid_no_effect(self):
        """1.7.7: with no legal choice the ability still resolves (cost paid) with no effect."""
        s = self.scenario(boards=[[self.c('Stitch - Naughty Experiment')], [self.prince_ali]])
        s = self.activate(s, 'Stitch - Naughty Experiment')
        self.assertEqual(self.actions(s), [{'kind': 'resolve_action', 'no_target': True}])
        s = self.settle(s)
        self.assertEqual(self.kw(s, 1, 'Aladdin - Prince Ali'), {'Ward': 1})

    def test_stitch_rock_star_adoring_fans_may_exert_a_played_cost_2_or_less_character_to_draw(self):
        """ADORING FANS: 'whenever you play' (own plays only), printed cost <= 2, 6.1.4 may, 6.1.5.1 [A] exert them to [B] draw."""
        rock = self.c('Stitch - Rock Star')
        s = self.play(self.scenario(hands=[[self.geese, self.abuelita], []], boards=[[rock], []], ink=(5, 0)),
                      'Abigail & Amelia - Gossiping Geese')
        self.assertEqual(len(s.bag), 1)
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), 'may')
        drawn = self.settle(s)
        self.assertFalse(self.board(drawn, 0, 'Abigail & Amelia - Gossiping Geese').ready)
        self.assertEqual(len(drawn.players[0].hand), 2)
        declined = self.settle(s, self.skip)
        self.assertTrue(self.board(declined, 0, 'Abigail & Amelia - Gossiping Geese').ready)
        self.assertEqual(len(declined.players[0].hand), 1)
        s = self.play(drawn, 'Abuelita - Loving Grandmother')
        self.assertEqual(s.bag, [], 'cost 3 does not trigger')
        s = self.end_turn(self.scenario(hands=[[], [self.geese]], boards=[[rock], []], ink=(0, 2)))
        self.assertEqual(self.play(s, 'Abigail & Amelia - Gossiping Geese').bag, [], 'opponent plays do not trigger')

    def test_stitch_rock_star_no_draw_when_the_played_character_cannot_be_exerted(self):
        """6.1.5.1: 'exert them' can't be performed on a character that entered exerted (Bodyguard), so no draw;
        with two Rock Stars the second trigger finds the character already exerted."""
        rock, david = self.c('Stitch - Rock Star'), self.c('David - Protective Snowboarder')
        s = self.play(self.scenario(hands=[[david], []], boards=[[rock], []], ink=(2, 0)), 'David - Protective Snowboarder', exerted=True)
        s = self.settle(s)
        self.assertEqual(s.players[0].hand, [])
        s = self.play(self.scenario(hands=[[self.geese], []], boards=[[rock, rock], []], ink=(2, 0)), 'Abigail & Amelia - Gossiping Geese')
        self.assertEqual(len(s.bag), 2)
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 1, 'one draw only')


class SongsAndActions(AuditBase):
    def test_strange_things_up_to_2_chosen_characters_cant_quest_until_your_next_turn_and_draw(self):
        """6.1.3 up to 2 (any side, no repeats, 0 allowed), 8.15.1 Ward, 6.1.13.3 until the start of your next turn; Draw a card."""
        s = self.scenario(hands=[[self.c('Strange Things')], []], boards=[[self.geese, self.tink], [self.abuelita, self.prince_ali, self.callaghan]],
                          decks=[[self.tink] * 4, [self.geese] * 4], ink=(4, 0))
        s = self.step(self.play(s, 'Strange Things'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot',
                                                 'Abuelita - Loving Grandmother', 'Tinker Bell - Curious Fairy'])
        self.assertIn({'kind': 'vm_choose_finish'}, self.actions(s))
        s = self.target(s, 0, 'Abigail & Amelia - Gossiping Geese')
        s = self.settle(self.target(s, 1, 'Abuelita - Loving Grandmother'))
        self.assertEqual(self.labels(s.players[0].hand), ['Tinker Bell - Curious Fairy'])
        self.assertFalse(self.can_quest(s, 'Abigail & Amelia - Gossiping Geese'))
        s = self.end_turn(s)
        self.assertFalse(self.can_quest(s, 'Abuelita - Loving Grandmother'), 'still restricted on the opponent\'s turn')
        self.assertTrue(self.can_quest(s, 'Abigail Callaghan - Seasoned Test Pilot'))
        s = self.end_turn(s)
        self.assertTrue(self.can_quest(s, 'Abigail & Amelia - Gossiping Geese'), 'ends at the start of your next turn')
        none = self.scenario(hands=[[self.c('Strange Things')], []], boards=[[self.geese], []], ink=(4, 0))
        none = self.settle(self.step(self.play(none, 'Strange Things'), lambda a: a['kind'] == 'resolve_action'),
                           lambda o: next(a for a in o if a['kind'] == 'vm_choose_finish'))
        self.assertTrue(self.can_quest(none, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(len(none.players[0].hand), 1, 'draws even when 0 characters are chosen')

    def test_strength_of_a_raging_fire_damage_equals_your_characters_in_play(self):
        """Count your characters as the effect resolves (6.1.8 single number), chosen character either side, 8.15.1 Ward."""
        s = self.scenario(hands=[[self.c('Strength of a Raging Fire')], []],
                          boards=[[self.geese, self.tink, self.abuelita], [self.callaghan, self.prince_ali, self.geese]], ink=(3, 0))
        s = self.play(s, 'Strength of a Raging Fire')
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        self.assertIn('Tinker Bell - Curious Fairy', self.target_labels(s), 'your own characters can be chosen')
        s = self.settle(self.target(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertEqual(self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage, 3, 'three of yours; opponents\' do not count')
        s = self.play(self.scenario(hands=[[self.c('Strength of a Raging Fire')], []], boards=[[], [self.callaghan]], ink=(3, 0)),
                      'Strength of a Raging Fire')
        s = self.settle(s)
        self.assertEqual(self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage, 0)
        self.assertFalse(any(r['event'] == 'damage_dealt' for r in s.history), 'no characters: 0 damage is dealt')

    def test_strike_a_good_match_draw_2_then_choose_and_discard_a_card(self):
        """6.1.5 'then': draw 2 first; 7.3.4 the player chooses the discard from the whole hand, drawn cards included."""
        s = self.scenario(hands=[[self.c('Strike a Good Match'), self.abuelita], []], decks=[[self.tink, self.callaghan, self.geese], []], ink=(2, 0))
        s = self.step(self.play(s, 'Strike a Good Match'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.kinds(s, 'discard_choice'), [{'kind': 'discard_choice', 'indices': [i]} for i in range(3)])
        s = self.settle(self.take(s, kind='discard_choice', indices=[2]))
        self.assertEqual(self.labels(s.players[0].hand), ['Abuelita - Loving Grandmother', 'Tinker Bell - Curious Fairy'])
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', self.labels(s.players[0].discard))

    def test_sudden_chill_each_opponent_chooses_and_discards_a_card(self):
        """The opponent makes the choice (7.3.4); an empty hand discards nothing."""
        s = self.scenario(hands=[[self.c('Sudden Chill')], [self.abuelita, self.callaghan]], ink=(2, 0))
        s = self.step(self.play(s, 'Sudden Chill'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(acting_seat(s), 1)
        self.assertEqual(len(self.kinds(s, 'discard_choice')), 2)
        s = self.settle(self.take(s, kind='discard_choice', indices=[1]))
        self.assertEqual((self.labels(s.players[1].hand), self.labels(s.players[1].discard)),
                         (['Abuelita - Loving Grandmother'], ['Abigail Callaghan - Seasoned Test Pilot']))
        s = self.settle(self.play(self.scenario(hands=[[self.c('Sudden Chill')], []], ink=(2, 0)), 'Sudden Chill'))
        self.assertEqual(s.players[1].discard, [])

    def test_sudden_scare_puts_chosen_opposing_character_and_their_top_card_into_their_inkwell(self):
        """Opposing only, Ward excluded (8.15.1); 7.5.2 cards enter the inkwell ready; 'That player' is the chosen character's player."""
        s = self.scenario(hands=[[self.c('Sudden Scare')], []], boards=[[self.geese], [self.abuelita, self.prince_ali]],
                          decks=[[self.geese] * 3, [self.tink, self.callaghan]], ink=(4, 2))
        s = self.play(s, 'Sudden Scare')
        self.assertEqual(self.target_labels(s), ['Abuelita - Loving Grandmother'])
        s = self.settle(self.target(s, 1, 'Abuelita - Loving Grandmother'))
        p1 = s.players[1]
        self.assertEqual(self.on_board(s, 1), ['Aladdin - Prince Ali'])
        self.assertEqual((len(p1.inkwell), p1.ready_ink), (4, 4))
        self.assertEqual(self.labels(p1.deck), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual((len(s.players[0].inkwell), len(s.players[0].deck)), (4, 3), 'the caster gains nothing')

    def test_sudden_scare_without_a_legal_target_does_nothing(self):
        """1.7.7: no legal choice; the second sentence's 'That player' has no referent, so no card is inked."""
        s = self.scenario(hands=[[self.c('Sudden Scare')], []], boards=[[self.geese], [self.prince_ali]],
                          decks=[[self.geese] * 3, [self.tink, self.callaghan]], ink=(4, 2))
        s = self.play(s, 'Sudden Scare')
        self.assertEqual(self.actions(s), [{'kind': 'resolve_action', 'no_target': True}])
        s = self.settle(s)
        self.assertEqual((len(s.players[1].inkwell), len(s.players[1].deck)), (2, 2))

    def test_super_relocation_program_return_your_character_draw_2_if_it_was_a_hero(self):
        """'chosen character of yours' (own only); 'If you returned a Hero character this way' (6.2.4-style check on that card)."""
        program = self.c('Super Relocation Program')
        s = self.step(self.play(self.scenario(hands=[[program], []], boards=[[self.crime_fighter, self.geese], [self.abuelita]], ink=(4, 0)),
                                'Super Relocation Program'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(sorted(self.labels([self.e.find(s, a['target'])[1].card for a in self.kinds(s, 'vm_zone_permanent')])),
                         ['Abigail & Amelia - Gossiping Geese', 'Darkwing Duck - Crime Fighter'])
        hero = self.settle(self.take(s, kind='vm_zone_permanent', target=self.uid_of(s, 0, 'Darkwing Duck - Crime Fighter')))
        self.assertEqual(len(hero.players[0].hand), 3, 'the Hero plus 2 cards')
        plain = self.settle(self.take(s, kind='vm_zone_permanent', target=self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(self.labels(plain.players[0].hand), ['Abigail & Amelia - Gossiping Geese'])
        none = self.settle(self.play(self.scenario(hands=[[program], []], boards=[[], [self.abuelita]], ink=(4, 0)), 'Super Relocation Program'))
        self.assertEqual((none.players[0].hand, self.on_board(none, 1)), ([], ['Abuelita - Loving Grandmother']))

    def test_swooping_strike_each_opponent_chooses_and_exerts_one_of_their_ready_characters(self):
        """The opponent chooses among their ready characters (Ward doesn't stop their own choice, 8.15.1); none ready: nothing."""
        s = self.scenario(hands=[[self.c('Swooping Strike')], []], boards=[[self.geese], [self.abuelita, self.prince_ali, exerted(self.callaghan)]],
                          ink=(1, 0))
        s = self.step(self.play(s, 'Swooping Strike'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(acting_seat(s), 1)
        self.assertEqual(self.target_labels(s), ['Abuelita - Loving Grandmother', 'Aladdin - Prince Ali'])
        s = self.settle(self.target(s, 1, 'Aladdin - Prince Ali'))
        self.assertEqual([b.ready for b in s.players[1].board], [True, False, False])
        s = self.settle(self.play(self.scenario(hands=[[self.c('Swooping Strike')], []], boards=[[], [exerted(self.callaghan)]], ink=(1, 0)),
                                  'Swooping Strike'))
        self.assertEqual(s.players[1].board[0].ready, False)

    def test_swordplay_chosen_character_gains_challenger_3_this_turn(self):
        """8.5.1 Challenger +3 only while challenging; 8.15.1 Ward; 6.1.13.4 this turn."""
        s = self.scenario(hands=[[self.c('Swordplay')], []], boards=[[self.geese], [self.prince_ali, exerted(self.tink)]], ink=(1, 0))
        s = self.play(s, 'Swordplay')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Tinker Bell - Curious Fairy'])
        s = self.settle(self.target(s, 0, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual((self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.strength(s, 0, 'Abigail & Amelia - Gossiping Geese')),
                         ({'Challenger': 3}, 2))
        banished = self.settle(self.challenge(s, 'Abigail & Amelia - Gossiping Geese', 'Tinker Bell - Curious Fairy'))
        self.assertIn('Tinker Bell - Curious Fairy', self.labels(banished.players[1].discard), '5 damage to a 0/4')
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), {})

    def test_the_cold_never_bothered_me_look_4_take_a_location_rest_discarded_next_location_3_less(self):
        """6.1.14.1 reveal only from the 4 looked at; may; rest into discard; the discount applies to the next location only."""
        tundratown, agrabah = self.c('Zootopia - Tundratown'), self.c('Agrabah - Marketplace')
        deck = [self.geese, tundratown, self.abuelita, agrabah, self.callaghan, self.tink]
        s = self.scenario(hands=[[self.c('The Cold Never Bothered Me'), agrabah], []], decks=[deck, []], ink=(6, 0))
        s = self.step(self.play(s, 'The Cold Never Bothered Me'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'vm_reveal_take', 'index': 1}, {'kind': 'vm_reveal_take', 'index': 3},
                                           {'kind': 'vm_reveal_decline'}])
        s = self.settle(self.take(s, kind='vm_reveal_take', index=1))
        self.assertEqual(self.labels(s.players[0].hand), ['Agrabah - Marketplace', 'Zootopia - Tundratown'])
        self.assertEqual(self.labels(s.players[0].deck), ['Abigail Callaghan - Seasoned Test Pilot', 'Tinker Bell - Curious Fairy'])
        self.assertEqual(sorted(self.labels(s.players[0].discard)), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother',
                                                                     'Agrabah - Marketplace', 'The Cold Never Bothered Me'])
        self.assertEqual(s.players[0].ready_ink, 3)
        s = self.settle(self.play(s, 'Agrabah - Marketplace'))
        self.assertEqual(s.players[0].ready_ink, 3, 'cost 3 location for 0')
        s = self.settle(self.play(s, 'Zootopia - Tundratown'))
        self.assertEqual(s.players[0].ready_ink, 2, 'the next one pays full price')

    def test_the_family_scattered_opponent_chooses_3_and_sends_them_to_hand_bottom_and_top(self):
        """The chosen opponent chooses (their own Ward characters included, 8.15.1); destinations in the written order."""
        s = self.scenario(hands=[[self.c('The Family Scattered')], []], boards=[[self.geese], [self.geese, self.abuelita, self.callaghan, self.prince_ali]],
                          decks=[[self.geese] * 3, [self.tink] * 3], ink=(8, 0))
        s = self.step(self.play(s, 'The Family Scattered'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(acting_seat(s), 1)
        self.assertEqual(len(self.kinds(s, 'vm_linked_family')), 4, 'Ward does not stop their own choice')
        for label in ('Aladdin - Prince Ali', 'Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot'):
            uid = self.uid_of(s, 1, label)
            s = self.take(s, kind='vm_linked_family', target=uid)
        self.assertEqual(acting_seat(s), 1)
        for label in ('Abuelita - Loving Grandmother', 'Aladdin - Prince Ali', 'Abigail Callaghan - Seasoned Test Pilot'):
            uid = self.uid_of(s, 1, label)
            s = self.settle(self.take(s, kind='vm_linked_destination', target=uid)) if label.startswith('Abigail Callaghan') else \
                self.take(s, kind='vm_linked_destination', target=uid)
            while s.selection and self.kinds(s, 'vm_order'):
                s = self.take(s, kind='vm_order', index=0)
        p1 = s.players[1]
        self.assertEqual(self.labels(p1.hand), ['Abuelita - Loving Grandmother'])
        self.assertEqual(self.labels(p1.deck)[-1], 'Aladdin - Prince Ali')
        self.assertEqual(self.labels(p1.deck)[0], 'Abigail Callaghan - Seasoned Test Pilot')
        self.assertEqual(self.on_board(s, 1), ['Abigail & Amelia - Gossiping Geese'])


class SulleyAndSunYee(AuditBase):
    def test_sulley_and_boo_combo_shift_4_onto_sulley_boo_or_one_of_each(self):
        """8.10.8.4 Combo Shift: onto a Sulley, a Boo, or both; cost 4 instead of 6."""
        buddies, boo, sulley = self.c('Sulley & Boo - Scare Buddies'), self.c('Boo - Energetic Child'), self.c('Sulley - Strategic Scarer')
        s = self.scenario(hands=[[buddies], []], boards=[[sulley, boo, self.geese], []], ink=(4, 0))
        options = self.kinds(s, 'shift_variant')
        s_uid, b_uid = self.uid_of(s, 0, 'Sulley - Strategic Scarer'), self.uid_of(s, 0, 'Boo - Energetic Child')
        self.assertEqual(sorted((a['source'], tuple(a.get('sources', []))) for a in options),
                         sorted([(s_uid, ()), (b_uid, ()), (s_uid, (s_uid, b_uid)), (b_uid, (b_uid, s_uid))]))
        self.assertEqual(self.kinds(s, 'play'), [], 'cost 6 not affordable')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'shift_variant' and a.get('sources') == [s_uid, b_uid]))
        top = self.board(s, 0, 'Sulley & Boo - Scare Buddies')
        self.assertEqual((len(top.under), s.players[0].ready_ink), (2, 0))
        self.assertEqual(self.kinds(self.scenario(hands=[[buddies], []], boards=[[self.geese], []], ink=(6, 0)), 'shift_variant'), [])

    def test_sulley_and_boo_power_of_friendship_may_play_the_character_cards_that_were_under_for_free(self):
        """8.10.7 the stack goes to the discard; 6.1.4 may; 6.1.7 for free; only character cards that were under them."""
        buddies, boo, sulley = self.c('Sulley & Boo - Scare Buddies'), self.c('Boo - Energetic Child'), self.c('Sulley - Strategic Scarer')
        stack = {'card': buddies, 'ready': False, 'dry': True, 'damage': 4,
                 'under': [{'card': sulley}, {'card': boo}, {'card': self.c('Strange Things'), 'facedown': True}]}
        s = self.end_turn(self.scenario(boards=[[stack], [self.callaghan]]))
        s = self.challenge(s, 'Abigail Callaghan - Seasoned Test Pilot', 'Sulley & Boo - Scare Buddies')
        self.assertEqual(len(s.bag), 1)
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        declined = self.settle(s, self.skip)
        self.assertEqual(self.on_board(declined, 0), [])
        s = self.take(s, kind='resolve', index=0, target=None)
        played = self.labels([s.players[0].discard[a['index']] for a in self.kinds(s, 'vm_playrule')])
        self.assertEqual(sorted(played), ['Boo - Energetic Child', 'Sulley - Strategic Scarer'])
        self.assertTrue(all(a['method'] == 'free' for a in self.kinds(s, 'vm_playrule')))
        s = self.settle(s)
        self.assertEqual(self.on_board(s, 0), ['Boo - Energetic Child', 'Sulley - Strategic Scarer'])
        self.assertEqual(sorted(self.labels(s.players[0].discard)), ['Strange Things', 'Sulley & Boo - Scare Buddies'])
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_sulley_and_boo_power_of_friendship_with_nothing_under_does_nothing(self):
        """6.2.4: 'if any of the cards that were under them are character cards' is false for a hard-played Sulley & Boo."""
        s = self.end_turn(self.scenario(boards=[[exerted(self.c('Sulley & Boo - Scare Buddies'), damage=4)], [self.callaghan]],
                                        discards=[[self.abuelita], []]))
        s = self.settle(self.challenge(s, 'Abigail Callaghan - Seasoned Test Pilot', 'Sulley & Boo - Scare Buddies'))
        self.assertEqual(self.on_board(s, 0), [])
        self.assertIn('Abuelita - Loving Grandmother', self.labels(s.players[0].discard), 'other discard characters are not offered')

    def test_sulley_protective_monster_fearsome_glare_and_riled_up_rush_while_all_ink_exerted(self):
        """6.1.4 may exert all inkwell cards; 6.1.13.5 'while' + 8.9.1 Rush; 1.13.1.2 ink drops are not inkwell cards."""
        monster = self.c('Sulley - Protective Monster')
        s = self.play(self.scenario(hands=[[monster], []], boards=[[], [exerted(self.tink)]], ink=(5, 0)), 'Sulley - Protective Monster')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        glare = self.settle(s)
        self.assertEqual(glare.players[0].ready_ink, 0)
        self.assertEqual(self.kw(glare, 0, 'Sulley - Protective Monster'), {'Rush': 1})
        self.assertTrue(self.can_challenge(glare, 'Sulley - Protective Monster'))
        declined = self.settle(s, self.skip)
        self.assertEqual(declined.players[0].ready_ink, 2)
        self.assertFalse(self.can_challenge(declined, 'Sulley - Protective Monster'))
        paid_out = self.settle(self.play(self.scenario(hands=[[monster], []], boards=[[], [exerted(self.tink)]], ink=(3, 0)),
                                         'Sulley - Protective Monster'), self.skip)
        self.assertTrue(self.can_challenge(paid_out, 'Sulley - Protective Monster'), 'spending all ink also counts')
        with_drop = self.scenario(hands=[[monster], []], boards=[[], [exerted(self.tink)]], ink=(3, 0))
        with_drop.players[0].ink_drops = 1
        with_drop = self.settle(self.play(with_drop, 'Sulley - Protective Monster'), self.skip)
        self.assertEqual(with_drop.players[0].ink_drops, 1)
        self.assertTrue(self.can_challenge(with_drop, 'Sulley - Protective Monster'))

    def test_sulley_strategic_scarer_jump_scare_plus_2_with_5_or_more_inkwell_cards(self):
        """6.1.13.5 while: counts inkwell cards, ready or exerted."""
        scarer = self.c('Sulley - Strategic Scarer')
        for ink, ready, expected in ((4, 4, 4), (5, 5, 6), (5, 0, 6)):
            with self.subTest(ink=ink, ready=ready):
                s = self.scenario(boards=[[scarer], []], ink=(ink, 0))
                s.players[0].ready_ink = ready
                self.assertEqual(self.strength(s, 0, 'Sulley - Strategic Scarer'), expected)

    def test_sulley_the_new_boss_rehire_may_return_a_character_card_from_your_discard(self):
        """6.1.4 may; character cards only (not actions or items); Bodyguard lets him enter exerted (8.3.2)."""
        boss = self.c('Sulley - The New Boss')
        s = self.scenario(hands=[[boss], []], ink=(5, 0),
                          discards=[[self.abuelita, self.c('Strange Things'), self.c('Super Suit'), self.callaghan], []])
        self.assertEqual(sorted(a.get('exerted') for a in self.kinds(s, 'play')), [False, True])
        s = self.play(s, 'Sulley - The New Boss', exerted=False)
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.labels([s.players[0].discard[a['index']] for a in self.kinds(s, 'vm_recover')]),
                         ['Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot'])
        s = self.settle(self.take(s, kind='vm_recover', index=3))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot'])

    def test_sun_yee_temporary_red_panda_shift_2_returns_only_her_at_end_of_turn(self):
        """8.10.8.1 + 8.10.8.5 + 8.10.9: shift for 2 onto a Red Panda (not same name required, not other classifications);
        at the end of your turn remove all damage and return only Sun Yee to hand."""
        sun, lead = self.c('Sun Yee - Red Panda Spirit'), self.c('Meilin Lee - Lead Vocalist')
        s = self.scenario(hands=[[sun], []], boards=[[damaged(lead, 1), self.geese], []], ink=(2, 0))
        options = self.kinds(s, 'shift_variant')
        self.assertEqual([a['source'] for a in options], [self.uid_of(s, 0, 'Meilin Lee - Lead Vocalist')])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'shift_variant'))
        top = self.board(s, 0, 'Sun Yee - Red Panda Spirit')
        self.assertEqual((top.damage, len(top.under), s.players[0].ready_ink), (1, 1, 0))
        s = self.end_turn(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Sun Yee - Red Panda Spirit'])
        self.assertEqual(self.board(s, 0, 'Meilin Lee - Lead Vocalist').damage, 0)
        self.assertEqual(self.kinds(self.scenario(hands=[[sun], []], boards=[[self.geese], []], ink=(4, 0)), 'shift_variant'), [],
                         'no Red Panda in play')


class ItemsAndSyndrome(AuditBase):
    def test_super_suit_simple_elegant_gains_1_lore_if_you_have_a_hero_in_play(self):
        """6.2.4: the 'if' is checked on resolution."""
        for board, lore in (([self.crime_fighter], 1), ([self.geese], 0), ([], 0)):
            with self.subTest(board=board):
                s = self.settle(self.play(self.scenario(hands=[[self.c('Super Suit')], []], boards=[board, []], ink=(2, 0)), 'Super Suit'))
                self.assertEqual(s.players[0].lore, lore)

    def test_super_suit_suit_up_needs_exert_and_2_ink_and_draws_only_if_you_played_a_hero_this_turn(self):
        """1.5.3 / 4.4.3.4 cost in full (2 ink); 6.3.1.2 usable the turn played; the 'if' looks at heroes played this turn."""
        suit = self.c('Super Suit')
        s = self.settle(self.play(self.scenario(hands=[[self.crime_fighter], []], boards=[[suit], []], ink=(3, 0)), 'Darkwing Duck - Crime Fighter'))
        s = self.settle(self.activate(s, 'Super Suit', effect=1))
        self.assertEqual((len(s.players[0].hand), s.players[0].ready_ink), (1, 0))
        short = self.settle(self.play(self.scenario(hands=[[self.crime_fighter], []], boards=[[suit], []], ink=(2, 0)), 'Darkwing Duck - Crime Fighter'))
        self.assertEqual(self.activations(short, 'Super Suit'), [], 'only 1 ink left')
        non_hero = self.settle(self.play(self.scenario(hands=[[self.geese], []], boards=[[suit], []], ink=(4, 0)), 'Abigail & Amelia - Gossiping Geese'))
        non_hero = self.settle(self.activate(non_hero, 'Super Suit', effect=1))
        self.assertEqual(non_hero.players[0].hand, [])
        old_hero = self.settle(self.activate(self.scenario(boards=[[suit, self.crime_fighter], []], ink=(2, 0)), 'Super Suit', effect=1))
        self.assertEqual(old_hero.players[0].hand, [], 'a Hero already in play was not played this turn')
        fresh = self.settle(self.play(self.scenario(hands=[[suit, self.crime_fighter], []], ink=(5, 0)), 'Super Suit'))
        fresh = self.settle(self.play(fresh, 'Darkwing Duck - Crime Fighter'))
        self.assertEqual(len(self.activations(fresh, 'Super Suit')), 1, 'an item can use it the turn it is played')

    def test_syndrome_out_for_revenge_returns_a_robot_then_may_play_or_shift_a_robot_cost_8_or_less_for_free(self):
        """Mandatory return (7.1.4: the discard is public); 'Then, you may' (6.1.4); cost <= 8; 6.1.7 for free, shift allowed by the text."""
        syndrome, v8, v9, v10 = (self.c('Syndrome - Out for Revenge'), self.omnidroid, self.c('Omnidroid - V.9'), self.c('Omnidroid - V.10'))
        leviathan = self.c('The Leviathan - Guardian of Atlantis')
        s = self.scenario(hands=[[leviathan, v9], []], boards=[[syndrome, v8], []], discards=[[v10, self.abuelita, v8], []])
        s = self.take(self.take(s, kind='quest', source=self.uid_of(s, 0, 'Syndrome - Out for Revenge')), kind='resolve', index=0, target=None)
        self.assertEqual(self.kinds(s, 'vm_recover'), [{'kind': 'vm_recover', 'index': 0}, {'kind': 'vm_recover', 'index': 2}], 'Robots only, no skip')
        s = self.take(s, kind='vm_recover', index=0)
        self.assertEqual(self.kinds(s, 'vm_optional'), [{'kind': 'vm_optional', 'accept': False}, {'kind': 'vm_optional', 'accept': True}])
        s = self.take(s, kind='vm_optional', accept=True)
        offered = {(self.e.cards[s.players[0].hand[a['index']]]['label'], a['method']) for a in self.kinds(s, 'vm_playrule')}
        self.assertEqual(offered, {('Omnidroid - V.9', 'free'), ('Omnidroid - V.9', 'shift'), ('Omnidroid - V.10', 'free'), ('Omnidroid - V.10', 'shift')})
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_playrule' and a['method'] == 'shift'
                                  and self.e.cards[s.players[0].hand[a['index']]]['label'] == 'Omnidroid - V.9'),
                        lambda o: next((a for a in o if a.get('skip')), o[0]))
        self.assertEqual(len(self.board(s, 0, 'Omnidroid - V.9').under), 1)
        self.assertEqual(s.players[0].ready_ink, 0, 'for free')
        self.assertIn('Omnidroid - V.10', self.labels(s.players[0].hand))
        no_robot = self.scenario(hands=[[v9], []], boards=[[syndrome], []], discards=[[self.abuelita], []])
        no_robot = self.take(self.take(no_robot, kind='quest', source=self.uid_of(no_robot, 0, 'Syndrome - Out for Revenge')),
                             kind='resolve', index=0, target=None)
        self.assertEqual(len(self.kinds(no_robot, 'vm_optional')), 2, 'the second sentence still happens')

    def test_syndromes_remote_zero_point_energy_chosen_character_cant_challenge_during_their_next_turn(self):
        """Costs in full (exert + 2 ink); 8.15.1 Ward; 'during their next turn' (6.1.13.1) is that character's controller's next turn."""
        remote = self.c("Syndrome's Remote")
        self.assertEqual(self.activations(self.scenario(boards=[[remote], [self.geese]], ink=(1, 0)), "Syndrome's Remote"), [])
        s = self.scenario(boards=[[remote, self.abuelita, self.tink], [self.callaghan, self.prince_ali, self.geese]], ink=(2, 0))
        s = self.activate(s, "Syndrome's Remote")
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        self.assertIn('Abuelita - Loving Grandmother', self.target_labels(s))
        s = self.settle(self.target(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'))
        s = self.settle(self.take(s, kind='quest', source=self.uid_of(s, 0, 'Tinker Bell - Curious Fairy')))
        s = self.end_turn(s)
        self.assertFalse(self.can_challenge(s, 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertTrue(self.can_challenge(s, 'Abigail & Amelia - Gossiping Geese'))
        s = self.end_turn(s)
        s = self.settle(self.take(s, kind='quest', source=self.uid_of(s, 0, 'Tinker Bell - Curious Fairy')))
        s = self.end_turn(s)
        self.assertTrue(self.can_challenge(s, 'Abigail Callaghan - Seasoned Test Pilot'), 'only during that one turn')

    def test_syndromes_remote_on_your_own_character_applies_during_your_next_turn_not_this_one(self):
        remote = self.c("Syndrome's Remote")
        s = self.scenario(boards=[[remote, self.abuelita], [exerted(self.geese)]], ink=(2, 0))
        s = self.settle(self.target(self.activate(s, "Syndrome's Remote"), 0, 'Abuelita - Loving Grandmother'))
        self.assertTrue(self.can_challenge(s, 'Abuelita - Loving Grandmother'), 'not this turn')
        s = self.end_turn(s)
        s = self.end_turn(self.settle(self.take(s, kind='quest', source=self.uid_of(s, 1, 'Abigail & Amelia - Gossiping Geese'))))
        self.assertFalse(self.can_challenge(s, 'Abuelita - Loving Grandmother'))

    def test_syndromes_remote_learn_from_their_losses_banish_this_item_to_discard_hand_and_draw_2(self):
        """Any Robot (either side) banished; 6.1.4 may; 6.1.5.1 [A] banish this item to [B]: the second trigger can't banish
        the already-banished Remote (6.1.4.1), so it can only be declined and nothing more is discarded or drawn."""
        remote = self.c("Syndrome's Remote")
        s = self.scenario(hands=[[self.abuelita, self.callaghan], []], boards=[[remote, self.omnidroid], [exerted(self.omnidroid)]],
                          decks=[[self.tink] * 6, [self.geese] * 3])
        s = self.challenge(s, 'Omnidroid - V.8', 'Omnidroid - V.8')
        self.assertEqual(len(s.bag), 2, 'both Robots')
        s = self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip'))
        self.assertEqual(self.labels(s.players[0].hand), ['Tinker Bell - Curious Fairy'] * 2)
        self.assertIn("Syndrome's Remote", self.labels(s.players[0].discard))
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'skip': True}])
        s = self.settle(s)
        self.assertEqual((len(s.players[0].hand), len(s.players[0].deck)), (2, 4))
        kept = self.scenario(hands=[[self.abuelita], []], boards=[[remote, self.omnidroid], [exerted(self.omnidroid)]])
        kept = self.settle(self.challenge(kept, 'Omnidroid - V.8', 'Omnidroid - V.8'), self.skip)
        self.assertEqual((self.on_board(kept, 0), self.labels(kept.players[0].hand)), (["Syndrome's Remote"], ['Abuelita - Loving Grandmother']))
        plain = self.settle(self.challenge(self.scenario(boards=[[remote, self.abuelita], [exerted(self.geese)]]),
                                           'Abuelita - Loving Grandmother', 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(plain.bag, [], 'non-Robot banish: no trigger')

    def test_the_claw_costs_exert_2_ink_and_banishing_one_of_your_characters(self):
        """1.5.3 all costs in full; returns chosen opposing character (8.15.1 Ward) to its player's hand; 1.7.7 no target: no effect."""
        claw = self.c('The Claw')
        self.assertEqual(self.activations(self.scenario(boards=[[claw], [self.geese]], ink=(2, 0)), 'The Claw'), [], 'no character to banish')
        self.assertEqual(self.activations(self.scenario(boards=[[claw, self.geese], [self.geese]], ink=(1, 0)), 'The Claw'), [], '1 ink')
        s = self.scenario(boards=[[claw, self.geese, self.abuelita], [self.callaghan, self.prince_ali]], ink=(2, 0))
        self.assertEqual(sorted(a['extra_costs'][0]['values'][0] for a in self.activations(s, 'The Claw')),
                         sorted([self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.uid_of(s, 0, 'Abuelita - Loving Grandmother')]))
        geese_uid = self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese')
        s = self.step(s, lambda a: a['kind'] == 'activate' and a['extra_costs'][0]['values'] == [geese_uid])
        self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot'])
        s = self.settle(self.target(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertEqual(self.labels(s.players[1].hand), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual((self.labels(s.players[0].discard), s.players[0].ready_ink), (['Abigail & Amelia - Gossiping Geese'], 0))
        ward_only = self.scenario(boards=[[claw, self.geese], [self.prince_ali]], ink=(2, 0))
        ward_only = self.step(ward_only, lambda a: a['kind'] == 'activate')
        self.assertEqual(self.actions(ward_only), [{'kind': 'resolve_action', 'no_target': True}])

    def test_the_black_cauldron_calls_puts_a_character_card_under_it_faceup(self):
        """THE CAULDRON CALLS: exert + 1 ink; character cards only."""
        cauldron = self.c('The Black Cauldron')
        self.assertEqual(self.activations(self.scenario(boards=[[cauldron], []], discards=[[self.abuelita], []]), 'The Black Cauldron'), [], 'no ink')
        s = self.scenario(boards=[[cauldron], []], ink=(1, 0), discards=[[self.c('Strange Things'), self.abuelita, self.callaghan], []])
        s = self.step(self.activate(s, 'The Black Cauldron', effect=0), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'vm_zone_card', 'index': 1}, {'kind': 'vm_zone_card', 'index': 2}])
        s = self.settle(self.take(s, kind='vm_zone_card', index=2))
        cauldron_now = self.board(s, 0, 'The Black Cauldron')
        self.assertEqual([(self.e.cards[u['card']]['label'], u.get('faceup')) for u in cauldron_now.under],
                         [('Abigail Callaghan - Seasoned Test Pilot', True)])
        self.assertEqual((cauldron_now.ready, s.players[0].ready_ink), (False, 0))

    def test_the_black_cauldron_rise_and_join_me_lets_you_play_characters_from_under_it_this_turn_paying_their_cost(self):
        """RISE AND JOIN ME: a permission this turn only; the character's own cost is paid (not 'for free')."""
        cauldron = {'card': self.c('The Black Cauldron'), 'dry': True, 'under': [{'card': self.callaghan, 'faceup': True}]}
        s = self.scenario(boards=[[cauldron], []], ink=(6, 0))
        self.assertEqual(self.kinds(s, 'play_rule'), [])
        s = self.settle(self.activate(s, 'The Black Cauldron', effect=1))
        rule = self.kinds(s, 'play_rule')
        self.assertEqual([(a['zone'], a['method']) for a in rule], [('under', 'paid')])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'play_rule'))
        self.assertEqual((self.on_board(s, 0), s.players[0].ready_ink),
                         (['Abigail Callaghan - Seasoned Test Pilot', 'The Black Cauldron'], 0))
        poor = self.settle(self.activate(self.scenario(boards=[[cauldron], []], ink=(5, 0)), 'The Black Cauldron', effect=1))
        self.assertEqual(self.kinds(poor, 'play_rule'), [], '4 ink left for a cost-5 character')
        later = self.end_turn(self.end_turn(self.settle(self.activate(self.scenario(boards=[[cauldron], []], ink=(1, 0)), 'The Black Cauldron', effect=1))))
        later.players[0].ready_ink = 6
        self.assertEqual(self.kinds(later, 'play_rule'), [], 'the permission was for that turn only')


class CharactersAndLocations(AuditBase):
    def test_tadashi_hamada_urgent_delivery_gets_2_ink_drops_when_banished(self):
        """1.13.1.2: drops stay in the inkwell until removed to pay; banished on the opponent's turn still triggers."""
        s = self.end_turn(self.scenario(hands=[[self.abuelita], []], boards=[[exerted(self.c('Tadashi Hamada - Making Waves'))], [self.callaghan]],
                                        decks=[[self.geese] * 3, [self.geese] * 3]))
        s = self.challenge(s, 'Abigail Callaghan - Seasoned Test Pilot', 'Tadashi Hamada - Making Waves')
        self.assertEqual(len(s.bag), 1)
        self.assertFalse(any(a.get('skip') for a in self.actions(s)), 'mandatory')
        s = self.settle(s)
        self.assertEqual(s.players[0].ink_drops, 2)
        s = self.end_turn(s)
        plays = self.kinds(s, 'play')
        self.assertEqual([(self.e.cards[s.players[0].hand[a['index']]]['label'], a.get('drops')) for a in plays],
                         [('Abigail & Amelia - Gossiping Geese', 2)], 'the cost-2 card, paid with the 2 drops; Abuelita costs 3')

    def test_tamatoa_anything_that_glitters_plus_1_lore_this_turn_per_card_put_under_your_character_or_location(self):
        """Boost (8.4.1) on Tamatoa, another character or a location each trigger; +1 lore this turn (6.1.13.4);
        an opponent's Boost does not ('you put')."""
        tamatoa, hercules = self.c('Tamatoa - Seeker of Shine'), self.c('Hercules - Spectral Demigod')
        house = self.c("Scrooge's Counting House - Ebenezer's Office")
        for source in ('Tamatoa - Seeker of Shine', 'Hercules - Spectral Demigod', "Scrooge's Counting House - Ebenezer's Office"):
            with self.subTest(boost=source):
                s = self.scenario(boards=[[tamatoa, hercules, house], [hercules]], ink=(2, 2))
                s = self.take(s, kind='boost', source=self.uid_of(s, 0, source))
                self.assertEqual(len(s.bag), 1)
                s = self.settle(s)
                self.assertEqual(self.e.stat(self.board(s, 0, 'Tamatoa - Seeker of Shine'), 'lore', s), 2)
        s = self.scenario(boards=[[tamatoa, hercules], [hercules]], ink=(4, 2))
        s = self.settle(self.take(s, kind='boost', source=self.uid_of(s, 0, 'Tamatoa - Seeker of Shine')))
        s = self.settle(self.take(s, kind='boost', source=self.uid_of(s, 0, 'Hercules - Spectral Demigod')))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Tamatoa - Seeker of Shine'), 'lore', s), 3)
        s = self.end_turn(s)
        self.assertEqual(self.e.stat(self.board(s, 0, 'Tamatoa - Seeker of Shine'), 'lore', s), 1, 'this turn only')
        s = self.take(s, kind='boost', source=self.uid_of(s, 1, 'Hercules - Spectral Demigod'))
        self.assertEqual(s.bag, [], "the opponent's Boost doesn't trigger it")

    def test_tamatoa_ward_and_boost_2(self):
        """8.15.1 Ward: an opponent's chosen effect can't pick him; 8.4.1 Boost 2 costs 2 and is once per turn."""
        tamatoa = self.c('Tamatoa - Seeker of Shine')
        s = self.scenario(hands=[[], [self.c('Swordplay')]], boards=[[tamatoa], [self.geese]], ink=(1, 1))
        self.assertEqual(self.kinds(s, 'boost'), [], '1 ink')
        opp = self.play(self.end_turn(s), 'Swordplay')
        self.assertEqual(self.target_labels(opp), ['Abigail & Amelia - Gossiping Geese'])
        s = self.scenario(boards=[[tamatoa], []], ink=(4, 0))
        s = self.settle(self.take(s, kind='boost', source=self.uid_of(s, 0, 'Tamatoa - Seeker of Shine')))
        self.assertEqual((len(self.board(s, 0, 'Tamatoa - Seeker of Shine').under), s.players[0].ready_ink), (1, 2))
        self.assertEqual(self.kinds(s, 'boost'), [], 'once during your turn')

    def test_taran_magically_armed_weaken_the_cauldron_up_to_2_cards_from_one_chosen_players_discard_to_the_bottom(self):
        """'chosen player' (either player, 6.1.3), up to 2 (0 allowed), bottom of that player's deck; Rush keyword."""
        taran = self.c('Taran - Magically Armed')
        s = self.scenario(hands=[[taran], []], ink=(5, 0), decks=[[self.geese] * 3, [self.geese] * 3],
                          discards=[[self.abuelita], [self.tink, self.prince_ali, self.callaghan]])
        s = self.take(self.play(s, 'Taran - Magically Armed'), kind='resolve', index=0, target=None)
        self.assertEqual(self.actions(s), [{'kind': 'vm_zone_player', 'player': 0}, {'kind': 'vm_zone_player', 'player': 1}])
        picked = self.take(s, kind='vm_zone_player', player=1)
        self.assertEqual(self.actions(picked), [{'kind': 'vm_zone_pick', 'index': i} for i in range(3)] + [{'kind': 'vm_zone_finish'}])
        picked = self.take(self.take(picked, kind='vm_zone_pick', index=0), kind='vm_zone_pick', index=1)
        picked = self.settle(picked)
        self.assertEqual(self.labels(picked.players[1].deck)[-2:], ['Tinker Bell - Curious Fairy', 'Aladdin - Prince Ali'])
        self.assertEqual(self.labels(picked.players[1].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(picked.players[0].discard), ['Abuelita - Loving Grandmother'], 'only the chosen player')
        none = self.settle(self.take(self.take(s, kind='vm_zone_player', player=1), kind='vm_zone_finish'))
        self.assertEqual(len(none.players[1].discard), 3)
        rush = self.play(self.scenario(hands=[[taran], []], boards=[[], [exerted(self.geese)]], ink=(5, 0)), 'Taran - Magically Armed')
        self.assertTrue(self.can_challenge(self.settle(rush), 'Taran - Magically Armed'))

    def test_taran_pig_keeper_follow_the_pig_may_return_a_character_card_named_hen_wen(self):
        """Name match (5.2): the character Hen Wen - Prophetic Pig, not the action Hen Wen's Visions; 6.1.4 may; Support is separate."""
        s = self.scenario(boards=[[self.c('Taran - Pig Keeper'), self.abuelita], []],
                          discards=[[self.c("Hen Wen's Visions"), self.abuelita, self.c('Hen Wen - Prophetic Pig')], []])
        s = self.take(s, kind='quest', source=self.uid_of(s, 0, 'Taran - Pig Keeper'))
        self.assertEqual(len(s.bag), 2, 'Support and FOLLOW THE PIG')
        follow = self.take(s, kind='resolve', index=1, target=None)
        self.assertEqual(self.kinds(follow, 'vm_recover'), [{'kind': 'vm_recover', 'index': 2}])
        follow = self.settle(self.take(follow, kind='vm_recover', index=2), self.skip)
        self.assertEqual(self.labels(follow.players[0].hand), ['Hen Wen - Prophetic Pig'])
        declined = self.settle(s, self.skip)
        self.assertEqual(declined.players[0].hand, [])

    def test_the_beanstalk_characters_here_get_plus_1_strength_and_evasive(self):
        """6.1.13.5 'while here'; 8.6.1 Evasive: only Evasive (or Alert, 8.2.1) challengers; move cost 1."""
        beanstalk, alert = self.c('The Beanstalk - Onward and Upward'), self.c('Syndrome - Evil Inventor')
        s = self.scenario(boards=[[beanstalk, self.geese, self.abuelita], [self.callaghan, alert]], ink=(1, 0))
        s = self.settle(self.take(s, kind='move', source=self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese'),
                                  target=self.uid_of(s, 0, 'The Beanstalk - Onward and Upward')))
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertEqual((self.strength(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese')),
                         (3, {'Evasive': 1}))
        self.assertEqual((self.strength(s, 0, 'Abuelita - Loving Grandmother'), self.kw(s, 0, 'Abuelita - Loving Grandmother')), (3, {}))
        s = self.settle(self.take(s, kind='quest', source=self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        s = self.settle(self.take(s, kind='quest', source=self.uid_of(s, 0, 'Abuelita - Loving Grandmother')))
        s = self.end_turn(s)
        geese_uid, abu_uid = self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.uid_of(s, 0, 'Abuelita - Loving Grandmother')
        targets = lambda attacker: sorted(a['target'] for a in self.kinds(s, 'challenge') if a['source'] == self.uid_of(s, 1, attacker))
        self.assertNotIn(geese_uid, targets('Abigail Callaghan - Seasoned Test Pilot'))
        self.assertIn(abu_uid, targets('Abigail Callaghan - Seasoned Test Pilot'))
        self.assertIn(geese_uid, targets('Syndrome - Evil Inventor'), 'Alert ignores Evasive')

    def test_the_bear_savage_fury_plus_3_strength_while_damaged(self):
        bear = self.c('The Bear - Territorial Animal')
        self.assertEqual(self.strength(self.scenario(boards=[[bear], []]), 0, 'The Bear - Territorial Animal'), 2)
        self.assertEqual(self.strength(self.scenario(boards=[[damaged(bear, 1)], []]), 0, 'The Bear - Territorial Animal'), 5)

    def test_the_bitterwood_once_during_your_turn_moving_a_5_strength_character_here_may_draw(self):
        """Trigger needs 5 or more strength; 6.1.4 may; 6.1.13.2 + 6.1.1 (fix B1): a declined draw doesn't use up the once."""
        bitterwood, taurus = self.c('The Bitterwood - Underground Forest'), self.c('Taurus Bulba - Steerminator')
        s = self.scenario(boards=[[bitterwood, self.callaghan, taurus, self.abuelita], []], ink=(6, 0), decks=[[self.tink] * 4, []])
        loc = self.uid_of(s, 0, 'The Bitterwood - Underground Forest')
        s = self.take(s, kind='move', source=self.uid_of(s, 0, 'Abuelita - Loving Grandmother'), target=loc)
        self.assertEqual(s.bag, [], '3 strength')
        s = self.take(s, kind='move', source=self.uid_of(s, 0, 'Abigail Callaghan - Seasoned Test Pilot'), target=loc)
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        declined = self.settle(s, self.skip)
        declined = self.take(declined, kind='move', source=self.uid_of(declined, 0, 'Taurus Bulba - Steerminator'), target=loc)
        self.assertEqual(len(self.settle(declined).players[0].hand), 1, 'still available after a declined draw')
        drew = self.settle(s)
        self.assertEqual(len(drew.players[0].hand), 1)
        drew = self.take(drew, kind='move', source=self.uid_of(drew, 0, 'Taurus Bulba - Steerminator'), target=loc)
        self.assertEqual(self.actions(drew), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        self.assertEqual(len(self.settle(drew).players[0].hand), 1, 'once per turn')
