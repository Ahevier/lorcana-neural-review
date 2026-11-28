"""Card-by-card audit, batch 11 (Gigi - Best in Snow .. Graveyard of Christmas Future - Lonely Resting Place).

Each test runs one printed ability of a real Core card in the Python engine and checks the
result against the official rules (references/rules-2026-10.txt). Only behaviour that follows
the rules is pinned here. Deviations and open questions found by this audit are described in
data/audit-notes/11.json, not pinned.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_11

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
    'Gigi - Best in Snow', 'Gizmoduck - Duckburg Defender', 'Go Go Tomago - Extreme Tester',
    'Go Go Tomago - Working Late', "Goldie O'Gilt - Cunning Prospector", 'Goliath - Clan Leader',
    'Goliath - Guardian of Castle Wyvern', 'Goliath - Transformed Warrior', 'Goofy - Dancing Superstar',
    'Goofy - Determined Traveler', 'Goofy - Emerald Champion', 'Goofy - Enthusiastic Tourist',
    'Goofy - Galumphing Gumshoe', 'Goofy - Ghost Hunter', 'Goofy - Ghost of Jacob Marley', 'Goofy - Klutzy Skier',
    'Goofy - Knows the Band', "Goofy - Marley's Clumsy Spirit", 'Goofy - Set for Adventure', 'Gopher - Hunny Cook',
    'Gosalyn Mallard - Curious Child', 'Gosalyn Mallard - The Quiverwing Quack', 'Grab Your Bow',
    'Gramma Tala - Connected to Nature', 'Grand Councilwoman - Galactic Authority',
    'Grand Pabbie - Oldest and Wisest', 'Grandma Wu - Fierce Red Panda', 'Grandma Wu - Wise Grandmother',
    'Grandmother Willow - Ancient Advisor', 'Graveyard of Christmas Future - Lonely Resting Place',
]

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class AuditBatch11(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        self.id = {d['label']: k for k, d in self.e.cards.items()}
        # Plain cards used as bystanders (no text unless noted).
        self.vanilla = self.id['Go Go Tomago - Working Late']                 # 2/6, cost 3, no text
        self.big = self.id['Grand Councilwoman - Galactic Authority']        # 3/5, cost 4, no text
        self.warded = self.id['Aurora - Tranquil Princess']                  # Ward, 1/3, cost 2
        self.singer = self.id['Alan-a-Dale - Loyal Bard']                    # Singer only, lore 1
        self.location = self.id['Agrabah - Marketplace']                     # location, no text, move cost 1
        self.location2 = self.id['Zootopia - Tundratown']                    # location, no text, move cost 1
        self.item = self.id['Aurelian Gyrosensor']                           # an item card

    # ---------- helpers ----------
    def scen(self, hands=None, boards=None, decks=None, discards=None, ink=(0, 0), lore=(0, 0)):
        discards = discards or [[], []]
        decks = decks or [[self.vanilla] * 3, [self.vanilla] * 3]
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
        self.fail(f'no action {match} in {self.acts(s)}')

    def accept(self, s):
        return self.step(s, next(a for a in self.acts(s) if not a.get('skip')))

    def decline(self, s):
        return self.step(s, next(a for a in self.acts(s) if a.get('skip')))

    def settle(self, s):
        """Resolve whatever waits (bag, pending, selection) with the first offered choice."""
        while s.bag or s.pending or s.selection:
            s = self.step(s, self.acts(s)[0])
        return s

    def settle_until_choice(self, s):
        """Resolve bag entries until an ability asks a player for a choice."""
        while s.bag and not s.selection:
            s = self.step(s, self.acts(s)[0])
        return s

    def end_turn(self, s):
        return self.settle(self.step(s, {'kind': 'end'}))

    def label(self, cid):
        return self.e.cards[cid]['label']

    def labels(self, cards):
        return [self.label(c) for c in cards]

    def kw(self, s, b):
        return self.e.keywords(s, b)

    def strength(self, s, b):
        return self.e.stat(b, 'strength', s)

    @staticmethod
    def exerted(cid, **extra):
        return {'card': cid, 'ready': False, 'dry': True, **extra}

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
                if label == 'Grandma Wu - Fierce Red Panda':
                    # 8.10.8.5 Temporary Shift is compiled as a shift_mode static, not a keyword entry.
                    self.assertEqual(printed_kw, {'Temporary Shift': 4})
                    self.assertEqual(d['keywords'], {})
                    mode = [r for r in d['statics'] if r['static'] == 'shift_mode']
                    self.assertEqual([(r['amount'], r['temporary'], r['base']) for r in mode], [(4, True, 'same_name')])
                else:
                    self.assertEqual(d['keywords'], printed_kw)

    # ---------- Gigi - Best in Snow ----------
    def test_gigi_so_pretty_plus_2_strength_only_while_undamaged(self):
        """6.1.13.5 While: +2 strength applies only while she has no damage."""
        gigi = self.id['Gigi - Best in Snow']
        s = self.scen(boards=[[gigi, {'card': gigi, 'damage': 1, 'dry': True}], []])
        self.assertEqual([self.strength(s, b) for b in s.players[0].board], [4, 2])

    # ---------- Gizmoduck - Duckburg Defender ----------
    def test_gizmoduck_fail_safe_blocks_opposing_actions_cost_4_or_more_while_hand_empty(self):
        """6.1.13.5 While; 1.5.5.1 singing is playing the song; printed cost 4+ only; opponents only."""
        giz, bow, air_drop, begone = (self.id['Gizmoduck - Duckburg Defender'], self.id['Grab Your Bow'],
                                      self.id['Air Drop'], self.id['Begone!'])
        singer6 = self.id['Goofy - Dancing Superstar']
        plays = lambda s: sorted(self.label(s.players[0].hand[a['index']]) + ':' + a['kind']
                                 for a in self.acts(s) if a['kind'] in ('play', 'sing'))
        s = self.scen(hands=[[bow, air_drop, begone], []], ink=(5, 0), boards=[[singer6], [giz, self.big]])
        self.assertEqual(plays(s), ['Begone!:play'])  # cost 5 song (play or sing) and cost 4 action blocked
        s = self.scen(hands=[[bow, air_drop, begone], [self.vanilla]], ink=(5, 0), boards=[[singer6], [giz, self.big]])
        self.assertEqual(plays(s), ['Air Drop:play', 'Begone!:play', 'Grab Your Bow:play', 'Grab Your Bow:sing'])
        s = self.scen(hands=[[bow], []], ink=(5, 0), boards=[[giz], []])  # Gizmoduck's own player is not stopped
        self.assertEqual(len(self.acts(s, 'play')), 1)

    # ---------- Go Go Tomago - Extreme Tester ----------
    def test_go_go_tomago_extreme_tester_gathering_data_drop_when_challenged(self):
        """4.6.5 'is challenged' resolves before challenge damage; the drop goes to Tomago's player (1.13.1.2)."""
        tomago = self.id['Go Go Tomago - Extreme Tester']
        s = self.scen(boards=[[self.big], [self.exerted(tomago)]])
        s = self.take(s, kind='challenge', source=1, target=2)
        self.assertEqual(len(s.bag), 1)
        self.assertEqual(s.players[1].board[0].damage, 0)  # still in the declaration step
        s = self.settle(s)
        self.assertEqual([p.ink_drops for p in s.players], [0, 1])
        self.assertEqual(self.labels(s.players[1].discard), ['Go Go Tomago - Extreme Tester'])  # banished after

    # ---------- Goldie O'Gilt - Cunning Prospector ----------
    def test_goldie_claim_jumper_goldies_player_picks_the_location_discarded(self):
        """Card text: reveals the hand, discards a location card of your choice; none -> nothing."""
        goldie, graveyard = self.id["Goldie O'Gilt - Cunning Prospector"], self.id['Graveyard of Christmas Future - Lonely Resting Place']
        s = self.scen(hands=[[goldie], [self.location, self.vanilla, graveyard]], ink=(3, 0))
        s = self.settle_until_choice(self.take(s, kind='play', index=0))
        self.assertEqual(s.selection['player'], 0)
        self.assertEqual(sorted(a['index'] for a in self.acts(s)), [0, 2])  # only the location cards
        s = self.take(s, index=2)
        self.assertEqual(self.labels(s.players[1].discard), ['Graveyard of Christmas Future - Lonely Resting Place'])
        self.assertEqual(len(s.players[1].hand), 2)
        s = self.scen(hands=[[goldie], [self.vanilla]], ink=(3, 0))
        s = self.settle(self.take(s, kind='play', index=0))
        self.assertEqual((len(s.players[1].hand), s.players[1].discard), (1, []))

    def test_goldie_strike_gold_location_to_bottom_of_its_owners_deck_then_lore(self):
        """6.1.4 may; 6.1.5.1 [A] to [B]: no location moved -> no lore; card goes to its owner's deck bottom."""
        goldie, graveyard = self.id["Goldie O'Gilt - Cunning Prospector"], self.id['Graveyard of Christmas Future - Lonely Resting Place']
        gigi = self.id['Gigi - Best in Snow']

        def quest(own_discard, opp_discard):
            s = self.scen(boards=[[goldie], []], discards=[own_discard, opp_discard], decks=[[gigi], [gigi]])
            return self.take(s, kind='quest', source=1)

        s = quest([self.location, self.vanilla], [graveyard])
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        declined = self.decline(s)
        self.assertEqual(declined.players[0].lore, 1)
        s = self.take(self.accept(s), player=1)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.players[0].lore, 2)
        self.assertEqual(self.labels(s.players[1].deck), ['Gigi - Best in Snow', 'Graveyard of Christmas Future - Lonely Resting Place'])
        self.assertEqual(s.players[1].discard, [])
        s = quest([self.vanilla], [gigi])  # no location anywhere
        s = self.take(self.accept(s), player=0)
        self.assertEqual((s.players[0].lore, len(s.players[0].discard)), (1, 1))

    # ---------- Goliath - Clan Leader ----------
    def test_goliath_clan_leader_dusk_to_dawn_each_players_turn_end_discard_or_draw_to_2(self):
        """6.2 'At the end of each player's turn'; 'they' is that player; 6.1.8.1 'until' counted once."""
        leader = self.id['Goliath - Clan Leader']
        gigi = self.id['Gigi - Best in Snow']
        s = self.scen(hands=[[gigi, self.vanilla, self.big, self.location], []], boards=[[leader], []],
                      decks=[[self.vanilla] * 5, [gigi] * 5])
        s = self.step(s, {'kind': 'end'})
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(s.selection['player'], 0)
        self.assertEqual(len(self.acts(s)), 6)  # any 2 of the 4 cards
        s = self.take(s, indices=[0, 1])
        self.assertEqual(self.labels(s.players[0].hand), ['Grand Councilwoman - Galactic Authority', 'Agrabah - Marketplace'])
        # Opponent's turn: they drew 1 at the start; at its end they draw up to 2; Goliath's player is unaffected.
        self.assertEqual((s.active, len(s.players[1].hand)), (1, 1))
        s = self.end_turn(s)
        self.assertEqual(len(s.players[1].hand), 2)
        self.assertEqual(len(s.players[0].hand), 3)  # 2 kept + this turn's draw

    def test_goliath_stone_by_day_cannot_ready_with_3_or_more_cards_in_hand(self):
        """6.1.16.2 If [Condition], [Effect]: ready step (3.2.1.1) and ready effects both blocked."""
        for name in ('Goliath - Clan Leader', 'Goliath - Guardian of Castle Wyvern', 'Goliath - Transformed Warrior'):
            for cards, readies in ((2, True), (3, False)):
                with self.subTest(card=name, hand=cards):
                    s = self.scen(hands=[[self.vanilla] * cards, []], boards=[[self.exerted(self.id[name])], []],
                                  decks=[[self.vanilla] * 5, [self.vanilla] * 5])
                    s.active = 1
                    s = self.end_turn(s)  # Goliath's player's ready step happens before their draw
                    self.assertEqual(s.players[0].board[0].ready, readies)
        clumsy = self.id["Goofy - Marley's Clumsy Spirit"]
        s = self.scen(hands=[[clumsy] + [self.vanilla] * 3, []], ink=(5, 0),
                      boards=[[self.exerted(self.id['Goliath - Guardian of Castle Wyvern'])], []])
        s = self.take(self.take(s, kind='play', index=0), target=1)
        self.assertFalse(s.players[0].board[0].ready)
        self.assertFalse(s.players[0].board[0].no_quest)  # not readied, so "If you do" did not happen

    # ---------- Goliath - Guardian of Castle Wyvern ----------
    def test_goliath_guardian_be_careful_lore_when_your_gargoyle_challenges_a_character(self):
        """6.2 Whenever; 'your Gargoyle characters' includes himself; 'another character' excludes locations."""
        guardian, leader = self.id['Goliath - Guardian of Castle Wyvern'], self.id['Goliath - Clan Leader']
        gigi = self.id['Gigi - Best in Snow']

        def challenge(boards, src, tgt):
            s = self.scen(boards=boards)
            return self.settle(self.take(s, kind='challenge', source=src, target=tgt))

        self.assertEqual(challenge([[guardian], [self.exerted(self.big)]], 1, 2).players[0].lore, 1)
        self.assertEqual(challenge([[guardian, leader], [self.exerted(self.big)]], 2, 3).players[0].lore, 1)
        self.assertEqual(challenge([[guardian, gigi], [self.exerted(self.big)]], 2, 3).players[0].lore, 0)
        self.assertEqual(challenge([[guardian, guardian], [self.exerted(self.big)]], 1, 3).players[0].lore, 2)
        self.assertEqual(challenge([[guardian], [self.location]], 1, 2).players[0].lore, 0)
        s = self.scen(boards=[[self.exerted(gigi)], [guardian, leader]])  # the opponent's Gargoyle challenges
        s.active = 1
        s = self.settle(self.take(s, kind='challenge', source=3, target=1))
        self.assertEqual([p.lore for p in s.players], [0, 1])

    # ---------- Goliath - Transformed Warrior ----------
    def test_goliath_transformed_warrior_when_night_falls_discard_cost_move_up_to_2_once(self):
        """r5 ruling 1 (1.6.1.2, 1.5.3: the discard is a payable cost); 6.1.3 up to; 8.15.1 Ward; 6.1.13.2 + 6.1.1."""
        warrior = self.id['Goliath - Transformed Warrior']

        def activate(amount, damage=2, hand=None):
            s = self.scen(hands=[hand if hand is not None else [self.vanilla, self.big], []],
                          boards=[[{'card': warrior, 'damage': damage, 'dry': True}], [self.warded, self.big]])
            s = self.take(s, kind='activate', source=1)
            s = self.step(s, self.acts(s)[0])
            s = self.take(s, index=1)  # the discard
            self.assertEqual({a['to_target'] for a in self.acts(s)}, {3})  # Ward (uid 2) excluded
            self.assertEqual(sorted(a['amount'] for a in self.acts(s)), list(range(damage + 1)))
            return self.take(s, amount=amount)

        s = activate(2)
        self.assertEqual((s.players[0].board[0].damage, s.players[1].board[1].damage), (0, 2))
        self.assertEqual(self.labels(s.players[0].discard), ['Grand Councilwoman - Galactic Authority'])
        self.assertEqual(self.acts(s, 'activate'), [])  # once during your turn: used
        s = activate(0)
        self.assertEqual(len(self.acts(s, 'activate')), 1)  # moved nothing: not fully resolved, still available
        s = activate(1, damage=1)
        self.assertEqual(s.players[1].board[1].damage, 1)
        s = self.scen(hands=[[], []], boards=[[{'card': warrior, 'damage': 2, 'dry': True}], [self.big]])
        self.assertEqual(self.acts(s, 'activate'), [])  # no card to discard: the cost can't be paid

    # ---------- Goofy - Dancing Superstar ----------
    def test_goofy_dancing_superstar_in_the_groove_other_own_singers_plus_1_lore_this_turn(self):
        """6.1.6 other; your characters with Singer; 6.1.13.4 this turn."""
        dancer = self.id['Goofy - Dancing Superstar']
        gigi = self.id['Gigi - Best in Snow']
        s = self.scen(boards=[[dancer, self.singer, gigi], [self.singer]])
        s = self.settle(self.take(s, kind='quest', source=1))
        lore = lambda s: [self.e.stat(b, 'lore', s) for p in s.players for b in p.board]
        self.assertEqual(lore(s), [2, 2, 1, 1])
        self.assertEqual(lore(self.end_turn(s)), [2, 1, 1, 1])

    # ---------- Goofy - Determined Traveler ----------
    def test_goofy_determined_traveler_falling_rocks_needs_another_character_played_this_turn(self):
        """6.2.4 secondary 'if' checked at resolution; 6.1.4 may; character or location; 8.15.1 Ward."""
        goofy, gigi = self.id['Goofy - Determined Traveler'], self.id['Gigi - Best in Snow']
        s = self.scen(hands=[[gigi], []], boards=[[goofy], [self.warded, self.big, self.location]], ink=(3, 0))
        quested = self.take(s, kind='quest', source=1)
        self.assertEqual(self.acts(quested), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.take(self.take(s, kind='play', index=0), kind='quest', source=1)
        self.assertEqual(sorted(a['target'] for a in self.acts(s) if not a.get('skip')), [1, 3, 4, 5])
        self.assertEqual(self.decline(s).players[1].board[2].damage, 0)
        s = self.take(s, target=4)
        self.assertEqual(s.players[1].board[2].damage, 1)  # the location

    # ---------- Goofy - Emerald Champion ----------
    def test_goofy_emerald_champion_even_the_score_only_when_other_emerald_is_challenged_and_banished(self):
        """Card text 'is challenged and banished' (defender only); 6.1.6 other; mandatory banish."""
        champion = self.id['Goofy - Emerald Champion']
        tomago, set_for = self.id['Go Go Tomago - Extreme Tester'], self.id['Goofy - Set for Adventure']
        gigi = self.id['Gigi - Best in Snow']

        def opponent_challenges(defender):
            s = self.scen(boards=[[champion, defender], [self.big]])
            s.active = 1
            return self.settle(self.take(s, kind='challenge', source=3, target=2))

        s = opponent_challenges(self.exerted(tomago))
        self.assertEqual(self.labels(s.players[1].discard), ['Grand Councilwoman - Galactic Authority'])
        s = opponent_challenges(self.exerted(gigi, damage=3))  # not Emerald
        self.assertEqual(s.players[1].discard, [])
        s = self.scen(boards=[[self.exerted(champion, damage=4)], [self.big]])  # Goofy himself
        s.active = 1
        s = self.settle(self.take(s, kind='challenge', source=2, target=1))
        self.assertEqual(s.players[1].discard, [])
        s = self.scen(boards=[[champion, set_for], [self.exerted(self.big)]])  # banished while challenging
        s = self.settle(self.take(s, kind='challenge', source=2, target=3))
        self.assertEqual(self.labels(s.players[0].discard), ['Goofy - Set for Adventure'])
        self.assertEqual(s.players[1].discard, [])

    def test_goofy_emerald_champion_provide_cover_other_own_emerald_characters_gain_ward(self):
        """6.4 static; 6.1.6 other; your Emerald characters only."""
        champion = self.id['Goofy - Emerald Champion']
        tomago, set_for = self.id['Go Go Tomago - Extreme Tester'], self.id['Goofy - Set for Adventure']
        s = self.scen(boards=[[champion, tomago, self.id['Gigi - Best in Snow']], [set_for]])
        self.assertEqual([self.kw(s, b).get('Ward') for p in s.players for b in p.board], [None, 1, None, None])

    # ---------- Goofy - Enthusiastic Tourist ----------
    def test_goofy_enthusiastic_tourist_capture_the_moment_needs_your_singer(self):
        """6.1.13.5 While you have a character with Singer in play."""
        tourist, dancer = self.id['Goofy - Enthusiastic Tourist'], self.id['Goofy - Dancing Superstar']
        for boards, power in (([[tourist, self.singer], []], 3), ([[tourist], [self.singer]], 0),
                              ([[tourist], []], 0), ([[tourist, dancer], []], 3)):
            s = self.scen(boards=boards)
            self.assertEqual(self.strength(s, s.players[0].board[0]), power)

    # ---------- Goofy - Galumphing Gumshoe ----------
    def test_goofy_galumphing_gumshoe_hot_pursuit_on_play_and_quest_until_your_next_turn(self):
        """6.2.6 two triggers; 'each opposing' is not chosen (Ward hit); 6.4.2.2 applied; 6.1.13.3 Until."""
        gumshoe, gigi = self.id['Goofy - Galumphing Gumshoe'], self.id['Gigi - Best in Snow']
        s = self.scen(hands=[[gumshoe], [gigi]], ink=(8, 3), boards=[[gigi], [self.warded, self.big]])
        s = self.settle(self.take(s, kind='play', index=0))
        powers = lambda s: [self.strength(s, b) for p in s.players for b in p.board]
        self.assertEqual(powers(s), [4, 5, 0, 2])
        s = self.end_turn(s)
        s = self.take(s, kind='play', index=0)  # played after the effect: not affected
        self.assertEqual(powers(s), [4, 5, 0, 2, 4])
        s = self.end_turn(s)
        self.assertEqual(powers(s), [4, 5, 1, 3, 4])
        s = self.settle(self.take(s, kind='quest', source=4))  # the Gumshoe quests: second trigger
        self.assertEqual(powers(s), [4, 5, 0, 2, 3])

    # ---------- Goofy - Ghost Hunter ----------
    def test_goofy_ghost_hunter_perfect_trap_chosen_opposing_minus_1_until_your_next_turn(self):
        """Mandatory; 8.15.1 Ward; 6.1.13.3 Until the start of your next turn."""
        hunter = self.id['Goofy - Ghost Hunter']
        s = self.scen(hands=[[hunter], []], ink=(4, 0), boards=[[self.id['Gigi - Best in Snow']], [self.warded, self.big]])
        s = self.take(s, kind='play', index=0)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'target': 3}])
        s = self.take(s, target=3)
        self.assertEqual(self.strength(s, s.players[1].board[1]), 2)
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, s.players[1].board[1]), 2)
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, s.players[1].board[1]), 3)

    # ---------- Goofy - Ghost of Jacob Marley ----------
    def test_goofy_jacob_marley_grave_outcome_opponent_discards_one_per_card_that_was_under(self):
        """6.1.8 for each, counted from the cards that were under him; the opponent chooses; 0 under -> 0."""
        marley = self.id['Goofy - Ghost of Jacob Marley']
        gigi, bow = self.id['Gigi - Best in Snow'], self.id['Grab Your Bow']

        def banish_marley(under, opp_hand):
            s = self.scen(hands=[opp_hand, []], boards=[[self.big], [self.exerted(marley, damage=3,
                                                                                under=[{'card': self.vanilla}] * under)]])
            s = self.take(s, kind='challenge', source=1, target=2)
            return self.step(s, self.acts(s)[0])

        s = banish_marley(2, [self.vanilla, gigi, bow])
        self.assertEqual((s.selection['player'], s.selection['amount']), (0, 2))
        s = self.take(s, indices=[0, 1])
        self.assertEqual(self.labels(s.players[0].hand), ['Grab Your Bow'])
        s = self.settle(banish_marley(0, [self.vanilla, gigi]))
        self.assertEqual(len(s.players[0].hand), 2)
        s = self.settle(banish_marley(2, [gigi]))
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], ['Gigi - Best in Snow']))

    # ---------- Goofy - Klutzy Skier ----------
    def test_goofy_klutzy_skier_exert_and_banish_self_to_banish_chosen_character(self):
        """6.3.1.1 exert cost needs a dry character; costs are paid first, so he can't choose himself; Ward."""
        skier, gigi = self.id['Goofy - Klutzy Skier'], self.id['Gigi - Best in Snow']
        s = self.scen(boards=[[skier, gigi], [self.warded, self.big]])
        s = self.take(s, kind='activate', source=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Goofy - Klutzy Skier'])
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [2, 4])
        s = self.take(s, target=4)
        self.assertEqual(self.labels(s.players[1].discard), ['Grand Councilwoman - Galactic Authority'])
        s = self.scen(boards=[[{'card': skier, 'dry': False}], [self.big]])
        self.assertEqual(self.acts(s, 'activate'), [])
        s = self.scen(boards=[[self.exerted(skier)], [self.big]])
        self.assertEqual(self.acts(s, 'activate'), [])

    # ---------- Goofy - Knows the Band ----------
    def test_goofy_knows_the_band_vip_access_draw_if_you_have_a_singer(self):
        """6.2.4 secondary 'if' at resolution: only your own Singer counts."""
        band = self.id['Goofy - Knows the Band']
        for boards, drawn in (([[self.singer], []], 1), ([[], [self.singer]], 0), ([[self.big], []], 0)):
            s = self.scen(hands=[[band], []], boards=boards, ink=(4, 0))
            s = self.settle(self.take(s, kind='play', index=0))
            self.assertEqual(len(s.players[0].hand), drawn)

    # ---------- Goofy - Marley's Clumsy Spirit ----------
    def test_goofy_marleys_clumsy_spirit_prepare_yourself_ready_then_cant_quest_this_turn(self):
        """6.1.4 may; 6.1.5.1 [A]. If you do, [B]; 8.15.1 Ward; 'for the rest of this turn'."""
        clumsy, gigi, skier = self.id["Goofy - Marley's Clumsy Spirit"], self.id['Gigi - Best in Snow'], self.id['Goofy - Klutzy Skier']
        s = self.scen(hands=[[clumsy], []], ink=(5, 0),
                      boards=[[self.exerted(gigi)], [self.exerted(self.warded), self.exerted(skier)]])
        s = self.take(s, kind='play', index=0)
        self.assertEqual(sorted(a['target'] for a in self.acts(s) if not a.get('skip')), [1, 3, 4])
        self.assertFalse(self.decline(s).players[0].board[0].ready)
        s = self.take(s, target=1)
        self.assertTrue(s.players[0].board[0].ready)
        self.assertEqual([a['kind'] for a in self.acts(s) if a.get('source') == 1], ['challenge', 'challenge'])
        s = self.end_turn(self.end_turn(s))
        self.assertIn({'kind': 'quest', 'source': 1}, self.acts(s, 'quest'))

    # ---------- Goofy - Set for Adventure ----------
    def test_goofy_set_for_adventure_family_vacation_free_move_then_draw_once_per_turn(self):
        """6.1.4 may; 6.1.5.1 If you do; 6.1.13.2 once, used only when fully resolved (B1); 4.7.2."""
        goofy, gigi = self.id['Goofy - Set for Adventure'], self.id['Gigi - Best in Snow']

        def base():
            return self.scen(boards=[[goofy, gigi, self.big, self.location, self.location2], []], ink=(6, 0),
                             decks=[[self.item] * 3, []])

        s = self.take(base(), kind='move', source=1, target=4)
        s = self.accept(s)
        self.assertEqual(sorted(a['target'] for a in self.acts(s)), [2, 3])
        s = self.take(s, target=2)
        self.assertEqual((s.players[0].board[1].location, len(s.players[0].hand), s.players[0].ready_ink), (4, 1, 5))
        s = self.take(s, kind='move', source=1, target=5)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        s = self.take(base(), kind='move', source=1, target=4)
        s = self.take(self.decline(s), kind='move', source=1, target=5)  # declined: still available
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.scen(boards=[[goofy, gigi, self.location], []], ink=(6, 0), decks=[[self.item] * 3, []])
        s.players[0].board[1].location = 3  # Gigi is already there: the move doesn't happen (4.7.2), no draw
        s = self.take(self.accept(self.take(s, kind='move', source=1, target=3)), target=2)
        self.assertEqual(s.players[0].hand, [])

    # ---------- Gopher - Hunny Cook ----------
    def test_gopher_down_the_hole_may_enter_play_exerted(self):
        """Card text 'may enter play exerted': the player chooses as it enters."""
        gopher = self.id['Gopher - Hunny Cook']
        s = self.scen(hands=[[gopher], []], ink=(2, 0))
        self.assertEqual(sorted(a['exerted'] for a in self.acts(s, 'play')), [False, True])
        self.assertFalse(self.take(s, kind='play', exerted=True).players[0].board[0].ready)
        self.assertTrue(self.take(s, kind='play', exerted=False).players[0].board[0].ready)

    def test_gopher_fortifying_meal_resist_for_other_hunny_during_opponents_turn_while_exerted(self):
        """6.1.13.6 During + While; 6.1.6 other; 8.8.1 Resist reduces challenge damage."""
        gopher, kanga = self.id['Gopher - Hunny Cook'], self.id['Kanga - Hunny Bard']

        def resist(gopher_ready, active):
            s = self.scen(boards=[[{'card': gopher, 'ready': gopher_ready, 'dry': True}, kanga], []])
            s.active = active
            return [self.kw(s, b).get('Resist') for b in s.players[0].board]

        self.assertEqual(resist(False, 1), [None, 1])
        self.assertEqual(resist(False, 0), [None, None])
        self.assertEqual(resist(True, 1), [None, None])
        s = self.scen(boards=[[self.exerted(gopher), self.exerted(kanga)], [self.big]])
        s.active = 1
        s = self.settle(self.take(s, kind='challenge', source=3, target=2))
        self.assertEqual(s.players[0].board[1].damage, 2)

    # ---------- Gosalyn Mallard - Curious Child ----------
    def test_gosalyn_curious_child_keen_gear_item_from_top_4_rest_bottom_in_chosen_order(self):
        """6.1.4 may; look at 4 only; the player orders the rest on the bottom."""
        gosalyn, lute, gigi, bow = (self.id['Gosalyn Mallard - Curious Child'], self.id["Kristoff's Lute"],
                                    self.id['Gigi - Best in Snow'], self.id['Grab Your Bow'])
        s = self.scen(hands=[[gosalyn], []], ink=(3, 0), decks=[[self.vanilla, self.item, gigi, lute, bow], []])
        s = self.take(s, kind='play', index=0)
        s = self.step(s, self.acts(s)[0])
        self.assertEqual(self.acts(s), [{'kind': 'vm_look_take', 'index': 1}, {'kind': 'vm_look_take', 'index': 3},
                                        {'kind': 'vm_look_finish'}])
        s = self.take(s, kind='vm_look_take', index=1)
        self.assertEqual(len(self.acts(s)), 3)  # the player picks the order of the 3 others
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].hand), ['Aurelian Gyrosensor'])
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Grab Your Bow')

    # ---------- Gosalyn Mallard - The Quiverwing Quack ----------
    def test_gosalyn_quiverwing_quack_heroic_intervention_ready_cost_2_or_less_no_quest_or_challenge(self):
        """6.1.4 may; cost 2 or less; 8.15.1 Ward; she may choose herself (no 'other')."""
        quack = self.id['Gosalyn Mallard - The Quiverwing Quack']
        traveler, tourist, gigi = self.id['Goofy - Determined Traveler'], self.id['Goofy - Enthusiastic Tourist'], self.id['Gigi - Best in Snow']
        s = self.scen(hands=[[quack], []], ink=(2, 0),
                      boards=[[self.exerted(traveler), self.exerted(tourist), self.exerted(gigi)],
                              [self.exerted(self.id['Goofy - Set for Adventure']), self.exerted(self.warded), self.exerted(gigi)]])
        s = self.take(s, kind='play', index=0)
        self.assertEqual(sorted(a['target'] for a in self.acts(s) if not a.get('skip')), [1, 2, 4, 7])
        s = self.take(s, target=1)
        self.assertTrue(s.players[0].board[0].ready)
        self.assertEqual([a for a in self.acts(s) if a.get('source') == 1], [])

    # ---------- Grab Your Bow ----------
    def test_grab_your_bow_banish_up_to_2_chosen_characters_with_2_strength_or_less(self):
        """6.1.3 up to (0 allowed, distinct); current strength; 8.15.1 Ward; 1.5.5.1 cost 5 singer."""
        bow, gigi = self.id['Grab Your Bow'], self.id['Gigi - Best in Snow']
        traveler, set_for, skier = self.id['Goofy - Determined Traveler'], self.id['Goofy - Set for Adventure'], self.id['Goofy - Klutzy Skier']

        def cast():
            s = self.scen(hands=[[bow], []], ink=(5, 0),
                          boards=[[traveler, {'card': gigi, 'damage': 1, 'dry': True}, self.big],
                                  [self.warded, set_for, skier, gigi]])
            s = self.take(s, kind='play', index=0)
            return self.step(s, self.acts(s)[0])

        s = cast()
        self.assertEqual(sorted(a.get('target', 0) for a in self.acts(s)), [0, 1, 2, 5, 6])  # 0 = finish
        s = self.take(self.take(s, kind='vm_choose', target=5), kind='vm_choose', target=6)
        self.assertEqual(self.labels(s.players[1].discard), ['Goofy - Set for Adventure', 'Goofy - Klutzy Skier'])
        s = self.take(cast(), kind='vm_choose_finish')
        self.assertEqual((self.labels(s.players[0].discard), len(s.players[1].board)), (['Grab Your Bow'], 4))
        s = self.scen(hands=[[bow], []], boards=[[self.id['Goofy - Dancing Superstar']], [skier]])
        self.assertEqual(len(self.acts(s, 'sing')), 1)

    # ---------- Gramma Tala - Connected to Nature ----------
    def test_gramma_tala_ancestors_gift_1_less_per_card_in_your_inkwell(self):
        """6.1.12 example A: counted while playing; exerted ink cards count; 1.5.3 paid in full."""
        tala = self.id['Gramma Tala - Connected to Nature']
        card = self.e.cards[tala]
        for inkwell, ready, cost, playable in ((6, 6, 6, True), (6, 5, 6, False), (7, 3, 5, False), (12, 0, 0, True)):
            s = self.scen(hands=[[tala], []], ink=(inkwell, 0))
            s.players[0].ready_ink = ready
            self.assertEqual(self.e.play_cost(s, card), cost)
            self.assertEqual(bool(self.acts(s, 'play')), playable)

    # ---------- Grand Pabbie - Oldest and Wisest ----------
    def test_grand_pabbie_ancient_insight_2_lore_when_you_remove_damage_from_your_character(self):
        """'you remove' (Pabbie's player's effect) 'from one of your characters'; removing 0 is not 1 or more."""
        pabbie, heal, gigi = self.id['Grand Pabbie - Oldest and Wisest'], self.id['Heal What Has Been Hurt'], self.id['Gigi - Best in Snow']

        def own_heal(target, amount):
            s = self.scen(hands=[[heal], []], ink=(3, 0),
                          boards=[[pabbie, {'card': gigi, 'damage': 2, 'dry': True}], [{'card': self.big, 'damage': 2, 'dry': True}]])
            s = self.take(s, kind='play', index=0)
            return self.settle(self.take(s, target=target, amount=amount))

        self.assertEqual(own_heal(2, 2).players[0].lore, 2)
        self.assertEqual(own_heal(2, 0).players[0].lore, 0)
        self.assertEqual(own_heal(3, 2).players[0].lore, 0)  # an opposing character
        s = self.scen(hands=[[], [heal]], ink=(0, 3), boards=[[pabbie, {'card': gigi, 'damage': 2, 'dry': True}], []])
        s.active = 1
        s = self.settle(self.take(self.take(s, kind='play', index=0), target=2, amount=2))
        self.assertEqual((s.players[0].board[1].damage, s.players[0].lore), (0, 0))  # the opponent removed it
        # 1.9.2.4: moving damage removes it from the first character (Goliath - Transformed Warrior here).
        s = self.scen(hands=[[self.vanilla], []], boards=[[pabbie, {'card': self.id['Goliath - Transformed Warrior'],
                                                                     'damage': 2, 'dry': True}], [self.big]])
        s = self.take(s, kind='activate', source=2)
        s = self.step(s, self.acts(s)[0])  # resolve the activation
        s = self.step(s, self.acts(s)[0])  # discard the only card
        s = self.settle(self.take(s, amount=2))
        self.assertEqual((s.players[0].board[1].damage, s.players[1].board[0].damage, s.players[0].lore), (0, 2, 2))

    # ---------- Grandma Wu - Fierce Red Panda ----------
    def test_grandma_wu_fierce_red_panda_intimidating_charge_gain_2_opponent_loses_2(self):
        """1.11.1 lore can't go below 0; 'challenges another character' (not a location)."""
        fierce, gigi = self.id['Grandma Wu - Fierce Red Panda'], self.id['Gigi - Best in Snow']
        s = self.scen(boards=[[fierce], [self.exerted(gigi)]], lore=(3, 5))
        s = self.settle(self.take(s, kind='challenge', source=1, target=2))
        self.assertEqual([p.lore for p in s.players], [5, 3])
        s = self.scen(boards=[[fierce], [self.exerted(gigi)]], lore=(0, 1))
        s = self.settle(self.take(s, kind='challenge', source=1, target=2))
        self.assertEqual([p.lore for p in s.players], [2, 0])
        s = self.scen(boards=[[fierce], [self.location]], lore=(0, 5))
        s = self.settle(self.take(s, kind='challenge', source=1, target=2))
        self.assertEqual([p.lore for p in s.players], [0, 5])

    # ---------- Grandma Wu - Wise Grandmother ----------
    def test_grandma_wu_wise_grandmother_ancestral_understanding_lore_when_shifted_onto(self):
        """Triggers on a shift onto her (8.10.8.5 Temporary Shift 4 here), not on other plays."""
        fierce, wise = self.id['Grandma Wu - Fierce Red Panda'], self.id['Grandma Wu - Wise Grandmother']
        s = self.scen(hands=[[fierce, self.id['Gigi - Best in Snow']], []], ink=(4, 0), boards=[[wise], []], lore=(3, 0))
        played = self.take(s, kind='play', index=1)
        self.assertEqual((played.bag, played.players[0].lore), ([], 3))
        s = self.settle(self.take(s, kind='shift_variant', source=1))
        self.assertEqual(s.players[0].lore, 4)
        self.assertEqual(s.players[0].ready_ink, 0)  # Temporary Shift cost 4

    # ---------- Grandmother Willow - Ancient Advisor ----------
    def test_grandmother_willow_smooth_the_way_next_character_1_less_once_per_turn(self):
        """6.1.13.2 once (each copy separately); only characters; your turn only; Shift costs count."""
        willow, gigi, bow = self.id['Grandmother Willow - Ancient Advisor'], self.id['Gigi - Best in Snow'], self.id['Grab Your Bow']
        cost = lambda s, cid: self.e.play_cost(s, self.e.cards[cid])
        s = self.scen(hands=[[gigi, gigi, bow], []], ink=(10, 0), boards=[[willow], []])
        self.assertEqual((cost(s, gigi), cost(s, bow)), (2, 5))
        after_action = self.settle(self.take(s, kind='play', index=2))
        self.assertEqual(cost(after_action, gigi), 2)  # an action does not use it
        s = self.take(s, kind='play', index=0)
        self.assertEqual((s.players[0].ready_ink, cost(s, gigi)), (8, 3))
        s = self.scen(hands=[[gigi], []], ink=(10, 0), boards=[[willow, willow], []])
        self.assertEqual(cost(s, gigi), 1)
        s = self.scen(hands=[[], [gigi]], ink=(0, 10), boards=[[willow], []])
        s.active = 1
        self.assertEqual(cost(s, gigi), 3)
        s = self.scen(hands=[[self.id['Goofy - Dancing Superstar']], []], ink=(10, 0),
                      boards=[[willow, self.id['Goofy - Klutzy Skier']], []])
        self.assertEqual(self.take(s, kind='shift').players[0].ready_ink, 8)  # Shift 3, 1 less
        # 4.3.6 example A: a character played for free is still "the next character", so it uses the discount.
        s = self.scen(hands=[[gigi, gigi], []], ink=(10, 0), boards=[[willow, self.id['Mickey Mouse - Trumpeter']], []])
        s = self.settle(self.take(s, kind='activate', source=2))
        self.assertEqual((len(s.players[0].board), cost(s, gigi)), (3, 3))

    # ---------- Graveyard of Christmas Future - Lonely Resting Place ----------
    def test_graveyard_of_christmas_future_new_arrival_top_card_under_facedown_per_move(self):
        """Whenever you move a character here: each move puts the top card of your deck under, facedown."""
        graveyard, gigi, bow = self.id['Graveyard of Christmas Future - Lonely Resting Place'], self.id['Gigi - Best in Snow'], self.id['Grab Your Bow']
        s = self.scen(boards=[[graveyard, gigi, self.big], []], ink=(3, 0), decks=[[bow, self.item, self.vanilla], []])
        s = self.settle(self.take(s, kind='move', source=2, target=1))
        s = self.settle(self.take(s, kind='move', source=3, target=1))
        under = s.players[0].board[0].under
        self.assertEqual([self.label(u['card']) for u in under], ['Grab Your Bow', 'Aurelian Gyrosensor'])
        self.assertEqual([u['faceup'] for u in under], [False, False])
        self.assertEqual(len(s.players[0].deck), 1)

    def test_graveyard_of_christmas_future_another_chance_take_cards_then_banish(self):
        """3.2.2.2 location lore first, 3.2.2.3 start-of-turn triggers, 3.2.3 draw; 6.1.4 may; If you do."""
        graveyard, gigi, bow = self.id['Graveyard of Christmas Future - Lonely Resting Place'], self.id['Gigi - Best in Snow'], self.id['Grab Your Bow']

        def start_of_turn():
            s = self.scen(boards=[[{'card': graveyard, 'dry': True, 'under': [{'card': bow, 'faceup': False}]}], []],
                          decks=[[gigi, self.vanilla], [self.vanilla] * 3])
            s.active = 1
            s = self.step(s, {'kind': 'end'})
            self.assertEqual((s.players[0].lore, s.players[0].hand), (1, []))
            return s

        s = self.accept(start_of_turn())
        self.assertEqual(self.labels(s.players[0].hand), ['Grab Your Bow', 'Gigi - Best in Snow'])
        self.assertEqual(self.labels(s.players[0].discard), ['Graveyard of Christmas Future - Lonely Resting Place'])
        s = self.decline(start_of_turn())
        self.assertEqual(len(s.players[0].board[0].under), 1)
        self.assertEqual(self.labels(s.players[0].hand), ['Gigi - Best in Snow'])


if __name__ == '__main__':
    unittest.main()
