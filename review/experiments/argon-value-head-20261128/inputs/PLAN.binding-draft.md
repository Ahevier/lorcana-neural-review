# Prospective bounded value-head control, November 28, 2026

Status: metadata/source preparation only. Root must review the final plan,
native sources, focused test/build results and fully pinned fit manifest before
any fit starts. No R4 training, search, games or promotion has started.

## Fixed question and parent

R3's head-only actor failed its independent strength gate: 2,029–2,003 in
4,032 games (50.3224%), with zero engine/replay errors. Keep that complete
failure unchanged. This control asks whether adapting the value readout to the
existing deeper-search labels helps the fixed R3 actor's deployed search.

Weight initialization and parent control are the exact R3 selected step 1,024:

- Header: `086b1c9b021781c52b43a1105cc6d0d15ebf09288792f8acee886aad6b7e0173`.
- Weights: `90a88b4b5211901e9230e615628845f9b5102f577b05efd45e9ec03b57838aa2`.
- Path: `argon-head-only-20261128/outputs/fit-001/snapshots/step-1024/net.json`.

Only public `Layout` arrays `wv` and `bv` may change: 129 parameters.
All other 734,768 parameters, including the complete policy head `um/uh/bp/wp`,
card/rule readers, state/entity encoders and trunk, remain bitwise equal to that
parent. This is a value-readout control, not a new architecture or policy fit.

## Existing immutable data and exact target references

Reuse the existing R2 `data/final` 30,393 records and labels, unchanged. Label
SHA-256 is `02a574eaf19d682435c5f96e876e44a49e3636094e9670f366a53f57f874925a`.
No new teacher search, trajectories or deck changes are authorized.

- For each of the 29,805 nonproof records, the optimized value target is the
  arithmetic mean of its four already stored G8 teacher `root_value` values,
  in the recorded mover's perspective. Validate all world identities, original
  legal permutations, visit budgets, knowledge checks, hashes and finite value
  range. Missing/invalid values fail; never substitute the recorded game result.
- For each of the 588 proof records, use value target +1 only with the unchanged
  complete known certified-winning set and source/payload/replay evidence.
- These nonproof values are existing search estimates, not calibrated outcome
  probabilities or proofs of optimal play.
- Preserve the ORIGINAL R2 policy targets exactly for diagnostic CE: 95% pure
  four-world teacher policy plus 5% ORIGINAL migrated V6 policy; proof policy is
  ORIGINAL V6 policy conditioned on all known certified winners. Original V6 is
  the source/policy-target reference; R3 is the weight/raw-policy-parity parent.
  Do not silently replace the policy reference with R3.
- Keep `q_weight=1`, `value_weight=1`. Policy CE has no gradient into `wv/bv`;
  MSE against the value targets is the only optimized component. Policy CE and
  raw policy remain diagnostics and must not select a checkpoint.

Use the exact original deal split `mix64(game/2)%5==0`: 22,444 training and
7,949 development records. Use every row, uniform sampling with replacement,
batch128, fresh Adam1e-4, seed98,320,000,000, two gradient threads, zero decay/drop,
maximum1,024 updates or1,600 seconds. Archive every finite reached checkpoint at
32/64/128/256/512/1,024. Stop on nonfinite data/gradients/weights or a frozen-array
mismatch. No proof reweighting, duplication, target projection or filtering.

At every archive report actual draws, training/development MSE and CE by label
kind, value target/prediction summaries, raw-policy parity and exact frozen-array
bit hashes/counts. Independently compare serialized frozen array bytes with the
parent before gameplay. Improved MSE/CE does not establish improved playing.

## Actual runtime composition

Use the unchanged frozen R1 `eval_games` executable, 64 simulations, one known-
information world, cpuct.75/fpu.2, no root noise, certified win guard1,024 nodes/
depth32, maximum3,000 plies, four workers. Source decks remain the exact supplied
twelve-pair bank; Amber/Sapphire, Amethyst/Emerald and Ruby/Steel remain outside
this bounded repair. No mutations, generated decks or deck discovery.

