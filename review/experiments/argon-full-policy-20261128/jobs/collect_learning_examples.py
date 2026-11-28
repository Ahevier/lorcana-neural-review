#!/usr/bin/env python3
"""Publish existing development decisions and CNR board windows; no inference.

Run on the Air. Reads frozen JSON/CNR/card-table artifacts only. No learner,
engine, simulator, subprocess, fitting, checkpoint selection or promotion is
imported or executed. The recorded window remains the ORIGINAL G8 trajectory.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import struct

RUN = "argon-full-policy-20261128"
SELECTION_FORMAT = "lorcana-argon-full-policy-game-selection/1"
EXAMPLES_FORMAT = "lorcana-full-policy-learning-examples/1"
FIXED_CASE_SHA = "881166ae341f2eafc315bc50c9bb1944fcc782f1e86460e9df8ad54679d36e6c"
FIXED_MANIFEST_SHA = "c220fe3e009644f753deb12508ff526ec7f3a292aacfbe30b62609401ce68f1e"
ROOT = Path("/Users/alexhevier/Downloads/brain/lorcana-lab")
NO = 65535
KIND_NAMES = ("mulligan", "ink", "ink_discard", "play", "play", "shift", "duo", "sing", "sing", "sing",
              "quest", "challenge", "relocate", "activate", "boost", "play_permission", "end_turn", "choose", "decline")
ENTITY_NAMES = ("side_me", "type_character", "type_item", "type_location", "ready", "dry", "damage", "strength", "willpower",
                "will_left", "lore", "cost", "kw_evasive", "kw_ward", "kw_bodyguard", "kw_rush", "kw_support", "kw_reckless",
                "kw_alert", "challenger", "resist", "singer", "st_cant_quest", "st_cant_quest_next", "st_cant_challenge",
                "st_cant_be_challenged", "st_cant_ready", "st_cant_move", "st_end_banish", "st_barrier", "st_no_challenge_damage",
                "st_temp_shift", "st_boosted", "st_once_used", "st_may_challenge_ready", "under", "under_facedown", "at_location",
                "threatened", "free_kill")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def load(path):
    return json.loads(Path(path).read_text())


def rows(path):
    with Path(path).open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists() and path.read_text() == raw:
        return
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(raw)
    temporary.replace(path)


def checked_file(entry):
    p = Path(entry["path"])
    require(p.is_file() and sha(p) == entry["sha256"], "referenced artifact changed: " + str(p))
    return p


class Cursor:
    def __init__(self, raw):
        self.raw, self.at = raw, 0

    def take(self, n):
        require(0 <= n <= len(self.raw) - self.at, "truncated CNR payload")
        out = self.raw[self.at:self.at + n]
        self.at += n
        return out

    def value(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))[0]

    def sparse(self, width):
        require(0 <= width <= 65535, "invalid sparse width")
        out, last = [0.] * width, -1
        for _ in range(self.value("H")):
            index, bits = self.value("H"), self.take(2)
            require(last < index < width, "invalid sparse index")
            value = struct.unpack("<e", bits)[0]
            require(math.isfinite(value), "nonfinite recorded input")
            out[index], last = value, index
        return out

    def pending(self):
        return dict(zip(("card", "ability", "keyword", "mine", "source", "subject", "subject_entity"),
                        (self.value("H"), self.value("B"), self.value("B"), self.value("B"),
                         self.value("H"), self.value("H"), self.value("H"))))


def decode_record(payload):
    """Decode the documented CNR5 wire layout, including canonical half floats."""
    c = Cursor(payload)
    r = dict(zip(("game", "ply", "mover", "legal", "root_value", "z", "played", "origin"),
                 (c.value("Q"), c.value("I"), c.value("B"), c.value("H"), c.value("f"), c.value("f"), c.value("H"), c.value("B"))))
    require(r["mover"] in (0, 1) and r["origin"] in (0, 1, 2, 3), "invalid CNR header")
    r["scalars"] = c.sparse(c.value("H"))
    entities = []
    for _ in range(c.value("H")):
        e = {"card": c.value("H"), "mine": c.value("B") != 0, "at": c.value("H")}
        e["under"] = [c.value("H") for _ in range(c.value("H"))]
        e["dyn"] = c.sparse(len(ENTITY_NAMES))
        entities.append(e)
    r["entities"] = entities
    zones = []
    for _ in range(5):
        zone = []
        for _ in range(c.value("H")):
            card, count = c.value("H"), c.value("B")
            zone.extend([card] * count)
        zones.append(zone)
    r["zones"] = zones
    r["known"] = [dict(zip(("card", "mine", "zones", "position", "entity"),
                           (c.value("H"), c.value("B"), c.value("B"), c.value("B"), c.value("H"))))
                  for _ in range(c.value("H"))]
    r["pending"] = [c.pending() for _ in range(c.value("H"))]
    has_resolving = c.value("B")
    require(has_resolving in (0, 1), "invalid resolving flag")
    r["resolving"] = c.pending() if has_resolving else None
    r["picked"] = [dict(zip(("order", "role", "card", "entity"),
                            (c.value("B"), c.value("B"), c.value("H"), c.value("H"))))
                   for _ in range(c.value("H"))]
    moves = []
    for _ in range(c.value("H")):
        m = {"kind": c.value("B"), "cards": [c.value("H") for _ in range(5)],
             "actor": c.value("H"), "target": c.value("H"), "visits": c.value("H")}
        m["nums"] = c.sparse(c.value("H"))
        moves.append(m)
    r["moves"] = moves
    require(c.at == len(payload) and len(moves) == r["legal"] and r["played"] < len(moves), "incomplete/trailing CNR record")
    r["payload_sha256"] = hashlib.sha256(payload).hexdigest()
    return r


def selected_game_records(paths, games):
    result = defaultdict(list)
    for path in paths:
        with Path(path).open("rb") as stream:
            while True:
                prefix = stream.read(4)
                if not prefix:
                    break
                require(len(prefix) == 4, "partial CNR length prefix")
                length = struct.unpack("<I", prefix)[0]
                require(12 <= length <= 8 * 1024 * 1024, "unreasonable CNR payload length")
                payload = stream.read(length)
                require(len(payload) == length, "partial CNR payload")
                game = struct.unpack_from("<Q", payload)[0]
                if game in games:
                    result[game].append(decode_record(payload))
    for game in result:
        result[game].sort(key=lambda r: r["ply"])
        require(len({r["ply"] for r in result[game]}) == len(result[game]), "duplicate source snapshot")
    return result


def key(v):
    return v["game"], v["ply"]


def proof_hit(row, guarded):
    return row["selected_legal_index" if guarded else "unguarded_legal_index"] in row["acceptable_legal_indices"]


def classify(before, initial, after):
    if before["kind"] == "proof":
        if (not proof_hit(before, False) and not proof_hit(initial, False) and proof_hit(after, False)
                and proof_hit(before, True) and proof_hit(initial, True) and proof_hit(after, True)):
            return "unguarded_finish_improved_guard_already_correct"
        if proof_hit(before, False) and not proof_hit(after, False):
            return "unguarded_finish_regressed"
    elif before["kind"] == "verified_teacher":
        if before["score"] == initial["score"] == -1 and after["score"] == 1:
            return "guarded_verified_pair_preference_improved"
        if before["score"] == initial["score"] == 1 and after["score"] == -1:
            return "guarded_verified_pair_preference_regressed"
        if after["score"] == 1 and before["score"] < 1 and initial["score"] < 1:
            return "guarded_pair_preference_now_selected_previous_choice_untested"
    return "unchanged_or_unclassified"


def select_examples(before, initial, after, limit=3):
    require(set(before) == set(initial) == set(after), "probe case sets differ")
    buckets = defaultdict(list)
    for k, a in after.items():
        b, i = before[k], initial[k]
        require(all(a[x] == b[x] == i[x] for x in ("game", "ply", "case_seed", "kind", "record_payload_sha256", "source_cnr_payload_sha256")), "before/after case identity changed")
        buckets[classify(b, i, a)].append(k)
    for keys in buckets.values():
        keys.sort(key=lambda k: hashlib.sha256(json.dumps(k).encode()).hexdigest())
    chosen, games = [], set()
    order = ("guarded_verified_pair_preference_improved", "unguarded_finish_improved_guard_already_correct",
             "guarded_verified_pair_preference_regressed", "unguarded_finish_regressed",
             "guarded_pair_preference_now_selected_previous_choice_untested")
    if limit == 2 and (buckets["guarded_verified_pair_preference_regressed"] or buckets["unguarded_finish_regressed"]):
        order = ("guarded_verified_pair_preference_improved", "guarded_verified_pair_preference_regressed",
                 "unguarded_finish_regressed", "unguarded_finish_improved_guard_already_correct",
                 "guarded_pair_preference_now_selected_previous_choice_untested")
    for group in order:
        xs = buckets[group]
        k = next((k for k in xs if k[0] not in games), xs[0] if xs else None)
        if k is not None:
            chosen.append((k, group)); games.add(k[0])
        if len(chosen) == limit:
            break
    if len(chosen) < limit:
        for k in buckets["unguarded_finish_improved_guard_already_correct"]:
            if k not in {k for k, _ in chosen} and k[0] not in games:
                chosen.append((k, "unguarded_finish_improved_guard_already_correct")); games.add(k[0])
            if len(chosen) == limit:
                break
    return chosen, {group: len(keys) for group, keys in buckets.items()}


def card(table, row):
    if row == NO:
        return {"id": "", "name": "", "card": ""}
    require(0 <= row < len(table), "card row outside frozen table")
    return {"id": table[row]["id"], "name": table[row]["label"], "card": table[row]["label"]}


def move_label(r, legal_index, table):
    require(0 <= legal_index < len(r["moves"]), "decision outside recorded legal rows")
    m = r["moves"][legal_index]
    actor = r["entities"][m["actor"]]["card"] if m["actor"] != NO else NO
    target = r["entities"][m["target"]]["card"] if m["target"] != NO else NO
    src = actor if actor != NO else m["cards"][0]
    picked = target if target != NO else next((x for x in m["cards"][2:] if x != NO), NO)
    name = lambda row: card(table, row)["name"] or "recorded option"
    k = m["kind"]
    if k in (1, 2): return "ink " + name(src)
    if k in (3, 4, 5, 6): return ("Shift " if k in (5, 6) else "play ") + name(m["cards"][0])
    if k == 10: return "quest with " + name(actor)
    if k == 11: return "challenge " + name(actor) + " vs " + name(target)
    if k == 12: return "move " + name(actor) + " to " + name(target)
    if k == 13: return "activate " + name(actor)
    if k == 14: return "Boost " + name(actor)
    if k == 15: return "play " + name(next((x for x in (m["cards"][3], m["cards"][0]) if x != NO), NO)) + " using a play permission"
    if k == 16: return "end turn"
    if k == 17: return "choose " + name(picked)
    if k == 18: return "decline the optional effect"
    return KIND_NAMES[k] + " " + name(src) if 0 <= k < len(KIND_NAMES) else "recorded move"


def board_frame(r, table):
    me = r["mover"]; scalars = r["scalars"]
    require(len(scalars) == 235, "unexpected scalar contract")
    lore, ink, players = [None, None], [None, None], []
    for own, seat in ((True, me), (False, 1 - me)):
        offset = 0 if own else 1
        lore[seat] = round(scalars[offset] * 20)
        total, ready = round(scalars[7 + offset] * 10), round(scalars[9 + offset] * 10)
        ink[seat] = {"total": total, "ready": ready}
        players.append({"player": seat, "lore": lore[seat], "ink_total": total, "ink_ready": ready,
                        "hand_count": round(scalars[11 + offset] * 10), "deck_count": round(scalars[13 + offset] * 60)})
    board = []; display = Counter()
    for e in r["entities"]:
        seat = me if e["mine"] else 1 - me
        d = dict(zip(ENTITY_NAMES, e["dyn"]))
        item = {**card(table, e["card"]), "player": seat, "display_index": display[seat],
                "exerted": not bool(d["ready"]), "drying": not bool(d["dry"]),
                "damage": round(d["damage"] * 10), "strength": round(d["strength"] * 10),
                "willpower": round(d["willpower"] * 10), "lore": round(d["lore"] * 5),
                "under_count": round(d["under"] * 5),
                "location": card(table, r["entities"][e["at"]]["card"])["name"] if e["at"] != NO else None}
        display[seat] += 1; board.append(item)
    return {"id": "source-ply-" + str(r["ply"]), "label": "Recorded position before decision " + str(r["ply"] + 1),
            "ply": r["ply"], "player": me, "actor": me, "turn": round(scalars[29] * 40),
            "lore": lore, "ink": ink, "players": players, "board": board,
            "hand": [dict(card(table, c), player=me) for c in r["zones"][0]],
            "opponent_hand_count": next(x["hand_count"] for x in players if x["player"] != me),
            "note": "Actual recorded source state, decoded from canonical CNR inputs. Only the mover's legitimate hand is shown."}


def load_probe(entry, expected_bin):
    result, provenance = {}, []
    for p in entry["probes"]:
        run_path, summary_path, cases_path = (checked_file(p[k]) for k in ("native_run", "native_summary", "native_cases"))
        run, summary = load(run_path), load(summary_path)
        require(run["identity"]["candidate"]["bin_sha256"] == expected_bin, "probe checkpoint differs")
        require(summary.get("complete") is True and summary.get("valid") is True and summary.get("errors") == 0 and summary.get("replay_failures") == 0, "incomplete probe")
        values = rows(cases_path)
        require(len(values) == summary["completed_cases"] == summary["expected_cases"], "probe case count differs")
        for v in values:
            k = key(v)
            require(k not in result, "duplicate probe case across shards")
            result[k] = v
        provenance.append({"run": str(run_path), "run_sha256": sha(run_path), "cases": str(cases_path), "cases_sha256": sha(cases_path), "summary_sha256": sha(summary_path)})
    return result, provenance


def comparison(r, table, before, after, baseline_name, candidate_name, guarded):
    field = "selected_legal_index" if guarded else "unguarded_legal_index"
    return {"available": True, "position_ply": r["ply"], "simulations": 64, "seed": before["case_seed"],
            "cpuct": .75, "fpu": .2, "noise": False, "changed": before[field] != after[field],
            "interpretation": "Guarded deployed choices" if guarded else "Unguarded 64-simulation choices; certified guard assistance removed from this comparison",
            "source_recorded_action": move_label(r, r["played"], table),
            "baseline": {"checkpoint": baseline_name, "action": move_label(r, before[field], table), "move_index": before[field]},
            "candidate": {"checkpoint": candidate_name, "action": move_label(r, after[field], table), "move_index": after[field]}}


def selection_model(selected):
    """Accept only the actual R2 development-game selection, never an R1 proxy."""
    require(selected.get("format") == SELECTION_FORMAT and selected.get("complete") is True
            and selected.get("valid") is True and selected.get("status") == "selected"
            and selected.get("decision_before_fresh_gate") is True,
            "no valid full-policy development-game selected candidate")
    matches = [c for c in selected["candidates"] if c["step"] == selected["selected_step"]]
    require(len(matches) == 1, "selected optimizer archive is missing or duplicated")
    chosen = matches[0]
    require(chosen["identity"] == selected["candidate"], "selected candidate identity differs")
    require(chosen.get("eligibility", {}).get("eligible") is True
            and chosen.get("metrics") == selected.get("selected_metrics")
            and chosen.get("games", {}).get("identity") == selected["candidate"],
            "candidate is not the eligible development-game selected archive")
    return chosen


def derive(run, out, table_path, limit=3):
    run, out = Path(run).resolve(), Path(out).resolve()
    selected_path = run / "analysis/selected-candidate.json"
    selected = load(selected_path)
    chosen = selection_model(selected)
    baseline, bp = load_probe(selected["controls"]["original_g8"], selected["controls"]["original_g8"]["identity"]["bin_sha256"])
    initial, ip = load_probe(selected["controls"]["migrated_initialization"], selected["controls"]["migrated_initialization"]["identity"]["bin_sha256"])
    after, ap = load_probe(chosen, selected["candidate"]["bin_sha256"])
    picked, changes = select_examples(baseline, initial, after, limit)
    require(picked, "no classified actual learning examples")
    require(selected["case_file"]["sha256"] == FIXED_CASE_SHA
            and selected["case_manifest"]["sha256"] == FIXED_MANIFEST_SHA,
            "R2 probes do not use the unchanged first-repair development cases")
    fixed_cases_path = checked_file(selected["case_file"])
    checked_file(selected["case_manifest"])
    cases = {key(v): v for v in rows(fixed_cases_path)}
    final = load(run / "data/final/run.json")
    summary = load(run / "data/final/summary.json")
    require(summary.get("complete") is True and summary.get("valid") is True
            and final.get("format") == "lorcana-full-policy-data/1"
            and final["move_contract"] == "role-participants/6", "invalid full-policy replay-source data")
    table_data = load(table_path); table = table_data["cards"]
    require(table_data["graph_sha256"] == selected["candidate"]["graph_sha256"], "card table differs from evaluated graph")
    paths = [checked_file(f) for f in summary["record_files"]]
    records = selected_game_records(paths, {k[0] for k, _ in picked})
    examples = []
    for k, category in picked:
        b, i, a, case = baseline[k], initial[k], after[k], cases[k]
        game_records = records[k[0]]
        focus = next(j for j, r in enumerate(game_records) if r["ply"] == k[1])
        r = game_records[focus]
        require(r["payload_sha256"] == case["record_payload_sha256"] == a["record_payload_sha256"], "board input differs from evaluated case")
        require(case["legal_index"] == list(range(r["legal"])), "reporting decoder requires declared legal-order carrier records")
        window = game_records[max(0, focus - 3):focus + 5]
        frames = [board_frame(x, table) for x in window]
        actions = []
        for at, x in enumerate(window[:-1]):
            gap = window[at + 1]["ply"] - x["ply"] - 1
            label = move_label(x, x["played"], table)
            if gap: label += f" · {gap} intervening forced/unrecorded decisions omitted"
            actions.append({"ply": x["ply"], "player": x["mover"], "label": label,
                            "kind": KIND_NAMES[x["moves"][x["played"]]["kind"]],
                            "before_frame": at, "after_frame": at + 1, "turn": frames[at]["turn"]})
        step = selected["selected_step"]; candidate_name = "Full-policy update " + str(step)
        proof = r["ply"] == k[1] and b["kind"] == "proof"
        primary_guarded = not proof
        main = comparison(r, table, b, a, "G8" + (" guarded" if primary_guarded else " without guard"), candidate_name + (" guarded" if primary_guarded else " without guard"), primary_guarded)
        comparisons = [main]
        if proof: comparisons.append(comparison(r, table, b, a, "G8 with guard", candidate_name + " with guard", True))
        comparisons.append(comparison(r, table, i, a, "V6 initialization" + (" guarded" if primary_guarded else " without guard"), candidate_name, primary_guarded))
        if category == "unguarded_finish_improved_guard_already_correct":
            title = "The search chooses a certified finish without rescue"
            text = "G8 and the V6 initialization selected an action outside the recorded certified root set before guard assistance. The trained checkpoint selects a certified root itself. The guard selected a certified win for all three models."
        elif category == "guarded_verified_pair_preference_improved":
            title = "The deployed player follows the verified pair preference"
            text = "G8 and the V6 initialization selected the nonpreferred member of this tested pair. The trained guarded player selects the preferred member. Four fresh hidden-world searches supported this pairwise preference; full-game benefit remains separate."
        elif "regressed" in category:
            title = "A counterexample: this decision regressed"
            text = "The selected checkpoint moves away from the available case evidence here. This is retained alongside positive examples; selection on aggregate development scores does not prevent individual regressions."
        else:
            title = "The deployed player now chooses the verified pair member"
            text = "The trained player selects the preferred member of the tested pair. Earlier choices outside that pair remain untested, so this is not evidence those earlier choices were worse."
        cards = {}
        for row in (b, i, a):
            for field in ("selected_legal_index", "unguarded_legal_index"):
                m = r["moves"][row[field]]
                ids = list(m["cards"])
                ids += [r["entities"][x]["card"] for x in (m["actor"], m["target"]) if x != NO]
                for ix in ids:
                    if ix != NO: cards[ix] = card(table, ix)
        mid = "afp28-" + hashlib.sha256(json.dumps([k, selected["candidate"]["bin_sha256"]]).encode()).hexdigest()[:20]
        source = {"run": RUN, "game": k[0], "ply": k[1], "focus_ply": k[1], "player": r["mover"],
                  "perspective": "mover legitimate observation only", "played_checkpoint": "Original frozen G8 student64",
                  "compared_checkpoint": candidate_name, "played_weights_sha256": selected["controls"]["original_g8"]["identity"]["bin_sha256"],
                  "model_sha256": selected["candidate"]["bin_sha256"], "record_sha256": r["payload_sha256"],
                  "source_record_file": case["source_game_file"], "source_record_line": case["source_line"],
                  "replay_verified": True, "selection": "Diagnostic illustration for the model selected by fixed development games; never a final strength result"}
        facts = ["Same actual source position, same case seed and 64-simulation budget; G8 supplies the critic and mulligans.",
                 "G8: " + move_label(r, b["unguarded_legal_index"], table) + " before guard; " + move_label(r, b["selected_legal_index"], table) + " after guard.",
                 "V6 initialization: " + move_label(r, i["unguarded_legal_index"], table) + " before guard; " + move_label(r, i["selected_legal_index"], table) + " after guard.",
                 candidate_name + ": " + move_label(r, a["unguarded_legal_index"], table) + " before guard; " + move_label(r, a["selected_legal_index"], table) + " after guard."]
        limitations = ["These are illustrative development diagnostics. This checkpoint was selected using fixed development games, not these case scores. Neither is an independent final test.",
                       "The replay is a short window of actual recorded decision snapshots. Mandatory single-action and mulligan decisions may be omitted between snapshots.",
                       "The source trajectory was played by G8. The viewer does not simulate either compared alternative or show a counterfactual candidate continuation.",
                       "Being outside the recorded certified root set does not prove a move cannot begin another winning line.",
                       "A fresh-world pair preference is a fallible Q comparison, not a proof of globally optimal play or improved game outcomes."]
        clip = {"format": "lorcana-concept-replay/1", "id": mid, "title": title, "summary": text,
                "status": "changed_decision", "concept": category, "source": source, "source_run": RUN,
                "generated_at": selected["decision_written_utc"], "focus_ply": k[1], "setup_ply": window[0]["ply"],
                "effect_ply": k[1], "replay_scope": "recorded_decision_window", "frames": frames, "actions": actions,
                "comparison": main, "comparisons": comparisons, "facts": facts, "limitations": limitations,
                "cards": list(cards.values())[:8], "outcome": {}, "gameplay_strength_claim": False,
                "learning_evidence": {"category": category, "baseline": b, "initialization": i, "candidate": a,
                    "verification": case["verification"], "case_id": case["case_id"], "guard_already_correct": proof and proof_hit(b, True) and proof_hit(a, True)}}
        replay_path = out / "replays" / (mid + ".json")
        if replay_path.exists(): require(load(replay_path) == clip, "refuse changing an already published immutable replay")
        else: atomic(replay_path, clip)
        examples.append({"id": mid, "title": title, "summary": text, "status": "changed_decision", "concept": category,
                         "source": source, "cards": clip["cards"], "replay": "observer/replays/" + mid + ".json",
                         "replay_url": "/?run=" + RUN + "&view=watch&moment=" + mid, "focus_ply": k[1],
                         "available_steps": len(frames), "comparison": main, "guard_already_correct": clip["learning_evidence"]["guard_already_correct"],
                         "benefit_established": False, "gameplay_strength_claim": False})
    result = {"format": EXAMPLES_FORMAT, "run": RUN, "status": "complete", "complete": True,
              "updated_at": datetime.now(timezone.utc).isoformat(), "selected_step": selected["selected_step"],
              "candidate_bin_sha256": selected["candidate"]["bin_sha256"], "case_change_counts": changes,
              "examples": examples, "source_probe_cases": len(after), "examples_representative": False,
              "selection_rule": "One fixed-hash case per evidence category, preferring different source games; improvement, finish recognition, and a regression if available.",
              "source_selection": {"path": str(selected_path), "sha256": sha(selected_path)},
              "selection_basis": "Fixed development games select the checkpoint; these same-position diagnostics illustrate its choices.",
              "selected_development_metrics": selected["selected_metrics"],
              "source_case_file": selected["case_file"], "source_case_manifest": selected["case_manifest"],
              "source_probes": {"baseline": bp, "initialization": ip, "candidate": ap},
              "source_record_files": summary["record_files"], "card_table_sha256": sha(table_path),
              "script_sha256": sha(Path(__file__)), "model_or_game_execution": False,
              "training_modified": False, "promotion": False, "deck_mutations": False, "deck_search": False}
    atomic(out / "learning-examples.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, default=ROOT / "planner/runs" / RUN)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--card-table", type=Path, default=ROOT / "worktrees/argon-full-policy-20261128/crates/planner/data/card-tokens.json")
    parser.add_argument("--limit", type=int, choices=(2, 3), default=3)
    args = parser.parse_args()
    result = derive(args.run_root, args.out or args.run_root / "observer", args.card_table, args.limit)
    print(json.dumps({"complete": result["complete"], "selected_step": result["selected_step"], "examples": [
        {"id": e["id"], "category": e["concept"], "game": e["source"]["game"], "ply": e["focus_ply"],
         "before": e["comparison"]["baseline"]["action"], "after": e["comparison"]["candidate"]["action"]}
        for e in result["examples"]]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
