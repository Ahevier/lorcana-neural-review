# Discovery observer telemetry, version 1

This is an additive file interface between Claude's Rust discovery pipeline and
Codex's local dashboard. Existing runs require no modifications. Add emission
only to future, separately versioned run sources; preserve active frozen runs.
The observer consumes these outputs and never supplies search or training input.

## CardNet comparison results

For a new direct `planner/runs/cardnet-compare-*` experiment, publish
`observer/comparison.json` atomically. The dashboard already reads starting-game
summaries and run logs; this optional file supplies measured comparison curves.
No active run needs to change for the dashboard update.

```json
{
  "format": "lorcana-cardnet-comparison/1",
  "status": "queued",
  "results": []
}
```

Each measured result has `arm` (`tokens`, `tokens-practice`, `parts`, or
`parts-practice`), `generation`, `score` (a fraction from 0 to 1), `interval`
(`[lower, upper]` or null), `games`, `metric`, `opponent`, and `phase`
(`development`, `training_gate`, `monitoring`, or `held_out`). Optional
`checkpoint` and `source` identify the original evidence. Status is `queued`,
`running`, `paused`, or `completed`; a saved status never establishes process
liveness. Keep different opponents, metrics and purposes separate. Empty results
mean no measured comparison results have been published. Final-test positions
remain closed; only publish their reporting results when the declared protocol
permits it.

## Location and publication

Within each direct child of `planner/runs/<run-id>/`, retain `protocol.json` with
its engine/catalog/checkpoint hashes, format and experiment scope. A new discovery
protocol uses `format: "lorcana-rust-discovery-protocol/1"` and
`decks: {"deck_search": true}`. Existing learning reports continue to work.
Optional new files:

- `observer/events.jsonl`: append one UTF-8 JSON object plus newline per event.
- `observer/decks.json`: a complete exact deck registry; replace atomically.
- `observer/packages.json`: the complete proposed-package registry; replace
  atomically. This keeps earlier attempts visible after events leave the bounded
  event tail.

Use stable ids and UTC ISO 8601 timestamps with timezone. Never edit a published
event in place; append a correction referring to its event id. A partial trailing
line may be ignored until completed. Keep large game traces in the producer's
existing run storage; emit ids and relative references, not all search nodes.
Paths must remain inside the run. Do not write secrets or credentials.

## Common event envelope

```json
{
  "schema": "lorcana-discovery-event/1",
  "event_id": "generation-003-complete",
  "at": "2026-11-20T02:10:00Z",
  "type": "generation_completed",
  "phase": "training",
  "data": {
    "generation": 3,
    "games_completed": 1200,
    "pilot_id": "main/ckpt-003",
    "population_size": 64
  }
}
```

This is a schema example, not a result. `phase` is mandatory and is either
`training` or `held_out`. Training-side gates are `training`; independent final
evaluation is `held_out`. Held-out outputs must not feed proposals, fitness,
archives, checkpoint selection, schedules or any learner.

## Events and useful data

| Type | Data to emit when available |
| --- | --- |
| `run_started` | purpose, bounded budget, engine/catalog ids, card-pool scope, start checkpoint, enabled capabilities |
| `checkpoint_created` | checkpoint id and parent, generation/round, training games/rows, wall time, current training-side champion and gate evidence |
| `deck_created` | deck id, parent ids, generation, pilot id, card changes, source (`random`, `mutation`, `mechanical_hypothesis`) |
| `deck_comparison_completed` | candidate/reference ids, pilot ids, search/adaptation budget, opponent distribution, seat/deal design, W/L/D/errors/unfinished, score and interval, retention reason |
| `generation_completed` | generation, totals, per-ink-pair allocation, distinct decks/cards/pairs tested, archive size, throughput and compute consumed |
| `interaction_nominated` | interaction id, card/effect ids, mechanical chain, nominating own-training game ids, observed legal sequences and preconditions |
| `interaction_tested` | interaction id, variants/substitutions, frozen pilot and opponent ids, budgets, samples, effect estimate/interval and limitations |
| `rules_verified` | interaction id, replay ids, engine/catalog ids, exact official URLs and rule/card-text references, verification result, unresolved dependencies |
| `package_proposed` | package id, source `ontology_hypothesis`, card/effect ids, proposed chain and its preconditions; this is not an execution claim |
| `package_practice_completed` | package and deck ids, actual attributed practice games/rounds, pilot ids and completion status |
| `package_assessed` | package/deck ids, before/after scores and opponents, actual practice allocation, retention decision and reason |
| `package_sequence_observed` | package id, own-training game/replay id, observed legal actions, prerequisites, and outcome; emit only for an actual captured sequence |
| `run_finished` | completion status, actual totals/budget use, final outputs, remaining limitations |
| `warning` | affected ids, reason, known defect or unresolved-rule dependency, severity |

