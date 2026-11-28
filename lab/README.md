# Lorcana interaction lab

A local ontology-backed rules engine, action planner, and experimental deck search.
The target is **recovering current Core meta decks from card rules without giving
the generator meta decklists**. That target has not been achieved: the benchmark
currently reports **NOT_READY**.

Python standard library only; no credentials, paid model, or database server is
needed to run it. Source data and generated outputs are included. No external
game-engine code was copied or integrated.

## Run

From this folder:

```sh
python3 run.py compile
python3 run.py plan --scenario examples/draw-sequence.json --depth 6
python3 run.py train --population 16 --generations 4 --games-per-pair 1
python3 run.py benchmark
python3 rules_audit.py
python3 -m unittest -v
```

The train command generates legal 60-card decks from the supported pool, mutates
them, and evaluates them in seat-balanced games against its generated population.
It uses a transparent, hand-written generic policy based on public state and the
player's own hand; the policy has no opponent hand or deck-order access. It does
not learn a strong playing policy, prove competitive strength, or read evaluation
decklists. The included 128-game run is a smoke experiment, not a significant
strength estimate. Training scores are based on different opponents and should
not be compared as a learning curve.

The scenario planner enumerates legal actions and choices within a bounded beam.
It contains no named combo recipes. Its included draw fixture deliberately starts
with two relevant cards; finding that sequence is a mechanics test, not discovery
of those cards from the full pool. It is full-information, single-turn search,
separate from the hidden-information match policy. Beam search does not prove
optimality.

The earlier card-pair finder remains available as a separate legacy experiment:

```sh
python3 lab.py build --format Core --as-of 2026-11-14
python3 lab.py search --format Core
python3 lab.py build --format Infinity --as-of 2026-11-14
python3 lab.py search Merlin --format Infinity --limit 5
python3 -m unittest -v
```

Core and Infinity are kept separate. The input snapshot was generated November 8,
2026. `--as-of` additionally excludes future releases, known rotation deadlines,
and known ban dates. It does not reconstruct historical legality or discover
changes after the snapshot. Tournament legality remains subject to official rules.

## What the ontology represents

The executable layer is `output/core/executable-graph.jsonld`. It contains typed
ExecutableCard nodes whose JSON program literals specify triggers, operations,
selectors, costs, optional choices, and keywords. `rules_catalog.py` compiles
complete supported card text into these programs, attaches source evidence, and
excludes the whole card if any ability is unsupported. `Engine` loads definitions
from this graph through `load_catalog`; it does not have a separate named-card
implementation table. The catalog, official rules PDF, ontology vocabulary, and
training code are hashed for reproducibility.

The following describes the original descriptive graph, which is retained:

`ontology.ttl` defines Card, Effect, Event, Operation, Cost, Condition, Restriction,
and InteractionCandidate, with typed relations. `output/*/graph.jsonld` is the
corresponding graph, including source text and explicit modeling status. The
namespace is a local example vocabulary, not an externally hosted standard.

The first supported operations are return-to-hand, ready, draw, and gain-lore.
Triggers distinguish being played, leaving play, and questing. Operations record
their targets, zone changes, and emitted events. Costs and restrictions remain
separate from rewards. Alternative triggers on one effect are alternatives,
not simultaneous requirements.

Example inference:

1. An effect returns another friendly character from play to hand.
2. That move emits a leaves-play event on the returned character.
3. A leaves-play trigger on that character can provide a reward.
4. The returned card can be played again, with another play cost, to access its
   on-play trigger.

The event's target must bind to the triggered effect's source. Two cards must fit
within two ink colors. Card pairs are not embedded in the matcher: rules match
individual effect text, then join their functional roles. This first implementation
does that join in Python and exports the same structured model as JSON-LD; it does
not run an OWL reasoner or arbitrary SPARQL inference.

## Discovery scope

The agreed four-track deckbuilding-and-piloting experiment, its public interface,
evaluator, bounded local budgets and current prototype limits are documented in
[EXPERIMENTS.md](EXPERIMENTS.md). Its pilots are separate from the legacy heuristic
training command and the running phone UI.

Executable Core coverage is now **1,227 / 1,227 unique eligible cards**, with no
whole-card exclusions. The pinned
November 8 card-text snapshot is evaluated at the November 14 cutoff. Three stale
rotation-date conflicts were explicitly corrected from the November 14 official
card gallery, with the original contradictions and compressed evidence retained
in `data/legality-corrections.json` and `references/`. They increase the eligible
denominator; unsupported legal cards remain in the denominator.

