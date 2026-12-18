"""WS-2 Slice B — the cache: instant serve, honest freshness (§8.2)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from runrit.cache import FileCache
from runrit.store import Carver, Store
from runrit.stones import StoneStore

HUMAN = Carver("volmarr", "human")
OTHER = Carver("saga", "human")


@pytest.fixture()
def world(tmp_path):
    store = Store(str(tmp_path / "store"))
    stones = StoneStore(store)
    cache = FileCache(str(tmp_path / "cache"))
    rec = store.create("saga.md", b"cached words")
    stones.cut(rec.file_id, b"cached words", HUMAN, fold=False)
    return store, stones, cache, rec


def test_second_load_serves_from_cache(world):
    store, stones, cache, rec = world
    first = cache.load(store, stones, rec.file_id)
    assert first.served_from_cache is False
    second = cache.load(store, stones, rec.file_id)
    assert second.served_from_cache is True
    assert second.content == b"cached words"


def test_freshness_sees_a_newer_carving(world):
    store, stones, cache, rec = world
    cache.load(store, stones, rec.file_id)
    assert cache.check_freshness(store, stones, rec.file_id).status == "current"
    store.write(rec.file_id, b"newer words")
    stones.cut(rec.file_id, b"newer words", OTHER, fold=False)
    fresh = cache.check_freshness(store, stones, rec.file_id)
    assert fresh.status == "store_newer"
    adopted = cache.refresh(store, stones, rec.file_id)
    assert adopted.content == b"newer words"


def test_background_check_reports_newer(world):
    store, stones, cache, rec = world
    cache.load(store, stones, rec.file_id)
    seen = []
    stop = cache.background_check(store, stones, rec.file_id, seen.append,
                                  interval=0.05)
    store.write(rec.file_id, b"behind your back")
    stones.cut(rec.file_id, b"behind your back", OTHER, fold=False)
    import time
    deadline = time.time() + 5
    while not seen and time.time() < deadline:
        time.sleep(0.05)
    stop.set()
    assert seen and seen[0].status == "store_newer"


def test_torn_cache_entry_falls_back_to_store(world, tmp_path):
    store, stones, cache, rec = world
    cache.load(store, stones, rec.file_id)
    (tmp_path / "cache" / (rec.file_id + ".cache")).write_bytes(b"torn")
    entry = cache.load(store, stones, rec.file_id)
    assert entry.content == b"cached words"  # the Store is truth
