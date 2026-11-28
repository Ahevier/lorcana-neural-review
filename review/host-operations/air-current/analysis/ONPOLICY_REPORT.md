# On-policy v2 fit: completed, no candidate
Updated 2026-11-28T04:50:40.537939+00:00.

The bounded v2 fit stopped at its first scheduled check after **64 optimizer updates**. It exported no candidate, so no gameplay gate or confirmation ran. Accepted/published G8 remains unchanged.

| Development measure | Before | Step64 | Fixed rule |
|---|---:|---:|---|
|Teacher-correction row agreement (888 records)|23.1419%|25.7320%|Positive gain|
|G8 raw-choice retention (7,061 records)|100.0000%|93.2871%|At least99%|
|Mean KL from frozen G8 on protected anchors|0|0.00233226|At most0.005|

Correction agreement increased **2.5901 percentage points**. The KL limit passed, but raw-choice retention missed its99% minimum. The unchanged rule therefore rejected the first snapshot and stopped training before128 updates.

This is a measured failure of the preservation screen, not a measured gameplay loss. Retention compares choices with G8; it does not prove every changed choice is worse. The result also does not establish that the network cannot learn. The rejected step64 header/weights and all metrics are preserved for inspection; no final model was exported.

The v2 native10 tests and wrapper10 tests passed before this fit. Native tests confirmed that snapshot archival leaves the update results and training RNG unchanged, that rejected weights remain reloadable, and that valid empty cohorts produce a truthful no-candidate result. The actual data cohorts here were nonempty:2,393 training corrections,20,051 training anchors,888 development corrections and7,061 development anchors. All archived value-head arrays were independently checked byte-for-byte against G8.

The source remains **288 verified games and30,393 full-action records** in12 original CNR files. Student64 owned every actual trajectory; separate teacher1024 labelled those same pre-action states. No source decks, deal IDs, inputs or v1 artifacts changed. The independent teacher check remains58.07%[55.53,60.62] over1,152 games, separately from the original384-game non-pass.

Evidence on the Air:
- [Native v2 result](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-fit-v2-001/result.json)
- [Validated wrapper result](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-fit-check-v2-001/result.json)
- [Rejected step64 snapshot](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-fit-v2-001/snapshots/step-0064/net.json)
- [Preserved snapshot weights](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-fit-v2-001/snapshots/step-0064/net.bin)
- [Original data aggregate](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127/outputs/onpolicy-data-001/summary.json)

No gate, confirmation, long run, deck mutation/search or promotion was launched. Earlier actor/case results and replay attribution remain unchanged; they are not results for this v2 snapshot.
