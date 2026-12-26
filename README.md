# Krikbuzz Live

Krikbuzz Live is a mobile-first real-time cricket match centre built on the
existing Next.js and FastAPI scaffold. PostgreSQL persists accounts, matches,
balls, predictions, and chat. A continuously running demo match streams
sequence-ordered ball events to browser clients.

## Features

- Fan signup, login, password hashing, JWT authentication, and backend-enforced
  fan/admin roles.
- Persistent match scoreboard, ball feed, and a demo delivery every 2.5 seconds.
- WebSocket reconnect replay, sequence de-duplication, and gap recovery.
- One prediction per fan per innings/over, locked when that over begins, with
  persisted leaderboard scoring.
- Match chat with a rolling limit of five posts per user per ten seconds.
- Groq chat moderation (fails closed if not configured or unavailable).
- Deterministic delivery-fact commentary by default; optional, rate-limited
  Groq commentary with a factual fallback.
- Ask the Match answers a limited set of questions from stored match data and
  explicitly reports unavailable information.
- Installable PWA with cached app shell/static assets and a read-only offline
  demo scorecard. Private/authenticated APIs and interactive features are not
  cached or available offline.
- Opt-in browser wicket notifications on the match page. Permission is requested
  only after the user enables alerts; historical deliveries are not notified
  and replayed wicket sequences are deduplicated. The stored match does not
  identify which team is batting, so alerts do not infer a dismissed team.
- Responsive home, match, auth, and admin screens with loading/error/empty
  states.

## Stack and layout

- `frontend/` — Next.js 16, React, TypeScript, Tailwind CSS, Vitest.
- `backend/` — FastAPI, SQLAlchemy, Alembic, PostgreSQL, JWT, Groq, optional
  Redis for multi-instance ball/chat fan-out, shared Groq quota admission,
  simulator leadership, and summary coordination.
- `docs/API.md` — HTTP and WebSocket request/response details.
- `docs/DATABASE.md` — database schema and migration instructions.
- `ARCHITECTURE.md` — modules, runtime behavior, and scaling constraints.

## Requirements

- Python 3.12.
- Node.js 24.15 or newer for the installed Vitest/jsdom test toolchain.
- PostgreSQL 15 or newer.
- Redis 7+ when running multiple backend instances. Redis is optional for local
  single-process development.
- HTTPS for production PWA installation and service-worker support (localhost
  is allowed for local development).
- Groq API key for mandatory chat moderation. Chat posting intentionally
  returns `503` when moderation cannot run. Commentary is deterministic by
  default; optional model commentary is disabled unless explicitly enabled.
  Ask the Match does not require an API key and does not invent unsupported
  match facts.

## Local setup

### Backend

Create a PostgreSQL database, then configure the backend:

```powershell
cd D:\krikbuzz-live\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` and set `DATABASE_URL`. For local development, an empty
`JWT_SECRET` causes a random process-local secret to be generated; tokens will
stop working after a backend restart. Do not use that behavior in production.
Apply the schema and start the API:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API health endpoint is [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health).
The simulator starts with the application; the first delivery is persisted
immediately and subsequent deliveries are produced every 2.5 seconds.

### Frontend

In another PowerShell window:

```powershell
cd D:\krikbuzz-live\frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). Configure
`NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_WS_URL` in `frontend/.env.local` when
the backend is hosted elsewhere. Use `wss://` for a TLS-protected deployment.

## Environment variables

