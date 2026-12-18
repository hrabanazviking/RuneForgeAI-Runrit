"""Tests for runrit.agentweb.ledger.DeedLedger (DESIGN 9.3, 10.5).

All seat names and ids here are invented test data.
"""
import json
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path

from runrit.agentweb import vocab
from runrit.agentweb.ledger import DeedLedger

FIXED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def fixed_clock():
    return FIXED


class TestRecordRecent(unittest.TestCase):
    def test_round_trip_all_fields(self):
        ledger = DeedLedger(clock=fixed_clock)
        deed = ledger.record("seat-001", "Test Agent A", vocab.DEED_CARVE,
                             file_id="file-001", stone_id="st-file-001-0001",
                             detail="carved a page")
        self.assertEqual(deed["ts"], "2026-01-02T03:04:05Z")
        self.assertEqual(deed["seat_id"], "seat-001")
        self.assertEqual(deed["seat_name"], "Test Agent A")
        self.assertEqual(deed["kind"], vocab.DEED_CARVE)
        self.assertEqual(deed["file_id"], "file-001")
        self.assertEqual(deed["stone_id"], "st-file-001-0001")
        self.assertEqual(deed["detail"], "carved a page")
        got = ledger.recent("seat-001")
        self.assertEqual(got, [deed])

    def test_defaults_are_none_and_empty(self):
        ledger = DeedLedger(clock=fixed_clock)
        deed = ledger.record("seat-001", "Test Agent A", vocab.DEED_SESSION)
        self.assertIsNone(deed["file_id"])
        self.assertIsNone(deed["stone_id"])
        self.assertEqual(deed["detail"], "")

    def test_newest_first(self):
        ledger = DeedLedger(clock=fixed_clock)
        for i in range(3):
            ledger.record("seat-001", "Test Agent A", vocab.DEED_READ, detail=f"deed-{i}")
        got = ledger.recent("seat-001")
        self.assertEqual([d["detail"] for d in got], ["deed-2", "deed-1", "deed-0"])

    def test_per_seat_isolation(self):
        ledger = DeedLedger(clock=fixed_clock)
        ledger.record("seat-001", "Test Agent A", vocab.DEED_READ, detail="a")
        ledger.record("seat-002", "Test Agent B", vocab.DEED_READ, detail="b")
        self.assertEqual([d["detail"] for d in ledger.recent("seat-001")], ["a"])
        self.assertEqual([d["detail"] for d in ledger.recent("seat-002")], ["b"])
        self.assertEqual(ledger.recent("seat-999"), [])

    def test_limit_honoured(self):
        ledger = DeedLedger(clock=fixed_clock)
        for i in range(5):
            ledger.record("seat-001", "Test Agent A", vocab.DEED_LIST, detail=str(i))
        self.assertEqual(len(ledger.recent("seat-001", limit=2)), 2)
        self.assertEqual(len(ledger.all_recent(limit=3)), 3)

    def test_all_recent_spans_seats_newest_first(self):
        ledger = DeedLedger(clock=fixed_clock)
        ledger.record("seat-001", "Test Agent A", vocab.DEED_READ, detail="first")
        ledger.record("seat-002", "Test Agent B", vocab.DEED_READ, detail="second")
        got = ledger.all_recent()
        self.assertEqual([d["detail"] for d in got], ["second", "first"])

    def test_unknown_kind_refused(self):
        ledger = DeedLedger(clock=fixed_clock)
        with self.assertRaises(ValueError):
            ledger.record("seat-001", "Test Agent A", "invented-deed")
        self.assertEqual(ledger.all_recent(), [])

    def test_every_vocab_kind_accepted(self):
        ledger = DeedLedger(clock=fixed_clock)
        for kind in vocab.DEED_KINDS:
            ledger.record("seat-001", "Test Agent A", kind)
        self.assertEqual(len(ledger.recent("seat-001", limit=100)), len(vocab.DEED_KINDS))

    def test_default_clock_is_iso8601_utc(self):
        ledger = DeedLedger()
        deed = ledger.record("seat-001", "Test Agent A", vocab.DEED_SESSION)
        parsed = datetime.fromisoformat(deed["ts"].replace("Z", "+00:00"))
        self.assertEqual(parsed.tzinfo, timezone.utc)


class TestJsonlPersistence(unittest.TestCase):
    def test_persistence_across_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            first = DeedLedger(path=path, clock=fixed_clock)
            first.record("seat-001", "Test Agent A", vocab.DEED_CARVE,
                         file_id="file-001", detail="one")
            first.record("seat-001", "Test Agent A", vocab.DEED_READ, detail="two")
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            for line in lines:
                json.loads(line)  # each line is valid JSON
            second = DeedLedger(path=path, clock=fixed_clock)
            got = second.recent("seat-001")
            self.assertEqual([d["detail"] for d in got], ["two", "one"])
            self.assertEqual(got[1]["file_id"], "file-001")


class TestConcurrency(unittest.TestCase):
    def test_concurrent_appends_lose_no_deeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            ledger = DeedLedger(path=path)
            n_threads, per_thread = 8, 25

            def worker(n):
                for i in range(per_thread):
                    ledger.record(f"seat-{n:03d}", f"Test Agent {n}",
                                  vocab.DEED_READ, detail=f"{n}-{i}")

            threads = [threading.Thread(target=worker, args=(n,)) for n in range(n_threads)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            total = n_threads * per_thread
            self.assertEqual(len(ledger.all_recent(limit=total + 10)), total)
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), total)
            for line in lines:
                json.loads(line)


if __name__ == "__main__":
    unittest.main()
