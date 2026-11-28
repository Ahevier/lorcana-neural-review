"""Card-by-card rules audit, batch 26 (Queen of Hearts - Impatient Traveler .. Recovered Page).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings, including the Rust engine's, are in data/audit-notes/26.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_26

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
BATCH = BATCHES / '26.txt'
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
    def soldiers(self):  # vanilla 5-cost 5/5, lore 2
        return self.c('Card Soldiers - Full Deck')

    @property
    def callaghan(self):  # vanilla 5-cost 7/6, lore 1
        return self.c('Abigail Callaghan - Seasoned Test Pilot')

    @property
    def prince_ali(self):  # Ward, 2/2
        return self.c('Aladdin - Prince Ali')

    @property
    def agrabah(self):  # vanilla location, move cost 1
        return self.c('Agrabah - Marketplace')

    @property
    def smash(self):  # action: deal 3 damage to chosen character
        return self.c('Smash')

    @staticmethod
    def at(card, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': card, 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

    def exerted(self, card, **extra):
        return self.at(card, ready=False, **extra)

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None, active=0):
        filler = [self.geese] * 6
        s = self.e.scenario(hands=hands, boards=boards, decks=decks or [filler, filler], ink=ink, lore=lore)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        s.active = active
        return s

    # ---- driving --------------------------------------------------------------------------
    def actions(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def step(self, s, pred):
        matches = [a for a in self.actions(s) if pred(a)]
        self.assertTrue(matches, f'no legal action matches; legal: {self.actions(s)}')
        return self.e.step(s, matches[0])

    def take(self, s, **fields):
        return self.step(s, lambda a: all(a.get(k) == v for k, v in fields.items()))

    def hand_label(self, s, a, seat=None):
        return self.label(s.players[s.active if seat is None else seat].hand[a['index']])

    def play(self, s, label, **extra):
        return self.step(s, lambda a: a['kind'] == 'play' and self.hand_label(s, a) == label
                         and all(a.get(k) == v for k, v in extra.items()))

    def discard_named(self, s, label):
        seat = s.selection['player']
        return self.step(s, lambda a: a['kind'] == 'discard_choice'
                         and [self.label(s.players[seat].hand[i]) for i in a['indices']] == [label])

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

    @staticmethod
    def accept(options):
        return next((a for a in options if not a.get('skip') and a.get('accept') is not False), options[0])

    @staticmethod
    def decline(options):
        return next((a for a in options if a.get('skip') or a.get('accept') is False), options[0])

    def label(self, cid):
        return self.e.cards[cid]['label']

    def labels(self, cards):
        return [self.label(cid) for cid in cards]

    def board(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.label(b.card) == label)

    def board_labels(self, s, seat):
        return [self.label(b.card) for b in s.players[seat].board]

    def stat(self, s, seat, label, name):
        return self.e.stat(self.board(s, seat, label), name, s)

    def kw(self, s, seat, label):
        return self.e.keywords(s, self.board(s, seat, label))

    def targets(self, s):
        return sorted(a['target'] for a in self.actions(s) if a.get('target') is not None)


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

    def test_printed_cost_ink_type_stats_classifications_keywords_match_both_engines(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        for label in [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]:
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
                keywords = {a['k']: (a['num'] if a['num'] is not None else 1) for a in p['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(rust[label]['type'], p['type'])
                self.assertEqual(c['keywords'], keywords)
                self.assertEqual(rust[label]['keywords'], keywords)
                self.assertEqual(c['colors'], p['colors'])

    def test_rust_export_carries_the_same_programs_as_the_python_catalog(self):
        """Both engines read one compiled program per card; only documentation fields differ."""
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        docs = ('source_text', 'ontology_effect', 'ruling')
        strip = lambda rows: [{k: v for k, v in r.items() if k not in docs} for r in rows]
        for label in [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]:
            with self.subTest(card=label):
                c = self.e.cards[self.by[label]]
                self.assertEqual(rust[label]['effects'], strip(c['effects']))
                self.assertEqual(rust[label]['statics'], strip(c['statics']))

    def test_keyword_only_cards_have_no_other_programs(self):
        """Queen of Hearts - Impulsive Ruler (Rush, 8.9), Rabbit - Fed Up (Challenger +3, 8.5) and Rajah -
        Devoted Protector (Bodyguard, 8.3) print only their keyword."""
        expected = {'Queen of Hearts - Impulsive Ruler': {'Rush': 1}, 'Rabbit - Fed Up': {'Challenger': 3},
                    'Rajah - Devoted Protector': {'Bodyguard': 1}}
        for label, keywords in expected.items():
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], keywords))

    def test_rapunzel_and_flynn_rider_has_three_names_5_2_6_1(self):
        """5.2.6.1/5.2.6.2 (Flotsam & Jetsam example): a character with '&' is named 'Rapunzel', 'Flynn Rider'
        and 'Rapunzel & Flynn Rider'. cards.json lists only the two singular names; both engines add the third."""
        rust = {c['label']: c for c in json.loads(RUST_EXPORT.read_text())['cards']}
        label = 'Rapunzel & Flynn Rider - Unlikely Pair'
        three = ['Flynn Rider', 'Rapunzel', 'Rapunzel & Flynn Rider']
        self.assertEqual(sorted(self.e.cards[self.c(label)]['names']), three)
        self.assertEqual(sorted(rust[label]['printed_names']), three)


# =====================================================================================================
class QueenOfHearts(AuditBase):
    def test_queen_of_hearts_impatient_traveler_royal_command_rush_only_if_you_played_another_character(self):
        """6.2.4: the secondary 'if' is checked on resolution; 'another' (6.1.6); 'chosen character' is any
        character except an opposing Ward (8.15.1); Rush (8.9.1) lasts 'this turn' (6.1.13.4)."""
        queen = self.c('Queen of Hearts - Impatient Traveler')
        base = self.scenario(hands=[[self.abuelita], []], boards=[[queen], [self.prince_ali, self.exerted(self.geese)]],
                             ink=(3, 0))
        s = self.take(base, kind='quest', source=1)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}],
                         'no other character played this turn')
        s = self.take(self.play(base, 'Abuelita - Loving Grandmother'), kind='quest', source=1)
        self.assertEqual(self.targets(s), [1, 3, 4], 'Queen, opposing Geese, Abuelita; not the Ward Aladdin')
        s = self.settle(self.take(s, kind='resolve', index=0, target=4))
        self.assertEqual(self.kw(s, 0, 'Abuelita - Loving Grandmother'), {'Rush': 1})
        self.assertEqual(self.actions(s, 'challenge'), [{'kind': 'challenge', 'source': 4, 'target': 3}],
                         'Rush: the character played this turn can challenge')
        s = self.end_turn(s)
        self.assertEqual(self.kw(s, 0, 'Abuelita - Loving Grandmother'), {}, 'this turn only')

    def test_queen_of_hearts_impatient_traveler_shifting_counts_as_playing_a_character(self):
        """4.3/8.10: shifting is playing a card for an alternate cost, so it satisfies 'you played another
        character this turn'; a character played on an earlier turn doesn't."""
        queen, ruler = self.c('Queen of Hearts - Impatient Traveler'), self.c('Queen of Hearts - Impulsive Ruler')
        weakness = self.c('Queen of Hearts - Sensing Weakness')
        s = self.scenario(hands=[[weakness], []], boards=[[queen, ruler], []], ink=(2, 0))
        s = self.settle(self.take(s, kind='shift', source=2))
        s = self.take(s, kind='quest', source=1)
        self.assertNotIn('condition_false', self.actions(s)[0])
        earlier = self.scenario(hands=[[self.abuelita], []], boards=[[queen], []], ink=(3, 0))
        earlier = self.end_turn(self.end_turn(self.settle(self.play(earlier, 'Abuelita - Loving Grandmother'))))
        earlier = self.take(earlier, kind='quest', source=1)
        self.assertEqual(self.actions(earlier), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])

    def test_queen_of_hearts_sensing_weakness_let_the_game_begin_may_draw_when_your_character_challenges_a_character(self):
        """'Whenever one of your characters challenges another character' (6.2): she or another of your
        characters; a location is not a character (4.6.8); 'may' (6.1.4); an opponent's challenge doesn't count."""
        weakness = self.c('Queen of Hearts - Sensing Weakness')
        base = self.scenario(boards=[[weakness, self.abuelita], [self.exerted(self.geese), self.agrabah]])
        for source in (1, 2):
            with self.subTest(challenger=source):
                s = self.take(base, kind='challenge', source=source, target=3)
                self.assertEqual(len(self.settle(s, self.accept).players[0].hand), 1)
                self.assertEqual(len(self.settle(s, self.decline).players[0].hand), 0)
        self.assertEqual(self.take(base, kind='challenge', source=2, target=4).bag, [], 'a location')
        theirs = self.scenario(boards=[[self.exerted(weakness)], [self.geese]], active=1)
        self.assertEqual(self.take(theirs, kind='challenge', source=2, target=1).bag, [])

    def test_queen_of_hearts_sensing_weakness_shift_2_onto_a_queen_of_hearts(self):
        """8.10.1: Shift 2 is offered only onto a character named Queen of Hearts, for 2 ink."""
        weakness, ruler = self.c('Queen of Hearts - Sensing Weakness'), self.c('Queen of Hearts - Impulsive Ruler')
        s = self.scenario(hands=[[weakness], []], boards=[[ruler, self.abuelita], []], ink=(2, 0))
        self.assertEqual(self.actions(s, 'shift'), [{'kind': 'shift', 'index': 0, 'source': 1, 'exerted': False}])
        self.assertEqual(self.actions(s, 'play'), [], '5 ink to play normally')
        s = self.settle(self.take(s, kind='shift', source=1))
        self.assertEqual((s.players[0].ready_ink, self.board_labels(s, 0)),
                         (0, ['Queen of Hearts - Sensing Weakness', 'Abuelita - Loving Grandmother']))

    def test_queen_of_hearts_wonderland_empress_your_other_villains_get_plus1_lore_this_turn(self):
        """'your other Villain characters' (6.1.6): not herself, not non-Villains, not opposing Villains; an
        applied effect touches only characters in play when it resolved (6.4.2.2); this turn (6.1.13.4)."""
        empress, heron = self.c('Queen of Hearts - Wonderland Empress'), self.c('Black Heron - Real Bad Egg')
        khan = self.c('Shere Khan - Keen-Eyed Hunter')
        s = self.scenario(hands=[[khan], []], boards=[[empress, heron, self.abuelita], [self.c('The Queen - Regal Monarch')]],
                          ink=(2, 0))
        s = self.settle(self.take(s, kind='quest', source=1))
        lore = lambda st: {self.label(b.card): self.e.stat(b, 'lore', st) for p in st.players for b in p.board}
        self.assertEqual(lore(s), {'Queen of Hearts - Wonderland Empress': 1, 'Black Heron - Real Bad Egg': 2,
                                   'Abuelita - Loving Grandmother': 2, 'The Queen - Regal Monarch': 1})
        s = self.settle(self.play(s, 'Shere Khan - Keen-Eyed Hunter'))
        self.assertEqual(self.stat(s, 0, 'Shere Khan - Keen-Eyed Hunter', 'lore'), 1, 'played afterwards')
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 0, 'Black Heron - Real Bad Egg', 'lore'), 1)


# =====================================================================================================
class RcAndRabbit(AuditBase):
    def test_rc_remote_controlled_car_low_batteries_each_quest_or_challenge_costs_1_ink(self):
        """'can't quest or challenge unless you pay 1 ⬡ ... each time': 4.5.1.2/4.6.4.3 pay costs to quest or
        challenge; 1.5.3 in full; an ink drop can pay it (1.13.1.2). Being challenged costs nothing."""
        rc = self.c('RC - Remote-Controlled Car')
        broke = self.scenario(boards=[[rc], [self.exerted(self.geese)]])
        self.assertEqual(self.actions(broke), [{'kind': 'end'}])
        s = self.scenario(boards=[[rc], [self.exerted(self.geese)]], ink=(1, 0))
        quest = self.settle(self.take(s, kind='quest', source=1))
        self.assertEqual((quest.players[0].lore, quest.players[0].ready_ink), (2, 0))
        challenge = self.settle(self.take(s, kind='challenge', source=1, target=2))
        self.assertEqual(challenge.players[0].ready_ink, 0)
        drop = self.scenario(boards=[[rc], [self.exerted(self.geese)]])
        drop.players[0].ink_drops = 1
        self.assertIn({'kind': 'quest', 'source': 1, 'drops': 1}, self.actions(drop))
        defending = self.scenario(boards=[[self.exerted(rc)], [self.geese]], active=1)
        self.assertEqual(self.actions(defending, 'challenge'), [{'kind': 'challenge', 'source': 2, 'target': 1}])

    def test_rabbit_hunny_paladin_hunny_aura_chosen_hunny_character_plus1_lore_this_turn(self):
        """'chosen Hunny character' (6.1.3.1 requirement): himself, your or an opposing Hunny; not a non-Hunny;
        +1 lore this turn (6.1.13.4). Bodyguard (8.3.2) offers entering exerted."""
        rabbit, piglet = self.c('Rabbit - Hunny Paladin'), self.c('Piglet - Hunny Mage Apprentice')
        s = self.scenario(hands=[[rabbit], []], boards=[[piglet, self.abuelita], [piglet]], ink=(4, 0))
        self.assertEqual([a['exerted'] for a in self.actions(s, 'play')], [False, True])
        s = self.play(s, 'Rabbit - Hunny Paladin', exerted=False)
        self.assertEqual(self.targets(s), [1, 3, 4], 'own Piglet, opposing Piglet, Rabbit; not Abuelita')
        s = self.settle(self.take(s, kind='resolve', index=0, target=3))
        self.assertEqual(self.stat(s, 1, 'Piglet - Hunny Mage Apprentice', 'lore'), 2)
        self.assertEqual(self.stat(self.end_turn(s), 1, 'Piglet - Hunny Mage Apprentice', 'lore'), 1)


# =====================================================================================================
class Rafiki(AuditBase):
    def test_rafiki_mystical_fighter_ancient_skills_takes_no_challenge_damage_against_a_hyena(self):
        """Rule 4.6.9.2 example C uses this card: Rafiki (0 ¤, Challenger +3) challenges Shenzi at a location
        (+3 ¤): he takes no damage from the challenge. Against a non-Hyena he takes the damage."""
        rafiki, shenzi = self.c('Rafiki - Mystical Fighter'), self.c('Shenzi - Hyena Pack Leader')
        base = self.scenario(boards=[[rafiki], [self.agrabah, self.exerted(shenzi, location=2), self.exerted(self.abuelita)]])
        hyena = self.take(base, kind='challenge', source=1, target=3)
        self.assertEqual(len(hyena.bag), 1, 'the triggered ability goes to the bag')
        hyena = self.settle(hyena)
        self.assertEqual((self.board(hyena, 0, 'Rafiki - Mystical Fighter').damage,
                          self.board(hyena, 1, 'Shenzi - Hyena Pack Leader').damage), (0, 3))
        other = self.settle(self.take(base, kind='challenge', source=1, target=4))
        self.assertEqual(self.labels(other.players[0].discard), ['Rafiki - Mystical Fighter'])

    def test_rafikis_bakora_staff_read_the_omens_exert_and_1_ink_draw_then_choose_and_discard(self):
        """'⟳, 1 ⬡ — Draw a card, then choose and discard a card': the cost is paid in full (1.5.3); an item's
        ability works the turn it is played (5.5.4); an empty deck still discards (6.7.2.3)."""
        staff = self.c("Rafiki's Bakora Staff")
        self.assertEqual(self.actions(self.scenario(boards=[[staff], []]), 'activate'), [], 'no ink')
        s = self.scenario(hands=[[staff, self.abuelita], []], decks=[[self.smash] * 3, [self.geese]], ink=(3, 0))
        s = self.settle(self.play(s, "Rafiki's Bakora Staff"))
        s = self.take(self.take(s, kind='activate', source=1, effect=0), kind='resolve_action')
        self.assertEqual(sorted(self.labels(s.players[0].hand)), ['Abuelita - Loving Grandmother', 'Smash'])
        s = self.settle(self.discard_named(s, 'Abuelita - Loving Grandmother'))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard), s.players[0].ready_ink),
                         (['Smash'], ['Abuelita - Loving Grandmother'], 0))
        self.assertFalse(self.board(s, 0, "Rafiki's Bakora Staff").ready)
        empty = self.scenario(hands=[[self.abuelita], []], boards=[[staff], []], decks=[[], [self.geese]], ink=(1, 0))
        empty = self.settle(self.take(empty, kind='activate', source=1, effect=0))
        self.assertEqual((empty.players[0].hand, self.labels(empty.players[0].discard)), ([], ['Abuelita - Loving Grandmother']))

    def test_rafikis_bakora_staff_bonk_1_ink_and_banish_it_to_deal_1_damage_to_chosen_character(self):
        """'1 ⬡, Banish this item — Deal 1 damage to chosen character': both costs are paid (4.4.3.4); any
        character but an opposing Ward (8.15.1); with no legal choice the effect does nothing (1.7.7)."""
        staff = self.c("Rafiki's Bakora Staff")
        s = self.scenario(boards=[[staff, self.abuelita], [self.prince_ali, self.soldiers]], ink=(1, 0))
        s = self.take(s, kind='activate', source=1, effect=1)
        self.assertEqual(self.labels(s.players[0].discard), ["Rafiki's Bakora Staff"])
        self.assertEqual(self.targets(s), [2, 4], 'Abuelita and Card Soldiers, not Aladdin')
        s = self.settle(self.take(s, kind='resolve_action', target=4))
        self.assertEqual((self.board(s, 1, 'Card Soldiers - Full Deck').damage, s.players[0].ready_ink), (1, 0))
        ward_only = self.scenario(boards=[[staff], [self.prince_ali]], ink=(1, 0))
        ward_only = self.take(ward_only, kind='activate', source=1, effect=1)
        self.assertEqual(self.actions(ward_only), [{'kind': 'resolve_action', 'no_target': True}])


# =====================================================================================================
class Actions(AuditBase):
    def test_raging_storm_banishes_every_character_and_nothing_else(self):
        """'Banish all characters': both players', Ward included (8.15.2: no choice); items and locations stay."""
        storm, plane = self.c('Raging Storm'), self.c('Ranger Plane')
        s = self.scenario(hands=[[storm], []], boards=[[self.abuelita, self.agrabah, plane], [self.prince_ali, self.geese]],
                          ink=(8, 0))
        s = self.settle(self.play(s, 'Raging Storm'))
        self.assertEqual(self.board_labels(s, 0), ['Agrabah - Marketplace', 'Ranger Plane'])
        self.assertEqual((self.board_labels(s, 1), sorted(self.labels(s.players[1].discard))),
                         ([], ['Abigail & Amelia - Gossiping Geese', 'Aladdin - Prince Ali']))

    def test_rahr_chosen_character_gets_plus3_strength_this_turn(self):
        """'Chosen character gets +3 ¤ this turn': your or an opposing character, not an opposing Ward;
        ends at the end of the turn (6.1.13.4); with no legal choice it resolves with no effect (1.7.7)."""
        rahr = self.c('Rahr!')
        s = self.scenario(hands=[[rahr], []], boards=[[self.abuelita], [self.prince_ali, self.geese]], ink=(1, 0))
        s = self.play(s, 'Rahr!')
        self.assertEqual(self.targets(s), [1, 3])
        s = self.settle(self.take(s, kind='resolve_action', target=3))
        self.assertEqual(self.stat(s, 1, 'Abigail & Amelia - Gossiping Geese', 'strength'), 5)
        self.assertEqual(self.stat(self.end_turn(s), 1, 'Abigail & Amelia - Gossiping Geese', 'strength'), 2)
        none = self.play(self.scenario(hands=[[rahr], []], boards=[[], [self.prince_ali]], ink=(1, 0)), 'Rahr!')
        self.assertEqual(self.actions(none), [{'kind': 'resolve_action', 'no_target': True}])

    def test_ranger_team_up_chosen_character_gets_strength_equal_to_their_willpower_this_turn(self):
        """'+¤ equal to their ⛉': the chosen character's current willpower, modifiers included (6.6.1), this turn."""
        team_up = self.c('Ranger Team-Up')
        s = self.scenario(hands=[[team_up], []], boards=[[self.at(self.abuelita, modifiers={'willpower': 2})], []], ink=(2, 0))
        s = self.settle(self.play(s, 'Ranger Team-Up'))
        self.assertEqual(self.stat(s, 0, 'Abuelita - Loving Grandmother', 'strength'), 3 + 5)
        self.assertEqual(self.stat(self.end_turn(s), 0, 'Abuelita - Loving Grandmother', 'strength'), 3)


