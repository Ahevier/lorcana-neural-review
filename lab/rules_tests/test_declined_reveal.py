"""Unit declined_reveal (known issue B11, decided by the text): a declined "you may reveal the top card
of your deck" leaves the later sentences to resolve.

Rules references are to references/rules-2026-10.txt.
- 6.1.4: "If an effect contains the word 'may,' the player whose ability generated the effect can choose
  whether they want it to happen as the effect resolves. If the player chooses not to have it happen,
  that effect resolves with no effect, and no part of the 'you may' sentence is performed. If an ability
  or action has multiple effects separated by periods, and one of them contains the word 'may,' the
  choice applies only to that specific effect; the others resolve as normal."
- 6.2.5: "Some triggered abilities are written as, '[Trigger Condition], [Effect]. [Effect].' Both
  effects are linked to the trigger condition, but each effect is independent of the other."
- 6.1.5.1: in "[A]. If you do, [B]", [B] needs [A]. Dash Parr's "If you do" is false once the reveal is
  declined, so his "Otherwise" applies.
- The "If it's [kind]" sentences check the top card of the deck (6.1.11 "that"/"it": the card the text
  named), which is there whether or not it was revealed; an effect may direct a look (7.1.3) and checks
  its condition (6.7.2.1). 6.1.14.3 limits an action to revealed cards only "if ... that same effect
  revealed cards earlier".
- Decision 6 (engine-rs docs/RULES-DECISIONS.md section 10; the official Prophetic Vision ruling, 1.1.4):
  a declined take or play of the card takes "Otherwise".

Root cause (main de2b629): the reveal is compiled as the whole ability's "may" (reveal_rules.py
`compile_reveal`: effect-level `optional` for Monterey Jack - Watchful Ranger and Simba - King in the
Making; play_rules.py `compile_play_rule`: `effect('action',[{'op':'playrule_top'}],True)` for Dash Parr -
Super Fast), or a declined reveal ends the ability (play_rules.py `resume_play_rule`,
`playrule_reveal_optional`: Fairy Godmother - Magical Benefactor), so declining it skipped every later
sentence.

Each test runs on the freshly compiled catalog and on the saved one (output/core/executable-graph.jsonld,
which the play page reads and engine-rs/tools/export_cards.py exports). The reveal's yes/no: on main it
is the ability's "may" (`resolve` / `resolve` with `skip`). After the fix it is the reveal's own yes/no:
the `optional` instruction's `vm_optional` (`accept: False` / `True`; Dash Parr, Monterey Jack, Simba),
whose `else` holds what a declined reveal still does, or play_rules.py's `playrule_reveal_optional`
(`reveal: False` / `True`; Fairy Godmother, whose "their player may reveal" is decided by that player).
The helper `reveal_choice` accepts any of these.
"""
import unittest

import lab
from engine import Engine
from rules_catalog import compile_catalog, load_catalog

ALAN = 'Alan-a-Dale - Loyal Bard'          # a character card, cost 2 (Singer 4, nothing else)
VISIONS = "Hen Wen's Visions"              # an action card
POT_OF_HONEY = 'Pot of Honey'              # an item card, cost 1 (one activated ability)
LANTERN = 'Lantern'                        # an item card: the filler under the tested top card
ABUELITA = 'Abuelita - Loving Grandmother' # a vanilla opposing character for Fairy Godmother to banish


