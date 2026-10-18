"""Single entry point used by the API, the eval and the chat stub."""

import os

from agent import offline


def ask(user_id, question, lang=None, engine=None):
    engine = engine or os.environ.get("ANALYST_ENGINE", "offline")
    if engine == "llm":
        try:
            from agent import llm

            return llm.answer(user_id, question, lang)
        except Exception as e:  # no key / SDK missing: fall back, say so
            p = offline.answer(user_id, question, lang, "offline")
            p["caveats"] = p.get("caveats", []) + [
                f"LLM engine unavailable ({type(e).__name__}); answered by the offline engine."
            ]
            return p
    return offline.answer(user_id, question, lang, "offline")
