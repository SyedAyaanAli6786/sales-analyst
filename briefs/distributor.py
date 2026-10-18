"""Pre-visit distributor brief, built only from scoped metric calls. Each section degrades to 'unavailable' if the role lacks access."""

from __future__ import annotations

from datetime import date, timedelta

from access.policy import entity_in_scope
from agent import freshness
from agent.fmt import money, num
from briefs.common import MetricRecorder, refuse_unless_distributor_level
from briefs.i18n import REVIEW_NOTE, t
from metrics.periods import SEASONS, Period, season_window
from metrics.registry import Refusal, data_end
from metrics.thresholds import CREDIT_ISSUE_POLICY_DAYS, DEALER_SCAN_GAP_DAYS, GAP_FLAG_THRESHOLD
from warehouse.db import get_con

MAX_DEALERS_IN_MESSAGE = 5


def current_season(region: str) -> Period:
    """The season most recently started by the region's data end."""
    end = data_end(region)
    best = None
    for name in SEASONS[region]:
        for year in (end.year - 1, end.year):
            window = season_window(region, name, year)
            if window.start <= end and (best is None or window.start > best.start):
                best = window
    return best


def season_pair(region: str) -> tuple[Period, Period]:
    """(this season to date, the same number of days of last year's season), both ending by the region's data end."""
    current = current_season(region)
    to_date = min(current.end, data_end(region))
    prev_start = date(current.start.year - 1, current.start.month, current.start.day)
    previous = Period(prev_start, prev_start + timedelta(days=(to_date - current.start).days), "prior season (same days)")
    return Period(current.start, to_date, current.label), previous


def _iso(row: dict) -> dict:
    return {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in row.items()}


def _bought(rec: MetricRecorder, current: Period, previous: Period, currency: str) -> dict:
    """Packs this season vs the same days last year; amounts too when the role may see them."""
    packs, why = rec.attempt(lambda: (rec.rows("packs_sold", period=current)[0], rec.rows("packs_sold", period=previous)[0]))
    if not packs:
        return {"unavailable": why}
    now, before = packs[0]["packs"] or 0, packs[1]["packs"] or 0
    bought = {"packs_now": now, "packs_prev": before, "change": (now / before - 1) if before else None}
    amounts, _ = rec.attempt(
        lambda: (rec.rows("gross_sales_salesops", period=current), rec.rows("gross_sales_salesops", period=previous))
    )
    if amounts:
        gross_now = sum(x["gross_local"] or 0 for x in amounts[0])
        gross_before = sum(x["gross_local"] or 0 for x in amounts[1])
        bought.update(
            gross_local_now=gross_now, gross_local_prev=gross_before, currency=currency,
            gross_change=(gross_now / gross_before - 1) if gross_before else None,
        )  # fmt: skip
    return bought


def _overdue(rec: MetricRecorder) -> dict:
    rows, why = rec.try_rows("overdue_total", dims=["distributor_id"])
    if not rows:
        return {"unavailable": why or "no receivables row"}
    o = rows[0]
    return {
        "snapshot": str(o["snapshot_date"]), "total_usd": o["overdue_usd"], "outstanding_usd": o["outstanding_usd"], "disputed_usd": o["disputed_usd"],
        "buckets": {"1-30": o["b_1_30"], "31-60": o["b_31_60"], "61-90": o["b_61_90"], "90+": o["b_90_plus"]},
    }  # fmt: skip


