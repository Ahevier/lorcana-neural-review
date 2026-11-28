# On-policy implementation addendum, v2

This addendum corrects artifact handling for the existing bounded training recipe. It does not edit the frozen `ONPOLICY_REPAIR.md`, authorize fitting, or introduce another experiment. V1 source, binaries, scripts, checks markers and failed-run evidence remain intact.

The new native program is `chain_onpolicy_fit_v2.rs`. Valid empty training or validation cohorts now produce `complete: true`, `exported: false`, explicit cohort counts and reasons, original source/baseline provenance, and zero optimizer steps. No weights are written for that outcome. Invalid, corrupt, mismatched or evaluation-only inputs still fail validation.

Every reached scheduled checkpoint now retains its model header, weight sidecar, hashes and validation metrics under `snapshots/step-NNNN/`. This includes the first checkpoint that fails the preservation rule. Training still stops there; future scheduled steps are not executed. Final `net.json` contains only the previously specified selected admissible snapshot. Its weight hash must match the archived selected snapshot. Saving does not receive or consume training RNG state.

The unchanged target construction includes an additional restriction that the prose plan omitted: **every original teacher row with the highest individual visit count must lie inside the winning feature class**. A position may satisfy class confidence and the normalized blend's row-ranking condition yet fail this original-row restriction. V2 retains the restriction and its exclusion reason, `teacher_row_max_outside_winning_class`. Its benefit is unmeasured; this addendum makes it explicit without claiming it is optimal. Feature equality is not proof of semantic equivalence.

The selection limitation also remains. A candidate must improve raw-network correction agreement over the frozen G8 raw baseline. If that baseline is already 100% on the validation correction cohort, increased confidence or improved 64-simulation search choices cannot satisfy this raw-choice screen. A no-export outcome means that no candidate qualified under this screen; it does not establish that the network cannot learn or that deeper search cannot improve.

Sampling, original-deal split, target values, seeds, loss, optimizer, update budget, validation steps, preservation thresholds and raw-choice selection are unchanged. The new wrappers use separate v2 binary/evidence/output paths and never start gameplay automatically. Builds, tests and fitting remain for explicit root review and Air execution after collection; this addendum starts nothing.
