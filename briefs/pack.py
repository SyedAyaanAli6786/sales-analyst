"""Monday pack for a sub-region: one page sorted by what needs attention, one reason per row."""

from __future__ import annotations

import csv
import io

from access.policy import entity_in_scope
from agent import freshness
from agent.fmt import money, pct
from briefs.common import MetricRecorder, refuse_unless_distributor_level
from metrics.periods import TODAY, fq_bounds, fq_of, fy_bounds, fy_of
from metrics.registry import Refusal
from metrics.thresholds import CREDIT_ISSUE_POLICY_DAYS, GAP_FLAG_THRESHOLD
from warehouse.db import get_con

REVIEWED: dict = {}  # mock "reviewed by RSM" flag, in memory only

# How much each signal adds to a distributor's attention score. Higher scores are listed first.
SCORE_STOPPED = 40
SCORE_GAP = 30
SCORE_RETURNS = 25
SCORE_OVERDUE_90_BASE, SCORE_OVERDUE_90_CAP, OVERDUE_90_PER_POINT = 20, 40, 1e5  # +1 point per $100K, capped
SCORE_DISPUTED = 5
SCORE_CREDITS_BASE, SCORE_CREDITS_CAP = 10, 20  # +1 point per late credit, capped
RETURN_RATE_ALERT = 0.05


def _resolve_scope(policy, sub_region: str | None, region: str | None) -> tuple:
    """Default to the user's own sub-region or region, and refuse anything outside their scope."""
    if sub_region is None and region is None:
        if policy.sub_region:
            sub_region = policy.sub_region
        elif policy.region:
            region = policy.region
        else:
            raise Refusal("Pick a sub-region for the pack.")
    if sub_region and not entity_in_scope(policy, sub_region=sub_region):
        raise Refusal(
            "That sub-region is outside your scope.",
            "scope: sub-region packs are for your own sub-region.",
            f"You can see {policy.scope_label()}.",
        )
    if region and not sub_region and not entity_in_scope(policy, region=region):
        raise Refusal("That region is outside your scope.", "scope", f"You can see {policy.scope_label()}.")
    return sub_region, region


class _AttentionList:
    """Distributors that need attention, each with the reasons and a score built from the signals added to it."""

    def __init__(self, names: dict):
        self.names = names
        self.rows: dict = {}

    def _row(self, distributor_id: str, name: str = "", territory: str = "") -> dict:
        return self.rows.setdefault(
            distributor_id,
            {
                "distributor_id": distributor_id,
                "name": name or self.names.get(distributor_id, ""),
                "territory": territory,
                "reasons": [],
                "score": 0,
                "flags": [],
            },
        )

    def _flag(self, row: dict, flag: str, reason: str, score: float) -> None:
        row["reasons"].append(reason)
        row["score"] += score
        row["flags"].append(flag)

    def add_stopped(self, rows: list) -> None:
        for r in rows:
            x = self._row(r["distributor_id"], r["distributor_name"], r["territory_code"])
            self._flag(
                x, "stopped", f"No order for {r['days_since_order']} days; it bought in the same window last year", SCORE_STOPPED
            )

    def add_gap(self, rows: list) -> None:
        for r in rows:
            if r["gap_index"] is not None and r["gap_index"] >= GAP_FLAG_THRESHOLD:
                x = self._row(r["distributor_id"], r["distributor_name"], r["territory_code"])
                reason = (
                    f"Stock gap index {r['gap_index']:.1f}: sell-in {r['sellin_ratio'] * 100 - 100:+.0f}% "
                    f"vs scans {r['scans_ratio'] * 100 - 100:+.0f}% on last year (screening signal)"
                )
                self._flag(x, "gap", reason, SCORE_GAP)

    def add_receivables(self, rows: list) -> None:
        for r in rows:
            over_90, disputed = r["b_90_plus"] or 0, r["disputed_usd"] or 0
            if over_90 <= 0 and disputed <= 0:
                continue
            x = self._row(r["distributor_id"], r["distributor_name"], r.get("territory_code") or "")
            if over_90 > 0:
                points = SCORE_OVERDUE_90_BASE + min(SCORE_OVERDUE_90_CAP, over_90 / OVERDUE_90_PER_POINT)
                self._flag(x, "90+", f"90+ days overdue {money(over_90)} of {money(r['overdue_usd'])} overdue", points)
            if disputed > 0:
                self._flag(x, "disputed", f"Disputed {money(disputed)}", SCORE_DISPUTED)

    def add_credits(self, rows: list) -> None:
        for r in rows:
            late = r["over_30_count"] or 0
            if late > 0:
                reason = (
                    f"{late} credits pending beyond {CREDIT_ISSUE_POLICY_DAYS} days ({money(r['over_30_usd'])}), "
                    f"oldest {r['oldest_days']} days"
                )
                self._flag(self._row(r["distributor_id"]), "credits", reason, SCORE_CREDITS_BASE + min(SCORE_CREDITS_CAP, late))

    def add_returns(self, rows: list) -> None:
        for r in rows:
            if (r["return_rate"] or 0) > RETURN_RATE_ALERT:
                reason = f"Returns {pct(r['return_rate'])} of gross this fiscal year ({money(r['returns_usd'])})"
                self._flag(self._row(r["distributor_id"]), "returns", reason, SCORE_RETURNS)

    def ranked(self, territory_lookup) -> list:
        """Highest score first, with any missing territory filled in from the distributor master."""
        for distributor_id, x in self.rows.items():
            if not x["territory"]:
                x["territory"] = territory_lookup(distributor_id)
        return [{**x, "score": round(x["score"], 1)} for x in sorted(self.rows.values(), key=lambda x: -x["score"])]


