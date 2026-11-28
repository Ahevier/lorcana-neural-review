"""Batch 10 card audit: each test names the Core card and the official rule it pins.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_10

Rule numbers refer to references/rules-2026-10.txt. Only behaviour that follows the printed text and
the rules is pinned here.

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

BATCH = ['Flippant Taunt', 'Flit - Reflective Hummingbird', 'Flora - Strong-Willed Fairy', 'Flotsam - Slippery as an Eel',
         'Flounder - Voice of Reason', 'Flynn Rider - High-Climbing Rogue', 'Flynn Rider - Spectral Scoundrel', 'Focused Search',
         'Force of a Great Typhoon', 'Four Dozen Eggs', 'Fox Xanatos - Charismatic Outlaw', 'Fragile as a Flower',
         'Francine - Eyeing the Evidence', 'Fred - Assembling the Team', 'Fred - Awesome Boss', 'Fred - Big Stomper',
         'Freeze the Vine', 'Frozone - Super Cool', 'Frozone - Super Slick', 'Fru Fru - VIP Guest',
         'Gadget Hackwrench - Finder of Lost Parts', 'Gadget Hackwrench - Resourceful Mechanic', "Gadget's Goggles",
         'Gaetan Moliere - Clever Burrower', 'Game Preserve - Protected Land', "Gantu - Hamsterviel's Accomplice",
         'Gaston - Arrogant Hunter', 'Gaston - Created by the Vine', 'Gaston - Frightful Bully', 'Gaston - Superior Archer',
         'Gazelle - Ballad Singer', 'Gazelle - Pop Diva', 'Genie - Hard to Grasp', 'Genie - Investigative Mind',
         'Genie - Magical Researcher', 'Genie - Of the Lamp', 'Genie - Supportive Friend', 'Get to Safety!', 'Ghostly Tale']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit10(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
        cls.ids = {}
        for cid, card in cls.e.cards.items():
            cls.ids.setdefault(card['label'], cid)

    # ---- helpers -------------------------------------------------------------------------
    def C(self, label):
        return self.ids[label]

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), discards=None):
        s = self.e.scenario(hands=hands, boards=boards, decks=decks, ink=ink)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def legal(self, s):
        return self.e.legal_actions(s)

    def pick(self, s, **want):
        """Take the one legal action whose fields match `want`."""
        matches = [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]
        self.assertTrue(matches, f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def has(self, s, **want):
        return any(all(a.get(k) == v for k, v in want.items()) for a in self.legal(s))

    def accept(self, s):
        """Accept a "may" trigger: the first resolve option that is not the skip."""
        return self.e.step(s, [a for a in self.legal(s) if a['kind'] == 'resolve' and not a.get('skip')][0])

    def play(self, s, index=0):
        return self.e.step(s, {'kind': 'play', 'index': index, 'exerted': False})

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def board(self, s, seat):
        return [self.e.cards[b.card]['label'] for b in s.players[seat].board]

    def strength(self, s, uid):
        return self.e.stat(self.card(s, uid), 'strength', s)

    def lore(self, s, uid):
        return self.e.stat(self.card(s, uid), 'lore', s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def drain(self, s):
        """Finish pending selections and the bag with the first legal option (used where only one option matters)."""
        while s.selection or s.bag or any(a['kind'] == 'resolve_action' for a in self.legal(s)):
            s = self.e.step(s, self.legal(s)[0])
        return s

    def end_turn(self, s):
        return self.pick(s, kind='end')

    def kinds(self, s, kind):
        return [a for a in self.legal(s) if a['kind'] == kind]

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
    def DISTRACT(self):
        return self.C('Distract')

    @property
    def WARD(self):          # Aladdin - Prince Ali: Ward, 2/2
        return self.C('Aladdin - Prince Ali')

    @property
    def MIRROR(self):        # Magic Mirror: 2-cost item, activated ability only
        return self.C('Magic Mirror')

    @property
    def SUPER(self):         # Mr. Incredible - Bob Parr: vanilla 1-cost Super character 2/2
        return self.C('Mr. Incredible - Bob Parr')

    # ---- card data ---------------------------------------------------------------------------
    def test_printed_data_matches_engine_catalog_for_every_batch_card(self):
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
                self.assertEqual(d['classifications'], p['subtypes'])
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

    def test_vanilla_and_keyword_only_cards_have_no_other_abilities(self):
        for label in ['Flotsam - Slippery as an Eel', 'Flounder - Voice of Reason', 'Fox Xanatos - Charismatic Outlaw',
                      'Francine - Eyeing the Evidence', 'Frozone - Super Slick', 'Fru Fru - VIP Guest', 'Gaston - Arrogant Hunter',
                      'Gazelle - Pop Diva', 'Genie - Hard to Grasp', 'Genie - Investigative Mind']:
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics']), ([], []))

    # ---- Flippant Taunt ----------------------------------------------------------------------
    def test_flippant_taunt_gives_chosen_opposing_character_reckless_until_start_of_your_next_turn(self):
        # "Until the start of your next turn, chosen opposing character gains Reckless" (6.1.13.3; Reckless 8.7.2/8.7.3;
        # Ward 8.15.1). The "2 or more opponents" clause never applies in a two-player game.
        s = self.scenario(hands=[[self.C('Flippant Taunt')], []],
                          boards=[[{'card': self.FRED, 'ready': False, 'dry': True}], [self.RAVEN, self.WARD]],
                          ink=(1, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'target': 2}])   # Ward character can't be chosen
        s = self.pick(s, kind='resolve_action', target=2)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2), {'Reckless': 1})
        self.assertFalse(self.has(s, kind='quest', source=2))                   # 8.7.2 can't quest
        self.assertFalse(self.has(s, kind='end'))                               # 8.7.3 must challenge the exerted Fred
        s = self.pick(s, kind='challenge', source=2, target=1)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 2), {})                                     # ends at the start of your next turn

    # ---- Flit - Reflective Hummingbird -------------------------------------------------------
    def test_flit_look_out_moves_up_to_1_damage_from_chosen_character_to_chosen_opposing_character(self):
        # "move up to 1 damage from chosen character to chosen opposing character": "up to" includes 0 (6.1.3);
        # damage can't be moved back onto the character it came from (1.9.2.4); moved damage ignores Resist (8.8.3).
        francine = self.C('Francine - Eyeing the Evidence')        # Resist +1
        s = self.scenario(hands=[[self.C('Flit - Reflective Hummingbird')], []],
                          boards=[[{'card': self.FRED, 'damage': 1}], [{'card': francine, 'damage': 1}, self.WARD]], ink=(1, 0))
        s = self.play(s)
        options = {(a['target'], a['to_target'], a['amount']) for a in self.legal(s)}
        self.assertEqual(options, {(1, 2, 0), (1, 2, 1), (4, 2, 0)})   # Francine can't be both ends; Ward never chosen
        s = self.pick(s, kind='resolve', target=1, to_target=2, amount=1)
        self.assertEqual((self.card(s, 1).damage, self.card(s, 2).damage), (0, 2))

    # ---- Flora - Strong-Willed Fairy ---------------------------------------------------------
    def test_flora_luminous_shelter_gives_other_characters_resist_1_until_start_of_your_next_turn(self):
        # "your other characters gain Resist +1 until the start of your next turn": applied to the characters in play
        # as it resolves (6.4.2.2), not Flora (6.1.6), lasting through the opponent's turn (6.1.13.3).
        s = self.scenario(hands=[[self.C('Flora - Strong-Willed Fairy'), self.FRED], []],
                          boards=[[{'card': self.SOLDIERS, 'ready': False, 'dry': True}], [self.RAVEN]],
                          ink=(6, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s, 0)
        s = self.pick(s, kind='resolve')
        s = self.play(s, 0)                                                     # Fred enters afterwards
        self.assertEqual((self.kw(s, 1), self.kw(s, 3), self.kw(s, 4)), ({'Resist': 1}, {}, {}))
        s = self.end_turn(s)
        s = self.pick(s, kind='challenge', source=2, target=1)                 # Raven (3) challenges Card Soldiers
        self.assertEqual(self.card(s, 1).damage, 2)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1), {})

    # ---- Flynn Rider - High-Climbing Rogue ---------------------------------------------------
    def test_flynn_high_climbing_rogue_opponent_choosing_him_chooses_and_discards_a_card(self):
        # "Whenever an opponent chooses this character for an action or ability, they choose and discard a card."
        # Choices are made as the effect resolves (6.1.3); a challenge is not an action or ability; your own choice
        # of him is not an opponent's.
        typhoon = self.C('Force of a Great Typhoon')
        flynn = self.C('Flynn Rider - High-Climbing Rogue')
        s = self.scenario(hands=[[typhoon, self.DISTRACT, self.FRED], []], boards=[[], [flynn]], ink=(2, 0))
        s = self.play(s, 0)
        s = self.pick(s, kind='resolve_action', target=1)                       # p0's action chooses p1's Flynn
        self.assertEqual(len(s.bag), 1)
        s = self.pick(s, kind='resolve')
        self.assertEqual(sorted(a['indices'] for a in self.kinds(s, 'discard_choice')), [[0], [1]])   # p0 chooses
        s = self.pick(s, kind='discard_choice', indices=[0])
        self.assertEqual(self.labels(s.players[0].discard), ['Force of a Great Typhoon', 'Distract'])
        # Not when his own player chooses him.
        s = self.scenario(hands=[[typhoon], [self.DISTRACT]], boards=[[flynn], []], ink=(2, 0))
        s = self.pick(self.play(s, 0), kind='resolve_action', target=1)
        self.assertEqual((s.bag, self.labels(s.players[1].hand)), ([], ['Distract']))
        # Not when an opponent challenges him.
        s = self.scenario(hands=[[self.DISTRACT], []], boards=[[self.RAVEN], [{'card': flynn, 'ready': False, 'dry': True}]])
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual((s.bag, self.labels(s.players[0].hand)), ([], ['Distract']))

    # ---- Flynn Rider - Spectral Scoundrel ----------------------------------------------------
    def test_flynn_spectral_scoundrel_gets_plus_2_strength_and_plus_1_lore_while_a_card_is_under_him(self):
        # "While there's a card under this character, he gets +2 ¤ and +1 ◊" (6.1.13.5); Boost 2 (8.4.1) needs 2 ink.
        flynn = self.C('Flynn Rider - Spectral Scoundrel')
        s = self.scenario(boards=[[flynn], []], ink=(1, 0), decks=[[self.DISTRACT] * 2, []])
        self.assertEqual((self.strength(s, 1), self.lore(s, 1)), (1, 1))
        self.assertFalse(self.has(s, kind='boost'))                             # 1 ink can't pay Boost 2 (1.5.3)
        s = self.scenario(boards=[[flynn], []], ink=(2, 0), decks=[[self.DISTRACT] * 2, []])
        s = self.pick(s, kind='boost', source=1)
        self.assertEqual((self.strength(s, 1), self.lore(s, 1)), (3, 2))
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(s.players[0].lore, 2)

    # ---- Focused Search ----------------------------------------------------------------------
    def test_focused_search_reveals_a_kevin_character_or_an_item_and_puts_the_rest_on_the_bottom(self):
        # Look at the top 4 (deck index 0 is the top); "may reveal a character card named Kevin or an item card"
        # (6.1.14.1: only from the cards looked at); the rest go on the bottom in any order (player-ordered).
        kevin = self.C('Kevin - Flightless Bird')
        s = self.scenario(hands=[[self.C('Focused Search')], []], ink=(1, 0),
                          decks=[[self.FRED, kevin, self.DISTRACT, self.MIRROR, self.RAVEN], []])
        s = self.pick(self.play(s), kind='resolve_action')
        self.assertEqual(self.legal(s), [{'kind': 'vm_reveal_take', 'index': 1}, {'kind': 'vm_reveal_take', 'index': 3},
                                         {'kind': 'vm_reveal_decline'}])
        s = self.pick(s, kind='vm_reveal_take', index=1)
        self.assertEqual(len(self.kinds(s, 'vm_reveal_order')), 3)
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Kevin - Flightless Bird'])
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Diablo - Watchful Raven')   # 5th card is now on top
        self.assertEqual(sorted(self.labels(s.players[0].deck)[1:]),
                         ['Distract', 'Donald Duck - Nephew Fred', 'Magic Mirror'])

    # ---- Force of a Great Typhoon ------------------------------------------------------------
    def test_force_of_a_great_typhoon_gives_chosen_character_plus_5_strength_this_turn(self):
        # Song sung by a cost-2+ character (5.4.4); "Chosen character gets +5 ¤ this turn" (6.1.13.4), any character.
        s = self.scenario(hands=[[self.C('Force of a Great Typhoon')], []], boards=[[self.RAVEN, self.FRED], [self.BAGHEERA]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='sing', source=1)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2, 3])
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertEqual(self.strength(s, 2), 7)
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 2)
        s = self.scenario(hands=[[self.C('Force of a Great Typhoon')], []], boards=[[self.FRED], []])
        self.assertFalse(self.has(s, kind='sing'))                              # a cost-1 character can't sing it

    # ---- Four Dozen Eggs ---------------------------------------------------------------------
    def test_four_dozen_eggs_gives_your_characters_resist_2_until_start_of_your_next_turn(self):
        # "Your characters gain Resist +2 until the start of your next turn" (6.4.2.2 applied to those in play,
        # singer included; 6.1.13.3; Resist 8.8.1).
        koslov = self.C('Koslov - Imposing Enforcer')                        # vanilla cost 4
        s = self.scenario(hands=[[self.C('Four Dozen Eggs'), self.FRED], []], boards=[[koslov, self.RAVEN], [self.BAGHEERA]],
                          ink=(1, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='sing', source=1)
        s = self.pick(s, kind='resolve_action')
        s = self.play(s, 0)
        self.assertEqual((self.kw(s, 1), self.kw(s, 2), self.kw(s, 4)), ({'Resist': 2}, {'Resist': 2}, {}))
        s = self.end_turn(s)
        s = self.pick(s, kind='challenge', source=3, target=1)                 # Bagheera (4) into exerted Koslov
        self.assertEqual(self.card(s, 1).damage, 2)
        s = self.end_turn(s)
        self.assertEqual((self.kw(s, 1), self.kw(s, 2)), ({}, {}))

    # ---- Fragile as a Flower -----------------------------------------------------------------
    def test_fragile_as_a_flower_draws_exerts_chosen_cost_2_or_less_and_it_skips_its_next_ready(self):
        # "Draw a card. Exert chosen character with cost 2 or less. They can't ready at the start of their next turn."
        # Three sentences in order (6.1.2); limiter cost <= 2 (6.1.3.1); "their next turn" is the character's player's.
        s = self.scenario(hands=[[self.C('Fragile as a Flower')], []],
                          boards=[[self.BAGHEERA, self.FRED], [self.RAVEN, self.C('Koslov - Imposing Enforcer')]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='sing', source=1)
        s = self.pick(s, kind='resolve_action')
        self.assertEqual(self.labels(s.players[0].hand), ['Distract'])
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [2, 3])  # cost 1 and 2 only, either side
        s = self.pick(s, kind='vm_target', target=3)
        self.assertFalse(self.card(s, 3).ready)
        s = self.end_turn(s)
        self.assertFalse(self.card(s, 3).ready)                                 # skipped p1's next ready
        s = self.end_turn(self.end_turn(s))
        self.assertTrue(self.card(s, 3).ready)                                  # readies the turn after
        # Your own character: it misses your next ready step.
        s = self.scenario(hands=[[self.C('Fragile as a Flower')], []], boards=[[self.BAGHEERA, self.FRED], []], ink=(3, 0),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(self.pick(self.play(s), kind='resolve_action'), kind='vm_target', target=2)
        s = self.end_turn(self.end_turn(s))
        self.assertEqual((self.card(s, 1).ready, self.card(s, 2).ready), (True, False))

    # ---- Fred - Assembling the Team ----------------------------------------------------------
    def test_fred_assembling_brain_trust_takes_only_a_super_character_card_or_an_item_card(self):
        # "look at the top 4 ... You may reveal a Super character card or an item card and put it into your hand.
        # Put the rest on the bottom of your deck in any order." (6.1.14)
        s = self.scenario(hands=[[self.C('Fred - Assembling the Team')], []], ink=(3, 0),
                          decks=[[self.FRED, self.SUPER, self.MIRROR, self.RAVEN, self.DISTRACT], []])
        s = self.pick(self.play(s), kind='resolve')
        self.assertEqual(self.legal(s), [{'kind': 'vm_look_take', 'index': 1}, {'kind': 'vm_look_take', 'index': 2},
                                         {'kind': 'vm_look_finish'}])
        s = self.pick(s, kind='vm_look_take', index=1)
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Mr. Incredible - Bob Parr'])
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Distract')
        self.assertEqual(sorted(self.labels(s.players[0].deck)[1:]),
                         ['Diablo - Watchful Raven', 'Donald Duck - Nephew Fred', 'Magic Mirror'])

    # ---- Fred - Awesome Boss -----------------------------------------------------------------
    def test_fred_awesome_boss_radical_resources_ink_drop_for_this_or_another_super_you_play(self):
        # "Whenever you play this or another Super character, get 1 ink drop" (1.13.1.2); Shift is playing him (8.10);
        # a non-Super or an opponent's Super gives nothing; the drop pays 1 toward a cost.
        boss, assembling = self.C('Fred - Awesome Boss'), self.C('Fred - Assembling the Team')
        s = self.scenario(hands=[[boss, self.SUPER, self.FRED], []], ink=(8, 0))
        s = self.pick(self.play(s, 0), kind='resolve')
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.play(s, 0)                                                     # Mr. Incredible (Super)
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.players[0].ink_drops, 2)
        self.assertTrue(self.has(s, kind='play', index=0, drops=1))            # a drop can pay for Fred
        s = self.play(s, 0)                                                     # non-Super
        self.assertEqual((s.bag, s.players[0].ink_drops), ([], 2))
        s = self.scenario(hands=[[boss], [self.SUPER]], boards=[[assembling], []], ink=(4, 1),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='shift')
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.play(self.end_turn(s), 0)                                      # opponent plays a Super
        self.assertEqual((s.bag, s.players[0].ink_drops), ([], 1))

    # ---- Fred - Big Stomper ------------------------------------------------------------------
    def test_fred_big_stomper_may_banish_chosen_location(self):
        # "you may banish chosen location" (6.1.4 may; either side's location).
        agrabah, tundratown = self.C('Agrabah - Marketplace'), self.C('Zootopia - Tundratown')
        s = self.scenario(hands=[[self.C('Fred - Big Stomper')], []], boards=[[tundratown], [agrabah, self.FRED]], ink=(5, 0))
        s = self.play(s)
        self.assertEqual(sorted(a.get('target', 'skip') for a in self.legal(s) if not a.get('skip')), [1, 2])
        banished = self.pick(s, kind='resolve', target=2)
        self.assertEqual((self.labels(banished.players[1].discard), self.board(banished, 1)),
                         (['Agrabah - Marketplace'], ['Donald Duck - Nephew Fred']))
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual(self.board(declined, 1), ['Agrabah - Marketplace', 'Donald Duck - Nephew Fred'])

    # ---- Freeze the Vine ---------------------------------------------------------------------
    def test_freeze_the_vine_banishes_all_locations_then_draws_2_and_discards_1(self):
        # "Banish all locations. Draw 2 cards, then choose and discard a card." No choice of location (6.1.3);
        # the discard is chosen from the whole hand after the draw.
        s = self.scenario(hands=[[self.C('Freeze the Vine'), self.FRED], []],
                          boards=[[self.C('Zootopia - Tundratown')], [self.C('Agrabah - Marketplace')]], ink=(4, 0),
                          decks=[[self.DISTRACT, self.RAVEN, self.DISTRACT], []])
        s = self.play(s, 0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'target': None}])
        s = self.pick(s, kind='resolve_action')
        self.assertEqual((self.board(s, 0), self.board(s, 1)), ([], []))
        self.assertEqual(len(self.kinds(s, 'discard_choice')), 3)
        s = self.pick(s, kind='discard_choice', indices=[2])
        self.assertEqual(self.labels(s.players[0].hand), ['Donald Duck - Nephew Fred', 'Distract'])
        self.assertEqual(self.labels(s.players[0].discard), ['Zootopia - Tundratown', 'Diablo - Watchful Raven', 'Freeze the Vine'])

    # ---- Frozone - Super Cool ----------------------------------------------------------------
    def test_frozone_super_cool_just_chill_needs_another_super_character_of_yours(self):
        # "When you play this character, if you have another Super character in play, you may exert chosen opposing
        # character." Secondary condition checked on resolution (6.2.4); "another" excludes Frozone (6.1.6).
        frozone = self.C('Frozone - Super Cool')
        s = self.scenario(hands=[[frozone], []],
                          boards=[[self.SUPER], [self.RAVEN, self.C('Agrabah - Marketplace'), self.MIRROR, self.WARD]], ink=(6, 0))
        s = self.play(s)
        self.assertEqual([a.get('target', 'skip') for a in self.legal(s)], [2, 'skip'])   # characters only, no Ward
        s = self.pick(s, kind='resolve', target=2)
        self.assertFalse(self.card(s, 2).ready)
        s = self.scenario(hands=[[frozone], []], boards=[[self.FRED], [self.SUPER]], ink=(6, 0))
        s = self.play(s)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.drain(s)
        self.assertTrue(self.card(s, 2).ready)

    # ---- Gadget Hackwrench - Finder of Lost Parts ----------------------------------------------
    def test_gadget_finder_useful_bits_returns_an_item_card_from_your_discard_when_he_leaves_play(self):
        # "When this character leaves play, you may return an item card from your discard to your hand."
        # Banished or returned to hand both leave play (7.4.1, 7.4.3); only your own discard's items.
        gadget = self.C('Gadget Hackwrench - Finder of Lost Parts')
        s = self.scenario(boards=[[{'card': gadget, 'ready': False, 'dry': True}], [self.BAGHEERA]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3], discards=[[self.MIRROR, self.DISTRACT], [self.MIRROR]])
        s = self.pick(self.end_turn(s), kind='challenge', source=2, target=1)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.accept(s)
        self.assertEqual(self.legal(s), [{'kind': 'vm_recover', 'index': 0}])
        s = self.pick(s, kind='vm_recover', index=0)
        self.assertEqual(self.labels(s.players[0].hand), ['Magic Mirror'])
        # Returned to hand by an opponent's song: the trigger still happens.
        s = self.scenario(hands=[[], [self.C('Mother Knows Best')]], boards=[[gadget], []], ink=(0, 3),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3], discards=[[self.MIRROR], []])
        s = self.pick(self.play(self.end_turn(s), 0), kind='resolve_action', target=1)
        s = self.pick(self.accept(s), kind='vm_recover', index=0)
        self.assertEqual(sorted(self.labels(s.players[0].hand)), ['Gadget Hackwrench - Finder of Lost Parts', 'Magic Mirror'])

    # ---- Gadget Hackwrench - Resourceful Mechanic ---------------------------------------------
    def test_gadget_mechanic_time_to_tinker_may_play_an_item_with_cost_3_or_less_for_free(self):
        # "you may play an item with cost 3 or less for free" (6.1.7: ignore all costs; from hand).
        gas, ram = self.C("Darkwing's Gas Device"), self.C('Battering Ram')       # cost 3 and cost 4 items
        s = self.scenario(hands=[[self.C('Gadget Hackwrench - Resourceful Mechanic'), self.MIRROR, ram, gas, self.FRED], []],
                          ink=(4, 0))
        s = self.accept(self.play(s, 0))
        self.assertEqual(self.legal(s), [{'kind': 'vm_play_free', 'index': 0, 'exerted': False},
                                         {'kind': 'vm_play_free', 'index': 2, 'exerted': False}])
        s = self.drain(self.pick(s, kind='vm_play_free', index=0))
        self.assertEqual((self.board(s, 0), s.players[0].ready_ink),
                         (['Gadget Hackwrench - Resourceful Mechanic', 'Magic Mirror'], 0))

    def test_gadget_mechanic_well_supplied_gives_your_characters_with_support_plus_1_lore(self):
        # "Your characters with Support get +1 ◊": your side only, and Support gained later counts (6.4.2.3).
        fauna, crutch = self.C('Fauna - Good-Natured Fairy'), self.C("Tiny Tim's Crutch")   # Support 2/1/1; grants Support
        s = self.scenario(boards=[[self.C('Gadget Hackwrench - Resourceful Mechanic'), fauna, self.FRED, crutch], [fauna]])
        self.assertEqual([self.lore(s, uid) for uid in (2, 3, 5)], [2, 1, 1])
        s = self.pick(s, kind='activate', source=4)
        s = self.pick(s, kind='resolve_action', target=3)
        self.assertEqual((self.kw(s, 3), self.lore(s, 3)), ({'Support': 1}, 2))

    # ---- Gadget's Goggles --------------------------------------------------------------------
    def test_gadgets_goggles_puts_one_of_the_top_2_on_top_and_the_other_on_the_bottom(self):
        # "⟳, 1 ⬡ — Look at the top 2 cards of your deck. Put one on the top of your deck and the other on the bottom."
        # Item abilities can be used the turn it's played (6.3.1.2); the ink cost is paid in full (1.5.3).
        goggles = self.C("Gadget's Goggles")
        s = self.scenario(hands=[[goggles], []], ink=(3, 0), decks=[[self.FRED, self.RAVEN, self.BAGHEERA], []])
        s = self.play(s)
        s = self.pick(s, kind='activate', source=1)
        s = self.pick(self.pick(s, kind='resolve_action'), kind='vm_look_finish')
        self.assertEqual(self.kinds(s, 'vm_look_top'), [{'kind': 'vm_look_top', 'index': 0}, {'kind': 'vm_look_top', 'index': 1}])
        s = self.drain(self.pick(s, kind='vm_look_top', index=1))
        self.assertEqual(self.labels(s.players[0].deck),
                         ['Diablo - Watchful Raven', 'Bagheera - Cautious Explorer', 'Donald Duck - Nephew Fred'])
        self.assertEqual((s.players[0].ready_ink, self.card(s, 1).ready), (0, False))
        s = self.scenario(boards=[[goggles], []], ink=(0, 0), decks=[[self.FRED, self.RAVEN], []])
        self.assertFalse(self.has(s, kind='activate'))

    # ---- Gaetan Moliere - Clever Burrower ----------------------------------------------------
    def test_gaetan_unearth_may_draw_2_then_choose_and_discard_2(self):
        # "Whenever this character quests, you may draw 2 cards, then choose and discard 2 cards." (6.1.4)
        gaetan = self.C('Gaetan Moliere - Clever Burrower')
        s = self.scenario(hands=[[self.FRED], []], boards=[[gaetan], []], decks=[[self.DISTRACT, self.RAVEN, self.BAGHEERA], []])
        s = self.pick(s, kind='quest', source=1)
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual((self.labels(declined.players[0].hand), len(declined.players[0].deck)), (['Donald Duck - Nephew Fred'], 3))
        s = self.accept(s)
        self.assertEqual(sorted(a['indices'] for a in self.kinds(s, 'discard_choice')), [[0, 1], [0, 2], [1, 2]])
        s = self.pick(s, kind='discard_choice', indices=[1, 2])
        self.assertEqual(self.labels(s.players[0].hand), ['Donald Duck - Nephew Fred'])
        self.assertEqual(self.labels(s.players[0].discard), ['Distract', 'Diablo - Watchful Raven'])

    # ---- Game Preserve - Protected Land -------------------------------------------------------
    def test_game_preserve_has_evasive_only_while_a_character_with_evasive_is_here(self):
        # "While there's a character with Evasive here, this location gains Evasive" (6.1.13.5; Evasive 8.6).
        preserve, flotsam, slick = self.C('Game Preserve - Protected Land'), self.C('Flotsam - Slippery as an Eel'), self.C('Frozone - Super Slick')
        s = self.scenario(boards=[[preserve, {'card': flotsam, 'location': 1, 'dry': True}], [self.RAVEN, slick]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        self.assertEqual(self.kw(s, 1), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual([a for a in self.kinds(s, 'challenge') if a['target'] == 1], [{'kind': 'challenge', 'source': 4, 'target': 1}])
        s = self.scenario(boards=[[preserve, flotsam], [self.RAVEN]], ink=(1, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        self.assertEqual(self.kw(s, 1), {})                                     # Flotsam is not here yet
        s = self.pick(s, kind='move', source=2, target=1)
        self.assertEqual(self.kw(s, 1), {'Evasive': 1})

    # ---- Gantu - Hamsterviel's Accomplice ----------------------------------------------------
    def test_gantu_easy_target_must_choose_and_discard_a_card(self):
        # "When you play this character, choose and discard a card." Mandatory (no "may"); the player chooses.
        s = self.scenario(hands=[[self.C("Gantu - Hamsterviel's Accomplice"), self.FRED, self.DISTRACT], []], ink=(1, 0))
        s = self.play(s, 0)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': None}])
        s = self.pick(s, kind='resolve')
        s = self.pick(s, kind='discard_choice', indices=[1])
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)),
                         (['Donald Duck - Nephew Fred'], ['Distract']))

    # ---- Gaston - Created by the Vine ---------------------------------------------------------
    def test_gaston_created_by_the_vine_gives_your_floodborn_characters_plus_1_strength(self):
        # "Your Floodborn characters get +1 ¤": includes himself (no "other"); not opposing ones; copies stack.
        gaston, li_shang = self.C('Gaston - Created by the Vine'), self.C('Li Shang - Valiant Leader')   # both Floodborn
        s = self.scenario(boards=[[gaston, li_shang, self.FRED], [li_shang]])
        self.assertEqual([self.strength(s, uid) for uid in (1, 2, 3, 4)], [3, 10, 2, 9])
        s = self.scenario(boards=[[gaston, gaston], []])
        self.assertEqual([self.strength(s, uid) for uid in (1, 2)], [4, 4])

    # ---- Gaston - Frightful Bully ------------------------------------------------------------
    def test_gaston_frightful_bully_top_that_chosen_opposing_character_adventurous_during_their_next_turn(self):
        # "Whenever this character quests, if there's a card under him, chosen opposing character can't challenge and
        # must quest if able during their next turn." = Adventurous 8.16.2/8.16.3; condition checked on resolution (6.2.4).
        gaston = self.C('Gaston - Frightful Bully')
        s = self.scenario(boards=[[{'card': gaston, 'dry': True, 'under': [{'card': self.DISTRACT}]},
                                   {'card': self.FRED, 'ready': False, 'dry': True}], [self.RAVEN, self.WARD]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'target': 3}])   # mandatory; Ward excluded
        s = self.end_turn(self.pick(s, kind='resolve', target=3))
        self.assertFalse(self.has(s, kind='challenge', source=3))
        self.assertTrue(self.has(s, kind='challenge', source=4))
        self.assertFalse(self.has(s, kind='end'))
        s = self.pick(s, kind='quest', source=3)
        self.assertTrue(self.has(s, kind='end'))
        s = self.end_turn(self.end_turn(self.end_turn(s)))
        self.assertEqual(self.kw(s, 3), {})                                     # only during that next turn
        s = self.scenario(boards=[[gaston], [self.RAVEN]], decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ---- Gaston - Superior Archer -------------------------------------------------------------
    def test_gaston_superior_archer_may_banish_chosen_character_with_5_strength_or_more(self):
        # "you may banish chosen character with 5 ¤ or more": limiter 6.1.3.1 Example B; current strength counts (6.6.1).
        s = self.scenario(hands=[[self.C('Gaston - Superior Archer')], []], boards=[[self.SOLDIERS, self.FRED],
                                                                                    [self.RAVEN, self.SOLDIERS, self.BAGHEERA]],
                          ink=(5, 0))
        s = self.play(s)
        self.assertEqual([a.get('target', 'skip') for a in self.legal(s)], [1, 4, 'skip'])
        banished = self.pick(s, kind='resolve', target=4)
        self.assertEqual(self.labels(banished.players[1].discard), ['Card Soldiers - Full Deck'])
        self.assertEqual(self.pick(s, kind='resolve', skip=True).players[1].discard, [])
        s = self.scenario(hands=[[self.C('Force of a Great Typhoon'), self.C('Gaston - Superior Archer')], []],
                          boards=[[self.RAVEN], [self.FRED]], ink=(5, 0))
        s = self.pick(self.pick(s, kind='sing', source=1), kind='resolve_action', target=2)   # Fred is now 7 ¤
        s = self.play(s, 0)
        self.assertTrue(self.has(s, kind='resolve', target=2))

    # ---- Gazelle - Ballad Singer --------------------------------------------------------------
    def test_gazelle_ballad_singer_crowd_favorite_puts_a_song_from_your_discard_on_top_of_your_deck(self):
        # "you may put a song card from your discard on the top of your deck" (6.1.4; deck index 0 is the top).
        s = self.scenario(hands=[[self.C('Gazelle - Ballad Singer')], []], ink=(5, 0), decks=[[self.FRED], []],
                          discards=[[self.DISTRACT, self.C('Four Dozen Eggs')], [self.C('Force of a Great Typhoon')]])
        s = self.play(s)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.accept(s)
        self.assertEqual(self.legal(s), [{'kind': 'vm_zone_card', 'index': 1}])   # the song only, your discard only
        s = self.pick(s, kind='vm_zone_card', index=1)
        self.assertEqual(self.labels(s.players[0].deck), ['Four Dozen Eggs', 'Donald Duck - Nephew Fred'])

    # ---- Genie - Magical Researcher -----------------------------------------------------------
    def test_genie_magical_researcher_gets_plus_1_lore_for_each_card_under_him(self):
        # "This character gets +1 ◊ for each card under him" (6.1.8); Boost 1 adds one (8.4.1).
        genie = self.C('Genie - Magical Researcher')
        s = self.scenario(boards=[[{'card': genie, 'dry': True, 'under': [{'card': self.DISTRACT}, {'card': self.DISTRACT}]}, genie], []],
                          ink=(1, 0), decks=[[self.FRED] * 3, []])
        self.assertEqual((self.lore(s, 1), self.lore(s, 2)), (3, 1))
        s = self.pick(s, kind='boost', source=2)
        self.assertEqual(self.lore(s, 2), 2)
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(s.players[0].lore, 3)

    # ---- Genie - Of the Lamp ----------------------------------------------------------------
    def test_genie_of_the_lamp_gives_your_other_characters_plus_2_strength_while_exerted(self):
        # "While this character is exerted, your other characters get +2 ¤" (6.1.13.5, 6.1.6).
        s = self.scenario(boards=[[self.C('Genie - Of the Lamp'), self.FRED], [self.RAVEN]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        self.assertEqual([self.strength(s, uid) for uid in (1, 2, 3)], [2, 2, 3])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual([self.strength(s, uid) for uid in (1, 2, 3)], [2, 4, 3])
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 4)                                # still exerted on the opponent's turn
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 2), 2)                                # readied

    # ---- Genie - Supportive Friend ------------------------------------------------------------
    def test_genie_supportive_friend_three_wishes_may_shuffle_himself_into_your_deck_to_draw_3(self):
        # 6.1.5.1 Example B is this card: "[A] to [B]": if he is shuffled in, draw 3; declining does neither.
        genie = self.C('Genie - Supportive Friend')
        s = self.scenario(boards=[[genie], []], decks=[[self.FRED, self.RAVEN, self.DISTRACT, self.DISTRACT], []])
        s = self.pick(s, kind='quest', source=1)
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual((self.board(declined, 0), declined.players[0].hand), (['Genie - Supportive Friend'], []))
        s = self.drain(self.accept(s))
        self.assertEqual((self.board(s, 0), len(s.players[0].hand), len(s.players[0].deck), s.players[0].lore), ([], 3, 2, 1))
        self.assertEqual(sorted(self.labels(s.players[0].hand + s.players[0].deck)),
                         ['Diablo - Watchful Raven', 'Distract', 'Distract', 'Donald Duck - Nephew Fred', 'Genie - Supportive Friend'])

    # ---- Get to Safety! -----------------------------------------------------------------------
    def test_get_to_safety_plays_a_location_from_your_discard_free_then_draws_with_sleepy_hollow(self):
        # "Play a location with cost 3 or less from your discard for free. Then, if you have a location named Sleepy
        # Hollow in play, draw a card." Mandatory play (no "may"), 6.1.7, 6.7.8 (this exact example).
        hollow, agrabah, falls = (self.C('Sleepy Hollow - The Bridge'), self.C('Agrabah - Marketplace'),
                                  self.C('Paradise Falls - Exotic Destination'))     # cost 3, 3, 4
        s = self.scenario(hands=[[self.C('Get to Safety!')], []], ink=(1, 0), decks=[[self.FRED, self.RAVEN], []],
                          discards=[[hollow, agrabah, falls, self.DISTRACT], []])
        s = self.pick(self.play(s), kind='resolve_action')
        self.assertEqual(self.legal(s), [{'kind': 'vm_play_free', 'index': 0, 'exerted': False},
                                         {'kind': 'vm_play_free', 'index': 1, 'exerted': False}])
        hollow_played = self.drain(self.pick(s, kind='vm_play_free', index=0))
        self.assertEqual((self.board(hollow_played, 0), self.labels(hollow_played.players[0].hand), hollow_played.players[0].ready_ink),
                         (['Sleepy Hollow - The Bridge'], ['Donald Duck - Nephew Fred'], 0))
        agrabah_played = self.drain(self.pick(s, kind='vm_play_free', index=1))
        self.assertEqual((self.board(agrabah_played, 0), agrabah_played.players[0].hand), (['Agrabah - Marketplace'], []))
        # An opponent's Sleepy Hollow is not "you have".
        s = self.scenario(hands=[[self.C('Get to Safety!')], []], boards=[[], [hollow]], ink=(1, 0), decks=[[self.FRED], []],
                          discards=[[agrabah], []])
        s = self.drain(self.play(s))
        self.assertEqual(s.players[0].hand, [])

    # ---- Ghostly Tale --------------------------------------------------------------------------
    def test_ghostly_tale_exerts_all_opposing_characters_with_2_strength_or_less_ward_included(self):
        # "Exert all opposing characters with 2 ¤ or less": no choice (6.1.3), so Ward doesn't protect (8.15.2),
        # and nothing is recorded as chosen (B3 fix).
        s = self.scenario(hands=[[self.C('Ghostly Tale')], []], boards=[[self.FRED], [self.FRED, self.RAVEN, self.WARD]], ink=(4, 0))
        s = self.play(s)
        self.assertEqual(self.legal(s), [{'kind': 'resolve_action', 'target': None}])
        s = self.drain(s)
        self.assertEqual([self.card(s, uid).ready for uid in (1, 2, 3, 4)], [True, False, True, False])
        self.assertEqual([h for h in s.history if h['event'] == 'chosen'], [])


if __name__ == '__main__':
    unittest.main()
