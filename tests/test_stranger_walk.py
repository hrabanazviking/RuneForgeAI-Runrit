"""The Stranger Walk — WS-3's acceptance gate (FEATURE-MAP WS-3).

A fresh account finds, uploads, renames, shares, trashes, and restores a
file with no instruction. The main test is ONE ordered scenario, walked
exactly as the stranger walks it; the focused tests around it isolate
single gates (the purge guards, the agent-kind gate, bulk copies) so a
failure names its own door.

Written against contracts.py and the fixed app surface:
  make_app(store, resolve_account); GET /, GET /api/files,
  GET /file/<id>/copy, GET /bulk/copies?file_id=..,
  POST /upload (multipart, field "files"),
  POST /act/<rename|move|star|unstar|copy|trash|restore|purge>.
"""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from runrit.hall.contracts import Role

import walkkit
from walkkit import (
    ASTA, BIRK, SEAT,
    assert_kind_mark_near, assert_success, entry_name, eye_flag,
    file_entries, find_entry, grantor_of, list_ids, record_grant, upload,
)

# A word that exists ONLY in the uploaded body — never in the file name —
# so a search hit on it can only have come from the body (§5.2: search
# reaches names AND Markdown bodies).
UNIQUE_WORD = "skarthi-ember-4917"

SAGA_BODY = (
    "# Saga notes\n\n"
    f"The winter count holds one word no other file carries: {UNIQUE_WORD}.\n"
    "It was spoken once, by the fire, and written down before dawn.\n"
).encode("utf-8")


