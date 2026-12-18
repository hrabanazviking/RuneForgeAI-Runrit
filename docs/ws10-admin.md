# WS-10 — Administration & Settings: the seams for WS-1 and WS-9

Rúnrit is the house Markdown hall. WS-10 built the administration
prep against the DESIGN §9 contracts, because WS-1 (Accounts & the
Door) and WS-9 (the Agent Web) have not landed yet. Everything below
is written from the integrated code on branch `ws10/admin`
(`src/runrit/admin/`), read directly. Where the code and the design
part company, §6 of this document says so plainly.

## 1. What WS-10 built, and where it lives

Four modules, all stdlib only, under `src/runrit/admin/`:

| Module | What it is |
|---|---|
| `contracts.py` | The DESIGN §9 data model and the `AccountStore` protocol (§2 below). Also `Kind` (person/agent), `Reach` (`granted-only` / `whole-store`), `POWERS` (`read`, `carve`, `share`, `restore`), `DEFAULT_SEAT_POWERS` (`read`, `carve`), and `LINK_SHARE_POLICIES` (`allowed`, `wardens-only`). |
| `fixture_store.py` | `FixtureStore`: the in-memory `AccountStore` the warden surfaces are proven against until the real store lands (§5). |
| `service.py` | `WardenService`: all administration logic — founding, keeping, scoping and closing of people and agent seats, pass-runes, hall settings, the session register, and the deed ledger. Every act is recorded as a `DeedEntry`. |
| `web.py` | `make_app`: a plain WSGI layer over `WardenService`. A warden does everything through these pages, never by opening a config file. |

The records: `Person` (hall name, display name, password hash,
warden flag, must-change-password flag, closed flag), `AgentSeat`
(seat name, keeper, reach, powers, closed flag), `PassRune` (rune
id, seat name, prefix, secret hash, last-used and revoked stamps),
`SessionRecord`, `HallSettings`, and `DeedEntry`. Person names and
seat names share one register namespace: the service refuses a new
person or seat whose name is already taken by either (`Duplicate`).

The web routes:

- `GET /hall/accounts` — the register of the hall: people, agent
  seats, and per-seat sections (scope form, pass-runes, recent
  deeds). Posts: `/hall/accounts/people` (found a person),
  `/hall/accounts/people/<name>/reset`,
  `/hall/accounts/people/<name>/close`, `/hall/accounts/seats`
  (found a seat), `/hall/accounts/seats/<name>/scope`,
  `/hall/accounts/seats/<name>/runes` (cut a pass-rune; the secret
  is shown once, on the page that answers the cut),
  `/hall/accounts/seats/<name>/runes/<rune_id>/revoke`,
  `/hall/accounts/seats/<name>/close` (revokes the seat's runes and
  ends its sessions in the same act).
- `GET` / `POST /hall/settings` — hall settings (§7).
- `GET /hall/sessions` — the session register. Posts:
  `/hall/sessions/<session_id>/revoke` and
  `/hall/sessions/sign-out-everywhere`.

A service `AdminError` is answered `400` with the error's own words
on the page it belongs to; an unknown path is answered `404` with a
"no such room" page.

Branch map (each slice banked on its own branch, then integrated):

| Branch | Contents |
|---|---|
| `ws10/contracts` | `contracts.py` — data model and the `AccountStore` seam. |
| `ws10/fixture` | `fixture_store.py` — the in-memory store. |
| `ws10/warden-service` | `service.py` — `WardenService`. |
| `ws10/warden-web` | `web.py` — the warden's web hall. |
| `ws10/admin` | The integration of the four slices above. This is the branch to read. |
| `ws10/tests` | The battery on top of `ws10/admin`: service units, web units, and the HTTP acceptance walk (§5). |

## 2. The AccountStore seam — for WS-1

`AccountStore` in `contracts.py` is a `typing.Protocol`. It is the
whole contract between the warden surfaces and whoever keeps the
records. Its methods:

- People: `get_person(hall_name)`, `put_person(person)`,
  `list_people()`.
- Seats: `get_seat(seat_name)`, `put_seat(seat)`, `list_seats()`.
- Pass-runes: `put_rune(rune)`, `get_rune(rune_id)`,
  `list_runes(seat_name)` — runes are listed per seat; there is no
  list-all-runes method (see §4 for what that means for
  verification).
- Sessions: `put_session(session)`, `get_session(session_id)`,
  `list_sessions(subject=None)`.
- Settings: `get_settings()`, `put_settings(settings)` — one
  `HallSettings` record for the hall, not a per-key store.
