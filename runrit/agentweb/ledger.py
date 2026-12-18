"""The per-seat deed ledger (DESIGN 9.3, 10.5).

Append-only. Everything an agent does in the hall is carved under its
own name, with its time: files carved, stones cut, shares made, and
refusals too. There is no anonymous work in this hall, and a ledger
that accepts invented deed-words would be a lying ledger - kinds are
validated against vocab.DEED_KINDS.

Data lives outside the repo: the optional JSONL path is supplied by
the caller (config on the machine), never hardcoded here.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from runrit.agentweb import vocab


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class DeedLedger:
    """Append-only ledger of agent seats' deeds.

    Args:
        path: Optional path to a JSONL file (outside the repo). When
            given, every record is appended as one JSON line and
            flushed, and an existing file's deeds are loaded on
            construction so recent() sees the whole history.
        clock: Optional callable returning the current time, for
            deterministic tests. It may return a datetime (converted
            to ISO 8601 UTC) or a string (used as-is).
    """

    def __init__(self, path=None, clock=None):
        self._path = Path(path) if path is not None else None
        self._clock = clock
        self._lock = threading.Lock()
        self._deeds: list[dict] = []
        if self._path is not None and self._path.exists():
            with self._path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    self._deeds.append(json.loads(line))

    def _now_iso(self) -> str:
        if self._clock is None:
            return _utc_now_iso()
        value = self._clock()
        if isinstance(value, str):
            return value
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        return str(value)

    def record(self, seat_id, seat_name, kind, file_id=None, stone_id=None, detail="") -> dict:
        """Append one deed and return it. Unknown kind raises ValueError."""
        if kind not in vocab.DEED_KINDS:
            raise ValueError(
                f"Unknown deed kind {kind!r}; the ledger only carves the "
                f"hall's own deed-words: {', '.join(vocab.DEED_KINDS)}."
            )
        deed = {
            "ts": self._now_iso(),
            "seat_id": seat_id,
            "seat_name": seat_name,
            "kind": kind,
            "file_id": file_id,
            "stone_id": stone_id,
            "detail": detail,
        }
        with self._lock:
            self._deeds.append(deed)
            if self._path is not None:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(deed) + "\n")
                    fh.flush()
        return dict(deed)

    def recent(self, seat_id, limit=50) -> list[dict]:
        """Newest-first deeds for one seat only."""
        with self._lock:
            deeds = [dict(d) for d in self._deeds if d.get("seat_id") == seat_id]
        deeds.reverse()
        return deeds[:limit]

    def all_recent(self, limit=50) -> list[dict]:
        """Newest-first deeds across all seats (for wardens)."""
        with self._lock:
            deeds = [dict(d) for d in self._deeds]
        deeds.reverse()
        return deeds[:limit]
