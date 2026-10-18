"""Golden-answer digests: a hash of every eval answer payload, so any change in what the analyst says is visible.

`tests/test_golden_answers.py` compares against `answers.json`. After an intentional change to wording or numbers,
regenerate with `make golden` and review the diff of `tests/golden/answers.json` (which question changed) in the PR.
"""

import hashlib
import json
import re
from pathlib import Path

import yaml

from agent.ask import ask

ROOT = Path(__file__).resolve().parents[2]
DIGEST_FILE = Path(__file__).with_name("answers.json")
VOLATILE_KEYS = {"latency_s", "query_id", "ms", "qid"}  # change on every run


def _scrub(x):
    """Remove run-to-run noise (timings, random query ids) and float jitter beyond 8 significant digits."""
    if isinstance(x, dict):
        return {k: _scrub(v) for k, v in x.items() if k not in VOLATILE_KEYS}
    if isinstance(x, list):
        return [_scrub(v) for v in x]
    if isinstance(x, str):
        return re.sub(r"\bQ[0-9a-f]{8}\b", "Q#", x)
    if isinstance(x, float):
        return float(f"{x:.8g}")
    return x


def digest(payload: dict) -> str:
    canonical = json.dumps(_scrub(payload), sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def questions() -> list:
    out = []
    for name in ("questions.yaml", "paraphrases.yaml"):
        for q in yaml.safe_load((ROOT / "eval" / name).read_text()):
            out.append((f"{name.split('.')[0]}:{q.get('id') or q.get('gold')}:{q['user']}:{q['q']}", q["user"], q["q"]))
    return out


def current() -> dict:
    return {key: digest(ask(user, question)) for key, user, question in questions()}


if __name__ == "__main__":
    answers = current()
    DIGEST_FILE.write_text(json.dumps(answers, indent=1, sort_keys=True) + "\n")
    print(f"{len(answers)} answer digests written to {DIGEST_FILE.relative_to(ROOT)}")
