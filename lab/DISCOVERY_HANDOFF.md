# Lorcana discovery: agreed outcome and handoff

## Bot first (Claude), November 22 from 10:29 Eastern

Alex chose "bot first": deck leagues pause, and the machine goes to the pilot until the top decks stop changing
between bot versions. Every test below is pre-registered in its folder and judged on fresh random-deck games.

- `planner/runs/az-recipe-20261122`, T1-carry (v3 again, with training keeping its stored games; `az_loop --carry`,
  py-az-carry d3d48bf): NOT DISTINGUISHABLE from net-024, 50.1% [49.2, 51.0]. The carry removed v3's restart loss
  (v3 was 48.6%, weaker), but the recipe adds nothing. T2-sims was stopped in its generation 3 and T3-decks never ran
  (STOPPED.md): at the recipe's learning rate they would mostly measure the rate.
- `planner/runs/az-lr-check-20261122`: net-024 retrained on T1's stored games at lr 1e-4 beat net-024, 52.9%
  [52.0, 53.8], STRONGER; the same training at the recipe's 1e-3 was level, 49.5%. Confirmed on a second fresh block
  (12:30): 52.8% [51.9, 53.7], STRONGER. net-lr1e-4 became the champion (`diag/net-lr1e-4.json`, champion.json),
  the first since net-024. On the 8 held-out decks against v4 (reported only): 70.0% [69.0, 70.9]; net-024 had
  67.9% [67.0, 68.9] on the same deals.
- `planner/runs/az-lr-loop-20261122`, T4 = T1's recipe at lr 1e-4 from net-024 (12:33-13:43): against net-024 52.6%
  [51.6, 53.5], STRONGER (T1 at the old rate: 50.1%), so the loop learns at the lower rate; against the champion
  net-lr1e-4 50.6% [49.7, 51.5], NOT DISTINGUISHABLE, so net-lr1e-4 stays champion. In 8 generations the loop
  reached the retrained network but did not pass it.

- `planner/runs/az-lr-next-20261122` (pinned 12:54; Alex: "Yes, that order"), T5-decks = T4 plus a quarter of
  self-play games between the 27 league decks (13:43-15:02). Against T4-net-008 on random decks 49.6% [48.6, 50.5],
  NOT DISTINGUISHABLE: league-deck practice does not make a better player of other decks at this dose. On the league
  decks themselves (reported only) it beat T4-net-008 56.7% [54.5, 58.8]: the bot gets much better at the decks it
  practises, so a deck ranking can reward practice instead of the deck. Against the champion net-lr1e-4 51.1% [50.2,
  52.0], STRONGER, so **T5-net-008 is the champion** (`T5-decks/loop/nets/net-008.json`, `T5-decks/champion.json`).
  The margin is thin: T5 is level with T4 and T4 with net-lr1e-4, so the three are within about a point on random
  decks. Held-out against v4 (reported only): 70.8% [69.8, 71.7].
- T6-sims = T4 with twice the self-play search, 512/128 simulations (15:02-16:59). Against T4-net-008 49.4% [48.4,
  50.2], NOT DISTINGUISHABLE: more search in self-play did not make a stronger network in 8 generations. Against the
  champion T5-net-008 50.9% [50.0, 51.8], NOT DISTINGUISHABLE (the lower end is 49.99%), so **T5-net-008 stays
  champion**. Each T6 generation took ~13.5 min against T4's ~7. Zero errors in every match.
- So far, at lr 1e-4: T4, T5 and T6 all end level with each other and with net-lr1e-4, about 2.5-3 points above
  net-024. Neither league-deck practice nor more search adds general strength in 8 generations.
- A note on T5's held-out check: `mixtasks.py` compared the league decks with `planner/data/eval-decks-8.json`, an
  older deck set in a different card format, so that check could never fail. Checked properly afterwards against the
  real held-out decks (`planner/runs/pilot-headtohead-20261120-1254/decks-heldout8.json`): no league deck is one of
  them (the closest shares 5 of 60 cards). T5's training was clean; the check was not.
- Running: `planner/runs/deck-rerank-20261122` (pinned 17:07:35, games from 17:07:38, about 90 minutes), the
  evaluation-only re-rank. A round robin of the 27 league decks (40 deals per matchup, 56,160 games per network),
  ranked by T5-net-008, by net-lr1e-4 (the previous champion) and by T4-net-008 (T5's training without the league
  decks, a control for practice). Decision fixed before any game: AGREE if T5-net-008's and net-lr1e-4's top fives
  share 4 decks and each first deck is in the other's top 3. AGREE lets deck searches resume (each pre-registered);
  DISAGREE keeps them paused until the next champion.

- Queued: `planner/runs/az-overnight-20261122` (pinned 17:19:41; chain.sh, run all night). Alex at 17:30: "It seems
  like we waste so much time on things that don't work." Today's one real gain came from a 4-minute retrain on stored
  games, while each 1-2 hour loop test (T1, T5, T6) came back level. So: a cheap screen first, hours only for what
  passes. **T7 (capacity screen)**: the champion fine-tuned on 14 stored generations (T4 + T6), once at its own size
  (T7-same) and once widened to 512/256/128 (T7-wide, `widen.py`, function-preserving). Training runs now, on one
  niced core; the matches wait for the re-rank. Primary: T7-wide vs T7-same. Candidate vs champion decides the
  champion. **T8 (long run, staged lr 1e-4 → 3e-5 → 1e-5, 8-generation blocks each tested against its start) runs only
  if T7-wide beats T7-same, or T7-same beats the champion.** Otherwise the night is not spent on the same recipe. The
  wide network plays about 2.8× slower at the same simulations, and eval_games can't give the two sides different
  simulation counts, so equal-time is untested.

- 17:59: a Claude Code session restart killed every background job, the play page (8770) included. The re-rank had
  finished T5-net-008's games; net-lr1e-4's were at about 33,700 of 56,160 (kept as
  `games-net-lr1e-4.killed-at-session-restart`). Both T7 networks were already trained. At 18:03, run.sh, chain.sh and
  the play page were restarted in their own sessions (Python `start_new_session`), so a session restart no longer kills
  them. The re-rank redoes net-lr1e-4, then T4-net-008.

- 18:24: Claude stopped the re-rank at Alex's direction ("keep working on the bot"; "make sure we aren't wasting
  time"). It is deck work, which is paused for the bot, and three networks within a point of each other can't show
  whether a stronger bot changes the ranking. T5-net-008's ranking is complete; no decision was made
  (`deck-rerank-20261122/STOPPED.md`). Next re-rank: when a champion is clearly stronger than the one it is compared
  with. T7's matches started at 18:24:59.

- **T7 (capacity screen) result, 18:46:** T7-wide vs T7-same 49.4% [48.5, 50.3], NOT DISTINGUISHABLE: a network
  twice as wide learned no more from the same 14 stored generations, so width is not the limit now. That took about
  40 minutes, where a wide loop would have run 2.8x slower. T7-same (the champion fine-tuned on T4's and T6's games)
  vs T5-net-008 51.2% [50.4, 52.2], STRONGER, so **T7-same is the champion**
  (`az-overnight-20261122/T7/nets/T7-same.json`). T7-wide vs T5-net-008 50.8% [49.9, 51.7] (reported). Held-out vs
  v4 (reported): T7-same 70.9% [70.0, 71.8] (T5 70.8, net-lr1e-4 70.0, net-024 67.9). Gate: more games still teach
  the network, so T8 runs from T7-same (block 1 from 18:46:44, lr 1e-4). Caveat: T7-same had both more games and
  T6's twice-searched targets, so quantity and quality are not separated yet.

- **Where the bot goes wrong** (`planner/runs/az-diagnose-20261122`, read-only, 18:54). This compares the champion
  T7-same with its own search on 167,156 fresh decisions (T8 block 1, generation 0, never trained on). Its first
  choice matches the search 65.0% of the time overall. Challenges are the weakest common decision: 49.7% agree, KL
  0.253 against 0.138 overall, 11.7% of decisions. Casting is 74.5%, inking 68.7%, questing 65.9% and ending the
  turn 55.3%. Activations (43.7%) and relocations (43.5%) are weak but rare. The value is mildly overconfident when
  ahead (predicted 0.75 → won 0.715; 0.85 → 0.817). A likely cause for combat: a challenge's move features carry
  the defender's damage and willpower (`az.rs` `MoveCode` from the permanent the move acts on), but not the
  attacker's state, and not whether the fight banishes either. Candidate next screen: give the network each
  challenge's rules-computed outcome.

- **Combat information (Alex: "Yes, combat first").** Engine-rs branch `planner-combat` c2a9721 adds
  `Game::challenge_preview` (engine `game/planner_encode.rs`, read-only on a copy: damage to each combatant and
  whether each is banished, before triggers and replacements). It also adds move features version 3 (`az.rs`
  `MOVES_V3`, `EXTRAS3`; records reuse version 2's padding bytes, still 24 bytes). Lab branch `py-combat` 3a6be50
  matches it in `az_net`/`az_train`. `bin challenge_check` on 300 random games of the 27 league decks: 3,826
  challenges, both banishments right 99.3%, damage 99.8%; every miss is a defender removed by a triggered ability.
  cargo workspace 1,131 passed / 0 failed.
- **T9 (`planner/runs/az-combat-20261122`, pinned 19:47:18, detached):**
  - A same-games check first: champion-v3 must play T7-same's games exactly.
  - Then 24,000 training games in version 3 records.
  - Control (T7-same, v2) and treatment (champion-v3, v3) train on the same games. Primary: treatment vs control.
  - The champion match only if the primary is STRONGER.
  - T8 is paused after its block 1 (a watcher kills its group as block 2 starts) and resumes from block 2 afterwards
    (move an unfinished `gen-NNN/selfplay` aside first: az_loop refuses one without a summary).
- Alex at ~19:30: "to make a good engine, it needs to know and understand all legally available evidence". An
  audit is running: every piece of legally known information against the network's inputs. Gaps seen so far:
  - a move isn't linked to the board slot of the permanent it names
  - known hidden cards are kept by the search but not given to the network
  - restrictions and timed effects aren't in the slots
  - items and locations appear only as counts
  - own discard, cards under, pending triggers
  - reverse: the bot assumes the opponent's decklist is known

- T8 block 1 (19:51): T8-b1-net-008 vs T7-same 50.5% [49.5, 51.3], NOT DISTINGUISHABLE. Another 8 generations of
  the same recipe gained nothing; by T8's rule block 2 runs at lr 3e-5. Paused at 19:51:59; T9 started at 19:52:03.

- **Evidence audit** (`planner/runs/az-diagnose-20261122/EVIDENCE_AUDIT.md`, read-only, main claims spot-checked).
  The network misses this legally known evidence (top 8, ranked):
  1. the acting permanent's state on quest, activate, boost, relocate and sing moves (quest is 22% of decisions)
  2. restrictions and timed statuses (17 of 27 league decks)
  3. cards under permanents (26 of 27 league decks)
  4. ink drop counters
  5. known cards in the opponent's hand and revealed inks
  6. which card text sits in which slot
  7. turn-scoped state and effective costs
  8. its own discard pile

  Reverse: the open-decklist assumption gives the search the opponent's real remaining cards, which official rules
  don't (tournament rules 3.8, 5.4). Version 3's 24-byte move record is full, so the next version needs a bigger
  record.

- **T9 result (20:27):**
  - Primary: treatment (sees the combat preview) vs control, same 24,000 games and settings: 51.1% [50.2, 52.0],
    **STRONGER**. Knowing how a fight ends makes a stronger player, all else equal.
  - Champion match: treatment vs the untouched T7-same: 47.6% [46.6, 48.5], WEAKER, so **T7-same stays champion**.
    The screen's training (8 passes over one batch of the champion's own games) hurt both arms: held-out value loss
    0.520 → 0.55. It is a valid relative test but no way to make a new champion. T10 uses 4 passes.
  - Diagnostic on the test set: treatment challenge agreement 54.6% (KL 0.225) vs control 50.6% (0.250).
  - The owed check passed (20:59): T9's test set regenerated on the pinned c2a9721 build is identical, 2,000 of
    2,000 games. The 20:17:08 deviation changed nothing.
- **T10 (`planner/runs/az-evidence-20261122`, pinned 20:26:33):** move features version 4 vs version 2, engine-rs
  `planner-evidence` 5b62f4b and lab `py-evidence` 9074e9c. Started after T9 at 20:27:48.

- **T10 result (21:07):**
  - Primary: treatment (move features v4) vs control (v2), same 24,000 games and 4 passes: 51.1% [50.3, 51.9],
    **STRONGER**.
  - Champion match: treatment vs T7-same: 50.3% [49.4, 51.2], level, so **T7-same stays champion**.
  - With 4 passes the screen no longer hurt the arms (held-out value 0.522 → 0.526).
  - Diagnostic: challenges agree 54.5% (KL 0.223) vs control 49.5%; quests unchanged so far (64.2% vs 64.9%).
  - Not separated: whether v4 adds anything beyond v3 (both screens +1.1).
- **T11 (`planner/runs/az-loop-v4-20261122`, pinned 21:08:42, block 1 from 21:08:57, detached with caffeinate):**
  - T8's staged-rate loop with move features v4, from T10's treatment, carrying T10's 24,000 v4 games.
  - engine-rs `planner-evidence` 5b62f4b, lab `py-evidence` 9074e9c.
  - Pair blocks: self-play 4.80e9+, block tests 4.97e9+, final 4.99e9.
  - Replaces T8: paused, block 1 gained nothing on v2 (noted in its chain.log).
- The faster-network work runs in its own session ("Make the bot's network evaluation faster", worktree
  `worktrees/planner-speed` from 5b62f4b). Its benchmarks are asked to stay at 1-2 workers while T11 runs.

- **T11 block 1 (22:22):** T11-b1-net-008 vs its start T10-treatment 52.0% [51.1, 52.8], **STRONGER**. On the same
  recipe, T8's block 1 with the old inputs (v2) was level, 50.5%. With the new evidence the loop learns again. Block 2
  continues at lr 1e-4. T10-treatment was level with the champion (50.3%); the final match against T7-same comes at
  the end, as pre-registered.

- **Faster network (session "Make the bot's network evaluation faster"), done:** engine-rs `planner-speed` 7738bf8
  (from 5b62f4b; report `docs/AZ-SPEED-2026-11-22.md`). Games per hour on one core: champion 1.93x, v4 network
  1.70x, wide network 4.29x. Bit-identical outputs and identical games (Claude's spot-check: 200 games identical,
  1.79x). Not merged; runs after T11 can pin its binaries.
