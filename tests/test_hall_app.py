"""WS-3 WEB slice tests — drive the Hall WSGI app in-process.

No sockets, no network. The store here is a minimal in-test HallStore double
over dicts — scaffolding for this slice only; the real FixtureStore arrives
at integration. The FRONT slice's render module is stubbed into sys.modules
with a tiny stand-in carrying the fixed ``hall_page(vm)`` signature.
"""

from __future__ import annotations

import io
import json
import sys
import types
import unittest
import urllib.parse

sys.path.insert(0, __file__.rsplit("/tests/", 1)[0])

from runrit.hall import contracts
from runrit.hall.contracts import (
    Account,
    AccountKind,
    FileKind,
    FileRec,
    Grant,
    Role,
    Shelf,
    StoreUsage,
    UploadOutcome,
)
from runrit.hall.app import make_app


# ---------------------------------------------------------------------------
# Render stand-in (the FRONT slice supplies the real runrit.hall.render)
# ---------------------------------------------------------------------------

CAPTURED_VMS = []


def _install_render_stub():
    """Record the view models the app builds while delegating to the REAL
    renderer when it is present (integration), falling back to a minimal
    stand-in only when the front slice has not landed yet."""
    try:
        from runrit.hall import render as real_render
    except Exception:
        real_render = None
    module = types.ModuleType("runrit.hall.render")

    if real_render is not None:
        def hall_page(vm):
            CAPTURED_VMS.append(vm)
            return real_render.hall_page(vm)
    else:
        def hall_page(vm):
            CAPTURED_VMS.append(vm)
            return "<html><body>the hall: %d files</body></html>" % len(vm["files"])

    module.hall_page = hall_page
    sys.modules["runrit.hall.render"] = module


_install_render_stub()


# ---------------------------------------------------------------------------
# Minimal HallStore double over dicts
# ---------------------------------------------------------------------------


class DoubleStore:
    def __init__(self):
        self.me = Account(id="acct-me", name="Volmarr", kind=AccountKind.HUMAN)
        self.other = Account(id="acct-other", name="Yrsa",
                             kind=AccountKind.AGENT)
        self.files: dict[str, FileRec] = {}
        self.bodies: dict[str, bytes] = {}
        self.grants: dict[str, list[Grant]] = {}
        self.starred: set[str] = set()
        self.shelf_list = [Shelf(id="shelf-1", name="Sagas",
                                 owner_id="acct-me")]
        self._counter = 0
        self.add("Saga One.md", b"# Saga One\n\nThe first line of the tale.\n"
                                b"Another line follows.\nAnd a third.\n"
                                b"A fourth line.\n",
                 owner_id="acct-me")
        self.add("Notes.md", b"# Notes\n\nthe hidden needle lives here\n",
                 owner_id="acct-me")
        shared = self.add("Shared Song.md", b"# Song\n\nla la\n",
                          owner_id="acct-other")
        self.grants[shared.id] = [Grant(file_id=shared.id,
                                        account_id="acct-me", role=Role.READER)]

    def add(self, name, body, owner_id):
        self._counter += 1
        rec = FileRec(id=f"file-{self._counter}", name=name,
                      kind=FileKind.MARKDOWN, owner_id=owner_id,
                      size=len(body), updated_at=1000.0 + self._counter)
        self.files[rec.id] = rec
        self.bodies[rec.id] = body
        return rec

    # reading ------------------------------------------------------------
    def _visible(self, rec, account):
        if rec.owner_id == account.id:
            return True
        return any(g.account_id == account.id
                   for g in self.grants.get(rec.id, []))

    def visible_files(self, account):
        return [r for r in self.files.values()
                if not r.trashed and self._visible(r, account)]

    def trashed_files(self, account):
        return [r for r in self.files.values()
                if r.trashed and self._visible(r, account)]

    def shelves(self, account):
        return list(self.shelf_list)

    def grants_for(self, file_id):
        return list(self.grants.get(file_id, []))

    def starred_ids(self, account):
        return set(self.starred)

    def search(self, account, query):
        needle = query.lower()
        hits = []
        for rec in self.visible_files(account):
            in_name = needle in rec.name.lower()
            snippet = None
            if rec.kind is FileKind.MARKDOWN:
                for line in self.bodies[rec.id].decode().splitlines():
                    if needle in line.lower():
                        snippet = line.strip()
                        break
            if in_name or snippet:
                hits.append(contracts.SearchHit(file=rec, in_name=in_name,
                                                snippet=snippet))
        return hits

    def usage(self):
        return StoreUsage(used_bytes=1234, total_bytes=999999)

    # acts ---------------------------------------------------------------
    def upload(self, account, name, data, shelf_id=None):
        body = data.read()
        if not body:
            return UploadOutcome(name=name, ok=False,
                                 reason="the file is empty")
        rec = self.add(name, body, owner_id=account.id)
        rec.shelf_id = shelf_id
        return UploadOutcome(name=name, ok=True, file_id=rec.id)

    def rename(self, account, file_id, new_name):
        rec = self.files[file_id]
        rec.name = new_name
        return rec

    def make_copy(self, account, file_id):
        rec = self.files[file_id]
        return self.add("Copy of " + rec.name, self.bodies[file_id],
                        owner_id=account.id)

    def move_to_shelf(self, account, file_id, shelf_id):
        rec = self.files[file_id]
        rec.shelf_id = shelf_id
        return rec

    def set_starred(self, account, file_id, starred):
        if file_id not in self.files:
            raise KeyError(file_id)
        if starred:
            self.starred.add(file_id)
        else:
            self.starred.discard(file_id)

    def trash(self, account, file_id):
        rec = self.files[file_id]
        rec.trashed_at = 2000.0
        return rec

    def restore(self, account, file_id):
        rec = self.files[file_id]
        rec.trashed_at = None
        return rec

    def purge(self, account, file_id, *, confirmed_twice):
        rec = self.files[file_id]
        if not contracts.may_purge(account, rec,
                                   confirmed_twice=confirmed_twice):
            raise PermissionError(
                "Purge is for the file's owner or a warden, twice-confirmed, "
                "and never for agent hands.")
        del self.files[file_id]
        del self.bodies[file_id]

    def read_bytes(self, account, file_id):
        return self.bodies[file_id]


