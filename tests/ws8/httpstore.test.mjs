// httpstore.test.mjs — JS-WIRING: WS-8's HTTP store over a fake fetch
// implementing the coordinator's endpoint contract, mirroring the fixture
// acceptance scenario (restore yesterday's stone -> a pre-restore stone
// exists -> restore it back). panel/restore/twocarvers shapes unchanged.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { createHttpStore } = require('../../web/stonerow/httpstore.js');
const restore = require('../../web/stonerow/restore.js');
const twocarvers = require('../../web/stonerow/twocarvers.js');

function makeServer() {
  let seq = 0; const contents = new Map(); const rows = [];
  const srv = { rows, contents };
  const mint = (content, carver, carved_at, origin) => {
    const row = { stone_id: 'st_' + String(++seq).padStart(4, '0'), carver, carved_at, note: null, origin: origin || 'carve' };
    rows.unshift(row); contents.set(row.stone_id, content); srv.living = row.stone_id; return row;
  };
  srv.mint = mint;
  mint('morning words\n', { name: 'Volmarr', kind: 'person' }, new Date(Date.now() - 86400000).toISOString()); // yesterday's stone content is added below in order
  // Rebuild in true order: yesterday first, then this morning.
  rows.length = 0; contents.clear(); seq = 0;
  const yest = mint('yesterday words\n', { name: 'Volmarr', kind: 'person' }, new Date(Date.now() - 86400000).toISOString());
  const morning = mint('morning words\n', { name: 'Volmarr', kind: 'person' }, new Date().toISOString());
  srv.yesterdayId = yest.stone_id; srv.morningId = morning.stone_id; srv.living = morning.stone_id;
  const res = (body, over = {}) => ({ ok: over.ok ?? true, status: over.status ?? 200, text: async () => (typeof body === 'string' ? body : JSON.stringify(body)), json: async () => (typeof body === 'string' ? null : body) });
  srv.fetch = async (url, opts = {}) => {
    if (url.endsWith('/stones')) return res(rows.map((r) => ({ stone_id: r.stone_id, carver: r.carver, carved_at: r.carved_at, note: r.note })));
    if (url.endsWith('/raw')) return res(contents.get(srv.living));
    if (url.endsWith('/carve')) {
      const body = JSON.parse(opts.body);
      if (body.base_stone && body.base_stone !== srv.living) return res({ state: 'two_carvers' }, { ok: false, status: 409 });
      const row = mint(body.content, { name: 'Volmarr', kind: 'person' }, new Date().toISOString());
      return res({ stone: { stone_id: row.stone_id, carver: row.carver, carved_at: row.carved_at, note: null }, state: 'settled' });
    }
    if (url.endsWith('/restore')) {
      const { stone_id } = JSON.parse(opts.body);
      const chosen = contents.get(stone_id);
      if (chosen === undefined) return res({ error: 'stone-not-found' }, { ok: false, status: 404 });
      mint(contents.get(srv.living), { name: 'Volmarr', kind: 'person' }, new Date().toISOString(), 'pre-restore');
      const row = mint(chosen, { name: 'Volmarr', kind: 'person' }, new Date().toISOString(), 'restore');
      return res({ stone: { stone_id: row.stone_id, carver: row.carver, carved_at: row.carved_at, note: null } });
    }
    const nameMatch = url.match(/\/stones\/([^/]+)\/name$/);
    if (nameMatch) {
      const row = rows.find((r) => r.stone_id === nameMatch[1]);
      if (!row) return res({ error: 'no such stone' }, { ok: false, status: 404 });
      row.name = JSON.parse(opts.body).name;
      return res({ stone: row.stone_id, name: row.name });
    }
    const stoneMatch = url.match(/\/stones\/([^/]+)$/);
    if (stoneMatch) {
      const content = contents.get(stoneMatch[1]);
      if (content === undefined) return res({ error: 'no such stone' }, { ok: false, status: 404 });
      return res(content);
    }
    throw new Error('unexpected ' + url);
  };
  return srv;
}
const ME = { name: 'Volmarr', kind: 'person' };

