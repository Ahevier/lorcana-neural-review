"""Fast synthetic validation checks; no native games, fitting or builds."""
import copy
from pathlib import Path
import unittest
import run_route_gate as G


def identity(name):
    return {'net_file':'/'+name+'.json','net_sha256':name+'header','bin_sha256':name+'weights',
            'encoder_file':'/encoder.json','encoder_sha256':'enc','graph_sha256':'graph','config':{'test':1}}


def side(policy, baseline):
    delegate={k:baseline[k] for k in ('net_file','net_sha256','bin_sha256','encoder_sha256')}
    return {'kind':'az','mulligan':G.S.NATIVE_VALUE_MULLIGAN,'redeal':'known','redeals':1,'gumbel':0,'sims':None,
            'scorer':dict(policy,kind='cardnet'), 'mulligan_scorer':dict(delegate),
            'value_scorer':dict(delegate,extra_hidden_information=False,graph_sha256=baseline['graph_sha256'])}


def fixture(seat=0):
    base,candidate=identity('G8'),identity('candidate')
    task={'pair':7,'start':0,'game':14,'seed':7,'opening':'mulligan','decks':[['OWN'],['OTHER']],
          'deck_kinds':['fixedA','fixedB'],'deal':{'ink_pairs':['Emerald/Steel','Amber/Ruby']},
          'setup':{'decks_top_first':[['D1'],['D2']],'hands':[['H1'],['H2']],'starting':0,'rng_seed':99}}
    spec={'default_net':'/G8.json','routes':{'Emerald/Steel':'/candidate.json'}}
    run={'engine':{'commit':'router'},'settings':{'same':True},'sides':{'a':side(base,base),'b':side(base,base)}}
    pair=task['deal']['ink_pairs'][seat];p=candidate if seat==0 else base
    row={'format':'lorcana-rust-eval/1','game':28+seat,'task_game':14,'pair':7,'start':0,'seed':7,'a_seat':seat,
         'engine':copy.deepcopy(run['engine']),'settings':copy.deepcopy(run['settings']),
         'sides':{'a':side(p,base),'b':side(base,base)},'forbid':None,'verified':True,
         'pilot_seeds':G.S.pilot_seeds(7),'seats':['a','b'] if seat==0 else ['b','a'],
         'decks':copy.deepcopy(task['decks']),'deck_kinds':task['deck_kinds'].copy(),
         'setup':dict(copy.deepcopy(task['setup']),kind='dealt',opening='mulligan'),
         'opening':'mulligan','starting_player':0,'moves':[1,2,3],'plies':3,
         'status':'completed','outcome':'win','winner':0,'winner_side':'a' if seat==0 else 'b',
         'a_policy_route':{'selector':'own_initial_deck_ink_union_only','own_ink_pair':pair,'own_ink_mask':G.ink_mask(pair),
              'route':'explicit' if seat==0 else 'default','actor_net':p['net_file'],'actor_bin_sha256':p['bin_sha256'],
              'actor_header_sha256':p['net_sha256'],'extra_opponent_or_hidden_information':False}}
    return task,run,row,spec,{'Emerald/Steel':candidate},base


