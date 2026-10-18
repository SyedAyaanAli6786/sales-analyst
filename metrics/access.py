"""Permission checks applied before any metric runs. Row and column scoping happens separately, in the data layer."""

from __future__ import annotations

from metrics.types import Metric, Params, Refusal

DOMAIN_LABELS = {
    "sell_in": "sell-in",
    "returns": "returns",
    "targets": "targets",
    "dealer_scans": "dealer scans",
    "receivables": "receivables",
    "schemes_credits": "scheme credits",
    "weather": "weather",
}


def nearest_allowed(policy) -> str:
    return f"You can see {policy.scope_label()}." if policy.scope_label() != "No sell-in access" else ""


def check_access(policy, metric: Metric, params: Params) -> None:
    """Raise Refusal, naming the rule and the nearest allowed answer, if this role may not run this metric."""
    if not policy.business_questions_allowed:
        raise Refusal(
            "BI Analyst access is for maintenance, not business questions.",
            "permission_matrix: BI Analyst is service access for maintenance.",
            "Ask a Sales Operations or Finance colleague, or raise a ticket to the data team.",
        )
    for domain in metric.domains:
        if policy.can(domain):
            continue
        if len(metric.domains) > 1:
            reason = (
                f"{metric.name} needs {', '.join(metric.domains[:-1])} and {metric.domains[-1]}. "
                f"{policy.role} has no access to {DOMAIN_LABELS[domain]}."
            )
        else:
            reason = f"{policy.role} has no access to {DOMAIN_LABELS[domain]}."
        raise Refusal(reason, f"permission_matrix: {policy.role} / {domain} = None.", nearest_allowed(policy))
    if metric.needs_amounts:
        for domain in metric.domains:
            if policy.domains[domain].quantities_only:
                raise Refusal(
                    f"{policy.role} sees sell-in quantities only, not amounts or prices, so {metric.name} is not available.",
                    f"permission_matrix: {policy.role} / {domain}: quantities only.",
                    "Packs sold in your scope is available.",
                )
    if policy.aggregate_only and (metric.distributor_grain or "distributor_id" in params.dims):
        raise Refusal(
            "The Chief Digital Officer role sees aggregates only: no distributor-level data.",
            "permission_matrix: Chief Digital Officer, aggregates only.",
            "Region and sub-region totals are available.",
        )
    for dim in params.dims:
        if metric.dims_allowed and dim not in metric.dims_allowed:
            raise Refusal(f"{metric.name} cannot be split by {dim}.")
