# Architecture

How the code is organised, why, and how to change it. For the product decision see the README; for definitions and
research see `NOTES.md`.

## The idea in one paragraph

One analyst, one set of tools. A question (or a page request) becomes calls to **certified metrics**. Each metric's SQL
is compiled **in code** from typed parameters, runs on a **per-user scoped session** (rows filtered, columns stripped, in
the data layer), and returns rows plus the SQL that produced them. A **freshness gate** reads the load log before the
answer is assembled. When the analyst cannot answer safely it **refuses or abstains and routes**, instead of guessing.

## Request flow

```
question ──> agent/ask.py ──> agent/offline/engine.py            (or agent/llm.py: same tools, model picks them)
                                 │ parsing.py   entities, period, language
                                 │ intents.py   ordered rules: question -> intent
                                 │ scope check  entity_in_scope() refuses out-of-scope places
                                 ▼
                          handlers/<topic>.py   one function per intent
                                 │ ctx.tools.run_metric(...)        (max 6 calls, every call logged)
                                 ▼
                          agent/tools.py  Toolbox ──> metrics/runner.py
                                                         │ access.py     role permission check
                                                         │ builders/*    SQL compiled in code
                                                         ▼
                                                  access/policy.py  scoped temp views on a cursor
                                                         ▼
                                                  warehouse/        clean views over the extract
                                 ▼
                          payload.finish()   freshness, scope note, caveats, provenance, follow-ups
```

## Where things live

| Folder | Responsibility | Start reading at |
|---|---|---|
| `warehouse/` | DuckDB working copy of the extract and `clean.sql`: de-duplication, territory from the master, USD at the transaction month's average rate, the freshness view. Views are named `c_*`. | `clean.sql` |
| `access/` | Who may see what. `load_policy` reads the permission matrix; `scoped_session` creates the per-request views `si, ret, cr, ag, sc, tg, wx`. | `policy.py` |
| `metrics/` | The certified metric layer. `catalog.py` lists the metrics (owner, definition, caveats); `builders/` has the SQL, one module per data domain; `runner.py` checks access, executes, wraps the result; `registry.py` is the public import. | `catalog.py` |
| `agent/` | The analyst. `offline/` is the deterministic engine; `llm.py` the optional model-driven one; `tools.py` the shared toolbox; `freshness.py` the gate; `claim_check.py` guards model-written numbers. | `offline/engine.py` |
| `briefs/` | The two printable pages: pre-visit distributor brief and Monday pack, plus brief translations. | `distributor.py` |
| `app/` | FastAPI routes (`api.py`), persona data, and the no-build UI in `static/js/` (ES modules, one per tab). | `api.py` |
| `eval/` | 50 gold questions, an independent pandas gold computation, a raw-SQL crosscheck, an old-bot replica, the runner and report. | `run_eval.py` |
| `tests/` | Reference numbers, cleaning rules, 81 permission tests, end-to-end scenarios, parsing units, API, LLM loop (stub), golden answers. | `test_reference.py` |

## Invariants (do not break these)

1. **Scope is enforced in the data layer.** Metrics only ever query the scoped views; nothing in a question can widen them.
2. **No generated SQL reaches the warehouse.** Callers choose a metric, dimensions, filters and a period. Filter values pass `metrics.sql.safe_value`.
3. **Numbers come from certified metrics.** The headline is a template over the payload; model-written text is checked by `claim_check.guard`.
4. **Two definitions stay visible.** Where Sales Ops and Finance differ, both are shown with their owners.
5. **"Today" is 2026-09-30** (`metrics.periods.TODAY`). Never read the system clock.
6. **Refuse, abstain, route.** Each is a different answer status; none of them invents a number.

## How to change things

**Add a metric.** (1) Write a builder in the matching `metrics/builders/*.py` taking `Params` and returning SQL (use the
helpers in `metrics/sql.py`). (2) Add a `Metric(...)` to `metrics/catalog.py` with owner, definition, caveats, domains,
and flags (`needs_amounts`, `distributor_grain`, `ignores_period`). (3) Add a reference test against an independently
computed number. (4) Add a permission test if a role should be refused.

**Add a question type.** (1) Add a rule to `agent/offline/intents.py` (order matters: specific before general). (2) Write
a handler in `agent/offline/handlers/<topic>.py` using `ctx.tools.run_metric`, `payload.N/bar_chart/finish`. (3) Register
it in `handlers/__init__.py`. (4) Add the question to `eval/questions.yaml` with a gold answer, and a line in
`tests/test_parsing.py`.

**Change a threshold.** Edit `metrics/thresholds.py`; builders, handlers and the brief all read it.

**Add a persona or a role.** Personas: `app/personas.py`. Roles come from `permission_matrix` in the data; add the role's
suggestions to `app/suggest.py`.

**Add a brief language.** Add a block to `briefs/i18n.py`; flag it as needing native review.

## Conventions

- Python 3.10+, formatted and linted with ruff (`make format`, `make lint`; line length 130). `make check` runs lint and tests.
- Handlers are short: read the question, call tools, build a payload. Reusable pieces live in `payload.py`.
- Comments say why, not what. Names say what.
- Anything that can change an answer is in the golden digests (`tests/golden/answers.json`). If a change is intended,
  run `make golden` and review which questions moved.
- No secrets in the repo. The LLM engine reads `ANTHROPIC_API_KEY` from the environment.
