"""Rúnrit — the house Markdown hall.

WS-2, the Carving engine: the file Store with file-ids, the cache, the
debounced autosave write-back, the Stone Row, and two-carvers mercy.
Contracts: DESIGN.md §3.3 (objects), §8 (the Carving), §10.4 (preconditions).
"""

from .errors import (FileNotInStore, PathOutsideStore, RunritError,
                     ShelfTooDeep, StoneNotFound, StoreUnreachable, TwoCarvers)
from .cache import CacheEntry, FileCache, Freshness
from .carve import CarveSession, CarveState, ConflictInfo, carve_with_precondition
from .store import Carver, FileRecord, Store, content_hash
from .stones import Stone, StoneStore

__version__ = "0.1.0"

__all__ = [
    "Carver", "FileRecord", "Store", "Stone", "StoneStore", "content_hash",
    "FileCache", "CacheEntry", "Freshness", "CarveSession", "CarveState",
    "ConflictInfo", "carve_with_precondition",
    "RunritError", "StoreUnreachable", "FileNotInStore", "PathOutsideStore",
    "ShelfTooDeep", "StoneNotFound", "TwoCarvers", "__version__",
]
