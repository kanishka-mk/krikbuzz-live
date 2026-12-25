import hashlib
import os
from datetime import datetime, timedelta, timezone

import jwt
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from match import lifespan, router
from predict import router as predict_router
from ai import router as ai_router

DATABASE_URL = os.environ["DATABASE_URL"]
SECRET_KEY = os.environ["SECRET_KEY"]

app = FastAPI(lifespan=lifespan)
app.include_router(router)
app.include_router(predict_router)
app.include_router(ai_router)


def get_db():
    return psycopg.connect(DATABASE_URL)


# Create the users table if it does not exist yet
with get_db() as db:
    db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'fan'
        )
    """)


class Signup(BaseModel):
    email: str
    password: str
    name: str


class Login(BaseModel):
    email: str
    password: str


def hash_password(password, salt):
    hashed = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return salt.hex() + ":" + hashed.hex()


def check_password(password, stored):
    salt = bytes.fromhex(stored.split(":")[0])
    return hash_password(password, salt) == stored


def make_reply(user_id, email, name, role):
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    token = jwt.encode({"sub": str(user_id), "exp": expires}, SECRET_KEY, algorithm="HS256")
    user = {"id": user_id, "email": email, "name": name, "role": role}
    return {"token": token, "user": user}


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/signup")
def signup(data: Signup):
    email = data.email.strip().lower()
    if "@" not in email or len(data.password) < 6 or not data.name.strip():
        raise HTTPException(400, "Enter a valid email, a name and a password of 6+ characters")
    password_hash = hash_password(data.password, os.urandom(16))
    try:
        with get_db() as db:
            row = db.execute(
                "INSERT INTO users (email, name, password_hash) VALUES (%s, %s, %s) RETURNING id, role",
                (email, data.name.strip(), password_hash),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "This email is already registered")
    return make_reply(row[0], email, data.name.strip(), row[1])


@app.post("/api/auth/login")
def login(data: Login):
    email = data.email.strip().lower()
    with get_db() as db:
        row = db.execute(
            "SELECT id, name, password_hash, role FROM users WHERE email = %s", (email,)
        ).fetchone()
    if row is None or not check_password(data.password, row[2]):
        raise HTTPException(401, "Wrong email or password")
    return make_reply(row[0], email, row[1], row[3])
