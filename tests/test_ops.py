import base64
import unittest

from runrit.agentweb import errors, vocab
from runrit.agentweb.fixture_store import FixtureStore
from runrit.agentweb.ledger import DeedLedger
from runrit.agentweb.ops import AgentWeb
from runrit.agentweb.runes import RuneRegistry
from runrit.agentweb.seats import SeatRegistry

KEEPER_ID = "keeper-1"
KEEPER_NAME = "Kari Keeper"
FULL = (vocab.POWER_READ, vocab.POWER_CARVE, vocab.POWER_SHARE, vocab.POWER_RESTORE)


class OpsTestBase(unittest.TestCase):
    def setUp(self):
        self.store = FixtureStore()
        self.seats = SeatRegistry()
        self.runes = RuneRegistry()
        self.ledger = DeedLedger()
        self.web = AgentWeb(self.store, self.seats, self.runes, self.ledger)
        self.seat = self.seats.create_seat("Full Seat", KEEPER_ID, KEEPER_NAME, powers=FULL)
        self.entry = self.store.create_file(
            self.seat.seat_id, vocab.KIND_AGENT, "notes.md", "", "md",
            b"first words here", self.seat.seat_id, vocab.KIND_AGENT)
        self.fid = self.entry.file_id
        self.stone1 = self.entry.current_stone

    def kinds(self, seat=None):
        seat = seat or self.seat
        return [d["kind"] for d in self.ledger.recent(seat.seat_id, limit=200)]


class TestAcceptanceSpine(OpsTestBase):
    def test_spine(self):
        web, seat, fid = self.web, self.seat, self.fid
        # lists
        listed = web.list_files(seat)
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["files"][0]["file_id"], fid)
        self.assertEqual(listed["page"], 1)
        # reads
        got = web.read_file(seat, fid)
        self.assertEqual(base64.b64decode(got["content_b64"]), b"first words here")
        self.assertEqual(got["stone"]["stone_id"], self.stone1)
        self.assertEqual(got["content_hash"], got["stone"]["content_hash"])
        # carves with precondition
        carved = web.carve(seat, fid, b"second words now", base_stone=self.stone1)
        stone2 = carved["stone"]["stone_id"]
        self.assertNotEqual(stone2, self.stone1)
        self.assertEqual(carved["displaced_stone"], self.stone1)
        self.assertIn(vocab.DEED_CARVE, self.kinds())
        # carve again on the STALE base -> stone_stale naming current, file unchanged
        with self.assertRaises(errors.AgentError) as cm:
            web.carve(seat, fid, b"clobber attempt", base_stone=self.stone1)
        self.assertEqual(cm.exception.code, "stone_stale")
        self.assertIn(stone2, cm.exception.message)
        self.assertIn(stone2, cm.exception.remedy)
        after = web.read_file(seat, fid)
        self.assertEqual(base64.b64decode(after["content_b64"]), b"second words now")
        self.assertIn(vocab.DEED_CARVE_REFUSED, self.kinds())
        # re-reads + re-bases + carves OK
        carved3 = web.carve(seat, fid, b"third words", base_stone=stone2)
        stone3 = carved3["stone"]["stone_id"]
        self.assertEqual(carved3["displaced_stone"], stone2)
        # shares to a second seat, which can then read
        other = self.seats.create_seat("Other Seat", KEEPER_ID, KEEPER_NAME)
        with self.assertRaises(errors.AgentError) as cm:
            web.read_file(other, fid)
        self.assertEqual(cm.exception.code, "file_not_found")
        shared = web.share(seat, fid, other.seat_id, vocab.KIND_AGENT, vocab.ROLE_READER)
        roles = {h["holder_id"]: h["role"] for h in shared["holders"]}
        self.assertEqual(roles[seat.seat_id], "owner")
        self.assertEqual(roles[other.seat_id], vocab.ROLE_READER)
        got_other = web.read_file(other, fid)
        self.assertEqual(base64.b64decode(got_other["content_b64"]), b"third words")
        # restores the first stone: content returns, stone row grew additively
        before_count = self.store.get_file(fid).stone_count
        restored = web.restore_stone(seat, fid, self.stone1)
        self.assertEqual(self.store.get_file(fid).stone_count, before_count + 2)
        self.assertEqual(restored["stone"]["note"], f"restore of {self.stone1}")
        final = web.read_file(seat, fid)
        self.assertEqual(base64.b64decode(final["content_b64"]), b"first words here")
        stones = web.list_stones(seat, fid)
        self.assertEqual(len(stones["stones"]), before_count + 2)


