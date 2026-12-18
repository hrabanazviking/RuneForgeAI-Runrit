// WS-8 fixture data — INVENTED content for build prep (no real house data).
// A short poem draft, "tide-verses.md", carved across yesterday and today by
// a person and an agent. Word deltas are NOT stored here: the fixture store
// computes them from consecutive contents at seed time, exactly as the real
// Carving engine will — so every number the Row shows is true by construction.
"use strict";

const V1 = `# Tide Verses

The tide comes in at dawn,
it writes on the sand and leaves.

- first light
- cold water
`;

const V2 = `# Tide Verses

The tide comes in at dawn,
it writes on the sand, then takes its words away.

- first light
- cold water
- a gull, watching
`;

const V3 = `# Tide Verses

## Morning

The tide comes in at dawn,
it writes on the sand, then takes its words away.

## What it leaves

- first light
- cold water
- a gull, watching
- one green stone
`;

const V4 = `# Tide Verses

## Morning

The tide comes in at dawn;
it writes on the sand, then takes its words away.

## What it leaves

- first light
- cold water
- a gull, watching
- one green stone, still wet
`;

const V5 = `# Tide Verses

## Morning

The tide comes in at dawn;
it writes on the sand, then takes its words away.

## What it leaves

- first light
- cold water
- a gull, watching
- one green stone, still wet

## Evening

The tide goes out at dusk,
and the sand keeps nothing back.
`;

// The other carver's version in the two-carvers fixture: based on V5,
// a different evening stanza.
const V5_THEIRS = `# Tide Verses

## Morning

The tide comes in at dawn;
it writes on the sand, then takes its words away.

## What it leaves

- first light
- cold water
- a gull, watching
- one green stone, still wet

## Evening

The tide goes out at dusk
with a sound like a door closing far away.
`;

const ROWAN = { name: "Rowan", kind: "person" };
const TERN = { name: "Tern", kind: "agent" };

module.exports = {
  file: { id: "f_tide", name: "tide-verses.md", kind: "markdown" },
  // carved_at values are fixed fixture instants; the acceptance walk treats
  // 2026-12-17 as "yesterday" and 2026-12-18 as "today".
  stones: [
    { id: "st_0001", seq: 1, carver: ROWAN, carved_at: "2026-12-17T21:12:00", name: null, folded: null, origin: "carve", content: V1 },
    { id: "st_0002", seq: 2, carver: TERN, carved_at: "2026-12-17T22:03:00", name: null, folded: null, origin: "carve", content: V2 },
    { id: "st_0003", seq: 3, carver: ROWAN, carved_at: "2026-12-18T07:58:00", name: "Before the great reordering", folded: null, origin: "carve", content: V3 },
    { id: "st_0004", seq: 4, carver: ROWAN, carved_at: "2026-12-18T08:17:00", name: null, folded: { settles: 6, minutes: 2 }, origin: "carve", content: V4 },
    { id: "st_0005", seq: 5, carver: ROWAN, carved_at: "2026-12-18T09:02:00", name: null, folded: null, origin: "carve", content: V5 },
  ],
  living_stone_id: "st_0005",
  // §8.3 fixture: while the local page held unsaved words based on st_0005,
  // Tern carved V5_THEIRS at 09:05.
  two_carvers: {
    base_stone_id: "st_0005",
    their_stone: { id: "st_0006", seq: 6, carver: TERN, carved_at: "2026-12-18T09:05:00", name: null, folded: null, origin: "carve", content: V5_THEIRS },
  },
};
