# Database

PostgreSQL is the system of record. SQLAlchemy models subclass `Base` in `backend/app/database/base.py`. The engine is created on first use from `DATABASE_URL` and is not opened during import or by the health check. Schema changes are applied through Alembic; the app does not create tables at startup.

Apply the initial migration from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

## Tables

| Table | Holds |
| --- | --- |
| `users` | Email, name, password hash, and role (`fan` or `admin`). |
| `matches` | Match identity, teams, and status; the demo match id is `demo`. |
| `balls` | Persistent delivery rows with match-scoped sequence, innings/over/delivery data, runs, wickets, legality, and optional commentary. |
| `predictions` | One fan pick per innings/over, selected bucket, lock state, and awarded score. |
| `chat_messages` | Accepted fan messages and timestamps used for rate limiting. |
| `innings_summaries` | One persisted summary status and, when available, exactly three grounded highlights per match innings. |

## Integrity and scoring rules

- Ball sequence numbers for a match never go backwards and never repeat.
- `GET /api/matches/:id/balls?since=<seq>` and the WebSocket replay read the same rows, ordered by sequence.
- A fan can hold one prediction for a given match, innings, and over.
- The scoreboard is derived from ball rows. Runs, wickets, overs, and run rate are not a second source of truth.
- Chat rate limiting needs the time of each accepted message for that user.
- Public signup assigns the `fan` role only. An operator provisions an `admin` role through a controlled database process; no public role-escalation endpoint is exposed.

The problem statement does not define the complete delivery/event field schema.
The model stores batter runs and extras separately and derives a delivery's
total as their sum; the scoreboard is derived from those stored rows. The demo
simulator starts with the backend, persists its first delivery immediately,
then targets one delivery every 2.5 seconds (and never more than 3 seconds
apart). It advances overs from the count of legal deliveries. An innings ends
when its persisted deliveries record ten wickets, after which the simulator
continues in the next innings; the demo stream remains live continuously.

`innings_summaries` is created by Alembic revision `0002_innings_summaries`.
Completed innings are detected from persisted wickets. A unique
`(match_id, innings)` constraint prevents duplicate summary rows; when Redis is
configured, a per-innings Redis lease coordinates summary generation across
backend instances. The summary facts and selected highlights are persisted,
and in-progress summaries are eligible for recovery after a restart.

## Local database

Create this database before applying the migration.

```sql
CREATE USER krikbuzz WITH PASSWORD 'krikbuzz';
CREATE DATABASE krikbuzz OWNER krikbuzz;
```

The matching URL is:

```
postgresql+psycopg://krikbuzz:krikbuzz@localhost:5432/krikbuzz
```

Use a different password outside this local example.

## Safely reset the demo match

The interactive reset removes `balls`, `predictions`, `chat_messages`, and
`innings_summaries` for match `demo`. It preserves every user and existing match row/team name,
marks the demo match live, and seeds the standard demo row if it is missing.
Because scores are derived from balls, the score becomes empty and the next
delivery starts at sequence 1.

Stop every backend process/replica before resetting. This stops the simulator
and disconnects WebSocket clients so they cannot race the reset or keep a stale
sequence cursor. From `backend/`, run:

```powershell
.\.venv\Scripts\python.exe -m app.reset_demo_match
```

Type `RESET demo` at the prompt to commit the reset; any other input cancels it.
Then restart the backend normally.

For the Docker deployment, scale all API replicas to zero first, then run this
one-off container from `backend/` using the same production environment and
image:

```powershell
docker run --rm --env-file .env.production krikbuzz-live-api:release python -m app.reset_demo_match
```

Type `RESET demo` when prompted, then scale the API back up to one replica.
