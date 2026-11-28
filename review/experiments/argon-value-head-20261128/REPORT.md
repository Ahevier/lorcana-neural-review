# Value-head control — November 28, 2026

**The independent gate is complete: 51.538% against G8, below the predeclared 52% qualification bar. G8 remains accepted.**
Deck mutations and deck search remain off. All builds, tests, inference, fitting
and games run on the Air; Pro work is source/metadata preparation and file backup.

The verified target and V6 action-encoding repairs remain in place. Three prior
candidates failed independent 4,032-game tests against G8: sparse repair 49.826%,
full-policy repair 49.975%, head-only policy repair 50.322%. Their development
scores did not establish independent strength. No candidate was promoted.

This control preserves the last selected policy exactly and trains only the
129 value-readout parameters (`wv`, `bv`). The other 734,768 parameters must stay
bitwise equal to the parent. It tests state evaluation inside search; it does
not assume that the frozen critic caused earlier failures.

For ordinary positions the value target is the average of the four existing
1,024-simulation search estimates, in the recorded player's perspective. Proof
positions use +1 only with verified certified-winning evidence. These search
values average explored moves; they are fallible bootstrapped estimates, not an
oracle or calibrated win probability. The source data stays unchanged. Only
value MSE is optimized; policy CE has no gradient into the two trainable arrays.

The actual player must use each candidate as both actor and critic, with G8
opening-hand choices. A new isolated proof probe checks that exact composition;
the old frozen-G8-critic probe cannot certify it. The underlying rules engine and
frozen gameplay executable remain unchanged.

Parent and all six finite checkpoints receive the same fresh 384-game development
schedule and actual-composition proof checks. One candidate, if eligible, is
frozen before its separate 4,032-game gate. Only a passing gate permits an unchanged
4,032-game confirmation. Both must independently reach 52% with a one-sided 95%
deal-cluster lower bound above 50%, complete games and zero errors/failed replays.
Losses and raw policy measurements cannot qualify it. No automatic deployment,
long run or deck mutation follows.

The prospective rules are in PLAN.md and SELECTION.md. This report will record
actual results, including failure if the update does not beat G8.

## Completed fitting

The Air passed all 24 focused native and 37 interface/selection checks. Both
actual self-critic controls completed all 179 fixed positions without errors
or replay failures. The new probe records its own build identity; an explicit
pre-fit source binding proves all 770 frozen runtime-source files identical
while retaining the different Git labels. See CORE_BINDING.md and
`inputs/core-runtime-binding.json`. The game executable itself is unchanged.

The bounded fit completed 1,024 updates / 131,072 uniform draws in 14.499 seconds:
128,464 ordinary-teacher draws and 2,608 proof draws. All six finite archives
were retained. Every nonvalue parameter remained bitwise equal to its parent;
all policy logits matched on every one of the 30,393 records at each checkpoint.

| Update | Ordinary train MSE | Ordinary development MSE | Proof development MSE |
|---:|---:|---:|---:|
| 0 | 0.081197 | 0.074269 | 0.069410 |
| 32 | 0.078203 | 0.071819 | 0.072757 |
| 64 | 0.075945 | 0.070004 | 0.075504 |
| 128 | 0.072501 | 0.067381 | 0.079930 |
| 256 | 0.068586 | 0.064681 | 0.085533 |
| 512 | 0.064060 | 0.061815 | 0.087819 |
| 1024 | 0.059880 | 0.059187 | 0.089515 |

Ordinary held-out value fitting improved; proof-value fitting worsened. These
are errors against the saved search/certificate targets, not game win rates.
All seven planned development-game comparisons and all six actual-composition
probes proceed. Neither the loss curve nor a selective subset chooses a model.

## Completed development selection

All 2,688 games / seven models and all eight 179-case actual-composition probes
validated without errors. No finite archive was dropped. All candidates used
their own value model; original G8 still chose opening hands.

| Model | Wins–losses | Score vs G8 |
|---|---:|---:|
| Parent before value update | 209–175 | 54.427% |
| Update 32 | 200–184 | 52.083% |
| Update 64 | 211–173 | 54.948% |
| Update 128 | 193–191 | 50.260% |
| Update 256 | 196–188 | 51.042% |
| Update 512 | 206–178 | 53.646% |
| Update 1024 | 211–173 | 54.948% |

The fixed rule selected update 64: 211–173 (54.948%). Update 1,024 tied that
score, so the predefined earlier-update rule chose 64. The parent won 209 games
on these same deals. **Two extra wins in 384 games are not convincing evidence
of an improvement.** All 96 guarded certified finishes remained secured.

The exact frozen decision is `analysis/selected-candidate.json`. Selected weights:
`98c7e5c47408f6b20011258d84582566524dbdd2ea7cbb87427fd566723b3437`;
header `972577d93c1d9097b9a95bbf9e5d848f44be312cf27c4cf533fea0d0858dd599`.

Root reviewed the full decision and authorized only this checkpoint's new
4,032-game gate, using itself as critic. No model changes or confirmation are
authorized by the development result. Independent test seeds, runtime, proof
checks and pass rule remain exactly as fixed before fitting.

Dashboard: <http://127.0.0.1:8781/?run=argon-value-head-20261128&view=overview>.

## Independent strength result

The unchanged selected step64 completed all 4,032 fresh games / 1,008 complete
deal clusters: **2,078 wins, 1,954 losses, no draws — 51.5377%**. The two-sided
95% deal-cluster interval is **50.2693–52.8061%**; the one-sided 95% lower bound
is **50.4732%**. All engine, replay, unfinished and missing-game counts are zero.
The frozen candidate, own critic, G8 openers, source bank, selection and gameplay
executable identities matched throughout. Native game time was 1,175.582 seconds.

This is evidence of a small aggregate gain over G8 on the specified fixed-meta
schedule. It is not a replication, a proof of particular learned concepts or an
isolated estimate of the value update's effect: the gate compares the complete
repaired candidate with original G8, not R3 with R4 on these same games.

**The predeclared qualification failed:** its lower-bound condition passed, but
its score did not reach 52%. The threshold is not changed after seeing this
result. No confirmation, promotion, deployment or long run is authorized.
Keep the candidate and all rejected attempts; keep deck mutations/search off.

The complete machine-readable evidence is `analysis/gate-score.json`, SHA256
`39efa8097c6ac84bb56753b8c3a3ab9eee08d0e4844ba2394e4c51c0b51d6902`.
The descriptive seat/color breakdown is `analysis/gate-breakdown.json`; color
scores include deck/opponent differences and are not controlled skill gains.

The next bounded repair prepares fresh games played by the already-verified
stronger 1,024-simulation G8 expert on both sides. Its separate prospective
protocol is `../argon-expert-selfplay-20261128/PLAN.md`. At this handoff only the
isolated build, focused tests and one-game plumbing smoke are approved; no fresh
production corpus or learner fit has started.
