#!/usr/bin/env python3
"""Finish the existing gate after fixing its metadata-file lookup only.

The frozen controller, plan, selected model, fitting records and game records
remain untouched. --verify-only opens no outcome summaries and writes nothing.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('frozen_actor_critic_controller', HERE / 'run.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


def load(path):
    return json.loads(Path(path).read_text())


def verify():
    """Verify pinned inputs, original selection and actual runtime metadata."""
    plan = load(HERE / 'PLAN.json')
    state = load(HERE / 'status.json')
    if state.get('stage') != 'error' or 'Runtime search/guard differs' not in str(state.get('error')):
        raise RuntimeError('This finish repair applies only to the recorded metadata-file checker failure')
    manifest_path = HERE / 'input-manifest.json'
    manifest = load(manifest_path)
    if state.get('input_manifest_sha256') != M.BASE.digest(manifest_path):
        raise RuntimeError('Original input-manifest fingerprint differs')
    for entry in manifest.get('files', []):
        path = Path(entry['file'])
        if not path.is_file() or path.stat().st_size != entry['bytes'] or M.BASE.digest(path) != entry['sha256']:
            raise RuntimeError('A frozen input changed: ' + str(path))
    if not manifest.get('files'):
        raise RuntimeError('Frozen input manifest is empty')
    M.BASE.verify_inputs(M.ORIGINAL)
    launch = load(HERE / 'launch.json')
    if launch.get('plan_sha256') != M.BASE.digest(HERE / 'PLAN.json'):
        raise RuntimeError('Original plan fingerprint differs')
    selection = load(HERE / 'selection.json')
    selected = selection.get('selected')
    if selection.get('used_match_results') is not False or not isinstance(selected, dict):
        raise RuntimeError('Original training-side selection is unavailable')
    fits = selection.get('fits', [])
    # Verify the already published choice; do not substitute another candidate.
    if M.choose_fit(fits) != selected:
        raise RuntimeError('Original selected fit is inconsistent with its unchanged criterion')
    checkpoint = Path(selected['checkpoint'])
    if not checkpoint.resolve().is_relative_to((HERE / 'fits').resolve()):
        raise RuntimeError('Selected actor leaves this run')
    for row in fits:
        stats = load(Path(row['stats']))
        if M.validate_fit(stats) != row['validation']:
            raise RuntimeError('Original fitting validation differs')
        if stats.get('init') != plan['initial_checkpoint'] or stats.get('training', {}).get('lr') != row['lr']:
            raise RuntimeError('Original fit initialization or learning rate differs')
        M.PREVIOUS.model_paths(Path(row['checkpoint']))
    init = Path(plan['initial_checkpoint'])
    encoder = M.ORIGINAL / 'assets/encoder.json'
    runtime_path = HERE / 'eval/gate/run.json'
    runtime = load(runtime_path)
    M.validate_runtime_provenance(runtime, init, encoder, checkpoint)
    if runtime.get('tasks_sha256') != M.BASE.digest(HERE / 'gate/tasks.jsonl'):
        raise RuntimeError('Native gate task fingerprint differs')
    if runtime.get('games') != 4032:
        raise RuntimeError('Native gate did not declare exactly 4,032 games')
    for side, path in [('a', checkpoint), ('b', init)]:
        identity = runtime.get('sides', {}).get(side, {}).get('scorer', {})
        if identity.get('net_file') != str(path) or identity.get('net_sha256') != M.BASE.digest(path):
            raise RuntimeError('Native actor header identity differs on side ' + side)
    return {'plan': plan, 'state': state, 'selection': selection, 'selected': selected,
            'checkpoint': checkpoint, 'init': init, 'runtime': runtime,
            'fingerprints': {str(p.relative_to(HERE)): M.BASE.digest(p) for p in
                [HERE / 'PLAN.json', HERE / 'run.py', HERE / 'input-manifest.json', HERE / 'selection.json', runtime_path]}}


def finish(verified):
    """Score the same completed records and apply the original promotion rule."""
    gate = HERE / 'eval/gate'
    summary = load(gate / 'summary.json')
    if summary.get('run') != 'run.json' or summary.get('engine') != verified['runtime'].get('engine'):
        raise RuntimeError('Outcome summary does not identify the verified native runtime')
    M.BASE.PROMOTION_Z = M.Z_ONE_SIDED
    score = M.BASE.score_eval(gate, HERE / 'gate/tasks.jsonl')
    if score.get('valid') is not True or score.get('games') != 4032:
        raise RuntimeError('Existing gate outcomes are invalid or incomplete; retain G8')
    passed = M.promoted(score)
    score.update(promotion_z=M.Z_ONE_SIDED, promotion_alpha_one_sided=.05,
                 minimum_point_score=.52, frozen_opening_checkpoint=str(verified['init']),
                 external_critic_checkpoint=str(verified['init']), winning_turn_guard=True,
                 runtime_validation_source='run.json', reporting_repair=True)
    archive = HERE / 'attempts/result-checker'
    archive.mkdir(parents=True, exist_ok=True)
    original = archive / 'status-before.json'
    if original.exists():
        if load(original) != verified['state']:
            raise RuntimeError('An unrelated checker archive already exists')
    else:
        with original.open('x') as stream:
            json.dump(verified['state'], stream, indent=2); stream.write('\n')
    result = {'format': 'lorcana-meta-actor-critic-result/1', 'status': 'complete', 'score': score,
              'promotion': passed, 'selected_fit': verified['selected'], 'fits': verified['selection']['fits'],
              'checkpoint': str(verified['checkpoint']),
              'best': str(verified['checkpoint'] if passed else verified['init']),
              'teacher_condition': verified['state'].get('teacher_condition', {}).get('result'),
              'external_critic_checkpoint': str(verified['init']), 'actor_value_used': False,
              'winning_turn_guard': True, 'deck_mutations': False, 'new_selfplay_games': 0,
              'website_deployment': False, 'automatic_long_run': False, 'next_run': None,
              'reporting_repair': True, 'previous_error': verified['state'].get('error')}
    provenance = {'format': 'lorcana-actor-result-checker-finish/1', 'at': M.BASE.stamp(),
                  'reason': 'Frozen call site read summary.json; settings and identities belong to native run.json.',
                  'frozen_controller_unchanged': True, 'selection_unchanged': True,
                  'promotion_criteria_unchanged': True, 'new_fits': 0, 'new_games': 0, 'game_reruns': 0,
                  'new_model_selection': False,
                  'finish_script_sha256': M.BASE.digest(Path(__file__).resolve()),
                  'verified_frozen_files': verified['fingerprints'],
                  'source_summary_sha256': M.BASE.digest(gate / 'summary.json'),
                  'source_records': [{'file': str(p.relative_to(HERE)), 'sha256': M.BASE.digest(p)}
                                     for p in sorted(gate.glob('eval-*.jsonl'))],
                  'archived_error_status': str(original.relative_to(HERE)),
                  'selected_actor_sha256': M.BASE.digest(verified['checkpoint']),
                  'selected_actor_bin_sha256': M.BASE.digest(M.PREVIOUS.model_paths(verified['checkpoint'])[1])}
    M.BASE.atomic(gate / 'score.json', score)
    M.BASE.atomic(HERE / 'result.json', result)
    M.BASE.atomic(HERE / 'best.json', {'path': result['best'], 'published': False, 'promotion': passed})
    M.BASE.atomic(HERE / 'finish-provenance.json', provenance)
    state = dict(verified['state'])
    state.pop('error', None)
    state.update(stage='complete', evaluation=score, promotion=passed, best=result['best'],
                 reporting_repair=True, previous_error=verified['state'].get('error'), child_pid=None,
                 finished_at=M.BASE.stamp(), updated_at=M.BASE.stamp())
    M.BASE.atomic(HERE / 'status.json', state)
    return {'verified': True, 'promotion': passed, 'score': score['score'], 'games': score['games'],
            'new_games': 0, 'new_fits': 0, 'reporting_repair': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    checked = verify()
    if args.verify_only:
        print(json.dumps({'verified': True, 'runtime_metadata': 'eval/gate/run.json', 'selection_unchanged': True,
                          'outcome_summaries_opened': False, 'writes': 0, 'new_games': 0, 'new_fits': 0}))
    else:
        print(json.dumps(finish(checked)))


if __name__ == '__main__':
    main()
