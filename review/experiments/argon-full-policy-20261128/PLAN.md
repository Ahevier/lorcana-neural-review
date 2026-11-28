# Bounded full-policy repair, November 28, 2026

This is a second bounded attempt under Alex's authorization to repair learning
on the Air and demonstrate an improvement over G8 before any long run. The first
repair's 4,032-game result (49.826%) remains failed and unchanged. No deck search,
mutations, paid compute, automatic promotion or long run is authorized here.

## Fixed source and controls

- Worktree: `worktrees/argon-full-policy-20261128`, based on tested source d4a1381.
- Original G8 weights: c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab.
- Initialization: the first repair's unchanged migrated V6 initialization, not
  its failed step-64 model. Model/observation architecture remains unchanged.
- Critic and opening-hand model remain original G8. Source decks remain exact
  supplied meta decks. The three reporting-only pairs remain excluded here.
- Reuse only the original 288 student trajectories and their verified 30,393
  V6 records. Never use failed gate states or outcomes as training examples.
- Runtime for all gameplay tests is the first repair's frozen eval_games binary.
  Builds, tests, label search, fitting and games run on the Air only; at most four
  heavy workers, one heavy job at a time, bounded supervised jobs <=1,800 seconds.

## Current-runtime teacher check

Historical evidence on the exact G8 checkpoint showed 1,024 simulations beating
64 by 669–483 in 1,152 games, but used an older engine build. Check the same
teacher on today's frozen runtime before full label generation: 96 fresh deals,
384 games, four physical seat/start cells per deal, balanced over twelve pairs.
Seed block 98,150,000,000..98,150,000,095; sample `argon-full-policy:teacher-001`.
Both sides use G8 actor/critic/openers and the same 1,024-node/depth-32 win guard;
teacher uses 1,024 simulations, student 64, one known-information world each,
cpuct .75, fpu .2, no noise. Require >=52% and a one-sided 95% deal-cluster lower
bound >50%, zero errors or failed/missing replays, before generating labels.
This checks teacher quality; it does not qualify a trained bot or a long run.

## Full-policy teaching

Replace the sparse within-pair targets with fresh full-action teacher policies
on every nonproof record. Replay original games; bind each full legal Move to its
current V6 record row directly. Never guess how old V4 aliases map into V6.

For each nonproof state, sample four fresh knowledge-safe hidden worlds. Each
sample runs the same original-G8 1,024-simulation teacher without root noise.
Average the four normalized complete legal-action visit distributions. This is
a Monte Carlo estimate of that stochastic teacher's policy, not a proof of
optimality. Preserve world seeds, counts, disagreement and all legal identities;
do not filter to favorable or agreeing worlds. World seed 98,310,000,000, with
separate deterministic hidden-world/order domains. Max four scoped workers.
Keep the existing whole certified-winning sets for proof records.

Collect sixteen disjoint record shards, resuming only identical plans. Assembly
requires every original record exactly once, matching payload/source hashes and
zero replay/knowledge failures. Carrier CNR visits are not learning targets.

## Fitting

Start from unchanged migrated V6. Full-policy target is 95% mean teacher policy
plus 5% initialization policy. Proof target conditions initialization on all known
certified wins. Uniform sampling over training states, no correction duplication
or oversampling. Keep original deal split mix64(game/2)%5==0, fresh Adam1e-4,
batch128, two gradient threads, zero value loss/decay/drop and frozen wv/bv.
All uncertain-preservation examples now have fresh soft teacher guidance; there
is no raw-top-choice or global baseline-KL stopping rule. Report both as
diagnostics. Stop on nonfinite data/gradients, 1,600 seconds or 1,024 updates.
Training seed98,320,000,000. Archive32/64/128/256/512/1024, including every failure.

## Development selection

Keep the first repair's 179 fixed development cases and their pinned manifest;
none are training examples. Evaluate original G8, migrated initialization and
every finite archived candidate with the same composed64-simulation player and
original G8 delegates. Use the existing replay/payload/seed checks and probe
binary, including the full certified set and outside-pair neutral scoring.

A candidate must preserve each guarded proof score relative to G8 and improve
the summed guarded NONPROOF pair score strictly over both G8 and initialization.
Proof-only or raw-prior-only improvement cannot qualify. Rank greatest nonproof
pair score, then greatest mean within-pair preferred probability, then earliest
step. These are development proxies, never proof of playing strength. Pin a
complete selection protocol/source/case artifact set before fitting.

## New independent strength blocks

Select one candidate before fresh games. First gate:1,008 deals/4,032 games,
seed98,130,000,000..98,130,001,007, sample `argon-full-policy:gate-001`.
Only a pass earns unchanged-model confirmation:1,008 deals/4,032 games,
seed98,140,000,000..98,140,001,007, sample `argon-full-policy:confirmation-001`.
Both must separately reach >=52%, one-sided95% deal-cluster lower bound >50%,
and zero errors, unfinished/missing games or failed replays. Both use64 simulations
and the identical frozen first-repair runtime/delegates/guard. Never pool blocks
or retrain between them. No automatic deployment or long run follows.
