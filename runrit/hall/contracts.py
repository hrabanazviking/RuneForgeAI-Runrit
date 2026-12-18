"""WS-3 contracts — the surface the Hall builds against.

These types and the ``HallStore`` protocol are WS-3's reading of DESIGN.md
§3.3 (objects), §3.2 (places), §5.2 (the Hall) and §7 (roles). WS-1 owns
accounts, WS-2 owns the Store's carving machinery; until their gates pass,
``fixture_store.FixtureStore`` implements this protocol over a real directory
so the Hall can be built and walked end-to-end. When WS-1/WS-2 land, their
adapters implement this same protocol and the Hall does not change.

House law honoured here: identity is the file-id, never the path (§3.3), so
renames never break shares, stones, or agent references. Trash is soft
(§14 decision 4); ``purge`` is the only destructive act and is guarded.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import BinaryIO, Iterable, Optional, Protocol, runtime_checkable

# ---------------------------------------------------------------------------
# Vocabulary (DESIGN §3.2, §3.3, §3.4, §7.2)
# ---------------------------------------------------------------------------


class AccountKind(enum.Enum):
    HUMAN = "human"
    AGENT = "agent"


class Role(enum.Enum):
    """Grant roles, weakest to strongest (DESIGN §7.2)."""

    READER = "reader"            # may read (eye mark in the hall)
    RUNE_KEEPER = "rune-keeper"  # may read and carve (edit)
    STEWARD = "steward"          # may read, carve, share onward, restore stones


class FileKind(enum.Enum):
    MARKDOWN = "markdown"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    OTHER = "other"

    @property
    def is_media(self) -> bool:
        return self in (FileKind.IMAGE, FileKind.AUDIO, FileKind.VIDEO)


class Place(enum.Enum):
    """The left-rail places (DESIGN §3.2). AGENTS is admin-only (§9.3)."""

    HALL = "hall"
    MINE = "mine"
    SHARED = "shared"
    STARRED = "starred"
    MEDIA = "media"
    TRASH = "trash"


class Sort(enum.Enum):
    LAST_CARVED = "last_carved"
    NAME = "name"
    SIZE = "size"


# ---------------------------------------------------------------------------
# Records (DESIGN §3.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Account:
    id: str
    name: str                     # hall-name
    kind: AccountKind
    is_warden: bool = False       # hall-warden (§3.4)


@dataclass(frozen=True)
class Shelf:
    """A folder — one level deep only (§14 decision 5)."""

    id: str
    name: str
    owner_id: str


@dataclass(frozen=True)
class Grant:
    file_id: str
    account_id: str
    role: Role


@dataclass
class FileRec:
    id: str                       # unchanging file-id (§3.3)
    name: str                     # display name incl. extension
    kind: FileKind
    owner_id: str
    size: int                     # bytes
    updated_at: float             # epoch seconds of last carve/add
    shelf_id: Optional[str] = None
    stone_count: int = 0
    trashed_at: Optional[float] = None   # set while in Trash (soft, §5.2)
    media_label: Optional[str] = None    # e.g. "2048 × 3072" for pictures

    @property
    def trashed(self) -> bool:
        return self.trashed_at is not None


@dataclass(frozen=True)
class SearchHit:
    file: FileRec
    in_name: bool                 # matched the file's name
    snippet: Optional[str]        # matched body lines (Markdown only), else None


@dataclass(frozen=True)
class UploadOutcome:
    """Per-file honesty (§5.2): every uploaded file reports its own fate."""

    name: str
    ok: bool
    file_id: Optional[str] = None
    reason: Optional[str] = None  # named cause when ok is False


@dataclass(frozen=True)
class StoreUsage:
    used_bytes: int
    total_bytes: int              # the drive's span; the meter speaks in words too (§5.2)


# ---------------------------------------------------------------------------
# The Store boundary (implemented by WS-2 in production; fixtures until then)
# ---------------------------------------------------------------------------


@runtime_checkable
class HallStore(Protocol):
    """Everything the Hall needs from the Store, and nothing more."""

    # -- reading the hall ---------------------------------------------------
    def visible_files(self, account: Account) -> list[FileRec]:
        """Every file the account may see and has not trashed, newest first."""

    def trashed_files(self, account: Account) -> list[FileRec]:
        """Files in the account's Trash (their own, or shared-then-trashed)."""

    def shelves(self, account: Account) -> list[Shelf]:
        """The account's one-level shelves."""

    def grants_for(self, file_id: str) -> list[Grant]:
        """Who holds this file (for faces and the eye mark)."""

    def starred_ids(self, account: Account) -> set[str]:
        """File-ids this account has starred (the ᚦ-stone, §3.2)."""

    def search(self, account: Account, query: str) -> list[SearchHit]:
        """Search names AND Markdown bodies (§5.2). Trash is not searched."""

    def usage(self) -> StoreUsage:
        """Store meter numbers (§5.2) — always from the store, never invented."""

    # -- acts ---------------------------------------------------------------
    def upload(self, account: Account, name: str, data: BinaryIO,
               shelf_id: Optional[str] = None) -> UploadOutcome:
        """Add one file. Never overwrites silently: a name clash is renamed
        or refused with the cause named — the outcome says which."""

    def rename(self, account: Account, file_id: str, new_name: str) -> FileRec:
        """Rename keeps the file-id, so shares/stones survive (§3.3)."""

    def make_copy(self, account: Account, file_id: str) -> FileRec:
        """A true copy with its own file-id."""

    def move_to_shelf(self, account: Account, file_id: str,
                      shelf_id: Optional[str]) -> FileRec: ...

    def set_starred(self, account: Account, file_id: str, starred: bool) -> None: ...

    def trash(self, account: Account, file_id: str) -> FileRec:
        """Soft: sets trashed_at. Nothing is destroyed (§14 decision 4)."""

    def restore(self, account: Account, file_id: str) -> FileRec:
        """Back from Trash to its shelf (or the hall floor)."""

    def purge(self, account: Account, file_id: str, *, confirmed_twice: bool) -> None:
        """Permanent emptying. Guards (enforced by the store, checked by the
        hall): owner or warden only, twice-confirmed, and NEVER for an agent
        account (§14 decision 4, §10.5). Raises PermissionError otherwise."""

    def read_bytes(self, account: Account, file_id: str) -> bytes:
        """The file's true bytes — Take a copy serves exactly these (§5.2)."""


