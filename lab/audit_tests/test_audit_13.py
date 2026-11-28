"""Card-by-card rules audit, batch 13 (Hero Work .. Incrediboy - Buddy Pine).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned.

Deliberately NOT pinned (found by this audit, see data/audit-notes/13.json):
- Hyperia City Express, EASY COMMUTE: the engine records the moved character (and the location) as
  "chosen" although the text says "Move a character of yours to a location", so Tod - Knows All the
  Tricks ("whenever this character is chosen for an action or an item's ability") readies when the
  Express moves him.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_13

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
BATCH = BATCHES / '13.txt'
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
    def badge(self):  # 1-cost item whose only ability is activated
        return self.c("Detective's Badge")

    @staticmethod
    def at(card, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': card, 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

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

    def plays(self, s, label):
        hand = s.players[s.active].hand
        return [a for a in self.actions(s) if a['kind'] == 'play' and self.e.cards[hand[a['index']]]['label'] == label]

    def quest(self, s, uid):
        return self.step(s, lambda a: a['kind'] == 'quest' and a['source'] == uid)

    def settle(self, s, pick=None):
        """Resolve everything pending, choosing with `pick` (default: the first option)."""
        for _ in range(60):
            if not (s.bag or s.pending or s.selection or s.singing):
                return s
            options = self.actions(s)
            s = self.e.step(s, pick(options) if pick else options[0])
        self.fail('did not settle')

    def end_turn(self, s):
        return self.settle(self.step(s, lambda a: a['kind'] == 'end'))

    def sing_together(self, s, song_index, singers):
        s = self.step(s, lambda a: a['kind'] == 'begin_singing' and a['index'] == song_index)
        for uid in singers:
            s = self.step(s, lambda a, uid=uid: a['kind'] == 'choose_singer' and a['source'] == uid)
        return self.step(s, lambda a: a['kind'] == 'finish_singing')

    @staticmethod
    def accept(options):
        return next((a for a in options if not a.get('skip') and a.get('accept') is not False), options[0])

    @staticmethod
    def decline(options):
        return next((a for a in options if a.get('skip') or a.get('accept') is False), options[0])

    def labels(self, cards):
        return [self.e.cards[cid]['label'] for cid in cards]

    def board(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.e.cards[b.card]['label'] == label)

    def board_labels(self, s, seat):
        return [self.e.cards[b.card]['label'] for b in s.players[seat].board]

    def stat(self, s, seat, label, name):
        return self.e.stat(self.board(s, seat, label), name, s)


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
                self.assertEqual(c['keywords'], keywords)
                self.assertEqual(rust[label]['keywords'], keywords)
                self.assertEqual(rust[label]['type'], p['type'])

    def test_iago_stompin_mad_has_challenger_5_and_0_strength(self):
        """8.5.1: Challenger +5 adds 5 strength while challenging; printed 0 strength otherwise."""
        iago = self.e.cards[self.c("Iago - Stompin' Mad")]
        self.assertEqual((iago['strength'], iago['keywords']), (0, {'Challenger': 5}))

    def test_vanilla_characters_have_no_abilities(self):
        """Higgins, Hook Hand and Iduna (Evasive only) print no other ability."""
        for label in ('Higgins - Undercover Officer', 'Hook Hand - Unexpectedly Friendly', 'Iduna - Alarmed Queen'):
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics']), ([], []))


class HeroWork(AuditBase):
    def test_hero_work_plus1_strength_only_for_characters_in_play_when_it_resolved(self):
        """6.4.2.2: an applied static from a resolved effect skips characters that enter play later."""
        rush_hero = self.c('Darkwing Duck - Darkwolf Dog')
        s = self.scenario(hands=[[self.c('Hero Work'), rush_hero], []], boards=[[self.geese], []], ink=(5, 0))
        s = self.settle(self.play(s, 'Hero Work'))
        s = self.settle(self.play(s, 'Darkwing Duck - Darkwolf Dog'))
        self.assertEqual(self.stat(s, 0, 'Abigail & Amelia - Gossiping Geese', 'strength'), 3)
        self.assertEqual(self.stat(s, 0, 'Darkwing Duck - Darkwolf Dog', 'strength'), 2)

    def test_hero_work_hero_challenging_a_character_drains_1_lore_before_damage(self):
        """Granted 'Whenever this character challenges another character': opponent -1, you +1 (1.11.1)."""
        hero = self.c('Darkwing Duck - Crime Fighter')
        s = self.scenario(hands=[[self.c('Hero Work')], []], boards=[[hero], [self.at(self.abuelita, ready=False)]],
                          ink=(2, 0), lore=(0, 3))
        s = self.settle(self.play(s, 'Hero Work'))
        s = self.step(s, lambda a: a['kind'] == 'challenge')
        self.assertEqual(len(s.bag), 1, 'the granted trigger waits in the bag before challenge damage')
        self.assertEqual(self.board(s, 1, 'Abuelita - Loving Grandmother').damage, 0)
        s = self.settle(s)
        self.assertEqual((s.players[0].lore, s.players[1].lore), (1, 2))

    def test_hero_work_non_hero_and_location_challenges_do_not_trigger(self):
        """Only Hero characters gain the ability, and it needs 'another character' (not a location)."""
        hero = self.c('Darkwing Duck - Crime Fighter')
        cove = self.c('Hidden Cove - Tranquil Haven')
        s = self.scenario(hands=[[self.c('Hero Work')], []],
                          boards=[[self.geese, hero], [self.at(self.abuelita, ready=False), cove]], ink=(2, 0), lore=(0, 3))
        s = self.settle(self.play(s, 'Hero Work'))
        cove_uid = self.board(s, 1, 'Hidden Cove - Tranquil Haven').uid
        hero_uid = self.board(s, 0, 'Darkwing Duck - Crime Fighter').uid
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == hero_uid and a['target'] == cove_uid))
        geese_uid = self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').uid
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == geese_uid))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (0, 3))

    def test_hero_work_opponent_at_0_lore_you_still_gain_1(self):
        """1.11.1: lore can't go below 0; the 'you gain 1 lore' part still happens (6.1.2)."""
        hero = self.c('Darkwing Duck - Crime Fighter')
        s = self.scenario(hands=[[self.c('Hero Work')], []], boards=[[hero], [self.at(self.geese, ready=False)]], ink=(2, 0))
        s = self.settle(self.play(s, 'Hero Work'))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (1, 0))

    def test_hero_work_ends_at_end_of_turn(self):
        """6.1.13.4: 'this turn' effects end in the End-of-Turn Phase."""
        hero = self.c('Darkwing Duck - Darkwolf Dog')
        s = self.scenario(hands=[[self.c('Hero Work')], []], boards=[[hero], []], ink=(2, 0))
        s = self.settle(self.play(s, 'Hero Work'))
        self.assertEqual(self.stat(s, 0, 'Darkwing Duck - Darkwolf Dog', 'strength'), 3)
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.stat(s, 0, 'Darkwing Duck - Darkwolf Dog', 'strength'), 2)
        self.assertEqual(s.timed, [])


