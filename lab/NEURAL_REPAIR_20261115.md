# Neural repair investigation — November 15, 2026

**Update after the completed window (23:08 ET): the early recovery did not establish sustained learning.** The last scheduled comparison, frozen around 19:24 ET after 15,560 actual compact-phase training games, completed all 768 games without errors. Rich compact won **91–101 against its phase-start policy, 85–107 against legacy, 99–93 against its matched legacy-input control, and 94–98 against original PPO**. Every seed-block win-rate interval included 50% (legacy upper bound exactly 50%). Earlier advantages against PPO did not persist on the later fresh banks; different banks and changing opponents prevent treating the stage-to-stage numbers as a paired learning curve. The word “repair” described an implemented candidate, not a demonstrated solution to the learning plateau.

All seven training workers exited at the authorized 20:24 deadline, with zero recorded errors. Rich compact ended with 24,254 actual compact-training games in addition to 191,007 inherited legacy games. Its terminal checkpoint is newer than the last evaluated checkpoint and has not been evaluated by that scheduled report. No new training was launched for this review.

[Last scheduled raw results](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/run/evaluations/matched-continuation-final/result.json) · [Concise terminal/evaluation summary](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/final-evaluation-summary.json)

Historical snapshot at 18:02 ET: the compact repair is actively training alongside all five original bots. Its first independent confirmation completed **768/768 games with zero errors or unresolved games**. It beat the saved original PPO learner **116–76**, tied the contemporaneous legacy control **96–96**, went **92–100** against its matched legacy-input training arm, and **99–93** against its compact-phase starting policy. This recovers the legacy level of play and improves on the original PPO checkpoint on this test; it does **not** establish that the added inputs outperform legacy learning. A continuing matched control is also training for later independent checks.

This report separates mathematical checks, training-side development selection and independent frozen comparisons. Passing tests or winning more development matches is not proof of stronger play, competitive decks or meta recovery.

## Scope and safeguards

The Lorcana engine and card semantics were not changed for these repairs. No external engine implementation, tournament deck, meta label, preferred-card list, archetype recipe or recommended curve was supplied to learning. Training and development opponents came from the neural family's own chronological checkpoints and self-generated legal decks. Repairs made no paid API calls or model downloads.

Development selection rules were recorded before inspecting their development outcomes. Fresh frozen comparisons used separate evaluation seeds, identical mirror decks and balanced starting roles, with `learn=False`. Those results did not update learner weights, deck fitness, outcome memory or the automatic development selector. They are reported here and motivated further investigation; this is iterative research, not a claim that every architectural hypothesis was conceived without seeing earlier failures. Each new confirmation needs fresh data.

Every repair has a separate frozen source tree. The live main source and earlier frozen trees were not edited in place. The main supervisor retained the original neural, legacy neural control, PPS, Voyager and Switch workers. Failed auxiliary checkpoints and their results were preserved. The first auxiliary repair is now stopped; the second was interrupted after its negative confirmation. Neither failure replaced the original control. The original authorized deadline remains **20:24:05 ET**.

The current compact branch explicitly starts a new **neural-family phase** from the chronologically latest saved legacy neural-control state. Its actor/critic parameter hash is unchanged at transfer; no checkpoint timestamp was chosen by evaluation score. This is not transfer from PPS, Voyager or Switch. Inherited lifetime counters are labeled as inherited experience, not new compact training wins.

The concrete diagnostic findings were a healthy but frozen inherited actor, heavy saturation in the wider residual branch, and approximately three times fewer completed games per resource budget. No gradient-sign bug or gross opponent imbalance was found. Unfreezing alone failed its matched test. The successful repair so far is a conservative neural-family restart using the working legacy weights and update rule, with zero-initialized scaled extra inputs. The individual causes are not fully isolated; the independent evidence supports this replacement over the saved PPO policy, while continued improvement beyond legacy remains to be established.

## Starting observation

The new residual PPO learner had not demonstrated an advantage over the legacy per-episode SGD learner. In an early literal mirror comparison it won **27 of 64** matches; legacy won 37. All matches completed. Exact evaluation of the empirical 16-seed-block bootstrap distribution gave a new-learner win-rate interval of **34.375–50.0%**. This is a bootstrap interval, not an exact frequentist coverage guarantee.

