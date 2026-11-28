"""Every in-play choice emits once; references and automatic groups do not."""
from copy import deepcopy
import unittest

from engine import Engine
from chosen_rules import compile_chosen
from rules_catalog import compile_effect


class ChosenChecks(unittest.TestCase):
    def setUp(self):
        definitions={}
        for key,kind in [('hero','Character'),('other','Character'),('item','Item'),('song','Action'),('action','Action'),('shift','Character'),('location','Location')]:
            definitions[key]={'id':key,'label':key,'type':kind,'cost':2,'strength':2,'willpower':5,'lore':1,
                'base_name':key,'names':[key],'keywords':{},'effects':[],'statics':[],'song':key=='song',
                'classifications':['Song'] if key=='song' else ['Hero'] if key=='hero' else [],
                'colors':['Amber'],'inkable':True,'move_cost':0}
        definitions['action']['cost']=0
        definitions['shift'].update(base_name='hero',names=['hero'],keywords={'Shift':1},shift_names=['hero'])
        self.e=Engine({'definitions':definitions,'catalog_sha256':'chosen-fixture'})

    def tod(self):
        ability=compile_chosen({'type':'triggered','effect':"Twice during your turn, whenever this character is chosen for an action or an item's ability, you may ready him."})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]

    def flynn(self):
        ability=compile_chosen({'type':'triggered','effect':'Whenever an opponent chooses this character for an action or ability, they choose and discard a card.'})
        self.assertIsNotNone(ability)
        self.e.cards['other']['effects']=[ability]

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def program(self,s,text,source=None,source_type='Action',choice=None):
        program=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(program,text)
        program['event_context']={'source_type':source_type,'source_card':'action'}
        if source is not None:
            _,b=self.e.find(s,source)
            program['event_context'].update(self.e.source_snapshot(s,b))
        self.e._execute(s,program,0,source,choice or {})
        return s

    def chosen(self,s):
        return [row for row in s.history if row['event']=='chosen']

    def test_action_choice_queues_once_and_preserves_observer_source_type(self):
        self.tod()
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Chosen character gets +1 ¤ this turn.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','ready':False}],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(len(s.bag),1)
        self.assertFalse(s.players[0].board[0].ready)
        self.assertEqual(s.bag[0]['effect']['event_context']['source_type'],'Character')
        self.assertEqual(self.chosen(s)[0]['choosing_source_type'],'Action')
        s=self.resolve(s)
        self.assertTrue(s.players[0].board[0].ready)

    def test_character_ability_selection_emits_but_does_not_trigger_item_or_action_listener(self):
        self.tod()
        self.e.cards['other']['effects']=[compile_effect({'type':'activated','costs':['⟳'],'effect':'Chosen character gets +1 ¤ this turn.'})]
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'other'],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(len(self.chosen(s)),1)
        self.assertEqual(self.chosen(s)[0]['choosing_source_type'],'Character')
        self.assertEqual(s.bag,[])

    def test_opposing_character_ability_triggers_flynn_then_chooser_discards(self):
        self.flynn()
        self.e.cards['hero']['effects']=[compile_effect({'type':'activated','costs':['⟳'],'effect':'Chosen character gets +1 ¤ this turn.'})]
        s=self.e.scenario(hands=[['song'],[]],boards=[['hero'],['other']])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        s=self.e.step(s,{'kind':'resolve_action','target':2})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.selection['player'],0)
        s=self.e.step(s,{'kind':'discard_choice','indices':[0]})
        self.assertEqual(s.players[0].discard,['song'])

    def test_already_bagged_chosen_trigger_survives_selected_target_return(self):
        self.flynn()
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Return chosen character to their player's hand."})]
        s=self.e.scenario(hands=[['action','song'],[]],boards=[[],['other']])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[1].hand,['other'])
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s);s=self.e.step(s,{'kind':'discard_choice','indices':[0]})
        self.assertEqual(s.players[0].discard,['action','song'])

    def test_additional_cost_that_does_not_say_chosen_chooses_nothing(self):
        # B2 (rules 1.7.3, 6.1.3): "⟳ one of your Hero characters" exerts a character without
        # choosing it, so Tod's "whenever this character is chosen for an action or an item's
        # ability" doesn't trigger. This test used to expect a chosen record and Tod readying;
        # a cost that does say chosen is CostChoiceChecks.test_banish_chosen_character_of_yours_is_chosen.
        self.tod()
        self.e.cards['item']['effects']=[compile_effect({'type':'activated','costs':['Banish this item','⟳ one of your Hero characters'],'effect':'Gain 1 lore.'})]
        s=self.e.scenario(boards=[['hero','item'],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        self.assertEqual(self.chosen(s),[])
        self.assertFalse(s.players[0].board[0].ready)
        self.assertEqual(len(s.bag),0)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        self.assertEqual(len(s.bag),0)
        self.assertFalse(s.players[0].board[0].ready)

    def test_covering_original_item_before_resolution_keeps_item_source_type(self):
        self.tod()
        self.e.cards['item']['effects']=[compile_effect({'type':'activated','costs':['⟳'],'effect':'Chosen character gets +1 ¤ this turn.'})]
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'potato','amount':0,'base_filter':{'type':'Item','names':['item']}}])
        s=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'hero','ready':False},'item'],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        self.e.perform_variant_shift(s,{'index':0,'source':2,'mode':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(self.chosen(s)[0]['choosing_source_type'],'Item')
        self.assertEqual(len(s.bag),1)

    def test_separate_choices_each_trigger_but_twice_limit_applies_per_turn(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],[]])
        for _ in range(3):
            self.program(s,'Chosen character gets +1 ¤ this turn.',choice={'target':1})
        self.assertEqual(len(self.chosen(s)),3)
        self.assertEqual(len(s.bag),3)
        for _ in range(3):
            s=self.resolve(s)
            self.e._exert(s,0,s.players[0].board[0])
        self.assertEqual(len([r for r in s.history if r['event']=='readied']),2)

    def test_group_and_fixed_references_do_not_choose(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'other'],[]])
        self.program(s,'Your characters get +1 ¤ this turn.')
        self.e._run_program(s,[{'op':'apply','ref_uid':1,'duration':'this_turn','changes':{'strength':1}}],0,None,{'event':{'source_type':'Action'}})
        self.assertEqual(self.chosen(s),[])
        self.assertEqual(s.bag,[])

    def test_turn_action_shift_base_selection_is_not_an_ability_choice(self):
        self.tod()
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(self.chosen(s),[])
        self.assertEqual(s.bag,[])

    def test_movement_stages_record_character_and_location_once(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'location'],[]])
        self.program(s,'Move chosen character to a location for free.')
        s=self.e.step(s,{'kind':'vm_move_character','target':1})
        s=self.e.step(s,{'kind':'vm_move_location','target':2})
        self.assertEqual([row['uid'] for row in self.chosen(s)],[1,2])
        self.assertEqual(len(s.bag),1)

    def test_source_bound_choose_records_one_item_ability_choice(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'item'],[]])
        self.program(s,'Choose a character of yours. While this item is in play, that character gains Evasive.',source=2)
        s=self.e.step(s,{'kind':'vm_applied_target','target':1})
        self.assertEqual([r['uid'] for r in self.chosen(s)],[1])
        self.assertEqual(len(s.bag),1)

    def test_zone_selected_under_recipient_records_once(self):
        self.tod()
        self.e.cards['hero']['keywords']={'Boost':1}
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],[]],decks=[['song','item'],[]])
        self.program(s,'Put the top card of your deck facedown under one of your characters or locations with Boost. If you do, draw a card.')
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':1})
        self.assertEqual(len(self.chosen(s)),1)
        self.assertEqual(len(s.bag),1)

    def test_zone_each_other_ordering_does_not_choose_recipients(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'other','item'],[]],decks=[['song','action'],[]])
        self.program(s,'Put a card from the top of your deck facedown under each of your other characters. If you do, those characters gain Ward until the start of your next turn.',source=3)
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':1})
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':2})
        self.assertEqual(self.chosen(s),[])
        self.assertEqual(s.bag,[])

    def test_reveal_character_choice_records_but_hand_reveal_does_not(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'item'],[]],hands=[['hero'],[]],decks=[['song'],[]])
        self.program(s,'Choose another character and reveal a character card in your hand. If they have the same name, draw a card.',source=2)
        s=self.e.step(s,{'kind':'vm_reveal_character','target':1})
        s=self.e.step(s,{'kind':'vm_reveal_name_pair','index':0})
        self.assertEqual([r['uid'] for r in self.chosen(s)],[1])
        self.assertEqual(len(s.bag),1)

    def test_refusal_choice_records_before_target_player_decides(self):
        self.flynn()
        s=self.e.scenario(boards=[[],['other']],decks=[['song'],[]],hands=[['item'],[]])
        self.program(s,"Choose an opposing character. If you do, draw 1 card unless that character's player puts that card on the bottom of their deck.")
        s=self.e.step(s,{'kind':'vm_choice_target','target':1})
        self.assertEqual(len(self.chosen(s)),1)
        self.assertEqual(len(s.bag),1)

    def test_two_chosen_zone_targets_each_record_once(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'other'],[]])
        self.program(s,'Choose 2 characters of yours. If one of them is cost 2 or less, return both to your hand.')
        s=self.e.step(s,{'kind':'vm_zone_return_character','target':1})
        s=self.e.step(s,{'kind':'vm_zone_return_character','target':2})
        self.assertEqual([r['uid'] for r in self.chosen(s)],[1,2])
        self.assertEqual(len(s.bag),1)

    def test_healing_numeric_choice_retains_target_without_choosing_again(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False,'damage':2},'other'],[]])
        self.program(s,'Remove up to 2 damage from chosen character.',choice={'target':1})
        self.assertEqual(s.selection['kind'],'heal_amount')
        self.assertEqual(len(self.chosen(s)),1)
        s=self.e.step(s,{'kind':'vm_heal_amount','amount':1})
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].board[0].damage,1)
        self.assertEqual(len(self.chosen(s)),1)

    def test_moved_damage_records_both_declared_choices_even_when_zero(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False,'damage':1}],['other']])
        self.program(s,'Move up to 1 damage from chosen character to chosen opposing character.',choice={'target':1,'to_target':2,'amount':0})
        self.assertEqual([row['uid'] for row in self.chosen(s)],[1,2])
        self.assertEqual(len(s.bag),1)

    def test_listener_requires_owner_turn_and_unknown_trigger_remains_uncompiled(self):
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],[]]);s.active=1
        self.program(s,'Chosen character gets +1 ¤ this turn.',choice={'target':1})
        self.assertEqual(s.bag,[])
        self.assertIsNone(compile_chosen({'type':'triggered','effect':'Whenever an opponent chooses this character for an action or ability, destroy the moon.'}))



