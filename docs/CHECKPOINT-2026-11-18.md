# Rust engine checkpoint 2, 2026-11-18

## Status: merged and tested; not yet rules-exact for every Core card (45 known card issues)

This build is one merged, tested Rust rules engine: `engine-rs` main `a213a83`. Every engine fix of this checkpoint is merged onto that one base, every new test of the merged work is in the normal suites, and every suite passes. The unmerged branches' tests stay on their branches, as decided. It is **not yet rules-exact for every Core card**:
- **45 known card issues.** `KNOWN-ISSUES-2026-11-18.md` section (a) lists 45 places, on 80 Core cards, where a card doesn't yet do what its text says. 23 are wrong in both engines, 21 in Rust only and 1 in Python only. 20 have a fix waiting on an unmerged branch. 11 rest on a rules decision that isn't implemented yet: decision 2 (A05), decision 4 (A08, and A09 for Little John - Sir Reginald), decision 6 for two card groups (A11, A12), decision 8's Rust gap (A30), decision 9 (A45), decision 10 (A06), and the three decisions of the next bullet (A27, A28, A44).
- **Three questions the docs commit counted as open, and decision 9, are decided by the rules text.** The docs correction records them in `RULES-DECISIONS.md` and counts them as card issues. None is implemented yet:
  - Boost with an empty deck can be used, puts nothing under, and doesn't use up its once (A27, §15). Decision 1: its [A] is an ink payment, and it is payable. 4.4.4: "Once the total cost is paid, the ability is activated". 1.2.3: do as much as possible. 6.1.1: an effect "that didn't happen or resolved with no effect" leaves the ability not fully resolved, and 6.1.13.2: a once ability checks whether it has "fully resolved previously". Rust never offers it; Python offers it and spends the once.
  - Raksha - Fearless Mother's discount on a move that already costs 0 changes nothing, so it doesn't use up her once (A28, §16): 1.5.4 (payment modifiers "affect only the amount paid"), 6.1.1, 6.1.13.2. Both engines spend it.
  - The characters I'm Never Not by Your Side removes damage from ("any number of your characters") are a selection, not a choice, so they aren't "chosen" and Tod - Knows All the Tricks doesn't ready (A44, §17): the glossary entry "requirement", 6.1.3.1 Example A, 8.15.2. Rule 1.7.3 says when choices are made, not which picks are choices. Both engines record every pick as chosen; the fix is on unmerged audit-chosen-records.
  - Decision 9: "all cards in your inkwell are exerted" is true with an empty inkwell (A45, §13). A condition is a game state checked true or false (the glossary entry "condition", 6.1.15), an ink card is ready or exerted (5.1.2.4), and the rules' own "all" conditions hold when there is nothing to check (4.5.3, 3.2.3.2, 4.6.7). Rust gives false, Python true; the fix is on unmerged audit-condition-checks.
- **Rust against Python.** Of the 21,428 recorded games, the corrected Python engine can still replay 21,094. The Rust engine reproduces 21,087 of them exactly, to the end (99.97%). The other 7 stop where the comparison program's search budget runs out; no engine difference is known in them. 13 of 41,733 sampled outcome-set checks find a position only one engine reaches.
- **Matching Python is not matching the rules.** The card-by-card audit of all 1,227 Core cards is now in the normal Python suite (`audit_tests/`, 1,769 tests). It found 26 abilities where Python broke the rules or was unclear. At `a213a83`, 10 of those are fixed on main, and 12 have a fix only on an unmerged branch; for 2 of these (Moana - Of Motunui, Raya - Headstrong) that fix follows the oldest printing, which rule 1.1.5 supersedes. 3 are rules decisions not yet implemented. For 1, Hyperia City Express, no branch adopts the audit's reading: main and audit-chosen-records both treat a move as choosing its character (rule 4.7.1).

This report hands over the merged, tested build that Alex asked for before another round.
- Bot comparisons and v4 judging stayed paused throughout. Nothing in this checkpoint touches strategy, the bots, search, evaluation or training. They stay paused until Alex restarts them.
- No engine change after `a213a83`. This last pass only ran the checks and wrote tests, test data and documents. After a review of these documents, the docs commit corrected them, copied the scratchpad material they cite into the project, and added a one-line comment to five audit tests. No engine, Rust or lab-root Python file changed. A second docs-only commit, the docs correction, records the four rules decisions above and regenerates KNOWN-ISSUES and TESTED from their generators' corrected inputs.
- The official rules govern: `references/rules-2026-10.txt`, the cards' current text (1.1.5) and the official rulings (1.1.4). The Python engine is a guide. Where it breaks the rules, the rules decide, and several merges corrected Python too.

## Where the build is

| What | Where |
|---|---|
| Repository | `engine-rs/` (git, branch `main`) |
| Commit | `a213a83a1655585870149060b0cc0174378a7263` (squash of fix-singing onto b96b0e9, 2026-11-18 13:32 EST) |
| Comparison program | `engine-rs/target/release/lockstep`, sha256 `dfb327be6cee168e7caf05d710c12f021a866c70dad0d28fe29a501172238773` |
| Protocol adapter (position loader) | `engine-rs/target/release/lorcana-guest`, sha256 `e55adfa07c5c9c4e8764badedb75f1eccf194f555387dbdf992b4df6bab4584b` |
| Toolchain | Rust 1.83.0 (`engine-rs/rust-toolchain.toml`), cargo 1.83.0, dependencies vendored for `--offline` |

Both binaries were built from this tree at 13:29 and cargo finds them current. A from-scratch build of the same tree into an empty target directory gives the same bytes apart from the 16-byte `LC_UUID` the linker writes and the code-signature page hash that covers it. Rebuilt again for the docs commit: each binary has the same size and differs in 48 bytes, 16 at bytes 1865-1880 (`LC_UUID`) and 32 inside `LC_CODE_SIGNATURE` (`cmp -l` and the Mach-O load commands in `planner/runs/checkpoint2-a213a83/clean-build-cmp.txt`).

The Python side is not under git, so its files are pinned by sha256:

| File | sha256 |
|---|---|
| `engine.py` | `8e6f1721005443daeed8fa8d10afc423358b2fe45750d45bcbc0df32bbc45a7b` |
| `test_static_extensions.py` | `81ee6330d78285e8f969d0a6b0c2fc5faa60142558ecf059d3c6fb0cec4688a6` |
| `output/core/executable-graph.jsonld` (Python catalog) | `65af41e36b31d01db81e41ab8afa2be5aa99e22d309aa3105f92bfeb2f7f39e9` |
| `engine-rs/data/executable.min.json` (Rust export) | `c889bc698d653f4091b2b0b0ee35c734e60435e1b9e390f6fd1c5a80bbf40be9` |
| `engine-rs/data/cards.json` | `f48b7192fa45006330c9e731de3ba93ac9020850822fdf1b7095d95f39404598` |
| `planner/lockstep.py` (comparison harness) | `f1e1a23bfa6a267aa9f46587301f5251102dff1a6b01f6bfe820776262d16abb` |
| `planner/loader_check.py` | `e623f91d3c318ad615f9f5d63fc56dfacb41aa03e2f15f497cc0bc35f2281ab6` (unchanged since checkpoint 1) |
| `planner/lockstep_coverage.py` | `857012c021b40eed5ec398794178d590ebc20374cad80cc77c5deefddc9fc0a5` (unchanged) |
| `planner/trace_corpus.py` (corpus generator) | `90aded798627c4709fb589881d3bfa15aafef6cd6e529c165ecf8ff55eac0185` (unchanged) |
| `planner/guest_match.py` (referee) | `090f75e3c6b32d69c5edab3fd1c57c5b5fb6436b207ced9267c486b6e63ec961` |
| `planner/guest_judge.py` | `90f21691fc24095628f1effedfd80f48604f538ca4b66be110969876ed2bb6fc` |
| `audit_tests/SHA256SUMS` (the audit package's other 123 files) | `c9fe1e529c362547c07741eb818e6a9c2c1ccefc135f180176329396f884c7b6`; `shasum -a 256 -c` gives 123 OK. Regenerated at the docs commit, which changed `README.md` and added a comment to `test_audit_02.py`, `test_audit_18.py`, `test_audit_20.py` and `test_audit_21.py` (the final checks' file had sha256 `35a4bb99bb35a5f258872981ad1a76358e04852f72ba367176434f7aaa828d6c`) |

