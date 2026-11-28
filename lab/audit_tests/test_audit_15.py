"""Card-by-card rules audit, batch 15 (John Silver - Alien Pirate .. Kida - Crystal Scion).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
rules is pinned. Errors this audit found are described in data/audit-notes/15.json and deliberately not
pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_15

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
import engine as engine_module
from planner.lockstep import acting_seat
from planner.match import engine_and_cards

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
BATCH = BATCHES / '15.txt'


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

    def on_board(self, s, seat):
        return sorted(self.e.cards[b.card]['label'] for b in s.players[seat].board)

    def target_labels(self, s):
        """Labels of the permanents offered as targets by the current choice."""
        out = []
        for a in self.actions(s):
            if a.get('target') is not None:
                _, b = self.e.find(s, a['target'])
                out.append(self.e.cards[b.card]['label'])
        return sorted(out)

    def kinds(self, s):
        return sorted({a['kind'] for a in self.actions(s)})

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

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        """Cards whose only text is reminder text for keywords (or nothing) compile to no effects or statics."""
        expected = {'John Smith - Skillful Explorer': {}, 'Katrina Van Tassel - Rosy-Cheeked Lass': {},
                    'Kaa - Secretive Snake': {'Evasive': 1}, 'Kaa - Suspicious Serpent': {'Ward': 1},
                    'Kanga - Hunny Bard': {'Singer': 5}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual((c['keywords'], c['effects'], c['statics']), (keywords, [], []))


def exerted(card, **extra):
    return {'card': card, 'ready': False, 'dry': True, **extra}


def damaged(card, damage, **extra):
    return {'card': card, 'damage': damage, 'dry': True, **extra}


class JohnCards(AuditBase):
    def test_john_silver_alien_pirate_quest_gives_reckless_during_their_next_turn(self):
        """6.2.6 (this card is its example), 8.7.2-8.7.3: the chosen character can't quest and its player
        can't end the turn while it can challenge; the grant lasts only during that player's next turn."""
        s = self.scenario(boards=[[self.c('John Silver - Alien Pirate')], [self.geese, self.abuelita]])
        s = self.step(s, lambda a: a['kind'] == 'quest')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Abigail & Amelia - Gossiping Geese')))
        s = self.end_turn(s)
        geese = self.uid_of(s, 1, 'Abigail & Amelia - Gossiping Geese')
        options = self.actions(s)
        self.assertFalse(any(a['kind'] == 'quest' and a['source'] == geese for a in options), 'Reckless: no quest')
        self.assertTrue(any(a['kind'] == 'challenge' and a['source'] == geese for a in options))
        self.assertFalse(any(a['kind'] == 'end' for a in options), 'Reckless: must challenge if able')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == geese))
        self.assertTrue(any(a['kind'] == 'end' for a in self.actions(s)))
        s = self.end_turn(s)
        self.assertEqual(s.timed, [], 'gone after their next turn')

    def test_john_silver_alien_pirate_play_trigger_respects_ward(self):
        """8.15.1: opponents can't choose a Ward character; with no legal choice the effect does nothing (1.7.7)."""
        s = self.scenario(hands=[[self.c('John Silver - Alien Pirate')], []], boards=[[], [self.geese, self.prince_ali]], ink=(6, 0))
        s = self.play(s, 'John Silver - Alien Pirate')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese'])
        s = self.scenario(hands=[[self.c('John Silver - Alien Pirate')], []], boards=[[], [self.prince_ali]], ink=(6, 0))
        s = self.settle(self.play(s, 'John Silver - Alien Pirate'))
        self.assertEqual(s.timed, [])

    def test_john_silver_greedy_treasure_seeker_resist_and_lore_per_own_location(self):
        """CHART YOUR OWN COURSE: +1 lore and Resist +1 for each location you have in play (8.8.1)."""
        silver, stadium, landmark = (self.c('John Silver - Greedy Treasure Seeker'), self.c('Khan Stadium - State of the Art'),
                                     self.c('Khan Industries - Greenway Landmark'))
        for locations, expected in (([], 1), ([stadium], 2), ([stadium, landmark], 3)):
            s = self.scenario(boards=[[silver] + locations, []])
            b = self.board(s, 0, 'John Silver - Greedy Treasure Seeker')
            self.assertEqual(self.e.stat(b, 'lore', s), expected)
            self.assertEqual(self.e.keywords(s, b).get('Resist', 0), expected - 1)
        s = self.scenario(boards=[[silver], [stadium, landmark]])
        b = self.board(s, 0, 'John Silver - Greedy Treasure Seeker')
        self.assertEqual((self.e.stat(b, 'lore', s), self.e.keywords(s, b).get('Resist', 0)), (1, 0), "opponents' locations don't count")
        # Resist 2 on the opponent's turn: a 3-strength challenger deals 1.
        s = self.end_turn(self.scenario(boards=[[exerted(silver), stadium, landmark], [self.abuelita]]))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == self.uid_of(s, 0, 'John Silver - Greedy Treasure Seeker')))
        self.assertEqual(self.board(s, 0, 'John Silver - Greedy Treasure Seeker').damage, 1)

    def test_john_smith_snow_tracker_gains_lore_only_if_exerted_and_nobody_challenged(self):
        """FOLLOW THE TRACKS; 3.4.1.1 (end-of-turn triggers), 6.2.4 (the 'if' is checked on resolution)."""
        tracker = self.c('John Smith - Snow Tracker')
        s = self.scenario(boards=[[tracker], []])
        s = self.end_turn(self.settle(self.step(s, lambda a: a['kind'] == 'quest')))
        self.assertEqual(s.players[0].lore, 2, '1 from questing + 1 at the end of the turn')
        s = self.end_turn(self.scenario(boards=[[tracker], []]))
        self.assertEqual(s.players[0].lore, 0, 'ready: no lore')
        s = self.scenario(boards=[[tracker, self.callaghan], [exerted(self.geese)]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(self.end_turn(s).players[0].lore, 1, 'another of your characters challenged: no lore')

    def test_john_smith_undaunted_protector_opponents_must_choose_him_if_able(self):
        """DO YOUR WORST; 6.7.3.3 Examples A and B (this card): opponents must choose him; with two copies either one."""
        protector, cannons = self.c('John Smith - Undaunted Protector'), self.c('Fire the Cannons!')
        s = self.scenario(hands=[[cannons], []], boards=[[self.abuelita], [protector, self.geese]], ink=(2, 0))
        s = self.play(s, 'Fire the Cannons!')  # the action's target choice is part of resolve_action
        self.assertEqual(self.target_labels(s), ['John Smith - Undaunted Protector'])
        s = self.scenario(hands=[[cannons], []], boards=[[self.abuelita], [protector, protector, self.geese]], ink=(2, 0))
        s = self.play(s, 'Fire the Cannons!')  # the action's target choice is part of resolve_action
        self.assertEqual(self.target_labels(s), ['John Smith - Undaunted Protector'] * 2)
        # His own player is not restricted.
        s = self.end_turn(self.scenario(hands=[[], [cannons]], boards=[[self.abuelita], [protector, self.geese]], ink=(0, 2)))
        s = self.play(s, 'Fire the Cannons!')  # the action's target choice is part of resolve_action
        self.assertEqual(len(self.target_labels(s)), 3)
        # Abilities too: an opposing Judy Hopps - Helpful Officer must choose him.
        s = self.scenario(hands=[[self.c('Judy Hopps - Helpful Officer')], []], boards=[[damaged(self.abuelita, 2)], [protector, self.geese]], ink=(1, 0))
        self.assertEqual(self.target_labels(self.play(s, 'Judy Hopps - Helpful Officer')), ['John Smith - Undaunted Protector'])

    def test_john_smith_undaunted_protector_requirement_yields_when_he_is_not_a_legal_choice(self):
        """6.7.3.3 'if able': GOT YOU NOW needs 5 strength or more, so the 3-strength John Smith can't be chosen."""
        s = self.scenario(hands=[[self.geese, self.c('Judy Hopps - Always Vigilant')], []],
                          boards=[[], [self.c('John Smith - Undaunted Protector'), self.callaghan]], ink=(6, 0))
        s = self.play(self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese')), 'Judy Hopps - Always Vigilant')
        self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot'])

    def _compass_end(self, deck, challenge=False, pick=None):
        compass = self.c("John Smith's Compass")
        boards = [[compass] + ([self.callaghan] if challenge else []), [exerted(self.geese)] if challenge else []]
        s = self.scenario(boards=boards, decks=[deck, [self.geese] * 3])
        if challenge:
            s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        s = self.step(s, lambda a: a['kind'] == 'end')
        while s.active == 0 and (s.bag or s.pending or s.selection):
            options = self.actions(s)
            s = self.e.step(s, (pick or (lambda o: next((a for a in o if not a.get('condition_false') and not a.get('skip')
                                                          and a['kind'] != 'vm_reveal_decline'), o[0])))(options))
        return s

    def test_john_smiths_compass_your_path_takes_a_cheap_character_or_bottoms_the_card(self):
        """YOUR PATH (no challenge this turn): a character card with cost 3 or less may go to hand; otherwise bottom."""
        s = self._compass_end([self.geese, self.callaghan])
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese'])
        s = self._compass_end([self.callaghan, self.geese])
        self.assertEqual(self.labels(s.players[0].hand), [])
        self.assertEqual(self.labels(s.players[0].deck), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot'])

    def test_john_smiths_compass_named_pocahontas_includes_the_dual_name_card(self):
        """5.2.6 (dual names, Example A): Pocahontas & Meeko (cost 4) is a character named Pocahontas."""
        s = self._compass_end([self.c('Pocahontas & Meeko - Adventurous Friends'), self.geese])
        self.assertEqual(self.labels(s.players[0].hand), ['Pocahontas & Meeko - Adventurous Friends'])

    def test_john_smiths_compass_spinning_arrow_banishes_it_after_a_challenge(self):
        """SPINNING ARROW: a character of yours challenged this turn, so the item is banished and YOUR PATH does nothing."""
        s = self._compass_end([self.geese, self.callaghan], challenge=True)
        self.assertIn("John Smith's Compass", self.labels(s.players[0].discard))
        self.assertEqual(s.players[0].hand, [])


class JoshuaJoustingJudy(AuditBase):
    def test_joshua_sweet_challenged_opponent_chooses_and_discards(self):
        """NO PATIENCE: the challenger's player discards a card of their choice; the trigger still resolves after
        Joshua is banished in the challenge (6.2.3)."""
        s = self.scenario(hands=[[self.geese, self.callaghan], []], boards=[[self.abuelita], [exerted(self.c('Joshua Sweet - Field Surgeon'))]])
        s = self.step(s, lambda a: a['kind'] == 'challenge')
        self.assertEqual(acting_seat(s), 1, "Joshua's player resolves the trigger (chooses the opponent)")
        s = self.step(s, lambda a: a['kind'] == 'resolve')
        self.assertEqual(acting_seat(s), 0, 'the opponent chooses the card')
        self.assertEqual(sorted(a['indices'] for a in self.actions(s) if a['kind'] == 'discard_choice'), [[0], [1]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'discard_choice' and a['indices'] == [1]))
        self.assertEqual(self.labels(s.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail & Amelia - Gossiping Geese'])

    def test_jousting_match_deals_5_only_when_an_ink_drop_paid_for_it(self):
        """1.13.1.2 (ink drops pay toward a cost; the player chooses the split, 4.3.2.4); Ward excluded (8.15.1)."""
        for extra, expected in (({}, 2), ({'drops': 1}, 5)):
            s = self.scenario(hands=[[self.c('Jousting Match')], []], boards=[[], [self.callaghan, self.prince_ali]], ink=(3, 0))
            s.players[0].ink_drops = 1
            s = self.step(s, lambda a: a['kind'] == 'play' and a.get('drops') == extra.get('drops'))
            s = self.step(s, lambda a: a['kind'] == 'resolve_action')
            self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot'])
            s = self.settle(s)
            self.assertEqual(self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage, expected)

    def test_judy_always_vigilant_banishes_5_strength_or_more_after_another_character(self):
        """GOT YOU NOW: limiter '5 or more' includes exactly 5 (6.1.3 Example B); needs another character played this turn."""
        vigilant = self.c('Judy Hopps - Always Vigilant')
        s = self.scenario(hands=[[self.geese, vigilant], []],
                          boards=[[], [self.callaghan, self.c('John Silver - Alien Pirate'), self.abuelita, self.prince_ali]], ink=(6, 0))
        s = self.play(self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese')), 'Judy Hopps - Always Vigilant')
        self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot', 'John Silver - Alien Pirate'])
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), 'may')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'John Silver - Alien Pirate')))
        self.assertNotIn('John Silver - Alien Pirate', self.on_board(s, 1))
        # No other character played this turn (one already in play doesn't count): resolves with no effect (6.2.4).
        s = self.scenario(hands=[[vigilant], []], boards=[[self.geese], [self.callaghan]], ink=(6, 0))
        s = self.settle(self.play(s, 'Judy Hopps - Always Vigilant'))
        self.assertIn('Abigail Callaghan - Seasoned Test Pilot', self.on_board(s, 1))

    def test_judy_day_camp_instructor_inks_top_card_exerted_after_another_character(self):
        """LEND A PAW: top card into the inkwell facedown and exerted (overrides 7.5.2's 'ready')."""
        instructor = self.c('Judy Hopps - Day Camp Instructor')
        s = self.scenario(hands=[[self.geese, instructor], []], ink=(4, 0), decks=[[self.callaghan, self.abuelita], [self.geese]])
        s = self.play(self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese')), 'Judy Hopps - Day Camp Instructor')
        s = self.settle(s, self.accept)
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink), (5, 0))
        self.assertEqual(self.labels(p.deck), ['Abuelita - Loving Grandmother'])
        s = self.scenario(hands=[[instructor], []], ink=(4, 0))
        self.assertEqual(len(self.settle(self.play(s, 'Judy Hopps - Day Camp Instructor'), self.accept).players[0].inkwell), 4)

    def test_judy_helpful_officer_removes_up_to_2_from_chosen_character(self):
        """TO THE RESCUE: any character but an opposing Ward one; the player picks 0 to 2."""
        s = self.scenario(hands=[[self.c('Judy Hopps - Helpful Officer')], []],
                          boards=[[damaged(self.callaghan, 3)], [damaged(self.abuelita, 1), damaged(self.prince_ali, 1)]], ink=(1, 0))
        s = self.play(s, 'Judy Hopps - Helpful Officer')
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        self.assertEqual(sorted(a['amount'] for a in self.actions(s) if a.get('target') == 1), [0, 1, 2])
        s = self.settle(self.step(s, lambda a: a.get('target') == 1 and a.get('amount') == 2))
        self.assertEqual(self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 1)

    def test_judy_lead_detective_detectives_gain_alert_and_resist_2_during_your_turn(self):
        """LATERAL THINKING; 6.1.13.1 (During); 8.2 (Alert: challenge as if Evasive); 8.8.1."""
        s = self.scenario(boards=[[self.c('Judy Hopps - Lead Detective'), self.c('Judy Hopps - Helpful Officer'), self.geese],
                                  [exerted(self.c('Kaa - Secretive Snake'))]])
        officer = self.board(s, 0, 'Judy Hopps - Helpful Officer')
        self.assertEqual(self.e.keywords(s, officer), {'Alert': 1, 'Resist': 2})
        challengers = sorted(a['source'] for a in self.actions(s) if a['kind'] == 'challenge')
        self.assertEqual(challengers, [1, 2], 'the two Detectives can challenge Evasive Kaa, the Geese cannot')
        s = self.end_turn(s)
        self.assertEqual(self.e.keywords(s, self.board(s, 0, 'Judy Hopps - Helpful Officer')), {})

    def test_judy_lead_detective_resist_2_reduces_challenge_damage(self):
        """8.8.1: a Detective challenging a 2-strength character takes 0 during your turn."""
        s = self.scenario(boards=[[self.c('Judy Hopps - Lead Detective'), self.c('Judy Hopps - Helpful Officer')], [exerted(self.geese)]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2))
        self.assertEqual(self.board(s, 0, 'Judy Hopps - Helpful Officer').damage, 0)

    def test_judy_on_the_case_puts_chosen_item_into_its_players_inkwell_exerted(self):
        """HIDDEN CLUES needs another Detective of yours (6.2.4); the item goes to its player's inkwell exerted."""
        on_case, jukebox = self.c('Judy Hopps - On the Case'), self.c('Jukebox')
        s = self.scenario(hands=[[on_case], []], boards=[[self.c('Judy Hopps - Helpful Officer')], [jukebox]], ink=(3, 2))
        s = self.play(s, 'Judy Hopps - On the Case')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 1, 'Jukebox')))
        p1 = s.players[1]
        self.assertEqual((len(p1.inkwell), p1.ready_ink, p1.board), (3, 2, []))
        s = self.scenario(hands=[[on_case], []], boards=[[self.geese], [jukebox]], ink=(3, 0))
        self.assertEqual(self.on_board(self.settle(self.play(s, 'Judy Hopps - On the Case')), 1), ['Jukebox'])

    def test_judy_optimistic_officer_banished_items_player_draws_only_if_banished(self):
        """6.1.5.1 Example C (this card): no banish, no draw; the item's player draws."""
        officer, jukebox, book = self.c('Judy Hopps - Optimistic Officer'), self.c('Jukebox'), self.c('Junior Woodchuck Guidebook')
        s = self.scenario(hands=[[officer], []], boards=[[book], [jukebox]], ink=(3, 0))
        # Rule 1.1.5: the catalog compiles the current printing (id 2093), "you may banish chosen item. If you
        # do, its player draws a card." (unit catalog_current_text): the whole ability is the "may" (6.1.4), so
        # accepting it and choosing the item are one resolve choice (the oldest printing's sentence-level "may"
        # was a separate accept). The expectations are unchanged.
        s = self.play(s, 'Judy Hopps - Optimistic Officer')
        opp = self.settle(self.step(s, lambda a: a['kind'] == 'resolve' and a.get('target') == self.uid_of(s, 1, 'Jukebox')))
        self.assertEqual((len(opp.players[0].hand), len(opp.players[1].hand)), (0, 1))
        own = self.settle(self.step(s, lambda a: a['kind'] == 'resolve' and a.get('target') == self.uid_of(s, 0, 'Junior Woodchuck Guidebook')))
        self.assertEqual((len(own.players[0].hand), len(own.players[1].hand)), (1, 0))
        declined = self.settle(s, self.decline)
        self.assertEqual((len(declined.players[0].hand), len(declined.players[1].hand)), (0, 0))

    def test_judy_snowball_patrol_underdog_only_on_the_second_players_first_turn(self):
        """UNDERDOG: 1 less on the second player's first turn (turn 2); full cost on turn 1 and later turns."""
        patrol = self.c('Judy Hopps - Snowball Patrol')
        s = self.scenario(hands=[[patrol], [patrol]], ink=(1, 1))
        self.assertEqual(self.playable(s, 'Judy Hopps - Snowball Patrol'), [], 'first player, first turn: cost 2')
        s = self.end_turn(s)
        self.assertEqual(self.e.play_cost(s, self.e.cards[patrol]), 1)
        self.assertTrue(self.playable(s, 'Judy Hopps - Snowball Patrol'))
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.e.play_cost(s, self.e.cards[patrol]), 2)

    def test_judy_uncovering_clues_only_a_detective_character_may_be_taken(self):
        """THOROUGH INVESTIGATION: look at 3, may reveal a Detective character card; the rest go to the bottom."""
        clues = self.c('Judy Hopps - Uncovering Clues')
        deck = [self.geese, self.c('Judy Hopps - Helpful Officer'), self.c('Judy Hopps - Optimistic Officer'), self.callaghan]
        s = self.scenario(hands=[[clues], []], ink=(4, 0), decks=[deck, [self.geese]])
        s = self.step(self.play(s, 'Judy Hopps - Uncovering Clues'), lambda a: a['kind'] == 'resolve')
        self.assertEqual([a['index'] for a in self.actions(s) if a['kind'] == 'vm_look_take'], [1], 'Optimistic Officer is no Detective')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_look_take'))
        p = s.players[0]
        self.assertEqual(self.labels(p.hand), ['Judy Hopps - Helpful Officer'])
        self.assertEqual(self.labels(p.deck)[0], 'Abigail Callaghan - Seasoned Test Pilot', 'the other two went to the bottom')
        s = self.scenario(boards=[[clues], []])
        self.assertEqual(self.kinds(self.step(s, lambda a: a['kind'] == 'quest')), ['resolve'], 'quest trigger too (6.2.6)')


