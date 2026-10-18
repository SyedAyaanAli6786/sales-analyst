# Integration: what the real versions need

The prototype mocks the surroundings. Everything below calls the same governed layer through `/api/ask`, `/api/brief` and `/api/pack`.

## Principles

- The analyst recommends and people decide.
- Briefs and packs are visible only to scoped roles. A regional manager's pack is theirs to review before it is shared (the prototype has a mock "reviewed by" flag).
- No tracking of who followed a recommendation, and no link to incentives. The Sales Head floated it, and territory managers already feel watched by check-in reports.

## Team chat bot

- Events API subscription for direct messages and mentions; reply in the same thread.
- Identity: SSO identity mapped to a `user_id` in `users_and_roles`. An unmapped user gets no answer (the stub shows this). Never trust a name typed in a message.
- A per-user scoped session for every call; never a shared service account (the old bot used one, and territory managers could see other territories).
- Long answers link to the Ask or brief page rather than pasting tables into a channel. In a shared channel, answer at the narrowest scope of the people present, or reply privately.
- `integrations/chat_webhook.py` is the stub.

## Review meetings

- Transcript feed from the meeting tool; act only on explicit trigger phrases ("analyst, what is net sales for BR-South"), never on ambient talk.
- Push the answer to a side panel instead of interjecting by voice.
- Scope of the room = the narrowest participant. If a territory manager is on the call, the room sees territory-level data only.
- Show the definition on every number. The August Brazil review lost forty minutes to three different numbers; the useful move is to show both definitions, not to pick a winner.

## Field-app voice

- Speech to text and text to speech for Marathi, Hindi and Portuguese (and Telugu, Kannada, Gujarati, Punjabi later); the old bot answered about 16% of non-English questions.
- Village networks are weak, so prefetch the pre-visit brief on wifi in the morning and read it offline; only follow-up questions need a connection.
- Brief translations need native review before field use. Numbers always come from the tools, never from the speech model.
- The prototype has only a browser Web Speech button on the Ask box.

## Warehouse

- Per-user credentials or session-variable row-level security, enforced in the database, so scope is a property of the connection and not of the prompt. The prototype enforces it with per-request temporary views.
- Read-only access.
- The load log is checked on every call (the freshness gate), and a stale or failed region is named in the answer.
- Certified metrics are compiled in code from the registry; if exploratory SQL is ever added it must be parsed (for example with sqlglot), run on scoped views through a read-only connection, and labelled "exploratory, not certified".

## Audit and retention

- Log every tool call: user, role, scope, metric, parameters, SQL, row count, latency, and the freshness warnings shown. The prototype writes `.cache/audit.jsonl`.
- Retention period and access to the log are decisions for Legal and Finance; the prototype stores nothing outside the local machine.
- Review permission violations monthly (target zero) and re-run the gold questions (`make eval`) before any metric change.
