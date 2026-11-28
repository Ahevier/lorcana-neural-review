"""Bounded presentation of saved, public diagnostic positions and decisions.

This module never runs an engine, searches, or imports a learner. A/B frames are
alternative positions, not consecutive moves. Only the already reported T36
suite is allowlisted; the new experiment's final test is never read.
"""
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re


FORMAT = "lorcana-learning-moments/1"
SOURCE_RUN = "cardnet-fresh-20261123"
PREFIX = "planner/runs/" + SOURCE_RUN + "/tests"
CHECKPOINTS = (("boot", "CardNet bootstrap"), ("g4", "CardNet generation 4"),
               ("g8", "CardNet generation 8"), ("g12", "CardNet generation 12"),
               ("g16", "CardNet generation 16"))
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}\Z")
MOMENT_ID = re.compile(r"t36-[0-9a-f]{20}\Z")
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 256
MAX_MOMENTS = 32
FAMILY_NAMES = {"state": "Setup and payoff", "known_hand": "Remembering a revealed card",
                "counted": "Counting a condition", "copy": "Recognising an ability",
                "discount": "Using a cost reduction", "shift": "Using Shift"}


def _obj(value):
    return value if isinstance(value, dict) else {}


def _text(value, limit=2500):
    return value[:limit] if isinstance(value, str) else ""


def _number(value, lo=None, hi=None):
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    if lo is not None and value < lo or hi is not None and value > hi:
        return None
    return value


def _safe(root, relative):
    path = root / relative
    try:
        return path if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root) else None
    except (OSError, RuntimeError):
        return None


def _paths():
    for key, _ in CHECKPOINTS:
        for name in ("scenarios.jsonl", "results-cardnet-64.jsonl"):
            yield f"{PREFIX}/suite-{key}/{name}"
    yield f"{PREFIX}/suite-g16/results-champion-64.jsonl"


