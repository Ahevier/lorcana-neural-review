# Evidence and provenance

See the repository README and `current-update.json` for the November28 update.
`source-provenance.json` identifies committed Rust base c8d4d4a and every captured
additional lab/experiment source. `package-manifest.json` fingerprints the final
published files. The original b21bc07 provenance is preserved in `archive/` and
in Git history.

`experiments/` includes completed R1–R8 plans, reports, local job sources,
machine-readable evidence and saved rejected candidate models where present on
this host. Raw training corpora, game streams and compiled executables are
excluded. Original absolute host paths are provenance, not portable commands.

`host-operations/air-current/` contains orchestration sources for inspection,
without live queues, processes or service logs. These scripts must not be run
against the original host to reproduce a review. Use isolated output paths.

No new model was accepted or deployed by this publication. G8 is unchanged.
The active public-effects repair is a separate explicitly unverified branch.
