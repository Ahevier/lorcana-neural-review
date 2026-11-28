# audit_tests: the card-by-card rules audit, in the lab's Python suite

These 1,769 unittest tests come from the checkpoint 2 rules audit of the Python engine. Each one sets up
a position with real Core cards (`Engine.scenario`), plays one printed ability or one keyword case, and
checks the result against the official rules, `references/rules-2026-10.txt`. They were moved here from
the session scratchpad at checkpoint 2 (main a213a83), so none of them sits outside the normal suite
any more.

## What they are and how they were made

| Files | Tests | What they cover | Audit notes |
|---|---:|---|---|
| `test_audit_00.py` to `test_audit_35.py` | 1,542 | every printed ability of every Core card, card by card | `data/audit-notes/NN.json` |
| `test_keywords_0.py` to `test_keywords_4.py` | 217 | the keyword rules, case by case | `data/keyword-notes/N.json` |
| `test_reaudit_00.py` | 10 | 10 abilities the first pass could not verify | `data/reaudit-notes/00.json` |

- **The card-by-card audit.** The 1,227 Core cards (all of `engine-rs/data/core_pool.txt`) were split
  alphabetically into 36 batches, `data/batches/NN.txt`, with one card label per line. For each card the
  auditor first checked the printed data against the engine's catalog: cost, inkwell, type, stats,
  classifications and keywords. Batches 08, 10, 13, 14 and 16 to 35 also check the Rust export: its
  printed data, and in most of those batches its programs, must match the catalog. The auditor then ran
  each of the 1,600 printed abilities, and pinned the result only where it follows the printed text and
  the rules. Where the engine broke the rules, the problem went into the notes and was not pinned. For
  each ability the notes record whether the program matches the text, whether the Python follows the
  rules, how Rust compares (with evidence), the rules used and the test that pins it. At the time of the
  audit the Python followed the rules for 1,348 abilities, broke them for 18 and was unclear for 8. The
  other 226 were not run: almost all are keywords, which were left to the keyword pass, and the rest
  are cards with no text. "Follows the rules" was the auditor's reading then: five of the pinned results
  are rejected by a later checkpoint 2 rules decision (4 or 6) or by rule 1.1.5. They are listed under
  "Passing tests to revisit" below, and each of those five tests now carries a one-line comment saying so.
- **The keyword pass.** The notes hold 228 rule cases covering Shift and every Shift variant Core uses,
  singing, Singer and Sing Together, Alert, Bodyguard, Evasive, Ward, Adventurous, Challenger, Resist,
  Reckless, Rush, Vanish, Boost, Support and the general keyword rules of 8.1. The tests pin the cases
  the Python gets right.
- **The re-audit** covers Abby Park - Intense Fan, Do You Want to Build A Snowman?, Goofy - Marley's
  Clumsy Spirit, Gosalyn Mallard - The Quiverwing Quack, Graveyard of Christmas Future - Lonely
  Resting Place, Little John - Sir Reginald, Morgana Macawber - Reformed Spellcaster, Mulan - Elite
  Archer, Rama - Vigilant Father and Tigger - Hunny Barbarian.
- **When and against what.** The checkpoint's audit tasks wrote these tests on November 17 and 18, 2026,
  against a frozen copy of the lab's Python from the evening of November 17. That copy was put first on
  `sys.path`. The Rust findings in the notes come from that day's lockstep coverage and probes. Before
  the move, the tests were run on main 2204038's Python. All 1,542 audit tests and all 10 re-audit tests
  passed. 216 of the 217 keyword tests passed; the one failure is the changed expectation below.

## How to run them

From the lab root, `/Users/alexhevier/Downloads/brain/lorcana-lab`:

```
python3 -B -m unittest discover -s audit_tests -t . -p 'test_*.py'   # this package, about 3 s
python3 -B -m unittest audit_tests.test_audit_17                      # one file
python3 -B -m unittest                                                # the whole lab suite, which discovers this package
```

- **The engine under test.** The tests import the lab's modules the normal way. `__init__.py` raises
  `ImportError` if `engine` is imported from anywhere but this package's parent folder. That stops the
  tests from quietly driving another copy of the Python. An earlier whole-folder run did exactly that:
  14 files drove one copy's code with the frozen copy's catalog. To test a copy of the lab, copy this
  folder with it and run from the copy's root.
- **What the tests read.** Every path is relative to the package: `LAB` is its parent folder and
  `BATCHES` is `data/batches`. The tests read:
  - the catalog, `LAB/output/core/executable-graph.jsonld`;
  - the printed card data, `LAB/engine-rs/data/cards.json`;
  - the Rust export, `LAB/engine-rs/data/executable.min.json`;
  - the batch lists.

  The lab's own loader also reads `data/allCards.json`. The data checks compare the catalog with the
  export. So a change to the card programs must regenerate both files; otherwise those subtests fail and
  name the card.
