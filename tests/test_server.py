import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone

from runrit.agentweb import vocab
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


def call(base, method, path, rune=None, body=None, raw_body=None, headers=None):
    data = raw_body
    hdrs = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if rune is not None:
        hdrs["Authorization"] = f"Bearer {rune}"
    req = urllib.request.Request(base + path, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def jbody(raw):
    return json.loads(raw.decode("utf-8"))


class ServerTestBase(unittest.TestCase):
    def setUp(self):
        self.store = FixtureStore()
        self.seats = SeatRegistry()
        self.runes = RuneRegistry()
        self.ledger = DeedLedger()
        self.web = AgentWeb(self.store, self.seats, self.runes, self.ledger)
        self.seat = self.seats.create_seat("Door Seat", KEEPER_ID, KEEPER_NAME, powers=FULL)
        _, self.secret = self.runes.issue(self.seat.seat_id, KEEPER_ID, NOW)
        # The person's act: a human owner creates the file directly in
        # the store, and grants this seat steward passage directly.
        self.entry = self.store.create_file(HUMAN_ID, vocab.KIND_HUMAN, "notes.md", "", "md", b"first words here", HUMAN_ID, vocab.KIND_HUMAN)
        self.fid = self.entry.file_id
        self.stone1 = self.entry.current_stone
        self.store.add_grant(Grant(file_id=self.fid, holder_id=self.seat.seat_id, holder_kind=vocab.KIND_AGENT, role=vocab.ROLE_STEWARD, granted_by=HUMAN_ID, granted_at=NOW))
        self.server = make_server("localhost", 0, self.web, self.seats, self.runes)
        self.port = self.server.server_address[1]
        self.base = f"http://localhost:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class TestManifestAndAuth(ServerTestBase):
    def test_manifest_without_auth(self):
        status, headers, raw = call(self.base, "GET", "/agent/manifest")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("Content-Type"))
        data = jbody(raw)
        self.assertIn("operations", data)
        self.assertTrue(data["operations"])
        names = {op["name"] for op in data["operations"]}
        self.assertIn("carve", names)

    def test_no_header_bad_request_fixed_shape(self):
        status, _, raw = call(self.base, "POST", "/agent/session")
        self.assertEqual(status, 400)
        err = jbody(raw)["error"]
        self.assertEqual(err["code"], "bad_request")
        self.assertIn("Bearer", err["message"] + (err["remedy"] or ""))

    def test_illformed_header_bad_request(self):
        status, _, raw = call(self.base, "GET", "/agent/files", headers={"Authorization": "Token abc"})
        self.assertEqual(status, 400)
        self.assertEqual(jbody(raw)["error"]["code"], "bad_request")

    def test_wrong_rune_unknown(self):
        status, _, raw = call(self.base, "POST", "/agent/session", rune="rr_notarealrune123456")
        self.assertEqual(status, 401)
        self.assertEqual(jbody(raw)["error"]["code"], "rune_unknown")

    def test_revoked_rune(self):
        rune_id, secret2 = self.runes.issue(self.seat.seat_id, KEEPER_ID, NOW)
        self.runes.revoke(rune_id, KEEPER_NAME, NOW)
        status, _, raw = call(self.base, "POST", "/agent/session", rune=secret2)
        self.assertEqual(status, 401)
        self.assertEqual(jbody(raw)["error"]["code"], "rune_revoked")

    def test_session_headers_unlimited(self):
        status, headers, raw = call(self.base, "POST", "/agent/session", rune=self.secret)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Runrit-Seat"), self.seat.seat_id)
        self.assertEqual(headers.get("X-Runrit-Budget-Remaining"), "unlimited")
        self.assertEqual(jbody(raw)["seat"]["seat_id"], self.seat.seat_id)

    def test_no_human_web(self):
        for path in ("/login", "/", "/file/" + self.fid):
            status, _, raw = call(self.base, "GET", path)
            self.assertEqual(status, 404, path)
            err = jbody(raw)["error"]
            self.assertEqual(err["code"], "not_found")
            self.assertIn(path, err["message"])
            self.assertIn("/agent/manifest", err["remedy"])

    def test_wrong_method_on_known_path_404(self):
        status, _, raw = call(self.base, "GET", "/agent/session", rune=self.secret)
        self.assertEqual(status, 404)
        self.assertEqual(jbody(raw)["error"]["code"], "not_found")

    def test_malformed_json_bad_request(self):
        status, _, raw = call(self.base, "POST", f"/agent/files/{self.fid}/carve", rune=self.secret, raw_body=b"{not json", headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        self.assertEqual(jbody(raw)["error"]["code"], "bad_request")


class TestSpine(ServerTestBase):
    def test_full_spine_over_http(self):
        b, r, fid = self.base, self.secret, self.fid
        status, _, raw = call(b, "GET", "/agent/files", rune=r)
        self.assertEqual(status, 200)
        listed = jbody(raw)
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["files"][0]["file_id"], fid)
        status, _, raw = call(b, "GET", "/agent/files?page=1&page_size=1", rune=r)
        self.assertEqual(jbody(raw)["page_size"], 1)
        # read
        status, _, raw = call(b, "GET", f"/agent/files/{fid}", rune=r)
        self.assertEqual(status, 200)
        got = jbody(raw)
        import base64
        self.assertEqual(base64.b64decode(got["content_b64"]), b"first words here")
        self.assertEqual(got["stone"]["stone_id"], self.stone1)
        # carve with base_stone
        status, _, raw = call(b, "POST", f"/agent/files/{fid}/carve", rune=r, body={"content": "second words now", "base_stone": self.stone1})
        self.assertEqual(status, 200, raw)
        stone2 = jbody(raw)["stone"]["stone_id"]
        # stale carve -> 409 naming current stone
        status, _, raw = call(b, "POST", f"/agent/files/{fid}/carve", rune=r, body={"content": "clobber", "base_stone": self.stone1})
        self.assertEqual(status, 409)
        err = jbody(raw)["error"]
        self.assertEqual(err["code"], "stone_stale")
        self.assertIn(stone2, err["message"])
        # re-base carve 200
        status, _, raw = call(b, "POST", f"/agent/files/{fid}/carve", rune=r, body={"content": "third words", "base_stone": stone2})
        self.assertEqual(status, 200, raw)
        stone3 = jbody(raw)["stone"]["stone_id"]
        # stones list + read a stone
        status, _, raw = call(b, "GET", f"/agent/files/{fid}/stones", rune=r)
        self.assertEqual(status, 200)
        self.assertEqual(len(jbody(raw)["stones"]), 3)
        status, _, raw = call(b, "GET", f"/agent/files/{fid}?stone={self.stone1}", rune=r)
        self.assertEqual(base64.b64decode(jbody(raw)["content_b64"]), b"first words here")
        # share to a second seat
        other = self.seats.create_seat("Other Seat", KEEPER_ID, KEEPER_NAME, powers=FULL)
        _, other_secret = self.runes.issue(other.seat_id, KEEPER_ID, NOW)
        status, _, raw = call(b, "POST", f"/agent/files/{fid}/share", rune=r, body={"holder_id": other.seat_id, "holder_kind": "agent", "role": "reader"})
        self.assertEqual(status, 200, raw)
        holders = {h["holder_id"]: h["role"] for h in jbody(raw)["holders"]}
        self.assertEqual(holders[other.seat_id], "reader")
        status, _, raw = call(b, "GET", f"/agent/files/{fid}", rune=other_secret)
        self.assertEqual(status, 200)
        # revoke-share
        status, _, raw = call(b, "POST", f"/agent/files/{fid}/revoke-share", rune=r, body={"holder_id": other.seat_id})
        self.assertEqual(status, 200, raw)
        self.assertNotIn(other.seat_id, {h["holder_id"] for h in jbody(raw)["holders"]})
        # restore first stone
        status, _, raw = call(b, "POST", f"/agent/files/{fid}/restore", rune=r, body={"stone": self.stone1})
        self.assertEqual(status, 200, raw)
        status, _, raw = call(b, "GET", f"/agent/files/{fid}", rune=r)
        self.assertEqual(base64.b64decode(jbody(raw)["content_b64"]), b"first words here")
        # copy returns exact bytes
        status, headers, raw = call(b, "GET", f"/agent/files/{fid}/copy", rune=r)
        self.assertEqual(status, 200)
        self.assertEqual(raw, b"first words here")
        self.assertIn("text/markdown", headers.get("Content-Type"))
        self.assertIn("notes.md", headers.get("Content-Disposition"))
        self.assertEqual(headers.get("X-Runrit-Seat"), self.seat.seat_id)
        # ledger shows the seat's deeds
        status, _, raw = call(b, "GET", "/agent/ledger", rune=r)
        self.assertEqual(status, 200)
        deeds = jbody(raw)["deeds"]
        kinds = {d["kind"] for d in deeds}
        self.assertIn("carve", kinds)
        self.assertIn("share", kinds)
        self.assertTrue(all(d["seat_id"] == self.seat.seat_id for d in deeds))


