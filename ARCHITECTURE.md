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
  websocket/    ordered event fan-out, with optional Redis Pub/Sub
  ai/           Groq moderation/commentary and grounded Ask answers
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
| `backend/app/models` | User, match, ball, prediction, chat, and innings-summary persistence. |
| `backend/app/services` | Database transactions, scoreboard and prediction logic. |
| `backend/app/core` | Password hashing, JWT verification, role dependencies. |
| `backend/app/database` | Lazy SQLAlchemy engine/session factory. |
| `backend/app/simulator` | Demo deliveries no more than three seconds apart; optional Redis lease leadership. |
| `backend/app/websocket` | Replay, sequence recovery, local fan-out, and optional Redis event distribution. |
| `backend/app/ai` | Moderation, asynchronous ball commentary, grounded answers. |

The delivery is persisted before it is broadcast. Deterministic commentary
uses only that delivery's stored facts. Optional Groq commentary is disabled by
default, interval-limited, cached, and scheduled after the ball event, so it
cannot hold up the score feed. A shared Groq limiter caps usage and prioritizes mandatory chat moderation
over optional commentary and summaries. With `REDIS_URL`, quota admission is
shared across instances; without Redis it is process-local and only one
backend instance is supported. Chat moderation fails closed; Ask the Match
uses deterministic database queries and declines unsupported questions.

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
- Without `REDIS_URL`, the simulator and WebSocket manager use a single-process
  fallback. Run only one backend process/replica in that mode.
- With `REDIS_URL`, instances elect one demo simulator leader using a renewable
  lease, share Groq quota admission, and coordinate one summary generator per
  innings with an expiring lease.
- Committed ball and chat events are published through Redis Pub/Sub. Each ball
  instance reconciles its sequence cursor against PostgreSQL to recover missed
  notifications without skipping persisted deliveries. Chat is persisted
  before publication and duplicate message IDs are suppressed; Pub/Sub chat
  events are not durably replayed after an outage.
- WebSocket connections and queues remain local to each process; Redis
  distributes ball and chat events, not commentary events.
- Production requires PostgreSQL, a stable JWT secret, correct frontend CORS
  origin, and HTTPS/WSS public endpoints. Groq API keys remain server-side.

## Verification

`backend/tests` verifies API behavior, scoring, auth/roles, predictions, chat,
AI fallbacks/grounding, WebSocket replay, and 50-client local fan-out. Real
Redis integration tests require `REDIS_TEST_URL` and a disposable Redis service;
mock/unit tests alone do not establish multi-instance behavior.
`frontend/src` has Vitest component/API tests. Run the commands in `README.md`
for tests, lint, type checking, and the production build.
