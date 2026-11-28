#!/usr/bin/env python3
"""Frozen metadata and validation imports for the head-only repair; no execution."""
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
R = L / 'planner/runs/argon-head-only-20261128'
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