def _credits(rec: MetricRecorder, session, distributor_id: str) -> dict:
    pending, why = rec.attempt(lambda: rec.run("pending_credits"))
    if pending is None:
        return {"unavailable": why}
    items = session.execute(
        "SELECT credit_id, scheme_name, scheme_type, amt_local, currency, accrual_date, "
        "date_diff('day', accrual_date, DATE '2026-09-30') AS age_days "
        "FROM cr WHERE distributor_id = ? AND (status = 'Accrued') ORDER BY accrual_date",
        [distributor_id],
    ).fetchall()
    row = pending.rows[0] if pending.rows else None
    return {
        "n": row["credits"] if row else 0,
        "over_30": row["over_30_count"] if row else 0,
        "oldest_days": row["oldest_days"] if row else None,
        "value_usd": row["pending_usd"] if row else 0,
        "policy_days": CREDIT_ISSUE_POLICY_DAYS,
        "items": [
            {"credit_id": cid, "scheme": scheme, "type": kind, "amount_local": amt, "currency": cur, "accrued": str(accrued), "age_days": age}
            for cid, scheme, kind, amt, cur, accrued, age in items
        ],
    }  # fmt: skip


def _dealers_stopped(rec: MetricRecorder, session, distributor_id: str, region: str) -> list:
    """Dealers with no scan for DEALER_SCAN_GAP_DAYS that did scan in the year before. Raises Refusal without scan access."""
    if not rec.policy.can("dealer_scans"):
        raise Refusal("No access to dealer scans")
    rec.domains.add("dealer_scans")
    end, gap, lookback = data_end(region), DEALER_SCAN_GAP_DAYS, 365 + DEALER_SCAN_GAP_DAYS
    before_gap = f"week_start > DATE '{end}' - INTERVAL {lookback} DAY AND week_start <= DATE '{end}' - INTERVAL {gap} DAY"
    rows = session.execute(
        f"""
        SELECT dealer_id, min(dealer_name) AS dealer_name, max(week_start) AS last_scan,
               SUM(packs_scanned) FILTER (WHERE {before_gap}) AS before_packs
        FROM sc WHERE distributor_id = ? GROUP BY dealer_id
        HAVING max(week_start) <= DATE '{end}' - INTERVAL {gap} DAY AND coalesce(SUM(packs_scanned) FILTER (WHERE {before_gap}), 0) > 0
        ORDER BY before_packs DESC""",
        [distributor_id],
    ).fetchall()
    rec.queries.append({
        "query_id": "Q-scans", "metric": "dealers_stopped_scanning", "rows": len(rows),
        "sql": f"dealer scans per dealer: no scan in the last {gap} days to region data end, but scans in the prior year (scoped view sc)",
    })  # fmt: skip
    return rows


def _gap(rec: MetricRecorder) -> dict:
    rows, why = rec.try_rows("channel_stock_gap_index")
    if not rows:
        return {"unavailable": why}
    x = rows[0]
    return {
        "index": x["gap_index"], "sellin_ratio": x["sellin_ratio"], "scans_ratio": x["scans_ratio"], "sellin_now": x["sellin_now"],
        "scans_now": x["scans_now"], "scans_prev": x["scans_prev"], "flag": bool(x["gap_index"] is not None and x["gap_index"] >= GAP_FLAG_THRESHOLD),
    }  # fmt: skip


def build(policy, session, distributor_id: str, lang: str = "en") -> dict:
    """The brief as data (sections, freshness, the queries behind it) plus a ready-to-send message in `lang`."""
    refuse_unless_distributor_level(policy, "no distributor-level briefs")
    if not entity_in_scope(policy, distributor=distributor_id):
        raise Refusal(
            "That distributor is outside your scope.",
            "scope: you can only brief distributors in your own scope.",
            f"You can see {policy.scope_label()}.",
        )
    name, territory, region, _sub, tier, currency, _kam = (
        get_con()
        .cursor()
        .execute(
            "select distributor_name, territory_code, region_code, sub_region, tier, currency, kam_user_id from dim_dist where distributor_id=?",
            [distributor_id],
        )
        .fetchone()
    )
    rec = MetricRecorder(policy, session, {"distributor_id": distributor_id})
    current, previous = season_pair(region)

    brief = {
        "distributor_id": distributor_id,
        "name": name,
        "territory": territory,
        "region": region,
        "tier": tier,
        "currency": currency,
        "lang": lang,
    }
    brief["season"] = {
        "label": current.label,
        "current": [str(current.start), str(current.end)],
        "previous": [str(previous.start), str(previous.end)],
    }
    brief["bought"] = _bought(rec, current, previous, currency)
    last_order, _ = rec.try_rows("last_order_date")
    brief["last_order"] = str(last_order[0]["last_order_date"]) if last_order else None
    stopped, _ = rec.try_rows("stopped_buying")
    brief["stopped"] = _iso(stopped[0]) if stopped else None
    brief["overdue"] = _overdue(rec)
    brief["credits"] = _credits(rec, session, distributor_id)
    dealers, why = rec.attempt(lambda: _dealers_stopped(rec, session, distributor_id, region))
    brief["dealers_stopped"] = (
        None
        if dealers is None
        else [{"dealer_id": a, "name": b, "last_scan": str(c), "packs_before": e} for a, b, c, e in dealers]
    )
    if dealers is None:
        brief["dealers_stopped_unavailable"] = why
    brief["gap"] = _gap(rec)
    brief["freshness"] = freshness.check([region], list(rec.domains))
    brief["queries"] = rec.queries
    brief["message"] = message(brief, lang)
    brief["review_note"] = REVIEW_NOTE if lang != "en" else ""
    return brief


