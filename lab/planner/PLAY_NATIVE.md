# Play the native bot

## Current champion and top ten decks, November 26

Open [the champion table](http://127.0.0.1:8774/), or use **Champion & top 10 decks** on the dashboard.
After a restart, double-click [Play Offline.command](/Users/alexhevier/Downloads/brain/lorcana-lab/Play%20Offline.command)
in the lab folder. `python3 -B -m planner.offline_play` starts or reuses this local service.

The recommended model is **Air G8**, checkpoint **Air-G8-net-008**. It won **52.1%**
of 4,032 paired comparison games against Pro G10 (95% interval 50.6–53.5%). The immutable
model and selection record are in `planner/play_champion/air-g8/`. A005 controls were still
running when this selection was pinned. This is the current supported champion selection,
not an all-opponent guarantee. T39-D, T7 and T11 remain selectable as earlier models.

The home page shows the **top ten distinct evolved decks from the latest completed Air G8
development field**. Each has card pictures, a cost curve, its measured result and opponent
field, plus full-list, copy, use-as-your-deck and play-against controls. The ranking uses the
same six opponents and 96 games per deck; it excludes human reference lists and reserved
final-test results. These are discovery-field standings, not tournament rankings. Their
measurements predate the new winning-turn safeguard. The reproducible bank is
`planner/play_discovery_decks.json`, exported by `planner/build_play_deck_bank.py`.

Everything needed is on this Mac: the page, model weights, encoder, card meanings, Rust
engine and all 1,227 Core card pictures. Internet is unnecessary while the local server
runs. Human games do not train the model. Both decklists are public; hidden hands and draw
orders remain private. CardNet uses persistent observed-card memory, 64 simulations,
cpuct 0.75, fpu 0.2, known-information re-deals, value mulligans, the parts reader with
residual on, and certified-winning-turn/2. Each game freezes its model and configuration.

The service runs on **8774**, using `planner/.runtime/offline-champion` and its own cookie.
Earlier services on 8772 and 8773 stay running to preserve existing matches. Their setup
page links explicitly to the new champion table without redirecting or replacing a game.
The launcher does not restart them. `python3 -B -m planner.offline_play --check` verifies
local readiness without starting a server or downloading anything. Keep the lab folder,
worktrees and pinned model files in place. Restarting any service clears its in-memory
matches, so reuse the launcher rather than stopping an active service.

Validation and deployment evidence: `output/analysis/website-champion-20261126/`.

New games also show descriptive payment choices (the exact ready-ink/ink-drop
allocation) and printed effect text for all 17 Core modal cards. For example,
Willow's discounted play can offer **Spend 0 ink drops + 1 ready ink** versus
**Spend 1 ink drop + 0 ready ink**. These are ways to pay, not two printed Willow
abilities. Refresh the page and start a new game to use the updated native
presentation. Existing native matches keep their old process and labels.

## Watch the champion play itself, November 26

Use **Watch bot vs bot** in the page header or open [watch mode](http://127.0.0.1:8775/#watch).
Choose a bot-discovered or collected tournament deck for each side and who goes first. The
tournament library contains 2,335 distinct exactly-60-card lists across all 15 ink pairs.
Search by player, event or colors; inspect cards and source provenance before starting.
The default is discovered #1 against the documented Amber/Emerald Bern CCQ winner.
These are Air G8 exhibitions using human decklists, not replays of human decisions. Both sides use the frozen
Air G8 model at 64 simulations with the same winning-turn safeguard. Each side retains its
own player knowledge; the viewer's ability to see both hands does not reveal them to the
opposing bot. Draw order and private look/search annotations stay hidden.

New exhibitions start at Normal speed. **Pause**, **Next move**, **Resume** and the speed
selector control playback. Each request advances one decision; the browser waits for its
animation before requesting another. Hiding the page or opening setup/history pauses it.
**Stop watching** closes only that exhibition's process. Human games remain open.

The watcher runs separately on 8775, with runtime files in `planner/.runtime/watch-play`.
The offline launcher starts or reuses both services. To start just the watcher, run
`python3 -B -c 'from planner.offline_play import start_watch; start_watch(open_browser=True)'`.
Its isolated native adapter is in `worktrees/planner-watch-native`; no existing human-play
binary or active training/evaluation input is replaced. Evidence is in
`output/analysis/watch-mode-20261126/`.

## Earlier finishing-quest safeguard, November 26

New CardNet games now use `certified-finishing-quests/1`. If a legal quest immediately wins according to the engine, the pilot takes a certified winning quest even when its search preferred another move. This uses public lore and a knowledge-safe verification copy; it does not read unknown hands or deck order.

The loaded model and its 64-simulation search settings are unchanged. This is a pilot safeguard, not newly learned network skill. The native configuration declares its version, and the public snapshot reports aggregate available/override counts. Multi-action winning lines, other ability finishes and quests waiting for payment choices are outside this certificate.

The binary was replaced atomically; existing per-game processes and all play servers were left running. Existing matches keep their old executable. Start a new match to receive the guard. The previous executable and complete validation record are saved in `output/analysis/immediate-win-20261126/`.

## Earlier native table

Open [Ink & Lore](http://127.0.0.1:8772/), or use **Play the bot** on the [dashboard](http://127.0.0.1:8781/).

Choose **Confirmed champion · T7-same** or **Latest completed T11 · experimental**. T11 is not yet confirmed stronger than T7. The latest role selects a verified, logged completed checkpoint when a game starts and pins it for that entire game. The exact checkpoint is shown beside the bot. At deployment it was T11-b3-net-005; later completions are available to new games automatically.

Choose an independent random opponent deck, one of five saved evolved lists, or a mirror. The evolved lists retain their older ranking labels and are not reranked for T7/T11. Both decklists are public; hands and draw order stay private. Use **View decklists** for the lists and **Seen cards** for the human player's current native remembered facts. The notebook is not a transcript of every card ever seen and never exposes the bot's private knowledge.

The Rust process now owns each complete match, including its rules, mulligans, legal moves and persistent `Game::Know`. Python only transports commands and public card/deck data. There is no visible-position reconstruction between decisions. Rules, knowledge, encoder and AZ search implementations match the frozen T11 source. Web play uses evaluation settings: 64 search simulations, cpuct 1.5, fpu 0.2, known-information re-deals, value mulligans, no exploration noise and no learning. This is the training pilot in evaluation mode; training uses its own self-play budgets and exploration settings.

Native Know v1 still has shared limits concerning facedown-under/rest cards, some special reveal annotations and uncertain-copy discard history. These affect the native training runtime too; this update does not claim exhaustive perfect memory. See the [release report](/Users/alexhevier/Downloads/brain/lorcana-lab/output/analysis/native-play-integration/RELEASE-12dd929.md) for exact source references and all checks.

The new page has its own browser storage. Export an older saved deck from **Deck builder**, paste it here, then use **Save your deck** during a match. Older saved decks remain on their original site. The old services on 8770/8771 were left running to preserve existing games; start a game on 8772 to use the persistent native path.

Start from the lab root with `python3 -B -m planner.native_play_server --port 8772`. Assets live in `planner/native_web`; the frozen binary lives in `worktrees/planner-play-memory/target/planner/planner_native`. Its source is 12dd929 and its SHA256 is 54d88f5c9f7f6d9a98cc0c6adc1f6d6f7439803e701f7e946ea16728856ceee6. Keep that worktree/target available. The service binds only to loopback and has a separate private key/cookie in `planner/.runtime/native-play`. Restarting it clears its native matches, so warn before a restart.

Validation: 20 Python checks, 21 focused Rust checks and seven complete fixed-setup games, with zero errors/fallbacks. Browser checks covered both models, mulligans, real native turns, a public reveal choice, retained opponent-card knowledge, card art and saved-deck selection. These are functional/privacy checks, not a new strength benchmark. Human games never train or select a research champion. The active training run and its source/binary were not modified or interrupted.

## November 26: ability and multi-action finishes

New CardNet games use `certified-winning-turn/2`: audited ability finishes and bounded winning-turn sequences (1,024 transitions, 32 decisions). This includes targets/payments, ready/buff/quest/challenge lines, end-step finishes, and owned trigger choices during an opposing turn. Unknown/unsupported branches are not certified. Existing games keep their original executable; no server restart is needed. Model weights are unchanged. Full scope, test results, runtime cost and deployment hashes: `output/analysis/winning-turn-20261126/REPORT.md`. A separately pinned future run may use `output/analysis/winning-turn-20261126/release/bin/`; do not replace binaries in a frozen campaign.
