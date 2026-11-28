# Frozen-critic comparison — November 28, 2026

The verified training and V6 action-encoding repairs remain implemented and
tested on the Air. G8 remains accepted. Deck mutations/search and long runs
remain off. No new model fitting or card/deck changes occur in this comparison.

R5's policy imitation loss improved while its held-out outcome-value error
worsened. Its complete players scored 44.27%, 41.67% and 38.80% against G8,
versus 50.52% for their original V6 parent. None qualified. Those failures and
their original protocol remain preserved.

R6 changes only the search critic: unchanged R5 actors use original G8 values
and G8 opening-hand choices. It reuses the exact 96 development deals to compare
against cached R5 results; these are not unseen test deals. Both sides use
64 simulations and the same certified-win guard. The original provided
twelve-pair tournament deck bank stays unchanged.

The Air passed all 14 focused composition/provenance checks and all six fresh
strength-wrapper checks. The archived original frozen-G8-critic probe and the
unchanged game/auditor binaries are explicitly bound to their original source.
All computation and game replay run on the Air; the Pro serves copied metadata.

All four 384-game models and all five 179-case probes must complete before
selection. A qualifying development result only selects one unchanged actor.
That actor must independently pass 4,032 new games, then 4,032 separate
confirmation games, each reaching 52% with a one-sided 95% deal-cluster lower
bound above 50% and zero game/replay/knowledge errors. No sample pooling,
retuning between blocks or automatic adoption is permitted.

The original R5 resource ledger remains authoritative. This comparison declares
650 seconds against its remaining development allowance; failures count.
ROOT_AUTHORIZATION.md records the reviewed exact commands and pins.

## Completed development selection

| Actor | Own critic (R5) | G8 critic (R6) |
|---|---:|---:|
| Original V6 parent |50.52%|50.52% (194–190)|
| One-pass learned policy |44.27%|52.34% (201–183)|
| Four-pass learned policy |41.67%|50.78% (195–189)|
| Twelve-pass learned policy |38.80%|53.65% (206–178)|

These development comparisons do not establish independently confirmed strength.
The one-pass policy recovers 8.07 percentage points and the twelve-pass policy
recovers 14.84 points when only the critic changes on these same cells. The
twelve-pass model has the highest development score and passed every fixed
safety case; the fixed selector chose it before fresh qualification. The paired interval and all audited outcomes are in each
actual outputs/development-*/result.json. The immutable selection SHA256 is
`bc323a80224c76cf6498eee8b75b1d3b89677eab3553afd7a316bcd8e820f417`.
Selected actor weights SHA256:
`8258ff30969b5377a7dadd3da50107f8cd03cda719f3c69837a41023f7a2c652`.

Without the shared backup guard, the selected policy with 64-simulation search
found known certified winning moves in 80/96 fixed positions, compared with
39/96 for original G8. With the guard both achieved 96/96. The 83 pair-case
diagnostics did not improve overall (score 50 versus G8 52). These measurements
are reported separately from complete-game strength. Fresh qualification has
not completed at this report revision.

Dashboard: http://127.0.0.1:8781/?run=argon-frozen-critic-20261128&view=overview

## Fresh qualification in progress

One batch's wrapper timed out after all336 games and the explicit knowledge
audit had completed. A separate metadata-only recovery verified the unchanged
inputs, all saved game/audit evidence and exact runtime, then restored only
the missing completion report with the original outer failure recorded.
No games were rerun, outcomes changed or failed evidence erased. Only the
still-unrun jobs received more validation headroom, within the same original
1,500-second gate cap. The full4,032-game block is still required.

## Final independent result

The complete fresh gate failed: **2,039 wins,1,993 losses, no draws in4,032
games /1,008 deal clusters —50.5704%**. The95% deal-cluster interval is
49.2778–51.8631%; the one-sided95% lower bound is49.4856%. Engine,
unfinished/missing-game, replay and explicit knowledge failures are all zero.
The selected actor, original G8 critic/openers and fixed rules/deals remained
unchanged. The one metadata-only wrapper recovery is recorded above.

This did not demonstrate superiority over G8 and did not meet the fixed52%
qualification rule. No confirmation, model adoption, deployment or long run
was opened; deck mutations/search remain OFF. Gate evidence SHA256:
`a35e5231fcd61eaee7c9ddbc95dd7123c3223419ab4a9026a0422d5b24738651`.

The matched development contrast establishes that using the newly fitted
critic was harmful on those deals. Restoring the trusted critic did not by
itself establish a stronger player on fresh games. The next separately
pre-registered bounded test isolates value-loss gradients during actor fitting:
one otherwise-identical12-pass fit with value_weight=0 on the existing expert
corpus, still using G8 critic/openers. This hypothesis is not called a newly
verified code defect. R7 retains the actual cumulative10,800-second total
spending across R5/R6/R7; its protocol and outputs are separate.
