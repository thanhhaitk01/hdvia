"""Deterministic QA for HDVIA external-provider freshness states.

Covers LIVE -> CACHE -> PROVIDER ERROR without requiring real internet calls,
then verifies Journey Intelligence remains structurally usable when external
weather/status inputs are degraded.
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

undefined