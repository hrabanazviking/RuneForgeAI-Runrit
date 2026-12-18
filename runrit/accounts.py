"""Accounts for Rúnrit: hall-name + password only.

No email, no external identity, and no default credentials anywhere.
The first account is created through the founding flow, which is
recorded in hall_meta as the hall's version zero.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import pathlib
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_SALT_BYTES = 16

_HALL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")


class FoundingError(Exception):
    """Raised when founding is attempted but the hall already has accounts."""


class DuplicateName(Exception):
    """Raised when a hall-name is already taken (case-insensitively)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def _validate_hall_name(hall_name) -> None:
    if not isinstance(hall_name, str) or not (2 <= len(hall_name) <= 32):
        raise ValueError("Hall-name must be between 2 and 32 characters long.")
    if not _HALL_NAME_RE.match(hall_name):
        raise ValueError(
            "Hall-name must start with a letter or number and may then "
            "contain only letters, numbers, '_', '.' and '-'."
        )


def _validate_password(password) -> None:
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    dk = hashlib.scrypt(
        pw.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
        maxmem=_SCRYPT_MAXMEM,
    )
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N,
        _SCRYPT_R,
        _SCRYPT_P,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(dk).decode("ascii"),
    )


def verify_password(pw, stored) -> bool:
    """Check *pw* against a stored hash; malformed hashes return False."""
    try:
        if not isinstance(pw, str) or not isinstance(stored, str):
            return False
        parts = stored.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        expected = base64.b64decode(parts[5], validate=True)
        if not salt or not expected:
            return False
        dk = hashlib.scrypt(
            pw.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
            maxmem=_SCRYPT_MAXMEM,
        )
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


@dataclass
class Account:
    id: int
    hall_name: str
    display_name: str
    kind: str
    is_warden: bool
    must_change: bool
    closed: bool
    created_at: str
    last_seen_at: str | None


