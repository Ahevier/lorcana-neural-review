> **WORK IN PROGRESS — captured public-effects repair, not a validated build.**
> This branch includes the active generic effect/target observation and training-record
> changes. Integration and Air verification were not completed by this publication.
> G8 remains accepted. See [the committed review snapshot](https://github.com/Ahevier/lorcana-neural-review/tree/main)
> for the completed source base, and [capture details](review/WIP_SNAPSHOT.json)
> for exact file hashes and time. The main chat continues independently.

# Lorcana CardNet — current independent-review snapshot

Rust neural network, rules engine, training pipeline, accepted **G8 checkpoint**,
lab and dashboard source, and the completed repair experiments through
**November 28, 2026**. This updates the original `b21bc07` review.

**G8 remains the accepted bot. No subsequent candidate has qualified as its
replacement. Deck mutations and automatic long training remain off.**

## What is current

| Work | Where to look |
|---|---|
| Current committed Rust engine and neural pipeline | [`crates/`](crates/), source base `c8d4d4ab113e85fdf4c1246c605a494d916ab531` |
| Corrected action participants, play methods and choice semantics | [`MOVES_V6.md`](docs/MOVES_V6.md), [`cardnet_v6.rs`](crates/planner/tests/cardnet_v6.rs) |
| Corrected semantic training labels and bounded fitter | [`chain_repair_data.rs`](crates/planner/src/bin/chain_repair_data.rs), [`chain_onpolicy_fit_v3.rs`](crates/planner/src/bin/chain_onpolicy_fit_v3.rs) |
| Full-policy teacher collection, roundtrip assembly and fitting | [`chain_full_policy_data.rs`](crates/planner/src/bin/chain_full_policy_data.rs), [`chain_full_policy_assemble_v2.rs`](crates/planner/src/bin/chain_full_policy_assemble_v2.rs), [`chain_full_policy_fit.rs`](crates/planner/src/bin/chain_full_policy_fit.rs) |
| Accepted network and matching encoder | [`checkpoints/g8/`](checkpoints/g8/) |
| Completed experiments, saved candidate weights, plans and results | [`review/experiments/`](review/experiments/) |
| Latest weight-shrinkage control | [`report`](review/experiments/argon-no-weight-decay-20261128/REPORT.md) |
| Reproduced public-effect input omission | [`diagnosis`](review/experiments/argon-input-path-diagnosis-20261128/REPORT.md), [`fixture source`](review/experiments/argon-input-path-diagnosis-20261128/tool-v2/src/main.rs) |
| Python engine, ontology, deck and training utilities | [`lab/`](lab/) |
| Dashboard source | [`lab/observer/`](lab/observer/) |
| Offline/native play site and adapters | [`lab/planner/`](lab/planner/) |
| Air job orchestration, for inspection | [`review/host-operations/air-current/`](review/host-operations/air-current/) |
| Exact source/file capture and experiment index | [`review/current-update.json`](review/current-update.json) |

The unfinished generic public-effects repair is published separately on
[`wip/public-effects-20261128`](https://github.com/Ahevier/lorcana-neural-review/tree/wip/public-effects-20261128).
That branch is a captured work in progress, not a validated build or a stronger
model. Publication does not stop, edit, or restart the active repair on the Air.

## Important findings

The latest no-weight-decay candidate scored **184–200 (47.9%)** against G8 on
384 development games and produced `no_candidate`. Those reused development
games are not a fresh qualification result. The full report preserves the
protocol, uncertainty and failed attempt.

A separate model-free fixture proved an actual input omission: after three
Next Stop, Olympus casts target A/B/A versus A/B/B, the complete old neural
observations and action features are identical, but the same legal challenge
ends at **20 versus 19 lore**. This establishes missing information about active
effects and their targets; it does not establish how much of the overall
learning plateau that omission explains. The generic repair is still in progress.

The earlier v1 collector/fitter and their review documents remain available for
historical reproduction. Their commands in
[`review/archive/README-b21bc07.md`](review/archive/README-b21bc07.md) are **historical**,
not the current repair protocol. In particular, `tools/review.py collect/fit`
reproduces that older v1 workflow. Use the current native binary contracts and
the corresponding dated experiment plan when inspecting later work.

## Build and verify

This snapshot uses Rust **1.100.0** with vendored dependencies. These are manual
review commands; publication itself runs no local training or gameplay.

```sh
python3 tools/review.py verify
cargo check --locked --offline -p lorcana-engine -p lorcana-planner --all-targets
cargo build --profile planner --locked --offline -p lorcana-planner \
  --bin eval_games --bin cardnet_train --bin az_selfplay \
  --bin cardnet_migrate_v6 --bin chain_repair_data --bin chain_onpolicy_fit_v3 \
  --bin chain_full_policy_data --bin chain_full_policy_assemble_v2 --bin chain_full_policy_fit
python3 tools/review.py check
```

The last command loads G8 with explicit G8 critic and mulligan delegates and
plays zero games. The original G8 weights remain byte-for-byte:

```text
c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab
```

Historical integration tests may require lab-only fixtures. Packaged Python/UI
and host-operation sources are captured for review and may retain local paths;
this is not a claim that every archived script runs standalone from this layout.
Saved experimental models are rejected/development candidates, never accepted bots.

Raw game/training corpora, card artwork, compiled executables, caches, credentials,
live service state and external guest strategy are not included. The supplied
meta decklists remain unchanged. Reports are evidence from their dated runs,
not a claim of tournament-level play or successful meta discovery.
