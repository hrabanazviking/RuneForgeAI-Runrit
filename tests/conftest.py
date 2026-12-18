"""WS-3 proof slice — shared pytest scaffolding.

Puts the repo root (for ``runrit``) and this directory (for ``walkkit``)
on ``sys.path`` so the suite runs under a bare ``pytest`` invocation as
well as ``python -m pytest`` from the repo root.
"""

from __future__ import annotations

import sys
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TESTS_DIR.parent
for _p in (str(_REPO_ROOT), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

import walkkit  # noqa: E402


@pytest.fixture()
def hall(tmp_path):
    """A fresh FixtureStore + in-process WSGI client, per test."""
    store, client = walkkit.make_hall(tmp_path)
    return store, client
