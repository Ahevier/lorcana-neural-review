"""Unit b29_this_character_stack (open question B29, interim reading (a)): "this character" after a
card is shifted onto it while its ability waits.

The card a character is shifted onto doesn't leave play (decision 21; 8.10.5): it stays in its
stack, under the shifted card. The main session's interim reading for Alex (2026-11-20, not a
ruling, the same as B26's for "them"): the stack is still "this character" (reading (a)); Rust
reads it so for a plain Shift (`live_src` keeps the slot's seq through a Shift). A card that left
play is a new card all the same (7.1.6): only a Shift onto it keeps it. Python read (a) where it
found the source by uid (`find`: `self_op`, "this character" selectors, "other" counts, "him" and
the other-character pools, "if this character is challenging") but (b) where it also compared the
top card with the ability's own card (`live_source`, `targets()`' "other"). Every one of these reads
now asks `own_card` (expressions.py), so the one switch expressions.SHIFTED_ONTO_SOURCE_IS_STACK,
shared with the history counts (`history_source_rows`, unit d05_part3_d16, unchanged here), gives (a)
or (b) for all of them. Not covered: "if / while this item is in play", which 5.1.1.8 speaks to (a
card under another card isn't in play; B29's open part).

The first test is a real sequence: Meeko - Skittish Scrounger, BOTTOMLESS PIT ("At the end of your
turn, if this character is exerted, choose and discard a card or banish him"); Rapunzel & Flynn
Rider - Unlikely Pair, FRESH START ("During your turn, whenever you discard a character card, you
may play that character from your discard. (You pay all costs.)"); Pocahontas & Meeko -
Adventurous Friends ("Shift 2 ⬡ (... on top of one of your characters named Pocahontas or
Meeko)"). The others ask each reader directly on Pocahontas & Meeko shifted onto Meeko, as such a
Shift leaves them while Meeko's ability waits. The Rust side is
engine-rs/crates/engine/tests/fix_b29_this_character_stack.rs.
"""
import unittest

MEEKO='Meeko - Skittish Scrounger'
PM='Pocahontas & Meeko - Adventurous Friends'
RAPUNZEL='Rapunzel & Flynn Rider - Unlikely Pair'
NOSE='Big Nose - Lovesick Poet'
MARKET='Agrabah - Marketplace'
ARIEL='Ariel - Ethereal Voice'