# =====================================================================================================
class RakshaRama(AuditBase):
    def test_raksha_fearless_mother_on_patrol_pay_1_less_to_move_her_once_during_your_turn(self):
        """'Once during your turn, you may pay 1 ⬡ less to move this character to a location' (6.1.13.2):
        offered alongside the full price, used once per turn per copy, back next turn."""
        raksha, atlantica = self.c('Raksha - Fearless Mother'), self.c('Atlantica - Concert Hall')  # move cost 2
        s = self.scenario(boards=[[raksha, atlantica, self.agrabah], []], ink=(3, 0))
        self.assertIn({'kind': 'move', 'source': 1, 'target': 2, 'move_discounts': [0]}, self.actions(s, 'move'))
        s = self.take(s, kind='move', source=1, target=2, move_discounts=[0])
        self.assertEqual(s.players[0].ready_ink, 2)
        self.assertEqual(self.actions(s, 'move'), [{'kind': 'move', 'source': 1, 'target': 3}], 'once per turn')
        s = self.end_turn(self.end_turn(s))
        self.assertIn({'kind': 'move', 'source': 1, 'target': 3, 'move_discounts': [0]}, self.actions(s, 'move'))
        short = self.scenario(boards=[[raksha, atlantica], []], ink=(1, 0))
        self.assertEqual(self.actions(short, 'move'), [{'kind': 'move', 'source': 1, 'target': 2, 'move_discounts': [0]}])
        twins = self.scenario(boards=[[raksha, raksha, atlantica], []], ink=(2, 0))
        self.assertEqual(len([a for a in self.actions(twins, 'move') if a.get('move_discounts')]), 2, 'each copy')

    def test_rama_vigilant_father_may_ready_when_you_play_another_character_with_5_strength_then_cant_quest(self):
        """'Whenever you play another character with 5 ¤ or more, you may ready this character. If you do, he
        can't quest for the rest of this turn' (6.1.5.1, 6.1.4). 3 ¤ or an opponent's play doesn't trigger."""
        rama = self.c('Rama - Vigilant Father')
        s = self.scenario(hands=[[self.callaghan, self.abuelita], []], boards=[[self.exerted(rama)], [self.exerted(self.geese)]],
                          ink=(9, 0))
        played = self.play(s, 'Abigail Callaghan - Seasoned Test Pilot')
        readied = self.settle(played, self.accept)
        self.assertTrue(self.board(readied, 0, 'Rama - Vigilant Father').ready)
        self.assertEqual([a['kind'] for a in self.actions(readied) if a.get('source') == 1], ['challenge'], 'no quest')
        declined = self.settle(played, self.decline)
        self.assertFalse(self.board(declined, 0, 'Rama - Vigilant Father').ready)
        self.assertEqual(self.play(s, 'Abuelita - Loving Grandmother').bag, [], '3 ¤')
        theirs = self.scenario(hands=[[], [self.callaghan]], boards=[[self.exerted(rama)], []], ink=(0, 5), active=1)
        self.assertEqual(self.play(theirs, 'Abigail Callaghan - Seasoned Test Pilot').bag, [])
        himself = self.scenario(hands=[[rama], []], ink=(6, 0))
        self.assertEqual(self.play(himself, 'Rama - Vigilant Father').bag, [], 'another')

    def test_rama_vigilant_father_reads_strength_as_the_character_enters_play(self):
        """6.4.2.3 (Weight Set and Grumpy example): a 4 ¤ character played with Snow Fort ('Your characters get
        +1 ¤') in play enters with 5 ¤ and triggers him."""
        rama, koslov, fort = self.c('Rama - Vigilant Father'), self.c('Koslov - Imposing Enforcer'), self.c('Snow Fort')
        with_fort = self.scenario(hands=[[koslov], []], boards=[[self.exerted(rama), fort], []], ink=(4, 0))
        self.assertEqual(len(self.play(with_fort, 'Koslov - Imposing Enforcer').bag), 1)
        without = self.scenario(hands=[[koslov], []], boards=[[self.exerted(rama)], []], ink=(4, 0))
        self.assertEqual(self.play(without, 'Koslov - Imposing Enforcer').bag, [])


