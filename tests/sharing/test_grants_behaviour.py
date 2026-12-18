"""WS-7 grant / revoke behaviour tests (DESIGN §7.1, §7.2, §13).

Targets only the pinned WS-7 APIs:
- runrit.sharing.fixtures.seed_cast()
- runrit.sharing.grants.GrantStore / GrantService
- runrit.sharing.revocation.RevocationService
- errors and copy from runrit.sharing.contracts / runrit.sharing.copy

No stand-ins for sibling modules are provided here; if fixtures, grants
or revocation are not yet present in this worktree the imports fail
honestly at collection time.
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing import copy
from runrit.sharing.contracts import (
    AccountKind,
    GrantNotFound,
    HolderNotFound,
    NotPermitted,
    OwnerRevocationRefused,
    Role,
    SelfGrantRefused,
)
from runrit.sharing.fixtures import seed_cast
from runrit.sharing.grants import GrantService, GrantStore
from runrit.sharing.revocation import RevocationService

T0 = datetime(2026, 1, 1, 12, 0, 0)
T1 = T0 + timedelta(hours=1)
T2 = T0 + timedelta(hours=2)


def _get(cast, key):
    """seed_cast() is specified as returning a dict; tolerate a namespace."""
    if isinstance(cast, dict):
        return cast[key]
    return getattr(cast, key)


@pytest.fixture()
def cast():
    return seed_cast()


@pytest.fixture()
def services(cast):
    registry = _get(cast, "registry")
    store = _get(cast, "store")
    sessions = _get(cast, "sessions")
    grants = GrantStore()
    grant_service = GrantService(registry, store, grants)
    revocation_service = RevocationService(registry, store, grants, sessions)
    return grant_service, revocation_service


def _owner(cast):
    return _get(cast, "owner")


def _friend(cast):
    return _get(cast, "friend")


def _agent(cast):
    return _get(cast, "agent")


def _file(cast):
    return _get(cast, "file")


# ---------------------------------------------------------------- grant

def test_grant_by_owner_to_a_person(cast, services):
    grant_service, _ = services
    owner, friend, file = _owner(cast), _friend(cast), _file(cast)

    grant = grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.READER, T0
    )

    assert grant.file_id == file.file_id
    assert grant.holder_id == friend.account_id
    assert grant.role is Role.READER
    assert grant.granted_by_id == owner.account_id
    assert grant.created_at == T0
    assert grant_service.effective_role(file.file_id, friend.account_id) is Role.READER


def test_grant_by_owner_to_an_agent_seat_is_same_gesture(cast, services):
    grant_service, _ = services
    owner, agent, file = _owner(cast), _agent(cast), _file(cast)
    assert agent.kind is AccountKind.AGENT

    grant = grant_service.grant(
        owner.account_id, file.file_id, agent.hall_name, Role.RUNE_KEEPER, T0
    )

    assert grant.holder_id == agent.account_id
    assert grant.role is Role.RUNE_KEEPER
    assert grant.granted_by_id == owner.account_id
    assert grant_service.effective_role(file.file_id, agent.account_id) is Role.RUNE_KEEPER


def test_grant_announcement_copy_for_rune_keeper(cast):
    friend = _friend(cast)
    announcement = copy.grant_announcement(friend.hall_name, Role.RUNE_KEEPER)
    assert announcement == copy.grant_announcement(friend.hall_name, Role.RUNE_KEEPER)
    assert "may now carve" in announcement
    # The exact DESIGN §7.1 pattern: "Granted — <name> may now carve this file."
    assert announcement == f"Granted — {friend.hall_name} may now carve this file."


def test_grant_unknown_name_raises_holder_not_found(cast, services):
    grant_service, _ = services
    owner, file = _owner(cast), _file(cast)

    with pytest.raises(HolderNotFound):
        grant_service.grant(
            owner.account_id, file.file_id, "NoSuchHolderInThisHall", Role.READER, T0
        )


def test_grant_to_owner_themselves_raises_self_grant_refused(cast, services):
    grant_service, _ = services
    owner, file = _owner(cast), _file(cast)

    with pytest.raises(SelfGrantRefused):
        grant_service.grant(
            owner.account_id, file.file_id, owner.hall_name, Role.READER, T0
        )


def test_rune_keeper_holder_cannot_grant_onward(cast, services):
    grant_service, _ = services
    owner, friend, agent, file = _owner(cast), _friend(cast), _agent(cast), _file(cast)
    grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.RUNE_KEEPER, T0
    )

    with pytest.raises(NotPermitted):
        grant_service.grant(
            friend.account_id, file.file_id, agent.hall_name, Role.READER, T1
        )


def test_steward_holder_can_grant_onward(cast, services):
    grant_service, _ = services
    owner, friend, agent, file = _owner(cast), _friend(cast), _agent(cast), _file(cast)
    grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.STEWARD, T0
    )

    grant = grant_service.grant(
        friend.account_id, file.file_id, agent.hall_name, Role.READER, T1
    )

    assert grant.holder_id == agent.account_id
    assert grant.role is Role.READER
    assert grant.granted_by_id == friend.account_id
    assert grant_service.effective_role(file.file_id, agent.account_id) is Role.READER


def test_regrant_changes_role_but_keeps_granted_by_and_created_at(cast, services):
    grant_service, _ = services
    owner, friend, file = _owner(cast), _friend(cast), _file(cast)

    first = grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.READER, T0
    )
    second = grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.STEWARD, T1
    )

    assert second.role is Role.STEWARD
    assert grant_service.effective_role(file.file_id, friend.account_id) is Role.STEWARD
    assert second.granted_by_id == first.granted_by_id == owner.account_id
    assert second.created_at == first.created_at == T0


def test_change_role_on_missing_grant_raises_grant_not_found(cast, services):
    grant_service, _ = services
    owner, friend, file = _owner(cast), _friend(cast), _file(cast)

    with pytest.raises(GrantNotFound):
        grant_service.change_role(
            owner.account_id, file.file_id, friend.account_id, Role.STEWARD, T0
        )


# --------------------------------------------------------------- holders

def test_holders_owner_first(cast, services):
    grant_service, _ = services
    owner, friend, file = _owner(cast), _friend(cast), _file(cast)
    grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.READER, T0
    )

    holders = grant_service.holders(file.file_id)

    assert holders, "holders list must not be empty"
    assert holders[0].is_owner is True
    assert holders[0].account.account_id == owner.account_id
    holder_ids = [h.account.account_id for h in holders]
    assert friend.account_id in holder_ids


# ------------------------------------------------------------- revocation

def test_owner_cannot_be_revoked(cast, services):
    _, revocation_service = services
    owner, file = _owner(cast), _file(cast)

    with pytest.raises(OwnerRevocationRefused):
        revocation_service.revoke(owner.account_id, file.file_id, owner.account_id, T0)


def test_revoke_by_owner_removes_grant(cast, services):
    grant_service, revocation_service = services
    owner, friend, file = _owner(cast), _friend(cast), _file(cast)
    grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.RUNE_KEEPER, T0
    )
    assert grant_service.effective_role(file.file_id, friend.account_id) is Role.RUNE_KEEPER

    notice, _landing = revocation_service.revoke(
        owner.account_id, file.file_id, friend.account_id, T1
    )

    assert notice.file_id == file.file_id
    assert notice.holder_id == friend.account_id
    assert notice.revoked_by_id == owner.account_id
    assert notice.at == T1
    assert grant_service.effective_role(file.file_id, friend.account_id) is None


def test_revoke_missing_grant_raises_grant_not_found(cast, services):
    _, revocation_service = services
    owner, friend, file = _owner(cast), _friend(cast), _file(cast)

    with pytest.raises(GrantNotFound):
        revocation_service.revoke(owner.account_id, file.file_id, friend.account_id, T0)


def test_steward_revoking_grant_they_made_succeeds(cast, services):
    grant_service, revocation_service = services
    owner, friend, agent, file = _owner(cast), _friend(cast), _agent(cast), _file(cast)
    grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.STEWARD, T0
    )
    grant_service.grant(
        friend.account_id, file.file_id, agent.hall_name, Role.READER, T1
    )

    notice, _landing = revocation_service.revoke(
        friend.account_id, file.file_id, agent.account_id, T2
    )

    assert notice.holder_id == agent.account_id
    assert notice.revoked_by_id == friend.account_id
    assert grant_service.effective_role(file.file_id, agent.account_id) is None


def test_steward_revoking_owner_made_grant_raises_not_permitted(cast, services):
    grant_service, revocation_service = services
    owner, friend, agent, file = _owner(cast), _friend(cast), _agent(cast), _file(cast)
    grant_service.grant(
        owner.account_id, file.file_id, friend.hall_name, Role.STEWARD, T0
    )
    # This grant was made by the owner, not by the steward.
    grant_service.grant(
        owner.account_id, file.file_id, agent.hall_name, Role.READER, T1
    )

    with pytest.raises(NotPermitted):
        revocation_service.revoke(friend.account_id, file.file_id, agent.account_id, T2)

    # The failed revocation must not have removed the grant.
    assert grant_service.effective_role(file.file_id, agent.account_id) is Role.READER
