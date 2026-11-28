#!/usr/bin/env python3
"""Frozen metadata and composition validation for expert-data learners; no execution."""
from collections import Counter, defaultdict
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import statistics
import sys
import unittest

L = Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R = L / 'planner/runs/argon-expert-selfplay-20261128'
R1 = L / 'planner/runs/argon-repair-20261128'
C = L / 'planner/runs/air-learning-chain-20261127'
OLD = L / 'planner/runs/meta-learning-repair-20261127'
BIN = R1 / 'bin/eval_games'
G8 = OLD / 'assets/g8/net-008.json'
ENC = OLD / 'assets/encoder.json'
RUNTIME_SHA = 'b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af'
G8_SHA = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
sys.path.insert(0, str(C / 'jobs'))
from lifecycle import LifecycleJob


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


S = module('full_policy_eval_records', C / 'jobs/paired_pilot_effect_v2.py')
P = module('full_policy_fixed_tasks', R1 / 'jobs/prepare_fixed_tasks.py')
require, load, sha, rows = S.require, S.load, S.digest, S.jsonl


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    temporary.replace(path)



PARENT = R1 / 'assets/v6-init/net.json'
ORIGINAL_V6 = R1 / 'assets/v6-init/net.json'
CRITIC_MODE = 'candidate:self'


def validate_composed_side(side, actor, critic, opener, label):
    require(side.get('kind') == 'az' and side.get('mulligan') == S.NATIVE_VALUE_MULLIGAN
            and side.get('redeal') == 'known' and side.get('redeals') == 1
            and side.get('gumbel') == 0 and side.get('sims') is None,
            label + ': pilot/opening/redeal/search override differs')
    scorer = side.get('scorer', {})
    require(scorer.get('kind') == 'cardnet', label + ': actor is not CardNet')
    for key in ('net_file','net_sha256','bin_sha256','encoder_file','encoder_sha256','graph_sha256','config'):
        require(scorer.get(key) == actor[key], label + ': actor identity differs: ' + key)
    for name, expected in (('value_scorer',critic),('mulligan_scorer',opener)):
        delegate = side.get(name, {})
        require(delegate.get('kind') == 'cardnet', label + ': delegate is not CardNet')
        for key in ('net_file','net_sha256','bin_sha256','encoder_sha256'):
            require(delegate.get(key) == expected[key], label + ': delegate identity differs: ' + name + '/' + key)
    require(side['value_scorer'].get('extra_hidden_information') is False
            and side['value_scorer'].get('graph_sha256') == critic['graph_sha256'],
            label + ': critic visibility/graph differs')


def validate_composed_run(run, task_sha, games, candidate, baseline, binary, engine):
    require(run.get('format') == 'lorcana-rust-eval-run/1' and run.get('eval_only') is True
            and run.get('tasks_sha256') == task_sha and run.get('games') == games
            and run.get('verify') is True, 'native task/count/verification differs')
    require(run.get('tasks_with_forbid') == 0 and run.get('identical_search_settings') is True
            and run.get('pilot_seeds') == S.SEED_RULE, 'modified action set/search/RNG differs')
    require(Path(run.get('command',[''])[0]).resolve() == Path(binary).resolve()
            and run.get('engine') == engine and run.get('workers') == 4,
            'frozen game runtime/engine/workers differ')
    az = run.get('settings', {}).get('az', {})
    require(all(az.get(k) == v for k,v in dict(sims=64,cpuct=.75,fpu=S.NATIVE_FPU,
            noise=False,move='most visited').items()), 'shared64 search settings differ')
    require(az.get('immediate_win_guard') == dict(enabled=True,version='certified-winning-turn/2',
            max_nodes=1024,max_depth=32) and run.get('settings',{}).get('max_plies') == 3000,
            'guard/ply settings differ')
    validate_composed_side(run.get('sides',{}).get('a',{}),candidate,candidate,baseline,'side A SELF')
    validate_composed_side(run.get('sides',{}).get('b',{}),baseline,baseline,baseline,'side B G8 SELF')

AUDIT_BIN = R / 'bin/chain_eval_knowledge'
PROBE_BIN = L / 'planner/runs/argon-value-head-20261128/bin/chain_value_head_probe'
