# Full-policy producer/fitter interface

Existing immutable input is the first repair's `data/final`: run.json,
summary.json, obs.cnr and labels.jsonl. Source label rows bind game/ply/mover,
record_payload_sha256, full legal_index permutation and source game location.
All fields and actual played provenance remain available.

New binary `chain_full_policy_data` offers collect and assemble stages. Collect
uses --source SOURCE --net G8 --encoder ENC --out NEW --shard-index I --shards16
--worlds4 --sims1024 --world-seed98310000000 --workers4 --budget-seconds1500
[--resume]. Assign the zero-based original record ordinal modulo16, not a
teacher-outcome-dependent subset. Replay original games and validate each bound
V6 payload and root legal order. Four fresh-world searches per nonproof state,
each total1,024 simulations with original G8 policy/value; full visit vectors
map by actual Move identity into the existing V6 row order. Root observations
and legal moves remain invariant under knowledge-safe redeal. Collect declares
the identical original sources, initialization, teacher recipe and shard plan.

Every emitted label retains existing source keys. Proof kind stays `proof`,
acceptable_rows is the full existing certificate set. Nonproof kind becomes
`full_teacher`, with `teacher_target` (normalized mean full-action visit vector),
`teacher_worlds` (each world/order seed, root visits and full action visit vector),
and the explicit former label kind for provenance. `target` may equal the pure
teacher vector for convenience; fitter applies the95/5 mixture once, not twice.
No all-world agreement filter, row-max filter or implicit choice of winners.

Assembly `--stage assemble --source SOURCE --shard DIR` (repeat all16) --out NEW
requires complete, matching, disjoint shards. It reuses the exact existing CNR
file via absolute path/hash; does not alter or fabricate records. Its run.json
format is `lorcana-full-policy-data/1`, training_data=true, complete=true,
move_contract=role-participants/6, records=30393, source_data (directory and
run/summary/label hashes), source_original, checkpoint, actor_initialization,
record_files, labels_file(path/sha256/records), teacher_recipe, shard_inputs and
train/development counts. summary.json provides the same completion/source
identity and zero-error fields. All parent source files are transitive inputs.

New binary `chain_full_policy_fit` accepts --init MIGRATED_V6 --source ASSEMBLED
--labels ASSEMBLED/labels.jsonl --out NEW --threads2 --seed98320000000
--max-steps1024 --max-seconds1600. Validate full teacher vector width, finite
nonnegative probabilities, sum1, V6 payload/row identities and immutable sources.
Use the existing tested model/gradients. Report full_teacher/proof counts and
actual per-kind draws. Preserve the frozen value head. Snapshots and result use
an explicitly versioned format; agree exact fields with the selection helper.
All finite reached archives are admissible for development only, not promotion.

No source/header/shape/model architecture change is needed outside these new
pipeline binaries. Existing frozen first-repair chain_repair_probe is reused on
the exact original179 cases and original-source paths. Fitter builder owns the
version-aware selection/learning-command helper and their focused tests. Air
operator owns job supervision/build/copy/gate wrappers. Root owns PLAN/contracts.
