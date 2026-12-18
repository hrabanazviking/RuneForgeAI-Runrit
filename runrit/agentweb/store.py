"""The Store contract the agent web codes against (DESIGN 3.3, 8.4).

WS-2 (the Carving engine) owns the real Store: files at real paths on
the Pi's external drive, a stone cut at every settle. This module is
the *shape* of that store - the dataclasses and the protocol - so the
agent web (WS-9) builds and proves itself against the contract now,
with fixture_store.FixtureStore standing in until WS-2's gate passes.
Binding the real store later is one constructor argument, not a rewrite.

The Store is deliberately dumb: it knows files, stones and grants. It
knows nothing of seats, scopes or runes - access judgement lives in
ops.py, where it can be audited in one place.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class FileEntry:
    file_id: str
    name: str
    shelf: str            # "" is the hall floor (no shelf)
    kind: str             # "md" | "image" | "audio" | "video" | "other"
    owner_id: str         # account id of the owner (human or agent)
    owner_kind: str       # vocab.KIND_HUMAN | vocab.KIND_AGENT
    created_at: str       # ISO 8601 UTC
    modified_at: str      # ISO 8601 UTC
    size: int             # bytes of the current stone's content
    stone_count: int
    current_stone: str    # stone_id of the living version

    def to_dict(self) -> dict:
        return {
            "file_id": self.file_id, "name": self.name,
            "shelf": self.shelf, "kind": self.kind,
            "owner_id": self.owner_id, "owner_kind": self.owner_kind,
            "created_at": self.created_at, "modified_at": self.modified_at,
            "size": self.size, "stone_count": self.stone_count,
            "current_stone": self.current_stone,
        }


@dataclass
class Stone:
    stone_id: str         # the stone's name; opaque outside the store
    file_id: str
    carver_id: str        # account id of the carver (human or agent)
    carver_kind: str      # vocab.KIND_HUMAN | vocab.KIND_AGENT
    carved_at: str        # ISO 8601 UTC
    size: int             # bytes
    content_hash: str     # sha256 hex of the stone's content
    words_added: int = 0
    words_removed: int = 0
    note: str = ""        # e.g. "before the restore", "restore of <stone>"

    def to_dict(self) -> dict:
        return {
            "stone_id": self.stone_id, "file_id": self.file_id,
            "carver_id": self.carver_id, "carver_kind": self.carver_kind,
            "carved_at": self.carved_at, "size": self.size,
            "content_hash": self.content_hash,
            "words_added": self.words_added,
            "words_removed": self.words_removed, "note": self.note,
        }


@dataclass
class Grant:
    file_id: str
    holder_id: str        # account id (human or agent alike, DESIGN 7.1)
    holder_kind: str
    role: str             # vocab.ROLES
    granted_by: str       # account id of the grantor
    granted_at: str       # ISO 8601 UTC

    def to_dict(self) -> dict:
        return {
            "file_id": self.file_id, "holder_id": self.holder_id,
            "holder_kind": self.holder_kind, "role": self.role,
            "granted_by": self.granted_by, "granted_at": self.granted_at,
        }


class Store(Protocol):
    """The operations the agent web needs from any Store."""

    def create_file(self, owner_id: str, owner_kind: str, name: str,
                    shelf: str, kind: str, content: bytes,
                    carver_id: str, carver_kind: str) -> FileEntry: ...

    def get_file(self, file_id: str) -> FileEntry | None: ...

    def list_files(self) -> list[FileEntry]: ...

    def read_current(self, file_id: str) -> tuple[Stone, bytes] | None: ...

    def carve(self, file_id: str, carver_id: str, carver_kind: str,
              content: bytes, note: str = "") -> Stone: ...

    def list_stones(self, file_id: str) -> list[Stone]: ...  # newest first

    def get_stone(self, file_id: str, stone_id: str) -> tuple[Stone, bytes] | None: ...

    def restore(self, file_id: str, stone_id: str, actor_id: str,
                actor_kind: str) -> Stone:
        """Additive restore (DESIGN 8.4): the current content first becomes
        a stone of its own, then the chosen stone's content becomes the
        living file as a new stone. History is never falsified."""
        ...

    def add_grant(self, grant: Grant) -> None: ...

    def remove_grant(self, file_id: str, holder_id: str) -> bool: ...

    def grants_for(self, file_id: str) -> list[Grant]: ...

    def grants_held_by(self, holder_id: str) -> list[Grant]: ...

    def role_of(self, file_id: str, account_id: str) -> str | None:
        """'owner', a vocab role, or None when the account holds nothing."""
        ...