# ---------------------------------------------------------------------------
# Hall-side pure logic (WS-3's own; stores never decide presentation)
# ---------------------------------------------------------------------------

TRASH_RETENTION_DAYS = 30  # §14 decision 4


def place_files(files: Iterable[FileRec], account: Account, place: Place,
                grants_index: dict[str, list[Grant]],
                starred: set[str]) -> list[FileRec]:
    """Filter a visible set down to one place (§3.2). Trash handled apart."""
    out: list[FileRec] = []
    for f in files:
        if f.trashed:
            continue
        if place is Place.HALL:
            out.append(f)
        elif place is Place.MINE:
            if f.owner_id == account.id:
                out.append(f)
        elif place is Place.SHARED:
            holders = {g.account_id for g in grants_index.get(f.id, [])}
            if f.owner_id != account.id and account.id in holders:
                out.append(f)
        elif place is Place.STARRED:
            if f.id in starred:
                out.append(f)
        elif place is Place.MEDIA:
            if f.kind.is_media:
                out.append(f)
    return out


def sorted_files(files: list[FileRec], sort: Sort) -> list[FileRec]:
    if sort is Sort.NAME:
        return sorted(files, key=lambda f: f.name.lower())
    if sort is Sort.SIZE:
        return sorted(files, key=lambda f: (-f.size, f.name.lower()))
    return sorted(files, key=lambda f: (-f.updated_at, f.name.lower()))


def may_purge(account: Account, file: FileRec, *, confirmed_twice: bool) -> bool:
    """The purge gate, stated once (§14 decision 4): a person who owns the
    file (or a warden), twice-confirmed; agent hands never."""
    if account.kind is AccountKind.AGENT:
        return False
    if not confirmed_twice:
        return False
    return account.is_warden or file.owner_id == account.id
