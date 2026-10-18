"""Six suggested questions per role, shown under the Ask box."""

BRIEF = "Brief me on {distributor}"
_BY_ROLE = {
    "Territory Manager": [BRIEF, "Which scheme credits are pending?", "Who is overdue?", "Which distributors stopped buying?",
                          "Which dealers stopped scanning?", "What is my target achievement this year?"],
    "Regional Sales Manager": ["Show the Monday pack", "Which distributors show a stock gap signal?", "Target achievement by territory",
                               "What is the return rate this year?", "Which scheme credits are pending?", "Which distributors stopped buying?"],
    "Global Sales Head": ["Total company sales this year", "Which distributors stopped buying in Europe?", "Why don't Sales Ops and Finance numbers match?",
                          "What is the return rate by sub-region?", "Who is overdue?", "Forecast next quarter in EU-UK1"],
    "Chief Digital Officer": ["Total company sales this year", "Net sales this year", "What is the return rate by sub-region?",
                              "Target achievement by sub-region", "Product year on year", "Who is overdue?"],
    "Regional Finance Controller": ["Net sales this year", "Who is overdue?", "Which scheme credits are pending?", "How long do credit notes take?",
                                    "Why don't Sales Ops and Finance numbers match?", "What is the return rate this year?"],
    "Key Account Manager": [BRIEF, "Who is overdue?", "Which scheme credits are pending?", "Net sales this year",
                            "Which distributors stopped buying?", "What is the target achievement?"],
    "Field Agronomist": ["Packs sold in this year", "Which dealers stopped scanning?", "Show rainfall vs normal in Nov-Dec 2025",
                         "Which distributors show a stock gap signal?", "Who is overdue?", "Net sales this year"],
    "Loyalty Program Manager": ["Which dealers stopped scanning?", "Packs sold in this year", "Which distributors show a stock gap signal?",
                                "Which scheme credits are pending?", "Who is overdue?", "Net sales this year"],
    "Sales Operations Analyst": ["Total sales this year", "Target achievement by sub-region", "Which distributors stopped buying?",
                                 "Why don't Sales Ops and Finance numbers match?", "What is the return rate this year?", "Who is overdue?"],
}  # fmt: skip
_BY_ROLE["Global Finance Controller"] = _BY_ROLE["Global Sales Head"]
_FALLBACK = ["Net sales this year", "Who is overdue?"]
_DEMO_TERRITORY, _DEMO_DISTRIBUTOR = "IN-W01", "D1100"  # the hero scenario's territory has a fixed example


def _first_distributor(session) -> str | None:
    row = session.execute("select distributor_id from dist order by distributor_id limit 1").fetchone()
    return row[0] if row else None


def suggestions(policy, session) -> list:
    questions = _BY_ROLE.get(policy.role, _FALLBACK)
    distributor = _DEMO_DISTRIBUTOR if policy.territory == _DEMO_TERRITORY else _first_distributor(session)
    return [q.format(distributor=distributor) for q in questions]
