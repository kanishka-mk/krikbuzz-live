import jwt
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

import match

router = APIRouter()
BUCKETS = ["0-5", "6-10", "11+"]

with match.get_db() as db:
    db.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            user_id INT NOT NULL,
            match_no INT NOT NULL,
            innings INT NOT NULL,
            over_no INT NOT NULL,
            bucket TEXT NOT NULL,
            points INT NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, match_no, innings, over_no)
        )
    """)


class Prediction(BaseModel):
    innings: int
    over: int
    bucket: str


def current_user(authorization):
    try:
        token = authorization.removeprefix("Bearer ")
        return int(jwt.decode(token, match.SECRET_KEY, algorithms=["HS256"])["sub"])
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Please log in")


def score_over(db, ball):
    """Runs after every ball. When an over ends, give points."""
    over_done = ball["extra"] is None and ball["legal_balls"] % 6 == 0
    if not (over_done or ball["innings_over"]):
        return
    key = (ball["match_no"], ball["innings"], ball["over"])
    runs = db.execute(
        """SELECT SUM((data->>'scored')::int) FROM balls
           WHERE (data->>'match_no')::int = %s AND (data->>'innings')::int = %s
           AND (data->>'over')::int = %s""",
        key,
    ).fetchone()[0]
    right = 0 if runs <= 5 else 1 if runs <= 10 else 2
    for i, bucket in enumerate(BUCKETS):
        points = 10 if i == right else 3 if abs(i - right) == 1 else 0
        db.execute(
            "UPDATE predictions SET points = %s WHERE match_no = %s AND innings = %s "
            "AND over_no = %s AND bucket = %s",
            (points, *key, bucket),
        )


match.after_ball.append(score_over)


@router.post("/api/matches/{match_id}/predictions")
async def predict(match_id: str, data: Prediction, authorization: str = Header("")):
    match.check_match(match_id)
    user_id = current_user(authorization)
    if data.innings not in (1, 2) or not 1 <= data.over <= match.OVERS or data.bucket not in BUCKETS:
        raise HTTPException(400, "Invalid innings, over or bucket")

    async with match.lock:  # no ball can be bowled while we check and save
        last = match.last_ball()
        match_no, started = 1, (1, 0)  # (innings, over) that has already started
        if last and last["innings_over"] and last["innings"] == 2:
            match_no = last["match_no"] + 1  # guesses are now for the next match
        elif last:
            match_no, started = last["match_no"], (last["innings"], last["over"])
            if last["innings_over"]:
                started = (last["innings"], match.OVERS)
        if (data.innings, data.over) <= started:
            raise HTTPException(409, "Predictions for this over are locked")
        with match.get_db() as db:
            added = db.execute(
                "INSERT INTO predictions (user_id, match_no, innings, over_no, bucket) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (user_id, match_no, data.innings, data.over, data.bucket),
            ).rowcount
    if not added:
        raise HTTPException(409, "You have already predicted this over")
    return {"match_no": match_no, "innings": data.innings, "over": data.over, "bucket": data.bucket}


@router.get("/api/matches/{match_id}/leaderboard")
def leaderboard(match_id: str):
    match.check_match(match_id)
    with match.get_db() as db:
        rows = db.execute("""
            SELECT u.name, SUM(p.points) FROM predictions p JOIN users u ON u.id = p.user_id
            GROUP BY u.id, u.name ORDER BY SUM(p.points) DESC, u.name LIMIT 50
        """).fetchall()
    return {"leaderboard": [{"rank": i + 1, "name": n, "points": p} for i, (n, p) in enumerate(rows)]}