class Locations(AuditBase):
    def test_hidden_cove_plus1_strength_and_willpower_only_while_here(self):
        """6.1.13.5 'while here'; move cost 1 paid from ink (4.7.3.4)."""
        cove = self.c('Hidden Cove - Tranquil Haven')
        s = self.scenario(boards=[[cove, self.geese, self.abuelita], [cove, self.geese]], ink=(1, 0))
        s = self.step(s, lambda a: a['kind'] == 'move' and a['source'] == 2 and a['target'] == 1)
        self.assertEqual(s.players[0].ready_ink, 0)
        geese, abuelita = self.board(s, 0, 'Abigail & Amelia - Gossiping Geese'), self.board(s, 0, 'Abuelita - Loving Grandmother')
        self.assertEqual((self.e.stat(geese, 'strength', s), self.e.stat(geese, 'willpower', s)), (3, 3))
        self.assertEqual((self.e.stat(abuelita, 'strength', s), self.e.stat(abuelita, 'willpower', s)), (3, 3))
        opposing = self.board(s, 1, 'Abigail & Amelia - Gossiping Geese')
        self.assertEqual((self.e.stat(opposing, 'strength', s), self.e.stat(opposing, 'willpower', s)), (2, 2))

    def test_hundred_acre_wood_willpower_for_all_here_lore_for_hunny_here(self):
        """HOME AWAY FROM HOME (+1 willpower here) and HUNNY QUEST (Hunny characters +1 lore here)."""
        wood, piglet = self.c('Hundred Acre Wood - Hunny Campsite'), self.c('Piglet - Hunny Mage Apprentice')
        s = self.scenario(boards=[[wood, self.at(piglet, 1), self.at(self.geese, 1), piglet], []])
        here_piglet, here_geese, away_piglet = s.players[0].board[1:4]
        self.assertEqual([self.e.stat(b, 'willpower', s) for b in (here_piglet, here_geese, away_piglet)], [3, 3, 2])
        self.assertEqual([self.e.stat(b, 'lore', s) for b in (here_piglet, here_geese, away_piglet)], [2, 2, 1])
        s = self.settle(self.quest(s, here_piglet.uid))
        self.assertEqual(s.players[0].lore, 2)

    def test_illuminary_tunnels_lore_per_other_own_location_while_you_have_a_character_here(self):
        """SUBTERRANEAN NETWORK: 'for each' in a static is counted continuously (6.1.8); 'while' (6.1.13.5)."""
        tunnels, cove = self.c('Illuminary Tunnels - Linked Caverns'), self.c('Hidden Cove - Tranquil Haven')
        wood = self.c('Hundred Acre Wood - Hunny Campsite')
        cases = [
            ([tunnels, cove, wood], 1),                                   # no character here
            ([tunnels, cove, wood, self.at(self.geese, 1)], 3),           # 1 + 2 other own locations
            ([tunnels, self.at(self.geese, 1)], 1),                       # no other location
            ([tunnels, cove, self.at(self.geese, 2)], 1),                 # character at the other location
        ]
        for own, lore in cases:
            with self.subTest(board=self.labels([x['card'] if isinstance(x, dict) else x for x in own])):
                s = self.scenario(boards=[own, [cove]])
                self.assertEqual(self.stat(s, 0, 'Illuminary Tunnels - Linked Caverns', 'lore'), lore)

    def test_illuminary_tunnels_lore_is_gained_at_start_of_turn(self):
        """3.2.2.2 (Set step): gain lore from locations."""
        tunnels, cove = self.c('Illuminary Tunnels - Linked Caverns'), self.c('Hidden Cove - Tranquil Haven')
        s = self.scenario(boards=[[tunnels, cove, self.at(self.geese, 1)], []])
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.players[0].lore, 2)

    def test_illuminary_tunnels_locus_every_location_costs_1_less_while_you_have_a_character_here(self):
        """LOCUS is a static payment modifier (not 'next'): it applies to each location play."""
        tunnels, cove = self.c('Illuminary Tunnels - Linked Caverns'), self.c('Hidden Cove - Tranquil Haven')
        wood = self.c('Hundred Acre Wood - Hunny Campsite')
        s = self.scenario(hands=[[wood, cove], []], boards=[[tunnels, self.at(self.geese, 1)], []], ink=(2, 0))
        s = self.settle(self.play(s, 'Hundred Acre Wood - Hunny Campsite'))
        self.assertEqual(s.players[0].ready_ink, 0, 'cost 3 paid as 2')
        self.assertTrue(self.plays(s, 'Hidden Cove - Tranquil Haven'), 'cost 1 now free')
        s = self.scenario(hands=[[wood], []], boards=[[tunnels, self.geese], []], ink=(2, 0))
        self.assertEqual(self.plays(s, 'Hundred Acre Wood - Hunny Campsite'), [], 'no character here: full cost')


