"""INT-CORE unified-server tests: one process, real HTTP, real Store.

build_server over a temp data_root; a founded account + real session
cookie; the file endpoints carve through WS-2 and cut real stones.
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from runrit.app import build_server
from runrit.config import Config


class UnifiedServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        cfg = Config(host="localhost", port=0, data_root=self.tmp)
        self.server = build_server(cfg, host="localhost", port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        account = self.server.accounts.founding("wanda", "first-pw-123")
        self.token = self.server.sessions.create(account.id)
        self.cookie = {"Cookie": "runrit_session=" + self.token}
        rec = self.server.store.create("hall/note.md", b"# Hello\n")
        self.file_id = rec.file_id

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def req(self, method, path, body=None, headers=None, raw=False):
        conn = http.client.HTTPConnection("localhost", self.port, timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, (data if raw else data.decode("utf-8", "replace"))

    def test_editor_requires_session(self):
        status, _ = self.req("GET", "/file/%s" % self.file_id)
        self.assertEqual(status, 303)

    def test_editor_served_with_session(self):
        status, body = self.req("GET", "/file/%s" % self.file_id,
                                headers=self.cookie)
        self.assertEqual(status, 200)
        self.assertIn("<", body)

    def test_raw_returns_true_bytes(self):
        status, body = self.req("GET", "/file/%s/raw" % self.file_id,
                                headers=self.cookie, raw=True)
        self.assertEqual(status, 200)
        self.assertEqual(body, b"# Hello\n")

    def test_carve_stones_restore_roundtrip(self):
        status, body = self.req(
            "POST", "/file/%s/carve" % self.file_id,
            body=json.dumps({"content": "# Carved\n"}),
            headers={**self.cookie, "Content-Type": "application/json"})
        self.assertEqual(status, 200)
        stone1 = json.loads(body)["stone"]
        status, body = self.req("GET", "/file/%s/raw" % self.file_id,
                                headers=self.cookie)
        self.assertEqual(body, "# Carved\n")
        status, body = self.req("GET", "/file/%s/stones" % self.file_id,
                                headers=self.cookie)
        stones = json.loads(body)
        self.assertEqual(len(stones), 1)
        self.assertEqual(stones[0]["id"], stone1)
        self.assertEqual(stones[0]["carver"]["name"], "wanda")
        # carve again, then restore the first stone additively
        self.req("POST", "/file/%s/carve" % self.file_id,
                 body=json.dumps({"content": "# Second\n"}),
                 headers={**self.cookie, "Content-Type": "application/json"})
        status, body = self.req(
            "POST", "/file/%s/restore" % self.file_id,
            body=json.dumps({"stone_id": stone1}),
            headers={**self.cookie, "Content-Type": "application/json"})
        self.assertEqual(status, 200)
        new_stone = json.loads(body)["stone"]
        self.assertNotEqual(new_stone, stone1)
        status, body = self.req("GET", "/file/%s/raw" % self.file_id,
                                headers=self.cookie)
        self.assertEqual(body, "# Carved\n")

    def test_carve_stale_base_refused(self):
        self.req("POST", "/file/%s/carve" % self.file_id,
                 body=json.dumps({"content": "v1"}),
                 headers={**self.cookie, "Content-Type": "application/json"})
        status, _ = self.req(
            "POST", "/file/%s/carve" % self.file_id,
            body=json.dumps({"content": "v2", "base_stone": "nope"}),
            headers={**self.cookie, "Content-Type": "application/json"})
        self.assertEqual(status, 409)

    def test_static_web_asset_served(self):
        status, _ = self.req("GET", "/web/rawbench/editor.js",
                             headers=self.cookie)
        self.assertEqual(status, 200)

    def test_unknown_file_404(self):
        status, _ = self.req("GET", "/file/f_nope/raw", headers=self.cookie)
        self.assertEqual(status, 404)

    def test_door_still_works(self):
        status, _ = self.req("GET", "/login")
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
