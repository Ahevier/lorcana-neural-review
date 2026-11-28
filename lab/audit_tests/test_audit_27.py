"""Card-by-card rules audit, batch 27 (Red Alert .. Sarabi - Protecting the Pride).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings about the Rust engine are in data/audit-notes/27.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_27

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
BATCH = BATCHES / '27.txt'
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
    def callaghan(self):  # vanilla 5-cost 7/6, lore 1
        return self.c('Abigail Callaghan - Seasoned Test Pilot')

    @property
    def prince_ali(self):  # Ward, 2/2
        return self.c('Aladdin - Prince Ali')

    @property
    def cove(self):  # location, move cost 1, willpower 6
        return self.c('Hidden Cove - Tranquil Haven')

    @property
    def wanderer(self):  # Robin Hood - Desert Wanderer: vanilla 1-cost 1/3, lore 1 (Dreamborn Hero)
        return self.c('Robin Hood - Desert Wanderer')

    @property
    def daydreamer(self):  # Robin Hood - Daydreamer: vanilla 6-cost 4/5, lore 4
        return self.c('Robin Hood - Daydreamer')

    @staticmethod
    def at(card, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': card, 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

    def exerted(self, card, **extra):
        return self.at(card, ready=False, **extra)

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), discards=None, active=0,
                 filler=True):
        fill = [self.geese] * 6 if filler else []
        s = self.e.scenario(hands=hands, boards=boards, decks=decks if decks is not None else [fill, list(fill)],
                            ink=ink, lore=lore)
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

    def hand_label(self, s, a):
        return self.label(s.players[s.active].hand[a['index']])

    def play(self, s, label, **extra):
        return self.step(s, lambda a: a['kind'] == 'play' and self.hand_label(s, a) == label
                         and all(a.get(k) == v for k, v in extra.items()))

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

    def test_vanilla_cards_have_no_programs(self):
        """Robin Hood - Daydreamer and Robin Hood - Desert Wanderer print no ability."""
        for label in ('Robin Hood - Daydreamer', 'Robin Hood - Desert Wanderer'):
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], {}))



# =====================================================================================================
class Actions(AuditBase):
    def test_red_alert_banishes_chosen_character_with_3_strength_or_less_and_monster_costs_opponent_1_lore(self):
        """6.1.3.1 limiter 'with 3 \u00a4 or less' uses current strength; Ward (8.15.1); 6.1.2 second sentence
        resolves on its own; 'If you have a Monster character in play' is checked as it resolves."""
        red_alert, roz, cetus = self.c('Red Alert'), self.c('Roz - Always Watching'), self.c('Cetus - Mighty Serpent')
        inklands = self.c('Remote Inklands - Desert Ruins')
        s = self.scenario(hands=[[red_alert], []], ink=(4, 0), lore=(0, 3),
                          boards=[[roz, inklands, self.at(self.geese, 2)], [self.abuelita, self.callaghan, self.prince_ali]])
        s = self.play(s, 'Red Alert')
        # Roz (2) and the opposing Abuelita (3); not the 7-strength pilot, not Ward, not the geese at +2 (4).
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 4])
        s = self.settle(self.take(s, target=4))
        self.assertEqual((self.labels(s.players[1].discard), s.players[1].lore), (['Abuelita - Loving Grandmother'], 2))
        no_monster = self.scenario(hands=[[red_alert], []], boards=[[self.geese], [self.abuelita]], ink=(4, 0), lore=(0, 3))
        no_monster = self.settle(self.take(self.play(no_monster, 'Red Alert'), target=2))
        self.assertEqual((self.board_labels(no_monster, 1), no_monster.players[1].lore), ([], 3))
        no_target = self.scenario(hands=[[red_alert], []], boards=[[cetus], [self.callaghan]], ink=(4, 0), lore=(0, 3))
        no_target = self.play(no_target, 'Red Alert')
        self.assertEqual(self.actions(no_target), [{'kind': 'resolve_action', 'no_target': True}])
        self.assertEqual(self.settle(no_target).players[1].lore, 2)
        at_zero = self.scenario(hands=[[red_alert], []], boards=[[cetus], [self.abuelita]], ink=(4, 0))
        self.assertEqual(self.settle(self.play(at_zero, 'Red Alert')).players[1].lore, 0)

    def test_red_moon_ritual_banishes_any_chosen_character_ward_excluded(self):
        """'Banish chosen character': any character, yours too (6.1.3.1); opposing Ward can't be chosen (8.15.1);
        cost 7 paid in full (1.5.3) when not sung (Sing Together itself is audited with the keywords)."""
        ritual = self.c('Red Moon Ritual')
        self.assertEqual(self.plays(self.scenario(hands=[[ritual], []], ink=(6, 0)), 'Red Moon Ritual'), [])
        s = self.scenario(hands=[[ritual], []], boards=[[self.geese], [self.callaghan, self.prince_ali]], ink=(7, 0))
        s = self.play(s, 'Red Moon Ritual')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2])
        s = self.settle(self.take(s, target=2))
        self.assertEqual((self.board_labels(s, 1), s.players[0].ready_ink), (['Aladdin - Prince Ali'], 0))

    def test_remember_me_play_characters_from_discard_this_turn_exerted_with_a_name_lock(self):
        """'For the rest of this turn, you may play characters from your discard' (paid normally, Shift too);
        'they enter play exerted'; 'you can't play characters with the same name as characters you played
        this way this turn' (from hand too); 6.1.13.4 it ends with the turn; items are not characters."""
        remember, happy, honey = self.c('Remember Me'), self.c('Happy - Joyful Adventurer'), self.c('Pot of Honey')
        s = self.scenario(hands=[[remember, happy], []], ink=(12, 0), discards=[[happy, happy, self.abuelita, honey], []])
        s = self.settle(self.play(s, 'Remember Me'))
        self.assertEqual(sorted(a['index'] for a in self.actions(s, 'play_rule')), [0, 1, 2])
        self.assertTrue(all(a['exerted'] and a['method'] == 'paid' for a in self.actions(s, 'play_rule')))
        s = self.settle(self.take(s, kind='play_rule', index=0))
        self.assertEqual([(self.label(b.card), b.ready) for b in s.players[0].board], [('Happy - Joyful Adventurer', False)])
        self.assertEqual(s.players[0].ready_ink, 4)  # 6 for the song, 2 for Happy
        # The other Happy (discard) and the Happy in hand are locked; Abuelita is still playable.
        self.assertEqual([(a['kind'], self.label(s.players[0].discard[a['index']])) for a in self.actions(s)
                          if a['kind'] in ('play', 'play_rule')], [('play_rule', 'Abuelita - Loving Grandmother')])
        s = self.settle(self.take(s, kind='play_rule'))
        self.assertEqual([b.ready for b in s.players[0].board], [False, False])
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.actions(s, 'play_rule'), [])
        shift = self.scenario(hands=[[remember], []], boards=[[self.wanderer], []], ink=(9, 0),
                              discards=[[self.c('Robin Hood - Champion of Sherwood')], []])
        shift = self.settle(self.play(shift, 'Remember Me'))
        self.assertEqual([(a['method'], a['exerted']) for a in self.actions(shift, 'play_rule')], [('shift', True)])

    def test_right_behind_you_draws_then_may_play_a_seven_dwarfs_character_free_with_a_dwarf_and_a_princess(self):
        """6.1.2 in order: draw first, then the 'If ...' (6.1.16.2) checks your board; 'you may' (6.1.4);
        'for free' (6.1.7); only Seven Dwarfs characters; your own Dwarf and Princess are needed."""
        rby, happy, grumpy = self.c('Right Behind You'), self.c('Happy - Joyful Adventurer'), self.c('Grumpy - Soreheaded Miner')
        tiana = self.c('Tiana - Diligent Waitress')
        s = self.scenario(hands=[[rby, happy, self.geese], []], boards=[[happy, tiana], []], decks=[[grumpy, self.geese], [self.geese]],
                          ink=(3, 0))
        s = self.take(self.take(self.play(s, 'Right Behind You'), kind='resolve_action'), kind='vm_optional', accept=True)
        self.assertEqual(sorted(self.label(s.players[0].hand[a['index']]) for a in self.actions(s)),
                         ['Grumpy - Soreheaded Miner', 'Happy - Joyful Adventurer'])  # the drawn Grumpy too
        s = self.settle(self.step(s, lambda a: self.label(s.players[0].hand[a['index']]) == 'Grumpy - Soreheaded Miner'))
        self.assertEqual((self.board_labels(s, 0)[-1], s.players[0].ready_ink), ('Grumpy - Soreheaded Miner', 0))
        for own, opposing in (([happy], [tiana]), ([tiana], [happy])):
            with self.subTest(own=self.labels(own)):
                s = self.scenario(hands=[[rby, happy], []], boards=[own, opposing], decks=[[grumpy], [self.geese]], ink=(3, 0))
                s = self.settle(self.take(self.play(s, 'Right Behind You'), kind='resolve_action'))
                self.assertEqual(self.labels(s.players[0].hand), ['Happy - Joyful Adventurer', 'Grumpy - Soreheaded Miner'])
                self.assertEqual(len(s.players[0].board), 1)
        declined = self.scenario(hands=[[rby, happy], []], boards=[[happy, tiana], []], decks=[[grumpy], [self.geese]], ink=(3, 0))
        declined = self.settle(self.take(self.take(self.play(declined, 'Right Behind You'), kind='resolve_action'),
                                         kind='vm_optional', accept=False))
        self.assertEqual(len(declined.players[0].hand), 2)

    def test_sabotage_banishes_chosen_item_or_location_and_all_others_with_the_same_name(self):
        """'all other items or locations with the same name': the name without the version (5.3.6.1, 5.6.5.1),
        both players' cards; characters can't be chosen."""
        sabotage, honey, badge = self.c('Sabotage'), self.c('Pot of Honey'), self.c("Detective's Badge")
        legends, vine = self.c('Ring of Stones - Place of Legends'), self.c('Ring of Stones - Taken by the Vine')
        tundra = self.c('Zootopia - Tundratown')
        s = self.scenario(hands=[[sabotage], []], boards=[[honey, badge, legends], [honey, self.geese, vine, tundra]], ink=(3, 0))
        s = self.play(s, 'Sabotage')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 3, 4, 6, 7])
        honey_gone = self.settle(self.take(s, target=1))
        self.assertEqual((self.board_labels(honey_gone, 0), self.board_labels(honey_gone, 1)),
                         (["Detective's Badge", 'Ring of Stones - Place of Legends'],
                          ['Abigail & Amelia - Gossiping Geese', 'Ring of Stones - Taken by the Vine', 'Zootopia - Tundratown']))
        rings_gone = self.settle(self.take(s, target=6))
        self.assertEqual((self.board_labels(rings_gone, 0), self.board_labels(rings_gone, 1)),
                         (['Pot of Honey', "Detective's Badge"],
                          ['Pot of Honey', 'Abigail & Amelia - Gossiping Geese', 'Zootopia - Tundratown']))

    def test_salvage_operation_returns_an_item_card_and_gains_1_lore_with_a_4_willpower_character(self):
        """Return an item card (yours, from your discard) to hand; 'If you have a character with 4 \u26c9 or
        more in play' counts only your characters; the second sentence resolves even with no item (6.1.2)."""
        salvage, honey, badge = self.c('Salvage Operation'), self.c('Pot of Honey'), self.c("Detective's Badge")
        climber = self.c('Mike Wazowski - Heroic Climber')  # 0/4
        s = self.scenario(hands=[[salvage], []], boards=[[climber], [self.callaghan]], ink=(2, 0),
                          discards=[[honey, self.geese, badge], [honey]])
        s = self.take(self.play(s, 'Salvage Operation'), kind='resolve_action')
        self.assertEqual(sorted(self.label(s.players[0].discard[a['index']]) for a in self.actions(s)),
                         ["Detective's Badge", 'Pot of Honey'])
        s = self.settle(self.step(s, lambda a: self.label(s.players[0].discard[a['index']]) == "Detective's Badge"))
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].lore), (["Detective's Badge"], 1))
        weak = self.scenario(hands=[[salvage], []], boards=[[self.abuelita], [self.callaghan]], ink=(2, 0), discards=[[honey], []])
        weak = self.settle(self.play(weak, 'Salvage Operation'))
        self.assertEqual((self.labels(weak.players[0].hand), weak.players[0].lore), (['Pot of Honey'], 0))
        no_item = self.scenario(hands=[[salvage], []], boards=[[climber], []], ink=(2, 0), discards=[[self.geese], []])
        no_item = self.settle(self.play(no_item, 'Salvage Operation'))
        self.assertEqual((no_item.players[0].hand, no_item.players[0].lore), ([], 1))


