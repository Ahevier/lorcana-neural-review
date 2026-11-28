"""Card-by-card rules audit, batch 28 (Scar - Created by the Vine .. Sid Phillips - Toy Surgeon).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings about the Rust engine are in data/audit-notes/28.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_28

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
BATCH = BATCHES / '28.txt'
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


    def uid(self, s, seat, label):
        return self.board(s, seat, label).uid

    def resolve_pick(self, s, **fields):
        """Take the one pending/bag option whose fields match."""
        return self.take(s, **fields)

    @property
    def woody(self):  # Woody - Waiting for a Friend: vanilla 1-cost 2/2 Toy
        return self.c('Woody - Waiting for a Friend')

    @property
    def buzz(self):  # Buzz Lightyear - Space Ranger: vanilla 2-cost 3/3 Toy
        return self.c('Buzz Lightyear - Space Ranger')

    @property
    def higgins(self):  # Higgins - Undercover Officer: vanilla 1-cost 2/2 Detective
        return self.c('Higgins - Undercover Officer')

    @property
    def li_shang(self):  # Li Shang - Valiant Leader: Floodborn, only Shift 4, 9/5
        return self.c('Li Shang - Valiant Leader')

    @property
    def agrabah(self):  # Agrabah - Marketplace: vanilla location, move cost 1
        return self.c('Agrabah - Marketplace')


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

    def test_vanilla_and_keyword_only_cards_have_no_other_program(self):
        """Vanilla: Scuttle - Directing Traffic, Sebastian - Loyal Crab, Sergeant Tibbs - Courageous Cat,
        Shere Khan - Keen-Eyed Hunter. Keyword only: Scuttle - Birdbrained (Ward), Shanti - Village Girl
        (Singer 5), Sheriff of Nottingham - Vine Slayer (Challenger +3)."""
        expected = {
            'Scuttle - Directing Traffic': {},
            'Sebastian - Loyal Crab': {},
            'Sergeant Tibbs - Courageous Cat': {},
            'Shere Khan - Keen-Eyed Hunter': {},
            'Scuttle - Birdbrained': {'Ward': 1},
            'Shanti - Village Girl': {'Singer': 5},
            'Sheriff of Nottingham - Vine Slayer': {'Challenger': 3},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], keywords))

    def test_keyword_numbers_on_cards_with_other_abilities(self):
        """Boost 2 (Scar - Eerily Prepared, Scrooge's Counting House), Boost 1 (Ghostly Ebenezer), Shift 4
        (Cavern Prospector, Reformed Ebenezer), Shift 5 (Fierce and Furious), Evasive (Fearsome Tiger),
        Sing Together 10 (Second Star to the Right)."""
        expected = {
            'Scar - Eerily Prepared': {'Boost': 2},
            "Scrooge's Counting House - Ebenezer's Office": {'Boost': 2},
            'Scrooge McDuck - Ghostly Ebenezer': {'Boost': 1},
            'Scrooge McDuck - Cavern Prospector': {'Shift': 4},
            'Scrooge McDuck - Reformed Ebenezer': {'Shift': 4},
            'Shere Khan - Fierce and Furious': {'Shift': 5},
            'Shere Khan - Fearsome Tiger': {'Evasive': 1},
            'Second Star to the Right': {'Sing Together': 10},
        }
        for label, keywords in expected.items():
            with self.subTest(card=label):
                self.assertEqual(self.e.cards[self.c(label)]['keywords'], keywords)


# =====================================================================================================
class ScarToScreamCanister(AuditBase):

    # ---- Scar - Created by the Vine ---------------------------------------------------------------
    @property
    def vine_scar(self):
        return self.c('Scar - Created by the Vine')

    def test_scar_created_by_the_vine_victors_reward_gains_1_lore_when_your_floodborn_banishes_in_a_challenge(self):
        """VICTOR'S REWARD: 'During your turn, whenever one of your Floodborn characters banishes another
        character in a challenge, gain 1 lore.' Scar is himself Floodborn (rule 1.8.1.4: banished by that
        character)."""
        s = self.scenario(boards=[[self.at(self.vine_scar)], [self.exerted(self.geese)]])
        s = self.take(s, kind='challenge', source=self.uid(s, 0, 'Scar - Created by the Vine'))
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(s.players[0].lore, 1)

    def test_scar_created_by_the_vine_victors_reward_ignores_non_floodborn_and_the_opponents_turn(self):
        """A Storyborn character of yours banishing gives nothing; on the opponent's turn ('During your turn',
        6.1.13.1) Scar banishing the challenger as defender gives nothing."""
        s = self.scenario(boards=[[self.at(self.vine_scar), self.at(self.abuelita)], [self.exerted(self.geese)]])
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, 'Abuelita - Loving Grandmother')))
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(s.players[0].lore, 0)
        # Opponent's turn: their geese challenge my exerted Scar and are banished by him.
        s = self.scenario(boards=[[self.exerted(self.vine_scar)], [self.at(self.geese)]], active=1)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(s.players[0].lore, 0)

    def test_scar_created_by_the_vine_fill_the_ranks_draws_when_your_floodborn_is_banished_on_opponents_turn(self):
        """FILL THE RANKS: 'During an opponent's turn, whenever one of your Floodborn characters is banished,
        draw a card.' Scar himself counts (7.4.3: leaves-play triggers see the card leaving)."""
        s = self.scenario(boards=[[self.exerted(self.vine_scar)], [self.at(self.callaghan)]], active=1)
        hand = len(s.players[0].hand)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertIn('Scar - Created by the Vine', self.labels(s.players[0].discard))
        self.assertEqual(len(s.players[0].hand), hand + 1)

    def test_scar_created_by_the_vine_fill_the_ranks_does_not_draw_on_your_own_turn(self):
        """'During an opponent's turn' (6.1.13.1): your Floodborn banished on your turn draws nothing."""
        s = self.scenario(boards=[[self.at(self.vine_scar)], [self.exerted(self.callaghan)]])
        hand = len(s.players[0].hand)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertIn('Scar - Created by the Vine', self.labels(s.players[0].discard))
        self.assertEqual(len(s.players[0].hand), hand)

    # ---- Scar - Eerily Prepared -------------------------------------------------------------------
    def test_scar_eerily_prepared_boosting_gives_chosen_opposing_non_ward_character_minus_5_strength(self):
        """SURVIVAL OF THE FITTEST: 'Whenever you put a card under this character, chosen opposing character
        gets -5 strength this turn.' Boost puts the card under him (8.4.1); Ward can't be chosen (8.15.1)."""
        s = self.scenario(boards=[[self.at(self.c('Scar - Eerily Prepared'))],
                                  [self.at(self.callaghan), self.at(self.prince_ali)]], ink=(2, 0))
        s = self.take(s, kind='boost')
        self.assertEqual(len(self.board(s, 0, 'Scar - Eerily Prepared').under), 1)
        self.assertEqual({a.get('target') for a in self.actions(s)}, {self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')})
        s = self.settle(s)
        self.assertEqual(self.stat(s, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 2)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 7)

    # ---- Scar - Finally King ----------------------------------------------------------------------
    @property
    def king(self):
        return self.c('Scar - Finally King')

    def test_scar_finally_king_be_grateful_gives_only_your_ally_characters_plus_1_strength(self):
        """BE GRATEFUL: 'Your Ally characters get +1 strength.' Not opposing Allies, not non-Allies, not Scar."""
        s = self.scenario(boards=[[self.at(self.king), self.at(self.abuelita), self.at(self.geese)],
                                  [self.at(self.abuelita)]])
        self.assertEqual(self.stat(s, 0, 'Abuelita - Loving Grandmother', 'strength'), 4)
        self.assertEqual(self.stat(s, 0, 'Abigail & Amelia - Gossiping Geese', 'strength'), 2)
        self.assertEqual(self.stat(s, 0, 'Scar - Finally King', 'strength'), 5)
        self.assertEqual(self.stat(s, 1, 'Abuelita - Loving Grandmother', 'strength'), 3)

    def test_scar_finally_king_stick_with_me_draws_the_allys_strength_then_discards_2_and_banishes_it(self):
        """STICK WITH ME: 'At the end of your turn, if this character is exerted, you may draw cards equal to
        the strength of chosen Ally character of yours. If you do, choose and discard 2 cards and banish that
        character.' Abuelita has 3 + 1 (BE GRATEFUL) = 4."""
        s = self.scenario(boards=[[self.exerted(self.king), self.at(self.abuelita)], []],
                          decks=[[self.geese] * 3 + [self.callaghan] * 3, [self.geese] * 6])
        s = self.take(s, kind='end')
        s = self.take(s, kind='resolve', target=self.uid(s, 0, 'Abuelita - Loving Grandmother'))
        self.assertEqual(len(s.players[0].hand), 4)
        self.assertEqual({len(a['indices']) for a in self.actions(s)}, {2})
        s = self.settle(s)
        self.assertEqual(len(s.players[0].hand), 2)
        self.assertEqual(sorted(self.labels(s.players[0].discard)).count('Abuelita - Loving Grandmother'), 1)
        self.assertEqual(self.board_labels(s, 0), ['Scar - Finally King'])

    def test_scar_finally_king_stick_with_me_does_nothing_if_scar_is_ready_or_the_may_is_declined(self):
        """6.2.4: the 'if this character is exerted' condition is checked on resolution; 6.1.4: a declined
        'may' performs no part of the sentence, and 'If you do' (6.1.5.1) then does not happen."""
        s = self.scenario(boards=[[self.at(self.king), self.at(self.abuelita)], []])
        s = self.end_turn(s)
        self.assertEqual(len(s.players[0].hand), 0)
        self.assertIn('Abuelita - Loving Grandmother', self.board_labels(s, 0))
        s = self.scenario(boards=[[self.exerted(self.king), self.at(self.abuelita)], []])
        s = self.take(s, kind='end')
        s = self.settle(s, pick=self.decline)
        self.assertEqual((len(s.players[0].hand), s.players[0].discard), (0, []))
        self.assertIn('Abuelita - Loving Grandmother', self.board_labels(s, 0))

    # ---- Scout Ahead ------------------------------------------------------------------------------
    def test_scout_ahead_gains_2_lore_only_if_an_opponent_has_more_lore(self):
        """'If an opponent has more lore than you, gain 2 lore.' Equal lore is not more."""
        for opp, expected in ((3, 3), (1, 1)):
            with self.subTest(opponent_lore=opp):
                s = self.scenario(hands=[[self.c('Scout Ahead')], []], ink=(1, 0), lore=(1, opp))
                s = self.settle(self.play(s, 'Scout Ahead'))
                self.assertEqual(s.players[0].lore, expected)

    # ---- Scram! -----------------------------------------------------------------------------------
    def test_scram_puts_chosen_opposing_cost_2_or_less_character_into_their_inkwell_exerted(self):
        """'Put chosen opposing character with cost 2 or less into their player's inkwell facedown and
        exerted.' Cost 3 and Ward characters can't be chosen (6.1.3.1, 8.15.1); 7.5.6."""
        s = self.scenario(hands=[[self.c('Scram!')], []],
                          boards=[[], [self.at(self.geese), self.at(self.abuelita), self.at(self.prince_ali)]],
                          ink=(1, 2))
        s = self.play(s, 'Scram!')
        self.assertEqual([a.get('target') for a in self.actions(s)], [self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese')])
        s = self.settle(s)
        p = s.players[1]
        self.assertEqual(self.board_labels(s, 1), ['Abuelita - Loving Grandmother', 'Aladdin - Prince Ali'])
        self.assertEqual((len(p.inkwell), p.ready_ink), (3, 2))
        self.assertIn(self.geese, p.inkwell)

    # ---- Scream Canister --------------------------------------------------------------------------
    def test_scream_canister_exerts_all_your_ink_and_chosen_opposing_character_with_2_strength_or_less(self):
        """ERRATIC SCREAMS '[exert], 2 ink - Exert all cards in your inkwell. Exert chosen opposing character
        with 2 strength or less.' Strength 3 and Ward characters can't be chosen."""
        s = self.scenario(boards=[[self.at(self.c('Scream Canister'))],
                                  [self.at(self.geese), self.at(self.woody), self.at(self.abuelita), self.at(self.prince_ali)]],
                          ink=(4, 0))
        s = self.take(s, kind='activate')
        s = self.take(s, kind='resolve_action')
        self.assertEqual({a['target'] for a in self.actions(s)},
                         {self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese'), self.uid(s, 1, 'Woody - Waiting for a Friend')})
        s = self.settle(self.take(s, target=self.uid(s, 1, 'Woody - Waiting for a Friend')))
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertFalse(self.board(s, 1, 'Woody - Waiting for a Friend').ready)
        self.assertTrue(self.board(s, 1, 'Abigail & Amelia - Gossiping Geese').ready)

    def test_scream_canister_cannot_be_activated_without_2_ready_ink(self):
        """Rules 1.5.3 / 4.4: the 2 ink cost must be paid in full."""
        s = self.scenario(boards=[[self.at(self.c('Scream Canister'))], [self.at(self.geese)]], ink=(1, 0))
        self.assertEqual(self.actions(s, 'activate'), [])


# =====================================================================================================
class ScroogeMcDuckCards(AuditBase):

    @staticmethod
    def under(card):
        return {'card': card, 'faceup': False}

    # ---- Scrooge McDuck - Cavern Prospector -------------------------------------------------------
    def test_cavern_prospector_speculation_may_put_top_card_under_a_boost_character_you_play(self):
        """SPECULATION: 'Whenever you play a character or location with Boost, you may put the top card of
        your deck facedown under them.' Putting it under Scar - Eerily Prepared also triggers his 'Whenever
        you put a card under this character'."""
        s = self.scenario(hands=[[self.c('Scar - Eerily Prepared')], []],
                          boards=[[self.at(self.c('Scrooge McDuck - Cavern Prospector'))], [self.at(self.callaghan)]],
                          ink=(5, 0))
        deck = len(s.players[0].deck)
        s = self.play(s, 'Scar - Eerily Prepared')
        s = self.e.step(s, self.accept(self.actions(s)))
        self.assertEqual(len(self.board(s, 0, 'Scar - Eerily Prepared').under), 1)
        self.assertEqual(len(s.players[0].deck), deck - 1)
        s = self.settle(s)
        self.assertEqual(self.stat(s, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 2)

    def test_cavern_prospector_speculation_includes_boost_locations_and_ignores_cards_without_boost(self):
        """'a character or location with Boost': Scrooge's Counting House (Boost 2) qualifies; the vanilla
        geese do not trigger it."""
        s = self.scenario(hands=[[self.c("Scrooge's Counting House - Ebenezer's Office"), self.geese], []],
                          boards=[[self.at(self.c('Scrooge McDuck - Cavern Prospector'))], []], ink=(4, 0))
        s = self.play(s, "Scrooge's Counting House - Ebenezer's Office")
        s = self.settle(s, pick=self.accept)
        self.assertEqual(len(self.board(s, 0, "Scrooge's Counting House - Ebenezer's Office").under), 1)
        deck = len(s.players[0].deck)
        s = self.play(s, 'Abigail & Amelia - Gossiping Geese')
        self.assertFalse(s.bag)
        self.assertEqual(len(s.players[0].deck), deck)

    def test_cavern_prospector_speculation_declined_puts_nothing_under(self):
        """6.1.4: 'you may' declined, nothing happens."""
        s = self.scenario(hands=[[self.c('Scrooge McDuck - Ghostly Ebenezer')], []],
                          boards=[[self.at(self.c('Scrooge McDuck - Cavern Prospector'))], []], ink=(2, 0))
        deck = len(s.players[0].deck)
        s = self.settle(self.play(s, 'Scrooge McDuck - Ghostly Ebenezer'), pick=self.decline)
        self.assertEqual(len(self.board(s, 0, 'Scrooge McDuck - Ghostly Ebenezer').under), 0)
        self.assertEqual(len(s.players[0].deck), deck)

    # ---- Scrooge McDuck - Ebenezer Scrooge --------------------------------------------------------
    def test_ebenezer_scrooge_payment_due_opponent_loses_1_lore_and_you_draw_per_lore_lost(self):
        """PAYMENT DUE: 'Whenever this character quests, each opponent loses 1 lore. Draw a card for each 1
        lore lost this way.' At 0 lore nothing is lost (1.11.1), so nothing is drawn."""
        for opp, after, drawn in ((3, 2, 1), (0, 0, 0)):
            with self.subTest(opponent_lore=opp):
                s = self.scenario(boards=[[self.at(self.c('Scrooge McDuck - Ebenezer Scrooge'))], []], lore=(0, opp))
                s = self.settle(self.take(s, kind='quest'))
                self.assertEqual((s.players[0].lore, s.players[1].lore, len(s.players[0].hand)), (1, after, drawn))

    def test_ebenezer_scrooge_foreclosure_gains_1_lore_at_end_of_turn_only_if_an_opponent_has_0_lore(self):
        """FORECLOSURE: 'At the end of your turn, if an opponent has 0 lore, you gain 1 lore.'"""
        for opp, expected in ((0, 1), (1, 0)):
            with self.subTest(opponent_lore=opp):
                s = self.scenario(boards=[[self.at(self.c('Scrooge McDuck - Ebenezer Scrooge'))], []], lore=(0, opp))
                s = self.end_turn(s)
                self.assertEqual(s.players[0].lore, expected)

    # ---- Scrooge McDuck - Ghostly Ebenezer --------------------------------------------------------
    def test_ghostly_ebenezer_counting_coins_gets_plus_1_strength_and_willpower_per_card_under_him(self):
        """COUNTING COINS: 'This character gets +1 strength and +1 willpower for each card under him.'"""
        s = self.scenario(boards=[[self.at(self.c('Scrooge McDuck - Ghostly Ebenezer'))], []], ink=(1, 0))
        self.assertEqual((self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'strength'),
                          self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'willpower')), (3, 3))
        s = self.take(s, kind='boost')
        self.assertEqual((self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'strength'),
                          self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'willpower')), (4, 4))
        s = self.scenario(boards=[[self.at(self.c('Scrooge McDuck - Ghostly Ebenezer'),
                                           under=[self.under(self.geese), self.under(self.geese)])], []])
        self.assertEqual((self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'strength'),
                          self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'willpower')), (5, 5))

    # ---- Scrooge McDuck - Miserly Ebenezer --------------------------------------------------------
    def test_miserly_ebenezer_bah_humbug_inking_on_your_turn_gives_chosen_character_minus_1_strength(self):
        """BAH, HUMBUG: 'During your turn, whenever a card is put into your inkwell, chosen character gets -1
        strength this turn.' Any non-Ward character can be chosen (8.15.1)."""
        s = self.scenario(hands=[[self.geese], []],
                          boards=[[self.at(self.c('Scrooge McDuck - Miserly Ebenezer'))],
                                  [self.at(self.callaghan), self.at(self.prince_ali)]])
        s = self.take(s, kind='ink')
        callaghan = self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        self.assertEqual({a.get('target') for a in self.actions(s)},
                         {self.uid(s, 0, 'Scrooge McDuck - Miserly Ebenezer'), callaghan})
        s = self.settle(self.take(s, target=callaghan))
        self.assertEqual(self.stat(s, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 6)

    def test_miserly_ebenezer_bah_humbug_does_not_trigger_on_the_opponents_turn(self):
        """'During your turn' (6.1.13.1): the opponent's Scram! puts my geese into my inkwell on their turn."""
        s = self.scenario(hands=[[], [self.c('Scram!')]],
                          boards=[[self.at(self.c('Scrooge McDuck - Miserly Ebenezer')), self.at(self.geese)],
                                  [self.at(self.callaghan)]], ink=(0, 1), active=1)
        s = self.settle(self.play(s, 'Scram!'))
        self.assertEqual(len(s.players[0].inkwell), 1)
        self.assertEqual(self.stat(s, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 7)
        self.assertEqual(self.stat(s, 0, 'Scrooge McDuck - Miserly Ebenezer', 'strength'), 3)

    # ---- Scrooge McDuck - On the Right Track ------------------------------------------------------
    def test_on_the_right_track_gives_chosen_character_with_a_card_under_them_plus_1_lore_this_turn(self):
        """FABULOUS WEALTH: 'When you play this character, chosen character with a card under them gets +1
        lore this turn.' Either player's character with a card under it can be chosen; others can't."""
        s = self.scenario(hands=[[self.c('Scrooge McDuck - On the Right Track')], []],
                          boards=[[self.at(self.geese),
                                   self.at(self.c('Scrooge McDuck - Ghostly Ebenezer'), under=[self.under(self.geese)])],
                                  [self.at(self.abuelita, under=[self.under(self.geese)]), self.at(self.callaghan)]],
                          ink=(3, 0))
        s = self.play(s, 'Scrooge McDuck - On the Right Track')
        ghostly = self.uid(s, 0, 'Scrooge McDuck - Ghostly Ebenezer')
        self.assertEqual({a.get('target') for a in self.actions(s)},
                         {ghostly, self.uid(s, 1, 'Abuelita - Loving Grandmother')})
        s = self.settle(self.take(s, target=ghostly))
        self.assertEqual(self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'lore'), 2)
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 0, 'Scrooge McDuck - Ghostly Ebenezer', 'lore'), 1)

    # ---- Scrooge McDuck - Reformed Ebenezer -------------------------------------------------------
    def test_reformed_ebenezer_spreading_joy_puts_a_card_under_each_other_character_and_grants_ward(self):
        """SPREADING JOY: 'you may put a card from the top of your deck facedown under each of your other
        characters. If you do, those characters gain Ward until the start of your next turn.' (6.1.13.3)"""
        s = self.scenario(hands=[[self.c('Scrooge McDuck - Reformed Ebenezer')], []],
                          boards=[[self.at(self.geese), self.at(self.abuelita)], []], ink=(6, 0))
        deck = len(s.players[0].deck)
        s = self.play(s, 'Scrooge McDuck - Reformed Ebenezer')
        s = self.settle(s, pick=self.accept)
        self.assertEqual(len(s.players[0].deck), deck - 2)
        for label in ('Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'):
            self.assertEqual(len(self.board(s, 0, label).under), 1)
            self.assertIn('Ward', self.kw(s, 0, label))
        self.assertEqual(len(self.board(s, 0, 'Scrooge McDuck - Reformed Ebenezer').under), 0)
        self.assertNotIn('Ward', self.kw(s, 0, 'Scrooge McDuck - Reformed Ebenezer'))
        s = self.end_turn(s)  # the opponent's turn: Ward still applies
        self.assertIn('Ward', self.kw(s, 0, 'Abuelita - Loving Grandmother'))
        s = self.end_turn(s)  # start of my next turn: Ward ends
        self.assertNotIn('Ward', self.kw(s, 0, 'Abuelita - Loving Grandmother'))

    def test_reformed_ebenezer_spreading_joy_without_enough_cards_puts_what_it_can_and_grants_no_ward(self):
        """6.1.5.1: '[A]. If you do, [B]' - if [A] can't be completely performed, [B] doesn't happen. With one
        card left for two other characters, one card goes under and nobody gains Ward."""
        s = self.scenario(hands=[[self.c('Scrooge McDuck - Reformed Ebenezer')], []],
                          boards=[[self.at(self.geese), self.at(self.abuelita)], []], ink=(6, 0),
                          decks=[[self.callaghan], [self.geese] * 3])
        s = self.settle(self.play(s, 'Scrooge McDuck - Reformed Ebenezer'), pick=self.accept)
        self.assertEqual(sum(len(b.under) for b in s.players[0].board), 1)
        self.assertFalse(any('Ward' in self.e.keywords(s, b) for b in s.players[0].board))

    def test_reformed_ebenezer_spreading_joy_declined_does_nothing(self):
        s = self.scenario(hands=[[self.c('Scrooge McDuck - Reformed Ebenezer')], []],
                          boards=[[self.at(self.geese)], []], ink=(6, 0))
        deck = len(s.players[0].deck)
        s = self.settle(self.play(s, 'Scrooge McDuck - Reformed Ebenezer'), pick=self.decline)
        self.assertEqual(len(s.players[0].deck), deck)
        self.assertNotIn('Ward', self.kw(s, 0, 'Abigail & Amelia - Gossiping Geese'))

    # ---- Scrooge McDuck - S.H.U.S.H. Agent --------------------------------------------------------
    def test_shush_agent_backup_plan_draws_a_card_then_chooses_and_discards_a_card(self):
        """BACKUP PLAN: 'When you play this character, draw a card, then choose and discard a card.' The
        discard is chosen from the hand after the draw."""
        s = self.scenario(hands=[[self.c('Scrooge McDuck - S.H.U.S.H. Agent'), self.woody], []], ink=(2, 0),
                          decks=[[self.callaghan] + [self.geese] * 5, [self.geese] * 6])
        s = self.play(s, 'Scrooge McDuck - S.H.U.S.H. Agent')
        s = self.e.step(s, self.actions(s)[0])
        self.assertEqual(self.labels(s.players[0].hand), ['Woody - Waiting for a Friend', 'Abigail Callaghan - Seasoned Test Pilot'])
        s = self.settle(self.take(s, kind='discard_choice', indices=[1]))
        self.assertEqual(self.labels(s.players[0].hand), ['Woody - Waiting for a Friend'])
        self.assertEqual(self.labels(s.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])

    def test_shush_agent_on_the_move_returns_to_hand_when_challenged_and_takes_no_damage(self):
        """ON THE MOVE: 'When this character is challenged, return this card to your hand.' The trigger
        resolves before the Challenge Damage step (4.6.5), so he leaves the challenge (4.6.9)."""
        s = self.scenario(boards=[[self.exerted(self.c('Scrooge McDuck - S.H.U.S.H. Agent'))], [self.at(self.callaghan)]],
                          active=1)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(self.labels(s.players[0].hand), ['Scrooge McDuck - S.H.U.S.H. Agent'])
        self.assertEqual((s.players[0].board, s.players[0].discard), ([], []))
        self.assertEqual(self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage, 0)

    # ---- Scrooge's Counting House - Ebenezer's Office ---------------------------------------------
    def test_counting_house_good_business_gets_plus_1_willpower_and_lore_per_card_under_it(self):
        """GOOD BUSINESS: 'This location gets +1 willpower and +1 lore for each card under it.' The boosted
        location gives 2 lore at the start of your turn (1.11.2, 3.2.2)."""
        s = self.scenario(boards=[[self.at(self.c("Scrooge's Counting House - Ebenezer's Office"))], []], ink=(2, 0))
        s = self.take(s, kind='boost')
        label = "Scrooge's Counting House - Ebenezer's Office"
        self.assertEqual((self.stat(s, 0, label, 'willpower'), self.stat(s, 0, label, 'lore')), (5, 2))
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(s.players[0].lore, 2)

