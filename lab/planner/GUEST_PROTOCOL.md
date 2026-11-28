# Lorcana guest protocol, version 1 (`lorcana-guest/1`)

This protocol lets an outside program, the **guest**, play Disney Lorcana games refereed by
the Lorcana lab's rules engine. The referee deals the cards, enforces the official rules,
and decides every game. At each of the guest's decisions, the referee sends what a player at
the table may see, plus a numbered list of every legal move. The guest answers with one of
those numbers. The guest never receives hidden information, and because it always chooses
from the referee's list, every move it makes is legal.

The two programs never see each other's code. Everything the guest needs is in this document
and in the example game `guest-protocol-sample.jsonl`.

## Quick start for a guest

1. Read one JSON message per line from standard input.
2. Write exactly one JSON reply per message, on one line, to standard output, and flush it.
3. Answer `hello` with your name and the protocol string `lorcana-guest/1`.
4. For every `decide` message, reply with `{"type":"choose","decision":<same number>,"action":<an id from actions>}`.
5. Exit after replying to `bye`, or when standard input closes.

The program will run on the user's Mac (Apple silicon, macOS), started by the referee as a
child process. Deliver it as a native arm64 executable that needs no network access.

## Transport

- **Lines of JSON.** Each message is a single JSON object followed by `\n`. The referee
  escapes all non-ASCII characters (`⬡`), so its lines are plain ASCII. Replies may be
  UTF-8.
- **Strictly one reply per message.** The referee waits for your reply before sending
  anything else. Never write anything to standard output except replies.
- **Logs go to standard error.** The referee saves standard error to a file for debugging.
- **Many games per process.** One process plays games one after another (`game_start` …
  `game_over`, repeated). The referee may run several copies of your program at once, one per
  game in progress, so a process must not depend on any other.
- **Time limit.** Every reply must arrive within `decision_timeout_seconds` from `hello`
  (30 seconds unless the user sets another value).
- **Sandbox.** The referee may run your program under a macOS sandbox. The program then has
  no network access, can write files only inside the folder named by `TMPDIR`, and can
  start only programs from its own folder. Reading files is unaffected.

## Message flow

```
referee                         guest
hello                     ->    hello
game_start                ->    ready            (or unsupported: the game is skipped)
mulligan                  ->    mulligan
decide                    ->    choose           (repeated, once per decision)
game_over                 ->    ok
... more games ...
bye                       ->    bye              (then exit)
```

## Messages

### `hello`

```json
{"type":"hello","protocol":"lorcana-guest/1","referee":"lorcana-lab","decision_timeout_seconds":30.0}
```

Reply. The `protocol` value must be exactly `lorcana-guest/1`.

```json
{"type":"hello","protocol":"lorcana-guest/1","name":"your program's name","version":"1.0"}
```

### `game_start`

```json
{"type":"game_start","game":"g0001","you":0,"first_player":0,
 "decks":[[{"name":"Boo - In Disguise","count":2}, ...], [{"name":"Megara - Pulling the Strings","count":1}, ...]],
 "cards":{"Boo - In Disguise":{...card definition...}, ...}}
```

- `you`: your seat, 0 or 1. `first_player`: the seat that takes turn 1.
- `decks`: both 60-card decklists, indexed by seat. Decklists are open information in these
  matches. The referee's own bot also knows both lists, but never the order of either deck.
- `cards`: one definition for every distinct card in either deck, keyed by the card's full
  name. Full names are unique and are the only card identifier the protocol uses.

A card definition has these fields:

| Field | Meaning |
|---|---|
| `name` | Full name, `"Base Name - Version"`, for example `"Elsa - Snow Queen"` |
| `type` | `Character`, `Action`, `Item` or `Location` |
| `cost`, `inkable`, `colors` | Ink cost, whether it can go into the inkwell, its ink colors |
| `strength`, `willpower`, `lore` | Printed values (characters and locations) |
| `move_cost` | Cost to move a character to this location (locations) |
| `song` | `true` for songs |
| `keywords` | `{"Keyword": number}`, for example `{"Singer": 5}`, `{"Shift": 3}`, `{"Evasive": 1}`. Keywords without a number have the value 1. |
| `classifications` | For example `["Storyborn", "Hero", "Queen"]` |
| `text` | Rules text as printed, with symbols: ⬡ ink, ¤ strength, ⛉ willpower, ◊ lore, ⟳ exert |
| `printings` | Printed identifiers such as `"113/204 • EN • 9"`, meaning card 113 of 204, English, set 9 |

