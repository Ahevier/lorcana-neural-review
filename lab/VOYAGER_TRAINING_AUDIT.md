# Voyager training reliability audit

Reviewed 2026-11-15. This review uses only Voyager's own generated training records, its private legal replays, and public official-card definitions. No held-out evaluation results, tournament decks, other tracks' training experience, or external game-engine sources informed the changes.

The original training report is `output/experiments/local-pilot-20261115/voyager/training.json`, SHA-256 `1b3cdc485e141e3a7da9f1b149f16378ad337efbb945fed4b15681f950142b8b`. Its eight private replays were reconstructed from the original decks and shuffle seeds. Every recorded action matched an offered legal action, every decision view was captured before that action, and all eight replay digests matched. The replay audit is saved in `output/experiments/voyager-audit-20261115/original-training-replay-audit.json`; the corresponding actor-only training steps are in the separate trusted private episode file in that directory.

The original run completed three of eight games. Five reached the 100-turn cap without a winner. Games 5 and 7 each contained only 100 end-turn actions and five inking actions. This was passive policy behavior, not an engine deadlock. A 100-turn cap can also censor legal deck-out endings; a larger cap remains appropriate even after repairing the policy.

The skill miner treated neighboring entries in one player's episode as neighboring game actions. Those episode entries can instead be separated by the rival's actions or by entire turns. Consequently it retained patterns such as ending multiple turns as if they were a single macro. In the first winning episode, 81 of 258 proposed windows crossed a turn or an intervening action. In the later winning episode, 159 of 192 did. The final library had 128 skills, including 58 with an end-turn action before the last step and 34 made entirely from end-turn/inking actions. These counts describe the failure; the implementation does not assign preferences to those action kinds.

Retrieval compounded the problem: any matching retained skill always displaced random exploration. Continuations checked only action-signature availability. Once passive patterns dominated both historical opponents and the learner, capped games produced no terminal outcome update, so they supplied no further win/loss evidence to correct those correlations. The runner correctly left those unresolved rewards unset; assigning them artificial losses would have changed the requested objective.

`experiment_programs.py` now makes the following changes:

- A macro contains two to four consecutive actor decisions in the same turn, with exactly one global history step between adjacent decisions. Rival intervening actions and new turns end the macro boundary.
- Every macro position retains its public feature precondition and resolution frame. Continuation requires those conditions, the expected chronology, and a currently offered matching legal action.
- Finishing or abandoning a macro hands the next decision to uniform exploration. Retrieval also retains at least a 25% exploration probability, and the same macro cannot repeatedly restart in an unchanged public context during a turn. These are action-neutral search controls; they supply neither game strategy nor intermediate rewards.
- Training batches validate chronological pre-state order, action-index legality, actor ownership, and finite public features before changing population outcome counts. Completed match wins/losses remain the only rewards. Unresolved games still do not train.
- Legacy skill records lack the required chronology and continuation evidence, so migration preserves them in a bounded, nonexecuting archive. Decks, measured candidate outcomes and RNG state remain intact. `revalidate_legacy_skills(episodes)` can restore supported sequences from the learner's own completed training replays without crediting those candidate outcomes again.
- `VoyagerPilot(..., skills_enabled=False)` and `VoyagerPilot.from_snapshot(cards, snapshot, skills_enabled=False)` disable skill execution while retaining the same deck, library and measured evidence for a controlled ablation. PPS, neural and Switch experience remains separate.

Revalidating the old final library against its own completed training replays restored 69 sequences and left 59 quarantined. Population win/loss counts and RNG were unchanged. The exact result is recorded in `output/experiments/voyager-audit-20261115/legacy-skill-revalidation.json`.

The focused suite now contains 29 passing tests. It covers cross-turn/intervened-window rejection, continuation chronology and resolution frames, exploration and repeated-context bounds, legacy migration/revalidation without double credit, the skill-execution ablation, exact snapshot continuation, and real completed PPS/Voyager games. The real-game tests compare every stored episode choice with its executed pre-state legal action and verify that exactly the recorded population candidate receives one terminal outcome update.

A bounded training-only diagnostic then reran eight-game fresh Voyager training sequences at the original 100-turn cap and at the proposed 240-turn cap. Both used the original training seed schedule, their own historical opponents, a 3,000-action cap, and terminal outcomes only:

| Run | Completed | Unresolved | Errors | Learner wins | Outcome updates |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original recorded run, 100 turns | 3/8 | 5 | 0 | 2 | 3 |
| Repaired policy, 100 turns | 8/8 | 0 | 0 | 4 | 8 |
| Repaired policy, 240 turns | 8/8 | 0 | 0 | 4 | 8 |

