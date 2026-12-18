import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing.contracts import Power, Role, role_has
from runrit.sharing import copy


def test_role_ladder_is_monotonic():
    assert role_has(Role.READER, Power.READ)
    assert not role_has(Role.READER, Power.CARVE)
    assert role_has(Role.RUNE_KEEPER, Power.CUT_STONE)
    assert not role_has(Role.RUNE_KEEPER, Power.GRANT_ONWARD)
    assert role_has(Role.STEWARD, Power.GRANT_ONWARD)
    assert role_has(Role.STEWARD, Power.RESTORE_STONE)


def test_link_warning_names_the_role():
    assert "Reader" in copy.link_warning(Role.READER)
    assert "signed in or not" in copy.link_warning(Role.RUNE_KEEPER)
