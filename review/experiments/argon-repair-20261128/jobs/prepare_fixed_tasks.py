#!/usr/bin/env python3
"""Prepare immutable meta-deck tasks. This module never starts games or mutates decks."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import shutil

RUN = Path(__file__).resolve().parent.parent
WITHHELD = {"Amber/Sapphire", "Amethyst/Emerald", "Ruby/Steel"}
MASK = (1 << 64) - 1


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def mix64(x):
    z = (x + 0x9E3779B97F4A7C15) & MASK
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
    return z ^ (z >> 31)


class EngineRng:
    def __init__(self, seed): self.x = seed or 0x9E3779B97F4A7C15
    def next(self):
        x = self.x; x ^= (x << 13) & MASK; x ^= x >> 7; x ^= (x << 17) & MASK
        self.x = x & MASK
        return self.x
    def shuffle(self, cards):
        for i in range(len(cards) - 1, 0, -1):
            j = self.next() % (i + 1)
            cards[i], cards[j] = cards[j], cards[i]


def read_bank(path):
    value = json.loads(Path(path).read_text())
    if value.get("format") != "lorcana-fixed-decks/1":
        raise ValueError("Expected the provided immutable meta-deck bank")
    groups = defaultdict(lambda: defaultdict(list))
    for deck in value["decks"]:
        if len(deck["cards"]) != 60 or max(Counter(deck["cards"]).values()) > 4:
            raise ValueError("A provided deck violates the fixed 60-card/copy contract")
        if deck["ink_pair"] in WITHHELD:
            raise ValueError("A reporting-only ink pair reached the training bank")
        groups[deck["ink_pair"]][deck["family"]].append(deck)
    if len(groups) != 12:
        raise ValueError("All twelve training ink pairs are required")
    return groups


def write_tasks(path, groups, deals, seed_base, sample_seed, role):
    """Source-list identity, all card multiplicities and both starts are preserved."""
    path = Path(path)
    if path.exists(): raise FileExistsError(path)
    pairs = sorted(groups)
    if deals <= 0 or deals % len(pairs):
        raise ValueError("Deals must be a positive multiple of twelve")
    rng = random.Random(sample_seed)
    schedule = [(pairs[i % 12], pairs[(i % 12 + i // 12) % 12]) for i in range(deals)]
    rng.shuffle(schedule)
    appearances = Counter(); source_names = set()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as out:
        for i, (pa, pb) in enumerate(schedule):
            def choose(pair):
                family = rng.choice(sorted(groups[pair]))
                return rng.choice(groups[pair][family])
            da, db = choose(pa), choose(pb)
            cards = [da["cards"], db["cards"]]
            seed = seed_base + i
            shuffled = [x.copy() for x in cards]
            r = EngineRng(mix64(2 * seed))
            for deck in shuffled: r.shuffle(deck)
            for pair in (pa, pb): appearances[pair] += 2
            source_names.update((da["name"], db["name"]))
            for start in (0, 1):
                task = {"format": "lorcana-rust-selfplay-tasks/1", "pair": seed,
                        "game": 2 * seed + start, "seed": seed, "start": start,
                        "opening": "mulligan", "decks": cards,
                        "deck_kinds": [f"fixed-meta:{pa}:{da['name']}", f"fixed-meta:{pb}:{db['name']}"],
                        "setup": {"decks_top_first": [x[7:] for x in shuffled], "hands": [x[:7] for x in shuffled],
                                  "starting": start, "rng_seed": mix64(2 * seed + 1)},
                        "deal": {"index": i, "role": role, "decks": [da["name"], db["name"]],
                                 "ink_pairs": [pa, pb], "families": [da["family"], db["family"]]},
                        "made_by": "meta-learning-repair-20261127; provided fixed source decks; no deck mutation"}
                out.write(json.dumps(task, ensure_ascii=False, separators=(",", ":")) + "\n")
    manifest = {"role": role, "file": str(path), "deals": deals, "tasks": deals * 2,
                "selfplay_games": deals * 2, "evaluation_games": deals * 4,
                "seed_range": [seed_base, seed_base + deals - 1], "sample_seed": sample_seed,
                "source_lists": len(source_names), "pair_player_game_appearances": dict(sorted(appearances.items())),
                "sha256": digest(path), "deck_mutations": False,
                "sampling": "Equal pair floor per physical deck seat; uniform family then source list; both starting players."}
    atomic(path.with_name("manifest.json"), manifest)
    return manifest


def prepare(root, bank, selfplay_deals=384, gate_deals=1008, seed_base=95_100_000_000, gate_seed_base=95_200_000_000):
    root, bank = Path(root).resolve(), Path(bank).resolve()
    if (root / "protocol.json").exists():
        protocol = json.loads((root / "protocol.json").read_text())
        if protocol.get("deck_mutations") is not False:
            raise ValueError("The protocol must disable deck mutations")
        data = protocol.get("data", {})
        if (data.get("training_seed_base", seed_base) != seed_base
                or data.get("gate_seed_base", gate_seed_base) != gate_seed_base):
            raise ValueError("Task seeds disagree with the frozen protocol")
        settings = protocol.get("settings", {})
        if (settings.get("selfplay_games", 2 * selfplay_deals) != 2 * selfplay_deals
                or settings.get("eval_games", 4 * gate_deals) != 4 * gate_deals):
            raise ValueError("Task counts disagree with the frozen protocol")
    if root.joinpath("arms").exists():
        raise RuntimeError("Cannot prepare after an arm has started")
    destination = root / "data/bank-train.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if digest(destination) != digest(bank):
            raise RuntimeError("Refusing to replace the fixed bank")
    else: shutil.copyfile(bank, destination)
    groups = read_bank(destination)
    if not (seed_base + selfplay_deals <= gate_seed_base or gate_seed_base + gate_deals <= seed_base):
        raise ValueError("Training and gate seed blocks overlap")
    reports = [write_tasks(root / "tasks/gen-001/tasks.jsonl", groups, selfplay_deals,
                           seed_base, "repair-20261127:training", "training"),
               write_tasks(root / "gate/tasks.jsonl", groups, gate_deals,
                           gate_seed_base, "repair-20261127:gate", "promotion_gate")]
    result = {"format": "lorcana-fixed-meta-repair-inputs/1", "deck_mutations": False,
              "bank": {"file": "data/bank-train.json", "sha256": digest(destination),
                       "source": str(bank), "training_pairs": sorted(groups),
                       "withheld_pairs": sorted(WITHHELD)}, "task_manifests": reports}
    atomic(root / "data/prepared.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, default=RUN)
    parser.add_argument("--bank", type=Path, required=True)
    parser.add_argument("--selfplay-deals", type=int, default=384)
    parser.add_argument("--gate-deals", type=int, default=1008)
    parser.add_argument("--seed-base", type=int, default=95_100_000_000)
    parser.add_argument("--gate-seed-base", type=int, default=95_200_000_000)
    a = parser.parse_args()
    print(json.dumps(prepare(a.run_root, a.bank, a.selfplay_deals, a.gate_deals, a.seed_base, a.gate_seed_base), indent=2))


if __name__ == "__main__": main()
