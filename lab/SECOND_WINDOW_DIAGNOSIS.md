# Checkpoint diagnosis and second training window

November 15, 2026. The latest archived checkpoints were tested before changing
their implementation. The new local authorization ends at **8:24 p.m. Eastern**;
preparation and testing count toward those eight hours. Paid-spend limit: **$0**.

## What the latest checkpoints actually learned

The numerical diagnostic completed **2,496/2,496 games**, with no unresolved
games or recorded errors. It used immutable r3 source, fresh reserved seed blocks,
swapped starting seats, three generated common decks, and two labeled opponents.
The comparator is the earlier continuation checkpoint, not an untrained policy.

| Pilot on common decks | Earlier baseline wins | Latest wins | Paired rate change, 95% block-bootstrap interval |
| --- | ---: | ---: | --- |
| Neural | 82/192 | 136/192 | +28.1 points [22.9, 33.3] |
| PPS | 42/192 | 2/192 | −20.8 points [−27.1, −14.6] |
| Voyager | 41/192 | 43/192 | +1.0 points [−3.1, 5.2] |

Against the evaluation-only heuristic specifically, neural improved from **3/96
to 43/96**. Its own builder/pilot pair improved from 30/64 to 43/64, but its decks
under a shared reference pilot scored 48/64 versus 49/64: deck improvement did
not replicate clearly. These results supersede the strength interpretation of
the earlier four-game probe; they do not establish competitive or meta strength.

Switch's unchanged nine-game checkpoint completed four additional matches against
the reference with zero wins, zero errors and 72 local model calls. Four matches
are descriptive only. Inference took about 373 seconds, illustrating the large
sample-efficiency gap relative to the numerical tracks.

Artifacts are in
`output/experiments/second-window-20261115/baseline/` and `baseline-switch/`.
All diagnostic fixtures and outcomes remain evaluator-only. They are not replayed
into training, used for fitness, or used to select learner checkpoints.

## Why play was weak, and the implemented changes

1. **Some different moves looked identical to the learners.** In 68 deduplicated
   own-training episodes, 951 semantically different legal actions occupied 454
   identical legacy-feature groups. Branch meaning, discard choices, ability
   identity and public zone context were missing. Public decision context and
   richer state/action representations remove all observed semantic aliases in
   that sample. This is sample evidence, not a proof of collision freedom.
   The old feature prefixes remain exact, preserving learned policies.
2. **The neural update had limited capacity and inefficient credit assignment.**
   A residual actor/critic starts with exactly the learned legacy probabilities,
   then trains on four completed games per clipped PPO update with Adam, temporal
   advantage estimates, entropy regularization and gradient clipping. Forced
   choices train the critic without diluting actor credit. The frozen legacy
   policy and an independently continuing legacy control are retained. Only
   terminal wins/losses supply game rewards; no action preferences or strategy
   recipes were inserted. A 128-game own-training smoke completed without errors
   and produced 32 optimizer batches; this verifies operation, not stronger play.
3. **Program search wasted mutations and sometimes regressed.** Scoring leaves
   now use action-varying features, thresholds use unsupervised quantiles of own
   observations, and proposals separate deck and pilot mutations. Incumbents and
   candidates receive matched four-game opponent/shuffle cohorts. Restoration
   no longer generates and discards three unused mutated decks. Legacy programs
   remain intact; stale cohort fitness is reset when representations change.
4. **Voyager confused appearing in a win with helping to win.** Skill discovery
   and actual execution outcomes now have separate counters. Retrieval checks
   public context and legal continuations; bounded applicability memory records
   failed and completed starts. The fallback pilot now learns instead of remaining
   uniform. Legacy skills require revalidation against this track's own winning
   histories before using the richer representation.
5. **Opponent history was too short.** Each track keeps a 32-snapshot temporal
   reservoir plus chronological anchors from its own earlier runs. Training
   opponents remain uniform, current or same-track historical policies. No
   reference pilot, other track's experience, or evaluation result enters training.