class StrangerWalkTests(unittest.TestCase):
    """Each test walks against a fresh store + app (the `hall` fixture,
    carried into unittest setUp at integration)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store, self.client = walkkit.make_hall(Path(self._tmp.name))

    def test_stranger_walk_full(self):
        store, client = self.store, self.client

        # -- 1. A fresh account uploads a file. Per-file honesty (§5.2): the
        # outcome names the file, says it landed, and gives its file-id.
        _, outcomes = upload(client, ASTA, "saga-notes.md", SAGA_BODY)
        assert len(outcomes) == 1, f"expected one outcome, got {outcomes!r}"
        outcome = outcomes[0]
        assert outcome.get("name") == "saga-notes.md"
        assert outcome.get("ok") is True, f"upload refused: {outcome!r}"
        file_id = outcome.get("file_id") or outcome.get("id")
        assert file_id, f"outcome carries no file-id: {outcome!r}"

        # -- 2. The stranger FINDS it by a word that lives only in its body.
        resp = client.get("/api/files", account=ASTA, params={"q": UNIQUE_WORD})
        assert_success(resp, "search by body word")
        hits = file_entries(resp)
        assert find_entry(hits, file_id) is not None, (
            f"body-word search did not find the file: {hits!r}")
        assert UNIQUE_WORD in resp.text, (
            "the search response never surfaces the body word "
            "(no snippet, no body reach)")

        # -- 3. Rename: the name changes, the file-id does not (§3.3), and
        # search still finds the same file afterwards.
        resp = client.act("rename", ASTA, file_id=file_id,
                          new_name="saga-notes-renamed.md",
                          name="saga-notes-renamed.md")
        assert_success(resp, "rename")
        entries = file_entries(client.get("/api/files", account=ASTA))
        entry = find_entry(entries, file_id)
        assert entry is not None, "renamed file vanished from the hall"
        assert entry_name(entry) == "saga-notes-renamed.md"
        hits = file_entries(client.get(
            "/api/files", account=ASTA, params={"q": UNIQUE_WORD}))
        assert find_entry(hits, file_id) is not None, (
            "search lost the file after its rename")

        # -- 4. A grant is recorded for a second fresh account, through the
        # store contract (the Share dialog itself is WS-7; the walk asserts
        # the HALL side of sharing).
        record_grant(store, ASTA, file_id, BIRK, Role.READER)

        # -- 5. The file now stands in Birk's Shared place, grantor marked.
        shared = file_entries(client.get(
            "/api/files", account=BIRK, params={"place": "shared"}))
        entry = find_entry(shared, file_id)
        assert entry is not None, (
            f"granted file absent from Birk's Shared place: {shared!r}")
        assert grantor_of(entry) in (ASTA.name, ASTA.id), (
            f"grantor mark is not Asta: {entry!r}")

        # -- 6. On Birk's rendered hall page the file stands with its
        # grantor and the grantor's kind-mark (§3.3: kind always visible).
        page = client.get("/", account=BIRK, params={"place": "shared"})
        assert_success(page, "Birk's shared hall page")
        assert "saga-notes-renamed.md" in page.text
        assert_kind_mark_near(page.text, ASTA.name, "human")

        # -- 7. Take a copy serves the file's true bytes (§5.2) — exactly
        # the bytes that were uploaded, no more, no less.
        resp = client.get(f"/file/{file_id}/copy", account=ASTA)
        assert_success(resp, "take a copy")
        assert resp.body == SAGA_BODY

        # -- 8. Trash is soft (§14 decision 4): the file leaves the hall
        # and leaves search, and stands in the Trash place.
        resp = client.act("trash", ASTA, file_id=file_id)
        assert_success(resp, "move to trash")
        assert file_id not in list_ids(client, ASTA), (
            "trashed file still stands in the hall")
        hits = file_entries(client.get(
            "/api/files", account=ASTA, params={"q": UNIQUE_WORD}))
        assert find_entry(hits, file_id) is None, (
            "search still finds a trashed file (contracts: Trash is not searched)")
        assert file_id in list_ids(client, ASTA, place="trash"), (
            "trashed file not found in the Trash place")

        # -- 9. Restore brings it back to the hall, same file-id.
        resp = client.act("restore", ASTA, file_id=file_id)
        assert_success(resp, "restore from trash")
        assert file_id in list_ids(client, ASTA), (
            "restored file did not return to the hall")
        assert file_id not in list_ids(client, ASTA, place="trash")

        # -- 10. Birk holds Reader passage: the eye flag stands in the JSON
        # (§5.2 eye mark, §7.2 Reader reads and takes copies — no more).
        shared = file_entries(client.get(
            "/api/files", account=BIRK, params={"place": "shared"}))
        entry = find_entry(shared, file_id)
        assert entry is not None, "Birk lost the shared file after restore"
        assert eye_flag(entry), f"Reader entry carries no eye flag: {entry!r}"

        # -- 11. Back in Trash for the purge gates. An AGENT hand attempts
        # the purge and is refused outright — 403, file untouched (§14
        # decision 4, §10.5: agent hands are barred from purge entirely).
        assert_success(client.act("trash", ASTA, file_id=file_id),
                       "trash again for the purge gates")
        resp = client.act("purge", SEAT, file_id=file_id,
                          confirm1="yes", confirm2="yes")
        assert resp.status == 403, (
            f"agent purge attempt answered {resp.status}, not 403")
        assert file_id in list_ids(client, ASTA, place="trash"), (
            "the agent's refused purge still emptied the file")

        # -- 12. The owner purges, twice-confirmed, and the file is gone —
        # from Trash, from the hall, from everywhere.
        resp = client.act("purge", ASTA, file_id=file_id,
                          confirm1="yes", confirm2="yes")
        assert_success(resp, "owner purge")
        assert file_id not in list_ids(client, ASTA, place="trash"), (
            "purged file still stands in Trash")
        assert file_id not in list_ids(client, ASTA)


    # ---------------------------------------------------------------------------
    # Focused cases — one gate per test, so a failure names its door.
    # ---------------------------------------------------------------------------


    def test_purge_needs_both_confirmations(self):
        """One 'yes' is not twice-confirmed: the file must survive (§14.4)."""
        store, client = self.store, self.client
        _, outcomes = upload(client, ASTA, "half-said.md", SAGA_BODY)
        file_id = outcomes[0].get("file_id") or outcomes[0].get("id")
        assert_success(client.act("trash", ASTA, file_id=file_id))

        client.act("purge", ASTA, file_id=file_id, confirm1="yes")
        assert file_id in list_ids(client, ASTA, place="trash"), (
            "purge went through on a single confirmation")

        client.act("purge", ASTA, file_id=file_id, confirm2="yes")
        assert file_id in list_ids(client, ASTA, place="trash"), (
            "purge went through on the other single confirmation")


    def test_agent_cannot_purge_even_its_own_file(self):
        """The agent bar is about the HAND, not the ownership: an agent that
        owns a trashed file still may not purge it (§10.5)."""
        store, client = self.store, self.client
        _, outcomes = upload(client, SEAT, "seat-notes.md", SAGA_BODY)
        file_id = outcomes[0].get("file_id") or outcomes[0].get("id")
        assert_success(client.act("trash", SEAT, file_id=file_id))

        resp = client.act("purge", SEAT, file_id=file_id,
                          confirm1="yes", confirm2="yes")
        assert resp.status == 403, (
            f"agent purging its own file answered {resp.status}, not 403")
        assert file_id in list_ids(client, SEAT, place="trash")


    def test_rename_keeps_the_grant(self):
        """Identity is the file-id (§3.3): a rename after granting must not
        break the holder's road to the file."""
        store, client = self.store, self.client
        _, outcomes = upload(client, ASTA, "before.md", SAGA_BODY)
        file_id = outcomes[0].get("file_id") or outcomes[0].get("id")
        record_grant(store, ASTA, file_id, BIRK, Role.READER)

        assert_success(client.act("rename", ASTA, file_id=file_id,
                                  new_name="after.md", name="after.md"))
        shared = file_entries(client.get(
            "/api/files", account=BIRK, params={"place": "shared"}))
        entry = find_entry(shared, file_id)
        assert entry is not None, "the grant broke when the file was renamed"
        assert entry_name(entry) == "after.md"


    def test_agent_grantor_kind_mark(self):
        """Agent holders and grantors are first-class (§7.1): when an agent
        seat grants a file, the human holder's Shared place marks the
        grantor as an agent, in words."""
        store, client = self.store, self.client
        _, outcomes = upload(client, SEAT, "seat-saga.md", SAGA_BODY)
        file_id = outcomes[0].get("file_id") or outcomes[0].get("id")
        record_grant(store, SEAT, file_id, BIRK, Role.READER)

        shared = file_entries(client.get(
            "/api/files", account=BIRK, params={"place": "shared"}))
        assert find_entry(shared, file_id) is not None

        page = client.get("/", account=BIRK, params={"place": "shared"})
        assert_success(page, "Birk's shared hall page (agent grantor)")
        assert_kind_mark_near(page.text, SEAT.name, "agent")


    def test_star_and_unstar(self):
        """The ᚦ-stone (§3.2): starring moves a file into the Starred place
        without moving it out of the hall; unstarring takes it back out."""
        store, client = self.store, self.client
        _, outcomes = upload(client, ASTA, "star-me.md", SAGA_BODY)
        file_id = outcomes[0].get("file_id") or outcomes[0].get("id")

        assert file_id not in list_ids(client, ASTA, place="starred")
        assert_success(client.act("star", ASTA, file_id=file_id))
        assert file_id in list_ids(client, ASTA, place="starred")
        assert file_id in list_ids(client, ASTA), (
            "a starred file left the hall — the star is a mark, not a move")
        assert_success(client.act("unstar", ASTA, file_id=file_id))
        assert file_id not in list_ids(client, ASTA, place="starred")


    def test_make_a_copy_act(self):
        """Make a copy (§5.2 ⋮ menu): a new file-id is born, holding the
        same true bytes; the original stands untouched."""
        store, client = self.store, self.client
        _, outcomes = upload(client, ASTA, "original.md", SAGA_BODY)
        file_id = outcomes[0].get("file_id") or outcomes[0].get("id")

        assert_success(client.act("copy", ASTA, file_id=file_id))
        ids = list_ids(client, ASTA)
        new_ids = [i for i in ids if i != file_id]
        assert len(new_ids) == 1, f"expected exactly one new file, got {ids!r}"

        resp = client.get(f"/file/{new_ids[0]}/copy", account=ASTA)
        assert_success(resp, "take a copy of the copy")
        assert resp.body == SAGA_BODY
        resp = client.get(f"/file/{file_id}/copy", account=ASTA)
        assert resp.body == SAGA_BODY, "the original changed when copied"


    def test_bulk_copies_zip_holds_true_bytes(self):
        """Bulk copies (§5.2, Feature 8): the .zip from /bulk/copies holds
        the file's true bytes, not a rendering of them."""
        store, client = self.store, self.client
        _, outcomes = upload(client, ASTA, "bulk-me.md", SAGA_BODY)
        file_id = outcomes[0].get("file_id") or outcomes[0].get("id")

        resp = client.get("/bulk/copies", account=ASTA,
                          params={"file_id": file_id})
        assert_success(resp, "bulk copies")
        assert resp.body[:2] == b"PK", "bulk copies did not answer with a zip"
        with zipfile.ZipFile(io.BytesIO(resp.body)) as zf:
            payloads = [zf.read(name) for name in zf.namelist()]
        assert SAGA_BODY in payloads, (
            f"no member of the bulk zip holds the true bytes: "
            f"{[len(p) for p in payloads]}")