def _read_rows(root, relative):
    path = _safe(root, relative)
    if path is None:
        return {}
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return {}
        rows = {}
        for line in raw.splitlines()[:MAX_ROWS]:
            try:
                row = json.loads(line, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
            except (ValueError, UnicodeError):
                continue
            if isinstance(row, dict) and isinstance(row.get("id"), str) and len(row["id"]) <= 500:
                rows[row["id"]] = row
        return rows
    except OSError:
        return {}


def _fingerprint(row):
    return hashlib.sha256(json.dumps([row.get("seen_a"), row.get("seen_b"), row.get("x"), row.get("y")],
                                    sort_keys=True).encode()).hexdigest()


def _id(source_id):
    return "t36-" + hashlib.sha256(source_id.encode()).hexdigest()[:20]


def _selected(rows):
    """A stable spread of saved, reference-kept cases, not winner selection."""
    kept = [r for r in rows.values() if _obj(r.get("reference")).get("keep") is True
            and isinstance(r.get("seen_a"), str) and isinstance(r.get("seen_b"), str)]
    named = sorted((r for r in kept if r.get("held_out") is True), key=lambda r: r["id"])
    # Only the historical, explicitly reported line may bypass the generic list.
    selected = [r for r in named if r["id"] in {"held_out/karnage_phillip/help", "held_out/karnage_phillip/prepare"}]
    families = defaultdict(list)
    for row in sorted(kept, key=lambda r: r["id"]):
        if not row.get("held_out") and row.get("family") in FAMILY_NAMES:
            families[row["family"]].append(row)
    while len(selected) < MAX_MOMENTS and any(families.values()):
        for family in FAMILY_NAMES:
            if families[family] and len(selected) < MAX_MOMENTS:
                selected.append(families[family].pop(0))
    return {_id(row["id"]): row for row in selected}


@lru_cache(maxsize=2)
def _load(root_text, stamps):
    root = Path(root_text)
    scenarios, results = {}, {}
    for key, label in CHECKPOINTS:
        scenarios[key] = _read_rows(root, f"{PREFIX}/suite-{key}/scenarios.jsonl")
        results[key] = _read_rows(root, f"{PREFIX}/suite-{key}/results-cardnet-64.jsonl")
    canonical_key = next((key for key in ("g16", "boot", "g4", "g8", "g12") if scenarios.get(key)), "g16")
    canonical = scenarios[canonical_key]
    return {"selected": _selected(canonical), "scenarios": scenarios, "results": results,
            "canonical_key": canonical_key,
            "champion": _read_rows(root, f"{PREFIX}/suite-g16/results-champion-64.jsonl")}


def _dataset(root):
    root = Path(root).resolve()
    stamps = []
    for relative in _paths():
        path = _safe(root, relative)
        try:
            stat = path.stat() if path else None
            stamps.append((relative, stat.st_mtime_ns, stat.st_size) if stat else (relative, None, None))
        except OSError:
            stamps.append((relative, None, None))
    return root, _load(str(root), tuple(stamps))


def _cards(row):
    return [{"name": _text(c.get("card"), 200), "card": _text(c.get("card"), 200),
             "role": _text(c.get("role"), 100)} for c in row.get("cards", [])[:12]
            if isinstance(c, dict) and isinstance(c.get("card"), str)] if isinstance(row.get("cards"), list) else []


def _title(row):
    if row["id"] == "held_out/karnage_phillip/help":
        return "Phillip: recognise the damaged board"
    if row["id"] == "held_out/karnage_phillip/prepare":
        return "Karnage → Phillip: prepare the next turn"
    cards = _cards(row)
    card = next((c["name"] for c in cards if c["role"] in {"source", "payoff", "carrier", "shift"}),
                cards[0]["name"] if cards else "Saved position")
    return FAMILY_NAMES.get(row.get("family"), "Saved decision") + ": " + card


def _moves(row, group, position):
    values = _obj(row.get(group)).get(position)
    return [_text(v, 500) for v in values[:12] if isinstance(v, str)] if isinstance(values, list) else []


def _board_card(value, player, index):
    if not isinstance(value, str):
        return None
    bits = value[:1500].split("|")
    if not bits[0]:
        return None
    card = {"name": bits[0][:200], "card": bits[0][:200], "player": player, "display_index": index,
            "damage": None, "exerted": None, "drying": None, "under_count": None,
            "strength": None, "willpower": None, "lore": None}
    for bit in bits[1:]:
        if bit in ("R", "X"):
            card["exerted"] = bit == "X"
        elif bit in ("dry", "wet"):
            card["drying"] = bit == "wet"
        elif re.fullmatch(r"dmg\d{1,5}", bit):
            card["damage"] = int(bit[3:])
        elif re.fullmatch(r"under\d{1,5}", bit):
            card["under_count"] = int(bit[5:])
        elif (m := re.fullmatch(r"s(-?\d{1,4})w(-?\d{1,4})l(-?\d{1,4})", bit)):
            card.update(zip(("strength", "willpower", "lore"), map(int, m.groups())))
        elif bit.startswith("at:"):
            card["location"] = bit[3:100] if bit[3:] != "-" else None
    return card


def _frame(row, side):
    raw = row.get("seen_" + side.lower())
    try:
        state = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError())) if isinstance(raw, str) else {}
    except ValueError:
        return None
    players = state.get("players") if isinstance(state, dict) else None
    if not isinstance(players, list) or len(players) != 2:
        return None
    me = row.get("me") if row.get("me") in (0, 1) else 0
    frame = {"id": side, "label": "Position " + side, "player": me,
             "turn": _number(state.get("turn"), 0), "lore": [], "ink": [], "board": [], "hand": [],
             "players": [], "opponent_hand_count": None, "note": _text(row.get("fact"))}
    for seat, raw_player in enumerate(players):
        p = _obj(raw_player)
        board = p.get("board") if isinstance(p.get("board"), list) else []
        for index, value in enumerate(board[:40]):
            if (card := _board_card(value, seat, index)):
                frame["board"].append(card)
        hand = p.get("hand")
        count = len(hand) if isinstance(hand, list) else _number(hand, 0)
        if seat == me and isinstance(hand, list):
            frame["hand"] = [{"card": _text(n, 200), "name": _text(n, 200)} for n in hand[:60] if isinstance(n, str)]
        elif seat != me:
            # Never expose hidden hand identities, even if malformed input supplied them.
            frame["opponent_hand_count"] = count
        lore = _number(p.get("lore"), 0)
        ink = {"total": _number(p.get("inkwell", p.get("ink")), 0), "ready": _number(p.get("ready_ink"), 0)}
        frame["lore"].append(lore)
        frame["ink"].append(ink)
        frame["players"].append({"player": seat, "lore": lore, "ink_total": ink["total"],
                                  "ink_ready": ink["ready"], "hand_count": count,
                                  "deck_count": _number(p.get("deck"), 0)})
    return frame


