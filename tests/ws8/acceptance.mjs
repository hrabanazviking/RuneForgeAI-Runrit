// WS-8 W8 — THE ACCEPTANCE GATE (DESIGN 8.4 restore semantics).
// Seed the fixture. The living file is this morning's stone (st_0005,
// today 09:02). Restore yesterday's stone (st_0001, 2026-12-17 21:12).
// Prove nothing was lost, then restore the pre-restore stone itself and
// prove the morning's text returns exactly. Exit 0 only if every line PASSes.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import crypto from 'node:crypto';

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const fixture = require(path.join(ROOT, 'web/stonerow/fixtures/stones-fixture.js'));
const FILE = fixture.file.id;
const ROWAN = { name: 'Rowan', kind: 'person' };
const sha256 = (s) => crypto.createHash('sha256').update(s, 'utf8').digest('hex');
const short = (h) => String(h).slice(0, 12);

let failures = 0;
function check(label, ok, detail) {
  console.log((ok ? 'PASS' : 'FAIL') + ' ' + label + (detail ? ' — ' + detail : ''));
  if (!ok) failures++;
}

const STORE_CANDIDATES = [
  'web/stonerow/store.js', 'web/stonerow/store.mjs',
  'web/stonerow/fixture-store.js', 'web/stonerow/fixture-store.mjs',
  'web/stonerow/stone-store.js', 'web/stonerow/index.js',
];
async function loadStoreModule() {
  for (const rel of STORE_CANDIDATES) {
    const p = path.join(ROOT, rel);
    if (!fs.existsSync(p)) continue;
    try { return { mod: require(p), path: rel }; } catch {}
    try { return { mod: await import(p), path: rel }; } catch {}
  }
  return { mod: null, path: null };
}
async function makeStore() {
  const { mod, path: rel } = await loadStoreModule();
  if (!mod) { check('store module present', false, 'no store found at ' + STORE_CANDIDATES.join(', ') + ' — implicates ws8/W1-store'); finish(); }
  console.log('INFO store module: ' + rel + ' exports: ' + Object.keys(mod).join(', '));
  const factories = [mod.createStore, mod.createFixtureStore, mod.makeStore, mod.seedStore,
    mod.createStoneStore, mod.createFixture, mod.Store, mod.FixtureStore, mod.default].filter((f) => typeof f === 'function');
  for (const f of factories) {
    for (const args of [[fixture, {}], [fixture], [{ fixture }], [{}], []]) {
      try {
        let s = f(...args); if (s && typeof s.then === 'function') s = await s;
        if (s && typeof s.listStones === 'function') { if (typeof s.seed === 'function') { try { await s.seed(fixture, {}); } catch {} } return s; }
        if (s && s.store && typeof s.store.listStones === 'function') return s.store;
      } catch {}
    }
  }
  if (typeof mod.listStones === 'function') { if (typeof mod.seed === 'function') await mod.seed(fixture, {}); return mod; }
  check('store constructible', false, 'no factory produced a store with listStones');
  finish();
}
function finish() {
  console.log(failures === 0 ? 'GATE: PASS' : 'GATE: FAIL (' + failures + ' failing line(s))');
  process.exit(failures === 0 ? 0 : 1);
}

const store = await makeStore();
const fxById = new Map(fixture.stones.map((s) => [s.id, s]));
const MORNING = fxById.get('st_0005');   // today 2026-12-18 09:02
const YESTERDAY = fxById.get('st_0001'); // 2026-12-17 21:12

// --- Seed -----------------------------------------------------------------
const seedRow = await store.listStones(FILE);
check('seed: living file is this morning\'s stone', seedRow.living_stone_id === 'st_0005',
  'living_stone_id=' + seedRow.living_stone_id + ' carved_at=' + MORNING.carved_at);
const seedHashes = new Map();
for (const fx of fixture.stones) {
  const r = await store.readStone(FILE, fx.id);
  seedHashes.set(fx.id, sha256(r.content));
  check('seed: ' + fx.id + ' content hash matches fixture + store content_hash',
    sha256(r.content) === sha256(fx.content) && r.stone.content_hash === sha256(fx.content),
    'sha256=' + short(sha256(r.content)) + ' store content_hash=' + short(r.stone.content_hash));
}
const living0 = await store.readLiving(FILE);
check('seed: living content is exactly the morning content', living0.content === MORNING.content,
  'sha256=' + short(sha256(living0.content)));

