"""Card-by-card rules audit, batch 35 (Yama - Notorious Criminal .. Zootopia - Tundratown).

Each test drives the lab's Python engine through Engine.scenario and checks one printed
ability against the official rules (references/rules-2026-10.txt). Only behaviour that follows the
printed text and the rules is pinned. Findings about the Rust engine are in data/audit-notes/35.json.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_35

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import json
import unittest

from audit_tests import BATCHES, LAB
from engine import Engine
from rules_catalog import load_catalog

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
RUST_EXPORT = LAB / 'engine-rs/data/executable.min.json'
BATCH = BATCHES / '35.txt'
_ENGINE = None

# Fixture cards (vanilla unless noted).
GEESE = 'Abigail & Amelia - Gossiping Geese'         # 2-cost 2/2, lore 2
ABUELITA = 'Abuelita - Loving Grandmother'           # 3-cost 3/3, lore 2
CALLAGHAN = 'Abigail Callaghan - Seasoned Test Pilot'  # 5-cost 7/6, lore 1
PRINCE_ALI = 'Aladdin - Prince Ali'                  # Ward, 2/2
WOODY = 'Woody - Waiting for a Friend'               # 1-cost 2/2 Toy
BUZZ = 'Buzz Lightyear - Space Ranger'               # 2-cost 3/3 Toy
REX = 'Rex - Protective Dinosaur'                    # 2-cost Toy character
COVE = 'Hidden Cove - Tranquil Haven'                # location, move cost 1
CAMPSITE = 'Hundred Acre Wood - Hunny Campsite'      # location: "Characters get +1 willpower while here."
SMASH = 'Smash'                                      # action: "Deal 3 damage to chosen character."

YAMA = 'Yama - Notorious Criminal'
YAO = 'Yao - Snow Warrior'
SMOLDER = 'You Broke My Smolder'
FLY = 'You Can Fly!'
PUNCH = "You've Got Some Punch"
FRIEND = "You've Got a Friend in Me"
YZMA = 'Yzma - Choosy Customer'
ZEUS_GOD = 'Zeus - Defiant God'
ZEUS_SPARK = 'Zeus - Missing His Spark'
BIG_ZIPPER = 'Zipper - Big Helper'
TINY_ZIPPER = 'Zipper - Tiny Helper'
POLICE_HQ = 'Zootopia - Police Headquarters'
TUNDRATOWN = 'Zootopia - Tundratown'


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

    def at(self, label, location_uid=None, **extra):
        """A dry board spec (dict specs default to drying in Engine.scenario)."""
        spec = {'card': self.c(label), 'dry': True, **extra}
        if location_uid is not None:
            spec['location'] = location_uid
        return spec

    def exerted(self, label, **extra):
        return self.at(label, ready=False, **extra)

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0), active=0):
        hands = [[self.c(x) for x in h] for h in (hands or [[], []])]
        boards = [[self.at(x) if isinstance(x, str) else x for x in b] for b in (boards or [[], []])]
        if decks is None:
            decks = [[GEESE] * 6, [GEESE] * 6]
        decks = [[self.c(x) for x in d] for d in decks]
        s = self.e.scenario(hands=hands, boards=boards, decks=decks, ink=ink, lore=lore)
        s.active = active
        return s

    # ---- driving --------------------------------------------------------------------------
    def actions(self, s, kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind'] == kind]

    def take(self, s, **fields):
        matches = [a for a in self.actions(s) if all(a.get(k) == v for k, v in fields.items())]
        self.assertTrue(matches, f'no legal action matches {fields}; legal: {self.actions(s)}')
        return self.e.step(s, matches[0])

    def play(self, s, label):
        matches = [a for a in self.actions(s, 'play') if self.label(s.players[s.active].hand[a['index']]) == label]
        self.assertTrue(matches, f'{label} is not playable; legal: {self.actions(s)}')
        return self.e.step(s, matches[0])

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

    # ---- reading --------------------------------------------------------------------------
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

    def hand(self, s, seat=0):
        return self.labels(s.players[seat].hand)


# =====================================================================================================
class BatchCardData(AuditBase):
    """Step 1: printed card data (cards.json) against the Python catalog and the Rust export."""

    def batch(self):
        return [line.strip() for line in BATCH.read_text().splitlines() if line.strip()]

    def test_printed_cost_ink_type_stats_classifications_keywords_match_both_engines(self):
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
                self.assertEqual(c['song'], 'Song' in p['subtypes'])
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

    def test_vanilla_cards_have_no_program(self):
        """Vanilla: Yax - Concert Goer, Young MacGuffin - Soft-Spoken Son, Young Macintosh - Proud Son,
        Zipper - Tiny Helper, Zootopia - Tundratown."""
        for label in ('Yax - Concert Goer', 'Young MacGuffin - Soft-Spoken Son', 'Young Macintosh - Proud Son',
                      TINY_ZIPPER, TUNDRATOWN):
            with self.subTest(card=label):
                card = self.e.cards[self.c(label)]
                self.assertEqual((card['effects'], card['statics'], card['keywords']), ([], [], {}))

    def test_keyword_numbers(self):
        """Boost 2 (Zeus - Missing His Spark) and Shift 2 onto a Zipper (Zipper - Big Helper); no other
        card in the batch has a keyword."""
        self.assertEqual(self.e.cards[self.c(ZEUS_SPARK)]['keywords'], {'Boost': 2})
        self.assertEqual(self.e.cards[self.c(BIG_ZIPPER)]['keywords'], {'Shift': 2})
        self.assertEqual(self.e.cards[self.c(BIG_ZIPPER)]['shift_names'], ['Zipper'])


# =====================================================================================================
class YamaNotoriousCriminal(AuditBase):
    """KEEP 'EM COMING 6 ink - Whenever one of your characters challenges another character this turn,
    get 1 ink drop."""

    def activate(self, s):
        s = self.take(s, kind='activate', source=self.uid(s, 0, YAMA))
        return self.settle(s)

    def test_yama_keep_em_coming_gives_1_ink_drop_whenever_one_of_your_characters_challenges(self):
        """6.2.7.1 floating triggered ability; Yama himself counts as 'one of your characters'."""
        s = self.scenario(boards=[[YAMA, ABUELITA], [self.exerted(GEESE), self.exerted(ABUELITA)]], ink=(6, 0))
        s = self.activate(s)
        self.assertEqual((s.players[0].ready_ink, s.players[0].ink_drops), (0, 0))
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, ABUELITA), target=self.uid(s, 1, GEESE)))
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, YAMA), target=self.uid(s, 1, ABUELITA)))
        self.assertEqual(s.players[0].ink_drops, 2)

    def test_yama_keep_em_coming_cannot_be_activated_unless_6_ink_is_paid_in_full(self):
        """1.5.3 / 4.4: the 6 ink cost must be paid in full; 1.13.1.2: ink drops pay toward it."""
        s = self.scenario(boards=[[YAMA], []], ink=(5, 0))
        self.assertEqual(self.actions(s, 'activate'), [])
        s.players[0].ink_drops = 1
        self.assertEqual(self.actions(s, 'activate'), [{'kind': 'activate', 'source': self.uid(s, 0, YAMA), 'effect': 0, 'drops': 1}])
        s = self.scenario(boards=[[YAMA], []], ink=(4, 0))
        s.players[0].ink_drops = 1
        self.assertEqual(self.actions(s, 'activate'), [])

    def test_yama_keep_em_coming_has_no_exert_cost_so_works_while_yama_is_drying_or_exerted(self):
        """6.3.1.1: an activated ability without an exert cost can be used the turn the character is played;
        5.1.1.2: an exerted card's abilities without exert in the cost can be used."""
        s = self.scenario(boards=[[self.at(YAMA, dry=False, ready=False)], []], ink=(6, 0))
        self.assertEqual(len(self.actions(s, 'activate')), 1)

    def test_yama_keep_em_coming_ignores_a_challenge_of_a_location(self):
        """'challenges another character': challenging a location gets no ink drop."""
        s = self.scenario(boards=[[YAMA, ABUELITA], [COVE]], ink=(6, 0))
        s = self.activate(s)
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, ABUELITA), target=self.uid(s, 1, COVE)))
        self.assertEqual(self.board(s, 1, COVE).damage, 3)
        self.assertEqual(s.players[0].ink_drops, 0)

    def test_yama_keep_em_coming_each_activation_makes_its_own_floating_trigger(self):
        """No exert cost and no 'once': paid twice (12 ink), two floating abilities trigger on one challenge."""
        s = self.scenario(boards=[[YAMA, ABUELITA], [self.exerted(GEESE)]], ink=(12, 0))
        s = self.activate(self.activate(s))
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, ABUELITA)))
        self.assertEqual(s.players[0].ink_drops, 2)

    def test_yama_keep_em_coming_outlives_yama_and_ends_with_the_turn(self):
        """6.2.7.1: the floating ability exists outside the bag for its duration, even after Yama is banished,
        and ceases at the end of the turn. Ink drops stay in the inkwell (1.13.1.2)."""
        s = self.scenario(boards=[[YAMA, ABUELITA], [self.exerted(CALLAGHAN), self.exerted(GEESE)]], ink=(6, 0))
        s = self.activate(s)
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, YAMA), target=self.uid(s, 1, CALLAGHAN)))
        self.assertNotIn(YAMA, self.board_labels(s, 0))
        self.assertEqual(s.players[0].ink_drops, 1)
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, ABUELITA), target=self.uid(s, 1, GEESE)))
        self.assertEqual(s.players[0].ink_drops, 2)
        s = self.end_turn(s)
        self.assertEqual((s.floating, s.players[0].ink_drops), ([], 2))


