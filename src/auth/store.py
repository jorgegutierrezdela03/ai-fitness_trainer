"""Users and login sessions in the same SQLite file as the routine history.

Passwords are stored as scrypt hashes and login tokens as SHA-256 hashes, so a copy of the
database does not reveal either. Registration always creates a normal user: admins are only
created or promoted from the command line (`python -m auth.cli`).
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from history.store import connect

Role = Literal["user", "admin"]
SESSION_DAYS = 30
MIN_PASSWORD_LENGTH = 8
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# scrypt cost: about 50 ms and 16 MB per hash, enough to slow down guessing.
SCRYPT = {"n": 2**14, "r": 8, "p": 1}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);
"""


class AuthError(ValueError):
    """Invalid registration data or a duplicate account."""


@dataclass(frozen=True)
class User:
    id: str
    email: str
    role: Role


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, salt, digest = stored.split("$")
    candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **SCRYPT)
    return hmac.compare_digest(candidate.hex(), digest)


# Compared against when the email does not exist, so both cases take the same time.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class UserStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return connect(self.path, SCHEMA)

    @staticmethod
    def _user(row: sqlite3.Row) -> User:
        return User(id=row["id"], email=row["email"], role=row["role"])

    def create_user(self, email: str, password: str, role: Role = "user") -> User:
        email = normalize_email(email)
        if not EMAIL_PATTERN.match(email):
            raise AuthError("El email no es válido.")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise AuthError(f"La contraseña necesita al menos {MIN_PASSWORD_LENGTH} caracteres.")
        user = User(id=uuid.uuid4().hex, email=email, role=role)
        try:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO users VALUES (?, ?, ?, ?, ?)",
                    (
                        user.id,
                        email,
                        hash_password(password),
                        role,
                        datetime.now(UTC).isoformat(),
                    ),
                )
        except sqlite3.IntegrityError as error:
            raise AuthError("Ya existe una cuenta con ese email.") from error
        return user

    def by_email(self, email: str) -> User | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE email = ?", (normalize_email(email),)
            ).fetchone()
        return self._user(row) if row else None

    def authenticate(self, email: str, password: str) -> User | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE email = ?", (normalize_email(email),)
            ).fetchone()
        valid = verify_password(password, row["password_hash"] if row else _DUMMY_HASH)
        return self._user(row) if row and valid else None

    def set_role(self, email: str, role: Role) -> User | None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE users SET role = ? WHERE email = ?", (role, normalize_email(email))
            )
        return self.by_email(email)

    def start_session(self, user: User, now: datetime | None = None) -> str:
        token = secrets.token_urlsafe(32)
        expires_at = (now or datetime.now(UTC)) + timedelta(days=SESSION_DAYS)
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO auth_sessions VALUES (?, ?, ?)",
                (_token_hash(token), user.id, expires_at.isoformat()),
            )
        return token

    def user_for_token(self, token: str, now: datetime | None = None) -> User | None:
        now = now or datetime.now(UTC)
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM auth_sessions WHERE expires_at <= ?", (now.isoformat(),)
            )
            row = connection.execute(
                "SELECT users.* FROM auth_sessions JOIN users ON users.id = auth_sessions.user_id "
                "WHERE token_hash = ?",
                (_token_hash(token),),
            ).fetchone()
        return self._user(row) if row else None

    def end_session(self, token: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM auth_sessions WHERE token_hash = ?", (_token_hash(token),)
            )
