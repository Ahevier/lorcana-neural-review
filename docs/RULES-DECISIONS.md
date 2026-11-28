# Rules decisions

Behaviours the official rules (`references/rules-2026-10.txt`) decide, recorded with the rules that decide each one and what each engine does. The rules are the authority; nobody's interpretation is. Official rulings count as rules (rule 1.1.4: "For the purposes of gameplay, the English cards, rules, rulings, and clarifications are the official versions."). A decision an engine does not follow yet is a known issue, named in its section. A question the rules text doesn't decide is not recorded here: docs/known-issues.json (its open_question items, with the texts and options), docs/KNOWN-ISSUES-2026-11-18.md section (b) and RULES-CHECK set each one out with the texts on each side. Section 26 is the one exception: it records the interim readings round 12 implemented for two such questions (B26 and B29), so that a later ruling can flip them; it decides nothing.

## Index (statuses on engine main 41468d8 and lab main b5b6c89, November 19, 2026)

Checkpoint 2's list of rules decisions numbers them 1 to 10. Decision 1 is section 1, and decisions 2 to 10 are sections 6 to 14. Sections 2 to 5 were recorded by the merges before that list (3d2ff53, 9a6b7fb, 8d81a3a). Sections 15 to 17 were recorded by the docs correction, the docs-only commit after the checkpoint 2 docs commit (583c5ec). The docs commit had listed those three questions as open, and decision 9 too; the rules text decides all four, so the docs correction added sections 15 to 17 and rewrote section 13. Sections 18 to 25 are the decisions of the round-10 rules fixes (November 19). Rows 8, 18 and 19 and section 26 were updated by round 12 (engine 4b58d01, lab 03b4761, November 20). Each section's status is for engine main 41468d8 and lab main b5b6c89; the statuses at a213a83 are in git history and docs/CHECKPOINT-2026-11-18.md.

| Section | Question | Decision | Status on main 41468d8 / b5b6c89 |
|---|---|---|---|
| 1 | "Once during your turn, you may [A] to [B]": [A] is a cost | 1 | Implemented in both engines (b9707ce; recorded 6fddf00) |
| 2 | A card that has left play: characteristics remembered, state not | (3d2ff53) | Implemented in both engines (3d2ff53); since 21c00af Rust keeps the facts per card (D03) |
| 3 | One "may" covers its whole sentence | (3d2ff53) | Implemented in both engines; Rust matches Sulley & Boo's cards by their discard serial since bdf0241 (D04) |
| 4 | "Ready X. If you do, [B]" when X is already ready, or can't ready | (9a6b7fb) | Implemented in both engines (9a6b7fb); an exert that did nothing (Stitch - Rock Star) since 56147e3 (A13) |
| 5 | "[A] to deal N damage": when Resist is read | (8d81a3a) | Implemented in both engines (8d81a3a) |
| 6 | "[A]. If you do, [B]" when [A] has no card to act on: Graveyard of Christmas Future | 2 | Implemented in both engines (e21a76e, cbc312f) |
| 7 | Morgana Macawber - Reformed Spellcaster is one of her own donors | 3 | Implemented in both engines (no change needed); pinned in Python on a synthetic card with her text, no Rust pin |
| 8 | "[A] or [B]": a mode that can be done in part can be chosen; one that can't be done at all can't | 4 | Implemented in both engines (3c0e433, b98c20f; b0c7dae, 20ece2b; Mamá Imelda fd7c823, 1b2c3c4; a `self_op` mode after its source left play c9839f8, 589abff, A09) |
| 9 | The amount of damage dealt is the total after damage modifiers | 5 | Implemented in both engines (2204038) |
| 10 | "Otherwise" after a declined "may" | 6 | Implemented in both engines for all ten cards (88eea50, 038222c); a declined first "you may reveal" is section 23 |
| 11 | Both combatants banished by one game state check leave play together | 7 | Implemented in both engines (02df882); ability damage credits the banish too since a290f22, 8112a92 (D13 item 1) |
| 12 | "Whenever you pay 2 ⬡ or less to play a card" counts the ink paid | 8 | Implemented in both engines; Rust's free action from a reveal since 8dbef8a (A30); a card doesn't see its own play since 544003b, 490d911 (A31) |
| 13 | "All cards in your inkwell are exerted" is true with an empty inkwell | 9 | Implemented in both engines (Rust 43d9c28) |
| 14 | Aladdin & Genie - Mischievous Pals putting 0 cards on the bottom | 10 | Implemented in both engines (e21a76e, cbc312f) |
| 15 | Boost with an empty deck can be used, and a use that puts nothing under doesn't use up its once | (docs correction) | Implemented in both engines (d9c69b0, 69c8ac3) |
| 16 | Raksha - Fearless Mother's discount on a move that is already free doesn't use up her once | (docs correction) | Implemented in both engines (86bdc3e, ce3c4e6) |
| 17 | A pick is "chosen" only when it is a choice: I'm Never Not by Your Side's characters aren't, so Tod - Knows All the Tricks doesn't ready | (docs correction) | Implemented in both engines (87ede7a, 36a0392); People Gonna Come Here's singer move chooses the singer and the location since 1008ac5, 32af5f5 (A32) |
| 18 | Two damage replacements on one event are both used up by it | (round 10, B01) | Implemented in both engines (9794994, 42beaf4); Rust's latent dropped choice (D17) since 3eb3e25 |
| 19 | The Ready step readies first, then "during your turn" effects start applying | (round 10, OQ-6, B07) | Implemented in both engines (Rust cf1609b; Python already did it, pinned in c6a59fa); the rest of Rust's Ready step in Python's order since f2105c7 (D21) |
| 20 | A Shift is not "putting a card under" | (round 10, N4) | Both engines already behave so |
| 21 | The card a character is shifted onto doesn't leave play | (round 10, B10) | Both engines already behave so |
| 22 | Two John Smith - Undaunted Protector and an "up to N" choice: one copy is enough | (round 10, B12) | Both engines already behave so |
| 23 | A declined "you may reveal the top card" leaves the later sentences to resolve | (round 10, B11) | Implemented in both engines (24bf7c6, 6e038f1) |
| 24 | A 20-lore win from the Set step's location lore comes at the first game state check after it | (round 10, D13 item 2) | Implemented in both engines (5fb8ce4, 6e9fb39) |
| 25 | A two-base Duo or Combo Shift onto bases at different positions enters at either base's position, its player's choice, without a move | (round 10, A34; Takara Tomy's official Japanese Q&A) | Implemented in both engines (Rust 53a11b4; Python already did it) |
| 26 | Interim readings, not decisions: "them" (B26) and "this character" (B29) after a card is shifted onto that card while the ability waits are the stack | (round 12; open questions B26 and B29) | Implemented in both engines as interim reading (a) (Rust 3eb3e25, c700382, f33b49c, a9c5741, 4b58d01; Python 521c27d, 40091af, 03b4761); B29 behind one switch per engine |
| 27 | A loop of free moves stops after one pass: a free move isn't offered again from a position it was already made from that turn | (2026-11-21, A54) | Implemented in both engines (unit loop_6110) |

## 1. "Once during your turn, you may [A] to [B]" abilities: [A] is a cost, so it must be payable

### The cards

| Card | Ability |
|---|---|
| Angel - Experiment 624 | GOOD AIM: "Once during your turn, you may choose and discard a card to deal 2 damage to chosen character." |
| Goliath - Transformed Warrior | WHEN NIGHT FALLS: "Once during your turn, you may choose and discard a card. If you do, move up to 2 damage from this character to chosen opposing character." |
| Rapunzel - Escaping the Tower | THE CALL OF ADVENTURE: "Once during your turn, you may discard a card to give this character +1 ◊ and Evasive until the start of your next turn." |
| Carl's House - Flying High | MOVING DAY: "Once during your turn, you may move chosen character from here to another location for free. If you do, gain 1 lore." |

HeiHei - At the Crosswalk ("Once during your turn, if this character is at a location, you may move him to another location for free. If you do, gain 1 lore.") works the same way. Its move is the cost, and its "if" condition must hold too (6.1.16.2).

The same holds for the abilities of this shape whose [A] is an ink payment:
- Kronk - Meat Hut Cook: "you may pay 1 ⬡ to draw a card, then choose and discard a card".
- Magical Hunny Staff: "you may pay 1 ⬡ to give chosen character of yours the Hunny classification".
- Boost, which has its own keyword rule (8.4.1) and an ink payment.

### The rules

1. **Rule 1.6.1 lists the kinds of abilities.** They are triggered (1.6.1.1), activated (1.6.1.2), static (1.6.1.3), replacement effects (1.6.1.4) and keywords (1.6.1.5).
   - These abilities have no trigger condition: they don't start with "When", "Whenever", "At the start of", and so on (6.2.2).
   - They are not continuously active, so they are not static.
   - They replace nothing.
   - They are not keywords.
   - So they are **activated abilities**. That agrees with 6.3.1: "Activated abilities are abilities listed on a card in play that a player can choose to use during their Main Phase." Its next sentence, "They're **normally** written as [Cost] — [Effect]", describes the usual layout and does not define what an activated ability is.
2. **Rule 1.6.1.2:** "Activated abilities have a cost and an effect that occurs if that cost is paid." Rule 4.4.1 says the same: a player "can use [it] to pay a cost to generate an effect".
   - In "[A] to [B]" or "[A]. If you do, [B]", [A] is what is paid and [B] is the effect that occurs if it is paid.
3. **Rule 1.5.2:** "Some abilities have a cost. This cost must be paid in order to use the ability (see 4.4)." Rule 4.4.3.4: "Costs can be paid in any order but must be paid in full." Rule 1.5.3: "A cost must be paid in full."

**Result:** such an ability can be used only when its cost [A] can be paid in full: there is a card to discard, a character to move, or enough ink. That is exactly what both engines do.

The tests that pin it:
- Rust: `four_abilities_need_their_cost_payable_to_be_used` and `b1_a_costless_once_ability_is_used_by_doing_its_first_step` in `crates/engine/tests/lockstep_fixes.rs`, and the HeiHei test next to them; `rapunzel_needs_a_card_to_use_and_then_is_spent` in `activations.rs`; and the catalog-wide ink-payment test.
- Python: `test_four_abilities_need_their_cost_payable_to_be_used` and its neighbours in `test_resolution.py`.

### Once per turn, after the cost is paid

Rule 6.1.13.2: a "once" ability "checks to see if it has fully resolved previously. If it has, it resolves with no effect."
- Rule 6.1.1: an ability with an effect "that didn't happen or resolved with no effect … isn't fully resolved".
- So if [A] is paid but [B] does not fully happen, for example Goliath moving 0 damage, the ability has not used up its once. It can be used again that turn, by paying its cost again. Both engines do this (fix B1).

### What does not apply, and why

- **Rule 6.1.5 (sequential effects)** governs effects as they resolve. Its examples are an action ("Banish chosen item of yours to deal 5 damage …") and a triggered ability ("Whenever this character quests, you may shuffle this card into your deck to draw 3 cards"). It is not about whether an activated ability can be used. Using it to argue that a discard or a move "is part of the effect, not a cost" mixes up the two. An earlier note in this project did exactly that, and it was wrong.
- **Rule 8.4.1 (Boost)** is the Boost keyword's own rule. Its [A] is an ink payment, a cost in any case (6.1.5), so it leads to the same result.
- **Rule 6.1.10 (loops)** is never reached: an ability whose cost cannot be paid cannot be used, so there is nothing to repeat.

## 2. A card that has left play: its characteristics are remembered, its state is not

### The cards

| Card | Ability | What it reads once the card has left play |
|---|---|---|
| Goofy - Ghost of Jacob Marley | GRAVE OUTCOME: "When this character is banished, each opponent chooses and discards a card for each card that was under him." | the cards that **were** under him |
| Merlin - Completing His Research | LEGACY OF LEARNING: "When this character is banished in a challenge, if he had a card under him, draw 2 cards." | whether he **had** a card under him |
| Donald Duck - Fred Honeywell | WELL WISHES: "… whenever one of your other characters is banished, you may draw a card for each card that was under them." | the cards that **were** under the banished character |
| Sulley & Boo - Scare Buddies, Mickey Mouse - Bob Cratchit | "the cards that were under them / him" | the same pile |
| The Frozen Vine - Monstrous Plant | PERSISTENT PROBLEM: "When this location is banished, if there was an exerted character here, …" | whether an exerted character **was** at it |
| Wreck-It Ralph - Raging Wrecker | WHO'S COMIN' WITH ME?: "… the ¤ he had in play" | his ¤, a characteristic |
| John Smith - Snow Tracker | FOLLOW THE TRACKS: "At the end of your turn, if this character is exerted and none of your characters challenged this turn, gain 1 lore." | nothing: present tense |

The other present-tense state reads work like John Smith's: Mickey Mouse - Best in Town, Meeko - Skittish Scrounger, Minnie Mouse - Urban Visionary, Scar - Finally King, Ursula - Deal Maker and Hamish, Hubert & Harris ("if this character is exerted"); Ariel - Ethereal Voice, Beast - Aggressive Lord, Gaston - Frightful Bully, Jasmine - Soothing Princess, Kristoff - Mining the Ruins, Rapunzel - Ethereal Protector and Robin Hood - Ephemeral Archer ("if there's a card under …"); Bambi - Ethereal Fawn, Dash Parr & Violet Parr and Pete - Ghost of Christmas Future ("the number of cards under him"); Luisa Madrigal - Confident Climber ("if this character has 3 or more damage").

### The rules

1. **Rule 6.7.7 keeps characteristics, and lists them**: ink cost, inkwell symbol, move cost, name, version, ¤, ⛉, ink type, classification, rules text and ◊. An effect that needs one of them after the card left play uses its last known value. Exerted, damaged, undamaged, at a location and the cards under it are not on that list. They are states (5.1.1.1-5.1.1.7).
2. **Rule 6.2.4: an "if" is checked only as the effect resolves.**
3. **By then the card is no character and has no state in play.**
   - 5.3.1: a character card is a character only in the Play zone. So "this character is exerted" cannot be true of a card in the inkwell, even one put there exerted.
   - 1.9.6: its damage counters cease to exist when it leaves play.
   - 5.1.1.7: the cards that were under it are no longer in a stack.
   - 7.1.6: it becomes a new card.
4. **Rule 1.2.1: card text supersedes the rules.** Goofy's, Merlin's, Donald's, The Frozen Vine's, Sulley & Boo's and Mickey's texts are in the past tense: they ask for the card's state as it was in play. Each is triggered by the card it describes leaving play (Donald's by the banished character, the others by their own card), which is the only time the question can arise.

