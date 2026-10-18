"""Map a question to an intent. A short ordered list of rules: the first rule that matches wins, so order matters.

More specific intents come before general ones ("overdue more than 90 days" before "overdue"; "net sales" before "sales").
To support a new phrasing, add a pattern to the right rule; to add an intent, add a rule and a handler.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from agent.offline.context import Ctx


@dataclass(frozen=True)
class Rule:
    intent: str
    patterns: tuple  # regexes, searched in the lower-cased question
    unless: tuple = field(default=())  # if any of these also match, the rule does not apply
    when: Callable[[Ctx], bool] | None = None  # extra condition on the parsed question


def _rule(intent: str, *patterns: str, unless: tuple = (), when: Callable[[Ctx], bool] | None = None) -> Rule:
    return Rule(intent, patterns, unless, when)


RULES = [
    _rule("forecast", r"\bforecast", r"\bpredict", r"\bprojection", r"will we (land|hit|reach|finish)", r"where will we",
          r"next (quarter|year|season|month)\b.*\b(sales|target|number)"),
    _rule("outside", r"salary|headcount|\bhr\b|hiring|competitor|stock price|market share|employee|weather forecast"),
    _rule("brief", r"\bbrief\b.*\bd\d{4}\b", r"\bbrief me\b", r"pre-?visit", r"visit brief"),
    _rule("brief", r"\bbrief\b", when=lambda ctx: bool(ctx.ent.distributor)),
    _rule("pack", r"monday pack", r"weekly pack", r"\bpack for\b", r"region pack"),
    _rule("reconcile", r"(don'?t|do not|doesn'?t|not).{0,25}(match|reconcile|agree)", r"numbers? match", r"reconcil", r"bridge",
          r"why .*(differ|different)", r"difference between", r"two numbers", r"mismatch"),
    _rule("why", r"\bwhy\b.*(fall|fell|drop|decline|down|lower|miss|bad|weak|increase|rise|spike|high)", r"what caused",
          r"root cause", r"reason for"),
    _rule("define", r"what is (the )?(definition|meaning)", r"how (is|do you) (calculate|compute|define)", r"define\b", r"definition of"),
    _rule("stopped", r"stopped buying", r"stop buying", r"not (ordered|buying)", r"stopped (ordering|purchasing)", r"stop ordering",
          r"hasn'?t (ordered|bought)", r"lapsed", r"churn", r"inactive distributor", r"no orders"),
    _rule("gap", r"stock gap", r"channel stock", r"inventory build", r"stock (will|that will) come back", r"come back as returns",
          r"sell-?through", r"loading"),
    _rule("scans", r"not scanning", r"stopped scanning", r"scan(s|ning)? (activity|data)", r"dealers? .*scan"),
    _rule("credits", r"credit note", r"pending credit", r"scheme", r"rebate", r"credits?\b.*pending", r"pending .*credit", r"credit lag",
          r"\bcredits?\b"),
    _rule("disputed", r"disputed"),
    _rule("ninety", r"90\+|90 days|ninety"),
    _rule("outstanding", r"outstanding", r"receivable", unless=(r"overdue",)),
    _rule("overdue", r"overdue", r"receivable", r"outstanding", r"owe\b", r"owes", r"past due", r"collections?"),
    _rule("returns", r"return rate", r"returns?\b", r"returned"),
    _rule("target", r"target", r"attainment", r"achievement", r"behind plan", r"vs plan", r"quota"),
    _rule("net", r"net sales", r"net revenue", r"\bnet\b"),
    _rule("top", r"top \d*\s*distributors?", r"(best|biggest|largest) \d*\s*distributors?", r"top (customers|buyers)"),
    _rule("packs", r"\bpacks?\b", r"\bvolumes?\b", r"\bunits?\b", r"\bquantit"),
    _rule("weather", r"rainfall", r"\brain\b", r"weather"),
    _rule("product", r"\bproduct", r"categor", r"year on year", r"\byoy\b", r"vs last year"),
    _rule("sales", r"sales", r"sell-?in", r"revenue", r"\bsold\b", r"invoice", r"gross", r"turnover", r"how much did we"),
]  # fmt: skip
_COMPILED = [(r, [re.compile(p) for p in r.patterns], [re.compile(p) for p in r.unless]) for r in RULES]


def classify(ctx: Ctx) -> str:
    """The intent of the question, or 'unknown' when no rule matches."""
    for rule, patterns, unless in _COMPILED:
        if not any(p.search(ctx.ql) for p in patterns):
            continue
        if any(p.search(ctx.ql) for p in unless):
            continue
        if rule.when and not rule.when(ctx):
            continue
        return rule.intent
    return "unknown"
