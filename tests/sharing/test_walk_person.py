"""WS-7 acceptance walk for a person — DESIGN §7, FEATURE-MAP WS-7.

One continuous narrative: the human friend Sigrun is granted Rune-keeper
by hall-name, carves (leaving a dirty editor cache), and is revoked.
The revoked editor lands read-only with §7.1's exact words and her
unsaved cache offered back to her (Law 3 — even the revoked are not
punished). After revocation she can do nothing and the holders list
shows only the owner.

Supporting walks: a clean (non-dirty) session is offered no cache
copy, and revoking a holder with no open session still succeeds with
no landing at all.

Built against the pinned sibling APIs (fixtures / grants / revocation);
this module imports them and never reimplements them.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing import copy
from runrit.sharing.contracts import Power, Role
from runrit.sharing.fixtures import seed_cast
from runrit.sharing.grants import GrantService, GrantStore
from runrit.sharing.revocation import RevocationService

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
LATER = NOW + timedelta(hours=1)

ALL_POWERS = (
    Power.READ,
    Power.TAKE_COPY,
    Power.CARVE,
    Power.CUT_STONE,
    Power.GRANT_ONWARD,
    Power.RESTORE_STONE,
)


def _world():
    """A fresh seeded cast wired to a grant service and a revoker
    sharing one grant store."""
    cast = seed_cast()
    grants = GrantStore()
    service = GrantService(cast["registry"], cast["store"], grants)
    revoker = RevocationService(
        cast["registry"], cast["store"], grants, cast["sessions"]
    )
    return cast, service, revoker


def _grant_sigrun_rune_keeper(cast, service):
    owner = cast["owner"]
    friend = cast["friend"]
    file = cast["file"]
    return service.grant(
        owner.account_id, file.file_id, friend.hall_name,
        Role.RUNE_KEEPER, NOW,
    )


def test_walk_person_grant_carve_revoke():
    cast, service, revoker = _world()
    owner = cast["owner"]
    friend = cast["friend"]
    file = cast["file"]
    sessions = cast["sessions"]

    # The friend in the cast is the human Sigrun (§7.1's story).
    assert friend.hall_name == "Sigrun"

    # 1. Before any grant: the friend can do nothing at all.
    assert service.can(file.file_id, friend.account_id, Power.READ) is False
    for power in ALL_POWERS:
        assert service.can(file.file_id, friend.account_id, power) is False
    assert service.effective_role(file.file_id, friend.account_id) is None

    # 2. The owner grants the friend Rune-keeper, by hall-name.
    grant = _grant_sigrun_rune_keeper(cast, service)
    assert grant.file_id == file.file_id
    assert grant.holder_id == friend.account_id
    assert grant.role is Role.RUNE_KEEPER
    assert grant.granted_by_id == owner.account_id

    # The change announces itself in §7.1's own words.
    announcement = copy.grant_announcement("Sigrun", Role.RUNE_KEEPER)
    assert announcement == copy.grant_announcement(
        friend.hall_name, Role.RUNE_KEEPER
    )
    assert announcement == "Granted \u2014 Sigrun may now carve this file."

    # 3. Rune-keeper (§7.2): reads, takes copies, carves, cuts stones —
    #    but never grants onward and never restores stones.
    assert service.effective_role(file.file_id, friend.account_id) is Role.RUNE_KEEPER
    assert service.can(file.file_id, friend.account_id, Power.READ) is True
    assert service.can(file.file_id, friend.account_id, Power.TAKE_COPY) is True
    assert service.can(file.file_id, friend.account_id, Power.CARVE) is True
    assert service.can(file.file_id, friend.account_id, Power.CUT_STONE) is True
    assert service.can(file.file_id, friend.account_id, Power.GRANT_ONWARD) is False
    assert service.can(file.file_id, friend.account_id, Power.RESTORE_STONE) is False

    # 4. The friend opens an editor session and leaves it dirty —
    #    an unsaved carving sitting in her cache.
    sessions.open_session(file.file_id, friend.account_id, dirty=False)
    sessions.set_dirty(file.file_id, friend.account_id, True)

    # 5. The owner revokes. Her open editor is told at once, kindly:
    #    read-only, §7.1's exact words, and the dirty cache offered back.
    notice, landing = revoker.revoke(
        owner.account_id, file.file_id, friend.account_id, LATER
    )
    assert notice.file_id == file.file_id
    assert notice.holder_id == friend.account_id
    assert notice.revoked_by_id == owner.account_id

    assert landing is not None
    assert landing.read_only is True
    assert landing.words == copy.REVOKED_EDITOR_WORDS
    assert landing.words == "Your grant was withdrawn by the owner"
    assert landing.cache_copy_offered is True

    # 6. After revocation: the friend can do nothing again, holds no
    #    role, and the holders list shows only the owner.
    for power in ALL_POWERS:
        assert service.can(file.file_id, friend.account_id, power) is False
    assert service.effective_role(file.file_id, friend.account_id) is None

    holders = service.holders(file.file_id)
    assert len(holders) == 1
    assert holders[0].is_owner is True
    assert holders[0].account.account_id == owner.account_id


def test_walk_person_clean_session_offers_no_cache_copy():
    cast, service, revoker = _world()
    owner = cast["owner"]
    friend = cast["friend"]
    file = cast["file"]
    sessions = cast["sessions"]

    _grant_sigrun_rune_keeper(cast, service)
    assert service.can(file.file_id, friend.account_id, Power.CARVE) is True

    # An open session, but clean: nothing unsaved in the cache.
    sessions.open_session(file.file_id, friend.account_id, dirty=False)

    notice, landing = revoker.revoke(
        owner.account_id, file.file_id, friend.account_id, LATER
    )
    assert notice.holder_id == friend.account_id

    # She still lands read-only with the same words — but with a clean
    # cache there is no copy to offer back.
    assert landing is not None
    assert landing.read_only is True
    assert landing.words == copy.REVOKED_EDITOR_WORDS
    assert landing.cache_copy_offered is False

    assert service.can(file.file_id, friend.account_id, Power.READ) is False
    assert service.effective_role(file.file_id, friend.account_id) is None


def test_walk_person_revoke_without_open_session_lands_nowhere():
    cast, service, revoker = _world()
    owner = cast["owner"]
    friend = cast["friend"]
    file = cast["file"]

    _grant_sigrun_rune_keeper(cast, service)
    assert service.can(file.file_id, friend.account_id, Power.READ) is True

    # No editor session was ever opened: revocation still succeeds,
    # and there is no editor to land, so the landing is None.
    notice, landing = revoker.revoke(
        owner.account_id, file.file_id, friend.account_id, LATER
    )
    assert notice.file_id == file.file_id
    assert notice.holder_id == friend.account_id
    assert notice.revoked_by_id == owner.account_id
    assert landing is None

    assert service.can(file.file_id, friend.account_id, Power.READ) is False
    assert service.effective_role(file.file_id, friend.account_id) is None
