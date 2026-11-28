# Generic public-effects input repair — November 28, 2026

Task ct-103095. This is an Air-only correctness repair, not a training campaign.
Deck search and mutations are off. Accepted G8, supplied tournament decks, old
corpora, frozen trials, and public play servers stay unchanged.

## Problem and acceptance

The preserved model-free fixture in `../argon-input-path-diagnosis-20261128`
proved that casts targeting A/B/A and A/B/B produce identical old full neural
inputs, while the same legal challenge produces 20 versus 19 lore. The repair
must expose generic active and scheduled public effects, semantic definitions,
conditions/selectors, remaining uses and duration, and exact source/target/copy
bindings. It must not rely on the name Next Stop, Olympus.

The isolated source is `../../../worktrees/argon-public-effects-20261128`, based
on c8d4d4ab113e85fdf4c1246c605a494d916ab531. The source contract is
`docs/PUBLIC_EFFECTS_INTERFACE.md`. Worker source ownership is engine vs planner;
root reviews integration and the Air operator alone executes checks.

The new effect encoder composes facts per effect before pooling, and links each
effect to the specific entity it affects. This keeps the relationship between
an effect and its values/targets. A versioned record distinguishes genuinely empty
public-effect state from missing legacy state. Missing facts require replay;
no old corpus is silently relabelled complete.

## Checks, before any further training

- Original paired fixture now distinguishable; unchanged legal moves and20vs19
  challenge results; live-to-record roundtrip retains the difference.
- Independent native-stat and keyword-duration fixtures distinguish equal current
  stats with different expiry; engine tests cover other runtime storage families.
- Exact copy binding, departed source/reused slot, scheduling/consumption, and
  hidden-information/redeal invariance.
- New model path: forward/backward gradient checks, training/inference parity,
  target-binding sensitivity, explicit old-G8 migration and legacy record handling.
- Real collector and trainer consume the same schema, with hard failures on
  unknown semantics or incompatible/missing records.

All builds, engine execution and neural checks run on AC-powered Air. One heavy
job at a time; compilation at most2 threads. The new correctness budget chains
the unchanged R8 budget, retaining the original cumulative10800-second cap and
all previous failed-job costs. Initial remaining actual allowance:5358.728746891022s.
No new allowance, training, match campaign, checkpoint promotion or long run is
created by this repair. A subsequent candidate must beat G8 in actual games
before any long run; passing these correctness checks does not establish that.

## Status

Implementation in progress. No correctness result is claimed until the pinned
Air evidence exists. See this run's prepared requests, outputs, resource ledger,
and final report when produced. Failed checks remain preserved.
