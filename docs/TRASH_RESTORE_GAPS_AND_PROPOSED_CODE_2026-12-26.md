# Rúnrit Trash Restore: Fixed Behavior, Remaining Gaps, and Proposed Code

Reviewed 2026-12-26 against main commit `86f239dbe4a6f28f2e381f53e1a85bf0798f9a5b`. Author: Sága. This is a proposal for review, not an applied application patch.

## Fixed versus remaining

| Area | Already on main | Remaining gap and recommendation |
| --- | --- | --- |
| Ordinary newer registered document | Restore checks the registry and refuses the conflict. | Preserve this check. |
| Ordinary unregistered file | Restore checks `os.path.exists` and refuses. | Publish with atomic no-replace semantics; `exists` alone cannot guarantee safety. |
| Late arrival | Instance-local lock protects operations on that instance. | Another process or Store instance can create the destination between check and `os.replace`; the replacement can destroy it. Use atomic `os.link` and translate `FileExistsError`. |
| Dangling destination symlink | `exists` returns false. | Atomic creation refuses every existing destination directory entry, including a dangling symlink. |
| Failed move | The record is marked living before `os.replace` runs. | Keep trash fields unchanged until publication succeeds. |
| Registry or cleanup failure | No atomic transaction spans the file and registry. | Preserve both links on registry failure; report uncertain outcome and stop using that Store pending reconciliation. If unlink fails after successful registry save, report cleanup needed and retain the living file. |
| Tests | Existing tests cover ordinary registered/unregistered conflicts, retry and ordinary restore. | Add deterministic race, dangling symlink, publication and persistence failures, cleanup failure, reopen and idempotence tests below. |

