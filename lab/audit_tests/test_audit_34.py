"""Card-by-card rules audit, batch 34 (Webby Vanderquack - Mystery Enthusiast .. Wreck-It Ralph - Raging Wrecker).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings (including the one program error found, Woody - Leader of
the Toys) and the Rust evidence are in data/audit-notes/34.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_34

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
import engine as engine_module
from engine import Engine
from rules_catalog import load_catalog

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
RUST_EXPORT = LAB / 'engine-rs/data/executable.min.json'
BATCH = BATCHES / '34.txt'
_ENGINE = None


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class AuditBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}

    # ---- fixtures (vanilla unless noted) -----------------------------------------------------
    def c(self, label):
        return self.by[label]

    GEESE = 'Abigail & Amelia - Gossiping Geese'            # 2-cost 2/2, lore 2, Sapphire
    ABUELITA = 'Abuelita - Loving Grandmother'               # 3-cost 3/3, lore 2, Amber
    CALLAGHAN = 'Abigail Callaghan - Seasoned Test Pilot'    # 5-cost 7/6, Ruby
    KOSLOV = 'Koslov - Imposing Enforcer'                    # 4-cost 4/4, Steel
    BAGHEERA = 'Bagheera - Cautious Explorer'                # 3-cost 4/4
    MORGANA = 'Morgana Macawber - Self-Centered Spellcaster' # 3-cost 5/3
    BIG_NOSE = 'Big Nose - Lovesick Poet'                    # 1-cost 1/3
    TRUE_FRIEND = 'Mickey Mouse - True Friend'               # 3-cost, Amber
    PRINCE_ALI = 'Aladdin - Prince Ali'                      # Ward, 2/2
    WINIFRED = 'Winifred - Exasperated Elephant'             # Ward, 6/6 (batch card)
    WOODY_1 = 'Woody - Waiting for a Friend'                 # 1-cost 2/2 Toy (batch card)
    BUZZ = 'Buzz Lightyear - Space Ranger'                   # 2-cost 3/3 Toy
    HERCULES = 'Hercules - True Hero'                        # Bodyguard only
    CANNONS = 'Fire the Cannons!'                            # action: deal 2 damage to chosen character
    DIARY = "Webby's Diary"                                  # item (batch card)
    WATCH = "White Rabbit's Pocket Watch"                    # item (batch card)
    LAGOON = 'White Agony Plains - Golden Lagoon'            # location, move cost 1 (batch card)
    RALPH = 'Wreck-It Ralph - Raging Wrecker'                # Boost 1 (batch card)

    def at(self, label, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': self.c(label), 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

    def exerted(self, label, **extra):
        return self.at(label, ready=False, **extra)

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None, active=0):
        fill = [self.c(self.GEESE)] * 6
        hands = [[self.c(x) for x in seat] for seat in (hands or [[], []])]
        decks = [[self.c(x) for x in seat] for seat in decks] if decks is not None else [fill, list(fill)]
        s = self.e.scenario(hands=hands, boards=boards, decks=decks, ink=ink, lore=lore)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, self.c(x)) for x in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        s.active = active
        return s

    # ---- driving ------------------------------------------------------------------------------
    def actions(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def step(self, s, pred):
        matches = [a for a in self.actions(s) if pred(a)]
        self.assertTrue(matches, f'no legal action matches; legal: {self.actions(s)}')
        return self.e.step(s, matches[0])

    def take(self, s, **fields):
        return self.step(s, lambda a: all(a.get(k) == v for k, v in fields.items()))

    def has(self, s, **fields):
        return any(all(a.get(k) == v for k, v in fields.items()) for a in self.actions(s))

    def can_skip(self, s):
        return any(a.get('skip') for a in self.actions(s))

    def skip(self, s):
        return self.step(s, lambda a: bool(a.get('skip')))

    def hand_label(self, s, a, seat=None):
        return self.label(s.players[s.active if seat is None else seat].hand[a['index']])

    def play(self, s, label):
        return self.step(s, lambda a: a['kind'] == 'play' and self.hand_label(s, a) == label)

    def plays(self, s, label):
        return [a for a in self.actions(s, 'play') if self.hand_label(s, a) == label]

    def settle(self, s, pick=None):
        """Resolve everything pending, choosing with `pick` (default: the first option)."""
        for _ in range(80):
            if not (s.bag or s.pending or s.selection or s.singing):
                return s
            options = self.actions(s)
            s = self.e.step(s, pick(options) if pick else options[0])
        self.fail('did not settle')

    def end_turn(self, s):
        return self.settle(self.take(s, kind='end'))

    def label(self, cid):
        return self.e.cards[cid]['label']

    def labels(self, cards):
        return [self.label(cid) for cid in cards]

    def board(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.label(b.card) == label)

    def board_labels(self, s, seat):
        return [self.label(b.card) for b in s.players[seat].board]

    def uid(self, s, seat, label):
        return self.board(s, seat, label).uid

    def stat(self, s, seat, label, name):
        return self.e.stat(self.board(s, seat, label), name, s)

    def kw(self, s, seat, label):
        return self.e.keywords(s, self.board(s, seat, label))

    def target_labels(self, s, kind):
        out = []
        for a in self.actions(s, kind):
            if a.get('target') is None:
                continue
            seat, b = self.e.find(s, a['target'])
            out.append((seat, self.label(b.card)))
        return sorted(out)

    def option_labels(self, s, kind, zone='hand', seat=0):
        cards = getattr(s.players[seat], zone)
        return sorted(self.label(cards[a['index']]) for a in self.actions(s, kind))


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

    def batch(self):
        return [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]

    def test_printed_cost_ink_type_stats_classifications_colors_keywords_match_both_engines(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        for label in self.batch():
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
                self.assertEqual(sorted(c['colors']), sorted(p['colors']))
                self.assertEqual(bool(c['song']), 'Song' in p['subtypes'])
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(rust[label]['type'], p['type'])
                self.assertEqual(c['keywords'], keywords)
                self.assertEqual(rust[label]['keywords'], keywords)

    def test_rust_export_carries_the_same_programs_as_the_python_catalog(self):
        """Both engines read one compiled program per card; only documentation fields differ."""
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        docs = ('source_text', 'ontology_effect', 'ruling')
        strip = lambda rows: [{k: v for k, v in r.items() if k not in docs} for r in rows]
        for label in self.batch():
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual(rust[label]['effects'], strip(c['effects']))
                self.assertEqual(rust[label]['statics'], strip(c['statics']))

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        """Vanilla: Winnie the Pooh - Hunny Wizard, Woody - Waiting for a Friend. Keyword only: Wee Dingwall
        (Challenger +2), Winifred (Ward), Woolter & Jesse (Bodyguard, Challenger +2)."""
        expected = {
            'Winnie the Pooh - Hunny Wizard': {},
            'Woody - Waiting for a Friend': {},
            'Wee Dingwall - Scrappy Lad': {'Challenger': 2},
            'Winifred - Exasperated Elephant': {'Ward': 1},
            "Woolter & Jesse - Bellwether's Henchmen": {'Bodyguard': 1, 'Challenger': 2},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], keywords))

    def test_keyword_numbers_on_cards_with_other_abilities(self):
        expected = {
            'White Rabbit - Late Again': {'Evasive': 1},
            'Wildcat - Mechanic': {'Evasive': 1},
            'Willie the Giant - Ghost of Christmas Present': {'Boost': 3},
            'Winnie the Pooh & Piglet - Hunny Mages': {'Shift': 3},
            'With a Few Good Friends': {'Sing Together': 6},
            'Woody & Buzz Lightyear - Best Buddies': {'Shift': 5},
            'Woody - Jungle Guide': {'Shift': 3},
            'Wreck-It Ralph - Raging Wrecker': {'Boost': 1},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                self.assertEqual(self.e.cards[self.c(label)]['keywords'], keywords)

    def test_two_name_shift_cards_shift_onto_either_name(self):
        """5.2.6.1 / 8.10.1: Hunny Mages shifts onto a Winnie the Pooh or a Piglet; Best Buddies onto a Woody
        or a Buzz Lightyear. Not onto other names, not onto opposing characters."""
        mages = 'Winnie the Pooh & Piglet - Hunny Mages'
        s = self.scenario(hands=[[mages], []],
                          boards=[[self.at('Piglet - Hunny Mage Apprentice'), self.at('Winnie the Pooh - Hunny Wizard'),
                                   self.at(self.GEESE)], [self.at('Piglet - Entranced by Snow')]], ink=(3, 0))
        self.assertEqual(sorted(self.label(self.e.find(s, a['source'])[1].card) for a in self.actions(s, 'shift')),
                         ['Piglet - Hunny Mage Apprentice', 'Winnie the Pooh - Hunny Wizard'])
        buddies = 'Woody & Buzz Lightyear - Best Buddies'
        s = self.scenario(hands=[[buddies], []], boards=[[self.at(self.WOODY_1), self.at(self.BUZZ), self.at(self.GEESE)],
                                                          [self.at(self.WOODY_1)]], ink=(5, 0))
        self.assertEqual(sorted(self.label(self.e.find(s, a['source'])[1].card) for a in self.actions(s, 'shift')),
                         [self.BUZZ, self.WOODY_1])


# =====================================================================================================
class WebbyToWhiteRabbit(AuditBase):

    # ---- Webby Vanderquack - Mystery Enthusiast ----------------------------------------------------
    def test_webby_vanderquack_contagious_energy_gives_chosen_character_plus_1_strength_this_turn(self):
        """CONTAGIOUS ENERGY: 'When you play this character, chosen character gets +1 strength this turn.'
        Any character, Webby herself included (6.1.6: only 'another'/'other' excludes the source), but not
        an opposing Ward character (8.15.1). Mandatory (no 'may'); gone in the End-of-Turn Phase (6.1.13.4)."""
        webby = 'Webby Vanderquack - Mystery Enthusiast'
        s = self.scenario(hands=[[webby], []], boards=[[self.at(self.GEESE)], [self.at(self.ABUELITA), self.at(self.PRINCE_ALI)]],
                          ink=(1, 0))
        s = self.play(s, webby)
        self.assertEqual(self.target_labels(s, 'resolve'), [(0, self.GEESE), (0, webby), (1, self.ABUELITA)])
        self.assertFalse(self.can_skip(s))
        s = self.take(s, kind='resolve', target=self.uid(s, 1, self.ABUELITA))
        self.assertEqual(self.stat(s, 1, self.ABUELITA, 'strength'), 4)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 1, self.ABUELITA, 'strength'), 3)

    # ---- Webby's Diary ------------------------------------------------------------------------------
    def test_webbys_diary_latest_entry_may_pay_1_ink_to_draw_when_you_boost(self):
        """LATEST ENTRY: 'Whenever you put a card under one of your characters or locations, you may pay 1 ink
        to draw a card.' Boost puts a card under (8.4.1). Accepting pays 1 and draws; declining does neither
        (6.1.4)."""
        s = self.scenario(boards=[[self.at(self.DIARY), self.at(self.RALPH)], []], ink=(2, 0))
        s = self.take(s, kind='boost')
        self.assertEqual(len(self.board(s, 0, self.RALPH).under), 1)
        s = self.take(s, kind='resolve')
        self.assertEqual(sorted(a['accept'] for a in self.actions(s)), [False, True])
        paid = self.take(s, kind='vm_pay', accept=True)
        self.assertEqual((len(paid.players[0].hand), paid.players[0].ready_ink), (1, 0))
        declined = self.take(s, kind='vm_pay', accept=False)
        self.assertEqual((len(declined.players[0].hand), declined.players[0].ready_ink), (0, 1))

    def test_webbys_diary_latest_entry_cannot_draw_without_1_ready_ink(self):
        """6.1.5: '[A] to [B]' with an ink payment as [A] is a cost; 6.1.4.1 and Alex's ruling (1.5.3): it
        can't be chosen unless it can be paid in full. Boost spends the only ink, so only 'decline' is left."""
        s = self.scenario(boards=[[self.at(self.DIARY), self.at(self.RALPH)], []], ink=(1, 0))
        s = self.take(self.take(s, kind='boost'), kind='resolve')
        self.assertEqual(self.actions(s), [{'kind': 'vm_pay', 'accept': False}])
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 0)

    def test_webbys_diary_latest_entry_counts_your_locations_but_not_the_opponents_boost(self):
        """'one of your characters or locations': boosting your location triggers it; the opponent boosting
        their own character does not ('Whenever you put')."""
        house = "Scrooge's Counting House - Ebenezer's Office"   # location with Boost 2
        s = self.scenario(boards=[[self.at(self.DIARY), self.at(house)], []], ink=(3, 0))
        s = self.take(s, kind='boost')
        self.assertEqual(len(s.bag), 1)
        s = self.scenario(boards=[[self.at(self.DIARY)], [self.at(self.RALPH)]], ink=(2, 2), active=1)
        s = self.take(s, kind='boost')
        self.assertEqual((s.bag, s.pending), ([], []))

    # ---- What Else Can I Do? -------------------------------------------------------------------------
    def test_what_else_can_i_do_played_with_ink_puts_one_card_in_hand_one_in_inkwell_exerted_and_no_ward(self):
        """'Look at the top 2 cards of your deck. Put one into your hand and the other into your inkwell
        facedown and exerted.' Paid with ink, no character sang it, so the Ward sentence does nothing."""
        song = 'What Else Can I Do?'
        s = self.scenario(hands=[[song], []], boards=[[self.at(self.ABUELITA)], []],
                          decks=[[self.CALLAGHAN, self.WOODY_1, self.BUZZ], [self.GEESE]], ink=(5, 0))
        s = self.take(self.play(s, song), kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.actions(s)), [0, 1])
        s = self.settle(self.take(s, kind='vm_reveal_take', index=1))          # Woody to hand
        p = s.players[0]
        self.assertEqual(self.labels(p.hand), [self.WOODY_1])
        self.assertEqual((len(p.inkwell), p.ready_ink), (6, 0))                # Callaghan in, exerted
        self.assertEqual(self.labels(p.deck), [self.BUZZ])
        self.assertEqual(self.kw(s, 0, self.ABUELITA), {})

    def test_what_else_can_i_do_sung_gives_your_characters_in_play_ward_until_the_start_of_your_next_turn(self):
        """Sung by a cost-5 character: 'your characters gain Ward until the start of your next turn' (6.1.13.3).
        An applied effect (6.4.2.2): a character played afterwards doesn't gain it. Opponents can't choose
        them (8.15.1) but can still challenge them."""
        song = 'What Else Can I Do?'
        s = self.scenario(hands=[[song, self.GEESE], [self.CANNONS]],
                          boards=[[self.at(self.CALLAGHAN), self.at(self.ABUELITA)], [self.at(self.GEESE)]],
                          decks=[[self.CALLAGHAN, self.WOODY_1, self.BUZZ, self.GEESE, self.GEESE], [self.GEESE] * 3],
                          ink=(2, 2))
        self.assertEqual([a['source'] for a in self.actions(s, 'sing')], [self.uid(s, 0, self.CALLAGHAN)])  # Abuelita costs 3
        s = self.settle(self.take(s, kind='sing'))
        self.assertEqual(self.kw(s, 0, self.CALLAGHAN), {'Ward': 1})
        self.assertEqual(self.kw(s, 0, self.ABUELITA), {'Ward': 1})
        self.assertEqual(self.kw(s, 1, self.GEESE), {})
        s = self.settle(self.play(s, self.GEESE))
        new_geese = next(b for b in s.players[0].board if self.label(b.card) == self.GEESE)
        self.assertEqual(self.e.keywords(s, new_geese), {})
        s = self.end_turn(s)
        s = self.play(s, self.CANNONS)
        self.assertEqual({t for _, t in self.target_labels(s, 'resolve_action')}, {self.GEESE})
        s = self.settle(self.take(s, kind='resolve_action', target=new_geese.uid))
        self.assertTrue(self.has(s, kind='challenge', target=self.uid(s, 0, self.CALLAGHAN)))
        s = self.end_turn(s)
        self.assertEqual((s.active, self.kw(s, 0, self.ABUELITA)), (0, {}))

    # ---- When You Need Help, Just Call -----------------------------------------------------------------
    def test_when_you_need_help_may_play_a_character_cost_4_or_less_free_if_an_opponent_has_more_characters(self):
        """'If an opponent has more characters in play than you, you may play a character with cost 4 or
        less for free.' Koslov (cost 4) qualifies; Callaghan (cost 5) and an item don't. Free: no ink (6.1.7)."""
        song = 'When You Need Help, Just Call'
        s = self.scenario(hands=[[song, self.KOSLOV, self.CALLAGHAN, self.DIARY], []],
                          boards=[[self.at(self.ABUELITA)], [self.at(self.GEESE), self.at(self.WOODY_1)]], ink=(1, 0))
        s = self.take(s, kind='sing')
        self.assertTrue(self.can_skip(s))                                       # the 'may'
        declined = self.settle(self.skip(s))
        self.assertEqual(self.board_labels(declined, 0), [self.ABUELITA])
        s = self.take(s, kind='resolve_action', target=None)
        self.assertEqual(self.option_labels(s, 'vm_play_free'), [self.KOSLOV])
        s = self.settle(self.take(s, kind='vm_play_free'))
        self.assertEqual(self.board_labels(s, 0), [self.ABUELITA, self.KOSLOV])
        self.assertEqual(s.players[0].ready_ink, 1)

    def test_when_you_need_help_does_nothing_when_character_counts_are_equal(self):
        """6.1.16.2: 'more' is false at 2 against 2 (the exerted singer still counts)."""
        song = 'When You Need Help, Just Call'
        s = self.scenario(hands=[[song, self.KOSLOV], []],
                          boards=[[self.at(self.ABUELITA), self.at(self.WOODY_1)], [self.at(self.GEESE), self.at(self.WOODY_1)]])
        s = self.settle(self.take(self.take(s, kind='sing'), kind='resolve_action', target=None))
        self.assertEqual(self.labels(s.players[0].hand), [self.KOSLOV])
        self.assertEqual(len(s.players[0].board), 2)

    # ---- White Agony Plains - Golden Lagoon ----------------------------------------------------------
    def test_white_agony_plains_pure_liquid_gold_gets_1_lore_for_each_character_here(self):
        """PURE LIQUID GOLD: 'This location gets +1 lore for each character here' (6.1.8, static: counted
        continuously). Printed lore 0; the location's lore is gained at the start of your turn."""
        s = self.scenario(boards=[[self.at(self.LAGOON), self.at(self.GEESE), self.at(self.WOODY_1)],
                                  [self.at(self.LAGOON), self.at(self.ABUELITA)]], ink=(2, 0))
        here = self.uid(s, 0, self.LAGOON)
        self.assertEqual(self.stat(s, 0, self.LAGOON, 'lore'), 0)
        s = self.take(s, kind='move', source=self.uid(s, 0, self.GEESE), target=here)
        self.assertEqual(self.stat(s, 0, self.LAGOON, 'lore'), 1)
        s = self.take(s, kind='move', source=self.uid(s, 0, self.WOODY_1), target=here)
        self.assertEqual(self.stat(s, 0, self.LAGOON, 'lore'), 2)
        self.assertEqual(self.stat(s, 1, self.LAGOON, 'lore'), 0)
        s = self.end_turn(self.end_turn(s))
        self.assertEqual((s.active, s.players[0].lore), (0, 2))

    # ---- White Rabbit - Late Again ---------------------------------------------------------------------
    def test_white_rabbit_underdog_costs_1_less_only_on_the_second_players_first_turn(self):
        """UNDERDOG: 'If this is your first turn and you're not the first player, you pay 1 ink less.' Turn 2
        is the second player's first turn; turn 1 (first player) and turn 4 (second player's 2nd) pay 2."""
        rabbit = 'White Rabbit - Late Again'
        for turn, active, playable in ((2, 1, True), (1, 0, False), (4, 1, False), (3, 0, False)):
            with self.subTest(turn=turn, active=active):
                s = self.scenario(hands=[[rabbit], [rabbit]], ink=(1, 1))
                s.turn, s.active, s.starting_player = turn, active, 0
                self.assertEqual(bool(self.plays(s, rabbit)), playable)
                if playable:
                    s = self.play(s, rabbit)
                    self.assertEqual((s.players[1].ready_ink, self.board_labels(s, 1)), (0, [rabbit]))

    # ---- White Rabbit's Pocket Watch ---------------------------------------------------------------------
    def test_white_rabbits_pocket_watch_im_late_gives_chosen_character_rush_this_turn(self):
        """I'M LATE! 'exert, 1 ink - Chosen character gains Rush this turn.' Usable the turn the item is played
        (6.3.1.2); a just-played character with Rush can challenge (8.9.1); not an opposing Ward character."""
        s = self.scenario(hands=[[self.WATCH, self.GEESE], []], boards=[[], [self.exerted(self.ABUELITA), self.at(self.PRINCE_ALI)]],
                          ink=(6, 0))
        s = self.settle(self.play(s, self.WATCH))
        s = self.settle(self.play(s, self.GEESE))
        self.assertEqual(self.actions(s, 'challenge'), [])
        s = self.take(s, kind='activate')
        self.assertEqual(self.target_labels(s, 'resolve_action'), [(0, self.GEESE), (1, self.ABUELITA)])
        s = self.take(s, kind='resolve_action', target=self.uid(s, 0, self.GEESE))
        self.assertTrue(self.has(s, kind='challenge', source=self.uid(s, 0, self.GEESE)))
        self.assertEqual((s.players[0].ready_ink, self.board(s, 0, self.WATCH).ready), (0, False))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, self.GEESE), {})

    def test_white_rabbits_pocket_watch_cannot_be_activated_without_1_ready_ink(self):
        """1.5.3 / 4.4.3.4: the 1 ink must be paid in full."""
        s = self.scenario(boards=[[self.at(self.WATCH)], [self.at(self.ABUELITA)]], ink=(0, 0))
        self.assertEqual(self.actions(s, 'activate'), [])


