> Superseded for new matches by the persistent native table on port 8772. See [native play guide](/Users/alexhevier/Downloads/brain/lorcana-lab/planner/PLAY_NATIVE.md). Port 8770 remains available for existing matches; the snapshot-bridge limitation below describes that older service.

# Play the confirmed champion

Start the local play site with `python3 -B -m planner.play_server --port 8770`, then open
[Ink & Lore](http://127.0.0.1:8770/). T7-same has three opponent choices:

- **Different random deck** (default): an independently generated opponent list.
- **Saved discovery deck**: choose one of five actual evolved lists, with card previews.
- **Mirror**: the bot plays the same list as you, independently shuffled.

Your deck can be random, pasted, or saved in the browser. Both decklists are public
and can be inspected with **View decklists**; hands and draw order remain private.
The bot chooses its own opening-hand replacement independently.
The saved lists come from `planner/play_discovery_decks.json`, with source hashes,
card counts and earlier measurement provenance. They were evolved under net-024 and
ranked against the other saved finalists under T5-net-008. They are not ranked by T7
and their saved-field scores are not tournament win rates.

This is the pinned **T7-same** policy/value network, using our isolated Rust chooser
with 64 search simulations, cpuct 1.5, fpu 0.2 and known-information redeals. Each game
loads one fixed model; a newer training checkpoint cannot change it mid-game. The
old learned planner remains available as **Legacy v4** in the table interface.
Human games never train the network or choose a research champion.

## Preview limitation

The website still uses the Python referee and reconstructs legitimate observations
for the Rust chooser. That bridge may forget cards revealed earlier in a match.
It therefore uses the confirmed T7 weights without claiming benchmark-identical
playing strength. Ambiguous start-turn queues or look windows that cannot be reconciled are rejected explicitly. The limitation is shown before a game and beside the bot during
play. Unsupported positions stop with a clear error; no replacement bot takes over.

`planner/az_play_pilot.py` checks the model, binary weights and encoder artifacts,
then checks the native bridge's loaded identity and search settings. Per-game
opponent metadata records all artifact hashes, bridge hash and configuration.
The model is not a moving `latest` symlink.

- Model: `planner/runs/az-overnight-20261122/T7/nets/T7-same.json`
- Model SHA256: `d59fbd5503a94a5cba0219e2d2f3295338801e56575664989bf321135bf50be5`
- Encoder: `planner/runs/az-scale-20261120/encoder/encoder.json`
- Isolated native build: `worktrees/planner-play-az/target/planner/planner_guest`
- Python checks: `python3 -m unittest planner.test_az_play_pilot planner.test_az_public_replay planner.test_play_server`
- Real-game validation: `output/analysis/az-play-integration/`

The server binds only to loopback and reuses its existing private access key.
Restarting clears in-memory matches; saved decks remain in browser storage.
Training processes and their frozen source trees are separate from this preview.
