"""HTTP API. Every route resolves the user to a policy first; the data layer then enforces scope."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel

from access.policy import UnknownUser, entity_in_scope, load_policy, scoped_session
from agent import freshness
from agent.ask import ask
from app.personas import PACK_ROLES, PERSONAS, REGION_NAMES
from app.suggest import suggestions
from briefs import distributor as distributor_brief
from briefs import pack as monday_pack
from briefs.i18n import LANGS
from metrics.registry import Refusal
from warehouse.db import get_con

router = APIRouter(prefix="/api")


class AskBody(BaseModel):
    user_id: str
    question: str
    lang: str | None = None
    engine: str | None = None


class ReviewBody(BaseModel):
    user_id: str
    sub_region: str
    reviewed: bool = True


def _user(user_id: str) -> tuple:
    """(policy, scoped session) for a user; raises UnknownUser, which the app turns into a 404."""
    policy = load_policy(user_id)
    return policy, scoped_session(policy)


def _refusal_response(r: Refusal, policy) -> JSONResponse:
    nearest = r.nearest or f"You can see {policy.scope_label()}."
    return JSONResponse(
        {"status": "refusal", "headline": r.reason, "refusal": {"reason": r.reason, "rule": r.rule, "nearest": nearest}}
    )


def _domain_scopes(policy) -> dict:
    return {domain: access.scope for domain, access in policy.domains.items()}


@router.get("/personas")
def personas():
    out = []
    for user_id, label in PERSONAS:
        policy = load_policy(user_id)
        out.append({"user_id": user_id, "label": label, "role": policy.role, "scope": policy.scope_label(),
                    "language": policy.language, "domains": _domain_scopes(policy)})  # fmt: skip
    return out


@router.get("/me")
def me(user_id: str):
    policy, session = _user(user_id)
    return {
        "user_id": user_id, "role": policy.role, "scope": policy.scope_label(), "language": policy.language,
        "suggestions": suggestions(policy, session), "domains": _domain_scopes(policy),
        "can_brief": policy.can("sell_in") and policy.business_questions_allowed,
        "can_pack": policy.role in PACK_ROLES, "languages": LANGS,
    }  # fmt: skip


@router.post("/ask")
def api_ask(body: AskBody):
    return ask(body.user_id, body.question, body.lang, body.engine)


@router.get("/distributors")
def distributors(user_id: str):
    policy, session = _user(user_id)
    if not policy.can("sell_in"):
        return []
    rows = session.execute(
        "select distributor_id, distributor_name, territory_code, region_code from dist order by distributor_id"
    ).fetchall()
    return [{"distributor_id": a, "name": b, "territory": c, "region": d} for a, b, c, d in rows]


@router.get("/brief")
def brief(user_id: str, distributor_id: str, lang: str = "en"):
    policy, session = _user(user_id)
    try:
        return distributor_brief.build(policy, session, distributor_id, lang if lang in LANGS else "en")
    except Refusal as r:
        return _refusal_response(r, policy)


@router.get("/subregions")
def subregions(user_id: str):
    policy, _ = _user(user_id)
    rows = get_con().cursor().execute("select distinct sub_region, region_code from territories order by 2,1").fetchall()
    return [{"sub_region": sub, "region": region} for sub, region in rows if entity_in_scope(policy, sub_region=sub)]


@router.get("/pack")
def pack(user_id: str, sub_region: str | None = None):
    policy, session = _user(user_id)
    try:
        return monday_pack.build(policy, session, sub_region=sub_region)
    except Refusal as r:
        return _refusal_response(r, policy)


@router.get("/pack.csv")
def pack_csv(user_id: str, sub_region: str | None = None):
    policy, session = _user(user_id)
    try:
        built = monday_pack.build(policy, session, sub_region=sub_region)
    except Refusal as r:
        return PlainTextResponse(r.reason, status_code=403)
    filename = f"monday_pack_{built['scope_name']}.csv"
    return PlainTextResponse(
        monday_pack.to_csv(built), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.post("/pack/review")
def pack_review(body: ReviewBody):
    policy, _ = _user(body.user_id)
    if policy.role != "Regional Sales Manager" or policy.sub_region != body.sub_region:
        return JSONResponse(
            {"error": "Only the regional manager of this sub-region can mark the pack reviewed."}, status_code=403
        )
    monday_pack.REVIEWED[body.sub_region] = f"reviewed by {policy.role} ({policy.user_id})" if body.reviewed else None
    return {"reviewed_by": monday_pack.REVIEWED[body.sub_region]}


def _bridge_question(period: str, region: str | None, sub_region: str | None) -> str:
    """The reconciliation question for a period label such as 'Q2FY2026' or 'FY2025', asked through the normal analyst path."""
    when = f"FY{period[-4:]}" if period.startswith("FY") else f"Q{period[1]} FY{period[-4:]}"
    question = f"Why don't the numbers match for {when}"
    if sub_region:
        return f"{question} in {sub_region}"
    if region and region != "ALL":
        return f"{question} in {REGION_NAMES.get(region, region)}"
    return question


@router.get("/bridge")
def bridge(user_id: str, period: str = "Q2FY2026", region: str | None = "IN", sub_region: str | None = None):
    return ask(user_id, _bridge_question(period, region, sub_region))


@router.get("/health")
def health():
    return freshness.health()


def unknown_user_handler(_request, _exc: UnknownUser) -> JSONResponse:
    return JSONResponse({"error": "unknown user"}, status_code=404)