- **No side effects.** No test writes a file, starts a process or uses the network.

## Counts per file, on main a213a83

| File | Batch (first card .. last card) | Cards | Tests | Result |
|---|---|---:|---:|---|
| test_audit_00 | 4\*Town - Hottest Band of the Year .. Andy's Room - Home Base | 36 | 49 | all pass |
| test_audit_01 | Angel - Experiment 624 .. Aurora - Tranquil Princess | 33 | 34 | all pass |
| test_audit_02 | Babyhead - Leader of Sid's Toys .. Bellwether - Highly Qualified | 34 | 45 | all pass |
| test_audit_03 | Bellwether - Master Manipulator .. But I'm Much Faster | 32 | 36 | all pass |
| test_audit_04 | Buzz Lightyear - Grounded .. Chief Powhatan - Protective Leader | 35 | 40 | all pass |
| test_audit_05 | Chief Tui - Weaving a Tale .. Cruella De Vil - Fashionable Cruiser | 36 | 33 | all pass |
| test_audit_06 | Cruella De Vil - Judgmental Traveler .. David - Protective Snowboarder | 34 | 42 | all pass |
| test_audit_07 | David Xanatos - Arcane Industrialist .. Donald Duck - Ruby Champion | 33 | 57 | all pass |
| test_audit_08 | Donald Duck - Sleepwalker .. Ellie Fredricksen - Adventure Partner | 32 | 58 | all pass |
| test_audit_09 | Ellie Fredricksen - Loving Wife .. Flintheart Glomgold - Scheming Billionaire | 34 | 53 | all pass |
| test_audit_10 | Flippant Taunt .. Ghostly Tale | 39 | 32 | all pass |
| test_audit_11 | Gigi - Best in Snow .. Graveyard of Christmas Future - Lonely Resting Place | 30 | 34 | all pass |
| test_audit_12 | Grimorum Arcanorum .. Hermes - Harried Messenger | 36 | 34 | all pass |
| test_audit_13 | Hero Work .. Incrediboy - Buddy Pine | 33 | 64 | all pass |
| test_audit_14 | Infra-Pink Ultra Scan Specs .. Jock - Enjoying the Sights | 33 | 40 | all pass |
| test_audit_15 | John Silver - Alien Pirate .. Kida - Crystal Scion | 34 | 42 | all pass |
| test_audit_16 | Kida - Discovering the Unknown .. Let's Get Dangerous | 36 | 51 | all pass |
| test_audit_17 | Leviathan's Lair - Dangerous Ground .. Lyle Tiberius Rourke - Crystallized Commander | 37 | 32 | all pass |
| test_audit_18 | Lyle Tiberius Rourke - Looking for His Moment .. Max Goof - Karaoke Star | 34 | 40 | all pass |
| test_audit_19 | Max Goof - Music Lover .. Mickey Mouse & Minnie Mouse - Adventuring Duo | 32 | 40 | all pass |
| test_audit_20 | Mickey Mouse - Amber Champion .. Minnie Mouse - Sweetheart Princess | 34 | 37 | all pass |
| test_audit_21 | Minnie Mouse - Tiny Tim's Mother .. Mrs. Incredible - Super Stretchy | 37 | 36 | all pass |
| test_audit_22 | Mufasa - King of the Pride Lands .. Nick Wilde - Persistent Investigator | 35 | 44 | all pass |
| test_audit_23 | Nick Wilde - Providing Backup .. Performance Review | 38 | 35 | all pass |
| test_audit_24 | Pete - Created by the Vine .. Pongo - Determined Father | 35 | 53 | all pass |
| test_audit_25 | Poor Unfortunate Souls .. Quackerjack - Loony Toymaker | 36 | 40 | all pass |
| test_audit_26 | Queen of Hearts - Impatient Traveler .. Recovered Page | 33 | 50 | all pass |
| test_audit_27 | Red Alert .. Sarabi - Protecting the Pride | 32 | 39 | all pass |
| test_audit_28 | Scar - Created by the Vine .. Sid Phillips - Toy Surgeon | 33 | 60 | all pass |
| test_audit_29 | Signed Contract .. Stitch - High Badness Level | 37 | 38 | all pass |
| test_audit_30 | Stitch - Naughty Experiment .. The Family Scattered | 34 | 43 | all pass |
| test_audit_31 | The Frozen Vine - Monstrous Plant .. The Vine - Towering Stalk | 33 | 45 | all pass |
| test_audit_32 | The Weedwhacker .. Tramp - Quick on His Feet | 39 | 39 | all pass |
| test_audit_33 | Translation Collar .. Webby Vanderquack - Knowledge Seeker | 36 | 36 | all pass |
| test_audit_34 | Webby Vanderquack - Mystery Enthusiast .. Wreck-It Ralph - Raging Wrecker | 36 | 53 | all pass |
| test_audit_35 | Yama - Notorious Criminal .. Zootopia - Tundratown | 16 | 38 | all pass |
| **36 audit files** | | **1,227** | **1,542** | |
| test_keywords_0 | Shift and every Shift variant Core uses (8.10, 1.5.5.2, 4.3.2-4.3.6, 6.1.7) | | 41 | all pass |
| test_keywords_1 | singing, Singer and Sing Together (5.4.4.2, 8.11, 8.12) | | 41 | all pass |
| test_keywords_2 | Alert, Bodyguard, Evasive, Ward and Adventurous (8.2, 8.3, 8.6, 8.15, 8.16) | | 49 | all pass |
| test_keywords_3 | Challenger, Resist, Reckless, Rush and Vanish (8.5, 8.7, 8.8, 8.9, 8.14) | | 52 | all pass (1 changed expectation) |
| test_keywords_4 | Boost, Support and the general keyword rules (8.4, 8.13, 8.1) | | 34 | all pass |
| **5 keyword files** | | | **217** | |
| test_reaudit_00 | the 10 abilities listed above | | 10 | all pass |
| **Total, 42 files** | | | **1,769** | **1,769 pass, 0 fail, 0 expected failures** |

