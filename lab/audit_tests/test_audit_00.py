"""Card-by-card rules audit, batch 00 (4*Town - Hottest Band of the Year .. Andy's Room - Home Base).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
rules is pinned. Known errors found by this audit (Andy's Room - Home Base's ANDY'S FAVORITE, Abby
Park - Over the Top accepted while already ready) are deliberately not pinned here. Andy's Room's is
fixed on main since lab 5417e69 (known issue A01; rules_tests/test_port_a01.py pins it).

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_00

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
BATCH = BATCHES / '00.txt'


class AuditBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, _ = engine_and_cards()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}

    # ---- fixtures -------------------------------------------------------------------------
    def c(self, label):
        return self.by[label]

    @property
    def geese(self):  # vanilla 2-cost 2/2, lore 2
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

    def play(self, s, label, **extra):
        hand = s.players[s.active].hand
        return self.step(s, lambda a: a['kind'] == 'play' and self.e.cards[hand[a['index']]]['label'] == label
                         and all(a.get(k) == v for k, v in extra.items()))

    def playable(self, s, label):
        hand = s.players[s.active].hand
        return [a for a in self.actions(s) if a['kind'] == 'play' and self.e.cards[hand[a['index']]]['label'] == label]

    def settle(self, s, pick=None):
        """Resolve everything pending, choosing with `pick` (default: the first option)."""
        for _ in range(60):
            if not (s.bag or s.pending or s.selection or s.singing):
                return s
            options = self.actions(s)
            s = self.e.step(s, pick(options) if pick else options[0])
        self.fail('did not settle')

    @staticmethod
    def accept(options):
        return next((a for a in options if not a.get('skip') and a.get('accept') is not False), options[0])

    @staticmethod
    def decline(options):
        return next((a for a in options if a.get('skip') or a.get('accept') is False), options[0])

    def labels(self, cards):
        return [self.e.cards[cid]['label'] for cid in cards]

    def uid_of(self, s, seat, label):
        return next(b.uid for b in s.players[seat].board if self.e.cards[b.card]['label'] == label)

    def board(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.e.cards[b.card]['label'] == label)


class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the engine catalog for every batch card."""

    def test_printed_cost_ink_type_stats_classifications_keywords_match_catalog(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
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
                    self.assertEqual(c['strength'], 0, 'locations have no strength (5.6.5.3)')
                self.assertEqual(sorted(c['classifications']), sorted(p['subtypes']))
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(c['keywords'], keywords)


class SongsAndActions(AuditBase):
    def test_a_pirates_life_each_opponent_loses_2_floor_0_and_you_gain_2(self):
        """Rule 1.11.1: a player can't have less than 0 lore."""
        s = self.scenario(hands=[[self.c("A Pirate's Life")], []], ink=(6, 0), lore=(5, 1))
        s = self.settle(self.play(s, "A Pirate's Life"))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (7, 0))

    def test_4town_star_performance_draws_when_one_of_the_sing_together_singers(self):
        """Rules 8.12.2, 8.12.3: singers pay Sing Together together; each one's 'sings a song' trigger fires."""
        town = self.c('4*Town - Hottest Band of the Year')
        s = self.scenario(hands=[[self.c("A Pirate's Life")], []], boards=[[town, self.abuelita], []], lore=(5, 1))
        s = self.step(s, lambda a: a['kind'] == 'begin_singing')
        s = self.step(s, lambda a: a['kind'] == 'choose_singer' and a['source'] == 1)
        s = self.step(s, lambda a: a['kind'] == 'choose_singer' and a['source'] == 2)
        s = self.step(s, lambda a: a['kind'] == 'finish_singing')
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 1, 'STAR PERFORMANCE drew a card')
        self.assertEqual((s.players[0].lore, s.players[1].lore), (7, 0))
        self.assertFalse(any(b.ready for b in s.players[0].board), 'both singers exerted')

    def test_4town_singing_a_song_without_sing_together_draws_nothing_extra(self):
        """8.12.3: the trigger needs the song sung with Sing Together; Akood et Emuti draws 1 on its own."""
        town = self.c('4*Town - Hottest Band of the Year')
        s = self.scenario(hands=[[self.c('Akood et Emuti')], []], boards=[[town], []])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'sing'))
        self.assertEqual(len(s.players[0].hand), 1, "only the song's own draw")

    def test_a_dark_age_no_more_top_card_to_inkwell_exerted_and_one_ink_drop(self):
        """Rules 1.13.1.2 and 4.3.2.4: an ink drop pays 1 toward a cost and stays until removed."""
        s = self.scenario(hands=[[self.c('A Dark Age No More'), self.c('Abu - Wise Sultan')], []],
                          decks=[[self.abuelita, self.geese, self.geese], [self.geese] * 3], ink=(3, 0))
        s = self.settle(self.play(s, 'A Dark Age No More'))
        p = s.players[0]
        self.assertEqual(len(p.inkwell), 4)
        self.assertEqual(self.labels([p.inkwell[-1]]), ['Abuelita - Loving Grandmother'])
        self.assertEqual((p.ready_ink, p.ink_drops), (0, 1), 'new ink is exerted; one drop')
        self.assertEqual([a.get('drops') for a in self.playable(s, 'Abu - Wise Sultan')], [1], 'the drop pays 1')
        s = self.step(s, lambda a: a['kind'] == 'end')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'end'))
        self.assertEqual((s.players[0].ink_drops, s.players[0].ready_ink), (1, 4), 'drop persists; ink readies')

    def test_a_dark_age_no_more_with_empty_deck_still_gives_the_drop(self):
        """Rule 6.1.2: each effect resolves as much as possible."""
        s = self.scenario(hands=[[self.c('A Dark Age No More')], []], decks=[[], [self.geese]], ink=(3, 0))
        s = self.settle(self.play(s, 'A Dark Age No More'))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ink_drops), (3, 1))

    def test_above_the_crowd_bottoms_chosen_opposing_character_with_3_strength_or_less(self):
        """6.1.3.1 limiter "with 3 ¤ or less" (current strength), 'opposing', and Ward 8.15.1."""
        agnarr, queen = self.c('Agnarr - King of Arendelle'), self.c('The Queen - Regal Monarch')
        s = self.scenario(hands=[[self.c('Above the Crowd')], []],
                          boards=[[self.geese], [self.geese, self.abuelita, self.callaghan, self.prince_ali, agnarr, queen]],
                          decks=[[self.geese], [self.callaghan]], ink=(5, 0))
        s = self.play(s, 'Above the Crowd')
        targets = sorted(self.e.cards[self.e.find(s, a['target'])[1].card]['label'] for a in self.actions(s))
        self.assertEqual(targets, ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother',
                                   'The Queen - Regal Monarch'],
                         'no own character, no 7-strength, no Ward, no Agnarr at 5 with a Queen')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abuelita - Loving Grandmother')))
        self.assertEqual(self.labels(s.players[1].deck), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother'])

    def test_above_the_crowd_with_no_legal_target_resolves_with_no_effect(self):
        """Rule 1.7.7: no legal choice, the effect resolves with no effect."""
        s = self.scenario(hands=[[self.c('Above the Crowd')], []], boards=[[], [self.callaghan, self.prince_ali]], ink=(5, 0))
        s = self.settle(self.play(s, 'Above the Crowd'))
        self.assertEqual(len(s.players[1].board), 2)

    def test_air_drop_deals_3_or_5_if_already_damaged(self):
        """Air Drop: 'If that character has damage, deal 5 damage instead' (checked as it resolves, 6.7.2.2)."""
        s = self.scenario(hands=[[self.c('Air Drop')], []], boards=[[self.geese], [self.callaghan, self.prince_ali]], ink=(4, 0))
        s = self.play(s, 'Air Drop')
        targets = {self.e.cards[self.e.find(s, a['target'])[1].card]['label'] for a in self.actions(s)}
        self.assertEqual(targets, {'Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot'},
                         'any character, but not an opposing Ward character (8.15.1)')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')))
        self.assertEqual(self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage, 3)
        s = self.scenario(hands=[[self.c('Air Drop')], []], boards=[[], [{'card': self.callaghan, 'dry': True, 'damage': 1}]], ink=(4, 0))
        s = self.settle(self.step(self.play(s, 'Air Drop'), lambda a: a.get('target') is not None))
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail Callaghan - Seasoned Test Pilot'], '1 + 5 >= 6 willpower')

    def test_akood_et_emuti_next_character_this_turn_costs_2_less_then_draw(self):
        """Rules 4.3.6 (next card of that type), 6.1.13.4 (this turn); items don't use it."""
        s = self.scenario(hands=[[self.c('Akood et Emuti'), self.abuelita, self.abuelita, self.c('Absorbing Bloom')], []],
                          decks=[[self.callaghan] * 4, [self.geese]], ink=(8, 0))
        s = self.settle(self.play(s, 'Akood et Emuti'))
        self.assertEqual(self.labels(s.players[0].hand)[-1], 'Abigail Callaghan - Seasoned Test Pilot', 'drew a card')
        s = self.play(s, 'Absorbing Bloom')
        self.assertEqual(s.players[0].ready_ink, 3, 'item pays full 2')
        s = self.play(s, 'Abuelita - Loving Grandmother')
        self.assertEqual(s.players[0].ready_ink, 2, 'first character pays 3 - 2')
        self.assertEqual(self.playable(s, 'Abuelita - Loving Grandmother'), [], 'second character pays full 3')

    def test_akood_et_emuti_discount_ends_with_the_turn(self):
        s = self.scenario(hands=[[self.c('Akood et Emuti'), self.abuelita], []], ink=(4, 0))
        s = self.settle(self.play(s, 'Akood et Emuti'))
        s = self.step(s, lambda a: a['kind'] == 'end')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'end'))
        s = self.play(s, 'Abuelita - Loving Grandmother')
        self.assertEqual(s.players[0].ready_ink, 1, 'pays the full 3 next turn')


