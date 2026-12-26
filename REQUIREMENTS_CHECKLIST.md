# Requirements checklist

Status after implementation and local verification:

| # | Requirement | Status |
| --- | --- | --- |
| 1 | User signup, login, password hashing, fan/admin roles | Complete; backend-enforced and tested. |
| 2 | Live scoreboard with runs, wickets, legal-ball overs, and run rate | Complete; derived from stored deliveries. |
| 3 | Always-running `demo` simulator, one delivery within every 3 seconds | Complete; 2.5-second interval, lifecycle-managed. |
| 4 | Persistent balls with increasing match-scoped sequence numbers | Complete; database uniqueness constraint and tests. |
| 5 | WebSocket fan-out to connected clients | Complete; local 50-client test receives events under 1 second. |
| 6 | Reconnection replay, ordering, duplicate/gap handling | Complete; replay and recovery tested. |
| 7 | One prediction per fan/innings/over with the required buckets | Complete; boundary and duplicate checks tested. |
| 8 | Locking and 10/3/0 leaderboard scoring | Complete; persisted score tests. |
| 9 | Match chat and five messages per ten seconds per user | Complete; rolling limit and persistence tested. |
| 10 | AI moderation blocks abusive messages with HTTP 422 | Complete with mocked provider tests; provider failure returns 503 without storing. |
| 11 | Asynchronous delivery commentary without feed blocking | Complete; Gemini output validation, fallback, and background persistence tested. |
| 12 | Database-grounded Ask the Match with explicit unavailable responses | Complete; supported/unsupported stored-data cases tested. |
| 13 | Responsive, accessible frontend with all requested panels and states | Complete; frontend tests, lint, type check, and production build pass. |
| 14 | Admin-only simulation API and UI | Complete; backend role checks tested and frontend wired. |
| 15 | Deployment configuration and operational documentation | Complete; PostgreSQL, secrets, CORS, frontend origins, migration, and single-process constraints documented. |

## Required API paths

All required HTTP endpoints and `WS /ws?matchId=<id>&since=<seq>` are
implemented. See [docs/API.md](./docs/API.md) for request/response shapes,
status codes, auth, and event formats.

## External-service and scaling caveats

- No Gemini key is committed or available in the local test environment.
  Moderation and Gemini-generated commentary are verified with mocks; the real
  provider integration still requires deployment credentials.
- PostgreSQL is the production database. The local automated suite uses SQLite;
  apply the migration against a provisioned PostgreSQL instance before release.
- Redis pub/sub, multi-replica simulator coordination, PWA/offline scorecards,
  push notifications, voice, and innings summaries are optional follow-on work.
  The current runtime is documented for one backend process.
