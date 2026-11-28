"""Checks for the play page's move notes (planner/table_moves.py, planner/play_server.py).

  python3 -B -m unittest planner.test_table_moves -v
"""
import unittest

from planner import table_moves as tm


class AbilityNames(unittest.TestCase):
    def test_names_and_keywords(self):
        self.assertEqual(tm.ability_name('STROKE OF LUCK Once during your turn, whenever'), 'Stroke of Luck')
        self.assertEqual(tm.ability_name("I GOT 'EM! When you play this character"), "I Got 'Em!")
        self.assertEqual(tm.ability_name('GOOD RIDDANCE ⟳ — If an opposing character'), 'Good Riddance')
        for text in ('Rush (This character can challenge)', 'Evasive (Only characters)', 'Your characters get +1',
                     'I can do it', 'Shift 5 (You may pay)', '', None):
            self.assertIsNone(tm.ability_name(text), text)

    def test_triggers_without_an_ability_name_go_by_their_keyword(self):
        self.assertEqual(tm.trigger_name('STROKE OF LUCK Once during your turn, whenever'), 'Stroke of Luck')
        self.assertEqual(tm.trigger_name("Support (Whenever this character quests, you may add their ¤ to\nanother "
                                         "chosen character's ¤ this turn.)"), 'Support')
        self.assertEqual(tm.trigger_name('Vanish (When an opponent chooses this character for an action, banish them.)'),
                         'Vanish')
        for text in ('Your characters get +1', 'Banish chosen character.', '', None):
            self.assertIsNone(tm.trigger_name(text), text)


class RecordedGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import planner.play_server as ps
        from server import actor
        app = ps.PlannerApp()
        _, t = app.create({'opponent': 'planner_mirror', 'colors': ['Amber', 'Steel'], 'first': 'bot'})
        t.opening = False
        t.state = t.engine.new_game(t.decks, t.seed, starting_player=t.first)
        cls.previews = []           # (preview, move) for each challenge the human made
        for _ in range(24):
            while t.state.winner is None and actor(t.state) == 1:
                t.apply(t.bot_action(t.engine.legal_actions(t.state)), 1)
            if t.state.winner is not None:
                break
            while t.state.winner is None and actor(t.state) == 0:
                snap = t.snapshot()
                acts = t.engine.legal_actions(t.state)
                pick = next((a for a in acts if a['kind'] == 'challenge'), None)
                if pick is not None:
                    i = acts.index(pick)
                    preview = snap['actions'][i].get('preview')
                    t.apply(pick, 0)
                    cls.previews.append((preview, t.moves[-1]))
                    continue
                pick = (next((a for a in acts if a['kind'] in ('play', 'quest')), None)
                        or next((a for a in acts if a['kind'] == 'ink'), None)
                        or next((a for a in acts if a['kind'] == 'end'), acts[0]))
                t.apply(pick, 0)
        cls.table = t
        cls.final = t.snapshot()

    def test_moves_are_numbered_and_complete(self):
        moves = self.table.moves
        self.assertGreater(len(moves), 40)
        self.assertEqual([m['n'] for m in moves], list(range(1, len(moves) + 1)))
        for m in moves:
            self.assertEqual(len(m['after']['sides']), 2)
            self.assertIn(m['seat'], (0, 1))
        last = moves[-1]['after']
        self.assertEqual([s['lore'] for s in last['sides']], [p.lore for p in self.table.state.players])

    def test_lore_deltas_add_up(self):
        lore = [0, 0]
        for m in self.table.moves:
            lore = [a + d for a, d in zip(lore, m['lore_delta'])]
            self.assertEqual(lore, [s['lore'] for s in m['after']['sides']], m['text'])

    def test_bot_hidden_cards_never_named(self):
        """Draws, ability inks and the bot's hand stay hidden; its turn-action ink is revealed (rule 4.2.1.1)."""
        inks = 0
        for m in self.table.moves:
            if m['seat'] == 1 and m['kind'] == 'ink':
                inks += 1
                self.assertIsNotNone(m['card'])                          # revealed as it is inked
                self.assertIn(self.table.engine.cards[m['card']]['label'], m['text'])
            for ev in m['events']:
                if ev['event'] in ('inked', 'draw') and ev.get('player') == 1:
                    self.assertNotIn('card', ev)                         # events never carry it
        self.assertGreater(inks, 0)
        hand = {self.table.engine.cards[str(c)]['label'] for c in self.table.state.players[1].hand}
        for m in self.table.moves:
            if m['seat'] == 1 and m['kind'] in ('ink', 'end'):
                named = self.table.engine.cards[m['card']]['label'] if m['card'] else None
                self.assertFalse(any(h in m['text'] for h in hand if h != named))

    def test_challenge_previews_match_what_happened(self):
        self.assertTrue(self.previews, 'the scripted game made no challenges')
        for preview, move in self.previews:
            if preview is None:
                continue
            dealt, gone = {}, set()
            for ev in move['events']:
                if ev['event'] == 'damage' and ev.get('uid') is not None:
                    dealt[ev['uid']] = dealt.get(ev['uid'], 0) + ev.get('amount', 0)
                if ev['event'] == 'banished':
                    gone.add(ev.get('uid'))
            self.assertEqual(preview['target_damage'], dealt.get(move['target'], 0))
            self.assertEqual(preview['attacker_damage'], dealt.get(move['source'], 0))
            self.assertEqual(preview['target_banished'], move['target'] in gone)
            self.assertEqual(preview['attacker_banished'], move['source'] in gone)

    def test_snapshot_carries_moves_view_and_cards(self):
        snap = self.final
        self.assertIn('view', snap)
        self.assertEqual(snap['move_count'], len(self.table.moves))
        for m in snap['moves']:
            for side in m['after']['sides']:
                for b in side['board']:
                    self.assertIn(b['card'], snap['cards'])


