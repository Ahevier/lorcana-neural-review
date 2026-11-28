"""Card-by-card rules audit, batch 21 (Minnie Mouse - Tiny Tim's Mother .. Mrs. Incredible - Super Stretchy).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
rules is pinned. Errors this audit found are described in data/audit-notes/21.json and deliberately not
pinned here.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_21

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
EXPORT_JSON = LAB / 'engine-rs/data/executable.min.json'
BATCH = BATCHES / '21.txt'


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

    @property
    def bob(self):  # Mr. Incredible - Bob Parr: vanilla 1-cost 2/2 Super Hero
        return self.c('Mr. Incredible - Bob Parr')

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

    def quests(self, s):
        """Labels of the characters offered a quest."""
        out = []
        for a in self.actions(s):
            if a['kind'] == 'quest':
                _, b = self.e.find(s, a['source'])
                out.append(self.e.cards[b.card]['label'])
        return sorted(out)

    def end_turn(self, s):
        s = self.step(s, lambda a: a['kind'] == 'end')
        return self.settle(s)


def exerted(card, **extra):
    return {'card': card, 'ready': False, 'dry': True, **extra}


def damaged(card, damage, **extra):
    return {'card': card, 'damage': damage, 'dry': True, **extra}


class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the engine catalog and the Rust export for every batch card."""

    def test_printed_cost_ink_type_stats_classifications_keywords_match_catalog(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        export = {c['label']: c for c in json.loads(EXPORT_JSON.read_text())['cards']}
        for label in [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]:
            with self.subTest(card=label):
                p, c, r = printed[label], self.e.cards[self.by[label]], export[label]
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
                self.assertEqual(r['keywords'], keywords, 'Rust export keywords')
                # Both engines run the same programs (the Python catalog only adds source text and an id).
                strip = lambda effects: [{k: v for k, v in e.items() if k not in ('source_text', 'ontology_effect')} for e in effects]
                self.assertEqual(strip(c['effects']), r['effects'])
                self.assertEqual(c['statics'], r['statics'])

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        """Cards whose only text is reminder text for keywords (or nothing) compile to no effects or statics."""
        expected = {"Minnie Mouse - Tiny Tim's Mother": {'Support': 1}, 'Miriam Mendelsohn - Front-Row Fan': {'Support': 1},
                    'Moana - Undeterred Voyager': {'Evasive': 1}, "Mor'du - Wicked with Pride": {'Rush': 1},
                    'Morgana Macawber - Self-Centered Spellcaster': {}, 'Mr. Incredible - Bob Parr': {},
                    'Mrs. Beakley - Former S.H.U.S.H. Agent': {'Bodyguard': 1}, 'Mrs. Hasagawa - Fruit Vendor': {}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual((c['keywords'], c['effects'], c['statics']), (keywords, [], []))

    def test_shift_cards_shift_onto_their_own_name(self):
        """8.10.1: Shift N onto a character with the same name; the numbers match the printed Shift costs."""
        for label, name, n in (('Morgana Macawber - Reformed Spellcaster', 'Morgana Macawber', 4),
                               ('Mr. Incredible - Super Strong', 'Mr. Incredible', 3),
                               ('Mrs. Incredible - Determined Rescuer', 'Mrs. Incredible', 5)):
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual((c['keywords']['Shift'], c['shift_names']), (n, [name]))



class MinnieMirabelMirageMiriam(AuditBase):
    def _visionary(self, ready=False):
        s = self.scenario(boards=[[self.c('Minnie Mouse - Urban Visionary') if ready else exerted(self.c('Minnie Mouse - Urban Visionary'))], []])
        s.players[0].inkwell = [self.e._physical(s, cid) for cid in (self.geese, self.abuelita, self.callaghan)]
        s.players[0].ready_ink = 2
        s.initial_counts = self.e.inventory(s)
        s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return self.step(self.step(s, lambda a: a['kind'] == 'end'), lambda a: a['kind'] == 'resolve')

    def test_minnie_urban_visionary_look_or_return_then_exert_all_ink(self):
        """ALL BY DESIGN; 3.4.1.1 (end-of-turn trigger), 6.1.4.2 (two separate 'may's), 'If you do either'."""
        base = self._visionary()
        for look in (False, True):
            looked = self.step(base, lambda a: a.get('accept') is look)
            done = self.settle(self.step(looked, lambda a: a['kind'] == 'vm_reveal_inkwell_finish'))
            self.assertEqual(done.players[0].ready_ink, 0 if look else 2, 'looking alone exerts the inkwell; doing neither does nothing')
            taken = self.settle(self.step(looked, lambda a: a['kind'] == 'vm_reveal_inkwell_take' and a['index'] == 1))
            p = taken.players[0]
            self.assertEqual((self.labels(p.hand), len(p.inkwell), p.ready_ink), (['Abuelita - Loving Grandmother'], 2, 0))

    def test_minnie_urban_visionary_does_nothing_while_ready(self):
        """6.2.4: 'if this character is exerted' is checked on resolution; false -> no effect."""
        s = self._visionary(ready=True)
        self.assertFalse(s.bag or s.pending or s.selection)
        self.assertEqual((s.players[0].ready_ink, len(s.players[0].inkwell), s.players[0].hand), (2, 3, []))

    def test_mirabel_family_guardian_triggers_only_when_you_remove_damage_from_your_character(self):
        """MIRACULOUS PROTECTION trigger condition only (1.9.2.3-1.9.2.4: removing, and moving away, is removing).
        Not pinned here: which character it readies (data/audit-notes/21.json: the program readied Mirabel herself,
        fixed since lab c9a230d, known issue A18; rules_tests/test_port_a18.py pins it)."""
        fg, rd = self.c('Mirabel Madrigal - Family Guardian'), self.c('Mirabel Madrigal - Resourceful Daughter')
        hurt = {'card': self.callaghan, 'ready': False, 'dry': True, 'damage': 3}

        def heal(seat, label, amount, boards, opponent_heals=False):
            s = self.scenario(hands=[[rd], [rd]], boards=boards, ink=(4, 4))
            if opponent_heals:
                s = self.end_turn(s)
            s = self.play(s, 'Mirabel Madrigal - Resourceful Daughter')
            uid = self.uid_of(s, seat, label)
            s = self.step(s, lambda a: a.get('target') == uid and a.get('amount') == amount)
            return bool(s.bag or s.pending or s.selection)

        self.assertTrue(heal(0, 'Abigail Callaghan - Seasoned Test Pilot', 2, [[fg, dict(hurt)], [self.geese]]))
        self.assertFalse(heal(0, 'Abigail Callaghan - Seasoned Test Pilot', 0, [[fg, dict(hurt)], [self.geese]]), 'removing 0 is no removal')
        self.assertFalse(heal(1, 'Abuelita - Loving Grandmother', 1, [[fg], [damaged(self.abuelita, 1)]]), 'not one of your characters')
        self.assertFalse(heal(0, 'Abigail Callaghan - Seasoned Test Pilot', 2, [[fg, dict(hurt)], [self.geese]], opponent_heals=True),
                         'the opponent removed it, not you')

    def test_mirabel_resourceful_daughter_removes_up_to_2_from_chosen_character(self):
        """THIS WILL HELP: 'up to' includes 0 (6.1.3); any character but an opposing Ward one (8.15.1)."""
        s = self.scenario(hands=[[self.c('Mirabel Madrigal - Resourceful Daughter')], []],
                          boards=[[damaged(self.callaghan, 3)], [damaged(self.abuelita, 1), damaged(self.prince_ali, 1)]], ink=(4, 0))
        s = self.play(s, 'Mirabel Madrigal - Resourceful Daughter')
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        self.assertEqual(sorted(a['amount'] for a in self.actions(s) if a.get('target') == 1), [0, 1, 2])
        s = self.settle(self.step(s, lambda a: a.get('target') == 1 and a.get('amount') == 2))
        self.assertEqual(self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 1)

    def test_mirage_may_draw_only_with_your_super_or_hero_in_play(self):
        """BUSINESS ARRANGEMENT: 6.2.4 (checked on resolution), 6.1.4 (may); an opposing Super doesn't count."""
        mirage = self.c('Mirage - Super Recruiter')
        for board, expected in (([], 0), ([self.geese], 0), ([self.bob], 1), ([self.c('John Smith - Skillful Explorer')], 1)):
            s = self.scenario(hands=[[mirage], []], boards=[board, [self.bob]], ink=(4, 0))
            s = self.play(s, 'Mirage - Super Recruiter')
            self.assertEqual(len(self.settle(s, self.accept).players[0].hand), expected)
            self.assertEqual(len(self.settle(s, self.decline).players[0].hand), 0)

    def test_miriam_ticket_holder_each_player_draws_a_card(self):
        """I GOT 'EM!: both players draw (6.7.6); an empty deck just draws nothing (1.8.1.2 is checked at turn end)."""
        th = self.c('Miriam Mendelsohn - Ticket Holder')
        s = self.scenario(hands=[[th], []], ink=(2, 0), decks=[[self.geese, self.abuelita], [self.callaghan]])
        s = self.settle(self.play(s, 'Miriam Mendelsohn - Ticket Holder'))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[1].hand)),
                         (['Abigail & Amelia - Gossiping Geese'], ['Abigail Callaghan - Seasoned Test Pilot']))
        s = self.settle(self.play(self.scenario(hands=[[th], []], ink=(2, 0), decks=[[self.geese], []]), 'Miriam Mendelsohn - Ticket Holder'))
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand), s.winner), (1, 0, None))


