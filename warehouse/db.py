"""Warehouse bootstrap: working copy of the extract plus the clean views."""

import shutil
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "warehouse.duckdb"
WORK = ROOT / ".cache" / "warehouse.duckdb"
AS_OF_TODAY = "2026-09-30"  # extract date; never the system clock

_con = None


def get_con():
    """Process-wide connection on a working copy; the original is never opened for write."""
    global _con
    if _con is None:
        WORK.parent.mkdir(exist_ok=True)
        shutil.copy(SRC, WORK)
        _con = duckdb.connect(str(WORK))
        # One thread: the extract is small, and parallel aggregation made row order and float sums vary between runs.
        _con.execute("SET threads = 1")
        _con.execute((ROOT / "warehouse" / "clean.sql").read_text())
    return _con


def cursor():
    return get_con().cursor()
