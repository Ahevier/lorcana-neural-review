# Active repair handoff — root/operator coordination

User instruction: fix verified training/encoding issues ON AIR, keep mutations OFF,
prove an updated bot beats G8 BEFORE another long run. Continue toward actual
playing strength; do not claim development scores or loss improvements suffice.
No long run, automatic promotion or deck mutation is authorized by these plans.

All builds/tests/inference/training/search/games AIR ONLY. Pro may prepare source,
read/mirror metadata, back up files, and display the read-only observer.
Root owns REPORT.md. Agent argon_air_operator owns ALL Air operations under the
existing AC supervisor, one heavy job at a time, <=1800sec/job, max4 workers.
Do not restart Air supervisor or game servers8770–8775.

## Current stage

R4 source and prospective PLAN/SELECTION approved. Native24 and Python37 focused
checks PASS. Both new self-critic controls completed179/179, zeroerrors. Root read
actual1704-input fit command and APPROVED exactr4-007 launch plus all7development
comparisons/all6candidateprobes. CommandSHA
7db78e9244628656fd002927683280db29cccdeeee29e63e50a84e1d91a0aa9a;
requestSHAd3f7e53641d83b7b285e1b3bb68e8df2aca610ad4b9c2e2a7f646faa7ec09a6e.
Fit completed1024steps/131072draws/14.499sec; all6finitearchives preserved.
Rawpolicy identical all30393records/allcheckpoints; nonvalue734768bits unchanged.
OrdinarytrainMSE.08119665→.05987991;dev.07426913→.05918683;proofdev
MSE.06941027→.08951504. ALL7x384development games and6candidate179case
selfcriticprobes are running; no gate yet. Actual self-critic
composition, allnonvaluebits/rawlogitparity mandatory. ROOT must read complete
selected-candidate before gate. No new recipe, confirmation, mutation or longrun.

## Sources and inputs

Lab L=/Users/alexhevier/Downloads/brain/lorcana-lab.
R4=L/planner/runs/argon-value-head-20261128.
Private native source W2=L/worktrees/argon-full-policy-20261128.
NEW chain_value_head_fit.rs sourceSHA
7f0fe43604a75664b490a0ff0bb08fc5765dd7ef119f353b7d7b7828a0d851d9.
NEW chain_value_head_probe.rs sourceSHA
aed3292cf445660bca8c83be367f30408ff5f385004e07d4399faa7e52562ae9.
Preserve every earlier failed source/log/manifest/binary/model. No old core files
changed; new fitter/probe are isolated additions. Native tests run only on Air.

Initialize exact R3 step1024 selected by its fixed development games:
L/planner/runs/argon-head-only-20261128/outputs/fit-001/snapshots/step-1024/net.json.
Header086b1c9b021781c52b43a1105cc6d0d15ebf09288792f8acee886aad6b7e0173.
Weights90a88b4b5211901e9230e615628845f9b5102f577b05efd45e9ec03b57838aa2.
R3 selectionSHA da33bd3904bb2a871fed2a00ea1f46d76f0027899c96b8ce4dcaec2e3c9e326c.
R3 fitSHA8986b353345e0583a6712bb427601b52d6d26ded5ed9bb119543025be2b811df.

R2 immutable data L/planner/runs/argon-full-policy-20261128/data/final,
30393 records (22444train/7949dev; original deal split).
LabelsSHA02a574eaf19d682435c5f96e876e44a49e3636094e9670f366a53f57f874925a.
Ordinary29805 records have4stored1024sim teacher worlds; proof588 with validated
whole winning sets. Value target mean4 root_value, root-mover perspective; proof+1
ONLY certified evidence. Never carrier CNR value/z. q_weight1/value_weight1.
Only WV/BV129params train; other734768 frozen bitwise (including policy).
OriginalR2 policy CE reference remains95%teacher+5%ORIGINALV6; proof conditioned
ORIGINALV6. It has zero gradient toWV/BV, constant diagnostic only.
Uniformbatch128, Adam1e-4,2threads, seed98320000000,1024steps max/1600sec.
All6finite archives32/64/128/256/512/1024 mandatory, train/devMSE+rawlogitparity.