All 16 repaired diagnostic games ended by reaching 20 lore, with no invalid actions, pilot faults, or paid API use. Each eight-game run took 20–49 turns (mean 29.5) and 90–228 actions (mean 136), retaining 128 skills. Because every game finished before turn 100, the two repaired runs produced identical game-level results and training updates. Raising the cap did not account for their completion improvement.

Full diagnostic records, private replay inputs and the executed program-source hash are in `output/experiments/voyager-audit-20261115/fixed-training-diagnostic.json` and its adjacent private replay files. The diagnostics reused training seeds and changed the policy and its subsequent learning trajectory. They establish correction of this reliability failure, not a held-out strength increase, a causal benefit from skill reuse, faithful reproduction of the Voyager paper, or discovery of competitive decks. The separate frozen-skill and common-pilot/deck ablations are needed for those narrower comparisons.

## Repeated-fitness audit and correction

A subsequent training-side audit inspected only each numerical track's own `training-state.json` and `games.jsonl` in `output/experiments/overnight-20261115`, without reading held-out files or results. Consistent ledger prefixes captured around 2026-11-15 09:04 UTC showed another selection problem:

- Neural had completed 7,851 games on 7,843 distinct proposed decks. All eight retained archive rows still held one win from one trial; every current archive deck had appeared exactly once in its own ledger. Their original game indices were 0, 3, 8, 11, 13, 16, 1702 and 4464. Another 3,977 distinct winning decks were outside the archive. This was not an absolute absence of turnover: chance duplicate proposals had retested two earlier winners, producing losses at games 1701 and 4462 and opening their slots. The source's stable sort still rejected a later one-trial winner whenever eight equal 1/1 incumbents occupied the archive. Fresh mutations and occasional random proposals continued, so the defect was stale parent/champion retention rather than a complete halt to exploration.
- PPS had completed 5,201 games across 5,198 distinct decks and reached generation 1,733. Its retained elite was still `pps:0`, with one win from one trial, the deck seen only in game 0, and the initial neutral program.
- Voyager had completed 3,251 games on 3,251 distinct decks and reached generation 1,083. Its retained elite was still `voyager:3`, with one win from one trial and the deck seen only in game 3. Its global skill library continued learning, but the elite's joint-fitness evidence was never refreshed.

PPS and Voyager shared the same mechanism: each new candidate received one outcome; a stable sort favored the older equally perfect incumbent; and generation restart selected index 1, skipping the retained elite. Thus their generation counters and descendant exploration did not imply repeated measurement of the supposed best candidate. The neural archive correction is owned separately; this change addresses the shared PPS/Voyager population implementation.

After the campaign was cleanly stopped, fitness schema version 2 was implemented in `experiment_programs.py`. Every candidate, including the incumbent, now receives four completed terminal trials before that generation can be selected. Selection uses the current equal-quota cohort's win rate, and exact ties use the checkpointed RNG rather than insertion order. The retained elite then starts a fresh cohort and is measured again. Four consecutive trial slots per candidate give each candidate two first and two second starts under the trainer's alternating-start schedule; an even-sized round robin would accidentally assign each candidate only one starting-role parity.

Candidate `games` and `wins` remain lifetime actual-outcome counters. New `fitness_games`/`fitness_wins` track the current cohort. A retained elite's previous complete cohort is preserved as `last_fitness_games`/`last_fitness_wins`, allowing freezing code to select fully measured evidence at a new-generation boundary. Legacy checkpoints retain candidate IDs, decks, programs, lifetime outcomes, active index and RNG state, while new cohort counters start at zero. Old single-trial outcomes are not relabeled as new repeated measurements. Unresolved games still add no trial or reward.

The focused suite now has 35 passing tests. New tests demonstrate that an early 1/1 founder is retried, can lose its position, and can be replaced by a stronger later program; equal measured ties need not retain the oldest candidate; no generation selects before every quota is complete; oversized batches fail before mutation; four-trial blocks avoid starting-role lock; migration invents no outcomes; and a mid-generation snapshot resumes the exact schedule and RNG sequence. These are correctness and scheduling tests, not a new performance experiment. No game runs or held-out measurements were used to choose this correction.

## Later optimizer review

The stopped r3 campaign received a further training-only audit and optimizer correction. See `PROGRAMS_OPTIMIZER_AUDIT_20261115.md` for observed dead PPS branches and tied scores, Voyager's neutral fallback and occurrence-only skill credit, explicit feature migration, validated execution accounting, bounded learned applicability, cheap checkpoint restoration, tests, and all small diagnostic conditions including unfavorable Voyager outcomes. This later work preserves terminal wins/losses as the sole fitness objective and does not use held-out feedback.