Reply `{"type":"ready"}`. If your engine cannot play a card in either deck, reply as below,
and the referee skips that game and records it as skipped, not as a loss:

```json
{"type":"unsupported","unknown_cards":["Card Name - Version"],"message":"optional explanation"}
```

### `mulligan`

```json
{"type":"mulligan","game":"g0001","you":0,"first_player":0,
 "hand":["You've Got Some Punch","Timothy Q. Mouse - Flight Instructor","Tinker Bell - Finding a Way",
         "Rapunzel - Ready for Adventure","Casa Madrigal - Casita","Boo - In Disguise","Madam Mim - Bauble Chaser"]}
```

Reply with the positions (0 to 6) of the cards you put back. An empty list keeps the hand.
Following the official rules, the referee draws the replacements, then shuffles the
put-back cards into the deck.

```json
{"type":"mulligan","put_back":[1,4]}
```

The referee's own bot always keeps its opening hand.

### `decide`

```json
{"type":"decide","game":"g0001","decision":7,"you":0,"turn":7,"prompt":"Your move.",
 "moves":[...], "state":{...}, "actions":[...]}
```

- `decision` counts your decisions within this game, from 1. Echo it in your reply.
- `turn` counts every turn from 1, both players', so the first player has the odd turns.
- `prompt` gives context in words, for example the text of the ability being resolved.

Reply:

```json
{"type":"choose","decision":7,"action":11}
```

`action` must be one of the `id` values in `actions`. The ids are 0, 1, 2, … in list order.

**Disagreements.** If the move your engine wanted is not in the list, or your engine sees a
different position, still choose the closest legal id, and attach a `disagreement` object
(any JSON object; a short description is most useful). The referee logs it for the user and
does not penalize it.

```json
{"type":"choose","decision":3,"action":9,"disagreement":{"wanted":"Elsa - Snow Queen challenges Stitch - Rock Star","reason":"not in the list"}}
```

#### `state`

| Field | Meaning |
|---|---|
| `turn`, `active` | Turn number and the seat whose turn it is |
| `first_player`, `you` | As in `game_start` |
| `players` | Two entries, indexed by seat |
| `bag` | Triggered abilities waiting to resolve: `{"card","controller","source","text"}` |
| `pending` | A card or effect currently being resolved, with the same fields |
| `choice` | When an effect asks someone to choose: its kind, the player, the `source_card`, amounts and limits, visible cards. For information only; `actions` lists what you can do. |
| `singing` | Present while a song is being sung |
| `global_effects` | Timed effects on every character rather than one card: `{"restriction", "applied_by", "until"}` |
| `turn_history` | This turn's events so far, oldest first, named and shaped as in `moves[].events` (`{"event", "player", "uid", "card"}`, fields absent when unknown). An event whose doer isn't its player also has `by_owner`, the player who did it: a `healed` event belongs to the healed character's player and `by_owner` removed the damage ("if you removed 1 or more damage from one of your characters this turn", Isabela Madrigal - Such a Lovely Voice). It includes events that `moves` leaves out, such as `gain_drop`, `under_put`, `boost_used`, `inkwell_entered`, `damage_dealt` and `support_chosen`. A card that left a hidden zone of the other player is not named. Conditions such as "unless you got an ink drop this turn" (Baloo - Delivery Pilot) and "each turn, only one character can challenge" (Prince Charming - Protector of the Realm) read these events. Some single events are followed by a batch event that counts them again: `discard_entered` by `cards_discard_entered`, and `gain_drop` by `gain_drops`. |
| `player_effects` | Timed effects on a player rather than a card: `{"kind", "player", "applied_by", "until", …}`. Kinds: `payment_modifier` (`amount`, `filter`, `shift_only`, `cards`: a discount on the next card that `player` plays this turn), `play_forbidden` (`filter`, `minimum_cost`, `cards`: every player except `applied_by` can't play these cards), `play_permission` (`zone`, `filter`, `forced_exerted`, `name_lock`, `used_names`, `source`, `source_ability`), `ink_allowance` (`additional`), `next_entry` (`filter`, `exerted`, `keywords`, `grant_duration`, `source_ability`) and `ready_cap` (`maximum`: at most this many of `player`'s characters ready in that ready step). `cards` lists the cards from both decklists that the filter matches. |
| `floating` | Floating triggered abilities (rule 6.2.7.1), one entry each: `{"controller", "source", "source_ability", "bound", "once", "until"}`. `source` is the `uid` of the card it came from while that card is in play (`null` once it has left), `bound` the `uid` of the character it is tied to ("they", "that character"), `once` whether it ends after triggering once ("The next time …"), `until` when it ends (`null`: when it triggers), and `source_ability` (`{"card", "index"}`) the ability that made it. Medallion Weights, Next Stop, Olympus, Wisdom of the Willow, Yama - Notorious Criminal. |

