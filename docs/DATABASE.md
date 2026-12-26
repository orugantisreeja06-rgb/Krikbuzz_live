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
simulation stays in its first innings and advances overs from the count of legal
deliveries; the stream does not end so the required demo remains live
continuously.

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
