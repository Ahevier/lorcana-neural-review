"""The learning-chain trace (engine-rs docs/CARDNET.md 9.6): one row per held-out combination and per reader
mechanism, following the chain fact received -> relationship represented -> action explored -> useful target ->
decision learned -> deck improved, with the measured quantity behind each step. Offline: reads JSON files, writes
JSON and markdown, trains and selects nothing.

  python3 -B tools/cardnet_trace.py --transfer RUN/transfer.json [--transfer RUN2/transfer.json ...]
      --counts COUNTS/counts-gen-016.json [--practice PRACTICE/summary.json] [--network NAME ...] [--all-mechanisms]
      [--out PREFIX]

Inputs:
  * transfer.json: bin scenario_suite --transfer (crate::transfer): per network, per combination the pairs, the A
    minus B differences of the network's value and of its prior on X (relationship), and the rates at 64 simulations,
    blind spots and the prior on X at the X side (decision); `mechanisms` gives each combination's property, side and
    reader (verb.quant.via).
  * counts-*.json: bin cardnet_counts (crate::experience): per reader mechanism `prop:side>verb.quant.via` the
    opportunities, attempts and visit shares of one generation's records (explored).
  * summary.json of bin cardnet_practice, where present: the teacher's label shares and the verification agreement,
    looked up by the combination's key or the mechanism's (useful target); a held-out combination never has practice.

Columns (`STEPS`):
  * fact: static, the observation checklist's row for the property (docs/CARDNET.md 2, `CHECKLIST` below);
  * relationship: the network's value and prior on X, A minus B, averaged over the combination's pairs;
  * explored: the reader mechanism's opportunities, attempt rate and mean visit share (read sides that can meet the
    combination's side: the same side or `any`; `self` alone for `self`), and the contrast where the property was
    absent; the reader cards a split excludes from every game are listed;
  * useful target: the practice summary's label shares and verification for the key, where present;
  * decision: the expected-direction and decision rates at 64 simulations, blind spots, the prior on X;
  * deck: "n/a until discovery".
"""
import argparse
import json
from pathlib import Path

FORMAT = 'lorcana-cardnet-trace/1'
STEPS = ('fact', 'relationship', 'explored', 'useful_target', 'decision', 'deck')
DECK = 'n/a until discovery'

# docs/CARDNET.md 2, the information checklist: where each property is in the observation, and its row test
# (crates/planner/tests/cardnet_obs.rs)
CHECKLIST = {
    'damaged': ('entity dyn damage, will_left', 'row_current_stats'),
    'exerted': ('entity dyn ready', 'row_current_stats'),
    'ready': ('entity dyn ready', 'row_current_stats'),
    'stat': ('entity dyn strength, willpower, lore', 'row_current_stats'),
    'keyword': ('entity dyn keywords in force', 'row_keywords_in_force'),
    'under': ('entity under (faceup cards), dyn under, under_facedown', 'row_cards_under'),
    'location': ('entity at (the location entity), dyn at_location', 'row_location_a_character_is_at'),
    'board': ('entities: every permanent with its card', 'row_every_card_and_which_permanent_carries_it'),
    'discard': ('zones discard_me, discard_opp (by card), scalar discard_songs_me', 'row_own_discard, row_opponents_discard'),
    'hand': ('zone hand_me (by card); hand sizes in the scalars', 'row_own_hand, row_sizes_both_players'),
    'ink': ('scalars ink, ready ink, inkwell sizes', 'row_inkwell_ready_ink_and_drops'),
    'drops': ('scalars ink drops', 'row_inkwell_ready_ink_and_drops'),
    'lore': ('scalars lore_me, lore_opp', 'row_lore_turn_starter_whose_turn_step'),
    'cost': ('rules scalars: pending cost changes', 'row_pending_cost_changes_and_permissions'),
    'banished': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
    'played': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
    'quested': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
    'challenged': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
    'challenge_banish': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
    'healed': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
    'sung': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
    'discard_left': ("scalars: this turn's and last turn's history", 'row_this_turns_events, row_last_turns_events'),
}


