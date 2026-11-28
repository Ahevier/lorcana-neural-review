# Fixed development selection for full-policy repair, version 1

This protocol and jobs/select_candidate.py must be pinned through the fit wrapper
before fitting begins. Preparation never launches or queues jobs. Nothing here
promotes a checkpoint or authorizes a long run. All computation runs on the Air.

## Immutable controls, cases and runtime

Use the original G8 checkpoint, binary SHA
c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab,
and the unchanged first-repair migrated V6 initialization. The failed first-repair
candidate is never an initialization or eligible control.

Reuse the original 179 development cases, including 96 proof and 83 reliable
within-pair cases, at argon-repair-20261128/inputs/development-cases.jsonl.
Case SHA: 881166ae341f2eafc315bc50c9bb1944fcc782f1e86460e9df8ad54679d36e6c.
Manifest SHA: c220fe3e009644f753deb12508ff526ec7f3a292aacfbe30b62609401ce68f1e.
Their original deal-group split, payload identities, all 12 source ink pairs,
per-case seeds and certified action sets stay unchanged. These are development
positions, excluded from optimizer draws by mix64(game/2)%5==0; they are not an
independent strength test. They may not be replaced based on fit outcomes.

The cases' OLD R1 label-parent hash intentionally differs from the NEW full-policy
training labels. Match their original trajectories and unchanged CNR files,
source_original, initialization and OLD label-parent hashes through source_data.
Pin both sets of inputs, including shard PLAN/summary/label files. No fresh gate
positions or outcomes may enter fitting or development-case selection.

Use the exact frozen first-repair bin/chain_repair_probe. Each complete control
and candidate probe uses the same executable SHA, engine identity, composed
64-simulation settings, per-case RNG seeds, known-information re-deal, original
G8 critic and mulligan delegate, and certified win guard (1024 nodes, depth32).
Preserve the original-pick/guarded-pick trace. Probe shards may differ only in
scheduling; their disjoint union must cover exactly the same 179 cases.

## Fitter archives and evidence

The only eligible weights are finite archived snapshots from the NEW
chain_full_policy_fit result format lorcana-full-policy-actor-fit/1,
implementation_version1. Source data format is lorcana-full-policy-data/1.
Recipe: uniform all-training-state sampling, batch128, fresh Adam1e-4, two gradient
threads, seed98320000000, at most1024 updates and1600 seconds. Nonproof targets
are95% mean four-world G8-1024 full policy plus5% migrated initialization.
Proof targets condition initialization on the whole certified-winning set.
Value-head wv/bv remain exact; original G8 supplies deployed critic and opening.
No KL or raw-top-choice retention threshold stops training or excludes a finite
snapshot. Both are diagnostic only. Archive the reached scheduled prefix
32/64/128/256/512/1024; every finite archive must be probed, with hashes matching
its archived header and sidecar. Nonfinite training/data/metrics invalidate the
fit. Do not choose by loss, raw global argmax agreement or preferred-looking
replays. Never resume an optimizer silently.

Every wrapper must bind command JSON, exact native binary SHA, all immutable
file/model/sidecar hashes and source metadata. The fit command additionally pins
these exact cases and manifest, this protocol and selector source. Selection
checks those pins, completed native outputs, replay/payload identities and all
admissible archives before writing a decision. It refuses changed inputs,
incomplete or missing probes, an existing decision, or already opened fresh gates.

## Eligibility and ranking

For a within-pair case, the independently verified preferred action scores+1,
the compared dispreferred action scores-1, and any other selected action scores0
as explicitly untested. This does not establish that the preferred action is the
global best or that an outside-pair action is wrong. For a proof case, membership
in the whole known certified set scores1 and any other choice scores0.

A trained snapshot qualifies only if BOTH requirements hold:

1. No individual guarded proof score is below original G8.
2. The sum of GUARDED NONPROOF within-pair scores is STRICTLY greater than BOTH
   original G8 and migrated initialization on these exact cases.

A tied nonproof score cannot qualify, regardless of raw-prior improvement,
probability gain, proof improvement or training loss. Proof-only improvement
cannot qualify. An empty reliable pair cohort is a valid no_candidate result.
Controls are not eligible as trained candidates.

Rank eligible candidates by greatest guarded nonproof pair-score sum, then
highest mean canonical within-pair preferred probability, then earliest update.
Write exactly one analysis/selected-candidate.json, including candidate identity,
all artifact hashes, control/candidate metrics, eligibility reasons and the
pre-gate timestamp. No eligible snapshot means no_candidate and no fresh gate.
These are development proxies only; selection is not evidence of strength.

## Fresh strength tests

Only the one selected, unchanged candidate reaches the PLAN.md gate:
4032 fresh games on1008 independent deal clusters, seed block98130000000,
sample argon-full-policy:gate-001. Require at least52%, a one-sided95% deal-cluster
lower bound above50%, zero errors/unfinished/missing games and all replays valid.
Only a pass permits unchanged-model confirmation on a separate4032 games,
seed block98140000000, sample argon-full-policy:confirmation-001, using the same
separate passing requirements. Never pool blocks or retrain between them.
No automatic deployment, deck mutation, deck search or long run follows.
