# Public effect snapshot inventory

`Game::cardnet_public_effects(viewer)` is read-only and emits an untruncated list.
`CardnetPublicEffect` includes structured semantic tokens/numbers and exact public
source/target/subject/location/pick links. It checks entry serials before linking
persistent source/target references to live entities. An old source retains its
last-known card and characteristics, not a new card in its old slot.

| Rules storage | Snapshot path |
| --- | --- |
| `Trail::floats` | floating: exact expanded nested trigger, condition/cost/selectors/operations, source and bound target, once/duration |
| `Trail::grants` | granted: each granted ability, copy count, target, duration |
| `Trail::timed` | timed: modifier/keyword, active or scheduled start, expiry phase/player |
| `Perm` short/long/next stats, keywords/classes | modifier/keyword/classification per target and duration/player |
| `Perm` restrictions, barrier, delayed banish, Temporary Shift | native_state/restriction/barrier/delayed_banish/temporary_under |
| `Perm::once_used`, `pay_used`; `Game::activations` | ability_use/payment_use/native_state: native or lab semantic definition and used count |
| `Trail::lims` and `Game::once_fx/once_slot` | limited_use/once_use, semantic ability, target and pile depth |
| `Game::reductions` | reduction: full selector, name/kind/Shift constraints and amount |
| `Game::play_perms` | play_permission: full card matcher, zone, exact source, forced/name-lock/used names |
| `Trail::forbid`, `entry`, `ready_cap`, `ink_extra` | forbidden/next_entry/ready_cap/ink_allowance: matcher/filter, timing and quantities |
| `Game::ref_fx` | referee: public target/while-source, named restrictions/keywords/classes, modifiers, active/start/end/phase |
| `Game::pays` | quoted_payment, hand owner's view only; no hidden opponent hand identities or arbitrary hand index |
| `Game::bag`, `frame` | bag/resolving semantic program, event subject/location/amount, last-known characteristics, current program and nested return positions, progress, viewer-filtered picks |

Compiled definitions are retained alongside executable tables: effects, statics,
filters and card matchers. This includes recursively generated spawn/grant
programs and synthesized filters. Alignment is asserted when parsing. Original
JSON arrays retain order and branches; numbers retain their full semantic paths.
Runtime intern-table/effect IDs are never their neural meaning. Native instruction
programs are serialized structurally, with interned names/classes expanded and
jumps normalized relative to the ability.

Existing CardNet entity state already exposes current damage, readiness, drying,
location, pile counts/public cards, current effective stats/keywords/status and
threats; zones and photographic memory cover known cards. Current pick order and
roles remain in `picked`. History counts and turn/step remain existing inputs.
`Trail::gone/snap/older` contribute only to retained public effect references;
unknown identities of cards under old piles are not dumped. `hurt_by` is transient
credit consumed by the game state check, which generates the observed bag rather
than a lasting effect. Compiled static rules remain in the printed-card reader.

`free_moves` records previously used zero-cost moves for loop prevention;
currently legal options expose their refusal. It contains no additional effect
semantics to embed. `Trail` scratch event/detail/push fields, probe/drop payment
scratch, cached static counts and RNG are interpreter bookkeeping; no new neural
access to them is provided. Challenge state and sing/ready selection pools are
already exposed through the decision's legal moves, participants and picked
state. They are not waiting effects. Hidden deck/hand/ink/pile contents remain in
the existing viewer-safe known/unseen representation.

This snapshot changes inputs and records, not card rules, available actions,
optimizer/deck sampling, or the accepted G8 model. These tests are correctness
fixtures; they do not establish improved playing strength.
