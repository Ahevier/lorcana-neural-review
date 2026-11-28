# Head-only repair — November 28, 2026

**The independent strength gate failed. G8 remains accepted. No confirmation or long run started.**
Deck mutations and deck search remain off. All builds, tests, inference, training
and games run on the Air.

The verified encoding and target fixes are retained. Two earlier candidates
failed independent 4,032-game tests: the sparse repair scored 49.826%, and the
full-policy repair scored 49.975%. Neither was promoted. The deeper-search
teacher's 62.5% result and the full-policy candidate's 54.43% development score
are separate measurements; they do not establish a stronger trained bot.

The full-policy diagnostic established that the optimizer does fit its source
records. Ordinary training cross-entropy fell from 1.255573 to 1.213561, while
separate-deal development loss rose from 1.265666 to 1.274220 by update 1,024.
Certified-finish guidance improved on both splits. Identical-feature actions
accounted for only a small part of the remaining loss. This narrows the observed
failure to poor transfer of the fitted ordinary guidance; it does not prove its
ultimate cause or a network capacity ceiling.

This follow-up changes only which weights may learn: the policy arrays `um`,
`uh`, `bp`, `wp`. Every other parameter must remain bitwise equal to the original
V6 initialization. The exact same records, teacher targets, uniform sampling,
training seed, learning rate and six-checkpoint schedule are retained. A smaller
trainable model may transfer better; that is a hypothesis to test.

All six finite checkpoints and initialization receive the same fresh 384-game
development schedule. Proof safety is checked separately. One candidate, if
eligible, is frozen before an independent 4,032-game gate. A passing gate must
then be confirmed on another unchanged-model 4,032-game block. Each block must
separately reach 52% with a one-sided 95% deal-cluster lower bound above 50%,
complete games and zero errors or failed replays. No score from a failed gate is
used as a training example, and no automatic promotion or long run follows.

The full prospective rules are in PLAN.md and SELECTION.md. Results will be
recorded here when the bounded attempt finishes.

## Verified repairs carried forward

- Search-approved moves can teach the raw policy even when the deployed student
  already chose them. There is no 99% raw-choice retention rule that penalizes
  learning those moves.
- The pre-guard search choice, actual played choice and certified winning set
  remain separate. Different known winning alternatives are all acceptable.
- The V6 action contract removes arbitrary list-position cues and links all
  relevant action participants, including a second Duo base, permission-play
  origin/method and selected singers. Entity references are decoded as
  relationships, not treated as numeric ordinals.
- Training samples states uniformly, without correction oversampling. Ordinary
  targets contain complete four-world teacher policies; no guessed old-action
  alias mapping is used. Actual development games choose a candidate.
- Search avoids redundant actor/critic evaluation and discarded critic-policy
  work. The frozen runtime retains the previously passed parity checks.

The initial repair's full native/Python verification and source identity are in
`../argon-repair-20261128/REPORT.md`. Original G8, earlier failures and source data
remain unchanged.

## Completed fitting

All 23 focused native tests and 43 interface/selection checks passed on the Air.
The 1,024-update fit completed in 14.07 seconds, with 131,072 uniform draws.
All six archives were finite. Exactly 75,328 scoring parameters could train;
659,569 parameters stayed bitwise fixed. Independent checks of every saved
checkpoint's serialized tensors confirmed the freeze.

| Update | Ordinary training loss | Ordinary development loss |
|---:|---:|---:|
| Initialization | 1.255573 | 1.265666 |
| 32 | 1.251168 | 1.263527 |
| 64 | 1.249619 | 1.263802 |
| 128 | 1.247954 | 1.264236 |
| 256 | 1.245241 | 1.264417 |
| 512 | 1.241150 | 1.263832 |
| 1024 | 1.236753 | 1.266142 |

The early ordinary development loss improves more than in the full-network
repair, but these are diagnostic losses, not evidence of improved match strength.
All six candidates and initialization proceed to the predeclared game comparison.
No checkpoint is selected from loss alone.

## Completed development selection

All 2,688 development games and all six 179-case probes validated, with no
guarded-proof drops or gameplay/replay failures. No finite archive was omitted.

| Checkpoint | Wins–losses | Score against G8 |
|---|---:|---:|
| Initialization | 188–196 | 48.958% |
| 32 | 204–180 | 53.125% |
| 64 | 200–184 | 52.083% |
| 128 | 207–177 | 53.906% |
| 256 | 199–185 | 51.823% |
| 512 | 204–180 | 53.125% |
| 1024 | 212–172 | 55.208% |

Update 1,024 was selected once by the fixed game-score rule: **212–172,
55.208%**, versus initialization's 188–196 (48.958%) on those same deals.
All 96 guarded certified-finish cases remained secured. Before guard intervention,
it chose a known certified root in 78/96 cases versus G8's 39/96. Those are
development diagnostics; neither they nor the 55.208% selection score establish
independent playing strength. Its ordinary development loss was worse than
initialization at this checkpoint, illustrating why loss did not select it.

Frozen selected weights:
`90a88b4b5211901e9230e615628845f9b5102f577b05efd45e9ec03b57838aa2`.
Header SHA-256:
`086b1c9b021781c52b43a1105cc6d0d15ebf09288792f8acee886aad6b7e0173`.
The complete immutable decision is `analysis/selected-candidate.json`.

Root reviewed that decision and authorized only its new 4,032-game strength gate
on the fixed 98,180,000,000 seed block. No other checkpoint can be tried on those
deals. Confirmation still requires separate review of a complete passing gate;
no long run, promotion or deck mutation is queued.

Dashboard: <http://127.0.0.1:8781/?run=argon-head-only-20261128&view=overview>.

## Independent strength result: failed

The frozen selected checkpoint completed all 4,032 new games / 1,008 original-deal
clusters: **50.3224% against G8**, with 95% deal-cluster interval
**49.0646–51.5802%** and one-sided 95% lower bound **49.2669%**.
Errors, unfinished/missing games and replay failures were all zero. Checkpoint,
source, task, complete-cell and frozen runtime validation passed.

This fails the unchanged requirement of at least 52% and a one-sided lower bound
above 50%. The development score of 55.208% did not reproduce on fresh games.
No confirmation was run, no candidate was promoted, and no long run or deck
mutation started. The exact result is `analysis/gate-score.json`.

Policy-only fitting has not produced a clear overall strength gain in these
experiments. A separate prospective bounded follow-up is being prepared in
`../argon-value-head-20261128/`: train only the 129 value-head weights against
existing deeper-search state estimates, preserving this policy and all card/state
features bitwise. It must explicitly use that updated value model in search.
This tests a new isolated hypothesis; it does not establish that the old critic
caused these failures. Existing search values are fallible bootstrapped targets,
not true win probabilities or an oracle. All R3 evidence remains unchanged.