class AbbyPark(AuditBase):
    def run_intense_fan(self, deck, pick):
        s = self.scenario(hands=[[self.c('Abby Park - Intense Fan')], []], decks=[deck, [self.geese]], ink=(4, 0))
        return self.settle(self.play(s, 'Abby Park - Intense Fan'), pick)

    def test_intense_fan_may_take_a_singer_character_or_song(self):
        alan, song = self.c('Alan-a-Dale - Loyal Bard'), self.c('Akood et Emuti')
        take = lambda options: next((a for a in options if a['kind'] == 'vm_reveal_take'), options[0])
        for top in (alan, song):
            s = self.run_intense_fan([top, self.geese], take)
            self.assertEqual(s.players[0].hand, [top])
            self.assertEqual(self.labels(s.players[0].deck), ['Abigail & Amelia - Gossiping Geese'])

    def test_intense_fan_otherwise_puts_the_card_on_the_bottom(self):
        """'Otherwise, put it on the bottom of your deck': a non-Singer character or a non-song action."""
        for top in (self.callaghan, self.c('Air Drop')):
            s = self.run_intense_fan([top, self.geese, self.abuelita], lambda options: options[0])
            self.assertEqual(s.players[0].hand, [])
            self.assertEqual(s.players[0].deck[-1], top)

    def test_intense_fan_with_empty_deck_does_nothing(self):
        s = self.run_intense_fan([], lambda options: options[0])
        self.assertEqual((s.players[0].hand, s.players[0].deck), ([], []))

    def over_the_top(self, ready=False):
        return self.scenario(hands=[[self.c('Akood et Emuti'), self.c('Akood et Emuti')], []],
                             boards=[[{'card': self.c('Abby Park - Over the Top'), 'ready': ready, 'dry': True}],
                                     [{'card': self.geese, 'ready': False, 'dry': True}]],
                             decks=[[self.geese] * 6, [self.geese]], ink=(6, 0))

    def test_over_the_top_readies_her_and_then_she_cannot_quest_or_challenge(self):
        """6.1.5.1 '[A]. If you do, [B]'."""
        s = self.settle(self.play(self.over_the_top(), 'Akood et Emuti'), self.accept)
        abby = s.players[0].board[0]
        self.assertTrue(abby.ready)
        self.assertEqual([a['kind'] for a in self.actions(s) if a.get('source') == abby.uid], ['sing'])

    def test_over_the_top_once_per_turn_second_song_resolves_with_no_effect(self):
        """6.1.13.2: the second trigger checks whether the ability already fully resolved this turn."""
        s = self.settle(self.play(self.over_the_top(), 'Akood et Emuti'), self.accept)
        s.players[0].board[0].ready = False  # exert her again (e.g. she sang)
        s = self.settle(self.play(s, 'Akood et Emuti'), self.accept)
        self.assertFalse(s.players[0].board[0].ready)

    def test_over_the_top_declined_may_does_not_use_up_the_once(self):
        """6.1.4 a declined 'may' resolves with no effect, 6.1.1 not fully resolved, 6.1.13.2 (fix B1)."""
        s = self.settle(self.play(self.over_the_top(), 'Akood et Emuti'), self.decline)
        self.assertFalse(s.players[0].board[0].ready)
        s = self.settle(self.play(s, 'Akood et Emuti'), self.accept)
        self.assertTrue(s.players[0].board[0].ready)

    def test_over_the_top_singing_a_song_is_playing_it(self):
        """5.4.4.2 / 1.5.5.1: singing is playing the song for an alternate cost."""
        s = self.scenario(hands=[[self.c('Akood et Emuti')], []],
                          boards=[[{'card': self.c('Abby Park - Over the Top'), 'ready': False, 'dry': True},
                                   self.c('Alan-a-Dale - Loyal Bard')], []])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'sing'), self.accept)
        self.assertTrue(s.players[0].board[0].ready)


