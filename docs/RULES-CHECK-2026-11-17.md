# Rules check: every recorded rules disagreement, against the official rules

## Status at checkpoint 2 (main a213a83, November 18, 2026)

This check was written at checkpoint 1 (main 9dcbeed, docs d51421e). Since then main has taken 19 commits, b9707ce to a213a83: the B1-B3 fixes, the record of rules decision 1, and the squash merges of the 17 fix branches. Each commit message records the rules, conflicts, tests and corpus numbers behind it. The statuses below are for a213a83. Items whose own text had fallen out of date now end with a "Status at checkpoint 2" line; the others already say what the merges did. The rules decisions are in docs/RULES-DECISIONS.md: checkpoint 2's decision 1 is its section 1, decisions 2 to 10 are its sections 6 to 14, and the three questions the docs correction found decided by the rules text are its sections 15 to 17.

- **Decided at checkpoint 2.**
  - B4: decision 10 (RULES-DECISIONS §14). Putting 0 cards on the bottom is not doing [A], so nothing is drawn. Not implemented: both engines draw 1.
  - B5, B5a, B5b: resolved by the official Prophetic Vision ruling (decision 6, §10). A declined "may" takes the "Otherwise" branch, as both engines already do for these three cards. Not implemented for Abby Park - Intense Fan and the five cards like it, or for Charles Muntz - Obsessive Explorer's top-or-bottom choice.
  - B17: decision 7 (§11). Both combatants banished by one game state check leave play together, as both engines do since 02df882. The pinning test `b17_open_question_an_attacker_banished_with_its_victim_sees_its_own_kill` and a comment in game.rs `game_state_check` still say "open".
  - Also decided, with no item here: Graveyard of Christmas Future with nothing under it is not banished (decision 2, §6; not implemented); Morgana Macawber - Reformed Spellcaster gives damage too (decision 3, §7; implemented); a "choose one" mode that can be done in part can be chosen (decision 4, §8; not implemented for Mamá Imelda - No-Nonsense Ancestor); B14's amount dealt is the total after modifiers (decision 5, §9; implemented since 2204038); "pay 2 ⬡ or less" counts the ink paid (decision 8, §12; implemented, with a Rust gap for an action played for free from a reveal).
- **Decided by the rules text at the docs correction** (the docs-only commit after the checkpoint 2 docs commit, 583c5ec). None is implemented yet.
  - B25's last bullet, Boost with an empty deck (§15). Boost's [A] is an ink payment, payable with an empty deck (decision 1). Once it is paid, "the ability is activated" (4.4.4) and does as much as it can (1.2.3), which puts nothing under. That effect didn't happen, so Boost isn't fully resolved (6.1.1) and its once isn't used up (6.1.13.2). Rust doesn't offer it; Python spends the once.
  - B6, Raksha - Fearless Mother's discount on a move that is already free (§16). Payment modifiers "affect only the amount paid" (1.5.4), so on a move that costs 0 the discount resolved with no effect and her once isn't used up (6.1.1, 6.1.13.2). Both engines spend it.
  - Whether a character given an amount by I'm Never Not by Your Side is "chosen" (f5a0d64's message; §17). It isn't: "any number of your characters" is a selection, not a choice (the glossary entry "requirement"; 6.1.3.1 and its Example A; 8.15.2). Rule 1.7.3 says when choices are made, not which picks are choices. Both engines record it as chosen, so Tod - Knows All the Tricks readies; the fix is on unmerged audit-chosen-records.
  - The empty inkwell, decision 9 (§13). "All cards in your inkwell are exerted" is true when the inkwell has no card: a condition is checked against the game state (the glossary entry "condition", 6.1.15), an ink card is ready or exerted (5.1.2.4), and the rules' own "all" conditions hold when there is nothing to check (4.5.3, 3.2.3.2, 4.6.7). Python reads it so; Rust doesn't, and its fix is on unmerged audit-condition-checks.
- **Decided by the rules during the merges, and implemented in both engines:** B25 (decision 1, 6fddf00), B16 (RULES-DECISIONS §2), B30 (both engines already followed it), B33 (§5) and the main case of B34.
- **Fixed by the merges** (Rust now follows the rules; where Python broke them, both engines): B1, B2, B3 (b9707ce); B20 (103af34); B9, B26, B27 and B28 (4b385be; B28's event origin 568a2ed); B11 (a213a83); B13 and B15's choice (0c786d6); B14 (2204038, 0c786d6); B16 and B19 (3d2ff53); B17 (02df882); B18, B23 and B34's main case (36368d3); B21 (80feb23); B24 (568a2ed); B31 (9c499f0); B33 (8d81a3a); B35 (9a6b7fb); B36's main order (b96b0e9). B8 and B10 were already fixed in checkpoint 1's build: since 103af34 B8's check runs after every effect (B20), and a213a83 corrected B10's line, which had said "differs" though a3d465f had fixed it. A5's note on Pongo - Determined Father and Rapunzel - Escaping the Tower is reversed by decision 1.
- **Open: the rules text doesn't decide it.** The texts on each side are in the item. B15's other question (is the replacement effect not chosen used up?); B20a (who orders a stack put on a deck without "in any order"); B29 (is "can't gain" checked at the grant, or for as long as the grant lasts?); B34 (a), (b) and (c) (in (c) the engines differ); B36's waiting referee rows and B37 (no Core card can show either). Also open, with no numbered item here: two opposing John Smith - Undaunted Protector and an "up to N" choice (568a2ed's message); and a declined first "you may reveal the top card" (audit_tests/README.md). docs/KNOWN-ISSUES-2026-11-18.md (b) lists every open question of checkpoint 2 with the texts on each side (its B01 to B13; B09 is not used). The four questions decided at the docs correction are its card issues A27 (B25's last bullet), A28 (B6), A44 (I'm Never Not by Your Side) and A45 (the empty inkwell).
- **Rust gaps, not rules questions:** B14's The Leviathan - Guardian of Atlantis; B32 (Firefly Swarm; it needs physical card identity outside play); B38 (Sing Together beyond 512 groups); B27's Sulley & Boo - Scare Buddies, matched by card (RULES-DECISIONS §3); decision 8's free action from a reveal (§12).
- **Unchanged since checkpoint 1:** the other A items, the C items, B7, B12 and B22.
- **Corrections at checkpoint 2:** B34's last bullet, on Adventurous, was wrong; rule 8.16 makes it a keyword. B34 (a) called the Hyperia City release notes' Ancestral Guitar FAQ "outside the rules document"; rule 1.1.4 makes official rulings part of the rules, and what is true is that those notes are not pinned in references/ (see B34).

