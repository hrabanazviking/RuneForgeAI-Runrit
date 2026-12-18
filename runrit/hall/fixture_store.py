"""FixtureStore — a real on-disk implementation of the WS-3 HallStore protocol.

Until WS-1 (accounts) and WS-2 (the Store's carving machinery) pass their
gates, this store implements ``contracts.HallStore`` over a real directory so
the Hall can be built and walked end-to-end. It is not a mock: file bytes live
at real paths under the root and every read returns what is actually on disk.

Layout under the root::

    registry.json          accounts' grants, stars, shelves, file metadata
    files/<file-id>/content   the file's true bytes (one subdir per file-id,
                              so a rename is metadata-only and never moves bytes)

Identity is the file-id, never the path (DESIGN §3.3): renames touch only the
registry. Trash is soft (§14 decision 4): ``trash`` sets ``trashed_at`` and
nothing else; ``purge`` is the only destructive act and is guarded by
``contracts.may_purge``.

Stone counts: this fixture mints 1 stone at upload and a copy starts at 1.
Content editing (and the stones it cuts) is WS-2's machinery — this store
does not fake stones for acts it cannot see.

Python 3 standard library only.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO, Optional, Union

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

_REGISTRY_NAME = "registry.json"
_FILES_DIR = "files"
_CONTENT_NAME = "content"

_KIND_BY_EXT = {
    ".md": FileKind.MARKDOWN,
    ".markdown": FileKind.MARKDOWN,
    ".png": FileKind.IMAGE,
    ".jpg": FileKind.IMAGE,
    ".jpeg": FileKind.IMAGE,
    ".gif": FileKind.IMAGE,
    ".webp": FileKind.IMAGE,
    ".svg": FileKind.IMAGE,
    ".mp3": FileKind.AUDIO,
    ".ogg": FileKind.AUDIO,
    ".wav": FileKind.AUDIO,
    ".flac": FileKind.AUDIO,
    ".m4a": FileKind.AUDIO,
    ".mp4": FileKind.VIDEO,
    ".webm": FileKind.VIDEO,
    ".mov": FileKind.VIDEO,
    ".mkv": FileKind.VIDEO,
}


def _kind_for(name: str) -> FileKind:
    return _KIND_BY_EXT.get(os.path.splitext(name)[1].lower(), FileKind.OTHER)


def _png_dimensions(data: bytes) -> Optional[tuple[int, int]]:
    """(width, height) from a PNG IHDR header, or None if not a real PNG."""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    if data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


# JPEG Start-Of-Frame markers (all except DHT/JPG/DAC, which carry no frame size).
_JPEG_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
             0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
# Markers with no length field: TEM, RST0-7, SOI, EOI.
_JPEG_STANDALONE = {0x01, 0xD8, 0xD9} | set(range(0xD0, 0xD8))


def _jpeg_dimensions(data: bytes) -> Optional[tuple[int, int]]:
    """(width, height) from the first JPEG SOF segment, or None."""
    if len(data) < 2 or data[0] != 0xFF or data[1] != 0xD8:
        return None
    pos = 2
    while pos + 1 < len(data):
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        pos += 2
        if marker in _JPEG_STANDALONE:
            continue
        if pos + 2 > len(data):
            return None
        (seg_len,) = struct.unpack(">H", data[pos:pos + 2])
        if seg_len < 2:
            return None
        if marker in _JPEG_SOF:
            if pos + 7 > len(data):
                return None
            height, width = struct.unpack(">HH", data[pos + 3:pos + 7])
            return width, height
        pos += seg_len
    return None


def _media_label(name: str, data: bytes) -> Optional[str]:
    """Dimensions label for PNG/JPEG pictures, parsed from real headers."""
    ext = os.path.splitext(name)[1].lower()
    dims: Optional[tuple[int, int]] = None
    if ext == ".png":
        dims = _png_dimensions(data)
    elif ext in (".jpg", ".jpeg"):
        dims = _jpeg_dimensions(data)
    if dims is None:
        return None
    return f"{dims[0]} × {dims[1]}"


class FixtureStore:
    """The HallStore protocol over a real directory root (see module docstring)."""

    def __init__(self, root: Union[str, os.PathLike]) -> None:
        self._root = Path(root)
        self._files_dir = self._root / _FILES_DIR
        self._files_dir.mkdir(parents=True, exist_ok=True)
        self._registry_path = self._root / _REGISTRY_NAME
        self._files: dict[str, FileRec] = {}
        self._seq: dict[str, int] = {}          # insertion order, tie-breaks updated_at
        self._next_seq = 0
        self._grants: list[Grant] = []
        self._stars: dict[str, set[str]] = {}   # account_id -> file_ids
        self._shelves: dict[str, Shelf] = {}
        self._accounts: dict[str, Account] = {}  # fixture register (WS-1 owns the real one)
        self._load()

    # -- persistence ---------------------------------------------------------

    def _load(self) -> None:
        if not self._registry_path.exists():
            return
        raw = json.loads(self._registry_path.read_text(encoding="utf-8"))
        for fid, m in raw.get("files", {}).items():
            self._files[fid] = FileRec(
                id=m["id"], name=m["name"], kind=FileKind(m["kind"]),
                owner_id=m["owner_id"], size=m["size"],
                updated_at=m["updated_at"], shelf_id=m.get("shelf_id"),
                stone_count=m.get("stone_count", 0),
                trashed_at=m.get("trashed_at"),
                media_label=m.get("media_label"),
            )
            self._seq[fid] = m.get("seq", 0)
        self._next_seq = max(self._seq.values(), default=-1) + 1
        self._grants = [Grant(file_id=g["file_id"], account_id=g["account_id"],
                              role=Role(g["role"])) for g in raw.get("grants", [])]
        self._stars = {acc: set(ids) for acc, ids in raw.get("stars", {}).items()}
        self._shelves = {s["id"]: Shelf(id=s["id"], name=s["name"], owner_id=s["owner_id"])
                         for s in raw.get("shelves", [])}
        self._accounts = {a["id"]: Account(id=a["id"], name=a["name"],
                                            kind=AccountKind(a["kind"]),
                                            is_warden=a.get("is_warden", False))
                          for a in raw.get("accounts", [])}

    def _save(self) -> None:
        raw = {
            "version": 1,
            "files": {
                fid: {
                    "id": r.id, "name": r.name, "kind": r.kind.value,
                    "owner_id": r.owner_id, "size": r.size,
                    "updated_at": r.updated_at, "shelf_id": r.shelf_id,
                    "stone_count": r.stone_count, "trashed_at": r.trashed_at,
                    "media_label": r.media_label, "seq": self._seq.get(fid, 0),
                } for fid, r in self._files.items()
            },
            "grants": [{"file_id": g.file_id, "account_id": g.account_id,
                        "role": g.role.value} for g in self._grants],
            "stars": {acc: sorted(ids) for acc, ids in self._stars.items()},
            "shelves": [{"id": s.id, "name": s.name, "owner_id": s.owner_id}
                        for s in self._shelves.values()],
            "accounts": [{"id": a.id, "name": a.name, "kind": a.kind.value,
                          "is_warden": a.is_warden}
                         for a in self._accounts.values()],
        }
        tmp = self._registry_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self._registry_path)

    # -- internal helpers ------------------------------------------------------

    def _content_path(self, file_id: str) -> Path:
        return self._files_dir / file_id / _CONTENT_NAME

    def _get(self, file_id: str) -> FileRec:
        try:
            return self._files[file_id]
        except KeyError:
            raise KeyError(f"no such file: {file_id}") from None

    def _may_see(self, account: Account, rec: FileRec) -> bool:
        if rec.owner_id == account.id:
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

    def _newest_first(self, recs: list[FileRec]) -> list[FileRec]:
        return sorted(recs, key=lambda r: (-r.updated_at, -self._seq.get(r.id, 0)))

    @staticmethod
    def _copy(rec: FileRec) -> FileRec:
        return replace(rec)

    # -- fixture seeding helpers (not part of the HallStore protocol) ---------
    # The protocol has no grant/shelf-creation surface — that is WS-1's and the
    # Share dialog's business. These helpers let fixtures and tests seed a real
    # registry through the same persistence path as everything else.

    def add_shelf(self, account: Account, name: str) -> Shelf:
        shelf = Shelf(id=uuid.uuid4().hex, name=name, owner_id=account.id)
        self._shelves[shelf.id] = shelf
        self._save()
        return shelf

    def register_account(self, account: Account) -> Account:
        """Seed the fixture account register so the Hall can speak of
        holders and grantors by their real names and kinds (DESIGN §3.3:
        the kind is always visible). WS-1 owns the real register; this is
        the fixture stand-in, through the same persistence path."""
        self._accounts[account.id] = account
        self._save()
        return account

    def account_by_id(self, account_id: str) -> Optional[Account]:
        return self._accounts.get(account_id)

    def add_grant(self, file_id: str, account_id: str, role: Role) -> Grant:
        self._get(file_id)
        grant = Grant(file_id=file_id, account_id=account_id, role=role)
        self._grants = [g for g in self._grants
                        if not (g.file_id == file_id and g.account_id == account_id)]
        self._grants.append(grant)
        self._save()
        return grant

    # -- reading the hall ------------------------------------------------------

    def visible_files(self, account: Account) -> list[FileRec]:
        out = [self._copy(r) for r in self._files.values()
               if not r.trashed and self._may_see(account, r)]
        return self._newest_first(out)

    def trashed_files(self, account: Account) -> list[FileRec]:
        out = [self._copy(r) for r in self._files.values()
               if r.trashed and self._may_see(account, r)]
        return self._newest_first(out)

    def shelves(self, account: Account) -> list[Shelf]:
        return [s for s in self._shelves.values() if s.owner_id == account.id]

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
                body = self._content_path(rec.id).read_bytes().decode(
                    "utf-8", errors="replace")
                for line in body.splitlines():
                    if q in line.lower():
                        snippet = line.strip()[:140]
                        break
            if in_name or snippet is not None:
                hits.append(SearchHit(file=rec, in_name=in_name, snippet=snippet))
        return hits

    def usage(self) -> StoreUsage:
        used = 0
        for fid in self._files:
            path = self._content_path(fid)
            if path.exists():
                used += path.stat().st_size
        total = shutil.disk_usage(self._root).total
        return StoreUsage(used_bytes=used, total_bytes=total)

    # -- acts ------------------------------------------------------------------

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

        final_name = self._free_name(account.id, shelf_id, name)
        file_id = uuid.uuid4().hex
        subdir = self._files_dir / file_id
        subdir.mkdir(parents=True)
        (subdir / _CONTENT_NAME).write_bytes(raw)

        rec = FileRec(
            id=file_id, name=final_name, kind=_kind_for(final_name),
            owner_id=account.id, size=len(raw), updated_at=time.time(),
            shelf_id=shelf_id, stone_count=1, trashed_at=None,
            media_label=_media_label(final_name, raw),
        )
        self._files[file_id] = rec
        self._seq[file_id] = self._next_seq
        self._next_seq += 1
        self._save()
        return UploadOutcome(name=final_name, ok=True, file_id=file_id)

    def _free_name(self, owner_id: str, shelf_id: Optional[str], name: str) -> str:
        taken = {r.name for r in self._files.values()
                 if r.owner_id == owner_id and r.shelf_id == shelf_id
                 and not r.trashed}
        if name not in taken:
            return name
        stem, ext = os.path.splitext(name)
        n = 2
        while f"{stem} ({n}){ext}" in taken:
            n += 1
        return f"{stem} ({n}){ext}"

    def rename(self, account: Account, file_id: str, new_name: str) -> FileRec:
        rec = self._get(file_id)
        self._require_owner(account, rec, "rename")
        rec.name = new_name
        rec.kind = _kind_for(new_name)
        rec.media_label = _media_label(
            new_name, self._content_path(file_id).read_bytes())
        self._save()
        return self._copy(rec)

    def make_copy(self, account: Account, file_id: str) -> FileRec:
        src = self._get(file_id)
        self._require_see(account, src)
        new_id = uuid.uuid4().hex
        subdir = self._files_dir / new_id
        subdir.mkdir(parents=True)
        shutil.copyfile(self._content_path(file_id), subdir / _CONTENT_NAME)
        rec = FileRec(
            id=new_id, name=src.name, kind=src.kind, owner_id=account.id,
            size=src.size, updated_at=time.time(), shelf_id=src.shelf_id,
            stone_count=1, trashed_at=None, media_label=src.media_label,
        )
        self._files[new_id] = rec
        self._seq[new_id] = self._next_seq
        self._next_seq += 1
        self._save()
        return self._copy(rec)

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
        rec.shelf_id = shelf_id
        self._save()
        return self._copy(rec)

    def set_starred(self, account: Account, file_id: str, starred: bool) -> None:
        rec = self._get(file_id)
        self._require_see(account, rec)
        ids = self._stars.setdefault(account.id, set())
        if starred:
            ids.add(file_id)
        else:
            ids.discard(file_id)
        self._save()

    def trash(self, account: Account, file_id: str) -> FileRec:
        rec = self._get(file_id)
        self._require_owner(account, rec, "move to Trash")
        if rec.trashed_at is None:
            rec.trashed_at = time.time()
            self._save()
        return self._copy(rec)

    def restore(self, account: Account, file_id: str) -> FileRec:
        rec = self._get(file_id)
        self._require_owner(account, rec, "restore")
        rec.trashed_at = None
        self._save()
        return self._copy(rec)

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
        subdir = self._files_dir / file_id
        if subdir.exists():
            shutil.rmtree(subdir)
        del self._files[file_id]
        self._seq.pop(file_id, None)
        self._grants = [g for g in self._grants if g.file_id != file_id]
        for ids in self._stars.values():
            ids.discard(file_id)
        self._save()

    def read_bytes(self, account: Account, file_id: str) -> bytes:
        rec = self._get(file_id)
        self._require_see(account, rec)
        return self._content_path(file_id).read_bytes()
