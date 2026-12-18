"""Rúnrit media routing and upload honesty (WS-6).

Implements DESIGN.md §5.4 (route rule) and §5.2 (upload honesty, Law 3).
Stdlib only.
"""
from __future__ import annotations

from dataclasses import dataclass

_VIEWER_KINDS = frozenset({"image", "audio", "video"})
_EDITOR_KINDS = frozenset({"markdown"})

_EXT_KIND = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".webp": "image",
    ".svg": "image",
    ".wav": "audio",
    ".mp3": "audio",
    ".ogg": "audio",
    ".flac": "audio",
    ".mp4": "video",
    ".webm": "video",
    ".mov": "video",
}


def route_for(kind: str) -> str:
    """Return where /file/<id> opens for a file of this kind (§5.4).

    Media kinds (image, audio, video) open the viewer; markdown opens
    the editor. Unknown kinds raise ValueError — an honest refusal,
    never a guess.
    """
    if kind in _VIEWER_KINDS:
        return "viewer"
    if kind in _EDITOR_KINDS:
        return "editor"
    raise ValueError(f"unknown file kind: {kind!r}")


def classify_name(name: str) -> str | None:
    """Classify a file by its name's extension.

    This is a hint for upload intake only; the probe's magic bytes are
    the truth and override the name wherever they disagree.
    Returns None when the extension is not recognised.
    """
    if not name:
        return None
    dot = name.rfind(".")
    if dot < 0:
        return None
    return _EXT_KIND.get(name[dot:].lower())


@dataclass(frozen=True)
class UploadItem:
    """One file's outcome in an upload batch."""

    name: str
    ok: bool
    cause: str | None = None


def batch_report(items) -> dict:
    """Report an upload batch honestly (§5.2, Law 3).

    Successes stay succeeded; a failure never poisons the batch and
    never hides its cause. Failed entries carry name AND cause.
    Summary is in words-ready form, e.g. '3 added, 1 failed'.
    """
    items = list(items)
    succeeded = [it.name for it in items if it.ok]
    failed = [
        {"name": it.name, "cause": it.cause}
        for it in items
        if not it.ok
    ]
    n_ok = len(succeeded)
    n_fail = len(failed)
    if n_fail == 0:
        summary = f"{n_ok} added"
    elif n_ok == 0:
        summary = f"0 added, {n_fail} failed"
    else:
        summary = f"{n_ok} added, {n_fail} failed"
    return {
        "succeeded": succeeded,
        "failed": failed,
        "added": n_ok,
        "failed_count": n_fail,
        "total": len(items),
        "summary": summary,
    }


def retry_list(items) -> list:
    """Names that may be offered 'Try again' — exactly the failed ones."""
    return [it.name for it in items if not it.ok]