# =====================================================================================================
class YaoSnowWarrior(AuditBase):

    def test_yao_snow_warrior_has_resist_2_only_during_opponents_turns(self):
        """OOH, I'M SCARED: 'During opponents' turns, this character gains Resist +2.' (6.1.13.1, 8.8.1)"""
        # Own turn: no Resist; challenging a 3-strength character banishes Yao (3 willpower).
        s = self.scenario(boards=[[YAO], [self.exerted(ABUELITA)]])
        self.assertEqual(self.kw(s, 0, YAO), {})
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, YAO)))
        self.assertIn(YAO, self.labels(s.players[0].discard))
        # Opponent's turn: the same 3 damage is reduced to 1.
        s = self.scenario(boards=[[self.exerted(YAO)], [ABUELITA]], active=1)
        self.assertEqual(self.kw(s, 0, YAO), {'Resist': 2})
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 1, ABUELITA)))
        self.assertEqual(self.board(s, 0, YAO).damage, 1)

    def test_yao_snow_warrior_resist_reduces_damage_from_an_opponents_action(self):
        """Resist reduces any damage dealt to him (8.8.1, 1.9.4): Smash's 3 becomes 1 on the opponent's turn."""
        s = self.scenario(hands=[[], [SMASH]], boards=[[YAO], []], ink=(0, 3), active=1)
        s = self.play(s, SMASH)
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, YAO)))
        self.assertEqual(self.board(s, 0, YAO).damage, 1)


