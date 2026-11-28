# Lorcana CardNet — independent review snapshot

Rust neural-network code, game simulator, training pipeline and the accepted
**G8 checkpoint**, published for independent review of a learning plateau.

**The latest training repairs have not produced an accepted replacement for G8.**
This repository preserves the code and known issues under discussion. It is not
a claim of tournament-level play or successful metagame discovery.

## Start here

| What to inspect | Source |
|---|---|
| Architecture, forward pass, loss and gradients | [cardnet/model.rs](crates/planner/src/cardnet/model.rs) |
| Structured card meanings and shared reader | [parts.rs](crates/planner/src/cardnet/parts.rs), [tokens.rs](crates/planner/src/cardnet/tokens.rs) |
| Player observation and legal-action encoding | [obs.rs](crates/planner/src/cardnet/obs.rs), [cardnet_pilot.rs](crates/planner/src/cardnet_pilot.rs) |
| General training and record validation | [cardnet_train.rs](crates/planner/src/cardnet_train.rs) |
| Search integration and separate value/mulligan models | [az.rs](crates/planner/src/az.rs) |
| Student-trajectory/deep-teacher collection | [az_onpolicy_teacher.rs](crates/planner/src/bin/az_onpolicy_teacher.rs) |
| Current v1 actor fitter and preservation checks | [chain_onpolicy_fit.rs](crates/planner/src/bin/chain_onpolicy_fit.rs) |
| Failed 50/50 correction–rehearsal experiment | [chain_correction_fit.rs](crates/planner/src/bin/chain_correction_fit.rs) |
| Accepted weights and matching encoder | [checkpoints/g8](checkpoints/g8) |
| Design and known training-contract issues | [CARDNET.md](docs/CARDNET.md), [contract review](docs/TRAINING_CONTRACT_REVIEW.md) |

The network reads structured card facts, observable game state, remembered
legitimate information and legal moves. It supplies policy priors and position
values to a knowledge-safe search. Actor-repair experiments use a separately
frozen G8 critic and G8 mulligan model. Loading their actor alone would not
reproduce that composed player.

## Questions for independent review

1. Are observations, action identities, targets and gradients aligned end to end?
2. Why can fitting improve teacher loss while action rankings or game strength
   fail to improve? Are alias classes, sampling and update objectives appropriate?
3. Does the shared card representation support learning interactions across
   cards and decks? Where does useful information or structure disappear?
4. Does deployed search preserve useful policy changes, and are its value and
   opening-model interfaces correct?
5. Are the comparisons, data splits and claimed results justified by the artifacts?

The earlier correction trial sampled 2,680 corrections and 76,115 rehearsal
examples as equal halves of each batch. A correction therefore received about
28.4 times the expected exposure of a rehearsal record. It fitted corrections
but lost agreement with G8 elsewhere and scored 48.49% against G8 in 4,032 fresh
games. The current v1 fitter instead samples all training states uniformly and
checks development retention. It still has the documented contract issues;
those have not been silently removed from this review snapshot.

## Build and load G8

Rust **1.100.0** and Python 3 are used by the review workflow. Vendored
dependencies allow the Rust build to run without registry access after
installing Rust.

```sh
python3 tools/review.py verify
cargo build --profile planner --locked --offline -p lorcana-planner \
  --bin eval_games --bin cardnet_train --bin az_selfplay \
  --bin az_onpolicy_teacher --bin chain_onpolicy_fit --bin chain_correction_fit
python3 tools/review.py check
```

The last command loads actual G8 with explicit G8 value and mulligan delegates
and plays **zero games**. Accepted G8 weight SHA256:

```text
c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab
```

## Run the pipeline explicitly

These commands use CPU and can take time. They are separate operations: fitting
does not start automatically after collection, and evaluation never promotes a
checkpoint.

```sh
# G8 at 64 simulations makes actual moves. Independent G8 at 1,024 simulations
# labels the same pre-action states. Source decks stay unchanged.
python3 tools/review.py collect --out runs/student-data --workers 4

# Uniform sampling and the documented v1 development-preservation rule.
python3 tools/review.py fit --source runs/student-data --out runs/candidate --threads 2

# Reproduce the fixed-meta evaluation schedule.
python3 tools/review.py make-tasks --phase gate --out runs/tasks/gate.jsonl

# Only run if fitting exported runs/candidate/net.json.
# The candidate supplies policy; G8 supplies its critic and mulligans.
python3 tools/review.py evaluate --candidate runs/candidate/net.json \
  --tasks runs/tasks/gate.jsonl --out runs/evaluation --workers 4
```

Use `--bin-dir target/release` before the subcommand if building with
`--release` instead of `--profile planner`. Native source/help documents
additional flags. Each output directory records runtime identities, settings,
outcomes and replay checks.

## Data and interpretation

- This is a **meta-informed player-training phase** using supplied tournament
  decks. Deck mutation/search are paused. Discovering strong new decks remains
  future work.
- The bundled 288-game schedule and source bank span 12 ink pairs.
  Amber/Sapphire, Amethyst/Emerald and Ruby/Steel are excluded from this phase's
  fresh training/gates. G8 previously encountered all 15 pairs, so this is not
  a claim of completely unseen-pair transfer.
- Mulligans remain supplied by frozen G8; this actor fit does not train a new
  mulligan policy. Simulator rule coverage and policy competence are separate.
- [Host-operation sources](review/host-operations) are included for inspection
  and retain their original local paths. They are not portable entry points.
  Historical documents elsewhere in the tree are dated context, not current
  acceptance claims.
- Full original training/game corpora are not bundled. The provided bank,
  schedule, checkpoint and native pipeline let reviewers generate new records.
  Published schedules are reproducibility fixtures, not a secret final benchmark.

See [review notes and provenance](review/README.md),
[the pinned plan](docs/ONPOLICY_REPAIR.md) and [attribution](ATTRIBUTION.md).
Publication uses an isolated snapshot and does not modify or restart the live
training system.
