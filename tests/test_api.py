"""API behaviour that is not a hero scenario: unknown users, suggestions per persona, and the bridge question."""

import pytest
from fastapi.testclient import TestClient

from app.api import _bridge_question
from app.main import app
from app.personas import PERSONAS

client = TestClient(app)


@pytest.mark.parametrize(
    "path",
    ["/api/me", "/api/distributors", "/api/subregions", "/api/pack", "/api/pack.csv", "/api/brief?distributor_id=D1100"],
)
def test_unknown_user_is_a_404_not_a_server_error(path):
    sep = "&" if "?" in path else "?"
    response = client.get(f"{path}{sep}user_id=U9999")
    assert response.status_code == 404 and response.json() == {"error": "unknown user"}


def test_ask_for_an_unknown_user_is_a_404():
    assert client.post("/api/ask", json={"user_id": "U9999", "question": "sales"}).status_code == 404


@pytest.mark.parametrize(("user_id", "label"), PERSONAS)
def test_every_persona_gets_six_usable_suggestions(user_id, label):
    suggestions = client.get("/api/me", params={"user_id": user_id}).json()["suggestions"]
    assert len(suggestions) == 6, label
    assert all("{" not in s and "None" not in s for s in suggestions), suggestions


def test_territory_manager_brief_suggestion_names_the_demo_distributor():
    assert client.get("/api/me", params={"user_id": "U042"}).json()["suggestions"][0] == "Brief me on D1100"


@pytest.mark.parametrize(
    ("period", "region", "sub_region", "expected"),
    [
        ("Q2FY2026", "IN", None, "Why don't the numbers match for Q2 FY2026 in India"),
        ("FY2025", "ALL", None, "Why don't the numbers match for FY2025"),
        ("Q1FY2026", "BR", "BR-South", "Why don't the numbers match for Q1 FY2026 in BR-South"),
    ],
)
def test_bridge_question(period, region, sub_region, expected):
    assert _bridge_question(period, region, sub_region) == expected


def test_pack_review_is_limited_to_the_regional_manager_of_that_sub_region():
    body = {"user_id": "U002", "sub_region": "BR-South", "reviewed": True}
    assert client.post("/api/pack/review", json=body).status_code == 403