def fact(prop):
    where = CHECKLIST.get(prop)
    if where is None:
        return {'received': None, 'where': None, 'test': None, 'note': f'property {prop}: not in the checklist'}
    return {'received': True, 'where': where[0], 'test': where[1]}


def read_sides(side):
    """The read sides that can meet a combination's side (planner/combo_split.py side_meets)."""
    return {'self'} if side == 'self' else {side, 'any'}


def wmean(pairs):
    """A weighted mean of (value, weight) pairs, None without weight."""
    num = sum(v * w for v, w in pairs if v is not None and w)
    den = sum(w for v, w in pairs if v is not None and w)
    return num / den if den else None


def explored(counts, prop, side, reader):
    """The reader mechanism's counts over the read sides meeting `side` (module notes)."""
    if counts is None:
        return {'note': 'no counts given'}
    keys = []
    for k, m in (counts.get('mechanisms') or {}).items():
        if m.get('prop') == prop and m.get('reader') == reader and (side is None or m.get('side') in read_sides(side)):
            keys.append((k, m))
    if not keys:
        return {'keys': [], 'opportunities': 0,
                'note': f'no counted read {prop}:{side}>{reader} (its property, use or flags are not counted: the counts file lists why under mechanisms_file.not_counted)'}
    tot = {'opportunities': 0, 'attempts': 0, 'absent': 0, 'absent_attempts': 0, 'cards': 0}
    share, share_absent, excluded = [], [], []
    for _, m in keys:
        a = m['all']
        tot['opportunities'] += a['opportunities']
        tot['attempts'] += a['attempts'] or 0
        tot['absent'] += a['absent']['decisions']
        tot['absent_attempts'] += a['absent']['attempts'] or 0
        tot['cards'] += m.get('cards', 0)
        share.append((a['visit_share_mean'], a['opportunities']))
        share_absent.append((a['absent']['visit_share_mean'], a['absent']['decisions']))
        excluded += m.get('cards_excluded_by_split') or []
    sp = (counts.get('mechanisms') or {})
    return {
        'keys': [k for k, _ in keys], **tot,
        'attempt_rate': tot['attempts'] / tot['opportunities'] if tot['opportunities'] else None,
        'visit_share_mean': wmean(share),
        'absent_attempt_rate': tot['absent_attempts'] / tot['absent'] if tot['absent'] else None,
        'absent_visit_share_mean': wmean(share_absent),
        'cards_excluded_by_split': sorted(set(excluded)),
        'selfplay_attempts': sum((sp[k]['by_origin']['selfplay']['attempts'] or 0) for k, _ in keys),
    }


def practice_entry(practice, keys, held_out):
    """The practice summary's labels and verification for the first of `keys` it holds (module notes)."""
    if held_out:
        return {'note': 'held out of practice by design (docs/CARDNET.md 9.2)'}
    if practice is None:
        return {'note': 'no practice summary given'}
    groups = [practice.get(g) or {} for g in ('combinations', 'mechanisms', 'families', 'recipes')]
    verify = ((practice.get('verify') or {}).get('families')) or {}
    for k in keys:
        for g in groups:
            if k in g:
                t = g[k]
                v = verify.get(k) or {}
                return {'key': k, 'positions': t.get('positions'), 'reliable_share': t.get('reliable_share'),
                        'unsure_share': t.get('unsure_share'), 'one_sided_share': t.get('one_sided_share'),
                        'saturated': t.get('saturated'), 'verified': (v.get('reliable') or {}).get('agree'),
                        'verified_of': ((v.get('reliable') or {}).get('agree') or 0) + ((v.get('reliable') or {}).get('disagree') or 0),
                        'flagged': v.get('flagged')}
    return {'note': 'no practice entry for this combination or mechanism'}


