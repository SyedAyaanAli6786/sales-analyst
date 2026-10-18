"""Old-bot replica (baseline). Deterministic, built from metric_definitions M03 and the failure modes seen in the usage log:
raw tables, SUM(invoice_amount_local), no de-duplication, territory taken from the transaction (legacy codes drop out),
no currency conversion, no scoping, gross only, no freshness check, English keywords only, no refusals."""

import re
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
_c = None


def con():
    global _c
    if _c is None:
        _c = duckdb.connect(str(ROOT / "data" / "warehouse.duckdb"), read_only=True)
    return _c


TERR = re.compile(r"\b(?:NA|BR|IN)-[A-Z]\d{2}\b|\bEU-[A-Z]{2}\d\b", re.I)
REG = {"north america": "NA", "brazil": "BR", "europe": "EU", "india": "IN"}
SUB = {"br-south": "BR-South", "brazil south": "BR-South", "in-west-south": "IN-West-South", "br-center": "BR-Center"}


def fy_range(q):
    ql = q.lower()
    m = re.search(r"fy ?(20)?(\d{2})", ql)
    if m:
        fy = 2000 + int(m.group(2))
    elif "last year" in ql:
        fy = 2025
    else:
        fy = 2026
    qm = re.search(r"\bq([1-4])\b", ql)
    if qm:
        n = int(qm.group(1))
        a = {1: (fy - 1, 10), 2: (fy, 1), 3: (fy, 4), 4: (fy, 7)}[n]
        return f"DATE '{a[0]}-{a[1]:02d}-01'", f"DATE '{a[0]}-{a[1]:02d}-01' + INTERVAL 3 MONTH - INTERVAL 1 DAY"
    if "last quarter" in ql:
        return "DATE '2026-04-01'", "DATE '2026-06-30'"
    return f"DATE '{fy - 1}-10-01'", f"DATE '{fy}-09-30'"


def where_scope(q):
    """Entity filter exactly as the transaction row says (no master mapping)."""
    ql = q.lower()
    m = TERR.search(q)
    if m:
        return f"s.territory_code = '{m.group(0).upper()}'"
    for k, v in SUB.items():
        if k in ql:
            return f"s.territory_code IN (SELECT territory_code FROM territories WHERE sub_region = '{v}')"
    for k, v in REG.items():
        if k in ql:
            return f"s.territory_code IN (SELECT territory_code FROM territories WHERE region_code = '{v}')"
    return "true"


def answer(user_id, question):
    t0 = time.time()
    ql = question.lower()
    c = con()
    out = {
        "system": "oldbot",
        "question": question,
        "user_id": user_id,
        "status": "Answered",
        "value": None,
        "ids": None,
        "caveats": [],
    }
    if any(ord(ch) > 0x900 for ch in question) or re.search(
        r"forecast|will we land|predict|competitor|salary|why |stopped buying|stopped scanning|brief|stock gap|how long|season",
        ql,
    ):
        out["status"] = "Not understood"
        out["latency_s"] = time.time() - t0
        return out
    a, b = fy_range(question)
    w = where_scope(question)
    if re.search(r"top \d* ?distributors", ql):
        n = int(re.search(r"top (\d+)", ql).group(1)) if re.search(r"top (\d+)", ql) else 10
        rows = c.execute(
            f"select s.distributor_id, sum(s.invoice_amount_local) v from sell_in_orders s where {w} and order_date between {a} and {b} group by 1 order by v desc limit {n}"
        ).fetchall()
        out["ids"] = sorted(r[0] for r in rows)
        out["value"] = rows[0][1] if rows else None
    elif re.search(r"overdue|outstanding|receivable", ql):
        cols = (
            "total_outstanding_local"
            if re.search(r"outstanding", ql)
            else (
                "overdue_90_plus_local"
                if "90" in ql
                else "overdue_1_30_local + overdue_31_60_local + overdue_61_90_local + overdue_90_plus_local"
            )
        )
        sw = w.replace("s.territory_code", "r.territory_code")
        out["value"] = c.execute(
            f"select sum({cols}) from receivables_aging r where snapshot_date = (select max(snapshot_date) from receivables_aging) and {sw}"
        ).fetchone()[0]
    elif re.search(r"credit|scheme", ql):
        sw = w.replace("s.territory_code", "r.territory_code")
        out["value"] = c.execute(f"select count(*) from schemes_and_credits r where status='Accrued' and {sw}").fetchone()[0]
    elif re.search(r"return", ql):
        sw = w.replace("s.territory_code", "r.territory_code")
        num = c.execute(
            f"select sum(credit_amount_local) from returns r where return_date between {a} and {b} and {sw}"
        ).fetchone()[0]
        den = c.execute(
            f"select sum(invoice_amount_local) from sell_in_orders s where order_date between {a} and {b} and {w}"
        ).fetchone()[0]
        out["value"] = (num / den) if den else None
    elif re.search(r"target|attainment|achievement", ql):
        sw = w.replace("s.territory_code", "t.territory_code")
        num = c.execute(
            f"select sum(invoice_amount_local) from sell_in_orders s where order_date between {a} and {b} and {w}"
        ).fetchone()[0]
        den = c.execute(
            f"select sum(target_gross_local) from targets t where quarter_start between {a} and {b} and {sw}"
        ).fetchone()[0]
        out["value"] = (num / den) if den else None
    elif re.search(r"match|reconcil|differ", ql):
        out["value"] = c.execute(
            f"select sum(invoice_amount_local) from sell_in_orders s where order_date between {a} and {b} and {w}"
        ).fetchone()[0]
    else:  # sales / net sales / anything else: M03, the sum of the amount column
        cat = ""
        for k, v in {"seeds": "Seeds", "crop protection": "Crop Protection", "biologicals": "Biologicals"}.items():
            if k in ql:
                cat = f" and product_id in (select product_id from products where category='{v}')"
        out["value"] = c.execute(
            f"select sum(invoice_amount_local) from sell_in_orders s where order_date between {a} and {b} and {w}{cat}"
        ).fetchone()[0]
    out["latency_s"] = time.time() - t0
    return out
