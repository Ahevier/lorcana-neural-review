# Isolated collector plumbing check

This is the one-game source/build/export check authorized by the main session. It is separate from any prospective production collection or training plan. R4 must finish and the main session must review its full result first. If R4 qualifies, its unchanged confirmation has priority.

Preserve the existing 777 source files, original 770-file engine core, frozen R1 game executable, original G8, and every R4 input/model. Add only the reviewed `chain_expert_selfplay.rs` source, SHA `c9de2b0cdf93dc804ab74820918d388231202d630715ffd313f4b67bac40be17`. Pin the contract `DATA_CONTRACT.md`, SHA `69e658bb0bd81004bf6fba2590c287e7773ab240b1f9f2392c62e36d608f5a65`, before execution.

Run the collector's 15 focused unit tests on the Air, then an offline locked release build of that collector and the unchanged generic `cardnet_train`. Copy both resulting executables once into this run's own `bin/` directory and record exact source/compiler/build/binary hashes. No model or optimizer runs in the build.

Prepare 12 fresh fixed-bank training deals, both starts each: exactly 24 task rows, all twelve permitted ink pairs, no reserved pairs, no deck changes. Seeds are **98,229,000,000 through 98,229,000,011**, sample `argon-expert-selfplay:smoke-001`, `deal.role=training`. They are distinct from the earlier fixed evaluation blocks and the prospective 98.23B production block. Use the existing source-bank task generator and hash the complete task file and manifest before collection.

Run only original task ordinal 0 with `--shard-index 0 --shards 24`. Both players are original G8 at 1,024 simulations, original G8 critics and openers; migrated original V6 supplies observations/actions only. Use one worker, at most 3,000 plies and **120 seconds**. No retry with a different game or setting, no automatic continuation.

The one completed game must replay and export valid complete V6 CNR records, with actual played actions/outcomes, correct 1,023-visit or explicit proof/forced target semantics, and observation/action hidden-world invariance. Report actual wall time, record counts and all error/replay/invariance checks. Partial or failed output remains preserved and is never training input.

This is a plumbing check, not teacher-strength calibration, learner training or a qualification test. Production collection, any generic-trainer fit, new strength games, deck mutation/search, promotion and long runs remain unauthorized here. A future outcome-trained recipe must explicitly set `q_weight=0` as the contract requires.
