"""Card-by-card rules re-audit, batch 00: the abilities the first pass could not verify.

Each test drives the lab's Python engine through Engine.scenario and pins only behaviour the
official rules (references/rules-2026-10.txt) decide. Known problems found by this re-audit are deliberately
not pinned (see data/reaudit-notes/00.json):
- Abby Park - Intense Fan: a matching card the player declined to take stayed on top (program on_decline 'top');
  the official reading of this "Otherwise" sends it to the bottom (decision 6), on main since lab 038222c (A11),
  and AbbyParkIntenseFan now pins it.
- Mulan - Elite Archer: the extra targets took the pre-Resist amount; the rules give the amount actually dealt
  (decision 5, engine-rs/docs/RULES-DECISIONS.md section 9), on main since 2204038, and still unpinned here.
- Goofy - Marley's Clumsy Spirit, Gosalyn Mallard - The Quiverwing Quack, Rama - Vigilant Father, Tigger - Hunny
  Barbarian: an already-ready character still got the "If you do" restriction (task ready-riders, RR-1); fixed in
  both engines by main 9a6b7fb (RULES-DECISIONS section 4), and still unpinned here.
- Little John - Sir Reginald: a mode with no legal choice was still offered (CO-1); decision 4 rules it out, on
  main since lab b98c20f (A09; rules_tests/test_port_a09.py pins it).
Morgana Macawber - Reformed Spellcaster as one of her own donors is not pinned here either; rules decision 3
(engine-rs/docs/RULES-DECISIONS.md section 7) decides it, and test_other_referents.py pins it on a synthetic card. Graveyard of Christmas Future with no card under it was listed here too; checkpoint 2 decision 2
(engine-rs/docs/RULES-DECISIONS.md section 6; 6.1.1, 6.1.5.1) decides it, and GraveyardOfChristmasFuture pins it.

Run from the lab root:
    python3 -B -m unittest audit_tests.test_reaudit_00

In the lab suite since checkpoint 2 (main a213a83). Notes here about engine errors and open
questions date from the audit (November 17-18, 2026); README.md in this folder lists what later
merges changed, every changed expectation and every expected failure.
"""
import unittest

from planner.match import engine_and_cards


class ReauditBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e, _ = engine_and_cards()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}

    GEESE = 'Abigail & Amelia - Gossiping Geese'          # vanilla cost 2, 2/2
    ABUELITA = 'Abuelita - Loving Grandmother'            # vanilla cost 3, 3/3
    CALLAGHAN = 'Abigail Callaghan - Seasoned Test Pilot'  # vanilla cost 5, 7/6

    def c(self, label):
        return self.by[label]

    def spec(self, label, **kw):
        return {'card': self.c(label), 'dry': True, **kw}

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0)):
        filler = [self.c(self.GEESE)] * 6
        hands = [[self.c(x) for x in h] for h in (hands or [[], []])]
        decks = [[self.c(x) for x in d] for d in decks] if decks else [filler, filler]
        return self.e.scenario(hands=hands, boards=boards or [[], []], decks=decks, ink=ink, lore=lore)

    def actions(self, s):
        return self.e.legal_actions(s)

    def kinds(self, s, *kinds):
        return [a for a in self.actions(s) if a['kind'] in kinds]

    def step(self, s, pred):
        matches = [a for a in self.actions(s) if pred(a)]
        self.assertTrue(matches, f'no legal action matches; legal: {self.actions(s)}')
        return self.e.step(s, matches[0])

    def play(self, s, label):
        hand = s.players[s.active].hand
        return self.step(s, lambda a: a['kind'] == 'play' and self.e.cards[hand[a['index']]]['label'] == label)

    def settle(self, s, pick=None):
        for _ in range(80):
            if not (s.bag or s.pending or s.selection or s.singing):
                return s
            options = self.actions(s)
            s = self.e.step(s, pick(options) if pick else options[0])
        self.fail('did not settle')

    @staticmethod
    def accept(options):
        return next((a for a in options if not a.get('skip') and a.get('accept') is not False), options[0])

    @staticmethod
    def decline(options):
        return next((a for a in options if a.get('skip') or a.get('accept') is False), options[0])

    def labels(self, cards):
        return [self.e.cards[cid]['label'] for cid in cards]

    def perm(self, s, uid):
        return self.e.find(s, uid)[1]

    def end_turn(self, s):
        return self.settle(self.e.step(s, {'kind': 'end'}))


