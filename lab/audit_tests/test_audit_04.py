"""Card-by-card rules audit, batch 04 (Buzz Lightyear - Grounded .. Chief Powhatan - Protective Leader).

Each test names the card and the official rule it pins (references/rules-2026-10.txt).
Run from the lab root:
    python3 -B -m unittest audit_tests.test_audit_04
Only behaviour that follows the printed text and the rules is pinned here.

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest

from audit_tests import LAB
from engine import Engine, IllegalAction
from rules_catalog import load_catalog

_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(load_catalog(LAB / 'output/core/executable-graph.jsonld'))
        _ENGINE.ids = {d['label']: cid for cid, d in _ENGINE.cards.items()}
    return _ENGINE


def cid(label):
    return engine().ids[label]


def board(label, **kw):
    return {'card': cid(label), 'dry': True, **kw}


def kinds(actions):
    return [a['kind'] for a in actions]


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = engine()

    # -- small drivers ---------------------------------------------------
    def scen(self, hands=None, boards=None, decks=None, discards=None, ink=(0, 0), lore=(0, 0)):
        """Engine.scenario by card label; discards are dealt from the deck so card counts stay valid."""
        def spec(x):
            if isinstance(x, str):
                return board(x)
            return {'dry': True, **x, 'card': cid(x['card'])}
        hands = [[cid(x) for x in h] for h in (hands or [[], []])]
        decks = [[cid(x) for x in d] for d in (decks or [[], []])]
        discards = [[cid(x) for x in d] for d in (discards or [[], []])]
        boards = [[spec(x) for x in b] for b in (boards or [[], []])]
        s = self.e.scenario(hands=hands, boards=boards, decks=[discards[i] + decks[i] for i in range(2)],
                            ink=ink, lore=lore)
        for i in range(2):
            n = len(discards[i])
            p = s.players[i]
            p.discard, p.deck = p.deck[:n], p.deck[n:]
        return s

    def place(self, s, seat, char_label, loc_label):
        self.perm(s, seat, char_label).location = self.uid_of(s, seat, loc_label)

    def acts(self, s):
        return self.e.legal_actions(s)

    def step(self, s, action):
        return self.e.step(s, action)

    def play(self, s, label, exerted=False):
        hand = s.players[s.active].hand
        index = next(i for i, c in enumerate(hand) if c == cid(label))
        options = [a for a in self.acts(s) if a['kind'] == 'play' and a['index'] == index and a.get('exerted') == exerted]
        self.assertTrue(options, f'{label} is not playable here')
        return self.step(s, options[0])

    def only(self, s, pred, msg=''):
        options = [a for a in self.acts(s) if pred(a)]
        self.assertTrue(options, msg or f'no matching action in {self.acts(s)}')
        return self.step(s, options[0])

    def uid_of(self, s, seat, label):
        return next(b.uid for b in s.players[seat].board if b.card == cid(label))

    def perm(self, s, seat, label):
        return next(b for b in s.players[seat].board if b.card == cid(label))

    def drain(self, s, prefer=None, limit=40):
        """Resolve whatever is pending by taking the first legal choice (or `prefer`)."""
        for _ in range(limit):
            acts = self.acts(s)
            if not acts or (s.pending == [] and not s.bag and not s.selection and not s.singing):
                return s
            pick = next((a for a in acts if prefer and prefer(a)), acts[0])
            s = self.step(s, pick)
        return s



# ---------------------------------------------------------------------------
# Printed card data (cards.json) against the Python catalog the engines run.
# ---------------------------------------------------------------------------
import json

CARDS_JSON = LAB / 'engine-rs/data/cards.json'
BATCH = [
    'Buzz Lightyear - Grounded', 'Buzz Lightyear - Jungle Ranger', 'Buzz Lightyear - On the Way',
    'Buzz Lightyear - Providing Cover', 'Buzz Lightyear - Space Ranger', "Buzz's Arm",
    'Camilo Madrigal - Prankster', "Can't Hold It Back Anymore", 'Captain Hook - Captain of the Jolly Roger',
    'Captain Hook - Concerned Captain', 'Captain Hook - Conniving Pirate', 'Card Advantage',
    'Card Soldiers - Full Deck', 'Carl Fredricksen & Russell - Intrepid Explorers',
    'Carl Fredricksen - Loving Husband', 'Carl Fredricksen - On the Move', 'Carl Fredricksen - Wilderness Guide',
    "Carl's House - Flying High", 'Casa Madrigal - Casita', 'Casa Madrigal - Courtyard',
    'Castle Wyvern - Above the Clouds', 'Castle of the Horned King - Bastion of Evil',
    'Cauldron Born - Mindless Horde', 'Celia Mae - Friendly Receptionist', 'Central Station - Transportation Hub',
    'Cetus - Mighty Serpent', 'Charles Muntz - Obsessive Explorer', 'Chef Louis - In Over His Head',
    'Chemical Reaction', 'Chernabog - Unnatural Force', 'Cheshire Cat - Inexplicable', 'Chief - Seasoned Tracker',
    'Chief Bogo - Calling the Shots', 'Chief Bogo - Police Commissioner', 'Chief Powhatan - Protective Leader',
]
VANILLA = ['Buzz Lightyear - Space Ranger', 'Captain Hook - Concerned Captain', 'Card Soldiers - Full Deck',
           'Carl Fredricksen - Wilderness Guide', 'Cauldron Born - Mindless Horde', 'Cetus - Mighty Serpent',
           'Chef Louis - In Over His Head']


class CardData(Audit):
    def test_batch04_printed_numbers_types_classifications_and_keywords_match_catalog(self):
        printed = {c['full_name']: c for c in json.loads(CARDS_JSON.read_text())['cards']}
        for label in BATCH:
            with self.subTest(card=label):
                c, d = printed[label], self.e.cards[cid(label)]
                self.assertEqual(d['type'], c['type'])
                self.assertEqual(d['cost'], c['cost'])
                self.assertEqual(d['inkable'], c['inkable'])
                for stat in ('strength', 'willpower', 'lore', 'move_cost'):
                    self.assertEqual(d[stat], c[stat] or 0, stat)
                self.assertEqual(d['classifications'], c['subtypes'])
                keywords = {a['k']: (a['num'] if a.get('num') is not None else 1)
                            for a in c['abilities'] if a['t'] == 'keyword'}
                self.assertEqual(d['keywords'], keywords)

    def test_batch04_vanilla_characters_have_no_abilities(self):
        for label in VANILLA:
            with self.subTest(card=label):
                d = self.e.cards[cid(label)]
                self.assertEqual((d['effects'], d['statics'], d['keywords']), ([], [], {}))

    def test_cant_hold_it_back_anymore_is_a_cost_4_song(self):
        # 5.4.4 songs; its reminder text: a character with cost 4 or more can exert to sing it.
        s = self.scen(hands=[["Can't Hold It Back Anymore"], []],
                      boards=[['Woody - Waiting for a Friend', 'Card Soldiers - Full Deck'], ['Cetus - Mighty Serpent']])
        sings = [a for a in self.acts(s) if a['kind'] == 'sing']
        self.assertEqual([a['source'] for a in sings], [self.uid_of(s, 0, 'Card Soldiers - Full Deck')])


# ---------------------------------------------------------------------------
# Buzz Lightyear
# ---------------------------------------------------------------------------
class BuzzLightyear(Audit):
    def test_buzz_grounded_cannot_gain_evasive_rule_1_2_2(self):
        # NOT A FLYING TOY: "This character can't gain Evasive." A prohibition beats a grant (1.2.2).
        s = self.scen(boards=[['Zootopia - Tundratown', 'Buzz Lightyear - Grounded',
                               'Carl Fredricksen & Russell - Intrepid Explorers', 'Card Soldiers - Full Deck'], []])
        for label in ('Buzz Lightyear - Grounded', 'Carl Fredricksen & Russell - Intrepid Explorers',
                      'Card Soldiers - Full Deck'):
            self.place(s, 0, label, 'Zootopia - Tundratown')
        buzz = self.perm(s, 0, 'Buzz Lightyear - Grounded')
        self.assertNotIn('Evasive', self.e.keywords(s, buzz))
        self.assertEqual(self.e.stat(buzz, 'lore', s), 2)  # the +1 lore of OUTDOOR SKILLS still applies
        self.assertIn('Evasive', self.e.keywords(s, self.perm(s, 0, 'Card Soldiers - Full Deck')))
        s = self.scen(hands=[['The Magic Feather'], []], boards=[['Buzz Lightyear - Grounded'], []], ink=(2, 0))
        s = self.drain(self.play(s, 'The Magic Feather'))
        self.assertNotIn('Evasive', self.e.keywords(s, self.perm(s, 0, 'Buzz Lightyear - Grounded')))

    def test_buzz_jungle_ranger_take_charge_may_return_action_cost_7_or_less_rule_6_1_4(self):
        s = self.scen(hands=[['Buzz Lightyear - Jungle Ranger'], []],
                      discards=[['Smash', 'Raging Storm', 'Creative Inspiration'], []], ink=(7, 0))
        s = self.play(s, 'Buzz Lightyear - Jungle Ranger')
        self.assertIn({'kind': 'resolve', 'index': 0, 'skip': True}, self.acts(s))
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        # Smash (3) and Creative Inspiration (7) qualify; Raging Storm (8) does not.
        self.assertEqual(self.acts(s), [{'kind': 'vm_recover', 'index': 0}, {'kind': 'vm_recover', 'index': 2}])
        s = self.step(s, {'kind': 'vm_recover', 'index': 2})
        self.assertEqual(s.players[0].hand, [cid('Creative Inspiration')])

    def test_buzz_jungle_ranger_advanced_training_played_or_sung_action_ward_rule_8_15(self):
        # "Whenever you play an action, chosen character gets +1 lore this turn."
        s = self.scen(hands=[['Fire the Cannons!'], []],
                      boards=[['Buzz Lightyear - Jungle Ranger', 'Card Soldiers - Full Deck'],
                              ['Aladdin - Prince Ali', 'Cetus - Mighty Serpent']], ink=(1, 0))
        s = self.play(s, 'Fire the Cannons!')
        s = self.step(s, {'kind': 'resolve_action', 'target': self.uid_of(s, 1, 'Cetus - Mighty Serpent')})
        ward = self.uid_of(s, 1, 'Aladdin - Prince Ali')
        self.assertEqual(len(s.bag), 1)
        self.assertNotIn(ward, [a.get('target') for a in self.acts(s)])  # Ward: opponents can't choose it
        soldiers = self.uid_of(s, 0, 'Card Soldiers - Full Deck')
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': soldiers})
        self.assertEqual(self.e.stat(self.perm(s, 0, 'Card Soldiers - Full Deck'), 'lore', s), 3)
        s = self.drain(self.step(s, {'kind': 'end'}))
        self.assertEqual(self.e.stat(self.perm(s, 0, 'Card Soldiers - Full Deck'), 'lore', s), 2)  # this turn only
        # Singing a song is playing it (5.4.4.2), so it triggers as well.
        s = self.scen(hands=[["But I'm Much Faster"], []],
                      boards=[['Buzz Lightyear - Jungle Ranger', 'Card Soldiers - Full Deck'], ['Cetus - Mighty Serpent']])
        s = self.only(s, lambda a: a['kind'] == 'sing' and a['source'] == 2)
        s = self.step(s, {'kind': 'resolve_action', 'target': 2})
        self.assertEqual(len(s.bag), 1)
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': 1})
        self.assertEqual(self.e.stat(self.perm(s, 0, 'Buzz Lightyear - Jungle Ranger'), 'lore', s), 3)

    def test_buzz_on_the_way_secret_mission_paid_2_or_less_non_character_rule_6_2_1(self):
        # "Whenever you pay 2 or less to play a non-character, draw a card, then choose and discard a card."
        s = self.scen(hands=[['Broken Pod', 'Smash'], []], boards=[['Buzz Lightyear - On the Way'], ['Cetus - Mighty Serpent']],
                      decks=[['Chef Louis - In Over His Head', 'Cetus - Mighty Serpent'], []], ink=(4, 0))
        s = self.play(s, 'Broken Pod')  # item, paid 1
        self.assertEqual(len(s.bag), 1)
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(s.players[0].hand, [cid('Smash'), cid('Chef Louis - In Over His Head')])
        self.assertEqual(self.acts(s), [{'kind': 'discard_choice', 'indices': [0]}, {'kind': 'discard_choice', 'indices': [1]}])
        s = self.step(s, {'kind': 'discard_choice', 'indices': [1]})
        s = self.play(s, 'Smash')  # action, paid 3: no trigger
        s = self.step(s, {'kind': 'resolve_action', 'target': 2})
        self.assertEqual(s.bag, [])
        self.assertEqual(len(s.players[0].deck), 1)
        # A location paid 1 triggers; a character paid 1 does not trigger this ability.
        s = self.scen(hands=[['Zootopia - Tundratown', 'Woody - Waiting for a Friend'], []],
                      boards=[['Buzz Lightyear - On the Way'], []], decks=[['Cetus - Mighty Serpent'] * 2, []], ink=(2, 0))
        s = self.play(s, 'Zootopia - Tundratown')
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        s = self.step(s, {'kind': 'discard_choice', 'indices': [1]})  # discard the card just drawn
        self.assertEqual((len(s.players[0].deck), s.players[0].hand), (1, [cid('Woody - Waiting for a Friend')]))
        s = self.play(s, 'Woody - Waiting for a Friend')
        self.assertEqual(s.bag[0]['effect']['listen']['filter'], {'type': 'Character'})  # only WORLD'S GREATEST TOY

    def test_buzz_on_the_way_worlds_greatest_toy_chosen_opposing_damaged_rule_6_1_3_1(self):
        s = self.scen(hands=[['Woody - Waiting for a Friend', 'Card Soldiers - Full Deck'], []],
                      boards=[['Buzz Lightyear - On the Way', {'card': 'Cetus - Mighty Serpent', 'damage': 1}],
                              [{'card': 'Cetus - Mighty Serpent', 'damage': 1}, 'Chef Louis - In Over His Head',
                               {'card': 'Aladdin - Prince Ali', 'damage': 1}]], ink=(6, 0))
        s = self.play(s, 'Woody - Waiting for a Friend')  # paid 1
        target = s.players[1].board[0].uid
        # Only the damaged, non-Ward, opposing character qualifies; it is not optional.
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'target': target}])
        s = self.step(s, self.acts(s)[0])
        self.assertEqual([b.damage for b in s.players[1].board], [2, 0, 1])
        s = self.play(s, 'Card Soldiers - Full Deck')  # paid 5: no trigger
        self.assertEqual(s.bag, [])
        s = self.scen(hands=[['Woody - Waiting for a Friend'], []], boards=[['Buzz Lightyear - On the Way'],
                      ['Chef Louis - In Over His Head']], ink=(1, 0))
        s = self.play(s, 'Woody - Waiting for a Friend')
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'no_target': True}])

    def test_buzz_providing_cover_choose_one_or_both_with_another_toy_rule_6_1_4_2(self):
        s = self.scen(hands=[['Buzz Lightyear - Providing Cover', 'Smash', 'Fire the Cannons!'], []],
                      boards=[['Card Soldiers - Full Deck'], ['Cetus - Mighty Serpent']],
                      discards=[['Fire the Cannons!', 'Smash'], []], ink=(4, 0))
        s = self.step(self.play(s, 'Buzz Lightyear - Providing Cover'), {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_branch', 'index': 0}, {'kind': 'vm_branch', 'index': 1}])
        recover = self.step(self.step(s, {'kind': 'vm_branch', 'index': 0}), {'kind': 'vm_optional', 'accept': True})
        self.assertEqual(self.acts(recover), [{'kind': 'vm_recover', 'index': 0}])  # cost 1, not Smash (3)
        free = self.step(self.step(s, {'kind': 'vm_branch', 'index': 1}), {'kind': 'vm_optional', 'accept': True})
        self.assertEqual(self.acts(free), [{'kind': 'vm_play_free', 'index': 1, 'exerted': False}])  # Fire the Cannons!, not Smash
        free = self.drain(self.step(free, self.acts(free)[0]))
        self.assertEqual(free.players[0].ready_ink, 0)  # the action was free
        # Another Toy of yours in play: both, in order (return, then play for free); an opposing Toy doesn't count.
        s = self.scen(hands=[['Buzz Lightyear - Providing Cover'], []], boards=[['Woody - Waiting for a Friend'], ['Cetus - Mighty Serpent']],
                      discards=[['Fire the Cannons!', 'Smash'], []], ink=(4, 0))
        s = self.step(self.play(s, 'Buzz Lightyear - Providing Cover'), {'kind': 'resolve', 'index': 0, 'target': None})
        s = self.step(self.step(s, {'kind': 'vm_optional', 'accept': True}), {'kind': 'vm_recover', 'index': 0})
        self.assertEqual(s.players[0].hand, [cid('Fire the Cannons!')])
        s = self.step(s, {'kind': 'vm_optional', 'accept': True})
        self.assertEqual(self.acts(s), [{'kind': 'vm_play_free', 'index': 0, 'exerted': False}])
        s = self.scen(hands=[['Buzz Lightyear - Providing Cover'], []], boards=[[], ['Woody - Waiting for a Friend']],
                      discards=[['Fire the Cannons!'], []], ink=(4, 0))
        s = self.step(self.play(s, 'Buzz Lightyear - Providing Cover'), {'kind': 'resolve', 'index': 0, 'target': None})
        # An opposing Toy doesn't count: still "choose one" (a vm_branch), not both. With no action left in hand the
        # play mode has no legal card to act on (1.7.7), so it can't be done at all and only the return mode is
        # offered (6.1.5.2; docs/RULES-DECISIONS.md section 8, decision 4; unit choose_one_modes_residue, A09).
        # This used to offer both modes.
        self.assertEqual(self.acts(s), [{'kind': 'vm_branch', 'index': 0}])

    def test_buzzs_arm_missing_piece_free_after_any_buzz_banished_this_turn_rule_6_1_16_2(self):
        s = self.scen(hands=[["Buzz's Arm", 'Smash'], []], boards=[[], ['Cetus - Mighty Serpent']], ink=(3, 0))
        s = self.drain(self.step(self.play(s, 'Smash'), {'kind': 'resolve_action', 'target': 1}))
        self.assertEqual([a for a in self.acts(s) if a['kind'] not in ('ink', 'end')], [])  # no Buzz banished, no ink
        s = self.scen(hands=[["Buzz's Arm", 'Smash'], []], boards=[[], ['Buzz Lightyear - Space Ranger']], ink=(3, 0))
        s = self.drain(self.step(self.play(s, 'Smash'), {'kind': 'resolve_action', 'target': 1}))
        self.assertEqual(s.players[1].discard, [cid('Buzz Lightyear - Space Ranger')])  # an opposing Buzz counts
        free = [a for a in self.acts(s) if a['kind'] == 'play_rule']
        self.assertEqual(len(free), 1)
        self.assertEqual(free[0]['method'], 'free')
        s = self.step(s, free[0])
        self.assertEqual([self.e.cards[b.card]['label'] for b in s.players[0].board], ["Buzz's Arm"])

    def test_buzzs_arm_some_assembly_required_next_action_or_item_rule_4_3_6(self):
        s = self.scen(hands=[['Woody - Waiting for a Friend', 'Smash', 'Broken Pod'], []],
                      boards=[[{'card': "Buzz's Arm", 'dry': False}], ['Cetus - Mighty Serpent']], ink=(6, 0))
        cost = lambda st, label: self.e.play_cost(st, self.e.cards[cid(label)])
        s = self.drain(self.only(s, lambda a: a['kind'] == 'activate'))  # an item can use it the turn it's played
        self.assertFalse(self.perm(s, 0, "Buzz's Arm").ready)
        self.assertEqual((cost(s, 'Smash'), cost(s, 'Broken Pod'), cost(s, 'Woody - Waiting for a Friend')), (2, 0, 1))
        s = self.play(s, 'Woody - Waiting for a Friend')  # a character doesn't use it up
        self.assertEqual(cost(s, 'Smash'), 2)
        s = self.drain(self.play(s, 'Smash'))
        self.assertEqual(s.players[0].ready_ink, 3)
        self.assertEqual(cost(s, 'Broken Pod'), 1)  # only the next one
        # Singing a song is playing an action at an alternate cost: it uses the reduction (4.3.6).
        s = self.scen(hands=[["But I'm Much Faster", 'Smash'], []],
                      boards=[["Buzz's Arm", 'Card Soldiers - Full Deck'], ['Cetus - Mighty Serpent']], ink=(3, 0))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'activate'))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'sing'))
        self.assertEqual(cost(s, 'Smash'), 3)
        # "this turn": gone at the end of the turn.
        s = self.scen(hands=[['Smash'], []], boards=[["Buzz's Arm"], ['Cetus - Mighty Serpent']],
                      decks=[['Cetus - Mighty Serpent'] * 3, ['Cetus - Mighty Serpent'] * 3], ink=(3, 0))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'activate'))
        s = self.drain(self.step(self.drain(self.step(s, {'kind': 'end'})), {'kind': 'end'}))
        self.assertEqual((s.active, cost(s, 'Smash')), (0, 3))


# ---------------------------------------------------------------------------
# Camilo .. Card Advantage
# ---------------------------------------------------------------------------
class CamiloToCardAdvantage(Audit):
    def test_camilo_many_forms_may_choose_one_at_start_of_turn_rule_6_2_2(self):
        s = self.scen(boards=[[], ['Camilo Madrigal - Prankster']],
                      decks=[['Cetus - Mighty Serpent'] * 3, ['Cetus - Mighty Serpent'] * 3])
        s = self.step(s, {'kind': 'end'})  # player 1's turn starts
        self.assertEqual(s.active, 1)
        self.assertIn({'kind': 'resolve', 'index': 0, 'skip': True}, self.acts(s))  # "you may"
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_branch', 'index': 0}, {'kind': 'vm_branch', 'index': 1}])
        lore = self.drain(self.step(s, {'kind': 'vm_branch', 'index': 0}))
        camilo = self.perm(lore, 1, 'Camilo Madrigal - Prankster')
        self.assertEqual((self.e.stat(camilo, 'lore', lore), self.e.keywords(lore, camilo)), (2, {}))
        chall = self.drain(self.step(s, {'kind': 'vm_branch', 'index': 1}))
        camilo = self.perm(chall, 1, 'Camilo Madrigal - Prankster')
        self.assertEqual((self.e.stat(camilo, 'lore', chall), self.e.keywords(chall, camilo)), (1, {'Challenger': 2}))
        chall = self.drain(self.step(chall, {'kind': 'end'}))
        self.assertEqual(self.e.keywords(chall, self.perm(chall, 1, 'Camilo Madrigal - Prankster')), {})  # this turn

    def test_cant_hold_it_back_anymore_exert_then_move_all_other_character_damage_rule_6_1_2(self):
        s = self.scen(hands=[["Can't Hold It Back Anymore"], []],
                      boards=[[{'card': 'Card Soldiers - Full Deck', 'damage': 2}, {'card': 'Zootopia - Tundratown', 'damage': 1}],
                              ['Chef Louis - In Over His Head', {'card': 'Cetus - Mighty Serpent', 'damage': 1},
                               {'card': 'Aladdin - Prince Ali', 'damage': 1}, {'card': 'Agrabah - Marketplace', 'damage': 2}]],
                      ink=(4, 0))
        s = self.play(s, "Can't Hold It Back Anymore")
        chef, cetus = self.uid_of(s, 1, 'Chef Louis - In Over His Head'), self.uid_of(s, 1, 'Cetus - Mighty Serpent')
        self.assertEqual(self.acts(s), [{'kind': 'resolve_action', 'target': chef}, {'kind': 'resolve_action', 'target': cetus}])
        s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': chef}))
        louis = self.perm(s, 1, 'Chef Louis - In Over His Head')
        self.assertFalse(louis.ready)
        self.assertEqual(louis.damage, 4)  # 2 (yours) + 1 + 1 (opposing, Ward included: not chosen)
        self.assertEqual([b.damage for b in s.players[0].board], [0, 1])  # location damage stays
        self.assertEqual([b.damage for b in s.players[1].board], [4, 0, 0, 2])
        # No opposing character can be chosen: nothing is exerted and no damage moves.
        s = self.scen(hands=[["Can't Hold It Back Anymore"], []],
                      boards=[[{'card': 'Card Soldiers - Full Deck', 'damage': 2}], [{'card': 'Aladdin - Prince Ali', 'damage': 1}]], ink=(4, 0))
        s = self.drain(self.play(s, "Can't Hold It Back Anymore"))
        self.assertEqual(([b.damage for b in s.players[0].board], [b.damage for b in s.players[1].board]), ([2], [1]))

    def test_captain_hook_jolly_roger_may_return_fire_the_cannons_rule_6_1_4(self):
        s = self.scen(hands=[['Captain Hook - Captain of the Jolly Roger'], []],
                      discards=[['Fire the Cannons!', 'Smash', 'Fire the Cannons!'], []], ink=(4, 0))
        s = self.play(s, 'Captain Hook - Captain of the Jolly Roger')
        self.assertIn({'kind': 'resolve', 'index': 0, 'skip': True}, self.acts(s))
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_recover', 'index': 0}, {'kind': 'vm_recover', 'index': 2}])
        s = self.step(s, {'kind': 'vm_recover', 'index': 0})
        self.assertEqual(s.players[0].hand, [cid('Fire the Cannons!')])

    def test_captain_hook_conniving_pirate_lore_only_when_challenging_a_character_rule_4_6(self):
        s = self.scen(boards=[['Captain Hook - Conniving Pirate'],
                              [{'card': 'Cetus - Mighty Serpent', 'ready': False}, 'Zootopia - Tundratown']])
        char = self.only(s, lambda a: a['kind'] == 'challenge' and a['target'] == 2)
        # 4.6.5: the "challenges" trigger resolves from the bag before the Challenge Damage step.
        self.assertEqual((len(char.bag), [b.damage for p in char.players for b in p.board]), (1, [0, 0, 0]))
        char = self.drain(char)
        self.assertEqual(char.players[0].lore, 1)
        self.assertEqual(char.players[0].discard, [cid('Captain Hook - Conniving Pirate')])  # gains it even if banished
        loc = self.drain(self.only(s, lambda a: a['kind'] == 'challenge' and a['target'] == 3))
        self.assertEqual(loc.players[0].lore, 0)

    def test_card_advantage_draw_2_only_after_opposing_banished_in_challenge_rule_6_1_16_2(self):
        deck = [['Cetus - Mighty Serpent'] * 3, []]
        s = self.drain(self.play(self.scen(hands=[['Card Advantage'], []], decks=deck, ink=(2, 0)), 'Card Advantage'))
        self.assertEqual(s.players[0].hand, [])
        s = self.scen(hands=[['Card Advantage'], []], boards=[['Card Soldiers - Full Deck'],
                      [{'card': 'Woody - Waiting for a Friend', 'ready': False}]], decks=deck, ink=(2, 0))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'challenge'))
        s = self.drain(self.play(s, 'Card Advantage'))
        self.assertEqual(len(s.players[0].hand), 2)
        # Banished by an action, or your own character banished in a challenge: no draw.
        s = self.scen(hands=[['Card Advantage', 'Smash'], []], boards=[[], ['Woody - Waiting for a Friend']], decks=deck, ink=(5, 0))
        s = self.drain(self.step(self.play(s, 'Smash'), {'kind': 'resolve_action', 'target': 1}))
        s = self.drain(self.play(s, 'Card Advantage'))
        self.assertEqual(s.players[0].hand, [])
        s = self.scen(hands=[['Card Advantage'], []], boards=[['Woody - Waiting for a Friend'],
                      [{'card': 'Card Soldiers - Full Deck', 'ready': False}]], decks=deck, ink=(2, 0))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'challenge'))
        s = self.drain(self.play(s, 'Card Advantage'))
        self.assertEqual(s.players[0].hand, [])


# ---------------------------------------------------------------------------
# Carl Fredricksen and Carl's House
# ---------------------------------------------------------------------------
class Carl(Audit):
    def test_carl_and_russell_shift_names_rule_5_2_6_1(self):
        # The & character is named Carl Fredricksen, Russell and Carl Fredricksen & Russell; Shift 4 onto either name.
        for base in ('Carl Fredricksen - Loving Husband', 'Russell - Junior Wilderness Explorer'):
            s = self.scen(hands=[['Carl Fredricksen & Russell - Intrepid Explorers'], []], boards=[[base], []], ink=(4, 0))
            self.assertIn({'kind': 'shift', 'index': 0, 'source': 1, 'exerted': False}, self.acts(s))
            s.players[0].ready_ink = 3
            self.assertEqual([a for a in self.acts(s) if a['kind'] in ('shift', 'play')], [])
        s = self.scen(hands=[['Carl Fredricksen & Russell - Intrepid Explorers'], []], boards=[['Card Soldiers - Full Deck'], []], ink=(4, 0))
        self.assertEqual([a for a in self.acts(s) if a['kind'] == 'shift'], [])

    def test_carl_and_russell_outdoor_skills_same_location_lore_and_evasive_rule_6_4(self):
        s = self.scen(boards=[['Zootopia - Tundratown', 'Agrabah - Marketplace', 'Carl Fredricksen & Russell - Intrepid Explorers',
                               'Card Soldiers - Full Deck', 'Cetus - Mighty Serpent'], []])
        soldiers = self.perm(s, 0, 'Card Soldiers - Full Deck')
        self.place(s, 0, 'Card Soldiers - Full Deck', 'Zootopia - Tundratown')
        self.assertEqual((self.e.keywords(s, soldiers), self.e.stat(soldiers, 'lore', s)), ({}, 2))  # he isn't at a location
        self.place(s, 0, 'Carl Fredricksen & Russell - Intrepid Explorers', 'Agrabah - Marketplace')
        self.place(s, 0, 'Cetus - Mighty Serpent', 'Agrabah - Marketplace')
        self.assertEqual((self.e.keywords(s, soldiers), self.e.stat(soldiers, 'lore', s)), ({}, 2))  # another location
        cetus = self.perm(s, 0, 'Cetus - Mighty Serpent')
        carl = self.perm(s, 0, 'Carl Fredricksen & Russell - Intrepid Explorers')
        self.assertEqual((self.e.keywords(s, cetus), self.e.stat(cetus, 'lore', s)), ({'Evasive': 1}, 3))
        self.assertEqual((self.e.keywords(s, carl).get('Evasive'), self.e.stat(carl, 'lore', s)), (1, 3))
        self.assertEqual(self.e.stat(self.perm(s, 0, 'Agrabah - Marketplace'), 'lore', s), 2)  # characters only

    def test_carl_loving_husband_next_ellie_costs_2_less_this_turn_rule_4_3_6(self):
        ellie = 'Ellie Fredricksen - Adventure Partner'
        cost = lambda st: self.e.play_cost(st, self.e.cards[cid(ellie)])
        s = self.scen(hands=[['Carl Fredricksen - Loving Husband', ellie, 'Woody - Waiting for a Friend', ellie], []], ink=(6, 0))
        self.assertEqual(cost(s), 3)
        s = self.drain(self.play(s, 'Carl Fredricksen - Loving Husband'))
        self.assertEqual((cost(s), self.e.play_cost(s, self.e.cards[cid('Woody - Waiting for a Friend')])), (1, 1))
        s = self.play(s, 'Woody - Waiting for a Friend')  # another character first: still waits for Ellie
        self.assertEqual(cost(s), 1)
        s = self.play(s, ellie)
        self.assertEqual((s.players[0].ready_ink, cost(s)), (3, 3))  # used once
        s = self.scen(hands=[['Carl Fredricksen - Loving Husband', ellie], []],
                      decks=[['Cetus - Mighty Serpent'] * 3, ['Cetus - Mighty Serpent'] * 3], ink=(1, 0))
        s = self.drain(self.play(s, 'Carl Fredricksen - Loving Husband'))
        s = self.drain(self.step(self.drain(self.step(s, {'kind': 'end'})), {'kind': 'end'}))
        self.assertEqual((s.active, cost(s)), (0, 3))  # "this turn"

    def test_carl_on_the_move_moving_partner_may_move_him_and_up_to_one_other_free_rule_6_1_3(self):
        s = self.scen(hands=[['Agrabah - Marketplace'], []],
                      boards=[[{'card': 'Carl Fredricksen - On the Move', 'ready': False}, 'Card Soldiers - Full Deck',
                               'Cetus - Mighty Serpent'], []], ink=(3, 0))
        s = self.play(s, 'Agrabah - Marketplace')
        loc = self.uid_of(s, 0, 'Agrabah - Marketplace')
        self.assertIn({'kind': 'resolve', 'index': 0, 'skip': True}, self.acts(s))
        declined = self.drain(self.step(s, {'kind': 'resolve', 'index': 0, 'skip': True}))
        self.assertEqual([b.location for b in declined.players[0].board], [None] * 4)
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_move_character', 'target': 2}, {'kind': 'vm_move_character', 'target': 3},
                                        {'kind': 'vm_move_skip_other'}])
        both = self.drain(self.step(s, {'kind': 'vm_move_character', 'target': 2}))
        self.assertEqual([b.location for b in both.players[0].board], [loc, loc, None, None])
        self.assertEqual(both.players[0].ready_ink, 0)  # the location cost 3; the moves were free
        alone = self.drain(self.step(s, {'kind': 'vm_move_skip_other'}))
        self.assertEqual([b.location for b in alone.players[0].board], [loc, None, None, None])

    def test_carl_on_the_move_adventure_awaits_draws_location_lore_rule_6_2_1(self):
        s = self.scen(boards=[['Agrabah - Marketplace', 'Carl Fredricksen - On the Move'], []],
                      decks=[['Cetus - Mighty Serpent'] * 4, []])
        self.place(s, 0, 'Carl Fredricksen - On the Move', 'Agrabah - Marketplace')
        s = self.drain(self.only(s, lambda a: a['kind'] == 'quest'))
        self.assertEqual((len(s.players[0].hand), s.players[0].lore), (2, 1))  # Agrabah has 2 lore
        s = self.scen(boards=[['Agrabah - Marketplace', 'Carl Fredricksen - On the Move'], []], decks=[['Cetus - Mighty Serpent'] * 4, []])
        s = self.only(s, lambda a: a['kind'] == 'quest')
        self.assertEqual(s.bag, [])  # not at a location: no trigger
        s = self.scen(boards=[["Carl's House - Flying High", 'Carl Fredricksen - On the Move'], []], decks=[['Cetus - Mighty Serpent'] * 4, []])
        self.place(s, 0, 'Carl Fredricksen - On the Move', "Carl's House - Flying High")
        s = self.drain(self.only(s, lambda a: a['kind'] == 'quest'))
        self.assertEqual(s.players[0].hand, [])  # a 0-lore location draws 0

    def test_carls_house_moving_day_once_per_turn_free_move_then_lore_rule_6_1_13_2(self):
        s = self.scen(boards=[["Carl's House - Flying High", 'Agrabah - Marketplace', 'Card Soldiers - Full Deck'], []])
        self.assertEqual([a for a in self.acts(s) if a['kind'] == 'activate'], [])  # no character here
        self.place(s, 0, 'Card Soldiers - Full Deck', "Carl's House - Flying High")
        s = self.only(s, lambda a: a['kind'] == 'activate')
        s = self.step(s, {'kind': 'resolve_action', 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_move_character', 'target': 3}])
        s = self.step(s, {'kind': 'vm_move_character', 'target': 3})
        self.assertEqual(self.acts(s), [{'kind': 'vm_move_location', 'target': 2}])  # only another location of yours
        s = self.drain(self.step(s, {'kind': 'vm_move_location', 'target': 2}))
        self.assertEqual((self.perm(s, 0, 'Card Soldiers - Full Deck').location, s.players[0].lore), (2, 1))
        self.place(s, 0, 'Card Soldiers - Full Deck', "Carl's House - Flying High")
        self.assertEqual([a for a in self.acts(s) if a['kind'] == 'activate'], [])  # once during your turn
        s = self.scen(boards=[["Carl's House - Flying High", 'Card Soldiers - Full Deck'], []])
        self.place(s, 0, 'Card Soldiers - Full Deck', "Carl's House - Flying High")
        self.assertEqual([a for a in self.acts(s) if a['kind'] == 'activate'], [])  # no other location


# ---------------------------------------------------------------------------
# Locations: Casa Madrigal, Castle Wyvern, Castle of the Horned King, Central Station
# ---------------------------------------------------------------------------
class Locations(Audit):
    def test_casa_madrigal_casita_start_of_turn_if_character_here_checked_on_resolution_rule_6_2_4(self):
        for here, lore in ((True, 1), (False, 0)):
            with self.subTest(here=here):
                s = self.scen(boards=[[], ['Casa Madrigal - Casita', 'Card Soldiers - Full Deck']],
                              decks=[['Cetus - Mighty Serpent'] * 3, ['Cetus - Mighty Serpent'] * 3])
                if here:
                    self.place(s, 1, 'Card Soldiers - Full Deck', 'Casa Madrigal - Casita')
                s = self.drain(self.step(s, {'kind': 'end'}))
                self.assertEqual((s.active, s.players[1].lore), (1, lore))
        s = self.scen(boards=[['Casa Madrigal - Casita', 'Card Soldiers - Full Deck'], []],
                      decks=[['Cetus - Mighty Serpent'] * 3, ['Cetus - Mighty Serpent'] * 3])
        self.place(s, 0, 'Card Soldiers - Full Deck', 'Casa Madrigal - Casita')
        s = self.step(s, {'kind': 'end'})
        self.assertEqual(s.bag, [])  # only at the start of your turn

    def test_casa_madrigal_courtyard_may_remove_up_to_2_from_quester_then_location_rule_6_1_3(self):
        s = self.scen(boards=[[{'card': 'Casa Madrigal - Courtyard', 'damage': 3}, {'card': 'Card Soldiers - Full Deck', 'damage': 3}], []])
        self.place(s, 0, 'Card Soldiers - Full Deck', 'Casa Madrigal - Courtyard')
        s = self.step(self.only(s, lambda a: a['kind'] == 'quest'), {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_optional', 'accept': False}, {'kind': 'vm_optional', 'accept': True}])
        s = self.step(s, {'kind': 'vm_optional', 'accept': True})
        self.assertEqual([a['amount'] for a in self.acts(s)], [0, 1, 2])  # "up to" includes 0
        s = self.step(self.step(s, {'kind': 'vm_heal_amount', 'amount': 1}), {'kind': 'vm_optional', 'accept': True})
        s = self.drain(self.step(s, {'kind': 'vm_heal_amount', 'amount': 2}))
        self.assertEqual([b.damage for b in s.players[0].board], [1, 2])
        s = self.scen(boards=[[{'card': 'Casa Madrigal - Courtyard', 'damage': 3}, {'card': 'Card Soldiers - Full Deck', 'damage': 3}], []])
        self.assertEqual(self.only(s, lambda a: a['kind'] == 'quest').bag, [])  # not here: no trigger

    def test_castle_wyvern_challenger_1_and_resist_1_while_here_rule_6_4(self):
        s = self.scen(boards=[['Castle Wyvern - Above the Clouds', 'Cetus - Mighty Serpent', 'Card Soldiers - Full Deck'],
                              [{'card': 'Chef Louis - In Over His Head', 'ready': False}]])
        self.place(s, 0, 'Cetus - Mighty Serpent', 'Castle Wyvern - Above the Clouds')
        self.assertEqual(self.e.keywords(s, self.perm(s, 0, 'Cetus - Mighty Serpent')), {'Challenger': 1, 'Resist': 1})
        self.assertEqual(self.e.keywords(s, self.perm(s, 0, 'Card Soldiers - Full Deck')), {})
        s = self.drain(self.only(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2))
        self.assertEqual(self.perm(s, 0, 'Cetus - Mighty Serpent').damage, 5)  # 6 - Resist 1
        self.assertEqual(self.perm(s, 1, 'Chef Louis - In Over His Head').damage, 7)  # 6 + Challenger 1

    def test_castle_of_the_horned_king_once_per_turn_ready_chosen_item_declined_not_used_rule_6_1_13_2(self):
        s = self.scen(boards=[['Castle of the Horned King - Bastion of Evil', 'Card Soldiers - Full Deck', 'Cetus - Mighty Serpent',
                               {'card': 'Broken Pod', 'ready': False}], [{'card': "Detective's Badge", 'ready': False}]])
        self.place(s, 0, 'Card Soldiers - Full Deck', 'Castle of the Horned King - Bastion of Evil')
        self.place(s, 0, 'Cetus - Mighty Serpent', 'Castle of the Horned King - Bastion of Evil')
        s = self.only(s, lambda a: a['kind'] == 'quest' and a['source'] == 2)
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'target': 4}, {'kind': 'resolve', 'index': 0, 'target': 5},
                                        {'kind': 'resolve', 'index': 0, 'skip': True}])  # any item, yours or not
        declined = self.drain(self.step(s, {'kind': 'resolve', 'index': 0, 'skip': True}))
        declined = self.only(declined, lambda a: a['kind'] == 'quest' and a['source'] == 3)
        self.assertIn({'kind': 'resolve', 'index': 0, 'target': 5}, self.acts(declined))  # B1: a declined use isn't spent
        used = self.drain(self.step(s, {'kind': 'resolve', 'index': 0, 'target': 5}))
        self.assertTrue(self.perm(used, 1, "Detective's Badge").ready)
        used = self.only(used, lambda a: a['kind'] == 'quest' and a['source'] == 3)
        self.assertEqual(self.acts(used), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])

    def test_central_station_free_souvenir_one_drop_once_per_turn_rule_6_1_13_2(self):
        s = self.scen(boards=[['Central Station - Transportation Hub', 'Card Soldiers - Full Deck', 'Cetus - Mighty Serpent'], []], ink=(2, 0))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'move' and a['source'] == 2))
        self.assertEqual((s.players[0].ink_drops, s.players[0].ready_ink), (1, 1))
        s = self.only(s, lambda a: a['kind'] == 'move' and a['source'] == 3 and not a.get('drops'))
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])
        s = self.drain(s)
        self.assertEqual((s.players[0].ink_drops, s.players[0].ready_ink), (1, 0))


# ---------------------------------------------------------------------------
# Celia Mae .. Cheshire Cat
# ---------------------------------------------------------------------------
class CeliaToCheshire(Audit):
    def test_celia_mae_may_pay_1_to_ready_own_character_which_cant_quest_or_challenge_rule_6_1_4_1(self):
        s = self.scen(hands=[['Celia Mae - Friendly Receptionist'], []],
                      boards=[[{'card': 'Card Soldiers - Full Deck', 'ready': False}], [{'card': 'Cetus - Mighty Serpent', 'ready': False}]],
                      ink=(4, 0))
        s = self.step(self.play(s, 'Celia Mae - Friendly Receptionist'), {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_pay', 'accept': True}, {'kind': 'vm_pay', 'accept': False}])
        s = self.step(s, {'kind': 'vm_pay', 'accept': True})
        self.assertEqual(self.acts(s), [{'kind': 'vm_target', 'target': 1}, {'kind': 'vm_target', 'target': 3}])  # yours only
        s = self.drain(self.step(s, {'kind': 'vm_target', 'target': 1}))
        self.assertTrue(self.perm(s, 0, 'Card Soldiers - Full Deck').ready)
        self.assertEqual(s.players[0].ready_ink, 0)
        self.assertEqual([a for a in self.acts(s) if a.get('source') == 1], [])  # can't quest or challenge
        # Not enough ink: the payment can't be made, so nothing happens (1.5.3, 6.1.4.1).
        s = self.scen(hands=[['Celia Mae - Friendly Receptionist'], []], boards=[[{'card': 'Card Soldiers - Full Deck', 'ready': False}], []], ink=(3, 0))
        s = self.step(self.play(s, 'Celia Mae - Friendly Receptionist'), {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_pay', 'accept': False}])
        s = self.drain(s)
        self.assertFalse(self.perm(s, 0, 'Card Soldiers - Full Deck').ready)

    def test_celia_mae_payment_may_use_ready_ink_or_an_ink_drop_rule_4_3_2_4(self):
        s = self.scen(hands=[['Celia Mae - Friendly Receptionist'], []], boards=[[{'card': 'Card Soldiers - Full Deck', 'ready': False}], []], ink=(4, 0))
        s.players[0].ink_drops = 1
        s = self.step(s, {'kind': 'play', 'index': 0, 'exerted': False})
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_pay', 'accept': True}, {'kind': 'vm_pay', 'accept': True, 'drops': 1},
                                        {'kind': 'vm_pay', 'accept': False}])

    def test_charles_muntz_useful_gear_top_or_bottom_after_playing_an_item_rule_6_1_3(self):
        s = self.scen(hands=[['Broken Pod'], []], boards=[['Charles Muntz - Obsessive Explorer'], []],
                      decks=[['Cetus - Mighty Serpent', 'Chef Louis - In Over His Head', 'Woody - Waiting for a Friend'], []], ink=(1, 0))
        s = self.step(self.play(s, 'Broken Pod'), {'kind': 'resolve', 'index': 0, 'target': None})
        s = self.step(s, {'kind': 'vm_look_finish'})
        self.assertEqual(self.acts(s), [{'kind': 'vm_look_either', 'bottom': False}, {'kind': 'vm_look_either', 'bottom': True}])
        s = self.drain(self.step(s, {'kind': 'vm_look_either', 'bottom': True}))
        self.assertEqual(s.players[0].deck, [cid('Chef Louis - In Over His Head'), cid('Woody - Waiting for a Friend'),
                                             cid('Cetus - Mighty Serpent')])

    def test_charles_muntz_find_that_bird_kevin_for_3_lore_otherwise_top_or_bottom_rule_6_1_4(self):
        kevin = 'Kevin - Flightless Bird'
        s = self.scen(boards=[['Charles Muntz - Obsessive Explorer'], []], decks=[[kevin, 'Cetus - Mighty Serpent'], []])
        s = self.step(self.only(s, lambda a: a['kind'] == 'quest'), {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_reveal_take', 'index': 0}, {'kind': 'vm_reveal_decline'}])
        took = self.drain(self.step(s, {'kind': 'vm_reveal_take', 'index': 0}))
        self.assertEqual((took.players[0].hand, took.players[0].lore), ([cid(kevin)], 5))  # 2 from questing + 3
        # A declined Kevin takes "Otherwise" (decision 6, from the official Prophetic Vision ruling, rule 1.1.4): its
        # player puts it on either the top or the bottom (1.4.3), and no 3 lore is gained. (It used to stay on top.)
        declined = self.step(s, {'kind': 'vm_reveal_decline'})
        self.assertEqual(self.acts(declined), [{'kind': 'vm_reveal_place', 'destination': 'top'},
                                               {'kind': 'vm_reveal_place', 'destination': 'bottom'}])
        declined = self.drain(self.step(declined, {'kind': 'vm_reveal_place', 'destination': 'bottom'}))
        self.assertEqual((declined.players[0].deck, declined.players[0].hand, declined.players[0].lore),
                         ([cid('Cetus - Mighty Serpent'), cid(kevin)], [], 2))
        s = self.scen(boards=[['Charles Muntz - Obsessive Explorer'], []], decks=[['Cetus - Mighty Serpent', kevin], []])
        s = self.step(self.only(s, lambda a: a['kind'] == 'quest'), {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_reveal_decline'}])  # not Kevin: can't take it
        s = self.drain(self.step(self.step(s, {'kind': 'vm_reveal_decline'}), {'kind': 'vm_reveal_place', 'destination': 'bottom'}))
        self.assertEqual((s.players[0].deck, s.players[0].lore), ([cid(kevin), cid('Cetus - Mighty Serpent')], 2))

    def test_chemical_reaction_draw_then_may_banish_own_item_if_you_do_opponent_discards_rule_6_1_5_1(self):
        s = self.scen(hands=[['Chemical Reaction'], ['Cetus - Mighty Serpent', 'Woody - Waiting for a Friend']],
                      boards=[['Broken Pod'], ["Detective's Badge"]], decks=[['Chef Louis - In Over His Head'], []], ink=(2, 0))
        s = self.step(self.play(s, 'Chemical Reaction'), {'kind': 'resolve_action', 'target': None})
        self.assertEqual(s.players[0].hand, [cid('Chef Louis - In Over His Head')])
        declined = self.drain(self.step(s, {'kind': 'vm_optional', 'accept': False}))
        self.assertEqual(len(declined.players[1].hand), 2)
        s = self.step(s, {'kind': 'vm_optional', 'accept': True})
        self.assertEqual(self.acts(s), [{'kind': 'vm_target', 'target': 1}])  # your item only
        s = self.step(s, {'kind': 'vm_target', 'target': 1})
        self.assertEqual(s.selection['player'], 1)  # the opponent chooses what to discard
        s = self.drain(self.step(s, {'kind': 'discard_choice', 'indices': [1]}))
        self.assertEqual(s.players[1].discard, [cid('Woody - Waiting for a Friend')])
        s = self.scen(hands=[['Chemical Reaction'], ['Cetus - Mighty Serpent']], boards=[[], ["Detective's Badge"]],
                      decks=[['Chef Louis - In Over His Head'], []], ink=(2, 0))
        s = self.drain(self.play(s, 'Chemical Reaction'), prefer=lambda a: a.get('accept'))
        self.assertEqual(s.players[1].hand, [cid('Cetus - Mighty Serpent')])  # no item banished: no discard

    def test_chernabog_dark_dance_shuffle_chosen_opposing_then_owner_may_play_from_discard_free_rule_1_4_3(self):
        s = self.scen(hands=[['Chernabog - Unnatural Force'], []], boards=[[], ['Cetus - Mighty Serpent', 'Aladdin - Prince Ali']],
                      decks=[[], ['Woody - Waiting for a Friend'] * 2], discards=[[], ['Card Soldiers - Full Deck', 'Smash']], ink=(5, 0))
        s = self.play(s, 'Chernabog - Unnatural Force')
        self.assertEqual(self.acts(s), [{'kind': 'resolve', 'index': 0, 'target': 1}, {'kind': 'resolve', 'index': 0, 'skip': True}])
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': 1})
        self.assertEqual(sorted(s.players[1].deck), sorted([cid('Woody - Waiting for a Friend')] * 2 + [cid('Cetus - Mighty Serpent')]))
        self.assertEqual(s.selection['player'], 1)  # "that player may play"
        self.assertEqual(self.acts(s), [{'kind': 'vm_playrule', 'decline_play': True},
                                        {'kind': 'vm_playrule', 'index': 0, 'method': 'free', 'exerted': False}])
        s = self.drain(self.step(s, {'kind': 'vm_playrule', 'index': 0, 'method': 'free', 'exerted': False}))
        self.assertEqual([b.card for b in s.players[1].board], [cid('Aladdin - Prince Ali'), cid('Card Soldiers - Full Deck')])
        self.assertEqual(s.players[1].ready_ink, 0)
        s = self.scen(hands=[['Chernabog - Unnatural Force'], []], boards=[[], ['Aladdin - Prince Ali']],
                      discards=[[], ['Card Soldiers - Full Deck']], ink=(5, 0))
        self.assertEqual(self.acts(self.play(s, 'Chernabog - Unnatural Force')), [{'kind': 'resolve', 'index': 0, 'skip': True}])

    def test_cheshire_cat_loads_of_fun_may_move_up_to_2_damage_to_chosen_opposing_rule_6_1_3(self):
        s = self.scen(boards=[['Cheshire Cat - Inexplicable', {'card': 'Card Soldiers - Full Deck', 'damage': 3}],
                              ['Cetus - Mighty Serpent', 'Aladdin - Prince Ali', {'card': 'Chef Louis - In Over His Head', 'damage': 1}]],
                      decks=[['Woody - Waiting for a Friend'] * 2, []], ink=(4, 0))
        s = self.only(s, lambda a: a['kind'] == 'boost')
        acts = self.acts(s)
        self.assertIn({'kind': 'resolve', 'index': 0, 'skip': True}, acts)
        self.assertNotIn(4, {a.get('target') for a in acts} | {a.get('to_target') for a in acts})  # Ward
        self.assertEqual({a['to_target'] for a in acts if 'to_target' in a}, {3, 5})  # opposing only
        self.assertEqual(sorted(a['amount'] for a in acts if a.get('target') == 2 and a.get('to_target') == 3), [0, 1, 2])
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': 2, 'to_target': 3, 'amount': 2})
        self.assertEqual(([b.damage for b in s.players[0].board], [b.damage for b in s.players[1].board]), ([0, 1], [2, 0, 1]))


# ---------------------------------------------------------------------------
# Chief, Chief Bogo, Chief Powhatan
# ---------------------------------------------------------------------------
class Chiefs(Audit):
    def test_chief_seasoned_tracker_exert_draw_if_opposing_banished_in_challenge_rule_6_3(self):
        s = self.scen(boards=[['Chief - Seasoned Tracker', 'Card Soldiers - Full Deck'], [{'card': 'Woody - Waiting for a Friend', 'ready': False}]],
                      decks=[['Cetus - Mighty Serpent'] * 3, []])
        nothing = self.drain(self.only(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual((nothing.players[0].hand, self.perm(nothing, 0, 'Chief - Seasoned Tracker').ready), ([], False))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2))
        s = self.drain(self.only(s, lambda a: a['kind'] == 'activate'))
        self.assertEqual(len(s.players[0].hand), 1)
        s = self.scen(boards=[[{'card': 'Chief - Seasoned Tracker', 'dry': False}], []], decks=[['Cetus - Mighty Serpent'], []])
        self.assertEqual([a for a in self.acts(s) if a['kind'] == 'activate'], [])  # exert cost needs a dry character

    def test_chief_bogo_calling_the_shots_no_damage_during_your_turn_rule_6_1_13_1(self):
        s = self.scen(boards=[['Chief Bogo - Calling the Shots'], [{'card': 'Cetus - Mighty Serpent', 'ready': False}]])
        s = self.drain(self.only(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual((self.perm(s, 0, 'Chief Bogo - Calling the Shots').damage, s.players[1].board[0].damage), (0, 4))
        s = self.scen(hands=[['Fire the Cannons!'], []], boards=[['Chief Bogo - Calling the Shots'], ['Cetus - Mighty Serpent']], ink=(1, 0))
        s = self.drain(self.step(self.play(s, 'Fire the Cannons!'), {'kind': 'resolve_action', 'target': 1}))
        self.assertEqual(self.perm(s, 0, 'Chief Bogo - Calling the Shots').damage, 0)
        s = self.scen(boards=[[{'card': 'Chief Bogo - Calling the Shots', 'ready': False}], ['Chef Louis - In Over His Head']])
        s.active = 1  # the opponent's turn: he can be dealt damage
        s = self.drain(self.only(s, lambda a: a['kind'] == 'challenge'))
        self.assertEqual(s.players[0].discard, [cid('Chief Bogo - Calling the Shots')])

    def test_chief_bogo_calling_the_shots_deputize_other_own_characters_are_detectives_rule_6_4(self):
        s = self.scen(boards=[['Chief Bogo - Calling the Shots', 'Card Soldiers - Full Deck'], ['Cetus - Mighty Serpent']])
        self.assertNotIn('Detective', self.e.classifications(s, self.perm(s, 0, 'Chief Bogo - Calling the Shots')))
        self.assertIn('Detective', self.e.classifications(s, self.perm(s, 0, 'Card Soldiers - Full Deck')))
        self.assertNotIn('Detective', self.e.classifications(s, self.perm(s, 1, 'Cetus - Mighty Serpent')))

    def test_chief_bogo_police_commissioner_may_move_to_hyperia_city_location_free_rule_6_1_4(self):
        s = self.scen(boards=[['Chief Bogo - Police Commissioner', 'Khan Stadium - State of the Art', 'Agrabah - Marketplace'], []])
        s = self.only(s, lambda a: a['kind'] == 'quest')
        self.assertIn({'kind': 'resolve', 'index': 0, 'skip': True}, self.acts(s))
        s = self.step(s, {'kind': 'resolve', 'index': 0, 'target': None})
        self.assertEqual(self.acts(s), [{'kind': 'vm_move_location', 'target': 2}])  # Hyperia City only
        s = self.drain(self.step(s, {'kind': 'vm_move_location', 'target': 2}))
        self.assertEqual((self.perm(s, 0, 'Chief Bogo - Police Commissioner').location, s.players[0].ready_ink), (2, 0))

    def test_chief_bogo_police_commissioner_stop_right_there_6_ink_until_your_next_turn_rule_1_5_3_and_6_1_13_3(self):
        s = self.scen(boards=[['Chief Bogo - Police Commissioner'], ['Cetus - Mighty Serpent']], ink=(5, 0))
        self.assertEqual([a for a in self.acts(s) if a['kind'] == 'activate'], [])  # 6 ink must be paid in full
        s = self.scen(boards=[[{'card': 'Chief Bogo - Police Commissioner', 'dry': False}], ['Cetus - Mighty Serpent', 'Aladdin - Prince Ali']],
                      decks=[['Woody - Waiting for a Friend'] * 3, ['Woody - Waiting for a Friend'] * 3], ink=(6, 0))
        s = self.only(s, lambda a: a['kind'] == 'activate')  # no exert in the cost: usable while drying
        self.assertEqual(self.acts(s), [{'kind': 'resolve_action', 'target': 2}])  # not the Ward character
        s = self.drain(self.step(s, {'kind': 'resolve_action', 'target': 2}))
        s = self.drain(self.step(s, {'kind': 'end'}))
        s.players[0].board[0].ready = False
        self.assertEqual([a['source'] for a in self.acts(s) if a['kind'] == 'challenge'], [3])  # Cetus can't
        s = self.drain(self.step(self.drain(self.step(s, {'kind': 'end'})), {'kind': 'end'}))
        s.players[0].board[0].ready = False
        self.assertEqual(sorted(a['source'] for a in self.acts(s) if a['kind'] == 'challenge'), [2, 3])  # ended

    def test_chief_powhatan_bodyguard_entry_choice_and_cannot_challenge_rule_1_2_2(self):
        s = self.scen(hands=[['Chief Powhatan - Protective Leader'], []], ink=(4, 0))
        self.assertEqual([a['exerted'] for a in self.acts(s) if a['kind'] == 'play'], [False, True])
        s = self.scen(boards=[['Chief Powhatan - Protective Leader'],
                              [{'card': 'Cetus - Mighty Serpent', 'ready': False}, 'Zootopia - Tundratown']])
        self.assertEqual([a for a in self.acts(s) if a.get('source') == 1], [{'kind': 'quest', 'source': 1}])


if __name__ == '__main__':
    unittest.main()
