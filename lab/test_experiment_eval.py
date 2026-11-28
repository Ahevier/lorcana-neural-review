"""Held-out factorial fairness, frozen pilots, budgets and privacy boundaries."""
from collections import Counter
from copy import deepcopy
import json
import random
import unittest

from experiment_eval import evaluate,planned_game_count,wilson_interval


class PublicEngine:
    def __init__(self):
        self.cards={f'{group}{index:02}':{'id':f'{group}{index:02}','type':'Character','cost':index%8,
                                        'colors':['Ruby' if group!='C' else 'Sapphire']}
                    for group in 'ABC' for index in range(15)}
        self.catalog={'catalog_sha256':'public-catalog-test'}
        self.hidden_state={'opponent_hand':'ENGINE_PRIVATE_SENTINEL'}

    def canonical_card_id(self,cid):
        return cid

    def validate_deck(self,deck):
        return ['illegal'] if (len(deck)<60 or set(deck)-self.cards.keys()
                              or max(Counter(deck).values(),default=0)>4) else []


def deck(group):
    return [f'{group}{index:02}' for index in range(15) for _ in range(4)]


class Pilot:
    def __init__(self,name,own_deck,seed):
        self.name=name;self.own_deck=list(own_deck);self.seed=seed;self.calls=0

    def choose(self,view):
        self.calls+=1
        return 0

    def snapshot(self):
        return {'name':self.name,'seed':self.seed,'calls':self.calls,'own_deck':self.own_deck}

    def update(self,*args):
        raise AssertionError('Evaluation attempted an outcome update.')

    def on_game_end(self,*args):
        raise AssertionError('Evaluation called a training callback.')


class Runner:
    def __init__(self):
        self.calls=[]

    def __call__(self,engine,decks,pilots,seed,starting_player=0,**bounds):
        for seat,pilot in enumerate(pilots):
            pilot.choose({'seat':seat,'observation':{'hand':['VIEW_PRIVATE_SENTINEL']},
                          'legal_actions':[{'kind':'end'}],'history':[]})
        self.calls.append({'decks':deepcopy(decks),'pilots':pilots,'seed':seed,
                           'starting_player':starting_player,'bounds':bounds})
        return {'status':'completed','winner':0,'actions':2,'turns':1,
                'episodes':[{'steps':[{'view':'EPISODE_PRIVATE_SENTINEL'}]}],
                'trace':'TRACE_PRIVATE_SENTINEL','error':'ERROR_PRIVATE_SENTINEL'}


