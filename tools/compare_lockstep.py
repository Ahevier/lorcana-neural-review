"""Compare two lockstep runs game by game.

    python3 engine-rs/tools/compare_lockstep.py BASE_RUN NEW_RUN

BASE_RUN and NEW_RUN are folders written by `python3 -B -m planner.lockstep --out ...`. A game is
WORSE when the new run diverges where the base replayed it to the end, diverges at an earlier
segment, has more outcome-set mismatches, or fails to run (panic, the Rust program exiting, bad
input). It is better in the opposite cases. Games only in NEW_RUN are listed separately. Exits 1
when any game is WORSE.

Outcome sets are compared only at segments that both runs got through: the Rust program checks a
sampled segment's outcome set only after the segment passed, so a run that gets further makes checks
the other run never made, and those are not counted against it (or for it). Likewise only at segments
whose check both runs report: a run made by a Rust program from before 2026-11-18 that stops at a
difference in the moves offered (`what: options`) reports none of the checks it made before that. A
game with a mismatch at a segment whose check only one run reports is listed as NOT COMPARED (with
its segments), not counted either way; look at it by hand (replay the base run's binary on the
game's first segments).
"""
import json
import sys


def load(run):
    out = {}
    for line in open(f'{run}/results.jsonl'):
        r = json.loads(line)
        out[r['game']] = r
    return out


def reach(r):
    """How many segments the run got through (a check is made only for a segment that passed)."""
    return (r.get('segments') or 0) if r.get('status') == 'ok' else (r.get('passed') or 0)


def checked(r):
    """The segments whose outcome check the run reports."""
    return {c.get('segment') for c in r.get('outcome_checks') or [] if 'skipped' not in c}


def bad_outcomes(r, upto, both):
    """Outcome-set mismatches at the segments before `upto` whose check both runs report."""
    return sum(1 for c in r.get('outcome_checks') or []
               if 'skipped' not in c and c.get('segment', 0) < upto and c.get('segment') in both
               and (c.get('rust_only') or c.get('python_only')))


def unmatched(r, upto, other):
    """The segments before `upto` where `r` reports a mismatch and the other run no check."""
    return sorted({c.get('segment') for c in r.get('outcome_checks') or []
                   if 'skipped' not in c and c.get('segment', 0) < upto and c.get('segment') not in other
                   and (c.get('rust_only') or c.get('python_only'))})


def main():
    base, new = load(sys.argv[1]), load(sys.argv[2])
    worse, better, same, extra, unseen = [], [], 0, [], []
    for gid, r in new.items():
        b = base.get(gid)
        if b is None:
            extra.append(gid)
            continue
        ok, bok = r.get('status') == 'ok', b.get('status') == 'ok'
        p, bp = r.get('passed') or 0, b.get('passed') or 0
        upto = min(reach(r), reach(b))
        both = checked(r) & checked(b)
        ob, bob = bad_outcomes(r, upto, both), bad_outcomes(b, upto, both)
        only_new, only_base = unmatched(r, upto, checked(b)), unmatched(b, upto, checked(r))
        if only_new or only_base:
            unseen.append((gid, only_new, only_base))
        if (bok and not ok) or (not ok and not bok and p < bp) or ob > bob \
                or r.get('status') in ('panic', 'rust_exited', 'bad_input'):
            worse.append(r)
        elif (ok and not bok) or p > bp or ob < bob:
            better.append(r)
        else:
            same += 1
    print(f'{len(worse)} WORSE, {len(better)} better, {same} unchanged'
          + (f', {len(extra)} only in the new run' if extra else '')
          + (f'; outcome checks NOT COMPARED in {len(unseen)} games' if unseen else ''))
    for gid, only_new, only_base in unseen:
        print(f"  NOT COMPARED {gid}: outcome mismatches where the other run reports no check, "
              f"new run at segments {only_new}, base run at segments {only_base}")
    for r in worse:
        at = r.get('at') or {}
        print(f"  WORSE {r['game']}: {r.get('status')} at segment {at.get('segment')} {at.get('what', '')} "
              f"{json.dumps(at.get('action'))} :: {'; '.join(at.get('diff') or [])[:240]}")
    sys.exit(1 if worse else 0)


main()
