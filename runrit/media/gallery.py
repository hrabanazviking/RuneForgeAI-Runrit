"""Media place / gallery model for Runrit.

Implements DESIGN.md section 3.2 (the Media place), section 5.2
(hall previews) and section 5.4 (viewer arrow-key walking).
Stdlib only.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

MEDIA_KINDS = frozenset({"image", "audio", "video"})

_KIND_WORDS = {"image": "Picture", "audio": "Sound", "video": "Film"}
_PREVIEW_KINDS = {"image": "picture", "audio": "waveform", "video": "poster"}


@dataclass(frozen=True)
class FileRecord:
    file_id: str
    name: str
    kind: str  # 'markdown' | 'image' | 'audio' | 'video'
    shelf: Optional[str]
    owner: str
    last_carved: datetime
    size_bytes: int
    alt_text: str = ""


@dataclass(frozen=True)
class WalkStep:
    current: FileRecord
    previous: Optional[FileRecord]
    next: Optional[FileRecord]
    position: str

    @property
    def prev(self) -> Optional[FileRecord]:
        return self.previous

    @property
    def next_record(self) -> Optional[FileRecord]:
        return self.next

    @property
    def previous_record(self) -> Optional[FileRecord]:
        return self.previous

    @property
    def position_words(self) -> str:
        return self.position


def media_place(records: Iterable[FileRecord]) -> list[FileRecord]:
    """Only media kinds, newest-carved first; ties broken by name."""
    media = [r for r in records if r.kind in MEDIA_KINDS]
    # Stable sort: name ascending first, then last_carved descending,
    # so equal timestamps keep name order.
    media.sort(key=lambda r: r.name)
    media.sort(key=lambda r: r.last_carved, reverse=True)
    return media


def card_model(record: FileRecord) -> dict:
    """Gallery card model for one media record (DESIGN 5.2)."""
    kind_word = _KIND_WORDS.get(record.kind, record.kind)
    preview_kind = _PREVIEW_KINDS.get(record.kind, "picture")
    accessible_name = record.alt_text if record.alt_text else record.name
    return {
        "file_id": record.file_id,
        "name": record.name,
        "kind": record.kind,
        "kind_word": kind_word,
        "preview_kind": preview_kind,
        "preview": preview_kind,
        "alt_text": record.alt_text,
        "accessible_name": accessible_name,
        "shelf": record.shelf,
        "owner": record.owner,
        "last_carved": record.last_carved,
        "size_bytes": record.size_bytes,
    }


def walk(records: Iterable[FileRecord], shelf: Optional[str], current_id: str) -> WalkStep:
    """Arrow-key walking within one shelf, in media_place order (5.4).

    At the ends, previous/next are None (no wrap). Unknown current_id
    -- including a record that is not media in this shelf -- raises ValueError.
    """
    ordered = [r for r in media_place(records) if r.shelf == shelf]
    for idx, rec in enumerate(ordered):
        if rec.file_id == current_id:
            previous = ordered[idx - 1] if idx > 0 else None
            nxt = ordered[idx + 1] if idx + 1 < len(ordered) else None
            return WalkStep(
                current=rec,
                previous=previous,
                next=nxt,
                position=f"{idx + 1} of {len(ordered)}",
            )
    raise ValueError(f"unknown media file_id in shelf {shelf!r}: {current_id!r}")