So: a present-tense state read is false (or 0) once the card has left play; a past-tense read on the ability its own leaving triggered uses the state it had; and a characteristic is its last known value (6.7.7) for any ability.

### In the engines

- Python (`engine.py` `condition_holds`, `expressions.py` `quantity`) and Rust (`lab_exec.rs` `lab_pred`, `lab_qty`) read the departure snapshot for the source's state only when the event that triggered the ability was its own card leaving play (`departed_state`; Python compares `event_instance` with `source_instance`, Rust `BagItem::own_exit`). The compiled programs don't carry tense; on the Core cards every source state read in such an ability is past tense and every other one is present tense.
- Donald's read is of the event's card, not the source: both engines keep how many cards were under it with the trigger (`event_under_count`; Rust `BagItem::ev_under`).
- Both engines used to read the snapshot for every source read: John Smith, put into the inkwell by Ursula - Deal Maker before his ability resolved, gained 1 lore.
- A characteristic (`source_stat`) and how the card was played (Shift, ink drops) still fall back to the snapshot for any ability.
- Last-known information belongs to the card, not its place: Rust keeps the source's `Perm::seq` with the queued ability (Python's `source_instance`), so a card played into the place the source left is not read as the source. Since engine 21c00af (unit departed_snapshot_per_card, D03) Rust keeps each departed card's facts per card (Trail::older), so they outlive a later card through the same place while the ability waits; since 20702fc (A42) Support from a supporter that left play adds its last-known ¤.
- Cards that leave play together are remembered before any of them leaves (rule 7.4.3; Python `remove_batch`, Rust `banish_together`): The Frozen Vine banished in the same game state check as the exerted character at it still had that character there. Test: `r5_the_frozen_vine_banished_with_the_exerted_character_there_remembers_her`.

## 3. One "may" covers its whole sentence

Sulley & Boo - Scare Buddies, THE POWER OF FRIENDSHIP: "When this character is banished, if any of the cards that were under them are character cards, you may play those characters from your discard for free."

Rule 6.1.4: the player chooses whether the effect happens, and if not, no part of the "you may" sentence is performed. Rule 6.1.4.2 gives a separate choice only for each instance of "may". This sentence has one, so the choice is to play all of those characters or none. Both engines do this (Python `play_all`).

Rule 6.1.11.1: a card referred to as "that" card is that exact card, never another with the same name. Rust knows the exact card in a discard by its serial (`pr_exact_ok`), but its departure snapshot keeps the pile by card, not by serial, so it matches "those characters" by card: a copy with the same name could stand in for one that has left the discard. That is a known limitation of Rust, not a rules question.

## 4. "Ready X. If you do, [B]" when X is already ready, or can't ready

### The cards

| Card | Ability |
|---|---|
| Goofy - Marley's Clumsy Spirit | PREPARE YOURSELF: "When you play this character, you may ready chosen character. If you do, they can't quest for the rest of this turn." |
| Gosalyn Mallard - The Quiverwing Quack | HEROIC INTERVENTION: "… you may ready chosen character with cost 2 or less. If you do, they can't quest or challenge for the rest of this turn." |
| Abby Park - Over the Top | ROCK THE MIC: "Once during your turn, whenever you play a song, you may ready this character. If you do, she can't quest or challenge for the rest of this turn." |

Programs with `restriction_conditional` have this shape (Mirabel Madrigal - Family Guardian and others too).

### The rules

1. **Rule 5.1.1.1:** "Ready – When a card is readied, it's turned upright and is known as a ready card." A card that is already upright can't be turned upright, so choosing a ready character readies nothing. A character that "can't ready" (STONE BY DAY) isn't readied either.
2. **Rule 6.1.5.1:** in "[A]. If you do, [B]", "[A] is required as a part of the resolving effect … If [A] can't be completely performed, the effect can't continue in sequence."
3. **Rule 6.1.1** (fix B1) already counts such a ready as an effect that "didn't happen", so a once-per-turn ability is not used up by it.

**Result:** [B] (the restriction) applies only when the character was exerted and is now ready. Readying a ready character, or one that can't ready, restricts nothing. Where the restriction is its own sentence ("They can't quest for the rest of this turn" on I2I), it applies either way (6.1.2).

The tests that pin it:
- Rust: `if_you_do_needs_the_ready_to_happen`, `abby_park_is_restricted_only_when_she_is_readied`, `a_blocked_ready_leaves_no_restriction` and `i2i_does_not_ready_a_singer_that_cant_ready` in `crates/engine/tests/lockstep_fixes.rs`.
- Python: `test_if_you_do_restriction_needs_the_ready_to_happen` in `test_resolution.py`.

## 5. "[A] to deal N damage": when Resist is read

### The cards

| Card | Ability | Kind |
|---|---|---|
| Angel - Experiment 624 | GOOD AIM: "Once during your turn, you may choose and discard a card to deal 2 damage to chosen character." | activated (§1) |
| David Xanatos - Steel Clan Leader | MINOR INCONVENIENCE: "When you play this character, you may choose and discard a card to deal 2 damage to chosen character." | triggered |
| Sprout - Experiment 509 | BOTANICAL EVIL: "When you play this character, you may choose and discard an Alien character card or a location card from your hand. If you do, deal 2 damage to chosen character." | triggered |

The discard can change a character's Resist: Angel's UNTOUCHABLE and Megavolt - Electrical Menace's FORCE FIELD both read "While you have no cards in your hand, this character gains Resist +2."

### The rules

1. **Resist is applied when the damage is calculated.** Rule 1.9.4: to determine the total amount of damage, first the base damage (1.9.4.1), then "any damage modifiers are applied" (1.9.4.2), then the result is the total (1.9.4.3). Its Example B applies Resist +3 in that step. Rule 8.8.1: "Resist is a damage reduction."
2. **An activated ability's [A] is paid before its effect resolves.** [A] is the cost (§1, 1.6.1.2). Rule 4.4.3.4: the player pays the total cost. Rule 4.4.4: "Once the total cost is paid, the ability is activated. The active player resolves the effect immediately." The effect, "deal 2 damage to chosen character", is then resolved by 6.7.2, and its damage is calculated (6.7.2.2) after the discard.
3. **A triggered ability's [A] is part of its effect.** Rule 6.1.5: [A] is a cost only "If [A] instructs a player to pay ⬡". Rule 6.1.5.1: "[A] is required as a part of the resolving effect." The effect resolves by 6.7.2:
   - 6.7.2.2: "Second, if the resolving effect deals damage to a character or location, first make any choices required for the damage, then calculate the total amount of damage dealt in the effect's text (see 1.9.4). Then, proceed to the next step."
   - 6.7.2.3: "Third, the player performs the instructions of the resolving effect's text … in full and in the order written. … If the instructions include damage that was calculated in the previous step, all damage is dealt simultaneously."
   - So the damage, Resist included, is calculated before the discard is performed, and that damage is dealt.

**Result:**
- Angel aimed at herself with her last card takes 0: the cost is paid, her hand is empty, and Resist +2 applies when the damage is calculated.
- David Xanatos played with one other card in hand and aimed at your own Megavolt deals 2: Megavolt had no Resist when the damage was calculated. Sprout discarding your last Alien or location card at Megavolt or Angel deals 2 the same way.

"Can't be dealt damage" (Chief Bogo - Calling the Shots: "During your turn, this character can't be dealt damage") is checked as the damage is dealt in both engines, and a triggered effect also deals none to a target that couldn't be dealt damage when it was calculated (Python's prepared damage row). No Core card's "can't be dealt damage" depends on the hand, so a discard can't change it, and the two moments give the same result for every Core card.

The tests that pin it:
- Rust: `discard_for_damage_reads_resist_as_its_ability_kind_requires` in `crates/engine/tests/lockstep_fixes.rs`.
- Python: `DiscardForDamageResistChecks` in `test_resolution.py` (`test_resist_is_read_after_the_discard`, `test_a_triggered_discard_does_not_change_the_calculated_damage`), and in `test_advanced_rules.py` `test_6_7_2_damage_is_calculated_before_discard_changes_resist` (a triggered ability: 2 damage; it used to pin 2 damage for the activated one) and `test_4_4_activated_discard_cost_is_paid_before_damage_is_calculated` (0 damage).

## 6. "[A]. If you do, [B]" when [A] has no card to act on: Graveyard of Christmas Future (checkpoint 2, decision 2)

**The question.** At the start of its player's turn, no card is under Graveyard of Christmas Future. If the player accepts ANOTHER CHANCE, is the location banished?

### The card

| Card | Ability |
|---|---|
| Graveyard of Christmas Future - Lonely Resting Place | ANOTHER CHANCE: "At the start of your turn, you may put all cards from under this location into your hand. If you do, banish this location." |

Cards get under it through its other ability, NEW ARRIVAL: "Whenever you move a character here, put the top card of your deck under this location facedown." Until a character moves there, nothing is under it.

### The rules

1. **Definitions.** Glossary, "sequential effect": "An effect that requires a player to make a decision or pay a cost in order to resolve it." Rule 6.1.5 names "[A]. If you do, [B]." as one way such effects are written.
2. **Rule 6.1.1:** "An ability is considered to be fully resolved if all of its effects have fully resolved. If an ability has an effect that has yet to fully resolve, such as one that didn't happen or resolved with no effect, that ability isn't fully resolved."
3. **Rule 6.1.5.1:** in "[A]. If you do, [B]," "[A] is required as a part of the resolving effect." "If [A] can't be completely performed, the effect can't continue in sequence." Its Example B: "If they do, they draw 3 cards as listed in [B]. If the player chooses not to do [A] or is unable to do part of [A] for any reason, they don't draw 3 cards as listed in [B]."
4. **Glossary, "discard" (verb):** "If a player is instructed by the text of an ability or effect to discard their hand, the player can choose to discard a hand that has 0 cards in it." The rules make this exception for discarding a hand, in a sentence of its own (Hercules - Young Rescuer: "you may discard your hand. If you do, return a card from your discard to your hand."). They make none for any other instruction.

**Decision:** with no card under the location, putting "all cards from under this location" into the hand moves no card. That effect "resolved with no effect", so [A] didn't happen (6.1.1), "If you do" is not met (6.1.5.1), and the location is not banished. Accepting and declining end the same way.

The reading against it is that an "all" over no cards is completely performed, so [B] follows. Both engines did this until e21a76e and cbc312f. The rules give that result only to "discard your hand", and only by the glossary's explicit sentence.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit empty_a_not_done (engine e21a76e, lab cbc312f; known issue A05, fixed). Accepting with nothing under the location takes no card, so "If you do" is false and the location stays.
  - Python: zone_rules.py `zone_take_under` reports success only when a card was taken, and banishes the source only then.
  - Rust: lab_exec.rs `lab_take_under` banishes the host only when `frame.success` is set.
