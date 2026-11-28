# Confirmed neural-input omission — November 28, 2026

The Air reproduced two constructed rules positions with identical complete
CardNet observations, identical legal moves in order and identical V6 features
for every legal move, yet different outcomes after the same legal challenge.
No checkpoint was loaded. No neural inference, search, training or matches ran.
All770 frozen engine/planner source files remained unchanged.

## Reproduction

The fixture uses current-Core Sergeant Tibbs — Courageous Cat: two ready/dry
copies controlled by player0 and one exerted opposing copy. Player0 starts at
18 lore. Three Next Stop, Olympus actions resolve through checked legal moves:

- Branch X targets A, B, A.
- Branch Y targets A, B, B.

The first two spells give both characters the same visible ready/no-quest
state. The third changes which character carries the additional future
challenge-triggered lore bonus. The observation does not serialize those active
floating abilities or their bindings after the original action has resolved.

Before challenging, all three input comparisons pass exact equality. Applying
the same `Challenge { attacker:0, defender:2 }` and resolving its triggered
abilities produces20 lore / `Win(0)` in X, versus19 lore / `Ongoing` in Y.
Every actual move is checked against the engine's legal moves and logged.

This is explicitly a constructed rules fixture using sanctioned position-test
helpers and small decks, not a completed game or a claim of tournament-deck
legality. It establishes missing state/transition information in the current
encoding. It does not measure prevalence, establish disjoint optimal move sets,
or prove how much of the overall training plateau this omission explains.
The full engine/search retains these effects and can sometimes compensate;
that does not make the neural observation complete.

## Source boundary

`Trail::floats` retains effect, controller, source/bound permanent, remaining
use and duration information. `Obs` serializes current scalars, board state,
zones/known cards, queued/resolving abilities and picks, but no such active-effect
list. V6 begins with V4 features and adds participants; effect previews remain
off. Challenge previews report damage/banishment and exclude triggered effects.
Temporary granted abilities and future modifiers also warrant generic treatment;
they were source-inspected, not independently reproduced by this fixture.

The repair should expose active runtime effects with semantics and timing, and
bind them to the particular source/affected character in both live and stored
training inputs. A global count or printed-card text alone cannot preserve this
fixture's assignment. No card-specific Olympus feature was added.

## Evidence and preserved failure

Successful result: `outputs/input-alias-002/reproduction.json`, SHA256
`d9f997d7e48c08eb89da886052a0f57fb3f5daf810796b3a22f5b81e2ad4576b`.
Successful source: `tool-v2/src/main.rs`, SHA256
`f1157a82d9edb1fd7e02f0ae193ae6ccc959830596437526b8baa048c9ce7255`.
The supervised wrapper completed with rc0. The only change from the preserved
first source was replacing an out-of-Core fixture character with current-Core
Sergeant Tibbs. The first attempt failed token-table preflight before casts or
comparisons; its source, binary, result and logs remain under attempt001.

Other read-only findings: only1/32 pick-encoder units and9/48 pending-encoder
units remain materially active in the examined checkpoints. Surviving channels
do have nonzero downstream connections; total disconnection is not established.
The inspected search sign/backup/delegate paths and forward/backward feature
paths did not reveal another proven arithmetic or actor-loading defect.

Accepted G8, deck mutations/search and long-run settings remain unchanged.
