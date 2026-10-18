"""Numeric claim check: every number in a narrative must appear in the structured payload."""

import re

NUMBER = re.compile(r"\d[\d,]*\.?\d*")


def numbers_in(text: str | None) -> set:
    """Numbers written in the text, without thousands separators or a trailing full stop."""
    found = (m.rstrip(".").replace(",", "") for m in NUMBER.findall(text or ""))
    return {m for m in found if m}


def _spellings(value: float) -> list:
    """The ways a raw value may legitimately be written: plain, one or two decimals, as a percentage, with separators."""
    return [f"{value:.0f}", f"{value:.1f}", f"{value:.2f}", f"{value * 100:.0f}", f"{value * 100:.1f}", f"{abs(value):,.0f}"]


def payload_numbers(payload: dict) -> set:
    """Every number the payload supports: headline, numbers, table cells, alternative definition, caveats, freshness, as-of."""
    texts = [payload.get("headline", "")]
    for n in payload.get("numbers", []):
        texts += [str(n.get("display", "")), str(n.get("label", ""))]
        value = n.get("value")
        if isinstance(value, (int, float)):
            texts += _spellings(value)
    if table := payload.get("table"):
        texts += [str(cell) for row in table["rows"] for cell in row]
    if alternative := payload.get("alternative_definition"):
        texts.append(alternative.get("headline", ""))
        texts += [str(n.get("display", "")) for n in alternative.get("numbers", [])]
    texts += [str(c) for c in payload.get("caveats", []) + [payload.get("scope_note", "")]]
    texts += payload.get("freshness", {}).get("warnings", [])
    texts.append(str(payload.get("as_of", "")))
    return set().union(*(numbers_in(t) for t in texts))


def check(text: str, payload: dict) -> tuple:
    """(ok, unsupported numbers)."""
    allowed = payload_numbers(payload)
    unsupported = sorted(n for n in numbers_in(text) if n not in allowed)
    return (not unsupported), unsupported


def guard(text: str, payload: dict) -> tuple:
    """Use an LLM-rephrased sentence only if its numbers are all supported; otherwise the templated headline.

    Returns (sentence to show, whether the model's sentence was kept, unsupported numbers).
    """
    ok, unsupported = check(text, payload)
    return (text, True, []) if ok else (payload["headline"], False, unsupported)