class PageInvariants(unittest.TestCase):
    """Random practice games, both seats played through PlannerTable.apply; the human (seat 0) sometimes
    picks a random legal action so resolution choices of many kinds come up. At every seat-0 snapshot:
    labels are unique per result (`same`), card tiles say different things for different results, every
    card id the page is sent is defined, and `cards` holds no hidden card. Every bot move names no hidden
    card unless that move itself made it public."""
    GAMES = 30

    @classmethod
    def setUpClass(cls):
        import random
        from experiment_core import acting_seat
        from planner.match import engine_and_cards
        from planner.play_server import PlannerTable
        from search import choose_action
        cls.E, _ = engine_and_cards()
        E = cls.E
        cls.problems = []
        cls.counts = {'snapshots': 0, 'bot_moves': 0, 'resolution': 0}
        colors = ['Amber', 'Amethyst', 'Emerald', 'Ruby', 'Sapphire', 'Steel']
        for g in range(cls.GAMES):
            rng = random.Random(4100 + g)
            t = PlannerTable(E, {}, rng.sample(colors, 2), 'practice')
            t.opening = False
            for step in range(500):
                s = t.state
                if s.winner is not None or s.turn > 40:
                    break
                seat = acting_seat(s)
                if seat == 0:
                    snap = t.snapshot()
                    cls.check_snapshot(t, snap, f'game {g} step {step}')
                    acts = t.actions
                    if not acts:
                        break
                    pick = choose_action(E.cards, E.observation(s, 0), acts, rng) if rng.random() < 0.6 else rng.choice(acts)
                else:
                    acts = E.legal_actions(s)
                    if not acts:
                        break
                    pick = choose_action(E.cards, E.observation(s, 1), acts, rng)
                t.apply(pick, seat)
                if seat == 1:
                    cls.check_bot_move(s, t.state, t.moves[-1], f'game {g} step {step}')

    @classmethod
    def ids(cls, value, out=None):
        out = set() if out is None else out
        if isinstance(value, str) and value in cls.E.cards:
            out.add(value)
        elif isinstance(value, list):
            for x in value:
                cls.ids(x, out)
        elif isinstance(value, dict):
            for x in value.values():
                cls.ids(x, out)
        return out

    @staticmethod
    def hidden(s):
        """Cards seat 0 may not see: the bot's hand, both decks, both inkwells, facedown under-cards."""
        out = {str(c) for c in s.players[1].hand}
        for p in s.players:
            out |= {str(c) for c in p.deck} | {str(c) for c in p.inkwell}
            out |= {str(u['card']) for b in p.board for u in b.under if not u['faceup']}
        return out

    @staticmethod
    def public(s):
        out = set()
        for p in s.players:
            out |= {str(c) for c in p.discard}
            out |= {str(b.card) for b in p.board}
            out |= {str(u['card']) for b in p.board for u in b.under if u['faceup']}
        return out

    @classmethod
    def check_snapshot(cls, t, snap, where):
        E, s = cls.E, t.state
        cls.counts['snapshots'] += 1
        if snap['interaction']['mode'] == 'resolution':
            cls.counts['resolution'] += 1
        by_label, by_text = {}, {}
        for v in snap['actions']:
            by_label.setdefault(v['label'], set()).add(v['same'])
            if v.get('choice_card') and v.get('choice_text'):
                by_text.setdefault((v['choice_card'], v['choice_text']), set()).add(v['same'])
            if v.get('choice_card') and v['choice_card'] not in snap['cards']:
                cls.problems.append((where, 'choice_card not in cards', v['label']))
        cls.problems += [(where, 'label shared by different results', k) for k, x in by_label.items() if len(x) > 1]
        cls.problems += [(where, 'tile text shared by different results', k) for k, x in by_text.items() if len(x) > 1]
        sent = set()
        if snap['context'] and snap['context']['card']:
            sent.add(snap['context']['card'])
        for side in snap['view']['sides']:
            sent |= {side['deck_top']} - {None}
            sent |= {u for b in side['board'] for u in b['under_cards'] if u}
        cls.problems += [(where, 'card id not in cards', c) for c in sent - set(snap['cards'])]
        seen = cls.ids(E.observation(s, 0)) | cls.ids(snap['moves'])
        secret = cls.hidden(s) - seen - cls.public(s)
        cls.problems += [(where, 'hidden card in cards', E.cards[c]['label']) for c in set(snap['cards']) & secret]

    @classmethod
    def check_bot_move(cls, before, after, move, where):
        E = cls.E
        cls.counts['bot_moves'] += 1
        allowed = cls.ids(E.observation(before, 0)) | cls.public(before) | cls.public(after)
        allowed |= {ev.get('card') for ev in move['events'] if ev['event'] in ('played', 'discarded', 'reveal', 'discard_entered')}
        if move['kind'] == 'ink' and move.get('card'):
            allowed.add(move['card'])                 # the turn-action ink is revealed (rule 4.2.1.1)
        text = move['text']
        # A pick among facedown cards is never named by its position: the position can name the card (the
        # bot's turn-action inks are revealed in the order they enter its inkwell).
        if 'inkwell card ' in text or 'facedown card ' in text:
            cls.problems.append((where, 'bot move names a facedown card by position', text))
        # A public card's name can contain a hidden one's ("Posey - Vampire Potato" and "Potato").
        for label in sorted({E.cards[c]['label'] for c in allowed if c in E.cards}, key=len, reverse=True):
            text = text.replace(label, '')
        for c in cls.hidden(before) - allowed:
            if E.cards[c]['label'] in text:
                cls.problems.append((where, 'hidden card in bot move text', move['text']))

    def test_the_games_reached_many_decisions(self):
        self.assertGreater(self.counts['snapshots'], 600)
        self.assertGreater(self.counts['resolution'], 30)
        self.assertGreater(self.counts['bot_moves'], 500)

    def test_labels_tiles_and_cards_hold_their_invariants(self):
        self.assertEqual(self.problems, [])


if __name__ == '__main__':
    unittest.main()
