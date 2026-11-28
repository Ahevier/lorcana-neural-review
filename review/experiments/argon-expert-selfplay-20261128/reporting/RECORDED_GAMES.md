# Prepared interface for actual R5 evaluation replays

Source preparation only. Nothing in this directory has been built, tested, exported or installed. Root decides whether to export after actual selected-candidate outcomes exist. Existing observer sources, training inputs and services are unchanged.

The existing viewer is `TransferView` in `observer/static/transfer.js`. It already renders complete static board frames, action timelines and recorded outcomes. The presentation contract is `lorcana-concept-replay/1`; no model or engine needs to run on the Pro or in an HTTP request.

## Exact prepared files

- `reporting/recorded_games_export.py`: metadata-only selector/publisher; no engine/model/subprocess imports or invocation. Run it on Air because its inputs stay on Air.
- `reporting/replay_tool/src/main.rs`: unchanged existing concept-replay helper source from `meta-transfer-20261125/concepts/replay_tool/src/main.rs`.
- `reporting/replay_tool/Cargo.toml`: isolated package with engine/planner dependencies pointing to already-bound `worktrees/argon-full-policy-20261128`. No build or change in that worktree is performed by preparation.
- `reporting/observer_draft/recorded_games.py`: static presentation reader, not installed.
- `reporting/observer_draft/INTEGRATION.md`: future minimal allowlist/index hooks, not applied.

## Deterministic selection

Select only the immutable current R5 selection's actual evaluation games against accepted G8. Use a complete validated selected-candidate development batch (384 games) or complete gate (4,032 games), named explicitly. Within that scope, choose the lowest native game ID independently among candidate wins and candidate losses. File/line ordering breaks ties; duplicate game IDs are rejected. This is a reproducible order, not the first wall-clock completion or a strategic nomination. If an outcome is absent, record that absence; never substitute another model/run.

The exporter checks the selected candidate's header/weight identities against native role A, G8 as role B, self-critic and G8 opening delegates. It preserves physical `a_seat`, `winner` and `winner_side` mappings. It requires complete verified records and source hashes bound by the validated score report, plus its completed knowledge audit. Selected records retain actual setup/decks/moves; cloned task lookup IDs are changed solely to match native evaluation IDs. No move, deal, seed or result is changed.

## Air-only future commands, after root approval

From the lab directory, select a new bundle once a complete score and immutable selection exist:

    python3 planner/runs/argon-expert-selfplay-20261128/reporting/recorded_games_export.py select --scope gate --out planner/runs/argon-expert-selfplay-20261128/reporting/actual-games-gate

The new bundle contains `manifest.json`, `tasks.jsonl`, and `records.jsonl`. Keep it on Air. No replay or inference is performed by this command.

Root may separately approve an Air build of the existing helper in its isolated target directory:

    CARGO_TARGET_DIR=planner/runs/argon-expert-selfplay-20261128/reporting/replay-tool-target cargo build --release --locked --manifest-path planner/runs/argon-expert-selfplay-20261128/reporting/replay_tool/Cargo.toml

Expected binary:

    planner/runs/argon-expert-selfplay-20261128/reporting/replay-tool-target/release/concept-replay-report

Its exact replay-only invocation takes only these three flags:

    <approved-helper> --tasks <bundle>/tasks.jsonl --records <bundle>/records.jsonl --out <bundle>/raw-traces.jsonl

Do not pass encoder, baseline, candidate or requests arguments. In the unchanged source, model loading is inside optional `--baseline`/`--candidate` maps; without them neither model loader runs. Decision search is called only for optional requests, whose default is empty. This invocation performs legal engine replay and public-frame construction on Air, with no model weights or search. The old d28 helper binary is not assumed compatible or approved for R5.

## Required root approval metadata

Before publication, create an actual approved JSON record outside active inputs with:

- format `lorcana-recorded-game-replay-approval/1`, run `argon-expert-selfplay-20261128`, approved true;
- `helper`: actual executable `{path, sha256}`;
- `core_runtime_binding`: reviewed actual `{path, sha256}` binding the replay source/core to the evaluated runtime;
- `evaluated_engine`: exact native game engine identity from the bundle;
- `replay_engine`: exact identity returned by the approved replay helper;
- `model_arguments: []` and `search_arguments: []`.

Different Git identity stamps never receive implicit approval: root must review the actual source/core/executable binding. No approval or identity is fabricated by this preparation.

Publish after that approved helper has produced exact verified traces:

    python3 planner/runs/argon-expert-selfplay-20261128/reporting/recorded_games_export.py publish --bundle <bundle> --traces <bundle>/raw-traces.jsonl --approval <actual-approved-json>

This metadata-only step validates unchanged source hashes, exact original moves/outcomes, complete trace coverage and the approved replay identity. It writes `observer/recorded-games.json` and at most two `observer/replays/esg28-<20hex>.json` files. Opponent hidden hand/deck order is excluded; mulligan and private-choice labels are generalized. The timeline is the candidate's actual game, never an older G8 source window or a counterfactual continuation.

## Mirror and existing-site API

Mirror only final `observer/recorded-games.json` and its listed static replay JSON files to Pro. Keep raw native games, tasks, bundles and raw traces on Air. Static files contain selected model/selection hashes, native source hashes and recorded outcomes; they make no learned-combo, superior-decision or new-strength claim.

After root approves the separate staged hooks, the existing APIs are:

- `/api/moments?run=argon-expert-selfplay-20261128`
- `/api/moment?id=esg28-<20hex>`
- `/?run=argon-expert-selfplay-20261128&view=watch&moment=esg28-<20hex>`

No new renderer, site, autoplay search, model loading, replay computation on Pro, training feedback, checkpoint selection or promotion is added. This exporter never overwrites an earlier artifact. A development illustration remains development evidence; a gate-game illustration remains one recorded outcome rather than a skill measurement.
