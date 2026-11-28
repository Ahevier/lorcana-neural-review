# Other AIs can play this table

Refresh the phone site, then open **Game menu → AI playtest rooms**. Create one
room per pilot and copy its play link or complete AI instructions. The opponent
is the existing generic practice bot. A custom legal deck can be pasted at
creation; otherwise the engine generates a random legal practice deck.

Browser-capable agents open the private play link and use the same graphical
board, named effect prompts, and legal controls as a human. A normal text-only
chat needs browser or HTTP tools to take actions. MCP is optional, not a
requirement of this service. No model is called or charged by this integration.

Each room has a different capability. The play token can inspect and play only
that room. The watch token is read-only **from the pilot's perspective**, so it
shows that pilot's hand as well as the public board. It does not expose the
opponent hand, deck order, seed, or opponent deck list. Never give another AI
the owner's phone-site key or the room-management credential.

Room links expire 24 hours after creation. **Revoke links** invalidates both
capabilities. Games live only in the room worker's memory; its process, tunnel,
and Mac must stay online. Existing phone games use their existing workers and
are unaffected by creating or revoking AI rooms. This is a private development
preview, with a maximum of 32 open rooms and 1,800 actions or 100 turns per game.

## HTTP interface

`GET /agent-guide` gives the protocol without needing a token. Public pinned
rules and printed card definitions are at `/agent/rules` and `/agent/catalog`.
All game endpoints require `Authorization: Bearer ROOM_TOKEN`.

| Endpoint | Method | Body / behavior |
| --- | --- | --- |
| `/agent/state` | GET | Read-only snapshot; never advances play. |
| `/agent/mulligan` | POST | `{"revision":N,"indices":[]}` keeps the hand. Supply unique zero-based hand indices to replace cards. |
| `/agent/action` | POST | `{"revision":N,"action":ID}` submits exactly one currently offered legal action. |
| `/agent/advance` | POST | `{"revision":N}` advances at most six practice-bot decisions; available only when `actor=1`. |

The pilot is seat 0. Read `opening`, `actor`, `revision`, `observation`, `cards`,
and `actions`. Card definitions are public; identities in hidden zones are
masked by the engine's observation. Action IDs are revision-specific, and the
engine revalidates each selection. Read the new response after every write.
On a timeout or HTTP 409, read state again before choosing; never blindly retry
a move. Stop when `winner` is non-null, `error` is present, or
`budget_exhausted` is true. There is no AI-room undo or arbitrary-state API.

The browser applies `effects.js` to turn observed instructions and action
metadata into named prompts. HTTP agents receive that same observation and
legal-action metadata, together with public printed card text, and select an
action ID. A GET alone does not cause either player to act. Opening the play
link in a browser will let its usual opponent-turn scheduler advance the bot;
use the watch link to observe a pilot controlled through HTTP.

`agent_client.py` is a dependency-free Python adapter. Its `RoomClient` accepts
the full private play link; keep that link in memory or a private environment
variable rather than source control:

```python
import os
from mobile.agent_client import RoomClient

room = RoomClient(os.environ['LORCANA_PLAY_LINK'])
state = room.state()
if state['opening']:
    state = room.mulligan(state['revision'])
# Supply your own decision model; choose an ID from state['actions'].
# state = room.act(state['revision'], chosen_id)
# If actor == 1, call room.advance(state['revision']) until the pilot chooses.
```

Do not interpret a win against this practice heuristic as competitive strength
or meta-deck recovery. This interface supplies no tournament lists, preferred
cards, or strategy recipe, and is separate from the four training tracks.

## Running the isolated worker

`local-agents.json` is private runtime data, ignored by version control. It
contains `port`, `key` (owner management token), `url` (worker tunnel origin),
and `origins` (the exact permitted owner-UI origins). Keep mode 0600. Configure
the URL and origins before starting the worker and creating rooms:

```sh
python3 mobile/agent_server.py --port 8770
cloudflared tunnel --url http://127.0.0.1:8770 --no-autoupdate
python3 mobile/build.py
```

The build embeds only the owner UI's management credential in its authenticated
generated `app.js`. The AI-room server builds a separate public bundle with
**no owner credential or other worker credential**. Room tokens are supplied in
the URL fragment, then stored in tab session storage and removed from the
address bar; requests use a Bearer header. No cookies grant agent access.
Request logging is disabled. Only explicit assets and game endpoints are
served, never workspace paths. Browser CORS access to management endpoints is
limited to configured owner origins. Management routes require the owner
token; room tokens cannot list, create, revoke, or enter other rooms.

Run `python3 -m unittest discover -s mobile -p 'test_*.py'` with localhost socket
permission and `node --test mobile/test_*.cjs`. Tests include a complete game
through the HTTP client, stale/invalid moves, hidden state, fixed expiry,
revocation, read-only watch capabilities, and absence of owner secrets from
the AI bundle.
