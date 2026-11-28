"""Read-only, bounded evidence for what coherent-deck training changed.

This adapter never loads a learner, task bank, or game engine. Training gates,
post-hoc transfer controls, and illustrative choices retain separate meanings.
"""
from itertools import combinations
from pathlib import Path
import re

from observer.transfer_reader import obj, seq, number, text, read, source, safe

TRAINING_RUN = "meta-transfer-20261125"
DISCOVERY_RUN = "deck-transfer-20261126"
MID = re.compile(r"mt26-[0-9a-f]{20}\Z")
INKS = ("Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel")


def _folder(root, run):
    base = Path(root).resolve()
    folder = base / "planner/runs" / run
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError("Learning evidence must stay within the lab")
    return folder


def _generation(path):
    match = re.search(r"net-([0-9]+)\.json\Z", text(path))
    return int(match[1]) if match else None


def _move(raw):
    raw = obj(raw)
    return {"action": text(raw.get("action")), "label": text(raw.get("label", raw.get("action"))),
            "share": number(raw.get("share")), "checkpoint": text(raw.get("checkpoint")),
            "top_moves": [{"action": text(x.get("action")), "label": text(x.get("label", x.get("action"))),
                           "share": number(x.get("share")), "visits": number(x.get("visits"))}
                          for x in seq(raw.get("top_moves"))[:6] if isinstance(x, dict)]}


def _action_cards(action):
    value = re.sub(r"\s*\((?:Cast|Shift|DuoShift|ComboShift)\s*\{.*\}\)\s*$", "", action)
    for prefix in ("ink ", "play ", "quest with ", "challenge ", "move "):
        if value.startswith(prefix):
            value = value[len(prefix):]
            return [text(x, 200) for x in re.split(r" vs | to ", value) if x]
    if value.startswith("activate ") and " of " in value:
        return [text(value.split(" of ", 1)[1], 200)]
    return []


def _description(before, after):
    """Describe the compared actions, never inherit a nearby event's title."""
    b, a = before["action"], after["action"]
    if b.startswith("ink ") and a.startswith("ink "):
        return ("A different card becomes ink", "inking",
                "A005 inks " + b[4:] + ". The trained checkpoint inks " + a[4:] + ", keeping the first card available in hand.")
    if b.startswith("challenge ") and a.startswith("play "):
        return ("Challenge now or play another card", "challenge_choice",
                "The old checkpoint chooses a challenge; the trained checkpoint plays " + _action_cards(a)[0] + " instead.")
    if b.startswith("move ") and a.startswith("play "):
        mode = "Shift" if re.search(r"\((?:Duo|Combo)?Shift\s*\{", a) else "normal play"
        return ("Play a character instead of moving one", "board_development",
                "The old checkpoint moves a character to a location. The trained checkpoint chooses a " + mode + " of " + _action_cards(a)[0] + ".")
    if b == "end turn" and a.startswith("quest with "):
        return ("Quest before ending the turn", "quest_choice",
                "A005 ends the turn. The trained checkpoint quests with " + a[len("quest with "):] + ".")
    if b == "end turn" and a.startswith("play "):
        return ("Play a card before ending the turn", "action_choice",
                "A005 ends the turn. The trained checkpoint plays " + _action_cards(a)[0] + ".")
    if a.startswith("activate "):
        return ("Activate an item instead of playing a character", "ability_choice",
                "The checkpoints choose different uses of their available turn: " + b + ", versus " + a + ".")
    return ("Choose a different card to play", "card_choice",
            "On the same position, the checkpoints choose different plays. This records a policy change, not a demonstrated improvement.")


