"""The Store — Rúnrit's file store with unchanging file-ids.

Layout under the data root (the Pi's external drive in service; DESIGN §3.3,
WS-0's on-disk shape is integrated here until WS-0 lands its own):

    <data_root>/<shelf>/<name>.md        living files at real paths
    <data_root>/.runrit/registry.json    file-id registry (atomic writes)
    <data_root>/.runrit/stones/<id>/...  the Stone Row (see stones.py)
    <data_root>/.runrit/trash/<id>/...   soft trash; the Row survives (§8.4)

Identity is the file-id, never the path: renames and shelf moves keep
shares, stones, and agent references whole. Shelves are one level deep
(DESIGN §3.2, Decision 5). No address, port, or root is hardcoded — the
data root arrives from config at construction.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import threading
import time
import uuid
from dataclasses import dataclass, field

from .errors import (FileNotInStore, PathOutsideStore, ShelfTooDeep,
                     StoreRecoveryRequired)

META_DIR = ".runrit"
REGISTRY_NAME = "registry.json"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _fsync_dir(path: str) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write(path: str, data: bytes) -> None:
    """Write bytes so a crash mid-write leaves the old file whole:
    temp file in the same directory, fsync, rename, fsync the directory."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, ".tmp-%d-%s" % (os.getpid(), uuid.uuid4().hex))
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    _fsync_dir(directory)


@dataclass(frozen=True)
class Carver:
    """Who carved: a name and a kind (\"human\" or \"agent\"). The kind is
    always carried, because wherever a name appears the kind is shown (§3.3)."""

    name: str
    kind: str = "human"

    def __post_init__(self):
        if self.kind not in ("human", "agent"):
            raise ValueError("carver kind must be 'human' or 'agent'")

    def as_dict(self):
        return {"name": self.name, "kind": self.kind}

    @classmethod
    def from_dict(cls, d):
        return cls(name=d["name"], kind=d.get("kind", "human"))


@dataclass
class FileRecord:
    file_id: str
    relpath: str            # path inside the Store, '/'-separated
    kind: str = "markdown"  # markdown | image | audio | video | other
    owner: str = ""
    created_at: float = 0.0
    trashed_at: float | None = None
    trash_name: str = ""    # basename while in trash

    def as_dict(self):
        return {
            "file_id": self.file_id, "relpath": self.relpath,
            "kind": self.kind, "owner": self.owner,
            "created_at": self.created_at, "trashed_at": self.trashed_at,
            "trash_name": self.trash_name,
        }

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: d.get(k) for k in
                      ("file_id", "relpath", "kind", "owner", "created_at",
                       "trashed_at", "trash_name")})


_KIND_BY_EXT = {
    ".md": "markdown", ".markdown": "markdown",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image",
    ".webp": "image", ".svg": "image",
    ".mp3": "audio", ".ogg": "audio", ".wav": "audio", ".flac": "audio",
    ".mp4": "video", ".webm": "video", ".mov": "video", ".mkv": "video",
}


def kind_for(relpath: str) -> str:
    return _KIND_BY_EXT.get(os.path.splitext(relpath)[1].lower(), "other")


