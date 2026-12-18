"""The Tired Walk — WS-3's tablet gate (DESIGN §11, §12).

For Margaret's kin: a tired user, one-handed, on a tablet in bad light.
Nothing is removed at tablet width — only re-folded (§11) — touch
targets are 44 px minimum, the focus ring is a visible violet, motion
honours prefers-reduced-motion, and every door says what it is in words.

These are static/render checks: the rendered hall page comes from
render.hall_page over a hand-built view-model (and, for the page the
app actually serves, from GET / through the WSGI surface), and the
stylesheet is read from runrit/hall/static/hall.css on disk.
"""

from __future__ import annotations

import re
import time
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest

from runrit.hall import render
from runrit.hall.contracts import (
    FileKind, FileRec, Place, Sort, StoreUsage,
)

from walkkit import ASTA, assert_success, upload

CSS_PATH = (Path(__file__).resolve().parents[1]
            / "runrit" / "hall" / "static" / "hall.css")

# The house violet and its deep shade (DESIGN §4.1) — the focus ring
# must be this violet, by token, by variable, or by value.
VIOLET_MARKS = ("violet", "--violet", "#5b2ea6", "#3d1d73",
                "91,46,166", "91, 46, 166", "61,29,115", "61, 29, 115")


# ---------------------------------------------------------------------------
# Hand-built view-models for render.hall_page
# ---------------------------------------------------------------------------


def _live_file():
    return FileRec(
        id="file-live", name="saga-notes.md", kind=FileKind.MARKDOWN,
        owner_id=ASTA.id, size=412, updated_at=time.time(),
    )


def _trashed_file():
    return FileRec(
        id="file-trashed", name="old-count.md", kind=FileKind.MARKDOWN,
        owner_id=ASTA.id, size=128, updated_at=time.time(),
        trashed_at=time.time(),
    )


def _vm(place, files):
    return {
        "account": ASTA,
        "files": files,
        "place": place,
        "place_name": place.value,
        "shelves": [],
        "starred_ids": set(),
        "starred": set(),
        "grants_index": {},
        "grants": {},
        "usage": StoreUsage(used_bytes=1024, total_bytes=1 << 40),
        "query": "",
        "sort": Sort.LAST_CARVED,
        "view": "cards",
    }


def render_hall(vm):
    """render.hall_page over the hand-built vm. The vm's exact shape is
    the front slice's detail (see the friction note in
    docs/ws3-acceptance.md): a mapping first, then attribute access."""
    try:
        return render.hall_page(vm)
    except (TypeError, AttributeError, KeyError):
        return render.hall_page(SimpleNamespace(**vm))


@pytest.fixture()
def hall_html():
    return render_hall(_vm(Place.HALL, [_live_file()]))


@pytest.fixture()
def trash_html():
    return render_hall(_vm(Place.TRASH, [_trashed_file()]))


@pytest.fixture()
def css():
    assert CSS_PATH.exists(), f"hall stylesheet missing at {CSS_PATH}"
    return CSS_PATH.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# The page itself
# ---------------------------------------------------------------------------


def test_viewport_meta(hall_html):
    """A tablet page that cannot scale to the tablet is not a tablet
    page: the viewport meta must be present (§11)."""
    assert re.search(r'<meta[^>]+name=["\']viewport["\']', hall_html,
                     re.IGNORECASE), "rendered hall page has no viewport meta"


def test_served_page_has_viewport_meta(hall):
    """The same check on the page the app actually serves at GET /."""
    store, client = hall
    upload(client, ASTA, "saga-notes.md", b"# Saga notes\n")
    resp = client.get("/", account=ASTA)
    assert_success(resp, "GET /")
    assert re.search(r'<meta[^>]+name=["\']viewport["\']', resp.text,
                     re.IGNORECASE), "served hall page has no viewport meta"


