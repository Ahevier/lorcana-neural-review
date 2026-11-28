"""The planner play page's labels for moves (planner/play_server.py).

Found November 17 while Alex played v4: a card played by a permission ("you may play characters
from your discard", The Horned King - Merciless Master) had no clickable place on the page, and its
label read "Play rule · option 1". The page now opens such cards from the discard viewer
(planner/web/table.js), and the label names the card.

  python3 -B -m unittest planner.test_play_server
"""
import sys
import unittest
from types import SimpleNamespace

from planner import ROOT

sys.path.insert(0, str(ROOT / 'mobile'))

from engine import physical_cards  # noqa: E402
from planner.match import engine_and_cards  # noqa: E402
from planner.play_server import PlannerTable  # noqa: E402


class DiscardPlayLabel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E, _ = engine_and_cards()
        cls.by = {c['label']: k for k, c in cls.E.cards.items()}

    def state(self, exerted):
        E, by = self.E, self.by
        s = E.scenario(hands=[[], []],
                       boards=[[{'card': by['The Horned King - Merciless Master'], 'dry': True, 'ready': not exerted}], []],
                       decks=[[by['Cinderella - Homespun Dressmaker']] * 5] * 2, ink=(7, 0))
        s.players[0].discard = [E._physical(s, by['Pedro Madrigal - Family Patriarch'])]
        s.initial_counts = E.inventory(s)
        s.initial_physical = sorted(c.instance for c in physical_cards(s))
        return s

    def test_the_horned_king_lets_characters_be_played_from_the_discard_while_exerted(self):
        ready = [a for a in self.E.legal_actions(self.state(False)) if a['kind'] == 'play_rule']
        exerted = [a for a in self.E.legal_actions(self.state(True)) if a['kind'] == 'play_rule']
        self.assertEqual(ready, [], 'only while he is exerted')
        self.assertTrue(exerted and all(a['zone'] == 'discard' and a['exerted'] for a in exerted))

    def test_the_label_names_the_card_and_where_it_comes_from(self):
        s = self.state(True)
        action = next(a for a in self.E.legal_actions(s) if a['kind'] == 'play_rule')
        label = PlannerTable.play_rule_label(SimpleNamespace(engine=self.E, state=s), action, 0)
        self.assertEqual(label, 'Play Pedro Madrigal - Family Patriarch from the discard, exerted')

    def test_playing_it_puts_it_into_play_exerted(self):
        s = self.state(True)
        action = next(a for a in self.E.legal_actions(s) if a['kind'] == 'play_rule')
        after = self.E.step(s, action, check_legal=True)
        played = [b for b in after.players[0].board if self.E.cards[str(b.card)]['label'].startswith('Pedro')]
        self.assertEqual(len(played), 1)
        self.assertFalse(played[0].ready)
        self.assertEqual(after.players[0].discard, [])


