#!/usr/bin/env python3
"""Local, dependency-free Lorcana effect graph and conservative candidate finder."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SOURCE = 'https://lorcanajson.org/files/current/en/allCards.json'
RULES = 'https://files.disneylorcana.com/CRUpdate_EN_Oct-2026.pdf'
NS = 'https://example.org/lorcana-lab/'


def clean(text):
    return ' '.join(text.split())


def interpret(ability):
    """Match complete effect templates. Unrecognized text remains unmodeled.

    Patterns describe individual effects, never named card pairs. This intentionally
    misses many interactions rather than deleting unparsed conditions or costs.
    """
    t = clean(ability.get('effect', ''))
    result = {'status': 'unmodeled', 'triggers': [], 'operations': [],
              'conditions': [], 'restrictions': [], 'costs': ability.get('costs', [])}
    dual = r'When you play this character and when (?:he|she|they) leaves play, '
    single = r'When you play this character, '
    payoff = r'(you may draw a card|draw a card|gain 1 lore)\.'
    for prefix, triggers in [(dual, ['self_played', 'self_leaves_play']),
                             (single, ['self_played'])]:
        m = re.fullmatch(prefix + payoff, t)
        if m:
            result.update(status='template_matched', triggers=triggers,
                          operations=[{'kind': 'draw' if 'draw' in m[1] else 'gain_lore',
                                       'amount': 1, 'recipient': 'controller',
                                       'optional': m[1].startswith('you may')}])
            return result
    bounce = {
        'When you play this character, banish her or return another chosen character of yours to your hand.':
            ('self_played', [], ['choose return branch; otherwise source is banished']),
        'When you play this character, you may return another chosen character of yours to your hand to draw a card.':
            ('self_played', [{'kind': 'draw', 'amount': 1, 'recipient': 'controller'}], []),
        'When you play this character, you may return another chosen character of yours to your hand. If you do, gain 1 lore.':
            ('self_played', [{'kind': 'gain_lore', 'amount': 1, 'recipient': 'controller'}], []),
        'Whenever this character quests, you may return another chosen character of yours to your hand to gain 2 lore.':
            ('self_quests', [{'kind': 'gain_lore', 'amount': 2, 'recipient': 'controller'}],
             ['source must be dry, ready, and eligible to quest; questing exerts source']),
    }
    if t in bounce:
        trigger, reward, restrictions = bounce[t]
        result.update(status='template_matched', triggers=[trigger], restrictions=restrictions,
                      conditions=['another friendly character must be in play and selectable'],
                      operations=[{'kind': 'return_to_hand', 'from_zone': 'play', 'to_zone': 'hand',
                                   'target': 'another_friendly_character',
                                   'emits': ['target_leaves_play'], 'optional': True}] + reward)
        return result
    if t in {
        "When you play this character, ready chosen character. They can't quest for the rest of this turn.",
        "When you play this character, you may ready chosen character. They can't quest or challenge for the rest of this turn.",
        "When you play this character, you may ready chosen character. If you do, they can't quest for the rest of this turn.",
    }:
        restrictions = ['target_cannot_quest_this_turn']
        if 'or challenge' in t:
            restrictions.append('target_cannot_challenge_this_turn')
        result.update(status='template_matched', triggers=['self_played'],
                      operations=[{'kind': 'ready', 'target': 'chosen_character'}],
                      restrictions=restrictions)
        return result
    if ability.get('type') == 'activated' and t == 'Draw a card.' and ability.get('costs') == ['⟳']:
        result.update(status='template_matched', operations=[{'kind': 'draw', 'amount': 1,
                                                           'recipient': 'controller'}],
                      conditions=['source must be ready and dry to pay exert cost'])
        return result
    if t == 'Whenever this character quests, draw a card.':
        result.update(status='template_matched', triggers=['self_quests'],
                      operations=[{'kind': 'draw', 'amount': 1, 'recipient': 'controller'}])
        return result
    return result


def available(card, format_name, as_of):
    legal = card.get('allowedInFormats', {}).get(format_name, {})
    start = card.get('allowedInTournamentsFromDate')
    return bool(legal.get('allowed') and start and start <= as_of
                and not (legal.get('bannedSinceDate') and legal['bannedSinceDate'] <= as_of)
                and not (legal.get('allowedUntilDate') and legal['allowedUntilDate'] <= as_of)
                and not card.get('isExternalReveal')
                and card.get('color'))


def current_printing(prints):
    """The printing whose text and printed characteristics a card is played by. Rule 1.1.5: "Card
    text and rules may be updated. The most current updated information is the official version for
    gameplay." That is the card's most recently added printing: the highest id among its printings
    (data/allCards.json numbers printings in the order they were added). For three Core cards it is a
    promo carrying an older set code (Belle - Accomplished Mystic 2462, Dragon Fire 2459, Mickey Mouse -
    True Friend 3595), whose text says the same as the set printings'."""
    return max(prints, key=lambda p: p['id'])