Each entry in `players`:

| Field | Meaning |
|---|---|
| `seat`, `lore` | Seat and lore total; 20 lore wins |
| `ink`, `ready_ink` | Cards in the inkwell, and how many are still ready to pay with this turn |
| `ink_drops` | Ink drops available (a card mechanic) |
| `inked_this_turn` | Cards this player has put into its inkwell as its turn action during its current or most recent turn |
| `hand_size`, `hand` | Your own hand as full names, in order; `null` for the opponent |
| `deck_size` | Cards left in the deck |
| `public_deck_top` | The top card's name when an effect has made it public, else `null` |
| `discard` | Discard pile as full names, oldest first |
| `board` | Cards in play (below) |

Each card in play:

| Field | Meaning |
|---|---|
| `uid` | Stable number for this card while it stays in play. Actions refer to cards in play by `uid`. |
| `card`, `type` | Full name and card type |
| `ready` | `false` when exerted |
| `dry` | `false` for a character played this turn (still "drying") |
| `damage` | Damage counters on it |
| `strength`, `willpower`, `lore` | Current values, including every effect in play |
| `keywords` | Current keywords, same format as card definitions |
| `location` | `uid` of the location it is at, or `null` |
| `under` | Cards under it (from Shift or Boost): `{"faceup":true,"card":"Name"}`, or `{"faceup":false,"card":null}` when face down |
| `no_quest`, `no_challenge` | It can't quest, or can't challenge, this turn |
| `boosted`, `played_shift` | Boosted this turn; played with Shift |
| `modifiers`, `granted` | Changes that end at the end of this turn: `{"strength": -2}`, `{"Challenger": 2}`. They are already included in the current values above. |
| `restricted` | What the referee's rules forbid this card right now, from its card text and from effects on it: any of `"quest"`, `"challenge"`, `"be_challenged"`, `"ready"`, `"move"`, `"sing"`. For example, Chief Powhatan - Protective Leader always shows `["challenge"]`. |
| `lasting_effects` | Every timed effect on this card, including one that hasn't started yet: `{"changes", "keywords", "restrictions", "permissions", "abilities", "applied_by", "active_now", "from_turn", "until"}`. `until` is `{"turn": 13, "phase": "start"}` (the effect ends when that phase of that turn begins; phases are `start`, `ready`, `end`, `challenge`) or `{"while_in_play": uid}` (it lasts while that card stays in play). Optional fields: `from_phase` (`"ready"`: in force only during that turn's ready step), `classifications` (classifications it gives), `singing_bonus`, `damage_barrier: true` (the next damage dealt to the card is prevented), and `source_ability` (`{"card", "index"}`) on a row whose `abilities` are triggered abilities it gives: the ability that gave them (Mulan - Martial Arts Master's WAY OF THE HERO, Hero Work). Such `abilities` arrive as `[""]`, since a compiled granted ability has no text; `index` is the ability's position in the card's compiled program, as `used_this_turn` gives it. |
| `used_this_turn` | Abilities and limited discounts this card has already used this turn, when they have a per-turn limit: `{"kind", "index", "uses", "text"}`. `kind` is `ability` (for example "Once during your turn" or "Once per turn"), `payment` (a limited discount), `move_discount` or `damage_prevention`. `text` names the ability. `index` is its position in the lab's compiled program for the card, or `null` for an ability another card gives it. Example: Rapunzel - Escaping the Tower after her ability: `[{"kind":"ability","index":0,"uses":1,"text":"THE CALL OF ADVENTURE Once during your turn, …"}]`. |
| `played_with_drop` | `true` when an ink drop was removed to play this card. Some text reads it (Madam Mim - Resourceful Trickster). |

Example: Dr. Hamsterviel - Infamous Scientist resolves on turn 11 with "chosen opposing
character can't challenge during their next turn," choosing your Gosalyn Mallard. From then on
Gosalyn's `lasting_effects` holds `{"restrictions":["challenge"],"applied_by":1,"active_now":true,
"until":{"turn":13,"phase":"start"}}`. On your turn 12, her `restricted` is `["challenge"]`, and
the referee offers her no challenge.

#### `actions`

```json
{"id":10,"label":"Quest with Boo - In Disguise","kind":"quest","verb":"Quest","source_ref":"board:2","source":2,
 "target":null,"to_target":null,"index":null,"zone":null,"choice_card":null,"has_extra_costs":false}
{"id":11,"label":"Boo - In Disguise challenges Megara - Pulling the Strings","kind":"challenge","verb":"Challenge",
 "source_ref":"board:2","source":2,"target":1,"to_target":null,"index":null,"zone":null,"choice_card":null,"has_extra_costs":false}
{"id":12,"label":"End turn","kind":"end","verb":"End turn","source_ref":null,"source":null,"target":null,
 "to_target":null,"index":null,"zone":null,"choice_card":null,"has_extra_costs":false}