def _examples(prior, report, catalog):
    out = []
    by_name = {x.get("label"): x for x in obj(catalog.get("cards")).values() if isinstance(x, dict)}
    candidates = seq(obj(report.get("learning_evidence")).get("examples"))
    for row in candidates[:16]:
        if not isinstance(row, dict) or not MID.fullmatch(text(row.get("id"))):
            continue
        s = obj(row.get("source"))
        if s.get("run") != TRAINING_RUN:
            continue
        replay = obj(read(prior, "observer/replays/" + row["id"] + ".json", {}))
        if (replay.get("format") != "lorcana-concept-replay/1" or replay.get("id") != row["id"]
                or obj(replay.get("source")).get("run") != TRAINING_RUN
                or obj(replay.get("source")).get("replay_verified") is not True):
            continue
        c = obj(row.get("comparison"))
        if c.get("available") is not True:
            continue
        before, after = _move(c.get("baseline")), _move(c.get("candidate"))
        if not before["action"] or not after["action"] or before["action"] == after["action"]:
            continue
        before["checkpoint"] = before["checkpoint"] or "A005"
        after["checkpoint"] = after["checkpoint"] or text(s.get("compared_checkpoint"))
        title, concept, summary = _description(before, after)
        repeat = obj(c.get("repeat"))
        stable = (obj(repeat.get("baseline")).get("action") == before["action"]
                  and obj(repeat.get("candidate")).get("action") == after["action"]
                  and type(obj(repeat.get("baseline")).get("seed")) is int
                  and obj(repeat.get("baseline")).get("seed") == obj(repeat.get("candidate")).get("seed"))
        cards = []
        for role, names in (("before", _action_cards(before["action"])), ("after", _action_cards(after["action"]))):
            for name in names:
                card = obj(by_name.get(name))
                cards.append({"id": card.get("id", name), "name": name, "card": name, "role": role})
        facts = ["Both checkpoints saw the same position and used 64 search simulations.",
                 "Both choices repeated on a second matched search seed." if stable else "The compared choices vary across the matched search repeats.",
                 "The recorded game was played by " + text(s.get("played_checkpoint"), 200) + ". The two queried choices are not two recorded continuations."]
        out.append({"id": row["id"], "title": title, "summary": summary, "concept": concept,
                    "replay_url": "/?run=" + TRAINING_RUN + "&view=watch&moment=" + row["id"],
                    "source": source(s), "before": before, "after": after,
                    "repeat_stable": stable, "benefit_established": False, "cards": cards,
                    "facts": facts, "source_event_title": text(row.get("source_event_title")),
                    "limitation": "A repeatable changed choice does not establish that the move is better, prepares a combo, or represents a learned general principle."})
    # Lead with the clearest directly inspectable change; preserve source order otherwise.
    return sorted(out, key=lambda e: e["concept"] != "inking")[:8]


def _control_rows(discovery, report):
    rows = []
    available = obj(obj(report.get("learning_evidence")).get("fixed_opponent_controls"))
    for lane in ("pro", "air"):
        raw = obj(obj(available.get(lane)).get("result"))
        if not raw:
            raw = obj(read(discovery, "control/" + lane + "/results.json", {}))
        if raw.get("format") != "fixed-opponent-transfer-control/1" or raw.get("lane") != lane:
            continue
        if obj(raw.get("validity")).get("valid") is not True:
            continue
        pairs = [("Overall", obj(raw.get("overall")))] + list(obj(raw.get("by_ink_pair")).items())
        for pair, values in pairs:
            if pair != "Overall" and pair not in ("Amber/Sapphire", "Amethyst/Emerald", "Ruby/Steel"):
                continue
            values = obj(values)
            interval = seq(values.get("interval"))
            rows.append({"lane": lane, "pair": pair, "candidate_score": number(values.get("candidate_score")),
                         "control_score": number(values.get("control_score")), "delta": number(values.get("delta")),
                         "interval": [number(x) for x in interval[:2]], "games": number(values.get("games")),
                         "deals": number(values.get("deals")), "phase": "reporting_only", "post_hoc": True,
                         "candidate_generation": number(obj(raw.get("source_candidate")).get("generation")),
                         "selection_used": False, "source": "planner/runs/" + DISCOVERY_RUN + "/control/" + lane + "/results.json"})
    return rows


