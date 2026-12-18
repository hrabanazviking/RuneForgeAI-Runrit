"""Hashed-token session store for Rúnrit.

Sessions live in the same SQLite database file as the accounts store
(the caller passes the path in). Only the SHA-256 hex digest of a
session token is ever stored; the raw token exists only in the return
value of :meth:`SessionStore.create` and in the client's cookie.

All times are UTC ISO-8601 strings with timezone information.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    user_agent TEXT DEFAULT '',
    last_used_at TEXT
)
"""

_SHORT_SESSION = timedelta(hours=12)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class Session:
    account_id: int
    created_at: str
    expires_at: str
    user_agent: str


@dataclass
class SessionInfo:
    """A session as shown in My Account — never any token material."""

    created_at: str
    expires_at: str
    user_agent: str


class SessionStore:
    """Session store backed by a table in the shared accounts.db file."""

    def __init__(self, db_path, session_days: int = 30):
        self.db_path = str(db_path)
        self.session_days = session_days
        parent = os.path.dirname(os.path.abspath(self.db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with self._connect() as conn:
            conn.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def create(self, account_id: int, user_agent: str = "", remember: bool = True) -> str:
        token = secrets.token_urlsafe(32)
        token_hash = _hash_token(token)
        now = _now()
        if remember:
            expires = now + timedelta(days=self.session_days)
        else:
            expires = now + _SHORT_SESSION
        with self._connect() as conn:
            conn.execute(_SCHEMA)
            conn.execute(
                "INSERT INTO sessions "
                "(token_hash, account_id, created_at, expires_at, user_agent, last_used_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (token_hash, account_id, _iso(now), _iso(expires), user_agent or "", _iso(now)),
            )
        return token

    def validate(self, token) -> Session | None:
        if not token:
            return None
        token_hash = _hash_token(token)
        now = _now()
        with self._connect() as conn:
            conn.execute(_SCHEMA)
            row = conn.execute(
                "SELECT account_id, created_at, expires_at, user_agent "
                "FROM sessions WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            expires = datetime.fromisoformat(row["expires_at"])
            if expires <= now:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                return None
            conn.execute(
                "UPDATE sessions SET last_used_at = ? WHERE token_hash = ?",
                (_iso(now), token_hash),
            )
            return Session(
                account_id=row["account_id"],
                created_at=row["created_at"],
                expires_at=row["expires_at"],
                user_agent=row["user_agent"] or "",
            )

    def revoke(self, token) -> bool:
        if not token:
            return False
        token_hash = _hash_token(token)
        with self._connect() as conn:
            conn.execute(_SCHEMA)
            cursor = conn.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (token_hash,)
            )
            return cursor.rowcount > 0

    def revoke_all(self, account_id: int) -> int:
        with self._connect() as conn:
            conn.execute(_SCHEMA)
            cursor = conn.execute(
                "DELETE FROM sessions WHERE account_id = ?", (account_id,)
            )
            return cursor.rowcount

    def list_for_account(self, account_id: int) -> list[SessionInfo]:
        now = _now()
        with self._connect() as conn:
            conn.execute(_SCHEMA)
            # Prune expired rows on read (for this account).
            rows = conn.execute(
                "SELECT token_hash, expires_at FROM sessions WHERE account_id = ?",
                (account_id,),
            ).fetchall()
            for row in rows:
                if datetime.fromisoformat(row["expires_at"]) <= now:
                    conn.execute(
                        "DELETE FROM sessions WHERE token_hash = ?",
                        (row["token_hash"],),
                    )
            rows = conn.execute(
                "SELECT created_at, expires_at, user_agent FROM sessions "
                "WHERE account_id = ? ORDER BY created_at DESC, rowid DESC",
                (account_id,),
            ).fetchall()
            return [
                SessionInfo(
                    created_at=row["created_at"],
                    expires_at=row["expires_at"],
                    user_agent=row["user_agent"] or "",
                )
                for row in rows
            ]
