"""THE ACCEPTANCE BATTERY - WS-9, the Agent Web (FEATURE-MAP WS-9).

The gate proof, verbatim from FEATURE-MAP.md WS-9 acceptance:

    "an agent - a real one, given a seat and a rune - lists, reads,
    carves with a precondition, is refused kindly when its base stone
    is stale, re-bases, carves, shares within its powers, and restores
    a stone; every deed appears in the Stone Row and the seat's ledger
    under its own name. No step touches the human web."

This battery boots the REAL token door (server.make_server, ephemeral
loopback port, its own thread) over the REAL modules (FixtureStore,
SeatRegistry, RuneRegistry, DeedLedger, AgentWeb) and drives the whole
walk ONLY through AgentClient over HTTP. After the person's setup act,
no step calls the store or the operations directly: every assertion is
of observable behaviour - bytes, stone names, error codes, ledger
kinds - never of module internals.

Run it two ways:
    python3 -m unittest discover -s tests -t .   (as part of the suite)
    python3 tests/acceptance_agent_web.py        (the step transcript)

Pass-runes are cut at runtime by the keeper's act, held only in memory,
and never printed, logged, or written to any file.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone

# Standalone runner support: when this file is run as a script,
# sys.path holds the tests/ folder, not the repo root - put the
# root (this file's parent's parent) on it so runrit imports.
# Under unittest discovery the root is already present; the
# insert is then a harmless duplicate.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from runrit.agentweb import vocab
from runrit.agentweb.client import AgentClient, AgentClientError
from runrit.agentweb.fixture_store import FixtureStore
from runrit.agentweb.ledger import DeedLedger
from runrit.agentweb.ops import AgentWeb
from runrit.agentweb.runes import RuneRegistry
from runrit.agentweb.seats import SeatRegistry
from runrit.agentweb.server import make_server
from runrit.agentweb.store import Grant

NOW = datetime.now(timezone.utc).isoformat()

# Invented people of this walk (no real accounts, no real data).
OWNER_ID = "person-1"            # the human owner of the file
KEEPER_ID = "keeper-1"           # the person answerable for the seats
KEEPER_NAME = "Kari Keeper"
SEAT_A_NAME = "Gate Walker"
SEAT_B_NAME = "Quiet Reader"

SEEDED = b"# Gate Walk\n\nFirst words, carved by the owner's own hand.\n"
TEXT_1 = "# Gate Walk\n\nSecond words, carved by Gate Walker.\n"
TEXT_2 = "# Gate Walk\n\nThird words, carved after re-basing.\n"
FULL = (vocab.POWER_READ, vocab.POWER_CARVE, vocab.POWER_SHARE,
        vocab.POWER_RESTORE)


def require(condition, message):
    """One plain assertion, shared by the unittest and the transcript
    runner so both execute exactly the same proof."""
    if not condition:
        raise AssertionError(message)


def raw_get(base, path):
    """A bare urllib GET with no client and no rune - the probe used to
    prove the human web is not on this server at all."""
    req = urllib.request.Request(base + path, method="GET")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def run_walk():
    """Run the whole acceptance walk once; return the evidence lines."""
    evidence = []

    def step(n, claim):
        evidence.append(f"STEP {n} — {claim} — OK")

    # ================================================================
    # THE PERSON'S ACT (setup) - seats and runes are GIVEN, never
    # self-made (DESIGN 9.3, 10.5). Everything below this block is
    # setup by a person's hand; everything after it is the agent's
    # walk, driven only through AgentClient over HTTP.
    # ================================================================
    store = FixtureStore()
    seats = SeatRegistry()
    runes = RuneRegistry()
    ledger = DeedLedger()
    web = AgentWeb(store, seats, runes, ledger)

    # A human owner account creates a file in the Store.
    entry = store.create_file(OWNER_ID, vocab.KIND_HUMAN, "gate-walk.md",
                              "", "md", SEEDED, OWNER_ID, vocab.KIND_HUMAN)
    fid = entry.file_id

    # A keeper creates the two seats and cuts ONE pass-rune for each.
    seat_a = seats.create_seat(SEAT_A_NAME, KEEPER_ID, KEEPER_NAME,
                               reach=vocab.REACH_GRANTED, powers=FULL)
    seat_b = seats.create_seat(SEAT_B_NAME, KEEPER_ID, KEEPER_NAME,
                               reach=vocab.REACH_GRANTED,
                               powers=(vocab.POWER_READ,))
    _, rune_a = runes.issue(seat_a.seat_id, KEEPER_ID, NOW)
    _, rune_b = runes.issue(seat_b.seat_id, KEEPER_ID, NOW)

    # The owner grants seat A passage on the file. The grant is a
    # STEWARD grant, deliberately: sharing onward requires a file role
    # carrying the "share" power, and restoring requires "restore" -
    # per DESIGN 7.2 / vocab.ROLE_POWERS the rune-keeper role carries
    # only read+copy+carve, so a rune-keeper grant could not lawfully
    # share or restore. The design's roles are the law; the setup
    # follows them rather than bending ops to fit the script.
    store.add_grant(Grant(file_id=fid, holder_id=seat_a.seat_id,
                          holder_kind=vocab.KIND_AGENT,
                          role=vocab.ROLE_STEWARD,
                          granted_by=OWNER_ID, granted_at=NOW))

    # The REAL token door, on an ephemeral loopback port, in a thread.
    # access_log records (method, path) for every request it serves.
    access = []
    server = make_server("127.0.0.1", 0, web, seats, runes,
                         access_log=lambda m, p, s, seat: access.append((m, p)))
    base = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    client_a = AgentClient(base, rune_a)
    client_b = AgentClient(base, rune_b)
    try:
        # ============================================================
        # THE AGENT'S WALK - AgentClient over HTTP only from here.
        # ============================================================

        # -- STEP 1: the hall learned from the manifest alone --------
        manifest = client_a.manifest()
        ops_by_name = {op["name"]: op for op in manifest["operations"]}
        require("carve" in ops_by_name, "manifest names no carve operation")
        carve_op = json.dumps(ops_by_name["carve"])
        require("base_stone" in carve_op,
                "manifest carve operation does not name base_stone")
        require("stone_stale" in carve_op,
                "manifest carve operation does not name the stone_stale refusal")
        require("precondition" in carve_op.lower(),
                "manifest carve operation does not state the precondition law")
        step(1, "A learns the hall from the manifest alone; the carve "
                "operation and its precondition law are described there")

        # -- STEP 2: session, list, read ------------------------------
        session = client_a.session()
        require(session["seat"]["seat_id"] == seat_a.seat_id,
                "session opened under the wrong seat")
        require(session["seat"]["name"] == SEAT_A_NAME,
                "session does not carry the seat's own name")
        listed = client_a.list_files()
        require([f["file_id"] for f in listed["files"]] == [fid],
                "A's listing of the Store does not show exactly the seeded file")
        got = client_a.read_file(fid)
        require(got["content"] == SEEDED,
                "the bytes A read differ from the seeded text")
        stone1 = got["stone"]["stone_id"]
        require(stone1, "the read names no current stone")
        step(2, "A opens a session, lists the Store, sees the file, and "
                "reads it - the bytes are the seeded text and the "
                "current stone's name is captured")

        # -- STEP 3: carve with the precondition ----------------------
        carved = client_a.carve(fid, TEXT_1, base_stone=stone1)
        stone2 = carved["stone"]["stone_id"]
        require(stone2 != stone1, "the carve returned the base stone itself")
        require(client_a.read_file(fid)["content"] == TEXT_1.encode("utf-8"),
                "after the carve the file's content is not A's text")
        step(3, "A carves with the seen stone as base_stone - success; "
                "a new stone is cut and the file's content is A's text")

        # -- STEP 4: the stale base is refused kindly -----------------
        try:
            client_a.carve(fid, "clobber - these words must never land",
                           base_stone=stone1)
            require(False, "a carve on the stale base stone was accepted")
        except AgentClientError as e:
            require(e.status == 409, f"stale carve answered {e.status}, not 409")
            require(e.error["code"] == "stone_stale",
                    f"stale carve error code is {e.error['code']!r}, not stone_stale")
            require(stone2 in e.error["message"],
                    "the refusal does not name the current stone in its message")
            require(e.error.get("remedy") and stone2 in e.error["remedy"],
                    "the refusal carries no remedy naming the current stone")
        require(client_a.read_file(fid)["content"] == TEXT_1.encode("utf-8"),
                "the refused carve changed the file - it was clobbered")
        step(4, "A carves again on the now-stale base - refused kindly: "
                "409 stone_stale, the refusal names the current stone "
                "and its remedy, and a re-read proves nothing was overwritten")

        # -- STEP 5: re-read, re-base, carve ---------------------------
        current = client_a.read_file(fid)["stone"]["stone_id"]
        require(current == stone2, "the re-read names a different current stone")
        carved3 = client_a.carve(fid, TEXT_2, base_stone=current)
        stone3 = carved3["stone"]["stone_id"]
        require(stone3 not in (stone1, stone2), "the re-based carve cut no new stone")
        require(client_a.read_file(fid)["content"] == TEXT_2.encode("utf-8"),
                "after the re-based carve the content is not A's new text")
        step(5, "A re-reads, re-bases on the named current stone, and "
                "carves - success, a third stone")

        # -- STEP 6: share within its powers; B can now read ----------
        shared = client_a.share(fid, seat_b.seat_id, vocab.KIND_AGENT,
                                vocab.ROLE_READER)
        holders = {h["holder_id"]: h["role"] for h in shared["holders"]}
        require(holders.get(seat_b.seat_id) == vocab.ROLE_READER,
                "the share did not land: B is not a reader holder")
        client_b.session()
        require(client_b.read_file(fid)["content"] == TEXT_2.encode("utf-8"),
                "B cannot read the file A shared to it")
        step(6, "A shares the file to seat B at role reader, within "
                "A's powers - and B's own client can now read it")

        # -- STEP 7: the boundary - B's refusals -----------------------
        try:
            client_b.share(fid, seat_a.seat_id, vocab.KIND_AGENT, vocab.ROLE_READER)
            require(False, "read-only seat B was allowed to share onward")
        except AgentClientError as e:
            require(e.error["code"] == "scope_denied",
                    f"B's share refusal code is {e.error['code']!r}, not scope_denied")
            require(KEEPER_NAME in (e.error.get("remedy") or ""),
                    "B's share refusal remedy does not name B's keeper")
        try:
            client_b.carve(fid, "Quiet Reader was here", base_stone=stone3)
            require(False, "read-only seat B was allowed to carve")
        except AgentClientError as e:
            require(e.error["code"] == "scope_denied",
                    f"B's carve refusal code is {e.error['code']!r}, not scope_denied")
            require(KEEPER_NAME in (e.error.get("remedy") or ""),
                    "B's carve refusal remedy does not name B's keeper")
        require(client_a.read_file(fid)["content"] == TEXT_2.encode("utf-8"),
                "B's refused attempts changed the file")
        step(7, "B, read-only, attempts to share onward and to carve - "
                "both refused scope_denied, each remedy naming B's "
                "keeper; the boundary of 'within its powers' is proven")

        # -- STEP 8: restore, and the Stone Row tells the whole truth --
        restored = client_a.restore_stone(fid, stone1)
        require(restored["stone"]["stone_id"] not in (stone1, stone2, stone3),
                "the restore cut no new stone - restore must be additive")
        require(client_a.read_file(fid)["content"] == SEEDED,
                "after the restore the living content is not the seeded text")
        stones = client_a.list_stones(fid)["stones"]
        ids = [s["stone_id"] for s in stones]
        # 1 original + 2 carves + 2 restore stones (the pre-restore
        # stone and the restore stone itself, DESIGN 8.4 additive).
        require(len(stones) == 5, f"the Stone Row holds {len(stones)} stones, not 5")
        for expected in (stone1, stone2, stone3):
            require(expected in ids, f"stone {expected} is missing from the Stone Row")
        require(all(s["carver_id"] for s in stones),
                "an anonymous stone stands in the Stone Row")
        original = [s for s in stones if s["stone_id"] == stone1][0]
        require(original["carver_id"] == OWNER_ID
                and original["carver_kind"] == vocab.KIND_HUMAN,
                "the original stone is not carved under the owner's name")
        for s in stones:
            if s["stone_id"] == stone1:
                continue
            require(s["carver_id"] == seat_a.seat_id
                    and s["carver_kind"] == vocab.KIND_AGENT,
                    "a stone after the original is not carved under A's seat")
        require(any(s["note"] == f"restore of {stone1}" for s in stones),
                "no stone in the Row names itself the restore of the first stone")
        step(8, "A restores the first stone - the living content is the "
                "seeded text again, and the Stone Row shows the whole "
                "truth: the owner's original, A's carves and restore "
                "stones, every carver named, none anonymous")

        # -- STEP 9: the seat's ledger, under its own name -------------
        deeds = client_a.ledger(limit=100)["deeds"]
        require(deeds, "A's ledger is empty")
        require(all(d["seat_id"] == seat_a.seat_id for d in deeds),
                "a deed in A's ledger belongs to another seat")
        require(all(d["seat_name"] == SEAT_A_NAME for d in deeds),
                "a deed in A's ledger is not under A's own name")
        kinds = {d["kind"] for d in deeds}
        for expected in (vocab.DEED_SESSION, vocab.DEED_LIST, vocab.DEED_READ,
                         vocab.DEED_CARVE, vocab.DEED_CARVE_REFUSED,
                         vocab.DEED_SHARE, vocab.DEED_RESTORE):
            require(expected in kinds, f"A's ledger holds no {expected!r} deed")
        step(9, "A's ledger shows the deeds under A's own name - "
                "session, list, read, carve, carve-refused, share and "
                "restore kinds all present, every deed A's")

        # -- STEP 10: no step touches the human web --------------------
        # The walk's access log is judged BEFORE the probes below:
        # the probes deliberately knock on human doors to prove they
        # are absent; they are the test, not part of the walk.
        require(access, "the token door recorded no requests for the walk")
        require(all(path.startswith("/agent/") for _, path in access),
                "the walk touched a non-/agent/ path: "
                + repr([p for _, p in access if not p.startswith("/agent/")]))
        for path in ("/", "/login", f"/file/{fid}"):
            status, body = raw_get(base, path)
            require(status == 404, f"GET {path} answered {status}, not 404")
            require(body["error"]["code"] == "not_found",
                    f"GET {path} is not the fixed 404 shape")
            require("/agent/manifest" in (body["error"].get("remedy") or ""),
                    f"GET {path} 404 does not point at the agent manifest")
        step(10, "No step touches the human web - every path the walk "
                 "used starts with /agent/, and raw GETs to /, /login "
                 "and /file/<id> all answer the fixed 404 shape")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    return evidence


class TestAgentWebAcceptance(unittest.TestCase):
    """The WS-9 gate proof, as a member of the suite."""

    def test_the_acceptance_walk(self):
        evidence = run_walk()
        self.assertEqual(len(evidence), 10)


if __name__ == "__main__":
    lines = run_walk()
    for line in lines:
        print(line)
    print("PASS - the WS-9 acceptance battery: an agent, given a seat "
          "and a rune, walked the whole hall and every deed stands "
          "under its own name.")
