"""Batch 20 card audit (Mickey Mouse - Amber Champion .. Minnie Mouse - Sweetheart Princess).

Each test names the Core card and the official rule it pins. Only behaviour that follows the printed
text and references/rules-2026-10.txt is pinned; nothing here pins a known engine error (see
data/audit-notes/20.json for the findings).

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_20

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import LAB
import engine as engine_module
from engine import Engine
from rules_catalog import load_catalog

_ENGINE = None

BATCH = ['Mickey Mouse - Amber Champion', 'Mickey Mouse - Best in Town', 'Mickey Mouse - Bob Cratchit',
         'Mickey Mouse - Brave Little Prince', 'Mickey Mouse - Detective', 'Mickey Mouse - Expedition Leader',
         'Mickey Mouse - Experienced Traveler', 'Mickey Mouse - Inquisitive Explorer', 'Mickey Mouse - Snowboard Ace',
         'Mickey Mouse - Standard Bearer', 'Mickey Mouse - Steamboat Pilot', "Mickey Mouse - Tiny Tim's Father",
         'Mickey Mouse - True Friend', 'Mickey Mouse - Trumpeter', 'Might Solve a Mystery',
         'Miguel Rivera - Accomplished Musician', 'Miguel Rivera - Promising Musician', 'Miguel Rivera - Street Musician',
         'Mike Wazowski - Heroic Climber', 'Mike Wazowski - Well-Rounded Entertainer', 'Milo Thatch - Courageous Explorer',
         'Milo Thatch - Getting His Hands Dirty', "Mim's Malice", 'Ming Lee - Giant Red Panda',
         'Ming Lee - Overprotective Parent', 'Ming Lee - Proud Parent', 'Minnie Mouse - Amethyst Champion',
         'Minnie Mouse - Busy Go-Getter', 'Minnie Mouse - Curious Adventurer', 'Minnie Mouse - Ghost Hunter',
         'Minnie Mouse - Mrs. Cratchit', 'Minnie Mouse - Practical Traveler', 'Minnie Mouse - Spinning Skater',
         'Minnie Mouse - Sweetheart Princess']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit20Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
        cls.ids = {}
        for cid, card in cls.e.cards.items():
            cls.ids.setdefault(card['label'], cid)

    # ---- helpers -------------------------------------------------------------------------
    def C(self, label):
        return self.ids[label]

    def legal(self, s):
        return self.e.legal_actions(s)

    def pick(self, s, **want):
        """Take the first legal action whose fields match `want`."""
        matches = [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]
        self.assertTrue(matches, f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def has(self, s, **want):
        return any(all(a.get(k) == v for k, v in want.items()) for a in self.legal(s))

    def kinds(self, s):
        return sorted({a['kind'] for a in self.legal(s)})

    def scen(self, discards=None, **kw):
        kw.setdefault('decks', [[self.DISTRACT] * 4, [self.DISTRACT] * 4])
        s = self.e.scenario(**kw)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, c) for c in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def labels(self, cards):
        return [self.e.cards[self.e.canonical_card_id(c)]['label'] for c in cards]

    def board(self, s, seat):
        return self.labels([b.card for b in s.players[seat].board])

    def stat(self, s, uid, name):
        return self.e.stat(self.card(s, uid), name, s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    def drain(self, s, prefer=None):
        """Finish pending selections and the bag; `prefer(options)` may pick, else the first option."""
        for _ in range(60):
            options = self.legal(s)
            if not (s.selection or s.bag or s.pending or any(a['kind'] == 'resolve_action' for a in options)):
                return s
            choice = prefer(options) if prefer else None
            s = self.e.step(s, choice or options[0])
        self.fail('drain did not settle')

    def end_turn(self, s):
        return self.pick(s, kind='end')

    def targets(self, s, kind):
        return sorted(a['target'] for a in self.legal(s) if a['kind'] == kind and a.get('target') is not None)

    # fillers (vanilla unless noted)
    @property
    def FRED(self):      # Donald Duck - Nephew Fred: Ruby 1-cost 2/2/1 vanilla
        return self.C('Donald Duck - Nephew Fred')

    @property
    def RAVEN(self):     # Diablo - Watchful Raven: 2-cost 3/3/2
        return self.C('Diablo - Watchful Raven')

    @property
    def GOGO(self):      # Go Go Tomago - Working Late: 3-cost 2/6/1
        return self.C('Go Go Tomago - Working Late')

    @property
    def DISTRACT(self):  # Distract: an action card (not a song)
        return self.C('Distract')

    @property
    def WARD(self):      # Aladdin - Prince Ali: Emerald 2-cost 2/2, Ward only
        return self.C('Aladdin - Prince Ali')

    @property
    def FRUFRU(self):    # Fru Fru - VIP Guest: Amber 1-cost 1/3/1 vanilla
        return self.C('Fru Fru - VIP Guest')

    @property
    def ABUELITA(self):  # Abuelita - Loving Grandmother: Amber 3-cost 3/3/2 vanilla
        return self.C('Abuelita - Loving Grandmother')

    @property
    def HAPPY(self):     # Happy - Joyful Adventurer: Amethyst 2-cost 3/3/1 vanilla
        return self.C('Happy - Joyful Adventurer')

    @property
    def HIGGINS(self):   # Higgins - Undercover Officer: Amber 1-cost 2/2/1 Detective, vanilla
        return self.C('Higgins - Undercover Officer')

    @property
    def CAULDRON(self):  # Cauldron Born - Mindless Horde: Amethyst 5-cost 6/7/1 vanilla
        return self.C('Cauldron Born - Mindless Horde')

    @property
    def KOSLOV(self):    # Koslov - Imposing Enforcer: Steel 4-cost 4/4/2 vanilla
        return self.C('Koslov - Imposing Enforcer')

    @property
    def CARDS(self):     # Card Soldiers - Full Deck: Ruby 5-cost 5/5/2 vanilla
        return self.C('Card Soldiers - Full Deck')


class Audit20Data(Audit20Base):
    # ---- card data -------------------------------------------------------------------------
    def test_printed_data_matches_engine_catalog_for_every_batch_card(self):
        with open(LAB / 'engine-rs/data/cards.json') as f:
            printed = {c['full_name']: c for c in json.load(f)['cards']}
        for label in BATCH:
            with self.subTest(card=label):
                p, d = printed[label], self.e.cards[self.C(label)]
                self.assertEqual((d['cost'], d['inkable'], d['type'], d['colors']), (p['cost'], p['inkable'], p['type'], p['colors']))
                self.assertEqual(d['classifications'], p['subtypes'])
                self.assertEqual(d['song'], 'Song' in p['subtypes'])
                if p['type'] == 'Character':
                    self.assertEqual((d['strength'], d['willpower'], d['lore']), (p['strength'], p['willpower'], p['lore']))
                printed_keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                if label == 'Ming Lee - Giant Red Panda':
                    # 8.10.8.5 Temporary Shift is compiled as a shift_mode static, not a keyword entry.
                    self.assertEqual(printed_keywords, {'Temporary Shift': 7})
                    self.assertEqual(d['keywords'], {})
                    mode = [r for r in d['statics'] if r['static'] == 'shift_mode']
                    self.assertEqual([(r['amount'], r['temporary'], r['base']) for r in mode], [(7, True, 'same_name')])
                else:
                    self.assertEqual(d['keywords'], printed_keywords)

    def test_rust_export_carries_the_same_programs_as_the_python_catalog(self):
        with open(LAB / 'engine-rs/data/executable.min.json') as f:
            rust = {c['label']: c for c in json.load(f)['cards']}
        strip = lambda rows: [{k: v for k, v in r.items() if k not in ('source_text', 'ontology_effect')} for r in rows]
        unruled = lambda rows: [{**r, 'operations': [{k: v for k, v in op.items() if k != 'ruling'} for op in r.get('operations', [])]}
                                if 'operations' in r else r for r in rows]
        for label in BATCH:
            with self.subTest(card=label):
                d, r = self.e.cards[self.C(label)], rust[label]
                # Mickey Mouse - Bob Cratchit's Python program carries an extra, non-functional `ruling` note.
                self.assertEqual((unruled(strip(d['effects'])), strip(d['statics']), d['keywords'], d['type']),
                                 (r['effects'], r['statics'], r['keywords'], r['type']))

    def test_vanilla_cards_have_no_abilities(self):
        for label in ['Mickey Mouse - Inquisitive Explorer', 'Mickey Mouse - Steamboat Pilot', "Mickey Mouse - Tiny Tim's Father",
                      'Mickey Mouse - True Friend', 'Minnie Mouse - Curious Adventurer', 'Minnie Mouse - Spinning Skater']:
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics'], d['keywords']), ([], [], {}))


class Audit20Mickey(Audit20Base):
    # ---- Mickey Mouse - Amber Champion -------------------------------------------------------
    def test_amber_champion_leading_the_way_gives_your_other_amber_characters_plus_2_willpower(self):
        # 6.4.2.3 static from a card in play; 6.1.6 "other" excludes himself; only your characters; 5.2.5.1 a dual-ink
        # card with Amber counts as Amber.
        champ, duo = self.C('Mickey Mouse - Amber Champion'), self.C('Pocahontas & Meeko - Adventurous Friends')
        s = self.scen(boards=[[champ, self.FRUFRU, self.HAPPY, duo], [self.FRUFRU]])
        self.assertEqual([self.stat(s, uid, 'willpower') for uid in (1, 2, 3, 4, 5)], [5, 5, 3, 5, 3])
        s = self.scen(boards=[[champ, champ], []])                 # each copy is "other" for the other
        self.assertEqual([self.stat(s, uid, 'willpower') for uid in (1, 2)], [7, 7])

    def test_amber_champion_friendly_chorus_singer_8_only_while_2_other_amber_characters(self):
        # 6.1.13.5 While; 8.11.1 Singer 8 lets him sing a cost-8 song; the opponent's Amber characters don't count.
        champ, song = self.C('Mickey Mouse - Amber Champion'), self.C('Circle of Life')
        s = self.scen(hands=[[song], []], boards=[[champ, self.FRUFRU, self.ABUELITA], []])
        self.assertEqual(self.kw(s, 1), {'Singer': 8})
        self.assertTrue(self.has(s, kind='sing', index=0, source=1))
        s = self.scen(hands=[[song], []], boards=[[champ, self.FRUFRU, self.HAPPY], [self.ABUELITA]])
        self.assertEqual(self.kw(s, 1), {})
        self.assertFalse(self.has(s, kind='sing'))

    # ---- Mickey Mouse - Best in Town -----------------------------------------------------------
    def test_best_in_town_hot_dog_each_player_gets_an_ink_drop_if_he_is_exerted_at_end_of_your_turn(self):
        # 6.2.2 "At the end of your turn"; 6.2.4 the "if" is checked as it resolves; 1.13.1.2 ink drops; 8.16 Adventurous
        # (no challenge, must quest if able, may still exert to sing).
        bit, faster = self.C('Mickey Mouse - Best in Town'), self.C("But I'm Much Faster")
        s = self.scen(hands=[[faster], []], boards=[[bit], [{'card': self.FRED, 'ready': False, 'dry': True}]])
        self.assertEqual(self.kinds(s), ['ink', 'quest', 'sing'])        # no challenge, no end while he can quest
        s = self.end_turn(self.drain(self.pick(s, kind='sing', source=1)))
        self.assertEqual(len(s.bag), 1)
        s = self.drain(s)
        self.assertEqual((s.players[0].ink_drops, s.players[1].ink_drops), (1, 1))
        # Ready at the end of the turn (just played, drying): nothing.
        s = self.scen(hands=[[bit], []], ink=(1, 0))
        s = self.drain(self.end_turn(self.pick(s, kind='play', index=0)))
        self.assertEqual((s.players[0].ink_drops, s.players[1].ink_drops), (0, 0))
        # Two exerted copies: two triggers. The opponent's end of turn: none.
        s = self.scen(boards=[[{'card': bit, 'ready': False, 'dry': True}] * 2, []])
        s = self.drain(self.end_turn(s))
        self.assertEqual((s.players[0].ink_drops, s.players[1].ink_drops), (2, 2))
        s = self.scen(boards=[[{'card': bit, 'ready': False, 'dry': True}], [self.RAVEN]])
        s.active = 1
        s = self.end_turn(s)
        self.assertEqual((s.bag, s.players[0].ink_drops, s.players[1].ink_drops), ([], 0, 0))

    def test_best_in_town_hot_dog_opponents_drop_can_be_replaced_by_their_baymax_supercharge(self):
        # "each player gets 1 ink drop": the opponent's drop is an event their Baymax - Amped Up may replace (6.5.1,
        # 6.5.4: "If you would get an ink drop, you may put the top card of your deck into your inkwell ... instead");
        # the drop's recipient makes that choice. (Rust diverges here: corpus-2/c05385.)
        bit, baymax = self.C('Mickey Mouse - Best in Town'), self.C('Baymax - Amped Up')
        s = self.scen(boards=[[{'card': bit, 'ready': False, 'dry': True}], [baymax]],
                      decks=[[self.FRED] * 4, [self.RAVEN, self.GOGO, self.FRED]], ink=(0, 2))
        s = self.pick(self.end_turn(s), kind='resolve')
        self.assertEqual((s.selection['player'], self.kinds(s)), (1, ['vm_ink_drop_replacement']))
        replaced = self.drain(self.pick(s, kind='vm_ink_drop_replacement', source=2))
        p = replaced.players[1]
        self.assertEqual((len(p.inkwell), self.labels(p.inkwell[-1:]), p.ink_drops, replaced.players[0].ink_drops),
                         (3, ['Diablo - Watchful Raven'], 0, 1))
        kept = self.drain(self.pick(s, kind='vm_ink_drop_replacement', skip=True))
        self.assertEqual((len(kept.players[1].inkwell), kept.players[1].ink_drops), (2, 1))

    # ---- Mickey Mouse - Bob Cratchit -----------------------------------------------------------
    def test_bob_cratchit_hard_work_puts_the_top_card_of_your_deck_facedown_under_him_when_he_quests(self):
        # Mandatory; facedown (8.4.2); with an empty deck nothing happens (1.2.3 do as much as you can).
        bob = self.C('Mickey Mouse - Bob Cratchit')
        s = self.scen(boards=[[bob], []], decks=[[self.FRED, self.GOGO], []])
        s = self.drain(self.pick(s, kind='quest', source=1))
        self.assertEqual([(self.labels([u['card']])[0], u.get('faceup')) for u in self.card(s, 1).under],
                         [('Donald Duck - Nephew Fred', False)])
        self.assertEqual((self.labels(s.players[0].deck), s.players[0].lore), (['Go Go Tomago - Working Late'], 1))
        s = self.drain(self.pick(self.scen(boards=[[bob], []], decks=[[], []]), kind='quest', source=1))
        self.assertEqual(self.card(s, 1).under, [])

    def test_bob_cratchit_a_giving_heart_may_move_only_his_under_cards_to_another_chosen_card_of_yours(self):
        # "banished in a challenge" (attacker or defender); "another chosen character or location of yours" (opposing
        # cards excluded); only "cards that were under him" move (8.10.7 sends them to the discard with him first);
        # "may": declined, they stay in the discard; a non-challenge banish doesn't trigger it.
        bob, loc = self.C('Mickey Mouse - Bob Cratchit'), self.C('Zootopia - Tundratown')
        stack = {'card': bob, 'dry': True, 'under': [{'card': self.FRED}, {'card': self.GOGO}]}
        start = self.scen(boards=[[stack, self.FRUFRU, loc], [{'card': self.CARDS, 'ready': False}, self.WARD]],
                          discards=[[self.HAPPY], []])
        s = self.pick(start, kind='challenge', source=1, target=4)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', target=None)
        self.assertEqual(self.targets(s, 'vm_zone_target'), [2, 3])
        s = self.drain(self.pick(s, kind='vm_zone_target', target=3))
        self.assertEqual(sorted(self.labels([u['card'] for u in self.card(s, 3).under])),
                         ['Donald Duck - Nephew Fred', 'Go Go Tomago - Working Late'])
        self.assertEqual([u.get('faceup') for u in self.card(s, 3).under], [False, False])
        self.assertEqual(self.labels(s.players[0].discard), ['Happy - Joyful Adventurer', 'Mickey Mouse - Bob Cratchit'])
        s = self.pick(self.pick(start, kind='challenge', source=1, target=4), kind='resolve', skip=True)
        self.assertEqual(self.labels(s.players[0].discard)[1:], ['Mickey Mouse - Bob Cratchit', 'Donald Duck - Nephew Fred',
                                                                 'Go Go Tomago - Working Late'])
        # As the defender on the opponent's turn it triggers too; banished by an action it doesn't.
        s = self.scen(boards=[[{**stack, 'ready': False}, self.FRUFRU], [self.CARDS]])
        s.active = 1
        s = self.pick(s, kind='challenge', source=3, target=1)
        self.assertEqual([(q['controller'], q['source']) for q in s.bag], [(0, 1)])
        s = self.scen(hands=[[], [self.C('Dragon Fire')]], boards=[[stack, self.FRUFRU], []], ink=(0, 5))
        s.active = 1
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=1)
        self.assertEqual(s.bag, [])

    # ---- Mickey Mouse - Brave Little Prince -------------------------------------------------------
    def test_brave_little_prince_crowning_achievement_plus_3_each_stat_while_a_card_is_under_him(self):
        # Shift 5 onto a Mickey Mouse puts a card under him (8.10.1); 6.1.13.5 While; played normally he has no bonus.
        blp, pilot = self.C('Mickey Mouse - Brave Little Prince'), self.C('Mickey Mouse - Steamboat Pilot')
        s = self.scen(hands=[[blp], []], boards=[[pilot], []], ink=(4, 0))
        self.assertFalse(self.has(s, kind='shift'))                       # 1.5.3: Shift 5 needs 5 ink
        s = self.scen(hands=[[blp], []], boards=[[pilot], []], ink=(5, 0))
        shifted = self.drain(self.pick(s, kind='shift', source=1))
        self.assertEqual([self.stat(shifted, 1, k) for k in ('strength', 'willpower', 'lore')], [5, 5, 4])
        self.assertEqual(self.kw(shifted, 1), {'Shift': 5, 'Evasive': 1})
        played = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual([self.stat(played, 2, k) for k in ('strength', 'willpower', 'lore')], [2, 2, 1])

    # ---- Mickey Mouse - Detective ------------------------------------------------------------------
    def test_detective_get_a_clue_may_put_the_top_card_into_your_inkwell_facedown_and_exerted(self):
        # "may" (6.1.4); exerted ink doesn't add ready ink; it isn't the turn's ink action (4.2), so a hand card can still be inked.
        det = self.C('Mickey Mouse - Detective')
        s = self.scen(hands=[[det, self.FRUFRU], []], decks=[[self.RAVEN, self.GOGO], []], ink=(3, 0))
        s = self.pick(s, kind='play', index=0)
        accepted = self.pick(s, kind='resolve', target=None)
        p = accepted.players[0]
        self.assertEqual((len(p.inkwell), self.labels(p.inkwell[-1:]), p.ready_ink), (4, ['Diablo - Watchful Raven'], 0))
        self.assertTrue(self.has(accepted, kind='ink', index=0))
        declined = self.pick(s, kind='resolve', skip=True)
        self.assertEqual((len(declined.players[0].inkwell), len(declined.players[0].deck)), (3, 2))

    # ---- Mickey Mouse - Expedition Leader ----------------------------------------------------------
    def test_expedition_leader_long_journey_may_enter_play_exerted(self):
        el = self.C('Mickey Mouse - Expedition Leader')
        s = self.scen(hands=[[el], []], ink=(4, 0))
        self.assertEqual(sorted(a['exerted'] for a in self.legal(s) if a['kind'] == 'play'), [False, True])
        self.assertFalse(self.card(self.pick(s, kind='play', index=0, exerted=True), 1).ready)
        # 6.7.9: the entry choice also applies when Mickey Mouse - Trumpeter plays him for free.
        s = self.scen(hands=[[el], []], boards=[[self.C('Mickey Mouse - Trumpeter')], []], ink=(2, 0))
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual(sorted(a['exerted'] for a in self.legal(s) if a['kind'] == 'vm_play_free'), [False, True])

    def test_expedition_leader_secret_path_while_exerted_other_quests_give_minus_2_strength_until_your_next_turn(self):
        # 6.1.13.6 "While ... whenever": only while he is exerted; "other" (6.1.6); chosen opposing (Ward excluded, 8.15.1);
        # 6.1.13.3 until the start of your next turn.
        el = self.C('Mickey Mouse - Expedition Leader')
        s = self.scen(boards=[[{'card': el, 'ready': False}, self.FRUFRU], [self.RAVEN, self.WARD]])
        s = self.pick(s, kind='quest', source=2)
        self.assertEqual(self.targets(s, 'resolve'), [3])
        s = self.pick(s, kind='resolve', target=3)
        self.assertEqual(self.stat(s, 3, 'strength'), 1)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 3, 'strength'), 1)                # still on the opponent's turn
        self.assertEqual(self.stat(self.end_turn(s), 3, 'strength'), 3)  # gone at the start of your next turn
        ready_leader = self.pick(self.scen(boards=[[el, self.FRUFRU], [self.RAVEN]]), kind='quest', source=2)
        self.assertEqual(ready_leader.bag, [])
        self_quest = self.pick(self.scen(boards=[[el, self.FRUFRU], [self.RAVEN]]), kind='quest', source=1)
        self.assertEqual(self_quest.bag, [])

    # ---- Mickey Mouse - Experienced Traveler ------------------------------------------------------
    def test_experienced_traveler_lighting_the_way_may_draw_if_you_played_another_character_this_turn(self):
        # 6.2.4 secondary "if" checked on resolution; "another" (6.1.6) excludes himself; actions don't count; "may".
        et = self.C('Mickey Mouse - Experienced Traveler')
        deck = [[self.RAVEN, self.GOGO, self.FRED], [self.DISTRACT] * 3]
        s = self.scen(hands=[[self.FRUFRU, self.DISTRACT], []], boards=[[et], [self.KOSLOV]], decks=deck, ink=(3, 0))
        played = self.pick(self.pick(s, kind='play', index=0), kind='quest', source=1)
        self.assertEqual(self.labels(self.pick(played, kind='resolve', target=None).players[0].hand),
                         ['Distract', 'Diablo - Watchful Raven'])
        self.assertEqual(self.labels(self.pick(played, kind='resolve', skip=True).players[0].hand), ['Distract'])
        self.assertEqual(self.legal(self.pick(s, kind='quest', source=1)), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        action = self.pick(self.drain(self.pick(s, kind='play', index=1)), kind='quest', source=1)
        self.assertEqual(self.legal(action), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.pick(self.scen(hands=[[et], []], ink=(3, 0)), kind='play', index=0)
        s.players[0].board[0].dry = True                                  # as if he could quest the turn he was played
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # ---- Mickey Mouse - Snowboard Ace ---------------------------------------------------------------
    def test_snowboard_ace_slippery_slope_on_play_and_whenever_he_leaves_play_each_opponent_discards(self):
        # 6.2.6 two trigger conditions; the opponent chooses (1.4.3 / 6.7.6); leaving play to the discard, the hand
        # (7.4.1, B20) or the inkwell all trigger it; being shifted onto keeps him in the Play zone (no trigger).
        ace = self.C('Mickey Mouse - Snowboard Ace')
        s = self.pick(self.pick(self.scen(hands=[[ace], [self.RAVEN, self.GOGO]], ink=(6, 0)), kind='play', index=0), kind='resolve')
        self.assertEqual((s.selection['player'], sorted(tuple(a['indices']) for a in self.legal(s))), (1, [(0,), (1,)]))
        s = self.pick(s, kind='discard_choice', indices=[1])
        self.assertEqual(self.labels(s.players[1].discard), ['Go Go Tomago - Working Late'])
        # Banished in a challenge on the opponent's turn.
        s = self.scen(hands=[[], [self.RAVEN, self.GOGO]], boards=[[{'card': ace, 'ready': False, 'damage': 5}], [self.FRED]])
        s.active = 1
        s = self.drain(self.pick(s, kind='challenge', source=2, target=1))
        self.assertEqual(len(s.players[1].hand), 1)                      # one hand card discarded (Fred is banished too)
        # Returned to his player's hand by the opponent's Milo Thatch - Getting His Hands Dirty.
        s = self.scen(hands=[[self.RAVEN], [self.C('Milo Thatch - Getting His Hands Dirty'), self.DISTRACT, self.GOGO]],
                      boards=[[ace], []], ink=(0, 7))
        s.active = 1
        s = self.pick(self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=None), kind='vm_discard_payment', index=0)
        s = self.pick(s, kind='vm_target', target=1)
        self.assertEqual([(q['controller'], q['source']) for q in s.bag], [(0, 1)])
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[1].discard), ['Distract', 'Go Go Tomago - Working Late'])
        # Put into the inkwell by your own Randall Boggs - Scary Smart.
        s = self.scen(hands=[[self.C('Randall Boggs - Scary Smart')], [self.RAVEN]], boards=[[ace], []], ink=(4, 0))
        s = self.pick(self.pick(self.pick(s, kind='play', index=0), kind='resolve'), kind='vm_zone_permanent', target=1)
        s = self.drain(s)
        self.assertEqual(self.labels(s.players[1].discard), ['Diablo - Watchful Raven'])
        # Shifted onto by Brave Little Prince: still in the Play zone, so no "leaves play".
        s = self.scen(hands=[[self.C('Mickey Mouse - Brave Little Prince')], [self.RAVEN]], boards=[[ace], []], ink=(5, 0))
        s = self.pick(s, kind='shift', source=1)
        self.assertEqual((s.bag, self.labels(s.players[1].hand)), ([], ['Diablo - Watchful Raven']))

    # ---- Mickey Mouse - Standard Bearer -------------------------------------------------------------
    def test_standard_bearer_stand_strong_chosen_character_gains_challenger_2_this_turn(self):
        # Mandatory "chosen character": any side, himself included (6.1.6), not an opposing Ward (8.15.1); 8.5.1 Challenger;
        # 6.1.13.4 this turn.
        sb = self.C('Mickey Mouse - Standard Bearer')
        s = self.scen(hands=[[sb], []], boards=[[self.FRED], [{'card': self.GOGO, 'ready': False}, self.WARD]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [1, 2, 4])
        s = self.pick(s, kind='resolve', target=1)
        self.assertEqual(self.kw(s, 1), {'Challenger': 2})
        self.assertEqual(self.card(self.pick(s, kind='challenge', source=1, target=2), 2).damage, 4)
        self.assertEqual(self.kw(self.end_turn(s), 1), {})

    # ---- Mickey Mouse - Trumpeter -------------------------------------------------------------------
    def test_trumpeter_sound_the_call_exert_and_2_ink_play_a_character_for_free_without_shift(self):
        # 4.4.2 / 6.3.1.1 a ⟳ cost needs a dry character; 1.5.3 the 2 ink in full; 6.1.7 "for free" ignores costs and
        # allows no other alternate cost (no Shift); only character cards; its play trigger resolves afterwards (6.7.8).
        tr, blp, ace = self.C('Mickey Mouse - Trumpeter'), self.C('Mickey Mouse - Brave Little Prince'), self.C('Mickey Mouse - Snowboard Ace')
        for ink, dry, offered in [(1, True, False), (2, False, False), (2, True, True)]:
            with self.subTest(ink=ink, dry=dry):
                s = self.scen(hands=[[self.CARDS], []], boards=[[{'card': tr, 'dry': dry}], []], ink=(ink, 0))
                self.assertEqual(self.has(s, kind='activate', source=1), offered)
        s = self.scen(hands=[[self.CARDS, self.DISTRACT, blp, ace], [self.RAVEN]], boards=[[tr], []], ink=(2, 0))
        s = self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual((s.players[0].ready_ink, self.card(s, 1).ready), (0, False))
        self.assertEqual(sorted(a['index'] for a in self.legal(s)), [0, 2, 3])
        self.assertEqual({a['kind'] for a in self.legal(s)}, {'vm_play_free'})
        s = self.pick(s, kind='vm_play_free', index=3)
        self.assertEqual(self.board(s, 0), ['Mickey Mouse - Trumpeter', 'Mickey Mouse - Snowboard Ace'])
        s = self.drain(s)
        self.assertEqual((self.labels(s.players[1].discard), s.players[0].ready_ink), (['Diablo - Watchful Raven'], 0))


class Audit20MightToMing(Audit20Base):
    # ---- Might Solve a Mystery ------------------------------------------------------------------
    def test_might_solve_a_mystery_takes_up_to_one_character_and_one_item_and_bottoms_the_rest(self):
        # "Look at the top 4": the 5th card stays on top; "up to 1 character card and up to 1 item card" (6.1.3 up to
        # includes 0); revealed cards from the looked-at group only (6.1.14); the rest on the bottom in any order;
        # song of cost 4: a cost-4 character can sing it (5.4.4.2), a cost-3 one can't.
        msm, specs = self.C('Might Solve a Mystery'), self.C('Infra-Pink Ultra Scan Specs')
        deck = [self.RAVEN, specs, self.DISTRACT, self.FRED, self.GOGO]
        start = self.pick(self.pick(self.scen(hands=[[msm], []], decks=[deck, []], ink=(4, 0)), kind='play', index=0),
                          kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.legal(start) if a['kind'] == 'vm_reveal_take'), [0, 1, 3])
        self.assertTrue(self.has(start, kind='vm_reveal_decline'))
        s = self.pick(start, kind='vm_reveal_take', index=0)             # Raven: the character quota is used up
        self.assertEqual([a for a in self.legal(s) if a['kind'] == 'vm_reveal_take'], [{'kind': 'vm_reveal_take', 'index': 0}])
        s = self.drain(self.pick(s, kind='vm_reveal_take', index=0))      # the item
        self.assertEqual(self.labels(s.players[0].hand), ['Diablo - Watchful Raven', 'Infra-Pink Ultra Scan Specs'])
        self.assertEqual(self.labels(s.players[0].deck[:1]), ['Go Go Tomago - Working Late'])
        self.assertEqual(sorted(self.labels(s.players[0].deck[1:])), ['Distract', 'Donald Duck - Nephew Fred'])
        declined = self.drain(self.pick(start, kind='vm_reveal_decline'))
        self.assertEqual((declined.players[0].hand, self.labels(declined.players[0].deck[:1])), ([], ['Go Go Tomago - Working Late']))
        self.assertTrue(self.has(self.scen(hands=[[msm], []], boards=[[self.KOSLOV], []]), kind='sing', source=1))
        self.assertFalse(self.has(self.scen(hands=[[msm], []], boards=[[self.ABUELITA], []]), kind='sing'))

    # ---- Miguel Rivera - Accomplished Musician ----------------------------------------------------
    def test_accomplished_musician_transcendent_performance_returns_a_character_card_from_your_discard(self):
        # Mandatory (no "may"); only character cards; also when played by Shift 3 (shifting is playing, 8.10.1).
        am, street = self.C('Miguel Rivera - Accomplished Musician'), self.C('Miguel Rivera - Street Musician')
        s = self.scen(hands=[[am], []], discards=[[self.DISTRACT, self.RAVEN, self.FRED], [self.GOGO]], ink=(5, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        self.assertEqual(self.legal(s), [{'kind': 'vm_recover', 'index': 1}, {'kind': 'vm_recover', 'index': 2}])
        s = self.pick(s, kind='vm_recover', index=2)
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)),
                         (['Donald Duck - Nephew Fred'], ['Distract', 'Diablo - Watchful Raven']))
        s = self.scen(hands=[[am], []], boards=[[street], []], discards=[[self.RAVEN], []], ink=(3, 0))
        s = self.drain(self.pick(s, kind='shift', source=1))
        self.assertEqual((self.labels(s.players[0].hand), len(s.players[0].board[0].under)), (['Diablo - Watchful Raven'], 1))
        s = self.drain(self.pick(self.scen(hands=[[am], []], discards=[[self.DISTRACT], []], ink=(5, 0)), kind='play', index=0))
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], ['Distract']))

    # ---- Miguel Rivera - Promising Musician -------------------------------------------------------
    def test_promising_musician_crowd_pleaser_gains_1_lore_whenever_he_sings_a_song(self):
        # Only when he is the singer (also with Sing Together, 8.12.3); not when another character sings or the song is paid for.
        pm, chill, loco = self.C('Miguel Rivera - Promising Musician'), self.C('Sudden Chill'), self.C('Un Poco Loco')
        s = self.scen(hands=[[chill], [self.RAVEN]], boards=[[pm, self.ABUELITA], []], ink=(2, 0))
        sung = self.drain(self.pick(s, kind='sing', source=1))
        self.assertEqual((sung.players[0].lore, self.labels(sung.players[1].discard)), (1, ['Diablo - Watchful Raven']))
        self.assertEqual(self.drain(self.pick(s, kind='sing', source=2)).players[0].lore, 0)
        self.assertEqual(self.drain(self.pick(s, kind='play', index=0)).players[0].lore, 0)
        s = self.scen(hands=[[loco], []], boards=[[self.FRUFRU, pm, self.RAVEN], []])
        s = self.pick(self.pick(self.pick(s, kind='begin_singing'), kind='choose_singer', source=1), kind='choose_singer', source=2)
        s = self.drain(self.pick(s, kind='finish_singing'))
        self.assertEqual(s.players[0].lore, 1)

    # ---- Miguel Rivera - Street Musician ----------------------------------------------------------
    def test_street_musician_share_the_music_plus_1_lore_and_singer_3_while_a_song_is_in_your_discard(self):
        # 6.1.13.5 While; a song card in YOUR discard (a non-song action or the opponent's song doesn't count); Singer 3.
        sm, chill, stand = self.C('Miguel Rivera - Street Musician'), self.C('Sudden Chill'), self.C('Stand Out')
        for discards, lore, keywords in [([[], []], 1, {}), ([[self.DISTRACT], [chill]], 1, {}), ([[chill], []], 2, {'Singer': 3})]:
            with self.subTest(discards=discards):
                s = self.scen(hands=[[stand], []], boards=[[sm], []], discards=discards)
                self.assertEqual((self.stat(s, 1, 'lore'), self.kw(s, 1), self.has(s, kind='sing')), (lore, keywords, lore == 2))
        s = self.scen(boards=[[sm], []], discards=[[chill], []])
        self.assertEqual(self.pick(s, kind='quest', source=1).players[0].lore, 2)

    # ---- Mike Wazowski - Heroic Climber -----------------------------------------------------------
    def test_heroic_climber_find_a_friend_each_player_reveals_and_decides_for_their_own_card(self):
        # 6.2.6 on play and on quest; 6.7.6.1 both reveal, then each player in turn order; "they may" (each player
        # decides); a non-character goes to the bottom; a declined character goes to the bottom too: a declined "may"
        # takes "Otherwise" (decision 6, from the official Prophetic Vision ruling, rule 1.1.4).
        hc = self.C('Mike Wazowski - Heroic Climber')
        s = self.scen(hands=[[hc], []], decks=[[self.RAVEN, self.GOGO], [self.DISTRACT, self.FRED, self.GOGO]], ink=(2, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        self.assertEqual((s.selection['player'], self.kinds(s)), (0, ['vm_reveal_decline', 'vm_reveal_take']))
        taken = self.drain(self.pick(s, kind='vm_reveal_take'))
        self.assertEqual(self.labels(taken.players[0].hand), ['Diablo - Watchful Raven'])
        self.assertEqual(self.labels(taken.players[1].deck), ['Donald Duck - Nephew Fred', 'Go Go Tomago - Working Late', 'Distract'])
        declined = self.drain(self.pick(s, kind='vm_reveal_decline'))
        # Decision 6 (rule 1.1.4): the declined character goes to the bottom of its player's deck (it used to stay on top).
        self.assertEqual(self.labels(declined.players[0].deck), ['Go Go Tomago - Working Late', 'Diablo - Watchful Raven'])
        s = self.scen(hands=[[hc], []], decks=[[self.DISTRACT, self.GOGO], [self.FRED, self.GOGO]], ink=(2, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        self.assertEqual(s.selection['player'], 1)                       # the opponent chooses for their character
        s = self.pick(s, kind='vm_reveal_take')
        self.assertEqual((self.labels(s.players[0].deck), self.labels(s.players[1].hand)),
                         (['Go Go Tomago - Working Late', 'Distract'], ['Donald Duck - Nephew Fred']))
        s = self.pick(self.scen(boards=[[hc], []], decks=[[self.RAVEN], []]), kind='quest', source=1)
        self.assertEqual(len(s.bag), 1)

    # ---- Mike Wazowski - Well-Rounded Entertainer -------------------------------------------------
    def test_well_rounded_entertainer_make_em_laugh_pays_2_in_full_for_chosen_character_plus_1_lore_this_turn(self):
        # 6.1.5 the 2 ink is a cost; 1.5.3 / 6.1.4.1 it must be payable in full (else treated as declined); ink drops can
        # pay (1.13.1.2); chosen character any side but not an opposing Ward; 6.1.13.4 this turn.
        we = self.C('Mike Wazowski - Well-Rounded Entertainer')
        for ink, can_pay in [(2, False), (3, True)]:
            with self.subTest(ink=ink):
                s = self.scen(hands=[[we], []], boards=[[self.FRUFRU], [self.RAVEN, self.WARD]], ink=(ink, 0))
                s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
                self.assertEqual(self.has(s, kind='vm_pay', accept=True), can_pay)
        s = self.scen(hands=[[we], []], boards=[[self.FRUFRU], [self.RAVEN, self.WARD]], ink=(3, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve')
        declined = self.drain(self.pick(s, kind='vm_pay', accept=False))
        self.assertEqual((declined.players[0].ready_ink, self.stat(declined, 2, 'lore')), (2, 2))
        s = self.pick(s, kind='vm_pay', accept=True)
        self.assertEqual((s.players[0].ready_ink, self.targets(s, 'vm_target')), (0, [1, 2, 4]))
        s = self.pick(s, kind='vm_target', target=2)
        self.assertEqual(self.stat(s, 2, 'lore'), 3)
        self.assertEqual(self.stat(self.end_turn(s), 2, 'lore'), 2)
        s = self.scen(hands=[[we], []], boards=[[self.FRUFRU], [self.RAVEN]], ink=(1, 0))
        s.players[0].ink_drops = 2
        s = self.pick(self.pick(s, kind='play', index=0, drops=None), kind='resolve')   # Mike paid with the ready ink
        self.assertTrue(self.has(s, kind='vm_pay', accept=True, drops=2))

    # ---- Milo Thatch - Courageous Explorer --------------------------------------------------------
    def test_courageous_explorer_fascinating_discovery_plus_1_lore_during_your_turn_after_2_cards_hit_your_discard(self):
        # 6.1.13.1 During your turn; cards put into YOUR discard this turn: resolved actions (6.7.1.2), a banished
        # character and the card under it (8.10.7 / 5.1.1.7); the opponent's discards don't count.
        ce, chill = self.C('Milo Thatch - Courageous Explorer'), self.C('Sudden Chill')
        s = self.scen(hands=[[self.DISTRACT, self.DISTRACT], []], boards=[[ce], [self.KOSLOV]], ink=(4, 0))
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.stat(s, 1, 'lore'), 1)
        s = self.drain(self.pick(s, kind='play', index=0))
        self.assertEqual(self.stat(s, 1, 'lore'), 2)
        self.assertEqual(self.pick(s, kind='quest', source=1).players[0].lore, 2)
        self.assertEqual(self.stat(self.end_turn(s), 1, 'lore'), 1)       # not during the opponent's turn
        s = self.drain(self.pick(self.scen(hands=[[chill], [self.RAVEN, self.GOGO]], boards=[[ce], []], ink=(2, 0)), kind='play', index=0))
        self.assertEqual((len(s.players[1].discard), self.stat(s, 1, 'lore')), (1, 1))
        s = self.scen(boards=[[ce, {'card': self.FRUFRU, 'damage': 2, 'dry': True, 'under': [{'card': self.FRED}]}],
                              [{'card': self.RAVEN, 'ready': False}]])
        s = self.drain(self.pick(s, kind='challenge', source=2, target=3))
        self.assertEqual(self.stat(s, 1, 'lore'), 2)

    # ---- Milo Thatch - Getting His Hands Dirty ----------------------------------------------------
    def test_getting_his_hands_dirty_scholars_gambit_may_discard_to_return_chosen_character_to_hand(self):
        # 6.1.5.1 "[A] to [B]": choose and discard first, then the chosen character (any side, himself included; not an
        # opposing Ward) returns to its player's hand; "may"; with no card to discard, [B] can't happen.
        milo = self.C('Milo Thatch - Getting His Hands Dirty')
        s = self.scen(hands=[[milo, self.DISTRACT, self.GOGO], []], boards=[[self.FRUFRU], [self.RAVEN, self.WARD]], ink=(7, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=None)
        self.assertEqual(self.legal(s), [{'kind': 'vm_discard_payment', 'index': 0}, {'kind': 'vm_discard_payment', 'index': 1}])
        s = self.pick(s, kind='vm_discard_payment', index=1)
        self.assertEqual((self.labels(s.players[0].discard), self.targets(s, 'vm_target')), (['Go Go Tomago - Working Late'], [1, 2, 4]))
        bounced = self.pick(s, kind='vm_target', target=2)
        self.assertEqual((self.labels(bounced.players[1].hand), self.board(bounced, 1)), (['Diablo - Watchful Raven'], ['Aladdin - Prince Ali']))
        himself = self.pick(s, kind='vm_target', target=4)
        self.assertEqual(self.labels(himself.players[0].hand), ['Distract', 'Milo Thatch - Getting His Hands Dirty'])
        s = self.scen(hands=[[milo, self.DISTRACT], []], boards=[[self.FRUFRU], [self.RAVEN]], ink=(7, 0))
        declined = self.pick(self.pick(s, kind='play', index=0), kind='resolve', skip=True)
        self.assertEqual((self.labels(declined.players[0].hand), self.board(declined, 1)), (['Distract'], ['Diablo - Watchful Raven']))
        s = self.scen(hands=[[milo], []], boards=[[self.FRUFRU], [self.RAVEN]], ink=(7, 0))
        s = self.drain(self.pick(s, kind='play', index=0), prefer=lambda o: o[0])
        self.assertEqual(self.board(s, 1), ['Diablo - Watchful Raven'])

    def test_getting_his_hands_dirty_practical_knowledge_draws_at_end_of_your_turn_after_2_discards(self):
        # 6.2.4 the "if" is checked as the end-of-turn ability resolves; only your discard, only your turn.
        milo = self.C('Milo Thatch - Getting His Hands Dirty')
        deck = [[self.RAVEN, self.GOGO, self.FRED, self.FRED, self.FRED], [self.DISTRACT] * 5]
        s = self.scen(hands=[[self.DISTRACT, self.DISTRACT], []], boards=[[milo], [self.KOSLOV]], decks=deck, ink=(4, 0))
        s = self.drain(self.pick(self.drain(self.pick(s, kind='play', index=0)), kind='play', index=0))
        s = self.drain(self.end_turn(s))
        self.assertEqual(self.labels(s.players[0].hand), ['Diablo - Watchful Raven', 'Go Go Tomago - Working Late', 'Donald Duck - Nephew Fred'])
        s = self.scen(hands=[[self.DISTRACT], []], boards=[[milo], [self.KOSLOV]], decks=deck, ink=(4, 0))
        s = self.end_turn(self.drain(self.pick(s, kind='play', index=0)))
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.scen(hands=[[], [self.DISTRACT, self.DISTRACT]], boards=[[milo], [self.KOSLOV]], decks=deck, ink=(0, 4))
        s.active = 1
        s = self.drain(self.pick(self.drain(self.pick(s, kind='play', index=0)), kind='play', index=0))
        self.assertEqual(self.end_turn(s).bag, [])

    # ---- Mim's Malice --------------------------------------------------------------------------------
    def test_mims_malice_moves_up_to_3_damage_from_chosen_character_to_chosen_opposing_character(self):
        # "up to 3" (0..min(3, damage)); source any character (your own Ward is choosable, an opposing Ward isn't, 8.15.1);
        # destination opposing only; moved damage ignores Resist (8.8.3: Busy Go-Getter has Resist +2 on your turn).
        mm, bgg = self.C("Mim's Malice"), self.C('Minnie Mouse - Busy Go-Getter')
        s = self.scen(hands=[[mm], []], boards=[[{'card': self.GOGO, 'damage': 4, 'dry': True}, {'card': self.WARD, 'damage': 1, 'dry': True}],
                                                [self.RAVEN, {'card': self.WARD, 'damage': 1, 'dry': True}, {'card': bgg, 'damage': 1, 'dry': True}]], ink=(2, 0))
        s = self.pick(s, kind='play', index=0)
        options = {(a['target'], a['to_target']): [] for a in self.legal(s)}
        for a in self.legal(s):
            options[(a['target'], a['to_target'])].append(a['amount'])
        self.assertEqual(options, {(1, 3): [0, 1, 2, 3], (1, 5): [0, 1, 2, 3], (2, 3): [0, 1], (2, 5): [0, 1],
                                   (3, 5): [0], (5, 3): [0, 1]})
        self.assertEqual(self.kw(s, 5), {'Resist': 2})
        moved = self.pick(s, kind='resolve_action', target=1, to_target=3, amount=3)
        self.assertEqual((self.card(moved, 1).damage, self.labels(moved.players[1].discard)), (1, ['Diablo - Watchful Raven']))
        moved = self.pick(s, kind='resolve_action', target=1, to_target=5, amount=1)   # 1 + 1 = her 2 willpower, Resist ignored
        self.assertEqual(self.labels(moved.players[1].discard), ['Minnie Mouse - Busy Go-Getter'])

    # ---- Ming Lee - Giant Red Panda --------------------------------------------------------------------
    def test_giant_red_panda_path_of_destruction_readies_her_after_challenging_a_character(self):
        # Temporary Shift 7 onto a Ming Lee; 4.6.5 "challenges" triggers resolve before challenge damage; "another
        # character" (a location doesn't trigger it); "She can't quest for the rest of this turn"; 8.10.8.5 at the end of
        # the turn only she returns to hand and her damage is removed.
        grp, pp, loc = self.C('Ming Lee - Giant Red Panda'), self.C('Ming Lee - Proud Parent'), self.C('Zootopia - Tundratown')
        foes = [{'card': self.RAVEN, 'ready': False}, {'card': self.KOSLOV, 'ready': False}, loc]
        self.assertFalse(self.has(self.scen(hands=[[grp], []], boards=[[pp], foes], ink=(6, 0)), kind='shift_variant'))
        s = self.pick(self.scen(hands=[[grp], []], boards=[[pp], foes], ink=(7, 0)), kind='shift_variant', source=1)
        s = self.pick(s, kind='challenge', source=1, target=2)
        self.assertEqual((self.card(s, 1).damage, self.card(s, 1).ready), (0, False))   # before the damage step
        s = self.drain(s)
        self.assertEqual((self.card(s, 1).ready, self.card(s, 1).damage), (True, 3))
        self.assertFalse(self.has(s, kind='quest', source=1))
        s = self.drain(self.pick(s, kind='challenge', source=1, target=3))
        self.assertTrue(self.card(s, 1).ready)
        s = self.pick(s, kind='challenge', source=1, target=4)            # a location: no trigger
        self.assertEqual((s.bag, self.card(s, 1).ready), ([], False))
        s = self.drain(self.end_turn(s))
        self.assertEqual((self.labels(s.players[0].hand), self.board(s, 0)), (['Ming Lee - Giant Red Panda'], ['Ming Lee - Proud Parent']))

    # ---- Ming Lee - Overprotective Parent ---------------------------------------------------------------
    def test_overprotective_parent_youre_grounded_when_you_shift_onto_her(self):
        # 4.3.4.2 a shift onto her meets the condition; chosen opposing exerted character (Ward excluded) skips only its
        # next ready; a normal play or a shift onto another Ming Lee doesn't trigger it; any shifter counts (Sun Yee's
        # Red Panda Shift).
        grp, op, pp = self.C('Ming Lee - Giant Red Panda'), self.C('Ming Lee - Overprotective Parent'), self.C('Ming Lee - Proud Parent')
        exerted = lambda cid: {'card': cid, 'ready': False, 'dry': True}
        s = self.scen(hands=[[grp], []], boards=[[op], [exerted(self.RAVEN), exerted(self.WARD), self.KOSLOV]], ink=(7, 0))
        s = self.pick(s, kind='shift_variant', source=1)
        self.assertEqual(self.targets(s, 'resolve'), [2])
        s = self.drain(self.end_turn(self.pick(s, kind='resolve', target=2)))
        self.assertEqual((s.active, self.card(s, 2).ready, self.card(s, 3).ready), (1, False, True))
        s = self.drain(self.end_turn(self.drain(self.end_turn(s))))
        self.assertEqual((s.active, self.card(s, 2).ready), (1, True))
        played = self.pick(self.scen(hands=[[pp], []], boards=[[op], [exerted(self.RAVEN)]], ink=(3, 0)), kind='play', index=0)
        self.assertEqual(played.bag, [])
        other = self.pick(self.scen(hands=[[grp], []], boards=[[op, pp], [exerted(self.RAVEN)]], ink=(7, 0)), kind='shift_variant', source=2)
        self.assertEqual(other.bag, [])
        sun_yee = self.pick(self.scen(hands=[[self.C('Sun Yee - Red Panda Spirit')], []], boards=[[op], [exerted(self.RAVEN)]], ink=(9, 0)),
                            kind='shift_variant', source=1)
        self.assertEqual(self.targets(sun_yee, 'resolve'), [2])
        # Only the ready step is stopped: a ready effect later in that turn (It's Gonna Be Great!) still works.
        s = self.scen(hands=[[grp], [self.C("It's Gonna Be Great!")]], boards=[[op], [exerted(self.RAVEN)]], ink=(7, 3))
        s = self.drain(self.end_turn(self.pick(self.pick(s, kind='shift_variant', source=1), kind='resolve', target=2)))
        self.assertFalse(self.card(s, 2).ready)
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)
        self.assertTrue(self.card(s, 2).ready)

    # ---- Ming Lee - Proud Parent -------------------------------------------------------------------------
    def test_proud_parent_biggest_fan_and_follow_the_music_each_pay_1_less(self):
        # 4.3.6 self-referential payment modifiers (1.5.4); a Meilin Lee of yours (not the opponent's); a song played this
        # turn, sung included (1.5.5.1), not a non-song action and not last turn's song.
        pp, meilin, chill = self.C('Ming Lee - Proud Parent'), self.C('Meilin Lee - Losing Control'), self.C('Sudden Chill')
        cost = lambda s: self.e.play_cost(s, self.e.cards[pp])
        self.assertEqual(cost(self.scen(hands=[[pp, chill], []], ink=(5, 0))), 3)
        self.assertEqual(cost(self.scen(hands=[[pp, chill], []], boards=[[meilin], []], ink=(5, 0))), 2)
        self.assertEqual(cost(self.scen(hands=[[pp, chill], []], boards=[[], [meilin]], ink=(5, 0))), 3)
        s = self.drain(self.pick(self.scen(hands=[[pp, chill], [self.RAVEN]], boards=[[meilin], []], ink=(5, 0)), kind='play', index=1))
        self.assertEqual(cost(s), 1)
        self.assertEqual(self.pick(s, kind='play', index=0).players[0].ready_ink, 2)
        s = self.drain(self.pick(self.scen(hands=[[pp, chill], [self.RAVEN]], boards=[[self.ABUELITA], []], ink=(5, 0)), kind='sing', index=1))
        self.assertEqual(cost(s), 2)
        s = self.drain(self.pick(self.scen(hands=[[pp, self.DISTRACT], []], boards=[[], [self.KOSLOV]], ink=(5, 0)), kind='play', index=1))
        self.assertEqual(cost(s), 3)
        s = self.drain(self.pick(self.scen(hands=[[pp, chill], [self.RAVEN]], ink=(5, 0)), kind='play', index=1))
        s = self.drain(self.end_turn(self.drain(self.end_turn(s))))
        self.assertEqual((s.active, cost(s)), (0, 3))


class Audit20Minnie(Audit20Base):
    # ---- Minnie Mouse - Amethyst Champion -------------------------------------------------------
    def test_amethyst_champion_mystical_balance_may_draw_when_another_amethyst_character_of_yours_is_banished_in_a_challenge(self):
        # "your other Amethyst characters" (5.2.5.1 dual ink counts; 6.1.6 not herself); "banished in a challenge"
        # (attacker or defender), not by an action; opposing characters don't count; "may".
        ac, duo = self.C('Minnie Mouse - Amethyst Champion'), self.C('Pocahontas & Meeko - Adventurous Friends')
        deck = [[self.RAVEN, self.GOGO, self.FRED, self.FRED], [self.DISTRACT] * 4]
        big = {'card': self.CAULDRON, 'ready': False, 'dry': True}
        s = self.pick(self.scen(boards=[[ac, self.HAPPY], [big]], decks=deck), kind='challenge', source=2, target=3)
        self.assertEqual(self.labels(self.pick(s, kind='resolve', target=None).players[0].hand), ['Diablo - Watchful Raven'])
        self.assertEqual(self.pick(s, kind='resolve', skip=True).players[0].hand, [])
        for board, bagged in [([ac, self.FRED], 0), ([ac, duo], 1)]:
            with self.subTest(board=self.labels(board)):
                s = self.pick(self.scen(boards=[board, [big]], decks=deck), kind='challenge', source=2, target=3)
                self.assertEqual(len(s.bag), bagged)
        self.assertEqual(self.pick(self.scen(boards=[[ac, self.HAPPY], [big]], decks=deck), kind='challenge', source=1, target=3).bag, [])
        s = self.scen(boards=[[ac, {'card': self.HAPPY, 'ready': False, 'dry': True}], [self.CAULDRON]], decks=deck)
        s.active = 1
        self.assertEqual([(q['controller'], q['source']) for q in self.pick(s, kind='challenge', source=3, target=2).bag], [(0, 1)])
        s = self.scen(hands=[[], [self.C('Dragon Fire')]], boards=[[ac, self.HAPPY], []], decks=deck, ink=(0, 5))
        s.active = 1
        self.assertEqual(self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2).bag, [])
        s = self.scen(boards=[[ac, self.CAULDRON], [{'card': self.HAPPY, 'ready': False, 'dry': True}]], decks=deck)
        self.assertEqual(self.pick(s, kind='challenge', source=2, target=3).bag, [])

    # ---- Minnie Mouse - Busy Go-Getter ------------------------------------------------------------
    def test_busy_go_getter_great_find_resist_2_only_during_each_opponents_turn(self):
        # 6.1.13.1 During each opponent's turn; 8.8.1 Resist +2 reduces challenge damage.
        bgg = self.C('Minnie Mouse - Busy Go-Getter')
        s = self.scen(boards=[[{'card': bgg, 'ready': False, 'dry': True}], [self.RAVEN]])
        self.assertEqual(self.kw(s, 1), {})
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1), {'Resist': 2})
        self.assertEqual(self.card(self.pick(s, kind='challenge', source=2, target=1), 1).damage, 1)   # 3 - 2
        s = self.pick(self.scen(boards=[[bgg], [{'card': self.FRED, 'ready': False, 'dry': True}]]), kind='challenge', source=1, target=2)
        self.assertEqual(self.labels(s.players[0].discard), ['Minnie Mouse - Busy Go-Getter'])   # full 2 damage on her own turn

    # ---- Minnie Mouse - Ghost Hunter ----------------------------------------------------------------
    def test_ghost_hunter_search_the_shadows_chosen_detective_gains_alert_this_turn(self):
        # Mandatory "chosen Detective character" (any side, herself included; not a non-Detective); 8.2.1 Alert lets it
        # challenge an Evasive character; 6.1.13.4 this turn.
        gh, jasper, nick = self.C('Minnie Mouse - Ghost Hunter'), self.C('Jasper - Dodgy Boater'), self.C('Nick Wilde - Sly Fox Sleuth')
        s = self.scen(hands=[[gh], []], boards=[[self.HIGGINS, self.FRED], [{'card': jasper, 'ready': False, 'dry': True}, nick]], ink=(2, 0))
        self.assertFalse(self.has(s, kind='challenge', source=1, target=3))
        s = self.pick(s, kind='play', index=0)
        self.assertEqual(self.targets(s, 'resolve'), [1, 4, 5])
        s = self.pick(s, kind='resolve', target=1)
        self.assertEqual(self.kw(s, 1), {'Alert': 1})
        self.assertTrue(self.has(s, kind='challenge', source=1, target=3))
        self.assertEqual(self.kw(self.end_turn(s), 1), {})

    # ---- Minnie Mouse - Mrs. Cratchit ----------------------------------------------------------------
    def test_mrs_cratchit_a_mothers_love_puts_the_top_card_under_your_boost_card_then_draws(self):
        # 6.1.5.1 "[A]. If you do, [B]": only your characters or locations with Boost; facedown (8.4.2); the draw needs the
        # put-under to happen (no Boost card, an empty deck or declining: no draw).
        mc, ariel = self.C('Minnie Mouse - Mrs. Cratchit'), self.C('Ariel - Ethereal Voice')
        house, beast = self.C("Scrooge's Counting House - Ebenezer's Office"), self.C('Beast - Aggressive Lord')
        deck = [[self.RAVEN, self.GOGO, self.FRED, self.FRED], [self.DISTRACT] * 4]
        s = self.scen(hands=[[mc], []], boards=[[ariel, house, self.FRUFRU], [beast]], decks=deck, ink=(5, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=None)
        self.assertEqual(self.targets(s, 'vm_zone_under_recipient'), [1, 2])
        s = self.drain(self.pick(s, kind='vm_zone_under_recipient', target=2))
        self.assertEqual([(self.labels([u['card']])[0], u.get('faceup')) for u in self.card(s, 2).under], [('Diablo - Watchful Raven', False)])
        self.assertEqual(self.labels(s.players[0].hand), ['Go Go Tomago - Working Late'])
        s = self.scen(hands=[[mc], []], boards=[[ariel], []], decks=deck, ink=(5, 0))
        declined = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve', skip=True))
        self.assertEqual((declined.players[0].hand, len(declined.players[0].deck)), ([], 4))
        s = self.scen(hands=[[mc], []], boards=[[self.FRUFRU], [beast]], decks=deck, ink=(5, 0))
        no_boost = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=None))
        self.assertEqual((no_boost.players[0].hand, len(no_boost.players[0].deck)), ([], 4))
        s = self.scen(hands=[[mc], []], boards=[[ariel], []], decks=[[], [self.DISTRACT]], ink=(5, 0))
        empty = self.drain(self.pick(self.pick(s, kind='play', index=0), kind='resolve', target=None), prefer=lambda o: o[0])
        self.assertEqual((self.card(empty, 1).under, empty.players[0].hand), ([], []))

    # ---- Minnie Mouse - Practical Traveler -------------------------------------------------------------
    def test_practical_traveler_discerning_eye_gains_1_lore_if_you_played_another_character_this_turn(self):
        # 6.2.4 secondary "if" checked as it resolves; mandatory; "another" excludes herself; the opponent's plays don't count.
        ptv = self.C('Minnie Mouse - Practical Traveler')
        s = self.scen(hands=[[self.FRUFRU], []], boards=[[ptv], []], ink=(1, 0))
        self.assertEqual(self.drain(self.pick(self.pick(s, kind='play', index=0), kind='quest', source=1)).players[0].lore, 2)
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=1)).players[0].lore, 1)
        s = self.scen(hands=[[], [self.FRUFRU]], boards=[[ptv], []], ink=(0, 1))
        s.active = 1
        s = self.drain(self.end_turn(self.pick(s, kind='play', index=0)))
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=1)).players[0].lore, 1)
        s = self.pick(self.scen(hands=[[ptv], []], ink=(1, 0)), kind='play', index=0)
        s.players[0].board[0].dry = True                                  # as if she could quest the turn she was played
        self.assertEqual(self.drain(self.pick(s, kind='quest', source=1)).players[0].lore, 1)

    # ---- Minnie Mouse - Sweetheart Princess -------------------------------------------------------------
    def test_sweetheart_princess_royal_favor_your_characters_named_mickey_mouse_gain_support(self):
        # 5.2.6 / 5.2.6.1 name match (a two-name card named Mickey Mouse counts); only yours; 8.13.1 Support triggers on quest.
        sp, duo, tf = self.C('Minnie Mouse - Sweetheart Princess'), self.C('Mickey Mouse & Minnie Mouse - Adventuring Duo'), self.C('Mickey Mouse - True Friend')
        s = self.scen(boards=[[sp, tf, duo, self.FRUFRU], [tf]])
        self.assertEqual([self.kw(s, uid) for uid in (1, 2, 3, 4, 5)], [{}, {'Support': 1}, {'Support': 1}, {}, {}])
        s = self.pick(s, kind='quest', source=2)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.pick(s, kind='resolve', target=4)
        self.assertEqual(self.stat(s, 4, 'strength'), 1 + 3)

    def test_sweetheart_princess_bye_bye_now_may_banish_chosen_exerted_character_with_5_strength_or_more(self):
        # 6.1.3.1 limiter "with 5 ¤ or more" (5 included, current strength); exerted only; any side (yours too); an
        # opposing Ward can't be chosen (8.15.1); "may".
        sp, hades, inner = self.C('Minnie Mouse - Sweetheart Princess'), self.C('Hades - Meticulous Schemer'), self.C('Inner Strength')
        x = lambda cid: {'card': cid, 'ready': False, 'dry': True}
        s = self.scen(boards=[[sp, x(self.CARDS)], [x(self.CAULDRON), self.CAULDRON, x(self.KOSLOV), x(hades)]])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.targets(s, 'resolve'), [2, 3])
        self.assertEqual(self.labels(self.pick(s, kind='resolve', target=3).players[1].discard), ['Cauldron Born - Mindless Horde'])
        self.assertEqual(self.pick(s, kind='resolve', skip=True).players[1].discard, [])
        s = self.scen(hands=[[inner], []], boards=[[sp], [x(self.KOSLOV)]], ink=(2, 0))
        s = self.pick(self.pick(s, kind='play', index=0), kind='resolve_action', target=2)          # Koslov 4 -> 5
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.targets(s, 'resolve'), [2])

if __name__ == '__main__':
    unittest.main()
