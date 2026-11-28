"""Card-by-card rules audit, batch 19 (Max Goof - Music Lover .. Mickey Mouse & Minnie Mouse - Adventuring Duo).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings about the Rust engine are in data/audit-notes/19.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_19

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
BATCH = BATCHES / '19.txt'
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
    def geese(self):  # vanilla 2-cost 2/2, lore 2 (names: Abigail & Amelia, Abigail, Amelia)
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
    def cove(self):  # location, move cost 1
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

    def plays(self, s, label):
        return [a for a in self.actions(s, 'play') if self.hand_label(s, a) == label]

    def sing(self, s, label, singer_uid):
        return self.step(s, lambda a: a['kind'] == 'sing' and a['source'] == singer_uid and self.hand_label(s, a) == label)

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


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

    SHIFT_VARIANTS = {  # printed keyword -> the shift_mode static both engines compile it to (8.10.8)
        'Meilin Lee - Popular Red Panda': ({'Temporary Shift': 3}, {'variant': 'temporary', 'amount': 3, 'temporary': True, 'base': 'same_name'}),
        'Mickey Mouse & Minnie Mouse - Adventuring Duo': ({'Duo Shift': 0}, {'variant': 'duo', 'amount': 0}),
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
        """Both engines read one compiled program per card; only documentation fields differ."""
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        docs = ('source_text', 'ontology_effect', 'ruling')
        strip = lambda rows: [{k: v for k, v in r.items() if k not in docs} for r in rows]
        for label in [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]:
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual(rust[label]['effects'], strip(c['effects']))
                self.assertEqual(rust[label]['statics'], strip(c['statics']))

    def test_vanilla_and_keyword_only_cards_have_no_other_programs(self):
        """Mayor Winddancer and Meeko - Lucky Raccoon print no ability; McHorn (Bodyguard), Merida - Defiant
        Daughter and Merryweather (Ward) print only their keyword (8.3, 8.15)."""
        expected = {'Mayor Winddancer - Actor-Turned-Politician': {}, 'Meeko - Lucky Raccoon': {},
                    'McHorn - Ice-Cold Officer': {'Bodyguard': 1}, 'Merida - Defiant Daughter': {'Ward': 1},
                    'Merryweather - Feisty Fairy': {'Ward': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], keywords))


# =====================================================================================================
class MaxGoof(AuditBase):
    def test_max_goof_music_lover_best_night_ever_plus1_lore_only_with_another_own_singer(self):
        """6.1.13.5 'while'; 6.1.6 'another' excludes himself; only 'you' (your characters) count."""
        lover, rockin = self.c('Max Goof - Music Lover'), self.c("Max Goof - Rockin' Teen")
        cases = [([lover], [], [1]), ([lover, self.geese], [], [1, 2]), ([lover, rockin], [], [2, 1]),
                 ([lover], [rockin], [1]), ([lover, lover], [], [2, 2])]
        for own, opposing, lore in cases:
            with self.subTest(own=self.labels(own), opposing=self.labels(opposing)):
                s = self.scenario(boards=[own, opposing])
                self.assertEqual([self.e.stat(b, 'lore', s) for b in s.players[0].board], lore)
        s = self.settle(self.take(self.scenario(boards=[[lover, rockin], []]), kind='quest', source=1))
        self.assertEqual(s.players[0].lore, 2)

    def _rebellious(self, ink, discard):
        s = self.scenario(hands=[[self.c('Max Goof - Rebellious Teen')], []], ink=(ink, 0), discards=[discard, []])
        s = self.play(s, 'Max Goof - Rebellious Teen')
        return self.take(s, kind='resolve')

    def test_max_goof_rebellious_teen_personal_soundtrack_pay_1_returns_a_song_cost_3_or_less(self):
        """6.1.5 '[A] to [B]': paying 1 ink is the cost; only song cards with cost 3 or less qualify."""
        strike, akood = self.c('Strike a Good Match'), self.c('Akood et Emuti')      # songs, cost 2 and 3
        king, chomp = self.c('Be King Undisputed'), self.c('Chomp!')                # cost 4 song, cost 1 non-song
        s = self.take(self._rebellious(4, [strike, akood, king, chomp]), kind='vm_pay', accept=True)
        self.assertEqual(s.players[0].ready_ink, 0)
        offered = sorted(self.label(s.players[0].discard[a['index']]) for a in self.actions(s, 'vm_recover'))
        self.assertEqual(offered, ['Akood et Emuti', 'Strike a Good Match'])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_recover'
                                  and self.label(s.players[0].discard[a['index']]) == 'Akood et Emuti'))
        self.assertEqual(self.labels(s.players[0].hand), ['Akood et Emuti'])
        # 6.1.5.1 / 6.1.2: [A] is paid as the effect resolves; [B] then does as much as it can (here nothing).
        nothing = self.settle(self.take(self._rebellious(4, [king, chomp]), kind='vm_pay', accept=True))
        self.assertEqual((nothing.players[0].ready_ink, nothing.players[0].hand), (0, []))

    def test_max_goof_rebellious_teen_personal_soundtrack_decline_or_unaffordable_does_nothing(self):
        """6.1.4: a declined 'may' does nothing; 6.1.4.1: an unpayable cost is treated as declining."""
        strike = self.c('Strike a Good Match')
        s = self.settle(self.take(self._rebellious(4, [strike]), kind='vm_pay', accept=False))
        self.assertEqual((s.players[0].ready_ink, s.players[0].hand, self.labels(s.players[0].discard)),
                         (1, [], ['Strike a Good Match']))
        s = self._rebellious(3, [strike])  # all 3 ink went to Max himself
        self.assertEqual(self.actions(s), [{'kind': 'vm_pay', 'accept': False}])
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].discard), ['Strike a Good Match'])

    def test_max_goof_rockin_teen_cannot_move_to_locations(self):
        """I JUST WANNA STAY HOME: a restriction on moving (1.2.2); he can still sing (Singer 5)."""
        rockin = self.c("Max Goof - Rockin' Teen")
        s = self.scenario(hands=[[self.c('Strike a Good Match')], []], boards=[[self.cove, rockin, self.geese], []], ink=(5, 0))
        self.assertEqual(self.actions(s, 'move'), [{'kind': 'move', 'source': 3, 'target': 1}])
        self.assertIn(2, [a['source'] for a in self.actions(s, 'sing')])


class Maximus(AuditBase):
    def test_maximus_no_escape_challenger_2_and_ready_challenges_only_after_you_discarded_this_turn(self):
        """6.1.16.2 'If [condition], [effect]'; 'you discarded' (an opponent's discard doesn't count); this turn."""
        maximus, strike, chill = self.c('Maximus - Relentless Stallion'), self.c('Strike a Good Match'), self.c('Sudden Chill')
        s = self.scenario(hands=[[strike, chill, self.geese], [self.geese]], boards=[[maximus], [self.abuelita]], ink=(4, 0))
        self.assertEqual((self.kw(s, 0, 'Maximus - Relentless Stallion'), self.actions(s, 'challenge')), ({}, []))
        opponent_discarded = self.settle(self.play(s, 'Sudden Chill'))
        self.assertEqual(self.labels(opponent_discarded.players[1].discard), ['Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(self.kw(opponent_discarded, 0, 'Maximus - Relentless Stallion'), {})
        s = self.settle(self.play(s, 'Strike a Good Match'))  # draw 2, then you choose and discard a card
        self.assertEqual(self.kw(s, 0, 'Maximus - Relentless Stallion'), {'Challenger': 2})
        self.assertEqual(self.actions(s, 'challenge'), [{'kind': 'challenge', 'source': 1, 'target': 2}])
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(self.labels(s.players[1].discard), ['Abuelita - Loving Grandmother'])  # 4 + 2 >= 3
        s = self.end_turn(self.end_turn(s))
        self.assertEqual((self.kw(s, 0, 'Maximus - Relentless Stallion'), self.actions(s, 'challenge')), ({}, []))


class MedallionWeights(AuditBase):
    def _activated(self, target):
        weights = self.c('Medallion Weights')
        s = self.scenario(boards=[[weights, self.geese, self.abuelita],
                                  [self.exerted(self.geese), self.prince_ali, self.exerted(self.abuelita), self.cove]], ink=(2, 0))
        s = self.take(s, kind='activate')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [2, 3, 4, 6], 'any character; Ward and location excluded')
        return self.settle(self.take(s, target=target))

    def test_medallion_weights_plus2_strength_and_may_draw_when_that_character_challenges_a_character(self):
        """6.2.7.1 floating trigger bound to the chosen character; 'you may' (6.1.4); 'another character' only."""
        s = self._activated(2)
        self.assertFalse(self.board(s, 0, 'Medallion Weights').ready)
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertEqual([self.e.stat(b, 'strength', s) for b in s.players[0].board[1:]], [4, 3])
        challenged = self.take(s, kind='challenge', source=2, target=4)
        self.assertEqual(len(challenged.bag), 1)
        self.assertEqual(len(self.settle(challenged, self.accept).players[0].hand), 1)
        self.assertEqual(len(self.settle(challenged, self.decline).players[0].hand), 0)
        self.assertEqual(len(self.take(s, kind='challenge', source=2, target=7).bag), 0, 'a location is not a character')
        self.assertEqual(len(self.take(s, kind='challenge', source=3, target=4).bag), 0, 'only the chosen character')

    def test_medallion_weights_needs_exert_and_2_ink_and_lasts_this_turn(self):
        """1.5.3 / 4.4.3.4: the ink is paid in full (ink drops count); 6.1.13.4: ends at end of turn."""
        weights = self.c('Medallion Weights')
        self.assertEqual(self.actions(self.scenario(boards=[[weights, self.geese], []], ink=(1, 0)), 'activate'), [])
        s = self.scenario(boards=[[weights, self.geese], [self.geese]], ink=(2, 2))
        s = self.settle(self.take(s, kind='activate'))
        self.assertEqual(self.actions(s, 'activate'), [], 'exerted')
        s = self.end_turn(s)
        self.assertEqual((self.stat(s, 0, 'Abigail & Amelia - Gossiping Geese', 'strength'), s.floating), (2, []))


class Meeko(AuditBase):
    def test_meeko_skittish_scrounger_bottomless_pit_discard_a_card_or_banish_him(self):
        """6.1.5.2 '[A] or [B]': the player chooses; with an empty hand [B] must be chosen."""
        meeko = self.c('Meeko - Skittish Scrounger')
        s = self.scenario(hands=[[self.geese], []], boards=[[meeko], []])
        s = self.take(s, kind='quest')
        self.assertEqual(s.players[0].lore, 2)
        s = self.take(self.take(s, kind='end'), kind='resolve')
        self.assertEqual([a['kind'] for a in self.actions(s)], ['vm_choice_discard', 'vm_choice_banish'])
        discarded = self.settle(self.take(s, kind='vm_choice_discard'))
        self.assertEqual((self.labels(discarded.players[0].discard), self.board_labels(discarded, 0)),
                         (['Abigail & Amelia - Gossiping Geese'], ['Meeko - Skittish Scrounger']))
        banished = self.settle(self.take(s, kind='vm_choice_banish'))
        self.assertEqual((self.labels(banished.players[0].discard), self.board_labels(banished, 0)), (['Meeko - Skittish Scrounger'], []))
        s = self.take(self.take(self.scenario(boards=[[self.exerted(meeko)], []]), kind='end'), kind='resolve')
        self.assertEqual(self.actions(s), [{'kind': 'vm_choice_banish'}])

    def test_meeko_skittish_scrounger_only_if_exerted_and_only_at_the_end_of_your_turn(self):
        """6.2.4: the 'if' is checked on resolution (ready Meeko: no effect); 'your turn' only; two copies each resolve."""
        meeko = self.c('Meeko - Skittish Scrounger')
        s = self.take(self.scenario(hands=[[self.geese], []], boards=[[meeko], []]), kind='end')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.settle(s)
        self.assertEqual((len(s.players[0].hand), self.board_labels(s, 0)), (1, ['Meeko - Skittish Scrounger']))
        s = self.take(self.scenario(hands=[[], [self.geese]], boards=[[self.exerted(meeko)], []], active=1), kind='end')
        self.assertEqual((s.bag, self.board_labels(s, 0)), ([], ['Meeko - Skittish Scrounger']))
        s = self.take(self.scenario(hands=[[self.geese], []], boards=[[self.exerted(meeko), self.exerted(meeko)], []]), kind='end')
        self.assertEqual(len(s.bag), 2)
        s = self.settle(s)  # the first discards the only card, so the second must banish its Meeko
        self.assertEqual((self.board_labels(s, 0), sorted(self.labels(s.players[0].discard))),
                         (['Meeko - Skittish Scrounger'], ['Abigail & Amelia - Gossiping Geese', 'Meeko - Skittish Scrounger']))


class Megara(AuditBase):
    def test_megara_pulling_the_strings_wonder_boy_chosen_character_plus2_strength_this_turn(self):
        """'chosen character': any non-Ward character including herself (6.1.6, 8.15.1); 6.1.13.4 this turn."""
        megara = self.c('Megara - Pulling the Strings')
        s = self.scenario(hands=[[megara], []], boards=[[self.geese], [self.geese, self.prince_ali]], ink=(2, 0))
        s = self.play(s, 'Megara - Pulling the Strings')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 4])
        opposing = self.settle(self.take(s, target=2))
        self.assertEqual(self.e.stat(opposing.players[1].board[0], 'strength', opposing), 4)
        s = self.settle(self.take(s, target=4))
        self.assertEqual(self.stat(s, 0, 'Megara - Pulling the Strings', 'strength'), 4)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 0, 'Megara - Pulling the Strings', 'strength'), 2)

    def test_megara_secret_keeper_ill_be_fine_with_a_card_under_her(self):
        """Boost 1 (8.4.1) puts a card under her; while one is under her: +1 lore and the granted
        'Whenever this character is challenged, each opponent chooses and discards a card'."""
        keeper = self.c('Megara - Secret Keeper')
        s = self.scenario(hands=[[], [self.geese]], boards=[[self.exerted(keeper)], [self.callaghan]], active=1)
        s = self.take(s, kind='challenge')
        self.assertEqual(s.bag, [], 'no card under her: no granted trigger')
        s = self.scenario(hands=[[], [self.geese, self.abuelita]], boards=[[self.exerted(keeper)], [self.callaghan]], ink=(1, 0))
        self.assertEqual(self.stat(s, 0, 'Megara - Secret Keeper', 'lore'), 1)
        s = self.settle(self.take(s, kind='boost'))
        self.assertEqual((len(self.board(s, 0, 'Megara - Secret Keeper').under), s.players[0].ready_ink), (1, 0))
        self.assertEqual(self.stat(s, 0, 'Megara - Secret Keeper', 'lore'), 2)
        self.assertEqual(self.actions(s, 'boost'), [], 'once during your turn')
        s = self.take(self.end_turn(s), kind='challenge')
        self.assertEqual(len(s.bag), 1)
        s = self.take(s, kind='resolve')
        self.assertEqual(len(self.actions(s, 'discard_choice')), 3, 'the challenger\'s player chooses from 3 cards')
        s = self.settle(s)
        self.assertEqual(len(s.players[1].hand), 2)
        self.assertEqual(len(s.players[1].discard), 1)


class Megavolt(AuditBase):
    def test_megavolt_force_field_resist_2_only_while_your_hand_is_empty(self):
        """6.1.13.5 'while'; 8.8.1 Resist +2 reduces damage dealt; the opponent's hand doesn't matter."""
        megavolt = self.c('Megavolt - Electrical Menace')
        for hand, keywords, damage in (([], {'Resist': 2}, 1), ([self.geese], {}, 3)):
            with self.subTest(hand=self.labels(hand)):
                s = self.scenario(hands=[hand, [self.geese]], boards=[[self.exerted(megavolt)], [self.abuelita]], active=1)
                self.assertEqual(self.kw(s, 0, 'Megavolt - Electrical Menace'), keywords)
                s = self.settle(self.take(s, kind='challenge'))
                self.assertEqual(self.board(s, 0, 'Megavolt - Electrical Menace').damage, damage)


class MeilinLee(AuditBase):
    def test_meilin_lee_ecstatic_fan_super_stoked_one_ink_drop_once_during_your_turn(self):
        """Playing or singing a song (1.5.5.1) triggers; 6.1.13.2 once per copy; your turn only; no drop for a non-song."""
        fan, faster, strike, chomp = (self.c('Meilin Lee - Ecstatic Fan'), self.c("But I'm Much Faster"),
                                      self.c('Strike a Good Match'), self.c('Chomp!'))
        s = self.scenario(hands=[[strike, faster, chomp], []], boards=[[fan, self.geese], [self.geese]], ink=(5, 0))
        played = self.settle(self.play(s, "But I'm Much Faster"))
        self.assertEqual(played.players[0].ink_drops, 1)
        played = self.settle(self.sing(played, 'Strike a Good Match', 2))
        self.assertEqual(played.players[0].ink_drops, 1, 'once during your turn')
        self.assertEqual(self.settle(self.sing(s, 'Strike a Good Match', 1)).players[0].ink_drops, 1, 'singing is playing')
        self.assertEqual(self.settle(self.play(s, 'Chomp!')).players[0].ink_drops, 0)
        two = self.scenario(hands=[[faster], []], boards=[[fan, fan], [self.geese]], ink=(5, 0))
        self.assertEqual(self.settle(self.play(two, "But I'm Much Faster")).players[0].ink_drops, 2, 'each copy checks itself')
        theirs = self.scenario(hands=[[], [faster]], boards=[[fan], [self.geese]], ink=(0, 5), active=1)
        self.assertEqual(self.settle(self.play(theirs, "But I'm Much Faster")).players[0].ink_drops, 0)

    def test_meilin_lee_lead_vocalist_band_loyalty_sings_only_with_sing_together(self):
        """BAND LOYALTY forbids a normal sing (1.2.2) but not Sing Together (8.12), where Singer 3 counts as 3."""
        vocalist, strike, loco = self.c('Meilin Lee - Lead Vocalist'), self.c('Strike a Good Match'), self.c('Un Poco Loco')
        s = self.scenario(hands=[[strike, loco], []], boards=[[vocalist, self.geese], [self.geese]])
        self.assertEqual(self.actions(s, 'sing'), [{'kind': 'sing', 'index': 0, 'source': 2}])
        s = self.take(s, kind='begin_singing', index=1)
        s = self.take(s, kind='choose_singer', source=1)
        self.assertIn({'kind': 'finish_singing'}, self.actions(s))
        s = self.settle(self.take(s, kind='finish_singing'))
        self.assertEqual(self.labels(s.players[0].discard), ['Un Poco Loco'])

    def test_meilin_lee_losing_control_red_panda_power_look_4_take_red_panda_character_or_song(self):
        """6.1.14 reveal from the 4 looked at; 'may' (taking nothing is legal); the rest go to the bottom in any order."""
        losing, fan, strike, chomp = (self.c('Meilin Lee - Losing Control'), self.c('Meilin Lee - Ecstatic Fan'),
                                      self.c('Strike a Good Match'), self.c('Chomp!'))
        deck = [chomp, fan, self.geese, strike, self.abuelita, self.callaghan]
        s = self.scenario(hands=[[losing], []], decks=[deck, [self.geese] * 3], ink=(3, 0))
        s = self.take(self.play(s, 'Meilin Lee - Losing Control'), kind='resolve')
        self.assertEqual(self.actions(s), [{'kind': 'vm_look_take', 'index': 1}, {'kind': 'vm_look_take', 'index': 3},
                                           {'kind': 'vm_look_finish'}])
        took = self.take(s, kind='vm_look_take', index=1)
        self.assertEqual(len(self.actions(took)), 3, 'the 3 others are ordered onto the bottom')
        took = self.settle(took)
        self.assertEqual(self.labels(took.players[0].hand), ['Meilin Lee - Ecstatic Fan'])
        self.assertEqual(self.labels(took.players[0].deck[:2]), ['Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot'])
        none = self.settle(self.take(s, kind='vm_look_finish'))
        self.assertEqual((none.players[0].hand, len(none.players[0].deck)), ([], 6))
        self.assertEqual(self.labels(none.players[0].deck[:2]), ['Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot'])

    def test_meilin_lee_popular_red_panda_temporary_shift_3_returns_only_her_at_end_of_turn(self):
        """8.10.8.5: Temporary Shift 3 onto a Meilin Lee; at the end of your turn remove all damage and return only
        that card to hand (the card under her stays in play); 8.10.5 the shifted character can sing."""
        red_panda, obedient = self.c('Meilin Lee - Popular Red Panda'), self.c('Meilin Lee - Superficially Obedient')
        s = self.scenario(hands=[[red_panda, self.c('Strike a Good Match')], []],
                          boards=[[self.at(obedient, damage=2), self.geese], [self.geese]], ink=(3, 0))
        self.assertEqual([a['kind'] for a in self.actions(s) if a['kind'] in ('play', 'shift', 'shift_variant')
                          and self.hand_label(s, a) == 'Meilin Lee - Popular Red Panda'],
                         ['shift_variant'], 'cost 6 unaffordable; Temporary Shift costs 3')
        s = self.settle(self.take(s, kind='shift_variant'))
        top = s.players[0].board[0]
        self.assertEqual((self.label(top.card), top.damage, len(top.under), s.players[0].ready_ink), ('Meilin Lee - Popular Red Panda', 2, 1, 0))
        s = self.settle(self.sing(s, 'Strike a Good Match', 1))
        self.assertEqual(s.players[0].lore, 3)
        s = self.end_turn(s)
        self.assertIn('Meilin Lee - Popular Red Panda', self.labels(s.players[0].hand))
        obedient_now = self.board(s, 0, 'Meilin Lee - Superficially Obedient')
        self.assertEqual(obedient_now.damage, 0)

    def test_meilin_lee_popular_red_panda_karaoke_queen_3_lore_once_during_your_turn(self):
        """6.1.13.2: a second song sung by her in the same turn gains nothing; Sing Together counts (8.12.3)."""
        red_panda, great, strike = self.c('Meilin Lee - Popular Red Panda'), self.c("It's Gonna Be Great!"), self.c('Strike a Good Match')
        s = self.scenario(hands=[[great, strike], []], boards=[[red_panda], [self.geese]])
        s = self.sing(s, "It's Gonna Be Great!", 1)
        s = self.settle(self.take(s, target=1))  # the song readies her
        self.assertEqual((s.players[0].lore, s.players[0].board[0].ready), (3, True))
        s = self.settle(self.sing(s, 'Strike a Good Match', 1))
        self.assertEqual(s.players[0].lore, 3)
        together = self.scenario(hands=[[self.c('Un Poco Loco')], []], boards=[[red_panda, self.geese], [self.geese]])
        together = self.take(self.take(together, kind='begin_singing'), kind='choose_singer', source=1)
        together = self.take(together, kind='finish_singing')
        self.assertEqual(len(together.bag), 1)
        together = self.settle(together, lambda o: next((a for a in o if a['kind'] == 'resolve'), o[-1]))
        self.assertEqual(together.players[0].lore, 3)

    def test_meilin_lee_superficially_obedient_newfound_confidence_evasive_until_your_next_turn(self):
        """4.3.4.2 the shift onto her meets the trigger; 6.1.13.3 'until the start of your next turn'; it stays with
        her after the Temporary Shift card returns to hand. A plain play of another Meilin Lee doesn't trigger."""
        red_panda, obedient, fan = (self.c('Meilin Lee - Popular Red Panda'), self.c('Meilin Lee - Superficially Obedient'),
                                    self.c('Meilin Lee - Ecstatic Fan'))
        s = self.scenario(hands=[[red_panda], []], boards=[[obedient], [self.geese]], ink=(3, 0))
        s = self.take(s, kind='shift_variant')
        self.assertEqual(len(s.bag), 1)
        s = self.settle(s)
        self.assertEqual(self.e.keywords(s, s.players[0].board[0]), {'Evasive': 1})
        s = self.settle(self.take(s, kind='end'))
        self.assertEqual(self.kw(s, 0, 'Meilin Lee - Superficially Obedient'), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Meilin Lee - Superficially Obedient'), {})
        plain = self.play(self.scenario(hands=[[fan], []], boards=[[obedient], []], ink=(3, 0)), 'Meilin Lee - Ecstatic Fan')
        self.assertEqual(plain.bag, [])


class Merida(AuditBase):
    def test_merida_formidable_archer_full_quiver_may_return_three_arrows(self):
        """'may return an action card named Three Arrows from your discard' (5.2.6 name match); optional."""
        archer, arrows, cannons = self.c('Merida - Formidable Archer'), self.c('Three Arrows'), self.c('Fire the Cannons!')
        s = self.play(self.scenario(hands=[[archer], []], ink=(5, 0), discards=[[arrows, cannons], []]), 'Merida - Formidable Archer')
        s2 = self.take(s, kind='resolve', target=None)
        self.assertEqual(self.actions(s2), [{'kind': 'vm_recover', 'index': 0}], 'only Three Arrows')
        s2 = self.settle(s2)
        self.assertEqual((self.labels(s2.players[0].hand), self.labels(s2.players[0].discard)), (['Three Arrows'], ['Fire the Cannons!']))
        declined = self.settle(s, self.decline)
        self.assertEqual(declined.players[0].hand, [])

    def test_merida_formidable_archer_steady_aim_2_more_damage_only_when_your_action_damages_an_opponent(self):
        """'one of your actions deals damage to an opposing character': not your own character, not an item,
        not a challenge, not an opponent's action."""
        archer, cannons, bow = self.c('Merida - Formidable Archer'), self.c('Fire the Cannons!'), self.c("Merida's Bow")
        s = self.scenario(hands=[[cannons, bow], [cannons]], boards=[[archer, self.callaghan], [self.callaghan, self.exerted(self.abuelita)]], ink=(3, 1))
        fired = self.play(s, 'Fire the Cannons!')
        opposing = self.take(fired, kind='resolve_action', target=3)
        self.assertEqual(len(opposing.bag), 1)
        self.assertEqual(self.settle(opposing).players[1].board[0].damage, 4)
        own = self.settle(self.take(fired, kind='resolve_action', target=2))
        self.assertEqual(own.players[0].board[1].damage, 2)
        item = self.settle(self.take(self.play(s, "Merida's Bow"), kind='resolve', target=3))
        self.assertEqual(item.players[1].board[0].damage, 1)
        challenge = self.settle(self.take(s, kind='challenge', source=2, target=4))
        self.assertEqual((self.board_labels(challenge, 1), challenge.players[0].board[1].damage),
                         (['Abigail Callaghan - Seasoned Test Pilot'], 3))
        theirs = self.scenario(hands=[[], [cannons]], boards=[[archer, self.callaghan], [self.callaghan]], ink=(0, 1), active=1)
        theirs = self.settle(self.take(self.play(theirs, 'Fire the Cannons!'), kind='resolve_action', target=2))
        self.assertEqual(theirs.players[0].board[1].damage, 2)

    def test_merida_formidable_archer_steady_aim_triggers_for_each_damaged_opposing_character(self):
        """Three Arrows: 2 damage to one chosen character, then may 1 to another; each damaged opponent triggers."""
        archer, arrows = self.c('Merida - Formidable Archer'), self.c('Three Arrows')
        s = self.scenario(hands=[[arrows], []], boards=[[archer], [self.callaghan, self.at(self.c('Mayor Winddancer - Actor-Turned-Politician'))]], ink=(3, 0))
        s = self.take(self.play(s, 'Three Arrows'), kind='resolve_action', target=2)
        s = self.settle(s, lambda o: next((a for a in o if a.get('target') == 3), self.accept(o)))
        self.assertEqual([b.damage for b in s.players[1].board], [4, 3])

    def test_merida_gifted_archer_fierce_protection_while_exerted_may_deal_1_to_the_challenger(self):
        """6.1.13.6 'while' + 'whenever': only while she is exerted; any opposing challenge (character or location);
        'you may' (6.1.4)."""
        archer, haven = self.c('Merida - Gifted Archer'), self.cove
        s = self.scenario(boards=[[self.exerted(archer), self.exerted(self.abuelita), haven], [self.callaghan, self.geese]], active=1)
        challenged = self.take(s, kind='challenge', source=4, target=2)
        self.assertEqual(len(challenged.bag), 1)
        self.assertEqual(self.settle(challenged, self.accept).players[1].board[0].damage, 4)
        self.assertEqual(self.settle(challenged, self.decline).players[1].board[0].damage, 3)
        location = self.settle(self.take(s, kind='challenge', source=5, target=3), self.accept)
        self.assertEqual(location.players[1].board[1].damage, 1)
        ready = self.scenario(boards=[[archer, self.exerted(self.abuelita)], [self.callaghan]], active=1)
        self.assertEqual(self.take(ready, kind='challenge', target=2).bag, [])

    def test_merida_gifted_archer_shift_3_onto_a_merida(self):
        """8.10.1 Shift 3: with only 3 ink she can be played only by shifting onto a character named Merida."""
        archer, daughter = self.c('Merida - Gifted Archer'), self.c('Merida - Defiant Daughter')
        s = self.scenario(hands=[[archer], []], boards=[[daughter], []], ink=(3, 0))
        self.assertEqual([a['kind'] for a in self.actions(s) if a['kind'] in ('play', 'shift')], ['shift'])
        s = self.settle(self.take(s, kind='shift'))
        self.assertEqual((self.board_labels(s, 0), s.players[0].ready_ink), (['Merida - Gifted Archer'], 0))

    def test_merida_wisp_conjurer_focused_energy_may_enter_exerted_to_draw(self):
        """6.7.9: the entry choice is made as she is played; the draw is the reward for entering exerted."""
        wisp = self.c('Merida - Wisp Conjurer')
        s = self.scenario(hands=[[wisp], []], ink=(4, 0))
        self.assertEqual(self.plays(s, 'Merida - Wisp Conjurer'), [{'kind': 'play', 'index': 0, 'exerted': False},
                                                                  {'kind': 'play', 'index': 0, 'exerted': True}])
        exerted = self.settle(self.play(s, 'Merida - Wisp Conjurer', exerted=True))
        self.assertEqual((len(exerted.players[0].hand), exerted.players[0].board[0].ready), (1, False))
        ready = self.settle(self.play(s, 'Merida - Wisp Conjurer', exerted=False))
        self.assertEqual((ready.players[0].hand, ready.players[0].board[0].ready), ([], True))

    def test_merida_wisp_conjurer_beckon_may_draw_when_another_of_your_characters_enters_exerted(self):
        """'another character of yours enters play exerted': Bodyguard entry (8.3.2), a second Wisp entering
        exerted, a shift onto an exerted Merida (8.10.2); a ready entry does nothing; 'you may'."""
        wisp, mchorn = self.c('Merida - Wisp Conjurer'), self.c('McHorn - Ice-Cold Officer')
        s = self.scenario(hands=[[mchorn], []], boards=[[wisp], []], ink=(9, 0))
        entered = self.play(s, 'McHorn - Ice-Cold Officer', exerted=True)
        self.assertEqual(len(entered.bag), 1)
        self.assertEqual(len(self.settle(entered, self.accept).players[0].hand), 1)
        self.assertEqual(len(self.settle(entered, self.decline).players[0].hand), 0)
        self.assertEqual(self.play(s, 'McHorn - Ice-Cold Officer', exerted=False).bag, [])
        second = self.play(self.scenario(hands=[[wisp], []], boards=[[wisp], []], ink=(4, 0)), 'Merida - Wisp Conjurer', exerted=True)
        self.assertEqual((len(second.players[0].hand), len(second.bag)), (1, 1), 'own reward drawn, first Wisp triggers')
        self.assertEqual(len(self.settle(second, self.accept).players[0].hand), 2)
        shifted = self.scenario(hands=[[self.c('Merida - Gifted Archer')], []],
                                boards=[[wisp, self.exerted(self.c('Merida - Defiant Daughter'))], []], ink=(3, 0))
        shifted = self.take(shifted, kind='shift', source=2)
        self.assertEqual(len(shifted.bag), 1)
        self.assertEqual(len(self.settle(shifted, self.accept).players[0].hand), 1)

    def test_meridas_bow_easy_shot_and_final_arrow(self):
        """EASY SHOT: 1 damage to a chosen non-Ward character. FINAL ARROW: 1 ink + banishing the item are the
        cost (1.5.3), usable the turn it is played (6.3.1.2), then 1 damage to a chosen character."""
        bow = self.c("Merida's Bow")
        s = self.scenario(hands=[[bow], []], boards=[[self.geese], [self.callaghan, self.prince_ali]], ink=(2, 0))
        s = self.play(s, "Merida's Bow")
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2])
        s = self.settle(self.take(s, target=2))
        self.assertEqual(s.players[1].board[0].damage, 1)
        self.assertEqual(self.actions(s, 'activate'), [], 'no ink left for FINAL ARROW')
        s = self.scenario(hands=[[bow], []], boards=[[self.geese], [self.callaghan, self.prince_ali]], ink=(3, 0))
        s = self.settle(self.take(self.play(s, "Merida's Bow"), target=2))
        s = self.take(s, kind='activate')
        self.assertEqual((self.board_labels(s, 0), self.labels(s.players[0].discard), s.players[0].ready_ink),
                         (['Abigail & Amelia - Gossiping Geese'], ["Merida's Bow"], 0))
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2])
        s = self.settle(self.take(s, target=2))
        self.assertEqual(s.players[1].board[0].damage, 2)


