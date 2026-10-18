"""Tool set for the single tool-calling analyst. Both engines use the same tools.

Every call is logged (in memory for the answer's provenance, and to .cache/audit.jsonl) with query id, SQL, row count
and the scope applied. A question may use at most MAX_CALLS tool calls; after that the analyst stops rather than guess.
"""

from __future__ import annotations

import json
import time

from agent import freshness
from briefs import distributor as distributor_brief
from briefs import pack as monday_pack
from metrics import registry as R
from metrics.periods import TODAY, previous
from metrics.registry import Params, QueryFailed, Refusal
from warehouse.db import ROOT

MAX_CALLS = 6
AUDIT = ROOT / ".cache" / "audit.jsonl"
AUDIT_ARGS_LIMIT = 300  # characters of arguments kept per audit line
DATA_TEAM_ADDRESS = "data-team@client.example (mock)"


class CapExceeded(Exception):
    """The question needed more than MAX_CALLS tool calls."""


class Toolbox:
    """The analyst's tools for one question, bound to one user's policy and scoped session."""

    def __init__(self, policy, session):
        self.policy, self.session = policy, session
        self.log: list = []
        self.started = time.time()

    def _record(self, tool: str, args: dict, qid=None, sql=None, rows=None, err=None) -> dict:
        entry = {
            "tool": tool, "args": args, "query_id": qid, "sql": sql, "rows": rows,
            "scope": self.policy.scope_label(), "user": self.policy.user_id, "role": self.policy.role,
            "error": err, "ms": int((time.time() - self.started) * 1000),
        }  # fmt: skip
        self.log.append(entry)
        try:
            AUDIT.parent.mkdir(exist_ok=True)
            with AUDIT.open("a") as f:
                f.write(json.dumps({**entry, "args": str(args)[:AUDIT_ARGS_LIMIT]}, default=str) + "\n")
        except OSError:
            pass  # an unwritable audit file must not stop an answer; the in-memory log still carries provenance
        return entry

    def _check_cap(self) -> None:
        if len(self.log) >= MAX_CALLS:
            raise CapExceeded("tool call cap reached")

    def get_definition(self, metric_id: str):
        self._check_cap()
        metric = R.get(metric_id)
        self._record("get_definition", {"metric": metric_id})
        return metric

    def run_metric(self, metric: str, **kwargs):
        """Run a certified metric in the user's scope. Refusals and failed queries are logged, then re-raised."""
        self._check_cap()
        args = {"metric": metric, **{k: str(v) for k, v in kwargs.items()}}
        try:
            result = R.run_metric(self.policy, self.session, Params(metric, **kwargs))
        except Refusal as r:
            self._record("run_metric", args, err="refused: " + r.reason)
            raise
        except QueryFailed as q:
            self._record("run_metric", {"metric": metric}, qid=q.qid, sql=q.sql, err="query failed: " + str(q))
            raise
        self._record("run_metric", args, qid=result.query_id, sql=result.sql, rows=len(result.rows))
        return result

    def compare_periods(self, metric: str, period, **kwargs) -> tuple:
        """(period, same period a year earlier): two metric calls."""
        return self.run_metric(metric, period=period, **kwargs), self.run_metric(metric, period=previous(period), **kwargs)

    def distributor_brief(self, distributor_id: str, lang: str = "en") -> dict:
        self._check_cap()
        brief = distributor_brief.build(self.policy, self.session, distributor_id, lang)
        self._record("distributor_brief", {"distributor_id": distributor_id, "lang": lang}, rows=len(brief["queries"]),
                     qid=",".join(q["query_id"] for q in brief["queries"]))  # fmt: skip
        return brief

    def region_pack(self, **kwargs) -> dict:
        self._check_cap()
        pack = monday_pack.build(self.policy, self.session, **kwargs)
        self._record("region_pack", kwargs, rows=len(pack["attention"]), qid=",".join(q["query_id"] for q in pack["queries"]))
        return pack

    def reconcile(self, **kwargs):
        return self.run_metric("reconciliation_bridge", **kwargs)

    def check_freshness(self, regions: list, domains: list) -> dict:
        self._check_cap()
        fresh = freshness.check(regions, domains)
        self._record("check_freshness", {"regions": regions, "domains": domains}, rows=len(fresh["items"]))
        return fresh

    def route_to_data_team(self, question: str, reason: str, tried: str | None = None) -> dict:
        """Draft (never send) a ticket for the data team. Not counted against the call cap: abstaining is always allowed."""
        self._record("route_to_data_team", {"reason": reason})
        return {
            "to": DATA_TEAM_ADDRESS,
            "subject": f"Analyst could not answer safely: {question[:70]}",
            "body": f"Question: {question}\nAsked by: {self.policy.role} ({self.policy.user_id}), scope {self.policy.scope_label()}\n"
                    f"Why the analyst did not answer: {reason}\nAlready tried: {tried or 'intent match only; no metric run'}\n"
                    f"Data as of: {TODAY} (Brazil ends 21 Sep 2026)",
            "status": "draft, not sent",
        }  # fmt: skip
