import hashlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing.contracts import (
    Account, AccountKind, FileRef, Grant, LinkExpiry, LinkState,
    LinkRoleRefused, NotPermitted, Role, SelfGrantRefused, SharingError,
)
from runrit.sharing.links import LinkService

try:
    from runrit.sharing.grants import GrantStore
except Exception:
    class GrantStore:  # test-local stand-in: grants.py slice not yet landed
        def __init__(self):
            self._by_key = {}
        def get(self, file_id, holder_id):
            return self._by_key.get((file_id, holder_id))
        def add(self, grant):
            self._by_key[(grant.file_id, grant.holder_id)] = grant
            return grant

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
OWNER = Account("acc-owner", "owner", AccountKind.HUMAN)
ALICE = Account("acc-alice", "alice", AccountKind.HUMAN)
BOB = Account("acc-bob", "bob", AccountKind.HUMAN)
FILE = FileRef("file-1", "hall/notes.md", OWNER.account_id)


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


def make_service(grants=None):
    grants = grants if grants is not None else GrantStore()
    svc = LinkService(FakeRegistry([OWNER, ALICE, BOB]), FakeStore([FILE]), grants)
    return svc, grants


def test_mint_by_owner():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.SEVEN_DAYS, NOW)
    assert token
    assert link.file_id == FILE.file_id
    assert link.role == Role.READER
    assert link.created_by_id == OWNER.account_id
    assert link.created_at == NOW
    assert link.expires_at == NOW + timedelta(days=7)
    assert link.revoked_at is None
    assert link.link_id.startswith("lnk-")
    link2, _ = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    assert link2.expires_at is None


def test_mint_steward_refused():
    svc, _ = make_service()
    with pytest.raises(LinkRoleRefused):
        svc.mint(OWNER.account_id, FILE.file_id, Role.STEWARD, LinkExpiry.NEVER, NOW)
    assert svc.links_for_file(FILE.file_id) == []


def test_mint_not_permitted_without_grant_onward():
    svc, _ = make_service()
    with pytest.raises(NotPermitted):
        svc.mint(ALICE.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)


def test_mint_by_steward_grant_holder():
    grants = GrantStore()
    grants.add(Grant(FILE.file_id, ALICE.account_id, Role.STEWARD, OWNER.account_id, NOW))
    svc, _ = make_service(grants)
    link, token = svc.mint(ALICE.account_id, FILE.file_id, Role.RUNE_KEEPER, LinkExpiry.THIRTY_DAYS, NOW)
    assert link.created_by_id == ALICE.account_id
    assert link.expires_at == NOW + timedelta(days=30)


def test_hash_only_storage():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    assert link.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert link.token_hash != token
    assert token not in repr(link)
    for stored in svc.links_for_file(FILE.file_id):
        assert token not in repr(stored)
        assert stored.token_hash == link.token_hash


def test_resolve_live():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.RUNE_KEEPER, LinkExpiry.NEVER, NOW)
    landing = svc.resolve(token, NOW)
    assert landing.state == LinkState.LIVE
    assert landing.file == FILE
    assert landing.role == Role.RUNE_KEEPER
    assert landing.owner == OWNER


def test_resolve_unknown():
    svc, _ = make_service()
    landing = svc.resolve("no-such-token-value", NOW)
    assert landing.state == LinkState.NOT_FOUND
    assert landing.file is None


def test_resolve_expired_at_boundary():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.SEVEN_DAYS, NOW)
    just_before = link.expires_at - timedelta(seconds=1)
    assert svc.resolve(token, just_before).state == LinkState.LIVE
    assert svc.resolve(token, link.expires_at).state == LinkState.EXPIRED


def test_expired_landing_carries_died_at_and_owner():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.SEVEN_DAYS, NOW)
    landing = svc.resolve(token, link.expires_at + timedelta(days=1))
    assert landing.state == LinkState.EXPIRED
    assert landing.died_at == link.expires_at
    assert landing.owner == OWNER
    assert landing.file == FILE


def test_resolve_revoked():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    svc.revoke_link(OWNER.account_id, link.link_id, NOW + timedelta(hours=1))
    landing = svc.resolve(token, NOW + timedelta(hours=2))
    assert landing.state == LinkState.REVOKED
    assert landing.file == FILE
    assert landing.owner == OWNER


def test_revoke_link_permissions():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    with pytest.raises(NotPermitted):
        svc.revoke_link(ALICE.account_id, link.link_id, NOW)
    with pytest.raises(SharingError):
        svc.revoke_link(OWNER.account_id, "lnk-unknown000000", NOW)
    revoked = svc.revoke_link(OWNER.account_id, link.link_id, NOW + timedelta(hours=3))
    assert revoked.revoked_at == NOW + timedelta(hours=3)
    # creator may revoke a link they created via a Steward grant
    grants = GrantStore()
    grants.add(Grant(FILE.file_id, ALICE.account_id, Role.STEWARD, OWNER.account_id, NOW))
    svc2, _ = make_service(grants)
    link2, _ = svc2.mint(ALICE.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    revoked2 = svc2.revoke_link(ALICE.account_id, link2.link_id, NOW)
    assert revoked2.revoked_at == NOW


def test_links_for_file_sorted():
    svc, _ = make_service()
    l1, _ = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW + timedelta(hours=2))
    l2, _ = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    assert [l.link_id for l in svc.links_for_file(FILE.file_id)] == [l2.link_id, l1.link_id]


def test_claim_mints_grant_at_link_role():
    svc, grants = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.RUNE_KEEPER, LinkExpiry.NEVER, NOW)
    grant = svc.claim(ALICE.account_id, token, NOW + timedelta(minutes=5))
    assert grant.file_id == FILE.file_id
    assert grant.holder_id == ALICE.account_id
    assert grant.role == Role.RUNE_KEEPER
    assert grant.granted_by_id == link.created_by_id
    assert grants.get(FILE.file_id, ALICE.account_id) == grant


def test_claim_expired_refused():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.SEVEN_DAYS, NOW)
    with pytest.raises(NotPermitted):
        svc.claim(ALICE.account_id, token, link.expires_at)


def test_claim_owner_self_grant_refused():
    svc, _ = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    with pytest.raises(SelfGrantRefused):
        svc.claim(OWNER.account_id, token, NOW)


def test_double_claim_returns_same_grant():
    svc, grants = make_service()
    link, token = svc.mint(OWNER.account_id, FILE.file_id, Role.READER, LinkExpiry.NEVER, NOW)
    g1 = svc.claim(BOB.account_id, token, NOW)
    g2 = svc.claim(BOB.account_id, token, NOW + timedelta(days=1))
    assert g1 == g2
    assert g2.created_at == NOW
