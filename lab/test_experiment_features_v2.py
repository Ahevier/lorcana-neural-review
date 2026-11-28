"""Public semantic distinctions, V1 compatibility, and decision-context privacy."""
from copy import deepcopy
import json
import unittest

import numpy as np

from experiment_core import make_view
from experiment_features import (ACTION_DIM,ACTION_DIM_V2,STATE_DIM,STATE_DIM_V2,
    ACTION_SHARED_INDICES_V2,ACTION_CHOICE_INDICES_V2,action_features,action_features_v2,
    state_features,state_features_v2,action_signature_v2,clear_feature_cache_v2,feature_collision_audit)
from test_experiment_core import fixture


def cards():
    result={cid:{'id':cid,'label':cid,'names':[cid],'base_name':cid,'type':'Character',
        'cost':2,'strength':2,'willpower':3,'lore':1,'inkable':True,'colors':['Ruby'],
        'classifications':['Hero'],'keywords':{},'effects':[],'statics':[]} for cid in ['a','b','l1','l2']}
    for cid in ['l1','l2']:result[cid].update(type='Location',strength=0,lore=0)
    return result


def view(actions):
    def player():return {'hand':[],'hand_size':0,'discard':[],'lore':0,'ready_ink':2,'ink_size':2,
                         'ink_drops':0,'deck_size':50,'board':[]}
    own,other=player(),player();own.update(hand=['a','b'],hand_size=2);other['hand']=None
    def permanent(uid,cid,location=None):
        return {'uid':uid,'card':cid,'ready':True,'dry':True,'damage':0,'under':[],
                'modifiers':{},'granted':{},'location':location}
    own['board']=[permanent(10,'a',30),permanent(11,'b'),permanent(30,'l1'),permanent(31,'l2')]
    other['board']=[permanent(20,'b')]
    return {'seat':0,'observation':{'seat':0,'active':0,'turn':1,'players':[own,other],
        'pending':[],'bag':[],'selection':None,'singing':None},'legal_actions':actions,'history':[]}