## Actual player and fixed protocols

Candidate MUST be BOTH actor and critic. G8 remains mulligan/opening delegate.
Old probe hardcodedG8critic and cannot certify this composition; use NEW self
probe with identity.critic==candidate and settings critic candidate:self.
Parent and G8 controls rerun new probe (done). All6archives get same179cases.
All7models(parent+6) get384development games on96deals, seed98200000000..095,
sample argon-value-head:development-001. Score>.5 AND>parent, per-case guarded
proof safety. Rankscore then earlieststep. Never MSE/CE/proxy select.
ROOT reads full immutable selection before gate; ONLYonecandidate.
Gate98210000000..1007, sample argon-value-head:gate-001,4032games/1008clusters.
Confirmation98220000000..1007, sample argon-value-head:confirmation-001.
Each separately>=52% ANDone-sided95%deal-clusterlower>50%, zeroerrors/missing/
unfinished/replayfailures. ROOT reads passinggate BEFOREconfirmation. Neverpool
or change weights between. No long run/promotion/deploy automatically.

Gameplay remains frozen R1/bin/eval_games SHA
b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af.
64sims, known1world, cpuct.75/fpu.2, sameguard1024nodes/depth32,4workers.
Exact supplied1900deck bank unchanged,12pairs; three reporting-only pairs absent.

## Runtime source binding (approved narrow metadata difference)

Game engine actual commit a62b6e1062a7783f8b3575842994a0aa936904d3/dirtytrue;
new probe c8d4d4ab113e85fdf4c1246c605a494d916ab531/dirtyfalse.
Same Rust1.100/compiler/profile/crate/graph. Preserve both raw identities.
R4/inputs/core-runtime-binding.json SHAf0a514a4...d383f1 proves ALL770 frozenR1
source files byte-identical toW2, hashesbinaries/manifests/models/actualcontrols.
Root read and approved exact binding and validator implementation. Only cross
probe/game Git labels may differ under this explicit proof. Within games/probes
runtime exact. Native game binary unchanged.
PLAN8545ef83...151587 andSELECTIONb6677c16...23e79 already pinned by controls:
KEEPIMMUTABLE. Separate CORE_BINDING.md(addendumSHAd236ea4e...d00b51) is pinned
with binding+all transitive files beforefit. No old hashes/commands rewritten.

## Prior attempts (all preserved, none promoted)

R1 sparse repair49.826%/4032, R2 full-policy49.9752%/4032,
R3 head-only policy50.3224%/4032(2029W2003L). Allzeroerrors and failedbar.
R3 selecteddevelopment55.208% did NOT reproduce; don't overclaim it.
Teacher G8 1024vs64 scored62.5%/384, teacheradvantage only, NOTtrainedgain.
DiagnosticR2 ordinarytrainCE1.255573→1.213561,dev1.265666→1.274220; optimizer
fits source but generalization weak. Equal-feature KL floor tiny~.002, notproof
architectureceiling. R3headfreeze modestCEgain notoverall strength.

## UI and remaining actions

Pro observer PID28375 exact Python3.13 -B -m observer.server --port8781.
Do NOT touch8770–8775. R4 served now; Air32reader checks+JSCparse PASSED. Root PIDverified/reloaded
ONLY8781 and observedmetadataAPI correct129/734768,28MSErows,value_onlytrue,
G8accepted, no mutations/strengthclaim. No Pro inference/tests.
R4 new URL /?run=argon-value-head-20261128&view=overview.

Next: finish ALL7development/eightprobe comparisons and READ immutable selection.
R4strengthwrapper494bfe...220686 hasroot sourceapproval;19focusedAirchecks
authorized atnaturalboundary. Then gate onlyifqualified and root
reviewed, confirmation onlyifpassinggate and rootreviewed. Keep progress truthful,
allmutationsOFF. Rootupdatescanonical REPORT with actual outcomes; no false win.
