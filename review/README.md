# Evidence and provenance

This is a source snapshot for independent technical review, not a new accepted
model or a claim that the training problem has been solved.

- `source-provenance.json` records the original Rust commit and original file
  hashes, including the additional locally tested v1 collector and fitters.
- `package-manifest.json` fingerprints the published package. G8 weights and
  encoder are copied byte for byte.
- `results/` contains completed numerical artifacts for the failed conservative
  repair and its matched control. Original host paths inside these archived
  artifacts are provenance strings, not portable input locations. The full
  original training corpus and all game histories are not bundled.
- `host-operations/` preserves the original local orchestration sources for
  inspection. They depend on the original lab directory layout and its Air
  supervisor. They are **not standalone commands**. Use `tools/review.py` and
  the native Rust binaries for portable execution.
- `docs/TRAINING_CONTRACT_REVIEW.md` identifies implementation discrepancies,
  documented design limitations and historical reporting bugs separately.

## Scope

The accepted baseline is G8, SHA256
`c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab`.
The source base is Rust commit
`a62b6e1062a7783f8b3575842994a0aa936904d3`.

The three additional Rust binaries were tested locally on the Air before this
snapshot. The on-policy fitter is the audited v1 implementation, including its
known limitations. Proposed v2 corrections and untested draft code are excluded.
This lets a reviewer inspect the actual code under discussion.

The public workflow checks a clean checkout, self-contained planner unit tests,
the additional binary tests, G8 loading and schedule reproduction. Some
historical integration tests elsewhere in the tree refer to lab-only fixture
paths. No claim that all such tests run standalone is made.

The original Rust toolchain label was1.83.0; the toolchain actually used for the
validated local builds reports1.100.0. The snapshot explicitly pins1.100.0.
No active training source, worktree, process or accepted model is modified by
this publication.