# =====================================================================================================
class SearchToShepherd(AuditBase):

    def set_discard(self, s, seat, cards):
        s.players[seat].discard = [self.e._physical(s, cid) for cid in cards]
        s.initial_counts = self.e.inventory(s)
        s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    # ---- Search for Clues -------------------------------------------------------------------------
    def test_search_for_clues_player_with_most_cards_discards_2_and_a_detective_gains_1_lore(self):
        """'The player or players with the most cards in their hands choose and discard 2 cards. If you have a
        Detective character in play, gain 1 lore.' Hands are counted as the action resolves (3 against 2)."""
        s = self.scenario(hands=[[self.c('Search for Clues'), self.geese, self.woody, self.abuelita], [self.geese, self.geese]],
                          boards=[[self.at(self.higgins)], []], ink=(4, 0))
        s = self.play(s, 'Search for Clues')
        s = self.take(s, kind='resolve_action')
        self.assertEqual(s.selection['player'], 0)
        s = self.settle(self.take(s, kind='discard_choice', indices=[0, 1]))
        self.assertEqual(self.labels(s.players[0].hand), ['Abuelita - Loving Grandmother'])
        self.assertEqual(len(s.players[1].hand), 2)
        self.assertEqual(s.players[0].lore, 1)

    def test_search_for_clues_tied_players_both_discard_and_no_detective_means_no_lore(self):
        s = self.scenario(hands=[[self.c('Search for Clues'), self.geese, self.woody], [self.geese, self.abuelita]], ink=(4, 0))
        s = self.settle(self.play(s, 'Search for Clues'))
        self.assertEqual((s.players[0].hand, s.players[1].hand), ([], []))
        self.assertEqual(len(s.players[1].discard), 2)
        self.assertEqual(s.players[0].lore, 0)

    def test_search_for_clues_opponent_with_most_cards_chooses_their_own_discards(self):
        """'choose and discard': the discarding player chooses (selection belongs to seat 1)."""
        s = self.scenario(hands=[[self.c('Search for Clues')], [self.geese, self.abuelita, self.woody]], ink=(4, 0))
        s = self.take(self.play(s, 'Search for Clues'), kind='resolve_action')
        self.assertEqual(s.selection['player'], 1)
        s = self.settle(self.take(s, kind='discard_choice', indices=[0, 1]))
        self.assertEqual(self.labels(s.players[1].hand), ['Woody - Waiting for a Friend'])
        self.assertEqual(self.labels(s.players[0].discard), ['Search for Clues'])

    # ---- Second Star to the Right -----------------------------------------------------------------
    def test_second_star_to_the_right_chosen_player_draws_5_cards(self):
        """'Chosen player draws 5 cards.' Either player can be chosen; a short deck draws what it has (1.12)."""
        for seat in (0, 1):
            with self.subTest(chosen=seat):
                s = self.scenario(hands=[[self.c('Second Star to the Right')], []], ink=(10, 0))
                s = self.take(self.play(s, 'Second Star to the Right'), kind='resolve_action')
                self.assertEqual({a['player'] for a in self.actions(s)}, {0, 1})
                s = self.settle(self.take(s, kind='vm_player_draw', player=seat))
                self.assertEqual((len(s.players[seat].hand), len(s.players[seat].deck)), (5, 1))
                self.assertEqual(len(s.players[1 - seat].hand), 0)
        s = self.scenario(hands=[[self.c('Second Star to the Right')], []], ink=(10, 0), decks=[[self.geese] * 6, [self.geese] * 2])
        s = self.take(self.play(s, 'Second Star to the Right'), kind='resolve_action')
        s = self.settle(self.take(s, kind='vm_player_draw', player=1))
        self.assertEqual((len(s.players[1].hand), len(s.players[1].deck)), (2, 0))

    # ---- Shed Your Weary Load ---------------------------------------------------------------------
    def test_shed_your_weary_load_opponent_discards_each_non_character_card_in_hand(self):
        """'Chosen opponent reveals their hand and discards each non-character card revealed this way.'
        Action, item and location cards go; character cards stay."""
        s = self.scenario(hands=[[self.c('Shed Your Weary Load')],
                                 [self.geese, self.c('Scram!'), self.c('Scream Canister'),
                                  self.c("Scrooge's Counting House - Ebenezer's Office"), self.abuelita]], ink=(5, 0))
        s = self.settle(self.play(s, 'Shed Your Weary Load'))
        self.assertEqual(self.labels(s.players[1].hand), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'])
        self.assertEqual(sorted(self.labels(s.players[1].discard)),
                         ['Scram!', 'Scream Canister', "Scrooge's Counting House - Ebenezer's Office"])

    # ---- Shenzi - Hyena Pack Leader ---------------------------------------------------------------
    @property
    def shenzi(self):
        return self.c('Shenzi - Hyena Pack Leader')

    def test_shenzi_ill_handle_this_gets_plus_3_strength_only_while_at_a_location(self):
        """I'LL HANDLE THIS: 'While this character is at a location, she gets +3 strength.' (6.1.13.5)"""
        s = self.scenario(boards=[[self.at(self.agrabah), self.at(self.shenzi, location_uid=1)], []])
        self.assertEqual(self.stat(s, 0, 'Shenzi - Hyena Pack Leader', 'strength'), 3)
        s = self.scenario(boards=[[self.at(self.shenzi)], []])
        self.assertEqual(self.stat(s, 0, 'Shenzi - Hyena Pack Leader', 'strength'), 0)

    def test_shenzi_whats_the_hurry_may_draw_when_she_challenges_a_character_while_at_a_location(self):
        """WHAT'S THE HURRY?: 'While this character is at a location, whenever she challenges another
        character, you may draw a card.' Challenging a location is not challenging a character."""
        s = self.scenario(boards=[[self.at(self.agrabah), self.at(self.shenzi, location_uid=1)],
                                  [self.exerted(self.geese), self.at(self.cove)]])
        geese, cove = self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese'), self.uid(s, 1, 'Hidden Cove - Tranquil Haven')
        drew = self.settle(self.take(s, kind='challenge', target=geese), pick=self.accept)
        self.assertEqual(len(drew.players[0].hand), 1)
        declined = self.settle(self.take(s, kind='challenge', target=geese), pick=self.decline)
        self.assertEqual(len(declined.players[0].hand), 0)
        location = self.take(s, kind='challenge', target=cove)
        self.assertFalse(location.bag)
        self.assertEqual(len(self.settle(location).players[0].hand), 0)

    def test_shenzi_whats_the_hurry_does_not_trigger_away_from_a_location(self):
        """6.1.13.6: the 'while' must be true when she challenges, or the ability isn't added to the bag."""
        s = self.scenario(boards=[[self.at(self.shenzi)], [self.exerted(self.geese)]])
        s = self.take(s, kind='challenge')
        self.assertFalse(s.bag)
        self.assertEqual(len(self.settle(s).players[0].hand), 0)

    # ---- Shepherd's Journal -----------------------------------------------------------------------
    def test_shepherds_journal_margin_notes_may_look_and_keep_the_card_on_top_or_discard_it(self):
        """MARGIN NOTES: 'you may look at the top card of your deck. Put it on either the top of your deck or
        into your discard.'"""
        s = self.scenario(hands=[[self.c("Shepherd's Journal")], []], ink=(2, 0),
                          decks=[[self.callaghan] + [self.geese] * 5, [self.geese] * 6])
        s = self.play(s, "Shepherd's Journal")
        s = self.e.step(s, self.accept(self.actions(s)))
        self.assertEqual({a['destination'] for a in self.actions(s)}, {'top', 'discard'})
        top = self.settle(self.take(s, kind='vm_reveal_place', destination='top'))
        self.assertEqual((self.label(top.players[0].deck[0]), top.players[0].discard), ('Abigail Callaghan - Seasoned Test Pilot', []))
        gone = self.settle(self.take(s, kind='vm_reveal_place', destination='discard'))
        self.assertEqual(self.labels(gone.players[0].discard), ['Abigail Callaghan - Seasoned Test Pilot'])
        self.assertEqual(len(gone.players[0].deck), 5)

    def test_shepherds_journal_key_to_the_puzzle_returns_another_item_card_from_discard(self):
        """KEY TO THE PUZZLE: '1 ink, Banish this item - Return another item card from your discard to your
        hand.' The Journal itself, now in the discard, is not 'another' (6.1.6); characters can't be returned."""
        s = self.scenario(boards=[[self.at(self.c("Shepherd's Journal"))], []], ink=(1, 0))
        s = self.set_discard(s, 0, [self.c('Scream Canister'), self.geese])
        s = self.settle(self.take(s, kind='activate'))
        self.assertEqual(self.labels(s.players[0].hand), ['Scream Canister'])
        self.assertEqual(sorted(self.labels(s.players[0].discard)), ['Abigail & Amelia - Gossiping Geese', "Shepherd's Journal"])
        self.assertEqual((s.players[0].board, s.players[0].ready_ink), ([], 0))

    def test_shepherds_journal_key_to_the_puzzle_needs_1_ink_and_does_nothing_else_without_another_item(self):
        """1.5.3: the ink must be paid in full; with no other item card the paid ability returns nothing."""
        s = self.scenario(boards=[[self.at(self.c("Shepherd's Journal"))], []], ink=(0, 0))
        self.assertEqual(self.actions(s, 'activate'), [])
        s = self.scenario(boards=[[self.at(self.c("Shepherd's Journal"))], []], ink=(1, 0))
        s = self.settle(self.take(s, kind='activate'))
        self.assertEqual((s.players[0].hand, self.labels(s.players[0].discard)), ([], ["Shepherd's Journal"]))

# =====================================================================================================
class ShereKhanAndSid(AuditBase):

    # ---- Shere Khan - Fearsome Tiger --------------------------------------------------------------
    @property
    def tiger(self):
        return self.c('Shere Khan - Fearsome Tiger')

    def test_fearsome_tiger_on_the_hunt_banishes_chosen_opposing_damaged_character_then_may_put_1_damage(self):
        """ON THE HUNT: 'Whenever this character quests, banish chosen opposing damaged character. Then, you
        may put 1 damage counter on another chosen character.' Undamaged and Ward characters can't be chosen
        for the banish; 'another' excludes Shere Khan himself (6.1.6)."""
        s = self.scenario(boards=[[self.at(self.tiger), self.at(self.geese)],
                                  [self.at(self.abuelita, damage=1), self.at(self.callaghan), self.at(self.prince_ali, damage=1)]])
        s = self.take(s, kind='quest')
        self.assertEqual([a.get('target') for a in self.actions(s)], [self.uid(s, 1, 'Abuelita - Loving Grandmother')])
        s = self.take(s, target=self.uid(s, 1, 'Abuelita - Loving Grandmother'))
        self.assertEqual(self.labels(s.players[1].discard), ['Abuelita - Loving Grandmother'])
        s = self.take(s, kind='vm_optional', accept=True)
        callaghan = self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot')
        self.assertEqual({a['target'] for a in self.actions(s)}, {self.uid(s, 0, 'Abigail & Amelia - Gossiping Geese'), callaghan})
        s = self.settle(self.take(s, target=callaghan))
        self.assertEqual(self.board(s, 1, 'Abigail Callaghan - Seasoned Test Pilot').damage, 1)
        self.assertEqual(s.players[0].lore, 2)

    def test_fearsome_tiger_then_part_still_happens_without_a_damaged_target_and_put_ignores_resist(self):
        """6.1.2: the effect resolves as much as possible, so 'Then, you may put 1 damage counter' is offered
        with no damaged opposing character. 8.8.3: damage put on a Resist character isn't reduced."""
        s = self.scenario(boards=[[self.at(self.tiger)], [self.at(self.c('Baloo - Freight Pilot'))]])
        s = self.take(s, kind='quest')
        s = self.take(s, kind='resolve', no_target=True)
        self.assertEqual({a.get('accept') for a in self.actions(s)}, {True, False})
        s = self.settle(self.take(s, kind='vm_optional', accept=True))
        self.assertEqual(self.board(s, 1, 'Baloo - Freight Pilot').damage, 1)

    def test_fearsome_tiger_optional_damage_can_be_declined(self):
        s = self.scenario(boards=[[self.at(self.tiger), self.at(self.geese)], [self.at(self.abuelita, damage=1)]])
        s = self.settle(self.take(self.take(s, kind='quest'), kind='resolve'), pick=self.decline)
        self.assertEqual(self.labels(s.players[1].discard), ['Abuelita - Loving Grandmother'])
        self.assertEqual(self.board(s, 0, 'Abigail & Amelia - Gossiping Geese').damage, 0)

    # ---- Shere Khan - Fierce and Furious ----------------------------------------------------------
    @property
    def furious(self):
        return self.c('Shere Khan - Fierce and Furious')

    def test_fierce_and_furious_wild_rage_pays_1_ink_and_1_damage_to_ready_him_but_he_cannot_quest(self):
        """WILD RAGE: '1 ink, Deal 1 damage to this character - Ready this character. He can't quest for the
        rest of this turn.' Both costs are paid in full (4.4.3.4); he can still challenge."""
        s = self.scenario(boards=[[self.exerted(self.furious)], [self.exerted(self.geese)]], ink=(1, 0))
        s = self.settle(self.take(s, kind='activate'))
        khan = self.board(s, 0, 'Shere Khan - Fierce and Furious')
        self.assertEqual((khan.ready, khan.damage, s.players[0].ready_ink), (True, 1, 0))
        self.assertEqual(self.actions(s, 'quest'), [])
        self.assertEqual(len(self.actions(s, 'challenge')), 1)

    def test_fierce_and_furious_wild_rage_needs_the_ink_and_its_damage_cost_can_banish_him(self):
        """1.5.3: no activation without 1 ready ink. The damage cost is paid even if it is lethal; the game
        state check after resolution banishes him (1.8.1.4)."""
        s = self.scenario(boards=[[self.exerted(self.furious)], []], ink=(0, 0))
        self.assertEqual(self.actions(s, 'activate'), [])
        s = self.scenario(boards=[[self.exerted(self.furious, damage=7)], []], ink=(1, 0))
        s = self.settle(self.take(s, kind='activate'))
        self.assertEqual(self.labels(s.players[0].discard), ['Shere Khan - Fierce and Furious'])

    def test_fierce_and_furious_wild_rage_has_no_exert_cost_so_it_works_the_turn_he_is_played(self):
        """6.3.1.1: an activated ability without the exert symbol can be used the turn the character is
        played. Readying doesn't make him dry, so he still can't challenge (4.6.4.1)."""
        s = self.scenario(boards=[[{'card': self.furious, 'dry': False, 'ready': False}], [self.exerted(self.geese)]], ink=(1, 0))
        s = self.settle(self.take(s, kind='activate'))
        self.assertTrue(self.board(s, 0, 'Shere Khan - Fierce and Furious').ready)
        self.assertEqual((self.actions(s, 'quest'), self.actions(s, 'challenge')), ([], []))

    # ---- Shere Khan - Khan Industries CEO ---------------------------------------------------------
    @property
    def ceo(self):
        return self.c('Shere Khan - Khan Industries CEO')

    def test_khan_industries_ceo_new_incentive_lets_chosen_character_challenge_ready_characters(self):
        """NEW INCENTIVE: 'When you play this character, chosen character can challenge ready characters this
        turn.' Any non-opposing-Ward character can be chosen, Shere Khan included (6.1.6 only excludes with
        'another')."""
        s = self.scenario(hands=[[self.ceo], []], boards=[[self.at(self.abuelita)], [self.at(self.geese), self.at(self.prince_ali)]],
                          ink=(4, 0))
        self.assertEqual(self.actions(s, 'challenge'), [])
        s = self.play(s, 'Shere Khan - Khan Industries CEO')
        abuelita = self.uid(s, 0, 'Abuelita - Loving Grandmother')
        self.assertEqual({a['target'] for a in self.actions(s)},
                         {abuelita, self.uid(s, 0, 'Shere Khan - Khan Industries CEO'), self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese')})
        s = self.settle(self.take(s, target=abuelita))
        self.assertEqual({a['target'] for a in self.actions(s, 'challenge')},
                         {self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese'), self.uid(s, 1, 'Aladdin - Prince Ali')})
        s = self.end_turn(self.end_turn(s))
        self.assertEqual(self.actions(s, 'challenge'), [])

    def test_khan_industries_ceo_corner_the_market_gets_1_ink_drop_once_per_turn_for_other_characters(self):
        """CORNER THE MARKET: 'Once during your turn, whenever one of your other characters banishes another
        character in a challenge, get 1 ink drop.' The second banish that turn gives nothing (6.1.13.2)."""
        s = self.scenario(boards=[[self.at(self.ceo), self.at(self.abuelita), self.at(self.callaghan)],
                                  [self.exerted(self.geese), self.exerted(self.woody)]])
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, 'Abuelita - Loving Grandmother'),
                                  target=self.uid(s, 1, 'Abigail & Amelia - Gossiping Geese')))
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, 'Abigail Callaghan - Seasoned Test Pilot')))
        self.assertEqual(len(s.players[1].discard), 2)
        self.assertEqual(s.players[0].ink_drops, 1)

    def test_khan_industries_ceo_corner_the_market_ignores_his_own_banishes(self):
        """'one of your other characters': Shere Khan banishing a character himself gives no drop."""
        s = self.scenario(boards=[[self.at(self.ceo)], [self.exerted(self.geese)]])
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(self.labels(s.players[1].discard), ['Abigail & Amelia - Gossiping Geese'])
        self.assertEqual(s.players[0].ink_drops, 0)

    # ---- Shere Khan - Menacing Predator -----------------------------------------------------------
    def test_menacing_predator_gains_1_lore_whenever_one_of_your_characters_challenges_a_character(self):
        """DON'T INSULT MY INTELLIGENCE: 'Whenever one of your characters challenges another character, gain
        1 lore.' Shere Khan himself counts; challenging a location (4.6.8) or an opponent's challenge doesn't."""
        predator = self.c('Shere Khan - Menacing Predator')
        s = self.scenario(boards=[[self.at(predator), self.at(self.abuelita)], [self.exerted(self.callaghan), self.at(self.cove)]])
        callaghan, cove = self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'), self.uid(s, 1, 'Hidden Cove - Tranquil Haven')
        for source, target, lore in ((2, callaghan, 1), (1, callaghan, 1), (2, cove, 0)):
            with self.subTest(source=source, target=target):
                self.assertEqual(self.settle(self.take(s, kind='challenge', source=source, target=target)).players[0].lore, lore)
        s = self.scenario(boards=[[self.exerted(predator)], [self.at(self.geese)]], active=1)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual((s.players[0].lore, s.players[1].lore), (0, 0))

    # ---- Shere Khan - Opportunistic Tycoon --------------------------------------------------------
    def test_opportunistic_tycoon_gets_1_ink_drop_unless_the_opponent_chooses_to_discard(self):
        """ONE-SIDED DEAL: 'each opponent may choose and discard a card. For each opponent who doesn't, get 1
        ink drop.' The opponent makes the choice; an empty hand can't discard (6.1.4.1)."""
        s = self.scenario(hands=[[self.c('Shere Khan - Opportunistic Tycoon')], [self.geese, self.woody]], ink=(4, 0))
        s = self.take(self.play(s, 'Shere Khan - Opportunistic Tycoon'), kind='resolve')
        self.assertEqual(s.selection['player'], 1)
        discarded = self.settle(self.take(s, kind='vm_choice_discard', index=0))
        self.assertEqual((self.labels(discarded.players[1].discard), discarded.players[0].ink_drops),
                         (['Abigail & Amelia - Gossiping Geese'], 0))
        refused = self.settle(self.take(s, kind='vm_choice_refuse'))
        self.assertEqual((len(refused.players[1].hand), refused.players[0].ink_drops), (2, 1))
        s = self.scenario(hands=[[self.c('Shere Khan - Opportunistic Tycoon')], []], ink=(4, 0))
        self.assertEqual(self.settle(self.play(s, 'Shere Khan - Opportunistic Tycoon')).players[0].ink_drops, 1)

    # ---- Shere Khan - Ruthless Entrepreneur -------------------------------------------------------
    def test_ruthless_entrepreneur_puts_chosen_opposing_character_with_3_strength_or_less_on_deck_bottom(self):
        """QUIETLY RELEASED: 'put chosen opposing character with 3 strength or less on the bottom of their
        player's deck.' Strength 5+ and Ward characters can't be chosen."""
        s = self.scenario(hands=[[self.c('Shere Khan - Ruthless Entrepreneur')], []],
                          boards=[[], [self.at(self.abuelita), self.at(self.callaghan), self.at(self.prince_ali),
                                       self.at(self.c('Baloo - Freight Pilot'))]],
                          ink=(7, 0), decks=[[self.geese] * 6, [self.woody] * 3])
        s = self.play(s, 'Shere Khan - Ruthless Entrepreneur')
        self.assertEqual([a.get('target') for a in self.actions(s)], [self.uid(s, 1, 'Abuelita - Loving Grandmother')])
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[1].deck)[-1], 'Abuelita - Loving Grandmother')
        self.assertEqual(len(s.players[1].deck), 4)
        self.assertNotIn('Abuelita - Loving Grandmother', self.board_labels(s, 1))

    # ---- Sid Phillips - Toy Surgeon ---------------------------------------------------------------
    @property
    def sid(self):
        return self.c('Sid Phillips - Toy Surgeon')

    def test_sid_phillips_playtimes_over_banish_yours_then_each_opponent_chooses_and_banishes_theirs(self):
        """PLAYTIME'S OVER: 'you may banish another chosen character of yours. If you do, each opponent
        chooses and banishes one of their characters.' The opponent chooses (their Ward character too).
        DOUBLE PRIZES!: 'During your turn, whenever a Toy character is banished, gain 2 lore' - both Toys."""
        s = self.scenario(hands=[[self.sid], []], boards=[[self.at(self.woody), self.at(self.geese)],
                                                          [self.at(self.buzz), self.at(self.callaghan), self.at(self.prince_ali)]],
                          ink=(6, 0))
        s = self.play(s, 'Sid Phillips - Toy Surgeon')
        self.assertNotIn(self.uid(s, 0, 'Sid Phillips - Toy Surgeon'), {a.get('target') for a in self.actions(s)})
        s = self.take(s, kind='resolve', target=self.uid(s, 0, 'Woody - Waiting for a Friend'))
        self.assertEqual(s.selection['player'], 1)
        self.assertEqual({a['target'] for a in self.actions(s)},
                         {self.uid(s, 1, 'Buzz Lightyear - Space Ranger'), self.uid(s, 1, 'Abigail Callaghan - Seasoned Test Pilot'),
                          self.uid(s, 1, 'Aladdin - Prince Ali')})
        s = self.settle(self.take(s, kind='vm_choose', target=self.uid(s, 1, 'Buzz Lightyear - Space Ranger')))
        self.assertEqual((self.labels(s.players[0].discard), self.labels(s.players[1].discard)),
                         (['Woody - Waiting for a Friend'], ['Buzz Lightyear - Space Ranger']))
        self.assertEqual(s.players[0].lore, 4)

    def test_sid_phillips_playtimes_over_declined_or_without_another_character_does_nothing(self):
        """6.1.4 and 6.1.5.1: no banish of yours means the opponent banishes nothing."""
        s = self.scenario(hands=[[self.sid], []], boards=[[self.at(self.woody)], [self.at(self.buzz)]], ink=(6, 0))
        s = self.settle(self.play(s, 'Sid Phillips - Toy Surgeon'), pick=self.decline)
        self.assertEqual((s.players[0].discard, s.players[1].discard, s.players[0].lore), ([], [], 0))
        s = self.scenario(hands=[[self.sid], []], boards=[[], [self.at(self.buzz)]], ink=(6, 0))
        s = self.settle(self.play(s, 'Sid Phillips - Toy Surgeon'))
        self.assertEqual((self.board_labels(s, 1), s.players[0].lore), (['Buzz Lightyear - Space Ranger'], 0))

    def test_sid_phillips_double_prizes_does_not_trigger_on_the_opponents_turn(self):
        """'During your turn' (6.1.13.1): my Toy banished in the opponent's challenge gives no lore."""
        s = self.scenario(boards=[[self.at(self.sid), self.exerted(self.woody)], [self.at(self.callaghan)]], active=1)
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual(self.labels(s.players[0].discard), ['Woody - Waiting for a Friend'])
        self.assertEqual(s.players[0].lore, 0)


