"""Search + place-filter tests for FixtureStore (DESIGN §5.2, §3.2)."""

import io
import shutil
import tempfile
import unittest
from pathlib import Path

from runrit.hall.contracts import (
    Account, AccountKind, Place, Role, place_files,
)
from runrit.hall.fixture_store import FixtureStore

OWNER = Account(id="acc-volmarr", name="Volmarr", kind=AccountKind.HUMAN)
OTHER = Account(id="acc-yrsa", name="Yrsa", kind=AccountKind.HUMAN)


class SearchCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="runrit-search-")
        self.store = FixtureStore(Path(self.tmp) / "store")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def upload(self, account=OWNER, name="saga.md", body=b""):
        out = self.store.upload(account, name, io.BytesIO(body))
        self.assertTrue(out.ok, out.reason)
        return out


class TestSearch(SearchCase):
    def test_body_only_word_found_with_snippet(self):
        body = b"# Heading\nThe hall keeps a dragonscale hidden here.\nLast line.\n"
        out = self.upload(body=body)
        hits = self.store.search(OWNER, "dragonscale")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].file.id, out.file_id)
        self.assertFalse(hits[0].in_name)
        self.assertEqual(hits[0].snippet,
                         "The hall keeps a dragonscale hidden here.")

    def test_search_is_case_insensitive(self):
        self.upload(body=b"Wyrd weaves the WEB.\n")
        self.assertEqual(len(self.store.search(OWNER, "wyrd")), 1)
        self.assertEqual(len(self.store.search(OWNER, "WEB")), 1)

    def test_name_match_flagged_in_name(self):
        out = self.upload(name="dragonscale-notes.md", body=b"nothing here\n")
        hits = self.store.search(OWNER, "dragonscale")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].file.id, out.file_id)
        self.assertTrue(hits[0].in_name)
        self.assertIsNone(hits[0].snippet)  # body did not match

    def test_snippet_is_first_matching_line_trimmed(self):
        long_line = "  " + ("word " * 40) + "needle" + " tail" * 40 + "  "
        body = ("needle in an early line\n" + long_line + "\n").encode()
        self.upload(body=body)
        hits = self.store.search(OWNER, "needle")
        self.assertEqual(hits[0].snippet, "needle in an early line")
        # A query that only matches the long line gets a ~140-char snippet.
        hits = self.store.search(OWNER, "tail")
        self.assertLessEqual(len(hits[0].snippet), 140)
        self.assertEqual(hits[0].snippet, long_line.strip()[:140])

    def test_other_accounts_private_file_invisible(self):
        self.upload(account=OTHER, name="hers.md",
                    body=b"her private dragonscale\n")
        self.assertEqual(self.store.search(OWNER, "dragonscale"), [])
        self.assertEqual(self.store.search(OWNER, "hers"), [])
        # Once granted, it becomes searchable by the holder.
        fid = self.store.visible_files(OTHER)[0].id
        self.store.add_grant(fid, OWNER.id, Role.READER)
        hits = self.store.search(OWNER, "dragonscale")
        self.assertEqual([h.file.id for h in hits], [fid])

    def test_trashed_files_never_searched(self):
        out = self.upload(body=b"a buried needleword\n")
        self.store.trash(OWNER, out.file_id)
        self.assertEqual(self.store.search(OWNER, "needleword"), [])
        self.store.restore(OWNER, out.file_id)
        self.assertEqual(len(self.store.search(OWNER, "needleword")), 1)

    def test_media_files_match_names_not_bodies(self):
        self.upload(name="song.mp3", body=b"needleword in raw bytes")
        hits = self.store.search(OWNER, "needleword")
        self.assertEqual(hits, [])
        hits = self.store.search(OWNER, "song")
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0].in_name)

    def test_empty_query_finds_nothing(self):
        self.upload(body=b"anything\n")
        self.assertEqual(self.store.search(OWNER, ""), [])
        self.assertEqual(self.store.search(OWNER, "   "), [])


class TestPlaces(SearchCase):
    def _index(self, account):
        files = self.store.visible_files(account)
        grants = {f.id: self.store.grants_for(f.id) for f in files}
        return files, grants

    def test_place_filters(self):
        mine = self.upload(name="mine.md", body=b"mine")
        media = self.upload(name="pic.png", body=b"\x89PNG\r\n\x1a\n" + b"\x00" * 30)
        shared = self.upload(account=OTHER, name="shared.md", body=b"shared")
        self.store.add_grant(shared.file_id, OWNER.id, Role.RUNE_KEEPER)
        self.store.set_starred(OWNER, shared.file_id, True)

        files, grants = self._index(OWNER)
        starred = self.store.starred_ids(OWNER)

        def ids(place):
            return {f.id for f in place_files(files, OWNER, place, grants, starred)}

        self.assertEqual(ids(Place.HALL),
                         {mine.file_id, media.file_id, shared.file_id})
        self.assertEqual(ids(Place.MINE), {mine.file_id, media.file_id})
        self.assertEqual(ids(Place.SHARED), {shared.file_id})
        self.assertEqual(ids(Place.STARRED), {shared.file_id})
        self.assertEqual(ids(Place.MEDIA), {media.file_id})
        self.assertEqual(ids(Place.TRASH), set())  # trash handled apart

    def test_places_for_other_account(self):
        shared = self.upload(name="mine.md", body=b"x")
        self.store.add_grant(shared.file_id, OTHER.id, Role.READER)
        files, grants = self._index(OTHER)
        starred = self.store.starred_ids(OTHER)
        self.assertEqual(
            {f.id for f in place_files(files, OTHER, Place.SHARED, grants, starred)},
            {shared.file_id})
        self.assertEqual(
            place_files(files, OTHER, Place.MINE, grants, starred), [])


if __name__ == "__main__":
    unittest.main()
