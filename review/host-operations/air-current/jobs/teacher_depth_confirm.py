#!/usr/bin/env python3
"""Independent fixed-size confirmation of the proposed teacher; never pool the earlier diagnostic."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

L = Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R = L / 'planner/runs/air-learning-chain-20261127'
OLD = L / 'planner/runs/meta-learning-repair-20261127'
AC = L / 'planner/runs/meta-actor-critic-20261127'


def module(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    evidence = R / 'outputs/teacher-depth-confirmation-check-001'
    evidence.mkdir(parents=True, exist_ok=False)
    out = R / 'outputs/teacher-depth-confirmation-001'
    tasks = R / 'teacher-depth-confirmation/tasks.jsonl'
    g8 = OLD / 'assets/g8/net-008.json'
    encoder = OLD / 'assets/encoder.json'
    binary = AC / 'bin/eval_games'
    score_module = module('depth_probe_score', OLD / 'code/run.py')
    rows = score_module.assert_fixed_tasks(OLD, tasks, 'teacher_diagnostic')
    assert len(rows) == 576
    cmd = [str(binary), '--tasks', str(tasks), '--out', str(out), '--workers', '4',
           '--encoder', str(encoder), '--a', 'az', '--a-net', str(g8),
           '--a-encoder', str(encoder), '--a-redeal', 'known', '--a-value-net', str(g8),
           '--a-mulligan', 'value', '--a-mulligan-net', str(g8), '--a-sims', '1024',
           '--name-a', 'frozen-G8-teacher1024', '--b', 'az', '--b-net', str(g8),
           '--b-encoder', str(encoder), '--b-redeal', 'known', '--b-value-net', str(g8),
           '--b-mulligan', 'value', '--b-mulligan-net', str(g8), '--b-sims', '64',
           '--name-b', 'protected-G8-student64', '--az-sims', '64', '--az-cpuct', '.75',
           '--az-fpu', '.2', '--max-plies', '3000', '--winning-turn-nodes', '1024',
           '--winning-turn-depth', '32']
    manifest = {'purpose': 'Teacher diagnostic, never a model promotion or training set',
                'argv': cmd, 'inputs': {str(p): sha(p) for p in
                    [tasks, g8, g8.with_suffix('.bin'), encoder, encoder.with_suffix('.bin'),
                     binary, OLD/'code/run.py', Path(__file__), R/'TEACHER_CONFIRMATION.md', R/'ONPOLICY_REPAIR.md']},
                'games': 1152, 'deal_clusters': 288, 'promotion': False,
                'automatic_long_run': False, 'deck_mutations': False}
    (evidence/'command.json').write_text(json.dumps(manifest, indent=2))
    print(json.dumps({'event': 'teacher_depth_started', 'games': 1152}), flush=True)
    with (evidence/'native.log').open('wb') as f:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=f,
                       stderr=subprocess.STDOUT, timeout=1720, check=True)
    run = json.loads((out/'run.json').read_text())
    assert run['tasks_sha256'] == sha(tasks) and run['games'] == 1152 and run['verify']
    assert run['settings']['az']['sims'] == 64
    assert run['settings']['az']['cpuct'] == .75
    assert run['settings']['az']['fpu'] == 0.20000000298023224
    assert run['settings']['az']['noise'] is False
    assert run['settings']['az']['immediate_win_guard'] == {
        'enabled': True, 'version': 'certified-winning-turn/2',
        'max_nodes': 1024, 'max_depth': 32}
    for side, sims in [('a', 1024), ('b', 64)]:
        s = run['sides'][side]
        assert s['sims'] == sims and s['kind'] == 'az' and s['redeal'] == 'known'
        assert s['redeals'] == 1 and s['gumbel'] == 0 and s['mulligan'] == 'value:4,4,32'
        for scorer in ['scorer', 'value_scorer', 'mulligan_scorer']:
            assert s[scorer]['net_sha256'] == sha(g8)
            assert s[scorer]['bin_sha256'] == sha(g8.with_suffix('.bin'))
            assert s[scorer]['encoder_sha256'] == sha(encoder)
    for file in out.glob('eval-*.jsonl'):
        for line in file.open():
            if line.strip():
                game = json.loads(line)
                assert game['sides'] == run['sides'] and game['settings'] == run['settings']
    result = score_module.score_eval(out, tasks)
    assert result['valid'] and result['games'] == 1152
    result.update(format='lorcana-G8-depth-teacher-confirmation/1', promotion=False,
                  automatic_long_run=False, task_sha256=sha(tasks),
                  qualifies_for_collection=result['score'] >= .52 and result['lower'] > .5,
                  previous_diagnostic_games=384, previous_diagnostic_not_pooled=True,
                  interpretation='Independent 1152-game confirmation of the same frozen teacher, never pooled with the earlier 384 games. Not a student learning result; uncertainty and all cells retained.')
    (out/'EVAL_ONLY').write_text('Teacher diagnostic only; never train on these deals or outcomes.\n')
    (evidence/'score.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({k: result[k] for k in ['valid', 'games', 'score', 'lower', 'upper', 'qualifies_for_collection']}), flush=True)


if __name__ == '__main__':
    main()
