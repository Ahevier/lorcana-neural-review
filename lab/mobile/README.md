# Ink & Lore mobile playtest table

An isolated phone-first UI for the local ontology-backed Lorcana engine. It adds
no card semantics, external engines, evaluation decks, or model services. The
server reads the executable catalog once at startup; restart after recompiling
Core to load new coverage. Changes to engine modules require a server restart.

## Play the confirmed Rust champion

The main [Ink & Lore table](http://127.0.0.1:8770/) now offers pinned T7-same as
**Strongest bot**, with a different random deck, a saved evolved deck, or a mirror. This web preview may forget earlier
reveals; unsupported positions stop clearly. Human games do not train the bot.
See [the play guide](../planner/PLAY_CHAMPION.md) for the model pin and launch details.

## Play against current checkpoints

The separate checkpoint preview (`checkpoint_server.py`) offers Neural, Program
search, Voyager, and the ordinary practice bot. It reads the active training
pointer and clones a checkpoint and its own-training-selected deck for each new
game. The copy stays fixed for that match. Human games never update training or
write its files; Switch's model service is not used. Checkpoint matches disable
undo. Bot observations and history use the training interface's privacy filters.

Private launch details are in `mobile/.runtime/active-checkpoint-preview.json`.
The existing phone server and its games remain open separately. Generated assets
contain no worker or management credentials; authentication uses the private
phone link and an HttpOnly cookie. The checkpoint server has its own process-bound
idle-sleep assertion and remains available after training finishes while the Mac
stays online. Runtime keys belong only in private mode-0600 files, never source.

Run the adapter checks with `python3 -m unittest discover -s mobile -p 'test_*.py'`.

## Start locally

From `lorcana-lab`:

```sh
python3 mobile/server.py
```

Open `http://localhost:8765`. The Python standard library is sufficient.

For a phone on the same Wi-Fi, run `python3 mobile/server.py --host 0.0.0.0`
and substitute the Mac's Wi-Fi IP into the private phone link printed on startup.

## Access from anywhere

An HTTPS tunnel can forward to the server bound to `127.0.0.1:8765`:

```sh
cloudflared tunnel --url http://127.0.0.1:8765 --no-autoupdate
```

Append `/?key=THE_PRIVATE_ACCESS_KEY_PRINTED_BY_THE_SERVER` to the tunnel's URL.
The link grants access; keep it private. Cloudflare terminates the HTTPS
connection, so tunnel traffic, including authentication, passes through that
provider. The server rejects anonymous public access and cross-origin POSTs.
Only this app's routes are exposed, not the workspace or filesystem.

Temporary tunnel URLs change when restarted. This is a development preview,
not durable hosted infrastructure. The Mac must remain awake and online, with
both processes running. Games live in server memory and expire after 24 hours
of inactivity; restarting clears them. The browser remembers its table ID and
can resume while the server remains running. Cookies are browser-specific.

## Play

- The interface supports portrait and landscape. On landscape phones the board
  sits between a player-resource rail and a decision rail, with the hand below.
  Short screens use compact cards and hold-to-read. Browser safe-area insets
  protect the controls around notches and home indicators.
- Open **Decks** to browse all playable Core cards and build your own list. Search
  card names, text, and classifications; filter by ink colors, type (including
  songs), cost, and inkability. Ink filters show cards wholly within the selected
  colors, including compatible two-ink cards when both colors are selected.
- Tap a catalog card to read it; use its plus/minus controls to change quantities.
  The deck list shows card count, colors, inkable counts, and the actual cost
  distribution. Four-copy limits are enforced during editing. Short and
  three-color lists can be saved as drafts; play requires a valid list, which the
  server checks again. No competitive lists or curve recommendations are seeded.
- Name and switch between decks in the library. Decks autosave in **this browser
  for this site**; they do not sync between devices or temporary tunnel domains.
  Use Import/Export to move a list. Export a copy before clearing site storage or
  switching to a new tunnel hostname. The most recently deleted deck can be
  restored until the page closes or reloads. Saved decks remain after game-server
  restarts, but active games still live in server memory.
- On portrait phones, **Your deck** opens a dedicated deck-list pane. Landscape
  and desktop show the catalog and deck list together. **Play this deck** starts
  a real game from that list. Play/Decks navigation preserves the current table;
  the bot waits while the library is open.
- Pick two ink colors to generate a random legal 60-card practice deck, or paste
  a deck list using `4 Full Card Name - Version` on each line. Unsupported or
  illegal decks are rejected in full. Random practice decks are not competitive.
- Tap opening cards to replace them; hold a card to inspect its text. Confirm
  the opening hand using the gold button.
- Tap a glowing hand or board card to select it. The action bar offers Play,
  Ink, Quest, Challenge, and other actions supplied by the engine. Hold a card,
  or use its info button, to read its full text.
- Challenge, sing, shift, and targeted effects highlight legal board targets.
  Tap a highlighted target to continue. Multiple targets are chosen in order;
  payment and entry-state variants remain explicit choices. Cancel returns to
  the current position without submitting a move.
- Drag a hand card onto your board to play it, or onto your ink counter to ink
  it. Drag a character onto a highlighted opponent to challenge. The equivalent
  tap controls are always available. Horizontal hand scrolling remains native.
- Effect prompts open automatically. Observed card choices have card art;
  optional effects, payment decisions, and trigger order require player input.
  Prompts identify the source card, explain the current instruction, and show
  the printed ability text on demand. Each choice describes the selected card,
  destination, payment, or other consequence. Unrevealed cards stay unnamed.
  A single forced, untargeted resolution can advance automatically. Turn that
  convenience off in Game menu to step through every engine action.
- Green edges indicate available actions. Exerted cards display a turn arrow;
  drying characters are marked. Strength, remaining willpower, and lore reflect
  the current engine state. The board does not calculate its own combat result.
- Use More / Choose effect for unusual choices. Every legal engine choice
  remains reachable, with filtering and pagination for large choice sets.
- The opponent is the project's generic heuristic bot. It receives its own
  observation and legal actions, not the player's hidden hand or deck order.
- Undo returns to before the last human action, including intervening bot moves.
  This is a debugging affordance, not competitive match play.
- Game log records visible choices and lore. Discard piles are inspectable.
- Use Add to Home Screen in the phone browser for a standalone app-like launch.
  The app requires connectivity; no offline play is implemented.

Card art uses URLs from the pinned source data on Ravensburger's image service;
text and controls still work if art fails. Fonts have local fallbacks.

## Verification

Other AIs can use **Game menu → AI playtest rooms** on the configured preview.
Each room has a scoped browser play link, an HTTP API, and a read-only watch
link. See [AGENT_API.md](AGENT_API.md) for setup, capabilities, and a Python
client. Creating a room does not replace the current phone game.

```sh
python3 mobile/build.py
python3 -m unittest discover -s mobile -p 'test_*.py' -v
node --test mobile/test_interaction.cjs
node --test mobile/test_decks.cjs
node --test mobile/test_effects.cjs mobile/test_api.cjs
node --check mobile/app.js
```

Edit `effects.js` (observed effect instructions), `interaction.js` (pure choice planning), `playtable.js` (game DOM and gestures),
`decks.js` (deck parsing, statistics, and filtering), `builder.js` (library UI),
or `style.css`, then run the dependency-free build to refresh `app.js`. Bundling
also keeps existing servers and their in-memory games compatible with new UI
assets. Old servers omit some effect metadata. The client repairs fixed legacy
wire formats for existing games without restarting their process.

The current private preview uses a second API worker for new games so existing
in-memory games can finish on their original server. `local-backend.json` holds
the worker port, tunnel URL, original UI origin, and generated access token;
keep this file private with mode 0600. Start the worker with
`python3 mobile/server.py --port PORT --allow-origin ORIGINAL_UI_ORIGIN`.
The worker reads its key from the matching local configuration. Only the
configured UI origin receives CORS access; requests require the generated
Bearer token. New games remember their worker URL in browser storage. Existing
games and browser-local decks retain the same phone URL and storage origin.
The worker and its tunnel must stay running to resume games created there.

`app.js` is a generated, ignored artifact: a configured preview embeds its
worker token in this authenticated client asset. Never commit that bundle or
the runtime configuration. Run the build before first use. For an independent
local deployment, remove or move aside the preview configuration and rebuild
so it has no stale worker dependency. Do not do this to a running shared
preview while its games are active.

The build includes only public printed card fields and art URLs from the pinned
playable catalog. It includes no hidden game state, tournament lists, or strategy
presets. Catalog browsing does not require a new endpoint or a live-server
restart. When rebuilding from an updated catalog, the loaded server remains the
final authority on which cards it accepts. The existing private phone URL keeps
working after static client changes. Design rationale and the local aesthetic
reference are documented in `DESIGN.md`.

`presentation.py` maps existing legal actions to sources and intent families.
It does not add rules, infer legal targets, or search hidden zones. The client
narrows actual action lists by each chosen target, preserving the remaining
payment variants, and submits the original action ID plus its state revision.
The server revalidates that action against the current engine state.

Tests cover hidden-information boundaries, invalid deck rejection, real game
transitions, state/RNG preservation, authentication, target grouping, multi-target
choices, singer/base selection, optional-decision handling, additional-cost
visibility, and the generated bundle. Deck tests cover imports, duplicate counts,
copy edits, color constraints, unknown cards, filtering, totals, and persistence.
Effect tests inventory all 80 registered VM choice types, replay ten real
suspended effect states, and check exact card indices, chosen amounts, payment
consequences, hidden-card boundaries, source names, and original action IDs.
Core rules tests remain the engine's
responsibility. Browser checks include 320×568 and 390×844 portrait layouts,
667×320 and 844×390 landscape, desktop, opening hands, inspection, inking,
drag-to-play, challenges, targeted resolution, and undo. The deck builder is
checked for edits, invalid imports, full-list import/export, reload persistence,
and opening a real game with the constructed deck. Responsive browser testing does not
substitute for checking touch gestures on a physical iPhone or Android device.

Interaction references: Hearthstone's playable highlights and direct targeting
([general rules](https://hearthstone.wiki.gg/wiki/General_rules),
[targeting](https://hearthstone.wiki.gg/wiki/Target)); Yu-Gi-Oh! Duel Links'
guided duel and tutorial presentation
([official guide](https://www.konami.com/yugioh/duel_links/en/guide/)). These are
public interface references; no existing game engine was consulted or copied.
