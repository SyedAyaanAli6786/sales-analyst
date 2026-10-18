# Contributing

```
make setup      # venv + dependencies, including dev tools
make check      # lint + all tests: run before every commit
make run        # http://127.0.0.1:8000
```

Read `docs/ARCHITECTURE.md` first: it has the module map, the invariants, and recipes for adding a metric, a question
type, a persona or a language.

## Before you open a change

- `make check` passes.
- If answers changed on purpose: `make golden`, and say in the description which questions moved and why.
- If you touched permissions: add or update a test in `tests/test_permissions.py`. A refusal must not reveal facts about the thing refused.
- If you changed a number or a definition: add or update a reference test against an independently computed value.
- `make eval` still shows 50/50 passed, 0 confident-wrong, 0 permission leaks. Commit the refreshed `eval/results/` if it moved.

## Commit style

Small commits, each one thing. Subject in the imperative, under about 70 characters; the body says why. Do not mix a
refactor with a behaviour change: the first should leave the golden digests untouched.
