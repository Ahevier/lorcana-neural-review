# Rust engine checkpoint, 2026-11-17

> This describes checkpoint 1 (build `9dcbeed`, docs commit `d51421e`); checkpoint 2 (`a213a83`) is `CHECKPOINT-2026-11-18.md`, with `TESTED-2026-11-18.md`, `KNOWN-ISSUES-2026-11-18.md` and `SCENARIO-CHECK-2026-11-18.md`.

## Status: merged and tested, not yet rules-exact

This build does **not** yet match Lorcana's rules exactly. That means it is not complete for training an engine on it.
- **Rust against Python:** the Rust engine still disagrees with the Python engine in 802 of 11,428 recorded games, spread over the mechanisms listed under "Remaining known issues". Separately, it breaks 14 rules that Python follows (see the rules check).
- **Errors the two engines share:** B1–B3 below. Their fix is ready but not in this commit.
- **Matching Python is not matching the rules:** no card-by-card check of every Core card against its printed text and the official rules has been done. The rules check covered the 39 disagreements that had been recorded. Errors the two engines share could therefore still exist beyond B1–B3.

This report covers one merged, tested build of the Rust rules engine. It is the build Alex asked for before the next round of fixes.

- Bot comparisons and v4 judging stayed paused throughout. Nothing in this checkpoint touches strategy, the bots, search, evaluation or training.
- Rule followed throughout: the official rules (`references/rules-2026-10.txt`) and the printed card text govern. The Python engine is a guide. Where it breaks the rules, the rules decide.

## Where the build is

| What | Where |
|---|---|
| Repository | `engine-rs/` (git, branch `main`) |
| Commit | `9dcbeed97218af01bf09b83ae5ceec6fd484f5ae` |
| Comparison program | `engine-rs/target/release/lockstep` |
| Protocol adapter (position loader) | `engine-rs/target/release/lorcana-guest` |

The Python side lives in `planner/`, which is not under git, so the exact files used are pinned by their sha256:

| File | sha256 |
|---|---|
| `planner/lockstep.py` (the comparison harness) | `1d9f5e23bdc52d6318097992368be098daae01940d68595d0d343a810975b7f7` |
| `planner/trace_corpus.py` (corpus generator) | `90aded798627c4709fb589881d3bfa15aafef6cd6e529c165ecf8ff55eac0185` |
| `planner/loader_check.py` (new: position-loader check) | `e623f91d3c318ad615f9f5d63fc56dfacb41aa03e2f15f497cc0bc35f2281ab6` |
| `planner/lockstep_coverage.py` (new: what was tested) | `857012c021b40eed5ec398794178d590ebc20374cad80cc77c5deefddc9fc0a5` |
| `planner/guest_match.py` (referee; additive protocol fields) | `b4106457277003f6b6a822fce39d7309d3329aa71f0bd5b618a6a26de626ba79` |

Every result below is in the project (`planner/runs/…`, `engine-rs/docs/…`). None of them depends on the scratchpad.

## Commits in this checkpoint

| Commit | What | Corpus result (11,428 games: identical to the end / diverged) |
|---|---|---|
| `39c735c` | Base: parity rounds 1 and 2 merged | 10,510 / 918 |
| `f1219be` | `tools/compare_lockstep.py`: compare two lockstep runs game by game | (tools only) |
| `a3d465f` | Tests audit: parked reviewer checks moved into the suite, two vacuous tests fixed; sung songs now use up "next action" discounts (rules 1.5.5.1, 4.3.6) | 10,510 / 918; 0 WORSE |
| `418f10f` | Port of round 2's costs fix: Merlin's Wand's reveal-two-same-name cost and its name-bound discount, Raksha - Fearless Mother's once-per-turn move discount; song outcome checks start from every singer | 10,563 / 865; 0 WORSE, 120 better |
| `15e564e` | Position loader keeps the turn state the comparisons need: used abilities, this turn's history, timed effects | 10,563 / 865; 0 WORSE (loader check: 439 → 4 differences) |
| `9dcbeed` | Port of round 2's zone-moves fix: an action resolves before the abilities its play triggered (rules 5.4.1.2, 5.4.5), DunBroch Family Tapestry, One and Only and Sabotage same-name banishes, What Else Can I Do?; Wreck-It Ralph - Raging Wrecker's last-known strength | 10,626 / 802; 0 WORSE, 71 better |

