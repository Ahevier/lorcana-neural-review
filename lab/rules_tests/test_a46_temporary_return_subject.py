"""Fix unit a46_temporary_return_subject (known issue A46): "them" is the returned Temporary Shift card,
never the card its return uncovers.

Rules references are to references/rules-2026-10.txt; card text is the cards' current text (1.1.5).
Mirabel Madrigal - Family Guardian, MIRACULOUS PROTECTION: "Whenever you remove damage from one of your
characters, you may ready them. If you do, they can't quest or challenge for the rest of this turn."
"Them" is the character the damage was removed from (6.1.11). Temporary Shift (8.10.8.5) ends: "At the end
of your turn, if this card is in play, remove all damage from it and return only that card to your hand."
The character is the Temporary card on top of its stack; the card under it isn't in play (5.1.1.5,
5.1.1.8), so it was never the damaged character. Once the Temporary card is in the hand it is a new card
(7.1.6), and "ready them" looks for a card that isn't in play: it does nothing (6.1.11.1).

resolution.py `_run_program_steps` took `ref: event_subject` as the event's uid alone, and the stack keeps
its uid when the Temporary card returns (shift_rules.py `resolve_temporary_return` bumps only its
generation), so the uncovered card was readied and restricted. It now checks that the event's card
(`event_instance`) is still in that stack, on top or under a card shifted onto it since: a Shift keeps the
subject (8.10.5). And it must be that card in the stay it had at the event (`event_stay`): the same
physical card played back onto the stack since (returned, discarded by BOTTOMLESS PIT, played back from
the discard by FRESH START) has changed zones, so it is a new card (7.1.6) and not "them" (6.1.11.1).

Copies of one Temporary card in one stack each have their own return (6.2.7.2), and the player picks which
resolves first (7.7.4.2). A covered copy returns from the middle of the stack and the damage removed is the
top character's (the official Attack of the Vine ruling, 1.1.4), so with the covered copy's return first
"them" is the copy on top, which stays in play: only the event's own card leaving ends the subject, never
another copy of it. Real catalog cards.
"""
import unittest


