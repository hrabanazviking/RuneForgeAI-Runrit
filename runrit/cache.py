"""The cache — speed with honesty (DESIGN §8.2).

Opening a file serves it from the local cache instantly and checks the
Store behind the user's back. If the Store's stone is newer, the caller
is told — the page refreshes with a notice, or, if the user has already
typed, §8.3 (two carvers) governs. The cache also keeps the carving
journal: every edit lands in the journal on disk, fsynced, so a crashed
service or a dead connection loses no word.

The cache lives beside the service (config's cache root), never in the
Store and never in the repo.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass

from .store import Store, atomic_write, content_hash
from .stones import StoneStore


@dataclass
class CacheEntry:
    file_id: str
    content: bytes
    sha256: str
    stone_id: str          # the stone this content answers to ("" if none)
    served_from_cache: bool


@dataclass
class Freshness:
    status: str            # "current" | "store_newer" | "store_missing"
    store_sha256: str = ""
    store_stone_id: str = ""


class FileCache:
    def __init__(self, cache_dir: str):
        self.cache_dir = os.path.abspath(cache_dir)
        self.journal_dir = os.path.join(self.cache_dir, "journal")
        os.makedirs(self.journal_dir, exist_ok=True)
        self._lock = threading.RLock()

    # -- entry io -----------------------------------------------------------
    def _content_path(self, file_id: str) -> str:
        return os.path.join(self.cache_dir, file_id + ".cache")

    def _meta_path(self, file_id: str) -> str:
        return os.path.join(self.cache_dir, file_id + ".json")

    def _read_entry(self, file_id: str) -> CacheEntry | None:
        try:
            with open(self._meta_path(file_id), "rb") as fh:
                meta = json.loads(fh.read().decode("utf-8"))
            with open(self._content_path(file_id), "rb") as fh:
                content = fh.read()
        except (OSError, ValueError):
            return None
        if content_hash(content) != meta.get("sha256"):
            return None  # a torn cache entry is no entry; the Store is truth
        return CacheEntry(file_id=file_id, content=content,
                          sha256=meta["sha256"],
                          stone_id=meta.get("stone_id", ""),
                          served_from_cache=True)

    def put(self, file_id: str, content: bytes, stone_id: str = "") -> CacheEntry:
        with self._lock:
            atomic_write(self._content_path(file_id), content)
            meta = {"file_id": file_id, "sha256": content_hash(content),
                    "stone_id": stone_id, "cached_at": time.time()}
            atomic_write(self._meta_path(file_id),
                         json.dumps(meta, indent=1, sort_keys=True).encode("utf-8"))
            return CacheEntry(file_id, content, meta["sha256"], stone_id, False)

    # -- the §8.2 behaviour ----------------------------------------------------
    def load(self, store: Store, stones: StoneStore, file_id: str) -> CacheEntry:
        """Serve instantly from cache when a sound entry exists; otherwise
        read the Store and populate. Freshness is a separate, explicit
        check (check_freshness) so the caller decides how to break the
        news — silently adopting is §8.2 only when no words are at risk."""
        entry = self._read_entry(file_id)
        if entry is not None:
            return entry
        content, h = store.read_with_hash(file_id)
        latest = stones.latest(file_id)
        return self.put(file_id, content, latest.stone_id if latest else "")

    def check_freshness(self, store: Store, stones: StoneStore,
                        file_id: str) -> Freshness:
        entry = self._read_entry(file_id)
        try:
            _, store_hash = store.read_with_hash(file_id)
        except Exception:
            return Freshness(status="store_missing")
        latest = stones.latest(file_id)
        store_stone = latest.stone_id if latest else ""
        if entry is not None and entry.sha256 == store_hash:
            return Freshness(status="current", store_sha256=store_hash,
                             store_stone_id=store_stone)
        return Freshness(status="store_newer", store_sha256=store_hash,
                         store_stone_id=store_stone)

    def refresh(self, store: Store, stones: StoneStore, file_id: str) -> CacheEntry:
        """Adopt the Store's current content into the cache."""
        content, _ = store.read_with_hash(file_id)
        latest = stones.latest(file_id)
        return self.put(file_id, content, latest.stone_id if latest else "")

    def background_check(self, store: Store, stones: StoneStore, file_id: str,
                         on_newer, interval: float = 5.0) -> threading.Event:
        """The check behind the user's back: a daemon thread that reports
        (via on_newer) the moment the Store holds a newer carving. Returns
        the stop event. Plain process, no service, no residue."""
        stop = threading.Event()

        def loop():
            while not stop.wait(interval):
                fresh = self.check_freshness(store, stones, file_id)
                if fresh.status == "store_newer":
                    on_newer(fresh)
                    return
        thread = threading.Thread(target=loop, daemon=True,
                                  name="runrit-freshness-%s" % file_id)
        thread.start()
        return stop

    # -- the carving journal (crash safety) --------------------------------------
    def _journal_bin(self, file_id: str) -> str:
        return os.path.join(self.journal_dir, file_id + ".bin")

    def _journal_meta(self, file_id: str) -> str:
        return os.path.join(self.journal_dir, file_id + ".json")

    def write_journal(self, file_id: str, content: bytes, meta: dict) -> None:
        """Every edit, on disk and fsynced before the debounce even starts:
        this is what 'no word lost' is made of."""
        with self._lock:
            atomic_write(self._journal_bin(file_id), content)
            atomic_write(self._journal_meta(file_id),
                         json.dumps(meta, indent=1, sort_keys=True).encode("utf-8"))

    def read_journal(self, file_id: str) -> tuple[bytes, dict] | None:
        try:
            with open(self._journal_meta(file_id), "rb") as fh:
                meta = json.loads(fh.read().decode("utf-8"))
            with open(self._journal_bin(file_id), "rb") as fh:
                content = fh.read()
        except (OSError, ValueError):
            return None
        return content, meta

    def clear_journal(self, file_id: str) -> None:
        with self._lock:
            for path in (self._journal_bin(file_id), self._journal_meta(file_id)):
                try:
                    os.unlink(path)
                except OSError:
                    pass

    def journal_file_ids(self) -> list[str]:
        out = []
        if os.path.isdir(self.journal_dir):
            for name in os.listdir(self.journal_dir):
                if name.endswith(".json"):
                    out.append(name[:-5])
        return out