From the base to `9dcbeed`: **0 WORSE, 191 better, 11,237 unchanged**.

## Exact commands and results

All commands are run from `/Users/alexhevier/Downloads/brain/lorcana-lab`. `cargo` is `~/.cargo/bin/cargo`: Rust 1.83.0, pinned by `engine-rs/rust-toolchain.toml`, with dependencies vendored for offline builds.

### Build

```
cd engine-rs && ~/.cargo/bin/cargo build --release --offline
```
`Finished release profile [optimized]`. Two warnings, both present since before this checkpoint: the fields `ply` and `aura_n` in `lab_exec.rs` are never read.

### Rust tests (the normal suite; nothing is ignored or parked outside it)

```
cd engine-rs && ~/.cargo/bin/cargo test --release --offline
```

| Test binary | Passed |
|---|---|
| crates/engine `tests/lockstep_fixes.rs` | 138 |
| crates/engine `tests/review_probes.rs` (new: the round-1 reviewers' checks) | 21 |
| crates/engine `tests/rules.rs` | 21 |
| crates/engine `tests/restrictions.rs` | 9 |
| crates/engine `tests/lab_programs.rs` | 8 |
| crates/engine `tests/parity.rs` | 8 |
| crates/engine `tests/activations.rs` | 6 |
| crates/engine `tests/review_fixes.rs` | 4 |
| crates/engine `tests/coverage.rs`, `tests/fuzz.rs`, unit tests | 3 |
| crates/guest `tests/loader.rs` (new: position loader) | 10 |
| crates/guest `tests/replay.rs`, `tests/standalone.rs` | 4 |
| **Total** | **232 passed, 0 failed, 0 ignored** |

The base had 191 tests.
- The audit brought 21 parked reviewer checks into the suite and fixed two tests that had passed without checking anything.
- 16 reviewer probes stay out: 14 only print and assert nothing, 1 measures the search budget, and 1 needs an unimplemented feature (`cannot_gain`). The reasons are listed in `TESTED-2026-11-17.md`.

### Python tests for the referee's protocol changes

```
python3 -m unittest planner.test_guest_match
```
`Ran 11 tests … OK`.

### Lockstep comparison on the 11,428-game corpus

The corpus is 10,000 games recorded to cover the whole card pool (`planner/runs/corpus-1`), plus the 1,428 recorded guest-match games.

```
python3 -B -m planner.lockstep --runs planner/runs/corpus-1 planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge --outcomes 2 --bin engine-rs/target/release/lockstep --workers 6 --out planner/runs/lockstep-9dcbeed
python3 engine-rs/tools/compare_lockstep.py planner/runs/lockstep-39c735c planner/runs/lockstep-9dcbeed
```

| Measure | Base `39c735c` | Final `9dcbeed` |
|---|---|---|
| Games identical to the Python engine from start to end | 10,510 | **10,626** (93.0%) |
| Games that diverge at some point | 918 | 802 |
| Segments matched before each game's first divergence (of 755,849) | 733,066 | 736,631 (97.5%) |
| Sampled outcome-set checks compared | 21,663 | 21,835 |
| … where Rust reaches a position Python cannot | 189 | 184 |
| … where Python reaches a position Rust cannot | 111 | 48 |

Compare line: `0 WORSE, 191 better, 11237 unchanged`.

How to read these numbers:
- A segment is one free move plus every choice and triggered ability after it.
- The Rust engine must reach exactly Python's position after each segment, and must offer exactly the same moves at every free move.
- An outcome-set check compares every position reachable from a segment's start.

### Fresh corpus: 10,000 games with new seeds

The fresh corpus is `planner/runs/corpus-2`, generated tonight. No fix in any round was made on these games.

```
python3 -B -m planner.lockstep --runs planner/runs/corpus-2 --outcomes 2 --bin engine-rs/target/release/lockstep --workers 4 --out planner/runs/lockstep-9dcbeed-corpus2
python3 engine-rs/tools/compare_lockstep.py planner/runs/lockstep-39c735c-corpus2 planner/runs/lockstep-9dcbeed-corpus2
```

The base was replayed the same way into `planner/runs/lockstep-39c735c-corpus2`.

| Measure | Base `39c735c` | Final `9dcbeed` |
|---|---|---|
| Games identical from start to end | 9,164 | **9,301** (93.0%) |
| Games that diverge | 834 | 697 |
| Games the Rust comparison program never finished | 2 | 2 |
| Segments matched before each game's first divergence (of 664,299) | 643,579 | 648,036 |
| Outcome-set checks compared / Rust-only / Python-only | 18,935 / 148 / 91 | 19,127 / 145 / 39 |

The fresh games agree with the 11,428-game corpus: about 93% of games are identical. That means the fixes generalise and were not fitted to the games they were made on.

**Games the program never finished.** On `corpus-2/c02160` and `corpus-2/c09263`, the comparison program ran for over an hour without finishing, in both builds, and was stopped by hand. The harness records them as `rust_exited`. This is an open bug: either the Rust engine loops forever on some position, or the comparison search explodes there.
*Fixed November 18 (branch `fix-hung-games`):* both games have two Peter Pan's Shadow - Not Sewn On in play. To test the "with Rush" of TIPTOE ("Your other characters with Rush gain Evasive"), the engine worked out every keyword of the character, which tested every TIPTOE again inside each other's filter. With two Shadows that doubled at each of the 32 nested levels the recursion guard allows (billions of calls for one keyword test). A keyword test now looks only at the rules that grant or take away that keyword (`Game::flags_only`, as engine.py `keywords(only=…)` does), which gives the same answers. Both games now replay to the end in under a second.

**Flagged games.** The compare line is `8 WORSE, 199 better, 9793 unchanged`. Each flagged game was checked by hand:
- Two are the games that hang in both builds.
- The other six were not made worse. Each now gets further than on the base build: for example 28 → 51 matched segments, or 15 → 78. On the base they diverged before any outcome-set check ran. Now they run long enough to reach one of the known outcome-mismatch families (Honey Lemon - Testing the Limits, Vine Pod, end of turn, Mulan - Elite Archer, Ariel - Determined Mermaid).
- `compare_lockstep.py` counts those newly reached checks as worse. Fixing that tool is part of the next phase.

### Position-loader check

The bot comparisons and v4 judging read positions through the guest protocol. The check walks recorded games. At every free-move decision it sends the referee's own `decide` message to `lorcana-guest`, which rebuilds the position, and compares the rebuilt position's legal moves with Python's.

```
python3 -B -m planner.loader_check --runs planner/runs/corpus-1 planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge --games 300 --bin engine-rs/target/release/lorcana-guest --workers 4 --out planner/runs/loader-check-9dcbeed
```

| Build | Games | Decisions | Legal-move differences | Load failures |
|---|---|---|---|---|
| Base (`planner/runs/loader-check-base`) | 984 | 65,570 | 439 (in 362 decisions, 76 games) | 0 |
| Final (`planner/runs/loader-check-9dcbeed`) | 984 | 65,570 | **4** (in 3 decisions, 2 games) | 0 |

What was fixed, before → after:
- Once-per-turn and limited abilities already used: 300 → 0.
- This turn's history: 113 → 0.
- Timed permissions: 7 → 0.
- Ink from the discard: 3 → 0.
- `play_forbidden` rows: 3 → 0.
- A discount filter: 1 → 0.
- The Merlin's Wand cost (an engine gap, fixed by `418f10f`): 8 → 0.

The 4 left are engine rules gaps, not loading problems:
- Stand Out: the referee lets RC - Remote-Controlled Car sing it, and the engine does not.
- Sun Yee - Red Panda Spirit: the engine offers a Temporary Red Panda Shift that Python does not.

The referee now sends more of its state. The new protocol fields are additive (`turn_history`, `player_effects`, `used_this_turn`, `played_with_drop`, extra `lasting_effects` keys) and are documented in `planner/GUEST_PROTOCOL.md`. The black-box guest reads this protocol, so the next comparison run should start with a short smoke test.

## Which cards and conditions were actually tested

"Tested" here means **the Rust engine reproduced the Python engine's exact positions and move lists**. It does not mean "checked against the rules": a mistake both engines share still counts as tested (see the rules check below). The full tables are in `TESTED-2026-11-17.md`.

**Unit tests.** The normal suite runs 232 tests: 231 test functions in 13 files, plus one internal unit test. They name 266 distinct cards, 253 of them in the Core catalog. `TESTED-2026-11-17.md` lists each test with its cards and the condition it checks. Examples:
- Merlin's Wand with no pair, one pair or two pairs in hand.
- Raksha - Fearless Mother's discount used once.
- A once-per-turn activation already used, when a position is loaded (Rapunzel - Escaping the Tower).
- DunBroch Family Tapestry with characters in both discards.
- A sung song using up a "next action" discount.

**Corpus at `9dcbeed`.** Made with `python3 -B -m planner.lockstep_coverage --runs <the four runs> --results planner/runs/lockstep-9dcbeed --out planner/runs/lockstep-9dcbeed/coverage --workers 4`.
- 736,631 of 755,849 segments (97.5%) were matched before each game's first divergence.
- Of the 1,227 Core cards, **1,226 took part in at least one matched segment**. The exception is The Family Scattered: 12 segments, 10 of them first divergences.

By role, as matched segments and the Core cards tested in that role:

| Role | Matched segments | Cards tested / cards seen in that role |
|---|---:|---|
| Played from hand | 147,959 | 1,225 / 1,227 |
| A triggered ability of the card resolved | 82,782 | 638 / 641 |
| An activated ability was used | 13,105 | 139 / 144 |
| Quested | 209,853 | 911 / 911 |
| Challenged (attacker / defender) | 37,545 | 909 / 913 and 957 / 958 |
| Sung (songs / singers) | 907 | 67 / 68 and 474 / 490 |
| Shift | 392 | 81 / 81 |
| Boost | 1,532 | 32 / 32 |
| Moved to a location (characters / locations) | 3,509 | 807 / 822 and 45 / 45 |
| Played through a permission (discard, deck, under a card) | 51 | 42 / 45 |

What a card counted as "tested" here does and doesn't show:
- At least one of its uses was reproduced exactly. It does not mean every line of its text was exercised.
- Statics and keywords that act on other cards' moves are not counted separately.
- Shared errors with Python are not caught (see the status at the top).

## Rules check

Every recorded disagreement was checked against the official rules and the card text. The full document is `RULES-CHECK-2026-11-17.md`. It covers:
- the 530 notes from the guest matches, where the referee and the guest's engine disagreed;
- every rules question the fix agents raised in parity rounds 1–3;
- Alex's two reports from his v4 game.

| Verdict | Count |
|---|---|
| Python follows the rules and the card text | 33 |
| Python contradicts the rules | 3 |
| The rules leave it open | 3 |

- **The guest matches:** none of the 13 distinct guest-match disagreements was a rules mistake in our referee.
- **Alex's reports:** Cinderella - Homespun Dressmaker (could not see the top card) and The Horned King - Merciless Master (could not play characters from the discard) were display problems on the play page, not engine rules errors.

The three contradictions are shared by both engines, because Rust copied Python:
- **B1.** A once-per-turn ability counts as used even when it did not fully resolve: a declined "may", a false "if", or an effect that did not happen. Rule 6.1.13.2 says the ability "checks to see if it has fully resolved previously". The rules define an ability whose effect "didn't happen or resolved with no effect" as not fully resolved. This one changes real games.
- **B2.** A cost that banishes one of your own cards (The Claw, Upgraded Chem Purse) is recorded as "chosen", though the text never says chosen (1.7.3, 6.1.3).
- **B3.** "Exert all …" asks for a meaningless target and records it as chosen (Demona - Scourge of the Wyvern Clan, Ghostly Tale, Mor'du - Savage Cursed Prince).

Alex ruled that the rules govern. B1–B3 are therefore being fixed in both engines as the next commit: Rust on branch `rules-fixes`, with the Python change applied in the same step. Python's behaviour changes, so the synthetic corpora will be regenerated under the corrected rules. That commit and its results are reported separately.

The same document lists the places where **Rust** still breaks a rule that Python follows. They appear under "Rust now" in items B9–B24 and are counted in the known issues below.

## Remaining known issues in this build

### Engine rules gaps, by mechanism

These are the cards most often in the 802 remaining first divergences.

| Mechanism | First divergences naming it | Example cards |
|---|---|---|
| "unless their player pays" choices (`choice_unless_pay` runs its effect without offering the payment) | 112 | Source of the Vine |
| Computed amounts: a computed 0 discard becomes 1 (`discard_n(who, amount.max(1))`) | 78 | Goofy - Ghost of Jacob Marley |
| Last-known information of cards that left play | 24, 13 | Merlin - Completing His Research (draw 2), Scar - Created by the Vine (Victor's Reward) |
| Trigger listen fields the parser drops (`alternatives`, `ordinal`, `subject_keyword`, `detail_equals`, `defending`, `by_source`) | 15, 13 | Lester the Possum - Park Mascot, Bellwether - Master Manipulator, Héctor Rivera - Worldwide Sensation, Mamá Coco - Visiting the Park, Belle - Exceptional Writer |
| Up-to-N chosen group damage and Ward in choice lists | 19 | Wasabi - Called into Battle, Mulan - Elite Archer, Robin Hood - Ephemeral Archer, Kaa - Suspicious Serpent |
| Challenge-time effects (only Dale's diagnosed: `challenge_damage_stat`) | 34, 20, 17 | Pluto - Steel Champion, The Sword of Hercules, Dale - Ready for His Shot |
| Extra activation costs | 9 | Shere Khan - Fierce and Furious (damage cost never paid), Retro Evolution Device (`cost_card_max_cost`) |
| Play-instruction cleanup and chooser-side picks | 8, 8 | Lady Tremaine - Sinister Socialite (`cleanup_bottom`), Escape Plan and Ursula - Deal Maker |
| Cards under a card | 11 | Alice - Well-Read Whisper (keeps her Boost card under her) |
| Abilities that trigger from the discard | 7 | Mother Gothel - Evil as Ever |
| Keyword grants a card cannot receive (`cannot_gain`) | (no corpus game) | Buzz Lightyear - Grounded with The Magic Feather |
| Singing bonuses (`singing_bonus`): fixed (Nov 18, singing; RULES-CHECK B11, with rule 8.1.2 for Singer in `settle_keywords`, B34). Still open: Sing Together groups beyond the 512th (B38), and a numbered Singer or a longer-than-this-turn singing bonus granted by `apply` (not stored; no Core card) | few | Ancestral Guitar, Atlantica - Concert Hall |
| Timed grants for "their next turn" | ~10 | John Silver - Alien Pirate, Pocahontas - Peacekeeper |
| Leaves-play triggers when a card is returned to hand | few | Olaf - Helping Hand, Gadget Hackwrench - Finder of Lost Parts |
| The long tail | ~300 | many cards with one or two games each |

### Position loader: state still not rebuilt

- Floating triggers ("this turn, whenever …", "at the end of your turn …"). The protocol does not send them.
- Sent but not read yet: this turn's play permissions, the ink allowance, next-entry modifiers, granted classifications and granted abilities. (Round 5 reads damage barriers, `lasting_effects` rows with `damage_barrier`, and Lilo - Bundled Up's prevention used this turn, `used_this_turn` kind `damage_prevention`.)
- Granted triggered abilities in particular: the engine keeps Mulan - Martial Arts Master's and Hero Work's "gains '…' this turn" (`Trail::grants`, fix-tail-challenge), but `install_referee` (crates/guest/src/lib.rs) skips `lasting_effects[].abilities`, so a position loaded in the middle of that turn has lost them (no draw, no lore swing when the character challenges). The rows cannot be mapped reliably yet: `planner/guest_match.py` `_lasting` sends each ability's `source_text`, and the compiled granted programs have none, so the list arrives as `[""]` with no name of the granting card. Mapping them needs the referee to name the card or ability first.
- Not mapped: the restriction key `challenge_owner`. (Round 5 maps `challenge_damage` and `damage_while_challenging`.)
- Positions in the middle of resolving an ability (bag, pending choice, Sing Together, a challenge in progress). The loader rebuilds settled main-phase positions only.
- Hidden zones are re-dealt from the decklist by design, so outcomes that depend on draws or reveals differ from the real game.
- The loader check compares legal moves only. Outcomes from loaded positions are covered by targeted tests, not by a corpus-wide comparison.
- Round 5 (timed-grants-and-legality) gave the engine lasting state that `Game::from_visible` and `crates/guest` don't fill yet, so a loaded position loses it: pending "next character you play this turn" rows (`Trail.entry`, Powhatan's Staff). Timed classifications (Magical Hunny Staff's Hunny, Detective's Badge's Detective) are loaded, as referee rows with a `class` (tail-other). Not checked further while guest matches are paused.

### Harness notes

- `compare_lockstep.py` counts outcome checks at segments the previous run never reached. A game that now gets further can therefore be flagged WORSE for an old mismatch it only now reaches. The merges reviewed every such flag by hand.
- Since November 18 it compares outcome checks only at segments both runs report, and lists a game with a mismatch at a segment only one run reports as NOT COMPARED, for a look by hand. A lockstep binary from before then reports no outcome checks when it stops at a difference in the moves offered (`what: options`); later binaries report them.
- Some 1,458 cards in `data/cards.json` have no compiled program, so no game can contain them. The engine catalog is 1,227 cards.
- Round 5 (timed-grants-and-legality) made the comparison program keep more candidate positions: beyond the plain quotas (8 per start, 32 in all) it keeps up to 24 more per start that offer the next segment's moves, 96 in all. The cost on corpus-r1 plus the guest runs: the summed per-game time went from 1,021 s (`lockstep-b9707ce`) to 3,853 s in that round's first commit (4,409 s after its review fixes, measured while other sessions loaded the machine), and the most candidates held at once from 32 to 96. Merged onto 8d81a3a, with far fewer divergences left to search, the summed time was 1,260 s on corpus-r1 plus the guest runs and 1,146 s on corpus-r2 (1,710 s and 1,602 s for `lockstep-8d81a3a`; both under load from other sessions). The quotas can still be exceeded: a hidden choice with more alternatives than that can still drop the position Python reached.
- The fingerprint the program merges positions by now also covers this turn's uses of limited abilities (`Trail.lim_*`), in any order, and the pending Powhatan's Staff rows (`Trail.entry`); this turn's history (`Game::hist`) was already in it. Positions that differ only there are no longer merged.
- Before end-of-turn-and-bag an options divergence left out the outcome checks made before it, so `compare_lockstep.py` could report a game as WORSE once it got further and reached an old outcome mismatch (corpus-r1/c02494 segment 61 on the timed-grants-and-legality branch, which b9707ce has too; after the merge onto 8d81a3a the game replays to the end with no mismatch). Since that merge the result carries them, and the tool lists a mismatch only one run reports as NOT COMPARED (above).
- Since end-of-turn-and-bag the plain quotas (8 per start, 32 in all) keep, of a start's matching positions, the ones that chose more of the cards Python's moves in the game so far name as targets (`label_score`, the first found among equals, so with no targets named exactly the first ones as before); a position a better one pushes out goes on to the further quota. A position a start found but didn't keep stays open to the starts after it.

## Broader coverage gaps and new features (not part of this checkpoint)

These were planned as round 3. That round started, then stopped at Alex's instruction to finish this build first. It is restated here because the scratchpad that held its notes will be cleared. Each item is fix work for a later round.

1. `choice_unless_pay` payments (Source of the Vine): the largest single mechanism, 112 first divergences.
2. Computed amounts and entry effects:
   - Goofy - Ghost of Jacob Marley's zero discard.
   - Quackerjack - Loony Toymaker's milled-item count.
   - Powhatan's Staff next-entry modifier.
   - Nick Wilde - Toy Drive Officer entering exerted.
   - Minnie Mouse - Mrs. Cratchit's put-under reward.
3. Listen fields the parser drops: `alternatives`, `ordinal`, `subject_keyword`, `detail_equals`, `by_source`, `damage_source_owner`, `defending`, `by_owner`.
4. Last-known information for every departed source:
   - Merlin - Completing His Research, Scar - Created by the Vine.
   - "Return this card" from the discard: Nibs - Lost Boy, Will o' the Wisp - Forest Spirit.
   - Sulley & Boo - Scare Buddies' under pile.
5. Ward in every choice list, and up-to-N chosen group damage with `exclude_event_subject`.
6. Keyword grants:
   - `cannot_gain` keywords.
   - Numbered keyword amounts on timed auras. This also clears the two dead-field warnings.
   - Challenger applied for the whole challenge and against locations.
   - "Takes no damage from challenges" (`challenge_damage`) and `damage_while_challenging`.
7. Timed and next-turn grants: John Silver - Alien Pirate's Reckless, Pocahontas - Peacekeeper's global challenge restriction, Mrs. Incredible - Super Stretchy, Donald Duck - Taxi Driver, Tinker Bell - Snowflake Collector, Cobra Bubbles - Dedicated Official, "can't be dealt damage".
8. Singing:
   - `singing_bonus`.
   - Sing Together through play instructions: every combination of singers, not only singles, pairs and triples.
9. Card filters: `any_of` in every filter path, and the default card type of scoped continuous rules (Don Karnage - Debonair Pirate hitting damaged locations).
10. Abilities that trigger from the discard (Mother Gothel - Evil as Ever), cards under a card (Boost cards, face-down cards), and conditions checked at resolution time.
11. Game state checks and the bag:
    - Game-end timing in mid-effect (Grandma Wu - Wise Grandmother, Zeus).
    - Leaves-play triggers on bounce.
    - Trigger limits counted when the ability resolves. This is part of the B1 rules fix in the next commit.
12. Extra activation costs (Shere Khan - Fierce and Furious, Retro Evolution Device), Lady Tremaine - Sinister Socialite's cleanup to the bottom, chooser-side picks (Escape Plan, Ursula - Deal Maker).
13. Outcome-set mismatches still open: 184 checks where Rust reaches extra positions (Sprout - Experiment 509, Honey Lemon - Testing the Limits, Vine Pod, Bruno Madrigal - Oasis Oracle, Three Arrows, end of turn) and 48 where Python does.
14. The rest of the long tail, grouped by move kind: quests and end of turn, plays, challenges, activations.
15. Position loader: floating triggers in the protocol, positions mid-resolution, and a corpus-wide comparison of outcomes from loaded positions.
16. Moving fully from Python to Rust (separate checkpoints after parity):
    - A C ABI and a benchmark.
    - v4's search running on the Rust engine.

## Blockers

None for this build.

The B1–B3 rules fix is the next commit. It is not blocked, but it changes the Python engine's behaviour, so the synthetic corpora have to be regenerated before its comparison numbers mean anything.
