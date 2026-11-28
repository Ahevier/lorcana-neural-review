"""Keyword mechanics audit 1: singing, Singer (8.11) and Sing Together (8.12).

Each test sets up real Core cards with Engine.scenario in the lab's Python engine and checks one
rule case against the official rules (references/rules-2026-10.txt). Only rules-correct behaviour is
pinned. Where the Rust engine deviates, the problem is described in data/keyword-notes/1.json, not here.

Rules used throughout:
  1.5.5 / 1.5.5.1  singing a song is an alternate cost; 4.3.2.2 choose one alternate cost.
  5.4.4.2          "! a character with ink cost N or greater" to play the song instead of its ink cost.
  glossary         sing/singing; drying characters "can't quest, challenge, or ! to pay any cost".
  8.11.1-8.11.3    Singer N; counts as cost N only to sing songs; "+N cost to sing songs" combines.
  8.12.1-8.12.3    Sing Together; total of one or more ready characters; each singer's
                   "whenever this character sings a song" triggers.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_keywords_1

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest

from audit_tests import LAB
from engine import Engine
from rules_catalog import load_catalog

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class SingingBase(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        self.id = {d['label']: k for k, d in self.e.cards.items()}
        i = self.id
        # Vanilla characters (no rules text) by ink cost.
        self.v1 = i['Olaf - Friendly Snowman']            # cost 1, Amethyst
        self.v2 = i['Aurora - Regal Princess']            # cost 2, Sapphire
        self.v3 = i['Mickey Mouse - True Friend']         # cost 3, Amber
        self.v4 = i["Mushu - Braggin' Dragon"]            # cost 4, Amethyst
        self.v5 = i['Virana - Fang Chief']                # cost 5, Emerald
        # Songs whose effects need no choices.
        self.song1 = i["But I'm Much Faster"]             # cost 1 (needs a target)
        self.song2 = i['One Jump Ahead']                  # cost 2: top card of deck into inkwell
        self.song3 = i['Strength of a Raging Fire']       # cost 3
        self.song4 = i['Four Dozen Eggs']                 # cost 4
        self.song5 = i['What Else Can I Do?']             # cost 5
        self.song6 = i['Higitus Figitus']                 # cost 6: get 3 ink drops
        self.song7 = i['People Gonna Come Here']          # cost 7
        self.pirates = i["A Pirate's Life"]               # cost 6, Sing Together 6: opp -2 lore, you +2
        self.under_sea = i['Under the Sea']               # cost 8, Sing Together 8
        self.i2i = i['I2I']                               # cost 9, Sing Together 9
        self.look_family = i['Look at This Family']       # cost 7, Sing Together 7
        self.nobody = i['Nobody Like U']                  # cost 5, Sing Together 5
        self.un_poco = i['Un Poco Loco']                  # cost 3, Sing Together 3
        self.vanessa = i['Ursula - Vanessa']              # cost 2, Singer 4
        self.atlantica = i['Atlantica - Concert Hall']    # location: +2 cost to sing songs while here
        self.guitar = i['Ancestral Guitar']               # gains Singer and +2 cost to sing this turn

    # ---------- helpers ----------
    def scen(self, hands=None, boards=None, decks=None, discards=None, ink=(0, 0), lore=(0, 0)):
        discards = discards or [[], []]
        decks = decks or [[self.v1] * 8, [self.v1] * 8]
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

    def drain(self, s):
        """Resolve the song and any triggers, taking the first legal choice (accepting a 'may')."""
        for _ in range(60):
            if not (s.pending or s.bag or s.selection):
                return s
            s = self.step(s, self.acts(s)[0])
        self.fail('did not settle')

    def singers_of(self, s, hand_index):
        return sorted(a['source'] for a in self.acts(s, 'sing') if a['index'] == hand_index)

    def can_begin_together(self, s, hand_index):
        return {'kind': 'begin_singing', 'index': hand_index} in self.acts(s, 'begin_singing')

    def sing_together(self, s, hand_index, uids):
        s = self.step(s, {'kind': 'begin_singing', 'index': hand_index})
        for uid in uids:
            self.assertIn({'kind': 'choose_singer', 'source': uid}, self.acts(s), uid)
            s = self.step(s, {'kind': 'choose_singer', 'source': uid})
        self.assertIn({'kind': 'finish_singing'}, self.acts(s))
        return self.step(s, {'kind': 'finish_singing'})

    def to_turn(self, s, seat):
        s = self.step(s, {'kind': 'end'})
        for _ in range(60):
            if s.active == seat and not (s.pending or s.bag or s.selection):
                return s
            s = self.step(s, self.acts(s)[0])
        self.fail('turn did not pass')

    def board(self, s, seat, j):
        return s.players[seat].board[j]

    def label(self, cid):
        return self.e.cards[cid]['label']


class SongAlternateCost(SingingBase):
    """5.4.4.2, 1.5.5.1, glossary "sing/singing", "drying", 4.3.x."""

    def test_5_4_4_2_ready_dry_character_with_cost_n_sings_a_cost_n_song_without_ink(self):
        s = self.scen(hands=[[self.song2], []], boards=[[self.v2], []], ink=(0, 0))
        self.assertEqual(self.acts(s, 'play'), [], 'no ink: the song cannot be paid for')
        self.assertEqual(self.singers_of(s, 0), [1], 'cost 2 = song cost 2: "N or greater"')
        s = self.step(s, {'kind': 'sing', 'index': 0, 'source': 1})
        self.assertFalse(self.board(s, 0, 0).ready, 'the singer exerts as the cost')
        s = self.drain(s)
        self.assertEqual(len(s.players[0].inkwell), 1, "the song's effect resolved")
        self.assertEqual([self.label(c) for c in s.players[0].discard], ['One Jump Ahead'])
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_5_4_4_2_character_cheaper_than_the_song_cannot_sing_it(self):
        s = self.scen(hands=[[self.song2], []], boards=[[self.v1], []])
        self.assertEqual(self.singers_of(s, 0), [])

    def test_glossary_drying_character_cannot_exert_to_sing(self):
        s = self.scen(hands=[[self.song2], []], boards=[[{'card': self.v5, 'dry': False}], []])
        self.assertEqual(self.singers_of(s, 0), [])

    def test_exerted_character_cannot_sing(self):
        s = self.scen(hands=[[self.song2], []], boards=[[{'card': self.v5, 'dry': True, 'ready': False}], []])
        self.assertEqual(self.singers_of(s, 0), [])

    def test_5_4_4_2_only_characters_sing_not_items_or_locations(self):
        contract = self.id['Signed Contract']  # item, cost 2
        s = self.scen(hands=[[self.song2, self.song1], []],
                      boards=[[{'card': contract, 'dry': True}, {'card': self.atlantica, 'dry': True}], []])
        self.assertEqual(self.acts(s, 'sing'), [])

    def test_only_the_players_own_characters_pay_the_cost(self):
        s = self.scen(hands=[[self.song2, self.pirates], []], boards=[[], [self.v5, self.v5]])
        self.assertEqual(self.acts(s, 'sing') + self.acts(s, 'begin_singing'), [])

    def test_singing_plays_the_song_and_play_triggers_resolve_after_it(self):
        # 5.4.5 / 4.3.4: "whenever you play a song" (P.J. Pete) and "whenever an opponent plays a
        # song" (Signed Contract) trigger on a sung song; the song's effect resolves first.
        pete = self.id['P.J. Pete - Caught Up in the Music']
        contract = self.id['Signed Contract']
        s = self.scen(hands=[[self.song2], []], boards=[[pete, self.v2], [{'card': contract, 'dry': True}]])
        strength = self.e.stat(self.board(s, 0, 0), 'strength', s)
        s = self.step(s, {'kind': 'sing', 'index': 0, 'source': 2})
        self.assertTrue(s.pending, 'the song resolves before the bag')
        self.assertEqual(sorted(e['controller'] for e in s.bag), [0, 1])
        s = self.drain(s)
        self.assertEqual(self.e.stat(self.board(s, 0, 0), 'strength', s), strength + 2)
        self.assertEqual(len(s.players[1].hand), 1, 'Signed Contract drew')

    def test_4_3_5_singing_keeps_the_song_cost_for_a_cost_based_play_ban(self):
        # Gizmoduck: "While you have no cards in your hand, opponents can't play actions with cost
        # 4 or more." Singer 4 doesn't make Four Dozen Eggs cost less (4.3.5), so it stays banned.
        gizmo = self.id['Gizmoduck - Duckburg Defender']
        s = self.scen(hands=[[], [self.song4, self.song2]], boards=[[gizmo], [self.vanessa]])
        s = self.to_turn(s, 1)
        self.assertEqual(s.players[0].hand, [])
        self.assertEqual(self.singers_of(s, 0), [], 'cost-4 song: banned even when sung')
        self.assertEqual(self.singers_of(s, 1), [2], 'cost-2 song: allowed')

    def test_1_2_2_cant_play_actions_also_stops_singing(self):
        toulouse = self.id['Toulouse - Rough and Tumble']
        s = self.scen(hands=[[toulouse], [self.song2, self.pirates]], boards=[[], [self.v3, self.v3]], ink=(2, 0))
        s = self.step(s, next(a for a in self.acts(s, 'play') if a['index'] == 0))
        s = self.drain(s)
        s = self.to_turn(s, 1)
        self.assertEqual(self.acts(s, 'sing') + self.acts(s, 'begin_singing'), [])
        s = self.to_turn(self.to_turn(s, 0), 1)
        self.assertEqual(self.singers_of(s, 0), [1, 2], 'the ban ended at the start of the Toulouse player\'s turn')
        self.assertTrue(self.can_begin_together(s, 1))

    def test_4_3_6_next_action_discount_is_used_by_a_sung_song(self):
        arm = self.id["Buzz's Arm"]  # ⟳ — You pay 1 ⬡ less for the next action or item you play this turn.
        s = self.scen(hands=[[self.song2, self.song4], []], boards=[[{'card': arm, 'dry': True}, self.v2], []], ink=(4, 0))
        s = self.drain(self.step(s, self.acts(s, 'activate')[0]))
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.song4]), 3)
        s = self.drain(self.step(s, {'kind': 'sing', 'index': 0, 'source': 2}))
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.song4]), 4, 'the sung song used the discount')
        self.assertEqual(s.players[0].ready_ink, 4)

    def test_4_3_4_discount_from_the_singers_exert_trigger_applies_to_the_next_action(self):
        # Belle - Exceptional Writer: "During your turn, whenever this character exerts, you pay 2 ⬡
        # less for the next action you play this turn." Exerting to sing triggers it; it resolves
        # after the song is played, so it is left for the next action.
        belle = self.id['Belle - Exceptional Writer']
        s = self.scen(hands=[[self.song5, self.song4], []], boards=[[belle], []], ink=(4, 0))
        s = self.drain(self.step(s, {'kind': 'sing', 'index': 0, 'source': 1}))
        four_dozen = next(c for c in s.players[0].hand if c == self.song4)
        self.assertEqual(self.e.play_cost(s, self.e.cards[four_dozen]), 2)

    def test_8_7_4_reckless_character_can_sing(self):
        gaston = self.id['Gaston - Arrogant Hunter']  # cost 2, Reckless
        s = self.scen(hands=[[self.song2], []], boards=[[gaston], []])
        self.assertEqual(self.singers_of(s, 0), [1])

    def test_8_16_4_adventurous_character_can_sing(self):
        mickey = self.id['Mickey Mouse - Best in Town']  # cost 1, Adventurous
        s = self.scen(hands=[[self.song1], []], boards=[[mickey], []])
        self.assertIn('Adventurous', self.e.keywords(s, self.board(s, 0, 0)))
        self.assertEqual(self.singers_of(s, 0), [1])

    def test_8_9_1_rush_does_not_let_a_drying_character_sing(self):
        copper = self.id['Copper - On the Scent']  # cost 6, Rush, Reckless
        s = self.scen(hands=[[copper, self.song2], []], ink=(6, 0))
        s = self.drain(self.step(s, next(a for a in self.acts(s, 'play') if a['index'] == 0)))
        self.assertEqual(self.acts(s, 'sing'), [])

    def test_8_10_5_shifted_character_sings_only_if_its_base_was_dry(self):
        base = self.id['Powerline - Taking the Stage']             # cost 2, Singer 4
        star = self.id["Powerline - World's Greatest Rock Star"]   # Shift 4, Singer 9
        s = self.scen(hands=[[star, self.look_family], []], boards=[[base], []], ink=(4, 0))
        s = self.drain(self.step(s, self.acts(s, 'shift')[0]))
        self.assertEqual(self.singers_of(s, 0), [1], 'base was dry: the shifted character is dry (8.10.4)')
        s = self.scen(hands=[[base, star, self.look_family], []], ink=(6, 0))
        s = self.drain(self.step(s, next(a for a in self.acts(s, 'play') if a['index'] == 0)))
        s = self.drain(self.step(s, self.acts(s, 'shift')[0]))
        self.assertEqual(self.acts(s, 'sing'), [], 'base was drying: so is the shifted character')

    def test_cant_exert_to_sing_blocks_singing_alone_and_together(self):
        dopey = self.id['Dopey - Drawn to Music']  # cost 6: "This character can't ⟳ to sing songs."
        s = self.scen(hands=[[self.song2, self.pirates], []], boards=[[dopey, self.v3], []])
        self.assertEqual(self.singers_of(s, 0), [2])
        self.assertFalse(self.can_begin_together(s, 1), 'Dopey 6 + 3 would reach 6, but Dopey may not sing')

    def test_timed_cant_sing_lasts_until_the_start_of_the_sources_next_turn(self):
        blessing = self.id["Mamá Imelda's Blessing"]  # ⟳, 1 ⬡ — chosen character can't ⟳ to sing songs until the start of your next turn
        s = self.scen(hands=[[], [self.song2, self.pirates]], boards=[[{'card': blessing, 'dry': True}], [self.v3, self.v3]], ink=(1, 0))
        s = self.step(s, self.acts(s, 'activate')[0])
        s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': 2}))
        s = self.to_turn(s, 1)
        self.assertEqual(self.singers_of(s, 0), [3])
        self.assertFalse(self.can_begin_together(s, 1), 'the restricted character cannot join Sing Together')
        s = self.to_turn(self.to_turn(s, 0), 1)
        self.assertEqual(self.singers_of(s, 0), [2, 3], 'ended at the start of the Blessing player\'s turn')

    def test_a_readied_singer_that_cant_quest_can_still_sing(self):
        # I2I readies its singers, who "can't quest for the rest of this turn": that restriction
        # doesn't stop exerting them to sing again.
        s = self.scen(hands=[[self.i2i, self.song2], []], boards=[[self.v5, self.v4], []])
        s = self.drain(self.sing_together(s, 0, [1, 2]))
        self.assertTrue(all(b.ready for b in s.players[0].board))
        self.assertEqual(self.acts(s, 'quest'), [])
        song2 = s.players[0].hand.index(self.song2)
        self.assertEqual(self.singers_of(s, song2), [1, 2])


class Singer(SingingBase):
    """8.11.1-8.11.3 Singer, granted Singer, and the singing bonuses."""

    def test_8_11_1_singer_n_sings_a_song_of_cost_n(self):
        s = self.scen(hands=[[self.song4], []], boards=[[self.vanessa], []])
        self.assertEqual(self.singers_of(s, 0), [1])

    def test_8_11_1_singer_n_cannot_sing_a_song_costing_more_than_n(self):
        s = self.scen(hands=[[self.song5], []], boards=[[self.vanessa], []])
        self.assertEqual(self.singers_of(s, 0), [])

    def test_8_11_2_singer_does_not_change_the_cost_other_effects_read(self):
        # Ursula - Voice Stealer: exert chosen opposing ready character, then you may play a song
        # with cost <= that character's cost for free. Vanessa's cost is 2 (Singer 4 counts only to
        # sing songs), so Four Dozen Eggs (4) is not offered.
        stealer = self.id['Ursula - Voice Stealer']
        s = self.scen(hands=[[stealer, self.song2, self.song4], []], boards=[[], [self.vanessa]], ink=(5, 0))
        s = self.step(s, next(a for a in self.acts(s, 'play') if a['index'] == 0))
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': 1})
        s = self.step(s, {'kind': 'vm_optional', 'accept': True})
        offered = [self.label(s.players[0].hand[a['index']]) for a in self.acts(s) if a['kind'] == 'vm_playrule']
        self.assertEqual(offered, ['One Jump Ahead'])

    def test_8_11_3_example_ursula_vanessa_at_atlantica_counts_as_6(self):
        s = self.scen(hands=[[self.song6, self.song7], []],
                      boards=[[{'card': self.atlantica, 'dry': True}, {'card': self.vanessa, 'dry': True, 'location': 1}], []])
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 1)), 6)
        self.assertEqual(self.singers_of(s, 0), [2])
        self.assertEqual(self.singers_of(s, 1), [])

    def test_location_bonus_adds_to_the_printed_cost_of_a_character_without_singer(self):
        s = self.scen(hands=[[self.song5, self.song6], []],
                      boards=[[{'card': self.atlantica, 'dry': True}, {'card': self.v3, 'dry': True, 'location': 1}, self.v3], []])
        self.assertEqual(self.singers_of(s, 0), [2], 'the cost-3 character at Atlantica counts as 5; the other stays 3')
        self.assertEqual(self.singers_of(s, 1), [])

    def test_ancestral_guitar_adds_2_to_cost_or_to_singer_for_this_turn(self):
        music_lover = self.id['Max Goof - Music Lover']  # cost 3, Singer 5
        s = self.scen(hands=[[self.song5, self.look_family], []],
                      boards=[[{'card': self.guitar, 'dry': True}, {'card': self.guitar, 'dry': True}, self.v3, music_lover], []],
                      ink=(2, 0))
        self.assertEqual(self.singers_of(s, 0), [4])
        for uid, target in ((1, 3), (2, 4)):
            s = self.step(s, {'kind': 'activate', 'source': uid, 'effect': 1})
            s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': target}))
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 2)), 5, 'cost 3 + 2')
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 3)), 7, 'Singer 5 + 2 (8.11.3)')
        self.assertEqual(self.singers_of(s, 0), [3, 4])
        self.assertEqual(self.singers_of(s, 1), [4])
        s = self.to_turn(s, 1)
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 2)), 3, '"this turn" ended')
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 3)), 5)

    def test_granted_singer_makes_the_character_one_with_singer(self):
        roxanne = self.id['Roxanne - Powerline Fan']  # while you have a character with Singer: +1 ¤ +1 ◊
        s = self.scen(boards=[[{'card': self.guitar, 'dry': True}, self.v3, roxanne], []], ink=(1, 0))
        before = (self.e.stat(self.board(s, 0, 2), 'strength', s), self.e.stat(self.board(s, 0, 2), 'lore', s))
        s = self.step(s, self.acts(s, 'activate')[-1])
        s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': 2}))
        self.assertIn('Singer', self.e.keywords(s, self.board(s, 0, 1)))
        after = (self.e.stat(self.board(s, 0, 2), 'strength', s), self.e.stat(self.board(s, 0, 2), 'lore', s))
        self.assertEqual(after, (before[0] + 1, before[1] + 1))

    def test_conditional_singer_is_gained_and_lost_during_the_turn(self):
        # Mickey Mouse - Amber Champion: "While you have 2 or more other Amber characters in play,
        # this character gains Singer 8."
        champion = self.id['Mickey Mouse - Amber Champion']  # cost 4
        queen = self.id['The Queen - Regal Monarch']         # Amber, cost 1
        let_it_go = self.id['Let It Go']                     # cost 5: chosen character into its inkwell
        s = self.scen(hands=[[queen, self.under_sea, let_it_go], []], boards=[[champion, self.v3, self.v5], []], ink=(1, 0))
        self.assertEqual(self.singers_of(s, 1), [])
        s = self.drain(self.step(s, next(a for a in self.acts(s, 'play') if a['index'] == 0)))
        self.assertEqual(self.e.keywords(s, self.board(s, 0, 0)).get('Singer'), 8)
        sea = s.players[0].hand.index(self.under_sea)
        self.assertEqual(self.singers_of(s, sea), [1], 'gained when the second other Amber character entered')
        go = s.players[0].hand.index(let_it_go)
        s = self.step(s, {'kind': 'sing', 'index': go, 'source': 3})
        queen_uid = next(b.uid for b in s.players[0].board if b.card == queen)
        s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': queen_uid}))
        self.assertNotIn('Singer', self.e.keywords(s, self.board(s, 0, 0)))
        sea = s.players[0].hand.index(self.under_sea)
        self.assertEqual(self.singers_of(s, sea), [], 'lost when it left play')

    def test_song_being_sung_is_not_in_the_discard_while_its_cost_is_paid(self):
        # Miguel Rivera - Street Musician (cost 1): Singer 3 only while a song card is in your discard.
        miguel = self.id['Miguel Rivera - Street Musician']
        s = self.scen(hands=[[self.song2, self.song3], []], boards=[[miguel, self.v2], []])
        self.assertEqual(self.singers_of(s, 1), [], 'empty discard: Miguel counts as 1')
        self.assertEqual(self.singers_of(s, 0), [2])
        s = self.drain(self.step(s, {'kind': 'sing', 'index': 0, 'source': 2}))
        self.assertEqual(self.singers_of(s, 0), [1], 'after One Jump Ahead resolved into the discard')

    def test_8_1_2_singer_instances_dont_stack_but_plus_n_bonuses_add(self):
        champion = self.id['Mickey Mouse - Amber Champion']
        queen = self.id['The Queen - Regal Monarch']
        s = self.scen(boards=[[{'card': self.guitar, 'dry': True}, champion, queen, self.v3], []], ink=(1, 0))
        s = self.step(s, self.acts(s, 'activate')[-1])
        s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': 2}))
        self.assertEqual(self.e.keywords(s, self.board(s, 0, 1)).get('Singer'), 8, 'one Singer, not 8 + another')
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 1)), 10, 'Singer 8 + 2 (8.11.3)')
        s = self.scen(boards=[[{'card': self.guitar, 'dry': True}, {'card': self.guitar, 'dry': True}, self.v3], []], ink=(2, 0))
        for uid in (1, 2):
            s = self.step(s, {'kind': 'activate', 'source': uid, 'effect': 1})
            s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': 3}))
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 2)), 7, 'two separate +2 effects: 3 + 2 + 2')

    def test_singer_on_cards_outside_play_is_the_printed_keyword(self):
        # Never Too Far Apart: "Reveal up to 3 character cards with Singer". A static ability that
        # grants Singer works only in play (1.6.1), so Miguel - Street Musician in the deck has none.
        far_apart = self.id['Never Too Far Apart']   # Sing Together 9
        ariel = self.id['Ariel - Singing Mermaid']   # Singer 7
        gazelle = self.id['Gazelle - Ballad Singer']  # Singer 7
        music_lover = self.id['Max Goof - Music Lover']  # Singer 5
        miguel = self.id['Miguel Rivera - Street Musician']
        deck = [gazelle, self.v1, music_lover, miguel] + [self.v1] * 6
        s = self.scen(hands=[[far_apart], []], boards=[[ariel, self.v2], []], decks=[deck, [self.v1] * 5])
        s = self.sing_together(s, 0, [1, 2])
        s = self.step(s, self.acts(s)[0])
        takes = sorted(a['index'] for a in self.acts(s) if a['kind'] == 'vm_reveal_take')
        self.assertEqual(takes, [0, 2])


class SingTogether(SingingBase):
    """8.12.1-8.12.3."""

    def test_8_12_group_reaching_the_number_exerts_and_plays_the_song(self):
        s = self.scen(hands=[[self.pirates], []], boards=[[self.v3, self.v3], []], lore=(0, 5))
        self.assertEqual(self.singers_of(s, 0), [], 'neither alone reaches cost 6')
        s = self.sing_together(s, 0, [1, 2])
        self.assertTrue(all(not b.ready for b in s.players[0].board))
        self.assertTrue(s.pending, 'the cost is paid before the effect resolves')
        s = self.drain(s)
        self.assertEqual((s.players[0].lore, s.players[1].lore), (2, 3))
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertEqual([self.label(c) for c in s.players[0].discard], ["A Pirate's Life"])

    def test_8_12_2_total_below_the_number_is_not_offered(self):
        s = self.scen(hands=[[self.pirates], []], boards=[[self.v3, self.v2], []])
        self.assertFalse(self.can_begin_together(s, 0))

    def test_8_12_2_drying_and_exerted_characters_do_not_count(self):
        s = self.scen(hands=[[self.pirates], []], boards=[[self.v3, {'card': self.v3, 'dry': False}], []])
        self.assertFalse(self.can_begin_together(s, 0))
        s = self.scen(hands=[[self.pirates], []], boards=[[self.v3, {'card': self.v3, 'dry': True, 'ready': False}], []])
        self.assertFalse(self.can_begin_together(s, 0))

    def test_8_11_1_with_8_12_singer_value_counts_toward_the_total(self):
        s = self.scen(hands=[[self.pirates], []], boards=[[self.vanessa, self.v2], []])
        s = self.drain(self.sing_together(s, 0, [1, 2]))
        self.assertEqual(s.players[0].lore, 2)

    def test_8_12_1_one_character_alone_can_pay_sing_together(self):
        ariel = self.id['Ariel - Singing Mermaid']  # cost 4, Singer 7
        s = self.scen(hands=[[self.pirates], []], boards=[[ariel], []])
        self.assertEqual(self.singers_of(s, 0), [1], 'also the plain song rule (5.4.4.2)')
        s = self.drain(self.sing_together(s, 0, [1]))
        self.assertEqual(s.players[0].lore, 2)

    def test_8_12_1_any_number_of_singers_may_sing_extra_singers_included(self):
        s = self.scen(hands=[[self.pirates], []], boards=[[self.v3] * 10, []])
        s = self.sing_together(s, 0, [1, 2, 3, 4, 5, 6])
        self.assertEqual([b.ready for b in s.players[0].board], [False] * 6 + [True] * 4)

    def test_cant_sing_without_sing_together_is_only_a_bar_on_singing_alone(self):
        meilin = self.id['Meilin Lee - Lead Vocalist']  # cost 1, Singer 3
        s = self.scen(hands=[[self.song3, self.un_poco, self.pirates], []], boards=[[meilin, self.v3], []])
        self.assertNotIn(1, self.singers_of(s, 0), 'plain song rule: barred')
        self.assertNotIn(1, self.singers_of(s, 1))
        self.assertTrue(self.can_begin_together(s, 2))
        s = self.drain(self.sing_together(s, 2, [1, 2]))
        self.assertEqual(s.players[0].lore, 2, 'she joins a group')
        s = self.scen(hands=[[self.un_poco], []], boards=[[meilin], []])
        s = self.sing_together(s, 0, [1])
        self.assertFalse(self.board(s, 0, 0).ready, 'and pays Sing Together 3 alone')

    def test_8_12_3_each_singer_whenever_this_character_sings_triggers(self):
        miguel = self.id['Miguel Rivera - Promising Musician']  # cost 3: whenever this character sings a song, gain 1 lore
        s = self.scen(hands=[[self.pirates], []], boards=[[miguel, miguel], []])
        s = self.sing_together(s, 0, [1, 2])
        self.assertEqual(len(s.bag), 2)
        s = self.drain(s)
        self.assertEqual(s.players[0].lore, 4, 'song 2 + two triggers')

    def test_with_sing_together_trigger_needs_sing_together_as_the_cost_paid(self):
        town = self.id['4*Town - Hottest Band of the Year']  # Singer 5: whenever this character sings a song with Sing Together, draw a card
        s = self.drain(self.sing_together(self.scen(hands=[[self.pirates], []], boards=[[town, self.v1], []]), 0, [1, 2]))
        self.assertEqual(len(s.players[0].hand), 1, 'one of a group')
        s = self.drain(self.sing_together(self.scen(hands=[[self.nobody], []], boards=[[town], []]), 0, [1]))
        self.assertEqual(len(s.players[0].hand), 1, 'alone, paying Sing Together 5')
        s = self.scen(hands=[[self.nobody], []], boards=[[town], []])
        s = self.drain(self.step(s, {'kind': 'sing', 'index': 0, 'source': 1}))
        self.assertEqual(len(s.players[0].hand), 0, 'alone, by the plain song rule (4.3.2.2: one alternate cost)')

    def test_two_or_more_singers_condition_counts_the_characters_that_sang(self):
        s = self.drain(self.sing_together(self.scen(hands=[[self.i2i], []], boards=[[self.v5, self.v4], []]), 0, [1, 2]))
        self.assertEqual([b.ready for b in s.players[0].board], [True, True])
        megastar = self.id['Powerline - Megastar']  # Singer 9
        s = self.drain(self.sing_together(self.scen(hands=[[self.i2i], []], boards=[[megastar], []]), 0, [1]))
        self.assertFalse(self.board(s, 0, 0).ready, 'one singer')
        s = self.scen(hands=[[self.i2i], []], boards=[[self.v5, self.v4], []], ink=(9, 0))
        s = self.drain(self.step(s, self.acts(s, 'play')[0]))
        self.assertEqual([b.ready for b in s.players[0].board], [True, True], 'paid with ink: nobody sang')

    def test_8_11_3_location_bonus_counts_for_each_singer_in_sing_together(self):
        s = self.scen(hands=[[self.under_sea], []],
                      boards=[[{'card': self.atlantica, 'dry': True},
                               {'card': self.v2, 'dry': True, 'location': 1}, {'card': self.v2, 'dry': True, 'location': 1}], []])
        self.assertTrue(self.can_begin_together(s, 0), '(2 + 2) + (2 + 2) = 8')
        s = self.scen(hands=[[self.under_sea], []], boards=[[{'card': self.atlantica, 'dry': True}, self.v2, self.v2], []])
        self.assertFalse(self.can_begin_together(s, 0), 'not at the location: 2 + 2')

    def test_exerting_together_triggers_each_singers_exert_ability(self):
        belle = self.id['Belle - Exceptional Writer']  # cost 5: whenever this character exerts, next action costs 2 less
        s = self.scen(hands=[[self.pirates, self.song4], []], boards=[[belle, self.v1], []], ink=(4, 0))
        s = self.drain(self.sing_together(s, 0, [1, 2]))
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.song4]), 2)


if __name__ == '__main__':
    unittest.main()