# ---------------------------------------------------------------------------
# In-process WSGI driving
# ---------------------------------------------------------------------------


def call(app, method, path, query="", body=b"", content_type=None,
         accept=None):
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "wsgi.input": io.BytesIO(body),
        "CONTENT_LENGTH": str(len(body)),
    }
    if content_type:
        environ["CONTENT_TYPE"] = content_type
    if accept:
        environ["HTTP_ACCEPT"] = accept
    seen = {}

    def start_response(status, headers):
        seen["status"] = status
        seen["headers"] = dict(headers)

    chunks = app(environ, start_response)
    seen["body"] = b"".join(chunks)
    return seen


def form(**fields):
    return urllib.parse.urlencode(fields, doseq=True).encode()


class HallAppTests(unittest.TestCase):
    def setUp(self):
        CAPTURED_VMS.clear()
        self.store = DoubleStore()
        self.account = self.store.me
        self.app = make_app(self.store, lambda environ: self.account)

    def test_login_redirect_for_anonymous_page(self):
        anon = make_app(self.store, lambda environ: None)
        res = call(anon, "GET", "/")
        self.assertEqual(res["status"], "302 Found")
        self.assertEqual(res["headers"]["Location"], "/login")

    def test_login_401_json_for_anonymous_api(self):
        anon = make_app(self.store, lambda environ: None)
        res = call(anon, "GET", "/api/files", accept="application/json")
        self.assertEqual(res["status"], "401 Unauthorized")
        self.assertIn("error", json.loads(res["body"]))

    def test_hall_page_renders_view_model(self):
        res = call(self.app, "GET", "/")
        self.assertEqual(res["status"], "200 OK")
        self.assertIn(b"Saga One.md", res["body"])
        vm = CAPTURED_VMS[-1]
        self.assertEqual(vm["place"], "hall")
        self.assertEqual(vm["counts"]["mine"], 2)
        self.assertEqual(vm["counts"]["shared"], 1)
        self.assertFalse(vm["store_down"])
        shared = [fv for fv in vm["files"] if fv["rec"].name == "Shared Song.md"]
        self.assertTrue(shared[0]["eye"])  # Reader passage only
        self.assertEqual(shared[0]["grantor"]["name"], "acct-other")

    def test_api_files_selection_by_place(self):
        res = call(self.app, "GET", "/api/files", query="place=mine",
                   accept="application/json")
        self.assertEqual(res["status"], "200 OK")
        files = json.loads(res["body"])["files"]
        self.assertEqual({f["name"] for f in files},
                         {"Saga One.md", "Notes.md"})
        self.assertTrue(all(f["owner"] == "acct-me" for f in files))
        res = call(self.app, "GET", "/api/files", query="place=shared",
                   accept="application/json")
        files = json.loads(res["body"])["files"]
        self.assertEqual([f["name"] for f in files], ["Shared Song.md"])
        self.assertTrue(files[0]["eye"])

    def test_upload_two_files_one_bad_reports_per_file(self):
        boundary = "testboundary42"
        parts = []
        for filename, data in (("Good.md", b"# Good\n\ntext\n"),
                               ("Empty.md", b"")):
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; "
                f'name="files"; filename="{filename}"\r\n'
                "Content-Type: text/markdown\r\n\r\n".encode()
                + data + b"\r\n")
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        res = call(self.app, "POST", "/upload", body=body,
                   content_type=f"multipart/form-data; boundary={boundary}",
                   accept="application/json")
        self.assertEqual(res["status"], "200 OK")
        outcomes = json.loads(res["body"])["outcomes"]
        self.assertEqual(len(outcomes), 2)
        by_name = {o["name"]: o for o in outcomes}
        self.assertTrue(by_name["Good.md"]["ok"])
        self.assertIsNotNone(by_name["Good.md"]["file_id"])
        self.assertFalse(by_name["Empty.md"]["ok"])
        self.assertIn("empty", by_name["Empty.md"]["reason"])

    def test_rename_keeps_id(self):
        target = next(r for r in self.store.files.values()
                      if r.name == "Notes.md")
        res = call(self.app, "POST", "/act/rename",
                   body=form(file_id=target.id, name="Field Notes.md"),
                   content_type="application/x-www-form-urlencoded",
                   accept="application/json")
        self.assertEqual(res["status"], "200 OK")
        self.assertEqual(self.store.files[target.id].name, "Field Notes.md")

    def test_copy_download_bytes_equal(self):
        target = next(r for r in self.store.files.values()
                      if r.name == "Saga One.md")
        res = call(self.app, "GET", f"/file/{target.id}/copy")
        self.assertEqual(res["status"], "200 OK")
        self.assertEqual(res["body"], self.store.bodies[target.id])
        self.assertIn("Saga One.md",
                      res["headers"]["Content-Disposition"])

    def test_bulk_copies_zip(self):
        import zipfile
        ids = [r.id for r in self.store.files.values()][:2]
        query = urllib.parse.urlencode([("file_id", i) for i in ids])
        res = call(self.app, "GET", "/bulk/copies", query=query)
        self.assertEqual(res["status"], "200 OK")
        archive = zipfile.ZipFile(io.BytesIO(res["body"]))
        self.assertEqual(len(archive.namelist()), 2)

    def test_bulk_trash_reports_count(self):
        ids = [r.id for r in self.store.files.values()
               if r.owner_id == "acct-me"]
        res = call(self.app, "POST", "/act/trash",
                   body=form(file_id=ids),
                   content_type="application/x-www-form-urlencoded",
                   accept="application/json")
        self.assertEqual(res["status"], "200 OK")
        payload = json.loads(res["body"])
        self.assertEqual(payload["count"], 2)
        self.assertIn("two", payload["message"])
        self.assertTrue(all(self.store.files[i].trashed for i in ids))
        res = call(self.app, "GET", "/api/files", query="place=trash",
                   accept="application/json")
        self.assertEqual(len(json.loads(res["body"])["files"]), 2)

    def test_purge_refused_without_double_confirm(self):
        target = next(r for r in self.store.files.values()
                      if r.owner_id == "acct-me")
        res = call(self.app, "POST", "/act/purge",
                   body=form(file_id=target.id, confirm1="yes"),
                   content_type="application/x-www-form-urlencoded",
                   accept="application/json")
        self.assertEqual(res["status"], "403 Forbidden")
        self.assertIn(target.id, self.store.files)

    def test_purge_with_double_confirm_by_owner(self):
        target = next(r for r in self.store.files.values()
                      if r.owner_id == "acct-me")
        res = call(self.app, "POST", "/act/purge",
                   body=form(file_id=target.id, confirm1="yes",
                             confirm2="yes"),
                   content_type="application/x-www-form-urlencoded",
                   accept="application/json")
        self.assertEqual(res["status"], "200 OK")
        self.assertNotIn(target.id, self.store.files)

    def test_search_returns_snippet(self):
        res = call(self.app, "GET", "/api/files", query="q=needle",
                   accept="application/json")
        files = json.loads(res["body"])["files"]
        self.assertEqual([f["name"] for f in files], ["Notes.md"])
        self.assertIn("needle", files[0]["snippet"])

    def test_unknown_file_is_404_in_words(self):
        res = call(self.app, "POST", "/act/trash",
                   body=form(file_id="file-nope"),
                   content_type="application/x-www-form-urlencoded",
                   accept="application/json")
        self.assertEqual(res["status"], "404 Not Found")
        self.assertIn("No file", json.loads(res["body"])["error"])


if __name__ == "__main__":
    unittest.main()
