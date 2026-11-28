# rules_tests: regression tests for the rules round

This folder holds the Python regression tests of the round that fixes the known Core rules bugs
(engine-rs/docs/known-issues.json). Each unit of work in that round adds one file here,
`test_<unit>.py`, and nothing else in this folder.

- **What a test pins.** One root cause per test: it names the card (its full name) and the rule from
  `references/rules-2026-10.txt`, the card's current text (rule 1.1.5) or the official ruling in
  `references/` (rule 1.1.4) that decides the result. Each test failed on main before its fix.
- **The Rust side.** The same unit's Rust tests are in `engine-rs/crates/engine/tests/fix_<unit>.rs`.
- **Names.** A unit's name is a Python identifier (lower case and underscores, no hyphens), so
  `test_<unit>.py` is importable and unittest discovery finds it.
- **Running.** From the lab root: `python3 -B -m unittest discover -s rules_tests -t . -p 'test_*.py'`
  for this folder, or one file with `python3 -B -m unittest rules_tests.test_<unit>`. The lab's full
  suite (`python3 -B -m unittest`) runs them too.
- **Changed expectations elsewhere.** When a fix changes what an older test expects (in `audit_tests/`
  or a lab-root test file), that test is updated in the same unit, with a comment citing the rule; it
  stays where it is.
