# WS-7 Sharing — assumed contracts with neighbouring workstreams

WS-7 depends on WS-1 (Accounts) and WS-3 (Hall), and through them on
WS-2 (Store/Stones). Until their gates pass, WS-7 builds against
DESIGN §7 with the fixtures in `runrit/sharing/fixtures.py` standing in.
This file records exactly what WS-7 assumes, so the neighbours can align
or object — disagreements go to SUPERVISION.md for Védís's verdict.

## From WS-1 (Accounts & the Door)
- An account has a stable `account_id`, a unique `hall_name`, and a
  `kind` (human | agent) that is always visible wherever the name
  appears (§3.3). Agent seats are accounts like any other for sharing:
  granting to a seat is the same gesture as granting to a person (§7.1).
- The register answers: get by id, get by exact hall-name, and
  near-matches for a mistyped name (§13: "name not found" offers the
  register's near matches).

## From WS-2 (Store & Stones)
- A file has an unchanging `file_id` and a current path; renames never
  break grants (§3.3). The store answers owner-of-file.
- Carving settles cut stones; restore is additive (§8.4). WS-7 does not
  cut stones itself — it only decides who *may* (Power.CUT_STONE /
  RESTORE_STONE in contracts.py).

## From WS-3 / WS-4 (Hall & Editor)
- The Share dialog (§7.1) renders from `SharingService.holders()` and
  speaks the announcements in `runrit/sharing/copy.py`.
- Open editors register as sessions. When a grant is revoked, WS-7 calls
  `EditorSessions.land_revoked_editor(...)` so the revoked holder's open
  editor becomes read-only at once, with §7.1's words, and their unsaved
  cache is offered back to them as a copy.

## WS-7's own assumptions, flagged for supervision
1. Revocation rights: the owner may revoke any grant; a Steward may
   revoke grants they themselves made. (DESIGN §7 does not say who may
   revoke beyond the dialog's Revoke affordance; this is the narrowest
   reading that keeps Stewards useful.)
2. Claiming a link (§7.3: a signed-in link-holder "may claim the file
   into their Shared with me") mints a real grant at the link's role,
   granted_by the link's creator.
3. A link's death time, for the expired landing (§13), is its
   `expires_at`.