@dataclass
class AuthResult:
    status: str  # 'ok' | 'unknown_name' | 'wrong_password' | 'locked' | 'closed'
    account: Account | None = None
    locked_until: str | None = None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
    id INTEGER PRIMARY KEY,
    hall_name TEXT UNIQUE COLLATE NOCASE,
    display_name TEXT,
    pw_hash TEXT,
    kind TEXT,
    is_warden INTEGER,
    must_change INTEGER,
    closed INTEGER DEFAULT 0,
    created_at TEXT,
    last_seen_at TEXT
);
CREATE TABLE IF NOT EXISTS hall_meta(
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS login_failures(
    hall_name TEXT PRIMARY KEY,
    count INTEGER,
    locked_until TEXT
);
"""


def _row_to_account(row) -> Account:
    return Account(
        id=row["id"],
        hall_name=row["hall_name"],
        display_name=row["display_name"] if row["display_name"] is not None else row["hall_name"],
        kind=row["kind"],
        is_warden=bool(row["is_warden"]),
        must_change=bool(row["must_change"]),
        closed=bool(row["closed"]),
        created_at=row["created_at"],
        last_seen_at=row["last_seen_at"],
    )


class AccountStore:
    def __init__(self, db_path):
        self.db_path = pathlib.Path(db_path)
        if self.db_path.parent and str(self.db_path.parent) not in ("", "."):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def count_accounts(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM accounts").fetchone()
            return int(row["n"])

    # -- creation -----------------------------------------------------
    def _insert_account(self, hall_name, password, *, kind, is_warden, must_change, display_name) -> Account:
        _validate_hall_name(hall_name)
        _validate_password(password)
        if self.get_by_name(hall_name) is not None:
            raise DuplicateName(
                f"The hall-name '{hall_name}' is already taken — choose another name."
            )
        now = _now_iso()
        pw_hash = hash_password(password)
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO accounts(hall_name, display_name, pw_hash, kind, is_warden, must_change, closed, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)",
                    (hall_name, display_name if display_name is not None else hall_name, pw_hash, kind, 1 if is_warden else 0, 1 if must_change else 0, now, now),
                )
                account_id = cur.lastrowid
        except sqlite3.IntegrityError as exc:
            raise DuplicateName(
                f"The hall-name '{hall_name}' is already taken — choose another name."
            ) from exc
        return self.get_by_id(account_id)

    def founding(self, hall_name, password) -> Account:
        if self.count_accounts() > 0:
            raise FoundingError(
                "The hall has already been founded — founding can only "
                "create the very first account."
            )
        account = self._insert_account(
            hall_name, password, kind="person", is_warden=True, must_change=False, display_name=None
        )
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO hall_meta(key, value) VALUES ('founded_at', ?)", (_now_iso(),))
            conn.execute("INSERT OR REPLACE INTO hall_meta(key, value) VALUES ('founder', ?)", (account.hall_name,))
            conn.execute("INSERT OR REPLACE INTO hall_meta(key, value) VALUES ('hall_version', ?)", ('0',))
        return account

    def create_person(self, hall_name, password, *, is_warden=False, must_change=False, display_name=None) -> Account:
        return self._insert_account(
            hall_name, password, kind="person", is_warden=is_warden, must_change=must_change, display_name=display_name
        )

    # -- lookup -------------------------------------------------------
    def get_by_name(self, hall_name) -> Account | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE hall_name = ? COLLATE NOCASE", (hall_name,)).fetchone()
            return _row_to_account(row) if row is not None else None

    def get_by_id(self, account_id) -> Account | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
            return _row_to_account(row) if row is not None else None

    def list_people(self) -> list[Account]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM accounts WHERE kind = 'person' ORDER BY hall_name COLLATE NOCASE").fetchall()
            return [_row_to_account(r) for r in rows]

    # -- authentication -----------------------------------------------
    def authenticate(self, hall_name, password, *, threshold, lockout_minutes) -> AuthResult:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE hall_name = ? COLLATE NOCASE", (hall_name,)).fetchone()
            if row is None:
                return AuthResult(status="unknown_name", account=None, locked_until=None)
            account = _row_to_account(row)
            if account.closed:
                return AuthResult(status="closed", account=account, locked_until=None)
            canonical = row["hall_name"]
            fail = conn.execute("SELECT * FROM login_failures WHERE hall_name = ? COLLATE NOCASE", (canonical,)).fetchone()
            now = _now()
            fail_count = 0
            if fail is not None:
                locked_until = fail["locked_until"]
                if locked_until:
                    try:
                        locked_dt = datetime.fromisoformat(locked_until)
                    except ValueError:
                        locked_dt = None
                    if locked_dt is not None and locked_dt > now:
                        return AuthResult(status="locked", account=account, locked_until=locked_until)
                    # An expired lock no longer counts against the caller.
                    fail_count = 0
                else:
                    fail_count = int(fail["count"] or 0)
            if verify_password(password, row["pw_hash"]):
                conn.execute("DELETE FROM login_failures WHERE hall_name = ? COLLATE NOCASE", (canonical,))
                conn.execute("UPDATE accounts SET last_seen_at = ? WHERE id = ?", (_now_iso(), account.id))
                return AuthResult(status="ok", account=_row_to_account(conn.execute("SELECT * FROM accounts WHERE id = ?", (account.id,)).fetchone()), locked_until=None)
            fail_count += 1
            if fail_count >= int(threshold):
                locked_until = (now + timedelta(minutes=int(lockout_minutes))).isoformat()
                conn.execute("INSERT OR REPLACE INTO login_failures(hall_name, count, locked_until) VALUES (?, ?, ?)", (canonical, fail_count, locked_until))
                return AuthResult(status="locked", account=account, locked_until=locked_until)
            conn.execute("INSERT OR REPLACE INTO login_failures(hall_name, count, locked_until) VALUES (?, ?, NULL)", (canonical, fail_count))
            return AuthResult(status="wrong_password", account=account, locked_until=None)

    # -- account maintenance ------------------------------------------
    def _stored_hash(self, account_id):
        with self._connect() as conn:
            row = conn.execute("SELECT pw_hash FROM accounts WHERE id = ?", (account_id,)).fetchone()
            return row["pw_hash"] if row is not None else None

    def change_password(self, account_id, current_pw, new_pw) -> bool:
        stored = self._stored_hash(account_id)
        if stored is None or not verify_password(current_pw, stored):
            return False
        self.set_password(account_id, new_pw)
        return True

    def set_password(self, account_id, new_pw, *, must_change=False) -> None:
        _validate_password(new_pw)
        with self._connect() as conn:
            conn.execute("UPDATE accounts SET pw_hash = ?, must_change = ? WHERE id = ?", (hash_password(new_pw), 1 if must_change else 0, account_id))

    def update_display_name(self, account_id, display_name) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE accounts SET display_name = ? WHERE id = ?", (display_name, account_id))

    def close_account(self, account_id) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE accounts SET closed = 1 WHERE id = ?", (account_id,))

    def touch_last_seen(self, account_id) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE accounts SET last_seen_at = ? WHERE id = ?", (_now_iso(), account_id))
