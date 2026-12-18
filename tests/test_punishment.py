"""WS-2 acceptance — the punishment tests (FEATURE-MAP WS-2) and the
byte-fidelity test (Feature 3). In every case: no word lost, no silent
overwrite, the Stone Row tells the whole truth."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

import runrit.store as store_mod
from runrit.cache import FileCache
from runrit.carve import CarveSession, CarveState
from runrit.store import Carver, Store, content_hash
from runrit.stones import StoneStore

HUMAN = Carver("volmarr", "human")
OTHER = Carver("saga", "human")
REPO = os.path.join(os.path.dirname(__file__), "..")


def make_world(tmp_path, name="store"):
    store = Store(str(tmp_path / name))
    stones = StoneStore(store)
    cache = FileCache(str(tmp_path / ("cache-" + name)))
    rec = store.create("saga.md", b"first words")
    return store, stones, cache, rec


def wait_state(session, wanted, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if session.state is wanted:
            return True
        time.sleep(0.05)
    return session.state is wanted


# 1. Kill the connection mid-carve -------------------------------------------
def test_connection_killed_mid_carve(tmp_path):
    store, stones, cache, rec = make_world(tmp_path)
    s = CarveSession(store, stones, cache, rec.file_id, HUMAN, debounce=0.05)
    root = str(tmp_path / "store")
    os.rename(root, root + "-gone")          # the drive falls away mid-carve
    s.set_content(b"words carved in the dark")
    assert wait_state(s, CarveState.HELD)
    assert s.word.startswith("Held in cache")
    s.set_content(b"words carved in the dark, still writing")  # editing goes on
    os.rename(root + "-gone", root)          # the hall answers again
    assert s.retry() is CarveState.SETTLED
    assert store.read(rec.file_id) == b"words carved in the dark, still writing"
    assert stones.latest(rec.file_id).sha256 == content_hash(
        b"words carved in the dark, still writing")
    s.close()


# 2. Carve from two seats at once ----------------------------------------------
def test_two_seats_keep_mine(tmp_path):
    store, stones, cache_a, rec = make_world(tmp_path)
    cache_b = FileCache(str(tmp_path / "cache-b"))
    a = CarveSession(store, stones, cache_a, rec.file_id, HUMAN, debounce=0.05)
    b = CarveSession(store, stones, cache_b, rec.file_id, OTHER, debounce=0.05)
    a.set_content(b"A's carving")
    assert wait_state(a, CarveState.SETTLED)
    b.set_content(b"B's carving")
    assert wait_state(b, CarveState.TWO_CARVERS)
    assert store.read(rec.file_id) == b"A's carving"       # nothing overwritten
    assert b.conflict.their_content == b"A's carving"
    assert b.conflict.their_carver.name == "volmarr"
    b.keep_mine()
    assert store.read(rec.file_id) == b"B's carving"
    row = stones.list_stones(rec.file_id)
    contents = [stones.read(rec.file_id, s.stone_id) for s in row]
    assert b"A's carving" in contents and b"B's carving" in contents  # whole truth
    a.close(); b.close()


def test_two_seats_take_theirs_keeps_words(tmp_path):
    store, stones, cache_a, rec = make_world(tmp_path)
    cache_b = FileCache(str(tmp_path / "cache-b"))
    a = CarveSession(store, stones, cache_a, rec.file_id, HUMAN, debounce=0.05)
    b = CarveSession(store, stones, cache_b, rec.file_id, OTHER, debounce=0.05)
    a.set_content(b"A's carving")
    assert wait_state(a, CarveState.SETTLED)
    b.set_content(b"B's set-aside words")
    assert wait_state(b, CarveState.TWO_CARVERS)
    kept = b.take_theirs()  # keep_mine_as_stone defaults True — Law 3
    assert b.content == b"A's carving"
    assert store.read(rec.file_id) == b"A's carving"
    assert kept is not None
    assert stones.read(rec.file_id, kept.stone_id) == b"B's set-aside words"
    a.close(); b.close()


# 3. Crash the service mid-write -------------------------------------------------
_CHILD = r'''
import os, sys
sys.path.insert(0, sys.argv[1])
from runrit.cache import FileCache
from runrit.carve import CarveSession
from runrit.store import Carver, Store
from runrit.stones import StoneStore
store = Store(sys.argv[2]); stones = StoneStore(store)
cache = FileCache(sys.argv[3])
s = CarveSession(store, stones, cache, sys.argv[4], Carver("volmarr", "human"), debounce=30.0)
s.set_content(b"words from a dying process")
os._exit(1)  # the service dies before the debounce fires
'''


def test_crash_mid_write_loses_no_word(tmp_path):
    store, stones, cache, rec = make_world(tmp_path)
    child = tmp_path / "child.py"
    child.write_text(_CHILD)
    proc = subprocess.run(
        [sys.executable, str(child), REPO, str(tmp_path / "store"),
         str(tmp_path / "cache-store"), rec.file_id],
        capture_output=True, timeout=60)
    assert proc.returncode == 1
    assert store.read(rec.file_id) == b"first words"  # nothing half-written
    sessions = CarveSession.recover(store, stones, cache, HUMAN, debounce=0.05)
    assert len(sessions) == 1
    assert wait_state(sessions[0], CarveState.SETTLED)
    assert store.read(rec.file_id) == b"words from a dying process"
    assert stones.latest(rec.file_id).sha256 == content_hash(
        b"words from a dying process")
    sessions[0].close()


def test_failed_writeback_keeps_words_and_original(tmp_path, monkeypatch):
    store, stones, cache, rec = make_world(tmp_path)
    s = CarveSession(store, stones, cache, rec.file_id, HUMAN, debounce=0.05)
    real_atomic = store_mod.atomic_write
    calls = {"n": 0}

    def dying_write(path, data):
        calls["n"] += 1
        raise OSError("the drive stuttered")
    monkeypatch.setattr(store_mod, "atomic_write", dying_write)
    s.set_content(b"held words")
    assert wait_state(s, CarveState.FAILED)
    assert s.word.startswith("The carving failed")
    assert store.read(rec.file_id) == b"first words"  # original whole
    monkeypatch.setattr(store_mod, "atomic_write", real_atomic)
    assert s.retry() is CarveState.SETTLED
    assert store.read(rec.file_id) == b"held words"
    s.close()


# Feature 3 — byte fidelity --------------------------------------------------------
def test_open_and_touch_nothing_moves_no_hash(tmp_path):
    store, stones, cache, rec = make_world(tmp_path)
    s = CarveSession(store, stones, cache, rec.file_id, HUMAN, debounce=0.05)
    s.set_content(b"settled text")
    assert wait_state(s, CarveState.SETTLED)
    s.close()
    path = store.abspath(rec)
    before_hash = content_hash(store.read(rec.file_id))
    before_mtime = os.stat(path).st_mtime_ns
    before_stones = len(stones.list_stones(rec.file_id))
    s2 = CarveSession(store, stones, cache, rec.file_id, HUMAN, debounce=0.05)
    s2.close()
    assert content_hash(store.read(rec.file_id)) == before_hash
    assert os.stat(path).st_mtime_ns == before_mtime
    assert len(stones.list_stones(rec.file_id)) == before_stones