# =====================================================================================================
class Randall(AuditBase):
    def test_randall_boggs_envious_coworker_plus2_lore_while_all_your_ink_is_exerted(self):
        """6.1.13.5 'while': +2 lore only while every card in your inkwell is exerted; the opponent's ink and
        ink drops (counters, not cards: 1.13.1.2) don't matter; Evasive (8.6) printed."""
        randall = self.c('Randall Boggs - Envious Coworker')
        s = self.scenario(hands=[[self.abuelita], []], boards=[[randall], []], ink=(3, 3))
        self.assertEqual((self.stat(s, 0, 'Randall Boggs - Envious Coworker', 'lore'), self.kw(s, 0, 'Randall Boggs - Envious Coworker')),
                         (0, {'Evasive': 1}))
        s = self.play(s, 'Abuelita - Loving Grandmother')
        self.assertEqual(self.stat(s, 0, 'Randall Boggs - Envious Coworker', 'lore'), 2)
        s.players[0].ink_drops = 1
        self.assertEqual(self.stat(s, 0, 'Randall Boggs - Envious Coworker', 'lore'), 2, 'drops are not ink cards')
        s = self.settle(self.take(s, kind='quest', source=1))
        self.assertEqual(s.players[0].lore, 2)

    def test_randall_boggs_scary_smart_get_outta_here_puts_chosen_character_of_yours_into_inkwell_exerted(self):
        """'put chosen character of yours into your inkwell facedown and exerted' (mandatory): himself included,
        never an opposing one; leaving play triggers (7.4.3: Mickey Mouse - Snowboard Ace); 7.5.6."""
        randall, mickey = self.c('Randall Boggs - Scary Smart'), self.c('Mickey Mouse - Snowboard Ace')
        s = self.scenario(hands=[[randall], [self.geese]], boards=[[self.abuelita, mickey], [self.prince_ali]], ink=(4, 0))
        s = self.take(self.play(s, 'Randall Boggs - Scary Smart'), kind='resolve', index=0)
        self.assertEqual(self.targets(s), [1, 2, 4], 'Abuelita, Mickey, Randall himself')
        s = self.take(s, kind='vm_zone_permanent', target=2)
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (5, 0), 'in the inkwell, exerted')
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail & Amelia - Gossiping Geese'], 'Mickey left play')
        alone = self.take(self.play(self.scenario(hands=[[randall], []], ink=(4, 0)), 'Randall Boggs - Scary Smart'),
                          kind='resolve', index=0)
        self.assertEqual(self.targets(alone), [1])
        self.assertEqual(self.settle(alone).players[0].board, [], 'only himself: he goes')

    def test_randall_boggs_scary_smart_get_outta_here_takes_the_whole_stack(self):
        """5.1.1.7 / 8.10.7: when a shifted character leaves play, every card in its stack goes to the same zone."""
        randall = self.c('Randall Boggs - Scary Smart')
        top, under = self.c('Queen of Hearts - Sensing Weakness'), self.c('Queen of Hearts - Impulsive Ruler')
        s = self.scenario(hands=[[randall], []], boards=[[self.at(top, under=[{'card': under, 'faceup': True}])], []], ink=(5, 0))
        s = self.take(self.play(s, 'Randall Boggs - Scary Smart'), kind='resolve', index=0)
        s = self.settle(self.take(s, kind='vm_zone_permanent', target=1))
        self.assertEqual(self.labels(s.players[0].inkwell[5:]), ['Queen of Hearts - Sensing Weakness', 'Queen of Hearts - Impulsive Ruler'])
        self.assertEqual(s.players[0].ready_ink, 1, 'both exerted')

    def test_randall_boggs_scary_smart_devious_plan_1_lore_at_the_end_of_your_turn_if_all_ink_exerted(self):
        """'At the end of your turn, if all cards in your inkwell are exerted, gain 1 lore' (3.4.1.1, 6.2.4)."""
        randall = self.c('Randall Boggs - Scary Smart')
        for ready, gained in ((0, 1), (1, 0)):
            with self.subTest(ready_ink=ready):
                s = self.scenario(boards=[[randall], []], ink=(3, 0))
                s.players[0].ready_ink = ready
                self.assertEqual(self.end_turn(s).players[0].lore, gained)
        theirs = self.scenario(boards=[[], [randall]], ink=(0, 2))
        theirs.players[1].ready_ink = 0
        self.assertEqual(self.end_turn(theirs).players[1].lore, 0, "the opponent's end of turn")


