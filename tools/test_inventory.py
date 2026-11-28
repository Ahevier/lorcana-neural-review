"""List every Rust test function in engine-rs/crates/*/tests/*.rs and the cards it names.

For each test: file, line, name, the card labels it uses (string literals in the test function's body
that are exactly a card's full name in engine-rs/data/cards.json) and the first line of the comment
block directly above it, if any. Counts per file. Markdown on stdout:

  python3 engine-rs/tools/test_inventory.py > test-inventory.md

Reads only. A card named in a helper function rather than in the test's own body is not credited to
the tests that call the helper; such names are listed per file under "outside any test".
"""
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ENGINE_RS = Path(__file__).resolve().parents[1]
CARDS = ENGINE_RS / 'data/cards.json'
EXECUTABLE = ENGINE_RS / 'data/executable.min.json'
RAW = re.compile(r'b?r(#*)"')
ESC = re.compile(r'\\(u\{[0-9a-fA-F]+\}|x[0-9a-fA-F]{2}|\n\s*|.)', re.S)
TEST = re.compile(r'#\[test\]')
FN = re.compile(r'\s*(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)')


def unescape(s):
    def one(m):
        e = m.group(1)
        if e.startswith('u{'):
            return chr(int(e[2:-1], 16))
        if e.startswith('x'):
            return chr(int(e[1:], 16))
        if e.startswith('\n'):
            return ''
        return {'n': '\n', 'r': '\r', 't': '\t', '0': '\0'}.get(e, e)
    return ESC.sub(one, s)


