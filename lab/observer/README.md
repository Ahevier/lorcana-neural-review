# Lorcana discovery observer

A local dashboard for following pilot learning, deck evolution and evidence for
discovered interactions. Codex owns this directory; Claude's pipeline writes
run outputs according to [TELEMETRY.md](TELEMETRY.md).

From the project root:

```sh
python3 -m observer.server --port 8781
```

Open http://127.0.0.1:8781/. The server binds to loopback. It reads files under
`planner/runs/` and exposes no training controls. Stop it with Control-C.
The phone game server is separate and must remain untouched.

The observer adapts Rust fixed-deck learning and discovery reports, the meta
league, AlphaZero-style self-play loops, and overnight campaigns. A cached, read-only local
process snapshot distinguishes a running experiment from saved file activity.
Process checks refresh in the background and cannot block result requests;
observations older than 15 seconds are reported as unverified.
Missing deck ancestry, interaction tests or telemetry stay explicitly missing.
Historical reports are reporting only; the dashboard never feeds training or
selects weights, decks or champions. Card facts are read locally. Card artwork
loads from the official Ravensburger image host, with a text fallback offline.

Run the focused adapter checks:

```sh
python3 -B -m unittest discover -s observer -p 'test_*.py' -v
```

The agreed work and boundaries are recorded in
[DISCOVERY_HANDOFF.md](../DISCOVERY_HANDOFF.md). Existing scope limitations remain
visible. A restricted-pool ranking run is not full Core meta discovery.

Current views include live stage and generation progress; opponent score curves
with recorded intervals and a 50% reference; self-play volume and network-loss
charts; empirical league mix by ink pair; visual decklists, ink-cost and card-type
charts; ancestor additions/removals; and card-package evidence with artwork.
Select a card to enlarge it and read its text. All 1,227 canonical Core cards in
the local catalog have official artwork references. That is catalog coverage,
not a claim that every experiment uses the full Core pool.

Individual AlphaZero training blocks use freshly generated decks. Their two
visual deck examples come from one actual self-play task and are not ranked.
Periodic monitoring, champion challenges and final benchmark results have separate filters. Meta
league mix weights describe that experiment's field, not tournament popularity.
The page refreshes every 15 seconds while visible. No training controls exist.

Completed AZ runs put final benchmark verdicts first. Checkpoint identity,
simulation budget, confidence interval and sample counts stay attached to each
test; original and continuation results are not combined. These reserved decks
are a reused benchmark. The separate checkpoint-48 timing comparison estimates
aggregate worker-time rather than measuring per-move latency or CPU counters;
it does not establish an equal-time result for checkpoint 76.

Read-only API: `/api/runs`, `/api/run?id=...`, `/api/cards`, `/api/health`.
The card catalog is cached and fetched once per page; the observer never
downloads a whole artwork collection or invokes game/training code.

## CardNet progress

The CardNet views separate implementation, collection of shared starting games,
the reader-by-practice comparison, and subsequent deck discovery. Starting games
are data collection by the existing champion; they do not establish improvement
or evolve decks. Comparison results stay empty until result records exist.
Earlier CardNet scores retain their checkpoint and experiment labels.

Coverage separates abilities with at least one recognised fact from combinations
the practice generator can construct. Temporary experiment holdouts are shown
with card artwork and remain distinct from engine exclusions. Full eligible Core
is the intended pool for subsequent discovery. A run log describes recorded
status; only a recent local process check establishes whether it is running.

## Visual exploration

The Decks view now contains selectable saved deck families, parent/child branches,
exact card additions and removals, full card lists, and a matchup map. Matchup
cells retain their judging pilot, purpose and sample counts. Missing results
stay blank; a reverse result is derived only from compatible recorded wins and
losses. A historical source selected inside CardNet remains explicitly separate
from the current training experiment.

The Watch view reads 32 saved public diagnostic position pairs from the earlier
T36 experiment. Select situation A or B and compare saved checkpoint choices and
search allocation on the same position. These are alternative positions, not
consecutive moves in a game. No board transitions, raw network priors or winning
continuations are invented. Individual positions do not establish overall skill.
Opponent hidden identities remain excluded, and the new final test stays closed.

Additional read-only endpoints are `/api/moments?run=<run-id>` and
`/api/moment?id=<moment-id>`. The adapters do not load an engine or run a search.

## Current coherent-deck transfer run

Open `http://127.0.0.1:8781/?run=meta-transfer-20261125`. This fixed-deck experiment
uses collected coherent source lists. It trains twelve ink pairs and reports
playing-skill transfer on three withheld pairs; it does not evolve new decks.
The Overview and Learning views show each Mac's actual progress, fitting losses,
equal-budget checkpoint checks, selected checkpoint and automatic recovery
decisions. Remote process evidence expires after 90 seconds rather than turning
an old heartbeat into a claim that the Air is still working.

The Watch view now supports complete, legal game replays from this experiment.
It opens a short clip around the relevant decision, with jumps to setup and
result, playback, a step slider, full-game mode and official card artwork.
The recorded game's player is separate from the later checkpoint being compared:
generation-one source games were played by A005. Same-position comparisons use
64 simulations per checkpoint and repeat with a second shared hidden-card seed.
Observed sequences, changed decisions and proven improvements are distinct
evidence levels. Illustrative examples do not measure concept mastery.

The output-only producer in the run's `concepts/` directory replays deterministic
samples of completed training games with the exact frozen Rust engine. It shows
the fixed viewer's hand and public board, hides the opposing hand and deck order,
retains source/checkpoint hashes, and verifies the recorded winner and turn.
It uses one low-priority reporting thread, follows new completed checkpoints,
and stops by the authorized morning deadline. Neither it nor the HTTP server
reads final test positions or sends evidence back into training.

The existing output bridge includes source-linked examples and decision sequences
in `MORNING_REPORT.md`; `/api/run-report?id=meta-transfer-20261125` serves that
report. Immutable replay links remain valid after the current index rotates to
the latest examples. The phone and playable-bot servers are separate and remain
untouched by dashboard refreshes.

## Overnight view

Open http://127.0.0.1:8781/?run=night-20261122 for the November 21–22 campaign.
The campaign is discovered from its recorded coordinator files and composes
the pilot block, deck league and optional final block. It follows the transition
automatically when the league outputs appear; no manual data export is needed.
Earlier bookmarks keep their selected experiment and offer a link to tonight.

The overnight overview shows the block timeline, saved practice volume,
confirmed champion versus latest candidate, fresh-deck champion challenges,
league leaders with official card art, exact parent/child changes, and a morning
notebook of recorded results and stop reasons. The Decks view contains the full
saved lists, cost/type charts and matchups. League mix share and measured win
rates retain separate labels. A proposed interaction or retained card swap is
not presented as a proven combo or an explanation of the network's thoughts.

The reader also supports the v2/v3 result records (`point`, `interval95`,
`tests/P*.result.json`, and `champion.json`). Promotion tests have phase
`training_gate`; reporting-only v4 benchmarks remain `held_out`. A failed or
inconclusive promotion leaves the previous champion selected. A newly trained
checkpoint is not automatically a champion.

Focused synthetic checks cover queued/partial/completed campaigns, adapter
compatibility, process identity, and safe confined reads. No check runs a game
or imports training code. A full game replay viewer and tournament player
guides remain subsequent work.

Validation on November 22, 2026: all 90 focused checks passed. Browser checks
covered the live campaign and an isolated completed-night fixture, including
learning charts, promotion counts, card artwork, full decklists, parent changes,
and the shortcut from older bookmarks. The fixture was never training data.