- **Position package (Alex: "Yes, build it"):**
  - engine-rs `planner-board` 696e8a7 (board evidence block, `encode.rs` `evidence_names`, 373 numbers).
  - lab `py-board` b941d7e (`az_train --clip-positions`).
  - **T12** (`planner/runs/az-board-20261122`, pinned 22:40, 4 workers beside T11): base = T11 block-1 net;
    treatment = base widened to the board encoder vs control = base with the board values dropped, same 24,000
    games. Same-games check passed (400 identical). The block costs about 7% speed (34,024 → 31,789 games/hour
    under load).

- **Merged (Alex: "merge when we can"), ~23:05:**
  - **engine-rs main fast-forwarded to `planner-next` b3a7638.** That is planner-board 696e8a7 + planner-speed
    7738bf8 + main's docs 05bb29a. So main now holds the whole bot line: the combat preview v3, move features v4,
    the board evidence block, and the speed work.
  - cargo workspace 1,135 passed / 0 failed. Identical games vs the separate builds (200 games each, the board+v4
    net and the v2 champion), 1.7-1.9x faster.
  - **Lab: `py-next` 61f2cc0** = py-board b941d7e + lab main 87c9528; suite 3,281 OK.
  - **Lab main is NOT updated**: someone was editing `planner/play_server.py` in the main checkout at 22:58
    (uncommitted, +43/-11, not Claude's). Fast-forward lab main to py-next once that edit is committed (it doesn't
    touch play_server.py or planner/web).
  - Runs after T11/T12 should pin engine-rs main (or planner-next) binaries and py-next.

- **T13 armed (`planner/runs/az-loop-board-20261122`, pinned 23:24:59, before T12's result; Alex: "Yes,
  switch").**
  - `chain.sh` waits for T12. If T12's primary is STRONGER, it stops T11 (pgid 24881, checked by folder).
  - T13 then starts from T11's last finished block's network, widened to the board encoder, and runs T11's staged
    loop on engine-rs main/planner-next b3a7638 + py-next 61f2cc0 with the board encoder, carrying T12's
    training games.
  - Pair blocks: self-play 5.10e9+, tests 5.25e9+, final 5.27e9.
  - If T12 is not STRONGER, T11 continues.
- Two more sessions run in parallel, branching from engine-rs main b3a7638:
  - "Board evidence: known opponent cards and slot card identity" (worktree planner-board2);
  - "Port the network trainer from Python to Rust" (worktree planner-train).

- **T11 block 2 (00:12):** vs block 1 50.9% [50.0, 51.7], level. Block 3 runs at lr 3e-5 from T11-b2-net-008.
- **T12 result (00:32):** the board evidence block vs none: 49.4% [48.5, 50.3], NOT DISTINGUISHABLE. Not adopted.
  The diagnostic shows both arms nearly identical (quests 64.7 vs 64.9, challenges 60.2 vs 60.1): one batch at 4
  passes did not teach the network to use the new position inputs, so this is "no quick gain", not "useless".
  **T13 did not run** (its chain logged it at 00:32:31); T11 continues.
- **Both side sessions done and checked; merged:**
  - Card evidence block (planner-board2 744bda7): per-slot card vectors + known opponent hand cards via
    knowledge-tracking re-deals. Twins with permuted unseen cards give identical inputs over 30 moves. +11% per
    search.
  - Rust trainer `bin az_train` (planner-train 2284c9d, docs/AZ-TRAIN-RUST-2026-11-23.md): split, batches and Adam
    exact. Rust-vs-Python weight difference is 8% at lr 1e-4, against 69% between Python seeds. Lab py-train-rs
    93b2b90 adds `az_loop --trainer rust`.
  - **engine-rs main fast-forwarded to planner-next2 0e26dd4**: everything (bot line, v3, v4, board block, speed,
    card block, Rust trainer). cargo 1,164 passed / 0 failed; 200 games identical to planner-next on a board net.
  - Lab: `py-next2` 93b2b90 (= py-train-rs, on py-next), suite 3,284 OK. Lab main is still blocked by the active
    `play_server.py` edit.
- **T14 (`planner/runs/az-card-20261123`, pinned 00:35, 4 workers beside T11):** the card block vs none, from
  T11-b2-net-008, the same design as T12. Same-games check passed (400 identical); the block costs ~13% speed.
- **Alex, 01:10: "Do not waste time on diminishing returns. If something is not improving, try something new!"**
  (saved to memory, lorcana-screen-first). What changed tonight:
  - **T11 amendment** (`az-loop-v4-20261122/AMENDMENT.md` + `stop_after.sh`, armed 01:20, before block 3's result):
    from block 3 on, a new block starts only after a STRONGER block. Otherwise T11 stops as the next block starts and
    runs run.sh's own end (final match against T7-same on the pre-registered 4.99e9 pairs, champion.json,
    result.json). run.sh/README/analyze.py are unchanged; protocol.sha256 still matches.
  - T12's training logs show one batch at 4 passes made *both* arms worse on held-out positions (value loss 0.540 ->
    0.549 control, 0.548 treatment). One-batch screens can't show position evidence, so no more of them for position
    inputs. (T14 was already running and finishes as pre-registered.)
