# Verified training and action-contract repair, November 28, 2026

Alex authorized fixing the verified training and encoding defects on the Air,
keeping deck mutations off, and demonstrating superiority to accepted G8 before
another long run. This is a new repair; all earlier artifacts and rules remain
unchanged. No paid compute, external-engine strategy, automatic publication,
checkpoint promotion or long training campaign is authorized by this plan.

## Fixed controls and scope

- Accepted G8 weights SHA256:
  `c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab`.
- G8 continues to supply the critic and value mulligans. Both sides use known-card
  re-deals, 64 simulations, cpuct .75, fpu .2 and the identical public winning-turn
  guard (1,024 nodes, depth 32). One hidden world at deployment.
- Supplied 60-card source decks remain byte-for-byte unchanged. Deck search and
  mutations are OFF. Training and gates use the twelve original training pairs;
  Amber/Sapphire, Amethyst/Emerald and Ruby/Steel stay reporting-only.
- New source is isolated in `worktrees/argon-repair-20261128`, based on a62b6e1.
  Builds, tests, inference, fitting and game play run only on the Air. The Pro may
  prepare source and display results. Source/binaries/inputs are hashed before
  each bounded job; active executable sources are not edited.

## Encoding and runtime changes

Introduce actor move contract `role-participants/6`, not a silent change to G8.
Keep the observation and old V4/V5 paths unchanged. Remove arbitrary choice-list
position bits in V6 while retaining semantic modes; encode all action participants
by role, including Duo's second base, an under-card play's origin, permission-play
method and exerted entry, and selected singers. Entity references are consumed as
full entity embeddings, never as numeric slot ordinals. Unknown cards remain hidden.

Migrate G8 weights explicitly: copy existing parameter blocks, zero new input
weights, stamp the contract and source hashes. Migration may change V6 Choose
priors because positional bits were intentionally removed; never claim initial
V6 is behavior-identical to G8. Keep the original G8 model/encoder as the control.

Skip duplicate same-instance actor/critic evaluation; otherwise use a value-only
critic path. Preserve explicit delegate provenance and test value, decisions,
records and RNG parity. Permit V6 actors with the frozen V4 G8 delegates only when
their observation, graph and encoder contracts agree.

## Data repair and finite verification screen

Reuse only the verified original 288 student-owned training trajectories
(`air-learning-chain-20261127/outputs/onpolicy-data-001`). Replay each game to the
same outcome, re-encode the same pre-action states in V6, retain every legal move
and validate the complete legal-index mapping. Keep `played` as the actual action.
Join the existing pre-guard pick, selected pick and certified winning sets; do not
invent another trajectory or call every guard override a proven lost win.

All certified proof positions are proof labels. Every known certified winning
alternative is acceptable; an outside-set action is not thereby proven losing.
Proof target conditions the migrated baseline on the whole certified set.

Before any new search, freeze at most 1,024 nonproof positions by seeded hash,
balanced across available own-deck pairs and strata: student/teacher disagreements,
agreements that overrule the raw prior, and agreement controls. Preserve the
original deal-grouped development split `mix64(game / 2) % 5 == 0`.

For each selected position compare the two predeclared alternatives on four fresh
knowledge-safe worlds, excluding the original teacher/student RNG domains. Each
world gets 256 total simulations and at least 64 visits per compared action, with
no root noise. A reliable pair preference requires the same strict Q direction in
all four worlds, absolute mean difference at least .05, and absolute mean greater
than twice its across-world standard error. This is a fallible teacher-label
heuristic, not an optimal-play or statistical-certainty claim. Accept a consistent
reverse preference too; do not retain positive teacher confirmations only.

Pairwise evidence does not establish a globally best move. Preserve the migrated
baseline's mass outside the two compared moves, moving their combined mass to the
verified preferred action. Skip indistinguishable feature pairs. Unstable,
unverified or unselected positions remain uncertain preservation examples. Record
all counts, reversals, exclusions and uncertainty. No evaluation branch outcomes,
old gate games or final withheld pairs become training data.

## Corrected short fitting

Preservation reference is the explicitly migrated V6 initialization, not a claim
that its raw policy equals old G8. Original G8 priors may be retained as diagnostics.
Reliable search guidance teaches the raw network even when deployed student and
teacher already agree. Winning proofs use set-valued targets. Uncertain examples
preserve the initialization's soft distribution. Sample uniformly over all training
states, with no correction oversampling.

Fresh Adam, learning rate .0001, batch128, two gradient threads, at most512 updates;
scheduled archives at32/64/128/256/512. Keep the prior repair's zero value loss,
zero generic/residual decay/drop and frozen wv/bv, to avoid adding an unverified
regularization change. The external G8 critic/openers remain authoritative.

Remove the 99% raw-top-choice retention stop. Retain a mean KL budget of .005 on
uncertain development preservation examples; raw top-choice agreement and margin
changes are diagnostics. Archive every reached scheduled checkpoint, including a
rejected snapshot. No CE or raw-choice improvement alone establishes strength.

## Development selection and fresh strength evidence

Freeze a training-side development selection set before fitting outcomes. Compare
the migrated initialization, original G8 and admissible candidate snapshots through
the actual composed 64-simulation player. Report raw probability/rank, guarded and
unguarded choices separately. Score verified pair preferences only within their
compared pair and proof choices against the whole certificate set. Candidate
selection must be recorded before opening fresh gate results. If evidence offers
no useful candidate, report that and make a separately pinned evidence-led repair.

The first fresh gate uses 1,008 deals / 4,032 games, all four cells from both deck
seats and both starting players, balanced across the twelve source ink pairs.
Seed block98,110,000,000..98,110,001,007; sample seed `argon-repair:gate-001`.
Require zero errors/unfinished/missing/failed replays, score at least52%, and a
one-sided95% cluster-by-deal lower bound above50%.

Only a passing candidate receives a separate unchanged-checkpoint/runtime
confirmation: 1,008 new deals / 4,032 games, seed block
98,120,000,000..98,120,001,007; sample seed `argon-repair:confirmation-001`.
The same criteria apply. Never pool the two blocks or retrain between them.
Preserve every result. A failed result does not restart deck evolution or long
training. A confirmed winner is eligible for deliberate adoption, not automatic
publication, and must include replayable before/after gameplay examples.

## Resource supervision

Use the existing AC-only Air supervisor, one heavy job at a time, no more than
four heavy workers. Every queued job has a hard maximum of1,800 seconds and a
pinned direct Python/native command. Split verification and evaluations into
resumable, disjoint shards if necessary. No discarded partial games counted as
losses. Do not report an empty queue as active learning.