class _ButtonAudit(HTMLParser):
    """Every <button>: its visible text and its aria-label, if any."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.buttons = []
        self._open = None

    def handle_starttag(self, tag, attrs):
        if tag == "button":
            self._open = {"aria-label": dict(attrs).get("aria-label"),
                          "text": ""}

    def handle_data(self, data):
        if self._open is not None:
            self._open["text"] += data

    def handle_endtag(self, tag):
        if tag == "button" and self._open is not None:
            self.buttons.append(self._open)
            self._open = None


def _audit_buttons(html_text, where):
    audit = _ButtonAudit()
    audit.feed(html_text)
    assert audit.buttons, f"no <button> found in {where} at all"
    nameless = [b for b in audit.buttons
                if not b["text"].strip() and not (b["aria-label"] or "").strip()]
    assert not nameless, (
        f"{len(nameless)} button(s) in {where} carry neither visible "
        f"text nor an aria-label — a door that mumbles (§11, §12)")


def test_every_button_is_named_in_render(hall_html):
    _audit_buttons(hall_html, "render.hall_page output")


def test_every_button_is_named_when_served(hall):
    store, client = hall
    upload(client, ASTA, "saga-notes.md", b"# Saga notes\n")
    resp = client.get("/", account=ASTA)
    assert_success(resp, "GET /")
    _audit_buttons(resp.text, "the served hall page")


def test_mode_critical_doors_speak_their_names(hall_html, trash_html):
    """The doors a tired hand must not mistake are present AS WORDS
    (Law 2: every label a verb and an object)."""
    assert "Take a copy" in hall_html
    assert "Move to Trash" in hall_html
    assert "Restore" in trash_html


# ---------------------------------------------------------------------------
# The stylesheet — §11's tablet band and §12's promises, read from disk
# ---------------------------------------------------------------------------


def _media_blocks(css_text):
    """Yield (prelude, body) for each @media block, braces matched."""
    blocks = []
    for match in re.finditer(r"@media[^{]+\{", css_text):
        prelude = match.group(0)
        depth, i = 1, match.end()
        while i < len(css_text) and depth:
            if css_text[i] == "{":
                depth += 1
            elif css_text[i] == "}":
                depth -= 1
            i += 1
        blocks.append((prelude, css_text[match.end():i - 1]))
    return blocks


def test_breakpoints_768_and_1200(css):
    """§11's bands exist: tablet from 768 px, desktop from 1200 px."""
    preludes = [p for p, _ in _media_blocks(css)]
    assert any("768px" in p for p in preludes), (
        f"no 768px media breakpoint; preludes: {preludes}")
    assert any("1200px" in p for p in preludes), (
        f"no 1200px media breakpoint; preludes: {preludes}")


def test_tablet_band_touch_targets_44px(css):
    """In the tablet band (768–1199 px), a touch-target rule sets a
    minimum size of at least 44 px (§11: 44 px minimum everywhere on
    touch widths)."""
    candidates = []
    for prelude, body in _media_blocks(css):
        if "768px" not in prelude:
            continue
        # Prefer the true band (bounded above); a plain min-width:768px
        # block is an acceptable second reading.
        bounded = "1199px" in prelude or "1200px" in prelude
        candidates.append((bounded, body))
    assert candidates, "no media block opens at 768px"
    candidates.sort(key=lambda c: not c[0])
    for _, body in candidates:
        for prop, value in re.findall(
                r"(min-height|min-width)\s*:\s*([0-9]+(?:\.[0-9]+)?)px", body):
            if float(value) >= 44:
                return
    raise AssertionError(
        "no ≥44px min-height/min-width touch-target rule in the "
        "tablet band (768px media block)")


def test_focus_visible_violet_ring(css):
    """§12: a visible violet focus ring — a :focus-visible rule whose
    outline speaks in the house violet (§4.1)."""
    rules = re.findall(r":focus-visible[^{]*\{([^}]*)\}", css)
    assert rules, "no :focus-visible rule in hall.css"
    for rule in rules:
        low = rule.lower()
        if "outline" in low and any(mark in low for mark in VIOLET_MARKS):
            return
    raise AssertionError(
        f":focus-visible rule(s) carry no violet outline: {rules}")


def test_prefers_reduced_motion(css):
    """§12: motion honours prefers-reduced-motion — the block exists."""
    assert re.search(r"@media[^{]*prefers-reduced-motion", css), (
        "no prefers-reduced-motion block in hall.css")