class FeatureV2Checks(unittest.TestCase):
    def setUp(self):clear_feature_cache_v2();self.cards=cards()

    def distinct(self,v):
        matrix=action_features_v2(self.cards,v)
        self.assertEqual(len({row.tobytes() for row in matrix}),len(matrix))
        return matrix

    def test_dimensions_and_legacy_prefixes_are_exact(self):
        v=view([{'kind':'quest','source':10},{'kind':'end'}])
        state=state_features_v2(self.cards,v);actions=action_features_v2(self.cards,v)
        self.assertEqual(state.shape,(STATE_DIM_V2,));self.assertEqual(actions.shape,(2,ACTION_DIM_V2))
        np.testing.assert_array_equal(state[:STATE_DIM],state_features(self.cards,v))
        np.testing.assert_array_equal(actions[:,:ACTION_DIM],action_features(self.cards,v))
        self.assertEqual(len(ACTION_SHARED_INDICES_V2),128)
        self.assertEqual(len(ACTION_CHOICE_INDICES_V2),384)
        self.assertEqual(set(ACTION_SHARED_INDICES_V2)|set(ACTION_CHOICE_INDICES_V2),set(range(512)))
        np.testing.assert_array_equal(actions[0,list(ACTION_SHARED_INDICES_V2)],state)
        np.testing.assert_array_equal(actions[0,list(ACTION_SHARED_INDICES_V2)],actions[1,list(ACTION_SHARED_INDICES_V2)])

    def test_equal_stats_and_old_semantic_bins_do_not_collapse_distinct_cards(self):
        v=view([{'kind':'play','index':0,'exerted':False},{'kind':'play','index':1,'exerted':False}])
        np.testing.assert_array_equal(action_features(self.cards,v)[0],action_features(self.cards,v)[1])
        self.distinct(v)

    def test_semantic_parameters_are_encoded_beyond_card_identity(self):
        self.cards['a']['effects']=[{'trigger':'played','operations':[{'op':'draw','amount':1}]}]
        self.cards['b']['effects']=[{'trigger':'played','operations':[{'op':'draw','amount':2}]}]
        v=view([{'kind':'play','index':0},{'kind':'play','index':1}])
        matrix=self.distinct(v)
        self.assertFalse(np.array_equal(matrix[0,252:276],matrix[1,252:276]))

    def test_same_card_at_two_locations_has_distinct_public_quest_context(self):
        v=view([{'kind':'quest','source':10},{'kind':'quest','source':11}])
        v['observation']['players'][0]['board'][1]['card']='a'
        v['observation']['players'][0]['board'][1]['location']=31
        np.testing.assert_array_equal(action_features(self.cards,v)[0],action_features(self.cards,v)[1])
        self.distinct(v)

    def test_shift_location_choices_are_independent_distinctions(self):
        v=view([{'kind':'shift_variant','index':0,'source':10,'sources':[10,11],'mode':0,'location':30},
                {'kind':'shift_variant','index':0,'source':10,'sources':[10,11],'mode':0,'location':31}])
        np.testing.assert_array_equal(action_features(self.cards,v)[0],action_features(self.cards,v)[1])
        self.distinct(v)

    def test_activation_effect_parameters_and_source_public_modifiers_are_encoded(self):
        effects=[{'trigger':'activate','operations':[{'op':'draw','amount':1}]},
                 {'trigger':'activate','operations':[{'op':'draw','amount':2}]}]
        self.cards['a']['effects']=effects
        v=view([{'kind':'activate','source':10,'effect':0},{'kind':'activate','source':10,'effect':1}])
        v['observation']['players'][0]['board'][0]['effects']=effects
        self.distinct(v)
        changed=deepcopy(v);changed['observation']['players'][0]['board'][0]['no_quest']=True
        self.assertFalse(np.array_equal(action_features_v2(self.cards,v),action_features_v2(self.cards,changed)))

    def test_branch_indices_and_supplied_public_branches_have_distinct_meaning(self):
        v=view([{'kind':'vm_branch','index':0},{'kind':'vm_branch','index':1}])
        v['observation']['decision_context']={'source_card':'a','branches':[
            [{'op':'draw','amount':1}],[{'op':'lore','amount':1}]]}
        self.distinct(v)
        signature=action_signature_v2(self.cards,v,0)
        self.assertEqual(signature['choice_index'],0)
        self.assertEqual(signature['selected_program'],[{'op':'draw','amount':1}])

    def test_discard_choices_resolve_cards_and_ignore_hand_positions(self):
        v=view([{'kind':'discard_choice','indices':[0]},{'kind':'discard_choice','indices':[1]}])
        self.distinct(v)
        self.assertEqual(action_signature_v2(self.cards,v,0)['selected_cards'],['a'])
        reordered=deepcopy(v);reordered['observation']['players'][0]['hand'].reverse()
        np.testing.assert_array_equal(action_features_v2(self.cards,v)[0],action_features_v2(self.cards,reordered)[1])
        self.assertEqual(action_signature_v2(self.cards,v,0),action_signature_v2(self.cards,reordered,1))

    def test_public_discard_owner_and_indices_resolve_actual_opposing_cards(self):
        v=view([{'kind':'vm_zone_pick','index':0},{'kind':'vm_zone_pick','index':1}])
        v['observation']['selection']={'kind':'zone_transform','player':0,'zone_owner':1}
        v['observation']['decision_context']={'zone':'discard','zone_owner':1}
        v['observation']['players'][1]['discard']=['a','b']
        self.distinct(v)
        self.assertEqual(action_signature_v2(self.cards,v,0)['acting_card'],'a')
        self.assertEqual(action_signature_v2(self.cards,v,1)['acting_card'],'b')

    def test_private_look_choices_encode_only_the_visible_cards(self):
        v=view([{'kind':'vm_look_take','index':0},{'kind':'vm_look_take','index':1}])
        v['observation']['selection']={'kind':'look','player':0,'visible_cards':['a','b']}
        self.distinct(v)
        v['observation']['selection']['visible_cards']=None
        self.assertNotIn('acting_card',action_signature_v2(self.cards,v,0))

    def test_named_choices_and_mode_flags_do_not_hash_to_identical_rows(self):
        self.distinct(view([{'kind':'vm_name','name':'a'},{'kind':'vm_name','name':'b'}]))
        self.distinct(view([{'kind':'vm_reveal_place','destination':'hand'},
                            {'kind':'vm_reveal_place','destination':'bottom'}]))

    def test_uid_renumbering_preserves_features_and_reusable_signatures(self):
        v=view([{'kind':'move','source':10,'target':30},{'kind':'move','source':11,'target':31}])
        changed=deepcopy(v);mapping={10:110,11:111,20:120,30:130,31:131}
        for player in changed['observation']['players']:
            for b in player['board']:
                b['uid']=mapping[b['uid']]
                if b.get('location') is not None:b['location']=mapping[b['location']]
        for action in changed['legal_actions']:
            action['source']=mapping[action['source']];action['target']=mapping[action['target']]
        np.testing.assert_array_equal(action_features_v2(self.cards,v),action_features_v2(self.cards,changed))
        self.assertEqual(action_signature_v2(self.cards,v,0),action_signature_v2(self.cards,changed,0))

    def test_truly_identical_visible_copies_may_legitimately_share_encoding(self):
        v=view([{'kind':'play','index':0},{'kind':'play','index':1}])
        v['observation']['players'][0]['hand']=['a','a']
        np.testing.assert_array_equal(action_features_v2(self.cards,v)[0],action_features_v2(self.cards,v)[1])
        report=feature_collision_audit(self.cards,[{'steps':[{'view':v,'action_index':0}]}],version='v2')
        self.assertEqual(report['totals']['raw_collision_groups'],1)
        self.assertEqual(report['totals'].get('semantic_collision_groups',0),0)

    def test_state_tracks_hand_identity_classification_keywords_and_public_context(self):
        v=view([{'kind':'end'}]);changed=deepcopy(v)
        changed['observation']['players'][0]['hand']=['a','a']
        self.assertFalse(np.array_equal(state_features_v2(self.cards,v),state_features_v2(self.cards,changed)))
        changed=deepcopy(v);changed['observation']['players'][0]['board'][0]['current_keywords']={'Ward':1}
        self.assertFalse(np.array_equal(state_features_v2(self.cards,v),state_features_v2(self.cards,changed)))

    def test_no_opponent_hand_deck_inkwell_or_private_vm_context_influences_new_features(self):
        v=view([{'kind':'end'}]);changed=deepcopy(v)
        changed['observation']['players'][1]['hand']=['b']
        changed['observation']['players'][1]['deck']=['b','a']
        changed['observation']['players'][0]['inkwell']=['b']
        changed['observation']['selection']={'kind':'example','context':{'secret':'b'}}
        v['observation']['selection']={'kind':'example','context':{'secret':'a'}}
        np.testing.assert_array_equal(action_features_v2(self.cards,v),action_features_v2(self.cards,changed))

    def test_training_collision_audit_reports_real_aliases_and_excludes_heldout(self):
        v=view([{'kind':'play','index':0},{'kind':'play','index':1}]);episode={'steps':[{'view':v,'action_index':0}]}
        old=feature_collision_audit(self.cards,[episode,deepcopy(episode)],'legacy')
        new=feature_collision_audit(self.cards,[episode],'v2')
        self.assertEqual(old['totals']['episodes'],1)
        self.assertEqual(old['totals']['semantic_collision_groups'],1)
        self.assertEqual(new['totals'].get('semantic_collision_groups',0),0)
        with self.assertRaises(ValueError):feature_collision_audit(self.cards,[{**episode,'split':'heldout'}])

    def test_empty_choices_have_a_finite_correctly_shaped_matrix(self):
        matrix=action_features_v2(self.cards,view([]))
        self.assertEqual(matrix.shape,(0,512));self.assertTrue(np.isfinite(matrix).all())


