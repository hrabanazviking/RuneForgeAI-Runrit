"""Warden service: administration & settings logic (DESIGN \u00a79.1/\u00a79.3/\u00a75.5).

A warden does everything through the web \u2014 founding, keeping, scoping and
closing of person accounts and agent seats, hall settings, link-share policy
and the session register \u2014 never by opening a config file.  This module is
that logic, written against the AccountStore seam in contracts.py.
Stdlib only.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import uuid

try:
    from .contracts import (
        DEFAULT_SEAT_POWERS,
        LINK_SHARE_POLICIES,
        POWERS,
        AgentSeat,
        DeedEntry,
        HallSettings,
        PassRune,
        Person,
        Reach,
        SessionRecord,
        now,
    )
except ImportError:  # pragma: no cover - direct-module fallback
    from runrit.admin.contracts import (  # type: ignore
        DEFAULT_SEAT_POWERS,
        LINK_SHARE_POLICIES,
        POWERS,
        AgentSeat,
        DeedEntry,
        HallSettings,
        PassRune,
        Person,
        Reach,
        SessionRecord,
        now,
    )

__all__ = [
    "AdminError", "NotWarden", "NotFound", "InvalidScope", "Closed",
    "Duplicate", "hash_secret", "verify_secret", "WardenService",
]


class AdminError(Exception):
    """Base class for all warden-service errors."""


class NotWarden(AdminError):
    """Actor is not an open warden person."""


class NotFound(AdminError):
    """Named person, seat, rune or session does not exist."""


class InvalidScope(AdminError):
    """Requested scope / setting value is not allowed."""


class Closed(AdminError):
    """Target account or seat is closed."""


class Duplicate(AdminError):
    """Name already taken in the shared person/seat namespace."""


def hash_secret(secret: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, 200_000)
    return f"pbkdf2-sha256$200000${salt.hex()}${dk.hex()}"


def verify_secret(secret: str, stored: str) -> bool:
    try:
        algo, iterations_s, salt_hex, dk_hex = stored.split("$")
        if algo != "pbkdf2-sha256":
            return False
        iterations = int(iterations_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
        if iterations <= 0 or not salt or not expected:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, iterations)
    except Exception:
        return False
    return hmac.compare_digest(dk, expected)


class WardenService:
    def __init__(self, store):
        self.store = store

    # -- helpers -------------------------------------------------------
    def _require_warden(self, actor) -> Person:
        person = self.store.get_person(actor)
        if person is None or person.closed or not person.is_warden:
            raise NotWarden(f"{actor!r} is not an open warden")
        return person

    def _deed(self, actor, deed, subject, detail=""):
        self.store.append_deed(DeedEntry(at=now(), actor=actor, deed=deed, subject=subject, detail=detail))

    def _get_person(self, hall_name) -> Person:
        person = self.store.get_person(hall_name)
        if person is None:
            raise NotFound(f"no person {hall_name!r}")
        return person

    def _get_seat(self, seat_name):
        seat = self.store.get_seat(seat_name)
        if seat is None:
            raise NotFound(f"no seat {seat_name!r}")
        return seat

    def _check_name_free(self, name):
        if self.store.get_person(name) is not None or self.store.get_seat(name) is not None:
            raise Duplicate(f"name {name!r} already taken")

    @staticmethod
    def _validate_powers(powers):
        result = frozenset(powers)
        if not result.issubset(POWERS):
            raise InvalidScope(f"powers {sorted(result - POWERS)} not in {sorted(POWERS)}")
        return result

    def _revoke_sessions_of(self, subject) -> int:
        count = 0
        for session in self.store.list_sessions(subject=subject):
            if not session.revoked:
                session.revoked = True
                self.store.put_session(session)
                count += 1
        return count

    # -- people --------------------------------------------------------
    def found_person(self, actor, hall_name, display_name, first_password, is_warden=False) -> Person:
        self._require_warden(actor)
        self._check_name_free(hall_name)
        person = Person(hall_name=hall_name, display_name=display_name, password_hash=hash_secret(first_password), is_warden=bool(is_warden), must_change_password=True, closed=False, created_at=now())
        self.store.put_person(person)
        self._deed(actor, "founded-person", hall_name, detail=f"warden={bool(is_warden)}")
        return person

    def reset_person_password(self, actor, hall_name, new_password) -> Person:
        self._require_warden(actor)
        person = self._get_person(hall_name)
        if person.closed:
            raise Closed(f"person {hall_name!r} is closed")
        person.password_hash = hash_secret(new_password)
        person.must_change_password = True
        self.store.put_person(person)
        self._deed(actor, "reset-password", hall_name)
        return person

    def close_person(self, actor, hall_name) -> Person:
        self._require_warden(actor)
        person = self._get_person(hall_name)
        if person.closed:
            raise Closed(f"person {hall_name!r} is closed")
        if person.is_warden:
            open_wardens = [p for p in self.store.list_people() if p.is_warden and not p.closed]
            if len(open_wardens) <= 1:
                raise AdminError("cannot close the last open warden")
        person.closed = True
        self.store.put_person(person)
        self._revoke_sessions_of(hall_name)
        self._deed(actor, "closed-person", hall_name)
        return person

    # -- seats ---------------------------------------------------------
    def found_seat(self, actor, seat_name, keeper, reach=Reach.GRANTED_ONLY, powers=None) -> AgentSeat:
        self._require_warden(actor)
        self._check_name_free(seat_name)
        keeper_person = self.store.get_person(keeper)
        if keeper_person is None or keeper_person.closed:
            raise NotFound(f"no open keeper person {keeper!r}")
        if powers is None:
            powers = frozenset(DEFAULT_SEAT_POWERS)
        else:
            powers = self._validate_powers(powers)
        reach_value = reach.value if isinstance(reach, Reach) else str(reach)
        seat = AgentSeat(seat_name=seat_name, keeper=keeper, reach=reach, powers=powers, closed=False, created_at=now())
        self.store.put_seat(seat)
        detail = f"keeper={keeper} reach={reach_value} powers={','.join(sorted(powers))}"
        self._deed(actor, "founded-seat", seat_name, detail=detail)
        return seat

    def set_seat_scope(self, actor, seat_name, *, reach=None, powers=None) -> AgentSeat:
        self._require_warden(actor)
        seat = self._get_seat(seat_name)
        if seat.closed:
            raise Closed(f"seat {seat_name!r} is closed")
        changed = []
        if reach is not None:
            seat.reach = reach
            changed.append(f"reach={reach.value if isinstance(reach, Reach) else reach}")
        if powers is not None:
            seat.powers = self._validate_powers(powers)
            changed.append(f"powers={','.join(sorted(seat.powers))}")
        self.store.put_seat(seat)
        self._deed(actor, "scoped-seat", seat_name, detail=" ".join(changed))
        return seat

    # -- pass runes ----------------------------------------------------
    def cut_pass_rune(self, actor, seat_name) -> tuple[PassRune, str]:
        self._require_warden(actor)
        seat = self._get_seat(seat_name)
        if seat.closed:
            raise Closed(f"seat {seat_name!r} is closed")
        secret = "rr_" + secrets.token_urlsafe(32)
        prefix = secret[:7]
        rune = PassRune(rune_id=uuid.uuid4().hex, seat_name=seat_name, prefix=prefix, secret_hash=hash_secret(secret), created_at=now())
        self.store.put_rune(rune)
        self._deed(actor, "cut-pass-rune", seat_name, detail=prefix)
        return rune, secret

    def revoke_pass_rune(self, actor, rune_id) -> PassRune:
        self._require_warden(actor)
        rune = self.store.get_rune(rune_id)
        if rune is None:
            raise NotFound(f"no rune {rune_id!r}")
        if rune.revoked_at is None:
            rune.revoked_at = now()
            self.store.put_rune(rune)
        self._deed(actor, "revoked-pass-rune", rune.seat_name, detail=rune.prefix)
        return rune

    def verify_pass_rune(self, secret) -> AgentSeat | None:
        if not secret or len(secret) < 7:
            return None
        prefix = secret[:7]
        # Scan runes with that prefix across all seats.
        candidates = []
        try:
            seats = self.store.list_seats()
        except Exception:
            seats = []
        for seat in seats:
            try:
                runes = self.store.list_runes(seat.seat_name)
            except Exception:
                continue
            for rune in runes:
                if rune.prefix == prefix:
                    candidates.append(rune)
        for rune in candidates:
            # PassRune.active property per contract; fall back to revoked check.
            active = getattr(rune, "active", None)
            if active is None:
                active = rune.revoked_at is None
            if not active:
                continue
            if not verify_secret(secret, rune.secret_hash):
                continue
            seat = self.store.get_seat(rune.seat_name)
            if seat is None or seat.closed:
                return None
            rune.last_used_at = now()
            self.store.put_rune(rune)
            return seat
        return None

    def close_seat(self, actor, seat_name) -> AgentSeat:
        self._require_warden(actor)
        seat = self._get_seat(seat_name)
        if seat.closed:
            raise Closed(f"seat {seat_name!r} is closed")
        for rune in self.store.list_runes(seat_name):
            if rune.revoked_at is None:
                rune.revoked_at = now()
                self.store.put_rune(rune)
        self._revoke_sessions_of(seat_name)
        seat.closed = True
        self.store.put_seat(seat)
        self._deed(actor, "closed-seat", seat_name)
        return seat

    # -- hall settings ---------------------------------------------------
    def get_settings(self, actor) -> HallSettings:
        self._require_warden(actor)
        return self.store.get_settings()

    def update_settings(self, actor, *, store_display_name=None, link_share_policy=None, trash_span_days=None) -> HallSettings:
        self._require_warden(actor)
        settings = self.store.get_settings()
        changed = []
        if link_share_policy is not None:
            if link_share_policy not in LINK_SHARE_POLICIES:
                raise InvalidScope(f"link_share_policy {link_share_policy!r} not in {LINK_SHARE_POLICIES}")
        if trash_span_days is not None:
            if isinstance(trash_span_days, bool) or not isinstance(trash_span_days, int) or trash_span_days < 1:
                raise InvalidScope("trash_span_days must be int >= 1")
        if store_display_name is not None:
            settings.store_display_name = store_display_name
            changed.append(f"store_display_name={store_display_name}")
        if link_share_policy is not None:
            settings.link_share_policy = link_share_policy
            changed.append(f"link_share_policy={link_share_policy}")
        if trash_span_days is not None:
            settings.trash_span_days = trash_span_days
            changed.append(f"trash_span_days={trash_span_days}")
        self.store.put_settings(settings)
        self._deed(actor, "hall-settings", "", detail=" ".join(changed))
        return settings

    # -- sessions --------------------------------------------------------
    def list_sessions(self, actor, subject=None) -> list[SessionRecord]:
        self._require_warden(actor)
        return self.store.list_sessions(subject=subject)

    def revoke_session(self, actor, session_id) -> SessionRecord:
        self._require_warden(actor)
        session = self.store.get_session(session_id)
        if session is None:
            raise NotFound(f"no session {session_id!r}")
        session.revoked = True
        self.store.put_session(session)
        self._deed(actor, "revoked-session", session.subject, detail=session_id)
        return session

    def sign_out_everywhere(self, actor, subject) -> int:
        self._require_warden(actor)
        count = self._revoke_sessions_of(subject)
        self._deed(actor, "signed-out-everywhere", subject, detail=f"count={count}")
        return count

    # -- register / ledger ----------------------------------------------
    def register(self, actor) -> dict:
        self._require_warden(actor)
        return {"people": self.store.list_people(), "seats": self.store.list_seats()}

    def seat_runes(self, actor, seat_name) -> list[PassRune]:
        self._require_warden(actor)
        if self.store.get_seat(seat_name) is None:
            raise NotFound(f"no agent seat named {seat_name}")
        return self.store.list_runes(seat_name)

    def seat_ledger(self, actor, seat_name) -> list[DeedEntry]:
        self._require_warden(actor)
        merged: list[DeedEntry] = []
        for entry in self.store.list_deeds(subject=seat_name, limit=50):
            if entry not in merged:
                merged.append(entry)
        try:
            all_deeds = self.store.list_deeds(limit=1000)
        except TypeError:
            all_deeds = self.store.list_deeds()
        for entry in all_deeds:
            if entry.actor == seat_name and entry not in merged:
                merged.append(entry)
        merged.sort(key=lambda e: e.at, reverse=True)
        return merged[:50]
