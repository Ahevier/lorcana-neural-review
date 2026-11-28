# Known issues at a213a83 (checkpoint 2)

November 18, 2026. `engine-rs` main `a213a83` (the singing squash, the last engine commit of this checkpoint). This is a list for Alex and the main session, not a work queue: it says what is still wrong or unsettled, where, and how we know.

- **Rules govern.** The authority is `references/rules-2026-10.txt`, the cards' current text (1.1.5) and the official rulings in `references/` (1.1.4). The Python engine is a guide.
- **Rechecked at a213a83.** Every item was checked against the code and tests at a213a83 (file and line numbers below are a213a83's), the merge commit messages since `d51421e`, the final lockstep runs `planner/runs/lockstep-a213a83` and `-r2`, and the unmerged branches. Items fixed by a merge are not listed (see the recheck table below). What an item says about other documents (RULES-CHECK, RULES-DECISIONS, `references/RULES_OPEN_QUESTIONS.md`, `audit_tests/`) is as they stand at the docs correction, the docs-only commit after the checkpoint 2 docs commit (`583c5ec`).
- **"Both"** means both engines play it wrong, usually because both read the same compiled program (`output/core`, `engine-rs/data/executable.min.json`). **"Fixed on unmerged X"** means the fix exists only on that branch; main still has the issue.
- Ids like SS-1 or PC-11 in the sources are the round-7 planning pass's, kept for cross-reference; its files are copied to `planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/` (H03). Baymax - Amped Up's SUPERCHARGE was rechecked and is not listed: b96b0e9 implemented it (B08 keeps its one open question).
- **Changed since the docs commit.** The docs commit added the two issues the final checks found, D14 and E10. It had also counted A27, A28 and A44 as open questions (B14 to B16) and kept decision 9 open (B09). The rules text decides all four, so the docs correction records them in RULES-DECISIONS (§15, §16, §17 and §13) and counts them here as card issues: A27, A28 and A44 again, and A45 for decision 9. None is implemented yet. The ids B09 and B14 to B16 are not used.
- The same items, machine-readable: `docs/known-issues-2026-11-18.json`. Both files are generated from one list by `planner/runs/checkpoint2-a213a83/known-issues-generator/gen_known_issues.py` (run from the lab root: `python3 -B planner/runs/checkpoint2-a213a83/known-issues-generator/gen_known_issues.py engine-rs/docs`).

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

## Recheck of the planning pass's pending checks

The planning pass listed 19 checks of fixes that sat on a branch (written at b96b0e9). At a213a83:

| Check | What | Branch | At a213a83 |
|---|---|---|---|
| PC-01 | Duo Shift keeps both bases' damage | fix-under-pile-and-last-known | fixed, 3d2ff53 (test r5_a_duo_shift_keeps_the_damage_of_both_characters) |
| PC-02 | Leaving play to hand, deck or inkwell is leaving play; the state check after a card leaves; a stack's player orders it | fix-zone-moves | fixed, 103af34 (tests b20_returned_or_inked_characters_leave_play, leaving_play_ends_a_willpower_bonus_at_the_next_check, hades_lets_a_stacks_player_order_it; guest-grok2-v4/g0102 and guest-grok4-v4/g0114 ok). The order question stays open (B02) |
| PC-03 | Challenge damage and keywords (SPIKE SUIT, Challenger, takes-no-damage dealt none, the 6.5.7 choice, can't gain, the barrier) | fix-keywords-and-challenge-damage | fixed, 0c786d6, the "dealt none" half in both engines too (b14_nothing_is_dealt_to_a_character_that_takes_no_damage). RULES-CHECK B15 and B29 stay open (B01, B03 here) |
| PC-04 | Granted triggered abilities; a Duo keeps its bases' grants | fix-tail-challenge | fixed, 3ed04dc (r5_a_gained_triggered_ability_triggers_this_turn, r5_duo_shift_keeps_the_abilities_its_bases_gained). The loader still skips granted abilities (D10) |
| PC-05 | Outcome sets (a first pick with no target, Vine Pod, ready restrictions, STONE BY DAY and Angela, moves to where a character is) | fix-outcome-sets | fixed, 9a6b7fb (its nine named tests); one STONE BY DAY implementation since b96b0e9. Honey Lemon's program stays (A16) |
| PC-06 | Tail-play (moves by effects, "that location", The Game's Afoot!, Visiting Christmas Past, ink-drop actions, Elisa Maza's floor, Firefly Swarm's base case) | fix-tail-play | fixed, 9c499f0 (its named tests; one RULE_PRINTED_FLOOR, 106). Firefly Swarm replayed stays (D04) |
| PC-07 | Tail-other (Carl's House, when Resist is read for "[A] to deal 2 damage") | fix-tail-other | fixed, 8d81a3a (discard_for_damage_reads_resist_as_its_ability_kind_requires, carls_house_moves_a_character_from_here_and_gains_lore) |
| PC-08 | Timed grants and legality (Powhatan's Staff, One Last Hope, Winterspell, 8.1.2, timed auras past 16, Duo effects, Donald Duck - Taxi Driver) | fix-timed-grants-and-legality | fixed, 36368d3 (its named tests; corpus-r1/c00582, c02805, c04079, c06311, corpus-r2/c07980, c05294, c09264 ok). Residues: A34 (Duo position), A29 (next-turn grants), D02 (Duo limit records); Mrs. Incredible - Super Stretchy and "can't be dealt damage" have no named test |
| PC-09 | End of turn and the bag; Baymax - Amped Up's SUPERCHARGE; compare_lockstep's NOT COMPARED | fix-end-of-turn-and-bag | fixed, b96b0e9 (baymax_* tests, until_the_start_of_your_next_turn_ends_after_the_readying, stone_by_day_stops_an_effect_from_readying; corpus-r1/c09146, corpus-r2/c05385, c05519 ok). Residues: E03, B08 |
| PC-10 | Singing (+N to sing, a Singer with no number, Sing Together through instructions, 8.1.2 for Singer) | fix-singing | fixed, a213a83 (b11_* tests, rule_8_1_2_a_shorter_singer_grant_ceases_and_does_not_come_back, sing_together_through_an_instruction_offers_every_group; Python GainedSingerChecks; the 11 task games ok). Beyond 512 groups stays (D06) |
| PC-11 | Name conditions and naming a card | audit-card-names | still open: unmerged (A02, A03, A04) |
| PC-12 | Choose-one: a mode with no legal choice | audit-choose-one-modes | still open: unmerged (A09, A10; A08 is on no branch) |
| PC-13 | Which picks are "chosen"; the flag-bit collision | audit-chosen-records | still open: unmerged (A44); its F_NO_CHOICE (bit 29) collides with main's F_UNDER_REQ |
| PC-14 | Conditions before the "may"; the empty inkwell | audit-condition-checks | still open: unmerged (A43, A45) |
| PC-15 | "Whenever you play a ..." sees its own play | audit-own-play-triggers | still open: unmerged (A31; A30 is on no branch) |
| PC-16 | Program mismatches | audit-program-mismatches | still open: unmerged (A01, A19-A24) |
| PC-17 | Ready riders (Mirabel, Raya, Moana) | audit-ready-riders | "If you do" needs a real ready: fixed on main, 9a6b7fb. Mirabel still open: unmerged (A18). Moana and Raya: the branch follows the oldest printing (A17, C07) |
| PC-18 | Rule kinds (Anna - Soothing Sister, FOOLS! from the hand) | audit-rule-kinds | still open: unmerged (A36, A37, A38, D11); FOOLS! from the discard is on no branch |
| PC-19 | After all merges: one implementation per mechanism, leftover games, the quotas | (all) | not reached: no audit branch is merged. The only diverged games at a213a83 are the 7 search-budget games (F01); the rest of (f) is outcome mismatches in games that replay to the end (F02-F04) and old recordings (F05-F08) |

The other sources marked "fixed on a pending branch" outside these checks: DC-30 (Sing Together through instructions) fixed by a213a83 up to 512 groups (rest: D06); KW-30 and ELB-10 (engine agreement on B29 and B20a) fixed by 0c786d6 and 103af34 (the questions stay open: B03, B02); KW-23 (the empty inkwell) still on unmerged audit-condition-checks (A45).

## (a) Core cards that don't yet do what their text says

Each item gives the printed text (data/cards.json; the current printing where it differs, A17), the rule, which engine is wrong now and the evidence. Problems of one mechanism that reach many cards (slot identity, the Duo carry-over, capacities, Sing Together groups, the loader) are in (d), with their cards. A27, A28, A44 and A45 rest on rules decisions the docs correction recorded (RULES-DECISIONS §15, §16, §17 and §13).

**A01. Andy's Room - Home Base gives its bonus to itself.** Wrong: both engines. Open on main; fixed on unmerged audit-program-mismatches (045b4d7, PM-1).
- Andy's Room - Home Base, ANDY'S FAVORITE: "While you have only 1 character here, they get +2 ⛉ and +1 ◊."
- Rules: 1.2.1 (card text); 6.1.13.5 and its Example B (Pride Lands - Pride Rock: the characters here get the bonus).
- Now: The compiled static has scope "self", so the location gets +2 ⛉ and +1 ◊ (10 ⛉, 2 ◊), its player gains 2 lore from it in the Set step (3.2.2.2), and the one character there gets nothing. Both engines read the same program.
- Evidence: engine-rs/data/executable.min.json at a213a83: ANDY'S FAVORITE static `"scope": "self"`; commit 8d81a3a, known issues carried: corpus-r2/c06144 and c08895 pass only because both engines read the same program; Carl Fredricksen's draw at Andy's Room reads 2; branch audit-program-mismatches 045b4d7: scope "here"; test pm1_andys_room_gives_its_only_character_plus_2_willpower_and_1_lore.
- Source: merge 8d81a3a known issues; merge 36368d3 known issues; planning pass PC-16 (AL-27, ELB-28, ELC-19).

**A02. Ariel - Collector of Oddities and Spyglass Hat: the different-name check is always true (Rust).** Wrong: Rust. Open on main; fixed on unmerged audit-card-names (efcc3fe).
- Ariel - Collector of Oddities, ONE OF A KIND: "Whenever you play an item, if the item you played has a different name than each other item you have in play, draw a card."
- Spyglass Hat, HAT COUTURE: "Whenever you play this or another item, if the item you played has a different name than each other item you have in play, you may put a card from your hand into your inkwell facedown and exerted."
- Rules: 1.2.1; 5.2.6 (names, not versions); 6.2.4 (the "if" is checked as the ability resolves).
- Now: `Pred::UniqueName => true`: Ariel always draws and the Hat always offers the ink, also for a second Spyglass Hat or a second Signed Contract. Python compares names.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3928 at a213a83 (`Pred::UniqueName => true`); commit 8d81a3a, known issues carried ("stubs"); branch audit-card-names efcc3fe; test same_name_and_different_name_conditions_compare_names.
- Source: merge 8d81a3a known issues; planning pass PC-11 (ELB-31, SP2-1, SP6-9).

**A03. Jukebox never triggers (Rust).** Wrong: Rust. Open on main; the stub is fixed on unmerged audit-card-names (efcc3fe); one case stays wrong after that merge.
- Jukebox, ON REPEAT: "Once during your turn, whenever you play a song, if it has the same name as another card in your discard, you may ready chosen character. If you do, they can't quest for the rest of this turn."
- Max Goof - Chart Topper, NUMBER ONE HIT: "... play a song card with cost 4 or less from your discard for free, then put it on the bottom of your deck instead of into your discard."
- Rules: 1.2.1; 5.2.6.1; 6.2.4; 6.1.6 ("another").
- Now: `Pred::NameInDiscard => false`: ON REPEAT never triggers in Rust.
- After the card-names merge: `event_name_in_discard` counts one copy fewer whenever a card with the song's id is in the discard. When the song went to the bottom of the deck (Max Goof - Chart Topper, Lady Tremaine - Sinister Socialite: cleanup to the bottom, 4b385be) and exactly one other copy is in the discard, it still reads false; Python reads true.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3929 at a213a83 (`Pred::NameInDiscard => false`); commit 8d81a3a, known issues carried; branch audit-card-names efcc3fe, commit message ("copies share a card id here, so one card with the song's id in the discard is taken to be the song itself").
- Source: merge 8d81a3a known issues; planning pass PC-11, CG-3 (AL-3).

**A04. Bruno Madrigal - Undetected Uncle names a full name, never a name (both).** Wrong: both engines. Open on main; fixed on unmerged audit-card-names (efcc3fe, with a Python patch).
- Bruno Madrigal - Undetected Uncle, YOU JUST HAVE TO SEE IT: "⟳ — Name a card, then reveal the top card of your deck. If it's the named card, put that card into your hand and gain 3 lore. Otherwise, put it on the top of your deck."
- Rules: 5.2.6 (the name line only; the version is ignored); 5.2.6.1-5.2.6.2 (Example B is this ability: naming Flotsam matches Flotsam & Jetsam).
- Now: Both engines name a card by its full name (name and version) and compare full names, so "Boo" can't be named and Boo - Human Child never matches Boo - In Disguise. Rust also lists the names in the deck's own order, so the order of the options shows hidden deck order to whoever reads the move list.
- At merge: The Bruno test in audit_tests/test_audit_03.py names full names and must change with the patch; planner/test_play_server.py `test_f11` (another session's file) saw 2,789 names before, 1,417 after.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:804-805 (RV_NAME compares `full_name`) and 4220-4233 (options in deck order) at a213a83; branch audit-card-names efcc3fe; test bruno_undetected_uncle_names_a_name_not_a_version.
- Source: planning pass PC-11 (AL-1, AT-3), AL-2 (other owner).

**A05. Graveyard of Christmas Future - Lonely Resting Place is banished with nothing under it (decision 2).** Wrong: both engines. Open on main and on every branch.
- Graveyard of Christmas Future - Lonely Resting Place, ANOTHER CHANCE: "At the start of your turn, you may put all cards from under this location into your hand. If you do, banish this location."
- Rules: decision 2 (this checkpoint); 6.1.5.1 ("[A] is required as a part of the resolving effect"); 6.1.1 (an effect that didn't happen has not fully resolved).
- Now: With nothing under it, putting "all cards" into the hand moves no card, so [A] did not happen and the location stays. Both engines banish it.
- Pins of the old result: Python test_zone_rules.py `test_6_1_5_empty_all_under_transfer_completes_but_declining_may_does_not` (a synthetic card with ANOTHER CHANCE's text: accepting with nothing under banishes the location); it doesn't say that decision 2 rejects that (H07). No Rust test names this card, and the audit tests use a pile with cards in it.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3047-3079 `lab_take_under` (success = cards moved, but lines 3077-3078 banish the host whenever op flag bit 9 is set); zone_rules.py:391-402 `zone_take_under` (success True and `_remove` whenever `banish_source`).
- Source: checkpoint decision 2; planning pass SS-1 (DC-1, AT-7).

**A06. Aladdin & Genie - Mischievous Pals draws 1 after putting 0 cards (decision 10).** Wrong: both engines. Open on main and on every branch.
- Aladdin & Genie - Mischievous Pals, SLEIGHT OF HAND: "When you play this character, you may put any number of cards from your hand on the bottom of your deck in any order. If you do, draw that number of cards plus 1."
- Rules: decision 10 (this checkpoint); 6.1.1; 6.1.5.1 and its Example B ("If the player chooses not to do [A] ... they don't draw").
- Now: Putting 0 cards is a legal choice ("any number") that does not do [A], so "If you do" is false and nothing is drawn. Both engines draw 1.
- Pins of the old reading: lockstep_fixes.rs `aladdin_and_genie_put_cards_on_the_bottom_and_draw_one_more` (line 1711; its second half), test_zone_rules.py `test_6_1_3_accepting_zero_cards_differs_from_declining_may`. Neither test says that it pins a result decision 10 rejects (H07). RULES-CHECK B4 records decision 10 and these pins in its checkpoint 2 status line.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:1038-1040 `lab_hand_bottom` (draws `lk_count + amount`, success 1, after 0 cards); zone_rules.py:673-681 (`zone_hand_bottom`; its comment "Choosing a number of zero completely performs 'any number'").
- Source: checkpoint decision 10; merge 9a6b7fb ("Kept as before: RULES-CHECK B4"); planning pass SS-1 (ELB-1).

**A07. Aladdin & Genie - Mischievous Pals: Rust puts the cards on the bottom only in hand order.** Wrong: Rust. Open on main and on every branch.
- Aladdin & Genie - Mischievous Pals, SLEIGHT OF HAND: "... on the bottom of your deck in any order ..."
- Rules: 1.2.1 (card text "in any order"); 7.2.3 and its example (the player orders the cards).
- Now: The bottom picks are offered from the last card put onwards, in hand order, so each set of cards reaches the bottom in one order only. Python offers every order.
- Seen in the corpus: 11 outcome-set mismatches at a213a83, all Python-only (section (f), F02). For corpus-r1/c04287 and corpus-r2/c07651 Python reaches 17 positions and only 9 distinct ones once deck order is ignored, the 9 Rust reaches: the 8 Python-only positions differ only in deck order.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:3853-3861 (`ZH_BOTTOM` lists `Choose(i)` for `i in lk_offset..hand_len`); planner/runs/lockstep-a213a83/outcome_checks.jsonl and planner/runs/lockstep-a213a83-r2/outcome_checks.jsonl (the 11 games in F02).
- Source: planning pass SS-5 (ELA-4, ELB-2, SP5-7); merge b96b0e9 (c07651 was attributed to B4 there; it is the order).

**A08. Mamá Imelda - No-Nonsense Ancestor is banished with 1 or 2 discard cards (decision 4).** Wrong: both engines. Open on main and on every branch.
- Mamá Imelda - No-Nonsense Ancestor, LET ME THROUGH: "When you play this character, put 3 cards from your discard on the bottom of your deck in any order or banish her."
- Rules: decision 4 (this checkpoint); 6.1.5.2 (no "completely"); 1.2.3 (do as much as possible); 6.1.2.
- Now: With 1 or 2 cards in the discard, [A] can be done in part, so it can be chosen and is done as far as possible (those cards go to the bottom, she stays). Both engines banish her. With 0 cards only [B] can be chosen, but both still offer [A] (it then banishes her, so the result is the same).
- Pins of the old result: lockstep_fixes.rs `mama_imelda_puts_three_discard_cards_on_the_bottom_or_leaves` (line 3757, its 2-card half); audit_tests/test_audit_18.py (Mamá Imelda). The unmerged audit-choose-one-modes branch still calls a part-performable mode an open question; its tests named "..._keep_the_current_behaviour" pin that. The audit test now carries a one-line comment naming decision 4; the Rust test doesn't say so (H07).
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:3123-3129 `zt_start` (`zt_fallback && pool < zt_count` banishes the source); engine-rs/crates/engine/src/game.rs:1665-1667 (`Pending::Branch` always offers both modes); zone_rules.py:456-460 (`fallback_banish_source` when the pool is short).
- Source: checkpoint decision 4; planning pass CO-1 (DC-4, AL-8, AT-5).

**A09. Choose-one modes that cannot be done are offered (Little John - Sir Reginald and the others).** Wrong: both engines. Open on main; partly fixed on unmerged audit-choose-one-modes (55d87a0, 659ebd3).
- Little John - Sir Reginald, WHAT A BEAUTIFUL BRAWL!: "When you play this character, choose one: • Chosen Hero character gains Resist +2 this turn. • Deal 2 damage to chosen Villain character."
- Firefly Swarm, (action): "Choose one: • Banish chosen character with 2 ¤ or less. • If 2 or more other cards were put into your discard this turn, banish chosen character."
- Rivera Family Photo, HONOR THE PAST: "⟳, 1 ⬡ — Choose one: • Put the top 2 cards of your deck into your discard. • If you have 10 or more cards in your discard, gain 1 lore."
- Trust In Me, (action): "Choose one: • Each opposing character gets -1 ◊ until the start of your next turn. • Each opponent chooses and discards 2 cards."
- Rules: 6.1.5.2 and its Megara example; 6.7.3, 6.1.3.1, 8.15.1 (a choice with no legal option); decision 4 (a mode that can't be done at all can't be chosen; one done in part can); 6.1.16.2, 6.7.2.1 (a false "if" does nothing); decision 2 (an "all/each" instruction over nothing is not done; the planning pass applies it to modes); 1.7.7 (no mode open: no effect).
- Now: Main offers every mode of every "choose one" (15 branch programs). Little John with no Hero in play may take the Hero mode, do nothing, and spare his own Villain. Decision 4 (RULES-DECISIONS §8) rules that mode out, since it can't be done at all, so that half of decision 4 is not implemented on main either (its other half, Mamá Imelda, is A08). Other cards: Baloo - Carefree Bear, Buzz Lightyear - Providing Cover, Woody - Helping a Friend, Camilo Madrigal - Prankster, Mrs. Incredible - Super Stretchy, Education or Elimination, Hidden Trap, Kit Cloudkicker - Sure Shot, Make the Potion, Tod - Playful Kit, Tramp - Quick on His Feet.
- On the branch: audit-choose-one-modes closes a mode whose required choice has no legal option (Little John with no Hero, a mode whose only candidates have Ward). It keeps open, on purpose, a mode with a false "if" (Firefly Swarm, Rivera Family Photo), a mode acting on an empty group (Trust In Me) and an unpayable "may" mode. The round-7 planning pass reads decisions 4 and 2 as ruling those out too (a false "if" or an "all/each" over nothing does nothing, so the mode can't be done at all). That goes further than the decisions as recorded, which speak of a mode done in part (4) and of an [A] instruction over nothing (2); no branch closes them.
- Corpus: The branch reported 257 corpus-r1 and 276 corpus-r2 recorded games that took a mode it forbids; they turn into python_error until the corpora are re-recorded.
- Evidence: engine-rs/crates/engine/src/game.rs:1665-1667 and crates/engine/src/lab_exec.rs:1506-1523 (every mode offered); resolution.py (vm_branch offered for every branch); branch audit-choose-one-modes 55d87a0, 659ebd3 (tests choose_one_*; tools/choose_one_scan.py, choose_one_remap.py).
- Source: planning pass PC-12 (DC-16), CO-2 (AL-9), CO-1 (DC-5).

**A10. Do You Want to Build A Snowman? and This Is Business: Rust lets the card's player choose the mode.** Wrong: Rust. Open on main; fixed on unmerged audit-choose-one-modes (55d87a0).
- Do You Want to Build A Snowman?, (song): "Chosen opponent chooses YES! or NO!: • YES! You gain 3 lore. • NO! They choose a character of theirs and put that card on the bottom of their deck."
- This Is Business, (action): "Chosen opponent chooses one: • They reveal their hand and discard a card of your choice. They get 2 ink drops. • You draw a card and get 2 ink drops."
- Rules: 1.2.1 (card text: the opponent chooses); 1.4.3.
- Now: A `choice_mode` op waits on `Pending::Branch`, and `to_move` gives that to `frame.controller`, the card's player. Python gives the choice to the opponent. Lockstep feeds the recorded moves without checking who makes them, so it can't show this.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:1506-1513 (ChoiceMode -> Pending::Branch) and crates/engine/src/game.rs:1618-1640 (`to_move`: `_ => self.frame.controller`); choice_rules.py:128-133 (`choice_mode`: `selection["player"] = 1 - owner`); branch audit-choose-one-modes 55d87a0 (`Frame::branch_opp`; test opponent_choices_are_made_by_the_opponent).
- Source: branch audit-choose-one-modes commit message; found again while rechecking at a213a83.

**A11. Abby Park - Intense Fan and five look-alikes keep a declined card on top (decision 6).** Wrong: both engines. Open on main and on every branch.
- Abby Park - Intense Fan, DREAM COME TRUE: "When you play this character, reveal the top card of your deck. If it's a character card with Singer or a song card, you may put it into your hand. Otherwise, put it on the bottom of your deck."
- Belle - Reflective Writer, CITY ADVENTURES: "... you may put it into your hand. Otherwise, put it on the bottom of your deck."
- John Smith's Compass, YOUR PATH: "... you may put it into your hand. Otherwise, put it on the bottom of your deck."
- Mike Wazowski - Heroic Climber, FIND A FRIEND: "... each player reveals the top card of their deck. If it's a character card, they may put it into their hand. Otherwise, put it on the bottom of their deck."
- Monterey Jack - Watchful Ranger, BIRD'S-EYE VIEW: "... you may put it into your hand. Otherwise, put it on the bottom of your deck."
- Simba - King in the Making, TIMELY ALLIANCE: "... you may play that character for free and they enter play exerted. Otherwise, put it on the bottom of your deck."
- Rules: decision 6 (this checkpoint): the official Prophetic Vision Q&A, references/attack-of-the-vine-set-notes.txt (about lines 1285-1290), 1.1.4.
- Now: A revealed card of the named kind that the player declines stays on top; decision 6 sends it to "Otherwise" (the bottom). The compiled programs carry `on_decline: "top"`, and both engines follow them. Prophetic Vision, Let's Get Dangerous and Fairy Godmother - Magical Benefactor already send it to the bottom. A declined first "you may reveal" (Monterey Jack, Simba) is open question B11, not this item.
- Pins and docs: Three passing audit tests pin the rejected result (Belle - Reflective Writer, Mike Wazowski - Heroic Climber, Monterey Jack - Watchful Ranger; audit_tests/README.md); each now carries a one-line comment naming decision 6. RULES-CHECK B5, B5a and B5b record decision 6 in their checkpoint 2 status lines.
- Evidence: engine-rs/data/executable.min.json: `on_decline: "top"` for these six (Big Book of Hunny and Pongo - Determined Father carry it too, but have no "may"); reveal_rules.py:132, 136, 161 (`compile_reveal` writes `on_decline: "top"`).
- Source: checkpoint decision 6; planning pass RO-1 (DC-8, ELB-24, AT-4).

**A12. Charles Muntz - Obsessive Explorer: a declined Kevin stays on top with no choice (decision 6).** Wrong: both engines. Open on main and on every branch.
- Charles Muntz - Obsessive Explorer, FIND THAT BIRD!: "Whenever this character quests, look at the top card of your deck. If it's a character card named Kevin, you may reveal it and put it into your hand to gain 3 lore. Otherwise, put it on either the top or the bottom of your deck."
- Rules: decision 6 (this checkpoint).
- Now: Declining a Kevin ends the ability with the card on top (`conditional_rest`); by decision 6 "Otherwise" applies, so the player chooses top or bottom.
- Evidence: engine-rs/data/executable.min.json: FIND THAT BIRD! `reveal_look` with `"conditional_rest": true`; engine-rs/crates/engine/src/lab_reveal.rs `rv_resume` (`conditional_rest`); reveal_rules.py `resume_reveal`.
- Source: checkpoint decision 6; planning pass RO-1.

**A13. Stitch - Rock Star draws although "exert them" could not be done (Rust).** Wrong: Rust. Open on main and on every branch.
- Stitch - Rock Star, ADORING FANS: "Whenever you play a character with cost 2 or less, you may exert them to draw a card."
- Rules: 6.1.5.1 ("[A] to [B]"); 5.1.1.2 (an exerted card is turned sideways; it can't be exerted again).
- Now: Exerting a character that is already exerted (a Bodyguard character played exerted, or the second of two Rock Stars) exerts nothing, so nothing is drawn. Rust draws; Python doesn't.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:2118-2132 (the Exert arm exerts only a ready card but never sets `frame.success = 0`); planner/runs/lockstep-a213a83: corpus-r1/c01264 segment 49, outcome check Rust-only 1 (two Rock Stars, Woody - Waiting for a Friend: Rust reaches a position with two draws).
- Source: planning pass SS-2 (ELB-3, SP5-8).

**A14. The Queen - Devious Disguise and Scar - Finally King continue after a draw that did not happen.** Wrong: both engines. Open on main and on every branch (Rust for both cards, Python for Scar).
- The Queen - Devious Disguise, EVIL SCHEME: "When you play this character, you may draw a card. If you do, each opponent gains 2 lore."
- Scar - Finally King, STICK WITH ME: "At the end of your turn, if this character is exerted, you may draw cards equal to the ¤ of chosen Ally character of yours. If you do, choose and discard 2 cards and banish that character."
- Rules: 6.1.5.1 and Example B; 1.12.1 (drawing).
- Now: With an empty or short deck the draw is not completely done, so [B] must not follow. Rust's draw arms never set `frame.success`, so [B] runs for both cards; Python is right for The Queen (`choice_draw`) and wrong for Scar (`linked_draw` sets no success).
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:1858-1879 (draw arms; `success` left at 1); linked_rules.py `execute_linked`, `linked_draw` branch.
- Source: planning pass SS-3 (SP4-8).

**A15. Jack-Jack Parr - Incredible Potential gets the action-or-item branch with an empty deck (Rust).** Wrong: Rust. Open on main and on every branch.
- Jack-Jack Parr - Incredible Potential, WEIRD THINGS ARE HAPPENING: "At the start of your turn, you may put the top card of your deck into your discard. If its card type is: • character, this character gets +2 ¤ this turn. • action or item, this character gets +2 ◊ this turn. • location, banish chosen character."
- Rules: 1.2.3; 6.1.2; 1.2.1.
- Now: With no card put into the discard there is no "its card type", so no branch applies. Rust starts `last_type` at 0 and its match sends 0 to the action branch (+2 ◊). Python gives no branch.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:2705 (`last_type = 0`) and 2722-2727 (`_ => (op.b_act, ...)`).
- Source: planning pass SS-4 (SP2-6).

**A16. Honey Lemon - Testing the Limits: "get 1 ink drop" is compiled outside "If you do".** Wrong: both engines. Open on main and on every branch; unreachable today.
- Honey Lemon - Testing the Limits, ADVANCED CHEMISTRY: "When you play this character and whenever she quests, you may banish chosen item of yours. If you do, draw a card and get 1 ink drop."
- Rules: 6.1.5.1 (all of [B] depends on [A]); 6.1.5.
- Now: The program is `optional [banish own item, effect_block{draw, requires_previous}, gain_drops]`. It can't be reached: with no item the "may" can't be accepted (9a6b7fb in Rust, `_choices` in Python), and with an item [A] happens. The program is still wrong.
- Evidence: engine-rs/data/executable.min.json (ADVANCED CHEMISTRY ops); commit 9a6b7fb, known issues carried.
- Source: merge 9a6b7fb known issues; planning pass CT-2 (ER-42).

**A17. Six cards are compiled from their oldest printing; rule 1.1.5 makes the current text official.** Wrong: both engines. Open on main and on every branch.
- Moana - Of Motunui, WE CAN FIX IT (current, set 9, data/allCards.json id 1956): "Whenever this character quests, you may ready your other exerted Princess characters. If you do, they can't quest for the rest of this turn."
- Raya - Headstrong, NOTE TO SELF, DON'T DIE (current, id 2063): "During your turn, whenever this character banishes another character in a challenge, you may ready this character. If you do, she can't quest for the rest of this turn."
- Robin Hood - Unrivaled Archer, FEED THE POOR (current, id 2098): "When you play this character, if an opponent has more cards in their hand than you, you may draw a card."
- Bruno's Return, (current, id 1965): "Return a character card from your discard to your hand. You may remove up to 2 damage from chosen character."
- Pluto - Rescue Dog, TO THE RESCUE (current, id 1952): "When you play this character, you may remove up to 3 damage from chosen character of yours."
- HeiHei - Persistent Presence, HE'S BACK! (current, id 2521): "When this character is banished in a challenge, return this card from your discard to your hand."
- Rules: 1.1.5 ("The most current updated information is the official version for gameplay"); 1.1.4; 6.1.5.1 Example C (the rules document itself quotes a current printing).
- Now: lab.py `normalize` and official_identity.py `canonicalize_official_cards` keep the oldest printing, so engine-rs/data/cards.json and both engines carry the older texts. Effects today: Moana's accept restricts every other Princess, ready ones included (the current text restricts only the exerted ones it readied); Robin Hood draws with no "may"; Bruno's Return's removal can't be declined; Pluto's target isn't "chosen". Raya matches her current text except when she is already ready. 13 more cards have a later printing whose wording differs; the planning pass expects no program change for them (not checked).
- Branch interaction: audit-ready-riders changes Moana and Raya so the restriction applies even when the ready is declined. That follows the old text; the current text ("If you do") supersedes it (C07).
- Pin of the old text: audit_tests test_audit_21 `test_moana_of_motunui_readies_all_other_princesses_who_then_cannot_quest` pins the set 1 text (a ready Aurora - Regal Princess also can't quest); it now carries a one-line comment saying so.
- Evidence: data/allCards.json ids 1956, 2063, 2098, 1965, 1952, 2521 (current texts) against engine-rs/data/cards.json (the older texts); engine-rs/data/executable.min.json: Moana `group ... ready, no_quest` inside one optional; Robin Hood `draw` with `"optional": false`.
- Source: planning pass CT-1 (AT-8).

**A18. Mirabel Madrigal - Family Guardian readies herself instead of "them".** Wrong: both engines. Open on main; fixed on unmerged audit-ready-riders (18f4870, RR-2).
- Mirabel Madrigal - Family Guardian, MIRACULOUS PROTECTION: "Whenever you remove damage from one of your characters, you may ready them. If you do, they can't quest or challenge for the rest of this turn."
- Rules: 6.1.11 ("them" is the character the damage was removed from); 1.2.1.
- Now: The compiled `ready` op selects Mirabel herself (`"self": true`). The "If you do" half (a real ready) is right on main since 9a6b7fb.
- Evidence: engine-rs/data/executable.min.json (MIRACULOUS PROTECTION `ready` selector `self: true`); branch audit-ready-riders 18f4870; test mirabel_family_guardian_readies_the_character_she_healed.
- Source: merge 9a6b7fb known issues; planning pass PC-17 (ELB-5).

**A19. Woody - Leader of the Toys can never take a Toy character.** Wrong: both engines. Open on main; fixed on unmerged audit-program-mismatches (045b4d7, PM-6).
- Woody - Leader of the Toys, LET'S GO HOME: "When you play this character, look at the top 4 cards of your deck. You may reveal a Toy character card or a location card named Andy's Room and put it into your hand. Put the rest on the bottom of your deck in any order."
- Rules: 1.2.1 ("named Andy's Room" qualifies only the location).
- Now: The compiled filter puts `names: ["Andy's Room"]` beside `any_of`, so both alternatives need the name: no Toy character can be taken (rules_catalog.py `card_filter` reads " named N" over the whole "X or Y" phrase).
- Evidence: engine-rs/data/executable.min.json (LET'S GO HOME `look` filter); commit f5a0d64, "Left open"; branch audit-program-mismatches 045b4d7; test pm6_woody_may_take_a_toy_character_or_andys_room.
- Source: merge f5a0d64 left open; planning pass PC-16 (ELA-9).

**A20. Isabela Madrigal - Caring Cultivator gains 0 lore.** Wrong: both engines. Open on main; fixed on unmerged audit-program-mismatches (045b4d7, d0f1583, PM-2).
- Isabela Madrigal - Caring Cultivator, DO NO WRONG: "Whenever you remove damage from one of your characters, gain 1 lore for each 1 damage removed."
- Rules: 1.9.2.3 (removing damage); 1.9.2.4 (moving damage off removes it); 6.1.8.
- Now: The trigger reads `removed_damage`, which a triggered ability's frame never gets from its "healed" event, so both engines gain 0. The branch's merge needs main's `by_owner` (568a2ed) and `lab_heal_spread` routed through its `note_removed`.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3692 (`Qty::Ctx(1)` reads `frame.removed`, 0 in a fresh trigger frame); commit f5a0d64, "Left open" (gains 0 in both engines); branch audit-program-mismatches; tests pm2_*.
- Source: merge f5a0d64 left open; planning pass PC-16 (AL-24, ELA-8).

**A21. Isabela Madrigal - Perfectly in Control moves her own damage.** Wrong: both engines. Open on main; fixed on unmerged audit-program-mismatches (PM-3).
- Isabela Madrigal - Perfectly in Control, FEEL BETTER: "When you play this character and whenever she quests, you may move all damage from chosen character of yours to this character."
- Rules: 1.9.2.4; 1.2.1.
- Now: The program moves `source_damage` (Isabela's own damage) instead of all the damage on the chosen character. Luisa Madrigal - Confident Climber shares the program shape with no change in behaviour.
- Evidence: branch audit-program-mismatches 045b4d7 commit message (PM-3; test pm3_feel_better_moves_all_damage_from_the_chosen_character); engine-rs/data/executable.min.json (FEEL BETTER amount `source_damage`).
- Source: planning pass PC-16.

**A22. Mother Gothel - Underhanded Schemer and Marching Off to Battle count a banished item.** Wrong: both engines. Open on main; fixed on unmerged audit-program-mismatches (PM-4).
- Mother Gothel - Underhanded Schemer, SOMEBODY'S GOT TO USE IT: "If a character was banished this turn, this character gets +2 ¤."
- Marching Off to Battle, (song): "If a character was banished this turn, draw 2 cards."
- Rules: 1.2.1.
- Now: The history condition has no Character filter, so an item banished this turn (Judy Hopps - Optimistic Officer banishing an item) counts.
- Evidence: branch audit-program-mismatches 045b4d7 (test pm4_a_banished_item_is_not_a_banished_character).
- Source: planning pass PC-16.

**A23. "Put a card under one of your characters or locations" counts an item.** Wrong: both engines. Open on main; fixed on unmerged audit-program-mismatches (PM-5).
- Tamatoa - Seeker of Shine, ANYTHING THAT GLITTERS: "Whenever you put a card under one of your characters or locations, this character gets +1 ◊ this turn."
- Webby's Diary, LATEST ENTRY: "Whenever you put a card under one of your characters or locations, you may pay 1 ⬡ to draw a card."
- Mulan - Standing Her Ground, FLOWING BLADE: "During your turn, if you've put a card under one of your characters or locations this turn, this character takes no damage from challenges."
- Rules: 1.2.1.
- Now: The `under_put` listener and history count have no host filter, so a card put under an item (The Black Cauldron) counts. Same for Ares - God of War and Magica De Spell - Spiteful Sorceress.
- Evidence: branch audit-program-mismatches 045b4d7 (tests pm5_*).
- Source: planning pass PC-16 (AL-26).

**A24. Temporary Shift's end-of-turn damage removal is not a removal in Rust.** Wrong: Rust. Open on main; fixed on unmerged audit-program-mismatches (d0f1583).
- Grand Pabbie - Oldest and Wisest, ANCIENT INSIGHT: "Whenever you remove 1 or more damage from one of your characters, gain 2 lore."
- Sun Yee - Red Panda Spirit, Temporary Red Panda Shift 2 ⬡: "... At the end of your turn, remove all damage from this character and return only this card to your hand."
- Rules: 8.10.8.5 (a delayed triggered ability that removes the damage); 1.9.2.3.
- Now: Rust clears the damage silently, so "whenever you remove damage" listeners (Grand Pabbie - Oldest and Wisest, Bruno Madrigal - Oasis Oracle, Isabela Madrigal - Caring Cultivator) don't trigger. Python announces the removal.
- Evidence: engine-rs/crates/engine/src/game.rs:4307-4314 `resolve_temp_shift` (no removal noted); shift_rules.py `resolve_temporary_return` (announces `healed`); branch audit-program-mismatches d0f1583 (test pm2_temporary_shift_removal_counts_for_caring_cultivator).
- Source: planning pass PC-16 (KW-2, SP5-6).

**A25. The Leviathan - Guardian of Atlantis damages every opposing character (Rust).** Wrong: Rust. Open on main and on every branch.
- The Leviathan - Guardian of Atlantis, IT'S A MACHINE!: "When you play this character, if 2 or more cards were put into your discard this turn, you may banish any number of chosen opposing characters with total ¤ 10 or less."
- Rules: 1.2.1; 6.1.3 ("up to" includes 0); 8.15.1 (Ward); 6.7.3 Example A (John Smith - Undaunted Protector); 7.4.3, 1.8.4 (they leave together); 1.9.2.2 (no damage is put); Wilds Unknown release notes Q&A (current ¤, below 0 counts 0; not pinned in references/, H01).
- Now: Rust puts 1 damage on every opposing character (Ward included) and banishes the lethal ones one at a time. No choice, no ¤ budget, no Ward, no John Smith requirement. Python lets the player choose within the budget and banishes them together.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:1983-1995 (`OpKind::DamageBanishGroup`: `lab_hurt(s, amount.max(1), true)` on every target, then `banish`); damage_rules.py `damage_banish_group`.
- Source: merges 02df882, 568a2ed, 2204038 ("still differs"); planning pass CG-1 (DC-19, ELA-1, ELC-4, SP6-3).

**A26. Darkwing's Chair Set removes at most 2 damage from a Darkwing Duck (Rust).** Wrong: Rust. Open on main and on every branch.
- Darkwing's Chair Set, SUDDEN SPIN: "⟳, Banish this item — Remove up to 2 damage from chosen character. If a character named Darkwing Duck is chosen, remove up to 4 damage instead."
- Rules: 1.2.1; 6.1.3; 5.2.6, 5.2.6.1 (any of the card's names).
- Now: The compiled op carries `name_amount: {names: ["Darkwing Duck"], amount: 4}`, which no Rust code reads, so the maximum stays 2. Python uses 4 for a Darkwing Duck.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:2555 `lab_heal` (maximum from `lab_amount`); `name_amount` appears in no Rust source at a213a83.
- Source: planning pass CG-2 (SP6-6).

**A27. Boost with an empty deck: Rust never offers it, and Python spends the once.** Wrong: both engines. Open on main and on every branch; decided by the rules text at the docs correction (RULES-DECISIONS §15).
- Gaston - Frightful Bully, Boost 2 ⬡: "Boost 2 ⬡ (Once during your turn, you may pay 2 ⬡ to put the top card of your deck facedown under this character.)"
- Donald Duck - Fred Honeywell, SPIRIT OF GIVING: "Whenever you use the Boost ability of a character, you may put the top card of your deck under them facedown."
- Rules: RULES-DECISIONS §15; 8.4.1 (Boost N ⬡ means "Once during your turn, you may pay N ⬡ to put the top card of your deck facedown under this card"); decision 1 (§1: Boost's [A] is an ink payment, a cost by 6.1.5; it is payable with an empty deck); 4.4.4 ("Once the total cost is paid, the ability is activated"); 1.2.3 (the player "does as much as possible": nothing is put under); 6.1.1 (an effect "that didn't happen or resolved with no effect" leaves the ability not fully resolved); 6.1.13.2 (a once ability "checks to see if it has fully resolved previously"): the rule of §1, "Once per turn, after the cost is paid" (fix B1).
- Now: With an empty deck Boost can be paid for; it puts nothing under, so it has not fully resolved and may be paid for again that turn while the ink lasts. Rust never offers it; Python offers it once and spends the once. Also Scrooge's Counting House - Ebenezer's Office, Ariel - Ethereal Voice, Willie the Giant - Ghost of Christmas Present and every Boost card; it is reached only on the last turn of a player with an empty deck (1.8.1.2).
- Pins: None of the rejected result. audit_tests test_keywords_4 `test_6_1_2_boost_with_an_empty_deck_can_be_paid_and_puts_nothing_under` pins the payment and the empty put, and leaves the once unpinned ("by 6.1.1 and 6.1.13.2 it is not").
- Before: RULES-CHECK B25's last bullet had called it open; the docs commit counted it as open question B14.
- Evidence: engine-rs/crates/engine/src/game.rs:2499-2502 `legal_boosts` (returns when `deck_len == 0`) and 3573-3581 `do_boost`; engine.py:1341 (`b.boosted = True` with an empty deck); docs/RULES-CHECK-2026-11-17.md B25 (its last bullet and status line).
- Source: planning pass OU-1 (DC-18, KW-25, SP3-5, SP3-6, SP4-5); planning pass decided-on-recheck item 7 (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/decided-on-recheck.md).

**A28. Raksha - Fearless Mother's discount on a move that is already free uses up her once.** Wrong: both engines. Open on main and on every branch; decided by the rules text at the docs correction (RULES-DECISIONS §16).
- Raksha - Fearless Mother, ON PATROL: "Once during your turn, you may pay 1 ⬡ less to move this character to a location."
- Rules: RULES-DECISIONS §16; 1.5.4 (payment modifiers "affect only the amount paid"); 4.7.3.3 (a move's total cost is the move cost "plus any payment modifiers"); 6.1.1 (an effect that "resolved with no effect" leaves the ability not fully resolved); 6.1.13.2 (a once ability "checks to see if it has fully resolved previously"; the rule of §1, fix B1).
- Now: On a move that already costs 0 (Carl's House - Flying High, move cost 0), the discount changes nothing, so it resolved with no effect and must not spend ON PATROL. Both engines offer it as a second, identical move that spends it, so a later move that turn costs 1 more.
- Pins: None of the free move. Rust `raksha_may_pay_one_less_to_move_once_per_turn`, the loader's `used_move_discount_is_spent_for_the_turn` and Python test_static_extensions.py `test_raksha_optional_discount_is_distinct_from_normal_move_and_once_per_turn` use moves that cost 1 or 2, where the discount takes 1 off.
- Before: RULES-CHECK B6 had called it open; the docs commit counted it as open question B15.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:4750-4790 (`move_discount`, `move_payments`; its comment "The discount is offered even when the move is free, and is spent all the same"); static_rules.py:223-231 `move_payment_options`; docs/RULES-CHECK-2026-11-17.md B6.
- Source: planning pass OU-2 (DC-17); planning pass decided-on-recheck item 6 (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/decided-on-recheck.md).

**A29. "During their next turn" keyword grants apply at once in Rust.** Wrong: Rust. Open on main and on every branch.
- John Silver - Alien Pirate, PICK YOUR FIGHTS: "When you play this character and whenever he quests, chosen opposing character gains Reckless during their next turn."
- Cobra Bubbles - Dedicated Official, AURA OF AUTHORITY: "Whenever this character quests, chosen opposing character can't challenge and must quest during their next turn if able."
- This Growing Pressure, (song): "Chosen opposing character can't challenge and must quest during their next turn if able. Draw a card."
- Rules: 6.1.13.1 ("during": applies only within that period); 6.1.13.3 (contrast: "until" applies at once); 8.7.2-8.7.3 (Reckless); 8.16.2-8.16.3 (Adventurous).
- Now: Rust gives the target Reckless or Adventurous from the moment the grant resolves, for the rest of the granting player's turn; in the target's turn and after it Rust already matches Python. Also Ariel - Curious Traveler and its look-alikes and Gaston - Frightful Bully's TOP THAT!. No Core card reads those keywords during the granting turn, so no game result differs today; exact views and encoders see it (the main session's encoder parity run, reported in its notes; the scenario check).
- Also: The timed-aura table holds 16 rows; a 17th grant is dropped silently (D07).
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3484-3511 `push_aura` (row `on: 1` at once); engine-rs/crates/engine/src/game.rs:6160 (`flags_only` ORs `grant_next` at once); durations.py `add_timed` / `timed_for` (Python starts it in the target's turn).
- Source: main session encoder parity run (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/notes-from-merges.md); planning pass TN-1 (SP1-6, SP2-4, SP3-7, SP4-6, SP5-2).

**A30. "Pay 2 ⬡ or less" misses an action played for free from a reveal (decision 8 residue, Rust).** Wrong: Rust. Open on main and on every branch.
- Jessie - Lively Cowgirl, YODEL-AY-HEE-HOO!: "Whenever you pay 2 ⬡ or less to play a card, chosen opposing character gets -1 ¤ until the start of your next turn."
- Babyhead - Leader of Sid's Toys, TIGHTEN THE BOLTS: "Whenever you pay 2 ⬡ or less to play a card, chosen character gets +2 ¤ this turn."
- Buzz Lightyear - On the Way, SECRET MISSION: "Whenever you pay 2 ⬡ or less to play a non-character, draw a card, then choose and discard a card."
- Rules: decision 8 (this checkpoint; the Wilds Unknown release notes Q&A, not pinned, H01); 1.5.5.3.
- Now: Decision 8 is implemented in both engines: the total ink paid after modifiers counts, and a sung song or a free play (0 paid) triggers. One Rust path misses it: an action played for free from a reveal (Prophetic Vision, Robin Hood - Sharpshooter, Powerline - World's Greatest Rock Star's MASH-UP). `rv_play` starts the action without setting `trail.paid` to 0, so it is still 255 from the instructing card and the listener rejects it.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:318-322 (`rv_play`: `begin_action` with no `trail.paid = 0` for an action; characters get 0 at 325).
- Source: checkpoint decision 8; planning pass PO-3 (DC-11, AL-21).

**A31. "Pay 2 ⬡ or less" abilities see their own card's play.** Wrong: both engines. Open on main; fixed on unmerged audit-own-play-triggers (931006e).
- Babyhead - Leader of Sid's Toys, TIGHTEN THE BOLTS (as above)
- Jessie - Lively Cowgirl, YODEL-AY-HEE-HOO! (as above)
- Buzz Lightyear - On the Way, WORLD'S GREATEST TOY: "Whenever you pay 2 ⬡ or less to play a character, deal 1 damage to chosen opposing damaged character."
- Rules: 1.6.1 (abilities apply while their card is in play); 4.3.3 (played once the cost is paid); 4.3.4.1 (the only own-play exception: "When you play this ..."); 4.3.4.2 (a covered Shift base still sees the play).
- Now: Both engines let each of these fire for its own play at 2 ⬡ or less (after a discount, or played for free). The branch's message keeps "paid 0" as unsettled; decision 8 settles that part.
- Evidence: `own_play` appears in no Rust source at a213a83 (crates/engine/src/lab.rs, crates/engine/src/lab_exec.rs); branch audit-own-play-triggers 931006e (test own_play_whenever_you_pay_2_or_less_misses_the_cards_own_play; corpus-r1: 4 recorded games no longer replay, c03950, c06197, c05111, c08200).
- Source: planning pass PC-15 (AL-22).

**A32. People Gonna Come Here never offers the singer's move (Rust).** Wrong: Rust. Open on main and on every branch.
- People Gonna Come Here, (song): "Play a location from your hand or discard for free. If a character sang this song, you may move them to that location for free."
- Rules: 1.2.1; 6.1.11 ("that location"); 6.1.4; 4.7.3.2 ("for free"); 4.7.2.
- Now: Rust parses the play rule's `after_play` only for "rush_end_banish", so the move is never offered (the singers are known: `Limbo::singers`). Python offers it once per singer who may move.
- Evidence: engine-rs/crates/engine/src/lab.rs:1775 (`after_play` read only for `rush_end_banish`).
- Source: planning pass PO-4 (SP6-4).

**A33. Metamorphosis never offers a two-base Duo or Combo Shift (Rust).** Wrong: Rust. Open on main and on every branch.
- Metamorphosis, (action): "Shift a character from your discard for free."
- Sulley & Boo - Scare Buddies, Combo Shift 4 ⬡: "You may pay 4 ⬡ to play this on top of one of your characters named Sulley, one named Boo, or one of each."
- Mickey Mouse & Minnie Mouse - Adventuring Duo, Duo Shift 0 ⬡: "You may pay 0 ⬡ to play this on top of two of your characters, one named Mickey Mouse and one named Minnie Mouse."
- Rules: 8.10.8, 8.10.8.4; 6.1.7; RULES_OPEN_QUESTIONS.md §6.
- Now: The play-instruction options drop every `How::Duo`, so Sulley & Boo shifts onto one base only and the Adventuring Duo can't be shifted from the discard at all. Also Dash Parr & Violet Parr - Super Siblings.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:1681 (`How::Duo { .. } | How::Together => false` in `pr_options`).
- Source: planning pass PO-1 (KW-8, SP2-5).

**A34. Duo and Combo Shift onto bases at different locations: Rust keeps one position (decided by the official Takara Tomy Q&A).** Wrong: Rust. Open on main and on every branch.
- Sulley & Boo - Scare Buddies, Combo Shift 4 ⬡ (as above)
- Mickey Mouse & Minnie Mouse - Adventuring Duo, Duo Shift 0 ⬡ (as above)
- Dash Parr & Violet Parr - Super Siblings, Combo Shift 6 ⬡: "You may pay 6 ⬡ to play this on top of one of your characters named Dash Parr, one named Violet Parr, or one of each."
- Rules: 8.10.8.3, 8.10.8.4, 8.10.5 (silent); official Takara Tomy Q&A, references/takara-tomy-shift-locations-2026-11-14.* (RULES_OPEN_QUESTIONS.md §6): the controller chooses either original position; not a move; 1.1.4.
- Now: Rust offers one move (`How::Duo { a, b }`, a < b) and keeps slot a's location. Python follows the Q&A.
- Evidence: engine-rs/crates/engine/src/game.rs:2177 `legal_shifts` (one Duo move per pair) and 2929 `duo_onto` (stack in slot a, its `at` kept).
- Source: planning pass SH-1 (DC-20, ELC-3, KW-9); planning pass decided-on-recheck item 3.

**A35. Morph - Little Imitator refuses most Shift variants and is never a Duo base (Rust).** Wrong: Rust. Open on main and on every branch.
- Morph - Little Imitator, ADVANCED MIMICRY: "You can shift any character on top of this character. (This includes all Shift variants.)"
- Rules: 1.2.1; 8.10.8; Attack of the Vine release notes Q&As on Morph and Posey - Vampire Potato (references/attack-of-the-vine-set-notes.txt about lines 810-818, 1060-1062), 1.1.4.
- Now: Rust refuses classification, Temporary-classification and Potato Shifts onto Morph (The Madrigal Family - Every Generation, The Vine - Towering Stalk, Sun Yee - Red Panda Spirit, Posey - Vampire Potato) and never uses him as one base of a Duo Shift. Python accepts every variant.
- Evidence: engine-rs/crates/engine/src/game.rs:2177 `legal_shifts` (class and Potato arms test only the class or the item name) and 6385 `duo_match` (printed names only); crates/engine/src/lab_exec.rs:5117 `lab_shift_alias` (reached only through name matching).
- Source: planning pass SH-2 (KW-7, SP4-2).

**A36. Maleficent & Diablo - Evil Incarnate's FOOLS! is never offered (Rust).** Wrong: Rust. Open on main; from the hand fixed on unmerged audit-rule-kinds (eae736f, 8a4b0ad); from the discard on no branch.
- Maleficent & Diablo - Evil Incarnate, FOOLS!: "You may put 5 character cards from your discard on the bottom of your deck in any order to shift this character for free."
- The Horned King - Merciless Master, CAULDRON'S POWER: "While this character is exerted, you may play characters from your discard. If you do, they enter play exerted. (You pay all costs.)"
- Rules: 1.2.1; 4.3.2.2 (an alternate cost); 8.10.1; 4.3.2.1 (played from its current zone).
- Now: The play rule `self_shift_free_cost` is parsed and read by nothing (PARITY.md, "Not ported yet"). audit-rule-kinds offers it from the hand. From the discard under The Horned King it is on no branch. Python offers both.
- Evidence: engine-rs/crates/engine/src/lab.rs:1186 (`"self_shift_free_cost" => 13`, read nowhere at a213a83); engine-rs/PARITY.md "Not ported yet"; branch audit-rule-kinds (test maleficent_and_diablo_fools_shifts_free_for_five_character_cards).
- Source: planning pass PC-18 (SP6-8), SH-3 (AL-36).

**A37. Anna - Soothing Sister's gained Shift 0 is never offered (Rust).** Wrong: Rust. Open on main; fixed on unmerged audit-rule-kinds (eae736f).
- Anna - Soothing Sister, UNUSUAL TRANSFORMATION: "If a card left a player's discard this turn, this card gains Shift 0 ⬡."
- Rules: 1.2.1; 6.1.16.2; 8.10.1.
- Now: The `shift_option` static (kind 15) is parsed and read by nothing.
- Evidence: engine-rs/crates/engine/src/lab.rs:1072 (`"shift_option" => 15`, read nowhere at a213a83); branch audit-rule-kinds (test anna_soothing_sister_gains_shift_0_after_a_card_left_a_discard).
- Source: planning pass PC-18 (KW-6, SP4-7, SP5-3).

**A38. Roz - Always Watching: the opponent's top card isn't public in Rust's observations.** Wrong: Rust. Open on main; fixed on unmerged audit-rule-kinds (eae736f, RULE_PUBLIC_DECK_TOP).
- Roz - Always Watching, ALWAYS: "Each opponent plays with the top card of their deck faceup."
- Rules: 1.2.1; 7.1 (public and private zones).
- Now: `public_deck_top` maps to no rule, so `observe()` shows no opponent top card and `determinize` re-deals it. Positions and legal moves are unaffected (lockstep can't see it); observations and determinization for search and training are. A top card that stays known after it is drawn or inked is tracked by neither engine (E05).
- Evidence: no `public_deck_top` or RULE_PUBLIC_DECK_TOP in engine-rs at a213a83; branch audit-rule-kinds eae736f (test roz_always_watching_shows_each_opponents_top_card).
- Source: branch audit-rule-kinds commit message.

**A39. Temporary Shift: one return per slot, and the top card returns (Rust).** Wrong: Rust. Open on main and on every branch.
- Meilin Lee - Popular Red Panda, Temporary Shift 3 ⬡: "You may pay 3 ⬡ to play this on top of one of your characters named Meilin Lee. At the end of your turn, remove all damage from this character and return only this card to your hand."
- Sun Yee - Red Panda Spirit, Temporary Red Panda Shift 2 ⬡ (the same reminder)
- Rules: 8.10.8.5 (one delayed triggered ability per Temporary card); 6.2.7.2, 7.7.4.2; official Attack of the Vine ruling (references/attack-of-the-vine-set-notes.txt about lines 275-280): a covered Temporary card still returns from the middle of the stack, and the top character's damage is removed; 1.1.4.
- Now: Rust keeps one `temp_shift` flag per slot: a second Temporary card in the same stack never returns, and a covered Temporary card's return sends whatever card is on top. Python makes one delayed trigger per card and pulls a covered card from under the stack, as the ruling says. Also Grandma Wu - Fierce Red Panda and Ming Lee - Giant Red Panda.
- Evidence: engine-rs/crates/engine/src/game.rs:2914 (`temp_shift = 1` per slot), 3807 (one bag item per flagged slot), 4307-4314 `resolve_temp_shift` (returns the top card).
- Source: planning pass SH-6 (KW-4, KW-5, SP4-3, SP4-4, AL-28); planning pass decided-on-recheck item 2.

**A40. Temporary Shift: Python also returns the same card replayed in the same turn.** Wrong: Python. Open on main and on every branch.
- Grandma Wu - Fierce Red Panda, Temporary Shift 4 ⬡: "... At the end of your turn, remove all damage from this character and return only this card to your hand."
- Super Relocation Program, (action): "Return chosen character of yours to your hand. ..."
- Rules: 8.10.8.5; 7.1.6 (a card that leaves play becomes a new card); 6.1.11.1.
- Now: Python keys the delayed trigger on the physical card, so a Temporary card returned to hand and replayed that turn is sent back again. Rust clears the flag when the slot empties (right here).
- Evidence: shift_rules.py `perform_variant_shift` (`source_instance`) and `resolve_temporary_return`.
- Source: planning pass SH-7 (KW-3).

**A41. Grab Your Bow banishes its two chosen characters one at a time, so they don't see each other leave (both).** Wrong: both engines. Open on main and on every branch; found while grouping the final lockstep games (not in the planning pass).
- Grab Your Bow, (song): "Banish up to 2 chosen characters with 2 ¤ or less."
- Cruella De Vil - Style Icon, OUT OF SEASON: "Once during your turn, whenever a character with cost 2 or less is banished, put the top card of your deck into your inkwell facedown and exerted."
- Rules: 7.4.3 and its Lyle Tiberius Rourke example ("The triggered abilities 'see' the other cards leaving the Play zone along with the source card"); 6.7.2.3 (one instruction).
- Now: Both engines run the inner `banish` once per chosen card, in a canonical order: Rust in ascending slot order (`lab_choose`, `required_group_choices`), Python in ascending uid order (`required_group_choices`, then one `banish` per uid). Whether a "whenever ... is banished" ability of one chosen card sees the other depends on that order. In corpus-r2/c00190, Cruella De Vil - Style Icon (cost 3) and a cost-2-or-less opposing character are chosen: Python never triggers OUT OF SEASON (Cruella is banished first in every pair); Rust triggers it only for Ursula - Vanessa, whose slot comes before Cruella's, and not for Eilonwy - Princess of Llyr or Woody - Waiting for a Friend. By 7.4.3 the two leave play together and OUT OF SEASON triggers in every such pair.
- Scope: Grab Your Bow is the only Core `choose_group` (or `group`) program whose inner operation makes a card leave play. The same order also decides Lyle Tiberius Rourke - Cunning Mercenary's THANKS FOR VOLUNTEERING and Babyhead - Leader of Sid's Toys' REPLACEMENT PARTS when they are one of the two.
- Evidence: planner/runs/lockstep-a213a83-r2/outcome_checks.jsonl: corpus-r2/c00190 segment 56 (Rust 16 positions, Python 16; Rust-only 1, Python-only 1; the Rust-only position has Cruella and Ursula - Vanessa banished and one more card in the inkwell); reproduce: `LOCKSTEP_DEBUG=1 python3 -B -m planner.lockstep --runs planner/runs/corpus-r2 --only corpus-r2/c00190 --outcomes 2 --bin engine-rs/target/release/lockstep --workers 1 --out <dir>` gives the Rust path Play Grab Your Bow, Choose(0), Choose(1); Python's 16 positions differ from it only in p1's ink, inkwell and deck top; engine-rs/crates/engine/src/lab_reveal.rs:2034-2097 `lab_choose` (inner ops per chosen slot) and crates/engine/src/lab_exec.rs:1760-1779 `required_group_choices` (ascending slots); resolution.py:736 (one copy of the inner ops per chosen uid) and target_rules.py:45-59 (`required_group_choices`, `uid > last`).
- Source: final lockstep run lockstep-a213a83-r2 (this pass).

**A42. Support from a supporter that left play adds 0 (Rust).** Wrong: Rust. Open on main and on every branch.
- Genie - Supportive Friend, THREE WISHES: "Whenever this character quests, you may shuffle this card into your deck to draw 3 cards."
- Ranger Plane, AIR SUPPORT: "Your characters gain Support."
- Rules: 8.13.1 (Support); 6.7.7 (last-known ¤).
- Now: If the supporter left play before Support resolves (Genie's THREE WISHES resolved first), Rust adds 0; the rules use its last-known ¤. Python reads the event context.
- Evidence: engine-rs/crates/engine/src/game.rs:4996-5000 (`support`: bonus 0 unless the source slot is occupied).
- Source: planning pass ID-8 (KW-27).

**A43. An "if" after the card an ability handled is checked after its "may" is offered (both).** Wrong: both engines. Open on main; fixed on unmerged audit-condition-checks (8155791, 2d02037).
- Widow Tweed - Kindly Soul, I'VE GOT YOU: "When you play this character, return a character card from your discard to your hand. If that character is named Tod, you may play him for free."
- Tiana - Party Hostess, IDEAL VENUE: "... If you discarded a location card this way, you may play it from your discard for free."
- Rules: 6.7.2.1 (a secondary "if" is checked first; false: no effect); 6.1.16.2; 6.2.5.
- Now: Both engines offer the "may" when the returned or discarded card doesn't meet the "if", and both answers then do nothing: no result changes, but the decision tree has a choice the rules don't give. Also Sulley & Boo - Scare Buddies' THE POWER OF FRIENDSHIP. Main already plays only the card the ability handled (4b385be, `pr_exact_ok`).
- Evidence: no `Pred::Bound` in engine-rs at a213a83; branch audit-condition-checks 8155791 (tests cc2_*).
- Source: planning pass PC-14 (AL-17).

**A44. Picks the text doesn't call a choice are recorded as "chosen": I'm Never Not by Your Side readies Tod.** Wrong: both engines. Open on main; fixed on unmerged audit-chosen-records (4eb81c8); decided by the rules text at the docs correction (RULES-DECISIONS §17).
- I'm Never Not by Your Side, (song): "Remove up to 4 damage total from any number of your characters. You gain 1 lore for each 1 damage removed this way."
- Tod - Knows All the Tricks, IMPRESSIVE LEAPS: "Twice during your turn, whenever this character is chosen for an action or an item's ability, you may ready him."
- Rules: RULES-DECISIONS §17; the glossary "requirement" ("A choice or selection that must be made in the card's instructions": "up to 2 chosen characters" is set against "a character"); 6.1.3.1 ("choices or selections") and its Example A ("'Banish chosen character' is an effect with a choice requirement"); 6.7.3 ("a choice or selection"); 8.15.2 ("Effects that don't require the player to choose still affect a character with Ward"); not against it: 1.7.3 says when choices are made ("as the effect resolves"), not which picks are choices; not in question: a move chooses its character and location (4.7.1, 4.7.3.1, 4.7.4 and the 2026-10-16 update summary), on main (568a2ed) and on the branch, so Hyperia City Express moving an exerted Tod readies him either way.
- Now: "Any number of your characters" is a selection, not a choice, so a character the song removes damage from is not "chosen" and Tod doesn't ready. Both engines record every pick as chosen (568a2ed), so a character given an amount by I'm Never Not by Your Side (0 included) is "chosen for an action" and Tod readies. audit-chosen-records records a non-move pick as chosen only when the text says choose, and records every move's characters and location (a moved "him" and a location the effect names included). The other selections it changes (Pluto - Rescue Dog, Recovered Page, Lonely Grave, Blessed Bagpipes, Duckworth - Ghost Butler, Emily Quackfaster, Minnie Mouse - Mrs. Cratchit, Roo - Little Helper, Darkwing Tower) can't reach a "whenever ... is chosen" listener in Core.
- Before: f5a0d64 recorded it as an open question; the docs commit counted it as open question B16.
- At merge: Its `F_NO_CHOICE` is op flag bit 29, which main uses for `F_UNDER_REQ` (36368d3); its PARITY.md row 230 reverses.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:2498 (`lab_heal_spread` calls `note_chosen` for each character); no `note_pick` in engine-rs at a213a83; linked_rules.py `resume_linked` (`record_chosen` for each `vm_linked_heal`); commit f5a0d64, "Open question"; branch audit-chosen-records 4eb81c8 (its RULES-DECISIONS section).
- Source: merge f5a0d64 open question; planning pass PC-13 (AL-13, AL-42, ELA-5, ELC-11).

**A45. "All cards in your inkwell are exerted" is false in Rust with an empty inkwell (decision 9).** Wrong: Rust. Open on main; fixed on unmerged audit-condition-checks (8155791); decided by the rules text at the docs correction (RULES-DECISIONS §13).
- Randall Boggs - Envious Coworker, AFTER-HOURS PROJECT: "While all cards in your inkwell are exerted, this character gets +2 ◊."
- Randall Boggs - Scary Smart, DEVIOUS PLAN: "At the end of your turn, if all cards in your inkwell are exerted, gain 1 lore."
- Sulley - Protective Monster, RILED UP: "While all cards in your inkwell are exerted, this character gains Rush."
- Mr. Big - Distribution Magnate, ICE OUT: "At the end of your turn, if all cards in your inkwell are exerted, chosen opposing character can't challenge until the start of your next turn."
- Rules: decision 9 (RULES-DECISIONS §13); the glossary "condition" ("A game state that is checked to be true or false or met or unmet") and 6.1.15 (checked "with regard to the game state"); 5.1.2.4, 5.1.1.1 and 5.1.1.2 (an ink card is ready, turned upright, or exerted, turned sideways: the condition is the game state "no card in your inkwell is ready"); the rules' own "all" conditions hold when there is nothing to check: 4.5.3 ("Once all effects have been resolved, the quest turn action is complete"), 3.2.3.2, 4.6.5, 4.6.7, 4.7.5; 6.1.13.5 and 6.2.4 (a true condition applies).
- Now: An empty inkwell has no ready card, so the condition is true. Python: `ready_ink == 0` (true when empty). Rust: `ready_ink() == 0 && ink_len > 0` (false when empty). It needs a player whose inkwell is empty while one of these cards is in play, for example after Minnie Mouse - Urban Visionary's ALL BY DESIGN returns the only ink card; no corpus game has an empty inkwell with these cards in play.
- On the branch: audit-condition-checks makes Rust true; its message and its RULES-DECISIONS section rest that on what Python does, so at its merge they should give the rules of §13, and its tests `cc1_*` are rules results, not "kept behaviour".
- Before: Checkpoint 2's list of decisions recorded decision 9 as open, and the docs commit counted it as open question B09. The planning pass (decided-on-recheck item 1), the main session's note for the handover docs and the scenario check's summary (SCENARIO-CHECK, decision 9) already read the texts above as deciding it. audit_tests/data/audit-notes/26.json still calls it open (H07).
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3906 (`Pred::InkExerted`); engine.py:677-678 (`ink_exerted`); branch audit-condition-checks 8155791 (test cc1_all_cards_in_an_empty_inkwell_are_exerted).
- Source: checkpoint decision 9; planning pass DQ-1, PC-14, TP-6; notes from the merges, "for the handover docs" (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/notes-from-merges.md).

## (b) Open rules questions

Questions the rules text, the printed text and the official rulings in `references/` don't settle, each with the competing texts (in full in RULES-CHECK or the planning pass's open-questions file) and what the engines do. A pin of an open question is current behaviour, not a rules result. B07 and B08 can't be reached with Core cards. B09 is not used: decision 9, the empty inkwell, is decided by the rules text and is A45.

**B01. Two different damage replacements on one event: is the one not chosen used up? (RULES-CHECK B15).** Open; both engines keep the unchosen replacement for a later event.
- Lilo - Bundled Up, EXTRA LAYERS: "During each opponent's turn, the first time this character would take damage, she takes no damage instead."
- Rapunzel - Ready for Adventure, ACT OF KINDNESS: "Whenever one of your characters is chosen for Support, until the start of your next turn, the next time they would be dealt damage they take no damage instead."
- Rules: for "spent": 6.5.7 and 6.5.3 (this event met both conditions); each card names one occasion; the Winterspell set notes' Lilo Q&A (references/winterspell-set-notes.txt: it "doesn't apply to damage she would take after that"); 6.5.5; for "kept": 6.5.7.3 (only replacements that can apply to the modified event, which deals no damage); 6.5.1; 6.5.4; 6.5.8 ("cease to exist" only for instances of the same effect).
- Engines: Agree (Rust since 0c786d6; Python `damage_replacement_options`). Pinned as current behaviour: `b15_lilo_player_chooses_between_two_damage_replacements`, `b15_each_damage_event_meets_the_replacement_left`; no Python twin.
- Settled by: an official ruling on two different "first/next time ... would" replacements on one event.
- Evidence: docs/RULES-CHECK-2026-11-17.md B15; commit 0c786d6 (rules questions).
- Source: merge 0c786d6; planning pass OQ-1.

**B02. Who orders a stack put on a deck when the text doesn't say "in any order"? (RULES-CHECK B20a).** Open; both engines let the card's player order it.
- Above the Crowd, (song): "Put chosen opposing character with 3 ¤ or less on the bottom of their player's deck."
- Hades - Looking for a Deal, WHAT D'YA SAY?: "... draw 2 cards unless that character's player puts that card on the bottom of their deck."
- Kevin - Flightless Bird, BACK TO THE NEST: "Whenever this character quests, put this card on the top of your deck."
- Rules: settled: 5.1.1.7, 8.10.7 and the glossary "stack" (the whole stack goes where the top card goes); for a free order: 7.2.3, 7.2.3.1 (only for cards added "in any order"); for a fixed order: nothing explicit; 7.2.2 is about cards already in the deck; also weighed: 7.6.3 (an order for the discard, none for a deck); 1.4.3 (who decides, not whether there is a decision).
- Cards: Above the Crowd, Shere Khan - Ruthless Entrepreneur, Do You Want to Build A Snowman?, The Family Scattered, Hades - Looking for a Deal, Kevin - Flightless Bird; it matters only when the card is the top of a stack.
- Engines: Agree (Python `bottom_deck`/`top_deck`/`order_limbo`; Rust since 3d2ff53 and 103af34). Pinned: `a_stack_put_on_the_bottom_is_ordered_by_its_player`, `hades_lets_a_stacks_player_order_it` and their siblings.
- Evidence: docs/RULES-CHECK-2026-11-17.md B20a; commits 3d2ff53, 103af34.
- Source: merges 3d2ff53, 103af34; planning pass OQ-5.

**B03. "Can't gain" a keyword: checked when the grant is made, or for as long as it lasts? (RULES-CHECK B29).** Open; both engines check at the grant.
- Flash - Efficient Clerk, TAKE...YOUR...TIME: "All characters lose Rush and can't gain Rush."
- Mystical Inkcaster, SPECIAL SUMMONS: "Play a character with cost 5 or less for free. They gain Rush. At the end of your turn, banish them."
- Rules: for "when made": 6.1.13.3 and the Dodge! example; 6.4.2.2; 1.2.2; for "as long as it lasts": 6.1.13.4; 6.6.1.1; 6.4.1; 6.4.2.3; 6.1.13.5; no rule defines "gain".
- Case: A Rush grant made while Flash is in play, then Flash leaves play that turn (also Mushu's Rocket; Buzz Lightyear - Grounded's own static gives the same answer either way).
- Engines: Agree (Python `add_timed`, `rule_restricted`; Rust since 0c786d6). Pinned as current behaviour: `inkcaster_gives_no_rush_while_it_cant_be_gained`; no Python pin.
- Evidence: docs/RULES-CHECK-2026-11-17.md B29.
- Source: merge 0c786d6; planning pass OQ-2.

**B04. Rule 8.1.2 against a "while" static (RULES-CHECK B34 (a)).** Open; both engines treat the static as indefinite, so the timed grant ceases (since a213a83 also for Singer).
- Tinker Bell - Snowflake Collector, FLURRY OF DELIGHT: "While you have 4 or more cards in your hand, this character gains Evasive."
- Miguel Rivera - Street Musician, SHARE THE MUSIC: "While you have a song card in your discard, this character gets +1 ◊ and gains Singer 3."
- Ancestral Guitar, FROM THE HEART: "⟳, 1 ⬡ — Chosen character gains Singer and counts as having +2 cost to sing songs this turn."
- Rules: 8.1.2 ("the resolving effect that generates the keyword with the longer duration applies"); for "the static is the longer": 8.1.2's example ("indefinite"); 6.4.1; 6.4.2.3; for "no end to compare": 6.1.13 (while is a duration); 6.1.13.5.
- Engines: Agree. Before a213a83 Rust left Singer out of `settle_keywords`; now both drop the Guitar's Singer while a "while" static gives Singer (Mickey Mouse - Amber Champion, Miguel Rivera - Street Musician). Pinned: `rule_8_1_2_open_a_while_static_still_ends_a_timed_grant`, `rule_8_1_2_a_shorter_singer_grant_ceases_and_does_not_come_back`, Python `test_shorter_singer_grant_ceases_but_independent_numeric_bonus_remains`.
- Settled by: an official ruling. The Hyperia City release notes are said to answer it for Ancestral Guitar but are not pinned in references/ (H02).
- Evidence: docs/RULES-CHECK-2026-11-17.md B34 (a); commits 36368d3, a213a83.
- Source: merges 36368d3, a213a83; planning pass OQ-3.

**B05. Rule 8.1.2 with two grants whose durations end together (RULES-CHECK B34 (b)).** Open; both engines drop the "this turn" grant.
- Judy Hopps - Lead Detective, LATERAL THINKING: "During your turn, your Detective characters gain Alert and Resist +2."
- Minnie Mouse - Ghost Hunter, SEARCH THE SHADOWS: "When you play this character, chosen Detective character gains Alert this turn."
- Rules: 8.1.2 (picks the longer; silent when neither is); 6.1.13.1; 6.1.13.4.
- Engines: Agree. Seen only if Judy's static stops applying that turn (Judy leaves, or Chief Bogo - Calling the Shots, whose DEPUTIZE made it a Detective, leaves). No pin in either engine.
- Evidence: docs/RULES-CHECK-2026-11-17.md B34 (b).
- Source: merge 36368d3; planning pass OQ-4.

**B06. Rule 8.1.2 with a source-bound "while this item is in play" grant (RULES-CHECK B34 (c)): the engines differ.** Open; the engines differ, so a game that reaches it diverges.
- The Magic Feather, NOW YOU CAN FLY!: "When you play this item, choose a character of yours. While this item is in play, that character gains Evasive."
- Stand Out, (song): "Chosen character gets +3 ¤ and gains Evasive until the start of your next turn."
- Rules: 8.1.2; 6.1.13.5 ("while" again); 6.4.1, 6.4.2.3.
- Engines: Python's `settle_keywords` treats the source-bound row as unending and deletes the timed grant, so when GROUNDED returns the Feather the character loses Evasive. Rust's `settle_keywords` skips source-bound rows (`while_slot`) and keeps both. Also Bunch of Balloons. No corpus game reaches it.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:4304-4330 `settle_keywords` (skips rows with a `while_slot`); docs/RULES-CHECK-2026-11-17.md B34 (c).
- Source: merges 36368d3, a213a83; planning pass OQ-3, TN-2.

**B07. Within the Ready step, do "during your turn" effects start before or after the readying? (RULES-CHECK B36).** Open; no Core card can show the order.
- Rules: 3.2.1.1 then 3.2.1.2 (numbered in that order, without "First"/"Second", unlike 3.4.1.1-3.4.1.2); the glossary "Ready step" (lists the two the other way round).
- Engines: Rust starts the referee's waiting rows before the readying (a guest position's "can't ready at the start of their next turn" must hold while the cards ready) and a character's own "during their next turn" effects after it, as Python does. Nothing reads these rows during the readying.
- Evidence: docs/RULES-CHECK-2026-11-17.md B36; crates/guest/tests/loader.rs `cant_ready_until_the_ready_step_holds_through_it`.
- Source: merge b96b0e9; planning pass OQ-10.

**B08. Baymax - Amped Up's SUPERCHARGE: one chance per copy, or one for the effect the copies share? (RULES-CHECK B37).** Open; no Core card can show it.
- Baymax - Amped Up, SUPERCHARGE: "If you would get an ink drop, you may put the top card of your deck into your inkwell facedown and exerted instead."
- Rules: 6.5.5 (one chance per replacement effect); 6.5.8 (instances of the same replacement); 6.5.2.
- Engines: Rust offers each player once per resolving ability (`Frame.drops`); Python tracks each copy. They differ only if a Baymax enters play while one resolving effect gains ink drops, which no Core effect does. SUPERCHARGE itself is implemented in both engines since b96b0e9 (tests `baymax_*`; corpus-r1/c09146, corpus-r2/c05385 and c05519 replay to the end with no outcome mismatch), so it is not in (a).
- Evidence: docs/RULES-CHECK-2026-11-17.md B37.
- Source: merge b96b0e9; planning pass OQ-11.

**B10. Does the card a character is shifted onto leave play?** Open; neither engine triggers leaves-play abilities on a Shift.
- Mickey Mouse - Snowboard Ace, SLIPPERY SLOPE: "When you play this character and when he leaves play, each opponent chooses and discards a card."
- Mickey Mouse - Brave Little Prince, Shift 5 ⬡: "You may pay 5 ⬡ to play this on top of one of your characters named Mickey Mouse."
- Rules: for "it leaves play": 5.1.1.8, 5.1.1.5 and the glossary "in play"; for "it doesn't": the glossary "in a stack" ("cards that are in play") and "stack"; 8.10.5, 8.10.6 against 1.9.6; 7.4.1, 7.4.3.
- Engines: Agree; no pin in either engine. This is the only Core pair where a Shift covers a card with a leaves-play ability.
- Evidence: planning pass open-questions OQ-6 (texts quoted there).
- Source: planning pass OQ-6 (ELC-23).

**B11. A declined first "you may reveal": do the later sentences still resolve?** Open; both engines skip the later sentences.
- Monterey Jack - Watchful Ranger, BIRD'S-EYE VIEW: "When you play this character, you may reveal the top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put it on the bottom of your deck."
- Dash Parr - Super Fast, FOLLOW ME!: "Whenever this character quests, you may reveal the top card of your deck. If you do, you may play it. Otherwise, put it into your discard."
- Rules: for "they resolve": 6.1.4 (the "may" applies only to its own effect), 6.2.5; for "nothing happens": 6.1.2 (context and structure), 6.1.14.3; decision 6 covers a declined take or play of a revealed card, not a declined reveal.
- Cards: Also Simba - King in the Making and Fairy Godmother - Magical Benefactor ("their player may reveal").
- Engines: Agree. Pinned in audit_tests/test_audit_21.py (Monterey Jack), test_audit_29.py (Simba) and test_audit_09.py (Fairy Godmother) as if decided.
- Evidence: planning pass open-questions OQ-7.
- Source: planning pass OQ-7 (AT-9).

**B12. Two opposing John Smith - Undaunted Protector and an "up to N" choice: is one copy enough?** Open; both engines accept one copy.
- John Smith - Undaunted Protector, DO YOUR WORST: "Opponents must choose this character for actions and abilities if able."
- Elsa - Spirit of Winter, DEEP FREEZE: "When you play this character, exert up to 2 chosen characters. They can't ready at the start of their next turn."
- Rules: for one copy: 6.7.3.2, 6.7.3 Example B ("the requirement for the same ability on the other John Smith doesn't matter"); for both: each copy's own text (1.2.1); Example B's "There are no more choices to make", untrue while a pick remains.
- Engines: Agree (Python and Rust `required_group_choices`); neither lets the opponent finish with none while a copy is choosable. No pin. Also Mulan - Elite Archer's TRIPLE SHOT.
- Evidence: commit 568a2ed (open rules question).
- Source: merge 568a2ed; planning pass OQ-8 (ELA-22).

**B13. Which singular names does Hamish, Hubert & Harris have?** Open; nothing observable differs in Core.
- Hamish, Hubert & Harris - Making Mischief, (name line) (three names around one ampersand)
- Bruno Madrigal - Undetected Uncle, YOU JUST HAVE TO SEE IT (names a card)
- Rules: 5.2.6.1 ("two singular names" around an ampersand); 5.2.6.3 (the only listed exception).
- Readings: (A) "Hamish, Hubert" and "Harris" (both engines after card-names); (B) three names; (C) only the printed name. Rust's data/cards.json `names` holds only the full name, the export's `printed_names` three. No Core text names any of them; only Bruno's naming could show it.
- Evidence: branch audit-card-names efcc3fe (kept as it is).
- Source: planning pass OQ-9 (AL-6).

## (c) Unmerged branches and what each would fix

Left untouched on their branches, as the handover decided. The fix-* branches and checkpoint 1's port branches (port-costs-and-looks, port-zone-moves, position-loader, rules-fixes, tests-audit) are merged by squash, so their commits are not ancestors of main by design. The planner-v4* branches belong to another session.

**C01. audit-card-names (efcc3fe): names, not versions; the name conditions.** Unmerged, untouched; worktree scratchpad wt4/card-names.
- Fixes: A02 (Ariel - Collector of Oddities, Spyglass Hat), A03 (Jukebox; one case stays, see A03), A04 (Bruno Madrigal - Undetected Uncle, both engines; also stops Rust listing names in deck order).
- Python: `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/card-names.patch` (cost_patterns.py, reveal_rules.py, test_reveal_rules.py, planner/GUEST_PROTOCOL.md), copied unapplied from the scratchpad's r6/patches/ (sha256 in H03).
- At merge: Keep main's `begin_lab_from(.., src_seq, own_exit, ev_under)` and set `frame.ev_card`/`subject` before it; keep main's `Pred::ExertedHere` arm. Change the Bruno test in audit_tests/test_audit_03.py; planner/test_play_server.py `test_f11` (another session's) sees 1,417 names.
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in crates/engine/src/game.rs (1 hunk), crates/engine/src/lab_exec.rs (1) and crates/engine/tests/lockstep_fixes.rs (1).
- Evidence: git log -1 efcc3fe; git merge-tree --write-tree --name-only main audit-card-names (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (card-names); r7 audit merge notes.

**C02. audit-choose-one-modes (55d87a0, 659ebd3): which "choose one" modes can be chosen; who chooses a choice_mode.** Unmerged, untouched; worktree scratchpad wt4/choose-one-modes.
- Fixes: A09 in part (a mode whose required choice has no legal option, Ward included), A10 (the opponent chooses a choice_mode).
- Does not fix: A08 (Mamá Imelda) and the false-"if", empty-group and unpayable-"may" modes of A09. Its RULES-DECISIONS section calls a part-performable mode an open question and keeps those modes open. Decision 4 supersedes the first, so that text and its tests named "..._keep_the_current_behaviour" don't survive as written; the planning pass reads decisions 4 and 2 as ruling out the others too (A09).
- Python: `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/choose-one-modes.patch` (resolution.py, choice_rules.py, test_resolution.py), copied unapplied from the scratchpad's r6/patches/ (sha256 in H03); the branch's tools/choose_one_scan.py and choose_one_remap.py ride along.
- Corpus: 257 corpus-r1 and 276 corpus-r2 recorded games take a mode it forbids.
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in crates/engine/src/game.rs (3 hunks), crates/engine/tests/lockstep_fixes.rs (1) and docs/RULES-DECISIONS.md (1).
- Evidence: git log 55d87a0, 659ebd3; git merge-tree --write-tree --name-only main audit-choose-one-modes (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (choose-one-modes); r7 audit merge notes.

**C03. audit-chosen-records (4eb81c8): a move chooses; other picks are chosen when the text says so.** Unmerged, untouched; worktree scratchpad wt4/chosen-records.
- Fixes: A44 (I'm Never Not by Your Side no longer readies Tod: RULES-DECISIONS §17); "him" and a named location of a move are chosen.
- At merge: Its plan is stale: main's 568a2ed already notes move picks (MV_LOC would emit a doubled "chosen"; remove main's line), and lab_reveal.rs conflicts in 13 places. Every main pick written since (`lab_heal_spread`, `lab_source_under`, `support`, `lab_permanent_choice`, `lab_linked_family`, `lab_move_many`, `mg_complete`, `mv_here`) must go through its `note_pick`. Move `F_NO_CHOICE` off bit 29 (main's `F_UNDER_REQ`; bit 30 is free). Un-ignore `chosen_tuk_tuk_moving_an_exerted_tod_leaves_him_exerted`. data/executable.min.json is regenerated with its export_cards.py change.
- Python: `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/chosen-records.patch` (chosen_rules.py, movement_rules.py, resolution.py, test_chosen_rules.py), copied unapplied from the scratchpad's r6/patches/ (sha256 in H03).
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in crates/engine/src/lab_reveal.rs (13 hunks), crates/engine/tests/lockstep_fixes.rs (1), data/executable.min.json (1) and docs/RULES-DECISIONS.md (1).
- Evidence: git log -1 4eb81c8; git merge-tree --write-tree --name-only main audit-chosen-records (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (chosen-records); r7 audit merge notes.

**C04. audit-condition-checks (8155791, 2d02037): an "if" before its "may"; the empty inkwell.** Unmerged, untouched; worktree scratchpad wt4/condition-checks.
- Fixes: A43; A45 (decision 9: Rust becomes true for an empty inkwell, as Python).
- At merge: Its recipe is stale: main (3d2ff53) keeps one `Snap` per slot, so drop its DEPARTED_N ring and make `Pred::Bound`'s BOUND_UNDER read `departed_snap(source)`; its `Frame::recovered`/`discarded` and `RevealSpec::pr_bound` duplicate main's `rec_card`, `disc_ser` and `pr_exact_ok` (4b385be). Its RULES-DECISIONS section rests decision 9 on "what the Python engine does"; main's RULES-DECISIONS §13 gives the rules that decide it (A45). Its planner/lockstep.py hunk adds `record_as_recorded` (376 recorded games replay only through it).
- Python: `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/condition-checks.patch` (engine.py, resolution.py, test_resolution.py, planner/lockstep.py), copied unapplied from the scratchpad's r6/patches/ (sha256 in H03).
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in crates/engine/src/game.rs (2 hunks), crates/engine/src/lab_exec.rs (7), crates/engine/src/lab_reveal.rs (1), crates/engine/tests/lockstep_fixes.rs (2) and docs/RULES-DECISIONS.md (2).
- Evidence: git log 8155791, 2d02037; git merge-tree --write-tree --name-only main audit-condition-checks (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (condition-checks); r7 audit merge notes.

**C05. audit-own-play-triggers (931006e): a card doesn't see its own play.** Unmerged, untouched; worktree scratchpad wt4/own-play-triggers.
- Fixes: A31 (Babyhead, Jessie, Buzz Lightyear - On the Way).
- At merge: Put the own-play check in `maybe_queue` before its `listen_ok` call (floats also call `listen_ok`); keep `Listen::own_play` beside main's new fields; regenerate output/core and data/executable.min.json (5 programs gain `this_or_another`). Replace its message's "Kept as it was ... paid 0" with decision 8. Does not fix A30 (free reveal plays).
- Python: `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/own-play-triggers.patch` (events.py, event_patterns.py, test_shift_observers.py, output/core), copied unapplied from the scratchpad's r6/patches/ (sha256 in H03).
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in crates/engine/src/lab.rs (2 hunks), crates/engine/src/lab_exec.rs (1), crates/engine/tests/lockstep_fixes.rs (1) and data/executable.min.json (1).
- Evidence: git log -1 931006e; git merge-tree --write-tree --name-only main audit-own-play-triggers (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (own-play-triggers); r7 audit merge notes.

**C06. audit-program-mismatches (045b4d7, d0f1583): card programs that differ from the printed text.** Unmerged, untouched; worktree scratchpad wt4/program-mismatches.
- Fixes: A01, A19, A20, A21, A22, A23, A24 (Andy's Room - Home Base, Woody - Leader of the Toys, both Isabelas, Mother Gothel - Underhanded Schemer, Marching Off to Battle, Tamatoa, Webby's Diary, Ares, Magica De Spell, Mulan - Standing Her Ground, Temporary Shift's removal).
- At merge: Drop its rules_catalog.py `_sentence_sequence` hunk (main has had it since 4b385be). Keep `note_removed(remover, slot, n)` on main's `EvDetail`; `lab_heal_spread` must call it. Un-ignore its two pm2 tests and pm5/pm7 as its notes say. Regenerate output/core (11 programs) and data/executable.min.json. On the branch it turned 94 corpus-r1 recorded games into python_error (measured against lockstep-b9707ce).
- Python: `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/program-mismatches.patch` (engine.py, predicate_rules.py, resolution.py, rules_catalog.py, test_resolution.py, output/core), copied unapplied from the scratchpad's r6/patches/ (sha256 in H03).
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in crates/engine/src/game.rs (9 hunks), crates/engine/src/lab_exec.rs (7), crates/engine/src/lab_reveal.rs (2), crates/engine/tests/lockstep_fixes.rs (5) and data/executable.min.json (1).
- Evidence: git log 045b4d7, d0f1583; git merge-tree --write-tree --name-only main audit-program-mismatches (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (program-mismatches); r7 audit merge notes.

**C07. audit-ready-riders (18f4870): "If you do" after a real ready; Mirabel; Moana and Raya.** Unmerged, untouched; worktree scratchpad wt4/ready-riders.
- Already on main: Its "If you do" needs a real ready (RR-1) is main's 9a6b7fb: drop its `OpKind::Ready` change, `F_RESTRICT_IF_READIED` (bit 24) and its engine.py hunk (byte-identical to 9a6b7fb's).
- Fixes: A18 (Mirabel Madrigal - Family Guardian).
- Superseded part: It makes Moana - Of Motunui and Raya - Headstrong restrict even when the ready is declined. That is right for their oldest printing, which the catalog compiles, and wrong for their current text ("If you do", A17, rule 1.1.5); its test `moana_and_raya_restrict_when_the_ready_is_declined` pins the old text.
- Python: `planner/runs/checkpoint2-a213a83/scratch-preserved/audit-branch-python-patches/ready-riders.patch` (engine.py, event_patterns.py, rules_catalog.py, test_event_patterns.py, output/core), copied unapplied from the scratchpad's r6/patches/ (sha256 in H03). On the branch it turned 155 corpus-r1 recorded games into python_error (Moana 117, Raya 14, readies 24).
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in crates/engine/src/lab.rs (1 hunk), crates/engine/src/lab_exec.rs (1), crates/engine/tests/lockstep_fixes.rs (2) and data/executable.min.json (1).
- Evidence: git log -1 18f4870; git merge-tree --write-tree --name-only main audit-ready-riders (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (ready-riders); r7 audit merge notes; planning pass CT-1.

**C08. audit-rule-kinds (eae736f, 8a4b0ad): statics and Shift modes the parser dropped.** Unmerged, untouched; worktree scratchpad wt4/rule-kinds.
- Fixes: A36 from the hand (FOOLS!), A37 (Anna - Soothing Sister), A38 (Roz - Always Watching: observations, determinize, loader), D11 (the loader no longer deals a public top card into a hidden zone), and the guest adapter's Shift-variant and Duo keying.
- Duplicates to drop: John Smith - Undaunted Protector's `require_targets`/`target_required`/its `md_destinations` (main has `filter_required`, `required_group_choices`, `md_destinations` since 568a2ed; keep the branch's destination rule and tests if main lacks them) and Angela - Night Warrior's `LabStatic::ability` with an FNV key and `ability_lost` (main has `lab_ability_lost` since 9a6b7fb).
- Also: OBS_LEN 472 -> 504 (no consumer in the repo reads the width). No Python patch.
- Trial merge: Cut from 6fddf00; main has 17 commits since. A trial merge into a213a83 (git merge-tree with a scratch object store, nothing written to the repository) conflicts in PARITY.md (3 hunks), crates/engine/src/game.rs (4), crates/engine/src/lab.rs (4), crates/engine/src/lab_exec.rs (3), crates/engine/src/lab_reveal.rs (2), crates/engine/tests/lockstep_fixes.rs (3), crates/guest/tests/loader.rs (1) and docs/RULES-DECISIONS.md (2).
- Evidence: git log eae736f, 8a4b0ad; git merge-tree --write-tree --name-only main audit-rule-kinds (at a213a83; conflict hunks counted in the tree it writes).
- Source: r6 audit-round leftovers (rule-kinds); r7 audit merge notes.

**C09. tool-scenario-parity (bb5f05e): the scenario check (a tool, no engine change).** Unmerged, untouched; worktree scratchpad wt5/scenario-parity.
- What it adds: crates/engine/src/bin/scenario_parity.rs, crates/engine/src/scenario_exact.rs (an exact loader, `Game::exact_*`), three lines in game.rs, docs/SCENARIO-PARITY.md. Cut from main 9c499f0.
- Python half: planner/scenario_parity.py is not in the lab's planner/. The project keeps it as evidence: planner/runs/scenario-parity-9c499f0/tool/scenario_parity.py (sha256 273e8e25...), and the whole Python copy it ran with, planner/runs/scenario-parity-9c499f0/py-scenario/ (copied from the scratchpad's r7/py-scenario; its SHA256SUMS lists 144 .py files, all OK). Its last run (9c499f0) is described in E06.
- Trial merge: main has 4 commits since 9c499f0; a trial merge into a213a83 (as above) has no conflicts.
- Evidence: git log -1 bb5f05e; git diff --stat main...tool-scenario-parity; git merge-tree --write-tree --name-only main tool-scenario-parity (at a213a83; conflict hunks counted in the tree it writes).
- Source: task brief.

## (d) Engine limits that aren't one card

Engine behaviour that isn't one card's program. Most are Rust gaps; D04 and D13 have Python parts.

**D01. A card shifted onto another inherits its base's once/twice-per-turn uses (Rust).** Wrong: Rust. Open on main and on every branch.
- Tod - Knows All the Tricks, IMPRESSIVE LEAPS: "Twice during your turn, whenever this character is chosen for an action or an item's ability, you may ready him."
- Rules: 6.1.13.2 (each ability checks itself); 8.10.5, 5.1.1.6 (the top card doesn't gain the text under it); 7.1.6.
- Now: Limit records are keyed by slot and ability, and a Shift resets only `pay_used`, so a second Tod shifted onto a Tod that used IMPRESSIVE LEAPS twice gets no third use. Also Meilin Lee - Popular Red Panda's KARAOKE QUEEN, Powerline - World's Greatest Rock Star's MASH-UP, The Madrigal Family - Every Generation's FAMILY BLESSINGS. The limit table has 16 rows and drops records when full. Python keys uses by uid and instance.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:1054-1066 `limit_ok` (key `(slot << 16) | effect`; 16-row table); engine-rs/crates/engine/src/game.rs:2909 (`shift_onto` resets only `pay_used`).
- Source: planning pass SH-4 (ELC-2, NM-5).

**D02. Duo and Combo Shift: what the second base doesn't pass on (Rust).** Wrong: Rust. Open on main and on every branch.
- Sulley & Boo - Scare Buddies, Combo Shift 4 ⬡ (as in A33)
- Mickey Mouse & Minnie Mouse - Adventuring Duo, Duo Shift 0 ⬡ (as in A33)
- Rules: 8.10.5 (the shifted character keeps the effects on what it is put on); 8.10.8.3, 8.10.8.4, 8.10.6.
- Carried since 36368d3/3ed04dc: modifiers, timed keywords and numbers, classifications, restrictions, permissions, end-of-turn banish, damage barrier, auras and referee rows (`absorb_effects`), gained abilities (`move_grants`), damage (`duo_onto`).
- Not carried: (1) limit records keyed by the second base's slot (Python canonicalizes `resolved_counts` onto the anchor; 36368d3 known issue); (2) floating triggered abilities bound to the second base's slot (`Float.bound` is not repointed; Medallion Weights' "Whenever they challenge another character this turn") stay on the emptied slot; (3) this turn's singing bonus on the second base (`Perm::sing_bonus_turn`, added by a213a83 after `absorb_effects` was written; Ancestral Guitar's +2). (2) and (3) were found by reading `absorb_effects` at a213a83; no test or corpus game shows them.
- Position: Which base's location the stack keeps is A34.
- Evidence: engine-rs/crates/engine/src/game.rs:2974-3065 (`absorb_stack`, `absorb_effects`: no float, limit or `sing_bonus_turn` handling).
- Source: merges 36368d3, 3ed04dc, 3d2ff53 known issues; planning pass SH-4.

**D03. A departed source's facts are one snapshot per slot (Rust).** Wrong: Rust. Open on main and on every branch; latent.
- Sulley & Boo - Scare Buddies, THE POWER OF FRIENDSHIP: "When this character is banished, if any of the cards that were under them are character cards, you may play those characters from your discard for free."
- Goofy - Ghost of Jacob Marley, GRAVE OUTCOME: "When this character is banished, each opponent chooses and discards a card for each card that was under him."
- Rules: 6.1.11; 6.2.4; 6.7.7.
- Now: The departure snapshot lives in `trail.snap[slot]`. If a second card enters that slot and leaves play while an ability of the first card waits, the first card's facts are gone: its pile, its ink drop ("if you removed an ink drop to play her", Madam Mim - Resourceful Trickster, Wasabi - Future Thinker), its last-known stats. Also Mickey Mouse - Bob Cratchit's A GIVING HEART and Donald Duck - Fred Honeywell's WELL WISHES. No corpus game shows it. Python carries the facts in the event context.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:2941 `note_departed` and 2994 `departed_snap` (one `Snap` per slot, checked by `Perm::seq`).
- Source: merge 9c499f0 known issues; planning pass ID-4 (AL-18).

**D04. Physical card identity outside play (RULES-CHECK B32).** Wrong: both engines. Open on main and on every branch.
- Firefly Swarm, (mode 2): "If 2 or more other cards were put into your discard this turn, banish chosen character."
- Belle - Snowfield Strategist, WINTER STOCKPILE: "Whenever one of your characters is banished, you may put that card from your discard into your inkwell facedown and exerted."
- Rules: 6.1.6 ("other"); 7.1.6 (a card that changed zones is a new card); 6.1.11.1 ("that" card in a new zone is not found, even if another card has its name).
- B32 (Rust): Rust's turn history keeps card ids, so Firefly Swarm played again in the same turn (returned by Buzz Lightyear - Jungle Ranger or Hercules - Young Rescuer) counts its own earlier trip to the discard as "other". Python excludes it by physical card.
- "That card" in the discard (Rust): `take_from_discard` takes the copy put there last by card id, so another copy stands in once the card has left: Belle - Snowfield Strategist, Motunui - Island Paradise, The Horned King - Wicked Ruler, Ellie Fredricksen - Adventure Partner, Ichabod Crane - Scared Out of His Mind, Merlin - Envisioning the Future, Nibs - Lost Boy; Sulley & Boo's "those characters" match by card, not by the exact cards (RULES-DECISIONS §3 calls it a known limitation). Main has discard serials (`disc_ser`, `pr_exact_ok`, 4b385be) used only for plays.
- Python: Python keeps a card's instance when it leaves the discard and comes back, so "that card" still matches it.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3817-3840 `hist_count`; engine-rs/crates/engine/src/lab_exec.rs:2897 `take_from_discard`; docs/RULES-CHECK-2026-11-17.md B32; play_rules.py `exact_instance` (Python instance kept across zones).
- Source: merge 9c499f0 known issues; merge 4b385be left open; planning pass ID-5, ID-6, ID-7.

**D05. Slot identity for cards in play: a new card in a slot inherits what the old one left (Rust).** Wrong: Rust. Open on main and on every branch.
- Nibs - Lost Boy, LOOK WHO'S BACK: "When this character is banished in a challenge, return this card to your hand."
- Medallion Weights, DISCIPLINE AND STRENGTH: "⟳, 2 ⬡ — Chosen character gets +2 ¤ this turn. Whenever they challenge another character this turn, you may draw a card."
- Judy Hopps - Always Vigilant, GOT YOU NOW: "When you play this character, if you played another character this turn, you may banish chosen character with 5 ¤ or more."
- Rules: 7.1.6; 6.1.11; 6.1.6; 7.7.4.2.
- Queued abilities: An ability that names its own card or its event's card acts on whatever card later took the slot: `lab_source_return` bounces the slot if it is occupied (Nibs - Lost Boy, Will o' the Wisp - Forest Spirit, HeiHei - Persistent Presence, reached with Duke Weaselton - Surly Crook filling the slot first), and an event subject is kept as a slot (Merida - Formidable Archer's "that character", Stitch - Rock Star's "them").
- History: "This character" / "another character" history counts compare slots: Judy Hopps - Always Vigilant, the "Traveler" characters (Ariel - Curious Traveler and others), Willie the Giant - Ghost of Christmas Present, Lady Tremaine - Sinister Socialite.
- Floats: A floating triggered ability bound to a character keeps the slot (Medallion Weights; Next Stop, Olympus): a new card in the freed slot inherits it. The float table holds 8 and drops a ninth silently.
- Python: follows the card (uids and instances).
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:2867-2873 `lab_source_return`; engine-rs/crates/engine/src/lab_exec.rs:3826, 3833 (`hist_count` compares slots); engine-rs/crates/engine/src/lab_exec.rs:114-125 (`Float { bound: u8 }`, FLOAT_N 8), 617 `queue_floats`, 641 `lab_spawn`.
- Source: merges 02df882, 80feb23, 568a2ed known issues; planning pass ID-1, ID-2, ID-3.

**D06. Sing Together offers at most 512 groups (RULES-CHECK B38, Rust).** Wrong: Rust. Open on main; the exact fix (one singer at a time) is on no branch.
- A Pirate's Life, Sing Together 6: "Any number of your or your teammates' characters with total cost 6 or more may ⟳ to sing this song for free."
- Kristoff's Lute, MOMENT OF INSPIRATION: "⟳, 2 ⬡ — Reveal the top card of your deck. You may play it as if it were in your hand. ..."
- Rules: 8.12.1, 8.12.2 (every group whose total is enough, extra singers included); 8.12.3 (each singer's "whenever this character sings" triggers).
- Now: `sing_masks` lists groups smallest first and stops at 512 (a move list). From the hand every group fits up to 9 ready singers; with 10 or more the largest groups are missing. Through a play instruction (Kristoff's Lute, Dash Parr - Super Fast) the instruction's other options share the list, so it can bind at 9. Python picks singers one at a time. `How::SingAll` is unused.
- Evidence: engine-rs/crates/engine/src/game.rs:2337-2349 `sing_masks` (`if out.len() >= 512`); docs/RULES-CHECK-2026-11-17.md B38; commit a213a83, known issues.
- Source: merge a213a83 known issues; planning pass PO-2.

**D07. Fixed capacities change the game silently when a legal game exceeds them (Rust).** Wrong: Rust. Open on main and on every branch; no corpus game is known to reach one.
- Rules: glossary "deck" (no upper limit); 7.3.3 (no maximum hand size); 6.2.3; 1.7.2.
- Limits: MAX_ZONE 60: a longer deck is truncated (`set_zone_cards`), a card put on the bottom of a full deck vanishes (`put_bottom`), a 61st card in hand goes to the discard (`push_hand`), a full discard refuses (`disc_append`). MAX_SLOTS 40: a 41st permanent goes to the discard (`enter_fresh`). MAX_BAG 32: a 33rd waiting ability is dropped (`push_bag`). An effect over 80 steps stops (`run_lab`). REF_N 24 and PAY_N 16 drop rows. AURA_N 16 drops a timed grant (A29), FLOAT_N 8 a float (D05), the 16-row limit table a record (D01). MAX_UNDER 16: Boost is refused at 16 cards under, and a Shift onto a 16-card stack is paid and the Shift card discarded (Scrooge's Counting House - Ebenezer's Office with Donald Duck - Fred Honeywell adds two cards a turn). LIMBO_N 4 asserts (Core needs 2).
- Evidence: engine-rs/crates/engine/src/game.rs:17-22, 366, 387-388 (constants); engine-rs/crates/engine/src/game.rs:6491, 5794, 5815, 5360, 2862, 4172-4175; engine-rs/crates/engine/src/lab_exec.rs:1427 (`steps > 80`).
- Source: planning pass RB-1 (DC-21), SH-5 (KW-26).

**D08. Keyword and aura recursion is capped at depth 32 and answers "no aura" silently (Rust).** Wrong: Rust. Open on main; no Core card reaches it.
- Game Preserve - Protected Land, EASY TO MISS: "While there's a character with Evasive here, this location gains Evasive."
- Rules: 8.1.1; 6.4.1.
- Now: The only Core static whose test reads the keyword it grants is Game Preserve - Protected Land, and its chain stops at depth 2.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:28-30 (`recurse_enter`: `if depth.get() >= 32 { return false; }`).
- Source: planning pass RB-2 (ELA-31).

**D09. Move::Activate ids number the abilities usable now, so one id names different abilities across positions.** Wrong: Rust. Open on main.
- Now: `Move::Activate { ability: 160 + i }` indexes the card's currently usable abilities, so once one is spent or unpayable the same id names another. The right ability resolves; replays, logged moves, policy targets and training data keyed by move id see one id mean two abilities. view.rs `action_features` (f[12]) and `describe` print the id.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:5660-5664 `lab_acts`; engine-rs/crates/engine/src/game.rs:3432 `do_activate`.
- Source: planning pass RB-3 (ELA-33).

**D10. The position loader loses state the engine keeps (guest-protocol reconstruction).** Wrong: Rust. Open on main; guest matches are paused, lockstep uses `from_setup`.
- Mulan - Martial Arts Master, WAY OF THE HERO: "When you play this character, chosen character gets +2 ¤ and gains "Whenever this character challenges another character, draw a card" this turn."
- Powhatan's Staff, STEP FORWARD: "⟳, 1 ⬡ — The next character you play this turn enters play exerted and gains Bodyguard until the start of your next turn."
- Rules: 6.2.7.1 (floating triggered abilities); 6.7.9 (entry modifiers); 6.1.13.
- Not rebuilt: (1) granted triggered abilities: `install_referee` skips `lasting_effects[].abilities` (Mulan - Martial Arts Master, Hero Work), and the rows arrive as [""] without the granting card, because compiled granted programs have no `source_text`; (2) pending next-entry rows (`Trail.entry`, Powhatan's Staff): `install_player_effects` ignores `next_entry`; (3) this turn's play permissions and extra ink (`play_permission`, `ink_allowance` rows ignored); (4) floating triggered abilities (the protocol doesn't send them; Medallion Weights); (5) positions in the middle of a resolution; (6) the restriction key `challenge_owner`. Used limited abilities, this turn's history, timed effects, damage barriers, Lilo's used prevention and timed classifications are loaded.
- By design: hidden zones are re-dealt from the decklist; the loader check compares legal moves only (E08).
- Evidence: engine-rs/crates/guest/src/lib.rs:615-700 `install_referee` and 796-818 `install_player_effects` (`_ => {}` for the other kinds); planner/guest_match.py:315-357 (`_player_effects` sends these kinds); engine-rs/docs/CHECKPOINT-2026-11-17.md, "Position loader: state still not rebuilt".
- Source: merges 3ed04dc, 36368d3 known issues; planning pass HN-5 (DC-39, ELB-46, ELC-39, NM-6).

**D11. The position loader can put a revealed deck top in the deck twice.** Wrong: Rust. Open on main; fixed on unmerged audit-rule-kinds (eae736f).
- Now: `Game::from_visible` deals face-down cards under permanents, the ink cards and a hidden hand from the hidden pool first, and only then removes a public deck top from that pool and puts it on top. If the dealing drew that card, the rebuilt deck holds it twice and is one card too long. The main session's match harness reported it in 43 of 14,446 rebuilt main-phase positions over 200 Python-engine games; its notes are copied to the project, its scan is not, so that count is reported, not re-verified (the code order above is checked at a213a83). It affects only guest-protocol reconstruction (crates/guest); lockstep uses `from_setup`. audit-rule-kinds removes the top card from the pool before dealing.
- Evidence: engine-rs/crates/engine/src/game.rs:1141-1199 (`from_visible`: dealing at 1156-1186, `remove_one(&mut pool, top)` at 1187-1190); branch audit-rule-kinds eae736f (the same removal moved before the dealing).
- Source: main session match harness (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/notes-from-merges.md).

**D12. Picks in canonical order: hand order after a multi-return, group order (Rust).** Wrong: Rust. Open on main; not a rules question.
- Now: Rust offers multi-pick choices only in ascending slot order (`zcr_options`), so the cards reach the hand in slot order; Python adds them in the order chosen (Un Poco Loco, Never Gonna Let You Cry, Alice - Well-Read Whisper; 23 positions in the main session's encoder parity run, a reported count not re-verified here). Hand order doesn't matter to the rules but matters to exact parity, encoders and the comparison. The same canonical order decides A41.
- Evidence: engine-rs/crates/engine/src/lab_reveal.rs:2421-2427 `zcr_options`.
- Source: main session encoder parity run (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/notes-from-merges.md).

**D13. Latent gaps no Core card reaches.** Wrong: both engines. Open; listed so a new card doesn't meet them unannounced.
- List: (1) kill credit for ability damage, 1.8.1.4's second clause: neither engine (02df882); (2) a player reaching 20 lore from locations in the Set step wins at once in Rust, before that step's triggered abilities resolve (b96b0e9); (3) a numbered Singer granted by `apply` for "this turn" or "until the start of your next turn" is stored as the bit only, a singing bonus not lasting "this turn" is not stored, and the native `singer_turn` path and the loader's `settle_loaded_singer` are not settled by 8.1.2 (a213a83); (4) dead Rust paths that disagree with the live ones: compile.rs `KwGrant::Singer` stores an absolute value where `sing_value` adds a difference, the generic `OpKind::MoveDamage` arm notes a removal when 0 moved (both unreachable for catalog programs); (5) activated-ability extra costs Rust doesn't pay (an `exert` atom, a second atom; 80feb23); (6) legacy put-damage instructions skip damage replacements; `dur_of` has no "next_end" or "while_source"; (7) Rust checks a floating trigger's condition when it fires, not as it resolves (6.2.4); (8) Visiting Christmas Past's pile picks take each picked card out of its pile at once rather than at the finish, which nothing can see, since no game state check runs while it waits (Rust; 9c499f0); (9) `MoveDrawLocation` with a moved-to location that has left play draws 0 in Rust, where Python falls back to the event's `location_lore`; only Touch the Sky moves and draws this way, and it has no event (9c499f0).
- Evidence: crates/engine/src/compile.rs:1014, 1443 (`KwGrant::Singer`); engine-rs/crates/engine/src/lab_exec.rs:2029 (generic `OpKind::MoveDamage` arm); engine-rs/crates/engine/src/lab_reveal.rs:3564-3573 `lab_under_to_ink` (its comment: "A picked card leaves its pile at once"); engine-rs/crates/engine/src/lab_exec.rs:2229-2248 (`OpKind::MoveDrawLocation`: with `moved_loc` set but no longer a location, `lore` is None and nothing is drawn).
- Source: merges 02df882, 80feb23, b96b0e9, a213a83 known issues; merge 9c499f0 known issues carried (items 3 and 4 of its notes); planning pass not-a-problem items ELA-42, ELA-46, ELB-13, ELB-34, ELA-51, ELA-52, AL-19, AL-29, RB-4.

**D14. The position loader doesn't offer Pluto - Determined Defender's Shift with Pluto entering play exerted.** Wrong: Rust. Open on main; found by the final checks' loader check, not diagnosed.
- Pluto - Determined Defender, Shift and Bodyguard: "Shift 5 (You may pay 5 ⬡ to play this on top of one of your characters named Pluto.) Bodyguard (This character may enter play exerted. An opposing character who challenges one of your characters must choose one with Bodyguard if able.)"
- Rules: 8.3.2 (Bodyguard: "This character may enter play with the exerted state rather than the ready state."); 8.10.1 (Shift).
- Where: corpus-r1/c09895, seat 1, turn 12, decisions 24 to 27 (tag `history`): 4 legal-move differences, the only ones the loader check finds at a213a83 (58,678 decisions in 984 games).
- What: The referee offers Pluto's Shift with Pluto entering play exerted (Bodyguard); the position lorcana-guest rebuilds from the protocol message doesn't. Lockstep replays the same game to the end with equal move lists (71 of 71 segments), so the engine offers the move when it plays from the start: the gap is in rebuilding the position. It was already there at b9707ce (loader-check-b9707ce: Pluto 4, Stand Out 3).
- Settled by: a diagnosis of the rebuilt position: which state the protocol message carries and the loader drops.
- Evidence: planner/runs/loader-check-a213a83-recorded-catalog/findings.jsonl (its 4 rows, corpus-r1/c09895) and summary.json; planner/runs/loader-check-b9707ce/summary.json; planner/runs/lockstep-a213a83/results.jsonl (corpus-r1/c09895: ok, 71 of 71 segments).
- Source: final checks at a213a83 (docs/CHECKPOINT-2026-11-18.md, section 6).

## (e) Harness and tooling limits

None of these is a rules difference. Each can make a comparison report a difference that isn't there, hide one that is, or give up on a game.

**E01. Look-alike positions: the summaries show only how many cards are under a card and no granted keywords.** Open; no corpus game stops on it at a213a83.
- Scrooge McDuck - Reformed Ebenezer, SPREADING JOY: "When you play this character, you may put a card from the top of your deck facedown under each of your other characters. If you do, those characters gain Ward until the start of your next turn."
- Rules: 5.1.1.9 (a faceup card under a card is public); 7.4.2.1 (face-down cards may be counted).
- Now: Both summaries write `under{N}` and no keywords. Positions that differ only in which cards are under a card (which face down, their order) or in granted keywords look alike, and the plain quotas (KEEP 8 per start, 32 in all; 24 and 96 more since 36368d3) can drop the one Python reached. Scrooge's facedown orders (24 orderings) were the known case. At a213a83 the games that used to stop on it replay to the end (corpus-r1/c02019, c03427, c06656, c07041, corpus-r2/c06186, c06878), held by b96b0e9's ranking by Python's target names and 36368d3's further quota; a hidden choice with more look-alikes than the quotas and no target name can still drop the right one (b96b0e9 known issue).
- Evidence: engine-rs/crates/engine/src/game.rs:6512-6551 `summary`; planner/lockstep.py `summary`; engine-rs/crates/engine/src/bin/lockstep.rs:38-46 (KEEP, KEEP_ALL, KEEP_MORE, KEEP_MORE_ALL); planner/runs/lockstep-a213a83/results.jsonl and planner/runs/lockstep-a213a83-r2/results.jsonl (the six games ok).
- Source: merges 3ed04dc, 8d81a3a, 36368d3, b96b0e9 known issues; planning pass HN-2 (ELB-41, ELC-38), NM-7.

**E02. The lockstep search budget (60,000) runs out.** Open; the 7 diverged games at a213a83 (F01).
- Dig a Little Deeper, (song): "... Look at the top 7 cards of your deck. Put 2 into your hand. Put the rest on the bottom of your deck in any order."
- Kida - Crystal Scion, FLOOD OF POWER: "When you play this character, each player may put up to 5 cards from their discard into their inkwell facedown and exerted."
- Now: `settle` is a depth-first search in legal-move order with BUDGET 60,000. "Put the rest on the bottom in any order" after Sing Together (Dig a Little Deeper, Never Too Far Apart) and Kida - Crystal Scion's picks exhaust it. Such a game is reported as `diverged` (with `"exhausted": true`), not separately. The planning pass reports that with a 2,000,000 budget most of these games replay to the end (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/tasks/harness.md, HN-3). Its probe runs are not in the project (the scratchpad's r7/cons/, 2.6 GB, not copied), so that is reported, not re-verified. No engine difference is known in these games; none is shown either.
- Evidence: engine-rs/crates/engine/src/bin/lockstep.rs:25 (`const BUDGET: usize = 60_000`); planner/runs/lockstep-a213a83/results.jsonl, planner/runs/lockstep-a213a83-r2/results.jsonl (`at.exhausted`).
- Source: merges 9c499f0, 8d81a3a, 36368d3 known issues; planning pass HN-3 (ELB-42, ER-48, ELC-36).

**E03. compare_lockstep.py counts every rust_exited, panic or bad_input game as WORSE.** Open; no such game in the final runs.
- Now: Such a game is WORSE whatever the base run's status, so a run compared with itself reports WORSE for each. b96b0e9 fixed the other half: an options divergence carries its earlier outcome checks, and a mismatch only one run reached is listed as NOT COMPARED.
- Evidence: engine-rs/tools/compare_lockstep.py:72-74.
- Source: planning pass HN-1 (ELA-34, ELB-43, ELC-35), PC-09 residue.

**E04. No per-game time limit in the lockstep runner.** Open.
- Now: planner/lockstep.py reads each Rust answer with no timeout. Every merge of this checkpoint ran an outside watchdog (600 CPU-seconds per game; the final merge's script is copied to planner/runs/checkpoint2-a213a83/final-merge-run-files/watchdog.py); the last hung games (corpus-r2/c02160, c09263) were fixed by 474c836 and take 0.07 s.
- Evidence: planner/lockstep.py:250 (`proc.stdout.readline()`), 259 (`proc.wait()`); planner/runs/lockstep-a213a83/watchdog.log.
- Source: planning pass HN-4 (ELC-37).

**E05. Determinization re-deals cards that became known in hidden zones.** Open; legality is unaffected, information sets for search and training are.
- Maleficent & Diablo - Evil Incarnate, FOOLS! (5 character cards go to the bottom in a chosen order)
- Roz - Always Watching, ALWAYS: "Each opponent plays with the top card of their deck faceup."
- Rules: 7.2.3 ("the order in which the faceup cards are added to the deck must be known by all players").
- Now: FOOLS!'s faceup bottom order and Roz's top card once drawn or inked stay known, but planner/pilot.py `determinize` shuffles the opponent's whole hand and deck and Rust view.rs `determinize` re-deals hidden zones (audit-rule-kinds keeps only a current public top fixed). Python records `known_bottom_order`; nothing reads it there.
- Evidence: planner/pilot.py:67-78 `determinize`; engine-rs/crates/engine/src/view.rs:15 `determinize`.
- Source: planning pass HN-6 (AL-38).

**E06. The scenario check: an unmerged tool, last run at 9c499f0.** Open.
- State: Rust half on branch tool-scenario-parity (C09). Python half not in the lab's planner/; it and the Python copy it ran with are evidence in planner/runs/scenario-parity-9c499f0/ (tool/, py-scenario/), and the original test files it reads are in planner/runs/checkpoint2-a213a83/scratch-preserved/audit-tests-originals/. A repeat needs the driver's `SCRATCH` constant pointed there and the binaries rebuilt from the branch; it has not been tried. Last run at 9c499f0 over 1,769 audit, keyword and re-audit tests: same 1,618, partial 5, differs 54, not loadable 92. Five engine merges since; not rerun. Most of its differences were fixed by 8d81a3a, 36368d3, b96b0e9 and a213a83; the ones still open at a213a83 are items A02, A03, A07, A13, A14, A15, A24, A25, A26, A27, A29, A32, A33, A35, A36, A37, A39 and D06.
- Limits it has: (a) a test that edits the catalog (the Universal Shift test edits Li Shang - Valiant Leader) is compared against Rust's printed card; (b) it can't load `next_entry` or `singing_bonus` timed rows (both now exist on main) and stops replaying a test after a failed segment, so for Powhatan's Staff it compared only the Staff's keyword; (c) a segment search that exhausts its 60,000 budget reports "differs" (Never Too Far Apart). Its documented limits: choices inside a segment are not compared one for one; hidden turn state is compared by its effects; option strings collapse payment variants, Duo stack orders and Sing Together groups; only what the tests reach is checked; outcome listings stop at 3,000 Python or 60,000 Rust positions.
- Evidence: branch tool-scenario-parity docs/SCENARIO-PARITY.md and commit bb5f05e message.
- Source: planning pass HN-7 (SP1-9, SP3-8, SP6-7).

**E07. The recorded corpora were made under rules corrected since.** Open; re-recording waits for the next round's merges.
- Now: corpus-r1 and corpus-r2 were recorded at b9707ce. Each later rules correction makes some recorded moves illegal, and the replay stops as python_error (334 games, F05-F08). planner/lockstep.py keeps `RECORDED_CATALOGS` so traces that name the old catalog digest still load. The three guest runs can't be re-recorded without guest matches, which are paused. The audit branches would add more (C02, C04, C06, C07).
- Skipped checks: 4 outcome checks were skipped ("first move matched loosely"), all a `play_rule` from the discard: corpus-r1/c01864 (Bellwether - Highly Qualified), guest-grok4-v4-20261117/g0070 and g0072 (Belle - Accomplished Mystic), corpus-r2/c03998 (Priya Mangal - Immovable Fan).
- Evidence: planner/lockstep.py:41 (`RECORDED_CATALOGS`); planner/runs/lockstep-a213a83/results.jsonl, planner/runs/lockstep-a213a83-r2/results.jsonl.
- Source: planning pass HN-8 (ELB-44, ELC-40, AL-12).

**E08. The loader check compares legal moves only.** Open.
- Now: planner/loader_check.py rebuilds positions and compares the moves offered; outcomes from loaded positions are covered only by targeted tests (crates/guest/tests/loader.rs), not by a corpus-wide comparison.
- Evidence: engine-rs/docs/CHECKPOINT-2026-11-17.md, position loader.
- Source: checkpoint 1 docs.

**E09. Whether the black-box guest accepts turn_history's by_owner is unknown.** Open; only Alex can settle it (grok-guest is off limits and no guest match may run).
- Now: planner/guest_match.py exports `by_owner` on each `turn_history` event that has one since 9a6b7fb (documented in planner/GUEST_PROTOCOL.md). A strict guest parser must accept the new optional field.
- Evidence: commit 9a6b7fb, item 8.
- Source: planning pass other owner ELB-45.

**E10. guest_judge.replay can't replay a recording made with the old catalog, so the plain loader check checks nothing.** Open; a harness change for a later pass (v4 judging uses the same function and is paused).
- Now: planner/loader_check.py replays each recording with planner/guest_judge.py `replay`, which requires the replay digest to equal the recorded `replay_sha256`. The digest hashes the whole trace, whose setup entry names the catalog in use, and the catalog changed in 4b385be. So at a213a83 the plain loader-check command checks 0 decisions: 901 of its 984 games fail with "replay does not reproduce the recorded game" and 83 fail earlier in the replay. planner/lockstep.py accepts the recorded catalog (`RECORDED_CATALOGS`, `catalog_digest`) while every move and event must still reproduce; guest_judge.replay doesn't.
- Effect: v4 judging of recorded games uses the same function, so it would hit the same wall when it resumes.
- Used instead: the final checks ran the loader check through planner/runs/checkpoint2-a213a83/loader_check_recorded_catalog.py, which gives the replay lockstep's rule and edits no file: 58,678 decisions, 4 differences (D14), 93 problems (all python_error in lockstep-a213a83 too).
- Fix: give guest_judge.replay lockstep's RECORDED_CATALOGS rule (a harness change).
- Evidence: planner/guest_judge.py:58-59 (`replay`: "replay does not reproduce the recorded game"); planner/lockstep.py:41 (`RECORDED_CATALOGS`), 44 (`catalog_digest`), 204; planner/runs/loader-check-a213a83/summary.json and problems.jsonl (0 decisions, 984 problems); planner/runs/checkpoint2-a213a83/loader-check.log, loader_check_recorded_catalog.py and loader-check-recorded-catalog.log.
- Source: final checks at a213a83 (docs/CHECKPOINT-2026-11-18.md, section 6).

## (f) The remaining lockstep games, by cause

Everything in the final runs that isn't a clean replay, grouped by cause.

| Run | Games | ok (clean) | diverged | python_error | outcome checks compared | Rust-only | Python-only | skipped |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| lockstep-a213a83 (corpus-r1 and the three guest runs) | 11,428 | 11,166 (11,159) | 2 | 260 | 22,087 | 1 | 6 | 3 |
| lockstep-a213a83-r2 (corpus-r2) | 10,000 | 9,921 (9,915) | 5 | 74 | 19,646 | 1 | 6 | 1 |

No rust_exited game; the watchdog killed nothing. The 13 games with an outcome-set mismatch are all status ok (they replay to the end): 11 are F02, one F03, one F04. The 334 python_error games are F05-F08 (199 + 90 + 1 + 44); none became python_error after 9a6b7fb.

**F01. Search budget exhausted: 7 diverged games.** Harness limit (E02); no engine difference known.
- Games: corpus-r1/c03840 (Kida - Crystal Scion; 88 of 103 segments passed; 98,790 positions explored), corpus-r1/c06562 (Never Too Far Apart; 54/57), corpus-r2/c01269 (Dig a Little Deeper; 55/69), c02899 (Kida - Crystal Scion; 85/112), c06966 (Dig a Little Deeper; 54/76), c07000 (Never Too Far Apart; 69/97), c08589 (Never Too Far Apart; 73/155). Each first difference has `"exhausted": true`. The same seven are listed in 36368d3's known issues.
- Evidence: planner/runs/lockstep-a213a83/results.jsonl, planner/runs/lockstep-a213a83-r2/results.jsonl, divergences.jsonl.
- Source: final lockstep runs.

**F02. Aladdin & Genie - Mischievous Pals' bottom order: 11 games, Python-only.** Engine (A07).
- Games: corpus-r1/c00444 (49 Python-only positions), c02460 (1), c04287 (8), c07206 (2), c07231 (49), c08476 (8); corpus-r2/c06435 (8; shifted onto Morph - Little Imitator), c06876 (8), c07651 (8), c09015 (8), c09408 (1). Every game replays to the end (status ok).
- Evidence: planner/runs/lockstep-a213a83/outcome_checks.jsonl, planner/runs/lockstep-a213a83-r2/outcome_checks.jsonl.
- Source: final lockstep runs.

**F03. Stitch - Rock Star draws after "exert them" failed: 1 game, Rust-only.** Engine (A13).
- Game: corpus-r1/c01264 segment 49 (two Stitch - Rock Stars; Woody - Waiting for a Friend played): Rust 3 positions, Python 2, Rust-only 1. Status ok.
- Evidence: planner/runs/lockstep-a213a83/outcome_checks.jsonl.
- Source: final lockstep runs.

**F04. Grab Your Bow banishing one card at a time: 1 game, one position each way.** Engine (A41).
- Game: corpus-r2/c00190 segment 56: Rust 16, Python 16, Rust-only 1, Python-only 1. Status ok. Not attributed in any merge message (0c786d6 first saw it: "past where that run stopped").
- Evidence: planner/runs/lockstep-a213a83-r2/outcome_checks.jsonl.
- Source: final lockstep runs.

**F05. python_error, 199 guest traces recorded before the B1-B3 corrections (b9707ce).** Old recordings.
- Games: guest-grok2-v4-20261117 76, guest-grok4-v4-20261117 116, guest-grok-judge 7. python_error in every run since lockstep-b9707ce (6fddf00), which says "guest traces recorded under the old rules that no longer replay". The corrections then: B1 (a once-limited ability is used up only when it fully resolves), B2, B3 (no placeholder target for "exert all"), and the costless "Once during your turn, you may [A]" shape; the run did not break these 199 down by correction (for old corpus-1 it found B3 324, B1 92, costless once 485). Errors: IndexError 107, "replay out of step: wrong player to act" 70, "replay does not reproduce the recorded game" 22. Ids in the JSON.
- Evidence: planner/runs/lockstep-6fddf00 and lockstep-b9707ce (first python_error); commit b9707ce message; planner/runs/lockstep-a213a83/results.jsonl.
- Source: final lockstep runs; commit b9707ce.

**F06. python_error, 90 games: Look What You've Done's catalog correction (4b385be).** Old recordings.
- Games: 39 corpus-r1 and 51 corpus-r2, each with Look What You've Done in a deck. The corrected program no longer asks the old spurious "may" after the damage, and discarding the card now triggers its play from the discard, so the recorded answers no longer fit (RULES-CHECK B26). Each break step and reason is in worse-excused.txt of lockstep-4b385be and -r2. Ids in the JSON.
- Evidence: planner/runs/lockstep-4b385be/worse-excused.txt, lockstep-4b385be-r2/worse-excused.txt; commit 4b385be message.
- Source: final lockstep runs; commit 4b385be.

**F07. python_error, 1 game: Mulan - Elite Archer's TRIPLE SHOT after Resist (2204038, decision 5).** Old recording.
- Game: corpus-r1/c06319: Mulan (2 ¤) challenges Yao - Snow Warrior (Resist +2); the corrected engine deals 0 and TRIPLE SHOT deals 0, and at move 48 the recorded action index 4 is out of range (IndexError).
- Evidence: commit 2204038 message.
- Source: final lockstep runs; commit 2204038.

**F08. python_error, 44 games: "[may] ready X. If you do" when X was already ready (9a6b7fb).** Old recordings.
- Games: 21 in corpus-r1 and the guest runs (18 corpus-r1, guest-grok2-v4-20261117 g0017, g0129, g0141) and 23 in corpus-r2. After such a ready the corrected engine leaves the character free to quest or challenge (5.1.1.1, 6.1.5.1; RULES-DECISIONS §4), so the recorded move numbers stop fitting. By card: Gosalyn Mallard - The Quiverwing Quack 16, Goofy - Marley's Clumsy Spirit 6, Rama - Vigilant Father 5, Daisy Duck - Trendy Traveler 4, Abby Park - Over the Top 4, Mrs. Incredible - Determined Rescuer 4, Mirabel Madrigal - Family Guardian 2, Ares - God of War 2, Della Duck - Returning Mother 1. The commit lists every id.
- Evidence: commit 9a6b7fb message.
- Source: final lockstep runs; commit 9a6b7fb.

## (g) Performance

**G01. Random-playout speed has not been measured since 9c499f0.** Open.
- The 7% figure: tail-play's merge (9c499f0) measured 3,000 random playouts at 1.339 s against 1.250 s (best of 5, 7% slower) with the branch's printed-floor scan, then added the `floor_count` guard: 1.276 s against 1.269 s (best of 8), within noise. The benchmark was a scratch one and is not in the repository.
- Since then: five engine merges add work on every step: `settle_keywords` before every game state check (36368d3) and after every lab op (a213a83), timed-aura row reuse (36368d3), the ink-drop replacement check on every drop gain (b96b0e9), singing-bonus terms in `sing_value` (a213a83). None measured on random playouts.
- Evidence: commit 9c499f0 message ("Speed").
- Source: merge 9c499f0; planning pass deferred NM-1.

**G02. Lockstep run cost.** Measured; within noise at the last merges.
- Measured: a213a83 against b96b0e9, the two binaries alone on the same 600 corpus-r1 games, alternating (load 50-80): 52.6, 50.8, 52.1, 54.3 s against 48.0, 48.9, 44.9, 61.7 s. b96b0e9 against 36368d3: 54.2 s against 52.8 s. 36368d3 raised the candidates held at once from 32 to 96; the summed per-game time went from 1,021 s (lockstep-b9707ce) to 3,853-4,409 s on its branch and 1,260 s merged, with fewer divergences left to search. The final runs took 334.7 s and 299.1 s side by side at load about 120.
- Evidence: commits a213a83, b96b0e9, 36368d3 messages; planner/runs/lockstep-a213a83/RUN-NOTES.txt.
- Source: merges.

**G03. `lab_count` allocates a Vec of seats on every count.** Open.
- Now: 1,362 allocations over 6,010 positions in the main session's encoder parity run (a reported count, not re-verified here); a slice would do.
- Evidence: engine-rs/crates/engine/src/lab_exec.rs:3737-3764 `lab_count` (`vec![owner]`, `vec![0, 1]`).
- Source: main session encoder parity run (planner/runs/checkpoint2-a213a83/scratch-preserved/planning-pass-r7/notes-from-merges.md).

**G04. Single-keyword tests still compute every keyword.** Open.
- Now: Some call sites use `flags()` where `flags_only(slot, want)` (474c836) suffices.
- Evidence: commit 474c836 (`flags_only`).
- Source: planning pass deferred ELA-32.

**G05. `sing_masks` walks every subset size.** Open.
- Now: About 2^n work when few groups qualify; cheap on real boards (RULES-CHECK B38). Python's one-singer-at-a-time choice (D06) would remove it.
- Evidence: engine-rs/crates/engine/src/game.rs:2337-2349.
- Source: docs/RULES-CHECK-2026-11-17.md B38.

**G06. Game size and cloning cost.** Open.
- Now: Game is a fixed-size struct cloned heavily by search: GRANT_N = 2 × MAX_SLOTS grants (3ed04dc), the timed-aura, float, limit, referee and payment tables. audit-condition-checks measured 8.7 KB growing to 9.9 KB with its departed ring (to be dropped at its merge, C04). Raising the capacities of D07 would grow it further.
- Evidence: branch audit-condition-checks 2d02037 message; engine-rs/crates/engine/src/lab_exec.rs:149 (`GRANT_N`).
- Source: branch messages; planning pass RB-1.

## (h) Process notes

**H01. The official Wilds Unknown release notes are not pinned in references/.** Open; pinning a downloaded file needs Alex's OK.
- Why it matters: Decision 8 rests on their Q&A (Jessie - Lively Cowgirl, Buzz Lightyear - On the Way, Babyhead - Leader of Sid's Toys: "That ability only cares about the total ink cost paid to play a card"), and The Leviathan's ¤ budget (A25) on another of their answers.
- Where they are: Only in the scratchpad: dl-wilds/wilds-unknown-notes.pdf (sha256 f125e3a010f4174ac9ce062c7f8183c1195656e3aa395ad846f8dcec5745f7da; source https://files.disneylorcana.com/Wilds-Unknown_SetReleaseNotes_EN.pdf) and its extracted text dl-wilds/notes.txt (sha256 7c945ea7bfbfac62bac112702627f3669bbbaa8986fc142b63806200710d4dc3).
- Source: task brief, decision 8; planning pass DO-2.

**H02. The Hyperia City release notes are not pinned either.** Open; they can't be fetched (no network).
- Why it matters: RULES-CHECK B34 (a) cites their Ancestral Guitar FAQ, and audit-chosen-records quotes their "Moving Characters" note. B34 (a) called that FAQ "outside the rules document", which 1.1.4 contradicts (English rulings are official); a correction note now follows that sentence: the accurate statement is that the notes are not pinned.
- Source: planning pass DO-7.

**H03. Material that exists only in the scratchpad.** Open for what is left; most of it is now copied into the project.
- Where: the main session's scratchpad, /private/tmp/claude-501/-Users-alexhevier/e142e54e-1d74-464b-9080-22002c085ba5/scratchpad/ (the paths below are relative to it). macOS clears /private/tmp at a restart, so what is not copied is lost then.
- Copied at the docs commit: byte for byte (cmp, diff -r), to planner/runs/checkpoint2-a213a83/: (1) the audit branches' Python halves, r6/patches/, to scratch-preserved/audit-branch-python-patches/: card-names.patch (cb44a399...), choose-one-modes.patch (19ade771...), chosen-records.patch (11a236ee...), condition-checks.patch (25d96a5e...), own-play-triggers.patch (46688ea5...), program-mismatches.patch (cbfee696...), ready-riders.patch (f3207548...); (2) the merged branches' Python patches, r5/patches/ (8 files), to scratch-preserved/merge-python-patches/, and every merge's Python backups, r5/python-backup/, to scratch-preserved/merge-python-backups/, the only record of each merge's Python diff, since the lab's Python is not under git; (3) the round-7 planning pass's files (r7/README.md, problems.json, pending-checks.json, open-questions.md, decided-on-recheck.md, notes-from-merges.md, tasks/*.md, and the 16 files at the top of r7/cons/, the consolidated lists whose ids, such as DC-1, ELB-28 or SP6-3, the sources cite) to scratch-preserved/planning-pass-r7/; (4) the final merge's run files to final-merge-run-files/; (5) the original audit, keyword and re-audit test files (r5/audit-tests, r6/keyword-tests, r6/reaudit-tests; audit_tests/data/originals.sha256 matches them) to scratch-preserved/audit-tests-originals/; (6) round 6's leftover lists (r6/audit-round-leftovers.json and engine-round-leftovers.json, the "r6 audit-round leftovers" of (c)) to scratch-preserved/round-6-leftovers/. The scenario check's driver, results and Python copy (r7/scenario-parity/, r7/py-scenario/) are in planner/runs/scenario-parity-9c499f0/.
- Still only in the scratchpad: the branches' worktrees (wt4/, and wt5/ for tool-scenario-parity; the branch commits themselves are in the repository); the probes behind the planning pass's items (the 16 work folders in r7/cons/, 2.6 GB, not copied); the tail-play random-playout benchmark (G01); the Wilds Unknown notes (H01, which need Alex's OK to pin).
- This list: cites for each item evidence in the project (code at a213a83, commits, branches, tests, planner/runs, references/). A scratch path appears only where an item says what is not in the project (the worktrees in (c), H01 and here). Where an item's number comes only from the planning pass's or the main session's notes and their runs are not in the project, the item says so (A29, D11, D12, E02, G03).
- Evidence: planner/runs/checkpoint2-a213a83/README.md, scratch-preserved/README.md and SHA256SUMS.
- Source: this pass; the docs commit.

**H04. test_resolution.py.orig is a patch leftover in the lab root.** Open; not touched.
- Now: /Users/alexhevier/Downloads/brain/lorcana-lab/test_resolution.py.orig (29,519 bytes, 10:35 on November 18), left by an earlier merge's patch run. unittest doesn't load it (.orig).
- Source: merge a213a83 known issues.

**H05. planner/test_table_moves.py PageInvariants is flaky.** Open; another session's file.
- Now: It plays practice games seeded from unseeded randomness (secrets.randbelow, string hashing) and now and then fails "hidden card in bot move text" when an ability shares its name with an action card in a hidden zone (Gwythaint - Savage Hunter's SWOOPING STRIKE, Absorbing Bloom's METAMORPHOSIS). It passed in the final checks' suite run. It failed once in the docs commit's first rerun (planner/runs/checkpoint2-a213a83/python-suite-docs-commit-1.log: game 16 step 82, "Resolve Gwythaint - Savage Hunter · Swooping Strike") and passed in the second (-2.log).
- Source: merges 2204038, a213a83; planning pass other owner ELB-47.

**H06. Two more items in another session's files.** Open; for that session.
- Play page: planner/play_server.py and table_moves.py map `banished_in_challenge` to "banished", so since 02df882 a combatant banished by an ability during its challenge may show two "banished" lines.
- test_f11: planner/test_play_server.py `test_f11` counted nameable cards; after audit-card-names there are 1,417 names (C01).
- Source: merge 02df882 left open; planning pass other owner ELA-35, AL-2.

**H07. Tests and a comment at a213a83 that still call decided items open, or pin a rejected result without saying so.** Open; changing the Rust tests, the game.rs comment and the lab-root Python tests is outside the docs-only commit.
- Rust: `b17_open_question_an_attacker_banished_with_its_victim_sees_its_own_kill` (lockstep_fixes.rs:4949) still says "open question" in its name, doc comment and assert message, and the comment in game.rs `game_state_check` (line 3891) still calls the order "open (RULES-CHECK B17)"; decision 7 decided it. The two Rust tests that pin a result a recorded decision rejects, `aladdin_and_genie_put_cards_on_the_bottom_and_draw_one_more` (decision 10, A06) and `mama_imelda_puts_three_discard_cards_on_the_bottom_or_leaves` (decision 4, A08), don't say so.
- Python suite: test_zone_rules.py `test_6_1_3_accepting_zero_cards_differs_from_declining_may` (decision 10, A06) and `test_6_1_5_empty_all_under_transfer_completes_but_declining_may_does_not` (decision 2, A05: a synthetic card with ANOTHER CHANCE's text) pin a rejected result and don't say so. They are lab-root files that the final merge hashed after its runs (104 of 104 still match), so a comment there waits for the engine fix that changes them.
- audit_tests: test_reaudit_00 docstrings still call decided edges "NOT pinned (the text does not decide it)" (line 205, Graveyard: decision 2) and four RR-1 cases "NOT pinned" (lines 160, 185, 313, 340: Goofy - Marley's Clumsy Spirit, Gosalyn Mallard - The Quiverwing Quack, Rama - Vigilant Father, Tigger - Hunny Barbarian), although 9a6b7fb fixed them; audit_tests/README.md lists these and the package's other out-of-date notes. The five audit tests that pin a rejected result carry a one-line comment saying so since the docs commit.
- Audit notes: Two questions the docs correction recorded as decided by the rules text are still called open in the audit's notes, which audit_tests/README.md's list of out-of-date notes predates: Boost with an empty deck (audit_tests/data/audit-notes/16.json, Kristoff - Mining the Ruins and Lady Tremaine - Sinister Socialite: A27) and the empty inkwell (audit-notes/26.json, Randall Boggs - Envious Coworker and Randall Boggs - Scary Smart: A45).
- Evidence: crates/engine/tests/lockstep_fixes.rs:4949; crates/engine/src/game.rs:3891; audit_tests/test_reaudit_00.py:160, 185, 205, 313, 340; audit_tests/README.md; audit_tests/data/audit-notes/16.json, 26.json.
- Source: task brief decisions 7 and 10; planning pass DO-1 to DO-7; checkpoint 2 review.

**H08. Tests the planning pass found missing.** Open; no engine change needed.
- List: Python twins of the RULES-CHECK B15 and B29 pins (B01, B03 here); pins of B05 (B34 (b)), B10 and B12 as current behaviour; the departure snapshot's ⛉ and ◊ and its part in the fingerprint (no test); Morgana Macawber - Reformed Spellcaster as one of her own donors (decision 3, implemented; pinned in Python only on a synthetic card given her exact JUST FOR YOU text, test_other_referents.py `test_shift_damaged_morgana_contributes_and_recipient_does_not_donate`; no Rust pin and no pin with the real card); `b14_steady_aim_triggers_on_damage_resist_reduces_to_zero` uses Namaari - Resolute Daughter, who is not in the Core pool (a Core twin: Yao - Snow Warrior).
- Source: planning pass TP-4, TP-5, ID-9, DO-4.

