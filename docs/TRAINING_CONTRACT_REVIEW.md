# Training contract review — November 27, 2026

This was a read-only source and artifact review of the current on-policy repair, the preceding conservative correction fit, and the original meta-learning and actor/critic repair pipelines. No fitting, inference, builds, tests, deck changes or executable edits were performed for this review. Collection and fitting were held during the check. After the collection path passed this source review, conditional fixed-G8 collection and aggregation were released under their existing checks; fitting remains held. This is not a claim that every historical experiment or engine rule was audited. [Reviewed source copies and hashes](../review/contract-source/MANIFEST.json) preserve the source used for these findings.

## Why the correction examples received 28.4 times the exposure

This was a deliberate choice in the short conservative repair that Codex set up. The intent was to give rare teacher disagreements enough learning pressure while rehearsing G8's other decisions. The pinned plan explicitly specifies 64 corrections and 64 rehearsal examples per batch, sampled with replacement, for 2,048 batches. The implementation follows it.

The completed cohort contains 2,680 corrections and 76,115 rehearsal records. Each half receives 131,072 draws. Expected draws per record are therefore 48.91 for a correction and 1.72 for a rehearsal record: a ratio of 28.4011. This is the expected sampling exposure, not a claim that every individual record was drawn equally often. This weighting applies to that short repair, not all previous training.

The design had no development stop protecting retention. Its soft loss could trade a large correction improvement for a smaller rehearsal penalty. Correction agreement rose from 0 to 85.52%, while rehearsal agreement with G8 fell from 100% to 77.48%. This demonstrates that the intended behavioral preservation failed. It does not establish that sampling is the sole cause of the global gameplay result.