def _comparison(row, scenario, checkpoint):
    comparisons = []
    for position in ("A", "B"):
        r = _obj(row.get(position))
        if not r:
            continue
        chosen = [_text(v, 500) for v in r.get("chosen", [])[:128] if isinstance(v, str)] if isinstance(r.get("chosen"), list) else []
        counts = Counter(chosen)
        px, py = _number(r.get("px"), 0, 1.000001), _number(r.get("py"), 0, 1.000001)
        policy = []
        for group, share in (("x", px), ("y", py)):
            moves = _moves(scenario, group, position)
            policy.append({"group": group.upper(), "action": moves[0] if len(moves) == 1 else " / ".join(moves),
                           "actions": moves, "is_group": len(moves) != 1, "search_share": share})
        comparisons.append({"checkpoint": checkpoint, "position": position,
                            "action": counts.most_common(1)[0][0] if counts else None,
                            "chosen_actions": [{"action": a, "count": c} for a, c in counts.most_common()],
                            "search_share_x": px, "search_share_y": py,
                            "choice_rate_x": _number(r.get("in_x"), 0, 1), "choice_rate_y": _number(r.get("in_y"), 0, 1),
                            "prior": None, "visits": None, "score": _number(r.get("value"), -1, 1),
                            "search_samples": len(chosen), "simulations": 64, "policy": policy,
                            "expected_direction": row.get("expected_direction") if isinstance(row.get("expected_direction"), bool) else None,
                            "note": "Search allocation averaged over the recorded searches; not the raw network prior or a game win rate."})
    return comparisons


def moments_index(root, run_id=None):
    if run_id is not None and (not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id)):
        raise ValueError("Invalid run id")
    if run_id == 'argon-frozen-critic-20261128':
        from observer.frozen_critic_examples import moments_index as frozen_examples
        return frozen_examples(root)
    if run_id in {'argon-policy-only-20261128', 'argon-no-weight-decay-20261128'}:
        return {'format': FORMAT, 'moments': [], 'requested_run': run_id,
                'status': 'awaiting_examples',
                'notes': ['No verified replay has been published for this run. Previous runs are available under their own labels.']}
    if run_id == 'argon-full-policy-20261128':
        from observer.full_policy_examples import moments_index as full_policy_examples
        return full_policy_examples(root)
    if run_id == 'argon-repair-20261128':
        from observer.argon_examples import moments_index as repair_examples
        return repair_examples(root)
    if run_id == 'air-learning-chain-20261127':
        from observer.chain_reader import moments_index as chain_index
        return chain_index(root)
    if run_id == "meta-learning-repair-20261127":
        from observer.repair_reader import concepts_index as repair_index
        return repair_index(root)
    if run_id in {"meta-transfer-20261125", "air-g8-continue-20261126"}:
        from observer.transfer_reader import concepts_index
        return concepts_index(root, run_id)
    if run_id in {"deck-transfer-20261126", "air-deck-discovery-20261127"}:
        from observer.discovery_examples import moments_index as current_index
        return current_index(root, run_id)
    root, data = _dataset(root)
    rows = []
    for mid, row in data["selected"].items():
        frames = [_frame(row, side) for side in ("A", "B")]
        if any(f is None for f in frames):
            continue
        source_id = row["id"]
        checkpoints = [label for key, label in CHECKPOINTS if source_id in data["results"][key]
                       and _fingerprint(data["scenarios"][key].get(source_id, {})) == _fingerprint(row)]
        if source_id in data["champion"]:
            checkpoints.append("Champion T11")
        rows.append({"id": mid, "title": _title(row), "family": row.get("family"), "source_run": SOURCE_RUN,
                     "phase": "reported_only" if row.get("held_out") else "historical_diagnostic",
                     "kind": "paired_positions", "checkpoint_names": checkpoints, "available_steps": 2,
                     "description": _text(row.get("fact")), "cards": _cards(row),
                     "reporting_only": row.get("held_out") is True})
    return {"format": FORMAT, "moments": rows, "requested_run": run_id,
            "notes": ["Saved examples from the earlier T36 diagnostic; these do not measure the new reader.",
                      "A and B are alternative positions, not chronological moves. No new game or search is run.",
                      "The two Karnage–Phillip examples are reporting-only and remain outside training.",
                      "An individual saved position does not establish a bot-wide strength or weakness."]}