The contemporaneous common-opponent comparison also showed no advantage: 26 versus 28 wins on the same 52 completed matchup slots per pilot, with 12 additional administratively unplayed slots each. The prespecified all-64-slot paired difference was −3.125 percentage points, with interval −10.9375 to +6.25. The six-common-deck secondary pool was tied. Administrative evaluator allowance exhaustion was not an actual bot loss or a model-inference failure.

At that freeze the learners had used approximately the same elapsed wall and CPU budgets, but the new learner completed **9,696** new training games versus **29,600** for legacy control, approximately 3.05 times fewer. This is a throughput observation, not an inference from training win counts about playing strength.

Evidence: [literal comparison and canonical interval](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/run-r2/evaluations/on-demand-20261115-1526/head-to-head/canonical-analysis.json>), [matched common-opponent analysis](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/run-r2/evaluations/on-demand-20261115-1526/neural-comparison-independent.json>).

## Attempt 1: terminal-credit and feature-encoding investigation

The hypothesis was that bootstrapping, normalization over only four correlated terminal trajectories and expensive repeated feature encoding could impair learning. It was a hypothesis about this implementation and workload, not a finding that GAE is mathematically wrong.

Finite differences on an actual own on-policy batch agreed with the analytic gradients at checked coordinates in all ten parameter families; the largest discrepancy was **2.11 × 10⁻¹¹**. No actor/critic gradient-sign bug was found. The clipping, entropy, value-loss and Adam ascent directions were coherent. Four completed rollouts kept their behavior weights frozen before the update.

An audit of eight consecutive own four-game cohorts contained 32 completed games and 1,095 nonforced decisions. Raw GAE had 98 sign disagreements with the sampled terminal-return-minus-value advantage; centered/standardized GAE had 260, and centered/standardized full-terminal advantages had 222. Raw full-terminal advantages had none by construction. Critic explained variance was uneven, ranging from −0.208 to +0.837, with median +0.494 among mixed-outcome cohorts. Whole-batch gradient alignment stayed positive in every cohort. These observations establish substantial changes to the sampled credit signal, not that all such changes are erroneous or that they caused the performance deficit.

The isolated implementation exposed full-return/GAE and normalization flags, preserved forward weights, optimizer moments and RNG, and added an exact-content feature cache. The cache preserved feature values and probabilities; a separate encoding workload improved 2.79 times. That was not a guarantee of whole-campaign throughput improvement.

Four arms each trained for 512 completed own games and received 96 own-development fitness matches:

| Estimator and normalization | Training wins / 512 | Development wins / 96 |
| --- | ---: | ---: |
| GAE 0.95, centered and standardized | 344 | 50 |
| Full terminal return, centered and standardized | 325 | 50 |
| GAE 0.95, raw advantages | 329 | 52 |
| Full terminal return, raw advantages | 328 | 51 |

All development games completed without errors. The prespecified selector chose raw GAE 0.95. Its development advantage over the centered GAE control was only 2/96; the paired interval crossed zero. It was not evidence that the full-return hypothesis or normalization change had improved independent strength.

A fresh confirmation then completed all **192** scheduled mirror matches: the selected branch won **45–51** against the contemporaneous pre-fix neural learner and **26–70** against legacy control. The repair had continued for 48 completed games beyond its selected 512-game checkpoint when frozen; the contemporaneous controls had different training exposure. This comparison did not isolate estimator quality under equal training data. It nevertheless failed to establish the requested playing-strength improvement.

A later independent early check completed another 192/192 games: the first repair won **26/96** against the saved original PPO and **6/96** against legacy. Its worker cleanly saved and stopped with 4,820 continuation games and zero errors; the monitor was also stopped. The five original workers continued. This failed branch remains available as evidence.

Evidence: [mathematical findings](</Users/alexhevier/Downloads/brain/lorcana-lab/output/repairs/neural-math-20261115/MATH_FINDINGS.md>), [eight-cohort audit](</Users/alexhevier/Downloads/brain/lorcana-lab/output/repairs/neural-math-20261115/multi-batch-credit-audit.json>), [prespecified selection and all arm results](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1600/selection.json>), [fresh confirmation](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1600/run/evaluations/post-repair-confirmatory/result.json>).