class RoutingValidation(unittest.TestCase):
    def check(self,f):
        task,run,row,spec,policies,base=f
        return G.validate_game(row,task,run,spec,policies,base)

    def test_own_actor_changes_when_a_changes_physical_seat(self):
        self.assertEqual(self.check(fixture(0)),((7,0,0),1.))
        self.assertEqual(self.check(fixture(1)),((7,0,1),0.))
        # A run-level G8 default must not reject a correctly routed game actor.
        t,r,g,s,p,b=fixture(0)
        self.assertNotEqual(g['sides']['a'],r['sides']['a'])
        self.check((t,r,g,s,p,b))

    def test_opponent_pair_does_not_select_candidate(self):
        f=fixture(1);f[2]['sides']['a']=side(f[4]['Emerald/Steel'],f[5])
        with self.assertRaisesRegex(ValueError,'policy identity differs'):
            self.check(f)

    def test_actor_hash_and_own_mask_are_both_required(self):
        for field,value in [('actor_bin_sha256','other'),('own_ink_mask',G.ink_mask('Amber/Ruby')),
                            ('extra_opponent_or_hidden_information',True)]:
            f=fixture();f[2]['a_policy_route'][field]=value
            with self.assertRaises(ValueError):self.check(f)

    def test_frozen_critic_and_opener_rejected_if_changed(self):
        for label in ('value_scorer','mulligan_scorer'):
            f=fixture();f[2]['sides']['a'][label]['bin_sha256']='candidateweights'
            with self.assertRaisesRegex(ValueError,'G8 delegate differs'):self.check(f)

    def test_setup_and_replay_are_required(self):
        for change in (lambda r:r['setup'].update(rng_seed=100),lambda r:r.update(plies=99),
                       lambda r:r.update(verified=False),lambda r:r.update(winner_side='b')):
            f=fixture();change(f[2])
            with self.assertRaises(ValueError):self.check(f)

    def test_parity_checks_moves_even_when_outcome_does_not_change(self):
        t,r,row,s,p,b=fixture();cells={(7,0,0):(1.,row)};old=copy.deepcopy(row)
        self.assertTrue(G.compare_parity(cells,{(7,0,0):old})['valid'])
        old['moves']=[3,2,1]
        with self.assertRaisesRegex(ValueError,'replay/cell parity failed'):
            G.compare_parity(cells,{(7,0,0):old})
        with self.assertRaisesRegex(ValueError,'parity cells differ'):G.compare_parity(cells,{})

    def test_noncanonical_or_single_color_routes_rejected(self):
        for pair in ('Steel/Emerald','Emerald','Emerald/Emerald','Blue/Steel'):
            with self.assertRaises(ValueError):G.ink_mask(pair)

    def test_all_and_only_fixed_eligible_routes(self):
        pairs=[a+'/'+b for i,a in enumerate(G.COLORS) for b in G.COLORS[i+1:] if a+'/'+b not in G.WITHHELD]
        groups={pair:{'pilot_effect':0.} for pair in pairs};cells=[]
        target='Emerald/Steel'
        for pair in pairs:
            for i in range(336):cells.append({'ink_pair':pair,'pilot_effect':1. if pair==target and i<16 else 0.})
        groups[target]['pilot_effect']=16/336
        analysis={'valid':True,'expected_games_each':4032,'by_candidate_own_ink_pair':groups,'matched_cells':cells}
        spec={'format':'lorcana-own-ink-policy-routes/1','default_net':'/G8.json','routes':{target:'/candidate.json'},
              'has_candidate':True,'three_final_pairs_use_baseline':sorted(G.WITHHELD)}
        self.assertEqual(G.validate_route_selection(spec,analysis,Path('/G8.json'),Path('/candidate.json')),spec['routes'])
        for bad in ({},{target:'/candidate.json','Amber/Ruby':'/candidate.json'}):
            wrong=copy.deepcopy(spec);wrong['routes']=bad
            with self.assertRaisesRegex(ValueError,'ALL and ONLY'):G.validate_route_selection(wrong,analysis,Path('/G8.json'),Path('/candidate.json'))

    def test_paired_gate_floor_and_lower_bound_both_required(self):
        cells={(pair,start,seat):(float(pair%2==0),{}) for pair in range(1008) for start in (0,1) for seat in (0,1)}
        result=G.score_cells(cells)
        self.assertEqual(result['games'],4032);self.assertEqual(result['clusters'],1008)
        self.assertFalse(result['qualifies_for_confirmation'])
        cells={(pair,start,seat):(1.,{}) for pair in range(1008) for start in (0,1) for seat in (0,1)}
        self.assertTrue(G.score_cells(cells)['qualifies_for_confirmation'])


if __name__=='__main__':unittest.main()
