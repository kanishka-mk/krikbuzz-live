# Krikbuzz Live

A live cricket match centre with a simulated 10-over demo match.

**Live:** https://krikbuzz-live-ayyg.onrender.com

## Setup
1. `pip install -r requirements.txt`
2. Set the variables listed in `.env.example`
3. `uvicorn main:app --reload`
4. Open http://localhost:8000

Tests: `pip install pytest httpx` then `pytest`. Set `BASE_URL` to also test a running app.

## Test logins
| Role | Email | Password |
|---|---|---|
| Fan | test@example.com | test1234 |

## Feature status
| Feature | Status |
|---|---|
| Signup, login, fan/admin roles | Done. A user is made admin in the database |
| Live feed and scoreboard | Done |
| WebSocket with replay (`/ws?matchId=demo&since=`) | Done |
| Predictions and leaderboard | Done. API takes any over that has not started |
| Fan chat, rate limit, moderation | Done |
| AI commentary and Ask the match | Done. See limits below |
| Scaling across instances, innings summary, bonus | Not done |

## Known limits
- The demo match pauses after 10 minutes with no visitors (free database limit) and resumes on the next visit.
- The free server sleeps when idle, so the first load can take about a minute.
- AI writes commentary lines when the server starts; each ball picks one. They are not written ball by ball.
- Ask the match answers a fixed set of questions about the current innings.
- If the AI is unavailable, built-in commentary, keyword matching and a word list are used.
- The simulator is simplified: batters do not rotate strike.
- Login lasts 7 days, but the web page forgets it on reload.

## AI usage log
| Where | How AI was used |
|---|---|
| Code, tests, documents | Written with Claude (Anthropic); I added the files, deployed and tried the app |
| Debugging | Claude helped read Render logs (empty `SECRET_KEY`) |
| Inside the app | Google Gemini: commentary lines, choosing the fact for a question, chat moderation |