class PageFixes(unittest.TestCase):
    """The November 17 sweep of the play page (findings F01-F24, F26-F28): every legal move reachable,
    every choice naming the card it really picks, and nothing hidden shown. Positions are built like
    the sweep's harness: real card text, played through PlannerTable.apply."""

    @classmethod
    def setUpClass(cls):
        cls.E, _ = engine_and_cards()
        cls.by = {c['label']: k for k, c in cls.E.cards.items()}
        cls.mix = [cls.by[n] for n in ('Big Nose - Lovesick Poet', 'Darkwing Duck - Crime Fighter',
                                       "Don Karnage - Khan's Courier", 'Flounder - Voice of Reason')] * 5

    # --- scenario helpers ---
    def c(self, label):
        return self.by[label]

    def name(self, cid):
        return self.E.cards[str(cid)]['label']

    def state(self, hands=([], []), boards=([], []), decks=None, discards=([], []), ink=(0, 0), drops=(0, 0)):
        """Discard cards are taken from the deck list, so card conservation holds."""
        E = self.E
        decks = decks or (self.mix, self.mix)
        decks = [list(d) + list(x) for d, x in zip(decks, discards)]
        s = E.scenario(hands=[list(h) for h in hands], boards=[list(b) for b in boards], decks=decks, ink=ink)
        for seat, x in enumerate(discards):
            p = s.players[seat]
            for _ in x:
                p.discard.insert(0, p.deck.pop())
            p.ink_drops = drops[seat]
        s.initial_counts = E.inventory(s)
        s.initial_physical = sorted(c.instance for c in physical_cards(s))
        return s

    def table(self, s):
        t = PlannerTable(self.E, {}, ['Amber', 'Amethyst'], 'practice')
        t.opening = False
        t.state = s
        return t

    def bot_turn(self, s):
        s.active, s.turn = 1, 2
        return s

    def act(self, t, pred, seat):
        a = next(a for a in self.E.legal_actions(t.state) if pred(a))
        t.apply(a, seat)
        return a

    def settle(self, t):
        """What table.js applies by itself: a sole resolve with nothing to choose (interaction.auto_action)."""
        for _ in range(20):
            snap = t.snapshot()
            if snap['actor'] != 0 or snap['interaction']['auto_action'] is None:
                return snap
            t.apply(t.actions[snap['interaction']['auto_action']], 0)
        return t.snapshot()

    def until(self, t, kinds, seat=0):
        """Resolve the first non-skip trigger (or accept an optional) until one of `kinds` is offered."""
        for _ in range(6):
            acts = self.E.legal_actions(t.state)
            if any(a['kind'] in kinds for a in acts):
                return
            nxt = next((a for a in acts if a['kind'] in ('resolve', 'resolve_action') and not a.get('skip')), None) \
                or next((a for a in acts if a['kind'] == 'vm_optional' and a.get('accept')), None)
            if nxt is None:
                return
            t.apply(nxt, seat)

    def bot_moves(self, t):
        from experiment_core import acting_seat
        for _ in range(8):
            s = t.state
            if acting_seat(s) != 1 or not (s.bag or s.pending or s.selection):
                return
            t.apply(self.E.legal_actions(s)[0], 1)

    def views(self, snap, kind):
        return [v for v in snap['actions'] if v['kind'] == kind]

    def assert_clean_labels(self, snap):
        """No two different results share a label; no bare engine title; no 'option N' beside a known card."""
        from server import title
        by_label = {}
        for v in snap['actions']:
            by_label.setdefault(v['label'], set()).add(v['same'])
            self.assertNotEqual(v['label'], title(v['kind']))
            if v.get('choice_card'):
                self.assertNotRegex(v['label'], r'option \d+\)?$')
        self.assertEqual({k: s for k, s in by_label.items() if len(s) > 1}, {})

    # --- F01 ---
    def test_f01_a_card_under_the_black_cauldron_can_be_played(self):
        beakley = self.c('Mrs. Beakley - Former S.H.U.S.H. Agent')
        cauldron = {'card': self.c('The Black Cauldron'), 'dry': True, 'under': [{'card': beakley, 'faceup': True}]}
        t = self.table(self.state(boards=([cauldron], []), ink=(7, 0)))
        snap = t.snapshot()
        rise = next(a for v, a in zip(snap['actions'], t.actions) if a['kind'] == 'activate' and 'RISE AND JOIN ME' in v['label'])
        t.apply(rise, 0)
        snap = self.settle(t)
        plays = [(v, a) for v, a in zip(snap['actions'], t.actions) if a['kind'] == 'play_rule' and a.get('zone') == 'under']
        self.assertTrue(plays)
        for v, a in plays:
            self.assertEqual(v['choice_card'], beakley)
            self.assertIn(beakley, snap['cards'])
            self.assertIsNotNone(v.get('payment'))
            text = 'Play Mrs. Beakley - Former S.H.U.S.H. Agent from under The Black Cauldron'
            self.assertEqual(t.label(a, 0), text + (', exerted' if a.get('exerted') else ''))
            self.assertEqual(t.label(a, 1), text + (', exerted' if a.get('exerted') else ''))
        self.assertEqual(snap['view']['sides'][0]['board'][0]['under_cards'], [beakley])
        self.assert_clean_labels(snap)

    def test_f01_two_cauldrons_each_play_their_own_card(self):
        cards = [self.c('Mrs. Beakley - Former S.H.U.S.H. Agent'), self.c('Gurgi - Apple Lover')]
        boards = [{'card': self.c('The Black Cauldron'), 'dry': True, 'under': [{'card': x, 'faceup': True}]} for x in cards]
        t = self.table(self.state(boards=(boards, []), ink=(9, 0)))
        for _ in range(2):
            snap = t.snapshot()
            t.apply(next(a for v, a in zip(snap['actions'], t.actions)
                         if a['kind'] == 'activate' and 'RISE AND JOIN ME' in v['label']), 0)
            snap = self.settle(t)
        parent = {b['uid']: b['under_cards'][0] for b in snap['view']['sides'][0]['board']}
        plays = [v for v in snap['actions'] if v['kind'] == 'play_rule']
        self.assertEqual({v['source_under'] for v in plays}, set(parent))
        for v in plays:
            self.assertEqual(v['choice_card'], parent[v['source_under']])
        self.assert_clean_labels(snap)

    # --- F02 ---
    def icon(self, top):
        t = self.table(self.state(boards=([self.c('Cinderella - Unintentional Icon')], []),
                                  decks=(top + self.mix, self.mix), ink=(3, 0)))
        t.apply(next(a for a in self.E.legal_actions(t.state) if a['kind'] == 'end'), 0)
        self.until(t, {'vm_reveal_deck_either'})
        return t, self.settle(t)

    def test_f02_every_choice_for_one_card_is_its_own_result(self):
        luisa, gurgi = self.c('Luisa Madrigal - No Pressure'), self.c('Gurgi - Apple Lover')
        t, snap = self.icon([luisa, gurgi])
        either = self.views(snap, 'vm_reveal_deck_either')
        self.assertEqual(len(either), 4)
        self.assertEqual(len({v['same'] for v in either}), 4)
        for card in (luisa, gurgi):
            rows = [v for v in either if v['choice_card'] == card]
            self.assertEqual({v['destination'] for v in rows}, {'top', 'bottom'})
            self.assertEqual(len({v['label'] for v in rows}), 2)
            self.assertEqual(len({v['choice_text'] for v in rows}), 2)
            for v in rows:
                self.assertIn(self.name(card), v['label'])
        t, snap = self.icon([gurgi, gurgi])           # two copies: equal results fold, top and bottom do not
        either = self.views(snap, 'vm_reveal_deck_either')
        self.assertEqual(len({v['same'] for v in either if v['destination'] == 'top'}), 1)
        self.assertEqual(len({v['same'] for v in either if v['destination'] == 'bottom'}), 1)
        self.assertEqual(len({v['same'] for v in either}), 2)

    def test_f02_enter_exerted_is_a_separate_choice(self):
        herc = self.c('Hercules - True Hero')
        t = self.table(self.state(boards=([self.c('Mickey Mouse - Trumpeter')], []),
                                  hands=([herc, self.c('Merida - Wisp Conjurer')], []), ink=(4, 0)))
        snap = t.snapshot()
        t.apply(next(a for v, a in zip(snap['actions'], t.actions) if a['kind'] == 'activate' and 'SOUND THE CALL' in v['label']), 0)
        snap = self.settle(t)
        rows = [v for v in self.views(snap, 'vm_play_free') if v['choice_card'] == herc]
        self.assertEqual({v['exerted'] for v in rows}, {True, False})
        self.assertEqual(len({v['choice_text'] for v in rows}), 2)
        self.assertEqual(len({v['same'] for v in rows}), 2)
        self.assertTrue(all(v['hand_index'] == 0 for v in rows))

    def test_f02_metamorphosis_names_each_base_in_full(self):
        bases = [self.c('Mickey Mouse - Steamboat Pilot'), self.c('Mickey Mouse - True Friend')]
        t = self.table(self.state(hands=([self.c('Metamorphosis')], []), boards=(bases, []),
                                  discards=([self.c('Mickey Mouse - Brave Little Prince')], []), ink=(3, 0)))
        self.act(t, lambda a: a['kind'] == 'play' and a['index'] == 0, 0)
        snap = self.settle(t)
        rows = self.views(snap, 'vm_playrule')
        self.assertEqual(len(rows), 2)
        for v, base in zip(sorted(rows, key=lambda v: v['source']), bases):
            self.assertIn('onto ' + self.name(base), v['label'])
            self.assertEqual(v['choice_card'], self.c('Mickey Mouse - Brave Little Prince'))
        self.assertEqual(len({v['choice_text'] for v in rows}), 2)

    # --- F03 ---
    def test_f03_ink_tax_paid_with_ready_ink_or_an_ink_drop(self):
        rc = {'card': self.c('RC - Remote-Controlled Car'), 'dry': True}
        victim = {'card': self.mix[0], 'dry': True, 'ready': False}
        t = self.table(self.state(boards=([rc], [victim]), ink=(2, 0), drops=(1, 0)))
        snap = t.snapshot()
        quests = self.views(snap, 'quest')
        self.assertEqual(sorted((v['payment']['ready_ink'], v['payment']['ink_drops']) for v in quests), [(0, 1), (1, 0)])
        self.assertEqual(len({v['label'] for v in quests}), 2)
        challenges = self.views(snap, 'challenge')
        self.assertEqual(len({v['label'] for v in challenges}), 2)
        self.assertEqual(snap['view']['sides'][0]['ink_drops'], 1)
        self.assert_clean_labels(snap)

    def test_f03_move_discount_is_named_and_priced(self):
        loc = self.c('Agrabah - Marketplace')
        t = self.table(self.state(boards=([{'card': self.c('Raksha - Fearless Mother'), 'dry': True}, {'card': loc, 'dry': True}], []),
                                  ink=(3, 0)))
        snap = t.snapshot()
        moves = self.views(snap, 'move')
        discounted = [v for v in moves if v.get('move_discounts')]
        full = [v for v in moves if not v.get('move_discounts')]
        self.assertTrue(discounted and full)
        self.assertNotEqual(discounted[0]['label'], full[0]['label'])
        self.assertIn('ON PATROL', discounted[0]['label'])
        total = lambda v: v['payment']['ready_ink'] + v['payment']['ink_drops']
        self.assertEqual(total(full[0]) - total(discounted[0]), 1)

    # --- F04 ---
    def test_f04_tiles_name_the_card_they_move_after_one_is_placed(self):
        top = [self.c(n) for n in ('Hercules - True Hero', 'Bo Peep - Caring Shepherd', 'Bullseye - Loyal Horse',
                                   'Alien - True Believer')]
        t = self.table(self.state(hands=([self.c("Hen Wen's Visions")], []), decks=(top + self.mix, self.mix), ink=(1, 0)))
        self.act(t, lambda a: a['kind'] == 'play', 0)
        self.settle(t)
        self.act(t, lambda a: a['kind'] == 'vm_reveal_take' and a['index'] == 2, 0)
        snap = t.snapshot()
        rows = [(v, a) for v, a in zip(snap['actions'], t.actions) if a['kind'] == 'vm_reveal_order']
        self.assertEqual(len(rows), 3)
        for v, a in rows:
            moved = str(t.state.players[0].deck[a['index']])
            self.assertEqual(v['choice_card'], moved)
            self.assertIn(self.name(moved), v['label'])

    def test_f04_fools_picks_name_discard_cards(self):
        chars = [self.c(n) for n in ('Big Nose - Lovesick Poet', 'Darkwing Duck - Crime Fighter', "Don Karnage - Khan's Courier",
                                     'Flounder - Voice of Reason', 'Hercules - True Hero', 'Bo Peep - Caring Shepherd')]
        t = self.table(self.state(hands=([self.c('Maleficent & Diablo - Evil Incarnate'), self.c('Bullseye - Loyal Horse')], []),
                                  boards=([{'card': self.c('Maleficent - Exultant Spellcaster'), 'dry': True}], []),
                                  discards=(chars, [])))
        snap = t.snapshot()
        fools = next(v for v in snap['actions'] if v['kind'] == 'play_rule' and v.get('method') == 'shift_bottom_cost')
        self.assertTrue(fools['label'].startswith('Shift Maleficent & Diablo - Evil Incarnate'))
        self.assertIn('onto Maleficent - Exultant Spellcaster', fools['label'])
        self.act(t, lambda a: a['kind'] == 'play_rule' and a.get('method') == 'shift_bottom_cost', 0)
        snap = t.snapshot()
        for v, a in zip(snap['actions'], t.actions):
            self.assertEqual(v['choice_card'], str(t.state.players[0].discard[a['index']]))
        self.assertIn('Maleficent & Diablo', snap['context']['step'])

    # --- F05 ---
    def test_f05_the_panel_quotes_the_effect_being_resolved(self):
        hand = self.mix[:3]
        t = self.table(self.state(hands=(hand, [])))
        s = t.state
        first = {'trigger': 'event', 'operations': [{'op': 'discard', 'amount': 1}], 'optional': False, 'alternative': None,
                 'source_text': 'FIRST ABILITY choose and discard a card.', 'cost': {}}
        second = {'trigger': 'event', 'operations': [{'op': 'draw', 'amount': 1}], 'optional': False, 'alternative': None,
                  'source_text': 'SECOND ABILITY draw a card.', 'cost': {}}
        s.bag = [{'controller': 0, 'source': None, 'card': s.players[0].hand[0], 'effect': first},
                 {'controller': 0, 'source': None, 'card': s.players[0].hand[1], 'effect': second}]
        snap = t.snapshot()
        self.assertEqual(snap['context']['step'], 'Choose which triggered ability to resolve first.')
        self.assertIsNone(snap['context']['card'])
        self.act(t, lambda a: a['kind'] == 'resolve' and a['index'] == 0, 0)
        snap = t.snapshot()
        self.assertTrue(snap['context']['text'].startswith('FIRST ABILITY'))
        self.assertNotIn('SECOND ABILITY', snap['prompt'])
        self.assertEqual(snap['context']['owner'], 0)

    def test_f05_a_choice_forced_by_the_bots_card_says_whose_it_is(self):
        s = self.bot_turn(self.state(hands=(self.mix[:2], [self.c('This Is Business')]), ink=(0, 3)))
        t = self.table(s)
        self.act(t, lambda a: a['kind'] == 'play', 1)
        self.bot_moves(t)
        snap = t.snapshot()
        ctx = snap['context']
        self.assertEqual(ctx['card'], self.c('This Is Business'))
        self.assertEqual(ctx['owner'], 1)
        # The step speaks to the human; the note goes with the quoted card text, whose "you" is the bot.
        self.assertNotIn('means', ctx['step'])
        self.assertEqual(ctx['note'], f"On {t.names[1]}'s card, “you” means {t.names[1]}.")
        self.assertTrue(snap['prompt'].startswith(f"{t.names[1]}'s This Is Business"))
        modes = self.views(snap, 'vm_choice_mode')
        self.assertEqual(len(modes), 2)
        self.assertTrue(all(v['label'].startswith('Choose: ') for v in modes))   # F08 on the bot's card
        # F08: each mode is worded from the human's side: the card's "you" is the bot, its "they" is you.
        bot = t.names[1]
        self.assertEqual({v['label'] for v in modes},
                         {f"Choose: You reveal your hand and discard a card of {bot}'s choice. You get 2 ink drops.",
                          f"Choose: {bot} draws a card and gets 2 ink drops."})

    def test_f05_a_choice_handed_to_another_effect_drops_the_old_header(self):
        # The bot's Marshmallow quests (next turn you may ready only one character), its Piglet heals at the end of
        # its turn, and your ready cap opens straight after Piglet's choice: the panel must not quote Piglet.
        from experiment_core import acting_seat
        marsh, piglet = self.c('Marshmallow - Cranky Climber'), self.c('Piglet - Cocoa Maker')
        s = self.bot_turn(self.state(boards=([{'card': self.mix[0], 'dry': True, 'ready': False},
                                              {'card': self.mix[1], 'dry': True, 'ready': False}],
                                             [{'card': marsh, 'dry': True}, {'card': piglet, 'dry': True},
                                              {'card': self.c('Hercules - True Hero'), 'dry': True, 'damage': 1}])))
        t = self.table(s)
        self.act(t, lambda a: a['kind'] == 'quest' and self.E.find(t.state, a['source'])[1].card == marsh, 1)
        self.bot_moves(t)
        self.act(t, lambda a: a['kind'] == 'end', 1)
        for _ in range(6):
            if acting_seat(t.state) == 1 and (t.state.bag or t.state.pending or t.state.selection):
                t.apply(self.E.legal_actions(t.state)[-1], 1)
        snap = self.settle(t)
        self.assertEqual((t.state.selection or {}).get('kind'), 'applied_ready_cap')
        self.assertNotEqual(snap['context']['card'], piglet)
        self.assertNotIn('Piglet', snap['prompt'])
        self.assertNotIn('SPECIAL RECIPE', snap['context']['text'] or '')
        self.assertIn('ready only 1', snap['context']['step'])
        # The cap has no source card of its own; the panel names the public card that set it.
        self.assertEqual((snap['context']['card'], snap['context']['owner']), (marsh, 1))
        self.assertIn('ICY BLAST', snap['context']['text'])

    def test_f05_a_choice_opened_as_a_trigger_finishes_is_not_that_triggers(self):
        # The bot's Scrooge McDuck resolves FORECLOSURE (no choice) at the end of its turn, and your ready cap from its
        # Marshmallow opens in that same step: the panel names Marshmallow's ICY BLAST, not Scrooge.
        from experiment_core import acting_seat
        marsh, scrooge = self.c('Marshmallow - Cranky Climber'), self.c('Scrooge McDuck - Ebenezer Scrooge')
        s = self.bot_turn(self.state(boards=([{'card': self.mix[0], 'dry': True, 'ready': False},
                                              {'card': self.mix[1], 'dry': True, 'ready': False}],
                                             [{'card': marsh, 'dry': True}, {'card': scrooge, 'dry': True}])))
        t = self.table(s)
        self.act(t, lambda a: a['kind'] == 'quest' and self.E.find(t.state, a['source'])[1].card == marsh, 1)
        self.bot_moves(t)
        self.act(t, lambda a: a['kind'] == 'end', 1)
        resolved = []
        for _ in range(6):
            if acting_seat(t.state) == 1 and (t.state.bag or t.state.pending or t.state.selection):
                a = self.E.legal_actions(t.state)[-1]
                resolved.append(a['kind'])
                t.apply(a, 1)
        self.assertIn('resolve', resolved)
        snap = self.settle(t)
        self.assertEqual((t.state.selection or {}).get('kind'), 'applied_ready_cap')
        self.assertEqual((snap['context']['card'], snap['context']['owner']), (marsh, 1))
        self.assertNotIn('Scrooge', snap['prompt'])
        self.assertNotIn('FORECLOSURE', snap['prompt'])
        self.assertTrue(snap['prompt'].startswith(f"{t.names[1]}'s Marshmallow - Cranky Climber: ICY BLAST"), snap['prompt'])

    def test_f05_a_challenges_damage_choice_belongs_to_the_challenge(self):
        # Your Big Nose (two damage barriers, so two ways to prevent the damage) challenges the bot's Joshua Sweet:
        # NO PATIENCE makes you discard first, then your damage-replacement choice opens. It is the challenge's.
        from experiment_core import acting_seat
        josh = self.c('Joshua Sweet - Field Surgeon')
        s = self.state(hands=(self.mix[:3], []), boards=([{'card': self.mix[0], 'dry': True}],
                                                         [{'card': josh, 'dry': True, 'ready': False}]))
        uid = s.players[0].board[0].uid
        for _ in range(2):
            s.timed.append({'target': uid, 'owner': 0, 'changes': {}, 'keywords': {}, 'restrictions': {}, 'permissions': {},
                            'damage_replacement': 'next_dealt_prevention', 'replacement_id': s.next_group,
                            'expires_phase': 'start', 'expires_turn': s.turn + 2})
            s.next_group += 1
        t = self.table(s)
        self.act(t, lambda a: a['kind'] == 'challenge', 0)
        self.bot_moves(t)
        for _ in range(4):
            st = t.state
            if not (acting_seat(st) == 0 and st.selection and st.selection.get('kind') != 'damage_replacement'):
                break
            t.apply(self.E.legal_actions(st)[0], 0)
        snap = self.settle(t)
        self.assertEqual((t.state.selection or {}).get('kind'), 'damage_replacement')
        ctx = snap['context']
        self.assertEqual((ctx['card'], ctx['owner']), (self.mix[0], 0))
        self.assertIn('challenges', ctx['text'])
        self.assertIn('Joshua Sweet', ctx['text'])
        self.assertNotIn('NO PATIENCE', snap['prompt'])

    def test_f17_the_lute_prices_a_revealed_shift_card_not_the_hand_card(self):
        # Kristoff's Lute reveals Max Goof - Chart Topper, which can Shift onto your Max Goof, while your hand holds
        # Boo - Energetic Child. The inherited payment view priced Boo as that Shift and the snapshot raised.
        lute, top = self.c("Kristoff's Lute"), self.c('Max Goof - Chart Topper')
        base, boo = self.c('Max Goof - Rebellious Teen'), self.c('Boo - Energetic Child')
        t = self.table(self.state(hands=([boo], []), boards=([{'card': lute, 'dry': True}, {'card': base, 'dry': True}], []),
                                  decks=([top] + self.mix, self.mix), ink=(9, 0)))
        self.act(t, lambda a: a['kind'] == 'activate', 0)
        snap = self.settle(t)
        self.assertEqual((t.state.selection or {}).get('kind'), 'playrule_top')
        shifts = [(v, a) for v, a in zip(snap['actions'], t.actions) if a.get('method') == 'shift']
        self.assertTrue(shifts)
        for v, a in shifts:
            self.assertIn('Shift Max Goof - Chart Topper onto', v['label'])
            pay = t.play_payment(a, top)
            self.assertEqual(v.get('payment'), pay)
            self.assertIsNotNone(pay)

    def test_f06_two_triggers_with_nothing_to_target_read_differently(self):
        # Two Mother's Necklaces and no character of yours: both end-of-turn triggers have no eligible target.
        neck = self.c("Mother's Necklace")
        t = self.table(self.state(boards=([{'card': neck, 'dry': True}, {'card': neck, 'dry': True}], [])))
        self.act(t, lambda a: a['kind'] == 'end', 0)
        snap = t.snapshot()
        idle = [v for v, a in zip(snap['actions'], t.actions) if a.get('no_target')]
        self.assertEqual(len(idle), 2)
        labels = [v['label'] for v in idle]
        self.assertEqual(len(set(labels)), 2)
        self.assertFalse(any('(option' in x for x in labels), labels)
        self.assertTrue(all("Mother's Necklace" in x and 'no eligible target' in x for x in labels), labels)

    def test_f08_the_bots_snowman_is_worded_for_the_human(self):
        s = self.bot_turn(self.state(hands=(self.mix[:2], [self.c('Do You Want to Build A Snowman?')]),
                                     boards=([{'card': self.mix[0], 'dry': True}], []), ink=(0, 3)))
        t = self.table(s)
        self.act(t, lambda a: a['kind'] == 'play', 1)
        self.bot_moves(t)
        snap = t.snapshot()
        bot = t.names[1]
        labels = {v['label'] for v in self.views(snap, 'vm_choice_mode')}
        self.assertEqual(labels, {f'Choose: YES! {bot} gains 3 lore.',
                                  'Choose: NO! You choose a character of yours and put that card on the bottom of your deck.'})
        self.assertFalse(any(label.startswith('Choose: YES! You') for label in labels))
        self.assert_clean_labels(snap)

    def test_f08_owner_voice_rewords_every_modal_card_of_the_catalog(self):
        import re
        from planner.play_server import drop_reminders, mode_bullets, owner_voice
        seen = 0
        for card in self.E.cards.values():
            for bullet in mode_bullets(card.get('source_text')):
                plain = drop_reminders(bullet)
                text = owner_voice(bullet, 'Planner')
                seen += 1
                # No reminder text and no "they / their" left: on the bot's card they are the human ("you").
                self.assertNotRegex(text, r'\b(they|their|theirs|them|themselves)\b|\(', card['label'])
                # The card's own "you" is the bot: "You draw a card" -> "Planner draws a card".
                if re.match(r'(YES! )?You \w+', plain):
                    self.assertRegex(text, r'^(YES! )?Planner \w+', card['label'])
        self.assertGreater(seen, 30)

    def test_f05_sing_together_names_the_song_and_the_total(self):
        song = self.c('Remember Me')
        t = self.table(self.state(hands=([song], []), boards=([{'card': x, 'dry': True} for x in self.mix[:4] + [self.c('Hercules - True Hero')]], [])))
        self.act(t, lambda a: a['kind'] == 'begin_singing', 0)
        snap = t.snapshot()
        self.assertEqual(snap['context']['card'], song)
        self.assertIn('Sing Together 6', snap['context']['step'])
        self.assertIn('(now 0)', snap['context']['step'])
        self.act(t, lambda a: a['kind'] == 'choose_singer', 0)
        snap = t.snapshot()
        self.assertEqual(len(snap['context']['chosen']), 1)
        self.assertIn('(now 1)', snap['context']['step'])

    # --- F06 / F10 ---
    def walk(self, value):
        if isinstance(value, dict):
            yield value
            for x in value.values():
                yield from self.walk(x)
        elif isinstance(value, list):
            for x in value:
                yield from self.walk(x)

    def run_op(self, label, op_name, owner=0, context=None, **kw):
        """Run one compiled operation of a card's text, as its owner, outside a full play."""
        op = next(d for d in self.walk(self.E.cards[self.c(label)].get('effects', [])) if d.get('op') == op_name)
        t = self.table(self.state(**kw))
        self.E._run_program(t.state, [op], owner, None, context or {'success': True, 'event': {}})
        self.settle(t)
        return t

    def test_f06_f10_every_button_says_what_it_does(self):
        tables = []
        t = self.table(self.state())
        self.E._run_program(t.state, [{'op': 'player_draw', 'side': 'any', 'amount': 5}], 0, None, {'success': True, 'event': {}})
        tables.append(t)
        t = self.table(self.state(ink=(3, 3)))
        self.E._run_program(t.state, [{'op': 'choice_unless_pay', 'payer': 'opponent', 'amount': 1,
                                       'operations': [{'op': 'lore', 'amount': 1}]}], 1, None, {'success': True, 'event': {}})
        tables.append(t)
        for label, op in [('Anna - Little Sister', 'zone_card'), ('Taran - Magically Armed', 'zone_transform'),
                          ('Bruno Madrigal - Seeing the Future', 'reveal_look')]:
            tables.append(self.run_op(label, op, discards=(self.mix[:2], self.mix[2:4])))
        locs = [c for c, d in self.E.cards.items() if d['type'] == 'Location' and d['cost'] <= 4 and not d['effects'] and not d.get('statics')][:2]
        tables.append(self.run_op('Fergus - Outpost Builder', 'playrule_instruction', hands=([locs[0], self.mix[0]], []),
                                  discards=([locs[1], self.mix[1]], [])))
        tables.append(self.run_op('Fairy Godmother - Magical Benefactor', 'playrule_top', owner=1,
                                  context={'success': True, 'event': {}, 'target_owner': 0}))
        t = self.table(self.state(boards=([{'card': self.c('Duchess - Cosmopolitan Cat'), 'dry': True}], [])))
        self.act(t, lambda a: a['kind'] == 'quest', 0)
        self.until(t, {'vm_reveal_place'})
        tables.append(t)
        expected = {'vm_player_draw': {'You draw 5 cards', f'{tables[0].names[1]} draws 5 cards'},
                    'vm_choice_pay': {"Don't pay", 'Pay 1 ink'},
                    'vm_zone_owner': {'Choose your discard', f"Choose {tables[0].names[1]}'s discard"},
                    'vm_zone_player': {'Choose yourself', f'Choose {tables[0].names[1]}'}}
        seen = set()
        for t in tables:
            snap = t.snapshot()
            self.assertEqual(snap['actor'], 0)
            self.assert_clean_labels(snap)
            for kind, labels in expected.items():
                rows = self.views(snap, kind)
                if rows:
                    seen.add(kind)
                    self.assertEqual({v['label'] for v in rows}, labels)
        self.assertEqual(seen, set(expected))
        fergus = tables[5].snapshot()
        self.assertEqual({(v['zone'], v['choice_card']) for v in fergus['actions'] if v.get('zone')},
                         {('hand', locs[0]), ('discard', locs[1])})
        place = self.views(tables[7].snapshot(), 'vm_reveal_place')
        self.assertEqual(len({v['label'] for v in place}), 2)

    # --- F07 ---
    def test_f07_a_discard_payment_names_the_hand_card(self):
        t = self.table(self.state(hands=(self.mix[:3], []),
                                  boards=([{'card': self.c('Goliath - Transformed Warrior'), 'dry': True, 'damage': 2}],
                                          [{'card': self.mix[3], 'dry': True}])))
        op = next(d for d in self.walk(self.E.cards[self.c('Goliath - Transformed Warrior')]['effects'])
                  if d.get('op') == 'discard_payment')
        self.E._run_program(t.state, [op], 0, 1, {'success': True, 'event': {}})
        snap = self.settle(t)
        rows = self.views(snap, 'vm_discard_payment')
        self.assertTrue(rows)
        hand = snap['observation']['players'][0]['hand']
        for v in rows:
            self.assertEqual(v['choice_card'], hand[v['index']])
            self.assertEqual(v['hand_index'], v['index'])
            self.assertEqual(v['label'], 'Discard ' + self.name(hand[v['index']]))
            self.assertEqual(v['choice_text'], 'Discard')

    # --- F08 ---
    def test_f08_modes_are_named(self):
        t = self.table(self.state(hands=([self.c('Make the Potion')], []),
                                  boards=([], [{'card': self.c('Broken Pod'), 'dry': True},
                                               {'card': self.c('Alien - True Believer'), 'dry': True, 'damage': 1}]), ink=(2, 0)))
        self.act(t, lambda a: a['kind'] == 'play', 0)
        self.until(t, {'vm_branch'})
        labels = {v['label'] for v in self.views(t.snapshot(), 'vm_branch')}
        self.assertEqual(labels, {'Choose: Banish chosen item.', 'Choose: Deal 2 damage to chosen damaged character.'})

    # --- F11 ---
    def test_f11_bruno_names_every_card_quickly(self):
        # Which names may be named is the engine's rule (5.2.6: the name line, not name + version), so no count
        # is pinned here. The page's job: every name the engine offers, once, under its own label, and quickly.
        import time
        t = self.table(self.state())
        self.E._run_program(t.state, [{'op': 'reveal_name', 'lore': 3}], 0, None, {'success': True, 'event': {}})
        start = time.time()
        snap = t.snapshot()
        self.assertLess(time.time() - start, 3)
        rows = self.views(snap, 'vm_reveal_name')
        offered = [a['name'] for a in t.actions if a['kind'] == 'vm_reveal_name']
        self.assertEqual([v['name'] for v in rows], offered)
        names = set(offered)
        self.assertEqual(len(names), len(offered))
        unnameable = [d['label'] for d in self.E.cards.values() if d['label'] not in names and d['base_name'] not in names]
        self.assertEqual(unnameable, [])
        self.assertEqual(len({v['label'] for v in rows}), len(rows))
        for v in rows:
            self.assertEqual(v['label'], f"Name “{v['name']}”")
        self.assertEqual(snap['context']['step'], 'Name a card.')

    # --- F12 ---
    def test_f12_merlins_wand_names_the_revealed_pair(self):
        mickeys = [c for c, d in self.E.cards.items() if d['base_name'] == 'Mickey Mouse' and d['type'] == 'Character'
                   and 'Shift' not in d['keywords'] and not d['effects'] and not d.get('statics')][:3]
        t = self.table(self.state(hands=(mickeys + [self.mix[0]], []),
                                  boards=([{'card': self.c("Merlin's Wand"), 'dry': True}, {'card': self.mix[1], 'dry': True}], []),
                                  ink=(3, 0)))
        snap = t.snapshot()
        rows = [(v, a) for v, a in zip(snap['actions'], t.actions) if a['kind'] == 'activate' and a.get('extra_costs')]
        self.assertEqual(len(rows), 3)
        for v, a in rows:
            pair = next(c for c in a['extra_costs'] if c['kind'] == 'reveal_name_pair')['values']
            names = [self.name(t.state.players[0].hand[i]) for i in pair]
            self.assertTrue(v['label'].endswith(f" · reveal {names[0]} and {names[1]}"), v['label'])
        self.assertEqual(len({v['label'] for v, _ in rows}), 3)

    # --- F13 ---
    def test_f13_two_copies_of_a_base_are_told_apart(self):
        mickey = next(c for c, d in self.E.cards.items() if d['base_name'] == 'Mickey Mouse' and d['type'] == 'Character'
                      and 'Shift' not in d['keywords'] and not d['effects'] and not d.get('statics'))
        t = self.table(self.state(hands=([self.c('Mickey Mouse - Brave Little Prince')], []),
                                  boards=([{'card': mickey, 'dry': True}, {'card': mickey, 'dry': True}], []), ink=(9, 0)))
        snap = t.snapshot()
        shifts = sorted(self.views(snap, 'shift'), key=lambda v: v['source'])
        self.assertEqual([v['label'].split('(')[-1] for v in shifts], ['copy 1)', 'copy 2)'])
        self.assertEqual(len({v['label'] for v in shifts}), 2)

    # --- F14 ---
    def test_f14_alternative_plays_name_their_bases_and_costs(self):
        toys = [self.c('Bo Peep - Caring Shepherd'), self.c('Bullseye - Loyal Horse')]
        t = self.table(self.state(hands=([self.c("Hand-in-the-Box - Sid's Toy")], []), discards=(toys, [])))
        snap = t.snapshot()
        rows = self.views(snap, 'play_rule')
        self.assertEqual(len(rows), 2)
        for toy in toys:
            self.assertEqual(sum(self.name(toy) in v['label'] for v in rows), 1)
        minnies = [c for c, d in self.E.cards.items() if d['base_name'] == 'Minnie Mouse' and d['type'] == 'Character'
                   and 'Shift' not in d['keywords'] and not d['effects'] and not d.get('statics')][:2]
        mickey = next(c for c, d in self.E.cards.items() if d['base_name'] == 'Mickey Mouse' and d['type'] == 'Character'
                      and 'Shift' not in d['keywords'] and not d['effects'] and not d.get('statics'))
        t = self.table(self.state(hands=([self.c('Mickey Mouse & Minnie Mouse - Adventuring Duo')], []),
                                  boards=([{'card': x, 'dry': True} for x in [mickey] + minnies], []), ink=(10, 0)))
        rows = self.views(t.snapshot(), 'shift_variant')
        self.assertTrue(rows)
        self.assertEqual(len({v['label'] for v in rows}), len(rows))
        for v in rows:
            self.assertIn(self.name(mickey), v['label'])
            self.assertTrue(any(self.name(m) in v['label'] for m in minnies))

    # --- F15 ---
    def test_f15_hand_costs_are_what_you_would_pay(self):
        chars = [self.c(n) for n in ('Hercules - True Hero', 'Bo Peep - Caring Shepherd', 'Bullseye - Loyal Horse')]
        t = self.table(self.state(hands=([self.c('Jumba Jookiba - Prolific Inventor'), self.c('Gramma Tala - Connected to Nature')], []),
                                  boards=([{'card': x, 'dry': True} for x in chars], []), ink=(6, 0)))
        snap = t.snapshot()
        s = t.state
        self.assertEqual(snap['hand_costs'], [self.E.play_cost(s, self.E.cards[str(c)]) for c in s.players[0].hand])
        self.assertNotEqual(snap['hand_costs'], [self.E.cards[str(c)]['cost'] for c in s.players[0].hand])
        boost = {'card': self.c('Fairy Godmother - Magical Benefactor'), 'dry': True}
        loc = self.c('Agrabah - Marketplace')
        t = self.table(self.state(boards=([boost, {'card': chars[0], 'dry': True}, {'card': loc, 'dry': True}], []), ink=(6, 0)))
        snap = t.snapshot()
        for kind in ('boost', 'move'):
            rows = self.views(snap, kind)
            self.assertTrue(rows, kind)
            self.assertTrue(all(v.get('payment') for v in rows), kind)

    # --- F17 ---
    def test_f17_the_revealed_top_card_is_shown_and_priced(self):
        mickey = next(c for c, d in self.E.cards.items() if d['base_name'] == 'Mickey Mouse' and d['type'] == 'Character'
                      and 'Shift' not in d['keywords'] and not d['effects'] and not d.get('statics'))
        prince = self.c('Mickey Mouse - Brave Little Prince')
        t = self.table(self.state(boards=([{'card': self.c("Kristoff's Lute"), 'dry': True}, {'card': mickey, 'dry': True}], []),
                                  decks=([prince] + self.mix, self.mix), ink=(9, 0), drops=(1, 0)))
        self.act(t, lambda a: a['kind'] == 'activate', 0)
        snap = self.settle(t)
        self.assertEqual(snap['observation']['selection']['kind'], 'playrule_top')
        self.assertEqual(snap['observation']['selection']['visible_cards'], [prince])
        rows = self.views(snap, 'vm_playrule')
        decline = next(v for v in rows if v.get('decline'))
        self.assertTrue(decline['label'].startswith("Don't play Mickey Mouse - Brave Little Prince"))
        cost = self.E.play_cost(t.state, self.E.cards[prince])
        paid = [v for v in rows if v.get('method') == 'paid']
        self.assertTrue(paid)
        for v in paid:
            self.assertEqual(v['choice_card'], prince)
            self.assertEqual(v['payment']['ready_ink'] + v['payment']['ink_drops'], cost)
        self.assertIn(f'Play Mickey Mouse - Brave Little Prince for {cost} ink', [v['label'] for v in paid])
        resolve = next(m for m in t.moves if m['kind'] == 'resolve_action')
        self.assertIn({'event': 'reveal', 'player': 0, 'card': prince}, resolve['events'])     # F22: your own reveal

    # --- F18 / F19 ---
    def test_f18_f19_cards_under_permanents_ink_drops_and_a_public_deck_top(self):
        beakley = self.c('Mrs. Beakley - Former S.H.U.S.H. Agent')
        boards = [{'card': self.c('The Black Cauldron'), 'dry': True, 'under': [{'card': beakley, 'faceup': True}]},
                  {'card': self.c('Fairy Godmother - Magical Benefactor'), 'dry': True,
                   'under': [{'card': self.mix[2], 'faceup': False}, {'card': self.mix[3], 'faceup': False}]},
                  {'card': self.c('Roz - Always Watching'), 'dry': True}]
        bot_top = self.c('Hercules - True Hero')
        t = self.table(self.state(hands=([self.mix[0]], []), boards=(boards, []), decks=(self.mix, [bot_top] + self.mix),
                                  drops=(2, 1)))
        self.act(t, lambda a: a['kind'] == 'ink', 0)
        snap = t.snapshot()
        for view in (snap['view'], snap['moves'][-1]['after']):
            rows = view['sides'][0]['board']
            self.assertEqual(rows[0]['under_cards'], [beakley])
            self.assertEqual(rows[1]['under_cards'], [None, None])
            self.assertEqual(rows[2]['under_cards'], [])
            self.assertEqual(view['sides'][1]['deck_top'], bot_top)
            self.assertIsNone(view['sides'][0]['deck_top'])
            self.assertEqual([side['ink_drops'] for side in view['sides']], [2, 1])
        self.assertIn(beakley, snap['cards'])
        self.assertIn(bot_top, snap['cards'])

    # --- F20 ---
    def test_f20_end_turn_says_why_it_is_missing(self):
        t = self.table(self.state(hands=([self.mix[0]], []),
                                  boards=([{'card': self.c('Liquidator - Iced Over'), 'dry': True}, {'card': self.mix[1], 'dry': True}],
                                          [{'card': self.mix[3], 'dry': True, 'ready': False}]), ink=(1, 0)))
        snap = t.snapshot()
        self.assertFalse(any(v['kind'] == 'end' for v in snap['actions']))
        liquidator = next(b['uid'] for b in snap['view']['sides'][0]['board'] if b['card'] == self.c('Liquidator - Iced Over'))
        self.assertEqual(snap['end_blocked']['uids'], [liquidator])
        self.assertIn('Reckless', snap['end_blocked']['text'])
        self.assertIn('Liquidator - Iced Over', snap['end_blocked']['text'])
        self.assertEqual(snap['hand_costs'], [1])

    # --- F21 ---
    def test_f21_destinations_follow_the_pick_order(self):
        s = self.bot_turn(self.state(hands=([], [self.c('The Family Scattered')]),
                                     boards=([{'card': x, 'dry': True} for x in self.mix[:3]], []), ink=(0, 8)))
        t = self.table(s)
        self.act(t, lambda a: a['kind'] == 'play', 1)
        self.bot_moves(t)
        snap = t.snapshot()
        self.assertEqual(snap['context']['owner'], 1)
        self.assertTrue(snap['context']['step'].startswith('Choose 3 of your characters'))
        for _ in range(3):
            self.act(t, lambda a: a['kind'] == 'vm_linked_family', 0)
        starts = ['Return ', 'Put ', 'Put ']
        ends = [' to your hand', ' on the bottom of your deck', ' on top of your deck']
        steps = ['Choose the character to return to your hand', 'Choose the character to put on the bottom of your deck',
                 'Choose the character to put on top of your deck']
        for i in range(3):
            snap = t.snapshot()
            if not self.views(snap, 'vm_linked_destination'):
                break
            self.assertTrue(snap['context']['step'].startswith(steps[i]))
            self.assertEqual(len(snap['context']['chosen']), i)
            for v in self.views(snap, 'vm_linked_destination'):
                self.assertTrue(v['label'].startswith(starts[i]) and v['label'].endswith(ends[i]), v['label'])
            self.act(t, lambda a: a['kind'] == 'vm_linked_destination', 0)
            self.settle(t)

    def test_f21_heal_amount_names_and_marks_its_character(self):
        herc = self.c('Hercules - True Hero')
        t = self.table(self.state(boards=([{'card': self.c('Piglet - Cocoa Maker'), 'dry': True},
                                           {'card': herc, 'dry': True, 'damage': 2}], [])))
        t.apply(next(a for a in self.E.legal_actions(t.state) if a['kind'] == 'end'), 0)
        found = False
        for _ in range(4):
            snap = self.settle(t)
            rows = self.views(snap, 'vm_heal_amount')
            if not rows:
                break
            subject = rows[0]['subject']
            card = next(b['card'] for b in snap['view']['sides'][0]['board'] if b['uid'] == subject)
            for v in rows:
                self.assertEqual(v['subject'], subject)
                self.assertEqual(v['label'], f"Remove {v['amount']} damage from {self.name(card)}")
                self.assertEqual(v['choice_text'], f"Remove {v['amount']} damage")
            self.assertTrue(snap['context']['step'].startswith(f'Choose how much damage to remove from {self.name(card)}'))
            found |= card == herc and len(rows) == 3
            t.apply(t.actions[-1], 0)
        self.assertTrue(found)

    # --- F22 ---
    def test_f22_revealed_cards_reach_the_move_log(self):
        bot_hand = [self.mix[0], self.mix[1], self.c('Hercules - True Hero')]
        t = self.table(self.state(hands=([self.c('Copper - Hound Pup')], bot_hand), ink=(1, 0)))
        self.act(t, lambda a: a['kind'] == 'play', 0)
        self.settle(t)
        self.act(t, lambda a: a['kind'] == 'vm_reveal_hand_player' and a['player'] == 1, 0)
        move = t.moves[-1]
        reveals = [ev for ev in move['events'] if ev['event'] == 'reveal']
        self.assertEqual(sorted(ev['card'] for ev in reveals), sorted(bot_hand))
        self.assertTrue(all(ev['player'] == 1 for ev in reveals))
        names = ', '.join(self.name(c) for c in bot_hand)
        self.assertIn(f'{t.names[1]} reveals {names}', move['summary'])
        snap = t.snapshot()
        for c in bot_hand:
            self.assertIn(c, snap['cards'])

    # --- F23 ---
    def test_f23_a_free_play_from_the_discard_names_that_card(self):
        secret = self.c('Maleficent - Exultant Spellcaster')
        big_nose = self.c('Big Nose - Lovesick Poet')
        s = self.state(hands=([], [secret, self.mix[2]]), discards=([], [big_nose, self.mix[3]]))
        s.active = 1
        t = self.table(s)
        self.E._run_program(t.state, [{'op': 'play_free', 'filter': {'type': 'Character', 'max_cost': 2}, 'zone': 'discard'}],
                            1, None, {'success': True, 'event': {}})
        action = next(a for a in self.E.legal_actions(t.state) if a['kind'] == 'vm_play_free'
                      and str(t.state.players[1].discard[a['index']]) == big_nose)
        t.apply(action, 1)
        self.assertEqual(t.moves[-1]['card'], big_nose)
        self.assertIn(self.name(big_nose), t.moves[-1]['text'])
        snap = t.snapshot()
        self.assertNotIn(secret, snap['cards'])
        self.assertFalse(any(self.name(secret) in m['text'] for m in snap['moves']))

    # --- F24 ---
    def test_f24_the_bots_public_choices_are_named(self):
        bot_char = self.c('Hercules - True Hero')
        t = self.table(self.state(hands=([self.c('Do You Want to Build A Snowman?')], [self.mix[0]]),
                                  boards=([], [{'card': bot_char, 'dry': True}]), ink=(3, 0)))
        self.act(t, lambda a: a['kind'] == 'play', 0)
        self.settle(t)
        from experiment_core import acting_seat
        self.assertEqual(acting_seat(t.state), 1)
        self.act(t, lambda a: a['kind'] == 'vm_choice_mode' and a['index'] == 1, 1)
        self.assertTrue(t.moves[-1]['text'].startswith('Choose: NO!'), t.moves[-1]['text'])
        if acting_seat(t.state) == 1 and any(a['kind'] == 'vm_choose' for a in self.E.legal_actions(t.state)):
            self.act(t, lambda a: a['kind'] == 'vm_choose', 1)
            self.assertEqual(t.moves[-1]['text'], f'Choose {self.name(bot_char)}')
        self.assertFalse(any(m['text'] in ('Choice mode', 'Choose') for m in t.moves))
        self.assertNotIn(self.name(self.mix[0]), ' '.join(m['text'] for m in t.moves))

    # --- F27 ---
    def test_f27_damage_moves_say_from_where_to_where(self):
        cards = [self.c(n) for n in ('Hercules - True Hero', 'Bo Peep - Caring Shepherd', 'Bullseye - Loyal Horse',
                                     'Alien - True Believer')]
        t = self.table(self.state(hands=([self.c('Belle - Accomplished Mystic')], []),
                                  boards=([{'card': cards[0], 'dry': True, 'damage': 2}, {'card': cards[1], 'dry': True, 'damage': 1}],
                                          [{'card': cards[2], 'dry': True, 'damage': 1}, {'card': cards[3], 'dry': True}]), ink=(5, 0)))
        self.act(t, lambda a: a['kind'] == 'play', 0)
        snap = self.settle(t)
        rows = [v for v in snap['actions'] if v['kind'] == 'resolve' and v.get('amount') is not None]
        self.assertTrue(rows)
        board = {b['uid']: b['card'] for side in snap['view']['sides'] for b in side['board']}
        for v in rows:
            self.assertEqual(v['label'], f"Belle - Accomplished Mystic: move {v['amount']} damage from "
                                         f"{self.name(board[v['target']])} to {self.name(board[v['to_target']])}")
            self.assertEqual(v['choice_text'], f"Move {v['amount']} damage")
        self.assert_clean_labels(snap)

    # --- Round 2: verification of the fixes ---
    def no_option_numbers(self, snap):
        for v in snap['actions']:
            for field in ('label', 'choice_text', 'trigger'):
                self.assertNotIn('(option', v.get(field) or '', v)

    def banish_two(self, permanent, victims, at_location=False):
        t = self.table(self.state(boards=([{'card': permanent, 'dry': True}] + [{'card': x, 'dry': True} for x in victims], [])))
        s = t.state
        if at_location:
            for b in s.players[0].board[1:]:
                b.location = s.players[0].board[0].uid
        self.E.remove_batch(s, [(0, b) for b in s.players[0].board[1:]], 'discard')      # banished at once
        return t, self.settle(t)

    def test_f06_two_triggers_that_ink_different_cards_name_their_card(self):
        herc, bo = self.c('Hercules - True Hero'), self.c('Bo Peep - Caring Shepherd')
        for card, ability in (('Belle - Snowfield Strategist', 'Winter Stockpile'), ('Motunui - Island Paradise', 'Reincarnation')):
            t, snap = self.banish_two(self.c(card), [herc, bo], at_location=card.startswith('Motunui'))
            self.assertEqual(snap['context']['step'], 'Choose which triggered ability to resolve first.')
            self.assertEqual({v['label'] for v in snap['actions']},
                             {f'Resolve {card} · {ability} ({self.name(herc)} banished)',
                              f"Decline {card}'s {ability} ({self.name(herc)} banished)",
                              f'Resolve {card} · {ability} ({self.name(bo)} banished)',
                              f"Decline {card}'s {ability} ({self.name(bo)} banished)"})
            self.assertEqual(len({v['same'] for v in snap['actions']}), 4)
            self.no_option_numbers(snap)

    def test_f06_triggers_that_resolve_the_same_way_fold(self):
        floodborn = next(c for c, d in self.E.cards.items() if 'Floodborn' in d.get('classifications', [])
                         and d['type'] == 'Character' and not d['effects'] and not d.get('statics'))
        marian = 'Maid Marian - Created by the Vine'
        t, snap = self.banish_two(self.c(marian), [floodborn, floodborn])
        rows = self.views(snap, 'resolve')
        self.assertEqual(len(rows), 4)                      # two INKFLOW triggers: a Resolve and a Decline each
        self.assertEqual(len({v['same'] for v in rows}), 2)  # ...that do the same thing: one Use, one Decline
        self.assertEqual({v['label'] for v in rows}, {f"Use {marian}'s Inkflow", f"Decline {marian}'s Inkflow"})
        self.assertEqual(snap['context']['step'], f"You may use {marian}'s Inkflow.")
        self.assertEqual(snap['context']['card'], self.c(marian))
        self.no_option_numbers(snap)
        # One Maid Marian banished (she is Floodborn), another still in play: both INKFLOW triggers read the same
        # and do the same thing, so they fold too.
        t, snap = self.banish_two(self.c(marian), [self.c(marian)])
        rows = self.views(snap, 'resolve')
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({v['same'] for v in rows}), 2)
        self.no_option_numbers(snap)

    def test_f27_amounts_of_two_triggers_belong_to_their_trigger(self):
        herc, bo, alien = self.c('Hercules - True Hero'), self.c('Bo Peep - Caring Shepherd'), self.c('Alien - True Believer')
        t = self.table(self.state(hands=([self.c('Gurgi - Apple Lover')], []),
                                  boards=([{'card': self.c('Coconut Basket'), 'dry': True}, {'card': herc, 'dry': True, 'damage': 2},
                                           {'card': bo, 'dry': True, 'damage': 1}], [{'card': alien, 'dry': True, 'damage': 1}]),
                                  ink=(4, 0)))
        self.act(t, lambda a: a['kind'] == 'play', 0)
        snap = self.settle(t)
        triggers = {v['index']: v['trigger'] for v in self.views(snap, 'resolve')}
        self.assertEqual(set(triggers.values()), {"Gurgi - Apple Lover's Happy Day", "Coconut Basket's Consider the Coconut"})
        for v in self.views(snap, 'resolve'):
            if v.get('amount') is not None:
                self.assertEqual(v['choice_text'], f"Remove {v['amount']} damage")
        self.no_option_numbers(snap)
        self.assert_clean_labels(snap)
        # Two Coconut Baskets: the copies are named.
        t = self.table(self.state(hands=([self.mix[0]], []),
                                  boards=([{'card': self.c('Coconut Basket'), 'dry': True}, {'card': self.c('Coconut Basket'), 'dry': True},
                                           {'card': herc, 'dry': True, 'damage': 2}], []), ink=(4, 0)))
        self.act(t, lambda a: a['kind'] == 'play', 0)
        snap = self.settle(t)
        self.assertEqual({v['trigger'] for v in self.views(snap, 'resolve')},
                         {"Coconut Basket (copy 1)'s Consider the Coconut", "Coconut Basket (copy 2)'s Consider the Coconut"})
        self.no_option_numbers(snap)

    def test_f10_a_keyword_trigger_is_named_by_its_keyword(self):
        taran = 'Taran - Pig Keeper'
        t = self.table(self.state(boards=([{'card': self.c(taran), 'dry': True}, {'card': self.mix[1], 'dry': True}], [])))
        self.act(t, lambda a: a['kind'] == 'quest', 0)
        snap = self.settle(t)
        labels = {v['label'] for v in self.views(snap, 'resolve')}
        self.assertIn(f"Decline {taran}'s Support", labels)
        self.assertIn(f"Resolve {taran} · Support → {self.name(self.mix[1])}", labels)
        self.assertIn(f"Decline {taran}'s Follow the Pig", labels)
        self.act(t, lambda a: a['kind'] == 'resolve' and a.get('target') is not None, 0)
        self.assertEqual(t.moves[-1]['ability']['name'], 'Support')
        self.assertTrue(t.moves[-1]['ability']['text'].startswith('Support (Whenever this character quests'))

    def test_f09_a_lone_trigger_you_may_use_says_so(self):
        cinderella = next(self.name(c) for c, d in self.E.cards.items() if 'BESPOKE DESIGN' in (d.get('source_text') or ''))
        t = self.table(self.state(hands=(self.mix[:2], []), boards=([{'card': self.c(cinderella), 'dry': True}], []), ink=(2, 0)))
        t.apply(next(a for a in self.E.legal_actions(t.state) if a['kind'] == 'end'), 0)
        snap = self.settle(t)
        self.assertEqual(snap['context']['step'], f"You may use {cinderella}'s Bespoke Design.")
        self.assertEqual({v['label'] for v in snap['actions']},
                         {f"Use {cinderella}'s Bespoke Design", f"Decline {cinderella}'s Bespoke Design"})

    def test_f09_a_card_put_into_a_deck_goes_to_the_bottom(self):
        t = self.run_op('Broken Pod', 'zone_card', discards=(self.mix[:2], self.mix[2:4]))
        self.act(t, lambda a: a['kind'] == 'vm_zone_owner' and a['player'] == 0, 0)
        snap = self.settle(t)
        self.assertEqual(snap['context']['step'], 'Choose a card from your discard to put on the bottom of your deck.')
        rows = self.views(snap, 'vm_zone_card')
        self.assertTrue(rows)
        for v in rows:
            self.assertEqual(v['label'], f"Put {self.name(v['choice_card'])} from your discard on the bottom of your deck")
            self.assertEqual(v['choice_text'], 'Put on the bottom of your deck')
            after = self.E.step(t.state, t.actions[v['id']])
            self.assertEqual(str(after.players[0].deck[-1]), v['choice_card'])      # the engine agrees

    def test_ink_from_the_discard_says_so(self):
        card = self.c('Everything Else Is Obsolete')
        t = self.table(self.state(hands=([card], []), boards=([{'card': self.c('Moana - Curious Explorer'), 'dry': True}], []),
                                  discards=([card], [])))
        labels = sorted(v['label'] for v in self.views(t.snapshot(), 'ink'))
        self.assertEqual(labels, [f'Ink {self.name(card)}', f'Ink {self.name(card)} from your discard'])

    def test_f12_merlins_wand_names_the_shared_name_of_a_dual_name_pair(self):
        duo = self.c('Mickey Mouse & Minnie Mouse - Adventuring Duo')
        t = self.table(self.state(hands=([duo, duo, self.mix[0]], []),
                                  boards=([{'card': self.c("Merlin's Wand"), 'dry': True}, {'card': self.mix[1], 'dry': True}], []),
                                  ink=(3, 0)))
        snap = t.snapshot()
        rows = [(v, a) for v, a in zip(snap['actions'], t.actions) if a['kind'] == 'activate' and a.get('extra_costs')]
        self.assertEqual(len(rows), 3)
        for v, a in rows:
            name = next(c for c in a['extra_costs'] if c['kind'] == 'reveal_name_pair')['name']
            self.assertTrue(v['label'].endswith(f'(name “{name}”)'), v['label'])
        self.no_option_numbers(snap)

    def test_f14_copies_paying_for_hand_in_the_box_fold(self):
        bo = self.c('Bo Peep - Caring Shepherd')
        t = self.table(self.state(hands=([self.c("Hand-in-the-Box - Sid's Toy")], []), discards=([bo, bo], [])))
        rows = self.views(t.snapshot(), 'play_rule')
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({v['same'] for v in rows}), 1)
        self.assertEqual(len({v['label'] for v in rows}), 1)
        self.assertNotIn('(option', rows[0]['label'])

    def test_the_bots_picks_among_facedown_cards_name_no_position(self):
        # Minnie Mouse - Urban Visionary's ALL BY DESIGN: the bot looks at its inkwell and takes a card back.
        minnie = {'card': self.c('Minnie Mouse - Urban Visionary'), 'dry': True, 'ready': False}
        t = self.table(self.bot_turn(self.state(hands=([], [self.mix[0]]), boards=([], [minnie]), ink=(0, 3))))
        t.apply(next(a for a in self.E.legal_actions(t.state) if a['kind'] == 'end'), 1)
        from experiment_core import acting_seat
        for _ in range(10):
            acts = self.E.legal_actions(t.state)
            if acting_seat(t.state) != 1 or not acts or t.state.active != 1:
                break
            pick = (next((a for a in acts if a['kind'] == 'vm_reveal_inkwell_look' and a.get('accept')), None)
                    or next((a for a in acts if a['kind'] == 'vm_reveal_inkwell_take' and a.get('index') == 1), None)
                    or next((a for a in acts if not a.get('skip')), acts[0]))
            t.apply(pick, 1)
        took = [m for m in t.moves if m['kind'] == 'vm_reveal_inkwell_take']
        self.assertTrue(took)
        self.assertEqual(took[0]['text'], 'Put a card from its inkwell into its hand')
        # Visiting Christmas Past: a facedown card from under a permanent into the bot's inkwell.
        jasmine = {'card': self.c('Jasmine - Soothing Princess'), 'dry': True,
                   'under': [{'card': self.mix[0], 'faceup': False}, {'card': self.mix[1], 'faceup': False}]}
        t = self.table(self.bot_turn(self.state(boards=([], [jasmine]))))
        op = next(d for d in self.walk(self.E.cards[self.c('Visiting Christmas Past')]['effects']) if d.get('op') == 'zone_under_to_ink')
        self.E._run_program(t.state, [op], 1, None, {'success': True, 'event': {}})
        labels = {t.label(a, 1) for a in self.E.legal_actions(t.state) if a['kind'] == 'vm_zone_under_ink'}
        self.assertEqual(labels, {'Put a facedown card from under Jasmine - Soothing Princess into its inkwell'})

    def test_f22_a_move_does_not_reveal_its_own_card_again(self):
        song = self.c('Remember Me')
        t = self.table(self.state(hands=([song], []), boards=([{'card': x, 'dry': True} for x in self.mix[:4] + [self.c('Hercules - True Hero')]], [])))
        self.act(t, lambda a: a['kind'] == 'begin_singing', 0)
        self.assertEqual(t.moves[-1]['card'], song)
        self.assertFalse([ev for ev in t.moves[-1]['events'] if ev['event'] == 'reveal' and ev['card'] == song])
        # Simba - King in the Making reveals the top card and plays it in one move.
        herc = self.c('Hercules - True Hero')
        t = self.run_op('Simba - King in the Making', 'reveal_top', decks=([herc] + self.mix, self.mix))
        self.act(t, lambda a: a['kind'] == 'vm_reveal_play', 0)
        move = t.moves[-1]
        self.assertEqual(move['card'], herc)
        self.assertFalse([ev for ev in move['events'] if ev['event'] == 'reveal' and ev['card'] == herc])


if __name__ == '__main__':
    unittest.main()