Every lab-root `.py` file (102), `planner/lockstep.py` and `output/core/executable-graph.jsonld` still have the sha256 the final merge recorded after its lockstep runs: 104 of 104 match. That list is copied to `planner/runs/checkpoint2-a213a83/final-merge-run-files/python-sha-after-runs.txt`.

Every result below is in the project: `planner/runs/…`, `engine-rs/docs/…` and `audit_tests/`. None of it depends on the scratchpad.
- **The final merge's run notes** (`RUN-NOTES.txt`) cite scratchpad files. All of them are copied, byte for byte, to `planner/runs/checkpoint2-a213a83/`:
  - in `final-merge-run-files/`: the run script and watchdog, the status file, the Python sha256 lists before and after the runs, `b96b0e9`'s after-run list (`b96b0e9-python-sha-after-runs.txt`), the Python suite log, the cargo log, the task's games (`singing.games`), the branch's lockstep runs (`branch-runs/singing`, `-r2`) and the binary `main-singing`, the same bytes as `engine-rs/target/release/lockstep` (`cmp`);
  - in `scratch-preserved/`: the Python patch `singing.patch` (with every merge's patch, `merge-python-patches/`) and the backup of the two files it changed (`merge-python-backups/singing/`, with every merge's backups).
- **The other scratchpad material** the documents cite is copied to `scratch-preserved/` too: the audit branches' Python patches, the round-7 planning pass's files, round 6's leftover lists and the original audit test files. What stays only in the scratchpad is listed in KNOWN-ISSUES H03.
- **This pass's own logs** are in `planner/runs/checkpoint2-a213a83/`; its `README.md` lists them, and `SHA256SUMS` covers them.

## What changed since checkpoint 1 (`d51421e`..`a213a83`)

Checkpoint 1 was build `9dcbeed` with docs commit `d51421e`. Since then main has taken 19 commits. `b9707ce` landed the rules fixes B1-B3 and regenerated the corpora, `6fddf00` recorded rules decision 1, and the other 17 are the squash merges of the 17 fix branches, all cut from `6fddf00`. Each commit message records what changed, the rules, the conflicts, the tests, the Python suite, the corpus numbers before and after, the known issues and the open questions.

| Commit | Branch | What changed (rules) | Python changed | Rust tests after |
|---|---|---|---|---:|
| `b9707ce` | rules-fixes | Rules fixes B1-B3 in both engines: a once-limited ability is used up only when it fully resolves (6.1.13.2, 6.1.1); a banish cost is "chosen" only when the text says so (1.7.3); "exert all" asks no placeholder target (6.1.3). Alex's ink rule tested on all 105 ink-payment abilities of 101 Core cards. `corpus-r1` and `corpus-r2` regenerated with the corrected Python engine: the baseline of this checkpoint | yes | 248 |
| `6fddf00` | (main) | Rules decision 1: "Once during your turn, you may [A] to [B]": [A] is a cost and must be payable in full (1.6.1, 1.6.1.2, 1.5.2, 4.4.3.4). Comments, test names and docs only | docstrings | 248 |
| `474c836` | fix-hung-games | A keyword test looks only at the rules that give or take that keyword, so two Peter Pan's Shadow - Not Sewn On no longer hang the engine (corpus-r2/c02160, c09263) | no | 249 |
| `f5a0d64` | fix-filters-and-amounts | Card filters (`any_of`), live classifications, `source_stat`, I'm Never Not by Your Side, SO SUAVE (5.3.1, 5.6.1, 6.6.1.2, 6.1.3, 6.4.2.2, 6.4.2.3) | no | 255 |
| `4b385be` | fix-play-from-zones | Playing cards from other zones: actions resolve outside the bag, `cleanup_bottom`, discard-zone triggers, the exact card (6.1.11.1); Look What You've Done's program corrected in both engines | yes (`rules_catalog.py` and the catalog) | 270 |
| `02df882` | fix-challenge-banish-listeners | Challenge banishes: one game state check banishes together (7.4.3); "banished in a challenge" for the whole challenge (4.6.2, 4.6.9 example B); the kill goes to challenge damage (1.8.1.4); a Duo takes its stack into the inkwell (5.1.1.7, 8.10.7) | yes | 278 |
| `80feb23` | fix-payments | Payments inside abilities: "unless their player pays" is that player's choice (Source of the Vine); every ink-drop split is offered (1.13.1.2, 4.4.3.4); Shere Khan's damage cost is paid (4.4.4); no opposing Ward target (8.15.1); an unpayable "may" is no (6.1.4.1) | no | 289 |
| `568a2ed` | fix-listen-fields | Listeners test every key, and events carry their details (6.2.1, 6.2.2, 6.2.6, 4.6.1); every pick is "chosen" (1.7.3, 6.1.3); put damage isn't dealt (1.9.2.1); John Smith binds every opposing choice (6.7.3) | no | 306 |
| `2204038` | fix-ward-and-group-damage | Challenge damage is dealt and Ward binds every effect choice: TWIN BLADES and TRIPLE SHOT trigger (1.9.2.1, 4.6.6.2); "up to N chosen" group damage (6.1.3); "other" (6.1.6); the amount dealt is after Resist (decision 5: 1.9.4.3, 8.8.1); last-known stats (6.7.7) | yes | 324 |
| `3d2ff53` | fix-under-pile-and-last-known | One under pile, and a departed card's state only for past-tense texts: Goofy discards 0 for 0 (B19); Merlin and Goofy read the pile they had; John Smith gains nothing from the inkwell (6.7.7, 6.2.4, 5.3.1, 1.9.6, 5.1.1.7; B16) | yes | 341 |
| `103af34` | fix-zone-moves | Leaving play is leaving play: returns, inks and deck moves trigger "leaves play" (7.4.1, 7.4.3; B20), and the game state check follows every effect (1.8.1); The Family Scattered, Narrow Escape, Escape Plan, Under the Sea; a stack's player orders it (B20a, open) | no | 357 |
| `0c786d6` | fix-keywords-and-challenge-damage | Challenge damage: Dale deals ⛉ damage (1.9.4.1); Challenger for the whole challenge (8.5.1; B13); takes-no-damage is dealt none (4.6.9 example C; B14, both engines); damage replacements and the 6.5.7 choice (B15); can't gain; numbered keyword grants. The two build warnings of checkpoint 1 are gone | yes | 372 |
| `3ed04dc` | fix-tail-challenge | Triggered abilities gained "this turn" trigger (Mulan - Martial Arts Master, Hero Work; 6.1.13.4, 6.2.1-6.2.3, 6.4.2.2); a Duo or Combo Shift keeps its bases' grants (8.10.5, 8.10.8) | no | 379 |
| `9a6b7fb` | fix-outcome-sets | A "may" whose first pick has no target does nothing (6.1.5.1); Vine Pod and Ursula - Voice Stealer; "can't ready" stops every ready (1.2.2); a ready that didn't happen restricts nothing (5.1.1.1, 6.1.5.1; both engines); no move to the location a character is at (4.7.2) | yes | 393 |
| `9c499f0` | fix-tail-play | Elisa Maza's printed floor (6.6.4); "that location" (6.1.11, 6.7.7); The Game's Afoot! (B30); Touch the Sky; Air Drop; ink-drop actions; Visiting Christmas Past (1.2.1); Firefly Swarm (6.7.1.2) | no | 411 |
| `8d81a3a` | fix-tail-other | Carl's House moves a character from here and gains 1 lore; "[A] to deal 2 damage" reads Resist as its ability kind requires (B33; both engines); every in-play classification test reads live classifications | yes | 423 |
| `36368d3` | fix-timed-grants-and-legality | Powhatan's Staff (6.7.9, 6.1.13.3); One Last Hope (B23); Winterspell (4.6.8); rule 8.1.2 for keywords that don't stack (B34; both engines); a Duo Shift keeps both bases' effects (8.10.5); the comparison program keeps the candidate Python reached (B18) | yes | 439 |
| `b96b0e9` | fix-end-of-turn-and-bag | "This turn" effects end after the end-of-turn triggers (3.4.1.1, 3.4.1.2); "until the start of your next turn" ends after the readying (3.2.1.1, 3.2.1.3); Baymax - Amped Up's SUPERCHARGE (6.5.1, 6.5.2, 6.5.5); look-alike positions keep Python's targets | no | 453 |
| `a213a83` | fix-singing | "+N cost to sing songs" adds to Singer (8.11.3; B11); a Singer gained with no number is Singer (8.1.1, 8.11.1); Sing Together through an instruction offers every group (8.12.1, 8.12.2); rule 8.1.2 settles Singer | yes | 459 |

