# DRAFT — existing R5 actors with the original G8 critic

Prospective contingency only, November 28, 2026. **No launch approval.** R5's
fixed evaluation continues unchanged. Root may authorize this only after R5
finishes with no candidate or fails its fixed independent qualification. If R5
qualifies, skip R6. Partial/error/budget-limited R5 evidence is not a losing
result and cannot silently trigger R6.

The question is whether the unchanged R5 actors improve gameplay over their
original V6 parent when every actor uses one constant original-G8 critic. This
follow-up hypothesis was motivated by R5's failed gameplay and drifting value
predictions. Reuse its EXACT development deals and cached self-critic results
to report the paired effect of critic substitution; do not call this unseen
development. The paired effect is diagnostic, not an eligibility rule. No extra
self-critic games are proposed. Independent qualification remains fresh.

There is **no fitting, data collection, architecture change or new lineage**.
Keep original G8 accepted. Deck mutations, deck search, deployment and long runs
remain off. No conditional training chain or automatic promotion.

## Frozen checkpoints and actual composition

All three independent R5 fits must remain finite and retain their exact completed
generic-fit and supervisor provenance. Use them unchanged, not refitted/copied
weights or an R5 winner chosen in advance.

| Actor | Existing checkpoint under `/Users/alexhevier/Downloads/brain/lorcana-lab/` | Header SHA256 | Weights SHA256 |
| --- | --- | --- | --- |
| R5 one pass | `planner/runs/argon-expert-selfplay-20261128/outputs/fit-pass01/net.json` | `eb73cbd64b9cae33dedf31103c8bcb3b7cd3d70e8bec183c741be5ba010554b7` | `192c419bb208d2d1009831acab62133548e490b47ea3557dd46d7d737d92d1d9` |
| R5 four passes | `planner/runs/argon-expert-selfplay-20261128/outputs/fit-pass04/net.json` | `b6a04022b49b32d2a0330db3dcedb135611fcd3dc46f2290ee4ba2089e904e19` | `6a94959e2edaee277ff69815d2331dccb3b65268786b230f9013385a6e2c7501` |
| R5 twelve passes | `planner/runs/argon-expert-selfplay-20261128/outputs/fit-pass12/net.json` | `855121320b6fa5edc5a42668937d4eac53eac5aab89cab18d47472f737408631` | `8258ff30969b5377a7dadd3da50107f8cd03cda719f3c69837a41023f7a2c652` |
| Original V6 parent | `planner/runs/argon-repair-20261128/assets/v6-init/net.json` | `aa17107092cbf349748d7b14fe94adb113c66c7a51c102a05bca20e4c3fa9522` | `d4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1` |
| Original G8 opponent/critic/openers | `planner/runs/meta-learning-repair-20261127/assets/g8/net-008.json` | `e8a50b26f24a29abe3ca1d8585a33b2459c3df89c1817b3382ec33199f4c7412` | `c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab` |

Every candidate and parent uses its named actor, **original G8 critic and G8
value mulligans**,64 simulations, cpuct .75/fpu .2, one knowledge-safe hidden
world, no noise/temperature/fast branch, certified-win guard1,024 nodes/depth32.
Opponent is original G8 at64 with its own critic/openers. This deliberately
differs from R5's self-critic composition and must be recorded explicitly.

Keep the exact twelve-pair source bank
`planner/runs/meta-learning-repair-20261127/data/bank-train.json`, SHA256
`7556db367a0474feb690320035463c060f7609fb9171959b526727a83ee9a557`.
Keep encoder SHA256 `1b2576e8aa3875d3b86b52cb89da6c0818e94e3b64ba62a8119742297f16a89f`
and graph SHA256 `385e8f58db8b4a317bf5d9e68ae26c5863a6a45b40412c1cfcd8625fc21a7a81`.
Amber/Sapphire, Amethyst/Emerald and Ruby/Steel stay outside this experiment.

## Matched schedules

| Purpose | Pair IDs | Deals / games per evaluated actor | Sampling identity |
| --- | --- | --- | --- |
| Reused R5 development |98,240,000,000..98,240,000,095 |96 /384 |`argon-expert-selfplay:development-001` |
| Independent gate |98,280,000,000..98,280,001,007 |1,008 /4,032 |`argon-frozen-critic:gate-001` |
| Confirmation |98,290,000,000..98,290,001,007 |1,008 /4,032 |`argon-frozen-critic:confirmation-001` |

