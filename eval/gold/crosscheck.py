"""Second pass: key gold values re-derived with hand-written SQL on the RAW tables (no views, no pandas, no metric layer)."""
import json
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[2]


def run():
    c = duckdb.connect(str(ROOT / "data" / "warehouse.duckdb"), read_only=True)
    g = json.loads((ROOT / "eval" / "gold.json").read_text())
    fxm = "(select currency, date_trunc('month', rate_date) m, avg(local_per_usd) r from fx_rates group by 1,2)"
    q = lambda s: c.execute(s).fetchone()[0]
    gross = lambda fy: q(f"""select sum(a.invoice_amount_local / coalesce(f.r, 1)) from (select distinct * from sell_in_orders) a left join {fxm} f on f.currency=a.currency and f.m=date_trunc('month', a.invoice_date)
        where (case when month(a.invoice_date)>=10 then year(a.invoice_date)+1 else year(a.invoice_date) end)={fy}""")
    ret = lambda fy: q(f"""select sum(a.credit_amount_local / coalesce(f.r, 1)) from (select distinct * from returns) a left join {fxm} f on f.currency=a.currency and f.m=date_trunc('month', a.return_date)
        where (case when month(a.return_date)>=10 then year(a.return_date)+1 else year(a.return_date) end)={fy}""")
    cre = lambda fy: q(f"""select sum(a.amount_local / coalesce(f.r, 1)) from schemes_and_credits a left join {fxm} f on f.currency=a.currency and f.m=date_trunc('month', a.accrual_date)
        where status<>'Cancelled' and (case when month(a.accrual_date)>=10 then year(a.accrual_date)+1 else year(a.accrual_date) end)={fy}""")
    checks = {"M01": [gross(2026), gross(2026) - ret(2026) - cre(2026)], "M02": [gross(2025), gross(2025) - ret(2025) - cre(2025)]}
    bad = []
    for k, vals in checks.items():
        for a, b in zip(vals, g[k]["value"]):
            if abs(a - b) > 0.001 * abs(b):
                bad.append((k, a, b))
    p = q("select count(*) from schemes_and_credits s join distributors d using (distributor_id) join territories t on t.territory_code = d.territory_code where t.region_code='IN' and s.status='Accrued'")
    if p != g["M18"]["value"][0]:
        bad.append(("M18", p, g["M18"]["value"][0]))
    return bad


if __name__ == "__main__":
    b = run()
    print("crosscheck:", "OK" if not b else b)
