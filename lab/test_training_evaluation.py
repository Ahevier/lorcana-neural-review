"""Balanced matched evaluation, seed isolation, quotas and frozen policies."""
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager,nullcontext
from copy import deepcopy
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from training_evaluation import evaluate_training,planned_game_count,reserve_seed_blocks


def deck(group):return [f'{group}{i:02}' for i in range(15) for _ in range(4)]


class PublicEngine:
    def __init__(self):
        self.cards={cid:{'id':cid,'colors':['Amber'],'type':'Character','cost':2}
                    for group in 'ABC' for cid in deck(group)}
        self.catalog={'catalog_sha256':'public-fixture'}
        self.hidden='ENGINE_PRIVATE_SENTINEL'
    def canonical_card_id(self,cid):return cid
    def validate_deck(self,cards):
        return [] if len(cards)==60 and set(cards)<=self.cards.keys() and max(Counter(cards).values())<=4 else ['illegal']


class Pilot:
    def __init__(self,name,own_deck,seed):
        self.name=name;self.own_deck=list(own_deck);self.seed=seed;self.calls=0
    def choose(self,view):self.calls+=1;return 0
    def snapshot(self):return {'name':self.name,'own_deck':self.own_deck,'calls':self.calls,'seed':self.seed}
    def update(self,*args):raise AssertionError('Held-out outcome reached a learner.')
    def on_game_end(self,*args):raise AssertionError('Evaluation called an outcome callback.')


class Runner:
    def __init__(self):self.calls=[];self.cell=None
    def __call__(self,engine,decks,pilots,seed,starting_player=0,learn=False,**bounds):
        for seat,pilot in enumerate(pilots):
            pilot.choose({'seat':seat,'legal_actions':[{'kind':'end'}],'observation':{'private':'VIEW_PRIVATE_SENTINEL'},'history':[]})
        self.calls.append({'cell':self.cell,'decks':deepcopy(decks),'pilots':pilots,'seed':seed,
                           'starting_player':starting_player,'learn':learn,'bounds':bounds})
        return {'status':'completed','winner':0,'actions':2,'turns':1,
                'episodes':'EPISODE_PRIVATE_SENTINEL','trace':'TRACE_PRIVATE_SENTINEL'}


class BalancedEvaluationChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=Path(self.tmp.name)/'heldout-seeds.json';self.engine=PublicEngine()
        self.reference=self.factory('reference');self.runner=Runner()

    def factory(self,name):
        def factory(cards,own_deck,seed):
            self.assertEqual(set(cards),set(self.engine.cards));self.assertEqual(own_deck,sorted(own_deck))
            return Pilot(name,own_deck,seed)
        return factory

    def candidates(self,n=2):
        names=['neural','pps','switch','voyager'][:n]
        return [{'track':name,'deck':deck('B'),'initial_deck':deck('A'),
                 'pilot_factory':self.factory('trained:'+name),'initial_factory':self.factory('initial:'+name),
                 'checkpoint':{'weights':[i,2],'private':'CHECKPOINT_PRIVATE_SENTINEL'},
                 'initial_checkpoint':{'weights':[0,0],'private':'INITIAL_PRIVATE_SENTINEL'},
                 'budget':{'training_games':128,'cpu_seconds':10}}
                for i,name in enumerate(names)]

    @contextmanager
    def scope(self,cell_id,track,limits):
        self.runner.cell=cell_id
        try:yield
        finally:self.runner.cell=None

    def evaluate(self,candidates=None,**kwargs):
        defaults={'seed_ledger_path':self.ledger,'deck_bank':[deck('C')],
                  'opponents':[{'id':'random:control','deck':deck('A'),'pilot_factory':self.factory('opponent')}],
                  'seed_blocks':2,'bootstrap_samples':30,'runner':self.runner,'cell_context':self.scope}
        defaults.update(kwargs)
        return evaluate_training(self.engine,candidates or self.candidates(),self.reference,**defaults)

    def test_four_tracks_have_148_balanced_slots_and_full_cross_swap(self):
        report=self.evaluate(self.candidates(4),max_games=148)
        self.assertEqual(planned_game_count(4),148)
        self.assertEqual(len(self.runner.calls),148);self.assertEqual(len(report['cells']),37)
        self.assertEqual(report['totals']['games_scheduled'],148)
        self.assertEqual(report['totals']['games_attempted'],148)
        for cell in report['cells'].values():
            self.assertEqual(cell['games_started'],4);self.assertEqual(cell['games_completed'],4)
            self.assertEqual(cell['by_starting_role']['first']['attempted'],2)
            self.assertEqual(cell['by_starting_role']['second']['attempted'],2)
        for pilot,row in report['cross_swap'].items():
            self.assertEqual(set(row),{'neural','pps','switch','voyager'})
            self.assertEqual(report['combined_metric'][pilot]['trained']['wins'],row[pilot]['wins'])

    def test_initial_trained_use_identical_bank_seeds_seats_and_rng(self):
        self.evaluate()
        grouped=defaultdict(list)
        for call in self.runner.calls:grouped[call['cell']].append(call)
        for name in ['neural','pps']:
            first=grouped[f'pilot:initial:{name}:bank0'];trained=grouped[f'pilot:trained:{name}:bank0']
            key=lambda c:(c['seed'],next(i for i,p in enumerate(c['pilots']) if p.name!='opponent'))
            for a,b in zip(sorted(first,key=key),sorted(trained,key=key)):
                self.assertEqual(a['seed'],b['seed']);self.assertEqual(a['decks'],b['decks'])
                self.assertEqual([p.seed for p in a['pilots']],[p.seed for p in b['pilots']])
                self.assertTrue(all(p.seed!=a['seed'] for p in a['pilots']))
                self.assertFalse(a['learn']);self.assertEqual(a['starting_player'],0)
        # Each complete round offers every cell exactly once, before any cell
        # can spend its next game allowance. The next round starts elsewhere.
        ids=list(grouped);size=len(ids)
        self.assertEqual(set(c['cell'] for c in self.runner.calls[:size]),set(ids))
        self.assertNotEqual(self.runner.calls[0]['cell'],self.runner.calls[size]['cell'])

    def test_pilot_and_builder_factors_rebind_to_the_correct_deck(self):
        report=self.evaluate()
        for call in self.runner.calls:
            own=next(p for p in call['pilots'] if p.name!='opponent')
            if call['cell'].startswith('pilot:'):self.assertEqual(own.own_deck,deck('C'))
            elif call['cell'].startswith('builder:initial:') or call['cell'].startswith('combined:initial:'):
                self.assertEqual(own.own_deck,deck('A'))
            elif call['cell'].startswith(('builder:trained:','cross:')):self.assertEqual(own.own_deck,deck('B'))
        delta=report['pilot_metric']['neural']['trained_minus_initial']
        self.assertEqual(delta['conservative_rate_delta'],0)
        self.assertEqual(delta['per_budget_unit']['training_games'],0)
        self.assertEqual(delta['paired_seed_block_interval'],[0,0])
        self.assertIn('reference pilot',report['metadata']['builder_metric_bias'])

    def test_improvement_is_measured_on_matched_seats_not_control_win_counts(self):
        def improvement(engine,decks,pilots,seed,**kwargs):
            seat=next(i for i,p in enumerate(pilots) if p.name!='opponent')
            own=pilots[seat]
            won=own.name.startswith('trained:') or (own.name=='reference' and own.own_deck==deck('B'))
            return {'status':'completed','winner':seat if won else 1-seat,'actions':2,'turns':1}
        report=self.evaluate(runner=improvement)
        for family in ['pilot_metric','builder_metric','combined_metric']:
            for row in report[family].values():
                self.assertEqual(row['initial']['wins'],0)
                self.assertEqual(row['trained']['wins'],4)
                self.assertEqual(row['trained_minus_initial']['conservative_rate_delta'],1)
                self.assertEqual(row['trained_minus_initial']['paired_seed_block_interval'],[1,1])
                self.assertEqual(row['trained_minus_initial']['per_budget_unit']['training_games'],1/128)

    def test_cell_game_allowance_cannot_starve_other_cells(self):
        blocked='pilot:trained:neural:bank0'
        report=self.evaluate(cell_budgets={blocked:{'max_games':0}})
        self.assertEqual(report['cells'][blocked]['games_started'],0)
        self.assertEqual(report['cells'][blocked]['games_budget_skipped'],4)
        self.assertEqual(report['cells'][blocked]['games_unresolved'],4)
        self.assertEqual(report['cells'][blocked]['conservative_win_rate'],0)
        for cid,cell in report['cells'].items():
            if cid!=blocked:self.assertEqual(cell['games_completed'],4)
        self.assertEqual(report['totals']['games_scheduled']-report['totals']['games_started'],4)

    def test_time_allowance_counts_active_cell_time_and_clamps_remaining(self):
        clock={'wall':0.,'cpu':0.}
        original=self.runner
        def slow(*args,**kwargs):
            result=original(*args,**kwargs)
            if original.cell.startswith('pilot:trained:neural:'):
                clock['wall']+=.75;clock['cpu']+=.2
            return result
        blocked='pilot:trained:neural:bank0'
        with patch('training_evaluation.time.perf_counter',lambda:clock['wall']),patch('training_evaluation.time.process_time',lambda:clock['cpu']):
            report=self.evaluate(runner=slow,cell_budgets={blocked:{'max_cell_wall_seconds':1.,'max_cell_cpu_seconds':1.}})
        own=[c for c in original.calls if c['cell']==blocked]
        self.assertEqual([c['bounds']['max_wall_seconds'] for c in own],[1.,.25])
        self.assertEqual(report['cells'][blocked]['games_started'],2)
        self.assertEqual(report['cells'][blocked]['games_budget_skipped'],2)
        for cid,cell in report['cells'].items():
            if cid!=blocked:self.assertEqual(cell['games_completed'],4)

    def test_frozen_inputs_private_payloads_and_outcome_noninterference(self):
        prototype=Pilot('frozen',deck('A'),7);before=deepcopy(prototype.snapshot())
        candidate=self.candidates(1)[0]
        candidate['pilot_factory']=lambda cards,own_deck,seed:prototype
        checkpoints=deepcopy({k:candidate[k] for k in ['checkpoint','initial_checkpoint']})
        cards=deepcopy(self.engine.cards);rng=random.getstate()
        report=self.evaluate([candidate]);serialized=json.dumps(report)
        self.assertEqual(prototype.snapshot(),before);self.assertEqual(self.engine.cards,cards)
        self.assertEqual(random.getstate(),rng)
        self.assertEqual({k:candidate[k] for k in checkpoints},checkpoints)
        for label in ['ENGINE','VIEW','EPISODE','TRACE','CHECKPOINT','INITIAL']:
            self.assertNotIn(label+'_PRIVATE_SENTINEL',serialized)
        self.assertFalse(report['metadata']['independent_discovery']['prior_free_claim'])
        self.assertIn('no outcome callbacks',report['metadata']['freeze_policy'])

    def test_fresh_ledger_ranges_and_explicit_reuse_rejection(self):
        first=self.evaluate();second=self.evaluate()
        a=first['metadata']['seed_reservation'];b=second['metadata']['seed_reservation']
        self.assertEqual(a['stop_exclusive'],b['start'])
        ledger=json.loads(self.ledger.read_text());before=deepcopy(ledger)
        with self.assertRaisesRegex(ValueError,'already been reserved'):
            self.evaluate(seed_start=a['start'])
        self.assertEqual(json.loads(self.ledger.read_text()),before)
        self.assertEqual([r['status'] for r in ledger['reservations']],['reserved_forever']*2)
        self.assertNotIn('CHECKPOINT_PRIVATE_SENTINEL',self.ledger.read_text())

    def test_ledger_allocation_is_atomic_and_failed_run_range_stays_consumed(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:reserve_seed_blocks(self.ledger,2),range(8)))
        ranges=sorted((r['start'],r['stop_exclusive']) for r in rows)
        self.assertEqual(len(set(ranges)),8)
        self.assertTrue(all(a[1]==b[0] for a,b in zip(ranges,ranges[1:])))
        broken=Path(self.tmp.name)/'broken.json';broken.write_text('{not-json')
        with self.assertRaises(json.JSONDecodeError):reserve_seed_blocks(broken,1)
        self.assertEqual(broken.read_text(),'{not-json')

    def test_post_reservation_failure_cannot_reuse_its_seeds(self):
        with patch('experiment_core.random_legal_deck',side_effect=RuntimeError('sampler failed')):
            with self.assertRaisesRegex(RuntimeError,'sampler failed'):
                self.evaluate(deck_bank=None)
        first=json.loads(self.ledger.read_text())['reservations'][0]
        report=self.evaluate()
        self.assertEqual(report['metadata']['seed_reservation']['start'],first['stop_exclusive'])

    def test_validation_happens_before_reservation_or_factories(self):
        for overrides in ({'max_games':1},{'cell_budgets':{'unknown':{'max_games':0}}},
                          {'track_budgets':{'unknown':{'max_wall_seconds':2}}},
                          {'output_path':self.ledger},{'max_wall_seconds':None}):
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):self.evaluate(**overrides)
            self.assertFalse(self.ledger.exists());self.assertEqual(self.runner.calls,[])

    def test_sanitized_errors_and_unresolved_denominators(self):
        count=0
        def mixed(*args,**kwargs):
            nonlocal count
            count+=1
            if count==1:raise RuntimeError('ERROR_PRIVATE_SENTINEL')
            if count==2:return {'status':'unresolved','budget':{'stop_reason':'model_budget'}}
            return self.runner(*args,**kwargs)
        report=self.evaluate(runner=mixed)
        totals=report['totals']
        self.assertEqual(totals['games_errors'],1);self.assertEqual(totals['games_unresolved'],1)
        self.assertEqual(totals['games_completed'],totals['games_started']-2)
        self.assertEqual(totals['conservative_win_rate'],totals['wins']/totals['games_scheduled'])
        self.assertEqual(totals['resolved_win_rate'],totals['wins']/totals['games_completed'])
        self.assertNotIn('ERROR_PRIVATE_SENTINEL',json.dumps(report))
        self.assertEqual(totals['stop_reasons']['model_budget'],1)

    def test_scoped_model_quotas_stay_per_cell_and_do_not_reset_per_game(self):
        class Exhausted(RuntimeError):budget_exhausted=True
        class Meter:
            def __init__(self):self.calls=0
            def __deepcopy__(self,memo):return self
            def charge(self):
                if self.calls>=1:raise Exhausted('cell inference quota')
                self.calls+=1
        meters={};active={'meter':None}
        @contextmanager
        def scope(cid,track,limits):
            self.runner.cell=cid
            active['meter']=meters.setdefault(cid,Meter())
            try:yield
            finally:active['meter']=None;self.runner.cell=None
        class MeteredPilot(Pilot):
            def choose(self,view):self.meter.charge();return super().choose(view)
        def factory(cards,own_deck,seed):
            p=MeteredPilot('metered',own_deck,seed);p.meter=active['meter'];return p
        candidate=self.candidates(1)[0];candidate['pilot_factory']=factory;candidate['initial_factory']=factory
        report=self.evaluate([candidate],cell_context=scope)
        for cid,cell in report['cells'].items():
            if cell['pilot_track']=='neural':
                self.assertEqual(meters[cid].calls,1)
                self.assertEqual(cell['games_completed'],1);self.assertEqual(cell['games_unresolved_started'],3)
            else:self.assertEqual(cell['games_completed'],4)

    def test_aggregate_report_is_written_without_checkpoints_or_private_views(self):
        output=Path(self.tmp.name)/'reports'/'balanced.json'
        report=self.evaluate(output_path=output,seed_blocks=1)
        self.assertEqual(json.loads(output.read_text()),report)
        self.assertIsNone(report['totals']['uncertainty']['interval'])
        self.assertIn('random:control',report['totals']['matchup_profiles'])
        self.assertEqual(len(report['metadata']['candidates'][0]['checkpoint_sha256']),64)


