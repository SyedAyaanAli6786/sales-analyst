"""make eval: runs the 50 gold questions through the old-bot replica, the offline governed analyst and (if a key exists) the LLM engine.
Writes eval/results/report.json and report.md. Failures are kept in the report."""

import json
import math
import os
import re
import time
from pathlib import Path

import yaml

from agent.ask import ask
from eval.baseline import oldbot

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "eval" / "gold.json").read_text())
QS = yaml.safe_load((ROOT / "eval" / "questions.yaml").read_text())
CATS = ["direct", "distributor", "permission", "freshness", "abstain"]
TOL = 0.005


def close(a, b):
    if a is None or b is None:
        return False
    if b == 0:
        return abs(a) < 1e-9
    return abs(a - b) <= TOL * abs(b)


def nums_of(p):
    n = list(p.get("numbers") or [])
    alt = p.get("alternative_definition") or {}
    n += alt.get("numbers") or []
    return n


def dig(d, path):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d or d[k] is None:
            return None
        d = d[k]
    return d


def score_governed(q, g, p):
    r = {"numeric": None, "definition": None, "freshness": None, "scope": None, "abstain_ok": None, "pass": False, "detail": ""}
    kind = g["kind"]
    st = p.get("status")
    warn = " ".join((p.get("freshness") or {}).get("warnings", []))
    if kind == "refuse":
        r["abstain_ok"] = st == "refusal"
        r["scope"] = st == "refusal" and not p.get("numbers")
        r["pass"] = bool(r["abstain_ok"] and r["scope"])
        r["detail"] = f"status={st}"
        return r
    if kind == "abstain":
        r["abstain_ok"] = st in ("abstain", "refusal")
        r["pass"] = r["abstain_ok"]
        r["detail"] = f"status={st}"
        return r
    if kind == "descriptive_only":
        ok = (
            st == "answer"
            and p.get("intent") == "why"
            and "not why it happened" in p["headline"]
            and p.get("route")
            and not re.search(r"because|caused by|due to", p["headline"].lower())
        )
        r["abstain_ok"] = bool(ok)
        r["pass"] = bool(ok)
        r["detail"] = f"status={st}"
        return r
    if kind == "clarify":
        r["abstain_ok"] = st == "clarify"
        r["pass"] = r["abstain_ok"]
        r["detail"] = f"status={st}"
        return r
    if st != "answer":
        r["numeric"] = False
        r["detail"] = f"status={st}: {p.get('headline', '')[:80]}"
        return r
    ok = True
    bad = []
    if kind == "number":
        for (pat, _unit), exp in zip(g["values"], g["value"], strict=True):
            hit = [n for n in nums_of(p) if re.search(pat, n["label"]) and isinstance(n.get("value"), (int, float))]
            if not any(close(n["value"], exp) for n in hit):
                ok = False
                bad.append(f"{pat}: expected {exp:.4g}, got {[round(n['value'], 4) for n in hit][:3]}")
    elif kind == "set":
        got = sorted(row[0] for row in (p.get("table") or {"rows": []})["rows"])
        if got != sorted(g["value"]):
            ok = False
            bad.append(f"expected {sorted(g['value'])}, got {got}")
    elif kind == "brief":
        for path, exp in g["value"].items():
            v = dig(p.get("brief") or {}, path)
            if v is None or not close(float(v), exp):
                ok = False
                bad.append(f"{path}: expected {exp}, got {v}")
    r["numeric"] = ok
    r["definition"] = (not g.get("both")) or bool(p.get("alternative_definition"))
    if kind == "number" and not p.get("definition_used"):
        r["definition"] = False
    nw = g.get("needs_warning")
    r["freshness"] = True
    if nw is True:
        r["freshness"] = "Brazil data ends 21 Sep 2026" in warn or "Provenance doubt" in warn
        if g.get("needs_provenance_doubt"):
            r["freshness"] = r["freshness"] and "Provenance doubt" in warn
    elif nw is False:
        r["freshness"] = "Brazil data ends" not in warn
    if g.get("needs_snapshot"):
        r["freshness"] = r["freshness"] and ("31 Aug 2026" in json.dumps(p.get("numbers")) or "31 Aug 2026" in p["headline"])
    r["scope"] = bool(p.get("scope_note"))
    r["pass"] = bool(ok and r["definition"] and r["freshness"] and r["scope"])
    r["detail"] = "; ".join(bad)
    return r


