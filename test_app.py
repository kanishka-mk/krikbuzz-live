"""Unit tests always run. Contract tests run when BASE_URL is set, for example:
BASE_URL=https://your-app.onrender.com pytest
"""
import json
import os
import time

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql://unused")
os.environ.setdefault("SECRET_KEY", "test-only-key-" + "x" * 32)
from match import next_ball  # noqa: E402

BASE_URL = os.environ.get("BASE_URL")
live = pytest.mark.skipif(not BASE_URL, reason="set BASE_URL to test a running app")


def test_score_rules_over_many_balls():
    last = None
    for number in range(1, 2001):
        ball = next_ball(last)
        same_innings = last is not None and not last["innings_over"]
        before_runs = last["runs"] if same_innings else 0
        before_legal = last["legal_balls"] if same_innings else 0
        assert ball["seq"] == number
        assert ball["runs"] == before_runs + ball["scored"]
        assert ball["legal_balls"] == before_legal + (0 if ball["extra"] else 1)
        assert ball["wickets"] <= 10 and ball["legal_balls"] <= 60
        last = ball


@live
def test_health():
    import httpx
    assert httpx.get(BASE_URL + "/api/health", timeout=90).json() == {"status": "ok"}


@live
def test_signup_login_and_roles():
    import httpx
    user = {"email": f"t{time.time()}@example.com", "password": "secret12", "name": "Tester"}
    with httpx.Client(base_url=BASE_URL, timeout=90) as client:
        token = client.post("/api/auth/signup", json=user).json()["token"]
        assert client.post("/api/auth/login", json=user).status_code == 200
        headers = {"Authorization": "Bearer " + token}
        assert client.post("/api/matches/demo/simulate", headers=headers).status_code == 403
        assert client.post("/api/matches/demo/simulate").status_code == 401


@live
def test_websocket_replay_has_no_gaps():
    from websockets.sync.client import connect
    url = BASE_URL.replace("http", "ws", 1) + "/ws?matchId=demo&since=0"
    with connect(url, open_timeout=90) as socket:
        numbers = [json.loads(socket.recv(timeout=30))["seq"] for _ in range(20)]
    assert numbers == list(range(numbers[0], numbers[0] + 20))