# =====================================================================================================
class WidowTweedToWindstorm(AuditBase):

    # ---- Widow Tweed - Kindly Soul -----------------------------------------------------------------
    TWEED = 'Widow Tweed - Kindly Soul'

    def test_widow_tweed_ive_got_you_returns_a_character_card_and_may_play_that_tod_free(self):
        """I'VE GOT YOU: 'return a character card from your discard to your hand. If that character is named
        Tod, you may play him for free.' The return is mandatory and character-only; 'that character' (6.1.11)
        is the returned card, not another Tod already in hand."""
        s = self.scenario(hands=[[self.TWEED, 'Tod - All Alone'], []],
                          discards=[['Tod - Nimble Fox', self.ABUELITA, self.CANNONS], []], ink=(6, 0))
        s = self.take(self.play(s, self.TWEED), kind='resolve')
        self.assertEqual(self.option_labels(s, 'vm_recover', zone='discard'), [self.ABUELITA, 'Tod - Nimble Fox'])
        self.assertFalse(self.can_skip(s))
        s = self.take(s, kind='vm_recover', index=0)
        declined = self.settle(self.take(s, kind='vm_optional', accept=False))
        self.assertEqual(sorted(self.labels(declined.players[0].hand)), ['Tod - All Alone', 'Tod - Nimble Fox'])
        s = self.take(s, kind='vm_optional', accept=True)
        self.assertEqual(self.option_labels(s, 'vm_playrule'), ['Tod - Nimble Fox'])
        s = self.settle(s)
        self.assertEqual(self.board_labels(s, 0), [self.TWEED, 'Tod - Nimble Fox'])
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].ready_ink), (['Tod - All Alone'], 0))

    def test_widow_tweed_ive_got_you_plays_nothing_for_a_non_tod_and_counts_tod_and_copper_as_tod(self):
        """A returned non-Tod is not played, and the Tod in hand is not played either. Tod & Copper is
        named Tod (5.2.6.1), so he may be played free."""
        s = self.scenario(hands=[[self.TWEED, 'Tod - All Alone'], []], discards=[[self.ABUELITA], []], ink=(6, 0))
        s = self.take(self.play(s, self.TWEED), kind='resolve')
        s = self.settle(self.take(s, kind='vm_recover', index=0), pick=lambda o: o[-1])   # accept every 'may'
        self.assertEqual(self.board_labels(s, 0), [self.TWEED])
        self.assertEqual(sorted(self.labels(s.players[0].hand)), [self.ABUELITA, 'Tod - All Alone'])
        s = self.scenario(hands=[[self.TWEED], []], discards=[['Tod & Copper - Best of Friends'], []], ink=(6, 0))
        s = self.take(self.play(s, self.TWEED), kind='resolve')
        s = self.take(self.take(s, kind='vm_recover', index=0), kind='vm_optional', accept=True)
        s = self.settle(s)
        self.assertEqual(self.board_labels(s, 0), [self.TWEED, 'Tod & Copper - Best of Friends'])

    def test_widow_tweed_ive_got_you_does_nothing_without_a_character_card_in_discard(self):
        s = self.scenario(hands=[[self.TWEED], []], discards=[[self.CANNONS], []], ink=(6, 0))
        s = self.settle(self.play(s, self.TWEED))
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], [self.CANNONS]))

    # ---- Wildcat - Mechanic --------------------------------------------------------------------------
    def test_wildcat_mechanic_disassemble_exerts_a_dry_wildcat_to_banish_chosen_item(self):
        """DISASSEMBLE 'exert - Banish chosen item.' Any item, yours or opposing; only while dry (6.3.1.1)."""
        wildcat = 'Wildcat - Mechanic'
        s = self.scenario(boards=[[{'card': self.c(wildcat), 'dry': False}], [self.at(self.WATCH)]])
        self.assertEqual(self.actions(s, 'activate'), [])
        s = self.scenario(boards=[[self.at(wildcat), self.at(self.DIARY)], [self.at(self.WATCH)]])
        s = self.take(s, kind='activate')
        self.assertEqual(self.target_labels(s, 'resolve_action'), [(0, self.DIARY), (1, self.WATCH)])
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 1, self.WATCH)))
        self.assertEqual((self.labels(s.players[1].discard), self.board(s, 0, wildcat).ready), ([self.WATCH], False))
        self.assertEqual(self.board_labels(s, 0), [wildcat, self.DIARY])

    # ---- Wildcat - Unconventional Mechanic ------------------------------------------------------------
    def test_wildcat_unconventional_mechanic_well_thats_broken_may_banish_chosen_item(self):
        """WELL, THAT'S BROKEN: 'When you play this character, you may banish chosen item.'"""
        wildcat = 'Wildcat - Unconventional Mechanic'
        s = self.scenario(hands=[[wildcat], []], boards=[[self.at(self.DIARY)], [self.at(self.WATCH)]], ink=(3, 0))
        s = self.play(s, wildcat)
        self.assertEqual(self.target_labels(s, 'resolve'), [(0, self.DIARY), (1, self.WATCH)])
        self.assertTrue(self.can_skip(s))
        declined = self.settle(self.skip(s))
        self.assertEqual(self.board_labels(declined, 1), [self.WATCH])
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 1, self.WATCH)))
        self.assertEqual(self.labels(s.players[1].discard), [self.WATCH])

    # ---- Will o' the Wisp - Forest Spirit ------------------------------------------------------------
    WISP = "Will o' the Wisp - Forest Spirit"

    def test_will_o_the_wisp_come_on_out_may_return_to_hand_when_banished_in_a_challenge(self):
        """COME ON OUT: 'When this character is banished in a challenge, you may return this card to your
        hand.' As the defender on the opponent's turn the ability is still his player's (6.1.4)."""
        s = self.scenario(boards=[[self.exerted(self.WISP)], [self.at(self.CALLAGHAN)]], active=1)
        s = self.take(s, kind='challenge')
        self.assertEqual((self.labels(s.players[0].discard), [e['controller'] for e in s.bag]), ([self.WISP], [0]))
        self.assertTrue(self.can_skip(s))
        declined = self.settle(self.skip(s))
        self.assertEqual(self.labels(declined.players[0].discard), [self.WISP])
        s = self.settle(self.take(s, kind='resolve', target=None))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].discard), ([self.WISP], []))

    def test_will_o_the_wisp_come_on_out_also_works_as_the_attacker_but_not_outside_a_challenge(self):
        s = self.scenario(boards=[[self.at(self.WISP)], [self.exerted(self.CALLAGHAN)]])
        s = self.settle(self.take(self.take(s, kind='challenge'), kind='resolve', target=None))
        self.assertEqual(self.labels(s.players[0].hand), [self.WISP])
        s = self.scenario(hands=[[], [self.CANNONS]], boards=[[self.at(self.WISP, damage=1)], []], ink=(0, 1), active=1)
        s = self.settle(self.play(s, self.CANNONS))
        self.assertEqual((self.labels(s.players[0].discard), s.players[0].hand), ([self.WISP], []))

    # ---- Willie the Giant - Created by the Vine -------------------------------------------------------
    WILLIE = 'Willie the Giant - Created by the Vine'
    JUNGLE = 'Woody - Jungle Guide'                              # Floodborn

    def test_willie_created_by_the_vine_defend_the_stalk_gives_your_floodborn_resist_1(self):
        """DEFEND THE STALK: 'Your Floodborn characters gain Resist +1.' Willie is Floodborn himself; not your
        Storyborn, not opposing Floodborn. Dealt damage is reduced (8.8.1); put damage counters are not (8.8.3)."""
        s = self.scenario(boards=[[self.at(self.WILLIE), self.at(self.JUNGLE), self.at(self.ABUELITA)], [self.at(self.JUNGLE)]])
        self.assertEqual(self.kw(s, 0, self.WILLIE), {'Resist': 1})
        self.assertEqual(self.kw(s, 0, self.JUNGLE), {'Shift': 3, 'Resist': 1})
        self.assertEqual(self.kw(s, 0, self.ABUELITA), {})
        self.assertEqual(self.kw(s, 1, self.JUNGLE), {'Shift': 3})
        mms = 'Malicious, Mean, and Scary'                        # 'Put 1 damage counter on each opposing character.'
        s = self.scenario(hands=[[], [mms, self.CANNONS]],
                          boards=[[self.at(self.WILLIE), self.at(self.JUNGLE), self.at(self.ABUELITA)], []], ink=(0, 6), active=1)
        s = self.settle(self.play(s, mms))
        self.assertEqual([b.damage for b in s.players[0].board], [1, 1, 1])
        s = self.play(s, self.CANNONS)
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, self.JUNGLE)))
        self.assertEqual(self.board(s, 0, self.JUNGLE).damage, 2)          # 1 put + (2 - 1) dealt

    # ---- Willie the Giant - Ghost of Christmas Present ------------------------------------------------
    def test_willie_ghost_food_of_generosity_cannot_quest_or_challenge_until_a_card_is_put_under_him_this_turn(self):
        """THE FOOD OF GENEROSITY: 'This character can't quest or challenge unless you put a card under him
        this turn' (6.1.16.1). Boost 3 (8.4.1) lifts it for this turn only; 2 ink can't pay Boost 3."""
        ghost = 'Willie the Giant - Ghost of Christmas Present'
        s = self.scenario(boards=[[self.at(ghost)], [self.exerted(self.GEESE)]], ink=(2, 0))
        self.assertEqual(self.actions(s), [{'kind': 'end'}])
        s = self.scenario(boards=[[self.at(ghost)], [self.exerted(self.GEESE)]], ink=(3, 0))
        self.assertEqual({a['kind'] for a in self.actions(s)}, {'boost', 'end'})
        s = self.take(s, kind='boost')
        self.assertTrue(self.has(s, kind='quest'))
        self.assertTrue(self.has(s, kind='challenge'))
        s = self.end_turn(self.end_turn(s))
        self.assertFalse(self.has(s, kind='quest'))
        self.assertFalse(self.has(s, kind='challenge'))

    # ---- Wind-Up Frog - Sid's Toy ---------------------------------------------------------------------
    FROG = "Wind-Up Frog - Sid's Toy"

    def test_wind_up_frog_added_traction_costs_2_less_after_one_of_your_toys_was_banished_this_turn(self):
        """ADDED TRACTION: 'If one of your Toy characters was banished this turn, you pay 2 ink less.'"""
        s = self.scenario(hands=[[self.FROG], []], boards=[[self.at(self.WOODY_1)], [self.exerted(self.CALLAGHAN)]])
        self.assertEqual(self.plays(s, self.FROG), [])
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(self.labels(s.players[0].discard), [self.WOODY_1])
        s = self.play(s, self.FROG)
        self.assertEqual(self.board_labels(s, 0), [self.FROG])

    def test_wind_up_frog_added_traction_ignores_opposing_toys_your_non_toys_and_earlier_turns(self):
        cases = (
            ('opposing Toy', [[self.at(self.CALLAGHAN)], [self.exerted(self.WOODY_1)]], 0),
            ('your non-Toy', [[self.at(self.GEESE)], [self.exerted(self.CALLAGHAN)]], 0),
        )
        for name, boards, _ in cases:
            with self.subTest(case=name):
                s = self.scenario(hands=[[self.FROG], []], boards=boards)
                s = self.settle(self.take(s, kind='challenge'))
                self.assertEqual(self.plays(s, self.FROG), [])
        # Your Toy banished during the opponent's turn: no discount on your next turn.
        s = self.scenario(hands=[[self.FROG], []], boards=[[self.exerted(self.WOODY_1)], [self.at(self.CALLAGHAN)]],
                          ink=(0, 0), active=1)
        s = self.end_turn(self.settle(self.take(s, kind='challenge')))
        self.assertEqual((s.active, self.labels(s.players[0].discard)), (0, [self.WOODY_1]))
        self.assertEqual(self.plays(s, self.FROG), [])

    # ---- Windstorm -----------------------------------------------------------------------------------
    def test_windstorm_deals_1_to_each_opposing_character_and_location_then_2_more_to_evasive_ones(self):
        """'Deal 1 damage to each opposing character and location. Then, deal 2 damage to each opposing
        character with Evasive ...' Not chosen, so Ward doesn't stop it (8.15.2); yours are untouched."""
        rabbit, mechanic = 'White Rabbit - Late Again', 'Wildcat - Mechanic'       # Evasive 2/2 and 2/3
        s = self.scenario(hands=[['Windstorm'], []],
                          boards=[[self.at(self.ABUELITA), self.at(rabbit)],
                                  [self.at(self.CALLAGHAN), self.at(rabbit), self.at(mechanic), self.at(self.LAGOON),
                                   self.at(self.PRINCE_ALI)]], ink=(4, 0))
        s = self.settle(self.play(s, 'Windstorm'))
        self.assertEqual([b.damage for b in s.players[0].board], [0, 0])
        self.assertEqual({self.label(b.card): b.damage for b in s.players[1].board},
                         {self.CALLAGHAN: 1, self.LAGOON: 1, self.PRINCE_ALI: 1})
        self.assertEqual(sorted(self.labels(s.players[1].discard)), [rabbit, mechanic])   # 3 damage each

    def test_windstorm_resist_reduces_each_of_its_two_damage_sentences(self):
        """6.1.2: each sentence is a separate effect, so Resist +1 (from Willie, 8.8.1) reduces both. Willie
        takes 0; Tod - Knows All the Tricks (Floodborn, Evasive) takes 0 + 1; a Storyborn takes 1."""
        tod = 'Tod - Knows All the Tricks'
        s = self.scenario(hands=[['Windstorm'], []],
                          boards=[[], [self.at(self.WILLIE), self.at(tod), self.at(self.ABUELITA)]], ink=(4, 0))
        s = self.settle(self.play(s, 'Windstorm'))
        self.assertEqual({self.label(b.card): b.damage for b in s.players[1].board},
                         {self.WILLIE: 0, tod: 1, self.ABUELITA: 1})