def relationship(g):
    return {'pairs': g.get('pairs'), 'value_ab_mean': g.get('value_ab_mean'), 'value_ab_abs_mean': g.get('value_ab_abs_mean'),
            'prior_x_ab_mean': g.get('prior_x_ab_mean'), 'prior_shift_mean': g.get('prior_shift_mean'),
            'teacher_value_ab_mean': g.get('teacher_value_ab_mean')}


def decision(g):
    return {'pairs': g.get('pairs'), 'expected_direction_rate': g.get('expected_direction_rate'),
            'expected_direction_ci95': g.get('expected_direction_ci95'), 'decision_rate': g.get('decision_rate'),
            'decision_ci95': g.get('decision_ci95'), 'blind_spots': g.get('blind_spots'), 'taught': g.get('teacher_read'),
            'teacher_prefers_x': g.get('teacher_prefers_x'), 'prior_x_mean': g.get('prior_x_mean')}


def pooled(groups):
    """Pair-weighted means of several combinations' summaries (a mechanism carried by several combinations)."""
    out = {'pairs': sum(g.get('pairs') or 0 for g in groups)}
    for k in ('value_ab_mean', 'value_ab_abs_mean', 'prior_x_ab_mean', 'prior_shift_mean', 'teacher_value_ab_mean',
              'expected_direction_rate', 'decision_rate', 'prior_x_mean'):
        out[k] = wmean([(g.get(k), g.get('pairs') or 0) for g in groups])
    for k in ('blind_spots', 'teacher_read', 'teacher_prefers_x'):
        out[k] = sum(g.get(k) or 0 for g in groups)
    return out


def trace(transfers, counts, practice=None, networks=None, all_mechanisms=False):
    """The rows (module notes): every held-out combination of every transfer file, per network; then every reader
    mechanism (only those with opportunities or a combination's reader unless `all_mechanisms`)."""
    rows = []
    by_mech = {}
    for tj in transfers:
        nets = tj.get('networks') or {}
        for net in (networks or sorted(nets)):
            s = nets.get(net)
            if s is None:
                continue
            for combo, g in sorted((s.get('combinations') or {}).items()):
                m = (s.get('mechanisms') or {}).get(combo) or {}
                prop, side, reader = m.get('prop'), m.get('side'), m.get('reader')
                held = m.get('set', tj.get('set')) in ('validation', 'final', 'reported')
                mech_key = f'{prop}:{side}>{reader}' if prop else None
                rows.append({'row': 'combination', 'network': net, 'set': m.get('set', tj.get('set')), 'key': combo, 'mechanism': mech_key,
                             'fact': fact(prop) if prop else {'received': None, 'note': 'not a combination'},
                             'relationship': relationship(g),
                             'explored': explored(counts, prop, side, reader) if prop else {'note': 'not a combination'},
                             'useful_target': practice_entry(practice, [combo] + ([mech_key] if mech_key else []), held),
                             'decision': decision(g), 'deck': DECK})
                if prop:
                    by_mech.setdefault((net, prop, side, reader), []).append(g)
    if counts is not None:
        for k, m in sorted((counts.get('mechanisms') or {}).items()):
            groups = {net: gs for (net, p, sd, rd), gs in by_mech.items() if p == m['prop'] and rd == m['reader'] and m['side'] in read_sides(sd)}
            if not all_mechanisms and not groups and m['all']['opportunities'] == 0:
                continue
            one = {'keys': [k], 'opportunities': m['all']['opportunities'], 'attempts': m['all']['attempts'],
                   'attempt_rate': m['all']['attempt_rate'], 'visit_share_mean': m['all']['visit_share_mean'],
                   'absent': m['all']['absent']['decisions'], 'absent_attempt_rate': m['all']['absent']['attempt_rate'],
                   'absent_visit_share_mean': m['all']['absent']['visit_share_mean'], 'cards': m.get('cards'),
                   'cards_excluded_by_split': m.get('cards_excluded_by_split') or [],
                   'selfplay_attempts': m['by_origin']['selfplay']['attempts']}
            for net in sorted(groups) or [None]:
                gs = groups.get(net) or []
                rows.append({'row': 'mechanism', 'network': net, 'set': None, 'key': k, 'mechanism': k, 'fact': fact(m['prop']),
                             'relationship': relationship(pooled(gs)) if gs else {'note': 'no transfer pairs of this mechanism'},
                             'explored': one, 'useful_target': practice_entry(practice, [k], False),
                             'decision': decision(pooled(gs)) if gs else {'note': 'no transfer pairs of this mechanism'}, 'deck': DECK})
    return rows