class MoanaMollyMonterey(AuditBase):
    def test_moana_curious_explorer_inks_inkable_cards_from_discard_within_the_once_per_turn_limit(self):
        """ANCESTRAL LEGACY: the discard becomes a source for the ink turn action (4.2.1.1 inkwell symbol, 4.2.3 once)."""
        uninkable = self.c("Minnie Mouse - Tiny Tim's Mother")
        s = self.scenario(hands=[[self.abuelita], []], boards=[[self.c('Moana - Curious Explorer')], []],
                          discards=[[self.geese, uninkable], [self.callaghan]])
        from_discard = [a for a in self.actions(s) if a['kind'] == 'ink' and a.get('zone') == 'discard']
        self.assertEqual(len(from_discard), 1, 'only the inkable Geese, not the uninkable Minnie nor the opponent\'s discard')
        s = self.e.step(s, from_discard[0])
        p = s.players[0]
        self.assertEqual((len(p.inkwell), self.labels(p.discard)), (1, ["Minnie Mouse - Tiny Tim's Mother"]))
        self.assertFalse([a for a in self.actions(s) if a['kind'] == 'ink'], 'the ink turn action was used')
        s = self.scenario(hands=[[], []], boards=[[self.geese], []], discards=[[self.geese], []])
        self.assertFalse([a for a in self.actions(s) if a['kind'] == 'ink'], 'no Moana, no permission')

    # Checkpoint 2: this test pinned the set 1 text; since catalog_current_text it pins the current (set 9) text,
    # which rule 1.1.5 makes govern; see README.md.
    def test_moana_of_motunui_readies_all_other_princesses_who_then_cannot_quest(self):
        """WE CAN FIX IT, accepted. Rule 1.1.5: the catalog compiles the current printing (id 1956; unit
        catalog_current_text), "you may ready your other exerted Princess characters. If you do, they can't
        quest for the rest of this turn." All the exerted ones are readied (its set 9 Q&A: "When you use the
        ability, you must ready all of your Princess characters") and only those are restricted (6.1.5.1);
        the oldest printing restricted every other Princess. Not pinned: the declined case
        (data/audit-notes/21.json)."""
        s = self.scenario(boards=[[self.c('Moana - Of Motunui'), exerted(self.c('Moana - Undeterred Voyager')),
                                   self.c('Aurora - Regal Princess'), exerted(self.geese)], []])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1), self.accept)
        state = {self.e.cards[b.card]['label']: (b.ready, b.no_quest) for b in s.players[0].board}
        self.assertEqual(state['Moana - Undeterred Voyager'], (True, True))
        # 1.1.5, 6.1.5.1: Aurora was ready, so WE CAN FIX IT neither readies nor restricts her.
        self.assertEqual(state['Aurora - Regal Princess'], (True, False))
        self.assertEqual(state['Abigail & Amelia - Gossiping Geese'], (False, False), 'not a Princess')
        self.assertEqual(self.quests(s), ['Aurora - Regal Princess'])

    def test_molly_cunningham_you_and_the_other_player_each_get_an_ink_drop(self):
        """SO FUN!: 1.13.1.2, a drop pays 1 toward any ink cost."""
        s = self.scenario(hands=[[self.c('Molly Cunningham - Remembers to Share'), self.bob], []], ink=(2, 0))
        s = self.settle(self.play(s, 'Molly Cunningham - Remembers to Share'))
        self.assertEqual((s.players[0].ink_drops, s.players[1].ink_drops), (1, 1))
        s = self.settle(self.play(s, 'Mr. Incredible - Bob Parr'))
        self.assertEqual((s.players[0].ink_drops, self.on_board(s, 0)),
                         (0, ['Molly Cunningham - Remembers to Share', 'Mr. Incredible - Bob Parr']))

    def test_monterey_jack_hypnotized_quests_only_with_your_character_of_4_willpower(self):
        """BREAK THE TRANCE: 6.1.16.1 '[Effect] unless [Condition]'; the opponent's characters don't count."""
        jack = self.c('Monterey Jack - Hypnotized by Cheese')
        for mine, can in (([], False), ([self.abuelita], False), ([self.c('Mr. Manchas - Service with a Smile')], True)):
            s = self.scenario(boards=[[jack] + mine, [self.callaghan]])
            self.assertEqual('Monterey Jack - Hypnotized by Cheese' in self.quests(s), can)

    # Its last lines pin the declined first "you may reveal" as the rules decide it (6.1.4, 6.2.5; B11, unit
    # declined_reveal, lab 6e038f1): the later sentences still resolve on the top card. See README.md.
    def test_monterey_jack_watchful_ranger_reveals_top_card_character_to_hand_otherwise_bottom(self):
        """BIRD'S-EYE VIEW: may reveal; a character card may go to hand (to the bottom if not); anything else to the bottom.
        The reveal declined, the later sentences still resolve (6.1.4, 6.2.5)."""
        ranger = self.c('Monterey Jack - Watchful Ranger')

        def go(deck, reveal, then=None):
            s = self.scenario(hands=[[ranger], []], ink=(3, 0), decks=[deck, [self.geese]])
            s = self.play(s, 'Monterey Jack - Watchful Ranger')
            # "you may reveal" is the first sentence's own "may", not the ability's (rules 6.1.4, 6.2.5; unit
            # declined_reveal): the ability resolves, then its player chooses whether to reveal.
            s = self.step(s, lambda a: a['kind'] == 'resolve')
            s = self.step(s, lambda a: a['kind'] == 'vm_optional' and a['accept'] == reveal)
            if then:
                s = self.step(s, lambda a: a['kind'] == then)
            s = self.settle(s)
            return self.labels(s.players[0].hand), self.labels(s.players[0].deck)

        geese, abuelita = 'Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'
        self.assertEqual(go([self.geese, self.abuelita], True, 'vm_reveal_take'), ([geese], [abuelita]))
        # Decision 6 (the official Prophetic Vision ruling, rule 1.1.4): a declined take takes "Otherwise", the bottom
        # of the deck (the declined character used to stay on top).
        self.assertEqual(go([self.geese, self.abuelita], True, 'vm_reveal_decline'), ([], [abuelita, geese]))
        self.assertEqual(go([self.c('Mother Knows Best'), self.abuelita], True), ([], [abuelita, 'Mother Knows Best']))
        # Rules 6.1.4 ("the choice applies only to that specific effect; the others resolve as normal") and 6.2.5: the
        # reveal declined, "If it's a character card, you may put it into your hand. Otherwise, put it on the bottom of
        # your deck." still checks the top card, unrevealed (the declined reveal used to leave the Geese on top).
        self.assertEqual(go([self.geese, self.abuelita], False, 'vm_reveal_take'), ([geese], [abuelita]))
        self.assertEqual(go([self.geese, self.abuelita], False, 'vm_reveal_decline'), ([], [abuelita, geese]))
        self.assertEqual(go([self.c('Mother Knows Best'), self.abuelita], False), ([], [abuelita, 'Mother Knows Best']))