class ThisCharacterStack(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by["Hen Wen's Visions"]

    def acts(self,s):
        return self.e.legal_actions(s)

    def step(self,s,action):
        self.assertIn(action,self.acts(s))
        return self.e.step(s,action)

    def label(self,c):
        return self.e.cards[c]['label']

    def deck(self):
        return [self.filler]*5

    def stacked(self,ready=True,damage=0,others=(),hand=()):
        """Pocahontas & Meeko - Adventurous Friends in play, shifted onto Meeko - Skittish Scrounger
        (under it). Returns the state, the stack's uid and an event context naming Meeko's card as
        the waiting ability's own card."""
        spec={'card':self.by[PM],'under':[{'card':self.by[MEEKO],'faceup':True}],'ready':ready,'damage':damage,'dry':True}
        s=self.e.scenario(hands=[[self.by[h] for h in hand],[]],boards=[[spec]+[self.by[o] for o in others],[]],
                          decks=[self.deck(),self.deck()])
        b=s.players[0].board[0]
        return s,b.uid,{'source_instance':b.under[0]['card'].instance}

    def meeko_end_of_turn(self):
        """Two exerted Meeko - Skittish Scrounger and Rapunzel & Flynn Rider - Unlikely Pair in play,
        Pocahontas & Meeko and Hen Wen's Visions in hand, 2 ink; the turn ends, so both BOTTOMLESS
        PITs wait in the bag (7.7.3.1). Returns the state and the two Meekos' uids."""
        e=self.e
        exerted={'card':self.by[MEEKO],'ready':False,'dry':True}
        s=e.scenario(hands=[[self.by[PM],self.filler],[]],boards=[[exerted,dict(exerted),self.by[RAPUNZEL]],[]],
                     decks=[self.deck(),self.deck()],ink=(2,0))
        s=self.step(s,{'kind':'end'})
        m1,m2=[b.uid for b in s.players[0].board if b.card==self.by[MEEKO]]
        self.assertEqual(sorted(item['source'] for item in s.bag),[m1,m2],'both BOTTOMLESS PITs wait in the bag')
        return s,m1,m2

    def test_meeko_bottomless_pit_after_fresh_start_shifted_onto_him_offers_discard_or_banish_the_stack(self):
        """The first BOTTOMLESS PIT discards Pocahontas & Meeko; FRESH START plays it from the discard,
        shifted onto the second Meeko (8.10.2: it enters exerted, as he was). The second BOTTOMLESS
        PIT then resolves: "this character" is the stack, which is exerted, so its "if" holds and it
        offers to discard a card or banish him, the stack (8.10.7: all its cards go). Python read the
        "if" on Meeko's own card, now covered, as false and did nothing."""
        e=self.e
        s,m1,m2=self.meeko_end_of_turn()
        k=next(i for i,item in enumerate(s.bag) if item['source']==m1)
        s=self.step(s,{'kind':'resolve','index':k,'target':None})
        s=self.step(s,{'kind':'vm_choice_discard','index':s.players[0].hand.index(self.by[PM])})
        k=next(i for i,item in enumerate(s.bag) if self.label(item['card'])==RAPUNZEL)
        s=self.step(s,{'kind':'resolve','index':k,'target':None})
        s=self.step(s,{'kind':'vm_playrule','index':0,'method':'shift','source':m2,'exerted':False})
        stack=e.find(s,m2)[1]
        self.assertEqual((self.label(stack.card),[self.label(u['card']) for u in stack.under],stack.ready),(PM,[MEEKO],False),
                         'Pocahontas & Meeko was shifted onto the second Meeko, exerted')
        self.assertEqual([item['source'] for item in s.bag],[m2],"the second Meeko's BOTTOMLESS PIT still waits")
        s=self.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(self.acts(s),[{'kind':'vm_choice_discard','index':0},{'kind':'vm_choice_banish'}],
                         'BOTTOMLESS PIT (Meeko - Skittish Scrounger) after a Shift onto him: "this character" is the '
                         'stack, exerted, so it offers to discard a card or banish him')
        s=self.step(s,{'kind':'vm_choice_banish'})
        self.assertIsNone(e.find(s,m2)[1],'the stack was banished')
        self.assertEqual(sorted(self.label(c) for c in s.players[0].discard),sorted([MEEKO,PM]),'both of its cards went to the discard')

    def test_control_meeko_gone_his_bottomless_pit_does_nothing(self):
        """Control (passes before and after the change): the second Meeko leaves play while his
        BOTTOMLESS PIT waits (constructed). He is a new card in the discard (7.1.6), not exerted in
        play, so the "if" is false and the ability resolves with no effect. Only a Shift onto him
        keeps him "this character"."""
        e=self.e
        s,m1,m2=self.meeko_end_of_turn()
        seat,b=e.find(s,m2)
        e._remove(s,seat,b,'discard')
        k=next(i for i,item in enumerate(s.bag) if item['source']==m2)
        self.assertEqual([a for a in self.acts(s) if a.get('index')==k],[{'kind':'resolve','index':k,'condition_false':True}],
                         'his card left play: "if this character is exerted" is false')

    def test_source_state_conditions_read_the_stack(self):
        """engine.py `condition_holds`: "if this character is exerted", "if there's a card under
        him", "if this character has damage" (and "has no damage") read the stack after a Shift onto
        it; once it has left play they are false (RULES-DECISIONS section 2)."""
        e=self.e
        s,uid,ctx=self.stacked(ready=False,damage=1)
        holds=lambda kind:e.condition_holds(s,{'kind':kind},0,uid,dict(ctx))
        self.assertEqual([holds(k) for k in ('source_exerted','source_has_under','source_damaged','source_undamaged')],
                         [True,True,True,False],'the stack is exerted, has a card under it and 1 damage')
        seat,b=e.find(s,uid)
        e._remove(s,seat,b,'discard')
        self.assertEqual([holds(k) for k in ('source_exerted','source_has_under','source_damaged')],[False,False,False],
                         'left play: no state')

    def test_source_quantities_read_the_stack(self):
        """expressions.py `quantity`: "this character's ¤", "the damage on him" and "the number of
        cards under him" are the stack's after a Shift onto it, not the last-known values."""
        e=self.e
        s,uid,ctx=self.stacked(damage=1)
        ctx={**ctx,'source_strength':9}
        q=lambda spec:e.quantity(s,spec,0,uid,dict(ctx))
        self.assertEqual((q({'kind':'source_stat','stat':'strength'}),q({'kind':'source_damage'}),q({'kind':'under_count'})),
                         (e.stat(e.find(s,uid)[1],'strength',s),1,1),'the stack\'s ¤, damage and cards under it')

    def test_other_leaves_out_the_stack(self):
        """engine.py `targets()`: "other" leaves out the ability's own card (6.1.6), so after a Shift
        onto it the stack isn't one of the "other" characters; Big Nose is. It used to count the
        stack as another character."""
        e=self.e
        s,uid,ctx=self.stacked(others=(NOSE,))
        nose=s.players[0].board[1].uid
        selector={'type':'Character','side':'own','other':True,'state':None}
        self.assertEqual(e.targets(s,selector,0,uid,context=dict(ctx)),[nose],'"another character of yours": not the stack')

    def test_discard_or_banish_with_an_empty_hand_offers_banishing_the_stack(self):
        """choice_rules.py `choice_discard_or_banish` with no card in hand: banishing him, the stack,
        can still be chosen (6.1.5.2), and it banishes both cards. It used to resolve with no effect."""
        e=self.e
        s,uid,ctx=self.stacked()
        started=e.start_choice(s,{'op':'choice_discard_or_banish','filter':{}},[],0,uid,{'event':dict(ctx)})
        self.assertTrue(started,'the choice is asked')
        self.assertEqual(self.acts(s),[{'kind':'vm_choice_banish'}],'only "banish him", the stack')
        s=e.step(s,{'kind':'vm_choice_banish'})
        self.assertIsNone(e.find(s,uid)[1])
        self.assertEqual(sorted(self.label(c) for c in s.players[0].discard),sorted([MEEKO,PM]))

    def test_damage_from_his_ability_is_credited_to_the_stack(self):
        """damage_rules.py `damage_dealer` (1.8.1.4): damage from the ability of a character still in
        play credits the banish to it, the stack after a Shift onto it; none once it has left play."""
        e=self.e
        s,uid,ctx=self.stacked()
        self.assertEqual(e.damage_dealer(s,uid,{'event':dict(ctx)}),uid)
        seat,b=e.find(s,uid)
        e._remove(s,seat,b,'discard')
        self.assertIsNone(e.damage_dealer(s,uid,{'event':dict(ctx)}))

    def test_moving_him_moves_the_stack(self):
        """movement_rules.py: "move him to a location" (Arthur - Merlin's Assistant's program) and
        "move him and one of your other characters" (Carl Fredricksen - On the Move's) move the stack
        after a Shift onto him. Both used to find no "him"."""
        e=self.e
        free={'op':'move_free','character_selector':{'type':'Character','side':'own','self':True},'chosen_character':False,
              'location_filter':{},'different_location':False,'location_reference':None}
        s,uid,ctx=self.stacked(others=(MARKET,))
        market=s.players[0].board[1].uid
        self.assertTrue(e.start_movement(s,free,[],0,uid,{'event':dict(ctx)},None),'"move him" is asked')
        self.assertEqual((s.selection['kind'],s.selection['character']),('move_location',uid),'the stack is "him"')
        group={'op':'move_group','optional_other':True,'location_reference':'event','other_modifiers':{'changes':{},'keywords':{}},
               'other_requires_complete':False}
        s,uid,ctx=self.stacked(others=(MARKET,))
        market=s.players[0].board[1].uid
        context={'event':{**ctx,'event_uid':market}}
        e.start_movement(s,group,[],0,uid,context,None)
        self.assertEqual(e.find(s,uid)[1].location,market,'the stack moved to that location')

    def test_zone_instructions_on_this_card_act_on_the_stack(self):
        """zone_rules.py: "return this card to your hand" returns the stack (both cards, 8.10.7);
        "put the top card of your deck under this character" and "put all cards from under him into
        your hand" use the stack; "put this character under one of your characters with Boost" (Roo
        - Little Helper's program) offers its other targets. Each used to find no card in play."""
        e=self.e
        s,uid,ctx=self.stacked()
        e.start_zone(s,{'op':'zone_source_return'},[],0,uid,{'event':dict(ctx)})
        self.assertIsNone(e.find(s,uid)[1])
        self.assertEqual(sorted(self.label(c) for c in s.players[0].hand),sorted([MEEKO,PM]),'returned with its stack')
        s,uid,ctx=self.stacked()
        e.start_zone(s,{'op':'zone_put_under','mode':'source'},[],0,uid,{'event':dict(ctx)})
        self.assertEqual(len(e.find(s,uid)[1].under),2,'the deck\'s top card went under the stack')
        s,uid,ctx=self.stacked()
        e.start_zone(s,{'op':'zone_take_under'},[],0,uid,{'event':dict(ctx)})
        self.assertEqual(([self.label(c) for c in s.players[0].hand],e.find(s,uid)[1].under),([MEEKO],[]),
                         'the cards under the stack went to the hand')
        s,uid,ctx=self.stacked(others=(ARIEL,))
        ariel=s.players[0].board[1].uid
        roo={'op':'zone_source_under','target_filter':{'type':'Character','types':['Character','Location'],'side':'own','keyword':'Boost'}}
        self.assertTrue(e.start_zone(s,roo,[],0,uid,{'event':dict(ctx)}),'the stack can be put under another card')
        self.assertIn(ariel,s.selection['pool'])

    def test_shuffle_this_card_shuffles_the_stack(self):
        """linked_rules.py `linked_shuffle` ("shuffle this card into your deck", Genie - Supportive
        Friend's program): after a Shift onto the card the stack is shuffled in, both cards. It used
        to fail, so "to draw 3 cards" didn't follow."""
        e=self.e
        s,uid,ctx=self.stacked()
        context={'event':dict(ctx)}
        e.execute_linked(s,{'op':'linked_shuffle','selector':{'type':'Character','side':'own','self':True}},0,uid,context,e.find(s,uid)[1])
        self.assertIsNot(context.get('success'),False,'the shuffle was done')
        self.assertIsNone(e.find(s,uid)[1])
        self.assertEqual(len(s.players[0].deck),len(self.deck())+2,'both cards of the stack went into the deck')

    def own_card_reads(self):
        """Every read of the waiting ability's own card, on Pocahontas & Meeko shifted onto Meeko
        (the ability's card), with Big Nose and Agrabah - Marketplace beside them. Each mutating read
        gets a fresh state."""
        e=self.e
        def fresh():
            s,uid,ctx=self.stacked(ready=False,damage=1,others=(NOSE,MARKET))
            return s,uid,ctx,s.players[0].board[1].uid,s.players[0].board[2].uid
        s,uid,ctx,nose,market=fresh()
        plus2=[{'op':'self_op','operation':{'op':'apply','duration':'this_turn','changes':{'strength':2},'keywords':{}}}]
        reads={
            'own_card':e.own_card(s,uid,ctx) is not None,
            'source_exerted':e.condition_holds(s,{'kind':'source_exerted'},0,uid,dict(ctx)),
            'other selector':e.targets(s,{'type':'Character','side':'own','other':True,'state':None},0,uid,context=dict(ctx))==[nose],
            'self selector':e.targets(s,{'type':'Character','side':'own','self':True,'state':None},0,uid,context=dict(ctx))==[uid],
            'self selector picks nothing':e.targets(s,{'type':'Character','side':'own','self':True,'state':None},0,uid,context=dict(ctx))==[],
            'pr_board_count other':e.quantity(s,{'kind':'pr_board_count','side':'own','other':True,'filter':{'type':'Character'}},0,uid,dict(ctx)),
            'count other':e.quantity(s,{'kind':'count','zone':'board','side':'own','other':True,'filter':{'type':'Character'}},0,uid,dict(ctx)),
            'board_count other':e.condition_holds(s,{'kind':'board_count','type':'Character','other':True,'minimum':2},0,uid,dict(ctx)),
            'self_op mode open':e.open_modes(s,[plus2,[{'op':'lore','amount':1}]],0,uid,{'event':dict(ctx)}),
        }
        s.challenge={'attacker':uid,'defender':nose,'phase':'declaration'}
        reads['source_challenging']=e.condition_holds(s,{'kind':'source_challenging'},0,uid,dict(ctx))
        s,uid,ctx,nose,market=fresh()
        before=e.stat(e.find(s,uid)[1],'strength',s)
        e._run_program(s,plus2,0,uid,{'event':dict(ctx)})
        reads['self_op +2 on the stack']=e.stat(e.find(s,uid)[1],'strength',s)-before
        s,uid,ctx,nose,market=fresh()
        group={'op':'move_group','optional_other':True,'location_reference':'event','other_modifiers':{'changes':{},'keywords':{}},
               'other_requires_complete':False}
        e.start_movement(s,group,[],0,uid,{'event':{**ctx,'event_uid':market}},None)
        reads['move_group other pool']=sorted(s.selection['pool'])==sorted([uid,nose])
        s,uid,ctx,nose,market=fresh()
        e.start_zone(s,{'op':'zone_put_under','mode':'each_other'},[],0,uid,{'event':dict(ctx)})
        reads['put_under each_other pool']=sorted(s.selection['pool'])==sorted([uid,nose])
        s,uid,ctx,nose,market=fresh()
        e._run_program(s,[{'op':'take_under'}],0,uid,{'event':dict(ctx)})
        reads['take_under']=[self.label(c) for c in s.players[0].hand]
        return reads

    def test_one_switch_flips_every_own_card_read(self):
        """expressions.SHIFTED_ONTO_SOURCE_IS_STACK is the one switch for the waiting ability's reads
        of its own card. True (reading (a)): the stack is "this character": "if this character is
        exerted" holds, "other" leaves the stack out, a "this character" selector picks it, a
        `self_op` lands on it, "him" is the stack (not one of the "other" characters), "if this
        character is challenging" holds, and "put all cards from under him" takes the covered
        Meeko. False (reading (b)): none of them: the covered card is not in play (5.1.1.8), the
        stack is another character. Not covered: "if / while this item is in play" (B29's open
        part) and the history counts' own tests (rules_tests/test_d05_part3_d16.py)."""
        import expressions
        saved=expressions.SHIFTED_ONTO_SOURCE_IS_STACK
        results={}
        try:
            for flag in (True,False):
                expressions.SHIFTED_ONTO_SOURCE_IS_STACK=flag
                results[flag]=self.own_card_reads()
        finally:
            expressions.SHIFTED_ONTO_SOURCE_IS_STACK=saved
        a=results[True]; b=results[False]
        self.assertEqual(a,{'own_card':True,'source_exerted':True,'other selector':True,'self selector':True,'self selector picks nothing':False,
                            'pr_board_count other':1,'count other':1,'board_count other':False,'self_op mode open':[0,1],
                            'source_challenging':True,'self_op +2 on the stack':2,'move_group other pool':False,
                            'put_under each_other pool':False,'take_under':[MEEKO]},'reading (a)')
        self.assertEqual(b,{'own_card':False,'source_exerted':False,'other selector':False,'self selector':False,'self selector picks nothing':True,
                            'pr_board_count other':2,'count other':2,'board_count other':True,'self_op mode open':[1],
                            'source_challenging':False,'self_op +2 on the stack':0,'move_group other pool':True,
                            'put_under each_other pool':True,'take_under':[]},'reading (b)')


if __name__=='__main__':
    unittest.main()