> Copied into the project on 2026-11-17 from the checkpoint's rules check. Since then Alex has ruled that the official rules govern wherever the Python engine differs. B1–B3 below are fixed in both engines in the commit after `9dcbeed`, together with Alex's ink rule (an ability whose cost, or whose first step, is an ink payment can't be used unless the payment can be made in full: 1.5.3, 6.1.5, 6.1.4.1). B25 (added November 18) is decided by the rules: see docs/RULES-DECISIONS.md. B5b and B26 to B28 were added November 18 (play-from-zones). B17 (updated November 18) is fixed in both engines (challenge-banish-listeners); the one question it left open (rule 1.8.4) is decided at checkpoint 2 (rules decision 7). B29 (added November 18, keywords-and-challenge-damage) is open: the text doesn't settle it. B13, B14 and B15 are updated for keywords-and-challenge-damage. B30 (added November 18, tail-play) is decided by the rules' definitions; both engines already follow it. B31 is a Rust gap fixed on tail-play; B32 is a Rust gap left open (it needs physical card identity). B33 (added November 18, tail-other) is decided by the rules too and fixed in both engines (RULES-DECISIONS.md §5). B34 (added November 18, timed-grants-and-legality) is rule 8.1.2 against "during your turn" statics: its main case is decided by the rules and fixed in both engines; its three open cases are set out there. B35 to B37 (added November 18, end-of-turn-and-bag) record Angela - Night Warrior's ETERNAL NIGHT and STONE BY DAY, the order of the end and the start of a turn (with one order the texts state differently, which no card can see), and Baymax - Amped Up's offer. B10 and B11 are updated for singing (November 18): both fixed in Rust, B11 with one Python correction. B34 (a) now covers Singer in both engines. B38 (added November 18, singing) is a Rust gap left open: Sing Together groups beyond the 512th. The other items stand as written.

November 17, 2026. Read-only: no engine code was changed. Rule numbers refer to
`references/rules-2026-10.txt`; card text comes from `output/core/cards.json` (quoted only as far as
the question needs; the full text is there). "Python" is the reference engine in this folder; "Rust"
is `engine-rs` at commit `f1219be` (the base `39c735c` plus a tools commit; no engine change since the
base). "Base run" is `planner/runs/lockstep-39c735c` (11,428 games).

## Result

(Checkpoint 1's result, kept as written. The statuses at checkpoint 2 are at the top of this file.)

39 distinct disagreements, after grouping duplicates:

| Verdict | Items |
|---|---|
| Python follows the rules (and the card text) | 33 |
| Python contradicts the rules | 3 (one changes real games; two leave a stray internal record that no current card can see) |
| The rules leave it open | 3 |

The three contradictions (details in B1 to B3):

1. **B1. Once-per-turn abilities are used up even when they resolve with no effect.** Python counts
   the use before it checks a declined "may" or a false "if" (`resolution.py` `_execute`). Rules 6.1.13.2
   and 6.1.1 count a use only when the ability fully resolved. Rust has the same mistake: it counts when the
   ability is put in the bag.
2. **B2. A cost that banishes one of your own cards is recorded as "chosen".** This happens for The Claw
   and Upgraded Chem Purse (`costs.py` `pay_extra_costs` → `record_chosen`), although neither text says
   "chosen". No card in the catalog can see the record today. Rust copies it.
3. **B3. "Exert all …" asks the player for a meaningless target and records it as chosen**
   (`engine.py` `_choices`). The exert itself is correct: every matching character is exerted, Ward included
   (tested). Again, no current card can see the record. Rust has the same placeholder pick.

No guest-match disagreement showed a rules mistake in the referee (13 of 13). Neither of Alex's two
reports was a rules mistake in the engine: both were display problems on the play page.

Separately, the parity notes record 14 places where **Rust** still breaks, fully or partly, a rule that
Python follows (in B9 to B24; each is marked under "Rust now"). They are listed so the engine work can
close them. They are not new findings against Python.

## Sources read

- Guest-match run folders (rules and legal moves only): `planner/runs/guest-grok-v4-20261117`,
  `guest-grok-judge`, `guest-grok2-v4-20261117`, `guest-grok4-v4-20261117`: `REPORT.md`, `summary.json`,
  the `disagreements` notes in `games.jsonl` (530 notes: 13, 101, 190 and 226), the `self_check` lines
  in `guest-stderr-*.log` as summarized by the reports, and `blind_spots.py` with its output (the REPORT
  addendum). Nothing in `grok-guest/` was opened.
- The fix agents' `python_issue`, `other_findings` and `later_divergences` fields: round 1 (16 fix
  results, plus 16 review results), round 2 (16 results). Round 3 has no result lines (stopped early).
- `engine-rs/PARITY.md`, the checkpoint-1 runs `planner/runs/engine-check-1` and `engine-check-3`
  (Rust's legal moves against the referee's on every decision of the 1,428 guest-match games), and the
  base run's `results.jsonl` and `divergences.jsonl`.
- Alex's two reports, as described in the task. `planner/test_play_server.py` records the Horned King
  one.
- Rules sections 1.2, 1.5, 1.7, 1.8, 4.1 to 4.7, 5.4, 5.5, 6.1 to 6.3, 6.5, 6.7.7, 7.1, 7.4, 7.7, 8.5
  to 8.16.

How the guest notes were checked: each distinct note was replayed with the Python engine from the
recorded trace up to the guest's decision. The replay calls `Engine.new_game(decks, seed, start,
mulligans)` and then steps each recorded move index, as `planner/guest_judge.py` `replay` does; no
pilot was loaded. At that decision I read the board, `s.timed` and this turn's history. Two short
scenarios were also run with `Engine.scenario` (B3, A12). Nothing was written to the project.

---

## A. Guest matches: the referee against the guest's engine

The guest's notes are moves its engine thought legal that the referee did not offer (530 notes).
Its self-check lines also list moves the referee offered that its engine lacked. Checkpoint 1 later
compared Rust's legal moves with the referee's on every decision of these games
(`engine-check-3`: 560 differences left). Each remaining difference is history or a timed effect that
a rebuilt position can't show (PARITY.md).

**A1. Chief Powhatan - Protective Leader challenges** (first run, sample game).
- Card: "STANDS HIS GROUND This character can't challenge."
- Rules: 1.2.1, card text over the rules; 1.2.2, a prohibition beats a permission.
- Python: the challenge isn't offered. `engine.py` `legal_actions` drops challenges for a character with a
  "challenge" restriction (`restricted`).
- Rust now: same (no difference in checkpoint 1).
- **Python follows the rules.** The guest's engine was missing the restriction.

**A2. "Play exerted" for cards that enter play exerted**: Flash - Records Specialist (11 notes) and
Priscilla - Efficient Clerk (4 notes, checked in g0078 decision 34).
- Card: "This character enters play exerted." (both cards)
- Rules: 4.3.3. Effects that change how a card enters play are applied as it enters, so the player has no
  choice to make.
- Python: offers one plain play (`exerted: false` marks only an optional choice), and the card enters
  exerted.
- Rust now: same.
- **Python follows the rules.** This was the guest adapter's move encoding.

**A3. Plays without enough ready ink**: Kida - Guardian of the Path (2), Norton Nimnul - Misanthropic
Genius, Max Goof - Karaoke Star, Gosalyn Mallard - Curious Child, Sudden Chill.
- Positions: Norton (cost 3) and Max Goof (cost 3) with 2 ready ink (g0014, decisions 8 and 10).
  Gosalyn (cost 3) with 2 ready ink (g0013 d7). Sudden Chill (cost 2) with 1 ready ink, and no dry ready
  character of cost 2 or more to sing it (g0013 d20; Norton was played that turn).
- Rules: 1.5.3, a cost must be paid in full; 4.3.2.4, ink comes from ready ink or ink drops; 3.2.2.1 and
  1.7.5, only dry characters can exert to sing.
- Python: `engine.py` `payments` and `play_cost` limit plays to ready ink plus drops; `_singers` requires
  a ready, dry character.
- Rust now: same.
- **Python follows the rules.** The guest counted all of its ink as ready.

**A4. Baloo - Delivery Pilot quests and challenges** (40 quest and 5 challenge notes; 63 differences in
checkpoint 1).
- Card: can't quest or challenge "unless you got an ink drop this turn".
- Rules: 6.1.16.1, the effect applies while the "unless" condition is false.
- Python: the restriction is checked against this turn's history.
- Rust now: same in full games. Checkpoint 1 differs only because a rebuilt position has no history.
- **Python follows the rules.**

**A5. Once-per-turn abilities used a second time**: Rapunzel - Escaping the Tower (154), HeiHei - At
the Crosswalk (153), Pongo - Determined Father (50), Angel - Experiment 624 (35).
- Card: "Once during your turn" (Rapunzel, HeiHei, Angel) and "Once per turn" (Pongo).
- Rules: 6.1.13.2, an ability with "once" can happen a single time in its period. Pongo's own
  clarification: each copy can be used once.
- Python: keys each use with `engine.py` `ability_limit_key` (per card instance) in `s.resolved_counts`.
- Rust now: same in full games. Checkpoint 1 still lists 484 of these, all explained by the missing
  history.
- **Python follows the rules.** A related mistake in the engine copy was fixed in Rust (PARITY.md):
  Pongo's "you may pay 2 ⬡ to …" and Rapunzel's "you may discard a card to …" had been treated as costs
  of using the ability. Under 6.1.5.1 and 6.1.4.1 they are paid while the effect resolves, and if they
  can't be paid, nothing happens. Python already did this.
- **Status at checkpoint 2 (a213a83):** the last two sentences above are reversed by rules decision 1
  (docs/RULES-DECISIONS.md §1; b9707ce, recorded in 6fddf00). A "Once during your turn" or "Once per
  turn" ability "you may [A] to [B]" is an activated ability, and [A] is a cost that must be payable in
  full (1.6.1, 1.6.1.2, 1.5.2, 4.4.3.4). Pongo's [A] pays ⬡, which makes it a cost by 6.1.5 as well
  (Alex's ink rule). So Rapunzel can't use hers without a card to discard, and Pongo can't use his
  without 2 ⬡ (Rust `pongo_needs_two_ink_to_use_and_then_is_spent` in activations.rs and
  `pongo_needs_the_ink_to_use_his_ability_and_pays_at_once` in parity.rs, both changed in b9707ce).

**A6. Jasmine - Fearless Princess activated with no card to discard** (12).
- Card: "Choose and discard a card — This character gains Challenger +3 this turn."
- Rules: 4.4.1 and 6.3.1, the part before the dash is the cost; 1.5.3, a cost must be paid in full;
  4.4.3.4.
- Python: the activation is offered only when the discard is payable.
- Rust now: same.
- **Python follows the rules.**

**A7. Next Stop, Olympus played at a discount without its condition** (41).
- Card: "If you have a character with 5 ¤ or more in play, you pay 2 ⬡ less".
- Rules: 6.1.16.2, the effect applies only while the condition is true; 4.3.6, example C, a modifier
  that refers to its own card.
- Python: `engine.py` `play_cost` applies the self `payment_modifier` only when its condition holds.
- Rust now: fixed (PARITY.md: `parse_count_filt` keeps the strength test).
- **Python follows the rules.**

**A8. Quests by characters under John Silver's Reckless**: Goofy - Dancing Superstar (5), Captain
Hook - Conniving Pirate (1), Miriam Mendelsohn - Ticket Holder (1).
- Positions: each character carried a timed `Reckless` row from the opponent in `s.timed` (g0071 d61,
  g0072 d40 and d44). John Silver - Alien Pirate is on the opponent's board, and rule 6.2.6 uses his
  ability as its example. The referee offered only challenges for them.
- Rules: 8.7.2, Reckless means the character can't quest; 8.7.3, the turn can't end while it can
  challenge.
- Python: offers no quest for these characters, only challenges.
- Rust now: same in full games.
- **Python follows the rules.**

**A9. Challenges by characters under a timed "can't challenge"**: Gosalyn Mallard - The Quiverwing Quack
(g0130 d20), Lester the Possum - Park Mascot (g0481 d19 and d24), Mushu - Stealthy Dragon (g0482 d17).
- Positions: each had a `restrictions: {challenge: true}` row in `s.timed`, set by the opponent and
  lasting until the start of the opponent's next turn. Mr. Big - Distribution Magnate is on that board;
  his ICE OUT stops a chosen opposing character from challenging "until the start of your next turn".
- Rules: 6.1.13.3, Until.
- Python: honours the timed row.
- Rust now: same in full games. The guest could not see the row; the protocol gained
  `restricted`/`lasting_effects` that afternoon.
- **Python follows the rules.**

**A10. Powerline - Musical Superstar challenging the turn he was played** (g0061 d26; g0555 d21 and d22).
- Card: he gains Rush this turn "If you've played a song this turn".
- Positions: no song had been played that turn in any of the three.
- Rules: 4.6.4.1 and 1.7.5, a character must have been in play since the turn began; 8.9.1, Rush.
- Python: no Rush, so no challenge.
- Rust now: same.
- **Python follows the rules.**

**A11. Circle of Life and Under the Sea sung with Sing Together** (2 and 2).
- What the guest wanted: one move naming two singers.
- What the referee did: offered `begin_singing` for the same song (g0164 d28, g0441 d46, g0483 d41) and
  then takes the singers one at a time.
- Rules: 8.12.1 and 8.12.2.
- **Not a rules difference.** It is a move encoding. Python follows the rules.

**A12. The referee offered challenges against Jafar - Royal Vizier that the guest's engine lacked**
(most of the 212 challenges).
- Card: "During your turn, this character gains Evasive."
- Rules: 6.1.13.1 uses Triton - Young Prince, which has the same text, to show the Evasive applies only on
  his player's turn; 8.6.1, Evasive.
- Python: the compiled static carries the condition `your_turn`. Checked with a scenario: on the
  opponent's turn `keywords` gives Jafar no Evasive, and a non-Evasive character is offered the challenge.
- Rust now: same.
- **Python follows the rules.**

**A13. The referee offered item activations that the guest's engine lacked**: Absorbing Bloom, Tiny
Tim's Crutch and others (most of the 359 activations).
- Rules: 5.5.4 and 4.4.2, an item's ability can be used during the turn the item is played. 1.7.5 limits
  only characters.
- Python: offers them.
- Rust now: same.
- **Python follows the rules.**

Not checked card by card: the guest's self-check lines (88 plays and 19 quests offered by the referee
that its engine lacked) carry seat indices, not names. Checkpoint 1 covers the same decisions with
names. After its fixes, the referee-side differences left are Baloo (history), The Headless Horseman
(a timed permission) and one Remember Me singing, which I did not examine.

---

## B. Fix agents' notes (parity rounds 1 and 2) and PARITY.md

### Python contradicts the rules

**B1. Once-per-turn abilities are used up when they resolve with no effect.** Round 2's lore-and-apply
note said "the rules leave it open". I read the two rules below as settling it.
- Cards: 42 compiled abilities carry a `limit`. Many are optional or have an "if": The Bitterwood -
  Underground Forest ("Once during your turn, whenever you move a character with 5 ¤ or more here, you
  may draw a card"), Ariel - Ethereal Voice ("… if there's a card under this character, you may draw a
  card"), Abby Park, Ares, Bruno Madrigal - Oasis Oracle, Castle of the Horned King, Goofy - Set for
  Adventure, Jukebox, Lady Tremaine - Scornful Snob, Lenny, The Island of Nomanisan, Tigger - Hunny
  Barbarian, Zootopia - Police Headquarters, Tod - Knows All the Tricks ("Twice"). It also applies to the
  "once" abilities activated as moves (Rapunzel - Escaping the Tower, Angel, HeiHei, Carl's House,
  Goliath - Transformed Warrior).
- Rules:
  - 6.1.13.2: the ability "checks to see if it has fully resolved previously"; if so, it resolves with no
    effect. Its example adds the ability to the bag again and checks it at resolution.
  - 6.1.1: an ability with an effect that "didn't happen or resolved with no effect" isn't fully resolved.
  - 6.1.4: a declined "may" resolves with no effect.
  - 6.2.4: a false "if" means the ability resolves with no effect.
- Python: `resolution.py` `_execute` adds 1 to `s.resolved_counts[ability_limit_key]` before it checks
  the condition and before it honours `choice['skip']`. So a declined or condition-false resolution
  spends the use, and a second trigger that turn does nothing. Its resolution-time check is otherwise
  right.
- Rust now: copies the mistake and adds one of its own.
  - It counts when the ability is put in the bag (`lab_exec.rs` `limit_ok`, called from `maybe_queue`
    and the queue paths), so declined uses are spent as well.
  - It checks the trigger's condition when queuing, where 6.2.4 checks it at resolution. A condition
    that is false then queues nothing and counts nothing (Ariel - Ethereal Voice, Jukebox, HeiHei). For
    the count, that happens to match the rules, but it does not match Python.
- What should change, in both engines: count a use only after the ability has fully resolved. That
  means not when it is declined, not when its "if" is false, and not when its effect can't happen. Rust
  should also put every triggered ability in the bag and check its limit at resolution, as Python does.
- **Status at checkpoint 2 (a213a83):** fixed in both engines (b9707ce). A once-limited ability is used
  up only when it fully resolves, and every triggered ability goes into the bag and checks its limit as
  it resolves.

**B2. A banish-one-of-your-own cost is recorded as "chosen".**
- Cards: The Claw ("⟳, 2 ⬡, Banish one of your characters — …") and Upgraded Chem Purse ("…, Banish one
  of your other items — …"). Lonely Grave and Retro Evolution Device do say "chosen".
- Rules: 1.7.3 and 6.1.3 describe the choices that reference "choose" or "chosen". A cost that doesn't
  say "chosen" is not one.
- Python: `costs.py` `pay_extra_costs` calls `record_chosen` for every banish, exert or damage cost atom
  that isn't on the source itself.
- Effect today: none. The only listener is Tod - Knows All the Tricks ("whenever this character is chosen
  for an action or an item's ability"). The Claw's cost banishes Tod, so his "ready him" does nothing. Ward
  is about opponents, and these costs pick your own cards.
- Rust now: copies it (round 2, returns family) to stay identical.
- What should change: record "chosen" only for costs whose text says chosen. Change both engines
  together.
- **Status at checkpoint 2 (a213a83):** fixed in both engines (b9707ce). A card banished to pay a cost
  is recorded as chosen only when the cost says "chosen" (Lonely Grave, Retro Evolution Device).

**B3. "Exert all …" asks for a target.**
- Cards: Demona - Scourge of the Wyvern Clan ("exert all opposing characters"), Ghostly Tale ("Exert all
  opposing characters with 2 ¤ or less"), Mor'du - Savage Cursed Prince ("exert all your characters not
  named Mor'du").
- Rules: 8.15.2, effects that don't require a choice still affect Ward characters; 6.1.3, choices exist
  only where the effect calls for one.
- The round-1 concern was that, with Ward on every opposing character, Python would skip the exert. A
  scenario disproved it. Demona against a board of only Kaa - Suspicious Serpent (Ward) resolves with
  `no_target`, and Kaa is still exerted; both players still refill to 3 cards. With Kaa and a non-Ward
  character, the player is asked to pick a target, and both are exerted.
- What remains: `engine.py` `_choices` exempts `batch_damage` and `batch_banish` from the target step,
  but not `batch_exert`. So the player picks a meaningless target, and `resolution.py` records it as
  "chosen".
- Effect today: none. Tod's trigger needs an action or an item and his own turn. No catalog card has
  Vanish.
- Rust now: the same placeholder pick (`ensure_target`). `lab_acts_on_all` keeps the full list, so the
  outcome matches.
- What should change: add `batch_exert` to the exemptions in `_choices`, and drop the pick in Rust.
- **Status at checkpoint 2 (a213a83):** fixed in both engines (b9707ce). "Exert all", "deal damage to
  each" and "banish all" ask for no placeholder target.

**B26. Look What You've Done's discard ability was compiled into its action effect** (added November 18).
- Card: "Deal 2 damage to chosen character. During your turn, when you discard this card, you may play
  it from your discard. (You pay all costs.)"
- Rules: 1.6.1 and 1.6.1.1 (a triggered ability looks for its condition), 5.4.3 (actions have effects),
  6.1.12 (some abilities apply only outside the Play zone; Lilo - Escape Artist example B). The second
  sentence is a triggered ability that works from the discard, not a step of the action's effect.
- Python (catalog): `rules_catalog.py` `_sentence_sequence` compiled each sentence as an action step
  and dropped the second one's trigger and listen, so the action's effect ended with "you may play
  it from your discard" (nothing to play) and discarding the card triggered nothing. play_rules.py
  already had the right two programs (`compile_play_rule`, the compound form), but the sentence
  splitter ran first.
- Fixed in both engines: `_sentence_sequence` now declines a sentence whose program has its own
  trigger, and play_rules.py compiles the card into the action (damage) plus the triggered ability
  (discarded, own, during own turn, self, in discard). `output/core/executable-graph.jsonld` and
  `engine-rs/data/executable.min.json` were regenerated; Look What You've Done is the only card whose
  program changed. Tests: test_play_rules.py (two), lockstep_fixes.rs
  `look_what_youve_done_can_be_played_from_the_discard_when_discarded` and
  `discard_zone_abilities_need_their_own_turn`.

**B33. "[A] to deal 2 damage": when Resist is read** (added November 18, tail-other; decided by the
rules, see docs/RULES-DECISIONS.md §5; fixed in both engines).
- Cards: the three users of `discard_for_damage`. Angel - Experiment 624, GOOD AIM: "Once during your
  turn, you may choose and discard a card to deal 2 damage to chosen character" (activated). David
  Xanatos - Steel Clan Leader: "When you play this character, you may choose and discard a card to deal
  2 damage to chosen character" and Sprout - Experiment 509: "… you may choose and discard an Alien
  character card or a location card from your hand. If you do, deal 2 damage to chosen character"
  (triggered). The discard can change Resist: Angel's UNTOUCHABLE and Megavolt - Electrical Menace's
  FORCE FIELD ("While you have no cards in your hand, this character gains Resist +2").
- Rules:
  - Activated: [A] is the cost (1.6.1.2; RULES-DECISIONS.md §1), paid at 4.4.3.4. 4.4.4: "Once the
    total cost is paid, the ability is activated. The active player resolves the effect immediately."
    The damage is calculated as the effect resolves (6.7.2.2), after the discard.
  - Triggered: [A] doesn't pay ⬡, so it is part of the effect (6.1.5), "required as a part of the
    resolving effect" (6.1.5.1). 6.7.2.2: "first make any choices required for the damage, then
    calculate the total amount of damage dealt in the effect's text (see 1.9.4)". 1.9.4.2 applies the
    damage modifiers, and its Example B applies Resist there (8.8.1: "Resist is a damage reduction").
    6.7.2.3 then performs the instructions "in the order written" (the discard), and "If the
    instructions include damage that was calculated in the previous step, all damage is dealt
    simultaneously." The Resist that counts is the one before the discard.
- Python: computed Resist when the target was chosen, before the discard, for all three. Right for the
  triggered two, wrong for Angel: aimed at herself with her last card she took 2 instead of 0.
- Rust: read Resist after the discard for all three. Right for Angel, wrong for the triggered two: David
  Xanatos with one other card in hand, aimed at your own Megavolt, dealt 0 instead of 2.
- Changed in both engines: the damage is calculated after the discard for an activated ability and
  before it otherwise (Python `resolution.py` `discard_for_damage` with `context['activated']`; Rust
  `lab_discard_for_damage` with `Frame::activated` and `calc_damage`). Tests:
  `test_resolution.DiscardForDamageResistChecks`, test_advanced_rules.py
  `test_6_7_2_damage_is_calculated_before_discard_changes_resist` (now a triggered ability; it used to
  pin 2 damage for the activated one) and `test_4_4_activated_discard_cost_is_paid_before_damage_is_calculated`,
  and `discard_for_damage_reads_resist_as_its_ability_kind_requires` (lockstep_fixes.rs).
- **Status at checkpoint 2 (a213a83):** as the tail-other merge (8d81a3a) recorded it: decided by the
  rules' definitions (1.6.1, 1.6.1.2, 1.5.2, 4.4.3.4 and 4.4.4 for the activated ability; 6.1.5, 6.1.5.1,
  6.7.2.2 and 6.7.2.3 for the triggered ones) and fixed in both engines, with no rules question left
  open. "Can't be dealt damage" depends on no hand, so the two moments agree for every Core card.

**B34. Rule 8.1.2 against a static that applies "during your turn"** (added November 18, round 5
review of timed-grants-and-legality; the main case is decided by the rules, three related cases are open).
- Cards: Robin Hood - Unrivaled Archer, Jasmine - Fearless Princess, Jafar - Royal Vizier and Cruella De
  Vil - Fashionable Cruiser ("During your turn, this character gains Evasive"); Judy Hopps - Lead
  Detective ("During your turn, your Detective characters gain Alert and Resist +2"). Timed grants of the
  same keywords: Stand Out, Tod - Playful Kit, You Can Fly!, Dumbo - The Flying Elephant, Hiro Hamada -
  Versatile Inventor ("… gains Evasive until the start of your next turn"); the "this turn" Alert of
  Inkrunner, Angus - Mighty Horse, Minnie Mouse - Ghost Hunter, Pirate Plane, But I'm Much Faster and
  Infra-Pink Ultra Scan Specs.
- Rules:
  - 8.1.2: a keyword without +N doesn't stack. When a card would get the same keyword again, "the
    resolving effect that generates the keyword with the longer duration applies, and the other one ceases
    to exist". Its example calls a printed keyword's duration "indefinite".
  - 6.1.13: "during", "once", "until", "this turn" and "while" are durations. 6.1.13.1: a "during" ability
    applies only within the period named. Its example is Triton - Young Prince's identical "During your
    turn, this character gains Evasive", which doesn't apply on another player's turn.
  - 6.1.13.3: an "until" effect applies up to the moment named. Dodge!'s example keeps the keywords through
    the opponent's turn, until the start of the player's next turn.
  - 6.4.1: a static ability that doesn't specify a duration is active for as long as its card is in play.
    Its example sets a static that "specifies a duration" apart from one that lasts as long as its card
    remains in play.
  - 6.4.2: continuous statics of cards in play "generally" have no duration. 6.4.2.3: they last as long as
    the card generating them is in play.
- Decided by the rules: a "during your turn" static specifies a duration (6.1.13, 6.1.13.1), and 6.4.1
  sets such statics apart from the ones without a duration. So it is not "indefinite": the keyword it gives
  lasts until the current turn ends. A grant "until the start of your next turn" lasts longer (6.1.13.3),
  so it applies. 6.4.2.3 says how long the ability itself exists, not how long the keyword it gives
  applies. 6.4.2 says "generally", and 6.1.13.1 is the specific rule for this wording.
- Python (durations.py `settle_keywords`) put every continuous static whose condition held into
  `permanent`. So Stand Out's Evasive on Robin Hood ceased to exist as it resolved, and on the opponent's
  turn Robin had no Evasive: a character without Evasive could challenge him. Rust copied this in round 5's
  first commit (`settle_keywords`); before it, Rust kept the grant.
- Fixed in both engines. A static whose condition is "during your turn" or "during an opponent's turn"
  gives its keyword until this turn ends. Applied grants that end by then cease to exist; longer ones apply.
  Tests: Rust `rule_8_1_2_a_during_your_turn_static_does_not_end_a_longer_grant`, Python
  `test_applied_rules.DuringStaticChecks`.
- Since the singing merge (November 18), Rust's `settle_keywords` is the one place 8.1.2 is applied, as
  durations.py `settle_keywords` is in Python:
  - It lists Singer with the other non-stacking keywords. A static's Singer counts whatever its number,
    and printed Singer N is "indefinite" like any printed keyword.
  - It also runs after every lab op (`run_lab`), as resolution.py settles after every primitive, not
    only before each game state check.
  - It settles the position loader's rows (`ref_fx`) that aren't tied to a source staying in play, like
    any applied grant (a row ending with this turn or this challenge is a short one). Test
    `rule_8_1_2_a_loaded_timed_grant_ceases_like_an_applied_one`.
- Open: the rules don't decide these, and each engine keeps its behaviour.
  - (a) A "while" static against a timed grant. On one side, 6.1.13 and 6.1.13.5 make "while" a duration
    that ends when its condition turns false, so it has no end to compare with the grant's (8.1.2). On the
    other side, 6.4.1 and 6.4.2.3 can be read as making a static of a card in play last as long as the
    card. Both engines treat these statics like ones without a duration, so the timed grant ceases to
    exist (Python's reading; before round 5 Rust had no 8.1.2 at all and kept the grant). Cards: Tinker
    Bell - Snowflake Collector, Edna Mode - Super Suit Designer, Madam Mim - Bauble Chaser, Sulley -
    Protective Monster, Roo - Hunny Rogue, Ursula - Whisper of Vanessa, Henry J. Waternoose III - Chief
    Executive Officer, Flintheart Glomgold - Scheming Billionaire, Leaning Tower of Cheese-a, Powerline -
    Musical Superstar, Héctor Rivera - Gone to Pieces, Nick Wilde - Providing Backup and Game Preserve -
    Protected Land. "While here": The Beanstalk - Onward and Upward, Carl Fredricksen & Russell - Intrepid
    Explorers. Peter Pan's Shadow - Not Sewn On ("Your other characters with Rush gain Evasive") has no
    duration word (6.4.1), but it applies only while the character has Rush. Pinned: Rust
    `rule_8_1_2_open_a_while_static_still_ends_a_timed_grant`. Python
    `test_shorter_singer_grant_ceases_but_independent_numeric_bonus_remains` pins the same for Singer (it
    cites the Ancestral Guitar FAQ, which is outside the rules document), and so does Rust
    `rule_8_1_2_a_shorter_singer_grant_ceases_and_does_not_come_back`. Until the singing merge (November
    18) Singer was the one keyword where the engines differed here: Rust's `settle_keywords` left Singer
    out, so with Miguel Rivera - Street Musician or Mickey Mouse - Amber Champion ("while" Singer) and
    Ancestral Guitar's Singer "this turn" Rust kept the grant. Now both engines drop it, as for every other
    keyword. The singing review read 6.4.1 and 6.4.2.3 as deciding this case for Singer (a static of a
    card in play lasts as long as that card, so its Singer has the longer duration). But 6.1.13 lists
    "while" among the durations, and 6.4.1 sets a static that specifies a duration apart from one that
    doesn't, which is what B34's decided case rests on. So the texts on both sides stand and the case
    stays open.
    - **Correction at checkpoint 2:** "outside the rules document" above is wrong. Rule 1.1.4: "For the
      purposes of gameplay, the English cards, rules, rulings, and clarifications are the official
      versions." The Ancestral Guitar FAQ of the Hyperia City release notes is such a ruling. What is
      true is that those notes are not pinned in references/ (no network; docs/KNOWN-ISSUES-2026-11-18.md
      H02), so this check can't quote it or say what it decides.
  - (b) Two durations that end together. Judy Hopps - Lead Detective's Alert "during your turn" against a
    "this turn" Alert. 8.1.2 picks "the longer duration" and says nothing when neither is longer. Both
    engines drop the "this turn" grant, as before. This can be seen only if Judy's static stops applying
    to that character during that turn (Judy leaves play, or Chief Bogo - Calling the Shots, whose
    DEPUTIZE made it a Detective, does).
  - (c) A source-bound grant against a timed grant. The Magic Feather and Bunch of Balloons ("While this
    item is in play, that character gains Evasive") with Stand Out on the same character. "While this item
    is in play" is again a "while" duration (6.1.13.5). **The engines differ.** Python's `settle_keywords`
    treats the source-bound row as unending and deletes the timed one, so when GROUNDED returns the
    Feather, the character loses Evasive. Rust's `settle_keywords` ignores source-bound grants (`ref_fx`
    rows with a `while_slot`) and keeps both, so the character keeps Stand Out's Evasive. Unchanged here; a
    game that reaches it shows as a divergence.
- Not governed by 8.1.2: Adventurous is the engines' internal "can't challenge, must quest" marker, not a
  keyword in 8.1.1. Both engines list it among the non-stacking keywords. No card prints it or gives it
  through a static, so this can't be seen today.
  - **Correction at checkpoint 2:** the bullet above is wrong. Rule 8.16 makes Adventurous a keyword
    (8.16.1: "The Adventurous keyword represents two static abilities"), although 8.1.1's list doesn't
    name it. Mickey Mouse - Best in Town prints it, and Nick Wilde - Inquisitive Harbormaster's RESTRICTED
    ROUTE gives it: "Whenever this character quests, you may give chosen character Adventurous until the
    start of your next turn." It has no +N, so 8.1.2 governs it. Both engines already treat it as a
    non-stacking keyword, which is what 8.1.2 asks, so no engine change follows.
- **Status at checkpoint 2 (a213a83):** the main case is decided by the rules and fixed in both engines
  (36368d3; for Singer too since a213a83). (a) and (b) are open, and the engines agree on them. (c) is
  open, and the engines differ.

### The rules leave it open (both engines agree; the current behaviour is kept, with the rule texts on each side)

At checkpoint 2 (a213a83) several items under this heading are decided: B4 (rules decision 10, not
implemented), B5, B5a and B5b (decision 6, the official Prophetic Vision ruling) and B25 (decision 1).
At the docs correction the rules text decides B6 and B25's last bullet (Boost with an empty deck) as
well (RULES-DECISIONS §16 and §15; neither implemented). B29 and B20a stay open. Each item's status
line says which.

**B4. Aladdin & Genie - Mischievous Pals with zero cards.**
- Card: "you may put any number of cards from your hand on the bottom of your deck … If you do, draw that
  number of cards plus 1."
- Python: draws 1 after putting 0 cards on the bottom.
- Rules: 6.1.5.1 requires [A] to be done; "any number" includes 0. Whether putting no cards counts as
  doing it is not settled by the rules.
- Rust: copies. Python's reading is defensible.
- **Status at checkpoint 2 (a213a83): decided by rules decision 10** (docs/RULES-DECISIONS.md §14), so
  the two lines above no longer hold. Putting 0 cards on the bottom moves no card: that effect "resolved
  with no effect" (6.1.1), so [A] wasn't done, and by 6.1.5.1 (Example B: "If the player chooses not to
  do [A] or is unable to do part of [A] for any reason, they don't draw 3 cards as listed in [B]") nothing
  is drawn. It is the same class as Graveyard of Christmas Future with no card under it (decision 2, §6).
  **Not implemented:** both engines draw 1 (Python zone_rules.py `zone_hand_bottom`, Rust lab_reveal.rs
  `lab_hand_bottom`), and Rust `aladdin_and_genie_put_cards_on_the_bottom_and_draw_one_more` and Python
  test_zone_rules.py `test_6_1_3_accepting_zero_cards_differs_from_declining_may` pin the rejected result.

**B5. Fairy Godmother - Magical Benefactor, a character or item the opponent chooses not to play.**
- Card: "If that card is a character or item card, they may play it for free. Otherwise, they put it on
  the bottom of their deck."
- Python: `decline_destination: bottom` also sends a declined character or item to the bottom.
- Open question: "Otherwise" may refer to the card type, in which case a declined card stays on top. No
  rule settles it; the texts on each side are set out under B5a.
- Rust: copies. The current behaviour is kept.
- **Status at checkpoint 2 (a213a83): resolved by the official ruling** (rule 1.1.4; rules decision 6,
  docs/RULES-DECISIONS.md §10). The Attack of the Vine! release notes answer for Prophetic Vision
  (references/attack-of-the-vine-set-notes.txt, lines 1285-1290): "If the revealed card isn't an action
  card or you reveal an action card and choose not to play it, that's when the lore gain and loss occur."
  The lore change is part of the "Otherwise" sentence, so a declined "may" takes the "Otherwise" branch,
  and a declined character or item goes to the bottom: what both engines do. The question is closed.
  The same reading is **not implemented** for Abby Park - Intense Fan, Belle - Reflective Writer, John
  Smith's Compass, Mike Wazowski - Heroic Climber, Monterey Jack - Watchful Ranger and Simba - King in the
  Making: their programs compile the decline as `on_decline: top`, so in both engines a declined card
  stays on top. Nor is it implemented for Charles Muntz - Obsessive Explorer, where a declined Kevin
  stays on top with no choice of the bottom. Known issues (§10).

**B5a. Prophetic Vision, an action card the player chooses not to play** (added November 18).
- Card: "If it's an action card, you may play it for free. Otherwise, put it on the bottom of your
  deck, then each opponent loses 1 lore and you gain 1 lore."
- Python: `on_decline: bottom` and the `otherwise_operations` run for a declined action card too.
- Open question, the same as B5: "Otherwise" may refer to the card type only, in which case a
  declined action card stays on top and nobody's lore changes. The rules never define "Otherwise".
- For the type-only reading: 6.1.4, last sentence: "If an ability or action has multiple effects
  separated by periods, and one of them contains the word 'may,' the choice applies only to that
  specific effect; the others resolve as normal." Declining the "may" then leaves the next sentence
  to its own condition (the card type), which an action card doesn't meet.
- For the decline reading (current behaviour): printed templates where "Otherwise" follows a bare
  "may" and can only mean "if it isn't played": Kristoff's Lute ("You may play it as if it were in
  your hand. Otherwise, put it in your discard.") and Dash Parr - Super Fast ("If you do, you may
  play it. Otherwise, put it into your discard."). The Mufasa - Betrayed Leader example of 1.2.1
  ("If it's a character card, you may play that character for free. Otherwise, put it on the top of
  your deck") shows the same wording without deciding the decline.
- Rust: copies. The current behaviour is kept.
- **Status at checkpoint 2 (a213a83): resolved by the official ruling** (decision 6, §10; see B5). The
  Q&A answers this very case: the lore gain and loss occur when "you reveal an action card and choose
  not to play it". So the decline reading, the current behaviour of both engines, is right, and the
  type-only reading is ruled out.

**B5b. Let's Get Dangerous, a revealed character the player chooses not to play** (added November 18).
- Card: "Each player shuffles their deck and then reveals the top card. Each player who reveals a
  character card may play that character for free. Otherwise, put the revealed cards on the bottom of
  their player's deck."
- Python: `on_decline: bottom` also sends a declined revealed character to the bottom.
- Open question, the same as B5 and B5a, with the same texts on each side (B5a). Rust: copies. The
  current behaviour is kept.
- **Status at checkpoint 2 (a213a83): resolved by the official ruling** (decision 6, §10; see B5). A
  revealed character its player chooses not to play goes to the bottom of that player's deck, as both
  engines already do (Python test_reveal_rules.py `test_lets_get_dangerous_declined_revealed_character_goes_bottom`).

**B6. Raksha - Fearless Mother's discount on a move that is already free.**
- Card: "Once during your turn, you may pay 1 ⬡ less to move this character to a location."
- Python: offers the discount anyway, which spends the once.
- Rules: the "may" (6.1.4) lets the player decline. Whether an unused discount counts as the once is
  open (compare B1).
- Rust: copies. Harmless, because the player can always decline.
- **Status at checkpoint 2 (a213a83): decided by the rules text at the docs correction**
  (docs/RULES-DECISIONS.md §16), so the "open" line above no longer holds. Rule 1.5.4: payment
  modifiers "affect only the amount paid to play a card, not the cost of the card itself", and a move's
  total cost is its move cost "plus any payment modifiers" (4.7.3.3). On a move that already costs 0
  (Carl's House - Flying High) the discount changes nothing, so it "resolved with no effect" (6.1.1):
  ON PATROL isn't fully resolved, and its once isn't used up (6.1.13.2: the ability "checks to see if it
  has fully resolved previously"), as for B1. **Not implemented:** both engines offer the discount on a
  free move as a second, identical move and spend it (Python static_rules.py `move_payment_options`, Rust
  lab_exec.rs `move_payments`), so a player who takes it pays 1 ⬡ more for a later move that turn; that is
  why "harmless" above doesn't hold either. Known issue (KNOWN-ISSUES A28).

**B29. A keyword granted while the card "can't gain" it, after that stops applying** (added November 18,
keywords-and-challenge-damage review; numbered B26 on its branch).
- Cards: Flash - Efficient Clerk ("All characters lose Rush and can't gain Rush") with a Rush grant made
  while he is in play, such as Mystical Inkcaster ("Play a character with cost 5 or less for free. They gain
  Rush. …"), when Flash leaves play during that turn. Buzz Lightyear - Grounded ("This character can't gain
  Evasive") with The Magic Feather has the same question only if his own ability stopped applying while he
  stays in play.
- Python: the keyword is left out when the effect is made (durations.py `add_timed`, play_rules.py
  `rule_restricted(played,'gain_Rush')`; static_rules.py `rule_keywords` for static grants) and does not
  appear later. Rust now does the same (round 5: `lab_cannot_gain` in `grant_kw`, `push_aura`,
  `lab_source_bound` and Mystical Inkcaster's grant). Before round 5 Rust kept the grant, Flash's "lose Rush"
  hid it, and it showed once he left play.
- Rules that support checking when the effect is made:
  - 6.1.13.3, the Dodge! example: "Once the action is finished resolving, the chosen character gains those
    keywords." Gaining is described at one moment.
  - 6.4.2.2: applied static abilities from resolved effects "normally apply an ability or modifier to the
    affected cards on resolution".
  - 1.2.2: an effect that prevents something "supersedes rules and other effects that allow it to happen".
    At that moment the gain is prevented.
- Rules that support checking for as long as the effect lasts:
  - 6.1.13.4: a "this turn" effect "applies from the moment it's generated until" the End-of-Turn Phase; 6.4.1:
    static abilities "are continuously active for a specific length of time".
  - 6.6.1.1: "A modifier applies to a card continuously".
  - 6.4.2.3: when a card generating a static ability leaves play, "its effect ends as soon as the card is
    removed from the Play zone"; 6.1.13.5: an ability whose condition is false "doesn't apply".
- No rule defines "gain" or "can't gain" for keywords, so the text doesn't settle which moment counts. Both
  engines keep the grant-time reading; `inkcaster_gives_no_rush_while_it_cant_be_gained` pins it as current
  behaviour.
- **Status at checkpoint 2 (a213a83): open.** The texts on each side are as the keywords-and-challenge-damage
  merge (0c786d6) wrote them, above. Both engines check "can't gain" when the grant is made.

**B25. A costless "Once during your turn, you may [A] …" ability whose [A] can't be done** (added
November 18; decided by the rules, see docs/RULES-DECISIONS.md).
- Cards: Angel - Experiment 624 ("you may choose and discard a card to deal 2 damage to chosen
  character"), Goliath - Transformed Warrior ("you may choose and discard a card. If you do, move up to
  2 damage …"), Rapunzel - Escaping the Tower ("you may discard a card to give this character …"), Carl's
  House - Flying High ("you may move chosen character from here to another location for free. If you do,
  gain 1 lore."). HeiHei - At the Crosswalk has the same question when he is at a location and there is
  no other one to move to.
- Not settled by Alex's ink rule: their [A] doesn't pay ⬡, so 6.1.5 ("If [A] instructs a player to pay
  ⬡, [A] is considered a cost rather than an effect") doesn't make it a cost.
- **Decided by the rules.** These are activated abilities: 1.6.1 lists every kind of ability, and they are not
  triggered, static, replacement effects or keywords. An activated ability has "a cost and an effect that occurs if
  that cost is paid" (1.6.1.2), and a cost "must be paid in order to use the ability" (1.5.2) and "in full"
  (4.4.3.4). So [A] must be payable, whatever it is, for the ability to be used. Both engines offer each ability
  only while [A] can be done. Tests pin it in both engines: `four_abilities_need_their_cost_payable_to_be_used`,
  and the Rapunzel and HeiHei tests.
- The two lists of arguments below were written while this was thought open. The ones for allowing the use rest
  on 6.1.5 (sequential effects) and 8.4.1 (Boost). Those rules govern resolving effects and the Boost keyword, not
  whether an activated ability can be used, so they do not decide it.
- Rules that support allowing the use when [A] can't be done:
  - These abilities have no "[Cost] — [Effect]" (6.3.1, 4.4.1). 8.4.1 describes the same shape (Boost)
    as "a sequential effect" that a player "can choose to resolve … any time they could use an
    activated ability"; nothing in 4.4.3 asks that the effect be possible before it is used.
  - 6.1.5.1: "[A] is required as a part of the resolving effect … If [A] can't be completely performed,
    the effect can't continue in sequence." Its Example B covers a player "unable to do part of [A] for
    any reason": the ability resolves and [B] doesn't happen.
  - 6.1.4, 6.1.4.1: the "may" is chosen as the effect resolves; a cost that can't be paid counts as
    choosing not to pay it. 1.7.7: "If no legal choices exist, then the effect resolves with no
    effect." 1.2.3 and 6.1.2: do as much as possible.
- Rules that support not offering it:
  - 1.7.6: "If a player attempts a game action they couldn't perform … it's an illegal action", if using
    the ability counts as an action that can't be performed when its first step can't.
  - 1.5.3 and 4.4.3.4 (costs must be paid in full) and 8.4.1's Boost shape, applied by analogy: by
    their own terms they reach only an [A] that pays ⬡.
- How activation, the sequential effect, "once" and loops combine if the use is allowed: the use
  resolves with no effect (6.1.5.1, 1.7.7), so the ability isn't fully resolved (6.1.1) and its "once"
  isn't used up (6.1.13.2: it "checks to see if it has fully resolved previously"). It can be used
  again at once, without end. That is a loop (6.1.10): the player names a number of iterations, the game
  goes through them, and "a new action must be taken". No iteration changes the game, and no Core card
  reacts to these uses (the only "whenever you use" trigger, Donald Duck - Fred Honeywell, is about
  Boost), so the positions a game can reach are the same either way. An engine that offers the use
  must stop the repetition itself, as 6.1.10 requires.
- A related difference, also open and unchanged: Boost with an empty deck. Python offers it (the ink
  can be paid, the card can't be put under); Rust doesn't (`legal_boosts`). It needs a player with an
  empty deck, so it is rare; a game that reaches it shows as an options divergence in lockstep.
- **Status at checkpoint 2 (a213a83):** decided by the rules (rules decision 1, docs/RULES-DECISIONS.md
  §1; recorded in 6fddf00) and implemented in both engines. The Boost difference in the bullet above is
  decided by the rules text too, at the docs correction (§15), so "also open" there no longer holds.
  Boost's [A] is an ink payment, payable with an empty deck (decision 1). Once the cost is paid, "the
  ability is activated" (4.4.4), and the player "does as much as possible" (1.2.3): nothing is put under.
  That effect didn't happen, so Boost isn't fully resolved (6.1.1) and its once isn't used up (6.1.13.2),
  as in §1's "Once per turn, after the cost is paid". **Not implemented:** Rust doesn't offer Boost with an
  empty deck (game.rs `legal_boosts`), and Python offers it but spends the once (engine.py `b.boosted`).
  Known issue (KNOWN-ISSUES A27).

**B20a. The order of a stack put on a deck when the text doesn't say "in any order"** (added
November 18, zone-moves).
- Cards: Above the Crowd and Shere Khan - Ruthless Entrepreneur ("Put chosen opposing character with
  3 ¤ or less on the bottom of their player's deck"), Do You Want to Build A Snowman? ("NO! They choose
  a character of theirs and put that card on the bottom of their deck"), The Family Scattered ("puts one
  on the bottom of their deck, and puts one on the top of their deck"), Hades - Looking for a Deal
  ("unless that character's player puts that card on the bottom of their deck"), Kevin - Flightless Bird
  ("put this card on the top of your deck"). The question arises only when the card is the top of a
  stack (a shifted character, or a card with cards put under it).
- What the rules settle: the whole stack goes to the same zone as the top card, and the cards under it
  take its state there (5.1.1.7, 8.10.7, and the glossary entries "in a stack" and "stack": "If the top
  card in a stack moves to a specific zone, all cards under that card move to the same zone"). None of
  that text says in what order the cards enter the deck, or who decides it.
- For a free order: 7.2.3 and 7.2.3.1 let the player order and mix the cards, but by their own terms
  only for cards added "in any order" (Under the Sea; its example: "The player can freely order and mix
  the individual stacks of cards around before placing them on the bottom of the deck").
- For a fixed order: nothing explicit. 7.2.2 ("Players can't look at or change the order of cards in
  their decks") is about cards already in the deck, and no rule says a stack keeps its order when it
  moves.
- Python: the card's player orders the stack (`resolution.py` `bottom_deck`/`top_deck` and
  `order_limbo`; The Family Scattered and Hades go through them; Kevin through `zone_source_move`).
- Rust now: the same. `lab_bottom_deck` (Above the Crowd, Shere Khan; since round 5,
  under-pile-and-last-known) and, since round 5 (zone-moves), The Family Scattered, Hades' `CR_BOTTOM`,
  Under the Sea and the bottom destination of `zone_permanent_choice` ask the card's player for the
  order one position at a time, with the stage Kevin's `zone_source_move` uses (`ZS_ORDER`,
  `dk_order_pick`). Before round 5, Rust kept the stack's order for all but Kevin. Tests:
  `r5_a_stack_put_on_the_bottom_is_ordered_by_its_owner`, `a_stack_put_on_the_bottom_is_ordered_by_its_player`,
  `the_family_scattered_lets_a_stacks_player_order_it`, `hades_lets_a_stacks_player_order_it`.
- Also weighed (under-pile-and-last-known): 7.6.3 gives the player the order of cards entering a
  discard pile together ("their player puts them into the discard pile in any order"); no rule says the
  same for a deck.
- **Status at checkpoint 2 (a213a83): open.** The texts on each side are as the zone-moves merge
  (103af34) wrote them, above. Both engines let the card's player order the stack.

### Python follows the rules

**B7. Motunui - Island Paradise searches only its owner's discard** (zone-transform). Only your own
characters can be at your location (4.7.1). Python follows. Rust: same.

**B8. 20 lore wins at the game state check, not in the middle of an ability.** Grandma Wu - Fierce Red
Panda: "you gain 2 lore and each opponent loses 2 lore" (c07218).
- Rules: 1.8.1 (the check runs after turn actions and after effects resolve); 1.8.5; 7.7.4.3; the 7.7
  bag example A (quest, then the game state check, then the bag).
- Python: `engine.py` `_check`.
- Rust now: fixed. `advance_inner` runs `game_state_check` before `step_bag`. c07218 is identical in
  the base run. (`gain_lore` used to set a `needs_gsc` flag for it; since round 5, zone-moves, the
  check runs every time, as 1.8.1 says, and the flag is gone: B20.)

**B9. An action is in the Play zone while it resolves, and its effect doesn't use the bag.**
- Card: Though I Have to Say Goodbye ("… +1 ¤ this turn for each song card in your discard").
- Rules: 5.4.1.2 ("An effect from an action doesn't enter the bag"), 7.4.1, 7.7.2, and 1.7.2 with its
  Dr. Facilier example: the song's effect resolves before the trigger.
- Python: resolves the action at once through `s.pending`/`resolving_card`, then discards it.
- Rust now: fixed (November 18, play-from-zones).
  - The card waits in the Play zone (`limbo`, a queue as engine.py's `action_queue`) until its effect
    is done (`settle_limbo`, `pop_limbo`). c00414 now passes the song (move 34).
  - The effect no longer enters the bag: `start_limbo` runs it before the bag (6.7.8.1), and with
    the bag empty no player is resolving from it (`bag_player` cleared, engine.py `_check`).
  - An action played while another effect resolves waits behind it (6.7.8, 6.7.8.1); the earlier
    action stays in play until its own effect is done.
  - "Put it on the bottom of your deck instead of into your discard" (Max Goof - Chart Topper, Lady
    Tremaine - Sinister Socialite) is applied when the card leaves play (`Limbo::bottom`).

**B27. "This card", "that character", "it": one particular card** (added November 18).
- Cards: Mother Gothel - Evil as Ever, Rapunzel & Flynn Rider - Unlikely Pair, Look What You've Done,
  The Torn Corner (`instance_event_field`); Widow Tweed - Kindly Soul ("If that character is named Tod,
  you may play him for free", `instance_context_field: recovered_instance`); Tiana - Party Hostess
  ("If you discarded a location card this way, you may play it", `instances_context_field:
  discarded_cards`).
- Rules: 6.1.11 and 6.1.11.1: if the card has changed zones, that part "fails and resolves with no
  effect, even if there are other cards whose full name matches" (the Ursula - Deceiver of All
  example: the second trigger finds "that song" gone and plays nothing).
- Python: card instances (`exact_instance`, `exact_instances`).
- Rust now: fixed. Each card in a discard pile carries a serial (`Game::disc_ser`), kept through
  every move in and out of the pile; a bag item and the resolving ability keep the event card's
  serial, and `pr_exact_ok` plays only that card. The card returned by a `recover` (by its hand
  position) and the cards of the ability's discard choice (by serial) are recorded for the context
  fields. Before, a card id stood for the card: a second trigger played another copy, Widow Tweed
  played a Tod already in the hand after returning Olaf, and Tiana played a location already in the
  discard. Sulley & Boo - Scare Buddies (`instances_event_field: under_instances`, `play_all`) is
  still to do (under-pile-and-last-known); it should use the same serials and `pr_exact_ok`.
- **Status at checkpoint 2 (a213a83):** fixed in Rust (4b385be). Sulley & Boo was then done by
  under-pile-and-last-known (3d2ff53), with one known limitation: Rust matches "those characters" by card,
  not by discard serial, so a copy with the same name could stand in for one that has left the discard
  (docs/RULES-DECISIONS.md §3).

**B28. The Torn Corner: "put into your discard from your deck"** (added November 18).
- Rules: card text; 6.1.12. Python records the deck as the origin of every card a reveal or look puts
  from the deck into the discard (reveal_rules.py `reveal_take`, `reveal_order`, `reveal_place`;
  play_rules.py `playrule_top` declined), as for a mill.
- Rust now: fixed. Only milled cards recorded it, so The Torn Corner didn't trigger when Héctor
  Rivera - Worldwide Sensation's BIG HIT, The Cold Never Bothered Me, a `top_or_discard` placement,
  Kristoff's Lute or Dash Parr - Super Fast put it into the discard. These four paths and the mill now
  use `discard_batch(.., ORIGIN_DECK)` (one batch per Python `_to_discard`, which also announces
  "cards_discard_entered" for Mamá Coco - Visiting the Park); cards discarded from the hand or banished
  from play still don't count.

**B10. A "next action/character" discount is used by a card played with an alternate cost.**
- Rules: 4.3.6, the discount applies to the next card of that type "even if you pay an alternate cost".
- Python: the sing path consumes matching payment modifiers (round-1 dinner-bell note).
- Rust now: fixed (a3d465f; checked again Nov 18). Every sing path ends in `game.rs` `sing_with`, which
  calls `consume_reductions` (and through it `consume_static_payments`) before the singers exert, as
  engine.py `step` does for `sing` and `finish_singing` and play_rules.py `_perform_instruction` does for
  a sung play instruction: a lone singer, Sing Together (`choose_singers` / `sing_group`), and a play
  instruction's sing options (`pr_execute`). A discount created by a singer's exert trigger (Belle -
  Exceptional Writer) is added after that, so it survives for the next action, as in Python.

**B11. "Counts as having +N cost to sing songs" adds to Singer.**
- Cards: Ancestral Guitar ("gains Singer and counts as having +2 cost to sing songs"), Atlantica - Concert
  Hall.
- Rules: 8.11.3, with the Ursula-at-Atlantica example.
- Python: `static_rules.py` `rule_singing_value` adds the bonuses to `max(cost, Singer)`.
- Rust now: fixed (Nov 18). `game.rs` `sing_value` adds the `singing_bonus` rules in play
  (`lab_singing_bonus`: Atlantica), this turn's applied bonuses (`sing_bonus_turn`: Ancestral Guitar) and
  the loaded referee rows' to `max(cost, Singer)`. Ancestral Guitar's "gains Singer" is kept as the
  Singer keyword (its bit in `grant_turn`), so P.J. Pete - Devoted Fan and Speaker Stack count the
  character. Python's continuous-rule keyword filter read that `Singer: 0` as no Singer (engine.py
  `_continuous`: Speaker Stack skipped the character while P.J. Pete's board count counted it); Python
  now tests whether the keyword is there (Nov 18, test `GainedSingerChecks`).
- Rule 8.1.2 (Nov 18, second pass): Singer has no "+N", so it doesn't stack. The Guitar's Singer ceases
  to exist when the character also has Singer printed or from a static ability (Mickey Mouse - Amber
  Champion's FRIENDLY CHORUS, Miguel Rivera - Street Musician's SHARE THE MUSIC), and doesn't come back
  when that static ends; the +2 stays, added to that Singer's number (8.11.3). Python's durations.py
  `settle_keywords` lists Singer among the non-stacking keywords; Rust's `settle_keywords` now does too
  (it left Singer out: B34 (a)). Both Core statics are "while" statics, so this is the B34 (a) case.
  The +2 and the gained Singer both end with the turn (`clear_this_turn`).
- Not stored, because no Core card needs them: a numbered Singer granted by an `apply` operation for
  "this turn" or "until the start of your next turn" (only the keyword bit is kept, without a number),
  and a singing bonus whose duration isn't "this turn" (only `sing_bonus_turn` exists; the
  `grant_long` path and the timed auras keep the Singer bit but no bonus). The only timed Singer grant
  in Core is the Guitar's.

**B12. Sing Together and Singer** (the PARITY.md rules question, settled November 17).
- Rules: 8.11.1, 8.12.1 and 8.12.2. Singer counts toward Sing Together, and one character alone can pay
  it.
- Python and Rust agree, pinned by `sing_together_adds_singing_values` and
  `one_character_alone_can_pay_sing_together`.

**B13. Challenger applies against locations and for the whole challenge.**
- Cards: Pete - Created by the Vine ("Your Floodborn characters gain Challenger +1") challenging The
  Frozen Vine (c07309).
- Rules: 8.5.1 ("While this character is challenging"); 4.6.8 (location challenges follow the normal
  rules); 4.6.4.5 and 4.6.7 (when "while challenging" starts and ends).
- Python: `stat()` adds Challenger to the challenger for the whole challenge.
- Rust now:
  - Against locations: fixed. `challenger_of` counts it for the attacker (then through `combat_strength`,
    now through `strength_of` and `challenge_base`). c07309 passes that point, from 46 to 90 segments.
  - During the challenge: fixed (keywords-and-challenge-damage). `strength_of` adds Challenger while the
    character is the challenger, from the challenge's start (after the exert, 4.6.4.4-4.6.4.5) to its end
    (`finish_challenge`, 4.6.7). c03614 (Elsa - Gloves Off against Wreck-It Ralph - Raging Wrecker) passes;
    pinned by `b13_challenger_counts_for_the_whole_challenge`. `source_stat` (`live_stat`) had added
    Challenger on its own since filters-and-amounts; it now reads `strength_of`, so it is counted once.
  - A combatant that leaves play is out of the challenge (4.6.9): the challenge is kept by slot, and a card
    later put into that slot was taken for the challenger or the one challenged (Challenger, takes-no-damage,
    challenge damage). Fixed: every such read goes through `in_the_challenge` (`is_challenger`,
    `is_challenged`, `challenge_other`), which compares the card's `Perm::seq` with the one the challenge
    recorded (challenge-banish-listeners' mechanism; the branch's own `Challenge::left` bits were folded
    into it at the merge). Pinned by `a_card_put_into_a_combatants_slot_is_not_in_the_challenge`.

**B14. Ward on effect choices.**
- Rules: 8.15.1.
- Python: `engine.py` `targets(chosen=True)`.
- Round 5 (payments): The Robot Queen's damage-payment target (`DPAY_TARGET`, "deal 2 damage to chosen
  character") and Hades - Looking for a Deal's `CR_TARGET` ("choose an opposing character") now offer only
  characters their controller may choose (`lab_choice_targets`), each in one step; both offered an
  opposing Ward character before, and The Robot Queen dealt it the damage.
- Rust now: fixed (round 5, branch fix-ward-and-group-damage, merged after payments and listen-fields).
  Every choice list in `lab_reveal.rs` that Python builds with `targets(chosen=True)` goes through
  `lab_choice_targets` (Ward left out): damage payment, refusal draw, choose-group and player-choose,
  name pair (`RV_NP_CHAR`), put-under (`ZSU_TARGET`) and departed-under (`UD_TARGET`) targets. Where a
  list also applies John Smith's requirement (`filter_required`, `required_group_choices`), Ward comes
  first, as in target_rules.py. `damage_choose_group` (`dg_pool`) is "up to N chosen", leaves out
  opposing Ward and, with `exclude_event_subject`, the event's character. Challenge damage is now
  announced as dealt (`damage_dealt`, rules 1.9.2.1, 4.6.6.2) with Python's row details
  (`note_challenge_dealt`: `by_uid`, origin "challenge", source type Character, the event's `amount`),
  so TWIN BLADES and TRIPLE SHOT trigger; "another"/"other" skips the cards the ability already chose
  (6.1.6, Three Arrows; `Frame::chosen`, filled by `note_chosen` as Python's `record_chosen` fills
  `selected_targets`).
- Banished in a challenge (review fix, both engines): only the challenging and the challenged
  character are in the challenge (4.6.2), and they stay in it until its bag is empty (4.6.7, 4.6.9.1).
  So a combatant banished at any game state check of the challenge, or by an effect, is "banished in a
  challenge" (4.6.9 Example B: Cheshire Cat's ability banishes the challenging Marshmallow, whose
  DURABLE triggers; with Core cards, Kuzco - Temperamental Emperor's NO TOUCHY and Robin Hood -
  Champion of Sherwood's THE GOOD OF OTHERS). A third character an ability banishes during the
  challenge is not. Who banished it is separate: 1.8.1.4 credits the other combatant only for challenge
  damage taken since the last game state check (game.rs `game_state_check`'s killers for
  `banish_together`, Python `remove_batch`'s `attribution`). Both engines already followed 4.6.2/4.6.7
  here when this branch merged (challenge-banish-listeners: `in_the_challenge`, Python `fighting`); the
  branch's own version of the same change was folded into that one.
- The amount dealt (review fix, both engines): the damage a character or effect deals is the total
  after damage modifiers (1.9.4.2-1.9.4.3; 4.6.6.1 "the total amount of damage dealt to each character
  in the challenge", 4.6.6.2 counters "equal to the damage dealt"; 6.7.2.2 "the total amount of damage
  dealt in the effect's text"; 8.8.1: Resist "modifies the amount of damage dealt"), before
  replacements. 1.9.5 only makes damage reduced to 0 still count as dealt ("that damage is reduced to
  0 ... is still considered to 'deal' damage"; the trigger test stays the base). Its example's wording
  "Smash deals 3 damage, but Namaari takes 0" restates Smash's text for that trigger; 1.9.4 Example B,
  the same cards, says Resist "reduces the amount of damage dealt to Namaari by 3 ... modified to 0".
  Mulan - Elite Archer's "the same amount of damage" into a Resist +1 character is 1 less. No other
  Core card reads the amount.
  - **Status at checkpoint 2 (a213a83):** this is rules decision 5 (docs/RULES-DECISIONS.md §9),
    implemented in both engines since 2204038. references/RULES_OPEN_QUESTIONS.md section 1 said the
    opposite ("preserves its dealt amount under 1.9.5"); a dated correction note now follows that
    sentence.
- Settled by the rules, implemented in both engines by keywords-and-challenge-damage (the
  restriction's owner): 4.6.9 Example C says that a character that "takes no damage from the
  challenge" (Rafiki - Mystical Fighter; with Core programs also Beast - Snowfield Troublemaker and
  Mulan - Standing Her Ground) "won't be dealt any damage". Pushing Boundaries' "takes no damage
  while challenging this turn" is the same words over a longer time, so its challenger is dealt no
  damage of any kind while it challenges. (This list used to name Dale - Ready for His Shot too; his
  SPIKE SUIT changes the stat challenge damage is dealt with, B13's `challenge_base`, and is no
  such restriction.) Nothing is dealt to that row: no counters, no "damage_dealt", and no "would be
  dealt damage" replacement applies to it (6.5.3: Rapunzel - Ready for Adventure's barrier is still
  there afterwards). Rust: `challenge_damage` deals the row nothing (`no_challenge_damage`, like
  "can't be dealt damage"), and `replace_damage` makes no damage event for a `damage_immune`
  challenger. Python (a rules correction in the same commit): `_challenge_damage` zeroes the row's
  `dealt_base` with its counters for the `challenge_damage` restriction, and `_continue_damage_batch`
  zeroes `dealt_amount` with `amount` for `_damage_immunity`; both used to zero only the counters,
  so "damage_dealt" was noted and the barrier used up. Pinned by
  `b14_nothing_is_dealt_to_a_character_that_takes_no_damage` and test_batch_rules.py
  `test_4_6_9_example_c_nothing_is_dealt_to_a_character_that_takes_no_damage`.
- "This character's ¤" while challenging includes Challenger (8.5.1, 4.6.7): `source_stat` (already so
  since filters-and-amounts), which the departure snapshot now also uses. Every way of leaving play
  records that snapshot (`remember_departure`; 6.7.7: ¤, ⛉ and ◊), and `source_stat` reads it once the
  source has left play (Python `source_snapshot`); it used to read 0 there.
- Still differs in Rust, not done here (its own task): The Leviathan - Guardian of Atlantis ("banish
  any number of chosen opposing characters with total ¤ 10 or less") is ported as "put damage on every
  match, then banish", with no choice and no Ward (Python `damage_banish_group`). The other items the
  branch listed here were done on main before it merged: John Smith - Undaunted Protector's requirement
  binds every opposing choice, single-target picks note "chosen" (listen-fields), and The Robot Queen
  and Hades - Looking for a Deal choose their target once (payments).

**B15. Two replacement effects on one damage event.**
- Cards: Lilo - Bundled Up ("During each opponent's turn, the first time this character would take damage,
  she takes no damage instead") plus a damage barrier (Rapunzel - Ready for Adventure: "the next time they would
  be dealt damage they take no damage instead").
- Rules: 6.5.3 (a replacement effect must be able to apply to the event "when it would happen"); 6.5.7, the
  player whose card is affected chooses which applies.
- Python: `damage_rules.py` `damage_replacement_options` offers both, for each damage event: `start_damage_batch`
  asks card by card before an operation's counters are placed.
- Rust now: fixed (keywords-and-challenge-damage). When both can apply, `replace_damage` (game.rs) owes the choice, and
  `Pending::Replacement` asks the card's player as soon as the operation or challenge damage step that dealt
  the damage is done, before the next operation runs. The card takes no damage from that event either way,
  but its next damage event meets only the replacement left, so the choice can matter within one effect:
  Windstorm ("Deal 1 damage to each opposing character and location. Then, deal 2 damage to each opposing
  character with Evasive …") hits an Evasive Lilo twice, and the second hit uses the other replacement.
  (Round 5's first version asked once the whole effect was done; the review found that the second hit was
  then prevented too, with one replacement used.) Support announces `support_chosen`, so Rapunzel - Ready
  for Adventure's barrier exists at all (listen-fields made the announcement first, with its details; the
  branch's own copy was dropped at the merge). The barrier lasts until the start of its controller's next
  turn, applies to dealt damage only (challenge or ability, 1.9.2.1; not to a row that is dealt nothing,
  B14), and is used up only when it applies. Lilo's prevention also covers put and moved damage (1.9.3). Pinned by
  `b15_lilo_player_chooses_between_two_damage_replacements` and
  `b15_each_damage_event_meets_the_replacement_left`.
- Open, not settled by the text: is the replacement effect that was not chosen spent by that event? Both
  engines keep it for a later event, and the tests pin that as current behaviour only. It has two forms:
  - The player chose Lilo's prevention. Can the barrier ("the next time they would be dealt damage") still
    apply to the modified event, and if it can't, is its "next time" over?
  - The player chose the barrier. Is Lilo's "first time this character would take damage" over? The
    Winterspell set notes say it applies only the first time she would take damage in each opponent's turn
    and "doesn't apply to damage she would take after that."
- Texts for "it stays for a later event":
  - 6.5.1: replacement effects "wait for the stated condition to occur" and then replace the event; this
    one replaced nothing.
  - 6.5.4: a replaced event "never happens. Instead, a modified event occurs."
  - 6.5.7.3: only "replacement effects that can apply to the modified event" are taken into account next.
    The 6.5.8 example turns the barrier's own "they take no damage instead" into the event "deals no damage
    to Flounder", so after either choice the modified event deals no damage, and neither "would be dealt
    damage" nor "would take damage" describes it.
  - 6.5.8 says that the other instances "cease to exist" only for instances of the same replacement effect;
    6.5.7 says nothing of the kind for different ones.
- Texts for "it is spent":
  - Both card texts name one occasion ("the first time", "the next time … would"), and this event was that
    occasion: it is what let both effects apply (6.5.3, 6.5.7). Lilo's note: the ability "doesn't apply to
    damage she would take after that."
  - 6.5.5: "A replacement effect only has one chance to partially or fully replace an event."
- The reading that ends both would make the choice irrelevant (the card takes no damage either way, and both
  are gone); the reading that keeps the one not chosen is what both engines do.
- **Status at checkpoint 2 (a213a83):** the 6.5.7 choice is fixed in both engines (0c786d6). **Open:** whether
  the replacement effect not chosen is used up by that event. The texts on each side are as the
  keywords-and-challenge-damage merge (0c786d6) wrote them, above. Both engines keep it for a later event.

**B16. Last-known information.**
- Cards: Merlin - Completing His Research ("if he had a card under him, draw 2 cards"), Wreck-It Ralph -
  Raging Wrecker ("… the ¤ he had in play"), and Meeko's `source_exerted` (no game seen).
- Rules: 6.7.7, a card that has left play uses its last known characteristics; the card texts themselves
  refer to the card as it was in play.
- Python: reads the departure snapshot.
- Rust now: differs. It needs the slot to be occupied. c04705, c00040 and c03952 still diverge there.
- Update (November 18, under-pile-and-last-known): decided by the rules, see docs/RULES-DECISIONS.md
  section 2. 6.7.7 lists the characteristics it keeps; exerted, damaged, at a location and the cards under
  a card are states (5.1.1.x), checked when the effect resolves (6.2.4), when a card that left play is no
  character (5.3.1) and has no damage (1.9.6) or stack (5.1.1.7). Merlin's and Goofy's past-tense texts
  (1.2.1) read the state the card had; present-tense reads ("if this character is exerted") are false.
  Python read the snapshot for every source read, present tense too (John Smith - Snow Tracker put into
  the inkwell by Ursula - Deal Maker gained 1 lore): Python contradicted the rules there, corrected in
  both engines. Rust now follows the rules.
- **Status at checkpoint 2 (a213a83):** decided by the rules (docs/RULES-DECISIONS.md §2) and fixed in both
  engines (3d2ff53). The "Rust now: differs" line above is out of date.

**B17. "Banishes another character in a challenge" when both characters are banished; what "banished
in a challenge" covers.**
- Cards: Scar - Created by the Vine, VICTOR'S REWARD; Pluto - Steel Champion, WINNER TAKE ALL; The Sword of
  Hercules, HAND-TO-HAND; Shere Khan - Khan Industries CEO, CORNER THE MARKET; and every "When this character
  is banished in a challenge" ability (Archimedes - Messenger Owl, Robin Hood - Champion of Sherwood, Nibs -
  Lost Boy, …).
- Rules: 1.8.1.4, a character banished by challenge damage "is considered banished by that character";
  7.4.3, cards leaving play together see each other; 4.6.2, "Only the challenging character and the
  character or location being challenged are considered to be in the challenge"; the glossary,
  "challenging/challenged character": both "are considered 'in a challenge' for the duration of the
  challenge"; 4.6.9, example B: Marshmallow - Persistent Guardian, banished by Cheshire Cat - Not All
  There's LOSE SOMETHING? after Cheshire Cat dies to the challenge, is still banished in a challenge
  ("they're still in the challenge") and returns to hand.
- Python: gives the lore (one batch). It counted a character as banished in a challenge only when challenge
  damage banished it (`remove_batch` emitted `banished_in_challenge` only with an attribution), which 4.6.9
  example B contradicts.
- Fixed in both engines (November 18, challenge-banish-listeners):
  - Rust's `game_state_check` banishes everything one check finds together (`banish_together`, as
    `remove_batch`): every departure is announced before any card leaves, and only a combatant dealt
    challenge damage since the last check is banished by the other one (1.8.1.4), the attacker by the
    defender too. "Banish all" effects leave together the same way (7.4.3).
  - Both engines: a character in the challenge that is banished while the challenge goes on (until the
    bag is empty, 4.6.7 and 4.6.9) is banished in a challenge, whatever banished it: an ability (Goofy -
    Emerald Champion's EVEN THE SCORE banishing Archimedes - Messenger Owl, who gets his ink drop) or
    damage counters at a later check (Bellwether - Master Manipulator's VENDETTA banishing Robin Hood -
    Champion of Sherwood, who draws). Only the two combatants (4.6.2): Nibs - Lost Boy, dying at a
    location the challenge banished, is not. The kill credit ("banishes another character in a
    challenge") stays with challenge damage (1.8.1.4).
  - A banishment replaced by the inkwell (Mickey Mouse & Minnie Mouse - Adventuring Duo) is not a
    banishment (6.5.4; the glossary, "banish/banished"): Rust announces it only as leaving play, as Python
    does. The cards under it go into the inkwell with it (5.1.1.7, 8.10.7) and each card is announced
    entering the inkwell (6.5.4, the modified event; Python's `_notify_inkwell`).
- Recorded as an open question until checkpoint 2, and decided there (see the status line at the end of
  this item): when both combatants are banished by one check, do they leave play together? Rule 1.8.4:
  "If multiple conditions are met by a player during a game state check, a
  single game state check occurs and all results occur simultaneously. If multiple conditions are met by
  multiple players during a game state check, a single game state check occurs and each player's results
  occur in turn order."
  - For one batch: the 1.8.1.4 condition is stated of "a character or location", not of a player, and the
    rules' examples say the character meets it ("Flounder has damage equal to or greater than his
    Willpower, meeting the condition in section 1.8.1.4", 1.8.3 examples A and B), so the second sentence
    would order only player conditions (1.8.1.1 to 1.8.1.3: both engines check the active player's lore
    win first). 7.4.3 then has both cards leave together.
  - For turn order: if a character's condition counts as met by its player (otherwise the first sentence,
    "all results occur simultaneously", would almost never apply, since one player rarely meets two of
    1.8.1.1 to 1.8.1.3 at once), the attacker (always the active player's, 4.6.1) is banished first and
    alone, and the defender after it. The attacker's own
    "whenever this character banishes another character in a challenge" abilities would then not trigger
    when both die (Scar's VICTOR'S REWARD for Scar himself, Robin Hood's SKILLED COMBATANT, Tinker Bell -
    Giant Fairy, Nick Wilde - Persistent Investigator as the killer, The Island of Nomanisan "while here"
    after the killer left, The Headless Horseman dying in the challenge). Abilities of cards that stay in
    play (Pluto, The Sword of Hercules, Shere Khan) trigger either way, reading the killer's last-known
    information (6.7.7).
  - Neither text settles whether a character's condition is "met by" its player. Pinned as current
    behaviour, not a rules result: `b17_open_question_an_attacker_banished_with_its_victim_sees_its_own_kill`
    in crates/engine/tests/lockstep_fixes.rs.
- **Status at checkpoint 2 (a213a83): decided** by rules decision 7 (docs/RULES-DECISIONS.md §11), so the
  last sub-bullet above no longer holds. The rules' examples have the character meet the 1.8.1.4
  condition (1.8.3), not its player, and 1.8.4's turn order is for conditions met by players. So one
  check banishes both combatants together, and 7.4.3 lets each see the other leave: the "one batch"
  reading above, which both engines follow (02df882). Known issues, in names and comments only: the
  pinning test above still has "open_question" in its name, doc comment and assert message, and the
  comment in game.rs `game_state_check` still calls the order "open (RULES-CHECK B17)".

**B18. "Chosen character" may be the ability's own card.**
- Card: Donald Duck - Taxi Driver ("When you play this character, chosen character gains Rush this
  turn").
- Rules: 6.1.6, only "another" or "other" excludes the source.
- Python: lets Donald choose himself.
- Rust now: follows the rule; Donald was always offered as his own target. c00582 and c07980 failed
  in the comparison program: `bin/lockstep.rs` kept only the first 8 matching positions per start
  (32 in all), and among positions the summary can't tell apart (which character got Rush) it lost
  Python's.
  Fixed in round 5 (timed-grants-and-legality): the quotas still choose as before, and up to 24
  more matching positions per start that offer the next segment's moves are kept (96 in all).
  Both games now pass.

**B19. A computed discard of 0.**
- Card: Goofy - Ghost of Jacob Marley ("each opponent chooses and discards a card for each card that was
  under him").
- Python: discards 0 when nothing was under him.
- Rust now: contradicts the card text. `lab_exec.rs` `apply_lab` runs `discard_n(who, amount.max(1))`
  for `Discard`/`DiscardPlayer`. (The draw path already keeps a computed 0.)
- Update (November 18, under-pile-and-last-known): fixed; a computed 0 discards nothing.
- **Status at checkpoint 2 (a213a83):** fixed (3d2ff53). The "Rust now: contradicts" line above is out of
  date.

**B20. Returning a character to hand is leaving play.**
- Cards, as named by the round-2 returns agent: Olaf - Helping Hand ("When this character leaves play,
  …"), Gadget Hackwrench - Finder of Lost Parts, Mickey Mouse - Snowboard Ace.
- Rules: 7.4.1 and 7.4.3.
- Python: `remove_batch` fires leaves-play for the hand destination.
- Rust before round 5: differed. `game.rs` `bounce` noted no `EV_LEAVES` and queued no `TR_LEAVES`;
  `banish` did. The round-2 returns agent tried the fix and reverted it.
- Rust now (round 5, zone-moves): fixed. `announce_leave` runs for every zone move out of play: hand,
  deck top or bottom, inkwell, temporary-shift returns. It first remembers the card's last-known
  information (6.7.7, `note_departed`), as `remove_batch` calls `_remember_departure` before it queues
  anything. Cards moved together are all remembered and announced before any of them moves
  (`bounce_batch`, `ink_batch`, mass bottom; 7.4.3). The card's continuous effects
  end with it, and the game state check that follows now always looks (1.8.1: it runs "after all
  effects from an action or ability resolve"; Python's `_check` always looks). It used to run only
  after damage, a shift or 20 lore. Tests: `b20_returned_or_inked_characters_leave_play`,
  `leaving_play_ends_a_willpower_bonus_at_the_next_check`.
- The order of a stack that one of these moves puts on a deck is open: see B20a.

**B21. Ink drops are the player's choice.**
- Rules: 1.13.1.2, 4.3.2.4 and 4.4.3.4.
- Python: `engine.py` `payments` lists every split between drops and ready ink.
- Rust now: fixed for moves (`Pending::Drops`) and, since round 5 (payments), for payments inside an
  ability too: "you may pay N ⬡" (`pay`, also after a costless "Once during your turn, you may pay"
  ability is used), "unless their player pays" (Source of the Vine), The Robot Queen's
  `damage_payment` and paid play instructions each offer every split, as Python's `payments` does.
  Not paying is offered for a "may" payment and, for a mandatory one, only when it can't be paid in
  full (resolution.py `pay`, `optional`; 1.5.3); a "may" whose payment can't be made offers only no
  (6.1.4.1), The Robot Queen's included.

**B22. Friendly payment modifiers are read from the active player's board.**
- Python: `engine.py` `play_cost` reads `s.players[s.active].board`, while `consume_static_payments`
  reads the owner's board (round-2 play-legality note).
- Rules: 1.3.3 and 1.4.3.1, "you" is the modifier's controller.
- It never matters with this catalog. The only paid play instructions (Look What You've Done, Mother
  Gothel - Evil as Ever, Rapunzel & Flynn Rider - Unlikely Pair) work "During your turn". The plays
  handed to another player (Chernabog - Unnatural Force, Fairy Godmother) are free.
- Python follows the rules for every existing card. Rust uses the playing player's board, which is right
  in general.

**B23. Lilo - Snow Artist challenging a ready Miguel Rivera** (c01998; round 2 called it "unexplained").
- Replayed: Lilo carried a timed `permissions: {challenge_ready: true}` row for that turn and Resist +2
  until the start of turn 15. That is One Last Hope ("If a Hero character is chosen, they may also
  challenge ready characters this turn").
- Rules: 4.6.4.2 and 1.2.1, card text over the rules.
- Python follows the card text. Rust now: fixed in round 5 (timed-grants-and-legality).
  `linked_apply_if` (One Last Hope, Hana's Inkcaster) did nothing in `apply_lab`; it now gives the
  op's effect to the last chosen character when that character meets the op's tests. c01998 passes
  that point (33 to 105 segments on the branch; merged onto 8d81a3a it replays to the end, 131).

**B24. Zeus - Defiant God's quest** (c09639; round 2 said Python's game ends at 22 lore).
- The premise is wrong. Replayed, p0 had 16 lore before the quest and 19 after, and no one won.
- The actual difference: Héctor Rivera - Worldwide Sensation ("Whenever this character quests …") fired
  in Rust when Zeus quested and milled 3. Rust's listener ignores `self: true` in `alternatives` (round 2).
- Python follows the card text. Rust now: differs; c09639 still diverges there.
- Fixed in round 5 (listen-fields): `alternatives` are parsed into their own listeners and each must
  match (6.2.6: "[Trigger Condition] and [Trigger Condition], [Effect]" works as two triggered
  abilities); the "for the first time each turn" part is an `ordinal` on this turn's history.
- **Status at checkpoint 2 (a213a83):** fixed (568a2ed). The "Rust now: differs" line above is out of
  date.

**B30. The Game's Afoot! with no character chosen** (added November 18, tail-play review; decided by
the rules).
- Card: "Move up to 2 of your characters to the same location for free. That location gains Resist +2
  until the start of your next turn."
- Both engines: a player may choose no character (Rust: Decline at the character step; Python:
  `vm_move_finish`), then still chooses a location, and that location gains Resist +2 until the start
  of the player's next turn (movement_rules.py `start_movement` / `resume_movement` /
  `_movement_complete`; Rust `lab_move_many`).
- **Decided by the rules, definitions first.**
  - Glossary, "requirement": "A choice or selection that must be made in the card's instructions. For
    example, 'Banish up to 2 chosen characters' includes the requirement of 'up to 2 chosen
    characters,' while 'play a character' include the requirement of 'a character.'" The card's
    instructions have two: "up to 2 of your characters" and "the same location".
  - 6.1.3: "'Up to' includes 0 as a legal choice." So choosing no character is legal.
  - 6.1.3.1: "As an effect resolves, it must meet all such requirements without violating any
    limiters." 6.7.3.2: "if resolving the effect includes making a choice or a selection, the player
    does so." So the location is selected whatever number of characters was chosen.
  - 6.1.11: "Some abilities and effects use 'that' in their text to refer to something specific
    mentioned earlier in the text." "That location" is the location selected for "the same location",
    so it gains Resist +2.
- The opposing text, and why it doesn't decide against: 4.7.3.1 ("First, the player chooses one of
  their characters and one of their locations and declares that the character is moving to that
  location") pairs a location with each character that moves. With no character no move happens, but
  4.7.3 is the process for moving a character; it doesn't remove the location requirement the card's
  own instructions set, and nothing in 4.7 says an effect's location selection needs a character.
- Python follows the rules; Rust: same. Tests: Rust
  `the_games_afoot_with_no_character_still_protects_the_location` (crates/engine/tests/lockstep_fixes.rs);
  Python `test_game_afoot_zero_character_choice_still_grants_location_resist` (test_movement_rules.py).

**B31. What a triggered ability waiting in the bag knows of its trigger** (added November 18,
tail-play review).
- Cards: Goofy - Set for Adventure ("… whenever this character moves to a location, you may move one
  of your other characters to that location for free. If you do, draw a card."), Carl Fredricksen -
  On the Move ("Whenever this character quests while at a location, draw cards equal to that
  location's ◊."), Madam Mim - Resourceful Trickster and Wasabi - Future Thinker ("if you removed an
  ink drop to play her / him").
- Rules: 6.1.11, "that" refers "to something specific mentioned earlier in the text" (6.1.11.1's
  example: "that song" is "the specific song card that was sung by Ursula when the triggered abilities
  were added to the bag"); the bag keeps an ability whose card left play (the only removal in 7.7 is
  7.7.7, a player leaving the game); 6.7.7, a card no longer in play is read by "the last known detail
  for that characteristic from before the card left play". How a card was played doesn't change when
  it leaves play.
- Python follows: `_emit` / `_queue` record the event's `location` and `location_lore`,
  `_remember_departure` replaces `location_lore` with the last known ◊, and conditions read
  `played_with_drop` from the snapshot. Rust offered every location for Goofy's "that location" and
  never drew for "that location's ◊" (the branch's first fix read the event card's current place);
  fixed on tail-play (`EvFacts` on each bag item, `remember_location`, called from `note_departed`
  so every way out of play updates it). "If you removed an ink drop to play her / him" after the card left play is read
  from the departure snapshot (`SNAP_DROP`, under-pile-and-last-known); an action's own drop flag is
  kept on its Play-zone entry (`Limbo::drop`). Tests:
  `goofy_gone_from_play_still_moves_a_character_to_that_location`,
  `adventure_awaits_draws_that_locations_lore_after_either_card_left_play`,
  `adventure_awaits_reads_that_locations_lore_now_or_as_it_last_was`,
  `upper_hand_remembers_the_ink_drop_after_mim_left_play`.

**B32. Firefly Swarm replayed in the same turn** (added November 18, tail-play review; Rust not
changed).
- Card: "If 2 or more other cards were put into your discard this turn, banish chosen character."
  The same physical Swarm can be put into the discard, returned to hand (Buzz Lightyear - Jungle
  Ranger: "return an action card with cost 7 or less from your discard to your hand"; Hercules - Young
  Rescuer) and played again in one turn.
- Rules: 6.1.6, "other" means "any card that effect or ability doesn't originate from". 7.1.6: "If a
  card enters any other zone from play, … that card becomes a new card"; the card that became new in
  the discard is the one later returned and played, so the earlier row is the card this effect
  originates from, not another card.
- Python follows (`card_instance` is the physical card). Rust now: differs; it counts that row, because
  its turn history keeps card ids, not physical cards. Fixing it needs physical card identity outside
  play.
- **Status at checkpoint 2 (a213a83):** as the tail-play merge (9c499f0) recorded it: decided by the rules
  (6.1.6, 7.1.6), followed by Python, and an open Rust gap, not a rules question. Rust's turn history keeps
  card ids, so the fix needs physical card identity outside play.

**B35. Angela - Night Warrior and STONE BY DAY** (added November 18, end-of-turn-and-bag).
- Cards: Angela - Night Warrior ("ETERNAL NIGHT Your Gargoyle characters lose the Stone by Day
  ability."); the 14 Gargoyles with STONE BY DAY ("If you have 3 or more cards in your hand, this
  character can't ready."); the effects that ready a character (It's Gonna Be Great!, Goofy - Marley's
  Clumsy Spirit, I2I and the other cards with a `ready` operation).
- Rules: card text (1.2.1). A Gargoyle that lost the ability has no such restriction, so it readies in
  its player's Ready step (3.2.1.1). 1.2.2: "If an effect prevents something from happening, that effect
  supersedes rules and other effects that allow it to happen", so "can't ready" also stops an effect
  that readies. "If you do" after a ready that didn't happen doesn't apply (6.1.5.1).
- Python follows: `can_ready` asks `named_ability_lost` (cost_patterns.py), `_ready` asks `can_ready`,
  and `restriction_conditional` keeps an "If you do" restriction for a ready that happened.
- Rust before: parsed Angela's static and never read it, and readied by effect with no check. Fixed
  twice in the same way, by outcome-sets (main 9a6b7fb: `cant_ready_by_hand`, `lab_ability_lost`,
  `effect_ready_blocked`, `F_RESTRICT_IF_DONE`, the `ready` and `linked_singers_ready` ops) and by
  branch fix-end-of-turn-and-bag; when that branch was merged its second copy was dropped and its
  tests kept. The other "can't ready" effects say "at the start of": Elsa - Spirit of Winter and the
  `target_next_ready` effects ("can't ready at the start of their next turn"), Maui - Whale, Mor'du -
  Savage Cursed Prince and Vincenzo Santorini ("at the start of your turn"). Both engines apply them
  only in the Ready step (Maui's own "Ready this character" works).

**B36. The order of the end and the start of a turn** (added November 18, end-of-turn-and-bag).
- Rules: 3.4.1.1 "First, triggered abilities that would occur 'At the end of the turn' and 'At the end
  of your turn' are added to and resolve from the bag." 3.4.1.2 "Second, effects that would end at the
  end of the active player's turn end." 3.4.2: then "a final game state check". 3.2.1.1 "The
  active player readies all their cards in play and in their inkwell." 3.2.1.2 "Effects that apply
  'during your turn' start applying." 3.2.1.3 "Effects that end at 'the start of your turn' or at 'the
  start of your next turn' end." 1.8.1: a game state check "at the end of every step of the
  Start-of-Turn Phase" and "when the turn ends".
- Python follows (`_advance_phases`: the 'triggers' stage, then 'expiry' and `_check`;
  `finish_ready_step` expires 'start' and 'ready' rows after `ready_batch`, then `_check`).
- Rust before: ended the referee's "during their next turn" rows before the end-of-turn triggers, and
  ended "until the start of your next turn" effects (changes, keywords, classifications, a damage
  barrier, the referee's rows) before readying. Fixed by end-of-turn-and-bag, with tests using the
  referee's rows. The game state check after each of them (3.4.2, 1.8.1) needed no change on main,
  which checks before every step since 103af34 (`advance_inner`); at 6fddf00 it didn't. No Core card
  could see it: no temporary Willpower change exists, no "until the start of your next turn" effect
  stops readying, and the referee's "during their next turn" rows only restrict challenges.
- Kept as it was: the referee's rows that wait for a turn start before the readying. A row doesn't
  say what it holds. One kind is a guest position's "can't ready at the start of their next turn"
  (Python `target_next_ready`, active in the 'ready' stage); by its text it holds while the cards
  ready (crates/guest/tests/loader.rs `cant_ready_until_the_ready_step_holds_through_it`). The other
  kind is "during their next turn" (challenge restrictions, Adventurous, Reckless). For it the texts
  differ on the order: 3.2.1.2 is numbered after the readying (3.2.1.1), while the glossary's "Ready
  step" reads "when effects that apply 'during your turn' start applying and the active player readies
  all their exerted cards". Nothing reads these rows during the readying, so the order can't be seen.
  A character's own "during their next turn" effects (can't quest, keywords, Challenger) now start
  after the readying, as in Python.

**B37. Baymax - Amped Up's offer: once per player or once per Baymax** (added November 18,
end-of-turn-and-bag).
- Rules: 6.5.5 "A replacement effect only has one chance to partially or fully replace an event." 6.5.8
  "Two or more instances of the same replacement effect can't apply to the same event." 6.5.2 (the
  event is the resolution of the effect as a whole).
- Python: tracks each Baymax in play (ink_rules.py; `test_decline_old_copy_does_not_exhaust_new_copy_
  entering_same_resolution`): after its player declines one copy, a copy that enters play in the
  middle of the same resolution is offered again. Rust: offers each player once per resolving ability
  (`Frame.drops`). They differ only when a Baymax enters play while a gain of ink drops is resolving,
  which no Core card can do. Recorded, not changed.
- Why the text doesn't settle it: 6.5.8 goes on "If multiple instances of the same replacement effect
  could apply to the same event, the player whose cards or card effects are being affected chooses one
  to apply. The rest cease to exist." A second copy entering after its player declined the first gets
  its own chance if "a replacement effect" in 6.5.5 is each copy's instance (Python), and none if it is
  the effect the copies share (Rust). With two copies in play at once both engines offer one
  replacement (Python lists each copy, with the same result).

**B38. Sing Together groups beyond the 512th** (added November 18, singing; numbered B27 on its branch; a Rust
gap left open).
- Rules: 8.12.1 ("pay '⟳ a number of your characters with total ink cost N or greater'") and 8.12.2 ("add
  the ink costs of one or more of your ready characters together. If the total meets or exceeds the cost
  listed for Sing Together, the character or characters can sing the song"): every such group may sing,
  extra singers included. Each singer's "whenever this character sings a song" ability triggers
  (8.12.3; Miguel Rivera - Promising Musician: "gain 1 lore"), so a larger group can matter.
- Python: offers every group. engine.py `_legal_actions` picks singers one at a time in uid order
  (`choose_singer` while the remaining singers can still reach N, `finish_singing` once the total does);
  play_rules.py `_instruction_songs` lists every combination for a play instruction.
- Rust now: `game.rs` `sing_masks` offers each group as one choice, smallest groups first, at most 512 (a
  move list's worth), both when singing from hand (`Pending::Singers`) and through a play instruction
  (Kristoff's Lute, Dash Parr - Super Fast; there the instruction's other options and Decline share the
  same 512-move list, which drops what doesn't fit). Up to 9 ready singers every group fits on the hand
  path (at most 511); with 10 or more, more than 512 groups can qualify and the largest are not offered,
  and through an instruction a full list can already cut groups at 9. The exact fix is to choose
  singers one at a time as Python does (at most n + 1 moves per choice); not done yet. `sing_masks` also
  walks every subset size before it stops, about 2^n work when few groups qualify, which is cheap on real
  boards.

---

## C. Alex's reports from his v4 game

**C1. Cinderella - Homespun Dressmaker: he could not see the top card.**
- Card: "When you play this character, look at the top card of your deck. Put it on either the top or the
  bottom of your deck."
- Rules: 7.1.3, private cards can be looked at when an effect directs it; 7.2.2.
- Python: `resolution.py` resolves `look` with `rest: either` as the choice `vm_look_either` (keep or
  bottom). `selection_observation` gives `visible_cards` to the player looking and `None` to the
  opponent.
- The page: the engine was right; the problem was what the page showed. At the time of this check,
  `planner/play_server.py` `describe` reads the observation and labels the two choices with the card's
  name ("Keep … on top", "Put … on the bottom"). The page was not run here.
- Rust now: `lab_reveal.rs` look stage `LK_REST`, rest 2, offers keep (`Choose(0)`) or bottom
  (`Choose(1)`). The guest protocol passes the visible cards in `choice`.
- **Python follows the rules.**

**C2. The Horned King - Merciless Master: he could not play characters from the discard.**
- Card: "While this character is exerted, you may play characters from your discard. If you do, they
  enter play exerted. (You pay all costs.)"
- Rules: 1.2.1, the card overrides the hand-only rule of 4.3.2; 6.1.13.5, While; 4.3.2.2 and 4.3.2.4,
  costs and alternate costs.
- Python: the `play_rule` static (`zone_permission`, zone discard, `forced_exerted`, condition
  `source_exerted`) lists `play_rule` moves from the discard only while he is exerted, and the card
  enters exerted. `planner/test_play_server.py` pins this.
- The page: the move had no clickable place and was labelled "Play rule · option 1". The page now opens
  it from the discard viewer (test docstring).
- Rust now: `lab_reveal.rs` `discard_permissions` and `legal_play_rules`, pinned by the Horned King test
  in `tests/lockstep_fixes.rs`.
- **Python follows the rules.**

---

## Not counted as rules disagreements

The parity notes also list many places where Rust simply had not yet ported something Python does,
with no claim that Python is wrong. Examples: listener `alternatives` and `ordinal`, `detail_equals`
(Mamá Coco), `choice_unless_pay` (Source of the Vine), `zone_permanent_choice` with `chooser_side`
(Escape Plan, Ursula - Deal Maker), `milled_item_count` (Quackerjack), `one_challenger` (Prince
Charming), `lose_and_cannot_gain` (Flash - Efficient Clerk), Merlin's Wand's pair cost, Belle -
Exceptional Writer's ordinal, `cost_card_max_cost` (Retro Evolution Device), ink from the discard
(Moana - Curious Explorer) and the harness label for it. These belong to the engine-coverage list, not
to this check.

Two harness notes turned out to be closed: c01334 and c08042 (ink from the discard) are identical in
the base run.
