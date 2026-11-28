"""Card-by-card audit, batch 03: Core cards Bellwether to But I'm Much Faster.

Each test names the card and the official rule (references/rules-2026-10.txt) whose
behaviour it pins. Only rule-conforming behaviour is pinned. Run from the lab
root (python3 -B -m unittest audit_tests.test_audit_03) so the lab's engine and catalog are imported.

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest

from audit_tests import LAB
from engine import Engine, IllegalAction
from rules_catalog import load_catalog

CATALOG = LAB / 'output/core/executable-graph.jsonld'
_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(CATALOG))
    return _ENGINE


class Helpers:
    """Shared scenario helpers. Card ids are looked up by printed label."""

    @classmethod
    def setUpClass(cls):
        cls.e = engine()
        cls.ids = {c['label']: cid for cid, c in cls.e.cards.items()}

    def cid(self, label):
        return self.ids[label]

    def label(self, card):
        return self.e.cards[card]['label']

    def labels(self, cards):
        return [self.label(c) for c in cards]

    def acts(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def perm(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.label(b.card) == label)

    def play(self, s, index=0):
        play = next(a for a in self.acts(s, 'play') if a['index'] == index)
        return self.e.step(s, play)

    def scen(self, hands=((), ()), boards=((), ()), decks=((), ()), ink=(0, 0), lore=(0, 0)):
        """Engine.scenario with printed labels instead of card ids."""
        def ids(cards):
            return [self.cid(c) for c in cards]

        def specs(row):
            out = []
            for spec in row:
                if isinstance(spec, str):
                    out.append({'card': self.cid(spec), 'dry': True})
                else:
                    out.append({'dry': True, **spec, 'card': self.cid(spec['card'])})
            return out
        return self.e.scenario(hands=[ids(h) for h in hands], boards=[specs(b) for b in boards],
                               decks=[ids(d) for d in decks], ink=ink, lore=lore)

    def discard(self, s, seat, labels):
        """Seed a discard pile and re-baseline the card-conservation check."""
        from card_identity import physical_cards
        s.players[seat].discard = [self.e._physical(s, self.cid(c)) for c in labels]
        s.initial_counts = self.e.inventory(s)
        s.initial_physical = sorted(c.instance for c in physical_cards(s))
        return s

    def step(self, s, action):
        return self.e.step(s, action)

    def pick(self, s, **match):
        """The one legal action whose fields include match (skip actions excluded unless asked)."""
        rows = [a for a in self.e.legal_actions(s)
                if all(a.get(k) == v for k, v in match.items()) and (match.get('skip') or not a.get('skip'))]
        self.assertTrue(rows, 'no legal action matching %r in %r' % (match, self.e.legal_actions(s)))
        return self.e.step(s, rows[0])

    def until_settled(self, s, limit=20):
        """Resolve forced/first choices until nothing is pending (only for single-option steps)."""
        for _ in range(limit):
            if not (s.bag or s.pending or s.selection):
                return s
            s = self.e.step(s, self.e.legal_actions(s)[0])
        return s


HERON = 'Black Heron - Real Bad Egg'          # vanilla 3/3 filler
POET = 'Big Nose - Lovesick Poet'              # vanilla 1/3 filler
WARD = 'Big Mama - Clever and Calming'         # 3/4 Ward
BOOST_CHAR = 'Ariel - Ethereal Voice'          # Boost 1
BOOST_LOC = "Scrooge's Counting House - Ebenezer's Office"   # location with Boost 2
POD = 'Broken Pod'
WOODY = 'Woody - Waiting for a Friend'          # vanilla Woody, Toy
CARDS_JSON = LAB / 'engine-rs/data/cards.json'
BATCH = ['Bellwether - Master Manipulator', 'Benja - Guardian of the Dragon Gem', 'Berlioz - Tiny Rascal',
         'Besties, Assemble!', 'Big Book of Hunny', 'Big Mama - Clever and Calming', 'Big Nose - Lovesick Poet',
         'Black Heron - Real Bad Egg', 'Blessed Bagpipes', 'Blinding Chem Ball', 'Blue Smoke',
         'Bo Peep - Caring Shepherd', 'Bobby Zimuruski - Soundboard Whiz', 'Bobby Zimuruski - Spray Cheese Kid',
         'Boo - Energetic Child', 'Boo - Human Child', 'Boo - In Disguise', 'Boomer - Has the Beak',
         "Bouncing Ducky - Sid's Toy", 'Broadway - Sturdy and Strong', 'Broken Pod', 'Brom Bones - Burly Bully',
         'Bronx - Ferocious Beast', 'Brooklyn - Full Throttle', 'Brooklyn - Second in Command',
         'Bruno Madrigal - Oasis Oracle', 'Bruno Madrigal - Seeing the Future', 'Bruno Madrigal - Undetected Uncle',
         "Bruno's Return", 'Bullseye - Loyal Horse', 'Bunch of Balloons', "But I'm Much Faster"]


class CardDataAudit(Helpers, unittest.TestCase):
    def test_printed_cost_ink_type_stats_classifications_match_catalog(self):
        """Rules 5.2 (card parts): the engine's numbers are the printed numbers."""
        import json
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        for label in BATCH:
            card, row = self.e.cards[self.cid(label)], printed[label]
            with self.subTest(label):
                self.assertEqual(card['cost'], row['cost'])
                self.assertEqual(card['inkable'], row['inkable'])
                self.assertEqual(card['type'], row['type'])
                self.assertEqual(sorted(card['classifications']), sorted(row['subtypes']))
                if row['type'] == 'Character':
                    self.assertEqual((card['strength'], card['willpower'], card['lore']),
                                     (row['strength'], row['willpower'], row['lore']))

    def test_printed_keywords_and_numbers_match_catalog(self):
        """Rules 8.1.1: each keyword the card prints, with its number; nothing extra."""
        expected = {'Big Mama - Clever and Calming': {'Ward': 1}, 'Bobby Zimuruski - Soundboard Whiz': {'Ward': 1},
                    'Boo - Energetic Child': {'Rush': 1}, 'Broadway - Sturdy and Strong': {'Bodyguard': 1},
                    'Bronx - Ferocious Beast': {'Reckless': 1}, 'Brooklyn - Second in Command': {'Evasive': 1},
                    'Bruno Madrigal - Undetected Uncle': {'Evasive': 1}}
        for label in BATCH:
            with self.subTest(label):
                self.assertEqual(self.e.cards[self.cid(label)]['keywords'], expected.get(label, {}))

    def test_but_im_much_faster_is_a_cost_1_song(self):
        """Rules 5.4.4 songs: a character with cost 1 or more may exert to sing it for free."""
        card = self.e.cards[self.cid("But I'm Much Faster")]
        self.assertTrue(card['song'])
        s = self.scen(hands=[["But I'm Much Faster"], []], boards=[['Berlioz - Tiny Rascal'], []])
        self.assertIn({'kind': 'sing', 'index': 0, 'source': 1}, self.acts(s, 'sing'))