Evidence: [pinned sampling plan, line 14](CONSERVATIVE_REPAIR.md#L14), [actual sampling loop, line 79](../crates/planner/src/bin/chain_correction_fit.rs#L79), [cohort sizes and before/after results](../review/results/conservative-fit.json).

## Current contract discrepancies

| Finding | Written contract | Actual implementation | Consequence |
|---|---|---|---|
| Empty cohorts are an error rather than a reported no-candidate outcome | [Plan line 17](ONPOLICY_REPAIR.md#L17) says empty validation cohorts produce no candidate and all counts are preserved. | [Fitter line 150](../crates/planner/src/bin/chain_onpolicy_fit.rs#L150) exits before creating the output directory or cohort report. [Wrapper line 184](../review/host-operations/air/run_onpolicy_fit.py#L184) consequently reports a failed job. | A legitimate absence of eligible examples would be reported as a pipeline failure, with the cohort counts unavailable in the promised artifact. No actual occurrence in this new fit is claimed; collection has not started. |
| Nonselected checkpoint weights are not retained | [Plan line 17](ONPOLICY_REPAIR.md#L17) says to preserve earlier snapshots and the failed one. | [Lines 164–171](../crates/planner/src/bin/chain_onpolicy_fit.rs#L164) save each checkpoint's metrics, retain only the best admissible weights in memory, and export only the selected model. | Metrics are retained; weights for the other steps cannot be replayed without repeating fitting. The implementation does not provide literal preservation of all model snapshots. This does not change the selected model's scores. |
| An additional correction filter is absent from the prose plan | [Plan line 15](ONPOLICY_REPAIR.md#L15) specifies class confidence, actual student disagreement and a row-consistent normalized blend. | [Target construction, line 44](../crates/planner/src/bin/chain_onpolicy_fit.rs#L44) additionally requires the original teacher's highest individual row to be inside the winning feature class. The [recorded recipe, line 155](../crates/planner/src/bin/chain_onpolicy_fit.rs#L155) explicitly records this extra restriction. | Some positions otherwise satisfying the prose criteria are excluded. This is a prose-versus-recorded-recipe mismatch, not a hidden difference between code and its recorded recipe. Whether the restriction helps remains unmeasured. |

The last discrepancy has a concrete mathematical example. Suppose an equal-feature class has teacher row probabilities [.24, .23, .23], another class [.30, 0], G8 probabilities [.10, .10, .10, .35, .35], and the actual student selects row 3. The winning class has mass .70 versus .30; its normalized blended rows also remain highest. The additional original-row filter nevertheless rejects it because the original highest row is .30 in the other class. This is a static example, not a claim about the frequency or quality of such positions in the new dataset.

## Design limitations, distinct from implementation discrepancies

- The old actor plan explicitly selected the lowest final validation cross-entropy and made preferred-action accuracy reporting-only. The implementation obeyed that rule, even when agreement fell. [Recorded selection rule](../review/host-operations/original_actor/PLAN.json#L38). Lower fitting loss did not establish stronger gameplay; the candidate was rejected by actual games.
- The new plan explicitly selects increased raw-network correction agreement. Some correction states can have the right G8 raw preference but the wrong 64-simulation search choice. If the raw validation baseline is already 100%, the export criterion cannot improve even if changed confidence could improve deployed search. That is a limitation of the agreed screen, not an implementation surprise. Both baselines are recorded, and such a no-export result must not be described as proof that the network cannot learn. [Target and metric code](../crates/planner/src/bin/chain_onpolicy_fit.rs#L35), [selection code](../crates/planner/src/bin/chain_onpolicy_fit.rs#L163).
- Mulligans remain deliberately supplied by frozen G8. Neither this actor fit nor its policy records train a new mulligan policy. [Declared scope](ONPOLICY_REPAIR.md#L7).
- The dashboard's live worker progress supports the new phases, but its existing detailed learning overlay is still bound to the prior correction fit. [Artifact bindings](../review/host-operations/air/enrich_report.py#L16). New on-policy fit metrics and before/after learning replays are not automatically supplied by that adapter. Existing cases retain their explicit earlier-candidate attribution.

## Older harness defects and their actual effect

1. The archived actor controller passed the outcome summary to a validator expecting runtime identities. [Incorrect call](../review/host-operations/original_actor/run.py#L260). The separate [finish script](../review/host-operations/original_actor/finish.py#L64) subsequently read the correct native run header and scored the same games. No new games or model reselection were used to repair that report.
2. The older scorer rejects native `status="draw"` before its later draw-scoring branch. [Source](../review/host-operations/original_meta/run.py#L119). The actual reviewed old gates had zero draws, so this did not change their recorded result. The new gate's native-record reader accepts legitimate draws.
3. The older per-color standard error uses unweighted deal means while reporting a cell-weighted point estimate. Own-color groups contain two- and four-cell clusters. [Old statistics](../review/host-operations/original_meta/run.py#L103). Overall gates have four cells in every cluster, so their overall acceptance decisions are unaffected. [The matched-control analysis](../review/host-operations/air/paired_pilot_effect_v2.py#L59) uses a weighted cluster calculation.

The actor README's claim that actual-G8 runtime parity preceded fitting is not fully substantiated by the located timestamps: fixture tests and an actual-model load check precede it; the located full-game actual-G8 parity artifact is later. Later calibration passed. This is a documentation/evidence gap, not proof of incorrect runtime composition.

One execution-location deviation was also confirmed in this chat: nine synthetic tests for the unlaunched color-routing wrapper ran on the Pro in 0.012 seconds, despite the current Air-only test instruction. No neural fitting, native build or inference ran in that test batch. The subsequent new fit, gate and process tests were prepared for Air-only execution. This is an execution-policy mismatch, not a different training algorithm.

## Important checked agreements that do match

- Source decks remain unchanged, all twelve training pairs receive the declared game allocation, and the three final color-pair holdouts remain outside fresh training and promotion tasks.
- The original teacher-driven trajectories and their search settings were recorded design choices; those earlier runs were not an on-policy student-64 learner.
- The new collector's student alone advances the actual trajectory. The separate teacher labels the same eligible pre-action states, retains all legal actions and the actual played index, and explicitly excludes policy labels for mulligans and single-action decisions.
- The new fit samples uniformly over all training states with replacement. There is no 50/50 correction oversampling in that path.
- The new grouped split, learning rate, update budget, frozen value-head bytes, external G8 critic/opening models, validation schedule and numerical preservation thresholds match the written recipe.
- The fresh gameplay gate requires complete paired cells and the declared strength threshold, then a separate confirmation. Failed gates cannot automatically replace G8 or launch a long run. The new gate validates native runtime metadata from the correct run header.

These source checks do not establish that the proposed training update will improve. They distinguish implementation drift, weaknesses in the written design, and already understood historical failures before more fitting is allowed.