# =====================================================================================================
class RangerPlane(AuditBase):
    def test_ranger_plane_air_support_your_characters_gain_support(self):
        """'Your characters gain Support' (6.4.2.3): yours only, while the item is in play; Support (8.13.1)."""
        plane = self.c('Ranger Plane')
        s = self.scenario(hands=[[plane], []], boards=[[self.abuelita, self.callaghan], [self.geese]], ink=(3, 0))
        self.assertEqual(self.kw(s, 0, 'Abuelita - Loving Grandmother'), {})
        s = self.settle(self.play(s, 'Ranger Plane'))
        self.assertEqual((self.kw(s, 0, 'Abuelita - Loving Grandmother'), self.kw(s, 1, 'Abigail & Amelia - Gossiping Geese')),
                         ({'Support': 1}, {}))
        s = self.take(s, kind='quest', source=1)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'target': 2}, {'kind': 'resolve', 'index': 0, 'target': 3},
                                           {'kind': 'resolve', 'index': 0, 'skip': True}], "Support: another chosen character, any side")

    def test_ranger_plane_big_lift_exert_chosen_character_with_10_strength_gets_plus3_lore_this_turn(self):
        """'⟳ — Chosen character with 10 ¤ or more gets +3 ◊ this turn': usable the turn played (5.5.4);
        10 or more ¤ (6.1.3.1 limiter), any side, not an opposing Ward (8.15.1)."""
        plane = self.c('Ranger Plane')
        s = self.scenario(hands=[[plane], []],
                          boards=[[self.abuelita, self.at(self.callaghan, modifiers={'strength': 3})],
                                  [self.at(self.geese, modifiers={'strength': 8}), self.at(self.prince_ali, modifiers={'strength': 9})]],
                          ink=(3, 0))
        s = self.take(self.settle(self.play(s, 'Ranger Plane')), kind='activate', source=5)
        self.assertEqual(self.targets(s), [2, 3], 'Callaghan (10) and the opposing Geese (10)')
        s = self.settle(self.take(s, kind='resolve_action', target=2))
        self.assertEqual(self.stat(s, 0, 'Abigail Callaghan - Seasoned Test Pilot', 'lore'), 4)
        self.assertEqual(self.actions(s, 'activate'), [], 'the plane is exerted')
        self.assertEqual(self.stat(self.end_turn(s), 0, 'Abigail Callaghan - Seasoned Test Pilot', 'lore'), 1)


