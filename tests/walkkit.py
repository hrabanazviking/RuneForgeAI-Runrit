"""Walk kit for the WS-3 proof slice.

Everything here is test-side. The WSGI app is driven IN-PROCESS with a
hand-built environ — no sockets, and no IP literals anywhere (the server
name is a bare word, as house law requires addresses to live in config,
never in code).

Account injection is legitimate test wiring, not an app backdoor: the
tests hand ``make_app`` a ``resolve_account`` closure of their own, and
that closure learns the caller from a header the *test* sets. The app
contains no test-only path.
"""

from __future__ import annotations

import io
import json
import sys
import urllib.parse

from runrit.hall.contracts import Account, AccountKind, Role
from runrit.hall.fixture_store import FixtureStore
from runrit.hall.app import make_app

# ---------------------------------------------------------------------------
# People of the walk — three fresh accounts, made for these tests alone.
# ---------------------------------------------------------------------------

ASTA = Account(id="acct-asta", name="Asta", kind=AccountKind.HUMAN)
BIRK = Account(id="acct-birk", name="Birk", kind=AccountKind.HUMAN)
SEAT = Account(id="acct-seat", name="Saga Seat", kind=AccountKind.AGENT)

ACCOUNTS = {a.id: a for a in (ASTA, BIRK, SEAT)}


def resolve_account(environ):
    """The test-side resolver handed to make_app: header -> Account."""
    return ACCOUNTS.get(environ.get("HTTP_X_HALL_ACCOUNT"))


def make_store(root):
    """Build a FixtureStore over a fresh directory.

    The fixture store's constructor spelling is the data slice's detail;
    try the natural forms and let anything else raise honestly.
    """
    root.mkdir(parents=True, exist_ok=True)
    for args in ((str(root),), (root,), ()):
        try:
            return FixtureStore(*args)
        except TypeError:
            continue
    raise TypeError("FixtureStore accepted none of (path-str, path, ())")


def make_hall(tmp_path):
    store = make_store(tmp_path / "store")
    register = getattr(store, "register_account", None)
    if callable(register):
        for account in ACCOUNTS.values():
            register(account)
    app = make_app(store, resolve_account)
    return store, Client(app)


# ---------------------------------------------------------------------------
# In-process WSGI client
# ---------------------------------------------------------------------------


class Response:
    def __init__(self, status_line, headers, body):
        self.status = int(status_line.split(" ", 1)[0])
        self.headers = {k.lower(): v for k, v in headers}
        self.body = body

    @property
    def text(self):
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.text)


class Client:
    def __init__(self, app):
        self.app = app

    def request(self, method, path, account=None, params=None,
                body=b"", content_type=None):
        query = urllib.parse.urlencode(params or {}, doseq=True)
        environ = {
            "REQUEST_METHOD": method,
            "SCRIPT_NAME": "",
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "SERVER_NAME": "hall",
            "SERVER_PORT": "80",
            "SERVER_PROTOCOL": "HTTP/1.1",
            "wsgi.version": (1, 0),
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(body),
            "wsgi.errors": sys.stderr,
            "wsgi.multithread": False,
            "wsgi.multiprocess": False,
            "wsgi.run_once": False,
            "CONTENT_LENGTH": str(len(body)),
            # The walk drives the app programmatically (the agent-web
            # posture): it asks for JSON wherever the surface offers it.
            "HTTP_ACCEPT": "application/json",
        }
        if content_type is not None:
            environ["CONTENT_TYPE"] = content_type
        if account is not None:
            environ["HTTP_X_HALL_ACCOUNT"] = account.id

        captured = {}

        def start_response(status, headers, exc_info=None):
            captured["status"] = status
            captured["headers"] = headers

        chunks = self.app(environ, start_response)
        try:
            body_bytes = b"".join(chunks)
        finally:
            if hasattr(chunks, "close"):
                chunks.close()
        return Response(captured["status"], captured["headers"], body_bytes)

    def get(self, path, account=None, params=None):
        return self.request("GET", path, account=account, params=params)

    def post_form(self, path, account=None, fields=None):
        body = urllib.parse.urlencode(fields or {}).encode("utf-8")
        return self.request(
            "POST", path, account=account, body=body,
            content_type="application/x-www-form-urlencoded",
        )

    def act(self, action, account, **fields):
        return self.post_form(f"/act/{action}", account=account, fields=fields)


def assert_success(resp, what="request"):
    assert resp.status in (200, 201, 204, 301, 302, 303), (
        f"{what} failed: HTTP {resp.status}: {resp.text[:400]}")


# ---------------------------------------------------------------------------
# Multipart upload bodies (field name "files", per the app surface)
# ---------------------------------------------------------------------------

_BOUNDARY = "runrit-walk-boundary-8f2c41"