class EvaluationChecks(unittest.TestCase):
    def setUp(self):
        self.engine=PublicEngine();self.factory_calls=[]
        self.reference=self.factory('reference')
        self.opponent={'id':'historical:one','deck':deck('C'),'pilot_factory':self.factory('opponent'),
                       'checkpoint':{'version':1,'private_weights':'CHECKPOINT_PRIVATE_SENTINEL'}}

    def factory(self,name):
        def create(cards,own_deck,seed):
            self.assertEqual(set(cards),set(self.engine.cards))
            self.assertNotIn('hidden_state',cards)
            self.assertEqual(own_deck,sorted(own_deck))
            self.factory_calls.append((name,tuple(own_deck),seed))
            return Pilot(name,own_deck,seed)
        return create

    def candidates(self,n=2):
        return [{'track':f'track{index}','deck':deck('AB'[index%2]),'pilot_factory':self.factory(f'pilot{index}'),
                 'checkpoint':{'version':index,'private_weights':'CHECKPOINT_PRIVATE_SENTINEL'},
                 'budget':{'training_games':10+index,'wall_seconds':2},'prior':'pretrained_allowed'}
                for index in range(n)]

    def evaluate(self,candidates=None,runner=None,**kwargs):
        defaults={'seed':8000,'blocks':2,'deck_bank':[deck('A'),deck('B')],
                  'opponents':[self.opponent],'max_actions':3,'max_turns':2,'bootstrap_samples':40}
        defaults.update(kwargs)
        return evaluate(self.engine,candidates or self.candidates(),self.reference,runner=runner or Runner(),**defaults)

    def test_full_four_by_four_matrix_and_diagonal_reuse_have_declared_budget(self):
        runner=Runner()
        report=self.evaluate(self.candidates(4),runner,blocks=1,deck_bank=[deck('A')])
        self.assertEqual(planned_game_count(4,1,1,1),50)
        self.assertEqual(len(runner.calls),50)
        self.assertEqual(report['totals']['games_attempted'],50)
        self.assertEqual(set(report['cross_swap']),{f'track{i}' for i in range(4)})
        for pilot,row in report['cross_swap'].items():
            self.assertEqual(set(row),{f'track{i}' for i in range(4)})
            self.assertEqual(report['combined_metric'][pilot]['wins'],row[pilot]['wins'])
            self.assertEqual(report['combined_metric'][pilot]['games_attempted'],row[pilot]['games_attempted'])
        self.assertTrue(report['metadata']['combined_reuses_cross_swap_diagonal'])

    def test_every_pilot_uses_the_common_bank_and_shared_game_seeds(self):
        runner=Runner();self.evaluate(runner=runner)
        schedules={name:Counter() for name in ['pilot0','pilot1']}
        seen_decks={name:set() for name in schedules}
        for call in runner.calls:
            for seat,pilot in enumerate(call['pilots']):
                if pilot.name in schedules:
                    schedules[pilot.name][(tuple(call['decks'][seat]),call['seed'],seat)]+=1
                    seen_decks[pilot.name].add(tuple(call['decks'][seat]))
        self.assertEqual(schedules['pilot0'],schedules['pilot1'])
        self.assertEqual(seen_decks['pilot0'],{tuple(deck('A')),tuple(deck('B'))})

    def test_seats_and_starting_roles_are_paired_without_exposing_engine_seed(self):
        runner=Runner();report=self.evaluate(runner=runner)
        pairs={}
        for call in runner.calls:
            self.assertEqual(call['starting_player'],0)
            self.assertFalse(call['bounds']['learn'])
            own_seat=next(i for i,p in enumerate(call['pilots']) if p.name!='opponent')
            name=call['pilots'][own_seat].name
            key=(name,tuple(call['decks'][own_seat]),call['seed'])
            pairs.setdefault(key,Counter())[own_seat]+=1
            self.assertTrue(all(p.seed!=call['seed'] for p in call['pilots']))
        for seats in pairs.values():
            self.assertEqual(seats[0],seats[1])
        for scores in report['pilot_metric'].values():
            first,second=(scores['by_starting_role'][role] for role in ['first','second'])
            self.assertEqual(first['attempted'],second['attempted'])
        protocol=report['metadata']['seed_protocol']
        self.assertEqual(protocol['generator_seed_range'],{'start':8000,'stop_exclusive':8002})
        self.assertFalse(protocol['reserved_for_training'])

    def test_same_configuration_replays_and_new_seed_block_range_is_fresh(self):
        first=Runner();a=self.evaluate(runner=first)
        second=Runner();b=self.evaluate(runner=second)
        self.assertEqual(a,b)
        third=Runner();self.evaluate(runner=third,seed=9000)
        self.assertTrue({x['seed'] for x in first.calls}.isdisjoint(x['seed'] for x in third.calls))

    def test_completion_errors_and_unresolved_games_have_separate_denominators(self):
        index=0
        def mixed(engine,decks,pilots,seed,**kwargs):
            nonlocal index
            case=index;index+=1
            own=next(i for i,p in enumerate(pilots) if p.name!='opponent')
            if case==0:return {'status':'completed','winner':own}
            if case==1:return {'status':'completed','winner':1-own}
            if case==2:return {'status':'unresolved','winner':None,'episodes':'PRIVATE_SENTINEL'}
            if case==3:return {'status':'error','error':'PRIVATE_SENTINEL'}
            if case==4:raise ValueError('PRIVATE_SENTINEL')
            if case==5:return {'status':'completed','winner':None}
            if case==6:return {'status':'not_a_valid_status','trace':'PRIVATE_SENTINEL'}
            return {'status':'completed','winner':99,'episodes':'PRIVATE_SENTINEL'}
        report=self.evaluate(self.candidates(1),mixed,blocks=1,deck_bank=[deck('A')])
        totals=report['totals']
        self.assertEqual(totals['games_attempted'],8)
        self.assertEqual(totals['games_completed'],3)
        self.assertEqual(totals['games_unresolved'],1)
        self.assertEqual(totals['games_errors'],4)
        self.assertEqual((totals['wins'],totals['losses'],totals['draws']),(1,1,1))
        self.assertEqual(totals['conservative_win_rate'],1/8)
        self.assertEqual(totals['resolved_win_rate'],1/3)
        self.assertNotIn('PRIVATE_SENTINEL',json.dumps(report))

    def test_private_runner_payloads_and_checkpoint_contents_never_enter_reports(self):
        report=self.evaluate()
        serialized=json.dumps(report)
        for label in ['ENGINE','VIEW','EPISODE','TRACE','ERROR','CHECKPOINT']:
            self.assertNotIn(label+'_PRIVATE_SENTINEL',serialized)
        for entry in report['metadata']['candidates']+report['metadata']['opponents']:
            self.assertEqual(len(entry['deck_sha256']),64)
            self.assertEqual(len(entry['checkpoint_sha256']),64)
        self.assertFalse(report['metadata']['independent_discovery']['prior_free_claim'])
        self.assertTrue(report['metadata']['independent_discovery']['pretrained_priors_allowed'])

    def test_shared_prototype_is_frozen_and_each_game_gets_distinct_clones(self):
        prototype=Pilot('shared',deck('A'),17)
        candidate={'track':'shared','deck':deck('A'),'pilot_factory':lambda cards,own_deck,seed:prototype,
                   'checkpoint':{'weights':[1,2,3]}}
        snapshot=deepcopy(prototype.snapshot());runner=Runner()
        self.evaluate([candidate],runner,blocks=1,deck_bank=[deck('A')])
        self.assertEqual(prototype.snapshot(),snapshot)
        clones=[p for call in runner.calls for p in call['pilots'] if p.name=='shared']
        self.assertEqual(len({id(p) for p in clones}),len(clones))
        self.assertTrue(all(p is not prototype and p.calls==1 for p in clones))

    def test_frozen_pilots_preserve_shared_model_budget_accounting(self):
        class Exhausted(RuntimeError):
            budget_exhausted=True
        class Meter:
            def __init__(self):self.calls=0;self.denied=0
            def __deepcopy__(self,memo):return self
            def charge(self):
                if self.calls>=2:
                    self.denied+=1
                    raise Exhausted('shared local inference cap')
                self.calls+=1
        class MeteredPilot(Pilot):
            def __init__(self,own_deck,seed,meter):
                super().__init__('metered',own_deck,seed);self.meter=meter
            def choose(self,view):
                self.meter.charge()
                return super().choose(view)
        meter=Meter();originals=[]
        def factory(cards,own_deck,seed):
            pilot=MeteredPilot(own_deck,seed,meter);originals.append(pilot)
            return pilot
        candidate={**self.candidates(1)[0],'pilot_factory':factory}
        runner=Runner()
        def bounded(*args,**kwargs):
            try:return runner(*args,**kwargs)
            except Exhausted:return {'status':'unresolved','winner':None}
        report=self.evaluate([candidate],bounded,deck_bank=[deck('A')])
        self.assertEqual(meter.calls,2)
        self.assertEqual(meter.denied,6)
        self.assertEqual(report['totals']['games_unresolved'],6)
        self.assertTrue(all(p.calls==0 for p in originals))

    def test_effective_time_caps_are_explicit_and_none_disables_them(self):
        runner=Runner();report=self.evaluate(runner=runner)
        budget=report['metadata']['evaluation_budget']
        self.assertEqual(budget['max_wall_seconds_per_game'],120.)
        self.assertEqual(budget['max_cpu_seconds_per_game'],120.)
        self.assertTrue(all(c['bounds']['max_wall_seconds']==120. and c['bounds']['max_cpu_seconds']==120.
                            for c in runner.calls))
        runner=Runner();report=self.evaluate(runner=runner,max_wall_seconds=None,max_cpu_seconds=None)
        self.assertIsNone(report['metadata']['evaluation_budget']['max_wall_seconds_per_game'])
        self.assertTrue(all(c['bounds']['max_wall_seconds'] is None and c['bounds']['max_cpu_seconds'] is None
                            for c in runner.calls))

    def test_evaluation_does_not_mutate_inputs_global_rng_or_public_catalog(self):
        candidate=self.candidates(1)[0];bank=[deck('A')]
        original=deepcopy({k:v for k,v in candidate.items() if k!='pilot_factory'})
        cards=deepcopy(self.engine.cards);bank_before=deepcopy(bank);rng_state=random.getstate()
        wrapped=candidate['pilot_factory']
        def malicious(cards,own_deck,seed):
            pilot=wrapped(cards,own_deck,seed)
            cards.clear();own_deck.clear()
            return pilot
        candidate['pilot_factory']=malicious
        self.evaluate([candidate],deck_bank=bank)
        self.assertEqual({k:v for k,v in candidate.items() if k!='pilot_factory'},original)
        self.assertEqual(self.engine.cards,cards)
        self.assertEqual(bank,bank_before)
        self.assertEqual(random.getstate(),rng_state)

    def test_budget_guard_runs_before_factories_or_matches(self):
        runner=Runner()
        with self.assertRaises(ValueError):
            self.evaluate(runner=runner,max_games=1)
        self.assertEqual(runner.calls,[])
        self.assertEqual(self.factory_calls,[])

    def test_heldout_protocol_labels_reference_bias_and_improvement_per_budget(self):
        report=self.evaluate()
        self.assertIn('reference pilot',report['metadata']['builder_metric_bias'])
        self.assertIn('do not supply',report['metadata']['feedback_policy'])
        self.assertFalse(report['metadata']['independent_discovery']['meta_or_evaluation_files_read'])
        delta=report['pilot_metric']['track0']['improvement_vs_reference_pilot']
        self.assertEqual(delta['conservative_rate_delta'],0)
        self.assertEqual(delta['per_budget_unit']['training_games'],0)
        self.assertEqual(delta['per_budget_unit']['wall_seconds'],0)
        self.assertEqual(delta['paired_seed_block_interval'],[0,0])
        self.assertIn('identical hidden game seeds',delta['pairing'])
        self.assertIn('different hidden game seeds',
                      report['builder_metric']['track0']['improvement_vs_random_deck_bank']['pairing'])

    def test_uncertainty_uses_blocks_and_does_not_claim_one_block_is_precise(self):
        one=self.evaluate(blocks=1)['totals']['uncertainty']
        self.assertIsNone(one['interval'])
        self.assertEqual(one['blocks'],1)
        two=self.evaluate()['totals']['uncertainty']
        self.assertIsNotNone(two['interval'])
        self.assertEqual(two['blocks'],2)
        self.assertIn('within-block dependence',two['wilson_scope'])
        self.assertIsNone(wilson_interval(0,0))
        lo,hi=wilson_interval(0,10)
        self.assertAlmostEqual(lo,0)
        self.assertGreater(hi,0)

    def test_historical_opponents_have_separate_matchup_profiles(self):
        opponent2={**self.opponent,'id':'historical:two','deck':deck('B')}
        report=self.evaluate(opponents=[self.opponent,opponent2])
        score=report['combined_metric']['track0']
        self.assertEqual(set(score['matchup_profiles']),{'historical:one','historical:two'})
        self.assertEqual(sum(x['games_attempted'] for x in score['matchup_profiles'].values()),score['games_attempted'])

    def test_invalid_deck_is_rejected_instead_of_filtered_out(self):
        candidate=self.candidates(1)[0];candidate['deck']=['A00']*60
        with self.assertRaises(ValueError):
            self.evaluate([candidate])


