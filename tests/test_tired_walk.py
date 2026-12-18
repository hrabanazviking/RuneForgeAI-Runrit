"""The Tired Walk — WS-3's tablet gate (DESIGN §11, §12).

For Margaret's kin: a tired user, one-handed, on a tablet in bad light.
Nothing is removed at tablet width — only re-folded (§11) — touch
targets are 44 px minimum, the focus ring is a visible violet, motion
honours prefers-reduced-motion, and every door says what it is in words.

These are static/render checks: the rendered hall page comes from
render.hall_page over a view-model in the fixed WS-3 shape (the same
shape runrit.hall.app builds), and for the page the app actually serves,
from GET / through the WSGI surface. The stylesheet is read from
runrit/hall/static/hall.css on disk.

(Converted from the proof slice's pytest draft to the house's stdlib
unittest battery at WS-3 integration; every check preserved.)
"""

from __future__ import annotations

import re
import tempfile
import time
import unittest
from html.parser import HTMLParser
from pathlib import Path

import walkkit
from runrit.hall import render
from runrit.hall.contracts import FileKind, FileRec, StoreUsage

from walkkit import ASTA, assert_success, upload

CSS_PATH = (Path(__file__).resolve().parents[1]
            / "runrit" / "hall" / "static" / "hall.css")

# The house violet and its deep shade (DESIGN §4.1) — the focus ring
# must be this violet, by token, by variable, or by value.
VIOLET_MARKS = ("violet", "--violet", "#5b2ea6", "#3d1d73",
                "91,46,166", "91, 46, 166", "61,29,115", "61, 29, 115")


# ---------------------------------------------------------------------------
# Hand-built view-models in the fixed WS-3 shape (as app.py builds them)
# ---------------------------------------------------------------------------


def _live_file():
    return FileRec(
        id="file-live", name="saga-notes.md", kind=FileKind.MARKDOWN,
        owner_id=ASTA.id, size=412, updated_at=time.time(), stone_count=2,
    )


def _trashed_file():
    return FileRec(
        id="file-trashed", name="old-count.md", kind=FileKind.MARKDOWN,
        owner_id=ASTA.id, size=128, updated_at=time.time(),
        trashed_at=time.time(),
    )


def _fv(rec):
    return {"rec": rec, "starred": False, "eye": False, "holders": [],
            "grantor": None, "preview": "# Saga notes\n", "snippet": None}


def _vm(place, files):
    return {
        "account": ASTA,
        "place": place,
        "shelf_id": None,
        "shelves": [],
        "counts": {"hall": len(files), "mine": len(files), "shared": 0,
                   "starred": 0, "media": 0,
                   "trash": len(files) if place == "trash" else 0},
        "files": files,
        "usage": StoreUsage(used_bytes=1024, total_bytes=1 << 40),
        "sort": "last_carved",
        "view": "cards",
        "query": "",
        "flash": None,
        "store_down": False,
    }


# ---------------------------------------------------------------------------
# Button audit (§11/§12: no door mumbles)
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------


class TiredWalkTests(unittest.TestCase):

    def setUp(self):
        self.hall_html = render.hall_page(_vm("hall", [_fv(_live_file())]))
        self.trash_html = render.hall_page(
            _vm("trash", [_fv(_trashed_file())]))
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store, self.client = walkkit.make_hall(Path(self._tmp.name))

    @property
    def css(self):
        self.assertTrue(CSS_PATH.exists(),
                        f"hall stylesheet missing at {CSS_PATH}")
        return CSS_PATH.read_text(encoding="utf-8")

    # -- the page itself ------------------------------------------------

    def test_viewport_meta(self):
        """A tablet page that cannot scale to the tablet is not a tablet
        page: the viewport meta must be present (§11)."""
        self.assertRegex(
            self.hall_html, r'<meta[^>]+name=["\']viewport["\']',
            "rendered hall page has no viewport meta")

    def test_served_page_has_viewport_meta(self):
        """The same check on the page the app actually serves at GET /."""
        upload(self.client, ASTA, "saga-notes.md", b"# Saga notes\n")
        resp = self.client.get("/", account=ASTA)
        assert_success(resp, "GET /")
        self.assertRegex(
            resp.text, r'<meta[^>]+name=["\']viewport["\']',
            "served hall page has no viewport meta")

    def test_every_button_is_named_in_render(self):
        _audit_buttons(self.hall_html, "render.hall_page output")

    def test_every_button_is_named_when_served(self):
        upload(self.client, ASTA, "saga-notes.md", b"# Saga notes\n")
        resp = self.client.get("/", account=ASTA)
        assert_success(resp, "GET /")
        _audit_buttons(resp.text, "the served hall page")

    def test_mode_critical_doors_speak_their_names(self):
        """The doors a tired hand must not mistake are present AS WORDS
        (Law 2: every label a verb and an object)."""
        self.assertIn("Take a copy", self.hall_html)
        self.assertIn("Move to Trash", self.hall_html)
        self.assertIn("Restore", self.trash_html)

    # -- the stylesheet ---------------------------------------------------

    def test_breakpoints_768_and_1200(self):
        """§11's bands exist: tablet from 768 px, desktop from 1200 px."""
        preludes = [p for p, _ in _media_blocks(self.css)]
        self.assertTrue(any("768px" in p for p in preludes),
                        f"no 768px media breakpoint; preludes: {preludes}")
        self.assertTrue(any("1200px" in p for p in preludes),
                        f"no 1200px media breakpoint; preludes: {preludes}")

    def test_tablet_band_touch_targets_44px(self):
        """In the tablet band (768–1199 px), a touch-target rule sets a
        minimum size of at least 44 px (§11)."""
        candidates = []
        for prelude, body in _media_blocks(self.css):
            if "768px" not in prelude:
                continue
            bounded = "1199px" in prelude or "1200px" in prelude
            candidates.append((bounded, body))
        self.assertTrue(candidates, "no media block opens at 768px")
        candidates.sort(key=lambda c: not c[0])
        for _, body in candidates:
            for prop, value in re.findall(
                    r"(min-height|min-width)\s*:\s*([0-9]+(?:\.[0-9]+)?)px",
                    body):
                if float(value) >= 44:
                    return
        self.fail("no ≥44px min-height/min-width touch-target rule in "
                  "the tablet band (768px media block)")

    def test_focus_visible_violet_ring(self):
        """§12: a visible violet focus ring — a :focus-visible rule whose
        outline speaks in the house violet (§4.1)."""
        rules = re.findall(r":focus-visible[^{]*\{([^}]*)\}", self.css)
        self.assertTrue(rules, "no :focus-visible rule in hall.css")
        for rule in rules:
            low = rule.lower()
            if "outline" in low and any(m in low for m in VIOLET_MARKS):
                return
        self.fail(f":focus-visible rule(s) carry no violet outline: {rules}")

    def test_prefers_reduced_motion(self):
        """§12: motion honours prefers-reduced-motion — the block exists."""
        self.assertRegex(self.css, r"@media[^{]*prefers-reduced-motion",
                         "no prefers-reduced-motion block in hall.css")


if __name__ == "__main__":
    unittest.main()
