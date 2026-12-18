"""WS-6 gate acceptance chain (coordinator-written, integration branch).

Chains the real slices together over the real fixture corpus:
probe(fixtures) -> layout(fit/fill at tablet + desktop viewports) with the
true-aspect invariant, and stones put/replace/restore over real fixture
bytes proving the earlier picture restores whole (sha256-exact).
"""
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import pytest

from runrit.media.probe import probe_file, ProbeError
from runrit.media.layout import fit_box, fill_box
from runrit.media.stones import StoneStore

FIX = Path(__file__).parent / "fixtures"
VIEWPORTS = [(820, 1180), (1180, 820), (1440, 900), (1920, 1080)]
SHAPES = [("portrait.jpg", 900, 1600), ("landscape.jpg", 1600, 900),
          ("panorama.jpg", 4000, 800)]


def _aspect_holds(w, h, sw, sh):
    # floor/ceil invariant: cross-product error below one source unit
    return abs(w * sh - h * sw) < max(sw, sh)


@pytest.mark.parametrize("name,sw,sh", SHAPES)
def test_probe_then_layout_true_aspect(name, sw, sh):
    info = probe_file(FIX / name)
    assert (info.width, info.height) == (sw, sh)
    for vw, vh in VIEWPORTS:
        w, h = fit_box(sw, sh, vw, vh)
        assert w <= vw and h <= vh
        assert _aspect_holds(w, h, sw, sh), (name, vw, vh, w, h)
        w, h = fill_box(sw, sh, vw, vh)
        assert w >= vw and h >= vh
        assert _aspect_holds(w, h, sw, sh), (name, vw, vh, w, h)


def test_corrupt_fixture_refused():
    with pytest.raises(ProbeError):
        probe_file(FIX / "corrupt.jpg")


def test_replaced_picture_stone_restores_whole():
    a = (FIX / "portrait.jpg").read_bytes()
    b = (FIX / "landscape.jpg").read_bytes()
    sha_a = hashlib.sha256(a).hexdigest()
    store = StoneStore()
    t = datetime(2026, 12, 18, tzinfo=timezone.utc)
    store.put("pic", a, "Yrsa", "human", t)
    store.replace("pic", b, "Yrsa", "human", t)
    assert hashlib.sha256(store.living("pic")).hexdigest() != sha_a
    first = store.stones("pic")[-1]
    store.restore("pic", first.stone_id, "Yrsa", "human", t)
    assert hashlib.sha256(store.living("pic")).hexdigest() == sha_a