def _combo_walkthrough(prior, catalog):
    mid = "mt26-7615e9c7575698f1d2be"
    raw = obj(read(prior, "observer/replays/" + mid + ".json", {}))
    s = obj(raw.get("source"))
    frames = seq(raw.get("frames"))
    if raw.get("id") != mid or s.get("run") != TRAINING_RUN or s.get("replay_verified") is not True or len(frames) < 40:
        return None
    def card(frame, name):
        return next((x for x in seq(obj(frames[frame]).get("board")) if isinstance(x, dict) and x.get("name") == name), {})
    luisa_name = "Luisa Madrigal - Pushing Through"
    duchess_name = "Duchess - Cosmopolitan Cat"
    berlioz_name = "Berlioz - Tiny Rascal"
    initial, damaged = card(35, luisa_name), card(38, luisa_name)
    duchess, survivor = card(38, duchess_name), card(39, duchess_name)
    if not (initial and damaged and duchess and survivor and not card(39, luisa_name)
            and card(36, berlioz_name) and initial.get("entity") == damaged.get("entity")
            and duchess.get("entity") == survivor.get("entity")):
        return None
    initial_damage, setup_damage = number(initial.get("damage")), number(damaged.get("damage"))
    strength, willpower = number(duchess.get("strength")), number(initial.get("willpower"))
    if None in (initial_damage, setup_damage, strength, willpower):
        return None
    added = setup_damage - initial_damage
    if not (added > 0 and initial_damage + strength < willpower <= setup_damage + strength
            and (initial_damage, setup_damage, strength, willpower) == (1, 2, 1, 3)
            and damaged.get("strength") == 0 and survivor.get("damage") == 0):
        return None
    by_name = {x.get("label"): x for x in obj(catalog.get("cards")).values() if isinstance(x, dict)}
    c = obj(raw.get("comparison"))
    followup = "challenge " + duchess_name + " vs " + luisa_name
    both = all(obj(c.get(key)).get("action") == followup for key in ("baseline", "candidate"))
    return {"id": mid, "title": "One damage makes a small challenger lethal",
            "summary": "Berlioz adds the missing damage; Duchess then finishes Luisa and survives the challenge.",
            "cards": [{"id": obj(by_name.get(name)).get("id", name), "name": name, "card": name}
                      for name in (berlioz_name, duchess_name, luisa_name)],
            "steps": [{"label": "Before the setup", "description": "Luisa already has 1 damage on 3 willpower. Duchess has 1 strength; challenging now would leave Luisa at 2 damage.", "frame": 35, "damage": initial_damage, "willpower": willpower},
                      {"label": "Play Berlioz", "description": "Berlioz enters play. Its ability sequence adds 1 damage to Luisa.", "frame": 36, "damage": initial_damage, "willpower": willpower},
                      {"label": "The target is now vulnerable", "description": "Luisa has 2 damage. Duchess still has 1 strength.", "frame": 38, "damage": setup_damage, "willpower": willpower},
                      {"label": "Challenge and remove Luisa", "description": "Duchess challenges for the final 1 damage. Luisa is banished; Duchess remains with 0 damage because Luisa has 0 strength.", "frame": 39, "damage": setup_damage + strength, "willpower": willpower}],
            "arithmetic": {"initial_damage": initial_damage, "ability_damage": added, "challenge_damage": strength,
                           "willpower": willpower, "without_setup": initial_damage + strength, "total": setup_damage + strength},
            "source": source(s), "replay_url": "/?run=" + TRAINING_RUN + "&view=watch&moment=" + mid,
            "observed_execution": True, "newly_learned": None, "new_learning_established": False,
            "both_checkpoints_choose_followup": both,
            "game_won": obj(raw.get("outcome")).get("won"),
            "limitation": "This proves a useful two-card sequence was executed in the recorded position. Both checkpoints chose the follow-up challenge; it does not prove the new training taught the combo. The recorded player lost the full game."}


def _capability_examples(prior):
    """Separate demonstrated execution from evidence that training improved it."""
    specs = (
        ("actions", "mt26-923cb8af273777d88e5f", "play", "play Develop Your Brain (",
         "The bot played Develop Your Brain, an action card, in a recorded Pro game."),
        ("locations", "mt26-e79b242645265cb6e7a2", "relocate", "move Demona - Imperious Spellcaster to Merlin's Shop and Smithy - Magical Market",
         "The bot played Merlin's Shop and Smithy, then moved Demona to that location."),
        ("activated_abilities", "mt26-e79b242645265cb6e7a2", "activate", "activate 160 of Demona - Imperious Spellcaster",
         "The bot activated Demona's ability in a recorded Air game."),
    )
    out = {}
    for key, mid, kind, label, summary in specs:
        raw = obj(read(prior, "observer/replays/" + mid + ".json", {}))
        s = obj(raw.get("source"))
        if raw.get("id") != mid or s.get("run") != TRAINING_RUN or s.get("replay_verified") is not True:
            continue
        matches = [a for a in seq(raw.get("actions")) if isinstance(a, dict)
                   and a.get("kind") == kind and text(a.get("label")).startswith(label)]
        if key == "locations" and not any(text(a.get("label")).startswith("play Merlin's Shop and Smithy - Magical Market (")
                                           for a in seq(raw.get("actions")) if isinstance(a, dict)):
            continue
        if not matches:
            continue
        out[key] = {"id": mid, "summary": summary, "source": source(s),
                    "ply": number(matches[0].get("ply")), "action": text(matches[0].get("label")),
                    "replay_url": "/?run=" + TRAINING_RUN + "&view=watch&moment=" + mid,
                    "path": "planner/runs/" + TRAINING_RUN + "/observer/replays/" + mid + ".json"}
    return out


