# Full-policy repair — November 28, 2026

**The independent gameplay gate failed. G8 remains accepted.**
All compute runs on the Air. Supplied decks are unchanged; deck mutations,
discovery, automatic promotion and long runs remain off.

## Why this attempt exists

The previous repair fixed verified action-encoding and training-target defects.
Its selected learner chose a known certified finish before the guard in 72/96
development cases versus G8's 39/96. The common guard already secured 96/96 for
both. In 4,032 fresh games the learner finished 2,009–2,023: 49.826%, not stronger.

At its selected checkpoint, 7,948/8,192 training draws preserved the initial
policy; 146 taught certified finishes and 98 taught strategic pair preferences.
Only 42/252 unique training pair labels disagreed with the action the deployed
student had actually played. Pair targets also preserved all mass outside the
two compared actions. Those facts establish sparse, limited strategic teaching;
they do not prove it was the sole cause of the failed match test.

## A stronger teacher is demonstrated

On today's frozen runtime, original G8 with 1,024 simulations beat the same G8
with 64 simulations by **240–144, 62.50%**, in 384 games/96 deal clusters. Its 95%
cluster interval was 57.969–67.031%; the one-sided 95% lower bound was 58.697%.
Both used the same G8 critic/openers and winning guard; there were no missing
games, engine errors or failed replays. One wrapper lifecycle race was fixed
locally and its identical 96-game block was retried through a fixed mapping;
the failed attempt remains preserved and excluded.

This is a deeper-search teacher advantage, not a newly trained network's gain.
The authoritative result is `analysis/teacher-score.json`.

## What changes in teaching

The source remains the original 288 student games and 30,393 verified V6 records.
Every nonproof decision now receives the complete teacher visit distribution,
averaged over four independent knowledge-safe hidden worlds with 1,024 simulations
each. The whole known winning set stays valid on proof records. No favorable
worlds are discarded, and old V4 alias rows are never guessed into V6 actions.

Targets mix 95% full teacher policy with 5% initialization policy. Sampling stays
uniform across training states. This changes the guidance on previously preserved
positions; it does not duplicate a small correction set or mutate decks. The
model architecture, G8 critic and opening-hand model remain unchanged.

The two new pipeline binaries are isolated in source commit 22488c0. All 23
focused native checks passed. The first end-to-end shard passed with 1,900 records:
1,859 full-teacher records, 41 whole-proof records and 7,436 fresh-world checks.
All sixteen blocks then finished: 30,393 records, including 29,805 full-teacher
records and 588 proofs. Every recorded simulation/visit budget, source identity,
replay and hidden-information check passed. Native collection took 1,502.6 seconds.

Assembly initially stopped because its validator compared JSON-round-tripped
float64 values with exact equality. A separate validator scanned all 30,393
records and 119,220 worlds. All hashes, integer counts, budgets, action mappings
and proof sets passed. The largest difference was one float64 ULP (about
1.11e-16); direct and renormalized float32 differences were zero throughout.
This includes every teacher-policy and target scalar. The audit is preserved at
`outputs/json-roundtrip-audit-001/report.json`.

The assembly-only recovery passed 11 tests, records its own executable identity
separately from the original producer, and preserves the original JSONL lines
verbatim. The producer, fitter, collected labels and original failed check remain
unchanged. Root approved this recovery after reviewing the complete audit; no
data was recollected or approximated for training.

## Fitting and development selection

The bounded fit completed 1,024 updates in 11.38 seconds. Its 131,072 uniform
draws contained 128,464 full-teacher examples and 2,608 proof examples. The value
head stayed unchanged, and all six finite checkpoints were retained.

The game-selection amendment was fixed before any R2 optimizer update or
candidate result. Every finite saved checkpoint and the untrained initialization
played the same 384-game development schedule against original G8. Every game
and proof probe passed its source, identity and replay checks. Results:

| Checkpoint | Development wins / 384 | Score against G8 |
| --- | ---: | ---: |
| Untrained V6 initialization | 196 | 51.04% |
| Update 32 | 209 | 54.43% |
| Update 64 | 203 | 52.86% |
| Update 128 | 209 | 54.43% |
| Update 256 | 200 | 52.08% |
| Update 512 | 193 | 50.26% |
| Update 1,024 | 202 | 52.60% |

There were no draws. Update 32 was selected by the fixed earliest-update rule
for a tied top score. It preserved all 96 guarded proof decisions. Before guard
intervention it chose a known certified root in 63/96 cases, versus 39/96 for
both G8 and untrained V6. Pair scores, raw preferences and training loss were
diagnostics; the actual development games chose the candidate. These development
results are selection data, not independent proof of strength.

Selected weights:
`75e978e780566422348f20f45f5aaae483d3535fca6e6ff7ce902ab2c20d85c2`.
The identical checkpoint is backed up on both Air and Pro.

The selected candidate completed its independent 4,032-game gate over 1,008
original-deal clusters: **49.9752% against G8**, with a 95% deal-cluster interval
of **48.7420–51.2084%** and a one-sided 95% lower bound of 48.9402%.
Every game, task, checkpoint/runtime identity and replay validated; errors,
unfinished games, missing games and replay failures were all zero.

This fails the fixed requirement of at least 52% and a one-sided lower bound
above 50%. No confirmation was started. The 54.43% development selection result
did not replicate on fresh games and is not evidence that the learner is stronger.
Neither teacher strength nor improvements before the shared winning guard qualify
it to replace G8. The exact result is `analysis/gate-score.json`.

The bounded read-only diagnostic completed over all 30,393 existing records in
4.44 seconds, with eight focused tests passed. Ordinary full-teacher training
cross-entropy improved from 1.255573 to 1.213561 by update 1,024. The corresponding
development loss went from 1.265666 to 1.274220 (its early best was 1.265337 at
update 128). Thus source-data optimization works, but ordinary guidance transfers
poorly to separate source deals. Certified-finish loss improved on both splits.

The exact-feature KL floor was only 0.002025 on training and 0.001482 on
development, compared with initial ordinary target KL of 0.190219/0.184939.
Identical-action features therefore do not explain most of that remaining loss;
this does not establish the network's overall capacity ceiling. The full evidence
is `outputs/objective-diagnostic-001/result.json`. No optimizer updates, search
or games ran in the diagnostic.

A separate bounded follow-up is being prepared to train only the policy scoring
layer while freezing the initialized card reader and state representation. It
will keep this failed attempt, targets and all original artifacts unchanged.
This is a prospective attempt to improve transfer, not a proven remedy. Deck
mutations, discovery, promotion and long runs remain off.

See PLAN.md, DATA_CONTRACT.md and SELECTION_GAMES_PROTOCOL.md. No failed-gate
positions or outcomes enter training.

Dashboard: <http://127.0.0.1:8781/?run=argon-full-policy-20261128&view=overview>.