class DeclinedReveal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engines = {
            'compiled': Engine(compile_catalog()),
            'saved': Engine(load_catalog(lab.ROOT / 'output/core/executable-graph.jsonld')),
        }
        cls.ids = {}
        for name, e in cls.engines.items():
            by = {}
            for cid, c in e.cards.items():
                by.setdefault(c['label'], cid)
            cls.ids[name] = by

    # ---- helpers ------------------------------------------------------------------------------
    def each_catalog(self, check):
        for name, e in self.engines.items():
            with self.subTest(catalog=name):
                self.e, self.by = e, self.ids[name]
                check()

    def acts(self, s):
        return self.e.legal_actions(s)

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def board(self, s, seat):
        return [(self.e.cards[b.card]['label'], b.ready) for b in s.players[seat].board]

    def deck_with(self, top):
        """A deck, top card first: `top` and then five Lanterns, so its top and bottom differ."""
        return [self.by[top]] + [self.by[LANTERN]] * 5

    @staticmethod
    def decider(s):
        return (s.selection['player'] if s.selection else s.pending[0]['controller'] if s.pending
                else s.bag_owner if s.bag else s.active)

    @staticmethod
    def reveals(s):
        return [ev for ev in s.public_events if ev.get('event') == 'reveal']

    def open_state(self, s):
        return bool(s.selection or s.bag or s.pending or any(a['kind'] == 'resolve_action' for a in self.acts(s)))

    def reveal_choice(self, s, who):
        """Resolve up to the reveal's yes/no; return the state and its (no, yes) actions. Only the
        trigger's own one-action `resolve` may come before it."""
        for _ in range(20):
            acts = self.acts(s)
            no = [a for a in acts if a.get('skip') or a.get('reveal') is False
                  or (a['kind'] == 'vm_optional' and a.get('accept') is False)]
            if no:
                self.assertEqual(len(acts), 2, f'the reveal is a yes/no: {acts}')
                self.assertEqual(self.decider(s), who, 'the revealing player decides (6.1.4, 1.4.3)')
                return s, no[0], next(a for a in acts if a is not no[0])
            self.assertEqual(len(acts), 1, f'an unexpected choice before the reveal: {acts}')
            s = self.e.step(s, acts[0])
        self.fail('never reached the reveal')

    def decline_reveal(self, s, who):
        s, no, _ = self.reveal_choice(s, who)
        before = len(self.reveals(s))
        s = self.e.step(s, no)
        self.assertEqual(len(self.reveals(s)), before, '6.1.4: a declined reveal reveals nothing')
        return s

    def accept_reveal(self, s, who):
        s, _, yes = self.reveal_choice(s, who)
        return self.e.step(s, yes)

    @staticmethod
    def is_decline(a):
        return a['kind'] == 'vm_reveal_decline' or (a['kind'] == 'vm_playrule' and a.get('decline'))

    def take_or_decline(self, s, who, what):
        """The "you may [take or play] it" choice: its decline and its take or play actions."""
        self.assertTrue(self.open_state(s), f'{what}: nothing is offered (main: the declined reveal ended the ability)')
        self.assertEqual(self.decider(s), who)
        acts = self.acts(s)
        no = [a for a in acts if self.is_decline(a)]
        yes = [a for a in acts if not self.is_decline(a)]
        self.assertEqual(len(no), 1, f'{what}: "you may" can be declined (decision 6): {acts}')
        self.assertTrue(yes, f'{what}: no take or play is offered: {acts}')
        return no[0], yes

    def finish(self, s):
        """Resolve what is left; no take, play or decline may be waiting."""
        for _ in range(40):
            if not self.open_state(s):
                return s
            acts = self.acts(s)
            self.assertFalse([a for a in acts if a['kind'].startswith('vm_')], f'an unexpected choice: {acts}')
            s = self.e.step(s, acts[0])
        self.fail('did not settle')

    # ---- tests ----------------------------------------------------------------------------------
    def test_dash_parr_super_fast_declined_reveal_puts_the_top_card_into_the_discard(self):
        """Dash Parr - Super Fast, FOLLOW ME!: "Whenever this character quests, you may reveal the top card
        of your deck. If you do, you may play it. Otherwise, put it into your discard. (You pay all
        costs.)" Declined, the reveal is not performed (6.1.4), so "If you do" is false (6.1.5.1) and
        "Otherwise" puts the top card into the discard: the deck is one card shorter. Accepted: the card
        may be played paying its cost, or declined into the discard (decision 6), as before."""
        def check():
            def quest():
                s = self.e.scenario(boards=[[self.by['Dash Parr - Super Fast']], []],
                                    decks=[self.deck_with(ALAN), [self.by[LANTERN]] * 5], ink=(3, 0))
                return self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'quest'))

            # Accepted (as before).
            s = self.accept_reveal(quest(), 0)
            no, yes = self.take_or_decline(s, 0, 'revealed ' + ALAN)
            declined = self.finish(self.e.step(s, no))
            self.assertEqual((self.labels(declined.players[0].discard), self.labels(declined.players[0].deck)),
                             ([ALAN], [LANTERN] * 5), 'decision 6: a declined play takes "Otherwise", the discard')
            played = self.finish(self.e.step(s, yes[0]))
            self.assertIn((ALAN, True), self.board(played, 0), 'played')
            self.assertEqual(played.players[0].ready_ink, 1, '"You pay all costs": 2 of the 3 ink')
            self.assertEqual((self.labels(played.players[0].discard), self.labels(played.players[0].deck)), ([], [LANTERN] * 5))

            # Declined: "If you do" is false, "Otherwise" applies.
            s = self.decline_reveal(quest(), 0)
            self.assertFalse(self.open_state(s), f'no play is offered: the card was not revealed ("If you do", 6.1.5.1): {self.acts(s)}')
            self.assertEqual((self.labels(s.players[0].discard), self.labels(s.players[0].deck)),
                             ([ALAN], [LANTERN] * 5),
                             '6.1.4/6.1.5.1: with the reveal declined, "Otherwise, put it into your discard" moves the top card')
            self.assertEqual(self.board(s, 0), [('Dash Parr - Super Fast', False)], 'nothing is played')
        self.each_catalog(check)

    def test_monterey_jack_watchful_ranger_declined_reveal_still_checks_the_top_card(self):
        """Monterey Jack - Watchful Ranger, BIRD'S-EYE VIEW: "When you play this character, you may reveal
        the top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put
        it on the bottom of your deck." The declined "may" covers its own sentence only (6.1.4, 6.2.5):
        a character on top may still be put into the hand, and declining that too takes "Otherwise"
        (decision 6); any other card goes on the bottom."""
        def check():
            def start(top):
                s = self.e.scenario(hands=[[self.by['Monterey Jack - Watchful Ranger']], []],
                                    decks=[self.deck_with(top), [self.by[LANTERN]] * 5], ink=(3, 0))
                s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'play'))
                return self.decline_reveal(s, 0)

            s = start(ALAN)
            no, yes = self.take_or_decline(s, 0, f'unrevealed {ALAN} on top')
            self.assertEqual([a['kind'] for a in yes], ['vm_reveal_take'], 'into the hand')
            # Not revealed (6.1.4, 6.1.14.1): its player looks at it as the effect directs (7.1.3);
            # the opponent doesn't see it.
            self.assertEqual(self.labels(self.e.observation(s, 0)['selection']['visible_cards']), [ALAN])
            self.assertIsNone(self.e.observation(s, 1)['selection']['visible_cards'])
            taken = self.finish(self.e.step(s, yes[0]))
            self.assertEqual((self.labels(taken.players[0].hand), self.labels(taken.players[0].deck)), ([ALAN], [LANTERN] * 5))
            declined = self.finish(self.e.step(s, no))
            self.assertEqual((declined.players[0].hand, self.labels(declined.players[0].deck)), ([], [LANTERN] * 5 + [ALAN]),
                             'decision 6: the declined take takes "Otherwise", the bottom')

            s = start(VISIONS)
            self.assertFalse(self.open_state(s), f'no take is offered for an action card: {self.acts(s)}')
            self.assertEqual(self.labels(s.players[0].deck), [LANTERN] * 5 + [VISIONS],
                             '6.1.4/6.2.5: with the reveal declined, "Otherwise, put it on the bottom of your deck"')
        self.each_catalog(check)

    def test_simba_king_in_the_making_declined_reveal_still_offers_a_free_exerted_play(self):
        """Simba - King in the Making, TIMELY ALLIANCE: "Whenever you put a card under this character, you
        may reveal the top card of your deck. If it's a character card, you may play that character for
        free and they enter play exerted. Otherwise, put it on the bottom of your deck." Boost puts the
        top card under him. The reveal declined (6.1.4, 6.2.5): a character on top may still be played for
        free, exerted; declined, it goes on the bottom (decision 6); any other card goes on the bottom."""
        def check():
            def start(top):
                deck = [self.by[LANTERN]] + self.deck_with(top)       # Boost puts this Lantern under Simba
                s = self.e.scenario(boards=[[self.by['Simba - King in the Making']], []],
                                    decks=[deck, [self.by[LANTERN]] * 5], ink=(5, 0))
                s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'boost'))
                self.assertEqual(s.players[0].ready_ink, 2, 'Boost 3')
                return self.decline_reveal(s, 0)

            s = start(ALAN)
            no, yes = self.take_or_decline(s, 0, f'unrevealed {ALAN} on top')
            played = self.finish(self.e.step(s, yes[0]))
            self.assertIn((ALAN, False), self.board(played, 0), '"for free and they enter play exerted"')
            self.assertEqual((played.players[0].ready_ink, self.labels(played.players[0].deck)), (2, [LANTERN] * 5), 'for free')
            declined = self.finish(self.e.step(s, no))
            self.assertEqual(self.labels(declined.players[0].deck), [LANTERN] * 5 + [ALAN],
                             'decision 6: the declined play takes "Otherwise", the bottom')
            self.assertNotIn(ALAN, [label for label, _ in self.board(declined, 0)])

            s = start(VISIONS)
            self.assertFalse(self.open_state(s), f'no play is offered for an action card: {self.acts(s)}')
            self.assertEqual(self.labels(s.players[0].deck), [LANTERN] * 5 + [VISIONS],
                             '6.1.4/6.2.5: with the reveal declined, "Otherwise, put it on the bottom of your deck"')
        self.each_catalog(check)

    def test_fairy_godmother_magical_benefactor_declined_reveal_still_offers_their_player_a_free_play(self):
        """Fairy Godmother - Magical Benefactor, STUNNING TRANSFORMATION: "Whenever you put a card under
        this character, you may banish chosen opposing character. If you do, their player may reveal the
        top card of their deck. If that card is a character or item card, they may play it for free.
        Otherwise, they put it on the bottom of their deck." Their player declines the reveal: that "may"
        covers its own sentence only (6.1.4, 6.2.5), so a character or item on top may still be played for
        free by that player (declined: the bottom, decision 6), and anything else goes on the bottom."""
        def check():
            def start(top):
                s = self.e.scenario(boards=[[self.by['Fairy Godmother - Magical Benefactor']], [self.by[ABUELITA]]],
                                    decks=[[self.by[LANTERN]] * 6, self.deck_with(top)], ink=(3, 2))
                s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'boost'))
                banish = [a for a in self.acts(s) if a.get('target') is not None and not a.get('skip')]
                self.assertEqual(len(banish), 1, self.acts(s))
                s = self.e.step(s, banish[0])
                self.assertEqual(self.labels(s.players[1].discard), [ABUELITA], 'banished')
                return self.decline_reveal(s, 1)

            for top in (ALAN, POT_OF_HONEY):
                s = start(top)
                no, yes = self.take_or_decline(s, 1, f'unrevealed {top} on top of their deck')
                played = self.finish(self.e.step(s, yes[0]))
                self.assertIn(top, [label for label, _ in self.board(played, 1)], 'played by their player')
                self.assertEqual((played.players[1].ready_ink, self.labels(played.players[1].deck)), (2, [LANTERN] * 5), 'for free')
                declined = self.finish(self.e.step(s, no))
                self.assertEqual(self.labels(declined.players[1].deck), [LANTERN] * 5 + [top],
                                 'decision 6: the declined play takes "Otherwise", the bottom of their deck')

            s = start(VISIONS)
            if self.open_state(s):         # a decline-only choice, as after an accepted reveal, or nothing
                acts = self.acts(s)
                self.assertFalse([a for a in acts if not self.is_decline(a)], f'no play is offered for an action card: {acts}')
                s = self.e.step(s, acts[0])
            s = self.finish(s)
            self.assertEqual(self.labels(s.players[1].deck), [LANTERN] * 5 + [VISIONS],
                             '6.1.4/6.2.5: with the reveal declined, "Otherwise, they put it on the bottom of their deck"')
        self.each_catalog(check)


if __name__ == '__main__':
    unittest.main()
