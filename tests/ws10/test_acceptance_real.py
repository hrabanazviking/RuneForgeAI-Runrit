"""THE GATE (FEATURE-MAP WS-10 acceptance): a warden founds, keeps,
scopes, and closes a seat and a person without once opening a config
file — the whole walk driven over real HTTP, nothing else.

The REAL walk: identical assertions to test_acceptance_walk.py, with
make_store() switched to runrit.admin.real_store.RealStore (WS-1's
SQLite AccountStore + WS-9's SeatRegistry/RuneRegistry). The store
lives in its own temp directory, never in the walk's empty cwd.
"""
import os
import re
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from urllib.parse import urlencode
from wsgiref.simple_server import WSGIRequestHandler, make_server

from runrit.admin.contracts import Person
from runrit.admin.real_store import RealStore
from runrit.admin.service import WardenService, hash_secret
from runrit.admin.web import make_app

WARDEN = "wanda"


def make_store():
    return RealStore(tempfile.mkdtemp(prefix="runrit-real-store-"))


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class AcceptanceWalkReal(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        # Seed the founding warden directly in the store before the
        # server starts — the founding flow's test-side equivalent
        # (the first warden cannot be founded by a warden).
        self.store.put_person(Person(
            hall_name=WARDEN, display_name="Wanda Warden",
            password_hash=hash_secret("warden-pw"), is_warden=True))
        self.svc = WardenService(self.store)

        store = self.store

        def resolver(environ):
            name = environ.get("HTTP_X_WARDEN")
            return store.get_person(name) if name else None

        app = make_app(self.svc, resolver)
        self.server = make_server("localhost", 0, app, handler_class=QuietHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://localhost:{self.port}"
        self.tmpdir = tempfile.mkdtemp(prefix="runrit-walk-")
        self.old_cwd = os.getcwd()
        os.chdir(self.tmpdir)  # the no-config-file clause: run from an empty dir

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, data=None):
        body = urlencode(data, doseq=True).encode() if data is not None else None
        req = urllib.request.Request(self.base + path, data=body, method=method)
        req.add_header("X-Warden", WARDEN)
        if body is not None:
            req.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_warden_acceptance_walk(self):
        # (1) Warden founds a person (first password).
        status, text = self.request("POST", "/hall/accounts/people", {
            "hall_name": "peta", "display_name": "Peta Keeper", "first_password": "first-pw",
        })
        self.assertEqual(status, 200)
        status, text = self.request("GET", "/hall/accounts")
        self.assertEqual(status, 200)
        self.assertIn("peta", text)

        # (2) Warden founds an agent seat kept by that person, default scope
        # (the found-seat form sends no powers -> service defaults apply).
        status, text = self.request("POST", "/hall/accounts/seats", {
            "seat_name": "scribe", "keeper": "peta", "reach": "granted-only",
        })
        self.assertEqual(status, 200)
        seat = self.store.get_seat("scribe")  # test-side check of default scope
        self.assertEqual(seat.powers, frozenset({"read", "carve"}))

        # (3) Cut a pass-rune — capture the secret from the response.
        status, text = self.request("POST", "/hall/accounts/seats/scribe/runes", {})
        self.assertEqual(status, 200)
        self.assertIn("shown once", text)
        match = re.search(r"rr_[A-Za-z0-9_\-]+", text)
        self.assertIsNotNone(match)
        secret = match.group(0)
        self.assertIsNotNone(self.svc.verify_pass_rune(secret))

        # (4) Narrow the seat's scope via the scope form (read-only).
        status, text = self.request("POST", "/hall/accounts/seats/scribe/scope", {
            "reach": "granted-only", "powers": ["read"],
        })
        self.assertEqual(status, 200)
        self.assertEqual(self.store.get_seat("scribe").powers, frozenset({"read"}))

        # (5) Change hall settings: wardens-only link shares, trash span 14.
        status, text = self.request("POST", "/hall/settings", {
            "store_display_name": "The Store",
            "link_share_policy": "wardens-only",
            "trash_span_days": "14",
        })
        self.assertEqual(status, 200)
        settings = self.store.get_settings()
        self.assertEqual(settings.link_share_policy, "wardens-only")
        self.assertEqual(settings.trash_span_days, 14)

        # (6) Reset the person's password.
        status, text = self.request("POST", "/hall/accounts/people/peta/reset", {
            "new_password": "second-pw",
        })
        self.assertEqual(status, 200)
        from runrit.admin.service import verify_secret
        self.assertTrue(verify_secret("second-pw", self.store.get_person("peta").password_hash))

        # (7) Close the seat: register reads closed, rune no longer verifies.
        status, text = self.request("POST", "/hall/accounts/seats/scribe/close", {})
        self.assertEqual(status, 200)
        status, text = self.request("GET", "/hall/accounts")
        self.assertEqual(status, 200)
        self.assertIn("scribe", text)
        self.assertIn("Closed", text)
        self.assertTrue(self.store.get_seat("scribe").closed)
        self.assertIsNone(self.svc.verify_pass_rune(secret))  # test-side only

        # (8) Close the person.
        status, text = self.request("POST", "/hall/accounts/people/peta/close", {})
        self.assertEqual(status, 200)
        self.assertTrue(self.store.get_person("peta").closed)

        # No-config-file clause: the walk ran with cwd = a fresh empty
        # temp directory, and that directory is still empty.
        self.assertEqual(os.listdir(self.tmpdir), [])


if __name__ == "__main__":
    unittest.main()
