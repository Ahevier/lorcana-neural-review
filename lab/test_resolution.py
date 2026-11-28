"""Official-rule choice, privacy, and effect-ordering conformance examples."""
from copy import deepcopy
import unittest

from engine import Engine
from rules_catalog import compile_catalog,compile_effect


class ResolutionChecks(unittest.TestCase):
    def setUp(self):
        c=compile_catalog()
        template=deepcopy(next(d for d in c['definitions'].values() if d['type']=='Character' and not d['effects'] and not d['keywords'] and not d['statics']))
        definitions={}
        for key,kind in [('hero','Character'),('other','Character'),('item','Item'),('song','Action'),('action','Action'),('shift','Character')]:
            d=deepcopy(template)
            d.update(id=key,label=key,type=kind,cost=2,strength=2,willpower=5,lore=1,
                     base_name=key,names=[key],keywords={},effects=[],statics=[],song=key=='song',
                     classifications=['Song'] if key=='song' else ['Hero'] if key=='hero' else [])
            definitions[key]=d
        definitions['shift'].update(base_name='hero',names=['hero'],keywords={'Shift':1},shift_names=['hero'])
        c['definitions']=definitions
        self.e=Engine(c)

    def card(self,text):
        ability=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(ability,text)
        self.e.cards['action']['effects']=[ability]

    def play(self,s):
        return self.e.step(s,{'kind':'play','index':0,'exerted':False})

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_6_7_second_chosen_target_is_selected_after_prior_effect(self):
        self.card('Banish chosen character. Exert chosen character.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','other'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[0].discard,['hero'])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_target','target':2}])
        s=self.e.step(s,{'kind':'vm_target','target':2})
        self.assertFalse(s.players[0].board[0].ready)

    def test_look_private_card_ids_are_not_exposed_to_opponent(self):
        self.card('Look at the top 3 cards of your deck. You may reveal a character card and put it into your hand. Put the rest on the bottom of your deck in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','hero','song','other'],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['item','hero','song'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_look_take','index':1},{'kind':'vm_look_finish'}])

    def test_look_reveal_take_is_not_a_draw_and_remaining_order_is_a_choice(self):
        self.card('Look at the top 3 cards of your deck. You may reveal a character card and put it into your hand. Put the rest on the bottom of your deck in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','hero','song','other'],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        s=self.e.step(s,{'kind':'vm_look_take','index':1})
        s=self.e.step(s,{'kind':'vm_look_order','index':1})
        s=self.e.step(s,{'kind':'vm_look_order','index':0})
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].deck,['other','song','item'])
        self.assertEqual(s.public_events,[{'event':'reveal','player':0,'card':'hero'}])

    def test_look_may_decline_eligible_card_but_still_orders_remaining(self):
        self.card('Look at the top 2 cards of your deck. You may reveal a character card and put it into your hand. Put the rest on the bottom of your deck in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','other'],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        s=self.e.step(s,{'kind':'vm_look_finish'})
        s=self.e.step(s,{'kind':'vm_look_order','index':0})
        s=self.e.step(s,{'kind':'vm_look_order','index':0})
        self.assertFalse(s.players[0].hand)
        self.assertEqual(s.players[0].deck,['other','hero','item'])

    def test_look_at_short_deck_does_as_much_as_possible(self):
        self.card('Look at the top 4 cards of your deck. You may reveal an item card and put it into your hand. Put the rest on the bottom of your deck in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['item'],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        s=self.e.step(s,{'kind':'vm_look_take','index':0})
        s=self.e.step(s,{'kind':'vm_look_finish'})
        self.assertEqual(s.players[0].hand,['item'])
        self.assertIsNone(s.selection)

    def test_top_two_order_preserves_top_choice_and_buries_other(self):
        self.card('Look at the top 2 cards of your deck. Put one on the top of your deck and the other on the bottom.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','other'],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        s=self.e.step(s,{'kind':'vm_look_finish'})
        s=self.e.step(s,{'kind':'vm_look_top','index':1})
        s=self.e.step(s,{'kind':'vm_look_order','index':1})
        self.assertEqual(s.players[0].deck,['item','other','hero'])

    def test_recover_selects_public_discard_not_deck_or_hand(self):
        self.card('Return a character card from your discard to your hand.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','hero'],[]],ink=(2,0))
        s.players[0].discard.extend(s.players[0].deck);s.players[0].deck=[]
        s=self.resolve(self.play(s))
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_recover','index':1}])
        s=self.e.step(s,{'kind':'vm_recover','index':1})
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].discard,['item','action'])

    def test_bottom_of_deck_shift_stack_has_explicit_order(self):
        self.card("Put chosen opposing character on the bottom of their player's deck.")
        s=self.e.scenario(hands=[['action'],[]],boards=[[],[{'card':'shift','under':[{'card':'hero','faceup':True}]}]],
                          decks=[[],['other']],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.selection['player'],1)
        self.assertEqual(len(s.limbo),2)
        s=self.e.step(s,{'kind':'vm_order','index':1})
        s=self.e.step(s,{'kind':'vm_order','index':0})
        self.assertEqual(s.players[1].deck,['other','hero','shift'])

    def test_global_song_trigger_waits_until_action_finishes(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a song, you may draw a card.'})]
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'Gain 1 lore.'})]
        s=self.e.scenario(hands=[['song'],[]],boards=[['hero'],[]],decks=[['other'],[]],ink=(2,0))
        s=self.play(s)
        self.assertTrue(s.bag and s.pending)
        self.assertTrue(all(a['kind']=='resolve_action' for a in self.e.legal_actions(s)))
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,1)

    def test_once_limit_checks_resolution_not_which_trigger_arrived_first(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Once per turn, whenever you draw a card, gain 1 lore.'})]
        self.card('Draw 2 cards.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['other','item'],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        self.assertEqual(len(s.bag),2)
        s=self.e.step(s,{'kind':'resolve','index':1,'target':None})
        # 6.1.13.2: the other copy of the trigger has nothing left to do, so it offers no choice
        # (it used to offer a meaningless target step, review of the B1 fix).
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve','index':0,'limit_reached':True}])
        s=self.e.step(s,{'kind':'resolve','index':0,'limit_reached':True})
        self.assertEqual(s.players[0].lore,1)

    def test_start_trigger_resolves_before_turn_draw(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'At the start of your turn, gain 1 lore.'})]
        s=self.e.scenario(boards=[[],['hero']],decks=[['other'],['item']])
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(s.phase,'starting')
        self.assertEqual(s.players[1].drawn,0)
        s=self.resolve(s)
        self.assertEqual((s.players[1].lore,s.players[1].drawn),(1,1))

    def test_identical_copies_have_distinct_internal_identity(self):
        s=self.e.scenario(hands=[['hero','hero'],[]])
        self.assertEqual(s.players[0].hand[0],s.players[0].hand[1])
        self.assertNotEqual(s.players[0].hand[0].instance,s.players[0].hand[1].instance)
        observed=self.e.observation(s,0)['players'][0]['hand']
        self.assertTrue(all(type(c) is str and not hasattr(c,'instance') for c in observed))

    def test_physical_conservation_catches_copy_duplication_with_same_names(self):
        s=self.e.scenario(hands=[['hero','hero'],[]])
        s.players[0].hand[0]=s.players[0].hand[1]
        with self.assertRaises(AssertionError):
            self.e.assert_invariants(s)

    def test_another_card_excludes_only_the_source_copy(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When this character is banished, return another character card from your discard to your hand.'})]
        self.card('Banish chosen character.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['hero'],[]],ink=(2,0))
        s.players[0].discard.append(s.players[0].deck.pop())
        other_instance=s.players[0].discard[0].instance
        source_instance=s.players[0].board[0].card.instance
        s=self.play(s); s=self.e.step(s,{'kind':'resolve_action','target':1})
        s=self.resolve(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_recover','index':0}])
        s=self.e.step(s,{'kind':'vm_recover','index':0})
        self.assertEqual(s.players[0].hand[0].instance,other_instance)
        self.assertIn(source_instance,[c.instance for c in s.players[0].discard])



class LimitedAbilityChecks(unittest.TestCase):
    """B1 (rules 6.1.1, 6.1.13.2): a once-limited ability is used up only when it fully resolved.

    A declined "may" (6.1.4), a false "if" (6.2.4) or an effect that can't happen leaves it not
    fully resolved; a triggered one is added to the bag every time and checks its limit as it
    resolves (the Taffyta Muttonfudge example). Real catalog cards."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.big=cls.by['Abigail Callaghan - Seasoned Test Pilot']

    def acts(self,s):
        return self.e.legal_actions(s)

    def activations(self,s,uid):
        return [a for a in self.acts(s) if a['kind']=='activate' and a['source']==uid]

    def settle(self,s):
        while s.selection or s.bag or s.pending:
            s=self.e.step(s,next(a for a in self.acts(s) if not a.get('skip') and a.get('accept') is not False))
        return s

    def test_a_costless_once_ability_is_used_by_doing_its_first_step(self):
        """Rapunzel - Escaping the Tower: an activated ability (1.6.1) whose discard is its cost (1.6.1.2). With a card no
        "skip" follows, and a full resolution spends it (6.1.1, 6.1.13.2). With an empty hand it isn't
        offered, as the rules require: a cost must be payable in full to use the ability (1.5.2,
        4.4.3.4; engine-rs/docs/RULES-DECISIONS.md)."""
        e=self.e
        s=e.scenario(hands=[[],[]],boards=[[self.by['Rapunzel - Escaping the Tower']],[]],
                     decks=[[self.filler]*5,[self.filler]*5])
        self.assertEqual(self.activations(s,1),[],'no card to discard: the use would change nothing')
        s=e.scenario(hands=[[self.filler]*2,[]],boards=[[self.by['Rapunzel - Escaping the Tower']],[]],
                     decks=[[self.filler]*5,[self.filler]*5])
        s=e.step(s,self.activations(s,1)[0])
        self.assertFalse(any(a.get('skip') for a in self.acts(s)),'using it was the yes')
        s=self.settle(s)
        self.assertEqual(len(s.players[0].hand),1)
        self.assertEqual(self.activations(s,1),[],'fully resolved: spent this turn')

    def test_declined_trigger_does_not_use_up_the_limit(self):
        e=self.e
        s=e.scenario(boards=[[self.by['The Bitterwood - Underground Forest']]+[self.big]*3,[]],
                     decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        s=e.step(s,{'kind':'move','source':2,'target':1})
        s=e.step(s,next(a for a in self.acts(s) if a.get('skip')))
        self.assertEqual(len(s.players[0].hand),0)
        s=e.step(s,{'kind':'move','source':3,'target':1})
        self.assertEqual(len(s.bag),1,'added to the bag again')
        s=self.settle(s)
        self.assertEqual(len(s.players[0].hand),1,'the declined trigger did not use it up')
        s=e.step(s,{'kind':'move','source':4,'target':1})
        self.assertEqual(len(s.bag),1,'still added to the bag ...')
        s=self.settle(s)
        self.assertEqual(len(s.players[0].hand),1,'... and resolves with no effect')

    def test_pongo_is_used_by_paying_and_an_otherwise_branch_spends_it(self):
        """Pongo - Determined Father: using it is choosing to pay (8.4.1). The first step pays ⬡, so it
        is a cost (6.1.5) that must be paid in full (1.5.3, Alex's ink rule): with 1 ink it isn't
        offered. With more, no decline is offered, and a miss put on the bottom ("Otherwise") is a
        full resolution."""
        e=self.e
        item=self.by['Lonely Grave']
        s=e.scenario(boards=[[self.by['Pongo - Determined Father']],[]],decks=[[item]+[self.filler]*3,[self.filler]*3],ink=(1,0))
        self.assertEqual(self.activations(s,1),[],'1 ink: the payment can\'t be made')
        s=e.scenario(boards=[[self.by['Pongo - Determined Father']],[]],decks=[[item]+[self.filler]*3,[self.filler]*3],ink=(6,0))
        s=e.step(s,self.activations(s,1)[0])
        s=e.step(s,self.acts(s)[0])
        self.assertTrue(self.acts(s) and all(a.get('accept') for a in self.acts(s)),'using it was the choice to pay')
        s=e.step(s,self.acts(s)[0])
        self.assertEqual(s.players[0].ready_ink,4)
        self.assertEqual(s.players[0].deck[-1],item,'not a character: on the bottom')
        self.assertEqual(self.activations(s,1),[],'"Otherwise" performed: fully resolved')

    def test_a_draw_from_an_empty_deck_is_not_a_full_resolution(self):
        e=self.e
        s=e.scenario(boards=[[self.by["Merlin's Shop and Smithy - Magical Market"]]+[self.big]*2,[]],
                     decks=[[],[self.filler]*3],ink=(9,0))
        s=self.settle(e.step(s,{'kind':'move','source':2,'target':1}))
        self.assertEqual(s.players[0].lore,1)
        s=self.settle(e.step(s,{'kind':'move','source':3,'target':1}))
        self.assertEqual(s.players[0].lore,2,'no card was drawn the first time: not fully resolved')

    def test_heihei_is_offered_only_at_a_location_with_another_to_go_to(self):
        """HeiHei - At the Crosswalk: "Once during your turn, if this character is at a location, you
        may move him to another location for free. If you do, gain 1 lore." Away from a location the
        effect doesn't apply (6.1.16.2). With nowhere else to go the move, the activated ability's
        cost (1.6.1, 1.6.1.2), can't be paid, so it isn't offered (1.5.2, 4.4.3.4;
        engine-rs/docs/RULES-DECISIONS.md). It used to be offered there, a use that changed nothing."""
        e=self.e
        shop=self.by["Merlin's Shop and Smithy - Magical Market"]
        s=e.scenario(boards=[[self.by['HeiHei - At the Crosswalk'],shop],[]],decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        self.assertEqual(self.activations(s,1),[],'not at a location')
        s=self.settle(e.step(s,{'kind':'move','source':1,'target':2}))
        self.assertEqual(s.players[0].board[0].location,2)
        self.assertEqual(self.activations(s,1),[],'no other location')
        s=e.scenario(boards=[[self.by['HeiHei - At the Crosswalk'],shop,shop],[]],decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        s=self.settle(e.step(s,{'kind':'move','source':1,'target':2}))
        lore=s.players[0].lore
        s=e.step(s,self.activations(s,1)[0])
        self.assertFalse(any(a.get('skip') for a in self.acts(s)),'using it was the yes')
        s=self.settle(s)
        self.assertEqual(s.players[0].board[0].location,3)
        self.assertGreaterEqual(s.players[0].lore,lore+1)
        self.assertEqual(self.activations(s,1),[],'fully resolved: spent')

    def test_four_abilities_need_their_cost_payable_to_be_used(self):
        """Four "Once during your turn, you may [A] …"
        abilities whose first step [A] is not an ink payment: Angel - Experiment 624 (choose and
        discard a card to deal 2 damage), Goliath - Transformed Warrior (choose and discard a card. If
        you do, move up to 2 damage), Rapunzel - Escaping the Tower (discard a card to give this
        character …) and Carl's House - Flying High (move chosen character from here to another
        location for free. If you do, gain 1 lore). They are activated abilities (1.6.1) whose [A]
        is their cost (1.6.1.2), which must be payable in full to use them (1.5.2, 4.4.3.4;
        engine-rs/docs/RULES-DECISIONS.md). So each is offered only while [A] can be done."""
        e=self.e
        for name in ('Angel - Experiment 624','Goliath - Transformed Warrior','Rapunzel - Escaping the Tower'):
            s=e.scenario(hands=[[],[]],boards=[[self.by[name]],[self.big]],decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
            self.assertEqual(self.activations(s,1),[],f'{name}: no card to discard, not offered (pending ruling)')
            s=e.scenario(hands=[[self.filler],[]],boards=[[self.by[name]],[self.big]],decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
            self.assertEqual(len(self.activations(s,1)),1,f'{name}: a card to discard, offered')
        house=self.by["Carl's House - Flying High"]
        place=self.by['Zootopia - Tundratown']
        walker=self.by['Big Nose - Lovesick Poet']
        s=e.scenario(boards=[[house,walker],[]],decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        self.assertEqual(self.activations(s,1),[],'no character here, no other location')
        s=self.settle(e.step(s,{'kind':'move','source':2,'target':1}))
        self.assertEqual(s.players[0].board[1].location,1)
        self.assertEqual(self.activations(s,1),[],'a character here, no other location: not offered (pending ruling)')
        s=e.scenario(boards=[[house,walker,place],[]],decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        self.assertEqual(self.activations(s,1),[],'no character here: not offered (pending ruling)')
        s=self.settle(e.step(s,{'kind':'move','source':2,'target':1}))
        self.assertEqual(len(self.activations(s,1)),1,'a character here and another location: offered')

    def test_chief_tui_top_keeps_it_and_bottom_spends_it(self):
        """Chief Tui - Weaving a Tale: "… look at the top card of your deck. You may put it on either
        the top or the bottom of your deck." Back on top changes nothing, the same as declining the
        "may" (6.1.4): not fully resolved (6.1.1). The bottom spends it; a third trigger then has
        nothing to choose (6.1.13.2)."""
        e=self.e
        jump=self.by['One Jump Ahead']
        s=e.scenario(hands=[[jump,self.filler,jump],[]],boards=[[self.by['Chief Tui - Weaving a Tale']],[]],
                     decks=[[self.filler]*8,[self.filler]*3],ink=(9,0))
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play' and s.players[0].hand[a['index']]==jump))
        while not any(a.get('kind')=='vm_reveal_place' for a in self.acts(s)):
            s=e.step(s,self.acts(s)[0])
        s=e.step(s,{'kind':'vm_reveal_place','destination':'top'})
        s=self.settle(s)
        self.assertEqual(s.resolved_counts,{},'put back on top: not fully resolved')
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='ink'))
        while not any(a.get('kind')=='vm_reveal_place' for a in self.acts(s)):
            s=e.step(s,self.acts(s)[0])
        deck=len(s.players[0].deck)
        s=e.step(s,{'kind':'vm_reveal_place','destination':'bottom'})
        s=self.settle(s)
        self.assertEqual(len(s.players[0].deck),deck)
        self.assertEqual(list(s.resolved_counts.values()),[1],'the bottom: fully resolved')
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play' and s.players[0].hand[a['index']]==jump))
        while s.pending or s.bag or s.selection:
            self.assertFalse(any(a.get('kind')=='vm_reveal_place' for a in self.acts(s)),'spent: no choice')
            s=e.step(s,self.acts(s)[0])

    def test_doing_as_much_as_possible_is_a_full_resolution(self):
        """Bruno Madrigal - Oasis Oracle: "… you may look at the top 2 cards of your deck. Put one into
        your hand and the other on the bottom of your deck." With 1 card in the deck the player
        looks at it and takes it, doing as much as they can (1.2.3, the Reflection example): a
        normal, full resolution that spends the once. With no card nothing happens (6.1.1)."""
        e=self.e
        bruno=self.by['Bruno Madrigal - Oasis Oracle']
        for deck,spent in (([self.filler],True),([],False)):
            s=e.scenario(boards=[[bruno,{'card':self.big,'dry':True,'damage':2}],[]],decks=[deck,[self.filler]*3])
            s=e.step(s,{'kind':'quest','source':1})
            while not any(a.get('target')==2 for a in self.acts(s)):
                s=e.step(s,self.acts(s)[0])
            s=self.settle(e.step(s,next(a for a in self.acts(s) if a.get('target')==2)))
            self.assertEqual(s.players[0].board[1].damage,0)
            self.assertEqual(bool(s.resolved_counts),spent,deck)

    def test_a_false_if_and_no_legal_target_do_not_use_it_up(self):
        """Ariel - Ethereal Voice ("… whenever you play a song, if there's a card under this character,
        you may draw a card"): a false "if" resolves with no effect (6.2.4). Norton Nimnul -
        Misanthropic Genius ("… whenever you play an item, chosen opposing character gets -2 ¤"):
        with no opposing character there is no legal choice (1.7.7). Neither uses up the once."""
        e=self.e
        song=self.by["But I'm Much Faster"]
        s=e.scenario(hands=[[song]*2,[]],boards=[[self.by['Ariel - Ethereal Voice']],[]],decks=[[self.filler]*5,[self.filler]*3],ink=(9,0))
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a['kind']=='play')))
        self.assertEqual((len(s.players[0].hand),s.resolved_counts),(1,{}))
        s.players[0].board[0].under.append({'card':s.players[0].deck.pop(),'faceup':False})
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a['kind']=='play')))
        self.assertEqual(len(s.players[0].hand),1,'drew 1 for the song played')
        self.assertEqual(list(s.resolved_counts.values()),[1])
        potato=self.by['Potato']
        s=e.scenario(hands=[[potato]*2,[]],boards=[[self.by['Norton Nimnul - Misanthropic Genius']],[]],decks=[[self.filler]*5,[self.filler]*3],ink=(9,0))
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a['kind']=='play')))
        self.assertEqual(s.resolved_counts,{},'no legal choice: not used up')

    def test_an_exhausted_limit_offers_no_choice(self):
        """6.1.13.2: a limited ability that has already fully resolved resolves with no effect, so its
        trigger offers nothing to choose (no "may", no target)."""
        e=self.e
        s=e.scenario(boards=[[self.by['The Bitterwood - Underground Forest']]+[self.big]*2,[]],
                     decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        s=e.step(s,{'kind':'move','source':2,'target':1})
        self.assertIn({'kind':'resolve','index':0,'skip':True},self.acts(s),'the first: a "may"')
        s=self.settle(s)
        s=e.step(s,{'kind':'move','source':3,'target':1})
        self.assertEqual(self.acts(s),[{'kind':'resolve','index':0,'limit_reached':True}],'spent: nothing to choose')
        s=e.step(s,self.acts(s)[0])
        self.assertEqual(len(s.players[0].hand),1)

    def test_two_copies_check_their_own_once(self):
        """6.1.13.2: "If a player has two or more abilities with the same name, each ability checks
        independently." Spending one Pongo's once leaves the other's."""
        e=self.e
        pongo=self.by['Pongo - Determined Father']
        s=e.scenario(boards=[[pongo,pongo],[]],decks=[[self.filler]*5,[self.filler]*3],ink=(9,0))
        s=self.settle(e.step(s,self.activations(s,1)[0]))
        self.assertEqual(self.activations(s,1),[])
        self.assertEqual(len(self.activations(s,2)),1)

    def test_readying_a_ready_character_and_moving_no_damage_do_not_use_it_up(self):
        """Lenny - Toy Binoculars ("… whenever you play an action, you may ready this character"):
        readying a character that is already ready changes nothing (6.1.1), so the next action can
        ready him. Goliath - Transformed Warrior ("… you may choose and discard a card. If you do,
        move up to 2 damage from this character to chosen opposing character"): with no damage the
        move is 0, "up to" allows it (6.1.3) but nothing happens, so the ability stays usable."""
        e=self.e
        scout=self.by['Scout Ahead']
        s=e.scenario(hands=[[scout]*2,[]],boards=[[self.by['Lenny - Toy Binoculars']],[]],decks=[[self.filler]*5,[self.filler]*3],ink=(9,0))
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a['kind']=='play')))
        self.assertEqual(s.resolved_counts,{},'already ready: not fully resolved')
        s.players[0].board[0].ready=False
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a['kind']=='play')))
        self.assertTrue(s.players[0].board[0].ready,'the second action readies him')
        self.assertEqual(list(s.resolved_counts.values()),[1])
        s=e.scenario(hands=[[self.filler]*2,[]],boards=[[self.by['Goliath - Transformed Warrior']],[self.big]],decks=[[self.filler]*5,[self.filler]*3])
        s=self.settle(e.step(s,self.activations(s,1)[0]))
        self.assertEqual((len(s.players[0].hand),s.resolved_counts),(1,{}),'discarded, moved 0: not fully resolved')
        self.assertEqual(len(self.activations(s,1)),1)
        s.players[0].board[0].damage=2
        s=e.step(s,self.activations(s,1)[0])
        while s.pending or s.selection or s.bag:
            acts=self.acts(s)
            s=e.step(s,next((a for a in acts if a.get('amount')==2),acts[0]))
        self.assertEqual((s.players[0].board[0].damage,s.players[1].board[0].damage),(0,2))
        self.assertEqual(self.activations(s,1),[],'damage moved: spent')

    def test_if_you_do_restriction_needs_the_ready_to_happen(self):
        """Goofy - Marley's Clumsy Spirit ("you may ready chosen character. If you do, they can't quest
        for the rest of this turn") and Abby Park - Over the Top ("Once during your turn, whenever you
        play a song, you may ready this character. If you do, she can't quest or challenge for the
        rest of this turn"). Readying turns an exerted card upright (5.1.1.1), so a ready card isn't
        readied, and "If [A] can't be completely performed, the effect can't continue in sequence"
        (6.1.5.1): no restriction. `_ready` used to count a ready card as readied."""
        e=self.e
        goofy=self.by["Goofy - Marley's Clumsy Spirit"]
        for exerted in (False,True):
            s=e.scenario(hands=[[goofy],[]],boards=[[self.big],[]],decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
            s.players[0].board[0].ready=not exerted
            s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play' and not a.get('singers')))
            s=self.settle(e.step(s,next(a for a in self.acts(s) if a.get('target')==1)))
            b=s.players[0].board[0]
            self.assertTrue(b.ready)
            self.assertEqual(b.no_quest,exerted,'restricted only when it was readied')
        song=self.by['One Jump Ahead']
        s=e.scenario(hands=[[song]*2,[]],boards=[[self.by['Abby Park - Over the Top']],[]],
                     decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        cast=lambda s:next(a for a in self.acts(s) if a['kind']=='play' and not a.get('singers'))
        s=self.settle(e.step(s,cast(s)))
        abby=s.players[0].board[0]
        self.assertEqual((abby.ready,abby.no_quest,abby.no_challenge),(True,False,False),'she was ready: no restriction')
        self.assertEqual(s.resolved_counts,{},'and not fully resolved (6.1.1): the once is unused')
        abby.ready=False
        s=self.settle(e.step(s,cast(s)))
        abby=s.players[0].board[0]
        self.assertEqual((abby.ready,abby.no_quest,abby.no_challenge),(True,True,True),'readied, then restricted')


class DiscardForDamageResistChecks(unittest.TestCase):
    """When "[A] to deal 2 damage" reads Resist depends on what the discard is (docs/RULES-DECISIONS.md
    in engine-rs, section 5).

    Angel - Experiment 624: "UNTOUCHABLE While you have no cards in your hand, this character gains
    Resist +2. GOOD AIM Once during your turn, you may choose and discard a card to deal 2 damage to
    chosen character." GOOD AIM is an activated ability: the discard is its cost (1.6.1.2), paid
    before the effect resolves (4.4.3.4, 4.4.4). Angel aiming at herself with her last card takes 0;
    with a card left in hand she takes 2. The reduction used to be fixed before the discard.

    David Xanatos - Steel Clan Leader: "When you play this character, you may choose and discard a
    card to deal 2 damage to chosen character." A triggered ability: the discard is part of the
    effect (6.1.5, 6.1.5.1), whose damage is calculated first, Resist included (6.7.2.2, 1.9.4.2),
    and dealt after the discard (6.7.2.3). Aimed at your own Megavolt - Electrical Menace ("While
    you have no cards in your hand, this character gains Resist +2") with your last card, he deals
    2: Megavolt had no Resist when the damage was calculated."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def settle_aiming_at(self,s,uid):
        e=self.e
        while s.selection or s.bag or s.pending:
            acts=e.legal_actions(s)
            pick=next((a for a in acts if a.get('target')==uid),None) or acts[0]
            s=e.step(s,pick)
        return s

    def aim_at_herself(self,hand):
        e=self.e
        angel=self.by['Angel - Experiment 624']
        s=e.scenario(hands=[[self.filler]*hand,[]],boards=[[angel],[]],decks=[[self.filler]*5,[self.filler]*5])
        s=e.step(s,next(a for a in e.legal_actions(s) if a['kind']=='activate' and a['source']==1))
        s=self.settle_aiming_at(s,1)
        self.assertEqual(len(s.players[0].hand),hand-1,'the card was discarded')
        return s.players[0].board[0].damage

    def test_resist_is_read_after_the_discard(self):
        self.assertEqual(self.aim_at_herself(1),0,'her last card: Resist +2 by the time the damage is dealt')
        self.assertEqual(self.aim_at_herself(2),2,'a card left in hand: no Resist')

    def xanatos_at_megavolt(self,others):
        e=self.e
        xanatos=self.by['David Xanatos - Steel Clan Leader']
        megavolt=self.by['Megavolt - Electrical Menace']
        s=e.scenario(hands=[[xanatos]+[self.filler]*others,[]],boards=[[megavolt],[]],
                     decks=[[self.filler]*5,[self.filler]*5],ink=(3,0))
        s=e.step(s,next(a for a in e.legal_actions(s) if a['kind']=='play' and s.players[0].hand[a['index']]==xanatos))
        s=self.settle_aiming_at(s,1)
        self.assertEqual(len(s.players[0].hand),others-1,'the card was discarded')
        return s.players[0].board[0].damage

    def test_a_triggered_discard_does_not_change_the_calculated_damage(self):
        self.assertEqual(self.xanatos_at_megavolt(1),2,'calculated before the discard: Megavolt had no Resist')
        self.assertEqual(self.xanatos_at_megavolt(2),2,'a card left in hand: no Resist either way')

if __name__=='__main__':
    unittest.main()
