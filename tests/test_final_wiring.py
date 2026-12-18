"""Final-integration wiring tests: ONE build_server process serving
the Hall (WS-3 WSGI), the warden web (WS-10 WSGI), the file/carve
endpoints (WS-2/WS-4 contract incl. stone content + naming), and the
agent web (WS-9) on one port — all over real HTTP, real stores.

The load-bearing proof: a pass-rune CUT ON THE HUMAN WEB (warden
service, pbkdf2 hash) opens the AGENT DOOR (agentweb RuneRegistry,
scrypt) — the registry bridge in runrit/agentweb/runes.py.
"""
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from runrit.app import build_server
from runrit.config import Config


class FinalWiringTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        cfg = Config(host="localhost", port=0, data_root=self.tmp)
        self.server = build_server(cfg, host="localhost", port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.warden = self.server.accounts.founding("wanda", "first-pw-123")
        token = self.server.sessions.create(self.warden.id)
        self.cookie = {"Cookie": "runrit_session=" + token}
        rec = self.server.store.create("hall/note.md", b"# Hello\n")
        self.file_id = rec.file_id
        # Every product creation path cuts the first stone (the Hall's
        # _cut_first_stone); mirror it here, as the warden's carving.
        from runrit.store import Carver
        self.first_stone = self.server.stones.cut(
            self.file_id, b"# Hello\n",
            Carver(name="wanda", kind="human"), fold=False).stone_id

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        try:
            self.server.agent_server.shutdown()
        except Exception:
            pass

    def req(self, method, path, body=None, headers=None, raw=False):
        conn = http.client.HTTPConnection("localhost", self.port, timeout=15)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, (data if raw else data.decode("utf-8", "replace"))

    def form(self, **fields):
        return urllib.parse.urlencode(fields, doseq=True)

    # -- the Hall ----------------------------------------------------
    def test_hall_root_and_api(self):
        status, body = self.req("GET", "/", headers=self.cookie)
        self.assertEqual(status, 200)
        status, body = self.req("GET", "/api/files", headers=self.cookie)
        self.assertEqual(status, 200)
        self.assertIn("note.md", body)

    def test_hall_requires_session(self):
        status, _ = self.req("GET", "/api/files")
        self.assertEqual(status, 401)

    # -- stone content + naming (the extended contract) ---------------
    def test_stone_content_and_naming(self):
        jh = {**self.cookie, "Content-Type": "application/json"}
        _, body = self.req("POST", "/file/%s/carve" % self.file_id,
                           body=json.dumps({"content": "# V2\n"}),
                           headers=jh)
        stone2 = json.loads(body)["stone"]
        _, body = self.req("POST", "/file/%s/carve" % self.file_id,
                           body=json.dumps({"content": "# V3\n"}),
                           headers=jh)
        stone3 = json.loads(body)["stone"]
        _, body = self.req("GET", "/file/%s/stones" % self.file_id,
                           headers=self.cookie)
        stones = json.loads(body)
        first = stones[-1]["id"]
        status, body = self.req(
            "GET", "/file/%s/stones/%s" % (self.file_id, first),
            headers=self.cookie)
        self.assertEqual(status, 200)
        self.assertEqual(body, "# Hello\n")
        status, body = self.req(
            "POST", "/file/%s/stones/%s/name" % (self.file_id, first),
            body=json.dumps({"name": "The first carving"}), headers=jh)
        self.assertEqual(status, 200)
        _, body = self.req("GET", "/file/%s/stones" % self.file_id,
                           headers=self.cookie)
        names = {s["id"]: s["name"] for s in json.loads(body)}
        self.assertEqual(names[first], "The first carving")
        self.assertEqual(first, self.first_stone)
        self.assertNotEqual(first, stone3)

    # -- the warden web + the agent door ------------------------------
    def test_admin_cut_rune_opens_agent_door(self):
        fh = {**self.cookie,
              "Content-Type": "application/x-www-form-urlencoded"}
        status, _ = self.req(
            "POST", "/hall/accounts/seats",
            body=self.form(seat_name="Muninn", keeper="wanda",
                           reach="whole-store",
                           powers=["read", "carve", "share", "restore"]),
            headers=fh)
        self.assertEqual(status, 200)
        status, body = self.req(
            "POST", "/hall/accounts/seats/Muninn/runes", headers=fh)
        self.assertEqual(status, 200)
        m = re.search(r"rr_[A-Za-z0-9_\-]+", body)
        self.assertIsNotNone(m, "the rune secret is shown once on the page")
        secret = m.group(0)
        auth = {"Authorization": "Bearer " + secret}
        status, body = self.req("GET", "/agent/manifest")
        self.assertEqual(status, 200)
        status, body = self.req("GET", "/agent/files", headers=auth)
        self.assertEqual(status, 200, body)
        self.assertIn("note.md", body)
        status, body = self.req("GET", "/agent/files/%s" % self.file_id,
                                headers=auth)
        self.assertEqual(status, 200, body)
        # a false rune is refused with the fixed shape
        status, body = self.req(
            "GET", "/agent/files",
            headers={"Authorization": "Bearer rr_not-a-real-rune"})
        self.assertIn(status, (401, 403))

# -- sharing: the grant gate on the file endpoints ----------------
    def test_share_grant_gates_the_bench(self):
        from runrit.store import Carver
        rec = self.server.store.create(
            "hall/owned.md", b"# Owned\n", owner=str(self.warden.id))
        fid = rec.file_id
        self.server.stones.cut(fid, b"# Owned\n",
                               Carver(name="wanda", kind="human"),
                               fold=False)
        guest = self.server.accounts.create_person("guest", "guest-pw-123")
        gtoken = self.server.sessions.create(guest.id)
        gcookie = {"Cookie": "runrit_session=" + gtoken}
        jh = {**self.cookie, "Content-Type": "application/json"}
        gj = {**gcookie, "Content-Type": "application/json"}
        # no grant: the bench refuses the stranger outright
        status, _ = self.req("GET", "/file/%s/raw" % fid, headers=gcookie)
        self.assertEqual(status, 403)
        # the owner grants Reader passage
        status, body = self.req(
            "POST", "/file/%s/share" % fid,
            body=json.dumps({"holder": "guest", "role": "reader"}),
            headers=jh)
        self.assertEqual(status, 200, body)
        self.assertIn("Granted", body)
        # the guest reads — and the hall shows the file as shared
        status, body = self.req("GET", "/file/%s/raw" % fid,
                                headers=gcookie)
        self.assertEqual(status, 200)
        self.assertEqual(body, "# Owned\n")
        status, body = self.req("GET", "/api/files", headers=gcookie)
        self.assertIn("owned.md", body)
        # a Reader's carve is refused (Reader is a reading desk)
        status, _ = self.req(
            "POST", "/file/%s/carve" % fid,
            body=json.dumps({"content": "# Stolen\n"}), headers=gj)
        self.assertEqual(status, 403)
        # grant a seat Steward passage; the seat's own door honours it
        fh = {**self.cookie,
              "Content-Type": "application/x-www-form-urlencoded"}
        status, _ = self.req(
            "POST", "/hall/accounts/seats",
            body=self.form(seat_name="Huginn", keeper="wanda",
                           reach="granted-only", powers=["read"]),
            headers=fh)
        self.assertEqual(status, 200)
        status, body = self.req(
            "POST", "/file/%s/share" % fid,
            body=json.dumps({"holder": "Huginn", "role": "steward"}),
            headers=jh)
        self.assertEqual(status, 200, body)
        status, body = self.req(
            "POST", "/hall/accounts/seats/Huginn/runes", headers=fh)
        self.assertEqual(status, 200)
        secret = re.search(r"rr_[A-Za-z0-9_\-]+", body).group(0)
        auth = {"Authorization": "Bearer " + secret}
        status, body = self.req("GET", "/agent/files/%s" % fid,
                                headers=auth)
        self.assertEqual(status, 200, body)
        # revoke the guest; the door closes again
        status, _ = self.req(
            "POST", "/file/%s/share/revoke" % fid,
            body=json.dumps({"holder": "guest"}), headers=jh)
        self.assertEqual(status, 200)
        status, _ = self.req("GET", "/file/%s/raw" % fid, headers=gcookie)
        self.assertEqual(status, 403)

    def test_admin_pages_require_warden(self):
        status, _ = self.req("GET", "/hall/accounts")
        self.assertEqual(status, 403)
        status, body = self.req("GET", "/hall/accounts",
                                headers=self.cookie)
        self.assertEqual(status, 200)
        self.assertIn("People of the hall", body)


if __name__ == "__main__":
    unittest.main()
