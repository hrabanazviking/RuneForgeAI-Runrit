# WS-8 — The Stone Row: build contract

The Stone Row UI (DESIGN.md §8.4) is built against this contract until the WS-2
Carving engine and the WS-4 Raw Bench pass their gates. The shapes mirror the
agent-web operations (DESIGN.md §10.3) so the human panel and the agent surface
consume the same truth. When WS-2 lands, only the store implementation changes;
the panel, compare, and flows do not.

## Objects

```
Carver  = { name: string, kind: "person" | "agent" }
Stone   = {
  id: string,                 // opaque, e.g. "st_0007"
  file_id: string,
  seq: number,                // 1-based, monotonic per file, never reused
  carver: Carver,             // the hand that cut it — agent names stand as persons' do (§8.4)
  carved_at: string,          // ISO 8601
  name: string | null,        // Steward-given name; named stones wear gold (§8.4)
  words_added: number,
  words_removed: number,
  folded: null | { settles: number, minutes: number },  // §8.4 fold: "carved over N minutes"
  origin: "carve" | "restore" | "pre-restore" | "conflict-keep" | "conflict-take",
  restored_from: string | null,  // stone id, when origin = "restore"
  content_hash: string        // sha-256 hex of the stone's content
}
```

Stones are **immutable**: no operation edits or deletes a stone. The row only
ever grows. Restore is **additive** (§8.4): it never moves the living pointer
back; it cuts new stones (see `restoreStone`).

## Store contract (async; every function returns a Promise)

```
listStones(fileId)
  -> { file_id, living_stone_id, stones: Stone[] }        // newest first

readLiving(fileId)
  -> { stone_id, content, content_hash }

readStone(fileId, stoneId)
  -> { stone: Stone, content }

carve(fileId, content, carver, opts?)
  -> { stone }   // a settle; settles inside the fold window fold into the
                 // newest stone instead of minting (see FOLD_MS below)

restoreStone(fileId, stoneId, carver)
  -> { pre_restore_stone, new_stone }
  // 1. the current living content is cut as a stone of its own
  //    (origin "pre-restore" — the "Before the restore" stone),
  // 2. the chosen stone's content becomes the living file,
  // 3. that becoming is itself cut as a stone (origin "restore",
  //    restored_from = stoneId).
  // Nothing is deleted; the pre-restore stone itself restores.

nameStone(fileId, stoneId, name, actorRole)
  -> { stone }   // actorRole must be "steward"; otherwise refuses with
                 // { error: "steward-required" } — the UI hides the door
                 // from non-Stewards entirely (§8.4), the store also refuses.

twoCarversEvent(fileId, localContent, baseStoneId)
  -> null | { other_carver: Carver, carved_at, their_stone_id }
  // §8.3: non-null when the Store's living stone moved past baseStoneId
  // while the local page held unsaved words.

resolveTwoCarvers(fileId, choice, localContent, carver, keepMineStone)
  // choice "keep-mine": local text carves on top (origin "conflict-keep");
  //   the other's stone remains in the Row.
  // choice "take-theirs": page becomes their carving; when keepMineStone is
  //   true (the default, §8.3) the local words are first cut as a stone
  //   (origin "conflict-take").
  // choice "see-both": no state change; the UI opens compare mode.
```

## Fixture constants (prep values, WS-2 owns the real ones)

- `FOLD_MS = 60000` — settles closer than a breath fold into one stone whose
  card says *carved over N minutes* (§8.4). The design fixes the rule, not the
  number; WS-2's engine will set the production value.

## Words, not numbers (DESIGN §8.4, §4.1)

The row speaks in words: times as *today, 12:04* / *yesterday, 21:12*;
changes as *+212 words, −40*; folded settles as *carved over 2 minutes*.
Colour never carries meaning alone — every mark is paired with text.

## Panel facts (DESIGN §8.4, §11)

- Right-hand panel, 360 px, slides over the ground; the page dims, never
  disappears. On tablet widths it folds to a full-width sheet; nothing is
  removed, only re-folded (§11).
- Opened by **Stones** in the editor, the hall's ⋮ menu, or the viewer.
- Compare: any two stones, or a stone and the living file — side-by-side raw
  with lit differences and word-level lighting inside changed lines, or the
  fair view of each (§8.4).
