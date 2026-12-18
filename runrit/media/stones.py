"""Media stones contract for Runrit (WS-6).

This is the WS-6 contract fixture implementing DESIGN \u00a78.4 semantics
until WS-2 lands; the WS-6 acceptance tests are written against this
interface. WS-2 (the real store engine) may adopt this interface.

Semantics (DESIGN \u00a78.4 and \u00a75.4):
- Versions are STONES: immutable snapshots. Media files are versioned
  too \u2014 a replaced picture keeps its stones.
- Every put/replace cuts a stone and sets the living bytes.
- Restore is ADDITIVE: restoring cuts a new stone, the present first
  becomes a stone of its own (named 'Before the restore'), history is
  never falsified, and nothing is ever deleted.
"""
from __future__ import annotations

import hashlib
import itertools
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

CarverKind = Literal["human", "agent"]


@dataclass(frozen=True)
class Stone:
    stone_id: str
    file_id: str
    carver: str
    carver_kind: CarverKind
    when: datetime
    name: str | None
    sha256: str
    size_bytes: int


class StoneStore:
    """In-memory stone store with optional directory-backed blobs.

    root: optional caller-provided directory under which blob bytes are
    persisted (one file per stone). No path is hardcoded; when root is
    None the store is purely in-memory.
    """

    def __init__(self, root: str | Path | None = None) -> None:
        self._root = Path(root) if root is not None else None
        if self._root is not None:
            self._root.mkdir(parents=True, exist_ok=True)
        self._living: dict[str, bytes] = {}
        self._stones: dict[str, list[Stone]] = {}
        self._blobs: dict[str, bytes] = {}
        self._counter = itertools.count(1)

    # -- internal helpers -------------------------------------------------
    def _cut(self, file_id, data, carver, carver_kind, when, name=None) -> Stone:
        if carver_kind not in ("human", "agent"):
            raise ValueError(f"carver_kind must be 'human' or 'agent', got {carver_kind!r}")
        payload = bytes(data)
        digest = hashlib.sha256(payload).hexdigest()
        stone_id = f"stone-{next(self._counter):06d}-{uuid.uuid4().hex[:8]}"
        stone = Stone(stone_id=stone_id, file_id=file_id, carver=carver,
                      carver_kind=carver_kind, when=when, name=name,
                      sha256=digest, size_bytes=len(payload))
        self._blobs[stone_id] = payload
        if self._root is not None:
            (self._root / stone_id).write_bytes(payload)
        self._stones.setdefault(file_id, []).append(stone)
        return stone

    def _blob(self, stone_id: str) -> bytes:
        if stone_id in self._blobs:
            return self._blobs[stone_id]
        if self._root is not None:
            return (self._root / stone_id).read_bytes()
        raise KeyError(stone_id)

    def _find(self, file_id, stone_id) -> Stone:
        for s in self._stones.get(file_id, []):
            if s.stone_id == stone_id:
                return s
        raise KeyError(f"no stone {stone_id!r} for file {file_id!r}")

    # -- public interface ---------------------------------------------------
    def put(self, file_id, data: bytes, carver, carver_kind, when) -> Stone:
        stone = self._cut(file_id, data, carver, carver_kind, when)
        self._living[file_id] = bytes(data)
        return stone

    def replace(self, file_id, data, carver, carver_kind, when) -> Stone:
        # Previous living bytes are already a stone: every put/replace cuts one.
        return self.put(file_id, data, carver, carver_kind, when)

    def living(self, file_id) -> bytes:
        return bytes(bytearray(self._living[file_id]))

    def stones(self, file_id) -> list[Stone]:
        return list(reversed(self._stones.get(file_id, [])))

    def stone_bytes(self, file_id, stone_id) -> bytes:
        stone = self._find(file_id, stone_id)
        return bytes(bytearray(self._blob(stone.stone_id)))

    def restore(self, file_id, stone_id, carver, carver_kind, when) -> Stone:
        target = self._find(file_id, stone_id)
        target_bytes = self._blob(target.stone_id)
        # ADDITIVE per \u00a78.4: current living bytes first cut a stone of their own.
        if file_id in self._living:
            self._cut(file_id, self._living[file_id], carver, carver_kind, when,
                      name="Before the restore")
        self._living[file_id] = bytes(bytearray(target_bytes))
        return self._cut(file_id, target_bytes, carver, carver_kind, when)
