# DRAFT — fixed selection and independent strength tests

Contingency only if R4 fails. Root must approve this document, PLAN.md and the
exact task/source/input/command/resource manifests before production. Nothing
here launches collection, training, deck changes, deployment or a long run.

The three candidates are independent existing-generic-trainer fits from the
same original V6 initialization:1,4,12 passes on the complete fixed768 fresh
expert-game corpus. No fit uses a previous candidate. The parent control is
unchanged original V6, not R3 or R4. Original G8 is the gameplay opponent and
accepted strength reference. Full model/encoder/bank hashes are in PLAN.md.

## Fixed development evidence

- Fresh96 deals/384 games per model: pair IDs98,240,000,000..98,240,000,095,
  sample `argon-expert-selfplay:development-001`. Exact unchanged12-pair source
  bank, both starts × both physical candidate seats. The SAME frozen task file
  is used for the original V6 parent and every finite candidate.
- Actual composition for every model: its actor and its OWN critic,64 simulations,
  one known-information world, cpuct.75/fpu.2, no noise/temperature/fast branch,
  G8 value mulligans; certified-win guard1,024 nodes/depth32. Opponent original
  G8 uses its own critic/openers. Never substitute frozen G8 critic for a learned
  candidate's value. Runtime, exact commands and model identities are checked.
- Guard safety: same fixed179 development cases and manifest as earlier repairs
  (96 certified-proof,83 nonproof diagnostics), same case seeds, complete action
  mappings and replay/payload checks. Probe SHA must bind the actual self-critic
  composition. Original G8, original V6 parent and all three candidates are
  checked. A prior immutable G8/parent control may be reused only with identical
  cases, composition, source/core/runtime and complete transitive provenance.
- Case SHA `881166ae341f2eafc315bc50c9bb1944fcc782f1e86460e9df8ad54679d36e6c`;
  manifest SHA `c220fe3e009644f753deb12508ff526ec7f3a292aacfbe30b62609401ce68f1e`.
  These cases and development games are never training records.

The original V6 parent and ALL THREE prescribed finite fits need complete384-game
results and guard checks before selection. Missing/incomplete/nonfinite fits or
native game errors stop the trial, preserving their evidence. Do not ignore a
disappointing recipe, add another pass count or replace a seed block. No fitting
is steered by interim game results, source-game outcomes, MSE or other losses.

For a model, score is `(wins + .5*draws)/384`, checked against all native outcomes
and all four cells per deal. Its development score must be STRICTLY above.5
AND STRICTLY above the original V6 parent on those same deals. It must have no
per-case guarded certified-set-membership drop relative to original G8. A move
outside the recorded certificate set is not asserted to be unable to win; this
remains the fixed conservative safety proxy. Nonproof pair preferences are
reported only, not an eligibility gate.

Choose the greatest development score among eligible candidates; ties choose
the smaller pass count (1 before4 before12). If none qualifies, write
`status=no_candidate` and stop. Do not choose by value loss, policy loss, raw
top1, teacher imitation, unguarded finishes, an aggregate proof gain or a chosen
replay. Those are diagnostics. Three-way development selection is not an
independent strength claim. Pin one selected model's header/bin hashes, source
manifests and exact composition before opening the fresh gate.

## Independent gameplay qualification

Gate:1,008 fresh deals/4,032 games, pair IDs98,250,000,000..98,250,001,007,
sample `argon-expert-selfplay:gate-001`.

Only a gate pass earns confirmation of the SAME unchanged model:1,008 fresh
deals/4,032 games, pair IDs98,260,000,000..98,260,001,007,
sample `argon-expert-selfplay:confirmation-001`.

Both blocks use the frozen declared64-simulation actor+self-critic/G8-opener
composition against original G8, the same source bank and four seat/start cells
per deal. No retraining, retuning, model switching or seed changes between them.
Score draws as.5. Use deal-cluster standard errors on the four-cell deal means;
the one-sided95% lower bound is `score - 1.6448536269514722*SE`.

**Each block separately** must have score≥52%, lower bound STRICTLY>50%, exactly
4,032 complete games/1,008 complete deal clusters, and zero errors, unfinished or
missing games, failed replays or knowledge failures. Check exact full task and
model hashes, all native cells and actual runtime composition. Never pool the
blocks, optional-stop on interim scores, or reuse a failed block as new training
data. A partial/budget-limited block is incomplete, never a pass.

Report per-color/seat results and selected examples honestly alongside global
scores. No claim of tournament strength, new deck discovery or mastered concepts
follows automatically. Even two passes require deliberate adoption review;
there is no automatic deployment, mutation loop or overnight run.
