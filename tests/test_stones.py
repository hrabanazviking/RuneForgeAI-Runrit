"""WS-2 Slice A — the Stone Row: cutting, the fold rule, additive restore."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from runrit.store import Carver, Store
from runrit.stones import StoneStore

HUMAN = Carver("volmarr", "human")
AGENT = Carver("muninn", "agent")


@pytest.fixture()
def pair(tmp_path):
    store = Store(str(tmp_path / "store"))
    stones = StoneStore(store, fold_window=60.0)
    rec = store.create("saga.md", b"first words")
    stones.cut(rec.file_id, b"first words", HUMAN, fold=False)
    return store, stones, rec


def test_stones_are_immutable_and_attributed(pair):
    store, stones, rec = pair
    s = stones.cut(rec.file_id, b"second words here", AGENT, fold=False)
    assert stones.read(rec.file_id, s.stone_id) == b"second words here"
    assert s.carver.kind == "agent" and s.carver.name == "muninn"
    row = stones.list_stones(rec.file_id)
    assert [x.stone_id for x in row] == ["s0001", "s0002"]
    assert stones.read(rec.file_id, "s0001") == b"first words"


def test_fold_rule_folds_a_breath(pair):
    store, stones, rec = pair
    a = stones.cut(rec.file_id, b"first words plus", HUMAN)
    b = stones.cut(rec.file_id, b"first words plus more", HUMAN)
    assert a.stone_id == b.stone_id == "s0001"  # folded into one stone
    assert b.span_seconds >= 0
    assert stones.read(rec.file_id, "s0001") == b"first words plus more"
    assert len(stones.list_stones(rec.file_id)) == 1


def test_fold_rule_respects_carver_and_time(pair):
    store, stones, rec = pair
    stones.cut(rec.file_id, b"first words plus", HUMAN)
    other = stones.cut(rec.file_id, b"agent words", AGENT)  # no fold across carvers
    assert other.stone_id == "s0002"
    old = stones.get(rec.file_id, "s0002")
    old.last_settle_at = time.time() - 3600  # an hour ago: outside the breath
    stones._save_card(old)
    later = stones.cut(rec.file_id, b"agent words again", AGENT)
    assert later.stone_id == "s0003"


def test_restore_is_additive(pair):
    store, stones, rec = pair
    stones.cut(rec.file_id, b"morning text", HUMAN, fold=False)
    store.write(rec.file_id, b"morning text")
    stones.cut(rec.file_id, b"evening text changed", HUMAN, fold=False)
    store.write(rec.file_id, b"evening text changed")
    before = len(stones.list_stones(rec.file_id))
    new_stone = stones.restore(rec.file_id, "s0002", HUMAN)
    assert store.read(rec.file_id) == b"morning text"
    row = stones.list_stones(rec.file_id)
    assert len(row) == before + 2  # Before-the-restore stone + the restore stone
    assert any(s.name == "Before the restore" for s in row)
    assert new_stone.note.startswith("Restored from s0002")
    # ...and the pre-restore stone itself restores: nothing was lost.
    guard = [s for s in row if s.name == "Before the restore"][0]
    stones.restore(rec.file_id, guard.stone_id, HUMAN)
    assert store.read(rec.file_id) == b"evening text changed"


def test_word_delta_counts(pair):
    store, stones, rec = pair
    s = stones.cut(rec.file_id, b"first words and three more", HUMAN, fold=False)
    assert s.words_added == 3 and s.words_removed == 0
