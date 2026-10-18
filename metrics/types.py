"""Plain data types shared across the metric layer: what a metric is, how it is asked for, and what comes back."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from metrics.periods import Period


class Refusal(Exception):
    """A request the analyst must not answer (permission, scope or definition rule). Carries what to tell the user."""

    def __init__(self, reason: str, rule: str = "", nearest: str = ""):
        super().__init__(reason)
        self.reason, self.rule, self.nearest = reason, rule, nearest


class QueryFailed(Exception):
    """The SQL ran and failed. Distinct from an empty result and from stale data."""

    def __init__(self, msg: str, sql: str, qid: str):
        super().__init__(msg)
        self.sql, self.qid = sql, qid


@dataclass
class Params:
    """What the caller (LLM, UI or offline parser) selects. Never SQL."""

    metric: str
    dims: list = field(default_factory=list)
    filters: dict = field(default_factory=dict)  # region_code, sub_region, territory_code, distributor_id, category
    period: Period | None = None
    as_of: date | None = None
    extra: dict = field(default_factory=dict)  # builder-specific knobs, e.g. window_days


@dataclass
class Metric:
    """A certified metric: owner, definition and caveats shown to users, plus the code that builds its SQL."""

    id: str
    name: str
    owner: str
    definition: str
    domains: list  # data domains the metric reads; each must be allowed by the user's role
    date_basis: str
    currency_rule: str
    dims_allowed: list
    caveats: list
    build: Callable[[Params], str] | None
    alt: str | None = None  # id of the second definition shown alongside
    needs_amounts: bool = False  # refused for roles that see quantities only
    distributor_grain: bool = False  # refused for aggregate-only roles
    ignores_period: bool = False  # snapshot/as-of metrics: the freshness gate is not period-aware for them
    do_not_use: bool = False
    source_ids: str = ""  # M-codes in metric_definitions


@dataclass
class Result:
    metric: Metric
    params: Params
    rows: list
    columns: list
    sql: str
    query_id: str
    scope: str = ""
    as_of: date | None = None
    notes: list = field(default_factory=list)  # data-specific caveats added at run time
    regions: list = field(default_factory=list)