def current_clarifications(prints):
    """The official clarifications a card is played with. Rule 1.1.4: "For the purposes of gameplay, the
    English cards, rules, rulings, and clarifications are the official versions." They are those of the
    card's newest printing that carries any: a later printing without clarifications (an Enchanted, Epic
    or promo variant, or a reprint) doesn't withdraw them."""
    clarified = [p for p in prints if p.get('clarifications')]
    return max(clarified, key=lambda p: p['id'])['clarifications'] if clarified else []


def normalize(raw, format_name, as_of):
    # Rules identity is full name (including character version), not art/printing ID.
    # Filter printings before deduplication: a reprint may restore format legality.
    groups = defaultdict(list)
    for card in raw['cards']:
        if available(card, format_name, as_of):
            groups[card['fullName']].append(card)
    cards = []
    for name, prints in sorted(groups.items()):
        # The card's identity (its id) is its first printing; what it does is its current printing (1.1.5).
        c = min(prints, key=lambda p: (bool(p.get('baseId')), p['id']))
        t = current_printing(prints)
        node = {'id': 'card:' + str(c['id']), 'name': name, 'card_type': t['type'],
                'colors': t.get('colors') or t['color'].split('-'), 'ink_cost': t['cost'],
                'inkable': t.get('inkwell', False), 'lore': t.get('lore'),
                'source_ids': sorted(p['id'] for p in prints), 'current_source_id': t['id'],
                'source_text': t['fullText'],
                'clarifications': current_clarifications(prints), 'errata': t.get('errata', []),
                'effects': []}
        entries = list(t.get('abilities', [])) + [
            {'type': 'action', 'effect': text, 'fullText': text} for text in t.get('effects', [])]
        for index, a in enumerate(entries):
            effect = {'id': f"effect:{c['id']}:{index}", 'label': a.get('name', a.get('keyword', 'Action effect')),
                      'ability_type': a['type'], 'source_text': a['fullText'], **interpret(a)}
            # Errata may supersede printed text; don't reason over it unattended.
            if node['errata']:
                effect['status'] = 'requires_errata_review'
            node['effects'].append(effect)
        cards.append(node)
    return cards


def candidate(a, b, ae, be, family, explanation, steps, requirements, delta):
    colors = sorted(set(a['colors'] + b['colors']))
    if len(colors) > 2:
        return None
    identity = '|'.join([ae['id'], be['id'], family])
    return {'id': hashlib.sha256(identity.encode()).hexdigest()[:12],
            'family': family, 'cards': [a['name'], b['name']], 'colors': colors,
            'effect_ids': [ae['id'], be['id']],
            'status': 'candidate_not_simulated', 'novelty': 'not_assessed',
            'explanation': explanation, 'steps': steps, 'requirements': requirements,
            'printed_ink_cost_sum': a['ink_cost'] + b['ink_cost'],
            'local_payoff': delta, 'evidence': [ae['source_text'], be['source_text']],
            'limitations': ['Not a complete deck or proof of repeatability.',
                            'No opponent responses or replacement effects simulated.',
                            'No consistency, win-rate, or novelty claim.']}


