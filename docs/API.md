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

### `POST /api/matches/:id/chat`

Authenticated fans post `{"message":"..."}`. A successful response (`201`) contains the saved message with its `id`, `match_id`, `user_id`, display `name`, `message`, and `created_at`; the same object is broadcast to match WebSocket clients as `{"type":"chat","data":{...}}`. The database enforces five accepted messages per user in a rolling ten-second window (`429` on excess). AI moderation blocks abusive messages with HTTP `422`; if Gemini is not configured or unavailable, the post fails closed with `503` and is not stored.

### `POST /api/matches/:id/ask`

Request: `{"question":"What is the current score?"}`. Supported score, run-rate, legal-ball/over, boundary-count, and latest-delivery questions are answered from stored match rows. Unsupported or unavailable facts return `{"answer":"That information is unavailable in the stored match data.","available":false}` rather than generated statistics. Unknown matches return `404`.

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

## Authentication

Prediction submission, chat posting, and simulation control require
`Authorization: Bearer <token>`. Signup and login return the token. Public
signup always assigns the fan role; admins are provisioned out-of-band.
Password hashes and the signing secret stay on the server. `JWT_SECRET` comes
from the environment.

The signing key is generated randomly at process startup when it is empty in development; tokens therefore do not survive a restart in that configuration. Production startup requires `JWT_SECRET` with at least 32 bytes.
