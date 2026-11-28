# What the learning-chain diagnosis actually found

**The targeted repair failed its fresh gameplay check:** it scored **48.49% against G8 over 4,032 valid games**, with interval **47.19–49.78%**. It did not qualify for confirmation or a longer run. It learned the selected training corrections, but that did not make it a stronger overall player.

The network can learn useful changes. We have a concrete example in which the earlier rejected student learned a better move, and the new repair now selects another intended teacher action that it previously missed. The evidence rules out several blanket explanations, but it does not establish one unique cause of the plateau. Published G8 remains unchanged.

This report separates three questions: **does the teacher offer useful corrections; can the network fit those lessons; and do the resulting decisions improve actual play?** All figures below come from saved local artifacts, not a new test run.

## 1. Some teacher corrections help, and the earlier student learned one

The paired case effects in this section concern the **prior full-actor student** (weight hash `4c533b6e6453…`). They are not new continuation measurements for the later correction repair (`9bbee7aaf413…`).

The completed trace audited **83,317 decisions from 768 games**. Twenty selected positions received both a teacher-versus-G8 and a student-versus-G8 comparison: **40 completed comparisons**, each with **128 paired continuations**. The confidence calculation retains the predeclared family of up to 72 comparisons. Positions were selected before their continuation outcomes were examined.

For each comparison, the alternative first move is forced, and then frozen G8 plays the rest of both games on matched hidden worlds and seeds. This measures the value of that first move **with G8 continuing**, rather than its value under perfect play. It is also a position-level result, separate from the win rate of an entire bot.

| Recorded position | G8's move | Teacher's move | Previously rejected student's move | Result under fixed G8 continuations |
| --- | --- | --- | --- | --- |
| Game **190200000023**, decision **43** | Ink Demona — Scourge of the Wyvern Clan | Play Vincenzo Santorini — On the Run | **Play Vincenzo Santorini — On the Run** | Both teacher and student: **+14.84375 percentage points**, simultaneous interval **+1.5682 to +28.7489 points**. Nineteen paired outcomes improved, none worsened, and 109 tied. |
| Game **190200000580**, decision **42** | Play Mickey Mouse — Amber Champion | Play Grandmother Willow — Ancient Advisor | Play Mickey Mouse — Amber Champion, selecting the other copy | Teacher: **+14.0625 points**, interval **−2.7966 to +36.5547 points**, so the benefit remains unresolved. The student comparison tied in all 128 paired continuations. |

The Vincenzo example is actual positive gameplay evidence: the student learned a changed decision whose continuation outcomes improved. Saying that this student “learned nothing” would be wrong. In the Willow example, both G8 and the student played Mickey Mouse, with the student selecting the other copy. The tied continuation results do not prove those copies are interchangeable in every future situation. A promising teacher choice and successful learning must be counted separately.

Across the **15 teacher-correction positions**, one teacher alternative has a positive simultaneous interval and 14 remain unresolved; none has a negative interval. That does not establish that all 15 lessons help. Five further positions were regression controls, where G8 and the teacher agreed but the student changed its decision. Their student-effect intervals remain unresolved. All outcomes and controls are retained.

These cases come from the original game-pair training/held-out split. The two examples above are training-side cases; they are not demonstrations of transfer to the three withheld ink pairs. No continuation outcomes or evaluation cases were added to training.

Source: [completed chain analysis](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/report-complete-002/summary.json), including the exact action labels, matched outcomes, source hashes and simultaneous intervals.

## 2. The learning path is functional, but better average fit can still change the wrong rankings

On the original data, the rejected student's cross-entropy improved. Cross-entropy measures how closely its whole probability distribution fits the teacher's distribution; it does not require the same top move. Reconstructing the full live inputs gives:

| Original data split | Decisions | Teacher-fit loss, G8 → student; lower is better | Probability on the teacher's best moves | Tie-aware top-choice agreement |
| --- | ---: | ---: | ---: | ---: |
| Training | 78,795 | 1.317692 → 1.299610 | 44.71% → 47.54% | **84.07% → 82.07%** |
| Held out by game pair | 4,522 | 1.307405 → 1.303816 | 45.09% → 47.55% | **84.09% → 80.18%** |