def multipart_body(parts):
    """parts: list of (field, filename, data: bytes, content_type)."""
    chunks = []
    for field, filename, data, ctype in parts:
        chunks.append(f"--{_BOUNDARY}\r\n".encode("utf-8"))
        chunks.append(
            f'Content-Disposition: form-data; name="{field}"; '
            f'filename="{filename}"\r\n'.encode("utf-8"))
        chunks.append(f"Content-Type: {ctype}\r\n\r\n".encode("utf-8"))
        chunks.append(data)
        chunks.append(b"\r\n")
    chunks.append(f"--{_BOUNDARY}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={_BOUNDARY}"


def upload(client, account, filename, data, content_type="text/markdown"):
    body, ctype = multipart_body([("files", filename, data, content_type)])
    resp = client.request("POST", "/upload", account=account,
                          body=body, content_type=ctype)
    assert_success(resp, f"upload of {filename}")
    return resp, parse_outcomes(resp)


def parse_outcomes(resp):
    """Per-file outcome list from the upload response JSON.

    UploadOutcome's fields are name/ok/file_id/reason (contracts.py);
    the envelope key is the web slice's spelling, so accept the natural
    ones and fail loudly otherwise.
    """
    payload = resp.json()
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("outcomes", "results", "files", "uploads"):
            if isinstance(payload.get(key), list):
                return payload[key]
    raise AssertionError(f"upload response carries no outcome list: {payload!r}")


# ---------------------------------------------------------------------------
# /api/files JSON reading
#
# contracts.py fixes the *semantics* (FileRec fields, SearchHit, the eye
# mark, the grantor mark) but not the JSON key spellings — those are the
# web slice's. The helpers below read the contract's own field names
# first, then the natural spellings, and fail with the entry's real keys
# in the message so an integration mismatch is diagnosable in one read.
# ---------------------------------------------------------------------------


def file_entries(resp):
    """Flatten a /api/files response into a list of file-entry dicts.

    Search hits may wrap the file ({"file": {...}, "snippet": ...});
    the wrapper is merged in so snippet checks still work.
    """
    payload = resp.json()
    if isinstance(payload, dict):
        items = None
        for key in ("files", "items", "results", "entries", "hits"):
            if isinstance(payload.get(key), list):
                items = payload[key]
                break
        if items is None:
            items = [payload]
    else:
        items = payload
    out = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("file"), dict):
            merged = dict(item["file"])
            for k, v in item.items():
                if k != "file":
                    merged.setdefault(k, v)
            out.append(merged)
        else:
            out.append(item)
    return out


def entry_id(entry):
    for key in ("id", "file_id"):
        if entry.get(key):
            return entry[key]
    raise AssertionError(f"entry has no id/file_id; keys: {sorted(entry)}")


def entry_name(entry):
    for key in ("name", "filename", "file_name"):
        if entry.get(key):
            return entry[key]
    raise AssertionError(f"entry has no name; keys: {sorted(entry)}")


def find_entry(entries, file_id):
    for entry in entries:
        if entry_id(entry) == file_id:
            return entry
    return None


def list_ids(client, account, **params):
    resp = client.get("/api/files", account=account, params=params)
    assert_success(resp, "GET /api/files")
    return [entry_id(e) for e in file_entries(resp)]


def grantor_of(entry):
    """Who granted this file to the viewer, as a name or id string."""
    for key in ("grantor", "grantor_name", "granted_by", "shared_by",
                "owner_name", "owner"):
        value = entry.get(key)
        if isinstance(value, dict):
            value = value.get("name") or value.get("id")
        if value:
            return str(value)
    raise AssertionError(
        f"shared entry carries no grantor mark; keys: {sorted(entry)}")


def eye_flag(entry):
    """True when the entry wears the read-only eye (§5.2, §7.2 Reader)."""
    for key in ("eye", "has_eye", "read_only", "readonly", "is_read_only"):
        if entry.get(key):
            return True
    if str(entry.get("role", "")).lower() == Role.READER.value:
        return True
    if entry.get("can_edit") is False or entry.get("editable") is False:
        return True
    return False


# ---------------------------------------------------------------------------
# Store-level grants
#
# The walk records a grant through the store, not the Share dialog (the
# dialog is WS-7). NOTE: contracts.py's HallStore protocol exposes
# grants_for() for reading but names no grant-writing method — see the
# friction section of docs/ws3-acceptance.md. This helper calls the
# fixture store's grant method under its natural spellings, in the
# protocol's own argument style (acting account first, ids, role), and
# fails with a naming message if the store offers none.
# ---------------------------------------------------------------------------


def record_grant(store, owner, file_id, grantee, role):
    method = None
    for name in ("grant", "add_grant", "record_grant", "set_grant"):
        candidate = getattr(store, name, None)
        if callable(candidate):
            method = candidate
            break
    if method is None:
        raise AssertionError(
            "the store offers no grant-writing method (tried grant / "
            "add_grant / record_grant / set_grant); contracts.py's "
            "HallStore protocol names none — integration must settle it")
    try:
        method(owner, file_id, grantee.id, role)
    except TypeError:
        try:
            method(owner, file_id, grantee, role)
        except TypeError:
            # The fixture store's own spelling: (file_id, account_id, role).
            method(file_id, grantee.id, role)


# ---------------------------------------------------------------------------
# Rendered-page reading
# ---------------------------------------------------------------------------


def assert_kind_mark_near(html_text, name, kind_word, window=800):
    """The grantor's name appears with their kind word beside it (§3.3:
    the kind is always visible wherever the name appears)."""
    low = html_text.lower()
    idx = low.find(name.lower())
    assert idx >= 0, f"{name!r} not found in rendered page"
    segment = low[max(0, idx - window): idx + window]
    assert kind_word.lower() in segment, (
        f"kind word {kind_word!r} not found near {name!r} in the page")
