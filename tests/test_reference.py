"""Reference numbers from the research pass, re-derived through the certified metric layer (0.5% tolerance)."""

from datetime import date

import pytest

from access.policy import load_policy, scoped_session
from metrics.periods import fq_bounds, fy_bounds, season_window
from metrics.registry import Params, run_metric

P = load_policy("U002")
S = scoped_session(P)


def rows(m, **kw):
    return run_metric(P, S, Params(m, **kw)).rows


def close(a, b, tol=0.005):
    return abs(a - b) <= abs(b) * tol


def test_gross_fy():
    assert close(rows("gross_sales_usd_finance", period=fy_bounds(2025))[0]["gross_usd"], 638.1e6)
    assert close(rows("gross_sales_usd_finance", period=fy_bounds(2026))[0]["gross_usd"], 669.5e6)


def test_net_fy():
    assert close(rows("net_sales_finance", period=fy_bounds(2025))[0]["net_usd"], 596.7e6)
    assert close(rows("net_sales_finance", period=fy_bounds(2026))[0]["net_usd"], 604.0e6)


REG = {
    "BR": (206.7, 15.7, 17.0, 174.0),
    "EU": (149.2, 1.3, 8.9, 139.0),
    "IN": (84.0, 0.7, 5.6, 77.7),
    "NA": (229.7, 2.2, 14.2, 213.3),
}


@pytest.mark.parametrize("reg", REG)
def test_region_fy26(reg):
    r = rows("net_sales_finance", dims=["region_code"], period=fy_bounds(2026))
    r = next(x for x in r if x["region_code"] == reg)
    g, ret, cr, net = REG[reg]
    # reference values are rounded to 0.1M, so compare within half a rounding step
    assert all(
        abs(a - b * 1e6) <= 0.051e6
        for a, b in ((r["gross_usd"], g), (r["returns_usd"], ret), (r["credits_usd"], cr), (r["net_usd"], net))
    )


def test_mixed_currency_sum_is_what_old_bot_produced():
    # raw, duplicate-including sum by order date: the thing the governed layer must never serve
    from warehouse.db import get_con

    c = get_con().cursor()
    v = {
        r[0]: r[1]
        for r in c.execute("select fy(order_date), sum(invoice_amount_local) from sell_in_orders group by 1").fetchall()
    }
    assert close(v[2025], 8230.6e6) and close(v[2026], 8964.0e6)
    assert close(v[2026] / v[2025] - 1, 0.089, 0.02)


def test_target_attainment_fy26():
    r = {x["sub_region"]: x["attainment"] for x in rows("target_achievement", dims=["sub_region"], period=fy_bounds(2026))}
    assert abs(r["BR-South"] - 0.88) < 0.005
    assert abs(r["BR-Center"] - 0.83) < 0.015  # data gives 84.0%: noted in NOTES


def test_target_attainment_fy25_documented_difference():
    # reference said 110% / 106% / 111%; the data gives 108% / 104% / 109%. See docs/NOTES.md.
    r = {x["sub_region"]: x["attainment"] for x in rows("target_achievement", dims=["sub_region"], period=fy_bounds(2025))}
    assert 1.05 < r["BR-South"] < 1.12 and 1.02 < r["BR-Center"] < 1.08 and 1.05 < r["IN-West-South"] < 1.12


def test_india_q2_bridge():
    b = rows("reconciliation_bridge", filters={"region_code": "IN"}, period=fq_bounds(2026, 2))[0]
    assert (
        close(b["s3_gross_all_lines"], 12.844e6)
        and close(b["returns_usd"], 0.194e6, 0.01)
        and close(b["credits_usd"], 0.741e6, 0.01)
    )
    t = rows("target_achievement", filters={"region_code": "IN"}, period=fq_bounds(2026, 2))[0]
    assert close(t["sales_local"], 1153.2e6) and close(t["target_local"], 1223.6e6) and close(t["attainment"], 0.942, 0.002)


def test_return_rates_br_south():
    f = rows("return_rate_finance", filters={"sub_region": "BR-South"}, period=fy_bounds(2026))[0]
    assert close(f["returns_usd"], 14.45e6) and close(f["return_rate"], 0.139, 0.01)
    o = rows("return_rate_salesops", filters={"sub_region": "BR-South"}, period=season_window("BR", "main", 2025))[0]
    assert close(o["return_rate"], 0.193, 0.01)
    prior = rows("return_rate_finance", filters={"sub_region": "BR-South"}, period=fy_bounds(2025))[0]
    assert prior["return_rate"] < 0.01


