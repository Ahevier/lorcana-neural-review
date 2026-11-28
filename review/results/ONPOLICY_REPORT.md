# On-policy data collection completed
Updated 2026-11-28T04:19:23.762900+00:00.

All **288 games** passed verification, yielding **30,393 full-action policy records** in12 CNR files. There were zero engine errors, unfinished games, missing games or replay failures.

| Batch | Verified games | Policy records |
|---|---:|---:|
|1|96|10,252|
|2|96|10,270|
|3|96|9,871|

Frozen G8 at64 simulations made every actual move. Independently seeded G8 at1,024 simulations labelled the same pre-action positions. All source decks, exact deals, setup and game IDs remained the frozen288-game schedule across twelve training ink pairs. The aggregate explicitly records three separate native invocations and references their original CNR files without copying or pretending they were one invocation.

The teacher proposed a different action in **7,846** recorded policy decisions. This counts possible lessons; it does not establish that each alternative is better. The source separately retains 344 actual student guard overrides and 324 actual teacher guard overrides. Policy targets exclude 5,064 single-legal decisions and 576 value-based mulligan decisions. Opening choices keep the frozen G8 value model.

The teacher had already passed its independent1,152-game check: **58.07% [55.53, 60.62]** against64-search G8. The original384-game diagnostic remains a non-pass and is never pooled with it.

**No fitting or weight updates have run on this new data.** Fitting and all gameplay gates remain held following the focused source-contract review. Published/accepted G8 is unchanged; no long run, deck mutation/search or model publication was started by this operator.

The synthetic collector fixture repair passed the new build003 and wrapper attempt002. Failed build001/002 and wrapper attempt001 remain preserved. Earlier actor/case results and replay attribution are unchanged.

Evidence on the Air:
- Aggregate run (`/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-data-001/run.json`, original local artifact)
- Aggregate summary (`/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-data-001/summary.json`, original local artifact)
- Exact aggregation validation (`/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-collection-check-001/aggregation-validation.json`, original local artifact)
- Independent teacher score (`/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/teacher-depth-confirmation-check-001/score.json`, original local artifact)

Next: root review/release of the held fitting stage. This collection result demonstrates data integrity and exposure, not stronger learned gameplay.
