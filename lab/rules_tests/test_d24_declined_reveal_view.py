"""Unit d24_declined_reveal_view (known issue D24, the Python half): the player who declines Fairy Godmother -
Magical Benefactor's reveal still looks at the top card they decide about, and only they do.

Rules references are to references/rules-2026-10.txt; card text is the cards' current text (1.1.5).
Fairy Godmother - Magical Benefactor, STUNNING TRANSFORMATION: "Whenever you put a card under this character,
you may banish chosen opposing character. If you do, their player may reveal the top card of their deck. If that
card is a character or item card, they may play it for free. Otherwise, they put it on the bottom of their deck."
- 6.1.4 and 6.2.5 (decision B11, engine-rs docs/RULES-DECISIONS.md section 23): declining the reveal declines
  that sentence only; the later sentences still resolve on the unrevealed top card.
- 6.1.14.1: "To reveal a card, the player shows the face of the card to all other players in the game." Declined,
  the card is shown to no other player.
- 7.1.3: "Cards in a private zone aren't publicly known. Players can't look at them unless directed to by a game
  rule (e.g., drawing a card) or an effect." The deck is a private zone (7.1.3.1, 7.2.2). The later sentences
  direct their player ("they") to check whether that card is a character or item card and to play it or put it
  on the bottom, so that player looks at it, for each kind of card. Nothing directs Fairy Godmother's player to
  look, so they can't. A card played this way is revealed as it is played (4.3.2.1) and is then in play, a
  public zone (7.1.2); one put on the bottom is never shown to them.

Root cause (lab main e158964): play_rules.py `resume_play_rule` turns a declined `playrule_reveal_optional` into
a `playrule_top` choice with no reveal event, and resolution.py `selection_observation` gives a `playrule_top`
choice no `visible_cards`, so their player decided about a card they were never shown. Monterey Jack - Watchful
Ranger's and Simba - King in the Making's declined reveals (a private `reveal_top_choice`, `public` False) already
show the card to its player alone (reveal_rules.py `reveal_observation`; rules_tests/test_declined_reveal.py).

Only what a player is shown changes: the choices and their results are the same (rules_tests/test_declined_reveal.py
and audit_tests/test_audit_09.py pin them). At the reveal question itself nobody is shown the card: nothing has
directed a look yet (7.1.3, 7.2.2) and nothing has been revealed (6.1.4). The accepted reveal is unchanged: its
reveal event shows the card to both players (6.1.14.1), and neither is shown any other card.

Each test runs on the freshly compiled catalog and on the saved one (output/core/executable-graph.jsonld, which
the play page reads), as rules_tests/test_declined_reveal.py does.
"""
import json
import unittest

import lab
from engine import Engine
from rules_catalog import compile_catalog, load_catalog

FAIRY = 'Fairy Godmother - Magical Benefactor'
ALAN = 'Alan-a-Dale - Loyal Bard'          # a character card
POT_OF_HONEY = 'Pot of Honey'              # an item card
VISIONS = "Hen Wen's Visions"              # an action card: neither, so "Otherwise" puts it on the bottom
LANTERN = 'Lantern'                        # an item card: the filler under the tested top card
ABUELITA = 'Abuelita - Loving Grandmother' # a vanilla opposing character for Fairy Godmother to banish

CHOOSER, DECIDER = 0, 1                    # Fairy Godmother's player; the banished character's player


