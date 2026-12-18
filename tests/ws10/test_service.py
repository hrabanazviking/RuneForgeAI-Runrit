import unittest

from runrit.admin.contracts import (
    DEFAULT_SEAT_POWERS, Kind, Person, SessionRecord,
)
from runrit.admin.fixture_store import FixtureStore
from runrit.admin.service import (
    AdminError, Closed, Duplicate, InvalidScope, NotWarden,
    WardenService, hash_secret, verify_secret,
)

WARDEN = "wanda"


def make_store():
    store = FixtureStore()
    store.put_person(Person(hall_name=WARDEN, display_name="Wanda Warden",
                            password_hash=hash_secret("warden-pw"),
                            is_warden=True))
    return store


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        self.svc = WardenService(self.store)

    def found_person(self, name="peta", password="first-pw", **kw):
        return self.svc.found_person(WARDEN, name, name.title(), password, **kw)

    def found_seat(self, name="scribe", keeper="peta", **kw):
        return self.svc.found_seat(WARDEN, name, keeper, **kw)


class TestPeople(ServiceTestCase):
    def test_founding_person_hashes_password_and_sets_must_change(self):
        person = self.found_person()
        self.assertNotEqual(person.password_hash, "first-pw")
        self.assertNotIn("first-pw", person.password_hash)
        self.assertTrue(verify_secret("first-pw", person.password_hash))
        self.assertTrue(person.must_change_password)
        self.assertFalse(person.closed)
        stored = self.store.get_person("peta")
        self.assertNotIn("first-pw", stored.password_hash)

    def test_duplicate_name_across_people_and_seats_refused(self):
        self.found_person()
        with self.assertRaises(Duplicate):
            self.found_person()  # same person name again
        with self.assertRaises(Duplicate):
            self.found_seat(name="peta")  # seat taking a person's name
        self.found_seat()
        with self.assertRaises(Duplicate):
            self.found_person(name="scribe")  # person taking a seat's name
        with self.assertRaises(Duplicate):
            self.svc.found_person(WARDEN, WARDEN, "Clone", "pw")

    def test_non_warden_actor_refused_on_mutating_call(self):
        self.found_person()
        with self.assertRaises(NotWarden):
            self.svc.found_person("peta", "mallory", "Mallory", "pw")
        with self.assertRaises(NotWarden):
            self.svc.found_person("ghost", "mallory", "Mallory", "pw")
        with self.assertRaises(NotWarden):
            self.svc.update_settings("peta", trash_span_days=7)
        with self.assertRaises(NotWarden):
            self.svc.register("peta")

    def test_reset_password(self):
        self.found_person()
        updated = self.svc.reset_person_password(WARDEN, "peta", "new-pw")
        self.assertTrue(verify_secret("new-pw", updated.password_hash))
        self.assertFalse(verify_secret("first-pw", updated.password_hash))
        self.assertTrue(updated.must_change_password)

    def test_close_person_revokes_sessions(self):
        self.found_person()
        self.store.put_session(SessionRecord(session_id="s1", subject="peta", kind=Kind.PERSON))
        self.store.put_session(SessionRecord(session_id="s2", subject="peta", kind=Kind.PERSON))
        closed = self.svc.close_person(WARDEN, "peta")
        self.assertTrue(closed.closed)
        sessions = self.store.list_sessions(subject="peta")
        self.assertTrue(sessions)
        self.assertTrue(all(s.revoked for s in sessions))

    def test_last_open_warden_guard(self):
        with self.assertRaises(AdminError):
            self.svc.close_person(WARDEN, WARDEN)
        self.assertFalse(self.store.get_person(WARDEN).closed)
        # With a second open warden, closing one warden is allowed.
        self.found_person(name="wendy", is_warden=True)
        self.svc.close_person(WARDEN, "wendy")
        self.assertTrue(self.store.get_person("wendy").closed)


class TestSeats(ServiceTestCase):
    def setUp(self):
        super().setUp()
        self.found_person()

    def test_founding_seat_default_powers(self):
        seat = self.found_seat()
        self.assertEqual(seat.powers, frozenset({"read", "carve"}))
        self.assertEqual(seat.powers, DEFAULT_SEAT_POWERS)
        self.assertEqual(seat.keeper, "peta")
        self.assertFalse(seat.closed)

    def test_invalid_power_refused(self):
        with self.assertRaises(InvalidScope):
            self.found_seat(powers={"read", "fly"})

    def test_keeper_must_be_open_person(self):
        with self.assertRaises(Exception):
            self.found_seat(name="orphan", keeper="ghost")
        self.svc.close_person(WARDEN, "peta")
        with self.assertRaises(Exception):
            self.found_seat(name="orphan", keeper="peta")

    def test_set_seat_scope_narrows_and_widens(self):
        self.found_seat()
        narrowed = self.svc.set_seat_scope(WARDEN, "scribe", powers={"read"})
        self.assertEqual(narrowed.powers, frozenset({"read"}))
        widened = self.svc.set_seat_scope(WARDEN, "scribe", powers={"read", "carve", "share"})
        self.assertEqual(widened.powers, frozenset({"read", "carve", "share"}))
        with self.assertRaises(InvalidScope):
            self.svc.set_seat_scope(WARDEN, "scribe", powers={"read", "fly"})


