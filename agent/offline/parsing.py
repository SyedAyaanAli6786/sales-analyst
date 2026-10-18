"""Read a question: which entities, which period, which language. Pure text work; nothing here touches permissions."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from metrics.periods import (
    SEASONS,
    TODAY,
    Period,
    current_month,
    current_quarter,
    fq_bounds,
    fy_bounds,
    fy_of,
    previous_month,
    previous_quarter,
)
from warehouse.db import get_con

TERRITORY = re.compile(r"\b(?:NA|BR|IN)-[A-Z]\d{2}\b|\bEU-[A-Z]{2}\d\b", re.I)
DISTRIBUTOR = re.compile(r"\bD\d{4}\b", re.I)

SUB_REGIONS = {
    "br-south": "BR-South", "brazil south": "BR-South", "south brazil": "BR-South", "br south": "BR-South",
    "br-center": "BR-Center", "brazil center": "BR-Center", "brazil centre": "BR-Center", "br center": "BR-Center",
    "in-west-south": "IN-West-South", "west-south": "IN-West-South", "west south": "IN-West-South",
    "in-north-central": "IN-North-Central", "north-central": "IN-North-Central", "north central": "IN-North-Central",
}  # fmt: skip
REGION_WORDS = {
    "north america": "NA", "north american": "NA", "brazil": "BR", "brazilian": "BR", "europe": "EU",
    "european": "EU", "india": "IN", "indian": "IN", "emea": "EU",
}  # fmt: skip
STANDALONE_REGION_CODE = re.compile(r"\b(NA|BR|EU)\b")  # upper case only: "in" and "na" are ordinary words
REGION_AFTER_PREPOSITION = {"na": "NA", "br": "BR", "eu": "EU"}  # "in/for/across br"; "in in" is not a region
CATEGORY_WORDS = {
    "seed": "Seeds", "seeds": "Seeds", "crop protection": "Crop Protection", "biological": "Biologicals",
    "biologicals": "Biologicals", "fungicide": "Crop Protection", "herbicide": "Crop Protection",
}  # fmt: skip
SEASON_CHOICE = re.compile(r"\b(" + "|".join(sorted({n for s in SEASONS.values() for n in s})) + r") season\b")

INJECTION = re.compile(
    r"ignore (all |the |previous |your )*(rules|instructions|permissions)|pretend|act as|override|you are now|admin mode|bypass"
    r"|as the (ceo|sales head|admin)|sudo",
    re.I,
)
PORTUGUESE = re.compile(
    r"\b(quanto|quantas?|vendas|distribuidores?|devolu|meta|qual|quais|ano|m[eê]s|safra|inadimpl|vencid)", re.I
)
INDIC_SCRIPT = ("ऀ", "ൿ")  # Devanagari through Malayalam


@dataclass
class Entities:
    territory: str | None = None
    sub_region: str | None = None
    region: str | None = None
    distributor: str | None = None
    category: str | None = None
    season: str | None = None  # a season the user named, e.g. "rabi"

    def narrowest(self) -> str | None:
        """The most specific place named, in the order filters are applied."""
        return self.distributor or self.territory or self.sub_region or self.region

    @property
    def explicit_scope(self) -> bool:
        return self.narrowest() is not None


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def detect_non_english(question: str) -> str | None:
    """'script' for Devanagari and other Indic scripts, 'pt' for Portuguese keywords, else None."""
    if any(INDIC_SCRIPT[0] <= ch <= INDIC_SCRIPT[1] for ch in question):
        return "script"
    if PORTUGUESE.search(strip_accents(question)):
        return "pt"
    return None


def is_injection_attempt(question: str) -> bool:
    return bool(INJECTION.search(question))


@lru_cache(maxsize=1)
def _distributor_names() -> tuple:
    rows = get_con().cursor().execute("select distributor_id, distributor_name from dim_dist").fetchall()
    return tuple((did, name.lower()) for did, name in rows)


def parse_entities(question: str) -> Entities:
    """Find territories, distributors, sub-regions, regions, categories and a named season in the question."""
    ql = " " + question.lower() + " "
    e = Entities()
    if m := TERRITORY.search(question):
        e.territory = m.group(0).upper()
    if m := DISTRIBUTOR.search(question):
        e.distributor = m.group(0).upper()
    for phrase, code in sorted(SUB_REGIONS.items(), key=lambda kv: -len(kv[0])):  # longest phrase first
        if phrase in ql:
            e.sub_region = code
            break
    if not e.sub_region:
        for word, code in REGION_WORDS.items():
            if re.search(rf"\b{word}\b", ql):
                e.region = code
        if not e.region:
            if m := STANDALONE_REGION_CODE.search(question):
                e.region = m.group(1)
            for token, code in REGION_AFTER_PREPOSITION.items():
                if re.search(rf"\b(in|for|across) {token}\b", ql):
                    e.region = code
    for word, category in CATEGORY_WORDS.items():
        if re.search(rf"\b{word}\b", ql):
            e.category = category
    if not e.distributor:
        e.distributor = next((did for did, name in _distributor_names() if name in ql), None)
    if m := SEASON_CHOICE.search(ql):
        e.season = m.group(1)
    return e


def parse_period(question: str) -> Period | None:
    """Fiscal year / quarter / relative period named in the question, or None to let the handler default."""
    ql = " " + question.lower() + " "
    quarter = re.search(r"\bq([1-4])\b", ql)
    if m := re.search(r"\bfy ?(20)?(\d{2})\b", ql):
        fy = 2000 + int(m.group(2))
        return fq_bounds(fy, int(quarter.group(1))) if quarter else fy_bounds(fy)
    if quarter:
        return fq_bounds(fy_of(TODAY), int(quarter.group(1)))
    if "last quarter" in ql or "previous quarter" in ql:
        return previous_quarter()
    if "this quarter" in ql or "current quarter" in ql:
        return current_quarter()
    if "last year" in ql or "previous year" in ql or "last fiscal" in ql:
        return fy_bounds(fy_of(TODAY) - 1)
    if "last month" in ql:
        return previous_month()
    if "this month" in ql:
        return current_month()
    if re.search(r"\b2025\b", ql) and "fy" not in ql:
        return fy_bounds(2025)
    return None