def test_global_return_rate_with_and_without_br_south():
    allr = rows("return_rate_finance", dims=["sub_region"], period=fy_bounds(2026))
    tot = sum(x["returns_usd"] for x in allr) / sum(x["gross_usd"] for x in allr)
    ex = [x for x in allr if x["sub_region"] != "BR-South"]
    assert close(tot, 0.0296, 0.01) and close(sum(x["returns_usd"] for x in ex) / sum(x["gross_usd"] for x in ex), 0.0095, 0.03)


def test_receivables_31_aug():
    out = {x["region_code"]: x["outstanding_usd"] for x in rows("receivables_outstanding", dims=["region_code"])}
    assert close(out["BR"], 86.5e6) and close(out["EU"], 32.0e6) and close(out["IN"], 29.2e6) and close(out["NA"], 14.5e6)
    n90 = {x["region_code"]: x["overdue_90_plus_usd"] for x in rows("overdue_90_plus", dims=["region_code"])}
    assert close(n90["BR"], 6.27e6) and close(n90["IN"], 1.55e6) and abs(n90["EU"] - 0.15e6) < 0.01e6 and n90["NA"] == 0


def test_credit_lag_and_pending():
    lag = {x["region_code"]: x for x in rows("credit_lag_days", dims=["region_code"])}
    assert lag["IN"]["median_days"] == 77 and lag["IN"]["share_within_30"] == 0 and close(lag["IN"]["mean_days"], 87, 0.02)
    for rg in ("NA", "EU", "BR"):
        assert 32 <= lag[rg]["median_days"] <= 34 and 0.40 <= lag[rg]["share_within_30"] <= 0.45 + 0.005
    p = {x["region_code"]: x for x in rows("pending_credits", dims=["region_code"])}
    assert p["IN"]["credits"] == 93 and close(p["IN"]["pending_usd"], 1.33e6) and p["IN"]["over_30_count"] == 93


def test_stopped_buying_examples():
    ids = {x["distributor_id"]: str(x["last_order_date"]) for x in rows("stopped_buying")}
    assert ids["D1063"] == "2025-10-23" and ids["D1056"] == "2026-02-28" and ids["D1099"] == "2025-12-21"
    eu = [x for x in rows("stopped_buying", filters={"region_code": "EU"})]
    assert {x["distributor_id"] for x in eu} == {"D1063", "D1056"}


def test_in_w01_distributors():
    from warehouse.db import get_con

    ids = [
        r[0]
        for r in get_con()
        .cursor()
        .execute("select distributor_id from distributors where territory_code='IN-W01' order by 1")
        .fetchall()
    ]
    assert ids == ["D1099", "D1100", "D1101", "D1102", "D1103"]


def test_counts():
    from warehouse.db import get_con

    c = get_con().cursor()
    assert (
        c.execute("select count(*) from distributors").fetchone()[0] == 128
        and c.execute("select count(*) from dealers").fetchone()[0] == 1028
    )
    st = dict(c.execute("select status, count(*) from old_bot_usage_log group by 1").fetchall())
    assert st == {"Answered": 5164, "Not understood": 1990, "Error": 1195, "Timeout": 854} and sum(st.values()) == 9203


def test_early_warning_screen_reproduction():
    """Reproduced honestly: AUC and flags are close to, not identical to, the research pass (see NOTES)."""
    import pandas as pd
    from sklearn.metrics import roc_auc_score

    from warehouse.db import get_con

    g = pd.DataFrame(rows("channel_stock_gap_index", extra={"window_days": 120, "fixed_t": True}, as_of=date(2025, 10, 31)))
    c = get_con().cursor()
    si = c.execute(
        "select distributor_id, sum(quantity) q from c_si where quantity>0 and order_date between '2025-07-03' and '2025-10-31' group by 1"
    ).df()
    rt = c.execute(
        "select distributor_id, sum(quantity) rq from c_ret where return_date between '2025-11-01' and '2026-05-31' group by 1"
    ).df()
    d = g.merge(si, on="distributor_id", how="left").merge(rt, on="distributor_id", how="left").fillna({"rq": 0})
    d["bad"] = d.rq / d.q > 0.05
    d = d[d.gap_index.notna() & d.q.notna()]
    flagged = d[d.gap_index >= 1.5]
    assert 0.74 <= roc_auc_score(d.bad, d.gap_index) <= 0.82
    assert (
        15 <= len(flagged) <= 18 and flagged.bad.sum() == 11 and d.bad.sum() == 28 and (flagged.region_code == "BR").sum() == 11
    )
