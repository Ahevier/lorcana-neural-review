"""Card-by-card audit, batch 01 (Angel - Experiment 624 .. Aurora - Tranquil Princess).

Each test runs one printed ability of a real Core card in the Python engine and checks the
result against the official rules (references/rules-2026-10.txt). Only behaviour that follows
the rules is pinned here. Known Python deviations found by this audit are described in
data/audit-notes/01.json, not pinned.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_01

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
    'Angel - Experiment 624', 'Angel - Siren Singer', 'Angela - Night Warrior', 'Angus - Mighty Horse',
    'Anna - Braving the Storm', 'Anna - Little Sister', 'Anna - Making Snow Plans', 'Anna - Soothing Sister',
    'Anna - True-Hearted', 'Another Tale to Spin', 'Antonio Madrigal - Animal Doctor',
    'Archimedes - Has Had Enough', 'Archimedes - Messenger Owl', 'Ares - God of War',
    'Ariel - Adventurous Collector', 'Ariel - Collector of Oddities', 'Ariel - Curious Traveler',
    'Ariel - Determined Mermaid', 'Ariel - Ethereal Voice', 'Ariel - Singing Mermaid', 'Ariel - Sonic Warrior',
    'Arthur - Jousting Knight', "Arthur - Merlin's Assistant", 'Arthur - Novice Blacksmith',
    'Atlantica - Concert Hall', 'Attack of the Vine!', 'Audrey Ramirez - Gutsy Mechanic', 'Aurelian Gyrosensor',
    'Aurora - Delightful Musician', 'Aurora - Dreaming Guardian', 'Aurora - Holding Court',
    'Aurora - Regal Princess', 'Aurora - Tranquil Princess',
]

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class AuditBatch01(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        self.id = {d['label']: k for k, d in self.e.cards.items()}
        # Plain cards used as bystanders.
        self.vanilla = self.id['Aurora - Regal Princess']        # 2/2, lore 2, Hero Princess, no text
        self.warded = self.id['Aurora - Tranquil Princess']      # Ward
        self.evasive = self.id['Archimedes - Has Had Enough']    # Evasive, 2/4, not a Hero
        self.song2 = self.id['Another Tale to Spin']             # cost 2 song

    # ---------- helpers ----------
    def scen(self, hands=None, boards=None, decks=None, discards=None, ink=(0, 0)):
        discards = discards or [[], []]
        decks = decks or [[self.vanilla] * 3, [self.vanilla] * 3]
        full = [list(discards[i]) + list(decks[i]) for i in range(2)]
        s = self.e.scenario(hands=hands, boards=boards, decks=full, ink=ink)
        for i in range(2):
            n = len(discards[i])
            s.players[i].discard = s.players[i].deck[:n]
            s.players[i].deck = s.players[i].deck[n:]
        return s

    def acts(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def step(self, s, action):
        return self.e.step(s, action)

    def first(self, s, kind, **match):
        for a in self.acts(s, kind):
            if all(a.get(k) == v for k, v in match.items()):
                return a
        self.fail(f'no {kind} {match} in {self.acts(s)}')

    def take(self, s, **match):
        """Take the first legal action whose fields match."""
        for a in self.acts(s):
            if all(a.get(k) == v for k, v in match.items()):
                return self.step(s, a)
        self.fail(f'no action {match} in {self.acts(s)}')

    def accept(self, s):
        return self.step(s, next(a for a in self.acts(s) if not a.get('skip')))

    def decline(self, s):
        return self.step(s, next(a for a in self.acts(s) if a.get('skip')))

    def sing(self, s, singer_uid, index=0):
        s = self.take(s, kind='sing', source=singer_uid, index=index)
        while s.pending:
            s = self.step(s, self.acts(s)[0])
        return s

    def end_turn(self, s):
        s = self.step(s, {'kind': 'end'})
        while s.bag:
            s = self.step(s, self.acts(s)[0])
        return s

    def label(self, cid):
        return self.e.cards[cid]['label']

    def kw(self, s, b):
        return self.e.keywords(s, b)

    # ---------- card data ----------
    def test_card_data_and_keywords_match_printed_cards(self):
        """Rules 5.1-5.3 / 8.1: cost, inkable, type, classifications, stats, move cost and keywords."""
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

    # ---------- Angel - Experiment 624 ----------
    def test_angel_experiment_624_untouchable_resist_only_while_own_hand_empty(self):
        """6.1.13.5 While; 8.8.1 Resist. Only her player's hand counts."""
        angel = self.id['Angel - Experiment 624']
        s = self.scen(hands=[[self.vanilla], []], boards=[[angel], []])
        self.assertNotIn('Resist', self.kw(s, s.players[0].board[0]))
        s = self.scen(hands=[[], [self.vanilla]], boards=[[angel], []])
        self.assertEqual(self.kw(s, s.players[0].board[0]).get('Resist'), 2)

    def test_angel_experiment_624_good_aim_discard_to_deal_2_once_per_turn_and_ward(self):
        """6.1.5.1 [A] to [B]; 6.1.13.2 once (each copy separately); 8.15.1 Ward."""
        angel = self.id['Angel - Experiment 624']
        s = self.scen(hands=[[self.vanilla, self.vanilla, self.vanilla], []],
                      boards=[[angel, angel], [self.warded, self.id['Ariel - Sonic Warrior']]])
        self.assertEqual(len(self.acts(s, 'activate')), 2)
        s = self.take(s, kind='activate', source=1)
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [1, 2, 4])  # Ward (uid 3) excluded
        s = self.take(s, target=4)
        s = self.step(s, self.acts(s)[0])  # the discard
        self.assertEqual(s.players[1].board[1].damage, 2)
        self.assertEqual(len(s.players[0].discard), 1)
        self.assertEqual([a['source'] for a in self.acts(s, 'activate')], [2])  # copy 1 used, copy 2 not
        s = self.take(s, kind='activate', source=2)
        s = self.take(s, target=4)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.players[1].board[1].damage, 4)
        self.assertEqual(self.acts(s, 'activate'), [])

    def test_angel_experiment_624_good_aim_not_offered_with_empty_hand(self):
        """6.1.5.1: with no card to discard, [B] can't happen (Python does not offer the no-op use)."""
        angel = self.id['Angel - Experiment 624']
        s = self.scen(hands=[[], []], boards=[[angel], [self.vanilla]])
        self.assertEqual(self.acts(s, 'activate'), [])

    # ---------- Angel - Siren Singer ----------
    def test_angel_siren_singer_underdog_only_on_second_players_first_turn(self):
        """6.1.16.2 If; 1.5.4 payment modifier; 8.11.1 Singer 3."""
        siren = self.id['Angel - Siren Singer']
        card = self.e.cards[siren]
        s = self.scen(hands=[[siren], []], ink=(1, 0))
        s.starting_player, s.active, s.turn = 1, 0, 2
        self.assertEqual(self.e.play_cost(s, card), 1)
        self.assertTrue(self.acts(s, 'play'))
        s.starting_player, s.active, s.turn = 0, 0, 1
        self.assertEqual(self.e.play_cost(s, card), 2)
        s.starting_player, s.active, s.turn = 1, 0, 4
        self.assertEqual(self.e.play_cost(s, card), 2)
        s = self.scen(boards=[[siren], []])
        self.assertEqual(self.e.singing_value(s, s.players[0].board[0]), 3)

    # ---------- Angela - Night Warrior ----------
    def test_angela_shadow_power_optional_until_start_of_next_turn(self):
        """6.1.4 may; 6.1.6 she may choose herself; 8.15.1 Ward; 6.1.13.3 Until."""
        angela = self.id['Angela - Night Warrior']
        s = self.scen(hands=[[angela], []], boards=[[self.vanilla], [self.warded, self.vanilla]], ink=(3, 0))
        s = self.take(s, kind='play')
        targets = sorted(a['target'] for a in self.acts(s) if not a.get('skip'))
        self.assertEqual(targets, [1, 3, 4])  # own, opposing non-Ward, Angela herself
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        declined = self.decline(s)
        self.assertEqual(self.kw(declined, declined.players[0].board[0]), {})
        s = self.take(s, target=1)
        self.assertEqual(self.kw(s, s.players[0].board[0]), {'Challenger': 2, 'Resist': 2})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[0]), {'Challenger': 2, 'Resist': 2})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[0]), {})

    def test_angela_eternal_night_your_gargoyles_lose_stone_by_day(self):
        """Card text: only her player's Gargoyle characters lose Stone by Day (6.4.1 static)."""
        angela, brooklyn = self.id['Angela - Night Warrior'], self.id['Brooklyn - Second in Command']
        exerted = {'card': brooklyn, 'ready': False, 'dry': True}
        cases = [([[], [dict(exerted)]], False), ([[], [dict(exerted), angela]], True),
                 ([[angela], [dict(exerted)]], False)]
        for boards, readies in cases:
            s = self.scen(hands=[[], [self.vanilla] * 3], boards=boards)
            s = self.end_turn(s)  # the opponent's ready step, with 3 cards in hand
            b = next(x for x in s.players[1].board if x.card == brooklyn)
            self.assertEqual(b.ready, readies)

    # ---------- Angus - Mighty Horse ----------
    def test_angus_dauntless_chosen_character_gains_alert_this_turn(self):
        """Mandatory (no may); 8.2.1 Alert ignores Evasive's limiter; 8.15.1; 6.1.13.4 this turn."""
        angus = self.id['Angus - Mighty Horse']
        s = self.scen(hands=[[angus], []], ink=(3, 0),
                      boards=[[self.vanilla], [self.warded, {'card': self.evasive, 'ready': False, 'dry': True}]])
        s = self.take(s, kind='play')
        self.assertFalse(any(a.get('skip') for a in self.acts(s)))
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [1, 3, 4])
        s = self.take(s, target=1)
        self.assertEqual(self.kw(s, s.players[0].board[0]), {'Alert': 1})
        self.assertIn({'kind': 'challenge', 'source': 1, 'target': 3}, self.acts(s, 'challenge'))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[0]), {})

    # ---------- Anna - Braving the Storm ----------
    def test_anna_braving_the_storm_lore_with_another_own_hero(self):
        """6.1.16.2 If; 6.1.6 another; only your Hero characters."""
        anna = self.id['Anna - Braving the Storm']
        lore = lambda s: self.e.stat(s.players[0].board[0], 'lore', s)
        self.assertEqual(lore(self.scen(boards=[[anna], [self.vanilla]])), 1)
        self.assertEqual(lore(self.scen(boards=[[anna, self.evasive], []])), 1)
        self.assertEqual(lore(self.scen(boards=[[anna, self.vanilla], []])), 2)

    # ---------- Anna - Little Sister ----------
    def test_anna_little_sister_card_from_chosen_players_discard_to_bottom_of_their_deck(self):
        """6.1.4 may; the chosen player's own deck receives the card (bottom)."""
        sister, braving = self.id['Anna - Little Sister'], self.id['Anna - Braving the Storm']
        s = self.scen(hands=[[sister], []], ink=(2, 0), decks=[[self.evasive], [self.evasive]],
                      discards=[[self.vanilla], [self.warded, braving]])
        s = self.take(s, kind='play')
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.accept(s)
        self.assertEqual(sorted(a['player'] for a in self.acts(s)), [0, 1])
        s = self.take(s, player=1)
        s = self.take(s, index=1)
        self.assertEqual([self.label(c) for c in s.players[1].deck], ['Archimedes - Has Had Enough', 'Anna - Braving the Storm'])
        self.assertEqual(len(s.players[0].discard), 1)
        self.assertTrue(any(h['event'] == 'discard_left' for h in s.history))

    # ---------- Anna - Soothing Sister ----------
    def test_anna_soothing_sister_shift_0_only_after_a_card_left_a_discard_this_turn(self):
        """6.1.16.2 If; 8.10.1 Shift onto a character named Anna; any player's discard counts."""
        soothing, sister = self.id['Anna - Soothing Sister'], self.id['Anna - Little Sister']
        s = self.scen(hands=[[soothing, sister], []], boards=[[sister, self.vanilla], []], ink=(2, 0),
                      discards=[[], [self.warded]])
        self.assertEqual(self.acts(s, 'shift'), [])
        s = self.take(s, kind='play', index=1)
        s = self.accept(s)
        s = self.take(s, player=1)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.players[0].ready_ink, 0)
        shifts = self.acts(s, 'shift')
        self.assertEqual(sorted(a['source'] for a in shifts), [1, 3])  # the two Annas, not the Aurora
        s = self.step(s, shifts[0])
        self.assertEqual(self.label(s.players[0].board[0].card), 'Anna - Soothing Sister')

    def test_anna_soothing_sister_warm_heart_lore_equal_to_card_then_bottom(self):
        """6.1.5.1 [A]. If you do, [B]; only character cards of your own discard."""
        soothing, item = self.id['Anna - Soothing Sister'], self.id['Aurelian Gyrosensor']
        s = self.scen(boards=[[soothing], []], decks=[[self.evasive], [self.vanilla]],
                      discards=[[item, self.vanilla], [self.warded]])
        s = self.take(s, kind='quest')
        self.assertEqual(s.players[0].lore, 1)
        declined = self.decline(s)
        self.assertEqual((declined.players[0].lore, len(declined.players[0].discard)), (1, 2))
        s = self.accept(s)
        self.assertEqual([a.get('index') for a in self.acts(s)], [1])  # the item is not offered
        s = self.take(s, index=1)
        self.assertEqual(s.players[0].lore, 3)
        self.assertEqual(self.label(s.players[0].deck[-1]), 'Aurora - Regal Princess')

    # ---------- Anna - True-Hearted ----------
    def test_anna_true_hearted_other_heroes_get_1_lore_this_turn(self):
        """6.1.6 other; classification filter; 6.1.13.4 this turn; set fixed at resolution."""
        anna = self.id['Anna - True-Hearted']
        s = self.scen(hands=[[self.vanilla], []], boards=[[anna, self.vanilla, self.evasive, anna], [self.vanilla]], ink=(2, 0))
        s = self.take(s, kind='quest', source=1)
        s = self.step(s, self.acts(s)[0])
        lore = lambda s: [self.e.stat(b, 'lore', s) for b in s.players[0].board]
        self.assertEqual(lore(s), [2, 3, 2, 3])
        self.assertEqual(self.e.stat(s.players[1].board[0], 'lore', s), 2)
        s = self.take(s, kind='play')
        self.assertEqual(lore(s)[-1], 2)  # played after the ability resolved
        s = self.end_turn(s)
        self.assertEqual(lore(s), [2, 2, 2, 2, 2])

    # ---------- Another Tale to Spin ----------
    def test_another_tale_to_spin_draw_and_each_player_gets_an_ink_drop(self):
        """1.13.1.2 ink drops pay 1 each; 5.4.4.2 singing; 'another chosen player' is the opponent in 2-player."""
        s = self.scen(hands=[[self.song2, self.vanilla], []], ink=(2, 0), decks=[[self.vanilla, self.warded], [self.vanilla]])
        s = self.take(s, kind='play', index=0)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual([p.ink_drops for p in s.players], [1, 1])
        self.assertEqual(len(s.players[0].hand), 2)
        self.assertEqual(self.acts(s, 'play'), [])  # 0 ready ink + 1 drop can't pay 2
        s = self.take(s, kind='ink')
        self.assertEqual(self.acts(s, 'play'), [{'kind': 'play', 'index': 0, 'exerted': False, 'drops': 1}])

    # ---------- Antonio Madrigal - Animal Doctor ----------
    def test_antonio_madrigal_heal_up_to_3_then_ink_top_card_only_if_damage_removed(self):
        """6.1.4 may; 'up to'; 'If you removed damage this way' (6.1.5.1); enters inkwell exerted."""
        antonio, warrior = self.id['Antonio Madrigal - Animal Doctor'], self.id['Ariel - Sonic Warrior']
        def run(amount):
            s = self.scen(hands=[[antonio], []], ink=(4, 0), decks=[[self.evasive, self.vanilla], [self.vanilla]],
                          boards=[[{'card': warrior, 'damage': 5, 'dry': True}], [{'card': self.vanilla, 'damage': 1, 'dry': True}]])
            s = self.take(s, kind='play')
            self.assertNotIn(2, [a.get('target') for a in self.acts(s)])  # opposing character
            return self.take(s, target=1, amount=amount)
        s = run(3)
        self.assertEqual(s.players[0].board[0].damage, 2)
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (5, 0))
        self.assertEqual(self.label(s.players[0].inkwell[-1]), 'Archimedes - Has Had Enough')
        s = run(0)
        self.assertEqual(s.players[0].board[0].damage, 5)
        self.assertEqual(len(s.players[0].inkwell), 4)

    # ---------- Archimedes - Messenger Owl ----------
    def test_archimedes_messenger_owl_drop_when_banished_in_a_challenge(self):
        """1.8.1.4 banished in a challenge, attacking or defending; 8.9.1 Rush."""
        owl = self.id['Archimedes - Messenger Owl']
        s = self.scen(boards=[[owl], [{'card': self.vanilla, 'ready': False, 'dry': True}]])
        s = self.take(s, kind='challenge')
        while s.bag:
            s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.scen(boards=[[self.vanilla], [{'card': owl, 'ready': False, 'dry': True}]])
        s = self.take(s, kind='challenge')
        while s.bag:
            s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.players[1].ink_drops, 1)
        angel = self.id['Angel - Experiment 624']  # banished by an ability, not a challenge
        s = self.scen(hands=[[self.vanilla], []], boards=[[angel], [owl]])
        s = self.take(s, kind='activate')
        s = self.take(s, target=2)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual((s.players[1].ink_drops, s.bag), (0, []))
        s = self.scen(hands=[[owl], []], ink=(3, 0), boards=[[], [{'card': self.vanilla, 'ready': False, 'dry': True}]])
        s = self.take(s, kind='play')
        self.assertTrue(self.acts(s, 'challenge'))

    # ---------- Ares - God of War ----------
    def test_ares_call_to_battle_ready_chosen_no_quest_once_per_turn(self):
        """6.1.13.2 once (counted only when fully resolved, 6.1.1, 6.1.4); 'If you do'; Ward."""
        ares, voice = self.id['Ares - God of War'], self.id['Ariel - Ethereal Voice']
        s = self.scen(boards=[[ares, voice, voice, {'card': self.vanilla, 'ready': False, 'dry': True}],
                              [{'card': self.vanilla, 'ready': False, 'dry': True}, self.warded]],
                      ink=(3, 0), decks=[[self.vanilla] * 4, [self.vanilla] * 2])
        s = self.take(s, kind='boost', source=2)
        self.assertNotIn(6, [a.get('target') for a in self.acts(s)])  # opposing Ward
        declined = self.decline(s)
        declined = self.take(declined, kind='boost', source=3)
        self.assertTrue(any(a.get('target') == 4 for a in self.acts(declined)))  # still usable
        s = self.take(s, target=4)
        self.assertTrue(s.players[0].board[3].ready)
        self.assertNotIn(4, [a['source'] for a in self.acts(s, 'quest')])
        self.assertIn(4, [a['source'] for a in self.acts(s, 'challenge')])
        s = self.take(s, kind='boost', source=3)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])

    # ---------- Ariel - Adventurous Collector ----------
    def test_ariel_adventurous_collector_song_gives_own_character_evasive(self):
        """Singing is playing the song (5.4.4.2); chosen character of yours; 6.1.13.3 Until."""
        ariel, vine = self.id['Ariel - Adventurous Collector'], self.id['Attack of the Vine!']
        s = self.scen(hands=[[self.song2], []], boards=[[ariel, self.vanilla], [self.warded]])
        s = self.sing(s, 2)
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [1, 2])
        s = self.take(s, target=2)
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[1]), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[0].board[1]), {})
        s = self.scen(hands=[[vine], []], boards=[[ariel, self.vanilla], []], ink=(6, 0))
        s = self.take(s, kind='play')
        while s.pending:
            s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.bag, [])  # not a song

    # ---------- Ariel - Collector of Oddities ----------
    def test_ariel_collector_of_oddities_draw_only_for_a_new_item_name(self):
        """6.2.4 the 'if' is checked as it resolves."""
        ariel, badge, pod = self.id['Ariel - Collector of Oddities'], self.id["Detective's Badge"], self.id['Broken Pod']
        s = self.scen(hands=[[pod, badge], []], boards=[[ariel, badge], [pod]], ink=(5, 0), decks=[[self.evasive] * 3, [self.vanilla]])
        s = self.take(s, kind='play', index=0)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(len(s.players[0].hand), 2)
        s = self.take(s, kind='play', index=0)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(len(s.players[0].hand), 1)

    def test_ariel_collector_of_oddities_lore_per_distinct_item_name(self):
        """6.1.8 'for each' in a static is counted continuously; only your items."""
        ariel, badge, pod = self.id['Ariel - Collector of Oddities'], self.id["Detective's Badge"], self.id['Broken Pod']
        lore = lambda s: self.e.stat(s.players[0].board[0], 'lore', s)
        self.assertEqual(lore(self.scen(boards=[[ariel], [badge, pod]])), 1)
        self.assertEqual(lore(self.scen(boards=[[ariel, badge, badge], []])), 2)
        self.assertEqual(lore(self.scen(boards=[[ariel, badge, badge, pod], []])), 3)

    # ---------- Ariel - Curious Traveler ----------
    def test_ariel_curious_traveler_opponent_cannot_challenge_and_must_quest_next_turn(self):
        """6.2.4 'if you played another character this turn'; 8.16 Adventurous during their next turn."""
        ariel, angus = self.id['Ariel - Curious Traveler'], self.id['Angus - Mighty Horse']
        s = self.scen(hands=[[self.vanilla], []], boards=[[ariel], [angus]], ink=(2, 0))
        s = self.take(s, kind='quest', source=1)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.scen(hands=[[self.vanilla], []], boards=[[ariel, {'card': self.evasive, 'ready': False}], [angus, self.warded]], ink=(2, 0))
        s = self.take(s, kind='play')
        s = self.take(s, kind='quest', source=1)
        self.assertEqual([a.get('target') for a in self.acts(s)], [3])  # Ward excluded
        s = self.take(s, target=3)
        self.assertEqual(self.kw(s, s.players[1].board[0]), {})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, s.players[1].board[0]), {'Adventurous': 1})
        self.assertNotIn(3, [a['source'] for a in self.acts(s, 'challenge')])
        self.assertEqual(self.acts(s, 'end'), [])
        s = self.take(s, kind='quest', source=3)
        self.assertTrue(self.acts(s, 'end'))

    # ---------- Ariel - Determined Mermaid ----------
    def test_ariel_determined_mermaid_may_draw_then_discard(self):
        """6.1.4 may covers the whole sentence; 'then' sequences the discard after the draw."""
        mermaid = self.id['Ariel - Determined Mermaid']
        s = self.scen(hands=[[self.song2, self.evasive], []], boards=[[mermaid, self.vanilla], []],
                      decks=[[self.warded, self.vanilla, self.vanilla], [self.vanilla]])
        s = self.sing(s, 2)
        declined = self.decline(s)
        self.assertEqual(len(declined.players[0].hand), 2)
        s = self.accept(s)
        self.assertEqual(len(self.acts(s, 'discard_choice')), 3)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(len(s.players[0].hand), 2)
        self.assertEqual(len(s.players[0].discard), 2)  # the song and the discarded card

    # ---------- Ariel - Ethereal Voice ----------
    def test_ariel_ethereal_voice_draw_needs_card_under_and_happens_once(self):
        """6.2.4 if; 6.1.13.2 once, used only when it fully resolves; during your turn only."""
        voice = self.id['Ariel - Ethereal Voice']
        s = self.scen(hands=[[self.song2, self.song2], []], boards=[[voice, self.vanilla, self.vanilla], []], ink=(1, 0),
                      decks=[[self.evasive, self.warded] + [self.vanilla] * 3, [self.vanilla] * 3])
        s = self.sing(s, 2)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.step(s, self.acts(s)[0])
        s = self.take(s, kind='boost', source=1)
        s = self.sing(s, 3)
        hand = len(s.players[0].hand)
        s = self.accept(s)
        self.assertEqual(len(s.players[0].hand), hand + 1)
        under = [{'card': self.evasive, 'faceup': False}]
        s = self.scen(hands=[[], [self.song2]], boards=[[{'card': voice, 'under': under}], [self.vanilla]])
        s = self.end_turn(s)
        s = self.sing(s, 2)
        self.assertEqual(s.bag, [])

    # ---------- Ariel - Sonic Warrior ----------
    def test_ariel_sonic_warrior_pay_2_to_deal_3_only_if_payable(self):
        """6.1.5 paying ink is a cost paid as it resolves; 6.1.4.1 unpayable means declined; 1.13.1.2 drops."""
        warrior = self.id['Ariel - Sonic Warrior']
        s = self.scen(hands=[[self.song2], []], boards=[[warrior, self.vanilla], [self.warded, self.evasive]], ink=(2, 0))
        s = self.sing(s, 2)
        s = self.step(s, self.acts(s)[0])
        s = self.take(s, kind='vm_pay', accept=True, drops=None)
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [1, 2, 4])  # Ward excluded
        s = self.take(s, target=4)
        self.assertEqual(s.players[1].board[1].damage, 3)
        self.assertEqual(s.players[0].ready_ink, 0)
        s = self.scen(hands=[[self.song2], []], boards=[[warrior, self.vanilla], [self.evasive]], ink=(0, 0))
        s = self.sing(s, 2)  # the song's ink drop alone can't pay 2
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(self.acts(s), [{'kind': 'vm_pay', 'accept': False}])

    # ---------- Arthur - Jousting Knight ----------
    def test_arthur_jousting_knight_victory_purse_only_banishing_a_character_on_your_turn(self):
        """6.1.13.1 During your turn; 'another character'; 7.4.3 both banished still triggers."""
        arthur, atlantica = self.id['Arthur - Jousting Knight'], self.id['Atlantica - Concert Hall']
        exerted = {'card': self.vanilla, 'ready': False, 'dry': True}
        s = self.scen(boards=[[{'card': arthur, 'damage': 5, 'dry': True}], [dict(exerted)]], decks=[[self.evasive], [self.vanilla]])
        s = self.take(s, kind='challenge')
        while s.bag:
            s = self.step(s, self.acts(s)[0])
        self.assertEqual((len(s.players[0].hand), s.players[0].ink_drops), (1, 1))
        s = self.scen(boards=[[arthur], [{'card': atlantica, 'dry': True, 'damage': 2}]])
        s = self.take(s, kind='challenge')
        self.assertEqual((s.bag, s.players[0].ink_drops), ([], 0))
        s = self.scen(boards=[[self.vanilla], [{'card': arthur, 'ready': False, 'dry': True}]])
        s = self.take(s, kind='challenge')
        self.assertEqual((s.bag, s.players[1].ink_drops), ([], 0))

    # ---------- Arthur - Merlin's Assistant ----------
    def test_arthur_merlins_assistant_free_move_and_one_drop_per_turn(self):
        """6.1.4 may; 'for free'; 6.1.13.2 once during your turn."""
        arthur, atlantica = self.id["Arthur - Merlin's Assistant"], self.id['Atlantica - Concert Hall']
        s = self.scen(hands=[[arthur], []], boards=[[atlantica, atlantica], []], ink=(3, 0))
        s = self.take(s, kind='play')
        s = self.accept(s)
        s = self.take(s, kind='vm_move_location', target=1)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual((s.players[0].board[2].location, s.players[0].ink_drops, s.players[0].ready_ink), (1, 1, 0))
        s = self.end_turn(s)
        s = self.end_turn(s)
        s = self.take(s, kind='move', target=2, drops=None)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.players[0].ink_drops, 2)
        s = self.take(s, kind='move', target=1, drops=2)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.players[0].ink_drops, 0)

    # ---------- Arthur - Novice Blacksmith ----------
    def test_arthur_novice_blacksmith_pay_1_for_a_drop_only_if_payable(self):
        """6.1.5 ink payment as a cost while resolving; 6.1.4.1."""
        arthur = self.id['Arthur - Novice Blacksmith']
        s = self.scen(hands=[[arthur], []], ink=(3, 0))
        s = self.take(s, kind='play')
        s = self.step(s, self.acts(s)[0])
        s = self.take(s, kind='vm_pay', accept=True, drops=None)
        self.assertEqual((s.players[0].ready_ink, s.players[0].ink_drops), (0, 1))
        s = self.scen(hands=[[arthur], []], ink=(2, 0))
        s = self.take(s, kind='play')
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(self.acts(s), [{'kind': 'vm_pay', 'accept': False}])

    # ---------- Atlantica - Concert Hall ----------
    def test_atlantica_concert_hall_adds_2_to_singing_cost_while_here(self):
        """6.1.13.5 'while here'; 8.11.3 combines with Singer (Ursula example); ink cost unchanged (8.11.2)."""
        atlantica, siren = self.id['Atlantica - Concert Hall'], self.id['Angel - Siren Singer']
        cost4, cost5 = self.id['Magnificent, Marvelous'], self.id['Everyone Knows Juanita']
        s = self.scen(hands=[[cost4], []], boards=[[atlantica, {'card': self.vanilla, 'dry': True, 'location': 1},
                                                     {'card': self.vanilla, 'dry': True}], []])
        self.assertEqual([self.e.singing_value(s, b) for b in s.players[0].board[1:]], [4, 2])
        self.assertEqual(self.acts(s, 'sing'), [{'kind': 'sing', 'index': 0, 'source': 2}])
        s = self.scen(hands=[[cost5], []], boards=[[atlantica, {'card': siren, 'dry': True, 'location': 1}], []])
        self.assertEqual(self.e.singing_value(s, s.players[0].board[1]), 5)
        s = self.scen(boards=[[{'card': self.vanilla, 'dry': True}], [atlantica]])
        self.assertEqual(self.e.singing_value(s, s.players[0].board[0]), 2)

    # ---------- Attack of the Vine! ----------
    def test_attack_of_the_vine_your_floodborn_resist_and_challenge_ready_this_turn(self):
        """Only your Floodborn characters in play as it resolves; 8.8.1; 4.6 challenge ready; this turn."""
        vine, flood, angus = self.id['Attack of the Vine!'], self.id['Ariel - Sonic Warrior'], self.id['Angus - Mighty Horse']
        s = self.scen(hands=[[vine, self.id['Anna - Soothing Sister']], []], boards=[[flood, self.vanilla], [angus, flood]], ink=(11, 0))
        self.assertEqual(self.acts(s, 'challenge'), [])
        s = self.take(s, kind='play', index=0)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(sorted((a['source'], a['target']) for a in self.acts(s, 'challenge')), [(1, 3), (1, 4)])
        self.assertEqual(self.kw(s, s.players[1].board[1]), {'Shift': 4})  # opposing Floodborn unaffected
        s = self.take(s, kind='play')
        self.assertNotIn('Resist', self.kw(s, s.players[0].board[-1]))  # played afterwards
        s = self.take(s, kind='challenge', source=1, target=3)
        self.assertEqual(s.players[0].board[0].damage, 2)  # 4 damage reduced by Resist +2
        s = self.end_turn(s)
        self.assertNotIn('Resist', self.kw(s, s.players[0].board[0]))

    # ---------- Aurelian Gyrosensor ----------
    def test_aurelian_gyrosensor_may_look_and_keep_or_bottom_on_own_quests(self):
        """6.1.4 may; 7.1.3 private look (hidden from the opponent)."""
        gyro = self.id['Aurelian Gyrosensor']
        s = self.scen(boards=[[gyro, self.vanilla], [self.vanilla]], decks=[[self.evasive, self.warded], [self.vanilla]])
        s = self.take(s, kind='quest')
        s = self.accept(s)
        self.assertIsNone(self.e.observation(s, 1)['selection']['visible_cards'])
        s = self.take(s, kind='vm_look_finish')
        s = self.take(s, kind='vm_look_either', bottom=True)
        self.assertEqual([self.label(c) for c in s.players[0].deck], ['Aurora - Tranquil Princess', 'Archimedes - Has Had Enough'])
        s = self.scen(boards=[[gyro], [self.vanilla]])
        s = self.end_turn(s)
        s = self.take(s, kind='quest')
        self.assertEqual(s.bag, [])

    # ---------- Aurora - Delightful Musician ----------
    def test_aurora_delightful_musician_returns_only_a_song_played_this_turn_cost_3_or_less(self):
        """'that you played this turn' (history); cost limiter 6.1.3.1; mandatory."""
        musician, flower, cost4 = self.id['Aurora - Delightful Musician'], self.id['Fragile as a Flower'], self.id['Magnificent, Marvelous']
        s = self.scen(hands=[[self.song2, musician], []], boards=[[self.vanilla], []], ink=(3, 0), discards=[[flower], []])
        s = self.sing(s, 1)
        s = self.take(s, kind='play')
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(self.acts(s), [{'kind': 'vm_zone_pick', 'index': 1}])  # not the older Fragile as a Flower
        s = self.step(s, self.acts(s)[0])
        self.assertIn('Another Tale to Spin', [self.label(c) for c in s.players[0].hand])
        s = self.scen(hands=[[cost4, musician], []], boards=[[self.id['Ariel - Singing Mermaid']], []], ink=(3, 0))
        s = self.sing(s, 1)
        s = self.take(s, kind='play')
        s = self.step(s, self.acts(s)[0])
        self.assertEqual([self.label(c) for c in s.players[0].discard], ['Magnificent, Marvelous'])

    def test_aurora_delightful_musician_joyous_reception_end_of_turn_lore(self):
        """6.2.4 the 'if' is checked at the end of your turn; only your own turn."""
        musician = self.id['Aurora - Delightful Musician']
        s = self.scen(hands=[[self.song2], []], boards=[[musician, self.vanilla], []])
        s = self.sing(s, 2)
        s = self.end_turn(s)
        self.assertEqual(s.players[0].lore, 1)
        s = self.scen(boards=[[musician, self.vanilla], []])
        s = self.end_turn(s)
        self.assertEqual(s.players[0].lore, 0)
        s = self.scen(hands=[[], [self.song2]], boards=[[musician], [self.vanilla]])
        s = self.end_turn(s)
        s = self.sing(s, 2)
        s = self.end_turn(s)
        self.assertEqual(s.players[0].lore, 0)

    # ---------- Aurora - Dreaming Guardian ----------
    def test_aurora_dreaming_guardian_other_own_characters_gain_ward(self):
        """6.1.6 other; 8.15.1 opponents can't choose; your own effects still can; challenges allowed."""
        guardian, angel = self.id['Aurora - Dreaming Guardian'], self.id['Angel - Experiment 624']
        s = self.scen(hands=[[self.vanilla], []], boards=[[angel], [guardian, self.vanilla]])
        s = self.take(s, kind='activate')
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [1, 2])
        s = self.scen(hands=[[self.vanilla], []], boards=[[angel, guardian, self.vanilla], []])
        s = self.take(s, kind='activate')
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [1, 2, 3])
        s = self.scen(boards=[[self.evasive], [guardian, {'card': self.vanilla, 'ready': False}]])
        self.assertEqual(self.acts(s, 'challenge'), [{'kind': 'challenge', 'source': 1, 'target': 3}])

    # ---------- Aurora - Holding Court ----------
    def test_aurora_holding_court_next_princess_or_queen_costs_1_less_this_turn(self):
        """1.5.4 payment modifier; 'next' is used by the first matching play (shift included, 4.3.6); this turn."""
        court, sister, guardian = self.id['Aurora - Holding Court'], self.id['Anna - Little Sister'], self.id['Aurora - Dreaming Guardian']
        s = self.scen(hands=[[self.vanilla, self.evasive], []], boards=[[court], []], ink=(7, 0))
        s = self.take(s, kind='quest')
        s = self.step(s, self.acts(s)[0])
        cost = lambda s, cid: self.e.play_cost(s, self.e.cards[cid])
        self.assertEqual((cost(s, self.vanilla), cost(s, sister), cost(s, self.evasive)), (1, 1, 4))
        s = self.take(s, kind='play', index=1)  # a non-Princess doesn't use it
        self.assertEqual(cost(s, self.vanilla), 1)
        s = self.take(s, kind='play', index=0)
        self.assertEqual(cost(s, self.vanilla), 2)
        s = self.scen(hands=[[guardian], []], boards=[[court, self.vanilla], []], ink=(2, 0))
        s = self.take(s, kind='quest', source=1)
        s = self.step(s, self.acts(s)[0])
        self.assertTrue(self.acts(s, 'shift'))  # Shift 3 paid with 2
        s = self.scen(hands=[[self.vanilla], []], boards=[[court], []], ink=(3, 0))
        s = self.take(s, kind='quest')
        s = self.step(s, self.acts(s)[0])
        s = self.end_turn(s)
        s = self.end_turn(s)
        self.assertEqual(cost(s, self.vanilla), 2)


if __name__ == '__main__':
    unittest.main()