class Locations(AuditBase):
    def test_remote_inklands_eroding_winds_mills_your_top_card_at_the_start_of_your_turn(self):
        """'At the start of your turn' (6.2.2; before the draw, 3.2); only its controller's turn; an empty
        deck mills nothing (6.1.2)."""
        inklands, happy = self.c('Remote Inklands - Desert Ruins'), self.c('Happy - Joyful Adventurer')
        s = self.scenario(boards=[[inklands], [inklands]], decks=[[happy, self.abuelita, self.geese], [self.callaghan, self.geese]],
                          active=1)
        s = self.take(s, kind='end')
        self.assertEqual(len(s.bag), 1)
        s = self.settle(s)
        self.assertEqual((self.labels(s.players[0].discard), self.labels(s.players[0].hand)),
                         (['Happy - Joyful Adventurer'], ['Abuelita - Loving Grandmother']))
        self.assertEqual(s.players[1].discard, [])
        one = self.settle(self.take(self.scenario(boards=[[inklands], []], decks=[[happy], [self.geese]], active=1), kind='end'))
        self.assertEqual((self.labels(one.players[0].discard), one.players[0].hand, one.winner), (['Happy - Joyful Adventurer'], [], None))

    def test_remote_inklands_successful_expedition_characters_get_plus2_strength_while_here(self):
        """6.1.13.5 'while here': only characters at this location."""
        inklands = self.c('Remote Inklands - Desert Ruins')
        s = self.scenario(boards=[[inklands, self.at(self.geese, 1), self.abuelita], []], ink=(2, 0))
        self.assertEqual([self.e.stat(b, 'strength', s) for b in s.players[0].board[1:]], [4, 3])
        s = self.settle(self.take(s, kind='move', source=3, target=1))
        self.assertEqual(self.stat(s, 0, 'Abuelita - Loving Grandmother', 'strength'), 5)

    def test_ring_of_stones_place_of_legends_exerted_characters_move_free_and_once_per_turn_gain_1_lore(self):
        """FOLLOW YOUR FATE: only exerted characters move for free (a ready one pays 3, 4.7.3.4).
        PART THE VEIL: 'Once during your turn' (6.1.13.2) per copy, resets next turn."""
        legends = self.c('Ring of Stones - Place of Legends')
        s = self.scenario(boards=[[legends, self.exerted(self.geese), self.geese, self.exerted(self.abuelita)], []], ink=(3, 0))
        s = self.settle(self.take(s, kind='move', source=2))
        self.assertEqual((s.players[0].ready_ink, s.players[0].lore), (3, 1))
        s = self.take(s, kind='move', source=4)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        s = self.settle(s)
        self.assertEqual((s.players[0].ready_ink, s.players[0].lore), (3, 1))
        s = self.settle(self.take(s, kind='move', source=3))
        self.assertEqual((s.players[0].ready_ink, s.players[0].lore), (0, 1))
        self.assertEqual(self.actions(self.scenario(boards=[[legends, self.geese], []], ink=(2, 0)), 'move'), [])
        two = self.scenario(boards=[[legends, legends, self.exerted(self.geese), self.exerted(self.abuelita)], []])
        two = self.settle(self.take(self.settle(self.take(two, kind='move', source=3, target=1)), kind='move', source=4, target=2))
        self.assertEqual(two.players[0].lore, 2, 'each copy checks its own once')
        nxt = self.end_turn(self.end_turn(self.scenario(boards=[[legends, self.exerted(self.geese), self.abuelita], []])))
        nxt = self.settle(self.take(nxt, kind='quest', source=3))
        before = nxt.players[0].lore
        nxt = self.settle(self.take(nxt, kind='move', source=3))
        self.assertEqual(nxt.players[0].lore, before + 1)

    def test_ring_of_stones_taken_by_the_vine_your_floodborn_characters_get_plus1_lore(self):
        """'Your Floodborn characters': not only those here; opposing Floodborn and your other characters unchanged."""
        vine, li_shang = self.c('Ring of Stones - Taken by the Vine'), self.c('Li Shang - Valiant Leader')
        s = self.scenario(boards=[[vine, li_shang, self.geese], [li_shang]])
        self.assertEqual((self.stat(s, 0, 'Li Shang - Valiant Leader', 'lore'), self.stat(s, 0, 'Abigail & Amelia - Gossiping Geese', 'lore'),
                          self.stat(s, 1, 'Li Shang - Valiant Leader', 'lore')), (3, 2, 2))
        self.assertEqual(self.settle(self.take(s, kind='quest', source=2)).players[0].lore, 3)


