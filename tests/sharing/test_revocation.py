"""Tests for runrit/sharing/revocation.py — DESIGN §7.1 revoke flow.

Uses small inline fakes for the registry, the file store, and editor
sessions. grants.py (the sibling WS-7 slice that owns GrantStore) has
not landed in this worktree, so a minimal dict-backed stand-in for
GrantStore is defined HERE, in the test file only — if the real
GrantStore becomes importable it is used instead.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing import copy
from runrit.sharing.contracts import (
    Account,
    AccountKind,
    EditorLanding,
    FileRef,
    Grant,
    GrantNotFound,
    NotPermitted,
    OwnerRevocationRefused,
    Role,
)
from runrit.sharing.revocation import RevocationService

try:  # the real GrantStore, if the grants slice has landed
    from runrit.sharing.grants import GrantStore as _RealGrantStore
except Exception:  # noqa: BLE001 - any import failure means "not landed"
    _RealGrantStore = None


if _RealGrantStore is not None:
    GrantStore = _RealGrantStore
else:
    class GrantStore:  # test-local stand-in, NOT part of runrit/sharing
        """Minimal dict-backed grant store: add / get / remove."""

        def __init__(self):
            self._grants = {}

        def add(self, grant):
            self._grants[(grant.file_id, grant.holder_id)] = grant
            return grant

        def get(self, file_id, holder_id):
            return self._grants.get((file_id, holder_id))

        def remove(self, file_id, holder_id):
            self._grants.pop((file_id, holder_id), None)


# ------------------------------------------------------------------ fakes

OWNER = "owner-1"
KEEPER = "keeper-1"
STEWARD = "steward-1"
STEWARD2 = "steward-2"
READER = "reader-1"
FILE_ID = "file-1"
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


class FakeRegistry:
    def __init__(self, accounts):
        self._by_id = {a.account_id: a for a in accounts}
        self._by_name = {a.hall_name: a for a in accounts}

    def get_by_id(self, account_id):
        return self._by_id.get(account_id)

    def get_by_name(self, hall_name):
        return self._by_name.get(hall_name)

    def near_matches(self, hall_name):
        return [a for a in self._by_id.values() if hall_name in a.hall_name]


class FakeStore:
    def __init__(self, files):
        self._files = {f.file_id: f for f in files}

    def get_file(self, file_id):
        return self._files.get(file_id)

    def owner_of(self, file_id):
        f = self._files.get(file_id)
        return f.owner_id if f is not None else None


class FakeSessions:
    """Records landings; an open session is keyed (file_id, holder_id)
    with a dirty flag. Mirrors §7.1: the landing is read-only, carries
    copy.REVOKED_EDITOR_WORDS, and offers the cache copy back exactly
    when the session is dirty. No open session -> None."""

    def __init__(self):
        self.open_sessions = {}  # (file_id, holder_id) -> dirty bool
        self.calls = []

    def open(self, file_id, holder_id, dirty=False):
        self.open_sessions[(file_id, holder_id)] = dirty

    def land_revoked_editor(self, file_id, holder_id, notice):
        self.calls.append((file_id, holder_id, notice))
        key = (file_id, holder_id)
        if key not in self.open_sessions:
            return None
        dirty = self.open_sessions.pop(key)
        return EditorLanding(
            read_only=True,
            words=copy.REVOKED_EDITOR_WORDS,
            cache_copy_offered=dirty,
        )


# ---------------------------------------------------------------- fixture

def make_service(sessions=None, grants=None):
    accounts = [
        Account(OWNER, "Hallvard", AccountKind.HUMAN),
        Account(KEEPER, "Keeper", AccountKind.HUMAN),
        Account(STEWARD, "Steward", AccountKind.HUMAN),
        Account(STEWARD2, "StewardTwo", AccountKind.AGENT),
        Account(READER, "Reader", AccountKind.HUMAN),
    ]
    registry = FakeRegistry(accounts)
    store = FakeStore([FileRef(FILE_ID, "hall/notes.md", OWNER)])
    if grants is None:
        grants = GrantStore()
    service = RevocationService(registry, store, grants, sessions=sessions)
    return service, grants


def add_grant(grants, holder_id, role, granted_by_id):
    grant = Grant(file_id=FILE_ID, holder_id=holder_id, role=role,
                  granted_by_id=granted_by_id, created_at=NOW)
    # Real GrantStore and the stand-in both accept add(); fall back to
    # common alternatives if a future store names it differently.
    add = getattr(grants, "add", None) or getattr(grants, "put", None) or getattr(grants, "store", None)
    add(grant)
    return grant


def lookup(grants, file_id, holder_id):
    for name in ("get_grant", "get", "lookup", "find", "grant_for"):
        method = getattr(grants, name, None)
        if callable(method):
            return method(file_id, holder_id)
    return None


# ------------------------------------------------------------------ tests

def test_owner_revokes_rune_keeper():
    service, grants = make_service()
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    notice, landing = service.revoke(OWNER, FILE_ID, KEEPER, NOW)
    assert notice.file_id == FILE_ID
    assert notice.holder_id == KEEPER
    assert notice.revoked_by_id == OWNER
    assert notice.at == NOW
    assert landing is None  # no sessions surface supplied


def test_steward_revokes_own_grant():
    service, grants = make_service()
    add_grant(grants, STEWARD, Role.STEWARD, OWNER)
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, STEWARD)
    notice, _ = service.revoke(STEWARD, FILE_ID, KEEPER, NOW)
    assert notice.holder_id == KEEPER
    assert notice.revoked_by_id == STEWARD
    assert lookup(grants, FILE_ID, KEEPER) is None


def test_steward_cannot_revoke_anothers_grant():
    service, grants = make_service()
    add_grant(grants, STEWARD, Role.STEWARD, OWNER)
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)  # owner's grant
    with pytest.raises(NotPermitted):
        service.revoke(STEWARD, FILE_ID, KEEPER, NOW)
    assert lookup(grants, FILE_ID, KEEPER) is not None


def test_steward_cannot_revoke_other_stewards_grant():
    service, grants = make_service()
    add_grant(grants, STEWARD, Role.STEWARD, OWNER)
    add_grant(grants, STEWARD2, Role.STEWARD, OWNER)
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, STEWARD2)
    with pytest.raises(NotPermitted):
        service.revoke(STEWARD, FILE_ID, KEEPER, NOW)


def test_reader_holder_cannot_revoke():
    service, grants = make_service()
    add_grant(grants, READER, Role.READER, OWNER)
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    with pytest.raises(NotPermitted):
        service.revoke(READER, FILE_ID, KEEPER, NOW)
    assert lookup(grants, FILE_ID, KEEPER) is not None


def test_rune_keeper_cannot_revoke():
    service, grants = make_service()
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    add_grant(grants, READER, Role.READER, OWNER)
    with pytest.raises(NotPermitted):
        service.revoke(KEEPER, FILE_ID, READER, NOW)


def test_stranger_cannot_revoke():
    service, grants = make_service()
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    with pytest.raises(NotPermitted):
        service.revoke("nobody-9", FILE_ID, KEEPER, NOW)


def test_owner_revocation_refused():
    service, grants = make_service()
    with pytest.raises(OwnerRevocationRefused):
        service.revoke(OWNER, FILE_ID, OWNER, NOW)


def test_owner_revocation_refused_even_for_steward_actor():
    service, grants = make_service()
    add_grant(grants, STEWARD, Role.STEWARD, OWNER)
    with pytest.raises(OwnerRevocationRefused):
        service.revoke(STEWARD, FILE_ID, OWNER, NOW)


def test_missing_grant_raises():
    service, grants = make_service()
    with pytest.raises(GrantNotFound):
        service.revoke(OWNER, FILE_ID, KEEPER, NOW)


def test_landing_delivered_when_dirty_session_open():
    sessions = FakeSessions()
    sessions.open(FILE_ID, KEEPER, dirty=True)
    service, grants = make_service(sessions=sessions)
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    notice, landing = service.revoke(OWNER, FILE_ID, KEEPER, NOW)
    assert landing is not None
    assert landing.read_only is True
    assert landing.words == copy.REVOKED_EDITOR_WORDS
    assert landing.words == "Your grant was withdrawn by the owner"
    assert landing.cache_copy_offered is True
    assert sessions.calls == [(FILE_ID, KEEPER, notice)]


def test_landing_cache_offer_follows_dirty_flag_clean_session():
    sessions = FakeSessions()
    sessions.open(FILE_ID, KEEPER, dirty=False)
    service, grants = make_service(sessions=sessions)
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    _, landing = service.revoke(OWNER, FILE_ID, KEEPER, NOW)
    assert landing is not None
    assert landing.read_only is True
    assert landing.words == copy.REVOKED_EDITOR_WORDS
    assert landing.cache_copy_offered is False


def test_revocation_succeeds_with_no_open_session_landing_none():
    sessions = FakeSessions()  # sessions surface present, nothing open
    service, grants = make_service(sessions=sessions)
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    notice, landing = service.revoke(OWNER, FILE_ID, KEEPER, NOW)
    assert notice.holder_id == KEEPER
    assert landing is None
    assert lookup(grants, FILE_ID, KEEPER) is None


def test_grant_is_actually_gone_after_revocation():
    service, grants = make_service()
    add_grant(grants, KEEPER, Role.RUNE_KEEPER, OWNER)
    assert lookup(grants, FILE_ID, KEEPER) is not None
    service.revoke(OWNER, FILE_ID, KEEPER, NOW)
    assert lookup(grants, FILE_ID, KEEPER) is None
    # and a second revoke now honestly reports the grant is gone
    with pytest.raises(GrantNotFound):
        service.revoke(OWNER, FILE_ID, KEEPER, NOW)