def lex(text):
    """The text with comments and the insides of string and char literals blanked (same length, newlines
    kept), and the string literals as (start, end, value)."""
    out, strings, i, n = list(text), [], 0, len(text)

    def blank(a, b):
        for k in range(a, b):
            if out[k] != '\n':
                out[k] = ' '

    while i < n:
        c = text[i]
        ident_before = i > 0 and (text[i - 1].isalnum() or text[i - 1] == '_')
        if text.startswith('//', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
        elif text.startswith('/*', i):
            depth, j = 1, i + 2
            while j < n and depth:
                if text.startswith('/*', j):
                    depth, j = depth + 1, j + 2
                elif text.startswith('*/', j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            blank(i, j)
            i = j
        elif c in 'br' and not ident_before and RAW.match(text, i):
            m = RAW.match(text, i)
            close = '"' + m.group(1)
            j = text.find(close, m.end())
            j = n if j < 0 else j
            strings.append((i, j + len(close), text[m.end():j]))
            blank(m.end(), j)
            i = j + len(close)
        elif c == '"' or (c == 'b' and not ident_before and text.startswith('b"', i)):
            start = i + (c == 'b')
            j = start + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            strings.append((i, j + 1, unescape(text[start + 1:j])))
            blank(start + 1, j)
            i = j + 1
        elif c == "'":
            if text.startswith('\\', i + 1):                       # '\n', '\'', '\u{..}', '\x7f'
                k = i + 2
                k = text.find('}', k) + 1 if text[k] == 'u' else k + 3 if text[k] == 'x' else k + 1
                if k < n and text[k] == "'":
                    blank(i + 1, k)
                    i = k + 1
                    continue
                i += 1
            elif i + 2 < n and text[i + 2] == "'":                 # 'a', '"'
                blank(i + 1, i + 2)
                i += 3
            else:                                                  # a lifetime or loop label
                i += 1
        else:
            i += 1
    return ''.join(out), strings


def tests_in(path, labels):
    text = path.read_text()
    masked, strings = lex(text)
    lines = text.split('\n')
    tests, inside = [], []
    for m in TEST.finditer(masked):
        f = FN.match(masked, m.end())
        if not f:
            continue
        open_ = masked.find('{', f.end())
        depth, j = 0, open_
        while j < len(masked):
            if masked[j] == '{':
                depth += 1
            elif masked[j] == '}':
                depth -= 1
                if depth == 0:
                    break
            j += 1
        inside.append((open_, j))
        cards = []
        for s, e, v in strings:
            if open_ <= s and e <= j + 1 and v in labels and v not in cards:
                cards.append(v)
        row = text.count('\n', 0, m.start())                      # the #[test] line, 0-based
        comment, k = None, row - 1
        while k >= 0:
            s = lines[k].strip()
            if s.startswith('//'):
                comment = s.lstrip('/!').strip()
                k -= 1
            elif s.startswith('#['):
                k -= 1
            else:
                break
        tests.append({'name': f.group(1), 'line': text.count('\n', 0, f.start(1)) + 1, 'cards': cards,
                      'comment': comment})
    outside = sorted({v for s, e, v in strings if v in labels and not any(a <= s and e <= b + 1 for a, b in inside)})
    return tests, outside


def main():
    labels = {c['full_name'] for c in json.loads(CARDS.read_text())['cards']}
    engine = {c['label'] for c in json.loads(EXECUTABLE.read_text())['cards']} if EXECUTABLE.exists() else set()
    files = sorted(ENGINE_RS.glob('crates/*/tests/*.rs'))
    found = [(p.relative_to(ENGINE_RS), *tests_in(p, labels)) for p in files]
    cell = lambda s: str(s).replace('|', '\\|')
    every = [t for _, tests, _ in found for t in tests]
    named = Counter(c for t in every for c in t['cards'])
    where = defaultdict(set)
    for rel, tests, _ in found:
        for t in tests:
            for c in t['cards']:
                where[c].add(str(rel))
    L = ['# Rust test inventory', '',
         f'Generated {datetime.now():%Y-%m-%d %H:%M} by `engine-rs/tools/test_inventory.py` from '
         f'`engine-rs/crates/*/tests/*.rs` ({len(files)} files). A test\'s cards are the string literals in its own '
         f'body that are exactly a card\'s full name in `engine-rs/data/cards.json` ({len(labels):,} cards). Card '
         'names that sit in helper functions outside any test body are listed per file under "outside any test" '
         'and are not credited to the tests that call those helpers. The comment is the first line of the comment '
         'block directly above the test (attributes skipped), if there is one.', '',
         '## Totals', '',
         '| File | Tests | Tests naming a card | Distinct cards in tests | Card names outside any test |',
         '|---|---:|---:|---:|---:|']
    for rel, tests, outside in found:
        L.append(f'| {rel} | {len(tests)} | {sum(1 for t in tests if t["cards"])} | '
                 f'{len({c for t in tests for c in t["cards"]})} | {len(outside)} |')
    L += [f'| **All** | **{len(every)}** | **{sum(1 for t in every if t["cards"])}** | **{len(named)}** | '
          f'**{len({c for _, _, o in found for c in o})}** |', '']
    if engine:
        off = sorted(set(named) - engine)
        L += [f'{len(set(named) & engine)} of the {len(named)} distinct cards named in tests are in the engine catalog '
              f'(`engine-rs/data/executable.min.json`, {len(engine):,} cards)'
              + (f'; not in it: {", ".join(off)}.' if off else '.'), '']
    for rel, tests, outside in found:
        L += [f'## {rel} ({len(tests)} tests)', '', '| Line | Test | Cards | Comment |', '|---:|---|---|---|']
        for t in tests:
            L.append(f'| {t["line"]} | `{t["name"]}` | {cell("; ".join(t["cards"])) or "-"} | '
                     f'{cell(t["comment"]) if t["comment"] else "-"} |')
        L += ['', 'Outside any test: ' + (cell('; '.join(outside)) if outside else 'none') + '.', '']
    L += ['## Cards named by tests', '', '| Card | Tests | Files |', '|---|---:|---|']
    for c, k in sorted(named.items(), key=lambda kv: (-kv[1], kv[0])):
        L.append(f'| {cell(c)} | {k} | {", ".join(sorted(where[c]))} |')
    print('\n'.join(L))


if __name__ == '__main__':
    main()