## Attempt 2: unfreeze the legacy actor and critic

Code inspection established a structural difference: the residual PPO learner froze its inherited legacy actor and critic, while the legacy control kept refining them. Own-training backpropagation showed that the old path was healthy and had nonzero unused gradients; saturation was not eliminating it. This made unfreezing a reasonable candidate. It did not establish that freezing was the cause of inferior play.

Architecture 4 added trainable legacy actor `L/lb/lu` and critic `lv/lvb` tensors. Migration preserved initial forward predictions, residual information, optimizer state, RNG and the selected raw GAE 0.95 configuration. The frozen-prior arm excluded these tensors from gradient clipping, Adam moments and step counters; regression tests matched the actual previous implementation's updates bitwise. Legacy checkpoint fields exported the current prior, and architecture-aware dispatch retained full residual inference.

The two arms each completed 1,024 own training games and 96 development matches:

| Legacy path | Training wins / 1,024 | Development wins / 96 |
| --- | ---: | ---: |
| Frozen | 668 | 41 |
| Trainable | 639 | 44 |

The prespecified selector chose trainable, but its three-win development margin had a paired interval crossing zero. A fresh confirmation froze the selected checkpoint and completed all **288** mirror matches:

| Comparator | Repair wins | Comparator wins |
| --- | ---: | ---: |
| Matched frozen-prior arm, also trained 1,024 games | 30 | 66 |
| Contemporaneous legacy control | 18 | 78 |
| Contemporaneous original residual neural learner | 30 | 66 |

There were no unresolved games or errors. Against the matched frozen-prior control, the repair-minus-control rate was −37.5 percentage points, with seed-block interval −50 to −25. The unfreezing repair was therefore not promoted as stronger, and its auxiliary worker was stopped.

A separate own-training risk probe found the first full-prior update moved `L` by 3.11% of its initial norm, roughly 9.6 times the legacy SGD scale comparison on those observed trajectories. Its mean prior-only KL was 0.0039 and all observed epoch guard values stayed below 0.03. That probe did not demonstrate catastrophic instability, identify the cause of the failed confirmation or select a new learning rate.

Evidence: [unused-path gradient audit](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/diagnostics-20261115/neural-live/prior-gradient-report.json>), [own-development selection](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1638/selection.json>), [fresh matched confirmation](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1638/confirmation-freeze/evaluations/initial-confirmation/result.json>), [step-size risk probe](</Users/alexhevier/Downloads/brain/lorcana-lab/output/repairs/neural-prior-risk-20261115/risk-audit.json>).

## Attempt 3: compact expansion of the legacy SGD learner

The current hypothesis is narrower: retain the working legacy learning family and update schedule, while adding richer public inputs without the large residual PPO head. It is a new neural-family phase, not continuation of a failed PPO checkpoint disguised as the original control.

Architecture 5 inherits the legacy 16-hidden-unit learner. Its extra matrices start at zero:

`h = tanh(x_old W + b + (g × x_extra) extra_W)`

`V = sigmoid(s_old v + vb + (g × s_extra) extra_v)`

The actor inputs split into 124 legacy and 388 additional dimensions; the critic inputs split into 40 and 88. The old dot products stay separate so their reduction order is preserved. The model uses the legacy learning rate 0.03, one terminal episode per SGD update, all-step normalization, component clipping at ±20, and the original sigmoid/MSE value derivative. It has no PPO ratios, Adam, entropy bonus or extra policy head.

The fixed extra-feature gain is **1/√8 ≈ 0.353553**. It was chosen from an unlabeled feature-energy check: action-centered extra-input energy was about eight times the legacy input energy. It applies uniformly to actor and critic extras and appears in both forward computation and the corresponding derivatives. It was not selected using win outcomes, cards or matchups.

With extra actor weights zero, inference follows the exact legacy feature path and avoids rich encoding and catalog hashing. A true rich-feature update still computes every extra gradient, so the fast path cannot prevent learning. Once the extra actor matrix is nonzero, inference uses the richer features. The disabled arm delegates directly to the original legacy update implementation.

