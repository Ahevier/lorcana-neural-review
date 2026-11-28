# CardNet repair — November 28, 2026

The verified training and action-encoding repairs are implemented and tested.
**The first playing-strength test failed: 49.826% against G8. G8 remains the
accepted bot.**
Deck search and deck mutations are off. No long run or automatic model adoption
is queued.

## What changed

- Reliable search preferences now teach the raw policy even when the deployed
  student already chose the teacher's move. Uncertain examples preserve a soft
  baseline; improving a previously overruled raw choice is no longer rejected by
  a 99% raw-top-choice retention rule.
- Actual played actions, pre-guard choices and certified winning alternatives
  remain separate. All known certified winning alternatives are acceptable.
- The explicit V6 action contract removes arbitrary list-position cues and adds
  role-specific links for action participants, including a second Duo base,
  permission-play origin/method and selected singers. Original G8 is unchanged.
- Duplicate actor/critic evaluation and unused critic move-policy computation
  are removed. Runtime parity checks passed.

The source repair is committed locally as `d4a1381` on branch
`argon-repair-20261128`. The tested Air binaries and their source manifest remain
frozen; their build predates that bookkeeping commit.

## Data and checks

All 288 original training games replayed to their recorded outcomes, producing
30,393 V6 decision records. All 477 sampled hidden-information invariance checks
passed. No source decks were changed.

The frozen verification sample contained 1,024 positions. Four fresh hidden
worlds per position supplied 1,048,576 root simulations. Each compared move
received at least 64 visits per world. The screen retained 311 preferences in the
original direction and 24 reversals; 689 were uncertain. These are fallible
pairwise search labels, not proofs of optimal play.

The final source contains 588 certified-proof records, 335 verified-pair records
and 29,470 uncertain anchors. The training split is 447 / 252 / 21,745; the
development split is 141 / 83 / 7,725. Sampling is uniform across training records,
with no correction oversampling.

Passed on the Air: 227 native checks (4 historical ignored), the full 3,356-test
Python suite (3 skips), 18 supervision checks, 21 selection-artifact checks,
5 request-helper checks, 6 replay-export checks and 63 focused dashboard checks. Some suites overlap;
these counts must not be added as a unique-test total. Serial and four-worker
verification produced bitwise-identical evidence on their fixed parity case.
The three changed JavaScript files also passed parse-only checks on the Air's
built-in JavaScriptCore; no browser code was executed by those checks.

## What the short fit learned

The bounded fit completed 256 optimizer updates and stopped at the first
predeclared uncertainty-KL breach. It retained admissible archives at steps 32,
64 and 128; step 256 is preserved but ineligible. Actual total draws were
31,743 anchors, 655 proofs and 370 verified pairs. These totals describe the
whole fit, not just the ultimately selected step-64 archive.

The 179 development cases and selection rule were frozen before fitting.

| Same recorded decisions | Original G8 | Migrated, untrained V6 | Selected step 64 |
| --- | ---: | ---: | ---: |
| Known certified winning move before guard intervention | 39 / 96 | 39 / 96 | 72 / 96 |
| Known certified winning move after the common guard | 96 / 96 | 96 / 96 | 96 / 96 |
| Verified-pair decision score | 52 | 52 | 55 |

Pair scores are preferred +1, nonpreferred -1 and outside the tested pair 0.
They are not win percentages. An action outside the known certified set is not
thereby proved nonwinning. The guard already secured every tested proof position
for both models. The improvement before guard intervention is real measured
learning, but does not itself establish a stronger complete player.

Step 64 was the only eligible archive under the fixed development rule. Its
weights SHA256 is
`42aee8a3fafc65f24813102cf7be5453ba0b776bd00cb563ad5be526944d847a`.

## Fresh playing-strength evidence

The first 4,032-game comparison completed. Both players used 64 simulations,
original-G8 critic and opening-hand model, knowledge-safe redeals and the same
winning-turn guard. Games use unchanged supplied meta decks, balanced across the
twelve training ink pairs and both starts and physical pilot seats.

Its result was 2,009 wins, 2,023 losses and no draws: 49.826%, with a 95%
deal-cluster interval of 48.539–51.114% and a
one-sided 95% lower bound of 48.746%. All 4,032 games and 1,008 deal clusters were
present, with zero errors, unfinished games, missing games or replay failures.
It did not establish superiority to G8. No confirmation or long run was started.

The fixed pass rule is at least 52% score, a one-sided 95% deal-cluster lower
bound above 50%, and zero missing games, errors or failed replays. Only a passing
candidate receives a separate 4,032-game confirmation with unchanged weights and
runtime. Blocks are never pooled and no training occurs between them.

Authoritative artifacts are `analysis/selected-candidate.json`,
`analysis/gate-score.json` and, only if earned,
`analysis/confirmation-score.json`. Absence of a result means it has not passed.

The existing dashboard is
<http://127.0.0.1:8781/?run=argon-repair-20261128&view=overview>.

## Bounded follow-up

The separately prepared 384-game migration diagnostic compared untrained V6
initialization with original G8 on fresh deals:199 wins,185 losses, no draws,
51.823% [47.899%,55.747%]. It found no clear encoding regression, but its interval
is broad. It cannot qualify a model for adoption. No gate positions or outcomes
are added as training examples.

The initial repair taught more certified finishes, but the common guard already
secured those positions. A further repair must improve decisions that affect
actual game outcomes; the failed result is preserved rather than promoted.

Of the 252 verified-pair training records,210 already preferred the action the
deployed student had played;42 preferred a different action. The selected
checkpoint saw only98 pair-label draws total, versus7,948 preservation draws and
146 proof draws. This quantifies sparse strategic teaching; it does not prove
that sparsity is the sole cause of the flat gameplay result.

The next bounded attempt is recorded in
`../argon-full-policy-20261128/PLAN.md`: fresh full legal-action teacher policies
on all original nonproof records, uniformly sampled, with separate current-runtime
teacher validation and new untouched strength-test seeds. Its new pipeline source
is isolated in commit22488c0; it changes no model or game architecture.

Three same-position replay windows are exported under `observer/`. One shows the
guarded player changing from end turn to questing with Mirage—Super Recruiter.
Another shows its pre-guard change from inking Hamm—Piggy Bank to a certified
Demona—Scourge of the Wyvern Clan quest; the guard already secured that finish
for G8. A third preserves an unguarded regression. The windows follow the original
recorded trajectory, not a new-model continuation. They illustrate measured
decision changes; the full gate remains the strength verdict.
