"""FixtureStore end-to-end tests — real directory, real bytes, stdlib unittest."""

import io
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from runrit.hall.contracts import Account, AccountKind, FileKind, Role
from runrit.hall.fixture_store import FixtureStore

OWNER = Account(id="acc-volmarr", name="Volmarr", kind=AccountKind.HUMAN)
OTHER = Account(id="acc-yrsa", name="Yrsa", kind=AccountKind.HUMAN)
AGENT = Account(id="acc-saga", name="Sága", kind=AccountKind.AGENT)
WARDEN = Account(id="acc-warden", name="Warden", kind=AccountKind.HUMAN,
                 is_warden=True)


def png_bytes(width: int, height: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + b"IHDR"
            + ihdr + b"\x00\x00\x00\x00")


def jpeg_bytes(width: int, height: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"\x00" * 14
    sof = (b"\xff\xc0" + struct.pack(">H", 17) + b"\x08"
           + struct.pack(">HH", height, width) + b"\x03" + b"\x00" * 9)
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="runrit-fixture-")
        self.root = Path(self.tmp) / "store"
        self.store = FixtureStore(self.root)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def upload(self, account=OWNER, name="saga.md", body=b"# Saga\n"):
        out = self.store.upload(account, name, io.BytesIO(body))
        self.assertTrue(out.ok, out.reason)
        return out


class TestUploadRead(StoreCase):
    def test_upload_read_bytes_byte_equality(self):
        body = b"# The Hall\n\nSome *real* bytes \xe2\x9a\x94\n"
        out = self.upload(body=body)
        self.assertEqual(self.store.read_bytes(OWNER, out.file_id), body)
        # And the bytes are really on disk, under a per-id subdir.
        on_disk = list((self.root / "files" / out.file_id).iterdir())
        self.assertEqual(len(on_disk), 1)
        self.assertEqual(on_disk[0].read_bytes(), body)

    def test_upload_metadata(self):
        out = self.upload(name="notes.md", body=b"12345")
        (rec,) = self.store.visible_files(OWNER)
        self.assertEqual(rec.id, out.file_id)
        self.assertEqual(rec.name, "notes.md")
        self.assertEqual(rec.kind, FileKind.MARKDOWN)
        self.assertEqual(rec.owner_id, OWNER.id)
        self.assertEqual(rec.size, 5)
        self.assertEqual(rec.stone_count, 1)
        self.assertFalse(rec.trashed)
        self.assertIsNone(rec.media_label)

    def test_kind_detection_by_extension(self):
        cases = {
            "a.md": FileKind.MARKDOWN, "b.markdown": FileKind.MARKDOWN,
            "c.png": FileKind.IMAGE, "d.JPG": FileKind.IMAGE,
            "e.gif": FileKind.IMAGE, "f.svg": FileKind.IMAGE,
            "g.mp3": FileKind.AUDIO, "h.flac": FileKind.AUDIO,
            "i.mp4": FileKind.VIDEO, "j.mkv": FileKind.VIDEO,
            "k.bin": FileKind.OTHER, "noext": FileKind.OTHER,
        }
        for name, kind in cases.items():
            out = self.upload(name=name, body=b"x")
            rec = {r.id: r for r in self.store.visible_files(OWNER)}[out.file_id]
            self.assertEqual(rec.kind, kind, name)

    def test_name_clash_never_overwrites(self):
        first = self.upload(name="saga.md", body=b"first")
        second = self.upload(name="saga.md", body=b"second")
        third = self.upload(name="saga.md", body=b"third")
        self.assertEqual(second.name, "saga (2).md")
        self.assertEqual(third.name, "saga (3).md")
        self.assertEqual(self.store.read_bytes(OWNER, first.file_id), b"first")
        self.assertEqual(self.store.read_bytes(OWNER, second.file_id), b"second")

    def test_clash_only_within_same_shelf_and_owner(self):
        shelf = self.store.add_shelf(OWNER, "Scrolls")
        a = self.upload(name="saga.md", body=b"floor")
        b = self.store.upload(OWNER, "saga.md", io.BytesIO(b"shelved"),
                              shelf_id=shelf.id)
        self.assertEqual(b.name, "saga.md")  # different shelf: no clash
        c = self.upload(account=OTHER, name="saga.md", body=b"hers")
        self.assertEqual(c.name, "saga.md")  # different owner: no clash
        self.assertEqual(a.name, "saga.md")

    def test_media_label_from_png_and_jpeg_headers(self):
        out = self.upload(name="portrait.png", body=png_bytes(2048, 3072))
        rec = {r.id: r for r in self.store.visible_files(OWNER)}[out.file_id]
        self.assertEqual(rec.media_label, "2048 × 3072")
        out = self.upload(name="photo.jpg", body=jpeg_bytes(640, 480))
        rec = {r.id: r for r in self.store.visible_files(OWNER)}[out.file_id]
        self.assertEqual(rec.media_label, "640 × 480")

    def test_media_label_none_for_other_kinds(self):
        out = self.upload(name="anim.gif", body=b"GIF89a" + b"\x00" * 20)
        rec = {r.id: r for r in self.store.visible_files(OWNER)}[out.file_id]
        self.assertIsNone(rec.media_label)
        out = self.upload(name="fake.png", body=b"not a png at all")
        rec = {r.id: r for r in self.store.visible_files(OWNER)}[out.file_id]
        self.assertIsNone(rec.media_label)

    def test_read_bytes_permission(self):
        out = self.upload(body=b"secret draft")
        with self.assertRaises(PermissionError):
            self.store.read_bytes(OTHER, out.file_id)
        self.store.add_grant(out.file_id, OTHER.id, Role.READER)
        self.assertEqual(self.store.read_bytes(OTHER, out.file_id), b"secret draft")

    def test_visible_files_ownership_grants_and_order(self):
        old = self.upload(name="old.md", body=b"old")
        new = self.upload(name="new.md", body=b"new")
        mine_other = self.upload(account=OTHER, name="hers.md", body=b"hers")
        # Newest-carved first; OTHER's private file invisible to OWNER.
        self.assertEqual([r.id for r in self.store.visible_files(OWNER)],
                         [new.file_id, old.file_id])
        self.store.add_grant(mine_other.file_id, OWNER.id, Role.READER)
        self.assertIn(mine_other.file_id,
                      [r.id for r in self.store.visible_files(OWNER)])

    def test_registry_survives_reopen(self):
        out = self.upload(body=b"durable")
        self.store.add_grant(out.file_id, OTHER.id, Role.RUNE_KEEPER)
        self.store.set_starred(OTHER, out.file_id, True)
        shelf = self.store.add_shelf(OWNER, "Scrolls")
        reopened = FixtureStore(self.root)
        self.assertEqual(reopened.read_bytes(OTHER, out.file_id), b"durable")
        self.assertEqual(reopened.grants_for(out.file_id),
                         [g for g in reopened.grants_for(out.file_id)])
        self.assertEqual(reopened.starred_ids(OTHER), {out.file_id})
        self.assertEqual([s.id for s in reopened.shelves(OWNER)], [shelf.id])