# =====================================================================================================
class WinnieThePoohCards(AuditBase):

    # ---- Winnie the Pooh & Piglet - Hunny Mages ----------------------------------------------------
    MAGES = 'Winnie the Pooh & Piglet - Hunny Mages'

    def test_hunny_mages_magical_mix_gets_1_lore_for_each_ink_type_of_your_characters(self):
        """MAGICAL MIX: '+1 lore for each different ink type of characters you have in play.' Printed lore 0;
        the Mages are Amethyst and Sapphire themselves; a dual-ink character adds both its inks; items,
        locations and opposing characters don't count."""
        cases = (
            ([], [], 2),
            (['Winnie the Pooh - Hunny Wizard'], [], 2),                                      # Amethyst again
            ([self.TRUE_FRIEND], [], 3),                                                      # + Amber
            ([self.TRUE_FRIEND, 'Woody & Buzz Lightyear - Best Buddies'], [], 4),             # + Emerald
            ([self.DIARY, self.LAGOON], [self.CALLAGHAN], 2),                                 # item, location, opposing
        )
        for mine, theirs, lore in cases:
            with self.subTest(mine=mine, theirs=theirs):
                s = self.scenario(boards=[[self.at(self.MAGES)] + [self.at(x) for x in mine], [self.at(x) for x in theirs]])
                self.assertEqual(self.stat(s, 0, self.MAGES, 'lore'), lore)

    # ---- Winnie the Pooh - Having a Think --------------------------------------------------------
    def test_having_a_think_hunny_pot_may_put_any_card_from_hand_into_your_inkwell_ready(self):
        """HUNNY POT: 'Whenever this character quests, you may put a card from your hand into your inkwell
        facedown.' No inkwell symbol needed (7.5.6), it enters ready (7.5.2) and it isn't the turn's ink
        action (4.2.3.2)."""
        pooh = 'Winnie the Pooh - Having a Think'
        tweed = 'Widow Tweed - Kindly Soul'                                       # not inkable
        s = self.scenario(hands=[[tweed, self.GEESE], []], boards=[[self.at(pooh)], []], ink=(1, 0))
        s = self.take(s, kind='quest')
        self.assertTrue(self.can_skip(s))
        s = self.take(s, kind='resolve', target=None)
        self.assertEqual(self.option_labels(s, 'vm_zone_card'), [self.GEESE, tweed])
        s = self.settle(self.take(s, kind='vm_zone_card', index=0))
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, self.labels(p.hand), p.lore), (2, 2, [self.GEESE], 2))
        self.assertTrue(self.has(s, kind='ink'))

    # ---- Winnie the Pooh - Hungry Bear ----------------------------------------------------------
    def test_hungry_bear_looking_for_a_morsel_may_return_an_item_card_from_your_discard(self):
        """LOOKING FOR A MORSEL: 'you may return an item card from your discard to your hand.' Items only,
        your own discard only."""
        bear = 'Winnie the Pooh - Hungry Bear'
        s = self.scenario(hands=[[bear], []], discards=[[self.DIARY, self.ABUELITA, self.CANNONS, 'Broken Pod'], [self.WATCH]],
                          ink=(4, 0))
        s = self.play(s, bear)
        self.assertTrue(self.can_skip(s))
        s = self.take(s, kind='resolve', target=None)
        self.assertEqual(self.option_labels(s, 'vm_recover', zone='discard'), ['Broken Pod', self.DIARY])
        s = self.settle(self.take(s, kind='vm_recover', index=0))
        self.assertEqual(self.labels(s.players[0].hand), [self.DIARY])
        self.assertEqual(self.labels(s.players[1].discard), [self.WATCH])

    # ---- Winnie the Pooh - Hunny Archmage --------------------------------------------------------
    def test_hunny_archmage_stick_together_needs_2_other_hunny_characters_of_yours(self):
        """STICK TOGETHER: 'While you have 2 or more other Hunny characters in play, this character gets
        +2 lore' (6.1.13.5, 6.1.6). Opposing Hunny characters don't count; two Archmages count each other."""
        mage, piglet = 'Winnie the Pooh - Hunny Archmage', 'Piglet - Hunny Mage Apprentice'
        s = self.scenario(boards=[[self.at(mage), self.at(piglet)], [self.at(piglet), self.at(self.MAGES)]])
        self.assertEqual(self.stat(s, 0, mage, 'lore'), 1)
        s = self.scenario(boards=[[self.at(mage), self.at(piglet), self.at(self.MAGES)], []])
        self.assertEqual(self.stat(s, 0, mage, 'lore'), 3)
        s = self.scenario(boards=[[self.at(mage), self.at(mage), self.at(piglet)], []])
        self.assertEqual([self.e.stat(b, 'lore', s) for b in s.players[0].board], [3, 3, 1])


