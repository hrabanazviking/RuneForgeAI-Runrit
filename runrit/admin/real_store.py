"""RealStore: the WS-10 AccountStore protocol over the real stores.

People live in WS-1's real account store (runrit.accounts.AccountStore,
SQLite): reads go through its API (get_by_name / list_people, with the
stored password hash read back through its _stored_hash helper, since
WS-1's public Account record deliberately omits the hash). Writes go
to the same SQLite database in WS-1's own schema, preserving the
admin layer's password_hash string verbatim - WS-1's create/set
password API hashes a *plaintext* password with scrypt, so it cannot
carry an already-hashed value, and the admin service's hash is its
own (see runrit.admin.service.hash_secret). The hash is opaque to
both layers; each verifies only its own.

Agent seats live in WS-9's SeatRegistry (JSON-persisted beside the
database): admin seat names map to registry seat names, keeper is
the keeper person's hall name (both keeper_id and keeper_name),
Reach.granted-only maps to vocab reach "granted" and whole-store
to "store".

Pass-runes: WS-9's RuneRegistry is the persistence container (its
JSON file beside the database). A RuneRegistry record cannot carry
an admin PassRune natively - the registry cuts its own secrets and
stores scrypt hashes of them, while the warden service cuts its own
secrets and stores its own hash - so each admin rune is stored as a
registry record carrying the admin fields alongside inert registry
salt/hash placeholders; the registry's verify() therefore never
matches an admin rune, and all admin verification stays in
WardenService.verify_pass_rune, exactly as with the fixture store.
Only hashes and prefixes are ever stored - never a secret.

Sessions, hall settings and deeds have no WS-1/WS-9 counterpart in
the warden register's shape (WS-1's SessionStore is a hashed-token
store keyed by account id, with no subject/revoked register), so
they persist in adapter-owned tables (admin_sessions,
admin_settings, admin_deeds) in the same SQLite database file.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
from datetime import datetime, timezone

from runrit.accounts import AccountStore as WS1AccountStore
from runrit.agentweb import vocab
from runrit.agentweb.runes import RuneRegistry
from runrit.agentweb.seats import SeatRegistry

from .contracts import (AgentSeat, DeedEntry, HallSettings, Kind,
                        PassRune, Person, Reach, SessionRecord)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_sessions(
    session_id TEXT PRIMARY KEY, subject TEXT, kind TEXT,
    device_words TEXT, started_at TEXT, last_seen_at TEXT,
    revoked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS admin_settings(
    id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT);
CREATE TABLE IF NOT EXISTS admin_deeds(
    id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, deed TEXT,
    subject TEXT, detail TEXT, at TEXT);
"""

_REACH_TO_VOCAB = {Reach.GRANTED_ONLY: vocab.REACH_GRANTED,
                   Reach.WHOLE_STORE: vocab.REACH_STORE}
_REACH_FROM_VOCAB = {vocab.REACH_STORE: Reach.WHOLE_STORE}


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt):
    return dt.isoformat() if isinstance(dt, datetime) else dt