class Items(AuditBase):
    def test_hidden_trap_enters_play_exerted_so_snap_waits_until_it_readies(self):
        """ALMOST READY; SNAP!'s cost includes exerting the item (6.3.1.2, 1.5.3)."""
        s = self.scenario(hands=[[self.c('Hidden Trap')], []], boards=[[], [self.geese]], ink=(2, 0))
        s = self.settle(self.play(s, 'Hidden Trap'))
        self.assertFalse(self.board(s, 0, 'Hidden Trap').ready)
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'activate'], [])
        s = self.end_turn(self.end_turn(s))
        self.assertTrue([a for a in self.actions(s) if a['kind'] == 'activate'])

    def _snap(self, s, mode):
        s = self.step(s, lambda a: a['kind'] == 'activate')
        self.assertEqual(self.board_labels(s, 0).count('Hidden Trap'), 0, 'banished as part of the cost')
        s = self.e.step(s, self.actions(s)[0])
        return self.step(s, lambda a: a['kind'] == 'vm_branch' and a['index'] == mode)

    def test_hidden_trap_snap_banishes_a_chosen_item_of_either_player(self):
        """Mode 1 'Banish chosen item': any item in play, the trap itself already paid as cost."""
        pod = self.c('Broken Pod')
        s = self.scenario(boards=[[self.c('Hidden Trap'), self.badge], [self.geese, pod]])
        s = self._snap(s, 0)
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [2, 4])
        s = self.settle(self.step(s, lambda a: a.get('target') == 4))
        self.assertEqual(self.labels(s.players[1].discard), ['Broken Pod'])
        self.assertEqual(self.labels(s.players[0].discard), ['Hidden Trap'])

    def test_hidden_trap_snap_minus2_strength_on_chosen_opposing_non_ward_character_this_turn(self):
        """Mode 2: 'chosen opposing' (Ward 8.15.1 excluded), strength floor 0, ends at end of turn (6.1.13.4)."""
        s = self.scenario(boards=[[self.c('Hidden Trap'), self.abuelita], [self.geese, self.prince_ali]])
        s = self._snap(s, 1)
        self.assertEqual([a['target'] for a in self.actions(s)], [3], 'own Abuelita and Ward Prince Ali excluded')
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        self.assertEqual(self.stat(s, 1, 'Abigail & Amelia - Gossiping Geese', 'strength'), 0)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 1, 'Abigail & Amelia - Gossiping Geese', 'strength'), 2)

    def test_hyperia_city_express_stylish_convenience_plus2_willpower_on_your_hyperia_city_locations(self):
        """'Your Hyperia City locations' = your locations with that classification."""
        stadium, cove = self.c('Khan Stadium - State of the Art'), self.c('Hidden Cove - Tranquil Haven')
        s = self.scenario(boards=[[self.c('Hyperia City Express'), stadium, cove], [stadium]])
        self.assertEqual(self.stat(s, 0, 'Khan Stadium - State of the Art', 'willpower'), 6)
        self.assertEqual(self.stat(s, 0, 'Hidden Cove - Tranquil Haven', 'willpower'), 6)
        self.assertEqual(self.stat(s, 1, 'Khan Stadium - State of the Art', 'willpower'), 4)

    def test_hyperia_city_express_easy_commute_moves_your_character_to_your_location_for_free(self):
        """4.7.1 (only your characters, only your locations), 4.7.3.2 'for free', 4.7.5 move triggers."""
        station = self.c('Central Station - Transportation Hub')  # 'whenever a character moves here, get 1 ink drop'
        s = self.scenario(boards=[[self.c('Hyperia City Express'), station, self.geese], [self.abuelita, station]])
        s = self.step(s, lambda a: a['kind'] == 'activate')
        s = self.e.step(s, self.actions(s)[0])
        self.assertEqual([a['target'] for a in self.actions(s)], [3], 'only your characters')
        s = self.step(s, lambda a: a.get('target') == 3)
        self.assertEqual([a['target'] for a in self.actions(s)], [2], 'only your locations')
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').location, 2)
        self.assertEqual((s.players[0].ready_ink, s.players[0].ink_drops), (0, 1))

    def test_hyperia_city_express_move_to_the_location_it_is_already_at_does_not_happen(self):
        """4.7.2: the move doesn't happen, so no 'moves here' trigger."""
        station = self.c('Central Station - Transportation Hub')
        s = self.scenario(boards=[[self.c('Hyperia City Express'), station, self.at(self.geese, 2)], []])
        s = self.step(s, lambda a: a['kind'] == 'activate')
        s = self.e.step(s, self.actions(s)[0])
        s = self.step(s, lambda a: a.get('target') == 3)
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual(s.players[0].ink_drops, 0)
        self.assertFalse(any(h['event'] == 'moved' for h in s.history))