# =====================================================================================================
class WinterspellToWithAFewGoodFriends(AuditBase):

    # ---- Winterspell ----------------------------------------------------------------------------------
    def test_winterspell_chosen_location_of_yours_cant_be_challenged_until_your_next_turn_and_draws(self):
        """'Chosen location of yours can't be challenged until the start of your next turn. Draw a card.'"""
        cove = 'Hidden Cove - Tranquil Haven'
        s = self.scenario(hands=[['Winterspell'], []], boards=[[self.at(self.LAGOON), self.at(cove)],
                                                              [self.at(self.LAGOON), self.at(self.CALLAGHAN)]], ink=(1, 0))
        s = self.play(s, 'Winterspell')
        self.assertEqual(self.target_labels(s, 'resolve_action'), [(0, cove), (0, self.LAGOON)])
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, self.LAGOON)))
        self.assertEqual(self.labels(s.players[0].hand), [self.GEESE])
        lagoon, cove_uid = self.uid(s, 0, self.LAGOON), self.uid(s, 0, cove)
        s = self.end_turn(s)
        self.assertEqual([a['target'] for a in self.actions(s, 'challenge')], [cove_uid])
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(sorted(a['target'] for a in self.actions(s, 'challenge')), sorted([lagoon, cove_uid]))

    def test_winterspell_still_draws_without_a_location_of_yours(self):
        """6.1.2: 'all effects resolve as much as possible' - no location to choose, the draw still happens."""
        s = self.scenario(hands=[['Winterspell'], []], boards=[[], [self.at(self.LAGOON)]], ink=(1, 0))
        s = self.settle(self.play(s, 'Winterspell'))
        self.assertEqual(self.labels(s.players[0].hand), [self.GEESE])

    # ---- Wipe Out! --------------------------------------------------------------------------------------
    def test_wipe_out_puts_chosen_bodyguard_character_or_item_into_its_players_inkwell_exerted(self):
        """'Put chosen character with Bodyguard or item into their player's inkwell facedown and exerted.'
        Yours or opposing; characters without Bodyguard can't be chosen."""
        jesse = "Woolter & Jesse - Bellwether's Henchmen"
        s = self.scenario(hands=[['Wipe Out!'], []],
                          boards=[[self.at(self.HERCULES), self.at(self.DIARY), self.at(self.GEESE)],
                                  [self.at(self.HERCULES), self.at(self.WATCH), self.at(self.ABUELITA), self.at(jesse)]],
                          ink=(2, 3))
        s = self.play(s, 'Wipe Out!')
        self.assertEqual(self.target_labels(s, 'resolve_action'),
                         sorted([(0, self.DIARY), (0, self.HERCULES), (1, self.HERCULES), (1, self.WATCH), (1, jesse)]))
        opp = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 1, self.HERCULES)))
        self.assertEqual((len(opp.players[1].inkwell), opp.players[1].ready_ink), (4, 3))
        self.assertNotIn(self.HERCULES, self.board_labels(opp, 1))
        mine = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, self.DIARY)))
        self.assertEqual((len(mine.players[0].inkwell), mine.players[0].ready_ink), (3, 0))

    def test_wipe_out_cannot_choose_an_opposing_bodyguard_with_ward(self):
        """8.15.1. The opponent's Hercules gained Ward from their sung What Else Can I Do?."""
        s = self.scenario(hands=[['Wipe Out!'], ['What Else Can I Do?']],
                          boards=[[], [self.at(self.HERCULES), self.at(self.CALLAGHAN)]], ink=(2, 0), active=1)
        s = self.settle(self.take(s, kind='sing'))
        self.assertEqual(self.kw(s, 1, self.HERCULES), {'Bodyguard': 1, 'Ward': 1})
        s = self.end_turn(s)
        s = self.play(s, 'Wipe Out!')
        self.assertEqual(self.target_labels(s, 'resolve_action'), [])
        s = self.settle(s)
        self.assertIn(self.HERCULES, self.board_labels(s, 1))

    # ---- Wisdom of the Willow ---------------------------------------------------------------------------
    def test_wisdom_of_the_willow_each_of_your_quests_this_turn_may_draw_a_card(self):
        """'For the rest of this turn, whenever one of your characters quests, you may draw a card.' A
        floating triggered ability (6.2.7.1): each quest, 'may', ends with the turn; opponents' quests don't."""
        s = self.scenario(hands=[['Wisdom of the Willow'], []], boards=[[self.at(self.ABUELITA), self.at(self.WOODY_1)],
                                                                      [self.at(self.ABUELITA)]], ink=(4, 0))
        s = self.settle(self.play(s, 'Wisdom of the Willow'))
        s = self.take(s, kind='quest', source=self.uid(s, 0, self.ABUELITA))
        self.assertTrue(self.can_skip(s))
        s = self.take(s, kind='resolve', target=None)
        self.assertEqual(len(s.players[0].hand), 1)
        s = self.settle(self.skip(self.take(s, kind='quest', source=self.uid(s, 0, self.WOODY_1))))
        self.assertEqual(len(s.players[0].hand), 1)
        s = self.end_turn(s)
        s = self.take(s, kind='quest')
        self.assertEqual(s.bag, [])
        s = self.end_turn(self.settle(s))
        s = self.take(s, kind='quest', source=self.uid(s, 0, self.ABUELITA))
        self.assertEqual(s.bag, [])

    # ---- Witches of Morva - Orddu, Orwen, and Orgoch ------------------------------------------------------
    def test_witches_of_morva_quite_a_bargain_returns_another_character_of_yours_for_1_lore(self):
        """QUITE A BARGAIN: 'you may return another chosen character of yours to your hand. If you do, gain
        1 lore.' Not herself (6.1.6), not opposing; declining or having no other character gives no lore
        (6.1.5.1)."""
        witches = 'Witches of Morva - Orddu, Orwen, and Orgoch'
        s = self.scenario(hands=[[witches], []], boards=[[self.at(self.ABUELITA)], [self.at(self.GEESE)]], ink=(5, 0))
        s = self.play(s, witches)
        self.assertEqual(self.target_labels(s, 'resolve'), [(0, self.ABUELITA)])
        declined = self.settle(self.skip(s))
        self.assertEqual((declined.players[0].lore, self.board_labels(declined, 0)), (0, [self.ABUELITA, witches]))
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 0, self.ABUELITA)))
        self.assertEqual((s.players[0].lore, self.labels(s.players[0].hand)), (1, [self.ABUELITA]))
        s = self.scenario(hands=[[witches], []], boards=[[], [self.at(self.GEESE)]], ink=(5, 0))
        s = self.settle(self.play(s, witches))
        self.assertEqual((s.players[0].lore, self.board_labels(s, 1)), (0, [self.GEESE]))

    # ---- With a Few Good Friends ------------------------------------------------------------------------
    def test_with_a_few_good_friends_chosen_player_draws_a_card_for_each_ink_type_of_your_characters(self):
        """Sing Together 6 (8.12) with Abuelita (3) + Koslov (4). 'Chosen player draws a card for each
        different ink type of characters you have in play': Amber, Steel, Sapphire = 3 (6.1.8). Either player
        can be chosen; opposing characters' inks don't count."""
        song = 'With a Few Good Friends'
        s = self.scenario(hands=[[song], []], boards=[[self.at(self.ABUELITA), self.at(self.KOSLOV), self.at(self.GEESE)],
                                                     [self.at(self.CALLAGHAN)]])
        s = self.take(s, kind='begin_singing')
        s = self.take(s, kind='choose_singer', source=self.uid(s, 0, self.ABUELITA))
        self.assertFalse(self.has(s, kind='finish_singing'))                     # 3 < 6
        s = self.take(s, kind='choose_singer', source=self.uid(s, 0, self.KOSLOV))
        s = self.take(self.take(s, kind='finish_singing'), kind='resolve_action')
        self.assertEqual(sorted(a['player'] for a in self.actions(s, 'vm_player_draw')), [0, 1])
        me = self.settle(self.take(s, kind='vm_player_draw', player=0))
        self.assertEqual((len(me.players[0].hand), len(me.players[1].hand)), (3, 0))
        them = self.settle(self.take(s, kind='vm_player_draw', player=1))
        self.assertEqual((len(them.players[0].hand), len(them.players[1].hand)), (0, 3))