class AbbyParkIntenseFan(ReauditBase):
    def test_dream_come_true_mandatory_reveal_may_take_a_match_else_bottom_and_taking_is_not_drawing(self):
        """6.1.14 / glossary reveal (mandatory, the card stays in the deck while revealed); 6.1.4 'you may'
        offered only for a Singer character or a song card; 'Otherwise' sends a non-match to the bottom with no
        choice; 1.12.3 putting it into the hand is not drawing. A declined match takes 'Otherwise' too, the
        bottom (decision 6, from the official Prophetic Vision ruling, 1.1.4; it used to stay on top)."""
        fan = 'Abby Park - Intense Fan'

        def played(top):
            s = self.scenario(hands=[[fan], []], decks=[[top, self.GEESE, self.ABUELITA], [self.GEESE]], ink=(4, 0))
            s = self.play(s, fan)
            self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'target': None}],
                             'the reveal is not optional: no skip')
            return self.e.step(s, self.actions(s)[0])

        for top in ('Alan-a-Dale - Loyal Bard', 'Akood et Emuti'):  # Singer 4 character; song
            s = played(top)
            self.assertEqual(sorted(a['kind'] for a in self.actions(s)), ['vm_reveal_decline', 'vm_reveal_take'])
            self.assertEqual(self.labels(s.players[0].deck)[0], top, 'revealing does not move the card')
            # Decision 6 (the official Prophetic Vision ruling, 1.1.4): a declined "may" takes "Otherwise".
            declined = self.settle(self.step(s, lambda a: a['kind'] == 'vm_reveal_decline'))
            self.assertEqual((self.labels(declined.players[0].deck), declined.players[0].hand),
                             ([self.GEESE, self.ABUELITA, top], []), 'a declined match goes to the bottom')
            s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_reveal_take'))
            self.assertEqual(self.labels(s.players[0].hand), [top])
            self.assertEqual(s.players[0].drawn, 0, '1.12.3: put into the hand is not a draw')
            self.assertEqual(self.labels(s.players[0].deck), [self.GEESE, self.ABUELITA])
        for top in (self.CALLAGHAN, 'Air Drop'):  # character without Singer; action that is not a song
            s = played(top)
            self.assertEqual(self.kinds(s, 'vm_reveal_take', 'vm_reveal_decline'), [], 'no choice for a non-match')
            s = self.settle(s)
            self.assertEqual(self.labels(s.players[0].deck), [self.GEESE, self.ABUELITA, top])
            self.assertEqual(s.players[0].hand, [])


class DoYouWantToBuildASnowman(ReauditBase):
    def test_song_cost_3_singers_need_ink_cost_3_or_singer_3_and_must_be_dry_and_ready(self):
        """5.4.4.2 and glossary 'sing': exert a character with ink cost 3 or more instead of paying 3 ink;
        8.11.1 Singer N counts as cost N; 5.1.1.11 a drying character can't exert; 8.7.4 Reckless can sing;
        only your own characters; 1.5.5.1 singing is an alternate cost, so no ink is spent."""
        snow = 'Do You Want to Build A Snowman?'

        def options(board, ink=0, opponent=()):
            s = self.scenario(hands=[[snow], []], boards=[board, list(opponent)], ink=(ink, 0))
            return s, self.kinds(s, 'sing', 'play', 'begin_singing')

        sing = [{'kind': 'sing', 'index': 0, 'source': 1}]
        self.assertEqual(options([self.spec(self.ABUELITA)])[1], sing)                       # cost 3
        self.assertEqual(options([self.spec('Alan-a-Dale - Loyal Bard')])[1], sing)          # cost 2, Singer 4
        self.assertEqual(options([self.spec('Tigger - Hunny Barbarian')])[1], sing)          # cost 4, Reckless
        self.assertEqual(options([self.spec(self.GEESE)])[1], [])                            # cost 2
        self.assertEqual(options([self.spec(self.ABUELITA, dry=False)])[1], [])              # drying
        self.assertEqual(options([self.spec(self.ABUELITA, ready=False)])[1], [])            # exerted
        self.assertEqual(options([], opponent=[self.spec(self.ABUELITA)])[1], [])            # not yours
        self.assertEqual(options([], ink=3)[1], [{'kind': 'play', 'index': 0, 'exerted': False}])
        self.assertEqual(options([], ink=2)[1], [])
        # Atlantica - Concert Hall: "Characters count as having +2 cost to sing songs while here" (card text,
        # 8.11.3): a cost-1 character there counts as 3; away from it, it can't sing this song.
        atlantica, one = 'Atlantica - Concert Hall', 'Big Nose - Lovesick Poet'
        self.assertEqual(self.e.cards[self.c(one)]['cost'], 1)
        self.assertEqual(options([{'card': self.c(atlantica)}, self.spec(one, location=1)])[1],
                         [{'kind': 'sing', 'index': 0, 'source': 2}])
        self.assertEqual(options([{'card': self.c(atlantica)}, self.spec(one)])[1], [])

        s, _ = options([self.spec(self.ABUELITA)], ink=3, opponent=[self.spec(self.GEESE)])
        s = self.step(s, lambda a: a['kind'] == 'sing')
        self.assertFalse(self.perm(s, 1).ready, 'the singer is exerted')
        self.assertEqual(s.players[0].ready_ink, 3, 'no ink is paid when singing')
        s = self.settle(s)
        self.assertEqual(self.labels(s.players[0].discard), [snow], 'the song resolved and went to the discard')


