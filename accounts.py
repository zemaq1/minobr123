"""Local accounts. One SQLite database per Windows profile, outside the application."""
from contextlib import closing
from hashlib import sha256, scrypt
from http.cookies import SimpleCookie, CookieError
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
import time
import unicodedata

DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MinobrAssistant"
DB = DATA / "accounts.sqlite3"
LIFETIME = 8 * 3600
AUTH_LOCK = Lock()
COOKIE = "minobr_session"


def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB)) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                login TEXT PRIMARY KEY, display TEXT NOT NULL, salt BLOB NOT NULL,
                digest BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token BLOB PRIMARY KEY, login TEXT NOT NULL, expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS attempts (
                login TEXT PRIMARY KEY, count INTEGER NOT NULL, since INTEGER NOT NULL
            );
        """)


def cookie_digest(header):
    cookies = SimpleCookie()
    try:
        cookies.load(header or "")
    except CookieError:
        return None
    if COOKIE not in cookies:
        return None
    return sha256(cookies[COOKIE].value.encode()).digest()


def current(token):
    if not token:
        return None
    with closing(sqlite3.connect(DB)) as db:
        row = db.execute("""SELECT display FROM users JOIN sessions USING(login)
                            WHERE token=? AND expires>?""", (token, time.time())).fetchone()
        return row[0] if row else None


def logout(token):
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("DELETE FROM sessions WHERE token=?", (token,))


def authenticate(data, register, old_token):
    if not isinstance(data, dict):
        raise ValueError("Введите логин и пароль.")
    display, password = data.get("login"), data.get("password")
    if not isinstance(display, str) or not isinstance(password, str):
        raise ValueError("Введите логин и пароль.")
    display = unicodedata.normalize("NFC", display.strip())
    if not re.fullmatch(r"[а-яА-ЯёЁa-zA-Z0-9._-]{3,32}", display):
        raise ValueError("Логин должен содержать от 3 до 32 букв, цифр, точек, дефисов или подчёркиваний.")
    if not 12 <= len(password) <= 128 or not password.strip():
        raise ValueError("Введите пароль длиной от 12 до 128 символов.")
    login = display.casefold()
    now = int(time.time())
    with AUTH_LOCK, closing(sqlite3.connect(DB, timeout=10)) as db, db:
        db.execute("DELETE FROM attempts WHERE since <= ?", (now - 300,))
        db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
        attempts = db.execute("SELECT count FROM attempts WHERE login=?", (login,)).fetchone()
        if attempts and attempts[0] >= 5 and not register:
            return 429, "Слишком много попыток. Повторите вход через 5 минут."
        user = db.execute("SELECT salt,digest FROM users WHERE login=?", (login,)).fetchone()
        if register and user:
            return 409, "Логин уже занят. Выберите другой или войдите в аккаунт."
        salt = user[0] if user else secrets.token_bytes(16)
        digest = scrypt(password.encode(), salt=salt, n=32768, r=8, p=3,
                        maxmem=64*1024*1024, dklen=32)
        if register:
            db.execute("INSERT INTO users VALUES (?,?,?,?)", (login, display, salt, digest))
        elif not user or not hmac.compare_digest(user[1], digest):
            db.execute("""INSERT INTO attempts VALUES (?,1,?)
                          ON CONFLICT(login) DO UPDATE SET count=count+1""", (login, now))
            return 401, "Неверный логин или пароль."
        db.execute("DELETE FROM attempts WHERE login=?", (login,))
        db.execute("DELETE FROM sessions WHERE token=?", (old_token,))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?,?,?)",
                   (sha256(token.encode()).digest(), login, now + LIFETIME))
        return 200, token