class DecisionContextPrivacyChecks(unittest.TestCase):
    def setUp(self):
        clear_feature_cache_v2();self.engine,_=fixture();self.source='fixture:00'
        self.engine.cards[self.source]['type']='Action'
        self.branches=[[{'op':'draw','amount':1}],[{'op':'lore','amount':1}]]
        self.program={'trigger':'action','operations':[{'op':'branch','branches':self.branches}],
                      'optional':False,'alternative':None,'cost':{}}
        self.engine.cards[self.source]['effects']=[self.program]

    def state(self,hidden='fixture:17'):
        s=self.engine.scenario(hands=[[self.source],[hidden]],decks=[[hidden],['fixture:18']],
            boards=[[{'card':'fixture:01','under':[{'card':hidden,'faceup':False}]}],[]])
        s.resolving_card=(0,s.players[0].hand.pop())
        s.selection={'kind':'branch','vm':True,'player':0,'owner':0,'source':None,
            'branches':deepcopy(self.branches),'context':{'source_card':hidden,'secret':hidden},'remaining':[]}
        return s

    def test_public_played_action_exposes_its_compiled_branch_meanings(self):
        s=self.state();v=make_view(self.engine,s,0,legal_actions=[{'kind':'vm_branch','index':0},{'kind':'vm_branch','index':1}])
        context=v['observation']['decision_context']
        self.assertEqual(context['source_card'],self.source)
        self.assertEqual(context['branches'],self.branches)
        self.assertEqual(context['program'],[self.program])
        self.assertNotIn('fixture:17',json.dumps(v))

    def test_hidden_hand_deck_and_facedown_under_faces_cannot_change_context_or_features(self):
        first=make_view(self.engine,self.state('fixture:17'),0,legal_actions=[{'kind':'vm_branch','index':0}])
        second=make_view(self.engine,self.state('fixture:19'),0,legal_actions=[{'kind':'vm_branch','index':0}])
        self.assertEqual(first,second)
        np.testing.assert_array_equal(action_features_v2(self.engine.cards,first),action_features_v2(self.engine.cards,second))

    def test_private_context_is_never_used_to_guess_an_unknown_source_card(self):
        s=self.state();s.players[0].discard.append(s.resolving_card[1]);s.resolving_card=None
        v=make_view(self.engine,s,0,legal_actions=[{'kind':'vm_branch','index':0}])
        self.assertNotIn('decision_context',v['observation'])
        self.assertNotIn('fixture:17',json.dumps(v))

    def test_runtime_hidden_card_substitutions_cannot_masquerade_as_public_branches(self):
        s=self.state();s.selection['branches']=[[{'op':'draw','amount':1,'hidden_card':'fixture:17'}],self.branches[1]]
        v=make_view(self.engine,s,0,legal_actions=[{'kind':'vm_branch','index':0}])
        self.assertNotIn('branches',v['observation']['decision_context'])
        self.assertNotIn('fixture:17',json.dumps(v))

    def test_public_discard_operation_owner_is_exposed_without_opponent_hand_faces(self):
        operation={'op':'zone_card','zone':'discard','filter':{'type':'Character'},'destination':'hand'}
        self.engine.cards[self.source]['effects']=[{**self.program,'operations':[operation]}]
        s=self.state();s.players[1].discard.append(s.players[1].hand.pop())
        s.selection={'kind':'zone_card','player':0,'owner':0,'source':None,'operation':operation,
            'zone_owner':1,'indices':[0],'context':{},'remaining':[]}
        v=make_view(self.engine,s,0,legal_actions=[{'kind':'vm_zone_card','index':0}])
        self.assertEqual(v['observation']['decision_context']['zone_owner'],1)
        self.assertEqual(v['observation']['decision_context']['operation'],operation)
        self.assertEqual(action_signature_v2(self.engine.cards,v,0)['acting_card'],'fixture:17')
        self.assertIsNone(v['observation']['players'][1]['hand'])

    def test_encoded_physical_limit_keys_and_context_instances_are_stripped(self):
        s=self.state();s.pending=[{'controller':0,'source':1,'card':'fixture:01',
            'effect':{**self.program,'limit_key':'1:98765:ability','limit_identity':'physical:98765',
                      'event_context':{'source_instance':98765}}}]
        v=make_view(self.engine,s,0,legal_actions=[{'kind':'vm_branch','index':0}])
        self.assertNotIn('98765',json.dumps(v))
        self.assertNotIn('limit_key',json.dumps(v))

    def test_current_public_granted_ability_branches_are_exposed(self):
        s=self.state();s.players[0].discard.append(s.resolving_card[1]);s.resolving_card=None
        source=s.players[0].board[0]
        granted={**self.program,'trigger':'activate'}
        self.engine.add_timed(s,0,source,{'effects':[granted]})
        s.selection['source']=source.uid
        v=make_view(self.engine,s,0,legal_actions=[{'kind':'vm_branch','index':0}])
        self.assertEqual(v['observation']['decision_context']['branches'],self.branches)
        self.assertEqual(v['observation']['decision_context']['program'],[granted])


if __name__=='__main__':unittest.main()