# =====================================================================================================
class YouActionsAndSongs(AuditBase):

    # ---- You Broke My Smolder ---------------------------------------------------------------------
    def test_you_broke_my_smolder_discards_your_hand_then_draws_2(self):
        """'Discard your hand. Draw 2 cards.' Sentences resolve in order (6.1.2)."""
        s = self.scenario(hands=[[SMOLDER, WOODY, BUZZ, ABUELITA], [GEESE]], decks=[[REX, GEESE, ABUELITA], [GEESE] * 3],
                          ink=(1, 0))
        s = self.settle(self.play(s, SMOLDER))
        self.assertEqual(self.hand(s), [REX, GEESE])
        self.assertEqual(sorted(self.labels(s.players[0].discard)), sorted([WOODY, BUZZ, ABUELITA, SMOLDER]))
        self.assertEqual(self.hand(s, 1), [GEESE])

    def test_you_broke_my_smolder_with_an_empty_hand_still_draws_2(self):
        """The two sentences are separate effects (6.1.2): nothing to discard, still draw 2."""
        s = self.scenario(hands=[[SMOLDER], []], decks=[[REX, GEESE, ABUELITA], [GEESE] * 3], ink=(1, 0))
        s = self.settle(self.play(s, SMOLDER))
        self.assertEqual((self.hand(s), self.labels(s.players[0].discard)), ([REX, GEESE], [SMOLDER]))

    # ---- You Can Fly! -----------------------------------------------------------------------------
    def test_you_can_fly_gives_chosen_character_evasive_until_the_start_of_your_next_turn(self):
        """'Chosen character gains Evasive until the start of your next turn.' Any character can be chosen
        except an opposing Ward character (8.15.1); the keyword lasts through the opponent's turn (6.1.13.3)."""
        s = self.scenario(hands=[[FLY], []], boards=[[self.exerted(ABUELITA)], [GEESE, PRINCE_ALI]], ink=(2, 0))
        s = self.play(s, FLY)
        self.assertEqual({a['target'] for a in self.actions(s)}, {self.uid(s, 0, ABUELITA), self.uid(s, 1, GEESE)})
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 1, GEESE)))
        self.assertEqual(self.kw(s, 1, GEESE), {'Evasive': 1})
        s = self.end_turn(s)
        self.assertEqual((s.active, self.kw(s, 1, GEESE)), (1, {'Evasive': 1}))
        s = self.end_turn(s)
        self.assertEqual((s.active, self.kw(s, 1, GEESE)), (0, {}))

    def test_you_can_fly_with_no_character_to_choose_resolves_with_no_effect(self):
        """6.1.2 / 6.7.2.3: the action can be played and does as much as it can."""
        s = self.scenario(hands=[[FLY], []], boards=[[], [PRINCE_ALI]], ink=(2, 0))
        s = self.settle(self.play(s, FLY))
        self.assertEqual((self.labels(s.players[0].discard), self.kw(s, 1, PRINCE_ALI)), ([FLY], {'Ward': 1}))

    def test_you_can_fly_is_sung_by_a_character_with_cost_2_or_more(self):
        """5.4.4.2: exert a character with ink cost 2 or greater to sing a cost-2 song."""
        s = self.scenario(hands=[[FLY], []], boards=[[WOODY, BUZZ], []])
        self.assertEqual([a['source'] for a in self.actions(s, 'sing')], [self.uid(s, 0, BUZZ)])

    # ---- You've Got Some Punch --------------------------------------------------------------------
    def test_youve_got_some_punch_gives_rush_and_challenger_2_this_turn(self):
        """'Chosen character gains Rush and Challenger +2 this turn.' A character played this turn can then
        challenge (8.9.1) and deals 3 + 2 = 5 damage while challenging (8.5.1); both end with the turn."""
        s = self.scenario(hands=[[ABUELITA, PUNCH], []], boards=[[], [self.exerted(CALLAGHAN)]], ink=(5, 0))
        s = self.settle(self.play(s, ABUELITA))
        self.assertEqual(self.actions(s, 'challenge'), [])
        s = self.play(s, PUNCH)
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, ABUELITA)))
        self.assertEqual(self.kw(s, 0, ABUELITA), {'Rush': 1, 'Challenger': 2})
        self.assertEqual(self.stat(s, 0, ABUELITA, 'strength'), 3)
        end = self.end_turn(s)
        self.assertEqual(self.kw(end, 0, ABUELITA), {})
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, ABUELITA)))
        self.assertEqual(self.board(s, 1, CALLAGHAN).damage, 5)

    def test_youve_got_some_punch_is_sung_by_a_character_with_cost_2_or_more(self):
        """5.4.4.2: a cost-2 song; singing it exerts the singer instead of paying ink."""
        s = self.scenario(hands=[[PUNCH], []], boards=[[WOODY, BUZZ], []])
        self.assertEqual([a['source'] for a in self.actions(s, 'sing')], [self.uid(s, 0, BUZZ)])
        s = self.take(s, kind='sing', source=self.uid(s, 0, BUZZ))
        s = self.settle(self.take(s, kind='resolve_action', target=self.uid(s, 0, WOODY)))
        self.assertFalse(self.board(s, 0, BUZZ).ready)
        self.assertEqual(self.kw(s, 0, WOODY), {'Rush': 1, 'Challenger': 2})

    # ---- You've Got a Friend in Me ----------------------------------------------------------------
    def friend(self, deck, ink=3):
        s = self.scenario(hands=[[FRIEND], []], decks=[deck, [GEESE] * 3], ink=(ink, 0))
        return self.take(self.play(s, FRIEND), kind='resolve_action')

    def test_youve_got_a_friend_in_me_reveals_up_to_2_toy_characters_from_the_top_4_into_hand(self):
        """'Look at the top 4 cards of your deck. You may reveal up to 2 Toy character cards and put them
        into your hand. Put the rest on the bottom of your deck in any order.' (6.1.14, 6.1.3)"""
        s = self.friend([WOODY, GEESE, BUZZ, REX, ABUELITA, GEESE])
        self.assertEqual({a.get('index') for a in self.actions(s, 'vm_look_take')}, {0, 2, 3})  # the three Toys
        s = self.take(s, kind='vm_look_take', index=0)
        s = self.take(s, kind='vm_look_take', index=1)  # Buzz, now second of the three left
        self.assertEqual(self.actions(s, 'vm_look_take'), [])  # 'up to 2'
        s = self.settle(s)
        self.assertEqual(self.hand(s), [WOODY, BUZZ])
        self.assertEqual(self.labels(s.players[0].deck), [ABUELITA, GEESE, GEESE, REX])
        revealed = [ev['card'] for ev in s.public_events if ev.get('event') == 'reveal']
        self.assertEqual(self.labels(revealed), [WOODY, BUZZ])

    def test_youve_got_a_friend_in_me_may_take_none_and_orders_the_rest_on_the_bottom(self):
        """'You may' (6.1.4) and 'in any order': the player puts the 4 cards on the bottom in the order chosen."""
        s = self.friend([WOODY, GEESE, BUZZ, REX, ABUELITA, GEESE])
        s = self.take(s, kind='vm_look_finish')
        for index in (3, 2, 1, 0):  # Rex, Buzz, Geese, Woody
            s = self.take(s, kind='vm_look_order', index=min(index, len(self.actions(s)) - 1))
        s = self.settle(s)
        self.assertEqual(self.hand(s), [])
        self.assertEqual(self.labels(s.players[0].deck), [ABUELITA, GEESE, REX, BUZZ, GEESE, WOODY])

    def test_youve_got_a_friend_in_me_looks_at_fewer_cards_when_the_deck_is_short(self):
        """Do as much as possible (6.7.2.3): with 2 cards left, look at those 2."""
        s = self.friend([WOODY, GEESE])
        self.assertEqual(self.actions(s), [{'kind': 'vm_look_take', 'index': 0}, {'kind': 'vm_look_finish'}])
        s = self.settle(s)
        self.assertEqual((self.hand(s), self.labels(s.players[0].deck)), ([WOODY], [GEESE]))

    def test_youve_got_a_friend_in_me_is_sung_by_a_character_with_cost_3_or_more(self):
        """5.4.4.2: a cost-3 song needs a singer with ink cost 3 or greater."""
        s = self.scenario(hands=[[FRIEND], []], boards=[[ABUELITA, BUZZ], []])
        self.assertEqual([a['source'] for a in self.actions(s, 'sing')], [self.uid(s, 0, ABUELITA)])


