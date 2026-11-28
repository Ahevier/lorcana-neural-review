"""Fix unit temporary_shift_python (known issue A40): a Temporary Shift return belongs to that play of the card.

Rule 8.10.8.5: Temporary Shift means "... If you do, put this card on top of another character you have
in play with the same name. At the end of your turn, if this card is in play, remove all damage from it
and return only that card to your hand." Each Temporary Shift play creates that delayed triggered
ability (6.2.7.2) for the card as it was played; its "if this card is in play" is checked as it
resolves (6.2.4). Rule 7.1.6: "If a card enters any other zone from play, all gained effects, damage,
and other gained characteristics are removed, and that card becomes a new card." Rule 6.1.11.1: "If
the card referenced by 'that' has changed zones, the part of the effect checking that zone for 'that'
card fails and resolves with no effect". So a Temporary card that left play that turn (Super
Relocation Program returned it to hand) and was played again is a new card: the first play's return
finds nothing and does nothing. Only a new Temporary Shift play makes a new return. The official
Attack of the Vine ruling (1.1.4; references/attack-of-the-vine-set-notes.txt, Temporary Shift
section) keeps a Temporary card that never left play returning from the middle of its stack, with the
damage removed from the stack's top character.

Python keyed the return on the physical card alone (shift_rules.py `perform_variant_shift`,
`resolve_temporary_return`), so it found the replayed card and sent it back to hand. Real catalog
cards; rules references are to references/rules-2026-10.txt.
"""
import unittest


