"""WS-7 Grants Core — the grant store and grant service (DESIGN §7).

Implements the pinned GrantStore / GrantService API that the other
WS-7 slices are written against. Time is always passed in explicitly
(`now`), matching contracts.py.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Optional

from .contracts import (
    AccountRegistry,
    FileRef,
    FileStore,
    Grant,
    GrantNotFound,
    HolderNotFound,
    HolderView,
    NotPermitted,
    Power,
    Role,
    SelfGrantRefused,
    SharingError,
    role_has,
)


class GrantStore:
    """In-memory store of grants, keyed by (file_id, holder_id)."""

    def __init__(self) -> None:
        self._grants: dict[tuple[str, str], Grant] = {}

    def add(self, grant: Grant) -> Grant:
        self._grants[(grant.file_id, grant.holder_id)] = grant
        return grant

    def get(self, file_id: str, holder_id: str) -> Optional[Grant]:
        return self._grants.get((file_id, holder_id))

    def remove(self, file_id: str, holder_id: str) -> Optional[Grant]:
        return self._grants.pop((file_id, holder_id), None)

    def for_file(self, file_id: str) -> list[Grant]:
        return [g for g in self._grants.values() if g.file_id == file_id]

    def for_holder(self, holder_id: str) -> list[Grant]:
        return [g for g in self._grants.values() if g.holder_id == holder_id]


class GrantService:
    """Granting, role changes, holder listing and power checks (§7)."""

    def __init__(self, registry: AccountRegistry, store: FileStore,
                 grants: GrantStore) -> None:
        self._registry = registry
        self._store = store
        self._grants = grants

    # ---------------------------------------------------------- helpers
    def _file_or_raise(self, file_id: str) -> FileRef:
        file_ref = self._store.get_file(file_id)
        if file_ref is None:
            raise SharingError("no such file")
        return file_ref

    def _assert_may_grant(self, actor_id: str, file_ref: FileRef) -> None:
        if actor_id == file_ref.owner_id:
            return
        grant = self._grants.get(file_ref.file_id, actor_id)
        if grant is not None and role_has(grant.role, Power.GRANT_ONWARD):
            return
        raise NotPermitted(
            "actor is neither the owner nor a holder who may grant onward"
        )

    # ------------------------------------------------------------ grant
    def grant(self, actor_id: str, file_id: str, holder_name: str,
              role: Role, now: datetime) -> Grant:
        file_ref = self._file_or_raise(file_id)
        holder = self._registry.get_by_name(holder_name)
        if holder is None:
            raise HolderNotFound(f"no account named {holder_name!r}")
        if holder.account_id == file_ref.owner_id:
            raise SelfGrantRefused("the owner already holds the file")
        self._assert_may_grant(actor_id, file_ref)
        existing = self._grants.get(file_id, holder.account_id)
        if existing is not None:
            # Re-granting to an existing holder changes their role only:
            # the original granted_by_id and created_at are kept.
            updated = replace(existing, role=role)
            return self._grants.add(updated)
        new_grant = Grant(
            file_id=file_id,
            holder_id=holder.account_id,
            role=role,
            granted_by_id=actor_id,
            created_at=now,
        )
        return self._grants.add(new_grant)

    def change_role(self, actor_id: str, file_id: str, holder_id: str,
                    role: Role, now: datetime) -> Grant:
        file_ref = self._file_or_raise(file_id)
        self._assert_may_grant(actor_id, file_ref)
        existing = self._grants.get(file_id, holder_id)
        if existing is None:
            raise GrantNotFound("no such grant")
        updated = replace(existing, role=role)
        return self._grants.add(updated)

    # ---------------------------------------------------------- holders
    def holders(self, file_id: str) -> list[HolderView]:
        file_ref = self._file_or_raise(file_id)
        views: list[HolderView] = []
        owner = self._registry.get_by_id(file_ref.owner_id)
        if owner is not None:
            views.append(HolderView(
                account=owner, role=None, is_owner=True, granted_by_id=None,
            ))
        grants = sorted(self._grants.for_file(file_id),
                        key=lambda g: g.created_at)
        for grant in grants:
            account = self._registry.get_by_id(grant.holder_id)
            if account is None:
                continue
            views.append(HolderView(
                account=account, role=grant.role, is_owner=False,
                granted_by_id=grant.granted_by_id,
            ))
        return views

    # ------------------------------------------------------------ checks
    def effective_role(self, file_id: str,
                       account_id: str) -> Optional[Role]:
        grant = self._grants.get(file_id, account_id)
        return grant.role if grant is not None else None

    def can(self, file_id: str, account_id: str, power: Power) -> bool:
        file_ref = self._store.get_file(file_id)
        if file_ref is not None and account_id == file_ref.owner_id:
            return True
        grant = self._grants.get(file_id, account_id)
        if grant is None:
            return False
        return role_has(grant.role, power)
