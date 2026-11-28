# Fresh expert-game repair — November 28, 2026

**Completed: none of the three trained candidates qualified. G8 remains accepted;
deck mutations, deck search, promotion and long runs remain off.** All neural computation and gameplay
run on the Air.

The preceding value-head candidate scored 2,078–1,954 in 4,032 independent games
against G8: 51.5377%, with a deal-cluster 95% interval of 50.2693–52.8061%.
That is evidence of a small aggregate gain, but it missed the predeclared 52%
qualification criterion. Its separate report and failed qualification remain
unchanged. No confirmation or long run follows from that result.

This bounded follow-up replaces repeated fitting of the original 288 shallow
trajectories with fresh games actually played by the stronger expert on both
sides. The provided tournament decks stay unchanged. It is a player-learning
experiment, not deck discovery.

## Checked so far

The Air passed all 15 focused collector tests and built the new collector plus
the unchanged existing generic trainer. The 777 previous source files, including
all 770 original core files, remained byte-identical. Frozen binary hashes:

- Collector: `dbcb7051529ff6c4050ec7eda126ffb99037a849cbf8a4bb5878c0d537ac33eb`.
- Generic trainer: `dfce19dfcbac5d2622d5528cdb406cccce70ac503c9c284e5d8933b4b402abc7`.

Exactly one preselected fresh smoke game completed in 5.396 seconds, with 196
actual plies and 194 complete V6 policy records. The two value-based mulligans
remain in its replay but produce no invented MCTS policy labels. The records
contain 160 actual searched decisions, 31 forced single actions and 3 certified
winning decisions. Both movers' actual win/loss outcomes are preserved.

The complete game replay, legal-action mappings, CNR roundtrip, knowledge
invariance and immutable inputs all validated. Errors, unfinished games, missing
games and replay/knowledge failures are zero. This game is excluded from every
future fit. Its timing is not a production-duration forecast.

Evidence: `outputs/build-checks-001/result.json`,
`outputs/smoke-001/{run,summary}.json`, and `analysis/smoke-validation.json`.

The Air also passed 21 resource-limit checks, 36 dashboard-reader checks, and
14 corpus/fit-interface checks. The Python corpus checker validated every one
of the 194 actual native smoke records. JavaScript parsing caught one extra
bracket in the dashboard; its failed source/log are retained, the one-bracket
fix parsed successfully, and no numerical/engine code changed. Generic-trainer
identity matches the collector's actual engine build. No smoke rows train a
model.

## Fixed next phases

The full fixed collection completed without failures or retries in 1,153.94
supervised seconds. Every one of the 24 shards validated. Aggregate counts:

| Record kind | Count |
|---|---:|
| Actual searched decisions | 80,800 |
| Forced single actions | 13,839 |
| Certified winning decisions | 1,861 |
| Total usable V6 records | 96,500 |
| Training split | 90,861 |
| Held-out split | 5,639 |

All 1,536 value-based mulligans remain in the actual game replays and are
excluded from neural-policy rows. Every retained record preserves its actual
game outcome. All 96 staged CNR files are byte-identical to their native shard
sources, with exact unique game/ply coverage, complete legal actions and zero
errors, missing games or replay/knowledge failures. No old corpus, smoke rows or
evaluation records entered the dataset. Aggregate run/summary SHA256:
`e4a44269097ff2dd75971ac1c3865c97acdcef102cbc654561165c575171f7d6`.

The new model-free saved-game auditor also passed eight native tests and
checked all 336 saved games in its R4 integration control, with explicit zero
replay/knowledge failures. The original match executable remains unchanged.
All69 final Python interface checks passed. A narrow validator correction keeps
evaluation-only provenance in a separate hash-only namespace, protected by the
actual supervisor, while the unchanged trainer accepts only the validated expert
corpus. No evaluation marker was removed and no evaluation game trained a model.

## Completed fits and gameplay results

All fits started independently from the exact original migrated V6 model. All
three used the same complete dataset/split and the fixed recipe, with finite
weights and actual completed outer-supervisor validation. Training was uniform
over usable states with replacement; these are equivalent passes, not a promise
that each state was drawn exactly once per pass.

| Passes | Updates | Actual draws | Native seconds | Held-out policy CE | Held-out outcome-value MSE |
|---:|---:|---:|---:|---:|---:|
| Before fitting |0|0|—|1.089447|0.513708|
|1|177|90,624|2.861|1.076923|0.580997|
|4|710|363,520|11.537|1.074175|0.799600|
|12|2,130|1,090,560|35.041|1.072443|0.925329|

Policy imitation loss improved modestly; outcome-value error worsened on the
fixed held-out deals. These are measured fitting properties. Every prescribed gameplay comparison
completed regardless of those values, using each candidate as its own critic,
with unchanged G8 openers, against G8 at the same 64-simulation budget.

| Actor and own critic | Wins | Losses | Score against G8 |
|---|---:|---:|---:|
| Original V6 parent |194|190|50.52%|
| One-pass fit |170|214|44.27%|
| Four-pass fit |160|224|41.67%|
| Twelve-pass fit |149|235|38.80%|

All 1,536 canonical games and all five 179-case probe sets validated. Every
model retained guarded certificate membership in all 96 proof cases; explicit
replay and knowledge failures were zero. The immutable selector wrote
`status=no_candidate`, so no gate or confirmation was opened. The failed
parent wrapper and its one canonical retry remain preserved and charged.

Evidence: `analysis/selected-candidate.json`, SHA256
`32525953e5fce29d003865bd5f6c3796e1353883c60ed8c125919ad86060b91f`.

The observed outcome-value error drift motivates one separate composition-only
follow-up in `../argon-frozen-critic-20261128`: test these same unchanged actors
with original G8 critic and openers. It does not alter this failed result, fit
new weights or reset the shared resource ledger. Reused development comparisons
remain development; any qualification must use new gate and confirmation deals.

The original parent control completed384 clean games and a clean explicit
knowledge audit, then its wrapper hit an audit-log filename mismatch. The exact
failed run/source/logs remain. A separate naming-only adapter reran that parent
on the identical fixed deals in a new output directory; no model, rule, task or
scoring changed. The remaining comparisons use the same naming correction.
All failed/retry time remains charged to the original resource limits. Only
the one validated canonical parent control enters selection.

The prospective `PLAN.md` and `SELECTION.md` specify all 768 fresh expert games
before any fit; three independent initialized-V6 fits at 1, 4 and 12 passes;
fixed development selection; then a fresh gate and, only if it passes, an
independent unchanged-model confirmation. Both expert players use G8 at 1,024
simulations. All learner comparisons use 64 versus 64 simulations.

The existing trainer receives actual expert search policies and completed-game
outcomes, with `q_weight=0`, uniform usable-state sampling and the original G8
regularization. Certified-win annotations and unavailable forced-action search
values never replace actual outcome labels. All actions remain encoded in V6.

Root reviewed and approved the fixed task/resource/command pins for all 24
collection shards; see `ROOT_AUTHORIZATION.md`. The historical overlap check's
explicit scope was 82 available pinned task manifests / 66 seed ranges, with
no overlaps. Corpus collection stops on invalid output or exhausted budget.
All three fits and their complete source/corpus/command provenance were
reviewed and validated. No automatic promotion, deployment, deck changes or
long run is authorized.