## Changed expectations (step 3 (a): a rules correction merged on main)

There was one at checkpoint 2, described first. The round-10 rules fixes (November 19) changed more; they are
listed after it. Every changed test carries a comment that cites its rule.

**`test_keywords_3.ResistKeyword.test_1_9_5_damage_reduced_to_zero_is_still_dealt`**

- **Was:** the two `damage_dealt` rows, as (amount, taken), were `[(2, 0), (2, 0)]`.
- **Now:** `[(0, 0), (0, 0)]`.
- **The position.** Fire the Cannons! ("Deal 2 damage to chosen character.") hits Maudie - Exasperated
  Nursemaid. Maudie has Resist 2: her own Resist +1, plus Mrs. Incredible - Determined Rescuer's PULL
  BACK, "Your characters gain Resist +1". Merida - Formidable Archer's STEADY AIM is in play.
- **Why it changed.** The amount dealt is the total after damage modifiers. Rule 1.9.4.2 applies the
  damage modifiers to the base damage, 1.9.4.3 says "the resulting number is the total amount of
  damage", and 8.8.1 says Resist "modifies the amount of damage dealt". Rule 1.9.5 keeps damage reduced
  to 0 counted as "dealt", so both rows are still recorded and STEADY AIM still triggers. This is
  checkpoint 2 rules decision 5, "the amount of damage dealt is the total after modifiers". It was
  merged in main 2204038 (RULES-CHECK B14, "The amount dealt"), which changed the suite's own
  `test_event_patterns` 1.9.5 Merida example the same way.
- **The text on the other side** is 1.9.5's own example: "Smash deals 3 damage, but Namaari takes 0
  damage because of Resist +3." It restates Smash's text to show why Merida's ability triggers, while
  1.9.4.3 Example B, with the same cards, gives the total as 0. `engine-rs/docs/RULES-DECISIONS.md`
  section 9 sets out both sides and the decision.
- **The rest of the test is unchanged** and passes: STEADY AIM goes to the bag, and Maudie ends with 0
  damage. On a213a83 the engine gives `[(0, 0), (0, 0)]`. The new comment in the test cites the decision
  and the commit.

### Round 10 (lab main de2b629, November 19, 2026)

Each line gives the test, what it expected before, and the correction (the unit and its lab commit; the known issue
in engine-rs/docs/known-issues.json). No other assertion changed.

- **Decision 6, "Otherwise" after a declined "may"** (unit reveal_otherwise, lab 038222c; A11, A12; RULES-DECISIONS
  section 10). A declined revealed or looked-at card goes where "Otherwise" says:
  - `test_audit_02.Batch02Audit.test_belle_reflective_writer_city_adventures`: the deck after a decline was [top card,
    Bagheera - Cautious Explorer]; it is [Bagheera - Cautious Explorer, top card].
  - `test_audit_04.CeliaToCheshire` (Charles Muntz - Obsessive Explorer): a declined Kevin, unpinned before, is now
    pinned: its player puts it on the top or the bottom, and no lore is gained.
  - `test_audit_20.Audit20MightToMing.test_heroic_climber_find_a_friend_each_player_reveals_and_decides_for_their_own_card`:
    a declined Diablo - Watchful Raven went back on top; it goes to the bottom.
  - `test_audit_21.MoanaMollyMonterey.test_monterey_jack_watchful_ranger_reveals_top_card_character_to_hand_otherwise_bottom`:
    revealed and declined, the deck was ([], [Geese, Abuelita]); it is ([], [Abuelita, Geese]). Its last line pinned
    the declined first "you may reveal" (B11) until lab 6e038f1 changed it (the next section).
  - `test_reaudit_00.AbbyParkIntenseFan`: a declined match goes to the bottom (it was unpinned).
