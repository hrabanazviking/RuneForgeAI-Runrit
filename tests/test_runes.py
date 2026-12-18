"""Tests for runrit.agentweb.runes (WS-9, DESIGN 9.3 / 10.1).

Stdlib unittest only. Run:
    python3 -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from runrit.agentweb import errors
from runrit.agentweb.runes import RuneRegistry

T0 = "2026-12-18T12:00:00+00:00"
T1 = "2026-12-18T12:05:00+00:00"
T2 = "2026-12-18T12:10:00+00:00"
PAST_EXPIRY = "2026-12-18T11:00:00+00:00"
FUTURE_EXPIRY = "2027-01-01T00:00:00+00:00"


class TestRunes(unittest.TestCase):
    def test_issue_verify_round_trip(self):
        reg = RuneRegistry()
        rune_id, secret = reg.issue("seat-1", "keeper-1", T0)
        self.assertTrue(rune_id.startswith("rune-"))
        self.assertTrue(secret.startswith("rr_"))
        # "rr_" + 32 urlsafe chars
        self.assertEqual(len(secret), 3 + 32)
        self.assertEqual(reg.verify(secret, T1), "seat-1")
        # verify stamps last_used_at
        self.assertEqual(reg.describe(rune_id)["last_used"], T1)

    def test_wrong_secret_is_rune_unknown(self):
        reg = RuneRegistry()
        reg.issue("seat-1", "keeper-1", T0)
        with self.assertRaises(errors.AgentError) as ctx:
            reg.verify("rr_" + "A" * 32, T1)
        self.assertEqual(ctx.exception.code, "rune_unknown")

    def test_revoked_names_when_and_by(self):
        reg = RuneRegistry()
        rune_id, secret = reg.issue("seat-1", "keeper-1", T0)
        reg.revoke(rune_id, "warden-1", T1)
        with self.assertRaises(errors.AgentError) as ctx:
            reg.verify(secret, T2)
        self.assertEqual(ctx.exception.code, "rune_revoked")
        self.assertIn(T1, ctx.exception.message)
        self.assertIn("warden-1", ctx.exception.message)
        desc = reg.describe(rune_id)
        self.assertEqual(desc["revoked_at"], T1)
        self.assertEqual(desc["revoked_by"], "warden-1")

    def test_expired_is_rune_expired(self):
        reg = RuneRegistry()
        rune_id, secret = reg.issue(
            "seat-1", "keeper-1", T0, expires_at=PAST_EXPIRY
        )
        with self.assertRaises(errors.AgentError) as ctx:
            reg.verify(secret, T1)
        self.assertEqual(ctx.exception.code, "rune_expired")
        self.assertIn(PAST_EXPIRY, ctx.exception.message)

    def test_not_yet_expired_verifies(self):
        reg = RuneRegistry()
        rune_id, secret = reg.issue(
            "seat-1", "keeper-1", T0, expires_at=FUTURE_EXPIRY
        )
        self.assertEqual(reg.verify(secret, T1), "seat-1")

    def test_describe_leaks_neither_secret_nor_hash(self):
        reg = RuneRegistry()
        rune_id, secret = reg.issue("seat-1", "keeper-1", T0)
        desc = reg.describe(rune_id)
        self.assertEqual(
            set(desc),
            {"rune_id", "seat_id", "prefix", "born", "last_used",
             "revoked_at", "revoked_by"},
        )
        self.assertEqual(desc["rune_id"], rune_id)
        self.assertEqual(desc["seat_id"], "seat-1")
        self.assertEqual(desc["prefix"], secret[:8])
        self.assertEqual(desc["born"], T0)
        self.assertIsNone(desc["last_used"])
        self.assertIsNone(desc["revoked_at"])
        self.assertIsNone(desc["revoked_by"])
        blob = repr(desc)
        self.assertNotIn(secret, blob)
        # The stored hash must not appear anywhere in describe() either.
        stored = reg._runes[rune_id]
        self.assertNotIn(stored["hash"], blob)
        self.assertNotIn(stored["salt"], blob)

    def test_rune_ids_are_unique_and_sequential(self):
        reg = RuneRegistry()
        a, _ = reg.issue("seat-1", "keeper-1", T0)
        b, _ = reg.issue("seat-2", "keeper-1", T0)
        self.assertNotEqual(a, b)
        self.assertEqual((a, b), ("rune-1", "rune-2"))

    def test_persistence_round_trip_and_no_secret_on_disk(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "runes-state.json"
            reg = RuneRegistry(path)
            rune_id, secret = reg.issue("seat-9", "keeper-1", T0)
            # A fresh registry on the same path still verifies.
            reg2 = RuneRegistry(path)
            self.assertEqual(reg2.verify(secret, T1), "seat-9")
            self.assertEqual(reg2.describe(rune_id)["last_used"], T1)
            # The persisted file must not contain the secret string.
            on_disk = path.read_text(encoding="utf-8")
            self.assertNotIn(secret, on_disk)
            # Sequence survives reload: the next id does not collide.
            rune_id2, _ = reg2.issue("seat-10", "keeper-1", T1)
            self.assertEqual(rune_id2, "rune-2")
            self.assertNotIn(secret, path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
