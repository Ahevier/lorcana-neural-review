"""Audit batch 05: Core cards from Chief Tui - Weaving a Tale to Cruella De Vil - Fashionable Cruiser.

One test per ability whose Python behaviour was checked against the printed text and the official
rules (references/rules-2026-10.txt). Keyword mechanics are audited separately and are not pinned here.
Run from the lab root (python3 -B -m unittest audit_tests.test_audit_05) so that `engine` and
`planner` import the lab's modules.

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest

from planner.match import engine_and_cards
from card_identity import physical_cards


class Batch05(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, _ = engine_and_cards()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}
        cls.filler = cls.by['Dr. Sara Bellum - Head of Research']        # deck filler, never played
        cls.big = cls.by['Abigail Callaghan - Seasoned Test Pilot']       # vanilla 5-cost 7/6
        cls.abuelita = cls.by['Abuelita - Loving Grandmother']            # vanilla 3-cost 3/3
        cls.bagheera = cls.by['Bagheera - Cautious Explorer']             # vanilla 3-cost 4/4
        cls.kaa = cls.by['Kaa - Suspicious Serpent']                      # Ward
        cls.lantern = cls.by['Lantern']                                   # an item
        cls.agrabah = cls.by['Agrabah - Marketplace']                     # a location

    # ---- helpers -------------------------------------------------------------------------
    def c(self, label):
        return self.by[label]

    def acts(self, s):
        return self.e.legal_actions(s)

    def label(self, cid):
        return self.e.cards[cid]['label']

    def names(self, cards):
        return [self.label(c) for c in cards]

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), discards=None):
        e = self.e
        s = e.scenario(hands=hands, boards=boards, decks=decks or [[self.filler] * 5, [self.filler] * 5], ink=ink)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [e._physical(s, cid) for cid in cards]
            s.initial_counts = e.inventory(s)
            s.initial_physical = sorted(card.instance for card in physical_cards(s))
        return s

    def play(self, s, cid):
        action = next(a for a in self.acts(s) if a['kind'] == 'play' and not a.get('exerted')
                      and s.players[s.active].hand[a['index']] == cid)
        return self.e.step(s, action)

    def can_play(self, s, cid):
        return any(a['kind'] == 'play' and s.players[s.active].hand[a['index']] == cid for a in self.acts(s))

    def settle(self, s):
        while s.selection or s.bag or s.pending:
            s = self.e.step(s, next(a for a in self.acts(s) if not a.get('skip') and a.get('accept') is not False))
        return s

    def accept(self, s):
        return self.e.step(s, next(a for a in self.acts(s) if not a.get('skip')))

    def decline(self, s):
        return self.e.step(s, next(a for a in self.acts(s) if a.get('skip')))

    def pick(self, s, **fields):
        return self.e.step(s, next(a for a in self.acts(s) if all(a.get(k) == v for k, v in fields.items())))

    def targets(self, s):
        return sorted({a['target'] for a in self.acts(s) if a.get('target') is not None})

    # ---- Chief Tui - Weaving a Tale -------------------------------------------------------
    def test_chief_tui_once_during_your_turn_look_and_bottom_then_spent(self):
        """AND THEN...: "Once during your turn, whenever a card is put into your inkwell, look at the top
        card of your deck. You may put it on either the top or the bottom of your deck." The bottom is a
        full resolution, so a second card inked that turn finds it spent (6.1.13.2). On the opponent's
        turn a card put into your inkwell doesn't trigger it ("during your turn", 6.1.13.1)."""
        tui = self.c('Chief Tui - Weaving a Tale')
        s = self.scenario(hands=[[self.filler, self.filler], []], boards=[[tui], []],
                          decks=[[self.big, self.filler, self.filler, self.filler], [self.filler] * 3])
        s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'ink'))
        s = self.accept(s)
        self.assertEqual({a.get('destination') for a in self.acts(s)}, {'top', 'bottom'})
        s = self.settle(self.pick(s, kind='vm_reveal_place', destination='bottom'))
        self.assertEqual(self.label(s.players[0].deck[-1]), self.label(self.big))
        s.players[0].inked, s.players[0].inked_count = False, 0   # a second ink this turn (as if allowed)
        s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'ink'))
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        # Opponent's turn: Clarabelle banishes my Lantern, I ramp a card; Chief Tui stays silent.
        clara = self.c('Clarabelle - Out for a Stroll')
        s = self.scenario(hands=[[], [clara]], boards=[[tui, self.lantern], []], ink=(0, 6))
        s.active, s.turn = 1, 2
        s = self.settle(self.pick(self.play(s, clara), target=2))
        self.assertEqual(len(s.players[0].inkwell), 1)
        self.assertFalse(s.bag)

    # ---- Chip - Retrieval Expert ----------------------------------------------------------
    def test_chip_retrieval_expert_returns_a_character_card_with_4_willpower_or_more(self):
        """THERE YOU ARE!: "When you play this character, you may return a character card with 4 ⛉ or
        more from your discard to your hand." Only character cards with printed willpower 4+ qualify;
        an item or a 3-willpower character doesn't; the "may" can be declined (6.1.4)."""
        chip = self.c('Chip - Retrieval Expert')
        s = self.scenario(hands=[[chip], []], ink=(4, 0),
                          discards=[[self.abuelita, self.bagheera, self.lantern, self.big], []])
        s = self.play(s, chip)
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.accept(s)
        self.assertEqual([a['index'] for a in self.acts(s)], [1, 3])
        s = self.settle(self.pick(s, kind='vm_zone_pick', index=1))
        self.assertEqual(self.names(s.players[0].hand), ['Bagheera - Cautious Explorer'])

    def test_chip_retrieval_expert_friendly_assist_your_dales_get_plus_1_willpower(self):
        """FRIENDLY ASSIST: "Your characters named Dale get +1 ⛉." Static (6.4); an opposing Dale and
        Chip himself are unaffected."""
        chip, dale = self.c('Chip - Retrieval Expert'), self.c('Dale - Excited Friend')
        s = self.scenario(boards=[[chip, dale], [dale]])
        stat = lambda seat, i: self.e.stat(s.players[seat].board[i], 'willpower', s)
        self.assertEqual((stat(0, 0), stat(0, 1), stat(1, 0)), (4, 7, 6))

    # ---- Chip - Team Player ---------------------------------------------------------------
    def test_chip_team_player_draws_only_with_another_4_willpower_character(self):
        """RANGER RESOURCEFULNESS: "When you play this character, if you have another character with 4 ⛉
        or more in play, you may draw a card." The "if" is checked as it resolves (6.2.4); Chip himself
        (7 willpower) and an opposing 4-willpower character don't count ("another", "you have")."""
        team = self.c('Chip - Team Player')
        for mine, theirs, expect in (([], [self.bagheera], False), ([self.abuelita], [], False), ([self.bagheera], [], True)):
            s = self.play(self.scenario(hands=[[team], []], boards=[mine, theirs], ink=(6, 0)), team)
            self.assertEqual(any(a.get('skip') for a in self.acts(s)), expect)
            s = self.settle(s)
            self.assertEqual(len(s.players[0].hand), 1 if expect else 0)

    # ---- Chomp! ---------------------------------------------------------------------------
    def test_chomp_deals_2_to_a_chosen_damaged_character_never_an_opposing_ward(self):
        """Chomp!: "Deal 2 damage to chosen damaged character." Undamaged characters can't be chosen;
        an opposing character with Ward can't be chosen (8.15.1); your own damaged character can."""
        chomp = self.c('Chomp!')
        s = self.scenario(hands=[[chomp], []], ink=(1, 0),
                          boards=[[{'card': self.abuelita, 'damage': 1}, self.abuelita],
                                  [{'card': self.big, 'damage': 1}, {'card': self.kaa, 'damage': 1}, self.big]])
        s = self.play(s, chomp)
        self.assertEqual(self.targets(s), [1, 3])
        s = self.settle(self.pick(s, target=3))
        self.assertEqual(s.players[1].board[0].damage, 3)

    # ---- Christopher Robin - Hunny Sage ---------------------------------------------------
    def test_christopher_robin_hunny_sage_lets_other_hunny_characters_in_regardless_of_ink(self):
        """GATHER THE PARTY: "You can have other Hunny characters in your deck regardless of ink type."
        Rule 1.10.1.3 uses this card: an Amethyst/Sapphire deck may add Amber Rabbit - Hunny Paladin,
        but not an Amber non-Hunny card, and not without Christopher Robin."""
        cr, rabbit = self.c('Christopher Robin - Hunny Sage'), self.c('Rabbit - Hunny Paladin')
        pool = lambda color: [cid for cid, c in self.e.cards.items() if c['colors'] == [color]
                              and c['type'] == 'Character' and 'Hunny' not in c['classifications']]
        ame, sap, amber = pool('Amethyst'), pool('Sapphire'), pool('Amber')
        four = lambda cards: [cid for cid in cards for _ in range(4)]
        base = four([cr] + ame[:7] + sap[:6])
        self.assertEqual(self.e.validate_deck(base + four([rabbit])), [])
        self.assertEqual(self.e.validate_deck(base + four([amber[0]])), ['more than two ink colors'])
        self.assertEqual(self.e.validate_deck(four(ame[:8] + sap[:6]) + four([rabbit])), ['more than two ink colors'])

    def test_christopher_robin_hunny_sage_searches_for_a_hunny_card_and_shuffles_if_found(self):
        """MAGICAL SUMMONS: "… you may search your deck for a Hunny card, reveal it, and put it in your
        hand. If you do, shuffle your deck." Any Hunny card (item, location, character); revealed; the
        shuffle only follows a card found (6.1.5.1)."""
        cr = self.c('Christopher Robin - Hunny Sage')
        book, camp = self.c('Big Book of Hunny'), self.c('Hundred Acre Wood - Hunny Campsite')
        s = self.scenario(hands=[[cr], []], ink=(6, 0), decks=[[self.filler, book, self.filler, camp], [self.filler] * 3])
        s = self.accept(self.play(s, cr))
        self.assertEqual([a.get('index') for a in self.acts(s)], [1, 3, None])
        found = self.settle(self.pick(s, kind='vm_reveal_search_take', index=1))
        self.assertEqual(self.names(found.players[0].hand), ['Big Book of Hunny'])
        self.assertIn({'event': 'reveal', 'player': 0, 'card': book}, found.public_events)
        self.assertEqual(found.shuffle_counter, 1)
        missed = self.settle(self.pick(s, kind='vm_reveal_search_fail'))
        self.assertEqual(missed.shuffle_counter, 0)

    # ---- Christopher Robin - Joining the Fun ----------------------------------------------
    def test_christopher_robin_joining_the_fun_underdog_only_on_the_second_players_first_turn(self):
        """UNDERDOG: "If this is your first turn and you're not the first player, you pay 1 ⬡ less to play
        this character." A payment modifier (1.5.4): cost 2 is paid with 1 ink on turn 2 by the second
        player only."""
        crj = self.c('Christopher Robin - Joining the Fun')
        for turn, active, playable in ((2, 1, True), (1, 0, False), (3, 0, False), (4, 1, False)):
            s = self.scenario(hands=[[crj], [crj]], ink=(1, 1))
            s.turn, s.active, s.starting_player = turn, active, 0
            self.assertEqual(self.can_play(s, crj), playable, (turn, active))

    # ---- Cinderella - Dream Come True -----------------------------------------------------
    def test_cinderella_dream_come_true_inks_any_hand_card_ready_to_draw_after_a_princess(self):
        """WHATEVER YOU WISH FOR: "At the end of your turn, if you played a Princess character this turn,
        you may put a card from your hand into your inkwell facedown to draw a card." An effect may ink a
        card without the inkwell symbol (7.5.6); it enters ready (7.5.2) and isn't the turn's ink (4.2.3.2).
        With no Princess played the "if" is false (6.2.4)."""
        dct, aurora = self.c('Cinderella - Dream Come True'), self.c('Aurora - Regal Princess')
        diablo = self.c('Diablo - Watchful Raven')                      # uninkable
        s = self.scenario(hands=[[aurora, diablo], []], boards=[[dct], []], ink=(2, 0))
        s = self.e.step(self.settle(self.play(s, aurora)), {'kind': 'end'})
        s = self.settle(self.pick(self.accept(s), kind='vm_zone_pick', index=0))
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (3, 1))
        self.assertEqual(self.names(s.players[0].hand), [self.label(self.filler)])
        self.assertFalse(s.players[0].inked)
        s = self.scenario(hands=[[self.abuelita], []], boards=[[dct], []], ink=(3, 0))
        s = self.e.step(self.settle(self.play(s, self.abuelita)), {'kind': 'end'})
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ---- Cinderella - Gentle and Kind -----------------------------------------------------
    def test_cinderella_gentle_and_kind_removes_up_to_3_damage_from_a_chosen_princess(self):
        """A WONDERFUL DREAM: "⟳ — Remove up to 3 damage from chosen Princess character." Any Princess
        (an opposing one too, but not one with Ward, 8.15.1); "up to" includes 0 (6.1.3); the exert cost
        needs a dry character (1.7.5)."""
        gk, aurora = self.c('Cinderella - Gentle and Kind'), self.c('Aurora - Regal Princess')
        tranquil = self.c('Aurora - Tranquil Princess')                 # Princess with Ward
        s = self.scenario(boards=[[gk, {'card': aurora, 'damage': 1}, {'card': self.abuelita, 'damage': 2}],
                                  [{'card': aurora, 'damage': 2}, {'card': tranquil, 'damage': 2}]])
        s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'activate'))
        self.assertEqual(self.targets(s), [1, 2, 4])
        self.assertEqual(sorted(a['amount'] for a in self.acts(s) if a['target'] == 4), [0, 1, 2])
        s = self.settle(self.pick(s, target=4, amount=2))
        self.assertEqual((s.players[1].board[0].damage, s.players[0].board[0].ready), (0, False))
        wet = self.scenario(boards=[[{'card': gk, 'dry': False}], []])
        self.assertFalse(any(a['kind'] == 'activate' for a in self.acts(wet)))

    # ---- Cinderella - Homespun Dressmaker -------------------------------------------------
    def test_cinderella_homespun_dressmaker_must_put_the_looked_at_card_on_top_or_bottom(self):
        """DISCERNING EYE: "When you play this character, look at the top card of your deck. Put it on
        either the top or the bottom of your deck." No "may": no skip; the look is private (7.1.3)."""
        hd = self.c('Cinderella - Homespun Dressmaker')
        s = self.scenario(hands=[[hd], []], ink=(2, 0), decks=[[self.big, self.filler, self.filler], [self.filler] * 3])
        s = self.play(s, hd)
        self.assertFalse(any(a.get('skip') for a in self.acts(s)))
        s = self.pick(self.accept(s), kind='vm_look_finish')
        self.assertEqual(self.acts(s), [{'kind': 'vm_look_either', 'bottom': False}, {'kind': 'vm_look_either', 'bottom': True}])
        s = self.settle(self.pick(s, kind='vm_look_either', bottom=True))
        self.assertEqual(self.label(s.players[0].deck[-1]), self.label(self.big))
        self.assertEqual(s.public_events, [])

    # ---- Cinderella - Resourceful Traveler ------------------------------------------------
    def test_cinderella_resourceful_traveler_ramps_top_card_exerted_after_another_character(self):
        """THIS AND THAT: "Whenever this character quests, if you played another character this turn, you
        may put the top card of your deck into your inkwell facedown and exerted." An item doesn't count;
        the "if" is checked on resolution (6.2.4)."""
        rt = self.c('Cinderella - Resourceful Traveler')
        for card, ramps in ((self.abuelita, True), (self.lantern, False)):
            s = self.scenario(hands=[[card], []], boards=[[rt], []], ink=(3, 0), decks=[[self.big, self.filler], [self.filler]])
            s = self.e.step(self.settle(self.play(s, card)), {'kind': 'quest', 'source': 1})
            self.assertEqual(any(a.get('skip') for a in self.acts(s)), ramps)
            ready = s.players[0].ready_ink
            s = self.settle(s)
            self.assertEqual(len(s.players[0].inkwell), 4 if ramps else 3)
            self.assertEqual(s.players[0].ready_ink, ready)             # entered exerted

    # ---- Cinderella - Unintentional Icon --------------------------------------------------
    def test_cinderella_unintentional_icon_one_card_top_or_bottom_the_other_inked_exerted(self):
        """BESPOKE DESIGN: "At the end of your turn, you may look at the top 2 cards of your deck. Put one
        on either the top or the bottom of your deck and the other into your inkwell facedown and
        exerted." A "may" (6.1.4)."""
        ui = self.c('Cinderella - Unintentional Icon')
        s = self.scenario(boards=[[ui], []], decks=[[self.big, self.abuelita, self.filler, self.filler], [self.filler] * 3])
        s = self.e.step(s, {'kind': 'end'})
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.accept(s)
        self.assertEqual({(a['index'], a['destination']) for a in self.acts(s)},
                         {(0, 'top'), (0, 'bottom'), (1, 'top'), (1, 'bottom')})
        s = self.settle(self.pick(s, kind='vm_reveal_deck_either', index=0, destination='top'))
        self.assertEqual(self.label(s.players[0].deck[0]), self.label(self.big))
        self.assertEqual(self.names(s.players[0].inkwell), ['Abuelita - Loving Grandmother'])
        self.assertEqual(s.players[0].ready_ink, 0)

    # ---- Circle of Life -------------------------------------------------------------------
    def test_circle_of_life_plays_a_character_from_discard_for_free_never_by_shift(self):
        """Circle of Life: "Play a character from your discard for free." Mandatory; only characters;
        "for free" ignores costs and excludes Shift (6.1.7, 1.5.5.3); the played character's triggers
        wait until the action has resolved (6.1.7)."""
        col = self.c('Circle of Life')
        champion, big_dog = self.c('Copper - Champion of the Forest'), self.c('Copper - Big Dog')
        hd = self.c('Cinderella - Homespun Dressmaker')
        s = self.scenario(hands=[[col], []], boards=[[big_dog], []], ink=(8, 0), discards=[[champion, hd, self.lantern], []])
        s = self.e.step(self.play(s, col), {'kind': 'resolve_action', 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_play_free', 'index': 0, 'exerted': False},
                                        {'kind': 'vm_play_free', 'index': 1, 'exerted': False}])
        played = self.pick(s, kind='vm_play_free', index=0)
        self.assertEqual(self.names([b.card for b in played.players[0].board]), ['Copper - Big Dog', 'Copper - Champion of the Forest'])
        self.assertEqual(played.players[0].board[0].under, [])
        s = self.pick(s, kind='vm_play_free', index=1)
        self.assertEqual((len(s.bag), self.label(s.players[0].discard[-1])), (1, 'Circle of Life'))

    # ---- Clarabelle - Out for a Stroll ----------------------------------------------------
    def test_clarabelle_banishes_chosen_item_and_its_player_ramps_exerted(self):
        """IMPROVE THE VIEW: "… you may banish chosen item. If you do, its player puts the top card of their
        deck into their inkwell facedown and exerted." The item's player ramps (6.1.5.1, Judy Hopps
        example); declining does nothing."""
        clara = self.c('Clarabelle - Out for a Stroll')
        s = self.scenario(hands=[[clara], []], boards=[[self.lantern], [self.lantern]], ink=(6, 2),
                          decks=[[self.filler] * 3, [self.big, self.filler]])
        s = self.play(s, clara)
        self.assertEqual(self.targets(s), [1, 2])
        theirs = self.settle(self.pick(s, target=2))
        self.assertEqual((len(theirs.players[1].inkwell), theirs.players[1].ready_ink), (3, 2))
        self.assertEqual(self.names(theirs.players[1].discard), ['Lantern'])
        declined = self.settle(self.decline(s))
        self.assertEqual((len(declined.players[0].inkwell), len(declined.players[1].inkwell)), (6, 2))

    # ---- Clawhauser - Safety Officer ------------------------------------------------------
    def test_clawhauser_safety_officer_needs_another_character_played_this_turn(self):
        """EVERYONE'S BUDDY: "You can't play this character unless you played another character this
        turn." (6.1.16.1). An item doesn't count; neither does "play for free" from Circle of Life
        bypass it (1.2.2)."""
        cso = self.c('Clawhauser - Safety Officer')
        s = self.scenario(hands=[[cso, self.abuelita, self.lantern], []], ink=(9, 0))
        self.assertFalse(self.can_play(s, cso))
        self.assertFalse(self.can_play(self.settle(self.play(s, self.lantern)), cso))
        self.assertTrue(self.can_play(self.settle(self.play(s, self.abuelita)), cso))
        col = self.c('Circle of Life')
        s = self.scenario(hands=[[col], []], ink=(8, 0), discards=[[cso], []])
        s = self.e.step(self.play(s, col), {'kind': 'resolve_action', 'target': None})
        self.assertEqual([b.card for b in s.players[0].board], [])

    # ---- Closet Door Portal ---------------------------------------------------------------
    def test_closet_door_portal_enters_play_exerted(self):
        """KNOCK, KNOCK: "This item enters play exerted." So its ⟳ ability can't be used that turn."""
        cdp = self.c('Closet Door Portal')
        s = self.settle(self.play(self.scenario(hands=[[cdp], []], ink=(4, 0)), cdp))
        self.assertFalse(s.players[0].board[0].ready)
        self.assertFalse(any(a['kind'] == 'activate' for a in self.acts(s)))

    def test_closet_door_portal_plays_one_of_top_3_free_then_goes_to_inkwell(self):
        """WHO'S THERE?: "⟳, 2 ⬡ — Look at the top 3 cards of your deck. You may reveal a character, item, or
        location card with cost 6 or less and play it for free. Put the rest on the bottom of your deck in
        any order. Put this card into your inkwell facedown and exerted." 1 ink can't pay (1.5.3)."""
        cdp, hd = self.c('Closet Door Portal'), self.c('Cinderella - Homespun Dressmaker')
        hook, chomp = self.c('Captain Hook - Concerned Captain'), self.c('Chomp!')
        deck = [hook, hd, chomp, self.filler, self.filler]
        self.assertFalse(any(a['kind'] == 'activate' for a in self.acts(self.scenario(boards=[[cdp], []], decks=[deck, [self.filler]], ink=(1, 0)))))
        s = self.scenario(boards=[[cdp], []], decks=[deck, [self.filler]], ink=(2, 0))
        s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'activate'))
        s = self.accept(s)
        self.assertEqual(self.acts(s), [{'kind': 'vm_reveal_play', 'index': 1, 'exerted': False}, {'kind': 'vm_reveal_decline'}])
        s = self.e.step(s, {'kind': 'vm_reveal_play', 'index': 1, 'exerted': False})
        while s.selection or s.pending:
            s = self.e.step(s, self.acts(s)[0])
        self.assertEqual(self.names([b.card for b in s.players[0].board]), ['Cinderella - Homespun Dressmaker'])
        self.assertEqual(self.names(s.players[0].deck[-2:]), ['Captain Hook - Concerned Captain', 'Chomp!'])
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (3, 0))
        self.assertIn({'event': 'reveal', 'player': 0, 'card': hd}, s.public_events)

    # ---- Club Door ------------------------------------------------------------------------
    def test_club_door_free_while_you_have_fat_cat(self):
        """WELCOME BACK, SIR: "If you have a character named Fat Cat in play, you may play this card for
        free." An opposing Fat Cat doesn't count; the normal paid play stays available."""
        club, fat = self.c('Club Door'), self.c('Fat Cat - Criminal Businessman')
        free = lambda s: [a for a in self.acts(s) if a['kind'] == 'play_rule' and a.get('method') == 'free']
        s = self.scenario(hands=[[club], []], boards=[[fat], []])
        self.assertEqual(len(free(s)), 1)
        s = self.settle(self.e.step(s, free(s)[0]))
        self.assertEqual(self.names([b.card for b in s.players[0].board]), ['Fat Cat - Criminal Businessman', 'Club Door'])
        self.assertEqual(free(self.scenario(hands=[[club], []], boards=[[], [fat]])), [])

    def test_club_door_your_locations_cant_be_challenged_by_cost_2_or_less(self):
        """COOL CATS ONLY: "Your locations can't be challenged by characters with cost 2 or less." Only the
        Club Door player's locations; characters can still be challenged."""
        club = self.c('Club Door')
        cost1, cost2 = self.c('Darkwing Duck - Crime Fighter'), self.c('Abigail & Amelia - Gossiping Geese')
        s = self.scenario(boards=[[cost1, cost2, self.abuelita], [club, self.agrabah, {'card': self.big, 'ready': False}]])
        pairs = {(a['source'], a['target']) for a in self.acts(s) if a['kind'] == 'challenge'}
        self.assertEqual(pairs, {(1, 6), (2, 6), (3, 5), (3, 6)})
        s = self.scenario(boards=[[cost1, club], [self.agrabah]])
        self.assertIn({'kind': 'challenge', 'source': 1, 'target': 3}, self.acts(s))

    # ---- Cobra Bubbles - Dedicated Official -----------------------------------------------
    def test_cobra_bubbles_chosen_opponent_cant_challenge_and_must_quest_their_next_turn(self):
        """AURA OF AUTHORITY: "Whenever this character quests, chosen opposing character can't challenge and
        must quest during their next turn if able." Ward can't be chosen (8.15.1); on their next turn the
        character can't challenge and the turn can't end before it quests (8.16.2-8.16.3); then it ends."""
        cobra = self.c('Cobra Bubbles - Dedicated Official')
        s = self.scenario(boards=[[cobra, {'card': self.abuelita, 'ready': False}], [self.big, self.kaa]])
        s = self.e.step(s, {'kind': 'quest', 'source': 1})
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'target': 3}])
        s = self.settle(self.e.step(self.settle(self.pick(s, target=3)), {'kind': 'end'}))
        moves = self.acts(s)
        self.assertFalse(any(a['kind'] == 'challenge' and a['source'] == 3 for a in moves))
        self.assertNotIn({'kind': 'end'}, moves)
        s = self.e.step(s, {'kind': 'quest', 'source': 3})
        self.assertIn({'kind': 'end'}, self.acts(s))
        s = self.settle(self.e.step(self.settle(self.e.step(s, {'kind': 'end'})), {'kind': 'end'}))
        self.assertIn({'kind': 'end'}, self.acts(s))

    # ---- Coconut Basket -------------------------------------------------------------------
    def test_coconut_basket_may_remove_up_to_2_damage_from_chosen_character(self):
        """CONSIDER THE COCONUT: "Whenever you play a character, you may remove up to 2 damage from chosen
        character." Any character but an opposing Ward one; items and the opponent's plays don't trigger."""
        coco = self.c('Coconut Basket')
        s = self.scenario(hands=[[self.abuelita, self.lantern], []], ink=(9, 0),
                          boards=[[coco, {'card': self.big, 'damage': 3}], [{'card': self.big, 'damage': 1}, {'card': self.kaa, 'damage': 1}]])
        played = self.play(s, self.abuelita)
        self.assertEqual(self.targets(played), [2, 3, 5])
        self.assertEqual(sorted(a['amount'] for a in self.acts(played) if a.get('target') == 2), [0, 1, 2])
        self.assertTrue(any(a.get('skip') for a in self.acts(played)))
        healed = self.settle(self.pick(played, target=2, amount=2))
        self.assertEqual(healed.players[0].board[1].damage, 1)
        self.assertEqual(self.play(s, self.lantern).bag, [])

    # ---- Coldstone - Reincarnated Cyborg --------------------------------------------------
    def test_coldstone_gains_2_lore_with_2_gargoyle_character_cards_in_your_discard(self):
        """THE CANTRIPS HAVE BEEN SPOKEN: "When you play this character, if you have 2 or more Gargoyle
        character cards in your discard, gain 2 lore." Not optional; your discard only (6.2.4)."""
        cold = self.c('Coldstone - Reincarnated Cyborg')
        angela, hudson = self.c('Angela - Night Warrior'), self.c('Hudson - Determined Reader')
        for discards, lore in (([[angela, hudson], []], 2), ([[angela, self.abuelita], []], 0), ([[], [angela, hudson]], 0)):
            s = self.play(self.scenario(hands=[[cold], []], ink=(5, 0), discards=discards), cold)
            self.assertFalse(any(a.get('skip') for a in self.acts(s)))
            self.assertEqual(self.settle(s).players[0].lore, lore)

    # ---- Colonel Hathi - On the March -----------------------------------------------------
    def test_colonel_hathi_may_move_to_one_of_your_locations_for_free(self):
        """HUP, TWO, THREE, FOUR: "Whenever this character quests, you may move him to one of your
        locations for free." Your locations only (4.7.1); no ink paid; a "may"."""
        hathi = self.c('Colonel Hathi - On the March')
        s = self.e.step(self.scenario(boards=[[hathi, self.agrabah], [self.agrabah]], ink=(1, 0)), {'kind': 'quest', 'source': 1})
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.accept(s)
        self.assertEqual(self.acts(s), [{'kind': 'vm_move_location', 'target': 2}])
        s = self.settle(self.pick(s, target=2))
        self.assertEqual((s.players[0].board[0].location, s.players[0].ready_ink, s.players[0].lore), (2, 1, 2))

    # ---- Colors of the Wind ---------------------------------------------------------------
    def test_colors_of_the_wind_draws_one_per_ink_type_revealed_dual_ink_counting_each(self):
        """Colors of the Wind: "Each player reveals the top card of their deck. Draw a card for each
        different ink type of cards revealed this way." A two-ink card counts as each ink type (5.2.5.1)."""
        cotw, cr = self.c('Colors of the Wind'), self.c('Christopher Robin - Hunny Sage')
        happy, aurora = self.c('Happy - Joyful Adventurer'), self.c('Aurora - Regal Princess')
        for mine, theirs, drawn in ((happy, happy, 1), (happy, aurora, 2), (cr, aurora, 2), (cr, self.big, 3)):
            s = self.scenario(hands=[[cotw], []], ink=(4, 0), decks=[[mine] + [self.filler] * 3, [theirs, self.filler]])
            s = self.settle(self.play(s, cotw))
            self.assertEqual(len(s.players[0].hand), drawn, (self.label(mine), self.label(theirs)))
            self.assertIn({'event': 'reveal', 'player': 1, 'card': theirs}, s.public_events)

    # ---- Come Out and Fight! --------------------------------------------------------------
    def test_come_out_and_fight_puts_cards_from_under_on_their_players_deck_bottom_and_draws(self):
        """Come Out and Fight!: "Put all cards from under chosen character, item, or location on the bottom
        of their player's deck in a random order. Draw a card." Ward can't be chosen (8.15.1)."""
        coaf = self.c('Come Out and Fight!')
        s = self.scenario(hands=[[coaf], []], ink=(2, 0), decks=[[self.filler] * 3, [self.kaa] * 3],
                          boards=[[self.abuelita], [{'card': self.big, 'under': [{'card': self.abuelita, 'faceup': True}, {'card': self.lantern, 'faceup': False}]},
                                                    {'card': self.kaa, 'under': [{'card': self.filler, 'faceup': True}]}, self.lantern, self.agrabah]])
        s = self.accept(self.play(s, coaf))
        self.assertEqual(self.targets(s), [1, 2, 4, 5])
        s = self.settle(self.pick(s, target=2))
        self.assertEqual(s.players[1].board[0].under, [])
        self.assertEqual(sorted(self.names(s.players[1].deck[-2:])), ['Abuelita - Loving Grandmother', 'Lantern'])
        self.assertEqual(len(s.players[0].hand), 1)

    # ---- Containment Unit -----------------------------------------------------------------
    def test_containment_unit_chosen_character_cant_challenge_or_quest_while_it_is_in_play(self):
        """GOT YOU NOW: "When you play this item, choose a character. They can't challenge or quest while
        this item is in play." Any character but an opposing Ward one; the hold lasts while the item stays
        (6.1.13.5) and ends when it leaves."""
        cu = self.c('Containment Unit')
        s = self.scenario(hands=[[cu], []], ink=(2, 0), boards=[[self.abuelita], [self.big, self.kaa]])
        s = self.accept(self.play(s, cu))
        self.assertEqual(self.targets(s), [1, 2])
        s = self.settle(self.pick(s, target=2))
        s = self.settle(self.e.step(s, {'kind': 'end'}))
        self.assertEqual([a for a in self.acts(s) if a.get('source') == 2], [], 'no quest, no challenge')
        self.assertTrue(any(a.get('source') == 3 for a in self.acts(s)), 'the other character is free')

    def test_containment_unit_power_supply_discard_a_card_or_banish_it(self):
        """POWER SUPPLY: "At the start of your turn, choose and discard a card or banish this item." [A] or
        [B] (6.1.5.2): with cards in hand either; the banish ends the hold. With no card it must banish."""
        cu = self.c('Containment Unit')
        s = self.scenario(hands=[[cu, self.filler, self.filler], []], ink=(2, 0), boards=[[self.abuelita], [self.big]])
        s = self.settle(self.pick(self.accept(self.play(s, cu)), target=2))
        s = self.e.step(self.settle(self.e.step(s, {'kind': 'end'})), {'kind': 'end'})
        s = self.accept(s)
        self.assertEqual({a['kind'] for a in self.acts(s)}, {'vm_choice_discard', 'vm_choice_banish'})
        kept = self.settle(self.pick(s, kind='vm_choice_discard', index=0))
        self.assertIn(cu, [b.card for b in kept.players[0].board])
        gone = self.settle(self.pick(s, kind='vm_choice_banish'))
        self.assertEqual((cu in gone.players[0].discard, gone.timed), (True, []))
        self.assertTrue(any(a.get('source') == 2 for a in self.acts(self.e.step(gone, {'kind': 'end'}))))
        s = self.scenario(hands=[[cu], []], ink=(2, 0), boards=[[self.abuelita], [self.big]])
        s = self.settle(self.pick(self.accept(self.play(s, cu)), target=2))
        s = self.settle(self.e.step(self.settle(self.e.step(s, {'kind': 'end'})), {'kind': 'end'}))
        self.assertIn(cu, s.players[0].discard)

    # ---- Copper - Champion of the Forest --------------------------------------------------
    def test_copper_champion_of_the_forest_your_evasive_characters_get_plus_1_lore_this_turn(self):
        """MORE TO EXPLORE: "Whenever this character quests, your characters with Evasive get +1 ◊ this
        turn." Yours only, Evasive only; gone at the end of the turn (6.1.13.4)."""
        champion, frozone = self.c('Copper - Champion of the Forest'), self.c('Frozone - Super Slick')
        s = self.settle(self.e.step(self.scenario(boards=[[champion, frozone, self.abuelita], [frozone]]), {'kind': 'quest', 'source': 1}))
        lore = lambda s: [self.e.stat(b, 'lore', s) for p in s.players for b in p.board]
        self.assertEqual(lore(s), [2, 2, 2, 1])
        self.assertEqual(lore(self.settle(self.e.step(s, {'kind': 'end'}))), [2, 1, 2, 1])

    # ---- Copper - Hound Pup ---------------------------------------------------------------
    def test_copper_hound_pup_chosen_player_reveals_their_hand(self):
        """FOUND YA: "When you play this character, chosen player reveals their hand." Either player may be
        chosen; every card in that hand is shown to all players (6.1.14.1)."""
        pup = self.c('Copper - Hound Pup')
        s = self.accept(self.play(self.scenario(hands=[[pup], [self.filler, self.abuelita]], ink=(1, 0)), pup))
        self.assertEqual({a.get('player') for a in self.acts(s)}, {0, 1})
        s = self.settle(self.pick(s, kind='vm_reveal_hand_player', player=1))
        self.assertEqual([r['card'] for r in s.public_events if r.get('event') == 'reveal' and r['player'] == 1], list(s.players[1].hand))

    # ---- Cower Before Me! -----------------------------------------------------------------
    def test_cower_before_me_up_to_2_chosen_opposing_characters_cant_challenge_next_turn(self):
        """Cower Before Me!: "Up to 2 chosen opposing characters can't challenge during their next turn."
        "Up to" allows 0 (6.1.3); Ward can't be chosen; the restriction ends after that turn."""
        cower = self.c('Cower Before Me!')
        s = self.scenario(hands=[[cower], []], ink=(2, 0),
                          boards=[[{'card': self.abuelita, 'ready': False}], [self.big, self.big, self.kaa]])
        s = self.accept(self.play(s, cower))
        self.assertEqual(self.acts(s), [{'kind': 'vm_choose_finish'}, {'kind': 'vm_choose', 'target': 2}, {'kind': 'vm_choose', 'target': 3}])
        s = self.settle(self.pick(self.pick(s, target=2), target=3))
        s = self.settle(self.e.step(s, {'kind': 'end'}))
        self.assertEqual({a['source'] for a in self.acts(s) if a['kind'] == 'challenge'}, {4})
        s = self.settle(self.e.step(s, {'kind': 'end'}))
        s = self.settle(self.e.step(self.e.step(s, {'kind': 'quest', 'source': 1}), {'kind': 'end'}))
        self.assertEqual({a['source'] for a in self.acts(s) if a['kind'] == 'challenge'}, {2, 3, 4})

    # ---- Creative Inspiration -------------------------------------------------------------
    def test_creative_inspiration_draws_4_and_needs_7_ink(self):
        """Creative Inspiration: "Draw 4 cards." Cost 7 paid in full (1.5.3); a short deck draws what it
        has (1.2.3) and the game is lost only when the turn ends with no deck (1.8.1.2)."""
        ci = self.c('Creative Inspiration')
        self.assertFalse(self.can_play(self.scenario(hands=[[ci], []], ink=(6, 0)), ci))
        s = self.settle(self.play(self.scenario(hands=[[ci], []], ink=(7, 0), decks=[[self.filler] * 6, [self.filler]]), ci))
        self.assertEqual(len(s.players[0].hand), 4)
        s = self.settle(self.play(self.scenario(hands=[[ci], []], ink=(7, 0), decks=[[self.filler] * 2, [self.filler]]), ci))
        self.assertEqual((len(s.players[0].hand), s.winner), (2, None))

    # ---- Cruella De Vil - Fashionable Cruiser ---------------------------------------------
    def test_cruella_fashionable_cruiser_has_evasive_only_during_your_turn(self):
        """NOW GET GOING: "During your turn, this character gains Evasive." (6.1.13.1, the Triton example):
        on her turn she can challenge an Evasive character; on the opponent's turn she has no Evasive."""
        cruella, frozone = self.c('Cruella De Vil - Fashionable Cruiser'), self.c('Frozone - Super Slick')
        s = self.scenario(boards=[[cruella], [{'card': frozone, 'ready': False}]])
        self.assertIn('Evasive', self.e.keywords(s, s.players[0].board[0]))
        self.assertIn({'kind': 'challenge', 'source': 1, 'target': 2}, self.acts(s))
        s.active = 1
        self.assertNotIn('Evasive', self.e.keywords(s, s.players[0].board[0]))


if __name__ == '__main__':
    unittest.main()
