# Build log

## Phase 1: foundations
Changed: `warehouse/clean.sql` (de-duplicated views, territory from master, USD at monthly average rate, freshness view); `metrics/registry.py` (20 certified metrics plus the retired M03 entry (do not use)); `access/policy.py` (permission matrix to per-request scoped temp views); `tests/` reference numbers, cleaning rules, permissions.
Found: reference numbers match, except FY25 target attainment (data 108/104/109% vs 110/106/111%), negative lines (61 after de-dup, not 63), and the early-warning screen reproduces approximately (17 flags, AUC 0.78). A DuckDB binder recursion when a temp view shared a name with its source view: the clean views are now `c_*` and the scoped views take the short names.
Open then: UI, engine.

## Phase 2: product core
Changed: offline engine (intent parser, 8-tool toolbox with a 6-call cap and an audit log), answer composer, `/api/*`, static UI (Ask, Visit brief, Monday pack, bridge, Data health), role switcher.
Found by tests: **the Chief Digital Officer could open a distributor brief** (ids were masked but distributor-level data was returned). Fixed: briefs and packs refuse aggregate-only and BI roles.

## Phase 3: proof
Changed: `eval/gold/compute_gold.py` (independent pandas path), `eval/gold/crosscheck.py` (raw SQL second pass), `eval/baseline/oldbot.py`, `eval/run_eval.py`, 50 questions.
First run of the governed analyst: 45/50. Real bugs the eval found and I fixed:
1. The Brazil staleness banner appeared on a closed prior year (FY25) that the failing loads do not affect. The gate is now period-aware.
2. Return-rate and target questions with a filter returned only the sub-rows, not the total for the scope (Sales Ops return rate and BR-South attainment were missing).
3. "Sales of seeds" was routed to a year-on-year table instead of a category sales answer.
4. Net sales filtered by category would have deducted all credits (credits carry no category). It now refuses.
5. The pandas gold code read the region code "NA" as missing; fixed with `keep_default_na=False`.
After fixes: 50/50. Because I wrote the gold set and then fixed the analyst to pass it, 50/50 overstates generalisation. A 20-question paraphrase probe, written before looking at parser behaviour, scored 16/20 on its first run; the four failures (a demonym, a standalone "EU", "stopped ordering", "biggest 5") were parser gaps, now fixed, so the probe is no longer held out.

## Phase 4: second hero and polish
Changed: Monday pack with CSV and a mock review flag, reconciliation waterfall, data-health page, i18n for the brief (English, Hindi, Marathi, Portuguese, flagged as needing native review), copy as message.
Checked headless: no horizontal overflow at 360 px, dark mode renders. Not done: screen-reader pass, real-device pass.

## Phase 5: stretch
`agent/llm.py` (tool-choosing LLM engine with a numeric claim check) and `integrations/chat_webhook.py`, a browser Web Speech button. The LLM engine was written with no API key and **has not been run**. Exploratory SQL was not built.

## Phase 6: documents
README, NOTES, PILOT, INTEGRATION, DECK, VIDEO_SCRIPT, CHAT_HISTORY_README, `deck/sales_analyst_deck.pptx`.
Still open: native review of translations; a screen-reader pass; running the LLM engine against a real key; confirming the Brazil receivables snapshot with the client.

## Phase 7: code structure (18 Oct)
Goal: code that is easy to read, change and trust. No change to what the analyst says, except two fixes.

Changed: `metrics/registry.py` (500 lines) became `types`, `sql`, `thresholds`, `data_end`, `catalog`, `access`, `runner` and `builders/{sales,receivables,channel,weather}`, with `registry.py` kept as the one public import. `agent/offline.py` (855 lines) became a package: `parsing`, `intents` (an ordered rule table), `payload`, `engine` and `handlers/{sales,returns,receivables,channel,reporting,abstain}`. The brief and the Monday pack became small section builders over a shared `MetricRecorder`. The API split into `api`, `personas` and `main`; the UI script into ES modules, one per tab. The permission engine lost its dead code and got named scope constants. Business thresholds (30, 90, 120 days, the 1.5 gap flag) moved to `metrics/thresholds.py`. Lint and format with ruff (`make check`).

How it was checked: before touching anything, every eval answer payload (70 questions) plus the main API responses were recorded. After each step they were compared: byte-identical, including the generated SQL, except chart titles (one label style now). The rendered UI was compared across 15 browser flows (identical) and checked at 360 px. The comparison became a permanent test (`tests/golden`, `make golden`).

Fixed along the way: (1) the "which season?" clarification buttons asked the same question again forever; they now resolve to the chosen season. (2) Parallel aggregation made row order and float sums vary between runs, and the top-10 overdue list broke ties arbitrarily; DuckDB now runs single-threaded for the small extract and the list has a stable tie-break. (3) The pack CSV route crashed with a 500 for an unknown user; every route now returns a 404. (4) The UI logged a favicon 404. (5) Aggregate-only masking now composes with column exclusion instead of replacing it.

Added: 69 tests (183 in total): parsing and intent rules, SQL-helper safety, API behaviour, the LLM tool loop with a stub client, golden answers. `docs/ARCHITECTURE.md` and `CONTRIBUTING.md`.

Still open: native review of translations; a screen-reader pass; running the LLM engine against a real key; confirming the Brazil receivables snapshot with the client.
