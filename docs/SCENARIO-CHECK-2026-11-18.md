# Rust scenario check (unmerged tool, results at main 9c499f0)

## What this document is

This document checks the Rust engine against every position the checkpoint 2 rules audit's tests reach. Everything under "The tool's report" is that tool's own report (`SUMMARY.md`), copied unchanged. This header says what the report is, which commits it ran on, where its evidence now lives, and what it cannot see.

**What it does.**
- It records each of the 1,769 audit, keyword and re-audit tests (now in the lab suite as `audit_tests/`) as Python runs it.
- It loads every free-move position a test reaches into the Rust engine, or replays to it.
- It compares the position and the moves offered.
- It replays each segment and compares its end field by field.
- It compares the full set of positions each segment can reach, in both directions.

It answers one question: does Rust do what Python does on these scenarios?

**Which commits.**
- **Rust:** the binary `scenario_parity`, built from branch `tool-scenario-parity`, commit `bb5f05e`. That is one commit on top of main `9c499f0`, adding `crates/engine/src/bin/scenario_parity.rs`, `crates/engine/src/scenario_exact.rs`, 3 lines in `game.rs` and `docs/SCENARIO-PARITY.md`. The binary's sha256 is `7e723a88a133e39cbcfc225d5dda179eb18dce886f65370fedb16cee9af11437` (`bins/README.md`: rebuilding the worktree gives the same bytes).
- **Python:** the lab's Python as it was at main `9c499f0`, plus the driver `planner/scenario_parity.py` (sha256 `273e8e25b87f3d8f78e1c237ca315294d9e525935c07abe804c33a1df7e3fd5b`). How that copy was made is in `tool/BASE.md`.
- **When:** 2026-11-18, about 11:39 to 11:45 EST.
- **Not re-run at `a213a83`:** main has moved four merges since: `8d81a3a`, `36368d3`, `b96b0e9`, `a213a83`.

**The tool is not merged.** Branch `tool-scenario-parity` is left untouched and is listed as a known issue. Its Python driver is not in the lab's `planner/`; the only copies in the project are the evidence copies below (the driver, and the whole Python copy it ran with). Merging the tool, and re-running it at the current main, would be a separate pass.

