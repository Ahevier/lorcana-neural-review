# Prospective bounded head-only repair, November 28, 2026

Status: metadata preparation only. Root reviews this plan and the final source,
tests and immutable inputs before authorizing a fit. No training, game search,
promotion or long run has started in this directory.

## Evidence and hypothesis

The previous full-policy repair remains failed and unchanged: its selected
step-32 actor scored 2,015–2,017 in 4,032 independent games against G8. Its
read-only objective diagnostic showed ordinary training CE falling from
1.255573 to 1.213561 by step 1,024, while ordinary development CE rose from
1.265666 to 1.274220. The per-record equal-feature KL floor was small
(.002025 training, .001482 development). These facts show optimization on the
training records and poor generalization; they do not establish a capacity limit.

This bounded attempt tests whether updating only the policy head can learn useful
choices while preserving the representation. It changes the trainable arrays,
not the labels, proof weight, decks, architecture, search or delegates.

## Fixed inputs and scope

- Start from the original unchanged migrated V6 initialization in
  `argon-repair-20261128/assets/v6-init/net.json`, not any R1/R2 fitted actor.
- Reuse the exact existing 30,393 records and assembled full-policy labels from
  `argon-full-policy-20261128/data/final` (label SHA-256
  `02a574eaf19d682435c5f96e876e44a49e3636094e9670f366a53f57f874925a`).
- Keep the original deal split `mix64(game/2)%5==0`, all four teacher worlds,
  complete legal-action mappings and full certified-winning sets.
- Full-teacher targets remain 95% pure four-world teacher plus 5% initialization.
  Proof targets remain initialization conditioned on every certified winner.
  No proof-weight change, target projection, filtering or oversampling.
- Source decks are the unchanged supplied twelve-pair tournament bank. No deck
  mutations, deck discovery or generated decks. Amber/Sapphire,
  Amethyst/Emerald and Ruby/Steel remain outside this bounded repair.
- G8 remains accepted. Original G8 is the gameplay opponent, critic and opening-
  hand model. Use the exact frozen R1 `eval_games` and `chain_repair_probe`
  executables; no engine/model-architecture changes.
- No failed R1/R2 gate states or outcomes become training examples.

## Bounded fitting, subject to root authorization

Only the exact public `Layout` arrays `um`, `uh`, `bp`, `wp` may change. Every
other array, including all card/rule readers, entity/state encoders, trunk and
value arrays, must stay bitwise equal to initialization. Check this at every
saved archive and at completion, with hashes/counts in the fit report.

Use the same full-policy recipe: fresh Adam, learning rate 1e-4, uniform batch
128 over the 22,444 training records, two gradient threads, training seed
98,320,000,000, zero value loss/decay/drop, maximum 1,024 updates or 1,600 seconds.
Archive every finite reached checkpoint at 32/64/128/256/512/1,024. Stop on
nonfinite inputs/gradients/weights or any frozen-array mismatch. Record actual
sampling and training/development CE, entropy, KL and raw-rank diagnostics by
proof/full-teacher kind at every archive. Diagnostics do not establish strength.

Only a new isolated source/binary/manifest may implement this attempt. Preserve
all earlier sources, manifests, binaries, models, data, failed jobs and reports.
Focused source tests and exact model/input pins must pass before any fit.

## Development selection

The exact rules are in `SELECTION.md`. Initialization and every finite saved
archive play the same fixed 96 fresh deals, 384 games per model, against G8.
Every finite archive also gets all 179 existing development proof/pair cases.
Do not omit poor archives. Existing control probes may be reused only after
their cases, source, models, settings, seeds and executable hashes revalidate.

Select once, before fresh strength games, using actual development-game score
and per-case guarded-proof safety. CE/raw choices and pair proxies remain
diagnostics. If no archive qualifies, report no candidate and wait for review.

## Fresh independent schedules

All schedules retain both starting-player games and both physical pilot seats
per original deal, with equal coverage of the twelve supplied ink pairs.

| Phase | Deals | Games | Seed range | Sample name |
|---|---:|---:|---|---|
| Development selection | 96 | 384 per model | 98,170,000,000..98,170,000,095 | `argon-head-only:development-001` |
| First strength gate | 1,008 | 4,032 | 98,180,000,000..98,180,001,007 | `argon-head-only:gate-001` |
| Unchanged confirmation | 1,008 | 4,032 | 98,190,000,000..98,190,001,007 | `argon-head-only:confirmation-001` |

Gameplay settings are unchanged: 64 simulations, one known-information world,
cpuct .75, fpu .2, no root noise, G8 value/openers, certified win guard at
1,024 nodes/depth 32, maximum 3,000 plies, four workers.

Root must review the complete selection before the first gate. Run one fixed
candidate only; 12 disjoint 336-game shards, one heavy job at a time. Score only
after all 4,032 games and replays validate. Require score >=52% and one-sided 95%
deal-cluster lower bound >50%, with zero engine/replay/unfinished/missing errors.
Only a separate root review of a passing gate can authorize unchanged-model
confirmation. Both blocks must pass separately; never pool them or update the
model between them. No automatic deployment, deck search or long run follows.

## Operations and reporting

All builds, tests, inference, fitting and games stay on the Air under the existing
AC supervisor, at most four heavy workers and one heavy job at a time, each
bounded to <=1,800 seconds. Pro work is metadata/source preparation or file
backup only. Pin actual transitive inputs, not unrelated actively edited folders.

Report actual train/development curves, every candidate's fixed-game result,
proof safety, exact model/runtime/task identities, final game counts and errors.
Mirror small status/results to the existing dashboard. Existing-record replay
examples must be labelled as such. Accepted bot stays G8 unless separately
authorized after demonstrated strength. Mutations, discovery, promotion and
automatic long runs remain off throughout.
