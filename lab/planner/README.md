# Turn planner: a search-based Lorcana pilot

A pilot that needs no reinforcement learning. On its own turn it searches the
sequences of actions available to it through the project's real rules engine,
then scores the board each sequence leaves behind. Its only learned part is
the board score, which is a weighted sum of nine generic features.

Why this works for Lorcana: under rule 4.1.2 only the active player takes turn
actions, during their own Main Phase. Inside your own turn the only unknowns
are cards you draw and choices the opponent's triggered abilities make, so the
whole turn can be searched. Looking further ahead is replaced by judging the
end-of-turn board.

## Files

| File | What it does |
|---|---|
| `pilot.py` | `TurnPlannerPilot`: re-deal hidden cards, beam-search the turn, follow the plan, re-plan when the board differs from what the plan expected |
| `evaluation.py` | The nine board features and the `Weights` they are multiplied by |
| `fastsim.py` | Opt-in pickle-based state copies for the engine, about 3.8x cheaper than `deepcopy`; `verify()` proves identical games |
| `match.py` | Play one game between any two pilot specs (planner, heuristic, quest-first, random, legacy net) |
| `tune.py` | Self-play weight tuning: candidate vs champion, paired games (`paired_jobs`), sequential acceptance test |
| `tune_hybrid.py` | Tuning that starts from given weights and mixes in periodic logistic refits, flat or early/late staged |
| `learn.py` | Fit the weights to game outcomes by logistic regression on recorded positions |
| `bench.py` | Held-out benchmark on the 8-deck evaluation set, with deck-pairing bootstrap intervals |
| `roundrobin.py` | Deck round robin under one pilot: matchup matrix, field win rates, Nash mix, bootstrap; `--compare` for pilot dependence |
| `reply.py` | `ReplyPlannerPilot`: re-scores the top lines after simulating the opponent's reply turn |
| `make_final_config.py`, `summarize_tuning.py` | Build the final benchmark config (an earlier run whose champion equals the final one becomes an alias, so no matchup is replayed); summarize tuning runs |
| `report_numbers.py` | Recompute every number in `MORNING_REPORT.md` from the run files, including the round-robin split-half and paired permutation tests |
| `pilot2.py` | `FixedPlannerPilot` (spec kind `planner2`): the same planner plus three search fixes: a win check before planning, no duplicate lines in the beam, and scoring a card only after its choices resolve |
| `blunders.py` | Counts obvious mistakes per turn (missed available win, skipped ink, passed free kill) with an omniscient check, so progress shows as fewer blunders and not only as a win rate |
| `watch.py` | Replays one game turn by turn with card names and both hands, for reading a pilot's decisions |
| `play_server.py` | Play the planner yourself on this Mac (port 8770, localhost only): the new table at `/`, the phone app's interface at `/classic`. "Mirror" gives the bot a copy of your deck; you can choose who goes first. The "Learned planner" opponents use v4, the champion of the November 16→17 overnight run (`runs/night-20261117/RESULTS.md`). Imports the phone app's code; changes nothing in `mobile/` |
| `table_moves.py` | Records what each move did (the engine's own history events, lore, both boards afterwards) so the page can caption and animate it; exact challenge previews; never names the bot's hidden cards |
| `guest_match.py` | Matches against an outside program (a "guest") that speaks `GUEST_PROTOCOL.md` over standard input and output. Our engine referees; the guest sees only a player's view and picks from a numbered list of legal moves. Both deck assignments and both starting players per pairing; evaluation only |
| `guest_random.py` | A stand-in guest that plays random legal moves, using nothing but the protocol and Python's standard library |
| `guest_judge.py` | Replays guest games saved with `guest_match.py --traces` and rates every turn by v4: v4's best line from the same start against the turn actually played, as winning chance. v4's own turns give the noise floor |
| `engine_check.py` | Checkpoint 1 of making `engine-rs/` (the Rust engine) the main engine: every decision of both players in recorded games goes to its adapter with self-check; differences from this engine's legal moves are listed with card names. Status in `engine-rs/PARITY.md` |
| `GUEST_PROTOCOL.md`, `guest-protocol-sample.jsonl` | The guest protocol (`lorcana-guest/1`) and one complete example game, every message both ways |
| `test_guest_match.py` | One real game through the protocol: every move reaches the guest, ids and decision numbers line up, hidden cards stay hidden |
| `web/` | The new table: tabletop and lab modes, animated bot turns, challenge previews, replay, time travel, flag a move (saved to `runs/flags/flags.jsonl`), end-of-game review |
| `test_table_moves.py` | Move notes add up, previews match outcomes, hidden cards stay hidden (about 1 s) |
| `encode.py` | Cards as vectors of what they do (read from the compiled card programs: cost, stats, keywords, classifications, triggers, events listened for, operations, statics), and positions as 732 numbers from one player's side using only what that player can know |
| `selfplay.py` | Self-play games for training: pairs of games on the same two decks (each side going first once), mixed opponents, random piles and "random cores" (15 to 30 distinct cards); records turn-end and some mid-turn positions with who won. Only the project's own planners may play (it refuses the evaluator-only heuristic and quest-first); `--specs` adds named pilots such as the overnight champion. The first run, `runs/valuenet-1`, broke that rule (35% of its games had the heuristic), so training now passes `--exclude-pilots heuristic` |
| `valuenet.py` | The learned board score: a numpy network (732 -> 128 -> 64 -> 1) trained by backpropagation and Adam with early stopping; split by deck pairing; compares itself with the old 9 numbers and with a plain weighted sum of the new inputs; `--data` takes several folders, `--exclude-pilots` drops games by who played, `--net-only` skips the weighted-sum baseline |
| `pilot3.py` | `ValuePlannerPilot` (spec kind `planner_value`): the fixed planner judging positions with the network |
| `deckmodel.py` | Deck model: card values plus pairwise synergies (a factorization machine over card features) fitted to game results, with pilot and going-first terms; reads out top cards, pairs that win together or clash, and which kinds of cards go together |
| `test_encode.py` | Gradient checks for both models, no-peeking check for the encoder, the planner's fast path against the network |
| `league.py` | Overnight gate: a new network replaces the champion only if it wins over 50% of 960 head-to-head games on the 16 practice decks and stays within 3 points of the champion against the fixed planner. `--report` runs the evaluation yardsticks (heuristic, held-out decks) once, after the last gate |
| `night.py` | Detached overnight job runner: works through `runs/<night>/queue.json` (re-read before each job), skips jobs past their `not_after` time, stops for the final report at `final_at`, records each job's log, exit code and source hashes |
| `fastrules.py` | Opt-in faster continuous-effect lookups (per-card filters computed once); identical games on 200 random and 12 planner games, but only 2-9% faster, so no run uses it yet |
| `art.py` | Downloads each playable card's picture once (about 300 MB, from the links in `data/allCards.json`) into `.runtime/play/art/`, so the play page shows card art offline |
| `baselines.py` | The 15-line quest-first script, used only as an evaluation yardstick |
| `test_planner.py` | No-peeking checks, legal completion, fast-copy equivalence, tuning pairing (about 5 s) |
| `data/` | `eval-decks-8.json` (held-out decks), `tune-decks-32.json` (tuning decks), `fastsim-verification.json` |
| `runs/` | Tuning run state, champion weights, recorded positions, benchmark results; `final-steps-20261116.sh` reruns the final benchmark and round robins |
| `MORNING_REPORT.md` | What the overnight runs found, in plain language |

## Hidden information

Project pilots normally get only a public view and no simulator (AGENTS.md).
This pilot reads the runner's true state for one purpose: `determinize()`
copies it and re-deals everything the pilot cannot see (its own deck order,
the opponent's hand and deck pooled together), starting from a canonical
order and using the pilot's own RNG. The re-dealt copy therefore cannot depend
on where the hidden cards really are. `test_redealt_copy_ignores_where_hidden_cards_really_are`
checks this directly, and it does fail if the canonical ordering is removed
(verified by deliberately breaking it). The user approved this interface
exception on 2026-11-16; it is recorded at the end of AGENTS.md.

It assumes the opponent's 60-card list is known (open decklist). Cards already
revealed from a hand are not tracked, which makes the re-deal slightly less
informed than a human, never more.

## Running

```sh
python3 -m unittest planner.test_planner -v
python3 -B -m planner.tune --out planner/runs/tune-NAME --until "YYYY-MM-DD HH:MM" --workers 9
python3 -B -m planner.learn planner/runs/tune-NAME/positions.jsonl --out planner/runs/learned.json
python3 -B -m planner.bench --config CONFIG.json --out RESULT.json
python3 -B -m planner.roundrobin --name NAME --pilot '{"kind": "heuristic"}' --out planner/runs/rr-NAME.json
python3 -B -m planner.report_numbers
python3 -B -m planner.blunders --a fixed --b tuned --games 60
python3 -B -m planner.watch --a fixed --b tuned --deck-a 4 --deck-b 9 --seed 3
python3 -B -m planner.play_server        # then open http://localhost:8770 (or double-click "Play Lorcana bot.command")
python3 -B -m unittest planner.test_table_moves -v
python3 -B -m planner.selfplay --pairs 10000 --workers 10 --out planner/runs/valuenet-1
python3 -B -m planner.valuenet --data planner/runs/valuenet-1 --out planner/runs/valuenet-1/model.npz
python3 -B -m planner.deckmodel --data planner/runs/valuenet-1 --out planner/runs/valuenet-1/deckmodel.json
python3 -B -m unittest planner.test_encode -v
```

Seed ranges never overlap: tuning uses 10,000,000 and up on `tune-decks-32.json`
(run 1 from 10,000,000, run 2 from 15,000,000, run 3 from 16,000,000); development
benchmarks used 50,000,000 and 51,000,000 on the tuning decks; the held-out
benchmark uses 90,000,000 and up and the deck round robin 92,000,000 and up, both on
`eval-decks-8.json`. The very first planner benchmark (scratch work, before this
folder existed) used 7,700,000 and up on the same 8 decks. Search-fix development
(2026-11-16 afternoon) used 95,000,000 and up (`bench.py --seed-offset 5000000` on
`tune-decks-32.json`, results in `runs/dev/`) and `blunders.py` uses 97,000,000 and up,
also on the tuning decks only. Learned-score work: self-play training games use
300,000,000 and up (decks drawn with seeds 307,000,000 and up); `data/dev-decks-16.json`
(fresh practice decks for head-to-head checks) was drawn with seeds 400,000,000 to
400,000,015, and its matches use `bench.py --seed-offset 8000000` (98,000,000 and up).

Pairing fix, 04:05 on 2026-11-16: tuning runs 1 and 2 meant to give each side both
decks of a pairing, but the "swap" games also swapped the decks, so the candidate
kept the same deck in all four games of a pairing. `paired_jobs` fixes this and
`test_tuning_pairs_give_each_side_both_decks` fails on the old code. Each run folder
keeps the exact source it ran under `source-at-run/`.

Nothing in this folder changes engine.py or any existing project file.
`fastsim.enable()` only rebinds `deepcopy` inside the engine module for the
current process.
