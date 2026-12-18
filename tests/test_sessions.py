import hashlib
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from runrit.sessions import Session, SessionInfo, SessionStore


class SessionStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "accounts.db")
        self.store = SessionStore(self.db_path)

    def _rows(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM sessions")]
        finally:
            conn.close()

    def test_create_validate_round_trip(self):
        token = self.store.create(42, user_agent="TestBrowser/1.0")
        self.assertIsInstance(token, str)
        self.assertTrue(token)
        session = self.store.validate(token)
        self.assertIsNotNone(session)
        self.assertIsInstance(session, Session)
        self.assertEqual(session.account_id, 42)
        self.assertEqual(session.user_agent, "TestBrowser/1.0")
        # Times are timezone-aware ISO-8601.
        created = datetime.fromisoformat(session.created_at)
        expires = datetime.fromisoformat(session.expires_at)
        self.assertIsNotNone(created.tzinfo)
        self.assertIsNotNone(expires.tzinfo)
        self.assertGreater(expires, created)

    def test_unknown_token_is_none(self):
        self.assertIsNone(self.store.validate("no-such-token"))
        self.assertIsNone(self.store.validate(""))
        self.assertIsNone(self.store.validate(None))

    def test_expired_token_is_none_and_row_gone(self):
        token = self.store.create(7)
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("UPDATE sessions SET expires_at = ?", (past,))
            conn.commit()
        finally:
            conn.close()
        self.assertIsNone(self.store.validate(token))
        self.assertEqual(self._rows(), [])

    def test_revoke(self):
        token = self.store.create(3)
        self.assertTrue(self.store.revoke(token))
        self.assertIsNone(self.store.validate(token))
        self.assertFalse(self.store.revoke(token))
        self.assertFalse(self.store.revoke("never-existed"))

    def test_revoke_all_count(self):
        self.store.create(5)
        self.store.create(5)
        self.store.create(5)
        other = self.store.create(6)
        self.assertEqual(self.store.revoke_all(5), 3)
        self.assertEqual(self.store.revoke_all(5), 0)
        self.assertIsNotNone(self.store.validate(other))

    def test_remember_false_shorter_than_remember_true(self):
        remembered = self.store.validate(self.store.create(1, remember=True))
        short = self.store.validate(self.store.create(1, remember=False))
        r_delta = datetime.fromisoformat(remembered.expires_at) - datetime.fromisoformat(remembered.created_at)
        s_delta = datetime.fromisoformat(short.expires_at) - datetime.fromisoformat(short.created_at)
        self.assertLess(s_delta, r_delta)
        # Remembered: ~30 days. Not remembered: ~12 hours.
        self.assertGreater(r_delta, timedelta(days=29))
        self.assertLess(r_delta, timedelta(days=31))
        self.assertGreater(s_delta, timedelta(hours=11))
        self.assertLess(s_delta, timedelta(hours=13))

    def test_db_row_does_not_contain_raw_token(self):
        token = self.store.create(9)
        rows = self._rows()
        self.assertEqual(len(rows), 1)
        stored_hash = rows[0]["token_hash"]
        self.assertNotEqual(stored_hash, token)
        self.assertNotIn(token, stored_hash)
        self.assertEqual(stored_hash, hashlib.sha256(token.encode("utf-8")).hexdigest())
        # Raw token appears in no column of the row.
        for value in rows[0].values():
            self.assertNotIn(token, str(value))

    def test_validate_updates_last_used_at(self):
        token = self.store.create(11)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("UPDATE sessions SET last_used_at = NULL")
            conn.commit()
        finally:
            conn.close()
        self.assertIsNotNone(self.store.validate(token))
        rows = self._rows()
        self.assertIsNotNone(rows[0]["last_used_at"])

    def test_list_for_account_returns_no_token_material(self):
        token_a = self.store.create(21, user_agent="First/1.0")
        token_b = self.store.create(21, user_agent="Second/2.0")
        self.store.create(22, user_agent="Other/3.0")
        infos = self.store.list_for_account(21)
        self.assertEqual(len(infos), 2)
        for info in infos:
            self.assertIsInstance(info, SessionInfo)
            self.assertFalse(hasattr(info, "token"))
            self.assertFalse(hasattr(info, "token_hash"))
            text = repr(info)
            self.assertNotIn(token_a, text)
            self.assertNotIn(token_b, text)
            self.assertNotIn(hashlib.sha256(token_a.encode()).hexdigest(), text)
            self.assertNotIn(hashlib.sha256(token_b.encode()).hexdigest(), text)
        self.assertEqual({i.user_agent for i in infos}, {"First/1.0", "Second/2.0"})
        self.assertEqual(self.store.list_for_account(999), [])

    def test_list_for_account_prunes_expired(self):
        token = self.store.create(31)
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("UPDATE sessions SET expires_at = ?", (past,))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self.store.list_for_account(31), [])
        self.assertEqual(self._rows(), [])

    def test_tokens_are_unique(self):
        tokens = {self.store.create(1) for _ in range(20)}
        self.assertEqual(len(tokens), 20)


if __name__ == "__main__":
    unittest.main()