# =====================================================================================================
class WoodyToWreckItRalph(AuditBase):

    # ---- Woody & Buzz Lightyear - Best Buddies ------------------------------------------------------------
    BUDDIES = 'Woody & Buzz Lightyear - Best Buddies'

    def test_best_buddies_to_infinity_draws_until_your_hand_matches_a_bigger_opposing_hand(self):
        """TO INFINITY...: 'if chosen opponent has more cards in their hand than you, draw cards until you
        have the same number' (6.1.8.1, counted on resolution). Nothing when the opponent has fewer or equal."""
        for mine, theirs, after in ((1, 5, 5), (3, 2, 3), (2, 2, 2)):
            with self.subTest(mine=mine, theirs=theirs):
                s = self.scenario(hands=[[self.BUDDIES] + [self.GEESE] * mine, [self.GEESE] * theirs],
                                  decks=[[self.ABUELITA] * 8, [self.GEESE] * 3], ink=(7, 0))
                s = self.settle(self.play(s, self.BUDDIES))
                self.assertEqual(len(s.players[0].hand), after)

    def test_best_buddies_and_beyond_may_play_any_card_with_cost_2_or_less_free_when_questing(self):
        """...AND BEYOND!: 'Whenever this character quests, you may play a card with cost 2 or less for
        free.' Any card type: action, location, character, item; not cost 3 (6.1.7)."""
        hand = [self.CANNONS, self.LAGOON, self.GEESE, self.ABUELITA, self.DIARY, 'Broken Pod']
        s = self.scenario(hands=[hand, []], boards=[[self.at(self.BUDDIES)], [self.at(self.CALLAGHAN)]])
        s = self.take(s, kind='quest')
        self.assertTrue(self.can_skip(s))
        s = self.take(s, kind='resolve', target=None)
        self.assertEqual(self.option_labels(s, 'vm_play_free'),
                         sorted([self.CANNONS, self.LAGOON, self.GEESE, 'Broken Pod']))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_play_free' and self.hand_label(s, a) == self.LAGOON))
        self.assertEqual((self.board_labels(s, 0), s.players[0].lore), ([self.BUDDIES, self.LAGOON], 3))

    # ---- Woody - Helping a Friend ---------------------------------------------------------------------
    HELPING = 'Woody - Helping a Friend'

    def test_helping_a_friend_hang_on_chooses_one_mode_without_another_toy(self):
        """HANG ON!: 'choose one of the following' (no other Toy of yours; an opposing Toy doesn't count):
        return a character card with cost 2 or less from discard, or play a character with cost 2 or less
        free from hand. Each mode is a 'may'."""
        s = self.scenario(hands=[[self.HELPING, self.GEESE, self.ABUELITA], []], boards=[[self.at(self.ABUELITA)], [self.at(self.BUZZ)]],
                          discards=[[self.BIG_NOSE, self.CALLAGHAN], []], ink=(4, 0))
        s = self.take(self.play(s, self.HELPING), kind='resolve')
        self.assertEqual(self.actions(s), [{'kind': 'vm_branch', 'index': 0}, {'kind': 'vm_branch', 'index': 1}])
        back = self.take(self.take(s, kind='vm_branch', index=0), kind='vm_optional', accept=True)
        self.assertEqual(self.option_labels(back, 'vm_recover', zone='discard'), [self.BIG_NOSE])
        back = self.settle(self.take(back, kind='vm_recover'))
        self.assertIn(self.BIG_NOSE, self.labels(back.players[0].hand))
        self.assertEqual(len(back.players[0].board), 2)
        free = self.take(self.take(s, kind='vm_branch', index=1), kind='vm_optional', accept=True)
        self.assertEqual(self.option_labels(free, 'vm_play_free'), [self.GEESE])
        free = self.settle(self.take(free, kind='vm_play_free'))
        self.assertEqual((self.board_labels(free, 0)[-1], free.players[0].ready_ink), (self.GEESE, 0))
        self.assertEqual(self.labels(free.players[0].discard), [self.BIG_NOSE, self.CALLAGHAN])

    def test_helping_a_friend_hang_on_does_both_in_order_with_another_toy(self):
        """'If you have another Toy character in play, choose both instead': return Big Nose (cost 1) from the
        discard, then play him free."""
        s = self.scenario(hands=[[self.HELPING], []], boards=[[self.at(self.BUZZ)], []], discards=[[self.BIG_NOSE], []],
                          ink=(4, 0))
        s = self.take(self.play(s, self.HELPING), kind='resolve')
        self.assertEqual(sorted(a['accept'] for a in self.actions(s)), [False, True])
        s = self.take(self.take(s, kind='vm_optional', accept=True), kind='vm_recover')
        s = self.take(s, kind='vm_optional', accept=True)
        self.assertEqual(self.option_labels(s, 'vm_play_free'), [self.BIG_NOSE])
        s = self.settle(self.take(s, kind='vm_play_free'))
        self.assertEqual(self.board_labels(s, 0), [self.BUZZ, self.HELPING, self.BIG_NOSE])

    # ---- Woody - Jungle Guide -------------------------------------------------------------------------
    JUNGLE = 'Woody - Jungle Guide'

    def test_jungle_guide_lets_get_movin_draws_then_may_play_a_character_cost_2_or_less_free(self):
        """LET'S GET MOVIN': 'Whenever this character quests, draw a card. Then, you may play a character
        with cost 2 or less for free.' The drawn card can be the one played (6.1.2 order)."""
        s = self.scenario(hands=[[self.ABUELITA], []], boards=[[self.at(self.JUNGLE)], []],
                          decks=[[self.BIG_NOSE, self.GEESE], [self.GEESE]])
        s = self.take(self.take(s, kind='quest'), kind='resolve')
        self.assertEqual(sorted(self.labels(s.players[0].hand)), [self.ABUELITA, self.BIG_NOSE])
        self.assertEqual(sorted(a['accept'] for a in self.actions(s)), [False, True])
        s = self.take(s, kind='vm_optional', accept=True)
        self.assertEqual(self.option_labels(s, 'vm_play_free'), [self.BIG_NOSE])
        s = self.settle(self.take(s, kind='vm_play_free'))
        self.assertEqual(self.board_labels(s, 0), [self.JUNGLE, self.BIG_NOSE])

    def test_jungle_guide_everyone_gather_round_gives_your_other_toys_plus_1_willpower(self):
        """EVERYONE GATHER 'ROUND: 'Your other Toy characters get +1 willpower.' Not Woody himself (6.1.6),
        not non-Toys, not opposing Toys."""
        s = self.scenario(boards=[[self.at(self.JUNGLE), self.at(self.BUZZ), self.at(self.GEESE)], [self.at(self.BUZZ)]])
        self.assertEqual(self.stat(s, 0, self.BUZZ, 'willpower'), 4)
        self.assertEqual(self.stat(s, 0, self.JUNGLE, 'willpower'), 5)
        self.assertEqual(self.stat(s, 0, self.GEESE, 'willpower'), 2)
        self.assertEqual(self.stat(s, 1, self.BUZZ, 'willpower'), 3)

    # ---- Woody - Leader of the Toys -------------------------------------------------------------------
    def test_leader_of_the_toys_lets_go_home_may_take_andys_room_and_puts_the_rest_on_the_bottom(self):
        """LET'S GO HOME: look at the top 4, 'You may reveal ... a location card named Andy's Room and put it
        into your hand. Put the rest on the bottom of your deck in any order.' Only the location half is
        pinned here. The program also refused Toy character cards, which the text allows, until lab 9de202a (known
        issue A19; rules_tests/test_port_a19.py pins it; see notes)."""
        leader, room = 'Woody - Leader of the Toys', "Andy's Room - Home Base"
        s = self.scenario(hands=[[leader], []], decks=[[room, self.LAGOON, self.ABUELITA, self.GEESE, self.KOSLOV], [self.GEESE]],
                          ink=(4, 0))
        s = self.take(self.play(s, leader), kind='resolve')
        self.assertIn({'kind': 'vm_look_finish'}, self.actions(s))                  # the 'may'
        self.assertEqual(self.option_labels(s, 'vm_look_take', zone='deck'), [room])  # not the other location
        s = self.settle(self.take(s, kind='vm_look_take'))
        self.assertEqual(self.labels(s.players[0].hand), [room])
        deck = self.labels(s.players[0].deck)
        self.assertEqual(deck[0], self.KOSLOV)
        self.assertEqual(sorted(deck[1:]), sorted([self.LAGOON, self.ABUELITA, self.GEESE]))

    # ---- Woody - Town Sheriff ---------------------------------------------------------------------------
    def test_town_sheriff_move_along_chosen_opposing_character_cant_challenge_and_must_quest(self):
        """MOVE ALONG: 'until the start of your next turn, chosen opposing character can't challenge and must
        quest if able' (the two abilities of Adventurous, 8.16.2-8.16.3). Opposing, non-Ward, mandatory."""
        sheriff = 'Woody - Town Sheriff'
        s = self.scenario(hands=[[sheriff], []],
                          boards=[[self.exerted(self.GEESE)], [self.at(self.ABUELITA), self.at(self.PRINCE_ALI), self.at(self.CALLAGHAN)]],
                          ink=(3, 0))
        s = self.play(s, sheriff)
        self.assertEqual(self.target_labels(s, 'resolve'), sorted([(1, self.ABUELITA), (1, self.CALLAGHAN)]))
        self.assertFalse(self.can_skip(s))
        s = self.end_turn(self.take(s, kind='resolve', target=self.uid(s, 1, self.ABUELITA)))
        abuelita = self.uid(s, 1, self.ABUELITA)
        self.assertFalse(self.has(s, kind='challenge', source=abuelita))
        self.assertTrue(self.has(s, kind='challenge', source=self.uid(s, 1, self.CALLAGHAN)))
        self.assertFalse(self.has(s, kind='end'))
        s = self.settle(self.take(s, kind='quest', source=abuelita))
        self.assertTrue(self.has(s, kind='end'))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1, self.ABUELITA), {})

    # ---- World's Greatest Criminal Mind ---------------------------------------------------------------------
    def test_worlds_greatest_criminal_mind_banishes_chosen_character_with_5_strength_or_more(self):
        """'Banish chosen character with 5 strength or more' (6.1.3.1 limiter): 5 qualifies, 4 doesn't; yours
        can be chosen; an opposing Ward character can't (8.15.1)."""
        song = "World's Greatest Criminal Mind"
        s = self.scenario(hands=[[song], []], boards=[[self.at(self.MORGANA), self.at(self.ABUELITA)],
                                                     [self.at(self.BAGHEERA), self.at(self.CALLAGHAN), self.at(self.WINIFRED)]],
                          ink=(3, 0))
        s = self.play(s, song)
        self.assertEqual(self.target_labels(s, 'resolve_action'), [(0, self.MORGANA), (1, self.CALLAGHAN)])
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 1, self.CALLAGHAN)))
        self.assertEqual(self.labels(s.players[1].discard), [self.CALLAGHAN])

    # ---- Wreck-It Ralph - Raging Wrecker ----------------------------------------------------------------
    def test_wreck_it_ralph_powered_up_gets_1_strength_for_each_card_under_him(self):
        """POWERED UP: '+1 strength for each card under him' (6.1.8, static: counted continuously)."""
        s = self.scenario(boards=[[self.at(self.RALPH)], []], ink=(1, 0))
        self.assertEqual(self.stat(s, 0, self.RALPH, 'strength'), 3)
        s = self.take(s, kind='boost')
        self.assertEqual(self.stat(s, 0, self.RALPH, 'strength'), 4)

    def test_wreck_it_ralph_whos_comin_with_me_banishes_all_characters_up_to_the_strength_he_had_in_play(self):
        """WHO'S COMIN' WITH ME?: 'When this character is banished, banish all characters with strength equal
        to or less than the strength he had in play.' He had 3 + 2 cards under = 5 (6.7.7 last known). Yours
        and opposing, Ward or not (not chosen, 8.15.2); 6 and 7 stay."""
        under = [{'card': self.c(self.GEESE), 'faceup': False}] * 2
        s = self.scenario(boards=[[self.exerted(self.RALPH, under=under), self.at(self.ABUELITA), self.at(self.KOSLOV),
                                   self.at(self.WINIFRED)],
                                  [self.at(self.CALLAGHAN), self.at(self.MORGANA), self.at(self.BAGHEERA)]], active=1)
        self.assertEqual(self.stat(s, 0, self.RALPH, 'strength'), 5)
        s = self.take(s, kind='challenge', source=self.uid(s, 1, self.CALLAGHAN))
        self.assertFalse(self.can_skip(s))
        s = self.settle(s)
        self.assertEqual(self.board_labels(s, 0), [self.WINIFRED])
        self.assertEqual(self.board_labels(s, 1), [self.CALLAGHAN])
        self.assertEqual(sorted(self.labels(s.players[1].discard)), [self.BAGHEERA, self.MORGANA])

    def test_wreck_it_ralph_whos_comin_with_me_sees_challenger_still_active_in_the_challenge(self):
        """4.6.7: 'while challenging' effects end only after the bag is empty. Elsa - Gloves Off (3, Challenger
        +3) banishes Ralph (3) and still has 6 while his ability resolves, so she stays; Abuelita (3) goes."""
        elsa = 'Elsa - Gloves Off'
        s = self.scenario(boards=[[self.exerted(self.RALPH), self.at(self.ABUELITA)], [self.at(elsa)]], active=1)
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 1, elsa)))
        self.assertEqual(self.board_labels(s, 1), [elsa])
        self.assertEqual(self.board(s, 1, elsa).damage, 3)
        self.assertEqual(self.labels(s.players[0].discard), [self.RALPH, self.ABUELITA])


if __name__ == '__main__':
    unittest.main()
