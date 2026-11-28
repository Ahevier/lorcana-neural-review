"""Live/printed classifications and historical event characteristics (6.4/6.7)."""
from copy import deepcopy
import unittest

from classification_rules import compile_classification
from rules_catalog import compile_effect
import test_resolution


class ClassificationChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def compile(self,text,kind='static'):
        program=compile_classification({'type':kind,'effect':text})
        self.assertIsNotNone(program,text)
        return program

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_6_4_printed_classes_combine_with_aura_and_revert_on_departure(self):
        self.e.cards['item']['statics']=[self.compile('Your other characters gain the Detective classification.')]
        s=self.e.scenario(boards=[['hero','item'],['other']])
        b=s.players[0].board[0]
        self.assertEqual(self.e.classifications(s,b),{'Hero','Detective'})
        self.assertNotIn('Detective',self.e.classifications(s,s.players[0].board[1]))
        self.assertNotIn('Detective',self.e.classifications(s,s.players[1].board[0]))
        self.e._remove(s,0,s.players[0].board[1],'discard')
        self.assertEqual(self.e.classifications(s,b),{'Hero'})

    def test_6_4_opposing_classification_enables_own_class_keyword_aura(self):
        self.e.cards['item']['statics']=[self.compile('All opposing characters gain the Villain classification.')]
        self.e.cards['song'].update(type='Item',statics=[compile_effect({'type':'static','effect':'Your Villain characters gain Ward.'})])
        s=self.e.scenario(boards=[['item'],['other','song']])
        b=s.players[1].board[0]
        self.assertIn('Villain',self.e.classifications(s,b))
        self.assertIn('Ward',self.e.keywords(s,b))
        target={'type':'Character','side':'opponent','classification':'Villain'}
        self.assertEqual(self.e.targets(s,target,0,None),[])
        self.assertEqual(self.e.targets(s,target,0,None,chosen=False),[2])
        count={'kind':'count','zone':'board','side':'opponent','filter':{'classification':'Villain'}}
        self.assertEqual(self.e.quantity(s,count,0,None),1)

    def test_event_trigger_and_history_keep_event_time_classifications(self):
        self.e.cards['item']['statics']=[self.compile('All opposing characters gain the Villain classification.')]
        self.e.cards['song'].update(type='Item',effects=[compile_effect({'type':'triggered','effect':'Whenever one of your Villain characters quests, gain 1 lore.'})])
        s=self.e.scenario(boards=[['item'],['other','song']])
        s.active=1
        s=self.e.step(s,{'kind':'quest','source':2})
        self.assertEqual(len(s.bag),1)
        row=next(r for r in s.history if r['event']=='quested')
        self.assertIn('Villain',row['card_classifications'])
        self.e._remove(s,0,s.players[0].board[0],'discard')
        self.assertNotIn('Villain',self.e.classifications(s,s.players[1].board[0]))
        s=self.resolve(s)
        self.assertEqual(s.players[1].lore,2)
        history={'kind':'history','event':'quested','filter':{'classification':'Villain'}}
        self.assertTrue(self.e.condition_holds(s,history,1,None))
        count={'kind':'pr_history_count','event':'quested','filter':{'classification':'Villain'}}
        self.assertEqual(self.e.quantity(s,count,1,None),1)

    def test_later_classification_does_not_rewrite_history(self):
        aura=self.compile('All opposing characters gain the Villain classification.')
        aura['condition']={'kind':'compare','left':{'kind':'count','zone':'hand','side':'own'},'right':0,'comparison':'eq'}
        self.e.cards['item']['statics']=[aura]
        s=self.e.scenario(boards=[['item'],['other']],hands=[['action'],[]])
        s.active=1
        s=self.e.step(s,{'kind':'quest','source':2})
        p=s.players[0]; p.inkwell.append(p.hand.pop()); p.ready_ink+=1
        self.assertIn('Villain',self.e.classifications(s,s.players[1].board[0]))
        self.assertFalse(self.e.condition_holds(s,{'kind':'history','event':'quested','filter':{'classification':'Villain'}},1,None))

    def test_6_4_applied_classification_and_keyword_expire_together(self):
        self.e.cards['action']['effects']=[self.compile('Chosen character gains Resist +1 and the Detective classification until the start of your next turn.','action')]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['item']*3,['other']*3],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertIn('Detective',self.e.classifications(s,s.players[0].board[0]))
        self.assertEqual(self.e.keywords(s,s.players[0].board[0])['Resist'],1)
        s=self.e.step(s,{'kind':'end'})
        self.assertIn('Detective',self.e.classifications(s,s.players[0].board[0]))
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(self.e.classifications(s,s.players[0].board[0]),{'Hero'})
        self.assertNotIn('Resist',self.e.keywords(s,s.players[0].board[0]))

    def test_8_10_applied_classification_survives_shift(self):
        self.e.cards['action']['effects']=[self.compile('Chosen character gains the Detective classification this turn.','action')]
        s=self.e.scenario(hands=[['action','shift'],[]],boards=[['hero'],[]],ink=(3,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertIn('Detective',self.e.classifications(s,s.players[0].board[0]))
        self.assertNotIn('Hero',self.e.classifications(s,s.players[0].board[0]))

    def test_non_play_zone_filter_uses_printed_classifications(self):
        self.e.cards['item']['statics']=[self.compile('Your other characters gain the Detective classification.')]
        s=self.e.scenario(boards=[['hero','item'],[]])
        b=s.players[0].board[0]
        self.assertTrue(self.e._pr_definition_matches(b.card,{'classification':'Detective'},b,s))
        self.e._remove(s,0,b,'hand')
        self.assertFalse(self.e.card_matches(s.players[0].hand[0],{'classification':'Detective'}))
        self.assertEqual(self.e.classifications(s,s.players[0].board[0]),set())

    def test_classification_shift_uses_live_base_classification(self):
        self.e.cards['item']['statics']=[self.compile('Your other characters gain the Detective classification.')]
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_option','filter':{'type':'Character','classification':'Detective'},'amount':0,'names':[]}])
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','item'],[]])
        self.assertIn({'kind':'shift','index':0,'source':1,'exerted':False},self.e.legal_actions(s))
        self.e._remove(s,0,s.players[0].board[1],'discard')
        self.assertFalse(any(a['kind']=='shift' for a in self.e.legal_actions(s)))

    def test_extra_exert_cost_uses_live_classification(self):
        self.e.cards['item']['statics']=[self.compile('Your other characters gain the Detective classification.')]
        self.e.cards['item']['effects']=[compile_effect({'type':'activated','costs':['⟳ one of your Detective characters'],'effect':'Gain 1 lore.'})]
        s=self.e.scenario(boards=[['hero','item'],[]])
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate')
        self.assertEqual(action['extra_costs'][0]['values'],[1])
        s=self.e.step(s,action)
        self.assertFalse(s.players[0].board[0].ready)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_classification_dependent_aura_resolves_to_stable_view(self):
        first=self.compile('Your other characters gain the Detective classification.')
        second=self.compile('Your other characters gain the Villain classification.')
        second['condition']={'kind':'board_count','type':'Character','classification':'Detective','minimum':1}
        self.e.cards['item']['statics']=[first,second]
        s=self.e.scenario(boards=[['hero','item'],[]])
        before=deepcopy(self.e.catalog)
        self.assertEqual(self.e.classifications(s,s.players[0].board[0]),{'Hero','Detective','Villain'})
        self.assertEqual(self.e.catalog,before)

    def test_nonconverging_dependency_fails_and_scope_resets(self):
        row=self.compile('Your other characters gain the Detective classification.')
        row['condition']={'kind':'not','value':{'kind':'board_count','type':'Character','classification':'Detective','minimum':1}}
        self.e.cards['item']['statics']=[row]
        s=self.e.scenario(boards=[['hero','item'],[]])
        with self.assertRaisesRegex(ValueError,'non-converging'):
            self.e.classifications(s,s.players[0].board[0])
        self.e.cards['item']['statics']=[]
        self.assertEqual(self.e.classifications(s,s.players[0].board[0]),{'Hero'})

    def test_unknown_classification_and_unparsed_tail_are_rejected(self):
        self.assertIsNone(compile_classification({'type':'static','effect':'Your other characters gain the NotAClassification classification.'}))
        self.assertIsNone(compile_classification({'type':'action','effect':'Chosen character gains the Detective classification this turn. Destroy the moon.'}))


if __name__=='__main__':
    unittest.main()