# =====================================================================================================
class RapunzelAndFlynn(AuditBase):
    def _swap(self, hand, board, ink, deck=None):
        rf = self.c('Rapunzel & Flynn Rider - Unlikely Pair')
        s = self.scenario(hands=[hand, []], boards=[[rf] + board, []], decks=[deck or [self.smash] * 3, [self.geese] * 3], ink=(ink, 0))
        return self.take(self.take(s, kind='quest', source=1), kind='resolve', index=0, target=None)

    def test_rapunzel_and_flynn_rider_shift_3_onto_a_rapunzel_or_a_flynn_rider(self):
        """8.10.1 with 5.2.6.1: she shares a name with any Rapunzel or Flynn Rider, not with others."""
        rf = self.c('Rapunzel & Flynn Rider - Unlikely Pair')
        for base, offered in (('Flynn Rider - High-Climbing Rogue', True), ('Rapunzel - Sunshine', True),
                              ('Abuelita - Loving Grandmother', False)):
            with self.subTest(base=base):
                s = self.scenario(hands=[[rf], []], boards=[[self.c(base)], []], ink=(3, 0))
                self.assertEqual(bool(self.actions(s, 'shift')), offered)

    def test_rapunzel_and_flynn_rider_clever_swap_may_draw_then_choose_and_discard(self):
        """'Whenever this character quests, you may draw a card, then choose and discard a card' (6.1.4)."""
        rf = self.c('Rapunzel & Flynn Rider - Unlikely Pair')
        s = self.scenario(hands=[[self.c('Rahr!')], []], boards=[[rf], []], decks=[[self.smash], [self.geese]])
        s = self.take(s, kind='quest', source=1)
        declined = self.settle(s, self.decline)
        self.assertEqual(self.labels(declined.players[0].hand), ['Rahr!'])
        s = self.take(s, kind='resolve', index=0, target=None)
        s = self.settle(self.discard_named(s, 'Rahr!'))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)), (['Smash'], ['Rahr!']))

    def test_rapunzel_and_flynn_rider_fresh_start_may_play_that_discarded_character_paying_its_costs(self):
        """'During your turn, whenever you discard a character card, you may play that character from your
        discard. (You pay all costs.)': 6.1.11 'that'; 1.5.3 costs in full; a non-character doesn't trigger."""
        s = self._swap([self.abuelita], [], ink=5)
        s = self.discard_named(s, 'Abuelita - Loving Grandmother')
        self.assertEqual(len(s.bag), 1)
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.actions(s), [{'kind': 'vm_playrule', 'index': 0, 'method': 'paid', 'exerted': False}])
        s = self.settle(s)
        self.assertEqual((self.board_labels(s, 0)[1:], s.players[0].ready_ink, s.players[0].discard),
                         (['Abuelita - Loving Grandmother'], 2, []))
        short = self.settle(self.discard_named(self._swap([self.abuelita], [], ink=2), 'Abuelita - Loving Grandmother'), self.accept)
        self.assertEqual(self.labels(short.players[0].discard), ['Abuelita - Loving Grandmother'], '3 ink needed')
        action = self.discard_named(self._swap([self.c('Rahr!')], [], ink=5, deck=[self.abuelita] * 3), 'Rahr!')
        self.assertEqual(action.bag, [], 'not a character card')

    def test_rapunzel_and_flynn_rider_fresh_start_only_during_your_turn(self):
        """6.1.13.1 'During your turn': a discard forced on the opponent's turn (Sudden Chill) doesn't trigger."""
        rf, chill = self.c('Rapunzel & Flynn Rider - Unlikely Pair'), self.c('Sudden Chill')
        s = self.scenario(hands=[[self.abuelita], [chill]], boards=[[rf], []], ink=(5, 2), active=1)
        s = self.take(self.play(s, 'Sudden Chill'), kind='resolve_action')
        s = self.discard_named(s, 'Abuelita - Loving Grandmother')
        self.assertEqual((s.bag, self.labels(s.players[0].discard)), ([], ['Abuelita - Loving Grandmother']))

    def test_rapunzel_and_flynn_rider_fresh_start_offers_shift_as_an_alternate_cost(self):
        """'You pay all costs' is not 'for free' (6.1.7), so the discarded character may be shifted (8.10)."""
        rf, sunshine = self.c('Rapunzel & Flynn Rider - Unlikely Pair'), self.c('Rapunzel - Sunshine')
        s = self._swap([rf], [sunshine], ink=5)
        s = self.take(self.discard_named(s, 'Rapunzel & Flynn Rider - Unlikely Pair'), kind='resolve', index=0, target=None)
        self.assertEqual(sorted(a['method'] for a in self.actions(s)), ['paid', 'shift', 'shift'])


