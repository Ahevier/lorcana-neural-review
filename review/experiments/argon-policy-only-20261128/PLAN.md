# DRAFT — one policy-only ablation

Prospective source/contract review only. No fitting, games, deployment or long
run is authorized by this document. Original G8 remains accepted; mutations and
deck search remain off. R5 and R6 artifacts are immutable.

R5's joint policy/value fits improved policy imitation but failed gameplay;
R6's best unchanged actor with G8 critic scored2,039–1,993 (50.5704%) in its full
fresh gate, below the fixed52% requirement. This motivates ONE ablation: train
the same original V6 model on the same expert records with the value-loss weight
set to zero. This tests whether shared value-loss updates obstruct policy
learning. It does not assume that value MSE caused either prior gameplay result.

## Fixed fit

Reuse `/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/argon-expert-selfplay-20261128/data/expert/`:
96,500 CNR5 records,90,861 training/5,639 held out, all768 completed expert games.
Canonical summary SHA256 is
`e4a44269097ff2dd75971ac1c3865c97acdcef102cbc654561165c575171f7d6`.
Verify the exact flat CNR set and each hash/count against that frozen manifest;
no collection, relabelling, record filtering, correction oversampling or new data.

Start independently from original V6 `argon-repair-20261128/assets/v6-init/net.json`:
header `aa17107092cbf349748d7b14fe94adb113c66c7a51c102a05bca20e4c3fa9522`,
weights `d4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1`.
Use the existing frozen R5 `cardnet_train` executable, SHA256
`dfce19dfcbac5d2622d5528cdb406cccce70ac503c9c284e5d8933b4b402abc7`.

Relative to the actual completed R5 pass12 native command, ONLY output paths
and `--value-weight 0` change. Keep12 passes,batch512,lr.0001,wd.0001,q-weight0,
residual-decay1,residual-drop.25,practice-share0,threads2,seed98,330,000,000,
held-out-every20 and the same initialized model/data. The same uniform-state
sampling/split yields2,130 optimizer updates/1,090,560 total draws. One final
checkpoint only, no loss-based selection or parameter grid. Generic weight decay
remains unchanged, including parameters with zero value-loss gradient.

All inference uses the candidate ACTOR with original G8 CRITIC and G8 OPENERS,
64 simulations,known1,cpuct.75/fpu.2,no noise/temperature/fast branch,guard1,024
nodes/depth32. Original G8 weights
`c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab`.
Bank,encoder,graph and provided twelve-pair deck pool are unchanged from R6.

## Reused development; fresh qualification

Play ONE new384-game comparison on EXACT R5/R6 development tasks SHA256
`af2acc6ffbbcc09baa746f9552e61c43aacd90790b2d33b433424fe8dc55b305`
(96 deals98,240,000,000..095; all four start/physical-seat cells). Reuse verified
R6 frozen-critic original-V6 and pass12 results as controls; no new control games.
Report deal-paired differences versus both, keeping the shared initial side RNG
seeds and the possibility of later trajectory/RNG-consumption divergence clear.
This is a motivated follow-up on reused development, not unseen confirmation.

Use the existing original-G8-critic179-case probe and its existing fixed case
manifest; compare guarded certified-set membership with cached original G8.
Reuse R6's explicit core binding and R5's saved-game knowledge auditor. There is
no new native program or audit layer. Every new game needs the existing explicit
replay-knowledge audit; absence of a counter never means zero.

Gate:1,008 fresh deals98,300,000,000..98,300,001,007,4,032 games,
sample `argon-policy-only:gate-001`.
Confirmation only after a gate pass:98,310,000,000..98,310,001,007,4,032 games,
sample `argon-policy-only:confirmation-001`. Root must approve actual task/seed
disjointness and hashes. Selection/qualification rules are in `SELECTION.md`.

## Resource and admission boundary

Use NEW R7 BudgetJob with `r7-*` IDs/R7 resource declarations. It retains the
SAME10,800-second actual-wall global ledger including all prior R5/R6 jobs,
failures and optional reporting; no spending reset. Additional R7 category caps:
fit300s,development300s,gate1,500s,confirmation1,500s,preparation600s,reporting180s
(4,380s maximum, also limited by actual global remainder). One heavy job,≤4
workers,training threads2,AC-only. Failed/partial phases preserve their evidence;
never reduce samples, change a seed/recipe or relax the gate to fit a deadline.

Before the fit, root must approve this exact one-change contract, source and
executable hashes, actual corpus/init identities, native command, shared budget
and all immutable inputs. Check actual completed outer-supervisor status before
admitting a fit. Bind only the canonical data/build and directly used controls;
do not recursively refit or reopen old experiments. Any later qualification
still needs its exact command/task/resource review. No automatic restart.
