"""Card-by-card rules audit, batch 33 (Translation Collar .. Webby Vanderquack - Knowledge Seeker).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
rules is pinned. Problems and Rust divergences found by this audit are described in
data/audit-notes/33.json and deliberately not pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_33

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
import engine as engine_module
from planner.match import engine_and_cards

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
EXECUTABLE_JSON = LAB / 'engine-rs/data/executable.min.json'
BATCH = BATCHES / '33.txt'


def exerted(card, **extra):
    return {'card': card, 'ready': False, 'dry': True, **extra}


def drying(card, **extra):
    return {'card': card, 'dry': False, **extra}


def damaged(card, damage, **extra):
    return {'card': card, 'damage': damage, 'dry': True, **extra}


def with_under(card, *under, faceup=False, **extra):
    return {'card': card, 'dry': True, 'under': [{'card': u, 'faceup': faceup} for u in under], **extra}


class AuditBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, _ = engine_and_cards()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}

    # ---- fixtures -------------------------------------------------------------------------
    def c(self, label):
        return self.by[label]

    @property
    def geese(self):  # vanilla 2-cost 2/2, lore 2 (deck filler)
        return self.c('Abigail & Amelia - Gossiping Geese')

    @property
    def tyler(self):  # vanilla 1-cost 2/2/1 Storyborn Ally (batch card)
        return self.c('Tyler Nguyen-Baker - 4*Town Fan')

    @property
    def trusty(self):  # vanilla 5-cost 4/7/2 (batch card)
        return self.c('Trusty - Along for the Ride')

    @property
    def virana(self):  # vanilla 5-cost 5/5/2 (batch card)
        return self.c('Virana - Fang Chief')

    @property
    def prince_ali(self):  # Ward, 2-cost 2/2
        return self.c('Aladdin - Prince Ali')

    @property
    def collar(self):  # 2-cost item
        return self.c('Translation Collar')

    @property
    def necklace(self):  # 3-cost item
        return self.c("Ursula's Shell Necklace")

    @property
    def vine_entrance(self):  # 3-cost location, move cost 1
        return self.c('Vine Entrance - Ominous Passageway')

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

    def can_play(self, s, label):
        hand = s.players[s.active].hand
        return any(a['kind'] == 'play' and self.e.cards[hand[a['index']]]['label'] == label for a in self.actions(s))

    def settle(self, s, pick=None):
        """Resolve everything pending, choosing with `pick` (default: the first option)."""
        for _ in range(80):
            if not (s.bag or s.pending or s.selection or s.singing):
                return s
            options = self.actions(s)
            s = self.e.step(s, pick(options) if pick else options[0])
        self.fail('did not settle')

    def labels(self, cards):
        return [self.e.cards[self.e.canonical_card_id(cid)]['label'] for cid in cards]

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

    def target(self, s, seat, label, **extra):
        uid = self.uid_of(s, seat, label)
        return self.step(s, lambda a: a.get('target') == uid and not a.get('skip')
                         and all(a.get(k) == v for k, v in extra.items()))

    def skip(self, s):
        return self.step(s, lambda a: a.get('skip') or (a['kind'] == 'vm_optional' and a['accept'] is False))

    def end_turn(self, s):
        s = self.step(s, lambda a: a['kind'] == 'end')
        return self.settle(s)

    def quest(self, s, label):
        uid = self.uid_of(s, s.active, label)
        return self.take(s, kind='quest', source=uid)

    def challenge(self, s, attacker, defender):
        a_uid, d_uid = self.uid_of(s, s.active, attacker), self.uid_of(s, 1 - s.active, defender)
        return self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == a_uid and a['target'] == d_uid)

    def activate(self, s, label, **extra):
        uid = self.uid_of(s, s.active, label)
        return self.step(s, lambda a: a['kind'] == 'activate' and a['source'] == uid
                         and all(a.get(k) == v for k, v in extra.items()))

    def activations(self, s, label):
        uid = self.uid_of(s, s.active, label)
        return [a for a in self.actions(s) if a['kind'] == 'activate' and a['source'] == uid]

    def stat(self, s, seat, label, name):
        return self.e.stat(self.board(s, seat, label), name, s)

    def kw(self, s, seat, label):
        return self.e.keywords(s, self.board(s, seat, label))


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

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
                self.assertEqual(c['song'], 'Song' in p['subtypes'])
                self.assertEqual(rust[label]['type'], p['type'])
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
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
        expected = {'Trusty - Along for the Ride': {}, 'Tyler Nguyen-Baker - 4*Town Fan': {},
                    'Virana - Fang Chief': {}, 'Ursula - Vanessa': {'Singer': 4},
                    "Violet Parr - At Wits' End": {'Alert': 1}, 'Violet Parr - Force Field Practice': {'Resist': 1},
                    'Violet Sabrewing - Senior Junior Woodchuck': {'Evasive': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual((c['keywords'], c['effects'], c['statics']), (keywords, [], []))

    def test_shift_costs_are_the_printed_numbers(self):
        """8.10.1: Shift N lets you pay N onto a same-named character (numbers only; Shift itself is audited elsewhere)."""
        cases = (('Violet Parr - Super Resilient', "Violet Parr - At Wits' End", 3),
                 ('Webby Vanderquack - Junior Prospector', 'Webby Vanderquack - Knowledge Seeker', 2))
        for card, base, n in cases:
            with self.subTest(card=card):
                short = self.scenario(hands=[[self.c(card)], []], boards=[[self.c(base)], []], ink=(n - 1, 0))
                enough = self.scenario(hands=[[self.c(card)], []], boards=[[self.c(base)], []], ink=(n, 0))
                other = self.scenario(hands=[[self.c(card)], []], boards=[[self.tyler], []], ink=(n, 0))
                self.assertEqual(self.kinds(short, 'shift'), [])
                self.assertEqual(len(self.kinds(enough, 'shift')), 1)
                self.assertEqual(self.kinds(other, 'shift'), [], 'Shift needs a character with the same name')

    def test_ursula_vanessa_singer_4_sings_a_cost_4_song_but_not_a_cost_5_song(self):
        """8.11.1: Singer 4 counts as cost 4 to sing songs (her own ink cost is 2)."""
        vanessa = self.c('Ursula - Vanessa')
        s = self.scenario(hands=[[self.c('Four Dozen Eggs'), self.c('Everyone Knows Juanita')], []], boards=[[vanessa], []])
        sings = {self.e.cards[s.players[0].hand[a['index']]]['label'] for a in self.kinds(s, 'sing')}
        self.assertEqual(sings, {'Four Dozen Eggs'})


# =====================================================================================================
class Items(AuditBase):
    def test_translation_collar_gives_chosen_character_plus_1_lore_and_support_this_turn(self):
        """6.3.1, 1.5.3 (cost paid in full), 6.1.13.4 (this turn), 8.13.1 (Support)."""
        s = self.scenario(boards=[[self.collar, self.tyler, self.trusty], [self.virana]], ink=(1, 0))
        s = self.activate(s, 'Translation Collar')
        self.assertEqual(self.target_labels(s), sorted([self.e.cards[self.tyler]['label'], self.e.cards[self.trusty]['label'],
                                                       self.e.cards[self.virana]['label']]), 'any chosen character')
        s = self.target(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertEqual(self.stat(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan', 'lore'), 2)
        self.assertIn('Support', self.kw(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'))
        self.assertEqual(self.activations(s, 'Translation Collar'), [], 'exerted: cannot be used again')
        s = self.quest(s, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertEqual(s.players[0].lore, 2)
        s = self.target(s, 0, 'Trusty - Along for the Ride')  # Support: add Tyler's 2 strength
        self.assertEqual(self.stat(s, 0, 'Trusty - Along for the Ride', 'strength'), 6)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan', 'lore'), 1)
        self.assertNotIn('Support', self.kw(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'))
        broke = self.scenario(boards=[[self.collar, self.tyler], []], ink=(0, 0))
        self.assertEqual(self.activations(broke, 'Translation Collar'), [], '1 ink must be paid in full')

    def test_upgraded_chem_purse_needs_another_item_and_1_ink_then_takes_an_item_from_the_top_4(self):
        """1.5.3/6.3.1 (all costs paid), 6.1.14.1 (reveal from the looked-at group), 6.1.4 (may)."""
        purse = self.c('Upgraded Chem Purse')
        pod = self.c('Vine Pod')
        deck = [self.tyler, pod, self.tyler, self.collar, self.geese, self.geese]
        alone = self.scenario(boards=[[purse], [self.collar]], ink=(1, 0))
        self.assertEqual(self.activations(alone, 'Upgraded Chem Purse'), [], 'needs one of YOUR other items')
        broke = self.scenario(boards=[[purse, self.collar], []], ink=(0, 0))
        self.assertEqual(self.activations(broke, 'Upgraded Chem Purse'), [], '1 ink must be paid in full')
        s = self.scenario(boards=[[purse, self.collar], []], decks=[deck, [self.geese] * 3], ink=(1, 0))
        s = self.activate(s, 'Upgraded Chem Purse')
        self.assertEqual(self.on_board(s, 0), ['Upgraded Chem Purse'])
        self.assertEqual(self.labels(s.players[0].discard), ['Translation Collar'])
        self.assertFalse([h for h in s.history if h.get('event') == 'chosen'], 'the banish cost is not "chosen"')
        s = self.take(s, kind='resolve_action')
        offered = [self.labels([s.players[0].deck[a['index']]])[0] for a in self.kinds(s, 'vm_look_take')]
        self.assertEqual(sorted(offered), ['Translation Collar', 'Vine Pod'], 'only item cards among the top 4')
        self.assertTrue(self.kinds(s, 'vm_look_finish'), 'taking an item is optional')
        s = self.take(s, kind='vm_look_take', index=1)
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Vine Pod'])
        self.assertEqual(self.labels(s.players[0].deck[:2]), ['Abigail & Amelia - Gossiping Geese'] * 2)
        self.assertEqual(sorted(self.labels(s.players[0].deck[2:])),
                         sorted(['Tyler Nguyen-Baker - 4*Town Fan', 'Tyler Nguyen-Baker - 4*Town Fan', 'Translation Collar']))
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_ursulas_shell_necklace_may_pay_1_to_draw_whenever_you_play_a_song(self):
        """6.2.1, 5.4.4.2 (singing is playing the song), 6.1.4.1 (an unpayable may-cost is declined)."""
        village = self.c("We'll Save Our Village")
        s = self.scenario(hands=[[village], []], boards=[[self.necklace, self.virana], []], ink=(3, 0))
        s = self.play(s, "We'll Save Our Village")
        s = self.take(s, kind='resolve_action')
        s = self.take(s, kind='resolve')
        s = self.take(s, kind='vm_pay', accept=True)
        self.assertEqual((len(s.players[0].hand), s.players[0].ready_ink), (1, 0))
        # Sung with no ink left: the 1 ink can't be paid, so only "decline" is offered.
        s = self.scenario(hands=[[village], []], boards=[[self.necklace, self.virana], []], ink=(0, 0))
        s = self.take(s, kind='sing', source=self.uid_of(s, 0, 'Virana - Fang Chief'))
        s = self.take(s, kind='resolve_action')
        s = self.take(s, kind='resolve')
        self.assertEqual(self.kinds(s, 'vm_pay'), [{'kind': 'vm_pay', 'accept': False}])
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 0)
        # Sung with 1 ink available: may pay it to draw.
        s = self.scenario(hands=[[village], []], boards=[[self.necklace, self.virana], []], ink=(1, 0))
        s = self.take(s, kind='sing', source=self.uid_of(s, 0, 'Virana - Fang Chief'))
        s = self.take(s, kind='resolve_action')
        s = self.take(s, kind='resolve')
        s = self.take(s, kind='vm_pay', accept=True)
        self.assertEqual((len(s.players[0].hand), s.players[0].ready_ink), (1, 0))
        # An opponent's song does not trigger it ("you play").
        s = self.scenario(hands=[[], [village]], boards=[[self.necklace], []], ink=(0, 2))
        s = self.end_turn(s)
        s = self.play(s, "We'll Save Our Village")
        s = self.take(s, kind='resolve_action')
        self.assertEqual((s.bag, s.selection), ([], None))

    def test_vine_pod_enters_exerted_and_regenerate_replays_a_same_named_character_for_free(self):
        """6.7.9 (enters exerted), 6.3.1 (exert + 1 ink), 6.1.7 (for free), 6.7.8 (its triggers wait), 4.3.2 (from hand)."""
        pod = self.c('Vine Pod')
        s = self.scenario(hands=[[pod], []], ink=(4, 0))
        s = self.play(s, 'Vine Pod')
        self.assertFalse(self.board(s, 0, 'Vine Pod').ready)
        self.assertEqual(self.activations(s, 'Vine Pod'), [])
        sea_witch, deceiver, stealer = self.c('Ursula - Sea Witch'), self.c('Ursula - Deceiver'), self.c('Ursula - Voice Stealer')
        s = self.scenario(hands=[[deceiver, self.tyler, stealer], []], boards=[[pod, sea_witch, self.tyler], [self.virana]], ink=(1, 0))
        s = self.activate(s, 'Vine Pod')
        self.assertEqual(self.target_labels(s), ['Tyler Nguyen-Baker - 4*Town Fan', 'Ursula - Sea Witch'], 'chosen character of yours')
        s = self.target(s, 0, 'Ursula - Sea Witch')
        self.assertIn('Ursula - Sea Witch', self.labels(s.players[0].discard))
        s = self.take(s, kind='vm_optional', accept=True)
        offered = sorted(self.labels([s.players[0].hand[a['index']]])[0] for a in self.kinds(s, 'vm_playrule'))
        self.assertEqual(offered, ['Ursula - Deceiver', 'Ursula - Voice Stealer'], 'same name (Ursula), any version')
        s = self.step(s, lambda a: a['kind'] == 'vm_playrule' and self.labels([s.players[0].hand[a['index']]]) == ['Ursula - Deceiver'])
        self.assertIn('Ursula - Deceiver', self.on_board(s, 0))
        self.assertEqual(s.players[0].ready_ink, 0, 'the replay was free')
        self.assertEqual(len(s.bag), 1, "Deceiver's own play trigger waits in the bag")
        broke = self.scenario(boards=[[pod, sea_witch], []], ink=(0, 0))
        self.assertEqual(self.activations(broke, 'Vine Pod'), [], '1 ink must be paid in full')


# =====================================================================================================
class Songs(AuditBase):
    def test_trust_in_me_first_mode_gives_each_opposing_character_minus_1_lore_until_your_next_turn(self):
        """6.1.5.2 (choose one), 6.4.2.2 (applied: only characters in play), 6.1.13.3 (until)."""
        s = self.scenario(hands=[[self.c('Trust In Me')], [self.tyler]], boards=[[self.tyler], [self.virana, self.trusty]], ink=(6, 1))
        s = self.play(s, 'Trust In Me')
        s = self.take(s, kind='resolve_action')
        s = self.take(s, kind='vm_branch', index=0)
        self.assertEqual((self.stat(s, 1, 'Virana - Fang Chief', 'lore'), self.stat(s, 1, 'Trusty - Along for the Ride', 'lore')), (1, 1))
        self.assertEqual(self.stat(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan', 'lore'), 1, 'own characters unaffected')
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 1, 'Virana - Fang Chief', 'lore'), 1, 'still applies on their turn')
        s = self.play(s, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertEqual(self.stat(s, 1, 'Tyler Nguyen-Baker - 4*Town Fan', 'lore'), 1, 'played later: not affected')
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 1, 'Virana - Fang Chief', 'lore'), 2, 'ends at the start of your next turn')

    def test_trust_in_me_second_mode_makes_each_opponent_choose_and_discard_2(self):
        """6.1.5.2 (choose one); the opponent chooses the discards ("each opponent chooses")."""
        s = self.scenario(hands=[[self.c('Trust In Me')], [self.virana, self.trusty, self.tyler]], ink=(6, 0))
        s = self.play(s, 'Trust In Me')
        s = self.take(s, kind='resolve_action')
        s = self.take(s, kind='vm_branch', index=1)
        self.assertEqual(s.selection['player'], 1)
        self.assertTrue(all(len(a['indices']) == 2 for a in self.kinds(s, 'discard_choice')))
        s = self.take(s, kind='discard_choice', indices=[0, 2])
        self.assertEqual(self.labels(s.players[1].hand), ['Trusty - Along for the Ride'])
        self.assertEqual(len(s.players[1].discard), 2)

    def test_un_poco_loco_returns_both_chosen_characters_if_one_costs_3_or_less(self):
        """8.12 (Sing Together 3), 6.1.3 (choose 2 different characters), 6.1.16.2 (if)."""
        song = self.c('Un Poco Loco')
        s = self.scenario(hands=[[song], []], boards=[[self.tyler, self.trusty, self.virana], []], ink=(3, 0))
        s = self.play(s, 'Un Poco Loco')
        s = self.take(s, kind='resolve_action')
        s = self.target(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertNotIn('Tyler Nguyen-Baker - 4*Town Fan', self.target_labels(s), 'the same character is not chosen twice')
        s = self.target(s, 0, 'Trusty - Along for the Ride')
        self.assertEqual(sorted(self.labels(s.players[0].hand)), ['Trusty - Along for the Ride', 'Tyler Nguyen-Baker - 4*Town Fan'])
        self.assertEqual(self.on_board(s, 0), ['Virana - Fang Chief'])
        # Both chosen cost 5: the condition is false and nothing returns.
        s = self.scenario(hands=[[song], []], boards=[[self.tyler, self.trusty, self.virana], []], ink=(3, 0))
        s = self.play(s, 'Un Poco Loco')
        s = self.take(s, kind='resolve_action')
        s = self.target(s, 0, 'Trusty - Along for the Ride')
        s = self.target(s, 0, 'Virana - Fang Chief')
        self.assertEqual(len(s.players[0].hand), 0)
        self.assertEqual(len(s.players[0].board), 3)
        # Sing Together 3: two characters with total cost 3 may exert to sing it.
        s = self.scenario(hands=[[song], []], boards=[[self.tyler, self.c('Violet Parr - Force Field Practice')], []])
        s = self.take(s, kind='begin_singing')
        s = self.take(s, kind='choose_singer', source=self.uid_of(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'))
        self.assertEqual(self.kinds(s, 'finish_singing'), [], 'cost 1 alone is not enough')
        s = self.take(s, kind='choose_singer', source=self.uid_of(s, 0, 'Violet Parr - Force Field Practice'))
        s = self.take(s, kind='finish_singing')
        self.assertEqual(s.players[0].discard, [])
        self.assertTrue(s.pending, 'the song is now resolving')

    def test_under_the_sea_puts_all_opposing_characters_with_2_strength_or_less_on_the_bottom(self):
        """No choice, so Ward does not protect (8.15.2); "2 or less" includes 2; 7.2.3 (owner orders the cards)."""
        song = self.c('Under the Sea')
        tink = self.c('Tinker Bell - Curious Fairy')  # 0 strength
        violet = self.c('Violet Parr - Force Field Practice')  # 3 strength
        s = self.scenario(hands=[[song], []], boards=[[self.tyler], [self.prince_ali, tink, violet, self.trusty]], ink=(8, 0))
        s = self.play(s, 'Under the Sea')
        s = self.take(s, kind='resolve_action')
        self.assertEqual(s.selection['player'], 1, 'the owner of the cards orders them')
        s = self.settle(s)
        self.assertEqual(self.on_board(s, 1), ['Trusty - Along for the Ride', 'Violet Parr - Force Field Practice'])
        self.assertEqual(sorted(self.labels(s.players[1].deck[-2:])), ['Aladdin - Prince Ali', 'Tinker Bell - Curious Fairy'])
        self.assertEqual(self.on_board(s, 0), ['Tyler Nguyen-Baker - 4*Town Fan'], 'your own 2-strength character stays')

    def test_well_save_our_village_gives_your_characters_and_locations_resist_1_until_your_next_turn(self):
        """6.4.2.2 (applied to what is in play), 8.8.1 (Resist), 6.1.13.3 (until the start of your next turn)."""
        village = self.c("We'll Save Our Village")
        s = self.scenario(hands=[[village, self.tyler], [self.c('Smash')]], boards=[[self.virana, self.vine_entrance], [self.tyler]],
                          ink=(3, 3))
        s = self.play(s, "We'll Save Our Village")
        s = self.take(s, kind='resolve_action')
        s = self.play(s, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertEqual(self.kw(s, 0, 'Virana - Fang Chief').get('Resist'), 1)
        self.assertEqual(self.kw(s, 0, 'Vine Entrance - Ominous Passageway').get('Resist'), 1)
        self.assertNotIn('Resist', self.kw(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'), 'played later: not affected')
        self.assertNotIn('Resist', self.kw(s, 1, 'Tyler Nguyen-Baker - 4*Town Fan'), 'opposing characters unaffected')
        s = self.end_turn(s)
        s = self.play(s, 'Smash')  # deal 3 damage to chosen character
        s = self.take(s, kind='resolve_action', target=self.uid_of(s, 0, 'Virana - Fang Chief'))
        self.assertEqual(self.board(s, 0, 'Virana - Fang Chief').damage, 2, 'Resist +1 still applies on their turn')
        s = self.end_turn(s)
        self.assertNotIn('Resist', self.kw(s, 0, 'Virana - Fang Chief'))

    def test_weve_got_a_lot_to_do_puts_chosen_item_or_location_into_its_players_inkwell_exerted(self):
        """Chosen item or location of either player; it goes to ITS player's inkwell, facedown and exerted."""
        song = self.c("We've Got a Lot to Do!")
        s = self.scenario(hands=[[song], []], boards=[[self.tyler, self.collar], [self.necklace, self.vine_entrance, self.virana]], ink=(3, 2))
        s = self.play(s, "We've Got a Lot to Do!")
        self.assertEqual(self.target_labels(s), ['Translation Collar', 'Ursula\'s Shell Necklace', 'Vine Entrance - Ominous Passageway'])
        s = self.target(s, 1, 'Vine Entrance - Ominous Passageway')
        self.assertEqual(self.on_board(s, 1), ['Ursula\'s Shell Necklace', 'Virana - Fang Chief'])
        self.assertEqual((len(s.players[1].inkwell), s.players[1].ready_ink), (3, 2), 'its player gains an exerted ink card')
        self.assertEqual(len(s.players[0].inkwell), 3)


