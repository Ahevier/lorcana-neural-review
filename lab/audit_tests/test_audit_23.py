"""Batch 23 card audit (Nick Wilde - Providing Backup .. Performance Review).

Each test names the Core card and the official rule it pins. Only behaviour that follows the printed
text and references/rules-2026-10.txt is pinned; nothing here pins a known engine error (see
data/audit-notes/23.json for the findings).

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_23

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

BATCH = ['Nick Wilde - Providing Backup', 'Nick Wilde - Sly Fox Sleuth', 'Nick Wilde - Toy Drive Officer', 'Nobody Like U',
         'Norton Nimnul - Misanthropic Genius', 'Ohana Means Family', 'Olaf - Friendly Snowman', 'Olaf - Helping Hand',
         'Olaf - Snowman of Action', 'Omnidroid - Scanning for Threats', 'Omnidroid - Ultimate Iteration', 'Omnidroid - V.10',
         'Omnidroid - V.8', 'Omnidroid - V.9', 'One Jump Ahead', 'One Last Hope', 'One and Only', 'Or Rewrite History!',
         "Owen Burnett - Xanatos's Assistant", 'Owl - Hunny Ranger', 'P.J. Pete - Caught Up in the Music',
         'P.J. Pete - Devoted Fan', 'Pacha - Panicked Customer', 'Pain - Running with Scissors', 'Panic - Hammer Enthusiast',
         'Paradise Falls - Exotic Destination', 'Pedro Madrigal - Family Patriarch', 'Peg - Late-Night Vocalist',
         'Pegasus - Gift for Hercules', 'Pegasus - Searching High and Low', 'Penumbra - Moon Alien', 'People Gonna Come Here',
         'Pepa Madrigal - Calm Before the Storm', "Pepita - Imelda's Right Hand", 'Pepita - Sweet Kitty',
         'Pepita - Watchful Alebrije', 'Percy - Pupsicle', 'Performance Review']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit23Base(unittest.TestCase):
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
        return [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]

    def has(self, s, **want):
        return bool(self.matching(s, **want))

    def pick(self, s, **want):
        """Take the first legal action whose fields match `want`."""
        matches = self.matching(s, **want)
        self.assertTrue(matches, f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def skip(self, s):
        return self.pick(s, skip=True)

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
        kw.setdefault('decks', [[self.DISTRACT] * 6, [self.DISTRACT] * 6])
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

    def board(self, s, seat):
        return [(b.uid, self.label_of(b.card), b.damage) for b in s.players[seat].board]

    def uid(self, s, seat, label):
        return next(b.uid for b in s.players[seat].board if self.label_of(b.card) == label)

    def stat(self, s, uid, name):
        return self.e.stat(self.card(s, uid), name, s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def targets(self, s, kind):
        return sorted(a['target'] for a in self.legal(s) if a['kind'] == kind and a.get('target') is not None)

    def hand(self, s, seat=0):
        return self.labels(s.players[seat].hand)

    # fillers (vanilla unless noted)
    @property
    def DISTRACT(self):  # Distract: 2-cost action (not a song): chosen character -2 strength this turn, draw a card
        return self.C('Distract')

    @property
    def ABUELITA(self):  # Abuelita - Loving Grandmother: Amber 3-cost 3/3/2 vanilla
        return self.C('Abuelita - Loving Grandmother')

    @property
    def FRUFRU(self):    # Fru Fru - VIP Guest: Amber 1-cost 1/3/1 vanilla
        return self.C('Fru Fru - VIP Guest')

    @property
    def KOSLOV(self):    # Koslov - Imposing Enforcer: Steel 4-cost 4/4/2 vanilla
        return self.C('Koslov - Imposing Enforcer')

    @property
    def CARDS(self):     # Card Soldiers - Full Deck: Ruby 5-cost 5/5/2 vanilla
        return self.C('Card Soldiers - Full Deck')

    @property
    def HAPPY(self):     # Happy - Joyful Adventurer: Amethyst 2-cost 3/3/1 vanilla
        return self.C('Happy - Joyful Adventurer')

    @property
    def WARD(self):      # Aladdin - Prince Ali: 2-cost, Ward
        return self.C('Aladdin - Prince Ali')

    @property
    def HIGGINS(self):   # Higgins - Undercover Officer: 1-cost 2/2/1 Detective, vanilla
        return self.C('Higgins - Undercover Officer')

    @property
    def POD(self):       # Broken Pod: 1-cost item with only an activated ability
        return self.C('Broken Pod')

    @property
    def BUZZ(self):      # Buzz Lightyear - Space Ranger: 2-cost Hero, vanilla
        return self.C('Buzz Lightyear - Space Ranger')

    @property
    def HOOK(self):      # Captain Hook - Concerned Captain: cost 7+, vanilla
        return self.C('Captain Hook - Concerned Captain')

    @property
    def AGUSTIN(self):   # Agustin Madrigal - Exceptionally Kind: Madrigal, vanilla
        return self.C('Agustin Madrigal - Exceptionally Kind')

    @property
    def KANGA(self):     # Kanga - Hunny Bard: Hunny, vanilla
        return self.C('Kanga - Hunny Bard')

    @property
    def MAUI(self):      # Maui's Place of Exile - Hidden Island: 2-cost location
        return self.C("Maui's Place of Exile - Hidden Island")


class Audit23Data(Audit23Base):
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
        expected = {'Nick Wilde - Sly Fox Sleuth': {}, 'Olaf - Friendly Snowman': {}, 'Omnidroid - V.8': {},
                    'Penumbra - Moon Alien': {}, 'Pepita - Sweet Kitty': {}, 'Panic - Hammer Enthusiast': {'Rush': 1},
                    'Peg - Late-Night Vocalist': {'Singer': 4}, 'Pegasus - Gift for Hercules': {'Evasive': 1},
                    'Pegasus - Searching High and Low': {'Evasive': 1}, 'Pepita - Watchful Alebrije': {'Challenger': 2}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics'], d['keywords']), ([], [], keywords))


class NickToOmnidroid(Audit23Base):
    def test_nick_wilde_providing_backup_gains_support_only_with_another_detective_of_yours(self):
        """6.1.13.5 While, 6.1.6 "another": Support only while another Detective of yours is in play. A Detective
        classification granted by Chief Bogo - Calling the Shots (DEPUTIZE) counts; Bogo himself is not one."""
        nick, bogo = self.C('Nick Wilde - Providing Backup'), self.C('Chief Bogo - Calling the Shots')
        cases = [([nick, self.ABUELITA], [], {}), ([nick], [self.HIGGINS], {}), ([nick, self.HIGGINS], [], {'Support': 1}),
                 ([nick, bogo], [], {}), ([nick, bogo, self.ABUELITA], [], {'Support': 1})]
        for mine, theirs, want in cases:
            with self.subTest(board=self.labels(mine), opposing=self.labels(theirs)):
                s = self.scen(boards=[mine, theirs])
                self.assertEqual(self.kw(s, 1), want)
        s = self.scen(boards=[[nick, nick], []])
        self.assertEqual((self.kw(s, 1), self.kw(s, 2)), ({'Support': 1}, {'Support': 1}), 'two copies see each other')

    def test_nick_wilde_providing_backup_support_adds_his_strength_to_another_chosen_character(self):
        """Support (8.13): whenever he quests, you may add his 3 strength to another chosen character this turn."""
        s = self.scen(boards=[[self.C('Nick Wilde - Providing Backup'), self.HIGGINS, self.ABUELITA], []])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.targets(s, 'resolve'), [2, 3])
        self.assertTrue(self.has(s, kind='resolve', skip=True), 'may')
        s = self.drain(self.pick(s, kind='resolve', target=3))
        self.assertEqual((self.stat(s, 3, 'strength'), self.stat(s, 2, 'strength')), (6, 2))

    def test_nick_wilde_toy_drive_officer_draws_at_end_of_turn_if_you_played_2_or_more_characters(self):
        """6.2.2 "At the end of your turn", 6.2.4 secondary "if" condition: draw only after 2+ characters played this
        turn (Nick himself and a shifted character count); never at the end of an opponent's turn."""
        nick = self.C('Nick Wilde - Toy Drive Officer')
        for played, draws in [(2, 1), (1, 0)]:
            with self.subTest(played=played):
                s = self.scen(hands=[[self.FRUFRU] * 3, []], boards=[[nick], []], ink=(8, 0))
                for _ in range(played):
                    s = self.drain(self.pick(s, kind='play', index=0))
                deck = len(s.players[0].deck)
                s = self.drain(self.pick(s, kind='end'))
                self.assertEqual(deck - len(s.players[0].deck), draws)
                self.assertEqual(s.active, 1)
        s = self.scen(hands=[[nick, self.FRUFRU], []], ink=(5, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        s = self.drain(self.pick(s, kind='play', index=0))
        s = self.pick(s, kind='end')
        self.assertTrue(self.has(s, kind='resolve', target=None), 'Nick himself counts as one of the two')
        s = self.scen(hands=[[self.C('Omnidroid - V.9'), self.FRUFRU], []], boards=[[nick, self.C('Omnidroid - V.8')], []], ink=(3, 0))
        s = self.drain(self.pick(s, kind='shift', index=0, source=2), decline=True)
        s = self.drain(self.pick(s, kind='play', index=0))
        s = self.pick(s, kind='end')
        self.assertTrue(self.has(s, kind='resolve', target=None), 'Shift is a way to play a character')
        s = self.scen(hands=[[], [self.FRUFRU, self.FRUFRU]], boards=[[nick], []], ink=(0, 2))
        s.active = 1
        s = self.drain(self.pick(s, kind='play', index=0))
        s = self.drain(self.pick(s, kind='play', index=0))
        s = self.pick(s, kind='end')
        self.assertEqual((s.active, len(s.players[0].hand)), (0, 1), "only the turn draw: no trigger on the opponent's turn")

    def test_nobody_like_u_plays_a_character_with_cost_4_or_less_from_hand_for_free(self):
        """6.1.7 play for free (no Shift alternative), mandatory (no "may", 6.1.4); Sing Together 5 needs total cost 5."""
        nobody = self.C('Nobody Like U')
        s = self.scen(hands=[[nobody, self.KOSLOV, self.CARDS], []], ink=(5, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action')
        self.assertEqual(self.legal(s), [{'kind': 'vm_play_free', 'index': 0, 'exerted': False}], 'only the 4-cost, no decline')
        s = self.drain(self.pick(s, kind='vm_play_free', index=0))
        self.assertEqual([b[1] for b in self.board(s, 0)], ['Koslov - Imposing Enforcer'])
        self.assertEqual((s.players[0].ready_ink, self.hand(s)), (0, ['Card Soldiers - Full Deck']))
        s = self.drain(self.pick(self.scen(hands=[[nobody, self.CARDS], []], ink=(5, 0)), kind='play', index=0))
        self.assertEqual(s.players[0].board, [], 'no character of cost 4 or less: no effect')
        s = self.scen(hands=[[nobody, self.KOSLOV], []], boards=[[self.ABUELITA, self.FRUFRU], []])
        self.assertFalse(self.has(s, kind='begin_singing'), 'total cost 3 + 1 < 5')
        s = self.scen(hands=[[nobody, self.KOSLOV], []], boards=[[self.ABUELITA, self.HAPPY], []])
        s = self.pick(s, kind='begin_singing', index=0)
        s = self.pick(self.pick(s, kind='choose_singer', source=1), kind='choose_singer', source=2)
        s = self.drain(self.pick(s, kind='finish_singing'))
        self.assertEqual([b[1] for b in self.board(s, 0)][-1], 'Koslov - Imposing Enforcer')

    def test_norton_nimnul_first_item_each_turn_gives_chosen_opposing_character_minus_2_strength(self):
        """6.1.13.2 once, 6.1.13.4 this turn, 8.15 Ward: the first item of your turn hits a chosen opposing
        character; a second item that turn resolves with no effect; the opponent's items don't trigger it."""
        norton = self.C('Norton Nimnul - Misanthropic Genius')
        s = self.scen(hands=[[self.POD, self.POD], [self.POD]], boards=[[norton], [self.ABUELITA, self.KOSLOV, self.WARD]], ink=(5, 1))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [2, 3], 'opposing, Ward excluded, mandatory')
        self.assertFalse(self.has(s, kind='resolve', skip=True))
        s = self.drain(self.pick(s, kind='resolve', target=3))
        self.assertEqual(self.stat(s, 3, 'strength'), 2)
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        s = self.drain(self.pick(self.drain(s), kind='end'))
        self.assertEqual(self.stat(s, 3, 'strength'), 4, 'this turn only')
        s = self.pick(s, kind='play', index=0)
        self.assertFalse(self.has(s, kind='resolve'), "the opponent's item doesn't trigger it")

    def test_norton_nimnul_trigger_without_a_legal_target_does_not_use_up_the_once(self):
        """6.1.1, 6.1.13.2 (fix B1): with only a Ward character opposing, the trigger resolves with no effect and is
        not counted, so the next item that turn triggers it again rather than hitting the once limit."""
        norton = self.C('Norton Nimnul - Misanthropic Genius')
        s = self.scen(hands=[[self.POD, self.POD], []], boards=[[norton], [self.WARD]], ink=(5, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}])
        s = self.drain(s)
        self.assertEqual(s.resolved_counts, {})
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}], 'not limit_reached')

    def test_ohana_means_family_removes_all_damage_from_your_character_and_draws_that_many(self):
        """6.1.8 "for each" counted once: draw 1 per damage removed (0 for an undamaged one); only your characters."""
        ohana = self.C('Ohana Means Family')
        s = self.scen(hands=[[ohana], []], boards=[[{'card': self.CARDS, 'dry': True, 'damage': 3}, self.ABUELITA],
                                                  [{'card': self.KOSLOV, 'dry': True, 'damage': 2}]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2])
        s = self.drain(self.pick(s, kind='resolve_action', target=1))
        self.assertEqual((self.card(s, 1).damage, len(s.players[0].hand), self.card(s, 3).damage), (0, 3, 2))
        s = self.scen(hands=[[ohana], []], boards=[[self.ABUELITA], []], ink=(3, 0))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1))
        self.assertEqual(s.players[0].hand, [])

    def test_olaf_helping_hand_leaving_play_may_return_chosen_character_of_yours(self):
        """6.2.1 leaves-play trigger, 7.4.3: banished in a challenge or returned to hand (leaving play either way),
        his player may return another chosen character of theirs to hand."""
        olaf = self.C('Olaf - Helping Hand')
        s = self.scen(boards=[[{'card': olaf, 'dry': True, 'ready': False}, self.ABUELITA], [self.KOSLOV]])
        s.active = 1
        s = self.pick(s, kind='challenge', source=3, target=1)
        self.assertEqual(self.targets(s, 'resolve'), [2], 'only a character of yours')
        self.assertTrue(self.has(s, kind='resolve', skip=True), 'may')
        s = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual((self.hand(s), s.players[0].board), (['Abuelita - Loving Grandmother'], []))
        owen = self.C("Owen Burnett - Xanatos's Assistant")
        s = self.scen(hands=[[], [owen]], boards=[[olaf, self.ABUELITA], [self.KOSLOV]], ink=(0, 3))
        s.active = 1
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=1)
        self.assertEqual(self.targets(s, 'resolve'), [2], 'returned to hand is leaving play')
        s = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual(self.hand(s), ['Olaf - Helping Hand', 'Abuelita - Loving Grandmother'])

    def test_olaf_snowman_of_action_costs_1_less_per_action_card_in_discard_and_opponents_lose_2_lore(self):
        """1.5.5 cost reduction counted when played (songs are actions; characters don't count); lore can't go below 0."""
        olaf = self.C('Olaf - Snowman of Action')
        for discard, ink, playable in [([], 9, True), ([], 8, False), ([self.DISTRACT] * 3, 6, True), ([self.DISTRACT] * 3, 5, False),
                                       ([self.DISTRACT] * 3 + [self.ABUELITA] * 4, 5, False),
                                       ([self.C('One Jump Ahead')] * 2, 7, True), ([self.DISTRACT] * 9, 0, True)]:
            with self.subTest(discard=self.labels(discard), ink=ink):
                s = self.scen(hands=[[olaf], []], ink=(ink, 0), discards=[discard, []])
                self.assertEqual(self.has(s, kind='play', index=0), playable)
        s = self.scen(hands=[[olaf], []], ink=(5, 0), lore=(0, 5), discards=[[self.DISTRACT] * 4, []])
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual((s.players[1].lore, s.players[0].ready_ink), (3, 0))
        s = self.scen(hands=[[olaf], []], ink=(9, 0), lore=(0, 1))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(s.players[1].lore, 0)

    def test_omnidroid_scanning_for_threats_gets_plus_2_strength_only_while_undamaged(self):
        """6.1.13.5 While: 6 strength undamaged, 4 damaged; challenge damage uses the undamaged value (dealt at once)."""
        omni = self.C('Omnidroid - Scanning for Threats')
        s = self.scen(boards=[[omni, {'card': omni, 'dry': True, 'damage': 1}], []])
        self.assertEqual((self.stat(s, 1, 'strength'), self.stat(s, 2, 'strength')), (6, 4))
        s = self.scen(boards=[[omni], [{'card': self.CARDS, 'dry': True, 'ready': False}]])
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual(self.labels(s.players[1].discard), ['Card Soldiers - Full Deck'], '6 damage banishes the 5-willpower')

    def test_omnidroid_ultimate_iteration_when_shifted_may_return_all_cards_under_it_to_hand(self):
        """8.10 Shift 6, Resist +2; "When you shift this character, you may" (6.1.4): every card of the stack
        under it goes to hand; declining keeps them; a normal play doesn't trigger it."""
        ui, v10, v8 = self.C('Omnidroid - Ultimate Iteration'), self.C('Omnidroid - V.10'), self.C('Omnidroid - V.8')
        base = {'card': v10, 'dry': True, 'under': [{'card': v8, 'faceup': True}]}
        s = self.pick(self.scen(hands=[[ui], []], boards=[[base], []], ink=(6, 0)), kind='shift', index=0, source=1)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        took = self.drain(self.pick(s, kind='resolve', target=None))
        self.assertEqual((sorted(self.hand(took)), took.players[0].board[0].under), (['Omnidroid - V.10', 'Omnidroid - V.8'], []))
        self.assertEqual(self.kw(took, 1), {'Shift': 6, 'Resist': 2})
        kept = self.drain(self.skip(s))
        self.assertEqual((self.hand(kept), len(kept.players[0].board[0].under)), ([], 2))
        s = self.pick(self.scen(hands=[[ui], []], ink=(8, 0)), kind='play', index=0)
        self.assertFalse(self.has(s, kind='resolve'))

    def test_omnidroid_v10_gains_resist_2_only_while_a_card_is_under_it(self):
        """6.1.13.5 While, 8.11 Resist: shifted (card under) has Resist +2 and takes 4 - 2 damage; played normally it has none."""
        v10, v8 = self.C('Omnidroid - V.10'), self.C('Omnidroid - V.8')
        s = self.scen(hands=[[v10], []], boards=[[v8], []], ink=(6, 0))
        shifted = self.drain(self.pick(s, kind='shift', index=0, source=1))
        self.assertEqual(self.kw(shifted, 1), {'Shift': 4, 'Resist': 2})
        played = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.kw(played, self.uid(played, 0, 'Omnidroid - V.10')), {'Shift': 4})
        s = self.scen(boards=[[{'card': v10, 'dry': True, 'ready': False, 'under': [{'card': v8, 'faceup': True}]}], [self.KOSLOV]])
        s.active = 1
        s = self.drain(self.pick(s, kind='challenge', source=2, target=1))
        self.assertEqual(self.card(s, 1).damage, 2)

    def test_omnidroid_v9_may_deal_2_damage_to_chosen_character_only_if_shifted(self):
        """6.2.4 "if you used Shift to play it" checked on resolution, 6.1.4 may, 8.15 Ward; any character, himself included."""
        v9, v8 = self.C('Omnidroid - V.9'), self.C('Omnidroid - V.8')
        s = self.scen(hands=[[v9], []], boards=[[v8, self.ABUELITA], [self.KOSLOV, self.WARD]], ink=(4, 0))
        shifted = self.pick(s, kind='shift', index=0, source=1)
        self.assertEqual(shifted.players[0].ready_ink, 2, 'Shift 2')
        self.assertEqual(self.targets(shifted, 'resolve'), [1, 2, 3])
        self.assertTrue(self.has(shifted, kind='resolve', skip=True))
        shifted = self.drain(self.pick(shifted, kind='resolve', target=3))
        self.assertEqual(self.card(shifted, 3).damage, 2)
        played = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(played), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_omnidroid_v9_trigger_still_resolves_after_v9_left_play(self):
        """6.2.3 and 7.7.4 (a triggered ability in the bag resolves), 6.2.4, 6.7.7: shifted onto a V.10 with 3 damage,
        V.9 is banished at once, yet ENEMY DETECTED still deals its 2 damage (lockstep corpus-2/c01383)."""
        v9, v10 = self.C('Omnidroid - V.9'), self.C('Omnidroid - V.10')
        s = self.scen(hands=[[v9], []], boards=[[{'card': v10, 'dry': True, 'damage': 3}], [self.KOSLOV]], ink=(4, 0))
        s = self.pick(s, kind='shift', index=0, source=1)
        self.assertEqual((s.players[0].board, sorted(self.labels(s.players[0].discard))), ([], ['Omnidroid - V.10', 'Omnidroid - V.9']))
        s = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual(self.card(s, 2).damage, 2)


