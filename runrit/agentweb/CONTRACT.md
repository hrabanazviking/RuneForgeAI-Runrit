# WS-9 Agent Web - module contract

Coordinator's contract for the WS-9 crew. DESIGN.md section 10 is the
law; this file is the wiring diagram. All modules live in
`runrit/agentweb/`, Python 3 stdlib only, no hardcoded addresses
(bind/port/data-root arrive as constructor arguments or config).
Pass-runes are shown once and stored hashed, never committed, never
logged in full. Nothing here serves HTML (DESIGN 2, Law 4).

Already banked on `ws9/contracts`: `errors.py` (fixed error shape +
refusal constructors), `vocab.py` (roles/powers/reach/deeds),
`store.py` (FileEntry/Stone/Grant + the Store protocol WS-2 fulfils).

## Modules to build (one writer per module, own branch off ws9/contracts)

### fixture_store.py - class FixtureStore (implements store.Store)
In-memory Store for proofs until WS-2 lands. Stone ids:
`st-<file_id>-<seq:04d>` per file, seq from 1. content_hash = sha256.
Word deltas: whitespace-split word counts vs the previous stone.
restore(): carve current content as a stone with note
"before the restore", then carve the target stone's content with note
"restore of <stone_id>"; return the final Stone.

### runes.py - class RuneRegistry (DESIGN 9.3, 10.1)
- issue(seat_id, issued_by, now, expires_at=None) -> (rune_id, secret)
  Secret shown ONCE (the return value); stored as scrypt hash + salt.
  Secret shape: "rr_" + 32 urlsafe chars. rune_id: "rune-<seq>".
  The public prefix is secret[:8].
- verify(secret, now) -> seat_id. Raises errors.rune_unknown /
  rune_revoked(at, by) / rune_expired(at). Updates last_used_at.
- revoke(rune_id, revoked_by, now) -> None. Instant; records who/when.
- describe(rune_id) -> dict: rune_id, seat_id, prefix, born, last_used,
  revoked_at, revoked_by. Never the secret, never the hash.
Persistence: the registry takes an optional path; when given, state is
JSON on disk at that path (data dirs live outside the repo). Secrets
themselves are never persisted - only salt+hash.

### seats.py - class SeatRegistry (DESIGN 9.3, 10.5)
Seat dataclass: seat_id, name, keeper_id, keeper_name, reach,
powers (frozenset of vocab.SEAT_POWERS), closed, created_at.
- create_seat(name, keeper_id, keeper_name, reach="granted",
  powers=(read, carve)) -> Seat. PERSON'S ACT: this registry is the
  admin-side instrument the human web calls. The agent surface never
  exposes it, and SeatRegistry offers NO method to mint runes or to
  widen a seat's own scope from the agent side: widen() requires the
  actor to be the keeper or a warden (actor_kind="human"), enforced.
- get_seat(seat_id) -> Seat | None
- close_seat(seat_id, actor_id) -> Seat (marks closed)
- check(seat, power, store, file_id) -> str | None
  Returns None when allowed, else a human sentence naming what is
  missing (ops turns it into errors.scope_denied with the keeper's
  name). Rules: closed seat -> denied. Seat power missing -> denied.
  File reach: owner -> ok; reach=="store" -> ok; else a grant whose
  role carries the power (vocab.ROLE_POWERS) -> ok; else denied.

### ledger.py - class DeedLedger (DESIGN 9.3, 10.5)
Append-only. record(seat_id, seat_name, kind, file_id=None,
stone_id=None, detail="") appends {ts, seat_id, seat_name, kind,
file_id, stone_id, detail}. Optional JSONL path (outside the repo).
recent(seat_id, limit=50) -> list[dict], newest first. Kinds: vocab.DEED_*.

### ops.py - class AgentWeb(store, seats, runes, ledger) (DESIGN 10.3, 10.4)
Every method takes the authenticated Seat first, returns plain dicts
(JSON-shaped state, never HTML), raises errors.AgentError on refusal.
Refusals are ledgered (DEED_REFUSED, or DEED_CARVE_REFUSED for carve)
before raising; successes are ledgered under the seat's own name.
- session(seat) -> seat description + powers + reach
- list_files(seat, page=1, page_size=50) -> {files, page, page_size, total}
  Only files the seat may read (owner / reach store / grant with read).
- read_file(seat, file_id) -> {file, stone, content_b64, content_hash}
- read_stone(seat, file_id, stone_id) -> same shape for that stone
- list_stones(seat, file_id) -> {file_id, stones:[...]}
- carve(seat, file_id, content: bytes, base_stone=None,
  unconditional=False) -> {file, stone, displaced_stone}
  Precondition law (10.4): base_stone given and != current ->
  stone_stale refusal carrying the current stone's name. No base and
  not unconditional -> bad_request naming the remedy. unconditional
  requires POWER_CARVE_UNCONDITIONAL; the result names displaced_stone.
- restore_stone(seat, file_id, stone_id) -> {file, stone}
- share(seat, file_id, holder_id, holder_kind, role) -> {file, holders}
  Requires seat POWER_SHARE and a role on the file carrying "share"
  (steward or owner). Holders list = store.grants_for + owner entry.
- revoke_share(seat, file_id, holder_id) -> {file, holders}
- take_copy(seat, file_id) -> (FileEntry, Stone, bytes) for the door
  to stream; the deed is DEED_COPY.

### manifest.py - get_manifest() -> dict (DESIGN 10.2)
The hall describing itself: manifest_version, app, vocabulary
(roles, role_powers, seat_powers, reaches, deed_kinds, error codes),
and operations: for each op - name, door (method + path), inputs,
outputs, errors. Versioned so an agent can pin to the manifest it was
taught. A test asserts every AgentWeb method above appears.

### server.py - the token door (DESIGN 10.1)
Stdlib http.server.ThreadingHTTPServer. make_server(host, port,
agent_web) -> server; host/port are arguments (config), never literals
beyond test defaults on ephemeral ports. Doors:
  GET  /agent/manifest            (no auth; the hall describes itself)
  POST /agent/session             (Bearer rune)
  GET  /agent/files               (paged: ?page=&page_size=)
  GET  /agent/files/<id>          (read; ?stone=<stone_id> for a stone)
  GET  /agent/files/<id>/stones
  POST /agent/files/<id>/carve    {content: utf-8 text, base_stone?, unconditional?}
  POST /agent/files/<id>/restore  {stone}
  POST /agent/files/<id>/share    {holder_id, holder_kind, role}
  POST /agent/files/<id>/revoke-share {holder_id}
  GET  /agent/files/<id>/copy     (download stream, true bytes)
  GET  /agent/ledger              (the calling seat's own recent deeds)
Every authenticated response carries X-Runrit-Seat and
X-Runrit-Budget-Remaining headers (budget: seats carry a per-day
request budget, None = uncounted, shown as "unlimited").
Errors: the fixed shape, with the AgentError's http_status.
Any other path: 404 with the fixed shape - there is no human web here.

### client.py - class AgentClient(base_url, rune)
A real client (urllib) an agent would use: session(), list_files(),
read_file(), read_stone(), list_stones(), carve(), restore_stone(),
share(), revoke_share(), take_copy(), ledger(). Raises AgentClientError
carrying the server's error dict. Used by the acceptance battery.

## Tests
tests/test_<module>.py per module, stdlib unittest, run with:
  python3 -m unittest discover -s tests -t . -v
Acceptance: tests/acceptance_agent_web.py (see FEATURE-MAP WS-9).
