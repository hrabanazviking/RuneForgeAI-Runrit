"""WS-2 Slice A — the Store: identity, shelves, rename, trash."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from runrit.errors import FileNotInStore, PathOutsideStore, ShelfTooDeep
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


def test_restore_refused_when_path_taken_by_newer_file(store):
    old = store.create("Saga/chapter-1.md", b"old words")
    store.trash(old.file_id)
    newer = store.create("Saga/chapter-1.md", b"new words")
    with pytest.raises(FileNotInStore):
        store.restore_from_trash(old.file_id)
    # The newer file is untouched and still the one living record there;
    # the old file rests in Trash, whole. Two living ids can never
    # point at one path.
    assert store.read(newer.file_id) == b"new words"
    assert store.find_by_path("Saga/chapter-1.md").file_id == newer.file_id
    living = [r for r in store.list_files()
              if r.relpath == "Saga/chapter-1.md"]
    assert [r.file_id for r in living] == [newer.file_id]
    assert store.get(old.file_id).trashed_at is not None
    assert store.read(old.file_id) == b"old words"


def test_restore_works_once_the_blocker_moves_aside(store):
    old = store.create("note.md", b"old")
    store.trash(old.file_id)
    newer = store.create("note.md", b"new")
    with pytest.raises(FileNotInStore):
        store.restore_from_trash(old.file_id)
    store.rename(newer.file_id, "note-moved.md")
    back = store.restore_from_trash(old.file_id)
    assert back.trashed_at is None
    assert store.read(old.file_id) == b"old"
    assert store.find_by_path("note.md").file_id == old.file_id
    assert store.read(newer.file_id) == b"new"


def test_restore_refused_when_unregistered_file_lies_at_path(store, tmp_path):
    old = store.create("loose.md", b"registered")
    store.trash(old.file_id)
    lying = tmp_path / "store" / "loose.md"
    lying.write_bytes(b"unregistered")
    with pytest.raises(FileNotInStore):
        store.restore_from_trash(old.file_id)
    assert lying.read_bytes() == b"unregistered"
    assert store.get(old.file_id).trashed_at is not None
    assert store.read(old.file_id) == b"registered"


def test_restore_dangling_symlink_is_a_conflict(store, tmp_path):
    old = store.create("note.md", b"old")
    store.trash(old.file_id)
    dest = tmp_path / "store" / "note.md"
    try:
        dest.symlink_to("missing-target")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    with pytest.raises(FileNotInStore):
        store.restore_from_trash(old.file_id)
    assert dest.is_symlink()
    assert os.readlink(dest) == "missing-target"
    assert store.get(old.file_id).trashed_at is not None
    assert store.read(old.file_id) == b"old"


def _patch_restore_publish(monkeypatch, store, record, effect):
    """Intercept the filesystem operation, not the preliminary path check.

    Covers the historical replace path and the new no-replace primitive,
    without intercepting unrelated registry writes.
    """
    trash_path = store.abspath(record)
    dest = os.path.join(store.data_root, record.relpath)

    def intercept(real):
        def wrapped(src, dst, *args, **kwargs):
            if os.fspath(src) == trash_path and os.fspath(dst) == dest:
                effect()
            return real(src, dst, *args, **kwargs)
        return wrapped

    monkeypatch.setattr(os, "replace", intercept(os.replace))
    monkeypatch.setattr(os, "link", intercept(os.link))


def test_restore_late_arrival_is_never_overwritten(store, tmp_path, monkeypatch):
    old = store.create("note.md", b"old")
    store.trash(old.file_id)
    dest = tmp_path / "store" / "note.md"
    _patch_restore_publish(monkeypatch, store, old,
                           lambda: dest.write_bytes(b"late arrival"))
    with pytest.raises(FileNotInStore):
        store.restore_from_trash(old.file_id)
    assert dest.read_bytes() == b"late arrival"
    assert store.get(old.file_id).trashed_at is not None
    assert store.read(old.file_id) == b"old"


def test_restore_publication_failure_does_not_change_record(store, tmp_path,
                                                             monkeypatch):
    old = store.create("note.md", b"old")
    store.trash(old.file_id)
    before = old.as_dict()
    def fail():
        raise OSError("publication unavailable")
    _patch_restore_publish(monkeypatch, store, old, fail)
    with pytest.raises(OSError, match="publication unavailable"):
        store.restore_from_trash(old.file_id)
    assert not (tmp_path / "store" / "note.md").exists()
    assert store.get(old.file_id).as_dict() == before
    assert store.read(old.file_id) == b"old"
    reopened = Store(store.data_root)
    assert reopened.get(old.file_id).as_dict() == before
    assert reopened.read(old.file_id) == b"old"
    assert store.available()


def test_restore_persists_and_is_idempotent(store):
    old = store.create("Shelf/note.md", b"old")
    store.trash(old.file_id)
    trash_path = store.abspath(old)
    result = store.restore_from_trash(old.file_id)
    assert result.file_id == old.file_id
    assert result.trashed_at is None and result.trash_name == ""
    assert not os.path.lexists(trash_path)
    reopened = Store(store.data_root)
    assert reopened.get(old.file_id).trashed_at is None
    assert reopened.read(old.file_id) == b"old"
    assert reopened.restore_from_trash(old.file_id).file_id == old.file_id


def _assert_writes_blocked(store, old, other):
    # Guard *before* any registry mutation or file write. The failure
    # state is global to this Store, not just the restored file.
    operations = [
        lambda: store.create("new.md", b"new"),
        lambda: store.register_existing("unregistered.md"),
        lambda: store.rename(other.file_id, "renamed.md"),
        lambda: store.write(other.file_id, b"overwrite"),
        lambda: store.trash(other.file_id),
        lambda: store.purge_trashed(old.file_id),
        lambda: store.restore_from_trash(old.file_id),
    ]
    assert not store.available()
    for operation in operations:
        with pytest.raises(RuntimeError, match="reconcile"):
            operation()
    assert store.read(other.file_id) == b"other"
    assert store.get(other.file_id).relpath == "other.md"
    assert store.get(other.file_id).trashed_at is None
    assert not os.path.lexists(os.path.join(store.data_root, "new.md"))
    assert not os.path.lexists(os.path.join(store.data_root, "renamed.md"))


@pytest.mark.parametrize("after_persist", [False, True])
def test_restore_registry_failure_keeps_both_names_and_blocks_writes(
        store, tmp_path, monkeypatch, after_persist):
    old = store.create("note.md", b"old")
    other = store.create("other.md", b"other")
    store.trash(old.file_id)
    before = old.as_dict()
    trash_path = store.abspath(old)
    dest = tmp_path / "store" / "note.md"
    real_save = store._save_registry
    def fail():
        if after_persist:
            real_save()
        raise OSError("injected registry failure")
    monkeypatch.setattr(store, "_save_registry", fail)
    with pytest.raises(RuntimeError, match="Stop using this Store"):
        store.restore_from_trash(old.file_id)
    assert store.get(old.file_id).as_dict() == before
    assert dest.read_bytes() == b"old"
    with open(trash_path, "rb") as f:
        assert f.read() == b"old"
    assert os.path.samefile(dest, trash_path)
    # Prove both outcomes rather than claim a rollback on every exception.
    reopened = Store(store.data_root)
    if after_persist:
        assert reopened.get(old.file_id).trashed_at is None
    else:
        assert reopened.get(old.file_id).as_dict() == before
    assert reopened.read(old.file_id) == b"old"
    _assert_writes_blocked(store, old, other)
    assert os.path.samefile(dest, trash_path)


def test_restore_unlink_failure_keeps_living_file(store, monkeypatch):
    old = store.create("note.md", b"old")
    other = store.create("other.md", b"other")
    store.trash(old.file_id)
    trash_path = store.abspath(old)
    real_unlink = os.unlink
    def fail_trash(path, *args, **kwargs):
        if os.fspath(path) == trash_path:
            raise OSError("injected cleanup failure")
        return real_unlink(path, *args, **kwargs)
    monkeypatch.setattr(os, "unlink", fail_trash)
    with pytest.raises(RuntimeError, match="Restore was registered"):
        store.restore_from_trash(old.file_id)
    assert store.get(old.file_id).trashed_at is None
    assert store.get(old.file_id).trash_name == ""
    reopened = Store(store.data_root)
    assert reopened.get(old.file_id).trashed_at is None
    assert reopened.read(old.file_id) == b"old"
    with open(trash_path, "rb") as f:
        assert f.read() == b"old"
    _assert_writes_blocked(store, old, other)
    assert os.path.samefile(store.abspath(old), trash_path)


@pytest.mark.parametrize("after_persist", [False, True])
def test_hall_restore_reports_recovery_not_an_unchanged_failure(
        store, monkeypatch, after_persist):
    from runrit.hall.app import make_app
    from runrit.hall.real_store import RealStore, ws1_to_hall
    from walkkit import Client

    hall = RealStore(store.data_root, store=store)
    account = ws1_to_hall(hall.account_store.founding("owner", "first-pw-123"))
    old = store.create("note.md", b"old", owner=account.id)
    store.trash(old.file_id)
    trash_path = store.abspath(old)
    real_save = store._save_registry
    def fail():
        if after_persist:
            real_save()
        raise OSError("injected registry failure")
    monkeypatch.setattr(store, "_save_registry", fail)
    client = Client(make_app(hall, lambda environ: account))
    response = client.act("restore", account, file_id=old.file_id)
    assert response.status == 503
    assert "both paths" in response.text
    assert "reconcile" in response.text
    assert os.path.exists(trash_path)
    assert not store.available()


def test_hall_restore_conflict_reports_the_occupied_path(store, tmp_path):
    from runrit.hall.app import make_app
    from runrit.hall.real_store import RealStore, ws1_to_hall
    from walkkit import Client

    hall = RealStore(store.data_root, store=store)
    account = ws1_to_hall(hall.account_store.founding("owner", "first-pw-123"))
    old = store.create("note.md", b"old", owner=account.id)
    store.trash(old.file_id)
    dest = tmp_path / "store" / "note.md"
    dest.write_bytes(b"occupied")
    client = Client(make_app(hall, lambda environ: account))
    response = client.act("restore", account, file_id=old.file_id)
    assert response.status == 409
    assert "already lies" in response.text
    assert dest.read_bytes() == b"occupied"
    assert store.read(old.file_id) == b"old"