Checkpoint metadata records architecture 5, feature capability version 2, `rich_features`, the gain and `rollout_batch_games=1`. Legacy architecture 1 migration preserves chronological weights, RNG, counts and deck history. Architecture 5 restores learned extra matrices. Architectures 3/4 retain their existing historical inference class; they are not silently stripped into the compact learner.

The complete verification tree passed **1,025 tests**. Focused checks establish initial action/replay/RNG equivalence, exact old-field first updates while new inputs learn, a bitwise legacy-disabled control, finite differences for old and extra gradients, correct gain handling, one-game frozen-rollout updates, and exactly-once journal recovery.

The recorded training-side protocol compares `legacy_inputs` and `rich_inputs`, with 1,024 completed training games and 96 development slots per arm. Only own neural-family opponents and self-generated legal decks supply development outcomes. The selector requires zero training errors and at least 90 completed development slots; its tie rule was recorded in advance.

Both compact arms finished all 1,024 training games and 96 development matches with zero new errors or unresolved outcomes:

| Input condition | Training wins / 1,024 | Development wins / 96 | Training CPU seconds |
| --- | ---: | ---: | ---: |
| Legacy inputs | 726 | 9 | 315.94 |
| Rich inputs | 712 | 11 | 462.06 |

The predeclared selector chose rich inputs, 11–9. The development schedule uses generated learner decks against each own opponent's retained deck, so these low absolute rates are not literal pilot mirror scores. The two-win difference is small; an eight-block bootstrap interval for rich-minus-legacy was 0 to +5.21 percentage points, touching zero. It was not a strength claim.

The selected **fixed 1,024-game checkpoint** and matched control were copied into evaluator-only freezes. A fresh 32-seed-block, three-generated-deck-bank test then ran both starting roles against four opponents, 192 games per comparison. All 768 scheduled games completed, with no draws, errors, unresolved or unplayed slots:

| Comparator | Repair wins | Opponent wins | Repair win-rate 95% seed-block interval |
| --- | ---: | ---: | --- |
| Original PPO learner, saved contemporaneous state | 116 | 76 | 54.69–65.63% |
| Legacy control, saved contemporaneous state | 96 | 96 | 45.83–54.17% |
| Matched legacy-input arm, also 1,024 own games | 92 | 100 | 43.75–51.56% |
| Compact-phase start, inherited legacy policy at 191,007 games | 99 | 93 | 47.40–55.73% |

The result supports recovery relative to the original PPO checkpoint on these mirror banks. It does not show improvement over the legacy control, the matched legacy-input arm, or the phase-start policy. The warm start reuses the better-trained legacy neural-family weights rather than the original PPO weights, so this comparison does not isolate the causal effect of a single algorithm, network-size, scaling or credit-assignment change. These are frozen piloting results on three generated decks, not a deckbuilding or competitive-meta result.

Continuous rich training launched at **17:50 ET**, PID 45640, with the selected native checkpoint. A matched legacy-input continuation launched at **17:56 ET**, PID 47269, independently of the confirmation outcome. Both use the same frozen production source, new continuation seed, single-game SGD, and original deadline. The control started 402.5 seconds later, and the richer model is slower, so later results must report both exposure and resource differences rather than imply equal experience.

Deployment verification observed eight newly completed games produce eight parameter updates and eight optimizer batches, with zero new errors, unresolved games, or pending completed rollouts. At that saved check, lifetime experience was 191,007 inherited legacy games + 1,024 compact ablation games + 168 continuation games; the 191,007 inherited games are not credited as new repair training. All five original workers, the supervisor and local model server remained running. The main active-campaign pointer and live source were unchanged.

The rich matrices learned: extra actor weights went from zero to norm 0.11807 (5,936/6,208 nonzero), and all 88 extra value weights became nonzero. On 263 own training choice views, removing only the learned actor extras changed the highest-probability action on 7.60% of views, but mean Jensen–Shannon divergence was just 0.000265. Hidden activations beyond |0.95| occupied 0.034%, compared with the much greater saturation observed in the old residual head. These are representation diagnostics, not playing-strength evidence.

