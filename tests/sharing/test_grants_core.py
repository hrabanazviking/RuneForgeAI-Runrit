import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing.contracts import (
    Account, AccountKind, FileRef, Grant, GrantNotFound, HolderNotFound,
    NotPermitted, Power, Role, SelfGrantRefused, SharingError,
)
from runrit.sharing.grants import GrantService, GrantStore

T0 = datetime(2026, 1, 1, 9, 0, 0)
T1 = T0 + timedelta(hours=1)
T2 = T0 + timedelta(hours=2)
T3 = T0 + timedelta(hours=3)

OWNER = Account("acct-owner", "Asta", AccountKind.HUMAN)
BIRGIT = Account("acct-birgit", "Birgit", AccountKind.HUMAN)
CELIA = Account("acct-celia", "Celia", AccountKind.AGENT)
DORIN = Account("acct-dorin", "Dorin", AccountKind.HUMAN)


class FakeRegistry:
    def __init__(self, accounts):
        self._by_id = {a.account_id: a for a in accounts}
        self._by_name = {a.hall_name: a for a in accounts}
    def get_by_id(self, account_id):
        return self._by_id.get(account_id)
    def get_by_name(self, hall_name):
        return self._by_name.get(hall_name)
    def near_matches(self, hall_name):
        return []


class FakeStore:
    def __init__(self, files):
        self._files = {f.file_id: f for f in files}
    def get_file(self, file_id):
        return self._files.get(file_id)
    def owner_of(self, file_id):
        f = self._files.get(file_id)
        return f.owner_id if f else None


def make_service():
    registry = FakeRegistry([OWNER, BIRGIT, CELIA, DORIN])
    store = FakeStore([FileRef("file-1", "hall/notes.md", OWNER.account_id)])
    grants = GrantStore()
    return GrantService(registry, store, grants), grants


def test_grant_store_roundtrip():
    store = GrantStore()
    g = Grant("file-1", BIRGIT.account_id, Role.READER, OWNER.account_id, T0)
    store.add(g)
    assert store.get("file-1", BIRGIT.account_id) == g
    assert store.get("file-1", CELIA.account_id) is None
    assert store.for_file("file-1") == [g]
    assert store.for_file("file-2") == []
    assert store.for_holder(BIRGIT.account_id) == [g]
    assert store.remove("file-1", BIRGIT.account_id) == g
    assert store.remove("file-1", BIRGIT.account_id) is None
    assert store.get("file-1", BIRGIT.account_id) is None


def test_grant_by_owner():
    svc, grants = make_service()
    g = svc.grant(OWNER.account_id, "file-1", "Birgit", Role.RUNE_KEEPER, T0)
    assert g.holder_id == BIRGIT.account_id
    assert g.role is Role.RUNE_KEEPER
    assert g.granted_by_id == OWNER.account_id
    assert g.created_at == T0
    assert grants.get("file-1", BIRGIT.account_id) == g


def test_grant_missing_file():
    svc, _ = make_service()
    with pytest.raises(SharingError, match="no such file"):
        svc.grant(OWNER.account_id, "nope", "Birgit", Role.READER, T0)


def test_grant_onward_by_steward():
    svc, _ = make_service()
    svc.grant(OWNER.account_id, "file-1", "Birgit", Role.STEWARD, T0)
    g = svc.grant(BIRGIT.account_id, "file-1", "Celia", Role.READER, T1)
    assert g.granted_by_id == BIRGIT.account_id
    assert g.created_at == T1


def test_rune_keeper_granting_not_permitted():
    svc, _ = make_service()
    svc.grant(OWNER.account_id, "file-1", "Birgit", Role.RUNE_KEEPER, T0)
    with pytest.raises(NotPermitted):
        svc.grant(BIRGIT.account_id, "file-1", "Celia", Role.READER, T1)
    with pytest.raises(NotPermitted):
        svc.grant(DORIN.account_id, "file-1", "Celia", Role.READER, T1)


def test_holder_not_found():
    svc, _ = make_service()
    with pytest.raises(HolderNotFound):
        svc.grant(OWNER.account_id, "file-1", "Nobody", Role.READER, T0)


def test_self_grant_refused_for_owner():
    svc, _ = make_service()
    with pytest.raises(SelfGrantRefused):
        svc.grant(OWNER.account_id, "file-1", "Asta", Role.READER, T0)


def test_regrant_changes_role_only():
    svc, _ = make_service()
    svc.grant(OWNER.account_id, "file-1", "Birgit", Role.STEWARD, T0)
    svc.grant(BIRGIT.account_id, "file-1", "Celia", Role.READER, T1)
    updated = svc.grant(OWNER.account_id, "file-1", "Celia", Role.RUNE_KEEPER, T3)
    assert updated.role is Role.RUNE_KEEPER
    assert updated.granted_by_id == BIRGIT.account_id
    assert updated.created_at == T1


def test_change_role_and_missing_grant():
    svc, _ = make_service()
    svc.grant(OWNER.account_id, "file-1", "Birgit", Role.READER, T0)
    updated = svc.change_role(OWNER.account_id, "file-1", BIRGIT.account_id, Role.STEWARD, T2)
    assert updated.role is Role.STEWARD
    assert updated.granted_by_id == OWNER.account_id
    assert updated.created_at == T0
    with pytest.raises(GrantNotFound):
        svc.change_role(OWNER.account_id, "file-1", CELIA.account_id, Role.READER, T2)
    with pytest.raises(NotPermitted):
        svc.change_role(DORIN.account_id, "file-1", BIRGIT.account_id, Role.READER, T2)


def test_holders_owner_first_then_created_at_order():
    svc, _ = make_service()
    svc.grant(OWNER.account_id, "file-1", "Celia", Role.READER, T2)
    svc.grant(OWNER.account_id, "file-1", "Birgit", Role.STEWARD, T1)
    views = svc.holders("file-1")
    assert [v.account.hall_name for v in views] == ["Asta", "Birgit", "Celia"]
    assert views[0].is_owner is True and views[0].role is None and views[0].granted_by_id is None
    assert views[1].is_owner is False and views[1].role is Role.STEWARD
    assert views[1].granted_by_id == OWNER.account_id
    assert views[2].role is Role.READER


def test_can_matrix_spot_checks():
    svc, _ = make_service()
    svc.grant(OWNER.account_id, "file-1", "Birgit", Role.READER, T0)
    svc.grant(OWNER.account_id, "file-1", "Celia", Role.STEWARD, T1)
    for power in Power:
        assert svc.can("file-1", OWNER.account_id, power) is True
    assert svc.can("file-1", BIRGIT.account_id, Power.READ) is True
    assert svc.can("file-1", BIRGIT.account_id, Power.TAKE_COPY) is True
    assert svc.can("file-1", BIRGIT.account_id, Power.CARVE) is False
    assert svc.can("file-1", BIRGIT.account_id, Power.GRANT_ONWARD) is False
    assert svc.can("file-1", CELIA.account_id, Power.CARVE) is True
    assert svc.can("file-1", CELIA.account_id, Power.GRANT_ONWARD) is True
    assert svc.can("file-1", CELIA.account_id, Power.RESTORE_STONE) is True
    assert svc.can("file-1", DORIN.account_id, Power.READ) is False


def test_effective_role():
    svc, _ = make_service()
    svc.grant(OWNER.account_id, "file-1", "Birgit", Role.RUNE_KEEPER, T0)
    assert svc.effective_role("file-1", BIRGIT.account_id) is Role.RUNE_KEEPER
    assert svc.effective_role("file-1", OWNER.account_id) is None
    assert svc.effective_role("file-1", DORIN.account_id) is None
