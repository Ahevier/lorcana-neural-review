"""Card-text consequences for linked choices, amounts, and player roles."""
import unittest
import test_resolution
from rules_catalog import compile_effect


class LinkedChoiceChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def action(self,text,**scenario):
        program=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(program,text)
        self.e.cards['action'].update(effects=[program],cost=0)
        scenario.setdefault('hands',[['action'],[]])
        s=self.e.scenario(**scenario)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_heal_spread_waits_for_all_allocations_and_gains_actual_lore(self):
        text='Remove up to 4 damage total from any number of your characters. You gain 1 lore for each 1 damage removed this way.'
        s=self.action(text,boards=[[{'card':'hero','damage':3},{'card':'other','damage':3}],[]])
        s=self.e.step(s,{'kind':'vm_linked_heal','target':1,'amount':2})
        self.assertEqual([b.damage for b in s.players[0].board],[3,3])
        self.assertNotIn({'kind':'vm_linked_heal','target':2,'amount':3},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_linked_heal','target':2,'amount':2})
        s=self.e.step(s,{'kind':'vm_linked_finish'})
        self.assertEqual([b.damage for b in s.players[0].board],[1,1])
        self.assertEqual(s.players[0].lore,4)
        self.assertEqual([r['amount'] for r in s.history if r['event']=='healed'],[2,2])

    def test_heal_spread_can_select_zero_or_no_characters(self):
        text='Remove up to 4 damage total from any number of your characters. You gain 1 lore for each 1 damage removed this way.'
        s=self.action(text,boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'vm_linked_heal','target':1,'amount':0})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_linked_finish'}])
        s=self.e.step(s,{'kind':'vm_linked_finish'})
        self.assertEqual(s.players[0].lore,0)
        self.assertFalse(any(r['event']=='healed' for r in s.history))

    def test_one_and_only_keeps_chosen_card_and_banishes_ward_namesake(self):
        for key in ('hero','other'):
            self.e.cards[key].update(base_name='Mickey Mouse',names=['Mickey Mouse'])
        self.e.cards['other']['keywords']={'Ward':1}
        s=self.action('Choose a character. Banish all other characters with the same name as that character.',boards=[['hero'],['other']])
        self.assertEqual([b.card for b in s.players[0].board],['hero'])
        self.assertEqual(s.players[1].discard,['other'])
        self.assertEqual(len([r for r in s.history if r['event']=='chosen']),1)

    def test_sabotage_matches_shared_names_across_item_and_location(self):
        self.e.cards['item'].update(base_name='Shared',names=['Shared'])
        self.e.cards['other'].update(type='Location',base_name='Shared',names=['Shared'],move_cost=0)
        s=self.action('Banish chosen item or location and all other items or locations with the same name.',boards=[['item'],['other','hero']])
        self.assertFalse(s.players[0].board)
        self.assertEqual([b.card for b in s.players[1].board],['hero'])

    def test_family_opponent_controls_assignments_and_stack_order(self):
        text='Chosen opponent chooses 3 of their characters and returns one of those cards to their hand, puts one on the bottom of their deck, and puts one on the top of their deck.'
        s=self.action(text,boards=[[],['hero','other',{'card':'shift','under':[{'card':'hero','faceup':True}]}]],decks=[[],['item']])
        self.assertEqual(s.selection['player'],1)
        for uid in (3,1,2):
            s=self.e.step(s,{'kind':'vm_linked_family','target':uid})
        s=self.e.step(s,{'kind':'vm_linked_destination','target':2})
        self.assertEqual(s.players[1].hand,['other'])
        s=self.e.step(s,{'kind':'vm_linked_destination','target':1})
        s=self.e.step(s,{'kind':'vm_order','index':0})
        s=self.e.step(s,{'kind':'vm_linked_destination','target':3})
        s=self.e.step(s,{'kind':'vm_order','index':0})
        s=self.e.step(s,{'kind':'vm_order','index':0})
        self.assertEqual(s.players[1].deck,['shift','hero','item','hero'])
        self.assertFalse(s.players[1].board)
        self.assertEqual(len([r for r in s.history if r['event']=='chosen']),3)
        self.e.assert_invariants(s)

    def test_family_returns_hidden_stack_before_later_destination_choice(self):
        text='Chosen opponent chooses 3 of their characters and returns one of those cards to their hand, puts one on the bottom of their deck, and puts one on the top of their deck.'
        s=self.action(text,boards=[[],[{'card':'hero','under':[{'card':'song','faceup':False}]},'other','shift']])
        for uid in (1,2,3):
            s=self.e.step(s,{'kind':'vm_linked_family','target':uid})
        self.assertEqual(s.players[1].hand,[])
        s=self.e.step(s,{'kind':'vm_linked_destination','target':1})
        self.assertEqual(s.players[1].hand,['hero','song'])
        self.assertEqual(self.e.observation(s,1)['players'][1]['hand'],['hero','song'])
        self.assertIsNone(self.e.observation(s,0)['players'][1]['hand'])
        self.assertEqual(s.selection['kind'],'linked_family')
        self.assertEqual({a['target'] for a in self.e.legal_actions(s)},{2,3})

    def test_family_with_one_character_performs_first_destination_only(self):
        text='Chosen opponent chooses 3 of their characters and returns one of those cards to their hand, puts one on the bottom of their deck, and puts one on the top of their deck.'
        s=self.action(text,boards=[[],['hero']])
        s=self.e.step(s,{'kind':'vm_linked_family','target':1})
        s=self.e.step(s,{'kind':'vm_linked_destination','target':1})
        self.assertEqual(s.players[1].hand,['hero'])
        self.assertFalse(s.players[1].deck)

    def test_time_to_go_uses_under_count_before_banishment(self):
        text='Banish chosen character of yours to draw 2 cards. If that character had a card under them, draw 3 cards instead.'
        s=self.action(text,boards=[[{'card':'hero','under':[{'card':'item','faceup':False}]}],[]],decks=[['other']*4,[]])
        self.assertEqual(s.players[0].drawn,3)
        self.assertFalse(s.players[0].board)
        self.assertEqual(s.players[0].discard[:2],['hero','item'])

    def test_second_another_target_excludes_previous_choice_before_mandatory_target(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'Opponents must choose this character for actions and abilities if able.'})]
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Deal 2 damage to chosen character. Then, you may deal 1 damage to another chosen character.'})])
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['hero','other']])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        s=self.e.step(s,{'kind':'vm_optional','accept':True})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_target','target':2}])
        s=self.e.step(s,{'kind':'vm_target','target':2})
        self.assertEqual([b.damage for b in s.players[1].board],[2,1])

    def test_two_singers_ready_and_cannot_quest_after_i2i(self):
        text="Each player draws 2 cards and gains 2 lore. If 2 or more characters sang this song, ready them. They can't quest for the rest of this turn."
        self.e.cards['song'].update(cost=9,keywords={'Sing Together':9},effects=[compile_effect({'type':'action','effect':text})])
        self.e.cards['hero']['cost']=5;self.e.cards['other']['cost']=4
        s=self.e.scenario(hands=[['song'],[]],boards=[[{'card':'hero','dry':True},{'card':'other','dry':True}],[]],decks=[['item']*3,['hero']*3])
        s=self.e.step(s,{'kind':'begin_singing','index':0})
        for uid in (1,2):
            s=self.e.step(s,{'kind':'choose_singer','source':uid})
        s=self.e.step(s,{'kind':'finish_singing'})
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual([p.drawn for p in s.players],[2,2])
        self.assertEqual([p.lore for p in s.players],[2,2])
        self.assertTrue(all(b.ready and b.no_quest for b in s.players[0].board))
        self.assertFalse(any(a['kind']=='quest' for a in self.e.legal_actions(s)))

    def test_one_singer_has_no_i2i_ready_or_quest_restriction(self):
        text="Each player draws 2 cards and gains 2 lore. If 2 or more characters sang this song, ready them. They can't quest for the rest of this turn."
        self.e.cards['song'].update(cost=9,keywords={'Sing Together':9},effects=[compile_effect({'type':'action','effect':text})])
        self.e.cards['hero']['cost']=9
        s=self.e.scenario(hands=[['song'],[]],boards=[[{'card':'hero','dry':True}],[]],decks=[['item']*3,['other']*3])
        s=self.e.step(s,{'kind':'sing','index':0,'source':1})
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertFalse(s.players[0].board[0].ready)
        self.assertFalse(s.players[0].board[0].no_quest)

    def test_hana_zero_healing_still_gives_under_character_resist(self):
        text="Remove up to 2 damage from chosen character. If there's a card under that character, they gain Resist +1 until the start of your next turn."
        s=self.action(text,boards=[[{'card':'hero','under':[{'card':'item','faceup':False}]}],[]])
        self.assertEqual(self.e.keywords(s,s.players[0].board[0]).get('Resist'),1)
        self.assertFalse(any(r['event']=='healed' for r in s.history))

    def test_darkwing_healing_amount_is_chosen_after_name_replacement(self):
        self.e.cards['hero'].update(base_name='Darkwing Duck',names=['Darkwing Duck'],willpower=9)
        text='Remove up to 2 damage from chosen character. If a character named Darkwing Duck is chosen, remove up to 4 damage instead.'
        self.e.cards['action'].update(effects=[compile_effect({'type':'action','effect':text})],cost=0)
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','damage':5}],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual({a['amount'] for a in self.e.legal_actions(s)},set(range(5)))
        s=self.e.step(s,{'kind':'resolve_action','target':1,'amount':4})
        self.assertEqual(s.players[0].board[0].damage,1)

    def test_scrooge_draws_only_lore_actually_lost(self):
        for lore,drawn in [(0,0),(1,1),(4,1)]:
            s=self.action('Each opponent loses 1 lore. Draw a card for each 1 lore lost this way.',lore=(0,lore),decks=[['hero'],[]])
            self.assertEqual(s.players[0].drawn,drawn)

    def test_performance_review_reads_lore_after_exertion(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'While this character is exerted, this character gets +2 ◊.'})]
        s=self.action("⟳ chosen ready character of yours to draw cards equal to that character's ◊.",boards=[['hero'],[]],decks=[['other']*4,[]])
        self.assertFalse(s.players[0].board[0].ready)
        self.assertEqual(s.players[0].drawn,3)

    def test_sleepy_hollow_grants_evasive_to_quester_after_location_is_banished(self):
        self.e.cards['item'].update(type='Location',move_cost=0,effects=[compile_effect({'type':'triggered','effect':'Whenever a character quests while here, you may banish this location to gain 2 lore and give them Evasive until the start of your next turn.'})])
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'location':2},'item'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))
        self.assertIsNone(self.e.find(s,2)[1])
        self.assertIn('Evasive',self.e.keywords(s,self.e.find(s,1)[1]))
        self.assertEqual(s.players[0].lore,3)


if __name__=='__main__':
    unittest.main()
