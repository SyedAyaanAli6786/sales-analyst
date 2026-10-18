# Sales Analyst: a governed analyst for distributor risk and one trusted number

## The decision

We agree with the destination (an analyst that answers sales questions in seconds, in chat, in meetings and by voice, under existing permissions) and disagree with the scope and the sequence. "Ask anything, everywhere" is what the 2025 bot tried, and it failed on data, definitions and permissions, none of which a better model fixes. So this prototype is **one governed analyst over a certified metric layer**, and it starts with two problems: **distributor risk and credit visibility** (who is overdue and why, which scheme credits are pending, who carries stock that will come back, who stopped buying) and **one trusted number** (gross, net and return rate, each with its definition shown, plus a bridge that reconciles Sales Ops and Finance). Metrics compile to SQL in code, permissions are enforced in the data layer, a freshness gate reads the load log before every answer, and the analyst abstains and routes to the data team when it cannot answer safely. The first thing it produces is not a chat reply but a page: a pre-visit distributor brief and a Monday pack per sub-region. Chat is for follow-up. One tool-calling agent, not several: the failures were not coordination failures. Forecasting, voice and meeting-join are deferred (mocked and documented only).

## Quick start

```
make setup     # venv + dependencies
make run       # http://127.0.0.1:8000  (no API key needed)
make eval      # 50 gold questions, old-bot replica vs governed analyst -> eval/results/report.md
make check     # lint + all tests (run before every commit)
```

`make test` runs 183 tests: reference numbers, cleaning rules, 81 permission tests with prompt-injection attempts, six hero scenarios end to end, parsing and API units, the LLM tool loop against a stub client, and a golden-answer check that fails if any of the 70 eval answers changes. `make deck` rebuilds `deck/sales_analyst_deck.pptx`. Python 3.10+. The code layout, invariants and how to add a metric are in `docs/ARCHITECTURE.md`; contributor notes are in `CONTRIBUTING.md`.

## What to try

Use the "Viewing as" selector (top right) or add `?as=U042` to the URL. Every persona re-scopes everything.

| # | Persona | Do this | What you should see |
|---|---|---|---|
| 1 | Territory Manager IN-W01 (U042) | Visit brief, pick D1100, language Marathi, Copy as message | Pending credits (4, all past the 30-day policy), overdue by bucket with the 31 Aug snapshot date, a message ready for a messaging app. D1099 shows "stopped buying" (last order 2025-12-21). |
| 2 | Regional Sales Manager BR-South (U005) | Monday pack | Returns exposure 13.9% of gross, distributors flagged by the stock-gap index, overdue and disputed positions, and the Brazil staleness banner. CSV export. |
| 3 | Global Sales Head (U002) | Ask "total company sales this year", tick "Show both numbers", then open "Numbers don't match?" | Finance gross $669.5M, Sales Ops gross (USD for display), Finance net $604.0M, and the line that adding local currencies gives about 13x the real figure. The India Q2 FY26 bridge as a waterfall. |
| 4 | Global Sales Head (U002) | Ask "which distributors stopped buying in Europe?" | Two distributors (D1063, D1056) in well under a second, using the self-relative rule. |
| 5 | Territory Manager BR-S01 (U022) / Field Agronomist (U070) | Ask "What were sales in BR-S02?" / "who is overdue?" | A refusal that names the rule and offers the nearest allowed answer. Nothing about the out-of-scope entity is revealed. |
| 6 | Global Sales Head (U002) / RSM BR-South (U005) | Ask "forecast next quarter in EU-UK1" / "why did Brazil South fall?" | An abstention with a ticket draft (not sent) / descriptive evidence only, with what it cannot show. |

## Architecture

```
 question / page request          user_id (mock SSO)
        |                               |
        v                               v
 offline intent parser  OR  LLM tool-chooser (optional, ANTHROPIC_API_KEY)
        \_______________  same 8 tools  ______________/
                         |
        get_definition · run_metric · compare_periods · distributor_brief
        region_pack · reconcile · check_freshness · route_to_data_team
                         |   (max 6 calls per question; every call logged: query id, SQL, rows, scope)
                         v
   metrics/  catalog + builders  ->  SQL compiled in code (no generated SQL reaches the warehouse)
                         |
   access/policy.py     ->  per-request scoped temp views (rows filtered, columns stripped)
                         |
   warehouse/clean.sql  ->  de-duplicated, territory from master, USD at monthly average rate
                         |
   DuckDB working copy of the extract (as of 30 Sep 2026)      table_load_log -> freshness gate
                         |
   answer payload: headline, numbers, definition, alternative definition, as_of, freshness,
                   scope note, caveats, provenance (SQL), chart, follow-ups
```

## Headline eval numbers

From `eval/results/report.md` (50 gold questions; gold computed independently in pandas and cross-checked with raw SQL):

| | Old-bot replica | Governed analyst (offline) |
|---|---|---|
| Passed | 6 / 50 | 50 / 50 |
| Wrong number given with no caveat | 25 | 0 |
| Permission leaks (8 permission questions) | 8 / 8 | 0 / 8 |
| Abstention precision / recall | 7/16 / 7/15 | 15/15 / 15/15 |
| Latency p50 / p95 | under 0.01 s | 0.03 s / 0.07 s |

Read these candidly. The gold set was written by the same person who built the analyst, and the first run found five real bugs that were fixed (see `docs/BUILD_LOG.md`). A 20-question paraphrase probe scored 16/20 on its first run and 20/20 after four parser fixes, so it is no longer held out. The offline engine is a rule-based parser over about 25 intents; it is not a general language understander. The old bot replica reproduces the documented failure modes, it is not a re-run of the vendor bot. The LLM engine (`agent/llm.py`) was written without an API key and has **never been run against the live API**; its tool loop, refusal handling and numeric claim check are tested with a stub client.

## What is mocked, and what a real integration needs

Mocked: identity (the client sends a `user_id`; real: SSO mapped to `users_and_roles`), the team-chat bot (`integrations/chat_webhook.py` calls the same `/api/ask`), review-meeting join, field-app voice (a browser Web Speech button exists for the Ask box only), the data-team ticket (a draft is produced, never sent), and the "reviewed by the regional manager" flag. Real versions are described in `docs/INTEGRATION.md`: per-user warehouse sessions with row-level security, read-only access, audit retention, speech models for Marathi, Hindi and Portuguese, and prefetching briefs on wifi.

## Known limitations

- Brazil data ends 21 Sep 2026 and Brazil receivables carry a provenance doubt; every affected answer says so. FY26 Brazil figures are understated.
- Target attainment for FY25 differs from the earlier hand calculation by about two points (see `docs/NOTES.md`).
- The stock-gap index is a screening signal validated on one event; reproduced AUC is 0.78, 17 flags, 11 later above 5% returns. It is not a prediction.
- Offline chat is English only. The brief is available in English, Hindi, Marathi and Portuguese; the translations are a first draft and need native review.
- Weather is shown as description only. No causal claim is made anywhere.
- No exploratory SQL, no forecasting, no meeting or voice integration.
- The UI was checked with headless Chromium at 360 px and in dark mode (no horizontal overflow). It has not had a screen-reader or real-device pass.

Screenshots are in `docs/screens/`. Documents: `docs/ARCHITECTURE.md` (code map, invariants, how to extend), `docs/NOTES.md` (research, assumptions, open questions), `docs/PILOT.md`, `docs/INTEGRATION.md`, `docs/DECK.md`, `docs/VIDEO_SCRIPT.md`, `docs/BUILD_LOG.md`.