class HiroAndHoney(AuditBase):
    def test_hiro_pioneering_inventor_plus1_lore_only_while_you_have_an_item(self):
        """6.1.13.5: 'While you have an item in play' (an opposing item doesn't count)."""
        hiro = self.c('Hiro Hamada - Pioneering Inventor')
        s = self.scenario(boards=[[hiro], [self.badge]])
        self.assertEqual(self.stat(s, 0, 'Hiro Hamada - Pioneering Inventor', 'lore'), 1)
        s = self.scenario(boards=[[hiro, self.badge], []])
        s = self.settle(self.quest(s, 1))
        self.assertEqual(s.players[0].lore, 2)

    def _play_versatile(self, ink):
        s = self.scenario(hands=[[self.c('Hiro Hamada - Versatile Inventor')], []],
                          boards=[[self.geese], [self.prince_ali]], ink=(ink, 0))
        s = self.play(s, 'Hiro Hamada - Versatile Inventor')
        return self.e.step(s, self.actions(s)[0])

    def test_hiro_versatile_pay_1_gives_chosen_character_of_yours_evasive_until_your_next_turn(self):
        """6.1.5 (paying ink makes [A] a cost), 6.1.13.3 'until the start of your next turn'."""
        s = self._play_versatile(3)
        s = self.step(s, lambda a: a.get('accept') is True)
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 3], 'yours only: Geese or Hiro')
        s = self.settle(self.step(s, lambda a: a.get('target') == 1))
        geese = lambda s: self.board(s, 0, 'Abigail & Amelia - Gossiping Geese')
        self.assertIn('Evasive', self.e.keywords(s, geese(s)))
        s = self.end_turn(s)
        self.assertIn('Evasive', self.e.keywords(s, geese(s)), "still Evasive during the opponent's turn")
        s = self.end_turn(s)
        self.assertNotIn('Evasive', self.e.keywords(s, geese(s)))

    def test_hiro_versatile_cannot_pay_with_no_ready_ink_so_only_decline(self):
        """6.1.4.1 and 1.5.3: a 'may pay' that can't be paid in full is treated as not paying."""
        s = self._play_versatile(2)
        self.assertEqual(self.actions(s), [{'kind': 'vm_pay', 'accept': False}])
        s = self.settle(s)
        self.assertNotIn('Evasive', self.e.keywords(s, self.board(s, 0, 'Abigail & Amelia - Gossiping Geese')))

    def test_hiro_versatile_declined_keeps_the_ink(self):
        """6.1.4: a declined 'may' does nothing."""
        s = self._play_versatile(3)
        s = self.settle(self.step(s, lambda a: a.get('accept') is False))
        self.assertEqual(s.players[0].ready_ink, 1)
        self.assertEqual(s.timed, [])

    def test_honey_lemon_endlessly_curious_next_item_this_turn_costs_1_less(self):
        """'the next item you play this turn': a character play doesn't use it, one item does (6.1.13.4)."""
        trap = self.c('Hidden Trap')
        s = self.scenario(hands=[[trap, trap, self.abuelita], []], boards=[[self.c('Honey Lemon - Endlessly Curious')], []], ink=(6, 0))
        s = self.settle(self.quest(s, 1))
        s = self.settle(self.play(s, 'Abuelita - Loving Grandmother'))
        self.assertEqual(s.players[0].ready_ink, 3)
        s = self.settle(self.play(s, 'Hidden Trap'))
        self.assertEqual(s.players[0].ready_ink, 2, 'cost 2 paid as 1')
        s = self.settle(self.play(s, 'Hidden Trap'))
        self.assertEqual(s.players[0].ready_ink, 0, 'second item pays full cost')

    def test_honey_lemon_endlessly_curious_discount_is_gone_next_turn(self):
        """6.1.13.4: ends at the End-of-Turn Phase."""
        s = self.scenario(hands=[[self.c('Hidden Trap')], []], boards=[[self.c('Honey Lemon - Endlessly Curious')], []], ink=(2, 0))
        s = self.settle(self.quest(s, 1))
        s = self.end_turn(self.end_turn(s))
        s = self.settle(self.play(s, 'Hidden Trap'))
        self.assertEqual(s.players[0].ready_ink, 0)

    def test_two_honey_lemon_discounts_both_apply_to_the_next_item(self):
        """Each resolved effect reduces the next item's cost; both are used by that item."""
        trap, honey = self.c('Hidden Trap'), self.c('Honey Lemon - Endlessly Curious')
        s = self.scenario(hands=[[trap, trap], []], boards=[[honey, honey], []], ink=(4, 0))
        s = self.settle(self.quest(s, 1))
        s = self.settle(self.quest(s, 2))
        s = self.settle(self.play(s, 'Hidden Trap'))
        self.assertEqual(s.players[0].ready_ink, 4)
        s = self.settle(self.play(s, 'Hidden Trap'))
        self.assertEqual(s.players[0].ready_ink, 2)

    def test_honey_lemon_ingenious_researcher_returns_an_item_from_your_discard_then_1_drop(self):
        """'[A]. If you do, [B]' (6.1.5.1); only your own discard; non-items not offered."""
        s = self.scenario(boards=[[self.c('Honey Lemon - Ingenious Researcher')], []],
                          discards=[[self.c('Hidden Trap'), self.abuelita, self.badge], [self.badge]])
        s = self.quest(s, 1)
        s = self.e.step(s, self.accept(self.actions(s)))
        self.assertEqual(sorted(a['index'] for a in self.actions(s)), [0, 2])
        s = self.settle(self.step(s, lambda a: a.get('index') == 2))
        self.assertEqual(self.labels(s.players[0].hand), ["Detective's Badge"])
        self.assertEqual(s.players[0].ink_drops, 1)
        self.assertEqual(self.labels(s.players[1].discard), ["Detective's Badge"])

    def test_honey_lemon_ingenious_researcher_no_item_or_declined_gives_no_drop(self):
        """6.1.5.1: [A] not done, so no [B]; 6.1.4 declined 'may'."""
        s = self.scenario(boards=[[self.c('Honey Lemon - Ingenious Researcher')], []], discards=[[self.abuelita], []])
        s = self.settle(self.quest(s, 1), pick=self.accept)
        self.assertEqual((s.players[0].ink_drops, len(s.players[0].hand)), (0, 0))
        s = self.scenario(boards=[[self.c('Honey Lemon - Ingenious Researcher')], []], discards=[[self.badge], []])
        s = self.settle(self.quest(s, 1), pick=self.decline)
        self.assertEqual((s.players[0].ink_drops, self.labels(s.players[0].discard)), (0, ["Detective's Badge"]))

    def test_honey_lemon_testing_the_limits_on_play_banish_own_item_to_draw_and_get_a_drop(self):
        """6.2.6 'When you play ... and whenever she quests'; 'chosen item of yours'; 'If you do' (6.1.5.1)."""
        s = self.scenario(hands=[[self.c('Honey Lemon - Testing the Limits')], []],
                          boards=[[self.c('Hidden Trap')], [self.badge]], ink=(3, 0))
        s = self.play(s, 'Honey Lemon - Testing the Limits')
        self.assertEqual(sorted(a.get('target') for a in self.actions(s) if not a.get('skip')), [1], 'own item only')
        s = self.settle(self.step(s, lambda a: a.get('target') == 1))
        self.assertEqual((len(s.players[0].hand), s.players[0].ink_drops), (1, 1))
        self.assertEqual(self.labels(s.players[0].discard), ['Hidden Trap'])

    def test_honey_lemon_testing_the_limits_on_quest_too(self):
        s = self.scenario(boards=[[self.c('Honey Lemon - Testing the Limits'), self.badge], []])
        s = self.settle(self.quest(s, 1), pick=self.accept)
        self.assertEqual((s.players[0].lore, len(s.players[0].hand), s.players[0].ink_drops), (1, 1, 1))

    def test_honey_lemon_testing_the_limits_without_an_item_of_yours_gives_nothing(self):
        """6.1.5.1: no item to banish, so no draw and no ink drop."""
        s = self.scenario(hands=[[self.c('Honey Lemon - Testing the Limits')], []], boards=[[], [self.badge]], ink=(3, 0))
        s = self.play(s, 'Honey Lemon - Testing the Limits')
        self.assertTrue(all(a.get('skip') for a in self.actions(s)), 'only the decline is offered')
        s = self.settle(s)
        self.assertEqual((len(s.players[0].hand), s.players[0].ink_drops), (0, 0))