class TemporaryReturnChecks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.fierce=cls.by['Grandma Wu - Fierce Red Panda']    # cost 7, Temporary Shift 4, Red Panda
        cls.wise=cls.by['Grandma Wu - Wise Grandmother']      # cost 3, Red Panda
        cls.relocation=cls.by['Super Relocation Program']     # cost 4: "Return chosen character of yours to your hand."
        cls.sun_yee=cls.by['Sun Yee - Red Panda Spirit']      # Temporary Red Panda Shift 2
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s,kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind']==kind]

    def settle(self,s):
        for _ in range(60):
            if not (s.selection or s.bag or s.pending):
                return s
            s=self.e.step(s,self.acts(s)[0])
        self.fail('did not settle')

    def scenario(self,hand,board,ink):
        return self.e.scenario(hands=[hand,[]],boards=[board,[]],decks=[[self.filler]*6,[self.filler]*6],ink=(ink,0))

    def from_hand(self,s,card,kind,**match):
        """Play `card` from the active player's hand by an action of `kind` (play or shift_variant)."""
        hand=s.players[s.active].hand
        for a in self.acts(s,kind):
            if hand[a['index']]==card and not a.get('exerted') and all(a.get(k)==v for k,v in match.items()):
                return self.e.step(s,a)
        self.fail(f'no {kind} of {self.e.cards[card]["label"]} {match} in {self.acts(s)}')

    def relocate(self,s,uid):
        """Super Relocation Program returns the character (the whole stack, 8.10.7) `uid` to hand."""
        s=self.from_hand(s,self.relocation,'play')
        for _ in range(5):
            chosen=[a for a in self.acts(s) if a.get('target')==uid]
            if chosen:
                return self.settle(self.e.step(s,chosen[0]))
            s=self.e.step(s,self.acts(s)[0])
        self.fail('Super Relocation Program offered no choice of the stack')

    def board(self,s):
        return [(b.card,[u['card'] for u in b.under]) for b in s.players[0].board]

    def test_fierce_red_panda_replayed_for_her_ink_cost_stays_in_play(self):
        """Grandma Wu - Fierce Red Panda Temporary-shifted onto Grandma Wu - Wise Grandmother, then
        Super Relocation Program returns the stack to hand and she is played again for her ink cost 7.
        She is a new card (7.1.6): the first play's return checks for a card no longer in play and
        does nothing (6.1.11.1, 6.2.4, 8.10.8.5), so at the end of the turn she stays in play."""
        s=self.scenario([self.fierce,self.relocation],[{'card':self.wise,'dry':True}],4+4+7)
        stack=s.players[0].board[0].uid
        s=self.settle(self.from_hand(s,self.fierce,'shift_variant',source=stack))
        self.assertEqual(self.board(s),[(self.fierce,[self.wise])])
        s=self.relocate(s,stack)
        self.assertEqual((sorted(s.players[0].hand),s.players[0].board),(sorted([self.fierce,self.wise]),[]))
        s=self.settle(self.from_hand(s,self.fierce,'play'))
        self.assertEqual(self.board(s),[(self.fierce,[])])
        s=self.settle(self.e.step(s,{'kind':'end'}))
        self.assertEqual(s.active,1)
        self.assertEqual(self.board(s),[(self.fierce,[])],'the replayed Fierce Red Panda is a new card: no return')
        self.assertEqual(sorted(s.players[0].hand),[self.wise])

    def test_fierce_red_panda_temporary_shifted_again_returns_once_by_the_new_play(self):
        """The same, but after Super Relocation Program she is Temporary-shifted again onto a replayed
        Wise Grandmother. Two returns wait for the end of the turn (8.10.8.5, 6.2.7.2); the first play's
        return refers to a card that left play (7.1.6, 6.1.11.1) and resolves with no effect even when
        it resolves first; the new play's return sends her back. She returns once, Wise Grandmother stays."""
        s=self.scenario([self.fierce,self.relocation],[{'card':self.wise,'dry':True}],4+4+3+4)
        first=s.players[0].board[0].uid
        s=self.settle(self.from_hand(s,self.fierce,'shift_variant',source=first))
        s=self.relocate(s,first)
        s=self.settle(self.from_hand(s,self.wise,'play'))
        second=s.players[0].board[0].uid
        self.assertNotEqual(second,first)
        s=self.settle(self.from_hand(s,self.fierce,'shift_variant',source=second))
        self.assertEqual(self.board(s),[(self.fierce,[self.wise])])
        s=self.e.step(s,{'kind':'end'})
        returns=[a for a in self.acts(s,'resolve') if s.bag[a['index']]['effect']['operations'][0].get('op')=='temporary_return']
        self.assertEqual(sorted(s.bag[a['index']]['source'] for a in returns),sorted([first,second]))
        stale=next(a for a in returns if s.bag[a['index']]['source']==first)
        s=self.e.step(s,stale)
        self.assertEqual(self.board(s),[(self.fierce,[self.wise])],'the first play\'s return finds no card: she left play since')
        s=self.settle(s)
        self.assertEqual(s.active,1)
        self.assertEqual(self.board(s),[(self.wise,[])])
        self.assertEqual(s.players[0].hand,[self.fierce],'returned once, by the new play\'s return')

    def test_covered_fierce_red_panda_still_returns_from_the_middle_of_the_stack(self):
        """Control (passes before and after the fix): Fierce Red Panda Temporary-shifted onto a damaged
        Wise Grandmother, then Sun Yee - Red Panda Spirit Temporary-Red-Panda-shifted onto her. She never
        left play, so her return finds her in the middle of the stack: she goes to hand and the damage is
        removed from the top character (official Attack of the Vine ruling, 1.1.4; 8.10.8.5). In Core only
        Temporary cards can be shifted onto these Red Pandas."""
        s=self.scenario([self.fierce,self.sun_yee],[{'card':self.wise,'dry':True,'damage':2}],4+2)
        stack=s.players[0].board[0].uid
        fierce=s.players[0].hand[0].instance
        s=self.settle(self.from_hand(s,self.fierce,'shift_variant',source=stack))
        s=self.settle(self.from_hand(s,self.sun_yee,'shift_variant',source=stack))
        self.assertEqual((self.board(s),s.players[0].board[0].damage),([(self.sun_yee,[self.fierce,self.wise])],2))
        s=self.e.step(s,{'kind':'end'})
        middle=next(a for a in self.acts(s,'resolve') if s.bag[a['index']]['effect']['operations'][0].get('source_instance')==fierce)
        s=self.e.step(s,middle)
        self.assertEqual((self.board(s),s.players[0].board[0].damage),([(self.sun_yee,[self.wise])],0))
        self.assertEqual(s.players[0].hand,[self.fierce])
        s=self.settle(s)
        self.assertEqual(self.board(s),[(self.wise,[])])
        self.assertEqual(sorted(s.players[0].hand),sorted([self.fierce,self.sun_yee]))


if __name__=='__main__':
    unittest.main()