"Python changed" says whether the merge also changed the lab's Python files; each such message gives every file's sha256 before and after. `8d81a3a`'s total is counted from its test files, since its message gives only `lockstep_fixes 326`.

## Exact commands and results

All commands are run from `/Users/alexhevier/Downloads/brain/lorcana-lab`, on November 18 between 14:44 and 15:01 EST, unless they say otherwise. `cargo` is `~/.cargo/bin/cargo`.

### 1. Repository state

```
cd engine-rs && git rev-parse HEAD && git branch --show-current && git status --porcelain=v1 --untracked-files=all
```

- HEAD `a213a83a1655585870149060b0cc0174378a7263`, branch `main`.
- The status at the start of this pass showed only the other agents' checkpoint 2 documents, uncommitted, with no change under `crates/`, `data/` or `tools/`:
  - modified: `docs/RULES-CHECK-2026-11-17.md`, `docs/RULES-DECISIONS.md`;
  - new: `docs/KNOWN-ISSUES-2026-11-18.md`, `docs/SCENARIO-CHECK-2026-11-18.md`, `docs/TESTED-2026-11-18.md`, `docs/known-issues-2026-11-18.json`.
- This pass added `docs/CHECKPOINT-2026-11-18.md` and edited `PARITY.md`, `docs/CHECKPOINT-2026-11-17.md` and `docs/TESTED-2026-11-17.md`.
- All of these documents are committed together in the checkpoint 2 docs commit, the commit after `a213a83`, which changes only `docs/` and `PARITY.md`.

### 2. Build

```
cd engine-rs && ~/.cargo/bin/cargo build --release --offline
```

- ``Finished `release` profile [optimized] target(s) in 0.09s``, exit 0, 0 warnings. There was nothing to compile.
- To count the warnings of a real compile, the same command ran with `CARGO_TARGET_DIR` set to an empty scratch directory, under `nice -n 10` to leave room for another session's builds. Every crate compiled (13 `Compiling` lines, ending with `lorcana-engine` and `lorcana-guest`): ``Finished `release` profile [optimized] target(s) in 15.87s``, exit 0, **0 warnings**.
- Checkpoint 1 had 2 warnings (the dead fields `ply` and `aura_n`); `0c786d6` removed them.
- Logs: `planner/runs/checkpoint2-a213a83/cargo-build.log` and `cargo-build-clean.log`; the docs commit's rebuild and byte comparison, `clean-build-cmp.txt`.

```
shasum -a 256 engine-rs/target/release/lockstep engine-rs/target/release/lorcana-guest
```
`dfb327be6cee168e7caf05d710c12f021a866c70dad0d28fe29a501172238773` (lockstep), `e55adfa07c5c9c4e8764badedb75f1eccf194f555387dbdf992b4df6bab4584b` (lorcana-guest).

### 3. Rust tests (the normal suite; nothing is ignored or parked outside it)

```
cd engine-rs && ~/.cargo/bin/cargo test --release --offline
```

Exit 0, in 1.6 s; the test binaries were current (``Finished `release` profile [optimized] target(s) in 0.02s``). The result line of every test binary, in run order:

| Test binary | Result line | Checkpoint 1 |
|---|---|---:|
| crates/engine unit tests (`src/lib.rs`) | `test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s` | 0 |
| crates/engine `src/bin/lockstep.rs` unit tests | `test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.03s` | 1 |
| crates/engine `tests/activations.rs` | `test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.03s` | 6 |
| crates/engine `tests/coverage.rs` | `test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.03s` | 1 |
| crates/engine `tests/fuzz.rs` | `test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.65s` | 1 |
| crates/engine `tests/ink_rule.rs` (new in `b9707ce`) | `test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.03s` | – |
| crates/engine `tests/lab_programs.rs` | `test result: ok. 8 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.02s` | 8 |
| crates/engine `tests/lockstep_fixes.rs` | `test result: ok. 358 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.03s` | 138 |
| crates/engine `tests/parity.rs` | `test result: ok. 8 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.02s` | 8 |
| crates/engine `tests/restrictions.rs` | `test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.03s` | 9 |
| crates/engine `tests/review_fixes.rs` | `test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.02s` | 4 |
| crates/engine `tests/review_probes.rs` | `test result: ok. 21 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.04s` | 21 |
| crates/engine `tests/rules.rs` | `test result: ok. 21 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s` | 21 |
| crates/guest unit tests (`src/lib.rs`) | `test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s` | 0 |
| crates/guest `src/main.rs` unit tests | `test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s` | 0 |
| crates/guest `tests/loader.rs` | `test result: ok. 13 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.02s` | 10 |
| crates/guest `tests/replay.rs` | `test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.03s` | 3 |
| crates/guest `tests/standalone.rs` | `test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.24s` | 1 |
| Doc-tests lorcana_engine, lorcana_guest | `test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s` (each) | 0 |
| **Total** | **459 passed, 0 failed, 0 ignored, 0 measured, 0 filtered out** | **232** |

- The same command with the empty target directory (again under `nice -n 10`) compiled every test target from scratch: 27.56 s, **0 warnings**, the same 459 passed and 0 failed.
- Logs: `planner/runs/checkpoint2-a213a83/cargo-test.log` and `cargo-test-clean.log`.
- No test is `#[ignore]`d. The 16 reviewer probes checkpoint 1 kept out of the suite are still out, for the reasons given in `TESTED-2026-11-17.md` section 2. One of those reasons no longer holds: `probe_feather_on_buzz` needed `cannot_gain`, which `0c786d6` implemented, and `buzz_grounded_cannot_gain_evasive` now pins that case in the suite.

### 4. Python suite (now including `audit_tests/`)

```
python3 -B -m unittest
```

- Result, 14:48:17 to 14:51:02 EST, Python 3.13.3: **`Ran 2883 tests in 163.307s`**, **`OK`**, exit 0.
- Failures 0, errors 0, skipped 0, expected failures 0, unexpected successes 0. The `OK` line carries no counts in parentheses.
- The output also has two ResourceWarnings that were there before: `planner/test_guest_match.py:29` and `copy.py:253`.
- Log: `planner/runs/checkpoint2-a213a83/python-suite.log`.

Discovery found 2,883 tests in 101 modules, with no import error:
- 1,030 in the root `test_*.py` files.
- 84 in `planner/`: test_play_server 50, test_guest_match 12, test_table_moves 9, test_encode 8, test_planner 5.
- 1,769 in `audit_tests/`.

No discovered module comes from `grok-guest/` or `worktrees/`.