class MorduMorganaMorphMorty(AuditBase):
    def test_mordu_ferocious_roar_exerts_your_characters_not_named_mordu_without_a_choice(self):
        """FEROCIOUS ROAR: no target step (6.1.3; B3 fixed); items and the opponent's characters untouched."""
        s = self.scenario(hands=[[self.c("Mor'du - Savage Cursed Prince")], []],
                          boards=[[self.geese, self.c("Mor'du - Wicked with Pride"), self.c("Rafiki's Bakora Staff")], [self.abuelita]], ink=(5, 0))
        s = self.play(s, "Mor'du - Savage Cursed Prince")
        self.assertEqual([a.get('target') for a in self.actions(s)], [None])
        s = self.settle(s)
        ready = {self.e.cards[b.card]['label']: b.ready for p in s.players for b in p.board}
        self.assertEqual(ready, {'Abigail & Amelia - Gossiping Geese': False, "Mor'du - Wicked with Pride": True,
                                 "Rafiki's Bakora Staff": True, "Mor'du - Savage Cursed Prince": True,
                                 'Abuelita - Loving Grandmother': True})

    def test_mordu_rooted_by_fear_stops_the_ready_step_only_while_he_is_in_play(self):
        """ROOTED BY FEAR: 3.2.1.1 is overridden for your non-Mor'du characters; 6.4.2.3 ends it when he leaves play."""
        mordu, staff = self.c("Mor'du - Savage Cursed Prince"), self.c("Rafiki's Bakora Staff")
        s = self.end_turn(self.end_turn(self.scenario(boards=[[mordu, exerted(self.geese), exerted(staff)], [self.abuelita]])))
        self.assertEqual([(self.e.cards[b.card]['label'], b.ready) for b in s.players[0].board],
                         [("Mor'du - Savage Cursed Prince", True), ('Abigail & Amelia - Gossiping Geese', False), ("Rafiki's Bakora Staff", True)])
        s = self.end_turn(self.scenario(boards=[[{'card': mordu, 'ready': False, 'dry': True, 'damage': 7}, exerted(self.geese)], [self.abuelita]]))
        s = self.end_turn(self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 1)))
        self.assertEqual([(self.e.cards[b.card]['label'], b.ready) for b in s.players[0].board], [('Abigail & Amelia - Gossiping Geese', True)])

    def test_morgana_reformed_moves_one_damage_from_each_other_character_to_the_chosen_opponent(self):
        """JUST FOR YOU: 1.9.2.4 (move = remove + put); Ward can't be chosen (8.15.1) but is still affected (8.15.2); may."""
        s = self.scenario(hands=[[self.c('Morgana Macawber - Reformed Spellcaster')], []],
                          boards=[[damaged(self.callaghan, 2), damaged(self.geese, 1)],
                                  [damaged(self.abuelita, 2), self.callaghan, damaged(self.prince_ali, 1)]], ink=(6, 0))
        s = self.play(s, 'Morgana Macawber - Reformed Spellcaster')
        declined = self.settle(s, self.decline)
        self.assertEqual([b.damage for p in declined.players for b in p.board], [2, 1, 0, 2, 0, 1])
        s = self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip'))
        self.assertEqual(self.target_labels(s), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.step(s, lambda a: a.get('target') == 4))  # the opposing Callaghan
        self.assertEqual([b.damage for p in s.players for b in p.board], [1, 0, 0, 1, 4, 0])

    def test_morgana_reformed_moved_damage_respects_lilo_and_pepa_text(self):
        """Python against the two Rust divergences of corpus-2 (c00348, c04337): 1.9.3 + EXTRA LAYERS (Lilo - Bundled Up
        takes no damage the first time on an opponent's turn, moved damage included); SILVER LINING (Pepa) needs damage
        removed from one of YOUR characters, so moving it between opposing characters draws nothing."""
        morgana = self.c('Morgana Macawber - Reformed Spellcaster')
        s = self.scenario(hands=[[morgana], []], boards=[[exerted(self.callaghan, damage=5)], [exerted(self.c('Lilo - Bundled Up'))]], ink=(6, 0))
        s = self.step(self.play(s, 'Morgana Macawber - Reformed Spellcaster'), lambda a: a['kind'] == 'resolve' and not a.get('skip'))
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual((self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, self.board(s, 1, 'Lilo - Bundled Up').damage), (4, 0))
        s = self.scenario(hands=[[morgana], []], boards=[[exerted(self.c('Pepa Madrigal - Calm Before the Storm'))],
                                                        [exerted(self.callaghan, damage=4), exerted(self.abuelita)]], ink=(6, 0))
        s = self.step(self.play(s, 'Morgana Macawber - Reformed Spellcaster'), lambda a: a['kind'] == 'resolve' and not a.get('skip'))
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        self.assertEqual((self.board(s, 1, 'Abuelita - Loving Grandmother').damage, len(s.players[0].hand)), (1, 0))

    def test_morph_any_character_with_shift_can_shift_onto_him(self):
        """ADVANCED MIMICRY (1.2.1 card over 8.10.1's same-name rule): only onto your own Morph; enters exerted on an
        exerted Morph (8.10.2)."""
        morph = self.c('Morph - Little Imitator')
        s = self.scenario(hands=[[self.c('Morgana Macawber - Reformed Spellcaster'), self.c('Mr. Incredible - Super Strong')], []],
                          boards=[[exerted(morph)], [morph]], ink=(4, 0))
        self.assertEqual(sorted(a['source'] for a in self.actions(s) if a['kind'] == 'shift'), [1, 1])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'shift' and self.e.cards[s.players[0].hand[a['index']]]['label'].startswith('Morgana')), self.decline)
        b = self.board(s, 0, 'Morgana Macawber - Reformed Spellcaster')
        self.assertEqual((len(b.under), b.ready, s.players[0].ready_ink), (1, False, 0))
        s = self.scenario(hands=[[self.c('Morgana Macawber - Reformed Spellcaster')], []], boards=[[self.geese], []], ink=(4, 0))
        self.assertFalse([a for a in self.actions(s) if a['kind'] == 'shift'])

    def test_morty_holiday_spirit_once_per_turn_and_holiday_cheer_lore(self):
        """HOLIDAY SPIRIT (6.1.13.2: once during your turn) and HOLIDAY CHEER (+1 lore per card under him)."""
        morty = self.c('Morty Fieldmouse - Tiny Tim')
        s = self.scenario(boards=[[morty, self.c('Genie - Magical Researcher'), self.c('Megara - Secret Keeper')], []],
                          ink=(4, 0), decks=[[self.geese] * 8, [self.geese] * 8])
        self.assertEqual(self.e.stat(self.board(s, 0, 'Morty Fieldmouse - Tiny Tim'), 'lore', s), 1)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'boost' and a['source'] == 2))
        self.assertEqual(len(self.board(s, 0, 'Morty Fieldmouse - Tiny Tim').under), 1)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'boost' and a['source'] == 3))
        self.assertEqual(len(self.board(s, 0, 'Morty Fieldmouse - Tiny Tim').under), 1, 'second time this turn: no effect')
        s = self.end_turn(self.end_turn(s))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'boost' and a['source'] == 2))
        self.assertEqual(len(self.board(s, 0, 'Morty Fieldmouse - Tiny Tim').under), 2)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1))
        self.assertEqual(s.players[0].lore, 3)


