"""Batch 29 card audit (Signed Contract .. Stitch - High Badness Level).

Each test names the Core card and the official rule it pins. Only behaviour that follows the printed
text and references/rules-2026-10.txt is pinned; nothing here pins a known engine error (see
data/audit-notes/29.json for the findings).

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_29

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import LAB
import engine as engine_module
from engine import Engine
from experiment_core import acting_seat
from rules_catalog import load_catalog

_ENGINE = None

BATCH = ['Signed Contract', 'Simba - King in the Making', 'Simba - Playful Pouncer', 'Simba - Scrappy Cub',
         'Sina - Vigilant Parent', 'Sir Ector - Blustery Knight', 'Sir Kay - Determined to Win',
         'Sir Pellinore - Tougher Than He Looks', 'Sisu - Daring Visitor', 'Sisu - Emboldened Warrior',
         'Sleepy - Deep Sleeper', 'Sleepy Hollow - The Bridge', 'Slushy - Glacial Guster', 'Smash',
         'Sneezy - Startlingly Loud', 'Snow Fort', 'Snow White - Merry as the Morning', 'Snowball Fight', 'So Be It!',
         'Someone Will Lose His Head', 'Source of the Vine', 'Space Cows - Unexpected Allies', 'Speaker Stack',
         'Splatter Phoenix - Rejected Artist', 'Splodyhead - Experiment 619', 'Spooky Sight',
         'Sprout - Experiment 509', 'Spyglass Hat', 'Squeaks - Cozy Caterpillar', 'Stacey - Powerline Superfan',
         'Stand Out', 'Startle', 'Stegmutt - Clumsy Dinosaur', 'Stitch - Alien Dancer',
         'Stitch - Carefree Snowboarder', 'Stitch - Carefree Surfer', 'Stitch - High Badness Level']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit29Base(unittest.TestCase):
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

    def matching(self, s, **want):
        return [a for a in self.legal(s) if all(k in a and a[k] == v for k, v in want.items())]

    def has(self, s, **want):
        return bool(self.matching(s, **want))

    def pick(self, s, **want):
        """Take the first legal action whose fields are present and equal to `want`."""
        matches = self.matching(s, **want)
        self.assertTrue(matches, f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def drain(self, s, decline=False):
        """Finish pending choices and the bag, taking the first option (or declining every 'may')."""
        for _ in range(60):
            options = self.legal(s)
            if not (s.selection or s.bag or s.pending or any(a['kind'] == 'resolve_action' for a in options)):
                return s
            choice = next((a for a in options if a.get('skip')), None) if decline else None
            s = self.e.step(s, choice or options[0])
        self.fail('drain did not settle')

    def scen(self, discards=None, **kw):
        kw.setdefault('decks', [[self.SMASH] * 6, [self.SMASH] * 6])
        s = self.e.scenario(**kw)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, c) for c in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def label_of(self, cid):
        return self.e.cards[self.e.canonical_card_id(cid)]['label']

    def labels(self, cards):
        return [self.label_of(c) for c in cards]

    def on_board(self, s, seat):
        return [self.label_of(b.card) for b in s.players[seat].board]

    def stat(self, s, uid, name):
        return self.e.stat(self.card(s, uid), name, s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def targets(self, s, kind):
        return sorted(a['target'] for a in self.legal(s) if a['kind'] == kind and a.get('target') is not None)

    def hand(self, s, seat=0):
        return self.labels(s.players[seat].hand)

    @staticmethod
    def exerted(card):
        return {'card': card, 'dry': True, 'ready': False}

    # fillers (vanilla unless noted)
    @property
    def SMASH(self):     # Smash: 3-cost action, deal 3 damage to chosen character (also a batch card)
        return self.C('Smash')

    @property
    def ALIEN(self):     # Stitch - Alien Dancer: Amber 2-cost 2/3/1 vanilla, Alien (batch card)
        return self.C('Stitch - Alien Dancer')

    @property
    def COWS(self):      # Space Cows - Unexpected Allies: 7-cost 6/8/3 vanilla (batch card)
        return self.C('Space Cows - Unexpected Allies')

    @property
    def SCRAPPY(self):   # Simba - Scrappy Cub: 2-cost 1/1/3 vanilla (batch card)
        return self.C('Simba - Scrappy Cub')

    @property
    def SQUEAKS(self):   # Squeaks - Cozy Caterpillar: 2-cost 0/4/1, Evasive (batch card)
        return self.C('Squeaks - Cozy Caterpillar')

    @property
    def WARD(self):      # Aladdin - Prince Ali: 2-cost 2-strength, Ward
        return self.C('Aladdin - Prince Ali')

    @property
    def CARDS(self):     # Card Soldiers - Full Deck: Ruby 5-cost 5/5/2 vanilla
        return self.C('Card Soldiers - Full Deck')

    @property
    def SNEEZY(self):
        return self.C('Sneezy - Startlingly Loud')

    @property
    def CONTRACT(self):
        return self.C('Signed Contract')

    @property
    def HOLLOW(self):    # Sleepy Hollow - The Bridge: 3-cost location, willpower 6, move cost 1
        return self.C('Sleepy Hollow - The Bridge')


class Audit29Data(Audit29Base):
    def test_printed_data_matches_engine_catalog_for_every_batch_card(self):
        """Card data (cost, inkable, type, ink, classifications, stats, move cost, keywords) against cards.json."""
        with open(LAB / 'engine-rs/data/cards.json') as f:
            printed = {c['full_name']: c for c in json.load(f)['cards']}
        for label in BATCH:
            with self.subTest(card=label):
                p, d = printed[label], self.e.cards[self.C(label)]
                self.assertEqual((d['cost'], d['inkable'], d['type'], d['colors']), (p['cost'], p['inkable'], p['type'], p['colors']))
                self.assertEqual(d['classifications'], p['subtypes'])
                self.assertEqual(d['song'], 'Song' in p['subtypes'])
                for name in ('strength', 'willpower', 'lore', 'move_cost'):
                    if p.get(name) is not None:
                        self.assertEqual(d.get(name), p[name], name)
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

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        expected = {'Simba - Scrappy Cub': {}, 'Space Cows - Unexpected Allies': {}, 'Splodyhead - Experiment 619': {},
                    'Stacey - Powerline Superfan': {}, 'Stitch - Alien Dancer': {}, 'Sina - Vigilant Parent': {'Alert': 1},
                    'Slushy - Glacial Guster': {'Evasive': 1}, 'Squeaks - Cozy Caterpillar': {'Evasive': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics'], d['keywords']), ([], [], keywords))


class SignedContractToSirPellinore(Audit29Base):
    def test_signed_contract_may_draw_whenever_an_opponent_plays_a_song(self):
        """6.2.1 "Whenever an opponent plays a song", 5.4.4.2 singing is playing the song, 6.1.4 "may": each copy
        triggers after the song resolves (6.7.4); a non-song action or your own song doesn't trigger it."""
        song, contract = self.C('Someone Will Lose His Head'), self.CONTRACT
        s = self.scen(hands=[[], [song]], boards=[[contract], []], ink=(0, 3))
        s = self.pick(self.pick(s, kind='end'), kind='play', index=0)
        s = self.pick(s, kind='resolve_action')
        self.assertTrue(self.has(s, kind='resolve', skip=True), 'may')
        hand = len(s.players[0].hand)
        s = self.drain(s)
        self.assertEqual(len(s.players[0].hand), hand + 1)
        s = self.scen(hands=[[], [song]], boards=[[contract], []], ink=(0, 3))
        s = self.drain(self.pick(self.pick(s, kind='end'), kind='play', index=0), decline=True)
        self.assertEqual(s.players[0].hand, [], 'declined')
        s = self.scen(hands=[[], [song]], boards=[[contract, contract], [self.C('Stitch - Carefree Snowboarder')]])
        s = self.drain(self.pick(self.pick(s, kind='end'), kind='sing', index=0))
        self.assertEqual(len(s.players[0].hand), 2, 'sung (5-cost singer), two copies -> two draws')
        s = self.scen(hands=[[], [self.SMASH]], boards=[[contract], [self.ALIEN]], ink=(0, 3))
        s = self.pick(self.pick(s, kind='end'), kind='play', index=0)
        s = self.drain(self.pick(s, kind='resolve_action', target=2))
        self.assertEqual(s.players[0].hand, [], 'Smash is not a song')
        s = self.drain(self.pick(self.scen(hands=[[song], []], boards=[[contract], []], ink=(3, 0)), kind='play', index=0))
        self.assertEqual((s.players[0].hand, s.bag), ([], []), 'your own song')

    def test_simba_king_in_the_making_boost_card_lets_you_reveal_and_play_a_character_free_and_exerted(self):
        """TIMELY ALLIANCE: 8.4 Boost puts a card under him -> "may reveal" (6.1.4); a character card "may" be played
        for free (6.1.7) and enters exerted; its own "when played" ability waits until his ability resolves."""
        simba, surfer, sina = self.C('Simba - King in the Making'), self.C('Stitch - Carefree Surfer'), self.C('Sina - Vigilant Parent')
        s = self.scen(boards=[[simba, self.ALIEN, self.ALIEN], []], decks=[[sina, surfer, self.SMASH, self.SMASH], []], ink=(3, 0))
        s = self.pick(s, kind='boost', source=1)
        self.assertEqual((len(self.card(s, 1).under), s.players[0].ready_ink), (1, 0))
        # "may reveal" is the first sentence's own "may", not the ability's (rules 6.1.4, 6.2.5; unit declined_reveal):
        # the ability resolves, then its player chooses whether to reveal.
        s = self.pick(s, kind='resolve', index=0)
        self.assertTrue(self.has(s, kind='vm_optional', accept=False), 'may reveal')
        s = self.pick(s, kind='vm_optional', accept=True)
        self.assertEqual(self.legal(s), [{'kind': 'vm_reveal_decline'}, {'kind': 'vm_reveal_play', 'exerted': True}])
        s = self.pick(s, kind='vm_reveal_play')
        played = s.players[0].board[-1]
        self.assertEqual((self.label_of(played.card), played.ready, s.players[0].ready_ink), ('Stitch - Carefree Surfer', False, 0))
        self.assertEqual(len(s.bag), 1, "Surfer's OHANA is waiting in the bag")
        s = self.drain(s)
        self.assertEqual(self.hand(s), ['Smash', 'Smash'], 'OHANA then resolves: 2 other characters -> draw 2')

    def test_simba_king_in_the_making_non_character_goes_to_the_bottom(self):
        """TIMELY ALLIANCE "Otherwise, put it on the bottom of your deck"; a declined reveal declines only that sentence
        (6.1.4, 6.2.5): the top card is still checked, may still be played, and otherwise goes to the bottom."""
        simba, sina, surfer = self.C('Simba - King in the Making'), self.C('Sina - Vigilant Parent'), self.C('Stitch - Carefree Surfer')
        s = self.scen(boards=[[simba], []], decks=[[sina, self.SMASH, surfer, sina], []], ink=(3, 0))
        s = self.pick(self.pick(s, kind='boost', source=1), kind='resolve', index=0)
        s = self.drain(self.pick(s, kind='vm_optional', accept=True))
        self.assertEqual(self.labels(s.players[0].deck), ['Stitch - Carefree Surfer', 'Sina - Vigilant Parent', 'Smash'])
        # Rules 6.1.4 ("the choice applies only to that specific effect; the others resolve as normal") and 6.2.5
        # (unit declined_reveal): the reveal declined, "If it's a character card, you may play that character for free
        # and they enter play exerted. Otherwise, put it on the bottom of your deck." still resolves on the unrevealed
        # top card (the declined reveal used to leave Stitch on top). Declining the play too takes "Otherwise"
        # (decision 6).
        s = self.scen(boards=[[simba], []], decks=[[sina, surfer, self.SMASH], []], ink=(3, 0))
        s = self.pick(self.pick(self.pick(s, kind='boost', source=1), kind='resolve', index=0), kind='vm_optional', accept=False)
        self.assertEqual(self.legal(s), [{'kind': 'vm_reveal_decline'}, {'kind': 'vm_reveal_play', 'exerted': True}])
        declined = self.drain(self.pick(s, kind='vm_reveal_decline'))
        self.assertEqual((self.labels(declined.players[0].deck), self.on_board(declined, 0)),
                         (['Smash', 'Stitch - Carefree Surfer'], ['Simba - King in the Making']))
        played = self.drain(self.pick(s, kind='vm_reveal_play'))
        self.assertEqual((self.labels(played.players[0].deck), sorted(self.on_board(played, 0)), played.players[0].ready_ink),
                         (['Smash'], ['Simba - King in the Making', 'Stitch - Carefree Surfer'], 0))
        self.assertFalse(self.card(played, played.players[0].board[-1].uid).ready, 'they enter play exerted')

    def test_simba_playful_pouncer_gives_chosen_opposing_character_minus_2_until_the_start_of_your_next_turn(self):
        """6.1.13.3 "until the start of your next turn", 8.15 Ward, mandatory (no "may")."""
        pouncer = self.C('Simba - Playful Pouncer')
        s = self.scen(hands=[[pouncer], []], boards=[[self.ALIEN], [self.ALIEN, self.WARD]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': 2}], 'opposing only, not Ward, no skip')
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.stat(s, 2, 'strength'), 0)
        s = self.pick(s, kind='end')
        self.assertEqual(self.stat(s, 2, 'strength'), 0, "still -2 during the opponent's turn")
        s = self.pick(s, kind='end')
        self.assertEqual(self.stat(s, 2, 'strength'), 2, 'gone at the start of your next turn')
        s = self.pick(self.scen(hands=[[pouncer], []], boards=[[self.ALIEN], [self.WARD]], ink=(2, 0)), kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}])

    def test_sir_ector_draws_when_he_banishes_another_character_in_a_challenge_during_your_turn(self):
        """WELL DESERVED: 6.1.13.1 "During your turn", 6.1.6 "another character" (a location doesn't count),
        1.8.1.4/7.4.3 (B17) it still triggers when he is banished in the same challenge; mandatory."""
        ector = self.C('Sir Ector - Blustery Knight')
        cases = [(self.ALIEN, 1, 'banishes'), (self.COWS, 0, 'does not banish'), (self.CARDS, 1, 'both banished')]
        for defender, draws, name in cases:
            with self.subTest(name):
                s = self.pick(self.scen(boards=[[ector], [self.exerted(defender)]]), kind='challenge', source=1, target=2)
                self.assertFalse(self.has(s, kind='resolve', skip=True), 'no "may"')
                self.assertEqual(len(self.drain(s).players[0].hand), draws)
        s = self.pick(self.scen(boards=[[ector], [self.HOLLOW]]), kind='challenge', source=1, target=2)
        s = self.drain(s)
        self.assertEqual((s.players[0].hand, self.labels(s.players[1].discard)), ([], ['Sleepy Hollow - The Bridge']))
        s = self.scen(boards=[[self.exerted(ector)], [self.ALIEN]])
        s = self.drain(self.pick(self.pick(s, kind='end'), kind='challenge', source=2, target=1))
        self.assertEqual((s.players[0].hand, self.labels(s.players[1].discard)), ([], ['Stitch - Alien Dancer']),
                         "defending on the opponent's turn")

    def test_sir_kay_gains_challenger_3_while_you_have_an_ink_drop(self):
        """COMPETITIVE EDGE: 6.1.13.5 "While you have an ink drop" (1.13.1.2), 8.5 Challenger +3 while challenging."""
        kay = self.C('Sir Kay - Determined to Win')
        for drops, keywords, damage in [(0, {}, 4), (1, {'Challenger': 3}, 7)]:
            with self.subTest(drops=drops):
                s = self.scen(boards=[[kay], [self.exerted(self.COWS)]])
                s.players[0].ink_drops = drops
                self.assertEqual(self.kw(s, 1), keywords)
                s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
                self.assertEqual(self.card(s, 2).damage, damage)
        s = self.scen(boards=[[kay], []])
        s.players[1].ink_drops = 1
        self.assertEqual(self.kw(s, 1), {}, "an opponent's drop doesn't count")

    def test_sir_pellinore_gets_an_ink_drop_when_he_banishes_another_character_in_a_challenge_during_your_turn(self):
        """SPOILS OF VICTORY (6.1.13.1, 6.1.6, 1.13.1.2) with Challenger +2 (8.5.1: only while challenging, 8.5.2)."""
        pell = self.C('Sir Pellinore - Tougher Than He Looks')
        s = self.scen(boards=[[pell], [self.exerted(self.ALIEN)]])
        self.assertEqual((self.kw(s, 1), self.stat(s, 1, 'strength')), ({'Challenger': 2}, 1))
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual((s.players[0].ink_drops, self.labels(s.players[1].discard)), (1, ['Stitch - Alien Dancer']))
        s = self.scen(boards=[[pell], [self.exerted(self.C('Taurus Bulba - Steerminator'))]])
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual((s.players[0].ink_drops, self.labels(s.players[0].discard)), (1, ['Sir Pellinore - Tougher Than He Looks']),
                         'banished in the same challenge (5 damage): still gets the drop (1.8.1.4, 7.4.3; B17)')
        s = self.scen(boards=[[pell, pell], [self.HOLLOW]])
        for uid in (1, 2):
            s = self.drain(self.pick(s, kind='challenge', source=uid, target=3))
        self.assertEqual((s.players[0].ink_drops, self.labels(s.players[1].discard)), (0, ['Sleepy Hollow - The Bridge']),
                         'a location is not "another character"')
        s = self.scen(boards=[[self.exerted(pell)], [self.C('Sisu - Daring Visitor')]])
        s = self.drain(self.pick(self.pick(s, kind='end'), kind='challenge', source=2, target=1))
        self.assertEqual((s.players[0].ink_drops, self.card(s, 1).damage, self.labels(s.players[1].discard)),
                         (0, 1, ['Sisu - Daring Visitor']), "defending: no Challenger bonus needed, no drop on the opponent's turn")


