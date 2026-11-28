# Independent deckbuilding and piloting experiments

The agreed objective is winning with decks and pilots each system constructs and
improves itself. Deckbuilding is a primary measured output. The allowed inputs
are the legal card definitions/text, official rules and the system's own generated
experience. No tournament decklists, recipes, preferred cards or recommended
curves are supplied. Pretrained prior knowledge is acceptable; the claim is
**independent discovery without supplied strategy guidance**, not an absolute
absence of prior knowledge. No existing game engine is consulted or integrated.

The pinned two-player Core catalog has 1,227 complete card implementations.
Compilation and regression coverage do not constitute independent rules
certification. The separate meta-recovery benchmark remains gated.

## Shared experimental boundary

`experiment_core.py` supplies a copied public observation, the acting player's
hand, public current stats and keywords, actor-visible history and finite legal
actions. Pilots choose an index; they never receive Engine/State, the hidden game
seed, opposing hand or deck order. Card definitions and the pilot's own deck
composition are supplied separately. There is no truth-state simulation tool.

The runner validates the returned index and action, records completed/unresolved/
error results, and enforces action, turn, wall, CPU and decision limits. A default
API ledger authorizes zero paid calls. JSON checkpoints contain trusted private
replay inputs and pilot snapshots, bound to catalog and source hashes; they are
not exposed to another pilot. Restore replays legal engine actions and restores
pilot RNG state. No unsafe pickle or arbitrary program execution is used.

`experiment_features.py` encodes public numerical facts and executable card
semantics without supplied preference weights. Uniform legal sampling and
mutation use the entire eligible pool and construction rules. Fresh proposals
allow all legal ink combinations; there is no recommended mana curve or card
package. The current pilot proposer uses 60-card decks, although the engine also
supports larger legal decks.

## Four tracks

| Track | Deck proposal | Pilot update | Current limitation |
| --- | --- | --- | --- |
| Switch-style harness | A decision model selects among legal neutral mutations of its own deck, with its own outcome memory | Local model chooses finite legal actions; completed outcomes update episodic memory and deck archive | Harness adaptation; no model weight training or hidden-state planning |
| PPS | Joint populations of decks and bounded, whitelisted executable JSON scoring programs | Mutate/select programs from actual completed win outcomes | Small local DSL adaptation; no coding-agent sketching or faithful paper replication |
| Voyager-style discovery | Deck mutations may support cards found in its own winning skills | Retain observed legal 2–4-action sequences, retrieve by public preconditions and check every continuation against legal choices | Observed legal skills are not proved combos; no LLM code generator or automatic curriculum yet |
| Neural self-play | Outer archive and mutation of its own decks | Randomly initialized small policy network and learned value baseline, updated from terminal win/loss; historical own pilots as opponents | Small NumPy policy-gradient prototype, not a demonstrated strong player |