class JukeboxAndJulieta(AuditBase):
    @property
    def song(self):  # Keep the Ancient Ways: 2-cost song
        return self.c('Keep the Ancient Ways')

    def _jukebox(self, discard, board_extra, hand_songs=2, ink=4):
        return self.scenario(hands=[[self.song] * hand_songs, []], boards=[[self.c('Jukebox')] + board_extra, []],
                             ink=(ink, 0), discards=[discard, []])

    def test_jukebox_readies_chosen_character_that_then_cannot_quest(self):
        """ON REPEAT: the song has the same name as another card in your discard; 'If you do, they can't quest'
        (6.1.5.1). The readied character can still sing: the restriction is on questing only."""
        s = self._jukebox([self.song], [exerted(self.abuelita)])
        s = self.step(self.play(s, 'Keep the Ancient Ways'), lambda a: a['kind'] == 'resolve_action')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), 'may')
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abuelita - Loving Grandmother')))
        abuelita = self.board(s, 0, 'Abuelita - Loving Grandmother')
        self.assertTrue(abuelita.ready)
        self.assertFalse(any(a['kind'] == 'quest' for a in self.actions(s)))
        self.assertTrue(any(a['kind'] == 'sing' and a['source'] == abuelita.uid for a in self.actions(s)))

    def test_jukebox_once_per_turn_and_a_declined_use_does_not_spend_it(self):
        """6.1.13.2 and 6.1.4 (B1): only a fully resolved use counts."""
        s = self._jukebox([self.song], [exerted(self.abuelita), exerted(self.geese)])
        s = self.step(self.play(s, 'Keep the Ancient Ways'), lambda a: a['kind'] == 'resolve_action')
        used = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abuelita - Loving Grandmother')))
        used = self.step(self.play(used, 'Keep the Ancient Ways'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.actions(used), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        declined = self.settle(s, self.decline)
        declined = self.step(self.play(declined, 'Keep the Ancient Ways'), lambda a: a['kind'] == 'resolve_action')
        self.assertTrue(any(a.get('target') is not None for a in self.actions(declined)))

    def test_jukebox_two_copies_each_use_their_own_once(self):
        """6.1.13.2: 'each ability checks independently'; both copies trigger on one song, neither on the next."""
        jukebox = self.c('Jukebox')
        s = self.scenario(hands=[[self.song, self.song], []], boards=[[jukebox, jukebox, exerted(self.abuelita), exerted(self.geese)], []],
                          ink=(4, 0), discards=[[self.song], []])
        s = self.step(self.play(s, 'Keep the Ancient Ways'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(len(s.bag), 2)
        s = self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abuelita - Loving Grandmother'))
        s = self.settle(self.step(s, lambda a: a.get('target') == self.uid_of(s, 0, 'Abigail & Amelia - Gossiping Geese')))
        self.assertTrue(all(b.ready for b in s.players[0].board))
        s = self.step(self.play(s, 'Keep the Ancient Ways'), lambda a: a['kind'] == 'resolve_action')
        self.assertTrue(all(a.get('limit_reached') for a in self.actions(s)))

    def test_jukebox_needs_another_same_name_card_and_counts_a_sung_song(self):
        """The played song itself is not 'another card' (6.2.4: no effect); singing a song is playing it (5.4.4.2: an alternate cost to play it)."""
        s = self._jukebox([], [exerted(self.abuelita)], hand_songs=1, ink=2)
        s = self.step(self.play(s, 'Keep the Ancient Ways'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self._jukebox([self.song], [exerted(self.abuelita), self.geese], hand_songs=1, ink=0)
        s = self.step(self.step(s, lambda a: a['kind'] == 'sing'), lambda a: a['kind'] == 'resolve_action')
        self.assertIn('Abigail & Amelia - Gossiping Geese', self.target_labels(s), 'the exerted singer can be readied')

    def test_julieta_caring_baker_heals_1_from_character_or_location(self):
        """RESTORING RECIPE: 'chosen character or location', any player's, except an opposing Ward character."""
        stadium = self.c('Khan Stadium - State of the Art')
        s = self.scenario(hands=[[self.c('Julieta Madrigal - Caring Baker')], []],
                          boards=[[damaged(stadium, 2)], [damaged(self.geese, 1), damaged(self.prince_ali, 1), damaged(stadium, 1)]], ink=(1, 0))
        s = self.play(s, 'Julieta Madrigal - Caring Baker')
        self.assertEqual(sorted(set(self.target_labels(s))), ['Abigail & Amelia - Gossiping Geese', 'Julieta Madrigal - Caring Baker',
                                                               'Khan Stadium - State of the Art'])
        self.assertEqual(max(a.get('amount', 0) for a in self.actions(s)), 1)
        s = self.scenario(boards=[[self.c('Julieta Madrigal - Caring Baker'), damaged(self.abuelita, 2)], []])
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1)
        s = self.settle(self.step(s, lambda a: a.get('target') == 2 and a.get('amount') == 1))
        self.assertEqual(self.board(s, 0, 'Abuelita - Loving Grandmother').damage, 1)

    def test_julieta_excellent_cook_draw_only_if_damage_was_removed(self):
        """SIGNATURE RECIPE: 'If you removed damage this way, you may draw a card.'"""
        s = self.scenario(hands=[[self.c('Julieta Madrigal - Excellent Cook')], []], boards=[[damaged(self.abuelita, 2)], []], ink=(3, 0))
        s = self.play(s, 'Julieta Madrigal - Excellent Cook')
        healed = self.step(s, lambda a: a.get('target') == 1 and a.get('amount') == 2)
        self.assertEqual(self.kinds(healed), ['vm_optional'], 'may draw')
        self.assertEqual(len(self.settle(healed, self.accept).players[0].hand), 1)
        self.assertEqual(len(self.settle(healed, self.decline).players[0].hand), 0)
        nothing = self.settle(self.step(s, lambda a: a.get('target') == 1 and a.get('amount') == 0), self.accept)
        self.assertEqual(len(nothing.players[0].hand), 0)

    def _arepas_turn(self, board_extra):
        s = self.scenario(boards=[[self.c("Julieta's Arepas")] + board_extra, [damaged(self.geese, 1)]])
        return self.step(self.end_turn(s), lambda a: a['kind'] == 'end')

    def test_julietas_arepas_flavorful_cure_needs_a_madrigal(self):
        """3.2.1.4 / 3.2.2.3: the start-of-turn trigger; 6.2.4: 'if you have a Madrigal character in play'.
        Any character can be chosen, including an opposing one."""
        s = self._arepas_turn([self.c('Julieta Madrigal - Caring Baker'), damaged(self.callaghan, 3)])
        self.assertEqual(sorted(a['amount'] for a in self.actions(s) if a.get('target') == 3), [0, 1, 2])
        self.assertTrue(any(a.get('target') == 4 and a.get('amount') == 1 for a in self.actions(s)), 'the opposing Geese')
        s = self.settle(self.step(s, lambda a: a.get('target') == 3 and a.get('amount') == 2))
        self.assertEqual(self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 1)
        s = self._arepas_turn([damaged(self.callaghan, 3)])
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_julietas_arepas_that_did_the_trick_gains_lore_only_after_removing_damage(self):
        """THAT DID THE TRICK: ⟳ — 'If you removed damage from a character this turn, gain 1 lore.'"""
        s = self._arepas_turn([self.c('Julieta Madrigal - Caring Baker'), damaged(self.callaghan, 3)])
        healed = self.settle(self.step(s, lambda a: a.get('target') == 3 and a.get('amount') == 2))
        healed = self.settle(self.step(healed, lambda a: a['kind'] == 'activate'))
        self.assertEqual(healed.players[0].lore, 1)
        self.assertFalse(self.board(healed, 0, "Julieta's Arepas").ready)
        opposing = self.settle(self.step(s, lambda a: a.get('target') == 4 and a.get('amount') == 1))
        self.assertEqual(self.settle(self.step(opposing, lambda a: a['kind'] == 'activate')).players[0].lore, 1, 'from a character: any')
        none = self.settle(self.step(s, lambda a: a.get('target') == 3 and a.get('amount') == 0))
        self.assertEqual(self.settle(self.step(none, lambda a: a['kind'] == 'activate')).players[0].lore, 0)


class JumbaToKida(AuditBase):
    def test_jumba_costs_1_less_per_character_you_have_in_play(self):
        """WELCOMING CROWD: your characters only (not items, locations or opposing characters)."""
        jumba = self.c('Jumba Jookiba - Prolific Inventor')
        for mine, cost in (([], 8), ([self.geese, self.geese, self.abuelita], 5),
                           ([self.geese, self.c('Khan Stadium - State of the Art'), self.c('Jukebox')], 7)):
            s = self.scenario(hands=[[jumba], []], boards=[mine, [self.geese, self.geese]], ink=(8, 0))
            self.assertEqual(self.e.play_cost(s, self.e.cards[jumba]), cost)
        s = self.scenario(hands=[[jumba], []], boards=[[self.geese, self.geese, self.abuelita], []], ink=(4, 0))
        self.assertEqual(self.playable(s, 'Jumba Jookiba - Prolific Inventor'), [])

    def test_jumba_quest_may_remove_all_damage_from_chosen_character(self):
        """I AM HELPING: all damage; Ward excluded."""
        s = self.scenario(boards=[[self.c('Jumba Jookiba - Prolific Inventor'), damaged(self.callaghan, 5)], [damaged(self.prince_ali, 1)]])
        s = self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1)
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual(self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 0)

    def test_junior_woodchuck_guidebook_costs_exert_1_ink_and_banish(self):
        """1.5.3 / 4.4: all three costs paid in full; usable the turn it's played (items aren't drying)."""
        book = self.c('Junior Woodchuck Guidebook')
        s = self.scenario(boards=[[book], []], ink=(1, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'activate'))
        p = s.players[0]
        self.assertEqual((len(p.hand), p.ready_ink, p.board), (2, 0, []))
        self.assertEqual(self.labels(p.discard), ['Junior Woodchuck Guidebook'])
        self.assertFalse([a for a in self.actions(self.scenario(boards=[[book], []], ink=(0, 0))) if a['kind'] == 'activate'])
        s = self.settle(self.play(self.scenario(hands=[[book], []], ink=(3, 0)), 'Junior Woodchuck Guidebook'))
        self.assertTrue([a for a in self.actions(s) if a['kind'] == 'activate'])

    def test_kanga_peaceful_gatherer_extra_help_while_a_card_is_under_her(self):
        """EXTRA HELP (6.1.13.5 While) with Boost 2 (8.4.1)."""
        s = self.scenario(boards=[[self.c('Kanga - Peaceful Gatherer')], []], ink=(2, 0))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Kanga - Peaceful Gatherer'), 'lore', s), 2)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'boost'))
        self.assertEqual(self.e.stat(self.board(s, 0, 'Kanga - Peaceful Gatherer'), 'lore', s), 3)
        self.assertEqual(self.settle(self.step(s, lambda a: a['kind'] == 'quest')).players[0].lore, 3)

    def test_kashekim_inks_top_card_ready_after_two_cards_reached_your_discard(self):
        """STRENGTH IN MEMORY: 6.2.4 condition at resolution; 7.5.2: cards enter the inkwell ready unless stated."""
        cannons = self.c('Fire the Cannons!')

        def end_after(actions_played):
            s = self.scenario(hands=[[cannons, cannons], []], boards=[[self.c('Kashekim - Wise King')], [self.callaghan]], ink=(2, 0),
                              decks=[[self.abuelita, self.geese], [self.geese] * 3])
            for _ in range(actions_played):
                s = self.settle(self.play(s, 'Fire the Cannons!'))
            return self.step(s, lambda a: a['kind'] == 'end')
        s = end_after(2)
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), 'may')
        s = self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip'))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (3, 1))
        self.assertEqual(self.actions(end_after(1)), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_keep_the_ancient_ways_stops_opponents_actions_items_and_songs_until_your_next_turn(self):
        """6.1.13.3 (Until); singing a song is playing it, so it can't be sung either."""
        song, cannons, book = self.c('Keep the Ancient Ways'), self.c('Fire the Cannons!'), self.c('Junior Woodchuck Guidebook')
        s = self.scenario(hands=[[song, cannons], [cannons, book, self.geese, song]], boards=[[], [self.abuelita]], ink=(4, 5))
        s = self.settle(self.play(s, 'Keep the Ancient Ways'))
        self.assertTrue(self.playable(s, 'Fire the Cannons!'), 'its own player is not affected')
        s = self.end_turn(s)
        hand = s.players[1].hand
        playable = {self.e.cards[hand[a['index']]]['label'] for a in self.actions(s) if a['kind'] == 'play'}
        self.assertEqual(playable, {'Abigail & Amelia - Gossiping Geese'})
        self.assertFalse([a for a in self.actions(s) if a['kind'] in ('sing', 'begin_singing')])
        s = self.end_turn(self.end_turn(s))
        hand = s.players[1].hand
        playable = {self.e.cards[hand[a['index']]]['label'] for a in self.actions(s) if a['kind'] == 'play'}
        self.assertTrue({'Fire the Cannons!', 'Junior Woodchuck Guidebook', 'Keep the Ancient Ways'} <= playable)

    def test_kevin_quests_then_goes_to_the_top_of_your_deck(self):
        """BACK TO THE NEST: the lore is gained, then the card is put on top of the deck (1.9.6: its damage is gone)."""
        s = self.scenario(boards=[[damaged(self.c('Kevin - Flightless Bird'), 2)], []], decks=[[self.geese], [self.geese]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest'))
        p = s.players[0]
        self.assertEqual((p.lore, p.board), (3, []))
        self.assertEqual(self.labels(p.deck), ['Kevin - Flightless Bird', 'Abigail & Amelia - Gossiping Geese'])

    def test_khan_industries_characters_here_cannot_be_challenged(self):
        """HIGH SECURITY (6.1.13.5 'while here'); the location itself can still be challenged."""
        s = self.scenario(boards=[[self.callaghan], [self.c('Khan Industries - Greenway Landmark'),
                                                     exerted(self.geese, location=2), exerted(self.abuelita)]])
        targets = sorted(a['target'] for a in self.actions(s) if a['kind'] == 'challenge')
        self.assertEqual(targets, [2, 4])
        # A Bodyguard there can't be challenged, so 8.3.3's 'if able' lets the challenger pick another character.
        s = self.scenario(boards=[[self.callaghan], [self.c('Khan Industries - Greenway Landmark'),
                                                     exerted(self.c('John Smith - Undaunted Protector'), location=2), exerted(self.geese)]])
        targets = sorted(a['target'] for a in self.actions(s) if a['kind'] == 'challenge')
        self.assertEqual(targets, [2, 4])

    def test_khan_stadium_characters_get_plus_2_strength_while_here(self):
        """BIG SHOW (6.1.13.5 Example B shape)."""
        s = self.scenario(boards=[[self.c('Khan Stadium - State of the Art'), damaged(self.geese, 0, location=1), self.abuelita],
                                  [exerted(self.callaghan)]])
        self.assertEqual(self.e.stat(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese'), 'strength', s), 4)
        self.assertEqual(self.e.stat(self.board(s, 0, 'Abuelita - Loving Grandmother'), 'strength', s), 3)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2))
        self.assertEqual(self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage, 4)

    def test_khan_transport_delivery_draws_and_gives_an_ink_drop(self):
        """6.1.2: each sentence resolves as much as possible; the drop stays (1.13.1.2)."""
        s = self.scenario(hands=[[self.c('Khan Transport Delivery')], []], ink=(2, 0), decks=[[self.abuelita], [self.geese]])
        s = self.settle(self.play(s, 'Khan Transport Delivery'))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].ink_drops), (['Abuelita - Loving Grandmother'], 1))
        s = self.scenario(hands=[[self.c('Khan Transport Delivery')], []], ink=(2, 0), decks=[[], [self.geese]])
        self.assertEqual(self.settle(self.play(s, 'Khan Transport Delivery')).players[0].ink_drops, 1, 'empty deck: still the drop')

    def test_kida_crystal_scion_each_player_may_ink_up_to_5_from_discard_exerted(self):
        """FLOOD OF POWER: up to 5 each, facedown and exerted; each player picks their own cards."""
        s = self.scenario(hands=[[self.c('Kida - Crystal Scion')], []], ink=(10, 0), discards=[[self.geese] * 6, [self.abuelita] * 3])
        s = self.step(self.play(s, 'Kida - Crystal Scion'), lambda a: a['kind'] == 'resolve')
        self.assertTrue(any(a['kind'] == 'vm_zone_finish' for a in self.actions(s)), 'may: zero is allowed')
        seats = []
        while s.bag or s.pending or s.selection:
            seats.append(acting_seat(s))
            s = self.e.step(s, next((a for a in self.actions(s) if a['kind'] == 'vm_zone_pick'), self.actions(s)[0]))
        self.assertEqual(sorted(set(seats)), [0, 1], 'each player picks from their own discard')
        p0, p1 = s.players
        self.assertEqual((len(p0.inkwell), p0.ready_ink, len(p0.discard)), (15, 2, 1), 'at most 5; the new ink is exerted')
        self.assertEqual((len(p1.inkwell), p1.ready_ink, len(p1.discard)), (3, 0, 0))

    def test_kida_crystal_scion_the_path_revealed_costs_7_and_keeps_one_of_two(self):
        """THE PATH REVEALED: 7 ⬡ paid in full (1.5.3); no ⟳, so usable the turn she is played."""
        kida = self.c('Kida - Crystal Scion')
        s = self.scenario(boards=[[kida], []], ink=(7, 0), decks=[[self.geese, self.callaghan, self.abuelita], [self.geese]])
        s = self.step(self.step(s, lambda a: a['kind'] == 'activate'), lambda a: a['kind'] == 'resolve_action')
        self.assertEqual([a['index'] for a in self.actions(s) if a['kind'] == 'vm_reveal_take'], [0, 1])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_reveal_take' and a['index'] == 1))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(s.players[0].deck), ['Abuelita - Loving Grandmother', 'Abigail & Amelia - Gossiping Geese'])
        self.assertFalse([a for a in self.actions(self.scenario(boards=[[kida], []], ink=(6, 0))) if a['kind'] == 'activate'])
        s = self.settle(self.play(self.scenario(hands=[[kida], []], ink=(15, 0)), 'Kida - Crystal Scion'))
        self.assertTrue([a for a in self.actions(s) if a['kind'] == 'activate'])


if __name__ == '__main__':
    unittest.main()