Backend settings are read from `backend/.env` (or the process environment):

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | Use `production` to enforce production secret validation. |
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL. |
| `JWT_SECRET` | Stable random secret, at least 32 bytes in production. |
| `JWT_ALGORITHM` | `HS256`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT expiry. |
| `GROQ_API_KEY` | Server-only key for mandatory chat moderation and optional commentary. |
| `GROQ_MODEL` | Groq model name (defaults to `openai/gpt-oss-20b`). |
| `GROQ_REQUESTS_PER_MINUTE` / `GROQ_REQUESTS_PER_DAY` | App-level limits; defaults to the free-tier `10` RPM / `100` RPD. Shared across instances through Redis when configured; otherwise process-local. |
| `GROQ_CHAT_RESERVED_REQUESTS_PER_MINUTE` / `GROQ_CHAT_RESERVED_REQUESTS_PER_DAY` | Quota reserved for chat moderation; defaults to `8` RPM / `80` RPD. |
| `GROQ_COMMENTARY_ENABLED` | Opt in to model-generated commentary; defaults to `false`. |
| `GROQ_COMMENTARY_INTERVAL_SECONDS` | Minimum interval between optional commentary requests; defaults to `15`. |
| `CORS_ORIGINS` | Comma-separated exact browser origins. |
| `REDIS_URL` | Optional Redis URL. Required for multiple instances; enables shared Groq limits, ball/chat Pub/Sub, simulator leadership, and summary leases. Blank uses single-process fallbacks. |
| `REDIS_BALL_CHANNEL` / `REDIS_CHAT_CHANNEL` | Pub/Sub channel names for persisted live ball and chat events. |
| `REDIS_SIMULATOR_LEASE_KEY`, `REDIS_SIMULATOR_LEASE_TTL_SECONDS`, `REDIS_SIMULATOR_RENEW_INTERVAL_SECONDS` | Redis simulator leader lease and renewal settings. |
| `REDIS_INNINGS_SUMMARY_LEASE_KEY` / `REDIS_INNINGS_SUMMARY_LEASE_TTL_SECONDS` | Per-innings distributed summary-generation lease settings. |
| `REDIS_RECONCILE_INTERVAL_SECONDS` / `REDIS_RECONNECT_INTERVAL_SECONDS` | Ball reconciliation and Redis reconnect intervals. |

Frontend settings are public build-time configuration only:

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | HTTPS API origin. |
| `NEXT_PUBLIC_WS_URL` | WSS WebSocket origin. |

Never put Groq credentials, database credentials, or JWT secrets in
`NEXT_PUBLIC_*` variables or frontend source.

## API and behavior

See [docs/API.md](./docs/API.md) for all required paths, authentication, event
shapes, errors, and scoring rules. The browser-facing API includes health,
signup/login, matches/balls, prediction/leaderboard, chat, Ask the Match, and
the admin simulation control. WebSockets use
`/ws?matchId=<id>&since=<seq>`.

Public signup creates fans only. Provision admins out-of-band through a
controlled database/operator process; no role-escalation API exists. The demo
match is `demo`.

## Tests and checks

Backend tests use isolated SQLite databases for speed:

```powershell
cd D:\krikbuzz-live\backend
.\.venv\Scripts\python.exe -m pytest -q
```

Frontend unit tests, lint, type check, and production build:

```powershell
cd D:\krikbuzz-live\frontend
npm test
npm run lint
npx tsc --noEmit
npm run build
```

The frontend tests also cover PWA installation metadata, offline shell and demo
scorecard caching, stale-score display, reconnect refresh, exclusion of
authenticated/private API responses from the cache, and wicket-notification
permission and replay behavior.

The backend suite covers authentication, roles, scoring, simulation, predictions,
chat moderation/rate limiting, grounded Ask, WebSocket replay/order, and
50-client fan-out. Redis unit tests run without a Redis service. Opt-in real
Redis integration tests cover ball and chat fan-out, shared Groq quota,
summary leases, and simulator leadership; they require a disposable service:

```powershell
docker run --rm -d --name krikbuzz-redis-test -p 6379:6379 redis:7.4-alpine
cd D:\krikbuzz-live\backend
$env:REDIS_TEST_URL = "redis://127.0.0.1:6379/15"
.\.venv\Scripts\python.exe -m pytest tests\test_redis_integration.py
docker stop krikbuzz-redis-test
```

## Deployment

1. Provision PostgreSQL 15+ with a persistent database and a dedicated
   application user. Percent-encode reserved characters in the URL credentials.