class TestPassRunes(ServiceTestCase):
    def setUp(self):
        super().setUp()
        self.found_person()
        self.found_seat()

    def _dump(self):
        parts = []
        for p in self.store.list_people():
            parts.append(repr(p))
        for s in self.store.list_seats():
            parts.append(repr(s))
        for seat in self.store.list_seats():
            for r in self.store.list_runes(seat.seat_name):
                parts.append(repr(r))
        for s in self.store.list_sessions():
            parts.append(repr(s))
        for d in self.store.list_deeds(limit=1000):
            parts.append(repr(d))
        parts.append(repr(self.store.get_settings()))
        return "\n".join(parts)

    def test_cut_rune_secret_nowhere_in_store_and_verifies(self):
        rune, secret = self.svc.cut_pass_rune(WARDEN, "scribe")
        self.assertTrue(secret)
        self.assertEqual(rune.prefix, secret[:7])
        self.assertNotIn(secret, self._dump())
        seat = self.svc.verify_pass_rune(secret)
        self.assertIsNotNone(seat)
        self.assertEqual(seat.seat_name, "scribe")

    def test_verify_stamps_last_used_at(self):
        rune, secret = self.svc.cut_pass_rune(WARDEN, "scribe")
        self.assertIsNone(self.store.get_rune(rune.rune_id).last_used_at)
        self.svc.verify_pass_rune(secret)
        self.assertIsNotNone(self.store.get_rune(rune.rune_id).last_used_at)

    def test_revoked_rune_fails_verification_instantly(self):
        rune, secret = self.svc.cut_pass_rune(WARDEN, "scribe")
        self.assertIsNotNone(self.svc.verify_pass_rune(secret))
        self.svc.revoke_pass_rune(WARDEN, rune.rune_id)
        self.assertIsNone(self.svc.verify_pass_rune(secret))

    def test_cut_rune_on_closed_seat_refused(self):
        self.svc.close_seat(WARDEN, "scribe")
        with self.assertRaises(Closed):
            self.svc.cut_pass_rune(WARDEN, "scribe")

    def test_close_seat_revokes_runes_and_sessions_and_records_deed(self):
        rune, secret = self.svc.cut_pass_rune(WARDEN, "scribe")
        self.store.put_session(SessionRecord(session_id="a1", subject="scribe", kind=Kind.AGENT))
        closed = self.svc.close_seat(WARDEN, "scribe")
        self.assertTrue(closed.closed)
        self.assertIsNotNone(self.store.get_rune(rune.rune_id).revoked_at)
        self.assertIsNone(self.svc.verify_pass_rune(secret))
        self.assertTrue(all(s.revoked for s in self.store.list_sessions(subject="scribe")))
        deeds = self.svc.seat_ledger(WARDEN, "scribe")
        self.assertTrue(any(d.deed == "closed-seat" for d in deeds))
        # The service holds no files/stones: closing touched only the
        # seat record, its runes and its sessions (asserted above).

    def test_seat_runes_returns_seat_runes(self):
        r1, _ = self.svc.cut_pass_rune(WARDEN, "scribe")
        r2, _ = self.svc.cut_pass_rune(WARDEN, "scribe")
        runes = self.svc.seat_runes(WARDEN, "scribe")
        self.assertEqual({r.rune_id for r in runes}, {r1.rune_id, r2.rune_id})

    def test_seat_ledger_contains_seat_deeds(self):
        self.svc.cut_pass_rune(WARDEN, "scribe")
        deeds = self.svc.seat_ledger(WARDEN, "scribe")
        self.assertTrue(deeds)
        self.assertTrue(all(d.subject == "scribe" or d.actor == "scribe" for d in deeds))
        self.assertTrue(any(d.deed == "founded-seat" for d in deeds))
        self.assertTrue(any(d.deed == "cut-pass-rune" for d in deeds))


class TestSettings(ServiceTestCase):
    def test_update_settings_accepts_wardens_only(self):
        settings = self.svc.update_settings(WARDEN, link_share_policy="wardens-only")
        self.assertEqual(settings.link_share_policy, "wardens-only")
        self.assertEqual(self.svc.get_settings(WARDEN).link_share_policy, "wardens-only")

    def test_update_settings_rejects_bogus_policy(self):
        with self.assertRaises(InvalidScope):
            self.svc.update_settings(WARDEN, link_share_policy="everyone-on-earth")

    def test_update_settings_rejects_trash_span_zero(self):
        with self.assertRaises(InvalidScope):
            self.svc.update_settings(WARDEN, trash_span_days=0)
        ok = self.svc.update_settings(WARDEN, trash_span_days=14)
        self.assertEqual(ok.trash_span_days, 14)


if __name__ == "__main__":
    unittest.main()