Thus “the fitting loss went down” and “the bot followed the teacher's preferred move less often” are both true. This is a measured mismatch between two fitting metrics, not proof that a particular loss function caused the gameplay plateau. The stored half-precision and reconstructed full-input measurements show the same broad pattern.

A separate **training-only microfit** asked a narrower question: can the same learning machinery fit 32 selected decisions where G8 initially disagrees with the teacher? It used the original soft teacher targets, 1,000 update steps and no gameplay evaluation or exported candidate.

- Tie-aware top-choice agreement rose from **0% to 98.4375%**; tied predictions receive fractional credit.
- Excess cross-entropy above the target's entropy fell from **0.200952 to 0.000275**.
- The separate gradient audit found a **nonzero state-trunk gradient in all 32 decisions**, as well as nonzero move-head gradients in all 32. The batch state-trunk gradient was nonzero too.

These results rule out “this path cannot learn these examples at all” and “the state path is completely dead” for the audited cases. They do not establish generalization, useful optimization at scale or stronger gameplay. A tiny training set can be fitted while a full update still makes undesirable tradeoffs. Gradient sizes alone cannot identify the bottleneck.

Sources: [original fit measurements](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/report-complete-002/summary.json), [32-position microfit](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/microfit-001/fit/result.json), [per-position gradient audit](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/followups-build-001/gradient/result.json).

## 3. A useful learned move has not yet become a stronger overall bot

The previously rejected composed actor/G8-critic bot scored **49.31% over 4,032 fresh games**, with a reported interval of **48.03–50.58%**. It did not qualify to replace G8. The positive Vincenzo result explains one improved decision inside that failed candidate; it does not overturn the overall game result.

The trace also distinguishes historical teacher targets, collected without the public winning-turn guard, from deployed play with that guard enabled. That is a real collection/deployment difference worth preserving in the diagnosis. It is not by itself evidence that the difference caused the plateau.

Source: [unchanged earlier gameplay result](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/meta-actor-critic-20261127/result.json).

## The targeted repair fitted the lessons but failed the gameplay gate

The new repair changes the training emphasis rather than simply repeating the failed update. It selects **2,680 strong teacher/G8 disagreements from the original training records**, using fixed confidence and action-feature rules. It interleaves these corrections with rehearsal of G8's probabilities on the other **76,115 training records**. The held-out 4,522 records are excluded. No evaluation-only exports or continuation outcomes are used for fitting. Original training examples remain eligible even when their positions were also diagnosed: both the Vincenzo and Willow positions occur in the correction cohort. The fresh G8 gate, rather than performance on those examples, tests general gameplay improvement.

| Training-side measure | Before | After |
| --- | ---: | ---: |
| Raw top-move agreement with the selected correction class | 0% | **85.52%** |
| Correction-target excess cross-entropy | 0.403679 | **0.098247** |
| Raw top-move agreement with G8 on rehearsal records | 100% | **77.48%** |

The correction fit is substantial, and so is the change to other G8 decisions. Rehearsal has not guaranteed preservation of G8's choices. Action-feature classes also are not proven semantic equivalence classes. This repair tests a specific hypothesis about balancing useful corrections against existing behavior; fitting these records does not establish that the balance is good in games.

The new actor still requires the **separate frozen G8 critic and G8 opening-hand chooser**. Its actor file alone is not the tested composed bot.

The completed fresh gate returned **48.487103% over 4,032 valid games**, with interval **47.193636–49.780571%**. It did not qualify for confirmation. No confirmation or longer training run follows from this result.

The new endpoint trace records what changed on the two example positions. Each probability below is the **raw network probability on the original teacher's preferred action**, while the named move is the guarded 64-simulation search choice. These are different measurements.