class GoofyMarleysClumsySpirit(ReauditBase):
    def test_prepare_yourself_readies_any_chosen_exerted_character_who_cant_quest_until_the_turn_ends(self):
        """6.1.4 may; 'chosen character' of either player, not an opposing Ward (8.15.1); 6.1.5.1 'If you do'
        with an exerted target; 6.1.13.4 'for the rest of this turn'. The already-ready case is NOT pinned (RR-1, fixed since main 9a6b7fb)."""
        goofy = "Goofy - Marley's Clumsy Spirit"
        s = self.scenario(hands=[[goofy], []], ink=(5, 0),
                          boards=[[self.spec(self.CALLAGHAN, ready=False)],
                                  [self.spec(self.ABUELITA, ready=False), self.spec('Aladdin - Prince Ali', ready=False)]])
        s = self.play(s, goofy)
        self.assertEqual(sorted(a['target'] for a in self.actions(s) if not a.get('skip')), [1, 2, 4],
                         'own Callaghan, opposing Abuelita, Goofy himself; not the opposing Ward Aladdin')
        declined = self.settle(s, self.decline)
        self.assertFalse(self.perm(declined, 1).ready)
        own = self.settle(self.step(s, lambda a: a.get('target') == 1))
        self.assertTrue(self.perm(own, 1).ready)
        self.assertEqual(sorted(a['target'] for a in self.actions(own) if a.get('source') == 1 and a['kind'] == 'challenge'),
                         [2, 3], 'readied: may challenge Abuelita or the Ward Aladdin (8.15.1 allows challenges)')
        self.assertNotIn({'kind': 'quest', 'source': 1}, self.actions(own), 'but may not quest')
        opposing = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertTrue(self.perm(opposing, 2).ready)
        their_turn = self.end_turn(opposing)
        self.assertIn({'kind': 'quest', 'source': 2}, self.actions(their_turn), 'the restriction ended with the turn')


class GosalynQuiverwingQuack(ReauditBase):
    def test_heroic_intervention_cost_2_or_less_readied_character_cant_quest_or_challenge_this_turn(self):
        """'chosen character with cost 2 or less' (printed ink cost; 3 is excluded); 6.1.5.1 'If you do'
        with an exerted target; 'can't quest or challenge for the rest of this turn' (6.1.13.4).
        The already-ready case is NOT pinned (RR-1, fixed since main 9a6b7fb)."""
        gosalyn = 'Gosalyn Mallard - The Quiverwing Quack'
        s = self.scenario(hands=[[gosalyn], []], ink=(2, 0),
                          boards=[[self.spec(self.GEESE, ready=False), self.spec(self.ABUELITA, ready=False)],
                                  [self.spec(self.GEESE, ready=False)]])
        s = self.play(s, gosalyn)
        self.assertEqual(sorted(a['target'] for a in self.actions(s) if not a.get('skip')), [1, 3, 4],
                         'the two cost-2 Geese and Gosalyn herself; not the cost-3 Abuelita')
        s = self.settle(self.step(s, lambda a: a.get('target') == 1))
        self.assertTrue(self.perm(s, 1).ready)
        self.assertEqual([a for a in self.actions(s) if a.get('source') == 1], [], 'no quest, no challenge')
        s = self.end_turn(self.end_turn(s))
        self.assertIn({'kind': 'quest', 'source': 1}, self.actions(s), 'next turn the restriction is gone')


