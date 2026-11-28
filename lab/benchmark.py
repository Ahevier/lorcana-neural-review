"""Evaluation-only reference inspection and gated meta-deck recovery benchmark."""
from collections import Counter
import hashlib
import json
import random

import lab
from search import run_match, implementation_hashes
from official_identity import reference_aliases


def overlap(left, right):
    a, b = Counter(left), Counter(right)
    return sum((a & b).values()) / max(sum(a.values()), sum(b.values()), 1)


def inspect_references(catalog, references):
    raw = json.loads((lab.ROOT / 'data/allCards.json').read_text())
    all_names = {identifier for c in raw['cards'] for identifier in (c['fullName'],'card:'+str(c['id']),str(c['id']))}
    # Use the compiler's complete eligibility manifest, including evidenced
    # corrections, while retaining exclusions for every unsupported legal card.
    names=reference_aliases(catalog)
    supported = catalog['definitions']
    reasons = {c['id']: c['reasons'] for c in catalog['excluded']}
    reports = []
    for ref in references['decks']:
        unknown = sorted(set(ref['cards']) - all_names)
        ineligible = sorted((set(ref['cards']) & all_names) - names.keys())
        unsupported = {name: reasons.get(names.get(name), ['not_in_eligible_snapshot'])
                       for name in ref['cards'] if names.get(name) not in supported}
        count = sum(ref['cards'].values())
        supported_copies = sum(n for name, n in ref['cards'].items() if names.get(name) in supported)
        combined=Counter()
        count_errors={name for name,n in ref['cards'].items() if type(n) is not int or not 1<=n<=4}
        for name,n in ref['cards'].items():
            if names.get(name) is not None and type(n) is int:
                combined[names[name]]+=n
        count_errors.update(supported[cid]['label'] if cid in supported else cid for cid,n in combined.items() if n>4)
        reports.append({'id': ref['id'], 'archetype': ref['archetype'], 'source': ref['source'],
                        'total_copies': count, 'supported_copies': supported_copies,
                        'coverage': supported_copies / max(count, 1), 'unknown_names': unknown,
                        'ineligible_or_unresolved_names': ineligible,
                        'unsupported': unsupported,
                        'count_errors': sorted(count_errors)})
    return reports