class Store:
    """The file store. Thread-safe; the registry is the single truth for
    identity, the files themselves are the truth for content."""

    def __init__(self, data_root: str):
        self.data_root = os.path.abspath(data_root)
        self.meta_dir = os.path.join(self.data_root, META_DIR)
        self.registry_path = os.path.join(self.meta_dir, REGISTRY_NAME)
        self.trash_dir = os.path.join(self.meta_dir, "trash")
        self._lock = threading.RLock()
        self._records: dict[str, FileRecord] = {}
        self._recovery_reason: str | None = None
        os.makedirs(self.meta_dir, exist_ok=True)
        os.makedirs(self.trash_dir, exist_ok=True)
        self._load_registry()

    # -- reachability -----------------------------------------------------
    def available(self) -> bool:
        """The hall answers: the data root is present and writable."""
        with self._lock:
            if self._recovery_reason is not None:
                return False
            try:
                return os.path.isdir(self.data_root) and os.access(self.data_root, os.W_OK)
            except OSError:
                return False

    def _require_writable(self) -> None:
        # Called under the instance lock before any mutation. Never clear an
        # uncertain restore merely because the disk has become reachable.
        if self._recovery_reason is not None:
            raise StoreRecoveryRequired(self._recovery_reason)

    # -- registry ----------------------------------------------------------
    def _load_registry(self) -> None:
        if os.path.exists(self.registry_path):
            with open(self.registry_path, "rb") as fh:
                raw = json.loads(fh.read().decode("utf-8"))
            self._records = {fid: FileRecord.from_dict(d)
                             for fid, d in raw.get("files", {}).items()}

    def _save_registry(self) -> None:
        raw = {"version": 1,
               "files": {fid: r.as_dict() for fid, r in self._records.items()}}
        atomic_write(self.registry_path,
                     json.dumps(raw, indent=1, sort_keys=True).encode("utf-8"))

    # -- paths --------------------------------------------------------------
    def _check_relpath(self, relpath: str) -> str:
        rel = relpath.replace("\\", "/").strip("/")
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if not parts or any(p == ".." for p in parts):
            raise PathOutsideStore(
                "That path leaves the Store.",
                remedy="Name a file inside the Store, on at most one shelf.")
        if parts[0] == META_DIR:
            raise PathOutsideStore(
                "That path is the Store's own keeping.",
                remedy="Name a file on a shelf or in the hall, not under .runrit.")
        if len(parts) > 2:
            raise ShelfTooDeep(
                "Shelves are one level deep in this hall.",
                remedy="Move the file onto a single shelf.")
        return "/".join(parts)

    def abspath(self, record: FileRecord) -> str:
        if record.trashed_at is not None:
            return os.path.join(self.trash_dir, record.file_id, record.trash_name)
        return os.path.join(self.data_root, *record.relpath.split("/"))

    # -- identity ------------------------------------------------------------
    def get(self, file_id: str) -> FileRecord:
        with self._lock:
            try:
                return self._records[file_id]
            except KeyError:
                raise FileNotInStore(
                    "No file of that name lives in the Store.",
                    remedy="List the Store to find the file's id.") from None

    def find_by_path(self, relpath: str) -> FileRecord | None:
        rel = self._check_relpath(relpath)
        with self._lock:
            for r in self._records.values():
                if r.relpath == rel and r.trashed_at is None:
                    return r
            return None

    def list_files(self, include_trashed: bool = False) -> list[FileRecord]:
        with self._lock:
            return [r for r in self._records.values()
                    if include_trashed or r.trashed_at is None]

    # -- lifecycle ------------------------------------------------------------
    def create(self, relpath: str, content: bytes, owner: str = "") -> FileRecord:
        """Create a new living file and register its id. The first stone is
        the caller's to cut (WS-2's engine does it in the same breath)."""
        rel = self._check_relpath(relpath)
        with self._lock:
            self._require_writable()
            if self.find_by_path(rel) is not None:
                raise FileNotInStore(
                    "A file already lives at that path.",
                    remedy="Open the existing file, or choose another name.")
            record = FileRecord(file_id="f_" + uuid.uuid4().hex,
                                relpath=rel, kind=kind_for(rel), owner=owner,
                                created_at=time.time())
            atomic_write(self.abspath(record), content)
            self._records[record.file_id] = record
            self._save_registry()
            return record

    def register_existing(self, relpath: str, owner: str = "") -> FileRecord:
        """Adopt a file already lying on a shelf into the registry."""
        rel = self._check_relpath(relpath)
        with self._lock:
            self._require_writable()
            existing = self.find_by_path(rel)
            if existing is not None:
                return existing
            if not os.path.isfile(os.path.join(self.data_root, *rel.split("/"))):
                raise FileNotInStore(
                    "No file lies at that path on the drive.",
                    remedy="Check the path against the Store's shelves.")
            record = FileRecord(file_id="f_" + uuid.uuid4().hex,
                                relpath=rel, kind=kind_for(rel), owner=owner,
                                created_at=time.time())
            self._records[record.file_id] = record
            self._save_registry()
            return record

    def rename(self, file_id: str, new_relpath: str) -> FileRecord:
        """Rename/move within the Store. The id — and with it every share,
        stone, and agent reference — is unmoved (DESIGN §3.3)."""
        rel = self._check_relpath(new_relpath)
        with self._lock:
            self._require_writable()
            record = self.get(file_id)
            if record.trashed_at is not None:
                raise FileNotInStore("A file in Trash cannot be renamed.",
                                     remedy="Restore it from Trash first.")
            other = self.find_by_path(rel)
            if other is not None and other.file_id != file_id:
                raise FileNotInStore(
                    "A file already lives at that path.",
                    remedy="Choose another name.")
            old_abs = self.abspath(record)
            record.relpath = rel
            record.kind = kind_for(rel)
            new_abs = self.abspath(record)
            if old_abs != new_abs:
                os.makedirs(os.path.dirname(new_abs), exist_ok=True)
                os.replace(old_abs, new_abs)
                _fsync_dir(os.path.dirname(new_abs))
            self._save_registry()
            return record

    # -- content --------------------------------------------------------------
    def read(self, file_id: str) -> bytes:
        record = self.get(file_id)
        with open(self.abspath(record), "rb") as fh:
            return fh.read()

    def read_with_hash(self, file_id: str) -> tuple[bytes, str]:
        data = self.read(file_id)
        return data, content_hash(data)

    def write(self, file_id: str, content: bytes) -> str:
        """Atomic write-back of a living file. Returns the new content hash.
        Only the carving engine calls this; stones are cut around it."""
        with self._lock:
            self._require_writable()
            record = self.get(file_id)
            atomic_write(self.abspath(record), content)
            return content_hash(content)

    # -- trash (soft; the Stone Row survives, §8.4) -----------------------------
    def trash(self, file_id: str) -> FileRecord:
        with self._lock:
            self._require_writable()
            record = self.get(file_id)
            if record.trashed_at is not None:
                return record
            src = self.abspath(record)
            record.trash_name = os.path.basename(src)
            dst_dir = os.path.join(self.trash_dir, record.file_id)
            os.makedirs(dst_dir, exist_ok=True)
            os.replace(src, os.path.join(dst_dir, record.trash_name))
            record.trashed_at = time.time()
            self._save_registry()
            return record

    def purge_trashed(self, file_id: str) -> None:
        """Permanently remove a TRASHED file: its trash bytes and its
        registry entry. The only hard delete in the Store, added for
        WS-3-REAL at the Hall's guarded purge gate (DESIGN §14 decision
        4): callers must already have proven the file is trashed, the
        actor is the owner or a warden, the act was confirmed twice,
        and the actor is not an agent. A living file cannot be purged.
        """
        import shutil
        with self._lock:
            self._require_writable()
            record = self.get(file_id)
            if record.trashed_at is None:
                raise FileNotInStore(
                    "Only a file in Trash may be purged.",
                    remedy="Move the file to Trash first.")
            trash_subdir = os.path.join(self.trash_dir, record.file_id)
            if os.path.isdir(trash_subdir):
                shutil.rmtree(trash_subdir)
            del self._records[file_id]
            self._save_registry()

    def restore_from_trash(self, file_id: str) -> FileRecord:
        """Publish a regular trashed file without replacing a directory entry.

        Requires hard links on the same filesystem; there is no overwrite
        fallback. Both names are retained on uncertain registry publication.
        The recovery latch belongs to this instance, not to a crash journal.
        """
        with self._lock:
            self._require_writable()
            record = self.get(file_id)
            if record.trashed_at is None:
                return record
            other = self.find_by_path(record.relpath)
            if other is not None and other.file_id != file_id:
                raise FileNotInStore(
                    "Another file now lives at that path.",
                    remedy="Rename or move the file now living there, "
                           "then restore from Trash again.")

            src = self.abspath(record)
            dst = os.path.join(self.data_root, *record.relpath.split("/"))
            if not stat.S_ISREG(os.lstat(src).st_mode):
                raise OSError("Trash restoration requires a regular file.")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                # Atomic no-replace: even a late arrival or dangling symlink
                # occupies the name. Until the link succeeds the record and
                # its Trash path remain unchanged.
                os.link(src, dst, follow_symlinks=False)
            except FileExistsError as exc:
                raise FileNotInStore(
                    "A file already lies at that path.",
                    remedy="Move the file lying there aside, "
                           "then restore from Trash again.") from exc

            # Two names, one inode (not independent backups). Do not remove
            # the Trash name until the registry has been published.
            old_trashed_at, old_trash_name = record.trashed_at, record.trash_name
            record.trashed_at, record.trash_name = None, ""
            try:
                _fsync_dir(os.path.dirname(dst))
                self._save_registry()
            except Exception as exc:
                record.trashed_at, record.trash_name = old_trashed_at, old_trash_name
                self._recovery_reason = (
                    "Restore registry commit is uncertain; both paths were kept. "
                    "Stop using this Store for writes and reconcile the on-disk "
                    "registry and files before retrying.")
                raise StoreRecoveryRequired(self._recovery_reason) from exc

            try:
                os.unlink(src)
            except OSError as exc:
                # The registry is already living. Block subsequent writes,
                # including a new trash operation whose source and target
                # might otherwise still be links to the same inode.
                self._recovery_reason = (
                    "Restore was registered, but the Trash link could not be "
                    "removed; the living file is intact. Stop using this Store "
                    "for writes and reconcile the leftover Trash link.")
                raise StoreRecoveryRequired(self._recovery_reason) from exc
            _fsync_dir(os.path.dirname(src))
            return record
