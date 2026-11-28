# Public runtime effects: implementation contract

Task ct-103095. This checkout starts at frozen c8d4d4a; existing experiments,
accepted G8, supplied decks and play servers remain untouched.

The verified input collision is recorded in the main lab's
planner/runs/argon-input-path-diagnosis-20261128/outputs/input-alias-002/reproduction.json
(SHA d9f997d7e48c08eb89da886052a0f57fb3f5daf810796b3a22f5b81e2ad4576b).
Three actual Next Stop Olympus casts A/B/A versus A/B/B produce identical full
Obs and all V6 MoveObs; the same challenge produces20 versus19 lore.

## Required boundaries

1. Engine provides a viewer-aware generic public-effect snapshot, tentatively
   `Game::cardnet_public_effects(viewer)`. Engine builder owns the exact exported
   structs/API and must send the initial concrete contract to the model builder
   promptly. Enumerate live AND scheduled effects, not merely current stat totals.
2. Include semantic definition/origin, controller, source/target/subject bindings,
   selectors/conditions, timing/start/end/phase, multiplicity and remaining uses
   whenever they can affect future legal play or outcome. Preserve exact public
   bindings when a source leaves play; do not attach an effect to a replacement
   permanent in its old slot. Do not expose hidden hand/deck contents or referee
   bookkeeping that a human could not know.
3. Inventory every runtime-effect storage family in Game/Perm/Trail and document
   which snapshot records preserve it or which existing input covers it exactly.
   Floating and granted triggers, timed/native modifiers, future grants,
   restrictions, barriers/delayed effects, reductions, next-entry effects,
   prohibitions, permissions and per-ability remaining uses are in scope.
   No card-name switches, silent dropping, unbounded-list truncation or opaque
   effect-ID-only neural representation. Reuse compiled card/rule semantics.
4. CardNet Obs, live inference, search observation, stored records, record
   validation/conversion and training forward/backward must consume the same
   versioned schema. Existing G8/old records remain explicit compatible legacy
   inputs; new observations must not silently lose effects through a legacy path.
   Preserve binding all the way into action scoring, including identical copies:
   a global bag of effects linked only to identical old entity embeddings is not
   enough. An attached effect must change that actor's representation.
5. Use generic semantic effect features with proper reference links and duration
   data. Existing shared card/ability readers may be reused; new learned paths
   must be active/trainable, with gradient and inference/training parity checks.
   Do not change unrelated architecture, optimization, sampling or rules.
6. Regression requirements: prior full-input collision distinguished after
   complete resolution; multiple independent effect families and copies; source
   departure/replacement; duration/consumption; live/record roundtrip; model
   sensitivity, finite-difference gradients, precomputed-inference parity;
   hidden-information/redeal invariance; legacy G8 and old record compatibility.
   Ensure current data collectors/trainers actually use the new schema, rather
   than only a test-only encoder. Old records lacking irrecoverable facts must
   not be claimed reconstructed without replay.

## Work split and execution

Engine builder: crates/engine/**, engine-facing tests, source-family inventory.
Model builder: crates/planner/**, model/obs/record/pilot integration and tests.
Root: interface coordination, integration review, acceptance and decision record.
Air operator: sole owner of heavy execution, bounded checks/builds/replays only.

All compilation, unit tests, engine execution and neural inference run on the
AC-powered Air. Pro source preparation/review is allowed. Never inspect
grok-guest or other external engine strategy. No paid/cloud compute. New files
and this private checkout may change; frozen old builds/corpora may not.
Deck mutations/search remain OFF; no long training or promotion before a
candidate proves stronger than G8. This repair first closes correctness/data
plumbing, not a claim of training improvement. Source decisions and results
belong on ct-103095 and this contract; no repeated audit rounds or new report-only
tasks. Each builder reports source ownership and exact verification needs to root.
