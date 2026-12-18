"""WS-3-REAL gate runner — the WS-3 battery against the REAL backends.

Runs the unchanged WS-3 walk/search suites with only the store wiring
swapped underneath them:

* ``walkkit.make_hall`` is replaced by a version backed by
  ``runrit.hall.real_store.RealStore`` (WS-2's Store for files, WS-1's
  AccountStore for people), and walkkit's people are replaced by hall
  accounts adapted from real WS-1 accounts (Asta founds the hall and
  is its warden; Birk is a person; the Saga Seat is an agent account
  inserted through WS-1's own insert path, kind="agent");
* ``test_search``'s ``FixtureStore`` name is rebound to RealStore, so
  its store-level search/place tests run against the real adapter too.

No test file is modified. Run from the repo root:

    python3 tests/run_real_gate.py [module ...]

With no arguments it runs test_stranger_walk, test_tired_walk,
test_new_doors and test_search. Exit status is the unittest result.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TESTS_DIR.parent
for _p in (str(_REPO_ROOT), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import walkkit  # noqa: E402

from runrit.accounts import AccountStore as Ws1AccountStore  # noqa: E402
from runrit.hall.app import make_app  # noqa: E402
from runrit.hall.real_store import RealStore, ws1_to_hall  # noqa: E402

_PASSWORD = "real-gate-password"


def _real_people(account_store: Ws1AccountStore):
    asta = ws1_to_hall(account_store.founding("Asta", _PASSWORD))
    birk = ws1_to_hall(account_store.create_person("Birk", _PASSWORD))
    seat_ws1 = account_store._insert_account(
        "SagaSeat", _PASSWORD, kind="agent", is_warden=False,
        must_change=False, display_name="Saga Seat")
    seat = ws1_to_hall(seat_ws1)
    return asta, birk, seat


def make_real_hall(tmp_path):
    """walkkit.make_hall's shape, over RealStore + WS-1 accounts."""
    root = Path(tmp_path) / "store"
    root.mkdir(parents=True, exist_ok=True)
    store = RealStore(root)
    _real_people(store.account_store)  # fresh DB: ids are 1, 2, 3 again
    app = make_app(store, walkkit.resolve_account)
    return store, walkkit.Client(app)


def _install_real_people() -> None:
    """Replace walkkit's people with WS-1-backed hall accounts BEFORE
    the test modules import them (they bind ``from walkkit import ASTA``
    at import time). A fresh WS-1 database mints ids 1, 2, 3 in founding
    order, and every per-test hall founds its own fresh database, so
    these are exactly the ids each test's own store will hold."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="runrit-gate-people-") as tmp:
        store = RealStore(Path(tmp) / "store")
        asta, birk, seat = _real_people(store.account_store)
    walkkit.ASTA, walkkit.BIRK, walkkit.SEAT = asta, birk, seat
    walkkit.ACCOUNTS = {a.id: a for a in (asta, birk, seat)}


def main() -> int:
    names = sys.argv[1:] or ["test_stranger_walk", "test_tired_walk",
                              "test_new_doors", "test_search"]
    _install_real_people()
    walkkit.make_hall = make_real_hall
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in names:
        module = __import__(name)
        if name == "test_search":
            module.FixtureStore = RealStore  # store-level suite, real adapter
        suite.addTests(loader.loadTestsFromModule(module))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    print(f"REAL-GATE: ran={result.testsRun} "
          f"failures={len(result.failures)} errors={len(result.errors)} "
          f"skipped={len(result.skipped)}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
