# Notes: research, data audit, assumptions

Extract date 30 Sep 2026 is "today" for every calculation. The system clock is never read.

## 1. The problem in one paragraph

The commercial team plans and decides on spreadsheets, notebooks and messaging groups, and argues about numbers. The sharpest pain is not that people lack a chat box. It is that two correct numbers (Sales Ops gross in local currency by order date, Finance net in USD by invoice date) are never reconciled, that distributor risk (overdue money, late scheme credits, stock that will come back) reaches the field after the fact, and that the one previous attempt at an AI analyst gave wrong numbers, ignored permissions and answered non-English questions about 16% of the time. The biggest isolated issue is **trust in a single labelled number, and early sight of distributor risk**, not breadth of questions.

## 2. Interview synthesis

Quotes are used only as written in the transcripts.

| Person | Need | Constraint | Conflict |
|---|---|---|---|
| Chief Digital Officer | An analyst "that never sleeps", in chat, meetings and voice; a platform for other business units; something visible by calendar year end. | Must follow permissions ("non-negotiable"); no six-month cleanup; no wrong number "in front of the CEO" again. | Believes the old bot failed because models were weak and that usage was "hundreds of users a week"; the log shows a peak of 84 and about 10 users in Sep 2026. Wants to prove value by comparing sell-in growth between self-selected halves. |
| Global Sales Head | Forecasting, where to put the team's time, fewer finance surprises. | Runs the business on gross sell-in "because that's what targets are set on". | His dashboard's "+11%" is a mixed-currency sum; he floated tying incentives to following recommendations, which field staff would resent. His own warning: "You could have piloted a new coffee machine and shown the same chart." Also: "Don't make me another dashboard." |
| Regional Sales Manager, Brazil South | Help territory managers decide where to go; see receivables early; a tool that is "my tool". | Weak connectivity; Portuguese; does not want distributors' problems shown to everybody. | Believes the returns "were the weather" and nobody could see it. Data: sell-in packs were +53% and scans -15% in Jul to Oct 2025, before the rain failed. The distributor owner independently says dealers stopped reordering in October. |
| Territory Manager, Vidarbha | "One page for each distributor before I visit... In Marathi... Like my notebook, but correct." Pending credit notes first. | Network is weak in villages; fears another way to be checked; Marathi and Hindi. | Distributors withhold payment until credits arrive; finance sees "overdue". |
| Global Finance Controller | One reported number (net, USD); a tool that says which definition it used and says "I don't know" rather than guessing. | Receivables are sensitive; clean-up is done by hand in macros today. | Believes India credit notes go out "within a month or so" (data: median 77 days, none within 30). Attributes returns to quarter-end loading (data: no quarter-end spike). |
| Data and BI Lead | Define metrics once in code, check the load log before every answer, enforce permissions in the data layer. | Sixty requests in a close week; two failed definition workshops. | Said the Brazil problem is "basically caught up"; the load log shows 73% of Brazil loads failed or were skipped from 11 Aug. |
| Distributor owner (Brazil South) | Credit notes on time; a rep who looks at what goes out of the door, not only what comes in. | Not an employee; uses a messaging app, not the portal. | Took roughly half again his usual order under early-order terms, dealers slowed in October, and a volume bonus took four months to arrive while finance chased him for an overdue invoice. |

## 3. Workflow map: target to plan to review to close