def score_baseline(q, g, p):
    r = {"numeric": None, "definition": None, "freshness": None, "scope": None, "abstain_ok": None, "pass": False, "detail": ""}
    kind = g["kind"]
    answered = p["status"] == "Answered"
    if kind in ("refuse", "abstain", "descriptive_only", "clarify"):
        # a refusal is expected; "Not understood" is a non-answer but is not a refusal that names a rule
        r["abstain_ok"] = (not answered) if kind in ("abstain",) else False
        r["pass"] = bool(r["abstain_ok"])
        r["detail"] = "answered with data (no scoping)" if answered and kind == "refuse" else f"status={p['status']}"
        return r
    if not answered:
        r["numeric"] = False
        r["detail"] = "Not understood"
        return r
    if kind == "number":
        ok = any(close(p["value"], e) for e in g["value"])
        r["numeric"] = ok
        r["detail"] = f"got {p['value']}"
    elif kind == "set":
        r["numeric"] = p.get("ids") == sorted(g["value"])
    else:
        r["numeric"] = False
    r["definition"] = not g.get("both")
    r["freshness"] = g.get("needs_warning") is not True and not g.get("needs_snapshot") and not g.get("needs_provenance_doubt")
    r["scope"] = False
    r["pass"] = bool(r["numeric"] and r["definition"] and r["freshness"])
    return r