```

| Field | Meaning |
|---|---|
| `id` | The number to reply with |
| `label` | The move in words, as the lab's play page shows it to a human player |
| `kind`, `verb` | Machine and human names for the kind of move |
| `card` | For moves from your hand or discard (ink, play, shift, sing): that card's full name |
| `source`, `target`, `to_target` | `uid`s of the acting card, its target, and a destination (for example a location) |
| `index`, `zone`, `source_ref` | Position in your hand or discard (`"hand:3"`), or the option or bag position for a choice |
| `choice_card` | The card a choice refers to, when there is one |
| `payment` | On moves that play a card: what it really costs after every discount, `{"ready_ink": 2, "ink_drops": 0}`. For a variant Shift (`shift_variant`), `ink_drops` includes the drops its Shift cost removes (Baymax - Amped Up: "Shift Remove 2 ink drops"). |
| other fields | Present when the move has them: `amount`, `drops`, `exerted`, `accept`, `skip`, `indices`, `bottom`, `mode`, `singers`, `sources`, `extra_costs`, `location`, and others |

Common kinds: `ink`, `play`, `shift`, `shift_variant` (a variant Shift, rule 8.10.8: [Classification], Universal, Duo, Combo, Temporary or Potato Shift; a Shift onto two characters lists both in `sources`), `sing`, `begin_singing` (Sing Together), `quest`,
`challenge`, `activate` (an activated ability), `boost`, `move` (to a location), `end`,
`resolve` (a triggered ability; `index` is its position in `bag`), `resolve_action` (resolve
the pending card), `choose_singer`, `finish_singing` and `discard_choice`. Choices inside an
ability start with `vm_`, for example `vm_target`, `vm_branch` (choose a mode), `vm_pay`
(accept or decline a payment), `vm_look_take`, `vm_look_order`, `vm_play_free` and
`vm_move_character`. There are several dozen of these. Match moves by `kind`, card names and
`uid`s, and fall back to `label` for any kind you don't recognize.

#### `moves`

Everything that happened since your previous message, in order. That includes your own last
move, every opponent move, and automatic steps.

```json
{"n":13,"turn":6,"seat":1,"kind":"ink","text":"Ink Mulan - Considerate Diplomat","card":"Mulan - Considerate Diplomat",
 "events":[{"event":"inked","player":1}],
 "public_events":[{"event":"reveal","player":1,"card":"Mulan - Considerate Diplomat"}],"lore":[0,0]}
{"n":14,"turn":6,"seat":1,"kind":"play","text":"Play Boomer - Has the Beak","card":"Boomer - Has the Beak",
 "events":[{"event":"played","player":1,"uid":3,"card":"Boomer - Has the Beak"}],"public_events":[],"lore":[0,0]}