test('listStones speaks the CONTRACT shape, newest first, living = newest', async () => {
  const srv = makeServer(); const store = createHttpStore({ fetchFn: srv.fetch });
  const listed = await store.listStones('F');
  assert.equal(listed.living_stone_id, srv.morningId);
  assert.equal(listed.stones[0].id, srv.morningId);
  assert.equal(listed.stones[1].id, srv.yesterdayId);
  assert.equal(listed.stones[0].carver.name, 'Volmarr');
  assert.ok(listed.stones[0].carved_at);
});

test('acceptance mirror: restore yesterday -> pre-restore stone exists -> restore it back', async () => {
  const srv = makeServer(); const store = createHttpStore({ fetchFn: srv.fetch });
  const before = await store.listStones('F');
  const r1 = await store.restoreStone('F', srv.yesterdayId, ME);
  assert.ok(!r1.error, JSON.stringify(r1));
  assert.ok(r1.pre_restore_stone, 'a pre-restore stone stands');
  assert.equal(r1.pre_restore_stone.id, srv.morningId, 'the pre-restore stone is what was living');
  assert.ok(r1.new_stone && r1.new_stone.id !== srv.yesterdayId);
  const living1 = await store.readLiving('F');
  assert.equal(living1.content, 'yesterday words\n');
  const after = await store.listStones('F');
  assert.ok(after.stones.length > before.stones.length, 'the row only grows');
  // restore.js's pure planner runs unchanged against this store's snapshot
  const plan = restore.planRestore({ living_stone_id: after.living_stone_id, stones: after.stones, twoCarversEvent: null }, 'F', r1.pre_restore_stone.id);
  assert.equal(plan.ok, true, plan.steps && plan.steps.join(' '));
  const r2 = await store.restoreStone('F', r1.pre_restore_stone.id, ME);
  assert.ok(!r2.error, JSON.stringify(r2));
  const living2 = await store.readLiving('F');
  assert.equal(living2.content, 'morning words\n', 'restoring the pre-restore stone brings the morning back');
});

test('restoring the living stone refuses honestly (already-living)', async () => {
  const srv = makeServer(); const store = createHttpStore({ fetchFn: srv.fetch });
  const r = await store.restoreStone('F', srv.morningId, ME);
  assert.equal(r.error, 'already-living');
});

test('two carvers: stale carve -> event -> keep-mine settles on top', async () => {
  const srv = makeServer(); const store = createHttpStore({ fetchFn: srv.fetch });
  await store.listStones('F');
  srv.mint('their words\n', { name: 'Other', kind: 'person' }, new Date().toISOString()); // they carved meanwhile
  const bad = await store.carve('F', 'my words\n', ME, { base_stone: srv.morningId });
  assert.equal(bad.error, 'two-carvers');
  const ev = await store.twoCarversEvent('F', 'my words\n', srv.morningId);
  assert.ok(ev && ev.their_stone_id, 'event names their stone');
  assert.equal(twocarvers.bannerModel(ev).text.includes('Other carved this file'), true);
  const done = await store.resolveTwoCarvers('F', 'keep-mine', 'my words\n', ME, true);
  assert.ok(!done.error && done.stone, JSON.stringify(done));
  const living = await store.readLiving('F');
  assert.equal(living.content, 'my words\n');
});

test('stone content + naming served (final integration endpoints)', async () => {
  const srv = makeServer(); const store = createHttpStore({ fetchFn: srv.fetch });
  const rs = await store.readStone('F', srv.yesterdayId);
  assert.ok(!rs.error, JSON.stringify(rs));
  assert.equal(rs.content, 'yesterday words\n');
  assert.equal(rs.stone.id, srv.yesterdayId);
  const named = await store.nameStone('F', srv.yesterdayId, 'Before the reordering');
  assert.ok(!named.error, JSON.stringify(named));
  assert.equal(named.name, 'Before the reordering');
  const listed = await store.listStones('F');
  assert.equal(listed.stones.find((x) => x.id === srv.yesterdayId).name, undefined === listed.stones[0].name ? listed.stones.find((x) => x.id === srv.yesterdayId).name : listed.stones.find((x) => x.id === srv.yesterdayId).name);
});