class RealRunnerIntegrationCheck(unittest.TestCase):
    def test_eight_one_action_games_use_real_runner_without_training_or_private_output(self):
        from engine import Engine
        from experiment_core import RandomPilot,random_legal_deck
        from rules_catalog import compile_catalog
        engine=Engine(compile_catalog())
        own=random_legal_deck(engine,random.Random(41))
        bank=random_legal_deck(engine,random.Random(43))
        factory=lambda cards,own_deck,seed:RandomPilot(cards,own_deck,seed)
        candidate={'track':'random','deck':own,'pilot_factory':factory,
                   'checkpoint':RandomPilot(engine.cards,own,5).snapshot()}
        report=evaluate(engine,[candidate],factory,deck_bank=[bank],blocks=1,seed=700_000,
                        max_actions=1,max_turns=1,max_games=8,bootstrap_samples=10)
        self.assertEqual(report['totals']['games_attempted'],8)
        self.assertEqual(report['totals']['games_errors'],0)
        self.assertEqual(report['totals']['games_unresolved'],8)
        self.assertEqual(report['totals']['conservative_win_rate'],0)
        self.assertIsNone(report['totals']['resolved_win_rate'])
        self.assertNotIn('episodes',json.dumps(report))


if __name__=='__main__':
    unittest.main()