| Original training position | G8 | Prior full-actor student | New correction repair |
| --- | --- | --- | --- |
| **190200000023 / 43**; teacher prefers Vincenzo | Ink Demona; **13.29%** on Vincenzo | Play Vincenzo; **17.19%** on Vincenzo | Play Vincenzo; **41.85%** on Vincenzo |
| **190200000580 / 42**; teacher prefers Willow | Play Mickey Mouse; **12.65%** on Willow | Play the other Mickey Mouse copy; **14.47%** on Willow | **Play Grandmother Willow; 36.37%** on Willow |

This shows the new repair fitting and using the Willow lesson in this original training position. The new trace ran **zero continuation comparisons**. The earlier Vincenzo and Willow effect estimates remain measurements of the earlier forced-action comparisons; they are not a newly measured advantage for this repaired bot. Its overall fresh-game result is the failed 48.49% check above.

Raw wins by ink pair cannot establish which colors improved: they also reflect the strength of the supplied decks and opponents. Bounded job **010-exact-deal-G8-control** has now completed the same 4,032 evaluation cells with G8 on both sides. Subtracting that matched control gives the failed repair a **−1.59 percentage-point effect** overall. No color-specific improvement is established; the complete matched results are in [the control analysis](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/matched-effect-001/REPORT.md).

Sources: [repair recipe and before/after measurements](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/correction-fit-001/result.json), [completed fresh-game score](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/correction-gate-check-001/score.json), [new repair's exact decision trace](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/correction-trace-001/trace.jsonl), [trace scope and zero continuation count](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/correction-trace-001/summary.json), [mirrored worker status](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/status.json).

**Current operational state:** published G8 is unchanged. Supplied decklists are unchanged. Deck search, deck mutation, automatic promotion and another long training run remain off. The Air is performing bounded work; a completed fitting job is not a new champion.

The defensible diagnosis is that useful teacher corrections exist, the network can learn them, and at least one survived into a demonstrably better decision. The remaining problem is turning those local gains into a positive overall update while preserving other useful behavior. This evidence narrows the problem; it does not yet prove its sole cause or its solution.

## Latest repair status — November 27

The exact-deal G8 control finished all 4,032 games without errors: 50.0744%. The rejected correction actor scored 48.4871% on those same cells. Its matched pilot effect is −1.5873 percentage points, with an ordinary 95% interval of [−3.1175, −0.0571]. Raw color win rates were confounded by deck strength. No color has a positive ordinary 95% lower bound; no color-routing trial is launched. Published G8 stays unchanged.

One concrete objective problem in that failed repair is now identified: 2,680 correction states received half the draws, while 76,115 rehearsal states received the other half. That gives each correction about 28 times the expected exposure of each rehearsal state. Soft rehearsal loss permitted G8 rehearsal agreement to fall to 77.48%; the fitter had no development stop protecting retention. This explains how that objective could improve while gameplay regressed. It is not proof that this is the only cause of earlier training failures.

The next bounded repair collects states visited by deployed G8 at 64 simulations, separately labelled by frozen G8 at 1,024 simulations; only the student advances the game. It uses uniform state sampling and development preservation checks. The first 384-game teacher diagnostic scored 54.1667% [49.7728, 58.5606], which did NOT pass its pinned lower-bound requirement. An independently frozen 1,152-game teacher confirmation is running; the earlier 384 are never pooled into it. Collection remains conditional on that confirmation and successful collector tests. The fitter's seven Air tests and build passed. A collector compile failure was preserved and corrected; its rebuild is queued, not yet passed.

No new repair is promoted, deck mutation remains off, and no long training run has started. See ONPOLICY_REPAIR.md and TEACHER_CONFIRMATION.md for the fixed budgets and separate gameplay gates. A first-fit screen deliberately requires improved raw correction choice; a 100% raw baseline can therefore produce no candidate even if search confidence might improve. Both raw and actual 64-search baselines are reported, and a no-export result must not be described as proof that learning is impossible.


## Latest fresh-game check for the new correction candidate

This update is separate from the prior full-actor case comparisons above. It does not change their candidate provenance or outcomes.

The new short-fit candidate scored **48.49% over 4,032 fresh games against G8**, with interval **47.19–49.78%**.

It did not qualify for confirmation. G8 remains accepted.

Deck search, mutation, automatic promotion and automatic long training remain off.