def _historical_mulligan(root):
    run = "mulligan-test-20261121"
    folder = _folder(root, run)
    raw = obj(read(folder, "results.json", {}))
    notes = safe(folder, "results.md")
    if notes is None or notes.stat().st_size > 64 * 1024:
        return None
    body = notes.read_text()
    validity = obj(raw.get("validity"))
    interval = seq(obj(raw.get("interval95")).get("score"))
    score = number(obj(raw.get("point")).get("score"))
    if not (raw.get("valid") is True and validity.get("games") == 8000
            and all(validity.get(k) == 0 for k in ("errors", "unfinished", "replay_failed"))
            and score is not None and len(interval) == 2 and all(number(x) is not None for x in interval)
            and "A2" in body and "keeping" in body and "random decks" in body):
        return None
    return {"source_run": run, "checkpoint": "A2", "games": validity["games"], "score": score,
            "interval": interval, "control": "Identical A2 keeping every opening hand", "deck_scope": "fresh random decks",
            "errors": 0, "phase": "historical_evaluation", "selection_used_in_current_run": False,
            "path": "planner/runs/" + run + "/results.md",
            "limitation": "This establishes benefit for the earlier A2 value-mulligan feature against always keeping on random decks. It does not isolate improvement from the current meta-deck training."}


def learning_story(root):
    prior, discovery = _folder(root, TRAINING_RUN), _folder(root, DISCOVERY_RUN)
    report = obj(read(discovery, "report.json", {}))
    protocol = obj(read(prior, "protocol.json", {}))
    bank = obj(read(prior, "data/summary.json", {}))
    task_validation = obj(read(prior, "adaptive/data/VALIDATION.json", {}))
    catalog = obj(read(discovery, "data/cards.json", {}))
    e = obj(report.get("learning_evidence"))
    training = {x.get("lane"): x for x in seq(e.get("previous_training")) if isinstance(x, dict)}
    curves, lanes = [], []
    for lane, name in (("pro", "MacBook Pro"), ("air", "MacBook Air")):
        state = obj(read(prior, lane + "/status.json", {}))
        t = obj(training.get(lane))
        promotions = {x.get("generation") for x in seq(state.get("promotions")) if isinstance(x, dict)}
        lanes.append({"lane": lane, "name": name, "generations": number(t.get("generations", state.get("completed_generations"))),
                      "games": number(t.get("games")), "decisions": number(t.get("decisions")),
                      "accepted_generation": _generation(state.get("best", t.get("accepted_checkpoint"))),
                      "last_generation": _generation(state.get("learner", t.get("last_checkpoint")))})
        for row in seq(state.get("evaluations"))[:64]:
            if not isinstance(row, dict) or row.get("valid") is not True or row.get("reporting_only"):
                continue
            m = re.fullmatch(r"gate-g([0-9]+)-vs-(A005|best)", text(row.get("name")))
            if m is None:
                continue
            generation = int(m[1])
            curves.append({"lane": lane, "generation": generation, "score": number(row.get("score")),
                           "interval": [number(row.get("lower")), number(row.get("upper"))], "games": number(row.get("games")),
                           "series": "vs_a005" if m[2] == "A005" else "vs_incumbent", "phase": "training_gate",
                           "selection_used": m[2] == "best", "accepted": generation in promotions if m[2] == "best" else None,
                           "opponent": text(row.get("opponent")),
                           "source": "planner/runs/" + TRAINING_RUN + "/" + lane + "/status.json"})
    coverage = []
    groups = obj(bank.get("groups"))
    for pair in combinations(INKS, 2):
        name = "/".join(pair)
        role = "withheld" if name in seq(bank.get("withheld_pairs")) else "training"
        counts = obj(obj(groups.get("heldout" if role == "withheld" else "train")).get("by_pair"))
        coverage.append({"pair": name, "role": role, "decks": number(counts.get(name)),
                         "practice_per_generation": None,
                         "validated_schedule_appearances": number(task_validation.get("training_player_game_appearances_per_pair_per_gen"))
                         if role == "training" and task_validation.get("status") == "PASS" else None,
                         "schedule_verified_generations": seq(task_validation.get("global_training_generations")) if role == "training" else [],
                         "practice_count_kind": "Scheduled player-game appearances, not distinct games or a count of lessons learned",
                         "source": "planner/runs/" + TRAINING_RUN + "/data/summary.json"})
    examples = _examples(prior, report, catalog)
    combo = _combo_walkthrough(prior, catalog)
    capabilities = _capability_examples(prior)
    mulligan = _historical_mulligan(root)
    index = obj(read(prior, "observer/concepts.json", {}))
    observed = [r for r in seq(index.get("examples")) if isinstance(r, dict) and r.get("status") == "observed_sequence"
                and obj(r.get("source")).get("run") == TRAINING_RUN and obj(r.get("source")).get("replay_verified") is True]
    observed_counts = {key: sum(r.get("concept") == key for r in observed) for key in
                       ("ramp", "draw", "singing", "shift", "challenge_trade", "setup_follow_through")}
    defs = [
        ("inking", "Which card becomes ink", "changed_choice", ("inking",),
         "The trained checkpoint consistently chooses a different card to ink in the displayed position. Its advantage has not been tested."),
        ("board_development", "Developing the board", "changed_choice", ("board_development", "card_choice"),
         "Same-position comparisons show different card and location choices. They do not yet establish better sequencing."),
        ("challenge_choice", "Challenges and other uses of a turn", "changed_choice", ("challenge_choice", "quest_choice"),
         "The trained checkpoint sometimes chooses a play or quest where A005 challenges or ends its turn. Benefit remains unmeasured."),
        ("ramp", "Adding ink through abilities", "observed", (),
         "Verified source games contain extra ink from abilities. There is no controlled before/after ramp-skill score."),
        ("draw", "Drawing more cards", "observed", (),
         "Verified source games contain card-draw abilities. Their appearance does not prove training improved when to use them."),
        ("singing", "Using characters to sing", "observed", (),
         "Songs were sung in recorded games. No measured singing-skill improvement has been established."),
        ("combo_setup", "Preparing and executing a useful combo", "observed" if combo else "not_measured", (),
         "Berlioz adds the damage Duchess needs to finish Luisa in a verified recorded game. Both checkpoints choose the follow-up challenge, so newly learned combo skill is not established." if combo else "No validated combo walkthrough is available in this evidence snapshot."),
        ("mulligans", "Choosing the opening hand", "not_measured", (),
         "Mulligans used the learned value model. This run did not directly train a mulligan policy or isolate improvement in opening-hand choices."),
        ("lethal", "Recognising a winning finish", "not_measured", (),
         "No controlled before/after lethal-recognition score has been produced for this run."),
    ]
    skills = []
    for key, title, status, concepts, summary in defs:
        ids = [x["id"] for x in examples if x["concept"] in concepts]
        if status == "changed_choice" and not ids:
            status = "not_measured"
        if status == "observed" and not observed_counts.get(key) and not (key == "combo_setup" and combo):
            status = "not_measured"
        skills.append({"id": key, "title": title, "status": status, "summary": summary,
                       "examples": ids, "observed_examples": observed_counts.get(key, 0),
                       "changed_examples": len(ids), "benefit_tested_examples": 0, "benefit_established": False})
    for key, title in (("actions", "Playing action cards"), ("locations", "Using locations"),
                       ("activated_abilities", "Using activated abilities")):
        evidence = capabilities.get(key)
        skills.append({"id": key, "title": title, "status": "observed" if evidence else "not_measured",
                       "summary": evidence["summary"] if evidence else "No source-validated example has been published in this snapshot.",
                       "examples": [evidence["id"]] if evidence else [], "observed_examples": 1 if evidence else 0,
                       "changed_examples": 0, "benefit_tested_examples": 0, "benefit_established": False,
                       "can_execute_demonstrated": bool(evidence), "new_training_improvement_established": False,
                       "evidence_source": evidence})
    if mulligan:
        row = next(s for s in skills if s["id"] == "mulligans")
        row.update(status="previously_measured", can_execute_demonstrated=True,
                   summary=("The bot does mulligan using its value model. An earlier A2 test over 8,000 games scored "
                            + f"{100 * mulligan['score']:.1f}% [{100 * mulligan['interval'][0]:.1f}%, {100 * mulligan['interval'][1]:.1f}%]"
                            + " against identical A2 always keeping. Improvement from this meta-deck run is not isolated."),
                   historical_benefit_established=True, new_training_improvement_established=False,
                   evidence_source=mulligan)
    settings, pool = obj(protocol.get("settings")), obj(protocol.get("pool"))
    transfers = _control_rows(discovery, report)
    overall = {x["lane"]: x for x in transfers if x["pair"] == "Overall"}
    complete_controls = all(lane in overall for lane in ("pro", "air"))
    air_interval = seq(obj(overall.get("air")).get("interval"))
    pro_interval = seq(obj(overall.get("pro")).get("interval"))
    positive_air = len(air_interval) == 2 and number(air_interval[0]) is not None and air_interval[0] > 0
    inconclusive_pro = (len(pro_interval) == 2 and all(number(x) is not None for x in pro_interval)
                        and pro_interval[0] <= 0 <= pro_interval[1])
    positive_both_amber = all(any(x["lane"] == lane and x["pair"] == "Amber/Sapphire" and len(x["interval"]) == 2
                                  and number(x["interval"][0]) is not None and x["interval"][0] > 0 for x in transfers)
                              for lane in ("pro", "air"))
    headline = {"title": "Inspect the evidence for learning.", "summary": "Completed valid matched controls are not available in this snapshot. Missing measurements are not evidence of improvement or regression."}
    if complete_controls:
        headline = {"title": "Stronger play. Some transfer. The skill explanation is still incomplete." if positive_air and inconclusive_pro else "Training results and changed decisions.",
                    "summary": (("Matched controls show the Air improved overall on the three withheld pairs; the Pro's overall transfer change is inconclusive. " if positive_air and inconclusive_pro else "The matched results below compare each learner with A005 on identical decks against a fixed opponent. ")
                                + ("Amber/Sapphire improved on both machines. " if positive_both_amber else "")
                                + "The examples below show actual changed decisions, not demonstrated concept mastery.")}
    how = text(e.get("how")).lower()
    return {"format": "lorcana-learning-story/1", "source_run": TRAINING_RUN,
            "updated_at": report.get("updated_at"),
            "headline": headline,
            "method": {"training_decks": number(pool.get("coherent_training_decks")), "heldout_decks": number(pool.get("heldout_decks")),
                       "training_sims": number(settings.get("training_sims")), "evaluation_sims": number(settings.get("gate_sims")),
                       "fitting_passes": 4 if "four fitting passes" in how else None, "replay_window": 4 if "four-generation" in how else None,
                       "direct_mulligan_policy_training": settings.get("direct_mulligan_policy_training"),
                       "description": "Human tournament and representative decklists provided coherent decks, not human move solutions. The neural player practised self-play and fitted search-choice and value targets.",
                       "prior_exposure": text(protocol.get("prior_exposure")),
                       "steps": [{"title": "Practise coherent decks", "description": "Training uses twelve color pairs from the recorded source deck bank."},
                                 {"title": "Search for better moves", "description": "1,024 simulations per decision supply search-visit policy and game/search value targets."},
                                 {"title": "Update the network", "description": "Four fitting passes use a replay window of four generations."},
                                 {"title": "Check what transfers", "description": "Fresh games at 64 simulations compare old and new pilots on three withheld color pairs."}],
                       "source": "planner/runs/" + TRAINING_RUN + "/protocol.json"},
            "lanes": lanes, "training_curves": curves, "transfers": transfers,
            "pair_coverage": coverage, "skills": skills, "examples": examples, "combo_walkthrough": combo,
            "capability_examples": capabilities, "historical_mulligan": mulligan,
            "limits": ["The current deck-discovery run freezes its pilots; it is not another neural-training phase.",
                       "Training gates can select checkpoints. Fixed-opponent transfer controls are post-hoc, reporting-only and never select learners or decks.",
                       "A005 had earlier random-deck exposure to all fifteen pairs. This is coherent-deck transfer, not completely unseen-pair transfer.",
                       "Pair-specific intervals are descriptive and unadjusted for multiple comparisons.",
                       "Replay examples are selected illustrations, not a representative concept-skill benchmark.",
                       "The recorded game and the two queried choices have distinct checkpoints. Only the recorded continuation is available.",
                       "No example is called an improvement without a controlled outcome comparison."]}
