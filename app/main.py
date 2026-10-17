"""FastAPI server. Identity is mocked: the client sends a user_id (real deployment: SSO to users_and_roles)."""
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from access.policy import load_policy, scoped_session, UnknownUser
from agent import freshness
from agent.ask import ask
from app.suggest import suggestions
from briefs import distributor as dbrief, pack as pbrief
from briefs.i18n import LANGS, REVIEW_NOTE
from metrics.periods import fy_bounds, fq_bounds, TODAY
from metrics.registry import Refusal, Params, run_metric
from warehouse.db import get_con

app = FastAPI(title="Sales Analyst")
STATIC = Path(__file__).parent / "static"

PERSONAS = [("U042", "Territory Manager, IN-W01"), ("U022", "Territory Manager, BR-S01"), ("U014", "Territory Manager, NA-C01"),
            ("U005", "Regional Sales Manager, BR-South"), ("U009", "Regional Sales Manager, IN-West-South"), ("U002", "Global Sales Head"),
            ("U003", "Global Finance Controller"), ("U001", "Chief Digital Officer"), ("U013", "Regional Finance Controller, IN"),
            ("U083", "Key Account Manager, IN"), ("U070", "Field Agronomist, IN-W01"), ("U098", "Loyalty Program Manager, BR"), ("U090", "Sales Operations Analyst, IN")]


class AskBody(BaseModel):
    user_id: str
    question: str
    lang: str | None = None
    engine: str | None = None


def _policy(uid):
    try:
        p = load_policy(uid)
    except UnknownUser:
        return None, None
    return p, scoped_session(p)


def _refuse(r: Refusal, p=None):
    return JSONResponse({"status": "refusal", "headline": r.reason, "refusal": {"reason": r.reason, "rule": r.rule, "nearest": r.nearest or (f"You can see {p.scope_label()}." if p else "")}})


@app.get("/api/personas")
def personas():
    out = []
    for uid, label in PERSONAS:
        p = load_policy(uid)
        out.append({"user_id": uid, "label": label, "role": p.role, "scope": p.scope_label(), "language": p.language,
                    "domains": {d: a.scope for d, a in p.domains.items()}})
    return out


@app.get("/api/me")
def me(user_id: str):
    p, s = _policy(user_id)
    if not p:
        return JSONResponse({"error": "unknown user"}, status_code=404)
    return {"user_id": user_id, "role": p.role, "scope": p.scope_label(), "language": p.language, "suggestions": suggestions(p, s),
            "domains": {d: a.scope for d, a in p.domains.items()}, "can_brief": p.can("sell_in") and p.role not in ("BI Analyst",),
            "can_pack": p.role in ("Regional Sales Manager", "Global Sales Head", "Global Finance Controller", "Regional Finance Controller", "Sales Operations Analyst"),
            "languages": LANGS}


@app.post("/api/ask")
def api_ask(b: AskBody):
    try:
        return ask(b.user_id, b.question, b.lang, b.engine)
    except UnknownUser:
        return JSONResponse({"error": "unknown user"}, status_code=404)


@app.get("/api/distributors")
def distributors(user_id: str):
    p, s = _policy(user_id)
    if not p or not p.can("sell_in"):
        return []
    rows = s.execute("select distributor_id, distributor_name, territory_code, region_code from dist order by distributor_id").fetchall()
    return [{"distributor_id": a, "name": b, "territory": c, "region": d} for a, b, c, d in rows]


@app.get("/api/brief")
def brief(user_id: str, distributor_id: str, lang: str = "en"):
    p, s = _policy(user_id)
    if not p:
        return JSONResponse({"error": "unknown user"}, status_code=404)
    if not p.business_questions_allowed:
        return _refuse(Refusal("BI Analyst access is for maintenance, not business questions."), p)
    try:
        B = dbrief.build(p, s, distributor_id, lang if lang in LANGS else "en")
    except Refusal as r:
        return _refuse(r, p)
    return B


@app.get("/api/subregions")
def subregions(user_id: str):
    p, s = _policy(user_id)
    if not p:
        return []
    rows = get_con().cursor().execute("select distinct sub_region, region_code from territories order by 2,1").fetchall()
    from access.policy import entity_in_scope
    return [{"sub_region": a, "region": b} for a, b in rows if entity_in_scope(p, sub_region=a)]


@app.get("/api/pack")
def pack(user_id: str, sub_region: str | None = None):
    p, s = _policy(user_id)
    if not p:
        return JSONResponse({"error": "unknown user"}, status_code=404)
    try:
        return pbrief.build(p, s, sub_region=sub_region)
    except Refusal as r:
        return _refuse(r, p)


@app.get("/api/pack.csv")
def pack_csv(user_id: str, sub_region: str | None = None):
    p, s = _policy(user_id)
    try:
        P = pbrief.build(p, s, sub_region=sub_region)
    except Refusal as r:
        return PlainTextResponse(r.reason, status_code=403)
    return PlainTextResponse(pbrief.to_csv(P), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=monday_pack_{P['scope_name']}.csv"})


class ReviewBody(BaseModel):
    user_id: str
    sub_region: str
    reviewed: bool = True


@app.post("/api/pack/review")
def pack_review(b: ReviewBody):
    p, s = _policy(b.user_id)
    if not p or p.role != "Regional Sales Manager" or p.sub_region != b.sub_region:
        return JSONResponse({"error": "Only the regional manager of this sub-region can mark the pack reviewed."}, status_code=403)
    pbrief.REVIEWED[b.sub_region] = f"reviewed by {p.role} ({p.user_id})" if b.reviewed else None
    return {"reviewed_by": pbrief.REVIEWED[b.sub_region]}


def _period(label):
    import re
    m = re.match(r"^Q([1-4])FY(\d{4})$", label)
    if m:
        return fq_bounds(int(m.group(2)), int(m.group(1)))
    m = re.match(r"^FY(\d{4})$", label)
    return fy_bounds(int(m.group(1))) if m else fy_bounds(2026)


@app.get("/api/bridge")
def bridge(user_id: str, period: str = "Q2FY2026", region: str | None = "IN", sub_region: str | None = None):
    q = f"Why don't the numbers match for {'FY' + period[-4:] if period.startswith('FY') else 'Q' + period[1] + ' FY' + period[-4:]}"
    if sub_region:
        q += f" in {sub_region}"
    elif region and region != "ALL":
        q += f" in {({'IN': 'India', 'BR': 'Brazil', 'EU': 'Europe', 'NA': 'North America'}).get(region, region)}"
    return ask(user_id, q)


@app.get("/api/health")
def health():
    return freshness.health()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