def evaluate(engine, run, references, protocol, verification=None):
    verification = verification or {}
    reports = inspect_references(engine.catalog, references)
    blockers = []
    readiness = protocol['readiness']
    eligible = engine.catalog['counts']['eligible_cards']
    coverage = len(engine.cards) / max(eligible, 1)
    if coverage < readiness['required_core_card_coverage']:
        blockers.append(f'Core effect coverage {len(engine.cards)}/{eligible}; full eligible pool required.')
    if engine.catalog.get('legality_conflicts'):
        blockers.append('Contradictory source legality flags require resolution.')
    if any(r['coverage'] < readiness['required_reference_card_coverage'] or r['unknown_names'] or r['count_errors'] or r['total_copies'] < 60 for r in reports):
        blockers.append('Reference decks have unsupported, unresolved, or invalid cards.')
    if len(reports) < readiness['minimum_reference_decks']:
        blockers.append('Reference deck sample too small.')
    if len({r['event'] for r in references['decks']}) < readiness['minimum_reference_events']:
        blockers.append('Reference set needs more independent events.')
    if len({r['archetype'] for r in references['decks']}) < readiness['minimum_reference_archetypes']:
        blockers.append('Reference set needs more archetypes.')
    if not verification.get('independent_rules_review'):
        blockers.append('Independent rules review is not recorded.')
    if not verification.get('multiple_policy_validation'):
        blockers.append('Validation against multiple playing policies is not recorded.')
    if run['catalog_sha256'] != engine.catalog['catalog_sha256']:
        blockers.append('Training catalog differs from evaluation catalog.')
    if run.get('implementation_sha256') != implementation_hashes():
        blockers.append('Training implementation differs from evaluation implementation.')
    perf_seeds = range(protocol['performance']['seed_base'], protocol['performance']['seed_base'] + protocol['performance']['paired_shuffle_seeds_per_opponent'])
    training_seeds = {run['seed'] + g * 100000 + i * 100 + trial
                      for g in range(run['generations']) for i in range(run['population'])
                      for trial in range(run['games_per_pair_per_starting_seat'])}
    if any(seed in perf_seeds for seed in training_seeds):
        blockers.append('Training and evaluation shuffle seeds overlap.')
    if references['format'] != engine.catalog['format'] or references['as_of'] != engine.catalog['as_of']:
        blockers.append('Reference format/date does not match frozen catalog.')
    expected_hash = run.get('run_sha256')
    actual_hash = hashlib.sha256(json.dumps({k: v for k, v in run.items() if k != 'run_sha256'}, sort_keys=True).encode()).hexdigest()
    if expected_hash != actual_hash:
        blockers.append('Training run checksum mismatch.')
    if run.get('input_sources') != ['executable-graph.jsonld']:
        blockers.append('Unexpected discovery input sources.')
    if not run.get('decks'):
        blockers.append('No generated decks available.')
    report = {'status': 'NOT_READY' if blockers else 'READY', 'meta_discovery_passed': False,
              'blockers': blockers, 'core_coverage': coverage, 'references': reports,
              'protocol_sha256': hashlib.sha256(json.dumps(protocol, sort_keys=True).encode()).hexdigest(),
              'run_sha256': expected_hash, 'catalog_sha256': engine.catalog['catalog_sha256']}
    if blockers:
        return report
    names = reference_aliases(engine.catalog)
    refs = [[names[name] for name, n in ref['cards'].items() for _ in range(n)] for ref in references['decks']]
    generated = [[cid for cid, n in d['cards'].items() for _ in range(n)] for d in run['decks'][:protocol['structure']['candidate_limit_frozen_before_evaluation']]]
    if any(engine.validate_deck(deck) for deck in generated + refs):
        report.update(status='NOT_READY', blockers=['Invalid constructed deck in evaluation.'])
        return report
    recovery = [{'archetype': ref['archetype'], 'best_copy_overlap': max(overlap(d, ref_deck) for d in generated)}
                for ref, ref_deck in zip(references['decks'], refs)]
    structure = protocol['structure']
    recovered = {r['archetype'] for r in recovery if r['best_copy_overlap'] >= structure['minimum_copy_overlap']}
    perf = protocol['performance']
    # One seed block contains every opponent and both starting seats. No pseudo-
    # replication of those correlated games in the uncertainty estimate.
    block_scores, unresolved = [], 0
    for trial in range(perf['paired_shuffle_seeds_per_opponent']):
        seed = perf['seed_base'] + trial
        wins = 0.
        for opponent in refs:
            for start in (0, 1):
                result = run_match(engine, [generated[0], opponent], seed, start)
                if not result['resolved']:
                    unresolved += 1
                wins += result['winner'] == 0
        block_scores.append(wins / (2 * len(refs)))
    rng = random.Random(perf['bootstrap_seed'])
    samples = sorted(sum(rng.choices(block_scores, k=len(block_scores))) / len(block_scores)
                     for _ in range(perf['bootstrap_replicates']))
    lower = samples[int(.025 * len(samples))]
    total = len(block_scores) * 2 * len(refs)
    passed = (len(recovered) >= structure['minimum_distinct_reference_archetypes_recovered']
              and lower >= perf['minimum_paired_bootstrap_95_percent_lower_bound']
              and unresolved / total <= perf['maximum_unresolved_fraction'])
    report.update(status='PASS' if passed else 'FAIL', meta_discovery_passed=passed,
                  recovery=recovery, distinct_archetypes_recovered=len(recovered),
                  match_games=total, score=sum(block_scores) / len(block_scores),
                  bootstrap_95_percent_lower_bound=lower, unresolved_games=unresolved)
    return report