class Characters(AuditBase):
    def test_honker_muddlefoot_your_darkwing_duck_gets_resist_1(self):
        """8.8.1 Resist reduces damage; 'Your characters named Darkwing Duck' (not opposing ones)."""
        honker, dog = self.c('Honker Muddlefoot - Timid Genius'), self.c('Darkwing Duck - Darkwolf Dog')
        s = self.scenario(boards=[[honker, dog], [dog, self.at(self.abuelita, ready=False)]])
        self.assertEqual(self.e.keywords(s, s.players[0].board[1]), {'Rush': 1, 'Resist': 1})
        self.assertEqual(self.e.keywords(s, s.players[1].board[0]), {'Rush': 1})
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2))
        self.assertEqual(self.board(s, 0, 'Darkwing Duck - Darkwolf Dog').damage, 2, '3 damage reduced by 1')

    def test_horace_deals_1_to_chosen_opposing_damaged_character_only(self):
        """Limiters 'opposing' and 'damaged' (6.1.3.1); Ward (8.15.1)."""
        s = self.scenario(hands=[[self.c('Horace - Clumsy Clod')], []],
                          boards=[[self.at(self.geese, damage=1)],
                                  [self.at(self.geese, damage=1), self.abuelita, self.at(self.prince_ali, damage=1)]], ink=(3, 0))
        s = self.play(s, 'Horace - Clumsy Clod')
        self.assertEqual([a.get('target') for a in self.actions(s)], [2])
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail & Amelia - Gossiping Geese'])

    def test_horace_with_no_legal_target_resolves_with_no_effect(self):
        """1.7.7 / 6.1.2: no legal choice, no effect."""
        s = self.scenario(hands=[[self.c('Horace - Clumsy Clod')], []],
                          boards=[[self.at(self.geese, damage=1)], [self.abuelita, self.at(self.prince_ali, damage=1)]], ink=(3, 0))
        s = self.settle(self.play(s, 'Horace - Clumsy Clod'))
        self.assertEqual([b.damage for b in s.players[1].board], [0, 1])
        self.assertEqual(s.players[0].board[0].damage, 1)

    def test_hudson_finding_answers_may_draw_then_must_discard(self):
        """6.1.4 'may' covers the whole sentence; 'then choose and discard' follows the draw."""
        s = self.scenario(hands=[[self.c('Hudson - Determined Reader'), self.abuelita], []],
                          decks=[[self.callaghan, self.geese], [self.geese]], ink=(2, 0))
        s = self.play(s, 'Hudson - Determined Reader')
        s = self.step(s, lambda a: not a.get('skip'))
        self.assertEqual(self.labels(s.players[0].hand), ['Abuelita - Loving Grandmother', 'Abigail Callaghan - Seasoned Test Pilot'])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'discard_choice' and a['indices'] == [0]))
        self.assertEqual(self.labels(s.players[0].hand), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.labels(s.players[0].discard), ['Abuelita - Loving Grandmother'])

    def test_hudson_finding_answers_declined_draws_and_discards_nothing(self):
        s = self.scenario(hands=[[self.c('Hudson - Determined Reader'), self.abuelita], []], ink=(2, 0))
        s = self.settle(self.play(s, 'Hudson - Determined Reader'), pick=self.decline)
        self.assertEqual((len(s.players[0].hand), len(s.players[0].deck), s.players[0].discard), (1, 6, []))

    def test_hudson_stone_by_day_can_not_ready_at_ready_step_with_3_cards_in_hand(self):
        """6.1.16.2 'If [Condition], [Effect]': checked when he would ready (3.2.1, before the draw)."""
        hudson = self.c('Hudson - Determined Reader')
        for cards, ready in ((2, True), (3, False)):
            with self.subTest(hand=cards):
                s = self.scenario(hands=[[self.geese] * cards, []], boards=[[self.at(hudson, ready=False)], []])
                s = self.end_turn(self.end_turn(s))
                self.assertEqual(self.board(s, 0, 'Hudson - Determined Reader').ready, ready)

    def test_hudson_stone_by_day_also_stops_an_effect_from_readying_him(self):
        """I2I readies its singers; Hudson can't ready while his player holds 3+ cards."""
        hudson = self.c('Hudson - Determined Reader')
        s = self.scenario(hands=[[self.c('I2I'), self.geese], []], boards=[[hudson, self.callaghan, self.abuelita], []])
        s = self.settle(self.sing_together(s, 0, [1, 2, 3]))
        self.assertEqual(len(s.players[0].hand), 3)
        self.assertEqual([b.ready for b in s.players[0].board], [False, True, True])

    def _huey_quest(self, own, opposing=(), pick=None):
        s = self.scenario(boards=[[self.c('Huey - Savvy Nephew'), *own], list(opposing)])
        s = self.quest(s, 1)
        s = self.step(s, lambda a: a.get('index') == 0 and a.get('skip'))  # decline Support
        return self.settle(s, pick=pick or self.accept)

    def test_huey_three_nephews_draws_3_with_dewey_and_louie_in_play(self):
        """6.2.4: the 'if' is checked as the ability resolves."""
        dewey, louie = self.c('Dewey - Showy Nephew'), self.c('Louie - Chill Nephew')
        self.assertEqual(len(self._huey_quest([dewey, louie]).players[0].hand), 3)
        self.assertEqual(len(self._huey_quest([dewey, louie], pick=self.decline).players[0].hand), 0)

    def test_huey_three_nephews_needs_both_of_yours(self):
        dewey, louie = self.c('Dewey - Showy Nephew'), self.c('Louie - Chill Nephew')
        self.assertEqual(len(self._huey_quest([dewey]).players[0].hand), 0)
        self.assertEqual(len(self._huey_quest([dewey], opposing=[louie]).players[0].hand), 0)

    def test_hector_gone_to_pieces_feel_the_music_while_a_song_is_in_your_discard(self):
        """6.1.13.5: +1 lore and Evasive only while your discard holds a song card."""
        hector = self.c('Héctor Rivera - Gone to Pieces')
        song, action = self.c('Higitus Figitus'), self.c('Hero Work')
        for discard, lore, evasive in (([], 1, False), ([action], 1, False), ([song], 2, True)):
            with self.subTest(discard=self.labels(discard)):
                s = self.scenario(boards=[[hector], []], discards=[discard, [song]])
                b = self.board(s, 0, 'Héctor Rivera - Gone to Pieces')
                self.assertEqual(self.e.stat(b, 'lore', s), lore)
                self.assertEqual('Evasive' in self.e.keywords(s, b), evasive)

    def test_hector_street_musician_strike_a_chord_may_mill_1(self):
        """6.1.4: 'you may put the top card of your deck into your discard'."""
        hector, song = self.c('Héctor Rivera - Street Musician'), self.c('Higitus Figitus')
        s = self.scenario(hands=[[hector], []], decks=[[song, self.geese], [self.geese]], ink=(1, 0))
        s = self.play(s, 'Héctor Rivera - Street Musician')
        taken = self.settle(s, pick=self.accept)
        self.assertEqual((self.labels(taken.players[0].discard), len(taken.players[0].deck)), (['Higitus Figitus'], 1))
        kept = self.settle(s, pick=self.decline)
        self.assertEqual((kept.players[0].discard, len(kept.players[0].deck)), ([], 2))

    def test_hector_street_musician_with_empty_deck_mills_nothing(self):
        """6.1.2: does as much as possible."""
        s = self.scenario(hands=[[self.c('Héctor Rivera - Street Musician')], []], decks=[[], [self.geese]], ink=(1, 0))
        s = self.settle(self.play(s, 'Héctor Rivera - Street Musician'), pick=self.accept)
        self.assertEqual((s.players[0].discard, s.players[0].deck), ([], []))

    def test_hector_worldwide_sensation_big_hit_on_quest_reveals_a_song_rest_to_discard(self):
        """6.1.14.1: the revealed song comes only from the 3 looked at; the rest go to the discard."""
        ws = self.c('Héctor Rivera - Worldwide Sensation')
        song, improvise, flatten = self.c('Higitus Figitus'), self.c('Improvise'), self.c("I Find 'Em, I Flatten 'Em")
        s = self.scenario(boards=[[ws], []], decks=[[song, improvise, flatten, self.geese, self.geese], [self.geese]])
        s = self.quest(s, 1)
        s = self.e.step(s, self.actions(s)[0])
        self.assertEqual(sorted(a.get('index', -1) for a in self.actions(s)), [-1, 0, 2], 'songs only, or decline')
        taken = self.settle(self.step(s, lambda a: a.get('index') == 2))
        self.assertEqual(self.labels(taken.players[0].hand), ["I Find 'Em, I Flatten 'Em"])
        self.assertEqual(self.labels(taken.players[0].discard), ['Higitus Figitus', 'Improvise'])
        declined = self.settle(self.step(s, lambda a: a['kind'] == 'vm_reveal_decline'))
        self.assertEqual((declined.players[0].hand, len(declined.players[0].discard)), ([], 3))

    def test_hector_worldwide_sensation_big_hit_only_for_his_first_song_each_turn(self):
        """'whenever he sings a song for the first time each turn'; the song resolves first (5.4.1.2)."""
        ws, i2i, song = self.c('Héctor Rivera - Worldwide Sensation'), self.c('I2I'), self.c('Higitus Figitus')
        flatten, improvise = self.c("I Find 'Em, I Flatten 'Em"), self.c('Improvise')
        s = self.scenario(hands=[[i2i, song], []], boards=[[ws, self.abuelita], []],
                          decks=[[self.geese, self.geese, flatten, improvise] + [self.geese] * 4, [self.geese] * 4])
        s = self.sing_together(s, 0, [1, 2])
        s = self.e.step(s, self.actions(s)[0])  # I2I resolves: both drew 2; singers readied
        self.assertEqual(len(s.bag), 1, 'BIG HIT waits in the bag')
        s = self.settle(s, pick=lambda o: next((a for a in o if a.get('kind') == 'vm_reveal_take'), o[0]))
        self.assertIn("I Find 'Em, I Flatten 'Em", self.labels(s.players[0].hand))
        s = self.step(s, lambda a: a['kind'] == 'sing' and a['source'] == 1
                      and self.e.cards[s.players[0].hand[a['index']]]['label'] == 'Higitus Figitus')
        s = self.settle(s)
        self.assertEqual(s.players[0].ink_drops, 3)
        self.assertEqual(len(s.players[0].deck), 3, 'no second BIG HIT this turn')

    def test_ichabod_bookish_well_read_ramps_after_you_played_a_cost_5_character(self):
        """6.2.4 checked on resolution; a shifted 7-cost counts (its cost is 7); card goes in exerted."""
        ichabod, hook = self.c('Ichabod Crane - Bookish Schoolmaster'), self.c('Hook Hand - Unexpectedly Friendly')
        s = self.scenario(hands=[[hook], []], boards=[[ichabod], []], decks=[[self.abuelita, self.geese], [self.geese]], ink=(5, 0))
        s = self.settle(self.play(s, 'Hook Hand - Unexpectedly Friendly'))
        s = self.settle(self.quest(s, 1))
        self.assertEqual(self.labels(s.players[0].inkwell[-1:]), ['Abuelita - Loving Grandmother'])
        self.assertEqual((len(s.players[0].inkwell), s.players[0].ready_ink), (6, 0))
        researcher, curious = self.c('Honey Lemon - Ingenious Researcher'), self.c('Honey Lemon - Endlessly Curious')
        s = self.scenario(hands=[[researcher], []], boards=[[ichabod, curious], []], ink=(5, 0))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'shift'))
        s = self.settle(self.quest(s, 1))
        self.assertEqual(len(s.players[0].inkwell), 6)

    def test_ichabod_bookish_well_read_needs_a_cost_5_character_played_this_turn(self):
        """A cost-3 play, or a cost-5 character already in play, doesn't satisfy the condition."""
        ichabod, hook = self.c('Ichabod Crane - Bookish Schoolmaster'), self.c('Hook Hand - Unexpectedly Friendly')
        s = self.scenario(hands=[[self.abuelita], []], boards=[[ichabod], []], ink=(5, 0))
        s = self.settle(self.quest(self.settle(self.play(s, 'Abuelita - Loving Grandmother')), 1))
        self.assertEqual(len(s.players[0].inkwell), 5)
        s = self.scenario(boards=[[ichabod, hook], []])
        s = self.settle(self.quest(s, 1))
        self.assertEqual(len(s.players[0].inkwell), 0)

    def test_ichabod_scared_chilling_tale_may_put_him_into_inkwell_exerted_when_banished(self):
        """7.4.3 leaves-play trigger; 'this card' from the discard; non-inkable card can still be put in by effect."""
        ichabod = self.c('Ichabod Crane - Scared Out of His Mind')
        s = self.scenario(boards=[[ichabod], [self.at(self.abuelita, ready=False)]])
        s = self.step(s, lambda a: a['kind'] == 'challenge')
        taken = self.settle(s, pick=self.accept)
        self.assertEqual(self.labels(taken.players[0].inkwell), ['Ichabod Crane - Scared Out of His Mind'])
        self.assertEqual((taken.players[0].ready_ink, taken.players[0].discard), (0, []))
        kept = self.settle(s, pick=self.decline)
        self.assertEqual(self.labels(kept.players[0].discard), ['Ichabod Crane - Scared Out of His Mind'])

    def test_incrediboy_nerding_out_gains_1_lore_if_any_hero_is_in_play(self):
        """6.2.4: 'if a Hero character is in play' (either player's), checked on resolution."""
        incrediboy, hero = self.c('Incrediboy - Buddy Pine'), self.c('Darkwing Duck - Crime Fighter')
        for boards, lore in (([[], [hero]], 1), ([[hero], []], 1), ([[], [self.geese]], 0)):
            with self.subTest(boards=boards):
                s = self.scenario(hands=[[incrediboy], []], boards=boards, ink=(2, 0))
                s = self.settle(self.play(s, 'Incrediboy - Buddy Pine'))
                self.assertEqual(s.players[0].lore, lore)

    def test_incrediboy_spoiler_alert_syndrome_can_shift_onto_him(self):
        """8.10: Shift onto a character with the same name; SPOILER ALERT adds Syndrome for Shift."""
        syndrome = self.c('Syndrome - Out for Revenge')
        s = self.scenario(hands=[[syndrome], []], boards=[[self.c('Incrediboy - Buddy Pine')], []], ink=(4, 0))
        self.assertEqual([a['source'] for a in self.actions(s) if a['kind'] == 'shift'], [1])
        s = self.scenario(hands=[[syndrome], []], boards=[[self.geese], []], ink=(4, 0))
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'shift'], [])