- Tests: Rust `graveyard_of_christmas_future_with_nothing_under_it_is_not_banished` and `hercules_with_an_empty_hand_still_returns_a_card` (the glossary's exception) in crates/engine/tests/fix_empty_a_not_done.rs; Python rules_tests/test_empty_a_not_done.py, test_zone_rules.py `test_6_1_5_1_empty_all_under_transfer_does_not_banish` (renamed from the test that pinned the rejected reading), and audit_tests test_reaudit_00 `GraveyardOfChristmasFuture`, which now pins the zero-cards-under case.
- Aladdin & Genie - Mischievous Pals putting 0 cards is the same reading (section 14).
- Not changed, no reader: Scrooge McDuck - Reformed Ebenezer with no other characters leaves an internal success flag of 1 in both engines (Rust `lab_put_under_each`, Python `zone_put_under`); no Core program reads it there.

## 7. "Each other character" after a chosen recipient: Morgana Macawber - Reformed Spellcaster is one of her own donors (decision 3)

**The question.** JUST FOR YOU moves 1 damage "from each other character" to the opposing character chosen. When Morgana has damage, does she give 1 too?

### The card

| Card | Ability |
|---|---|
| Morgana Macawber - Reformed Spellcaster | JUST FOR YOU: "When you play this character, you may choose an opposing character and move 1 damage from each other character to them." |

She can have damage when the ability resolves: damage she inherits through her Shift 4 ⬡, or damage from another trigger resolved first. references/RULES_OPEN_QUESTIONS.md section 3 gives a legal position with The Robot Queen.

### The rules

1. **Rule 6.1.6:** "If an ability or effect refers to 'another' or 'other,' it refers to any card that effect or ability doesn't originate from or one that wasn't already selected by the ability." Its example (Mulan - Imperial Soldier: "your other characters get +1 ◊ this turn") selects no card before "other", and leaves out the source.
2. **Rule 6.1.2:** "To correctly resolve an ability's effects, the entire context and structure of the ability should be considered."
3. **Rule 1.9.2.4:** "Damage moved from a character or location can't be moved back onto that character or location by the same effect."

**Decision:** the sentence first selects "an opposing character" and then moves damage "from each other character to them". Read in its structure (6.1.2), "other" refers to the card the ability already selected, the second case of 6.1.6: every character other than the recipient. Morgana is one of them, so a damaged Morgana gives 1 damage as well, and the recipient gives none (1.9.2.4 also forbids moving a counter back onto its donor). Reading "other" as leaving out the source too would add an exclusion the sentence doesn't make. This is the derivation of references/RULES_OPEN_QUESTIONS.md section 3 (November 14), which also cites the French card text. It is a reading of the rules in context, not a card-specific official ruling.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines; no change was needed.**
  - Python: damage_rules.py (`damage_move_each` in `resume_damage`). Pinned by test_other_referents.py `test_shift_damaged_morgana_contributes_and_recipient_does_not_donate` and the Morgana tests next to it. That test gives a synthetic card her exact JUST FOR YOU text and shifts it onto a base with 3 damage: she gives 1 (the damage 3, 2, 4, 1 becomes 2, 1, 7, 0). No test uses the real card.
  - Rust: lab_exec.rs `lab_move_donors` takes every damaged character but the recipient (since the base 39c735c). Its test, `morgana_moves_one_damage_from_each_other_character` in lockstep_fixes.rs, plays an undamaged Morgana, so no Rust test pins her as a donor: a test gap (known issue H08), not an engine fault.
- audit_tests/test_reaudit_00's module docstring and `MorganaReformedSpellcaster` now cite this decision (docs pass, November 19).

## 8. "[A] or [B]": a mode that can be done in part can be chosen (decision 4)

**The question.** Rule 6.1.5.2: "If [A] can't be chosen, then [B] has to be chosen, and vice versa." Can a mode that can be done only in part be chosen? The case that changes a game: Mamá Imelda - No-Nonsense Ancestor played with 1 or 2 cards in her player's discard.

### The cards

| Card | Ability | A mode that can be done only in part |
|---|---|---|
| Mamá Imelda - No-Nonsense Ancestor | LET ME THROUGH: "When you play this character, put 3 cards from your discard on the bottom of your deck in any order or banish her." | [A], with 1 or 2 cards in the discard |
| Trust In Me | "Choose one: • Each opposing character gets -1 ◊ until the start of your next turn. • Each opponent chooses and discards 2 cards." | the discard, with the opponent holding 1 card |
| Baloo - Carefree Bear | ROLL WITH IT: "When you play this character, choose one: • Each player draws a card. • Each player chooses and discards a card." | the discard, with one hand empty |
| This Is Business | "Chosen opponent chooses one: • They reveal their hand and discard a card of your choice. They get 2 ink drops. … • You draw a card and get 2 ink drops." | the first mode, with their hand empty |
| Education or Elimination | "Choose one: • Draw a card. Chosen character of yours gets +1 ◊ and gains Evasive until the start of your next turn. … • Banish chosen damaged character." | the first mode, with no character of yours |
| Rivera Family Photo | HONOR THE PAST: "⟳, 1 ⬡ — Choose one: • Put the top 2 cards of your deck into your discard. • If you have 10 or more cards in your discard, gain 1 lore." | the first mode, with 1 card in the deck |

### The rules

1. **Definitions.** Glossary, "sequential effect": "An effect that requires a player to make a decision or pay a cost in order to resolve it." Rule 6.1.5 lists "[A] or [B]" among the ways such effects are written, and adds: "Note that both [A] and [B] can have multiple parts."
2. **Rule 6.1.5.2:** "If the effect is '[A] or [B],' the player is required to choose [A] or [B] as part of the resolving effect. If [A] can't be chosen, then [B] has to be chosen, and vice versa." Its example, Megara - Captivating Cynic ("choose and discard a card or banish this character"): "If the player doesn't or can't choose and discard a card, they must banish Megara."
3. **Rule 1.2.3:** "If an effect tells a player to do something, the player does as much as possible even if some part of that effect can't be done. This is known as doing as much as you can." Its example, Reflection ("Look at the top 3 cards of your deck. Put them back on the top of your deck in any order."): "If the player who plays this action has only 2 cards in their deck, they look at the top 2 cards and resolve the effect normally, doing as much as they can."
4. **Rule 6.1.2:** "Once a card's abilities and effects begin to resolve, all effects resolve as much as possible, even if part of the effect or effects can't resolve for any reason."
5. **In contrast, rule 6.1.5.1**, for "[A] to [B]" and "[A]. If you do, [B]": "If [A] can't be completely performed, the effect can't continue in sequence." Rule 6.1.5.2 has no "completely".

**Decision:** a mode can't be chosen only when it can't be done at all. A mode that can be done in part can be chosen, and it is done as far as possible (1.2.3, 6.1.2). Mamá Imelda with 1 or 2 cards in the discard may choose [A]: those cards go on the bottom of the deck in the order her player chooses, and she stays in play. [B] banishes her. With no card in the discard, [A] can't be done at all, so [B] has to be chosen (6.1.5.2).

The texts on the other side were set out on the audit-choose-one-modes branch (its decided parts are ported by unit port-A09, engine 3c0e433): 6.1.5's "multiple parts" with 6.1.5.1 Example B's "unable to do part of [A]", the Megara example's "doesn't or can't", and rule 6.7.3, under which a choice "is legal if it meets all defined requirements without violating any limiters". They don't decide against it. 6.1.5.1 and its examples are written for "[A] to [B]" and "[A]. If you do, [B]", not for "[A] or [B]". Megara's [A] can't be done at all. And a count the effect can't fully meet is met as far as it can be, as 1.2.3's Reflection example does with "the top 3 cards".

### Status on main 41468d8 (lab b5b6c89)

- **Mamá Imelda: implemented in both engines** by unit mama_imelda_part_done (engine fd7c823, lab 1b2c3c4; A08 fixed). With 1 or 2 cards in the discard [A] puts them on the bottom in the order her player chooses and she stays (1.2.3). With an empty discard [A] can't be done at all, so only [B] is offered (6.1.5.2), and with her gone before it resolves only [A]. `fallback_banish_source` stays in the compiled program, read by neither engine.
- **The "Choose one" programs: implemented in both engines.** Unit port-A09 (engine 3c0e433, lab b98c20f) closes a mode whose required choice has no legal option (Ward included), and lets the chosen opponent choose the mode (A10). Unit choose_one_modes_residue (engine b0c7dae, lab 20ece2b) closes the other modes that can't be done at all: a false "if" (Firefly Swarm, Rivera Family Photo: 6.1.16.2, 6.7.2.1), an "each"/"all", draw or mill over nothing (Trust In Me, Baloo - Carefree Bear, Rivera Family Photo's mill with an empty deck: 6.1.1 and section 6) and a "may" with no card to act on (Buzz Lightyear - Providing Cover, Woody - Helping a Friend: 1.7.7). A mode that can be done in part stays open (Rivera Family Photo's mill with 1 card in the deck), and with no mode open the effect resolves with no effect (1.7.7).
- **The residual, fixed in round 12** (unit a09_mode_source_left, engine c9839f8, lab 589abff; known issue A09): a `self_op` mode ("this character gains Rush this turn") can't be chosen once its card has left play, its place empty or refilled, because it can't be done at all (7.1.6, 6.1.1, 6.1.11.1). With Tramp - Quick on His Feet gone (The Robot Queen's MAJOR MALFUNCTION, resolved first, can banish him), GIVE CHASE offers only its exert mode, and resolves with no effect if nothing can be exerted (1.7.7). Camilo Madrigal - Prankster's MANY FORMS and Mrs. Incredible - Super Stretchy's FLEXIBLE THINKING offer no mode once accepted with their card gone; whether their "may" is still offered is open question B28. Rust `lab_part_open` and Python `_mode_part_choosable` use the instruction's own check (`live_src`; Python's lookup, through `own_card` since lab 03b4761). Tests: Rust crates/engine/tests/fix_a09_mode_source_left.rs; Python rules_tests/test_a09_mode_source_left.py. A card shifted onto the source while the "choose one" waits leaves the modes open, on the stack (interim reading (a) of open question B29, section 26).
- Tests: Rust crates/engine/tests/fix_port_a09.rs (`choose_one_a_partly_performable_mode_can_be_chosen`, `choose_one_little_john_a_mode_with_no_legal_choice_cannot_be_chosen` and the others), fix_choose_one_modes_residue.rs (one test per card) and fix_mama_imelda_part_done.rs; Python rules_tests/test_port_a09.py (`test_a_partly_performable_mode_can_be_chosen`), test_choose_one_modes_residue.py and test_mama_imelda_part_done.py. The rejected-result pins changed with the fixes: lockstep_fixes.rs `mama_imelda_puts_three_discard_cards_on_the_bottom_or_leaves` and audit_tests test_audit_18 now follow this decision.

## 9. The amount of damage dealt is the total after damage modifiers (decision 5)

**The question.** Mulan - Elite Archer's TRIPLE SHOT deals "the same amount of damage" she dealt in the challenge. When the character she challenged has Resist, is that amount her ¤ (the base damage) or the total after Resist?

### The card

| Card | Ability |
|---|---|
| Mulan - Elite Archer | TRIPLE SHOT: "During your turn, whenever this character deals damage to another character in a challenge, deal the same amount of damage to up to 2 other chosen characters." |

No other Core card reads the amount a character or effect dealt (RULES-CHECK B14).

### The rules

1. **Definitions.** Rule 1.9.2.1: "Deal – Placing a number of damage counters on a character or location during a challenge (see 4.6) or as a result of an effect that deals damage."
2. **Rule 1.9.4:** "Damage being dealt occurs because of a challenge or a resolving effect. To determine the total amount of damage that occurs, follow the steps listed here in order." 1.9.4.1: "If the damage is from a challenge, the base damage is defined as the character's ¤ in the challenge." 1.9.4.2: "Second, any damage modifiers are applied in any order to the base damage number." 1.9.4.3: "Third, the resulting number is the total amount of damage." Its Example B (Smash into Namaari - Resolute Daughter, Resist +3): "Resist +3 reduces the amount of damage dealt to Namaari by 3, so the damage is modified to 0. Finally, the total number of damage is 0, and no damage counters are placed on Namaari."
3. **Rule 4.6.6.1:** "First, calculate the total amount of damage dealt to each character in the challenge (see 1.9.4.1/1.9.4.2)." 4.6.6.2: "Place a number of damage counters equal to the damage dealt on each character in the challenge (see 1.9.4.3)."
4. **Rule 8.8.1:** Resist "modifies the amount of damage dealt to the card with the keyword", and Resist +N means "Damage that would be dealt to this character or location is reduced by N."
5. **Rule 1.9.5:** "If a character or effect would deal damage and that damage is reduced to 0 when modifiers are applied, the character or effect is still considered to 'deal' damage. If a character or location is dealt damage and that damage is reduced to 0 when modifiers are applied, the character or location 'takes' no damage."

**Decision:** the amount a character or effect deals is the total after damage modifiers. The rules call that total "the total amount of damage dealt" (4.6.6.1) and place counters "equal to the damage dealt" (4.6.6.2), and Resist modifies "the amount of damage dealt" (8.8.1, 1.9.4.3 Example B). Rule 1.9.5 settles a separate point: a total of 0 still counts as dealt, so TRIPLE SHOT triggers. Its extra targets take that total: against a Resist +1 character Mulan's "same amount" is 1 less than her ¤, and when Resist reduces it to 0 it is 0.

The text on the other side is 1.9.5's example: "Smash deals 3 damage, but Namaari takes 0 damage because of Resist +3." It restates Smash's text ("Deal 3 damage") to show why Merida - Formidable Archer's ability triggers; 1.9.4.3 Example B, with the same cards, gives the total as 0. An earlier note in this project (references/RULES_OPEN_QUESTIONS.md section 1, November 14) kept the amount before Resist; a dated correction note now follows that sentence.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines since 2204038** (a rules correction in Python there); unchanged this round.
  - Python: engine.py `_challenge_damage` hands on the total after modifiers.
  - Rust: game.rs `challenge_damage` announces each row through `note_challenge_dealt` with the amount after Resist.
- Tests: Rust `b14_mulan_deals_the_amount_she_dealt_after_resist`, `b14_damage_reduced_to_zero_is_still_dealt_in_a_challenge` and `b14_steady_aim_triggers_on_damage_resist_reduces_to_zero` in lockstep_fixes.rs; Python test_batch_rules.py `test_mulan_deals_the_amount_she_dealt_after_resist`, test_other_referents.py `test_mulan_uses_damage_dealt_even_when_original_victim_takes_zero` (despite its name, it asserts the amount 0 into Resist +3), and audit_tests test_keywords_3 `test_1_9_5_damage_reduced_to_zero_is_still_dealt` (its expectation changed at checkpoint 2).
- Out-of-date notes: the docstrings of audit_tests/test_audit_22 and test_reaudit_00, and audit_tests/data/keyword-notes/3.json, still describe the amount before Resist (audit_tests/README.md).

## 10. "Otherwise" after a declined "may" (decision 6)

**The question.** In "If it's [a kind of card], you may [play it, or put it into your hand]. Otherwise, [put it on the bottom]", does a player who declines the "may" take the "Otherwise" branch? Or does "Otherwise" follow only the card's kind, so that a declined card stays where it is?

### The cards

| Card | Ability | At a213a83 (every card follows the decision since 88eea50) |
|---|---|---|
| Prophetic Vision | "Shuffle your deck, then reveal the top card. If it's an action card, you may play it for free. Otherwise, put it on the bottom of your deck, then each opponent loses 1 lore and you gain 1 lore." | follows the decision |
| Let's Get Dangerous | "Each player shuffles their deck and then reveals the top card. Each player who reveals a character card may play that character for free. Otherwise, put the revealed cards on the bottom of their player's deck." | follows it |
| Fairy Godmother - Magical Benefactor | STUNNING TRANSFORMATION: "… If that card is a character or item card, they may play it for free. Otherwise, they put it on the bottom of their deck." | follows it |
| Abby Park - Intense Fan | DREAM COME TRUE: "When you play this character, reveal the top card of your deck. If it's a character card with Singer or a song card, you may put it into your hand. Otherwise, put it on the bottom of your deck." | keeps a declined card on top |
| Belle - Reflective Writer | CITY ADVENTURES: "… If it's an item card named Belle's City Guide or an action card, you may put it into your hand. Otherwise, put it on the bottom of your deck." | keeps it on top |
| John Smith's Compass | YOUR PATH: "At the end of your turn, if none of your characters challenged this turn, reveal the top card of your deck. If it's a character card with cost 3 or less or named Pocahontas, you may put it into your hand. Otherwise, put it on the bottom of your deck." | keeps it on top |
| Mike Wazowski - Heroic Climber | FIND A FRIEND: "When you play this character and whenever he quests, each player reveals the top card of their deck. If it's a character card, they may put it into their hand. Otherwise, put it on the bottom of their deck." | keeps it on top |
| Monterey Jack - Watchful Ranger | BIRD'S-EYE VIEW: "When you play this character, you may reveal the top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put it on the bottom of your deck." | keeps it on top |
| Simba - King in the Making | TIMELY ALLIANCE: "Whenever you put a card under this character, you may reveal the top card of your deck. If it's a character card, you may play that character for free and they enter play exerted. Otherwise, put it on the bottom of your deck." | keeps it on top |
| Charles Muntz - Obsessive Explorer | FIND THAT BIRD!: "Whenever this character quests, look at the top card of your deck. If it's a character card named Kevin, you may reveal it and put it into your hand to gain 3 lore. Otherwise, put it on either the top or the bottom of your deck." | a declined Kevin stays on top, with no choice of the bottom |

### The rules

1. **Rule 1.1.4:** "For the purposes of gameplay, the English cards, rules, rulings, and clarifications are the official versions."
2. **The official ruling.** The Attack of the Vine! set release notes, pinned as references/attack-of-the-vine-set-notes.txt (lines 1285-1290; source https://files.disneylorcana.com/Attack-of-the-Vine-Set-Release-Notes_EN.pdf), answer for Prophetic Vision. Q: "If I play an action as part of resolving Prophetic Vision, will my opponent lose 1 lore while I gain 1 lore?" A: "No. The lore gain and loss only occur if you *don't* choose to play a revealed action card. If the revealed card isn't an action card or you reveal an action card and choose not to play it, that's when the lore gain and loss occur."
3. The rules text alone looked open (RULES-CHECK B5a). Rule 6.1.4: "If an ability or action has multiple effects separated by periods, and one of them contains the word 'may,' the choice applies only to that specific effect; the others resolve as normal." The rules never define "Otherwise".

**Decision:** the lore gain and loss are in Prophetic Vision's "Otherwise" sentence, together with putting the card on the bottom, and the ruling says they occur when the player reveals an action card and chooses not to play it. So declining the "may" takes the "Otherwise" branch. The cards above use the same construction ("If it's …, you may … . Otherwise, …") and read the same way: a declined card goes where "Otherwise" says. For Charles Muntz, that is the choice of the top or the bottom of the deck.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines for all ten cards.** Prophetic Vision, Let's Get Dangerous and Fairy Godmother already followed it at checkpoint 1. Unit reveal_otherwise (engine 88eea50, lab 038222c; A11 and A12 fixed) compiles the decline of Abby Park - Intense Fan, Belle - Reflective Writer, John Smith's Compass, Mike Wazowski - Heroic Climber, Monterey Jack - Watchful Ranger and Simba - King in the Making as `on_decline: bottom` (also Big Book of Hunny and Pongo), and drops Charles Muntz - Obsessive Explorer's `conditional_rest`: a declined Kevin goes on the top or the bottom, the player's choice. Rust runs the same programs (engine-rs/data/executable.min.json).
- Tests: Rust crates/engine/tests/fix_reveal_otherwise.rs (one test per card); Python rules_tests/test_reveal_otherwise.py; the audit tests that pinned the rejected result now follow the decision: test_audit_02 `test_belle_reflective_writer_city_adventures`, test_audit_04 (Charles Muntz), test_audit_20 `test_heroic_climber_find_a_friend_each_player_reveals_and_decides_for_their_own_card`, test_audit_21 `test_monterey_jack_watchful_ranger_reveals_top_card_character_to_hand_otherwise_bottom` and test_reaudit_00 (Abby Park). Older pins: Python test_reveal_rules.py `test_prophetic_vision_miss_or_declined_action_performs_bottom_lore_branch` and `test_lets_get_dangerous_declined_revealed_character_goes_bottom`; Rust `fairy_godmother_lets_the_banished_characters_player_play_their_top_card`.
- Recorded games that kept a declined card on top now stop as python_error in lockstep (216 in the r1 run, 217 in corpus-r2; known issue A11).
- RULES-CHECK B5, B5a and B5b are resolved by this ruling. A declined first "you may reveal" (B11) is decided by 6.1.4 and 6.2.5 and implemented in both engines by unit declined_reveal (engine 24bf7c6, lab 6e038f1): section 23. When the reveal is declined, decision 6 still applies to the play or take that follows.

## 11. Both combatants banished by one game state check leave play together (decision 7)

**The question.** A challenge leaves both characters with damage equal to or greater than their ⛉, and one game state check finds both. Are they banished together, so that each one's abilities see the other leave? Or is the active player's character banished first and alone, in the turn order of 1.8.4?

### The cards

Abilities that see the kill only if both leave together: the attacker's own, and one that needs the attacker still at a location:

| Card | Ability |
|---|---|
| Scar - Created by the Vine (a Floodborn character) | VICTOR'S REWARD: "During your turn, whenever one of your Floodborn characters banishes another character in a challenge, gain 1 lore." |
| Robin Hood - Champion of Sherwood | SKILLED COMBATANT: "During your turn, whenever this character banishes another character in a challenge, gain 2 lore." |
| Tinker Bell - Giant Fairy | PUNY PIRATE!: "During your turn, whenever this character banishes another character in a challenge, you may deal 2 damage to chosen opposing character." |
| Nick Wilde - Persistent Investigator (a Detective) | CASE CLOSED: "During your turn, whenever one of your Detective characters banishes another character in a challenge, draw a card." |
| The Island of Nomanisan - Syndrome's Headquarters | CHEAP SHOT: "Once during your turn, whenever a character banishes another character in a challenge while here, you may deal 2 damage to chosen character." |

Abilities of cards that stay in play trigger either way, reading the banished attacker's last-known information (6.7.7): Pluto - Steel Champion's WINNER TAKE ALL, The Sword of Hercules' HAND-TO-HAND, Shere Khan - Khan Industries CEO's CORNER THE MARKET.

### The rules

1. **Definitions.** Glossary, "game state check": "The check the game performs to verify a set of conditions and the required actions when one or more of those conditions are met." Rule 1.8.1: "There is a set of conditions the game constantly checks for, and a result that occurs if the condition is met."
2. **Rule 1.8.1.4:** "If a character or location has damage equal to or greater than its Willpower ⛉, that character or location is banished. A character or location banished as a result of taking damage from a character in a challenge since the last game state check … is considered banished by that character." Rule 1.8.3's Example A says the character meets the condition: "Flounder has damage equal to or greater than his Willpower, meeting the condition in section 1.8.1.4 and is banished as a result." Its Example B says the same of Flounder. Of the location Pride Lands it says that it "has damage equal to or greater than its Willpower, meeting the condition in section 1.8.1.5": v2.3.0 has no rule 1.8.1.5 (1.8.1 ends at 1.8.1.4, whose condition is stated of "a character or location"), but the example has the location, not its player, meet the condition all the same.
3. **Rule 1.8.4:** "If multiple conditions are met by a player during a game state check, a single game state check occurs and all results occur simultaneously. If multiple conditions are met by multiple players during a game state check, a single game state check occurs and each player's results occur in turn order."
4. **Rule 7.4.3:** "Whenever 1 or more cards would leave play, they first check whether any abilities would trigger from them and/or others leaving play with them. The triggered abilities 'see' the other cards leaving the Play zone along with the source card of the triggered ability."

**Decision:** the 1.8.1.4 condition is stated of "a character or location", and the rules' examples say the character meets it (1.8.3), not its player. The second sentence of 1.8.4, which puts results in turn order, is about conditions "met by multiple players": the player conditions, 1.8.1.1 to 1.8.1.3. No rule orders the results of characters' conditions found by one check, so the two banishments are results of the same check and happen together. Then 7.4.3 applies: both cards leave play together, and their abilities see each other leave. An attacker banished with its victim still banished it (1.8.1.4), and its own "whenever this character banishes another character in a challenge" triggers: Scar gains 1 lore.

The reading against it is that a character's condition is "met by" its player. It rests on 1.8.4's first sentence, which would otherwise almost never apply, since one player rarely meets two of 1.8.1.1 to 1.8.1.3 at once. On that reading the attacker (always the active player's, 4.6.1) is banished first and alone, and its own ability can't see the kill. The rules' examples have the character, not its player, meet the condition, so the decision follows them.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines (02df882).** Python batch_rules.py `remove_batch` removes one check's cards as one batch. Rust game.rs `game_state_check` banishes them all through `banish_together`, and credits a combatant dealt challenge damage since the last check to the other one (1.8.1.4). Since engine a290f22 and lab 8112a92 (unit d13_kill_credit, D13 item 1) both engines also credit damage from a character's ability, dealt, put or moved (1.8.1.4's second clause, 1.9.3): a combatant banished during the challenge by the other combatant's ability damage counts for that combatant's "banishes another character in a challenge" (4.6.2, 4.6.9 Example B), never for itself ("another", 6.1.6). Whether a banisher outside the challenge counts is open (known issue B22, OQ-12; both engines don't count it), and a banish by an ability without damage is B23.
- The same reading covers one effect's banishments (6.7.2.3): since engine acf82a5 and lab 6e74022 (A41) Grab Your Bow's two chosen characters leave play together in both engines.
- Tests: Rust `b17_an_attacker_banished_with_its_victim_still_banished_it` (Pluto - Steel Champion) and `b17_open_question_an_attacker_banished_with_its_victim_sees_its_own_kill` (Scar gains 1 lore) in lockstep_fixes.rs; Rust fix_grab_your_bow_together.rs and Python rules_tests/test_grab_your_bow_together.py. Python pins the batch in general (test_batch_rules.py `test_6_7_all_banish_observers_see_other_simultaneous_departures`, a "banish all") and has no test of two combatants banished by one check.
- Known issues, in names and comments only (H07): the test `b17_open_question_an_attacker_banished_with_its_victim_sees_its_own_kill` still says "open question" in its name, doc comment and assert message, and the comment in game.rs `game_state_check` still calls the order "open (RULES-CHECK B17)". RULES-CHECK B17 reads decided.

## 12. "Whenever you pay 2 ⬡ or less to play a card" counts the ink paid (decision 8)

**The question.** What counts as paying "2 ⬡ or less to play a card": the card's ink cost, or the ink paid after payment modifiers? And does a card that is sung, or played for free, count?

### The cards

| Card | Ability |
|---|---|
| Babyhead - Leader of Sid's Toys | TIGHTEN THE BOLTS: "Whenever you pay 2 ⬡ or less to play a card, chosen character gets +2 ¤ this turn." |
| Jessie - Lively Cowgirl | YODEL-AY-HEE-HOO!: "Whenever you pay 2 ⬡ or less to play a card, chosen opposing character gets -1 ¤ until the start of your next turn." |
| Buzz Lightyear - On the Way | SECRET MISSION: "Whenever you pay 2 ⬡ or less to play a non-character, draw a card, then choose and discard a card." WORLD'S GREATEST TOY: "Whenever you pay 2 ⬡ or less to play a character, deal 1 damage to chosen opposing damaged character." |

### The rules

1. **Definitions.** Rule 1.5.1: "A cost is a payment that must be paid to play a card. The cost of a card is represented by a number in the top left corner of the card, also known as the card's ink cost." Rule 1.5.4: "A cost can't be changed; however, the total amount paid can be affected. Adjustments to the total amount paid to play a card are called payment modifiers and affect only the amount paid to play a card, not the cost of the card itself." Rule 1.5.5: "Some cards have an alternate cost, which is a cost a player can pay instead of paying the normal ink cost of the card." 1.5.5.1: "Singing a song (see 5.4.4.2) is an alternate cost." 1.5.5.2: "Shifting a character (see 8.10) is an alternate cost." 1.5.5.3: an ability or effect that allows a player to play a card "for free" "is an alternate cost and means they may play that card without paying its cost (see 6.1.7)."
2. **Rule 4.3.2.3:** "The total cost is the ink cost or alternate cost plus any payment modifiers. The resulting cost is the total cost." 4.3.2.4: "If the total cost includes any ink, the player must exert a number of ready ink cards, remove ink drops, or a combination of the two equal to the ink cost."
3. **The official ruling** (rule 1.1.4). The Wilds Unknown set release notes ask, for each of the three cards, whether the ability triggers when a payment modifier lets a higher-cost card be played for 2 ⬡ or less, and answer each the same way: "Yes. That ability only cares about the total ink cost paid to play a card, which is determined after all payment modifiers are applied. As long as you paid no more than 2 ⬡ to play a card, the [...] ability triggers." Their example: a cost 3 card played with a modifier of 1 ⬡ less has a total ink cost paid of 2 ⬡, so the ability triggers. Source: https://files.disneylorcana.com/Wilds-Unknown_SetReleaseNotes_EN.pdf, sha256 `f125e3a010f4174ac9ce062c7f8183c1195656e3aa395ad846f8dcec5745f7da` (its text extraction writes ⬡ as "{I}"). These notes are not pinned in references/: pinning a downloaded file needs Alex's OK.

**Decision:** the condition counts the total ink paid to play the card, after payment modifiers. A card played for 2 ⬡ or less after a discount triggers it, and a card played for more doesn't, whatever its printed cost. A card played by singing, for free, or for another alternate cost that pays no ink is paid 0 ⬡, which is "no more than 2 ⬡", so it triggers. A Shift counts the ink its Shift cost took, after modifiers. The ruling states the payment-modifier case in words; that 0 ⬡ counts follows from its "no more than 2 ⬡" with 1.5.5.1 and 1.5.5.3.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines.**
  - Python: engine.py announces each play with the ink paid (`paid`: the total cost; 0 for a sung song, and 0 for a free play through `enter_played`).
  - Rust: `Trail::paid` holds the total cost in `do_play`, the Shift cost for a Shift or Duo Shift, and 0 for singing (`sing_with`) and for a free play. lab_exec.rs `listen_ok` drops the trigger when `paid` is above the listener's maximum. Since unit free_reveal_play_paid (engine 8dbef8a; A30 fixed) an action played for free from a reveal (Prophetic Vision, a song played by Powerline - World's Greatest Rock Star's MASH-UP) is announced with 0 paid, so these three cards trigger on it, as in Python.
- **A card doesn't see its own play** (1.6.1, 4.3.3, 4.3.4.1): both engines drop a card's own non-"this" play listener since unit port-A31 (engine 544003b, lab 490d911; A31 fixed). "This or another" and "When you play this" still see the own play. Another card sung or played for free still triggers under this decision.
- Tests: Rust crates/engine/tests/fix_free_reveal_play_paid.rs (a sung song, a free action, and the controls: paid 3, a declined reveal) and fix_port_a31.rs (`own_play_babyhead_sees_free_and_sung_plays_of_other_cards_but_not_his_own`, `own_play_whenever_you_pay_2_or_less_misses_the_cards_own_play`); Python rules_tests/test_port_a31.py, and audit_tests test_audit_02 (Babyhead, paying 2 or less and paying 3), test_audit_04 (`test_buzz_on_the_way_secret_mission_paid_2_or_less_non_character_rule_6_2_1`) and test_audit_14 (Jessie).

## 13. "All cards in your inkwell are exerted" is true with an empty inkwell (decision 9)

**The question.** Is "all cards in your inkwell are exerted" true when the inkwell has no cards? Checkpoint 2's list recorded decision 9 as open, and until the docs correction this section set out texts on each side. The rules text decides it.

### The cards

| Card | Ability |
|---|---|
| Randall Boggs - Envious Coworker | AFTER-HOURS PROJECT: "While all cards in your inkwell are exerted, this character gets +2 ◊." |
| Randall Boggs - Scary Smart | DEVIOUS PLAN: "At the end of your turn, if all cards in your inkwell are exerted, gain 1 lore." |
| Sulley - Protective Monster | RILED UP: "While all cards in your inkwell are exerted, this character gains Rush." |
| Mr. Big - Distribution Magnate | ICE OUT: "At the end of your turn, if all cards in your inkwell are exerted, chosen opposing character can't challenge until the start of your next turn." |

It needs a player whose inkwell is empty while one of these cards is in play, for example after Minnie Mouse - Urban Visionary's ALL BY DESIGN ("you may return one to your hand") returns the only ink card.

### The rules

1. **Definitions.** Glossary, "condition": "A game state that is checked to be true or false or met or unmet." Rule 6.1.15: a conditional dependent effect checks "whether that condition is true or false with regard to the game state". Rule 5.1.2.4: "A card in a player's inkwell can only have the ready, exerted, and facedown states." Rule 5.1.1.1: "When a card is readied, it's turned upright and is known as a ready card." Rule 5.1.1.2: "When a card is exerted, it's turned sideways." Rule 1.13.2: "Counters aren't standard Disney Lorcana cards (see 1.4.1)", so ink drops are not cards in the inkwell.
2. **Rule 6.1.13.5:** "While – An ability with this duration applies only if the defined condition is true. If the defined condition is false, the ability doesn't apply." Rule 6.2.4: a triggered ability's "if" is checked "only when the effect resolves. If the condition is false, the ability resolves with no effect."
3. **The rules' own conditions over "all" hold when there is nothing to check.** Rule 4.5.3: "Once all effects have been resolved, the quest turn action is complete." Rule 3.2.3.2: "Once all effects have been resolved and there are no more abilities in the bag, the game moves into the Main Phase." Rules 4.6.5 ("Once all effects in the bag have resolved, the challenge moves to the Challenge Damage step"), 4.6.7 and 4.7.5 ("Once all effects have been resolved, the move is complete") say the same of a challenge and a move. A quest, a Draw step, a challenge or a move that triggers nothing still completes, so "all effects have been resolved" holds when there are no effects. No rule or glossary entry gives "all" a meaning that needs at least one card.

**Decision:** an ink card is either ready (upright) or exerted (sideways), so "all cards in your inkwell are exerted" is the game state "no card in your inkwell is ready" (6.1.15). An empty inkwell has no ready card, so the condition is true, as the rules' own "all" conditions are when there is nothing to check. Randall Boggs - Envious Coworker gets +2 ◊ and Sulley - Protective Monster gains Rush (6.1.13.5); at the end of the turn Randall Boggs - Scary Smart gains 1 lore and Mr. Big - Distribution Magnate's ICE OUT resolves (6.2.4).

The texts the docs commit set on the other side don't decide against it:
- The glossary's "exerted: A card that is or has been turned sideways" defines a card's state. The condition is about every card in the inkwell, and an empty inkwell has no card that isn't exerted.
- The glossary's sentence that a player "can choose to discard a hand that has 0 cards in it" is an exception to the verb's own definition, "When a player chooses 1 or more cards from their hand and puts them into their discard". It says nothing about "all" in a condition.
- Section 6 reads an "all" instruction over no cards as not done (6.1.1). That is about an effect, not a condition.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines.** Python engine.py `condition_holds` (`ink_exerted`: `ready_ink == 0`) already read an empty inkwell as all exerted. Rust lab_exec.rs `Pred::InkExerted` does since unit port-A45 (engine 43d9c28; A45 fixed). Unspent ink drops don't count either way.
- Tests: Rust crates/engine/tests/fix_port_a45.rs (`cc1_all_cards_in_an_empty_inkwell_are_exerted`, Randall Boggs - Scary Smart after Minnie empties the inkwell, Mr. Big's ICE OUT, Sulley's Rush the turn he is played). No Python test pins the empty-inkwell case; the audit tests of the four cards (test_audit_21, test_audit_26, test_audit_30) use inkwells that have cards. The audit notes of the two Randall Boggs (audit_tests/data/audit-notes/26.json) now cite this section.

## 14. Aladdin & Genie - Mischievous Pals putting 0 cards on the bottom draws nothing (decision 10)

**The question.** SLEIGHT OF HAND lets the player put "any number" of cards on the bottom of the deck. If the player accepts and puts none, do they "draw that number of cards plus 1", that is, 1 card?

### The card

| Card | Ability |
|---|---|
| Aladdin & Genie - Mischievous Pals | SLEIGHT OF HAND: "When you play this character, you may put any number of cards from your hand on the bottom of your deck in any order. If you do, draw that number of cards plus 1." |

### The rules

1. **Definitions, rule 6.1.1 and rule 6.1.5.1,** as in section 6: an effect "that didn't happen or resolved with no effect" hasn't fully resolved (6.1.1). In "[A]. If you do, [B]," "[A] is required as a part of the resolving effect" (6.1.5.1), and by its Example B, "If the player chooses not to do [A] or is unable to do part of [A] for any reason, they don't draw 3 cards as listed in [B]."
2. **Rule 6.1.4:** "If the player chooses not to have it happen, that effect resolves with no effect, and no part of the 'you may' sentence is performed."
3. **The text on the other side, rule 6.1.3:** "'Up to' includes 0 as a legal choice." The rules don't define "any number".

**Decision:** putting 0 cards on the bottom moves no card. The effect resolved with no effect, so [A] wasn't done (6.1.1), and by 6.1.5.1 [B] doesn't happen: nothing is drawn. It is the same class as section 6. Choosing 0 may be a legal choice of "any number", but it is not doing [A].

The reading against it is what both engines did until e21a76e and cbc312f, in the words of Python's zone_rules.py then: "Choosing a number of zero completely performs 'any number'; this differs from declining the outer 'may' (6.1.3, 6.1.5)." On that reading, accepting with 0 cards would be better than declining (1 card drawn instead of none), although neither puts a card on the bottom.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit empty_a_not_done (engine e21a76e, lab cbc312f; A06 fixed): putting no card on the bottom doesn't do [A], so nothing is drawn. Rust also offers every bottom order ("in any order", 7.2.3; A07).
  - Python: zone_rules.py `zone_hand_bottom` draws only after at least one card went on the bottom.
  - Rust: lab_reveal.rs `lab_hand_bottom` likewise, and ZH_BOTTOM offers every order.
- Tests: Rust `aladdin_and_genie_putting_no_card_on_the_bottom_draws_nothing` and `aladdin_and_genie_puts_the_cards_on_the_bottom_in_any_order` (fix_empty_a_not_done.rs), and the corrected lockstep_fixes.rs Aladdin test; Python rules_tests/test_empty_a_not_done.py and test_zone_rules.py `test_6_1_5_1_accepting_zero_cards_draws_nothing_as_declining_may_does` (renamed from the test that pinned the rejected reading). audit_tests test_audit_00 tests 2 cards put on the bottom and a declined "may", both as decided.

## 15. Boost with an empty deck can be used, and a use that puts nothing under doesn't use up its once (docs correction)

**The question.** A player whose deck is empty has a character or location with Boost and the ink to pay for it. Can they use Boost? If they do, nothing is put under: is Boost's "once" used up for the turn?

### The cards

| Card | Ability |
|---|---|
| Gaston - Frightful Bully | Boost 2 ⬡: "Once during your turn, you may pay 2 ⬡ to put the top card of your deck facedown under this character." |
| Donald Duck - Fred Honeywell | SPIRIT OF GIVING: "Whenever you use the Boost ability of a character, you may put the top card of your deck under them facedown." |

Every Boost card has the question, Scrooge's Counting House - Ebenezer's Office, Ariel - Ethereal Voice and Willie the Giant - Ghost of Christmas Present among them. It needs a player whose deck is empty during their own turn, which is that player's last turn unless the deck gets a card again (1.8.1.2: "If a player's turn ends with no cards in their deck, that player loses the game.").

### The rules

1. **Definitions.** Rule 8.4.1: "The Boost keyword represents a sequential effect with a specified duration. Boost N ⬡ means 'Once during your turn, you may pay N ⬡ to put the top card of your deck facedown under this card.' A player can choose to resolve this effect any time they could use an activated ability (see 4.4, 'Use an Activated Ability')." Rule 6.1.5: "If [A] instructs a player to pay ⬡, [A] is considered a cost rather than an effect (see 1.5, 'Costs')".
2. **Decision 1 (section 1):** Boost's [A], paying N ⬡, is a cost, and the ability can be used when its cost can be paid in full (1.5.3: "A cost must be paid in full."). An empty deck doesn't stop the ink being paid.
3. **Rule 4.4.4:** "Once the total cost is paid, the ability is activated. The active player resolves the effect immediately."
4. **Rule 1.2.3:** "If an effect tells a player to do something, the player does as much as possible even if some part of that effect can't be done."
5. **Rule 6.1.1:** "If an ability has an effect that has yet to fully resolve, such as one that didn't happen or resolved with no effect, that ability isn't fully resolved." **Rule 6.1.13.2:** "Once – An ability with this duration can happen only a single time within the specified period listed after the word 'once.' The ability checks to see if it has fully resolved previously. If it has, it resolves with no effect."

**Decision:** Boost can be used with an empty deck: its cost is ink, and the ink can be paid (decision 1). Once it is paid, Boost is activated and resolved (4.4.4) as far as it can be (1.2.3). There is no top card, so nothing is put under. That effect didn't happen, so Boost hasn't fully resolved (6.1.1) and its once isn't used up (6.1.13.2): it can be used again that turn by paying its cost again, while the ink lasts. This is section 1's "Once per turn, after the cost is paid" (fix B1), which both engines already follow for the other abilities of this shape. Each use is a use of the Boost ability, so Donald Duck - Fred Honeywell's SPIRIT OF GIVING triggers; with an empty deck it has no card to put under either.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit boost_empty_deck (engine d9c69b0, lab 69c8ac3; A27 fixed).
  - Rust: game.rs `legal_boosts` offers Boost with an empty deck (Move::Boost is legal there now); a use that puts no card under leaves the once unused.
  - Python: engine.py marks the once used only when a card went under.
- Donald Duck - Fred Honeywell's SPIRIT OF GIVING triggers on each such use and has no card to put under either.
- Tests: Rust crates/engine/tests/fix_boost_empty_deck.rs (Gaston, Fred Honeywell, Scrooge's Counting House twice with five ink, Willie the Giant still can't quest, and a use that puts a card under spends the once); Python rules_tests/test_boost_empty_deck.py. audit_tests test_keywords_4 `test_6_1_2_boost_with_an_empty_deck_can_be_paid_and_puts_nothing_under` pins the payment.
- RULES-CHECK B25's last bullet had called it open; the round-7 planning pass read it as decided (decided-on-recheck item 7).

## 16. Raksha - Fearless Mother's discount on a move that is already free doesn't use up her once (docs correction)

**The question.** ON PATROL lets Raksha move to a location for 1 ⬡ less, once during her player's turn. When the move already costs 0, the discount takes nothing off. If her player takes it anyway, is ON PATROL used up for the turn?

### The card

| Card | Ability |
|---|---|
| Raksha - Fearless Mother | ON PATROL: "Once during your turn, you may pay 1 ⬡ less to move this character to a location." |

A move costs 0 when the location's move cost is 0, as Carl's House - Flying High's is.

### The rules

1. **Definitions.** Rule 1.5.4: "A cost can't be changed; however, the total amount paid can be affected. Adjustments to the total amount paid to play a card are called payment modifiers and affect only the amount paid to play a card, not the cost of the card itself." Rule 4.7.3.3: "The total move cost is the chosen location's move cost or alternate cost plus any payment modifiers." ON PATROL's "pay 1 ⬡ less" is such a payment modifier.
2. **Rules 6.1.1 and 6.1.13.2**, as in section 15: an ability with an effect that "resolved with no effect" isn't fully resolved, and a once ability "checks to see if it has fully resolved previously".

**Decision:** a payment modifier affects only the amount paid (1.5.4), and a move that costs 0 is paid 0 with the discount or without it. So on such a move the discount changes nothing: it resolved with no effect, ON PATROL hasn't fully resolved (6.1.1), and its once isn't used up (6.1.13.2). A later move that turn can still be 1 ⬡ less. It is the rule of section 1's "Once per turn, after the cost is paid" (fix B1).

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit raksha_free_move (engine 86bdc3e, lab ce3c4e6; A28 fixed): on a move that costs 0 the discount is neither offered nor spent, so a later move that turn can still be 1 ⬡ less. Rust still raises Pending::MoveDiscount there, with the single option Choose(0).
  - Rust: lab_exec.rs `move_payments` with `move_discount`.
  - Python: static_rules.py `move_payment_options` and `consume_move_discounts`.
- Tests: Rust crates/engine/tests/fix_raksha_free_move.rs (`raksha_on_patrol_is_not_spent_on_a_move_that_already_costs_0`, and the control where the discount lowers the move); Python rules_tests/test_raksha_free_move.py. The older pins use moves that cost 1 or 2: Rust `raksha_may_pay_one_less_to_move_once_per_turn`, crates/guest's `used_move_discount_is_spent_for_the_turn`, Python test_static_extensions.py `test_raksha_optional_discount_is_distinct_from_normal_move_and_once_per_turn`.
- RULES-CHECK B6 had called it open; the round-7 planning pass read it as decided (decided-on-recheck item 6).

## 17. A pick is "chosen" only when it is a choice: I'm Never Not by Your Side's characters aren't chosen (docs correction)

**The question.** I'm Never Not by Your Side removes damage from "any number of your characters". Tod - Knows All the Tricks may ready "whenever this character is chosen for an action or an item's ability". Is a character the song removes damage from, or gives an amount of 0, "chosen" for it, so that Tod readies?

### The cards

| Card | Ability |
|---|---|
| I'm Never Not by Your Side (song) | "Remove up to 4 damage total from any number of your characters. You gain 1 lore for each 1 damage removed this way." |
| Tod - Knows All the Tricks | IMPRESSIVE LEAPS: "Twice during your turn, whenever this character is chosen for an action or an item's ability, you may ready him." |

### The rules

1. **Definitions.** Glossary, "requirement": "A choice or selection that must be made in the card's instructions. For example, 'Banish up to 2 chosen characters' includes the requirement of 'up to 2 chosen characters,' while 'play a character' include the requirement of 'a character.'" A requirement worded "chosen" is a choice; one that isn't, like "a character", is a selection.
2. **Rule 6.1.3.1** keeps the two apart: requirements and limiters "influence what choices or selections can be made". Its Example A: "'Banish chosen character' is an effect with a choice requirement (chosen character)." Rule 6.7.3 speaks of "a choice or selection" the same way.
3. **Rule 8.15.2:** "Effects that don't require the player to choose still affect a character with Ward." An effect can pick out what it affects without choosing it.
4. **Rule 4.7.1:** "A player can choose only their characters to move. A player can choose only their locations to move characters to." Rule 4.7.3.1: "the player chooses one of their characters and one of their locations and declares that the character is moving to that location." The rules' update summary of October 16, 2026 says 4.7.1 was "Updated rules to define a location move as choosing the character and location". So a move chooses its character and location, whatever the effect's words. No rule does the same for removing damage.

**Decision:** "any number of your characters" has no "choose" or "chosen", and no rule makes it a choice. It is a selection, the glossary's "a character", not a choice. So the characters I'm Never Not by Your Side removes damage from aren't chosen, and Tod doesn't ready.

The text on the other side is rule 1.7.3: "Choices made as part of resolving an effect, including those that reference 'choose' or 'chosen,' are made as the effect resolves (see 6.1.3)." Main (568a2ed) read it as making every pick a choice. Rule 1.7.3 says when choices are made; which picks are choices is what the glossary's "requirement" and 6.1.3.1 say, so 1.7.3 doesn't decide this.

Not in question: a move chooses (4.7.1), on main and on the branch below, so Hyperia City Express ("Move a character of yours to a location for free") moving an exerted Tod readies him either way.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit port-A44 (engine 87ede7a, lab 36a0392; A44 fixed): the audit-chosen-records branch merged by hand, its RULES-DECISIONS text replaced by this section. A pick that isn't a move is recorded as chosen only when the text says choose (Python `chosen_rules.text_chooses`; the export carries it to Rust as each program's `effect_chooses`, with `F_NO_CHOICE` at bit 26), and a move chooses its characters and its location (4.7.1, 4.7.3.1, 4.7.4). I'm Never Not by Your Side's characters aren't chosen, so Tod - Knows All the Tricks doesn't ready.
- Since unit catalog_current_text (A17), Pluto - Rescue Dog's current text says "chosen character of yours", so its pick is chosen; Recovered Page's "one of your characters" is the example of a pick that isn't.
- Not in question: a move chooses (4.7.1), so Hyperia City Express ("Move a character of yours to a location for free") moving an exerted Tod readies him.
- Tests: Rust crates/engine/tests/fix_port_a44.rs (`chosen_im_never_not_by_your_side_leaves_an_exerted_tod_exerted`, `chosen_character_of_yours_is_chosen`, `chosen_one_of_your_characters_is_not_chosen`, the move cases); Python rules_tests/test_port_a44.py. Rust `listen_tod_readies_when_an_action_moves_him` (Touch the Sky moves Tod, and he readies, rightly by 4.7.1). Known limits, no Core listener sees them: `effect_chooses` is one flag per ability, and a turn action's move (Move::Relocate) records no "chosen" (known issue A44).
- People Gonna Come Here's singer move is a move, so it chooses the singer and the location: since engine 1008ac5 and lab 32af5f5 (unit people_gonna_come_here, A32) Rust offers it (stage PR_SINGER_MOVE) and notes both as chosen, and Python, which offered it, records both through `record_move_choice` (4.7.1, 4.7.3.1, 4.7.4).
- f5a0d64 recorded this as an open question, and RULES-CHECK's checkpoint 2 status block listed it as open.

## 18. Two damage replacements on one event are both used up by it (round 10, B01)

The question was known issue B01 (open-questions B01; RULES-CHECK B15's "other question"). Unit replacement_occasion_spent implemented it.

### The cards

| Card | Ability |
|---|---|
| Lilo - Bundled Up | EXTRA LAYERS: "During each opponent's turn, the first time this character would take damage, she takes no damage instead." |
| Rapunzel - Ready for Adventure | ACT OF KINDNESS: "Whenever one of your characters is chosen for Support, until the start of your next turn, the next time they would be dealt damage they take no damage instead." |

### The rules

- Each card names one occasion: EXTRA LAYERS "the first time this character would take damage" in each opponent's turn, the barrier "the next time they would be dealt damage". The official Winterspell Q&A (references/winterspell-set-notes.txt lines 179-180): "It applies only the first time that she would take damage during each opponent's turn. It doesn't apply to damage she would take after that."
- 6.5.1: replacement effects "wait for the stated condition to occur". When one damage event could be replaced by both (6.5.7), it is that occasion for both, whichever the player applies (6.5.7.2).
- 6.5.7.3 decides only whether the other also applies to that event (it can't: the modified event deals no damage), and 6.5.8 speaks only of instances of one effect.

**Decision:** the event uses up both. The replacement the player didn't choose doesn't wait for a later damage event.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit replacement_occasion_spent (engine 9794994, lab 42beaf4). Before, both kept the unchosen replacement for a later event. Pending::Replacement's Choose(0) and Choose(1) now lead to the same state.
- Tests: Rust crates/engine/tests/fix_replacement_occasion_spent.rs (`b01_choosing_the_barrier_uses_up_extra_layers_too`, `b01_choosing_extra_layers_uses_up_the_barrier_too`, and the control `b01_control_the_barrier_alone_applies_once_in_lilos_own_turn`); Python rules_tests/test_replacement_occasion_spent.py. lockstep_fixes.rs `b15_each_damage_event_meets_the_replacement_left` now pins this decision; its name no longer says what it pins (known issue H09).
- Rust's latent dropped choice is fixed since engine 3eb3e25 (unit event_latents, round 12; known issue D17): when one of the two replacements is gone before the choice is asked and the card is still in play, `ask_replacement` uses up the remaining one (`resolve_replacement`), as either answer would. Tests: crates/engine/tests/fix_event_latents.rs. No Core case reaches it.

## 19. The Ready step readies first, then "during your turn" effects start applying (round 10, OQ-6, B07)

The question was known issue B07 (open-questions OQ-6). Unit ready_step_order implemented it in Rust; Python already did it.

### The rules

- 3.2.1.1: "The active player readies all their cards in play and in their inkwell." 3.2.1.2: "Effects that apply 'during your turn' start applying." 3.2.1.3 and 3.2.1.4 follow. The steps are numbered in that order.
- The glossary's "Ready step" ("when effects that apply 'during your turn' start applying and the active player readies all their exerted cards") lists them the other way round, but it describes the step, not its order; the numbered rule sets the order.

**Decision:** the cards ready first, then "during your turn" effects start applying. That includes a "during their next turn" effect another player's card created for this player's turn: it starts in this player's Ready step, after the readying (6.1.13.1). A "can't ready at the start of their next turn" restriction holds through the readying.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines.** Rust engine cf1609b (unit ready_step_order): the referee's waiting rows and the engine's own "during their next turn" rows (`timed_restrict` with dur 2: Cower Before Me!, Syndrome's Remote, This Growing Pressure, Ariel - Curious Traveler, Gaston - Frightful Bully) start in `finish_ready_step`, after the readying; the "can't ready at the start of their next turn" rows hold through it; "during your turn" statics start after it. Engine aa24b91 (unit next_turn_keyword_grants, A29) starts a "during their next turn" keyword grant the same way. Python (engine.py `turn_effects_active`, `timed_for`) already did this; lab c6a59fa adds a comment and pins.
- Tests: Rust crates/engine/tests/fix_ready_step_order.rs (`a_during_their_next_turn_row_starts_after_the_readying`, `a_cant_ready_at_the_start_of_their_next_turn_row_holds_through_the_readying`, `a_capped_readying_offers_a_character_whose_next_turn_row_has_not_started`, `during_your_turn_statics_start_after_the_readying`); Python rules_tests/test_ready_step_order.py.
- Round 12 (unit timing_latents, engine f2105c7; known issue D21): Rust's Ready step now notes "readied" for each card it readies, runs the rest of the step (3.2.1.2 to 3.2.1.4) with "during your turn" applying after the capped and the uncapped readying alike, and adds "At the start of your turn" abilities at the end of the step (3.2.1.4), before its game state check (1.8.1), holding the bag until the Set step's 3.2.2.1 and 3.2.2.2 are done (3.2.2.3): the order Python's engine.py `finish_ready_step` already had. A "during their next turn" keyword grant is checked for "can't gain" as it starts (D15; B03's reading (A) kept). Tests: crates/engine/tests/fix_timing_latents.rs.
- Not decided here: whether "during an opponent's turn" effects apply while the active player's cards ready. The text doesn't decide it, and the engines differ with no Core outcome (known issue B18); since f2105c7 a "readied" listener could also see it (latent).

## 20. A Shift is not "putting a card under" (round 10, N4)

### The cards

"Whenever you put a card under ...": Webby's Diary (LATEST ENTRY: "Whenever you put a card under one of your characters or locations, you may pay 1 ⬡ to draw a card."), Ares - God of War, Tamatoa - Seeker of Shine, Simba - King in the Making, Little John - Impermanent Outlaw, Cheshire Cat - Inexplicable, Scar - Eerily Prepared, Fairy Godmother - Magical Benefactor, Jiminy Cricket - Ghost of Christmas Past, Morty Fieldmouse - Tiny Tim, Magica De Spell - Spiteful Sorceress.

"If you've put a card under ...": Lady Tremaine - Sinister Socialite (EXPEDIENT SCHEMES: "Whenever this character quests, if you've put a card under her this turn, ..."), Mulan - Standing Her Ground (FLOWING BLADE: "During your turn, if you've put a card under one of your characters or locations this turn, this character takes no damage from challenges.").

### The rules

- Every Shift variant "puts this card on top of" its base or bases: 8.10.1 ("If you do, put this card on top of another character you have in play with the same name"), 8.10.8.1 to 8.10.8.6 (the [Classification], Universal, Duo, Combo, Temporary and Potato variants say the same; Duo and Combo "stack the two cards under the Duo Shift card", which places the bases, not a card put under).
- 5.1.1.9 tells the two apart: "If a card is put under another card faceup or has another card put on top of it while faceup, it's still considered to be faceup." Being put under another card and having another card put on top are two different events.
- 5.1.1.6 makes the shifted card the one "on top of all cards under it"; nothing in a Shift puts a card under one that is already in play.

**Decision:** a Shift doesn't put a card under. None of the abilities above sees a Shift: a Shift onto your character doesn't trigger "Whenever you put a card under ...", and doesn't make "if you've put a card under ... this turn" true.

### Status on main 41468d8 (lab b5b6c89)

- **Both engines already behave so:** neither emits an under-put event on a Shift (Rust `note(EV_UNDER)`, Python `under_put`, are emitted only by Boost and the put-under effects). Unit port-A23 (engine d877794, lab 27aca7c, A23) narrowed these listeners to characters and locations and left the Shift question to this decision.
- Tests: no test pins a Shift against these listeners yet.

## 21. The card a character is shifted onto doesn't leave play (round 10, B10)

The question was known issue B10 (RULES-CHECK B10). No change was needed.

### The card

| Card | Ability |
|---|---|
| Mickey Mouse - Snowboard Ace | SLIPPERY SLOPE: "When you play this character and when he leaves play, each opponent chooses and discards a card." |

### The rules

- The rules use "leave play" for leaving the Play zone: 6.4.2.3 ("If a card generating a static ability leaves play, its effect ends as soon as the card is removed from the Play zone"), 7.4.3 ("the other cards leaving the Play zone"), 5.1.1.7 and 8.10.7 (leaving play moves the stack to another zone).
- A covered card stays in the Play zone (5.1.1.5: "A card that's under another card and in the Play zone isn't considered to be in play"); 5.1.1.8's "under another card ... not considered to be in play" describes its state, not a departure.
- 8.10.6 ("A shifted character retains whatever damage is on the character or characters it's put on top of") would contradict 1.9.6 ("When a character or location with damage leaves play for any reason, all damage counters on that character or location cease to exist") if the base left play.
- The official Temporary Shift ruling (references/attack-of-the-vine-set-notes.txt lines 275-280) treats a card "in the middle or on the bottom of a stack of cards in play" as meeting 8.10.8.5's "if this card is in play".

**Decision:** the base doesn't leave play, so SLIPPERY SLOPE's "when he leaves play" doesn't trigger when Mickey Mouse - Brave Little Prince (or Mickey Mouse & Minnie Mouse - Adventuring Duo) is shifted onto him.

### Status on main 41468d8 (lab b5b6c89)

- **Both engines already behave so:** neither triggers leaves-play abilities on a Shift. No test pins it (known issue H08 lists the missing pin).

## 22. Two John Smith - Undaunted Protector and an "up to N" choice: one copy is enough (round 10, B12)

The question was known issue B12. No change was needed.

### The rules

- John Smith - Undaunted Protector, DO YOUR WORST: "Opponents must choose this character for actions and abilities if able."
- 6.7.3 Example B (two copies, one chosen): "Because the requirement of the chosen John Smith was met, the requirement for the same ability on the other John Smith doesn't matter." The reason given is that the same ability's requirement was met, not that no pick remained.

**Decision:** once one John Smith is chosen in an "up to N" choice (Elsa - Spirit of Winter's DEEP FREEZE and the like), the choice may end or go elsewhere.

### Status on main 41468d8 (lab b5b6c89)

- **Both engines already behave so** (Rust `required_group_choices`, Python target_rules.py `required_group_choices`). No test pins two copies (known issue H08).
- Since engine 562da96 (unit leviathan_choice, A25) The Leviathan - Guardian of Atlantis' IT'S A MACHINE! ("any number of chosen opposing characters with total ¤ 10 or less") is a choice in Rust too, and requires John Smith while he fits in the total (6.7.3); no test pins two copies there either (H08).

## 23. A declined "you may reveal the top card" leaves the later sentences to resolve (round 10, B11)

The question was known issue B11 (formerly an open question). Unit declined_reveal implemented it.

### The cards

| Card | Ability |
|---|---|
| Monterey Jack - Watchful Ranger | BIRD'S-EYE VIEW: "When you play this character, you may reveal the top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put it on the bottom of your deck." |
| Simba - King in the Making | TIMELY ALLIANCE: "Whenever you put a card under this character, you may reveal the top card of your deck. If it's a character card, you may play that character for free and they enter play exerted. Otherwise, put it on the bottom of your deck." |
| Dash Parr - Super Fast | FOLLOW ME!: "Whenever this character quests, you may reveal the top card of your deck. If you do, you may play it. Otherwise, put it into your discard." |
| Fairy Godmother - Magical Benefactor | STUNNING TRANSFORMATION: "... you may banish chosen opposing character. If you do, their player may reveal the top card of their deck. If that card is a character or item card, they may play it for free. Otherwise, they put it on the bottom of their deck." |

### The rules

- 6.1.4: "If an ability or action has multiple effects separated by periods, and one of them contains the word 'may,' the choice applies only to that specific effect; the others resolve as normal." The reveal is the first sentence's "may"; declining it declines only that sentence.
- 6.2.5: "[Trigger Condition], [Effect]. [Effect]." Both effects are linked to the trigger condition, "but each effect is independent of the other."
- 6.1.5.1: "[A]. If you do, [B]": [B] follows only if [A] was done. Dash Parr's "If you do" refers to the reveal, so declined it is false.
- The official Celia Mae - Friendly Receptionist Q&A (references/attack-of-the-vine-set-notes.txt, PLEASE HOLD): declining a "may" is the same as choosing "no" for "the 'may' part of the effect", so "no part of that effect happens"; the next sentence still resolves, with nothing chosen to act on.
- The other side, now set aside: 6.1.2 (read the entire context of the ability) and 6.1.14.3 (an action after a reveal is performed only from the revealed cards). The later sentences name "the top card" / "that card", which exists whether or not it was revealed.

**Decision:** a declined "you may reveal" leaves the later sentences to resolve on the unrevealed top card. Dash Parr's "Otherwise" puts it into the discard. For Monterey Jack, Simba and Fairy Godmother a card of the named kind may still be taken or played, and any other card, or a declined one (decision 6, section 10), goes to the bottom of the deck.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit declined_reveal (engine 24bf7c6, lab 6e038f1): the Simba, Monterey Jack and Dash Parr programs were regenerated so the reveal is its own sentence's "may" (Python asks it as a `vm_optional` after the ability's `resolve`), and Fairy Godmother's declined reveal goes on to the play-or-bottom choice. Before, both engines skipped the later sentences.
- Tests: Rust crates/engine/tests/fix_declined_reveal.rs; Python rules_tests/test_declined_reveal.py; the audit tests that pinned the skip now follow the decision (test_audit_06 Dash Parr, test_audit_09 Fairy Godmother, test_audit_21 Monterey Jack, test_audit_29 Simba; audit_tests/README.md lists them).
- Recorded games that declined one of these reveals stop as python_error in lockstep: 168 in the r1 run and 152 in corpus-r2 (known issue F09).
- Left: Rust's observation never shows a looked-at card (known issue D24's Rust half, the main session's interface; since lab f0606d1 Python shows Fairy Godmother's deciding player the top card on the declined path, and the opponent nothing), and rules_tests/test_reveal_otherwise.py's `to_choice` now declines the reveal while its docstring says it accepts it (H08).

## 24. A 20-lore win from the Set step's location lore comes at the first game state check after it (round 10, D13 item 2)

The question was item 2 of known issue D13. Unit d13_set_step_win implemented it in both engines.

### The rules

- 3.2.2.2: "The active player gains lore from locations they have in play with a ◊ characteristic. This isn't a triggered ability and doesn't use the bag." 3.2.2.3: "The active player resolves any triggered abilities in the bag that were added during the Set step or the Ready step."
- 1.8.1: the game checks its conditions "at the end of every step of the Start-of-Turn Phase, ... after every turn action is completed, ... after all effects from an action or ability resolve, and when the turn ends." Gaining lore from locations is none of these, and 1.8.5 says "Conditions are met only when the game state check occurs."
- 6.7.5: "A game state check occurs after all effects of an action or ability resolve"; 7.7.4.3: after each effect resolves and the check completes, the bag looks for the next ability.
- 1.8.1.1: "If a player has 20 or more lore, that player wins the game."

**Decision:** a player who reaches 20 lore from locations in the Set step wins at the first game state check after it: after the first of the bag's Ready- and Set-step abilities resolves, or at the end of the Set step when the bag is empty. Not before those abilities: the first of them resolves, and the player wins at the check after it.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines** by unit d13_set_step_win (engine 5fb8ce4, lab 6e9fb39). Rust game.rs `advance_inner` Phase::Set runs `step_bag` right after `do_set`. Python engine.py `finish_ready_step` checks only with the bag empty, and `step` skips its check after 'vm_applied_ready', the capped readying's last choice (Marshmallow - Cranky Climber). Before, both engines declared the win at once, before the bag.
- Tests: Rust crates/engine/tests/fix_d13_set_step_win.rs (Camilo Madrigal - Prankster's MANY FORMS before the win, with an empty bag, after a capped readying); Python rules_tests/test_d13_set_step_win.py. A mandatory trigger before the win (Remote Inklands - Desert Ruins' ERODING WINDS) is pinned since round 12 (unit d13_residuals: crates/engine/tests/fix_d13_residuals.rs `d13_eroding_winds_resolves_before_a_set_step_lore_win`, rules_tests/test_d13_residuals.py `test_eroding_winds_resolves_before_a_set_step_lore_win`).
- Recorded games that won this way now diverge at their last segment (10 in the r1 run, 8 in corpus-r2; known issue F10).
- Since engine f2105c7 (unit timing_latents, round 12; known issue D21) Rust adds "At the start of your turn" abilities at the end of the Ready step (3.2.1.4), before that step's game state check, and holds the bag until `do_set` has run; the Set arm is unchanged, so the win still comes at the first check after the first of the bag's abilities resolves. Python already did this (section 19).

## 25. A two-base Duo or Combo Shift onto bases at different positions enters at either base's position, its player's choice, without a move (round 10, A34)

The question was known issue A34. Unit duo_shift_bases implemented it in Rust; Python already did it.

### The cards

Sulley & Boo - Scare Buddies, Mickey Mouse & Minnie Mouse - Adventuring Duo and Dash Parr & Violet Parr - Super Siblings, shifted onto two characters (8.10.8.3 Duo Shift, 8.10.8.4 Combo Shift) when one base is at a location and the other at none, or the two are at different locations.

### The rules

- 8.10.8.3 and 8.10.8.4 put the card on top of the two bases ("Stack the two cards under the Duo Shift card in any order") and say nothing of its position; 8.10.5 keeps the effects that applied to the bases. No rule decides the position, and no English ruling in references/ does either.
- The authority here is the Japanese publisher's official card Q&A (Takara Tomy, updated 2026-09-02): references/takara-tomy-shift-locations-2026-11-14.txt, with the Japanese original and the page snapshot in the .json and .html.gz beside it, applied in references/RULES_OPEN_QUESTIONS.md §6. Rule 1.1.4 makes the English cards, rules, rulings and clarifications the official versions; with no English ruling on this point, the Japanese Q&A is the only official ruling on it, and no English text contradicts it. In the project's translation (an agent translation, not the publisher's English wording): with one base at a location and one at none, the shifted card enters at that location or at none, as its controller chooses; with the bases at two different locations, at either; and "This is not treated as a character moving to another location" (「これによってキャラクターが他のロケーションに移動したとは扱われません。」). The Q&A rules on Sulley & Boo - Scare Buddies' Combo Shift; RULES_OPEN_QUESTIONS.md §6 applies it to the other two cards through 8.10.8.4 (Combo Shift is Shift and Duo Shift).
- 4.3.3.1: a character played with Shift enters play by being put on top of the card referenced, so it has no position of its own before that.

**Decision:** the card enters at either base's original position, its player's choice, with no move: no move cost and no "moved" event, and the static abilities of a location apply only at the chosen position.

### Status on main 41468d8 (lab b5b6c89)

- **Implemented in both engines.** Rust engine 53a11b4 (unit duo_shift_bases): when the positions differ the stack waits at no location and its player answers Pending::DuoAt (Choose(255) for no location first, then the locations by slot); `choose_duo_at` sets the position with no EV_MOVED and no move cost, then the card enters. Python shift_rules.py `shift_location_options` / `cover_shift_bases` already offered the positions.
- Tests: Rust crates/engine/tests/fix_duo_shift_bases.rs (including The Beanstalk - Onward and Upward's THE DISTANT REACHES applying only at the chosen position); Python test_shift_locations.py.
- Open nearby: the guest adapter keys the referee's two-base Shift rows by their bases only (E15). A two-base Shift through a discard or under-a-card permission (known issue A49) is offered since engine 3504a16, and this position choice follows it.

## 26. Interim readings implemented on 2026-11-20 (open questions B26 and B29)

Not a decision. The rules text decides neither question; known issues B26 and B29 set out the texts and the options. The main session chose interim reading (a) for both, for Alex, on 2026-11-20, and round 12 implemented it in both engines so that the engines agree while the questions stay open. These are interim readings, not rulings: a ruling replaces them. B26 was handled as OQ-5 (known issue B06) was: the implementation was aligned with the reading both engines already declared.

### The questions

- **B26, "them" after a Shift onto the event's card.** A "them" ability waits in the bag (Mirabel Madrigal - Family Guardian's MIRACULOUS PROTECTION, Stitch - Rock Star's ADORING FANS) and a card is shifted onto the character its event named. Is "them" (a) the stack, or (b) only the covered card?
- **B29, "this character" after a Shift onto the ability's own card.** An ability waits in the bag and a card is shifted onto its own card. Is "this character" (a) the stack, or (b) the covered card?
- For (a): 8.10.5 ("A player can use a shifted character to perform all turn actions of the character it was put on top of"; "it does keep any effects that apply to that character when the shifted character enters play") and decision 21 (section 21: the card a character is shifted onto doesn't leave play). For (b): 5.1.1.8 ("If a card is facedown, under another card, or in any zone other than the Play zone, it's not considered to be in play").
- Under either reading a card that has left the stack is a new card (7.1.6): it is neither "them" nor "this character".

### What each engine does: reading (a)

- **"This character" (B29).** Every read of a waiting ability's own card (its state and stats, the "this character" and "other" selectors and counts, "him", its instructions on this card, "or banish her", the kill credit and the history counts) treats the stack as that card while the card stays in it.
  - Rust: `live_src` (through `live_src_with`) and `hist_count` (engine f33b49c, a9c5741).
  - Python: `own_card` and `history_source_rows` (lab 521c27d, 40091af, 03b4761). Before round 12, Python read (b) wherever it used `live_source` (source-state conditions, the discard-or-banish choice, "other") and (a) elsewhere.
  - The Core case that changed: Meeko - Skittish Scrounger's BOTTOMLESS PIT after FRESH START (Rapunzel & Flynn Rider - Unlikely Pair) shifted Pocahontas & Meeko - Adventurous Friends onto him; both engines now offer to discard a card or banish the stack. B29's entry has the sequence and the census of the cards it reaches.
- **"Them" (B26).** Both engines already read (a) for a plain Shift (Rust `event_subject` through `lim_in_stack`; Python resolution.py `event_subject_uid`). Round 12 made Rust follow it when the event's stack becomes a Duo or Combo Shift's second base (engine 3eb3e25, c700382; known issue D23 (a)): the second base's named cards are kept in `Trail::lim_abs`, so the answer no longer depends on which base had the lower slot. Python already followed the merged stack (uid_aliases). The Core case: FRESH START Duo-shifts Mickey Mouse & Minnie Mouse - Adventuring Duo onto a Mickey Mouse character and Minnie Mouse - Ghost Hunter while ADORING FANS waits with her as its event card; ADORING FANS exerts the Duo stack and draws a card.
- **A second base's own waiting abilities, and Mystical Inkcaster.** Since engine 4b58d01 (unit second_base_follow), a bag item whose source is a card of a Duo or Combo Shift's second base follows it into the merged stack, as one whose source is the first base already did: Mystical Inkcaster's end-of-turn "banish them" (Rust queues it with the played character as its source) and the second base's own end-of-turn abilities (Mickey Mouse - Best in Town's HOT DOG!, Minnie Mouse - Urban Visionary's ALL BY DESIGN) act on the stack in either base order, as in Python. In Rust these read their own card, so they are under B29's switch: a `lim_abs` row lets reading (b) find the card covered.

### The switch (B29): one place per engine

- **Rust:** crates/engine/src/lab_exec.rs `stack_read()` (true reads (a)). Its readers: `live_src_with`, through `live_src` (every "this card / this character" read of a resolving ability), `hist_count` (the history counts), and since unit a52_one_challenger `one_challenger_blocks_with` (Prince Charming - Protector of the Realm's PROTECTIVE PRESENCE: is a stack shifted onto the character that challenged still that character; with (b), only the physical card that challenged, still on top, `Hist::name`; known issue A52).
- **Python:** expressions.py `SHIFTED_ONTO_SOURCE_IS_STACK` (True reads (a)). Its readers: `own_card` (every read of a resolving ability's own card), `history_source_rows` (the history counts), and since unit a52_one_challenger static_rules.py `challenged_this_turn` (the same PROTECTIVE PRESENCE question).
- A ruling for (b) flips these two values, one per engine. Tests check the flip (and for PROTECTIVE PRESENCE, crates/engine/tests/fix_a52_one_challenger.rs `reading_b_asks_for_the_physical_card_that_challenged` and `a_duo_or_combo_stack_is_the_challenger_in_either_base_order` through `test_one_challenger_blocks_with`, test_static_rules.py `test_a52_*`): rules_tests/test_b29_this_character_stack.py `test_one_switch_flips_every_own_card_read` (14 reads under either value) and crates/engine/tests/fix_d05_part3_d16.rs `d05_3_stack_read_is_live_srcs_switch_too`; unit second_base_follow ran its sequences with `stack_read()` false in both base orders.
- **Not under the switch:**
  - B26's "them": a ruling for (b) changes Rust `event_subject` and Python `event_subject_uid` instead. PROTECTIVE PRESENCE reads the character a past event named, which is B26's shape as much as B29's; it is under B29's switch, so a ruling that splits the two questions must revisit it.
  - Python's Mystical Inkcaster banish names the played character by uid (`ref_uid`, through uid_aliases), outside `own_card`; whether a flip should reach it there was not checked.
  - Latent: "if / while this item is in play" after a Shift onto an item (Python ends it, Rust's `while_slot` lasts; only Potato Shift covers an item; B29), and Rust's Vanish delayed banish, which compares the slot's card id and so reads (b) (no Core card has Vanish; known issue D27).

### The discovery runner

It flags decks that hold the cards these questions name, since a line that depends on an open question can't be a verified discovery: for B29, a deck holding one of its census's enablers (Rapunzel & Flynn Rider - Unlikely Pair, Syndrome - Out for Revenge, or Metamorphosis with Lady Tremaine - Sinister Socialite or Prophetic Vision) and one of its affected cards; for B26, the cards in its entry.

### Related open questions

- **B30**, two halves. (1) Is entering play with damage "taking damage" (1.9.3)? Observable in Core: Marie - Caught in the Act after Let's Get Dangerous plays an opposing Mulan - Injured Soldier. Both engines say no, the status quo. (2) The kill credit (1.8.1.4) for damage from an "enters play with damage" static or paid as an activated ability's cost: main's behaviour, no credit, kept; the credit is unobservable in Core under either B22 reading. The 2026-11-21 official-source check answers neither half (section 28).
- **B31** (the source of a floating ability created by a Duo or Combo Shift's second base): not aligned this round; Python reads the stack, Rust splits by slot order; no Core effect.

## 27. A loop of free moves stops after one pass (rule 6.1.10; known issue A54)

Found on 2026-11-21 in an evaluation game of the AlphaZero-style planner (planner/runs/az-scale-20261120/cont/results.md, game 15920000498): an exerted Tuk Tuk - Lively Partner moved between two copies of Carl's House - Flying High 2,918 times in one turn, until the game's ply limit. In that run's 608,000 self-play games, 68 ended the same way (Carl's House 28, Ring of Stones 28, Pizza Planet 10, both of the first two 2), and 29 more held 50 to 2,441 free moves in a row.

### The cards

In Core a move is free, its total move cost 0 (4.7.3.3), in three ways:

| Card | Why the move there is free |
|---|---|
| Carl's House - Flying High | printed move cost 0 |
| Ring of Stones - Place of Legends | FOLLOW YOUR FATE: "Your exerted characters can move here for free." |
| Pizza Planet - Spaceport | YOU ARE CLEAR TO ENTER: "Your Toy characters can move here for free." |

With two such locations, two copies or two of these cards, characters can move between them without end. Map of Treasure Planet's SHOW THE WAY, rule 6.1.10's own example, has no Core program. Raksha - Fearless Mother's ON PATROL makes no loop: it is once per turn, and it isn't used on a move that is already free (section 16). Goofy - Set for Adventure's FAMILY VACATION ("Once during your turn, whenever this character moves to a location, you may move one of your other characters to that location for free. If you do, draw a card.") triggers on such moves; when the other character is already there it does nothing (4.7.2) and stays unused (6.1.1, 6.1.13.2), so it can trigger on every pass.

### The rules

- 4.1.1: "All turn actions can be taken any number of times by the active player, except for inking a card." Each move is legal; 4.7.2 only stops a move to the location the character is already at.
- 6.1.10: "Sometimes a combination of abilities can be repeated indefinitely, called a 'loop.' [...] the player who maintains the loop proposes a specific number of iterations. The game is considered to proceed immediately through those iterations without the player performing each one. Then the game continues, and a new action must be taken." Its example is this loop, two locations whose move cost of 1 Map of Treasure Planet lowers to 0, and it ends: "The player must then make a different game decision."

**Decision:** a free move is not offered when the same move (the same character to the same location) was already made this turn from this position. Made again, it would begin the second pass of a loop that has already gone around once, and after a loop's passes "a new action must be taken": the same move from the same position is not a new action.

- **A position** here is what every player can see, with hidden cards (hands, decks, inkwells, facedown cards under permanents) counted only by number (facedown cards a Temporary return leaves in the Play zone are still named, harmlessly: no search copy re-deals them), without this turn's "moved" and "chosen" history rows, and without the discard trips of cards in a hand. No Core program reads "moved" or "chosen" rows once the move is over: they are read only as each happens, by triggered abilities. Of the rows read later, by history counts (played, banished, discard_entered, quested, healed, challenges, under_put, damage), other "history" conditions and values (banished_in_challenge, discard_left, discarded, gain_drop) and ordinals (played, sung, draw, moved), a move adds only "moved", read by Vine Entrance - Ominous Passageway's first-time ordinal, and its move cost is 1, so no free move goes there. Without the "chosen" rows, Goofy's FAMILY VACATION made every pass a new position (found by the review). Hidden cards count by number because a search copy re-deals them (Rust view.rs `determinize` and the planner's `search_redeal_with`, Python planner/pilot.py `determinize`) and must offer the moves the game offers; in Core no move or move trigger changes a hidden card without a change everyone sees (a draw changes a hand's size, a discard the discard pile).
- **A move that changes the position is not a repeat**, so later moves are offered again: a once-per-turn move trigger the first time (Ring of Stones' PART THE VEIL gains its lore on the first move to each copy), or any other action in between.
- **What the limit costs a player:** a position reachable only through a move already made from the same position this turn. A move that only closes a loop's first pass is offered: in the review's walk (three characters at the first of two houses), every free move is still offered after six moves to new placements, and a placement never visited is reached.
- **How many free moves a turn can hold:** each move from each position at most once, so the turn's free moves always end, within (placements) x (free moves from each). The 3-character, 2-house random walks in the tests stop within 30 moves; with 4 characters and 4 copies of Carl's House, random walks averaged about 2,800 (the review's measure). A rule that refused moves merely closing a first pass would bound that far lower, but it would also refuse moves 6.1.10 allows (a second review round found the walk above), so pointless wandering is left to the players' strategy: known issue G08.

### What each engine does

- Rust game.rs: `free_moves` holds this turn's free moves (`FreeMove`: the position as `loop_parts` gives it, the character's slot and the location's slot) and is emptied as each turn starts. `do_move` notes a move whose total cost is 0 and that uses no discount, before it changes the position. `legal_moves` leaves out a move `free_move_refused` finds. `loop_parts` gives the position as two parts: `base`, a hash of the players and the slots (hidden cards by number, every slot's location left out), `occupied` and `position_rest(false)` (lab_exec.rs `trail_key(false)`: no "moved" or "chosen" rows; no `trip_key`); and `at_part`, where the characters are, a sum of one term per slot (`at_mix`). `at_part` is cheap, so `base` is worked out only when a recorded free move is this move with the characters placed as they are now. `fingerprint` adds `free_moves` only when there are any, so every other position keeps its fingerprint. Noting a free move costs about 9 µs (a quest about 1.4 µs).
- Python engine.py: `State.free_moves` holds [base (a 32-character hash), at (sorted [uid, location] pairs), character uid, location uid] and is emptied as each turn starts. `State.loop_parts` is `key` with the same parts left out. `_legal_actions` leaves out a move `free_move_refused` finds, checking `s.free_moves` first, and `step`'s 'move' branch notes the move.

### Status

- **Implemented in both engines** (unit loop_6110). The first version left out only "moved" rows; its review found Goofy - Set for Adventure's loop (the "chosen" rows), and that a `determinize` copy changed the hand trips' serials. A second version also refused moves that only closed a first pass; its review found the walk above, and that part was dropped.
- Tests: Rust crates/engine/tests/fix_loop_6110.rs (the found game's Carl's House loop; the review's three-character walk; every turn's free moves end; Goofy's FAMILY VACATION; a new action and the next turn offer the move again; Ring of Stones' lore; Pizza Planet; paid moves are not limited; the Raksha discount path; re-dealt copies from both players' views). Python test_movement_rules.py `test_6_1_10_*` (the same cases except Pizza Planet, the Raksha path and the random walks; the re-deal as planner/pilot.py does it).
- A position loaded from outside the engine (the guest protocol's position loader) starts its turn with no free moves noted, so after a refused move its rebuilt position offers the move again: known issue E18.
- Section 1's "Rule 6.1.10 (loops) is never reached" is about abilities whose cost can't be paid. Free moves are this section.

## 28. Official-source check, 2026-11-21: no new rulings

Not a decision. On 2026-11-21 the fifteen open questions B02-B06, B08, B19, B20, B22, B23, B25-B27, B29 and B30 were checked against the publisher's current sources (output/analysis/official-resolution-20261121; the sources are pinned in the lab's references/official-sources-2026-11-21). No source found answers any of the fifteen as asked. No engine behaviour changed, and each known issue's status now records what the check settled and what it left open.

### What was checked

- The English Comprehensive Rules v2.3.0 (effective 2026-10-16): byte-identical to references/rules-2026-10.pdf.
- The official English card gallery (3,558 printings; its additional-information blocks match the pinned 2026-11-14 snapshot), the six English set-note PDFs linked from the Resources page (Fabled through Hyperia City), the release-note articles, the First Chapter notes, the support FAQ and the Lore Guide.
- Takara Tomy's Japanese card Q&A (all 20 pages, 389 entries), its general FAQ and the Japanese rules. They are supporting evidence only: 1.1.4 makes the English rules and rulings the official versions.
- Not reached: the official Discord's history (behind a sign-in) and the companion app. An answer missing from these sources is not proof that no ruling exists.

### Older statements that the current rules replace (1.1.5)

The live gallery still carries an older Mickey Mouse - Trumpeter answer on free Shift that conflicts with 6.1.7; the First Chapter notes carry superseded free-Shift and empty-deck answers; Winterspell's older Mickey Mouse - Bob Cratchit answer describes a faceup move where the current gallery text says facedown. None of them is used against the current rules or card text. An undated answer is not set aside merely for being undated (Mother Gothel - Withered and Wicked's, B30).

### What changed in the known issues

- **B05:** its premise, that the two grants end together, is not established. The current behaviour has a general-rule derivation (3.4.1.2 ends "this turn" before 3.4.2 ends the turn) with one bridge no official text supplies.
- **B08:** narrowed to the actual residual, a copy that enters during the same resolution after another copy declined. The Rapunzel - Ready for Adventure answer settles copies that exist together, so it doesn't certify Rust's once-per-resolution offer.
- **B30:** split into its observable half (1.9.3, Marie - Caught in the Act) and its unobservable half (the 1.8.1.4 credit).
- Every one of the fifteen keeps its label: the current behaviour is an interim reading (B26, B29, B30), a provisional one (B06), a derivation (B05, B27), or the reading the engines already had (the rest; in B08 the engines still differ, in a case no Core card reaches). Engine agreement, or a test that pins the behaviour, doesn't make it a ruling.

### Questions for the publisher

output/analysis/official-resolution-20261121/publisher-questions.txt holds one precise question for each of the fifteen. Nothing has been sent.
