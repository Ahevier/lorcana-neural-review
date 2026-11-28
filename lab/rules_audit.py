"""Coverage accounting and randomized transition checks, without meta inputs."""
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import random

import lab
from engine import Engine
from rules_catalog import load_catalog
from search import random_deck,implementation_hashes


RULE_REFERENCES={
    'state_checks':['1.8.1','1.8.3','1.8.4'],
    'end_turn':['3.4.1','3.4.2'],
    'resolution':['6.1.4','6.1.5','6.2.4','6.7.2','6.7.4','6.7.5'],
    'locations':['3.2.2.2','4.6.6','4.7'],
    'under_cards':['5.1.1.5','5.1.1.7','8.4.2','8.4.3'],
    'shift':['8.10.1','8.10.2','8.10.4','8.10.5','8.10.6','8.10.7','8.10.8.3','8.10.8.4'],
    'support':['8.13.1'],
    'continuous':['6.4.2','6.6'],
    'ink_drops':['1.13.1.2','4.3.2.4'],
}


def _operator_nodes(value):
    """Inspect every typed child program, including type-indexed modal branches."""
    if isinstance(value,dict):
        if 'op' in value:
            yield value
        for child in value.values():
            yield from _operator_nodes(child)
    elif isinstance(value,list):
        for child in value:
            yield from _operator_nodes(child)


def coverage_report(catalog):
    blockers_path=lab.ROOT/'data/semantics-blockers.json'
    blockers=json.loads(blockers_path.read_text())
    unresolved={row['id'] for row in blockers['records'] if row['status']=='needs_ruling'}
    excluded={card['id'] for card in catalog['excluded']}
    if unresolved!=excluded:
        raise AssertionError('The rules blocker manifest does not match the excluded Core pool.')
    groups=defaultdict(list)
    for card in catalog['excluded']:
        for reason in card['reasons']:
            groups[reason].append(card['id'])
    return {
        'status':'COMPLETE_RECOGNITION' if not excluded else 'INCOMPLETE',
        'full_core_coverage':not excluded,
        'catalog_sha256':catalog['catalog_sha256'],
        'rules_sha256':catalog['rules_sha256'],
        'counts':catalog['counts'],
        'official_card_identity':catalog.get('official_card_identity'),
        'official_rulings':catalog.get('official_rulings',[]),
        'legality_conflicts':catalog['legality_conflicts'],
        'resolved_legality_conflicts':catalog.get('resolved_legality_conflicts',{}),
        'recognition_is_not_certification':True,
        'independent_rules_review':False,
        'rules_blockers':{'path':'data/semantics-blockers.json',
                          'sha256':hashlib.sha256(blockers_path.read_bytes()).hexdigest(),
                          'review_path':blockers['review_document'],
                          'review_sha256':hashlib.sha256((lab.ROOT/blockers['review_document']).read_bytes()).hexdigest(),
                          'unresolved_card_count':len(unresolved)},
        'rule_references':RULE_REFERENCES,
        'unsupported_patterns':[{'source_text':text,'affected_card_count':len(set(ids)),
                                 'card_ids':sorted(set(ids))}
                                for text,ids in sorted(groups.items(),key=lambda row:(-len(set(row[1])),row[0]))],
        'unsupported_cards':catalog['excluded'],
        'implemented_operators':sorted({o['op'] for c in catalog['definitions'].values() for o in _operator_nodes(c)}),
        'implemented_static_rules':sorted({r['static'] for c in catalog['definitions'].values() for r in c.get('statics',[])})}


def transition_checks(catalog,seeds=48,action_limit=500):
    implementation_before=implementation_hashes()
    engine=Engine(catalog)
    before=json.dumps(catalog,sort_keys=True)
    colors=sorted({color for c in engine.cards.values() for color in c['colors']})
    touched=set()
    outcomes=Counter()
    transitions=0
    for seed in range(seeds):
        rng=random.Random(seed+170001)
        pair=rng.sample(colors,2)
        decks=[random_deck(engine.cards,pair,rng) for _ in (0,1)]
        state=engine.new_game(decks,seed=seed)
        for _ in range(action_limit):
            if state.winner is not None:
                break
            action=rng.choice(engine.legal_actions(state))
            touched.add(action['kind'])
            state=engine.step(state,action)
            transitions+=1
        outcomes['terminal' if state.winner is not None else 'budget_exhausted']+=1
        # Replay the entire choice trace from the same seed and decks.
        replay=engine.new_game(decks,seed=seed)
        for record in state.trace[1:]:
            replay=engine.step(replay,record['action'])
        if replay.key()!=state.key():
            raise AssertionError('Deterministic replay diverged.')
    if json.dumps(catalog,sort_keys=True)!=before:
        raise AssertionError('Execution mutated the ontology catalog.')
    implementation_after=implementation_hashes()
    if implementation_after!=implementation_before:
        raise AssertionError('Implementation changed during the audit; rerun from a stable source snapshot.')
    return {'status':'PASS','meaning':'Transition invariants and deterministic replay, not a rules oracle.',
            'seeds':seeds,'action_limit_per_game':action_limit,'transitions':transitions,
            'outcomes':dict(outcomes),'action_kinds_exercised':sorted(touched),
            'implementation_sha256':implementation_after,
            'catalog_sha256':catalog['catalog_sha256']}


if __name__=='__main__':
    folder=lab.ROOT/'output/core'
    catalog=load_catalog(folder/'executable-graph.jsonld')
    report=coverage_report(catalog)
    (folder/'rules-coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    checks=transition_checks(catalog)
    (folder/'transition-checks.json').write_text(json.dumps(checks,indent=2)+'\n')
    print(json.dumps({'coverage':report['counts'],'checks':checks},indent=2))
