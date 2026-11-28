# Read-only learning-chain dashboard contract

The adapter registers only `air-learning-chain-20261127`. It performs no SSH,
model loading, inference, tests, compilation, queue writes or run controls.
The primary session mirrors Air outputs into this local run; source hashes stay
with that mirror and the producing jobs.

Inputs are bounded fixed paths:

- `status.json`: mirrored `service/status.json`, with supervisor stage, job ID,
  child PID, last outcome, updated epoch and current bounded-job deadline.
- `remote-observation.json`: `observed_epoch`, `supervisor_alive`,
  `owned_child_alive`, `ac_power`. Observations older than 90 seconds do not
  establish current liveness or power. A waiting supervisor is not a running job.
- `progress.json`: generic completed/planned/unit counters, or the publisher's
  historical-record, candidate-position, selected-case, contrast and paired-
  continuation counts. Counts are evidence of processing, not new training.
- `analysis/chain-summary.json`: `lorcana-learning-chain-report/1`, as produced
  by `jobs/summarize_chain.py`. Its three link IDs are
  `teacher_correction_quality`, `exact_network_fit` and `deployed_search`.
  Each link contains status, summary and metric rows with label/value/unit/scope.
  Training and pair-hash-heldout scopes remain explicit.
- `REPORT.md`: optional full audit report, linked only when present.

The adapter supports the postprocessor's actual case fields: game/ply/cohort/
split, baseline/student/teacher labels, guard states, teacher-max probability
changes, raw tie-set fractions and separate teacher/student paired contrasts.
Contrasts expose estimate, simultaneous interval, planned pairs and conclusion.
Missing and invalid contrasts remain visible; a changed choice is never promoted
to a useful-correction or stronger-pilot claim.

Optional later public replays use IDs `lc27-` followed by 20 hexadecimal digits,
with `replay: observer/replays/ID.json`. Files use the existing
`lorcana-concept-replay/1` schema and identify this run in `source.run`.
The existing chronological viewer handles them. Opposing hidden hands and deck
orders are not exposed. Absent replays never fall back to older experiments.

The published champion remains G8. Deck mutations and automatic long runs stay
off. The UI distinguishes the historical teacher's absent guard from the
deployed certified guard. A bounded diagnostic, a completed fitting measurement
and newly trained or promoted playing strength are different states.

Prepared tests: `observer/test_chain_reader.py`. Per the current task's resource
restriction, these tests and JavaScript checks must run on the Air, not locally.
