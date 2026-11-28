"""Plain-language export of the same read-only evidence used by the dashboard."""
from observer.learning_story import learning_story


def _cell(value):
    return str(value if value is not None else "Not measured").replace("|", "\\|").replace("\n", " ")


def _percent(value, signed=False):
    if type(value) not in (int, float):
        return "Not measured"
    return f"{100 * value:+.1f}" if signed else f"{100 * value:.1f}%"


def learning_report(root):
    data = learning_story(root)
    lines = ["# What coherent-deck training changed", "", data["headline"]["title"], "",
             data["headline"]["summary"], "",
             "[Explore the charts, cards and replays](http://127.0.0.1:8781/?run=deck-transfer-20261126&view=learning)", "",
             "## Did the skills transfer?", "",
             "The starting and trained bots piloted identical decks against the same frozen opponent. Changes below are percentage points against that matched baseline, rather than an arbitrary 50% deck-win target.", "",
             "| Learner | Deck pair | Before | After | Change | 95% paired interval | Games each |",
             "|---|---|---:|---:|---:|---|---:|"]
    for row in data.get("transfers", []):
        bounds = row.get("interval", [])
        interval = " to ".join(_percent(x, True) for x in bounds) + " pp" if len(bounds) == 2 else "Not measured"
        lines.append("| " + " | ".join(map(_cell, [row["lane"], row["pair"],
                     _percent(row.get("control_score")), _percent(row.get("candidate_score")),
                     _percent(row.get("delta"), True) + " pp", interval, row.get("games")])) + " |")
    lines += ["", "Pair-specific intervals are descriptive and unadjusted for multiple comparisons. The three pairs were withheld from this coherent-deck phase; A005 had previous random-deck exposure to them.",
              "", "## What changed in the bot's decisions?", ""]
    for example in data.get("examples", []):
        lines += ["### " + example["title"], "", example["summary"], "",
                  "- Starting bot: " + example["before"]["action"],
                  "- Trained bot: " + example["after"]["action"],
                  "- Repeated on a second search seed: " + ("yes" if example["repeat_stable"] else "no"),
                  "- Better outcome established: no", "",
                  "[Inspect this position and recorded game](http://127.0.0.1:8781" + example["replay_url"] + ")", ""]
    combo = data.get("combo_walkthrough") or {}
    if combo:
        lines += ["## An actual combined play", "", combo.get("title", "Berlioz and Duchess"), ""]
        for step in combo.get("steps", []):
            lines.append("- " + (step.get("description", step.get("title", "")) if isinstance(step, dict) else str(step)))
        for key in ("arithmetic", "summary", "limitation"):
            if isinstance(combo.get(key), str):
                lines += ["", combo[key]]
        if combo.get("replay_url"):
            lines += ["", "[Replay the combined play](http://127.0.0.1:8781" + combo["replay_url"] + ")"]
    lines += ["", "## Which skills are supported?", "",
              "| Skill | Evidence | What the records establish |", "|---|---|---|"]
    for skill in data.get("skills", []):
        lines.append("| " + " | ".join(map(_cell, [skill["title"], skill["status"].replace("_", " "), skill["summary"]])) + " |")
    method = data.get("method", {})
    lines += ["", "## How it learned", "", method.get("description", "")]
    for step in method.get("steps", []):
        lines += ["", "**" + step["title"] + ":** " + step["description"]]
    lines += ["", "## Color-pair participation", "",
              "| Colors | Role in coherent-deck training | Available source lists |", "|---|---|---:|"]
    for row in data.get("pair_coverage", []):
        lines.append("| " + " | ".join(map(_cell, [row["pair"], row["role"], row.get("decks")])) + " |")
    lines += ["", "## Limits", ""] + ["- " + x for x in data.get("limits", [])]
    return ("\n".join(lines) + "\n").encode("utf-8")
