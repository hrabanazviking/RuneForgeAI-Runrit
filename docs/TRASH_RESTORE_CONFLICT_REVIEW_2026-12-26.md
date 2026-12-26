# Trash restore collision: review and recommended follow-up

Date: 2026-12-26  
Reviewed: `main` at `7811a1b29ee729b7053491a7c31c186500c22c3f`  
Status: design and proposed regression tests only; no application or test changes made.

## Finding and current status

The [scanned revision](https://github.com/hrabanazviking/RuneForgeAI-Runrit/blob/167bc0f7b8f192d22e75c82262a715ce853055a2/runrit/store.py) cleared the trash flag and called `os.replace(src, dst)` without checking whether the old path was occupied. This could destroy a newer document and create two living records for the same path. The earlier link's `runit/store.py` spelling is incorrect; the directory is `runrit`.

The [current implementation](https://github.com/hrabanazviking/RuneForgeAI-Runrit/blob/7811a1b29ee729b7053491a7c31c186500c22c3f/runrit/store.py) already checks both registered and unregistered occupants. The [existing tests](https://github.com/hrabanazviking/RuneForgeAI-Runrit/blob/7811a1b29ee729b7053491a7c31c186500c22c3f/tests/test_store.py) cover those ordinary conflicts, a successful retry after the blocker moves, and ordinary restore. This original sequential scenario has therefore been addressed in code; the tests have been reviewed, not executed in this review.

Two narrower gaps remain:
- `os.path.exists(dst)` returns false for a dangling symlink, and any other process can create a destination after the check but before `os.replace`. The latter still overwrites the newly arrived entry. The instance-local `RLock` does not synchronize outside processes or other Store instances.
- `record.trashed_at` becomes `None` before the move. If the move fails, the in-memory record incorrectly points at a living path, even though its bytes remain in Trash.

## Smallest recommended follow-up

Keep the existing registry collision check, lock, error and remedy. For regular files on the same filesystem, use the filesystem's **atomic create-if-absent** hard-link operation for publication, with no overwrite fallback:

1. Calculate `src = self.abspath(record)` while it is still trashed and compute `dst` directly from `data_root` and `record.relpath`. Create the destination parent if necessary. Do not change the record yet.
2. Call `os.link(src, dst, follow_symlinks=False)`. A pre-existing file, directory, or symlink including a dangling symlink yields `FileExistsError`. Convert that exception to the existing `FileNotInStore` conflict with its move-aside remedy. Do not remove or alter either entry. The separate `exists` check is optional for messaging but must never be trusted for safety.
3. For other link errors (including missing source, unsupported hard links, permissions, cross-device), propagate a meaningful failure; leave the trash record and source intact. Never fall back to `os.replace` or a check-then-rename. This deliberately fails closed on filesystems where safe publication is unavailable.
4. After the link succeeds, persist the living registry state before unlinking the trash name: save the old `trashed_at` and `trash_name`, set the living fields, then call `_save_registry()`. If it raises, restore the in-memory fields and **keep both links**; report that manual reconciliation may be needed. A registry write's outcome can be uncertain after an I/O failure, so do not claim rollback of persistent state. Avoid deleting either copy automatically.
5. After the registry save succeeds, unlink `src`; if unlink fails, preserve the now-living file and report/record the leftover trash entry for cleanup. Sync the destination and source directories where supported. Preserve file identity and the existing living-file idempotence behavior.

The link operation's atomic destination creation prevents clobbering even if a path appears at the last moment. On supported local filesystems, both names briefly point to the same inode, not independent backup copies; minimize the interval and serialize store operations. Trash and living path must be on the same filesystem, and the platform/filesystem must support hard links. Store paths on nested mounts can violate that assumption: fail safely, do not silently degrade.

### Scope and recovery limits

This is a targeted no-clobber follow-up, **not a fully crash-atomic filesystem/registry transaction**. A crash between link, registry save and unlink can leave both names and a registry state requiring reconciliation; a failed registry save can have an uncertain outcome. Keep both names and document recovery; fully automatic crash recovery requires a journal or another separately designed protocol. Existing `create`/`rename`, multiple independent Store instances and external writers have broader concurrency/registry risks; this patch does not make those operations safe. Concurrent modification or removal of the trash source, parent-directory symlink swaps, and untrusted filesystem actors require additional synchronization/path-hardening outside this small change.

## Proposed regression tests

Add to `tests/test_store.py`, using the existing fixture and pytest. Keep the existing collision and retry tests.

1. **Dangling symlink:** trash a document, place a dangling symlink at its former path, restore and expect `FileNotInStore`; assert the symlink itself still exists using `os.path.lexists`/`is_symlink`, its target is unchanged, the original record remains trashed, and original bytes remain readable. Skip when symlinks are unavailable.
2. **Deterministic last-moment arrival:** monkeypatch the publication call with a wrapper that creates a different file at `dst` immediately before calling the real `os.link`. Expect the conflict error; assert the intruder bytes and trashed source bytes and record remain unchanged. This must not use timing or sleeps. It demonstrates atomic no-replace behavior rather than merely exercising a pre-check.
3. **Publication failure:** monkeypatch `os.link` to raise an `OSError` other than `FileExistsError`. Assert the error propagates, no living path is created, and both in-memory and freshly reopened registry records remain trashed with readable source bytes.
4. **Success and repeat:** assert successful restore keeps the original ID and bytes, clears both trash fields, persists after reopening, removes the trash name, and a second restore is a no-op. Existing ordinary restore tests can be strengthened rather than duplicated.
5. **Registry save failure after publication:** inject a failure before the registry replacement and assert the error is surfaced, in-memory state is restored, and both names retain the original bytes; reopen and verify the disk record remains trashed for this specifically injected pre-replacement failure. Do not generalize this assertion to all I/O failures. Add a separate simulated uncertain/post-replacement failure if the implementation handles it.
6. **Unlink failure:** inject an `os.unlink` failure only for the trash source after successful registry persistence. Check that the living file and persisted living record remain intact and the cleanup failure is surfaced or otherwise explicitly recorded.

Run `pytest -q tests/test_store.py`, then the relevant full suite once the implementation is approved. Include platform skips only for unsupported filesystem features; tests for failure behavior should still run. These are proposed tests, not executed results.

## Approval boundary

Only this document was authorized for addition now. Implementing the follow-up and changing test files requires Volmarr's approval.