class TriggeredAudit(Helpers, unittest.TestCase):
    def test_bellwether_vendetta_only_when_challenged_and_banished_rules_1_9_2_2_and_8_15_2(self):
        """Put counters land on each opposing character, Ward included; not when Bellwether attacks."""
        bell = 'Bellwether - Master Manipulator'
        s = self.scen(boards=[['Broadway - Sturdy and Strong', HERON, WARD], [{'card': bell, 'ready': False}, HERON]])
        s = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 1, 'target': 4}))
        self.assertEqual(self.labels(s.players[1].discard), [bell])
        self.assertEqual([b.damage for b in s.players[0].board], [3 + 1, 1, 1])
        self.assertEqual([b.damage for b in s.players[1].board], [0])
        s = self.scen(boards=[[bell], [{'card': 'Broadway - Sturdy and Strong', 'ready': False}, HERON]])
        s = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 1, 'target': 2}))
        self.assertEqual(self.labels(s.players[0].discard), [bell])
        self.assertEqual([b.damage for b in s.players[1].board], [3, 0])

    def test_benja_may_banish_chosen_item_of_either_player_rule_6_1_4(self):
        s = self.scen(hands=[['Benja - Guardian of the Dragon Gem'], []],
                      boards=[[POD], ['Big Book of Hunny', HERON]], ink=(3, 0))
        s = self.play(s)
        self.assertEqual(sorted(a['target'] for a in self.acts(s, 'resolve') if not a.get('skip')), [1, 2])
        banished = self.pick(s, kind='resolve', target=2)
        self.assertEqual(self.labels(banished.players[1].discard), ['Big Book of Hunny'])
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual(len(declined.players[1].board), 2)

    def test_berlioz_may_deal_1_damage_to_chosen_character_not_opposing_ward_rule_8_15_1(self):
        s = self.scen(hands=[['Berlioz - Tiny Rascal'], []], boards=[[HERON], [WARD, HERON]], ink=(1, 0))
        s = self.play(s)
        # own Heron, the opposing Heron and Berlioz himself; Big Mama (Ward) can't be chosen
        self.assertEqual(sorted(a['target'] for a in self.acts(s, 'resolve') if not a.get('skip')), [1, 3, 4])
        s = self.pick(s, kind='resolve', target=3)
        self.assertEqual(self.perm(s, 1, HERON).damage, 1)

    def test_blessed_bagpipes_mcduck_heirloom_may_put_top_card_facedown_under_your_boost_card(self):
        s = self.scen(hands=[['Blessed Bagpipes'], []], boards=[[BOOST_CHAR, BOOST_LOC, HERON], [BOOST_CHAR]],
                      decks=[[POET, HERON], []], ink=(2, 0))
        s = self.play(s)
        self.assertEqual(sorted(a['target'] for a in self.acts(s, 'resolve') if not a.get('skip')), [1, 2])
        on_char = self.pick(s, kind='resolve', target=1)
        ariel = on_char.players[0].board[0]
        self.assertEqual(self.labels([u['card'] for u in ariel.under]), [POET])
        self.assertFalse(ariel.under[0]['faceup'])
        on_location = self.pick(s, kind='resolve', target=2)
        self.assertEqual(len(on_location.players[0].board[1].under), 1)
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual(self.labels(declined.players[0].deck), [POET, HERON])

    def test_blessed_bagpipes_battle_anthem_gain_1_lore_when_your_card_with_a_card_under_is_challenged(self):
        under = [{'card': self.cid(POET), 'faceup': False}]
        board = ['Blessed Bagpipes', {'card': BOOST_CHAR, 'ready': False, 'under': under}, {'card': HERON, 'ready': False}]
        s = self.scen(boards=[[HERON], board])
        with_under = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 1, 'target': 3}))
        self.assertEqual(with_under.players[1].lore, 1)
        without = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 1, 'target': 4}))
        self.assertEqual(without.players[1].lore, 0)
        s = self.scen(boards=[[HERON], ['Blessed Bagpipes', {'card': BOOST_LOC, 'under': under}]])
        s = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 1, 'target': 3}))
        self.assertEqual(s.players[1].lore, 1)

    def test_blinding_chem_ball_brilliant_burst_your_turn_drop_then_minus_2_this_turn_rule_6_1_5_1(self):
        s = self.scen(boards=[['Blinding Chem Ball', HERON], [HERON, WARD]], ink=(2, 0), decks=[[POET], [POET]])
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual(declined.players[0].ink_drops, 0)
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.players[0].ink_drops, 1)
        self.assertEqual(sorted(a['target'] for a in self.acts(s, 'vm_target')), [2, 3])  # Ward excluded
        s = self.pick(s, kind='vm_target', target=3)
        self.assertEqual(self.e.stat(s.players[1].board[0], 'strength', s), 1)
        s = self.step(s, {'kind': 'end'})
        self.assertEqual(self.e.stat(s.players[1].board[0], 'strength', s), 3)
        # Banished during the opponent's turn: "During your turn" is false, nothing triggers.
        s = self.scen(hands=[[], ['Benja - Guardian of the Dragon Gem']], boards=[['Blinding Chem Ball'], []], ink=(0, 3))
        s.active = 1
        s = self.pick(self.play(s), kind='resolve', target=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Blinding Chem Ball'])
        self.assertEqual((s.bag, s.players[0].ink_drops), ([], 0))

    def test_bobby_spray_cheese_kid_may_draw_then_choose_and_discard_rule_6_1_4(self):
        s = self.scen(hands=[['Bobby Zimuruski - Spray Cheese Kid', POD], []], decks=[[POET, HERON], []], ink=(1, 0))
        s = self.play(s)
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual(self.labels(declined.players[0].hand), [POD])
        s = self.pick(s, kind='resolve')
        self.assertEqual(self.labels(s.players[0].hand), [POD, POET])
        self.assertEqual(self.acts(s), [{'kind': 'discard_choice', 'indices': [0]},
                                        {'kind': 'discard_choice', 'indices': [1]}])
        s = self.step(s, {'kind': 'discard_choice', 'indices': [0]})
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)), ([POET], [POD]))

    def test_boo_energetic_child_banishes_challenged_character_with_3_strength_or_less_rule_4_6_9(self):
        boo = 'Boo - Energetic Child'
        s = self.scen(hands=[[boo], []], ink=(3, 0),
                      boards=[[], [{'card': HERON, 'ready': False}, {'card': 'Boomer - Has the Beak', 'ready': False}]])
        s = self.play(s)  # Rush: may challenge the turn she is played
        small = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 3, 'target': 1}))
        self.assertEqual(self.labels(small.players[1].discard), [HERON])
        self.assertEqual(self.perm(small, 0, boo).damage, 0)  # the challenge ended before damage
        big = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 3, 'target': 2}))
        self.assertEqual(self.labels(big.players[0].discard), [boo])  # 4 strength: an ordinary challenge
        self.assertEqual(big.players[1].discard, [])

    def test_boomer_may_exert_chosen_damaged_character_rule_6_1_3_1(self):
        s = self.scen(hands=[['Boomer - Has the Beak'], []], ink=(3, 0),
                      boards=[[{'card': HERON, 'damage': 1}], [{'card': WARD, 'damage': 1}, {'card': HERON, 'damage': 1}, HERON]])
        s = self.play(s)
        self.assertEqual(sorted(a['target'] for a in self.acts(s, 'resolve') if not a.get('skip')), [1, 3])
        s = self.pick(s, kind='resolve', target=3)
        self.assertFalse(s.players[1].board[1].ready)
        s = self.play(self.scen(hands=[['Boomer - Has the Beak'], []], boards=[[HERON], [HERON]], ink=(3, 0)))
        self.assertEqual([a for a in self.acts(s, 'resolve') if not a.get('skip')], [])

    def test_bouncing_ducky_repurposed_puts_all_your_toy_character_cards_on_the_bottom_rule_6_1_2(self):
        s = self.scen(hands=[["Bouncing Ducky - Sid's Toy"], []], decks=[[HERON], []], ink=(3, 0))
        self.discard(s, 0, ['Bo Peep - Caring Shepherd', 'Bullseye - Loyal Horse', WOODY, HERON, POD])
        self.discard(s, 1, ['Bo Peep - Caring Shepherd'])
        s = self.until_settled(self.play(s))
        self.assertEqual(self.labels(s.players[0].discard), [HERON, POD])
        self.assertEqual(self.labels(s.players[0].deck)[0], HERON)
        self.assertEqual(sorted(self.labels(s.players[0].deck)[1:]),
                         sorted(['Bo Peep - Caring Shepherd', 'Bullseye - Loyal Horse', WOODY]))
        self.assertEqual(self.labels(s.players[1].discard), ['Bo Peep - Caring Shepherd'])

    def test_brom_bones_challenging_2_strength_or_less_each_opponent_loses_1_lore_rule_6_2_1(self):
        benja = 'Benja - Guardian of the Dragon Gem'
        for target, before, after in [(benja, 3, 2), (HERON, 3, 3), (benja, 0, 0), (BOOST_LOC, 3, 3)]:
            with self.subTest(target, lore=before):
                s = self.scen(boards=[['Brom Bones - Burly Bully'], [{'card': target, 'ready': False}]], lore=(0, before))
                s = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 1, 'target': 2}))
                self.assertEqual(s.players[1].lore, after)

    def test_bruno_oasis_oracle_youll_be_okay_quest_may_remove_all_damage_from_chosen_character(self):
        s = self.scen(boards=[['Bruno Madrigal - Oasis Oracle', {'card': HERON, 'damage': 2}], [{'card': HERON, 'damage': 1}]],
                      decks=[[POET, POD], []])
        s = self.pick(s, kind='quest', source=1)
        self.assertTrue(any(a.get('skip') for a in self.acts(s, 'resolve')))
        theirs = self.pick(s, kind='resolve', target=3)
        self.assertEqual((theirs.players[1].board[0].damage, theirs.players[0].board[1].damage), (0, 2))
        self.assertEqual(theirs.bag, [])  # an opposing character healed: FIND THAT VISION doesn't trigger
        mine = self.pick(s, kind='resolve', target=2, amount=2)
        self.assertEqual(mine.players[0].board[1].damage, 0)

    def test_bruno_oasis_oracle_find_that_vision_once_per_turn_counted_only_when_resolved_rule_6_1_13_2(self):
        def setup():
            return self.scen(hands=[["Bruno's Return", "Bruno's Return"], []], ink=(4, 0), decks=[[POET, POD, HERON, POD], []],
                             boards=[['Bruno Madrigal - Oasis Oracle', {'card': HERON, 'damage': 2}, {'card': POET, 'damage': 2}], []])

        def heal(s, target):
            s = self.pick(self.play(s), kind='resolve_action')
            # Rule 1.1.5: Bruno's Return's current printing (id 1965) makes the removal a "may" (6.1.4):
            # accepted here (unit catalog_current_text).
            s = self.pick(s, kind='vm_optional', accept=True)
            return self.pick(s, kind='vm_target', target=target, amount=2)
        s = self.pick(heal(setup(), 2), kind='resolve')
        self.assertEqual(sorted(a['index'] for a in self.acts(s, 'vm_reveal_take')), [0, 1])
        s = self.until_settled(self.pick(s, kind='vm_reveal_take', index=1))
        self.assertEqual(self.labels(s.players[0].hand), ["Bruno's Return", POD])
        self.assertEqual(self.labels(s.players[0].deck), [HERON, POD, POET])
        s = heal(s, 3)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        # A declined "may" resolves with no effect (6.1.4), so the once isn't used up (6.1.1, 6.1.13.2).
        s = self.pick(heal(setup(), 2), kind='resolve', skip=True)
        s = heal(s, 3)
        self.assertTrue(any(not a.get('skip') and not a.get('limit_reached') for a in self.acts(s, 'resolve')))

    def test_bruno_seeing_the_future_look_at_chosen_players_top_card_then_top_or_bottom(self):
        s = self.scen(hands=[['Bruno Madrigal - Seeing the Future'], []], decks=[[POET, HERON], [POD, HERON]], ink=(6, 0))
        s = self.pick(self.play(s), kind='resolve')
        self.assertEqual([a['player'] for a in self.acts(s, 'vm_reveal_player')], [0, 1])
        s = self.pick(s, kind='vm_reveal_player', player=1)
        self.assertEqual(self.e.observation(s, 0)['selection']['visible_cards'], [self.cid(POD)])
        self.assertIsNone(self.e.observation(s, 1)['selection']['visible_cards'])  # a look, not a reveal
        bottom = self.pick(s, kind='vm_reveal_place', destination='bottom')
        self.assertEqual(self.labels(bottom.players[1].deck), [HERON, POD])
        top = self.pick(s, kind='vm_reveal_place', destination='top')
        self.assertEqual(self.labels(top.players[1].deck), [POD, HERON])

    def test_bunch_of_balloons_float_away_chosen_location_of_yours_evasive_while_item_in_play(self):
        s = self.scen(hands=[['Bunch of Balloons'], []], ink=(1, 0), decks=[[HERON] * 2, [HERON] * 2],
                      boards=[[BOOST_LOC, BOOST_LOC], [HERON, 'Brooklyn - Second in Command']])
        s = self.pick(self.play(s), kind='resolve')
        self.assertEqual([a['target'] for a in self.acts(s, 'vm_applied_target')], [1, 2])
        s = self.pick(s, kind='vm_applied_target', target=1)
        self.assertIn('Evasive', self.e.keywords(s, s.players[0].board[0]))
        self.assertNotIn('Evasive', self.e.keywords(s, s.players[0].board[1]))
        s = self.step(s, {'kind': 'end'})
        self.assertEqual({a['target'] for a in self.acts(s, 'challenge') if a['source'] == 3}, {2})
        self.assertEqual({a['target'] for a in self.acts(s, 'challenge') if a['source'] == 4}, {1, 2})


