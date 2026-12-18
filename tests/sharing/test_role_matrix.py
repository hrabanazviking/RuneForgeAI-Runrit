"""ROLE-MATRIX TESTS — DESIGN §7.2 role powers, exhaustive battery.

WS-7 (Sharing), against the WS-7 contract spine
(runrit/sharing/contracts.py: ROLE_POWERS, Power, Role, OWNER_ONLY_POWERS)
and the pinned sibling APIs:

- runrit.sharing.fixtures: seed_cast() -> dict(registry, store, sessions,
  owner, friend, agent, file)
- runrit.sharing.grants: GrantStore(); GrantService(registry, store, grants)
  with grant(actor_id, file_id, holder_name, role, now),
  can(file_id, account_id, power), effective_role(file_id, account_id),
  holders(file_id).

§7.2, in one breath: Reader reads and takes copies. Rune-keeper also
carves (edits) and cuts stones (creates versions by saving). Steward
also grants onward and restores stones. Only the owner moves a file to
Trash or changes its name-path in the Store.

For EACH role, the role is granted to the friend (a human holder) AND
separately to the agent seat (agent holders are first-class, §7.1), and
can() is asserted for every Power in the enum against ROLE_POWERS
membership — the full matrix, for both holder kinds alike.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing.contracts import (
    OWNER_ONLY_POWERS,
    ROLE_POWERS,
    Power,
    Role,
)
from runrit.sharing.fixtures import seed_cast
from runrit.sharing.grants import GrantService, GrantStore

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

ALL_ROLES = list(Role)
ALL_POWERS = list(Power)


# ---------------------------------------------------------------- helpers

def _field(obj, name):
    """Read a field from a dict or an object (cast entries / refs)."""
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _account_id(account):
    return _field(account, "account_id")


def _hall_name(account):
    return _field(account, "hall_name")


def _file_id(file_ref):
    return _field(file_ref, "file_id")


def _cast_and_service():
    cast = seed_cast()
    service = GrantService(cast["registry"], cast["store"], GrantStore())
    return cast, service


def _grant(cast, service, holder_key, role):
    """Owner grants `role` on the seeded file to cast[holder_key]."""
    holder = cast[holder_key]
    return service.grant(
        _account_id(cast["owner"]),
        _file_id(cast["file"]),
        _hall_name(holder),
        role,
        NOW,
    )


# ------------------------------------------------------- the full matrix

@pytest.mark.parametrize("role", ALL_ROLES, ids=[r.value for r in ALL_ROLES])
@pytest.mark.parametrize("holder_key", ["friend", "agent"])
def test_role_matrix_human_and_agent_holders(role, holder_key):
    """Every Power x every Role, for a human holder and an agent holder.

    can() must equal ROLE_POWERS membership exactly — no more, no less.
    A fresh cast per case, so the friend case and the agent case are
    granted separately and never contaminate each other.
    """
    cast, service = _cast_and_service()
    holder = cast[holder_key]
    holder_id = _account_id(holder)
    file_id = _file_id(cast["file"])

    _grant(cast, service, holder_key, role)

    assert service.effective_role(file_id, holder_id) == role
    for power in ALL_POWERS:
        expected = power in ROLE_POWERS[role]
        actual = service.can(file_id, holder_id, power)
        assert actual == expected, (
            f"holder={holder_key} role={role.value} power={power.value}: "
            f"can()={actual}, ROLE_POWERS membership={expected}"
        )


@pytest.mark.parametrize("role", ALL_ROLES, ids=[r.value for r in ALL_ROLES])
@pytest.mark.parametrize("holder_key", ["friend", "agent"])
def test_granted_holder_appears_in_holders(role, holder_key):
    cast, service = _cast_and_service()
    holder_id = _account_id(cast[holder_key])
    file_id = _file_id(cast["file"])

    _grant(cast, service, holder_key, role)

    holder_ids = [
        _account_id(_field(view, "account")) for view in service.holders(file_id)
    ]
    assert holder_id in holder_ids


@pytest.mark.parametrize("holder_key", ["friend", "agent"])
def test_ungranted_holder_has_no_powers(holder_key):
    """Before any grant, neither the friend nor the agent seat can do
    anything — a seat/holder existing is not itself a grant."""
    cast, service = _cast_and_service()
    holder_id = _account_id(cast[holder_key])
    file_id = _file_id(cast["file"])

    assert service.effective_role(file_id, holder_id) is None
    for power in ALL_POWERS:
        assert service.can(file_id, holder_id, power) is False


# ------------------------------------------------------------------ owner

def test_owner_can_every_power_with_no_grant():
    """The owner needs no grant at all: every Power, straight away."""
    cast, service = _cast_and_service()
    owner_id = _account_id(cast["owner"])
    file_id = _file_id(cast["file"])

    for power in ALL_POWERS:
        assert service.can(file_id, owner_id, power) is True, (
            f"owner can() must be True for {power.value} with no grant"
        )


# --------------------------------------------------------------- stranger

def test_stranger_can_nothing():
    """An account with no grant (and not the owner) can do nothing."""
    cast, service = _cast_and_service()
    file_id = _file_id(cast["file"])
    # An id that is none of the seeded cast and holds no grant.
    stranger_id = "stranger-no-grant"

    assert stranger_id not in {
        _account_id(cast["owner"]),
        _account_id(cast["friend"]),
        _account_id(cast["agent"]),
    }
    assert service.effective_role(file_id, stranger_id) is None
    for power in ALL_POWERS:
        assert service.can(file_id, stranger_id, power) is False, (
            f"stranger can() must be False for {power.value}"
        )


# ------------------------------------------------- the ladder (pure spine)

def test_role_powers_ladder_is_monotonic():
    """Reader ⊂ Rune-keeper ⊂ Steward — strict, monotonic (§7.2)."""
    reader = ROLE_POWERS[Role.READER]
    keeper = ROLE_POWERS[Role.RUNE_KEEPER]
    steward = ROLE_POWERS[Role.STEWARD]

    assert reader < keeper, "Reader powers must be a strict subset of Rune-keeper's"
    assert keeper < steward, "Rune-keeper powers must be a strict subset of Steward's"
    assert reader < steward
    # The exact rungs §7.2 names:
    assert reader == frozenset({Power.READ, Power.TAKE_COPY})
    assert keeper - reader == frozenset({Power.CARVE, Power.CUT_STONE})
    assert steward - keeper == frozenset({Power.GRANT_ONWARD, Power.RESTORE_STONE})
    # Every Power in the enum is carried by the top rung.
    assert steward == frozenset(ALL_POWERS)


def test_owner_only_powers_never_in_any_role():
    """OWNER_ONLY_POWERS (§7.2: trash, rename_path) appear in no role."""
    assert OWNER_ONLY_POWERS == frozenset({"trash", "rename_path"})
    for role, powers in ROLE_POWERS.items():
        # As enum members, as values, and as names — no representation
        # of an owner-only power may slip into a role's power set.
        assert OWNER_ONLY_POWERS.isdisjoint(powers), role
        assert OWNER_ONLY_POWERS.isdisjoint({p.value for p in powers}), role
        assert OWNER_ONLY_POWERS.isdisjoint({p.name.lower() for p in powers}), role
        assert "trash" not in {p.value for p in powers}
        assert "rename_path" not in {p.value for p in powers}


def test_every_role_power_is_a_real_power():
    """ROLE_POWERS covers exactly the three roles, with Power members."""
    assert set(ROLE_POWERS.keys()) == set(ALL_ROLES)
    for role, powers in ROLE_POWERS.items():
        assert powers, f"{role.value} must carry at least one power"
        for power in powers:
            assert isinstance(power, Power)
