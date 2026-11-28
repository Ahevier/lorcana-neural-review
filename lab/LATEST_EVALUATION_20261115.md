# Frozen evaluation update, November 15

The new neural method has **not demonstrated an advantage over the legacy
control**. PPS and Voyager show improvements in piloting. Better deckbuilding
has not been established.

Snapshots were frozen at about **3:31 p.m. Eastern**, after roughly 1.8 hours
of the corrected continuation. Comparators are each track's already-trained
run-r2 starting checkpoint, not random initialization. No source, learner,
fitness, archive or training opponent was changed using these results.

## Direct neural-versus-legacy games

Both pilots received the same generated deck in each match. Two decks, 16 fresh
seed blocks and both starting roles produced **64/64 completed games**, with
zero errors or timeouts and no language-model calls.

| Pilot | Wins |
| --- | ---: |
| Legacy control | 37/64 |
| New neural | 27/64 |

The new neural win rate is 42.2%. Its 95% seed-block bootstrap interval is
**34.4%–50.0%**. The legacy control leads in this sample, but parity remains in
the interval. The new neural won 10/32 on one deck and 17/32 on the other;
these two decks do not represent the full metagame.

Canonical intervals use an exact calculation of the empirical block-bootstrap
distribution, not an exact frequentist confidence construction. The raw report's
Monte Carlo estimates are retained separately from that derived analysis.

## Common-opponent evaluation

The broad probe planned 1,472 slots across four numerical methods, common decks,
shared opponents, starting checkpoints, current checkpoints and builder/pilot
cross-swaps. **1,214 games completed; two hit per-game wall limits; 256 slots
were never played because the probe's 11.5-minute allowance ended.** There were
zero recorded errors. These administrative omissions are not bot losses.

The raw harness labels those 256 omissions `model_budget` and `started: true`
because it entered the runner wrapper before the wrapper denied the game. An
explicit correction annotation preserves the raw report and identifies them as
unplayed coordinator-budget slots. No model was called by this probe.

Against identical common opponents, the current neural pilots have exactly the
same 52 completed matchup keys: **new neural 26 wins, legacy 28 wins**. Each has
12 additional administratively unplayed slots. The prespecified conservative
all-64-slot neural-minus-control difference is −3.1 percentage points, with
95% paired interval **[−10.9, +6.3]**. A sensitivity check using six wholly
completed matched blocks likewise finds no clear difference: 25/48 versus 26/48.

Across six common deck assignments (the two generated decks plus four frozen
builder decks), both neural pilots scored 90 wins per 192 scheduled slots.
This is another comparison against shared opponents, not literal head-to-head.

The following sensitivity check uses only whole seed blocks where both starting
and current pilots completed every matched game. It confirms the direction of
the prespecified all-slot results. Rows can have different block subsets and
are **within-method comparisons, not a leaderboard**.

| Pilot | Starting checkpoint wins | Current wins | Interpretation |
| --- | ---: | ---: | --- |
| PPS | 1/40 | 11/40 | Improvement; paired 95% gain interval +17.5 to +32.5 points |
| Voyager | 9/48 | 22/48 | Improvement; paired 95% gain interval +18.8 to +35.4 points |
| New neural | 28/48 | 25/48 | No demonstrated gain; interval includes zero |
| Legacy control | 27/48 | 26/48 | Essentially flat; interval includes zero |

The all-scheduled-slot pilot gains agree: PPS +20.3 points [10.9, 29.7],
Voyager +21.9 [12.5, 31.3], neural −6.3 [−15.6, 4.7], control −1.6 [−4.7, 0].
These intervals include administrative nonwins and are limited benchmark evidence.
PPS still won only one completed reference-opponent game in this probe;
improvement from a weak starting point does not establish competitive strength.

Deck-only comparisons under the fixed reference pilot have gain intervals
including zero for all four methods. The new neural's own deck/pilot pair also
scored worse in this probe; the full report retains that result. There is no
demonstrated meta-deck recovery or novel combo here. Switch was excluded from
this on-demand comparison so its local inference could keep training.

## Compute and reproducibility

At freeze, new neural had completed 9,696 new trials versus legacy's 29,600,
for approximately the same 6,500 seconds of wall time and 6,460 seconds of CPU.
The legacy method therefore processed about **3.05 times as many games**.
Current measurements do not show the new method paying for its extra compute.
Contemporaneous resource progress can be a few games ahead of the atomic
checkpoint, which is explicitly flagged in the freeze metadata.

Training continues under the original **8:24 p.m. Eastern** deadline. Evaluations
remain isolated from training; sources remain frozen and paid spend is $0.

Artifacts below `output/experiments/second-window-20261115/run-r2/evaluations/on-demand-20261115-1526/`:

- `evaluation.json`: original broad aggregate report.
- `paired-games.json`: sanitized evaluator-only per-slot rows.
- `administrative-censoring.json`: explicit unplayed-slot correction.
- `neural-comparison-independent.json`: independent matched comparisons.
- `baseline-complete-block-sensitivity.json`: within-method completed-block check.
- `head-to-head/result.json` and `head-to-head/canonical-analysis.json`: direct matches and canonical uncertainty.
- `freeze.json`, `completion.json`, `validation.json`: provenance and accounting.
