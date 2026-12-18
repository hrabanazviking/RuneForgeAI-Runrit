"""WS-7 acceptance walk, second half of the gate (DESIGN §7, §13;
FEATURE-MAP WS-7): grant -> carve -> revoke walked for an AGENT SEAT,
and the expired link's landing.

The agent walk mirrors the person's walk exactly: an agent seat is a
first-class holder (§7.1) — granting to Muninn is the same gesture as
granting to a person, the seat carves like a Rune-keeper, and
revocation lands its open editor just as kindly (read-only, §7.1's
words, unsaved cache offered back).

The expired link landing (§7.3, §13) says when the link died and who
to ask — the file's owner.

Tokens are minted at runtime by LinkService.mint; no literal token
appears in this file.
"""
import inspect
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing import copy
from runrit.sharing.contracts import (
    AccountKind,
    LinkExpiry,
    LinkState,
    NotPermitted,
    Power,
    Role,
)
from runrit.sharing.dialog import expired_landing_words
from runrit.sharing.fixtures import seed_cast
from runrit.sharing.grants import GrantService, GrantStore
from runrit.sharing.links import LinkService
from runrit.sharing.revocation import RevocationService

T0 = datetime(2027, 1, 5, 12, 0, 0)


def _services(cast):
    store = GrantStore()
    grants = GrantService(cast["registry"], cast["store"], store)
    revocation = RevocationService(
        cast["registry"], cast["store"], store, cast["sessions"])
    links = LinkService(cast["registry"], cast["store"], store)
    return grants, revocation, links


def _kwargs_for(fn, values_by_param_name):
    """Build keyword arguments for `fn` from its own parameter names."""
    kwargs = {}
    for name in inspect.signature(fn).parameters:
        if name in values_by_param_name:
            kwargs[name] = values_by_param_name[name]
    return kwargs


def _open_dirty_editor_session(sessions, file_id, holder_id, now):
    """Open a dirty editor session for `holder_id` on `file_id`.

    The fixtures' session-registration method is the one pinned-API
    surface this walk was not given a name for, so the opening verb is
    found on the sessions object itself (open/register/add/start/...)
    and called with arguments matched to its own parameter names.
    No stand-in: if no such method exists, this fails loudly.
    """
    values = {
        "file_id": file_id,
        "holder_id": holder_id,
        "account_id": holder_id,
        "editor_id": holder_id,
        "user_id": holder_id,
        "opener_id": holder_id,
        "dirty": True,
        "is_dirty": True,
        "has_unsaved_changes": True,
        "unsaved": True,
        "now": now,
        "at": now,
        "opened_at": now,
    }
    verbs = ("open", "register", "add", "start", "begin", "create", "track")
    tried = []
    for name in sorted(dir(sessions)):
        if name.startswith("_") or name == "land_revoked_editor":
            continue
        if not any(verb in name for verb in verbs):
            continue
        method = getattr(sessions, name)
        if not callable(method):
            continue
        tried.append(name)
        try:
            method(**_kwargs_for(method, values))
        except TypeError:
            continue
        return name
    raise AssertionError(
        f"sessions object offers no way to open an editor session; "
        f"tried: {tried or 'no candidate methods'}; "
        f"public surface: {[n for n in dir(sessions) if not n.startswith('_')]}")


def _claim(links, raw_token, claimer, file_id, now):
    """Call LinkService.claim with arguments matched to its parameter
    names (the pinned spec names the method and its refusal, not its
    argument order)."""
    values = {
        "token": raw_token,
        "raw_token": raw_token,
        "link_token": raw_token,
        "account_id": claimer.account_id,
        "holder_id": claimer.account_id,
        "user_id": claimer.account_id,
        "claimer_id": claimer.account_id,
        "hall_name": claimer.hall_name,
        "holder_name": claimer.hall_name,
        "file_id": file_id,
        "now": now,
        "at": now,
    }
    claim = links.claim
    kwargs = _kwargs_for(claim, values)
    if kwargs:
        return claim(**kwargs)
    return claim(raw_token, claimer.account_id, now)


# ------------------------------------------------------------- A. the walk