def _change_text(ratio_minus_one: float | None) -> str:
    if ratio_minus_one is None:
        return "n/a"
    return f"{'up' if ratio_minus_one >= 0 else 'down'} {abs(ratio_minus_one) * 100:.0f}%"


def message(brief: dict, lang: str = "en") -> str:
    """Plain-text message a territory manager can paste into a messaging app, in the chosen language."""

    def L(key, **kw):
        return t(lang, key, **kw)

    lines = [L("msg_head", name=brief["name"], id=brief["distributor_id"]), ""]
    bought = brief["bought"]
    if "packs_now" in bought:
        change = f" ({bought['change'] * 100:+.0f}%)" if bought.get("change") is not None else ""
        lines.append(f"{L('bought')}: {num(bought['packs_now'])} {L('packs')} vs {num(bought['packs_prev'])}{change}")
    lines.append(f"{L('last_order')}: {brief['last_order'] or 'n/a'}")
    if brief.get("stopped"):
        lines.append(L("stopped", days=brief["stopped"]["days_since_order"]))
    overdue = brief["overdue"]
    if "total_usd" in overdue:
        overdue_text = (
            L("ov_line", total=money(overdue["total_usd"]), b90=money(overdue["buckets"]["90+"]))
            if overdue["total_usd"] > 0
            else L("no_overdue")
        )
        lines.append(f"{L('overdue', snap=overdue['snapshot'])}: {overdue_text}")
        lines.append(L("disputed_yes", val=money(overdue["disputed_usd"])) if overdue["disputed_usd"] > 0 else L("disputed_no"))
    credits = brief["credits"]
    if "n" in credits:
        credits_text = (
            L("credits_line", n=credits["n"], n30=credits["over_30"], oldest=credits["oldest_days"], val=money(credits["value_usd"]))
            if credits["n"] else L("no_credits")
        )  # fmt: skip
        lines.append(f"{L('credits')}: {credits_text}")
    dealers = brief.get("dealers_stopped")
    if dealers is not None:
        lines.append(
            f"{L('dealers')}: " + (", ".join(x["name"] for x in dealers[:MAX_DEALERS_IN_MESSAGE]) if dealers else L("none"))
        )
    gap = brief["gap"]
    if "index" in gap:
        if gap["index"] is None:
            lines.append(f"{L('gap')}: {L('gap_na')}")
        elif gap["flag"]:
            lines.append(
                f"{L('gap')}: " + L("gap_hi", si=_change_text(gap["sellin_ratio"] - 1), sc=_change_text(gap["scans_ratio"] - 1))
            )
        else:
            lines.append(f"{L('gap')}: {L('gap_ok')}")
    if brief["freshness"]["warnings"]:
        lines += ["", f"{L('stale')}: " + brief["freshness"]["warnings"][0]]
    return "\n".join(lines)
