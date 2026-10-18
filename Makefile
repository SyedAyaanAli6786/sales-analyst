.PHONY: setup run test eval deck lint format check golden
PY=.venv/bin/python

setup:  ## venv + dependencies (including dev tools)
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements-dev.txt

run:  ## serve the app at http://127.0.0.1:8000
	$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000

test:  ## all tests
	$(PY) -m pytest -q

lint:  ## style and bug checks, plus a formatting check
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

format:  ## apply the formatter and safe lint fixes
	$(PY) -m ruff check . --fix
	$(PY) -m ruff format .

check: lint test  ## what to run before every commit

eval:  ## 50 gold questions: old-bot replica vs the governed analyst
	$(PY) -m eval.run_eval

golden:  ## re-record answer digests after an intentional change to answers
	$(PY) -m tests.golden.digests

deck:  ## rebuild the slide deck and its speaker notes
	$(PY) deck/build_deck.py