class TestBudget(ServerTestBase):
    def test_budget_header_decrements(self):
        budgeted = self.seats.create_seat("Budgeted Seat", KEEPER_ID, KEEPER_NAME, powers=FULL, budget_per_day=10)
        _, bsecret = self.runes.issue(budgeted.seat_id, KEEPER_ID, NOW)
        status, headers, _ = call(self.base, "POST", "/agent/session", rune=bsecret)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Runrit-Budget-Remaining"), "9")
        status, headers, _ = call(self.base, "GET", "/agent/files", rune=bsecret)
        self.assertEqual(headers.get("X-Runrit-Budget-Remaining"), "8")
        # manifest is unauthenticated and does not consume budget
        status, headers, _ = call(self.base, "GET", "/agent/manifest")
        self.assertIsNone(headers.get("X-Runrit-Budget-Remaining"))


if __name__ == "__main__":
    unittest.main()

class TestAccessLog(ServerTestBase):
    def test_access_log_hook(self):
        seen = []
        srv = make_server("localhost", 0, self.web, self.seats, self.runes, access_log=lambda m, p, s, seat: seen.append((m, p, s, seat)))
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://localhost:{srv.server_address[1]}"
            call(base, "GET", "/agent/manifest")
            call(base, "POST", "/agent/session", rune=self.secret)
        finally:
            srv.shutdown(); srv.server_close(); t.join(timeout=5)
        self.assertIn(("GET", "/agent/manifest", 200, None), seen)
        self.assertIn(("POST", "/agent/session", 200, self.seat.seat_id), seen)
