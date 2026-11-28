# Overnight training results

**Update:** The terminal checkpoints have now received a substantially larger
diagnostic. See [the checkpoint diagnosis](SECOND_WINDOW_DIAGNOSIS.md). The neural
pilot gain replicated; the small deckbuilding gain below did not clearly
replicate. This document preserves the original overnight report.

The authorized window ended at **11:26 a.m. Eastern on November 15, 2026**. All training processes have stopped; checkpoints and evaluation artifacts are saved. Paid API and GPU-rental spend was **$0**.

| Track | Completed training games | Unresolved | Recorded errors |
| --- | ---: | ---: | ---: |
| neural | 135,502 | 1 | 0 |
| pps | 66,219 | 11 | 0 |
| voyager | 41,072 | 1 | 0 |
| switch | 9 | 11 | 0 |

Total: **242,802 completed games**, 24 unresolved attempts and zero recorded training errors. The machine restart was recovered from atomic checkpoints in a separate ledger epoch; unsaved tails are documented in the recovery provenance.

The final frozen comparison started 148 games: **134 completed, 14 reached time limits, zero errors**. Each metric below has only four scheduled games across two shuffle blocks. The baseline is the checkpoint at the start of the corrected continuation, not an untrained model.

| Neural comparison | Continuation baseline wins | Trained checkpoint wins |
| --- | ---: | ---: |
| Same common deck: pilot quality | 0/4 | 1/4 |
| Shared reference pilot: deck quality | 0/4 | 4/4 |
| Own pilot and own deck | 0/4 | 1/4 |

The deckbuilding result is promising under this reference pilot. Four matches and two seed blocks are far too few to establish reliable improvement, competitive strength or superiority over other approaches. A degenerate bootstrap interval does not make a four-game result certain. PPS's earlier 2/4 pilot result did not reappear in this later probe; the deck banks and seed blocks differ.

The evaluated snapshots were frozen earlier than the final shutdown: neural 115,026, PPS 57,116, Voyager 35,076 and Switch 6 completed training games. The terminal checkpoints in the table have not received a new evaluation.

Both final interaction hypotheses remain **inconclusive**. All 256 matched ablation games completed, and all 256 legal replays verified. Both winning-interaction intervals include zero. No combo or meta-deck recovery is established.

The main remaining gaps are pilot strength, larger held-out samples and Switch inference throughput. Self-play wins alone do not demonstrate competitive deck quality.

Artifacts: `output/experiments/overnight-20261115-r3/window-results.json` and `output/experiments/overnight-20261115-r2/final-evaluation/`.