The Switch-style implementation follows the finite-choice interface described by
[Switch](https://github.com/osolmaz/switch); it does not vendor the framework or a
game implementation. PPS is informed by the [program search paper](https://arxiv.org/abs/2609.24025),
and the skill-library condition adapts the idea described by [Voyager](https://voyager.minedojo.org/).
The neural update uses [vanilla policy-gradient principles](https://spinningup.openai.com/en/latest/algorithms/vpg.html).
These labels identify experimental families, not claims of faithful replication.

Each track keeps its own population/archive and player checkpoints. Initial
numerical policies are neutral or random. A uniform control and the track's own
historical opponents supply training games. The handcrafted legacy heuristic is
used only as a labeled evaluation reference. No cross-track experience is shared
during training. Cross-swap evaluation happens after checkpoints are frozen and
does not feed its results back into any track.

## Evaluation before larger training

`experiment_eval.py` measures four views of each checkpoint:

1. All pilots play a common independently generated legal deck bank.
2. One shared reference pilot plays every builder's discovered decks. Its bias
   is explicitly acknowledged.
3. Each system plays its own deck; this is the diagonal of the cross-swap matrix.
4. Every pilot plays every builder's deck against common opponents.

It uses held-out shuffle blocks, swaps the candidate's starting seat, supports
historical opponents and reports matchup profiles. Reports distinguish scheduled
attempts, completed games, unresolved games and errors. Conservative win rate
counts incomplete/error attempts as nonwins; completed-only win rate is also
reported. Uncertainty uses paired generator-seed blocks. One/two blocks are
instrumentation data, not a sufficiently powered strength comparison.

Training records and evaluator reports are separate. A later checkpoint needs
fresh evaluation shuffle blocks; do not tune from this pilot's evaluation and
then reuse it as a confirmatory holdout. A wider independent tournament reference
sample and external rules review are still required for a meta-recovery claim.

## Bounded local pilot

The first budget is zero paid API spend and no model download or GPU rental:

- At most eight games per numerical track, each track capped at120s wall/CPU.
- One Switch model game, at most128 local model calls and180s model wall time.
- A frozen four-by-four evaluation over two seed blocks and two opponents, at
  most200 scheduled slots and120s coordinator wall/CPU. Budget-skipped slots
  remain explicit unresolved attempts; they are not quietly dropped.
- Individual matches also have action/turn/time caps. There is no fallback
  strategy when a model is missing or its budget expires.

The local model client accepts only loopback HTTP. Frozen clones share one
service budget rather than resetting its counters. It records actual token
counts and request wall time. No competitive-training cost extrapolation is made.

Install optional numerical dependencies if needed:

```sh
python3 -m pip install -r requirements-experiments.txt
```

Run the zero-paid campaign with an already-running local llama.cpp model server:

```sh
python3 four_tracks.py --local-url http://127.0.0.1:LOCAL_PORT --model-identity MODEL_AND_WEIGHT_HASH
```

Without `--local-url`, the Switch track is explicitly budget-unresolved; a fake
model is never silently substituted. Use a new output directory and seed for
later experiments. The actual first local model identity, source hashes,
checkpoints, budgets and results are in `output/experiments/local-pilot-20261115/`.
Raw replay files are marked trusted-runner-private; public evaluator summaries
omit hands, traces and private checkpoint contents.

All pilots currently keep the initial seven cards. Learned mulligans and bounded
hidden-information lookahead are future interface extensions. Small self-play
wins, distinct lists and stored sequences establish none of competitive strength,
different strategies, first-principles combo proof or metagame recovery. Suspected
combos require interventions/ablations and replay validation. Style-guided
conditions (speed, pressure, resilience, economy and milling), quality-diversity
archives and later cross-track sharing are separately labeled future conditions.

The phone server/tunnel is left untouched. It loads a catalog at startup and may
still use its older pinned snapshot; restarting it to load new engine code clears
in-memory games and should be coordinated with the user.

## First pilot outcome (2026-11-15)

The full repository suite passed 823 unique tests in 132.233 seconds. The pinned
Core catalog and engine implementation hashes are unchanged. The four prototypes,
public observation boundary, checkpoint replay and four-by-four evaluator are
implemented; improvement in playing strength has not been established.

| Training track | Completed | Unresolved | Errors |
| --- | ---: | ---: | ---: |
| PPS | 8 | 0 | 0 |
| Voyager | 3 | 5 | 0 |
| Neural | 8 | 0 | 0 |
| Switch, original attempt | 0 | 0 | 1 |

The original Switch deck proposal exceeded the local server's 8K context. A
16K-context retry, using the remaining original inference allowance, constructed
a legal deck and played 43 actions over 13 turns. Its remaining time then expired;
no completed training outcome or learning update was recorded. The raw retry is
preserved as a TimeoutError. The current client now classifies request timeouts
as budget-unresolved and includes failed-request time; this correction is covered
by the final suite.

The evaluation scheduled 200 slots: 128 completed, 72 unresolved, zero errors.
Of the unresolved slots, 63 were skipped when the coordinator budget expired.
Some cells received no completed games, so this does not support ranking the
four tracks. The context-retry checkpoint was not tested on that used holdout.

Combined original and retry model usage was 64 local calls, 178.804 seconds of
model wall time and $0 paid spend. This wall measure includes intervals between
calls. No model weights were downloaded or GPU rented. Temporary model servers
were stopped; the phone server and tunnel were left untouched.

`output/experiments/local-pilot-20261115/verification.json` records the validation,
budgets and limitations. `executed-source/` and its manifest preserve the exact
source and catalog used before the timeout correction. Public evaluation results
remain separate from trusted-runner-private checkpoints and replays.

The next experimental gate is a completed Switch learning cycle and balanced
fresh-seed evaluation, followed by trained-versus-initial checkpoint comparisons
and separate deck-quality comparisons. Training-only Voyager turn-cap episodes
should be inspected before extending its run. These are learning and reliability
gates; independent rules review and a wider held-out tournament reference remain
prerequisites for a meta-recovery claim.

## Overnight campaign and selection correction (2026-11-15)

The user authorized this computer's local compute for about eight hours. The
original window is 03:26–11:26 Eastern. Active-run details are read from
`output/experiments/active-training.json`; the continuation is
`output/experiments/overnight-20261115-r2/`.

The first version completed 16,894 training games before a clean, checkpointed
stop: PPS 5,379, Voyager 3,376, neural 8,137, Switch 2. All completed with terminal
outcome updates, zero unresolved training games and zero training errors. One
unfinished Switch game at the stop supplied no reward or fitness update.

The frozen early comparison started all 148 planned games across 37 cells:
147 completed, one trained-Switch common-bank game reached its 120-second limit, zero
errors and zero budget-skipped cells. All initial and trained common-bank pilots
had zero wins in four games against the reference, and trained full cross-swaps
had zero wins in 64 games. These early checkpoints show no observed improvement;
two generator blocks and degenerate bootstrap intervals do not establish
statistical equivalence. Reference-pilot builder wins were neural 2→2, PPS 4→4,
Switch 2→2 and Voyager 1→0, each out of four. The comparison used 128 numerical
training outcomes and two Switch outcomes, not the later live checkpoints.

The automatic interaction audit completed 256 games and verified all 256 legal
replays. Two pairs, each supported by two distinct own winning episodes, were
examined under two exact ink/type/inkability/cost-matched replacement sets and
eight fresh seeds with both starting roles. Every learner game lost against the
reference. Both hypotheses are inconclusive: zero empirical interaction and a
zero-width bootstrap interval reflect an outcome floor, not proof of absent
synergy. The next condition probes own historical opponents for sensitivity,
with fresh seeds and a separately recorded opponent provenance. No ablation or
comparison result is sent to a learner.

A separate training-only audit found stale-incumbent selection. Neural mutation
parents and PPS/Voyager elites could retain a single 1/1 outcome indefinitely.
The correction uses four new completed trials per candidate; PPS/Voyager retest
all incumbents in equal-quota cohorts and break ties by seeded shuffle. Neural
search holds a challenger for repeated trials, uses bounded recent-outcome
fitness, retests unchanged incumbents and samples parents across the archive.
No card preferences, curves, intermediate rewards or tournament inputs were
introduced. Evidence is recorded in `VOYAGER_TRAINING_AUDIT.md`.

The continuation preserves own lifetime outcomes, policy weights, skills and RNG,
while honestly marking old aggregate measurements as unavailable for new-cohort
fitness. New evaluation baselines are the migrated continuation checkpoints,
not random initialization. Numerical freezing waits for 128 additional completed
games per track; Switch waits for two more. The persistent ledger allocates fresh
ranges, and deck-bank RNG includes the run namespace. The original 11:26 Eastern
stop time is unchanged. Source/catalog archives are separate for each version.
The current full repository suite passes 894 unique tests in 129.085 seconds;
engine and pinned Core catalog hashes remain unchanged. Paid spend remains $0.