# =====================================================================================================
class Rapunzel(AuditBase):
    def test_rapunzel_creative_captor_ensnarl_chosen_opposing_character_minus3_strength_this_turn(self):
        """'chosen opposing character gets -3 ¤ this turn': opposing only, not Ward (8.15.1); this turn."""
        captor = self.c('Rapunzel - Creative Captor')
        s = self.scenario(hands=[[captor], []], boards=[[self.abuelita], [self.prince_ali, self.soldiers]], ink=(5, 0))
        s = self.play(s, 'Rapunzel - Creative Captor')
        self.assertEqual(self.targets(s), [3])
        s = self.settle(self.take(s, kind='resolve', index=0, target=3))
        self.assertEqual(self.stat(s, 1, 'Card Soldiers - Full Deck', 'strength'), 2)
        self.assertEqual(self.stat(self.end_turn(s), 1, 'Card Soldiers - Full Deck', 'strength'), 5)

    def test_rapunzel_escaping_the_tower_call_of_adventure_needs_a_card_to_discard_and_is_once_per_turn(self):
        """OPEN-RULINGS 1 / B25: an activated ability whose [A] (discard a card) must be payable (1.6.1.2, 1.5.2);
        'Once during your turn' per copy (6.1.13.2); no ⟳, so usable while drying (6.3.1.1)."""
        tower = self.c('Rapunzel - Escaping the Tower')
        self.assertEqual(self.actions(self.scenario(boards=[[tower], []]), 'activate'), [], 'empty hand')
        s = self.scenario(hands=[[self.geese, self.abuelita], []], boards=[[{'card': tower, 'dry': False}, tower], []])
        self.assertEqual(len(self.actions(s, 'activate')), 2)
        s = self.take(self.take(s, kind='activate', source=1), kind='resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'vm_discard_payment', 'index': 0}, {'kind': 'vm_discard_payment', 'index': 1}])
        s = self.settle(self.take(s, kind='vm_discard_payment', index=1))
        self.assertEqual(self.labels(s.players[0].discard), ['Abuelita - Loving Grandmother'], 'the card she chose')
        self.assertEqual(self.actions(s, 'activate'), [{'kind': 'activate', 'source': 2, 'effect': 0}], 'the other copy')

    def test_rapunzel_escaping_the_tower_plus1_lore_and_evasive_until_the_start_of_your_next_turn(self):
        """6.1.13.3 'until the start of your next turn': through the opponent's turn (Evasive, 8.6.1), gone at your
        next Ready step (3.2.1.3); the once is available again on that turn."""
        tower = self.c('Rapunzel - Escaping the Tower')
        s = self.scenario(hands=[[self.geese, self.geese], []], boards=[[tower], [self.soldiers]])
        s = self.settle(self.take(s, kind='activate', source=1))
        self.assertEqual((self.stat(s, 0, 'Rapunzel - Escaping the Tower', 'lore'), self.kw(s, 0, 'Rapunzel - Escaping the Tower')),
                         (2, {'Evasive': 1}))
        s = self.settle(self.take(s, kind='quest', source=1))
        self.assertEqual(s.players[0].lore, 2)
        s = self.end_turn(s)
        self.assertEqual(self.actions(s, 'challenge'), [], 'Evasive on the opponent\'s turn')
        s = self.end_turn(s)
        self.assertEqual((self.stat(s, 0, 'Rapunzel - Escaping the Tower', 'lore'), self.kw(s, 0, 'Rapunzel - Escaping the Tower')),
                         (1, {}))
        self.assertEqual(len(self.actions(s, 'activate')), 1)

    def test_rapunzel_ethereal_protector_clonk_with_a_card_under_her_opposing_character_cant_challenge(self):
        """'if there's a card under her' (6.2.4, Boost 2: 8.4.1); 'chosen opposing character can't challenge until
        the start of your next turn' (6.1.13.3); opposing Ward excluded (8.15.1)."""
        protector = self.c('Rapunzel - Ethereal Protector')
        s = self.scenario(boards=[[protector, self.exerted(self.abuelita)], [self.prince_ali, self.soldiers]], ink=(2, 0))
        bare = self.take(s, kind='quest', source=1)
        self.assertEqual(self.actions(bare), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        s = self.settle(self.take(s, kind='boost', source=1))
        self.assertEqual((len(self.board(s, 0, 'Rapunzel - Ethereal Protector').under), s.players[0].ready_ink), (1, 0))
        s = self.take(s, kind='quest', source=1)
        self.assertEqual(self.targets(s), [4])
        s = self.end_turn(self.settle(self.take(s, kind='resolve', index=0, target=4)))
        self.assertEqual({a['source'] for a in self.actions(s, 'challenge')}, {3}, 'only Aladdin may challenge')
        s = self.end_turn(s)
        self.assertFalse(self.e.restricted(s, self.board(s, 1, 'Card Soldiers - Full Deck'), 'challenge'))

    def test_rapunzel_letting_down_her_hair_tangle_each_opponent_loses_1_lore(self):
        """'each opponent loses 1 lore' (1.11.1: never below 0)."""
        hair = self.c('Rapunzel - Letting Down Her Hair')
        for before, after in ((3, 2), (0, 0)):
            with self.subTest(opponent_lore=before):
                s = self.scenario(hands=[[hair], []], ink=(6, 0), lore=(4, before))
                s = self.settle(self.play(s, 'Rapunzel - Letting Down Her Hair'))
                self.assertEqual((s.players[0].lore, s.players[1].lore), (4, after))

    def _picture(self, hand, other):
        artist = self.c('Rapunzel - Outgoing Artist')
        s = self.scenario(hands=[hand, []], boards=[[artist, other], [self.prince_ali]], decks=[[self.geese] * 3, [self.geese]])
        s = self.take(self.take(s, kind='quest', source=1), kind='resolve', index=0, target=None)
        self.assertEqual(self.targets(s), [2], 'another character, not the Ward Aladdin')
        return self.take(s, kind='vm_reveal_character', target=2)

    def test_rapunzel_outgoing_artist_picture_perfect_draws_when_the_revealed_card_shares_a_name(self):
        """'choose another character and reveal a character card in your hand. If they have the same name, draw a
        card': names only (5.2.6), either name of a dual character (5.2.6.1); otherwise no draw."""
        hair, sunshine = self.c('Rapunzel - Letting Down Her Hair'), self.c('Rapunzel - Sunshine')
        flynn, pair = self.c('Flynn Rider - High-Climbing Rogue'), self.c('Rapunzel & Flynn Rider - Unlikely Pair')
        for hand, other, drawn in (([hair], sunshine, True), ([self.soldiers], sunshine, False),
                                   ([flynn], pair, True), ([hair], pair, True)):
            with self.subTest(reveal=self.label(hand[0]), chosen=self.label(other)):
                s = self.settle(self.take(self._picture(hand, other), kind='vm_reveal_name_pair', index=0))
                self.assertEqual(len(s.players[0].hand), 2 if drawn else 1)
        self.assertEqual(self.actions(self._picture([self.smash], sunshine)), [{'kind': 'vm_reveal_name_pair_fail'}],
                         'no character card to reveal')

    def test_rapunzel_ready_for_adventure_act_of_kindness_prevents_the_next_dealt_damage(self):
        """'Whenever one of your characters is chosen for Support, until the start of your next turn, the next
        time they would be dealt damage they take no damage instead' (6.5 replacement; 1.9.2: put ≠ dealt)."""
        ready, fire, mean = self.c('Rapunzel - Ready for Adventure'), self.c('Fire the Cannons!'), self.c('Malicious, Mean, and Scary')
        s = self.scenario(hands=[[], [mean, fire, fire]], boards=[[ready, self.abuelita], [self.soldiers]], ink=(0, 10))
        s = self.take(s, kind='quest', source=1)
        s = self.settle(self.take(s, kind='resolve', index=0, target=2))
        s = self.end_turn(s)
        s = self.settle(self.play(s, 'Malicious, Mean, and Scary'))
        self.assertEqual(self.board(s, 0, 'Abuelita - Loving Grandmother').damage, 1, 'put damage is not dealt damage')
        s = self.settle(self.take(self.play(s, 'Fire the Cannons!'), kind='resolve_action', target=2))
        self.assertEqual(self.board(s, 0, 'Abuelita - Loving Grandmother').damage, 1, "prevented on the opponent's turn")
        s = self.settle(self.take(self.play(s, 'Fire the Cannons!'), kind='resolve_action', target=2))
        self.assertEqual(self.labels(s.players[0].discard), ['Abuelita - Loving Grandmother'], 'only the next time')

    def test_rapunzel_ready_for_adventure_act_of_kindness_covers_challenge_damage_and_only_your_characters(self):
        """The barrier also replaces challenge damage on the opponent's turn; a Support given to an opposing
        character ('one of your characters') doesn't trigger it."""
        ready = self.c('Rapunzel - Ready for Adventure')
        s = self.scenario(boards=[[ready, self.abuelita], [self.soldiers]])
        s = self.settle(self.take(self.take(s, kind='quest', source=1), kind='resolve', index=0, target=2))
        s = self.end_turn(self.settle(self.take(s, kind='quest', source=2)))
        s = self.settle(self.take(s, kind='challenge', source=3, target=2))
        self.assertEqual((self.board(s, 0, 'Abuelita - Loving Grandmother').damage, self.board(s, 1, 'Card Soldiers - Full Deck').damage),
                         (0, 3))
        theirs = self.scenario(boards=[[ready], [self.soldiers]])
        theirs = self.take(self.take(theirs, kind='quest', source=1), kind='resolve', index=0, target=2)
        self.assertEqual((theirs.bag, theirs.timed), ([], []))

    def test_rapunzel_ready_for_adventure_two_instances_apply_once_6_5_8(self):
        """6.5.8 (this card is its example): two instances on one character, one damage event: one applies and the
        other ceases to exist, so the following damage is dealt."""
        ready, fire = self.c('Rapunzel - Ready for Adventure'), self.c('Fire the Cannons!')
        s = self.scenario(hands=[[], [fire, fire]], boards=[[ready, ready, self.abuelita], []], ink=(0, 2))
        for source in (1, 2):
            s = self.settle(self.take(self.take(s, kind='quest', source=source), kind='resolve', index=0, target=3))
        self.assertEqual(len(s.timed), 4, 'each Support choice triggers both copies (6.1.13.2: each ability on its own)')
        s = self.end_turn(s)
        s = self.settle(self.take(self.play(s, 'Fire the Cannons!'), kind='resolve_action', target=3))
        self.assertEqual((self.board(s, 0, 'Abuelita - Loving Grandmother').damage, s.timed), (0, []))
        s = self.settle(self.take(self.play(s, 'Fire the Cannons!'), kind='resolve_action', target=3))
        self.assertEqual(self.board(s, 0, 'Abuelita - Loving Grandmother').damage, 2)

    def test_rapunzel_ready_for_adventure_barrier_ends_at_the_start_of_your_next_turn(self):
        """6.1.13.3 / 3.2.1.3: an unused barrier is gone once your next turn starts."""
        ready, fire = self.c('Rapunzel - Ready for Adventure'), self.c('Fire the Cannons!')
        s = self.scenario(hands=[[], [fire]], boards=[[ready, self.abuelita], []], ink=(0, 1))
        s = self.settle(self.take(self.take(s, kind='quest', source=1), kind='resolve', index=0, target=2))
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.timed, [])
        s = self.end_turn(s)
        s = self.settle(self.take(self.play(s, 'Fire the Cannons!'), kind='resolve_action', target=2))
        self.assertEqual(self.board(s, 0, 'Abuelita - Loving Grandmother').damage, 2)

    def test_rapunzel_sunshine_magic_hair_exert_remove_up_to_2_damage_from_chosen_character(self):
        """'⟳ — Remove up to 2 damage from chosen character': she must be dry and ready (1.7.5, 5.1.1.2);
        'up to' includes 0 (6.1.3); any character but an opposing Ward."""
        sunshine = self.c('Rapunzel - Sunshine')
        s = self.scenario(boards=[[sunshine, self.at(self.abuelita, damage=3)],
                                  [self.at(self.prince_ali, damage=1), self.at(self.soldiers, damage=1)]])
        s = self.take(s, kind='activate', source=1)
        self.assertEqual(sorted((a['target'], a['amount']) for a in self.actions(s)),
                         [(1, 0), (2, 0), (2, 1), (2, 2), (4, 0), (4, 1)])
        s = self.settle(self.take(s, kind='resolve_action', target=2, amount=2))
        self.assertEqual((self.board(s, 0, 'Abuelita - Loving Grandmother').damage, self.board(s, 0, 'Rapunzel - Sunshine').ready), (1, False))
        for spec in ({'card': sunshine, 'dry': False}, self.exerted(sunshine)):
            with self.subTest(spec=spec):
                self.assertEqual(self.actions(self.scenario(boards=[[spec], []]), 'activate'), [])

    def test_rapunzel_tower_defender_fates_design_choose_and_discard_then_return_chosen_character(self):
        """'you may choose and discard a card. If you do, return chosen character to their player's hand' (6.1.5.1):
        no card to discard, no return; any character but an opposing Ward, herself included."""
        defender = self.c('Rapunzel - Tower Defender')
        s = self.scenario(hands=[[defender, self.geese], []], boards=[[self.abuelita], [self.prince_ali, self.soldiers]], ink=(4, 0))
        s = self.play(s, 'Rapunzel - Tower Defender')
        self.assertEqual(self.board_labels(self.settle(s, self.decline), 1), ['Aladdin - Prince Ali', 'Card Soldiers - Full Deck'])
        s = self.take(self.take(s, kind='resolve', index=0, target=None), kind='vm_discard_payment', index=0)
        self.assertEqual(self.targets(s), [1, 3, 4], 'Abuelita, Card Soldiers, Rapunzel; not Aladdin')
        s = self.settle(self.take(s, kind='vm_target', target=3))
        self.assertEqual((self.labels(s.players[1].hand), self.labels(s.players[0].discard)),
                         (['Card Soldiers - Full Deck'], ['Abigail & Amelia - Gossiping Geese']))
        empty = self.play(self.scenario(hands=[[defender], []], boards=[[], [self.soldiers]], ink=(4, 0)), 'Rapunzel - Tower Defender')
        self.assertEqual(self.board_labels(self.settle(empty, self.accept), 1), ['Card Soldiers - Full Deck'])


# =====================================================================================================
class LocationsAndStatics(AuditBase):
    def test_rapunzels_tower_taken_by_the_vine_embracing_change_your_floodborn_characters_plus2_willpower(self):
        """'Your Floodborn characters get +2 ⛉' (6.4.2.3): yours anywhere, not only at the location; not others."""
        tower, li_shang = self.c("Rapunzel's Tower - Taken by the Vine"), self.c('Li Shang - Valiant Leader')  # Floodborn 9/5
        s = self.scenario(boards=[[tower, li_shang, self.abuelita], [li_shang]])
        willpower = [(self.label(b.card), self.e.stat(b, 'willpower', s)) for p in s.players for b in p.board]
        self.assertEqual(willpower, [("Rapunzel's Tower - Taken by the Vine", 8), ('Li Shang - Valiant Leader', 7),
                                     ('Abuelita - Loving Grandmother', 3), ('Li Shang - Valiant Leader', 5)])

    def test_rat_capone_rodent_gangster_shadaap_plus3_strength_while_undamaged(self):
        """6.1.13.5 'while this character has no damage'."""
        rat = self.c('Rat Capone - Rodent Gangster')
        s = self.scenario(boards=[[rat, self.at(rat, damage=1)], []])
        self.assertEqual([self.e.stat(b, 'strength', s) for b in s.players[0].board], [5, 2])

    def test_raya_determined_explorer_plus1_lore_for_each_location_you_have_in_play(self):
        """6.1.8 static 'for each' is counted continuously; only your locations."""
        raya, tundra = self.c('Raya - Determined Explorer'), self.c('Zootopia - Tundratown')
        self.assertEqual(self.stat(self.scenario(boards=[[raya], [self.agrabah]]), 0, 'Raya - Determined Explorer', 'lore'), 1)
        s = self.scenario(boards=[[raya, self.agrabah, tundra], [self.agrabah]])
        self.assertEqual(self.stat(s, 0, 'Raya - Determined Explorer', 'lore'), 3)

    def test_raya_headstrong_note_to_self_may_ready_after_banishing_in_a_challenge_then_cant_quest(self):
        """'During your turn, whenever this character banishes another character in a challenge, you may ready
        this character. She can't quest for the rest of this turn.' Accepting readies her; she can challenge again
        but not quest. Banishing while defending on the opponent's turn doesn't trigger (6.1.13.1)."""
        raya = self.c('Raya - Headstrong')
        s = self.scenario(boards=[[raya], [self.exerted(self.geese), self.exerted(self.c('Mata - Meat Hut Waitress'))]])
        s = self.take(s, kind='challenge', source=1, target=2)
        self.assertEqual(len(s.bag), 1)
        s = self.settle(s, self.accept)
        self.assertTrue(self.board(s, 0, 'Raya - Headstrong').ready)
        self.assertEqual([a['kind'] for a in self.actions(s) if a.get('source') == 1], ['challenge'], 'no quest')
        self.assertFalse(self.board(self.end_turn(s), 0, 'Raya - Headstrong').no_quest, 'only for the rest of this turn')
        defending = self.scenario(boards=[[self.exerted(raya)], [self.c('Mata - Meat Hut Waitress')]], active=1)
        defending = self.take(defending, kind='challenge', source=2, target=1)
        self.assertEqual(self.labels(defending.players[1].discard), ['Mata - Meat Hut Waitress'], 'Raya banished her')
        self.assertEqual(defending.bag, [], "the opponent's turn")

    def test_rebecca_cunningham_savvy_manager_due_diligence_may_draw_then_choose_and_discard(self):
        """'you may draw a card, then choose and discard a card' (6.1.4); with an empty deck the discard still
        happens once accepted (6.1.2, 6.7.2.3: as much as possible)."""
        rebecca = self.c('Rebecca Cunningham - Savvy Manager')
        s = self.play(self.scenario(hands=[[rebecca, self.abuelita], []], decks=[[self.smash] * 2, [self.geese]], ink=(3, 0)),
                      'Rebecca Cunningham - Savvy Manager')
        self.assertEqual(self.labels(self.settle(s, self.decline).players[0].hand), ['Abuelita - Loving Grandmother'])
        s = self.settle(self.discard_named(self.take(s, kind='resolve', index=0, target=None), 'Smash'))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].discard)),
                         (['Abuelita - Loving Grandmother'], ['Smash']))
        empty = self.play(self.scenario(hands=[[rebecca, self.abuelita], []], decks=[[], [self.geese]], ink=(3, 0)),
                          'Rebecca Cunningham - Savvy Manager')
        empty = self.settle(self.take(empty, kind='resolve', index=0, target=None))
        self.assertEqual((empty.players[0].hand, self.labels(empty.players[0].discard)), ([], ['Abuelita - Loving Grandmother']))


