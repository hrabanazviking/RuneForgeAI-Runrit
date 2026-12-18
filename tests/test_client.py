import threading
import unittest
from datetime import datetime, timezone

from runrit.agentweb import vocab
from runrit.agentweb.client import AgentClient, AgentClientError
from runrit.agentweb.fixture_store import FixtureStore
from runrit.agentweb.ledger import DeedLedger
from runrit.agentweb.ops import AgentWeb
from runrit.agentweb.runes import RuneRegistry
from runrit.agentweb.seats import SeatRegistry
from runrit.agentweb.server import make_server
from runrit.agentweb.store import Grant

NOW = datetime.now(timezone.utc).isoformat()
KEEPER_ID = "keeper-1"
KEEPER_NAME = "Kari Keeper"
HUMAN_ID = "human-1"
FULL = (vocab.POWER_READ, vocab.POWER_CARVE, vocab.POWER_SHARE, vocab.POWER_RESTORE)
SEEDED = b"first words here"


class ClientTestBase(unittest.TestCase):
    def setUp(self):
        self.store = FixtureStore()
        self.seats = SeatRegistry()
        self.runes = RuneRegistry()
        self.ledger = DeedLedger()
        self.web = AgentWeb(self.store, self.seats, self.runes, self.ledger)
        self.seat = self.seats.create_seat("Client Seat", KEEPER_ID, KEEPER_NAME, powers=FULL)
        _, self.secret = self.runes.issue(self.seat.seat_id, KEEPER_ID, NOW)
        self.entry = self.store.create_file(HUMAN_ID, vocab.KIND_HUMAN, "notes.md", "", "md", SEEDED, HUMAN_ID, vocab.KIND_HUMAN)
        self.fid = self.entry.file_id
        self.stone1 = self.entry.current_stone
        self.store.add_grant(Grant(file_id=self.fid, holder_id=self.seat.seat_id, holder_kind=vocab.KIND_AGENT, role=vocab.ROLE_STEWARD, granted_by=HUMAN_ID, granted_at=NOW))
        self.server = make_server("127.0.0.1", 0, self.web, self.seats, self.runes)
        self.port = self.server.server_address[1]
        # trailing slash on purpose: client must normalise it
        self.base = f"http://127.0.0.1:{self.port}/"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = AgentClient(self.base, self.secret)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class TestManifestAndSession(ClientTestBase):
    def test_manifest_without_auth_header(self):
        # A placeholder rune must not be sent / needed for manifest
        c = AgentClient(self.base, "placeholder-rune-not-real")
        data = c.manifest()
        self.assertIn("operations", data)
        self.assertTrue(data["operations"])
        names = {op["name"] for op in data["operations"]}
        self.assertIn("carve", names)

    def test_session_sets_seat_and_budget(self):
        self.assertIsNone(self.client.seat_id)
        result = self.client.session()
        self.assertEqual(result["seat"]["seat_id"], self.seat.seat_id)
        self.assertEqual(self.client.seat_id, self.seat.seat_id)
        self.assertEqual(self.client.budget_remaining, "unlimited")

    def test_wrong_rune(self):
        bad = AgentClient(self.base, "rr_notarealrune123456")
        with self.assertRaises(AgentClientError) as ctx:
            bad.session()
        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(ctx.exception.error["code"], "rune_unknown")
        self.assertTrue(ctx.exception.error.get("remedy"))
        # rune never leaks into the exception message
        self.assertNotIn("rr_notarealrune123456", str(ctx.exception))


class TestSpine(ClientTestBase):
    def test_full_spine(self):
        c = self.client
        c.session()
        listed = c.list_files()
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["files"][0]["file_id"], self.fid)
        paged = c.list_files(page=1, page_size=1)
        self.assertEqual(paged["page_size"], 1)
        got = c.read_file(self.fid)
        self.assertEqual(got["content"], SEEDED)
        self.assertIn("content_b64", got)
        self.assertEqual(got["stone"]["stone_id"], self.stone1)
        # carve with base_stone
        carved = c.carve(self.fid, "second words now", base_stone=self.stone1)
        stone2 = carved["stone"]["stone_id"]
        self.assertNotEqual(stone2, self.stone1)
        # stale carve
        with self.assertRaises(AgentClientError) as ctx:
            c.carve(self.fid, "clobber", base_stone=self.stone1)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.error["code"], "stone_stale")
        self.assertTrue(ctx.exception.error.get("remedy"))
        self.assertIn(stone2, ctx.exception.error["message"])
        # re-base carve OK
        carved3 = c.carve(self.fid, "third words", base_stone=stone2)
        stone3 = carved3["stone"]["stone_id"]
        # stones + read_stone
        stones = c.list_stones(self.fid)
        self.assertEqual(len(stones["stones"]), 3)
        old = c.read_stone(self.fid, self.stone1)
        self.assertEqual(old["content"], SEEDED)
        # share to second seat, second client reads
        other = self.seats.create_seat("Other Seat", KEEPER_ID, KEEPER_NAME, powers=FULL)
        _, other_secret = self.runes.issue(other.seat_id, KEEPER_ID, NOW)
        shared = c.share(self.fid, other.seat_id, vocab.KIND_AGENT, vocab.ROLE_READER)
        holders = {h["holder_id"]: h["role"] for h in shared["holders"]}
        self.assertEqual(holders[other.seat_id], vocab.ROLE_READER)
        other_client = AgentClient(self.base, other_secret)
        self.assertEqual(other_client.read_file(self.fid)["content"], b"third words")
        # revoke
        revoked = c.revoke_share(self.fid, other.seat_id)
        self.assertNotIn(other.seat_id, {h["holder_id"] for h in revoked["holders"]})
        # restore returns content to first version
        c.restore_stone(self.fid, self.stone1)
        self.assertEqual(c.read_file(self.fid)["content"], SEEDED)
        # take_copy bytes exact
        self.assertEqual(c.take_copy(self.fid), SEEDED)
        # ledger lists deeds incl carve
        led = c.ledger()
        deeds = led["deeds"]
        kinds = {d["kind"] for d in deeds}
        self.assertIn(vocab.DEED_CARVE, kinds)
        self.assertIn(vocab.DEED_SHARE, kinds)


if __name__ == "__main__":
    unittest.main()
