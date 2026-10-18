"""Tool set for the single tool-calling analyst. Both engines use the same tools.
Every call is logged with query id, SQL, row count and the scope applied."""

import json
import time

from agent import freshness
from briefs import distributor as dbrief
from briefs import pack as pbrief
from metrics import registry as R
from metrics.periods import previous
from metrics.registry import Params, QueryFailed, Refusal
from warehouse.db import ROOT

MAX_CALLS = 6
AUDIT = ROOT / ".cache" / "audit.jsonl"


class CapExceeded(Exception):
    pass


class Toolbox:
    def __init__(self, policy, session):
        self.policy, self.session = policy, session
        self.log = []
        self.t0 = time.time()

    def _rec(self, tool, args, result=None, qid=None, sql=None, rows=None, err=None):
        e = {
            "tool": tool,
            "args": args,
            "query_id": qid,
            "sql": sql,
            "rows": rows,
            "scope": self.policy.scope_label(),
            "user": self.policy.user_id,
            "role": self.policy.role,
            "error": err,
            "ms": int((time.time() - self.t0) * 1000),
        }
        self.log.append(e)
        try:
            AUDIT.parent.mkdir(exist_ok=True)
            with AUDIT.open("a") as f:
                f.write(json.dumps({**e, "args": str(args)[:300]}, default=str) + "\n")
        except OSError:
            pass
        return e

    def _cap(self):
        if len(self.log) >= MAX_CALLS:
            raise CapExceeded("tool call cap reached")

    # -- tools
    def get_definition(self, metric_id):
        self._cap()
        m = R.get(metric_id)
        self._rec("get_definition", {"metric": metric_id})
        return m

    def run_metric(self, metric, **kw):
        self._cap()
        params = Params(metric, **kw)
        try:
            res = R.run_metric(self.policy, self.session, params)
        except Refusal as r:
            self._rec("run_metric", {"metric": metric, **{k: str(v) for k, v in kw.items()}}, err="refused: " + r.reason)
            raise
        except QueryFailed as q:
            self._rec("run_metric", {"metric": metric}, qid=q.qid, sql=q.sql, err="query failed: " + str(q))
            raise
        self._rec(
            "run_metric",
            {"metric": metric, **{k: str(v) for k, v in kw.items()}},
            qid=res.query_id,
            sql=res.sql,
            rows=len(res.rows),
        )
        return res

    def compare_periods(self, metric, period, **kw):
        a = self.run_metric(metric, period=period, **kw)
        b = self.run_metric(metric, period=previous(period), **kw)
        return a, b

    def distributor_brief(self, distributor_id, lang="en"):
        self._cap()
        B = dbrief.build(self.policy, self.session, distributor_id, lang)
        self._rec(
            "distributor_brief",
            {"distributor_id": distributor_id, "lang": lang},
            rows=len(B["queries"]),
            qid=",".join(q["query_id"] for q in B["queries"]),
        )
        return B

    def region_pack(self, **kw):
        self._cap()
        P = pbrief.build(self.policy, self.session, **kw)
        self._rec("region_pack", kw, rows=len(P["attention"]), qid=",".join(q["query_id"] for q in P["queries"]))
        return P

    def reconcile(self, **kw):
        return self.run_metric("reconciliation_bridge", **kw)

    def check_freshness(self, regions, domains):
        self._cap()
        f = freshness.check(regions, domains)
        self._rec("check_freshness", {"regions": regions, "domains": domains}, rows=len(f["items"]))
        return f

    def route_to_data_team(self, question, reason, tried=None):
        self._rec("route_to_data_team", {"reason": reason})
        return {
            "to": "data-team@client.example (mock)",
            "subject": f"Analyst could not answer safely: {question[:70]}",
            "body": f"Question: {question}\nAsked by: {self.policy.role} ({self.policy.user_id}), scope {self.policy.scope_label()}\n"
            f"Why the analyst did not answer: {reason}\nAlready tried: {tried or 'intent match only; no metric run'}\n"
            f"Data as of: 2026-09-30 (Brazil ends 21 Sep 2026)",
            "status": "draft, not sent",
        }