Relevant code: [store at reviewed revision](https://github.com/hrabanazviking/RuneForgeAI-Runrit/blob/86f239dbe4a6f28f2e381f53e1a85bf0798f9a5b/runrit/store.py), [existing tests](https://github.com/hrabanazviking/RuneForgeAI-Runrit/blob/86f239dbe4a6f28f2e381f53e1a85bf0798f9a5b/tests/test_store.py), and [earlier review](https://github.com/hrabanazviking/RuneForgeAI-Runrit/blob/86f239dbe4a6f28f2e381f53e1a85bf0798f9a5b/docs/TRASH_RESTORE_CONFLICT_REVIEW_2026-12-26.md).

## Recommended replacement

Replace only `Store.restore_from_trash` in `runrit/store.py` with the following. It uses the existing imports and error class. The check and link run while the existing instance lock is held. A hard link must be supported and source and destination must be on the same filesystem. Other errors propagate; there is deliberately no overwrite-capable fallback.

```python
    def restore_from_trash(self, file_id: str) -> FileRecord:
        """Restore without replacing an existing directory entry.

        Requires hard-link support on the same filesystem. Fail closed when
        unavailable. A failed registry save needs manual reconciliation.
        """
        with self._lock:
            record = self.get(file_id)
            if record.trashed_at is None:
                return record

            other = self.find_by_path(record.relpath)
            if other is not None and other.file_id != file_id:
                raise FileNotInStore(
                    "Another file now lives at that path.",
                    remedy="Rename or move the file now living there, "
                           "then restore from Trash again.")

            src = self.abspath(record)
            dst = os.path.join(self.data_root, *record.relpath.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                os.link(src, dst, follow_symlinks=False)
            except FileExistsError as exc:
                raise FileNotInStore(
                    "A file already lies at that path.",
                    remedy="Move the file lying there aside, "
                           "then restore from Trash again.") from exc

            _fsync_dir(os.path.dirname(dst))
            old_trashed_at, old_trash_name = record.trashed_at, record.trash_name
            record.trashed_at, record.trash_name = None, ""
            try:
                self._save_registry()
            except Exception as exc:
                record.trashed_at, record.trash_name = old_trashed_at, old_trash_name
                raise RuntimeError(
                    "Restore registry save failed; both paths were kept. "
                    "Stop using this Store and reconcile its on-disk registry "
                    "and files before retrying."
                ) from exc

            try:
                os.unlink(src)
            except OSError as exc:
                raise RuntimeError(
                    "Restore was registered, but the Trash link could not "
                    "be removed; the living file is intact. Reconcile the "
                    "leftover Trash link before retrying cleanup."
                ) from exc
            _fsync_dir(os.path.dirname(src))
            return record
```

A successful hard link creates the destination atomically only if its name is free. The Trash and living names temporarily refer to the **same inode**, so the second name is not an independent backup. The registry is saved before removing the Trash name. If the save raises, the on-disk outcome might be uncertain; the exception instructs the operator to stop using the instance and reconcile. In-memory fields are restored, but this is not proof the disk registry rolled back. The code reports a cleanup failure after the registry is already living; callers must not describe that result as an untouched Trash restore.

## Important boundaries and recovery

- This closes the destination overwrite race for this restore operation when the hard-link primitive works. It does not synchronize other Store instances or external filesystem actors, and does not fix create/rename races, parent symlink swaps, malicious source substitution, or broader registry lost updates.
- Do not delete either name after a registry error. Stop writers; inspect the registry and both paths, compare inode identities and contents, back up data, then reconcile manually. Do not rely on a retry while the destination remains occupied.
- A crash between link, registry persistence, and unlink may leave extra names or an inconsistent registry. Automatic crash recovery needs a separate journal or recovery protocol. The existing `_fsync_dir` ignores failures, so this code does not promise durable commit under power loss.
- Symlink sources and untrusted directory changes are outside this patch's threat model. Confirm managed trash entries are regular files and directory ownership is trusted before deployment.
- Filesystems without hard links, cross-filesystem paths, and restrictive permissions fail closed. Test every supported target. An independent portability design is required if those configurations must restore.
- Full safety from a stale Store instance after an uncertain save would require an instance-wide faulted/read-only state; this small proposal requires callers and operators to honor the stop-and-reconcile error.

## Proposed regression tests

Append to `tests/test_store.py` while retaining its existing tests:

```python
# Append to tests/test_store.py after the existing tests.
# Existing imports already provide os, pytest, FileNotInStore and Store.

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


def test_restore_late_arrival_is_never_overwritten(store, tmp_path, monkeypatch):
    old = store.create("note.md", b"old")
    store.trash(old.file_id)
    dest = tmp_path / "store" / "note.md"
    real_link = os.link

    def arrive_first(src, dst, **kwargs):
        dest.write_bytes(b"late arrival")
        return real_link(src, dst, **kwargs)

    monkeypatch.setattr(os, "link", arrive_first)
    with pytest.raises(FileNotInStore):
        store.restore_from_trash(old.file_id)
    assert dest.read_bytes() == b"late arrival"
    assert store.get(old.file_id).trashed_at is not None
    assert store.read(old.file_id) == b"old"


def test_restore_link_failure_does_not_change_record(store, tmp_path, monkeypatch):
    old = store.create("note.md", b"old")
    store.trash(old.file_id)
    def fail(*args, **kwargs):
        raise OSError("hard links unavailable")
    monkeypatch.setattr(os, "link", fail)
    with pytest.raises(OSError, match="hard links unavailable"):
        store.restore_from_trash(old.file_id)
    assert not (tmp_path / "store" / "note.md").exists()
    assert store.get(old.file_id).trashed_at is not None
    assert store.read(old.file_id) == b"old"
    reopened = Store(store.data_root)
    assert reopened.get(old.file_id).trashed_at is not None
    assert reopened.read(old.file_id) == b"old"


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


def test_restore_registry_failure_keeps_both_names(store, tmp_path, monkeypatch):
    old = store.create("note.md", b"old")
    store.trash(old.file_id)
    trash_path = store.abspath(old)
    def fail():
        raise OSError("injected before registry replacement")
    monkeypatch.setattr(store, "_save_registry", fail)
    with pytest.raises(RuntimeError, match="Stop using this Store"):
        store.restore_from_trash(old.file_id)
    assert store.get(old.file_id).trashed_at is not None
    assert (tmp_path / "store" / "note.md").read_bytes() == b"old"
    with open(trash_path, "rb") as f:
        assert f.read() == b"old"
    reopened = Store(store.data_root)
    assert reopened.get(old.file_id).trashed_at is not None
    assert reopened.read(old.file_id) == b"old"


def test_restore_unlink_failure_keeps_living_file(store, monkeypatch):
    old = store.create("note.md", b"old")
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
    reopened = Store(store.data_root)
    assert reopened.get(old.file_id).trashed_at is None
    assert reopened.read(old.file_id) == b"old"
    with open(trash_path, "rb") as f:
        assert f.read() == b"old"

```

## Verification and rollout

The recommended replacement was exercised in an **isolated scratch copy**, using Python's standard library, for dangling-symlink refusal, deterministic competing destination, normal restore/reopen, and pre-replacement registry failure; those four checks passed. The actual pytest suite and additional proposed tests have **not** run: pytest is not installed in the review environment. No application or test code was modified in the repository.

After approval to implement, apply this code and tests on a fresh branch, run `python -m pytest -q tests/test_store.py`, then the relevant full suite and platform/filesystem tests. Review error handling at each caller and ensure the registry-save failure causes the application to stop writes to that Store until reconciliation. Consider the journal and cross-process coordination as separate follow-up work.