`rules_verified` documents a specific verification result. It is not permission
to turn a statistical association into a causal claim or certify an entire deck.
Only explicit `official_sources` URL entries may be displayed as citations; never
invent them from a card name. Use these stable optional keys for discovery data:
`interaction_id`, `cards`, `description`, `game_ids`, `official_sources`,
`replay_ids`, `status`, `limitations`. Status and claims remain tied to their event.

For a score, use `score` in [0,1], `games`, `wins`, `losses`, `draws`, `errors`,
`unfinished` and `interval: [low, high]`; say whether the denominator excludes
any category. For matchups include `deck_a`, `deck_b` and `pilot_id`. Scores
without explicit comparable opponents/settings do not establish progress.

## Deck registry

```json
{
  "schema": "lorcana-discovery-decks/1",
  "decks": [
    {
      "id": "deck-003-012",
      "parent_ids": ["deck-002-007"],
      "generation": 3,
      "cards": [{"id": "<catalog-card-id>", "name": "<official card name>", "count": 4}]
    }
  ]
}
```

The registry example is intentionally incomplete as a playable deck. Actual
entries must contain the full exact legal list and copy counts. Report ink pair,
legality-check snapshot and mutation diff when available. Catalog id is the
identity; a display name is not sufficient to distinguish card versions.

## Package snapshot, version 1

```json
{
  "schema": "lorcana-combo-packages/1",
  "packages": [
    {
      "id": "<stable-package-id>",
      "phase": "training",
      "source": "ontology_hypothesis",
      "family": "<mechanism-family>",
      "status": "proposed",
      "description": "<structured effect-chain hypothesis>",
      "cards": [
        {"id": "<catalog-card-id-A>", "name": "<official name A>", "count": 3},
        {"id": "<catalog-card-id-B>", "name": "<official name B>", "count": 3}
      ],
      "chain": [],
      "evidence": [],
      "preconditions": [],
      "limitations": ["A graph match does not prove an executable or useful combo."],
      "execution": {"available": false, "reason": "No sequence capture in this runner."},
      "attempts": []
    }
  ]
}
```

This is a schema example, not generated discovery evidence. A package has at
least two distinct catalog ids. Copy counts are proposed minimum package counts
(1–4), not a complete decklist. `chain` and `evidence` retain exact ontology effect
ids, operation/event joins and source card text. Include unsupported conditions
and other uncertainty in `preconditions` and `limitations`; do not convert a graph
match into an official ruling.

Each `attempts` entry records `deck_id`, `generation`, `pilot_id`, `status`,
`practice: {games, rounds, completed}`, optional `before` and `after` measurements,
`retained` (boolean when decided), and `reason`. Each measurement contains `score`,
`games`, optional `interval`, `pilot_id` and `opponents` (deck ids), plus any
available W/L/D/error counts. Use null or omit unknown measurements. Attribute
practice games to the attempt accurately; a batch total is not automatically the
number of games played with every deck in that batch.

The dashboard labels these as package hypotheses and deck trials. Practice and
deck wins do not establish that the bot executed the proposed sequence or that
the package caused a performance gain. Before/after results are descriptive,
especially when pilot or opponent field changes. `execution.available: true`
means sequence observation exists; include its actual evidence and limitations.
Do not use that flag as a substitute for replay/action evidence or causal tests.
All new fields are additive. Older runs keep their explicitly empty package view.

## Acceptance for the first connection

Emit the files in a tiny bounded discovery smoke test. The dashboard must show a
real new deck, its parent and exact changes, a real completed comparison, a
checkpoint/generation update and an actual warning or explicitly empty discovery
state. These must be generated outputs, not hardcoded demo data. Keep emission
cheap and bounded; do not block gameplay on explanation generation. Existing
observer adapter tests and one browser check establish the interface before a
larger experiment. Add more output fields only for a concrete user-facing need.