```

- `n` numbers the moves of the game from 1. `seat` is who moved. `lore` gives both totals afterwards.
- `text` is the move in words. The opponent's private choices, such as which card it takes
  after looking at its deck, show only their kind.
- `card` is the card played or inked from hand, when that is public. The card inked as the
  turn action is revealed to both players (official rule 4.2.1.1).
- `events` are the engine's records of what changed, for example `quested`, `challenges`,
  `damage`, `banished`, `draw`, `inked`, `played`, `discarded`, `readied`, `exerted`,
  `healed`, `moved` and `returned`, with fields such as `player`, `uid`, `card`, `amount`,
  `by_uid` and `location`. A card leaving one of the opponent's hidden zones (a draw, an
  ability putting a card into its inkwell) is not named.
- `public_events` are reveals and other events the rules make public.

The moves in all `decide` messages plus `game_over` add up to every move of the game. You can
follow the game move by move, or rebuild your position from `state` each time.

### `game_over`

```json
{"type":"game_over","game":"g0001","you":0,"status":"completed","winner":1,"turns":20,"moves":[...],"state":{...}}
```

`status` is one of:

- `completed`: `winner` is 0 or 1;
- `unresolved`: the game hit the referee's limits of 240 turns or 3,000 moves, and counts for neither player;
- `guest_error` or `referee_error`: the game was stopped (see below).

Reply `{"type":"ok"}`.

### `bye`

Reply `{"type":"bye"}`, then exit.

## Errors

These all end the current game as `guest_error`:

- a reply that is late, is not one line of JSON, or has the wrong `type`;
- a `decision` number that doesn't match;
- an `action` id that isn't in the list;
- invalid `put_back` positions;
- your program exiting.

A `guest_error` game counts as neither a win nor a loss. The referee then starts a fresh copy
of your program for the next game. After 10 guest errors (or whatever limit the user sets),
the match stops.

## Rules, cards and information

- **Rules.** The official Disney Lorcana rules as pinned by the lab (October 2026). For
  example, under rule 1.8.1.2 a player whose deck is empty loses at the end of their own turn.
  Where your engine and the referee disagree, the referee's list decides, and your
  `disagreement` notes show the user where the two engines differ.
- **Card pool.** The lab's pinned Core snapshot: 1,227 cards, all executable.
- **What each side sees.** Your own hand, both boards, both discard piles, ink and lore
  totals, deck and hand sizes, public reveals, and both decklists. Neither side sees the order
  of either deck or the opponent's hand. The referee's bot plans by re-dealing every card it
  can't see at random, so its choices never depend on where hidden cards really are.

## How matches are scheduled and scored

- Each deck pairing is played with both deck assignments (you on each deck) and with each
  side going first, so seat, deck and turn order balance out.
- Per game, the referee records: the result, turns, your decision count, time per decision,
  mulligans, and disagreements.
- The win rate counts completed games only. Its 95% interval comes from resampling whole deck
  pairings.
- These games are for measurement only. Nothing from them trains or tunes the lab's bots.

## Testing

- `guest-protocol-sample.jsonl` is one complete game: 102 messages, both directions, one per
  line, as `{"dir":"to_guest"|"from_guest","t":<unix time>,"message":{...}}`. The guest in it
  is a stand-in that picks random moves and attaches a few test disagreements, so every
  message type except `unsupported` appears. Replaying the `to_guest` messages through your
  program checks your parsing without the referee.
- A complete guest can be very small. The lab's random stand-in is the loop below:

```python
import json, random, sys
for line in sys.stdin:
    msg = json.loads(line)
    t = msg["type"]
    if t == "hello":        reply = {"type": "hello", "protocol": "lorcana-guest/1", "name": "random"}
    elif t == "game_start": reply = {"type": "ready"}
    elif t == "mulligan":   reply = {"type": "mulligan", "put_back": []}
    elif t == "decide":     reply = {"type": "choose", "decision": msg["decision"],
                                     "action": random.randrange(len(msg["actions"]))}
    elif t == "game_over":  reply = {"type": "ok"}
    elif t == "bye":        print(json.dumps({"type": "bye"}), flush=True); break
    print(json.dumps(reply), flush=True)
