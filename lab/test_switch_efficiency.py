"""Compact Switch prompts retain public facts and recoverable timeout meaning."""
from copy import deepcopy
import io
import json
import random
import unittest
from unittest.mock import patch

from engine import Engine
from rules_catalog import compile_catalog
from experiment_core import make_view
from experiment_features import random_legal_deck
from experiment_models import (public_cards,SwitchPilot,LocalDecisionModel,ModelBudgetExceeded,
    ModelRequestTimeout,ModelContextExceeded,PUBLIC_MODEL_CARD_COLUMNS,_lossless_model_payload,_expand_model_payload)


class CaptureModel:
    def __init__(self):self.prompts=[]
    def choose(self,prompt,count,seed):self.prompts.append(prompt);return 0


def decode_request(prompt):
    if '\nOPTIONS:\n' in prompt:
        context,options=prompt.split('\nOPTIONS:\n')
        return {'context':json.loads(context),'options':json.loads(options)}
    return _expand_model_payload(prompt)


class BoundedOracle:
    def __init__(self,limit=48000):
        self.max_prompt_chars=limit;self.prompts=[];self.seen=set();self.requests=[]
    def choose(self,prompt,count,seed):
        if len(prompt.encode('utf-8'))>self.max_prompt_chars:raise AssertionError('Unbounded request.')
        request=decode_request(prompt);options=request['options']
        if len(options)!=count or not 2<=count<=24:raise AssertionError('Wrong finite-choice count.')
        self.prompts.append(prompt);self.requests.append(request)
        self.seen.update(option['candidate'] for option in options)
        return max(range(count),key=lambda i:options[i]['candidate'])


class SwitchEfficiencyChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=compile_catalog();cls.cards=public_cards(cls.catalog);cls.engine=Engine(cls.catalog)
        cls.deck=random_legal_deck(cls.cards,random.Random(77))
        cls.view=make_view(cls.engine,cls.engine.new_game([cls.deck,cls.deck],34),0)

    def context(self,model):return json.loads(model.prompts[-1].split('\nOPTIONS:')[0])

    def test_compact_columns_retain_ink_classification_keywords_and_complete_text(self):
        model=CaptureModel();p=SwitchPilot(self.cards,self.deck,decision_model=model);p.choose(self.view)
        context=self.context(model);columns=context['card_columns']
        self.assertEqual(columns,list(PUBLIC_MODEL_CARD_COLUMNS))
        for values in context['card_definitions']:
            row=dict(zip(columns,values));card=self.cards[row['id']]
            for field in columns:self.assertEqual(row[field],card.get(field))
        self.assertEqual(self.view['observation']['players'][1]['hand'],None)

    def test_public_prefix_appends_and_checkpoint_repeats_exact_prompt(self):
        model=CaptureModel();p=SwitchPilot(self.cards,self.deck,decision_model=model)
        p.choose(self.view);before=list(p.known_card_order)
        view=deepcopy(self.view);view['history']=[{'seat':0,'action':{'kind':'end'},'public_events':[]}]
        new=next(cid for cid in self.cards if cid not in before)
        view['observation']['players'][0]['hand'].append(new)
        p.choose(view);self.assertEqual(p.known_card_order[:len(before)],before)
        snapshot=p.snapshot();restored=SwitchPilot.from_snapshot(self.cards,snapshot,decision_model=model)
        p.choose(view);expected=model.prompts[-1];restored.choose(view)
        self.assertEqual(model.prompts[-1],expected)

    def test_new_game_clears_inactive_public_fact_cache(self):
        model=CaptureModel();p=SwitchPilot(self.cards,self.deck,decision_model=model)
        p.known_card_order=[next(cid for cid in self.cards if cid not in self.view['observation']['players'][0]['hand'])]
        old=p.known_card_order[0];p.choose(self.view)
        self.assertNotIn(old,p.known_card_order)

    def test_modified_public_abilities_are_not_discarded_as_redundant(self):
        model=CaptureModel();p=SwitchPilot(self.cards,self.deck,decision_model=model)
        view=deepcopy(self.view);cid=self.deck[0]
        view['observation']['players'][0]['board']=[{'uid':'public-1','card':cid,'effects':[{'public_grant':'changed'}]}]
        p.choose(view);context=self.context(model)
        self.assertEqual(context['observation']['players'][0]['board'][0]['effects'],[{'public_grant':'changed'}])

    def test_request_timeout_retryability_is_distinct_from_aggregate_exhaustion(self):
        model=LocalDecisionModel('http://127.0.0.1:1234',request_timeout=90)
        with patch('experiment_models.urlopen',side_effect=TimeoutError('slow')) as request:
            with self.assertRaises(ModelRequestTimeout) as raised:model.choose('test',2)
        self.assertTrue(raised.exception.retryable);self.assertGreater(request.call_args.kwargs['timeout'],30)
        capped=LocalDecisionModel('http://127.0.0.1:1234',max_calls=0)
        with self.assertRaises(ModelBudgetExceeded) as raised:capped.choose('test',2)
        self.assertFalse(raised.exception.retryable)
        with self.assertRaises(ModelContextExceeded):model.choose('x'*50000,2)

    def test_proposal_keeps_complete_current_and_added_card_facts(self):
        model=CaptureModel();p=SwitchPilot(self.cards,self.deck,decision_model=model);p.propose_deck()
        context=self.context(model);columns=context['deck_columns']
        self.assertEqual(columns[:-1],list(PUBLIC_MODEL_CARD_COLUMNS))
        counts={}
        for values in context['current_deck']:
            row=dict(zip(columns,values));counts[row['id']]=row['copies']
            self.assertEqual(row['source_text'],self.cards[row['id']]['source_text'])
        self.assertEqual(sum(counts.values()),60)

    def test_large_tournament_evaluates_every_original_candidate_and_returns_exact_index(self):
        model=BoundedOracle(limit=3500);pilot=SwitchPilot(self.cards,self.deck,seed=911,decision_model=model)
        options=[{'candidate':i,'public_choice_meaning':{'complete_text':str(i)+'🧚'*120}} for i in range(301)]
        options[173]['candidate']=1001
        answer=pilot._decision(json.dumps({'goal':'win','public_fact':'kept'}),options)
        self.assertEqual(answer,173)
        self.assertEqual(model.seen,{option['candidate'] for option in options})
        self.assertGreater(len(model.prompts),2)
        self.assertTrue(all(request['context']=={'goal':'win','public_fact':'kept'} for request in model.requests))
        self.assertTrue(all('group' not in option and 'choices' not in option
                            for request in model.requests for option in request['options']))

    def test_tournament_bracket_is_randomized_and_checkpoint_deterministic(self):
        options=[{'candidate':i,'text':'rules fact '+str(i)} for i in range(79)]
        outcomes=set()
        for seed in range(12):
            pilot=SwitchPilot(self.cards,self.deck,seed=seed,decision_model=CaptureModel())
            outcomes.add(pilot._decision('{}',options))
        self.assertGreater(len(outcomes),1)
        model=BoundedOracle(limit=2200);pilot=SwitchPilot(self.cards,self.deck,seed=13,decision_model=model)
        restored_model=BoundedOracle(limit=2200)
        restored=SwitchPilot.from_snapshot(self.cards,pilot.snapshot(),decision_model=restored_model)
        self.assertEqual(pilot._decision('{}',options),restored._decision('{}',options))
        self.assertEqual(model.prompts,restored_model.prompts)
        self.assertEqual(pilot.rng.getstate(),restored.rng.getstate())

    def test_oversized_root_is_losslessly_encoded_without_dropping_public_facts(self):
        text='Complete current printed rules and classifications. '*50
        context={'public_cards':[{'id':i,'source_text':text,'keywords':{'Ward':True}} for i in range(40)],
                 'current_board':[{'id':i,'source_text':text,'damage':i} for i in range(40)]}
        self.assertGreater(len(json.dumps(context)),48000)
        model=BoundedOracle(limit=9500);pilot=SwitchPilot(self.cards,self.deck,seed=5,decision_model=model)
        options=[{'candidate':i,'full_public_program':{'text':text,'different_fact':i}} for i in range(31)]
        self.assertEqual(pilot._decision(json.dumps(context),options),30)
        self.assertEqual(model.seen,set(range(31)))
        for request in model.requests:self.assertEqual(request['context'],context)
        for request in model.requests:
            for option in request['options']:self.assertEqual(option,options[option['candidate']])

    def test_lossless_dictionary_cannot_confuse_reference_like_original_json(self):
        value={'$switch_ref':1,'repeated':[{'literal':{'$switch_ref_':2},'text':'full public text '*80}]*6}
        encoded=_lossless_model_payload(value)
        self.assertEqual(_expand_model_payload(encoded),value)

    def test_irreducible_context_failure_is_explicit_and_never_calls_an_oversized_model(self):
        model=BoundedOracle(limit=1000);pilot=SwitchPilot(self.cards,self.deck,seed=8,decision_model=model)
        text=random.Random(92).randbytes(2000).hex()
        with self.assertRaisesRegex(ModelContextExceeded,'cannot fit'):
            pilot._decision(json.dumps({'current_irreducible_fact':text}),[{'candidate':0},{'candidate':1}])
        self.assertEqual(model.prompts,[])

    def test_tournament_rejects_invalid_model_indices_instead_of_selecting_a_fallback(self):
        for returned in (-1,True,2):
            model=CaptureModel();pilot=SwitchPilot(self.cards,self.deck,seed=3,decision_model=model)
            with patch.object(model,'choose',return_value=returned),self.assertRaises(ValueError):
                pilot._decision('{}',[{'candidate':0},{'candidate':1}])


if __name__=='__main__':unittest.main()
