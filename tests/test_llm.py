"""The LLM engine's tool loop, run against a stub client (never the live API): scope, refusals, and the numeric claim check."""

from types import SimpleNamespace

from agent import llm


def _text(s):
    return SimpleNamespace(type="text", text=s)


def _tool(id_, name, **input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


class StubClient:
    """Replays scripted model turns and records what the engine sent back."""

    def __init__(self, turns):
        self.turns, self.sent = list(turns), []
        self.messages = self

    def create(self, **kwargs):
        self.sent.append(kwargs["messages"][:])
        return SimpleNamespace(content=self.turns.pop(0), usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def test_tool_loop_uses_certified_numbers_and_keeps_supported_wording():
    client = StubClient([
        [_tool("t1", "run_metric", metric="gross_sales_usd_finance", fiscal_year=2026)],
        [_text("Finance gross for FY2026 is on screen.")],
    ])  # fmt: skip
    p = llm.answer("U002", "total company sales this year", client=client)
    assert p["engine"] == "llm" and p["tokens"] == {"in": 20, "out": 10}
    assert p["provenance"] and p["provenance"][0]["metric"] == "gross_sales_usd_finance"
    assert p["headline"] == "Finance gross for FY2026 is on screen."


def test_model_wording_with_an_invented_number_is_replaced_by_the_templated_sentence():
    client = StubClient([
        [_tool("t1", "run_metric", metric="gross_sales_usd_finance", fiscal_year=2026)],
        [_text("Sales were 987,654,321 dollars.")],
    ])  # fmt: skip
    p = llm.answer("U002", "total company sales this year", client=client)
    assert "987654321" not in p["headline"]
    assert any("not in the data" in c for c in p["caveats"])


def test_a_refused_tool_call_is_reported_to_the_model_as_an_error_and_scope_holds():
    client = StubClient([
        [_tool("t1", "run_metric", metric="overdue_total")],  # a Sales Operations Analyst has no receivables access
        [_text("I can't show that.")],
    ])  # fmt: skip
    p = llm.answer("U090", "who is overdue", client=client)
    tool_results = client.sent[-1][-1]["content"]
    assert tool_results[0]["is_error"] and tool_results[0]["content"].startswith("REFUSED")
    assert p["provenance"] == []
