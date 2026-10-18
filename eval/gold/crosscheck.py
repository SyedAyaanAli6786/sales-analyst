"""Second pass: key gold values re-derived with hand-written SQL on the RAW tables (no views, no pandas, no metric layer)."""

import json
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
TOLERANCE = 0.001  # relative

# USD at the monthly average rate of the transaction month (USD itself has no rate row, hence coalesce).
MONTHLY_RATE = "(select currency, date_trunc('month', rate_date) m, avg(local_per_usd) r from fx_rates group by 1,2)"
FISCAL_YEAR = "(case when month(a.{date}) >= 10 then year(a.{date}) + 1 else year(a.{date}) end)"


def _fiscal_year_total(con, source: str, amount: str, date: str, fy: int, extra_where: str = "") -> float:
    """Sum of `amount` in USD for a fiscal year, by `date`. `source` is a table or a de-duplicating subquery."""
    sql = (
        f"select sum(a.{amount} / coalesce(f.r, 1)) from {source} a "
        f"left join {MONTHLY_RATE} f on f.currency = a.currency and f.m = date_trunc('month', a.{date}) "
        f"where {extra_where}{FISCAL_YEAR.format(date=date)} = {fy}"
    )
    return con.execute(sql).fetchone()[0]


def run() -> list:
    """Mismatches between the gold file and the raw-SQL recomputation (empty when they agree)."""
    con = duckdb.connect(str(ROOT / "data" / "warehouse.duckdb"), read_only=True)
    gold = json.loads((ROOT / "eval" / "gold.json").read_text())

    def gross(fy):
        return _fiscal_year_total(con, "(select distinct * from sell_in_orders)", "invoice_amount_local", "invoice_date", fy)

    def returns(fy):
        return _fiscal_year_total(con, "(select distinct * from returns)", "credit_amount_local", "return_date", fy)

    def credits(fy):
        return _fiscal_year_total(con, "schemes_and_credits", "amount_local", "accrual_date", fy, "status <> 'Cancelled' and ")

    checks = {
        "M01": [gross(2026), gross(2026) - returns(2026) - credits(2026)],
        "M02": [gross(2025), gross(2025) - returns(2025) - credits(2025)],
    }
    bad = []
    for key, values in checks.items():
        for computed, expected in zip(values, gold[key]["value"], strict=True):
            if abs(computed - expected) > TOLERANCE * abs(expected):
                bad.append((key, computed, expected))
    pending_in_india = con.execute(
        "select count(*) from schemes_and_credits s join distributors d using (distributor_id) "
        "join territories t on t.territory_code = d.territory_code where t.region_code = 'IN' and s.status = 'Accrued'"
    ).fetchone()[0]
    if pending_in_india != gold["M18"]["value"][0]:
        bad.append(("M18", pending_in_india, gold["M18"]["value"][0]))
    return bad


if __name__ == "__main__":
    mismatches = run()
    print("crosscheck:", mismatches or "OK")
