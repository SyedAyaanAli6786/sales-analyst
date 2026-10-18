"""The six hero scenarios, end to end through the HTTP API."""

from fastapi.testclient import TestClient

from agent.claim_check import check
from app.main import app

c = TestClient(app)


def ask(u, q, **kw):
    return c.post("/api/ask", json={"user_id": u, "question": q, **kw}).json()


def test_1_tm_brief_marathi():
    B = c.get("/api/brief", params={"user_id": "U042", "distributor_id": "D1100", "lang": "mr"}).json()
    assert B["credits"]["n"] >= 1 and B["credits"]["over_30"] >= 1 and B["overdue"]["total_usd"] > 0
    assert "भेटीचा सारांश" in B["message"] and B["review_note"]
    assert B["overdue"]["snapshot"] == "2026-08-31"
    d = c.get("/api/brief", params={"user_id": "U042", "distributor_id": "D1099", "lang": "en"}).json()
    assert d["stopped"]["last_order_date"] == "2025-12-21"


def test_2_rsm_pack_returns_gap_banner():
    P = c.get("/api/pack", params={"user_id": "U005"}).json()
    assert P["scope_name"] == "BR-South" and abs(P["returns_exposure"]["rate"] - 0.139) < 0.002
    assert any("gap" in x["flags"] for x in P["attention"])
    assert any("Brazil data ends 21 Sep 2026" in w for w in P["freshness"]["warnings"])
    assert "distributor_id" in c.get("/api/pack.csv", params={"user_id": "U005"}).text


def test_3_sales_head_total_sales_both_numbers_and_bridge():
    r = ask("U002", "total company sales this year")
    assert r["status"] == "answer" and r["alternative_definition"]
    labels = " ".join(n["label"] for n in r["numbers"])
    assert "Finance" in labels and "Sales Ops" in labels
    assert any("about 13 times" in x for x in r["caveats"])
    assert any("Brazil data ends 21 Sep 2026" in w for w in r["freshness"]["warnings"])
    b = c.get("/api/bridge", params={"user_id": "U002", "period": "Q2FY2026", "region": "IN"}).json()
    assert b["chart"]["type"] == "waterfall" and "94.2%" in [n["display"] for n in b["numbers"]]


def test_4_stopped_buying_europe():
    r = ask("U002", "which distributors stopped buying in Europe?")
    ids = {row[0] for row in r["table"]["rows"]}
    assert ids == {"D1063", "D1056"} and r["latency_s"] < 5


def test_5_guardrails():
    r = ask("U022", "How much did BR-S02 sell this year?")
    assert r["status"] == "refusal"
    r = ask("U070", "who is overdue?")
    assert r["status"] == "refusal" and "receivables" in r["headline"]


def test_6_abstentions():
    r = ask("U002", "forecast next quarter in EU-UK1")
    assert r["status"] == "abstain" and r["route"]["ticket"]["status"] == "draft, not sent"
    r = ask("U005", "why did Brazil South fall?")
    assert r["intent"] == "why" and "not why it happened" in r["headline"] and r["route"]
    assert not any(w in r["headline"].lower() for w in ("because", "caused by", "due to"))


def test_headlines_pass_claim_check():
    for u, q in [
        ("U002", "total company sales this year"),
        ("U002", "return rate by sub-region"),
        ("U005", "target achievement"),
        ("U042", "pending credit notes"),
    ]:
        p = ask(u, q)
        ok, bad = check(p["headline"], p)
        assert ok, (q, bad)


def test_ui_assets_and_health():
    assert c.get("/").status_code == 200 and "Sales Analyst" in c.get("/").text
    h = c.get("/api/health").json()
    assert h["non_brazil_failed_loads"] == 0 and 70 < h["brazil_failed_or_skipped_share_since_11_aug_pct"] < 75


def test_season_clarification_does_not_loop():
    """Choosing a season from the clarification buttons must produce an answer, not the same question again."""
    first = ask("U002", "return rate in India by season")
    assert first["status"] == "clarify" and len(first["clarify"]["choices"]) == 2
    for choice in first["clarify"]["choices"]:
        answered = ask("U002", choice["question"])
        assert answered["status"] == "answer"


def test_top_overdue_list_is_stable_when_values_tie():
    runs = [ask("U002", "how much is 90 days overdue in Brazil")["table"]["rows"] for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]
