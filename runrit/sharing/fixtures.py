"""WS-7 fixtures — stand-ins for WS-1 (accounts) and WS-2 (store).

In-memory implementations of the neighbouring interfaces recorded in
docs/ws7-contracts.md (AccountRegistry, FileStore, EditorSessions from
runrit/sharing/contracts.py), so all WS-7 code and tests can build
against them until the real WS-1 / WS-2 gates pass. Invented names only.
"""
from __future__ import annotations

from typing import Iterable, Optional

from . import copy
from .contracts import (
    Account,
    AccountKind,
    EditorLanding,
    FileRef,
    RevocationNotice,
)


class InMemoryAccountRegistry:
    """AccountRegistry stand-in (WS-1): by id, by exact hall-name, near."""

    def __init__(self, accounts: Iterable[Account] = ()) -> None:
        self._by_id: dict[str, Account] = {}
        for account in accounts:
            self.add(account)

    def add(self, account: Account) -> None:
        self._by_id[account.account_id] = account

    def get_by_id(self, account_id: str) -> Optional[Account]:
        return self._by_id.get(account_id)

    def get_by_name(self, hall_name: str) -> Optional[Account]:
        for account in self._by_id.values():
            if account.hall_name == hall_name:
                return account
        return None

    def near_matches(self, hall_name: str) -> list[Account]:
        query = hall_name.lower()
        matches: list[Account] = []
        for account in self._by_id.values():
            name = account.hall_name.lower()
            if name == query:
                continue
            if query in name or name.startswith(query):
                matches.append(account)
        return matches


class InMemoryFileStore:
    """FileStore stand-in (WS-2): by file-id, and owner-of-file."""

    def __init__(self, files: Iterable[FileRef] = ()) -> None:
        self._by_id: dict[str, FileRef] = {}
        for file in files:
            self.add(file)

    def add(self, file: FileRef) -> None:
        self._by_id[file.file_id] = file

    def get_file(self, file_id: str) -> Optional[FileRef]:
        return self._by_id.get(file_id)

    def owner_of(self, file_id: str) -> Optional[str]:
        file = self._by_id.get(file_id)
        return file.owner_id if file is not None else None


class InMemoryEditorSessions:
    """EditorSessions stand-in (WS-3/WS-4): open editors and landings.

    A session is keyed by (file_id, holder_id) and carries a dirty flag
    (unsaved cache present). Landing a revoked editor closes the session
    and records the EditorLanding so landing_for can report it.
    """

    def __init__(self) -> None:
        self._dirty: dict[tuple[str, str], bool] = {}
        self._landings: dict[tuple[str, str], EditorLanding] = {}

    def open_session(self, file_id: str, holder_id: str, dirty: bool = False) -> None:
        key = (file_id, holder_id)
        self._dirty[key] = dirty
        self._landings.pop(key, None)

    def set_dirty(self, file_id: str, holder_id: str, dirty: bool = True) -> None:
        key = (file_id, holder_id)
        if key in self._dirty:
            self._dirty[key] = dirty

    def land_revoked_editor(self, file_id: str, holder_id: str, notice: RevocationNotice) -> Optional[EditorLanding]:
        key = (file_id, holder_id)
        if key not in self._dirty:
            return None
        dirty = self._dirty.pop(key)
        landing = EditorLanding(
            read_only=True,
            words=copy.REVOKED_EDITOR_WORDS,
            cache_copy_offered=dirty,
        )
        self._landings[key] = landing
        return landing

    def landing_for(self, file_id: str, holder_id: str) -> Optional[EditorLanding]:
        return self._landings.get((file_id, holder_id))


def seed_cast() -> dict:
    owner = Account("u-hallvard", "Hallvard", AccountKind.HUMAN)
    friend = Account("u-sigrun", "Sigrun", AccountKind.HUMAN)
    agent = Account("a-muninn", "Muninn", AccountKind.AGENT)
    file = FileRef("f-saga", "saga/turn-724.md", "u-hallvard")
    registry = InMemoryAccountRegistry([owner, friend, agent])
    store = InMemoryFileStore([file])
    sessions = InMemoryEditorSessions()
    return {
        "registry": registry,
        "store": store,
        "sessions": sessions,
        "owner": owner,
        "friend": friend,
        "agent": agent,
        "file": file,
    }