# =====================================================================================================
class RecoveredPage(AuditBase):
    def test_recovered_page_what_is_to_come_look_at_4_may_take_a_character_rest_on_the_bottom(self):
        """'look at the top 4 cards ... You may reveal a character card and put it into your hand. Put the rest on
        the bottom of your deck in any order' (6.1.14, 7.1.4 may fail to find); fewer than 4 cards: all of them."""
        page, fire = self.c('Recovered Page'), self.c('Fire the Cannons!')
        deck = [self.smash, self.abuelita, fire, self.geese, self.smash, self.smash]
        s = self.play(self.scenario(hands=[[page], []], decks=[deck, [self.geese]], ink=(2, 0)), 'Recovered Page')
        s = self.take(s, kind='resolve', index=0, target=None)
        self.assertEqual(self.actions(s), [{'kind': 'vm_look_take', 'index': 1}, {'kind': 'vm_look_take', 'index': 3},
                                           {'kind': 'vm_look_finish'}], 'only the two character cards')
        taken = self.settle(self.take(s, kind='vm_look_take', index=1))
        self.assertEqual(self.labels(taken.players[0].hand), ['Abuelita - Loving Grandmother'])
        self.assertEqual(self.labels(taken.players[0].deck[:2]), ['Smash', 'Smash'], 'the rest went under the untouched cards')
        self.assertEqual(sorted(self.labels(taken.players[0].deck[2:])), sorted(['Smash', 'Fire the Cannons!', 'Abigail & Amelia - Gossiping Geese']))
        declined = self.settle(self.take(s, kind='vm_look_finish'))
        self.assertEqual((declined.players[0].hand, len(declined.players[0].deck)), ([], 6))
        short = self.play(self.scenario(hands=[[page], []], decks=[[self.smash, self.abuelita], [self.geese]], ink=(2, 0)), 'Recovered Page')
        short = self.take(short, kind='resolve', index=0, target=None)
        self.assertEqual(short.selection['count'], 2)

    def test_recovered_page_whispered_power_1_ink_and_banish_it_put_the_top_card_under_your_boost_card(self):
        """'1 ⬡, Banish this item — Put the top card of your deck facedown under one of your characters or locations
        with Boost' (8.4.2, 5.1.1.5): yours only, Boost only (characters and locations); cost paid in full."""
        page, protector = self.c('Recovered Page'), self.c('Rapunzel - Ethereal Protector')
        house = self.c("Scrooge's Counting House - Ebenezer's Office")
        self.assertEqual(self.actions(self.scenario(boards=[[page, protector], []]), 'activate'), [], 'no ink')
        s = self.scenario(boards=[[page, protector, house, self.abuelita], [protector]], decks=[[self.smash, self.geese], [self.geese]],
                          ink=(1, 0))
        s = self.take(s, kind='activate', source=1)
        self.assertEqual(self.labels(s.players[0].discard), ['Recovered Page'])
        self.assertEqual(self.targets(s), [2, 3], 'your Boost character and Boost location')
        s = self.settle(self.take(s, kind='resolve_action', target=2))
        under = self.board(s, 0, 'Rapunzel - Ethereal Protector').under
        self.assertEqual(([self.label(u['card']) for u in under], under[0]['faceup'], len(s.players[0].deck)), (['Smash'], False, 1))


if __name__ == '__main__':
    unittest.main()