class MotherCards(AuditBase):
    def _crossbow_discard_gothel(self, ink):
        s = self.scenario(hands=[[self.c('Mother Gothel - Evil as Ever')], []], boards=[[self.c('Plunger Crossbow')], []],
                          ink=(ink, 0), decks=[[self.geese] * 4, [self.geese] * 4])
        s = self.step(self.step(s, lambda a: a['kind'] == 'activate'), lambda a: a['kind'] == 'resolve_action')
        return self.step(s, lambda a: a['kind'] == 'discard_choice'
                         and self.labels([s.players[0].hand[i] for i in a['indices']]) == ['Mother Gothel - Evil as Ever'])

    def test_mother_gothel_evil_as_ever_may_be_played_from_discard_paying_her_cost(self):
        """MUMMY'S BACK: during your turn; 'You pay all costs' (1.5.3: paid in full or not at all; 6.1.4.1)."""
        s = self.settle(self._crossbow_discard_gothel(4), self.accept)
        self.assertEqual((self.on_board(s, 0), s.players[0].ready_ink), (['Mother Gothel - Evil as Ever', 'Plunger Crossbow'], 0))
        s = self.settle(self._crossbow_discard_gothel(3), self.accept)
        self.assertEqual((self.on_board(s, 0), s.players[0].ready_ink, self.labels(s.players[0].discard)),
                         (['Plunger Crossbow'], 1, ['Mother Gothel - Evil as Ever']))

    def test_mother_gothel_evil_as_ever_not_on_opponents_turn_and_not_when_banished(self):
        """6.1.13.1 (During your turn); being banished is not discarding (7.3.4)."""
        gothel = self.c('Mother Gothel - Evil as Ever')
        s = self.end_turn(self.scenario(hands=[[gothel], [self.c('Sudden Chill')]], ink=(4, 2), decks=[[self.geese] * 4, [self.geese] * 4]))
        s = self.step(self.step(self.play(s, 'Sudden Chill'), lambda a: a['kind'] == 'resolve_action'), lambda a: a['kind'] == 'discard_choice')
        self.assertFalse(s.bag or s.pending or s.selection)
        s = self.step(self.scenario(boards=[[gothel], [exerted(self.callaghan)]], ink=(4, 0)), lambda a: a['kind'] == 'challenge')
        self.assertFalse(s.bag or s.pending or s.selection)
        self.assertEqual(self.labels(s.players[0].discard), ['Mother Gothel - Evil as Ever'])

    def test_mother_gothel_underhanded_schemer_gets_2_strength_after_a_character_was_banished_this_turn(self):
        """SOMEBODY'S GOT TO USE IT: any character, either side, this turn only (6.1.16.2).
        Not pinned here: banished items or locations counted too until lab 900d884 (known issue A22;
        rules_tests/test_port_a22.py pins it; data/audit-notes/21.json)."""
        schemer = self.c('Mother Gothel - Underhanded Schemer')
        strength = lambda s: self.e.stat(self.board(s, 0, 'Mother Gothel - Underhanded Schemer'), 'strength', s)
        s = self.scenario(boards=[[schemer, self.callaghan], [exerted(self.geese)]])
        self.assertEqual(strength(s), 2)
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2))
        self.assertEqual(strength(s), 4)
        self.assertEqual(strength(self.end_turn(s)), 2, 'next turn')
        s = self.end_turn(self.scenario(boards=[[schemer, exerted(self.geese)], [self.callaghan]]))
        self.assertEqual(strength(self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))), 4, 'her own character, opponent\'s turn')

    def test_mother_knows_best_returns_chosen_character_and_its_stack_to_its_players_hand(self):
        """Ward (8.15.1: own Ward choosable, opposing not); 8.10.7 the whole stack moves; singable by cost 3 or more."""
        mkb = self.c('Mother Knows Best')
        s = self.scenario(hands=[[mkb], []], boards=[[self.prince_ali, self.geese], [self.abuelita, self.prince_ali]], ink=(3, 0))
        s = self.play(s, 'Mother Knows Best')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother', 'Aladdin - Prince Ali'])
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        self.assertEqual((self.labels(s.players[1].hand), self.labels(s.players[0].discard)), (['Abuelita - Loving Grandmother'], ['Mother Knows Best']))
        s = self.scenario(hands=[[mkb], []], boards=[[], [{'card': self.c('Mr. Incredible - Super Strong'), 'dry': True, 'under': [{'card': self.bob}]}]], ink=(3, 0))
        s = self.settle(self.step(self.play(s, 'Mother Knows Best'), lambda a: a.get('target') is not None))
        self.assertEqual(sorted(self.labels(s.players[1].hand)), ['Mr. Incredible - Bob Parr', 'Mr. Incredible - Super Strong'])
        s = self.scenario(hands=[[mkb], []], boards=[[self.abuelita, self.geese], []])
        self.assertEqual([a['source'] for a in self.actions(s) if a['kind'] == 'sing'], [1])

    def test_mother_will_protect_you_cant_be_challenged_until_the_start_of_your_next_turn(self):
        """6.1.13.3 (Until)."""
        s = self.scenario(hands=[[self.c('Mother Will Protect You')], []],
                          boards=[[exerted(self.geese), exerted(self.abuelita)], [self.callaghan, self.prince_ali]], ink=(2, 0))
        s = self.play(s, 'Mother Will Protect You')
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        s = self.end_turn(self.settle(self.step(s, lambda a: a.get('target') == 1)))
        self.assertEqual(sorted({a['target'] for a in self.actions(s) if a['kind'] == 'challenge'}), [2])
        self.assertEqual(self.end_turn(s).timed, [])

    def test_mothers_necklace_gives_evasive_only_if_none_of_your_characters_challenged(self):
        """PRECIOUS GIFT: 3.4.1.1, 6.2.4 (checked on resolution), 8.6.1, 6.1.13.3; a challenger that left play still counts."""
        necklace = self.c("Mother's Necklace")
        s = self.scenario(boards=[[necklace, exerted(self.geese), exerted(self.abuelita)], [self.callaghan]])
        s = self.step(s, lambda a: a['kind'] == 'end')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual(self.e.keywords(s, self.board(s, 0, 'Abigail & Amelia - Gossiping Geese')), {'Evasive': 1})
        self.assertEqual({a['target'] for a in self.actions(s) if a['kind'] == 'challenge'}, {3})
        s = self.end_turn(s)
        self.assertEqual(self.e.keywords(s, self.board(s, 0, 'Abigail & Amelia - Gossiping Geese')), {})
        s = self.scenario(boards=[[necklace, self.geese, self.abuelita], [exerted(self.callaghan)]])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2))
        self.assertNotIn('Abigail & Amelia - Gossiping Geese', self.on_board(s, 0), 'the challenger was banished')
        self.assertEqual(self.settle(self.step(s, lambda a: a['kind'] == 'end')).timed, [])

    def test_motunui_character_banished_here_may_go_into_the_inkwell_exerted(self):
        """REINCARNATION: 7.5.6 (facedown, exerted as stated); 6.1.4 (may); only characters at this location."""
        s = self.scenario(boards=[[self.c('Motunui - Island Paradise'), exerted(self.geese, location=1), exerted(self.abuelita)],
                                  [self.callaghan]], ink=(2, 0))
        s = self.end_turn(s)
        here = self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 2)
        p = self.settle(here, self.accept).players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, p.discard), (3, 2, []))
        p = self.settle(here, self.decline).players[0]
        self.assertEqual((len(p.inkwell), self.labels(p.discard)), (2, ['Abigail & Amelia - Gossiping Geese']))
        elsewhere = self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 3)
        self.assertFalse(elsewhere.bag or elsewhere.pending or elsewhere.selection)


