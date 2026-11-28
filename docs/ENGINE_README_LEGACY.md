# Lorcana rules engine (audit package)

This tree is the rules engine and the `lorcana-guest/1` adapter, without a player. It is meant for inspecting move generation, card effects, and protocol reconstruction. It does not search, score positions, or build decks.

`lorcana-guest` still speaks the referee protocol. On every `decide` it answers with the **first action id** in the offered list. On `mulligan` it keeps the whole hand (`put_back: []`). `LORCANA_SELF_CHECK=1` still diffs our legal moves against the referee and writes one JSON object per mismatch to stderr. That diff is not used to pick the action.

## Toolchain

Rust **1.83.0** (`rustc 1.83.0`, `cargo 1.83.0`). `rust-toolchain.toml` pins that channel for rustup.

## Build offline

Dependencies are in `vendor/`. From this directory:

```
cargo build --release --offline
cargo test --offline
```

The guest binary is `target/release/lorcana-guest`. It reads JSON lines on stdin and writes one JSON line per reply on stdout. Card data (`data/cards.json` and `data/executable.min.json`) is compiled into the binary.

`tools/summarize_mismatches.py` counts `type: self_check` lines from a stderr log.

## What is in the tree

- `crates/engine` — game state, zones, combat, ink, the lab-program interpreter, and legal-move generation.
- `crates/guest` — protocol parsing, visible-state reconstruction (`restricted`, `lasting_effects`, `global_effects`, `payment`), semantic action normalization, and self-check.
- `crates/engine/tests` and `crates/guest/tests` — rules, program, restriction, and protocol-replay tests. Fixtures include `data/guest-protocol-sample.jsonl` and `crates/guest/tests/fixtures/crash-input-g0021.jsonl`.

The mulligan *procedure* (putting chosen cards on the bottom and drawing back to seven) is part of the rules engine. This package has no mulligan *policy*.

`Game::determinize` only reshuffles hidden zones to a fixed size. `Game::observe` writes a numeric view of lore, ink, and the board. Neither function scores a move.
