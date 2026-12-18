"""The Stone Row — immutable version stones (DESIGN §8.4, §3.3).

A stone is cut at every carving settle, every restore, and every agent
write. Stones are immutable, attributed (carver name AND kind), and named.
Restore is additive: it first cuts a *Before the restore* stone of the
living text, then makes the chosen stone live and cuts a stone for that —
history is never falsified.

The fold rule (§8.4): settles closer than a breath mint ONE stone whose
span says how long the carving ran. Here a breath is `fold_window` seconds
(default 60) between settles by the SAME carver; pinned stones (restores
and their guards) never fold and are never folded into. The rule is
published in Help by the UI crews; the constant lives in one place, here.

Storage: <data_root>/.runrit/stones/<file_id>/<stone_id>.stone (bytes)
         <data_root>/.runrit/stones/<file_id>/<stone_id>.json  (the card)
"""

from __future__ import annotations

import difflib
import json
import os
import threading
import time
from dataclasses import dataclass

from .errors import StoneNotFound
from .store import Carver, Store, atomic_write, content_hash

FOLD_WINDOW_SECONDS = 60.0


def _word_delta(old: bytes, new: bytes) -> tuple[int, int]:
    old_w = old.decode("utf-8", "replace").split()
    new_w = new.decode("utf-8", "replace").split()
    added = removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            a=old_w, b=new_w, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


@dataclass
class Stone:
    stone_id: str
    file_id: str
    carver: Carver
    cut_at: float
    sha256: str
    size: int
    name: str = ""            # holder-given name; gold in the Row
    note: str = ""
    words_added: int = 0
    words_removed: int = 0
    span_seconds: float = 0.0  # >0 when settles folded into this stone
    last_settle_at: float = 0.0  # epoch of the newest settle in this stone
    pinned: bool = False       # restore stones and their guards never fold
    displaced_stone_id: str = ""  # set by an unconditional agent carve (§10.4)

    @property
    def display_name(self) -> str:
        if self.name:
            return self.name
        return "Stone of " + time.strftime("%Y-%m-%d %H:%M", time.localtime(self.cut_at))

    def as_dict(self):
        return {
            "stone_id": self.stone_id, "file_id": self.file_id,
            "carver": self.carver.as_dict(), "cut_at": self.cut_at,
            "sha256": self.sha256, "size": self.size, "name": self.name,
            "note": self.note, "words_added": self.words_added,
            "words_removed": self.words_removed,
            "span_seconds": self.span_seconds, "pinned": self.pinned,
            "last_settle_at": self.last_settle_at or self.cut_at,
            "displaced_stone_id": self.displaced_stone_id,
        }

    @classmethod
    def from_dict(cls, d):
        return cls(stone_id=d["stone_id"], file_id=d["file_id"],
                   carver=Carver.from_dict(d["carver"]), cut_at=d["cut_at"],
                   sha256=d["sha256"], size=d["size"], name=d.get("name", ""),
                   note=d.get("note", ""), words_added=d.get("words_added", 0),
                   words_removed=d.get("words_removed", 0),
                   span_seconds=d.get("span_seconds", 0.0),
                   last_settle_at=d.get("last_settle_at", d["cut_at"]),
                   pinned=d.get("pinned", False),
                   displaced_stone_id=d.get("displaced_stone_id", ""))


