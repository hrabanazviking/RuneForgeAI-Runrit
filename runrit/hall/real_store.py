"""RealStore — the HallStore protocol over the real WS-1/WS-2 backends.

WS-3-REAL: where ``fixture_store.FixtureStore`` stood in for the landed
slices, this adapter speaks to the real things:

* files live in WS-2's ``runrit.store.Store`` (file-ids, shelves as
  one-level directories, soft trash under ``.runrit/trash``);
* accounts live in WS-1's ``runrit.accounts.AccountStore`` (sqlite at
  ``<data_root>/accounts.db``, the same path ``runrit.app`` uses);
* grants, stars and shelves — which WS-2's Store does not carry — live
  in a JSON document at ``<data_root>/.runrit/hall.json``, written
  atomically (temp file + rename, via ``runrit.store.atomic_write``).

Semantics mirror ``FixtureStore`` exactly, so the Hall does not change:

* identity is the file-id, never the path (DESIGN §3.3);
* visibility is ownership or a grant; a file whose WS-2 record carries
  no owner at all is the hall's commons — visible to everyone, owned
  by no one (it predates the Hall; ``MINE`` never claims it);
* upload never overwrites silently: a name clash in the same shelf is
  renamed ``name (2).ext``, ``name (3).ext``, … and the outcome says so;
* trash is soft (§14 decision 4); ``purge`` is the only destructive
  act and is guarded by ``contracts.may_purge`` — owner/warden only,
  twice-confirmed, never for an agent, and only from the Trash. The
  hard removal itself is WS-2's ``Store.purge_trashed`` primitive.

Search covers names AND Markdown bodies, read through the Store (§5.2).
Stone counts come from WS-2's real Stone Row (``stones.StoneStore``);
an upload cuts the file's first stone, as WS-2's engine design intends
("the first stone is the caller's to cut").

Python 3 standard library only.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO, Optional, Union

from runrit.accounts import AccountStore as Ws1AccountStore
from runrit.store import Carver, FileRecord as Ws2FileRecord, Store
from runrit.store import atomic_write

from .contracts import (
    Account,
    AccountKind,
    FileKind,
    FileRec,
    Grant,
    Role,
    SearchHit,
    Shelf,
    StoreUsage,
    UploadOutcome,
    may_purge,
)
from .fixture_store import _kind_for, _media_label

HALL_DOC_NAME = "hall.json"


# ---------------------------------------------------------------------------
# WS-1 account adaptation
# ---------------------------------------------------------------------------


def ws1_to_hall(ws1_account) -> Account:
    """Adapt a WS-1 ``runrit.accounts.Account`` to ``contracts.Account``.

    WS-1 kinds are ``"person"`` and ``"agent"``; the Hall's vocabulary
    is HUMAN/AGENT. The hall-name is the name the Hall speaks.
    """
    kind = AccountKind.AGENT if ws1_account.kind == "agent" else AccountKind.HUMAN
    return Account(
        id=str(ws1_account.id),
        name=ws1_account.display_name or ws1_account.hall_name,
        kind=kind,
        is_warden=bool(ws1_account.is_warden),
    )


class RealStore:
    """The HallStore protocol over WS-2's Store + WS-1's accounts."""

    def __init__(self, data_root: Union[str, os.PathLike],
                 account_store: Optional[Ws1AccountStore] = None,
                 store: Optional[Store] = None) -> None:
        self._data_root = Path(data_root)
        # A shared Store instance matters: WS-2's Store caches its
        # registry in memory, so two instances over one root diverge
        # (final-integration finding). The unified server passes its
        # own Store in; standalone use constructs one as before.
        self._store = store if store is not None else Store(str(self._data_root))
        if account_store is None:
            account_store = Ws1AccountStore(self._data_root / "accounts.db")
        self._accounts = account_store
        self._hall_path = self._data_root / ".runrit" / HALL_DOC_NAME
        self._grants: list[Grant] = []
        self._stars: dict[str, set[str]] = {}
        self._shelves: dict[str, Shelf] = {}
        self._load_hall()

    # -- exposed backends (WS-1 sessions / WS-2 machinery plug in here) -----

    @property
    def store(self) -> Store:
        return self._store

    @property
    def account_store(self) -> Ws1AccountStore:
        return self._accounts

    # -- hall.json persistence (grants / stars / shelves) --------------------

    def _load_hall(self) -> None:
        if not self._hall_path.exists():
            return
        raw = json.loads(self._hall_path.read_text(encoding="utf-8"))
        self._grants = [Grant(file_id=g["file_id"], account_id=g["account_id"],
                              role=Role(g["role"])) for g in raw.get("grants", [])]
        self._stars = {acc: set(ids) for acc, ids in raw.get("stars", {}).items()}
        self._shelves = {s["id"]: Shelf(id=s["id"], name=s["name"],
                                        owner_id=s["owner_id"])
                         for s in raw.get("shelves", [])}

    def _save_hall(self) -> None:
        raw = {
            "version": 1,
            "grants": [{"file_id": g.file_id, "account_id": g.account_id,
                        "role": g.role.value} for g in self._grants],
            "stars": {acc: sorted(ids) for acc, ids in self._stars.items()},
            "shelves": [{"id": s.id, "name": s.name, "owner_id": s.owner_id}
                        for s in self._shelves.values()],
        }
        atomic_write(str(self._hall_path),
                     json.dumps(raw, indent=2, ensure_ascii=False).encode("utf-8"))

    # -- accounts (WS-1 owns the register) ------------------------------------

    def account_by_id(self, account_id: str) -> Optional[Account]:
        try:
            ws1 = self._accounts.get_by_id(int(account_id))
        except (TypeError, ValueError):
            return None
        return ws1_to_hall(ws1) if ws1 is not None else None

    def account_by_name(self, hall_name: str) -> Optional[Account]:
        ws1 = self._accounts.get_by_name(hall_name)
        return ws1_to_hall(ws1) if ws1 is not None else None

    # -- seeding helpers (not part of the HallStore protocol) -----------------
    # The protocol has no grant/shelf-creation surface — that is the Share
    # dialog's and WS-1's business. These helpers let walk tests and the
    # integration layer seed real state through the same persistence path,
    # exactly as FixtureStore's helpers do.

    def add_shelf(self, account: Account, name: str) -> Shelf:
        name = name.strip().strip("/")
        if not name or "/" in name or name in (".", ".."):
            raise ValueError("a shelf is one plain name, one level deep")
        shelf = Shelf(id=uuid.uuid4().hex, name=name, owner_id=account.id)
        self._shelves[shelf.id] = shelf
        self._save_hall()
        return shelf

    def add_grant(self, file_id: str, account_id: str, role: Role) -> Grant:
        self._store.get(file_id)  # raises FileNotInStore for a phantom file
        grant = Grant(file_id=file_id, account_id=account_id, role=role)
        self._grants = [g for g in self._grants
                        if not (g.file_id == file_id and g.account_id == account_id)]
        self._grants.append(grant)
        self._save_hall()
        return grant

    # -- record translation -----------------------------------------------------

    def _stone_count(self, file_id: str) -> int:
        try:
            from runrit.stones import StoneStore
            return len(StoneStore(self._store).list_stones(file_id))
        except Exception:
            return 0

    def _to_rec(self, record: Ws2FileRecord) -> FileRec:
        path = self._store.abspath(record)
        try:
            stat = os.stat(path)
            size, updated = stat.st_size, stat.st_mtime
        except OSError:
            size, updated = 0, record.created_at
        shelf_id = None
        parts = record.relpath.split("/")
        if len(parts) == 2:
            shelf_id = self._shelf_id_for(record.owner, parts[0])
        name = parts[-1]
        media_label = None
        if _kind_for(name) is FileKind.IMAGE:
            try:
                media_label = _media_label(name, self._store.read(record.file_id))
            except Exception:
                media_label = None
        return FileRec(
            id=record.file_id, name=name, kind=_kind_for(name),
            owner_id=record.owner or "", size=size, updated_at=updated,
            shelf_id=shelf_id, stone_count=self._stone_count(record.file_id),
            trashed_at=record.trashed_at, media_label=media_label,
        )

    def _shelf_id_for(self, owner_id: str, shelf_name: str) -> Optional[str]:
        for shelf in self._shelves.values():
            if shelf.name == shelf_name and shelf.owner_id == owner_id:
                return shelf.id
        return None

    def _shelf_name(self, shelf_id: Optional[str]) -> Optional[str]:
        if shelf_id is None:
            return None
        shelf = self._shelves.get(shelf_id)
        return shelf.name if shelf is not None else None

    def _relpath(self, shelf_id: Optional[str], name: str) -> str:
        shelf_name = self._shelf_name(shelf_id)
        return f"{shelf_name}/{name}" if shelf_name else name

    def _get_ws2(self, file_id: str) -> Ws2FileRecord:
        return self._store.get(file_id)  # raises FileNotInStore (a KeyError kin)

    def _get(self, file_id: str) -> FileRec:
        return self._to_rec(self._get_ws2(file_id))

    # -- visibility (mirrors FixtureStore) --------------------------------------

    def _may_see(self, account: Account, rec: FileRec) -> bool:
        if rec.owner_id == "" or rec.owner_id == account.id:
            return True
        return any(g.file_id == rec.id and g.account_id == account.id
                   for g in self._grants)

    def _require_see(self, account: Account, rec: FileRec) -> None:
        if not self._may_see(account, rec):
            raise PermissionError(
                f"{account.name} may not reach '{rec.name}': not the owner "
                "and holds no grant")

    def _require_owner(self, account: Account, rec: FileRec, act: str) -> None:
        if rec.owner_id != account.id and not account.is_warden:
            raise PermissionError(
                f"only the owner (or a hall-warden) may {act} '{rec.name}'")

    @staticmethod
    def _newest_first(recs: list[FileRec]) -> list[FileRec]:
        return sorted(recs, key=lambda r: (-r.updated_at, r.name.lower()))

    # -- reading the hall ---------------------------------------------------------

    def visible_files(self, account: Account) -> list[FileRec]:
        out = [self._to_rec(r) for r in self._store.list_files()
               if self._may_see(account, self._to_rec(r))]
        return self._newest_first(out)

    def trashed_files(self, account: Account) -> list[FileRec]:
        out = []
        for r in self._store.list_files(include_trashed=True):
            if r.trashed_at is None:
                continue
            rec = self._to_rec(r)
            if self._may_see(account, rec):
                out.append(rec)
        return self._newest_first(out)

    def shelves(self, account: Account) -> list[Shelf]:
        return [s for s in self._shelves.values() if s.owner_id == account.id]

    def remove_grant(self, file_id: str, account_id: str) -> bool:
        """Withdraw a grant (the Share dialog's Revoke, DESIGN 7.1)."""
        before = len(self._grants)
        self._grants = [g for g in self._grants
                        if not (g.file_id == file_id
                                and g.account_id == account_id)]
        if len(self._grants) != before:
            self._save_hall()
            return True
        return False

    def grants_for(self, file_id: str) -> list[Grant]:
        return [g for g in self._grants if g.file_id == file_id]

    def starred_ids(self, account: Account) -> set[str]:
        return set(self._stars.get(account.id, set()))

    def search(self, account: Account, query: str) -> list[SearchHit]:
        q = query.strip().lower()
        if not q:
            return []
        hits: list[SearchHit] = []
        for rec in self.visible_files(account):  # visible = seeable + untrashed
            in_name = q in rec.name.lower()
            snippet: Optional[str] = None
            if rec.kind is FileKind.MARKDOWN:
                body = self._store.read(rec.id).decode("utf-8", errors="replace")
                for line in body.splitlines():
                    if q in line.lower():
                        snippet = line.strip()[:140]
                        break
            if in_name or snippet is not None:
                hits.append(SearchHit(file=rec, in_name=in_name, snippet=snippet))
        return hits

    def usage(self) -> StoreUsage:
        used = 0
        for r in self._store.list_files(include_trashed=True):
            try:
                used += os.path.getsize(self._store.abspath(r))
            except OSError:
                continue
        total = shutil.disk_usage(str(self._data_root)).total
        return StoreUsage(used_bytes=used, total_bytes=total)

    # -- acts ----------------------------------------------------------------------

    def _free_relpath(self, shelf_id: Optional[str], name: str) -> str:
        rel = self._relpath(shelf_id, name)
        if self._store.find_by_path(rel) is None:
            return rel
        stem, ext = os.path.splitext(name)
        n = 2
        while True:
            candidate = self._relpath(shelf_id, f"{stem} ({n}){ext}")
            if self._store.find_by_path(candidate) is None:
                return candidate
            n += 1

    def _cut_first_stone(self, account: Account, file_id: str, data: bytes) -> None:
        try:
            from runrit.stones import StoneStore
            StoneStore(self._store).cut(
                file_id, data,
                Carver(name=account.name,
                       kind="agent" if account.kind is AccountKind.AGENT else "human"))
        except Exception:
            pass  # the file stands even if the Row cannot be cut here

    def upload(self, account: Account, name: str, data: BinaryIO,
               shelf_id: Optional[str] = None) -> UploadOutcome:
        if shelf_id is not None:
            shelf = self._shelves.get(shelf_id)
            if shelf is None:
                return UploadOutcome(name=name, ok=False,
                                     reason=f"no such shelf: {shelf_id}")
            if shelf.owner_id != account.id:
                return UploadOutcome(name=name, ok=False,
                                     reason="that shelf belongs to another account")
        raw = data.read() if hasattr(data, "read") else bytes(data)
        rel = self._free_relpath(shelf_id, name)
        record = self._store.create(rel, raw, owner=account.id)
        self._cut_first_stone(account, record.file_id, raw)
        return UploadOutcome(name=rel.split("/")[-1], ok=True,
                             file_id=record.file_id)

    def rename(self, account: Account, file_id: str, new_name: str) -> FileRec:
        rec = self._get(file_id)
        self._require_owner(account, rec, "rename")
        record = self._store.rename(file_id, self._relpath(rec.shelf_id, new_name))
        return self._to_rec(record)

    def make_copy(self, account: Account, file_id: str) -> FileRec:
        src = self._get(file_id)
        self._require_see(account, src)
        raw = self._store.read(file_id)
        # WS-2 paths are unique in a shelf, so the copy takes the first
        # free name beside the original (FixtureStore could keep the name
        # because its bytes are id-keyed; the real Store's are path-keyed).
        rel = self._free_relpath(src.shelf_id, src.name)
        record = self._store.create(rel, raw, owner=account.id)
        self._cut_first_stone(account, record.file_id, raw)
        return self._to_rec(record)

    def move_to_shelf(self, account: Account, file_id: str,
                      shelf_id: Optional[str]) -> FileRec:
        rec = self._get(file_id)
        self._require_owner(account, rec, "move")
        if shelf_id is not None:
            shelf = self._shelves.get(shelf_id)
            if shelf is None:
                raise KeyError(f"no such shelf: {shelf_id}")
            if shelf.owner_id != rec.owner_id:
                raise PermissionError("a file may only move to its owner's shelves")
        record = self._store.rename(file_id, self._relpath(shelf_id, rec.name))
        return self._to_rec(record)

    def set_starred(self, account: Account, file_id: str, starred: bool) -> None:
        rec = self._get(file_id)
        self._require_see(account, rec)
        ids = self._stars.setdefault(account.id, set())
        if starred:
            ids.add(file_id)
        else:
            ids.discard(file_id)
        self._save_hall()

    def trash(self, account: Account, file_id: str) -> FileRec:
        rec = self._get(file_id)
        self._require_owner(account, rec, "move to Trash")
        return self._to_rec(self._store.trash(file_id))

    def restore(self, account: Account, file_id: str) -> FileRec:
        rec = self._get(file_id)
        self._require_owner(account, rec, "restore")
        return self._to_rec(self._store.restore_from_trash(file_id))

    def purge(self, account: Account, file_id: str, *, confirmed_twice: bool) -> None:
        rec = self._get(file_id)
        if not rec.trashed:
            raise PermissionError(
                f"'{rec.name}' is not in the Trash; only a trashed file may be purged")
        if not may_purge(account, rec, confirmed_twice=confirmed_twice):
            if account.kind is AccountKind.AGENT:
                raise PermissionError("agent accounts may never purge files")
            if not confirmed_twice:
                raise PermissionError("purge must be confirmed twice")
            raise PermissionError(
                "only the file's owner or a hall-warden may purge it")
        self._store.purge_trashed(file_id)
        self._grants = [g for g in self._grants if g.file_id != file_id]
        for ids in self._stars.values():
            ids.discard(file_id)
        self._save_hall()

    def read_bytes(self, account: Account, file_id: str) -> bytes:
        rec = self._get(file_id)
        self._require_see(account, rec)
        return self._store.read(file_id)


# ---------------------------------------------------------------------------
# Wiring: the Hall app over the real backends
# ---------------------------------------------------------------------------


def make_real_app(data_root: Union[str, os.PathLike], resolve_account=None):
    """Build the Hall WSGI app on a RealStore over ``data_root``.

    ``resolve_account`` keeps the WS-1 door's shape: a callable taking
    the WSGI environ and returning a ``contracts.Account`` or ``None``.
    When omitted, the resolver answers ``None`` (every page route goes
    to the door, every /api route answers 401) — session resolution is
    WS-1's own machinery and is injected by the serving layer, exactly
    as with the fixture app.
    """
    from runrit.hall.app import make_app

    real = RealStore(data_root)
    if resolve_account is None:
        resolve_account = lambda environ: None  # noqa: E731 - the closed door
    return make_app(real, resolve_account), real