2. Create an untracked `backend/.env.production` file with these settings:

   ```dotenv
   ENVIRONMENT=production
   DATABASE_URL=postgresql+psycopg://<user>:<encoded-password>@<host>:5432/<database>
   JWT_SECRET=<stable-random-secret-at-least-32-bytes>
   JWT_ALGORITHM=HS256
   ACCESS_TOKEN_EXPIRE_MINUTES=60
   GROQ_API_KEY=<server-only-groq-key>
   GROQ_MODEL=openai/gpt-oss-20b
   GROQ_REQUESTS_PER_MINUTE=10
   GROQ_REQUESTS_PER_DAY=100
   GROQ_CHAT_RESERVED_REQUESTS_PER_MINUTE=8
   GROQ_CHAT_RESERVED_REQUESTS_PER_DAY=80
   GROQ_COMMENTARY_ENABLED=false
   GROQ_COMMENTARY_INTERVAL_SECONDS=15
   # Optional for one backend process; required for multiple instances.
   # REDIS_URL=rediss://:<encoded-password>@<redis-host>:6380/0
   REDIS_BALL_CHANNEL=krikbuzz:ball-events
   REDIS_CHAT_CHANNEL=krikbuzz:chat-events
   REDIS_SIMULATOR_LEASE_KEY=krikbuzz:demo-simulator:leader
   REDIS_SIMULATOR_LEASE_TTL_SECONDS=30
   REDIS_SIMULATOR_RENEW_INTERVAL_SECONDS=5
   REDIS_INNINGS_SUMMARY_LEASE_KEY=krikbuzz:innings-summary:lease
   REDIS_INNINGS_SUMMARY_LEASE_TTL_SECONDS=300
   REDIS_RECONCILE_INTERVAL_SECONDS=1
   REDIS_RECONNECT_INTERVAL_SECONDS=1
   CORS_ORIGINS=https://<frontend-host>
   ```

   Use a secret manager instead of a file where the deployment platform
   supports one. Do not commit this file. Production startup rejects the sample
   database URL, missing Groq/JWT secrets, and non-HTTPS or wildcard CORS
   origins.
3. Build and migrate the backend image from `backend/`:

   ```powershell
   cd D:\krikbuzz-live\backend
   docker build -t krikbuzz-live-api:release .
   docker run --rm --env-file .env.production krikbuzz-live-api:release python -m alembic upgrade head
   ```

4. For a single-instance deployment, run one backend container:

   ```powershell
   docker run -d --name krikbuzz-live-api --restart unless-stopped -p 8000:8000 --env-file .env.production krikbuzz-live-api:release
   ```

   For multiple backend instances, configure the same secure `REDIS_URL` and
   PostgreSQL database on every instance before starting them. Redis elects one
   simulator leader, distributes persisted ball and chat events to each
   instance's local WebSocket clients, coordinates innings summaries, and
   shares Groq quota admission. Keep Redis and database access restricted to
   the application network. Terminate TLS at the ingress or reverse proxy and
   forward HTTP and WebSocket traffic to port `8000`. The proxy must permit
   WebSocket `Upgrade` and `Connection` headers on `/ws` and use a read timeout
   long enough for a persistent connection.
5. Build and start the frontend from `frontend/`. Set the public origins before
   building; they are compiled into the client bundle and are not secrets:

   ```powershell
   cd D:\krikbuzz-live\frontend
   $env:NEXT_PUBLIC_API_URL = "https://<api-host>"
   $env:NEXT_PUBLIC_WS_URL = "wss://<api-host>"
   npm ci
   npm run build
   npm run start
   ```

   Host the frontend at the exact origin listed in backend `CORS_ORIGINS`.
   The production build rejects missing, non-HTTPS/WSS, wildcard, or
   non-origin API/WebSocket URLs.
   Serve the frontend over HTTPS so mobile browsers can install the PWA and
   run its service worker.
6. Verify `https://<api-host>/api/health`, the required API operations, and
   `wss://<api-host>/ws?matchId=demo&since=0` through the public endpoints.
   Provision any administrator role through a controlled operator process;
   public signup cannot create admins.

When `REDIS_URL` is blank, run exactly one backend process/replica: simulator,
chat fan-out, Groq quota admission, and WebSocket state use process-local
fallbacks. With Redis configured, each backend instance reconciles Pub/Sub
notifications against persisted ball rows, so missed ball notifications are
recovered from PostgreSQL in sequence. Chat messages are persisted before
Redis publication; each receiving instance suppresses duplicate message IDs.

## Current deployment constraints

- No live PostgreSQL server or Groq key is bundled. Local PostgreSQL migration
  and real Groq network calls must be verified in the target environment.
- Chat intentionally fails closed with `503` without a working moderation
  provider.
- Ask the Match answers only supported database-backed facts; it returns an
  explicit unavailable response for unsupported or absent data.
- Real multi-instance Redis behavior is verified only when the opt-in
  integration suite is run against a Redis service. Chat fan-out uses Pub/Sub
  without durable replay; clients may miss messages published while Redis is
  unavailable, although accepted messages remain persisted. Browser wicket alerts use
  the active match connection and do not provide notifications while the app
  is closed. Offline support is read-only and limited to the cached demo
  scorecard; it does not provide live updates, chat, predictions, or AI while
  disconnected.
