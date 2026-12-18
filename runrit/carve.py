"""The Carving engine — autosave, cache, stones, two carvers (DESIGN §8).

One CarveSession per open file per seat. The contract, in §8's own terms:

- The Carving word (§8.1): one of six states at all times, always in words.
  Silence about the whereabouts of the user's words is designed out.
- Opening serves the cache instantly; a newer Store carving is adopted
  with a notice when no words are at risk, and is a two-carvers meeting
  when they are (§8.2, §8.3).
- Every edit is journaled to disk (fsynced) before the debounce starts;
  write-back is atomic; a settle cuts a stone (fold rule, §8.4).
- Two carvers: nothing is overwritten, nobody is punished. The incoming
  carving is already a stone; the local words stay; the meeting is the
  carver's to judge (keep mine / take theirs — and theirs-or-mine, the
  set-aside words are kept as a stone by default).
- Agents carve through carve_with_precondition (§10.4): a write names the
  stone it saw; a stale base is refused with the current stone's name,
  never silently applied.
"""

from __future__ import annotations

import enum
import threading
import time
from dataclasses import dataclass

from .cache import FileCache
from .errors import TwoCarvers
from .store import Carver, Store, content_hash
from .stones import Stone, StoneStore


class CarveState(enum.Enum):
    SETTLED = "settled"
    WORKING = "working"
    DIRTY_WAITING = "dirty_waiting"
    HELD = "held"
    TWO_CARVERS = "two_carvers"
    FAILED = "failed"

    def word(self, carved_at: float | None = None) -> str:
        """The Carving word, §8.1 — always words, never a bare icon."""
        if self is CarveState.SETTLED:
            stamp = time.strftime("%H:%M:%S", time.localtime(carved_at)) if carved_at else ""
            return "Carved ᛫ %s" % stamp
        return {
            CarveState.WORKING: "Carving…",
            CarveState.DIRTY_WAITING: "Carving soon…",
            CarveState.HELD: "Held in cache — will carve when the hall answers",
            CarveState.TWO_CARVERS: "Two carvers — see the Stone Row",
            CarveState.FAILED: "The carving failed — your words are held. Try again",
        }[self]


@dataclass
class ConflictInfo:
    """A two-carvers meeting (§8.3): who carved, when, and their text."""
    their_stone_id: str
    their_stone_name: str
    their_carver: Carver
    their_cut_at: float
    their_content: bytes