class TestRefusals(OpsTestBase):
    def test_read_only_seat_carve_scope_denied_naming_keeper(self):
        ro = self.seats.create_seat("Reader Seat", KEEPER_ID, KEEPER_NAME, powers=(vocab.POWER_READ,))
        entry = self.store.create_file(ro.seat_id, vocab.KIND_AGENT, "ro.md", "", "md", b"ro text", ro.seat_id, vocab.KIND_AGENT)
        with self.assertRaises(errors.AgentError) as cm:
            self.web.carve(ro, entry.file_id, b"nope", base_stone=entry.current_stone)
        self.assertEqual(cm.exception.code, "scope_denied")
        self.assertIn(KEEPER_NAME, cm.exception.remedy)
        self.assertIn(vocab.DEED_CARVE_REFUSED, self.kinds(ro))

    def test_stranger_read_file_not_found(self):
        stranger = self.seats.create_seat("Stranger", KEEPER_ID, KEEPER_NAME)
        self.assertEqual(stranger.reach, vocab.REACH_GRANTED)
        with self.assertRaises(errors.AgentError) as cm:
            self.web.read_file(stranger, self.fid)
        self.assertEqual(cm.exception.code, "file_not_found")
        listed = self.web.list_files(stranger)
        self.assertEqual(listed["total"], 0)

    def test_missing_file_not_found(self):
        with self.assertRaises(errors.AgentError) as cm:
            self.web.read_file(self.seat, "f-9999")
        self.assertEqual(cm.exception.code, "file_not_found")

    def test_missing_stone_not_found(self):
        with self.assertRaises(errors.AgentError) as cm:
            self.web.read_stone(self.seat, self.fid, "st-nope")
        self.assertEqual(cm.exception.code, "stone_not_found")
        with self.assertRaises(errors.AgentError) as cm:
            self.web.restore_stone(self.seat, self.fid, "st-nope")
        self.assertEqual(cm.exception.code, "stone_not_found")

    def test_carve_no_base_no_unconditional_bad_request(self):
        with self.assertRaises(errors.AgentError) as cm:
            self.web.carve(self.seat, self.fid, b"unbased")
        self.assertEqual(cm.exception.code, "bad_request")
        self.assertIn("base_stone", cm.exception.message + (cm.exception.remedy or ""))
        self.assertIn(vocab.DEED_CARVE_REFUSED, self.kinds())

    def test_unconditional_without_power_scope_denied(self):
        with self.assertRaises(errors.AgentError) as cm:
            self.web.carve(self.seat, self.fid, b"uncond", unconditional=True)
        self.assertEqual(cm.exception.code, "scope_denied")
        self.assertIn(KEEPER_NAME, cm.exception.remedy)

    def test_unconditional_with_power_names_displaced(self):
        seat = self.seats.create_seat("Uncond Seat", KEEPER_ID, KEEPER_NAME, powers=FULL + (vocab.POWER_CARVE_UNCONDITIONAL,))
        entry = self.store.create_file(seat.seat_id, vocab.KIND_AGENT, "u.md", "", "md", b"v1", seat.seat_id, vocab.KIND_AGENT)
        first_stone = entry.current_stone
        out = self.web.carve(seat, entry.file_id, b"v2", unconditional=True)
        self.assertEqual(out["displaced_stone"], first_stone)
        self.assertNotEqual(out["stone"]["stone_id"], first_stone)

    def test_closed_seat_refused_everywhere(self):
        self.seats.close_seat(self.seat.seat_id, KEEPER_ID)
        for call in (lambda: self.web.session(self.seat),
                     lambda: self.web.list_files(self.seat),
                     lambda: self.web.read_file(self.seat, self.fid),
                     lambda: self.web.carve(self.seat, self.fid, b"x", base_stone=self.stone1),
                     lambda: self.web.take_copy(self.seat, self.fid)):
            with self.assertRaises(errors.AgentError) as cm:
                call()
            self.assertEqual(cm.exception.code, "seat_closed")
        self.assertIn(vocab.DEED_REFUSED, self.kinds())
        self.assertIn(vocab.DEED_CARVE_REFUSED, self.kinds())

    def test_refusals_are_ledgered(self):
        with self.assertRaises(errors.AgentError):
            self.web.read_file(self.seat, "f-9999")
        deeds = self.ledger.recent(self.seat.seat_id)
        self.assertEqual(deeds[0]["kind"], vocab.DEED_REFUSED)
        self.assertEqual(deeds[0]["seat_name"], self.seat.name)
        self.assertIn("f-9999", deeds[0]["detail"])


