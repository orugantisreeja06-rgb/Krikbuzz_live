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
- Gemini chat moderation (fails closed if not configured or unavailable).
- Asynchronous Gemini ball commentary with a factual delivery-only fallback.
- Ask the Match answers a limited set of questions from stored match data and
  explicitly reports unavailable information.
- Responsive home, match, auth, and admin screens with loading/error/empty
  states.

## Stack and layout

- `frontend/` — Next.js 16, React, TypeScript, Tailwind CSS, Vitest.
- `backend/` — FastAPI, SQLAlchemy, Alembic, PostgreSQL, JWT, Gemini.
- `docs/API.md` — HTTP and WebSocket request/response details.
- `docs/DATABASE.md` — database schema and migration instructions.
- `ARCHITECTURE.md` — modules, runtime behavior, and scaling constraints.

## Requirements

- Python 3.12.
- Node.js 24.15 or newer for the installed Vitest/jsdom test toolchain.
- PostgreSQL 15 or newer.
- Gemini API key for chat moderation and model-generated commentary. Chat
  posting intentionally returns `503` when moderation cannot run. Commentary
  falls back to a delivery-only factual line. Ask the Match does not require an
  API key and does not invent unsupported match facts.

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
| `GEMINI_API_KEY` | Server-only key for moderation and commentary. |
| `GEMINI_MODEL` | Gemini model name. |
| `CORS_ORIGINS` | Comma-separated exact browser origins. |

Frontend settings are public build-time configuration only:

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | HTTPS API origin. |
| `NEXT_PUBLIC_WS_URL` | WSS WebSocket origin. |

Never put Gemini credentials, database credentials, or JWT secrets in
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

The backend suite covers authentication, roles, scoring, simulation, predictions,
chat moderation/rate limiting, grounded Ask, WebSocket replay/order, and
50-client fan-out.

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
   GEMINI_API_KEY=<server-only-gemini-key>
   GEMINI_MODEL=gemini-2.5-flash
   CORS_ORIGINS=https://<frontend-host>
   ```

   Use a secret manager instead of a file where the deployment platform
   supports one. Do not commit this file. Production startup rejects the sample
   database URL, missing Gemini/JWT secrets, and non-HTTPS or wildcard CORS
   origins.
3. Build and migrate the backend image from `backend/`:

   ```powershell
   cd D:\krikbuzz-live\backend
   docker build -t krikbuzz-live-api:release .
   docker run --rm --env-file .env.production krikbuzz-live-api:release python -m alembic upgrade head
   ```

4. Run one backend container:

   ```powershell
   docker run -d --name krikbuzz-live-api --restart unless-stopped -p 8000:8000 --env-file .env.production krikbuzz-live-api:release
   ```

   Terminate TLS at the ingress or reverse proxy and forward HTTP and WebSocket
   traffic to port `8000`. The proxy must permit WebSocket `Upgrade` and
   `Connection` headers on `/ws` and use a read timeout long enough for a
   persistent connection.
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
6. Verify `https://<api-host>/api/health`, the required API operations, and
   `wss://<api-host>/ws?matchId=demo&since=0` through the public endpoints.
   Provision any administrator role through a controlled operator process;
   public signup cannot create admins.

Run a **single backend process** in the current deployment topology: the
simulator and in-memory WebSocket manager are process-local. Redis pub/sub and
cross-instance simulator coordination are not configured, so multiple workers
or replicas would not provide consistent fan-out and could accelerate the demo
delivery rate.

## Current deployment constraints

- No live PostgreSQL server or Gemini key is bundled. Local PostgreSQL migration
  and real Gemini network calls must be verified in the target environment.
- Chat intentionally fails closed with `503` without a working moderation
  provider.
- Ask the Match answers only supported database-backed facts; it returns an
  explicit unavailable response for unsupported or absent data.
- Redis scaling, PWA/offline support, push notifications, and voice interaction
  are optional follow-on work, not enabled in this release.
