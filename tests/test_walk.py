"""The WS-1 acceptance walk: founding -> login -> logout -> wrong-password

honesty, walked end-to-end over REAL HTTP against the REAL server.

What this proves (FEATURE-MAP WS-1 acceptance, DESIGN.md sections 5.1,
9.1-9.2):

* A fresh store's door is a founding door ("Found the hall"): the first
  account is created through the door itself, with the password typed
  twice; mismatched typing is refused with the words "do not match".
* A good founding signs the founder in at once (303, a ``runrit_session``
  cookie marked HttpOnly) and ``/account`` answers for that session.
* Signing out ends the session: ``/account`` goes back to redirecting
  to the login door.
* The door is honest: a wrong password says it "does not match" and
  hands out no working session; an unknown hall-name says there is
  "No hall-name by that name". Neither failure is dressed up as success.
* A correct login works again after those failures.
* The warden's register (``/hall/accounts``) lists the founder, and a
  person the warden creates is sent to ``/first-entry`` on first login
  to choose their own password, after which ``/account`` is reachable.
* The lockout is real: with a threshold of 3, three wrong tries lock the
  door, and the locked door says for how long in human words
  ("locked for about ... more minutes"), and even the CORRECT password
  is refused while the lock stands.

How to run (from the repo root)::

    python3 -m unittest discover -s tests

No mocks of the app: each test class boots ``app.build_server`` on a
named host with an ephemeral port and a throwaway data root, serves it
in a thread, and talks to it with ``http.client`` and manual cookie
handling. Pre-integration (before the sibling WS-1 slices land) the
walk classes error at setup because ``runrit`` is absent; that error
is the honest pre-integration state, not a pass. The guard battery in
``test_guard.py`` passes standalone either way.
"""

import http.client
import threading
import unittest
import urllib.parse
from pathlib import Path
from tempfile import TemporaryDirectory

HOST_NAME = "localhost"
SESSION_COOKIE = "runrit" + "_session"

FOUNDER = "w5founder"
FOUNDER_PW = "Battery-Walk-9!founding"
SECOND = "w5second"
SECOND_FIRST_PW = "Battery-Walk-9!handover"
SECOND_NEW_PW = "Battery-Walk-9!ownchoice"
WRONG_PW = "Battery-Walk-9!wrong"


def load_stack():
    """Import Config and build_server from the sibling WS-1 slices."""
    try:
        from runrit.config import Config
    except ImportError:
        from runrit.app import Config  # fallback home for the config type
    from runrit.app import build_server
    return Config, build_server


class Client:
    """A tiny HTTP client with a manual cookie jar (no mocking)."""

    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, method, path, form=None):
        body = None
        headers = {}
        if form is not None:
            body = urllib.parse.urlencode(form)
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if self.cookies:
            headers["Cookie"] = "; ".join(
                "%s=%s" % item for item in sorted(self.cookies.items())
            )
        conn = http.client.HTTPConnection(HOST_NAME, self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            header_list = resp.getheaders()
            status = resp.status
        finally:
            conn.close()
        set_cookies = [v for k, v in header_list if k.lower() == "set-cookie"]
        for header in set_cookies:
            pair = header.split(";", 1)[0].strip()
            if "=" in pair:
                name, value = pair.split("=", 1)
                name = name.strip()
                value = value.strip()
                if value:
                    self.cookies[name] = value
                else:
                    self.cookies.pop(name, None)
        headers_out = {}
        for key, value in header_list:
            headers_out[key.lower()] = value
        return status, headers_out, set_cookies, raw.decode("utf-8", "ignore")

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, form):
        return self.request("POST", path, form=form)


