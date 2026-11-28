"""Batch 16 card audit (Kida - Discovering the Unknown .. Let's Get Dangerous).

Each test names the Core card and the official rule it pins, and drives the lab's Python engine
through Engine.scenario. Only behaviour that follows the printed text and the rules is pinned; problems
the audit found are described in data/audit-notes/16.json and deliberately not pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_16

Rule numbers refer to references/rules-2026-10.txt.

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

BATCH = ['Kida - Discovering the Unknown', 'Kida - Guardian of the Path', 'King Louie - Ice Cream Virtuoso',
         'King Louie - King of Swing', 'Kit Cloudkicker - Irrepressible Bear', 'Kit Cloudkicker - Sure Shot',
         'Kit Cloudkicker - Unpredictable Courier', 'Kocoum - Defender of the Tribe', 'Koslov - Imposing Enforcer',
         'Kristoff - Icy Explorer', 'Kristoff - Mining the Ruins', "Kristoff's Lute", 'Kronk - Meat Hut Cook',
         'Kuzco - Picky Customer', 'Kuzco - Temperamental Emperor', 'Kuzco - Wanted Llama', 'Lady - Relaxed and Rested',
         'Lady Tremaine - Scornful Snob', 'Lady Tremaine - Sinister Socialite', 'Lafayette - All Ears',
         'Land of the Dead - Marigold Bridge', 'Lantern', 'Last-Ditch Effort', 'Laugh Canister',
         'Launchpad - Exceptional Pilot', 'Launchpad - Hideout Defender', 'Launchpad - Sky Patrol',
         'Launchpad - Trusty Sidekick', 'Lawrence - Jealous Manservant', 'LeFou - Instigator', 'Leaning Tower of Cheese-a',
         'Lena Sabrewing - Mysterious Duck', 'Lenny - Toy Binoculars', 'Lester the Possum - Park Mascot', 'Let It Go',
         "Let's Get Dangerous"]


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit16(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
        cls.ids = {}
        for cid, card in cls.e.cards.items():
            cls.ids.setdefault(card['label'], cid)

    # ---- helpers -------------------------------------------------------------------------
    def C(self, label):
        return self.ids[label]

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None):
        filler = [self.FRED] * 6
        s = self.e.scenario(hands=hands, boards=boards, decks=decks or [filler, filler], ink=ink, lore=lore)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def legal(self, s):
        return self.e.legal_actions(s)

    def pick(self, s, **want):
        """Take the first legal action whose fields match `want`."""
        matches = [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]
        self.assertTrue(matches, f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def has(self, s, **want):
        return any(all(a.get(k) == v for k, v in want.items()) for a in self.legal(s))

    def accept(self, s):
        """Accept the pending "may" (the first resolve option that is not the skip)."""
        return self.e.step(s, [a for a in self.legal(s) if a['kind'] == 'resolve' and not a.get('skip')][0])

    def decline(self, s):
        return self.e.step(s, [a for a in self.legal(s) if a['kind'] == 'resolve' and a.get('skip')][0])

    def resolve_only(self, s):
        """Resolve a trigger that offers exactly one option."""
        options = self.legal(s)
        self.assertEqual(len(options), 1, options)
        return self.e.step(s, options[0])

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def board(self, s, seat):
        return [self.e.cards[b.card]['label'] for b in s.players[seat].board]

    def strength(self, s, uid):
        return self.e.stat(self.card(s, uid), 'strength', s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def end_turn(self, s):
        return self.pick(s, kind='end')

    # fillers
    @property
    def FRED(self):          # Donald Duck - Nephew Fred: vanilla 1-cost 2/2/1
        return self.C('Donald Duck - Nephew Fred')

    @property
    def RAVEN(self):         # Diablo - Watchful Raven: vanilla 2-cost 3/3/2
        return self.C('Diablo - Watchful Raven')

    @property
    def BAGHEERA(self):      # Bagheera - Cautious Explorer: vanilla 3-cost 4/4/1
        return self.C('Bagheera - Cautious Explorer')

    @property
    def SOLDIERS(self):      # Card Soldiers - Full Deck: vanilla 5-cost 5/5/2
        return self.C('Card Soldiers - Full Deck')

    @property
    def WARD(self):          # Aladdin - Prince Ali: Ward, 2/2
        return self.C('Aladdin - Prince Ali')

    @property
    def DISTRACT(self):      # 2-cost action: chosen character gets -2 str this turn, draw a card
        return self.C('Distract')

    @property
    def TYPHOON(self):       # Force of a Great Typhoon: 2-cost song, chosen character gets +5 str this turn
        return self.C('Force of a Great Typhoon')

    @property
    def LAND(self):          # Land of the Dead - Marigold Bridge: location, willpower 8, lore 1
        return self.C('Land of the Dead - Marigold Bridge')

    # ---- card data -----------------------------------------------------------------------
    def test_printed_data_matches_python_catalog_and_rust_export_for_every_batch_card(self):
        with open(LAB / 'engine-rs/data/cards.json') as f:
            printed = {c['full_name']: c for c in json.load(f)['cards']}
        with open(LAB / 'engine-rs/data/executable.min.json') as f:
            rust = {}
            for c in json.load(f)['cards']:
                rust.setdefault(c['label'], c)
        strip = lambda effects: [{k: v for k, v in eff.items() if k not in ('ontology_effect', 'source_text')} for eff in effects]
        for label in BATCH:
            with self.subTest(card=label):
                p, d, r = printed[label], self.e.cards[self.C(label)], rust[label]
                self.assertEqual((d['cost'], d['inkable'], d['type'], d['colors']), (p['cost'], p['inkable'], p['type'], p['colors']))
                self.assertEqual(sorted(d['classifications']), sorted(p['subtypes']))
                self.assertEqual(d['song'], 'Song' in p['subtypes'])
                if p['type'] == 'Character':
                    self.assertEqual((d['strength'], d['willpower'], d['lore']), (p['strength'], p['willpower'], p['lore']))
                if p['type'] == 'Location':
                    self.assertEqual((d['willpower'], d['lore'], d['move_cost']), (p['willpower'], p['lore'], p['move_cost']))
                printed_keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(d['keywords'], printed_keywords)
                # Both engines read the same compiled program (Rust: executable.min.json).
                self.assertEqual((r['type'], r['keywords']), (p['type'], printed_keywords))
                self.assertEqual(r['effects'], strip(d['effects']))
                self.assertEqual(r['statics'], d['statics'])

    def test_vanilla_and_keyword_only_cards_have_no_other_programs(self):
        # Kit Cloudkicker - Unpredictable Courier, Koslov and Kuzco - Picky Customer are printed with no text;
        # the others carry only a keyword (Support, Singer 6, Bodyguard, Ward, Alert, Alert).
        for label in ['King Louie - Ice Cream Virtuoso', 'King Louie - King of Swing', 'Kit Cloudkicker - Unpredictable Courier',
                      'Kocoum - Defender of the Tribe', 'Koslov - Imposing Enforcer', 'Kuzco - Picky Customer',
                      'Lady - Relaxed and Rested', 'Lafayette - All Ears', 'Launchpad - Sky Patrol']:
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics']), ([], []))

    # ---- Kida - Discovering the Unknown ------------------------------------------------------
    def test_kida_read_the_runes_ramps_only_if_two_cards_entered_your_discard_this_turn(self):
        # "Whenever this character quests, if 2 or more cards were put into your discard this turn, you may put the
        # top card of your deck into your inkwell facedown and exerted." The "if" is checked as it resolves (6.2.4).
        kida = self.C('Kida - Discovering the Unknown')
        s = self.scenario(hands=[[self.DISTRACT, self.DISTRACT], []], boards=[[kida], [self.RAVEN]], ink=(4, 0))
        for _ in range(2):                                   # each Distract goes to your discard after resolving
            s = self.pick(s, kind='play', index=0)
            s = self.pick(s, kind='resolve_action', target=2)
        s = self.pick(s, kind='quest', source=1)
        self.assertTrue(self.has(s, kind='resolve', skip=True))   # "you may"
        s = self.accept(s)
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (5, 0))   # into the inkwell exerted

    def test_kida_read_the_runes_counts_only_your_own_discard(self):
        # One card into your discard plus two into the opponent's: the condition is false (6.2.4: no effect).
        kida = self.C('Kida - Discovering the Unknown')
        s = self.scenario(hands=[[self.DISTRACT], []], boards=[[kida], [self.RAVEN]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        s = self.pick(s, kind='resolve_action', target=2)
        opponent = s.players[1]
        self.e._to_discard(s, 1, [opponent.deck.pop(0), opponent.deck.pop(0)], 'deck')
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.resolve_only(s)
        self.assertEqual(len(s.players[0].inkwell), 2)

    # ---- Kida - Guardian of the Path ---------------------------------------------------------
    def test_kida_natural_defense_gives_chosen_opposing_character_minus_2_strength_this_turn(self):
        # "chosen opposing character gets -2 ¤ this turn": opposing only, Ward can't be chosen (8.15.1), and the
        # change ends at the end of the turn (6.1.13.4).
        kida = self.C('Kida - Guardian of the Path')
        s = self.scenario(hands=[[kida], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': 2}])
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.strength(s, 2), 1)
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 3)

    # ---- Kit Cloudkicker - Irrepressible Bear ------------------------------------------------
    def test_kit_cloudkicker_lucky_day_gives_you_and_the_other_player_one_ink_drop_each(self):
        # "you and another chosen player each get 1 ink drop" (1.13.1.2: a drop pays 1 ⬡ toward any cost).
        kit = self.C('Kit Cloudkicker - Irrepressible Bear')
        s = self.scenario(hands=[[kit, self.FRED], [self.FRED]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        s = self.resolve_only(s)
        self.assertEqual((s.players[0].ink_drops, s.players[1].ink_drops), (1, 1))
        self.assertEqual([a for a in self.legal(s) if a['kind'] == 'play'], [{'kind': 'play', 'index': 0, 'exerted': False, 'drops': 1}])
        s = self.end_turn(s)
        self.assertTrue(self.has(s, kind='play', index=0, drops=1))   # the opponent pays with theirs on their turn

    # ---- Kit Cloudkicker - Sure Shot ---------------------------------------------------------
    def test_kit_cloudkicker_aerial_acrobatics_chooses_an_ink_drop_or_1_damage_to_chosen_character(self):
        # "choose one: • Get 1 ink drop. • Deal 1 damage to chosen character." (6.1.5.2 [A] or [B]); "chosen
        # character" includes your own and Kit himself, not an opposing Ward character (8.15.1).
        kit = self.C('Kit Cloudkicker - Sure Shot')
        s = self.scenario(boards=[[kit], [self.RAVEN, self.WARD]])
        s = self.pick(s, kind='quest', source=1)
        s = self.resolve_only(s)
        self.assertEqual(self.legal(s), [{'kind': 'vm_branch', 'index': 0}, {'kind': 'vm_branch', 'index': 1}])
        drop = self.pick(s, kind='vm_branch', index=0)
        self.assertEqual(drop.players[0].ink_drops, 1)
        damage = self.pick(s, kind='vm_branch', index=1)
        self.assertEqual(sorted(a['target'] for a in self.legal(damage)), [1, 2])
        damage = self.pick(damage, kind='vm_target', target=2)
        self.assertEqual((self.card(damage, 2).damage, damage.players[0].ink_drops), (1, 0))

    # ---- Kristoff - Icy Explorer -------------------------------------------------------------
    def test_kristoff_hidden_depths_puts_a_card_from_chosen_players_discard_on_the_bottom_with_anna(self):
        # "if you have a character named Anna in play, you may put a card from chosen player's discard on the bottom
        # of their deck" (6.2.4 condition at resolution; the opponent's discard can be chosen).
        kristoff, anna = self.C('Kristoff - Icy Explorer'), self.C('Anna - Braving the Storm')
        s = self.scenario(hands=[[kristoff], []], boards=[[anna], [self.RAVEN]], ink=(4, 0),
                          discards=[[self.BAGHEERA], [self.RAVEN, self.DISTRACT]])
        s = self.pick(s, kind='play', index=0)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.accept(s)
        s = self.pick(s, kind='vm_zone_owner', player=1)
        s = self.pick(s, kind='vm_zone_card', index=1)
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'])
        self.assertEqual(self.labels(s.players[1].deck)[-1], 'Distract')
        self.assertEqual(s.bag, [])                                       # not your discard: no STROKE OF LUCK

    def test_kristoff_hidden_depths_does_nothing_without_a_character_named_anna(self):
        kristoff = self.C('Kristoff - Icy Explorer')
        s = self.scenario(hands=[[kristoff], []], boards=[[self.FRED], [self.RAVEN]], ink=(4, 0), discards=[[self.BAGHEERA], []])
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_kristoff_stroke_of_luck_draws_once_per_turn_for_each_copy(self):
        # "Once during your turn, whenever a card leaves your discard, draw a card." Each copy checks its own once
        # (6.1.13.2): the second card leaving draws only through the second Kristoff.
        kristoff, anna = self.C('Kristoff - Icy Explorer'), self.C('Anna - Braving the Storm')
        s = self.scenario(hands=[[kristoff, kristoff], []], boards=[[anna], [self.RAVEN]], ink=(8, 0),
                          discards=[[self.BAGHEERA, self.SOLDIERS], []])
        s = self.pick(s, kind='play', index=0)
        s = self.accept(s)
        s = self.pick(s, kind='vm_zone_owner', player=0)
        s = self.pick(s, kind='vm_zone_card', index=0)                  # Bagheera leaves your discard
        s = self.resolve_only(s)                                         # STROKE OF LUCK: draw
        self.assertEqual(self.labels(s.players[0].hand), ['Kristoff - Icy Explorer', 'Donald Duck - Nephew Fred'])
        s = self.pick(s, kind='play', index=0)
        s = self.accept(s)
        s = self.pick(s, kind='vm_zone_owner', player=0)
        s = self.pick(s, kind='vm_zone_card', index=0)                  # Card Soldiers leaves your discard
        first, second = self.e.find(s, 3)[1].uid, self.e.find(s, 4)[1].uid
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True},
                                         {'kind': 'resolve', 'index': 1, 'target': None}])
        self.assertEqual([q['source'] for q in s.bag], [first, second])
        s = self.pick(s, kind='resolve', index=1)
        s = self.resolve_only(s)
        self.assertEqual(len(s.players[0].hand), 2)                      # Fred + one more card, not two

    # ---- Kristoff - Mining the Ruins ---------------------------------------------------------
    def test_kristoff_worth_mining_ramps_when_a_card_is_under_him(self):
        # Boost 1 (8.4.1) puts a card under him; "Whenever this character quests, if there's a card under him, put
        # the top card of your deck into your inkwell facedown and exerted" (mandatory).
        kristoff = self.C('Kristoff - Mining the Ruins')
        s = self.scenario(boards=[[kristoff], [self.RAVEN]], decks=[[self.FRED, self.RAVEN, self.BAGHEERA], [self.FRED] * 3], ink=(1, 0))
        s = self.pick(s, kind='boost', source=1)
        self.assertEqual(len(self.card(s, 1).under), 1)
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': None}])   # no skip: not a "may"
        s = self.resolve_only(s)
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (2, 0))
        self.assertEqual(self.labels(s.players[0].deck), ['Bagheera - Cautious Explorer'])

    def test_kristoff_worth_mining_does_nothing_with_no_card_under_him(self):
        kristoff = self.C('Kristoff - Mining the Ruins')
        s = self.scenario(boards=[[kristoff], [self.RAVEN]])
        self.assertFalse(self.has(s, kind='boost'))                       # Boost 1 needs 1 ⬡ (1.5.3)
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ---- Kristoff's Lute -----------------------------------------------------------------------
    def test_kristoffs_lute_plays_the_revealed_top_card_as_if_in_hand_or_discards_it(self):
        # "⟳, 2 ⬡ — Reveal the top card of your deck. You may play it as if it were in your hand. Otherwise, put it
        # in your discard." Playing from the top still costs its ink (4.3.2.4); declining discards it.
        lute = self.C("Kristoff's Lute")
        s = self.scenario(boards=[[lute], [self.RAVEN]], decks=[[self.FRED, self.RAVEN], [self.FRED] * 3], ink=(3, 0))
        s = self.pick(s, kind='activate', source=1)
        s = self.resolve_only(s)
        self.assertEqual(self.legal(s), [{'kind': 'vm_playrule', 'decline': True},
                                         {'kind': 'vm_playrule', 'index': 0, 'method': 'paid', 'exerted': False}])
        played = self.pick(s, kind='vm_playrule', method='paid')
        self.assertEqual((self.board(played, 0), played.players[0].ready_ink), (["Kristoff's Lute", 'Donald Duck - Nephew Fred'], 0))
        declined = self.pick(s, kind='vm_playrule', decline=True)
        self.assertEqual(self.labels(declined.players[0].discard), ['Donald Duck - Nephew Fred'])

    def test_kristoffs_lute_offers_shift_and_singing_and_only_discard_when_unaffordable(self):
        lute = self.C("Kristoff's Lute")
        sure, bear = self.C('Kit Cloudkicker - Sure Shot'), self.C('Kit Cloudkicker - Irrepressible Bear')
        s = self.scenario(boards=[[lute, bear], []], decks=[[sure, self.FRED], [self.FRED] * 3], ink=(5, 0))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        self.assertTrue(self.has(s, kind='vm_playrule', method='shift', source=2))      # Shift 3 from the top (8.10.1)
        s = self.scenario(boards=[[lute, self.SOLDIERS], []], decks=[[self.C('Let It Go'), self.FRED], [self.FRED] * 3], ink=(2, 0))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        self.assertTrue(self.has(s, kind='vm_playrule', method='sing', singers=[2]))    # a cost-5 character sings it
        s = self.scenario(boards=[[lute], []], decks=[[self.RAVEN, self.FRED], [self.FRED] * 3], ink=(3, 0))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        self.assertEqual(self.legal(s), [{'kind': 'vm_playrule', 'decline': True}])     # 1 ⬡ left for a 2-cost card
        s = self.scenario(boards=[[lute], []], ink=(1, 0))
        self.assertFalse(self.has(s, kind='activate'))                                  # 2 ⬡ cost paid in full (1.5.3)

    # ---- Kronk - Meat Hut Cook -----------------------------------------------------------------
    def test_kronk_pickup_needs_1_ink_draws_then_discards_once_per_turn(self):
        # "Once during your turn, you may pay 1 ⬡ to draw a card, then choose and discard a card." Alex's ruling:
        # an ink payment must be payable in full to use it (1.5.3, 6.1.5, 6.1.4.1); once per turn (6.1.13.2).
        kronk = self.C('Kronk - Meat Hut Cook')
        s = self.scenario(hands=[[self.RAVEN], []], boards=[[kronk], [self.RAVEN]], decks=[[self.FRED, self.BAGHEERA], [self.FRED] * 3])
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scenario(hands=[[self.RAVEN], []], boards=[[kronk], [self.RAVEN]], decks=[[self.FRED, self.BAGHEERA], [self.FRED] * 3], ink=(2, 0))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        s = self.pick(s, kind='vm_pay', accept=True)
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].ready_ink), (['Diablo - Watchful Raven', 'Donald Duck - Nephew Fred'], 1))
        s = self.pick(s, kind='discard_choice', indices=[0])
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)), (['Donald Duck - Nephew Fred'], ['Diablo - Watchful Raven']))
        self.assertFalse(self.has(s, kind='activate'))

    def test_kronk_resist_1_reduces_challenge_damage(self):
        # Resist +1 (8.8.1): Diablo's 3 damage becomes 2.
        kronk = self.C('Kronk - Meat Hut Cook')
        s = self.scenario(boards=[[self.RAVEN], [{'card': kronk, 'ready': False, 'dry': True}]])
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual((self.card(s, 2).damage, self.card(s, 1).damage), (2, 1))

    # ---- Kuzco - Temperamental Emperor ---------------------------------------------------------
    def test_kuzco_no_touchy_may_banish_the_challenger_when_he_is_challenged_and_banished(self):
        # "When this character is challenged and banished, you may banish the challenging character."
        kuzco = self.C('Kuzco - Temperamental Emperor')
        s = self.scenario(boards=[[self.SOLDIERS], [{'card': kuzco, 'ready': False, 'dry': True}]])
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual(self.labels(s.players[1].discard), ['Kuzco - Temperamental Emperor'])
        self.assertEqual(s.bag[0]['controller'], 1)                      # Kuzco's player decides
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        banished = self.accept(s)
        self.assertEqual(self.labels(banished.players[0].discard), ['Card Soldiers - Full Deck'])
        kept = self.decline(s)
        self.assertEqual(self.board(kept, 0), ['Card Soldiers - Full Deck'])

    def test_kuzco_no_touchy_does_not_trigger_when_kuzco_challenges_and_is_banished(self):
        # He was the challenger, not "challenged": no trigger.
        kuzco = self.C('Kuzco - Temperamental Emperor')
        s = self.scenario(boards=[[kuzco], [{'card': self.SOLDIERS, 'ready': False, 'dry': True}]])
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual((self.labels(s.players[0].discard), s.bag), (['Kuzco - Temperamental Emperor'], []))
        self.assertEqual(self.board(s, 1), ['Card Soldiers - Full Deck'])

    def test_kuzco_ward_stops_opposing_choices(self):
        # Ward (8.15.1): an opponent's Distract can't choose him.
        kuzco = self.C('Kuzco - Temperamental Emperor')
        s = self.scenario(hands=[[self.DISTRACT], []], boards=[[self.FRED], [kuzco]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'target': 1}])

    # ---- Kuzco - Wanted Llama ------------------------------------------------------------------
    def test_kuzco_wanted_llama_may_draw_when_banished(self):
        # "When this character is banished, you may draw a card." Banished as the challenged character on the
        # opponent's turn: his player may draw, or decline (6.1.4).
        kuzco = self.C('Kuzco - Wanted Llama')
        s = self.scenario(boards=[[self.RAVEN], [{'card': kuzco, 'ready': False, 'dry': True}]],
                          decks=[[self.FRED] * 3, [self.BAGHEERA] * 3])
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual(s.bag_owner, 1)
        drew = self.accept(s)
        self.assertEqual(self.labels(drew.players[1].hand), ['Bagheera - Cautious Explorer'])
        declined = self.decline(s)
        self.assertEqual(declined.players[1].hand, [])

    # ---- Lady Tremaine - Scornful Snob -----------------------------------------------------------
    def test_lady_tremaine_delicate_sensibilities_damages_her_to_draw_once_per_turn(self):
        # "Once during your turn, whenever you play a song, you may deal 1 damage to this character. If you do,
        # draw a card." A declined use doesn't fully resolve, so the once is still there (6.1.13.2, 6.1.1, B1).
        tremaine = self.C('Lady Tremaine - Scornful Snob')
        s = self.scenario(hands=[[self.TYPHOON, self.TYPHOON], []], boards=[[tremaine, self.RAVEN], [self.FRED]],
                          decks=[[self.FRED, self.BAGHEERA, self.SOLDIERS], [self.FRED] * 3], ink=(4, 0))
        s = self.pick(s, kind='play', index=0)
        s = self.pick(s, kind='resolve_action', target=2)
        used = self.accept(s)
        self.assertEqual((self.card(used, 1).damage, self.labels(used.players[0].hand)),
                         (1, ['Force of a Great Typhoon', 'Donald Duck - Nephew Fred']))
        used = self.pick(self.pick(used, kind='play', index=0), kind='resolve_action', target=2)
        self.assertEqual(self.legal(used), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        declined = self.decline(s)
        declined = self.pick(self.pick(declined, kind='play', index=0), kind='resolve_action', target=2)
        self.assertTrue(self.has(declined, kind='resolve', target=None))

    def test_lady_tremaine_delicate_sensibilities_triggers_on_a_sung_song_and_draws_even_if_banished(self):
        # Singing is playing the song (1.5.5, 8.11); the draw follows the damage even when it banishes her.
        tremaine = self.C('Lady Tremaine - Scornful Snob')
        s = self.scenario(hands=[[self.TYPHOON], []], boards=[[{'card': tremaine, 'dry': True, 'damage': 2}, self.RAVEN], [self.FRED]],
                          decks=[[self.FRED, self.BAGHEERA], [self.FRED] * 3])
        s = self.pick(s, kind='sing', index=0, source=2)
        s = self.pick(s, kind='resolve_action', target=2)
        s = self.accept(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Donald Duck - Nephew Fred'])
        self.assertIn('Lady Tremaine - Scornful Snob', self.labels(s.players[0].discard))

    def test_lady_tremaine_harsh_critique_opposing_singers_enter_with_1_damage(self):
        # "Opposing characters with Singer enter play with 1 damage." Your own Singer and an opposing non-Singer
        # enter undamaged.
        tremaine, gazelle = self.C('Lady Tremaine - Scornful Snob'), self.C('Gazelle - Pop Diva')
        s = self.scenario(hands=[[gazelle], [gazelle, self.FRED]], boards=[[tremaine], []], ink=(2, 3))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(s.players[0].board[-1].damage, 0)
        s = self.end_turn(s)
        s = self.pick(s, kind='play', index=0)
        s = self.pick(s, kind='play', index=0)
        self.assertEqual([(self.e.cards[b.card]['label'], b.damage) for b in s.players[1].board],
                         [('Gazelle - Pop Diva', 1), ('Donald Duck - Nephew Fred', 0)])

    # ---- Lady Tremaine - Sinister Socialite --------------------------------------------------------
    def test_lady_tremaine_expedient_schemes_replays_an_action_from_discard_then_bottoms_it(self):
        # Boost 2 puts a card under her this turn; "Whenever this character quests, if you've put a card under her
        # this turn, you may play an action with cost 5 or less from your discard for free, then put that action card
        # on the bottom of your deck instead of into your discard." (6.1.7 for free; songs are actions.)
        tremaine = self.C('Lady Tremaine - Sinister Socialite')
        big = self.C("A Pirate's Life")                                  # 6-cost action: not offered
        s = self.scenario(boards=[[tremaine], [self.RAVEN]], decks=[[self.FRED, self.BAGHEERA, self.SOLDIERS], [self.FRED] * 3],
                          ink=(2, 0), discards=[[self.DISTRACT, big, self.C('Let It Go')], []])
        s = self.pick(s, kind='boost', source=1)
        s = self.pick(s, kind='quest', source=1)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.accept(s)
        self.assertEqual(self.legal(s), [{'kind': 'vm_playrule', 'index': 0, 'method': 'free', 'exerted': False},
                                         {'kind': 'vm_playrule', 'index': 2, 'method': 'free', 'exerted': False}])
        s = self.pick(s, kind='vm_playrule', index=0)
        s = self.pick(s, kind='resolve_action', target=1)
        self.assertEqual(self.labels(s.players[0].discard), ["A Pirate's Life", 'Let It Go'])
        self.assertEqual(self.labels(s.players[0].deck)[-1], 'Distract')
        self.assertEqual(s.players[0].ready_ink, 0)                      # free: only the Boost was paid

    def test_lady_tremaine_expedient_schemes_needs_a_card_put_under_her_this_turn(self):
        # A card left under her from an earlier turn doesn't satisfy "this turn" (6.2.4).
        tremaine = self.C('Lady Tremaine - Sinister Socialite')
        s = self.scenario(boards=[[{'card': tremaine, 'dry': True, 'under': [{'card': self.FRED, 'faceup': False}]}], [self.RAVEN]],
                          discards=[[self.DISTRACT], []])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ---- Land of the Dead - Marigold Bridge --------------------------------------------------------
    def test_land_of_the_dead_honored_offerings_gets_plus_2_lore_with_10_cards_in_your_discard(self):
        # "While you have 10 or more cards in your discard, this location gets +2 ◊." (6.1.13.5); the location's
        # lore is gained at the start of your turn (3.2.2). The opponent's discard doesn't count.
        for own, expected in ((9, 1), (10, 3)):
            with self.subTest(own_discard=own):
                s = self.scenario(boards=[[self.LAND], [self.RAVEN]], discards=[[self.FRED] * own, [self.FRED] * 12])
                self.assertEqual(self.e.stat(self.card(s, 1), 'lore', s), expected)
                s = self.end_turn(self.end_turn(s))
                self.assertEqual((s.active, s.players[0].lore), (0, expected))

    # ---- Lantern -----------------------------------------------------------------------------------
    def test_lantern_birthday_lights_discounts_only_the_next_character_this_turn(self):
        # "⟳ — You pay 1 ⬡ less for the next character you play this turn." An action played first doesn't use it
        # (4.3.6); after the next character it is gone.
        lantern = self.C('Lantern')
        s = self.scenario(hands=[[self.RAVEN, self.BAGHEERA, self.DISTRACT], []], boards=[[lantern], [self.FRED]], ink=(3, 0))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        s = self.pick(s, kind='play', index=2)
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(s.players[0].ready_ink, 1)
        self.assertTrue(self.has(s, kind='play', index=0))               # Diablo: 2 - 1 = 1 ⬡
        self.assertFalse(self.has(s, kind='play', index=1))              # Bagheera: 3 - 1 = 2 ⬡
        s = self.pick(s, kind='play', index=0)
        self.assertEqual([a for a in self.legal(s) if a['kind'] == 'play'], [])   # Fred (drawn) costs 1 again

    def test_lantern_discount_applies_to_shift_and_expires_at_end_of_turn(self):
        # 4.3.6: it applies "even if you pay an alternate cost" (Shift 3 → 2); 6.1.13.4: gone after this turn.
        lantern = self.C('Lantern')
        sure, bear = self.C('Kit Cloudkicker - Sure Shot'), self.C('Kit Cloudkicker - Irrepressible Bear')
        s = self.scenario(hands=[[sure], []], boards=[[lantern, bear], []], ink=(2, 0))
        self.assertFalse(self.has(s, kind='shift'))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        self.assertTrue(self.has(s, kind='shift', index=0, source=2))
        s = self.scenario(hands=[[self.RAVEN], []], boards=[[lantern], []], ink=(1, 0))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        s = self.end_turn(self.end_turn(s))
        self.assertFalse(self.has(s, kind='play', index=0))              # Diablo costs 2 again next turn

    # ---- Last-Ditch Effort ---------------------------------------------------------------------------
    def test_last_ditch_effort_exerts_chosen_opposing_then_gives_chosen_own_challenger_2(self):
        # "Exert chosen opposing character. Then chosen character of yours gains Challenger +2 this turn."
        effort = self.C('Last-Ditch Effort')
        s = self.scenario(hands=[[effort], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'target': 2}])      # Ward can't be chosen
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertFalse(self.card(s, 2).ready)
        s = self.pick(s, kind='vm_target', target=1)
        self.assertEqual(self.kw(s, 1), {'Challenger': 2})
        s = self.pick(s, kind='challenge', source=1, target=2)           # Fred deals 2 + 2 to the 3-willpower Diablo
        self.assertEqual(self.board(s, 1), ['Aladdin - Prince Ali'])

    def test_last_ditch_effort_still_grants_challenger_with_no_opposing_target(self):
        # 6.1.2: each sentence resolves as much as possible; only a Ward character is opposing.
        effort = self.C('Last-Ditch Effort')
        s = self.scenario(hands=[[effort], []], boards=[[self.FRED], [self.WARD]], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'no_target': True}])
        s = self.resolve_only(s)
        s = self.pick(s, kind='vm_target', target=1)
        self.assertEqual((self.kw(s, 1), self.card(s, 2).ready), ({'Challenger': 2}, True))

    # ---- Laugh Canister ------------------------------------------------------------------------------
    def test_laugh_canister_ramps_you_and_lets_the_opponent_choose_to_ramp(self):
        # "Put the top card of your deck into your inkwell facedown and exerted. Chosen opponent may put the top card
        # of their deck into their inkwell facedown and exerted." The opponent makes that "may" choice (6.1.4.2).
        canister = self.C('Laugh Canister')
        s = self.scenario(boards=[[canister], [self.RAVEN]], decks=[[self.FRED] * 3, [self.BAGHEERA] * 3])
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (1, 0))
        self.assertEqual(self.legal(s), [{'kind': 'vm_choice_optional', 'accept': False}, {'kind': 'vm_choice_optional', 'accept': True}])
        accepted = self.pick(s, kind='vm_choice_optional', accept=True)
        self.assertEqual(accepted.trace[-1]['seat'], 1)
        self.assertEqual((len(accepted.players[1].inkwell), accepted.players[1].ready_ink), (1, 0))
        declined = self.pick(s, kind='vm_choice_optional', accept=False)
        self.assertEqual((len(declined.players[1].inkwell), len(declined.players[1].deck)), (0, 3))

    # ---- Launchpad - Exceptional Pilot ---------------------------------------------------------------
    def test_launchpad_off_the_map_may_banish_any_chosen_location(self):
        # "When you play this character, you may banish chosen location." Either player's location.
        launchpad = self.C('Launchpad - Exceptional Pilot')
        s = self.scenario(hands=[[launchpad], []], boards=[[self.LAND], [self.LAND, self.RAVEN]], ink=(4, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(sorted(a.get('target') or 0 for a in self.legal(s) if not a.get('skip')), [1, 2])
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.labels(s.players[1].discard), ['Land of the Dead - Marigold Bridge'])

    # ---- Launchpad - Hideout Defender ----------------------------------------------------------------
    def test_launchpad_stand_guard_gives_your_locations_resist_1(self):
        # "Your locations gain Resist +1." (8.8.1) A 3-strength challenger deals 2; the opponent's location doesn't gain it.
        launchpad = self.C('Launchpad - Hideout Defender')
        s = self.scenario(boards=[[self.RAVEN, self.LAND], [launchpad, self.LAND]])
        self.assertEqual((self.kw(s, 4), self.kw(s, 2), self.kw(s, 3)), ({'Resist': 1}, {}, {}))
        s = self.pick(s, kind='challenge', source=1, target=4)
        self.assertEqual(self.card(s, 4).damage, 2)

    # ---- Launchpad - Trusty Sidekick -----------------------------------------------------------------
    def test_launchpad_what_did_you_need_draws_then_discards_unless_you_have_darkwing_duck(self):
        # "⟳ — Draw a card. Then, choose and discard a card unless you have a character named Darkwing Duck in play."
        # (6.1.16.1: the discard applies while the condition is false; the opponent's Darkwing doesn't count.)
        launchpad, darkwing = self.C('Launchpad - Trusty Sidekick'), self.C('Darkwing Duck - Crime Fighter')
        s = self.scenario(hands=[[self.RAVEN], []], boards=[[launchpad], [darkwing]], decks=[[self.BAGHEERA] * 3, [self.FRED] * 3])
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        self.assertEqual(self.legal(s), [{'kind': 'discard_choice', 'indices': [0]}, {'kind': 'discard_choice', 'indices': [1]}])
        s = self.scenario(hands=[[self.RAVEN], []], boards=[[launchpad, darkwing], []], decks=[[self.BAGHEERA] * 3, [self.FRED] * 3])
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].discard, s.selection),
                         (['Diablo - Watchful Raven', 'Bagheera - Cautious Explorer'], [], None))

    def test_launchpad_what_did_you_need_needs_a_dry_ready_launchpad(self):
        # A ⟳ ability on a character needs it dry (4.4.2, 1.7.5).
        launchpad = self.C('Launchpad - Trusty Sidekick')
        s = self.scenario(hands=[[self.RAVEN], []], boards=[[{'card': launchpad, 'dry': False}], []])
        self.assertFalse(self.has(s, kind='activate'))

    # ---- Lawrence - Jealous Manservant ---------------------------------------------------------------
    def test_lawrence_payback_gets_plus_4_strength_only_while_undamaged(self):
        # "While this character has no damage, he gets +4 ¤." (6.1.13.5) Damage in a challenge is simultaneous, so he
        # deals 4 before taking any.
        lawrence = self.C('Lawrence - Jealous Manservant')
        s = self.scenario(boards=[[lawrence, {'card': lawrence, 'dry': True, 'damage': 1}], [{'card': self.RAVEN, 'ready': False, 'dry': True}]])
        self.assertEqual((self.strength(s, 1), self.strength(s, 2)), (4, 0))
        s = self.pick(s, kind='challenge', source=1, target=3)
        self.assertEqual((self.labels(s.players[1].discard), self.card(s, 1).damage, self.strength(s, 1)),
                         (['Diablo - Watchful Raven'], 3, 0))

    # ---- LeFou - Instigator --------------------------------------------------------------------------
    def test_lefou_fan_the_flames_readies_chosen_character_that_then_cant_quest_this_turn(self):
        # "ready chosen character. They can't quest for the rest of this turn." The second sentence is its own effect
        # (6.1.2), so an already-ready chosen character can't quest either. Opposing Ward excluded (8.15.1).
        lefou = self.C('LeFou - Instigator')
        s = self.scenario(hands=[[lefou], []],
                          boards=[[{'card': self.RAVEN, 'ready': False, 'dry': True}, self.FRED],
                                  [{'card': self.BAGHEERA, 'ready': False, 'dry': True}, self.WARD]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2, 3, 5])
        readied = self.pick(s, kind='resolve', target=1)
        self.assertTrue(self.card(readied, 1).ready)
        self.assertEqual([a['kind'] for a in self.legal(readied) if a.get('source') == 1], ['challenge'])
        already_ready = self.pick(s, kind='resolve', target=2)
        self.assertEqual([a['kind'] for a in self.legal(already_ready) if a.get('source') == 2], ['challenge'])
        next_turn = self.end_turn(self.end_turn(readied))
        self.assertTrue(self.has(next_turn, kind='quest', source=1))

    # ---- Leaning Tower of Cheese-a -------------------------------------------------------------------
    def test_leaning_tower_fair_trade_may_draw_then_discard(self):
        # "When you play this item, you may draw a card, then choose and discard a card."
        tower = self.C('Leaning Tower of Cheese-a')
        s = self.scenario(hands=[[tower], []], decks=[[self.FRED, self.BAGHEERA], [self.FRED] * 3], ink=(1, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        drew = self.accept(s)
        self.assertEqual(self.legal(drew), [{'kind': 'discard_choice', 'indices': [0]}])
        drew = self.pick(drew, kind='discard_choice', indices=[0])
        self.assertEqual((drew.players[0].hand, self.labels(drew.players[0].discard)), ([], ['Donald Duck - Nephew Fred']))
        declined = self.decline(s)
        self.assertEqual((declined.players[0].hand, len(declined.players[0].deck)), ([], 2))

    def test_leaning_tower_extra_cheesy_gives_your_items_ward_with_four_copies(self):
        # "While you have 4 items named Leaning Tower of Cheese-a in play, your items gain Ward." Then an opponent's
        # "You may banish chosen item" (So Be It!) can't choose them (8.15.1), only their own item.
        tower, lantern = self.C('Leaning Tower of Cheese-a'), self.C('Lantern')
        s = self.scenario(hands=[[tower], [self.C('So Be It!')]], boards=[[tower, tower, tower, lantern], [lantern]], ink=(1, 2))
        self.assertEqual([self.e.keywords(s, b) for b in s.players[0].board], [{}] * 4)
        s = self.pick(s, kind='play', index=0)
        s = self.decline(s)
        self.assertEqual([self.e.keywords(s, b) for b in s.players[0].board], [{'Ward': 1}] * 5)
        s = self.end_turn(s)
        s = self.resolve_only(self.pick(s, kind='play', index=0))       # "Each of your characters gets +1 ¤"
        s = self.pick(s, kind='vm_optional', accept=True)                # "You may banish chosen item."
        self.assertEqual(self.legal(s), [{'kind': 'vm_target', 'target': 5}])   # only the opponent's own Lantern

    # ---- Lena Sabrewing - Mysterious Duck ------------------------------------------------------------
    def test_lena_arcane_connection_gains_lore_with_your_character_or_location_with_a_card_under(self):
        # "if you have a character or location in play with a card under them, gain 1 lore." Items and the
        # opponent's cards don't count (6.2.4 condition).
        lena = self.C('Lena Sabrewing - Mysterious Duck')
        under = [{'card': self.FRED, 'faceup': False}]
        cases = [([{'card': self.RAVEN, 'dry': True, 'under': under}], [], 1),
                 ([{'card': self.LAND, 'dry': True, 'under': under}], [], 1),
                 ([{'card': self.C('Lantern'), 'dry': True, 'under': under}], [], 0),
                 ([self.RAVEN], [{'card': self.RAVEN, 'dry': True, 'under': under}], 0)]
        for mine, theirs, lore in cases:
            with self.subTest(mine=mine, theirs=theirs):
                s = self.scenario(hands=[[lena], []], boards=[mine, theirs], ink=(4, 0))
                s = self.resolve_only(self.pick(s, kind='play', index=0))
                self.assertEqual(s.players[0].lore, lore)

    # ---- Lenny - Toy Binoculars ----------------------------------------------------------------------
    def test_lenny_take_a_good_look_you_choose_an_action_card_from_the_opponents_hand(self):
        # "chosen opponent reveals their hand and discards an action card of your choice."
        lenny = self.C('Lenny - Toy Binoculars')
        s = self.scenario(hands=[[lenny], [self.DISTRACT, self.RAVEN, self.TYPHOON]], boards=[[], [self.FRED]], ink=(3, 0))
        s = self.resolve_only(self.pick(s, kind='play', index=0))
        self.assertEqual(self.legal(s), [{'kind': 'vm_reveal_hand_discard', 'index': 0}, {'kind': 'vm_reveal_hand_discard', 'index': 2}])
        s = self.pick(s, kind='vm_reveal_hand_discard', index=2)
        self.assertEqual(s.trace[-1]['seat'], 0)                         # Lenny's player chose
        self.assertEqual((self.labels(s.players[1].hand), self.labels(s.players[1].discard)),
                         (['Distract', 'Diablo - Watchful Raven'], ['Force of a Great Typhoon']))
        s = self.scenario(hands=[[lenny], [self.RAVEN]], boards=[[], [self.FRED]], ink=(3, 0))
        s = self.resolve_only(self.pick(s, kind='play', index=0))
        self.assertEqual(self.labels(s.players[1].hand), ['Diablo - Watchful Raven'])   # no action: nothing discarded

    def test_lenny_comin_up_fast_readies_him_once_per_turn_when_you_play_an_action(self):
        # "Once during your turn, whenever you play an action, you may ready this character." Declining doesn't use
        # the once (6.1.13.2, 6.1.1, B1).
        lenny = self.C('Lenny - Toy Binoculars')
        s = self.scenario(hands=[[self.DISTRACT] * 3, []], boards=[[{'card': lenny, 'ready': False, 'dry': True}], [self.FRED]], ink=(6, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)
        used = self.accept(s)
        self.assertTrue(self.card(used, 1).ready)
        used = self.pick(used, kind='quest', source=1)
        used = self.pick(self.pick(used, kind='play', index=0), kind='resolve_action', target=2)
        self.assertEqual(self.legal(used), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        declined = self.decline(s)
        declined = self.pick(self.pick(declined, kind='play', index=0), kind='resolve_action', target=2)
        self.assertTrue(self.has(declined, kind='resolve', target=1))

    def test_lenny_comin_up_fast_ignores_the_opponents_actions(self):
        lenny = self.C('Lenny - Toy Binoculars')
        s = self.scenario(hands=[[], [self.DISTRACT]], boards=[[{'card': lenny, 'ready': False, 'dry': True}], [self.FRED]], ink=(0, 2))
        s = self.end_turn(s)
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)
        self.assertEqual((s.bag, self.card(s, 1).ready), ([], False))

    # ---- Lester the Possum - Park Mascot -------------------------------------------------------------
    def test_lester_beat_it_doofus_opponent_loses_2_lore_when_he_is_challenged_and_banished(self):
        # "When this character is challenged and banished, each opponent loses 2 lore." Lore can't go below 0 (1.11).
        lester = self.C('Lester the Possum - Park Mascot')
        for before, after in ((5, 3), (1, 0)):
            with self.subTest(lore=before):
                s = self.scenario(boards=[[self.RAVEN], [{'card': lester, 'ready': False, 'dry': True}]], lore=(before, 0))
                s = self.pick(s, kind='challenge', source=1, target=2)
                s = self.resolve_only(s)
                self.assertEqual(s.players[0].lore, after)

    def test_lester_beat_it_doofus_does_not_trigger_when_lester_challenges_or_is_banished_by_damage(self):
        # Banished as the challenger, or by an effect's damage, he wasn't "challenged and banished".
        lester, kit = self.C('Lester the Possum - Park Mascot'), self.C('Kit Cloudkicker - Sure Shot')
        s = self.scenario(boards=[[lester], [{'card': self.RAVEN, 'ready': False, 'dry': True}]], lore=(0, 5))
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual((self.labels(s.players[0].discard), s.bag, s.players[1].lore), (['Lester the Possum - Park Mascot'], [], 5))
        s = self.scenario(boards=[[kit], [{'card': lester, 'dry': True, 'damage': 2}]], lore=(5, 0))
        s = self.resolve_only(self.pick(s, kind='quest', source=1))
        s = self.pick(self.pick(s, kind='vm_branch', index=1), kind='vm_target', target=2)
        self.assertEqual((self.labels(s.players[1].discard), s.bag, s.players[0].lore), (['Lester the Possum - Park Mascot'], [], 7))

    def test_lester_maximum_cringe_costs_6_and_gives_reckless_until_the_start_of_your_next_turn(self):
        # "6 ⬡ — Chosen opposing character gains Reckless until the start of your next turn." No ⟳, so an exerted,
        # drying Lester can use it (1.7.5), as often as the ink allows; Ward excluded; Reckless 8.7.2/8.7.3; 6.1.13.3.
        lester = self.C('Lester the Possum - Park Mascot')
        s = self.scenario(boards=[[lester], [self.RAVEN]], ink=(5, 0))
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scenario(boards=[[{'card': lester, 'ready': False, 'dry': False}, {'card': self.FRED, 'ready': False, 'dry': True}],
                                  [self.RAVEN, self.WARD]], ink=(12, 0))
        s = self.pick(s, kind='activate', source=1, effect=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'target': 3}])
        s = self.pick(s, kind='resolve_action', target=3)
        self.assertTrue(self.has(s, kind='activate', source=1, effect=1))      # 6 ⬡ still ready
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 3), {'Reckless': 1})
        self.assertFalse(self.has(s, kind='quest', source=3))
        self.assertFalse(self.has(s, kind='end'))
        s = self.pick(s, kind='challenge', source=3, target=2)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 3), {})

    # ---- Let It Go -----------------------------------------------------------------------------------
    def test_let_it_go_puts_chosen_character_into_its_players_inkwell_exerted(self):
        # "Put chosen character into their player's inkwell facedown and exerted." Opposing Ward excluded (8.15.1);
        # a stack moves together (glossary "in a stack", 5.1.1.7).
        let_it_go = self.C('Let It Go')
        s = self.scenario(hands=[[let_it_go], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], ink=(5, 2))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2])
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual((self.board(s, 1), len(s.players[1].inkwell), s.players[1].ready_ink), (['Aladdin - Prince Ali'], 3, 2))
        s = self.scenario(hands=[[let_it_go], []], boards=[[self.FRED], [{'card': self.RAVEN, 'dry': True, 'under': [{'card': self.BAGHEERA, 'faceup': False}]}]], ink=(5, 2))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)
        self.assertEqual((len(s.players[1].inkwell), s.players[1].ready_ink, s.players[1].discard), (4, 2, []))

    def test_let_it_go_can_be_sung_by_singer_6_but_not_by_a_cost_3_character(self):
        # Song cost 5 (8.11.1: Singer 6 counts as cost 6 to sing).
        s = self.scenario(hands=[[self.C('Let It Go')], []], boards=[[self.C('King Louie - King of Swing'), self.BAGHEERA], []])
        self.assertEqual([a for a in self.legal(s) if a['kind'] == 'sing'], [{'kind': 'sing', 'index': 0, 'source': 1}])

    # ---- Let's Get Dangerous -------------------------------------------------------------------------
    def test_lets_get_dangerous_each_player_may_play_their_revealed_character_for_free(self):
        # "Each player shuffles their deck and then reveals the top card. Each player who reveals a character card may
        # play that character for free." Each player decides for their own card (6.1.4.2); free (6.1.7).
        dangerous = self.C("Let's Get Dangerous")
        s = self.scenario(hands=[[dangerous], []], decks=[[self.RAVEN] * 3, [self.FRED] * 3], ink=(4, 0))
        s = self.resolve_only(self.pick(s, kind='play', index=0))
        self.assertEqual(self.legal(s), [{'kind': 'vm_reveal_decline'}, {'kind': 'vm_reveal_play', 'exerted': False}])
        s = self.pick(s, kind='vm_reveal_play', exerted=False)
        self.assertEqual(s.trace[-1]['seat'], 0)
        s = self.pick(s, kind='vm_reveal_play', exerted=False)
        self.assertEqual(s.trace[-1]['seat'], 1)
        self.assertEqual((self.board(s, 0), self.board(s, 1)), (['Diablo - Watchful Raven'], ['Donald Duck - Nephew Fred']))
        self.assertEqual(s.players[0].ready_ink, 0)                      # only the song's 4 ⬡ were paid

    def test_lets_get_dangerous_puts_a_revealed_non_character_on_the_bottom(self):
        # "Otherwise, put the revealed cards on the bottom of their player's deck."
        dangerous = self.C("Let's Get Dangerous")
        s = self.scenario(hands=[[dangerous], []], decks=[[self.RAVEN] * 3, [self.DISTRACT, self.DISTRACT, self.C('Lantern')]], ink=(4, 0))
        s = self.resolve_only(self.pick(s, kind='play', index=0))
        s = self.pick(s, kind='vm_reveal_play', exerted=False)
        self.assertIsNone(s.selection)                                   # the opponent's card wasn't a character
        self.assertEqual(len(s.players[1].deck), 3)
        self.assertEqual(self.board(s, 1), [])

    def test_lets_get_dangerous_free_play_uses_up_a_next_character_discount(self):
        # 4.3.6 Example A: a "next character you play" reduction still applies to a character played for free.
        dangerous, lantern = self.C("Let's Get Dangerous"), self.C('Lantern')
        s = self.scenario(hands=[[dangerous, self.FRED], []], boards=[[lantern], []], decks=[[self.RAVEN] * 3, [self.DISTRACT] * 3], ink=(4, 0))
        s = self.resolve_only(self.pick(s, kind='activate', source=1))
        s = self.resolve_only(self.pick(s, kind='play', index=0))
        s = self.pick(s, kind='vm_reveal_play', exerted=False)
        self.assertEqual((s.players[0].ready_ink, s.timed), (0, []))
        self.assertFalse(self.has(s, kind='play'))                       # Fred costs 1 again


if __name__ == '__main__':
    unittest.main()
