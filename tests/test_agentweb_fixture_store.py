import hashlib
import unittest

from runrit.agentweb import vocab
from runrit.agentweb.fixture_store import FixtureStore
from runrit.agentweb.store import Grant


def fixed_clock():
    return "2026-12-18T00:00:00+00:00"


class FixtureStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = FixtureStore(clock=fixed_clock)
        self.entry = self.store.create_file(
            "alice", vocab.KIND_HUMAN, "notes.md", "", "md",
            b"hello world", "alice", vocab.KIND_HUMAN)

    def test_create_read_round_trip(self):
        self.assertEqual(self.entry.file_id, "f-1")
        self.assertEqual(self.entry.stone_count, 1)
        self.assertEqual(self.entry.size, len(b"hello world"))
        stone, content = self.store.read_current("f-1")
        self.assertEqual(content, b"hello world")
        self.assertEqual(stone.stone_id, "st-f-1-0001")
        self.assertEqual(stone.content_hash,
                         hashlib.sha256(b"hello world").hexdigest())
        self.assertEqual(stone.words_added, 2)
        self.assertEqual(stone.words_removed, 0)
        self.assertEqual(self.store.get_file("f-1"), self.entry)
        self.assertEqual([f.file_id for f in self.store.list_files()], ["f-1"])
        self.assertIsNone(self.store.get_file("nope"))
        self.assertIsNone(self.store.read_current("nope"))

    def test_carve_cuts_stone2_and_moves_current(self):
        stone = self.store.carve("f-1", "alice", vocab.KIND_HUMAN,
                                 b"hello brave new world")
        self.assertEqual(stone.stone_id, "st-f-1-0002")
        entry = self.store.get_file("f-1")
        self.assertEqual(entry.current_stone, "st-f-1-0002")
        self.assertEqual(entry.stone_count, 2)
        self.assertEqual(entry.size, len(b"hello brave new world"))
        _, content = self.store.read_current("f-1")
        self.assertEqual(content, b"hello brave new world")

    def test_list_stones_newest_first(self):
        self.store.carve("f-1", "alice", vocab.KIND_HUMAN, b"v2")
        self.store.carve("f-1", "alice", vocab.KIND_HUMAN, b"v3")
        ids = [s.stone_id for s in self.store.list_stones("f-1")]
        self.assertEqual(ids, ["st-f-1-0003", "st-f-1-0002", "st-f-1-0001"])

    def test_stone_immutability(self):
        self.store.carve("f-1", "alice", vocab.KIND_HUMAN, b"changed entirely")
        self.store.carve("f-1", "alice", vocab.KIND_HUMAN, b"changed again")
        stone, content = self.store.get_stone("f-1", "st-f-1-0001")
        self.assertEqual(content, b"hello world")
        self.assertEqual(stone.content_hash,
                         hashlib.sha256(b"hello world").hexdigest())
        self.assertIsNone(self.store.get_stone("f-1", "st-f-1-9999"))

    def test_restore_is_additive(self):
        self.store.carve("f-1", "alice", vocab.KIND_HUMAN, b"second version")
        before = self.store.get_file("f-1").stone_count
        final = self.store.restore("f-1", "st-f-1-0001", "alice",
                                   vocab.KIND_HUMAN)
        entry = self.store.get_file("f-1")
        self.assertEqual(entry.stone_count, before + 2)
        self.assertEqual(final.note, "restore of st-f-1-0001")
        _, content = self.store.read_current("f-1")
        self.assertEqual(content, b"hello world")
        stones = self.store.list_stones("f-1")
        pre = stones[1]
        self.assertEqual(pre.note, "before the restore")
        _, pre_content = self.store.get_stone("f-1", pre.stone_id)
        self.assertEqual(pre_content, b"second version")
        # Restoring the pre-restore stone returns the pre-restore text.
        self.store.restore("f-1", pre.stone_id, "alice", vocab.KIND_HUMAN)
        _, content2 = self.store.read_current("f-1")
        self.assertEqual(content2, b"second version")

    def test_grants_and_roles(self):
        s = self.store
        self.assertEqual(s.role_of("f-1", "alice"), "owner")
        self.assertIsNone(s.role_of("f-1", "bob"))
        s.add_grant(Grant("f-1", "bob", vocab.KIND_HUMAN,
                          vocab.ROLE_READER, "alice", fixed_clock()))
        s.add_grant(Grant("f-1", "saga-agent", vocab.KIND_AGENT,
                          vocab.ROLE_RUNE_KEEPER, "alice", fixed_clock()))
        self.assertEqual(s.role_of("f-1", "bob"), vocab.ROLE_READER)
        self.assertEqual(s.role_of("f-1", "saga-agent"),
                         vocab.ROLE_RUNE_KEEPER)
        self.assertEqual(len(s.grants_for("f-1")), 2)
        self.assertEqual([g.file_id for g in s.grants_held_by("bob")], ["f-1"])
        self.assertTrue(s.remove_grant("f-1", "bob"))
        self.assertFalse(s.remove_grant("f-1", "bob"))
        self.assertIsNone(s.role_of("f-1", "bob"))
        self.assertIsNone(s.role_of("missing", "alice"))

    def test_word_deltas(self):
        stone = self.store.carve("f-1", "alice", vocab.KIND_HUMAN,
                                 b"hello brave new world")
        self.assertEqual(stone.words_added, 2)
        self.assertEqual(stone.words_removed, 0)
        stone2 = self.store.carve("f-1", "alice", vocab.KIND_HUMAN, b"hello")
        self.assertEqual(stone2.words_added, 0)
        self.assertEqual(stone2.words_removed, 3)


if __name__ == "__main__":
    unittest.main()
