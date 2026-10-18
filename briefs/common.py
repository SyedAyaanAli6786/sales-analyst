"""Shared plumbing for the two printable pages (distributor brief, Monday pack)."""

from __future__ import annotations

from metrics.registry import Params, Refusal, run_metric


def refuse_unless_distributor_level(policy, what: str) -> None:
    """Pages that list or open distributors are not for aggregate-only roles or for BI maintenance access."""
    if policy.aggregate_only:
        raise Refusal(
            f"The Chief Digital Officer role sees aggregates only: {what}.",
            "permission_matrix: Chief Digital Officer, aggregates only.",
            "Region and sub-region totals are available.",
        )
    if not policy.business_questions_allowed:
        raise Refusal("BI Analyst access is for maintenance, not business questions.", "permission_matrix: BI Analyst.", "")


class MetricRecorder:
    """Runs certified metrics for one page and remembers which queries ran and which data domains they read."""

    def __init__(self, policy, session, base_filters: dict):
        self.policy, self.session, self.base_filters = policy, session, base_filters
        self.queries: list = []
        self.domains: set = set()

    def run(self, metric: str, **kwargs):
        kwargs.setdefault("filters", self.base_filters)
        result = run_metric(self.policy, self.session, Params(metric, **kwargs))
        self.queries.append({"query_id": result.query_id, "metric": metric, "sql": result.sql, "rows": len(result.rows)})
        self.domains.update(result.metric.domains)
        return result

    def rows(self, metric: str, **kwargs) -> list:
        return self.run(metric, **kwargs).rows

    def try_rows(self, metric: str, **kwargs) -> tuple:
        """(rows, None), or (None, reason) when this role may not run the metric; the page then says what is unavailable."""
        return self.attempt(lambda: self.rows(metric, **kwargs))

    @staticmethod
    def attempt(fn) -> tuple:
        try:
            return fn(), None
        except Refusal as r:
            return None, r.reason