6. **Switch had a throughput and reliability bottleneck.** Redundant public
   card facts are compacted without dropping active facts, stable prompt prefixes
   can reuse the local backend cache, and a retryable request timeout is separated
   from exhaustion of the authorized campaign budget. A stalled Switch worker
   no longer prevents scheduled evaluations of the other tracks.

The implementation uses the published [PPO](https://arxiv.org/abs/1707.06347)
and [Adam](https://arxiv.org/abs/1412.6980) equations. No external game engine was
consulted. Card semantics and the pinned 1,227-card Core pool are unchanged.

## How this run will be judged

`training_window.py` runs neural, legacy neural control, PPS, Voyager and Switch
independently. Private atomic checkpoints, content-addressed model blobs and an
append-only result journal support recovery without inventing outcomes or
repeating external model calls. Source hashes are frozen for the live run.

A separate scheduler freezes checkpoints for a broad numerical comparison after
roughly two hours and again with 90 minutes remaining, plus a smaller full
builder/pilot matrix including Switch. Fresh seed blocks are reserved for every
attempt. Evaluation outcomes never flow back to training. Timeouts, errors and
incomplete cells stay explicit; a completed evaluator process alone is not proof
that every scheduled match finished.

The initial run started at **1:26 p.m. Eastern** with all five worker processes
present. Its full suite passed **981 tests**; the 27 runner tests also pass
with the subsequently added interrupted-game lifecycle regression. Source hashes
match the verified version. Voyager imported its 16 saved own wins and eight
recent episodes; none of its 128 old macros had a matching valid consecutive
sequence in that bounded evidence, so those macros remain archived rather than
being given invented proof. Programs and lifetime outcomes are preserved.

Startup caught a further Switch bug: at 75 actions, a decision exceeded the
48,000-character prompt budget. The nominal group selector still embedded every
option in its routing prompt. The short run was stopped and archived before
editing executable sources. Its completed learning and pending neural batch are
retained for the corrected continuation. Incomplete games receive no reward.

The corrected selector uses randomized bounded comparisons: every candidate is
considered, and model-selected winners advance with their original action indices.
Requests are checked against the declared UTF-8 byte budget and a 24-option cap.
A lossless dictionary codec removes repeated facts when needed; irreducibly
oversized comparisons still fail explicitly. This changes serialization and
selection mechanics, not the win objective or the set of offered actions.

Cross-window recovery was also tested on the actual stopped neural checkpoint:
three completed pending games plus one new own-training game produced exactly
one PPO batch (113 to 114). The old state, journal and progress files were unchanged.
The separate legacy control retains its own learned weights, history and RNG.

The corrected continuation, **`run-r2`**, started at **1:42 p.m. Eastern** and
retains the original **8:24 p.m.** deadline. All **993 tests** pass against its
frozen sources. Launch verification confirms V2 inputs, changing neural residual
weights, the unchanged legacy neural prior, the control's separate origin, and
recovery of two committed Voyager journal results without changing the old run.
The first actual Switch game then **completed in 96 actions**, with no pilot
errors, invalid indices, timeouts or engine errors. Its terminal outcome updated
the episodic memory, and the worker continued. This verifies operation of the
corrected path; one game does not establish improved strength.

The main unresolved question is whether these changes improve play and deck
quality on fresh games. Neither training throughput nor training wins answer it.
The diagnostic also found missed immediate winning quests (52 of 183 such neural
decisions, 82 of 121 for Voyager). These were engine-verified opportunities,
not a promise that the legacy observations made every consequence obvious. They
were not converted into a hardcoded winning-action rule or a shaped reward.
The learners still need to acquire tactical reliability from terminal outcomes.
There is still no demonstrated novel combo or meta-deck recovery.

Live pointer: `output/experiments/active-training.json`.
Read-only progress: `python3 training_status.py`.
Run directory: `output/experiments/second-window-20261115/run-r2/`.
Touch that directory's `STOP` file to request shutdown. The display may sleep;
the supervisor's process-bound idle-sleep assertion keeps training alive.