class CarveSession:
    def __init__(self, store: Store, stones: StoneStore, cache: FileCache,
                 file_id: str, carver: Carver, debounce: float = 0.8,
                 adopt_journal: bool = True):
        self.store = store
        self.stones = stones
        self.cache = cache
        self.file_id = file_id
        self.carver = carver
        self.debounce = float(debounce)
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None
        self._retry_stop = threading.Event()
        self._retry_thread: threading.Thread | None = None
        self.state = CarveState.SETTLED
        self.conflict: ConflictInfo | None = None
        self.notice: str = ""          # §8.2's one-line notice, when it happened
        self.last_carved_at: float | None = None
        self.last_stone: Stone | None = None

        entry = cache.load(store, stones, file_id)
        self.content = entry.content
        self.base_hash = entry.sha256
        self.base_stone_id = entry.stone_id
        if stones.latest(file_id) is None:
            first = stones.cut(file_id, entry.content, carver,
                               note="First stone.", fold=False)
            self.base_stone_id = first.stone_id
            cache.put(file_id, entry.content, first.stone_id)
        fresh = cache.check_freshness(store, stones, file_id)
        if fresh.status == "store_newer":
            adopted = cache.refresh(store, stones, file_id)
            self.content = adopted.content
            self.base_hash = adopted.sha256
            self.base_stone_id = adopted.stone_id
            self.notice = ("A newer carving was waiting — "
                           "the page now matches the Store")
        if adopt_journal:
            journal = cache.read_journal(file_id)
            if journal is not None:
                pending, meta = journal
                if meta.get("base_hash") == self.base_hash and pending != self.content:
                    self.content = pending
                    self.state = CarveState.DIRTY_WAITING
                    self._schedule_settle()

    # -- the word -------------------------------------------------------------
    @property
    def word(self) -> str:
        return self.state.word(self.last_carved_at)

    @property
    def dirty(self) -> bool:
        return content_hash(self.content) != self.base_hash

    # -- editing ----------------------------------------------------------------
    def set_content(self, content: bytes) -> None:
        """A keystroke's landing: journal first (fsynced), then debounce."""
        with self._lock:
            self.content = content
            self.cache.write_journal(self.file_id, content, {
                "file_id": self.file_id,
                "carver": self.carver.as_dict(),
                "base_hash": self.base_hash,
                "base_stone_id": self.base_stone_id,
                "updated_at": time.time(),
            })
            if self.state not in (CarveState.TWO_CARVERS,):
                self.state = CarveState.DIRTY_WAITING
            self._schedule_settle()

    def _schedule_settle(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(self.debounce, self.settle)
        self._timer.daemon = True
        self._timer.start()

    # -- settling -----------------------------------------------------------------
    def settle(self) -> CarveState:
        """Write back to the original file and cut the stone. Idempotent;
        safe to call from the debounce, from retry, or from a UI's Try again."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self.state is CarveState.TWO_CARVERS:
                return self.state  # the meeting is the carver's to judge
            if not self.dirty and self.state is CarveState.SETTLED:
                return self.state
            self.state = CarveState.WORKING
            if not self.store.available():
                self.state = CarveState.HELD
                self._start_retry()
                return self.state
            try:
                _, current_hash = self.store.read_with_hash(self.file_id)
            except Exception:
                self.state = CarveState.HELD
                self._start_retry()
                return self.state
            if current_hash != self.base_hash:
                return self._enter_conflict()
            try:
                new_hash = self.store.write(self.file_id, self.content)
            except OSError:
                if not self.store.available():
                    self.state = CarveState.HELD
                    self._start_retry()
                else:
                    self.state = CarveState.FAILED
                return self.state
            stone = self.stones.cut(self.file_id, self.content, self.carver)
            self.base_hash = new_hash
            self.base_stone_id = stone.stone_id
            self.last_stone = stone
            self.last_carved_at = time.time()
            self.cache.put(self.file_id, self.content, stone.stone_id)
            self.cache.clear_journal(self.file_id)
            self.state = CarveState.SETTLED
            return self.state

    def _enter_conflict(self) -> CarveState:
        their_content, _ = self.store.read_with_hash(self.file_id)
        latest = self.stones.latest(self.file_id)
        self.conflict = ConflictInfo(
            their_stone_id=latest.stone_id if latest else "",
            their_stone_name=latest.display_name if latest else "",
            their_carver=latest.carver if latest else Carver("another carver"),
            their_cut_at=latest.cut_at if latest else 0.0,
            their_content=their_content)
        self.state = CarveState.TWO_CARVERS
        return self.state

    # -- the meeting's doors (§8.3) ------------------------------------------------
    def keep_mine(self) -> Stone:
        """My words carve on top; theirs remain in the Row, restorable."""
        with self._lock:
            assert self.state is CarveState.TWO_CARVERS and self.conflict
            new_hash = self.store.write(self.file_id, self.content)
            stone = self.stones.cut(
                self.file_id, self.content, self.carver,
                note="Kept mine in a two-carvers meeting with %s." %
                     self.conflict.their_stone_id, fold=False)
            self.base_hash = new_hash
            self.base_stone_id = stone.stone_id
            self.last_stone = stone
            self.last_carved_at = time.time()
            self.cache.put(self.file_id, self.content, stone.stone_id)
            self.cache.clear_journal(self.file_id)
            self.conflict = None
            self.state = CarveState.SETTLED
            return stone

    def take_theirs(self, keep_mine_as_stone: bool = True) -> Stone | None:
        """The page becomes their carving; my words are kept as a stone
        too — offered checked by default, because Law 3 (§8.3)."""
        with self._lock:
            assert self.state is CarveState.TWO_CARVERS and self.conflict
            kept = None
            if keep_mine_as_stone and self.dirty:
                kept = self.stones.cut(
                    self.file_id, self.content, self.carver,
                    note="Set aside in a two-carvers meeting; %s's carving was taken." %
                         self.conflict.their_carver.name, fold=False)
            self.content = self.conflict.their_content
            self.base_hash = content_hash(self.content)
            self.base_stone_id = self.conflict.their_stone_id
            self.cache.put(self.file_id, self.content, self.base_stone_id)
            self.cache.clear_journal(self.file_id)
            self.conflict = None
            self.state = CarveState.SETTLED
            return kept

    # -- held / failed recovery -------------------------------------------------------
    def _start_retry(self) -> None:
        if self._retry_thread is not None and self._retry_thread.is_alive():
            return
        self._retry_stop.clear()

        def loop():
            delay = 1.0
            while not self._retry_stop.wait(delay):
                if self.store.available():
                    self.settle()
                    return
                delay = min(delay * 2, 30.0)
        self._retry_thread = threading.Thread(
            target=loop, daemon=True, name="runrit-retry-%s" % self.file_id)
        self._retry_thread.start()

    def retry(self) -> CarveState:
        """Try again — one click, §8.1. Works from HELD and FAILED alike."""
        return self.settle()

    def close(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._retry_stop.set()

    # -- crash recovery ------------------------------------------------------------------
    @classmethod
    def recover(cls, store: Store, stones: StoneStore, cache: FileCache,
                carver: Carver, debounce: float = 0.8) -> list["CarveSession"]:
        """After a crash: every journal whose base still matches the Store
        reopens as a dirty session whose words settle on the debounce —
        no word lost. Journals whose base has moved reopen into the
        two-carvers state instead of overwriting anyone."""
        sessions = []
        for file_id in cache.journal_file_ids():
            journal = cache.read_journal(file_id)
            if journal is None:
                continue
            pending, meta = journal
            session = cls(store, stones, cache, file_id, carver,
                          debounce=debounce, adopt_journal=False)
            if meta.get("base_hash") == session.base_hash:
                if pending != session.content:
                    session.content = pending
                    session.state = CarveState.DIRTY_WAITING
                    session._schedule_settle()
            else:
                session.content = pending
                session._enter_conflict()
            sessions.append(session)
        return sessions


def carve_with_precondition(store: Store, stones: StoneStore, file_id: str,
                            content: bytes, carver: Carver,
                            base_stone_id: str | None = None,
                            unconditional: bool = False) -> Stone:
    """The agent's carve (§10.4). Names the stone it saw; a stale base is
    refused with the current stone's name — never silently applied. An
    unconditional carve (only where the seat's powers include it) reports
    the stone it displaced, on the stone it cuts."""
    latest = stones.latest(file_id)
    displaced = ""
    if base_stone_id is not None:
        current_id = latest.stone_id if latest else ""
        if current_id != base_stone_id:
            if not unconditional:
                raise TwoCarvers(
                    "The living file has moved since the stone you named.",
                    current_stone_id=current_id,
                    current_stone_name=latest.display_name if latest else "")
            displaced = current_id
    store.write(file_id, content)
    return stones.cut(file_id, content, carver, fold=False,
                      displaced_stone_id=displaced)
