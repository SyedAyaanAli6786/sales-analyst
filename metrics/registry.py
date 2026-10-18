"""Public API of the metric layer. Callers import from here; the internals live in sibling modules:

types.py      Metric, Params, Result, Refusal, QueryFailed
catalog.py    the certified metrics (definitions, owners, caveats)
builders/     SQL builders, one module per data domain
access.py     role permission checks
runner.py     compile, execute, wrap the result
"""

from metrics.catalog import CATALOG as R
from metrics.catalog import get
from metrics.data_end import data_end
from metrics.runner import run_metric, touched_regions
from metrics.sql import ALL_REGIONS
from metrics.types import Metric, Params, QueryFailed, Refusal, Result

__all__ = [
    "ALL_REGIONS",
    "Metric",
    "Params",
    "QueryFailed",
    "R",
    "Refusal",
    "Result",
    "data_end",
    "get",
    "run_metric",
    "touched_regions",
]
