#!/usr/bin/env python3
"""Bounded, evaluation-only own-initial-ink routed policy gate; never publishes.

Prepared independently of the route results. Root alone selects/enqueues routes.
Run-level A is the G8 default; each game's A policy is validated separately.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import copy
import importlib.util
import json
import math
import os
from pathlib import Path
import signal
import statistics
import subprocess
import time

L = Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R = L / 'planner/runs/air-learning-chain-20261127'
OLD = L / 'planner/runs/meta-learning-repair-20261127'
AC = L / 'planner/runs/meta-actor-critic-20261127'
WITHHELD = {'Amber/Sapphire', 'Amethyst/Emerald', 'Ruby/Steel'}
COLORS = ('Amber', 'Amethyst', 'Emerald', 'Ruby', 'Sapphire', 'Steel')
PHASES = {'gate': (96_610_000_000, 'air-chain:route-gate'),
          'confirmation': (96_620_000_000, 'air-chain:route-confirmation')}
MAX_SECONDS = 1720


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    out = importlib.util.module_from_spec(spec); spec.loader.exec_module(out)
    return out


# Only generic side/task/seed primitives are shared. The universal per-game
# identity validator is deliberately not used on routed records.
S = module('route_identity_primitives', R / 'jobs/paired_pilot_effect_v2.py')
BASE = module('route_paired_cluster_scoring', OLD / 'code/run.py')
BASE.PROMOTION_Z = statistics.NormalDist().inv_cdf(.95)
require, load, sha, rows = S.require, S.load, S.digest, S.jsonl


def atomic(path, value):
    path = Path(path); temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n'); temp.replace(path)


def model_files(path):
    path = Path(path).resolve(); header = load(path); name = header.get('bin')
    require(isinstance(name, str) and Path(name).name == name, 'unsafe model sidecar')
    binary = path.with_name(name)
    require(header.get('bin_sha256') == sha(binary), 'model weights differ from header')
    return [path, binary]


def ink_mask(pair):
    parts = pair.split('/')
    require(len(parts) == 2 and len(set(parts)) == 2 and all(x in COLORS for x in parts)
            and parts == sorted(parts, key=COLORS.index), 'noncanonical own ink pair')
    return sum(1 << COLORS.index(x) for x in parts)


def validate_route_selection(spec, analysis, baseline_path, candidate_path):
    """Recompute ALL/ONLY the predeclared selection; never choose from fresh games."""
    require(spec.get('format') == 'lorcana-own-ink-policy-routes/1', 'route format')
    require(spec.get('default_net') == str(Path(baseline_path).resolve()), 'default must be G8')
    require(analysis.get('valid') is True and analysis.get('expected_games_each') == 4032,
            'incomplete matched-control route evidence')
    groups = analysis.get('by_candidate_own_ink_pair', {})
    require(len(groups) == 12 and not set(groups) & WITHHELD, 'wrong selection family')
    expected = {}
    for pair, metric in groups.items():
        ink_mask(pair)
        cells = [c for c in analysis['matched_cells'] if c['ink_pair'] == pair]
        require(len(cells) == 336, 'missing matched own-color cells')
        changed = sum(c['pilot_effect'] != 0 for c in cells)
        effect = statistics.mean(c['pilot_effect'] for c in cells)
        require(abs(effect - metric['pilot_effect']) < 1e-12, 'effect summary/cells mismatch')
        if effect >= .02 - 1e-12 and changed >= 16:
            expected[pair] = str(Path(candidate_path).resolve())
    require(spec.get('routes') == expected and spec.get('has_candidate') is bool(expected),
            'routes are not ALL and ONLY the fixed selection rule')
    require(bool(expected), 'no qualifying route: no candidate games permitted')
    require(spec.get('three_final_pairs_use_baseline') == sorted(WITHHELD), 'withheld pairs must use G8')
    return expected


def validate_settings(run, task_path, n, binary, baseline):
    require(run.get('format') == 'lorcana-rust-eval-run/1' and run.get('eval_only') is True,
            'not a native eval run')
    require(run.get('tasks_sha256') == sha(task_path) and run.get('games') == n
            and run.get('verify') is True, 'tasks/count/verification differ')
    require(run.get('tasks_with_forbid') == 0 and run.get('identical_search_settings') is True,
            'forbidden actions or asymmetric settings')
    require(run.get('pilot_seeds') == S.SEED_RULE, 'pilot seed rule differs')
    require(Path(run.get('command', [''])[0]).resolve() == Path(binary).resolve(), 'wrong runtime binary')
    az = run.get('settings', {}).get('az', {})
    require(all(az.get(k) == v for k, v in {'sims':64, 'cpuct':.75, 'fpu':S.NATIVE_FPU,
            'noise':False, 'move':'most visited'}.items()), 'search settings differ')
    # Match the completed G8 control exactly. Knowledge-safe redeal is the
    # per-side `known` mode; this separate legacy switch was false in control.
    require(az.get('keep_looked_at') is False, 'legacy looked-at switch differs from G8 control')
    require(az.get('immediate_win_guard') == {'enabled':True, 'version':'certified-winning-turn/2',
            'max_nodes':1024, 'max_depth':32}, 'winning-turn guard differs')
    require(run['settings'].get('max_plies') == 3000, 'ply limit differs')
    for side in ('a', 'b'):
        S.validate_side(run.get('sides', {}).get(side, {}), baseline, baseline, 'run default ' + side)


def validate_route_header(run, spec, route_path, policies, baseline):
    meta = run.get('a_policy_routes', {})
    require(meta.get('format') == 'lorcana-own-ink-policy-routes/1'
            and meta.get('file_sha256') == sha(route_path)
            and meta.get('raw_specification') == spec, 'runtime route specification differs')
    require(meta.get('selection_inputs') == ['own_initial_deck_ink_union']
            and meta.get('extra_opponent_or_hidden_information') is False,
            'route selector uses undeclared information')
    require(meta.get('default_net') == spec['default_net'], 'runtime default route differs')
    S.validate_side(meta.get('default', {}), baseline, baseline, 'route default')
    require(set(meta.get('routes', {})) == set(spec['routes']), 'runtime route keys differ')
    for pair in spec['routes']:
        S.validate_side(meta['routes'][pair], policies[pair], baseline, 'route ' + pair)


def validate_game(row, task, run, spec, policies, baseline):
    seat = row.get('a_seat')
    require(type(seat) is int and seat in (0, 1), 'bad actor seat')
    pair = task['deal']['ink_pairs'][seat]  # own initial deck, never opponent
    policy = policies.get(pair, baseline)
    S.validate_side(row.get('sides', {}).get('a', {}), policy, baseline, 'game own-route A')
    S.validate_side(row.get('sides', {}).get('b', {}), baseline, baseline, 'game B')
    route = row.get('a_policy_route', {})
    require(route.get('selector') == 'own_initial_deck_ink_union_only'
            and route.get('own_ink_pair') == pair and route.get('own_ink_mask') == ink_mask(pair),
            'route did not use A own initial deck pair')
    require(route.get('route') == ('explicit' if pair in spec['routes'] else 'default')
            and route.get('actor_net') == policy['net_file']
            and route.get('actor_bin_sha256') == policy['bin_sha256']
            and route.get('actor_header_sha256') == policy['net_sha256']
            and route.get('extra_opponent_or_hidden_information') is False,
            'selected actor route/hash differs')
    require(row.get('format') == 'lorcana-rust-eval/1', 'game format')
    require(all(row.get(k) == task[k] for k in ('pair', 'start', 'seed'))
            and row.get('task_game') == task['game']
            and row.get('game') == task['game'] * 2 + seat, 'game/task cell differs')
    require(row.get('engine') == run.get('engine') and row.get('settings') == run.get('settings'),
            'per-game runtime differs')
    require(row.get('forbid') is None and row.get('verified') is True, 'modified or unverified game')
    require(row.get('pilot_seeds') == S.pilot_seeds(task['seed']), 'game pilot seeds differ')
    require(row.get('seats') == (['a','b'] if seat == 0 else ['b','a']), 'seat-role mapping differs')
    require(row.get('decks') == task['decks'] and row.get('deck_kinds') == task['deck_kinds'], 'fixed deck changed')
    setup = task['setup']; rs = row.get('setup', {}); opening = task.get('opening', 'keep')
    require(row.get('opening') == opening and row.get('starting_player') == setup['starting']
            and rs.get('kind') == 'dealt' and rs.get('opening') == opening, 'opening/start differs')
    require(all(rs.get(k) == setup[k] for k in ('decks_top_first','hands','starting'))
            and rs.get('rng_seed') == setup.get('rng_seed', task['seed']), 'exact initial deal differs')
    require(isinstance(row.get('moves'), list) and all(type(m) is int and 0 <= m <= 65535 for m in row['moves'])
            and row.get('plies') == len(row['moves']), 'missing/invalid replay moves')
    if row.get('status') == 'draw':
        require(row.get('outcome') == 'draw' and row.get('winner') is None and row.get('winner_side') is None, 'draw mismatch')
        score = .5
    else:
        require(row.get('status') == 'completed' and row.get('outcome') == 'win'
                and row.get('winner') in (0,1), 'unfinished/error game')
        require(row.get('winner_side') == ('a' if row['winner'] == seat else 'b'), 'winner role mismatch')
        score = float(row['winner_side'] == 'a')
    return (task['pair'], task['start'], seat), score


def read_routed(folder, task_path, binary, spec, route_path, policies, baseline, expected_games):
    task_rows = rows(task_path)
    tasks, _ = S.validate_tasks(task_rows, expected_games, require_twelve=expected_games == 4032)
    run = load(folder/'run.json'); validate_settings(run, task_path, expected_games, binary, baseline)
    validate_route_header(run, spec, route_path, policies, baseline)
    require((folder/'EVAL_ONLY').is_file(), 'EVAL_ONLY marker missing')
    cells, ids = {}, set()
    for p in sorted(folder.glob('eval-*.jsonl')):
        for row in rows(p):
            require(row.get('task_game') in tasks, 'unknown task result')
            key, score = validate_game(row, tasks[row['task_game']], run, spec, policies, baseline)
            require(key not in cells and row['game'] not in ids, 'duplicate result cell')
            cells[key] = (score, row); ids.add(row['game'])
    expected = {(t['pair'],t['start'],s) for t in tasks.values() for s in (0,1)}
    require(set(cells) == expected and len(cells) == expected_games, 'missing/extra result cells')
    summary = load(folder/'summary.json'); wins = Counter(row['winner_side'] for _, row in cells.values())
    require(summary.get('games') == expected_games and summary.get('errors') == 0 and summary.get('unfinished') == 0,
            'invalid native completion counts')
    require(summary.get('verify') == {'checked':expected_games,'failed':[]}, 'replay verification incomplete')
    require(summary.get('wins') == {'a':wins['a'],'b':wins['b']} and summary.get('draws') == wins[None], 'summary/game outcomes differ')
    require(summary.get('engine') == run.get('engine'), 'summary engine differs')
    return cells, run


PARITY_FIELDS = ('game','task_game','pair','start','seed','a_seat','seats','pilot_seeds',
                'decks','deck_ids','deck_kinds','setup','opening','starting_player','settings','forbid',
                'status','outcome','winner','winner_side','moves','plies','turns','rounds','peak_slots','verified')


def compare_parity(routed_cells, control_rows):
    """Exact replay/cell parity, ignoring timing, display names and build commit labels."""
    require(set(routed_cells) == set(control_rows), 'parity cells differ')
    for key, (_, row) in routed_cells.items():
        old = control_rows[key]
        require(all(row.get(k) == old.get(k) for k in PARITY_FIELDS), 'empty-route replay/cell parity failed')
    return {'valid':True, 'games':len(routed_cells), 'exact_fields':list(PARITY_FIELDS),
            'moves_compared':sum(len(row['moves']) for _,row in routed_cells.values()),
            'build_metadata_note':'Each run validates its own engine identity; commit labels and wall times may differ between old and routed executables.'}


def score_cells(cells):
    records = [{'pair':k[0],'score':v[0]} for k,v in cells.items()]
    score = BASE.cluster_stats(records)
    score.update(valid=len(cells)==4032 and score['clusters']==1008 and score['cluster_sizes']==[4],
                 qualifies_for_confirmation=False, one_sided_alpha=.05, paired_deal_cells=4)
    score['qualifies_for_confirmation'] = bool(score['valid'] and score['score'] >= .51 and score['promotion_lower'] > .5)
    return score


class Job:
    def __init__(self, evidence, seconds):
        self.evidence=evidence; self.deadline=time.monotonic()+seconds; self.child=None; self.awake=None; self.stopped=False
        for s in (signal.SIGTERM,signal.SIGINT): signal.signal(s,lambda *_:setattr(self,'stopped',True))
    def check(self):
        require(not self.stopped and not (R/'STOP').exists() and not (self.evidence/'STOP').exists(), 'stop requested')
        require(time.monotonic()<self.deadline, 'hard job deadline reached')
        power=subprocess.run(['/usr/bin/pmset','-g','batt'],capture_output=True,text=True,timeout=5)
        require(power.returncode==0 and 'AC Power' in power.stdout, 'AC power required')
    def run(self, cmd, label):
        self.check(); env=os.environ.copy(); env['CARDNET_RESIDUAL']='on'
        atomic(self.evidence/(label+'-command.json'),{'argv':list(map(str,cmd)),'deadline_monotonic':self.deadline})
        with (self.evidence/(label+'.log')).open('wb') as f:
            self.child=subprocess.Popen(list(map(str,cmd)),stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,
                                        env=env,start_new_session=True)
            while self.child.poll() is None:
                self.check(); time.sleep(min(2,max(.01,self.deadline-time.monotonic())))
            require(self.child.returncode==0, label+' native process failed')
        self.child=None; self.check()
    def close(self):
        if self.child is not None and self.child.poll() is None:
            try: os.killpg(self.child.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            try: self.child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try: os.killpg(self.child.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                self.child.wait(timeout=5)
        if self.awake is not None:
            self.awake.terminate(); self.awake.wait(timeout=5)


def command(binary, task_path, out, route_path, init, encoder):
    return [binary,'--tasks',task_path,'--out',out,'--workers','4','--encoder',encoder,
            '--a','az','--a-net',init,'--a-encoder',encoder,'--a-redeal','known','--a-policy-routes',route_path,
            '--a-value-net',init,'--a-mulligan','value','--a-mulligan-net',init,'--name-a','own-ink-conditional',
            '--b','az','--b-net',init,'--b-encoder',encoder,'--b-redeal','known','--b-value-net',init,
            '--b-mulligan','value','--b-mulligan-net',init,'--name-b','protected-G8',
            '--az-sims','64','--az-cpuct','.75','--az-fpu','.2','--max-plies','3000',
            '--winning-turn-nodes','1024','--winning-turn-depth','32']


def entries(paths):
    return {str(p.resolve()):sha(p) for p in sorted(set(map(Path,paths)))}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--phase',choices=PHASES,required=True); p.add_argument('--routes',type=Path,required=True)
    p.add_argument('--max-seconds',type=int,default=MAX_SECONDS)
    args=p.parse_args(); require(0<args.max_seconds<=MAX_SECONDS,'hard duration cap is 1720 seconds')
    evidence=R/'outputs'/('route-'+args.phase+'-check-001'); evidence.mkdir(parents=True,exist_ok=False)
    job=Job(evidence,args.max_seconds)
    try:
        job.check(); init=OLD/'assets/g8/net-008.json'; encoder=OLD/'assets/encoder.json'
        candidate=R/'outputs/correction-fit-001/net.json'; binary=R/'bin/eval_games_inkroute-v1'
        route_path=args.routes.resolve(); spec=load(route_path); analysis_path=Path(spec['analysis_file'])
        require(sha(analysis_path)==spec['analysis_sha256'],'matched selection evidence changed')
        analysis=load(analysis_path); validate_route_selection(spec,analysis,init,candidate)
        fit_result=R/'outputs/correction-fit-001/result.json'; fit=load(fit_result)
        require(fit.get('complete') is True and fit.get('frozen_value_head_unchanged') is True and not fit.get('promotion'), 'candidate fit is not frozen/rejected')
        require(sha(candidate)==fit['output_sha256'] and sha(candidate.with_suffix('.bin'))==fit['output_bin_sha256'], 'candidate changed since original fit')
        baseline=S.model_identity(init,encoder); policies={pair:S.model_identity(Path(net),encoder) for pair,net in spec['routes'].items()}
        require(spec['baseline_header_sha256']==baseline['net_sha256'] and spec['baseline_bin_sha256']==baseline['bin_sha256'], 'route G8 hashes differ')
        require(spec['candidate_header_sha256']==sha(candidate) and spec['candidate_bin_sha256']==sha(candidate.with_suffix('.bin')), 'route correction hashes differ')
        phase_dir=R/('route-'+args.phase); task_path=phase_dir/'tasks.jsonl'; manifest=load(phase_dir/'manifest.json')
        seed,sample=PHASES[args.phase]
        require(manifest.get('sha256')==sha(task_path) and manifest.get('seed_range')==[seed,seed+1007]
                and manifest.get('sample_seed')==sample and manifest.get('evaluation_games')==4032
                and manifest.get('deck_mutations') is False,'fresh routing task manifest differs')
        require(len(BASE.assert_fixed_tasks(OLD,task_path,'promotion_gate'))==2016,'wrong gate task count')
        tr=rows(task_path); S.validate_tasks(tr)
        require({t['pair'] for t in tr}==set(range(seed,seed+1008)),'fresh route seed block differs')
        own_counts=Counter(pair for t in tr for pair in t['deal']['ink_pairs'])
        require(len(own_counts)==12 and set(own_counts.values())=={336},'all twelve own pairs must receive equal games')
        original_tasks=R/'gate/tasks.jsonl'; control=R/'outputs/matched-g8-control-001'
        original_job=R/'service/queue/done/008-fresh-G8-gate.json'
        require(sha(original_tasks)==load(original_job)['immutable_inputs'][str(original_tasks)],'original parity task hash changed')
        control_run=load(control/'run.json')
        validate_settings(control_run,original_tasks,4032,AC/'bin/eval_games',baseline)
        original_by_game,_=S.validate_tasks(rows(original_tasks))
        # The universal identity validator is appropriate ONLY for this old,
        # non-routed G8-vs-G8 control, never for the routed candidate records.
        complete_control=S.read_eval(control,original_by_game,control_run)
        paths=[Path(__file__),R/'jobs/test_run_route_gate.py',R/'jobs/make_routes.py',R/'jobs/paired_pilot_effect_v2.py',
               R/'ROUTING_SELECTION.md',OLD/'code/run.py',OLD/'data/bank-train.json',route_path,analysis_path,fit_result,
               task_path,phase_dir/'manifest.json',original_tasks,original_job,binary,AC/'bin/eval_games',
               control/'run.json',control/'summary.json',encoder,encoder.with_suffix('.bin'),
               L/'worktrees/air-learning-chain-20261127/crates/planner/src/bin/eval_games_inkroute.rs']
        paths+=model_files(init)+model_files(candidate)+sorted(control.glob('eval-*.jsonl'))
        old_gate=None
        if args.phase=='confirmation':
            prior=R/'outputs/route-gate-check-001/score.json'; old_gate=load(prior)
            require(old_gate.get('qualifies_for_confirmation') is True,'gate did not qualify: confirmation forbidden')
            require(old_gate.get('routes_sha256')==sha(route_path) and old_gate.get('runtime_binary_sha256')==sha(binary)
                    and old_gate.get('baseline')==baseline and old_gate.get('policies')==policies,'route/models/router changed after gate')
            paths += [prior,R/'outputs/route-gate-check-001/parity.json',R/'outputs/route-gate-check-001/input-manifest.json']
        frozen=entries(paths)
        atomic(evidence/'input-manifest.json',{'format':'lorcana-own-route-gate-inputs/1','files':frozen,
                'phase':args.phase,'max_seconds':args.max_seconds,'promotion':False,'deck_mutations':False,
                'no_automatic_long_run':True,'candidate_program':'own initial ink routing only'})
        job.awake=subprocess.Popen(['/usr/bin/caffeinate','-dimsu','-w',str(os.getpid())],stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if args.phase=='gate':
            parity_tasks=evidence/'parity-tasks.jsonl'; first=rows(original_tasks)[:12]
            require(len(first)==12,'first twelve original parity task rows missing')
            parity_tasks.write_text(''.join(json.dumps(t,separators=(',',':'))+'\n' for t in first))
            require(len(BASE.assert_fixed_tasks(OLD,parity_tasks,'promotion_gate'))==12,'parity subset lacks both starts')
            empty=evidence/'empty-routes.json'; empty_spec={'format':'lorcana-own-ink-policy-routes/1','default_net':str(init.resolve()),'routes':{}}
            empty.write_text(json.dumps(empty_spec,indent=2)+'\n')
            atomic(evidence/'parity-input-manifest.json',{'files':entries([parity_tasks,empty])})
            parity_out=evidence/'parity-native'
            job.run(command(binary,parity_tasks,parity_out,empty,init,encoder),'parity')
            cells,_=read_routed(parity_out,parity_tasks,binary,empty_spec,empty,{},baseline,24)
            previous={key:complete_control[key][1] for key in cells if key in complete_control}
            proof=compare_parity(cells,previous); proof.update(original_control=str(control),
                    router_binary_sha256=sha(binary),source_tasks_sha256=sha(original_tasks),parity_tasks_sha256=sha(parity_tasks))
            atomic(evidence/'parity.json',proof)
        else:
            require(load(R/'outputs/route-gate-check-001/parity.json').get('valid') is True,'missing valid parity proof')
        require(entries(paths)==frozen,'frozen inputs changed before route games')
        out=R/'outputs'/('route-'+args.phase+'-001')
        job.run(command(binary,task_path,out,route_path,init,encoder),'route-'+args.phase)
        require(entries(paths)==frozen,'frozen routing inputs changed during games')
        cells,run=read_routed(out,task_path,binary,spec,route_path,policies,baseline,4032)
        result=score_cells(cells); result.update(format='lorcana-own-ink-conditional-gate/1',phase=args.phase,
                routes_sha256=sha(route_path),runtime_binary_sha256=sha(binary),baseline=baseline,policies=policies,
                input_manifest_sha256=sha(evidence/'input-manifest.json'),scoring_source_sha256=sha(OLD/'code/run.py'),
                promotion=False,automatic_long_run=False,publication=False,deck_mutations=False,
                interpretation='Conditional player only; not universal neural improvement, independent training-seed replication, or unseen-pair transfer. No pooling to rescue a failed block.')
        atomic(evidence/'score.json',result)
        print(json.dumps({k:result[k] for k in ('phase','score','promotion_lower','games','valid','qualifies_for_confirmation')}),flush=True)
    except BaseException as exc:
        atomic(evidence/'FAILED.json',{'complete':False,'reason':str(exc),'promotion':False,'publication':False})
        raise
    finally:job.close()


if __name__=='__main__':main()
