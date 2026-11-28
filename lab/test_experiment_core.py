"""Privacy, replay integrity, and explicit accounting for public pilots."""
from copy import deepcopy
import json
import os
from pathlib import Path
import random
import signal
import tempfile
import time
import unittest

from engine import Engine
from experiment_core import (BaselinePilot,BudgetExceeded,CheckpointError,GameRunner,RandomPilot,
    UsageLedger,_digest,acting_seat,deck_composition,load_checkpoint,make_view,public_card_definitions,
    random_legal_deck,restore_checkpoint,run_game,save_checkpoint)


def fixture():
    definitions={}
    for index in range(20):
        cid=f'fixture:{index:02}'
        definitions[cid]={'id':cid,'label':cid,'base_name':cid,'names':[cid],
            'type':'Character','cost':2,'strength':2,'willpower':5,'lore':1,
            'classifications':[],'colors':['Amber'],'inkable':True,'song':False,
            'keywords':{},'effects':[],'statics':[],'move_cost':0}
    engine=Engine({'definitions':definitions,'catalog_sha256':'experiment-fixture'})
    deck=[cid for cid in list(definitions)[:15] for _ in range(4)]
    return engine,[deck,list(reversed(deck))]


class EndPilot(RandomPilot):
    def choose(self,view):
        return next((i for i,a in enumerate(view['legal_actions']) if a['kind']=='end'),0)


class RecordingPilot(EndPilot):
    def __init__(self):
        super().__init__();self.views=[]

    def choose(self,view):
        self.views.append(deepcopy(view))
        return super().choose(view)


class ScenarioEngine(Engine):
    def __init__(self,catalog,state):
        super().__init__(catalog);self.initial=state

    def new_game(self,decks,seed=0,starting_player=0):
        return deepcopy(self.initial)