// --- Restore yesterday's stone -------------------------------------------
const result = await store.restoreStone(FILE, 'st_0001', ROWAN);
const row1 = await store.listStones(FILE);
const contents1 = new Map();
for (const s of row1.stones) contents1.set(s.id, (await store.readStone(FILE, s.id)).content);

// (a) a pre-restore stone exists holding exactly the morning content
const preRestore = (result && result.pre_restore_stone) || row1.stones.find((s) => s.origin === 'pre-restore');
check('(a) pre-restore stone exists', !!preRestore, preRestore ? 'id=' + preRestore.id + ' origin=' + preRestore.origin : 'none found');
if (preRestore) {
  check('(a) pre-restore stone origin is "pre-restore"', preRestore.origin === 'pre-restore', 'origin=' + preRestore.origin);
  check('(a) pre-restore stone content is exactly the morning content', contents1.get(preRestore.id) === MORNING.content,
    'sha256=' + short(sha256(contents1.get(preRestore.id) || '')) + ' expected=' + short(sha256(MORNING.content)));
}
// (b) living content now equals yesterday's stone content exactly
const living1 = await store.readLiving(FILE);
check('(b) living content now equals yesterday\'s stone (st_0001) exactly', living1.content === YESTERDAY.content,
  'sha256=' + short(sha256(living1.content)) + ' expected=' + short(sha256(YESTERDAY.content)));
// (c) a new stone with origin "restore" and restored_from = st_0001 was cut
const restoreStone = (result && result.new_stone) || row1.stones.find((s) => s.origin === 'restore');
check('(c) restore stone exists with origin "restore" and restored_from = st_0001',
  !!restoreStone && restoreStone.origin === 'restore' && restoreStone.restored_from === 'st_0001',
  restoreStone ? 'id=' + restoreStone.id + ' origin=' + restoreStone.origin + ' restored_from=' + restoreStone.restored_from : 'none found');
if (restoreStone) check('(c) restore stone content is yesterday\'s content', contents1.get(restoreStone.id) === YESTERDAY.content,
  'sha256=' + short(sha256(contents1.get(restoreStone.id) || '')));
check('restore is additive: row grew by exactly 2 (5 -> ' + row1.stones.length + ')', row1.stones.length === 7,
  'stones=' + row1.stones.length);
// (d) all five original stones unchanged
for (const fx of fixture.stones) {
  check('(d) original stone ' + fx.id + ' unchanged after restore', contents1.get(fx.id) !== undefined && sha256(contents1.get(fx.id)) === seedHashes.get(fx.id),
    'sha256=' + short(sha256(contents1.get(fx.id) || '')) + ' seed=' + short(seedHashes.get(fx.id)));
}

// --- (e) Restore the pre-restore stone itself -----------------------------
if (preRestore) {
  const hashesBefore2 = new Map([...contents1].map(([id, c]) => [id, sha256(c)]));
  const nBefore2 = row1.stones.length;
  await store.restoreStone(FILE, preRestore.id, ROWAN);
  const row2 = await store.listStones(FILE);
  const living2 = await store.readLiving(FILE);
  check('(e) living content returns to the morning\'s text exactly', living2.content === MORNING.content,
    'sha256=' + short(sha256(living2.content)) + ' expected=' + short(sha256(MORNING.content)));
  check('(e) second restore cuts two more stones (' + nBefore2 + ' -> ' + row2.stones.length + ')', row2.stones.length === nBefore2 + 2,
    'stones=' + row2.stones.length);
  let olderUnchanged = true; const changed = [];
  for (const s of row2.stones) {
    if (!hashesBefore2.has(s.id)) continue;
    const h = sha256((await store.readStone(FILE, s.id)).content);
    if (h !== hashesBefore2.get(s.id)) { olderUnchanged = false; changed.push(s.id); }
  }
  check('(e) nothing older changed in the second restore', olderUnchanged,
    olderUnchanged ? 'all ' + hashesBefore2.size + ' pre-existing stones hash-identical' : 'changed: ' + changed.join(', '));
} else {
  check('(e) second restore', false, 'no pre-restore stone to restore');
}
finish();
