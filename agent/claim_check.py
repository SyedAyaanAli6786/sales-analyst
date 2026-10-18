"""Numeric claim check: every number in a narrative must appear in the structured payload."""

import re

NUM = re.compile(r"\d[\d,]*\.?\d*")


def numbers_in(text):
    out = set()
    for m in NUM.findall(text or ""):
        m = m.rstrip(".").replace(",", "")
        if m:
            out.add(m)
    return out


def payload_numbers(payload):
    texts = [payload.get("headline", "")]
    for n in payload.get("numbers", []):
        texts += [str(n.get("display", "")), str(n.get("label", ""))]
        v = n.get("value")
        if isinstance(v, (int, float)):
            texts += [f"{v:.0f}", f"{v:.1f}", f"{v:.2f}", f"{v * 100:.0f}", f"{v * 100:.1f}", f"{abs(v):,.0f}"]
    for k in ("table",):
        t = payload.get(k)
        if t:
            for r in t["rows"]:
                texts += [str(x) for x in r]
    alt = payload.get("alternative_definition")
    if alt:
        texts.append(alt.get("headline", ""))
        texts += [str(n.get("display", "")) for n in alt.get("numbers", [])]
    for c in payload.get("caveats", []) + [payload.get("scope_note", "")]:
        texts.append(str(c))
    for w in payload.get("freshness", {}).get("warnings", []):
        texts.append(w)
    texts.append(str(payload.get("as_of", "")))
    s = set()
    for t in texts:
        s |= numbers_in(t)
    return s


def check(text, payload):
    """Returns (ok, unsupported_numbers)."""
    allowed = payload_numbers(payload)
    bad = sorted(n for n in numbers_in(text) if n not in allowed)
    return (not bad), bad


def guard(text, payload):
    """Use an LLM-rephrased sentence only if its numbers are all supported; otherwise the templated headline."""
    ok, bad = check(text, payload)
    return (text, True, []) if ok else (payload["headline"], False, bad)