# =====================================================================================================
class Characters(AuditBase):
    def test_tuk_tuk_may_move_himself_and_another_character_to_one_location_and_that_one_gets_plus_2(self):
        """6.1.4 (may), 4.7.3.2 (for free), 6.1.13.4 (+2 strength this turn)."""
        tuk = self.c('Tuk Tuk - Lively Partner')
        s = self.scenario(hands=[[tuk], []], boards=[[self.vine_entrance, self.tyler, self.trusty], []], ink=(3, 0))
        s = self.play(s, 'Tuk Tuk - Lively Partner')
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.target_labels(s), ['Trusty - Along for the Ride', 'Tyler Nguyen-Baker - 4*Town Fan'])
        s = self.target(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan')
        s = self.take(s, kind='vm_move_location')
        here = self.uid_of(s, 0, 'Vine Entrance - Ominous Passageway')
        self.assertEqual(self.board(s, 0, 'Tuk Tuk - Lively Partner').location, here)
        self.assertEqual(self.board(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan').location, here)
        self.assertEqual(self.stat(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan', 'strength'), 4)
        self.assertEqual(self.stat(s, 0, 'Tuk Tuk - Lively Partner', 'strength'), 2)
        self.assertEqual(s.players[0].ready_ink, 0, 'the moves were free')
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan', 'strength'), 2)
        # Declining moves nobody.
        s = self.scenario(hands=[[tuk], []], boards=[[self.vine_entrance, self.tyler], []], ink=(3, 0))
        s = self.play(s, 'Tuk Tuk - Lively Partner')
        s = self.skip(s)
        self.assertTrue(all(b.location is None for b in s.players[0].board))

    def test_tia_victoria_chosen_opposing_character_cannot_ready_at_the_start_of_their_next_turn(self):
        """3.2.1 ready step restriction for one turn; Ward (8.15.1) cannot be chosen."""
        s = self.scenario(hands=[[self.c('Tía Victoria - Disapproving Ancestor')], []],
                          boards=[[], [exerted(self.virana), exerted(self.tyler), exerted(self.prince_ali)]], ink=(6, 0))
        s = self.play(s, 'Tía Victoria - Disapproving Ancestor')
        self.assertEqual(self.target_labels(s), ['Tyler Nguyen-Baker - 4*Town Fan', 'Virana - Fang Chief'])
        s = self.target(s, 1, 'Virana - Fang Chief')
        s = self.end_turn(s)
        self.assertFalse(self.board(s, 1, 'Virana - Fang Chief').ready)
        self.assertTrue(self.board(s, 1, 'Tyler Nguyen-Baker - 4*Town Fan').ready)
        s = self.end_turn(s)
        s = self.end_turn(s)
        self.assertTrue(self.board(s, 1, 'Virana - Fang Chief').ready, 'only their next turn')

    def test_ursula_sea_witch_quest_stops_chosen_opposing_character_readying_next_turn(self):
        """6.2.1 (whenever this character quests); Ward (8.15.1) cannot be chosen."""
        s = self.scenario(boards=[[self.c('Ursula - Sea Witch')], [exerted(self.virana), exerted(self.prince_ali)]])
        s = self.quest(s, 'Ursula - Sea Witch')
        self.assertEqual(self.target_labels(s), ['Virana - Fang Chief'])
        s = self.target(s, 1, 'Virana - Fang Chief')
        s = self.end_turn(s)
        self.assertFalse(self.board(s, 1, 'Virana - Fang Chief').ready)
        self.assertTrue(self.board(s, 1, 'Aladdin - Prince Ali').ready)

    def test_ursula_created_by_the_vine_minus_1_strength_whenever_one_of_your_floodborn_quests(self):
        """6.2.1 (her own quest counts: she is Floodborn), 6.1.13.3 (until the start of your next turn)."""
        ursula, webby = self.c('Ursula - Created by the Vine'), self.c('Webby Vanderquack - Junior Prospector')
        s = self.scenario(boards=[[ursula, webby, self.tyler], [self.virana, self.prince_ali]])
        s = self.quest(s, 'Ursula - Created by the Vine')
        self.assertEqual(self.target_labels(s), ['Virana - Fang Chief'], 'chosen opposing; Ward excluded')
        s = self.target(s, 1, 'Virana - Fang Chief')
        s = self.quest(s, 'Webby Vanderquack - Junior Prospector')
        s = self.target(s, 1, 'Virana - Fang Chief')
        s = self.settle(s)  # Webby's own trigger (condition false)
        self.assertEqual(self.stat(s, 1, 'Virana - Fang Chief', 'strength'), 3)
        s = self.quest(s, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertEqual((s.bag, s.selection), ([], None), 'Tyler is not Floodborn')
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 1, 'Virana - Fang Chief', 'strength'), 3)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 1, 'Virana - Fang Chief', 'strength'), 5)
        # An opposing Floodborn questing does not trigger it.
        s = self.scenario(boards=[[ursula], [webby]])
        s = self.end_turn(s)
        s = self.quest(s, 'Webby Vanderquack - Junior Prospector')
        self.assertFalse(any(e['source'] == self.uid_of(s, 0, 'Ursula - Created by the Vine') for e in s.bag))

    def test_ursula_deal_maker_quite_the_bargain_on_play_and_on_quest(self):
        """6.2.6 (two trigger conditions, one effect), 6.1.6 (another), 6.1.13.4 (this turn)."""
        deal = self.c('Ursula - Deal Maker')
        s = self.scenario(hands=[[deal], []], boards=[[self.tyler], [self.virana]], ink=(3, 0))
        s = self.play(s, 'Ursula - Deal Maker')
        self.assertEqual(self.target_labels(s), ['Tyler Nguyen-Baker - 4*Town Fan', 'Virana - Fang Chief'], 'another character, any player')
        s = self.target(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertEqual(self.stat(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan', 'lore'), 2)
        s = self.scenario(boards=[[deal, self.tyler], [self.virana]])
        s = self.quest(s, 'Ursula - Deal Maker')
        s = self.target(s, 1, 'Virana - Fang Chief')
        self.assertEqual(self.stat(s, 1, 'Virana - Fang Chief', 'lore'), 3)
        s = self.take(s, kind='end')
        s = self.take(s, kind='resolve')  # BY THE WAY (she is exerted)
        s = self.target(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan')
        s = self.settle(s)
        self.assertEqual(self.stat(s, 1, 'Virana - Fang Chief', 'lore'), 2, '+1 lore ended with the turn')

    def test_ursula_deal_maker_by_the_way_inks_chosen_character_of_yours_only_if_she_is_exerted(self):
        """6.2.4 (if checked on resolution), 7.5 (facedown and exerted), mandatory: no "may"."""
        deal = self.c('Ursula - Deal Maker')
        s = self.scenario(boards=[[exerted(deal), self.tyler], [self.virana]], ink=(0, 0))
        s = self.take(s, kind='end')
        s = self.take(s, kind='resolve')
        self.assertEqual(self.target_labels(s), ['Tyler Nguyen-Baker - 4*Town Fan', 'Ursula - Deal Maker'])
        self.assertFalse(any(a.get('skip') for a in self.actions(s)), 'not optional')
        s = self.target(s, 0, 'Ursula - Deal Maker')
        self.assertEqual(self.on_board(s, 0), ['Tyler Nguyen-Baker - 4*Town Fan'])
        self.assertEqual(self.labels(s.players[0].inkwell), ['Ursula - Deal Maker'])
        self.assertEqual(s.players[0].ready_ink, 0, 'it enters the inkwell exerted')
        # Ready at the end of the turn: resolves with no effect.
        s = self.scenario(boards=[[deal, self.tyler], []], ink=(0, 0))
        s = self.take(s, kind='end')
        self.assertEqual(self.kinds(s, 'resolve')[0].get('condition_false'), True)
        s = self.settle(s)
        self.assertEqual(len(s.players[0].board), 2)
        self.assertEqual(len(s.players[0].inkwell), 0)

    def test_ursula_deceiver_opponent_reveals_hand_and_discards_a_song_of_your_choice(self):
        """Choices belong to the ability's player ("of your choice"); only song cards qualify; mandatory."""
        deceiver = self.c('Ursula - Deceiver')
        trust, loco, christmas = self.c('Trust In Me'), self.c('Un Poco Loco'), self.c('Visiting Christmas Past')
        s = self.scenario(hands=[[deceiver], [trust, self.tyler, loco, christmas]], ink=(2, 0))
        s = self.play(s, 'Ursula - Deceiver')
        s = self.take(s, kind='resolve')
        self.assertEqual(s.selection['player'], 0)
        offered = sorted(self.labels([s.players[1].hand[a['index']]])[0] for a in self.kinds(s, 'vm_reveal_hand_discard'))
        self.assertEqual(offered, ['Trust In Me', 'Un Poco Loco'])
        self.assertEqual(len(self.actions(s)), 2, 'no option to discard nothing')
        s = self.take(s, kind='vm_reveal_hand_discard', index=2)
        self.assertEqual(self.labels(s.players[1].discard), ['Un Poco Loco'])
        s = self.scenario(hands=[[deceiver], [self.tyler, christmas]], ink=(2, 0))
        s = self.play(s, 'Ursula - Deceiver')
        s = self.settle(s)
        self.assertEqual(len(s.players[1].hand), 2)

    def test_ursula_voice_stealer_exerts_a_ready_opposing_character_then_may_play_a_song_up_to_its_cost_free(self):
        """"[A]. Then, you may [B]" with B's limit from the exerted character's cost; 6.1.7 (for free); Ward (8.15.1)."""
        stealer = self.c('Ursula - Voice Stealer')
        trust, loco, village = self.c('Trust In Me'), self.c('Un Poco Loco'), self.c("We'll Save Our Village")
        s = self.scenario(hands=[[stealer, trust, loco, village], []],
                          boards=[[], [self.virana, exerted(self.trusty), self.prince_ali]], ink=(5, 0))
        s = self.play(s, 'Ursula - Voice Stealer')
        self.assertEqual(self.target_labels(s), ['Virana - Fang Chief'], 'ready, opposing, not Ward')
        s = self.target(s, 1, 'Virana - Fang Chief')
        self.assertFalse(self.board(s, 1, 'Virana - Fang Chief').ready)
        s = self.take(s, kind='vm_optional', accept=True)
        offered = sorted(self.labels([s.players[0].hand[a['index']]])[0] for a in self.kinds(s, 'vm_playrule'))
        self.assertEqual(offered, ['Un Poco Loco', "We'll Save Our Village"], 'cost 5 or less; Trust In Me costs 6')
        s = self.step(s, lambda a: a['kind'] == 'vm_playrule' and self.labels([s.players[0].hand[a['index']]]) == ["We'll Save Our Village"])
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].discard), ["We'll Save Our Village"])
        self.assertEqual(s.players[0].ready_ink, 0, 'only Ursula was paid for')
        self.assertEqual(self.kw(s, 0, 'Ursula - Voice Stealer').get('Resist'), 1, 'the song resolved')

    def test_ursula_whisper_of_vanessa_gets_plus_1_lore_and_evasive_while_a_card_is_under_her(self):
        """6.1.13.5 (while), 8.4.1 (Boost 1 puts the top card under her)."""
        whisper = self.c('Ursula - Whisper of Vanessa')
        s = self.scenario(boards=[[whisper], []], ink=(1, 0))
        self.assertEqual((self.stat(s, 0, 'Ursula - Whisper of Vanessa', 'lore'), 'Evasive' in self.kw(s, 0, 'Ursula - Whisper of Vanessa')), (2, False))
        s = self.take(s, kind='boost', source=self.uid_of(s, 0, 'Ursula - Whisper of Vanessa'))
        self.assertEqual(len(self.board(s, 0, 'Ursula - Whisper of Vanessa').under), 1)
        self.assertEqual((self.stat(s, 0, 'Ursula - Whisper of Vanessa', 'lore'), 'Evasive' in self.kw(s, 0, 'Ursula - Whisper of Vanessa')), (3, True))

    def test_vincenzo_santorini_opposing_items_do_not_ready_at_the_start_of_their_turn(self):
        """6.4.2.3 (static from a card in play), 3.2.1 (ready step)."""
        s = self.scenario(boards=[[self.c('Vincenzo Santorini - On the Run'), exerted(self.collar)], [exerted(self.collar), exerted(self.tyler)]])
        s = self.end_turn(s)
        self.assertFalse(self.board(s, 1, 'Translation Collar').ready)
        self.assertTrue(self.board(s, 1, 'Tyler Nguyen-Baker - 4*Town Fan').ready, 'characters are not items')
        s = self.end_turn(s)
        self.assertTrue(self.board(s, 0, 'Translation Collar').ready, 'your own items ready')

    def test_violet_parr_learning_new_powers_may_move_1_damage_to_chosen_opposing_character(self):
        """6.1.4 (may), 8.8.3 (moved damage), Ward (8.15.1) on either choice, no legal destination = nothing."""
        violet = self.c('Violet Parr - Learning New Powers')
        s = self.scenario(hands=[[violet], []], boards=[[damaged(self.trusty, 2)], [damaged(self.prince_ali, 1), self.virana]], ink=(3, 0))
        s = self.play(s, 'Violet Parr - Learning New Powers')
        sources = {a['target'] for a in self.kinds(s, 'resolve') if not a.get('skip')}
        self.assertNotIn(self.uid_of(s, 1, 'Aladdin - Prince Ali'), sources, 'an opposing Ward character cannot be chosen')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.take(s, kind='resolve', target=self.uid_of(s, 0, 'Trusty - Along for the Ride'),
                      to_target=self.uid_of(s, 1, 'Virana - Fang Chief'))
        self.assertEqual((self.board(s, 0, 'Trusty - Along for the Ride').damage, self.board(s, 1, 'Virana - Fang Chief').damage), (1, 1))
        s = self.scenario(hands=[[violet], []], boards=[[damaged(self.trusty, 2)], [self.prince_ali]], ink=(3, 0))
        s = self.play(s, 'Violet Parr - Learning New Powers')
        self.assertEqual([a for a in self.actions(s) if not a.get('skip')], [], 'no chosen opposing character possible')

    def test_violet_parr_super_resilient_heroic_synergy_on_this_or_another_hero_played(self):
        """6.2.1, 6.1.4 (may), "draw a card, then choose and discard a card"; non-Hero and opposing plays don't trigger."""
        sr, wits = self.c('Violet Parr - Super Resilient'), self.c("Violet Parr - At Wits' End")
        s = self.scenario(hands=[[sr, wits, self.tyler], []], ink=(9, 0))
        s = self.play(s, 'Violet Parr - Super Resilient')
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(len(s.players[0].hand), 3, 'drew first')
        self.assertTrue(all(len(a['indices']) == 1 for a in self.kinds(s, 'discard_choice')))
        s = self.take(s, kind='discard_choice', indices=[2])
        self.assertEqual(len(s.players[0].hand), 2)
        s = self.play(s, "Violet Parr - At Wits' End")
        self.assertEqual(len(s.bag), 1, 'another Hero played')
        s = self.skip(s)
        self.assertEqual(len(s.players[0].hand), 1)
        s = self.play(s, 'Tyler Nguyen-Baker - 4*Town Fan')
        self.assertEqual(s.bag, [], 'Tyler is not a Hero')
        s = self.scenario(hands=[[], [wits]], boards=[[sr], []], ink=(0, 1))
        s = self.end_turn(s)
        s = self.play(s, "Violet Parr - At Wits' End")
        self.assertEqual(s.bag, [], 'only heroes YOU play')

    def test_vixey_expert_fisher_returns_cost_2_or_less_if_you_have_an_evasive_character(self):
        """6.2.4 (if, on resolution), 6.1.4 (may), any player's character/item/location costing 2 or less, Ward (8.15.1)."""
        vixey = self.c('Vixey - Expert Fisher')
        sabrewing = self.c('Violet Sabrewing - Senior Junior Woodchuck')
        s = self.scenario(hands=[[vixey], []], boards=[[sabrewing, self.collar], [self.c('Ursula - Vanessa'), self.prince_ali, self.virana, self.tyler]], ink=(3, 0))
        s = self.play(s, 'Vixey - Expert Fisher')
        self.assertEqual(self.target_labels(s), ['Translation Collar', 'Tyler Nguyen-Baker - 4*Town Fan', 'Ursula - Vanessa',
                                                 'Violet Sabrewing - Senior Junior Woodchuck'])
        s = self.target(s, 1, 'Ursula - Vanessa')
        self.assertEqual(self.labels(s.players[1].hand), ['Ursula - Vanessa'], "returned to its player's hand")
        s = self.scenario(hands=[[vixey], []], boards=[[self.collar], [self.tyler]], ink=(3, 0))
        s = self.play(s, 'Vixey - Expert Fisher')
        self.assertEqual(self.kinds(s, 'resolve')[0].get('condition_false'), True)

    def test_vixey_forest_friend_costs_1_less_with_your_tod_in_play(self):
        """4.3.2.3 (self-referential payment modifier, 4.3.6 example C); an opposing Tod does not count."""
        vixey, tod = self.c('Vixey - Forest Friend'), self.c('Tod - Playful Kit')
        self.assertTrue(self.can_play(self.scenario(hands=[[vixey], []], boards=[[tod], []], ink=(2, 0)), 'Vixey - Forest Friend'))
        self.assertFalse(self.can_play(self.scenario(hands=[[vixey], []], boards=[[tod], []], ink=(1, 0)), 'Vixey - Forest Friend'))
        self.assertFalse(self.can_play(self.scenario(hands=[[vixey], []], boards=[[self.tyler], [tod]], ink=(2, 0)), 'Vixey - Forest Friend'))
        self.assertTrue(self.can_play(self.scenario(hands=[[vixey], []], boards=[[self.tyler], []], ink=(3, 0)), 'Vixey - Forest Friend'))

    def test_vladimir_quest_may_banish_chosen_item(self):
        """6.1.4 (may); any player's item."""
        s = self.scenario(boards=[[self.c('Vladimir - Ceramic Unicorn Fan'), self.collar], [self.necklace, self.tyler, self.vine_entrance]])
        s = self.quest(s, 'Vladimir - Ceramic Unicorn Fan')
        self.assertEqual(self.target_labels(s), ['Translation Collar', "Ursula's Shell Necklace"])
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.target(s, 1, "Ursula's Shell Necklace")
        self.assertEqual(self.labels(s.players[1].discard), ["Ursula's Shell Necklace"])

    def test_wasabi_called_into_battle_twin_blades_and_bring_the_heat(self):
        """6.1.13.1 (during your turn), 6.1.6 (another), 6.7.7 (last-known strength), 6.1.13.5 (while: ink drop)."""
        wasabi = self.c('Wasabi - Called into Battle')
        s = self.scenario(boards=[[wasabi, self.tyler], [exerted(self.trusty), self.virana, self.prince_ali]])
        self.assertEqual(self.stat(s, 0, 'Wasabi - Called into Battle', 'strength'), 4)
        s.players[0].ink_drops = 1
        self.assertEqual(self.stat(s, 0, 'Wasabi - Called into Battle', 'strength'), 6, '+2 while you have an ink drop')
        s.players[0].ink_drops = 0
        s = self.challenge(s, 'Wasabi - Called into Battle', 'Trusty - Along for the Ride')
        s = self.take(s, kind='resolve')
        self.assertEqual(self.target_labels(s), ['Tyler Nguyen-Baker - 4*Town Fan', 'Virana - Fang Chief'],
                         'not Wasabi, not the challenged character, not Ward')
        self.assertFalse(any(a.get('skip') for a in self.actions(s)), 'mandatory')
        s = self.target(s, 1, 'Virana - Fang Chief')
        self.assertEqual(self.board(s, 1, 'Virana - Fang Chief').damage, 4)
        # Banished in the challenge: the damage uses his last-known strength.
        s = self.scenario(boards=[[wasabi, self.tyler], [exerted(self.virana), self.trusty]])
        s = self.challenge(s, 'Wasabi - Called into Battle', 'Virana - Fang Chief')
        self.assertIn('Wasabi - Called into Battle', self.labels(s.players[0].discard))
        s = self.take(s, kind='resolve')
        s = self.target(s, 1, 'Trusty - Along for the Ride')
        self.assertEqual(self.board(s, 1, 'Trusty - Along for the Ride').damage, 4)
        # Challenged on the opponent's turn: no trigger.
        s = self.scenario(boards=[[exerted(wasabi)], [self.trusty]])
        s.active = 1
        s = self.challenge(s, 'Trusty - Along for the Ride', 'Wasabi - Called into Battle')
        self.assertEqual(s.bag, [])

    def test_wasabi_future_thinker_others_gain_resist_and_ward_only_if_an_ink_drop_paid_for_him(self):
        """6.2.4 (if), 1.13.1.2/4.3.2.4 (ink drops), 6.1.6 (other), 6.1.13.3 (until the start of your next turn)."""
        wasabi = self.c('Wasabi - Future Thinker')
        s = self.scenario(hands=[[wasabi], []], boards=[[self.tyler], [self.virana]], ink=(5, 0))
        s.players[0].ink_drops = 1
        s = self.take(s, kind='play', drops=1)
        s = self.settle(s)
        self.assertEqual(self.kw(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'), {'Resist': 1, 'Ward': 1})
        self.assertEqual(self.kw(s, 0, 'Wasabi - Future Thinker'), {})
        self.assertEqual(self.kw(s, 1, 'Virana - Fang Chief'), {})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'), {'Resist': 1, 'Ward': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'), {})
        s = self.scenario(hands=[[wasabi], []], boards=[[self.tyler], []], ink=(5, 0))
        s.players[0].ink_drops = 1
        s = self.step(s, lambda a: a['kind'] == 'play' and 'drops' not in a)
        self.assertEqual(self.kinds(s, 'resolve')[0].get('condition_false'), True)
        s = self.settle(s)
        self.assertEqual(self.kw(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'), {})

    def test_webby_junior_prospector_quest_may_ramp_if_an_opponent_has_more_ink_cards(self):
        """6.2.4 (if, on resolution: card count, not ready ink), 6.1.4 (may), facedown and exerted."""
        webby = self.c('Webby Vanderquack - Junior Prospector')
        s = self.scenario(boards=[[webby], []], ink=(2, 3))
        s.players[1].ready_ink = 0
        s = self.quest(s, 'Webby Vanderquack - Junior Prospector')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink, len(s.players[0].deck)), (3, 2, 5))
        s = self.scenario(boards=[[webby], []], ink=(3, 3))
        s = self.quest(s, 'Webby Vanderquack - Junior Prospector')
        self.assertEqual(self.kinds(s, 'resolve')[0].get('condition_false'), True, 'equal is not more')

    def test_webby_knowledge_seeker_plus_1_lore_while_your_character_or_location_has_a_card_under(self):
        """6.1.13.5 (while), 8.4.1 (Boost), 8.10.1 (a shifted stack has cards under); opposing cards don't count."""
        seeker = self.c('Webby Vanderquack - Knowledge Seeker')
        whisper = self.c('Ursula - Whisper of Vanessa')
        s = self.scenario(boards=[[seeker, whisper], [with_under(whisper, self.tyler)]], ink=(1, 0))
        self.assertEqual(self.stat(s, 0, 'Webby Vanderquack - Knowledge Seeker', 'lore'), 1)
        s = self.take(s, kind='boost', source=self.uid_of(s, 0, 'Ursula - Whisper of Vanessa'))
        self.assertEqual(self.stat(s, 0, 'Webby Vanderquack - Knowledge Seeker', 'lore'), 2)
        s = self.scenario(boards=[[seeker, with_under(self.vine_entrance, self.tyler)], []])
        self.assertEqual(self.stat(s, 0, 'Webby Vanderquack - Knowledge Seeker', 'lore'), 2, 'a location counts')
        shifted = with_under(self.c('Violet Parr - Super Resilient'), self.c('Violet Parr - Force Field Practice'), faceup=True)
        s = self.scenario(boards=[[seeker, shifted], []])
        self.assertEqual(self.stat(s, 0, 'Webby Vanderquack - Knowledge Seeker', 'lore'), 2, 'a shifted stack counts')


# =====================================================================================================
class LocationsAndActions(AuditBase):
    def test_vine_entrance_first_floodborn_move_here_each_turn_may_deal_1_damage(self):
        """6.2.2 ("The first time"), 6.1.4 (may), chosen character of either player, Ward (8.15.1)."""
        webby, ursula = self.c('Webby Vanderquack - Junior Prospector'), self.c('Ursula - Created by the Vine')
        li_shang = self.c('Li Shang - Valiant Leader')  # vanilla Floodborn
        s = self.scenario(boards=[[self.vine_entrance, self.tyler, webby, ursula, li_shang], [self.virana, self.prince_ali]], ink=(3, 0))
        here = self.uid_of(s, 0, 'Vine Entrance - Ominous Passageway')
        s = self.take(s, kind='move', source=self.uid_of(s, 0, 'Tyler Nguyen-Baker - 4*Town Fan'), target=here)
        self.assertEqual(s.bag, [], 'Tyler is not Floodborn')
        s = self.take(s, kind='move', source=self.uid_of(s, 0, 'Webby Vanderquack - Junior Prospector'), target=here)
        self.assertEqual(self.target_labels(s), ['Li Shang - Valiant Leader', 'Tyler Nguyen-Baker - 4*Town Fan',
                                                 'Ursula - Created by the Vine', 'Virana - Fang Chief',
                                                 'Webby Vanderquack - Junior Prospector'])
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.target(s, 1, 'Virana - Fang Chief')
        self.assertEqual(self.board(s, 1, 'Virana - Fang Chief').damage, 1)
        s = self.take(s, kind='move', source=self.uid_of(s, 0, 'Ursula - Created by the Vine'), target=here)
        self.assertEqual(s.bag, [], 'only the first Floodborn move each turn')
        # On your next turn the first Floodborn move triggers it again.
        s = self.end_turn(s)
        s = self.end_turn(s)
        s = self.take(s, kind='move', source=self.uid_of(s, 0, 'Li Shang - Valiant Leader'), target=here)
        self.assertEqual(len(s.bag), 1)

    def test_visiting_christmas_past_puts_any_number_of_cards_from_under_your_cards_into_your_inkwell(self):
        """"Any number" (0 allowed), only YOUR characters and locations, facedown and exerted (7.5)."""
        whisper, sr, fff = self.c('Ursula - Whisper of Vanessa'), self.c('Violet Parr - Super Resilient'), self.c('Violet Parr - Force Field Practice')
        s = self.scenario(hands=[[self.c('Visiting Christmas Past')], []],
                          boards=[[with_under(whisper, self.tyler), with_under(sr, fff, faceup=True)], [with_under(whisper, self.tyler)]],
                          ink=(3, 0))
        s = self.play(s, 'Visiting Christmas Past')
        s = self.take(s, kind='resolve_action')
        own = {self.uid_of(s, 0, 'Ursula - Whisper of Vanessa'), self.uid_of(s, 0, 'Violet Parr - Super Resilient')}
        self.assertEqual({a['target'] for a in self.kinds(s, 'vm_zone_under_ink')}, own)
        self.assertTrue(self.kinds(s, 'vm_zone_finish'), 'zero cards is allowed')
        s = self.take(s, kind='vm_zone_under_ink', target=self.uid_of(s, 0, 'Ursula - Whisper of Vanessa'))
        s = self.take(s, kind='vm_zone_under_ink', target=self.uid_of(s, 0, 'Violet Parr - Super Resilient'))
        s = self.take(s, kind='vm_zone_finish')
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (5, 0))
        self.assertEqual([len(b.under) for b in s.players[0].board], [0, 0])
        self.assertEqual(len(self.board(s, 1, 'Ursula - Whisper of Vanessa').under), 1)
        self.assertEqual(self.stat(s, 0, 'Ursula - Whisper of Vanessa', 'lore'), 2, 'her while-condition is now false')


if __name__ == '__main__':
    unittest.main()