A separate initial-policy inference probe ran eight paired generated mirror games with learning disabled. Compact zero-extra and residual-head variants had identical actions, outcomes and replay hashes in every pair (696 actions per variant). Compact used 2.1855 CPU seconds versus 2.5892, a 15.6% reduction on this narrow startup probe. Once extra weights learn, the rich encoder runs; this is not a claim of that same speedup for trained rich-model campaigns.

Evidence: [compact source](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/source/neural_compact.py>), [phase and warm-start provenance](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/experiment.json>), [prespecified compact selection protocol](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/selection-protocol.json>), [full verification log](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/full-suite.txt>).

## Independent compact implementation review

No material correctness concern was found in the reviewed gradient, shape, gain or update paths. The review checked that:

- Actor and critic slice boundaries agree with the feature layouts, and the gain is differentiated once rather than omitted or applied twice in the extra gradients.
- Extra-zero initial predictions and first old-field gradients match legacy; the rich update still runs when the inference fast path is active.
- Terminal advantages use the same pre-episode weights as the rollout, with one model/deck-fitness update per completed episode. Unresolved games do not train.
- The disabled feature flag preserves original SGD, RNG and bookkeeping; enabled matrices and gain survive checkpoint/factory restoration.
- Dynamic batching preserves four-game behavior for historical PPO learners while compact learners update after one game. Durable recovery does not apply a terminal outcome twice.

This is an implementation review supported by tests, not a proof of statistical generalization or complete formal correctness.

## Frozen roots and retained evidence

| Phase | Frozen source | Primary status/evidence |
| --- | --- | --- |
| Main experiment | [run-r2 archived source](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/run-r2/executed-source>) | [Supervisor status](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/run-r2/status.json>); original workers retained |
| Repair 1 | [source1](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1600/source>) | Development choice did not establish improvement; auxiliary now stopped |
| Repair 2 | [source2](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1638/source>) | Negative matched confirmation; worker stopped, checkpoints retained |
| Compact repair 3 | [source3](</Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/source>) | Training; 768-game initial confirmation complete; no advantage over legacy established |

The failed results remain part of the record. The engine, evaluation fixtures and original bot populations were not replaced to make a repair appear successful.


## Continuing comparison

The continuing control and independent matched monitor are live. Monitor PID **47915** replaced only the idle default auxiliary monitor; no training worker was signaled. Its finite evaluations are scheduled for **18:35:04 ET** and **19:24:05 ET**, each with 768 fresh mirror games against the matched continuing control, original PPO, legacy control and immutable compact-phase start. It freezes checkpoints at measurement time, uses fresh globally reserved seeds and never feeds outcomes back into training. Seven focused scheduler/guard tests passed and were independently rerun. All source/evaluator hashes are guarded.

At the 18:01 deployment check, the rich branch had 2,528 actual compact-phase completed games (1,024 pretraining + 1,504 continuation), and the control had 1,976 (1,024 + 952). Both had zero errors and no pending completed episodes. The original five workers remained in training with zero recorded errors; Switch was in a long local-model game with the model log still advancing. This is a health snapshot, not a strength measurement.

The repair executes from its frozen source3 directory; live ROOT source remains unchanged so the original campaign's source guards remain valid. For progress, use the separate active repair pointer below, which identifies the rich learner, matched control, monitor, result paths and original deadline. The main active-training pointer continues to identify the original five-bot campaign.

## Current run and evidence links

- [Compact development selection](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/ablation-selection.json)
- [All 768 independent confirmation rows and frozen checkpoint hashes](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/confirmations/selected-1024/selected-run/evaluations/initial-1024/result.json)
- [Deployment verification](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/deployment-verification.json)
- [Own training and learned-input audit](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/own-training-audit.json)
- [Exact inference probe](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/inference-probe/report.json)
- [Independent source/full-suite verification](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/verification.json)
- [Matched monitor state](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/matched-monitor-state.json); [matched deployment verification](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/neural-repair-20261115-1720/matched-deployment-verification.json)
- [Separate active repair pointer](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/active-neural-repair.json); [main campaign status](/Users/alexhevier/Downloads/brain/lorcana-lab/output/experiments/second-window-20261115/run-r2/status.json)