The official gallery's `deck_building_id` also proves that two pairs of differently
capitalized printing names represent the same cards. Canonicalizing those pairs
reduces both the previously reported eligible count of 1,229 and implemented
count by two. This fixes shared four-copy limits; it removes no unsupported card.
The catalog retains every printing ID, label alias, proof snippet, and source hash
under `official_card_identity` and `printing_aliases`.

The engine implements two-player setup, hand alterations, turn phases, inking,
ink/drop payments, card play from permitted zones, singing and Sing Together,
numeric/classification/Universal/Potato/Temporary/Duo/Combo Shift, hidden Boost cards,
Support, locations, simultaneous combat and batch effects, recovery, private
looks, public reveals, explicit player choices, applied abilities, physical source
references, conditional modifiers, durations, delayed triggers, and replacement
choices. Every whole card with any unsupported semantics is excluded.
The official [Takara Tomy/Ravensburger card Q&A](https://www.takaratomy.co.jp/products/disneylorcana/rule-faq/qa/?anchor=true&search_sort=card_number&word=),
updated September 2, resolves the final Duo/Combo location question: choose one
of the bases' original positions, including no location if a base was unlocated.
This is not movement. The catalog checksum includes the [pinned ruling evidence](references/takara-tomy-shift-locations-2026-11-14.json)
and its HTML snapshot hash. The earlier Roo, Baymax and three “other” questions
retain documented interpretations derived from the general rules and card text;
those five interpretations are not explicit card-specific FAQ rulings. All eight
decisions and their distinguishing tests are recorded in [the rules review](references/RULES_OPEN_QUESTIONS.md)
and [the resolution manifest](data/semantics-blockers.json). Independent rules
certification is still required.

Actions and activated abilities resolve separately from the trigger bag. Triggered
abilities survive their source leaving play. Every transition checks card
conservation, unique instance identity, and ink bounds. Unsupported cards are
rejected before constructing a match.

The following describes the narrower legacy pair finder:

The first two searches are bounce-and-replay rewards and readying to reuse an
exert-to-draw ability. Matching uses complete, deliberately narrow text templates.
Conditional, modified, or unsupported wording remains **unmodeled**. Effects on
cards with errata are withheld from inference pending review. Keyword abilities
and most triggered effects are retained but not interpreted.

All eligible cards are imported; only template-matched effects drive discovery.
The coverage counts in `provenance.json` describe that substantial gap explicitly.
This is a seed ontology and candidate finder, not an all-card semantic parser.

## Outputs

- `data/allCards.json`: unchanged source snapshot, all printings.
- `output/core/cards.json` and `output/infinity/cards.json`: eligible cards deduplicated
  by full name, with per-effect source text and interpretation.
- `output/*/graph.jsonld`: typed graph export.
- `output/*/candidates.json`: candidate pairs, binding evidence, suggested steps,
  costs and assumptions.
- `output/*/provenance.json`: snapshot date, SHA-256, format, cutoff and coverage.
- `output/core/executable-graph.jsonld`: executable ontology loaded by the engine.
- `output/core/executable.json`: readable compiler inventory and exclusion reasons.
- `output/core/plan.json`: bounded scenario search and legally replayed actions.
- `output/core/search-run.json`: generated population, training seeds and hashes.
- `output/core/search-run-replay.json`: one replayable generated-deck match.
- `output/core/search-run-best-deck.txt`: top training-ranked deck for inspection;
  it is not a recommended competitive deck.
- `output/core/benchmark-report.json`: readiness gates and held-out card coverage.
- `output/core/rules-coverage.json`: complete accounting of unsupported cards and
  source-text patterns, plus rule references for implemented mechanics.
- `output/core/transition-checks.json`: seeded randomized legal sequences,
  state invariants, and deterministic replay checks.
- `output/core/test-results.json` and `test-results.txt`: full regression result,
  test log, and matching catalog/implementation hashes.
- `output/core/verification.json`: current test, replay, smoke-run, source-anchor,
  and readiness results tied to one catalog and implementation snapshot.
- `data/semantics-blockers.json`: the eight reviewed questions, resolved
  interpretations, exact remaining exclusions, and primary-source anchors.

The printed ink cost sum is a browsing aid, not a turn cost or strength score.
For bounce-and-replay, the target starts in play; its initial play and reward are
outside the described pass. The target reward count covers only its return and
subsequent replay. Source rewards are listed separately. Another pass is not
assumed to be possible.

## Validation and limits

Behavioral tests check rediscovery of Mim/Rabbit, ink-color limits, duplicate
printing identity, release/ban filtering, preserved conditional text, and the
distinction between a quest prohibition and an exert activation. These test the
finder's behavior; they do not prove every suggested sequence legal.

The engine implements the pinned two-player Core pool. Independent rules review
is still required. Tests cover
rules boundaries, state invariants, generic planning, deterministic replay,
hidden-information access, label-independent decisions, and evaluation gates.
They do not prove tournament correctness or playing-policy quality.

`test_rules_conformance.py` adds synthetic semantic fixtures derived directly from
the pinned official rules. Unlike parser checks, these state expected numerical
outcomes and timing boundaries without depending on recognizing a named card.
The most recent full suite has 894 unique tests, including the experiment harness and policy prototypes. `rules_audit.py` records randomized
transitions over 48 seeded games, checks replay equality, and verifies execution
does not mutate the ontology catalog. See `output/core/transition-checks.json`
for the catalog and implementation hashes from the latest audit. These checks
are not independent rules review.

The correctness expansion fixed several boundaries: independent instructions
survive an unavailable target; conditional follow-ups remain gated; combat damage
uses pre-damage conditions; state checks repeat after aura loss; end-turn expiry
and its triggers finish before changing players; and historical drop payments
remain available after their source leaves play. Independent sentences retain
their own conditions and optional choices. Ready steps update all cards before
readied triggers are observed; instructed-play effects follow rule 6.7.8.
Dealt and taken damage are distinct under rule 1.9.5, including damage reduced
to zero and affected-player replacement choices.

The legacy pair finder's `candidate_not_simulated` outputs remain unvalidated by
the new engine unless explicitly replayed. No novelty search is implemented.

## Meta-deck success test

`evaluation/protocol.json` freezes a proposed success definition before any meta
match. It requires full eligible-Core and reference-deck coverage, at least six
reference decks across three events and three archetypes, independent rules
review, and validation against multiple playing policies. The initial evaluator
contains three distinct tournament reference decks from a November 8 event; that
single-event sample is insufficient and is labeled accordingly.

Generation accepts only card/rules programs and self-generated games. There are
no decklist seeds, popularity weights, named-card bonuses, or archetype recipes.
The evaluator is imported only by the benchmark route. Input isolation is a
program boundary, not a claim that the developer or pretrained models have never
encountered deck information; the evaluator's reference pages have been inspected.

Once readiness is satisfied, structural recovery requires at least 70% card-copy
overlap for three distinct reference archetypes among the first ten frozen
candidates. Separately, the highest training-ranked deck must have a paired
bootstrap 95% lower score bound of at least 45% against the held-out suite, using
500 seeds per opponent and both starting seats. Unresolved games count as zero
and must not exceed 1%. Seed blocks, rather than individual correlated games, are
bootstrapped. These are experimental acceptance thresholds, not universal proof of
meta strength. The match runner currently supplies one baseline policy, so the
multiple-policy gate remains unmet.

If any readiness gate fails, no meta matches run and no success claim is emitted.
Training and evaluation seeds must be disjoint, and code/catalog/run hashes must
match. Further holdout-driven tuning invalidates that holdout; use a fresh suite
for a new confirmatory experiment.

The card-coverage prerequisite is met. Next work is independent rules review,
stronger playing policies, validation against multiple policies, and an adequate
independent evaluation sample. Complete card coverage and smoke self-play do not
establish recovery of the Core metagame.

## Sources and attribution

- [LorcanaJSON](https://lorcanajson.org/) and its
  [project repository](https://github.com/LorcanaJSON/LorcanaJSON) supply card data,
  ability breakdowns, clarifications, and format flags.
- [Official Lorcana resources](https://disneylorcana.com/en/resources/) link the
  [October 2026 comprehensive rules](https://files.disneylorcana.com/CRUpdate_EN_Oct-2026.pdf).
  A pinned reference copy is in `references/`; its text is not encoded in full.
- Tournament reference sources are recorded per deck in
  `evaluation/current-core.json`, for evaluation only.

This is an unaffiliated local research prototype. Card text and characters belong
to their respective rights holders; this repository does not grant rights to the
source dataset. No card images are downloaded or bundled.
