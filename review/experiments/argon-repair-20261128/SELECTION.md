# Fixed development selection for the November 28 repair

This protocol is fixed before fitting outcomes. It chooses at most one archived
actor for fresh gameplay evaluation. It does not establish playing strength,
promote a model, mutate decks, or authorize a long run.

The original G8 control has binary SHA256
`c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab`.
The other control is its explicitly migrated V6 initialization. Neither control
is an eligible trained candidate. The accepted G8 and supplied decklists stay
unchanged.

## Fixed inputs and provenance

Prepare at most 192 development cases before fitting: at most 96 certified-proof
positions and 96 reliable pair-preference positions, hash-balanced by available
source ink pair. Use only the original-deal development split
`mix64(game / 2) % 5 == 0`, fixed case seed 98,080,000,000, and the original twelve
training pairs. The three reporting-only pairs remain absent. Pair verification
is evidence about the two compared moves, not a global optimum.

The fit wrapper must pin the case JSONL and its `.manifest.json`, this protocol,
and `jobs/select_candidate.py` in `command.input_hashes` before fitting starts,
and verify those hashes again after fitting. It must also pin the migrated
initialization header and weights, encoder, and all training run/summary/task,
CNR and label artifacts. The selector checks these bindings. File modification
times are not used as evidence of ordering.

The first fit has a maximum of 512 updates, batch128, learning rate .0001 and two
gradient threads, with scheduled archives at32/64/128/256/512. Its uncertainty
preservation budget is mean KL at most .005 on uncertain development anchors;
raw top-choice retention is not a stopping criterion. A shorter scheduled prefix
caused by its bounded wall budget or first KL breach remains valid. All reached
archives, including a rejected archive, stay intact. Candidate inputs are only
snapshots marked admissible by that rule, with matching weight/header hashes.

Evaluate original G8, migrated initialization and every admissible snapshot on
exactly the same fixed cases through `chain_repair_probe`, using64 simulations,
cpuct .75, fpu native-f32(.2), one knowledge-safe world, no noise, original-G8 critic
and value mulligans, and the same certified winning-turn guard(1024nodes/depth32).
Each case has the same seed for every compared model. Guarded and unguarded
choices, canonical and live raw probabilities, and the full known certified root
set remain separate measurements.

Every production probe runs through `jobs/run_native.py`. The selector requires
its successful wrapper result, pinned command, executable SHA256 and unchanged
input hashes. Probe engine/settings, source identity, case IDs, payload hashes,
case manifests, RNG seeds and exact shard unions must match across all models.
Missing, duplicated, failed, altered or incomplete cases invalidate selection;
they are never silently dropped or scored as losses.

## Eligibility and ranking

For a reliable pair, score the guarded selected move as preferred+1,
nonpreferred-1, and outside the pair0. The last category is explicitly untested
and neutral. For a proof, score membership in the whole certified set as1 and
outside that known set as0; outside-set moves are not thereby proved losing.

An admissible trained snapshot is eligible only when all three conditions hold:

1. Its guarded proof score is not below original G8 on any fixed proof case.
2. Its summed guarded pair score is at least both original G8's and the migrated
   initialization's summed guarded pair score.
3. It has either a positive mean canonical raw conditional probability gain for
   the preferred move within the compared pair, relative to initialization, or
   a positive summed unguarded proof-score gain relative to initialization.
   Positive probability gain means greater than1e-12, to exclude floating-point
   comparison jitter. No global raw argmax or cross-entropy criterion is used.

Rank eligible snapshots by greatest summed guarded pair score, then greatest mean
canonical within-pair conditional probability, then earliest optimizer step.
Those are development proxies. They do not prove the candidate is stronger.

An empty reliable-pair cohort is valid. Its pair score is0 for all models and
its probability tiebreaker is0. A proof-only candidate must therefore have a
positive unguarded proof-score gain, pass the guarded proof check, and be reported
explicitly as proof-only, with no pair-learning claim. An empty proof cohort is
also valid when pair evidence exists. If no eligible snapshot exists, write a
complete `no_candidate` decision, preserve all artifacts, and open no fresh gate.

The selector writes `analysis/selected-candidate.json` once, before any fresh gate
is opened. Its `candidate` uses the exact model-identity schema expected by
`operate.py`: net_file, net_sha256, bin_sha256, encoder_file, encoder_sha256,
graph_sha256 and config. The decision records fitter/wrapper/command, protocol,
case and all probe hashes, controls, eligibility reasons, candidate rankings and
whether evidence is proof-only. It never writes or copies weights.

## Fresh games and limits

Only the selected frozen candidate may enter the separately pinned4,032-game
fresh gate in PLAN.md. A qualifying gate is followed by a separate unchanged
4,032-game confirmation on the reserved independent seed block. Both need the
predeclared score/cluster-interval/error criteria. No retraining between blocks,
no pooled verdict, no automatic promotion and no long run follow from this
selection report. Replayable gameplay evidence is required alongside outcomes.

## Explicit invocation

Run on the Air after all fixed probes complete:

```sh
python3 jobs/select_candidate.py \
  --fit-result outputs/fit-001/result.json \
  --fit-wrapper outputs/fit-001-check \
  --cases inputs/development-cases.jsonl \
  --g8-probe outputs/probe-g8-00-check \
  --initial-probe outputs/probe-init-00-check \
  --snapshot-probe outputs/probe-step0032-00-check \
  --snapshot-probe outputs/probe-step0064-00-check \
  --encoder /Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/meta-learning-repair-20261127/assets/encoder.json \
  --probe-binary bin/chain_repair_probe \
  --out analysis/selected-candidate.json
```

Add every complete shard wrapper with the corresponding repeated argument, and
include every admissible snapshot's complete shard union. Paths above are an
invocation template; the operator supplies the actual pinned output paths.
