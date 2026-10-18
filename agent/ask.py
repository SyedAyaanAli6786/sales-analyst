"""Single entry point used by the API, the eval and the chat stub."""

from __future__ import annotations

import os

from agent import offline


def ask(user_id: str, question: str, lang: str | None = None, engine: str | None = None) -> dict:
    """Answer a question as a user. `engine` is 'offline' (default, no key) or 'llm'; ANALYST_ENGINE sets the default.

    If the LLM engine is requested but unavailable (no key, SDK missing), the offline engine answers and the payload says so.
    """
    engine = engine or os.environ.get("ANALYST_ENGINE", "offline")
    if engine == "llm":
        try:
            from agent import llm

            return llm.answer(user_id, question, lang)
        except Exception as e:  # no key / SDK missing: fall back, say so
            payload = offline.answer(user_id, question, lang, "offline")
            payload["caveats"] = payload.get("caveats", []) + [
                f"LLM engine unavailable ({type(e).__name__}); answered by the offline engine."
            ]
            return payload
    return offline.answer(user_id, question, lang, "offline")