class ActivatedAudit(Helpers, unittest.TestCase):
    def test_big_book_of_hunny_reveal_top_hunny_card_to_hand_else_bottom_rule_1_5_3(self):
        hunny = 'Christopher Robin - Hunny Sage'
        s = self.scen(boards=[['Big Book of Hunny'], []], decks=[[hunny, HERON], []], ink=(2, 0))
        s = self.until_settled(self.pick(s, kind='activate', source=1))
        self.assertEqual(self.labels(s.players[0].hand), [hunny])
        self.assertFalse(s.players[0].board[0].ready)
        s = self.scen(boards=[['Big Book of Hunny'], []], decks=[[HERON, hunny], []], ink=(2, 0))
        s = self.until_settled(self.pick(s, kind='activate', source=1))
        self.assertEqual((self.labels(s.players[0].deck), s.players[0].hand), ([hunny, HERON], []))
        s = self.scen(boards=[['Big Book of Hunny'], []], decks=[[hunny], []], ink=(1, 0))
        self.assertEqual(self.acts(s, 'activate'), [])  # 2 ink must be paid in full

    def test_blinding_chem_ball_destabilize_exert_and_2_ink_banish_this_item_rule_1_5_3(self):
        self.assertEqual(self.acts(self.scen(boards=[['Blinding Chem Ball'], []], ink=(1, 0)), 'activate'), [])
        s = self.scen(boards=[['Blinding Chem Ball'], []], ink=(2, 0))
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual(self.labels(s.players[0].discard), ['Blinding Chem Ball'])
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_blue_smoke_cloud_of_mystery_ward_until_the_start_of_your_next_turn_rule_6_1_13_3(self):
        self.assertEqual(self.acts(self.scen(boards=[['Blue Smoke', HERON], []]), 'activate'), [])  # 1 ink unpaid
        s = self.scen(boards=[['Blue Smoke', HERON], [HERON]], ink=(1, 0), decks=[[POET] * 2, [POET] * 2])
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Blue Smoke'])  # banished as part of the cost
        s = self.pick(s, kind='resolve_action', target=2)
        self.assertIn('Ward', self.e.keywords(s, s.players[0].board[0]))
        s = self.step(s, {'kind': 'end'})
        self.assertIn('Ward', self.e.keywords(s, s.players[0].board[0]))  # through the opponent's turn
        s = self.step(s, {'kind': 'end'})
        self.assertNotIn('Ward', self.e.keywords(s, s.players[0].board[0]))  # ends as your next turn starts

    def test_broken_pod_card_from_chosen_players_discard_to_the_bottom_of_their_deck(self):
        s = self.scen(boards=[[POD], []], decks=[[HERON], [HERON]], ink=(1, 0))
        self.discard(s, 0, [POET, 'Bo Peep - Caring Shepherd'])
        self.discard(s, 1, ['Bo Peep - Caring Shepherd'])
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual([a['player'] for a in self.acts(s, 'vm_zone_owner')], [0, 1])
        theirs = self.until_settled(self.pick(s, kind='vm_zone_owner', player=1))
        self.assertEqual(self.labels(theirs.players[1].deck), [HERON, 'Bo Peep - Caring Shepherd'])
        mine = self.pick(s, kind='vm_zone_owner', player=0)
        self.assertEqual(len(self.acts(mine, 'vm_zone_card')), 2)
        mine = self.until_settled(self.pick(mine, kind='vm_zone_card', index=0))
        self.assertEqual(self.labels(mine.players[0].deck), [HERON, POET])
        self.assertEqual(self.acts(self.scen(boards=[[POD], []]), 'activate'), [])  # 1 ink unpaid

    def test_brooklyn_full_throttle_wild_ride_6_ink_gain_1_lore_no_exert_rule_6_3_1_1(self):
        bft = 'Brooklyn - Full Throttle'
        s = self.play(self.scen(hands=[[bft], []], ink=(13, 0)))
        for lore in (1, 2):
            s = self.until_settled(self.pick(s, kind='activate', source=1))
            self.assertEqual(s.players[0].lore, lore)
        self.assertEqual(self.acts(s, 'activate'), [])  # no ink left
        self.assertEqual(len(self.acts(self.scen(boards=[[{'card': bft, 'ready': False}], []], ink=(6, 0)), 'activate')), 1)
        self.assertEqual(self.acts(self.scen(boards=[[{'card': bft, 'ready': False}], []], ink=(5, 0)), 'activate'), [])

    def test_bruno_undetected_uncle_named_card_to_hand_and_3_lore_else_back_on_top(self):
        s = self.scen(boards=[['Bruno Madrigal - Undetected Uncle'], []], decks=[[POET, HERON], []])
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        # Rule 5.2.6: the player names a card name, never a version (name + version is the full
        # name), and the revealed card is the named card when that name is one of its names
        # (5.2.6.1; 5.2.6.2 Example B is this ability). So Big Nose is named, not Big Nose -
        # Lovesick Poet.
        hit = self.until_settled(self.pick(s, kind='vm_reveal_name', name='Big Nose'))
        self.assertEqual((self.labels(hit.players[0].hand), hit.players[0].lore), ([POET], 3))
        miss = self.until_settled(self.pick(s, kind='vm_reveal_name', name='Black Heron'))  # a different name
        self.assertEqual((self.labels(miss.players[0].deck), miss.players[0].lore, miss.players[0].hand),
                         ([POET, HERON], 0, []))

    def test_bunch_of_balloons_out_of_sight_3_ink_returns_it_to_hand_rule_6_3_1_2(self):
        s = self.scen(hands=[['Bunch of Balloons'], []], boards=[[BOOST_LOC], []], ink=(4, 0))
        s = self.pick(self.pick(self.play(s), kind='resolve'), kind='vm_applied_target', target=1)
        s = self.until_settled(self.pick(s, kind='activate', source=2))
        self.assertEqual(self.labels(s.players[0].hand), ['Bunch of Balloons'])
        self.assertNotIn('Evasive', self.e.keywords(s, s.players[0].board[0]))
        self.assertEqual(self.acts(self.scen(boards=[[BOOST_LOC, 'Bunch of Balloons'], []], ink=(2, 0)), 'activate'), [])


