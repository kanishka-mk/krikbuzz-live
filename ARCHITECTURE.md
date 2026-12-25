# Architecture

```mermaid
flowchart LR
  Browser -->|HTTP| API[FastAPI on Render]
  Browser <-->|WebSocket| API
  Sim[Ball simulator] --> API
  API --> DB[(Postgres on Neon)]
  API --> AI[Gemini]
```

## Files
- `main.py`: signup, login, serves the page
- `match.py`: simulator, matches, balls, live WebSocket
- `predict.py`: predictions, scoring, leaderboard
- `ai.py`: commentary, Ask the match, chat
- `index.html`: the fan screen

## Data model
| Table | Columns |
|---|---|
| users | id, email (unique), name, password_hash, role |
| balls | seq (primary key), data (JSON: ball, running score, commentary) |
| predictions | user_id, match_no, innings, over_no, bucket, points. Key: first four |
| chat | id, user_id, name, text |

## How a reconnecting fan gets missed balls
The server adds the fan's queue first, then reads balls after `since` from the database and sends them in order, then sends live balls, skipping any already sent.

## How the AI is stopped from inventing numbers
Python calculates every answer. The AI only picks which answer was asked for, or none. Commentary lines containing digits are rejected.

## Trade-offs
- Each ball stores the running score: simple and fast to read, but repeats data.
- Only the latest 3000 balls are kept, to save space.
- Live clients and chat rate limits are held in memory, so only one server instance works.
- A new database connection per request: simple, but slower than a pool.
- Passwords use PBKDF2-SHA256 with a random salt.

## What breaks first at 100,000 fans
The single server: it holds every WebSocket and sends every ball itself. Next would be database connections. Fixes: several instances sharing balls through Redis pub/sub, a connection pool, and recent balls cached in memory.
