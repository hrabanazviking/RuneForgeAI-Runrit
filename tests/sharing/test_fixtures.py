import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runrit.sharing import copy
from runrit.sharing.contracts import Account, AccountKind, FileRef, RevocationNotice
from runrit.sharing.fixtures import (
    InMemoryAccountRegistry,
    InMemoryEditorSessions,
    InMemoryFileStore,
    seed_cast,
)

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def _notice(file_id="f-saga", holder_id="u-sigrun"):
    return RevocationNotice(file_id=file_id, holder_id=holder_id, revoked_by_id="u-hallvard", at=NOW)


def test_registry_lookups():
    cast = seed_cast()
    reg = cast["registry"]
    assert reg.get_by_id("u-hallvard") == cast["owner"]
    assert reg.get_by_id("a-muninn") == cast["agent"]
    assert reg.get_by_id("nope") is None
    assert reg.get_by_name("Sigrun") == cast["friend"]
    assert reg.get_by_name("sigrun") is None  # exact match only
    assert reg.get_by_name("Nobody") is None


def test_registry_add_and_agent_kind():
    reg = InMemoryAccountRegistry()
    acct = Account("u-new", "Newcomer", AccountKind.HUMAN)
    reg.add(acct)
    assert reg.get_by_id("u-new") == acct
    assert seed_cast()["agent"].kind is AccountKind.AGENT


def test_registry_near_matches():
    reg = seed_cast()["registry"]
    assert reg.near_matches("Sig") == [seed_cast()["friend"]]
    assert reg.near_matches("sig") == reg.near_matches("Sig")  # case-insensitive
    assert reg.near_matches("run") == [seed_cast()["friend"]]  # substring
    assert reg.near_matches("Sigrun") == []  # exact match excluded
    assert reg.near_matches("Hall") == [seed_cast()["owner"]]
    assert reg.near_matches("zzz") == []


def test_store_owner_lookup():
    cast = seed_cast()
    store = cast["store"]
    assert store.get_file("f-saga") == cast["file"]
    assert store.get_file("missing") is None
    assert store.owner_of("f-saga") == "u-hallvard"
    assert store.owner_of("missing") is None
    extra = FileRef("f-extra", "notes/extra.md", "u-sigrun")
    store.add(extra)
    assert store.get_file("f-extra") == extra
    assert store.owner_of("f-extra") == "u-sigrun"


def test_session_landing_dirty_true():
    sessions = InMemoryEditorSessions()
    sessions.open_session("f-saga", "u-sigrun", dirty=True)
    landing = sessions.land_revoked_editor("f-saga", "u-sigrun", _notice())
    assert landing is not None
    assert landing.read_only is True
    assert landing.words == copy.REVOKED_EDITOR_WORDS
    assert landing.cache_copy_offered is True
    assert sessions.landing_for("f-saga", "u-sigrun") == landing
    # landed session is closed: a second landing returns None
    assert sessions.land_revoked_editor("f-saga", "u-sigrun", _notice()) is None


def test_session_landing_dirty_false_and_set_dirty():
    sessions = InMemoryEditorSessions()
    sessions.open_session("f-saga", "u-sigrun")  # clean by default
    landing = sessions.land_revoked_editor("f-saga", "u-sigrun", _notice())
    assert landing is not None and landing.cache_copy_offered is False
    # set_dirty flips the flag before landing
    sessions.open_session("f-saga", "u-sigrun", dirty=False)
    sessions.set_dirty("f-saga", "u-sigrun")
    landing2 = sessions.land_revoked_editor("f-saga", "u-sigrun", _notice())
    assert landing2 is not None and landing2.cache_copy_offered is True
    sessions.open_session("f-saga", "u-sigrun", dirty=True)
    sessions.set_dirty("f-saga", "u-sigrun", dirty=False)
    landing3 = sessions.land_revoked_editor("f-saga", "u-sigrun", _notice())
    assert landing3 is not None and landing3.cache_copy_offered is False


def test_session_landing_no_open_session():
    sessions = InMemoryEditorSessions()
    assert sessions.land_revoked_editor("f-saga", "u-sigrun", _notice()) is None
    assert sessions.landing_for("f-saga", "u-sigrun") is None


def test_seed_cast_shape():
    cast = seed_cast()
    assert set(cast) == {"registry", "store", "sessions", "owner", "friend", "agent", "file"}
    assert cast["owner"] == Account("u-hallvard", "Hallvard", AccountKind.HUMAN)
    assert cast["friend"] == Account("u-sigrun", "Sigrun", AccountKind.HUMAN)
    assert cast["agent"] == Account("a-muninn", "Muninn", AccountKind.AGENT)
    assert cast["file"] == FileRef("f-saga", "saga/turn-724.md", "u-hallvard")
    assert isinstance(cast["registry"], InMemoryAccountRegistry)
    assert isinstance(cast["store"], InMemoryFileStore)
    assert isinstance(cast["sessions"], InMemoryEditorSessions)
    assert cast["registry"].get_by_id("u-sigrun") == cast["friend"]
    assert cast["store"].owner_of("f-saga") == cast["owner"].account_id