class TemporaryReturnSubjectChecks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.guardian=cls.by['Mirabel Madrigal - Family Guardian']
        cls.vocalist=cls.by['Meilin Lee - Lead Vocalist']          # cost 1, Red Panda
        cls.popular=cls.by['Meilin Lee - Popular Red Panda']       # Temporary Shift 3
        cls.sun_yee=cls.by['Sun Yee - Red Panda Spirit']           # Temporary Red Panda Shift 2
        cls.wise=cls.by['Grandma Wu - Wise Grandmother']           # cost 3, Red Panda
        cls.fierce=cls.by['Grandma Wu - Fierce Red Panda']         # Temporary Shift 4
        cls.proud=cls.by['Ming Lee - Proud Parent']                # cost 3
        cls.giant=cls.by['Ming Lee - Giant Red Panda']             # Temporary Shift 7
        cls.pair=cls.by['Rapunzel & Flynn Rider - Unlikely Pair']  # Shift 3, CLEVER SWAP, FRESH START
        cls.casa=cls.by['Casa Madrigal - Courtyard']               # location, move cost 1, HEALING HOME
        cls.meeko=cls.by['Meeko - Skittish Scrounger']             # cost 1, BOTTOMLESS PIT
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s,kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind']==kind]

    def settle(self,s):
        """Resolve everything pending, saying yes to every "you may"."""
        for _ in range(60):
            if not (s.selection or s.bag or s.pending):
                return s
            acts=self.acts(s)
            s=self.e.step(s,next(a for a in acts if a.get('accept') is not False and not a.get('skip')))
        self.fail('did not settle')

    def from_hand(self,s,card,source):
        """Temporary-shift `card` from the active player's hand onto the stack `source`."""
        hand=s.players[s.active].hand
        for a in self.acts(s,'shift_variant'):
            if hand[a['index']]==card and a.get('source')==source and not a.get('exerted'):
                return self.settle(self.e.step(s,a))
        self.fail(f'no Temporary Shift of {self.e.cards[card]["label"]} onto {source}')

    def stack(self,s,uid):
        return self.e.find(s,uid)[1]

    def text(self,s,a):
        return s.bag[a['index']]['effect'].get('source_text','') if a['kind']=='resolve' else ''

    def returning(self,s,instance):
        """The bag action resolving the Temporary Shift return of the card `instance` (8.10.8.5)."""
        found=[a for a in self.acts(s,'resolve')
               if s.bag[a['index']]['effect']['operations'][0].get('op')=='temporary_return'
               and s.bag[a['index']]['effect']['operations'][0].get('source_instance')==instance]
        self.assertEqual(len(found),1,'one return for that card')
        return found[0]

    def protection(self,s):
        """MIRACULOUS PROTECTION in the bag, answered yes ("you may ready them")."""
        found=[a for a in self.acts(s,'resolve') if self.text(s,a).startswith('MIRACULOUS PROTECTION') and not a.get('skip')]
        self.assertEqual(len(found),1,'MIRACULOUS PROTECTION waits in the bag')
        return found[0]

    def temporary_on_exerted(self,temp,base,ink,hand,spare=False,others=()):
        """Mirabel Madrigal - Family Guardian in play; `temp` Temporary-shifted onto an exerted `base`
        enters exerted (8.10.2). With `spare`, a second stack: Sun Yee - Red Panda Spirit (one more in
        `hand`, 2 more ink) Temporary-shifted onto a ready Meilin Lee - Lead Vocalist, whose own return
        at the end of the turn removes no damage (8.10.8.5) and still waits once MIRACULOUS PROTECTION has
        resolved, so the watched stack can be looked at as it left it, before the turn ends. `others`: more
        board rows. Returns the state, the stack's uid and the hand's card instances."""
        board=[{'card':self.guardian,'dry':True},{'card':base,'dry':True,'ready':False}]
        board+=[{'card':self.vocalist,'dry':True}] if spare else []
        s=self.e.scenario(hands=[list(hand),[]],boards=[board+list(others),[]],
                          decks=[[self.filler]*6,[self.filler]*6],ink=(ink,0))
        uid=s.players[0].board[1].uid
        instances=[c.instance for c in s.players[0].hand]
        s=self.from_hand(s,temp,uid)
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.ready),(temp,False),'shifted onto an exerted character, it enters exerted (8.10.2)')
        if spare:
            v=s.players[0].board[2].uid
            s=self.from_hand(s,self.sun_yee,v)
            self.assertEqual(self.stack(s,v).card,self.sun_yee)
        return s,uid,instances

    def test_mirabel_readies_nothing_once_the_temporary_card_has_returned(self):
        """Each Core Temporary Shift card, damaged on an exerted character, returns at the end of the
        turn (8.10.8.5). Removing its damage triggers MIRACULOUS PROTECTION (a removal by its player,
        1.9.2.3), and the player says yes. "Them" is the returned card, a new card in the hand (7.1.6),
        so nothing is readied (6.1.11, 6.1.11.1); the card it uncovers wasn't the damaged character
        (5.1.1.5, 5.1.1.8) and stays exerted. With nothing readied, "If you do" doesn't follow (6.1.5.1):
        nothing is restricted either, looked at while a spare stack's return still waits, before the
        turn ends. Python readied it and restricted it."""
        for temp,base,ink in ((self.popular,self.vocalist,3),(self.sun_yee,self.vocalist,2),
                              (self.fierce,self.wise,4),(self.giant,self.proud,7)):
            name=self.e.cards[temp]['label']
            with self.subTest(temp=name):
                s,uid,_=self.temporary_on_exerted(temp,base,ink+2,[temp,self.sun_yee],spare=True)
                instance,spare=self.stack(s,uid).card.instance,s.players[0].board[2].card.instance
                self.stack(s,uid).damage=2
                s=self.e.step(s,{'kind':'end'})
                s=self.e.step(s,self.returning(s,instance))
                b=self.stack(s,uid)
                self.assertEqual((b.card,b.damage,b.ready),(base,0,False),'only the Temporary card returned, its damage removed')
                self.assertEqual(s.players[0].hand,[temp])
                s=self.e.step(s,self.protection(s))
                b=self.stack(s,uid)
                self.assertEqual((b.card,b.ready,b.no_quest,b.no_challenge),(base,False,False,False),
                                 "'ready them' found no card in play (6.1.11.1): the base stays exerted, and nothing is restricted (6.1.5.1)")
                self.returning(s,spare)  # the spare stack's return still waits: the turn hasn't ended
                s=self.settle(s)
                self.assertEqual(s.active,1,"player 0's turn ended")
                b=self.stack(s,uid)
                self.assertEqual((b.card,b.ready),(base,False),'the base stays exerted')
                self.assertEqual(sorted(s.players[0].hand),sorted([temp,self.sun_yee]))

    def test_the_same_card_played_back_onto_the_stack_is_not_them(self):
        """A damaged Meilin Lee - Popular Red Panda Temporary-shifted onto an exerted Meilin Lee - Lead
        Vocalist; Meeko - Skittish Scrounger is exerted and Rapunzel & Flynn Rider - Unlikely Pair is in
        play, with 3 ink left. At the end of the turn: (1) Popular Red Panda's return removes its damage,
        so MIRACULOUS PROTECTION waits, and sends it to the hand (8.10.8.5); (2) BOTTOMLESS PIT ("choose
        and discard a card or banish him") discards it; (3) FRESH START ("During your turn, whenever you
        discard a character card, you may play that character from your discard") plays it with Temporary
        Shift back onto Lead Vocalist, where it enters exerted (8.10.2). The physical card is on top of
        the same stack again, but it went from play to the hand to the discard to play: each zone change
        made it a new card (7.1.6), so it isn't the card the damage was removed from, and "ready them"
        fails although that physical card is back (6.1.11.1). MIRACULOUS PROTECTION readies nothing, and
        "If you do" doesn't follow (6.1.5.1). Python found the same instance on top and readied and
        restricted it (Rust didn't). Nothing here depends on when the replayed card's own return comes."""
        s,uid,_=self.temporary_on_exerted(self.popular,self.vocalist,3+2+3,[self.popular,self.sun_yee],spare=True,
                                          others=[{'card':self.meeko,'dry':True,'ready':False},{'card':self.pair,'dry':True}])
        popular=self.stack(s,uid).card.instance
        self.assertEqual(s.players[0].hand,[])
        self.stack(s,uid).damage=2
        s=self.e.step(s,{'kind':'end'})
        s=self.e.step(s,self.returning(s,popular))
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.damage,b.ready),(self.vocalist,0,False),'Popular Red Panda returned, its damage removed')
        self.assertEqual([c.instance for c in s.players[0].hand],[popular])
        self.protection(s)  # MIRACULOUS PROTECTION waits
        s=self.e.step(s,next(a for a in self.acts(s,'resolve') if self.text(s,a).startswith('BOTTOMLESS PIT') and not a.get('skip')))
        s=self.e.step(s,next(a for a in self.acts(s,'vm_choice_discard')))
        self.assertEqual([c.instance for c in s.players[0].discard],[popular],'BOTTOMLESS PIT discarded it')
        s=self.e.step(s,next(a for a in self.acts(s,'resolve') if self.text(s,a).startswith('FRESH START') and not a.get('skip')))
        s=self.e.step(s,next(a for a in self.acts(s,'vm_playrule') if a.get('method')=='shift_variant' and a.get('source')==uid))
        b=self.stack(s,uid)
        self.assertEqual((b.card.instance,b.ready,[u['card'] for u in b.under]),(popular,False,[self.vocalist]),
                         'FRESH START played the same physical card back onto Lead Vocalist, exerted (8.10.2)')
        self.assertEqual(s.players[0].discard,[])
        s=self.e.step(s,self.protection(s))
        b=self.stack(s,uid)
        self.assertEqual((b.card.instance,b.ready,b.no_quest,b.no_challenge),(popular,False,False,False),
                         'the card played back is a new card (7.1.6, 6.1.11.1): not readied, and not restricted (6.1.5.1)')
        self.returning(s,s.players[0].board[2].card.instance)  # the spare stack's return still waits

    def test_the_copy_left_on_top_is_not_them(self):
        """Two Grandma Wu - Fierce Red Panda Temporary-shifted onto one exerted Grandma Wu - Wise
        Grandmother (the second onto the first), the stack damaged. The return of the copy on top resolves
        first and removes the damage (8.10.8.5); MIRACULOUS PROTECTION resolves before the other return,
        while the other Fierce Red Panda is on top. That copy is another card, not the one the damage was
        removed from (6.1.11, 6.1.11.1, 7.1.6): nothing is readied or restricted, and Wise Grandmother
        stays exerted after the second return."""
        s,uid,(first,second)=self.temporary_on_exerted(self.fierce,self.wise,8,[self.fierce,self.fierce])
        s=self.from_hand(s,self.fierce,uid)
        self.assertEqual(len(self.stack(s,uid).under),2)
        self.stack(s,uid).damage=2
        s=self.e.step(s,{'kind':'end'})
        s=self.e.step(s,self.returning(s,second))
        b=self.stack(s,uid)
        self.assertEqual((b.card.instance,b.damage,b.ready),(first,0,False),'the first copy is on top again, the damage removed')
        s=self.e.step(s,self.protection(s))
        b=self.stack(s,uid)
        self.assertEqual((b.ready,b.no_quest,b.no_challenge),(False,False,False),"the copy on top now isn't them: nothing readied or restricted")
        s=self.settle(s)
        self.assertEqual(s.active,1)
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.ready),(self.wise,False),'Wise Grandmother stays exerted')
        self.assertEqual(s.players[0].hand,[self.fierce,self.fierce])

    def test_the_covered_copy_returning_first_leaves_them_on_top(self):
        """Control (passes before and after the fix): only the event's own card leaving the stack ends
        "them", never another copy of it leaving. The same two Grandma Wu - Fierce Red Panda on an
        exerted Grandma Wu - Wise Grandmother, the stack damaged, but the covered copy's return resolves
        first (7.7.4.2; each Temporary Shift play created its own, 6.2.7.2). It returns from the middle of
        the stack and the damage removed is the top character's (the official Attack of the Vine ruling,
        1.1.4; 8.10.8.5): the copy on top, which stays in play. So "them" is that copy (6.1.11):
        MIRACULOUS PROTECTION readies it, and it can't quest or challenge for the rest of this turn
        (6.1.5.1)."""
        s,uid,(first,second)=self.temporary_on_exerted(self.fierce,self.wise,8,[self.fierce,self.fierce])
        s=self.from_hand(s,self.fierce,uid)
        self.assertEqual(self.stack(s,uid).card.instance,second)
        self.stack(s,uid).damage=2
        s=self.e.step(s,{'kind':'end'})
        s=self.e.step(s,self.returning(s,first))
        b=self.stack(s,uid)
        self.assertEqual((b.card.instance,b.damage,[u['card'] for u in b.under]),(second,0,[self.wise]),
                         'the covered copy left the middle of the stack; the top character\'s damage was removed (1.1.4)')
        self.assertEqual([c.instance for c in s.players[0].hand],[first])
        s=self.e.step(s,self.protection(s))
        b=self.stack(s,uid)
        self.assertEqual((b.card.instance,b.ready,b.no_quest,b.no_challenge),(second,True,True,True),
                         'the copy on top, still in play, is them: readied and restricted')
        s=self.settle(s)
        self.assertEqual(s.active,1,"player 0's turn ended")
        b=self.stack(s,uid)
        self.assertEqual(b.card,self.wise,"the top copy's return followed (8.10.8.5)")
        self.assertEqual(sorted(c.instance for c in s.players[0].hand),sorted([first,second]))

    def test_a_copy_shifted_on_top_since_isnt_taken_by_another_copys_return(self):
        """Control (passes before and after the fix; the same test fails on Rust's main): each return is
        its own card's (8.10.8.5: "return only that card"; 6.2.7.2: each Temporary Shift play created its
        own), wherever that card is in the stack as the return resolves. Two Grandma Wu - Fierce Red Panda
        Temporary-shifted onto Grandma Wu - Wise Grandmother; Meeko - Skittish Scrounger is exerted and
        Rapunzel & Flynn Rider - Unlikely Pair is in play. At the end of the turn BOTTOMLESS PIT ("choose
        and discard a card or banish him") discards a third Fierce Red Panda, and FRESH START ("During your
        turn, whenever you discard a character card, you may play that character from your discard") plays
        it with Temporary Shift onto the stack, on top of the other two, while their returns wait in the
        bag. Whichever is chosen first (7.7.4.2), each takes its own copy from the middle of the stack (the
        official Attack of the Vine ruling, 1.1.4), and the third copy stays on top. Nothing here depends on
        when the third copy's own return comes."""
        s=self.e.scenario(hands=[[self.fierce]*3,[]],
                          boards=[[{'card':self.guardian,'dry':True},{'card':self.wise,'dry':True,'ready':False},
                                   {'card':self.meeko,'dry':True,'ready':False},{'card':self.pair,'dry':True}],[]],
                          decks=[[self.filler]*6,[self.filler]*6],ink=(4*3,0))
        uid=s.players[0].board[1].uid
        first,second,third=[c.instance for c in s.players[0].hand]
        s=self.from_hand(s,self.fierce,uid)
        s=self.from_hand(s,self.fierce,uid)
        self.assertEqual(self.stack(s,uid).card.instance,second)
        s=self.e.step(s,{'kind':'end'})
        s=self.e.step(s,next(a for a in self.acts(s,'resolve') if self.text(s,a).startswith('BOTTOMLESS PIT') and not a.get('skip')))
        s=self.e.step(s,next(a for a in self.acts(s,'vm_choice_discard')))
        self.assertEqual(s.players[0].discard,[self.fierce],'BOTTOMLESS PIT discarded the third Fierce Red Panda')
        s=self.e.step(s,next(a for a in self.acts(s,'resolve') if self.text(s,a).startswith('FRESH START') and not a.get('skip')))
        s=self.e.step(s,next(a for a in self.acts(s,'vm_playrule') if a.get('method')=='shift_variant' and a.get('source')==uid))
        b=self.stack(s,uid)
        self.assertEqual((b.card.instance,[u['card'].instance for u in b.under][:2],b.under[2]['card']),(third,[second,first],self.wise),
                         'the third copy on top of the other two and Wise Grandmother')
        for instance,other in ((first,second),(second,first)):
            with self.subTest(first_return=instance):
                t=self.e.step(s,self.returning(s,instance))
                b=self.stack(t,uid)
                self.assertEqual((b.card.instance,[u['card'].instance for u in b.under][:1],len(b.under)),(third,[other],2),
                                 'that return took its own copy from the middle (1.1.4): the third copy stays on top')
                self.assertEqual([c.instance for c in t.players[0].hand],[instance])
                self.returning(t,other)  # the other copy's return still waits

    def test_the_temporary_card_uncovered_is_not_them_either(self):
        """Sun Yee - Red Panda Spirit Temporary-shifted onto Meilin Lee - Popular Red Panda, itself
        Temporary-shifted onto an exerted Meilin Lee - Lead Vocalist; the stack is damaged. Sun Yee's
        return resolves first: the damage removed is Sun Yee's (the top character), Sun Yee goes to the
        hand and Popular Red Panda is the top card again. MIRACULOUS PROTECTION then readies nothing:
        Popular Red Panda wasn't in play when the damage was removed (5.1.1.5, 5.1.1.8), and Sun Yee is a
        new card in the hand (7.1.6, 6.1.11.1)."""
        s,uid,(popular,sun_yee)=self.temporary_on_exerted(self.popular,self.vocalist,3+2,[self.popular,self.sun_yee])
        s=self.from_hand(s,self.sun_yee,uid)
        self.stack(s,uid).damage=2
        s=self.e.step(s,{'kind':'end'})
        s=self.e.step(s,self.returning(s,sun_yee))
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.damage),(self.popular,0))
        s=self.e.step(s,self.protection(s))
        b=self.stack(s,uid)
        self.assertEqual((b.ready,b.no_quest,b.no_challenge),(False,False,False),"Popular Red Panda, uncovered, isn't them")
        s=self.settle(s)
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.ready),(self.vocalist,False),'Lead Vocalist stays exerted')
        self.assertEqual(sorted(s.players[0].hand),sorted([self.popular,self.sun_yee]))

    def test_damage_removed_from_a_character_that_stays_readies_it(self):
        """Control (passes before and after the fix): the same stack, Popular Red Panda's return first.
        It leaves from the middle of the stack and the damage removed is the top character's, Sun Yee's
        (the official Attack of the Vine ruling, 1.1.4; 8.10.8.5). Sun Yee stays in play, so "them" is
        Sun Yee: MIRACULOUS PROTECTION readies and restricts the stack (6.1.5.1)."""
        s,uid,(popular,sun_yee)=self.temporary_on_exerted(self.popular,self.vocalist,3+2,[self.popular,self.sun_yee])
        s=self.from_hand(s,self.sun_yee,uid)
        self.stack(s,uid).damage=2
        s=self.e.step(s,{'kind':'end'})
        s=self.e.step(s,self.returning(s,popular))
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.damage,[u['card'] for u in b.under]),(self.sun_yee,0,[self.vocalist]))
        s=self.e.step(s,self.protection(s))
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.ready,b.no_quest,b.no_challenge),(self.sun_yee,True,True,True),'Sun Yee, still in play, is them')
        s=self.settle(s)
        b=self.stack(s,uid)
        self.assertEqual(b.card,self.vocalist,"Sun Yee's own return followed (8.10.8.5)")

    def test_a_shift_onto_them_keeps_them(self):
        """Control (passes before and after the fix): a Shift onto "them" keeps them (8.10.5). Rapunzel &
        Flynn Rider - Unlikely Pair (Shift 3) is at Casa Madrigal - Courtyard with 2 damage and quests:
        HEALING HOME ("Whenever a character quests while here, you may remove up to 2 damage from them")
        and CLEVER SWAP ("you may draw a card, then choose and discard a card") are added to the bag.
        HEALING HOME resolves first and removes the damage, so MIRACULOUS PROTECTION triggers and waits.
        CLEVER SWAP draws another Rapunzel & Flynn Rider and discards it, and FRESH START ("During your
        turn, whenever you discard a character card, you may play that character from your discard")
        plays it with Shift onto the healed one for 3. When MIRACULOUS PROTECTION resolves, the healed
        character's card is still in the stack, under the shifted one: the stack is them (8.10.5), so it
        is readied and can't quest or challenge for the rest of the turn (6.1.5.1)."""
        s=self.e.scenario(hands=[[],[]],boards=[[{'card':self.guardian,'dry':True},{'card':self.casa,'dry':True},
                                                 {'card':self.pair,'dry':True}],[]],
                          decks=[[self.pair]*6,[self.filler]*6],ink=(1+3,0))
        loc,x=s.players[0].board[1].uid,s.players[0].board[2].uid
        s=self.e.step(s,next(a for a in self.acts(s,'move') if a['source']==x and a['target']==loc))
        self.assertEqual(self.stack(s,x).location,loc)
        self.stack(s,x).damage=2
        s=self.e.step(s,{'kind':'quest','source':x})
        s=self.e.step(s,next(a for a in self.acts(s,'resolve') if self.text(s,a).startswith('HEALING HOME')))
        s=self.e.step(s,{'kind':'vm_optional','accept':True})
        s=self.e.step(s,{'kind':'vm_heal_amount','amount':2})
        self.assertEqual(self.stack(s,x).damage,0,'HEALING HOME removed 2 damage from them')
        s=self.e.step(s,{'kind':'vm_optional','accept':False})
        self.protection(s)
        s=self.e.step(s,next(a for a in self.acts(s,'resolve') if self.text(s,a).startswith('CLEVER SWAP') and not a.get('skip')))
        s=self.e.step(s,next(a for a in self.acts(s,'discard_choice')))
        self.assertEqual(s.players[0].discard,[self.pair])
        s=self.e.step(s,next(a for a in self.acts(s,'resolve') if self.text(s,a).startswith('FRESH START') and not a.get('skip')))
        s=self.e.step(s,next(a for a in self.acts(s) if a.get('method')=='shift' and a.get('source')==x))
        b=self.stack(s,x)
        self.assertEqual(([u['card'] for u in b.under],b.ready),([self.pair],False),'shifted onto the healed character, it enters exerted (8.10.2)')
        s=self.e.step(s,self.protection(s))
        s=self.settle(s)
        b=self.stack(s,x)
        self.assertEqual((b.ready,b.no_quest,b.no_challenge),(True,True,True),'the healed character\'s stack is them (8.10.5)')


if __name__=='__main__':
    unittest.main()