# =====================================================================================================
class YzmaAndZeus(AuditBase):

    def test_yzma_choosy_customer_get_this_right_each_opponent_loses_1_lore_but_not_below_0(self):
        """GET THIS RIGHT: 'When you play this character, each opponent loses 1 lore.' 1.11.1: a player can't
        have less than 0 lore."""
        for before, after in ((3, 2), (1, 0), (0, 0)):
            with self.subTest(opponent_lore=before):
                s = self.scenario(hands=[[YZMA], []], ink=(4, 0), lore=(2, before))
                s = self.settle(self.play(s, YZMA))
                self.assertEqual((s.players[0].lore, s.players[1].lore), (2, after))

    def test_zeus_defiant_god_immortal_wound_enters_play_with_4_damage(self):
        """IMMORTAL WOUND: 'This character enters play with 4 damage.' 6.7.9: applied as he is played; with
        5 willpower he stays in play, damaged."""
        s = self.scenario(hands=[[ZEUS_GOD], []], ink=(5, 0))
        s = self.settle(self.play(s, ZEUS_GOD))
        zeus = self.board(s, 0, ZEUS_GOD)
        self.assertEqual((zeus.damage, self.stat(s, 0, ZEUS_GOD, 'willpower'), zeus.ready), (4, 5, True))

    def test_zeus_missing_his_spark_gets_plus_2_strength_and_willpower_while_a_card_is_under_him(self):
        """I NEED MORE THUNDERBOLTS!: 'While there's a card under this character, he gets +2 strength and +2
        willpower.' (6.1.13.5) Boost 2 puts the card under him (8.4.1); 4/5 survives 3 damage."""
        s = self.scenario(boards=[[ZEUS_SPARK], [self.exerted(ABUELITA)]], ink=(2, 0))
        self.assertEqual((self.stat(s, 0, ZEUS_SPARK, 'strength'), self.stat(s, 0, ZEUS_SPARK, 'willpower')), (2, 3))
        s = self.settle(self.take(s, kind='boost', source=self.uid(s, 0, ZEUS_SPARK)))
        self.assertEqual(len(self.board(s, 0, ZEUS_SPARK).under), 1)
        self.assertEqual((self.stat(s, 0, ZEUS_SPARK, 'strength'), self.stat(s, 0, ZEUS_SPARK, 'willpower')), (4, 5))
        s = self.settle(self.take(s, kind='challenge', source=self.uid(s, 0, ZEUS_SPARK)))
        self.assertEqual(self.board(s, 0, ZEUS_SPARK).damage, 3)
        self.assertIn(ABUELITA, self.labels(s.players[1].discard))

    def test_zeus_missing_his_spark_bonus_is_his_own_and_needs_2_ink_to_boost(self):
        """'this character' / 'he': another Zeus with a card under doesn't help him; Boost 2 needs 2 ink (1.5.3)."""
        s = self.scenario(boards=[[ZEUS_SPARK], [self.at(ZEUS_SPARK, under=[{'card': self.c(GEESE), 'faceup': False}])]],
                          ink=(1, 0))
        self.assertEqual((self.stat(s, 0, ZEUS_SPARK, 'strength'), self.stat(s, 1, ZEUS_SPARK, 'strength')), (2, 4))
        self.assertEqual(self.actions(s, 'boost'), [])


