# Eight-hour local training campaign

The user authorized this computer's compute for about eight hours on November 15,
2026. `training_campaign.py` trains independent PPS, Voyager, neural and
Switch-style agents using the pinned 1,227-card Core catalog. It supplies no
external game engines, tournament decks, card recipes or preferred curves.
Paid API spend and GPU-rental spend are zero. The model weights were already
cached locally. The phone server and tunnel are not restarted.

Run `python3 training_status.py` from this directory for current progress, or use
`--json` for a machine-readable report. The current output directory, supervisor
PID and absolute stop deadline are recorded in
`output/experiments/active-training.json`. The display may sleep; a process-bound
idle-sleep assertion keeps training alive and is released during cleanup.

Each numerical track has its own process, population, generated opponents, RNG,
training episodes and checkpoints. Switch uses a loopback-only local Qwen3-4B
model server. Neural training updates policy/value weights from completed
win/loss outcomes. PPS mutates and selects strategy programs and decks. Voyager
builds a validated skill library from its own wins. Switch learns through its own
outcome memory and deck archive; it does not train the language model's weights.
Unresolved games receive no outcome reward or deck-fitness credit.

At 128 completed games per numerical track and two completed Switch games,
checkpoints are frozen for a rotating 148-slot evaluation: initial/trained pilots
on a common legal deck, initial/trained builders under one labeled reference
pilot, own combined pairs, and the full trained 4×4 cross-swap. Seats are swapped,
shuffle blocks are fresh and permanently reserved, every cell has its own
allowance, and incomplete games remain explicit. Numerical workers continue
training independently while evaluation runs. No evaluation results reach them.

A downstream audit automatically nominates card pairs from up to 16 saved own
training wins. It tests both cards, each removed separately, and both removed,
using two legal replacement sets across eight fresh shuffle seeds and both
starting roles. This is up to 256 games for two pairs. Every action sequence is
legally replayed. Effects are conditional on the substitutions and frozen pilot;
co-occurrence or a positive estimate alone does not establish a rules combo.

After the first evaluation and audit, all tracks continue learning. The final
hour is reserved for a second independently seeded frozen comparison and audit
while numerical training continues. Reports mark any deadline truncation. The
whole campaign has one absolute eight-hour deadline; model requests and games
are clamped to it and the model server and workers are stopped during cleanup.
The root supervisor handles SIGTERM/SIGHUP through this cleanup path.

To request a clean early stop, create the `STOP` file in the active output
folder. It is checked between training games; SIGTERM to the recorded supervisor
PID requests immediate cleanup. Checkpoints are atomic, periodically saved and
contain enough own-training state to resume. Do not edit executable source files
while the campaign runs: source-hash checks stop workers if they change.

The output folder contains source/catalog archives and hashes, each track's
initial/frozen/current checkpoints, progress, resource records, bounded private
training episodes, game ledgers, `training-evaluation.json`,
`interaction-audit/report.json`, and later `final-evaluation/` reports. Training
wins and simulator validation are not evidence of meta-deck recovery. Independent
rules review, broader held-out opponents and stronger statistical evidence remain
necessary for that claim.

## Versioned continuation

The first run completed its comparison and 256-game reference-opponent ablation,
then stopped cleanly for a training-side selection fix. The active run is now
`overnight-20261115-r2`; the original 11:26 Eastern deadline is retained. Existing
weights, skills, own outcomes and RNG are carried forward. New warmup gates
require 128 additional numerical outcomes and two additional Switch outcomes.
The continuation's `initial` evaluation baseline means that migrated checkpoint.

Candidate selection now requires repeated completed trials and regular incumbent
retests. The prior single-lucky-win lock is covered by regression tests and has
already been displaced in live PPS training. Neural archive rows now accumulate
multiple trials rather than staying at 1/1. The full suite has 894 passing tests.

The first measured round did not demonstrate pilot improvement or a winning
interaction. Both original ablations hit an all-loss floor against the reference.
The continuation therefore records a separate, exploratory own-history opponent
condition for interaction sensitivity; the original reference results remain
untouched. No held-out outcome updates any learner or training fitness.