- **New finding: the search plans against ONE guess of the hidden cards.** az.rs makes one re-deal per decision (the
  opponent's hand and both decks' order) and spends every simulation inside it.
  - engine-rs `planner-redeals` a53f4e8 (from main 0e26dd4): `AzPilot::redeals` K (K re-deals, each its own tree with
    sims/K simulations, root visits summed; K = 1 draws and plays exactly as before), `Redeal::Oracle` (search on the
    real game: diagnostic only), eval_games `--a-redeals/--b-redeals`, az_selfplay `--redeals`; tests/az_redeals.rs
    passes. Lab `py-redeals` fef7964 (from py-next2): `az_loop --redeals K`.
  - **T15** (`planner/runs/az-redeals-20261123`, pinned 01:18, 4 workers, frozen binaries in bin/): same-games 400/400
    identical (K = 1 vs engine-rs main); primary K = 4 against K = 1 at 64 simulations on T11-b2-net-008; the oracle
    against the honest search (reported only); K = 8 if the primary is STRONGER.
  - **T16** (`planner/runs/az-swa-20261123`, armed 01:22, starts after T15): the weight average of T11 block 2's last
    four networks against net-008 (no games or training to make it).
  - **T17** (`planner/runs/az-redeals-train-20261123`, armed 01:24, runs only if T15's primary is STRONGER): 8,000
    self-play games with K = 4 and 8,000 with K = 1 on the same deals, an arm trained on each, arm against arm with one
    re-deal each.
  - A slip: one grep for the engine's re-deal functions ran over all of engine-rs `crates/`, which includes
    `crates/guest`. It matched nothing there and nothing from it was read. Searches stay in crates/engine and
    crates/planner.

- **Results, 01:29-01:46:**
  - **T14 (card evidence block, one batch):** treatment against control 48.6% [47.6, 49.5], **WEAKER**. Both arms got
    worse on held-out positions (value loss 0.5165 -> 0.526); the 2,280 extra inputs most likely let it memorize more.
    Not adopted.
  - **T15 primary (K = 4 guesses of 16 simulations against one of 64):** 43.7% [42.9, 44.6], **WEAKER**. At 64
    simulations, search depth matters far more than guess diversity. Dropped; T17 did not run. One of 8,000 games hit
    the engine's 40-permanent table limit (`permanent table full ... MAX_SLOTS`, ply 371): an engine limit, not the new
    code, and far under the 1% bar.
  - **T15 oracle (sees every hidden card: opponent hand and both decks' order) against the honest search:** 53.8%
    [52.9, 54.8]. **Corrected Nov 23 after Alex's question: this is a ceiling for better hand-guessing by this bot,
    not the value of hidden information in the game.** The honest bot already knows the opponent's decklist (open
    decklists, `engine-rs/docs/KNOWLEDGE.md`); the network never sees hidden cards (only the 64-simulation lookahead
    does); random decks. So hand inference is low priority for this bot, but hidden information clearly matters in
    the game.
  - **T16 primary (weight average of T11 block 2's last four networks against net-008):** 49.3% [48.5, 50.2], NOT
    DISTINGUISHABLE. Dropped.
- **Gumbel AlphaZero root** (Danihelka et al., ICLR 2022): engine-rs `planner-gumbel` 3b5a509 (on planner-redeals):
  `AzConfig::gumbel_m` (sequential halving over the top-M moves by prior, judged by searched values; improved policy
  target softmax(logit + sigma(completed Q)), recorded as visits scaled to 60,000; Gumbel noise in self-play instead of
  Dirichlet/temperature; nodes below the root keep PUCT; 0 = the old search), eval_games `--a-gumbel/--b-gumbel`,
  az_selfplay `--gumbel`, tests/az_gumbel.rs (the schedule is mctx's).
  - **T18** (`planner/runs/az-gumbel-20261123`, pinned 01:45, 4 workers): same-games 400/400 identical (M = 0 vs main);
    primary Gumbel M = 16 against PUCT at 64 simulations, same network; M = 8 if STRONGER.
  - **T19** (`planner/runs/az-gumbel-train-20261123`, armed 01:46, runs after T18 whatever it finds): 8,000 self-play
    games with the Gumbel root and 8,000 with PUCT on the same deals, an arm trained on each, arm against arm with PUCT.

- **T16 reported-only (SWA-8 against net-008):** 50.4% [49.6, 51.4], level. **T18 primary (Gumbel root M = 16 against
  PUCT, 64 simulations, same network):** 50.8% [49.9, 51.7], NOT DISTINGUISHABLE: dropped for play. T19 started 01:56.
- **T20** (`planner/runs/az-evidence-loop-20261123`, pinned 02:01): the proper test of the position evidence. T11's
  block 3 replayed exactly (same start T11-b2-net-008, lr 3e-5, carry of block 2's gens 1-7, `--base 4820000000` so
  every generation plays the same deals) but with the full evidence encoder (az-scale 1,000 + board block 373 + card
  block 2,280 = 3,653 inputs, `encoder/encoder-full.json`, start widened with zero columns). Lab `py-redeals` 8f7d4ae adds
  `az_loop --carry-narrower` (carry folders recorded under an encoder whose names are a prefix; zeros in the added
  columns; carried folders never pruned). Generation 0 must reproduce T11 block 3's generation-0 games exactly.
  Primary: T20-net-008 against T11-b3-net-008 on fresh pairs 5.53e9; champion match 5.54e9 if STRONGER.

- **T11 block 3 (02:09):** T11-b3-net-008 against T11-b2-net-008 at lr 3e-5: 50.7% [49.9, 51.6], level. The
  amendment stopped T11 at 02:09:31, 11 s into block 4 (folder moved to `b4-stopped-partial`), and is running run.sh's
  end: the final match T11-b3-net-008 against T7-same on the 4.99e9 pairs.
- **T21** (`planner/runs/az-learner-20261123`, pinned 02:11): learner settings on stored games. Four arms from
  T11-b2-net-008 trained on T11 block 3's generations 1-7 (56,000 games): A control (4 passes, q 0.5, wd 1e-4), B one
  pass, C q-weight 1.0, D wd 1e-3. B, C, D each against A (5.55e9 / 5.56e9 / 5.57e9); a STRONGER one must repeat on
  fresh pairs (5.58e9 / 5.59e9 / 5.60e9) to count. A against its start (5.61e9) reported only.

- **T11 final (02:21): T11-b3-net-008 against T7-same 54.6% [53.7, 55.5], STRONGER. T11-b3-net-008 IS THE NEW
  CHAMPION** (`az-loop-v4-20261122/champion.json`, old encoder, move features v4). Held-out against v4 (reported only):
  74.1% [73.2, 75.0] (T7-same: 70.9%). The blocks' point estimates add up (T10 50.35 vs T7-same, then +2.0, +0.9, +0.7
  = about 54.0 against the observed 54.6): two "not distinguishable" blocks still carried real, smaller gains.
  - run.sh's end code (copied into stop_after.sh) sorted block folders by `f.split('/b')`, which also splits
    `/brain` and `/block.json`; it raised and left blocks.json and result.json empty. Both rewritten at 02:29 with the
    folder number as the key (note in result.json and chain.log). The same line is in T13's unused run.sh.
  - **The play page (8770) still serves T7-same.** T11-b3-net-008 needs a v4-capable play binary; switching needs
    Alex's OK (never restart 8770 without asking).
- **T20's same-games check passed (02:18):** generation 0's 8,000 games are T11 block 3's, every one. After generation 0
  the validation losses are level (value 0.5192 vs T11's 0.5190; policy 1.3475 vs 1.3476).

- **T19 (02:34):** arm trained on 8,000 Gumbel self-play games against arm trained on 8,000 PUCT games (same deals),
  both playing PUCT: 49.3% [48.4, 50.3], NOT DISTINGUISHABLE. Gumbel self-play dropped.
- **So far tonight every search- and target-side idea is flat** (multi-guess, Gumbel root, Gumbel targets, weight
  averaging); what worked was move information (v3 combat preview, v4 move state -> the new champion).
- **Building (subagent, own worktrees `planner-v5` from 3b5a509 and `py-v5` from 8f7d4ae): move features version 5,
  an "effect preview"**: for every legal move, clone the search copy, apply it, and give the network the change in a
  fixed set of public counters (lore, characters, damage, banishments, hand and ink sizes, exerted, deck size, turn end,
  win/loss). Generalizes the v3 challenge preview. Screen to follow (T10-style, one batch, champion widened to v5).

- **T21 (03:15): THE LOOP RECIPE MEMORIZES.** Retrained on T11 block 3's stored games, the loop's own settings (arm A:
  4 passes, q-weight 0.5) made T11-b2-net-008 WEAKER than itself (49.1% [48.2, 50.0]; held-out value loss 0.536 ->
  0.548). **One pass (B) beat A twice: 52.3% [51.3, 53.1], 51.5% [50.6, 52.4]. q-weight 1.0 (C) beat A twice: 51.6%
  [50.7, 52.6], 52.4% [51.5, 53.2].** wd 1e-3 (D) level with A (50.1%). Held-out value loss: B 0.533, C 0.535, A 0.548,
  D 0.543 (start 0.536). B and C go into the next loop's recipe, as T21's README fixed.
- **T22** (`planner/runs/az-recipe2-20261123`, pinned 03:17, 6 workers): the loop with passes 1 and q-weight 1.0 from
  the champion T11-b3-net-008, lr 1e-4, carrying T11 block 3's generations 1-7; a block not STRONGER ends it; no block
  after 07:30; final match against the champion of that moment (T20's if it wins, else T11-b3-net-008).
- **T23** (`planner/runs/az-learner2-20261123`, pinned 03:18, reported only): arm E (1 pass and q-weight 1.0) on T21's
  data against arms B and C: do the two fixes add up?

- **Move features version 5 ("effect preview") built (subagent, checked by Claude 03:23):** engine-rs
  `planner-preview` 068753f (from 3b5a509; `worktrees/planner-preview`; the name planner-v5 was taken by a Nov 20
  build) + 1fd6f28 (`eval_games --a-sims/--b-sims`, per-side simulations for equal-time matches); lab `py-preview`
  31112d8 (from 8f7d4ae; az_net/az_train MOVES_V5/MOV5, `planner/az_widen_v5.py`). `Game::effect_preview` in the new
  `crates/engine/src/game/planner_preview.rs`: each legal move made on a copy (knowledge record off), 22 counters as
  after - before from the mover's side (lore, characters, items/locations, damage, banished, hand, ready ink, inkwell,
  exerted, deck, turn end, won, lost, choice pending each side), counts only. 80-byte v5 records (v4's 56 + 22 + 2 pad).
  Tests: planner 159/0 (12 new v5 tests, re-run by Claude), engine 974/0, Python 3,291 OK; parity byte-identical over
  6,940 decisions; v1-4 byte-identical. **Cost: ~61% more CPU per self-play game** (37% of time in the previews).
  Rust trainer reads v5; its Python-equivalence fixture still covers v1-4 only. Banishment counted by the card reaching
  its owner's discard (could miscount by one when two copies move at once).
- **T24** (`planner/runs/az-preview-20261123`, pinned 03:25, 6 workers): v5 against v4 from the champion, T10's
  one-batch design: same-games 5.64e9; 24,000 training games 5.65e9 (v5 records); control = champion (v4), treatment =
  champion widened to v5; primary at 64 simulations each (5.66e9); equal time = treatment 64 vs control 104
  simulations (5.67e9). Adopt into loops only if primary STRONGER and equal time not WEAKER.

- **T23 (03:56, reported only):** arm E (1 pass and q-weight 1.0) against B 49.5% [48.6, 50.4] and against C 50.5%
  [49.6, 51.4], both level: the two fixes cure the same thing (memorizing) and do not add up. T22's recipe (both) is
  as good as either alone.

- **T20 (04:00): the full evidence encoder over a block, against T11's same block: 49.7% [48.8, 50.6], NOT
  DISTINGUISHABLE.** Block test vs start (reported only): 51.1% [50.2, 52.0] (T11's same block: 50.7%). Evidence blocks
  set aside (third test without a gain: T12, T14, T20).
- **T24 (04:39): effect preview (v5) against v4: 50.2% [49.3, 51.1] at equal simulations, NOT DISTINGUISHABLE; 47.6%
  [46.8, 48.6] at equal time (v4 at 104 simulations), WEAKER.** Version 5 set aside.
- **T25** (`planner/runs/az-capacity-20261123`, pinned 04:42, 4 workers): with the learner fixed, capacity and rate on
  T21's stored games against T23's arm E (1 pass, q 1.0, lr 1e-4): W = twice as wide (T7's Net2Wider; T7's "width not
  the limit" ran under the memorizing recipe), F = lr 3e-4. Each must be STRONGER twice (W also not WEAKER at equal
  time, E at 128 simulations). Pairs 5.90e9-5.94e9.

- **T22 (04:50): the loop with both learner fixes (1 pass, q-weight 1.0) from the champion: block 1 against its start
  49.0% [48.1, 50.0], WEAKER; the run ended there.** The stored-game result (T21) did not carry over into a loop. Likely
  cause: with q-weight 1.0 each generation learns from its own search's values, with no game results to anchor them.
- **T26** (`planner/runs/az-passes-ab-20261123`, pinned 04:52): two loops from the champion on the same deals
  (`--base 6000000000`), q-weight 0.5, lr 1e-4, carrying T11 block 3's generations 1-7, differing only in passes: P1 (1)
  and P4 (4). Primary P1 against P4 (6.04e9); each against the champion (6.02e9 / 6.03e9); an arm STRONGER against the
  champion becomes champion. q-weight 1.0 stays out of loops until tested on its own.

- **T25 (04:57): the wider network (fixed learner, stored games) against E: 50.9% [50.1, 51.8] STRONGER, then 50.4%
  [49.5, 51.3] NOT DISTINGUISHABLE in the confirmation, so not better: width is still not the limit.** run.sh then
  stopped: Claude pointed it at T18's eval_games (3b5a509), which has no `--b-sims`, so the equal-time match could not
  start ("unknown argument --b-sims"). That match is moot (W already failed its confirmation) and is skipped;
  `finish.sh` runs the remaining pre-registered F (lr 3e-4) matches on 1fd6f28's eval_games (same v4 play), 2 workers.

- **T25 finish (05:12): F (lr 3e-4) against E 50.4% [49.5, 51.2], NOT DISTINGUISHABLE; better arms: none.** Neither
  width nor a faster rate helps the fixed learner.
- **T26 (06:28): the loop has plateaued at the champion.** P1 (1 pass) against P4 (4 passes) 50.8% [49.9, 51.7], NOT
  DISTINGUISHABLE, so loops keep 4 passes as pre-registered. P1 against the champion 50.8% [49.9, 51.6], P4 49.5%
  [48.6, 50.3], both NOT DISTINGUISHABLE: T11-b3-net-008 stays champion. One pass kept the value error on each new
  generation's games falling (0.522 to 0.493; four passes 0.522 to 0.515) but bought no strength. With T22 (weaker) and
  T11 block 3 (level), no loop from this network has improved it.
- **T27** (`planner/runs/az-search-params-20261123`, pinned 06:36, 6 workers): the search's cpuct 1.5 and fpu 0.2 were
  never varied in any test. engine-rs `planner-search-params` cb069d6 adds `eval_games --a-cpuct/--b-cpuct/--a-fpu/
  --b-fpu` (default off; 200/200 games identical with them at the defaults). The champion against itself, one side
  changed: cpuct 0.75 / 3.0, fpu 0.0 / 0.6 (pairs 6.10e9-6.13e9, confirmations 6.14e9-6.17e9); a value STRONGER twice
  is better; one more step the same way (6.18e9-6.21e9); reported: both together, 256 simulations, held-out v4. No
  match starts after 09:00.

- **T27 (07:19): cpuct 0.75 is better than 1.5 at 64 simulations, and matches use it from here.** cpuct 0.75 against
  1.5: 51.7% [50.8, 52.6], then 51.1% [50.3, 52.0], STRONGER twice. cpuct 3.0: 46.7% WEAKER. One step further, 0.4
  against 0.75: 50.0%, no better. fpu 0.0: 48.7% WEAKER. fpu 0.6: 51.3% STRONGER, then 50.6% in the confirmation, so
  fpu stays 0.2. Reported: 0.75 against 1.5 at 256 simulations 50.8% [49.9, 51.6] (level); the champion at 0.75 against
  v4 on the held-out decks 75.4% [74.5, 76.3] (74.1% at 1.5). Two of 64,000 games hit the engine's 40-permanent limit
  (MAX_SLOTS, documented) and were left out.
- **T28** (`planner/runs/az-loop-cpuct-20261123`, pinned 07:21, 8 workers): T27's pre-registered follow-up. T26's P4
  loop again from the champion on the same deals (`--base 6000000000`), with cpuct 0.75 in self-play. Primary: Q-net-008
  against T26-P4-net-008 (6.24e9); against the champion (6.25e9); both matches at cpuct 0.75. STRONGER primary: self-play
  uses 0.75 from here. Arm start cutoff 07:50; nothing judged if it finishes after 08:50.

- **T28 (08:12): cpuct 0.75 in self-play makes no better loop.** Q against T26-P4 50.3% [49.4, 51.2], NOT
  DISTINGUISHABLE; Q against the champion 49.2% [48.3, 50.1], NOT DISTINGUISHABLE. As pre-registered, self-play keeps
  cpuct 1.5, matches keep 0.75, and the search's settings are closed. T11-b3-net-008 stays champion.

Night report: `planner/runs/night-20261123/MORNING_REPORT.md`.

## Deck work restarts with the champion, November 23 (Claude, daytime)

- The deck re-rank's finish line ("two successive champions agree") was Claude's proposal, not Alex's rule, and is
  retired (`planner/runs/deck-rerank-20261122/CORRECTION.md`). Alex: complicated decks get no bonus and no punishment,
  and the strongest bot should make its own decks rather than re-rank decks weaker bots found. The old-deck skill test
  was designed but never run.
- **The Nov 22 AZ leagues judged every new deck with no practice** (`--probes 0`: meta_league's probes only trained
  v4-layout networks). **The AZ practice step now exists:** lab branch `py-league-champ` 07b34f7 (py-redeals 8f7d4ae
  merged with py-league-az 509c3f3, then `probe_az`): a copy of the AZ judge practises the deck with planner.az_loop
  (probe_gens generations of probe_train_deals deals against the bank, APPRENTICE_AZ = the champion loop's settings),
  then the existing measurement (same deals, apprentice vs judge on the deck), control gain and nursery rule. Tests
  24/24 + an end-to-end smoke with the champion as judge (scratchpad only).
- **T29** (`planner/runs/az-interaction-20261123`, pinned 11:24, running): Alex asked whether knowledge of the
  fundamentals (every combo the ontology found) could replace practice. Arm I practises decks built around 67 train
  packages of Codex's combo_packages links (card-level split, cap 3 per card); arm C the same decks with plain
  stand-ins; T26's P4 recipe from the champion. Primary: I against C on decks of 92 test packages neither saw; check: I
  against C on fresh train-package decks. Readings CARRIES OVER / NO CARRY-OVER SHOWN / PRACTICE DID NOT TAKE.
- **T29 (13:02): PRACTICE DID NOT TAKE.** Arm I (decks built around 67 links) against arm C (the same decks with plain stand-ins), 8,000 games each: on the practised links (check M) 50.6% [49.7, 51.5], on links neither saw (primary P) 50.4% [49.5, 51.3], random decks 49.7%, and against the champion on unseen-link decks I 49.3%, C 49.2%: all NOT DISTINGUISHABLE, 0 errors. Eight generations of practice on these links did not make this network measurably better with them than the same practice with plain cards, so T29 says nothing about carry-over. It does not say combos are worthless in Lorcana: either these rules-data links add little in play, or the network did not learn them at this dose; T31 measures the first for the champion.
- **T30** (`planner/runs/league-practice-cal-20261123`, pinned 11:35, starts when T29 ends): calibrates the practice
  step at the planned dose (2 x 1,000 deals, 200 measured) on 4 control probes of a generation-0 league of the 27 Nov 22
  decks; MEASURES PRACTICE if the pooled control gain's lower end is above 0.

- **T31** (`planner/runs/az-combo-use-20261123`, waits for T30): does the champion use combos? Alex's four-version design (both cards / A / B / neither, same positions and seed) on 40 links of K (407 combo_packages links, at most 8 per card, all 23 families), champion on both sides, random opponents; USES COMBOS if the pooled interaction's lower end is above 0.
- **T32** (`planner/runs/az-combo-train-20261123`, waits for T31): Alex's practical version. Arm K trains on half K-link decks, half ordinary decks (T26 P4 recipe from the champion); LK = K against the champion on link decks (primary), RD = on random decks (guard), plus T26-P4, league decks and T31's deals replayed by K. BETTER WITH KNOWN LINKS makes K the deck search's judge; RD STRONGER makes it champion.
- 12:07: T31 and T32 started early by mistake (their wait matched a restart note in a chain.log); killed within the minute, partial games deleted, waits now match only "done: " or "stopped by an error".
- Next after T32 (Alex): a test centred on the hub cards (the four bounce cards in 56% of all 5,834 links).
- **No dead cards, and polishing (Alex: "If a card does nothing in a deck, it should never be in there in the first place"):** lab branch `py-league-polish` 9a983d7 (from py-league-champ 07b34f7, which stays pinned for T30). `planner/dead_text.py` reads the compiled card programs: an item or action is dead when every ability is idle in that deck (needs own cards of kinds the deck lacks, a move without an own location, rule 4.7.1, or only returns itself with nothing to gain). Of the 27 Nov 22 league decks, exactly the four with Bunch of Balloons hold one. meta_league swaps dead cards out of imports, samplers and every child (purge_dead), and new_deck refuses one; `polish` (every polish_every generations, and `meta_league polish` for finalists) measures each distinct card against a plain stand-in on paired deals and proposes the deck without the cards that add nothing, judged like any child. Tests 8 + 27 + round robin; end-to-end smoke with the champion as judge.

- **T29 addendum, combo usage** (`planner/runs/az-interaction-20261123/combo-usage/`, reported only): engine-rs branch `combo-trace` c029f44 (read-only `usage_rows_from` + bin `combo_trace`, replays records and exports each move's history rows and board). On match M, per link and game: both cards drawn 67%, both played 19%, producer used with its partner in play 6.6%, link fired 1.3% (upper bound 3.4%), bounce-and-replay 0.2%; the practised copy no more than the plain one. The combos showed up but were almost never carried out, so T29 cannot say what they are worth.
- **T30 (13:25): MEASURES PRACTICE.** Pooled control gain +9.6 points [7.1, 12.0] (4 controls, 800 deals; each +7.0 to +12.3); two targets +10.1 and +8.6, no nursery (excess about 0). Probe intervals are about +-5 points, the size of the nursery margin. About 205 s a probe (150-200 s of practice).
- T32 cancelled before any game (Alex: "Swap for hub test"); **T33** (`planner/runs/az-hub-20261123`, pinned 13:19, waits for T31): bounce-and-replay hub decks, arm H practises them; four versions (bounce and partners, each replaced by plain cards), COMBO and BOUNCE readings for H and the champion.

- **T31 (13:37): NO COMBO VALUE SHOWN.** Pooled interaction +0.8 points [-0.8, +2.3] over 2,000 deals; win rates AB 49.8%, A 52.9%, B 51.4%, both stand-ins 55.2%: each link card did worse than a plain card of its cost. The champion fired the links in 1.25% of AB link-games (bounce-and-replay 0%; `USAGE-NOTE.md`), so the null says nothing about the links' worth.
- **Forced combo practice built** (Alex: "Yes, build it"): engine-rs branch `combo-force` 0e33851, `planner::combo` + `az_selfplay --combo-links FILE --combo-force P` (in forced games both seats fire known links, replay bounced partners, set partners up; searches still recorded, only the move played changes). Flag off: 100/100 games and 2,151/2,151 decisions identical to 3b5a509. Forced: links fire in 10.7% of link-games against 1.4%. combo_trace reads self-play games with --tasks.
- **T34** (`planner/runs/az-force-20261123`, pinned 13:37, waits for T33): T29's arm I with half the games forced (arm F); F against C on practised links (FORCED PRACTICE TOOK), F against I with firing counted (USES THEM MORE), plus unseen links and the random-deck guard.
- **T35** (`planner/runs/az-hub-force-20261123`, pinned 13:59, waits for T34; Alex: "Queue it, gated"): runs only if T34's use reading is USES THEM MORE, else writes SKIPPED.md. Arm HF = T33's arm H on the same deals with half the games forced on the 1,370 hub bounce-and-replay links; primary reading: does HF replay its bounced partners more than H in the four-version AB games (USES THEM MORE, deal bootstrap), plus COMBO/BOUNCE for HF, HF against H on hub decks, and the random-deck guard (a newer champion from T33/T34 makes a STRONGER HF a candidate only). A 13:58 false start ended in the start checks before any game.
- **Package keeping in the deck search** (Alex: "Yes, add it", from the EvoStone2/ByteRL review's "protect unfamiliar strategies"): lab branch `py-league-polish` f370030. A deck keeps every combo package its line inserted (`kept_packages` on the deck record; a crossover child also keeps any of its mate's packages it still holds). When a swap, recount, crossover or a new package cuts a member below 3 copies, `keep_packages` puts it back at the parent's count and trims support cards instead. Only polishing (a member that adds nothing to the deck's wins) or the dead-card rule can drop a member, and the deck's description says so. A child that cut no member is unchanged and draws no random number, so with no kept packages every proposal is identical to 9a983d7 (12 generations of 30 children compared). On a real initialized league with Codex's 512 usable packages (3 generations of proposals, package operator weighted up, no games): 13 of 36 children kept a package, lines three generations deep, none lost, records intact after save and reload. Tests 31 + 8 + round robin 17; end-to-end smoke (2 generations, champion as judge, 1 min 37 s) clean, its package child recorded as keeping its package.

- **T33 (14:39): combo NOT SHOWN, BOUNCE COSTS, for both pilots; the bots did not play the line.** Four versions, 1,000 deals each: practised arm H won AB 53.9% / A (partners plain) 61.9% / B (bounce cards plain) 58.4% / none 66.3%; combo -0.1 points [-2.6, +2.2], bounce -4.5 [-6.3, -2.8]. Champion: combo +0.5 [-2.0, +2.8], bounce -3.4 [-5.3, -1.6]. Practice changed neither (NOT SHOWN). H against the champion: hub decks 50.8% [49.9, 51.8] NOT DISTINGUISHABLE, random decks 48.9% [48.0, 49.8] WEAKER (no new champion). Replay count (`az-hub-20261123/replay-usage/`, reported only, T35's frozen combo_trace + hub_usage): both bots play a bounce card in ~60% of AB games but aim it at the opponent (H: 2,307 opponent cards and 127 own partners out of play over 3,939 uses); a partner was bounced and replayed in 2.3% of H's games and 1.5% of the champion's (+0.8 [+0.2, +1.4]). So BOUNCE COSTS is about the bounce cards as these bots use them (removal), not about bounce-and-replay, which almost never happened; the README's pre-registered "crosses off most of the ontology's links" is therefore not drawn.

- **T34 (15:34): forced practice did not take, and did not change use.** Arm F (T29's arm I with half the self-play games forced: 31,912 forced games, 8,682 link lines fired, 3,008 replays) against C on practised-link decks 50.8% [49.9, 51.7], against I 49.8% [49.0, 50.7], unseen links 50.5%, random decks against the champion 49.7%: all NOT DISTINGUISHABLE. Unforced firing F 1.54% against I 1.26% of link-games, +0.28 points [-0.07, +0.63]: NO CHANGE IN USE SHOWN (bounce-and-replay 0.13% against 0.27%). Why forcing is a weak lever by design: a forced game records the search's own visits as the policy target and plays the forced move, so the line can only be learned through the value target (half the game result, half the search's own estimate at q-weight 0.5), and the network has to tell post-combo positions apart to learn it.
- **T35 skipped by its gate** (15:34; `az-hub-force-20261123/SKIPPED.md`, nothing trained or played).
- **What the network can see (checked 15:00, az-scale encoder):** 1,000 inputs = 58 scalars + 8 board slots per side x 17 numbers (strength, willpower, damage, lore, ready, dry, location, Resist/Challenger/Singer values, Evasive/Ward/Bodyguard/Rush/Support/Reckless) + per-zone sums of 134 card features (hand, own board, opponent board, own library, opponent discard). Abilities exist only as category flags (trigger kind, event listened for, kind of effect, static kind) without amounts, conditions or targets, and on the board only as zone totals not attached to the character that has them; items in play only as those totals. Moves carry the played card's and target's flags and stats. So the search sees an ability's immediate result, but the position judgment cannot value abilities that pay off later. Proposed next (awaiting Alex): an ability check (each ability card against the same card with its ability removed), then a network that encodes each card with its abilities.

Nothing running now (15:35).

- **Alex, 15:40: "We need to show them abilities and how to use them. I don't want to come back to this and have the bot not trained on something because it is missing a very basic piece of information that a human player would have."** History owed to him: last night's evidence blocks (T12 board block, T14 per-slot card vectors + known opponent hand, T20 all of it over a block) gained nothing, but they showed only the 134 coarse card tags (no amounts, targets, conditions, costs, durations; 80 of 120 operation kinds and 10 of 20 static kinds absent), bolted onto the trained MLP at zero weight, trained one block at lr 3e-5, ~2,300 raw extra inputs (memorized).
- **Card tokens built:** lab branch `py-abilities` 4f00e56 (from py-redeals 8f7d4ae), `planner/card_tokens.py`: every non-null leaf of every compiled card program becomes a token, bound to its operation (`op:draw.amount=1`, `listen.filter.max_cost=2`, `condition.left.event=discard_entered`); 1,227 cards, 11,125 ability details, 3,292 tokens (1,239 in two or more cards); only printed text, ids and rulings left out; tests 4.
- **Plan:** a network built around cards (one shared card reader over the tokens; every character, item and location an entity with its own state and its card's abilities; hand, discards, known opponent cards and moves through the same reader), a checklist of everything a human can know with a test per item, the champion's stored games re-encoded for a cheap screen against the champion, then real self-play training, then the ability check and combo/hub counts to show use. Python training without autodiff (numpy, hand-written gradients) is the bottleneck: asked Alex whether to install PyTorch.
- **Alex, 16:05: "Aren't we using rust?"** -> no PyTorch: the new network's training goes into the Rust trainer (hand-written, numerically checked gradients). His example of what the bot must understand: Don Karnage - Khan's Courier in play lets Don Karnage - Debonair Pirate Shift in for 4 (deal 1 damage to each opposing character), then Prince Phillip - Vanquisher of Foes banishes all opposing damaged characters. Today's card vectors show Debonair Pirate only as Shift + an on-play + a continuous ability and Phillip as Shift + Evasive + an on-play ability: damage_all and batch_banish are outside the 40-op vocabulary. Design additions: (1) consequence previews in the position for cards in hand, affordable or not (what playing it now would do), so setups show; last night's v5 preview covered legal moves only, one-batch screen, no gain, +61% CPU; (2) a damage-state link kind for the combo finder (79 cards deal damage by an ability, 17 act on damaged characters; Codex's three link kinds have none); (3) a scenario test of Alex's line (does the bot find it?).
- **Alex, 16:10: "That is an actual meta strategy, so I don't know if training on it is cheating in the first principles test we are running."** Boundary adopted (pending his word): card text, engine-computed previews and link kinds are fair because they come from the rules data, but a new link kind must be generic and complete (every state a card's effect creates paired with every card whose effect or condition needs it: damaged, exerted, ready, cards under, at a location, in discard), not chosen for a meta pair. Known human-meta lines (Karnage -> Phillip) are held-out checks only: reported, never used for training, forced practice, network or deck selection, or seeding the deck search. Rediscovering one unaided is the strongest evidence for the first-principles approach.
- **Alex, 16:20 (with an Amber/Emerald discard-song-AOE decklist from a deck site, for understanding the goal only, kept out of training and seeding):** "our decks should look like that when the bot is done with them. We should be able to see some kind of overarching theme"; "our runs need to be focused on making the network understand how the cards work so that it can actually strategize"; "if building it in python slows it down, do not build it in python"; "If the network is not 'taking' to the idea that certain cards have certain abilities that do certain things, that is a failure on the design of the network, not proof that the information is useless." Last night's set-asides (T12 board evidence incl. own discard, statuses, cards under, ink drops; T14 per-character card identity and known opponent hand; T20 all; T24 effect preview) are therefore reopened as requirements, not options. Memory: lorcana-information-first.

## Night results (Claude), November 22, chain ended 08:41 Eastern

Full report: `planner/runs/night-20261122/MORNING_REPORT.md`. The night's compute is over, including the
head-to-head check below (finished 08:54); nothing of Claude's is running.

- Block A: more of the v2 recipe made net-024 slightly worse (v3-net-008 48.6% [47.6, 49.5] against it, WEAKER).
  **net-024 stays the champion**; the recipe has plateaued, so the next pilot run should change the recipe.
- Block B, `league-az-20261122`: 77 generations, 540,704 games, final mix Ruby/Sapphire 58%, Emerald/Ruby 37%,
  Emerald/Sapphire 5%, every deck built that night. Claude stopped it by hand at 06:05 (reason in the night folder's
  notes.md): the pre-registered plateau rule cannot fire while near-copy variants keep taking 5% of the mix.
- Block C, `league-az-20261122-rep`, a replicate from the same start with new random proposals: 38 generations,
  282,160 games. It never gave Ruby/Sapphire any weight and ended Amber/Ruby 60%, Emerald/Ruby 27%, Amber/Emerald 9%.
  **One league run is one sample of the search, not the meta.** Shared by both: Ruby in about 90% of the mix, the
  Emerald/Ruby family from v4league-L027-26, and Slushy - Glacial Guster in nearly every leading deck.
- Head-to-head check, `planner/runs/league-az-20261122-h2h` (README.md fixed before any game; 19,880 games):
  - The final mix beats the generation-40 mix 55.0% [53.4, 56.7]. The league kept improving after generation 40,
    though its meter saw almost none of it.
  - No difference against generation 55: 51.1% [49.5, 52.8].
  - The control, generation 40 against 20: 57.4% [55.8, 59.1].
  - The replicate's final mix is weaker than the original's at the same length: 47.7% [46.0, 49.4].

## Overnight dashboard connected, November 22 around 1 a.m. Eastern

Alex asked to follow tonight's training and deck evolution in the morning.
The read-only observer now composes `night-20261122`, its `az-v3-20261122`
pilot block, the planned `league-az-20261122` and the optional final block.
Open http://127.0.0.1:8781/?run=night-20261122. New league outputs are picked up
automatically; older bookmarks retain their records and offer a tonight shortcut.

The view shows measured learning curves, champion challenges, confirmed champion
versus latest candidate, league leaders with art/full lists/card changes, all-pair
coverage and recorded stop reasons. The morning notebook summarizes recorded
results, without inventing behavioral strategies or claiming untested combos.
AZ v2/v3 result formats are supported, including the completed net-024 benchmark
that the older adapter had omitted. Promotion gates and reporting-only benchmarks
remain distinct. League mix share is labeled separately from win rate.

All 90 focused observer checks pass. Browser verification covered the actual live
campaign and an isolated synthetic completed-night preview, including loaded art,
full 60-card lists, parent changes and finished-game denominators. The temporary
preview is removed after validation. The dashboard server was started on 8781;
training, its source files and outputs, the coordinator and phone server were
not changed. Only the observer and these handoff records were edited.

## Night runs (Claude), November 22 from 00:15 to about 08:45 Eastern

Alex, Nov 21 ~23:45: "Will you be able to fill the night? If we plateau, I don't want us wasting precious hours on
doing the same thing." Pre-registered in `planner/runs/night-20261122/README.md`, before any of these games and before
the ranking below had a result. Please do not start an overlapping compute job before about 08:45.

- Block A, the pilot loop (running from 00:15): `planner/runs/az-v3-20261122`, more of the v2 recipe from net-024 in
  8-generation segments, each followed by a progress test against the champion; it stops at the first test that is
  not STRONGER. It writes `champion.json`.
- Block B, the deck loop: `planner/runs/league-az-20261122`, the meta league (planner/meta_league.py on py-league-az
  509c3f3, `--judge-az`) judged by block A's champion, starting from the Nov 20 v4 league's final core. A plateau
  watcher stops it when 10 generations bring no newcomer that beats the meta and no new deck in the mix.
- Block C, only with 75 minutes or more left: one more pilot segment if block A had not plateaued, else a replicate
  league with another seed. `night.sh` (task in Claude's session) runs B and C; `night.log` records the switches.
- The deck ranking `planner/runs/rust-roundrobin-az-20261121` finished at 00:15: ALIKE, net-024 vs v4 rank
  correlation 0.898 [0.882, 0.909]. It is reporting only: the night's plan was fixed before it and does not read it.
  `comparison.md` there: v4 reproduces Nov 20's field scores exactly on the new engine.

## Final AZ benchmark display corrected, November 21 morning

The observer now puts the completed V4 benchmark verdicts ahead of monitoring.
Original checkpoint 48 and continuation checkpoint 76 results keep distinct stage
identities and 64/256 simulation budgets. The latest primary result is 55.79%
against V4 (8,064 games; 95% interval 54.85–56.78); the 256-simulation secondary is
59.97%. These are results on the reused eight-deck benchmark, not untouched tests.
The separate approximately matched-compute check concerns checkpoint 48 only:
49.93% with an interval crossing 50%, using estimated aggregate worker-time.
Checkpoint 76's progress test against 48 was not distinguishable from even.

Only observer code and documentation changed. All 66 focused observer tests pass;
browser verification covers the visible verdict, checkpoint identity, budget
filters and separate chart series. No games, weights, training source or engine
rules were changed.

## Dashboard upgrade, November 21 after midnight Eastern

Alex requested visible live tests, graphs, charts and card artwork suitable for
a layperson. `observer/` now reads the active `az-scale-20261120` loop, the earlier
AZ proof run and the completed meta league, alongside prior discovery formats.
The localhost dashboard on port 8781 refreshes every 15 seconds and uses actual
process evidence for running status. It shows measured learning curves, live
stages, visual decks/cost curves, card details, league mix history and all-pair
comparison coverage. Monitoring and independent final checks stay separate.

This work changes only the read-only observer and these handoff records. No
running experiment, training source, seeds, checkpoints, phone game server or
queued continuation was changed. Current AZ training is pilot learning on fresh
generated decks; its displayed sample lists are actual examples, not discovered
champions. Official artwork is available for all 1,227 local canonical Core cards.
The observer's README lists formats, endpoints and focused checks.

## Meta league prototype running (Claude), November 20 from 7:07 p.m. Eastern

Alex approved building and running a prototype ("Yes, build it"). Code: `planner/meta_league.py`
(py-discovery `6b2d9cc`). Run: `planner/runs/meta-league-20261120-1905` (README.md has the plan
and pre-decided readings). Fixed judge v4; equilibrium meta over an active core; budget by promise
with a floor across all 15 pairs; apprentice practice probes; a meter of how far new decks still
beat the meta. Training-side only, 8 workers, hard 1.25-hour budget, ends by about 8:20 p.m.
Please do not start an overlapping compute job before it finishes. `STOP` in the run folder stops
it at the next generation boundary.

Queued right after it (Alex: "Yes, run it"): the deck-aware training test,
`planner/runs/deckaware-train-20261120` (README.md has the plan and pre-decided verdict). Its
orchestrator (run.pid) waits for the league, then trains two arms (deck-aware vs identical v4-layout
control) and plays them on the held-out decks; about 75 minutes, ending around 9:40 p.m. Code:
Python py-deckaware `96347b5`, Rust planner-deckaware `ac846f0` (worktrees/planner-deckaware).
Please keep the machine free until it ends.

Design for what comes next (Alex: "Yes, design it"): `output/analysis/learner-design-20261120/README.md`.
Queued after the deck-aware test (Alex: "Yes, build them"): `planner/runs/learner-e1e2-20261120` (E1 data
volume, E2 TD(lambda) targets; README has the pre-decided verdicts), ending about 11:30 p.m.
The learner is the bottleneck to the meta; E1 (data volume) and E2 (TD(lambda) targets) use only the
20.6M self-play positions already on disk. Claude owns the learner work (py-deckaware, planner-deckaware).

## Combo run stopped intentionally, November20 at5:25:58p.m.Eastern

The user asked whether this run should be stopped. Codex recommended and performed
a controlled stop because the new one-round regimen repeatedly produces rejected
policies that still assess decks. Driver17061 and all of its workers exited; the
supervisor13183 also exited. No automatic restart is queued. Dashboard queue status
is cancelled with an explicit intentional-stop message. The older four-hour run
is preserved. Do not restart this configuration without a separately named,
corrected experiment. See `planner/runs/rust-combo-discovery-next/STOP_REPORT.md`.

One all-pair generation completed (37,800 comparison/probe games,3,660 practice
games with exactly468 per pair). The first update scored37.61% and was rejected.
Generation93 was rolled back cleanly; partial files are retained but uncommitted.
The accepted starting champion remains intact. No executable source was edited
while stopping the run.

## All fifteen ink pairs protected, November20 at5:01p.m.Eastern

Alex pointed out that all15 combinations need a fair chance to learn their combos.
The queued next run now uses `output/experiments/combo-next-v2/source/run_combo.py`,
with two protected evolving decks and two new candidates per pair every generation.
Every pair gets a package/support trial and an ordinary trial; none are cut early.
Training and gates use a complete60-deck cycle, with exactly four decks per pair,
so listing order cannot bias practice. Protected search slots are not strength
rankings or equal-winner quotas. Read `output/experiments/combo-next-v2/README.md`.

The v1 waiting supervisor was stopped; the v2 supervisor (PID13183 at launch)
replaces it, preserving the current parent and the original5:11p.m.deadline. Its
four-hour/30-generation/eight-worker budget is unchanged. Status remains at
`output/experiments/combo-next/QUEUE.json`; immutable input plan is now in
`output/experiments/combo-next-v2/queue-plan.json` (132 frozen files). Do not start
an overlapping job or edit the v2 executable sources. No held-out inputs or new
engine rules are involved. The dashboard now shows all15 pairs' allocated and
completed practice/refinement counts when the new run emits them.

## Automatic next-run handoff authorized, November 20 at 3:03 p.m. Eastern

Alex explicitly requested: "Start the combo-focused run as soon as the current
one finishes, and keep the dashboard updated so I can follow what it learns."
The local `output/experiments/combo-next/queue_run.py` dependency supervisor is
running (PID 63464 at launch), waiting for parent PID 20540 and all its workers
to exit normally. Do not start another copy or alter either frozen run source.

Target: `planner/runs/rust-combo-discovery-next`, four hours from actual launch
or 30 additional generations, eight game workers. `QUEUE.json` records waiting,
preparing, running, completion or attention. The dashboard displays that status
and a target Combos link. The supervisor freezes 130 source/input files and
requires matching final state/summary/event. STOP/error/source drift blocks the
handoff. It does not kill or restart the parent. The current parent deadline is
5:11 p.m. Eastern. No paid compute or new held-out campaign is included.

## Next-run package search, implemented November 20

Alex requested joint combo proposals, bounded practice before elimination and
dashboard visibility, without interrupting the current run. Codex implemented
the isolated extension in `output/experiments/combo-next/source/`; see
`output/experiments/combo-next/README.md` for exact defaults and launch commands.
Do not start an overlapping long run. The later authorization above supersedes
the earlier not-queued status: one dependency handoff is now queued.

Alex's further steering is to make learning combinations a deliberate curriculum
for both ordinary play and deckbuilding: setups, timing, resource costs and when
the plan fails. Use package hypotheses to allocate experience, while completed
game outcomes remain the objective. Executing a sequence alone is not a reward or
evidence that it was a good decision. The fixed default bot remains evaluation
only; exploitability against it is not a universal strength claim.

The new driver retains the existing Rust engine/learner, adds ontology-derived
two/three-card packages and package-preserving support changes, practices trials
with all ordinary new candidates and broad population/archive decks before
cutting, and records actual trial exposure. Default practice is 1,600 deals per
generation (3,200 self-play games across the mixed deck bank). Competitive retention
uses one common newly trained assessment pilot, even if its global promotion gate
rejects it; accepted champion and assessment pilot remain separately persisted
and labeled. Retention still uses game outcomes; the protected family
nursery has a capacity and expiry. Rejected learner checkpoints remain distinct
from accepted champions. Future protocols seal all new source/catalog hashes.

The local observer now has a **Combos** tab with exact text/mechanisms, practice,
before/after deck results, retention, and output-only sampled Rust action replays.
Hypotheses, observed co-use, causal contribution and official rules verification
are separate claims. No causal test or held-out rerun is a new launch gate.

The disposable single-worker `rust-combo-smoke-20261120-v5` completed successfully
(96 comparison + 32 self-play + 48 gate games). A real generated package received
12 completed practice games; the new checkpoint failed its gate, honestly shown.
Eight exact replays succeeded with no observed two-member same-turn clip. This
proves integration, not bot improvement. Focused code/observer tests also pass.
Preserve the active run. When it finishes, prepare a separately named next run
from its committed training state and training-side champion, using the README.

## Latest steering: results first, November 20 afternoon

Active continuation: `planner/runs/rust-discovery-push-20261120-131124`, Python
PID 20540, hard deadline November 20 at 5:11 p.m. Eastern. Up to eight game
workers are allocated. Check the process before starting another compute-heavy
job. The initial 8,000 new self-play games completed with zero reported errors.
Run details and stopping instructions are in that run's `notes.md`.

Alex explicitly wants continued deck evolution and learning pushed toward
diminishing returns, with additional tests and preparation deferred until later.
The proposed validation/replication work is therefore not a prerequisite to
continuing exploratory discovery. Use the existing engine/policy configuration,
training-side state and training-gate champion; keep known limitations visible
and results provisional. Preserve the evaluator/training separation and bounded
local runtime. Do not turn this into another audit or architecture round.
This supersedes the sequencing of the earlier next-round proposal, not the
requirement to support eventual competitive/rules claims with evidence.

Recorded November 19, 2026. This preserves Alex's decisions from the discussion;
it is not a claim that the pipeline or dashboard is already complete.

## What Alex wants

Discover strong, independently generated Core decks and interactions from the
official rules/card text and this project's own games. Alex's primary experience
is following the bot's learning, deckbuilding and emerging meta as it develops.
After frozen submissions, turn top decks into evidence-based player guides for
practice and potential tournament play. Simulator exploits are defects, not wins.

## Ownership

- Claude owns known engine-bug closure, Rust learning/deck-search integration,
  bounded experiment protocols and telemetry production in future run sources.
- Codex owns `observer/`: read-only local data adaptation, dashboard, explanatory
  presentation and its checks. Claude should read its contract and emit data,
  rather than building a second dashboard or editing these files concurrently.
- Share additive outputs through [observer/TELEMETRY.md](observer/TELEMETRY.md).
  Keep one integrator for shared changes and separate checkouts for independent
  writers. No edits to executable sources of active frozen runs.

## How Claude should proceed

1. Read this file, `AGENTS.md`, the known-issues/handover records and telemetry
   contract. Report the actual current commit/run state; do not restart the plan
   from older chat excerpts. Preserve active runs and the phone server.
2. Finish the existing named Core rules defects using official sources, focused
   regression checks and one combined final verification. Frequency determines
   order, not permission to leave known bugs unfixed. Work from the finite issue
   list; reopen an audit only for a concrete failing case. No guessed rulings.
   Disclose unresolved interpretations and their effect on any claims.
3. In parallel, connect legal deck proposal/mutation and population selection to
   Rust training-side games. Existing fixed-deck learning success does not mean
   deck discovery is implemented. Existing evaluator-only rankings must remain
   reporting only; they must not pick cards, candidates, weights or champions.
4. Preserve meaningful exploration across legal ink combinations and diverse
   deck candidates. Allow eventual winners to concentrate in any combinations.
   Generate decks from legal card facts; supply no tournament lists, preferred
   cards, archetype recipes or human-selected curves. Use ontology relationships
   for mechanical hypotheses, then test them. No outside engine implementations.
5. Alternate two measurable loops: compare deck changes under an unchanged
   pilot/search budget; improve pilots from their own varied games and test them
   on unchanged decks. Retain historical opponents, counters and archived decks.
   Give promising unfamiliar decks fair search/adaptation budgets. An early weak
   pilot's failure is not proof that an entire strategy cannot work.
6. Emit telemetry while implementing that loop. Start with real run progress,
   exact deck lists/ancestry, comparisons, checkpoints and explicit empty states.
   Then add interaction nominations and their actual replay/ablation evidence.
   Do not block integration on a new ontology rewrite or elaborate explanation
   framework. Existing typed programs/features remain usable.
7. Run a small, declared local smoke budget before an extended discovery run.
   It must exercise generated deck changes, Rust games, pilot learning, useful
   telemetry and the separation between selection and held-out reporting. Use
   the completed fixed-deck result as scoped evidence, not proof of transfer.
   No fresh eight-hour or paid-compute authorization is implied by this handoff.
8. After the engine gate and smoke test, propose or run only the bounded local
   discovery budget already authorized in the active session. Produce exact
   decklists, lineage, comparable matchup results, reproducible verified lines
   and honest negative results. Further runtime needs its own explicit scope.

## What the ontology contributes

The typed card/effect model describes triggers, events, operations, costs,
conditions and restrictions. Its programs feed execution and supply compressed
features to the neural scorer. Mechanical joins can nominate candidate
interactions, and traces can explain observed relationships. An ontology path
does not establish playability or competitive value: the engine and controlled
games test those. Keep official facts separate from learned hypotheses.

## What the dashboard must show

- As-of timestamp, generation/checkpoint, games, budget consumed, throughput,
  errors/unfinished accounting and explicit run scope. Recent file activity does
  not establish that a process is alive.
- Pilot progress on unchanged decks and deck progress under unchanged pilots,
  with samples, settings and uncertainty.
- Exact decklists, ancestor/descendant changes and training-side retention
  reasons; a matchup matrix rather than one supposedly universal champion.
- Card/ink-combination coverage and diversity. Exploration randomness and
  population diversity are different controls; more entropy is not itself progress.
- A journal distinguishing suspected interaction, observed legal execution,
  rules verification and supported performance benefit. Co-occurrence in winning
  decks alone is not synergy. Preserve failure cases and limitations.
- Replay-backed, plain-language strategy summaries; describe behavior and
  tested consequences rather than inventing the neural network's thoughts.
- Distinct training-side and evaluator-only views. No dashboard feedback may
  leak held-out data into selection, training, archive or scheduling.

## Completion and claims

The known-bug final checks, pipeline smoke test and a bounded discovery report
are finite gates. Full Core/meta claims require full semantic coverage, not a
denominator narrowed to currently usable cards. Restricted-pool work may be
reported clearly as such. A known defect or unresolved ruling affecting a line
prevents presenting it as a verified tournament discovery.

The earlier four-track agreement and track independence remain in `AGENTS.md`.
This handoff advances the current Rust track; it does not silently merge their
experiences, erase other tracks or authorize a new multi-track campaign.

Detailed requirements already preserved:
[observation history](output/analysis/discovery-player-guides/OBSERVABILITY.md)
and [player guides](output/analysis/discovery-player-guides/REQUIREMENTS.md).

## Qualifications to Claude's proposed loop

Alex shared the planned loop while this handoff was being built. Its general
direction is compatible with this plan, subject to these explicit qualifications:

- Fifteen cards with four copies each is a starting sampler, not a limitation on
  evolved decklists. Permit legal variable copy counts and assess sensitivity to
  initialization; it is not a uniform sample of every possible deck.
- Report the provenance and validation level of the claimed 252 interactions.
  A pattern match, legal replay and performance ablation establish different
  things. Historical findings need revalidation on the current frozen engine and
  card text before they become current verified combo recommendations.
- Opponent history helps expose cycling. Do not require a candidate to beat
  every historical winner: a useful counter may lose to another retained deck.
  Compare against a declared opponent distribution and retain complementary
  alternatives. A hall of fame does not guarantee cycles disappear.
- Early elimination is a compute allocation method, not evidence that a poorly
  piloted strategy is intrinsically weak. Specify uncertainty/seat controls,
  minimum exploration and revisit budgets before a batch. Account for repeated
  testing and finalist selection in the final independent measurement.
- The measured throughput of one pilot/deck/search setting does not guarantee
  the same rate for evolved decks, deeper search or interaction checks. Record
  actual end-to-end experiment time as well as game-runner throughput.
- Agreement between two pilots on one random-deck pool is scoped evidence of
  ranking stability. It cannot certify all future evolved decks, and disagreement
  alone does not identify which pilot ranks decks correctly. Recheck finalists
  with comparable independent pilots/adaptation budgets.

These are implementation requirements and limits on interpretation, not new
official game rules. They do not authorize feeding current evaluation-only
ranking results back into deck search or adding another open-ended audit round.

If a ranking diagnostic will determine pilot choice or the next training/search
schedule, declare fresh diagnostic games as training-side before generating
them. Existing `EVAL_ONLY` games remain reporting only; do not relabel them after
seeing the results to bypass the separation. The current ranking protocol's
conditional next-step suggestions do not override this project's boundary.

## Human play release, 2026-11-23 00:03 EST

- Main 8770 now offers pinned champion T7-same: Rust AZ64, known redeals, value mulligans.
  Default independent random deck; also five saved evolved lists and mirror. Both
  lists public/inspectable with card art. Dashboard 8781 has **Play strongest bot**.
- Bank:planner/play_discovery_decks.json, actual evolved finalists ranked earlier
  under T5-net-008, explicitly not T7-ranked. Human games never train.
- Native 70ce669, SHA21113e21b7f40adce9491e7657af1b3ec0f81f02feb1ac9426dbe76c9f302d60.
  Keep worktrees/planner-play-az/target/planner/planner_guest frozen while live.
- 72 Python+ 29 Rust tests pass; 7 real games / 669 plies complete without errors or
  fallback. Main HTTP first turns/browser picker verified. Proof/report:
  output/analysis/az-play-integration/deployed/. Functional validation only; the
  bridge may forget earlier reveals and refuses unsupported reconstruction.
- Main PID66253,same private key, detached. Preview8771 preserved for current
  match; new matches use 8770. Active training untouched. Guide:planner/PLAY_CHAMPION.md.
- New backend files:planner/az_play_pilot.py,az_public_replay.py;tests/fixtures included.

- **Alex, 11/23 evening (governing; do not reopen):** "If strategically different situations look identical to the learned evaluator, it cannot learn to evaluate them differently." Requirements: complete information; usable structure (effects, conditions and targets kept together; which card has each ability); demonstrated learning (when an interaction helps, when to prepare it, when to abandon it); deck discovery across all 15 ink pairs with explanations grounded in games. **Next milestone:** a running CardNet pilot that demonstrably uses previously missing information, then a bounded deck-discovery run producing decklists, useful combinations and readable strategies. Design: engine-rs `planner-cards` docs/CARDNET.md (contract v2 1bdce03 after Codex's review: knowledge-based hidden zones, particular copies linked, pending abilities, move actor/target; ordered tokens, py-abilities acc251d).


## CardNet vision alignment, reviewed November 23, 2026

This records Alex's existing requirements after Codex reviewed the current
`worktrees/planner-cards/docs/CARDNET.md` contract v2 (1bdce03). It clarifies the
finish line for the current build; it does not start a run or change an active
executable. The same v2 document was present in cardnet-model and cardnet-obs at
review time. The implementation is still in progress.

### Governing outcome

Deliver a pilot that can learn from complete card semantics and legitimately
available state, learn when interactions help and when to abandon them, then use
that pilot to discover strong Core decks across all 15 ink pairs. Alex must be
able to follow learning and deck evolution on the dashboard and receive
replay-backed strategy guides for the leading decks. Official rules/card text
and self-generated experience remain the inputs; human tournament decks and
known meta lines stay outside training, seeding and selection.

### Remaining information requirements

- Preserve operation-instance structure, order, repeats, branch membership and
  parameter/selector binding in the card representation. The current proposal's
  bag plus adjacent operation-kind pairs is insufficient: `draw 1; discard 1;
  draw 2` and `draw 2; discard 1; draw 1` have the same leaf bag and the same kind
  pairs. Use structured operations or sequence/instance paths. This is a specific
  representation correction, not a new general audit.
- Legally remembered facedown-under and play_rest cards remain a gap in the
  native knowledge tracker. Lack of tracking does not establish that a human
  could not know them. Close that gap before claiming complete known information;
  never substitute the engine's true hidden identities. Known deck positions and
  revealed inks are already required by contract v2.
- Earlier picks and pending decisions must preserve the roles/order a rule uses.
  Two picks with different jobs must remain distinguishable when their order is
  reversed. A multiset is appropriate only where order and role are irrelevant.

### Finish the complete learning-to-discovery loop

1. Finish the existing observation/model/records/trainer integration and its
   finite correctness/privacy checks. Rust owns the measured runtime paths;
   the one-time offline token export does not add Python to those paths.
2. Before the fixed 128,000-game fresh phase starts, record the actual experience
   mixture and exposure allocation. Complete inputs alone do not supply useful
   interaction experience. Specify broad generated-deck experience and generic
   rules-derived interaction/package practice, with meaningful exposure across
   all 15 ink pairs. If representation training and package practice are separate
   stages, name both and their budgets explicitly. For any assisted actions,
   record how executed actions, policy targets and value targets are formed.
   Do not silently treat the P4 recipe as a complete combo curriculum.
3. The bootstrap remains diagnostic. At generations 4/8/12/16 show the declared
   learning and ability-use results. At the fixed phase's end report which pilot
   is usable and why against criteria recorded before launch. A failed phase
   gets a concrete failure report; extra tuning blocks do not start automatically.
4. Make the next integration milestone explicit: connect the resulting CardNet
   pilot to the existing Rust-backed deck league and practice loop, preserve
   package members while evolving support, retain historical opponents/counters,
   and allocate exploration across all 15 ink pairs. Compare deck changes under
   an unchanged assessment pilot; label pilot revisions when learning resumes.
5. Execute only the bounded discovery budget authorized for that run. Deliver
   actual generated decklists and ancestry, comparable matchup results, useful
   legal combinations and negative findings, followed by concise player guides
   for the leading decks. This step is part of the intended outcome; completing
   CardNet's neural forward pass or pilot diagnostics alone does not finish it.

### Visible evidence is a deliverable

Emit the existing observer/TELEMETRY.md contract while the run operates: phase,
checkpoint, games, budget/time consumed, throughput and errors; allocated and
completed candidate/practice exposure for each ink pair; exact decklists and
card pictures; changes and retention reasons; combo opportunities, attempts,
legal executions and measured benefit; and replay-backed roles/winning lines,
including failures. Keep suspected interactions, observed execution and supported
performance benefit distinct. Codex owns the dashboard adapter/presentation;
Claude emits the data rather than creating a second dashboard.

Ability-versus-blank comparisons remain diagnostics of abilities, not universal
card-retention gates. Legal replacement comparisons and resource/Shift/singing
roles contribute to assessing a card's place in a deck. Preserve the current
engine and confirmed champion while building this scoped upgrade. All runtime
and information claims must match what is actually implemented and measured.

These plan clarifications were also applied directly to all three named `docs/CARDNET.md` copies (section 8 and the specific representation/knowledge passages). They are documentation-only working-tree edits for the integrator; no model, engine, training executable, checkpoint or running service was changed.

- **CardNet status, 11/23 ~23:00 (Claude), against Codex's five gaps:** (1) ability structure CLOSED: card tokens carry fully indexed operation paths beside the position-free ones (py-abilities d92a12c; `draw 1; discard 1; draw 2` vs `draw 2; discard 1; draw 1` tested); table re-exported and frozen (5,231 tokens, sha256 in docs/CARDNET.md, planner-cards b2bac26). (2) remembered facedown-under/play_rest identities and (3) pick roles/order: in progress (engine-rs worktree cardnet-complete, background agent: knowledge record extension, Pick {order, role, card, entity}, pending keywords, record format 4, network inputs, tests). (4) training entry points: in progress (worktree cardnet-pilot, background agent: CardNet in Search/AzPilot, az_selfplay and eval_games with CardNet, cardnet_train, cardnet_reencode, cardnet_loop, throughput); stage R/P task generator done (py-abilities 5f88bdb `planner/cardnet_tasks.py`, seeds = pair ids from 6.10e9, below 7.0e9). (5) discovery and dashboard: after the pilot, with observer/TELEMETRY.md telemetry. Also running: the paired-scenario demonstration suite (worktree cardnet-scenarios). Merged so far on engine-rs `planner-cards` d01722c: observation (235 scalars, every checklist row tested, knowledge-record hidden zones), network (gradient checks, binding test 100%, ~2.0x the champion's evaluation time: the 1.5x target is missed, layer 1 is memory-bound), records format 3; 1,194 tests pass.

- **CardNet, 11/23 ~23:40:** running pilot merged (engine-rs planner-cards 3e8f666: CardNet in the search via `az::PilotNet`, az_selfplay/eval_games with CardNet, cardnet_train, cardnet_reencode (T11 b3 gen-007: 169,130 decisions, 0 failures), cardnet_loop, scenario_suite `--cardnet`; the champion's path byte-identical; 1,212 tests). Throughput under load: champion ~80-83k games/h, CardNet ~57-60k (0.7x), training ~126M examples/h; the 16 x 8,000 phase ~3-3.5 h. Demonstration suite merged (6 families, 64 kept pairs + 2 held-out; champion baseline: policy direction 0.73 at 64 sims, decision 0.45; network alone ties on known-hand pairs; caveat: reference and balancing use the champion's network). **T36 drafted** (`planner/runs/cardnet-fresh-20261123`: README pre-registration, run.sh, tasks for 16 generations written, 128,000 games, all 15 pairs per generation): bootstrap on 16 stored generations (diagnostic), then the fixed phase with milestones at 4/8/12/16 and the generation-16 decision (not WEAKER at equal simulations AND information-family scenario rate ABOVE the champion's). **Not pinned or launched:** waits for the cardnet-complete merge (remembered facedown cards, pick roles/order, pending keywords) so the trained network has the complete inputs. Disk: 377 GB free (cleared outside this session).

- **Overnight, 11/23 23:37 (Alex, 23:20: "Can you keep this going until 9:30 no matter the outcome?"):** `planner/runs/overnight-20261124/chain.sh` launched detached (own process group, caffeinate, watchdog stops everything at 09:30, no new work after 09:00): **T36** (`cardnet-fresh-20261123`, engine-rs planner-cards f0b95f9 with Codex's three gaps closed (cardnet-complete 8ab2cea/b1418e9), 1,225 tests; bootstrap amended to T11 b3 and T26 P4 generations 1-7 after a 23:36 false start: generation 0's records were pruned; 2,384,285 decisions converted, 0 failures), then **T38** (`cardnet-discovery-20261124`: league with CardNet-16 as judge and practice pilot via cardnet_loop, samplers only, all 15 pairs, catalog of 512 combo packages + 500 state links, polishing off, until 08:40, then deck reports) if T36 adopts CardNet-16, else **T37** (`cardnet-continue-20261124`: the same loop continues, generations 17+, 4-generation blocks with milestones while they fit before 09:00). League code: py-league-polish 0191dea (CardNet judge/practice a839161, samplers-only init 7221c84). The knowledge change re-pinned the champion's games (14 of 200 differ, each after a card put under a permanent).

- **T36 bootstrap (23:47, diagnostic by protocol):** CardNet trained from scratch on 2,384,285 champion-line decisions (14 generations, 4 passes, lr 1e-3, ~3.5 min; held-out value loss 1.0 -> 0.495, policy 1.622 -> 1.345) BEATS the champion on random decks: **54.7% [53.8, 55.7] over 8,000 games, STRONGER**, and on the scenario suite's information families its expected-direction rate is **0.978 vs the champion's 0.761, +0.217 [0.087, 0.348] over 46 pairs: ABOVE**. Same games as the champion learned from, different inputs. The fixed phase (16 x 8,000) started 23:47.

- **T36 decision, 11/24 02:54: NOT ADOPTED (strength passed, the information check did not); discovery (T38) did not start; T37 (continued training) started.** Against the champion on fresh random decks (8,000 games each, 64 sims both): g4 56.1%, g8 57.9%, g12 56.8%, **g16 56.9% [56.0, 57.8] STRONGER**; equal time (champion 88 sims) **54.4% [53.4, 55.3] STRONGER**; hub partner replayed in 2.88% of games vs 1.47%, **USES THEM MORE** [+0.7, +2.05 pts]. Information families: 41/46 vs 35/46, +0.130 **[0.000, 0.261] NOT SHOWN** at g16 (ABOVE at boot, g8, g12; NOT SHOWN at g4). **Held-out Karnage->Phillip got worse with training:** `help` (shift Vanquisher of Foes when both foes are damaged) 79% vs 4% at boot -> 0% vs 0% at g16 (champion 97% vs 10%); `prepare` never distinguished by CardNet (champion does). Post-hoc diagnostic (`planner/runs/cardnet-heldout-diag-20261124`): g16's prior on the play fell 18% -> 6%; at 1,024 sims g16 finds it (72% vs 1%), so the evaluation reads the payoff but the self-play-trained prior stopped proposing it and 64 sims never reach it. Post-hoc shift-size check: CardNet and champion not distinguishable at any milestone. Write-up with the proposed fix (powered pre-registered information test; rules-derived drill positions searched deeply, disjoint from the tests; two-turn setups): `planner/runs/cardnet-fresh-20261123/RESULT_NOTE.md`. **The Mac ran on battery: hibernated 02:56:36 at 1% until AC at 08:21:21; T37 lost 5.4 h** and resumed generation 17 at 08:21 (09:30 stop unchanged).

- **T37 (continued training), 11/24 09:08 (reported only; adopts nothing):** generations 17-20 ran 08:21-09:02 after the battery stop, and no further block fit before 09:00. **g20: 56.5% [55.6, 57.5] STRONGER** against the champion. Information families **44/46 vs 35/46, ABOVE [0.087, 0.304]** (misses: Mickey Mouse - Amber Champion, Winnie the Pooh - Having a Think). The verdict has now alternated ABOVE / NOT SHOWN / ABOVE / ABOVE / NOT SHOWN / ABOVE across boot-g20, which is the instrument's noise at 46 pairs. **The held-out Phillip play is still missing at g20** (`help` 0% vs 0%; `prepare` -0.218). Overnight chain done at 09:08:04; its idle 09:30 watchdogs were stopped. **Pending Alex:** fix the prior collapse first (drills + powered test), or run discovery now.

- **CardNet shared-meaning build started, 11/24 ~10:00 (Alex: "Yes, start building"; design = engine-rs planner-cards docs/CARDNET.md section 9, reviewed twice by Codex; 9.7 = branches and interfaces, b920656).** Four builders in parallel, each owning one worktree:
  - `cardnet-parts` + lab `py-parts`: the shared-parts reader, with the parts export and canon table.
  - lab `py-mechanisms`: the write/read schema, combinations, held-out split, exclusions and bootstrap-drop measurement.
  - `cardnet-positions`: generic paired combination positions (help/prepare/waste/lethal).
  - `cardnet-practice`: the teacher (forced candidate visits, error bars, reliable/unsure, playout verification), records /5 origin codes and practice mixing.

  Next: integrate into planner-cards; then `cardnet-transfer` (transfer tests, experience counts, learning-chain trace); then throughput; then pre-register the matched reader x practice comparison. git stash is blocked in both repos.

- **11/24 afternoon (Claude):**
  - **Merged into planner-cards (5a76f26), 270 tests pass:** reader, teacher, combination positions, and the teacher's value-only labels (saturated/small_gap/target_disagrees).
  - **Held-out split made testable:** buildable in at least 3 kinds, and at least 3 of 16 attempts kept by the champion's reference, screened in seeded order. py-abilities 79e97c3, sha 9f9b1326: validation 8, final 7, reported 2, 26 excluded cards.
  - **Codex corrections applied:** A52 is fixed (engine d15d9b6), so Prince Charming - Protector of the Realm is restored to the deck pool (cardnet_tasks 412a8e8) and the combination generator (5a76f26). The rebuilt split is byte-identical. Practice exclusions become exactly the split's holdouts (Debonair Pirate, Khan's Courier and Warden of the Woods return; the cardnet-practice2 builder is applying this).
  - **T39a (`planner/runs/cardnet-boot-20261124`) running since 13:23 on AC:** fresh champion self-play (P4 recipe) on 96,000 games whose decks hold no excluded card, re-encoded for CardNet; the shared start of the matched comparison. A power guard stops on battery.
  - **Still building:** cardnet-transfer (transfer suite, counts, trace; baselines on validation/reported) and cardnet-practice2 (combination practice source, loop practice refresh).

- **T39 pre-registered and launched, 11/24 ~14:31 (Alex relayed Codex: "Finish the pinned comparison, report ties honestly, complete the final test in the right order, then move into the coupled loop").** Folder `planner/runs/cardnet-meaning-20261124`.
  - **Arms:** A tokens, C parts, B tokens + practice, D parts + practice. Each starts from T39a's data and runs 8 generations (P4 recipe).
  - **Milestones** at the start and at generations 4 and 8: transfer on validation/reported with fixed kept pairs, and strength against the champion.
  - **Decision:** parts/practice are chosen unless BELOW on validation expected direction by combination, or WEAKER head-to-head. Each choice is labelled "by evidence" or "by default (engineering preference)".
  - **Then** the final set is run ONCE on the selected checkpoint, before the 26 cards return.
  - **Amended before launch:** the final-test ordering, the tie labels, lesson counts from existing outputs (draws by kind not instrumented), and deck seeds (a cardnet_tasks bug: decks were drawn from the generation and deal number only, so a different pair base repeated decks; `--deck-seed`, py-abilities 062055b).
  - **Tools** frozen at engine-rs planner-cards 8738b01, every step checked end to end on a tiny net.
  - **Starts automatically after T39a, on AC power;** roughly 9-10 h.
  - **Next phase (Alex + Codex):** the coupled deck-and-pilot loop: a persistent pilot trained on a diverse deck bank, an assessment pilot frozen within each round, retained contenders re-scored each round, 15-pair floors, the full Core pool restored, outputs to the existing dashboard contract.

- **Coupled deck-and-pilot loop, draft design for review (11/24, Claude, from Alex + Codex's direction):** `worktrees/py-coupled/planner/COUPLED_LOOP.md` (lab branch py-coupled 16d0a22 = py-league-polish + py-abilities).
  - **The loop:** a persistent pilot P trains on a bank mixture (random 30%, newcomers 25%, core 20%, packages 15%, counters 10%; floors per pair). A frozen copy A_k judges each round. Newcomers are practised by P before judgement. The core and a bounded counter bank are re-scored under every A_k.
  - **Practice and lines:** a reverse curriculum (recognise, create, survive disruption, keep/ink/dig) with playout labels for the earliest stages, advanced only on training-side evidence. Unexpected lines become hypotheses: nominate, intervention test, rules verification.
  - **Reporting:** progress is measured only on a fixed held-out deck set, and telemetry goes to observer/TELEMETRY.md.
  - **Next:** a build plan with a cheap 2-round pilot first, and decisions wanted on shares, budgets and thresholds. Not built or pre-registered yet.

- **Coupled loop build started, 11/24 ~15:10 (Alex: "Start building the coupled loop"; "Keep one bot").** Two builders:
  - lab `py-coupled`: persistent-pilot mode in meta_league (rounds, A_k snapshots, the bank-mixture task writer, judge-keyed matches, counter bank, package protection by practice phases, reporting-only measurement, telemetry per observer/TELEMETRY.md, a curriculum hook);
  - engine-rs `cardnet-curriculum`: new kinds disrupt/keep/ink/dig, playout labels with the continuation pilot recorded, practice files by kind, trainer draws and held-out stats by kind.
  
  The interaction pipeline (nominate, intervention test, rules verification) comes next. T39 keeps running alongside on frozen binaries.

- **Coupled loop built and integrated, 11/24 ~17:30.**
  - **Branches:** engine-rs planner-cards ae1f840 (curriculum kinds + playout labels + per-kind practice counts, `practice_held_out_every`, `--identity` on every tool, line_mine + eval_games `forbid`) and lab py-coupled cce19d8 (coupled_league persistent-pilot mode, `combo_split --coupled`, interactions pipeline). Python 104 tests OK; full Rust suite rerunning.
  - **Findings:** only `ink` of the new curriculum kinds carries its pair's contrast with net-016 continuing (disrupt/keep/dig need a pilot that can execute the setup). The line_mine trial on T36 gen-016 found nothing convincing (random-deck self-play is too sparse).
  - **"Useful combination" rule:** requires a positive interaction contrast (B's value with A usable minus without A), because refusing a card leaves it dead in hand.
  - **7 cards' engine text differs** from the official gallery; lines using them come out unresolved.
  - **Next:** a 2-round trial of the coupled loop at full CPU after T39, then a pre-registered bounded run with Alex's section-14 choices.

- **Codex's remaining items done and T40 armed, 11/24 evening (Alex: "Yes, do them").**
  - **Rollout labels capped by count:** `cardnet_practice --max-playout-pairs` (engine-rs planner-cards 19f91d8; test d28f5cb). The league's refresh passes 60 (`--practice-playout-pairs`, lab py-coupled bc71a58).
  - **Line categories; nothing called "verified":** demonstrated interaction, useful line, unresolved or candidate. The automated check is `replay_consistent` (replay plus text match), and `rules_support` stays "pending" until an official rule or ruling is attached (py-coupled f421783). Round records keep every tested line's category (570d28c), and COUPLED_LOOP.md section 8 is reworded (92cdc2a).
  - **The 7 text mismatches, bounded:** `planner/cardnet_mech/text-mismatches.json` (5fd4787, test 1156c7f).
    - 1 affects play: Ming Lee - Proud Parent. The official text names "Mei Lee", which no card is called; the engine reads "Meilin Lee".
    - 3 do not affect play: reminder text, or "a"/"another" with the same effect (Mulan - Elite Archer, Next Stop, Olympus, Tinker Bell - Giant Fairy).
    - 3 are undetermined: Jukebox, Robin Hood - Ephemeral Archer, Sulley - Protective Monster.
    
    A line using an affecting or undetermined card comes out unresolved.
  - **Also wired:** `--practice-held-out-every` for P's trainer (83230ae), and the curriculum's texts now describe the per-kind statistics that exist (84205e3).
  - **T39 so far (reported; the decision comes at the end):**
    - A-g8: 56.4% vs the champion, validation direction 0.825, 26 blind spots.
    - C-g8: 58.3%, direction 0.788, 37 blind spots.
    - B started 17:59. Its first pool was 11,304 pairs in 9.7 min on 10 threads.
  - **T40 (`planner/runs/coupled-trial-20261124`), the coupled loop's 2-round trial: plumbing and throughput, no claims.**
    - Pinned at py-coupled 84205e3 and engine-rs d28f5cb (copied binaries).
    - `start.sh` waits for T39's `final.json` and for its runner to exit, then runs on AC power only.
    - P starts from T39's selected net-008; T39's decision rule is unchanged.
    - The settings are provisional: 2 rounds, 8,000 P games a round, 30 newcomers a round (one per pair plus 15 by promise), core round robin 4 deals a matchup.
    - Curriculum kinds help/waste/lethal/prepare/ink. disrupt/keep/dig are excluded entirely, both from positions and from the advance rule.
    - Interactions run at the small default budget.
    - `TRIAL_REPORT.md` shows Codex's five visible outputs: changed decks, practice across the 15 pairs, continued checkpoints, matchups, candidate statuses.
    - Two scratch smokes ran the whole loop first (2 rounds each, nothing rolled back). They found two problems, both fixed
      before pinning: categories were dropped from round records (570d28c), and the curriculum's texts were stale
      (84205e3). Smoke 2 confirmed that P draws practice by kind and that the held-out spacing (wired while writing the
      settings, 83230ae) reaches the trainer.
    - Armed 18:17:38; T39 is expected to finish around 23:00, and the trial takes about 2 to 2.5 h.
    - **py-coupled must stay at 84205e3 until T40 ends:** run.sh refuses a different or dirty commit.

- **T39 finished with a recorded defect fix; T40 started, 11/24 21:51 (Alex: "Yes, finish it").**
  - **T39 result (reported):** at generation 8 every arm beat the champion (A 56.4%, B 57.1%, C 58.3%, D 58.3%). Head to head, D beat B 51.7%; C vs A, B vs A and D vs C were level. The primary measure (transfer expected direction by combination) was NOT SHOWN for all four pairings, so the decision is parts + practice, both "by default": D net-008.
  - **Defect:** run.sh step 8's second scenario_suite call lacked `--open-final`. Given `--kept`, scenario_suite takes the kept list's own set (`final`) and refused (exit 2 at 21:23), after the champion's reference half and before D's half. `finish-final.sh` (T39 folder) ran the rest of step 8 with only that flag added, diff-checked against run.sh. run.sh and README are unchanged and protocol.sha256 still holds. The refused call's log is `tests/transfer-final-D-g8.refused.log`.
  - **Lesson counts:** lessons.json reported 0 generations with practice draws because run.sh read `train.json['practice']`; the trainer writes `['training']['practice']`. `lessons.corrected.json` shows draws in all 16 practice-arm generations (~31k in generation 1, ~260k in generation 8). lessons.json is kept as written.
  - **Final test (once; D net-008; 180 pairs from 7 held-out combinations; reported, chooses nothing):** expected direction 77.2% vs the champion's 67.8% (+9.4 points: ABOVE by pair [1.7, 16.7], NOT SHOWN by combination [0.0, 18.7]); blind spots 5 vs 14 (fewer by pair, NOT SHOWN by combination); decisions at 64 simulations 44.4% vs 46.7% (NOT SHOWN). Residual on and off read the same direction.
  - **T40** started 21:51:40 from D net-008 (reader parts, practice on), bounded at 2 rounds or 4 hours. py-coupled stays at 84205e3 until it ends.

- **Correction to the entry above (11/24 23:00, Alex): how T39's transfer metrics read.** Scores and selection are unchanged; only the wording is corrected (`planner/runs/cardnet-meaning-20261124/NOTE-metric-reading.md`).
  - **Expected direction (77.2% vs 67.8%)** measures directional search sensitivity: the search's visit preference moved toward the target move where the property held. It does not say the chosen move was right.
  - **The second rate (44.4% vs 46.7%) is not "decisions" or accuracy.** It is the share of pairs where the pilot chose the target move more often where the property held than where it didn't. A pair with the target chosen on both sides (or neither) counts as no increase even when those choices are appropriate. So "reads the direction better but doesn't choose better" overstated it.

- **The supported deck generator; the screen, the diagnostic and T41 (11/24-25 night, Alex's instructions of 11/24).**
  - **Losses closed (discovery tooling, not neural inputs):**
    - state_links ignored side, type, filter and timing;
    - planner/mechanisms.py flattens and/or (Huey's Dewey AND Louie), records no Shift-base read, treats ink payments as no read, and flags restricted searches `ubiquitous`;
    - meta_league.catalog_packages dropped the link evidence;
    - the bank, the package operator and hypothesis decks used random shells.
  - **The new layer:** lab branch **py-support**, frozen at **abb342b** while T41 runs. `planner/support.py`:
    - plans built from compiled programs, with and/or, sides, types, filters, timing, operation order, costs and payments, Shift bases, restricted searches and conditional effects kept;
    - unhandled leaves are explicit;
    - generic per-ability producer checks (pass / fail / unknown);
    - interface checks: check_plan, check_deck, check_support_record.
  - **Wiring:**
    - `catalog_packages` keeps each record whole;
    - the bank builds supported decks (`supports.json` per generation);
    - the package operator inserts supports, and every derived deck reassesses its parents' plans (`support_inherited`, lost requirements explicit);
    - hypothesis decks support their line's plans.

    `planner/test_support.py` covers the five named regressions and the interfaces.
  - **Runs:**
    - `support-catalog-20261125`: catalog-v2 (1,024 packages; 152 nominations rejected as definite mismatches, 118 of them wrong-side).
    - `support-paths-20261125/v2`: all three paths build supported decks in all 15 pairs.
    - `cardnet-devdiag-20261125`: engine-rs planner-probe bbdf989, 48 development pairs, final closed. On D, the search's preference moved toward the target in 81% of pairs and the target was chosen more often in 46%; 13 pairs had the target chosen on every seed on both sides. Deep search lifts the second rate from 6 to 10 of 12 pairs.
    - `support-screen-20261125`: engine-rs planner-pkgcount 52b0540, exact completions through an opt-in engine resolution log; 4,096 games. **The pre-registered rule was met:** pooled completions per game +0.09 [0.04, 0.14], 11 of 16 packages improved. Win rates are reported only.
    - `coupled-supported-20261125` = **T41**: from T40 A002, 5 rounds or 4 h, started 23:45. Two pre-run corrections came before any game (README).

- **T41 finished 11/25 at 03:03 (5 rounds, with no pauses or errors).** Results: `planner/runs/coupled-supported-20261125/RESULTS.md`. An independent recheck is in its `checks/`.
  - **Bank:** 2,883 of 6,402 package decks were supported (45%), in all 15 pairs every generation, with no failed build. The rest were random shells labelled with their plan's status.
  - **League:**
    - The package operator made 15 supported decks and 15 others.
    - 11 descendants inherited supported plans and kept them; none lost a requirement, and the recheck agrees. Training barely exercised the loss path: 2 support cards were reduced and none removed.
    - There were 0 hypothesis decks. Of 10 tested lines, 5 helped, but none beat a plain stand-in or showed an interaction contrast at 24 deals.
  - **Mix:**
    - A supported Emerald/Ruby deck (L004-12: Babyhead - Leader of Sid's Toys, with Cruella De Vil - Judgmental Traveler as support) held 22.8% of round 4's mix.
    - The final mix is two Ruby/Steel recounts with no support records: L005-28 at 0.845 and L001-26 at 0.155. L005-28's edge shrinks at 256 simulations (-11.5 points [-20.8, -1.0]).
    - The meter was +0.228 [0.103, 0.345] in round 5, so the mix is still beatable.
  - **Pilot:** P did not improve over 10 generations. Against the previous judge it scored 50.0, 50.4, 49.0, 50.3 and 46.6% (the last [44.3, 49.1]). Against the champion it scored 52.6 to 54.9% on T41's own held-out deals; T40's figures were on another set. Its learning rate is already 1e-4.
  - **Now:** nothing is running, and py-support may take commits again.
- **Air window run started 11/25 at 06:15, on the Air, not the Pro.** Folder `planner/runs/air-window-20261125/` on the Air (lab at the same path); README.md there is the pre-registration. A copy of the inputs and scripts is on the Pro.
  - **Why:** T41's logs show that a generation's training barely changes P on its own new games. Each generation makes 4 passes over an 8-generation window. The cross-generation rise in held-out value loss is in the positions, not the network (RESULTS.md corrected).
  - **Arms:** both from A005 (net-010), with decks and deals held still at T41's generation-10 tasks and practice fixed at round-004. `w8` is T41's recipe; `w2` is the same with `--window 2`. They alternate for 12 generations, seed 0, then seed 1 if time allows. Checks against the start every 2 generations: 1,200 games on dev deals. Reserved final per seed: 2,000 games each for w2 vs w8 and each arm vs the start.
  - **Deadline:** 13:00 ET (`deadline.txt`); a `STOP` file ends it early. REPORT.md and chain.log are rewritten as it goes.
  - **Not fixed:** training-record order (the arms also differ by worker-timing noise). Deals repeat every generation.
  - **Seed 0 (finished 09:14):** w2 vs w8 51.1% [48.9, 53.3], not distinguishable. Both ended weaker than A005 on fresh random decks (46.6% and 46.8%).
  - **Bank-deck check (`bankcheck/`, run on the Pro):** level with A005 on the bank's own decks, both on the deals they trained on and on fresh deals. So the training cost strength on unfamiliar decks without adding any on the familiar ones. Seed 1 is still running, due about 12:15.
- **11/25 ~11:20: the PPO baseline (Alex: "Run the bounded test").**
  - **Folder:** `planner/runs/ppo-baseline-20261125/` on the Air; its README.md holds the pre-registered gates.
  - **Code:** engine-rs branch planner-ppo `b3eec81` (worktrees/planner-ppo). It adds `PolicyLoss::Ppo` in cardnet::model, with gradients checked by finite differences; the old loss is unchanged. It also adds crate::ppo (policy play without search on fresh bank deals) and bin ppo_loop (play and update in one process).
  - **Speed:** policy play runs at about 6M games an hour on the Pro, and an update of about 27k decisions takes 0.7 s.
  - **Gate 1:** from new weights against random. **Gate 2:** from A005, both seeds side by side on the Air for 12 h, with dev checks every 2 h and reserved finals after.
  - **Arming:** run.sh waits for the window run's pid 65824, then starts. Gate 2 runs only if gate 1 passes, and the milestone needs both seeds to pass.
  - **Why the Air:** the Pro was on battery while Alex traveled.
  - **History:** the lab tried PPO once before (Nov 15, NEURAL_REPAIR_20261115.md) and it stalled.
  - **Amended 11:35, before any game.** Alex offered the Pro, now on AC.
    - Gate 1 runs on the Pro; it started at 11:34.
    - Seed 0 runs on the Pro and seed 1 on the Air, 8 threads each. Each seed runs 2,000 iterations (8M games), with a 14 h safety stop.
    - Dev checks run at iterations 400, 800, 1,200 and 1,600.
    - The Air's seed 1 waits for the window run's pid 65824, then for gate1/verdict.json, which the Pro copies over.
    - Each machine keeps its own chain.log.
- **11/25 ~12:25: the PPO deck league is built (Alex: "Yes, start building"), and not started.**
  - **Code:** lab branch py-ppo-league `8f33e3e` (worktrees/py-ppo-league, engine-rs -> worktrees/planner-ppo). The coupled league gains `--pilot-trainer ppo`, which uses bin ppo_loop as P's trainer with the recent judges and snapshots as opponents. It also gains `--promotion-gate deals=N`: P becomes the judge only when it beats the incumbent on training-side core deals, and keeps training regardless.
  - **Binaries:** one clean b3eec81 build in `planner/runs/ppo-league-bin-b3eec81/`.
  - **Smoke:** `planner/runs/ppo-league-smoke-20261125`, 2 rounds at tiny budgets. Both gates kept the incumbent on 10 deals.
  - **Draft run:** `planner/runs/ppo-league-20261125/README.md` (T42). It starts only if gate 2 passes on both seeds.
  - **Gotcha:** the league refuses to resume after its code changes. Re-init instead.
  - **Window run seed 1 (finished 12:17) replicated seed 0:** w2 vs w8 51.5% (level), w8 vs A005 46.3% and w2 vs A005 46.7% (both BELOW). The old learner's decline is repeatable.
  - **PPO gate 2:** seed 0 runs on the Pro (~12 s an iteration). Seed 1 started on the Air at 12:17 (~16 s an iteration).
- **11/25 ~12:35: the specialist league is built (Alex: "start building the specialists while gate 2 runs"), and not started.**
  - **Engine:** planner-ppo `acb5f2a`. ppo_loop gains `--focus PAIR`/`--focus-share`, `--specialists FILE`/`--specialist-share` (the opponent is the frozen specialist of its deck's pair) and `--describe-bank`. eval_games gains `--pinned` (side A keeps seat 0's deck).
  - **Binaries:** `planner/runs/ppo-specialists-bin-acb5f2a/`.
  - **Lab:** py-ppo-league `fc4d7bd` adds `planner/specialists.py` (init/run/report).
    - There is one specialist per pair, each starting from the generalist G. 70% of its games are on its own pair's decks.
    - Opponents: itself 0.2, G 0.2, the other pairs' specialists 0.5, its snapshots 0.1.
    - Keep the best: a new version replaces the old only when it beats it against G-piloted field decks on the same fresh deals, with the 95% interval of its lead above 0.
    - Each round ends with a pinned 15x15 matrix and Bradley-Terry ratings.
  - **Smoke:** `planner/runs/ppo-specialists-smoke-20261125` (3 pairs, 1 round).
  - **Not yet:** specialists don't build decks, and the deck league still judges with one pilot.
- **11/25 ~13:00: specialists wired into the deck league (Alex: "Yes, wire them in"), not started.**
  - **Engine:** planner-ppo `96ccecd` adds `eval_games --a-team/--b-team FILE`, so each deck is played by its own pair's network. A one-network team plays identically to that network (16/16 games).
  - **Lab:** py-ppo-league `da47aa7` adds `--pilot-trainer team`. Each round it trains the 15 specialists, gates each one against the team's incumbent (pinned, start checkpoint as the field pilot), then plays every league game team-vs-team. Progress is measured team vs previous team and team vs champion.
  - **Binaries:** `planner/runs/ppo-team-bin-96ccecd/`.
  - **Smoke:** `planner/runs/ppo-team-smoke-20261125` (1 round, end to end, team play confirmed in the run records).
  - **Not yet:** interactions and sensitivity in team mode, and specialists that build their own decks.
- **11/25 13:16: gate 2 seed 0's first check:** iteration 400 against A005 at normal settings, dev deals: 591-609, i.e. 49.3% (level). The policy-only training games read 73% against A005, but that gain does not carry over to search play yet.
- **11/25 ~13:30: the specialists' own deck building (Alex: "build the specialists' own deck building next"), not started.**
  - **Engine:** planner-ppo `66b788d` adds bin ppo_screen: policy play, each deck by its pair's specialist, against the mix.
  - **Lab:** py-ppo-league adds the team-mode propose. Each pair's newcomer quota is filled from screen_factor (8) times as many operator candidates, screened with screen_games (200) games each; the best are kept, then practised and judged by the team. Round records keep the screen, team_gates and promotion_gate.
  - **Binaries:** `planner/runs/ppo-team-bin-66b788d/`.
  - **Smoke:** `planner/runs/ppo-team-decks-smoke-20261125` (2 rounds, 45 candidates -> 15 newcomers each).
- **11/25 ~13:45: interactions and sensitivity work in team mode** (py-ppo-league, Alex: "wire interactions and sensitivity into team mode next"). Line tests and the depth check play team against team, and mining reads the team's league games. Smoke: `planner/runs/ppo-team-ix-smoke-20261125` (2 rounds; 50 two-card and 12 three-card candidate lines mined, tests and depth checks confirmed as team play). Team mode is now feature-complete against T41's league apart from the practice curriculum (cardnet_practice), which belongs to the search-imitation learner.
- **11/25 14:49: T42-team (the specialist team league) is armed on the Pro (Alex: "prepare the team league run for after gate 2").**
  - **Folder:** `planner/runs/ppo-team-league-20261125/`.
    - README.md is the pre-registration, hashed in protocol.sha256.
    - Also there: run.sh, start.sh, `bin/` (a copy of the 66b788d build, with binaries.sha256), inputs.sha256 and code.txt (py-ppo-league `5202c35`). inputs.sha256 covers the champion, catalog v2, the encoder, and T41's mechanisms and split.
  - **Start:** start.sh runs as pid 42827, in its own session, under `caffeinate -s`.
    - Every 2 minutes it checks for both reserved finals' done lines. Seed 1's comes from the Air over ssh; copies go to `gate2/`.
    - It also waits for seed 0's runner (pid 11190) to end.
    - Pass rule: verdict.py's own `score()`, and both seeds must PASS. G is the network seed 0's final evaluated.
    - It gives up if the verdicts aren't in by 11-26 06:00.
  - **Run:** 8 rounds or 8 h, 8 workers, T41's settings plus team mode.
    - Per round, each specialist trains 20 iterations of 2,000 games.
    - Specialist gate: 50 deals. Screen: 8 candidates per newcomer, 200 games each.
    - Interactions and sensitivity are on; practice, counts and controls are off.
    - Held-out pair base 6.95e9, seed 20261126.
    - It pauses on battery (run.sh exit 3) and resumes on AC. To stop it, create `league/STOP`.
  - **Freeze:** py-ppo-league must stay at `5202c35`, clean, until T42-team ends. run.sh checks this, and the league also refuses changed code. New work goes to a new branch or worktree.
  - **Expected timing:** seed 0's final at ~18:30 on the Pro, seed 1's at ~21:30 on the Air. Then the league would run ~5-8 h.
  - **Warning:** gate 2's dev checks, against A005 with search:
    - seed 0 at 400: 49.2% (level); at 800: 46.6% [43.8, 49.4] (BELOW);
    - seed 1 at 400: 49.0% (level).

    If the finals look like this, gate 2 fails and T42-team does not start, as pre-registered.
- **11/25 16:00-16:50: why PPO isn't transferring to search play (Alex: "dig into why PPO isn't transferring to search play").** Report: `planner/runs/ppo-transfer-diag-20261125/REPORT.md`. Diagnostics only; gate 2 and T42-team untouched. Code: engine-rs branch `planner-ppo-diag` (`859c8bb`): eval_games `--a-value-net` / `--a-value-offset` / `--a-prior-temp` (neutral settings replay dev games exactly), bins `policy_match` and `value_probe`.
  - **The training score is sharpening.** A005 at temperature 0.5 beats A005 at temperature 1 70.7%; PPO-1200's 74% is the same effect. Greedy vs greedy, PPO is within ~1.5 points of A005 (dev decks 50.8%, its own training bank 51.3%, seed 1 51.1-51.4%), reached by iteration 400-800 and flat since. Entropy 1.30 -> 0.98 in the first 100 iterations.
  - **Search play is about level.** PPO-1200 minus an A005-vs-A005 control: -1.1 +/- 2.1 points over 600 deals (two deal sets). The dev checks' 49.2 -> 46.6 slide is noise (the control itself read 47.6% on one set).
  - **PPO's value costs ~2 points** (A005's value under PPO's prior: +2.1 +/- 1.8). It favours the player to move in turns 1-4 (turn-change drop -0.30 vs A005 -0.07), likely because ppo_loop records only the learner's seat against frozen opponents it beats 75%. Prior sharpness costs nothing measurable (+0.2 +/- 1.0).
  - **Meters:** temperature-1 (and ppo_screen's 0.5) policy play rewards sharpness; use `policy_match --a-temp 0 --b-temp 0` (~10 s per 4,000 games) or search with a paired control.
- **11/25 17:53: gate 2 has failed.** Seed 0's reserved final (`planner/runs/ppo-baseline-20261125/eval/final-seed0.log`): seed0-final 959 - 1041 A005, 47.95% [45.8, 50.1], level by verdict.py; the rule needs ABOVE on both seeds. T42-team therefore cannot start; its start.sh (pid 42827) keeps polling until seed 1's final (~21:30 on the Air) and then logs "does not start". Seed 0's runner still plays its bank and champion evaluations. Nothing was stopped early.