# =====================================================================================================
class MutualBanishAndCrossCardTriggers(AuditBase):
    """Cases where the Rust engine is known to differ (RULES-CHECK B17); Python follows the rules."""

    def test_scar_created_by_the_vine_victors_reward_still_gains_lore_when_scar_is_banished_too(self):
        """1.8.1.4: a character banished by challenge damage 'is considered banished by that character';
        7.4.3: cards leaving play together see each other. Scar (5/4) and Card Soldiers (5/5) banish each
        other on my turn: VICTOR'S REWARD gives 1 lore, and FILL THE RANKS (opponent's turn only) draws nothing."""
        s = self.scenario(boards=[[self.at(self.c('Scar - Created by the Vine'))],
                                  [self.exerted(self.c('Card Soldiers - Full Deck'))]])
        s = self.settle(self.take(s, kind='challenge'))
        self.assertEqual((self.board_labels(s, 0), self.board_labels(s, 1)), ([], []))
        self.assertEqual((s.players[0].lore, len(s.players[0].hand)), (1, 0))

    def test_khan_industries_ceo_corner_the_market_still_gives_the_drop_when_the_attacker_is_banished_too(self):
        """Same rules (1.8.1.4, 7.4.3) for CORNER THE MARKET: Abuelita (3/3) and the opposing Abuelita banish
        each other on my turn, and I get 1 ink drop."""
        s = self.scenario(boards=[[self.at(self.c('Shere Khan - Khan Industries CEO')), self.at(self.abuelita)],
                                  [self.exerted(self.abuelita)]])
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, 'Abuelita - Loving Grandmother')))
        self.assertEqual(self.board_labels(s, 0), ['Shere Khan - Khan Industries CEO'])
        self.assertEqual(self.board_labels(s, 1), [])
        self.assertEqual(s.players[0].ink_drops, 1)

    def test_scar_eerily_prepared_triggers_when_spreading_joy_puts_a_card_under_him(self):
        """'Whenever you put a card under this character' is not limited to Boost: Reformed Ebenezer's
        SPREADING JOY puts one under him, so chosen opposing character gets -5 strength."""
        s = self.scenario(hands=[[self.c('Scrooge McDuck - Reformed Ebenezer')], []],
                          boards=[[self.at(self.c('Scar - Eerily Prepared'))], [self.at(self.callaghan)]], ink=(6, 0))
        s = self.settle(self.play(s, 'Scrooge McDuck - Reformed Ebenezer'), pick=self.accept)
        self.assertEqual(len(self.board(s, 0, 'Scar - Eerily Prepared').under), 1)
        self.assertEqual(self.stat(s, 1, 'Abigail Callaghan - Seasoned Test Pilot', 'strength'), 2)


if __name__ == '__main__':
    unittest.main()
