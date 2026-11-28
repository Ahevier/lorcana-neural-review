"""Write the Rust engine's card programs from this project's compiled catalog.

The Rust engine (crates/engine) interprets the same compiled card programs as the Python engine.
This keeps them in step: run it whenever output/core/executable-graph.jsonld changes. Text and
annotations the engine never reads are dropped (`source_text`, `ontology_effect`, `ruling`), and
the card order of the existing file is kept, because the engine numbers cards by position. Each card
also carries `printed_names`, the names our engine's card filters test, and `effect_chooses`, one
flag per effect: whether that ability's text chooses the cards it picks (Python
`chosen_rules.text_chooses`, which the Python engine reads from the text itself; a move chooses its
characters and location whatever the flag says, rule 4.7.1). The effects themselves stay exactly
the Python programs minus the dropped text.

  python3 -B engine-rs/tools/export_cards.py            # from the lab root; rewrites data/executable.min.json
  python3 -B engine-rs/tools/export_cards.py --check    # only report whether the file is current
"""
import argparse
import json
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[2]
OUT = LAB / 'engine-rs/data/executable.min.json'
DROP = {'source_text', 'ontology_effect', 'ruling'}
FIELDS = ('label', 'type', 'keywords', 'effects', 'statics')


def strip(value):
    if isinstance(value, dict):
        return {k: strip(v) for k, v in value.items() if k not in DROP}
    if isinstance(value, list):
        return [strip(v) for v in value]
    return value


def build():
    sys.path.insert(0, str(LAB))
    from planner.match import engine_and_cards
    E, _ = engine_and_cards()
    by_label = {c['label']: c for c in E.cards.values()}
    order = [c['label'] for c in json.loads(OUT.read_text())['cards']] if OUT.exists() else sorted(by_label)
    missing = sorted(set(by_label) - set(order))
    gone = [label for label in order if label not in by_label]
    if gone:
        raise SystemExit(f'cards in the Rust file but no longer in the catalog: {gone[:5]}')
    from cost_patterns import printed_names
    from chosen_rules import text_chooses
    cards = [{**{k: strip(by_label[label].get(k)) for k in FIELDS},
              # The names "named …" filters test (Python `printed_names`): base name, aliases, and
              # for characters each part of a combined "A & B" name.
              'printed_names': sorted(printed_names(by_label[label])),
              # A card picked as an effect resolves is "chosen" only when the text makes the pick
              # a choice, "choose" or "chosen" (docs/RULES-DECISIONS.md section 17: the glossary's
              # "requirement", 6.1.3.1 Example A, 6.7.3, 8.15.2; Python `record_chosen`): Pluto -
              # Rescue Dog's "remove up to 3 damage from one of your characters" picks one without
              # choosing it. An activated ability's cost, before its "—" (6.3.1), is left out. A
              # move's characters and location are chosen whatever this flag says (4.7.1, 4.7.3.1;
              # Rust `Game::pick_is_choice`). One flag per effect, in order; an effect without its
              # own text counts as choosing.
              'effect_chooses': [text_chooses(e['source_text'], e.get('trigger') == 'activate')
                                 if e.get('source_text') else True
                                 for e in by_label[label].get('effects') or []]}
             for label in order + missing]
    return {'cards': cards}, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    data, added = build()
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    current = OUT.read_text() if OUT.exists() else ''
    same = json.loads(current) == data if current else False
    if a.check:
        print('current' if same else 'OUT OF DATE')
        raise SystemExit(0 if same else 1)
    OUT.write_text(text)
    print(f'wrote {OUT} ({len(data["cards"])} cards{", " + str(len(added)) + " new at the end" if added else ""}); '
          f'{"unchanged in content" if same else "content changed"}')


if __name__ == '__main__':
    main()