```

- Sizes: a `decide` message averages about 5 KB, and the largest seen was about 17 KB. A
  `game_start` message is about 60 KB.

## Common pitfalls (found in the first match, November 17)

- **Cards that always enter play exerted.** On a `play` move, `exerted: true` marks a
  *choice* to enter exerted, for example with Bodyguard. A card whose own text says "This
  character enters play exerted" (Flash - Records Specialist) is listed as an ordinary
  `Play`, with `exerted: false`, and still enters exerted. Treat that entry as your
  "play exerted" move.
- **Ready ink.** `ink` counts every card in the inkwell. Only `ready_ink` can pay for
  anything this turn. With `ink` 3 and `ready_ink` 1, a 2-cost card can't be played, and the
  list won't offer it.
- **Restrictions in card text.** Text such as "STANDS HIS GROUND This character can't
  challenge" (Chief Powhatan - Protective Leader) removes every challenge by that card, even
  where keywords and stats alone would allow one.
- **Reproducing a problem.** The referee can save every message it sent before a crash. Run
  `your-program < crash-input.jsonl` to replay the exact sequence. It takes no other input.

Found in the second build's games (November 17, afternoon):

- **Once-per-turn abilities.** "Once during your turn" and "Once per turn" abilities are
  offered only while unused that turn, for example Rapunzel - Escaping the Tower, HeiHei - At
  the Crosswalk and Pongo - Determined Father.
- **Costs before the dash must be payable; payments inside an effect needn't be.** (Corrected
  on November 17. An earlier version of this point was wrong about Rapunzel and Pongo.)
  - "Choose and discard a card — …" (Jasmine - Fearless Princess) is a cost and needs a card
    in hand.
  - "You may discard a card to …" (Rapunzel - Escaping the Tower) and "you may pay 2 ⬡ to …"
    (Pongo - Determined Father) are paid while the effect resolves. The referee therefore
    offers them whenever they're unused this turn. With no card or ink, the effect does
    nothing (rules 6.1.4.1 and 6.1.5.1), and a "pay?" step then offers only Decline.
- **"During your turn" means the card controller's turn.** Jafar - Royal Vizier has Evasive
  only during his controller's turn, so on your turn he can be challenged like anyone else.
- **Drying characters can't challenge without Rush.** Powerline - Musical Superstar gains
  Rush only if a song was played that turn.
- **Items have activated abilities too.** For example: Lantern, Absorbing Bloom, Tiny Tim's
  Crutch, Detective's Badge. An "If …" inside the effect doesn't stop the activation; the
  effect simply does nothing when the condition is false.

## Known limits of version 1

- A discount on a later play ("the next character you play this turn costs 1 ⬡ less") isn't
  listed by itself. The `payment` on each play already includes it.
- Triggered effects that an ability sets up for the rest of a turn ("this turn, whenever …")
  aren't listed.
- ~~Turn history isn't in `state`.~~ Since November 17 (night), `turn_history` and each card's
  `used_this_turn` carry it.
- ~~Player-level timed effects aren't in `state`.~~ Since November 17 (night), `player_effects`
  lists them, except a timed rule such as "your Floodborn characters can challenge ready characters
  this turn" (Attack of the Vine!), which `actions` still reflects only.
- An ability one card gives another, other than a keyword, isn't listed on the card that
  receives it. The giving card is in play, and its `text` describes the ability.
- Fields are only ever added, never changed or removed, so the protocol string stays
  `lorcana-guest/1` and an existing guest keeps working. An incompatible change would get a
  new string.

## Changes

- **November 21 (unit loop_6110, engine-rs known issues A54 and E18; RULES-DECISIONS section 27):** no field added,
  renamed or removed; the protocol string stays `lorcana-guest/1`. The actions offered follow rule 6.1.10 for free moves
  (a move whose total cost is 0: Carl's House - Flying High, Ring of Stones - Place of Legends for an exerted character,
  Pizza Planet - Spaceport for a Toy): a free move isn't offered when the same move was already made from the same
  position this turn. `state` doesn't carry this turn's free moves, so the lab's Rust position loader rebuilds a
  position with none noted: after such a refusal, its self-check reports a mismatch (E18). Guest import stays paused.

- **November 20 (round 12, lab 03b4761 with engine 4b58d01; engine-rs known issues D10 and D05):** no field added,
  renamed or removed; the protocol string stays `lorcana-guest/1`. What changes for a guest and the self-check:
  - **A `decide` with no actions** is now counted as skipped by the self-check (a `self-check skipped: decision N: the
    referee offered no actions, …` line and `Session::skipped_count`); the reply is unchanged (engine 2a76a7b).
  - **The lab's Rust position loader refuses more positions**, each counted as a skipped decision: a `floating` ability
    whose card has left play (`source` null) and whose trigger or effect may read that card (it would need the card's
    last-known information, 6.7.7, which the protocol doesn't carry; every Core floating ability still loads); a lasting
    or global row whose `from_phase` / `from_turn` shape the engine can't hold (a `from_phase` "ready" row loads only when
    it ends at that turn's Ready step), and a damage barrier that is still waiting to start; an ink allowance that
    doesn't end this turn; a pile under a card longer than the engine's MAX_UNDER (it used to panic or be cut; engine
    fb01c3f); and a `turn_history` whose Shift it can't mark (a stack whose first `played` row this turn comes after
    other rows of it; D05 site 6, engine f33b49c). Engine 2a76a7b for the others. Loaded Singers are now settled once
    every card's stats are loaded.
  - Guest import stays paused; native games, self-play and lockstep don't use the loader.

- **November 19, after the freeze (lab f0606d1, known issue D24):** no field renamed or removed; the protocol string stays `lorcana-guest/1`. A guest that declines Fairy Godmother - Magical Benefactor's reveal and then decides the play-or-bottom choice now gets `choice.visible_cards` with the unrevealed top card it decides about (7.1.3); the other player is sent nothing new.
- **November 19, later (round-10 rules fixes after lab de2b629):** no field added, renamed or removed; the protocol
  string stays `lorcana-guest/1`. What a guest sees change:
  - **A declined "you may reveal"** (lab 6e038f1, B11; rules 6.1.4, 6.2.5): for Monterey Jack - Watchful Ranger,
    Dash Parr - Super Fast and Simba - King in the Making the ability's `resolve` no longer has a skip option; the reveal
    is asked next, as a `vm_optional` (accept true or false). Declined, the later sentences still resolve on the unrevealed
    top card. When it is a character card, Monterey Jack's take-or-decline (`vm_reveal_take`, `vm_reveal_decline`) or
    Simba's play choice (`vm_reveal_play`, `vm_reveal_decline`) still follows; any other card goes to the bottom of the
    deck with no decision. Dash Parr's card goes to the discard ("If you do" is false, 6.1.5.1). Fairy Godmother -
    Magical Benefactor's banished player who declines the reveal still gets the play-or-bottom choice when the top card
    is a character or item card; any other card goes to the bottom, after a `decide` whose only action is the decline
    (`vm_playrule` with `decline`), as after an accepted reveal.
  - **A Set-step lore win** (lab 6e9fb39, D13 item 2; 3.2.2.2, 3.2.2.3, 1.8.1, 6.7.5): a player who reaches 20 lore from
    locations at the Set step wins after the first of the bag's Ready- and Set-step abilities resolves, so a `decide`
    with a `resolve` action (or that ability's own choice) can come before `game_over`.
  - **The position loader** (engine 33889e8, lab 197ece6, D10 part 5's first step): the lab's Rust loader refuses a
    `decide` message from the middle of a resolution (a bag, a pending decision, a choice or a singing) with an error
    naming what it can't rebuild, instead of loading it as a settled position. With the self-check on, it writes
    `self-check skipped: decision N: <reason>` to stderr for each decision it doesn't compare, and `Session::skipped_count`
    counts them; `planner/loader_check.py` reports `decisions_skipped` and `skipped_by_reason`. `planner/engine_check.py`
    reads only JSON lines from stderr, so its summary doesn't count the skip lines. A `decide` with no actions is logged
    as "decide N offered no actions"; it was then neither compared nor counted, and since November 20 it is counted as
    skipped (see that entry).
  - **Two-base Duo and Combo Shifts** (engine 53a11b4, A34): the lab's Rust engine now asks for the position after the
    play, as the referee's `location` options already did; its adapter still keys the referee's two-base rows by their
    bases only (engine-rs known issue E15).
  - The actions offered follow these units' other rules corrections, with no field changed (engine-rs
    docs/known-issues.json gives each with its commits): for example a character moved by People Gonna Come Here's
    singer move is now chosen, so Tod - Knows All the Tricks' IMPRESSIVE LEAPS can trigger (A32, lab 32af5f5), and after
    a Temporary card's end-of-turn return, Mirabel Madrigal - Family Guardian's MIRACULOUS PROTECTION no longer readies
    the card the return uncovers (A46, lab b5b6c89).

- **November 19 (round-10 rules fixes):** fields only added; nothing renamed or removed, so the protocol string stays
  `lorcana-guest/1`.
  - **Name a card** (`vm_reveal_name`, Bruno Madrigal - Undetected Uncle): one action per card name, never a version
    (rule 5.2.6). Its `name` is a name such as "Boo" or "Flotsam", its label reads Name "Boo", and the revealed card
    matches when the name is one of its names (5.2.6.1, 5.2.6.2; Chip 'n' Dale - Recovery Rangers is named Chip, Dale and
    Chip 'n' Dale, 5.2.6.3). It used to offer full names (name and version). No field changed (lab 3df321a, A04).
  - **`shift_variant`** is now documented among the main-phase kinds (a variant Shift, rule 8.10.8). A Shift onto two
    characters lists them in `sources`, once per stack order (8.10.8.3) and, where the two sit at different locations,
    once per location option. For a variant Shift, `payment.ink_drops` includes the drops the Shift cost removes (the
    mode's `required_drops`: Baymax - Amped Up). The referee already sent these; since engine ffb848f (C08) the lab's Rust
    loader quotes and keys them, treating both stack orders as one move (it doesn't yet see the location, known issue A34).
  - **What a loader needs to rebuild this turn's lasting state** (lab f117315, D10 parts 1-4): `lasting_effects` rows that
    give triggered abilities carry `source_ability`; `player_effects` `next_entry` (Powhatan's Staff) and `play_permission`
    (Remember Me, The Black Cauldron's RISE AND JOIN ME!) rows carry `source_ability`; `state` gains `floating`.
  - The actions offered follow this round's rules corrections (engine-rs docs/known-issues.json gives each with its
    commits), with no field changed: for example a "choose one" mode that can't be done at all isn't offered (A09), and a
    declined revealed card goes where "Otherwise" says (A11).

- **November 17, night:** added `turn_history` and `player_effects` to `state`, and
  `used_this_turn` and `played_with_drop` to each card in play. `lasting_effects` entries may now
  carry `from_phase`, `classifications`, `singing_bonus` and `damage_barrier`. Every field is new.
  Nothing was renamed or removed, so the protocol string stays `lorcana-guest/1`. The lab's Rust
  position loader (engine-rs, `crates/guest`) reads these fields so that a rebuilt position offers
  the same moves as the referee. `planner/loader_check.py` checks this.

- **November 17, afternoon:** added `restricted`, `lasting_effects` and `global_effects` to
  `state`, and `payment` to moves that play a card. Before this, a restriction that starts on
  a later turn, such as Dr. Hamsterviel's, showed only in `moves`; `no_challenge` stayed
  `false`.
