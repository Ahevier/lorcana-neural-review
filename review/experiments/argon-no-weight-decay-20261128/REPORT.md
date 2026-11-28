# Weight-shrinkage control — November 28, 2026

**Complete: the candidate failed the short gameplay screen. G8 remains accepted.**
Deck mutations/search, automatic adoption and long runs are off.

This repeats R7's short policy-only fit with one change: generic optimizer
weight decay is zero instead of.0001. The original V6 initializer,96,500 expert
records, sampling/split, seed,12 passes/2,130 updates, learning rate and all other
settings are unchanged. The card reader's separate residual decay1/drop.25 are
also unchanged. Evaluation uses the candidate policy with G8 critic/openers,
64 simulations and the same winning guard on unchanged provided decks.

The Air passed39 focused checks. The actual fit command was verified against the
completed R7 command; only the decay setting and output paths differ. Final
unused WV/BV weights must remain bitwise unchanged, or the fit is invalid.

## Actual result

The fit completed2,130 updates /1,090,560 draws in34.297 native seconds with
finite weights. The unused WV/BV sentinel passed: both byte-slice hashes are
`45328fa25b4de4f74cb7c6dff49ea526666032ae8cd61cbc22817331ecb9a53b`.
Disabling generic decay therefore removed the demonstrated optimizer-only
changes in that unused head. This alone is not a gameplay improvement.

Held-out policy loss changed1.089447→1.064955; raw teacher-top-choice agreement
changed74.091%→72.336%. These are fitting diagnostics, not strength claims.
The actor's unused value error changed.513708→.570657; G8 still supplied every
deployed search value and opening-hand choice.

| Player, all with original G8 critic/openers | Wins–losses versus G8 | Score |
|---|---:|---:|
| Original V6 parent, cached R6 |194–190|50.521%|
| Previous policy-only fit with generic decay, cached R7 |199–185|51.823%|
| Same fit without generic decay, R8 |184–200|47.917%|

All384 games /96 four-cell deal clusters completed, with zero engine errors,
unfinished/missing games, replay failures or knowledge failures. R8's95%
deal-cluster interval versus G8 is43.833–52.000%. The paired R8-minus-R7
difference on these same deals is−3.906 percentage points, with95% interval
−7.411 to−0.402. These are reused-development results, not a fresh qualification
or an estimate of all possible training recipes.

The complete179-case probe retained all96 guarded certified finishes, with no
individual guarded-proof drops. Before guard intervention it chose a known
certified root in79/96 cases; the pair proxy score was49. Neither diagnostic
overrides the failed gameplay eligibility rule.

The predeclared selector wrote `no_candidate`: score did not exceed50% or the
original V6 parent. **No fresh gate, confirmation, further fit or long run was
started.** Disabling generic weight shrinkage did not improve this controlled
test. The saved weight-erosion behavior is real, but removing it is not a
demonstrated solution to the learning plateau. Dormant units and other proposed
changes were not altered or tested in this attempt.

Header SHA256: `799c5b7a8c6e229d64359ed1d982740c4debcafe6027da5ecdfcd953faa6ef64`.
Weights SHA256: `d5cabef94a65bd4b87a5eeb5f1d682eb1c2de11b02c2f7a38e902b6b309668c9`.
Complete selection SHA256:
`cc0c10abc047956b42a908647ef39eb0181af57a1112a443945d01923ce9b590`.

## Preserved prospective qualification rule

The same384 development games and179-case safety probe precede qualification.
Cached R7/R6 controls use identical development deals; no new control games.
An eligible candidate must then pass a fresh4,032-game gate, and only a pass
permits another independent4,032-game confirmation with unchanged weights.
Each block must score at least52% against G8 with its one-sided95% deal-cluster
lower bound above50%, complete coverage and zero engine/replay/knowledge errors.
Training loss and development scores cannot replace that evidence.

All neural work and checks run on the Air. The Pro only prepares source,
reviews/copies metadata and serves the existing read-only dashboard.

Dashboard: http://127.0.0.1:8781/?run=argon-no-weight-decay-20261128&view=overview