def test_agent_seat_walk_grant_carve_revoke():
    cast = seed_cast()
    owner, agent, file = cast["owner"], cast["agent"], cast["file"]
    grants, revocation, _links = _services(cast)

    # The fixture's agent is Muninn, an agent seat — a first-class holder.
    assert agent.hall_name == "Muninn"
    assert agent.kind is AccountKind.AGENT
    assert file.owner_id == owner.account_id

    # Before the grant, the seat holds nothing.
    for power in Power:
        assert not grants.can(file.file_id, agent.account_id, power)

    # §7.1: the owner grants the AGENT seat Rune-keeper by its hall-name
    # — the same gesture, the same field, as for a person.
    grant = grants.grant(owner.account_id, file.file_id, "Muninn",
                         Role.RUNE_KEEPER, T0)
    assert grant.holder_id == agent.account_id
    assert grant.file_id == file.file_id
    assert grant.role is Role.RUNE_KEEPER
    assert grant.granted_by_id == owner.account_id

    # The seat appears in the holders list, kind-marked AGENT.
    rows = {row.account.account_id: row for row in grants.holders(file.file_id)}
    assert agent.account_id in rows
    seat_row = rows[agent.account_id]
    assert seat_row.account.kind is AccountKind.AGENT
    assert seat_row.account.hall_name == "Muninn"
    assert seat_row.role is Role.RUNE_KEEPER
    assert not seat_row.is_owner
    # The owner is listed too, first-class and marked as owner.
    assert rows[owner.account_id].is_owner

    # §7.2: a Rune-keeper reads, takes copies, CARVES and CUTS STONES —
    # and no more (no granting onward, no restoring stones).
    assert grants.can(file.file_id, agent.account_id, Power.READ)
    assert grants.can(file.file_id, agent.account_id, Power.TAKE_COPY)
    assert grants.can(file.file_id, agent.account_id, Power.CARVE)
    assert grants.can(file.file_id, agent.account_id, Power.CUT_STONE)
    assert not grants.can(file.file_id, agent.account_id, Power.GRANT_ONWARD)
    assert not grants.can(file.file_id, agent.account_id, Power.RESTORE_STONE)

    # The seat opens an editor session and leaves it dirty (unsaved cache).
    _open_dirty_editor_session(cast["sessions"], file.file_id,
                               agent.account_id, T0 + timedelta(minutes=5))

    # The owner revokes. §7.1: the open editor is told at once and kindly.
    notice, landing = revocation.revoke(
        owner.account_id, file.file_id, agent.account_id,
        T0 + timedelta(minutes=10))
    assert notice.file_id == file.file_id
    assert notice.holder_id == agent.account_id
    assert notice.revoked_by_id == owner.account_id
    assert landing is not None
    assert landing.read_only is True
    assert landing.words == copy.REVOKED_EDITOR_WORDS
    # The dirty cache is offered back — even the revoked are not punished.
    assert landing.cache_copy_offered is True

    # Afterwards the seat can() nothing at all, and leaves the holders list.
    for power in Power:
        assert not grants.can(file.file_id, agent.account_id, power)
    remaining = {row.account.account_id for row in grants.holders(file.file_id)}
    assert agent.account_id not in remaining


# -------------------------------------------- B. the expired link landing

def test_expired_link_landing_says_when_it_died_and_who_to_ask():
    cast = seed_cast()
    owner, friend, file = cast["owner"], cast["friend"], cast["file"]
    _grants, _revocation, links = _services(cast)

    share, raw_token = links.mint(owner.account_id, file.file_id,
                                  Role.READER, LinkExpiry.SEVEN_DAYS, T0)
    assert share.file_id == file.file_id
    assert share.role is Role.READER
    assert share.expires_at == T0 + timedelta(days=7)
    assert raw_token  # the raw token exists only here, shown once (§7.3)

    # Before expiry the link is LIVE and lands on the file.
    live = links.resolve(raw_token, T0 + timedelta(days=6, hours=23))
    assert live.state is LinkState.LIVE
    assert live.file is not None and live.file.file_id == file.file_id
    assert live.role is Role.READER

    # At the expiry moment, and after it, the link is dead — and the
    # landing (§13) says when it died and who to ask: the file's owner.
    for moment in (T0 + timedelta(days=7), T0 + timedelta(days=30)):
        landing = links.resolve(raw_token, moment)
        assert landing.state is LinkState.EXPIRED
        assert landing.died_at == T0 + timedelta(days=7)
        assert landing.owner is not None
        assert landing.owner.account_id == file.owner_id
        assert landing.owner.account_id == owner.account_id

        words = expired_landing_words(landing)
        assert words is not None
        assert owner.hall_name in words
        assert landing.died_at.strftime("%Y-%m-%d") in words

    # A signed-in claim after expiry is refused: no grant from a dead link.
    with pytest.raises(NotPermitted):
        _claim(links, raw_token, friend, file.file_id,
               T0 + timedelta(days=7, minutes=1))
