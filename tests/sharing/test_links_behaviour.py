"""WS-7 link-share behaviour tests (DESIGN §7.3, §13, §14 decision 8).

Capability links are bearer links, honestly labelled: anyone who holds
the link holds its passage, signed in or not. No link ever grants
Steward. Only the raw token is shown once at minting; only its SHA-256
hash is stored. Time is always passed in explicitly (`now`).

Sibling slices (fixtures, grants, links) are imported, never
reimplemented here. Tokens are generated at runtime by `mint`;
no literal token is ever written in these tests.
"""
import hashlib
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing import copy
from runrit.sharing.contracts import (
    Grant,
    LinkExpiry,
    LinkRoleRefused,
    LinkState,
    NotPermitted,
    Role,
    SelfGrantRefused,
)
from runrit.sharing.fixtures import seed_cast
from runrit.sharing.grants import GrantStore
from runrit.sharing.links import LinkService


BASE_NOW = datetime(2026, 3, 14, 12, 0, 0)


def make_service():
    cast = seed_cast()
    grants = GrantStore()
    service = LinkService(cast["registry"], cast["store"], grants)
    return cast, grants, service


def mint_rune_keeper_link(cast, service, expiry=LinkExpiry.SEVEN_DAYS, now=BASE_NOW):
    return service.mint(
        cast["owner"].account_id,
        cast["file"].file_id,
        Role.RUNE_KEEPER,
        expiry,
        now,
    )


# ------------------------------------------------------------- warning copy

def test_creation_warning_copy_for_reader():
    warning = copy.link_warning(Role.READER)
    assert "Anyone who holds this link holds Reader passage" in warning
    assert "signed in or not" in warning


# ------------------------------------------------------------------ minting

def test_minting_a_steward_link_is_refused():
    cast, _grants, service = make_service()
    with pytest.raises(LinkRoleRefused):
        service.mint(
            cast["owner"].account_id,
            cast["file"].file_id,
            Role.STEWARD,
            LinkExpiry.NEVER,
            BASE_NOW,
        )


def test_mint_by_a_stranger_is_not_permitted():
    cast, _grants, service = make_service()
    stranger_id = "invented-stranger-" + uuid.uuid4().hex
    with pytest.raises(NotPermitted):
        service.mint(
            stranger_id,
            cast["file"].file_id,
            Role.READER,
            LinkExpiry.NEVER,
            BASE_NOW,
        )


# ---------------------------------------------------------------- resolving

def test_rune_keeper_link_resolves_live_before_expiry():
    cast, _grants, service = make_service()
    _link, raw_token = mint_rune_keeper_link(cast, service)
    landing = service.resolve(raw_token, BASE_NOW + timedelta(days=1))
    assert landing.state is LinkState.LIVE
    assert landing.role is Role.RUNE_KEEPER


def test_rune_keeper_link_is_expired_exactly_at_expires_at():
    cast, _grants, service = make_service()
    link, raw_token = mint_rune_keeper_link(cast, service)
    assert link.expires_at is not None
    just_before = service.resolve(raw_token, link.expires_at - timedelta(seconds=1))
    assert just_before.state is LinkState.LIVE
    at_boundary = service.resolve(raw_token, link.expires_at)
    assert at_boundary.state is LinkState.EXPIRED


def test_expired_landing_died_at_is_mint_time_plus_seven_days_and_names_owner():
    cast, _grants, service = make_service()
    link, raw_token = mint_rune_keeper_link(
        cast, service, expiry=LinkExpiry.SEVEN_DAYS, now=BASE_NOW
    )
    expected_death = BASE_NOW + timedelta(days=7)
    assert link.expires_at == expected_death
    landing = service.resolve(raw_token, expected_death + timedelta(days=1))
    assert landing.state is LinkState.EXPIRED
    assert landing.died_at == expected_death
    assert landing.owner is not None
    assert landing.owner.account_id == cast["file"].owner_id
    assert landing.owner.account_id == cast["owner"].account_id


def test_never_link_still_live_far_in_the_future():
    cast, _grants, service = make_service()
    _link, raw_token = service.mint(
        cast["owner"].account_id,
        cast["file"].file_id,
        Role.READER,
        LinkExpiry.NEVER,
        BASE_NOW,
    )
    landing = service.resolve(raw_token, BASE_NOW + timedelta(days=3650))
    assert landing.state is LinkState.LIVE


def test_revoked_link_resolves_revoked():
    cast, _grants, service = make_service()
    link, raw_token = mint_rune_keeper_link(cast, service)
    service.revoke_link(cast["owner"].account_id, link.link_id, BASE_NOW)
    landing = service.resolve(raw_token, BASE_NOW + timedelta(hours=1))
    assert landing.state is LinkState.REVOKED


def test_unknown_token_resolves_not_found():
    _cast, _grants, service = make_service()
    unknown_token = "invented-unknown-" + uuid.uuid4().hex
    landing = service.resolve(unknown_token, BASE_NOW)
    assert landing.state is LinkState.NOT_FOUND


# ----------------------------------------------------------------- claiming

def test_claim_by_friend_on_live_rune_keeper_link_returns_grant():
    cast, _grants, service = make_service()
    link, raw_token = mint_rune_keeper_link(cast, service)
    grant = service.claim(cast["friend"].account_id, raw_token, BASE_NOW)
    assert isinstance(grant, Grant)
    assert grant.holder_id == cast["friend"].account_id
    assert grant.file_id == cast["file"].file_id
    assert grant.role is Role.RUNE_KEEPER
    assert grant.granted_by_id == link.created_by_id
    assert grant.granted_by_id == cast["owner"].account_id


def test_claim_on_expired_link_is_not_permitted():
    cast, _grants, service = make_service()
    link, raw_token = mint_rune_keeper_link(cast, service)
    assert link.expires_at is not None
    with pytest.raises(NotPermitted):
        service.claim(cast["friend"].account_id, raw_token, link.expires_at)


def test_claim_by_owner_is_self_grant_refused():
    cast, _grants, service = make_service()
    _link, raw_token = mint_rune_keeper_link(cast, service)
    with pytest.raises(SelfGrantRefused):
        service.claim(cast["owner"].account_id, raw_token, BASE_NOW)


# -------------------------------------------------------------- token storage

def test_stored_link_share_holds_only_sha256_of_raw_token():
    cast, _grants, service = make_service()
    link, raw_token = mint_rune_keeper_link(cast, service)
    raw_bytes = raw_token.encode("utf-8") if isinstance(raw_token, str) else bytes(raw_token)
    expected_hash = hashlib.sha256(raw_bytes).hexdigest()
    assert link.token_hash != raw_token
    assert link.token_hash == expected_hash
    stored = service.links_for_file(cast["file"].file_id)
    assert link.link_id in [item.link_id for item in stored]
    for item in stored:
        if item.link_id == link.link_id:
            assert item.token_hash == expected_hash
            assert item.token_hash != raw_token
