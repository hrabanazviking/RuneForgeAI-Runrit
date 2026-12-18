import html as html_mod
import sys
import types
import unittest
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_STUBBED = ("runrit.web", "runrit.pages", "runrit.accounts", "runrit.sessions", "runrit.account")
_saved_modules = {name: sys.modules.get(name) for name in _STUBBED}

# --- Stub runrit.web / runrit.pages / runrit.accounts / runrit.sessions ---
# These stand in for W1/W2/W3 modules (absent in this worktree) so the
# handlers can be exercised directly. Only installed if not already present.

web = types.ModuleType("runrit.web")

@dataclass
class Response:
    status: int
    body: str = ""
    headers: dict = field(default_factory=dict)

def _html(body, status=200):
    return Response(status, body, {"Content-Type": "text/html; charset=utf-8"})

def _redirect(location):
    return Response(303, "", {"Location": location})

web.Response = Response
web.html = _html
web.redirect = _redirect
web.RequestContext = object
sys.modules["runrit.web"] = web

pages = types.ModuleType("runrit.pages")
pages.esc = lambda s: html_mod.escape(str(s), quote=True)
pages.page = lambda title, body: f"<html><head><title>{pages.esc(title)}</title></head><body>{body}</body></html>"
sys.modules["runrit.pages"] = pages

accounts_mod = types.ModuleType("runrit.accounts")
class DuplicateName(Exception):
    pass
accounts_mod.DuplicateName = DuplicateName
sys.modules["runrit.accounts"] = accounts_mod
sys.modules.setdefault("runrit.sessions", types.ModuleType("runrit.sessions"))

from runrit import account as account_routes  # noqa: E402

# Restore sys.modules: the stubs above exist only for this module's isolated
# import; leaving them installed poisons sibling test modules in a shared
# `python3 -m unittest discover` run (they would import the fakes instead of
# the real modules). runrit.account keeps working because it captured the
# stub objects by reference at import time, and these tests hold their own
# reference via account_routes.
for _name, _prev in _saved_modules.items():
    if _prev is None:
        sys.modules.pop(_name, None)
    else:
        sys.modules[_name] = _prev


# --- In-memory fakes implementing the shared contract ---------------------

@dataclass
class FakeAccount:
    id: int
    hall_name: str
    display_name: str = ""
    kind: str = "person"
    is_warden: bool = False
    must_change: bool = False
    closed: bool = False
    created_at: str = "2026-12-18 08:00"
    last_seen_at: object = None
    password: str = "old-password"

class FakeAccounts:
    def __init__(self):
        self.by_id = {}
        self.next_id = 1
        self.created = []
        self.set_password_calls = []
    def add(self, acct):
        self.by_id[acct.id] = acct
        self.next_id = max(self.next_id, acct.id + 1)
        return acct
    def create_person(self, name, pw, *, is_warden=False, must_change=False, display_name=None):
        if any(a.hall_name == name for a in self.by_id.values()):
            raise DuplicateName(f"The hall-name {name} is already taken.")
        if len(pw) < 8:
            raise ValueError("That password is too short.")
        acct = FakeAccount(self.next_id, name, display_name or name,
                           is_warden=is_warden, must_change=must_change, password=pw)
        self.created.append({"name": name, "is_warden": is_warden, "must_change": must_change})
        return self.add(acct)
    def get_by_id(self, account_id):
        return self.by_id.get(account_id)
    def get_by_name(self, name):
        for a in self.by_id.values():
            if a.hall_name == name:
                return a
        return None
    def change_password(self, account_id, current_pw, new_pw):
        acct = self.by_id[account_id]
        if len(new_pw) < 8:
            raise ValueError("That password is too short.")
        if current_pw != acct.password:
            return False
        acct.password = new_pw
        return True
    def set_password(self, account_id, pw, *, must_change=False):
        if len(pw) < 8:
            raise ValueError("That password is too short.")
        self.set_password_calls.append((account_id, pw, must_change))
        acct = self.by_id[account_id]
        acct.password = pw
        acct.must_change = must_change
    def update_display_name(self, account_id, name):
        self.by_id[account_id].display_name = name
    def close_account(self, account_id):
        self.by_id[account_id].closed = True
    def list_people(self):
        return list(self.by_id.values())
    def count_accounts(self):
        return len(self.by_id)

@dataclass
class SessionInfo:
    created_at: str
    expires_at: str
    user_agent: str = ""