class CostChoiceChecks(unittest.TestCase):
    """B2 (rules 1.7.3, 6.1.3): a cost is a choice only when its text says "chosen"."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def chosen(self,s):
        return [row['uid'] for row in s.history if row['event']=='chosen']

    def activate(self,s,uid):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate' and a['source']==uid))

    def test_banish_one_of_your_characters_is_not_chosen(self):
        s=self.e.scenario(boards=[[self.by['The Claw'],self.filler],[self.filler]],decks=[[self.filler]*3,[self.filler]*3],ink=(5,0))
        s=self.activate(s,1)
        self.assertNotIn(2,[b.uid for b in s.players[0].board],'the cost was paid')
        self.assertEqual(self.chosen(s),[])
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(self.chosen(s),[3],'only the returned opposing character is chosen')

    def test_banish_one_of_your_other_items_is_not_chosen(self):
        s=self.e.scenario(boards=[[self.by['Upgraded Chem Purse'],self.by['Lonely Grave']],[]],decks=[[self.filler]*5,[self.filler]*3],ink=(5,0))
        s=self.activate(s,1)
        self.assertNotIn(2,[b.uid for b in s.players[0].board])
        self.assertEqual(self.chosen(s),[])

    def test_banish_chosen_character_of_yours_is_chosen(self):
        boost=next(cid for cid,c in self.e.cards.items() if c['type']=='Character' and 'Boost' in c['keywords'])
        s=self.e.scenario(boards=[[self.by['Lonely Grave'],self.filler,boost],[]],decks=[[self.filler]*3,[self.filler]*3],ink=(5,0))
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate' and a['extra_costs'][0]['values']==[2]))
        self.assertEqual(self.chosen(s),[2])
        row=next(row for row in s.history if row['event']=='chosen')
        self.assertEqual(row['choosing_source_type'],'Item','chosen for an item\'s ability, recorded before the cost')

if __name__=='__main__':
    unittest.main()