# =====================================================================================================
class ZipperBigHelper(AuditBase):

    def quest(self, s):
        return self.take(s, kind='quest', source=self.uid(s, 0, BIG_ZIPPER))

    def test_zipper_big_helper_shifts_onto_a_character_named_zipper_for_2_ink(self):
        """Shift 2 (8.10.1): played on top of Zipper - Tiny Helper for 2 ink; not onto another name."""
        s = self.scenario(hands=[[BIG_ZIPPER], []], boards=[[TINY_ZIPPER, ABUELITA], []], ink=(2, 0))
        self.assertEqual([a['source'] for a in self.actions(s, 'shift')], [self.uid(s, 0, TINY_ZIPPER)])
        s = self.settle(self.take(s, kind='shift'))
        self.assertEqual(self.board_labels(s, 0), [BIG_ZIPPER, ABUELITA])
        self.assertEqual((s.players[0].ready_ink, len(self.board(s, 0, BIG_ZIPPER).under)), (0, 1))

    def test_zipper_big_helper_buzzing_enthusiasm_adds_his_willpower_to_another_chosen_characters_strength(self):
        """'Whenever this character quests, you may add his willpower to another chosen character's strength
        this turn.' Not Zipper himself ('another', 6.1.6), not an opposing Ward character (8.15.1); +6 ends
        with the turn (6.1.13.4)."""
        s = self.scenario(boards=[[BIG_ZIPPER, ABUELITA], [GEESE, PRINCE_ALI]])
        s = self.quest(s)
        self.assertEqual({a.get('target') for a in self.actions(s) if not a.get('skip')},
                         {self.uid(s, 0, ABUELITA), self.uid(s, 1, GEESE)})
        s = self.settle(self.take(s, kind='resolve', target=self.uid(s, 0, ABUELITA)))
        self.assertEqual((self.stat(s, 0, ABUELITA, 'strength'), s.players[0].lore), (9, 2))
        s = self.end_turn(s)
        self.assertEqual(self.stat(s, 0, ABUELITA, 'strength'), 3)

    def test_zipper_big_helper_buzzing_enthusiasm_can_pump_an_opposing_character(self):
        """'another chosen character' has no side limit."""
        s = self.scenario(boards=[[BIG_ZIPPER], [GEESE]])
        s = self.settle(self.take(self.quest(s), kind='resolve', target=self.uid(s, 1, GEESE)))
        self.assertEqual(self.stat(s, 1, GEESE, 'strength'), 8)

    def test_zipper_big_helper_buzzing_enthusiasm_uses_his_current_willpower(self):
        """'his willpower' is his characteristic value with modifiers (6.7.7): at Hundred Acre Wood - Hunny
        Campsite ('Characters get +1 willpower while here') he has 7, so the chosen character gets +7.
        (Rust adds 6 here: corpus-1 c00278.)"""
        s = self.scenario(boards=[[self.at(CAMPSITE), self.at(BIG_ZIPPER, location_uid=1), ABUELITA], []])
        self.assertEqual(self.stat(s, 0, BIG_ZIPPER, 'willpower'), 7)
        s = self.settle(self.take(self.quest(s), kind='resolve', target=self.uid(s, 0, ABUELITA)))
        self.assertEqual(self.stat(s, 0, ABUELITA, 'strength'), 10)

    def test_zipper_big_helper_buzzing_enthusiasm_may_be_declined(self):
        """6.1.4: declined, nothing changes; the quest's lore is unaffected."""
        s = self.scenario(boards=[[BIG_ZIPPER, ABUELITA], []])
        s = self.settle(self.take(self.quest(s), kind='resolve', skip=True))
        self.assertEqual((self.stat(s, 0, ABUELITA, 'strength'), s.players[0].lore), (3, 2))


