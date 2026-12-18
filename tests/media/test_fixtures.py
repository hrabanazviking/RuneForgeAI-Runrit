"""Verify every WS-6 fixture against FIXTURES.md — re-measured, never trusted."""
import hashlib, json, re, subprocess
from pathlib import Path
import pytest
from PIL import Image

FIX = Path(__file__).parent / "fixtures"
EXPECTED_IMAGES = {
    "portrait.jpg": (900, 1600, "JPEG"),
    "portrait.png": (900, 1600, "PNG"),
    "landscape.jpg": (1600, 900, "JPEG"),
    "panorama.jpg": (4000, 800, "JPEG"),
    "square.png": (800, 800, "PNG"),
    "tiny.png": (16, 16, "PNG"),
}
EXPECTED_AV = {
    "audio_tone.wav": (None, None, 2.0),
    "audio_tone.mp3": (None, None, 2.0),
    "video_landscape.mp4": (640, 360, 3.0),
    "video_portrait.mp4": (360, 640, 3.0),
}
ALL = list(EXPECTED_IMAGES) + list(EXPECTED_AV) + ["corrupt.jpg"]

def manifest():
    rows = {}
    for line in (FIX / "FIXTURES.md").read_text().splitlines():
        if line.startswith("| ") and not line.startswith("| Filename") and "---" not in line:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 6:
                rows[cells[0]] = {"kind": cells[1], "format": cells[2], "dims": cells[3], "bytes": int(cells[4]), "sha256": cells[5]}
    return rows

def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-show_entries", "stream=width,height,codec_type", "-of", "json", str(p)], capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    dur = float(d["format"]["duration"])
    w = h = None
    for s in d.get("streams", []):
        if s.get("codec_type") == "video":
            w, h = s["width"], s["height"]
    return w, h, dur

def test_manifest_covers_all_fixtures():
    rows = manifest()
    assert sorted(rows) == sorted(ALL), f"manifest {sorted(rows)} != fixtures {sorted(ALL)}"
    for name in ALL:
        assert (FIX / name).is_file(), name

@pytest.mark.parametrize("name", ALL)
def test_sha256_and_size_match_manifest(name):
    p = FIX / name
    rows = manifest()
    assert hashlib.sha256(p.read_bytes()).hexdigest() == rows[name]["sha256"], name
    assert p.stat().st_size == rows[name]["bytes"], name

@pytest.mark.parametrize("name,exp", list(EXPECTED_IMAGES.items()))
def test_image_dimensions_match_manifest(name, exp):
    w, h, fmt = exp
    with Image.open(FIX / name) as im:
        assert (im.width, im.height) == (w, h), name
        assert im.format == fmt, name
    assert manifest()[name]["dims"] == f"{w}x{h}", name
    assert manifest()[name]["format"] == fmt, name

@pytest.mark.parametrize("name,exp", list(EXPECTED_AV.items()))
def test_av_dimensions_and_duration_match_manifest(name, exp):
    w, h, dur = exp
    pw, ph, pdur = probe(FIX / name)
    assert (pw, ph) == (w, h), name
    assert pdur == pytest.approx(dur, abs=0.15), name
    dims = manifest()[name]["dims"]
    if w:
        assert dims == f"{w}x{h}, {pdur:.2f} s", name
    else:
        assert dims == f"{pdur:.2f} s", name

def test_corrupt_jpg_is_truncated_landscape_and_unreadable():
    corrupt = (FIX / "corrupt.jpg").read_bytes()
    assert len(corrupt) == 200
    assert corrupt == (FIX / "landscape.jpg").read_bytes()[:200]
    with pytest.raises(Exception):
        with Image.open(FIX / "corrupt.jpg") as im:
            im.load()
