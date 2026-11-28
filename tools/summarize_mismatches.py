#!/usr/bin/env python3
"""Summarize guest self-check stderr.

Each mismatch is one JSON object per line with "type": "self_check".
Other stderr lines are ignored.

    python3 tools/summarize_mismatches.py guest-stderr.txt
    LORCANA_SELF_CHECK=1 ./dist/lorcana-guest 2>guest-stderr.txt
"""

import json
import sys
from collections import Counter


def main() -> None:
    counts: Counter[tuple[str, str, str]] = Counter()
    rows = 0
    files = sys.argv[1:] or ["-"]
    streams = [sys.stdin] if files == ["-"] else [open(path, encoding="utf-8") for path in files]
    try:
        for stream in streams:
            for line in stream:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("type") != "self_check":
                    continue
                rows += 1
                card = row.get("card") or "(no card)"
                kind = row.get("kind") or "?"
                side = row.get("side") or "?"
                counts[(card, kind, side)] += 1
    finally:
        for stream in streams:
            if stream is not sys.stdin:
                stream.close()
    print(f"{rows} mismatches")
    for (card, kind, side), n in counts.most_common():
        print(f"{n:5}  {side:8}  {kind:16}  {card}")


if __name__ == "__main__":
    main()