Development refers to R5's unchanged task file, SHA256
`af2acc6ffbbcc09baa746f9552e61c43aacd90790b2d33b433424fe8dc55b305`;
R6 writes a reference manifest, never rewrites R5 files. No98.27B development
block is used. Root must verify historical disjointness of the prospective gate
and confirmation blocks and approve their frozen files. Each deal has all four cells:
both starting players × both physical candidate seats. All three actors and
original V6 parent use the SAME development tasks/decks/deals. Preserve the
provided bank's twelve-pair balance and exact sampling procedure; never choose
matchups from R5 outcomes. Mark every game schedule/output evaluation-only.
The frozen evaluator's `pilot_seed(seed,side)` depends on task seed and logical
side only, not the display name. These comparisons therefore share starting
deals and initial per-side pilot RNG seeds. Different decisions can still change
later RNG consumption; do not claim every later sampled world remains identical.

## Existing execution paths, conditional verification only

The existing frozen `argon-repair-20261128/bin/eval_games` interface supports
`--a-value-net` / `--b-value-net` and mulligan-net overrides. Exact commands must
bind original G8 as critic and opener on the actual actor's physical side,
including seat reversal. Do not reuse R5 self-critic settings by relabelling.

The existing `chain_repair_probe` SOURCE supports the required guarded
frozen-critic composition: `configured()` sets both `set_value_card_net(Some(g8))`
and `set_mulligan_card_net(Some(g8))`; actor may be original G8 or V6. Its CLI is
`--cases --original-source --net --g8 --encoder --out`, with optional
`--max-seconds`, `--shard-index`, `--shards`. Reuse the fixed179 cases without
regenerating them (96 proof/83 pair diagnostics), seed
98,080,000,000, case SHA256
`881166ae341f2eafc315bc50c9bb1944fcc782f1e86460e9df8ad54679d36e6c`
and manifest SHA256
`c220fe3e009644f753deb12508ff526ec7f3a292aacfbe30b62609401ce68f1e`.

Inspected source:
`worktrees/argon-full-policy-20261128/crates/planner/src/bin/chain_repair_probe.rs`,
SHA256 `113794e70ad92a3abcd88868b3e939aabe7ac90cfc81d7f7f5c3e6585e1eb083`.
Archived R1 wrapper metadata records binary SHA256
`edefa35500f58fd30f0bc3d57163024c8ab554a777725162fe980facaeb32764`.
These are source/archive facts, not a fresh binary verification. Before reuse,
root must check the actual Air executable/hash, frozen source manifest and
compiler/runtime bindings. Its output format is
`lorcana-repair-development-probe/1`, settings `critic="originalG8"`.
The R4 self-critic probe has a different composition and cannot substitute.
Reuse old G8/V6 probe controls only if their complete cases, actual settings,
hashes and transitive source/runtime evidence match; otherwise bounded fresh
probes of those same fixed cases are required. No new audit program is proposed.

Reuse R5's saved-game knowledge auditor, replay validator and explicit core
binding, retaining all original runtime IDs. Extend bookkeeping to bind the
existing R1 frozen-critic probe if necessary; never ignore Git/compiler/source
differences. Every development/gate/confirmation shard needs its explicit replay
knowledge audit with exact task/source coverage, each-ply and final-state checks,
zero errors and hash-bound artifacts. Absent native counters never mean zero.

## Shared remaining resource budget and review

R6 receives **no new180-minute allowance**. All R5 and R6 claimed→finished Air
wall time, including failures, remains charged to the original10,800-second
global contingency cap. Use the existing supervised ledger, e.g. `r5-r6-*` job
IDs and resource declarations in R5's prepared-request tree; do not evade it by
starting a fresh run-root ledger. One heavy job, at most four workers, AC-only.

R6 development declares650seconds TOTAL: four complete384-game comparisons,
each capped at150seconds including its saved-game knowledge audit, plus five
complete179-case probes capped at10seconds each. At activation the actual
remaining ORIGINAL development allowance must be≥650seconds (R5 used about530
of its1,200seconds; the actual ledger is authoritative), and the global ledger
must also have≥650seconds. Gate and confirmation each remain≤1,500seconds within
their UNUSED original category/global allowance. Native jobs remain≤1,500seconds.
Admit a phase only when its full declared allowance fits the actual remaining
ledger. No fitting/collection budget is reused for new learning. Insufficient
budget means preserve a blocked or incomplete trial; no smaller sample, new seed,
relaxed threshold or hidden reset. Historical frozen-critic384-game native times
of112–128seconds motivate the150-second cap, but do not guarantee completion.

Only draft documents are prepared now. After the actual R5 result, root must
review this activation condition, remaining resources, unchanged checkpoint
hashes, exact tasks, all commands, probe/game/auditor binaries, source/core
binding, immutable pins and `SELECTION.md` before any R6 job. Proposed outputs
are `analysis/development-summary.json`, `selected-candidate.json`,
`gate-score.json`, `confirmation-score.json`; none exists by virtue of this plan.