Each candidate is BOTH actor AND its own critic (`--a-net CANDIDATE` and
`--a-value-net CANDIDATE`). Opening-hand choices remain original G8. The parent
control is R3 with its OWN critic and G8 openers. Opponent B is original G8 actor,
G8 critic and G8 openers. Validate every actual scorer/delegate header and hash;
never evaluate a new value head behind a silently frozen G8 critic.

All proof comparisons use a NEW isolated `chain_value_head_probe` binary with
the same actual self-critic composition. It retains the fixed 179 cases and
original V6 canonical-replay reference, and explicitly records
`identity.critic == identity.candidate`, `settings.critic = candidate:self`.
G8 and parent R3 controls must run this new composition. Old G8-critic probes
cannot serve as deployed-safety evidence. Keep G8 mulligans, case seeds,
64-simulation settings, proof/guard and source replay checks unchanged.

## Development selection and independent strength schedules

The exact decision rule is in `SELECTION.md`. Parent and EVERY finite archive
play the same 96 fresh deals/384 games against G8, with both starts and both
physical pilot seats per deal. Every archive and both probe controls get the
full fixed 179-case comparison with the new self-critic probe.

| Phase | Deals | Games | Seed range | Sample name |
|---|---:|---:|---|---|
| Development selection |96|384 per model|98,200,000,000..98,200,000,095|`argon-value-head:development-001`|
| First strength gate |1,008|4,032|98,210,000,000..98,210,001,007|`argon-value-head:gate-001`|
| Unchanged confirmation |1,008|4,032|98,220,000,000..98,220,001,007|`argon-value-head:confirmation-001`|

Do not drop disappointing finite archives. Choose once from complete validated
development gameplay plus guarded-proof safety, never MSE/CE/raw policy or an
unmatched historical score. Root reviews the immutable selected decision before
any gate. One fixed candidate then gets12 disjoint336-game shards. Score only
after all4,032 games/replays validate. Require >=52% and one-sided95% deal-cluster
lower bound >50%, with zero errors, unfinished/missing games or replay failures.
Only separate root review of a passing gate can authorize unchanged-model
confirmation. Both blocks must pass separately; never pool them or retrain
between them. No automatic deployment or long run follows.

## Explicit probe/game source-core binding

The new probe honestly reports build commit `c8d4d4ab...` / dirty=false; the
unchanged frozen gameplay executable reports `a62b6e10...` / dirty=true. Their
crate, Rust compiler and release profile match. Before any fitting,
`inputs/core-runtime-binding.json` records both raw identities and exact binary
hashes, both source manifests, and matching bytes/SHA-256 for ALL 770 files in
the frozen R1 source manifest, including engine, search, CardNet, schemas, graph
data and dependencies. G8, parent and original V6 graph identities also match;
both actual new self-critic controls completed all179 cases without errors.

Pin that complete binding and every transitive file before fitting. The selector
may accept ONLY the declared commit/dirty label difference after independently
revalidating this exact coverage, hashes, compiler/profile/crate/graph and actual
control evidence. It does not erase or rewrite either build identity or claim
the probe and gameplay binaries are identical. All gameplay models still use
the exact one frozen R1 binary; all probes use the exact one new probe binary.
Within each kind, runtime identities/settings remain equal and fully checked.
The original approved plan bytes are preserved as
`inputs/PLAN.before-core-binding.md`. No labels, mathematics, weights, decks,
selection thresholds or independent schedules changed.

## Operations

All inference, tests, builds, fitting and games remain on Air under the existing
AC supervisor: one heavy job at a time, at most four workers, each job bounded
to <=1,800 seconds. Pro is source/metadata preparation and exact file backup only.
Use new sources/binaries/manifests/wrappers; preserve all R1/R2/R3 evidence and
models. Pin actual transitive inputs before execution. No failed gate positions
or outcomes become training data. Mirror small status/results to the existing
dashboard. Accepted bot remains G8; mutations, discovery, promotion and automatic
long runs remain off.