def pct(x):
    return '-' if x is None else f'{100 * x:.0f}%'


def sgn(x):
    return '-' if x is None else f'{x:+.3f}'


def cell(step, v):
    """One step as short text."""
    if isinstance(v, str):
        return v
    if 'note' in v and len(v) <= 3:
        return v['note']
    if step == 'fact':
        return f"yes: {v['where']} ({v['test']})" if v.get('received') else v.get('note', '-')
    if step == 'relationship':
        return f"value A-B {sgn(v.get('value_ab_mean'))}, prior on X A-B {sgn(v.get('prior_x_ab_mean'))} ({v.get('pairs')} pairs)"
    if step == 'explored':
        ex = f" ({len(v['cards_excluded_by_split'])} reader cards excluded)" if v.get('cards_excluded_by_split') else ''
        return (f"{v.get('opportunities', 0)} opportunities, attempted {pct(v.get('attempt_rate'))}, visits {pct(v.get('visit_share_mean'))}; "
                f"absent {v.get('absent', 0)}, attempted {pct(v.get('absent_attempt_rate'))}{ex}")
    if step == 'useful_target':
        return (f"{v['key']}: reliable {pct(v.get('reliable_share'))}, unsure {pct(v.get('unsure_share'))}, "
                f"verified {v.get('verified')}/{v.get('verified_of')}{' FLAGGED' if v.get('flagged') else ''}")
    if step == 'decision':
        return (f"expected direction {pct(v.get('expected_direction_rate'))}, decision {pct(v.get('decision_rate'))}, "
                f"blind spots {v.get('blind_spots')}/{v.get('taught')}, prior on X {pct(v.get('prior_x_mean'))}")
    return json.dumps(v)


def markdown(rows):
    out = ['| row | network | key | fact | relationship | explored | useful target | decision | deck |', '|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        out.append(f"| {r['row']}{' (' + r['set'] + ')' if r.get('set') else ''} | {r['network'] or '-'} | `{r['key']}` | "
                   + ' | '.join(cell(s, r[s]) for s in STEPS) + ' |')
    return '\n'.join(out) + '\n'


def load(path):
    return json.loads(Path(path).read_text())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--transfer', action='append', default=[], help="bin scenario_suite --transfer's transfer.json (repeatable)")
    ap.add_argument('--counts', help="bin cardnet_counts' counts-*.json")
    ap.add_argument('--practice', help="bin cardnet_practice's summary.json")
    ap.add_argument('--network', action='append', help='a network of the transfer files (repeatable; default all)')
    ap.add_argument('--all-mechanisms', action='store_true', help='every counted mechanism, also those with no opportunity')
    ap.add_argument('--out', help='write PREFIX.json and PREFIX.md')
    a = ap.parse_args(argv)
    transfers = [load(p) for p in a.transfer]
    counts = load(a.counts) if a.counts else None
    practice = load(a.practice) if a.practice else None
    rows = trace(transfers, counts, practice, a.network, a.all_mechanisms)
    doc = {'format': FORMAT, 'inputs': {'transfer': a.transfer, 'counts': a.counts, 'practice': a.practice, 'networks': a.network},
           'steps': list(STEPS), 'rows': rows}
    md = markdown(rows)
    if a.out:
        Path(a.out + '.json').write_text(json.dumps(doc, indent=1) + '\n')
        Path(a.out + '.md').write_text(md)
    print(md, end='')
    return doc


if __name__ == '__main__':
    main()
