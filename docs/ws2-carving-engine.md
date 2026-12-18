# WS-2 — The Carving Engine (contracts for the other crews)

Implements DESIGN §8 (the Carving), §3.3 (objects), §10.4 (preconditions).
Pure Python stdlib; no addresses, ports, or roots in code — the data root
and cache root arrive from config at construction.

## On-disk shape (WS-0 integrates here)

    <data_root>/<shelf>/<file>            living files at real paths (shelves: one level)
    <data_root>/.runrit/registry.json    file-id registry (atomic writes)
    <data_root>/.runrit/stones/<file_id>/<stone_id>.stone | .json
    <data_root>/.runrit/trash/<file_id>/ soft trash; the Stone Row survives
    <cache_dir>/<file_id>.cache | .json  cache entries (hash-checked)
    <cache_dir>/journal/<file_id>.bin | .json  the carving journal (crash safety)

## API (runrit package)

- `Store(data_root)` — create / register_existing / get / find_by_path /
  list_files / rename (id unmoved) / read / read_with_hash / write (atomic;
  engine-only) / trash / restore_from_trash / available().
- `StoneStore(store, fold_window=60.0)` — cut (fold rule §8.4: same-carver
  settles within the window fold into one stone; pinned never fold) /
  list_stones / latest / get / read / name_stone / restore (additive:
  *Before the restore* stone + restore stone, both pinned).
- `FileCache(cache_dir)` — load (instant, hash-checked) / check_freshness
  (current | store_newer | store_missing) / refresh / background_check /
  journal write/read/clear.
- `CarveSession(store, stones, cache, file_id, carver, debounce=0.8)` —
  set_content (journals first, then debounces), settle, keep_mine,
  take_theirs(keep_mine_as_stone=True), retry, close, recover (classmethod).
  `.state` is a CarveState; `.word` is the §8.1 Carving word; `.conflict`
  carries their stone/carver/content in a two-carvers meeting; `.notice`
  carries §8.2's newer-carving notice.
- `carve_with_precondition(store, stones, file_id, content, carver,
  base_stone_id=None, unconditional=False)` — §10.4: stale base raises
  `TwoCarvers` (current_stone_id, current_stone_name, remedy); an
  unconditional carve records `displaced_stone_id` on the stone it cuts.

Carvers are `Carver(name, kind)` with kind `human` | `agent` — the kind
travels everywhere the name does (§3.3).

## Gate evidence

`tests/test_punishment.py`: connection killed mid-carve (HELD, resume,
SETTLED, exact bytes, stone cut); two seats (keep-mine and take-theirs;
the Row holds both carvings); crash mid-write (subprocess os._exit
before settle, recovery settles the journaled words; original never
torn); failed write-back (FAILED word, original whole, retry settles);
byte fidelity (open + touch nothing, hash and mtime unmoved, no stone).