class ServerCase(unittest.TestCase):
    """Base: boot one real server per class on a throwaway store."""

    config_kwargs = {}

    @classmethod
    def setUpClass(cls):
        Config, build_server = load_stack()
        cls._tmp = TemporaryDirectory(prefix="runrit-walk-")
        cfg = Config(
            host=HOST_NAME,
            port=0,
            data_root=str(Path(cls._tmp.name)),
            **cls.config_kwargs,
        )
        cls.server = build_server(cfg)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.client = Client(cls.port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=10)
        cls._tmp.cleanup()

    def found_hall(self, client, name, pw):
        status, _h, _sc, _b = client.post(
            "/login", {"hall_name": name, "password": pw, "password2": pw}
        )
        self.assertEqual(303, status, "founding should sign in with a 303")


class TestTheWalk(ServerCase):
    def test_01_fresh_store_shows_the_founding_door(self):
        status, _h, _sc, body = self.client.get("/login")
        self.assertEqual(200, status)
        self.assertIn("Found the hall", body)

    def test_02_founding_with_mismatched_passwords_is_refused(self):
        status, _h, _sc, body = self.client.post(
            "/login",
            {
                "hall_name": FOUNDER,
                "password": FOUNDER_PW,
                "password2": FOUNDER_PW + "-typed-differently",
            },
        )
        self.assertEqual(200, status)
        self.assertIn("do not match", body.lower())
        # The refused founding must not have created a working session.
        status2, headers2, _sc2, _b2 = self.client.get("/account")
        self.assertIn(status2, (302, 303))
        self.assertIn("/login", headers2.get("location", ""))

    def test_03_good_founding_signs_in_with_a_session_cookie(self):
        status, _h, set_cookies, _b = self.client.post(
            "/login",
            {"hall_name": FOUNDER, "password": FOUNDER_PW, "password2": FOUNDER_PW},
        )
        self.assertEqual(303, status)
        joined = "; ".join(set_cookies)
        self.assertIn(SESSION_COOKIE, joined)
        self.assertIn("HttpOnly", joined)
        self.assertIn(SESSION_COOKIE, self.client.cookies)

    def test_04_account_answers_for_the_session_and_names_the_hall(self):
        status, _h, _sc, body = self.client.get("/account")
        self.assertEqual(200, status)
        self.assertIn(FOUNDER, body)

    def test_05_logout_ends_the_session(self):
        status, headers, _sc, _b = self.client.get("/logout")
        self.assertEqual(303, status)
        self.assertIn("/login", headers.get("location", ""))
        status2, headers2, _sc2, _b2 = self.client.get("/account")
        self.assertIn(status2, (302, 303))
        self.assertIn("/login", headers2.get("location", ""))

    def test_06_wrong_password_is_honest_and_grants_no_session(self):
        stranger = Client(self.port)
        status, _h, _sc, body = stranger.post(
            "/login", {"hall_name": FOUNDER, "password": WRONG_PW}
        )
        self.assertEqual(200, status)
        self.assertIn("does not match", body)
        # No session cookie that works: /account still bounces to /login.
        status2, headers2, _sc2, _b2 = stranger.get("/account")
        self.assertIn(status2, (302, 303))
        self.assertIn("/login", headers2.get("location", ""))

    def test_07_unknown_name_is_honest(self):
        stranger = Client(self.port)
        status, _h, _sc, body = stranger.post(
            "/login", {"hall_name": "w5nosuchname", "password": WRONG_PW}
        )
        self.assertEqual(200, status)
        self.assertIn("No hall-name by that name", body)

    def test_08_correct_login_after_failures(self):
        status, _h, _sc, _b = self.client.post(
            "/login",
            {"hall_name": FOUNDER, "password": FOUNDER_PW, "remember": "on"},
        )
        self.assertEqual(303, status)
        status2, _h2, _sc2, body2 = self.client.get("/account")
        self.assertEqual(200, status2)
        self.assertIn(FOUNDER, body2)

    def test_09_warden_creates_a_person_who_sets_their_own_password(self):
        status, _h, _sc, body = self.client.get("/hall/accounts")
        self.assertEqual(200, status)
        self.assertIn(FOUNDER, body)
        status, _h, _sc, _b = self.client.post(
            "/hall/accounts",
            {
                "hall_name": SECOND,
                "display_name": SECOND,
                "password": SECOND_FIRST_PW,
                "password2": SECOND_FIRST_PW,
            },
        )
        self.assertIn(status, (200, 302, 303))
        status, _h, _sc, body = self.client.get("/hall/accounts")
        self.assertEqual(200, status)
        self.assertIn(SECOND, body)

        second = Client(self.port)
        status, headers, _sc, _b = second.post(
            "/login", {"hall_name": SECOND, "password": SECOND_FIRST_PW}
        )
        self.assertIn(status, (302, 303))
        # The first entry must lead to /first-entry: either the login
        # itself redirects there, or the first protected page does.
        led_to_first_entry = "/first-entry" in headers.get("location", "")
        if not led_to_first_entry:
            _s, h_acc, _sc, _b = second.get("/account")
            led_to_first_entry = "/first-entry" in h_acc.get("location", "")
        if not led_to_first_entry:
            _s, h_root, _sc, _b = second.get("/")
            led_to_first_entry = "/first-entry" in h_root.get("location", "")
        self.assertTrue(
            led_to_first_entry,
            "a newly created person must be led to /first-entry on first login",
        )

        status, _h, _sc, _b = second.post(
            "/first-entry",
            {
                "current_password": SECOND_FIRST_PW,
                "old_password": SECOND_FIRST_PW,
                "password": SECOND_NEW_PW,
                "password2": SECOND_NEW_PW,
                "new_password": SECOND_NEW_PW,
                "new_password2": SECOND_NEW_PW,
            },
        )
        self.assertIn(status, (200, 302, 303))
        status, _h, _sc, _b = second.get("/account")
        if status in (302, 303):
            # A session rotation at first entry is legitimate: sign in
            # with the NEW password and prove the account answers.
            status, _h, _sc, _b = second.post(
                "/login", {"hall_name": SECOND, "password": SECOND_NEW_PW}
            )
            self.assertIn(status, (302, 303))
            status, _h, _sc, body = second.get("/account")
            self.assertEqual(200, status)
            self.assertIn(SECOND, body)
        else:
            self.assertEqual(200, status)


