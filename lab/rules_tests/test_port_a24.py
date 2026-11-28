"""Port unit A24 (known issues A24 and A20): a removal of damage and the amount it removed.

Rule 1.9.2.3: "Remove - Taking a number of damage counters off a character or location as a result of
an effect that removes damage from them." Rule 1.9.2.4: moving damage removes it from the first
character. Rule 6.1.8: a non-static ability's "for each" number is counted once as it resolves. So an
ability that a removal triggers ("Whenever you remove damage from one of your characters, gain 1 lore
for each 1 damage removed": Isabela Madrigal - Caring Cultivator) counts the damage that removal took
off, the "healed" event's amount (resolution.py `_execute`). Temporary Shift (8.10.8.5): "At the end
of your turn, if this card is in play, remove all damage from it and return only that card to your
hand" is such a removal (shift_rules.py `resolve_temporary_return` announces it). Real catalog cards;
rules references are to references/rules-2026-10.txt.
"""
import unittest


class RemovedDamageChecks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.raven=cls.by['Diablo - Watchful Raven']
        cls.cultivator=cls.by['Isabela Madrigal - Caring Cultivator']

    def acts(self,s):
        return self.e.legal_actions(s)

    def settle(self,s,prefer=None):
        for _ in range(60):
            acts=self.acts(s)
            if not (s.selection or s.bag or s.pending or any(a['kind']=='resolve_action' for a in acts)):
                return s
            s=self.e.step(s,(prefer(acts) if prefer else None) or acts[0])
        self.fail('did not settle')

    def deck(self):
        return [[self.filler]*6,[self.filler]*6]

    def test_caring_cultivator_counts_the_damage_its_trigger_removed(self):
        """Isabela Madrigal - Caring Cultivator: "Whenever you remove damage from one of your
        characters, gain 1 lore for each 1 damage removed." Each removal's own amount (1.9.2.3,
        6.1.8); a move removes damage too (1.9.2.4). The triggered ability's `removed_damage` was
        never set from its "healed" event, so it gained 0."""
        e,by=self.e,self.by
        cultivator=self.cultivator
        s=e.scenario(hands=[[by['Jasmine - Heir of Agrabah']],[]],boards=[[cultivator,{'card':self.raven,'dry':True,'damage':2}],[]],
                     decks=self.deck(),ink=(1,0))
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a.get('target')==2 and a.get('amount')==1)))
        self.assertEqual(s.players[0].lore,1,'1 removed: 1 lore')
        s=e.scenario(boards=[[cultivator,{'card':by['Isabela Madrigal - Perfectly in Control'],'dry':True,'damage':3}],[]],decks=self.deck())
        s=self.settle(e.step(s,{'kind':'end'}),lambda acts:next((a for a in acts if a.get('amount')==3),None))
        self.assertEqual(s.players[0].lore,3,'SELF-CARE removed 3: 3 lore')
        s=e.scenario(boards=[[cultivator,{'card':by['Jasmine - Soothing Princess'],'dry':True,'under':[{'card':self.filler,'faceup':False}]},
                              {'card':self.raven,'dry':True,'damage':2},{'card':self.raven,'dry':True,'damage':1}],[]],decks=self.deck())
        most=lambda acts:max(acts,key=lambda a:a['amount']) if all('amount' in a for a in acts) else None
        s=self.settle(e.step(s,{'kind':'quest','source':2}),most)
        self.assertEqual(s.players[0].lore,2+3,'her quest, then two triggers for 2 and 1 removed')

    def test_moves_and_spreads_count_each_characters_removal(self):
        """The same root cause through every other way damage comes off a character of yours, each
        character's removal its own "healed" event with its own amount: Belle - Accomplished Mystic,
        ENHANCED HEALING ("move up to 3 damage counters from chosen character to chosen opposing
        character", 1.9.2.4); Morgana Macawber - Reformed Spellcaster, JUST FOR YOU ("move 1 damage
        from each other character to them"); I'm Never Not by Your Side ("Remove up to 4 damage total
        from any number of your characters. You gain 1 lore for each 1 damage removed this way.")."""
        e,by=self.e,self.by
        cultivator=self.cultivator
        s=e.scenario(hands=[[by['Belle - Accomplished Mystic']],[]],
                     boards=[[cultivator,{'card':self.raven,'dry':True,'damage':2}],[self.raven]],decks=self.deck(),ink=(5,0))
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.settle(s,lambda acts:next((a for a in acts if a.get('target')==2 and a.get('to_target')==3 and a.get('amount')==2),None))
        self.assertEqual(([b.damage for b in s.players[0].board][:2],s.players[1].board[0].damage),([0,0],2))
        self.assertEqual(s.players[0].lore,2,'2 moved off Raven: 2 lore')
        s=e.scenario(hands=[[by['Morgana Macawber - Reformed Spellcaster']],[]],
                     boards=[[cultivator,{'card':self.raven,'dry':True,'damage':2},{'card':self.raven,'dry':True,'damage':1}],[self.raven]],
                     decks=self.deck(),ink=(6,0))
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.settle(s,lambda acts:next((a for a in acts if a.get('target')==4),None))
        self.assertEqual(([b.damage for b in s.players[0].board][:3],s.players[1].board[0].damage),([0,1,0],2))
        self.assertEqual(s.players[0].lore,1+1,'1 moved off each Raven: two triggers, 1 + 1 lore')
        big=by['Abigail Callaghan - Seasoned Test Pilot']
        s=e.scenario(hands=[[by["I'm Never Not by Your Side"]],[]],
                     boards=[[cultivator,{'card':big,'dry':True,'damage':2},{'card':big,'dry':True,'damage':3}],[]],decks=self.deck(),ink=(5,0))
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play'))
        two=lambda acts:next((a for a in acts if a.get('kind')=='vm_linked_heal' and a.get('target') in (2,3) and a.get('amount')==2),None)
        s=self.settle(s,two)
        self.assertEqual([b.damage for b in s.players[0].board],[0,0,1])
        self.assertEqual(s.players[0].lore,4+2+2,"the song's 4, then DO NO WRONG for 2 and for 2")

    def test_temporary_shift_removal_counts_for_caring_cultivator(self):
        """Sun Yee - Red Panda Spirit, Temporary Red Panda Shift (8.10.8.5): at the end of your turn
        "remove all damage from this character and return only this card to your hand." A removal by
        you from one of your characters (1.9.2.3): Isabela Madrigal - Caring Cultivator gains 1 lore
        for each 1 removed, 2 here."""
        e,by=self.e,self.by
        ming,sun_yee=by['Ming Lee - Overprotective Parent'],by['Sun Yee - Red Panda Spirit']
        s=e.scenario(hands=[[sun_yee],[]],boards=[[self.cultivator,{'card':ming,'dry':True,'damage':2}],[]],decks=self.deck(),ink=(2,0))
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a['kind']=='shift_variant' and a['source']==2)))
        self.assertEqual((e.cards[s.players[0].board[1].card]['label'],s.players[0].board[1].damage,s.players[0].lore),
                         ('Sun Yee - Red Panda Spirit',2,0))
        s=self.settle(e.step(s,{'kind':'end'}))
        ming_now=s.players[0].board[1]
        self.assertEqual((e.cards[ming_now.card]['label'],ming_now.damage),('Ming Lee - Overprotective Parent',0),
                         'only Sun Yee went back to the hand, and all damage was removed')
        self.assertIn(sun_yee,[e.canonical_card_id(c) for c in s.players[0].hand])
        self.assertEqual(s.players[0].lore,2,'2 damage removed by Temporary Shift: 2 lore')


if __name__=='__main__':
    unittest.main()
