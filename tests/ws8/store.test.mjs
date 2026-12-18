// WS-8 W8 — Stone Row store semantics battery.
// Tests W1's store (web/stonerow/store.js) against CONTRACT.md shapes.
// Independent word-diff is computed HERE from fixture contents — the store's
// own diff is never imported for verification (independence is the point).
import { test } from 'node:test';
import assert from 'node:assert/strict';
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

const STORE_CANDIDATES = [
  'web/stonerow/store.js', 'web/stonerow/store.mjs',
  'web/stonerow/fixture-store.js', 'web/stonerow/fixture-store.mjs',
  'web/stonerow/stone-store.js', 'web/stonerow/index.js',
];
async function loadStoreModule() {
  for (const rel of STORE_CANDIDATES) {
    const p = path.join(ROOT, rel);
    if (!fs.existsSync(p)) continue;
    try { const mod = require(p); return { mod, path: rel }; } catch {}
    try { const mod = await import(p); return { mod, path: rel }; } catch {}
  }
  return { mod: null, path: null };
}
async function makeStore(opts = {}) {
  const { mod, path: rel } = await loadStoreModule();
  assert.ok(mod, 'W1 store module not found (looked for: ' + STORE_CANDIDATES.join(', ') + ') — implicates ws8/W1-store');
  const factories = [mod.createStore, mod.createFixtureStore, mod.makeStore, mod.seedStore,
    mod.createStoneStore, mod.createFixture, mod.Store, mod.FixtureStore, mod.default].filter((f) => typeof f === 'function');
  for (const f of factories) {
    for (const args of [[fixture, opts], [fixture], [{ fixture, ...opts }], [opts], []]) {
      try {
        let s = f(...args); if (s && typeof s.then === 'function') s = await s;
        if (s && typeof s.listStones === 'function') {
          if (typeof s.seed === 'function') { try { await s.seed(fixture, opts); } catch {} }
          return finishSeed(s, opts);
        }
        if (s && s.store && typeof s.store.listStones === 'function') return finishSeed(s.store, opts);
      } catch {}
    }
  }
  if (typeof mod.listStones === 'function') {
    if (typeof mod.seed === 'function') await mod.seed(fixture, opts);
    return finishSeed(mod, opts);
  }
  assert.fail('could not construct a store from ' + rel + ' exports: ' + Object.keys(mod).join(', '));
}
async function finishSeed(store, opts) {
  if (opts.withTwoCarvers) {
    for (const m of ['seedTwoCarvers', 'addTwoCarvers', 'simulateTwoCarvers', 'applyTwoCarversFixture']) {
      if (typeof store[m] === 'function') { try { await store[m](fixture); } catch {} }
    }
  }
  return store;
}
async function carveAt(store, content, carver, iso) {
  return store.carve(FILE, content, carver, { carved_at: iso, carvedAt: iso, now: iso, at: iso, timestamp: iso });
}
async function stonesById(store) {
  const { stones } = await store.listStones(FILE);
  const map = new Map();
  for (const s of stones) { const r = await store.readStone(FILE, s.id); map.set(s.id, { stone: s, content: r.content }); }
  return map;
}
// Independent word-multiset diff (whitespace tokens), computed only here.
function wordDelta(prev, next) {
  const counts = (t) => { const m = new Map(); for (const w of t.split(/\s+/).filter(Boolean)) m.set(w, (m.get(w) || 0) + 1); return m; };
  const a = counts(prev), b = counts(next);
  let added = 0, removed = 0;
  for (const [w, n] of b) added += Math.max(0, n - (a.get(w) || 0));
  for (const [w, n] of a) removed += Math.max(0, n - (b.get(w) || 0));
  return { added, removed };
}

test('seed: newest-first, 5 stones, living = st_0005, word deltas true by independent diff', async () => {
  const store = await makeStore();
  const row = await store.listStones(FILE);
  assert.equal(row.file_id, FILE);
  assert.equal(row.living_stone_id, 'st_0005');
  assert.equal(row.stones.length, 5);
  assert.deepEqual(row.stones.map((s) => s.id), ['st_0005', 'st_0004', 'st_0003', 'st_0002', 'st_0001'], 'row must be newest-first');
  const bySeq = [...fixture.stones].sort((a, b) => a.seq - b.seq);
  let prev = '';
  for (const fx of bySeq) {
    const stone = row.stones.find((s) => s.id === fx.id);
    assert.ok(stone, 'missing stone ' + fx.id);
    const { added, removed } = wordDelta(prev, fx.content);
    assert.equal(stone.words_added, added, fx.id + ' words_added');
    assert.equal(stone.words_removed, removed, fx.id + ' words_removed');
    assert.equal(stone.content_hash, sha256(fx.content), fx.id + ' content_hash must be sha-256 of its content');
    const read = await store.readStone(FILE, fx.id);
    assert.equal(read.content, fx.content, fx.id + ' content round-trips');
    prev = fx.content;
  }
  const living = await store.readLiving(FILE);
  assert.equal(living.stone_id, 'st_0005');
  assert.equal(living.content, bySeq[4].content);
  assert.equal(living.content_hash, sha256(bySeq[4].content));
});

