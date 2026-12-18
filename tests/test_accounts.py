import pathlib
import sqlite3
import tempfile
import unittest

from runrit.accounts import (
    AccountStore,
    DuplicateName,
    FoundingError,
    hash_password,
    verify_password,
)


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = pathlib.Path(self._tmp.name) / "hall.db"
        self.store = AccountStore(self.db_path)
        self.store.init_schema()

    def auth(self, name, pw, threshold=10, minutes=15):
        return self.store.authenticate(name, pw, threshold=threshold, lockout_minutes=minutes)


class HashTests(unittest.TestCase):
    def test_hash_format_and_verify(self):
        stored = hash_password("correct horse battery")
        parts = stored.split("$")
        self.assertEqual(len(parts), 6)
        self.assertEqual(parts[0], "scrypt")
        self.assertEqual(parts[1:4], ["16384", "8", "1"])
        self.assertTrue(verify_password("correct horse battery", stored))

    def test_wrong_password_fails_verify(self):
        stored = hash_password("correct horse battery")
        self.assertFalse(verify_password("wrong password here", stored))

    def test_salts_differ(self):
        self.assertNotEqual(hash_password("same password"), hash_password("same password"))

    def test_malformed_hash_returns_false_never_raises(self):
        for bad in ("", "nonsense", "scrypt$only", "scrypt$a$b$c$d$e", None, 42):
            self.assertFalse(verify_password("whatever password", bad))


class FoundingTests(StoreTestCase):
    def test_founding_creates_warden_and_records_meta(self):
        acct = self.store.founding("volmarr", "founding-password")
        self.assertEqual(acct.hall_name, "volmarr")
        self.assertEqual(acct.kind, "person")
        self.assertTrue(acct.is_warden)
        self.assertFalse(acct.must_change)
        self.assertFalse(hasattr(acct, "pw_hash"))
        self.assertEqual(self.store.count_accounts(), 1)
        with sqlite3.connect(self.db_path) as conn:
            meta = dict(conn.execute("SELECT key, value FROM hall_meta").fetchall())
        self.assertEqual(meta.get("founder"), "volmarr")
        self.assertTrue(meta.get("founded_at"))

    def test_founding_records_hall_version_zero(self):
        self.store.founding("volmarr", "founding-password")
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT value FROM hall_meta WHERE key = 'hall_version'").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "0")

    def test_second_founding_raises(self):
        self.store.founding("volmarr", "founding-password")
        with self.assertRaises(FoundingError):
            self.store.founding("second", "another-password")
        self.assertEqual(self.store.count_accounts(), 1)

    def test_founding_validates_name_and_password(self):
        with self.assertRaises(ValueError):
            self.store.founding("x", "founding-password")
        with self.assertRaises(ValueError):
            self.store.founding("goodname", "short")
        self.assertEqual(self.store.count_accounts(), 0)


class CreatePersonTests(StoreTestCase):
    def test_create_and_lookup(self):
        self.store.founding("volmarr", "founding-password")
        acct = self.store.create_person("Saga", "saga-password-1", display_name="Sága")
        self.assertFalse(acct.is_warden)
        self.assertEqual(acct.display_name, "Sága")
        self.assertEqual(self.store.get_by_name("saga").id, acct.id)
        self.assertEqual(self.store.get_by_id(acct.id).hall_name, "Saga")
        self.assertIsNone(self.store.get_by_name("nobody"))
        self.assertEqual([a.hall_name for a in self.store.list_people()], ["Saga", "volmarr"])

    def test_display_name_defaults_to_hall_name(self):
        acct = self.store.create_person("plainname", "plain-password")
        self.assertEqual(acct.display_name, "plainname")

    def test_duplicate_name_case_insensitive(self):
        self.store.create_person("Heidhr", "heidhr-password")
        with self.assertRaises(DuplicateName):
            self.store.create_person("heidhr", "other-password-1")
        with self.assertRaises(DuplicateName):
            self.store.create_person("HEIDHR", "other-password-1")

    def test_invalid_names_and_weak_password(self):
        for bad in ("a", "x" * 33, "-leading", "has space", "has/slash"):
            with self.assertRaises(ValueError, msg=bad):
                self.store.create_person(bad, "valid-password")
        with self.assertRaises(ValueError):
            self.store.create_person("goodname", "short")


class AuthenticateTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.store.founding("volmarr", "founding-password")

    def test_authenticate_ok_case_insensitive_name(self):
        result = self.auth("VOLMARR", "founding-password")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.account.hall_name, "volmarr")
        self.assertIsNone(result.locked_until)

    def test_authenticate_unknown_name(self):
        result = self.auth("ghost", "founding-password")
        self.assertEqual(result.status, "unknown_name")
        self.assertIsNone(result.account)

    def test_authenticate_wrong_password(self):
        result = self.auth("volmarr", "not-the-password")
        self.assertEqual(result.status, "wrong_password")
        self.assertIsNone(result.locked_until)

    def test_lockout_after_threshold_and_locked_refuses_correct_password(self):
        for _ in range(2):
            self.assertEqual(self.auth("volmarr", "bad-password", threshold=3).status, "wrong_password")
        locked = self.auth("volmarr", "bad-password", threshold=3)
        self.assertEqual(locked.status, "locked")
        self.assertTrue(locked.locked_until)
        # Even the correct password is refused while locked.
        still = self.auth("volmarr", "founding-password", threshold=3)
        self.assertEqual(still.status, "locked")
        self.assertEqual(still.locked_until, locked.locked_until)

    def test_correct_password_clears_failures(self):
        self.assertEqual(self.auth("volmarr", "bad-password", threshold=3).status, "wrong_password")
        self.assertEqual(self.auth("volmarr", "founding-password", threshold=3).status, "ok")
        # Failure count restarted: two more wrongs do not lock yet.
        self.assertEqual(self.auth("volmarr", "bad-password", threshold=3).status, "wrong_password")
        self.assertEqual(self.auth("volmarr", "bad-password", threshold=3).status, "wrong_password")

    def test_closed_account_status(self):
        acct = self.store.create_person("leaver", "leaver-password")
        self.store.close_account(acct.id)
        result = self.auth("leaver", "leaver-password")
        self.assertEqual(result.status, "closed")
        self.assertTrue(result.account.closed)
        # Closed rows still count towards the founding guard.
        self.assertEqual(self.store.count_accounts(), 2)


class PasswordChangeTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.acct = self.store.founding("volmarr", "founding-password")

    def test_change_password_wrong_current_returns_false(self):
        self.assertFalse(self.store.change_password(self.acct.id, "wrong-current", "brand-new-password"))
        self.assertEqual(self.auth("volmarr", "founding-password").status, "ok")

    def test_change_password_ok(self):
        self.assertTrue(self.store.change_password(self.acct.id, "founding-password", "brand-new-password"))
        self.assertEqual(self.auth("volmarr", "brand-new-password").status, "ok")
        self.assertEqual(self.auth("volmarr", "founding-password").status, "wrong_password")

    def test_change_password_weak_new_raises(self):
        with self.assertRaises(ValueError):
            self.store.change_password(self.acct.id, "founding-password", "short")

    def test_set_password_and_must_change_flag(self):
        self.store.set_password(self.acct.id, "reset-password-1", must_change=True)
        self.assertTrue(self.store.get_by_id(self.acct.id).must_change)
        self.assertEqual(self.auth("volmarr", "reset-password-1").status, "ok")

    def test_update_display_name_and_touch_last_seen(self):
        self.store.update_display_name(self.acct.id, "Volmarr Wyrd")
        self.assertEqual(self.store.get_by_id(self.acct.id).display_name, "Volmarr Wyrd")
        before = self.store.get_by_id(self.acct.id).last_seen_at
        self.store.touch_last_seen(self.acct.id)
        after = self.store.get_by_id(self.acct.id).last_seen_at
        self.assertGreaterEqual(after, before)


if __name__ == "__main__":
    unittest.main()