- **Decision 4, a mode that can't be done at all can't be chosen** (unit choose_one_modes_residue, lab 20ece2b; A09;
  RULES-DECISIONS section 8):
  - `test_audit_04.BuzzLightyear` (Buzz Lightyear - Providing Cover): with no action left in hand the play mode can't
    be done (1.7.7), so only the return mode is offered (it offered both).
  - `test_audit_09.ActionsAndSongs` (Firefly Swarm): with its condition false the second mode can't be chosen, and with
    no character of 2 strength or less the action resolves with no effect (it chose the second mode and did nothing).
  - `test_audit_27.Items` (Rivera Family Photo): with fewer than 10 cards in the discard only the mill is offered (both
    were, and the lore mode with 9 cards gained nothing).
- **Decision 4, Mamá Imelda** (unit mama_imelda_part_done, lab 1b2c3c4; A08): `test_audit_18.Audit18.test_mama_imelda_let_me_through_puts_3_discard_cards_on_the_bottom_or_banishes_her`
  expected her banished with 2 discard cards whichever mode was chosen; [A] now puts both on the bottom and she stays,
  [B] banishes her, and with an empty discard only [B] is offered.
- **Rule 5.2.6, naming a card** (unit port-A04, lab 3df321a; A04): `test_audit_03.ActivatedAudit.test_bruno_undetected_uncle_named_card_to_hand_and_3_lore_else_back_on_top`
  named full names; it names 'Big Nose' (a hit) and 'Black Heron' (a miss).
