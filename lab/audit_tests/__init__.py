"""Card-by-card rules audit tests for the lab's Python engine (see README.md in this folder).

Every path the tests read is relative to this package: the lab root is its parent folder, and the
audit's own data (the batch lists and the audit notes) is in data/. The tests import the lab's modules
the normal way, so run them from the lab root:

    python3 -B -m unittest discover -s audit_tests -t . -p 'test_*.py'

The lab's whole suite (python3 -B -m unittest from the lab root) discovers this package too.
"""
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
LAB = PACKAGE.parent              # the lab root: engine.py, output/core/, engine-rs/data/
DATA = PACKAGE / 'data'
BATCHES = DATA / 'batches'        # NN.txt: the Core card labels audit batch NN covers, one per line


def _check_engine():
    """Refuse to test any Python engine but the one next to this package.

    The audit first ran these tests against a frozen copy of the Python put first on sys.path, and a
    run could mix that copy's code with another tree's catalog without anyone noticing. Here the
    engine must be LAB/engine.py, whose catalog and Rust export the tests read.
    """
    import engine

    found = Path(engine.__file__).resolve().parent
    if found != LAB:
        raise ImportError(f'audit_tests test the Python engine in {LAB}, but engine was imported '
                          f'from {found}; run the tests from {LAB}')


_check_engine()