class DeclinedRevealView(unittest.TestCase):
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

    def each_catalog(self, check):
        for name, e in self.engines.items():
            with self.subTest(catalog=name):
                self.e, self.by = e, self.ids[name]
                check()

    def acts(self, s):
        return self.e.legal_actions(s)

    def reveal_question(self, top):
        """Boost Fairy Godmother and banish Abuelita: their player is asked whether to reveal `top`."""
        s = self.e.scenario(boards=[[self.by[FAIRY]], [self.by[ABUELITA]]],
                            decks=[[self.by[LANTERN]] * 6, [self.by[top]] + [self.by[LANTERN]] * 5], ink=(3, 2))
        s = self.e.step(s, next(a for a in self.acts(s) if a['kind'] == 'boost'))
        banish = [a for a in self.acts(s) if a.get('target') is not None and not a.get('skip')]
        self.assertEqual(len(banish), 1, self.acts(s))
        s = self.e.step(s, banish[0])
        for _ in range(10):
            if s.selection and s.selection['kind'] == 'playrule_reveal_optional':
                self.assertEqual(s.selection['player'], DECIDER, '"their player may reveal"')
                return s
            acts = self.acts(s)
            self.assertEqual(len(acts), 1, f'an unexpected choice before the reveal: {acts}')
            s = self.e.step(s, acts[0])
        self.fail('never reached the reveal')

    def answer(self, s, reveal):
        s = self.e.step(s, next(a for a in self.acts(s) if a.get('reveal') is reveal))
        self.assertEqual((s.selection or {}).get('kind'), 'playrule_top', 'the play-or-bottom choice')
        self.assertEqual(s.selection['player'], DECIDER)
        return s

    @staticmethod
    def reveal_events(obs):
        return [ev for ev in obs['public_events'] if ev.get('event') == 'reveal']

    def views(self, s):
        """Both players' observations; asking for them changes neither the state nor the choices."""
        before = (json.dumps(s.selection, sort_keys=True, default=str), self.acts(s))
        views = {seat: self.e.observation(s, seat) for seat in (CHOOSER, DECIDER)}
        self.assertEqual((json.dumps(s.selection, sort_keys=True, default=str), self.acts(s)), before)
        return views

    def test_fairy_godmother_reveal_question_shows_the_top_card_to_nobody(self):
        """At the reveal question, before their player answers, neither player is shown the top card: nothing
        has directed a look yet (7.1.3, 7.2.2) and nothing has been revealed (6.1.4). Their player decides
        whether to reveal a card they haven't seen."""
        def check():
            for top in (ALAN, POT_OF_HONEY, VISIONS):
                with self.subTest(top=top):
                    s = self.reveal_question(top)
                    card = self.by[top]
                    for seat, obs in self.views(s).items():
                        self.assertEqual(obs['selection']['kind'], 'playrule_reveal_optional')
                        self.assertNotIn(json.dumps(card), json.dumps(obs),
                                         f'seat {seat}: the unrevealed {top} appears nowhere in the observation')
        self.each_catalog(check)

    def test_fairy_godmother_declined_reveal_shows_the_top_card_to_their_player_alone(self):
        """Declined (6.1.4, 6.1.14.1): their player looks at the top card the later sentences direct them to check
        and to play or put on the bottom (7.1.3), whether it is a character, an item, or neither (a choice with
        the bottom alone). Fairy Godmother's player is shown nothing: the card is nowhere in their observation."""
        def check():
            for top, playable in ((ALAN, True), (POT_OF_HONEY, True), (VISIONS, False)):
                with self.subTest(top=top):
                    s = self.answer(self.reveal_question(top), False)
                    card = self.by[top]
                    views = self.views(s)
                    mine, theirs = views[DECIDER], views[CHOOSER]
                    self.assertEqual(mine['selection']['kind'], 'playrule_top')
                    self.assertEqual(mine['selection'].get('visible_cards'), [card],
                                     f'7.1.3: their player looks at the unrevealed {top} they decide about')
                    self.assertIsNone(theirs['selection'].get('visible_cards'),
                                      '7.1.3, 7.2.2: Fairy Godmother\'s player is directed to look at nothing')
                    self.assertNotIn(json.dumps(card), json.dumps(theirs),
                                     f'the unrevealed {top} appears nowhere in Fairy Godmother\'s player\'s observation')
                    self.assertEqual((self.reveal_events(mine), self.reveal_events(theirs)), ([], []),
                                     '6.1.4: declined, nothing is revealed')
                    # The choices are unchanged: the bottom ("Otherwise", decision 6) and, for a character or
                    # item card, the free play of the card the decider is shown (its `index` into the list).
                    acts = self.acts(s)
                    plays = [a for a in acts if not a.get('decline')]
                    self.assertEqual(len(acts) - len(plays), 1, acts)
                    self.assertEqual(bool(plays), playable, acts)
                    for a in plays:
                        self.assertEqual((a['method'], mine['selection']['visible_cards'][a['index']]), ('free', card))
        self.each_catalog(check)

    def test_fairy_godmother_accepted_reveal_is_unchanged(self):
        """Accepted, the reveal event shows the card to both players (6.1.14.1), as before. Either player may be
        shown that card and no other: each seat's `visible_cards` is absent or None, or exactly [the card]."""
        def check():
            for top in (ALAN, VISIONS):
                with self.subTest(top=top):
                    s = self.answer(self.reveal_question(top), True)
                    card = self.by[top]
                    reveal = {'event': 'reveal', 'player': DECIDER, 'card': card}
                    for seat, obs in self.views(s).items():
                        self.assertEqual(self.reveal_events(obs), [reveal], f'seat {seat}: 6.1.14.1')
                        self.assertIn(obs['selection'].get('visible_cards'), (None, [card]),
                                      f'seat {seat}: shown the revealed card or nothing (6.1.14.1)')
        self.each_catalog(check)


if __name__ == '__main__':
    unittest.main()