test('immutability: carves/restores/names never alter the original five stones; the row only grows', async () => {
  const store = await makeStore();
  const before = await stonesById(store);
  const snapshot = JSON.stringify([...before.values()].map((v) => v.stone));
  assert.equal(before.size, 5);
  const v5 = fixture.stones.find((s) => s.id === 'st_0005').content;
  await carveAt(store, v5 + '\nOne more line, carved later.\n', ROWAN, '2026-12-18T12:00:00');
  await store.restoreStone(FILE, 'st_0002', ROWAN);
  await store.nameStone(FILE, 'st_0004', 'The folded morning', 'steward');
  const after = await stonesById(store);
  assert.ok(after.size > before.size, 'row must only grow (was 5, now ' + after.size + ')');
  const beforeStones = JSON.parse(snapshot);
  for (const orig of beforeStones) {
    const now = after.get(orig.id);
    assert.ok(now, 'original stone ' + orig.id + ' must still exist');
    assert.equal(now.content, before.get(orig.id).content, orig.id + ' content byte-identical');
    assert.equal(now.stone.content_hash, orig.content_hash, orig.id + ' content_hash unchanged');
    assert.equal(now.stone.seq, orig.seq); assert.equal(now.stone.carved_at, orig.carved_at);
    assert.equal(now.stone.origin, orig.origin); assert.equal(now.stone.carver.name, orig.carver.name);
    if (orig.id !== 'st_0004') assert.equal(now.stone.name, orig.name, orig.id + ' name untouched');
  }
  assert.equal(after.get('st_0004').stone.name, 'The folded morning', 'the sanctioned naming is the only name change');
});

test('fold: two carves 30 s apart fold into ONE stone; a third 5 minutes later mints a new stone', async () => {
  const store = await makeStore();
  const v5 = fixture.stones.find((s) => s.id === 'st_0005').content;
  const cA = v5 + '\nA gull returns at noon.\n';
  const cB = v5 + '\nA gull returns at noon, twice.\n';
  const cC = v5 + '\nA gull returns at noon, twice. The light holds.\n';
  const n0 = (await store.listStones(FILE)).stones.length;
  await carveAt(store, cA, ROWAN, '2026-12-18T10:00:00');
  const rB = await carveAt(store, cB, ROWAN, '2026-12-18T10:00:30');
  const row1 = await store.listStones(FILE);
  assert.equal(row1.stones.length, n0 + 1, 'two settles 30 s apart must mint exactly ONE stone');
  const foldedStone = rB.stone || row1.stones[0];
  assert.ok(foldedStone.folded, 'folded stone must carry folded info');
  assert.equal(foldedStone.folded.settles, 2, 'folded.settles counts both settles');
  assert.ok(typeof foldedStone.folded.minutes === 'number' && foldedStone.folded.minutes >= 0 && foldedStone.folded.minutes < 2,
    'folded span ("carved over") covers the 30 s span, got minutes=' + foldedStone.folded.minutes);
  const foldedRead = await store.readStone(FILE, foldedStone.id);
  assert.equal(foldedRead.content, cB, 'folded stone holds the newest settle content');
  const living1 = await store.readLiving(FILE); assert.equal(living1.content, cB);
  await carveAt(store, cC, ROWAN, '2026-12-18T10:05:30');
  const row2 = await store.listStones(FILE);
  assert.equal(row2.stones.length, n0 + 2, 'a carve 5 minutes later must mint a new stone');
  assert.notEqual(row2.stones[0].id, foldedStone.id);
  const living2 = await store.readLiving(FILE); assert.equal(living2.content, cC);
});

test('nameStone: steward succeeds; reader/keeper refused steward-required; empty name refused', async () => {
  const store = await makeStore();
  const ok = await store.nameStone(FILE, 'st_0001', 'The first tide', 'steward');
  assert.ok(!ok.error, 'steward naming must succeed, got ' + JSON.stringify(ok));
  assert.equal((ok.stone || ok).name, 'The first tide');
  for (const role of ['reader', 'keeper']) {
    let refused = null;
    try { const r = await store.nameStone(FILE, 'st_0002', 'Nope', role); if (r && r.error) refused = r.error; }
    catch (e) { refused = String(e && e.message || e); }
    assert.ok(refused && String(refused).includes('steward-required'), role + ' must be refused with steward-required, got: ' + refused);
    const s = (await store.listStones(FILE)).stones.find((x) => x.id === 'st_0002');
    assert.equal(s.name, null, role + ' refusal must not change the name');
  }
  let emptyRefused = false;
  try { const r = await store.nameStone(FILE, 'st_0002', '', 'steward'); if (r && r.error) emptyRefused = true; if (r && !(r.error) && (r.stone || r).name === '') emptyRefused = false; }
  catch { emptyRefused = true; }
  assert.ok(emptyRefused, 'empty name must be refused');
  const s2 = (await store.listStones(FILE)).stones.find((x) => x.id === 'st_0002');
  assert.notEqual(s2.name, '', 'empty name must not be stored');
});

