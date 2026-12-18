"""True-aspect layout geometry for the Runrit media viewer (DESIGN 5.4).

Pure functions, stdlib only. Pictures are shown at TRUE ASPECT ALWAYS:
never stretched, never squashed, in every zoom mode (fit / actual / fill).
"""
from __future__ import annotations

from fractions import Fraction

__all__ = ["fit_box", "actual_box", "fill_box", "aspect_of", "viewer_bar"]

_KIND_WORDS = {
    "image": "Picture", "picture": "Picture", "photo": "Picture",
    "pic": "Picture", "still": "Picture", "img": "Picture",
    "audio": "Sound", "sound": "Sound", "music": "Sound", "song": "Sound",
    "video": "Film", "film": "Film", "movie": "Film", "motion": "Film",
}

def _dim(value, name):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive dimension, got {value!r}")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"{name} must be a whole number of pixels, got {value!r}")
        value = int(value)
    if not isinstance(value, int):
        raise ValueError(f"{name} must be a positive dimension, got {value!r}")
    if value <= 0:
        raise ValueError(f"{name} must be positive, got {value!r}")
    return value

def _ceil_div(a, b):
    return -(-a // b)

def aspect_of(w, h):
    """Exact aspect ratio of a w x h box, as a Fraction."""
    return Fraction(_dim(w, "width"), _dim(h, "height"))

def fit_box(src_w, src_h, view_w, view_h):
    """Largest box inside the viewport with the source's aspect."""
    src_w = _dim(src_w, "src_w"); src_h = _dim(src_h, "src_h")
    view_w = _dim(view_w, "view_w"); view_h = _dim(view_h, "view_h")
    # Width-limiting when view_w/src_w <= view_h/src_h (cross-multiplied, exact).
    if view_w * src_h <= view_h * src_w:
        w, h = view_w, (view_w * src_h) // src_w
    else:
        w, h = (view_h * src_w) // src_h, view_h
    return (max(1, w), max(1, h))

def actual_box(src_w, src_h):
    """The source size itself; the viewer scrolls if it exceeds the viewport."""
    return (_dim(src_w, "src_w"), _dim(src_h, "src_h"))

def fill_box(src_w, src_h, view_w, view_h):
    """Smallest box covering the viewport with the source's aspect (may overflow)."""
    src_w = _dim(src_w, "src_w"); src_h = _dim(src_h, "src_h")
    view_w = _dim(view_w, "view_w"); view_h = _dim(view_h, "view_h")
    if view_w * src_h >= view_h * src_w:
        w, h = view_w, _ceil_div(view_w * src_h, src_w)
    else:
        w, h = _ceil_div(view_h * src_w, src_h), view_h
    return (max(1, w), max(1, h))

def _format_duration(duration_s):
    if duration_s is None:
        return ""
    if isinstance(duration_s, bool) or not isinstance(duration_s, (int, float)):
        raise ValueError(f"duration_s must be non-negative, got {duration_s!r}")
    if duration_s < 0:
        raise ValueError(f"duration_s must be non-negative, got {duration_s!r}")
    total = int(duration_s)
    if total >= 3600:
        return f"{total//3600}:{(total%3600)//60:02d}:{total%60:02d}"
    return f"{total//60}:{total%60:02d}"

def _format_size(size_bytes):
    if size_bytes is None:
        return ""
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, (int, float)):
        raise ValueError(f"size_bytes must be non-negative, got {size_bytes!r}")
    if size_bytes < 0:
        raise ValueError(f"size_bytes must be non-negative, got {size_bytes!r}")
    n = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(n)} B"
            text = f"{n:.1f}"
            if text.endswith(".0"):
                text = text[:-2]
            return f"{text} {unit}"
        n /= 1024
    return f"{n:.1f} TB"

def viewer_bar(info: dict) -> dict:
    """Slim-bar model for DESIGN 5.4: name, kind word, dimensions/duration, size."""
    if not isinstance(info, dict):
        raise ValueError("viewer_bar info must be a dict")
    name = info.get("name") or ""
    raw_kind = str(info.get("kind") or "").strip().lower()
    kind_word = _KIND_WORDS.get(raw_kind, raw_kind.capitalize() if raw_kind else "Picture")
    width = info.get("width"); height = info.get("height")
    dims = ""
    if width is not None and height is not None:
        dims = f"{_dim(width, 'width')} \u00d7 {_dim(height, 'height')} px"
    duration = _format_duration(info.get("duration_s"))
    # For audio/video the bar shows duration in place of pixel dimensions.
    dimensions = duration if (kind_word in ("Sound", "Film") and duration) else dims
    if not dimensions:
        dimensions = duration or dims
    size = _format_size(info.get("size_bytes"))
    return {
        "name": name, "kind": kind_word, "kind_word": kind_word,
        "dimensions": dimensions, "dimensions_words": dimensions,
        "duration": duration, "duration_words": duration,
        "size": size, "size_words": size,
    }
