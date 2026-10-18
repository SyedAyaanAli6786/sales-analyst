"""Team-chat stub (mock). Receives a chat event, maps the chat user to a user_id, calls the SAME /api/ask endpoint and replies in thread.
Real version: events API + SSO mapping to users_and_roles; see docs/INTEGRATION.md. Nothing here sends anything externally."""

import json
import sys
import urllib.request

API = "http://127.0.0.1:8000/api/ask"
CHAT_TO_USER = {"@tm.vidarbha": "U042", "@rsm.brazil": "U005", "@sales.head": "U002"}  # mock directory


def handle_event(event: dict) -> dict:
    uid = CHAT_TO_USER.get(event["user"])
    if not uid:
        return {
            "thread_ts": event.get("ts"),
            "text": "I can't tell who you are, so I can't apply your permissions. Ask your admin to map your chat account.",
        }
    req = urllib.request.Request(
        API, data=json.dumps({"user_id": uid, "question": event["text"]}).encode(), headers={"Content-Type": "application/json"}
    )
    a = json.load(urllib.request.urlopen(req, timeout=30))
    lines = (
        [a["headline"]]
        + [f"- {n['label']}: {n['display']}" for n in a.get("numbers", [])[:3]]
        + a.get("freshness", {}).get("warnings", [])
    )
    if a.get("definition_used"):
        lines.append(f"Definition: {a['definition_used']['name']} ({a['definition_used']['owner']})")
    return {"thread_ts": event.get("ts"), "text": "\n".join(lines)}


if __name__ == "__main__":
    print(
        json.dumps(
            handle_event(
                {
                    "user": sys.argv[1] if len(sys.argv) > 1 else "@sales.head",
                    "text": " ".join(sys.argv[2:]) or "total company sales this year",
                    "ts": "mock",
                }
            ),
            indent=1,
        )
    )
