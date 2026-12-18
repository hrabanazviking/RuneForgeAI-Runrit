"""Link shares — capability links (DESIGN §7.3, §13, §14 decision 8).

A link is a bearer capability: anyone who holds it holds its role's
passage to the file, signed in or not. The raw token is shown once at
minting and never stored — only its SHA-256 hash lives in the
LinkShare. No link ever grants Steward (§7.3).
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import replace
from datetime import datetime
from typing import Optional

from .contracts import (
    LINK_EXPIRY_DELTAS,
    Account,
    FileRef,
    Grant,
    LinkExpiry,
    LinkLanding,
    LinkShare,
    LinkState,
    NotPermitted,
    Power,
    Role,
    SelfGrantRefused,
    SharingError,
    LinkRoleRefused,
    role_has,
)

try:  # grants.py is a sibling WS-7 slice; import for typing / identity.
    from .grants import GrantStore
except Exception:  # pragma: no cover - grants slice not yet landed
    GrantStore = object  # type: ignore[assignment,misc]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class LinkService:
    def __init__(self, registry, store, grants):
        self._registry = registry
        self._store = store
        self._grants = grants
        self._by_id: dict[str, LinkShare] = {}
        self._by_hash: dict[str, LinkShare] = {}

    # ---------------------------------------------------------- helpers
    def _file(self, file_id: str) -> Optional[FileRef]:
        try:
            return self._store.get_file(file_id)
        except Exception:
            return None

    def _owner_id(self, file_id: str) -> Optional[str]:
        owner = None
        try:
            owner = self._store.owner_of(file_id)
        except Exception:
            owner = None
        if owner is not None:
            return owner
        f = self._file(file_id)
        return f.owner_id if f is not None else None

    def _owner_account(self, file_id: str) -> Optional[Account]:
        oid = self._owner_id(file_id)
        if oid is None:
            return None
        try:
            return self._registry.get_by_id(oid)
        except Exception:
            return None

    def _grant_for(self, file_id: str, holder_id: str) -> Optional[Grant]:
        g = self._grants
        if g is None:
            return None
        for name in ("get", "get_grant", "find", "find_grant", "lookup", "get_for"):
            fn = getattr(g, name, None)
            if callable(fn):
                try:
                    result = fn(file_id, holder_id)
                except TypeError:
                    try:
                        result = fn(file_id=file_id, holder_id=holder_id)
                    except Exception:
                        continue
                except Exception:
                    continue
                if result is not None:
                    return result
        for name in ("grants_for_file", "for_file", "list_for_file", "by_file", "grants"):
            attr = getattr(g, name, None)
            items = None
            if callable(attr):
                try:
                    items = attr(file_id)
                except Exception:
                    items = None
            elif isinstance(attr, dict):
                val = attr.get((file_id, holder_id))
                if val is not None:
                    return val
                items = list(attr.values())
            elif isinstance(attr, (list, tuple, set)):
                items = list(attr)
            if items:
                for item in items:
                    if getattr(item, "file_id", None) == file_id and getattr(item, "holder_id", None) == holder_id:
                        return item
        return None

    def _add_grant(self, grant: Grant) -> None:
        g = self._grants
        if g is None:
            raise SharingError("no grant store configured")
        for name in ("add", "put", "save", "store", "add_grant", "append", "insert"):
            fn = getattr(g, name, None)
            if callable(fn):
                fn(grant)
                return
        attr = getattr(g, "grants", None)
        if isinstance(attr, dict):
            attr[(grant.file_id, grant.holder_id)] = grant
            return
        if isinstance(attr, list):
            attr.append(grant)
            return
        raise SharingError("grant store does not accept grants")

    def _find_by_token(self, token: str) -> Optional[LinkShare]:
        return self._by_hash.get(_token_hash(token))

    def _replace(self, link: LinkShare) -> LinkShare:
        self._by_id[link.link_id] = link
        self._by_hash[link.token_hash] = link
        return link

    # ------------------------------------------------------------- mint
    def mint(self, actor_id, file_id, role, expiry: LinkExpiry, now) -> tuple[LinkShare, str]:
        if role == Role.STEWARD:
            raise LinkRoleRefused("no link ever grants Steward")
        file_ref = self._file(file_id)
        if file_ref is None:
            raise SharingError(f"no such file: {file_id}")
        owner_id = self._owner_id(file_id)
        if actor_id != owner_id:
            grant = self._grant_for(file_id, actor_id)
            if grant is None or not role_has(grant.role, Power.GRANT_ONWARD):
                raise NotPermitted("only the owner or a holder who may grant onward may make a link")
        token = secrets.token_urlsafe(32)
        delta = LINK_EXPIRY_DELTAS[expiry]
        expires_at = now + delta if delta is not None else None
        link = LinkShare(
            link_id="lnk-" + uuid.uuid4().hex[:16],
            file_id=file_id,
            role=role,
            token_hash=_token_hash(token),
            created_by_id=actor_id,
            created_at=now,
            expires_at=expires_at,
            revoked_at=None,
        )
        self._by_id[link.link_id] = link
        self._by_hash[link.token_hash] = link
        return link, token

    # ---------------------------------------------------------- resolve
    def resolve(self, token, now) -> LinkLanding:
        link = self._find_by_token(token)
        if link is None:
            return LinkLanding(state=LinkState.NOT_FOUND)
        file_ref = self._file(link.file_id)
        owner = self._owner_account(link.file_id)
        if link.revoked_at is not None:
            return LinkLanding(state=LinkState.REVOKED, file=file_ref, owner=owner)
        if link.expires_at is not None and now >= link.expires_at:
            return LinkLanding(state=LinkState.EXPIRED, file=file_ref, owner=owner, died_at=link.expires_at)
        return LinkLanding(state=LinkState.LIVE, file=file_ref, role=link.role, owner=owner)

    # ----------------------------------------------------------- revoke
    def revoke_link(self, actor_id, link_id, now) -> LinkShare:
        link = self._by_id.get(link_id)
        if link is None:
            raise SharingError(f"no such link: {link_id}")
        owner_id = self._owner_id(link.file_id)
        if actor_id != owner_id and actor_id != link.created_by_id:
            raise NotPermitted("only the file owner or the link creator may revoke this link")
        updated = replace(link, revoked_at=now)
        return self._replace(updated)

    # -------------------------------------------------------------- list
    def links_for_file(self, file_id) -> list[LinkShare]:
        return sorted((l for l in self._by_id.values() if l.file_id == file_id), key=lambda l: l.created_at)

    # ------------------------------------------------------------- claim
    def claim(self, account_id, token, now) -> Grant:
        landing = self.resolve(token, now)
        if landing.state != LinkState.LIVE:
            raise NotPermitted("this link does not grant passage")
        link = self._find_by_token(token)
        assert link is not None
        owner_id = self._owner_id(link.file_id)
        if account_id == owner_id:
            raise SelfGrantRefused("the owner already holds this file")
        existing = self._grant_for(link.file_id, account_id)
        if existing is not None:
            return existing
        grant = Grant(file_id=link.file_id, holder_id=account_id, role=link.role, granted_by_id=link.created_by_id, created_at=now)
        self._add_grant(grant)
        return grant