- Deeds: `append_deed(entry)`,
  `list_deeds(subject=None, limit=50)`.

The semantics the fixture implements, and that WS-1's real store
must honour when it replaces `FixtureStore`:

- Every `put_*` inserts or replaces by primary key: `hall_name` for
  people, `seat_name` for seats, `rune_id` for runes, `session_id`
  for sessions. There is no separate update method; a change is a
  `put_*` of the changed record.
- `list_sessions(subject=None)`: with `subject=None` the list is
  unfiltered — every session in the store. With a subject, only that
  subject's sessions.
- `list_deeds(subject=None, limit=50)`: deeds come back
  newest-first. With a subject, the list is filtered on
  `DeedEntry.subject`; the limit is applied after filtering.
- `get_settings()`: when no settings have ever been stored, it
  returns the default `HallSettings()` — store display name
  "The Store", link-share policy `allowed`, trash span 30 days. It
  does not fail and does not return `None`.
- The fixture stores and returns shallow copies
  (`dataclasses.replace`) of every record, so a caller cannot change
  stored state by mutating an object it put in or got out; a change
  sticks only when it is `put_*` back. A real store that hands out
  live references would silently break that expectation — honour
  the copy behaviour or its equivalent.

Secrets: no plaintext secret ever reaches the store. A person's
password exists only as `Person.password_hash`, and a pass-rune's
secret only as `PassRune.secret_hash` plus its `prefix` (the first
seven characters of the secret, shown in the register — never the
secret itself). Both hashes are made by `hash_secret` in
`service.py`: PBKDF2-HMAC-SHA256, 200,000 iterations, a fresh
16-byte random salt per secret, stored as
`pbkdf2-sha256$200000$<salt hex>$<derived-key hex>`.
`verify_secret` recomputes and compares with
`hmac.compare_digest`, and returns `False` for a malformed stored
value. The one place a plaintext pass-rune secret exists is the
return of `WardenService.cut_pass_rune` — `(rune, secret)` — so the
web can show it once at the cutting (§1). WS-1's store must keep
this rule exactly: hashes and prefixes in the store, plaintext
nowhere.

## 3. The Door seam — for WS-1

`web.make_app(service, session_resolver)` builds the WSGI app. The
second argument is the whole Door seam:

- `session_resolver(environ)` returns the signed-in `Person`, or
  `None`. WS-1's Door owns signing in; WS-10 owns nothing about
  how the session is carried. (The acceptance walk's resolver reads
  a header — that is a test-side stand-in, not the contract.)
- The resolver is called on every request. If it raises, the
  request is treated as unsigned-in.