class TestLockout(ServerCase):
    config_kwargs = {"lockout_threshold": 3, "lockout_minutes": 15}

    def test_lockout_refuses_even_the_correct_password(self):
        client = Client(self.port)
        status, _h, _sc, body = client.get("/login")
        self.assertEqual(200, status)
        self.assertIn("Found the hall", body)
        self.found_hall(client, FOUNDER, FOUNDER_PW)
        client.get("/logout")

        bodies = []
        for _attempt in range(3):
            status, _h, _sc, body = client.post(
                "/login", {"hall_name": FOUNDER, "password": WRONG_PW}
            )
            self.assertEqual(200, status)
            bodies.append(body.lower())
        # After the third wrong try the door is locked, and it says so:
        # either the third refusal already names the lock, or the very
        # next knock (with the CORRECT password) does. Both readings of
        # the contract end at the same locked door; a door that quietly
        # accepted the correct password here would fail below.
        status, _h, _sc, body = client.post(
            "/login", {"hall_name": FOUNDER, "password": FOUNDER_PW}
        )
        self.assertNotEqual(303, status, "correct password must be refused while locked")
        locked_bodies = (bodies[-1], body.lower())
        self.assertTrue(
            any("locked for about" in b for b in locked_bodies),
            "the locked door must say 'locked for about' (DESIGN §5.1)",
        )
        self.assertTrue(
            any(
                "more minutes" in b or "about a minute" in b
                for b in locked_bodies
            ),
            "the locked door must give the lock duration in human words",
        )
        self.assertNotIn(
            "+00:00", body, "the locked door must not show a raw ISO timestamp"
        )
        self.assertNotIn(
            "+00:00",
            bodies[-1],
            "the locked door must not show a raw ISO timestamp",
        )
        self.assertIn("locked", body.lower())
        status2, headers2, _sc2, _b2 = client.get("/account")
        self.assertIn(status2, (302, 303))
        self.assertIn("/login", headers2.get("location", ""))


if __name__ == "__main__":
    unittest.main()