class GraveyardOfChristmasFuture(ReauditBase):
    def test_another_chance_location_lore_then_may_take_the_cards_under_then_banish(self):
        """3.2.2.2 the location's lore comes first, then 'At the start of your turn' triggers (3.2.2.3), then the
        draw (3.2.3); 6.1.4 may; cards from under it go to the hand without being drawn (1.12.3); 'If you do,
        banish this location'; a character there is no longer at a location; nothing at the opponent's turn
        start. The zero-cards-under edge is pinned below (decision 2)."""
        graveyard = 'Graveyard of Christmas Future - Lonely Resting Place'

        def start_of_turn():
            s = self.scenario(boards=[[{**self.spec(graveyard), 'under': [{'card': self.c(self.ABUELITA), 'faceup': False},
                                                                       {'card': self.c('Air Drop'), 'faceup': False}]},
                                       self.spec(self.GEESE, location=1)], []],
                              decks=[[self.CALLAGHAN, self.GEESE], [self.GEESE] * 3])
            s.active = 1
            s = self.e.step(s, {'kind': 'end'})
            self.assertEqual((s.players[0].lore, s.players[0].hand), (1, []))
            self.assertEqual(len(self.actions(s)), 2, 'accept or decline')
            return s

        s = self.settle(start_of_turn(), self.accept)
        self.assertEqual(self.labels(s.players[0].hand), [self.ABUELITA, 'Air Drop', self.CALLAGHAN])
        self.assertEqual(s.players[0].drawn, 1, 'only the draw step drew')
        self.assertEqual(self.labels(s.players[0].discard), [graveyard])
        self.assertIsNone(self.perm(s, 2).location)
        s = self.settle(start_of_turn(), self.decline)
        self.assertEqual(len(self.perm(s, 1).under), 2)
        self.assertEqual(self.labels(s.players[0].hand), [self.CALLAGHAN])

        s = self.scenario(boards=[[{**self.spec(graveyard), 'under': [{'card': self.c(self.ABUELITA), 'faceup': False}]}], []])
        s = self.e.step(s, {'kind': 'end'})  # the opponent's turn starts: "your turn" only
        self.assertEqual((s.active, bool(s.bag or s.pending)), (1, False))

    def test_another_chance_with_no_card_under_it_moves_nothing_and_the_location_stays(self):
        """Decision 2 (engine-rs/docs/RULES-DECISIONS.md section 6): with no card under the location, 'put all
        cards from under this location into your hand' moves no card. That effect resolved with no effect, so [A]
        didn't happen (6.1.1), 'If you do' is not met (6.1.5.1) and the location is not banished: accepting ends
        as declining does. The glossary's exception ('discard', verb: a hand with 0 cards can be discarded) is
        made for 'discard your hand' only."""
        graveyard = 'Graveyard of Christmas Future - Lonely Resting Place'
        for pick in (self.accept, self.decline):
            s = self.scenario(boards=[[self.spec(graveyard), self.spec(self.GEESE, location=1)], []],
                              decks=[[self.CALLAGHAN, self.GEESE], [self.GEESE] * 3])
            s.active = 1
            s = self.e.step(s, {'kind': 'end'})
            self.assertEqual(len(self.actions(s)), 2, 'accept or decline')
            s = self.settle(s, pick)
            self.assertEqual(self.labels(s.players[0].hand), [self.CALLAGHAN], 'only the draw step drew')
            self.assertEqual(s.players[0].discard, [], 'not banished')
            self.assertEqual(self.labels([self.perm(s, 1).card]), [graveyard])
            self.assertEqual(self.perm(s, 2).location, 1, 'the character there is still at the location')


