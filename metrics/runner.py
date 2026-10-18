"""Run a certified metric for a user: check access, compile SQL in code, execute on the user's scoped session."""

from __future__ import annotations

import uuid

from metrics.access import check_access
from metrics.catalog import get
from metrics.periods import TODAY
from metrics.sql import ALL_REGIONS
from metrics.types import Params, QueryFailed, Refusal, Result
from warehouse.db import get_con

_OWN_SCOPES = ("Own region", "Own sub-region", "Own territory")


def touched_regions(policy, params: Params) -> list:
    """Regions a query can read: the filtered entity's region, else the user's own region, else all."""
    f = params.filters
    cursor = get_con().cursor()

    def region_of(sql, key):
        row = cursor.execute(sql, [key]).fetchone()
        return [row[0]] if row else ALL_REGIONS

    if f.get("region_code"):
        return [f["region_code"]]
    if f.get("sub_region"):
        return region_of("select region_code from territories where sub_region=? limit 1", f["sub_region"])
    if f.get("territory_code"):
        return region_of("select region_code from territories where territory_code=?", f["territory_code"])
    if f.get("distributor_id"):
        return region_of("select region_code from dim_dist where distributor_id=?", f["distributor_id"])
    if policy.region and policy.domains["sell_in"].scope in _OWN_SCOPES:
        return [policy.region]
    return ALL_REGIONS


def run_metric(policy, session, params: Params) -> Result:
    metric = get(params.metric)
    if metric.do_not_use or metric.build is None:
        raise Refusal("This metric definition is retired and cannot be run.")
    check_access(policy, metric, params)
    sql = metric.build(params)
    query_id = "Q" + uuid.uuid4().hex[:8]
    try:
        cursor = session.execute(sql)
    except Exception as e:  # a failed query is distinct from an empty and from a stale result
        raise QueryFailed(str(e), sql, query_id) from e
    columns = [c[0] for c in cursor.description]
    rows = [dict(zip(columns, r, strict=True)) for r in cursor.fetchall()]
    return Result(
        metric,
        params,
        rows,
        columns,
        sql,
        query_id,
        policy.scope_label(),
        params.as_of or TODAY,
        regions=touched_regions(policy, params),
    )
