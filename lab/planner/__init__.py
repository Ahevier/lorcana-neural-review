"""Search-based Lorcana pilot ("turn planner") and its tuning tools.

The project's engine modules live in the parent folder; make them importable
whether this package is used from the project root or from elsewhere.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
