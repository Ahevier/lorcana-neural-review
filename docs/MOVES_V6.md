# CardNet action contract V6 — 28 November 2026

V6 fixes verified losses of action identity without changing the game rules or the
legacy G8 V4 observation/action path. It is a separate actor contract. Its header
must contain `move_contract: "role-participants/6"`; its exact move width is
`move_nums(false) + 13 + MAX_SLOTS`, currently 188.

The sparse CNR /5 wire layout is unchanged. The new width is explicit in every
move and must match the model. Training checks reject a foreign width. Source/run
metadata must state the V6 move contract; old .cnr records require replay and
re-encoding, not numeric padding, to recover the new participant identities.

The first 135 entries start from V4. For `Choose`, the four legacy array-position
bits are zero for list selections. They remain for actual semantic modes
(may/pay/choose-one/replacement/options/player/amount/name); the existing semantic
choice fields remain intact. No unknown card identity is added.

Thirteen following numeric entries describe six play methods (cast, shift, duo,
sing, sing-all, together), the exerted-entry choice, four source zones (hand,
discard, under, deck), permission-forced exerted entry and whether the choice index
is a semantic mode. A permission play's public alternate-cost discard card uses
the previously unused `dst` card slot; `about` still identifies the played card,
`aux` the first base and `pick` the second base.

The final forty entries are **entity references, not numeric network inputs**.
Entry e is an eight-bit role mask for entity e in `Obs.entities`. Its bits are:

| Bit | Role |
| --- | --- |
| 0 | origin container |
| 1 | first shift/duo base |
| 2 | second duo base |
| 3 | singer participating in the move / next singer candidate |
| 4 | singer already selected for Sing Together |
| 5 | cost permanent |
| 6 | source permanent |
| 7 | selected permanent |

Masks are exact f16 integers from 0 through 255. A nonzero mask beyond the observed
entity count, a nonintegral mask, NaN, or out-of-range mask is rejected. Every
occupied engine slot maps through the observer's entity index; referee slot
numbers never enter the numeric policy inputs. The engine's forty-slot bound
covers all entities, and every selected singer is retained without a second cap.

The policy retains the original actor and target embedding inputs and adds one
full entity-embedding block per role. Repeated participants in a role are summed;
the roles are separate. Forward training, gradients and precomputed inference
all read the same links. Entity order and its mask references can be permuted
together without changing the policy. The global observation is unchanged, so an
original G8 critic and opening model continue using their original V4 contract.

`cardnet_migrate_v6 --init G8.json --out NEW.json` copies all old weights and
relocates their actor/target columns correctly. New method and entity-role columns
start at zero. This does **not** promise identical playing behavior: removing list
position bits and adding cost-card identity deliberately changes some inputs. The
migrated, untrained V6 actor is a new baseline, evaluated separately against G8.
G8's original files and original encoder remain unchanged.

Focused validation is `cargo test --release --offline --locked -p lorcana-planner
--test cardnet_v6`. All builds, tests, inference and fitting for this repair run on
the Air. New weights are candidates only; gameplay gates and independent fresh
confirmation determine whether they improve on accepted G8.