class ExperimentCoreChecks(unittest.TestCase):
    def setUp(self):
        self.engine,self.decks=fixture()

    def pilots(self):
        return [RandomPilot(seed=91),RandomPilot(seed=37)]

    def reseal(self,checkpoint):
        result=deepcopy(checkpoint);result.pop('checkpoint_sha256',None)
        return {**result,'checkpoint_sha256':_digest(result)}

    def test_equal_visible_states_ignore_opponent_hand_and_deck_order(self):
        first=self.engine.scenario(hands=[['fixture:00'],['fixture:01','fixture:02']],
            decks=[['fixture:03','fixture:04'],['fixture:05','fixture:06']],boards=[['fixture:07'],[]])
        second=self.engine.scenario(hands=[['fixture:00'],['fixture:08','fixture:09']],
            decks=[['fixture:04','fixture:03'],['fixture:10','fixture:11']],boards=[['fixture:07'],[]])
        first.random_seed=77;second.random_seed=999
        view=make_view(self.engine,first,0)
        self.assertEqual(view,make_view(self.engine,second,0))
        self.assertEqual(set(view),{'seat','observation','legal_actions','history'})
        self.assertIsNone(view['observation']['players'][1]['hand'])
        raw=json.dumps(view)
        for forbidden in ('source_instance','initial_physical','random_seed','shuffle_counter'):
            self.assertNotIn(forbidden,raw)
        self.assertNotIn('fixture:08',raw)
        self.assertEqual(RandomPilot(seed=1).choose(view),RandomPilot(seed=1).choose(make_view(self.engine,second,0)))

    def test_facedown_under_cards_and_resolution_context_are_private(self):
        state=self.engine.scenario(boards=[[{'card':'fixture:00','under':[
            {'card':'fixture:01','faceup':False},{'card':'fixture:02','faceup':True}]}],[]],
            decks=[['fixture:03','fixture:04'],[]])
        state.selection={'kind':'look','vm':True,'player':0,'owner':0,'count':2,'source':None,
            'context':{'hidden_card':'fixture:01','seed':999},'remaining':[{'secret':'fixture:01'}]}
        view=make_view(self.engine,state,0,legal_actions=[{'kind':'vm_look_finish','card_instance':991}])
        self.assertEqual(view['observation']['players'][0]['board'][0]['under'],[
            {'card':None,'faceup':False},{'card':'fixture:02','faceup':True}])
        self.assertEqual(view['observation']['selection']['visible_cards'],['fixture:03','fixture:04'])
        self.assertNotIn('context',view['observation']['selection'])
        self.assertNotIn('fixture:01',json.dumps(view))
        self.assertNotIn('card_instance',view['legal_actions'][0])
        opponent=make_view(self.engine,state,1,legal_actions=[])
        self.assertIsNone(opponent['observation']['selection']['visible_cards'])

    def test_current_public_stats_and_keywords_include_auras(self):
        self.engine.cards['fixture:01']['statics']=[{'static':'continuous','scope':'friendly','type':'Character',
            'changes':{'strength':3},'keywords':{'Evasive':1}}]
        state=self.engine.scenario(boards=[['fixture:00','fixture:01'],[]])
        view=make_view(self.engine,state,0)
        card=view['observation']['players'][0]['board'][0]
        self.assertEqual(card['current_stats'],{'strength':5,'willpower':5,'lore':1})
        self.assertEqual(card['current_keywords'],{'Evasive':1})
        view['observation']['players'][0]['board'][0]['current_stats']['strength']=900
        self.assertEqual(self.engine.stat(state.players[0].board[0],'strength',state),5)

    def test_mutating_the_view_cannot_mutate_state_actions_or_training_steps(self):
        class Mutator(EndPilot):
            def choose(self,view):
                choice=super().choose(view)
                view['observation']['players'][view['seat']]['hand'].append('secret:fake')
                view['legal_actions'][choice]['kind']='destroy_everything'
                return choice
        runner=GameRunner(self.engine,self.decks,[Mutator(),EndPilot()],3,max_actions=1)
        record=runner.run()
        self.assertEqual(record['status'],'unresolved')
        self.assertEqual(record['action_trace'][0]['action']['kind'],'end')
        self.assertNotIn('secret:fake',json.dumps(record))
        self.assertEqual(self.engine.cards['fixture:00']['cost'],2)

    def test_public_history_does_not_reveal_opponent_private_indices(self):
        runner=GameRunner(self.engine,self.decks,[EndPilot(),EndPilot()],3,max_actions=2)
        runner.run()
        checkpoint=runner.checkpoint()
        # Own histories can retain private choices; the other observer gets
        # public permanent targets and action kind, without hidden hand indices.
        action={'kind':'ink','index':5,'source_instance':987}
        class InkPilot(EndPilot):
            def choose(self,view):
                return next((i for i,a in enumerate(view['legal_actions']) if a['kind']=='ink'),super().choose(view))
        record=run_game(self.engine,self.decks,[InkPilot(),EndPilot()],3,max_actions=3)
        opponent_step=record['episodes'][1]['steps'][0]
        ink=opponent_step['view']['history'][0]['action']
        self.assertEqual(ink,{'kind':'ink'})
        self.assertNotIn('index',ink)
        self.assertEqual(checkpoint['visibility'],'trusted_runner_private')

    def test_actor_comes_from_private_choice_controller_not_active_player(self):
        state=self.engine.scenario(hands=[[],['fixture:00','fixture:01']],decks=[['fixture:02'],['fixture:03']])
        state.selection={'kind':'discard','player':1,'owner':0,'amount':1,'source':None,'remaining':[]}
        self.assertEqual(acting_seat(state),1)
        engine=ScenarioEngine(self.engine.catalog,state)
        pilots=[RecordingPilot(),RecordingPilot()]
        record=run_game(engine,self.decks,pilots,0,max_actions=1)
        self.assertEqual(record['decisions'],[0,1])
        self.assertEqual(pilots[0].views,[])
        self.assertEqual(pilots[1].views[0]['observation']['players'][1]['hand'],['fixture:00','fixture:01'])
        self.assertEqual(make_view(engine,state,0)['legal_actions'],[])
        self.assertTrue(make_view(engine,state,1)['legal_actions'])

    def test_invalid_indices_and_agent_exceptions_are_errors_without_fallback(self):
        for answer in (-1,999999,True,None,'0'):
            with self.subTest(answer=answer):
                class Invalid:
                    def choose(self,view):return answer
                record=run_game(self.engine,self.decks,[Invalid(),EndPilot()],4,max_actions=3)
                self.assertEqual(record['status'],'error')
                self.assertEqual(record['faults']['invalid_indices'],1)
                self.assertEqual(record['actions'],0)
                self.assertIsNone(record['winner'])
                self.assertEqual(record['decisions'],[1,0])
        class Broken:
            def choose(self,view):raise RuntimeError('intentional agent fault')
        record=run_game(self.engine,self.decks,[Broken(),EndPilot()],4)
        self.assertEqual(record['error']['code'],'pilot_error')
        self.assertEqual(record['faults']['pilot_errors'],1)
        self.assertEqual(record['episodes'][0]['reward'],None)

    def test_action_turn_and_wall_caps_are_unresolved_not_losses(self):
        for kwargs,reason in (({'max_actions':0},'max_actions'),({'max_turns':1},'max_turns'),
                              ({'max_wall_seconds':0},'max_wall_seconds')):
            with self.subTest(reason=reason):
                record=run_game(self.engine,self.decks,[EndPilot(),EndPilot()],4,**kwargs)
                self.assertEqual(record['status'],'unresolved')
                self.assertEqual(record['budget']['stop_reason'],reason)
                self.assertIsNone(record['winner'])
                self.assertEqual([e['reward'] for e in record['episodes']],[None,None])

    def test_stuck_agent_has_a_real_deadline_and_restores_signal_handler(self):
        class Slow:
            def choose(self,view):
                while True:pass
        old=signal.getsignal(signal.SIGALRM)
        before=time.perf_counter()
        record=run_game(self.engine,self.decks,[Slow(),EndPilot()],4,decision_wall_seconds=.02,max_cpu_seconds=1.)
        self.assertLess(time.perf_counter()-before,1.)
        self.assertEqual(record['status'],'error')
        self.assertEqual(record['faults']['timeouts'],1)
        self.assertEqual(record['error']['code'],'pilot_error')
        self.assertEqual(signal.getsignal(signal.SIGALRM),old)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL),(0.,0.))

    def test_cpu_cap_interrupts_an_agent_and_records_budget_exhaustion(self):
        class Slow:
            def choose(self,view):
                while True:pass
        record=run_game(self.engine,self.decks,[Slow(),EndPilot()],4,max_cpu_seconds=.02,decision_wall_seconds=1.)
        self.assertEqual(record['status'],'unresolved')
        self.assertEqual(record['budget']['stop_reason'],'max_cpu_seconds')
        self.assertGreater(record['budget']['cpu_seconds'],0)
        self.assertEqual(record['actions'],0)

    def test_default_api_budget_denies_before_a_request_can_be_sent(self):
        ledger=UsageLedger();sent=[]
        class ApiPilot:
            def choose(self,view):
                ledger.charge(usd=.1)
                sent.append(True)
                return 0
        record=run_game(self.engine,self.decks,[ApiPilot(),EndPilot()],4,usage=ledger)
        self.assertEqual(sent,[])
        self.assertEqual(record['status'],'unresolved')
        self.assertEqual(record['budget']['stop_reason'],'max_api_calls')
        self.assertEqual(record['budget']['api_calls'],0)
        self.assertEqual(record['budget']['api_usd'],0)
        self.assertEqual(record['budget']['denied_requests'],1)
        with self.assertRaises(BudgetExceeded):UsageLedger(2,0).charge(usd=.01)

    def test_model_budget_is_explicit_unresolved_and_does_not_retry_or_fallback(self):
        class Exhausted(RuntimeError):budget_exhausted=True
        class ModelPilot:
            def __init__(self):self.calls=0
            def choose(self,view):
                self.calls+=1
                raise Exhausted('local model call cap')
        pilot=ModelPilot();runner=GameRunner(self.engine,self.decks,[pilot,EndPilot()],4)
        first=runner.run();second=runner.run()
        self.assertEqual(first['status'],'unresolved')
        self.assertEqual(first['budget']['stop_reason'],'model_budget')
        self.assertEqual(first['budget_error']['message'],'local model call cap')
        self.assertEqual(first['faults']['pilot_errors'],0)
        self.assertEqual(second['actions'],0)
        self.assertEqual(pilot.calls,1)

    def test_completed_rewards_and_policy_attribution_are_per_actor(self):
        state=self.engine.scenario(boards=[['fixture:00'],[]],lore=(19,0))
        engine=ScenarioEngine(self.engine.catalog,state)
        class Quest(EndPilot):
            policy_id='candidate-at-start'
            def choose(self,view):
                self.policy_id='changed-later'
                return next(i for i,a in enumerate(view['legal_actions']) if a['kind']=='quest')
            def update(self,*args):raise AssertionError('runner must not train a pilot')
        record=run_game(engine,self.decks,[Quest(),EndPilot()],4,learn=True)
        self.assertEqual(record['status'],'completed')
        self.assertEqual(record['winner'],0)
        self.assertEqual([e['reward'] for e in record['episodes']],[1,0])
        self.assertEqual(record['episodes'][0]['policy_id'],'candidate-at-start')
        self.assertEqual(record['episodes'][0]['deck'],sorted(self.decks[0]))
        self.assertEqual(record['budget']['api_usd'],0)

    def test_json_checkpoint_exact_legal_replay_and_pilot_rng_resume(self):
        full=GameRunner(self.engine,self.decks,self.pilots(),72,max_actions=12).run()
        runner=GameRunner(self.engine,self.decks,self.pilots(),72,max_actions=12)
        runner.run(max_new_actions=5)
        checkpoint=runner.checkpoint()
        self.assertEqual(len(checkpoint['action_trace']),5)
        for name in ('experiment_features.py','experiment_models.py','experiment_programs.py'):
            if Path(__file__).with_name(name).exists():
                self.assertIn(name,checkpoint['runtime']['implementation_sha256'])
        restored=restore_checkpoint(self.engine,json.loads(json.dumps(checkpoint)),self.pilots())
        resumed=restored.run()
        self.assertEqual(resumed['replay_sha256'],full['replay_sha256'])
        self.assertEqual(resumed['action_trace_sha256'],full['action_trace_sha256'])
        self.assertEqual(resumed['episodes'],full['episodes'])
        self.assertEqual(resumed['decisions'],full['decisions'])

    def test_checkpoint_rejects_tampering_even_when_an_attacker_reseals_json(self):
        runner=GameRunner(self.engine,self.decks,self.pilots(),72,max_actions=8)
        runner.run(max_new_actions=2);checkpoint=runner.checkpoint()
        changed=deepcopy(checkpoint);changed['seed']+=1
        with self.assertRaisesRegex(CheckpointError,'checksum'):
            restore_checkpoint(self.engine,changed,self.pilots())
        for mutate in (lambda c:c['action_trace'][0].update(index=99999),
                       lambda c:c['action_trace'][0].update(view_sha256='wrong'),
                       lambda c:c['runtime'].update(catalog_sha256='wrong')):
            changed=deepcopy(checkpoint);mutate(changed)
            with self.assertRaises(CheckpointError):restore_checkpoint(self.engine,self.reseal(changed),self.pilots())

    def test_checkpoint_files_are_json_private_and_catalog_bound(self):
        runner=GameRunner(self.engine,self.decks,self.pilots(),72,max_actions=2)
        runner.run();checkpoint=runner.checkpoint()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'checkpoint.json'
            save_checkpoint(path,checkpoint)
            self.assertEqual(load_checkpoint(path),checkpoint)
            self.assertEqual(os.stat(path).st_mode&0o777,0o600)
            self.assertTrue(path.read_text().startswith('{'))
        self.engine.cards['fixture:00']['strength']+=1
        with self.assertRaisesRegex(CheckpointError,'Catalog or runtime'):
            restore_checkpoint(self.engine,checkpoint,self.pilots())

    def test_checkpoint_requires_both_pilot_snapshots_before_restoring_either(self):
        runner=GameRunner(self.engine,self.decks,self.pilots(),72,max_actions=2)
        runner.run();checkpoint=runner.checkpoint()
        restored=[]
        class Spy(RandomPilot):
            def restore(self,snapshot):restored.append(True)
        for key in ('pilot_snapshots','decisions','policy_ids'):
            changed=deepcopy(checkpoint);changed[key].pop()
            with self.assertRaisesRegex(CheckpointError,'exactly two'):
                restore_checkpoint(self.engine,self.reseal(changed),[Spy(),Spy()])
        self.assertEqual(restored,[])
        with self.assertRaisesRegex(CheckpointError,'Pilot types'):
            restore_checkpoint(self.engine,checkpoint,[EndPilot(),EndPilot()])

    def test_restoration_cannot_spend_a_fresh_time_budget_before_prior_usage_is_counted(self):
        runner=GameRunner(self.engine,self.decks,self.pilots(),72,max_actions=2,max_wall_seconds=1.)
        runner.run();checkpoint=runner.checkpoint()
        for key in ('wall_seconds','cpu_seconds'):
            changed=deepcopy(checkpoint)
            changed[key]=changed['limits']['max_wall_seconds' if key=='wall_seconds' else 'max_cpu_seconds']
            with self.assertRaisesRegex(CheckpointError,'Replay setup failed'):
                restore_checkpoint(self.engine,self.reseal(changed),self.pilots())

    def test_snapshot_failures_are_explicit_not_pickled_or_silently_dropped(self):
        class Broken(EndPilot):
            def snapshot(self):return {'unsafe':b'bytes'}
        runner=GameRunner(self.engine,self.decks,[Broken(),EndPilot()],0,max_actions=1)
        with self.assertRaisesRegex(CheckpointError,'not JSON'):runner.checkpoint()
        self.assertEqual(runner.result()['faults']['pilot_errors'],1)

    def test_card_setup_sampler_and_baseline_use_only_public_inputs(self):
        cards=public_card_definitions(self.engine)
        cards['fixture:00']['cost']=99
        self.assertEqual(self.engine.cards['fixture:00']['cost'],2)
        deck=random_legal_deck(self.engine,random.Random(19),['Amber'])
        self.assertFalse(self.engine.validate_deck(deck))
        self.assertEqual(deck,deck_composition(self.engine,deck))
        pilots=[BaselinePilot(public_card_definitions(self.engine),deck,seed=seat) for seat in (0,1)]
        record=run_game(self.engine,[deck,deck],pilots,19,max_actions=4)
        self.assertNotEqual(record['status'],'error')
        self.assertEqual(record['actions'],4)


if __name__=='__main__':unittest.main()
