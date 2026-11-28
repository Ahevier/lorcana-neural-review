"""Fix unit d05_part3_d16 (known issue D05, part (3), sites 4 and 5): which cards of a stack this turn's
history rows are about, for "this character" and "another" history conditions.

Rules references are to references/rules-2026-10.txt; card text is the cards' current text (1.1.5).

Site 4 (decided by 7.1.6): a Temporary Shift card that returned to the hand (8.10.8.5) is a new card, and
the copy it uncovered never left play (5.1.1.5). The returned card's rows are another card's: never "this
character's". engine.py's "history" condition and predicate_rules.py's `pr_history_count` counted every row
of the stack's uid as "this character's".

Site 5 (an interim reading, not a ruling): when a card is shifted onto the source while its ability waits,
the main session, for Alex, chose reading (a), "this character" is the stack (8.10.5, B26), over (b), the
covered card alone (5.1.1.8). Every card of the stack is "this character", so "another" leaves all of their
rows out. `origin` read (b): the ability's own card (`source_instance`) was left out and the Shift card's
play counted as another character's. The reading sits in one switch, expressions.py
`SHIFTED_ONTO_SOURCE_IS_STACK`, with the Rust engine's `stack_read`.

No Core sequence reaches either (searched; see the unit report), so the tests shift and return cards
directly while an ability waits, as Rapunzel & Flynn Rider - Unlikely Pair's FRESH START or Syndrome - Out
for Revenge would shift, and as the end of the turn would return. Real catalog cards.
"""
import unittest