def moment_detail(root, moment_id):
    if moment_id == 'afc28-193280000060-126':
        from observer.frozen_critic_examples import moment_detail as frozen_example
        return frozen_example(root, moment_id)
    if isinstance(moment_id, str) and moment_id.startswith('afp28-'):
        from observer.full_policy_examples import moment_detail as full_policy_example
        return full_policy_example(root, moment_id)
    if isinstance(moment_id, str) and moment_id.startswith('arp28-'):
        from observer.argon_examples import moment_detail as repair_example
        return repair_example(root, moment_id)
    if isinstance(moment_id,str) and moment_id.startswith('lc27-'):
        from observer.chain_reader import moment_detail as chain_moment
        return chain_moment(root,moment_id)
    if isinstance(moment_id, str) and moment_id.startswith("mr27-"):
        from observer.repair_reader import concept_detail as repair_detail
        return repair_detail(root, moment_id)
    if isinstance(moment_id, str) and moment_id.startswith(("dt26-", "ad27-")):
        from observer.discovery_examples import moment_detail as current_detail
        return current_detail(root, moment_id)
    if isinstance(moment_id, str) and moment_id.startswith(("mt26-", "ag26-")):
        from observer.transfer_reader import concept_detail
        return concept_detail(root, moment_id)
    if not isinstance(moment_id, str) or not MOMENT_ID.fullmatch(moment_id):
        raise ValueError("Invalid moment id")
    root, data = _dataset(root)
    row = data["selected"].get(moment_id)
    if row is None:
        raise FileNotFoundError("Saved learning moment not found")
    frames = [_frame(row, side) for side in ("A", "B")]
    if any(f is None for f in frames):
        raise FileNotFoundError("Saved positions are incomplete")
    comparisons, sources = [], []
    source_id, signature = row["id"], _fingerprint(row)
    for key, label in CHECKPOINTS:
        source = data["scenarios"][key].get(source_id, {})
        result = data["results"][key].get(source_id)
        if result and _fingerprint(source) == signature:
            comparisons.extend(_comparison(result, row, label))
            sources.append({"checkpoint": label, "path": f"{PREFIX}/suite-{key}/results-cardnet-64.jsonl", "record_id": source_id})
    if source_id in data["champion"] and _fingerprint(data["scenarios"]["g16"].get(source_id, {})) == signature:
        comparisons.extend(_comparison(data["champion"][source_id], row, "Champion T11"))
        sources.append({"checkpoint": "Champion T11", "path": f"{PREFIX}/suite-g16/results-champion-64.jsonl", "record_id": source_id})
    sources.insert(0, {"path": f"{PREFIX}/suite-{data['canonical_key']}/scenarios.jsonl", "record_id": source_id})
    return {"format": FORMAT, "id": moment_id, "title": _title(row), "family": row.get("family"),
            "phase": "reported_only" if row.get("held_out") else "historical_diagnostic", "source_run": SOURCE_RUN,
            "kind": "paired_positions", "description": _text(row.get("fact")), "fact": _text(row.get("fact")),
            "expect": _text(row.get("expect")), "expectation": _text(row.get("expect")), "cards": _cards(row),
            "frames": frames, "comparisons": comparisons, "actions": [], "sources": sources,
            "x": {s: _moves(row, "x", s) for s in ("A", "B")}, "y": {s: _moves(row, "y", s) for s in ("A", "B")},
            "limitations": ["A/B are matched alternatives, not a recorded sequence of moves or a complete game replay.",
                            "This is historical T36 evidence, not proof that the new shared reader has learned the interaction.",
                            "An individual saved position is not representative evidence of a general combo skill or blind spot.",
                            "The reference search selected these diagnostic positions and can be wrong; it is not an official ruling.",
                            "Only saved public board information and the decision player's hand are shown. Opponent hidden cards stay hidden.",
                            "Search shares are averaged normalised visit allocations. Raw network priors and exact visit counts are not present."]}
