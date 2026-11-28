"""Card-by-card audit, batch 12 (Grimorum Arcanorum .. Hermes - Harried Messenger).

Each test runs one printed ability of a real Core card in the Python engine and checks the
result against the official rules (references/rules-2026-10.txt). Only behaviour that follows
the rules is pinned here. Python deviations found by this audit are described in
data/audit-notes/12.json, not pinned.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_12

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import LAB
from engine import Engine
from rules_catalog import load_catalog

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
BATCH = [
    'Grimorum Arcanorum', 'Grumpy - Soreheaded Miner', 'Gurgi - Apple Lover', 'Gwythaint - Savage Hunter',
    'Gyro-Evac', 'Hades - Infernal Schemer', 'Hades - Looking for a Deal', 'Hades - Meticulous Schemer',
    'Hamish, Hubert & Harris - Making Mischief', 'Hamish, Hubert & Harris - Troublemaking Triplets',
    'Hamm - Piggy Bank', "Hana's Inkcaster", "Hand-in-the-Box - Sid's Toy", 'Hans - Brazen Manipulator',
    'Hans - Noble Scoundrel', 'Happy - Joyful Adventurer', 'He Hurled His Thunderbolt',
    'Headless Manhorse - Manny', 'Heal What Has Been Hurt', 'Heart of Te Fiti', 'HeiHei - At the Crosswalk',
    'HeiHei - Bumbling Rooster', 'HeiHei - Created by the Vine', 'HeiHei - Persistent Presence',
    'Helga Sinclair - No Backup Needed', 'Helga Sinclair - Prepared for Anything', 'Hen Wen - Prophetic Pig',
    "Hen Wen's Visions", 'Henry J. Waternoose III - Chief Executive Officer', 'Hera - Created by the Vine',
    'Hercules - Beloved Hero', 'Hercules - Mighty Leader', 'Hercules - Spectral Demigod',
    'Hercules - True Hero', 'Hercules - Young Rescuer', 'Hermes - Harried Messenger',
]

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Helpers:
    """Scenario helpers shared by the tests."""

    def setup_ids(self):
        self.e = engine()
        self.id = {d['label']: k for k, d in self.e.cards.items()}
        # Plain cards used as bystanders.
        self.vanilla = self.id['Happy - Joyful Adventurer']        # 3/3, lore 1, cost 2, no text
        self.big = self.id['Headless Manhorse - Manny']           # 5/10, lore 1, cost 6, no text
        self.warded = self.id['Hades - Meticulous Schemer']       # Ward, 5/5
        self.evasive = self.id['Hamish, Hubert & Harris - Troublemaking Triplets']  # Evasive 3/3

    def scen(self, hands=None, boards=None, decks=None, discards=None, ink=(0, 0), lore=(0, 0)):
        discards = discards or [[], []]
        decks = decks if decks is not None else [[self.vanilla] * 3, [self.vanilla] * 3]
        full = [list(discards[i]) + list(decks[i]) for i in range(2)]
        s = self.e.scenario(hands=hands, boards=boards, decks=full, ink=ink, lore=lore)
        for i in range(2):
            n = len(discards[i])
            s.players[i].discard = s.players[i].deck[:n]
            s.players[i].deck = s.players[i].deck[n:]
        return s

    def acts(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def step(self, s, action):
        return self.e.step(s, action)

    def take(self, s, **match):
        """Take the first legal action whose fields match."""
        for a in self.acts(s):
            if all(a.get(k) == v for k, v in match.items()):
                return self.step(s, a)
        raise AssertionError(f'no action {match} in {self.acts(s)}')

    def accept(self, s):
        return self.step(s, next(a for a in self.acts(s) if not a.get('skip')))

    def decline(self, s):
        return self.step(s, next(a for a in self.acts(s) if a.get('skip')))

    def drain(self, s):
        """Resolve every pending choice and bag item with the first legal option."""
        while s.pending or s.bag or s.selection:
            s = self.step(s, self.acts(s)[0])
        return s

    def end_turn(self, s):
        s = self.step(s, {'kind': 'end'})
        while s.bag or s.pending or s.selection:
            s = self.step(s, self.acts(s)[0])
        return s

    def label(self, cid):
        return self.e.cards[cid]['label']

    def labels(self, cards):
        return [self.label(c) for c in cards]

    def kw(self, s, b):
        return self.e.keywords(s, b)


class AuditBatch12(Helpers, unittest.TestCase):
    def setUp(self):
        self.setup_ids()

    # ---------- card data ----------
    def test_card_data_and_keywords_match_printed_cards(self):
        """Rules 5.2-5.6 / 8.1: cost, inkable, type, classifications, stats, move cost and keywords."""
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        for label in BATCH:
            p, d = printed[label], self.e.cards[self.id[label]]
            with self.subTest(card=label):
                self.assertEqual(d['type'], p['type'])
                self.assertEqual(d['cost'], p['cost'])
                self.assertEqual(d['inkable'], p['inkable'])
                self.assertEqual(d['classifications'], p['subtypes'])
                for stat in ('strength', 'willpower', 'lore', 'move_cost'):
                    self.assertEqual(d[stat], p[stat] or 0, stat)
                printed_kw = {a['k']: a['num'] or 1 for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(d['keywords'], printed_kw)


    # ---------- Grimorum Arcanorum ----------
    def test_grimorum_doctrina_adducere_lore_per_opposing_character_exerted_during_your_turn(self):
        """6.2.1 one trigger per character; 6.1.13.1 During your turn; 'becomes exerted' needs a ready character."""
        grim, elsa, tale = self.id['Grimorum Arcanorum'], self.id['Elsa - Snow Queen'], self.id['Ghostly Tale']
        exerted = {'card': self.vanilla, 'ready': False, 'dry': True}
        s = self.scen(boards=[[grim, elsa], [self.vanilla, dict(exerted)]])
        s = self.take(s, kind='activate', source=2)
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [3, 4])
        done = self.drain(self.take(s, target=3))
        self.assertEqual(done.players[0].lore, 1)
        already = self.drain(self.take(s, target=4))      # already exerted: doesn't "become" exerted
        self.assertEqual(already.players[0].lore, 0)
        weak = [self.id['HeiHei - Created by the Vine'], self.id['HeiHei - Persistent Presence'], self.big]
        s = self.scen(hands=[[tale], []], boards=[[grim], weak], ink=(10, 0))
        s = self.drain(self.take(s, kind='play'))
        self.assertEqual(s.players[0].lore, 2)              # two opposing characters exerted
        s = self.scen(boards=[[grim, self.vanilla], [self.vanilla]])
        self.assertEqual(self.take(s, kind='quest', source=2).bag, [])     # own character
        s.active = 1
        s = self.take(s, kind='quest', source=3)            # opponent's turn
        self.assertEqual((s.bag, s.players[0].lore), ([], 0))

    def test_grimorum_celeritas_only_your_demona_gains_rush(self):
        """6.4.1 static; 8.9.1 Rush; 'your characters named Demona'."""
        grim, demona = self.id['Grimorum Arcanorum'], self.id['Demona - Imperious Spellcaster']
        target = {'card': self.vanilla, 'ready': False, 'dry': True}
        s = self.scen(hands=[[demona, self.vanilla], []], boards=[[grim], [dict(target)]], ink=(5, 0))
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertEqual(self.acts(s, 'challenge'), [{'kind': 'challenge', 'source': 3, 'target': 2}])
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertEqual([a['source'] for a in self.acts(s, 'challenge')], [3])  # the new Happy can't
        s = self.scen(boards=[[grim], [{'card': self.id['Demona - Betrayer of the Clan'], 'dry': False}]])
        self.assertNotIn('Rush', self.kw(s, s.players[1].board[0]))

    # ---------- Gurgi - Apple Lover ----------
    def test_gurgi_happy_day_may_remove_up_to_2_from_chosen_character(self):
        """6.1.4 may; 6.1.3 'up to' includes 0; 8.15.1 Ward; 6.1.6 he may choose himself."""
        gurgi = self.id['Gurgi - Apple Lover']
        s = self.scen(hands=[[gurgi], []], ink=(2, 0),
                      boards=[[{'card': self.big, 'damage': 3, 'dry': True}],
                              [{'card': self.big, 'damage': 5, 'dry': True}, {'card': self.warded, 'damage': 2, 'dry': True}]])
        s = self.take(s, kind='play')
        options = self.acts(s)
        self.assertTrue(any(a.get('skip') for a in options))
        self.assertEqual(sorted({a['target'] for a in options if not a.get('skip')}), [1, 2, 4])  # not Ward (3)
        self.assertEqual([a['amount'] for a in options if a.get('target') == 2], [0, 1, 2])
        self.assertEqual(self.take(s, target=2, amount=2).players[1].board[0].damage, 3)
        self.assertEqual(self.decline(s).players[0].board[0].damage, 3)

    # ---------- Gwythaint - Savage Hunter ----------
    def test_gwythaint_swooping_strike_opponent_exerts_one_of_their_ready_characters(self):
        """Mandatory; the opponent chooses (Ward limits only an opponent's choice, 8.15.1); ready only."""
        gwy, grim = self.id['Gwythaint - Savage Hunter'], self.id['Grimorum Arcanorum']
        s = self.scen(boards=[[grim, gwy], [self.vanilla, {'card': self.vanilla, 'ready': False, 'dry': True}, self.warded]])
        s = self.take(s, kind='quest', source=2)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.selection['player'], 1)
        self.assertEqual(self.acts(s), [{'kind': 'vm_choose', 'target': 3}, {'kind': 'vm_choose', 'target': 5}])
        s = self.drain(self.take(s, target=5))
        self.assertEqual([b.ready for b in s.players[1].board], [True, False, False])
        self.assertEqual(s.players[0].lore, 2 + 1)          # quest 2, then Grimorum's trigger
        s = self.scen(boards=[[gwy], [{'card': self.vanilla, 'ready': False, 'dry': True}]])
        s = self.drain(self.take(s, kind='quest', source=1))
        self.assertEqual((s.players[0].lore, s.players[1].board[0].ready), (2, False))

    # ---------- Gyro-Evac ----------
    def test_gyro_evac_take_her_up_own_character_evasive_until_your_next_turn(self):
        """6.3.1.2 items can use abilities the turn played; 1.5.3 ink paid in full; 6.1.13.3 Until."""
        gyro = self.id['Gyro-Evac']
        s = self.scen(hands=[[gyro], []], boards=[[self.vanilla], [self.vanilla]], ink=(4, 0))
        s = self.drain(self.take(s, kind='play'))
        s = self.take(s, kind='activate', effect=0)
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertEqual(self.acts(s), [{'kind': 'resolve_action', 'target': 1}])  # yours only
        s = self.drain(self.take(s, target=1))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[0]), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[0]), {})
        s = self.scen(boards=[[gyro, self.vanilla], []], ink=(0, 0))
        self.assertEqual([a['effect'] for a in self.acts(s, 'activate')], [1])  # 1 ink can't be paid

    def test_gyro_evac_crash_landing_banish_to_make_each_player_lose_2(self):
        """Banish this item is a cost (6.3.1); 1.11.1 lore can't go below 0; each player."""
        gyro = self.id['Gyro-Evac']
        s = self.scen(boards=[[gyro], [self.vanilla]], lore=(1, 7))
        s = self.drain(self.take(s, kind='activate', effect=1))
        self.assertEqual([p.lore for p in s.players], [0, 5])
        self.assertEqual((s.players[0].board, self.labels(s.players[0].discard)), ([], ['Gyro-Evac']))

    # ---------- Hades - Infernal Schemer ----------
    def test_hades_infernal_schemer_puts_opposing_character_into_their_inkwell_ready(self):
        """6.1.4 may; 8.15.1 Ward; 7.5.2 facedown and ready; 5.1.1.7 the stack goes with it."""
        hades, herc = self.id['Hades - Infernal Schemer'], self.id['Hercules - Spectral Demigod']
        stacked = {'card': herc, 'dry': True, 'under': [{'card': self.vanilla, 'faceup': False}]}
        s = self.scen(hands=[[hades], []], boards=[[], [stacked, self.warded]], ink=(7, 2))
        s = self.take(s, kind='play')
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'target': 1},
                                        {'kind': 'resolve', 'index': 0, 'skip': True}])
        done = self.take(s, target=1)
        p1 = done.players[1]
        self.assertEqual(self.labels([b.card for b in p1.board]), ['Hades - Meticulous Schemer'])
        self.assertEqual((len(p1.inkwell), p1.ready_ink, p1.discard), (4, 4, []))
        self.assertEqual(len(self.decline(s).players[1].board), 2)

    # ---------- Hades - Looking for a Deal ----------
    def test_hades_looking_for_a_deal_their_player_chooses_bottom_or_you_draw_2(self):
        """6.1.5.1 'If you do'; 6.1.16.1 unless; that character's player decides; 5.1.1.7."""
        hades, herc = self.id['Hades - Looking for a Deal'], self.id['Hercules - Spectral Demigod']
        stacked = {'card': herc, 'dry': True, 'under': [{'card': self.big, 'faceup': False}]}
        s = self.scen(hands=[[hades], []], boards=[[], [stacked, self.warded]], ink=(5, 0),
                      decks=[[self.vanilla] * 3, [self.evasive]])
        s = self.take(s, kind='play')
        s = self.accept(s)
        self.assertEqual(self.acts(s), [{'kind': 'vm_choice_target', 'target': 1}])  # Ward excluded
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.selection['player'], 1)
        refused = self.drain(self.take(s, accept=False))
        self.assertEqual((len(refused.players[0].hand), len(refused.players[1].board)), (2, 2))
        bottom = self.drain(self.take(s, accept=True))
        self.assertEqual(len(bottom.players[0].hand), 0)
        self.assertEqual(self.labels(bottom.players[1].deck)[1:], ['Hercules - Spectral Demigod', 'Headless Manhorse - Manny'])

    # ---------- Hamish, Hubert & Harris - Making Mischief ----------
    def test_hamish_making_mischief_may_enter_exerted_and_clever_trap(self):
        """STAY QUIET may; CLEVER TRAP 6.2.4 'if' checked at resolution; 8.15.1; only the start-of-turn ready."""
        ham = self.id['Hamish, Hubert & Harris - Making Mischief']
        s = self.scen(hands=[[ham], []], boards=[[], [{'card': self.vanilla, 'ready': False, 'dry': True}, self.warded]], ink=(3, 0))
        self.assertEqual([a['exerted'] for a in self.acts(s, 'play')], [False, True])
        s = self.drain(self.take(s, kind='play', exerted=True))
        s = self.step(s, {'kind': 'end'})
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'target': 1}])
        s = self.drain(self.take(s, target=1))
        self.assertEqual((s.active, s.players[1].board[0].ready), (1, False))  # their ready step skipped it
        s = self.end_turn(self.end_turn(s))
        self.assertTrue(s.players[1].board[0].ready)        # their following turn readies it
        s = self.scen(boards=[[ham], [{'card': self.vanilla, 'ready': False, 'dry': True}]])
        s = self.step(s, {'kind': 'end'})
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ---------- Hamm - Piggy Bank ----------
    def test_hamm_loose_change_next_character_this_turn_costs_1_less(self):
        """6.3.1.1 exert cost needs a dry character; 4.3.6 next character only; this turn (6.1.13.4)."""
        hamm, grim = self.id['Hamm - Piggy Bank'], self.id['Grimorum Arcanorum']
        self.assertEqual(self.acts(self.scen(boards=[[{'card': hamm, 'dry': False}], []]), 'activate'), [])
        happy = self.e.cards[self.vanilla]
        s = self.scen(hands=[[grim, self.vanilla, self.vanilla], []], boards=[[hamm, hamm], []], ink=(4, 0))
        s = self.drain(self.take(s, kind='activate', source=1))
        s = self.drain(self.take(s, kind='activate', source=2))
        self.assertEqual(self.e.play_cost(s, happy), 0)     # two uses add up
        s = self.drain(self.take(s, kind='play', index=0))  # an item doesn't use it
        self.assertEqual(self.e.play_cost(s, happy), 0)
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertEqual(self.e.play_cost(s, happy), 2)     # used by that character
        s = self.scen(hands=[[self.vanilla], []], boards=[[hamm], []], ink=(2, 0))
        s = self.end_turn(self.end_turn(self.drain(self.take(s, kind='activate', source=1))))
        self.assertEqual(self.e.play_cost(s, happy), 2)     # expired with the turn

    def test_hamm_discount_is_used_by_a_character_played_for_free(self):
        """4.3.6 Example A: the modifier applies to the next character even with an alternate cost."""
        hamm, box = self.id['Hamm - Piggy Bank'], self.id["Hand-in-the-Box - Sid's Toy"]
        s = self.scen(hands=[[box, self.vanilla], []], boards=[[hamm], []], ink=(2, 0), discards=[[hamm], []])
        s = self.drain(self.take(s, kind='activate', source=1))
        s = self.drain(self.take(s, kind='play_rule'))
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.vanilla]), 2)

    # ---------- Hana's Inkcaster ----------
    def test_hanas_inkcaster_heal_up_to_2_and_resist_only_with_a_card_under(self):
        """6.1.3 up to; 6.1.16.2 If; 6.1.13.3 until the start of your next turn; 8.15.1 Ward."""
        hana, herc = self.id["Hana's Inkcaster"], self.id['Hercules - Spectral Demigod']
        stacked = {'card': herc, 'dry': True, 'damage': 2, 'under': [{'card': self.vanilla, 'faceup': False}]}
        s = self.scen(boards=[[hana, stacked, {'card': self.big, 'damage': 3, 'dry': True}],
                              [{'card': self.warded, 'damage': 1, 'dry': True}]])
        s = self.take(s, kind='activate', source=1)
        self.assertEqual(sorted({a['target'] for a in self.acts(s)}), [2, 3])
        none_removed = self.drain(self.take(s, target=2, amount=0))
        self.assertEqual(self.kw(none_removed, none_removed.players[0].board[1]).get('Resist'), 1)
        plain = self.drain(self.take(s, target=3, amount=2))
        self.assertEqual((plain.players[0].board[2].damage, self.kw(plain, plain.players[0].board[2])), (1, {}))
        s = self.drain(self.take(s, target=2, amount=2))
        self.assertEqual(s.players[0].board[1].damage, 0)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[1]).get('Resist'), 1)
        s = self.end_turn(s)
        self.assertNotIn('Resist', self.kw(s, s.players[0].board[1]))

    # ---------- Hand-in-the-Box - Sid's Toy ----------
    def test_hand_in_the_box_spring_loaded_toy_from_your_discard_to_bottom_plays_it_free(self):
        """1.5.5 alternate cost paid in full; only Toy character cards of your own discard."""
        box, hamm = self.id["Hand-in-the-Box - Sid's Toy"], self.id['Hamm - Piggy Bank']
        s = self.scen(hands=[[box], []], discards=[[self.vanilla, hamm], []], decks=[[self.big], []])
        rules = self.acts(s, 'play_rule')
        self.assertEqual([a['bottom_cost_index'] for a in rules], [1])
        s = self.drain(self.step(s, rules[0]))
        p = s.players[0]
        self.assertEqual(self.labels([b.card for b in p.board]), ["Hand-in-the-Box - Sid's Toy"])
        self.assertEqual(self.labels(p.deck), ['Headless Manhorse - Manny', 'Hamm - Piggy Bank'])
        self.assertEqual(self.labels(p.discard), ['Happy - Joyful Adventurer'])
        s = self.scen(hands=[[box], []], discards=[[self.vanilla], [hamm]])
        self.assertEqual(self.acts(s, 'play_rule'), [])

    # ---------- Hans - Brazen Manipulator ----------
    def test_hans_jostling_for_power_kings_and_queens_cannot_quest(self):
        """6.4.1 static on every player's King and Queen characters; questing only."""
        hans, king, hera = self.id['Hans - Brazen Manipulator'], self.id['Fergus - King of DunBroch'], self.id['Hera - Created by the Vine']
        s = self.scen(boards=[[hans, king, self.vanilla, hera], [king, {'card': self.vanilla, 'ready': False, 'dry': True}]])
        self.assertEqual([a['source'] for a in self.acts(s, 'quest')], [1, 3])
        self.assertIn(2, [a['source'] for a in self.acts(s, 'challenge')])
        s.active = 1
        self.assertEqual(self.acts(s, 'quest'), [])

    def test_hans_growing_influence_2_lore_if_an_opponent_has_2_ready_characters(self):
        """3.2.1.4 start of turn; 6.2.4 'if' checked at resolution; characters only."""
        hans = self.id['Hans - Brazen Manipulator']
        def lore_at_my_start(opp_board):
            s = self.scen(boards=[[hans], opp_board])
            s.active, s.turn = 1, 2
            return self.end_turn(s).players[0].lore
        self.assertEqual(lore_at_my_start([self.vanilla, self.warded]), 2)
        self.assertEqual(lore_at_my_start([self.vanilla, {'card': self.vanilla, 'ready': False, 'dry': True}]), 0)
        self.assertEqual(lore_at_my_start([self.vanilla, self.id['Gyro-Evac']]), 0)

    # ---------- Hans - Noble Scoundrel ----------
    def test_hans_noble_scoundrel_lore_if_any_princess_or_queen_in_play(self):
        """6.2.4 'if' checked at resolution; any player's Princess or Queen character."""
        hans = self.id['Hans - Noble Scoundrel']
        def lore(boards):
            s = self.scen(hands=[[hans], []], boards=boards, ink=(3, 0))
            return self.drain(self.take(s, kind='play')).players[0].lore
        self.assertEqual(lore([[], [self.id['Aurora - Regal Princess']]]), 1)
        self.assertEqual(lore([[self.id['Hera - Created by the Vine']], []]), 1)
        self.assertEqual(lore([[self.vanilla], [self.vanilla]]), 0)

    # ---------- He Hurled His Thunderbolt ----------
    def test_he_hurled_his_thunderbolt_4_damage_and_your_deities_challenger_2(self):
        """6.1.2 both effects; 8.15.1; 6.4.2.2 applied to Deities in play; 8.5.1; 6.1.13.4 this turn."""
        bolt, hermes, sd = self.id['He Hurled His Thunderbolt'], self.id['Hermes - Harried Messenger'], self.id['Hercules - Spectral Demigod']
        s = self.scen(hands=[[bolt, hermes], []], ink=(7, 0),
                      boards=[[sd, self.vanilla], [{'card': self.big, 'ready': False, 'dry': True}, self.warded, hermes]])
        s = self.take(s, kind='play', index=0)
        self.assertEqual([a['target'] for a in self.acts(s)], [1, 2, 3, 5])  # Ward (4) excluded
        s = self.drain(self.take(s, target=3))
        self.assertEqual(s.players[1].board[0].damage, 4)
        self.assertEqual([self.kw(s, b).get('Challenger') for b in s.players[0].board], [2, None])
        self.assertIsNone(self.kw(s, s.players[1].board[2]).get('Challenger'))  # opposing Deity
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertIsNone(self.kw(s, s.players[0].board[-1]).get('Challenger'))  # played afterwards
        s = self.drain(self.take(s, kind='challenge', source=1, target=3))
        self.assertEqual(s.players[1].board[0].damage, 6)    # 0 strength + Challenger +2
        s = self.end_turn(s)
        self.assertIsNone(self.kw(s, s.players[0].board[0]).get('Challenger'))

    # ---------- Heal What Has Been Hurt ----------
    def test_heal_what_has_been_hurt_up_to_3_then_draw(self):
        """5.4.4.2 singing (cost 3); 6.1.3 up to; 6.1.2 the draw happens even with no target."""
        heal, hermes = self.id['Heal What Has Been Hurt'], self.id['Hermes - Harried Messenger']
        s = self.scen(hands=[[heal], []], decks=[[self.vanilla], [self.vanilla]],
                      boards=[[{'card': self.big, 'damage': 5, 'dry': True}, hermes], [{'card': self.warded, 'damage': 2, 'dry': True}]])
        s = self.take(s, kind='sing', source=2)
        self.assertEqual([a['amount'] for a in self.acts(s) if a['target'] == 1], [0, 1, 2, 3])
        self.assertNotIn(3, [a['target'] for a in self.acts(s)])
        s = self.drain(self.take(s, target=1, amount=3))
        self.assertEqual((s.players[0].board[0].damage, len(s.players[0].hand)), (2, 1))
        s = self.scen(hands=[[heal], []], ink=(3, 0), decks=[[self.vanilla], [self.vanilla]])
        s = self.drain(self.take(s, kind='play'))
        self.assertEqual(len(s.players[0].hand), 1)

    # ---------- Heart of Te Fiti ----------
    def test_heart_of_te_fiti_create_life_top_card_into_inkwell_exerted(self):
        """1.5.3 2 ink paid in full; 7.5.6 any card, facedown; exerted as written."""
        heart = self.id['Heart of Te Fiti']
        s = self.scen(boards=[[heart], []], ink=(2, 0), decks=[[self.big, self.vanilla], []])
        s = self.drain(self.take(s, kind='activate'))
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, self.label(p.inkwell[-1])), (3, 0, 'Headless Manhorse - Manny'))
        self.assertEqual(self.labels(p.deck), ['Happy - Joyful Adventurer'])
        self.assertEqual(self.acts(s, 'activate'), [])
        self.assertEqual(self.acts(self.scen(boards=[[heart], []], ink=(1, 0)), 'activate'), [])

    # ---------- HeiHei - At the Crosswalk ----------
    def test_heihei_at_the_crosswalk_aimless_wandering_free_move_then_lore_once(self):
        """6.1.13.2 once; 'for free' (6.1.7); 'If you do'; OPEN-RULINGS 1: offered only when the move can be made."""
        hh = self.id['HeiHei - At the Crosswalk']
        l1, l2 = self.id['Agrabah - Marketplace'], self.id["Fat Cat's Club - Seedy Headquarters"]
        s = self.scen(boards=[[l1, l2, {'card': hh, 'dry': True, 'location': 1, 'ready': False}], []])
        s = self.drain(self.take(s, kind='activate', source=3))
        self.assertEqual((s.players[0].board[2].location, s.players[0].lore), (2, 1))
        self.assertEqual(self.acts(s, 'activate'), [])
        self.assertEqual(self.acts(self.scen(boards=[[l1, l2, {'card': hh, 'dry': True}], []]), 'activate'), [])
        self.assertEqual(self.acts(self.scen(boards=[[l1, {'card': hh, 'dry': True, 'location': 1}], []]), 'activate'), [])

    # ---------- HeiHei - Bumbling Rooster ----------
    def test_heihei_bumbling_rooster_ramp_only_if_opponent_has_more_ink(self):
        """6.2.4 'if' checked at resolution; 6.1.4 may; inkwell facedown and exerted."""
        hh = self.id['HeiHei - Bumbling Rooster']
        def run(ink, accept=True):
            s = self.scen(hands=[[hh], []], ink=ink, decks=[[self.big, self.vanilla], []])
            s = self.take(s, kind='play')
            first = self.acts(s)
            if any(a.get('skip') for a in first):
                s = self.accept(s) if accept else self.decline(s)
            s = self.drain(s)
            return first, len(s.players[0].inkwell), s.players[0].ready_ink
        first, ink, ready = run((3, 4))
        self.assertTrue(any(a.get('skip') for a in first))
        self.assertEqual((ink, ready), (4, 0))
        self.assertEqual(run((3, 4), accept=False)[1], 3)
        self.assertEqual(run((3, 3))[0], [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ---------- HeiHei - Created by the Vine ----------
    def test_heihei_created_by_the_vine_moves_1_damage_on_floodborn_quest(self):
        """6.1.4 may; 8.15.1 on both choices; 1.9.2.4 moving isn't dealing (no Resist, no EVER VIGILANT)."""
        hh, hera = self.id['HeiHei - Created by the Vine'], self.id['Hera - Created by the Vine']
        leader, beloved = self.id['Hercules - Mighty Leader'], self.id['Hercules - Beloved Hero']
        s = self.scen(boards=[[hh, {'card': self.big, 'damage': 2, 'dry': True}], [leader, beloved, self.warded]])
        s = self.take(s, kind='quest', source=1)
        options = self.acts(s)
        self.assertTrue(any(a.get('skip') for a in options))
        self.assertNotIn(5, {a.get('target') for a in options} | {a.get('to_target') for a in options})
        for uid in (3, 4):
            done = self.drain(self.take(s, target=2, to_target=uid))
            self.assertEqual(done.players[1].board[uid - 3].damage, 1)
            self.assertEqual(done.players[0].board[1].damage, 1)
        self.assertEqual(len(self.take(self.scen(boards=[[hh, hera], [self.vanilla]]), kind='quest', source=2).bag), 1)
        self.assertEqual(self.take(self.scen(boards=[[hh, self.vanilla], []]), kind='quest', source=2).bag, [])
        s = self.scen(boards=[[hh], [hera]])
        s.active = 1
        self.assertEqual(self.take(s, kind='quest', source=2).bag, [])

    # ---------- HeiHei - Persistent Presence ----------
    def test_heihei_persistent_presence_returns_to_hand_only_from_a_challenge(self):
        """1.8.1.4 banished in a challenge, attacking or defending; not when banished by an action."""
        hh, bolt = self.id['HeiHei - Persistent Presence'], self.id['He Hurled His Thunderbolt']
        s = self.drain(self.take(self.scen(boards=[[hh], [{'card': self.vanilla, 'ready': False, 'dry': True}]]),
                                 kind='challenge', source=1, target=2))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].discard), (['HeiHei - Persistent Presence'], []))
        s = self.drain(self.take(self.scen(boards=[[self.vanilla], [{'card': hh, 'ready': False, 'dry': True}]]),
                                 kind='challenge', source=1, target=2))
        self.assertEqual(self.labels(s.players[1].hand), ['HeiHei - Persistent Presence'])
        s = self.scen(hands=[[bolt], []], boards=[[], [hh]], ink=(4, 0))
        s = self.drain(self.take(self.take(s, kind='play'), target=1))
        self.assertEqual((s.players[1].hand, self.labels(s.players[1].discard)), ([], ['HeiHei - Persistent Presence']))

    # ---------- Helga Sinclair - No Backup Needed ----------
    def test_helga_no_backup_needed_costs_2_less_after_2_cards_entered_your_discard(self):
        """6.1.16.2 If; 4.3.6 Example C self-referential modifier; this turn, your discard only."""
        helga, bolt, heal = self.id['Helga Sinclair - No Backup Needed'], self.id['He Hurled His Thunderbolt'], self.id['Heal What Has Been Hurt']
        card = self.e.cards[helga]
        s = self.scen(hands=[[heal, bolt, helga], []], ink=(9, 0), boards=[[], [self.vanilla]])
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertEqual(self.e.play_cost(s, card), 4)
        s = self.drain(self.take(s, kind='play', index=0))   # Thunderbolt banishes Happy: their discard
        self.assertEqual(self.e.play_cost(s, card), 2)
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.e.play_cost(s, card), 4)
        s = self.scen(hands=[[bolt, helga], []], ink=(9, 0), boards=[[], [self.vanilla]])
        s = self.drain(self.take(self.take(s, kind='play', index=0), target=1))
        self.assertEqual(self.e.play_cost(s, card), 4)        # opposing card in their discard

    # ---------- Helga Sinclair - Prepared for Anything ----------
    def test_helga_prepared_combat_training_1_damage_or_2_after_two_discards(self):
        """Mandatory; 8.15.1; 6.5.6 self-replacement checked at resolution; 8.8.1 Resist."""
        helga, heal, beloved = self.id['Helga Sinclair - Prepared for Anything'], self.id['Heal What Has Been Hurt'], self.id['Hercules - Beloved Hero']
        s = self.scen(boards=[[helga], [self.big, self.warded, beloved]])
        s = self.take(s, kind='quest', source=1)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(self.acts(s), [{'kind': 'vm_target', 'target': 2}, {'kind': 'vm_target', 'target': 4}])
        self.assertEqual(self.drain(self.take(s, target=2)).players[1].board[0].damage, 1)
        self.assertEqual(self.drain(self.take(s, target=4)).players[1].board[2].damage, 0)
        s = self.scen(hands=[[heal, heal], []], ink=(6, 0), boards=[[helga], [self.big]])
        s = self.drain(self.take(s, kind='play', index=0))
        s = self.drain(self.take(s, kind='play', index=0))
        s = self.take(s, kind='quest', source=1)
        s = self.drain(self.take(self.step(s, self.acts(s)[0]), target=2))
        self.assertEqual(s.players[1].board[0].damage, 2)

    # ---------- Hen Wen - Prophetic Pig ----------
    def test_hen_wen_future_sight_top_card_on_top_or_bottom(self):
        """Look (not reveal) at the top card; the player chooses top or bottom; 1.2.3 empty deck."""
        hen = self.id['Hen Wen - Prophetic Pig']
        s = self.scen(boards=[[hen], []], decks=[[self.big, self.vanilla, self.warded], []])
        s = self.take(s, kind='quest', source=1)
        s = self.step(s, self.acts(s)[0])
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(self.acts(s), [{'kind': 'vm_look_either', 'bottom': False}, {'kind': 'vm_look_either', 'bottom': True}])
        self.assertEqual(self.labels(self.take(s, bottom=True).players[0].deck)[-1], 'Headless Manhorse - Manny')
        self.assertEqual(self.labels(self.take(s, bottom=False).players[0].deck)[0], 'Headless Manhorse - Manny')
        s = self.drain(self.take(self.scen(boards=[[hen], []], decks=[[], []]), kind='quest', source=1))
        self.assertEqual(s.players[0].lore, 1)

    # ---------- Hen Wen's Visions ----------
    def test_hen_wens_visions_one_on_top_rest_on_bottom_in_any_order(self):
        """Look at the top 4; 1 on top; the rest on the bottom in the player's order; 1.2.3 short deck."""
        visions = self.id["Hen Wen's Visions"]
        deck = [self.big, self.vanilla, self.warded, self.evasive, self.id['Gurgi - Apple Lover']]
        s = self.scen(hands=[[visions], []], ink=(1, 0), decks=[deck, []])
        s = self.step(self.take(s, kind='play'), {'kind': 'resolve_action', 'target': None})
        self.assertEqual(len(self.acts(s)), 4)
        s = self.take(s, index=3)
        for index in (3, 2, 1):
            s = self.take(s, index=index)
        self.assertEqual(self.labels(s.players[0].deck),
                         ['Hamish, Hubert & Harris - Troublemaking Triplets', 'Gurgi - Apple Lover',
                          'Hades - Meticulous Schemer', 'Happy - Joyful Adventurer', 'Headless Manhorse - Manny'])
        self.assertEqual(s.public_events, [])
        s = self.drain(self.take(self.scen(hands=[[visions], []], ink=(1, 0), decks=[[], []]), kind='play'))
        self.assertEqual(self.labels(s.players[0].discard), ["Hen Wen's Visions"])

    # ---------- Henry J. Waternoose III - Chief Executive Officer ----------
    def test_henry_waternoose_bottom_line_lore_and_ward_while_more_ink_cards(self):
        """6.1.13.5 While; counts inkwell cards, ready or not; 8.15.1 Ward stops the opponent's choice."""
        henry, bolt = self.id['Henry J. Waternoose III - Chief Executive Officer'], self.id['He Hurled His Thunderbolt']
        for ink, lore, ward in [((5, 4), 4, True), ((4, 4), 2, False), ((3, 4), 2, False)]:
            s = self.scen(boards=[[henry], []], ink=ink)
            s.players[0].ready_ink = 0
            b = s.players[0].board[0]
            self.assertEqual((self.e.stat(b, 'lore', s), 'Ward' in self.kw(s, b)), (lore, ward))
        s = self.scen(hands=[[], [bolt]], boards=[[henry, self.vanilla], []], ink=(5, 4))
        s.active = 1
        self.assertEqual(self.acts(self.take(s, kind='play')), [{'kind': 'resolve_action', 'target': 2}])

    # ---------- Hera - Created by the Vine ----------
    def test_hera_mystical_boon_lore_for_this_or_another_floodborn_you_play(self):
        """4.3.4.1 'when you play this'; shifting is playing (8.10); your Floodborn only."""
        hera, hh = self.id['Hera - Created by the Vine'], self.id['HeiHei - Created by the Vine']
        s = self.scen(hands=[[hera, hh, self.vanilla], []], ink=(9, 0))
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertEqual(s.players[0].lore, 1)
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertEqual(s.players[0].lore, 2)
        s = self.drain(self.take(s, kind='play', index=0))
        self.assertEqual(s.players[0].lore, 2)
        dreaming = self.id['Aurora - Dreaming Guardian']
        s = self.scen(hands=[[dreaming], []], boards=[[hera, self.id['Aurora - Regal Princess']], []], ink=(3, 0))
        self.assertEqual(self.drain(self.take(s, kind='shift')).players[0].lore, 1)
        s = self.scen(hands=[[], [hh]], boards=[[hera], []], ink=(0, 2))
        s.active = 1
        self.assertEqual(self.take(s, kind='play').bag, [])

    # ---------- Hercules - Mighty Leader ----------
    def test_hercules_mighty_leader_ever_vigilant_no_damage_unless_challenged(self):
        """Card text over rules (1.2.1); 'being challenged' = defending; put counters aren't dealt (1.9.2.2)."""
        leader, bolt, bell = self.id['Hercules - Mighty Leader'], self.id['He Hurled His Thunderbolt'], self.id['Bellwether - Master Manipulator']
        s = self.drain(self.take(self.scen(boards=[[leader], [{'card': self.big, 'ready': False, 'dry': True}]]),
                                 kind='challenge', source=1, target=2))
        self.assertEqual((s.players[0].board[0].damage, s.players[1].board[0].damage), (0, 5))
        s = self.scen(boards=[[{'card': leader, 'ready': False, 'dry': True}], [self.big]])
        s.active = 1
        s = self.drain(self.take(s, kind='challenge', source=2, target=1))
        self.assertEqual(self.labels(s.players[0].discard), ['Hercules - Mighty Leader'])
        s = self.scen(hands=[[], [bolt]], boards=[[leader], []], ink=(0, 4))
        s.active = 1
        s = self.drain(self.take(self.take(s, kind='play'), target=1))
        self.assertEqual(s.players[0].board[0].damage, 0)
        s = self.drain(self.take(self.scen(boards=[[leader], [{'card': bell, 'ready': False, 'dry': True}]]),
                                 kind='challenge', source=1, target=2))
        self.assertEqual(s.players[0].board[0].damage, 1)    # VENDETTA puts a counter

    def test_hercules_mighty_leader_ever_valiant_protects_your_other_heroes_while_exerted(self):
        """6.1.13.5 While exerted; 6.1.6 other; Hero filter; your characters only."""
        leader, hero, bolt = self.id['Hercules - Mighty Leader'], self.id['Hercules - True Hero'], self.id['He Hurled His Thunderbolt']
        for ready, banished in ((False, []), (True, ['Hercules - True Hero'])):
            s = self.scen(hands=[[], [bolt]], boards=[[{'card': leader, 'ready': ready, 'dry': True}, hero], [hero]], ink=(0, 4))
            s.active = 1
            s = self.drain(self.take(self.take(s, kind='play'), target=2))
            self.assertEqual(self.labels(s.players[0].discard), banished)
        s = self.scen(hands=[[bolt], []], boards=[[{'card': leader, 'ready': False, 'dry': True}], [hero]], ink=(4, 0))
        s = self.drain(self.take(self.take(s, kind='play'), target=2))
        self.assertEqual(self.labels(s.players[1].discard), ['Hercules - True Hero'])  # opposing Hero
        s = self.scen(boards=[[{'card': leader, 'ready': False, 'dry': True}, hero], [{'card': self.big, 'ready': False, 'dry': True}]])
        s = self.drain(self.take(s, kind='challenge', source=2, target=3))
        self.assertEqual(s.players[0].board[1].damage, 0)       # challenging, not challenged
        s = self.scen(boards=[[{'card': leader, 'ready': False, 'dry': True}, {'card': hero, 'ready': False, 'dry': True}], [self.big]])
        s.active = 1
        s = self.drain(self.take(s, kind='challenge', source=3, target=2))
        self.assertEqual(self.labels(s.players[0].discard), ['Hercules - True Hero'])

    # ---------- Hercules - Spectral Demigod ----------
    def test_hercules_spectral_demigod_plus_3_strength_while_a_card_is_under(self):
        """8.4.1 Boost 2 (ink in full); 6.1.13.5 While."""
        sd = self.id['Hercules - Spectral Demigod']
        s = self.scen(boards=[[sd], []], ink=(2, 0), decks=[[self.big], []])
        self.assertEqual(self.e.stat(s.players[0].board[0], 'strength', s), 0)
        s = self.drain(self.take(s, kind='boost', source=1))
        self.assertEqual(self.e.stat(s.players[0].board[0], 'strength', s), 3)
        self.assertEqual(self.acts(self.scen(boards=[[sd], []], ink=(1, 0)), 'boost'), [])

    # ---------- Hercules - Young Rescuer ----------
    def test_hercules_young_rescuer_discard_hand_then_return_any_card(self):
        """6.1.4 may; 6.1.5.1 'If you do'; glossary 'discard': a hand of 0 cards can be discarded."""
        rescuer, bolt = self.id['Hercules - Young Rescuer'], self.id['He Hurled His Thunderbolt']
        s = self.scen(hands=[[rescuer, self.vanilla, self.big], []], ink=(2, 0), discards=[[bolt], [self.warded]])
        s = self.take(s, kind='play', index=0)
        self.assertEqual(self.labels(self.decline(s).players[0].hand), ['Happy - Joyful Adventurer', 'Headless Manhorse - Manny'])
        s = self.accept(s)
        self.assertEqual(len(self.acts(s)), 3)           # Thunderbolt or either discarded card; no skip
        s = self.take(s, index=1)
        self.assertEqual(self.labels(s.players[0].hand), ['Happy - Joyful Adventurer'])
        self.assertEqual(self.labels(s.players[0].discard), ['He Hurled His Thunderbolt', 'Headless Manhorse - Manny'])
        s = self.scen(hands=[[rescuer], []], ink=(2, 0), discards=[[bolt], []])
        s = self.drain(self.accept(self.take(s, kind='play', index=0)))
        self.assertEqual(self.labels(s.players[0].hand), ['He Hurled His Thunderbolt'])


if __name__ == '__main__':
    unittest.main()
