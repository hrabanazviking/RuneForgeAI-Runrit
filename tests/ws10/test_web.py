import io
import re
import unittest
from urllib.parse import urlencode

from runrit.admin.contracts import Person
from runrit.admin.fixture_store import FixtureStore
from runrit.admin.service import WardenService, hash_secret
from runrit.admin.web import make_app

WARDEN = "wanda"


def call_app(app, method, path, data=None, person_marker="warden"):
    body = urlencode(data, doseq=True).encode() if data is not None else b""
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": "",
        "CONTENT_TYPE": "application/x-www-form-urlencoded",
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
        "wsgi.errors": io.StringIO(),
        "test.person": person_marker,
    }
    captured = {}

    def start_response(status, headers):
        captured["status"] = status

    chunks = app(environ, start_response)
    text = b"".join(chunks).decode("utf-8")
    return int(captured["status"].split()[0]), text


class WebTestCase(unittest.TestCase):
    def setUp(self):
        self.store = FixtureStore()
        self.warden = Person(hall_name=WARDEN, display_name="Wanda Warden",
                             password_hash=hash_secret("warden-pw"), is_warden=True)
        self.store.put_person(self.warden)
        self.plain = Person(hall_name="peta", display_name="Peta Plain",
                            password_hash=hash_secret("peta-pw"), is_warden=False)
        self.store.put_person(self.plain)
        self.svc = WardenService(self.store)

        def resolver(environ):
            marker = environ.get("test.person")
            if marker == "warden":
                return self.store.get_person(WARDEN)
            if marker == "plain":
                return self.store.get_person("peta")
            return None

        self.app = make_app(self.svc, resolver)

    def get(self, path, marker="warden"):
        return call_app(self.app, "GET", path, person_marker=marker)

    def post(self, path, data, marker="warden"):
        return call_app(self.app, "POST", path, data=data, person_marker=marker)


class TestRegister(WebTestCase):
    def test_accounts_200_with_both_tables(self):
        status, text = self.get("/hall/accounts")
        self.assertEqual(status, 200)
        self.assertIn("People of the hall", text)
        self.assertIn("Agent seats", text)

    def test_post_founding_person_then_register_lists_them(self):
        status, _ = self.post("/hall/accounts/people", {
            "hall_name": "newby", "display_name": "New By", "first_password": "pw-one",
        })
        self.assertEqual(status, 200)
        status, text = self.get("/hall/accounts")
        self.assertEqual(status, 200)
        self.assertIn("newby", text)
        self.assertIn("New By", text)

    def test_non_warden_resolver_403(self):
        status, _ = self.get("/hall/accounts", marker="plain")
        self.assertEqual(status, 403)

    def test_signed_out_resolver_403(self):
        status, _ = self.get("/hall/accounts", marker="nobody")
        self.assertEqual(status, 403)
        status, _ = self.post("/hall/accounts/people", {
            "hall_name": "x", "display_name": "X", "first_password": "pw",
        }, marker="nobody")
        self.assertEqual(status, 403)

    def test_unknown_path_404(self):
        status, _ = self.get("/hall/no-such-room")
        self.assertEqual(status, 404)
        status, _ = self.get("/elsewhere")
        self.assertEqual(status, 404)


class TestSettingsPage(WebTestCase):
    def test_settings_contains_design_note(self):
        status, text = self.get("/hall/settings")
        self.assertEqual(status, 200)
        # The design note: where the hall listens / where the Store lives
        # (bind, port, data-root) live in the service's own config on the
        # machine and cannot be changed from this page.
        self.assertIn("service's own config", text)
        self.assertIn("cannot be changed", text)
        self.assertIn("by design", text)


class TestCutRuneWeb(WebTestCase):
    def test_cut_rune_shows_secret_once_and_register_shows_prefix_only(self):
        self.svc.found_seat(WARDEN, "scribe", "peta")
        status, text = self.post("/hall/accounts/seats/scribe/runes", {})
        self.assertEqual(status, 200)
        self.assertIn("shown once", text)
        match = re.search(r"rr_[A-Za-z0-9_\-]+", text)
        self.assertIsNotNone(match)
        secret = match.group(0)
        self.assertIn(secret, text)
        status, register = self.get("/hall/accounts")
        self.assertEqual(status, 200)
        self.assertIn(secret[:7], register)
        self.assertNotIn(secret, register)


if __name__ == "__main__":
    unittest.main()