**Where the evidence is.** Everything the report cites is copied byte for byte into the project, except the six built binaries and the branch's worktree. Its own files are in `planner/runs/scenario-parity-9c499f0/`:
- the report: `SUMMARY.md`;
- the results: `results.jsonl`, `differences.jsonl`, `groups.json`, `record.json`;
- the five negative controls (`negative-*.json`), with their logs;
- the positive control: `positive/`;
- the recorded Python traces: `traces/`;
- the Rust outputs: `rust*/`;
- `bins/` (`README.md`, `plant.py`, the planted diffs; not the binaries);
- `tool/` (the driver, the Python copy's `BASE.md`, `SHA256SUMS` and `COMMIT`);
- `py-scenario/`: the Python copy itself, the lab's Python at main `9c499f0` plus the driver (copied at the checkpoint 2 docs commit; its own `SHA256SUMS`, the same file as `tool/SHA256SUMS`, lists 144 `.py` files, all OK);
- a `SHA256SUMS` over the folder.

What a repeat would still need: the driver names the scratchpad in its `SCRATCH` constant and reads the original audit, keyword and re-audit test files from there (`r5/audit-tests`, `r6/keyword-tests`, `r6/reaudit-tests`). Those originals are copied to `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-tests-originals/` (they match `audit_tests/data/originals.sha256`). So a repeat needs that constant pointed there and the six binaries rebuilt from branch `tool-scenario-parity` (`bb5f05e`; `bins/README.md` says how, for the planted ones too). It has not been repeated.

The report's own paths point into the session scratchpad, which will be cleared. Read them as follows:
- `…/r7/scenario-parity/<file>` is now `planner/runs/scenario-parity-9c499f0/<file>`.
- `…/r7/py-scenario` is now `planner/runs/scenario-parity-9c499f0/py-scenario/` (its file hashes are also in `tool/SHA256SUMS`, and its driver is also `tool/scenario_parity.py`).
- `…/wt5/scenario-parity` was a worktree of branch `tool-scenario-parity` (not copied; the branch is in the repository).
- `…/r7/cons/audit-merge-notes.md` is now `planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/cons/audit-merge-notes.md`.
- `…/r5/audit-notes`, `r6/keyword-notes` and `r6/reaudit-notes` are now `audit_tests/data/`.
- `…/r5/audit-tests`, `r6/keyword-tests` and `r6/reaudit-tests` are now `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-tests-originals/` (`audit_tests/` holds the moved copies, with path and import changes).

## What it cannot see

- **Agreement is not the rules.** "Same" means the engines agree. Where both share an error, the scenario still reads "same". Where a binding rules decision says both engines must change, agreement is expected until the fix lands (the report's "Rules decisions these results touch").
- **The tool's own limits**, stated at the end of the report:
  - Choices inside a segment are not compared one for one.
  - Hidden turn state (timed effects, used abilities, this turn's history) is compared only through what it changes.
  - The view leaves out some fields.
  - Option strings collapse variants that one engine lists separately.
  - Positions in the middle of a resolution, and timed rows the loader has no row for, are not loaded.
  - Loaded positions use the referee's rows.
  - Random results are compared pooled.
  - Outcome listings stop at 3,000 Python or 60,000 Rust positions.
  - Only what the tests reach is checked.
- **92 tests compare nothing.** They read only card data or the catalog.
- **The results are at `9c499f0`.** The four later merges changed some of the mechanisms behind the differences. Their commit messages or new tests name the card of the groups below. A name is not a fix: `8d81a3a` names Jukebox, Ariel - Collector of Oddities and Spyglass Hat only to record that their name checks are stubs.

  - Jukebox — ON REPEAT (16 differences): `8d81a3a`
  - John Silver - Alien Pirate — PICK YOUR FIGHTS (7 differences): `36368d3`
  - Hana's Inkcaster — REJUVENATING FLOURISH (17 differences): `36368d3`
  - Ancestral Guitar — FROM THE HEART (10 differences): `36368d3`, `a213a83`
  - Mickey Mouse - Best in Town — HOT DOG! (10 differences): `b96b0e9`
  - Baymax - Amped Up — SUPERCHARGE (6 differences): `8d81a3a`, `36368d3`, `b96b0e9`
  - People Gonna Come Here — (song effect) (6 differences): `a213a83`
  - Powhatan's Staff — STEP FORWARD (6 differences): `36368d3`
  - Ariel - Collector of Oddities — ONE OF A KIND (4 differences): `8d81a3a`
  - Atlantica - Concert Hall — UNDERWATER ACOUSTICS (4 differences): `a213a83`
  - Aurora - Dreaming Guardian — PROTECTIVE EMBRACE (4 differences): `36368d3`
  - Carl's House - Flying High — MOVING DAY (4 differences): `8d81a3a`
  - This Growing Pressure — (song action) Chosen opposing character can't challenge and must quest during their next turn if able. Draw a card. (4 differences): `36368d3`
  - Bunch of Balloons — OUT OF SIGHT (3 differences): `36368d3`
  - Never Too Far Apart — (song effect) (3 differences): `36368d3`
  - One Last Hope — (song effect) (2 differences): `36368d3`
  - Spyglass Hat — HAT COUTURE (2 differences): `8d81a3a`
  - Winterspell — Action effect (1 difference): `36368d3`

  Whether each difference is gone has not been measured; only a re-run of the tool at the current main would say. Some are known still open on main: Rust's name predicates for Jukebox, Ariel - Collector of Oddities and Spyglass Hat are stubs (`lab_exec.rs`: `Pred::NameInDiscard => false`, `Pred::UniqueName => true`). So are The Leviathan - Guardian of Atlantis's choice, Boost with an empty deck, and Aladdin & Genie - Mischievous Pals's bottom-card order.
- **How it is summarised elsewhere.** `TESTED-2026-11-18.md` section 5 counts these results by test kind and by card type.

---

## The tool's report

Below is `planner/runs/scenario-parity-9c499f0/SUMMARY.md`, byte for byte, its own headings included. It is sha256 `75ac1ecad032f661207e70b49f6cef5d4369b6e75ea886aaa418b1ab35ecc99f`, the same file as the scratchpad original.

# Scenario parity: the Rust engine on every audit scenario

Generated by `planner/scenario_parity.py` (Python copy `r7/py-scenario`) with the Rust binary `scenario_parity` (branch `tool-scenario-parity`).
Rust commit bb5f05e (branch `tool-scenario-parity`, on main 9c499f0); binary `/private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/wt5/scenario-parity/target/release/scenario_parity`.
Python: `/private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/r7/py-scenario` (the lab's Python at main 9c499f0; `BASE.md` says how it was made).

## Counts

- Tests: 1769 (test_audit: 1542, test_keywords: 217, test_reaudit: 10).
- Status: same 1618, partial 5, differs 54, not_loadable 92, error 0.
  - `same`: no difference, every check compared and every Python decision inside a compared segment.
  - `partial`: no difference, but something the test does was not compared (a check skipped, a decision outside every compared segment, or a random segment that matched only with deck, hand and discard pooled); the reasons are below.
  - `differs`: at least one difference. `not_loadable`: nothing could be compared.
- Checks compared: 6792 positions (view and offered moves), 3547 segments (a free move and the test's choices after it, end position field by field), 3707 outcome sets (every position Python's first move can lead to, both directions), 188 partial segments (a test that stops in the middle of a resolution).
- Python decisions (`step` calls the tests make): 7111. Inside a compared segment: 7089 (each decision counted once, however many segments share it); inside one that matched: 6979.
- Difference rows (`differences.jsonl`, one per field): 244; 9 of them are a loaded position right after a failed segment, usually the same cause seen again (`follow_on`).
- On the Python copy (separate information: the parity check compares the engines whatever the test asserts):
  - differs / Python test pass: 54
  - not_loadable / Python test pass: 92
  - partial / Python test pass: 5
  - same / Python test fail: 1
  - same / Python test pass: 1617
  - Python fail: `test_keywords_3.ResistKeyword.test_1_9_5_damage_reduced_to_zero_is_still_dealt`: AssertionError: Lists differ: [(0, 0), (0, 0)] != [(2, 0), (2, 0)]
  - `test_keywords_3.ResistKeyword.test_1_9_5_damage_reduced_to_zero_is_still_dealt` is a stale test, not an engine fault: it expects each `damage_dealt` history row to say (amount 2, taken 0) after Resist 2, but by binding decision 5 the amount dealt is the total after damage modifiers (1.9.2.1, 4.6.6.1-4.6.6.2, 1.9.4.3 Example B, 8.8.1), so 0; 1.9.5 only keeps a total of 0 counting as dealt, which is why STEADY AIM still triggers (the test's other checks). Both engines record 0.

## Differences by card and ability

Cards and abilities come from the audit notes (`r5/audit-notes`, `r6/keyword-notes`, `r6/reaudit-notes`); a test the notes don't name is grouped under its test class. A test that checks several abilities counts under each. The notes say what a test is about, not what caused a difference, so the last column lists the cards the differences themselves name (`cards_in_difference`: the board and cost fields that differ, the moves only one engine offers, the free move and every ability that resolved). **not named** marks a group whose noted card is among none of them: the cause may be another card (Bunch of Balloons: Boost on Scrooge's Counting House with an empty deck; Archimedes - Messenger Owl: Angel - Experiment 624's activation) or the noted card acting on others (Atlantica - Concert Hall: the singers at it), so read those differences before blaming the noted card.

| Card | Ability | Tests | Differences | What differs (kind: field, rows) | Cards the differences name |
|---|---|---|---|---|---|
| Jukebox | ON REPEAT | 4 | 16 | outcomes: outcome (12); view: p0.board[…].ready (4) | abuelita - loving grandmother, keep the ancient ways, abigail & amelia - gossiping geese, jukebox |
| John Silver - Alien Pirate | PICK YOUR FIGHTS | 2 | 7 | outcomes: outcome (5); continuations: example (1); view: p1.board[…].keywords (1) | abigail & amelia - gossiping geese, john silver - alien pirate, abuelita - loving grandmother |
| Arthur - Merlin's Assistant | ARCANE DELIVERIES | 1 | 24 | outcomes: outcome (14); view: p0.board[…].sing (5); loaded_view: p0.board[…].sing (5) | arthur - merlin's assistant, atlantica - concert hall |
| Arthur - Merlin's Assistant | MAGICAL TRAVEL | 1 | 24 | outcomes: outcome (14); view: p0.board[…].sing (5); loaded_view: p0.board[…].sing (5) | arthur - merlin's assistant, atlantica - concert hall |
| Hana's Inkcaster | REJUVENATING FLOURISH | 1 | 17 | outcomes: outcome (15); view: p0.board[…].keywords (2) | hana's inkcaster, hercules - spectral demigod |
| Raksha - Fearless Mother | ON PATROL | 1 | 14 | outcomes: outcome (8); view: p0.board[…].sing (3); loaded_view: p0.board[…].sing (3) | atlantica - concert hall, raksha - fearless mother |
| Alan-a-Dale - Loyal Bard | Singer 4 | 1 | 10 | outcomes: outcome (7); view: p0.board[…].sing (2); view: p0.board[…].lore (1) | abigail & amelia - gossiping geese, alan-a-dale - loyal bard, ancestral guitar, p.j. pete - devoted fan |
| Ancestral Guitar | FROM THE HEART | 1 | 10 | outcomes: outcome (7); view: p0.board[…].sing (2); view: p0.board[…].lore (1) | abigail & amelia - gossiping geese, alan-a-dale - loyal bard, ancestral guitar, p.j. pete - devoted fan |
| Mickey Mouse - Best in Town | HOT DOG! | 1 | 10 | view: p1.cost[…].play (2); outcomes: outcome (2); view: p1.ink (1) | diablo - watchful raven, go go tomago - working late, mickey mouse - best in town |
| Keyword: Singer | 8.1.2 (Singer has no +N, so it doesn't stack), 8.… | 1 | 8 | outcomes: outcome (6); view: p0.board[…].sing (2) | ancestral guitar, mickey mouse - amber champion, mickey mouse - true friend, the queen - regal monarch |
| The Leviathan - Guardian of Atlantis | IT'S A MACHINE! (triggered, when played) | 1 | 7 | outcomes: outcome (4); view: p1.board[…].count (2); view: p1.discard (1) | abigail & amelia - gossiping geese, abigail callaghan - seasoned test pilot, abuelita - loving grandmother, aladdin - p… |
| Anna - Soothing Sister | UNUSUAL TRANSFORMATION | 1 | 6 | outcomes: outcome (2); view: p0.cost[…].shift (1); loaded_view: p0.cost[…].shift (1) | anna - little sister, anna - soothing sister |
| Baymax - Amped Up | SUPERCHARGE | 1 | 6 | outcomes: outcome (2); view: p0.ink (1); view: p0.drops (1) | **not named**: baymax - lab assistant |
| Keyword: 8.1 (general) | 8.1.2 ("the resolving effect that generates the k… | 1 | 6 | outcomes: outcome (4); view: p0.board[…].keywords (2) | begone!, tod - all alone |
| Keyword: Shift | 1.2.1 (Morph - Little Imitator: "You can shift an… | 1 | 6 | loaded_view: p0.cost[…].shift (3); options: options (3) | morph - little imitator, posey - vampire potato, sun yee - red panda spirit, the madrigal family - every generation |
| Keyword: Singer | 8.11.1 (Singer is a keyword ability the character… | 1 | 6 | outcomes: outcome (3); view: p0.board[…].sing (1); view: p0.board[…].lore (1) | ancestral guitar, mickey mouse - true friend, roxanne - powerline fan |
| People Gonna Come Here | (song effect) | 1 | 6 | outcomes: outcome (4); view: p0.board[…].at (1); view: p0.board[…].lore (1) | captain hook - concerned captain, paradise falls - exotic destination, people gonna come here |
| Powhatan's Staff | STEP FORWARD | 1 | 6 | outcomes: outcome (4); view: p0.board[…].keywords (2) | powhatan's staff |
| Keyword: Shift | 8.10.8.5, 8.10.9: Two Temporary cards in one stac… | 1 | 5 | view: p0.board[…].count (2); outcomes: outcome (2); view: p0.hand (1) | meilin lee - popular red panda, meilin lee - superficially obedient, sun yee - red panda spirit |
| Keyword: Singer | 8.11.3, 6.1.13 ('this turn'), card text (Ancestra… | 1 | 5 | outcomes: outcome (3); view: p0.board[…].lore (1); view: p0.board[…].sing (1) | ancestral guitar, max goof - music lover, mickey mouse - true friend |
| Ariel - Collector of Oddities | ONE OF A KIND | 1 | 4 | outcomes: outcome (2); view: p0.deck (1); view: p0.hand (1) | ariel - collector of oddities, detective's badge |
| Atlantica - Concert Hall | UNDERWATER ACOUSTICS | 1 | 4 | loaded_view: p0.board[…].sing (2); options: options (2) | **not named**: angel - siren singer, aurora - regal princess, everyone knows juanita, magnificent, marvelous |
| Aurora - Dreaming Guardian | PROTECTIVE EMBRACE | 1 | 4 | outcomes: outcome (4) | angel - experiment 624, aurora - dreaming guardian |
| Carl's House - Flying High | MOVING DAY | 1 | 4 | outcomes: outcome (2); view: p0.lore (1); view: p0.board[…].at (1) | card soldiers - full deck, carl's house - flying high |
| This Growing Pressure | (song action) Chosen opposing character can't cha… | 1 | 4 | outcomes: outcome (3); view: p1.board[…].keywords (1) | abigail callaghan - seasoned test pilot, abuelita - loving grandmother, this growing pressure |
| Ariel - Curious Traveler | FAMILIAR GROUND | 1 | 3 | outcomes: outcome (2); view: p1.board[…].keywords (1) | angus - mighty horse, ariel - curious traveler |
| Bunch of Balloons | OUT OF SIGHT | 1 | 3 | options: options (3) | **not named**: scrooge's counting house - ebenezer's office |
| Cobra Bubbles - Dedicated Official | AURA OF AUTHORITY | 1 | 3 | outcomes: outcome (2); view: p1.board[…].keywords (1) | abigail callaghan - seasoned test pilot, cobra bubbles - dedicated official |
| Darkwing's Chair Set | SUDDEN SPIN | 1 | 3 | outcomes: outcome (2); continuations: example (1) | darkwing duck - darkwarrior, darkwing's chair set |
| Gaston - Frightful Bully | TOP THAT! | 1 | 3 | outcomes: outcome (2); view: p1.board[…].keywords (1) | diablo - watchful raven, gaston - frightful bully |
| Keyword: Reckless | 8.7, 6.1.13.1 ("during"): Reckless "during their … | 1 | 3 | outcomes: outcome (2); view: p1.board[…].keywords (1) | go go tomago - working late, john silver - alien pirate |
| Keyword: Shift | 8.10.1 with card text "Shift a character from you… | 1 | 3 | view: p0.board[…].count (1); view: p0.board[…].under (1); outcomes: outcome (1) | boo - human child, metamorphosis, sulley & boo - scare buddies, sulley - strategic scarer |
| Keyword: Shift | 8.10.8.5 ("remove all damage from it"), 1.9.2.3: … | 1 | 3 | outcomes: outcome (2); view: p0.lore (1) | grand pabbie - oldest and wisest, grandma wu - fierce red panda |
| Keyword: Sing Together | 8.11.3, 8.12.2, card text (Atlantica - Concert Ha… | 1 | 3 | loaded_view: p0.board[…].sing (2); options: options (1) | aurora - regal princess, under the sea |
| Never Too Far Apart | (song effect) | 1 | 3 | view: p0.deck (1); view: p0.hand (1); view: p0.cost[…].play (1) | alan-a-dale - loyal bard, never too far apart |
| Aladdin & Genie - Mischievous Pals | SLEIGHT OF HAND | 1 | 2 | deck_order: deck order (1); outcomes: outcome (1) | aladdin & genie - mischievous pals |
| Archimedes - Messenger Owl | Rush | 1 | 2 | outcomes: outcome (2) | **not named**: angel - experiment 624 |
| Archimedes - Messenger Owl | THE INDIGNITY! | 1 | 2 | outcomes: outcome (2) | **not named**: angel - experiment 624 |
| Do You Want to Build A Snowman? | Song (cost 3) | 1 | 2 | loaded_view: p0.board[…].sing (1); options: options (1) | big nose - lovesick poet, do you want to build a snowman? |
| Keyword: Boost | 1.5.2, 1.5.3, 4.4.3.4, 4.4.4, 6.1.2, 1.7.7: Boost… | 1 | 2 | options: options (1); first_move: options (1) | gaston - frightful bully |
| Keyword: Shift | 8.10.1, 1.2.1 (card gains a keyword), 6.1.16.2: G… | 1 | 2 | loaded_view: p0.cost[…].shift (1); options: options (1) | anna - making snow plans, anna - soothing sister |
| Keyword: Shift | 8.10.8.2: Universal Shift: onto any character of … | 1 | 2 | loaded_view: p0.cost[…].shift (1); options: options (1) | li shang - valiant leader |
| Keyword: Singer | 8.11.3 and its example ('Ursula ... at ... Atlant… | 1 | 2 | loaded_view: p0.board[…].sing (1); options: options (1) | higitus figitus, ursula - vanessa |
| Keyword: Singer | 8.11.3, 1.2.1 (card text: 'Characters count as ha… | 1 | 2 | loaded_view: p0.board[…].sing (1); options: options (1) | mickey mouse - true friend, what else can i do? |
| Maleficent & Diablo - Evil Incarnate | FOOLS! | 1 | 2 | options: options (1); first_move: options (1) | maleficent & diablo - evil incarnate, maleficent - exultant spellcaster |
| One Last Hope | (song effect) | 1 | 2 | options: options (2) | **not named**: aladdin - prince ali, buzz lightyear - space ranger, koslov - imposing enforcer |
| Spyglass Hat | HAT COUTURE | 1 | 2 | outcomes: outcome (2) | signed contract, spyglass hat, stitch - alien dancer |
| Stitch - Rock Star | ADORING FANS | 1 | 2 | outcomes: outcome (2) | abigail & amelia - gossiping geese, david - protective snowboarder, stitch - rock star |
| Jack-Jack Parr - Incredible Potential | WEIRD THINGS ARE HAPPENING | 1 | 1 | outcomes: outcome (1) | jack-jack parr - incredible potential |
| Keyword: Sing Together | 8.12.1 ("'! a number of your characters with tota… | 1 | 1 | continuations: example (1) | a pirate's life |
| Minnie Mouse - Mrs. Cratchit | A MOTHER'S LOVE | 1 | 1 | options: options (1) | **not named**: ariel - ethereal voice |
| The Queen - Devious Disguise | EVIL SCHEME (triggered, when played) | 1 | 1 | outcomes: outcome (1) | the queen - devious disguise |
| Winterspell | Action effect | 1 | 1 | options: options (1) | **not named**: abigail callaghan - seasoned test pilot, white agony plains - golden lagoon |

### Examples (first two non-outcome differences per group)

- **Jukebox** (ON REPEAT):
  - `JukeboxAndJulieta.test_jukebox_once_per_turn_and_a_declined_use_does_not_spend_it` check 2 segment/view after p0 play hand:Keep the Ancient Ways exerted:False → p0 resolve_action → p0 resolve from:Jukebox target:Abuelita - Loving…: `p0.board[Abuelita - Loving Grandmother].ready` Python true, Rust false
  - `JukeboxAndJulieta.test_jukebox_readies_chosen_character_that_then_cannot_quest` check 2 segment/view after p0 play hand:Keep the Ancient Ways exerted:False → p0 resolve_action → p0 resolve from:Jukebox target:Abuelita - Loving…: `p0.board[Abuelita - Loving Grandmother].ready` Python true, Rust false
- **John Silver - Alien Pirate** (PICK YOUR FIGHTS):
  - `JohnCards.test_john_silver_alien_pirate_play_trigger_respects_ward` check 4 segment/continuations after p0 play hand:John Silver - Alien Pirate exerted:False: `example` Python null, Rust {"active": 0, "players": [{"board": [{"at": null, "card": "John Silve…
  - `JohnCards.test_john_silver_alien_pirate_quest_gives_reckless_during_their_next_turn` check 1 segment/view after p0 quest source:John Silver - Alien Pirate → p0 resolve from:John Silver - Alien Pirate target:Abigail & Amelia - Gossi…: `p1.board[Abigail & Amelia - Gossiping Geese].keywords` Python {}, Rust {"Reckless": 1}
- **Arthur - Merlin's Assistant** (ARCANE DELIVERIES):
  - `AuditBatch01.test_arthur_merlins_assistant_free_move_and_one_drop_per_turn` check 1 segment/view after p0 play hand:Arthur - Merlin's Assistant exerted:False → p0 resolve from:Arthur - Merlin's Assistant → p0 vm_move_locat…: `p0.board[Arthur - Merlin's Assistant].sing` Python 5, Rust 3
  - `AuditBatch01.test_arthur_merlins_assistant_free_move_and_one_drop_per_turn` check 2 position/loaded_view: `p0.board[Arthur - Merlin's Assistant].sing` Python 5, Rust 3
- **Arthur - Merlin's Assistant** (MAGICAL TRAVEL):
  - `AuditBatch01.test_arthur_merlins_assistant_free_move_and_one_drop_per_turn` check 1 segment/view after p0 play hand:Arthur - Merlin's Assistant exerted:False → p0 resolve from:Arthur - Merlin's Assistant → p0 vm_move_locat…: `p0.board[Arthur - Merlin's Assistant].sing` Python 5, Rust 3
  - `AuditBatch01.test_arthur_merlins_assistant_free_move_and_one_drop_per_turn` check 2 position/loaded_view: `p0.board[Arthur - Merlin's Assistant].sing` Python 5, Rust 3
- **Hana's Inkcaster** (REJUVENATING FLOURISH):
  - `AuditBatch12.test_hanas_inkcaster_heal_up_to_2_and_resist_only_with_a_card_under` check 1 segment/view after p0 activate source:Hana's Inkcaster effect:0 → p0 resolve_action target:Hercules - Spectral Demigod amount:0: `p0.board[Hercules - Spectral Demigod].keywords` Python {"Boost": 2, "Resist": 1}, Rust {"Boost": 2}
  - `AuditBatch12.test_hanas_inkcaster_heal_up_to_2_and_resist_only_with_a_card_under` check 5 segment/view after p0 activate source:Hana's Inkcaster effect:0 → p0 resolve_action target:Hercules - Spectral Demigod amount:2: `p0.board[Hercules - Spectral Demigod].keywords` Python {"Boost": 2, "Resist": 1}, Rust {"Boost": 2}
- **Raksha - Fearless Mother** (ON PATROL):
  - `RakshaRama.test_raksha_fearless_mother_on_patrol_pay_1_less_to_move_her_once_during_your_turn` check 1 segment/view after p0 move source:Raksha - Fearless Mother target:Atlantica - Concert Hall: `p0.board[Raksha - Fearless Mother].sing` Python 5, Rust 3
  - `RakshaRama.test_raksha_fearless_mother_on_patrol_pay_1_less_to_move_her_once_during_your_turn` check 2 position/loaded_view: `p0.board[Raksha - Fearless Mother].sing` Python 5, Rust 3
- **Alan-a-Dale - Loyal Bard** (Singer 4):
  - `ItemsAndActivations.test_ancestral_guitar_grants_singer_and_plus2_combining_with_singer` check 1 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Alan-a-Dale - Loyal Bard: `p0.board[Alan-a-Dale - Loyal Bard].sing` Python 6, Rust 4
  - `ItemsAndActivations.test_ancestral_guitar_grants_singer_and_plus2_combining_with_singer` check 4 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Abigail & Amelia - Gossiping Geese: `p0.board[Abigail & Amelia - Gossiping Geese].sing` Python 4, Rust 2
- **Ancestral Guitar** (FROM THE HEART):
  - `ItemsAndActivations.test_ancestral_guitar_grants_singer_and_plus2_combining_with_singer` check 1 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Alan-a-Dale - Loyal Bard: `p0.board[Alan-a-Dale - Loyal Bard].sing` Python 6, Rust 4
  - `ItemsAndActivations.test_ancestral_guitar_grants_singer_and_plus2_combining_with_singer` check 4 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Abigail & Amelia - Gossiping Geese: `p0.board[Abigail & Amelia - Gossiping Geese].sing` Python 4, Rust 2
- **Mickey Mouse - Best in Town** (HOT DOG!):
  - `Audit20Mickey.test_best_in_town_hot_dog_opponents_drop_can_be_replaced_by_their_baymax_supercharge` check 1 segment/view after p0 end → p0 resolve from:Mickey Mouse - Best in Town → p1 vm_ink_drop_replacement source:Baymax - Amped Up: `p1.ink` Python 3, Rust 2
  - `Audit20Mickey.test_best_in_town_hot_dog_opponents_drop_can_be_replaced_by_their_baymax_supercharge` check 1 segment/view after p0 end → p0 resolve from:Mickey Mouse - Best in Town → p1 vm_ink_drop_replacement source:Baymax - Amped Up: `p1.ready_ink` Python 3, Rust 2
- **Keyword: Singer** (8.1.2 (Singer has no +N, so it doesn't stack), 8.11.3 (the …):
  - `Singer.test_8_1_2_singer_instances_dont_stack_but_plus_n_bonuses_add` check 1 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Mickey Mouse - Amber Champion: `p0.board[Mickey Mouse - Amber Champion].sing` Python 10, Rust 8
  - `Singer.test_8_1_2_singer_instances_dont_stack_but_plus_n_bonuses_add` check 4 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Mickey Mouse - True Friend: `p0.board[Mickey Mouse - True Friend].sing` Python 5, Rust 3
- **The Leviathan - Guardian of Atlantis** (IT'S A MACHINE! (triggered, when played)):
  - `OtherCharacters.test_leviathan_may_banish_chosen_opposing_characters_with_total_strength_10_or_less` check 5 segment/view after p0 play hand:The Leviathan - Guardian of Atlantis exerted:False → p0 resolve from:The Leviathan - Guardian of Atlantis …: `p1.discard` Python ["Abigail & Amelia - Gossiping Geese", "Abigail Callaghan - Seasoned …, Rust []
  - `OtherCharacters.test_leviathan_may_banish_chosen_opposing_characters_with_total_strength_10_or_less` check 5 segment/view after p0 play hand:The Leviathan - Guardian of Atlantis exerted:False → p0 resolve from:The Leviathan - Guardian of Atlantis …: `p1.board[Abigail & Amelia - Gossiping Geese].count` Python 0, Rust 1
- **Anna - Soothing Sister** (UNUSUAL TRANSFORMATION):
  - `AuditBatch01.test_anna_soothing_sister_shift_0_only_after_a_card_left_a_discard_this_turn` check 2 segment/view after p0 play hand:Anna - Little Sister exerted:False → p0 resolve from:Anna - Little Sister → p0 vm_zone_owner → p0 vm_zone_…: `p0.cost[Anna - Soothing Sister].shift` Python {"Anna - Little Sister": 0}, Rust null
  - `AuditBatch01.test_anna_soothing_sister_shift_0_only_after_a_card_left_a_discard_this_turn` check 3 position/loaded_view: `p0.cost[Anna - Soothing Sister].shift` Python {"Anna - Little Sister": 0}, Rust null
- **Baymax - Amped Up** (SUPERCHARGE):
  - `Batch02Audit.test_baymax_amped_up_supercharge_may_ink_the_top_card_exerted_instead_of_a_drop` check 1 segment/view after p0 play hand:Baymax - Lab Assistant exerted:False → p0 resolve from:Baymax - Lab Assistant → p0 vm_ink_drop_replacement…: `p0.ink` Python 5, Rust 4
  - `Batch02Audit.test_baymax_amped_up_supercharge_may_ink_the_top_card_exerted_instead_of_a_drop` check 1 segment/view after p0 play hand:Baymax - Lab Assistant exerted:False → p0 resolve from:Baymax - Lab Assistant → p0 vm_ink_drop_replacement…: `p0.drops` Python 1, Rust 2
- **Keyword: 8.1 (general)** (8.1.2 ("the resolving effect that generates the keyword wit…):
  - `GeneralKeywordRules.test_8_1_2_a_shorter_duplicate_of_a_non_stacking_keyword_ceases_to_exist` check 3 segment/view after p0 play hand:Begone! exerted:False → p0 resolve_action target:Alice - Growing Girl: `p0.board[Tod - All Alone].keywords` Python {}, Rust {"Support": 1}
  - `GeneralKeywordRules.test_8_1_2_a_shorter_duplicate_of_a_non_stacking_keyword_ceases_to_exist` check 12 segment/view after p0 play hand:Begone! exerted:False → p0 resolve_action target:Alice - Growing Girl: `p0.board[Tod - All Alone].keywords` Python {}, Rust {"Support": 1}
- **Keyword: Shift** (1.2.1 (Morph - Little Imitator: "You can shift any characte…):
  - `ShiftKeyword.test_morph_takes_every_shift_variant` check 0 position/loaded_view: `p0.cost[Posey - Vampire Potato].shift` Python {"Morph - Little Imitator": 5}, Rust null
  - `ShiftKeyword.test_morph_takes_every_shift_variant` check 0 position/loaded_view: `p0.cost[Sun Yee - Red Panda Spirit].shift` Python {"Morph - Little Imitator": 2}, Rust null
- **Keyword: Singer** (8.11.1 (Singer is a keyword ability the character has), 6.4…):
  - `Singer.test_granted_singer_makes_the_character_one_with_singer` check 1 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Mickey Mouse - True Friend: `p0.board[Mickey Mouse - True Friend].sing` Python 5, Rust 3
  - `Singer.test_granted_singer_makes_the_character_one_with_singer` check 1 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Mickey Mouse - True Friend: `p0.board[Roxanne - Powerline Fan].lore` Python 2, Rust 1
- **People Gonna Come Here** ((song effect)):
  - `OneToPerformance.test_people_gonna_come_here_plays_a_location_from_hand_or_discard_free_and_may_move_the_singer` check 2 segment/view after p0 sing hand:People Gonna Come Here source:Captain Hook - Concerned Captain → p0 resolve_action → p0 vm_playrule method…: `p0.board[Captain Hook - Concerned Captain].at` Python Paradise Falls - Exotic Destination, Rust null
  - `OneToPerformance.test_people_gonna_come_here_plays_a_location_from_hand_or_discard_free_and_may_move_the_singer` check 2 segment/view after p0 sing hand:People Gonna Come Here source:Captain Hook - Concerned Captain → p0 resolve_action → p0 vm_playrule method…: `p0.board[Paradise Falls - Exotic Destination].lore` Python 4, Rust 1
- **Powhatan's Staff** (STEP FORWARD):
  - `Items.test_powhatans_staff_step_forward_next_character_enters_exerted_with_bodyguard_until_your_next_turn` check 2 segment/view after p0 activate source:Powhatan's Staff effect:0 → p0 resolve_action: `p0.board[Powhatan's Staff].keywords` Python {}, Rust {"Bodyguard": 1}
  - `Items.test_powhatans_staff_step_forward_next_character_enters_exerted_with_bodyguard_until_your_next_turn` check 15 segment/view after p0 activate source:Powhatan's Staff effect:0 → p0 resolve_action: `p0.board[Powhatan's Staff].keywords` Python {}, Rust {"Bodyguard": 1}
- **Keyword: Shift** (8.10.8.5, 8.10.9: Two Temporary cards in one stack (Meilin …):
  - `ShiftKeyword.test_8_10_8_5_two_temporary_cards_in_one_stack_both_return_top_first` check 5 segment/view after p0 end → p0 resolve from:Sun Yee - Red Panda Spirit → p0 resolve from:Meilin Lee - Popular Red Panda: `p0.hand` Python ["Meilin Lee - Popular Red Panda", "Sun Yee - Red Panda Spirit"], Rust ["Sun Yee - Red Panda Spirit"]
  - `ShiftKeyword.test_8_10_8_5_two_temporary_cards_in_one_stack_both_return_top_first` check 5 segment/view after p0 end → p0 resolve from:Sun Yee - Red Panda Spirit → p0 resolve from:Meilin Lee - Popular Red Panda: `p0.board[Meilin Lee - Popular Red Panda].count` Python 0, Rust 1
- **Keyword: Singer** (8.11.3, 6.1.13 ('this turn'), card text (Ancestral Guitar: …):
  - `Singer.test_ancestral_guitar_adds_2_to_cost_or_to_singer_for_this_turn` check 1 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Mickey Mouse - True Friend: `p0.board[Max Goof - Music Lover].lore` Python 2, Rust 1
  - `Singer.test_ancestral_guitar_adds_2_to_cost_or_to_singer_for_this_turn` check 1 segment/view after p0 activate source:Ancestral Guitar effect:1 → p0 resolve_action target:Mickey Mouse - True Friend: `p0.board[Mickey Mouse - True Friend].sing` Python 5, Rust 3
- **Ariel - Collector of Oddities** (ONE OF A KIND):
  - `AuditBatch01.test_ariel_collector_of_oddities_draw_only_for_a_new_item_name` check 3 segment/view after p0 play hand:Detective's Badge exerted:False → p0 resolve from:Ariel - Collector of Oddities: `p0.deck` Python ["Archimedes - Has Had Enough", "Archimedes - Has Had Enough"], Rust ["Archimedes - Has Had Enough"]
  - `AuditBatch01.test_ariel_collector_of_oddities_draw_only_for_a_new_item_name` check 3 segment/view after p0 play hand:Detective's Badge exerted:False → p0 resolve from:Ariel - Collector of Oddities: `p0.hand` Python ["Archimedes - Has Had Enough"], Rust ["Archimedes - Has Had Enough", "Archimedes - Has Had Enough"]
- **Atlantica - Concert Hall** (UNDERWATER ACOUSTICS):
  - `AuditBatch01.test_atlantica_concert_hall_adds_2_to_singing_cost_while_here` check 0 position/loaded_view: `p0.board[Aurora - Regal Princess#0].sing` Python 4, Rust 2
  - `AuditBatch01.test_atlantica_concert_hall_adds_2_to_singing_cost_while_here` check 0 position/options: `options` Python sing|magnificent, marvelous|aurora - regal princess|, Rust null
- **Carl's House - Flying High** (MOVING DAY):
  - `Carl.test_carls_house_moving_day_once_per_turn_free_move_then_lore_rule_6_1_13_2` check 2 segment/view after p0 activate source:Carl's House - Flying High effect:0 → p0 resolve_action → p0 vm_move_character target:Card Soldiers …: `p0.lore` Python 1, Rust 0
  - `Carl.test_carls_house_moving_day_once_per_turn_free_move_then_lore_rule_6_1_13_2` check 2 segment/view after p0 activate source:Carl's House - Flying High effect:0 → p0 resolve_action → p0 vm_move_character target:Card Soldiers …: `p0.board[Card Soldiers - Full Deck].at` Python Agrabah - Marketplace, Rust Carl's House - Flying High
- **This Growing Pressure** ((song action) Chosen opposing character can't challenge and…):
  - `WeedwhackerToTimon.test_this_growing_pressure_chosen_opposing_character_cant_challenge_and_must_quest_during_their_next_turn` check 1 segment/view after p0 play hand:This Growing Pressure exerted:False → p0 resolve_action target:Abigail Callaghan - Seasoned Test Pilot: `p1.board[Abigail Callaghan - Seasoned Test Pilot].keywords` Python {}, Rust {"Adventurous": 1}
- **Ariel - Curious Traveler** (FAMILIAR GROUND):
  - `AuditBatch01.test_ariel_curious_traveler_opponent_cannot_challenge_and_must_quest_next_turn` check 4 segment/view after p0 quest source:Ariel - Curious Traveler → p0 resolve from:Ariel - Curious Traveler target:Angus - Mighty Horse: `p1.board[Angus - Mighty Horse].keywords` Python {}, Rust {"Adventurous": 1}
- **Bunch of Balloons** (OUT OF SIGHT):
  - `ActivatedAudit.test_bunch_of_balloons_out_of_sight_3_ink_returns_it_to_hand_rule_6_3_1_2` check 0 position/options: `options` Python boost||scrooge's counting house - ebenezer's office|, Rust null
  - `ActivatedAudit.test_bunch_of_balloons_out_of_sight_3_ink_returns_it_to_hand_rule_6_3_1_2` check 2 position/options: `options` Python boost||scrooge's counting house - ebenezer's office|, Rust null
- **Cobra Bubbles - Dedicated Official** (AURA OF AUTHORITY):
  - `Batch05.test_cobra_bubbles_chosen_opponent_cant_challenge_and_must_quest_their_next_turn` check 1 segment/view after p0 quest source:Cobra Bubbles - Dedicated Official → p0 resolve from:Cobra Bubbles - Dedicated Official target:Abigail …: `p1.board[Abigail Callaghan - Seasoned Test Pilot].keywords` Python {}, Rust {"Adventurous": 1}
- **Darkwing's Chair Set** (SUDDEN SPIN):
  - `Batch06CardAudit.test_chair_set_removes_up_to_two_or_up_to_four_from_a_darkwing_duck` check 1 segment/continuations after p0 activate source:Darkwing's Chair Set effect:1 → p0 resolve_action target:Darkwing Duck - Darkwarrior amount:4: `example` Python null, Rust {"active": 0, "players": [{"board": [{"at": null, "card": "Darkwing D…
- **Gaston - Frightful Bully** (TOP THAT!):
  - `Audit10.test_gaston_frightful_bully_top_that_chosen_opposing_character_adventurous_during_their_next_turn` check 1 segment/view after p0 quest source:Gaston - Frightful Bully → p0 resolve from:Gaston - Frightful Bully target:Diablo - Watchful Raven: `p1.board[Diablo - Watchful Raven].keywords` Python {}, Rust {"Adventurous": 1}
- **Keyword: Reckless** (8.7, 6.1.13.1 ("during"): Reckless "during their next turn"…):
  - `RecklessKeyword.test_8_7_granted_during_their_next_turn` check 1 segment/view after p0 play hand:John Silver - Alien Pirate exerted:False → p0 resolve from:John Silver - Alien Pirate target:Go Go Tomago …: `p1.board[Go Go Tomago - Working Late].keywords` Python {}, Rust {"Reckless": 1}
- **Keyword: Shift** (8.10.1 with card text "Shift a character from your discard …):
  - `ShiftKeyword.test_shift_from_discard_for_free_includes_two_base_variants` check 2 segment/view after p0 play hand:Metamorphosis exerted:False → p0 resolve_action → p0 vm_playrule source:Sulley - Strategic Scarer method:s…: `p0.board[Boo - Human Child].count` Python 0, Rust 1
  - `ShiftKeyword.test_shift_from_discard_for_free_includes_two_base_variants` check 2 segment/view after p0 play hand:Metamorphosis exerted:False → p0 resolve_action → p0 vm_playrule source:Sulley - Strategic Scarer method:s…: `p0.board[Sulley & Boo - Scare Buddies].under` Python ["Boo - Human Child", "Sulley - Strategic Scarer"], Rust ["Sulley - Strategic Scarer"]
- **Keyword: Shift** (8.10.8.5 ("remove all damage from it"), 1.9.2.3: The Tempor…):
  - `ShiftKeyword.test_1_9_2_3_temporary_shift_damage_removal_is_removing_damage` check 8 segment/view after p0 end → p0 resolve from:Grandma Wu - Fierce Red Panda → p0 resolve from:Grand Pabbie - Oldest and Wisest: `p0.lore` Python 3, Rust 1
- **Keyword: Sing Together** (8.11.3, 8.12.2, card text (Atlantica - Concert Hall): '+2 c…):
  - `SingTogether.test_8_11_3_location_bonus_counts_for_each_singer_in_sing_together` check 0 position/loaded_view: `p0.board[Aurora - Regal Princess#0].sing` Python 4, Rust 2
  - `SingTogether.test_8_11_3_location_bonus_counts_for_each_singer_in_sing_together` check 0 position/loaded_view: `p0.board[Aurora - Regal Princess#1].sing` Python 4, Rust 2
- **Never Too Far Apart** ((song effect)):
  - `NCards.test_never_too_far_apart_reveals_up_to_3_singer_characters_from_the_top_9` check 3 segment/view after p0 play hand:Never Too Far Apart exerted:False → p0 resolve_action → p0 vm_reveal_decline → p0 vm_reveal_order → p0 vm_…: `p0.deck` Python ["Shanti - Village Girl", "Abigail & Amelia - Gossiping Geese", "Alan…, Rust ["Shanti - Village Girl", "Abigail & Amelia - Gossiping Geese", "Abig…
  - `NCards.test_never_too_far_apart_reveals_up_to_3_singer_characters_from_the_top_9` check 3 segment/view after p0 play hand:Never Too Far Apart exerted:False → p0 resolve_action → p0 vm_reveal_decline → p0 vm_reveal_order → p0 vm_…: `p0.hand` Python [], Rust ["Alan-a-Dale - Loyal Bard"]
- **Aladdin & Genie - Mischievous Pals** (SLEIGHT OF HAND):
  - `CharacterAbilities.test_aladdin_and_genie_bottom_cards_then_draw_that_many_plus_1` check 1 segment/deck_order after p0 play hand:Aladdin & Genie - Mischievous Pals exerted:False → p0 resolve from:Aladdin & Genie - Mischievous Pals → p0…: `deck order` Python ["Abuelita - Loving Grandmother", "Abigail & Amelia - Gossiping Geese…, Rust ["Abigail & Amelia - Gossiping Geese", "Abuelita - Loving Grandmother…
- **Do You Want to Build A Snowman?** (Song (cost 3)):
  - `DoYouWantToBuildASnowman.test_song_cost_3_singers_need_ink_cost_3_or_singer_3_and_must_be_dry_and_ready` check 9 position/loaded_view: `p0.board[Big Nose - Lovesick Poet].sing` Python 3, Rust 1
  - `DoYouWantToBuildASnowman.test_song_cost_3_singers_need_ink_cost_3_or_singer_3_and_must_be_dry_and_ready` check 9 position/options: `options` Python sing|do you want to build a snowman?|big nose - lovesick poet|, Rust null
- **Keyword: Boost** (1.5.2, 1.5.3, 4.4.3.4, 4.4.4, 6.1.2, 1.7.7: Boost with an e…):
  - `BoostKeyword.test_6_1_2_boost_with_an_empty_deck_can_be_paid_and_puts_nothing_under` check 0 position/options: `options` Python boost||gaston - frightful bully|, Rust null
  - `BoostKeyword.test_6_1_2_boost_with_an_empty_deck_can_be_paid_and_puts_nothing_under` check 1 segment/first_move after p0 boost source:Gaston - Frightful Bully: `options` Python boost||gaston - frightful bully|, Rust null
- **Keyword: Shift** (8.10.1, 1.2.1 (card gains a keyword), 6.1.16.2: Gained Shif…):
  - `ShiftKeyword.test_gained_shift_exists_only_while_its_condition_holds` check 1 position/loaded_view: `p0.cost[Anna - Soothing Sister].shift` Python {"Anna - Making Snow Plans": 0}, Rust null
  - `ShiftKeyword.test_gained_shift_exists_only_while_its_condition_holds` check 1 position/options: `options` Python shift|anna - soothing sister||anna - making snow plans, Rust null
- **Keyword: Shift** (8.10.8.2: Universal Shift: onto any character of yours (no …):
  - `ShiftKeyword.test_8_10_8_2_universal_shift_onto_any_own_character` check 0 position/loaded_view: `p0.cost[Li Shang - Valiant Leader].shift` Python {"Tod - All Alone": 4}, Rust null
  - `ShiftKeyword.test_8_10_8_2_universal_shift_onto_any_own_character` check 0 position/options: `options` Python shift_variant|li shang - valiant leader||, Rust null
- **Keyword: Singer** (8.11.3 and its example ('Ursula ... at ... Atlantica - Conc…):
  - `Singer.test_8_11_3_example_ursula_vanessa_at_atlantica_counts_as_6` check 0 position/loaded_view: `p0.board[Ursula - Vanessa].sing` Python 6, Rust 4
  - `Singer.test_8_11_3_example_ursula_vanessa_at_atlantica_counts_as_6` check 0 position/options: `options` Python sing|higitus figitus|ursula - vanessa|, Rust null
- **Keyword: Singer** (8.11.3, 1.2.1 (card text: 'Characters count as having +2 co…):
  - `Singer.test_location_bonus_adds_to_the_printed_cost_of_a_character_without_singer` check 0 position/loaded_view: `p0.board[Mickey Mouse - True Friend#0].sing` Python 5, Rust 3
  - `Singer.test_location_bonus_adds_to_the_printed_cost_of_a_character_without_singer` check 0 position/options: `options` Python sing|what else can i do?|mickey mouse - true friend|, Rust null
- **Maleficent & Diablo - Evil Incarnate** (FOOLS!):
  - `Audit18.test_maleficent_and_diablo_fools_shifts_for_free_by_putting_5_character_cards_on_the_bottom` check 3 position/options: `options` Python play_rule|maleficent & diablo - evil incarnate|hand|maleficent - exul…, Rust null
  - `Audit18.test_maleficent_and_diablo_fools_shifts_for_free_by_putting_5_character_cards_on_the_bottom` check 4 segment/first_move after p0 play_rule source:Maleficent - Exultant Spellcaster method:shift_bottom_cost exerted:False → p0 vm_playrule → p0 vm_p…: `options` Python play_rule|maleficent & diablo - evil incarnate|hand|maleficent - exul…, Rust null
- **One Last Hope** ((song effect)):
  - `OneToPerformance.test_one_last_hope_resist_2_until_your_next_turn_and_a_hero_may_challenge_ready_characters` check 2 position/options: `options` Python challenge||buzz lightyear - space ranger|aladdin - prince ali, Rust null
  - `OneToPerformance.test_one_last_hope_resist_2_until_your_next_turn_and_a_hero_may_challenge_ready_characters` check 2 position/options: `options` Python challenge||buzz lightyear - space ranger|koslov - imposing enforcer, Rust null
- **Keyword: Sing Together** (8.12.1 ("'! a number of your characters with total ink cost…):
  - `SingTogether.test_8_12_1_any_number_of_singers_may_sing_extra_singers_included` check 1 segment/continuations after p0 begin_singing hand:A Pirate's Life → p0 choose_singer source:Mickey Mouse - True Friend → p0 choose_singer source:Mi…: `example` Python null, Rust {"active": 0, "players": [{"board": [{"at": null, "card": "Mickey Mou…
- **Minnie Mouse - Mrs. Cratchit** (A MOTHER'S LOVE):
  - `Audit20Minnie.test_mrs_cratchit_a_mothers_love_puts_the_top_card_under_your_boost_card_then_draws` check 9 position/options: `options` Python boost||ariel - ethereal voice|, Rust null
- **Winterspell** (Action effect):
  - `WinterspellToWithAFewGoodFriends.test_winterspell_chosen_location_of_yours_cant_be_challenged_until_your_next_turn_and_draws` check 4 position/options: `options` Python null, Rust challenge||abigail callaghan - seasoned test pilot|white agony plains…

## Partial tests by reason

- 2: n random segment(s) matched only with deck, hand and discard pooled
- 2: n check(s) skipped: more ready ink than cards in the inkwell (a fixture the engine invariants forbid)
- 1: n check(s) skipped: the test stopped in the middle of a resolution and Python's ways to finish it can't be listed: more than 3000 positions
- 1: n of m Python decisions in a compared segment

## Not-loadable tests by reason

A test is not loadable when no check could run: no free-move position it reached could be loaded or reached by replaying. The first reason is counted.

- 92: no game position: the test reads only card data or the catalog

Checks skipped inside tests that were otherwise compared (an outcome listing skipped leaves its segment compared; any other skip makes the test `partial`):

- 8: timed row with singing_bonus
- 6: python: more than 3000 positions
- 4: start: timed row with singing_bonus
- 3: timed next_entry
- 3: start: timed next_entry
- 2: python: a shuffle or a random pick
- 2: more ready ink than cards in the inkwell (a fixture the engine invariants forbid)
- 1: merged character identities
- 1: the test stopped in the middle of a resolution and Python's ways to finish it can't be listed: more than 3000 positions

## Controls

- **Positive control** (`positive/`): 720 corpus segments from the 11103 games that `lockstep-9c499f0` replays identically from start to end (seed 1): 60 random (60 wanted), 60 used (60 wanted), 200 rich (200 wanted), 400 plain (400 wanted). Each start position was loaded exactly (no replay from the opening), its view and offered moves compared, and the segment replayed with its end compared field by field: 1431 positions and 720 segments compared, status {'same': 707, 'partial': 12, 'differs': 1}. **Differences in the fields lockstep compares: 0.** Differences only in fields lockstep's summary lacks (keywords, singing value, the names under a card and which are face down, classifications, restrictions, costs): {'loaded_view: sing': 8, 'view: sing': 4} (1 segments).
  Random segments that matched only pooled: 12.
  Loader coverage of the sampled start positions: with timed effects on a card 127, with used limited abilities 60, with this turn's history 712, with player effects 20, with turn modifiers or grants 52, with cards under a permanent 46, with face-down cards under a permanent 33, with a character at a location 35, with damage 284, segments with a shuffle or random pick 60.
  Start positions skipped while sampling (not loadable): {'start not loadable: floating triggered abilities': 1, 'start not loadable: timed classification': 29, 'start not loadable: timed row with active_phase': 35}.
  Read from the results: the one differing segment (corpus-r1/c06533) differs only in singing values, every character of player 1 at Atlantica - Concert Hall counting 2 less in Rust: UNDERWATER ACOUSTICS ("Characters count as having +2 cost to sing songs while here"), the same Rust difference the audit's Atlantica tests show; lockstep compares no singing value and no song was sung there. All 12 pooled-only segments are Genie - Supportive Friend's THREE WISHES ("shuffle this card into your deck to draw 3 cards"): a random draw, which can't be compared card for card.
- **Negative control** `negative-bob-parr-lore.json`: a scratch build with one planted line (game.rs lore_of: Mr. Incredible - Bob Parr (a vanilla card) has 1 more lore); the bug never entered the branch. Compared on the same traces, the tests whose result changed: 9; the tests in which the card is in play at a checked position: 9; changed although not expected: 0; expected but unchanged: 0. Exact: **True**. Changed: `test_audit_10.Audit10.test_fred_awesome_boss_radical_resources_ink_drop_for_this_or_another_super_you_play`, `test_audit_10.Audit10.test_frozone_super_cool_just_chill_needs_another_super_character_of_yours`, `test_audit_14.Audit14.test_honey_lemons_lab_super_questing_here_returns_an_item_once_per_turn`, `test_audit_14.Audit14.test_honey_lemons_lab_use_with_no_item_to_return_does_not_spend_the_once`, `test_audit_21.MinnieMirabelMirageMiriam.test_mirage_may_draw_only_with_your_super_or_hero_in_play`, `test_audit_21.MoanaMollyMonterey.test_molly_cunningham_you_and_the_other_player_each_get_an_ink_drop`, `test_audit_21.MowgliMrBigIncredibles.test_mr_incredible_super_strong_strength_per_other_character_and_draw_on_super_challenge`, `test_audit_21.MowgliMrBigIncredibles.test_mrs_incredible_created_by_the_vine_discount_waits_for_a_shift`, `test_audit_21.MowgliMrBigIncredibles.test_mrs_incredible_determined_rescuer_resist_and_regroup`.
- **Negative control** `negative-merida.json`: a scratch build with one planted line (lab_exec.rs damage ops: Merida - Formidable Archer's abilities deal 1 more damage (the review's planted-merida.diff)); the bug never entered the branch. Compared on the same traces, the tests whose result changed: 4; the tests in which that ability resolves: 5; changed although not expected: 0; expected but unchanged: 1 (`test_audit_19.Merida.test_merida_formidable_archer_full_quiver_may_return_three_arrows`). Exact: **False**. Changed: `test_audit_19.Merida.test_merida_formidable_archer_steady_aim_2_more_damage_only_when_your_action_damages_an_opponent`, `test_audit_19.Merida.test_merida_formidable_archer_steady_aim_triggers_for_each_damaged_opposing_character`, `test_keywords_3.ResistKeyword.test_1_9_5_damage_reduced_to_zero_is_still_dealt`, `test_keywords_3.ResistKeyword.test_1_9_5_resisted_damage_still_counts_as_dealt`. Not exact only by the coarse rule (any ability of the card resolving): the unchanged test resolves only FULL QUIVER, which returns cards and deals no damage, so a damage line can't show there; the four that changed are every test in which STEADY AIM, her damage ability, resolves, as the review found.
- **Negative control** `negative-mulan-cost.json`: a scratch build with one planted line (lab_exec.rs lab_pay_off: both of Mulan - Ready for Battle's self-discounts ignore their conditions (the review's planted-mulan-cost.diff)); the bug never entered the branch. Compared on the same traces, the tests whose result changed: 1; the tests in which the card is in the active player's hand at a checked position, its Python cost above 2: 1; changed although not expected: 0; expected but unchanged: 0. Exact: **True**. Changed: `test_audit_22.MulanCards.test_mulan_ready_for_battle_each_condition_takes_1_off_her_cost`.
- **Negative control** `negative-mulan-snowfort.json`: a scratch build with one planted line (lab_exec.rs lab_pay_off: Mulan - Ready for Battle's discounts lose 1 while her player has Snow Fort in play (the review's planted-mulan-snowfort.diff: FIGHTING SPIRIT misses Snow Fort's +1 strength)); the bug never entered the branch. Compared on the same traces, the tests whose result changed: 1; the tests in which the card is in the active player's hand at a checked position with Snow Fort in play, its Python cost below 4: 1; changed although not expected: 0; expected but unchanged: 0. Exact: **True**. Changed: `test_audit_22.MulanCards.test_mulan_ready_for_battle_each_condition_takes_1_off_her_cost`.
- **Negative control** `negative-ring-of-stones.json`: a scratch build with one planted line (lab_exec.rs OpKind::Lore: Ring of Stones - Place of Legends' PART THE VEIL gains 1 more lore); the bug never entered the branch. Compared on the same traces, the tests whose result changed: 1; the tests in which that ability resolves: 1; changed although not expected: 0; expected but unchanged: 0. Exact: **True**. Changed: `test_audit_27.Locations.test_ring_of_stones_place_of_legends_exerted_characters_move_free_and_once_per_turn_gain_1_lore`.

## Rules decisions these results touch

The parity check says whether the engines agree, not whether they follow the rules. Where a binding decision says both engines must change, agreement here is expected until both fixes land.

- Decision 2 (Graveyard of Christmas Future - Lonely Resting Place): tests {'same': 3}.
- Decision 3 (Morgana Macawber - Reformed Spellcaster): tests {'not_loadable': 1, 'same': 3}.
- Decision 4 (Mamá Imelda - No-Nonsense Ancestor): tests {'same': 1}.
- Decision 5 (Mulan - Elite Archer): tests {'not_loadable': 2, 'same': 6}.
- Decision 6 (Abby Park - Intense Fan, Belle - Reflective Writer, John Smith's Compass, Mike Wazowski - Heroic Climber, Monterey Jack - Watchful Ranger, Simba - King in the Making): tests {'same': 12}.
- Decision 8 (Babyhead - Leader of Sid's Toys, Jessie - Lively Cowgirl, Buzz Lightyear - On the Way): tests {'same': 7}.
- Decision 9 (Randall Boggs - Envious Coworker, Randall Boggs - Scary Smart, Sulley - Protective Monster, Mr. Big - Distribution Magnate): tests {'same': 6, 'not_loadable': 1}.

  Decision 9 ("all cards in your inkwell are exerted" with an empty inkwell; Randall Boggs - Envious Coworker "While all cards in your inkwell are exerted, this character gets +2 ◊", Randall Boggs - Scary Smart, Sulley - Protective Monster, Mr. Big - Distribution Magnate). No rule defines "all" over an empty zone, and `references/` has no ruling on these cards. The rules' own conditions read "all" over no cards as met: 3.2.3.2 "Once all effects have been resolved and there are no more abilities in the bag, the game moves into the Main Phase" and 4.6.7 "once all effects have been resolved and there are no more abilities in the bag, … the challenge is over" must hold when there were no effects, or a turn without one would never reach its Main Phase and a challenge without one would never end. Their instructions do the same: 3.2.1.1 "The active player readies all their cards in play and in their inkwell", 2.4.1.1 "Each player puts all cards from their Hand, Play, Inkwell, and Discard zones into their deck". No text supports the other reading (that the condition needs at least one exerted card): the glossary's "exerted: A card that is or has been turned sideways" and "inkwell: … Each card in a player's inkwell represents 1 ⬡" don't speak to an empty zone. So the quoted texts support reading (a): with no card in the inkwell the condition is true, as the Python engine has it and audit-condition-checks makes the Rust engine have it. With no competing text it is not an open question by the task's standard (the merge notes, `r7/cons/audit-merge-notes.md` AL-16, call it open; this is the text that answers it).

## Commands

Rust (branch `tool-scenario-parity`, commit bb5f05e on main 9c499f0; worktree `/private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/wt5/scenario-parity`):

```
cd /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/wt5/scenario-parity
export PATH=$HOME/.cargo/bin:$PATH
cargo build -j 6 --release --offline --bin scenario_parity
cargo test -j 6 --release --offline --bin scenario_parity      # the tool's own tests
```

Python (copy `/private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/r7/py-scenario`: the lab's Python at main 9c499f0, see its `BASE.md` and `SHA256SUMS`):

```
cd /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/r7/py-scenario
python3 -B -m planner.scenario_parity all --out /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/r7/scenario-parity --workers 6 --bin /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/wt5/scenario-parity/target/release/scenario_parity
python3 -B -m planner.scenario_parity positive --out /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/r7/scenario-parity --workers 6 --bin /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/wt5/scenario-parity/target/release/scenario_parity \
    --sample 400 --rich 200 --random-segments 60 --used 60 --seed 1 \
    --lockstep /Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/lockstep-9c499f0 \
    --runs /Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/corpus-r1 \
           /Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/guest-grok2-v4-20261117 \
           /Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/guest-grok4-v4-20261117 \
           /Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/guest-grok-judge
# negative controls: apply bins/planted-<name>.diff in the worktree, build, copy the binary to
# bins/scenario_parity-planted-<name>, git checkout the file, then (one per planted build):
python3 -B -m planner.scenario_parity negative --out /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/r7/scenario-parity --workers 6 --name negative-<name> \
    --bug-bin <out>/bins/scenario_parity-planted-<name> --bug-cards "<card>" --expect resolve|board|cost \
    [--with-cards "<card in play>"] [--cost-below N | --cost-above N]   # see bins/README.md
python3 -B -m planner.scenario_parity report --out /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/r7/scenario-parity --bin /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/wt5/scenario-parity/target/release/scenario_parity   # results.jsonl, differences.jsonl, groups.json, SUMMARY.md
```

## Limits: what the tool can't see

- **Choices inside a segment are not compared one for one.** This engine may split one Python choice into several (a trigger and its target, a payment), so the test's intermediate positions are not compared; the end of each segment is, and the outcome sets compare every way of finishing it. A difference that leaves no trace at the next free-move point (a wrong intermediate prompt that ends the same) is missed. Inspector calls a test makes in the middle of a resolution are compared only through those outcome sets.
- **Hidden turn state is compared by its effects.** Timed effects, used once-per-turn abilities, this turn's history and floating abilities are not compared row by row (the engines store them differently); they are compared through what they change: current stats, keywords, singing values, classifications, restrictions, costs, the moves offered, and the positions reached later. An effect that starts later ("during their next turn") shows only once it is active, if the test plays that far.
- **The view leaves out** `played_shift` (the Rust engine has no such flag), the order of the hand, the discard and the pile under a card (which cards are face down is compared), the bag's content, and costs outside the hand (plays from the discard or from under a card through a permission; the moves offered show whether they can be paid).
- **Option strings collapse** what one engine lists as several moves and the other as one: payment variants (ink drops, extra-cost picks), both orders of a Duo Shift's bases, Sing Together groups (chosen after the first move), the activated-ability index, identical copies, and an exerted Shift onto an exerted base. A wrong move among those shows only in the positions it leads to.
- **Some positions are not loaded** (never approximated): anything in the middle of a resolution, and the timed effects the loader has no row for (see the skipped reasons above). After a failed segment the next check needs a loadable Python position; if there is none the rest of that test is skipped and said so.
- **Loaded positions use the referee rows** for timed effects (`RefFx`), as the guest adapter does, not this engine's own fields for them; a difference that only shows with the engine's own representation is seen only where the test reaches the position by replaying. Both happen: each test starts loaded and then replays.
- **Randomness**: after a shuffle the deck is compared as a collection; a random draw or discard is compared with deck, hand and discard as one collection and the test is then `partial`. Its outcome set is not listed (Python's listing stops at randomness).
- **Outcome listings stop** at 3,000 Python positions or 60,000 Rust positions per segment (counted as skipped, never as the same).
- **Option strings** extend planner/lockstep.py `option` / `free_move` (bin `lockstep` has the same); if one changes, change `tool_option` and the binary's `option` too.
- **Only what the tests reach**: a card or rule no audit test exercises is not checked here.
