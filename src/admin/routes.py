import secrets
import sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from src.admin.store import database, digest, password_hash
from src.core.schema import MAX_RECORDS, Entry
from src.jobs import queue
from src.jobs.routes import owner

router = APIRouter()


class User(BaseModel):
    login: str = Field(pattern=r"^[a-zA-Z0-9а-яА-ЯёЁ_.@+-]{2,80}$")
    password: str = Field(min_length=8, max_length=256)
    role: Literal["admin", "analyst"]


@router.post("/api/logout")
def logout(request: Request):
    queue.purge(owner=owner(request))
    with database() as db:
        db.execute(
            "DELETE FROM sessions WHERE digest=?",
            (digest(request.cookies.get("sid", "")),),
        )
    return True


@router.get("/api/admin/users")
def users():
    with database() as db:
        return [
            {"login": "admin", "role": "admin", "blocked": False},
            *[
                dict(row)
                for row in db.execute(
                    "SELECT login,role,blocked FROM users ORDER BY login"
                )
            ],
        ]


@router.post("/api/admin/users")
def create_user(user: User):
    login = user.login.casefold()
    if login in ("admin", "local"):
        raise HTTPException(400, "Логин зарезервирован.")
    salt = secrets.token_bytes(16)
    try:
        with database() as db:
            db.execute(
                "INSERT INTO users(login,role,salt,digest) VALUES(?,?,?,?)",
                (login, user.role, salt, password_hash(user.password, salt)),
            )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Этот логин занят.") from None
    return True


class Block(BaseModel):
    login: str
    blocked: bool


@router.post("/api/admin/block")
def block(change: Block, request: Request):
    if change.login in ("admin", request.state.user["login"]):
        raise HTTPException(400, "Эту учётную запись нельзя заблокировать.")
    with database() as db:
        if not db.execute(
            "UPDATE users SET blocked=? WHERE login=?", (change.blocked, change.login)
        ).rowcount:
            raise HTTPException(404, "Пользователь не найден.")
        db.execute("DELETE FROM sessions WHERE login=?", (change.login,))
    if change.blocked:
        queue.purge(login=change.login)
    return True


@router.get("/api/admin/audit")
def events(login: str = "", action: str = "", start: int = 0, end: int = 2**40):
    with database() as db:
        return [
            dict(row)
            for row in db.execute(
                """SELECT * FROM events
            WHERE (?='' OR login=?) AND (?='' OR action=?) AND created BETWEEN ? AND ?
            ORDER BY id DESC LIMIT 500""",
                (login, login, action, action, start, end),
            )
        ]


class Dictionary(BaseModel):
    locale: Literal["RU", "EN"]
    kind: Literal["name", "city", "street"]
    values: list[Entry] = Field(min_length=1, max_length=MAX_RECORDS)


@router.post("/api/admin/dictionaries")
def save_dictionary(data: Dictionary):
    with database() as db:
        db.execute(
            "INSERT OR REPLACE INTO dictionaries VALUES(?,?,?)",
            (data.locale, data.kind, "\n".join(dict.fromkeys(data.values))),
        )
    return True


@router.get("/api/dictionaries")
def dictionaries():
    with database() as db:
        return [
            {
                "locale": r["locale"],
                "kind": r["kind"],
                "values": r["content"].split("\n"),
            }
            for r in db.execute("SELECT * FROM dictionaries ORDER BY locale,kind")
        ]


@router.get("/api/history")
def history(request: Request):
    with database() as db:
        return [
            dict(row)
            for row in db.execute(
                """SELECT created, action, status, row_count FROM events
            WHERE login=? AND action IN ('Генерация','Обезличивание')
            ORDER BY id DESC LIMIT 500""",
                (request.state.user["login"],),
            )
        ]
