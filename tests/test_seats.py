import json, os, tempfile, unittest
from runrit.agentweb import errors, vocab
from runrit.agentweb.seats import Seat, SeatRegistry

class FakeStore:
    """Tiny fake implementing role_of(file_id, seat_id) only."""
    def __init__(self, roles=None):
        self._roles = roles or {}  # (file_id, account_id) -> 'owner'/role
    def role_of(self, file_id, account_id):
        return self._roles.get((file_id, account_id))

KEEPER_ID="volmarr"; KEEPER_NAME="Volmarr Wyrd"

def make_reg(**kw):
    reg=SeatRegistry()
    seat=reg.create_seat("Saga", KEEPER_ID, KEEPER_NAME, **kw)
    return reg, seat

class TestCreateDefaults(unittest.TestCase):
    def test_create_defaults(self):
        reg, seat = make_reg()
        self.assertEqual(seat.reach, "granted")
        self.assertEqual(seat.reach, vocab.REACH_GRANTED)
        self.assertEqual(seat.powers, frozenset({vocab.POWER_READ, vocab.POWER_CARVE}))
        self.assertFalse(seat.closed)
        self.assertEqual(seat.keeper_id, KEEPER_ID)
        self.assertEqual(seat.keeper_name, KEEPER_NAME)
        self.assertTrue(seat.seat_id)
        self.assertTrue(seat.created_at)
        self.assertIsNone(seat.budget_per_day)
        self.assertIs(reg.get_seat(seat.seat_id), seat)
        self.assertIsNone(reg.get_seat("seat-9999"))
    def test_no_rune_minting_method(self):
        reg,_=make_reg()
        for name in dir(reg):
            self.assertNotIn("rune", name.lower())
            self.assertNotIn("issue", name.lower())
            self.assertNotIn("mint", name.lower())

class TestCheckMatrix(unittest.TestCase):
    def test_owner_ok_read_and_carve(self):
        reg, seat = make_reg()
        store=FakeStore({("f1", seat.seat_id): "owner"})
        self.assertIsNone(reg.check(seat, "read", store, "f1"))
        self.assertIsNone(reg.check(seat, "carve", store, "f1"))
    def test_granted_role_read_and_carve(self):
        reg, seat = make_reg()
        # rune-keeper carries read+carve
        store=FakeStore({("f1", seat.seat_id): vocab.ROLE_RUNE_KEEPER})
        self.assertIsNone(reg.check(seat, "read", store, "f1"))
        self.assertIsNone(reg.check(seat, "carve", store, "f1"))
        # reader carries read but not carve
        store2=FakeStore({("f1", seat.seat_id): vocab.ROLE_READER})
        self.assertIsNone(reg.check(seat, "read", store2, "f1"))
        denied=reg.check(seat, "carve", store2, "f1")
        self.assertIsNotNone(denied); self.assertIn("carve", denied)
    def test_store_reach_ok(self):
        reg, seat = make_reg(reach="store")
        store=FakeStore({})
        self.assertIsNone(reg.check(seat, "read", store, "any"))
        self.assertIsNone(reg.check(seat, "carve", store, "any"))
    def test_stranger_denied(self):
        reg, seat = make_reg()
        store=FakeStore({})
        for power in ("read", "carve"):
            denied=reg.check(seat, power, store, "f1")
            self.assertIsNotNone(denied); self.assertIsInstance(denied, str)
    def test_seat_power_ceiling(self):
        # seat without share power, even as owner, is denied share
        reg, seat = make_reg()
        store=FakeStore({("f1", seat.seat_id): "owner"})
        denied=reg.check(seat, "share", store, "f1")
        self.assertIsNotNone(denied); self.assertIn("share", denied); self.assertIn(KEEPER_NAME, denied)
    def test_closed_seat_denied(self):
        reg, seat = make_reg()
        store=FakeStore({("f1", seat.seat_id): "owner"})
        reg.close_seat(seat.seat_id, KEEPER_ID)
        self.assertTrue(seat.closed)
        denied=reg.check(seat, "read", store, "f1")
        self.assertIsNotNone(denied); self.assertIn("closed", denied.lower())

class TestWiden(unittest.TestCase):
    def test_widen_by_seat_itself_refused(self):
        reg, seat = make_reg()
        with self.assertRaises(errors.AgentError) as cm:
            reg.widen(seat.seat_id, actor_id=seat.seat_id, actor_kind="agent", reach="store")
        self.assertEqual(cm.exception.code, "scope_denied")
        self.assertIn(KEEPER_NAME, cm.exception.message + (cm.exception.remedy or ""))
        self.assertEqual(seat.reach, "granted")
    def test_widen_by_non_keeper_human_refused(self):
        reg, seat = make_reg()
        with self.assertRaises(errors.AgentError) as cm:
            reg.widen(seat.seat_id, actor_id="someone-else", actor_kind="human", reach="store")
        self.assertEqual(cm.exception.code, "scope_denied")
    def test_widen_by_keeper_succeeds(self):
        reg, seat = make_reg()
        out=reg.widen(seat.seat_id, actor_id=KEEPER_ID, actor_kind="human", reach="store")
        self.assertIs(out, seat); self.assertEqual(seat.reach, "store")
        out=reg.widen(seat.seat_id, actor_id=KEEPER_ID, actor_kind="human", add_powers={"share"})
        self.assertIn("share", seat.powers)
    def test_widen_by_warden_succeeds(self):
        reg, seat = make_reg()
        out=reg.widen(seat.seat_id, actor_id="warden-1", actor_kind="human", is_warden=True, powers={"read","carve","share","restore"})
        self.assertIn("restore", out.powers)

class TestBudget(unittest.TestCase):
    def test_budget_counting(self):
        reg, seat = make_reg(budget_per_day=3)
        self.assertEqual(reg.note_budget_use(seat.seat_id, "2026-12-18"), 2)
        self.assertEqual(reg.note_budget_use(seat.seat_id, "2026-12-18"), 1)
        self.assertEqual(reg.note_budget_use(seat.seat_id, "2026-12-18"), 0)
        self.assertEqual(reg.note_budget_use(seat.seat_id, "2026-12-18"), 0)
        # new day resets
        self.assertEqual(reg.note_budget_use(seat.seat_id, "2026-12-19"), 2)
        self.assertEqual(reg.budget_remaining(seat.seat_id, "2026-12-19"), 2)
    def test_budget_unlimited(self):
        reg, seat = make_reg()
        self.assertIsNone(reg.note_budget_use(seat.seat_id, "2026-12-18"))
        self.assertIsNone(reg.note_budget_use(seat.seat_id, "2026-12-18"))
        self.assertIsNone(reg.budget_remaining(seat.seat_id, "2026-12-18"))

class TestPersistence(unittest.TestCase):
    def test_json_persistence_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            path=os.path.join(td, "seats.json")
            reg=SeatRegistry(path=path)
            seat=reg.create_seat("Saga", KEEPER_ID, KEEPER_NAME, budget_per_day=5)
            reg.note_budget_use(seat.seat_id, "2026-12-18")
            reg2=SeatRegistry(path=path)
            loaded=reg2.get_seat(seat.seat_id)
            self.assertIsNotNone(loaded); self.assertEqual(loaded.name, "Saga")
            self.assertEqual(loaded.budget_per_day, 5)
            self.assertEqual(reg2.budget_remaining(seat.seat_id, "2026-12-18"), 4)

if __name__=="__main__":
    unittest.main()
