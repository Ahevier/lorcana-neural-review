# Policy-only training control — November 28, 2026

G8 remains accepted. Deck search/mutations and long runs remain OFF. All neural
work, tests and game replay run on the Air; the Pro serves copied metadata.

The verified target/V6 encoding fixes remain in place. R6's frozen-critic
candidate failed its independent4,032-game gate at50.5704%, so no R6
confirmation or long run started. Its rejected results and failed wrapper
evidence remain preserved.

R7 isolates ONE training change: the existing generic trainer's value-loss
weight changes from1 to0. It independently starts from the same original V6
checkpoint, uses the same96,500 expert records, identical12-pass recipe,
optimizer, regularization, sampling, seed and split. No data, decks, rules,
architecture, source targets or search settings change. All gameplay uses
original G8 critic and opening-hand model. Actor value diagnostics are unused.

## Completed fit

The exact fit completed2,130 updates /1,090,560 uniform-state draws in34.32
native seconds, with finite weights and successful outer-supervisor validation.
Held-out policy loss changed1.089447→1.065081. Raw row top-choice agreement
changed74.091%→72.655%; neither metric is a playing-strength verdict.
The actor's unoptimized value MSE changed.513708→.599538; G8 supplies search
values instead.

Header SHA256:24db408ec52d253e8b16e2a425c079aef8741d1c295888132219bd4099fd29c7.
Weights SHA256:746bb709dcd263ce88ac63ee502780bce0d7ceb5742e93e5a471273779651f63.

The Air passed the seven recorded fit-contract checks, corrected14 budget
checks and13 new adapter checks. An initial missing test-fixture file and a
root-authored check-wrapper quoting error were preserved and corrected; no
model ran in those failed setup jobs. No production budget or scoring rule
changed. The same10,800-second actual global ledger includes all R5/R6/R7
spending and failures; R7 never resets prior spending.

## Completed development selection

| Player with original G8 critic/openers | Wins–losses | Score vs G8 |
|---|---:|---:|
| Original V6 parent (cached R6) |194–190|50.521%|
| Joint-loss12-pass actor (cached R6) |206–178|53.646%|
| Policy-only12-pass actor (R7) |199–185|51.823%|

All384 new games and explicit replay/knowledge checks completed cleanly.
Compared with the parent, the paired change is+1.302 points (95% interval
−3.692 to+6.296); versus the joint-loss actor it is−1.823 points
(−6.426 to+2.780). Neither establishes an improvement. Development deals are
reused and explicitly labelled; no new control games were played.

All179 fixed probe cases completed:96/96 guarded certified-set membership,
78/96 before the guard, pair proxy48 (original G8:52). An action outside the
known certificate set is not thereby proved nonwinning. These diagnostics
cannot qualify the player.

The fixed one-candidate eligibility rule selected the finite actor because its
development score exceeds50% and the original parent, with no guarded proof
loss. Immutable selection SHA256:
`b50a265d02e1916d901d2a555163c8be6e40f4e669bdfa46e9dced6f863bbc6c`.

## Independent qualification

The reviewed gate uses4,032 fresh games /1,008 deals, all four starting-player
and physical-seat cells, pair IDs98,300,000,000..98,300,001,007. Only a full
score≥52% with one-sided95% deal-cluster lower>50%, zero incomplete/missing
games and zero engine/replay/knowledge failures can open a separate unchanged
4,032-game confirmation. No pooling or interim outcome-based decisions.
Root approved actual gate-map SHA256
`6c32515118aad519453d40230a69ed9f2ce00556b4f32f2bbd81b76a44e63e24`.
The independent gate is complete and FAILED:

- 2,031 wins,2,001 losses,0 draws:50.3720% against G8.
- 95% deal-cluster interval:49.0809–51.6632%; one-sided95% lower:49.2885%.
- All4,032 games /1,008 deals /12 shards are present. Zero engine errors,
  unfinished or missing games, replay failures or knowledge failures.
- Candidate weights remain746bb709dcd263ce88ac63ee502780bce0d7ceb5742e93e5a471273779651f63;
  the deployed composition used this actor with original G8 critic/openers.
- Verdict SHA256:106006719c085624ee29b83b7400947725b56538f1a643b385f7ebe80bc5bfdf.

No confirmation, further fit, model promotion, deck mutation/search or long run
was authorized after this failure. G8 remains accepted. This result does not
establish stronger gameplay despite lower held-out policy loss.

## Outcome of the repair work

The verified target, guard-recording and V6 action-encoding defects are repaired
in private source commit d4a1381 and tested on the Air. The source and verification
details remain in ../argon-repair-20261128/REPORT.md. Repairing those defects and
proving a stronger neural player are separate deliverables; only the first is
complete.

| Bounded attempt | Fresh4,032-game score against G8 | Qualification |
|---|---:|---|
| R1 sparse verified corrections |49.826%|Failed|
| R2 full teacher policies |49.975%|Failed|
| R3 policy-head-only fit |50.322%|Failed|
| R4 value-head-only fit |51.538%|Failed fixed52% bar|
| R5 fresh expert games,joint policy/value fit |Not opened|Failed development selection|
| R6 R5 actor with frozen G8 critic |50.570%|Failed|
| R7 policy-only fit with frozen G8 critic |50.372%|Failed|

These are separate trials, not a pooled sample or a new selection rule. R4 had
the highest observed fresh score, with its individual95% interval50.269–52.806%,
but it was not confirmed and must not be advertised as an adopted stronger bot.

Concrete learning-pipeline evidence: R5's joint fit drove training value error
down while held-out value error and self-critic gameplay worsened. Substituting
G8's critic recovered much of that reused-development decline. However,R6's
fresh gate remained near50%, and removing the auxiliary value loss entirely in
R7 also failed its fresh gate. Thus the experiments expose value generalization
problems but do not establish that fixing value loss alone solves the playing-
strength bottleneck. Architecture, action aliasing or additional training scale
must not be asserted as the remaining cause without new evidence.

All native neural work, builds, tests and engine replay ran on the Air. The Pro
performed source preparation, metadata/report review and read-only dashboard
serving. The tested repair is an isolated build; accepted/public G8 was not
silently replaced. The finite work has stopped without starting a longer run.

Dashboard: http://127.0.0.1:8781/?run=argon-policy-only-20261128&view=overview
