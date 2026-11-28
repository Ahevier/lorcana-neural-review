# DRAFT — fresh expert games and the existing generic trainer

**Contingency for root review, November 28, 2026. This is not launch approval.**
Production collection, fitting and evaluation may proceed only if R4 fails and
root approves the final source/build identities, task files, inputs, commands,
resource manifest and this plan. R4 is untouched. If R4 qualifies, skip this
contingency. No overnight run, deck mutation, deck search or automatic promotion.

The hypothesis is that new trajectories played entirely by the stronger expert,
with actual completed-game outcomes, provide better joint policy/value lessons
than repeatedly relabelling the original 288 shallow-player trajectories. The
experiment changes neither architecture nor the existing generic trainer.

## Fixed models, source decks and composition

- Both expert seats: original G8 at
  `../meta-learning-repair-20261127/assets/g8/net-008.json`;
  header `e8a50b26f24a29abe3ca1d8585a33b2459c3df89c1817b3382ec33199f4c7412`,
  weights `c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab`.
- Every fit starts independently from original migrated V6 at
  `../argon-repair-20261128/assets/v6-init/net.json`;
  header `aa17107092cbf349748d7b14fe94adb113c66c7a51c102a05bca20e4c3fa9522`,
  weights `d4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1`.
  Never start from an R2/R3/R4 fitted checkpoint.
- Exact provided deck bank:
  `../meta-learning-repair-20261127/data/bank-train.json`, SHA256
  `7556db367a0474feb690320035463c060f7609fb9171959b526727a83ee9a557`.
  Lists and their order remain unchanged. This is human-meta-informed training,
  not first-principles deck discovery.
- Encoder `../meta-learning-repair-20261127/assets/encoder.json`, SHA256
  `1b2576e8aa3875d3b86b52cb89da6c0818e94e3b64ba62a8119742297f16a89f`;
  card graph `385e8f58db8b4a317bf5d9e68ae26c5863a6a45b40412c1cfcd8625fc21a7a81`.
- Expert play: 1,024 PUCT simulations, cpuct .75, fpu .2, one knowledge-safe
  hidden-world sample, no noise/temperature/fast branch, original G8 critic and
  G8 value mulligans. Guard: 1,024 nodes / depth32.
- All learned-candidate and parent-control games/probes:64 simulations, same
  cpuct/fpu/knowledge/guard settings, **actor and critic are the same candidate**,
  G8 opening-hand model. Baseline is original G8 with its own critic/openers.
  A frozen external G8 critic would discard the value learning and is forbidden.

## Fresh, fixed source tasks

Root must check the complete historical task manifests for seed/task overlap
before approving these prospective blocks. Never use old gate positions or
outcomes as training data. Paired tasks use `game=2*pair+start`, starts0 and1.

| Purpose | Pair-ID block | Deals / games |
| --- | --- | --- |
| Smoke tasks only | 98,229,000,000..98,229,000,011 |12 /24 tasks; execute exactly one fixed ordinal |
| Production expert source |98,230,000,000..98,230,000,383 |384 /768 |
| Development selection |98,240,000,000..98,240,000,095 |96 /384 evaluation games |
| Independent gate |98,250,000,000..98,250,001,007 |1,008 /4,032 evaluation games |
| Independent confirmation |98,260,000,000..98,260,001,007 |1,008 /4,032 evaluation games |

Smoke and production have `deal.role="training"`; smoke records never enter a
fit. Development/gate/confirmation have evaluation-only markers and never enter
training. Evaluation's four cells are both starting players × both physical
candidate seats, hence four games per deal rather than training's two starts.

Production covers the twelve source-bank ink pairs; Amber/Sapphire,
Amethyst/Emerald and Ruby/Steel remain excluded. Fix a deterministic circle-method
round-robin over the sorted twelve eligible pairs: five complete11-round cycles
plus one additional fixed matching, giving336 nonmirror deals. Add four rounds
of one mirror deal per pair, giving48 mirror deals. Total384 deals; every pair
gets64 deck-seat appearances, or128 player-game appearances after both starts;
all66 unordered nonmirror matchups occur. Choose each deck uniformly within its
pair's bank using fixed sample seed `argon-expert-selfplay:train-001`, then freeze
and hash the full task file. No choice depends on results. Smoke uses one mirror
deal per pair; execute task ordinal0 of its24-task file.

Use24 disjoint collection shards: zero-based task ordinal modulo24 gives32 games
per shard. This is an operational partition, not a promise that both starts of a
deal share a worker. Process shards0..7 (256games), then8..23 (512games). **All768
are fixed in advance and required before any fitting.** There is no interim
win-rate selection, outcome-based stopping, partial-corpus fitting or replacement
of inconvenient games. Invalid shards block fitting. Any error-only exact retry
needs root authorization, preserved failure evidence and exact retry identities;
never overwrite or silently merge duplicate attempts.

## Data and resource boundary

Collector behavior is `DATA_CONTRACT.md`: both seats' actual expert trajectories,
complete legal Move→V6 rows, CNR5, real nonproof root visits, all **known certified**
winning roots accepted through explicit proof weights, truthful actual actions,
complete replay and knowledge-invariance checks. Forced-single rows have one
target weight; mulligans have no neural-policy row. Actual completed-game `z`
is always preserved, including losses/draws. Certified+1 and root search values
are annotations; `q_weight=0` ignores them. Report certificate/outcome disagreements
without relabelling or filtering them. Do not feed R2's placeholder-visit carrier
CNRs, its relabelled old positions or any R4/gate record into the generic trainer.

