# Local walkthrough

## Start services

Follow [the setup and startup steps in the root README](../README.md). Start
PostgreSQL, apply the Alembic migration, run FastAPI, then run the Next.js app.
The demo simulator starts automatically with the API.

## Review the experience

1. Open `http://localhost:3000`. The live match card loads from `GET /api/matches`.
2. Open `/match/demo`. The page loads the persistent score and ball history,
   then subscribes to `/ws?matchId=demo&since=<seq>`.
3. Watch balls arrive about every 2.5 seconds. Deterministic delivery commentary
   is generated from stored ball facts. Optional Groq commentary is disabled
   unless `GROQ_COMMENTARY_ENABLED=true` and never delays a ball event.
4. Create a fan account through `/signup`, or log in through `/login`.
5. Before an over starts, submit a `0-5`, `6-10`, or `11+` prediction. The
   backend locks it when the first ball of that over is stored and scores it
   after the over completes.
6. Post to Fan chat. Moderation requires a configured Groq key. Abusive
   content returns `422`; if moderation is unavailable, the API fails closed
   with `503`.
7. Ask about a supported fact such as the score, run rate, fours, or latest
   delivery. Unsupported questions receive an explicit unavailable answer.
8. Admin accounts can use `/admin` to call the simulation endpoint. New public
   signups are always fans.

## API and automated checks

Use [docs/API.md](./API.md) for payloads, status codes, and WebSocket frames.
Backend tests use a temporary SQLite database and mock the external AI service;
the WebSocket test covers 50 clients and replay ordering.

```powershell
cd D:\krikbuzz-live\backend
.\.venv\Scripts\python.exe -m pytest -q

cd D:\krikbuzz-live\frontend
npm test
npm run lint
npx tsc --noEmit
npm run build
```

For deployment, use PostgreSQL, set a stable production JWT secret, set the
frontend CORS origin and HTTPS/WSS URLs, and keep a single backend process until
distributed WebSocket/simulator coordination is added.
