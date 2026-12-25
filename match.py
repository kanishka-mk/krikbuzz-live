import asyncio
import os
import random
import time
from contextlib import asynccontextmanager

import jwt
import psycopg
from fastapi import APIRouter, Header, HTTPException, WebSocket, WebSocketDisconnect
from psycopg.types.json import Jsonb

DATABASE_URL = os.environ["DATABASE_URL"]
SECRET_KEY = os.environ["SECRET_KEY"]
BALL_SECONDS = 2.5
OVERS = 10
IDLE_SECONDS = 600  # pause when unused, to stay within the free database limit

router = APIRouter()
clients = set()  # one queue for each connected fan
lock = asyncio.Lock()  # only one ball can be bowled at a time
after_ball = []  # extra jobs to run after every ball
last_used = time.time()


def get_db():
    return psycopg.connect(DATABASE_URL)


def balls_after(seq):
    with get_db() as db:
        rows = db.execute("SELECT data FROM balls WHERE seq > %s ORDER BY seq", (seq,)).fetchall()
    return [row[0] for row in rows]


def last_ball():
    with get_db() as db:
        row = db.execute("SELECT data FROM balls ORDER BY seq DESC LIMIT 1").fetchone()
    return row[0] if row else None


def next_ball(last):
    """Make the next ball, using the score stored in the last ball."""
    if last is None:
        match_no, innings, runs, wickets, legal, target = 1, 1, 0, 0, 0, None
    elif last["innings_over"] and last["innings"] == 2:
        match_no, innings, runs, wickets, legal, target = last["match_no"] + 1, 1, 0, 0, 0, None
    elif last["innings_over"]:
        match_no, innings, runs, wickets, legal, target = last["match_no"], 2, 0, 0, 0, last["runs"] + 1
    else:
        match_no, innings, target = last["match_no"], last["innings"], last["target"]
        runs, wickets, legal = last["runs"], last["wickets"], last["legal_balls"]

    outcome = random.choices(
        ["0", "1", "2", "3", "4", "6", "W", "wide", "noball"],
        weights=[30, 35, 10, 2, 11, 5, 5, 1.5, 0.5],
    )[0]
    extra = outcome if outcome in ("wide", "noball") else None
    wicket = outcome == "W"
    scored = 1 if extra else 0 if wicket else int(outcome)

    over, ball = legal // 6 + 1, legal % 6 + 1
    striker = f"Batter {wickets + 1}"
    runs += scored
    wickets += wicket
    if not extra:  # wides and no-balls are not legal balls
        legal += 1
    done = wickets == 10 or legal == OVERS * 6 or (target is not None and runs >= target)

    return {
        "type": "ball",
        "seq": last["seq"] + 1 if last else 1,
        "match_no": match_no, "innings": innings, "over": over, "ball": ball,
        "batter": striker, "bowler": f"Bowler {(over - 1) % 5 + 1}",
        "scored": scored, "extra": extra, "wicket": wicket,
        "runs": runs, "wickets": wickets, "legal_balls": legal,
        "overs": f"{legal // 6}.{legal % 6}",
        "run_rate": round(runs * 6 / legal, 2) if legal else 0,
        "target": target, "innings_over": done,
    }


def save_new_ball():
    ball = next_ball(last_ball())
    with get_db() as db:
        db.execute("INSERT INTO balls (seq, data) VALUES (%s, %s)", (ball["seq"], Jsonb(ball)))
        for job in after_ball:
            job(db, ball)
        db.execute("DELETE FROM balls WHERE seq <= %s", (ball["seq"] - 3000,))  # save space
    return ball


async def bowl():
    async with lock:
        ball = await asyncio.to_thread(save_new_ball)
        for queue in clients:
            queue.put_nowait(ball)
    return ball


async def simulator():
    while True:
        try:
            if clients or time.time() - last_used < IDLE_SECONDS:
                await bowl()
        except Exception as error:
            print("Simulator error:", error)
        await asyncio.sleep(BALL_SECONDS)


@asynccontextmanager
async def lifespan(app):
    with get_db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS balls (seq BIGINT PRIMARY KEY, data JSONB NOT NULL)")
    task = asyncio.create_task(simulator())
    yield
    task.cancel()


def mark_used():
    global last_used
    last_used = time.time()


def check_match(match_id):
    mark_used()
    if match_id != "demo":
        raise HTTPException(404, "Match not found")


@router.get("/api/matches")
def matches():
    mark_used()
    return [{"id": "demo", "name": "Demo Match", "status": "live", "score": last_ball()}]


@router.get("/api/matches/{match_id}/balls")
def get_balls(match_id: str, since: int = 0):
    check_match(match_id)
    return {"balls": balls_after(since)}


@router.post("/api/matches/{match_id}/simulate")
async def simulate(match_id: str, authorization: str = Header("")):
    check_match(match_id)
    try:
        token = authorization.removeprefix("Bearer ")
        user_id = int(jwt.decode(token, SECRET_KEY, algorithms=["HS256"])["sub"])
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Please log in")
    with get_db() as db:
        row = db.execute("SELECT role FROM users WHERE id = %s", (user_id,)).fetchone()
    if row is None or row[0] != "admin":
        raise HTTPException(403, "Admins only")
    return await bowl()


@router.websocket("/ws")
async def live(socket: WebSocket, matchId: str = "demo", since: int | None = None):
    await socket.accept()
    mark_used()
    if matchId != "demo":
        await socket.close(code=1008)
        return
    queue = asyncio.Queue()
    clients.add(queue)  # join first, so no new ball is lost while we read old ones
    try:
        sent = 0
        if since is not None:
            sent = since
            for ball in await asyncio.to_thread(balls_after, since):
                await socket.send_json(ball)
                sent = ball["seq"]
        while True:
            ball = await queue.get()
            if ball["seq"] > sent:  # skip a ball that was already sent
                await socket.send_json(ball)
                sent = ball["seq"]
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(queue)
