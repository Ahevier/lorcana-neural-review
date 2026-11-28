"""Card-by-card rules audit, batch 09 (Ellie Fredricksen - Loving Wife .. Flintheart Glomgold - Scheming Billionaire).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
rules is pinned. Errors this audit found are described in data/audit-notes/09.json and deliberately not
pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_09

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
BATCH = BATCHES / '09.txt'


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

    def target_labels(self, s):
        """Labels of the permanents offered as targets by the current choice."""
        out = []
        for a in self.actions(s):
            if a.get('target') is not None:
                _, b = self.e.find(s, a['target'])
                out.append(self.e.cards[b.card]['label'])
        return sorted(out)

    def end_turn(self, s):
        s = self.step(s, lambda a: a['kind'] == 'end')
        return self.settle(s)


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
                self.assertEqual(sorted(c['classifications']), sorted(p['subtypes']))
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(c['keywords'], keywords)



class ElsaCards(AuditBase):
    def test_ellie_fredricksen_adventurous_heart_1_lore_per_location_you_play(self):
        """'Whenever you play a location' (6.2.1, each copy triggers): not characters, not an opponent's location."""
        ellie, club = self.c('Ellie Fredricksen - Loving Wife'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(hands=[[club, self.geese], []], boards=[[ellie, ellie], []], ink=(6, 0))
        s = self.settle(self.play(s, "Fat Cat's Club - Seedy Headquarters"))
        self.assertEqual(s.players[0].lore, 2, 'two copies, 1 lore each')
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(s.players[0].lore, 2, 'a character is not a location')
        s = self.scenario(hands=[[], [club]], boards=[[ellie], []], ink=(0, 3))
        s.active = 1
        s = self.settle(self.play(s, "Fat Cat's Club - Seedy Headquarters"))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (0, 0), "the opponent's location is not 'you play'")

    def test_elsa_concerned_sister_next_location_this_turn_costs_2_less(self):
        """Rules 4.3.6 (the next card of that type) and 6.1.13.4 (this turn)."""
        elsa, club = self.c('Elsa - Concerned Sister'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(hands=[[elsa, self.c('Absorbing Bloom'), club, club], []], ink=(11, 0))
        s = self.settle(self.play(s, 'Elsa - Concerned Sister'))
        s = self.play(s, 'Absorbing Bloom')
        self.assertEqual(s.players[0].ready_ink, 6, 'an item pays its full 2')
        s = self.play(s, "Fat Cat's Club - Seedy Headquarters")
        self.assertEqual(s.players[0].ready_ink, 5, 'first location: 3 - 2')
        s = self.play(s, "Fat Cat's Club - Seedy Headquarters")
        self.assertEqual(s.players[0].ready_ink, 2, 'second location: full 3')

    def test_elsa_concerned_sister_discount_ends_with_the_turn_and_two_copies_stack(self):
        elsa, club = self.c('Elsa - Concerned Sister'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(hands=[[elsa, club], []], ink=(3, 0))
        s = self.settle(self.play(s, 'Elsa - Concerned Sister'))
        s = self.end_turn(self.end_turn(s))
        s = self.play(s, "Fat Cat's Club - Seedy Headquarters")
        self.assertEqual(s.players[0].ready_ink, 0, 'full 3 on the next turn')
        s = self.scenario(hands=[[elsa, elsa, club], []], ink=(7, 0))
        s = self.settle(self.play(s, 'Elsa - Concerned Sister'))
        s = self.settle(self.play(s, 'Elsa - Concerned Sister'))
        s = self.play(s, "Fat Cat's Club - Seedy Headquarters")
        self.assertEqual(s.players[0].ready_ink, 1, 'both "next location" reductions apply to it: cost 0')

    def test_elsa_exploring_the_unknown_closer_look_may_draw(self):
        """6.1.4 'may'; an empty deck just draws nothing (1.8.1.2 is checked when the turn ends)."""
        eu = self.c('Elsa - Exploring the Unknown')
        for pick, hand in ((self.accept, 1), (self.decline, 0)):
            s = self.scenario(hands=[[eu], []], decks=[[self.abuelita, self.geese], [self.geese]], ink=(3, 0))
            s = self.settle(self.play(s, 'Elsa - Exploring the Unknown'), pick)
            self.assertEqual(len(s.players[0].hand), hand)
        s = self.scenario(hands=[[eu], []], decks=[[], [self.geese]], ink=(3, 0))
        s = self.settle(self.play(s, 'Elsa - Exploring the Unknown'), self.accept)
        self.assertEqual((s.players[0].hand, s.winner), ([], None))

    def test_elsa_gloves_off_challenger_3_only_while_challenging(self):
        """8.5.1 Challenger +3 while challenging; 8.5.2 not while being challenged."""
        go = self.c('Elsa - Gloves Off')
        s = self.scenario(boards=[[go], [{'card': self.callaghan, 'ready': False, 'dry': True}]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', self.labels(s.players[1].discard), '3 + 3 = 6 >= 6')
        s = self.scenario(boards=[[self.callaghan], [{'card': go, 'ready': False, 'dry': True}]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(s.players[0].board[0].damage, 3)

    def test_elsa_ice_artisan_endless_winter_on_shift_and_on_each_location_you_play(self):
        """6.2.6: two trigger conditions; 'with 3 ¤ or less' (6.1.3.1) and Ward (8.15.1)."""
        ia, sq, club = self.c('Elsa - Ice Artisan'), self.c('Elsa - Snow Queen'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(hands=[[ia, club], []],
                          boards=[[sq], [self.abuelita, self.callaghan, self.prince_ali, {'card': self.geese, 'ready': False, 'dry': True}]],
                          ink=(7, 0))
        s = self.step(s, lambda a: a['kind'] == 'shift')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'],
                         'any character with 3 or less (exerted too), not 7-strength, not opposing Ward, not Elsa (5)')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), 'may')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abuelita - Loving Grandmother')))
        self.assertFalse(self.board(s, 1, 'Abuelita - Loving Grandmother').ready)
        s = self.play(s, "Fat Cat's Club - Seedy Headquarters")
        self.assertEqual(len(s.bag), 1, 'playing a location triggers it again')

    def test_elsa_ice_artisan_opponents_location_does_not_trigger(self):
        ia, club = self.c('Elsa - Ice Artisan'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(hands=[[], [club]], boards=[[ia], [self.geese]], ink=(0, 3))
        s.active = 1
        s = self.play(s, "Fat Cat's Club - Seedy Headquarters")
        self.assertEqual(s.bag, [])

    def test_elsa_ice_artisan_distant_call_plus_3_lore_while_at_a_location(self):
        """6.1.13.5 While."""
        ia, club = self.c('Elsa - Ice Artisan'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(boards=[[ia, club], []], ink=(1, 0))
        self.assertEqual(self.e.stat(s.players[0].board[0], 'lore', s), 1)
        s = self.step(s, lambda a: a['kind'] == 'move')
        self.assertEqual(self.e.stat(self.board(s, 0, 'Elsa - Ice Artisan'), 'lore', s), 4)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest'))
        self.assertEqual(s.players[0].lore, 4)

    def test_elsa_snow_queen_freeze_exerts_chosen_opposing_character(self):
        """6.3.1.1 and 1.7.5: a ⟳ ability needs a dry, ready character; 8.15.1 Ward; an exerted target is legal."""
        sq = self.c('Elsa - Snow Queen')
        s = self.scenario(boards=[[sq, self.geese], [self.abuelita, {'card': self.callaghan, 'ready': False, 'dry': True}, self.prince_ali]])
        s = self.step(s, lambda a: a['kind'] == 'activate')
        self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abuelita - Loving Grandmother')))
        self.assertEqual((self.board(s, 1, 'Abuelita - Loving Grandmother').ready, s.players[0].board[0].ready), (False, False))
        for spec in ({'card': sq, 'dry': False}, {'card': sq, 'dry': True, 'ready': False}):
            s = self.scenario(boards=[[spec], [self.abuelita]])
            self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [], 'drying or exerted: no FREEZE')

    def test_elsa_snow_queen_freeze_with_no_target_resolves_with_no_effect(self):
        """1.7.7: no legal choice; the ⟳ cost is still paid."""
        s = self.scenario(boards=[[self.c('Elsa - Snow Queen')], [self.prince_ali]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual((s.players[0].board[0].ready, s.players[1].board[0].ready), (False, True))

    def test_elsa_spirit_of_winter_deep_freeze_up_to_2_and_no_ready_at_their_next_turn(self):
        """6.1.3 'up to'; 8.15.1 Ward; 'their next turn' is the chosen characters' player's next turn."""
        sw, sq = self.c('Elsa - Spirit of Winter'), self.c('Elsa - Snow Queen')
        s = self.scenario(hands=[[sw], []],
                          boards=[[sq, self.geese], [self.abuelita, {'card': self.callaghan, 'ready': False, 'dry': True}, self.prince_ali]],
                          ink=(6, 0))
        s = self.step(s, lambda a: a['kind'] == 'shift')
        s = self.step(s, lambda a: True)
        self.assertIn({'kind': 'vm_choose_finish'}, self.actions(s), 'choosing 0 is legal')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot',
                                                 'Abuelita - Loving Grandmother', 'Elsa - Spirit of Winter'],
                         'any character, herself and already exerted ones included; not the opposing Ward character')
        s = self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abuelita - Loving Grandmother'))
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')))
        frozen = lambda st: [self.board(st, 1, n).ready for n in ('Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot')]
        self.assertEqual(frozen(s), [False, False])
        s = self.end_turn(s)
        self.assertEqual((s.active, frozen(s)), (1, [False, False]), "they don't ready at the start of their next turn")
        s = self.end_turn(self.end_turn(s))
        self.assertEqual((s.active, frozen(s)), (1, [True, True]), 'they ready at the turn after')

    def test_elsa_spirit_of_winter_own_characters_skip_my_next_ready(self):
        sw, sq = self.c('Elsa - Spirit of Winter'), self.c('Elsa - Snow Queen')
        s = self.scenario(hands=[[sw], []], boards=[[sq, self.geese], [self.abuelita]], ink=(6, 0))
        s = self.step(self.step(s, lambda a: a['kind'] == 'shift'), lambda a: True)
        s = self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Elsa - Spirit of Winter'))
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        s = self.end_turn(self.end_turn(s))
        self.assertEqual([b.ready for b in s.players[0].board], [False, False])
        s = self.end_turn(self.end_turn(s))
        self.assertEqual([b.ready for b in s.players[0].board], [True, True])


class BoostAndUnder(AuditBase):
    @property
    def fairy(self):
        return self.c('Fairy Godmother - Magical Benefactor')

    def test_emily_quackfaster_puts_top_card_under_your_boost_character_or_location(self):
        """'one of your characters or locations with Boost' (not 'chosen'); 8.4.2 facedown; 6.1.4 may."""
        em, house = self.c('Emily Quackfaster - Level-Headed Librarian'), self.c("Scrooge's Counting House - Ebenezer's Office")
        s = self.scenario(hands=[[em], []], boards=[[house, self.geese], [self.fairy]], decks=[[self.callaghan], [self.geese]], ink=(2, 0))
        s = self.play(s, 'Emily Quackfaster - Level-Headed Librarian')
        self.assertEqual(self.target_labels(s), ["Scrooge's Counting House - Ebenezer's Office"], 'not Geese (no Boost), not the opponent\'s')
        s = self.settle(s, self.accept)
        house_b = self.board(s, 0, "Scrooge's Counting House - Ebenezer's Office")
        self.assertEqual((len(house_b.under), house_b.under[0]['faceup'], s.players[0].deck), (1, False, []))
        s = self.scenario(hands=[[em], []], boards=[[house], []], decks=[[self.callaghan], [self.geese]], ink=(2, 0))
        s = self.settle(self.play(s, 'Emily Quackfaster - Level-Headed Librarian'), self.decline)
        self.assertEqual((s.players[0].board[0].under, len(s.players[0].deck)), ([], 1))

    def test_emily_quackfaster_triggers_fairy_godmother_and_leaves_her_boost_unused(self):
        """Putting a card under is not using Boost (8.4.1 'once during your turn' belongs to Boost)."""
        em = self.c('Emily Quackfaster - Level-Headed Librarian')
        s = self.scenario(hands=[[em], []], boards=[[self.fairy], []], decks=[[self.geese] * 5, [self.geese]], ink=(5, 0))
        s = self.step(self.play(s, 'Emily Quackfaster - Level-Headed Librarian'), lambda a: a.get('target') == 1)
        self.assertEqual(len(s.bag), 1, 'STUNNING TRANSFORMATION triggered')
        s = self.settle(s)
        self.assertTrue([a for a in self.actions(s) if a['kind'] == 'boost'], 'Boost still available this turn')

    def test_emily_quackfaster_with_empty_deck_puts_nothing_and_triggers_nothing(self):
        em = self.c('Emily Quackfaster - Level-Headed Librarian')
        s = self.scenario(hands=[[em], []], boards=[[self.fairy], [self.abuelita]], decks=[[], [self.geese]], ink=(2, 0))
        s = self.settle(self.step(self.play(s, 'Emily Quackfaster - Level-Headed Librarian'), lambda a: a.get('target') == 1))
        self.assertEqual((s.players[0].board[0].under, len(s.players[1].board)), ([], 1))

    def stunning(self, top, banish=True):
        s = self.scenario(boards=[[self.fairy], [self.abuelita, self.prince_ali]],
                          decks=[[self.callaghan, self.geese], [top, self.geese, self.geese]], ink=(3, 0))
        s = self.step(s, lambda a: a['kind'] == 'boost')
        self.assertEqual(self.target_labels(s), ['Abuelita - Loving Grandmother'], 'chosen opposing, Ward excluded')
        if not banish:
            return self.settle(s, self.decline)
        return self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abuelita - Loving Grandmother'))

    def test_fairy_godmother_stunning_transformation_banish_then_their_player_may_play_a_revealed_character_free(self):
        """6.1.5.1 '[A]. If you do, [B]'; 6.1.7 'for free'; the banished character's player decides."""
        s = self.stunning(self.callaghan)
        self.assertEqual(self.labels(s.players[1].discard), ['Abuelita - Loving Grandmother'])
        self.assertEqual(s.selection['player'], 1, 'their player may reveal')
        s = self.step(s, lambda a: a.get('reveal') is True)
        s = self.settle(self.step(s, lambda a: a.get('method') == 'free'))
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', [self.e.cards[b.card]['label'] for b in s.players[1].board])
        self.assertEqual(s.players[1].ready_ink, 0, 'no ink paid')

    def test_fairy_godmother_stunning_transformation_non_character_goes_to_bottom_declined_reveal_stays(self):
        s = self.settle(self.step(self.stunning(self.c('Fire the Cannons!')), lambda a: a.get('reveal') is True))
        self.assertEqual(self.labels(s.players[1].deck)[-1], 'Fire the Cannons!', 'otherwise, on the bottom')
        # Rules 6.1.4 ("the choice applies only to that specific effect; the others resolve as normal") and 6.2.5
        # (unit declined_reveal; the test name predates it): their player declining the reveal declines that sentence
        # only. "If that card is a character or item card, they may play it for free. Otherwise, they put it on the
        # bottom of their deck." still resolves on the unrevealed top card (it used to stay on top).
        s = self.step(self.stunning(self.callaghan), lambda a: a.get('reveal') is False)
        played = self.settle(self.step(s, lambda a: a.get('method') == 'free'))
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', [self.e.cards[b.card]['label'] for b in played.players[1].board],
                      'not revealed: may still be played for free')
        declined = self.settle(self.step(s, lambda a: a.get('decline') is True))
        self.assertEqual(self.labels(declined.players[1].deck)[-1], 'Abigail Callaghan - Seasoned Test Pilot',
                         'not revealed, the play declined too: otherwise, on the bottom (decision 6)')

    def test_fairy_godmother_stunning_transformation_declined_banish_does_nothing_else(self):
        s = self.stunning(self.callaghan, banish=False)
        self.assertEqual((len(s.players[1].board), self.labels(s.players[1].deck)[0]), (2, 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'boost'], [], 'Boost is once during your turn')

    def test_flintheart_glomgold_try_me_ward_while_you_have_a_card_under_a_character_or_location(self):
        """6.1.13.5 While; 5.1.1.5 a shifted character's base card is under it; opposing stacks don't count."""
        fl = self.c('Flintheart Glomgold - Scheming Billionaire')
        ward = lambda st: 'Ward' in self.e.keywords(st, self.board(st, 0, 'Flintheart Glomgold - Scheming Billionaire'))
        s = self.scenario(boards=[[fl, self.fairy], [{'card': self.fairy, 'dry': True, 'under': [{'card': self.geese, 'faceup': False}]}]],
                          decks=[[self.geese] * 3, [self.geese]], ink=(3, 0))
        self.assertFalse(ward(s), "only the opponent has a card under")
        s = self.settle(self.step(s, lambda a: a['kind'] == 'boost'), self.decline)
        self.assertTrue(ward(s), 'boosted Fairy Godmother')
        s = self.scenario(hands=[[self.c('Elsa - Ice Artisan')], []], boards=[[fl, self.c('Elsa - Snow Queen')], []], ink=(4, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'shift'), self.decline)
        self.assertTrue(ward(s), 'a shifted character has a card under it')
        house = self.c("Scrooge's Counting House - Ebenezer's Office")
        s = self.scenario(boards=[[fl, {'card': house, 'under': [{'card': self.geese, 'faceup': False}]}], []])
        self.assertTrue(ward(s), 'a location with a card under it')


class ItemsAndActivated(AuditBase):
    def test_enigmatic_inkcaster_gains_lore_only_after_2_plays_this_turn(self):
        """6.1.16.2 'If [Condition], [Effect]': the ⟳ cost may be paid; the effect needs 2 plays (itself and songs count)."""
        ink = self.c('Enigmatic Inkcaster')
        s = self.scenario(hands=[[self.geese, self.geese], []], boards=[[ink], []], ink=(4, 0))
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        s1 = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual((s1.players[0].lore, s1.players[0].board[0].ready), (0, False), '1 play: cost paid, no lore')
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual(s.players[0].lore, 1)
        s = self.scenario(hands=[[ink, self.geese], []], ink=(4, 0))
        s = self.settle(self.play(s, 'Enigmatic Inkcaster'))
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual(s.players[0].lore, 1, 'the Inkcaster itself counts; usable the turn played (5.5.4)')
        song = self.c('Everything Else Is Obsolete')
        s = self.scenario(hands=[[song, self.geese], []], boards=[[ink, self.abuelita], []], decks=[[self.geese] * 5, [self.geese]], ink=(2, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'sing'))
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual(s.players[0].lore, 1, 'singing a song is playing it (5.4.4.2)')

    def test_enigmatic_inkcaster_opponents_plays_do_not_count(self):
        ink = self.c('Enigmatic Inkcaster')
        s = self.scenario(hands=[[], [self.geese, self.geese]], boards=[[ink], []], ink=(0, 4))
        s.active = 1
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        s = self.end_turn(s)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual(s.players[0].lore, 0)

    def test_fairy_godmothers_wand_ward_on_chosen_princess_when_you_ink_until_your_next_turn(self):
        """6.1.13.1 During your turn; 6.1.13.3 Until; 8.15.1 Ward."""
        wand, aurora, tiana = self.c("Fairy Godmother's Wand"), self.c('Aurora - Regal Princess'), self.c('Tiana - Diligent Waitress')
        s = self.scenario(hands=[[self.geese], []], boards=[[wand, aurora, tiana, self.abuelita], []])
        s = self.step(s, lambda a: a['kind'] == 'ink')
        self.assertEqual(self.target_labels(s), ['Aurora - Regal Princess', 'Tiana - Diligent Waitress'], 'Princess characters of yours')
        self.assertFalse(any(a.get('skip') for a in self.actions(s)), 'not a may')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Aurora - Regal Princess')))
        aurora_kw = lambda st: self.e.keywords(st, self.board(st, 0, 'Aurora - Regal Princess'))
        self.assertIn('Ward', aurora_kw(s))
        s = self.end_turn(s)
        self.assertIn('Ward', aurora_kw(s), "through the opponent's turn")
        s = self.end_turn(s)
        self.assertNotIn('Ward', aurora_kw(s), 'ends at the start of your next turn')

    def test_fairy_godmothers_wand_each_card_put_into_inkwell_on_your_turn_only(self):
        """7.5.2: each card put into an inkwell is a separate instance; 6.1.13.1 only during your turn."""
        wand, aurora = self.c("Fairy Godmother's Wand"), self.c('Aurora - Regal Princess')
        ep, ftc = self.c('Escape Plan'), self.c('Fire the Cannons!')
        s = self.scenario(hands=[[ep, ftc, ftc], []], boards=[[wand, aurora, self.geese, self.abuelita], [self.callaghan]], ink=(9, 0))
        for _ in range(2):
            s = self.play(s, 'Fire the Cannons!')
            s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')))
        s = self.step(self.play(s, 'Escape Plan'), lambda a: True)
        s = self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese'))
        s = self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abuelita - Loving Grandmother'))
        self.assertEqual(len(s.bag), 2, 'two cards into my inkwell on my turn: two triggers')
        s = self.scenario(hands=[[], [ep, ftc, ftc]], boards=[[wand, aurora, self.abuelita], [self.callaghan]], ink=(0, 9))
        s.active = 1
        for _ in range(2):
            s = self.play(s, 'Fire the Cannons!')
            s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')))
        s = self.settle(self.play(s, 'Escape Plan'))
        self.assertEqual((len(s.players[0].inkwell), s.bag), (2, []), "the opponent's turn: no trigger")

    def test_family_fishing_pole_enters_play_exerted(self):
        """6.7.9 entry modifier; 5.1.1.2 an exerted card can't pay ⟳."""
        s = self.scenario(hands=[[self.c('Family Fishing Pole')], []], boards=[[{'card': self.abuelita, 'ready': False, 'dry': True}], []], ink=(3, 0))
        s = self.settle(self.play(s, 'Family Fishing Pole'))
        self.assertFalse(self.board(s, 0, 'Family Fishing Pole').ready)
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [])

    def test_family_fishing_pole_the_perfect_cast_returns_your_exerted_character_to_gain_2_lore(self):
        """Costs ⟳, 1 ⬡ and banishing the item (1.5.3); 'chosen exerted character of yours'; '[A] to [B]' (6.1.5.1)."""
        pole, aurora = self.c('Family Fishing Pole'), self.c('Aurora - Regal Princess')
        s = self.scenario(boards=[[pole, {'card': self.abuelita, 'ready': False, 'dry': True}, self.geese,
                                   {'card': aurora, 'ready': False, 'dry': True}],
                                  [{'card': self.callaghan, 'ready': False, 'dry': True}]], ink=(1, 0))
        s = self.step(self.step(s, lambda a: a['kind'] == 'activate'), lambda a: True)
        self.assertEqual(self.target_labels(s), ['Abuelita - Loving Grandmother', 'Aurora - Regal Princess'])
        self.assertEqual((self.labels(s.players[0].discard), s.players[0].ready_ink), (['Family Fishing Pole'], 0), 'costs paid')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abuelita - Loving Grandmother')))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].lore), (['Abuelita - Loving Grandmother'], 2))

    def test_family_fishing_pole_without_ink_or_without_an_exerted_character(self):
        pole = self.c('Family Fishing Pole')
        s = self.scenario(boards=[[pole, {'card': self.abuelita, 'ready': False, 'dry': True}], []], ink=(0, 0))
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [], '1.5.3: the ink must be paid in full')
        s = self.scenario(boards=[[pole, self.geese], [{'card': self.callaghan, 'ready': False, 'dry': True}]], ink=(1, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual((s.players[0].lore, len(s.players[0].board)), (0, 1), 'nothing returned, so no lore (6.1.5.1, 1.7.7)')


class ActionsAndSongs(AuditBase):
    def fire_at(self, s, seat, label):
        s = self.play(s, 'Fire the Cannons!')
        return self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, seat, label)))

    def test_escape_plan_needs_2_cards_put_into_your_discard_this_turn(self):
        """6.1.16.1 'unless'; cards already there or put into the opponent's discard don't count."""
        ep, ftc = self.c('Escape Plan'), self.c('Fire the Cannons!')
        s = self.scenario(hands=[[ep, ftc, ftc], []], boards=[[], [self.geese, self.callaghan]], ink=(7, 0), discards=[[ftc, ftc], []])
        self.assertEqual(self.playable(s, 'Escape Plan'), [])
        s = self.fire_at(s, 1, 'Abigail & Amelia - Gossiping Geese')
        self.assertEqual(self.playable(s, 'Escape Plan'), [], "1 card into my discard (the banished Geese went to theirs)")
        s = self.fire_at(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        self.assertTrue(self.playable(s, 'Escape Plan'))

    def test_escape_plan_each_player_puts_2_of_their_characters_into_their_inkwell_exerted(self):
        """Each player chooses their own characters (Ward doesn't stop its own player, 8.15.1); 7.5.6; as many as possible."""
        ep, ftc = self.c('Escape Plan'), self.c('Fire the Cannons!')
        s = self.scenario(hands=[[ep, ftc, ftc], []], boards=[[self.geese, self.abuelita, self.callaghan], [self.prince_ali, self.callaghan]], ink=(9, 0))
        s = self.fire_at(self.fire_at(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'), 1, 'Abigail Callaghan - Seasoned Test Pilot')
        s = self.step(self.play(s, 'Escape Plan'), lambda a: True)
        self.assertEqual((s.selection['player'], len(self.actions(s))), (0, 3), 'I choose among my 3')
        s = self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abuelita - Loving Grandmother'))
        s = self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertEqual((s.selection['player'], self.target_labels(s)), (1, ['Abigail Callaghan - Seasoned Test Pilot', 'Aladdin - Prince Ali']))
        s = self.settle(s)
        self.assertEqual([len(p.board) for p in s.players], [1, 0])
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (11, 2), 'into my inkwell, exerted')
        self.assertEqual((sorted(self.labels(s.players[1].inkwell)), s.players[1].ready_ink),
                         (['Abigail Callaghan - Seasoned Test Pilot', 'Aladdin - Prince Ali'], 0))

    def test_everyone_knows_juanita_draws_2_or_3_with_10_cards_in_discard(self):
        """5.4.1.2: the song is in the Play zone while it resolves, so it doesn't count itself."""
        ju, ftc = self.c('Everyone Knows Juanita'), self.c('Fire the Cannons!')
        for n, drawn in ((9, 2), (10, 3)):
            s = self.scenario(hands=[[ju], []], decks=[[self.geese] * 6, [self.geese]], ink=(5, 0), discards=[[ftc] * n, []])
            s = self.settle(self.play(s, 'Everyone Knows Juanita'))
            self.assertEqual(len(s.players[0].hand), drawn)
        s = self.scenario(hands=[[ju], []], boards=[[self.callaghan, self.c('Fairy Godmother - Magical Benefactor')], []])
        self.assertEqual([a['source'] for a in self.actions(s) if a['kind'] == 'sing'], [1], 'cost 5 or more can sing it (5.4.4.2)')

    def test_everything_else_is_obsolete_one_to_inkwell_exerted_one_top_one_bottom(self):
        """7.5.6: an effect may ink a card without the inkwell symbol."""
        ob, ftc, ep = self.c('Everything Else Is Obsolete'), self.c('Fire the Cannons!'), self.c('Escape Plan')
        s = self.scenario(hands=[[ob, self.geese], []], decks=[[self.callaghan, self.abuelita, ftc, ep, self.geese], [self.geese]], ink=(3, 0))
        s = self.step(self.play(s, 'Everything Else Is Obsolete'), lambda a: True)
        s = self.step(s, lambda a: a.get('index') == 2)
        s = self.settle(self.step(s, lambda a: a.get('index') == 1))
        p = s.players[0]
        self.assertEqual(self.labels([p.inkwell[-1]]), ['Fire the Cannons!'])
        self.assertEqual((len(p.inkwell), p.ready_ink), (4, 0))
        self.assertEqual(self.labels(p.deck), ['Abuelita - Loving Grandmother', 'Escape Plan', 'Abigail & Amelia - Gossiping Geese',
                                               'Abigail Callaghan - Seasoned Test Pilot'])
        self.assertTrue([a for a in self.actions(s) if a['kind'] == 'ink'], 'the normal ink action is still available (4.2)')

    def test_everything_else_is_obsolete_with_a_short_deck_does_as_much_as_possible(self):
        ob = self.c('Everything Else Is Obsolete')
        for deck, inkwell in (([self.callaghan], 4), ([], 3)):
            s = self.scenario(hands=[[ob], []], decks=[deck, [self.geese]], ink=(3, 0))
            s = self.settle(self.play(s, 'Everything Else Is Obsolete'))
            self.assertEqual((len(s.players[0].inkwell), s.players[0].deck), (inkwell, []))

    def test_fire_the_cannons_2_damage_to_chosen_character_only(self):
        """Characters only (no locations); Ward 8.15.1; Resist 8.8.1; 1.7.7 no target."""
        ftc, feline = self.c('Fire the Cannons!'), self.c('Fat Cat - Felonious Feline')
        s = self.scenario(hands=[[ftc], []], boards=[[self.geese], [feline, self.prince_ali, self.c("Fat Cat's Club - Seedy Headquarters")]], ink=(1, 0))
        s = self.play(s, 'Fire the Cannons!')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Fat Cat - Felonious Feline'])
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Fat Cat - Felonious Feline')))
        self.assertEqual(self.board(s, 1, 'Fat Cat - Felonious Feline').damage, 1, 'Resist +1')
        s = self.scenario(hands=[[ftc], []], boards=[[], [self.prince_ali]], ink=(1, 0))
        s = self.settle(self.play(s, 'Fire the Cannons!'))
        self.assertEqual((self.labels(s.players[0].discard), s.players[1].board[0].damage), (['Fire the Cannons!'], 0))

    def test_firefly_swarm_choose_one_mode_1_banishes_2_strength_or_less(self):
        fs = self.c('Firefly Swarm')
        s = self.scenario(hands=[[fs], []], boards=[[self.geese], [self.geese, self.abuelita, self.prince_ali]], ink=(3, 0))
        s = self.step(self.step(self.play(s, 'Firefly Swarm'), lambda a: True), lambda a: a.get('index') == 0)
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese'] * 2, 'any character with 2 or less, not Ward')

    def test_firefly_swarm_mode_2_needs_2_other_cards_put_into_your_discard_this_turn(self):
        """6.1.16.2 'If [Condition], [Effect]'; 6.1.6 'other' (the Swarm itself is in the Play zone, 5.4.1.2)."""
        fs, ftc = self.c('Firefly Swarm'), self.c('Fire the Cannons!')
        s = self.scenario(hands=[[fs], []], boards=[[], [self.callaghan]], ink=(3, 0))
        # 6.1.5.2 with 6.1.16.2 / 6.7.2.1 (unit choose_one_modes_residue, A09): with the condition false the second
        # mode can't be done at all, so it can't be chosen (docs/RULES-DECISIONS.md section 8, decision 4); with no
        # character of 2 strength or less the first can't either, so the action resolves with no effect (1.7.7).
        # This used to choose the second mode and do nothing.
        s = self.settle(self.step(self.play(s, 'Firefly Swarm'), lambda a: True))
        self.assertEqual((len(s.players[1].board), self.labels(s.players[0].discard)), (1, ['Firefly Swarm']),
                         'condition false: nothing')
        s = self.scenario(hands=[[fs, ftc, ftc], []], boards=[[], [self.callaghan, self.prince_ali]], ink=(5, 0))
        s = self.fire_at(self.fire_at(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'), 1, 'Abigail Callaghan - Seasoned Test Pilot')
        s = self.step(self.step(self.play(s, 'Firefly Swarm'), lambda a: True), lambda a: a.get('index') == 1)
        self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot'], 'any strength, not Ward')
        s = self.settle(self.step(s, lambda a: a.get('target') is not None))
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', self.labels(s.players[1].discard))


class Characters(AuditBase):
    def test_enchantress_true_form_plus_2_strength_only_while_being_challenged(self):
        en = self.c('Enchantress - Unexpected Judge')
        s = self.scenario(boards=[[self.abuelita], [{'card': en, 'ready': False, 'dry': True}]])
        self.assertEqual(self.e.stat(s.players[1].board[0], 'strength', s), 1)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertIn('Abuelita - Loving Grandmother', self.labels(s.players[0].discard), '1 + 2 = 3 damage to a 3-willpower challenger')
        s = self.scenario(boards=[[en], [{'card': self.abuelita, 'ready': False, 'dry': True}]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(s.players[1].board[0].damage, 1, 'not while challenging')

    def test_ernesto_idol_of_millions_top_the_charts_lore_while_an_opponent_has_a_song_in_discard(self):
        im, song, ftc = self.c('Ernesto de la Cruz - Idol of Millions'), self.c('Everything Else Is Obsolete'), self.c('Fire the Cannons!')
        for discards, lore in (([[], [song]], 2), ([[song], [ftc]], 1)):
            s = self.scenario(boards=[[im], []], discards=discards)
            self.assertEqual(self.e.stat(s.players[0].board[0], 'lore', s), lore)

    def test_ernesto_ruthless_musician_may_banish_chosen_character_with_singer(self):
        """'chosen character with Singer': himself included (no 'other', 6.1.6); Ward 8.15.1; 6.1.4 may."""
        rm, alan, ariel = self.c('Ernesto de la Cruz - Ruthless Musician'), self.c('Alan-a-Dale - Loyal Bard'), self.c('Ariel - Singing Mermaid')
        s = self.scenario(hands=[[rm], []], boards=[[alan, self.geese], [ariel, self.abuelita]], ink=(6, 0))
        s = self.play(s, 'Ernesto de la Cruz - Ruthless Musician')
        self.assertEqual(self.target_labels(s), ['Alan-a-Dale - Loyal Bard', 'Ariel - Singing Mermaid', 'Ernesto de la Cruz - Ruthless Musician'])
        s1 = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Ariel - Singing Mermaid')))
        self.assertEqual(self.labels(s1.players[1].discard), ['Ariel - Singing Mermaid'])
        s2 = self.settle(s, self.decline)
        self.assertEqual([len(p.board) for p in s2.players], [3, 2])

    def test_fergus_mcduck_toughen_up_ward_on_chosen_character_of_yours_until_your_next_turn(self):
        """Mandatory; may choose himself; 6.1.13.3 Until; then Ernesto can't choose the Ward character (8.15.1)."""
        fm, ariel, rm = self.c("Fergus McDuck - Scrooge's Father"), self.c('Ariel - Singing Mermaid'), self.c('Ernesto de la Cruz - Ruthless Musician')
        s = self.scenario(hands=[[rm], [fm]], boards=[[], [ariel]], ink=(6, 3))
        s.active = 1
        s = self.play(s, "Fergus McDuck - Scrooge's Father")
        self.assertEqual(self.target_labels(s), ['Ariel - Singing Mermaid', "Fergus McDuck - Scrooge's Father"])
        self.assertFalse(any(a.get('skip') for a in self.actions(s)))
        s = self.end_turn(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Ariel - Singing Mermaid')))
        s = self.play(s, 'Ernesto de la Cruz - Ruthless Musician')
        self.assertEqual(self.target_labels(s), ['Ernesto de la Cruz - Ruthless Musician'])
        s = self.end_turn(self.settle(s, self.decline))
        self.assertNotIn('Ward', self.e.keywords(s, self.board(s, 1, 'Ariel - Singing Mermaid')))

    def test_fa_zhou_battle_wound_enters_play_with_2_damage(self):
        """6.7.9: damage counters are put on as he enters (not dealt)."""
        s = self.scenario(hands=[[self.c('Fa Zhou - Honorable Warrior')], []], ink=(2, 0))
        s = self.settle(self.play(s, 'Fa Zhou - Honorable Warrior'))
        self.assertEqual((s.players[0].board[0].damage, self.e.stat(s.players[0].board[0], 'willpower', s)), (2, 4))

    def test_fangmeyer_may_return_a_detective_character_card_from_your_discard(self):
        fang, higgins, dd = self.c('Fangmeyer - Icy Officer'), self.c('Higgins - Undercover Officer'), self.c('Darkwing Duck - Crime Fighter')
        s = self.scenario(hands=[[fang], []], ink=(5, 0), discards=[[self.geese, higgins, self.abuelita, dd], [higgins]])
        s = self.step(self.play(s, 'Fangmeyer - Icy Officer'), lambda a: not a.get('skip'))
        self.assertEqual([a['index'] for a in self.actions(s)], [1, 3], 'only Detective characters in my own discard')
        s = self.settle(self.step(s, lambda a: a.get('index') == 3))
        self.assertEqual(self.labels(s.players[0].hand), ['Darkwing Duck - Crime Fighter'])
        s = self.scenario(hands=[[fang], []], ink=(5, 0), discards=[[higgins], []])
        s = self.settle(self.play(s, 'Fangmeyer - Icy Officer'), self.decline)
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], ['Higgins - Undercover Officer']))

    def test_fat_cat_criminal_businessman_your_locations_gain_resist_1(self):
        """8.8.1 Resist on locations; not the opponent's locations, not Fat Cat."""
        fc, club = self.c('Fat Cat - Criminal Businessman'), self.c("Fat Cat's Club - Seedy Headquarters")
        s = self.scenario(boards=[[self.abuelita, club], [fc, club]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == self.uid_of(s, 1, "Fat Cat's Club - Seedy Headquarters")))
        self.assertEqual(self.board(s, 1, "Fat Cat's Club - Seedy Headquarters").damage, 2)
        self.assertEqual(self.e.keywords(s, self.board(s, 0, "Fat Cat's Club - Seedy Headquarters")), {})
        self.assertEqual(self.e.keywords(s, self.board(s, 1, 'Fat Cat - Criminal Businessman')), {})

    def test_fat_cat_felonious_feline_resist_1_in_a_challenge(self):
        s = self.scenario(boards=[[self.abuelita], [{'card': self.c('Fat Cat - Felonious Feline'), 'ready': False, 'dry': True}]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(s.players[1].board[0].damage, 2)

    def test_fergus_outpost_builder_just_the_spot_free_location_cost_4_or_less_from_hand_or_discard(self):
        """6.1.13.1 During your turn; 6.1.7 for free; the location play triggers Ellie (it is played)."""
        fo, club, khan = self.c('Fergus - Outpost Builder'), self.c("Fat Cat's Club - Seedy Headquarters"), self.c('Khan Industries - Greenway Landmark')
        tundra, ellie = self.c('Zootopia - Tundratown'), self.c('Ellie Fredricksen - Loving Wife')
        s = self.scenario(hands=[[club, khan], []], boards=[[fo, ellie], []], discards=[[tundra], []])
        s = self.step(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1), lambda a: not a.get('skip'))
        zones = sorted((a['zone'], self.labels([getattr(s.players[0], a['zone'])[a['index']]])[0]) for a in self.actions(s))
        self.assertEqual(zones, [('discard', 'Zootopia - Tundratown'), ('hand', "Fat Cat's Club - Seedy Headquarters")], 'not the 5-cost')
        s = self.settle(self.step(s, lambda a: a.get('zone') == 'discard'))
        self.assertIn('Zootopia - Tundratown', [self.e.cards[b.card]['label'] for b in s.players[0].board])
        self.assertEqual(s.players[0].lore, 3, '2 from questing + 1 from Ellie')

    def test_fergus_outpost_builder_just_the_spot_on_challenge_and_singing_not_on_opponents_turn(self):
        fo, club, sq = self.c('Fergus - Outpost Builder'), self.c("Fat Cat's Club - Seedy Headquarters"), self.c('Elsa - Snow Queen')
        s = self.scenario(hands=[[club], []], boards=[[fo], [{'card': self.geese, 'ready': False, 'dry': True}]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'), self.accept)
        self.assertEqual(len(s.players[0].board), 2)
        s = self.scenario(hands=[[self.c('Everything Else Is Obsolete'), club], []], boards=[[fo], []], decks=[[self.geese] * 5, [self.geese]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'sing'), self.accept)
        self.assertEqual(len(s.players[0].board), 2, 'exerted to sing')
        s = self.scenario(hands=[[club], []], boards=[[fo], [sq]])
        s.active = 1
        s = self.step(s, lambda a: a['kind'] == 'activate')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Fergus - Outpost Builder')))
        self.assertEqual((s.bag, len(s.players[0].board)), ([], 1))

    def test_fergus_outpost_builder_hold_fast_location_challenged_and_banished_while_he_is_at_a_location(self):
        """6.1.13.5 While; 7.4.3 the trigger is checked as the location leaves play."""
        fo, club, tundra = self.c('Fergus - Outpost Builder'), self.c("Fat Cat's Club - Seedy Headquarters"), self.c('Zootopia - Tundratown')
        s = self.scenario(boards=[[club, {'card': fo, 'dry': True, 'location': 1}, self.callaghan], [tundra, self.abuelita, self.prince_ali]])
        s = self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 3 and a['target'] == 4)
        self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother',
                                                 'Fergus - Outpost Builder'], 'any character, not opposing Ward')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.settle(self.step(s, lambda a: a.get('target') == 5))
        self.assertIn('Abuelita - Loving Grandmother', self.labels(s.players[1].discard))
        s = self.scenario(boards=[[club, fo, self.callaghan], [tundra, self.abuelita]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 3 and a['target'] == 4))
        self.assertEqual(self.board(s, 1, 'Abuelita - Loving Grandmother').damage, 0, 'not at a location: no trigger')

    def test_fflewddur_fflam_draws_only_if_a_character_of_yours_quested_this_turn(self):
        """6.2.4: the 'if' is checked on resolution, from this turn's history (the quester may have left play)."""
        ff, ftc = self.c('Fflewddur Fflam - Luckless Bard'), self.c('Fire the Cannons!')
        s = self.settle(self.play(self.scenario(hands=[[ff], []], boards=[[self.geese], []], ink=(6, 0)), 'Fflewddur Fflam - Luckless Bard'))
        self.assertEqual(s.players[0].hand, [])
        s = self.scenario(hands=[[ff, ftc], []], boards=[[self.geese], []], ink=(7, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest'))
        s = self.play(s, 'Fire the Cannons!')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        s = self.settle(self.play(s, 'Fflewddur Fflam - Luckless Bard'))
        self.assertEqual(len(s.players[0].hand), 1)
        s = self.scenario(hands=[[ff], []], boards=[[], [self.geese]], ink=(6, 0))
        s.active = 1
        s = self.end_turn(self.settle(self.step(s, lambda a: a['kind'] == 'quest')))
        s = self.settle(self.play(s, 'Fflewddur Fflam - Luckless Bard'))
        self.assertEqual(len(s.players[0].hand), 1, "only the turn's draw: the opponent's quest doesn't count")

    def test_finnick_pay_2_to_return_chosen_opposing_character_with_2_strength_or_less(self):
        """6.1.5 [A] to [B] with ink; 6.1.4.1 can't pay = declined; 8.15.1 Ward."""
        fin = self.c('Finnick - Tiny Terror')
        s = self.scenario(hands=[[fin], []], boards=[[self.geese], [self.geese, self.abuelita, self.prince_ali]], ink=(3, 0))
        s = self.step(self.step(self.play(s, 'Finnick - Tiny Terror'), lambda a: True), lambda a: a.get('accept') is True)
        self.assertEqual((self.target_labels(s), s.players[0].ready_ink), (['Abigail & Amelia - Gossiping Geese'], 0))
        s = self.settle(self.step(s, lambda a: a.get('target') is not None))
        self.assertEqual(self.labels(s.players[1].hand), ['Abigail & Amelia - Gossiping Geese'])
        s = self.scenario(hands=[[fin], []], boards=[[], [self.geese]], ink=(2, 0))
        s = self.step(self.play(s, 'Finnick - Tiny Terror'), lambda a: True)
        self.assertEqual(self.actions(s), [{'kind': 'vm_pay', 'accept': False}], '1 ink left: the 2 can\'t be paid')
        s = self.settle(s)
        self.assertEqual((len(s.players[1].board), s.players[0].ready_ink), (1, 1))

    def test_flash_efficient_clerk_all_characters_lose_rush_and_cant_gain_it(self):
        """Both players' characters (8.9.1 Rush); a granted Rush (Donald Duck - Taxi Driver) doesn't apply either."""
        fe, audrey, dt = self.c('Flash - Efficient Clerk'), self.c('Audrey Ramirez - Gutsy Mechanic'), self.c('Donald Duck - Taxi Driver')
        exerted = {'card': self.geese, 'ready': False, 'dry': True}
        for mine, theirs, challenges in (([fe], [exerted], 0), ([], [fe, exerted], 0), ([], [exerted], 1)):
            s = self.scenario(hands=[[audrey], []], boards=[mine, theirs], ink=(1, 0))
            s = self.settle(self.play(s, 'Audrey Ramirez - Gutsy Mechanic'))
            uid = self.uid_of(s, 0, 'Audrey Ramirez - Gutsy Mechanic')
            self.assertEqual(len([a for a in self.actions(s) if a['kind'] == 'challenge' and a['source'] == uid]), challenges)
        s = self.scenario(hands=[[dt], []], boards=[[fe], [exerted]], ink=(self.e.cards[dt]['cost'], 0))
        s = self.play(s, 'Donald Duck - Taxi Driver')
        uid = self.uid_of(s, 0, 'Donald Duck - Taxi Driver')
        s = self.settle(self.step(s, lambda a: a.get('target') == uid))
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'challenge' and a['source'] == uid], [])

    def test_flash_efficient_clerk_resist_1(self):
        """8.8.1 Resist +1 against an action's damage."""
        s = self.scenario(hands=[[self.c('Fire the Cannons!')], []], boards=[[], [self.c('Flash - Efficient Clerk')]], ink=(1, 0))
        s = self.settle(self.step(self.play(s, 'Fire the Cannons!'), lambda a: a.get('target') is not None))
        self.assertEqual(s.players[1].board[0].damage, 1)

    def test_flash_records_specialist_enters_play_exerted(self):
        s = self.settle(self.play(self.scenario(hands=[[self.c('Flash - Records Specialist')], []], ink=(3, 0)), 'Flash - Records Specialist'))
        self.assertFalse(s.players[0].board[0].ready)

    def test_flash_records_specialist_deep_research_chosen_detective_plus_2_this_turn(self):
        """Any Detective (opposing too), not Ward (8.15.1); 6.1.13.4 this turn; 6.1.4 may."""
        fr, higgins, ddm = self.c('Flash - Records Specialist'), self.c('Higgins - Undercover Officer'), self.c('Darkwing Duck - Drake Mallard')
        s = self.scenario(boards=[[fr, higgins], [higgins, ddm, self.geese]])
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1)
        self.assertEqual(self.target_labels(s), ['Higgins - Undercover Officer'] * 2)
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Higgins - Undercover Officer')))
        self.assertEqual(self.e.stat(self.board(s, 1, 'Higgins - Undercover Officer'), 'strength', s), 4)
        s = self.end_turn(s)
        self.assertEqual(self.e.stat(self.board(s, 1, 'Higgins - Undercover Officer'), 'strength', s), 2)

    def test_flash_records_specialist_deep_research_counts_a_granted_detective_classification(self):
        """Detective's Badge grants the Detective classification; Flash may then choose himself."""
        s = self.scenario(boards=[[self.c("Detective's Badge"), self.c('Flash - Records Specialist')], []], ink=(1, 0))
        s = self.step(s, lambda a: a['kind'] == 'activate')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Flash - Records Specialist')))
        s = self.step(s, lambda a: a['kind'] == 'quest')
        self.assertEqual(self.target_labels(s), ['Flash - Records Specialist'])
        s = self.settle(self.step(s, lambda a: a.get('target') is not None))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Flash - Records Specialist'), 'strength', s), 5)

if __name__ == '__main__':
    unittest.main()