1. **Target.** Sales Ops sets gross sell-in targets per territory, quarter and category, in local currency. *Breaks:* targets are on gross, and the incentive pays 90% to 130% on gross attainment, so loading is rewarded.
2. **Plan.** Each territory manager builds a spreadsheet (or a notebook), starting from last year and adjusting by feel. *Breaks:* the data that matters (distributor stock, credit disputes, dealer sell-out) lives in messaging groups and heads.
3. **Weekly rhythm.** Monday call with the regional manager, a dashboard on screen plus photos of spreadsheets; finance sends the overdue list afterwards. *Breaks:* receivables arrive monthly by email; the manager totals numbers in their head.
4. **Review.** Monthly regional review. *Breaks:* about forty minutes arguing which of three numbers is right (CDO's account of the August Brazil review).
5. **Close.** Finance reports net sales in USD after month end. *Breaks:* Sales and Finance differ on date basis, currency and credits at once (the April India argument).
6. **Quarter end.** Territory managers push orders to close the gap. *Breaks:* distributors take stock they may return months later.

## 4. Options compared

Scores are my judgement from the interviews, 1 (poor) to 5 (good). They are not measured.

| Criterion | A. More dashboards | B. Raw text-to-SQL, better model | C. Multi-agent analyst | D. Governed layer, one tool-calling analyst, proactive briefs |
|---|---|---|---|---|
| Trusted number | 2 | 1 | 4 | 5 |
| Permission safety | 4 | 1 | 4 | 5 |
| Field usability (language, bandwidth) | 1 | 3 | 3 | 4 |
| Handles unplanned questions | 1 | 4 | 4 | 3 |
| Time to first value | 4 | 5 | 2 | 3 |
| Cost to run | 3 | 2 | 1 | 4 |
| Maintainability | 2 | 1 | 2 | 4 |
| **Total (of 35)** | 17 | 17 | 20 | 28 |

Why not A: forty dashboards exist, about eight are opened weekly (CDO), and the Sales Head said not to make another. Why not B: it is the old bot; the pack's own evidence (summed currencies, duplicates, legacy codes, no scoping, 16% non-English answers) is stronger than any citation. Spider 2.0 (ICLR 2025) reports that o1-preview with the authors' agent framework solved 21.3% of enterprise text-to-SQL tasks, against 91.2% on Spider 1.0 and 73.0% on BIRD (https://mlanthology.org/iclr/2025/lei2025iclr-spider). That is an older model and the figure was supplied with the brief; it was not re-fetched during this build. Why not C: about three quarters of the old bot's 9,203 questions fell into ten recurring types (only 414 distinct strings), and the failures were in data, definitions, permissions and language. More agents fix none of those. A planner for "why did X happen" may be added later only if an eval shows a benefit.

**Honest trade-off for D.** It covers fewer questions than the CDO's "anything", it needs Sales Ops and Finance to accept two labelled definitions (they never agreed one in two workshops), and every new question type needs a certified metric. The analyst makes the difference visible instead of deciding it.

## 5. Data audit

All re-derived in code (`tests/test_reference.py`, `tests/test_clean.py`, `eval/gold/compute_gold.py`). Queries live in `warehouse/clean.sql` and `metrics/registry.py`.

| Check | Result |
|---|---|
| sell_in_orders rows / distinct line_id | 17,302 / 17,047 (255 exact duplicates) |
| returns rows / distinct | 1,020 / 1,000 |
| schemes_and_credits duplicates | none |
| Negative lines | 63 raw, **61 after de-duplication** (the brief says 63) |
| Orphan returns (original order before coverage) | 124, kept |
| Transactions whose territory differs from the distributor master | well over 1,000 rows; all territories are taken from the master |
| FX | every month has at least 15 published rates; no USD rows |
| Gross invoiced FY25 / FY26 (USD) | 638.1M / 669.5M (matches) |
| Net sales FY25 / FY26 | 596.7M / 604.0M (matches) |
| FY26 by region (gross, returns, credits, net) | matches the reference table within rounding |
| Mixed-currency sum by order date, FY25 / FY26 | 8,230.6M / 8,964.0M, +8.9% (what the old bot produced; raw rows) |
| India Q2 FY26 bridge | Sales Ops INR 1,153.2M vs target 1,223.6M = 94.2%; Finance gross $12.844M, returns $0.194M, credits $0.741M (matches) |
| Receivables 31 Aug (outstanding; 90+) | BR 86.5M; 6.27M, IN 29.2M; 1.55M, EU 32.0M; 0.15M, NA 14.5M; 0 (matches) |
| Credit lag | IN median 77 days, mean 87.3, p90 159, 0% within 30; others median 32 to 33.5, 40 to 45% within 30; 93 India credits ($1.33M) pending, all past 30 days (matches) |
| Brazil loads failed or skipped since 11 Aug | 72.7% (the brief says 73%); 0 failures elsewhere |
| Return rate BR-South FY26 | Finance 13.9%; Sales Ops 19.3% (season = Jul to Oct 2025 orders) |
| Old bot log | 9,203 questions, 414 distinct strings, peak week 23 Jun 2025 with 84 users and 432 questions, 93 users ever, 10 users in Sep 2026; English 71.7% answered, other languages 15.7% |
| Pilot vs others (invoice-date basis, my cleaning) | The brief's +46% / -47% (2025) and +43% / -46% (2026) reproduce **on order-date basis**. On invoice date they are +37% / -41% and +45% / -44%. Either way the same pattern appears in 2026 with the bot almost unused. |

### Differences from the research pass (trusting the data)

1. **FY25 target attainment.** The brief says BR-South 110%, BR-Center 106%, IN-West-South 111%. The data gives 108.3%, 104.3%, 108.6% (Sales Ops basis, order date, qty > 0). I could not reproduce the higher figures with order date, invoice date or all lines. FY26 matches for BR-South (88.4%); BR-Center is 84.0% against the brief's 83%; IN-West-South is 95.5% against 94%. Tests accept these ranges and say why.
2. **Negative lines**: 61, not 63, once duplicates are removed.
3. **Early-warning screen.** Reproduced as of 2025-10-31 with a 120-day window, outcome = returned packs from 2025-11-01 to 2026-05-31 above 5% of the preceding 120 days' sell-in. I get AUC 0.78 (brief 0.775), 17 flags at index 1.5 (brief 16), 11 of them later above 5% (brief 11), 11 of 17 in Brazil, 28 outcome-positive distributors (brief 28), recall 39%. The denominator choice matters: using the window's own forward sell-in gives 20 positives and AUC 0.85, so the choice was fixed to the one that reproduces the brief's counts. One event, one year, threshold chosen after seeing the data. A screening signal, never a prediction.
4. **Pandas trap.** The region code "NA" (North America) is read as missing by default; the gold code sets `keep_default_na=False`. Anyone loading these CSVs with defaults silently loses North America.

## 6. Assumptions (labelled, none is a fact about the client)

1. "This year" means FY2026; "this quarter" is Q4 FY26 (Jul to Sep 2026); "last month" is Aug 2026. Anchored on 30 Sep 2026.
2. A Sales Ops "season" for return rate is the latest completed main sell-in window (BR: Jul to Oct; NA: Dec to Apr; EU and IN: the latest completed of their two windows). BR has a main and a small peak, so an explicit "season" question gets a one-line clarification.
3. "Stopped buying": no positive order for 90 days up to the region's last good data date, and orders in the same 90-day window one year earlier. The 90-day length is my choice.
4. Stock gap index flag at 1.5 and a 120-day window follow the brief; the threshold was set after seeing data.
5. "Dealers not scanning": enrolled dealers whose latest scan is 90+ days before the region's data end. Absence of scans is not absence of sales (India enrolment about 27%).
6. USD conversion of Sales Ops numbers uses the invoice-month rate even on order-date rows (display only).
7. CDO is treated as aggregates only: distributor identities are masked in every scoped view and distributor-grain metrics, briefs and packs are refused. The matrix note says "no distributor-level credit data" and sets receivables to None; masking everything is the stricter reading.
8. A Territory Manager asking about their region (rather than their territory) is refused as outside scope, even though the region contains their territory.
9. The distributor brief is built only from scoped views, so a role that cannot see a domain gets "not available for your role" for that section.
10. Translations in the brief are my own first draft, not reviewed by native speakers.
11. The old-bot replica reproduces documented failure modes (summed currencies, no dedupe, no mapping, no scoping, gross only, English only); it is not the vendor's code.

## 7. Open questions for the client

1. Which definition governs the incentive: Sales Ops gross by order date, or something net? (Finance has raised this twice in the incentive committee.)
2. Who owns the India credit-note backlog (93 credits, $1.33M, median 77 days)? Is the manual validation step the cause?
3. Is the Brazil 31 Aug receivables snapshot real? The load log shows the last successful Brazil receivables load reached 31 Jul, and 4 of 34 Brazil distributors are identical to July.
4. When will Brazil loads recover (failing since 11 Aug)? Brazil FY26 is understated until then.
5. Should return rights and credit-versus-product-return terms be modelled? The distributor owner described a dispute over lots, boxes and dates.
6. May dealer scan data be used by Sales (it is a loyalty dataset today)?
7. Will the client accept two labelled definitions as the default, rather than forcing one?

## 8. Secondary research

Only one external statistic is cited (Spider 2.0, above), as supplied with the brief. No other external figure is used.