class Items(AuditBase):
    def test_retro_evolution_device_banish_your_character_to_play_one_costing_up_to_2_more_for_free(self):
        """Costs (1.5.3, 6.3.1): exert, 1 ink and banishing a chosen character of yours, all paid in full;
        the play is mandatory, from hand, for free (6.1.7), characters only, cost <= banished cost + 2."""
        device, happy, honey = self.c('Retro Evolution Device'), self.c('Happy - Joyful Adventurer'), self.c('Pot of Honey')
        s = self.scenario(hands=[[self.abuelita, self.callaghan, happy, self.daydreamer, honey], []],
                          boards=[[device, self.geese, self.prince_ali], [self.geese]], ink=(1, 0))
        self.assertEqual(sorted(a['extra_costs'][0]['values'][0] for a in self.actions(s, 'activate')), [2, 3], 'only your characters')
        s = self.step(s, lambda a: a['kind'] == 'activate' and a['extra_costs'][0]['values'] == [2])
        self.assertEqual((self.labels(s.players[0].discard), s.players[0].ready_ink), (['Abigail & Amelia - Gossiping Geese'], 0))
        s = self.take(s, kind='resolve_action')
        self.assertEqual(sorted(self.label(s.players[0].hand[a['index']]) for a in self.actions(s)),
                         ['Abuelita - Loving Grandmother', 'Happy - Joyful Adventurer'])  # cost 3 and 2; not 5, 6 or the item
        self.assertTrue(all(a['method'] == 'free' for a in self.actions(s)))
        s = self.settle(self.step(s, lambda a: self.label(s.players[0].hand[a['index']]) == 'Abuelita - Loving Grandmother'))
        self.assertEqual(self.board_labels(s, 0), ['Retro Evolution Device', 'Aladdin - Prince Ali', 'Abuelita - Loving Grandmother'])
        self.assertFalse(s.players[0].board[0].ready)

    def test_retro_evolution_device_cannot_be_used_without_ink_or_a_character_to_banish(self):
        """1.5.3 / 4.4.3.4: every cost must be payable in full; with nothing playable the effect does nothing."""
        device = self.c('Retro Evolution Device')
        self.assertEqual(self.actions(self.scenario(hands=[[self.abuelita], []], boards=[[device], [self.geese]], ink=(1, 0)), 'activate'), [])
        self.assertEqual(self.actions(self.scenario(hands=[[self.abuelita], []], boards=[[device, self.geese], []]), 'activate'), [])
        s = self.scenario(hands=[[self.callaghan], []], boards=[[device, self.geese], []], ink=(1, 0))
        s = self.settle(self.take(self.take(s, kind='activate'), kind='resolve_action'))
        self.assertEqual((self.board_labels(s, 0), self.labels(s.players[0].hand)),
                         (['Retro Evolution Device'], ['Abigail Callaghan - Seasoned Test Pilot']))

    def test_rivera_family_photo_choose_one_mill_2_or_gain_1_lore_with_10_cards_in_your_discard(self):
        """6.1.5.2-style choice of one mode; the lore mode's 'If' is checked as it resolves; costs exert + 1 ink."""
        photo = self.c('Rivera Family Photo')

        def chosen(mode, discard, deck, offered=(0, 1)):
            s = self.scenario(boards=[[photo], []], decks=[deck, [self.geese]], ink=(1, 0), discards=[discard, []])
            s = self.take(self.take(s, kind='activate'), kind='resolve_action')
            self.assertEqual(self.actions(s), [{'kind': 'vm_branch', 'index': i} for i in offered])
            return self.settle(self.take(s, kind='vm_branch', index=mode))
        # 6.1.5.2 with 6.1.16.2 / 6.7.2.1 (unit choose_one_modes_residue, A09): with fewer than 10 cards in the
        # discard the lore mode's "if" is false, so it can't be done at all and isn't offered
        # (docs/RULES-DECISIONS.md section 8, decision 4); only the mill is. These used to offer both modes, and
        # choosing the lore mode with 9 cards gained nothing. A deck shorter than 2 is a mill done in part (1.2.3).
        milled = chosen(0, [self.geese] * 9, [self.abuelita, self.geese, self.callaghan], offered=(0,))
        self.assertEqual((len(milled.players[0].discard), self.labels(milled.players[0].deck), milled.players[0].lore),
                         (11, ['Abigail Callaghan - Seasoned Test Pilot'], 0))
        self.assertEqual((milled.players[0].ready_ink, milled.players[0].board[0].ready), (0, False))
        self.assertEqual(chosen(1, [self.geese] * 10, [self.abuelita]).players[0].lore, 1)
        short = chosen(0, [], [self.abuelita], offered=(0,))
        self.assertEqual((self.labels(short.players[0].discard), short.players[0].deck), (['Abuelita - Loving Grandmother'], []))
        self.assertEqual(self.actions(self.scenario(boards=[[photo], []]), 'activate'), [])

    def test_rose_lantern_moves_1_damage_counter_from_chosen_character_to_chosen_opposing_character(self):
        """1.9.2.4 move = remove + put (not to the same card); Ward on either end (8.15.1); costs exert + 2 ink."""
        lantern = self.c('Rose Lantern')
        s = self.scenario(boards=[[lantern, self.at(self.geese, damage=1), self.abuelita],
                                  [self.at(self.abuelita, damage=2), self.callaghan, self.prince_ali]], ink=(2, 0))
        s = self.take(s, kind='activate')
        options = {(a['target'], a['to_target']) for a in self.actions(s)}
        self.assertEqual(options, {(2, 4), (2, 5), (3, 4), (3, 5), (4, 5), (5, 4)})
        s = self.settle(self.take(s, target=2, to_target=4))
        self.assertEqual(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').damage, 0)
        self.assertEqual(self.labels(s.players[1].discard), ['Abuelita - Loving Grandmother'])  # 3 damage on 3 willpower
        self.assertEqual((s.players[0].ready_ink, s.players[0].board[0].ready), (0, False))
        self.assertEqual(self.actions(self.scenario(boards=[[lantern, self.at(self.geese, damage=1)], [self.abuelita]], ink=(1, 0)), 'activate'), [])

    def test_safety_rope_grab_hold_may_put_a_character_card_from_your_discard_on_top_of_your_deck(self):
        """'you may' (6.1.4); only character cards; 'on the top of your deck'."""
        rope, honey = self.c('Safety Rope'), self.c('Pot of Honey')
        s = self.scenario(hands=[[rope], []], decks=[[self.geese, self.geese], [self.geese]], ink=(2, 0),
                          discards=[[self.abuelita, honey, self.callaghan], []])
        s = self.take(self.play(s, 'Safety Rope'), kind='resolve', target=None)
        self.assertEqual(sorted(self.label(s.players[0].discard[a['index']]) for a in self.actions(s)),
                         ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother'])
        s = self.settle(self.step(s, lambda a: self.label(s.players[0].discard[a['index']]) == 'Abigail Callaghan - Seasoned Test Pilot'))
        self.assertEqual(self.labels(s.players[0].deck)[0], 'Abigail Callaghan - Seasoned Test Pilot')
        declined = self.scenario(hands=[[rope], []], ink=(2, 0), discards=[[self.abuelita], []])
        declined = self.settle(self.take(self.play(declined, 'Safety Rope'), kind='resolve', skip=True))
        self.assertEqual(self.labels(declined.players[0].discard), ['Abuelita - Loving Grandmother'])

    def test_safety_rope_pack_it_up_may_banish_itself_at_the_end_of_your_turn_to_draw(self):
        """'At the end of your turn' (your turn only); '[A] to [B]' (6.1.5.1): banish then draw; declining keeps it;
        with an empty deck [A] still happens and the turn ends with no deck (1.8.1.2)."""
        rope = self.c('Safety Rope')
        s = self.take(self.scenario(boards=[[rope], []], decks=[[self.abuelita], [self.geese]]), kind='end')
        self.assertEqual(len(s.bag), 1)
        accepted = self.settle(s, self.accept)
        self.assertEqual((accepted.players[0].board, self.labels(accepted.players[0].discard), self.labels(accepted.players[0].hand)),
                         ([], ['Safety Rope'], ['Abuelita - Loving Grandmother']))
        declined = self.settle(s, self.decline)
        self.assertEqual((self.board_labels(declined, 0), declined.players[0].hand), (['Safety Rope'], []))
        self.assertEqual(self.take(self.scenario(boards=[[rope], []], active=1), kind='end').bag, [])
        empty = self.settle(self.take(self.scenario(boards=[[rope], []], decks=[[], [self.geese]]), kind='end'), self.accept)
        self.assertEqual((self.labels(empty.players[0].discard), empty.winner), (['Safety Rope'], 1))



class CharactersReubenToRobin(AuditBase):
    def test_reuben_lunch_special_removes_up_to_2_damage_and_discounts_the_next_character_this_turn(self):
        """'up to 2' (6.1.3, 0 allowed, capped by the damage there); 'chosen character of yours'; 'For each 1
        damage removed this way' (6.1.8); 'the next character you play this turn' (an item doesn't use it;
        6.1.13.4 it ends with the turn); 6.3.1.1 a wet Reuben can't exert."""
        reuben, honey, happy = self.c('Reuben - Sandwich Expert'), self.c('Pot of Honey'), self.c('Happy - Joyful Adventurer')
        s = self.scenario(boards=[[reuben, self.at(self.callaghan, damage=3), self.at(self.geese, damage=1)],
                                  [self.at(self.abuelita, damage=2)]])
        s = self.take(s, kind='activate')
        self.assertEqual({(a['target'], a['amount']) for a in self.actions(s)},
                         {(1, 0), (2, 0), (2, 1), (2, 2), (3, 0), (3, 1)})

        def lunch(amount, ink, hand):
            st = self.scenario(hands=[hand, []], boards=[[reuben, self.at(self.callaghan, damage=3)], []], ink=(ink, 0))
            return self.settle(self.take(self.take(st, kind='activate'), target=2, amount=amount))
        s = lunch(2, 2, [honey, self.abuelita, happy])
        self.assertEqual(self.board(s, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 1)
        s = self.settle(self.play(s, 'Pot of Honey'))  # an item: full price, discount kept
        self.assertEqual(s.players[0].ready_ink, 1)
        s = self.settle(self.play(s, 'Abuelita - Loving Grandmother'))  # 3 - 2
        self.assertEqual(s.players[0].ready_ink, 0)
        s = self.settle(self.play(lunch(2, 3, [self.abuelita, happy]), 'Abuelita - Loving Grandmother'))
        self.assertEqual(s.players[0].ready_ink, 2)
        self.assertEqual(self.settle(self.play(s, 'Happy - Joyful Adventurer')).players[0].ready_ink, 0, 'only the next character')
        self.assertEqual(self.actions(lunch(1, 0, [happy]), 'play'), [])
        self.assertEqual(len(self.actions(lunch(2, 0, [happy]), 'play')), 1)
        self.assertEqual(self.actions(self.end_turn(self.end_turn(lunch(2, 0, [happy]))), 'play'), [])
        self.assertEqual(self.actions(self.scenario(boards=[[{'card': reuben, 'dry': False}, self.at(self.geese, damage=1)], []]), 'activate'), [])

    def test_rex_run_away_gains_1_lore_only_when_banished_during_an_opponents_turn(self):
        """6.1.13.1 'During an opponent's turn'; 'when this character is banished' by any means; Bodyguard 1."""
        rex, red_alert = self.c('Rex - Protective Dinosaur'), self.c('Red Alert')
        s = self.settle(self.take(self.scenario(boards=[[self.exerted(rex)], [self.abuelita]], active=1), kind='challenge'))
        self.assertEqual((s.players[0].lore, self.labels(s.players[0].discard)), (1, ['Rex - Protective Dinosaur']))
        s = self.scenario(hands=[[], [red_alert]], boards=[[rex], []], ink=(0, 4), active=1)
        self.assertEqual(self.settle(self.play(s, 'Red Alert')).players[0].lore, 1)
        own_turn = self.take(self.scenario(boards=[[rex], [self.exerted(self.abuelita)]]), kind='challenge')
        self.assertEqual(own_turn.bag, [])
        self.assertEqual((self.settle(own_turn).players[0].lore, self.labels(own_turn.players[0].discard)),
                         (0, ['Rex - Protective Dinosaur']))
        self.assertEqual([a['exerted'] for a in self.plays(self.scenario(hands=[[rex], []], ink=(2, 0)), 'Rex - Protective Dinosaur')],
                         [False, True])

    def test_robin_hood_capable_fighter_skirmish_deals_1_damage_to_chosen_character(self):
        """'chosen character': any non-Ward character, himself included; 6.3.1.1 needs a dry, ready Robin."""
        fighter = self.c('Robin Hood - Capable Fighter')
        s = self.take(self.scenario(boards=[[fighter, self.geese], [self.at(self.abuelita, damage=2), self.prince_ali]]), kind='activate')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2, 3])
        s = self.settle(self.take(s, target=3))
        self.assertEqual((self.labels(s.players[1].discard), s.players[0].board[0].ready), (['Abuelita - Loving Grandmother'], False))
        himself = self.settle(self.take(self.take(self.scenario(boards=[[fighter], []]), kind='activate'), target=1))
        self.assertEqual(self.board(himself, 0, 'Robin Hood - Capable Fighter').damage, 1)
        for spec in ({'card': fighter, 'dry': False}, self.exerted(fighter)):
            self.assertEqual(self.actions(self.scenario(boards=[[spec], [self.abuelita]]), 'activate'), [])

    def test_robin_hood_champion_of_sherwood_skilled_combatant_2_lore_when_he_banishes_a_character_on_your_turn(self):
        """'During your turn' (6.1.13.1); 'another character' (not a location, 6.1.6); fires even if he is
        banished in the same challenge (both triggers go to the bag)."""
        champion, tundra = self.c('Robin Hood - Champion of Sherwood'), self.c('Zootopia - Tundratown')
        s = self.settle(self.take(self.scenario(boards=[[champion], [self.exerted(self.abuelita)]]), kind='challenge'))
        self.assertEqual(s.players[0].lore, 2)
        loc = self.take(self.scenario(boards=[[champion], [self.at(tundra, damage=3)]]), kind='challenge')
        self.assertEqual((loc.bag, self.board_labels(loc, 1)), ([], []))
        defending = self.take(self.scenario(boards=[[self.exerted(champion)], [self.abuelita]], active=1), kind='challenge')
        self.assertEqual((defending.bag, self.board_labels(defending, 1)), ([], []))
        trade = self.take(self.scenario(boards=[[self.at(champion, damage=4)], [self.exerted(self.abuelita)]],
                                        decks=[[self.geese], [self.geese]]), kind='challenge')
        self.assertEqual(len(trade.bag), 2)
        trade = self.settle(trade, self.accept)
        self.assertEqual((trade.players[0].lore, len(trade.players[0].hand)), (2, 1))

    def test_robin_hood_champion_of_sherwood_the_good_of_others_may_draw_when_banished_in_a_challenge(self):
        """'When this character is banished in a challenge, you may draw a card' (6.1.4), on any turn."""
        champion = self.c('Robin Hood - Champion of Sherwood')
        s = self.take(self.scenario(boards=[[self.exerted(champion)], [self.callaghan]], active=1,
                                    decks=[[self.geese], [self.geese]]), kind='challenge')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'target': None}, {'kind': 'resolve', 'index': 0, 'skip': True}])
        self.assertEqual(len(self.settle(s, self.accept).players[0].hand), 1)
        self.assertEqual(len(self.settle(s, self.decline).players[0].hand), 0)
        # Banished by an action (Red Alert: 3 strength or less), not in a challenge: no trigger.
        action = self.scenario(hands=[[], [self.c('Red Alert')]], boards=[[champion], []], ink=(0, 4), active=1)
        action = self.take(self.play(action, 'Red Alert'), kind='resolve_action', target=1)
        self.assertEqual((self.labels(action.players[0].discard), action.bag), (['Robin Hood - Champion of Sherwood'], []))

    def test_robin_hood_created_by_the_vine_keen_eyed_your_floodborn_characters_gain_alert(self):
        """Alert (challenge as if Evasive) for your Floodborn characters, himself included; not others."""
        vine, li_shang, dash = self.c('Robin Hood - Created by the Vine'), self.c('Li Shang - Valiant Leader'), self.c('Dash Parr - Dodgeball Dynamo')
        s = self.scenario(boards=[[vine, li_shang, self.geese], [self.exerted(dash), li_shang]])
        self.assertEqual((self.kw(s, 0, 'Robin Hood - Created by the Vine'), self.kw(s, 0, 'Li Shang - Valiant Leader'),
                          self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.kw(s, 1, 'Li Shang - Valiant Leader')),
                         ({'Alert': 1}, {'Shift': 4, 'Alert': 1}, {}, {'Shift': 4}))
        self.assertEqual(self.actions(s, 'challenge'), [{'kind': 'challenge', 'source': 1, 'target': 4},
                                                        {'kind': 'challenge', 'source': 2, 'target': 4}])

    def test_robin_hood_ephemeral_archer_expert_shot_up_to_2_chosen_characters_only_with_a_card_under_him(self):
        """6.2.4 'if there's a card under him' checked on resolution; 'up to 2 chosen' (6.1.3: 0-2 different
        characters, any side, Ward excluded)."""
        archer = self.c('Robin Hood - Ephemeral Archer')

        def quest(under=True):
            spec = self.at(archer, under=[{'card': self.geese}]) if under else self.at(archer)
            s = self.scenario(boards=[[spec, self.geese], [self.at(self.abuelita, damage=2), self.callaghan, self.prince_ali]])
            return self.take(self.take(s, kind='quest'), kind='resolve')
        s = quest()
        self.assertEqual(sorted(a.get('target', 0) for a in self.actions(s)), [0, 1, 2, 3, 4])
        s = self.take(s, kind='vm_damage_choose', target=3)
        s = self.settle(self.take(s, kind='vm_damage_choose', target=4))
        self.assertEqual([(self.label(b.card), b.damage) for b in s.players[1].board],
                         [('Abigail Callaghan - Seasoned Test Pilot', 1), ('Aladdin - Prince Ali', 0)])
        self.assertEqual((self.labels(s.players[1].discard), s.players[0].lore), (['Abuelita - Loving Grandmother'], 2))
        none = self.settle(self.take(quest(), kind='vm_damage_finish'))
        self.assertEqual([b.damage for b in none.players[1].board], [2, 0, 0])
        s = self.take(self.scenario(boards=[[self.at(archer), self.geese], [self.abuelita]]), kind='quest')
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'condition_false': True}])
        self.assertEqual(self.settle(s).players[1].board[0].damage, 0)

    def test_robin_hood_unrivaled_archer_feed_the_poor_draws_if_an_opponent_has_more_cards_in_hand(self):
        """6.2.4: the hand sizes are compared as it resolves (Robin is already in play); equal hands: no draw."""
        archer = self.c('Robin Hood - Unrivaled Archer')
        for own, opposing, drawn in (([self.geese], [self.geese, self.geese], True), ([self.geese, self.geese], [self.geese, self.geese], False),
                                     ([], [], False)):
            with self.subTest(own=len(own), opposing=len(opposing)):
                s = self.scenario(hands=[[archer] + own, opposing], ink=(6, 0), decks=[[self.abuelita], [self.geese]])
                s = self.settle(self.play(s, 'Robin Hood - Unrivaled Archer'))
                self.assertEqual(len(s.players[0].hand), len(own) + drawn)

    def test_robin_hood_unrivaled_archer_good_shot_evasive_only_during_your_turn(self):
        """6.1.13.1 'During your turn, this character gains Evasive'."""
        archer, dash = self.c('Robin Hood - Unrivaled Archer'), self.c('Dash Parr - Dodgeball Dynamo')
        s = self.scenario(boards=[[archer], [self.exerted(dash)]])
        self.assertEqual((self.kw(s, 0, 'Robin Hood - Unrivaled Archer'), self.actions(s, 'challenge')),
                         ({'Evasive': 1}, [{'kind': 'challenge', 'source': 1, 'target': 2}]))
        s = self.scenario(boards=[[self.exerted(archer)], [self.callaghan]], active=1)
        self.assertEqual((self.kw(s, 0, 'Robin Hood - Unrivaled Archer'), self.actions(s, 'challenge')),
                         ({}, [{'kind': 'challenge', 'source': 2, 'target': 1}]))