class ItemsAndActivations(AuditBase):
    def test_absorbing_bloom_draws_only_if_a_character_was_banished_in_a_challenge_this_turn(self):
        """6.1.16.2 'If [Condition], [Effect]'; an item's ability is usable the turn it's played (6.3.1.2)."""
        bloom = self.c('Absorbing Bloom')
        s = self.scenario(boards=[[bloom], []], ink=(1, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual((s.players[0].hand, s.players[0].ready_ink, s.players[0].board[0].ready), ([], 0, False),
                         'costs paid, condition false: no draw')
        s = self.scenario(boards=[[bloom, self.geese], [{'card': self.callaghan, 'ready': False, 'dry': True}]], ink=(1, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(self.labels(s.players[0].discard), ['Abigail & Amelia - Gossiping Geese'])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual(len(s.players[0].hand), 1, 'my own character banished in a challenge counts ("a character")')

    def test_absorbing_bloom_cannot_activate_without_the_ink(self):
        """1.5.3 and 4.4.3.4: a cost must be paid in full."""
        s = self.scenario(boards=[[self.c('Absorbing Bloom')], []], ink=(0, 0))
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [])

    def test_akela_ink_ability_usable_the_turn_played_and_lasts_this_turn(self):
        """6.3.1.1: no ⟳ in the cost, so usable while drying; 1.5.3 ink in full; 6.1.13.4 this turn."""
        s = self.scenario(hands=[[self.c('Akela - Forest Runner')], []], ink=(5, 0))
        s = self.play(s, 'Akela - Forest Runner')
        for _ in range(2):
            s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        akela = s.players[0].board[0]
        self.assertEqual(self.e.stat(akela, 'strength', s), 4)
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [], 'no ink left')
        s = self.step(s, lambda a: a['kind'] == 'end')
        self.assertEqual(self.e.stat(s.players[0].board[0], 'strength', s), 2)

    def test_amazus_inkcaster_look_at_4_take_a_location_rest_on_bottom(self):
        """6.1.14.1: the revealed card comes from the 4 looked at; the rest go to the bottom in any order."""
        agrabah, andy = self.c('Agrabah - Marketplace'), self.c("Andy's Room - Home Base")
        deck = [self.geese, agrabah, self.abuelita, andy, self.callaghan]
        s = self.scenario(boards=[[self.c("Amazu's Inkcaster")], []], decks=[deck, [self.geese]], ink=(1, 0))
        s = self.step(s, lambda a: a['kind'] == 'activate')
        s = self.step(s, lambda a: True)
        takes = [a for a in self.actions(s) if a['kind'] == 'vm_look_take']
        self.assertEqual([a['index'] for a in takes], [1, 3], 'only the two locations (Agrabah, Andy\'s Room)')
        s = self.settle(self.step(s, lambda a: a == takes[0]))
        self.assertEqual(s.players[0].hand, [agrabah])
        self.assertEqual(s.players[0].deck[0], self.callaghan, 'the 5th card is now on top')
        self.assertEqual(sorted(self.labels(s.players[0].deck[1:])),
                         sorted(['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother', "Andy's Room - Home Base"]))
        self.assertEqual((s.players[0].ready_ink, s.players[0].board[0].ready), (0, False))

    def test_ancestral_guitar_draws_on_play(self):
        s = self.scenario(hands=[[self.c('Ancestral Guitar')], []], decks=[[self.callaghan], [self.geese]], ink=(2, 0))
        s = self.settle(self.play(s, 'Ancestral Guitar'))
        self.assertEqual(s.players[0].hand, [self.callaghan])

    def test_ancestral_guitar_grants_singer_and_plus2_combining_with_singer(self):
        """8.11.3: '+N cost to sing songs' combines with Singer N (Singer 4 -> 6); a cost-2 character sings as 4."""
        alan, pete = self.c('Alan-a-Dale - Loyal Bard'), self.c('P.J. Pete - Devoted Fan')
        s = self.scenario(hands=[[self.c('Above the Crowd')], []],
                          boards=[[self.c('Ancestral Guitar'), alan, self.geese, pete], [self.prince_ali]], ink=(2, 0))
        s = self.step(s, lambda a: a['kind'] == 'activate')
        target_uids = {a['target'] for a in self.actions(s)}
        self.assertNotIn(self.uid_of(s, 1, 'Aladdin - Prince Ali'), target_uids, 'Ward')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Alan-a-Dale - Loyal Bard')))
        self.assertEqual(self.e.singing_value(s, self.board(s, 0, 'Alan-a-Dale - Loyal Bard')), 6)
        self.assertTrue(any(a['kind'] == 'sing' and a['source'] == self.uid_of(s, 0, 'Alan-a-Dale - Loyal Bard')
                            for a in self.actions(s)), 'Alan can now sing the cost-5 song')
        s2 = self.scenario(boards=[[self.c('Ancestral Guitar'), self.geese, pete], []], ink=(1, 0))
        self.assertEqual(self.e.stat(self.board(s2, 0, 'P.J. Pete - Devoted Fan'), 'lore', s2), 2)
        s2 = self.step(s2, lambda a: a['kind'] == 'activate')
        s2 = self.settle(self.step(s2, lambda a: a.get('target') == self.uid_of(s2, 0, 'Abigail & Amelia - Gossiping Geese')))
        geese = self.board(s2, 0, 'Abigail & Amelia - Gossiping Geese')
        self.assertIn('Singer', self.e.keywords(s2, geese), 'gains Singer')
        self.assertEqual(self.e.singing_value(s2, geese), 4)
        self.assertEqual(self.e.stat(self.board(s2, 0, 'P.J. Pete - Devoted Fan'), 'lore', s2), 3,
                         "the granted Singer counts as 'a character with Singer'")
        s2 = self.step(s2, lambda a: a['kind'] == 'end')
        self.assertEqual(self.e.singing_value(s2, self.board(s2, 0, 'Abigail & Amelia - Gossiping Geese')), 2, 'this turn only')


class CharacterAbilities(AuditBase):
    def test_abu_wise_sultan_quest_gains_lore_then_banishes_him(self):
        """4.5.1.4 lore is gained, then the 'When this character quests' trigger resolves (4.5.2)."""
        s = self.scenario(boards=[[self.c('Abu - Wise Sultan')], []], lore=(3, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest'))
        self.assertEqual(s.players[0].lore, 5)
        self.assertEqual(self.labels(s.players[0].discard), ['Abu - Wise Sultan'])

    def test_agnarr_gets_plus2_strength_only_while_you_have_a_queen(self):
        """6.1.13.5 'While'; 'you have' = your own Queen."""
        agnarr, queen = self.c('Agnarr - King of Arendelle'), self.c('The Queen - Regal Monarch')
        for boards, strength in (([[agnarr, queen], []], 5), ([[agnarr], []], 3), ([[agnarr], [queen]], 3)):
            s = self.scenario(boards=boards)
            self.assertEqual(self.e.stat(self.board(s, 0, 'Agnarr - King of Arendelle'), 'strength', s), strength)

    def test_aladdin_and_genie_bottom_cards_then_draw_that_many_plus_1(self):
        """6.1.5.1 '[A]. If you do, [B]' with the player ordering the bottom cards."""
        pals = self.c('Aladdin & Genie - Mischievous Pals')
        s = self.scenario(hands=[[pals, self.geese, self.abuelita], []], decks=[[self.callaghan] * 5, [self.geese]], ink=(5, 0))
        s = self.play(s, 'Aladdin & Genie - Mischievous Pals')
        s = self.step(s, lambda a: not a.get('skip'))
        s = self.step(s, lambda a: a['kind'] == 'vm_zone_bottom' and a['index'] == 1)  # Abuelita first
        s = self.step(s, lambda a: a['kind'] == 'vm_zone_bottom')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_zone_finish'))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot'] * 3)
        self.assertEqual(self.labels(s.players[0].deck[-2:]), ['Abuelita - Loving Grandmother', 'Abigail & Amelia - Gossiping Geese'])

    def test_aladdin_and_genie_declined_draws_nothing(self):
        s = self.scenario(hands=[[self.c('Aladdin & Genie - Mischievous Pals'), self.geese], []], ink=(5, 0))
        s = self.settle(self.play(s, 'Aladdin & Genie - Mischievous Pals'), self.decline)
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese'])

    def test_aladdin_and_genie_shifts_onto_a_character_named_aladdin(self):
        """8.10 Shift 3 onto 'one of your characters named Aladdin or Genie'."""
        s = self.scenario(hands=[[self.c('Aladdin & Genie - Mischievous Pals')], []], boards=[[self.prince_ali], []], ink=(3, 0))
        self.assertEqual([a['kind'] for a in self.actions(s) if a['kind'] in ('play', 'shift')], ['shift'])

    def test_aladdin_barreling_through_reckless_characters_gain_exert_for_lore_while_card_under(self):
        """6.1.13.5 'While there's a card under this character'; 6.3.1.1 ⟳ needs a dry character."""
        aladdin = self.c('Aladdin - Barreling Through')
        s = self.scenario(boards=[[aladdin, self.geese], []], ink=(1, 0))
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [])
        s = self.step(s, lambda a: a['kind'] == 'boost')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual((s.players[0].lore, s.players[0].board[0].ready), (1, False))
        s = self.scenario(boards=[[{'card': aladdin, 'dry': True, 'under': [{'card': self.geese}]}, aladdin, self.geese], []])
        self.assertEqual(sorted(a['source'] for a in self.actions(s) if a['kind'] == 'activate'), [1, 2],
                         'every Reckless character of yours, not the non-Reckless Geese')
        s = self.scenario(boards=[[{'card': aladdin, 'dry': False, 'under': [{'card': self.geese}]}], []])
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [], 'drying')

    def test_aladdin_created_by_the_vine_floodborn_quest_may_draw_then_discard(self):
        """'one of your Floodborn characters' (himself included); 6.1.4 'may' covers the whole sentence."""
        vine, li_shang = self.c('Aladdin - Created by the Vine'), self.c('Li Shang - Valiant Leader')
        s = self.scenario(hands=[[self.abuelita], []], boards=[[vine, li_shang, self.geese], []],
                          decks=[[self.callaghan] * 3, [self.geese]])
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 3)
        self.assertEqual(s.bag, [], 'non-Floodborn quest: no trigger')
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 2)
        s = self.step(s, lambda a: not a.get('skip'))
        s = self.step(s, lambda a: a['kind'] == 'discard_choice' and a['indices'] == [0])
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(s.players[0].discard), ['Abuelita - Loving Grandmother'])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1), self.decline)
        self.assertEqual((len(s.players[0].hand), len(s.players[0].deck)), (1, 2), 'declined: no draw, no discard')

    def doing_his_part(self, ink, items):
        s = self.scenario(hands=[[self.c('Aladdin - Doing His Part')], []], boards=items, ink=(ink, 0))
        s = self.play(s, 'Aladdin - Doing His Part')
        return self.step(s, lambda a: a['kind'] == 'resolve')

    def test_aladdin_doing_his_part_pays_1_to_banish_chosen_item_of_either_player(self):
        bloom, inkcaster = self.c('Absorbing Bloom'), self.c("Amazu's Inkcaster")
        s = self.doing_his_part(3, [[bloom], [inkcaster]])
        s = self.step(s, lambda a: a == {'kind': 'vm_pay', 'accept': True})
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2])
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual((s.players[0].ready_ink, self.labels(s.players[1].discard)), (0, ["Amazu's Inkcaster"]))

    def test_aladdin_doing_his_part_unpayable_is_a_decline(self):
        """6.1.4.1 and 1.5.3: the payment can't be made in full, so only 'decline' is offered."""
        s = self.doing_his_part(2, [[], [self.c('Absorbing Bloom')]])
        self.assertEqual(self.actions(s), [{'kind': 'vm_pay', 'accept': False}])

    def test_aladdin_doing_his_part_declined_pays_nothing(self):
        s = self.settle(self.doing_his_part(3, [[], [self.c('Absorbing Bloom')]]), self.decline)
        self.assertEqual((s.players[0].ready_ink, len(s.players[1].board)), (1, 1))

    def test_aladdin_doing_his_part_payment_with_no_item_resolves_with_no_effect(self):
        """6.7.3.1 the ink cost is paid first; 1.7.7 then no legal choice: no effect, payment stands."""
        s = self.doing_his_part(3, [[], []])
        s = self.settle(self.step(s, lambda a: a == {'kind': 'vm_pay', 'accept': True}))
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_aladdin_on_the_edge_gains_evasive_until_start_of_your_next_turn(self):
        """6.1.13.3 'until': through the opponent's turn, gone at the start of yours; only your actions."""
        edge = self.c('Aladdin - On the Edge of Adventure')
        s = self.scenario(hands=[[self.c('Air Drop'), self.c('Absorbing Bloom')], []], boards=[[edge], [self.geese]], ink=(9, 0))
        s = self.play(s, 'Absorbing Bloom')
        self.assertEqual(s.bag, [], 'an item is not an action')
        s = self.settle(self.step(self.play(s, 'Air Drop'), lambda a: a.get('target') == 2))
        self.assertIn('Evasive', self.e.keywords(s, s.players[0].board[0]))
        s = self.step(s, lambda a: a['kind'] == 'end')
        self.assertIn('Evasive', self.e.keywords(s, s.players[0].board[0]))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'end'))
        self.assertNotIn('Evasive', self.e.keywords(s, s.players[0].board[0]))
        s = self.scenario(hands=[[], [self.c('Air Drop')]], boards=[[edge], [self.geese]], ink=(0, 4))
        s.active = 1
        s = self.settle(self.step(self.play(s, 'Air Drop'), lambda a: a.get('target') == 2))
        self.assertNotIn('Evasive', self.e.keywords(s, s.players[0].board[0]), "opponent's action")

    def test_alice_accidentally_adrift_item_goes_to_its_players_inkwell_exerted(self):
        s = self.scenario(hands=[[self.c('Alice - Accidentally Adrift')], []],
                          boards=[[self.c('Absorbing Bloom')], [self.c("Amazu's Inkcaster")]], ink=(4, 0))
        s = self.play(s, 'Alice - Accidentally Adrift')
        self.assertEqual(sorted(a.get('target', 'skip') for a in self.actions(s) if not a.get('skip')), [1, 2])
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), "'may'")
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual(self.labels(s.players[1].inkwell), ["Amazu's Inkcaster"])
        self.assertEqual((s.players[1].ready_ink, s.players[1].board), (0, []))

    def test_alice_accidentally_adrift_quest_gives_chosen_opposing_minus_2_this_turn(self):
        s = self.scenario(boards=[[self.c('Alice - Accidentally Adrift')], [self.callaghan, self.prince_ali]])
        s = self.step(s, lambda a: a['kind'] == 'quest')
        self.assertEqual([a.get('target') for a in self.actions(s)], [2], 'opposing, not Ward')
        s = self.settle(s)
        self.assertEqual(self.e.stat(s.players[1].board[0], 'strength', s), 5)
        s = self.step(s, lambda a: a['kind'] == 'end')
        self.assertEqual(self.e.stat(s.players[1].board[0], 'strength', s), 7)

    def test_alice_growing_girl_other_characters_gain_support_and_10_strength_gives_plus4_lore(self):
        """6.1.6 'other' excludes herself; 6.1.13.5 'While this character has 10 ¤ or more'."""
        s = self.scenario(boards=[[self.c('Alice - Growing Girl'), self.geese, self.callaghan], [self.geese]])
        alice, geese, callaghan = s.players[0].board
        self.assertNotIn('Support', self.e.keywords(s, alice))
        self.assertIn('Support', self.e.keywords(s, geese))
        self.assertNotIn('Support', self.e.keywords(s, s.players[1].board[0]), "only your characters")
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == callaghan.uid),
                        lambda o: next(a for a in o if a.get('target') == 1))
        self.assertEqual(self.e.stat(s.players[0].board[0], 'lore', s), 1, '8 strength')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == geese.uid),
                        lambda o: next(a for a in o if a.get('target') == 1))
        self.assertEqual((self.e.stat(s.players[0].board[0], 'strength', s), self.e.stat(s.players[0].board[0], 'lore', s)), (10, 5))

    def test_alice_well_read_whisper_quest_puts_all_cards_from_under_her_into_hand(self):
        s = self.scenario(boards=[[{'card': self.c('Alice - Well-Read Whisper'), 'dry': True,
                                    'under': [{'card': self.callaghan}, {'card': self.abuelita}]}], []])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest'))
        self.assertEqual(sorted(self.labels(s.players[0].hand)), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother'])
        self.assertEqual((s.players[0].board[0].under, s.players[0].lore), ([], 1))

    def test_alien_true_believer_gets_plus1_strength_per_other_toy_you_have(self):
        """6.1.8 'for each' in a static is counted continuously; 'other' and 'you have'."""
        alien, woody, buzz = self.c('Alien - True Believer'), self.c('Woody - Waiting for a Friend'), self.c('Buzz Lightyear - Space Ranger')
        s = self.scenario(boards=[[alien, alien, woody, self.geese], [buzz]])
        self.assertEqual([self.e.stat(b, 'strength', s) for b in s.players[0].board[:2]], [3, 3])

    def test_alien_true_believer_banished_on_your_turn_returns_another_alien(self):
        """6.1.6 'another' excludes the banished card itself; 6.1.13.1 'During your turn'."""
        alien = self.c('Alien - True Believer')
        defender = [{'card': self.callaghan, 'ready': False, 'dry': True}]
        s = self.scenario(boards=[[alien], defender], discards=[[alien, self.geese], []])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(self.labels(s.players[0].hand), ['Alien - True Believer'])
        self.assertEqual(sorted(self.labels(s.players[0].discard)), ['Abigail & Amelia - Gossiping Geese', 'Alien - True Believer'])
        s = self.scenario(boards=[[alien], defender], discards=[[self.geese], []])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(s.players[0].hand, [], 'only itself: nothing to return')

    def test_alien_true_believer_banished_on_opponents_turn_does_nothing(self):
        alien = self.c('Alien - True Believer')
        s = self.scenario(hands=[[], [self.c('Air Drop')]], boards=[[alien], []], ink=(0, 4), discards=[[alien], []])
        s.active = 1
        s = self.settle(self.step(self.play(s, 'Air Drop'), lambda a: a.get('target') == 1))
        self.assertEqual((s.players[0].hand, len(s.players[0].discard)), ([], 2))

    def test_alma_heart_of_the_family_moves_up_to_1_damage_to_chosen_opposing_character(self):
        """6.1.3 'up to' includes 0; 1.9.2.4 move; Ward (8.15.1) excludes the opposing Ward character."""
        s = self.scenario(boards=[[self.c('Alma Madrigal - Heart of the Family'), {'card': self.callaghan, 'damage': 2, 'dry': True}],
                                  [self.abuelita, self.prince_ali]])
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1)
        self.assertEqual({a['to_target'] for a in self.actions(s)}, {3})
        self.assertEqual(max(a['amount'] for a in self.actions(s)), 1)
        s = self.settle(self.step(s, lambda a: a.get('target') == 2 and a.get('amount') == 1))
        self.assertEqual((s.players[0].board[1].damage, s.players[1].board[0].damage), (1, 1))

    def keeper(self, active, heal_target_seat, amount, boards):
        s = self.scenario(hands=[[self.c('Heal What Has Been Hurt')] if active == 0 else [],
                                 [self.c('Heal What Has Been Hurt')] if active == 1 else []], boards=boards, ink=(3, 3))
        s.active = active
        s = self.play(s, 'Heal What Has Been Hurt')
        target = next(b.uid for b in s.players[heal_target_seat].board if b.damage)
        return self.step(s, lambda a: a.get('target') == target and a.get('amount') == amount)

    def test_alma_keeper_of_the_flame_you_remove_damage_from_your_character_may_exert_opposing(self):
        keeper = self.c('Alma Madrigal - Keeper of the Flame')
        s = self.keeper(0, 0, 2, [[keeper, {'card': self.callaghan, 'damage': 2, 'dry': True}], [self.abuelita, self.prince_ali]])
        self.assertEqual(len(s.bag), 1)
        self.assertEqual([a.get('target') for a in self.actions(s) if not a.get('skip')], [3], 'not the Ward character')
        s = self.settle(s, self.accept)
        self.assertEqual([b.ready for b in s.players[1].board], [False, True])

    def test_alma_keeper_of_the_flame_no_trigger_for_opposing_character_opponent_or_zero(self):
        keeper = self.c('Alma Madrigal - Keeper of the Flame')
        damaged = lambda card: {'card': card, 'damage': 2, 'dry': True}
        cases = {'my heal on an opposing character': (0, 1, 2, [[keeper], [damaged(self.abuelita)]]),
                 'opponent removes damage from my character': (1, 0, 2, [[keeper, damaged(self.callaghan)], [self.abuelita]]),
                 'removing 0 damage': (0, 0, 0, [[keeper, damaged(self.callaghan)], [self.abuelita]])}
        for name, args in cases.items():
            with self.subTest(name):
                self.assertEqual(self.keeper(*args).bag, [])

    def test_alma_keeper_of_the_flame_moved_damage_is_removed_damage(self):
        """1.9.2.4: moving damage removes it from the first character."""
        s = self.scenario(boards=[[self.c('Alma Madrigal - Heart of the Family'), self.c('Alma Madrigal - Keeper of the Flame'),
                                   {'card': self.callaghan, 'damage': 2, 'dry': True}], [self.abuelita]])
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1)
        s = self.step(s, lambda a: a.get('target') == 3 and a.get('amount') == 1)
        self.assertEqual(len(s.bag), 1)

    def test_alma_leading_the_way_needs_another_madrigal_of_yours(self):
        """6.2.4 the 'if' is checked on resolution; 6.1.6 'another'."""
        leading, agustin = self.c('Alma Madrigal - Leading the Way'), self.c('Agustin Madrigal - Exceptionally Kind')
        for mine, theirs, exerted in (([agustin], [self.abuelita], True), ([leading], [self.abuelita], True),
                                      ([self.geese], [self.abuelita], False), ([self.geese], [agustin], False)):
            with self.subTest(mine=self.labels(mine), theirs=self.labels(theirs)):
                s = self.scenario(hands=[[leading], []], boards=[mine, theirs], ink=(2, 0))
                s = self.settle(self.play(s, 'Alma Madrigal - Leading the Way'), self.accept)
                self.assertEqual(not s.players[1].board[0].ready, exerted)

    def test_alpha_pack_leader_your_item_gives_chosen_character_plus1_and_resist_1_this_turn(self):
        """8.8 Resist: Air Drop's 3 becomes 2, enough to banish a 2-willpower character."""
        s = self.scenario(hands=[[self.c('Absorbing Bloom'), self.c('Air Drop')], []],
                          boards=[[self.c('Alpha - Pack Leader'), self.geese], [self.abuelita, self.prince_ali]], ink=(9, 0))
        s = self.play(s, 'Absorbing Bloom')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 3], 'any character but an opposing Ward one')
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        abuelita = s.players[1].board[0]
        self.assertEqual((self.e.stat(abuelita, 'strength', s), self.e.keywords(s, abuelita).get('Resist')), (4, 1))
        s = self.settle(self.step(self.play(s, 'Air Drop'), lambda a: a.get('target') == 3))
        self.assertEqual(s.players[1].board[0].damage, 2)
        s = self.step(s, lambda a: a['kind'] == 'end')
        self.assertEqual(self.e.keywords(s, s.players[1].board[0]).get('Resist'), None)
        s = self.scenario(hands=[[], [self.c('Absorbing Bloom')]], boards=[[self.c('Alpha - Pack Leader')], []], ink=(0, 2))
        s.active = 1
        self.assertEqual(self.play(s, 'Absorbing Bloom').bag, [], "an opponent's item")


if __name__ == '__main__':
    unittest.main()