def discover(cards):
    effects = [(c, e) for c in cards for e in c['effects'] if e['status'] == 'template_matched']
    found = []
    for a, ae in effects:
        kinds = {op['kind'] for op in ae['operations']}
        for b, be in effects:
            if a['id'] == b['id'] or a['card_type'] != 'Character' or b['card_type'] != 'Character':
                continue
            triggers = set(be['triggers'])
            result = None
            target_is_payoff = all(o['kind'] in {'draw', 'gain_lore'} for o in be['operations'])
            if 'return_to_hand' in kinds and target_is_payoff and ('self_leaves_play' in triggers or 'self_played' in triggers):
                leave = 'self_leaves_play' in triggers
                timing = 'self_quests' in ae['triggers']
                steps = [f"Have {b['name']} in play.",
                         (f"Quest with {a['name']}." if timing else f"Play {a['name']}, paying its play cost."),
                         f"Choose to return {b['name']} to your hand."]
                if leave:
                    steps.append(f"Resolve {b['name']}'s leaves-play reward.")
                steps += [f"Pay {b['name']}'s play cost to replay it; resolve its on-play reward."]
                result = candidate(a, b, ae, be, 'bounce_and_replay',
                    'Returning a friendly character creates a leaves-play event and makes its on-play effect accessible again.',
                    steps,
                    [f"Target already in play; replay needs {b['ink_cost']} available ink before discounts.",
                     'Source and target share a controller; target is selectable.',
                     'One pass only: no automatic way to recover and replay the bounce source is assumed.'] + ae['restrictions'],
                    {'target_reward_occurrences': 2 if leave else 1,
                     'target_reward_each_time': be['operations'],
                     'source_reward_if_return_succeeds': [o for o in ae['operations'] if o['kind'] != 'return_to_hand']})
            if 'ready' in kinds and be['ability_type'] == 'activated' and be['costs'] == ['⟳']:
                result = candidate(a, b, ae, be, 'ready_and_reuse',
                    'The ready effect permits another exert activation; a quest prohibition does not prohibit this activation.',
                    [f"Have a dry {b['name']} ready in play.",
                     'Exert it and resolve its draw ability.',
                     f"Play {a['name']} and ready {b['name']}.",
                     'Exert the target again and resolve its draw ability.'],
                    ['Target must already be dry; readying does not remove drying restrictions.',
                     f"Pay {a['name']}'s play cost."] + ae['restrictions'],
                    {'extra_draws_from_ready': 1})
            if result:
                found.append(result)
    # This is a browsing order, not a competitive strength or novelty score.
    return sorted(found, key=lambda r: (-r['local_payoff'].get('target_reward_occurrences', 0),
                                        r['printed_ink_cost_sum'], r['cards'], r['id']))


def graph(cards, candidates):
    nodes = []
    for c in cards:
        cn = {'@id': c['id'], '@type': 'Card', 'label': c['name'],
              'inkCost': c['ink_cost'], 'color': c['colors'],
              'hasEffect': [{'@id': e['id']} for e in c['effects']]}
        nodes.append(cn)
        for e in c['effects']:
            en = {'@id': e['id'], '@type': 'Effect', 'label': e['label'],
                  'sourceText': e['source_text'], 'modelStatus': e['status'],
                  'trigger': [{'@id': 'event:' + t} for t in e['triggers']],
                  'hasOperation': [], 'requires': [], 'restricts': [], 'hasCost': []}
            for field, cls, relation in [('operations', 'Operation', 'hasOperation'),
                                         ('conditions', 'Condition', 'requires'),
                                         ('restrictions', 'Restriction', 'restricts'),
                                         ('costs', 'Cost', 'hasCost')]:
                for i, value in enumerate(e[field]):
                    identifier = f"{e['id']}:{field}:{i}"
                    en[relation].append({'@id': identifier})
                    child = {'@id': identifier, '@type': cls}
                    if isinstance(value, dict):
                        child.update({k: v for k, v in value.items() if k != 'emits'})
                        child['emits'] = [{'@id': 'event:' + event} for event in value.get('emits', [])]
                    else:
                        child['description'] = value
                    nodes.append(child)
            nodes.append(en)
    events = sorted({t for c in cards for e in c['effects'] for t in e['triggers']} |
                    {t for c in cards for e in c['effects'] for o in e['operations'] for t in o.get('emits', [])})
    nodes += [{'@id': 'event:' + e, '@type': 'Event', 'label': e} for e in events]
    nodes += [{'@id': 'candidate:' + c['id'], '@type': 'InteractionCandidate',
               'label': c['family'], 'connectsEffect': [{'@id': i} for i in c['effect_ids']],
               'modelStatus': c['status']} for c in candidates]
    return {'@context': {'@vocab': NS, 'card': NS+'card/', 'effect': NS+'effect/',
                         'event': NS+'event/', 'candidate': NS+'candidate/',
                         'label': 'http://www.w3.org/2000/01/rdf-schema#label'}, '@graph': nodes}


