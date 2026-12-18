"""WS-2 Slice B — the Carving: debounce settle, stones, the word, §10.4."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from runrit.cache import FileCache
from runrit.carve import CarveSession, CarveState, carve_with_precondition
from runrit.errors import TwoCarvers
from runrit.store import Carver, Store, content_hash
from runrit.stones import StoneStore

HUMAN = Carver("volmarr", "human")
AGENT = Carver("muninn", "agent")


@pytest.fixture()
def world(tmp_path):
    store = Store(str(tmp_path / "store"))
    stones = StoneStore(store)
    cache = FileCache(str(tmp_path / "cache"))
    rec = store.create("saga.md", b"first words")
    return store, stones, cache, rec


def open_session(world, carver=HUMAN):
    store, stones, cache, rec = world
    return CarveSession(store, stones, cache, rec.file_id, carver, debounce=0.05)


def test_settle_writes_back_and_cuts_a_stone(world):
    store, stones, cache, rec = world
    s = open_session(world)
    s.set_content(b"first words, carved deeper")
    assert s.state is CarveState.DIRTY_WAITING
    assert s.word == "Carving soon…"
    time.sleep(0.4)
    assert s.state is CarveState.SETTLED
    assert s.word.startswith("Carved ᛫")
    assert store.read(rec.file_id) == b"first words, carved deeper"
    assert stones.latest(rec.file_id).sha256 == content_hash(b"first words, carved deeper")
    s.close()


def test_open_adopts_a_newer_carving_with_notice(world):
    store, stones, cache, rec = world
    s1 = open_session(world)
    s1.close()
    store.write(rec.file_id, b"someone carved")
    stones.cut(rec.file_id, b"someone carved", AGENT, fold=False)
    s2 = open_session(world)
    assert s2.content == b"someone carved"
    assert "newer carving was waiting" in s2.notice
    s2.close()


def test_preconditioned_agent_carve(world):
    store, stones, cache, rec = world
    s = open_session(world)
    s.close()
    base = stones.latest(rec.file_id)
    stone = carve_with_precondition(store, stones, rec.file_id,
                                    b"agent words", AGENT,
                                    base_stone_id=base.stone_id)
    assert store.read(rec.file_id) == b"agent words"
    assert stone.carver.kind == "agent"
    with pytest.raises(TwoCarvers) as caught:
        carve_with_precondition(store, stones, rec.file_id, b"stale words",
                                AGENT, base_stone_id=base.stone_id)
    assert caught.value.current_stone_id == stone.stone_id
    assert store.read(rec.file_id) == b"agent words"  # refused, not applied
    forced = carve_with_precondition(store, stones, rec.file_id,
                                     b"unconditional", AGENT,
                                     base_stone_id=base.stone_id,
                                     unconditional=True)
    assert forced.displaced_stone_id == stone.stone_id
    assert store.read(rec.file_id) == b"unconditional"
