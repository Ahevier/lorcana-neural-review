"""Audit batch 06: Core cards checked one by one against their printed text and the official rules.

Rule numbers refer to references/rules-2026-10.txt. Every test runs the real compiled card
programs (output/core/executable-graph.jsonld) in the lab's Python engine and pins only
behaviour that follows the printed text and the rules.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_06

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest

from audit_tests import LAB
from engine import Engine
from rules_catalog import load_catalog

CATALOG = load_catalog(LAB / 'output/core/executable-graph.jsonld')
ENGINE = Engine(CATALOG)
IDS = {d['label']: cid for cid, d in CATALOG['definitions'].items()}

# Filler cards from the real catalog (no abilities of their own unless noted).
CRIME_FIGHTER = 'Darkwing Duck - Crime Fighter'      # vanilla, cost 1, 2/2
ISABEL = 'Daisy Duck - Isabel'                       # vanilla, cost 3, 2/2
MATA = 'Mata - Meat Hut Waitress'                    # vanilla, cost 1, 2/2
THOMAS = 'Thomas - Wide-Eyed Recruit'                # vanilla, cost 1, 0/4
PRINCE = 'Prince Charming - Searching for Answers'   # vanilla Sapphire, 1/5
FLOUNDER = 'Flounder - Voice of Reason'              # vanilla Sapphire, 2/2
QUEEN = 'The Queen - Regal Monarch'                  # vanilla Villain, 2/2
DRAKE = 'Darkwing Duck - Drake Mallard'              # Ward only, 4/1
CHIP = 'Chip - Team Player'

# Printed data (engine-rs/data/cards.json): cost, inkable, type, strength, willpower, lore,
# move cost, classifications, keywords (Combo Shift is checked separately).
PRINTED = {
    'Cruella De Vil - Judgmental Traveler': (6, True, 'Character', 4, 4, 4, None, ['Dreamborn', 'Villain'], {}),
    'Cruella De Vil - Style Icon': (3, False, 'Character', 2, 3, 1, None, ['Storyborn', 'Villain'], {}),
    "Cursed Merfolk - Ursula's Handiwork": (1, False, 'Character', 0, 1, 2, None, ['Storyborn'], {}),
    'Daisy Duck - Ghost Finder': (2, True, 'Character', 2, 3, 1, None, ['Dreamborn', 'Hero', 'Detective'], {'Support': 1}),
    'Daisy Duck - Isabel': (3, True, 'Character', 2, 2, 3, None, ['Storyborn', 'Ally'], {}),
    'Daisy Duck - Musketeer Spy': (4, True, 'Character', 2, 3, 1, None, ['Dreamborn', 'Hero', 'Musketeer'], {}),
    'Daisy Duck - Paranormal Investigator': (6, True, 'Character', 4, 6, 2, None, ['Floodborn', 'Hero', 'Detective'], {'Shift': 4, 'Support': 1}),
    'Daisy Duck - Sapphire Champion': (5, True, 'Character', 5, 6, 1, None, ['Dreamborn', 'Hero'], {}),
    'Daisy Duck - Savvy Investor': (3, False, 'Character', 3, 3, 1, None, ['Dreamborn', 'Hero'], {}),
    'Daisy Duck - Secret Agent': (4, True, 'Character', 2, 3, 2, None, ['Dreamborn', 'Ally'], {}),
    'Daisy Duck - Trendy Traveler': (3, True, 'Character', 3, 3, 1, None, ['Dreamborn', 'Ally'], {}),
    'Dale - Excited Friend': (3, True, 'Character', 1, 6, 1, None, ['Storyborn', 'Hero'], {}),
    'Dale - Ready for His Shot': (4, True, 'Character', 0, 4, 2, None, ['Dreamborn', 'Hero'], {}),
    'Dangerous Plan': (1, True, 'Action', None, None, None, None, [], {}),
    'Dante - Enthusiastic Stray': (2, True, 'Character', 2, 2, 1, None, ['Storyborn', 'Ally'], {}),
    'Dante - Loyal Alebrije': (6, True, 'Character', 6, 4, 2, None, ['Storyborn', 'Ally'], {'Shift': 4, 'Evasive': 1}),
    'Dante - Strange and Endearing': (1, True, 'Character', 0, 1, 1, None, ['Storyborn', 'Ally'], {'Evasive': 1}),
    "Darkwing Duck & Launchpad - St. Canard's Finest": (7, True, 'Character', 5, 7, 2, None, ['Storyborn', 'Team', 'Super', 'Hero', 'Detective'], {'Shift': 5, 'Ward': 1}),
    'Darkwing Duck - Cool Under Pressure': (7, True, 'Character', 6, 8, 2, None, ['Storyborn', 'Super', 'Hero', 'Detective'], {'Shift': 5}),
    'Darkwing Duck - Crime Fighter': (1, True, 'Character', 2, 2, 1, None, ['Storyborn', 'Super', 'Hero', 'Detective'], {}),
    'Darkwing Duck - Darkwarrior': (5, True, 'Character', 4, 5, 2, None, ['Storyborn', 'Super', 'Detective'], {'Challenger': 2}),
    'Darkwing Duck - Darkwolf Dog': (3, True, 'Character', 2, 4, 1, None, ['Storyborn', 'Super', 'Hero', 'Detective'], {'Rush': 1}),
    'Darkwing Duck - Dashing Gadgeteer': (4, False, 'Character', 3, 5, 1, None, ['Dreamborn', 'Super', 'Hero', 'Detective'], {}),
    'Darkwing Duck - Drake Mallard': (2, True, 'Character', 4, 1, 1, None, ['Storyborn', 'Super', 'Hero', 'Detective'], {'Ward': 1}),
    'Darkwing Duck - Shadowy Superhero': (3, False, 'Character', 2, 5, 1, None, ['Storyborn', 'Super', 'Hero', 'Detective'], {}),
    'Darkwing Tower - Icy Headquarters': (4, True, 'Location', None, 8, 1, 1, [], {}),
    "Darkwing's Chair Set": (3, False, 'Item', None, None, None, None, [], {}),
    "Darkwing's Gas Device": (3, True, 'Item', None, None, None, None, [], {}),
    'Dash Parr & Violet Parr - Super Siblings': (8, True, 'Character', 5, 5, 2, None, ['Storyborn', 'Team', 'Super', 'Hero'], {'Evasive': 1, 'Resist': 1}),
    'Dash Parr - Dodgeball Dynamo': (1, True, 'Character', 1, 1, 1, None, ['Storyborn', 'Super', 'Hero'], {'Evasive': 1}),
    'Dash Parr - Lava Runner': (4, False, 'Character', 3, 2, 2, None, ['Storyborn', 'Super', 'Hero'], {'Rush': 1}),
    'Dash Parr - Super Fast': (5, True, 'Character', 4, 4, 1, None, ['Storyborn', 'Super', 'Hero'], {'Shift': 3, 'Evasive': 1}),
    'Dash Parr - Super Speedy': (5, False, 'Character', 6, 5, 1, None, ['Storyborn', 'Super', 'Hero'], {'Rush': 1}),
    'David - Protective Snowboarder': (2, True, 'Character', 1, 4, 1, None, ['Storyborn', 'Ally'], {'Bodyguard': 1}),
}


class Batch06CardAudit(unittest.TestCase):
    def setUp(self):
        self.e = ENGINE

    # --- helpers -------------------------------------------------------------------------
    def cards(self, specs):
        out = []
        for spec in specs:
            if isinstance(spec, str):
                out.append({'card': IDS[spec], 'dry': True})
            else:
                out.append({'dry': True, **spec, 'card': IDS[spec['card']]})
        return out

    def scenario(self, hands=([], []), boards=([], []), decks=([], []), discards=([], []), ink=(0, 0)):
        decks = [list(decks[i]) + list(discards[i]) for i in (0, 1)]
        s = self.e.scenario(hands=[[IDS[c] for c in h] for h in hands],
                            boards=[self.cards(b) for b in boards],
                            decks=[[IDS[c] for c in d] for d in decks], ink=ink)
        for seat in (0, 1):  # move the requested discard cards out of the deck bottom
            n = len(discards[seat])
            if n:
                p = s.players[seat]
                p.discard, p.deck = p.deck[-n:], p.deck[:-n]
        return s

    def label(self, cid):
        return self.e.cards[cid]['label']

    def uid(self, s, name, seat=None):
        for i, p in enumerate(s.players):
            if seat is not None and i != seat:
                continue
            for b in p.board:
                if self.label(b.card) == name:
                    return b.uid
        raise KeyError(name)

    def perm(self, s, uid):
        return self.e.find(s, uid)[1]

    def acts(self, s):
        return self.e.legal_actions(s)

    def step(self, s, action):
        return self.e.step(s, action)

    def only(self, s, **match):
        missing = object()
        found = [a for a in self.acts(s) if all(a.get(k, missing) == v for k, v in match.items())]
        self.assertEqual(len(found), 1, (match, self.acts(s)))
        return self.step(s, found[0])

    def settle(self, s):
        """Resolve everything waiting, always taking the first non-skip choice."""
        while s.bag or s.pending or s.selection:
            choices = [a for a in self.acts(s) if not a.get('skip')]
            s = self.step(s, choices[0])
        return s

    def targets(self, s):
        return sorted(a['target'] for a in self.acts(s) if a.get('target') is not None)

    def names(self, cids):
        return sorted(self.label(c) for c in cids)

    # --- printed data ----------------------------------------------------------------------
    def test_printed_data_matches_engine_catalog(self):
        """Cost, inkwell, type, stats, classifications and keyword numbers as printed (1.6, 8.1.2)."""
        for name, (cost, inkable, ctype, strength, willpower, lore, move, classes, keywords) in PRINTED.items():
            with self.subTest(card=name):
                d = CATALOG['definitions'][IDS[name]]
                self.assertEqual((d['cost'], d['inkable'], d['type']), (cost, inkable, ctype))
                self.assertEqual(d['classifications'], classes)
                self.assertEqual(d['keywords'], keywords)
                if ctype == 'Character':
                    self.assertEqual((d['strength'], d['willpower'], d['lore']), (strength, willpower, lore))
                if ctype == 'Location':
                    self.assertEqual((d['willpower'], d['lore'], d['move_cost']), (willpower, lore, move))
        combo = CATALOG['definitions'][IDS['Dash Parr & Violet Parr - Super Siblings']]['statics']
        self.assertIn({'static': 'shift_mode', 'variant': 'combo', 'amount': 6, 'ability_name': None}, combo)
        # Vanilla and keyword-only cards carry no other program.
        for name in ('Daisy Duck - Ghost Finder', ISABEL, CRIME_FIGHTER, 'Darkwing Duck - Darkwolf Dog', DRAKE,
                     'Dash Parr - Dodgeball Dynamo', 'Dash Parr - Super Speedy', 'David - Protective Snowboarder'):
            d = CATALOG['definitions'][IDS[name]]
            self.assertEqual((d['effects'], d['statics']), ([], []), name)

    # --- Cruella De Vil - Judgmental Traveler ----------------------------------------------
    def test_cruella_judgmental_traveler_may_banish_chosen_damaged_character_after_another_play(self):
        """YOU'RE OUT OF FASHION: "if" checked at resolution (6.2.4); "chosen damaged character" is any
        damaged character (6.1.3.1); "may" (6.1.4)."""
        s = self.scenario(hands=[[CRIME_FIGHTER], []],
                          boards=[['Cruella De Vil - Judgmental Traveler', {'card': ISABEL, 'damage': 1}],
                                  [{'card': THOMAS, 'damage': 1}, MATA]], ink=(1, 0))
        s = self.only(s, kind='play', index=0)
        s = self.only(s, kind='quest', source=self.uid(s, 'Cruella De Vil - Judgmental Traveler'))
        self.assertEqual(self.targets(s), sorted([self.uid(s, ISABEL), self.uid(s, THOMAS)]))
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.only(s, kind='resolve', target=self.uid(s, THOMAS))
        self.assertEqual(self.names(s.players[1].discard), [THOMAS])

    def test_cruella_judgmental_traveler_needs_another_character_played_this_turn(self):
        """6.2.4: with no other character played this turn the ability resolves with no effect."""
        s = self.scenario(boards=[['Cruella De Vil - Judgmental Traveler'], [{'card': THOMAS, 'damage': 1}]])
        s = self.only(s, kind='quest', source=self.uid(s, 'Cruella De Vil - Judgmental Traveler'))
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # --- Cruella De Vil - Style Icon -------------------------------------------------------
    def test_cruella_style_icon_insulting_remark_only_during_your_turn(self):
        """INSULTING REMARK: "During your turn" (6.1.13.1), opposing characters with cost 2 or less only."""
        s = self.scenario(boards=[['Cruella De Vil - Style Icon', CRIME_FIGHTER], [MATA, ISABEL]])
        st = lambda name, seat: self.e.stat(self.perm(s, self.uid(s, name, seat)), 'strength', s)
        self.assertEqual((st(MATA, 1), st(ISABEL, 1), st(CRIME_FIGHTER, 0)), (1, 2, 2))
        s.active = 1
        self.assertEqual(st(MATA, 1), 2)

    def test_cruella_style_icon_out_of_season_inks_top_card_exerted_once_per_turn(self):
        """OUT OF SEASON: inkwell card enters exerted; "Once during your turn" (6.1.13.2)."""
        s = self.scenario(hands=[['Darkwing Duck - Shadowy Superhero'], []],
                          boards=[['Cruella De Vil - Style Icon'],
                                  [{'card': MATA, 'ready': False, 'damage': 1}, {'card': MATA, 'ready': False}]],
                          decks=[[ISABEL, CRIME_FIGHTER], []], ink=(3, 0))
        first, second = [b.uid for b in s.players[1].board]
        s = self.only(s, kind='play', index=0)
        s = self.only(s, kind='resolve', target=first)          # 1 damage banishes the damaged Mata
        s = self.settle(s)
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, len(p.deck)), (4, 0, 1))
        s = self.only(s, kind='challenge', source=self.uid(s, 'Cruella De Vil - Style Icon'), target=second)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        s = self.settle(s)
        self.assertEqual((len(s.players[0].inkwell), len(s.players[0].deck)), (4, 1))

    def test_cruella_style_icon_sees_a_cheap_character_banished_along_with_her(self):
        """7.4.3: a leaves-play trigger "sees" the cards leaving play with its source."""
        s = self.scenario(boards=[[{'card': 'Cruella De Vil - Style Icon', 'damage': 2}], [{'card': MATA, 'ready': False}]],
                          decks=[[ISABEL], []])
        s = self.only(s, kind='challenge', source=self.uid(s, 'Cruella De Vil - Style Icon'), target=self.uid(s, MATA))
        self.assertEqual(s.players[0].board, [])
        s = self.settle(s)
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (1, 0))

    def test_cruella_style_icon_empty_deck_does_not_use_up_once(self):
        """6.1.1/6.1.13.2: an effect that couldn't happen isn't fully resolved, so the once isn't spent."""
        s = self.scenario(hands=[['Darkwing Duck - Shadowy Superhero'], []],
                          boards=[['Cruella De Vil - Style Icon'], [{'card': MATA, 'ready': False, 'damage': 1}]], ink=(3, 0))
        s = self.only(s, kind='play', index=0)
        s = self.only(s, kind='resolve', target=self.uid(s, MATA))
        s = self.settle(s)
        self.assertEqual((len(s.players[0].inkwell), s.resolved_counts), (3, {}))

    def test_cruella_style_icon_out_of_season_not_on_opponents_turn(self):
        """6.1.13.1/6.1.13.2: only during your turn."""
        s = self.scenario(boards=[[{'card': 'Cruella De Vil - Style Icon', 'ready': False}], [MATA]], decks=[[ISABEL], []])
        s.active = 1
        s = self.only(s, kind='challenge', source=self.uid(s, MATA), target=self.uid(s, 'Cruella De Vil - Style Icon'))
        self.assertEqual((s.bag, self.names(s.players[1].discard), len(s.players[0].inkwell)), ([], [MATA], 0))

    # --- Cursed Merfolk ----------------------------------------------------------------------
    def test_cursed_merfolk_challenger_player_chooses_and_discards_before_damage(self):
        """POOR SOULS: "is challenged" resolves before the Challenge Damage step (4.6.5); the opponent
        chooses the card (6.1.3)."""
        s = self.scenario(hands=[[], [ISABEL, CRIME_FIGHTER]],
                          boards=[[{'card': "Cursed Merfolk - Ursula's Handiwork", 'ready': False}], [MATA]])
        s.active = 1
        s = self.only(s, kind='challenge', source=self.uid(s, MATA), target=self.uid(s, "Cursed Merfolk - Ursula's Handiwork"))
        s = self.only(s, kind='resolve', index=0)
        self.assertEqual(s.selection['player'], 1)
        self.assertEqual(len(s.players[0].board), 1)  # no challenge damage yet
        s = self.only(s, kind='discard_choice', indices=[1])
        self.assertEqual(self.names(s.players[1].discard), [CRIME_FIGHTER])
        self.assertEqual(self.names(s.players[0].discard), ["Cursed Merfolk - Ursula's Handiwork"])

    # --- Daisy Duck ------------------------------------------------------------------------
    def test_daisy_musketeer_spy_opponent_chooses_and_discards_when_played(self):
        """INFILTRATION: "each opponent chooses and discards a card" (6.1.3, 6.7.6)."""
        s = self.scenario(hands=[['Daisy Duck - Musketeer Spy'], [ISABEL, CRIME_FIGHTER]], ink=(4, 0))
        s = self.only(s, kind='play', index=0)
        s = self.only(s, kind='resolve', index=0)
        self.assertEqual(s.selection['player'], 1)
        s = self.only(s, kind='discard_choice', indices=[0])
        self.assertEqual(self.names(s.players[1].discard), [ISABEL])

    def test_daisy_secret_agent_opponent_discards_when_she_quests(self):
        """THWART: whenever this character quests, each opponent chooses and discards a card."""
        s = self.scenario(hands=[[], [ISABEL, CRIME_FIGHTER]], boards=[['Daisy Duck - Secret Agent'], []])
        s = self.only(s, kind='quest', source=self.uid(s, 'Daisy Duck - Secret Agent'))
        s = self.only(s, kind='resolve', index=0)
        self.assertEqual(s.selection['player'], 1)
        s = self.only(s, kind='discard_choice', indices=[1])
        self.assertEqual((self.names(s.players[1].discard), s.players[0].lore), ([CRIME_FIGHTER], 2))

    def test_daisy_paranormal_investigator_opponent_ink_enters_exerted_while_she_is_exerted(self):
        """STRANGE HAPPENINGS: "While" (6.1.13.5); cards normally enter the inkwell ready (7.5.2)."""
        for daisy_ready, opponent_ready_ink in ((False, 0), (True, 1)):
            s = self.scenario(hands=[[ISABEL], [ISABEL]],
                              boards=[[{'card': 'Daisy Duck - Paranormal Investigator', 'ready': daisy_ready}], []])
            own = self.only(s, kind='ink', index=0)
            self.assertEqual(own.players[0].ready_ink, 1)
            s.active = 1
            s = self.only(s, kind='ink', index=0)
            self.assertEqual((len(s.players[1].inkwell), s.players[1].ready_ink), (1, opponent_ready_ink))

    def test_daisy_paranormal_investigator_shifts_for_four_onto_daisy_duck(self):
        """Shift 4 (8.10)."""
        s = self.scenario(hands=[['Daisy Duck - Paranormal Investigator'], []], boards=[[ISABEL, CRIME_FIGHTER], []], ink=(4, 0))
        shifts = [a for a in self.acts(s) if a['kind'] == 'shift']
        self.assertEqual([a['source'] for a in shifts], [self.uid(s, ISABEL)])

    def test_daisy_sapphire_champion_stand_fast_resist_for_other_own_sapphire_characters(self):
        """STAND FAST: your other Sapphire characters gain Resist +1 (6.1.6 "other")."""
        s = self.scenario(boards=[['Daisy Duck - Sapphire Champion', FLOUNDER, CRIME_FIGHTER], ['Aurora - Regal Princess']])
        kw = lambda name, seat: self.e.keywords(s, self.perm(s, self.uid(s, name, seat)))
        self.assertEqual(kw(FLOUNDER, 0), {'Resist': 1})
        self.assertEqual((kw('Daisy Duck - Sapphire Champion', 0), kw(CRIME_FIGHTER, 0), kw('Aurora - Regal Princess', 1)), ({}, {}, {}))

    def test_daisy_sapphire_champion_look_ahead_on_other_sapphire_quest(self):
        """LOOK AHEAD: whenever one of your other Sapphire characters quests, you may look at the top
        card and put it on the top or the bottom."""
        s = self.scenario(boards=[['Daisy Duck - Sapphire Champion', FLOUNDER, CRIME_FIGHTER], []],
                          decks=[[ISABEL, MATA, THOMAS], []])
        for quester in ('Daisy Duck - Sapphire Champion', CRIME_FIGHTER):
            self.assertEqual(self.only(s, kind='quest', source=self.uid(s, quester)).bag, [])
        s = self.only(s, kind='quest', source=self.uid(s, FLOUNDER))
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.only(s, kind='resolve', index=0, target=None)
        s = self.only(s, kind='vm_look_finish')
        s = self.only(s, kind='vm_look_either', bottom=True)
        self.assertEqual([self.label(c) for c in s.players[0].deck], [MATA, THOMAS, ISABEL])

    def test_daisy_savvy_investor_puts_a_hand_card_into_inkwell_exerted(self):
        """SAVE FOR THE FUTURE: any hand card (the inkwell symbol only limits the turn action, 4.2),
        facedown and exerted; it isn't the once-per-turn ink action."""
        s = self.scenario(hands=[['Daisy Duck - Savvy Investor', 'Cruella De Vil - Style Icon', CRIME_FIGHTER], []], ink=(3, 0))
        s = self.only(s, kind='play', index=0)
        s = self.only(s, kind='resolve', index=0, target=None)
        s = self.only(s, kind='vm_zone_card', index=0)
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, self.names(p.hand)), (4, 0, [CRIME_FIGHTER]))
        self.assertIn({'kind': 'ink', 'index': 0}, self.acts(s))

    def test_daisy_trendy_traveler_readies_another_chosen_character_that_then_cannot_quest(self):
        """BREAK IS OVER: "another chosen character" (any player's, not Ward-protected opposing ones,
        8.15); "If you do, they can't quest for the rest of this turn" (6.1.5.1)."""
        s = self.scenario(hands=[[CRIME_FIGHTER], []],
                          boards=[['Daisy Duck - Trendy Traveler', {'card': ISABEL, 'ready': False}],
                                  [{'card': MATA, 'ready': False}, {'card': DRAKE, 'ready': False}]], ink=(1, 0))
        s = self.only(s, kind='play', index=0)
        s = self.only(s, kind='quest', source=self.uid(s, 'Daisy Duck - Trendy Traveler'))
        self.assertNotIn(self.uid(s, DRAKE), self.targets(s))
        self.assertIn(self.uid(s, MATA), self.targets(s))
        isabel = self.uid(s, ISABEL)
        s = self.only(s, kind='resolve', target=isabel)
        self.assertTrue(self.perm(s, isabel).ready)
        kinds = {a['kind'] for a in self.acts(s) if a.get('source') == isabel}
        self.assertEqual(kinds, {'challenge'})

    def test_daisy_trendy_traveler_needs_a_character_played_this_turn(self):
        """6.2.4: playing an action doesn't satisfy "if you played a character this turn"."""
        s = self.scenario(hands=[['Dangerous Plan'], []], boards=[['Daisy Duck - Trendy Traveler', {'card': ISABEL, 'ready': False}], []],
                          decks=[[MATA, MATA, MATA], []], ink=(1, 0))
        s = self.settle(self.only(s, kind='play', index=0))
        s = self.only(s, kind='quest', source=self.uid(s, 'Daisy Duck - Trendy Traveler'))
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    # --- Dale --------------------------------------------------------------------------------
    def test_dale_excited_friend_gets_lore_while_you_have_chip(self):
        """LOOK WHAT I FOUND: "While you have a character named Chip in play" (6.1.13.5)."""
        for boards, lore in (([['Dale - Excited Friend', CHIP], []], 2), ([['Dale - Excited Friend'], [CHIP]], 1)):
            s = self.scenario(boards=boards)
            s = self.only(s, kind='quest', source=self.uid(s, 'Dale - Excited Friend'))
            s = self.settle(s)
            self.assertEqual(s.players[0].lore, lore)

    def test_dale_ready_for_his_shot_your_characters_deal_willpower_damage_in_challenges(self):
        """SPIKE SUIT: during challenges your characters (attacking or defending) deal damage equal to
        their Willpower (4.6.6.1); opposing characters still use Strength."""
        s = self.scenario(boards=[['Dale - Ready for His Shot', THOMAS], [{'card': PRINCE, 'ready': False}]])
        s = self.settle(self.only(s, kind='challenge', source=self.uid(s, THOMAS), target=self.uid(s, PRINCE)))
        self.assertEqual((self.perm(s, self.uid(s, PRINCE)).damage, self.perm(s, self.uid(s, THOMAS)).damage), (4, 1))
        s = self.scenario(boards=[['Dale - Ready for His Shot', {'card': THOMAS, 'ready': False}], [PRINCE]])
        s.active = 1
        s = self.settle(self.only(s, kind='challenge', source=self.uid(s, PRINCE), target=self.uid(s, THOMAS)))
        self.assertEqual((self.perm(s, self.uid(s, PRINCE)).damage, self.perm(s, self.uid(s, THOMAS)).damage), (4, 1))

    # --- Dangerous Plan --------------------------------------------------------------------------
    def test_dangerous_plan_draws_two_then_discards_one_at_random(self):
        """"Draw 2 cards. Then, discard a card at random." No player choice; the discard happens even
        when nothing could be drawn (do as much as possible)."""
        s = self.scenario(hands=[['Dangerous Plan', MATA], []], decks=[[CRIME_FIGHTER, ISABEL, THOMAS], []], ink=(1, 0))
        s = self.only(s, kind='play', index=0)
        s = self.only(s, kind='resolve_action', target=None)
        p = s.players[0]
        self.assertIsNone(s.selection)
        self.assertEqual((p.drawn, len(p.hand), len(p.discard), len(p.deck)), (2, 2, 2, 1))
        s = self.scenario(hands=[['Dangerous Plan', MATA], []], ink=(1, 0))
        s = self.only(self.only(s, kind='play', index=0), kind='resolve_action', target=None)
        self.assertEqual((s.players[0].hand, self.names(s.players[0].discard)), ([], ['Dangerous Plan', MATA]))

    # --- Dante ---------------------------------------------------------------------------------
    def test_dante_enthusiastic_stray_chosen_character_gains_challenger_this_turn(self):
        """ANYTHING FOR YOU: mandatory "chosen character" (any, not opposing Ward), Challenger +2 "this
        turn" (6.1.13.4)."""
        s = self.scenario(hands=[['Dante - Enthusiastic Stray'], []], boards=[[CRIME_FIGHTER], [MATA, DRAKE]],
                          decks=[[ISABEL], [ISABEL]], ink=(2, 0))
        s = self.only(s, kind='play', index=0)
        self.assertFalse(any(a.get('skip') for a in self.acts(s)))
        self.assertEqual(self.targets(s), sorted([self.uid(s, CRIME_FIGHTER), self.uid(s, MATA), self.uid(s, 'Dante - Enthusiastic Stray')]))
        cf = self.uid(s, CRIME_FIGHTER)
        s = self.only(s, kind='resolve', target=cf)
        self.assertEqual(self.e.keywords(s, self.perm(s, cf)), {'Challenger': 2})
        s = self.only(s, kind='end')
        self.assertEqual(self.e.keywords(s, self.perm(s, cf)), {})

    def test_dante_alebrije_and_strange_and_endearing_lore_with_ten_cards_in_your_discard(self):
        """TRASH TO TREASURE (+2 lore) / DIGGING IN THE TRASH (+1 lore): "While" 10 or more cards in your discard."""
        for own, opposing, lore in ((9, 0, (2, 1)), (10, 0, (4, 2)), (0, 10, (2, 1))):
            s = self.scenario(boards=[['Dante - Loyal Alebrije', 'Dante - Strange and Endearing'], []],
                              discards=([MATA] * own, [MATA] * opposing))
            got = tuple(self.e.stat(b, 'lore', s) for b in s.players[0].board)
            self.assertEqual(got, lore, (own, opposing))

    # --- Darkwing Duck & Launchpad --------------------------------------------------------------
    def test_darkwing_and_launchpad_shift_onto_either_name(self):
        """Shift 5 onto a character named Darkwing Duck or Launchpad (8.10)."""
        s = self.scenario(hands=[["Darkwing Duck & Launchpad - St. Canard's Finest"], []],
                          boards=[[CRIME_FIGHTER, 'Launchpad - Exceptional Pilot', ISABEL], []], ink=(5, 0))
        sources = sorted(a['source'] for a in self.acts(s) if a['kind'] == 'shift')
        self.assertEqual(sources, sorted([self.uid(s, CRIME_FIGHTER), self.uid(s, 'Launchpad - Exceptional Pilot')]))

    def test_darkwing_and_launchpad_victory_pose_only_during_your_turn(self):
        """VICTORY POSE: "During your turn, whenever this character banishes another character in a challenge"."""
        name = "Darkwing Duck & Launchpad - St. Canard's Finest"
        s = self.scenario(boards=[[name], [{'card': MATA, 'ready': False}]])
        s = self.settle(self.only(s, kind='challenge', source=self.uid(s, name), target=self.uid(s, MATA)))
        self.assertEqual(s.players[0].lore, 2)
        s = self.scenario(boards=[[{'card': name, 'ready': False}], [MATA]])
        s.active = 1
        s = self.settle(self.only(s, kind='challenge', source=self.uid(s, MATA), target=self.uid(s, name)))
        self.assertEqual((self.names(s.players[1].discard), s.players[0].lore), ([MATA], 0))
        s = self.scenario(boards=[[name], [{'card': 'Darkwing Tower - Icy Headquarters', 'damage': 5}]])
        s = self.settle(self.only(s, kind='challenge', source=self.uid(s, name), target=self.uid(s, 'Darkwing Tower - Icy Headquarters')))
        self.assertEqual((len(s.players[1].discard), s.players[0].lore), (1, 0))   # a location isn't a character

    # --- Darkwing Duck - Cool Under Pressure --------------------------------------------------
    def _banish_chair_set(self, s):
        chair = self.uid(s, "Darkwing's Chair Set", s.active)
        action = next(a for a in self.acts(s) if a['kind'] == 'activate' and a['source'] == chair)
        s = self.step(s, action)
        return self.step(s, self.acts(s)[0])  # remove 0 damage from the first legal character

    def test_darkwing_cool_under_pressure_pays_one_ink_to_deal_two_damage_when_an_item_is_banished(self):
        """TAKE THAT!: "you may pay 1 ⬡ to deal 2 damage to chosen character" (6.1.5, 6.1.5.1); opposing Ward
        characters can't be chosen (8.15)."""
        s = self.scenario(boards=[['Darkwing Duck - Cool Under Pressure', "Darkwing's Chair Set"], [THOMAS, DRAKE]], ink=(1, 0))
        s = self._banish_chair_set(s)
        s = self.only(s, kind='resolve', index=0)
        s = self.only(s, kind='vm_pay', accept=True)
        self.assertNotIn(self.uid(s, DRAKE), self.targets(s))
        s = self.only(s, kind='vm_target', target=self.uid(s, THOMAS))
        self.assertEqual((self.perm(s, self.uid(s, THOMAS)).damage, s.players[0].ready_ink), (2, 0))

    def test_darkwing_cool_under_pressure_cannot_pay_without_ink(self):
        """1.5.3 and 6.1.4.1 (Alex's ruling): an ink payment that can't be made in full isn't offered."""
        s = self.scenario(boards=[['Darkwing Duck - Cool Under Pressure', "Darkwing's Chair Set"], [THOMAS]], ink=(0, 0))
        s = self.only(self._banish_chair_set(s), kind='resolve', index=0)
        self.assertEqual(self.acts(s), [{'kind': 'vm_pay', 'accept': False}])
        s = self.settle(s)
        self.assertEqual(self.perm(s, self.uid(s, THOMAS)).damage, 0)

    def test_darkwing_cool_under_pressure_take_that_not_on_opponents_turn(self):
        """"During your turn" (6.1.13.1): an item banished on the opponent's turn doesn't trigger it."""
        s = self.scenario(boards=[['Darkwing Duck - Cool Under Pressure'], ["Darkwing's Chair Set", THOMAS]], ink=(1, 0))
        s.active = 1
        s = self.settle(self._banish_chair_set(s))
        self.assertEqual((self.names(s.players[1].discard), s.players[0].ready_ink), (["Darkwing's Chair Set"], 1))

    def test_darkwing_cool_under_pressure_can_challenge_ready_villains_only(self):
        """EVILDOERS BEWARE!: may challenge ready Villain characters (exception to 4.6.4.2)."""
        s = self.scenario(boards=[['Darkwing Duck - Cool Under Pressure', CRIME_FIGHTER], [QUEEN, MATA]])
        challenges = [(a['source'], a['target']) for a in self.acts(s) if a['kind'] == 'challenge']
        self.assertEqual(challenges, [(self.uid(s, 'Darkwing Duck - Cool Under Pressure'), self.uid(s, QUEEN))])

    # --- Darkwing Duck - Darkwarrior ----------------------------------------------------------
    def test_darkwarrior_insta_armor_resist_per_item_until_start_of_your_next_turn(self):
        """INSTA-ARMOR: Resist +N stacks (8.1.2, 8.8.1); "until the start of your next turn" (6.1.13.3)."""
        s = self.scenario(boards=[['Darkwing Duck - Darkwarrior', "Darkwing's Chair Set", "Darkwing's Chair Set"], [THOMAS]],
                          decks=[[MATA] * 3, [MATA] * 3])
        dw = self.uid(s, 'Darkwing Duck - Darkwarrior')
        s = self.settle(self._banish_chair_set(s))
        self.assertEqual(self.e.keywords(s, self.perm(s, dw)), {'Challenger': 2, 'Resist': 1})
        s = self.settle(self._banish_chair_set(s))
        self.assertEqual(self.e.keywords(s, self.perm(s, dw))['Resist'], 2)
        s = self.only(s, kind='end')
        self.assertEqual((s.active, self.e.keywords(s, self.perm(s, dw))['Resist']), (1, 2))
        s = self.only(s, kind='end')
        self.assertEqual((s.active, self.e.keywords(s, self.perm(s, dw))), (0, {'Challenger': 2}))

    # --- Darkwing Duck - Dashing Gadgeteer ----------------------------------------------------
    def test_dashing_gadgeteer_bottoms_an_item_then_may_play_another_item_free(self):
        """MODERN MARVEL: "[A]. If you do, you may [B]" (6.1.5.1); the free item enters ready."""
        s = self.scenario(boards=[['Darkwing Duck - Dashing Gadgeteer'], []], decks=[[CRIME_FIGHTER], []],
                          discards=(["Darkwing's Chair Set", "Darkwing's Gas Device"], []))
        s = self.only(s, kind='quest', source=self.uid(s, 'Darkwing Duck - Dashing Gadgeteer'))
        s = self.only(s, kind='resolve', index=0, target=None)
        s = self.only(s, kind='vm_zone_pick', index=0)
        s = self.only(s, kind='vm_optional', accept=True)
        s = self.only(s, kind='vm_play_free', index=0, exerted=False)
        p = s.players[0]
        self.assertEqual([self.label(c) for c in p.deck], [CRIME_FIGHTER, "Darkwing's Chair Set"])
        self.assertEqual((p.discard, p.ready_ink), ([], 0))
        self.assertTrue(self.perm(s, self.uid(s, "Darkwing's Gas Device")).ready)

    def test_dashing_gadgeteer_with_no_item_in_discard_does_nothing(self):
        """6.1.5.1: [A] can't be performed, so nothing is played."""
        s = self.scenario(boards=[['Darkwing Duck - Dashing Gadgeteer'], []], decks=[[CRIME_FIGHTER], []], discards=([MATA], []))
        s = self.only(s, kind='quest', source=self.uid(s, 'Darkwing Duck - Dashing Gadgeteer'))
        s = self.settle(s)
        self.assertEqual((self.names(s.players[0].discard), len(s.players[0].board)), ([MATA], 1))

    # --- Darkwing Duck - Shadowy Superhero ----------------------------------------------------
    def test_shadowy_superhero_may_deal_one_damage_to_chosen_character(self):
        """PREEMPTIVE STRIKE: "may" (6.1.4); chosen character, not an opposing Ward one (8.15)."""
        s = self.scenario(hands=[['Darkwing Duck - Shadowy Superhero'], []], boards=[[], [THOMAS, DRAKE]], ink=(3, 0))
        s = self.only(s, kind='play', index=0)
        self.assertEqual(self.targets(s), sorted([self.uid(s, THOMAS), self.uid(s, 'Darkwing Duck - Shadowy Superhero')]))
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.only(s, kind='resolve', target=self.uid(s, THOMAS))
        self.assertEqual(self.perm(s, self.uid(s, THOMAS)).damage, 1)

    # --- Darkwing Tower - Icy Headquarters ------------------------------------------------------
    def test_darkwing_tower_readies_a_character_here_when_an_opposing_villain_is_banished(self):
        """EVIL VANQUISHED: "you may ready a character here. If you do, they can't quest for the rest of
        this turn" (6.1.5.1); only an opposing Villain triggers it."""
        tower = 'Darkwing Tower - Icy Headquarters'
        boards = [[tower, {'card': ISABEL, 'ready': False, 'location': 1}, {'card': CRIME_FIGHTER, 'ready': False}, DRAKE],
                  [{'card': QUEEN, 'ready': False}, {'card': MATA, 'ready': False}]]
        s = self.scenario(boards=boards)
        drake = self.uid(s, DRAKE)
        plain = self.settle(self.only(s, kind='challenge', source=drake, target=self.uid(s, MATA)))
        self.assertFalse(self.perm(plain, self.uid(plain, ISABEL)).ready)
        s = self.only(s, kind='challenge', source=drake, target=self.uid(s, QUEEN))
        isabel = self.uid(s, ISABEL)
        self.assertEqual(self.targets(s), [isabel])
        s = self.only(s, kind='resolve', target=isabel)
        self.assertTrue(self.perm(s, isabel).ready)
        self.assertEqual({a['kind'] for a in self.acts(s) if a.get('source') == isabel}, {'challenge'})

    # --- Darkwing's Chair Set --------------------------------------------------------------------
    def test_chair_set_may_put_top_card_into_inkwell_exerted_when_played(self):
        """SECRET ENTRANCE: "may" (6.1.4); facedown and exerted."""
        s = self.scenario(hands=[["Darkwing's Chair Set"], []], decks=[[ISABEL, MATA], []], ink=(3, 0))
        s = self.only(s, kind='play', index=0)
        self.assertTrue(any(a.get('skip') for a in self.acts(s)))
        s = self.only(s, kind='resolve', index=0, target=None)
        p = s.players[0]
        self.assertEqual((len(p.inkwell), p.ready_ink, [self.label(c) for c in p.deck]), (4, 0, [MATA]))

    def test_chair_set_removes_up_to_two_or_up_to_four_from_a_darkwing_duck(self):
        """SUDDEN SPIN: "up to" includes 0 (6.1.3); 4 if a Darkwing Duck is chosen; usable the turn the
        item is played (6.3.1.2)."""
        s = self.scenario(boards=[["Darkwing's Chair Set", {'card': 'Darkwing Duck - Darkwarrior', 'damage': 4},
                                   {'card': PRINCE, 'damage': 4}], []])
        s = self.only(s, kind='activate', source=self.uid(s, "Darkwing's Chair Set"))
        amounts = {}
        for a in self.acts(s):
            amounts.setdefault(a['target'], []).append(a['amount'])
        self.assertEqual(amounts, {self.uid(s, 'Darkwing Duck - Darkwarrior'): [0, 1, 2, 3, 4], self.uid(s, PRINCE): [0, 1, 2]})
        s = self.only(s, kind='resolve_action', target=self.uid(s, 'Darkwing Duck - Darkwarrior'), amount=4)
        self.assertEqual((self.perm(s, self.uid(s, 'Darkwing Duck - Darkwarrior')).damage, self.names(s.players[0].discard)),
                         (0, ["Darkwing's Chair Set"]))

    # --- Darkwing's Gas Device -------------------------------------------------------------------
    def test_gas_device_needs_its_ink_paid_in_full(self):
        """1.5.3 (Alex's ruling): "⟳, 1 ⬡" can't be activated with no ready ink."""
        s = self.scenario(boards=[["Darkwing's Gas Device"], [MATA]])
        self.assertFalse([a for a in self.acts(s) if a['kind'] == 'activate'])

    def test_gas_device_minus_two_only_with_your_own_darkwing_duck(self):
        """BLINDING CLOUD: -1 ¤ this turn, or -2 ¤ if you have a character named Darkwing Duck in play."""
        for own, opposing, strength in (([], [], 1), ([CRIME_FIGHTER], [], 0),
                                        (["Darkwing Duck & Launchpad - St. Canard's Finest"], [], 0), ([], [CRIME_FIGHTER], 1)):
            s = self.scenario(boards=[["Darkwing's Gas Device"] + own, [MATA] + opposing], ink=(1, 0))
            s = self.only(s, kind='activate', source=self.uid(s, "Darkwing's Gas Device"))
            s = self.only(s, kind='resolve_action', target=None)
            s = self.only(s, kind='vm_target', target=self.uid(s, MATA))
            mata = self.perm(s, self.uid(s, MATA))
            self.assertEqual((self.e.stat(mata, 'strength', s), s.players[0].ready_ink), (strength, 0), (own, opposing))
            s = self.only(s, kind='end')
            self.assertEqual(self.e.stat(mata, 'strength', s), 2)

    # --- Dash Parr ----------------------------------------------------------------------------
    def test_super_siblings_combo_shift_and_draw_a_card_per_card_under_on_quest_or_challenge(self):
        """Combo Shift 6 onto Dash Parr, Violet Parr or one of each; INCREDIBLE TACTICS draws one card
        per card under them (6.2.6: two trigger conditions)."""
        siblings = 'Dash Parr & Violet Parr - Super Siblings'
        s = self.scenario(hands=[[siblings], []], boards=[['Dash Parr - Dodgeball Dynamo', "Violet Parr - At Wits' End", CRIME_FIGHTER],
                                                           [{'card': MATA, 'ready': False}]],
                          decks=[[ISABEL] * 5, []], ink=(6, 0))
        dash, violet = self.uid(s, 'Dash Parr - Dodgeball Dynamo'), self.uid(s, "Violet Parr - At Wits' End")
        options = [a for a in self.acts(s) if a['kind'] == 'shift_variant']
        self.assertEqual(sorted((a['source'], tuple(a.get('sources', []))) for a in options),
                         sorted([(dash, ()), (violet, ()), (dash, (dash, violet)), (violet, (violet, dash))]))
        self.assertFalse([a for a in self.acts(s) if a['kind'] == 'play'])
        s = self.settle(self.step(s, next(a for a in options if a.get('sources') == [dash, violet])))
        top = self.perm(s, dash)
        self.assertEqual(len(top.under), 2)
        quested = self.settle(self.only(s, kind='quest', source=dash))
        self.assertEqual(len(quested.players[0].hand), 2)
        challenged = self.settle(self.only(s, kind='challenge', source=dash, target=self.uid(s, MATA)))
        self.assertEqual(len(challenged.players[0].hand), 2)

    def test_lava_runner_can_quest_and_challenge_the_turn_he_is_played(self):
        """RECORD TIME (exception to 1.7.5) plus Rush (8.9.1); a plain character can do neither."""
        s = self.scenario(hands=[['Dash Parr - Lava Runner', CRIME_FIGHTER], []], boards=[[], [{'card': MATA, 'ready': False}]], ink=(5, 0))
        s = self.only(self.only(s, kind='play', index=0), kind='play', index=0)
        runner, plain = self.uid(s, 'Dash Parr - Lava Runner'), self.uid(s, CRIME_FIGHTER)
        self.assertEqual({a['kind'] for a in self.acts(s) if a.get('source') == runner}, {'quest', 'challenge'})
        self.assertFalse([a for a in self.acts(s) if a.get('source') == plain])

    def test_super_fast_reveals_top_card_and_may_play_it_paying_its_cost_otherwise_discards_it(self):
        """FOLLOW ME!: "you may reveal ... If you do, you may play it. Otherwise, put it into your
        discard. (You pay all costs.)" (6.1.5.1, 1.5.3)."""
        fast = 'Dash Parr - Super Fast'
        s = self.scenario(boards=[[fast], []], decks=[[CRIME_FIGHTER, ISABEL], []], ink=(1, 0))
        s = self.only(s, kind='quest', source=self.uid(s, fast))
        s = self.only(s, kind='resolve', index=0, target=None)
        # "you may reveal" is the reveal's own "may", not the ability's (rules 6.1.4, 6.2.5; unit declined_reveal): the
        # ability resolves, then its player chooses whether to reveal.
        self.assertEqual(self.acts(s), [{'kind': 'vm_optional', 'accept': False}, {'kind': 'vm_optional', 'accept': True}])
        # Not revealed, "If you do" is false (6.1.5.1), so no play; "Otherwise" still puts the top card into the
        # discard (6.1.4: the other sentences resolve as normal).
        unrevealed = self.settle(self.only(s, kind='vm_optional', accept=False))
        self.assertEqual((self.names(unrevealed.players[0].discard), self.names(unrevealed.players[0].deck),
                          unrevealed.players[0].ready_ink), ([CRIME_FIGHTER], [ISABEL], 1))
        s = self.only(s, kind='vm_optional', accept=True)
        played = self.only(s, kind='vm_playrule', index=0, method='paid', exerted=False)
        self.assertEqual((sorted(self.label(b.card) for b in played.players[0].board), played.players[0].ready_ink),
                         (sorted([fast, CRIME_FIGHTER]), 0))
        declined = self.only(s, kind='vm_playrule', decline=True)
        self.assertEqual(self.names(declined.players[0].discard), [CRIME_FIGHTER])

    def test_super_fast_revealed_card_that_cannot_be_paid_goes_to_discard(self):
        """1.5.3: with too little ink the only option is to put the revealed card into the discard."""
        s = self.scenario(boards=[['Dash Parr - Super Fast'], []], decks=[[ISABEL, MATA], []], ink=(2, 0))
        s = self.only(s, kind='quest', source=self.uid(s, 'Dash Parr - Super Fast'))
        s = self.only(s, kind='resolve', index=0, target=None)
        # Reveal: the reveal's own "may" (rules 6.1.4, 6.2.5; unit declined_reveal).
        s = self.only(s, kind='vm_optional', accept=True)
        self.assertEqual(self.acts(s), [{'kind': 'vm_playrule', 'decline': True}])
        s = self.step(s, self.acts(s)[0])
        self.assertEqual((self.names(s.players[0].discard), s.players[0].ready_ink), ([ISABEL], 2))


if __name__ == '__main__':
    unittest.main()
