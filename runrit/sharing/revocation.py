"""WS-7 revocation — the revoke flow and the revoked editor's kind
landing (DESIGN §7.1).

Revocation rights follow the narrowest reading recorded as flagged
assumption 1 in docs/ws7-contracts.md: the owner may revoke any grant;
a Steward (a holder whose role carries Power.GRANT_ONWARD) may revoke
only grants they themselves made (granted_by_id == actor_id); anyone
else is refused with NotPermitted.

The owner is listed first in the holders list, marked with gold, and
cannot be revoked (§7.1): revoking the owner is refused with
OwnerRevocationRefused, before any grant lookup.

On a successful revocation the grant is removed from the grant store
first, then — if an EditorSessions surface was supplied — the revoked
holder's open editor is landed at once via
``sessions.land_revoked_editor(...)``: its view becomes read-only, the
words say the grant was withdrawn, and an unsaved cache is offered back
as a copy (Law 3 — even the revoked are not punished). With no open
session the landing is None and the revocation still succeeds.

Time is always passed in explicitly (`now`), per contracts.py.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional, Protocol, runtime_checkable

from .contracts import (
    AccountRegistry,
    EditorLanding,
    EditorSessions,
    FileStore,
    Grant,
    GrantNotFound,
    NotPermitted,
    OwnerRevocationRefused,
    Power,
    RevocationNotice,
    role_has,
)

try:  # grants.py is a sibling WS-7 slice; import its store for typing.
    from .grants import GrantStore
except ImportError:  # pragma: no cover - grants.py not yet landed here
    @runtime_checkable
    class GrantStore(Protocol):  # type: ignore[no-redef]
        """Fallback shape used until grants.py lands in this tree.

        The service below speaks to the store duck-typed (see
        _find_grant / _remove_grant), so any store exposing a lookup
        and a removal under the usual names works.
        """
        def get(self, file_id: str, holder_id: str) -> Optional[Grant]: ...
        def remove(self, file_id: str, holder_id: str) -> None: ...


def _find_grant(grants, file_id: str, holder_id: str) -> Optional[Grant]:
    """Look up one grant, tolerating the store's naming until grants.py
    settles. Supports get_grant / get / lookup / find / grant_for /
    get_by_holder, a plain dict keyed by (file_id, holder_id), and a
    store exposing a `.grants` mapping."""
    for name in ("get_grant", "get", "lookup", "find", "grant_for",
                 "get_by_holder"):
        method = getattr(grants, name, None)
        if callable(method):
            try:
                return method(file_id, holder_id)
            except TypeError:
                continue
    mapping = grants if isinstance(grants, dict) else getattr(grants, "grants", None)
    if isinstance(mapping, dict):
        return mapping.get((file_id, holder_id))
    return None


def _remove_grant(grants, file_id: str, holder_id: str) -> None:
    """Remove one grant, tolerating the store's naming (see _find_grant).
    Supports remove / revoke / delete / discard / remove_grant /
    delete_grant / pop, and dict-backed stores."""
    for name in ("remove", "revoke", "delete", "discard",
                 "remove_grant", "delete_grant", "pop"):
        method = getattr(grants, name, None)
        if callable(method):
            try:
                method(file_id, holder_id)
                return
            except TypeError:
                continue
            except KeyError:
                return
    mapping = grants if isinstance(grants, dict) else getattr(grants, "grants", None)
    if isinstance(mapping, dict):
        mapping.pop((file_id, holder_id), None)
        return
    raise TypeError("grant store offers no way to remove a grant")


class RevocationService:
    """The revoke flow of §7.1, against the contract spine.

    registry / store follow the contracts.py protocols (AccountRegistry
    / FileStore); grants is grants.py's GrantStore; sessions follows
    contracts.EditorSessions or is None.
    """

    def __init__(self, registry: AccountRegistry, store: FileStore,
                 grants: GrantStore,
                 sessions: Optional[EditorSessions] = None) -> None:
        self._registry = registry
        self._store = store
        self._grants = grants
        self._sessions = sessions

    # ------------------------------------------------------------- helpers

    def _owner_id(self, file_id: str) -> Optional[str]:
        owner_of = getattr(self._store, "owner_of", None)
        if callable(owner_of):
            owner = owner_of(file_id)
            if owner is not None:
                return owner
        get_file = getattr(self._store, "get_file", None)
        if callable(get_file):
            file_ref = get_file(file_id)
            if file_ref is not None:
                return file_ref.owner_id
        return None

    def _is_owner(self, actor_id: str, file_id: str) -> bool:
        owner_id = self._owner_id(file_id)
        return owner_id is not None and actor_id == owner_id

    def _actor_is_steward(self, actor_id: str, file_id: str) -> bool:
        actor_grant = _find_grant(self._grants, file_id, actor_id)
        return actor_grant is not None and role_has(actor_grant.role, Power.GRANT_ONWARD)

    # -------------------------------------------------------------- revoke

    def revoke(self, actor_id: str, file_id: str, holder_id: str,
               now: datetime) -> tuple[RevocationNotice, Optional[EditorLanding]]:
        # §7.1: the owner is listed first and cannot be revoked.
        if self._is_owner(holder_id, file_id):
            raise OwnerRevocationRefused(
                "the owner cannot be revoked")

        grant = _find_grant(self._grants, file_id, holder_id)
        if grant is None:
            raise GrantNotFound(
                f"no grant for holder {holder_id!r} on file {file_id!r}")

        # Flagged assumption 1 (docs/ws7-contracts.md): the owner may
        # revoke any grant; a Steward may revoke only grants they
        # themselves made; anyone else is not permitted.
        if self._is_owner(actor_id, file_id):
            pass
        elif self._actor_is_steward(actor_id, file_id) and grant.granted_by_id == actor_id:
            pass
        else:
            raise NotPermitted(
                f"{actor_id!r} may not revoke this grant")

        _remove_grant(self._grants, file_id, holder_id)

        notice = RevocationNotice(
            file_id=file_id,
            holder_id=holder_id,
            revoked_by_id=actor_id,
            at=now,
        )

        landing: Optional[EditorLanding] = None
        if self._sessions is not None:
            landing = self._sessions.land_revoked_editor(file_id, holder_id, notice)
        return (notice, landing)