- **Another session's files:** `planner/test_play_server.py` and `planner/test_table_moves.py` pass, and so does everything else.
- **Why 2,883 and not 2,880:** the tests agent's run at 13:48 had 2,880. The 3 more are in `planner/test_encode.py`, which another session edited at 14:10 (5 to 8 tests).
- **Before the audit tests:** the final merge ran the suite before `audit_tests/` joined it: `Ran 1111 tests in 411.317s`, `OK` (copied to `final-merge-run-files/pyunit.log`).
- **One changed expectation:** one audit test, `test_keywords_3.ResistKeyword.test_1_9_5_damage_reduced_to_zero_is_still_dealt` (KW-19), follows rules decision 5 (`2204038`). The amount dealt is the total after Resist, here 0, and 1.9.5 still counts it as dealt.
- **No change to the engine:** after the run, `engine.py` and `output/core/executable-graph.jsonld` have the same sha256 as before. The suite rewrites `output/core/` with identical bytes.
- **After the docs commit's comments.** Five audit tests gained a one-line comment above their `def` (no test changed). The whole suite then ran twice more, 16:07 to 16:14 EST:
  - The first run: `Ran 2883 tests in 172.748s`, `FAILED (failures=1)`. The failure is the known flaky `planner/test_table_moves.py` `PageInvariants` (KNOWN-ISSUES H05, another session's file): "hidden card in bot move text", game 16 step 82, Gwythaint - Savage Hunter's Swooping Strike.
  - The second run: `Ran 2883 tests in 172.910s`, `OK`, exit 0.
  - `engine.py` and the catalog had the same sha256 before and after each run. The audit package alone (`python3 -B -m unittest discover -s audit_tests -t . -p 'test_*.py'`): `Ran 1769 tests in 2.864s`, `OK`.
  - Logs: `planner/runs/checkpoint2-a213a83/python-suite-docs-commit-1.log` and `-2.log`.

### 5. Lockstep on both corpora

The final merge ran both comparisons at `a213a83`, from 13:17 to 13:23 EST. Its commands are in `planner/runs/lockstep-a213a83/RUN-NOTES.txt` and `planner/runs/lockstep-a213a83-r2/RUN-NOTES.txt`. As run, `<binary>` was the scratchpad copy `r5/bins/main-singing` (now `planner/runs/checkpoint2-a213a83/final-merge-run-files/main-singing`) and `--out` wrote the evidence folders:

```
python3 -B -m planner.lockstep --runs planner/runs/corpus-r1 planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge --outcomes 2 --bin <binary> --workers 6 --out planner/runs/lockstep-a213a83
python3 -B -m planner.lockstep --runs planner/runs/corpus-r2 --outcomes 2 --bin <binary> --workers 6 --out planner/runs/lockstep-a213a83-r2
```

To run them again without overwriting that evidence, use the built binary (the same bytes) and fresh folders:

```
python3 -B -m planner.lockstep --runs planner/runs/corpus-r1 planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge --outcomes 2 --bin engine-rs/target/release/lockstep --workers 6 --out planner/runs/lockstep-a213a83-rerun
python3 -B -m planner.lockstep --runs planner/runs/corpus-r2 --outcomes 2 --bin engine-rs/target/release/lockstep --workers 6 --out planner/runs/lockstep-a213a83-rerun-r2
```

- **The binary:** `main-singing` has sha256 `dfb327be6cee168e7caf05d710c12f021a866c70dad0d28fe29a501172238773`, the same as step 2's `engine-rs/target/release/lockstep` (`cmp`: identical).
- **How they ran:** side by side, under an outside watchdog (600 CPU-seconds per game) that killed nothing. The script and the watchdog are copied to `final-merge-run-files/`.
- **Not rerun:** the engine has not changed since.

| Measure | corpus-r1 + 3 guest runs (`lockstep-a213a83`) | corpus-r2 (`lockstep-a213a83-r2`) | Both |
|---|---:|---:|---:|
| Games | 11,428 | 10,000 | 21,428 |
| ok (identical to Python to the end) | 11,166 | 9,921 | **21,087** |
| diverged | 2 | 5 | 7 |
| rust_exited | 0 | 0 | 0 |
| python_error (the corrected Python engine can't replay the recording) | 260 | 74 | 334 |
| Segments (in replayed games) | 736,213 | 657,961 | 1,394,174 |
| Segments matched before each game's first divergence | 736,195 | 657,788 | **1,393,983** (99.99%) |
| Outcome-set checks compared (skipped) | 22,087 (3) | 19,646 (1) | 41,733 (4) |
| … with a position only Rust reaches | 1 | 1 | 2 |
| … with a position only Python reaches | 6 | 6 | 12 |
| ok games with no outcome-set mismatch | 11,159 | 9,915 | 21,074 |

- **The 7 diverged games** all stop where the comparison program's 60,000-position search budget runs out (`"exhausted": true`). The cards there are Kida - Crystal Scion, Never Too Far Apart and Dig a Little Deeper (KNOWN-ISSUES F01, E02).
- **The outcome-set mismatches** are in 13 checks in 13 games, all of which replay to the end. 11 are Aladdin & Genie - Mischievous Pals' bottom order (A07), 1 is Stitch - Rock Star (A13), and 1 is Grab Your Bow (A41), with one position each way.
- **The 334 python_error games** were recorded before later rules corrections to the Python engine (F05-F08):
  - 199 guest traces recorded before B1-B3;
  - 90 games with Look What You've Done (`4b385be`);
  - 1 Mulan - Elite Archer game (`2204038`);
  - 44 "If you do" readies (`9a6b7fb`).

From this checkpoint's baseline, `b9707ce` (the first runs on the regenerated corpora; checkpoint 1 is `9dcbeed`), to the final runs. `compare_lockstep.py` exits 1 when any game is WORSE, so both of these exit 1:

```
python3 engine-rs/tools/compare_lockstep.py planner/runs/lockstep-b9707ce planner/runs/lockstep-a213a83
python3 engine-rs/tools/compare_lockstep.py planner/runs/lockstep-b9707ce-r2 planner/runs/lockstep-a213a83-r2
```

- **The compare lines:** `61 WORSE, 958 better, 10409 unchanged` (r1) and `74 WORSE, 828 better, 9098 unchanged` (r2). Outputs: `planner/runs/checkpoint2-a213a83/compare-b9707ce-a213a83-r1.txt`, `-r2.txt`.
- **The WORSE games:** all 135 are games the corrected Python engine can no longer replay. By cause, 61 = 39 + 1 + 21 and 74 = 51 + 23. Each was checked and excused game by game in its merge.
- **Game by game:**
  - corpus-r1 and the guest runs: 782 games went from diverged to ok, 59 from ok to python_error and 2 from diverged to python_error. 2 diverged in both runs.
  - corpus-r2: 680 went from diverged to ok, and 2 from rust_exited to ok. 63 went from ok to python_error and 11 from diverged to python_error. 5 diverged in both runs.
  - **No game that matched at the baseline diverges now.**

**Progression through each merge.** The numbers are those in the merge commit messages. Each also equals that run's own `summary.json` (`planner/runs/lockstep-<commit>[-r2]`). The "clean" column, ok with no outcome-set mismatch, is counted from each run's `results.jsonl`; it equals the messages wherever they give it.

corpus-r1 plus the three guest runs (11,428 games):

| Commit | ok | diverged | python_error | rust_exited | Segments passed / all | Outcome checks: compared / Rust-only / Python-only | Clean | compare_lockstep against the previous main |
|---|---:|---:|---:|---:|---|---|---:|---|
| `b9707ce` (baseline) | 10,443 | 786 | 199 | 0 | 722,511 / 740,999 | 21,452 / 179 / 47 | 10,260 | first run on corpus-r1 |
| `6fddf00` | | | | | | | | no run of its own (docs only; `lockstep-6fddf00` is b9707ce's run) |
| `474c836` | 10,443 | 786 | 199 | 0 | 722,511 / 740,999 | 21,452 / 179 / 47 | 10,260 | 0 WORSE, 0 better, 11,428 unchanged |
| `f5a0d64` | 10,456 | 773 | 199 | 0 | 722,869 / 740,999 | 21,471 / 130 / 47 | 10,320 | 0 WORSE, 63 better, 11,365 unchanged |
| `4b385be` | 10,445 | 745 | 238 | 0 | 720,724 / 737,985 | 21,419 / 125 / 44 | 10,315 | 39 WORSE*, 37 better, 11,352 unchanged |
| `02df882` | 10,530 | 660 | 238 | 0 | 722,722 / 737,985 | 21,489 / 127 / 44 | 10,398 | 0 WORSE, 87 better, 11,341 unchanged |
| `80feb23` | 10,656 | 534 | 238 | 0 | 725,457 / 737,985 | 21,636 / 124 / 32 | 10,532 | 0 WORSE, 138 better, 11,290 unchanged |
| `568a2ed` | 10,879 | 311 | 238 | 0 | 729,915 / 737,985 | 21,803 / 76 / 19 | 10,797 | 0 WORSE, 273 better, 11,155 unchanged |
| `2204038` | 10,899 | 290 | 239 | 0 | 730,276 / 737,917 | 21,817 / 66 / 19 | 10,827 | 1 WORSE*, 30 better, 11,397 unchanged |
| `3d2ff53` | 11,015 | 174 | 239 | 0 | 733,474 / 737,917 | 21,954 / 60 / 16 | 10,949 | 0 WORSE, 124 better, 11,304 unchanged |
| `103af34` | 11,055 | 134 | 239 | 0 | 734,529 / 737,917 | 21,986 / 56 / 8 | 10,996 | 0 WORSE, 48 better, 11,380 unchanged |
| `0c786d6` | 11,103 | 86 | 239 | 0 | 735,694 / 737,917 | 22,025 / 56 / 8 | 11,044 | 0 WORSE, 48 better, 11,380 unchanged |
| `3ed04dc` | 11,103 | 86 | 239 | 0 | 735,694 / 737,917 | 22,025 / 56 / 8 | 11,044 | 0 WORSE, 0 better, 11,428 unchanged |
| `9a6b7fb` | 11,082 | 86 | 260 | 0 | 733,990 / 736,213 | 21,983 / 2 / 8 | 11,073 | 21 WORSE*, 50 better, 11,357 unchanged |
| `9c499f0` | 11,103 | 65 | 260 | 0 | 734,737 / 736,213 | 22,006 / 1 / 6 | 11,096 | 0 WORSE, 23 better, 11,405 unchanged |
| `8d81a3a` | 11,107 | 61 | 260 | 0 | 734,770 / 736,213 | 22,007 / 1 / 6 | 11,100 | 0 WORSE, 4 better, 11,424 unchanged |
| `36368d3` | 11,160 | 8 | 260 | 0 | 736,020 / 736,213 | 22,077 / 1 / 6 | 11,153 | 0 WORSE, 53 better, 11,375 unchanged |
| `b96b0e9` | 11,161 | 7 | 260 | 0 | 736,029 / 736,213 | 22,083 / 1 / 6 | 11,154 | 0 WORSE, 1 better, 11,427 unchanged |
| **`a213a83`** | **11,166** | **2** | **260** | **0** | **736,195 / 736,213** | **22,087 / 1 / 6** | **11,159** | 0 WORSE, 5 better, 11,423 unchanged |

corpus-r2 (10,000 games):

| Commit | ok | diverged | python_error | rust_exited | Segments passed / all | Outcome checks: compared / Rust-only / Python-only | Clean | compare_lockstep against the previous main |
|---|---:|---:|---:|---:|---|---|---:|---|
| `b9707ce` (baseline) | 9,302 | 696 | 0 | 2 | 647,475 / 663,848 | 19,125 / 146 / 43 | 9,150 | first run on corpus-r2 |
| `6fddf00` | | | | | | | | no run of its own (docs only; `lockstep-6fddf00-r2` is b9707ce's run) |
| `474c836` | 9,304 | 696 | 0 | 0 | 647,591 / 663,964 | 19,129 / 146 / 43 | 9,152 | 0 WORSE, 2 better, 9,998 unchanged |
| `f5a0d64` | 9,315 | 685 | 0 | 0 | 648,131 / 663,964 | 19,148 / 94 / 42 | 9,210 | 0 WORSE, 63 better, 9,937 unchanged |
| `4b385be` | 9,293 | 656 | 51 | 0 | 644,838 / 659,992 | 19,070 / 87 / 40 | 9,195 | 51 WORSE*, 31 better, 9,918 unchanged |
| `02df882` | 9,354 | 595 | 51 | 0 | 646,011 / 659,992 | 19,116 / 88 / 40 | 9,255 | 0 WORSE, 64 better, 9,936 unchanged |
| `80feb23` | 9,450 | 499 | 51 | 0 | 648,219 / 659,992 | 19,231 / 86 / 27 | 9,359 | 0 WORSE, 109 better, 9,891 unchanged |
| `568a2ed` | 9,627 | 322 | 51 | 0 | 651,964 / 659,992 | 19,372 / 54 / 22 | 9,566 | 0 WORSE, 214 better, 9,786 unchanged |
| `2204038` | 9,651 | 298 | 51 | 0 | 652,450 / 659,992 | 19,395 / 48 / 21 | 9,597 | 0 WORSE, 32 better, 9,968 unchanged |
| `3d2ff53` | 9,765 | 184 | 51 | 0 | 655,244 / 659,992 | 19,514 / 41 / 15 | 9,718 | 0 WORSE, 122 better, 9,878 unchanged |
| `103af34` | 9,816 | 133 | 51 | 0 | 656,613 / 659,992 | 19,558 / 41 / 9 | 9,774 | 0 WORSE, 57 better, 9,943 unchanged |
| `0c786d6` | 9,877 | 72 | 51 | 0 | 658,111 / 659,992 | 19,613 / 41 / 10 | 9,835 | 0 WORSE, 63 better, 9,937 unchanged |
| `3ed04dc` | 9,878 | 71 | 51 | 0 | 658,132 / 659,992 | 19,615 / 41 / 10 | 9,836 | 0 WORSE, 1 better, 9,999 unchanged |
| `9a6b7fb` | 9,857 | 69 | 74 | 0 | 656,189 / 657,961 | 19,572 / 5 / 10 | 9,848 | 23 WORSE*, 33 better, 9,944 unchanged |
| `9c499f0` | 9,867 | 59 | 74 | 0 | 656,422 / 657,961 | 19,577 / 3 / 8 | 9,860 | 0 WORSE, 12 better, 9,988 unchanged |
| `8d81a3a` | 9,872 | 54 | 74 | 0 | 656,648 / 657,961 | 19,582 / 1 / 6 | 9,867 | 0 WORSE, 7 better, 9,993 unchanged |
| `36368d3` | 9,913 | 13 | 74 | 0 | 657,640 / 657,961 | 19,634 / 1 / 6 | 9,907 | 0 WORSE, 42 better, 9,958 unchanged |
| `b96b0e9` | 9,915 | 11 | 74 | 0 | 657,657 / 657,961 | 19,642 / 1 / 6 | 9,909 | 0 WORSE, 2 better, 9,998 unchanged |
| **`a213a83`** | **9,921** | **5** | **74** | **0** | **657,788 / 657,961** | **19,646 / 1 / 6** | **9,915** | 0 WORSE, 6 better, 9,994 unchanged |

\* Every WORSE game is a recording that the merge's own Python rules correction made unreplayable (python_error), checked game by game in its message:
- `4b385be`: Look What You've Done's catalog correction.
- `2204038`: decision 5, corpus-r1/c06319.
- `9a6b7fb`: "If you do" needs a real ready.

The segment totals fall only by those games, which are no longer compared.

Checkpoint 1's own numbers were on the old corpora (`corpus-1`: 10,626 of 11,428 identical; `corpus-2`: 9,301 of 10,000). Those corpora were recorded before the B1-B3 corrections, so they are not a like-for-like trend; `b9707ce` started the regenerated ones.

### 6. Position-loader check

The bot comparisons and v4 judging read positions through the guest protocol. The check walks recorded games. At every free-move decision it sends the referee's `decide` message to `lorcana-guest`, which rebuilds the position. It then compares the rebuilt position's legal moves with Python's.

```
python3 -B -m planner.loader_check --runs planner/runs/corpus-r1 planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge --games 300 --bin engine-rs/target/release/lorcana-guest --workers 4 --out planner/runs/loader-check-a213a83
```

Result: 984 games, **0 decisions checked**, 0 differences, **984 problems**, in 0.1 minutes (log `planner/runs/checkpoint2-a213a83/loader-check.log`). This is a harness gap, not a loader result (KNOWN-ISSUES E10):
- 901 of the 984 failed with "replay does not reproduce the recorded game". The other 83 failed earlier in the replay (IndexError, "wrong player to act") and are among the 93 problems below.
- `loader_check.py` replays each recording with `planner/guest_judge.py` `replay`. That requires the replay digest to equal the recorded `replay_sha256`.
- The digest hashes the whole trace, whose setup entry names the catalog in use, and the catalog changed in `4b385be`.
- `planner/lockstep.py` accepts the recorded catalog (`RECORDED_CATALOGS`, `catalog_digest`), while every move and event must still reproduce. `guest_judge.replay` doesn't.

The check was therefore also run with lockstep's rule, through a wrapper. The wrapper runs `planner.loader_check` unchanged except for that replay check, and edits no file:

```
python3 -B planner/runs/checkpoint2-a213a83/loader_check_recorded_catalog.py --runs planner/runs/corpus-r1 planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge --games 300 --bin engine-rs/target/release/lorcana-guest --workers 4 --out planner/runs/loader-check-a213a83-recorded-catalog
```

| Build | Corpus | Games | Decisions | Legal-move differences | Problems (Python can't replay the recording) |
|---|---|---:|---:|---|---:|
| Checkpoint 1, `9dcbeed` (`loader-check-9dcbeed`) | corpus-1 + 3 guest runs | 984 | 65,570 | 4, in 3 decisions and 2 games: Stand Out sing 3, Sun Yee - Red Panda Spirit shift 1 | 0 |
| Baseline `b9707ce` (`loader-check-b9707ce`) | corpus-r1 + 3 guest runs | 984 | 58,787 | 7, in 6 decisions and 2 games: Pluto - Determined Defender shift 4, Stand Out sing 3 | 92 |
| `a213a83`, plain command (`loader-check-a213a83`) | the same | 984 | 0 | none checked | 984 |
| **`a213a83`, recorded-catalog replay** (`loader-check-a213a83-recorded-catalog`) | the same | 984 | **58,678** | **4, in 4 decisions and 1 game: Pluto - Determined Defender shift 4** | 93 |

Both commands are as run; their `--out` folders are the evidence. To run them again, give a fresh `--out`, for example `planner/runs/loader-check-a213a83-rerun`.

- **Stand Out's 3 differences are gone.** Its game, corpus-r1/c09590, is in the sample and shows none now.
- **Pluto - Determined Defender's 4 differences remain** (KNOWN-ISSUES D14).
  - Where: corpus-r1/c09895, seat 1, turn 12, decisions 24 to 27, tag `history`.
  - What: the referee offers Pluto's Shift with Pluto entering play exerted (Bodyguard), and the rebuilt position doesn't.
  - Lockstep replays that same game to the end with equal move lists (71 of 71 segments), so the engine offers the move when it plays from the start. The gap is in rebuilding the position.
  - It was already there at `b9707ce`; it is not diagnosed further here.
- **The 93 problems** are games the corrected Python engine can't replay. Each of them is python_error in `lockstep-a213a83` too (checked game by game).
  - 92 were problems at `b9707ce` too.
  - The new one, corpus-r1/c06294, is one of the 44 games `9a6b7fb` made unreplayable.
  - 109 fewer decisions are checked than at `b9707ce`, most likely because that game drops out.
- **Different corpora:** the checkpoint 1 row is on the old corpus-1, so its decision count isn't comparable.
- **What the loader rebuilds:** used limited abilities, this turn's history and timed effects (checkpoint 1's fix, 439 to 4 differences), plus damage barriers, timed classifications and singing bonuses. `crates/guest/tests/loader.rs` (13 tests) pins each.
- **What it doesn't rebuild yet** is in KNOWN-ISSUES D10, D11 and D14.

`TESTED-2026-11-18.md` section 6 gives these results too (regenerated at the docs commit).

## Which cards and conditions were actually tested

The full account is `TESTED-2026-11-18.md`; `SCENARIO-CHECK-2026-11-18.md` covers the scenario check. "Tested" has two meanings there, kept apart:
- **Matched in lockstep:** Rust reproduced Python's exact position after a recorded segment and offered exactly Python's moves. That says the two engines agree, not that either follows the rules.
- **Pinned by a test:** a unit test checks a stated condition, which is a rules result where it cites a rule or a recorded decision.

**Lockstep, both corpora.**
- All 1,227 Core cards took part in at least one matched segment, in each corpus. No card was reached only after a divergence.
- That count is coarse. Checked against what each card can do, these were never matched:
  - triggered abilities of 8 cards never resolved;
  - HeiHei - At the Crosswalk's activated ability was never used;
  - People Gonna Come Here was never sung;
  - 2 Shift cards were never shifted, and 7 of the 9 `shift_mode` variant Shifts never happened;
  - 9 characters never quested (all Reckless) and 6 never challenged;
  - 46 characters never moved to a location, and 274 never sang;
  - Look What You've Done was only ever inked.
- `TESTED-2026-11-18.md` section 1 names them and the tests that cover them instead; Appendix A has every card's roles in both corpora.

**Rust tests.**
- The 459 tests name 475 distinct cards, 456 of them Core.
- `lockstep_fixes.rs` has 358: 138 from checkpoint 1 and 220 added by the merges. Section 2 groups them by mechanism, each with the card under test, the rules it cites and the commit that added it:

| Family | Tests |
|---|---:|
| Costs and payments | 43 |
| Challenges and damage | 48 |
| Keywords | 32 |
| Triggers and the bag | 43 |
| Zones and moves | 56 |
| Reveal and look | 2 |
| Play from other zones | 20 |
| Singing | 12 |
| Locations | 24 |
| Timed effects | 28 |
| Position loader | 1 |
| Other choices, targets, conditions and statics | 49 |

- Four checkpoint 1 tests were replaced in `b9707ce` when decision 1 made [A] a cost. Their successors are named in section 2.

**Python audit tests.** The 1,769 tests cover all 1,227 Core cards and their 1,600 printed abilities:
- 1,293 abilities are pinned by a behaviour test.
- 276 are pinned only by printed-data checks, almost all of them keywords; the keyword pass pins 213 of its 228 cases.
- 31 have no test.
- 1,008 cards have at least one ability pinned, and 877 have all of theirs pinned.

**Conditions by mechanism family.** These are the audit's counts of printed abilities by what their text does. They are a pattern view, not a ruling; `TESTED-2026-11-18.md` section 6 has each family's pinned conditions, what rests on lockstep only and what is known untested.

| Family | Abilities | Pinned by a behaviour test | Python broke the rules or unclear | Not run |
|---|---:|---:|---:|---:|
| Costs and payments | 326 | 290 | 5 | 55 |
| Challenges and damage | 514 | 442 | 12 | 66 |
| Keywords | 567 | 321 | 3 | 220 |
| Triggers | 590 | 588 | 19 | 0 |
| Zones and moves | 581 | 562 | 8 | 37 |
| Reveal and look | 82 | 82 | 3 | 0 |
| Play from other zones | 91 | 90 | 2 | 0 |
| Singing | 157 | 130 | 4 | 30 |
| Locations | 153 | 151 | 5 | 1 |
| Timed effects | 399 | 380 | 17 | 21 |

**Rust scenario check.** This is an unmerged tool, run at main `9c499f0` and not rerun since; its evidence, with the Python copy it ran with, is copied to `planner/runs/scenario-parity-9c499f0/`.
- It replayed each of the 1,769 audit scenarios in Rust: 1,618 gave Python's result, 5 were partly compared, 54 differ and 92 read only card data.
- 35 cards have a scenario that differs. KNOWN-ISSUES E06 lists the ones still open at `a213a83`.

**Passing tests that pin a behaviour a recorded decision rejects.** Each must change in the same commit as its engine fix. Since the docs commit the five audit tests among them carry a one-line comment saying so; the Rust and lab-root tests don't (KNOWN-ISSUES H07):
- Decision 6: audit tests for Belle - Reflective Writer, Mike Wazowski - Heroic Climber and Monterey Jack - Watchful Ranger.
- Decision 4: Mamá Imelda, in test_audit_18 and in Rust's `mama_imelda_puts_three_discard_cards_on_the_bottom_or_leaves`.
- Decision 10: Rust's `aladdin_and_genie_put_cards_on_the_bottom_and_draw_one_more`, and the lab's `test_zone_rules.py` `test_6_1_3_accepting_zero_cards_differs_from_declining_may`.
- Decision 2: the lab's `test_zone_rules.py` `test_6_1_5_empty_all_under_transfer_completes_but_declining_may_does_not` (a synthetic card with ANOTHER CHANCE's text).
- Not a recorded decision: Moana - Of Motunui's audit test pins the set 1 printing, though 1.1.5 makes the current text govern.

## Rules decisions and open questions

The rules decisions are in `RULES-DECISIONS.md`: decision 1 is its section 1, decisions 2 to 10 are sections 6 to 14, and the three the docs correction recorded are sections 15 to 17, each with the card text, the rules quoted, the decision and each engine's status. `RULES-CHECK-2026-11-17.md` opens with its status at checkpoint 2.

| # | Decision | Rules | At `a213a83` |
|---|---|---|---|
| 1 | "Once during your turn, you may [A] to [B]" is an activated ability whose [A] is a cost, payable in full | 1.6.1, 1.6.1.2, 1.5.2, 4.4.3.4 | Implemented in both engines (`b9707ce`, `6fddf00`) |
| 2 | Graveyard of Christmas Future - Lonely Resting Place with nothing under it: [A] didn't happen, so it isn't banished | 6.1.5.1, 6.1.1 | **Not implemented**: both engines banish it (A05) |
| 3 | Morgana Macawber - Reformed Spellcaster donates damage too | 6.1.2, 6.1.6; RULES_OPEN_QUESTIONS §3 | Implemented (no change needed). Her own-donor case is pinned in Python only, on a synthetic card with her exact text (`test_other_referents.py`); no Rust pin and no pin with the real card |
| 4 | "Choose one": a mode that can be done in part can be chosen; one that can't be done at all can't | 6.1.5.2, 1.2.3 | **Not implemented**, in either case. Mamá Imelda - No-Nonsense Ancestor, a mode done in part: both engines banish her (A08), and unmerged audit-choose-one-modes calls the case open. Little John - Sir Reginald's Hero mode with no Hero, a mode that can't be done at all: both engines offer it (A09); that branch stops offering it |
| 5 | The amount of damage dealt is the total after modifiers; a total of 0 still counts as dealt | 1.9.2.1, 4.6.6.1-4.6.6.2, 1.9.4.3 Example B, 8.8.1, 1.9.5 | Implemented (`2204038`): TRIPLE SHOT uses the amount after Resist. `references/RULES_OPEN_QUESTIONS.md` §1 now carries a correction note |
| 6 | "Otherwise" after a declined "may" takes the Otherwise branch | official Prophetic Vision Q&A (`references/attack-of-the-vine-set-notes.txt`) | Implemented for Prophetic Vision, Let's Get Dangerous, Fairy Godmother - Magical Benefactor. **Not** for Abby Park - Intense Fan and five look-alikes (A11), nor Charles Muntz - Obsessive Explorer (A12). B5, B5a, B5b resolved |
| 7 | Both combatants banished by one game state check leave play together | 1.8.1.4, 1.8.4, 7.4.3 | Implemented (`02df882`). B17 reads decided; the test `b17_open_question_…` and a `game_state_check` comment still say "open" |
| 8 | "Whenever you pay 2 ⬡ or less to play a card" counts the total ink paid after modifiers; a sung or free play (0 paid) triggers it | official Wilds Unknown release notes Q&A | Implemented in both engines, except a Rust gap: an action played for free from a reveal (A30). The 0-paid case isn't pinned by a test. Both engines also let the three cards see their own play (A31; fix on unmerged audit-own-play-triggers). The notes are not pinned in `references/` (H01, needs Alex's OK) |
| 9 | "All cards in your inkwell are exerted" is true with an empty inkwell | the glossary "condition", 6.1.15, 5.1.2.4; the rules' own "all" conditions (4.5.3, 3.2.3.2, 4.6.7) | **Not implemented in Rust**: Rust false, Python true on main; the fix is on unmerged audit-condition-checks (A45). Listed as open at first; the docs correction records the decision (§13) |
| 10 | Aladdin & Genie - Mischievous Pals putting 0 cards isn't doing [A], so nothing is drawn | 6.1.1, 6.1.5.1 Example B | **Not implemented**: both engines draw 1 (A06) |

Recorded at the docs correction, the docs-only commit after the docs commit:

| § | Decision | Rules | At `a213a83` |
|---|---|---|---|
| 15 | Boost with an empty deck can be used, puts nothing under and doesn't use up its once | decision 1, 4.4.4, 1.2.3, 6.1.1, 6.1.13.2 | **Not implemented**: Rust never offers it, Python spends the once (A27) |
| 16 | Raksha - Fearless Mother's discount on a move that already costs 0 doesn't use up her once | 1.5.4, 4.7.3.3, 6.1.1, 6.1.13.2 | **Not implemented**: both engines spend it (A28) |
| 17 | A character I'm Never Not by Your Side removes damage from isn't "chosen", so Tod - Knows All the Tricks doesn't ready | the glossary "requirement", 6.1.3.1 Example A, 6.7.3, 8.15.2; 4.7.1 for moves | **Not implemented**: both engines record every pick as chosen; the fix is on unmerged audit-chosen-records (A44) |

**Open questions.** The texts on each side are in RULES-CHECK and KNOWN-ISSUES (b), which has 12 (B01 to B13 there; B09 is not used). The B numbers below are RULES-CHECK's unless they say KNOWN-ISSUES.
- The three the merges left: B15 (is the damage replacement not chosen used up?), B20a (who orders a stack put on a deck without "in any order") and B29 (is "can't gain" checked at the grant, or for as long as it lasts?).
- Rule 8.1.2 against "while" statics, B34 (a) to (c). In (c) the engines differ.
- B36 and B37, which no Core card can show.
- Two opposing John Smiths and an "up to N" choice.
- A declined first "you may reveal", which audit tests pin as current behaviour.
- Whether the card shifted onto leaves play.
- Hamish, Hubert & Harris's singular names.

**Four items decided at the docs correction.** The docs commit had counted Boost with an empty deck, Raksha's discount and the I'm Never Not by Your Side question as open questions (KNOWN-ISSUES B14 to B16), because none was among the ten recorded decisions and RULES-CHECK called them open, and it kept decision 9 open (B09), as checkpoint 2's list recorded it. Whether a question is open depends on the rules text, and the text decides all four, as the round-7 planning pass and the main session's note for the handover docs had read it. The docs correction records them in RULES-DECISIONS (§13 and §15 to §17) and RULES-CHECK, and KNOWN-ISSUES counts them as card issues: A27, A28 and A44 again, and A45 for decision 9. The card-issue count is 45.

## Remaining known issues

The full list is `KNOWN-ISSUES-2026-11-18.md`, with the same 112 items in `known-issues-2026-11-18.json`. Every item was rechecked at `a213a83` and gives its evidence in the project.

| Section | Items |
|---|---:|
| (a) Core cards that don't yet do what their text says | 45 |
| (b) Open rules questions | 12 |
| (c) Unmerged branches and what each would fix | 9 |
| (d) Engine limits that aren't one card | 14 |
| (e) Harness and tooling limits | 10 |
| (f) The remaining lockstep games, by cause | 8 |
| (g) Performance | 6 |
| (h) Process notes | 8 |
| **All** | **112** |

The main ones:
- **(a), 45 items on 80 cards: 23 wrong in both engines, 21 in Rust only, 1 in Python only. 20 are fixed on an unmerged branch.** Examples:
  - Rust stubs: `Pred::UniqueName => true` (Ariel - Collector of Oddities, Spyglass Hat) and Jukebox, which never triggers.
  - Six cards compiled from their oldest printing, where 1.1.5 makes the current text official (A17).
  - Card programs that differ from the printed text (A01, A19-A23).
  - The decisions not yet implemented (A05, A06, A08, A09's Little John case, A11, A12, A30, and the docs correction's A27, A28, A44 and A45).
- **(d)** Rust engine limits:
  - slot identity for cards in play (D05) and outside play (D04);
  - fixed capacities that change a game silently when exceeded (D07);
  - Sing Together offers at most 512 groups (D06);
  - Duo and Combo Shift carry-overs (D02);
  - the position loader's remaining gaps (D10, D11, D14).
- **(e)** Harness limits:
  - the lockstep search budget (E02, the 7 diverged games);
  - no per-game timeout in `planner/lockstep.py` (E04);
  - the corpora were recorded under rules corrected since (E07, the 334 python_error games);
  - the scenario tool is unmerged (E06). Its Python driver (`tool/scenario_parity.py`, sha256 `273e8e25…`) and the Python copy it ran with (`py-scenario/`) are evidence in `planner/runs/scenario-parity-9c499f0/`;
  - the plain loader check can't replay a recording made with the old catalog (E10).
- **(g)** Random-playout speed has not been measured since `9c499f0` (G01).
- **(h)** Process notes:
  - the Wilds Unknown and Hyperia City release notes are not pinned in `references/` (H01, H02);
  - material that existed only in the scratchpad (H03; most of it is now copied into the project);
  - a patch leftover, `test_resolution.py.orig`, in the lab root (H04);
  - a flaky test in another session's file (H05).

**Found in the final checks, now in KNOWN-ISSUES:**
1. **The loader check, and judging of recorded games, can't replay a recording made with the old catalog** (E10).
   - `planner/guest_judge.py` `replay` has no `RECORDED_CATALOGS` rule. The plain loader-check command therefore checks no decision (section 6 above).
   - v4 judging uses the same function, so judging recorded games after `4b385be` would hit the same wall.
   - The fix is a harness change for a later pass: give `guest_judge.replay` lockstep's rule.
2. **Pluto - Determined Defender's exerted Shift is missing from a rebuilt position** (D14; corpus-r1/c09895, section 6 above). It is a loader gap, undiagnosed.
3. **Documents.**
   - A review of these documents found errors; the docs commit corrected them, and `TESTED-2026-11-18.md` was regenerated with the final checks' loader check and Python runs.
   - The rules-document update of this checkpoint put decisions 2 to 10 in RULES-DECISIONS, a correction note in RULES_OPEN_QUESTIONS §1, and status lines in RULES-CHECK. KNOWN-ISSUES H07 now lists only what still needs a test or code change: the `b17_open_question_…` test name, the `game_state_check` comment, the audit docstrings, and the Rust and lab-root tests that pin a rejected result without saying so.
   - `PARITY.md`'s row on Pongo - Determined Father and Rapunzel - Escaping the Tower, in its "Checkpoint 1: legal moves" fixes table, predates decision 1. A pointer is added in its merged-build checkpoint section.
   - `TESTED-2026-11-17.md` keeps the pre-`b9707ce` Pongo test names: it describes checkpoint 1, and now says so at its top.

**Unmerged branches, left untouched as decided.** All are in `engine-rs`, with their worktrees in the scratchpad (`wt4/`, `wt5/`):

| Branch | Head | Cut from | Behind main | Would fix |
|---|---|---|---:|---|
| audit-card-names | `efcc3fe` | `6fddf00` | 17 | A02, A03, A04 |
| audit-choose-one-modes | `659ebd3` | `6fddf00` | 17 | A09 in part, A10 |
| audit-chosen-records | `4eb81c8` | `6fddf00` | 17 | A44 |
| audit-condition-checks | `2d02037` | `6fddf00` | 17 | A43, A45 |
| audit-own-play-triggers | `931006e` | `6fddf00` | 17 | A31 |
| audit-program-mismatches | `d0f1583` | `6fddf00` | 17 | A01, A19-A24 |
| audit-ready-riders | `18f4870` | `6fddf00` | 17 | A18 |
| audit-rule-kinds | `8a4b0ad` | `6fddf00` | 17 | A36, A37, A38, D11 |
| tool-scenario-parity | `bb5f05e` | `9c499f0` | 4 | the scenario check (a tool) |

- KNOWN-ISSUES (c) gives each branch's trial-merge conflicts at `a213a83`. Every audit branch conflicts, up to 24 hunks (audit-program-mismatches); tool-scenario-parity merges cleanly. Several also need their recipes updated to what main now does.
- Their Python halves existed only in the scratchpad. They are copied, byte for byte and unapplied, to `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/`, with the sha256 values KNOWN-ISSUES H03 gives.
- **The next round is approved.** Alex approved it: fix what is left in order of how often each issue comes up. The main session measures the frequencies on about 100,000 Rust self-play games played on the handover commit (engine `a213a83`). Every issue that touches more than 1 game in 1,000 gets fixed, the rest get listed, and each fix is merged as soon as it passes review.

## Broader coverage gaps and new features (not part of this checkpoint)

None of this was started. The next round is approved (above): what is left is fixed in order of how often each issue comes up, so the measured frequencies, not this list's order, set the order of the work. Item 9 waits for Alex to say when.
1. **The next rules round:**
   - implement decisions 2, 4, 6 (Abby Park's group and Charles Muntz) and 10, decision 8's Rust gap, and the docs correction's Boost and Raksha decisions (RULES-DECISIONS §15 and §16; A27, A28);
   - merge or redo the 8 audit branches (20 card issues, decision 9's A45 and §17's A44 among them);
   - pin the release notes Alex approves (H01, H02);
   - rename the `b17_open_question_…` test, fix the `game_state_check` comment, and make the tests that pin a rejected result say so or change with their fixes (H07);
   - then re-record the corpora under the corrected rules (E07).
2. **Lockstep coverage gaps:** the roles listed under "Which cards and conditions were actually tested" (abilities never resolved, cards never shifted, sung, moved, quested or challenged in a matched segment), by targeted tests or corpora that reach them.
3. **The scenario check:** merge tool-scenario-parity with its Python driver, which is now only in `planner/runs/scenario-parity-9c499f0/tool/`, and rerun it at the current main.
4. **The position loader:**
   - the harness fix for recorded catalogs (E10);
   - Pluto - Determined Defender's exerted Shift in a rebuilt position (D14);
   - granted triggered abilities, pending next-entry rows, play permissions and ink allowance rows, floating triggers and positions in the middle of a resolution (D10);
   - the revealed deck top dealt twice (D11);
   - a corpus-wide comparison of outcomes from loaded positions (E08).
5. **Engine limits:** slot identity (D04, D05), fixed capacities (D07), one-singer-at-a-time Sing Together (D06), Duo carry-overs (D02) and the `Move::Activate` numbering (D09).
6. **Harness:** a larger or smarter lockstep search budget (E02), a per-game timeout (E04) and `compare_lockstep.py`'s rust_exited counting (E03).
7. **Performance:** a random-playout benchmark in the repository (G01), and the cheap fixes in G03-G06.
8. **Moving fully from Python to Rust:** a C ABI and a benchmark (PARITY checkpoint 3), then v4's turn search and board score in Rust (PARITY checkpoint 4).
9. **Resuming bot comparisons and v4 judging, when Alex says so:**
   - a short smoke test of the black-box guest against the protocol fields added since checkpoint 1 (E09: `turn_history` `by_owner`);
   - the `guest_judge.replay` fix above.

## Process note

**Merging each fix as soon as it passes review would avoid a pile-up of conflicts.**
- All 17 fix branches were cut from `6fddf00` and worked on in parallel. They were merged one at a time onto a main that moved with every merge.
- Each merge had to reconcile its branch with everything merged before it: conflicts, duplicate mechanisms to drop, and tests appended at the same place in `lockstep_fixes.rs`. Each then reran both corpora and a per-game union check.
- The 16 merges after `474c836` were committed between 06:44 and 13:32 EST, 15 to 47 minutes apart (median 27, mean 27.2). That is the spacing of the commits, which covers each merge's reconciliation, reruns and checks together; how long each part took, and how much of it the conflicts caused, was not measured.
- The 8 audit branches show where that leads. They are now 17 commits behind main and conflict in trial merges in up to 24 hunks.
- The approved next round merges each fix as soon as it passes review.

## Blockers

None for this build.

Waiting on Alex, none of which blocks what was finished here:
- pinning the downloaded Wilds Unknown release notes in `references/` (H01);
- when to resume bot comparisons and v4 judging.
