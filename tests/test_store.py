"""WS-2 Slice A — the Store: identity, shelves, rename, trash."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from runrit.errors import PathOutsideStore, ShelfTooDeep
from runrit.store import Store, content_hash


@pytest.fixture()
def store(tmp_path):
    return Store(str(tmp_path / "store"))


def test_create_read_roundtrip(store):
    rec = store.create("Saga/chapter-1.md", b"# One\n", owner="volmarr")
    assert rec.file_id.startswith("f_")
    assert store.read(rec.file_id) == b"# One\n"
    data, h = store.read_with_hash(rec.file_id)
    assert h == content_hash(b"# One\n")


def test_registry_survives_reopen(store, tmp_path):
    rec = store.create("notes.md", b"x")
    again = Store(str(tmp_path / "store"))
    assert again.get(rec.file_id).relpath == "notes.md"
    assert again.read(rec.file_id) == b"x"


def test_shelves_one_level_only(store):
    with pytest.raises(ShelfTooDeep):
        store.create("a/b/c.md", b"x")
    store.create("a/b.md", b"x")  # one shelf is fine


def test_paths_cannot_escape(store):
    with pytest.raises(PathOutsideStore):
        store.create("../outside.md", b"x")
    with pytest.raises(PathOutsideStore):
        store.create(".runrit/registry.json", b"x")


def test_rename_keeps_identity(store):
    rec = store.create("old.md", b"body")
    moved = store.rename(rec.file_id, "Shelf/new.md")
    assert moved.file_id == rec.file_id
    assert store.read(rec.file_id) == b"body"
    assert store.find_by_path("Shelf/new.md").file_id == rec.file_id
    assert store.find_by_path("old.md") is None


def test_trash_is_soft_and_restorable(store):
    rec = store.create("pic.md", b"words")
    store.trash(rec.file_id)
    assert store.list_files() == []
    assert store.read(rec.file_id) == b"words"  # still readable in Trash
    store.restore_from_trash(rec.file_id)
    assert [r.file_id for r in store.list_files()] == [rec.file_id]
    assert store.read(rec.file_id) == b"words"


def test_register_existing(store, tmp_path):
    p = tmp_path / "store" / "loose.md"
    p.write_bytes(b"already here")
    rec = store.register_existing("loose.md")
    assert store.read(rec.file_id) == b"already here"
    assert store.register_existing("loose.md").file_id == rec.file_id
