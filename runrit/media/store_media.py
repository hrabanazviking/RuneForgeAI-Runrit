"""WS-6 live wiring (INT-CORE): media listing over a real WS-2 Store.

Lists the Store's media files by PROBING the stored bytes (magic bytes
only, via probe.probe_bytes -- never the filename), and orders them
through gallery.media_place (newest-carved first, name tie-break).
Files whose bytes do not probe as image/audio/video are not media and
are left out -- honestly, by the probe's verdict. Stdlib only.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

from runrit.media.gallery import FileRecord as GalleryRecord, media_place
from runrit.media.probe import MediaInfo, ProbeError, probe_bytes


@dataclass(frozen=True)
class MediaEntry:
    file_id: str
    name: str
    kind: str
    relpath: str
    owner: str
    info: MediaInfo
    gallery_record: GalleryRecord


def list_media(store) -> list[MediaEntry]:
    """Media entries for *store* (a runrit.store.Store), gallery-ordered."""
    entries: dict[str, MediaEntry] = {}
    gallery_records = []
    for record in store.list_files():
        try:
            data = store.read(record.file_id)
            info = probe_bytes(data)
        except Exception:
            continue
        if info.kind not in ("image", "audio", "video"):
            continue
        info.size_bytes = len(data)
        name = os.path.basename(record.relpath)
        shelf = os.path.dirname(record.relpath) or None
        grec = GalleryRecord(
            file_id=record.file_id, name=name, kind=info.kind, shelf=shelf,
            owner=record.owner,
            last_carved=datetime.fromtimestamp(record.created_at),
            size_bytes=len(data))
        gallery_records.append(grec)
        entries[record.file_id] = MediaEntry(
            file_id=record.file_id, name=name, kind=info.kind,
            relpath=record.relpath, owner=record.owner, info=info,
            gallery_record=grec)
    ordered = media_place(gallery_records)
    return [entries[g.file_id] for g in ordered]