class LittleJohnSirReginald(ReauditBase):
    def test_what_a_beautiful_brawl_resist_2_this_turn_or_2_damage_to_a_villain(self):
        """Mandatory choose-one with a legal choice in each mode; Resist +2 reduces challenge damage (8.8.1,
        4.6.6.1) only this turn (6.1.13.4); 'Deal 2 damage to chosen Villain character'. The mode-with-no-legal-
        choice case is NOT pinned here (CO-1: decided by decision 4, fixed since lab b98c20f, A09)."""
        john, gosalyn, heron = 'Little John - Sir Reginald', 'Gosalyn Mallard - The Quiverwing Quack', 'Black Heron - Real Bad Egg'

        def played():
            s = self.scenario(hands=[[john], []], ink=(2, 0), boards=[[self.spec(gosalyn)], [self.spec(heron, ready=False)]])
            s = self.play(s, john)
            s = self.e.step(s, self.actions(s)[0])
            self.assertEqual(self.actions(s), [{'kind': 'vm_branch', 'index': 0}, {'kind': 'vm_branch', 'index': 1}])
            return s

        s = self.step(played(), lambda a: a['kind'] == 'vm_branch' and a['index'] == 0)
        self.assertEqual(self.actions(s), [{'kind': 'vm_target', 'target': 1}], 'Hero: Gosalyn only')
        s = self.settle(self.step(s, lambda a: a.get('target') == 1))
        s = self.settle(self.step(s, lambda a: a['kind'] == 'challenge' and a['source'] == 1))
        self.assertEqual(self.perm(s, 1).damage, 1, "Black Heron's 3 reduced by Resist +2")
        s = self.end_turn(self.end_turn(s))
        self.assertNotIn('Resist', self.e.keywords(s, self.perm(s, 1)), 'Resist +2 ended with that turn')

        s = self.step(played(), lambda a: a['kind'] == 'vm_branch' and a['index'] == 1)
        self.assertEqual(self.actions(s), [{'kind': 'vm_target', 'target': 2}], 'Villain: Black Heron only')
        s = self.settle(self.step(s, lambda a: a.get('target') == 2))
        self.assertEqual(self.perm(s, 2).damage, 2)


class MorganaReformedSpellcaster(ReauditBase):
    def test_just_for_you_moves_1_from_each_other_damaged_character_to_a_chosen_opponent_resist_ignored(self):
        """6.1.4 may; the recipient is a chosen opposing character, never an opposing Ward (8.15.1); every other
        damaged character of either player gives 1, Ward included (8.15.2: no choice); 1.9.2.4 a move is remove +
        put, and 8.8.3 Resist doesn't reduce moved damage. Morgana as her own donor is NOT pinned here (rules decision 3, RULES-DECISIONS section 7, decides she donates)."""
        morgana, maudie, ali = 'Morgana Macawber - Reformed Spellcaster', 'Maudie - Exasperated Nursemaid', 'Aladdin - Prince Ali'

        def played():
            s = self.scenario(hands=[[morgana], []], ink=(6, 0),
                              boards=[[self.spec(self.GEESE, damage=1), self.spec(self.ABUELITA, damage=2)],
                                      [self.spec(maudie), self.spec(ali, damage=1), self.spec(self.CALLAGHAN, damage=3)]])
            return self.play(s, morgana)

        declined = self.settle(played(), self.decline)
        self.assertEqual([b.damage for p in declined.players for b in p.board], [1, 2, 0, 0, 1, 3])
        s = self.e.step(played(), self.accept(self.actions(played())))
        self.assertEqual(self.actions(s), [{'kind': 'vm_damage_move_target', 'target': 3},
                                           {'kind': 'vm_damage_move_target', 'target': 5}], 'Maudie or Callaghan')
        s = self.settle(self.step(s, lambda a: a.get('target') == 3))
        damage = {b.uid: b.damage for p in s.players for b in p.board}
        self.assertEqual(damage, {1: 0, 2: 1, 3: 4, 4: 0, 5: 2, 6: 0}, 'Maudie (Resist +1) takes all 4 moved')


class MulanEliteArcher(ReauditBase):
    def test_triple_shot_up_to_2_other_chosen_characters_take_the_damage_she_dealt(self):
        """Without damage modifiers the amount dealt is her strength (1.9.4, 4.6.6.1): the extra targets take 2.
        6.1.6 'other' (not Mulan, not the character she damaged), 6.1.3 up to 2 distinct (0 allowed), opposing Ward
        excluded (8.15.1), own characters allowed. The Resist case (amount after modifiers, decision 5, main 2204038) is NOT pinned."""
        mulan, ali = 'Mulan - Elite Archer', 'Aladdin - Prince Ali'

        def challenged():
            s = self.scenario(boards=[[self.spec(mulan), self.spec(self.ABUELITA)],
                                      [self.spec(self.GEESE, ready=False), self.spec(self.CALLAGHAN), self.spec(ali)]])
            s = self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 3)
            return self.e.step(s, self.actions(s)[0])

        s = challenged()
        self.assertEqual(self.actions(s), [{'kind': 'vm_damage_finish'}, {'kind': 'vm_damage_choose', 'target': 2},
                                           {'kind': 'vm_damage_choose', 'target': 4}])
        s = self.step(s, lambda a: a.get('target') == 2)
        self.assertEqual(self.actions(s), [{'kind': 'vm_damage_finish'}, {'kind': 'vm_damage_choose', 'target': 4}])
        s = self.settle(self.step(s, lambda a: a.get('target') == 4))
        self.assertEqual((self.perm(s, 2).damage, self.perm(s, 4).damage, self.perm(s, 5).damage), (2, 2, 0))
        self.assertEqual(self.labels(s.players[1].discard), [self.GEESE])
        s = self.settle(self.step(challenged(), lambda a: a['kind'] == 'vm_damage_finish'))
        self.assertEqual((self.perm(s, 2).damage, self.perm(s, 4).damage), (0, 0), 'up to 2 includes none')