test('two-carvers: event names Tern and their stone; the three doors behave per CONTRACT 8.3', async (t) => {
  const theirs = fixture.two_carvers.their_stone;
  const v5 = fixture.stones.find((s) => s.id === 'st_0005').content;
  const LOCAL = v5.replace('and the sand keeps nothing back.', 'and the shore keeps every word I wrote.');
  assert.notEqual(LOCAL, v5);

  await t.test('event detection', async () => {
    const store = await makeStore({ withTwoCarvers: true });
    const ev = await store.twoCarversEvent(FILE, LOCAL, fixture.two_carvers.base_stone_id);
    assert.ok(ev, 'twoCarversEvent must be non-null when the living stone moved past the base');
    assert.equal(ev.other_carver.name, 'Tern');
    assert.equal(ev.other_carver.kind, 'agent');
    assert.equal(ev.their_stone_id, theirs.id);
    assert.ok(String(ev.carved_at).includes('09:05'), 'event carries their carved_at, got ' + ev.carved_at);
  });

  await t.test('keep-mine leaves their stone in the row under yours', async () => {
    const store = await makeStore({ withTwoCarvers: true });
    await store.resolveTwoCarvers(FILE, 'keep-mine', LOCAL, ROWAN, true);
    const living = await store.readLiving(FILE);
    assert.equal(living.content, LOCAL, 'local text carves on top');
    const row = await store.listStones(FILE);
    const theirStone = row.stones.find((s) => s.id === theirs.id);
    assert.ok(theirStone, "Tern's stone remains in the row");
    assert.equal(theirStone.content_hash, sha256(theirs.content));
    assert.ok(row.stones[0].id !== theirs.id, 'your stone is the newest, theirs under it');
    assert.equal(row.stones[0].origin, 'conflict-keep');
    const top = await store.readStone(FILE, row.stones[0].id);
    assert.equal(top.content, LOCAL);
  });

  await t.test('take-theirs with keepMineStone=true cuts a conflict-take stone holding your words', async () => {
    const store = await makeStore({ withTwoCarvers: true });
    await store.resolveTwoCarvers(FILE, 'take-theirs', LOCAL, ROWAN, true);
    const living = await store.readLiving(FILE);
    assert.equal(living.content, theirs.content, 'the page becomes their carving');
    const row = await store.listStones(FILE);
    const kept = row.stones.filter((s) => s.origin === 'conflict-take');
    assert.equal(kept.length, 1, 'exactly one conflict-take stone');
    const keptRead = await store.readStone(FILE, kept[0].id);
    assert.equal(keptRead.content, LOCAL, 'the conflict-take stone holds your words');
  });

  await t.test('take-theirs with keepMineStone=false cuts no conflict-take stone', async () => {
    const store = await makeStore({ withTwoCarvers: true });
    await store.resolveTwoCarvers(FILE, 'take-theirs', LOCAL, ROWAN, false);
    const living = await store.readLiving(FILE);
    assert.equal(living.content, theirs.content);
    const row = await store.listStones(FILE);
    assert.equal(row.stones.filter((s) => s.origin === 'conflict-take').length, 0);
  });

  await t.test('see-both changes nothing (row hash-identical before/after)', async () => {
    const store = await makeStore({ withTwoCarvers: true });
    const beforeRow = await store.listStones(FILE);
    const beforeLiving = await store.readLiving(FILE);
    const fingerprint = (r) => JSON.stringify(r.stones.map((s) => [s.id, s.content_hash]));
    const fpBefore = fingerprint(beforeRow);
    try { await store.resolveTwoCarvers(FILE, 'see-both', LOCAL, ROWAN, true); } catch {}
    const afterRow = await store.listStones(FILE);
    const afterLiving = await store.readLiving(FILE);
    assert.equal(fingerprint(afterRow), fpBefore, 'row identical after see-both');
    assert.equal(afterRow.living_stone_id, beforeRow.living_stone_id);
    assert.equal(afterLiving.content, beforeLiving.content);
    assert.equal(afterLiving.content_hash, beforeLiving.content_hash);
  });
});
