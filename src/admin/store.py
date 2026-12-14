import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from time import time

from src.core import config

DB = config.ROOT / "synth.db"


@contextmanager
def database():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    login TEXT PRIMARY KEY, role TEXT, salt BLOB, digest BLOB,
                    blocked INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    digest BLOB PRIMARY KEY, login TEXT, expires INTEGER
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, created INTEGER, login TEXT,
                    action TEXT, status INTEGER, row_count INTEGER
                );
                CREATE TABLE IF NOT EXISTS dictionaries (
                    locale TEXT, kind TEXT, content TEXT, PRIMARY KEY(locale,kind)
                );
            """)
            yield db
    finally:
        db.close()


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def authenticate(login, password):
    if not config.PASSWORD:
        return None
    with database() as db:
        if login == "admin":
            if not secrets.compare_digest(password.encode(), config.PASSWORD.encode()):
                return None
        else:
            row = db.execute(
                "SELECT * FROM users WHERE login=? AND blocked=0", (login,)
            ).fetchone()
            if not row or not secrets.compare_digest(
                password_hash(password, row["salt"]), row["digest"]
            ):
                return None
        token = secrets.token_hex(32)
        db.execute("DELETE FROM sessions WHERE expires<=?", (int(time()),))
        db.execute(
            "INSERT INTO sessions VALUES (?,?,?)",
            (digest(token), login, int(time()) + 28800),
        )
        return token


def digest(token):
    # Rotate session keys on restart or admin password change.
    return hashlib.sha256(SESSION_KEY + token.encode()).digest()


SESSION_KEY = secrets.token_bytes(32)


def current(token):
    if not config.PASSWORD:
        return {"login": "local", "role": "analyst"}
    if not token:
        return None
    with database() as db:
        row = db.execute(
            """SELECT s.login, u.role FROM sessions AS s LEFT JOIN users u ON u.login=s.login
                         WHERE s.digest=? AND s.expires>? AND (s.login='admin' OR u.blocked=0)""",
            (digest(token), int(time())),
        ).fetchone()
        if row:
            return {"login": row["login"], "role": row["role"] or "admin"}
    return None


def audit(login, action, status, row_count=None):
    with database() as db:
        db.execute(
            "INSERT INTO events(created,login,action,status,row_count) VALUES(?,?,?,?,?)",
            (int(time()), login, action, status, row_count),
        )