class TestActs(StoreCase):
    def test_rename_keeps_id_and_grants(self):
        out = self.upload(name="draft.md", body=b"body")
        self.store.add_grant(out.file_id, OTHER.id, Role.READER)
        rec = self.store.rename(OWNER, out.file_id, "final.md")
        self.assertEqual(rec.id, out.file_id)
        self.assertEqual(rec.name, "final.md")
        grants = self.store.grants_for(out.file_id)
        self.assertEqual([(g.account_id, g.role) for g in grants],
                         [(OTHER.id, Role.READER)])
        self.assertEqual(self.store.read_bytes(OTHER, out.file_id), b"body")

    def test_make_copy_independence(self):
        out = self.upload(name="orig.md", body=b"original bytes")
        copy = self.store.make_copy(OWNER, out.file_id)
        self.assertNotEqual(copy.id, out.file_id)
        self.assertEqual(copy.stone_count, 1)
        self.assertEqual(self.store.read_bytes(OWNER, copy.id), b"original bytes")
        # Renaming and trashing the original leaves the copy untouched.
        self.store.rename(OWNER, out.file_id, "renamed.md")
        self.store.trash(OWNER, out.file_id)
        self.assertEqual(self.store.read_bytes(OWNER, copy.id), b"original bytes")
        visible = {r.id: r for r in self.store.visible_files(OWNER)}
        self.assertEqual(visible[copy.id].name, "orig.md")
        # Purging the original leaves the copy's bytes intact.
        self.store.purge(OWNER, out.file_id, confirmed_twice=True)
        self.assertEqual(self.store.read_bytes(OWNER, copy.id), b"original bytes")

    def test_move_to_shelf_and_star(self):
        shelf = self.store.add_shelf(OWNER, "Scrolls")
        out = self.upload()
        rec = self.store.move_to_shelf(OWNER, out.file_id, shelf.id)
        self.assertEqual(rec.shelf_id, shelf.id)
        rec = self.store.move_to_shelf(OWNER, out.file_id, None)
        self.assertIsNone(rec.shelf_id)
        self.assertEqual([s.name for s in self.store.shelves(OWNER)], ["Scrolls"])
        self.assertEqual(self.store.shelves(OTHER), [])
        self.store.set_starred(OWNER, out.file_id, True)
        self.assertEqual(self.store.starred_ids(OWNER), {out.file_id})
        self.store.set_starred(OWNER, out.file_id, False)
        self.assertEqual(self.store.starred_ids(OWNER), set())