class SisuToSnowball(Audit29Base):
    def test_sisu_daring_visitor_banishes_chosen_opposing_character_with_1_strength_or_less(self):
        """BRING ON THE HEAT!: limiter "with 1 ¤ or less" (6.1.3.1) on current strength, opposing, not Ward."""
        sisu, pouncer = self.C('Sisu - Daring Visitor'), self.C('Simba - Playful Pouncer')
        s = self.scen(hands=[[sisu], []], boards=[[self.SQUEAKS], [self.SQUEAKS, sisu, pouncer, self.WARD]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [2, 3], '0 and 1 strength; not 2, not Ward, not your own')
        self.assertFalse(self.has(s, kind='resolve', skip=True))
        s = self.drain(self.pick(s, kind='resolve', target=3))
        self.assertEqual(self.labels(s.players[1].discard), ['Sisu - Daring Visitor'])
        self.assertEqual(self.kw(s, 6), {'Evasive': 1})
        s = self.scen(hands=[[self.C('Startle'), sisu], []], boards=[[], [self.ALIEN, self.CARDS]], ink=(4, 0))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [1], 'Stitch at 2 - 3 (counts as 0) qualifies; Card Soldiers (5) does not')
        s = self.pick(self.scen(hands=[[sisu], []], boards=[[], [self.ALIEN]], ink=(3, 0)), kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}])

    def test_sisu_emboldened_warrior_gets_plus_1_strength_for_each_card_in_opponents_hands(self):
        """SURGE OF POWER: 6.1.8 a static "for each" is counted continuously."""
        warrior, fight = self.C('Sisu - Emboldened Warrior'), self.C('Snowball Fight')
        for cards in (0, 1, 4):
            with self.subTest(opponent_hand=cards):
                s = self.scen(hands=[[self.SMASH] * 3, [self.SMASH] * cards], boards=[[warrior], []])
                self.assertEqual(self.stat(s, 1, 'strength'), 1 + cards)
        s = self.scen(hands=[[fight], [self.SMASH, self.SMASH]], boards=[[warrior], []], ink=(2, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.stat(s, 1, 'strength'), 2, 'after the opponent discards one')

    def test_sleepy_deep_sleeper_may_draw_when_banished_if_you_have_a_seven_dwarfs_or_princess_character(self):
        """PLEASANT DREAMS: 6.2.4 the "if" is checked on resolution (Sleepy himself has left play); "you have" means
        your own characters; "may"."""
        sleepy, snow = self.C('Sleepy - Deep Sleeper'), self.C('Snow White - Merry as the Morning')
        cases = [([sleepy, self.SNEEZY], [], True), ([sleepy, snow], [], True), ([sleepy, self.ALIEN], [], False),
                 ([sleepy], [self.SNEEZY], False)]
        for mine, theirs, draws in cases:
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                s = self.scen(hands=[[self.SMASH], []], boards=[mine, theirs], ink=(3, 0))
                s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1)
                if draws:
                    self.assertTrue(self.has(s, kind='resolve', skip=True))
                    self.assertEqual(len(self.drain(s).players[0].hand), 1)
                else:
                    self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.scen(hands=[[self.C('Raging Storm')], []], boards=[[sleepy, self.SNEEZY], []], ink=(8, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action')
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}],
                         'Sneezy was banished with him, so at resolution no Seven Dwarfs is in play')

    def test_sleepy_hollow_may_banish_itself_to_gain_2_lore_and_give_the_quester_evasive(self):
        """HEAD FOR THE BRIDGE!: "while here" (6.1.13.5), "you may [A] to [B]" (6.1.5.1), Evasive until the start of
        your next turn (6.1.13.3); a character not at the location doesn't trigger it."""
        def start():
            return self.scen(boards=[[self.HOLLOW, {'card': self.ALIEN, 'dry': True, 'location': 1}, self.ALIEN], [self.ALIEN]])
        s = self.pick(start(), kind='quest', source=2)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': 1}, {'kind': 'resolve', 'index': 0, 'skip': True}])
        s = self.drain(self.pick(s, kind='resolve', target=1))
        self.assertEqual((s.players[0].lore, self.labels(s.players[0].discard), self.kw(s, 2), self.kw(s, 3)),
                         (3, ['Sleepy Hollow - The Bridge'], {'Evasive': 1}, {}))
        s = self.pick(s, kind='end')
        self.assertEqual(self.kw(s, 2), {'Evasive': 1})
        self.assertEqual(self.kw(self.pick(s, kind='end'), 2), {}, 'until the start of your next turn')
        s = self.drain(self.pick(self.pick(start(), kind='quest', source=2), kind='resolve', skip=True))
        self.assertEqual((s.players[0].lore, self.on_board(s, 0)[0], self.kw(s, 2)), (1, 'Sleepy Hollow - The Bridge', {}))
        s = self.pick(start(), kind='quest', source=3)
        self.assertEqual(s.bag, [], 'quest away from the location')

    def test_smash_deals_3_damage_to_chosen_character(self):
        """6.7.2.2 damage to a chosen character; any character but an opposing Ward one (8.15); Resist reduces (8.8)."""
        sprout = self.C('Sprout - Experiment 509')
        s = self.scen(hands=[[self.SMASH], []], boards=[[self.ALIEN], [self.COWS, self.WARD, sprout]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2, 4])
        s = self.drain(self.pick(s, kind='resolve_action', target=4))
        self.assertEqual(self.card(s, 4).damage, 2, 'Resist +1')
        s = self.drain(self.pick(self.pick(self.scen(hands=[[self.SMASH], []], boards=[[], [self.COWS]], ink=(3, 0)),
                                           kind='play', index=0), kind='resolve_action', target=1))
        self.assertEqual(self.card(s, 1).damage, 3)

    def test_sneezy_gives_chosen_character_plus_1_lore_this_turn(self):
        """GESUNDHEIT: "chosen character" includes Sneezy himself (6.1.6) and opposing non-Ward ones; 6.1.13.4."""
        s = self.scen(hands=[[self.SNEEZY], []], boards=[[self.ALIEN], [self.ALIEN, self.WARD]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 4])
        self.assertFalse(self.has(s, kind='resolve', skip=True))
        s = self.pick(self.pick(s, kind='resolve', target=1), kind='quest', source=1)
        self.assertEqual(s.players[0].lore, 2)
        self.assertEqual(self.stat(self.pick(s, kind='end'), 1, 'lore'), 1, 'this turn only')
        s = self.pick(self.scen(hands=[[self.SNEEZY], []], ink=(3, 0)), kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [1], 'alone, he chooses himself')

    def test_snow_fort_gives_your_characters_plus_1_strength(self):
        """THE HIGH GROUND: 6.4.2.3 continuous static from a card in play; also a character played later."""
        s = self.scen(hands=[[self.ALIEN], []], boards=[[self.C('Snow Fort'), self.ALIEN, self.HOLLOW], [self.ALIEN]], ink=(2, 0))
        self.assertEqual((self.stat(s, 2, 'strength'), self.stat(s, 4, 'strength')), (3, 2))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.stat(s, 5, 'strength'), 3)

    def test_snow_fort_gives_your_characters_resist_1_only_during_opponents_turns(self):
        """BARRICADE: 6.1.13.1 "During opponents' turns", 8.8.1 Resist +1; your characters, not your locations."""
        fort = self.C('Snow Fort')
        s = self.scen(hands=[[self.SMASH], []], boards=[[fort, self.COWS, self.HOLLOW], []], ink=(3, 0))
        self.assertEqual(self.kw(s, 2), {})
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2))
        self.assertEqual(self.card(s, 2).damage, 3, 'your own turn: no Resist')
        s = self.pick(self.scen(hands=[[], [self.SMASH]], boards=[[fort, self.COWS, self.HOLLOW], []], ink=(0, 3)), kind='end')
        self.assertEqual((self.kw(s, 2), self.kw(s, 3)), ({'Resist': 1}, {}))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2))
        self.assertEqual(self.card(s, 2).damage, 2)

    def test_snow_white_clarion_call_may_return_chosen_seven_dwarfs_of_yours_to_draw(self):
        """CLARION CALL: "you may [A] to [B]" (6.1.5.1): only your Seven Dwarfs characters; decline -> nothing."""
        snow, sleepy = self.C('Snow White - Merry as the Morning'), self.C('Sleepy - Deep Sleeper')
        s = self.pick(self.scen(boards=[[snow, self.SNEEZY, sleepy, self.ALIEN], [self.SNEEZY]]), kind='quest', source=1)
        self.assertEqual(self.targets(s, 'resolve'), [2, 3])
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual((self.hand(s), self.on_board(s, 0)),
                         (['Sneezy - Startlingly Loud', 'Smash'], ['Snow White - Merry as the Morning', 'Sleepy - Deep Sleeper', 'Stitch - Alien Dancer']))
        s = self.drain(self.pick(self.scen(boards=[[snow, self.SNEEZY], []]), kind='quest', source=1), decline=True)
        self.assertEqual((s.players[0].hand, len(s.players[0].board)), ([], 2))

    def test_snow_white_never_forgotten_returns_her_to_hand_when_banished_in_a_challenge_on_an_opponents_turn(self):
        """NEVER FORGOTTEN: 6.1.13.1 "During an opponent's turn" + "banished in a challenge"; mandatory."""
        snow = self.C('Snow White - Merry as the Morning')
        s = self.pick(self.pick(self.scen(boards=[[self.exerted(snow)], [self.COWS]]), kind='end'), kind='challenge', source=2, target=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': None}], 'no "may"')
        s = self.drain(s)
        self.assertEqual((self.hand(s), s.players[0].discard), (['Snow White - Merry as the Morning'], []))
        s = self.drain(self.pick(self.scen(boards=[[snow], [self.exerted(self.COWS)]]), kind='challenge', source=1, target=2))
        self.assertEqual(self.labels(s.players[0].discard), ['Snow White - Merry as the Morning'], 'banished on your own turn')
        s = self.scen(hands=[[], [self.SMASH]], boards=[[snow], []], ink=(0, 3))
        s = self.drain(self.pick(self.pick(self.pick(s, kind='end'), kind='play', index=0), kind='resolve_action', target=1))
        self.assertEqual(self.labels(s.players[0].discard), ['Snow White - Merry as the Morning'], 'banished by an action')

    def test_snowball_fight_each_opponent_chooses_and_discards_and_evasive_gives_1_lore(self):
        """7.3.4 the opponent chooses the card; 6.1.16.2 "If you have a character with Evasive in play" (a gained
        Evasive counts; an opposing one doesn't); the lore doesn't depend on the discard."""
        fight = self.C('Snowball Fight')
        s = self.scen(hands=[[fight], [self.SMASH, self.ALIEN]], boards=[[self.SQUEAKS], []], ink=(2, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action')
        self.assertEqual((acting_seat(s), self.legal(s)), (1, [{'kind': 'discard_choice', 'indices': [0]}, {'kind': 'discard_choice', 'indices': [1]}]))
        s = self.drain(self.pick(s, kind='discard_choice', indices=[1]))
        self.assertEqual((self.hand(s, 1), self.labels(s.players[1].discard), s.players[0].lore), (['Smash'], ['Stitch - Alien Dancer'], 1))
        s = self.drain(self.pick(self.scen(hands=[[fight], [self.SMASH]], boards=[[self.ALIEN], [self.SQUEAKS]], ink=(2, 0)), kind='play', index=0))
        self.assertEqual((s.players[0].lore, s.players[1].hand), (0, []))
        s = self.drain(self.pick(self.scen(hands=[[fight], []], boards=[[self.SQUEAKS], []], ink=(2, 0)), kind='play', index=0))
        self.assertEqual(s.players[0].lore, 1, 'empty opposing hand')
        s = self.scen(hands=[[self.C('Stand Out'), fight], [self.SMASH]], boards=[[self.ALIEN], []], ink=(5, 0))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(s.players[0].lore, 1, 'Evasive gained from Stand Out')


class SoBeItToStitch(Audit29Base):
    def test_so_be_it_gives_your_characters_plus_1_this_turn_and_may_banish_chosen_item(self):
        """6.4.2.2 applied to your characters in play at resolution, 6.1.13.4; "You may banish chosen item" (any
        player's item, 6.1.4)."""
        sbi, fort = self.C('So Be It!'), self.C('Snow Fort')
        s = self.scen(hands=[[sbi, self.ALIEN], []], boards=[[self.ALIEN, self.CONTRACT], [self.ALIEN, fort]], ink=(4, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action')
        self.assertEqual(self.legal(s), [{'kind': 'vm_optional', 'accept': False}, {'kind': 'vm_optional', 'accept': True}])
        s = self.pick(s, kind='vm_optional', accept=True)
        self.assertEqual(self.targets(s, 'vm_target'), [2, 4])
        s = self.drain(self.pick(s, kind='vm_target', target=4))
        self.assertEqual((self.labels(s.players[1].discard), self.stat(s, 1, 'strength'), self.stat(s, 3, 'strength')),
                         (['Snow Fort'], 3, 2))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.stat(s, 5, 'strength'), 2, 'played after it resolved')
        self.assertEqual(self.stat(self.pick(s, kind='end'), 1, 'strength'), 2, 'this turn only')
        s = self.scen(hands=[[sbi], []], boards=[[self.ALIEN, self.CONTRACT], []], ink=(2, 0))
        s = self.drain(self.pick(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action'), kind='vm_optional', accept=False))
        self.assertEqual(self.on_board(s, 0), ['Stitch - Alien Dancer', 'Signed Contract'])

    def test_someone_will_lose_his_head_gives_each_opposing_character_minus_2_this_turn(self):
        """6.4.2.2/6.1.13.4 each opposing character -2 this turn; 5.4.4.2 sung by a cost-3+ character."""
        song, kay = self.C('Someone Will Lose His Head'), self.C('Sir Kay - Determined to Win')
        s = self.scen(hands=[[song], []], boards=[[kay, self.ALIEN], [self.ALIEN, self.COWS]])
        self.assertEqual([a for a in self.legal(s) if a['kind'] in ('sing', 'play')], [{'kind': 'sing', 'index': 0, 'source': 1}])
        s = self.drain(self.pick(s, kind='sing', index=0, source=1))
        self.assertEqual([self.stat(s, uid, 'strength') for uid in (1, 2, 3, 4)], [4, 2, 0, 4])
        s = self.pick(s, kind='end')
        self.assertEqual([self.stat(s, uid, 'strength') for uid in (3, 4)], [2, 6])

    def test_source_of_the_vine_siphon_gains_1_lore_unless_the_questing_player_pays_1_ink(self):
        """SIPHON: 6.1.16.1 "unless": the questing character's player chooses to pay 1 (1.5.3 in full, 1.13.1.2 an
        ink drop can pay); unable to pay -> you gain 1 lore. Your own quests don't trigger it."""
        vine = self.C('Source of the Vine')
        def opp_quests(ink, drops=0):
            s = self.pick(self.scen(boards=[[vine], [self.ALIEN]], ink=(0, ink)), kind='end')
            s.players[1].ink_drops = drops
            s = self.pick(self.pick(s, kind='quest', source=2), kind='resolve', index=0)
            self.assertEqual(acting_seat(s), 1, "the questing character's player decides")
            return s
        s = opp_quests(1)
        self.assertEqual(self.legal(s), [{'kind': 'vm_choice_pay', 'pay': False}, {'kind': 'vm_choice_pay', 'pay': True}])
        paid = self.drain(self.pick(s, kind='vm_choice_pay', pay=True))
        refused = self.drain(self.pick(s, kind='vm_choice_pay', pay=False))
        self.assertEqual((paid.players[0].lore, paid.players[1].ready_ink), (0, 0))
        self.assertEqual((refused.players[0].lore, refused.players[1].ready_ink), (1, 1))
        s = opp_quests(0)
        self.assertEqual(self.legal(s), [{'kind': 'vm_choice_pay', 'pay': False}], 'no ink: cannot pay')
        self.assertEqual(self.drain(s).players[0].lore, 1)
        s = opp_quests(0, drops=1)
        self.assertTrue(self.has(s, kind='vm_choice_pay', pay=True, drops=1))
        s = self.pick(self.scen(boards=[[vine, self.ALIEN], []], ink=(1, 0)), kind='quest', source=2)
        self.assertEqual(s.bag, [])

    def test_source_of_the_vine_radiant_bloom_exert_and_2_ink_gain_1_lore(self):
        """RADIANT BLOOM: [Cost] — [Effect] (4.4); an item's ability works the turn it is played (5.5.4, 6.3.1.2);
        2 ink paid in full (1.5.3), ink drops count (4.4.3.4); exerted -> unusable (5.1.1.2)."""
        vine = self.C('Source of the Vine')
        s = self.pick(self.scen(hands=[[vine], []], ink=(6, 0)), kind='play', index=0)
        s = self.drain(self.pick(s, kind='activate', source=1, effect=1))
        self.assertEqual((s.players[0].lore, s.players[0].ready_ink, self.card(s, 1).ready), (1, 0, False))
        self.assertFalse(self.has(s, kind='activate'))
        self.assertFalse(self.has(self.scen(boards=[[vine], []], ink=(1, 0)), kind='activate'))
        s = self.scen(boards=[[vine], []], ink=(1, 0))
        s.players[0].ink_drops = 1
        s = self.drain(self.pick(s, kind='activate', source=1, drops=1))
        self.assertEqual((s.players[0].lore, s.players[0].ink_drops), (1, 0))

    def test_speaker_stack_gives_your_characters_with_singer_plus_1_strength_and_willpower(self):
        """PUMP IT UP: 6.4.2.3 your characters with Singer, printed or gained (Mickey Mouse - Amber Champion's
        FRIENDLY CHORUS); not a character without Singer, not an opposing Singer."""
        stack, hector = self.C('Speaker Stack'), self.C('Héctor Rivera - Street Musician')
        mickey = self.C('Mickey Mouse - Amber Champion')
        s = self.scen(boards=[[stack, hector, self.ALIEN], [hector]])
        self.assertEqual([(self.stat(s, u, 'strength'), self.stat(s, u, 'willpower')) for u in (2, 3, 4)], [(3, 2), (2, 3), (2, 1)])
        s = self.scen(boards=[[stack, mickey, self.ALIEN, self.ALIEN], []])
        self.assertEqual((self.kw(s, 2), self.stat(s, 2, 'strength'), self.stat(s, 2, 'willpower')), ({'Singer': 8}, 3, 6))

    def test_splatter_phoenix_underdog_costs_1_less_on_the_second_players_first_turn(self):
        """UNDERDOG: "If this is your first turn and you're not the first player" (4.3.2.3 payment modifier); Ward."""
        phoenix = self.C('Splatter Phoenix - Rejected Artist')
        s = self.scen(hands=[[phoenix], [phoenix]], ink=(1, 1))
        self.assertFalse(self.has(s, kind='play'), "the first player's first turn: full cost 2")
        s = self.pick(s, kind='end')
        self.assertEqual((s.turn, s.active), (2, 1))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual((self.on_board(s, 1), s.players[1].ready_ink, self.kw(s, 1)), (['Splatter Phoenix - Rejected Artist'], 0, {'Ward': 1}))
        s = self.scen(hands=[[], [phoenix, phoenix]], ink=(0, 1))
        s = self.pick(self.pick(self.pick(s, kind='end'), kind='end'), kind='end')
        self.assertEqual((s.turn, s.active, s.players[1].ready_ink), (4, 1, 1))
        self.assertFalse(self.has(s, kind='play'), "the second player's second turn: full cost")

    def test_spooky_sight_puts_all_characters_with_cost_3_or_less_into_their_players_inkwells_exerted(self):
        """6.1.3.1 limiter "cost 3 or less", both players' characters, Ward included (no choice, 8.15.2); 7.5.6
        facedown, exerted; 5.1.1.7 a stack goes with its top card; items and locations stay."""
        spooky = self.C('Spooky Sight')
        sisu, kay, stacey = self.C('Sisu - Daring Visitor'), self.C('Sir Kay - Determined to Win'), self.C('Stacey - Powerline Superfan')
        stacked = {'card': self.ALIEN, 'dry': True, 'under': [{'card': self.COWS, 'faceup': True}]}
        s = self.scen(hands=[[spooky], []], boards=[[self.ALIEN, self.COWS, self.HOLLOW, self.CONTRACT, stacey],
                                                    [sisu, self.WARD, kay, stacked]], ink=(6, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.on_board(s, 0), ['Space Cows - Unexpected Allies', 'Sleepy Hollow - The Bridge', 'Signed Contract'])
        self.assertEqual(self.on_board(s, 1), ['Sir Kay - Determined to Win'])
        self.assertEqual([(len(p.inkwell), p.ready_ink) for p in s.players], [(8, 0), (4, 0)])

    def test_sprout_may_discard_an_alien_character_or_location_card_to_deal_2_damage_to_chosen_character(self):
        """BOTANICAL EVIL: "you may [A]. If you do, [B]" (6.1.5.1); only Alien character cards or location cards;
        6.7.2.2 the damage target is chosen first; without such a card no damage is dealt."""
        sprout, spl = self.C('Sprout - Experiment 509'), self.C('Splodyhead - Experiment 619')
        sisu = self.C('Sisu - Daring Visitor')
        s = self.scen(hands=[[sprout, self.ALIEN, self.HOLLOW, sisu, self.SMASH, spl], []], boards=[[self.COWS], [self.COWS, self.WARD]], ink=(5, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 4])
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 1, 4], 'Stitch, Sleepy Hollow, Splodyhead')
        s = self.drain(self.pick(s, kind='vm_discard_payment', index=1))
        self.assertEqual((self.card(s, 2).damage, self.labels(s.players[0].discard)), (2, ['Sleepy Hollow - The Bridge']))
        s = self.scen(hands=[[sprout, sisu, self.SMASH], []], boards=[[], [self.COWS]], ink=(5, 0))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=1))
        self.assertEqual((self.card(s, 1).damage, len(s.players[0].hand)), (0, 2), 'nothing to discard: no damage')
        s = self.drain(self.pick(self.scen(hands=[[sprout, self.ALIEN], []], boards=[[], [self.COWS]], ink=(5, 0)), kind='play', index=0), decline=True)
        self.assertEqual((self.card(s, 1).damage, self.hand(s)), (0, ['Stitch - Alien Dancer']))

    def test_spyglass_hat_may_ink_a_card_when_you_play_an_item_with_a_new_name(self):
        """HAT COUTURE: "this or another item" you play; 6.2.4 "if the item you played has a different name than each
        other item you have in play" (checked on resolution); "may"; 7.5.6 facedown and exerted."""
        hat, stack = self.C('Spyglass Hat'), self.C('Speaker Stack')
        s = self.pick(self.scen(hands=[[hat, self.ALIEN], []], ink=(3, 0)), kind='play', index=0)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.drain(self.pick(s, kind='resolve', index=0))
        self.assertEqual((s.players[0].hand, len(s.players[0].inkwell), s.players[0].ready_ink), ([], 4, 0))
        s = self.pick(self.scen(hands=[[hat, self.ALIEN], []], boards=[[hat], []], ink=(3, 0)), kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True},
                                         {'kind': 'resolve', 'index': 1, 'condition_false': True}], 'a second Spyglass Hat')
        s = self.pick(self.scen(hands=[[self.CONTRACT, self.ALIEN], []], boards=[[hat, self.CONTRACT], []], ink=(2, 0)), kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.pick(self.scen(hands=[[self.CONTRACT, self.ALIEN], []], boards=[[hat], [self.CONTRACT]], ink=(2, 0)), kind='play', index=0)
        self.assertTrue(self.has(s, kind='resolve', skip=True), "an opponent's item with that name doesn't count")
        s = self.pick(self.scen(hands=[[stack, self.ALIEN, self.ALIEN], []], boards=[[hat, hat], []], ink=(2, 0)), kind='play', index=0)
        self.assertEqual(len(self.drain(s).players[0].inkwell), 4, 'two Hats: two triggers')
        s = self.pick(self.pick(self.scen(hands=[[], [self.CONTRACT]], boards=[[hat], []], ink=(0, 2)), kind='end'), kind='play', index=0)
        self.assertEqual(s.bag, [], "an opponent's item")

    def test_stand_out_gives_plus_3_strength_and_evasive_until_the_start_of_your_next_turn(self):
        """6.1.13.3; any chosen character (not an opposing Ward one); 5.4.4.2 sung by a cost-3+ character."""
        stand = self.C('Stand Out')
        s = self.pick(self.scen(hands=[[stand], []], boards=[[self.ALIEN], [self.ALIEN, self.WARD]], ink=(3, 0)), kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2])
        s = self.drain(self.pick(s, kind='resolve_action', target=1))
        self.assertEqual((self.stat(s, 1, 'strength'), self.kw(s, 1)), (5, {'Evasive': 1}))
        s = self.pick(s, kind='end')
        self.assertEqual((self.stat(s, 1, 'strength'), self.kw(s, 1)), (5, {'Evasive': 1}))
        s = self.pick(s, kind='end')
        self.assertEqual((self.stat(s, 1, 'strength'), self.kw(s, 1)), (2, {}))
        s = self.drain(self.pick(self.pick(self.scen(hands=[[stand], []], boards=[[self.COWS], [self.ALIEN]]), kind='sing', index=0, source=1),
                                 kind='resolve_action', target=2))
        self.assertEqual((self.stat(s, 2, 'strength'), self.kw(s, 2)), (5, {'Evasive': 1}))

    def test_startle_gives_chosen_character_minus_3_strength_this_turn(self):
        """6.1.13.4 this turn; 6.6.1.2 modifiers combine (2 - 3 + 3 = 2); 6.6.2 a negative strength counts as 0."""
        startle, stand = self.C('Startle'), self.C('Stand Out')
        s = self.pick(self.scen(hands=[[startle], []], boards=[[self.ALIEN], [self.COWS, self.WARD]], ink=(1, 0)), kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2])
        s = self.drain(self.pick(s, kind='resolve_action', target=2))
        self.assertEqual(self.stat(s, 2, 'strength'), 3)
        self.assertEqual(self.stat(self.pick(s, kind='end'), 2, 'strength'), 6)
        s = self.scen(hands=[[startle, stand], []], boards=[[self.ALIEN], []], ink=(4, 0))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1))
        self.assertEqual(self.stat(s, 1, 'strength'), 0)
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1))
        self.assertEqual(self.stat(s, 1, 'strength'), 2)

    def test_startle_cannot_reduce_strength_below_printed_value_with_elisa_maza_transformed_gargoyle(self):
        """6.6.4 (its example card): Elisa Maza - Transformed Gargoyle's FOREVER STRONG keeps her player's characters
        at their printed strength, so Startle leaves Fergus at 3 and Elisa at 4 (the corpus-1/c04237 and c08592
        positions, where Rust shows 0 and 1)."""
        startle, elisa, fergus = self.C('Startle'), self.C('Elisa Maza - Transformed Gargoyle'), self.C('Fergus - King of DunBroch')
        s = self.pick(self.scen(hands=[[], [startle, startle]], boards=[[elisa, fergus], []], ink=(0, 2)), kind='end')
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1))
        self.assertEqual((self.stat(s, 2, 'strength'), self.stat(s, 1, 'strength')), (3, 4))

    def test_stegmutt_costs_1_less_for_each_item_card_in_your_discard(self):
        """WAKE OF DESTRUCTION: 6.1.12 Example A / 4.3.6 self-referential payment modifier; never below 0;
        only your discard."""
        steg = self.C('Stegmutt - Clumsy Dinosaur')
        for items, cost in [(0, 8), (3, 5), (8, 0), (9, 0)]:
            with self.subTest(items=items):
                s = self.scen(hands=[[steg], []], discards=[[self.CONTRACT] * items + [self.SMASH], []])
                self.assertEqual(self.e.play_cost(s, self.e.cards[steg]), cost)
        s = self.scen(hands=[[steg], []], discards=[[], [self.CONTRACT] * 5])
        self.assertEqual(self.e.play_cost(s, self.e.cards[steg]), 8)
        s = self.scen(hands=[[steg], []], discards=[[self.CONTRACT] * 3, []], ink=(5, 0))
        self.assertEqual(self.on_board(self.drain(self.pick(s, kind='play', index=0), decline=True), 0), ['Stegmutt - Clumsy Dinosaur'])

    def test_stegmutt_may_put_3_item_cards_on_the_bottom_in_any_order_to_deal_3_damage(self):
        """COLLATERAL DAMAGE: "you may [A]. If you do, [B]" (6.1.5.1); the player orders the cards (7.2.3);
        with fewer than 3 item cards [A] can't be completely performed, so no damage."""
        steg, hat, stack, fort = self.C('Stegmutt - Clumsy Dinosaur'), self.C('Spyglass Hat'), self.C('Speaker Stack'), self.C('Snow Fort')
        s = self.scen(hands=[[steg], []], boards=[[], [self.COWS]], discards=[[self.CONTRACT, hat, stack, fort, self.SMASH], []], ink=(5, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve', index=0)
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 1, 2, 3], 'item cards only')
        for index in (3, 1, 0):
            s = self.pick(s, kind='vm_zone_pick', index=index)
        self.assertEqual(self.targets(s, 'vm_target'), [1, 2])
        s = self.drain(self.pick(s, kind='vm_target', target=1))
        self.assertEqual(self.card(s, 1).damage, 3)
        self.assertEqual(self.labels(s.players[0].deck)[-3:], ['Snow Fort', 'Spyglass Hat', 'Signed Contract'])
        self.assertEqual(self.labels(s.players[0].discard), ['Speaker Stack', 'Smash'])
        s = self.scen(hands=[[steg], []], boards=[[], [self.COWS]], discards=[[self.CONTRACT, hat, self.SMASH], []], ink=(6, 0))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve', index=0))
        self.assertEqual([b.damage for p in s.players for b in p.board], [0, 0], 'only 2 item cards: no damage')

    def test_stitch_carefree_snowboarder_may_draw_on_quest_with_2_or_more_other_characters(self):
        """BRING YOUR FRIENDS: 6.2.4 secondary "if" on resolution; "other characters" you have (not opposing,
        not locations or items); "may"."""
        board = self.C('Stitch - Carefree Snowboarder')
        cases = [([board, self.ALIEN, self.ALIEN], [], 1), ([board, self.ALIEN], [self.ALIEN, self.ALIEN], 0),
                 ([board, self.ALIEN, self.HOLLOW, self.CONTRACT], [], 0), ([board, board, board], [], 1)]
        for mine, theirs, draws in cases:
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                s = self.pick(self.scen(boards=[mine, theirs]), kind='quest', source=1)
                if draws:
                    self.assertTrue(self.has(s, kind='resolve', skip=True))
                else:
                    self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
                self.assertEqual(len(self.drain(s).players[0].hand), draws)

    def test_stitch_carefree_surfer_may_draw_2_when_played_with_2_or_more_other_characters(self):
        """OHANA (the 6.2.4 example card): checked on resolution; "may draw 2"; locations and items don't count."""
        surfer = self.C('Stitch - Carefree Surfer')
        for mine, draws in [([self.ALIEN, self.ALIEN], 2), ([self.ALIEN], 0), ([self.ALIEN, self.HOLLOW, self.CONTRACT], 0)]:
            with self.subTest(mine=self.labels(mine)):
                s = self.pick(self.scen(hands=[[surfer], []], boards=[mine, []], ink=(7, 0)), kind='play', index=0)
                self.assertEqual(len(self.drain(s).players[0].hand), draws)
        s = self.pick(self.scen(hands=[[surfer], []], boards=[[self.ALIEN, self.ALIEN], []], ink=(7, 0)), kind='play', index=0)
        self.assertEqual(self.drain(s, decline=True).players[0].hand, [])

    def test_stitch_high_badness_level_gains_challenger_3_while_you_have_a_character_named_lilo(self):
        """AMPED UP: 6.1.13.5 "While you have a character named Lilo in play" (a dual-name Lilo & Stitch counts;
        an opposing Lilo doesn't); 8.5 Challenger +3 while challenging."""
        hbl, lilo, pair = self.C('Stitch - High Badness Level'), self.C('Lilo - Snow Artist'), self.C('Lilo & Stitch - Fun-Loving Friends')
        for mine, theirs, want in [([hbl], [], {}), ([hbl, lilo], [], {'Challenger': 3}), ([hbl, pair], [], {'Challenger': 3}),
                                   ([hbl], [lilo], {}), ([hbl, self.ALIEN], [], {})]:
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                self.assertEqual(self.kw(self.scen(boards=[mine, theirs]), 1), want)
        s = self.drain(self.pick(self.scen(boards=[[hbl, lilo], [self.exerted(self.COWS)]]), kind='challenge', source=1, target=3))
        self.assertEqual(self.card(s, 3).damage, 6)


if __name__ == '__main__':
    unittest.main()