- Anyone who is not an open warden is turned away from every route
  alike, before routing: resolver returned `None`, the person is
  closed, or `is_warden` is false — all three get `403 Forbidden`
  and the warden page in words ("This room is kept by the wardens
  of the hall, and only a warden may enter it…"). There is no
  per-route difference and no redirect.
- The warden who passes becomes the actor: the service is called
  with `person.hall_name`, and `WardenService` checks wardenship
  again itself (`_require_warden`: the actor must be a person in
  the store, not closed, and a warden, or `NotWarden`). The web
  check is the door; the service check is the law behind it.

## 4. The token-door seam — for WS-9

Two service methods are the seam between a seat's pass-rune and the
hall:

- `WardenService.verify_pass_rune(secret) -> AgentSeat | None`.
  This is the unauthenticated entry: it takes no actor. As
  implemented: a secret shorter than seven characters (or empty)
  is refused at once. The candidate set is found by prefix scan —
  the secret's first seven characters are its prefix, and because
  the store lists runes only per seat, the service walks
  `list_seats()` and `list_runes(seat_name)` for each seat,
  collecting runes whose `prefix` matches. Each candidate that is
  still active (`revoked_at` is `None`) is tried with
  `verify_secret` against its `secret_hash`. On a match, the seat
  is looked up: a missing or closed seat refuses (`None`). On
  success the rune's `last_used_at` is stamped with the current
  time and the rune is `put_rune` back, and the `AgentSeat` is
  returned. Revoked runes never verify, and a closed seat's runes
  never verify — closing a seat also revokes its runes (§1), so
  both guards stand.
- `WardenService.seat_runes(actor, seat_name) -> list[PassRune]`.
  The warden's read of a seat's runes (prefix, birth, last use,
  revoked state — never a secret). It requires an open warden
  actor and raises `NotFound` for a seat that does not exist. The
  web register reads runes through this method, per seat.

DESIGN §10.5's limits, as implemented: a seat cannot cut its own
runes, widen its own scope, or create seats. In this code those
acts do not exist as seat acts at all. Every mutating method of
`WardenService` — `found_person`, `reset_person_password`,
`close_person`, `found_seat`, `set_seat_scope`, `cut_pass_rune`,
`revoke_pass_rune`, `close_seat`, `update_settings`,
`revoke_session`, `sign_out_everywhere` — begins by requiring an
open warden person as its actor, and a seat name is not a person in
the store, so no seat can be its own actor. Cutting runes, setting
scope, and founding seats exist only as warden acts. The only
method that takes no actor is `verify_pass_rune`, and all it can
do is prove a rune and stamp its last use.

## 5. The acceptance gate, and its fixture form

The gate is `tests/ws10/test_acceptance_walk.py` on branch
`ws10/tests` (with service and web unit batteries beside it). It is
an HTTP walk, not a service-level script: it serves the real
`make_app` through `wsgiref` on a real socket and drives it with
real HTTP requests, through the web only. The walk, in order:

1. The warden founds a person, with a first password.
2. The warden founds an agent seat kept by that person; the form
   sends no powers, and the seat stands with the default scope
   (`read`, `carve`).
3. The warden cuts a pass-rune for the seat; the secret is taken
   from the shown-once page, and it verifies.
4. The warden narrows the seat's scope through the scope form, to
   `read` only.
5. The warden changes the hall settings: link shares to
   wardens-only, trash span to 14 days.
6. The warden resets the person's password; the new password
   verifies against the stored hash.
7. The warden closes the seat: the register reads it closed, and
   the cut rune no longer verifies.
8. The warden closes the person.

Two fixture-shaped facts about the walk, stated honestly:

- The founding warden cannot be founded by a warden, so the walk
  seeds that one person directly in the store before the server
  starts. Everything after that seed goes through the web.
- The no-config-file clause is proven, not assumed: the walk runs
  with its working directory set to a fresh empty temporary
  directory, and asserts at the end that the directory is still
  empty. No config file is opened, read, or written anywhere in
  the walk.

The walk is store-agnostic by construction: `make_store()` in the
walk file is the only fixture-aware line — today it returns
`FixtureStore()`. When the WS-1 and WS-9 gates pass, the walk
re-runs unchanged against the real store: change only the
`make_store()` factory line to build WS-1/WS-9's real
`AccountStore`, and nothing else in the walk moves. That re-run is
the instruction that travels with the gate.

## 6. Two open notes — awaiting Védís's verdict

These two are recorded for Védís's verdict in `SUPERVISION.md`.
Both are places where the service as built and DESIGN §9 do not
say exactly the same thing.

(a) Keeper founding. In the service as built, seat founding is
warden-only: `WardenService.found_seat` requires an open warden
actor, like every other founding act. DESIGN §9.3 also allows a
seat's future keeper to found the seat where a warden has allowed
keepers to do so. That road is not built. The extension point is
named and single: the actor check at the head of
`WardenService.found_seat`. If the verdict allows keeper founding,
that check is where it widens — the name-collision check, the
keeper-must-be-an-open-person check, scope validation, and the
deed all stand behind it unchanged.

(b) The last-open-warden lockout guard. `close_person` carries a
guard the design does not name: if the person being closed is a
warden and they are the last open warden (the count of people who
are wardens and not closed is one or fewer), closing is refused
with `AdminError: cannot close the last open warden`. Without it,
a warden could close the hall's last warden — possibly themselves
— and leave no one who can pass §3's door. The guard is in the
service, not the web, so it holds for every caller. Closing a
person also revokes that person's sessions; that part is ordinary
keeping, not part of this note.

## 7. House-law compliance notes

- No hardcoded addresses: there is no IP address, host name, port,
  or listen address anywhere in `src/runrit/admin/` — checked by
  grep over all four modules. Addresses live in configuration, as
  the house law requires; this code has none to give.
- The display/config boundary (DESIGN §5.5): the hall settings UI
  carries display and policy only — the Store's display name
  (labelled on the page as display only), the link-share policy,
  and the trash span in days (an integer of at least 1, enforced by
  the service). Where the hall listens and where the Store lives —
  bind, port, data-root — are not settings in this UI and cannot be
  changed from it; the settings page says so in words: they are set
  in the service's own config on the Pi, by design.
- Nothing secret or personal is committed: the repo's `.gitignore`
  user-data guard stands (secrets, credentials, tokens, personal
  data, live data, and local machine config are all excluded), and
  this document follows §2's rule in its own text — it names hash
  formats and prefixes, and contains no secret, password, or
  personal data.
- `README.md` is not touched by this slice; this file is the only
  file it writes.