class RamaVigilantFather(ReauditBase):
    def test_protection_of_the_pack_another_5_strength_character_you_play_may_ready_him_then_no_quest(self):
        """Trigger: you play another character with 5 ¤ or more (not Rama himself, not a 3 ¤ one, not the
        opponent's play); 6.1.4 may; 6.1.5.1 with an exerted Rama: readied, may challenge, can't quest this
        turn. The already-ready case is NOT pinned (RR-1, fixed since main 9a6b7fb)."""
        rama = 'Rama - Vigilant Father'
        s = self.play(self.scenario(hands=[[rama], []], ink=(6, 0)), rama)
        self.assertFalse(s.bag or s.pending, 'Rama is not "another" character')

        def board():
            return [[self.spec(rama, ready=False)], [self.spec(self.ABUELITA, ready=False)]]

        s = self.play(self.scenario(hands=[[self.ABUELITA], []], ink=(3, 0), boards=board()), self.ABUELITA)
        self.assertFalse(s.bag or s.pending, '3 strength does not trigger')
        s = self.scenario(hands=[[], [self.CALLAGHAN]], ink=(0, 5), boards=board())
        s.active = 1
        s = self.play(s, self.CALLAGHAN)
        self.assertFalse(s.bag or s.pending, 'only characters you play')

        s = self.play(self.scenario(hands=[[self.CALLAGHAN], []], ink=(5, 0), boards=board()), self.CALLAGHAN)
        self.assertFalse(self.perm(self.settle(s, self.decline), 1).ready)
        s = self.settle(s, self.accept)
        self.assertTrue(self.perm(s, 1).ready)
        self.assertEqual([a['kind'] for a in self.actions(s) if a.get('source') == 1], ['challenge'])


class TiggerHunnyBarbarian(ReauditBase):
    def test_protective_charge_once_per_turn_ready_a_chosen_hunny_character_when_he_challenges_a_character(self):
        """'whenever this character challenges another character': not a location (4.6.8); 6.1.4 may; chosen
        Hunny character (Tigger himself is Hunny); readied mid-challenge he stays in it, then Reckless (8.7.3)
        keeps the turn from ending while he can challenge; 6.1.13.2 the second trigger that turn resolves with no
        effect. The already-ready case is NOT pinned (RR-1, fixed since main 9a6b7fb)."""
        tigger, piglet, graveyard = 'Tigger - Hunny Barbarian', 'Piglet - Hunny Mage Apprentice', 'Graveyard of Christmas Future - Lonely Resting Place'
        s = self.scenario(boards=[[self.spec(tigger), self.spec(piglet, ready=False)],
                                  [self.spec(self.GEESE, ready=False), self.spec(self.GEESE, ready=False), self.spec(graveyard)]])
        s = self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 3)
        self.assertEqual(sorted(a.get('target') or 0 for a in self.actions(s)), [0, 1, 2], 'Tigger, Piglet, or decline')
        s = self.settle(self.step(s, lambda a: a.get('target') == 1))
        self.assertTrue(self.perm(s, 1).ready)
        self.assertEqual(self.labels(s.players[1].discard), [self.GEESE], 'the challenge went on after the ready')
        self.assertEqual(self.kinds(s, 'end', 'quest'), [], 'Reckless: no end while he can challenge; no quest')
        s = self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 4)
        self.assertEqual(self.actions(s), [{'kind': 'resolve', 'index': 0, 'limit_reached': True}])

        s = self.scenario(boards=[[self.spec(tigger), self.spec(piglet, ready=False)], [self.spec(graveyard)]])
        s = self.step(s, lambda a: a['kind'] == 'challenge' and a['target'] == 3)
        self.assertFalse(s.bag or s.pending, 'a location is not a character')


if __name__ == '__main__':
    unittest.main()