class RealStore:
    """WS-10 AccountStore protocol over WS-1 + WS-9 real stores."""

    def __init__(self, db_path, seats_path=None, runes_path=None):
        p = str(db_path)
        if os.path.isdir(p) or not p.endswith((".db", ".sqlite", ".sqlite3")):
            os.makedirs(p, exist_ok=True)
            p = os.path.join(p, "accounts.db")
        self.db_path = p
        base = os.path.dirname(os.path.abspath(p))
        self.accounts = WS1AccountStore(p)
        self.seats = SeatRegistry(path=seats_path or os.path.join(base, "agentweb-seats.json"))
        self.runes = RuneRegistry(path=runes_path or os.path.join(base, "agentweb-runes.json"))
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # -- people (WS-1 AccountStore) -------------------------------------
    def _person_from_account(self, acct):
        pw_hash = self.accounts._stored_hash(acct.id) or ""
        return Person(
            hall_name=acct.hall_name, display_name=acct.display_name,
            password_hash=pw_hash, is_warden=acct.is_warden,
            must_change_password=acct.must_change, closed=acct.closed,
            created_at=_parse_dt(acct.created_at) or datetime.now(timezone.utc),
            last_seen_at=_parse_dt(acct.last_seen_at))

    def get_person(self, hall_name):
        acct = self.accounts.get_by_name(hall_name)
        return self._person_from_account(acct) if acct is not None else None

    def put_person(self, person):
        existing = self.accounts.get_by_name(person.hall_name)
        created = _iso(person.created_at) if person.created_at else datetime.now(timezone.utc).isoformat()
        last_seen = _iso(person.last_seen_at) if person.last_seen_at else None
        with self._connect() as conn:
            if existing is None:
                conn.execute(
                    "INSERT INTO accounts(hall_name, display_name, pw_hash, kind, is_warden, must_change, closed, created_at, last_seen_at) VALUES (?, ?, ?, 'person', ?, ?, ?, ?, ?)",
                    (person.hall_name, person.display_name, person.password_hash,
                     1 if person.is_warden else 0, 1 if person.must_change_password else 0,
                     1 if person.closed else 0, created, last_seen))
            else:
                conn.execute(
                    "UPDATE accounts SET display_name=?, pw_hash=?, is_warden=?, must_change=?, closed=?, last_seen_at=? WHERE id=?",
                    (person.display_name, person.password_hash,
                     1 if person.is_warden else 0, 1 if person.must_change_password else 0,
                     1 if person.closed else 0, last_seen, existing.id))

    def list_people(self):
        return [self._person_from_account(a) for a in self.accounts.list_people()]

    # -- seats (WS-9 SeatRegistry) ----------------------------------------
    @staticmethod
    def _reach_to_vocab(reach):
        if isinstance(reach, Reach):
            return _REACH_TO_VOCAB[reach]
        return vocab.REACH_STORE if str(reach) in ("whole-store", "store") else vocab.REACH_GRANTED

    @staticmethod
    def _reach_from_vocab(reach):
        return _REACH_FROM_VOCAB.get(reach, Reach.GRANTED_ONLY)

    def _find_seat(self, seat_name):
        for seat in self.seats.list_seats():
            if seat.name == seat_name:
                return seat
        return None

    def _agent_seat(self, seat):
        return AgentSeat(seat_name=seat.name, keeper=seat.keeper_id,
                         reach=self._reach_from_vocab(seat.reach),
                         powers=frozenset(seat.powers), closed=seat.closed,
                         created_at=_parse_dt(seat.created_at) or datetime.now(timezone.utc))

    def get_seat(self, seat_name):
        seat = self._find_seat(seat_name)
        return self._agent_seat(seat) if seat is not None else None

    def put_seat(self, seat):
        existing = self._find_seat(seat.seat_name)
        reach = self._reach_to_vocab(seat.reach)
        if existing is None:
            created = self.seats.create_seat(
                seat.seat_name, seat.keeper, seat.keeper, reach=reach,
                powers=frozenset(seat.powers),
                created_at=_iso(seat.created_at) if seat.created_at else None)
            if seat.closed:
                created.closed = True
                self.seats._save()
        else:
            existing.keeper_id = seat.keeper
            existing.keeper_name = seat.keeper
            existing.reach = reach
            existing.powers = frozenset(seat.powers)
            existing.closed = seat.closed
            self.seats._save()

    def list_seats(self):
        return [self._agent_seat(s) for s in self.seats.list_seats()]

    # -- pass-runes (WS-9 RuneRegistry as persistence container) ----------
    def put_rune(self, rune):
        # The agent door's RuneRegistry.verify returns the record's
        # seat_id and the server looks the seat up BY ID in the
        # SeatRegistry (seat-0001 style), while the warden service
        # speaks in seat NAMES. Resolve name -> registry id here, at
        # the seam, or a keeper-cut rune authenticates and then fails
        # the seat lookup as rune_unknown (final-integration finding).
        seat = self._find_seat(rune.seat_name)
        seat_ref = seat.seat_id if seat is not None else rune.seat_name
        self.runes._runes[rune.rune_id] = {
            "rune_id": rune.rune_id, "seat_id": seat_ref,
            "prefix": rune.prefix, "issued_by": "", "born": _iso(rune.created_at),
            "expires_at": None, "last_used": _iso(rune.last_used_at),
            "last_used_at": _iso(rune.last_used_at),
            "revoked_at": _iso(rune.revoked_at), "revoked_by": None,
            "salt": "00" * 16, "hash": "00" * 32,
            "scrypt_n": 16384, "scrypt_r": 8, "scrypt_p": 1,
            "admin_seat_name": rune.seat_name,
            "admin_secret_hash": rune.secret_hash,
            "admin_created_at": _iso(rune.created_at),
        }
        self.runes._save()

    def _pass_rune(self, rec):
        if rec is None or "admin_secret_hash" not in rec:
            return None
        return PassRune(rune_id=rec["rune_id"], seat_name=rec["admin_seat_name"],
                        prefix=rec["prefix"], secret_hash=rec["admin_secret_hash"],
                        created_at=_parse_dt(rec.get("admin_created_at")) or datetime.now(timezone.utc),
                        last_used_at=_parse_dt(rec.get("last_used_at")),
                        revoked_at=_parse_dt(rec.get("revoked_at")))

    def get_rune(self, rune_id):
        return self._pass_rune(self.runes._runes.get(rune_id))

    def list_runes(self, seat_name):
        out = []
        for rec in self.runes._runes.values():
            rune = self._pass_rune(rec)
            if rune is not None and rune.seat_name == seat_name:
                out.append(rune)
        return out

    # -- sessions / settings / deeds (adapter tables, same db) ------------
    def put_session(self, session):
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO admin_sessions(session_id, subject, kind, device_words, started_at, last_seen_at, revoked) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (session.session_id, session.subject,
                 session.kind.value if isinstance(session.kind, Kind) else str(session.kind),
                 session.device_words, _iso(session.started_at), _iso(session.last_seen_at),
                 1 if session.revoked else 0))

    def _session(self, row):
        return SessionRecord(
            session_id=row["session_id"], subject=row["subject"],
            kind=Kind(row["kind"]) if row["kind"] in ("person", "agent") else Kind.PERSON,
            device_words=row["device_words"] or "",
            started_at=_parse_dt(row["started_at"]) or datetime.now(timezone.utc),
            last_seen_at=_parse_dt(row["last_seen_at"]) or datetime.now(timezone.utc),
            revoked=bool(row["revoked"]))

    def get_session(self, session_id):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM admin_sessions WHERE session_id=?", (session_id,)).fetchone()
        return self._session(row) if row is not None else None

    def list_sessions(self, subject=None):
        with self._connect() as conn:
            if subject is None:
                rows = conn.execute("SELECT * FROM admin_sessions").fetchall()
            else:
                rows = conn.execute("SELECT * FROM admin_sessions WHERE subject=?", (subject,)).fetchall()
        return [self._session(r) for r in rows]

    def get_settings(self):
        with self._connect() as conn:
            row = conn.execute("SELECT data FROM admin_settings WHERE id=1").fetchone()
        if row is None:
            return HallSettings()
        return HallSettings(**json.loads(row["data"]))

    def put_settings(self, settings):
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO admin_settings(id, data) VALUES (1, ?)",
                         (json.dumps(dataclasses.asdict(settings)),))

    def append_deed(self, entry):
        with self._connect() as conn:
            conn.execute("INSERT INTO admin_deeds(actor, deed, subject, detail, at) VALUES (?, ?, ?, ?, ?)",
                         (entry.actor, entry.deed, entry.subject, entry.detail, _iso(entry.at)))

    def list_deeds(self, subject=None, limit=50):
        with self._connect() as conn:
            if subject is None:
                rows = conn.execute("SELECT * FROM admin_deeds ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM admin_deeds WHERE subject=? ORDER BY id DESC LIMIT ?", (subject, limit)).fetchall()
        return [DeedEntry(actor=r["actor"], deed=r["deed"], subject=r["subject"],
                          detail=r["detail"] or "", at=_parse_dt(r["at"]) or datetime.now(timezone.utc))
                for r in rows]
