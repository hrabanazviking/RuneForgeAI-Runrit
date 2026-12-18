"""WS-7 contract spine — the shapes every Sharing slice builds against.

Grounded in DESIGN.md §7 (Sharing), §3.3 (Objects), §13 (state catalogue)
and §14 decision 8 (link shares are bearer capability links, honestly
labelled). The interfaces this module assumes from neighbouring
workstreams (WS-1 Accounts, WS-2 Store/Stones, WS-3 Hall) are recorded in
docs/ws7-contracts.md. Until those gates pass, the fixtures in
runrit/sharing/fixtures.py stand in for them.

Time is always passed in explicitly (`now`) so behaviour is testable and
no hidden clock decides a grant's life.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, Protocol


# ---------------------------------------------------------------- accounts

class AccountKind(Enum):
    HUMAN = "human"
    AGENT = "agent"  # an agent seat (§3.3, §9.3) — a first-class holder


@dataclass(frozen=True)
class Account:
    account_id: str
    hall_name: str
    kind: AccountKind


# ------------------------------------------------------------------- files

@dataclass(frozen=True)
class FileRef:
    """Identity is the file-id: renames never break shares (§3.3)."""
    file_id: str
    path: str
    owner_id: str


# ------------------------------------------------------------------- roles

class Role(Enum):
    READER = "Reader"
    RUNE_KEEPER = "Rune-keeper"
    STEWARD = "Steward"


class Power(Enum):
    READ = "read"
    TAKE_COPY = "take_copy"          # "Take a copy" — download (§3.4)
    CARVE = "carve"                  # edit the file
    CUT_STONE = "cut_stone"          # create a version by saving
    GRANT_ONWARD = "grant_onward"    # share onward
    RESTORE_STONE = "restore_stone"  # restore a version (additive, §8.4)


# §7.2, in one breath: Reader reads and takes copies. Rune-keeper also
# carves and cuts stones. Steward also grants onward and restores stones.
ROLE_POWERS: dict[Role, frozenset[Power]] = {
    Role.READER: frozenset({Power.READ, Power.TAKE_COPY}),
    Role.RUNE_KEEPER: frozenset({
        Power.READ, Power.TAKE_COPY, Power.CARVE, Power.CUT_STONE,
    }),
    Role.STEWARD: frozenset({
        Power.READ, Power.TAKE_COPY, Power.CARVE, Power.CUT_STONE,
        Power.GRANT_ONWARD, Power.RESTORE_STONE,
    }),
}

# Powers no grant ever carries (§7.2): only the owner moves a file to
# Trash or changes its name-path in the Store. Ownership never transfers
# through a grant.
OWNER_ONLY_POWERS = frozenset({"trash", "rename_path"})


def role_has(role: Role, power: Power) -> bool:
    return power in ROLE_POWERS[role]


# ------------------------------------------------------------------ grants

@dataclass(frozen=True)
class Grant:
    file_id: str
    holder_id: str
    role: Role
    granted_by_id: str
    created_at: datetime


@dataclass(frozen=True)
class HolderView:
    """One row of the Share dialog's holders list (§7.1)."""
    account: Account
    role: Optional[Role]      # None for the owner row
    is_owner: bool
    granted_by_id: Optional[str]


# -------------------------------------------------------------- link shares

class LinkExpiry(Enum):
    NEVER = "never"
    SEVEN_DAYS = "7 days"
    THIRTY_DAYS = "30 days"


LINK_EXPIRY_DELTAS: dict[LinkExpiry, Optional[timedelta]] = {
    LinkExpiry.NEVER: None,
    LinkExpiry.SEVEN_DAYS: timedelta(days=7),
    LinkExpiry.THIRTY_DAYS: timedelta(days=30),
}


@dataclass(frozen=True)
class LinkShare:
    """A capability link (§7.3). The raw token is shown ONCE at minting;
    only its SHA-256 hash is ever stored. No link ever grants Steward."""
    link_id: str
    file_id: str
    role: Role
    token_hash: str
    created_by_id: str
    created_at: datetime
    expires_at: Optional[datetime]
    revoked_at: Optional[datetime] = None


class LinkState(Enum):
    LIVE = "live"
    EXPIRED = "expired"
    REVOKED = "revoked"
    NOT_FOUND = "not_found"


@dataclass(frozen=True)
class LinkLanding:
    """What a link-holder meets (§7.3, §13). An expired landing says when
    the link died and who to ask — the file's owner."""
    state: LinkState
    file: Optional[FileRef] = None
    role: Optional[Role] = None
    owner: Optional[Account] = None       # who to ask
    died_at: Optional[datetime] = None    # set when EXPIRED


# -------------------------------------------------------------- revocation

@dataclass(frozen=True)
class RevocationNotice:
    file_id: str
    holder_id: str
    revoked_by_id: str
    at: datetime


@dataclass(frozen=True)
class EditorLanding:
    """The revoked editor's kind landing (§7.1): the view becomes
    read-only, the words say the grant was withdrawn, and the unsaved
    cache is offered back as a copy — even the revoked are not punished
    (Law 3)."""
    read_only: bool
    words: str
    cache_copy_offered: bool


# ------------------------------------------------------------------ errors

class SharingError(Exception):
    """Base for every honest refusal in Sharing."""


class HolderNotFound(SharingError):
    """The name matches no account in the hall's register (§13)."""


class SelfGrantRefused(SharingError):
    """Granting to oneself is refused kindly (§13)."""


class NotPermitted(SharingError):
    """The actor lacks the power for this act (§7.2)."""


class OwnerRevocationRefused(SharingError):
    """The owner is listed first and cannot be revoked (§7.1)."""


class GrantNotFound(SharingError):
    """No such grant exists to revoke or change."""


class LinkRoleRefused(SharingError):
    """No link ever grants Steward (§7.3)."""


# ------------------------------------------------- neighbouring interfaces
# Assumed from WS-1 / WS-2 — see docs/ws7-contracts.md. Fixtures implement
# them until the real gates pass.

class AccountRegistry(Protocol):
    def get_by_id(self, account_id: str) -> Optional[Account]: ...
    def get_by_name(self, hall_name: str) -> Optional[Account]: ...
    def near_matches(self, hall_name: str) -> list[Account]: ...


class FileStore(Protocol):
    def get_file(self, file_id: str) -> Optional[FileRef]: ...
    def owner_of(self, file_id: str) -> Optional[str]: ...


class EditorSessions(Protocol):
    """WS-3/WS-4's open editors. Revocation speaks to this so a revoked
    holder's open editor is told at once (§7.1)."""
    def land_revoked_editor(self, file_id: str, holder_id: str,
                            notice: RevocationNotice) -> Optional[EditorLanding]: ...


# ------------------------------------------------------------- the service

class SharingService(Protocol):
    """The whole of §7 as one surface. Implementations: grants.py
    (grants + holders + revocation), links.py (link shares)."""

    def grant(self, actor_id: str, file_id: str, holder_name: str,
              role: Role, now: datetime) -> Grant: ...

    def change_role(self, actor_id: str, file_id: str, holder_id: str,
                    role: Role, now: datetime) -> Grant: ...

    def revoke(self, actor_id: str, file_id: str, holder_id: str,
               now: datetime) -> RevocationNotice: ...

    def holders(self, file_id: str) -> list[HolderView]: ...

    def effective_role(self, file_id: str,
                       account_id: str) -> Optional[Role]: ...

    def can(self, file_id: str, account_id: str, power: Power) -> bool: ...
