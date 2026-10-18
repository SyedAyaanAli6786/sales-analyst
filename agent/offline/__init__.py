"""Offline engine: a deterministic intent parser plus an answer composer over the shared tools. No API key needed.

Numbers come from certified metrics; the headline is a template over the payload.

    parsing.py    entities, period and language from the question
    intents.py    ordered rules: question -> intent
    handlers/     one function per intent, grouped by topic
    payload.py    answer-payload helpers (numbers, charts, finish, refusals)
    engine.py     `answer()`: scope check, dispatch, error handling
"""

from agent.offline.engine import answer

__all__ = ["answer"]