Training remained local, with **$0 paid spend**, and stopped at the original **20:24:05 ET** deadline. No engine or card-rule changes were required for this repair.


## Review of Claude's independent assessment

Claude's central criticism is supported: correct update arithmetic and a victory over another learner do not establish sustained improvement beyond a simple strategy. The compact branch did not demonstrate such improvement in its later scheduled test. My earlier “repaired” wording was too strong for the learning plateau; the changes were implemented candidates with useful mechanical properties, not a verified solution to that plateau.

The strongest additional finding is practical exploration starvation. Compact starts with exactly the legacy actor probabilities and adds neither an entropy term nor an exploration floor. Zero extra weights preserve any inherited near-zero probability of challenging. Richer inputs remove a representational collision, but that alone does not cause rare actions to be sampled or their usefulness to be learned. Legacy quest and same-character targetless activation can indeed produce identical feature rows; the richer encoding distinguishes the action kind. Challenge already has a separate legacy kind slot, so that collision is not an explanation of challenge collapse by itself.

Claude's retained diagnostic artifacts show 200 completed games per ladder cell and a fixed-deck learning-rate result of 59/100 at learning rate 0.03 versus 83/100 at 0.3 after 1,000 training games, from the same initial 63/100. This supports a narrow learnability and learning-scale conclusion. It is one initialization, one deck and a repeatedly reused 50-seed evaluation panel, without per-game rows or final frozen checkpoints in the retained JSON. It does not establish 0.3 as a safe global rate or learning beyond quest-first, which scored 99/100 on that fixed deck. The ladder's identical-script comparison was 57.5%, and dependent deck/seat blocks mean a universal “under seven points is noise” rule is inappropriate. These caveats limit precision, not the value of adding simple evaluation yardsticks.

There is also a ladder-interface caveat: restored pilots keep their training `own_deck` field while the games use different ladder decks. Neural choices currently ignore that field, but PPS/Voyager can use retained model/deck context; their exact ranking deserves confirmation with correctly rebound factory inputs. This does not negate the basic neural learnability or exploration findings.

The overnight last-eight-opponents critique is historically correct. The second-window and compact code already have balanced uniform/current/history cohorts and a temporally spaced 32-entry reservoir plus lineage anchors. The newer run therefore cannot be diagnosed as still using only the last eight near-identical snapshots. That broader league has not by itself demonstrated improvement. Four-game deck/program fitness remains noisy; its selection problem should be distinguished from stochastic-gradient batching, where a small batch is not automatically mathematically invalid.

There is no time-discounted win objective in legacy, PPO or compact. PPO's lambda 0.95 is GAE trace decay, not a terminal-reward time discount. A turn discount would change the objective from probability of winning to expected discounted winning, and could prefer a faster but riskier line over a slower, more reliable win. It is an optional objective experiment, not a neutral correctness repair. Likewise, higher challenge probability in PPO does not isolate entropy as its cause because several architecture and optimizer choices also changed. Softmax starvation is practical rather than a hard impossibility: finite logits retain positive probabilities and unchosen logits also receive gradients.

The next useful experiment is a controlled curriculum on a small fixed set of generated legal decks, with deck search disabled in the actual games, fresh independent initializations, explicit exploration diagnostics and replicated learning-rate/entropy conditions. Training opponents must remain own-generated historical policies and uniform random; quest-first and the existing handcrafted heuristic remain evaluator-only. Use separate development and fresh final panels, retain every game row and checkpoint hash, measure strength and action probabilities as well as throughput, and reintroduce noisy deck search only after policy learning is demonstrated. Persistence overhead should be benchmarked separately and reduced while retaining exactly-once recovery. No new training or executable source changes were made during this review.

Claude's original scripts, aggregate results, logs and user-pasted text were preserved under [output/reviews/claude-20261115](/Users/alexhevier/Downloads/brain/lorcana-lab/output/reviews/claude-20261115), with a [provenance manifest](/Users/alexhevier/Downloads/brain/lorcana-lab/output/reviews/claude-20261115/provenance.json). They were inspected, not rerun or imported as training inputs.