class MowgliMrBigIncredibles(AuditBase):
    def test_mowgli_opponent_discards_a_non_character_card_of_their_choice(self):
        """HAVE A BETTER LOOK: the opponent chooses (7.3.4); no non-character card -> nothing."""
        mowgli, mkb, necklace = self.c('Mowgli - Man Cub'), self.c('Mother Knows Best'), self.c("Mother's Necklace")
        s = self.step(self.play(self.scenario(hands=[[mowgli], [self.geese, mkb, necklace]], ink=(2, 0)), 'Mowgli - Man Cub'),
                      lambda a: a['kind'] == 'resolve')
        self.assertEqual(acting_seat(s), 1)
        self.assertEqual(sorted(a['index'] for a in self.actions(s)), [1, 2])
        s = self.settle(self.step(s, lambda a: a.get('index') == 2))
        self.assertEqual(self.labels(s.players[1].discard), ["Mother's Necklace"])
        s = self.settle(self.play(self.scenario(hands=[[mowgli], [self.geese, self.abuelita]], ink=(2, 0)), 'Mowgli - Man Cub'))
        self.assertEqual(s.players[1].discard, [])

    def test_mr_big_ice_out_only_when_all_your_ink_is_exerted(self):
        """ICE OUT: 6.2.4 (checked on resolution), Ward (8.15.1), 6.1.13.3 (until the start of your next turn)."""
        big = self.c('Mr. Big - Distribution Magnate')
        s = self.scenario(boards=[[big], [self.callaghan, self.prince_ali]], ink=(2, 0))
        s.players[0].ready_ink = 1
        self.assertEqual(self.settle(self.step(s, lambda a: a['kind'] == 'end')).timed, [])
        s = self.scenario(boards=[[big, exerted(self.abuelita)], [self.callaghan, self.prince_ali, self.geese]], ink=(2, 0))
        s.players[0].ready_ink = 0
        s = self.step(s, lambda a: a['kind'] == 'end')
        self.assertEqual(self.target_labels(s), ['Abigail & Amelia - Gossiping Geese', 'Abigail Callaghan - Seasoned Test Pilot'])
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        self.assertEqual(sorted({a['source'] for a in self.actions(s) if a['kind'] == 'challenge'}), [4, 5])
        self.assertEqual(self.end_turn(s).timed, [])

    def test_mr_incredible_super_strong_strength_per_other_character_and_draw_on_super_challenge(self):
        """ALWAYS UNITED (6.1.8 'for each', continuously counted); LET'S DO THIS! (your Super characters, another
        character: no draw for a location or a non-Super)."""
        strong = self.c('Mr. Incredible - Super Strong')
        s = self.scenario(boards=[[strong, self.geese, self.bob, self.c("Rafiki's Bakora Staff")], []])
        self.assertEqual(self.e.stat(self.board(s, 0, 'Mr. Incredible - Super Strong'), 'strength', s), 10)
        s = self.scenario(boards=[[strong, self.bob, self.geese], [exerted(self.abuelita), self.c('Motunui - Island Paradise')]],
                          decks=[[self.callaghan] * 3, [self.geese] * 3])
        for source, target, drawn in ((1, 4, 1), (2, 4, 1), (3, 4, 0), (2, 5, 0)):
            x = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == source and a['target'] == target))
            self.assertEqual(len(x.players[0].hand), drawn, (source, target))

    def test_mr_incredible_taking_out_the_trash_hits_only_opposing_robot_or_villain(self):
        """KA-POW!: limiter 'opposing Robot or Villain' (6.1.3.1), Ward (8.15.1), may (6.1.4)."""
        s = self.scenario(hands=[[self.c('Mr. Incredible - Taking Out the Trash')], []],
                          boards=[[self.c('Mother Gothel - Underhanded Schemer')],
                                  [self.c('Mother Gothel - Underhanded Schemer'), self.c('Omnidroid - V.8'), self.c('Hades - Meticulous Schemer'), self.geese]],
                          ink=(4, 0))
        s = self.play(s, 'Mr. Incredible - Taking Out the Trash')
        self.assertEqual(self.target_labels(s), ['Mother Gothel - Underhanded Schemer', 'Omnidroid - V.8'])
        self.assertEqual(self.target_labels(s).count('Mother Gothel - Underhanded Schemer'), 1, 'not the own Villain')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)))
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        self.assertNotIn('Omnidroid - V.8', self.on_board(s, 1))

    def test_mr_manchas_next_character_this_turn_costs_1_less(self):
        """ALWAYS ON TIME: 4.3.6 'the next [Card Type] you play'; two copies stack; items unaffected; ends this turn."""
        manchas = self.c('Mr. Manchas - Service with a Smile')
        staff = self.c("Rafiki's Bakora Staff")
        s = self.scenario(hands=[[self.abuelita, self.abuelita, staff], []], boards=[[manchas, manchas], []], ink=(2, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1))
        self.assertEqual((self.e.play_cost(s, self.e.cards[self.abuelita]), self.e.play_cost(s, self.e.cards[staff])), (2, 2))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 2))
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.abuelita]), 1)
        s = self.settle(self.play(s, 'Abuelita - Loving Grandmother'))
        self.assertEqual((s.players[0].ready_ink, self.e.play_cost(s, self.e.cards[self.abuelita])), (1, 3))
        s = self.scenario(hands=[[self.abuelita], []], boards=[[manchas], []], ink=(2, 0))
        s = self.end_turn(self.end_turn(self.settle(self.step(s, lambda a: a['kind'] == 'quest'))))
        self.assertEqual(self.e.play_cost(s, self.e.cards[self.abuelita]), 3)

    def test_mrs_incredible_created_by_the_vine_discount_waits_for_a_shift(self):
        """TORRENT: one of your Floodborn characters (herself included) quests -> next shift this turn costs 1 less (4.3.6)."""
        vine, strong = self.c('Mrs. Incredible - Created by the Vine'), self.c('Mr. Incredible - Super Strong')
        s = self.scenario(hands=[[strong, self.geese], []], boards=[[vine, self.bob, self.geese], []], ink=(4, 0))
        self.assertFalse(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 3).bag, 'the Geese are not Floodborn')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == 1))
        s = self.settle(self.play(s, 'Abigail & Amelia - Gossiping Geese'))
        self.assertEqual(s.players[0].ready_ink, 2, 'a normal play pays full price')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'shift'))
        self.assertEqual(s.players[0].ready_ink, 0, 'Shift 3 paid as 2')

    def test_mrs_incredible_determined_rescuer_resist_and_regroup(self):
        """PULL BACK (8.8.1) and REGROUP: during your turn, another character banished in a challenge -> may ready a
        chosen Super character; if you do, it can't quest (it can still challenge)."""
        rescuer = self.c('Mrs. Incredible - Determined Rescuer')
        s = self.scenario(boards=[[rescuer, self.abuelita, exerted(self.bob)], [exerted(self.geese), exerted(self.callaghan)]])
        self.assertEqual(self.e.keywords(s, self.board(s, 0, 'Abuelita - Loving Grandmother')), {'Resist': 1})
        self.assertEqual(self.e.keywords(s, self.board(s, 1, 'Abigail & Amelia - Gossiping Geese')), {})
        s = self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2 and a['target'] == 4)
        declined = self.settle(s, self.decline)
        self.assertFalse(self.board(declined, 0, 'Mr. Incredible - Bob Parr').ready)
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        self.assertTrue(self.board(s, 0, 'Mr. Incredible - Bob Parr').ready)
        self.assertEqual(self.quests(s), ['Mrs. Incredible - Determined Rescuer'])
        self.assertIn(3, {a['source'] for a in self.actions(s) if a['kind'] == 'challenge'})
        s = self.end_turn(self.scenario(boards=[[rescuer, exerted(self.geese), exerted(self.bob)], [self.abuelita]]))
        s = self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 2)
        self.assertFalse(s.bag or s.pending or s.selection, "opponent's turn: no trigger")

    def test_mrs_incredible_helen_parr_chosen_character_gains_challenger_2_this_turn(self):
        """PEP TALK: 8.5.1 (+2 while challenging), 6.1.13.4 (this turn)."""
        s = self.scenario(hands=[[self.c('Mrs. Incredible - Helen Parr')], []], boards=[[self.callaghan], [exerted(self.abuelita), self.prince_ali]], ink=(2, 0))
        s = self.play(s, 'Mrs. Incredible - Helen Parr')
        self.assertNotIn('Aladdin - Prince Ali', self.target_labels(s))
        s = self.settle(self.step(s, lambda a: a.get('target') == 1))
        self.assertEqual(self.e.keywords(s, self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot')), {'Challenger': 2})
        self.assertEqual(self.e.keywords(self.end_turn(s), self.board(self.end_turn(s), 0, 'Abigail Callaghan - Seasoned Test Pilot')), {})

    def test_mrs_incredible_super_stretchy_chooses_evasive_or_lore(self):
        """FLEXIBLE THINKING: at the start of your turn, may choose one; Evasive until the start of your next turn
        (6.1.13.3), or +1 lore this turn (6.1.13.4)."""
        s = self.end_turn(self.scenario(boards=[[self.c('Mrs. Incredible - Super Stretchy')], [self.callaghan]]))
        s = self.step(s, lambda a: a['kind'] == 'end')
        self.assertTrue(any(a.get('skip') for a in self.actions(s)), 'may')
        s = self.step(s, lambda a: a['kind'] == 'resolve' and not a.get('skip'))
        evasive = self.settle(self.e.step(s, self.actions(s)[0]))
        evasive = self.end_turn(self.settle(self.step(evasive, lambda a: a['kind'] == 'quest')))
        self.assertEqual(self.e.keywords(evasive, self.board(evasive, 0, 'Mrs. Incredible - Super Stretchy')), {'Evasive': 1})
        self.assertFalse([a for a in self.actions(evasive) if a['kind'] == 'challenge'])
        lore = self.settle(self.e.step(s, self.actions(s)[1]))
        lore = self.settle(self.step(lore, lambda a: a['kind'] == 'quest'))
        self.assertEqual(lore.players[0].lore, 2)
        lore = self.end_turn(lore)
        self.assertEqual(self.e.stat(self.board(lore, 0, 'Mrs. Incredible - Super Stretchy'), 'lore', lore), 1)


if __name__ == '__main__':
    unittest.main()