class StoneStore:
    def __init__(self, store: Store, fold_window: float = FOLD_WINDOW_SECONDS):
        self.store = store
        self.fold_window = float(fold_window)
        self.root = os.path.join(store.meta_dir, "stones")
        self._lock = threading.RLock()
        os.makedirs(self.root, exist_ok=True)

    # -- paths / io -------------------------------------------------------
    def _dir(self, file_id: str) -> str:
        return os.path.join(self.root, file_id)

    def _content_path(self, file_id: str, stone_id: str) -> str:
        return os.path.join(self._dir(file_id), stone_id + ".stone")

    def _card_path(self, file_id: str, stone_id: str) -> str:
        return os.path.join(self._dir(file_id), stone_id + ".json")

    def _save_card(self, stone: Stone) -> None:
        atomic_write(self._card_path(stone.file_id, stone.stone_id),
                     json.dumps(stone.as_dict(), indent=1, sort_keys=True).encode("utf-8"))

    def _load_card(self, file_id: str, stone_id: str) -> Stone:
        path = self._card_path(file_id, stone_id)
        if not os.path.exists(path):
            raise StoneNotFound(
                "No stone of that name stands in this file's Row.",
                remedy="List the Stone Row to find the stone's name.")
        with open(path, "rb") as fh:
            return Stone.from_dict(json.loads(fh.read().decode("utf-8")))

    def _next_id(self, file_id: str) -> str:
        existing = self.list_stones(file_id)
        return "s%04d" % (len(existing) + 1)

    # -- the Row ------------------------------------------------------------
    def list_stones(self, file_id: str) -> list[Stone]:
        """Oldest first; the Row UI reverses for newest-first display."""
        directory = self._dir(file_id)
        if not os.path.isdir(directory):
            return []
        stones = []
        for name in os.listdir(directory):
            if name.endswith(".json"):
                stones.append(self._load_card(file_id, name[:-5]))
        stones.sort(key=lambda s: (s.cut_at, s.stone_id))
        return stones

    def latest(self, file_id: str) -> Stone | None:
        stones = self.list_stones(file_id)
        return stones[-1] if stones else None

    def get(self, file_id: str, stone_id: str) -> Stone:
        return self._load_card(file_id, stone_id)

    def read(self, file_id: str, stone_id: str) -> bytes:
        self._load_card(file_id, stone_id)  # raises StoneNotFound honestly
        with open(self._content_path(file_id, stone_id), "rb") as fh:
            return fh.read()

    def name_stone(self, file_id: str, stone_id: str, name: str) -> Stone:
        with self._lock:
            stone = self._load_card(file_id, stone_id)
            stone.name = name
            self._save_card(stone)
            return stone

    # -- cutting -------------------------------------------------------------
    def cut(self, file_id: str, content: bytes, carver: Carver,
            name: str = "", note: str = "", pinned: bool = False,
            fold: bool = True, displaced_stone_id: str = "") -> Stone:
        """Cut a stone of `content` for `file_id`. With fold=True (the
        settle path), a settle by the same carver within the fold window
        of an unpinned latest stone folds into that stone: its content,
        hash, and word-delta move, its span grows. Pinned stones and
        restore paths pass fold=False."""
        with self._lock:
            now = time.time()
            prev_content = None
            last = self.latest(file_id)
            if (fold and last is not None and not pinned and not last.pinned
                    and last.carver.name == carver.name
                    and last.carver.kind == carver.kind
                    and now - last.last_settle_at < self.fold_window):
                prev_content = self.read(file_id, last.stone_id)
                first = self._stone_before(file_id, last.stone_id)
                base = self.read(file_id, first.stone_id) if first else b""
                added, removed = _word_delta(base, content)
                atomic_write(self._content_path(file_id, last.stone_id), content)
                last.sha256 = content_hash(content)
                last.size = len(content)
                last.span_seconds = now - last.cut_at
                last.last_settle_at = now
                last.words_added, last.words_removed = added, removed
                if note:
                    last.note = note
                self._save_card(last)
                return last
            if last is not None:
                prev_content = self.read(file_id, last.stone_id)
            added, removed = _word_delta(prev_content or b"", content)
            stone = Stone(stone_id=self._next_id(file_id), file_id=file_id,
                          carver=carver, cut_at=now, last_settle_at=now,
                          sha256=content_hash(content), size=len(content),
                          name=name, note=note, words_added=added,
                          words_removed=removed, pinned=pinned,
                          displaced_stone_id=displaced_stone_id)
            os.makedirs(self._dir(file_id), exist_ok=True)
            atomic_write(self._content_path(file_id, stone.stone_id), content)
            self._save_card(stone)
            return stone

    def _stone_before(self, file_id: str, stone_id: str) -> Stone | None:
        stones = self.list_stones(file_id)
        for i, s in enumerate(stones):
            if s.stone_id == stone_id:
                return stones[i - 1] if i > 0 else None
        return None

    # -- restore (additive, §8.4) ----------------------------------------------
    def restore(self, file_id: str, stone_id: str, carver: Carver) -> Stone:
        """Make a stone's text the living file — additively. The living
        text first becomes its own pinned stone (*Before the restore*),
        then the chosen stone's text is written and itself cut as a new
        pinned stone. Returns the new stone. Nothing is deleted, ever."""
        with self._lock:
            target = self._load_card(file_id, stone_id)
            target_content = self.read(file_id, stone_id)
            current = self.store.read(file_id)
            if content_hash(current) != target.sha256:
                self.cut(file_id, current, carver, name="Before the restore",
                         note="Cut by a restore, so the present was not lost.",
                         pinned=True, fold=False)
            self.store.write(file_id, target_content)
            return self.cut(file_id, target_content, carver,
                            note="Restored from %s (%s)." % (target.stone_id,
                                                             target.display_name),
                            pinned=True, fold=False)