class SongsAndActions(AuditBase):
    def test_higitus_figitus_gives_3_ink_drops_that_pay_costs(self):
        """1.13.1.2 and 4.3.2.4: each ink drop pays 1."""
        s = self.scenario(hands=[[self.c('Higitus Figitus'), self.abuelita], []], ink=(6, 0))
        s = self.settle(self.play(s, 'Higitus Figitus'))
        self.assertEqual((s.players[0].ready_ink, s.players[0].ink_drops), (0, 3))
        self.assertEqual([a.get('drops') for a in self.plays(s, 'Abuelita - Loving Grandmother')], [3])

    def test_higitus_figitus_sung_by_singer_6_but_not_singer_2(self):
        """8.11.1 Singer N; a cost-6 song needs a singing value of 6."""
        s = self.scenario(hands=[[self.c('Higitus Figitus')], []],
                          boards=[[self.c('Héctor Rivera - Gone to Pieces'), self.c('Héctor Rivera - Street Musician')], []])
        self.assertEqual([a['source'] for a in self.actions(s) if a['kind'] == 'sing'], [1])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'sing'))
        self.assertEqual(s.players[0].ink_drops, 3)

    def test_i_find_em_i_flatten_em_banishes_every_item_of_both_players(self):
        """'Banish all items' needs no choice (8.15.2), so it hits everything."""
        s = self.scenario(hands=[[self.c("I Find 'Em, I Flatten 'Em")], []],
                          boards=[[self.c('Hidden Trap'), self.geese, self.c('Hidden Cove - Tranquil Haven')],
                                  [self.badge, self.badge, self.abuelita]], ink=(4, 0))
        s = self.settle(self.play(s, "I Find 'Em, I Flatten 'Em"))
        self.assertEqual(self.board_labels(s, 0), ['Abigail & Amelia - Gossiping Geese', 'Hidden Cove - Tranquil Haven'])
        self.assertEqual(self.board_labels(s, 1), ['Abuelita - Loving Grandmother'])

    def _never_not(self, own, opposing=()):
        s = self.scenario(hands=[[self.c("I'm Never Not by Your Side")], []], boards=[own, list(opposing)], ink=(5, 0))
        s = self.play(s, "I'm Never Not by Your Side")
        return self.e.step(s, self.actions(s)[0])

    def test_im_never_not_by_your_side_removes_up_to_4_from_your_characters_1_lore_each(self):
        """6.1.3 'up to' (0 allowed); only your characters; lore equals damage removed."""
        s = self._never_not([self.at(self.abuelita, damage=2), self.at(self.callaghan, damage=3)],
                            [self.at(self.abuelita, damage=2)])
        self.assertEqual({a.get('target') for a in self.actions(s) if a['kind'] == 'vm_linked_heal'}, {1, 2})
        s = self.step(s, lambda a: a.get('target') == 1 and a.get('amount') == 2)
        self.assertEqual(max(a['amount'] for a in self.actions(s) if a['kind'] == 'vm_linked_heal'), 2, 'budget 4 total')
        s = self.settle(self.step(s, lambda a: a.get('target') == 2 and a.get('amount') == 2))
        self.assertEqual([b.damage for b in s.players[0].board], [0, 1])
        self.assertEqual(s.players[0].lore, 4)
        self.assertEqual(s.players[1].board[0].damage, 2)

    def test_im_never_not_by_your_side_removing_less_gains_less(self):
        s = self._never_not([self.at(self.abuelita, damage=2)])
        s = self.step(s, lambda a: a.get('target') == 1 and a.get('amount') == 1)
        s = self.settle(s, pick=lambda o: next(a for a in o if a['kind'] == 'vm_linked_finish'))
        self.assertEqual((s.players[0].board[0].damage, s.players[0].lore), (1, 1))

    def test_im_stuck_chosen_exerted_character_skips_only_its_next_ready_step(self):
        """'Chosen exerted character' (Ward 8.15.1; ready ones excluded); readies the turn after."""
        s = self.scenario(hands=[[self.c("I'm Stuck!")], []],
                          boards=[[self.at(self.geese, ready=False), self.abuelita],
                                  [self.at(self.abuelita, ready=False), self.at(self.prince_ali, ready=False), self.geese]], ink=(1, 0))
        s = self.play(s, "I'm Stuck!")
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 3])
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        s = self.end_turn(s)
        self.assertEqual([b.ready for b in s.players[1].board], [False, True, True])
        s = self.end_turn(self.end_turn(s))
        self.assertTrue(s.players[1].board[0].ready)

    def test_im_stuck_on_your_own_character_applies_to_your_next_turn(self):
        """'their next turn' is the turn of the chosen character's player."""
        s = self.scenario(hands=[[self.c("I'm Stuck!")], []], boards=[[self.at(self.geese, ready=False)], []], ink=(1, 0))
        s = self.settle(self.play(s, "I'm Stuck!"))
        s = self.end_turn(self.end_turn(s))
        self.assertFalse(s.players[0].board[0].ready)

    def test_i2i_two_singers_each_player_draws_2_gains_2_and_singers_ready_but_cannot_quest(self):
        """8.12 Sing Together; 'If 2 or more characters sang this song, ready them. They can't quest'."""
        s = self.scenario(hands=[[self.c('I2I')], []], boards=[[self.c('Héctor Rivera - Gone to Pieces'), self.abuelita], []],
                          lore=(3, 4))
        s = self.settle(self.sing_together(s, 0, [1, 2]))
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (2, 2))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (5, 6))
        self.assertTrue(all(b.ready for b in s.players[0].board))
        self.assertEqual([a for a in self.actions(s) if a['kind'] == 'quest'], [])

    def test_i2i_one_singer_or_played_with_ink_readies_nobody(self):
        s = self.scenario(hands=[[self.c('I2I')], []], boards=[[self.c('Maleficent - Monstrous Dragon'), self.geese], []])
        s = self.settle(self.step(s, lambda a: a['kind'] == 'sing'))
        self.assertEqual([b.ready for b in s.players[0].board], [False, True])
        self.assertEqual((s.players[0].lore, s.players[1].lore), (2, 2))
        self.assertTrue([a for a in self.actions(s) if a['kind'] == 'quest'])
        s = self.scenario(hands=[[self.c('I2I')], []], boards=[[self.at(self.geese, ready=False)], []], ink=(9, 0))
        s = self.settle(self.play(s, 'I2I'))
        self.assertFalse(s.players[0].board[0].ready)
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (2, 2))

    def test_if_i_didnt_have_you_you_and_the_other_player_each_draw_2(self):
        s = self.scenario(hands=[[self.c("If I Didn't Have You")], []], ink=(3, 0))
        s = self.settle(self.play(s, "If I Didn't Have You"))
        self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (2, 2))

    def test_if_she_doesnt_scare_you_banish_your_character_to_banish_a_chosen_character(self):
        """6.1.5.1 '[A] to [B]'; [B]'s 'chosen character' excludes opposing Ward (8.15.1)."""
        s = self.scenario(hands=[[self.c("If She Doesn't Scare You")], []],
                          boards=[[self.geese, self.abuelita], [self.callaghan, self.prince_ali]], ink=(4, 0))
        s = self.play(s, "If She Doesn't Scare You")
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2], '[A]: your characters')
        s = self.step(s, lambda a: a.get('target') == 1)
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [2, 3], '[B]: any character but Ward')
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(self.board_labels(s, 0), ['Abuelita - Loving Grandmother'])

    def test_if_she_doesnt_scare_you_without_a_character_of_yours_banishes_nothing(self):
        """6.1.5.1: [A] can't be done, so [B] doesn't happen."""
        s = self.scenario(hands=[[self.c("If She Doesn't Scare You")], []], boards=[[], [self.callaghan]], ink=(4, 0))
        s = self.settle(self.play(s, "If She Doesn't Scare You"))
        self.assertEqual(self.board_labels(s, 1), ['Abigail Callaghan - Seasoned Test Pilot'])

    def test_improvise_chosen_character_plus1_strength_then_draw(self):
        """Ward (8.15.1) on the choice; 'Draw a card' is a separate sentence (6.1.2)."""
        s = self.scenario(hands=[[self.c('Improvise')], []], boards=[[self.geese], [self.abuelita, self.prince_ali]], ink=(1, 0))
        s = self.play(s, 'Improvise')
        self.assertEqual(sorted(a['target'] for a in self.actions(s)), [1, 2])
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual(self.stat(s, 1, 'Abuelita - Loving Grandmother', 'strength'), 4)
        self.assertEqual(len(s.players[0].hand), 1)

    def test_improvise_with_no_legal_target_still_draws(self):
        s = self.scenario(hands=[[self.c('Improvise')], []], boards=[[], [self.prince_ali]], ink=(1, 0))
        s = self.settle(self.play(s, 'Improvise'))
        self.assertEqual(len(s.players[0].hand), 1)


if __name__ == '__main__':
    unittest.main()
