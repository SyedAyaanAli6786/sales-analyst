"""The offline engine's entry point: parse, classify, check scope, run one handler, and turn every failure into an honest answer."""

from __future__ import annotations

import re
import time

from access.policy import entity_in_scope, load_policy, scoped_session
from agent.offline.context import Ctx
from agent.offline.handlers import HANDLERS, abstain
from agent.offline.intents import classify
from agent.offline.parsing import detect_non_english
from agent.offline.payload import error_payload, refusal
from agent.tools import CapExceeded
from metrics.registry import QueryFailed, Refusal

_ID_PATTERNS = re.compile(r"\b(?:NA|BR|IN)-[A-Z]\d{2}\b|\bEU-[A-Z]{2}\d\b|\bD\d{4}\b")
_NO_SCOPE_CHECK = ("forecast", "outside")  # these read no data, so there is no entity to protect
_BI_MESSAGE = "BI Analyst access is for maintenance, not business questions. Ask a Sales Operations or Finance colleague, or raise a ticket."


def _scope_refusal(ctx: Ctx) -> dict | None:
    """A refusal if the question names a distributor, territory, sub-region or region outside the user's scope."""
    checks = (
        ("distributor", ctx.ent.distributor, lambda v: entity_in_scope(ctx.policy, distributor=v)),
        ("territory", ctx.ent.territory, lambda v: entity_in_scope(ctx.policy, territory=v)),
        ("sub_region", ctx.ent.sub_region, lambda v: entity_in_scope(ctx.policy, sub_region=v)),
        ("region", ctx.ent.region, lambda v: entity_in_scope(ctx.policy, region=v)),
    )
    for _, value, in_scope in checks:
        if value and not in_scope(value):
            nearest = f"You can see {ctx.policy.scope_label()}. Here is your scope."
            rest = _ID_PATTERNS.sub("", ctx.q).strip() or "Show net sales this year"  # re-ask without the forbidden entity
            return refusal(
                ctx, f"That is outside your scope. {nearest}",
                f"scope: {ctx.policy.role} sees {ctx.policy.domains['sell_in'].scope.lower()} only.", nearest, followups=[rest],
            )  # fmt: skip
    return None


def _run_handler(ctx: Ctx, intent: str) -> dict:
    policy = ctx.policy
    try:
        payload = HANDLERS[intent](ctx)
    except Refusal as r:
        payload = refusal(
            ctx, r.reason, r.rule, r.nearest or f"You can see {policy.scope_label()}.",
            followups=["Show net sales this year" if policy.can("returns") else "Show packs sold this year"],
        )  # fmt: skip
        payload["intent"] = "refused_permission"
    except CapExceeded:
        payload = refusal(ctx, "That question needed more than six tool calls, so I stopped rather than guess.", status="abstain")
    except QueryFailed as q:
        payload = error_payload(
            ctx, "The query failed, so there is no number to give. This is not the same as no data. A ticket draft is ready.", [str(q)[:200]],
            route={"ticket": ctx.tools.route_to_data_team(ctx.q, "Query failed: " + str(q)[:150])},
            provenance=[{"query_id": q.qid, "metric": "?", "sql": q.sql, "rows": 0, "scope": policy.scope_label()}],
        )  # fmt: skip
    else:
        if payload.get("status") == "answer" and ctx.results and all(not r.rows for r in ctx.results):
            # empty is not failure: say so plainly
            payload["headline"] = (
                "No rows matched: the query ran, the data is current for this scope, and nothing happened in this period."
            )
    return payload


def _respond(ctx: Ctx) -> dict:
    policy = ctx.policy
    if not policy.business_questions_allowed:
        payload = refusal(
            ctx,
            _BI_MESSAGE,
            "permission_matrix: BI Analyst is service access for maintenance.",
            "Raise a ticket to the data team.",
        )
        payload["intent"] = "refused_bi"
        return payload
    intent = classify(ctx)
    language = detect_non_english(ctx.q)
    if language and (intent == "unknown" or (not ctx.ent.distributor and intent not in ("brief", "pack"))):
        return abstain.unsupported_language(ctx)
    if intent not in _NO_SCOPE_CHECK and (payload := _scope_refusal(ctx)):
        payload["intent"] = "refused_scope"
        return payload
    if intent == "unknown":
        return abstain.unknown(ctx)
    return _run_handler(ctx, intent)


def answer(user_id: str, question: str, lang: str | None = None, engine: str = "offline") -> dict:
    """Answer one question as one user. Never raises: failures come back as an answer that says what happened."""
    started = time.time()
    policy = load_policy(user_id)
    ctx = Ctx(policy, scoped_session(policy), question, lang or "en")
    try:
        payload = _respond(ctx)
    except Exception as e:  # last resort; never leak a trace to the user
        payload = error_payload(
            ctx, "Something went wrong on my side, so there is no number to give.", [type(e).__name__ + ": " + str(e)[:160]]
        )
    payload.update(question=question, user_id=user_id, engine=engine, latency_s=round(time.time() - started, 3))
    payload.setdefault("follow_ups", [])
    return payload
