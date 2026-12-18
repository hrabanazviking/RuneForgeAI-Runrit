"""The shared vocabulary of the hall (DESIGN 3.3, 9.3, 10).

Roles, powers, reaches, carving states and deed kinds - one source of
truth, imported by the human web, the agent web, and the manifest, so
no surface invents its own words.
"""
from __future__ import annotations

# Grant roles (DESIGN 3.3). Ownership is not a role; it never transfers.
ROLE_READER = "reader"
ROLE_RUNE_KEEPER = "rune-keeper"
ROLE_STEWARD = "steward"
ROLES = (ROLE_READER, ROLE_RUNE_KEEPER, ROLE_STEWARD)

# What each role may do to a file it is granted (DESIGN 7.2).
ROLE_POWERS = {
    ROLE_READER: frozenset({"read", "copy"}),
    ROLE_RUNE_KEEPER: frozenset({"read", "copy", "carve"}),
    ROLE_STEWARD: frozenset({"read", "copy", "carve", "share", "restore"}),
}
# The owner's powers over their own file.
OWNER_POWERS = frozenset({"read", "copy", "carve", "share", "restore", "trash"})

# Seat powers (DESIGN 9.3): the ceiling on what a seat may do anywhere.
POWER_READ = "read"
POWER_CARVE = "carve"
POWER_SHARE = "share"
POWER_RESTORE = "restore"
# An agent may carve without naming a base stone only where its seat's
# powers include this (DESIGN 10.4); the response then names the stone
# it displaced.
POWER_CARVE_UNCONDITIONAL = "carve-unconditional"
SEAT_POWERS = (POWER_READ, POWER_CARVE, POWER_SHARE, POWER_RESTORE,
               POWER_CARVE_UNCONDITIONAL)

# Seat reach (DESIGN 9.3).
REACH_GRANTED = "granted"   # only files granted to the seat (the default)
REACH_STORE = "store"       # the whole Store (wardens only, gold-marked)
REACHES = (REACH_GRANTED, REACH_STORE)

# Account kinds (DESIGN 3.3). The kind is always visible beside a name.
KIND_HUMAN = "human"
KIND_AGENT = "agent"

# Deed kinds for the seat's ledger (DESIGN 9.3, 10.5): everything an
# agent does is carved under its own name. There is no anonymous work.
DEED_SESSION = "session"
DEED_LIST = "list"
DEED_READ = "read"
DEED_READ_STONE = "read-stone"
DEED_CARVE = "carve"
DEED_CARVE_REFUSED = "carve-refused"
DEED_RESTORE = "restore"
DEED_SHARE = "share"
DEED_REVOKE_SHARE = "revoke-share"
DEED_COPY = "copy"
DEED_REFUSED = "refused"
DEED_KINDS = (DEED_SESSION, DEED_LIST, DEED_READ, DEED_READ_STONE,
              DEED_CARVE, DEED_CARVE_REFUSED, DEED_RESTORE, DEED_SHARE,
              DEED_REVOKE_SHARE, DEED_COPY, DEED_REFUSED)
