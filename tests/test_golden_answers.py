"""Characterization test: every eval question must produce exactly the answer it produced when the digests were recorded."""

import json

from tests.golden import digests


def test_answers_match_recorded_digests():
    expected = json.loads(digests.DIGEST_FILE.read_text())
    actual = digests.current()
    assert actual.keys() == expected.keys(), "the question set changed: run `make golden` and review the diff"
    changed = sorted(k for k in expected if actual[k] != expected[k])
    assert not changed, f"{len(changed)} answers changed (run `make golden` if intended):\n" + "\n".join(changed[:10])
