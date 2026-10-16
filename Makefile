.PHONY: setup run test eval deck
PY=.venv/bin/python

setup:
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt

run:
	$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000

test:
	$(PY) -m pytest -q

eval:
	$(PY) -m eval.run_eval

deck:
	$(PY) deck/build_deck.py