- **Rule 1.1.5, every card plays by its current printing** (unit catalog_current_text, lab 37fbae8; A17):
  - `test_audit_03` (Bruno's Return, and the Bruno Madrigal - Oasis Oracle test that plays it): the current printing
    makes the removal a "may", so the test accepts it, and declining chooses nothing.
  - `test_audit_15.JoshuaJoustingJudy` (Judy Hopps - Optimistic Officer): the whole ability is the "may", so accepting
    it and choosing the item are one resolve choice; the expectations are unchanged.
  - `test_audit_21.MoanaMollyMonterey.test_moana_of_motunui_readies_all_other_princesses_who_then_cannot_quest`: a ready
    Aurora - Regal Princess was restricted and no quest was offered; she is neither readied nor restricted, and her
    quest is offered (the set 9 text, 6.1.5.1).
- **Decision 2, Graveyard of Christmas Future** (unit empty_a_not_done, lab cbc312f; A05): `test_reaudit_00.GraveyardOfChristmasFuture`
  gains `test_another_chance_with_no_card_under_it_moves_nothing_and_the_location_stays`; its docstrings no longer
  call the case undecided.

### Round 10, after lab de2b629 (lab main b5b6c89, November 19, 2026)

- **Rules 6.1.4 and 6.2.5, a declined "you may reveal" leaves the later sentences to resolve** (unit declined_reveal,
  lab 6e038f1; B11; RULES-DECISIONS section 23). The reveal is its own sentence's "may", asked as a `vm_optional`
  after the ability's `resolve` (which no longer has a skip option), and declined, the top card is still checked:
  - `test_audit_06.Batch06CardAudit` (Dash Parr - Super Fast's FOLLOW ME!, two tests): the `resolve` skip option is
    gone; the reveal is a `vm_optional`; declined, "Otherwise" puts the top card into the discard (it stayed on top).
  - `test_audit_09.BoostAndUnder.test_fairy_godmother_stunning_transformation_non_character_goes_to_bottom_declined_reveal_stays`:
    a declined reveal left Abigail Callaghan on top; it now goes on to the play-or-bottom choice, and the unrevealed
    character may be played for free or goes to the bottom. The test's name predates the change.
  - `test_audit_21.MoanaMollyMonterey.test_monterey_jack_watchful_ranger_reveals_top_card_character_to_hand_otherwise_bottom`:
    declined, the deck was ([], [Geese, Abuelita]); the unrevealed Geese may now be taken ([Geese], [Abuelita]) or
    declined ([], [Abuelita, Geese]), and a non-character goes to the bottom.
  - `test_audit_29.SignedContractToSirPellinore` (Simba - King in the Making's TIMELY ALLIANCE, two tests): the reveal
    is a `vm_optional`; declined, the unrevealed character may still be played for free and exerted, or goes to the
    bottom (it stayed on top).
- No later unit of the round changed an audit_tests expectation.

## Expected failures (step 3 (b): a real engine error this checkpoint doesn't fix)

None. On main a213a83 the test above was the only failure, and it falls under (a). No test here is
marked `expectedFailure`.

## Plumbing changes (step 3 (c))

These were made in every file where they applied. No test name and no assertion changed, apart from the
one expectation above. (The checkpoint 2 docs commit later added the five one-line comments described
under "Passing tests to revisit"; they change no test.)

- **Engine and catalog.** The `sys.path.insert` of the scratch Python copy (`PYLAB`) is gone from
  test_audit_01, 02, 04, 11, 12, 19, 25, 26, 27, 28, 31, 32, 34 and 35, and from test_keywords_0 to 4.
  Their catalog loads now read `LAB / 'output/core/executable-graph.jsonld'`. So do the loads in
  test_audit_07, 08, 10, 13, 14, 16, 17, 18, 20, 23, 24 and 29, which used to take the folder of the
  imported engine. test_audit_03 used to load the catalog relative to the working directory, and
  test_audit_06 through `lab.ROOT`; both now use `LAB / ...` too.
- **Card data.** The absolute paths to `engine-rs/data/cards.json` and `executable.min.json` (in 34
  audit files) are now `LAB / 'engine-rs/data/...'`.
- **Batch lists.** These used to be read from `../batches/NN.txt` next to the scratch test folder. They
  are now read as `BATCHES / 'NN.txt'`, from the copies in `data/batches/`.
- **Imports.** Imports that these changes left unused were dropped: `sys`, `pathlib.Path`,
  `engine as engine_module` and `lab`. So were the `# noqa: E402` and "(the frozen copy)" comments on
  the import lines.
- **Module docstrings.**
  - The "Run from the frozen copy: cd .../scratchpad/pylab ..." instructions now read "Run from the lab
    root: python3 -B -m unittest audit_tests.<module>". test_audit_02 had no run line and gained one.
  - "the frozen copy" now reads "the lab's Python engine".
  - References to the notes now point at the copies in `data/`.
  - A closing line now says that the notes date from the audit, and points to this file.

## Passing tests to revisit: they pin a rejected or undecided behaviour

**Status on lab main b5b6c89 (November 19):** items 1 to 4 are corrected; items 1 to 3 were, by lab 038222c (decision 6), 1b2c3c4
(decision 4) and 37fbae8 (rule 1.1.5); see "Changed expectations", round 10. Of the four tests outside this package,
engine e21a76e corrected the Rust Aladdin & Genie test (decision 10), engine fd7c823 the Mamá Imelda test (decision
4), and lab cbc312f renamed and corrected the two test_zone_rules.py tests (now
`test_6_1_5_1_accepting_zero_cards_draws_nothing_as_declining_may_does` and
`test_6_1_5_1_empty_all_under_transfer_does_not_banish`). Item 4's question (B11) is decided by the rules text
(6.1.4, 6.2.5), and unit declined_reveal (lab 6e038f1) changed those three tests to the decided behaviour; see
"Changed expectations", round 10, after lab de2b629. So no test in this section still pins a rejected behaviour. The
text below is as the checkpoint 2 docs commit wrote it.

These tests pin behaviour that a recorded rules decision rejects (items 1 and 2), that the rules
contradict (item 3), or that the rules leave open (item 4). Their assertions were not changed, because
step 3 changes only failing tests. They pass on a213a83 because the Python behaves this way today. Items
1 to 3 must change in the same commit as the engine fix; item 4 must change once the question is
settled. Since the checkpoint 2 docs commit, each of the five tests in items 1 to 3 carries a one-line
comment, above its `def`, that names the decision or rule.

Outside this package four more passing tests pin a result a recorded decision rejects, and say nothing
about it: in engine-rs, `crates/engine/tests/lockstep_fixes.rs`
`aladdin_and_genie_put_cards_on_the_bottom_and_draw_one_more` (decision 10) and
`mama_imelda_puts_three_discard_cards_on_the_bottom_or_leaves` (decision 4); in the lab root,
`test_zone_rules.py` `test_6_1_3_accepting_zero_cards_differs_from_declining_may` (decision 10) and
`test_6_1_5_empty_all_under_transfer_completes_but_declining_may_does_not` (decision 2). The checkpoint 2
docs commit left them as they are: the Rust tests are engine-rs code, outside a docs-only commit, and
the two lab-root files are among the 104 files the final merge hashed after its lockstep runs
(engine-rs/docs/KNOWN-ISSUES-2026-11-18.md, H07).

1. **Decision 6, not implemented at checkpoint 2** (implemented since lab 038222c). "Otherwise" after a declined "may" takes the Otherwise branch (the
   official Prophetic Vision Q&A, `references/attack-of-the-vine-set-notes.txt`). Three tests pin a
   declined revealed card staying on top:
   - `test_audit_02.Batch02Audit.test_belle_reflective_writer_city_adventures`. In the subtests Begone!
     and Belle's City Guide, a declined card leaves the deck as [top card, Bagheera - Cautious
     Explorer]. Under decision 6 it is [Bagheera - Cautious Explorer, top card].
   - `test_audit_20.Audit20MightToMing.test_heroic_climber_find_a_friend_each_player_reveals_and_decides_for_their_own_card`.
     A declined Diablo - Watchful Raven stays on top; under decision 6 it goes to the bottom. The test's
     comment also argues for the current behaviour.
   - `test_audit_21.MoanaMollyMonterey.test_monterey_jack_watchful_ranger_reveals_top_card_character_to_hand_otherwise_bottom`.
     Revealed and declined, the Geese stay on top: ([], [Geese, Abuelita]). Under decision 6 the result
     is ([], [Abuelita, Geese]).

   The other look-alikes have no declined-card pin: Abby Park - Intense Fan (test_reaudit_00 leaves it
   unpinned), John Smith's Compass, Simba - King in the Making, and Charles Muntz - Obsessive Explorer
   (test_audit_04 leaves a declined Kevin unpinned).
2. **Decision 4, not implemented at checkpoint 2** (implemented since lab 1b2c3c4). A choose-one mode that can be done in part can be chosen (6.1.5.2,
   1.2.3). `test_audit_18.Audit18.test_mama_imelda_let_me_through_puts_3_discard_cards_on_the_bottom_or_banishes_her`
   puts 2 cards in the discard and expects Mamá Imelda banished whichever mode is chosen ("only 2
   cards: she is banished"). Under decision 4, choosing [A] puts both cards on the bottom and she stays.
3. **Not a recorded decision: a rules problem the checkpoint's review found** (fixed since lab 37fbae8). Rule 1.1.5 says "The most
   current updated information is the official version for gameplay." The catalog compiles each card's
   oldest printing. `test_audit_21.MoanaMollyMonterey.test_moana_of_motunui_readies_all_other_princesses_who_then_cannot_quest`
   pins the set 1 text of WE CAN FIX IT (data/allCards.json id 14): a ready Aurora - Regal Princess also
   gets "can't quest", and no quest is offered. The current set 9 text (id 1956) readies only the
   *exerted* other Princesses, "If you do, they can't quest".
4. **An open question, pinned as current behaviour** (RULES-CHECK's checkpoint 2 status block lists it
   among the open questions; KNOWN-ISSUES B11). Suppose a player declines a first "you may reveal the top
   card". Do the sentences after it still resolve on the
   unrevealed card? The case for resolving rests on 6.1.4 and 6.2.5; the case for nothing happening rests
   on 6.1.2 and 6.1.14.3. The Python does nothing, and so did Rust at the checkpoint review. Three
   tests pin that:
   - `test_audit_21 ... test_monterey_jack_watchful_ranger_...`: no reveal leaves the deck unchanged.
   - `test_audit_29.SignedContractToSirPellinore.test_simba_king_in_the_making_non_character_goes_to_the_bottom`:
     "a declined reveal changes nothing".
   - `test_audit_09.BoostAndUnder.test_fairy_godmother_stunning_transformation_non_character_goes_to_bottom_declined_reveal_stays`:
     "not revealed: stays on top".

## Notes in the files that later merges made out of date

**Round 10 (November 19).** The docs pass of lab main de2b629 updated the notes that called a now-fixed problem
open, without changing an assertion: the docstrings and comments of test_audit_00 (Andy's Room, A01), test_audit_14
(DO NO WRONG A20, FEEL BETTER A21, Jessie's own play A31), test_audit_17 (Little John, A09), test_audit_21 (Mirabel
A18, Mother Gothel A22), test_audit_34 (Woody, A19), test_reaudit_00 (Abby Park A11, Little John CO-1 A09, Morgana
decision 3) and test_keywords_4 (Boost with an empty deck, A27); and in `data/`, each entry's text gained a line
starting "Status on main (lab de2b629, engine 0d97bd6 ...)" that names the fix and its commits, with its
`program_matches_text`, `python_follows_rules`, `python` or `rust` value brought up to date and the audit's value
quoted: audit-notes 00 (Andy's Room; Aladdin & Genie's RULES-CHECK B4), 04 (Charles Muntz), 11 (Graveyard of
Christmas Future), 14 (DO NO WRONG, FEEL BETTER, Jessie), 17 (Little John), 21 (Mirabel, Morph, Mother Gothel), 26
(the two Randall Boggs, decision 9), 34 (Woody), reaudit-notes 00 (Abby Park, Graveyard, Little John, Morgana) and
keyword-notes 0 (Morph, two cases) and 4 (Boost with an empty deck, two cases). The final docs pass of the round (lab
b5b6c89, engine 41468d8) did the same for the later units and for the notes below that were fixed before this round:
the comment of test_audit_21's Monterey Jack test and the data notes of Dash Parr - Super Fast (audit-notes 06),
Fairy Godmother - Magical Benefactor (09), Monterey Jack - Watchful Ranger (21) and Simba - King in the Making (29)
for a declined reveal (B11); People Gonna Come Here (23, A32) and The Leviathan - Guardian of Atlantis (31, A25);
Look What You've Done (test_audit_17's docstring and comment, audit-notes 17: main 4b385be); TRIPLE SHOT
(test_audit_22's and test_reaudit_00's docstrings, audit-notes 22, reaudit-notes 00, keyword-notes 3: decision 5,
main 2204038); and RR-1 (test_reaudit_00's module docstring and its Goofy, Gosalyn, Rama and Tigger docstrings,
reaudit-notes 00: main 9a6b7fb). Each note gained a line starting "Status on main (lab b5b6c89, engine 41468d8 ...)".
Still out of date: the docstrings of test_audit_24 (Pluto - Rescue Dog), test_audit_26 (Raya - Headstrong) and
test_audit_27 (Robin Hood - Unrivaled Archer), which quote the cards' oldest printings, and test_audit_09's
Fairy Godmother test name (known issue H09).

The list below is as the checkpoint 2 docs commit wrote it; the items marked "round 10" are now fixed.

The notes in the test files and in `data/` date from the audit. These places say something that
checkpoint 2 has since changed:

- **test_audit_17** (module docstring and `test_look_what_youve_done_deals_2_damage_to_chosen_character`)
  says Look What You've Done's discard trigger is missing from the compiled program. Main 4b385be fixed
  it in both engines (RULES-CHECK B26). It is still unpinned.
- **test_audit_22** (module docstring) calls the amount TRIPLE SHOT deals into Resist an open question.
  test_reaudit_00 (module docstring and `MulanEliteArcher`) also lists it as a known problem. Decision 5
  decided it and main 2204038 implemented it: Mulan - Elite Archer's "the same amount" is the amount
  after Resist. It is still unpinned.
- **test_audit_17** (`test_little_john_sir_reginald_...`) and **test_reaudit_00** (`LittleJohnSirReginald`,
  CO-1) call a mode with no legal target open. Decision 4 decided it: only a mode that can't be done at
  all is unavailable. Round 10: implemented by lab b98c20f (A09); the notes are updated.
- **test_audit_02** (`test_baloo_carefree_bear_roll_with_it_draw_mode_each_player_draws`) says "one hand
  empty is an open question, RULES-DECISIONS section 2". Decision 4 decided it: the discard mode can be
  chosen, and both engines already allow that.
- **test_audit_04** (`test_charles_muntz_find_that_bird_...`) says "whether 'Otherwise' then applies is
  open". Decision 6 decided it: it applies, so a declined Kevin goes on the top or the bottom. Round 10:
  implemented by lab 038222c (A12), and the test pins it.
- **test_reaudit_00** (module docstring and test docstrings) is out of date on four more points:
  - The four RR-1 cases, Goofy - Marley's Clumsy Spirit, Gosalyn Mallard - The Quiverwing Quack, Rama -
    Vigilant Father and Tigger - Hunny Barbarian (the module docstring, and lines 160, 185, 313 and 340:
    "The already-ready case is NOT pinned (RR-1)"), list an already-ready character's "If you do"
    restriction as a known problem. Main 9a6b7fb fixed it in both engines (RULES-DECISIONS section 4).
    It is still unpinned here.
  - Abby Park - Intense Fan's declined match: decision 6 sends it to the bottom. Round 10: implemented by lab
    038222c (A11), and AbbyParkIntenseFan pins it.
  - `GraveyardOfChristmasFuture` says the text "does not decide" the case with no card under it.
    Decision 2 decided it: the location is not banished. Round 10: implemented by lab cbc312f (A05), and the
    class pins it.
  - `MorganaReformedSpellcaster` is "NOT pinned" as one of her own donors. Decision 3 decided it: she
    donates, and both engines already do. The lab suite pins it on a synthetic card with her text
    (test_other_referents.py `test_shift_damaged_morgana_contributes_and_recipient_does_not_donate`). Round 10:
    the docstrings now cite decision 3.
- **The tests in the section above** (Belle, Mike Wazowski, Monterey Jack, Mamá Imelda, Moana) describe
  the pinned behaviour as what the rules require; the one-line comment above each (docs commit) says
  otherwise.
- **`data/keyword-notes/3.json`** (the 1.9.5 Resist case) describes the pre-Resist amount that decision
  5 superseded. The last sentence of `references/RULES_OPEN_QUESTIONS.md` section 1 said the same; a
  dated correction note now follows it.
- **The Rust findings** throughout the notes describe Rust as it was on November 17 and 18. The
  checkpoint's merges have since changed much of it.

## The audit branches (ported in round 10)

At checkpoint 2 nine branches were unmerged: audit-card-names, audit-choose-one-modes, audit-chosen-records,
audit-condition-checks, audit-own-play-triggers, audit-program-mismatches, audit-ready-riders, audit-rule-kinds and
tool-scenario-parity. Round 10 ported the eight audit branches to main, one issue at a time (engine-rs
docs/known-issues.json, C01-C08); tool-scenario-parity is still unmerged. The Bruno test this section expected to
fail changed with the port of audit-card-names (lab 3df321a; "Changed expectations", round 10).

- **Any unit that changes card programs** must regenerate `output/core` and `engine-rs/data/executable.min.json`
  together. Otherwise the data checks in batches 08 to 35 fail and name the changed cards, by design.

## Results on main a213a83 (November 18, 2026, from the lab root)

- **This package:** `python3 -B -m unittest discover -s audit_tests -t . -p 'test_*.py'` gave
  `Ran 1769 tests in 2.887s` and `OK`. Before the step 3 (a) change, the same command gave
  `Ran 1769 tests in 2.943s` and `FAILED (failures=1)`; the one failure was the test above.
- **Each file alone** (`python3 -B -m unittest audit_tests.<module>`): all 42 gave OK, and the counts
  sum to 1,769.
- **The whole lab suite:** `python3 -B -m unittest` (13:48 to 13:51 EST) gave `Ran 2880 tests in
  197.676s` and `OK`. Discovery lists 2,880 tests: the 1,111 the suite had at a213a83, plus these 1,769.
  The checkpoint's final checks ran it again at 14:48 to 14:51 EST: `Ran 2883 tests in 163.307s`, `OK`
  (the 3 more are in `planner/test_encode.py`, another session's file, edited at 14:10;
  `planner/runs/checkpoint2-a213a83/python-suite.log`). With the five comments in place (docs commit) it
  ran twice more: the first run had one failure, the known flaky `planner/test_table_moves.py`
  `PageInvariants` (another session's file; engine-rs/docs/KNOWN-ISSUES-2026-11-18.md H05), and the
  second gave `Ran 2883 tests in 172.910s` and `OK` (`python-suite-docs-commit-1.log` and `-2.log` in
  the same folder). This package alone gave `Ran 1769 tests in 2.864s` and `OK`.
  None of them failed to import. This package sorts first in discovery, and all 1,769 of its tests had
  passed before the run's only output besides dots. That output was two `ResourceWarning`s about unclosed
  files, raised during the planner tests; the first names `planner/test_guest_match.py`.
- **The catalog.** The whole suite rewrites `output/core/` (some of its root tests save the catalog,
  for example `test_engine.py`), but with the same bytes: `executable-graph.jsonld` had sha256
  `65af41e36b31d01db81e41ab8afa2be5aa99e22d309aa3105f92bfeb2f7f39e9` before and after, the same as main
  2204038's. This package's runs leave it untouched.
- **An import spy** on the package run checked where everything came from. The 39 lab modules the tests
  use, and this package's own 43, were all imported from the lab root. The 34 catalog loads and all the
  card-data reads came from the lab's own files, and the batch lists from `data/batches`.

## Provenance and checksums

- **Origin.** Copied on November 18, 2026 from the session scratchpad. The tests came from
  `r5/audit-tests`, `r6/keyword-tests` and `r6/reaudit-tests`. The data came, byte for byte, from
  `r5/batches`, `r5/audit-notes`, `r6/keyword-notes` and `r6/reaudit-notes`.
- **`data/originals.sha256`** holds the sha256 of each original test file, under those relative names.
- **`SHA256SUMS`** holds the sha256 of every other file in this folder. The round-10 docs passes (November 19)
  regenerated it over the same 123 files, after the round's rules fixes and those passes changed some of them (last at
  lab b5b6c89, after declined_reveal's changes to test_audit_06, 09, 21 and 29); it was first written at the
  checkpoint 2 docs commit.
  It was first written when the package was moved; the docs commit changed this README and added the
  five comments (test_audit_02, 18, 20 and 21), and the file was regenerated over the same 123 files. To
  check them, run `shasum -a 256 -c SHA256SUMS` from this folder.