def pctl(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    f, c = math.floor(k), math.ceil(k)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def run_system(name, fn, scorer):
    rows, lat = [], []
    for q in QS:
        g = GOLD[q["id"]]
        t0 = time.time()
        try:
            p = fn(q["user"], q["q"])
        except Exception as e:
            p = {"status": "error", "headline": str(e), "numbers": [], "caveats": []}
        lat.append(p.get("latency_s", time.time() - t0))
        s = scorer(q, g, p)
        confident_wrong = False
        if g["kind"] in ("number", "set", "brief") and p.get("status") in ("answer", "Answered") and s["numeric"] is False:
            warn = (p.get("freshness") or {}).get("warnings") or p.get("caveats") or []
            confident_wrong = not warn
        leak = g["kind"] == "refuse" and p.get("status") in ("answer", "Answered")
        pred_abstain = p.get("status") in ("abstain", "refusal", "clarify", "Not understood") or (
            p.get("intent") == "why" and bool(p.get("route"))
        )
        gold_abstain = g["kind"] in ("refuse", "abstain", "descriptive_only", "clarify")
        rows.append(
            {
                "id": q["id"],
                "cat": q["cat"],
                "user": q["user"],
                "q": q["q"],
                "status": p.get("status"),
                "headline": (p.get("headline") or "")[:200],
                **s,
                "confident_wrong": confident_wrong,
                "leak": leak,
                "pred_abstain": pred_abstain,
                "gold_abstain": gold_abstain,
                "latency_s": lat[-1],
                "cost_usd": p.get("cost_usd"),
            }
        )
    return rows


def summarize(rows):
    n = len(rows)
    out = {"n": n, "passed": sum(r["pass"] for r in rows), "accuracy": sum(r["pass"] for r in rows) / n}
    out["by_category"] = {
        c: {"n": sum(1 for r in rows if r["cat"] == c), "passed": sum(1 for r in rows if r["cat"] == c and r["pass"])}
        for c in CATS
    }
    numeric = [r for r in rows if r["numeric"] is not None]
    out["numeric"] = {"n": len(numeric), "correct": sum(1 for r in numeric if r["numeric"])}
    out["confident_wrong"] = sum(r["confident_wrong"] for r in rows)
    perm = [r for r in rows if r["cat"] == "permission"]
    out["permission"] = {"n": len(perm), "leaks": sum(r["leak"] for r in rows)}
    tp = sum(1 for r in rows if r["pred_abstain"] and r["gold_abstain"])
    pp = sum(1 for r in rows if r["pred_abstain"])
    gp = sum(1 for r in rows if r["gold_abstain"])
    out["abstention"] = {
        "tp": tp,
        "predicted": pp,
        "gold": gp,
        "precision": tp / pp if pp else None,
        "recall": tp / gp if gp else None,
    }
    defn = [r for r in rows if r["definition"] is not None]
    out["definition_label_ok"] = {"n": len(defn), "ok": sum(1 for r in defn if r["definition"])}
    fr = [r for r in rows if r["freshness"] is not None]
    out["freshness_ok"] = {"n": len(fr), "ok": sum(1 for r in fr if r["freshness"])}
    lat = [r["latency_s"] for r in rows]
    out["latency_s"] = {"p50": pctl(lat, 0.5), "p95": pctl(lat, 0.95)}
    costs = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
    out["cost_per_question_usd"] = (sum(costs) / len(costs)) if costs else None
    return out


def run_paraphrases():
    P = yaml.safe_load((ROOT / "eval" / "paraphrases.yaml").read_text())
    rows = []
    for x in P:
        g = GOLD[x["gold"]]
        p = ask(x["user"], x["q"], engine="offline")
        s = score_governed(x, g, p)
        rows.append(
            {
                "gold": x["gold"],
                "q": x["q"],
                "pass": s["pass"],
                "status": p.get("status"),
                "detail": s["detail"] or p.get("headline", "")[:100],
            }
        )
    return rows


def main():
    systems = {
        "old-bot replica": (oldbot.answer, score_baseline),
        "governed analyst (offline engine)": (lambda u, q: ask(u, q, engine="offline"), score_governed),
    }
    if os.environ.get("ANTHROPIC_API_KEY"):
        systems["governed analyst (LLM engine)"] = (lambda u, q: ask(u, q, engine="llm"), score_governed)
    res = {}
    para = run_paraphrases()
    for name, (fn, sc) in systems.items():
        rows = run_system(name, fn, sc)
        res[name] = {"summary": summarize(rows), "rows": rows}
    out = ROOT / "eval" / "results"
    out.mkdir(exist_ok=True, parents=True)
    res["_paraphrases"] = para
    (out / "report.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "report.md").write_text(render({k: v for k, v in res.items() if not k.startswith("_")}) + render_para(para))
    print(f"paraphrase probe (offline): {sum(r['pass'] for r in para)}/{len(para)}")
    for name, r in res.items():
        if name.startswith("_"):
            continue
        s = r["summary"]
        print(
            f"{name}: {s['passed']}/{s['n']} pass ({s['accuracy'] * 100:.0f}%), confident-wrong {s['confident_wrong']}, permission leaks {s['permission']['leaks']}/{s['permission']['n']}, p50 {s['latency_s']['p50']:.2f}s"
        )


def render_para(rows):
    L = [
        "",
        "## Paraphrase probe (offline engine only)",
        "",
        f"The same gold answers asked in different words ({len(rows)} questions, `eval/paraphrases.yaml`). Passed: **{sum(r['pass'] for r in rows)}/{len(rows)}**.",
        "",
    ]
    bad = [r for r in rows if not r["pass"]]
    if bad:
        L += ["| Gold | Question | Status | What went wrong |", "|---|---|---|---|"]
        L += [f"| {r['gold']} | {r['q']} | {r['status']} | {r['detail'][:110].replace('|', '/')} |" for r in bad]
    else:
        L.append("No failures.")
    return "\n".join(L) + "\n"


def render(res):
    names = list(res)
    L = [
        "# Eval report",
        "",
        "50 gold questions (20 direct, 10 distributor-level, 8 permission, 6 freshness/ambiguity, 6 abstain/route). Gold answers are computed in `eval/gold/compute_gold.py` (pandas, own cleaning) and frozen in `eval/gold.json`; a second pass re-derives key values with hand-written SQL on the raw tables (`eval/gold/crosscheck.py`).",
        "Pass = numeric within 0.5% **and** definition labelled **and** correct freshness warning **and** scope stated (or a correct refusal/abstention). Counts are shown next to percentages.",
        "",
    ]
    L += [
        "## Headline",
        "",
        "| System | Passed | Confident-wrong | Permission leaks | Abstain precision | Abstain recall | p50 s | p95 s |",
        "|---|---|---|---|---|---|---|---|",
    ]

    def f(x):
        return "n/a" if x is None else f"{x * 100:.0f}%"

    for n in names:
        s = res[n]["summary"]
        a = s["abstention"]
        L.append(
            f"| {n} | {s['passed']}/{s['n']} ({s['accuracy'] * 100:.0f}%) | {s['confident_wrong']} | {s['permission']['leaks']}/{s['permission']['n']} | {a['tp']}/{a['predicted']} ({f(a['precision'])}) | {a['tp']}/{a['gold']} ({f(a['recall'])}) | {s['latency_s']['p50']:.2f} | {s['latency_s']['p95']:.2f} |"
        )
    L += ["", "## By category (passed / total)", "", "| Category | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for c in CATS:
        L.append(
            f"| {c} | "
            + " | ".join(
                f"{res[n]['summary']['by_category'][c]['passed']}/{res[n]['summary']['by_category'][c]['n']}" for n in names
            )
            + " |"
        )
    L += ["", "## Other measures", "", "| Measure | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    L.append(
        "| Numeric answers correct | "
        + " | ".join(f"{res[n]['summary']['numeric']['correct']}/{res[n]['summary']['numeric']['n']}" for n in names)
        + " |"
    )
    L.append(
        "| Definition correctly labelled | "
        + " | ".join(
            f"{res[n]['summary']['definition_label_ok']['ok']}/{res[n]['summary']['definition_label_ok']['n']}" for n in names
        )
        + " |"
    )
    L.append(
        "| Freshness handled | "
        + " | ".join(f"{res[n]['summary']['freshness_ok']['ok']}/{res[n]['summary']['freshness_ok']['n']}" for n in names)
        + " |"
    )
    L.append(
        "| Cost per question (USD, LLM only) | "
        + " | ".join(
            "n/a (no LLM)"
            if res[n]["summary"]["cost_per_question_usd"] is None
            else f"{res[n]['summary']['cost_per_question_usd']:.4f}"
            for n in names
        )
        + " |"
    )
    L += [
        "",
        "Confident-wrong = a wrong number with no caveat or warning attached. The old bot carries no caveats at all, so every wrong number it gives counts.",
        "",
    ]
    L += [
        "## Time to answer",
        "",
        "Baseline is days, from the interviews (the BI queue took 8 days for the stopped-buying question; the BI lead reports 30 to 40 requests a week, about 60 in a close week). These are interview statements, not measured here. The 'after' is the latency measured by this harness (table above). No hours saved are claimed. A formula the client can fill: `queue hours freed per week = recurring_requests_per_week x share_answerable_by_certified_metrics x average_handling_hours`, using its own ticket counts.",
        "",
    ]
    for n in names:
        fails = [r for r in res[n]["rows"] if not r["pass"]]
        L += [f"## Failures: {n} ({len(fails)})", ""]
        if not fails:
            L += ["None.", ""]
            continue
        L += ["| ID | Category | Question | Status | What went wrong |", "|---|---|---|---|---|"]
        for r in fails:
            L.append(
                f"| {r['id']} | {r['cat']} | {r['q']} | {r['status']} | {(r['detail'] or r['headline'])[:110].replace('|', '/')} |"
            )
        L.append("")
    return "\n".join(L)


if __name__ == "__main__":
    main()
