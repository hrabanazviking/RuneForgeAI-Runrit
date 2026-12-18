"""RealStore: the WS-9 Store protocol over WS-2's real Store.

WS-2 (runrit.store.Store + runrit.stones.StoneStore) owns files at
real paths and the Stone Row on disk. This adapter presents those
real records in the agent web's shapes (runrit.agentweb.store):
file ids and stone ids are WS-2's own ids, unchanged - the mapping
is the identity, never a renumbering. A carve writes the living file
through WS-2's Store.write and cuts one stone per settle via
StoneStore.cut(fold=False). Restore is additive in the fixture's
exact semantics (DESIGN 8.4): the living content first becomes a
stone noted "before the restore", then the chosen stone's content
becomes the living file as a new stone noted "restore of <id>".
(WS-2's own restore notes its stones differently, so the adapter
composes WS-2's primitives rather than calling it.) Grants have no
WS-2 counterpart; they persist as JSON at
<data_root>/.runrit/agentweb-grants.json, written atomically (temp
file + rename, via WS-2's atomic_write). File owner kind, which
WS-2's FileRecord does not carry, persists in agentweb-owners.json
the same way. role_of derives from ownership plus grants.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from runrit.agentweb.store import FileEntry, Grant, Stone as AgentStone
from runrit.errors import FileNotInStore, StoneNotFound
from runrit.store import Carver, Store as RealFileStore, atomic_write
from runrit.stones import StoneStore

_KIND_TO_AGENT = {"markdown": "md"}


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


class RealStore:
    """WS-9 store.Store protocol backed by WS-2's real Store."""

    def __init__(self, data_root, clock=None, file_store=None):
        self.data_root = os.path.abspath(str(data_root))
        # Shared-instance seam, same reason as the Hall's: WS-2's Store
        # caches its registry in memory; the unified server passes its
        # own Store so the agent web sees the living registry.
        self._store = file_store if file_store is not None else RealFileStore(self.data_root)
        self._stones = StoneStore(self._store, fold_window=0.0)
        self._grants_path = os.path.join(self._store.meta_dir, "agentweb-grants.json")
        self._owners_path = os.path.join(self._store.meta_dir, "agentweb-owners.json")
        self._grants: list[Grant] = self._load_grants()
        self._owner_kinds: dict[str, str] = self._load_owners()

    def _load_grants(self):
        if not os.path.exists(self._grants_path):
            return []
        with open(self._grants_path, "rb") as fh:
            raw = json.loads(fh.read().decode("utf-8"))
        return [Grant(**d) for d in raw.get("grants", [])]

    def _save_grants(self):
        raw = {"version": 1, "grants": [g.to_dict() for g in self._grants]}
        atomic_write(self._grants_path, json.dumps(raw, indent=1, sort_keys=True).encode("utf-8"))

    def _load_owners(self):
        if not os.path.exists(self._owners_path):
            return {}
        with open(self._owners_path, "rb") as fh:
            raw = json.loads(fh.read().decode("utf-8"))
        return dict(raw.get("owner_kinds", {}))

    def _save_owners(self):
        raw = {"version": 1, "owner_kinds": self._owner_kinds}
        atomic_write(self._owners_path, json.dumps(raw, indent=1, sort_keys=True).encode("utf-8"))

    def _entry(self, record):
        stones = self._stones.list_stones(record.file_id)
        latest = stones[-1] if stones else None
        if "/" in record.relpath:
            shelf, name = record.relpath.rsplit("/", 1)
        else:
            shelf, name = "", record.relpath
        try:
            size = len(self._store.read(record.file_id))
        except Exception:
            size = latest.size if latest else 0
        return FileEntry(
            file_id=record.file_id, name=name, shelf=shelf,
            kind=_KIND_TO_AGENT.get(record.kind, record.kind),
            owner_id=record.owner,
            owner_kind=self._owner_kinds.get(record.file_id, "human"),
            created_at=_iso(record.created_at),
            modified_at=_iso(latest.cut_at) if latest else _iso(record.created_at),
            size=size, stone_count=len(stones),
            current_stone=latest.stone_id if latest else "")

    def _agent_stone(self, stone):
        return AgentStone(
            stone_id=stone.stone_id, file_id=stone.file_id,
            carver_id=stone.carver.name, carver_kind=stone.carver.kind,
            carved_at=_iso(stone.cut_at), size=stone.size,
            content_hash=stone.sha256, words_added=stone.words_added,
            words_removed=stone.words_removed, note=stone.note)

    def _record(self, file_id):
        try:
            return self._store.get(file_id)
        except FileNotInStore:
            return None

    def create_file(self, owner_id, owner_kind, name, shelf, kind, content,
                    carver_id, carver_kind):
        relpath = f"{shelf}/{name}" if shelf else name
        record = self._store.create(relpath, bytes(content), owner=owner_id)
        self._owner_kinds[record.file_id] = owner_kind
        self._save_owners()
        self._stones.cut(record.file_id, bytes(content),
                         Carver(name=carver_id, kind=carver_kind),
                         note="First stone.", fold=False)
        return self._entry(record)

    def get_file(self, file_id):
        record = self._record(file_id)
        return self._entry(record) if record is not None else None

    def list_files(self):
        return [self._entry(r) for r in self._store.list_files()]

    def read_current(self, file_id):
        record = self._record(file_id)
        if record is None:
            return None
        latest = self._stones.latest(file_id)
        if latest is None:
            return None
        return (self._agent_stone(latest), self._stones.read(file_id, latest.stone_id))

    def carve(self, file_id, carver_id, carver_kind, content, note=""):
        if self._record(file_id) is None:
            raise KeyError(file_id)
        content = bytes(content)
        self._store.write(file_id, content)
        stone = self._stones.cut(file_id, content,
                                 Carver(name=carver_id, kind=carver_kind),
                                 note=note, fold=False)
        return self._agent_stone(stone)

    def list_stones(self, file_id):
        return [self._agent_stone(s) for s in reversed(self._stones.list_stones(file_id))]

    def get_stone(self, file_id, stone_id):
        try:
            stone = self._stones.get(file_id, stone_id)
            content = self._stones.read(file_id, stone_id)
        except StoneNotFound:
            return None
        return (self._agent_stone(stone), content)

    def restore(self, file_id, stone_id, actor_id, actor_kind):
        if self._record(file_id) is None:
            raise KeyError(file_id)
        target = self.get_stone(file_id, stone_id)
        if target is None:
            raise KeyError(stone_id)
        _, target_content = target
        _, current_content = self.read_current(file_id)
        carver = Carver(name=actor_id, kind=actor_kind)
        self._stones.cut(file_id, current_content, carver,
                         note="before the restore", pinned=True, fold=False)
        self._store.write(file_id, target_content)
        stone = self._stones.cut(file_id, target_content, carver,
                                 note=f"restore of {stone_id}",
                                 pinned=True, fold=False)
        return self._agent_stone(stone)

    def add_grant(self, grant):
        self._grants = [g for g in self._grants
                        if not (g.file_id == grant.file_id and g.holder_id == grant.holder_id)]
        self._grants.append(grant)
        self._save_grants()

    def remove_grant(self, file_id, holder_id):
        before = len(self._grants)
        self._grants = [g for g in self._grants
                        if not (g.file_id == file_id and g.holder_id == holder_id)]
        if len(self._grants) != before:
            self._save_grants()
            return True
        return False

    def grants_for(self, file_id):
        return [g for g in self._grants if g.file_id == file_id]

    def grants_held_by(self, holder_id):
        return [g for g in self._grants if g.holder_id == holder_id]

    def role_of(self, file_id, account_id):
        record = self._record(file_id)
        if record is None:
            return None
        if record.owner == account_id:
            return "owner"
        for g in self._grants:
            if g.file_id == file_id and g.holder_id == account_id:
                return g.role
        return None
