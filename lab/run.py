#!/usr/bin/env python3
"""Entry points for ontology compilation, planning, self-play, and evaluation."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import lab
from engine import Engine
from rules_catalog import compile_catalog, load_catalog, save_catalog
from search import evolve, plan, run_match


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('compile')
    p.add_argument('--format', choices=['Core', 'Infinity'], default='Core')
    p.add_argument('--as-of', default='2026-11-14')
    for name in ['plan', 'train', 'benchmark']:
        p = sub.add_parser(name)
        p.add_argument('--catalog', type=Path, default=lab.ROOT / 'output/core/executable-graph.jsonld')
        p.add_argument('--output', type=Path)
        if name == 'plan':
            p.add_argument('--scenario', required=True, type=Path)
            p.add_argument('--depth', type=int, default=8)
            p.add_argument('--width', type=int, default=80)
            p.add_argument('--objective', choices=['draw', 'lore'], default='draw')
        elif name == 'train':
            p.add_argument('--seed', type=int, default=20261114)
            p.add_argument('--population', type=int, default=16)
            p.add_argument('--generations', type=int, default=4)
            p.add_argument('--games-per-pair', type=int, default=1)
        else:
            p.add_argument('--run', type=Path, default=lab.ROOT / 'output/core/search-run.json')
            p.add_argument('--references', type=Path, default=lab.ROOT / 'evaluation/current-core.json')
            p.add_argument('--protocol', type=Path, default=lab.ROOT / 'evaluation/protocol.json')
    args = parser.parse_args()
    if args.command == 'compile':
        catalog = compile_catalog(args.format, args.as_of)
        path = save_catalog(catalog)
        print(json.dumps({'graph': str(path), **catalog['counts'], 'catalog_sha256': catalog['catalog_sha256']}, indent=2))
        return
    catalog = load_catalog(args.catalog)
    engine = Engine(catalog)
    folder = args.catalog.parent
    if args.command == 'plan':
        fixture = json.loads(args.scenario.read_text())
        state = engine.scenario(**fixture)
        result = plan(engine, state, args.depth, args.width, args.objective)
        # Independently replay selected actions through legality checks.
        for action in result['actions']:
            state = engine.step(state, action)
        result['replay_sha256'] = engine.replay_digest(state)
        output = args.output or folder / 'plan.json'
        write(output, result)
        print(json.dumps(result, indent=2))
    elif args.command == 'train':
        result = evolve(engine, args.seed, args.population, args.generations, args.games_per_pair)
        output = args.output or folder / 'search-run.json'
        write(output, result)
        best = [cid for cid, n in result['decks'][0]['cards'].items() for _ in range(n)]
        opponent = [cid for cid, n in result['decks'][-1]['cards'].items() for _ in range(n)]
        replay = run_match(engine, [best, opponent], args.seed + 8000000, keep_trace=True)
        write(output.with_name(output.stem + '-replay.json'), replay)
        deck_text = '\n'.join(f"{n} {engine.cards[cid]['label']}" for cid, n in sorted(Counter(best).items())) + '\n'
        output.with_name(output.stem + '-best-deck.txt').write_text(deck_text)
        print(json.dumps({k: v for k, v in result.items() if k not in {'decks'}}, indent=2))
        print('Saved', output)
    else:
        # Imported only on the evaluation route. Training never opens these files.
        from benchmark import evaluate
        run = json.loads(args.run.read_text())
        refs = json.loads(args.references.read_text())
        protocol = json.loads(args.protocol.read_text())
        result = evaluate(engine, run, refs, protocol)
        output = args.output or folder / 'benchmark-report.json'
        write(output, result)
        print(json.dumps({k: v for k, v in result.items() if k != 'references'}, indent=2))
        print('Saved', output)


if __name__ == '__main__':
    main()
