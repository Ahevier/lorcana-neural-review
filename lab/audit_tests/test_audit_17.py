"""Batch 17 card audit: each test names the Core card and the official rule it pins.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_17

Rule numbers refer to references/rules-2026-10.txt. Only behaviour that follows the printed text and
the rules is pinned here. Two abilities in this batch are NOT pinned because Python breaks the rules
there (see data/audit-notes/17.json): Look What You've Done's discard trigger (missing from the compiled
program at the audit; main 4b385be compiles it in both engines, RULES-CHECK B26, still unpinned) and Little John - Sir Reginald's choice of a mode that has no legal target. Rules decision 4
(engine-rs/docs/RULES-DECISIONS.md section 8) decides the second: such a mode can't be chosen, on main since
lab b98c20f (known issue A09; rules_tests/test_port_a09.py pins it).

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

BATCH = ["Leviathan's Lair - Dangerous Ground", 'Lexington - Fearless Flier', 'Lexington - Small in Stature',
         'Li Shang - Imperial Captain', 'Li Shang - Seasoned Strategist', 'Li Shang - Solemn Son',
         'Li Shang - Valiant Leader', 'Like a Bird in the Sky', 'Lilo & Stitch - Fun-Loving Friends',
         'Lilo - Best Explorer Ever', 'Lilo - Bundled Up', 'Lilo - Patient Weaver', 'Lilo - Rock Star',
         'Lilo - Snow Artist', 'Ling - Snow Warrior', 'Lionheart - Cleaning Up the City', 'Lionheart - Incumbent Mayor',
         'Liquidator - Iced Over', 'Little John - Impermanent Outlaw', 'Little John - Sir Reginald', 'Lonely Grave',
         "Look What You've Done", 'Look at This Family', 'Lord Dingwall - Bullheaded',
         'Lord MacGuffin - Clever Swordsman', 'Lord Macintosh - Wiry and High-Strung', 'Lost in the Woods',
         'Louie - Chill Nephew', 'Luisa Madrigal - Confident Climber', 'Luisa Madrigal - Magically Strong One',
         'Luisa Madrigal - No Pressure', 'Luisa Madrigal - Pushing Through', 'Lumiere - Fiery Friend',
         'Lumpy - Hunny Druid', 'Lumpy - Playful Heffalump', 'Lyle Tiberius Rourke - Adventurer for Hire',
         'Lyle Tiberius Rourke - Crystallized Commander']


def shared_engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
    return _ENGINE


class Audit17(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = shared_engine()
        cls.ids = {}
        for cid, card in cls.e.cards.items():
            cls.ids.setdefault(card['label'], cid)

    # ---- helpers -------------------------------------------------------------------------
    def C(self, label):
        return self.ids[label]

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None):
        s = self.e.scenario(hands=hands, boards=boards, decks=decks, ink=ink, lore=lore)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def legal(self, s):
        return self.e.legal_actions(s)

    def pick(self, s, **want):
        """Take the one legal action whose fields match `want`."""
        matches = [a for a in self.legal(s) if all(a.get(k) == v for k, v in want.items())]
        self.assertTrue(matches, f'no legal action {want}; legal: {self.legal(s)}')
        return self.e.step(s, matches[0])

    def has(self, s, **want):
        return any(all(a.get(k) == v for k, v in want.items()) for a in self.legal(s))

    def kinds(self, s, kind):
        return [a for a in self.legal(s) if a['kind'] == kind]

    def accept(self, s):
        """Accept a "may" trigger: the first resolve option that is not the skip."""
        return self.e.step(s, [a for a in self.legal(s) if a['kind'] == 'resolve' and not a.get('skip')][0])

    def play(self, s, index=0, exerted=False):
        return self.e.step(s, {'kind': 'play', 'index': index, 'exerted': exerted})

    def drain(self, s):
        """Finish pending selections, the bag and action resolution with the first legal option."""
        while s.selection or s.bag or any(a['kind'] == 'resolve_action' for a in self.legal(s)):
            s = self.e.step(s, self.legal(s)[0])
        return s

    def end_turn(self, s):
        return self.drain(self.pick(s, kind='end'))

    def card(self, s, uid):
        return self.e.find(s, uid)[1]

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def board(self, s, seat):
        return [self.e.cards[b.card]['label'] for b in s.players[seat].board]

    def damage(self, s, uid):
        return self.card(s, uid).damage

    def strength(self, s, uid):
        return self.e.stat(self.card(s, uid), 'strength', s)

    def lore(self, s, uid):
        return self.e.stat(self.card(s, uid), 'lore', s)

    def kw(self, s, uid):
        return self.e.keywords(s, self.card(s, uid))

    # fillers (vanilla unless noted)
    @property
    def FRED(self):          # Donald Duck - Nephew Fred: 1-cost 2/2/1
        return self.C('Donald Duck - Nephew Fred')

    @property
    def RAVEN(self):         # Diablo - Watchful Raven: 2-cost 3/3/2
        return self.C('Diablo - Watchful Raven')

    @property
    def BAGHEERA(self):      # Bagheera - Cautious Explorer: 3-cost 4/4/1
        return self.C('Bagheera - Cautious Explorer')

    @property
    def SOLDIERS(self):      # Card Soldiers - Full Deck: 5-cost 5/5/2
        return self.C('Card Soldiers - Full Deck')

    @property
    def DISTRACT(self):      # Distract: 2-cost action
        return self.C('Distract')

    @property
    def WARD(self):          # Aladdin - Prince Ali: Ward, 2/2, Hero
        return self.C('Aladdin - Prince Ali')

    @property
    def MIRROR(self):        # Magic Mirror: item
        return self.C('Magic Mirror')

    # ---- card data ---------------------------------------------------------------------------
    def test_printed_data_matches_engine_catalog_for_every_batch_card(self):
        with open(LAB / 'engine-rs/data/cards.json') as f:
            printed = {c['full_name']: c for c in json.load(f)['cards']}
        with open(LAB / 'engine-rs/data/executable.min.json') as f:
            rust = {}
            for c in json.load(f)['cards']:
                rust.setdefault(c['label'], c)
        strip = lambda effects: [{k: v for k, v in eff.items() if k not in ('ontology_effect', 'source_text')} for eff in effects]
        strip_statics = lambda statics: [{k: v for k, v in st.items() if k != 'ruling'} for st in statics]
        for label in BATCH:
            with self.subTest(card=label):
                p, d, r = printed[label], self.e.cards[self.C(label)], rust[label]
                self.assertEqual((d['cost'], d['inkable'], d['type'], d['colors']), (p['cost'], p['inkable'], p['type'], p['colors']))
                self.assertEqual(d['classifications'], p['subtypes'])
                if p['type'] == 'Character':
                    self.assertEqual((d['strength'], d['willpower'], d['lore']), (p['strength'], p['willpower'], p['lore']))
                if p['type'] == 'Location':
                    self.assertEqual((d['willpower'], d['lore'], d['move_cost']), (p['willpower'], p['lore'], p['move_cost']))
                printed_keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(d['keywords'], printed_keywords)
                # Both engines read the same compiled program (Rust: executable.min.json); only metadata differs.
                self.assertEqual((r['type'], r['keywords']), (p['type'], printed_keywords))
                self.assertEqual(r['effects'], strip(d['effects']))
                self.assertEqual(r['statics'], strip_statics(d['statics']))
                self.assertEqual(sorted(r['printed_names']), sorted(d['names']))

    def test_shift_cards_shift_onto_the_names_their_reminder_text_gives(self):
        # Shift N (8.10): "play this on top of one of your characters named X". 5.2.6.1: Lilo & Stitch has three names.
        expected = {'Li Shang - Valiant Leader': ['Li Shang'], 'Lilo & Stitch - Fun-Loving Friends': ['Lilo', 'Stitch'],
                    'Lilo - Rock Star': ['Lilo'], 'Luisa Madrigal - Confident Climber': ['Luisa Madrigal'],
                    'Lyle Tiberius Rourke - Crystallized Commander': ['Lyle Tiberius Rourke']}
        for label, names in expected.items():
            with self.subTest(card=label):
                self.assertEqual(sorted(self.e.cards[self.C(label)]['shift_names']), names)
        self.assertEqual(sorted(self.e.cards[self.C('Lilo & Stitch - Fun-Loving Friends')]['names']), ['Lilo', 'Lilo & Stitch', 'Stitch'])

    def test_vanilla_and_keyword_only_cards_have_no_other_abilities(self):
        for label in ['Li Shang - Imperial Captain', 'Li Shang - Seasoned Strategist', 'Li Shang - Solemn Son',
                      'Li Shang - Valiant Leader', 'Lilo & Stitch - Fun-Loving Friends', 'Lilo - Patient Weaver',
                      'Louie - Chill Nephew', 'Luisa Madrigal - Magically Strong One', 'Luisa Madrigal - Pushing Through',
                      'Lumpy - Playful Heffalump']:
            with self.subTest(card=label):
                d = self.e.cards[self.C(label)]
                self.assertEqual((d['effects'], d['statics']), ([], []))

    # ---- Leviathan's Lair - Dangerous Ground ---------------------------------------------------
    def test_leviathans_lair_lost_to_the_dunes_each_opponent_chooses_and_banishes_one_of_their_characters(self):
        # "When this location is banished, each opponent chooses and banishes one of their characters." The trigger is the
        # Lair controller's (p1); "each opponent" is p0, who chooses among p0's own characters (1.4.3, 6.1.3). Ward only
        # stops opponents choosing (8.15.1), so p0 may pick his own Ward character.
        lair = self.C("Leviathan's Lair - Dangerous Ground")
        s = self.scenario(boards=[[self.SOLDIERS, self.FRED, self.WARD], [lair, self.RAVEN]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='challenge', source=1, target=4)       # 5 damage banishes the 4-willpower Lair
        s = self.pick(s, kind='resolve')
        self.assertEqual(s.selection['player'], 0)
        self.assertEqual(sorted(a['target'] for a in self.kinds(s, 'vm_choose')), [1, 2, 3])
        s = self.pick(s, kind='vm_choose', target=3)
        self.assertEqual((self.board(s, 0), self.board(s, 1)),
                         (['Card Soldiers - Full Deck', 'Donald Duck - Nephew Fred'], ['Diablo - Watchful Raven']))
        self.assertEqual(self.labels(s.players[0].discard), ['Aladdin - Prince Ali'])
        # Banished by its own player's effect while the opponent has no characters: nothing to banish (1.7.7).
        s = self.scenario(hands=[[], [self.C('Freeze the Vine')]], boards=[[], [lair, self.RAVEN]], ink=(0, 4),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s.active = 1
        s = self.drain(self.play(s, 0))
        self.assertEqual((self.board(s, 0), self.board(s, 1)), ([], ['Diablo - Watchful Raven']))
        self.assertIn("Leviathan's Lair - Dangerous Ground", self.labels(s.players[1].discard))

    # ---- Lexington (both versions) -----------------------------------------------------------
    def test_lexington_stone_by_day_cant_ready_while_you_have_3_or_more_cards_in_hand(self):
        # "If you have 3 or more cards in your hand, this character can't ready." Checked when he would ready: the Ready
        # step (3.2.1.1) comes before the Draw step, and a ready effect is also blocked (1.2.2). Only your hand counts.
        flier, small = self.C('Lexington - Fearless Flier'), self.C('Lexington - Small in Stature')
        exerted = lambda cid: {'card': cid, 'ready': False, 'dry': True}
        for hand, readies in ((2, True), (3, False)):
            s = self.scenario(hands=[[self.DISTRACT] * hand, [self.DISTRACT] * 5], boards=[[exerted(flier), exerted(small),
                              exerted(self.FRED)], []], decks=[[self.DISTRACT] * 5, [self.DISTRACT] * 5])
            s = self.end_turn(self.end_turn(s))
            self.assertEqual([b.ready for b in s.players[0].board], [readies, readies, True])
        great = self.C("It's Gonna Be Great!")                       # "Ready chosen character. They can't quest ..."
        for hand, readies in (([great] + [self.DISTRACT] * 3, False), ([great, self.DISTRACT], True)):
            s = self.scenario(hands=[hand, []], boards=[[exerted(flier)], []], ink=(2, 0),
                              decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
            s = self.drain(self.pick(self.play(s, 0), kind='resolve_action', target=1))
            self.assertEqual(self.card(s, 1).ready, readies)
        s = self.scenario(boards=[[flier, small], []])
        self.assertEqual((self.kw(s, 1), self.kw(s, 2)), ({'Evasive': 1}, {'Alert': 1}))

    # ---- Like a Bird in the Sky --------------------------------------------------------------
    def test_like_a_bird_in_the_sky_gives_chosen_character_plus_1_lore_and_evasive_until_start_of_your_next_turn(self):
        # Song sung by a cost-2+ character (5.4.4); "Chosen character" of either player, not an opposing Ward one
        # (8.15.1); lasts through the opponent's turn and ends at the start of your next turn (6.1.13.3).
        s = self.scenario(hands=[[self.C('Like a Bird in the Sky')], []], boards=[[self.RAVEN, self.FRED], [self.BAGHEERA, self.WARD]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='sing', source=1)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2, 3])
        s = self.pick(s, kind='resolve_action', target=3)
        self.assertEqual((self.lore(s, 3), self.kw(s, 3)), (2, {'Evasive': 1}))
        s = self.end_turn(s)
        self.assertEqual((self.lore(s, 3), self.kw(s, 3)), (2, {'Evasive': 1}))
        s = self.end_turn(s)
        self.assertEqual((self.lore(s, 3), self.kw(s, 3)), (1, {}))

    # ---- Lilo & Stitch - Fun-Loving Friends --------------------------------------------------
    def test_lilo_and_stitch_shifts_onto_lilo_or_stitch_and_is_named_both(self):
        # Shift 3 onto "one of your characters named Lilo or Stitch" (8.10); 5.2.6.1: the card is named "Lilo", "Stitch"
        # and "Lilo & Stitch", so Lilo - Snow Artist's "a character named Stitch" sees it.
        ls = self.C('Lilo & Stitch - Fun-Loving Friends')
        for base in ['Lilo - Patient Weaver', 'Stitch - Rock Star']:
            s = self.scenario(hands=[[ls], []], boards=[[self.C(base)], []], ink=(3, 0))
            self.assertTrue(self.has(s, kind='shift', source=1))
        s = self.scenario(hands=[[ls], []], boards=[[self.FRED], []], ink=(3, 0))
        self.assertFalse(self.has(s, kind='shift'))
        s = self.scenario(boards=[[self.C('Lilo - Snow Artist'), ls], []])
        self.assertEqual(self.lore(s, 1), 2)
        self.assertEqual(self.kw(s, 2), {'Shift': 3, 'Resist': 1, 'Support': 1})

    # ---- Lilo - Best Explorer Ever -----------------------------------------------------------
    def test_lilo_best_explorer_come_on_people_gives_your_other_characters_challenger_2_this_turn(self):
        # "your other characters gain Challenger +2 this turn": applied to the characters in play as it resolves
        # (6.4.2.2), not Lilo (6.1.6), not a character played afterwards, gone at the end of the turn (6.1.13.4).
        s = self.scenario(hands=[[self.C('Lilo - Best Explorer Ever'), self.FRED], []], boards=[[self.RAVEN], [self.BAGHEERA]],
                          ink=(4, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.drain(self.accept(self.play(s, 0)))
        s = self.drain(self.play(s, 0))
        self.assertEqual((self.kw(s, 1), self.kw(s, 3), self.kw(s, 4), self.kw(s, 2)), ({'Challenger': 2}, {}, {}, {}))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1), {})

    def test_lilo_best_explorer_go_get_em_chosen_alien_gains_challenger_2_and_can_challenge_ready_characters(self):
        # "Whenever this character quests, chosen Alien character gains Challenger +2 and 'This character can challenge
        # ready characters' this turn." Mandatory; any player's Alien, not an opposing Ward one; with no Alien, no effect.
        alien = self.C('Stitch - Alien Dancer')
        s = self.scenario(boards=[[self.C('Lilo - Best Explorer Ever'), alien, self.FRED], [alien, self.SOLDIERS]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        base = self.strength(s, 2)                                     # Stitch - Alien Dancer: 2/3 vanilla Alien
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(sorted(a['target'] for a in self.kinds(s, 'resolve')), [2, 4])
        self.assertFalse(any(a.get('skip') for a in self.legal(s)))
        s = self.drain(self.pick(s, kind='resolve', target=2))
        self.assertEqual(self.kw(s, 2).get('Challenger'), 2)
        self.assertEqual(sorted(a['target'] for a in self.kinds(s, 'challenge') if a['source'] == 2), [4, 5])
        self.assertFalse(any(a['source'] == 3 for a in self.kinds(s, 'challenge')))     # Fred can't hit ready ones
        s = self.drain(self.pick(s, kind='challenge', source=2, target=5))
        self.assertEqual(self.damage(s, 5), base + 2)                  # Card Soldiers (5/5) takes 2 + 2
        s = self.scenario(boards=[[self.C('Lilo - Best Explorer Ever'), self.FRED], [self.BAGHEERA]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='quest', source=1)
        self.assertEqual(self.legal(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}])

    # ---- Lilo - Bundled Up -------------------------------------------------------------------
    def test_lilo_bundled_up_extra_layers_prevents_the_first_damage_she_would_take_each_opponent_turn(self):
        # "During each opponent's turn, the first time this character would take damage, she takes no damage instead."
        # Replacement effect (6.5); "takes damage whenever damage is placed on it, by any means" (1.9.3), so moved damage
        # counts; damage reduced to 0 by Resist is not taken (1.9.5), so it does not use her up; resets each opponent turn.
        lilo = self.C('Lilo - Bundled Up')
        exerted = lambda cid: {'card': cid, 'ready': False, 'dry': True}
        s = self.scenario(boards=[[self.FRED, self.RAVEN], [exerted(lilo)]], decks=[[self.DISTRACT] * 5, [self.DISTRACT] * 5])
        s = self.drain(self.pick(s, kind='challenge', source=1, target=3))
        self.assertEqual(self.damage(s, 3), 0)                          # first damage this turn: prevented
        s = self.end_turn(self.drain(self.pick(self.end_turn(s), kind='quest', source=3)))
        s = self.drain(self.pick(s, kind='challenge', source=1, target=3))
        self.assertEqual(self.damage(s, 3), 0)                          # a new opponent turn: prevented again
        s = self.drain(self.pick(s, kind='challenge', source=2, target=3))
        self.assertEqual(self.labels(s.players[1].discard), ['Lilo - Bundled Up'])   # second time: 3 damage banishes her
        # Damage moved onto her during the opponent's turn is prevented; the source loses it all the same (1.9.2.4).
        s = self.scenario(hands=[[self.C('Lumpy - Hunny Druid')], []], boards=[[{'card': self.RAVEN, 'damage': 2}], [exerted(lilo)]],
                          ink=(5, 0), decks=[[self.DISTRACT] * 5, [self.DISTRACT] * 5])
        s = self.drain(self.pick(self.play(s, 0), kind='resolve', target=1, to_target=2, amount=2))
        self.assertEqual((self.damage(s, 1), self.damage(s, 2)), (0, 0))
        # Resist +2 (Lord Macintosh) reduces Fred's 2 to 0: no damage taken, so Raven's 1 is the one prevented.
        s = self.scenario(hands=[[], [self.C('Lord Macintosh - Wiry and High-Strung')]], boards=[[self.FRED, self.RAVEN], [exerted(lilo)]],
                          ink=(0, 4), decks=[[self.DISTRACT] * 5, [self.DISTRACT] * 5])
        s.active = 1
        s = self.drain(self.pick(self.play(s, 0, exerted=True), kind='vm_target', target=3))
        s = self.end_turn(s)
        s = self.drain(self.pick(s, kind='challenge', source=1, target=3))
        s = self.drain(self.pick(s, kind='challenge', source=2, target=3))
        self.assertEqual(self.damage(s, 3), 0)
        # During her own turn she takes damage normally.
        s = self.scenario(boards=[[lilo], [exerted(self.FRED)]], decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual(self.labels(s.players[0].discard), ['Lilo - Bundled Up'])

    # ---- Lilo - Rock Star --------------------------------------------------------------------
    def test_lilo_rock_star_ill_count_you_in_may_play_a_cost_2_or_less_character_from_discard_for_free(self):
        # "Whenever this character quests, you may play a character with cost 2 or less from your discard for free."
        # Only characters of cost <= 2 in your own discard (6.1.3.1); free means no ink and no Shift (6.1.7); may (6.1.4).
        rock = self.C('Lilo - Rock Star')
        s = self.scenario(boards=[[rock], []], decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3],
                          discards=[[self.FRED, self.RAVEN, self.BAGHEERA, self.DISTRACT], [self.RAVEN]])
        s = self.pick(s, kind='quest', source=1)
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        s = self.accept(s)
        self.assertEqual(self.legal(s), [{'kind': 'vm_play_free', 'index': 0, 'exerted': False},
                                         {'kind': 'vm_play_free', 'index': 1, 'exerted': False}])
        s = self.drain(self.pick(s, kind='vm_play_free', index=1))
        self.assertEqual(self.board(s, 0), ['Lilo - Rock Star', 'Diablo - Watchful Raven'])
        self.assertEqual(self.labels(s.players[0].discard), ['Donald Duck - Nephew Fred', 'Bagheera - Cautious Explorer', 'Distract'])
        self.assertEqual((s.players[0].ready_ink, s.players[0].lore), (0, 2))

    # ---- Lilo - Snow Artist ------------------------------------------------------------------
    def test_lilo_snow_artist_creative_inspiration_plus_1_lore_while_you_have_a_character_named_stitch(self):
        # "While you have a character named Stitch in play, this character gets +1 lore" (6.1.13.5): yours only, and
        # Lilo & Stitch is named Stitch (5.2.6.1).
        snow, stitch = self.C('Lilo - Snow Artist'), self.C('Stitch - Alien Dancer')
        for boards, lore in (([[snow], []], 1), ([[snow, stitch], []], 2), ([[snow], [stitch]], 1),
                             ([[snow, self.C('Lilo & Stitch - Fun-Loving Friends')], []], 2)):
            s = self.scenario(boards=boards)
            self.assertEqual(self.lore(s, 1), lore)
        s = self.scenario(boards=[[snow, stitch], []])
        s.players[0].board.pop(1)
        self.assertEqual(self.lore(s, 1), 1)

    # ---- Ling - Snow Warrior -----------------------------------------------------------------
    def test_ling_building_muscles_pays_1_ink_for_chosen_character_plus_1_strength_this_turn(self):
        # "1 ink - Chosen character gets +1 strength this turn." No exert in the cost, so usable the turn she is played
        # and while exerted (6.3.1.1); repeatable; ink paid in full (1.5.3); opposing Ward excluded (8.15.1).
        ling = self.C('Ling - Snow Warrior')
        s = self.scenario(hands=[[ling], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], ink=(4, 0),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s, 0)
        s = self.pick(s, kind='activate', source=4)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2, 4])
        s = self.drain(self.pick(s, kind='resolve_action', target=2))
        self.assertEqual((self.strength(s, 2), s.players[0].ready_ink), (4, 0))
        self.assertFalse(self.has(s, kind='activate'))                  # no ink left
        s = self.scenario(boards=[[{'card': ling, 'ready': False, 'dry': True}], []], ink=(2, 0),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        for _ in range(2):
            s = self.drain(self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action', target=1))
        self.assertEqual(self.strength(s, 1), 4)
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 1), 2)

    # ---- Lionheart - Cleaning Up the City ------------------------------------------------------
    def test_lionheart_civic_duty_pays_6_ink_to_remove_all_damage_from_chosen_character_or_location(self):
        # "6 ink - Remove all damage from chosen character or location": either player's, not an opposing Ward character
        # (8.15.1); needs all 6 ink (1.5.3); no exert, so usable the turn he is played (6.3.1.1).
        lionheart, tundratown = self.C('Lionheart - Cleaning Up the City'), self.C('Zootopia - Tundratown')
        s = self.scenario(boards=[[lionheart, {'card': self.FRED, 'damage': 1}, {'card': tundratown, 'damage': 2}],
                                  [{'card': self.RAVEN, 'damage': 2}, {'card': self.WARD, 'damage': 1}]], ink=(6, 0))
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2, 3, 4])
        done = self.drain(self.pick(s, kind='resolve_action', target=3))
        self.assertEqual((self.damage(done, 3), done.players[0].ready_ink), (0, 0))
        done = self.drain(self.pick(s, kind='resolve_action', target=4))
        self.assertEqual(self.damage(done, 4), 0)
        s = self.scenario(boards=[[lionheart, {'card': self.FRED, 'damage': 1}], []], ink=(5, 0))
        self.assertFalse(self.has(s, kind='activate'))
        s = self.scenario(hands=[[lionheart], []], boards=[[{'card': self.FRED, 'damage': 1}], []], ink=(10, 0))
        s = self.play(s, 0)
        self.assertTrue(self.has(s, kind='activate', source=2))

    # ---- Lionheart - Incumbent Mayor -----------------------------------------------------------
    def test_lionheart_incumbent_mayor_approval_rating_up_to_2_chosen_characters_get_plus_1_lore_this_turn(self):
        # "up to 2 chosen characters get +1 lore this turn": 0, 1 or 2 different characters (6.1.3), either player's,
        # not an opposing Ward one (8.15.1). Bodyguard: may enter play exerted (8.3.2).
        mayor = self.C('Lionheart - Incumbent Mayor')
        s = self.scenario(hands=[[mayor], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], ink=(6, 0),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        self.assertTrue(self.has(s, kind='play', index=0, exerted=True))
        s = self.pick(self.play(s, 0), kind='resolve')
        self.assertEqual(sorted(a['target'] for a in self.kinds(s, 'vm_choose')), [1, 2, 4])
        self.assertTrue(self.has(s, kind='vm_choose_finish'))
        s = self.pick(self.pick(s, kind='vm_choose', target=1), kind='vm_choose', target=2)
        s = self.drain(s)
        self.assertEqual((self.lore(s, 1), self.lore(s, 2), self.lore(s, 4)), (2, 3, 2))
        s = self.end_turn(s)
        self.assertEqual((self.lore(s, 1), self.lore(s, 2)), (1, 2))

    # ---- Liquidator - Iced Over -----------------------------------------------------------------
    def test_liquidator_underdog_costs_1_less_on_your_first_turn_only_if_you_are_not_the_first_player(self):
        # "If this is your first turn and you're not the first player, you pay 1 ink less" (6.1.16.2). Reckless (8.7).
        liquidator = self.C('Liquidator - Iced Over')
        for turn, active, starting, ink, playable in ((2, 1, 0, 1, True), (1, 0, 0, 1, False), (4, 1, 0, 1, False),
                                                      (1, 1, 1, 1, False), (1, 0, 0, 2, True)):
            s = self.scenario(hands=[[liquidator], [liquidator]], ink=(ink, ink))
            s.turn, s.active, s.starting_player = turn, active, starting
            self.assertEqual(self.has(s, kind='play', index=0), playable, (turn, active, starting, ink))
        s = self.scenario(hands=[[], [liquidator]], ink=(0, 2))
        s.turn, s.active = 2, 1
        s = self.play(s, 0)
        self.assertEqual(s.players[1].ready_ink, 1)
        self.assertEqual(self.e.cards[liquidator]['keywords'], {'Reckless': 1})

    # ---- Little John - Impermanent Outlaw -------------------------------------------------------
    def test_little_john_impermanent_outlaw_ready_to_rassle_readies_him_whenever_you_put_a_card_under_him(self):
        # Boost 3 (8.4.1: pay 3 ink, top card facedown under him) then "Whenever you put a card under this character,
        # ready him." Readied, he can quest again (4.5.1 has no once-per-turn limit). 2 ink can't pay Boost 3 (1.5.3).
        lj = self.C('Little John - Impermanent Outlaw')
        s = self.scenario(boards=[[lj], []], ink=(3, 0), decks=[[self.DISTRACT, self.RAVEN], [self.DISTRACT] * 3])
        s = self.drain(self.pick(s, kind='quest', source=1))
        self.assertFalse(self.card(s, 1).ready)
        s = self.drain(self.pick(s, kind='boost', source=1))
        self.assertEqual((self.card(s, 1).ready, len(self.card(s, 1).under)), (True, 1))
        self.assertTrue(self.has(s, kind='quest', source=1))
        s = self.scenario(boards=[[lj], []], ink=(2, 0), decks=[[self.DISTRACT], [self.DISTRACT]])
        self.assertFalse(self.has(s, kind='boost'))

    # ---- Little John - Sir Reginald -------------------------------------------------------------
    def test_little_john_sir_reginald_choose_one_hero_resist_2_this_turn_or_2_damage_to_chosen_villain(self):
        # "choose one: - Chosen Hero character gains Resist +2 this turn. - Deal 2 damage to chosen Villain character."
        # Each mode works when it has a legal target (either player's Hero/Villain; opposing Ward excluded, 8.15.1).
        # Not pinned here: a mode with no legal target can't be chosen (decision 4; lab b98c20f, A09;
        # rules_tests/test_port_a09.py pins it; see data/audit-notes/17.json).
        hero, villain, ward_villain = (self.C('Buzz Lightyear - Space Ranger'), self.C('Black Heron - Real Bad Egg'),
                                       self.C('Hades - Meticulous Schemer'))
        s = self.scenario(hands=[[self.C('Little John - Sir Reginald')], []], boards=[[hero, villain], [villain, self.WARD, ward_villain]],
                          ink=(2, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(self.play(s, 0), kind='resolve')
        self.assertEqual(sorted(a['index'] for a in self.kinds(s, 'vm_branch')), [0, 1])
        resist = self.pick(s, kind='vm_branch', index=0)
        self.assertEqual([a['target'] for a in self.legal(resist)], [1])      # opposing Aladdin is a Hero with Ward
        resist = self.drain(self.pick(resist, kind='vm_target', target=1))
        self.assertEqual(self.kw(resist, 1), {'Resist': 2})
        self.assertEqual(self.kw(self.end_turn(resist), 1), {})
        hit = self.pick(s, kind='vm_branch', index=1)
        self.assertEqual(sorted(a['target'] for a in self.legal(hit)), [2, 3])
        hit = self.drain(self.pick(hit, kind='vm_target', target=3))
        self.assertEqual((self.damage(hit, 3), self.damage(hit, 5)), (2, 0))

    # ---- Lonely Grave --------------------------------------------------------------------------
    def test_lonely_grave_haunting_presence_exert_and_banish_one_of_yours_to_put_top_card_under_a_boost_card(self):
        # "exert, Banish chosen character of yours - Put the top card of your deck facedown under one of your characters
        # or locations with Boost." Both costs must be payable (1.5.3): no own character, no use; usable the turn played
        # (6.3.1.2). The card put under triggers Little John's "Whenever you put a card under this character".
        grave, lj = self.C('Lonely Grave'), self.C('Little John - Impermanent Outlaw')
        office = self.C("Scrooge's Counting House - Ebenezer's Office")          # location with Boost
        s = self.scenario(boards=[[grave, {'card': lj, 'ready': False, 'dry': True}, self.FRED], [self.RAVEN]],
                          decks=[[self.DISTRACT, self.RAVEN], [self.DISTRACT] * 3])
        self.assertEqual(sorted(a['extra_costs'][0]['values'] for a in self.kinds(s, 'activate')), [[2], [3]])  # never p1's
        s = self.drain(self.e.step(s, {'kind': 'activate', 'source': 1, 'effect': 0, 'extra_costs': [{'kind': 'banish', 'values': [3]}]}))
        self.assertEqual(self.labels(s.players[0].discard), ['Donald Duck - Nephew Fred'])
        self.assertEqual((len(self.card(s, 2).under), self.card(s, 2).ready, self.card(s, 1).ready), (1, True, False))
        self.assertEqual(self.labels(s.players[0].deck), ['Diablo - Watchful Raven'])
        s = self.scenario(boards=[[grave, lj, office, self.FRED], []], decks=[[self.DISTRACT], [self.DISTRACT]])
        s = self.e.step(s, {'kind': 'activate', 'source': 1, 'effect': 0, 'extra_costs': [{'kind': 'banish', 'values': [4]}]})
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [2, 3])
        s = self.drain(self.pick(s, kind='resolve_action', target=3))
        self.assertEqual(len(self.card(s, 3).under), 1)
        self.assertFalse(self.has(self.scenario(boards=[[grave], [self.FRED]], decks=[[self.DISTRACT], []]), kind='activate'))
        self.assertFalse(self.has(self.scenario(boards=[[{'card': grave, 'ready': False}, lj], []], decks=[[self.DISTRACT], []]),
                                  kind='activate'))
        s = self.drain(self.play(self.scenario(hands=[[grave], []], boards=[[lj, self.FRED], []], ink=(1, 0),
                                               decks=[[self.DISTRACT], []]), 0))
        self.assertTrue(self.has(s, kind='activate', source=3))

    # ---- Look What You've Done --------------------------------------------------------------------
    def test_look_what_youve_done_deals_2_damage_to_chosen_character(self):
        # First sentence only: "Deal 2 damage to chosen character" (either player's; opposing Ward excluded, 8.15.1).
        # The discard trigger is NOT pinned: it was missing from the compiled program at the audit (fixed by main
        # 4b385be, RULES-CHECK B26; see data/audit-notes/17.json).
        s = self.scenario(hands=[[self.C("Look What You've Done")], []], boards=[[self.FRED], [self.BAGHEERA, self.WARD]],
                          ink=(2, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s, 0)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2])
        s = self.pick(s, kind='resolve_action', target=2)
        while s.selection or s.bag or not self.has(s, kind='end'):
            s = self.e.step(s, self.legal(s)[0])
        self.assertEqual((self.damage(s, 2), self.damage(s, 3), s.players[0].ready_ink), (2, 0, 0))
        self.assertEqual(self.labels(s.players[0].discard), ["Look What You've Done"])

    # ---- Look at This Family ----------------------------------------------------------------------
    def test_look_at_this_family_sing_together_7_reveal_up_to_2_characters_from_top_5_rest_on_bottom(self):
        # Sing Together 7 (8.12): ready characters with total cost 7+; a total of 6 can't. "Look at the top 5 ... You may
        # reveal up to 2 character cards and put them into your hand. Put the rest on the bottom ... in any order"
        # (6.1.14.1: only from the five looked at; the sixth card stays on top).
        family = self.C('Look at This Family')
        s = self.scenario(hands=[[family], []], boards=[[self.SOLDIERS, self.FRED], []], decks=[[self.FRED], []])
        self.assertFalse(self.has(s, kind='begin_singing'))
        s = self.scenario(hands=[[family], []], boards=[[self.SOLDIERS, self.RAVEN, self.FRED], []],
                          decks=[[self.FRED, self.DISTRACT, self.RAVEN, self.MIRROR, self.BAGHEERA, self.SOLDIERS], [self.DISTRACT]])
        s = self.pick(s, kind='begin_singing', index=0)
        s = self.pick(self.pick(s, kind='choose_singer', source=1), kind='choose_singer', source=2)
        s = self.pick(self.pick(s, kind='finish_singing'), kind='resolve_action')
        self.assertEqual(sorted(a['index'] for a in self.kinds(s, 'vm_look_take')), [0, 2, 4])   # the three characters
        self.assertTrue(self.has(s, kind='vm_look_finish'))
        s = self.pick(self.pick(s, kind='vm_look_take', index=0), kind='vm_look_take', index=1)
        self.assertFalse(self.kinds(s, 'vm_look_take'))                                          # at most 2
        s = self.drain(s)
        while self.kinds(s, 'vm_look_order'):
            s = self.e.step(s, self.kinds(s, 'vm_look_order')[0])
        self.assertEqual(self.labels(s.players[0].hand), ['Donald Duck - Nephew Fred', 'Diablo - Watchful Raven'])
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Card Soldiers - Full Deck')
        self.assertEqual(sorted(self.labels(s.players[0].deck)[1:]), ['Bagheera - Cautious Explorer', 'Distract', 'Magic Mirror'])
        self.assertEqual((self.card(s, 1).ready, self.card(s, 2).ready, self.card(s, 3).ready), (False, False, True))

    # ---- Lord Dingwall / Lord MacGuffin / Lord Macintosh ------------------------------------------
    def test_lord_dingwall_fightin_talk_may_enter_exerted_to_give_chosen_character_challenger_3_this_turn(self):
        # "[A] to [B]" (6.1.5.1): entering exerted pays for the effect; chosen character of either player (himself too,
        # 6.1.6; not an opposing Ward one); Challenger +3 applies only while challenging (8.5.1) and only this turn.
        dingwall, mayor = self.C('Lord Dingwall - Bullheaded'), self.C('Lionheart - Incumbent Mayor')
        s = self.scenario(hands=[[dingwall], []], boards=[[self.FRED], [{'card': mayor, 'ready': False, 'dry': True}, self.WARD]],
                          ink=(5, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        ready = self.drain(self.play(s, 0, exerted=False))
        self.assertEqual((self.card(ready, 4).ready, self.kw(ready, 1)), (True, {}))
        s = self.play(s, 0, exerted=True)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2, 4])
        s = self.drain(self.pick(s, kind='vm_target', target=1))
        self.assertEqual((self.card(s, 4).ready, self.kw(s, 1), self.strength(s, 1)), (False, {'Challenger': 3}, 2))
        s = self.drain(self.pick(s, kind='challenge', source=1, target=2))
        self.assertEqual(self.damage(s, 2), 5)                                   # 2 + 3 while challenging
        s = self.end_turn(s)
        self.assertNotIn('Donald Duck - Nephew Fred', self.board(s, 0))          # Fred (2/2) took 4 from the Mayor

    def test_lord_macguffin_wait_for_it_may_enter_exerted_to_deal_3_damage_to_chosen_damaged_character(self):
        # "[A] to [B]": chosen damaged character of either player (limiter, 6.1.3.1), not an opposing Ward one; with no
        # damaged character he may still enter exerted and [B] has no legal choice (1.7.7).
        macguffin = self.C('Lord MacGuffin - Clever Swordsman')
        s = self.scenario(hands=[[macguffin], []], boards=[[{'card': self.FRED, 'damage': 1}],
                          [{'card': self.SOLDIERS, 'damage': 1}, self.RAVEN, {'card': self.WARD, 'damage': 1}]], ink=(5, 0),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s, 0, exerted=True)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2])
        s = self.drain(self.pick(s, kind='vm_target', target=2))
        self.assertEqual((self.damage(s, 2), self.card(s, 5).ready), (4, False))
        s = self.scenario(hands=[[macguffin], []], boards=[[self.FRED], [self.SOLDIERS]], ink=(5, 0))
        s = self.play(s, 0, exerted=True)
        self.assertEqual(self.legal(s), [{'kind': 'vm_target', 'no_target': True}])

    def test_lord_macintosh_tough_it_out_may_enter_exerted_to_give_chosen_character_resist_2_until_your_next_turn(self):
        # "[A] to [B]": chosen character of either player gains Resist +2 until the start of your next turn (6.1.13.3).
        macintosh = self.C('Lord Macintosh - Wiry and High-Strung')
        s = self.scenario(hands=[[macintosh], []], boards=[[self.FRED], [self.RAVEN, self.WARD]], ink=(4, 0),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s, 0, exerted=True)
        self.assertEqual(sorted(a['target'] for a in self.legal(s)), [1, 2, 4])
        s = self.drain(self.pick(s, kind='vm_target', target=1))
        self.assertEqual((self.kw(s, 1), self.card(s, 4).ready), ({'Resist': 2}, False))
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1), {'Resist': 2})
        s = self.drain(self.pick(s, kind='challenge', source=2, target=4))       # Raven (3) into exerted Macintosh
        self.assertEqual(self.damage(s, 4), 3)                                   # only Fred has Resist
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 1), {})

    # ---- Lost in the Woods -------------------------------------------------------------------------
    def test_lost_in_the_woods_all_opposing_characters_get_minus_2_strength_until_start_of_your_next_turn(self):
        # Song for cost 4+ singers. No choice, so Ward characters are affected (8.15.2); applied to the opposing
        # characters in play as it resolves (6.4.2.2): one played afterwards isn't; ends at your next turn (6.1.13.3).
        s = self.scenario(hands=[[self.C('Lost in the Woods')], [self.FRED]], boards=[[self.SOLDIERS, self.BAGHEERA], [self.RAVEN, self.WARD]],
                          ink=(0, 1), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        self.assertEqual([a['source'] for a in self.kinds(s, 'sing')], [1])      # Bagheera (cost 3) can't sing it
        s = self.drain(self.pick(s, kind='sing', source=1))
        self.assertEqual((self.strength(s, 3), self.strength(s, 4), self.strength(s, 1), self.strength(s, 2)), (1, 0, 5, 4))
        s = self.end_turn(s)
        s = self.drain(self.play(s, 0))
        fred = [b.uid for b in s.players[1].board if self.e.cards[b.card]['label'] == 'Donald Duck - Nephew Fred'][0]
        self.assertEqual(self.strength(s, fred), 2)
        s = self.drain(self.pick(s, kind='challenge', source=4, target=1))       # Aladdin (0) into exerted Card Soldiers
        self.assertEqual(self.damage(s, 1), 0)
        s = self.end_turn(s)
        self.assertEqual(self.strength(s, 3), 3)                                 # Raven back to 3 at your next turn

    # ---- Luisa Madrigal - Confident Climber ----------------------------------------------------------
    def test_luisa_confident_climber_i_can_take_it_moves_1_damage_to_her_then_all_of_it_out_at_3_or_more(self):
        # "1 ink - Move up to 1 damage from chosen character of yours to this character. Then, if this character has 3 or
        # more damage, move all damage from this character to chosen opposing character." Sequential sentences (6.1.2),
        # the "if" checked after the first move; destination not an opposing Ward character; 0 ink can't pay (1.5.3).
        luisa = self.C('Luisa Madrigal - Confident Climber')
        s = self.scenario(boards=[[{'card': luisa, 'damage': 2}, {'card': self.RAVEN, 'damage': 1}], [self.SOLDIERS, self.WARD]],
                          ink=(2, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='activate', source=1)
        self.assertEqual({(a['target'], a['to_target'], a['amount']) for a in self.legal(s)}, {(2, 1, 0), (2, 1, 1)})
        s = self.pick(s, kind='resolve_action', target=2, amount=1)
        self.assertEqual(self.legal(s), [{'kind': 'vm_target', 'target': 1, 'to_target': 3, 'amount': 3}])
        s = self.drain(s)
        self.assertEqual((self.damage(s, 1), self.damage(s, 2), self.damage(s, 3), self.damage(s, 4)), (0, 0, 3, 0))
        s = self.scenario(boards=[[{'card': luisa, 'damage': 1}, {'card': self.RAVEN, 'damage': 1}], [self.SOLDIERS]], ink=(1, 0),
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.drain(self.pick(self.pick(s, kind='activate', source=1), kind='resolve_action', target=2, amount=1))
        self.assertEqual((self.damage(s, 1), self.damage(s, 3)), (2, 0))         # 2 < 3: nothing moves out
        s = self.scenario(boards=[[{'card': luisa, 'damage': 3}], [self.SOLDIERS]], ink=(0, 0))
        self.assertFalse(self.has(s, kind='activate'))

    # ---- Luisa Madrigal - No Pressure ---------------------------------------------------------------
    def test_luisa_no_pressure_shoulder_the_burden_may_move_up_to_3_damage_from_chosen_character_to_her(self):
        # "Whenever this character quests, you may move up to 3 damage from chosen character to this character": either
        # player's character (not an opposing Ward one), 0 to min(3, its damage); may (6.1.4).
        luisa = self.C('Luisa Madrigal - No Pressure')
        s = self.scenario(boards=[[luisa, {'card': self.RAVEN, 'damage': 2}], [{'card': self.SOLDIERS, 'damage': 4}, {'card': self.WARD, 'damage': 1}]],
                          decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.pick(s, kind='quest', source=1)
        options = {(a['target'], a['amount']) for a in self.kinds(s, 'resolve') if not a.get('skip')}
        self.assertEqual(options, {(2, 0), (2, 1), (2, 2), (3, 0), (3, 1), (3, 2), (3, 3)})
        self.assertEqual({a['to_target'] for a in self.kinds(s, 'resolve') if not a.get('skip')}, {1})
        moved = self.drain(self.pick(s, kind='resolve', target=3, amount=3))
        self.assertEqual((self.damage(moved, 1), self.damage(moved, 3)), (3, 1))
        declined = self.drain(self.pick(s, kind='resolve', skip=True))
        self.assertEqual((self.damage(declined, 1), self.damage(declined, 3)), (0, 4))

    # ---- Lumiere - Fiery Friend --------------------------------------------------------------------
    def test_lumiere_fervent_address_your_other_characters_get_plus_1_strength(self):
        # Static from a card in play (6.4.2.3): your other characters (6.1.6), including ones played later; ends when he
        # leaves play; two copies buff each other.
        lumiere = self.C('Lumiere - Fiery Friend')
        s = self.scenario(boards=[[lumiere, self.FRED], [self.RAVEN]])
        self.assertEqual((self.strength(s, 1), self.strength(s, 2), self.strength(s, 3)), (2, 3, 3))
        s = self.drain(self.play(self.scenario(hands=[[self.BAGHEERA], []], boards=[[lumiere], []], ink=(3, 0)), 0))
        self.assertEqual(self.strength(s, 2), 5)
        s.players[0].board = [b for b in s.players[0].board if b.uid != 1]
        self.assertEqual(self.strength(s, 2), 4)
        s = self.scenario(boards=[[lumiere, lumiere, self.FRED], []])
        self.assertEqual((self.strength(s, 1), self.strength(s, 2), self.strength(s, 3)), (3, 3, 4))

    # ---- Lumpy - Hunny Druid -----------------------------------------------------------------------
    def test_lumpy_hunny_druid_welcome_healing_may_move_up_to_2_damage_from_chosen_character_to_chosen_opposing(self):
        # Two separate "chosen" (6.1.3): any character as the source, an opposing one as the destination, never the same
        # character (1.9.2.4); opposing Ward excluded from both (8.15.1); "up to" includes 0; may (6.1.4).
        s = self.scenario(hands=[[self.C('Lumpy - Hunny Druid')], []],
                          boards=[[{'card': self.BAGHEERA, 'damage': 3}], [{'card': self.SOLDIERS, 'damage': 2}, self.RAVEN,
                                                                          {'card': self.WARD, 'damage': 1}]],
                          ink=(5, 0), decks=[[self.DISTRACT] * 3, [self.DISTRACT] * 3])
        s = self.play(s, 0)
        options = {(a['target'], a['to_target'], a['amount']) for a in self.kinds(s, 'resolve') if not a.get('skip')}
        self.assertEqual(options, {(1, 2, 0), (1, 2, 1), (1, 2, 2), (1, 3, 0), (1, 3, 1), (1, 3, 2), (5, 2, 0), (5, 3, 0),
                                   (2, 3, 0), (2, 3, 1), (2, 3, 2), (3, 2, 0)})
        self.assertTrue(self.has(s, kind='resolve', skip=True))
        own = self.drain(self.pick(s, kind='resolve', target=1, to_target=3, amount=2))
        self.assertEqual((self.damage(own, 1), self.damage(own, 3)), (1, 2))
        theirs = self.drain(self.pick(s, kind='resolve', target=2, to_target=3, amount=2))
        self.assertEqual((self.damage(theirs, 2), self.damage(theirs, 3)), (0, 2))

    # ---- Lyle Tiberius Rourke - Adventurer for Hire ------------------------------------------------
    def test_lyle_adventurer_eye_for_value_may_draw_a_card_then_choose_and_discard_a_card(self):
        # "you may draw a card, then choose and discard a card": in order (6.1.2), the discard chosen from the hand after
        # the draw; declining the may skips both (6.1.4).
        lyle = self.C('Lyle Tiberius Rourke - Adventurer for Hire')
        s = self.scenario(hands=[[lyle, self.FRED], []], ink=(2, 0), decks=[[self.RAVEN, self.BAGHEERA], [self.DISTRACT]])
        s = self.play(s, 0)
        declined = self.drain(self.pick(s, kind='resolve', skip=True))
        self.assertEqual((self.labels(declined.players[0].hand), declined.players[0].discard), (['Donald Duck - Nephew Fred'], []))
        s = self.accept(s)
        self.assertEqual(sorted(a['indices'] for a in self.kinds(s, 'discard_choice')), [[0], [1]])
        s = self.pick(s, kind='discard_choice', indices=[0])
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)),
                         (['Diablo - Watchful Raven'], ['Donald Duck - Nephew Fred']))

    def test_lyle_adventurer_dirty_tricks_each_opponent_loses_1_lore_if_2_or_more_cards_hit_your_discard_this_turn(self):
        # "At the end of your turn, if 2 or more cards were put into your discard this turn, each opponent loses 1 lore."
        # Secondary condition checked on resolution (6.2.4); counts the whole turn and only YOUR discard (actions that
        # resolved, banished characters); two copies trigger twice; lore can't go below 0.
        lyle = self.C('Lyle Tiberius Rourke - Adventurer for Hire')
        s = self.scenario(hands=[[self.DISTRACT], []], boards=[[lyle, self.FRED], [{'card': self.RAVEN, 'ready': False, 'dry': True}]],
                          ink=(2, 0), decks=[[self.BAGHEERA] * 3, [self.DISTRACT] * 3], lore=(0, 5))
        s = self.drain(self.play(s, 0))
        one = self.pick(s, kind='end')
        self.assertEqual(self.legal(one), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.drain(self.pick(s, kind='challenge', source=2, target=3))      # Fred is banished: 2nd card
        s = self.end_turn(s)
        self.assertEqual((s.active, s.players[1].lore), (1, 4))
        # Two opposing characters banished go to the OPPONENT's discard: no lore loss.
        s = self.scenario(boards=[[lyle, self.SOLDIERS, self.BAGHEERA], [{'card': self.FRED, 'ready': False, 'dry': True}] * 2],
                          decks=[[self.BAGHEERA] * 3, [self.DISTRACT] * 3], lore=(0, 5))
        s = self.drain(self.pick(s, kind='challenge', source=2, target=4))
        s = self.drain(self.pick(s, kind='challenge', source=3, target=5))
        self.assertEqual(self.end_turn(s).players[1].lore, 5)
        # Cards discarded before Lyle entered play count ("this turn"); two copies: 1 -> 0, not below.
        s = self.scenario(hands=[[self.DISTRACT, self.DISTRACT, lyle, lyle], []], boards=[[], [self.RAVEN]], ink=(8, 0),
                          decks=[[self.BAGHEERA] * 3, [self.DISTRACT] * 3], lore=(0, 1))
        s = self.drain(self.play(s, 0))
        s = self.drain(self.play(s, 0))
        for _ in range(2):
            s = self.drain(self.pick(self.play(s, 0), kind='resolve', skip=True))
        s = self.pick(s, kind='end')
        self.assertEqual(len(self.kinds(s, 'resolve')), 2)
        self.assertEqual(self.drain(s).players[1].lore, 0)

    # ---- Lyle Tiberius Rourke - Crystallized Commander ---------------------------------------------
    def test_lyle_crystallized_commander_plans_changed_mills_2_then_may_return_an_action_costing_4_or_less(self):
        # "put the top 2 cards of your deck into your discard. Then, you may return an action card with cost 4 or less
        # from your discard to your hand." Sequential (6.1.2); any qualifying action in the discard, not only the milled
        # ones; a cost-6 action doesn't qualify; may (6.1.4). Shift 4 onto Lyle Tiberius Rourke (8.10).
        commander, pirates = self.C('Lyle Tiberius Rourke - Crystallized Commander'), self.C("A Pirate's Life")
        s = self.scenario(hands=[[commander], []], ink=(6, 0), decks=[[pirates, self.FRED, self.RAVEN], [self.DISTRACT]],
                          discards=[[self.DISTRACT], []])
        s = self.pick(self.play(s, 0), kind='resolve')
        self.assertEqual(self.labels(s.players[0].discard), ['Distract', "A Pirate's Life", 'Donald Duck - Nephew Fred'])
        self.assertEqual(self.labels(s.players[0].deck), ['Diablo - Watchful Raven'])
        kept = self.drain(self.pick(s, kind='vm_optional', accept=False))
        self.assertEqual(kept.players[0].hand, [])
        taken = self.drain(self.pick(s, kind='vm_optional', accept=True))
        self.assertEqual(self.labels(taken.players[0].hand), ['Distract'])
        s = self.scenario(hands=[[commander], []], boards=[[self.C('Lyle Tiberius Rourke - Adventurer for Hire')], []], ink=(4, 0),
                          decks=[[self.DISTRACT, self.FRED], [self.DISTRACT]])
        self.assertTrue(self.has(s, kind='shift', source=1))
        self.assertFalse(self.has(s, kind='play'))


if __name__ == '__main__':
    unittest.main()
