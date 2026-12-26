# Architecture

Krikbuzz Live is a Next.js frontend backed by FastAPI. PostgreSQL is the
production system of record. The browser loads initial data through REST and
subscribes to match-scoped WebSocket events for live updates.

```text
Browser (Next.js)
  | REST /api/*
  | WebSocket /ws?matchId=<id>&since=<seq>
  v
FastAPI
  api/          HTTP paths and status codes
  core/         JWT, password hashing, request dependencies
  services/     transactions, scoring, prediction/chat rules
  simulator/    continuous demo match loop
  websocket/    ordered per-process event fan-out
  ai/           Gemini moderation/commentary and grounded Ask answers
  models/       SQLAlchemy tables
  database/     engine, sessions, declarative base
  v
PostgreSQL
```

## Backend modules

| Module | Responsibility |
| --- | --- |
| `backend/app/main.py` | FastAPI lifecycle, CORS, routers, simulator startup/shutdown. |
| `backend/app/config.py` | Environment settings and production JWT validation. |
| `backend/app/api` | HTTP endpoint validation and status mapping. |
| `backend/app/schemas` | Request and response validation/serialization. |
| `backend/app/models` | User, match, ball, prediction, and chat persistence. |
| `backend/app/services` | Database transactions, scoreboard and prediction logic. |
| `backend/app/core` | Password hashing, JWT verification, role dependencies. |
| `backend/app/database` | Lazy SQLAlchemy engine/session factory. |
| `backend/app/simulator` | Demo deliveries no more than three seconds apart. |
| `backend/app/websocket` | Replay, sequence recovery, and local fan-out. |
| `backend/app/ai` | Moderation, asynchronous ball commentary, grounded answers. |

The delivery is persisted before it is broadcast. Commentary runs in a
background service after the ball event, so Gemini latency cannot hold up the
score feed. If Gemini is unavailable, commentary uses only that delivery's
stored facts. Chat moderation fails closed; Ask the Match uses deterministic
database queries and declines unsupported questions.

## Frontend modules

| Module | Responsibility |
| --- | --- |
| `frontend/src/app` | Home, login, signup, match, and admin routes. |
| `frontend/src/components` | Scoreboard, feed, commentary, predictions, chat, Ask, admin controls. |
| `frontend/src/hooks/useMatch.ts` | Initial match/ball loading and event state reconciliation. |
| `frontend/src/hooks/useWebSocket.ts` | WebSocket decoding, reconnect, and `since` cursor. |
| `frontend/src/hooks/useAuthUser.ts` | Hydration-safe subscription to browser auth state. |
| `frontend/src/lib/api.ts` | API base URL, auth headers, errors, and route paths. |
| `frontend/src/lib/auth.ts` | Browser storage for the issued token and display user. |

The frontend handles loading, empty, and error states, provides labeled form
controls and focus styles, and uses responsive layouts down to phone widths.

## Consistency and deployment constraints

- Ball sequence values are match-scoped and unique in the database.
- The WebSocket registers for live events before replay, suppresses overlap,
  repairs gaps from persistent rows, then forwards later balls in order.
- The simulator starts once per application process. Keep a single backend
  process/replica until distributed simulator coordination is implemented.
- The WebSocket manager is in memory. Redis pub/sub is not configured, so
  separate processes do not share events.
- Production requires PostgreSQL, a stable JWT secret, correct frontend CORS
  origin, and HTTPS/WSS public endpoints. Gemini API keys remain server-side.

## Verification

`backend/tests` verifies API behavior, scoring, auth/roles, predictions, chat,
AI fallbacks/grounding, WebSocket replay, and 50-client local fan-out.
`frontend/src` has Vitest component/API tests. Run the commands in `README.md`
for tests, lint, type checking, and the production build.
