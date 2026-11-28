# R6 archived frozen-G8 probe binding

Source preparation only. This changes no model, corpus, native executable or R5 artifact. Root must review the binding, resource declarations and explicit commands before R6 runs.

Use the actual Air executable `argon-repair-20261128/bin/chain_repair_probe`, SHA256 `edefa35500f58fd30f0bc3d57163024c8ab554a777725162fe980facaeb32764`. Operator checked this executable directly. Its frozen source is `worktrees/argon-repair-20261128/crates/planner/src/bin/chain_repair_probe.rs`, SHA256 `113794e70ad92a3abcd88868b3e939aabe7ac90cfc81d7f7f5c3e6585e1eb083`. The same source bytes are also in the later private worktree; that does not authorize rebuilding or substituting a different executable.

`argon-repair-20261128/inputs/source-manifest.json`, SHA256 `295aae454112a7e33bc08028527b0100ecd543e43737af826126a7e985f3c29c`, covers all 770 original files, including the probe, model loader, V6 move/observation features and CNR5. The unchanged R5 source/core validator establishes byte-for-byte coverage of those files in the reviewed later source. The R6 extension checks that exact manifest and probe source; it does not dismiss different actual engine identities as interchangeable.

The archived probe's `configured()` explicitly binds G8 as critic and opening model while leaving the named actor unchanged. Its runtime headers say `critic=originalG8`, 64 simulations, known1, cpuct .75/fpu .2, no noise, guard1024/depth32. Historical complete G8 and original-V6 controls retain actual executable, command, raw engine and all179 fixed case rows. Their case IDs, scores and row contracts are checked with the unchanged R3 validator. The old probe's engine ID equals the frozen R1 game engine ID. The SELF-critic R4/R5 probe cannot substitute.

The ABI check is source-byte evidence plus actual archived V4-G8/V6 controls, not an inference from a binary filename. Every current R6 probe additionally verifies all179 source payloads, legal mappings, model/encoder hashes and the actual frozen-critic settings. All three actors must still pass the unchanged R5 generic-fit provenance checks. No new network or architecture is admitted.

New module `jobs/frozen_probe.py` exposes the unchanged R3 validator as `S`, its model/case helpers and constants, the same ten-argument `read_probe_group`, and `runtime_core_binding(path,game_runtime,probe_common,graph_sha256,command)`. It first validates the R5 binding in its original SELF contract **without passing frozen modes**, then separately validates the R6 extension and actual frozen-critic game/probe identities.

Metadata-only CLI:

```text
frozen_probe.py prepare-binding
frozen_probe.py prepare --net ACTOR.json --command NEW_COMMAND.json --native-out NEW_NATIVE_DIR --resource R5_PREPARED_REQUEST/resource.json --stage UNIQUE_STAGE
```

An explicitly approved supervisor job may later run:

```text
frozen_probe.py eval --command PINNED_COMMAND.json --out NEW_WRAPPER_DIR
```

The prepared command has standard `lorcana-argon-native-command/1` format; successful wrapper output remains `lorcana-argon-native-stage/1`, so the tested R3 parser reads it. Inputs include exact models/sidecars, encoder, old source CNR/game files, fixed case parents and complete core-binding refs. It records the actual native command and same-group supervision provenance.

Each of the five full179-case probes has one immutable 10-second outer resource declaration (`category=development`), an eight-second native budget and nine-second in-process wrapper deadline. `BudgetJob` uses the SAME R5 root/ledger and `r5-r6-*` IDs. Actual metadata, failed work and native time count; no reset or quiet budget expansion. Incomplete probes never qualify. No jobs, tests, builds or inference are launched by preparation.