class StackHistoryChecks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.instructor=cls.by['Judy Hopps - Day Camp Instructor']   # LEND A PAW: "if you played another character this turn"
        cls.vigilant=cls.by['Judy Hopps - Always Vigilant']         # Shift 2 onto Judy Hopps
        cls.basket=cls.by['Coconut Basket']                         # "Whenever you play a character, you may remove up to 2 damage …"
        cls.tod=cls.by['Tod - All Alone']
        cls.popular=cls.by['Meilin Lee - Popular Red Panda']        # Temporary Shift 3 onto Meilin Lee
        cls.traveler=cls.by['Mickey Mouse - Experienced Traveler']
        cls.prince=cls.by['Mickey Mouse - Brave Little Prince']     # Shift 5 onto Mickey Mouse
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s,kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind']==kind]

    def settle(self,s):
        """Resolve everything pending, saying yes to every "you may"."""
        for _ in range(60):
            if not (s.selection or s.bag or s.pending):
                return s
            acts=self.acts(s)
            s=self.e.step(s,next((a for a in acts if a.get('accept') is not False and not a.get('skip')),acts[0]))
        self.fail('did not settle')

    def holds(self,s,uid,predicate,context=None):
        return self.e.condition_holds(s,predicate,0,uid,context)

    def test_site5_a_covered_cards_ability_reads_this_character_as_the_stack(self):
        """Judy Hopps - Day Camp Instructor is played; LEND A PAW ("When you play this character, if you
        played another character this turn, you may put the top card of your deck into your inkwell …")
        waits with Coconut Basket's ability (7.7.4.2), and Judy Hopps - Always Vigilant is shifted onto her.
        Under reading (a) both plays are the stack's, "this character's": no other character was played, so
        the "if" fails. `origin` left out only Day Camp Instructor's own row and counted the Shift card's
        play. Control: Tod - All Alone, played before her, is another character."""
        for earlier in (False,True):
            hand=[self.instructor,self.vigilant]+([self.tod] if earlier else [])
            s=self.e.scenario(hands=[hand,[]],boards=[[{'card':self.basket,'dry':True}],[]],
                              decks=[[self.filler]*8,[self.filler]*8],ink=(8,0))
            if earlier:
                s=self.settle(self.e.step(s,next(a for a in self.acts(s,'play') if s.players[0].hand[a['index']]==self.tod)))
            s=self.e.step(s,next(a for a in self.acts(s,'play') if s.players[0].hand[a['index']]==self.instructor))
            uid=next(b.uid for b in s.players[0].board if b.card==self.instructor)
            waiting=[it for it in s.bag if it['effect'].get('source_text','').startswith('LEND A PAW')]
            self.assertEqual(len(waiting),1,'LEND A PAW waits in the bag')
            item=waiting[0]
            s.bag.remove(item)
            s=self.settle(s)
            shift=next(a for a in self.acts(s,'shift') if s.players[0].hand[a['index']]==self.vigilant and a.get('source')==uid)
            s=self.settle(self.e.step(s,shift))
            b=self.e.find(s,uid)[1]
            self.assertEqual((b.card,[u['card'] for u in b.under]),(self.vigilant,[self.instructor]),'Always Vigilant on top of her')
            s.bag.append(item)
            effect=item['effect']
            self.assertEqual(self.holds(s,uid,effect['condition'],effect.get('event_context')),earlier,
                             f'earlier {earlier}: another character was played only if Tod was')

    def test_site4_a_returned_temporary_cards_rows_are_another_cards(self):
        """Meilin Lee - Popular Red Panda quests; a copy of her is Temporary-shifted onto her and returns to
        the hand (8.10.8.5): she is on top again, the same card that never left play (5.1.1.5), and the copy
        is a new card (7.1.6). For her: another character was played this turn (the copy); this character
        was not played this turn, and quested once. Every row of the stack's uid used to be hers."""
        s=self.e.scenario(hands=[[self.popular],[]],boards=[[{'card':self.popular,'dry':True}],[]],
                          decks=[[self.filler]*8,[self.filler]*8],ink=(8,0))
        uid=s.players[0].board[0].uid
        s=self.settle(self.e.step(s,next(a for a in self.acts(s,'quest'))))
        hand_instance=s.players[0].hand[0].instance
        shift=next(a for a in self.acts(s) if a['kind'] in ('shift','shift_variant') and a.get('source')==uid)
        s=self.settle(self.e.step(s,shift))
        self.assertEqual(self.e.find(s,uid)[1].card.instance,hand_instance,'the copy is on top')
        self.e.resolve_temporary_return(s,0,uid,{'source_instance':hand_instance},{})
        b=self.e.find(s,uid)[1]
        self.assertNotEqual(b.card.instance,hand_instance,'she is on top again')
        self.assertEqual([c.instance for c in s.players[0].hand],[hand_instance],'the copy is in the hand')
        another={'kind':'history','event':'played','other':True,'filter':{'type':'Character'}}
        this_played={'kind':'history','event':'played','source':True}
        self.assertTrue(self.holds(s,uid,another),'another character played: the copy')
        self.assertFalse(self.holds(s,uid,this_played),"this character played this turn: the copy's play isn't hers")
        count=lambda event: self.e.quantity(s,{'kind':'pr_history_count','event':event,'source':True},0,uid)
        self.assertEqual((count('played'),count('quested')),(0,1),'this character: no play, one quest')

    def test_control_the_top_card_keeps_the_stacks_rows(self):
        """Mickey Mouse - Experienced Traveler quests, then Mickey Mouse - Brave Little Prince is shifted
        onto him. For the card on top, "this character" still counts the rows the stack kept from the card
        it was put on (the quest), and "another" leaves out only its own play: as before."""
        s=self.e.scenario(hands=[[self.prince],[]],boards=[[{'card':self.traveler,'dry':True}],[]],
                          decks=[[self.filler]*8,[self.filler]*8],ink=(8,0))
        uid=s.players[0].board[0].uid
        s=self.settle(self.e.step(s,next(a for a in self.acts(s,'quest'))))
        s=self.settle(self.e.step(s,next(a for a in self.acts(s,'shift') if a.get('source')==uid)))
        self.assertEqual(self.e.find(s,uid)[1].card,self.prince)
        self.assertTrue(self.holds(s,uid,{'kind':'history','event':'quested','source':True}),'the stack quested')
        self.assertFalse(self.holds(s,uid,{'kind':'history','event':'played','other':True,'filter':{'type':'Character'}}),
                         'no other character played')


if __name__=='__main__':
    unittest.main()