class RealRunnerIntegrationCheck(unittest.TestCase):
    def test_fourteen_one_action_slots_use_the_real_core_without_learning(self):
        from engine import Engine
        from experiment_core import RandomPilot,random_legal_deck
        from rules_catalog import compile_catalog
        engine=Engine(compile_catalog());rng=random.Random(913)
        initial=random_legal_deck(engine,rng);trained=random_legal_deck(engine,rng);bank=random_legal_deck(engine,rng)
        factory=lambda cards,own_deck,seed:RandomPilot(cards,own_deck,seed)
        candidate={'track':'random','deck':trained,'initial_deck':initial,'pilot_factory':factory,'initial_factory':factory,
                   'checkpoint':{'version':1},'initial_checkpoint':{'version':0}}
        with tempfile.TemporaryDirectory() as folder:
            report=evaluate_training(engine,[candidate],factory,seed_ledger_path=Path(folder)/'seeds.json',
                seed_blocks=1,deck_bank=[bank],max_actions=1,max_turns=1,max_games=14,bootstrap_samples=10)
        self.assertEqual(report['totals']['games_started'],14)
        self.assertEqual(report['totals']['games_unresolved_started'],14)
        self.assertEqual(report['totals']['games_errors'],0)
        self.assertEqual(report['totals']['games_budget_skipped'],0)
        self.assertNotIn('episodes',json.dumps(report))


if __name__=='__main__':unittest.main()
