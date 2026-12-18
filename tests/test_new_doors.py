"""The New menu's doors (DESIGN §5.2) — every door opens somewhere honest.

Added at WS-3 integration: the rail's New menu names four doors (New
Markdown file, New shelf, Upload a file, Upload media); the walk kit
drives each one against the real app + FixtureStore.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import walkkit
from walkkit import ASTA, assert_success, file_entries, find_entry


class NewDoorsTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store, self.client = walkkit.make_hall(Path(self._tmp.name))

    def test_each_new_door_opens_a_page_with_its_form(self):
        for door in ("/act/new", "/act/new-shelf",
                     "/act/upload", "/act/upload-media"):
            resp = self.client.get(door, account=ASTA)
            assert_success(resp, f"GET {door}")
            self.assertIn("<form", resp.text, door)
            self.assertIn("Back to the hall", resp.text, door)

    def test_new_markdown_file_creates_a_real_file(self):
        resp = self.client.post_form("/act/new", account=ASTA,
                                     fields={"name": "fresh-notes"})
        assert_success(resp, "POST /act/new")
        entries = file_entries(self.client.get("/api/files", account=ASTA))
        entry = next((e for e in entries
                      if (e.get("name") == "fresh-notes.md")), None)
        self.assertIsNotNone(entry, f"created file not in the hall: {entries!r}")
        file_id = entry.get("id") or entry.get("file_id")
        body = self.client.get(f"/file/{file_id}/copy", account=ASTA)
        self.assertIn(b"# fresh notes", body.body)

    def test_new_shelf_stands_in_the_rail(self):
        resp = self.client.post_form("/act/new-shelf", account=ASTA,
                                     fields={"name": "Forge notes"})
        assert_success(resp, "POST /act/new-shelf")
        page = self.client.get("/", account=ASTA)
        assert_success(page, "GET / after shelf")
        self.assertIn("Forge notes", page.text)


if __name__ == "__main__":
    unittest.main()
