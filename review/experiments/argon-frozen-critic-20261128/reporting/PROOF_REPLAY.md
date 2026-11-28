# One prepared R6 development replay

Prepared source and stored evidence only. No helper, replay, inference, tests or service operation has run. Nothing is published. Execute on Air only after the current gate reaches a natural boundary and root explicitly approves.

The fixed selector takes the lexicographically first shared proof case where G8's unguarded search is outside the known certified set, the candidate is inside, both guarded players are inside, and G8's literal unguarded move is `EndTurn`. There are 41 cases before the EndTurn filter and 2 after it. The selected case is **arp28-193280000060-126**, Ruby/Sapphire, game 193280000060, ply 126, mover 0.

At the exact same legitimate state/seed, stored G8 64-simulation search selects `EndTurn` (index 10); the unchanged pass12 actor with the original G8 critic selects `Quest(2)` (index 7). The known certified set is [7]. Both guarded players already select that quest. The original G8 source game also played index 7. This is a before-guard development diagnostic, not an additional deployed win, raw-network comparison, learned combo or independent strength proof.

`proof-case-evidence.json` binds the actual probe rows/run identities, fixed case/manifest and current R6 selection by SHA-256. All non-actor probe identity fields match, including original G8 critic/openers and 64 simulations. No model file is read. Card name/board are deliberately deferred to legal replay, rather than guessed from slot 2.

## Conditional Air commands

From the lab directory, first copy the unchanged original complete task and recorded game into a one-game bundle:

```sh
python3 planner/runs/argon-frozen-critic-20261128/reporting/proof_replay_export.py select --out planner/runs/argon-frozen-critic-20261128/reporting/proof-replay-001
```

This verifies pinned source files and exact source line 17. It stops if the actual source does not end at ply 126 with legal index 7 and mover 0 winning. It does not splice a new move, branch or candidate continuation into the source.

Reuse the already-prepared unchanged model-free helper source at:

`planner/runs/argon-expert-selfplay-20261128/reporting/replay_tool/src/main.rs`

Source SHA-256: `a364009138dd8965f0bb3ff866f2ea68a012378758807e84001c025f8561c6dc`.

Its Cargo manifest points to the already-bound W2 engine/planner source in `worktrees/argon-full-policy-20261128`; no change to that source is required. Root must review the actual core/runtime binding. Do not assume an old helper binary is compatible because it has the same name.

Only if an approved compatible helper does not already exist, build the existing source on Air in an isolated target, one compiler job:

```sh
CARGO_TARGET_DIR=planner/runs/argon-frozen-critic-20261128/reporting/replay-tool-target cargo build --release --locked -j 1 --manifest-path planner/runs/argon-expert-selfplay-20261128/reporting/replay_tool/Cargo.toml
```

Expected new binary: `planner/runs/argon-frozen-critic-20261128/reporting/replay-tool-target/release/concept-replay-report`.

Run the approved helper with exactly the replay flags (replace the helper token with the reviewed path):

```sh
<approved-helper> --tasks planner/runs/argon-frozen-critic-20261128/reporting/proof-replay-001/tasks.jsonl --records planner/runs/argon-frozen-critic-20261128/reporting/proof-replay-001/records.jsonl --out planner/runs/argon-frozen-critic-20261128/reporting/proof-replay-001/raw-traces.jsonl
```

Omit `--encoder`, `--baseline`, `--candidate`, and `--requests`. In the unchanged helper, model loading is inside the optional baseline/candidate maps. Search is called only for requested comparisons; requests default empty. This invocation legally replays stored moves, validates final winner/turn count, and builds perspective-safe board views without model loading or search. Raw traces include the full private original source: they stay on Air.

After root records actual approval metadata, extract only the before/after quest frames, public quest action and stored comparison:

```sh
python3 planner/runs/argon-frozen-critic-20261128/reporting/proof_replay_export.py extract --bundle planner/runs/argon-frozen-critic-20261128/reporting/proof-replay-001 --traces planner/runs/argon-frozen-critic-20261128/reporting/proof-replay-001/raw-traces.jsonl --approval <actual-root-approval.json>
```

Approval must have format `lorcana-proof-replay-approval/1`, run `argon-frozen-critic-20261128`, approved true, actual `helper` and `core_runtime_binding` file `{path,sha256}` entries, exact `replay_engine` identity, and empty `model_arguments`/`search_arguments`. It is not fabricated here.

The output is `proof-replay-001/prepared-example.json`, containing the actual quest card name, public board and mover-visible hand from verified frames. It rejects non-quest/mismatched legality, missing frames or a final lore count below 20. It contains no opponent hidden hand/deck order and no full original record. It carries explicit scope/limitations, with live publication false.

Mirror only that small prepared artifact and approval metadata for root review. No observer allowlist/index, route, active input or renderer has been changed. Existing `TransferView` can render the same frames/actions after a separately reviewed small adapter; no Pro replay computation is needed.