class Merlin(AuditBase):
    def test_merlin_bauble_expert_raw_material_drop_only_with_your_arthur(self):
        """6.2.4 secondary 'if' condition; 'you have a character named Arthur' (your own, 5.2.6)."""
        expert, arthur = self.c('Merlin - Bauble Expert'), self.c('Arthur - Novice Blacksmith')
        for own, opposing, drops in (([arthur], [], 1), ([], [arthur], 0), ([self.geese], [], 0)):
            with self.subTest(own=self.labels(own), opposing=self.labels(opposing)):
                s = self.scenario(hands=[[expert], []], boards=[own, opposing], ink=(3, 0))
                s = self.settle(self.play(s, 'Merlin - Bauble Expert'))
                self.assertEqual(s.players[0].ink_drops, drops)

    def test_merlin_completing_his_research_boost_2_then_draw_2_if_banished_in_a_challenge(self):
        """Boost 2 (8.4.1, paid in full); LEGACY OF LEARNING: only a challenge banish, only with a card under him
        (6.7.7 last-known), as attacker or defender."""
        research, smash = self.c('Merlin - Completing His Research'), self.c('Smash')
        self.assertEqual(self.actions(self.scenario(boards=[[research], []], ink=(1, 0)), 'boost'), [])
        s = self.scenario(boards=[[research], [self.callaghan]], ink=(2, 2))
        s = self.settle(self.take(s, kind='boost'))
        self.assertEqual((len(s.players[0].board[0].under), s.players[0].ready_ink, self.actions(s, 'boost')), (1, 0, []))
        s = self.end_turn(self.settle(self.take(s, kind='quest')))
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(len(s.players[0].hand), 2)
        self.assertEqual(sorted(self.labels(s.players[0].discard)), ['Abigail & Amelia - Gossiping Geese', 'Merlin - Completing His Research'])
        bare = self.settle(self.take(self.scenario(boards=[[self.exerted(research)], [self.callaghan]], active=1), kind='challenge'))
        self.assertEqual(bare.players[0].hand, [])
        attacker = self.scenario(boards=[[self.at(research, under=[{'card': self.geese}])], [self.exerted(self.callaghan)]])
        self.assertEqual(len(self.settle(self.take(attacker, kind='challenge')).players[0].hand), 2)
        action = self.scenario(hands=[[], [smash]], boards=[[self.at(research, under=[{'card': self.geese}])], [self.geese]], ink=(0, 3), active=1)
        action = self.settle(self.take(self.play(action, 'Smash'), kind='resolve_action', target=1))
        self.assertEqual((self.board_labels(action, 0), action.players[0].hand), ([], []))

    def test_merlin_envisioning_the_future_minor_trickery_may_draw_the_bottom_card(self):
        """'you may draw a card from the bottom of your deck' (6.1.4); an empty deck draws nothing (1.8.1.2 only at turn end)."""
        future = self.c('Merlin - Envisioning the Future')
        s = self.play(self.scenario(hands=[[future], []], decks=[[self.geese, self.geese, self.abuelita], [self.geese]], ink=(4, 0)),
                      'Merlin - Envisioning the Future')
        drew = self.settle(s, self.accept)
        self.assertEqual((self.labels(drew.players[0].hand), len(drew.players[0].deck)), (['Abuelita - Loving Grandmother'], 2))
        declined = self.settle(s, self.decline)
        self.assertEqual((declined.players[0].hand, len(declined.players[0].deck)), ([], 3))
        empty = self.play(self.scenario(hands=[[future], []], decks=[[], [self.geese]], ink=(4, 0)), 'Merlin - Envisioning the Future')
        empty = self.settle(empty, self.accept)
        self.assertEqual((empty.players[0].hand, empty.winner), ([], None))

    def test_merlin_envisioning_the_future_age_of_inconvenience_card_goes_to_the_bottom_of_the_deck(self):
        """'When this character is banished, put this card from your discard on the bottom of your deck': any banish."""
        future, smash = self.c('Merlin - Envisioning the Future'), self.c('Smash')
        s = self.scenario(boards=[[self.exerted(future)], [self.callaghan]], decks=[[self.geese, self.abuelita], [self.geese]], active=1)
        s = self.take(s, kind='challenge')
        self.assertEqual(len(s.bag), 1)
        s = self.settle(s)
        self.assertEqual((s.players[0].discard, self.labels(s.players[0].deck)[-1]), ([], 'Merlin - Envisioning the Future'))
        s = self.scenario(hands=[[], [smash]], boards=[[self.at(future, damage=1)], [self.geese]],
                          decks=[[self.geese, self.abuelita], [self.geese]], ink=(0, 3), active=1)
        s = self.settle(self.take(self.play(s, 'Smash'), kind='resolve_action', target=1))
        self.assertEqual((s.players[0].discard, self.labels(s.players[0].deck)[-1]), ([], 'Merlin - Envisioning the Future'))

    def test_merlin_ink_drop_tinkerer_one_drop_or_two_if_shifted(self):
        """WHAT A DISCOVERY! (6.5.6 self-replacement 'instead'); Shift 5 onto a Merlin (8.10.1)."""
        tinkerer, expert = self.c('Merlin - Ink Drop Tinkerer'), self.c('Merlin - Bauble Expert')
        s = self.scenario(hands=[[tinkerer], []], boards=[[expert], []], ink=(7, 0))
        normal = self.settle(self.play(s, 'Merlin - Ink Drop Tinkerer'))
        self.assertEqual((normal.players[0].ink_drops, normal.players[0].ready_ink), (1, 0))
        shifted = self.settle(self.take(s, kind='shift'))
        self.assertEqual((shifted.players[0].ink_drops, shifted.players[0].ready_ink), (2, 2))

    def test_merlin_profoundly_curious_drop_when_played_and_draw_when_questing(self):
        """UNTAPPED POTENTIAL: 1 ink drop (1.13.1.2); THRILLING DISCOVERY: 'Whenever this character quests, draw a card'."""
        curious = self.c('Merlin - Profoundly Curious')
        s = self.settle(self.play(self.scenario(hands=[[curious], []], ink=(4, 0)), 'Merlin - Profoundly Curious'))
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.take(self.scenario(boards=[[curious], []], decks=[[self.abuelita, self.geese], [self.geese]]), kind='quest')
        self.assertEqual(len(s.bag), 1)
        s = self.settle(s)
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].lore), (['Abuelita - Loving Grandmother'], 2))

    def test_merlins_shop_and_smithy_open_for_business_once_during_your_turn_per_location(self):
        """Move cost 2 paid in full (4.7.3.4); 'Once during your turn' (6.1.13.2), each copy independently."""
        shop = self.c("Merlin's Shop and Smithy - Magical Market")
        deck = [self.callaghan, self.abuelita, self.geese, self.geese]
        self.assertEqual(self.actions(self.scenario(boards=[[shop, self.geese], []], ink=(1, 0)), 'move'), [])
        s = self.scenario(boards=[[shop, self.geese, self.abuelita], []], ink=(4, 0), decks=[deck, [self.geese] * 4])
        s = self.take(s, kind='move', source=2)
        self.assertEqual((len(s.bag), s.players[0].ready_ink), (1, 2))
        s = self.settle(s)
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].lore), (['Abigail Callaghan - Seasoned Test Pilot'], 1))
        s = self.settle(self.take(s, kind='move', source=3))
        self.assertEqual((len(s.players[0].hand), s.players[0].lore), (1, 1))
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.players[0].lore, 1, 'the location has 0 lore')
        two = self.scenario(boards=[[shop, shop, self.geese, self.abuelita], []], ink=(4, 0), decks=[deck, [self.geese] * 4])
        two = self.settle(self.take(two, kind='move', source=3, target=1))
        two = self.settle(self.take(two, kind='move', source=4, target=2))
        self.assertEqual((len(two.players[0].hand), two.players[0].lore), (2, 2))

    def test_merlins_wand_magic_touch_reveal_two_same_name_next_card_with_that_name_costs_1_less(self):
        """5.2.6: 'same name' ignores the version; the reveal pair is part of the cost (1.5.3); only the next card with
        that name this turn (4.3.6); it ends at end of turn."""
        wand, expert, curious = self.c("Merlin's Wand"), self.c('Merlin - Bauble Expert'), self.c('Merlin - Profoundly Curious')
        cost = lambda s, cid: self.e.play_cost(s, self.e.cards[cid])
        self.assertEqual(self.actions(self.scenario(hands=[[expert, self.abuelita], []], boards=[[wand], []], ink=(6, 0)), 'activate'), [])
        s = self.scenario(hands=[[expert, curious, self.geese], []], boards=[[wand], []], ink=(9, 0))
        options = self.actions(s, 'activate')
        self.assertEqual([x['name'] for a in options for x in a['extra_costs']], ['Merlin'])
        s = self.settle(self.take(s, kind='activate'))
        self.assertFalse(self.board(s, 0, "Merlin's Wand").ready)
        self.assertEqual(len(s.players[0].hand), 3, 'revealed cards stay in hand')
        self.assertEqual((cost(s, expert), cost(s, curious), cost(s, self.geese)), (2, 3, 2))
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(cost(s, expert), 2, 'another name does not use it up')
        s = self.settle(self.play(s, 'Merlin - Bauble Expert'))
        self.assertEqual((s.players[0].ready_ink, cost(s, curious)), (5, 4))
        later = self.scenario(hands=[[expert, curious], []], boards=[[wand], []], ink=(9, 9))
        later = self.end_turn(self.end_turn(self.settle(self.take(later, kind='activate'))))
        self.assertEqual((cost(later, expert), cost(later, curious)), (3, 4))


