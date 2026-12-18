"""WS-3 FRONT slice tests — runrit.hall.render.hall_page.

Fixtures are built by hand from the frozen contracts dataclasses;
assertions are on the rendered HTML string (the pure function's output).
"""

import time
import unittest

from runrit.hall.contracts import (
    Account,
    AccountKind,
    FileKind,
    FileRec,
    Shelf,
    StoreUsage,
)
from runrit.hall.render import hall_page

NOW = time.time()

HUMAN = Account(id="u1", name="Volmarr", kind=AccountKind.HUMAN, is_warden=True)
AGENT = Account(id="a1", name="Sága", kind=AccountKind.AGENT)

SHELF = Shelf(id="s1", name="Forge notes", owner_id="u1")


def rec(**kw):
    base = dict(
        id="f1",
        name="notes.md",
        kind=FileKind.MARKDOWN,
        owner_id="u1",
        size=2048,
        updated_at=NOW - 3600,
        stone_count=3,
    )
    base.update(kw)
    return FileRec(**base)


def fv(r, **kw):
    base = dict(rec=r, starred=False, eye=False, holders=[],
                grantor=None, preview="# Notes\nFirst real line.",
                snippet=None)
    base.update(kw)
    return base


def vm(**kw):
    base = dict(
        account=HUMAN,
        place="hall",
        shelf_id=None,
        shelves=[SHELF],
        counts={"hall": 1, "mine": 1, "shared": 0, "starred": 0,
                "media": 0, "trash": 0},
        files=[],
        usage=StoreUsage(used_bytes=13_000_000_000,
                         total_bytes=1_800_000_000_000),
        sort="last_carved",
        view="cards",
        query="",
        flash=None,
        store_down=False,
    )
    base.update(kw)
    return base


class HallPageTests(unittest.TestCase):

    def test_empty_hall_sentence_and_doors(self):
        page = hall_page(vm(files=[], counts={}))
        self.assertIn(
            "The hall is empty. Every saga starts with a single file.", page)
        self.assertIn("New Markdown file", page)
        self.assertIn('href="/act/new"', page)
        self.assertIn("Upload", page)
        self.assertIn('href="/act/upload"', page)

    def test_search_empty_names_query(self):
        page = hall_page(vm(files=[], query="wyrdstone"))
        self.assertIn("wyrdstone", page)
        self.assertIn("Clear the search", page)
        self.assertIn("New file with this name", page)

    def test_trash_agent_gets_no_purge_form(self):
        trashed = rec(trashed_at=NOW - 5 * 86400, owner_id="a1")
        page = hall_page(vm(account=AGENT, place="trash",
                            files=[fv(trashed)]))
        self.assertIn("kept 30 days — 25 days left", page)
        self.assertIn("Restore", page)
        self.assertNotIn("/act/purge", page)
        self.assertNotIn("Empty permanently", page)

    def test_trash_human_owner_gets_purge_form(self):
        trashed = rec(trashed_at=NOW - 5 * 86400)
        page = hall_page(vm(place="trash", files=[fv(trashed)]))
        self.assertIn("kept 30 days — 25 days left", page)
        self.assertIn('action="/act/purge"', page)
        # Two explicit confirm checkboxes are required.
        self.assertEqual(page.count('type="checkbox" name="confirm_'), 2)
        self.assertIn('name="confirm_one" required', page)
        self.assertIn('name="confirm_two" required', page)

    def test_media_card_shows_kind_words_not_fake_image(self):
        media = rec(id="f9", name="forge-door.png", kind=FileKind.IMAGE,
                    media_label="2048 × 3072")
        page = hall_page(vm(files=[fv(media, preview="")]))
        self.assertIn("Picture", page)
        self.assertIn("2048 × 3072", page)
        self.assertNotIn("<img", page)

    def test_agent_grantor_carries_agent_word(self):
        shared = rec(owner_id="a9")
        page = hall_page(vm(files=[fv(
            shared, grantor={"name": "Véyrúnn", "kind": "agent"})]))
        self.assertIn("Véyrúnn", page)
        self.assertIn('kindmark agent', page)
        self.assertIn(">agent</span>", page)

    def test_meter_words_present(self):
        page = hall_page(vm())
        self.assertIn("of 1.6 TB on the Pi's drive", page)
        self.assertIn("12.1 GB", page)

    def test_menu_contains_all_nine_doors(self):
        page = hall_page(vm(files=[fv(rec())]))
        self.assertIn('href="/file/f1">Open</a>', page)
        self.assertIn('href="/file/f1?view=fair">Open formatted</a>', page)
        self.assertIn('href="/file/f1/share">Share…</a>', page)
        self.assertIn('href="/file/f1/stones">Version stones…</a>', page)
        self.assertIn('action="/act/rename"', page)
        self.assertIn("Rename", page)
        self.assertIn('action="/act/move"', page)
        self.assertIn('name="shelf_id"', page)
        self.assertIn("Move to shelf", page)
        self.assertIn('href="/file/f1/copy">Take a copy (.md)</a>', page)
        self.assertIn('action="/act/copy"', page)
        self.assertIn("Make a copy", page)
        self.assertIn('action="/act/trash"', page)
        self.assertIn("Move to Trash", page)

    def test_malicious_filename_is_escaped(self):
        evil = rec(name="<script>alert(1)</script>.md")
        page = hall_page(vm(files=[fv(evil)]))
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;.md", page)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertNotIn("<script", page)

    def test_star_eye_and_stone_words(self):
        page = hall_page(vm(files=[fv(rec(), starred=True, eye=True)]))
        self.assertIn('action="/act/unstar"', page)
        self.assertIn("read-only for you", page)
        self.assertIn("3 stones", page)
        self.assertIn('name="file_id"', page)

    def test_rows_view_and_store_down(self):
        page = hall_page(vm(files=[fv(rec())], view="rows"))
        self.assertIn('<table class="rows">', page)
        self.assertIn("Last carved", page)
        down = hall_page(vm(files=[fv(rec())], store_down=True))
        self.assertIn("The Store cannot be reached", down)
        self.assertIn("Try again", down)
        self.assertIn("Last seen", down)
        self.assertIn("last-seen", down)

    def test_agent_seats_place_visibility(self):
        self.assertIn("Agent seats", hall_page(vm()))  # warden
        plain = Account(id="u2", name="Margaret", kind=AccountKind.HUMAN)
        self.assertNotIn("Agent seats", hall_page(vm(account=plain)))
        self.assertIn("Agent seats", hall_page(vm(account=AGENT)))


if __name__ == "__main__":
    unittest.main()