def build(args):
    path = ROOT / 'data/allCards.json'
    raw_bytes = path.read_bytes()
    raw = json.loads(raw_bytes)
    if not raw.get('metadata', {}).get('formatVersion', '').startswith('2.'):
        raise ValueError('Unsupported LorcanaJSON format: inspect schema before importing.')
    if args.as_of < raw['metadata']['generatedOn'][:10]:
        raise ValueError('This snapshot cannot establish historical legality before its generation date.')
    cards = normalize(raw, args.format, args.as_of)
    candidates = discover(cards)
    output = ROOT / 'output' / args.format.lower()
    output.mkdir(parents=True, exist_ok=True)
    provenance = {'source': SOURCE, 'rules_reference': RULES, 'snapshot': raw['metadata'],
                  'sha256': hashlib.sha256(raw_bytes).hexdigest(), 'format': args.format,
                  'as_of': args.as_of, 'legality_basis': 'LorcanaJSON snapshot; verify official documents for tournament use',
                  'legality_is_historical_reconstruction': False,
                  'raw_printings': len(raw['cards']), 'eligible_unique_cards': len(cards),
                  'effect_status_counts': dict(Counter(e['status'] for c in cards for e in c['effects'])),
                  'candidates': len(candidates), 'model_version': '0.1.0'}
    for filename, value in [('cards.json', cards), ('candidates.json', candidates),
                            ('graph.jsonld', graph(cards, candidates)), ('provenance.json', provenance)]:
        (output / filename).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(provenance, indent=2))


def search(args):
    folder = ROOT / 'output' / args.format.lower()
    candidates = json.loads((folder / 'candidates.json').read_text())
    matching = [c for c in candidates if args.query.lower() in ' '.join(c['cards']).lower()
                and (not args.family or c['family'] == args.family)]
    for c in matching[:args.limit]:
        print(f"\n{c['id']} | {' + '.join(c['cards'])} | {', '.join(c['colors'])}")
        print(c['explanation'])
        for i, step in enumerate(c['steps'], 1):
            print(f'  {i}. {step}')
        print('  Requirements: ' + ' '.join(c['requirements']))
        print('  Candidate only; not simulated; novelty not assessed.')
    print(f'\nShowing {min(len(matching), args.limit)} of {len(matching)} matches.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('build')
    p.add_argument('--format', choices=['Core', 'Infinity'], default='Core')
    p.add_argument('--as-of', default=date.today().isoformat(), type=date.fromisoformat)
    p.set_defaults(run=build)
    p = sub.add_parser('search')
    p.add_argument('query', nargs='?', default='')
    p.add_argument('--format', choices=['Core', 'Infinity'], default='Core')
    p.add_argument('--family', choices=['bounce_and_replay', 'ready_and_reuse'])
    p.add_argument('--limit', type=int, default=10)
    p.set_defaults(run=search)
    args = parser.parse_args()
    if isinstance(getattr(args, 'as_of', None), date):
        args.as_of = args.as_of.isoformat()
    args.run(args)


if __name__ == '__main__':
    main()
