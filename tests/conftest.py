"""WS-3 shared test scaffolding (stdlib unittest battery).

Puts the repo root (for ``runrit``) and this directory (for ``walkkit``)
on ``sys.path`` so the suite runs under ``python3 -m unittest discover``
from the repo root or from inside ``tests/`` alike.
"""

from __future__ import annotations

import sys
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TESTS_DIR.parent
for _p in (str(_REPO_ROOT), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