class CharactersRollerBobToSarabi(AuditBase):
    def test_roller_bob_time_to_move_put_2_character_cards_on_the_bottom_to_gain_rush_this_turn(self):
        """'you may [A] to [B]' (6.1.4, 6.1.5.1): [A] = 2 character cards from your discard to the bottom of your
        deck; [B] = Rush this turn (6.1.13.4). With 1 card, [A] is done as far as possible and [B] doesn't
        happen (6.1.2, 6.1.5.1 Example B); declining moves nothing."""
        bob, honey = self.c("Roller Bob - Sid's Toy"), self.c('Pot of Honey')

        def played(discard):
            s = self.scenario(hands=[[bob], []], boards=[[], [self.exerted(self.abuelita)]], ink=(3, 0),
                              discards=[discard, []], decks=[[self.callaghan], [self.geese]])
            return self.play(s, "Roller Bob - Sid's Toy")
        s = self.take(played([self.geese, honey, self.abuelita, self.callaghan]), kind='resolve', target=None)
        self.assertEqual(sorted(a['index'] for a in self.actions(s)), [0, 2, 3], 'character cards only')
        s = self.settle(self.take(self.take(s, kind='vm_zone_pick', index=2), kind='vm_zone_pick', index=3))
        self.assertEqual(self.labels(s.players[0].deck), ['Abigail Callaghan - Seasoned Test Pilot', 'Abuelita - Loving Grandmother',
                                                          'Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(s.players[0].discard), ['Abigail & Amelia - Gossiping Geese', 'Pot of Honey'])
        self.assertEqual((self.kw(s, 0, "Roller Bob - Sid's Toy"), self.actions(s, 'challenge')),
                         ({'Rush': 1}, [{'kind': 'challenge', 'source': 2, 'target': 1}]))
        self.assertEqual(self.kw(self.end_turn(self.end_turn(s)), 0, "Roller Bob - Sid's Toy"), {})
        one = self.settle(self.take(played([self.geese, honey]), kind='resolve', target=None))
        self.assertEqual((self.labels(one.players[0].discard), self.kw(one, 0, "Roller Bob - Sid's Toy"), self.actions(one, 'challenge')),
                         (['Pot of Honey'], {}, []))
        declined = self.settle(self.take(played([self.geese, self.abuelita]), kind='resolve', skip=True))
        self.assertEqual((len(declined.players[0].discard), self.kw(declined, 0, "Roller Bob - Sid's Toy")), (2, {}))

    def test_roo_hunny_rogue_elusive_expertise_evasive_while_you_have_another_hunny_character(self):
        """6.1.13.5 'while'; 'another' (6.1.6) excludes himself, so two copies grant each other; only your
        characters count; Ward 1."""
        roo, piglet, dash = self.c('Roo - Hunny Rogue'), self.c('Piglet - Hunny Mage Apprentice'), self.c('Dash Parr - Dodgeball Dynamo')
        for own, opposing, expected in (([roo], [], [{'Ward': 1}]), ([roo, piglet], [], [{'Ward': 1, 'Evasive': 1}, {}]),
                                        ([roo, roo], [], [{'Ward': 1, 'Evasive': 1}] * 2), ([roo], [piglet], [{'Ward': 1}]),
                                        ([roo, self.geese], [], [{'Ward': 1}, {}])):
            with self.subTest(own=self.labels(own), opposing=self.labels(opposing)):
                s = self.scenario(boards=[own, opposing])
                self.assertEqual([self.e.keywords(s, b) for b in s.players[0].board], expected)
        s = self.scenario(boards=[[self.exerted(roo), piglet], [self.geese, dash]], active=1)
        self.assertEqual(self.actions(s, 'challenge'), [{'kind': 'challenge', 'source': 4, 'target': 1}])

    def test_roo_little_helper_hopping_in_puts_himself_facedown_under_your_boost_character_or_location(self):
        """'one of your characters or locations with Boost' (not chosen, yours only); facedown; 6.3.1.1 dry."""
        helper, scrooge = self.c('Roo - Little Helper'), self.c('Scrooge McDuck - Ghostly Ebenezer')
        house = self.c("Scrooge's Counting House - Ebenezer's Office")
        s = self.scenario(boards=[[helper, scrooge, house, self.geese], [scrooge]])
        s = self.take(self.take(s, kind='activate'), kind='resolve_action')
        self.assertEqual(self.actions(s), [{'kind': 'vm_zone_source_under', 'target': 2}, {'kind': 'vm_zone_source_under', 'target': 3}])
        for target in (2, 3):
            done = self.settle(self.take(s, target=target))
            holder = next(b for b in done.players[0].board if b.uid == target)
            self.assertEqual([u['faceup'] for u in holder.under], [False])
            self.assertEqual((self.labels([u['card'] for u in holder.under]), done.players[0].discard),
                             (['Roo - Little Helper'], []))
            self.assertNotIn('Roo - Little Helper', self.board_labels(done, 0))
        self.assertEqual(self.actions(self.scenario(boards=[[{'card': helper, 'dry': False}, scrooge], []]), 'activate'), [])

    def test_roxanne_concert_lover_todays_the_day_moves_her_and_another_free_and_the_other_gets_plus1_lore(self):
        """'you may move her and one of your other characters to the same location for free. If you do, the
        other character gets +1 \u25ca this turn' (6.1.5.1, 6.1.13.4); an exerted character can be moved; alone
        she still moves (6.1.2) but no one gets the lore; 4.7.2 a character already there doesn't move."""
        roxanne, tundra = self.c('Roxanne - Concert Lover'), self.c('Zootopia - Tundratown')

        def played(board):
            s = self.scenario(hands=[[roxanne], []], boards=[board, []], ink=(2, 0))
            return self.play(s, 'Roxanne - Concert Lover')
        s = self.take(played([self.cove, tundra, self.geese, self.exerted(self.abuelita)]), kind='resolve', target=None)
        self.assertEqual(self.actions(s), [{'kind': 'vm_move_character', 'target': 3}, {'kind': 'vm_move_character', 'target': 4}])
        s = self.take(s, kind='vm_move_character', target=4)
        self.assertEqual(self.actions(s), [{'kind': 'vm_move_location', 'target': 1}, {'kind': 'vm_move_location', 'target': 2}])
        s = self.settle(self.take(s, kind='vm_move_location', target=2))
        self.assertEqual([(self.label(b.card), b.location) for b in s.players[0].board if b.location],
                         [('Abuelita - Loving Grandmother', 2), ('Roxanne - Concert Lover', 2)])
        self.assertEqual((self.stat(s, 0, 'Abuelita - Loving Grandmother', 'lore'), self.stat(s, 0, 'Roxanne - Concert Lover', 'lore'),
                          s.players[0].ready_ink), (3, 1, 0))
        self.assertEqual(self.stat(self.end_turn(s), 0, 'Abuelita - Loving Grandmother', 'lore'), 2)
        alone = self.settle(self.take(played([self.cove]), kind='resolve', target=None))
        self.assertEqual(self.board(alone, 0, 'Roxanne - Concert Lover').location, 1)
        there = self.take(self.take(played([self.cove, self.at(self.geese, 1)]), kind='resolve', target=None), kind='vm_move_character', target=2)
        there = self.settle(there)
        self.assertEqual([(self.label(b.card), b.location, self.e.stat(b, 'lore', there)) for b in there.players[0].board[1:]],
                         [('Abigail & Amelia - Gossiping Geese', 1, 2), ('Roxanne - Concert Lover', 1, 1)])
        declined = self.settle(self.take(played([self.cove, self.geese]), kind='resolve', skip=True))
        self.assertEqual([b.location for b in declined.players[0].board], [None, None, None])

    def test_roxanne_powerline_fan_concert_lover_plus1_strength_and_lore_while_you_have_a_singer(self):
        """6.1.13.5 'while'; only your characters with Singer count."""
        fan, alan = self.c('Roxanne - Powerline Fan'), self.c('Alan-a-Dale - Loyal Bard')
        for own, opposing, stats in (([fan], [], (2, 1)), ([fan, alan], [], (3, 2)), ([fan], [alan], (2, 1)), ([fan, self.geese], [], (2, 1))):
            with self.subTest(own=self.labels(own), opposing=self.labels(opposing)):
                s = self.scenario(boards=[own, opposing])
                self.assertEqual((self.stat(s, 0, 'Roxanne - Powerline Fan', 'strength'), self.stat(s, 0, 'Roxanne - Powerline Fan', 'lore')), stats)
        self.assertEqual(self.settle(self.take(self.scenario(boards=[[fan, alan], []]), kind='quest', source=1)).players[0].lore, 2)

    def test_roz_always_watching_each_opponent_plays_with_the_top_card_of_their_deck_faceup(self):
        """A rule-changing static (6.4.1): while Roz is in play every player sees her opponent's top card,
        not her controller's; it stops when she leaves play."""
        roz = self.c('Roz - Always Watching')
        s = self.scenario(hands=[[self.c('Red Alert')], []], boards=[[roz], []], decks=[[self.abuelita], [self.callaghan, self.geese]], ink=(4, 0))
        for viewer in (0, 1):
            self.assertEqual([p['public_deck_top'] for p in self.e.observation(s, viewer)['players']], [None, self.callaghan])
        self.assertEqual([p['public_deck_top'] for p in self.e.observation(self.scenario(decks=[[self.abuelita], [self.callaghan]]), 0)['players']],
                         [None, None])
        s = self.settle(self.take(self.play(s, 'Red Alert'), kind='resolve_action', target=1))
        self.assertEqual([p['public_deck_top'] for p in self.e.observation(s, 0)['players']], [None, None])

    def test_russell_finding_adventure_hide_and_seek_reveals_2_takes_characters_rest_to_bottom_in_any_order(self):
        """'Reveal the top 2 cards' (6.1.14); every revealed character card to hand; the rest on the bottom in
        an order you choose; a short deck reveals what there is."""
        russell, honey, red_alert = self.c('Russell - Finding Adventure'), self.c('Pot of Honey'), self.c('Red Alert')

        def hide(deck):
            s = self.scenario(boards=[[russell], []], decks=[deck, [self.geese]])
            return self.take(self.take(s, kind='activate'), kind='resolve_action')
        s = self.settle(hide([self.abuelita, honey, self.callaghan]))
        self.assertEqual((self.labels(s.players[0].hand), self.labels(s.players[0].deck)),
                         (['Abuelita - Loving Grandmother'], ['Abigail Callaghan - Seasoned Test Pilot', 'Pot of Honey']))
        self.assertFalse(s.players[0].board[0].ready)
        both = self.settle(hide([self.abuelita, self.geese, self.callaghan]))
        self.assertEqual(len(both.players[0].hand), 2)
        orders = [self.labels(self.settle(self.take(hide([honey, red_alert, self.callaghan]), kind='vm_reveal_order', index=i)).players[0].deck)
                  for i in (0, 1)]
        self.assertEqual(sorted(o[1:] for o in orders), [['Pot of Honey', 'Red Alert'], ['Red Alert', 'Pot of Honey']])
        short = self.settle(hide([self.abuelita]))
        self.assertEqual((self.labels(short.players[0].hand), short.players[0].deck), (['Abuelita - Loving Grandmother'], []))

    def test_russell_junior_wilderness_explorer_may_move_him_and_another_of_yours_to_a_location_free(self):
        """'Whenever this character quests, you may move him and one of your other characters to the same location
        for free' (6.1.4; exerted characters can move); alone he moves as far as possible (6.1.2)."""
        russell = self.c('Russell - Junior Wilderness Explorer')
        s = self.take(self.take(self.scenario(boards=[[self.cove, russell, self.exerted(self.geese)], []]), kind='quest'),
                      kind='resolve', target=None)
        self.assertEqual(self.actions(s), [{'kind': 'vm_move_character', 'target': 3}])
        s = self.settle(self.take(self.take(s, kind='vm_move_character', target=3), kind='vm_move_location', target=1))
        self.assertEqual(([b.location for b in s.players[0].board], s.players[0].lore, s.players[0].ready_ink), ([None, 1, 1], 1, 0))
        alone = self.settle(self.take(self.take(self.scenario(boards=[[self.cove, russell], []]), kind='quest'), kind='resolve', target=None))
        self.assertEqual(alone.players[0].board[1].location, 1)
        declined = self.settle(self.take(self.take(self.scenario(boards=[[self.cove, russell, self.geese], []]), kind='quest'),
                                         kind='resolve', skip=True))
        self.assertEqual([b.location for b in declined.players[0].board], [None, None, None])

    def test_russell_senior_wilderness_explorer_base_camp_your_characters_at_locations_get_plus1_strength(self):
        """'Your characters at locations': any of your locations; not characters elsewhere, not opponents'."""
        russell, tundra = self.c('Russell - Senior Wilderness Explorer'), self.c('Zootopia - Tundratown')
        s = self.scenario(boards=[[tundra, russell, self.at(self.abuelita, 1), self.abuelita], [tundra, self.at(self.abuelita, 5)]])
        self.assertEqual([self.e.stat(b, 'strength', s) for b in s.players[0].board[1:]], [3, 4, 3])
        self.assertEqual(self.e.stat(s.players[1].board[1], 'strength', s), 3)

    def test_russell_senior_wilderness_explorer_good_leadership_1_lore_when_your_4_strength_character_quests(self):
        """'Whenever one of your characters with 4 \u00a4 or more quests' (himself too), strength as it quests."""
        russell, tundra = self.c('Russell - Senior Wilderness Explorer'), self.c('Zootopia - Tundratown')
        s = self.scenario(boards=[[tundra, russell, self.at(self.abuelita, 1), self.abuelita, self.callaghan], []])
        for source, lore in ((3, 3), (4, 2), (5, 2), (2, 1)):  # Abuelita at the location (4), Abuelita (3), pilot (7), Russell (3)
            with self.subTest(source=source):
                self.assertEqual(self.settle(self.take(s, kind='quest', source=source)).players[0].lore, lore)
        self.assertEqual(self.settle(self.take(self.scenario(boards=[[tundra, self.at(russell, 1)], []]), kind='quest', source=2)).players[0].lore, 2)
        self.assertEqual(self.take(self.scenario(boards=[[russell], [self.callaghan]], active=1), kind='quest').bag, [])

    def test_sarabi_fearsome_snarl_chosen_opposing_character_gets_minus4_strength_until_your_next_turn(self):
        """6.1.13.3 'until the start of your next turn': through the opponent's turn; Ward can't be chosen;
        strength doesn't deal less than 0 damage."""
        sarabi = self.c('Sarabi - Protecting the Pride')
        s = self.take(self.scenario(boards=[[sarabi, self.exerted(self.callaghan)], [self.callaghan, self.prince_ali, self.geese]]),
                      kind='activate')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [3, 5])
        s = self.end_turn(self.settle(self.take(s, target=3)))
        self.assertEqual(self.stat(s, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 3)
        hit = self.settle(self.take(s, kind='challenge', source=3, target=2))
        self.assertEqual(self.board(hit, 0, 'Abigail Callaghan - Seasoned Test Pilot').damage, 3)
        self.assertEqual(self.stat(self.end_turn(s), 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 7)
        weak = self.take(self.scenario(boards=[[sarabi, self.exerted(self.abuelita)], [self.geese]]), kind='activate')
        weak = self.end_turn(self.settle(self.take(weak, target=3)))
        self.assertEqual(self.stat(weak, 1, 'Abigail & Amelia - Gossiping Geese', 'strength'), 0)
        self.assertEqual(self.board(self.settle(self.take(weak, kind='challenge')), 0, 'Abuelita - Loving Grandmother').damage, 0)


if __name__ == '__main__':
    unittest.main()
