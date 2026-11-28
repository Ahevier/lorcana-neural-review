# Development-game selection, fixed before full-policy fitting

This amendment supersedes only the Development selection section of PLAN.md and
the earlier SELECTION.md. The full-policy collection/targets, model, source
records, fitting recipe and final strength gates remain unchanged. It is written
while collection is under way, before any R2 optimizer update, candidate
evaluation or development game. The first repair's83-case pair score improved
while its fresh-game score stayed49.826%; that proxy should not choose the next
model by itself.

## Fixed inputs

Use the original pinned179 development cases and exact frozen R1 probe/runtime.
Proof scores remain safety checks; pair scores and raw probabilities are
reporting diagnostics. Neither proof-only gain nor teacher loss selects a model.

Prepare one fixed development-game schedule before fitting:96 fresh deals,
384 games, balanced over the same twelve source pairs and both starts/physical
seats. Seed98,160,000,000..98,160,000,095, sample
`argon-full-policy:development-001`. The same exact schedule is used for the
migrated untrained initialization and every finite reached archive. Each plays
against original G8. All games use the frozen R1 runtime,64 simulations,
original G8 critic/openers, known1world, cpuct.75/fpu.2 and common guard1024/32.

Both the task JSONL/manifest and this protocol/new selector source must be pinned
in the fitting command before training starts, alongside fixed cases/manifests,
all full-policy data and unchanged initialization. No candidate may be omitted
because an earlier development result was disappointing.

## Required evidence

Every archived candidate gets its complete fixed probe and development games.
Original G8/init probe controls may be reused only when their immutable binary,
case, source, model, setting and seed bindings match exactly. The initialization
must play the new384-game development schedule. Every game run needs its pinned
wrapper/command/inputs, exact candidate/G8 identities, exact schedule and complete
four-cell/deal union. Missing or failed games invalidate that comparison; they
are never dropped or counted as losses. Development games never enter training.

## Eligibility and ranking

Require a finite archived checkpoint from the fixed full-policy fit; no guarded
proof-case score below original G8; a development score strictly above50%; and a
development score strictly above the migrated initialization on the same deals.
Rank highest development score, then earliest optimizer update. Preserve all
other probe metrics without filtering on pair-score or raw-choice agreement.

This small multiple-candidate comparison is selection, not a strength claim.
Its intervals and all candidates remain visible. No significance/adoption claim
is made from picking its winner. If no candidate qualifies, write no_candidate
and open no fresh gate. Freeze one selection report before any fresh-gate game.

## Independent final evidence

The new4,032-game gate (98,130,000,000..) and separate unchanged-model4,032-game
confirmation (98,140,000,000..) remain exactly as in PLAN.md:each >=52%,one-sided
95% deal-cluster lower bound >50%,complete and zero-error. Never pool them or
retrain between blocks. No automatic deployment, mutation or long run follows.
