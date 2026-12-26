# API

Base URL in local development: `http://127.0.0.1:8000`.

All listed HTTP paths and the WebSocket path are implemented and covered by
backend tests. PostgreSQL is the production database; tests use isolated
SQLite databases.

## Implemented

### `GET /api/health`

```json
{"status": "ok"}
```

### `POST /api/auth/signup`

Creates a fan account. Public signup does not accept or grant the admin role.

Request:

```json
{"email": "fan@example.com", "name": "Match Fan", "password": "at-least-8-characters"}
```

Success (`201`):

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "user": {"id": 1, "email": "fan@example.com", "name": "Match Fan", "role": "fan"}
}
```

An existing email returns `409`; invalid input returns `422`.

### `POST /api/auth/login`

Request:

```json
{"email": "fan@example.com", "password": "password used at signup"}
```

Success (`200`) uses the same response shape as signup. Invalid credentials return `401`.

The problem statement specifies these endpoint names and role behavior, but not auth field names or response examples. The request/response shape above is the implementation convention used by this project.

The match and ball examples similarly document the selected serialization for the required fields; scoreboard run rate is `total runs × 6 / legal balls`, and overs are formatted as completed overs plus remaining legal balls.

## Match and feature contract

### `GET /api/matches`

List matches, including the demo match and a derived current-innings score.

```json
[
  {
    "id": "demo",
    "home_team": "Home XI",
    "away_team": "Away XI",
    "status": "live",
    "score": {
      "innings": 1,
      "runs": 12,
      "wickets": 1,
      "legal_balls": 9,
      "overs": "1.3",
      "run_rate": 8.0
    }
  }
]
```

### `GET /api/matches/:id/balls?since=<seq>`

Return stored balls for that match with sequence number greater than `since`, oldest first. Omit `since` to read from the start of the stored sequence.

Each item contains `sequence`, `innings`, `over_number`, `ball_number`, `batter`, `bowler`, `runs_off_bat`, `extras`, derived `total_runs`, `wickets`, `delivery_type`, `is_legal`, optional `commentary`, and `created_at`.

### `POST /api/matches/:id/predictions`

Body includes the innings, the over, and one bucket: `0-5`, `6-10`, or `11+`. Reject a pick once that over has started.

Request:

```json
{"innings": 1, "over": 2, "bucket": "6-10"}
```

Success (`201`) returns the saved pick with its lock and score state:

```json
{"id": 4, "match_id": "demo", "innings": 1, "over": 2, "bucket": "6-10", "locked": false, "score": null}
```

Each fan may submit one pick per match/innings/over. The pick locks when the first delivery is inserted for that over. Completed-over runs include extras; a matching bucket earns 10 points, an adjacent bucket earns 3, and a non-adjacent bucket earns 0. Duplicate and already-started picks return `409`.

### `GET /api/matches/:id/leaderboard`

Return persisted prediction scores for the match, sorted by points descending and then name:

```json
[{"user_id": 4, "name": "Match Fan", "points": 10}]
```

An existing match with no predictions returns an empty list.

### `GET /api/matches/:id/innings-summaries`

Requires a bearer token. Returns persisted summaries in innings order. An
innings is considered complete when its stored deliveries record ten wickets;
the match model does not define an over limit, so no format-specific limit is
assumed. Summary generation is scheduled in the background after a wicket
delivery and does not delay ball broadcasting.

```json
[
  {
    "match_id": "demo",
    "innings": 1,
    "status": "available",
    "highlights": [
      "Innings 1 finished with 120 runs for 10 wickets after 19.4 overs; run rate 6.21.",
      "Recorded 12 fours and 3 sixes.",
      "1 wicket was recorded on delivery 18.2 (sequence 110); the delivery added 0 total runs."
    ]
  }
]
```

`status` is `generating`, `available`, `unavailable`, or `error`.
`highlights` is null unless available, and an available summary contains
exactly three highlights. Groq selects from server-computed facts; the server
renders the selected facts verbatim. Summary requests use the configured
`GROQ_MODEL` and the shared Groq limiter, below chat moderation priority and
within the quota excluded from chat's reservation. A failed or unsupported
summary is persisted for that match innings and is not retried automatically.
An interrupted `generating` record is resumed at application startup.
An empty list means no completed innings has a summary record yet.

### `POST /api/matches/:id/chat`

Authenticated fans post `{"message":"..."}`. A successful response (`201`) contains the saved message with its `id`, `match_id`, `user_id`, display `name`, `message`, and `created_at`; the same object is broadcast to match WebSocket clients as `{"type":"chat","data":{...}}`. The database enforces five accepted messages per user in a rolling ten-second window (`429` on excess). Groq moderation is mandatory and uses the configured `GROQ_MODEL` with a ten-second request timeout and JSON response mode. The limiter defaults to 10 requests per minute and 100 per day, reserving 8 per minute and 80 per day for chat; queued moderation requests take priority over optional summaries and commentary. When `REDIS_URL` is configured, quota admission is shared across backend instances; otherwise the limiter is process-local and deployment must use one instance. A provider `429` is retried at most once, honoring a bounded `Retry-After` delay. Abusive messages are blocked with HTTP `422`; provider or local-quota unavailability fails closed with `503` and the message is not stored or broadcast. Provider status and error type are logged without logging the API key, message, or provider response body.

Chat is committed to PostgreSQL before Redis publication. With Redis enabled,
each instance fans out received events to its local WebSocket clients and
deduplicates message IDs. Redis Pub/Sub is not a durable queue: accepted
messages remain stored if Redis is unavailable, but connected clients on other
instances may miss an event published during an outage.

Commentary is deterministic and delivery-fact-based by default. Setting
`GROQ_COMMENTARY_ENABLED=true` opts in to model commentary, subject to
`GROQ_COMMENTARY_INTERVAL_SECONDS` and the quota reserved for chat. The
scoreboard and ball WebSocket event are sent without waiting for commentary.

### `POST /api/matches/:id/ask`

Request: `{"question":"What is the current score?"}`. Supported questions about the stored home/away teams, current innings, score and wickets, overs and run rate, boundary counts, and latest delivery are answered from database records. The current innings is reported only when a delivery identifies it; missing team names or ball data are not guessed. Unsupported or unavailable facts return `{"answer":"That information is unavailable in the stored match data.","available":false}`. Unknown matches return `404`.

### `POST /api/matches/:id/simulate`

Ensure the demo ball simulator is running. Admin only. Fans are rejected.

The demo simulator starts automatically with the application and continues in the background. This admin route idempotently ensures it is running and returns `{"match_id":"demo","status":"running"}`.

## WebSocket

`/ws?matchId=<id>&since=<seq>`

On connect, replay missed balls after `since` in increasing sequence order, then continue with live balls in that same order.

Each frame is a JSON object:

```json
{
  "type": "ball",
  "data": {
    "sequence": 12,
    "innings": 1,
    "over_number": 2,
    "ball_number": 1,
    "batter": "Batter",
    "bowler": "Bowler",
    "runs_off_bat": 4,
    "extras": 0,
    "total_runs": 4,
    "wickets": 0,
    "delivery_type": "normal",
    "is_legal": true,
    "commentary": null,
    "created_at": "2026-12-26T00:00:00Z"
  }
}
```

Moderated fan messages use the same socket with `{"type":"chat","data":{...}}`; completed commentary uses `{"type":"commentary","data":{"sequence":12,"commentary":"..."}}`. Ball, chat, and commentary events are scoped to the subscribed match.

The WebSocket handler subscribes before loading replay rows. It de-duplicates replay/live overlap and fills a detected sequence gap from persistent ball rows before forwarding later events. Unknown matches are closed with policy-violation code `1008`.

## Offline PWA data

The frontend service worker caches the app shell and static assets, plus
anonymous successful `GET /api/matches` and `GET /api/matches/demo/balls`
responses made while viewing the demo match. It never caches requests with an
`Authorization` header or other API routes. Offline scorecard responses are
marked with `X-Krikbuzz-Offline: true` and include
`X-Krikbuzz-Cached-At`; CORS exposes these metadata headers to the frontend.
The cached scorecard is read-only and may be stale. Chat, predictions, AI, and
live WebSocket updates require a network connection. Match data refreshes when
the browser reports that connectivity has returned.

## Authentication

Prediction submission, chat posting, and simulation control require
`Authorization: Bearer <token>`. Signup and login return the token. Public
signup always assigns the fan role; admins are provisioned out-of-band.
Password hashes and the signing secret stay on the server. `JWT_SECRET` comes
from the environment.

The signing key is generated randomly at process startup when it is empty in development; tokens therefore do not survive a restart in that configuration. Production startup requires `JWT_SECRET` with at least 32 bytes.
