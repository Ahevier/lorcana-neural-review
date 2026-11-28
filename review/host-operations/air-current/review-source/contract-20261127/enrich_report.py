#!/usr/bin/env python3
"""Publish a derived dashboard report from frozen analysis and short-fit outputs.

No model execution, scoring, selection, promotion or frozen-artifact changes.
Only analysis/chain-summary.json and analysis/REPORT.md are published.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path


ARTIFACTS = {
    'base': 'outputs/report-complete-002/summary.json',
    'microfit': 'outputs/microfit-001/fit/result.json',
    'gradient': 'outputs/followups-build-001/gradient/result.json',
    'correction': 'outputs/correction-fit-001/result.json',
}


def derive(run):
    run = Path(run).resolve()
    inputs = {}
    provenance = {}
    for name, relative in ARTIFACTS.items():
        path = run / relative
        raw = path.read_bytes()
        inputs[name] = json.loads(raw)
        provenance[name] = {'path': relative, 'sha256': hashlib.sha256(raw).hexdigest()}
    base, micro, gradient, correction = (inputs[k] for k in ARTIFACTS)
    if base.get('format') != 'lorcana-learning-chain-report/1':
        raise ValueError('Unexpected base report format')
    for name, value, format_name in [
        ('microfit', micro, 'lorcana-fixed-training-microfit/1'),
        ('gradient', gradient, 'lorcana-training-gradient-audit/1'),
        ('correction', correction, 'lorcana-conservative-correction-fit/1'),
    ]:
        if value.get('format') != format_name or value.get('complete') is not True:
            raise ValueError(name + ' is not a complete expected-format artifact')
    adapter_path = run / 'jobs/summarizer_v2.py'
    adapter_sha = hashlib.sha256(adapter_path.read_bytes()).hexdigest()
    if adapter_sha != base['script_sha256']:
        raise ValueError('Pinned v2 dashboard adapter does not match completed report provenance')
    spec = importlib.util.spec_from_file_location('pinned_chain_dashboard_v2', adapter_path)
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    result = adapter.dashboard(copy.deepcopy(base))
    result['source_report_summary'] = {
        key: value.get('summary') for key, value in result['links'].items()
    }
    result['source_provenance'] = copy.deepcopy(base['source_provenance'])
    result['input_sha256'] = copy.deepcopy(base['input_sha256'])
    result['serialization_provenance'] = copy.deepcopy(base['serialization_provenance'])
    prior_sha = base['source_provenance']['candidate']['bin_sha256']
    repair_sha = correction['output_bin_sha256']
    result['summary'] = (
        'The case comparisons below concern the PRIOR rejected full-actor candidate '
        f'({prior_sha[:12]}), not the newly fitted correction candidate ({repair_sha[:12]}). '
        'The short correction fit completed; its training metrics and fresh G8 gate are reported separately. '
        'Published G8, deck mutation OFF and no automatic long run remain unchanged.'
    )
    result['new_training_completed'] = True
    result['new_training_scope'] = 'Short correction fit only; no promotion or generalization claim'
    result['evaluation_only'] = False
    link = result.setdefault('links', {}).setdefault('exact_network_fit', {})
    original = [m for m in link.get('metrics', []) if m.get('source') != 'training_diagnostic_overlay']
    endpoints = sorted(micro['endpoints'], key=lambda item: item['step'])
    start, end = endpoints[0]['metrics'], endpoints[-1]['metrics']
    group = 'state_trunk_uh_w1_b1_w2_b2_l2'
    gradients = gradient['individual_records']

    def metric(label, value, unit, scope):
        return {'label': label, 'value': value, 'unit': unit,
                'scope': scope, 'source': 'training_diagnostic_overlay'}

    cohort = f"{start['decisions']} selected original training records; no generalization or gameplay claim"
    rows = [
        metric('32-position microfit: initial agreement', start['tie_fair_agreement'], 'probability', cohort),
        metric('32-position microfit: final agreement', end['tie_fair_agreement'], 'probability', cohort),
        metric('32-position microfit: initial excess CE', start['kl_excess_ce'], 'CE', cohort),
        metric('32-position microfit: final excess CE', end['kl_excess_ce'], 'CE', cohort),
        metric('Positions with nonzero state gradient', sum(v['groups'][group] > 0 for v in gradients),
               'decisions', f"Of {len(gradients)} audited training positions; does not establish good optimization"),
        metric('Targeted repair: correction fit', correction['end']['correction']['row_max_agreement'],
               'probability', f"{correction['recipe']['correction_records']:,} original training corrections; not gameplay success"),
        metric('Targeted repair: retained G8 raw agreement', correction['end']['rehearsal']['row_max_agreement'],
               'probability', f"{correction['recipe']['rehearsal_records']:,} other training records; was 100% before fitting"),
    ]
    link['metrics'] = original + rows
    link['summary'] = (
        'The original update fits the full teacher distribution better but agrees with its top choices less often. '
        'A separate 32-position training-only fit succeeds and state gradients are nonzero in all 32. '
        'The targeted repair learns many selected corrections while changing other G8 choices; fresh games decide its strength.'
    )
    limits = link.setdefault('limitations', [])
    note = 'Microfit and targeted-repair metrics describe training records, not new gameplay strength or held-out transfer.'
    if note not in limits:
        limits.append(note)
    result['training_diagnostic_overlay'] = {
        'format': 'lorcana-training-diagnostic-overlay/1',
        'inputs': provenance,
        'source_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'model_or_game_execution': False,
        'original_report_modified': False,
        'promotion_or_deployment_changed': False,
        'case_candidate_bin_sha256': prior_sha,
        'short_fit_candidate_bin_sha256': repair_sha,
        'pinned_dashboard_adapter_sha256': adapter_sha,
    }
    score_path = run / 'outputs/correction-gate-check-001/score.json'
    gate = {'status': 'pending', 'candidate_bin_sha256': repair_sha,
            'scope': 'Fresh 4,032-game G8 comparison for the NEW short-fit candidate; distinct from prior case interventions',
            'promotion': False}
    if score_path.exists():
        raw = score_path.read_bytes()
        score = json.loads(raw)
        gate['source_sha256'] = hashlib.sha256(raw).hexdigest()
        gate['source'] = str(score_path.relative_to(run))
        valid = score.get('valid') is True and score.get('games') == 4032 and score.get('candidate_sha256') == repair_sha
        gate['status'] = 'complete' if valid else 'incomplete_or_invalid'
        gate['metrics'] = {k: score.get(k) for k in ['games', 'score', 'lower', 'upper', 'promotion_lower', 'qualifies_for_confirmation']}
        if valid:
            deployed = result['links']['deployed_search']
            deployed['metrics'] += [
                metric('NEW repair: fresh G8 score', score['score'], 'probability', gate['scope']),
                metric('NEW repair: fresh G8 games', score['games'], 'games', gate['scope']),
                metric('NEW repair: score interval lower', score['lower'], 'probability', gate['scope']),
                metric('NEW repair: score interval upper', score['upper'], 'probability', gate['scope']),
            ]
            deployed['summary'] += (
                f" Separately, the NEW short-fit candidate scored {100 * score['score']:.2f}% in {score['games']:,} fresh games against G8. "
                + ('It qualifies for a separate confirmation, not promotion.' if score.get('qualifies_for_confirmation') is True
                   else 'It did not qualify for confirmation; G8 remains accepted.')
            )
    result['short_fit_gate'] = gate
    return result


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp-' + str(os.getpid()))
    try:
        temp.write_text(content)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def report_text(run, result):
    report = (run / 'DIAGNOSIS.md').read_text()
    gate = result['short_fit_gate']
    text = ['','## Latest fresh-game check for the new correction candidate','',
            'This update is separate from the prior full-actor case comparisons above. It does not change their candidate provenance or outcomes.','']
    if gate['status'] == 'complete':
        score = gate['metrics']
        text += [f"The new short-fit candidate scored **{100 * score['score']:.2f}% over {score['games']:,} fresh games against G8**, with interval **{100 * score['lower']:.2f}–{100 * score['upper']:.2f}%**.", '',
                 'It qualifies for a separate confirmation; this is not a promotion.' if score.get('qualifies_for_confirmation') is True
                 else 'It did not qualify for confirmation. G8 remains accepted.', '']
    elif gate['status'] == 'pending':
        text += ['No completed fresh-game score has been published yet. The short fit has completed; gameplay improvement remains unestablished.','']
    else:
        text += ['A score artifact exists but did not pass the complete-game/candidate-identity checks. No strength claim is made.','']
    text += ['Deck search, mutation, automatic promotion and automatic long training remain off.','']
    return report + '\n'.join(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', '--run-dir', dest='run_dir', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    out = (args.out or run / 'analysis/chain-summary.json').resolve()
    if out in {(run / p).resolve() for p in ARTIFACTS.values()}:
        parser.error('Output must be separate from every input artifact')
    result = derive(run)
    atomic(out, json.dumps(result, indent=2, sort_keys=True) + '\n')
    atomic(run / 'analysis/REPORT.md', report_text(run, result))
    print('Published derived dashboard JSON and diagnosis report; frozen outputs unchanged')


if __name__ == '__main__':
    main()