class StaticAndActionAudit(Helpers, unittest.TestCase):
    def test_besties_assemble_look_at_4_may_take_a_character_rest_on_bottom_rule_6_1_4(self):
        deck = [POD, HERON, "Bruno's Return", POET, 'Boo - Human Child']
        s = self.scen(hands=[['Besties, Assemble!'], []], decks=[deck, []], ink=(1, 0))
        s = self.pick(self.play(s), kind='resolve_action')
        self.assertEqual([a['index'] for a in self.acts(s, 'vm_look_take')], [1, 3])  # character cards only
        self.assertIn({'kind': 'vm_look_finish'}, self.acts(s))  # "may": take nothing
        s = self.until_settled(self.pick(s, kind='vm_look_take', index=1))
        self.assertEqual(self.labels(s.players[0].hand), [HERON])
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Boo - Human Child')
        self.assertEqual(sorted(self.labels(s.players[0].deck)[1:]), sorted([POD, "Bruno's Return", POET]))

    def test_blue_smoke_theatrical_entrance_1_less_with_your_darkwing_duck_rule_6_1_16_2(self):
        dw = 'Darkwing Duck - Crime Fighter'
        self.assertEqual(len(self.acts(self.scen(hands=[['Blue Smoke'], []], boards=[[dw], []]), 'play')), 1)
        self.assertEqual(self.acts(self.scen(hands=[['Blue Smoke'], []], boards=[[], [dw]]), 'play'), [])
        s = self.scen(hands=[['Blue Smoke'], []], ink=(1, 0))
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.cid('Blue Smoke')]), 1)

    def test_bo_peep_your_woody_gains_bodyguard_challenger_must_choose_it_rule_8_3_3(self):
        bo = 'Bo Peep - Caring Shepherd'
        s = self.scen(boards=[[HERON], [bo, {'card': WOODY, 'ready': False}, {'card': HERON, 'ready': False}]])
        self.assertEqual(self.acts(s, 'challenge'), [{'kind': 'challenge', 'source': 1, 'target': 3}])
        s = self.scen(boards=[[HERON, {'card': WOODY, 'ready': False}], [bo]])
        self.assertNotIn('Bodyguard', self.e.keywords(s, s.players[0].board[1]))  # an opposing Woody
        s = self.scen(boards=[[HERON], [{'card': WOODY, 'ready': False}, {'card': HERON, 'ready': False}]])
        self.assertEqual(len(self.acts(s, 'challenge')), 2)  # no Bo Peep, no limiter

    def test_bobby_soundboard_whiz_your_cheese_tower_gains_exert_1_ink_get_1_ink_drop(self):
        bobby, tower = 'Bobby Zimuruski - Soundboard Whiz', 'Leaning Tower of Cheese-a'
        s = self.scen(boards=[[bobby, tower], []], ink=(1, 0))
        acts = self.acts(s, 'activate')
        self.assertEqual(acts, [{'kind': 'activate', 'source': 2, 'effect': 1}])
        s = self.until_settled(self.step(s, acts[0]))
        self.assertEqual((s.players[0].ink_drops, s.players[0].ready_ink, s.players[0].board[1].ready), (1, 0, False))
        self.assertEqual(self.acts(self.scen(boards=[[bobby, tower], []]), 'activate'), [])  # 1 ink unpaid
        self.assertEqual(self.acts(self.scen(boards=[[tower], [bobby]], ink=(1, 0)), 'activate'), [])

    def test_boo_human_child_gets_2_lore_while_5_or_more_cards_in_your_inkwell_rule_6_1_13_5(self):
        for ink, lore in [(4, 1), (5, 3), (6, 3)]:
            s = self.scen(boards=[['Boo - Human Child'], []], ink=(ink, 0))
            s.players[0].ready_ink = 0  # exerted ink cards are still in the inkwell
            self.assertEqual(self.e.stat(s.players[0].board[0], 'lore', s), lore)
        s = self.scen(boards=[['Boo - Human Child'], []], ink=(0, 5))
        self.assertEqual(self.e.stat(s.players[0].board[0], 'lore', s), 1)
        s = self.pick(self.scen(boards=[['Boo - Human Child'], []], ink=(5, 0)), kind='quest', source=1)
        self.assertEqual(s.players[0].lore, 3)

    def test_boo_in_disguise_cant_be_challenged_while_you_have_an_exerted_sulley_rule_6_1_13_5(self):
        sulley, boo = 'Sulley - Strategic Scarer', 'Boo - In Disguise'
        for ready, expected in [(False, 3), (True, 2)]:
            s = self.scen(boards=[[HERON], [{'card': boo, 'ready': False}, {'card': sulley, 'ready': ready}]])
            self.assertEqual(self.acts(s, 'challenge'), [{'kind': 'challenge', 'source': 1, 'target': expected}])
        s = self.scen(boards=[[HERON, {'card': sulley, 'ready': False}], [{'card': boo, 'ready': False}]])
        self.assertEqual(self.acts(s, 'challenge'), [{'kind': 'challenge', 'source': 1, 'target': 3}])

    def test_bouncing_ducky_rejected_toys_1_less_per_toy_character_card_in_your_discard_rule_6_1_12(self):
        ducky = "Bouncing Ducky - Sid's Toy"
        s = self.scen(hands=[[ducky], []], ink=(3, 0))
        self.discard(s, 0, ['Bo Peep - Caring Shepherd', 'Bullseye - Loyal Horse', WOODY, HERON, POD])
        self.discard(s, 1, ['Bo Peep - Caring Shepherd'])
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.cid(ducky)]), 3)
        self.assertEqual(len(self.acts(s, 'play')), 1)
        s.players[0].ready_ink = 2
        self.assertEqual(self.acts(s, 'play'), [])
        s = self.discard(self.scen(hands=[[ducky], []]), 0, ['Bo Peep - Caring Shepherd'] * 7)
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.cid(ducky)]), 0)

    def test_stone_by_day_cant_ready_with_3_or_more_cards_in_your_hand_rule_6_1_16_2(self):
        gargoyles = ['Broadway - Sturdy and Strong', 'Bronx - Ferocious Beast',
                     'Brooklyn - Full Throttle', 'Brooklyn - Second in Command']
        for g in gargoyles:
            for held, ready in [(2, True), (3, False)]:
                with self.subTest(g, held=held):
                    s = self.scen(hands=[[], [HERON] * held], boards=[[], [{'card': g, 'ready': False}]],
                                  decks=[[HERON] * 3, [HERON] * 3])
                    self.assertEqual(self.step(s, {'kind': 'end'}).players[1].board[0].ready, ready)
        s = self.scen(hands=[[HERON] * 5, []], boards=[[], [{'card': 'Bronx - Ferocious Beast', 'ready': False}]],
                      decks=[[HERON] * 3, [HERON] * 3])
        self.assertTrue(self.step(s, {'kind': 'end'}).players[1].board[0].ready)  # the opponent's hand doesn't count

    def test_brunos_return_card_back_then_remove_up_to_2_damage_from_chosen_rule_6_1_3(self):
        s = self.scen(hands=[["Bruno's Return"], []], ink=(2, 0),
                      boards=[[{'card': HERON, 'damage': 2}], [{'card': HERON, 'damage': 1}, {'card': WARD, 'damage': 1}]])
        self.discard(s, 0, [POD, POET, HERON])
        s = self.pick(self.play(s), kind='resolve_action')
        self.assertEqual([a['index'] for a in self.acts(s, 'vm_recover')], [1, 2])  # character cards, no skip
        s = self.pick(s, kind='vm_recover', index=1)
        # Rule 1.1.5: the catalog compiles the current printing (id 1965), "You may remove up to 2 damage from
        # chosen character." (the oldest printing's "Then remove"; unit catalog_current_text): a "may" (6.1.4)
        # comes before the choice, and declining chooses nothing.
        self.assertEqual(sorted(a['accept'] for a in self.acts(s, 'vm_optional')), [False, True])
        declined = self.pick(s, kind='vm_optional', accept=False)
        self.assertEqual((self.labels(declined.players[0].hand), declined.players[0].board[0].damage), ([POET], 2))
        s = self.pick(s, kind='vm_optional', accept=True)
        options = {(a['target'], a['amount']) for a in self.acts(s, 'vm_target')}
        self.assertEqual(options, {(1, 0), (1, 1), (1, 2), (2, 0), (2, 1)})  # "up to" includes 0; Ward excluded
        s = self.pick(s, kind='vm_target', target=1, amount=2)
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].board[0].damage), ([POET], 0))
        # No character card in the discard: the second sentence still resolves (6.1.2).
        s = self.scen(hands=[["Bruno's Return"], []], boards=[[{'card': HERON, 'damage': 2}], []], ink=(2, 0))
        s = self.pick(self.play(s), kind='resolve_action')
        self.assertEqual(self.acts(s, 'vm_recover'), [])
        s = self.pick(s, kind='vm_optional', accept=True)  # the current printing's "You may" (1.1.5, 6.1.4)
        s = self.pick(s, kind='vm_target', target=1, amount=1)
        self.assertEqual(s.players[0].board[0].damage, 1)

    def test_bullseye_lets_ride_1_less_with_your_woody_or_jessie_rule_6_1_16_2(self):
        bull = 'Bullseye - Loyal Horse'
        for board, cost in [([], 3), ([WOODY], 2), ([{'card': 'Jessie - Lively Cowgirl', 'ready': False}], 2)]:
            s = self.scen(hands=[[bull], []], boards=[board, []])
            self.assertEqual(self.e.play_cost(s, self.e.cards[self.cid(bull)]), cost)
        self.assertEqual(self.acts(self.scen(hands=[[bull], []], boards=[[], [WOODY]], ink=(2, 0)), 'play'), [])

    def test_but_im_much_faster_alert_and_challenger_2_this_turn_rules_8_2_1_and_8_5_1(self):
        bashful = 'Bashful - Riding the Rails'  # vanilla 3/6 Evasive
        s = self.scen(hands=[["But I'm Much Faster"], []], ink=(1, 0), decks=[[POET] * 2, [POET] * 2],
                      boards=[[HERON], [{'card': bashful, 'ready': False}, WARD]])
        self.assertEqual(self.acts(s, 'challenge'), [])  # Evasive, and Big Mama is ready
        s = self.play(s)
        self.assertEqual([a['target'] for a in self.acts(s, 'resolve_action')], [1, 2])  # Ward excluded
        s = self.pick(s, kind='resolve_action', target=1)
        self.assertEqual(self.e.keywords(s, s.players[0].board[0]), {'Alert': 1, 'Challenger': 2})
        fought = self.until_settled(self.step(s, {'kind': 'challenge', 'source': 1, 'target': 2}))
        self.assertEqual(fought.players[1].board[0].damage, 3 + 2)
        later = self.step(s, {'kind': 'end'})
        self.assertEqual(self.e.keywords(later, later.players[0].board[0]), {})


if __name__ == '__main__':
    unittest.main()