class MetamorphosisAndDuo(AuditBase):
    def test_metamorphosis_shifts_a_character_from_your_discard_for_free(self):
        """6.1.7 'for free'; only a shift is offered (no normal play); WHAT A DISCOVERY! sees the shift (2 drops)."""
        metamorphosis, tinkerer, curious = self.c('Metamorphosis'), self.c('Merlin - Ink Drop Tinkerer'), self.c('Merlin - Profoundly Curious')
        expert, archer = self.c('Merlin - Bauble Expert'), self.c('Merida - Gifted Archer')
        s = self.scenario(hands=[[metamorphosis], []], boards=[[curious], []], ink=(3, 0), discards=[[tinkerer, expert, archer, self.geese], []])
        s = self.take(self.play(s, 'Metamorphosis'), kind='resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'vm_playrule', 'index': 0, 'method': 'shift', 'source': 1, 'exerted': False}])
        s = self.settle(self.take(s, kind='vm_playrule'))
        top = s.players[0].board[0]
        self.assertEqual((self.label(top.card), len(top.under), s.players[0].ready_ink, s.players[0].ink_drops),
                         ('Merlin - Ink Drop Tinkerer', 1, 0, 2))
        nothing = self.scenario(hands=[[metamorphosis], []], boards=[[self.geese], []], ink=(3, 0), discards=[[tinkerer], []])
        nothing = self.settle(self.play(nothing, 'Metamorphosis'))
        self.assertEqual(self.labels(nothing.players[0].discard), ['Merlin - Ink Drop Tinkerer', 'Metamorphosis'])

    def test_mickey_and_minnie_adventuring_duo_duo_shift_0_needs_a_mickey_and_a_minnie(self):
        """8.10.8.3 Duo Shift 0: on top of two characters, one named Mickey Mouse and one named Minnie Mouse."""
        duo, mickey, minnie = (self.c('Mickey Mouse & Minnie Mouse - Adventuring Duo'), self.c('Mickey Mouse - True Friend'),
                               self.c('Minnie Mouse - Curious Adventurer'))
        s = self.scenario(hands=[[duo], []], boards=[[mickey, minnie], []])
        self.assertEqual(sorted(tuple(a['sources']) for a in self.actions(s, 'shift_variant')), [(1, 2), (2, 1)])
        s = self.settle(self.take(s, kind='shift_variant'))
        top = s.players[0].board[0]
        self.assertEqual((self.board_labels(s, 0), len(top.under), top.dry, top.ready),
                         (['Mickey Mouse & Minnie Mouse - Adventuring Duo'], 2, True, True))
        self.assertEqual(self.actions(self.scenario(hands=[[duo], []], boards=[[mickey, mickey], []]), 'shift_variant'), [])
        self.assertEqual([a['kind'] for a in self.actions(self.scenario(hands=[[duo], []], boards=[[mickey], []], ink=(7, 0)))
                          if a['kind'] in ('play', 'shift_variant')], ['play'])

    def test_mickey_and_minnie_adventuring_duo_thinking_of_you_inkwell_exerted_instead_of_banished(self):
        """6.5 replacement 'instead' for any banish; 8.10.7 the cards under go to the same zone; facedown and exerted."""
        duo, mickey, minnie = (self.c('Mickey Mouse & Minnie Mouse - Adventuring Duo'), self.c('Mickey Mouse - True Friend'),
                               self.c('Minnie Mouse - Curious Adventurer'))
        stack = self.at(duo, ready=False, under=[{'card': mickey}, {'card': minnie}])
        s = self.scenario(boards=[[stack], [self.callaghan]], ink=(2, 0), active=1)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual((s.players[0].board, s.players[0].discard), ([], []))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (5, 2))
        s = self.scenario(hands=[[], [self.c('Dragon Fire')]], boards=[[self.at(duo)], [self.geese]], ink=(0, 5), active=1)
        s = self.settle(self.take(self.play(s, 'Dragon Fire'), kind='resolve_action', target=1))
        self.assertEqual((s.players[0].board, s.players[0].discard, len(s.players[0].inkwell), s.players[0].ready_ink), ([], [], 1, 0))


if __name__ == '__main__':
    unittest.main()