class OneToPerformance(Audit23Base):
    def test_one_jump_ahead_puts_the_top_card_of_your_deck_into_your_inkwell_facedown_and_exerted(self):
        """4.3.? song, ink by effect: +1 inkwell card, no ready ink, no use of the turn's ink action; empty deck: nothing."""
        oja = self.C('One Jump Ahead')
        s = self.drain(self.pick(self.scen(hands=[[oja], []], decks=[[self.KOSLOV, self.DISTRACT], []], ink=(2, 0)), kind='play', index=0))
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, p.inked, self.labels(p.deck)), (3, 0, False, ['Distract']))
        self.assertEqual(self.label_of(p.inkwell[-1]), 'Koslov - Imposing Enforcer')
        s = self.scen(hands=[[oja], []], boards=[[self.HAPPY, self.FRUFRU], []], decks=[[self.KOSLOV], []])
        self.assertEqual([a['source'] for a in self.legal(s) if a['kind'] == 'sing'], [1], 'cost 2 or more sings it')
        s = self.drain(self.pick(s, kind='sing', index=0, source=1))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (1, 0))
        s = self.drain(self.pick(self.scen(hands=[[oja], []], decks=[[], []], ink=(2, 0)), kind='play', index=0))
        self.assertEqual(len(s.players[0].inkwell), 2)

    def test_one_last_hope_resist_2_until_your_next_turn_and_a_hero_may_challenge_ready_characters(self):
        """6.1.13.3 until the start of your next turn, 6.1.13.4 this turn, 4.6.4.2 overridden (1.2.1) for a Hero only."""
        olh = self.C('One Last Hope')
        s = self.pick(self.scen(hands=[[olh], []], boards=[[self.BUZZ, self.ABUELITA], [self.KOSLOV, self.WARD]], ink=(3, 0)),
                      kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2, 3], 'any character, opposing Ward excluded')
        hero = self.drain(self.pick(s, kind='resolve_action', target=1))
        self.assertEqual(self.kw(hero, 1), {'Resist': 2})
        self.assertEqual(self.targets(hero, 'challenge'), [3, 4], 'Hero may challenge ready characters (Ward is no bar)')
        ally = self.drain(self.pick(s, kind='resolve_action', target=2))
        self.assertEqual((self.kw(ally, 2), self.targets(ally, 'challenge')), ({'Resist': 2}, []))
        hero = self.drain(self.pick(hero, kind='end'))
        self.assertEqual(self.kw(hero, 1), {'Resist': 2}, "kept through the opponent's turn")
        hero = self.drain(self.pick(hero, kind='end'))
        self.assertEqual((self.kw(hero, 1), self.targets(hero, 'challenge'), hero.timed), ({}, [], []))

    def test_one_and_only_banishes_every_other_character_with_the_chosen_characters_name(self):
        """6.1.6 "other", 8.15 Ward limits only the choice: chosen Olaf stays, both other Olafs (either player) go; a Ward
        Aladdin is banished when another Aladdin is chosen, but can't be chosen."""
        oao, olaf, helping = self.C('One and Only'), self.C('Olaf - Friendly Snowman'), self.C('Olaf - Helping Hand')
        aladdin = self.C('Aladdin - Doing His Part')
        s = self.pick(self.scen(hands=[[oao], []], boards=[[olaf, olaf, self.ABUELITA, aladdin], [helping, self.WARD]], ink=(3, 0)),
                      kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 2, 3, 4, 5])
        olafs = self.drain(self.pick(s, kind='resolve_action', target=1), decline=True)
        self.assertEqual([b[1] for b in self.board(olafs, 0)], ['Olaf - Friendly Snowman', 'Abuelita - Loving Grandmother', 'Aladdin - Doing His Part'])
        self.assertEqual(self.labels(olafs.players[1].discard), ['Olaf - Helping Hand'])
        aladdins = self.drain(self.pick(s, kind='resolve_action', target=4))
        self.assertEqual(self.labels(aladdins.players[1].discard), ['Aladdin - Prince Ali'])
        self.assertEqual(len(aladdins.players[0].board), 4)

    def test_or_rewrite_history_returns_a_character_card_from_your_discard_to_your_hand(self):
        """Mandatory return of a character card from your own discard only; none there: no effect."""
        orh = self.C('Or Rewrite History!')
        s = self.scen(hands=[[orh], []], ink=(3, 0), discards=[[self.DISTRACT, self.ABUELITA, self.POD], [self.KOSLOV]])
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action')
        self.assertEqual(self.legal(s), [{'kind': 'vm_recover', 'index': 1}], 'only the character card, no decline')
        s = self.drain(s)
        self.assertEqual(self.hand(s), ['Abuelita - Loving Grandmother'])
        s = self.scen(hands=[[orh], []], ink=(3, 0), discards=[[self.DISTRACT, self.POD], [self.KOSLOV]])
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual((self.hand(s), self.labels(s.players[1].discard)), ([], ['Koslov - Imposing Enforcer']))

    def test_owen_burnett_may_return_chosen_character_item_or_location_with_cost_2_or_less_to_its_players_hand(self):
        """"cost 2 or less" includes 2; character, item or location of either player; 8.15 Ward; 6.1.4 may."""
        owen = self.C("Owen Burnett - Xanatos's Assistant")
        s = self.pick(self.scen(hands=[[owen], []], boards=[[self.HAPPY, self.POD], [self.ABUELITA, self.MAUI, self.FRUFRU, self.WARD]],
                                ink=(3, 0)), kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 4, 5])
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.drain(self.pick(s, kind='resolve', target=4))
        self.assertEqual(self.hand(s, 1), ["Maui's Place of Exile - Hidden Island"])

    def test_owl_hunny_ranger_gains_resist_2_while_you_have_another_hunny_character(self):
        """6.1.13.5 While, 6.1.6 another, 8.11 Resist: Fru Fru's 1 damage is reduced to 0."""
        owl = self.C('Owl - Hunny Ranger')
        self.assertEqual(self.kw(self.scen(boards=[[owl, self.ABUELITA], [self.KANGA]]), 1), {})
        self.assertEqual(self.kw(self.scen(boards=[[owl, self.KANGA], []]), 1), {'Resist': 2})
        s = self.scen(boards=[[owl, owl], []])
        self.assertEqual((self.kw(s, 1), self.kw(s, 2)), ({'Resist': 2}, {'Resist': 2}))
        s = self.scen(boards=[[{'card': owl, 'dry': True, 'ready': False}, self.KANGA], [self.FRUFRU]])
        s.active = 1
        s = self.drain(self.pick(s, kind='challenge', source=3, target=1))
        self.assertEqual((self.card(s, 1).damage, self.card(s, 3).damage), (0, 1))

    def test_pj_pete_caught_up_in_the_music_gets_plus_2_strength_whenever_you_play_a_song(self):
        """6.1.13.4 this turn: each song you play (paid or sung) adds +2; other actions and opposing songs don't. Singing
        He Hurled His Thunderbolt at himself: 4 damage on willpower 5 doesn't banish him (lockstep corpus-1/c02519)."""
        pete, oja = self.C('P.J. Pete - Caught Up in the Music'), self.C('One Jump Ahead')
        s = self.scen(hands=[[oja, oja, self.DISTRACT], [oja]], boards=[[pete], [self.KOSLOV]], ink=(8, 2))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.stat(s, 1, 'strength'), 5)
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.stat(s, 1, 'strength'), 7)
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2))
        self.assertEqual(self.stat(s, 1, 'strength'), 7, 'Distract is not a song')
        s = self.drain(self.pick(s, kind='end'))
        self.assertEqual(self.stat(s, 1, 'strength'), 3)
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.stat(s, 1, 'strength'), 3, "the opponent's song")
        s = self.scen(hands=[[self.C('He Hurled His Thunderbolt')], []], boards=[[pete], [self.KOSLOV]])
        s = self.pick(self.pick(s, kind='sing', index=0, source=1), kind='resolve_action', target=1)
        s = self.drain(s)
        self.assertEqual((self.board(s, 0), self.stat(s, 1, 'strength')), ([(1, 'P.J. Pete - Caught Up in the Music', 4)], 5))

    def test_pj_pete_devoted_fan_gets_plus_1_lore_while_you_have_a_character_with_singer(self):
        """6.1.13.5 While: your Singer (Peg) gives 3 lore when he quests; an opposing Singer doesn't count."""
        fan, peg = self.C('P.J. Pete - Devoted Fan'), self.C('Peg - Late-Night Vocalist')
        self.assertEqual(self.stat(self.scen(boards=[[fan, self.ABUELITA], [peg]]), 1, 'lore'), 2)
        s = self.scen(boards=[[fan, peg], []])
        self.assertEqual(self.stat(s, 1, 'lore'), 3)
        s = self.drain(self.pick(s, kind='quest', source=1))
        self.assertEqual(s.players[0].lore, 3)

    def test_pacha_panicked_customer_gets_plus_4_strength_during_your_turn_and_is_reckless(self):
        """6.1.13 "During your turn" static, 8.7 Reckless (can't quest; can't end the turn while able to challenge)."""
        pacha = self.C('Pacha - Panicked Customer')
        s = self.scen(boards=[[pacha], [{'card': self.KOSLOV, 'dry': True, 'ready': False}]])
        self.assertEqual((self.stat(s, 1, 'strength'), sorted({a['kind'] for a in self.legal(s)})), (6, ['challenge']))
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual(self.labels(s.players[1].discard), ['Koslov - Imposing Enforcer'])
        s = self.scen(boards=[[{'card': pacha, 'dry': True, 'ready': False}], [self.KOSLOV]])
        s.active = 1
        self.assertEqual(self.stat(s, 1, 'strength'), 2)
        s = self.drain(self.pick(s, kind='challenge', source=2, target=1))
        self.assertEqual(self.card(s, 2).damage, 2, "2 strength on the opponent's turn")

    def test_pain_gains_2_lore_only_with_a_character_card_named_panic_in_your_discard(self):
        """6.2.4 secondary condition: Panic in your discard -> +2 lore; in the opponent's discard or absent -> no effect."""
        pain, panic = self.C('Pain - Running with Scissors'), self.C('Panic - Hammer Enthusiast')
        for mine, theirs, lore in [([panic], [], 2), ([self.ABUELITA], [panic], 0), ([], [], 0)]:
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                s = self.scen(hands=[[pain], []], ink=(4, 0), discards=[mine, theirs])
                s = self.drain(self.pick(s, kind='play', index=0))
                self.assertEqual(s.players[0].lore, lore)

    def test_paradise_falls_gets_plus_3_lore_while_you_have_a_character_here(self):
        """6.1.13.5 While here, move cost 2 (4.7): 1 lore empty, 4 with your character there, gained at your turn start."""
        falls = self.C('Paradise Falls - Exotic Destination')
        self.assertFalse(self.has(self.scen(boards=[[falls, self.ABUELITA], []], ink=(1, 0)), kind='move'))
        s = self.scen(boards=[[falls, self.ABUELITA], []], ink=(2, 0))
        self.assertEqual(self.stat(s, 1, 'lore'), 1)
        s = self.drain(self.pick(s, kind='move', source=2, target=1))
        self.assertEqual((self.stat(s, 1, 'lore'), s.players[0].ready_ink), (4, 0))
        s = self.drain(self.pick(self.drain(self.pick(s, kind='end')), kind='end'))
        self.assertEqual(s.players[0].lore, 4)

    def test_pedro_madrigal_enters_with_1_damage_and_may_remove_up_to_1_with_another_madrigal(self):
        """4.3.3 entry modification, 6.2.4 "if you have another Madrigal character in play" (yours only), 6.1.4 may, up to 1."""
        pedro = self.C('Pedro Madrigal - Family Patriarch')
        s = self.pick(self.scen(hands=[[pedro], []], boards=[[self.ABUELITA], [self.AGUSTIN]], ink=(2, 0)), kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        self.assertEqual(self.drain(s).players[0].board[-1].damage, 1)
        s = self.pick(self.scen(hands=[[pedro], []], boards=[[self.AGUSTIN], []], ink=(2, 0)), kind='play', index=0)
        self.assertEqual(sorted(a.get('amount', -1) for a in self.legal(s)), [-1, 0, 1], 'up to 1, or decline')
        self.assertEqual(self.drain(self.pick(s, kind='resolve', amount=1)).players[0].board[-1].damage, 0)
        self.assertEqual(self.drain(self.skip(s)).players[0].board[-1].damage, 1)

    def test_people_gonna_come_here_plays_a_location_from_hand_or_discard_free_and_may_move_the_singer(self):
        """6.1.7 / 6.7.8 play for free while resolving; the singer may move there for free; paid with ink: no singer."""
        song, falls = self.C('People Gonna Come Here'), self.C('Paradise Falls - Exotic Destination')
        s = self.scen(hands=[[song, falls], []], boards=[[self.HOOK], []], discards=[[self.MAUI], []])
        s = self.pick(self.pick(s, kind='sing', index=0, source=1), kind='resolve_action')
        self.assertEqual(sorted(a['zone'] for a in self.legal(s)), ['discard', 'hand'])
        s = self.pick(s, kind='vm_playrule', zone='hand')
        self.assertEqual(sorted(a['move'] for a in self.legal(s)), [False, True], 'may move')
        moved = self.drain(self.pick(s, kind='vm_playrule', move=True))
        self.assertEqual((self.card(moved, 1).location, moved.players[0].ready_ink), (self.uid(moved, 0, 'Paradise Falls - Exotic Destination'), 0))
        stayed = self.drain(self.pick(s, kind='vm_playrule', move=False))
        self.assertIsNone(self.card(stayed, 1).location)
        s = self.scen(hands=[[song, falls], []], boards=[[self.HOOK], []], ink=(7, 0))
        s = self.pick(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action'), kind='vm_playrule', zone='hand')
        self.assertFalse(self.has(s, kind='vm_playrule'), 'no singer to move')
        s = self.drain(self.pick(self.scen(hands=[[song], []], boards=[[self.HOOK], []]), kind='sing', index=0, source=1))
        self.assertEqual(len(s.players[0].board), 1, 'no location anywhere: no effect')

    def test_pepa_madrigal_stormy_weather_deals_1_damage_to_each_of_your_other_characters(self):
        """6.1.6 "other": every other character of yours takes 1; Pepa and opposing characters don't."""
        s = self.scen(hands=[[self.C('Pepa Madrigal - Calm Before the Storm')], []], boards=[[self.ABUELITA, self.FRUFRU], [self.KOSLOV]], ink=(3, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.board(s, 0), [(1, 'Abuelita - Loving Grandmother', 1), (2, 'Fru Fru - VIP Guest', 1),
                                            (4, 'Pepa Madrigal - Calm Before the Storm', 0)])
        self.assertEqual(self.card(s, 3).damage, 0)

    def test_pepa_madrigal_silver_lining_draws_once_per_turn_when_you_remove_damage_from_your_character(self):
        """6.1.13.2 once, "during your turn", "you remove 1 or more": draw on the first removal from your character; a
        second removal that turn hits the limit; removing 0, healing an opposing character, or an opponent healing
        yours on their turn doesn't trigger it."""
        pepa, pedro = self.C('Pepa Madrigal - Calm Before the Storm'), self.C('Pedro Madrigal - Family Patriarch')
        ohana, heal = self.C('Ohana Means Family'), self.C('Heal What Has Been Hurt')
        s = self.scen(hands=[[pedro, ohana], []], boards=[[pepa, {'card': self.ABUELITA, 'dry': True, 'damage': 2}], []], ink=(5, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve', amount=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': None}])
        s = self.drain(s)
        self.assertEqual(self.hand(s), ['Ohana Means Family', 'Distract'])
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        s = self.pick(self.scen(hands=[[pedro], []], boards=[[pepa], []], ink=(2, 0)), kind='play', index=0)
        self.assertFalse(self.has(self.pick(s, kind='resolve', amount=0), kind='resolve'), '0 removed')
        s = self.scen(hands=[[heal], []], boards=[[pepa], [{'card': self.KOSLOV, 'dry': True, 'damage': 2}]], ink=(3, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2, amount=2)
        self.assertFalse(self.has(s, kind='resolve'), 'not one of your characters')
        s = self.scen(hands=[[], [heal]], boards=[[pepa, {'card': self.ABUELITA, 'dry': True, 'damage': 2}], [self.KOSLOV]], ink=(0, 3))
        s.active = 1
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2, amount=2)
        self.assertEqual((self.card(s, 2).damage, self.has(s, kind='resolve')), (0, False), "the opponent's turn and removal")

    def test_pepita_imeldas_right_hand_gets_plus_2_strength_and_lore_with_10_cards_in_your_discard(self):
        """6.1.13.5 While: 9 cards in your discard (or the opponent's 10) -> 4/1; 10 in yours -> 6/3; Shift 3 onto Pepita."""
        pepita = self.C("Pepita - Imelda's Right Hand")
        for mine, theirs, want in [(9, 0, (4, 1)), (10, 0, (6, 3)), (9, 10, (4, 1))]:
            with self.subTest(mine=mine, theirs=theirs):
                s = self.scen(boards=[[pepita], []], discards=[[self.DISTRACT] * mine, [self.DISTRACT] * theirs])
                self.assertEqual((self.stat(s, 1, 'strength'), self.stat(s, 1, 'lore')), want)
        s = self.scen(hands=[[pepita], []], boards=[[self.C('Pepita - Sweet Kitty')], []], ink=(3, 0))
        self.assertTrue(self.has(s, kind='shift', index=0, source=1))

    def test_percy_pupsicle_cannot_challenge_but_can_be_challenged(self):
        """6.1.13 restriction: no challenge by Percy; he can quest and be challenged."""
        percy = self.C('Percy - Pupsicle')
        s = self.scen(boards=[[percy, self.ABUELITA], [{'card': self.KOSLOV, 'dry': True, 'ready': False}]])
        self.assertEqual([(a['source'], a['target']) for a in self.legal(s) if a['kind'] == 'challenge'], [(2, 3)])
        self.assertTrue(self.has(s, kind='quest', source=1))
        s = self.scen(boards=[[{'card': percy, 'dry': True, 'ready': False}], [self.KOSLOV]])
        s.active = 1
        self.assertTrue(self.has(s, kind='challenge', source=2, target=1))

    def test_performance_review_exerts_chosen_ready_character_of_yours_to_draw_cards_equal_to_its_lore(self):
        """6.1.5.1 "[A] to [B]": exert a ready character of yours (a drying one too: not a cost) and draw its current lore;
        no ready character -> nothing is drawn."""
        review = self.C('Performance Review')
        percy, fan, peg = self.C('Percy - Pupsicle'), self.C('P.J. Pete - Devoted Fan'), self.C('Peg - Late-Night Vocalist')
        s = self.scen(hands=[[review], []], boards=[[self.ABUELITA, {'card': self.KOSLOV, 'dry': True, 'ready': False},
                                                    {'card': percy, 'dry': False}], [fan]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve_action'), [1, 3])
        s = self.drain(self.pick(s, kind='resolve_action', target=3))
        self.assertEqual((self.card(s, 3).ready, len(s.players[0].hand)), (False, 3))
        s = self.scen(hands=[[review], []], boards=[[fan, peg], []], ink=(2, 0))
        s = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1))
        self.assertEqual(len(s.players[0].hand), 3, 'current lore 2 + 1 with a Singer')
        s = self.scen(hands=[[review], []], boards=[[{'card': self.ABUELITA, 'dry': True, 'ready': False}], [self.KOSLOV]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'no_target': True}])
        self.assertEqual(self.drain(s).players[0].hand, [])


if __name__ == '__main__':
    unittest.main()
