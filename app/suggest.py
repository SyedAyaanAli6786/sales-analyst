"""Six suggested questions per role."""
from warehouse.db import get_con


def suggestions(policy, session):
    r = policy.role
    c = get_con().cursor()
    did = None
    try:
        row = session.execute("select distributor_id from dist order by distributor_id limit 1").fetchone()
        did = row[0] if row else None
    except Exception:
        pass
    if r == "Territory Manager":
        if policy.territory == "IN-W01":
            did = "D1100"
        return [f"Brief me on {did}", "Which scheme credits are pending?", "Who is overdue?", "Which distributors stopped buying?", "Which dealers stopped scanning?", "What is my target achievement this year?"]
    if r == "Regional Sales Manager":
        return ["Show the Monday pack", "Which distributors show a stock gap signal?", "Target achievement by territory", "What is the return rate this year?", "Which scheme credits are pending?", "Which distributors stopped buying?"]
    if r in ("Global Sales Head", "Global Finance Controller"):
        return ["Total company sales this year", "Which distributors stopped buying in Europe?", "Why don't Sales Ops and Finance numbers match?", "What is the return rate by sub-region?", "Who is overdue?", "Forecast next quarter in EU-UK1"]
    if r == "Chief Digital Officer":
        return ["Total company sales this year", "Net sales this year", "What is the return rate by sub-region?", "Target achievement by sub-region", "Product year on year", "Who is overdue?"]
    if r == "Regional Finance Controller":
        return ["Net sales this year", "Who is overdue?", "Which scheme credits are pending?", "How long do credit notes take?", "Why don't Sales Ops and Finance numbers match?", "What is the return rate this year?"]
    if r == "Key Account Manager":
        return [f"Brief me on {did}", "Who is overdue?", "Which scheme credits are pending?", "Net sales this year", "Which distributors stopped buying?", "What is the target achievement?"]
    if r == "Field Agronomist":
        return ["Packs sold in this year", "Which dealers stopped scanning?", "Show rainfall vs normal in Nov-Dec 2025", "Which distributors show a stock gap signal?", "Who is overdue?", "Net sales this year"]
    if r == "Loyalty Program Manager":
        return ["Which dealers stopped scanning?", "Packs sold in this year", "Which distributors show a stock gap signal?", "Which scheme credits are pending?", "Who is overdue?", "Net sales this year"]
    if r == "Sales Operations Analyst":
        return ["Total sales this year", "Target achievement by sub-region", "Which distributors stopped buying?", "Why don't Sales Ops and Finance numbers match?", "What is the return rate this year?", "Who is overdue?"]
    return ["Net sales this year", "Who is overdue?"]