# =====================================================================================================
class ZootopiaPoliceHeadquarters(AuditBase):
    """NEW INFORMATION: 'Once during your turn, whenever you move a character here, you may draw a card,
    then choose and discard a card.'"""

    def move(self, s, character, location_uid=None):
        fields = {'kind': 'move', 'source': self.uid(s, 0, character)}
        if location_uid is not None:
            fields['target'] = location_uid
        return self.take(s, **fields)

    def accept(self, s):
        return self.take(s, kind='resolve', target=None)

    def setup(self, boards=None, ink=2):
        return self.scenario(hands=[[CALLAGHAN], []], boards=boards or [[POLICE_HQ, ABUELITA, WOODY], []],
                             ink=(ink, 0), decks=[[BUZZ, GEESE, REX, GEESE], [GEESE] * 4])

    def test_zootopia_police_headquarters_draws_then_you_choose_and_discard(self):
        s = self.setup()
        s = self.accept(self.move(s, ABUELITA))
        self.assertEqual(self.hand(s), [CALLAGHAN, BUZZ])
        self.assertEqual({tuple(a['indices']) for a in self.actions(s)}, {(0,), (1,)})  # the player chooses
        s = self.take(s, kind='discard_choice', indices=[0])
        self.assertEqual((self.hand(s), self.labels(s.players[0].discard)), ([BUZZ], [CALLAGHAN]))

    def test_zootopia_police_headquarters_second_move_after_it_fully_resolved_does_nothing(self):
        """6.1.13.2: once it has fully resolved this turn, it resolves with no effect."""
        s = self.setup()
        s = self.settle(self.accept(self.move(s, ABUELITA)))
        s = self.settle(self.move(s, WOODY))
        self.assertEqual((len(s.players[0].hand), len(s.players[0].deck)), (1, 3))

    def test_zootopia_police_headquarters_declined_discards_nothing_and_leaves_the_once_unused(self):
        """6.1.4: a declined 'may' performs no part of the sentence (no draw, no discard); 6.1.1 / 6.1.13.2:
        it did not fully resolve, so a second move this turn can still draw and discard."""
        s = self.setup()
        s = self.take(self.move(s, ABUELITA), kind='resolve', skip=True)
        self.assertEqual((self.hand(s), s.players[0].discard, len(s.players[0].deck)), ([CALLAGHAN], [], 4))
        s = self.settle(self.accept(self.move(s, WOODY)))
        self.assertEqual((len(s.players[0].hand), len(s.players[0].discard), len(s.players[0].deck)), (1, 1, 3))

    def test_zootopia_police_headquarters_with_an_empty_deck_still_discards_and_keeps_the_once(self):
        """6.7.2.3: do as much as possible, so the discard still happens; 6.1.1: the draw didn't happen, so the
        ability isn't fully resolved and its once (6.1.13.2) is still available."""
        s = self.scenario(hands=[[CALLAGHAN], []], boards=[[POLICE_HQ, ABUELITA, WOODY], []], ink=(2, 0),
                          decks=[[], [GEESE] * 4])
        s = self.accept(self.move(s, ABUELITA))
        self.assertEqual(self.actions(s), [{'kind': 'discard_choice', 'indices': [0]}])
        s = self.settle(s)
        self.assertEqual((self.hand(s), self.labels(s.players[0].discard)), ([], [CALLAGHAN]))
        s = self.move(s, WOODY)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'target': None},
                                           {'kind': 'resolve', 'index': 0, 'skip': True}])

    def test_zootopia_police_headquarters_works_again_on_your_next_turn(self):
        """'Once during your turn': the period is the turn (6.1.13.2)."""
        s = self.setup(ink=1)
        s = self.settle(self.accept(self.move(s, ABUELITA)))
        s = self.end_turn(self.end_turn(s))
        hand, deck = len(s.players[0].hand), len(s.players[0].deck)
        s = self.accept(self.move(s, WOODY))
        self.assertEqual((len(s.players[0].hand), len(s.players[0].deck)), (hand + 1, deck - 1))

    def test_zootopia_police_headquarters_only_for_moves_here_and_each_copy_checks_its_own_once(self):
        """'here': a move to Zootopia - Tundratown doesn't trigger it; 6.1.13.2: two copies each check
        independently."""
        s = self.setup(boards=[[POLICE_HQ, TUNDRATOWN, ABUELITA], []], ink=1)
        s = self.move(s, ABUELITA, self.uid(s, 0, TUNDRATOWN))
        self.assertEqual(s.bag, [])
        s = self.setup(boards=[[POLICE_HQ, POLICE_HQ, ABUELITA, WOODY], []])
        first, second = [b.uid for b in s.players[0].board if self.label(b.card) == POLICE_HQ]
        s = self.settle(self.accept(self.move(s, ABUELITA, first)))
        s = self.settle(self.accept(self.move(s, WOODY, second)))
        self.assertEqual((len(s.players[0].discard), len(s.players[0].deck)), (2, 2))


if __name__ == '__main__':
    unittest.main()