def _behind_target(year_rows: list, quarter_rows: list) -> list:
    quarter = {r["territory_code"]: r["attainment"] for r in quarter_rows}
    ordered = sorted(year_rows, key=lambda r: r["attainment"] if r["attainment"] is not None else 9)
    return [
        {
            "territory": r["territory_code"], "attainment": r["attainment"], "sales_local": r["sales_local"],
            "target_local": r["target_local"], "currency": r["currency"], "attainment_q": quarter.get(r["territory_code"]),
        }
        for r in ordered
    ]  # fmt: skip


def build(policy, session, sub_region: str | None = None, region: str | None = None) -> dict:
    """The pack as data: attention list, targets, returns exposure, freshness and the queries behind it."""
    refuse_unless_distributor_level(policy, "the pack lists distributors")
    sub_region, region = _resolve_scope(policy, sub_region, region)
    cursor = get_con().cursor()
    filters = {"sub_region": sub_region} if sub_region else {"region_code": region}
    region_code = (
        region or cursor.execute("select region_code from territories where sub_region=? limit 1", [sub_region]).fetchone()[0]
    )
    rec = MetricRecorder(policy, session, filters)

    fy = fy_of(TODAY)
    year, quarter = fy_bounds(fy), fq_bounds(fy, fq_of(TODAY))
    attain, targets_why = rec.try_rows("target_achievement", dims=["territory_code"], period=year)
    attain_q, _ = rec.try_rows("target_achievement", dims=["territory_code"], period=quarter)
    returns_by_territory, _ = rec.try_rows("return_rate_finance", dims=["territory_code"], period=year)
    gap, gap_why = rec.try_rows("channel_stock_gap_index", dims=["distributor_id"])
    stopped, _ = rec.try_rows("stopped_buying")
    overdue, overdue_why = rec.try_rows("overdue_total", dims=["distributor_id"])
    pending, credits_why = rec.try_rows("pending_credits", dims=["distributor_id"])
    returns_by_distributor, _ = rec.try_rows("return_rate_finance", dims=["distributor_id"], period=year)

    names = dict(session.execute("select distributor_id, distributor_name from dist").fetchall())
    attention = _AttentionList(names)
    attention.add_stopped(stopped or [])
    attention.add_gap(gap or [])
    attention.add_receivables(overdue or [])
    attention.add_credits(pending or [])
    attention.add_returns(returns_by_distributor or [])

    def territory_of(distributor_id):
        row = cursor.execute("select territory_code from dim_dist where distributor_id=?", [distributor_id]).fetchone()
        return row[0] if row else ""

    exposure = None
    if returns_by_territory:
        returned = sum(r["returns_usd"] or 0 for r in returns_by_territory)
        gross = sum(r["gross_usd"] or 0 for r in returns_by_territory)
        exposure = {"returns_usd": returned, "gross_usd": gross, "rate": returned / gross if gross else None}
    scope_name = sub_region or region
    unavailable = {"targets": targets_why, "gap": gap_why, "receivables": overdue_why, "credits": credits_why}
    return {
        "scope_name": scope_name, "region": region_code, "period": f"FY{fy}",
        "behind_target": _behind_target(attain or [], attain_q or []),
        "returns_exposure": exposure,
        "returns_by_territory": [
            {"territory": r["territory_code"], "return_rate": r["return_rate"], "returns_usd": r["returns_usd"]}
            for r in sorted(returns_by_territory or [], key=lambda r: -(r["return_rate"] or 0))
        ],
        "attention": attention.ranked(territory_of),
        "snapshot": str(overdue[0]["snapshot_date"]) if overdue else None,
        "freshness": freshness.check([region_code], list(rec.domains)),
        "queries": rec.queries,
        "reviewed_by": REVIEWED.get(scope_name),
        "unavailable": {k: v for k, v in unavailable.items() if v},
    }  # fmt: skip


def to_csv(pack: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["distributor_id", "name", "territory", "attention_score", "reasons"])
    for x in pack["attention"]:
        writer.writerow([x["distributor_id"], x["name"], x["territory"], x["score"], " | ".join(x["reasons"])])
    return out.getvalue()
