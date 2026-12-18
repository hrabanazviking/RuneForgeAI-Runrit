# WS-8 tests — Stone Row battery + acceptance gate (W8)

Tests for the Stone Row UI crew: W1's store (`web/stonerow/store.js`) and
W4's diff (`web/stonerow/diff.js`), written against the shapes in
`web/stonerow/CONTRACT.md` (DESIGN.md §8.4 / §8.3). No dependencies —
plain Node (18+) only.

## How to run

From the repository root of a worktree that has the store and diff merged in:

```sh
node --test tests/ws8/store.test.mjs tests/ws8/diff.test.mjs
node tests/ws8/acceptance.mjs
```

The acceptance script exits 0 only when every line it prints says PASS.

## What each file proves

- `store.test.mjs` — the store semantics battery. Seed: the row is
  newest-first with 5 stones, the living stone is `st_0005`, and every
  stone's `words_added` / `words_removed` equals a word-multiset diff
  computed independently inside the test from the fixture contents (the
  store's own diff is never imported for this — independence is the point).
  Immutability: after carves, a restore, and a naming, the original five
  stones are byte-identical (content and `content_hash`) and the row only
  grew. Fold: two carves 30 s apart by the same carver mint one stone with
  `folded.settles` counting both and the "carved over" span; a third carve
  5 minutes later mints a new stone. Naming: a steward succeeds; reader and
  keeper are refused with `steward-required`; an empty name is refused.
  Two carvers (seeded with the fixture's two-carvers event): the event
  names Tern and their stone; keep-mine leaves their stone in the row under
  yours; take-theirs with `keepMineStone=true` cuts a `conflict-take` stone
  holding your words, and with `false` it does not; see-both leaves the row
  hash-identical.
- `diff.test.mjs` — `diffLines` / `diffWords` on known pairs: the fixture
  V1→V2 changed block (old line removed, new line and the added list line
  lit, untouched lines unlit), identical texts (nothing lit), empty→text
  (every line added, none removed), and word lighting inside a changed
  line (shared words unlit; `leaves` / `and` lit as removed; `then`,
  `takes`, `its`, `words`, `away` lit as added).
- `acceptance.mjs` — the gate (below). A runnable script, not a test file:
  it prints PASS/FAIL lines with content hashes as it goes.

## The gate's meaning

The acceptance gate is the Stone Row's promise — *restoring cuts a new
stone; nothing is lost, and this can itself be undone* — made executable.
It seeds the fixture, where the living file is this morning's stone
(`st_0005`, today 09:02), restores yesterday's stone (`st_0001`,
2026-12-17 21:12), and proves: a `pre-restore` stone holds the morning
content exactly; the living content is now yesterday's, exactly; a
`restore` stone with `restored_from = st_0001` was cut; and all five
original stones are hash-identical to seed time. It then restores the
pre-restore stone itself and proves the morning's text returns exactly,
two more stones appear, and nothing older changed. If any line FAILs,
restore is not yet safe to ship, whatever the panel looks like.
