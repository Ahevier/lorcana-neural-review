# Fresh G8 expert self-play data — source preparation only

This collector is prepared for a possible next experiment. It has not been built, tested or run. It changes no current run, plan, model or source file. A separate approved plan must pin fresh training tasks, source/build identity, resources, downstream training and evaluation before any collection starts. It performs no training, deck search, mutation, promotion or automatic continuation.

Source: `worktrees/argon-full-policy-20261128/crates/planner/src/bin/chain_expert_selfplay.rs`.

## What plays the games

Both physical seats use the exact original G8 binary `c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab`. They use 1,024 PUCT simulations, cpuct 0.75, fpu 0.2, one `Known` hidden-world sample per searched decision, no noise or temperature, no fast-search branch, G8 critic and G8 value mulligans, and the certified-win guard with 1,024 nodes / depth 32. Per-seat pilot RNGs persist throughout a game; only actual expert choices advance that game.

The original migrated V6 binary `d4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1` is an observation/action encoder reference only. It does not choose actions, supply policy targets or supply value labels. Both model headers, sidecars, graph, encoder/schema and token identities are recorded and inputs are hash-checked before and after collection.

The task file supplies exact unchanged 60-card decks and initial hands/deck orders from the supplied fixed source bank. Every full task file must cover all 12 training ink pairs, both starting seats for every deal, and `deal.role="training"`; the three reserved pairs Amber/Sapphire, Amethyst/Emerald and Ruby/Steel are rejected. A source-bank deck must match exactly, including list order; copy counts above four, changed initial-deal multisets and unimplemented cards are rejected. The source bank is human-meta-informed; no claim of first-principles deck generation is made.

Fresh task/seed selection and checking disjointness from previous training, development and gate deals remain the responsibility of the approved orchestration plan. The collector refuses `EVAL_ONLY` ancestors and does not import any earlier gate positions. It does not itself claim global historical seed disjointness.

## Policy targets and complete actions

Every retained decision has every legal action, even above 64, in CNR5 with the V6 `role-participants/6` encoding. The expert's complete `legal_index` permutation maps actual `Move` indices to new V6 rows. No V4 feature-alias matching, action deduplication or inferred equivalence is used. The actual expert action is preserved in `played`.

For ordinary searched decisions, CNR `visits` are the expert's actual root-edge counts. With the ordinary fixed 1,024-simulation branch, the first simulation expands the root and there are 1,023 root-edge visits. This sum is checked, not fabricated. The collector independently checks the expert's recorded V4 observation/action features against the legitimate pre-action state, then encodes that state using V6.

For certified wins, every **known certified root returned by the bounded certifier** receives a synthetic weight of 60,000, and every other action receives zero. These are proof weights, not 60,000 search visits, and they do not claim that the bounded certifier found every winning action that exists. The complete certified root set is deterministically recertified before export. Distinct certified wins are all accepted; choosing one never erases the others.

The unchanged public pilot overwrites its recorded policy and root value after a guard override. For guarded searched decisions, the full preguard visit vector and preguard root value are therefore unavailable and explicitly null in the sidecar. The preguard selected index, actual index, known certified roots, guard's real aggregate winning/original visits, declared main-search simulation count and root-edge budget are retained. Nothing calls the overwritten proof weights original visits.

A non-mulligan forced single action is retained with a unit **target weight**, actual PUCT budget 0 and real search visits `[0]`. Its policy cross-entropy is identically zero because there is one action. CNR `root_value=0` is an explicitly unavailable placeholder (`q_source=unavailable_zero_placeholder`), not a search or neural value estimate. Mulligan decisions have no MCTS policy distribution and produce no neural policy record; their actual moves remain in the complete game replay.

## Value labels: actual game result, not a teacher oracle

CNR `z` is always the actual completed expert game outcome from that row's mover perspective: win +1, loss −1, draw 0. It is never overwritten by a proof. Ordinary CNR `root_value` is the expert search estimate in the same perspective; proof CNR `root_value=+1` is a certified known-win annotation. Neither is presented as an oracle.

Per-ply metadata separately stores `actual_z`, `certified_value_target=+1` for a recertified proof, and whether the actual outcome differs from that certificate. An actual loss after a prior proof remains `z=-1` and is visible as a disagreement, even if the later expert continuation failed to follow the available winning line.

**Any future generic trainer consuming these files must initially use `q_weight=0`, so value supervision uses actual `z` only.** Otherwise forced-single placeholder values and postguard proof annotations could silently become MCTS value labels. A different loss recipe using certified sidecar values needs its own explicit plan and validation. The collector adds no trainer.

This is **one-world expert self-play**, not an independent four-world teacher. An extra known-information redeal is solely a V6 record-invariance check and supplies no additional teacher vote or target.

## Validation and artifacts

Each completed game is replayed in full and checked for final outcome, turns and knowledge errors. Every retained V6 decision is checked for shape, complete legal mapping, and observation/action invariance after a separate `redeal_known_tracked`; the exact public `Move` mapping must remain a bijection. Each written CNR is reread and checked against its completed game, per-ply mapping, policy weights, actual played action, actual outcome and zero-outcome payload hash.

Outputs in a new directory only:

- `run.json` and `summary.json`: `lorcana-expert-selfplay-data/1`, model/task/bank/encoder/token/core/executable identities, exact policy, shard resources, game/record files and hashes, completion/error counts. The baked engine identity and executable SHA are always included. Optional `--core-manifest` logs and pins the supplied reviewed source manifest; linking that reviewed manifest to the produced executable is the supervising build's responsibility.
- `games-NN.jsonl`: standard complete replay format plus all actual mulligan/forced/searched moves and granular `expert_selfplay.per_ply` annotations.
- `obs-NN.cnr`: CNR5, complete V6 rows, actual expert behavior/outcomes. Only complete, replay-validated games supply records.

`summary.valid=true` requires every declared shard game completed and replayed, zero errors, zero unfinished/missing games, immutable inputs, and successfully reread/validated records. Panics or validation errors stop that worker without a further engine call. Partial/budget-limited games are logged but supply no CNR rows. Invalid runs exit nonzero and must never be ingested; failure subtype counts are null rather than falsely zero when the run is invalid.

Shard assignment is the zero-based original task ordinal modulo `--shards`, so different shard indices are disjoint on the same immutable task file. Workers are scoped and bounded at four per collector. An external scheduler must also cap aggregate active workers at four; starting several four-worker shards would exceed that machine-wide limit. Each shard gets at most 1,600 seconds; outputs cannot be overwritten or resumed.

## CLI (metadata only; do not launch without approval)

```text
chain_expert_selfplay \
  --teacher /absolute/path/to/original-G8.json \
  --reference-v6 /absolute/path/to/original-migrated-V6.json \
  --encoder /absolute/path/to/encoder.json \
  --tasks /absolute/path/to/fresh-training-tasks.jsonl \
  --bank /absolute/path/to/provided-bank-train.json \
  --core-manifest /absolute/path/to/reviewed-source-manifest.json \
  --out /absolute/path/to/NEW-output-directory \
  --workers 4 --shard-index 0 --shards 1 \
  --max-plies 3000 --budget-seconds 1500
```

Fifteen source-only focused tests cover complete action retention, exact row mapping despite identical features, real vs synthetic counts, forced actions, complete V6 wire format, actual played action/outcome preservation, rejected corrupted exports, both perspectives, per-seat RNG separation and the fixed one-world expert configuration. They have not been executed.