One measured game smoke is required before production approval: confirm the
collector's completed replay, full rows, bytes and timing. Existing384-game
1,024-vs64 native runs totalled299.058seconds across their four serial four-worker
shards. That is context only: both-seats1,024 plus V6 records/replays/invariance
has not been timed; neither that old measurement nor one game supplies an ETA.

Proposed hard cap, subject to root's post-smoke approval:180 minutes of cumulative
Air job wall time for the entire bounded contingency, including failures/retries.
Within that: smoke≤5min; production collection≤60min; three fits≤10min each;
development/proofs≤20min; each gate block≤25min; remaining15min is overhead.
One heavy job at a time; at most four active workers total, training threads2;
AC-only supervision; each process≤1,500seconds and never over1,800seconds.
If a complete fixed source/fit/evaluation cannot finish within the approved cap,
stop and preserve incomplete artifacts. No quiet expansion, reduced dataset,
different passes or another run. These are caps, not duration forecasts.

The source aggregate must reference only immutable valid shard files and bind
their hashes. Validate exactly768 unique expected game IDs, no duplicate source
task or `(game,ply)` record, full file/record hashes, zero engine/replay/knowledge
failures, and every retained row against its completed game. Hash all24 shards
and their metadata. Missing or invalid data cannot produce a complete aggregate.

The generic trainer does not follow metadata pointers. After complete validation,
stage the actual CNR files flat inside `data/expert/` as byte-identical copies or
hardlinks, with unique names such as `shard-000--obs-00.cnr`. Bind each staged
path/hash/record count to its original immutable shard file. Do not concatenate,
merge, re-encode, normalize or rewrite records. Verify the staged set covers each
source file and each expected record exactly once before fitting. The existing
CLI then receives `--data data/expert`; it loads those actual `.cnr` files only.

## Three existing-trainer fits

Use existing `crates/planner/src/bin/cardnet_train.rs`, initialized V6; full
policy cross-entropy plus value MSE against **actual z**. No new fitter or model.
Three independent predeclared recipes differ only in passes: **1,4,12**. They test
a short update, G8's historical pass count, and a larger exposure to the same
fresh corpus. All begin from the same original V6 parent with fresh Adam, the
same seed98,330,000,000, same corpus and split. They are not continuous archives
of one optimizer run; do not describe them as successive learning generations.

Common flags: `--batch512 --lr1e-4 --wd1e-4 --q-weight0 --value-weight1
--residual-decay1 --residual-drop0.25 --practice-share0 --threads2
--seed98330000000 --held-out-every20`. This preserves G8's actual regularization
and batch/learning-rate settings while deliberately replacing its q-weight.5
with actual-outcome supervision. Every parameter is trainable.

Generic split, exactly as implemented: hold out a record iff
`(((game/2)*2654435761) mod 2^32) mod20 == 0`; both starts stay together.
This is not the custom repair fitters' mix64 split. Sampling is uniform over
usable training states with replacement, no proof/correction oversampling.
Updates are `max(1,round(passes*N_train/512))`. Actual total draws are steps×512;
the generic trainer does not supply per-record/per-color actual draw counts.
Do not invent them or call expected counts observed counts.

The generic CLI saves only its final model. Give each fit its own output path;
keep all three final models, losses and failure records. A wall-killed fit may
have no checkpoint: it is incomplete, not a measured losing candidate. No model
may qualify unless every prescribed fit finishes finite and all required
development/proof results are present. Selection is fixed in `SELECTION.md`,
never based on training/held-out loss or intermediate outcomes.

## Prospective artifact paths and required approval

These are reserved paths, not completed artifacts:

- Full tasks: `tasks/expert/all.jsonl` plus `manifest.json`; smoke under `tasks/smoke/`.
- Native collection: `data/collection/shard-000`..`shard-023`, each real `run.json`,
  `summary.json`, `games-NN.jsonl`, `obs-NN.cnr`.
- Canonical aggregate: `data/expert/run.json`, `data/expert/summary.json`, with
  the real uniquely named staged `.cnr` files beside them; aggregate format
  `lorcana-expert-selfplay-aggregate/1`. Native shards retain
  `lorcana-expert-selfplay-data/1`. Metadata must identify aggregation and expose
  both staged and original shard file hashes/record counts.
- Fits: `outputs/fit-pass01`, `fit-pass04`, `fit-pass12`, each `net.json`, `net.bin`,
  `train.stats.json` (actual generic format `lorcana-cardnet-train/1`).
- Reports: `analysis/fit-summary.json`, `development-summary.json`,
  `selected-candidate.json`, `gate-score.json`, `confirmation-score.json`.
- Operator `status.json` reports collection progress from actual valid shards;
  planned stages never count as training or completed gameplay.

Before production, root must approve the smoke result, exact task/seed/deck
manifests, collector/generic-trainer/probe/game executable hashes and complete
source/ABI binding, all input hashes, three exact commands, resources and both
documents. Any source-build Git-label difference needs an explicit source/core
binding retaining both actual identities, never an ignored mismatch. A future
wrapper may pin/aggregate metadata and supervise these existing commands; it
must not become another training implementation or an automatic long-run chain.
