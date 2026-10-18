"""Per-question state shared by the engine and the handlers."""

from __future__ import annotations

from agent.offline.parsing import Entities, is_injection_attempt, parse_entities, parse_period
from agent.tools import Toolbox
from metrics.periods import Period, fy_bounds


class Ctx:
    def __init__(self, policy, session, question: str, lang: str = "en"):
        self.policy, self.session, self.q, self.lang = policy, session, question, lang
        self.ql = " " + question.lower() + " "
        self.tools = Toolbox(policy, session)
        self.ent: Entities = parse_entities(question)
        self.period: Period | None = parse_period(question)  # None when the question names no period
        self.period_label: str | None = None
        self.injection = is_injection_attempt(question)
        self.results: list = []  # metric Results behind the answer: provenance, freshness and caveats come from these
        self.extra_caveats: list = []

    def use_period(self, default: Period | None = None) -> Period:
        """The period to answer for (asked, else `default`, else FY2026); also recorded for the payload."""
        period = self.period or default or fy_bounds(2026)
        self.period_label = period.label
        return period