class TestShareAndCopy(OpsTestBase):
    def test_share_bad_role_and_self_and_revoke_missing(self):
        other = self.seats.create_seat("Other", KEEPER_ID, KEEPER_NAME)
        with self.assertRaises(errors.AgentError) as cm:
            self.web.share(self.seat, self.fid, other.seat_id, vocab.KIND_AGENT, "emperor")
        self.assertEqual(cm.exception.code, "bad_request")
        with self.assertRaises(errors.AgentError) as cm:
            self.web.share(self.seat, self.fid, self.seat.seat_id, vocab.KIND_AGENT, vocab.ROLE_READER)
        self.assertEqual(cm.exception.code, "bad_request")
        with self.assertRaises(errors.AgentError) as cm:
            self.web.revoke_share(self.seat, self.fid, other.seat_id)
        self.assertEqual(cm.exception.code, "bad_request")
        self.assertIn(other.seat_id, cm.exception.message)

    def test_share_then_revoke_cuts_off_read(self):
        other = self.seats.create_seat("Other", KEEPER_ID, KEEPER_NAME)
        self.web.share(self.seat, self.fid, other.seat_id, vocab.KIND_AGENT, vocab.ROLE_READER)
        self.web.read_file(other, self.fid)
        out = self.web.revoke_share(self.seat, self.fid, other.seat_id)
        self.assertEqual([h["role"] for h in out["holders"]], ["owner"])
        with self.assertRaises(errors.AgentError) as cm:
            self.web.read_file(other, self.fid)
        self.assertEqual(cm.exception.code, "file_not_found")
        self.assertIn(vocab.DEED_SHARE, self.kinds())
        self.assertIn(vocab.DEED_REVOKE_SHARE, self.kinds())

    def test_share_requires_share_power_and_file_role(self):
        # Seat with read+carve only, even as owner, cannot share.
        plain = self.seats.create_seat("Plain", KEEPER_ID, KEEPER_NAME)
        entry = self.store.create_file(plain.seat_id, vocab.KIND_AGENT, "p.md", "", "md", b"p", plain.seat_id, vocab.KIND_AGENT)
        with self.assertRaises(errors.AgentError) as cm:
            self.web.share(plain, entry.file_id, "someone", vocab.KIND_HUMAN, vocab.ROLE_READER)
        self.assertEqual(cm.exception.code, "scope_denied")
        # A reader-granted full-power seat cannot share onward; a steward can.
        steward = self.seats.create_seat("Steward Seat", KEEPER_ID, KEEPER_NAME, powers=FULL)
        self.web.share(self.seat, self.fid, steward.seat_id, vocab.KIND_AGENT, vocab.ROLE_READER)
        with self.assertRaises(errors.AgentError) as cm:
            self.web.share(steward, self.fid, "third", vocab.KIND_HUMAN, vocab.ROLE_READER)
        self.assertEqual(cm.exception.code, "scope_denied")

    def test_take_copy_and_read_stone_and_session(self):
        entry, stone, content = self.web.take_copy(self.seat, self.fid)
        self.assertEqual(entry.file_id, self.fid)
        self.assertEqual(stone.stone_id, self.stone1)
        self.assertEqual(content, b"first words here")
        self.assertIn(vocab.DEED_COPY, self.kinds())
        got = self.web.read_stone(self.seat, self.fid, self.stone1)
        self.assertEqual(base64.b64decode(got["content_b64"]), b"first words here")
        sess = self.web.session(self.seat)
        self.assertEqual(sess["seat"]["name"], "Full Seat")
        self.assertEqual(sess["seat"]["keeper_name"], KEEPER_NAME)
        self.assertEqual(sess["seat"]["powers"], sorted(FULL))
        self.assertIn("budget_per_day", sess)
        self.assertNotIn("secret", str(sess).lower())

    def test_list_pagination(self):
        for i in range(3):
            self.store.create_file(self.seat.seat_id, vocab.KIND_AGENT, f"extra{i}.md", "", "md", b"x", self.seat.seat_id, vocab.KIND_AGENT)
        page2 = self.web.list_files(self.seat, page=2, page_size=2)
        self.assertEqual(page2["total"], 4)
        self.assertEqual(len(page2["files"]), 2)
        self.assertEqual(page2["page"], 2)
        self.assertEqual(page2["page_size"], 2)


if __name__ == "__main__":
    unittest.main()