class FakeSessions:
    def __init__(self):
        self.revoke_all_calls = []
        self.create_calls = []
        self.infos = []
        self.counter = 0
    def create(self, account_id, user_agent="", remember=True):
        self.counter += 1
        token = f"token-{self.counter}"
        self.create_calls.append((account_id, user_agent, remember))
        return token
    def revoke_all(self, account_id):
        self.revoke_all_calls.append(account_id)
        return 1
    def list_for_account(self, account_id):
        return list(self.infos)

@dataclass
class Ctx:
    cfg: object = None
    accounts: object = None
    sessions: object = None
    form: dict = field(default_factory=dict)
    cookies: dict = field(default_factory=dict)
    account: object = None
    session_token: str = "token-0"
    user_agent: str = "TestBrowser/1.0"


def handler(method, path):
    for m, p, h in account_routes.routes():
        if m == method and p == path:
            return h
    raise AssertionError(f"no route {method} {path}")


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.accounts = FakeAccounts()
        self.sessions = FakeSessions()
        self.warden = self.accounts.add(FakeAccount(1, "volmarr", "Volmarr", is_warden=True))
        self.person = self.accounts.add(FakeAccount(2, "saga", "S\u00e1ga"))
    def ctx(self, account=None, form=None):
        return Ctx(accounts=self.accounts, sessions=self.sessions,
                   form=form or {}, account=account)

    def test_anonymous_account_redirects_to_login(self):
        r = handler("GET", "/account")(self.ctx(None))
        self.assertEqual(r.status, 303)
        self.assertEqual(r.headers.get("Location"), "/login")

    def test_must_change_redirects_to_first_entry(self):
        self.person.must_change = True
        r = handler("GET", "/account")(self.ctx(self.person))
        self.assertEqual(r.headers.get("Location"), "/first-entry")

    def test_account_page_renders_sessions_and_sections(self):
        self.sessions.infos = [SessionInfo("2026-12-18 08:00", "2027-01-17 08:00", "Firefox")]
        r = handler("GET", "/account")(self.ctx(self.person))
        self.assertEqual(r.status, 200)
        self.assertIn("My account", r.body)
        self.assertIn("saga", r.body)
        self.assertIn("Signed in 2026-12-18 08:00", r.body)
        self.assertIn("until 2027-01-17 08:00", r.body)
        self.assertIn("Firefox", r.body)
        self.assertIn("The session you are using now is among these.", r.body)
        self.assertIn("Sign out everywhere", r.body)
        self.assertIn("Shared by me", r.body)
        self.assertIn("My recent stones", r.body)
        self.assertIn("Nothing here yet.", r.body)

    def test_display_name_is_escaped(self):
        self.person.display_name = "<script>alert(1)</script>"
        r = handler("GET", "/account")(self.ctx(self.person))
        self.assertNotIn("<script>alert(1)</script>", r.body)
        self.assertIn("&lt;script&gt;", r.body)

    def test_display_name_change(self):
        r = handler("POST", "/account/display-name")(
            self.ctx(self.person, {"display_name": "S\u00e1ga the Wise"}))
        self.assertEqual(self.accounts.get_by_id(2).display_name, "S\u00e1ga the Wise")
        self.assertIn("Display name changed.", r.body)

    def test_password_mismatch(self):
        r = handler("POST", "/account/password")(self.ctx(self.person, {
            "current_password": "old-password", "new_password": "new-password-1",
            "new_password2": "new-password-2"}))
        self.assertIn("The two new passwords do not match", r.body)
        self.assertEqual(self.sessions.revoke_all_calls, [])

    def test_password_wrong_current(self):
        r = handler("POST", "/account/password")(self.ctx(self.person, {
            "current_password": "wrong", "new_password": "new-password-1",
            "new_password2": "new-password-1"}))
        self.assertIn("Your current password does not match", r.body)

    def test_password_weak_shows_value_error(self):
        r = handler("POST", "/account/password")(self.ctx(self.person, {
            "current_password": "old-password", "new_password": "short",
            "new_password2": "short"}))
        self.assertIn("That password is too short.", r.body)

    def test_password_success_revokes_others_and_recookies(self):
        r = handler("POST", "/account/password")(self.ctx(self.person, {
            "current_password": "old-password", "new_password": "new-password-1",
            "new_password2": "new-password-1"}))
        self.assertIn("Password changed. Other devices have been signed out.", r.body)
        self.assertEqual(self.sessions.revoke_all_calls, [2])
        self.assertEqual(len(self.sessions.create_calls), 1)
        self.assertEqual(self.sessions.create_calls[0][0], 2)
        self.assertIn("runrit_session=token-1", r.headers.get("Set-Cookie", ""))
        self.assertEqual(self.accounts.get_by_id(2).password, "new-password-1")

    def test_sign_out_everywhere(self):
        r = handler("POST", "/account/sign-out-everywhere")(self.ctx(self.person))
        self.assertEqual(self.sessions.revoke_all_calls, [2])
        self.assertEqual(r.headers.get("Location"), "/login")
        cookie = r.headers.get("Set-Cookie", "")
        self.assertIn("runrit_session=", cookie)
        self.assertIn("Max-Age=0", cookie)

    def test_register_anonymous_redirects(self):
        r = handler("GET", "/hall/accounts")(self.ctx(None))
        self.assertEqual(r.headers.get("Location"), "/login")

    def test_register_non_warden_403(self):
        r = handler("GET", "/hall/accounts")(self.ctx(self.person))
        self.assertEqual(r.status, 403)
        self.assertIn("Wardens only", r.body)

    def test_register_lists_people_and_closed_rows(self):
        self.accounts.add(FakeAccount(3, "oldseat", "Old Seat", closed=True, last_seen_at="2026-12-01"))
        r = handler("GET", "/hall/accounts")(self.ctx(self.warden))
        self.assertEqual(r.status, 200)
        self.assertIn("People of the hall", r.body)
        self.assertIn("volmarr", r.body)
        self.assertIn("saga", r.body)
        self.assertIn("Never", r.body)  # saga never seen
        self.assertIn("Closed", r.body)
        self.assertIn("Agent seats", r.body)
        self.assertIn("No agent seats yet", r.body)
        # DESIGN §9.1: the register is two tables on one page — the
        # Agent seats half is a real (empty) table, not a placeholder
        # paragraph, with headers from §9.3 seat-keeping.
        agent_section = r.body.split("Agent seats", 1)[1]
        self.assertIn("<table>", agent_section)
        for header in ("Agent", "Keeper", "Reach", "Powers",
                       "Pass-runes", "Last used"):
            self.assertIn(f"<th>{header}</th>", agent_section)
        self.assertIn('colspan="6"', agent_section)
        self.assertIn("No agent seats yet", agent_section)
        self.assertIn("handed over in person", r.body)
        # Closed row must not carry a reset form for id 3.
        self.assertNotIn('name="account_id" value="3"', r.body)

    def test_create_person_sets_must_change(self):
        r = handler("POST", "/hall/accounts")(self.ctx(self.warden, {
            "hall_name": "newperson", "password": "first-password"}))
        self.assertIn("Seat made for newperson.", r.body)
        created = self.accounts.get_by_name("newperson")
        self.assertTrue(created.must_change)
        self.assertFalse(created.is_warden)

    def test_create_person_warden_checkbox_and_duplicate(self):
        handler("POST", "/hall/accounts")(self.ctx(self.warden, {
            "hall_name": "secondwarden", "password": "first-password", "is_warden": "on"}))
        self.assertTrue(self.accounts.get_by_name("secondwarden").is_warden)
        r = handler("POST", "/hall/accounts")(self.ctx(self.warden, {
            "hall_name": "saga", "password": "first-password"}))
        self.assertIn("already taken", r.body)

    def test_create_person_non_warden_403(self):
        r = handler("POST", "/hall/accounts")(self.ctx(self.person, {
            "hall_name": "x", "password": "first-password"}))
        self.assertEqual(r.status, 403)

    def test_reset_sets_must_change(self):
        r = handler("POST", "/hall/accounts/reset")(self.ctx(self.warden, {
            "account_id": "2", "new_password": "reset-password"}))
        self.assertIn("Password reset for saga", r.body)
        self.assertIn("must be changed at first entry", r.body)
        self.assertEqual(self.accounts.set_password_calls, [(2, "reset-password", True)])
        self.assertTrue(self.accounts.get_by_id(2).must_change)

    def test_reset_bad_id_400(self):
        r = handler("POST", "/hall/accounts/reset")(self.ctx(self.warden, {
            "account_id": "not-a-number", "new_password": "reset-password"}))
        self.assertEqual(r.status, 400)

    def test_close_own_seat_refused(self):
        r = handler("POST", "/hall/accounts/close")(self.ctx(self.warden, {"account_id": "1"}))
        self.assertIn("You cannot close your own seat.", r.body)
        self.assertFalse(self.accounts.get_by_id(1).closed)

    def test_close_other_seat_revokes_sessions(self):
        r = handler("POST", "/hall/accounts/close")(self.ctx(self.warden, {"account_id": "2"}))
        self.assertIn("Seat closed for saga.", r.body)
        self.assertTrue(self.accounts.get_by_id(2).closed)
        self.assertEqual(self.sessions.revoke_all_calls, [2])


if __name__ == "__main__":
    unittest.main()
