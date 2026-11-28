"""Mining provenance, balanced interventions, legal replay, and sparse evidence.

Toy deterministic games below test the audit protocol, not Lorcana discovery.
The separate real-engine smoke test checks actual Core-deck replay integration.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from interaction_audit import (CELLS,construct_ablation_decks,mine_interaction_candidates,
    run_interaction_audit,summarize_interaction,verify_legal_replay)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


class ToyEngine:
    def __init__(self):
        self.cards={f'c{i}':{'id':f'c{i}','type':'Character','cost':2,'colors':['Ruby'],
            'inkable':True,'keywords':{},'effects':[],'statics':[]} for i in range(25)}
        self.catalog={'catalog_sha256':'toy-test-catalog','definitions':self.cards}
        self.private='ENGINE_PRIVATE_SENTINEL'

    def canonical_card_id(self,cid):return cid

    def validate_deck(self,deck):
        return ['illegal'] if (len(deck)<60 or set(deck)-self.cards.keys() or
            max(Counter(deck).values(),default=0)>4 or
            len({color for cid in deck for color in self.cards[cid]['colors']})>2) else []

    def new_game(self,decks,seed=0,starting_player=0):
        return SimpleNamespace(active=starting_player,selection=None,pending=[],bag=[],bag_owner=None,
            winner=None,turn=1,decks=deepcopy(decks),trace=[],players=[SimpleNamespace(lore=0),SimpleNamespace(lore=0)])

    def legal_actions(self,state):return [] if state.winner is not None else [{'kind':'end'}]

    def step(self,state,action,check_legal=True):
        if check_legal and action not in self.legal_actions(state):raise ValueError('illegal')
        result=deepcopy(state)
        result.winner=0 if {'c0','c1'}<=set(result.decks[0]) else 1
        result.players[result.winner].lore=20
        result.trace.append({'action':action,'winner':result.winner})
        return result

    def replay_digest(self,state):return digest(state.trace)


class FrozenPilot:
    def __init__(self,cards,deck,seed):self.cards=cards;self.deck=deck;self.seed=seed
    def choose(self,view):return 0
    def update(self,*args):raise AssertionError('Downstream interaction audit attempted training.')


class ToyRunner:
    def __init__(self):self.calls=[]
    def __call__(self,engine,decks,pilots,seed,starting_player=0,**limits):
        state=engine.new_game(decks,seed,starting_player)
        view={'seat':starting_player,'observation':{},'legal_actions':engine.legal_actions(state),'history':[]}
        index=pilots[starting_player].choose(view)
        action=view['legal_actions'][index]
        state=engine.step(state,action,check_legal=True)
        actions=[{'seat':starting_player,'index':index,'action':action}]
        self.calls.append({'decks':deepcopy(decks),'seed':seed,'starting_player':starting_player,
            'policy_seeds':[pilot.seed for pilot in pilots],'limits':limits})
        return {'status':'completed','winner':state.winner,'actions':1,'turns':1,
            'action_trace':actions,'action_trace_sha256':digest(actions),
            'replay_sha256':engine.replay_digest(state),'runtime':{'catalog_sha256':engine.catalog['catalog_sha256']},
            'faults':{},'error':None,'budget':{}}


def deck():return [f'c{i}' for i in range(15) for _ in range(4)]


def training_episode(turn=1,won=True):
    board=[{'uid':1,'card':'c0'},{'uid':2,'card':'c1'},{'uid':3,'card':'c2'}]
    def view(action):
        return {'seat':0,'observation':{'seat':0,'turn':turn,'players':[{'board':board},{'board':[]}],
            'pending':[],'bag':[]},'legal_actions':[action],'history':[]}
    return {'seat':0,'deck':deck(),'won':won,'reward':None if won is None else int(won),
        'steps':[{'view':view({'kind':'activate','source':1,'target':2,'effect':0}),'action_index':0},
                 {'view':view({'kind':'quest','source':2}),'action_index':0}]}


def outcome_rows(seeds=8,pattern=None,replacements=2):
    pattern=pattern or {'11':0,'10':1,'01':1,'00':1}
    return [{'replacement_set':replica,'seed':seed,'starting_player':start,'cell':cell,
        'status':'completed','winner':pattern[cell],
        'replay':{'verified':True,'lore':[20 if pattern[cell]==0 else 0,20 if pattern[cell]==1 else 0]}}
        for replica in range(replacements) for seed in range(seeds) for start in (0,1) for cell in CELLS]


class InteractionAuditChecks(unittest.TestCase):
    def setUp(self):
        self.engine=ToyEngine();self.episodes=[training_episode(1),training_episode(2)]

    def test_miner_uses_own_winning_reference_chains_not_supplied_pairs(self):
        candidates=mine_interaction_candidates(self.engine.cards,self.episodes,min_support=2)
        self.assertEqual(candidates[0]['cards'],['c0','c1'])
        self.assertEqual(candidates[0]['support'],2)
        self.assertEqual(candidates[0]['reference_chain_support'],2)
        self.assertTrue(any(e['kind']=='observed_target_to_next_source_reference' for e in candidates[0]['evidence']))
        self.assertEqual(candidates[0]['source'],'own_completed_winning_training_episodes')
        self.assertEqual(len(candidates[0]['training_source_sha256']),64)

    def test_duplicate_loops_and_duplicate_episode_copies_do_not_inflate_support(self):
        episode=training_episode();episode['steps']*=8
        candidates=mine_interaction_candidates(self.engine.cards,[episode,deepcopy(episode)],min_support=1)
        self.assertEqual(candidates[0]['support'],1)
        self.assertEqual(candidates[0]['completed_winning_episodes'],1)

    def test_losses_unresolved_and_nontraining_data_cannot_nominate_pairs(self):
        self.assertEqual(mine_interaction_candidates(self.engine.cards,[training_episode(won=False),training_episode(won=None)]),[])
        episode=training_episode();episode['split']='heldout'
        with self.assertRaises(ValueError):mine_interaction_candidates(self.engine.cards,[episode])

    def test_miner_validates_observed_legality_and_filters_to_candidate_deck(self):
        episode=training_episode();episode['steps'][0]['action_index']=20
        with self.assertRaises(ValueError):mine_interaction_candidates(self.engine.cards,[episode])
        without_a=[cid for cid in deck() if cid!='c0']+['c20']*4
        self.assertEqual(mine_interaction_candidates(self.engine.cards,self.episodes,deck=without_a),[])

    def test_four_intervention_decks_keep_exact_size_legality_and_shared_controls(self):
        controls=construct_ablation_decks(self.engine,deck(),['c0','c1'],seed=4)
        self.assertEqual(controls['decks']['11'],sorted(deck()))
        for cell,current in controls['decks'].items():
            self.assertFalse(self.engine.validate_deck(current))
            self.assertEqual(len(current),60)
            self.assertEqual(current.count('c0'),4 if cell[0]=='1' else 0)
            self.assertEqual(current.count('c1'),4 if cell[1]=='1' else 0)
        for cid in ('c0','c1'):
            self.assertEqual(len(controls['replacements'][cid]),4)
            self.assertFalse(set(controls['replacements'][cid])&{'c0','c1'})
        self.assertTrue(all(match['cost_distance']==0 for match in controls['matches']))
        both=Counter(controls['decks']['00']);base=Counter(cid for cid in deck() if cid not in {'c0','c1'})
        self.assertEqual(both-base,Counter(controls['replacements']['c0']+controls['replacements']['c1']))

    def test_control_sampling_is_deterministic_same_ink_type_and_inkability(self):
        self.engine.cards['c20']['colors']=['Sapphire']
        self.engine.cards['c21']['type']='Action'
        self.engine.cards['c22']['inkable']=False
        first=construct_ablation_decks(self.engine,deck(),['c0','c1'],seed=3)
        second=construct_ablation_decks(self.engine,deck(),['c0','c1'],seed=3)
        self.assertEqual(first,second)
        used=set(first['replacements']['c0']+first['replacements']['c1'])
        self.assertFalse(used&{'c20','c21','c22'})

    def test_missing_matching_controls_are_reported_without_illegal_fallback(self):
        for cid in self.engine.cards:
            if cid not in {'c0','c1'}:self.engine.cards[cid]['type']='Item'
        with self.assertRaisesRegex(ValueError,'No fully legal'):
            construct_ablation_decks(self.engine,deck(),['c0','c1'],seed=1,max_attempts=2)

    def test_positive_factorial_effect_needs_main_effects_controls_and_seed_evidence(self):
        summary=summarize_interaction(outcome_rows(),bootstrap_samples=50)
        self.assertEqual(summary['interaction_delta'],1)
        self.assertEqual(summary['A_effect_with_B'],1)
        self.assertEqual(summary['B_effect_with_A'],1)
        self.assertEqual(summary['independent_seed_clusters'],8)
        self.assertEqual(summary['status'],'positive_interaction_evidence_under_substitutions')

    def test_ordinary_deck_weakening_alone_does_not_count_as_interaction(self):
        summary=summarize_interaction(outcome_rows(pattern={'11':0,'10':0,'01':1,'00':1}),bootstrap_samples=50)
        self.assertEqual(summary['interaction_delta'],0)
        self.assertNotEqual(summary['status'],'positive_interaction_evidence_under_substitutions')

    def test_sparse_runs_remain_inconclusive_even_with_extreme_point_estimate(self):
        summary=summarize_interaction(outcome_rows(seeds=2),bootstrap_samples=50)
        self.assertEqual(summary['interaction_delta'],1)
        self.assertEqual(summary['status'],'inconclusive')
        self.assertTrue(any('Too few' in value for value in summary['inconclusive_reasons']))

    def test_reused_starts_and_replacement_trials_are_not_independent_seed_samples(self):
        summary=summarize_interaction(outcome_rows(seeds=3,replacements=4),bootstrap_samples=50)
        self.assertEqual(summary['complete_quartets'],24)
        self.assertEqual(summary['independent_seed_clusters'],3)

    def test_duplicate_control_compositions_do_not_fake_independent_controls(self):
        rows=outcome_rows()
        for row in rows:row['control_set_sha256']='same-composition'
        summary=summarize_interaction(rows,bootstrap_samples=50)
        self.assertEqual(summary['distinct_replacement_compositions'],1)
        self.assertEqual(summary['status'],'inconclusive')

    def test_unresolved_errors_and_bad_replays_exclude_whole_win_quartets(self):
        for alteration in ['unresolved','error','replay']:
            rows=outcome_rows(seeds=2)
            if alteration=='replay':rows[0]['replay']['verified']=False
            else:rows[0]['status']=alteration;rows[0]['winner']=None
            summary=summarize_interaction(rows,bootstrap_samples=50)
            self.assertEqual(summary['complete_quartets'],7)
            self.assertEqual(len(summary['excluded_quartets']),1)
            self.assertEqual(summary['status'],'inconclusive')

    def test_missing_cells_and_duplicate_cells_are_not_zero_imputed(self):
        rows=outcome_rows(seeds=1)
        summary=summarize_interaction(rows[1:],bootstrap_samples=50)
        self.assertEqual(summary['complete_quartets'],3)
        with self.assertRaises(ValueError):summarize_interaction(rows+[deepcopy(rows[0])])

    def test_same_roles_only_and_single_control_remain_inconclusive(self):
        rows=[row for row in outcome_rows() if row['starting_player']==0 and row['replacement_set']==0]
        summary=summarize_interaction(rows,bootstrap_samples=50)
        self.assertEqual(summary['status'],'inconclusive')
        self.assertTrue(any('counterbalanced' in value for value in summary['inconclusive_reasons']))
        self.assertTrue(any('replacement' in value for value in summary['inconclusive_reasons']))

    def test_replay_checks_indices_digests_terminal_outcome_and_catalog(self):
        runner=ToyRunner();pilots=[FrozenPilot({},deck(),0),FrozenPilot({},deck(),1)]
        result=runner(self.engine,[deck(),deck()],pilots,99)
        self.assertTrue(verify_legal_replay(self.engine,[deck(),deck()],result,99,0)['verified'])
        for field in ['index','digest','winner','catalog']:
            broken=deepcopy(result)
            if field=='index':broken['action_trace'][0]['index']=5
            elif field=='digest':broken['replay_sha256']='incorrect'
            elif field=='winner':broken['winner']=1
            else:broken['runtime']['catalog_sha256']='different-catalog'
            self.assertFalse(verify_legal_replay(self.engine,[deck(),deck()],broken,99,0)['verified'])

    def audit(self,**kwargs):
        options={'training_episodes':self.episodes,'seed_blocks':[810001,810002],
                 'replacements_per_pair':2,'bootstrap_samples':50,'max_pairs':1,
                 'runner':ToyRunner(),'max_actions':2,'max_turns':2,'policy_seed':21}
        options.update(kwargs)
        return run_interaction_audit(self.engine,deck(),FrozenPilot,deck(),FrozenPilot,**options)

    def test_runner_gets_all_four_cells_with_matched_hidden_seeds_and_frozen_pilots(self):
        runner=ToyRunner();report=self.audit(runner=runner)
        self.assertEqual(report['totals']['games_attempted'],32)
        self.assertEqual(report['totals']['legal_replays_verified'],32)
        self.assertTrue(all(not call['limits']['learn'] for call in runner.calls))
        for start in range(0,len(runner.calls),4):
            quartet=runner.calls[start:start+4]
            self.assertEqual(len({(call['seed'],call['starting_player']) for call in quartet}),1)
            self.assertEqual(len({tuple(call['policy_seeds']) for call in quartet}),1)
            self.assertNotIn(quartet[0]['seed'],quartet[0]['policy_seeds'])
        self.assertFalse(report['feedback_to_learner'])
        self.assertEqual(report['visibility'],'heldout_downstream_only')
        self.assertEqual(report['pairs'][0]['summary']['status'],'inconclusive')

    def test_only_public_cards_own_deck_and_independent_seed_reach_factories(self):
        seen=[]
        def factory(cards,own_deck,seed):
            self.assertEqual(set(cards),set(self.engine.cards))
            self.assertNotIn(self.engine.private,str(cards))
            self.assertEqual(own_deck,sorted(own_deck))
            seen.append((len(own_deck),seed))
            return FrozenPilot(cards,own_deck,seed)
        run_interaction_audit(self.engine,deck(),factory,deck(),factory,[900001],
            training_episodes=self.episodes,max_pairs=1,replacements_per_pair=1,
            bootstrap_samples=10,runner=ToyRunner())
        self.assertEqual(len(seen),16)

    def test_artifacts_preserve_exact_compositions_sources_and_replay_checksums(self):
        with TemporaryDirectory() as folder:
            report=self.audit(output=folder)
            self.assertEqual(json.loads((Path(folder)/'report.json').read_text()),report)
            row=report['pairs'][0]['records'][0]
            artifact=Path(row['replay_artifact_path'])
            self.assertEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(),row['replay_artifact_file_sha256'])
            payload=json.loads(artifact.read_text())
            self.assertEqual(digest(payload),row['replay_artifact_sha256'])
            self.assertTrue(verify_legal_replay(self.engine,payload['decks'],payload,payload['seed'],payload['starting_player'])['verified'])
            self.assertIn('interaction_audit.py',report['sources']['implementation_sha256'])
            self.assertEqual(report['sources']['catalog_sha256'],self.engine.catalog['catalog_sha256'])

    def test_no_pairs_reports_no_trials_and_supplied_recipes_are_rejected(self):
        report=self.audit(training_episodes=[])
        self.assertEqual(report['totals']['games_attempted'],0)
        self.assertEqual(report['pairs'],[])
        with self.assertRaises(ValueError):self.audit(candidates=[{'cards':['c0','c1']}])
        with self.assertRaises(ValueError):self.audit(seed_blocks=[810001,810001])

    def test_expired_deadline_starts_no_games_or_replays_and_preserves_missing_plan(self):
        runner=ToyRunner()
        with patch.object(self.engine,'new_game',side_effect=AssertionError('Game/replay started after deadline')):
            report=self.audit(runner=runner,deadline_unix=time.time()-1)
        self.assertEqual(runner.calls,[])
        self.assertTrue(report['truncated'])
        self.assertEqual(report['stop_reason'],'authorized_deadline')
        self.assertEqual(report['totals']['games_planned'],32)
        self.assertEqual(report['totals']['games_attempted'],0)
        self.assertEqual(report['totals']['games_not_started'],32)
        self.assertEqual(len(report['missing_planned_slots']),32)
        self.assertTrue(all(slot['reason']=='authorized_deadline' for slot in report['missing_planned_slots']))
        self.assertEqual(report['pairs'][0]['summary']['status'],'inconclusive')

    def test_deadline_after_game_skips_replay_and_all_remaining_planned_games(self):
        clock={'now':100.};runner=ToyRunner();original=self.engine.new_game
        starts=[]
        def start(*args,**kwargs):
            starts.append(True)
            return original(*args,**kwargs)
        def expires_after_game(*args,**kwargs):
            result=runner(*args,**kwargs)
            clock['now']=102.
            return result
        with patch('interaction_audit.time.time',side_effect=lambda:clock['now']),patch.object(self.engine,'new_game',side_effect=start):
            report=self.audit(runner=expires_after_game,deadline_unix=101.)
        self.assertEqual(len(starts),1) # The game ran; its replay never started.
        self.assertEqual(len(runner.calls),1)
        self.assertLessEqual(runner.calls[0]['limits']['max_wall_seconds'],1.)
        self.assertEqual(report['totals']['games_not_started'],31)
        self.assertEqual(report['totals']['legal_replays_verified'],0)
        proof=report['pairs'][0]['records'][0]['replay']
        self.assertEqual(proof['stop_reason'],'authorized_deadline')
        self.assertEqual(proof['stage'],'replay_not_started')
        self.assertEqual(report['pairs'][0]['summary']['status'],'inconclusive')

    def test_deadline_interrupts_replay_already_inside_an_engine_transition(self):
        runner=ToyRunner();pilots=[FrozenPilot({},deck(),0),FrozenPilot({},deck(),1)]
        result=runner(self.engine,[deck(),deck()],pilots,99)
        original=self.engine.step;entered=[];finished=[]
        def slow_step(*args,**kwargs):
            entered.append(True)
            time.sleep(.2)
            finished.append(True)
            return original(*args,**kwargs)
        with patch.object(self.engine,'step',side_effect=slow_step):
            proof=verify_legal_replay(self.engine,[deck(),deck()],result,99,0,deadline_unix=time.time()+.02)
        self.assertEqual(entered,[True])
        self.assertEqual(finished,[])
        self.assertFalse(proof['verified'])
        self.assertTrue(proof['truncated'])
        self.assertEqual(proof['stop_reason'],'authorized_deadline')

    def test_real_core_deck_runner_and_legal_replay_smoke(self):
        from engine import Engine
        from experiment_core import RandomPilot,public_card_definitions,run_game
        from experiment_features import random_legal_deck
        from rules_catalog import compile_catalog
        import random
        engine=Engine(compile_catalog());cards=public_card_definitions(engine)
        decks=[random_legal_deck(cards,random.Random(seed)) for seed in (11,12)]
        pilots=[RandomPilot(cards,current,seed=100+i) for i,current in enumerate(decks)]
        record=run_game(engine,decks,pilots,seed=456789,max_actions=8,max_turns=5,
                        max_wall_seconds=10,max_cpu_seconds=10,decision_wall_seconds=2)
        self.assertNotEqual(record['status'],'error',record.get('error'))
        proof=verify_legal_replay(engine,decks,record,456789,0)
        self.assertTrue(proof['verified'],proof)
        self.assertEqual(proof['legal_actions_checked'],record['actions'])


if __name__=='__main__':
    unittest.main()