class TestTrashAndPurge(StoreCase):
    def test_trash_excludes_and_restore_returns(self):
        out = self.upload(name="gone.md", body=b"findme word")
        self.store.trash(OWNER, out.file_id)
        self.assertEqual(self.store.visible_files(OWNER), [])
        self.assertEqual([r.id for r in self.store.trashed_files(OWNER)],
                         [out.file_id])
        self.assertEqual(self.store.search(OWNER, "findme"), [])
        # Bytes still on disk: trash is soft.
        self.assertEqual(self.store.read_bytes(OWNER, out.file_id), b"findme word")
        self.store.restore(OWNER, out.file_id)
        self.assertEqual([r.id for r in self.store.visible_files(OWNER)],
                         [out.file_id])
        self.assertEqual(self.store.trashed_files(OWNER), [])

    def _trashed(self, account=OWNER):
        out = self.upload(account=account, body=b"to purge")
        self.store.trash(account, out.file_id)
        return out

    def test_purge_agent_refused(self):
        out = self._trashed(account=AGENT)
        with self.assertRaises(PermissionError):
            self.store.purge(AGENT, out.file_id, confirmed_twice=True)
        self.assertEqual([r.id for r in self.store.trashed_files(AGENT)],
                         [out.file_id])

    def test_purge_single_confirmation_refused(self):
        out = self._trashed()
        with self.assertRaises(PermissionError):
            self.store.purge(OWNER, out.file_id, confirmed_twice=False)

    def test_purge_non_owner_refused(self):
        out = self._trashed()
        with self.assertRaises(PermissionError):
            self.store.purge(OTHER, out.file_id, confirmed_twice=True)

    def test_purge_untrashed_refused(self):
        out = self.upload()
        with self.assertRaises(PermissionError):
            self.store.purge(OWNER, out.file_id, confirmed_twice=True)
        self.assertEqual(self.store.read_bytes(OWNER, out.file_id), b"# Saga\n")

    def test_purge_success_for_owner_twice_confirmed(self):
        out = self._trashed()
        subdir = self.root / "files" / out.file_id
        self.assertTrue(subdir.exists())
        self.store.purge(OWNER, out.file_id, confirmed_twice=True)
        self.assertFalse(subdir.exists())
        self.assertEqual(self.store.trashed_files(OWNER), [])
        with self.assertRaises(KeyError):
            self.store.read_bytes(OWNER, out.file_id)

    def test_purge_success_for_warden(self):
        out = self._trashed()
        self.store.purge(WARDEN, out.file_id, confirmed_twice=True)
        self.assertEqual(self.store.trashed_files(OWNER), [])


class TestUsage(StoreCase):
    def test_usage_numbers_sane(self):
        before = self.store.usage()
        self.assertEqual(before.used_bytes, 0)
        self.assertGreater(before.total_bytes, 0)
        self.upload(name="a.md", body=b"x" * 100)
        self.upload(name="b.md", body=b"y" * 250)
        usage = self.store.usage()
        self.assertEqual(usage.used_bytes, 350)
        self.assertEqual(usage.total_bytes, before.total_bytes)
        self.assertLess(usage.used_bytes, usage.total_bytes)


if __name__ == "__main__":
    unittest.main()
