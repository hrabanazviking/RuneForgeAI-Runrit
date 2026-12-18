"""In-memory FixtureStore implementing store.Store (WS-9, DESIGN 3.3/8.4).

Stands in for WS-2's real Store until its gate passes. Stones are
immutable once cut: content bytes are stored per stone and carve()
never mutates an existing stone. Restore is additive (DESIGN 8.4).
"""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import datetime, timezone

from runrit.agentweb.store import FileEntry, Grant, Stone


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _word_counter(content: bytes) -> Counter:
    return Counter(content.decode("utf-8", errors="replace").split())


class FixtureStore:
    """In-memory implementation of the store.Store protocol."""

    def __init__(self, clock=None):
        self._clock = clock or _utc_now_iso
        self._files: dict[str, FileEntry] = {}
        self._stones: dict[str, list[Stone]] = {}
        self._contents: dict[str, bytes] = {}
        self._grants: list[Grant] = []
        self._file_seq = 0
        self._stone_seq: dict[str, int] = {}

    # -- internal -----------------------------------------------------
    def _cut_stone(self, entry, carver_id, carver_kind, content, note=""):
        content = bytes(content)
        seq = self._stone_seq.get(entry.file_id, 0) + 1
        self._stone_seq[entry.file_id] = seq
        stone_id = f"st-{entry.file_id}-{seq:04d}"
        stones = self._stones.setdefault(entry.file_id, [])
        if stones:
            prev = _word_counter(self._contents[stones[-1].stone_id])
            new = _word_counter(content)
            added = sum((new - prev).values())
            removed = sum((prev - new).values())
        else:
            added = sum(_word_counter(content).values())
            removed = 0
        now = self._clock()
        stone = Stone(stone_id=stone_id, file_id=entry.file_id,
                      carver_id=carver_id, carver_kind=carver_kind,
                      carved_at=now, size=len(content),
                      content_hash=hashlib.sha256(content).hexdigest(),
                      words_added=added, words_removed=removed, note=note)
        stones.append(stone)
        self._contents[stone_id] = content
        entry.size = len(content)
        entry.stone_count = len(stones)
        entry.current_stone = stone_id
        entry.modified_at = now
        return stone

    # -- files --------------------------------------------------------
    def create_file(self, owner_id, owner_kind, name, shelf, kind, content,
                    carver_id, carver_kind):
        self._file_seq += 1
        file_id = f"f-{self._file_seq}"
        now = self._clock()
        entry = FileEntry(file_id=file_id, name=name, shelf=shelf, kind=kind,
                          owner_id=owner_id, owner_kind=owner_kind,
                          created_at=now, modified_at=now, size=0,
                          stone_count=0, current_stone="")
        self._files[file_id] = entry
        self._cut_stone(entry, carver_id, carver_kind, content)
        return entry

    def get_file(self, file_id):
        return self._files.get(file_id)

    def list_files(self):
        return list(self._files.values())

    def read_current(self, file_id):
        entry = self._files.get(file_id)
        if entry is None:
            return None
        stone = self._stones[file_id][-1]
        return (stone, self._contents[stone.stone_id])

    def carve(self, file_id, carver_id, carver_kind, content, note=""):
        entry = self._files.get(file_id)
        if entry is None:
            raise KeyError(file_id)
        return self._cut_stone(entry, carver_id, carver_kind, content, note=note)

    def list_stones(self, file_id):
        return list(reversed(self._stones.get(file_id, [])))

    def get_stone(self, file_id, stone_id):
        for stone in self._stones.get(file_id, []):
            if stone.stone_id == stone_id:
                return (stone, self._contents[stone_id])
        return None

    def restore(self, file_id, stone_id, actor_id, actor_kind):
        entry = self._files.get(file_id)
        if entry is None:
            raise KeyError(file_id)
        target = self.get_stone(file_id, stone_id)
        if target is None:
            raise KeyError(stone_id)
        _, target_content = target
        _, current_content = self.read_current(file_id)
        self._cut_stone(entry, actor_id, actor_kind, current_content,
                        note="before the restore")
        return self._cut_stone(entry, actor_id, actor_kind, target_content,
                               note=f"restore of {stone_id}")

    # -- grants -------------------------------------------------------
    def add_grant(self, grant):
        self._grants = [g for g in self._grants
                        if not (g.file_id == grant.file_id
                                and g.holder_id == grant.holder_id)]
        self._grants.append(grant)

    def remove_grant(self, file_id, holder_id):
        before = len(self._grants)
        self._grants = [g for g in self._grants
                        if not (g.file_id == file_id
                                and g.holder_id == holder_id)]
        return len(self._grants) != before

    def grants_for(self, file_id):
        return [g for g in self._grants if g.file_id == file_id]

    def grants_held_by(self, holder_id):
        return [g for g in self._grants if g.holder_id == holder_id]

    def role_of(self, file_id, account_id):
        entry = self._files.get(file_id)
        if entry is None:
            return None
        if entry.owner_id == account_id:
            return "owner"
        for g in self._grants:
            if g.file_id == file_id and g.holder_id == account_id:
                return g.role
        return None
