// httpsource.test.js — JS-WIRING: HttpSource over a fake fetch.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { HttpSource, mapServerState } from '../../web/rawbench/httpsource.js';
import { wordFor } from '../../web/rawbench/carveword.js';

function makeClock() {
  let now = 0; const timers = new Map(); let seq = 0;
  return {
    setTimeoutFn(fn, ms) { const id = ++seq; timers.set(id, { at: now + ms, fn }); return id; },
    clearTimeoutFn(id) { timers.delete(id); },
    advance(ms) { now += ms; for (;;) { const due = [...timers.entries()].filter(([, t]) => t.at <= now).sort((a, b) => a[1].at - b[1].at); if (!due.length) break; const [id, t] = due[0]; timers.delete(id); t.fn(); } },
  };
}
const flush = async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r)); };
const res = (body, over = {}) => ({ ok: over.ok ?? true, status: over.status ?? 200, text: async () => (typeof body === 'string' ? body : JSON.stringify(body)), json: async () => (typeof body === 'string' ? JSON.parse(body || 'null') : body) });

function makeServer() {
  const srv = { text: '# Doc\n', living: 'st_0001', offline: false, posts: [],
    stones: [{ stone_id: 'st_0001', carver: { name: 'Volmarr', kind: 'person' }, carved_at: '2026-12-17T10:00:00Z', note: null }] };
  srv.fetch = async (url, opts = {}) => {
    if (srv.offline) throw new Error('network down');
    if (url.endsWith('/raw')) return res(srv.text);
    if (url.endsWith('/stones')) return res(srv.stones);
    if (url.endsWith('/carve')) {
      const body = JSON.parse(opts.body); srv.posts.push(body);
      if (body.base_stone && body.base_stone !== srv.living) return res({ state: 'two_carvers' }, { ok: false, status: 409 });
      const stone = { stone_id: 'st_000' + (srv.stones.length + 1), carver: { name: 'Volmarr', kind: 'person' }, carved_at: '2026-12-18T09:30:00Z', note: null };
      srv.stones = [stone, ...srv.stones]; srv.living = stone.stone_id; srv.text = body.content;
      return res({ stone, state: 'settled' });
    }
    throw new Error('unexpected ' + url);
  };
  return srv;
}
function rig(srv) {
  const clock = makeClock();
  const src = new HttpSource({ fileId: 'F1', fetchFn: srv.fetch, debounceMs: 400, retryMs: 1000, setTimeoutFn: clock.setTimeoutFn, clearTimeoutFn: clock.clearTimeoutFn });
  const seen = []; src.subscribe((s) => seen.push(s.state));
  return { src, clock, seen };
}

test('mapServerState maps the server vocabulary onto the six §8.1 words', () => {
  assert.equal(mapServerState('settled'), 'settled');
  assert.equal(mapServerState('working'), 'carving');
  assert.equal(mapServerState('carving'), 'carving');
  assert.equal(mapServerState('dirty-waiting'), 'dirty');
  assert.equal(mapServerState('dirty'), 'dirty');
  assert.equal(mapServerState('held'), 'held');
  assert.equal(mapServerState('two_carvers'), 'two-carvers');
  assert.equal(mapServerState('failed'), 'failed');
  assert.equal(mapServerState('nonsense'), 'failed'); // never silence
  for (const st of ['settled', 'working', 'dirty-waiting', 'held', 'two_carvers', 'failed']) {
    assert.ok(wordFor(mapServerState(st), { time: '09:30:00' }).text.length > 0);
  }
  assert.equal(wordFor(mapServerState('two_carvers')).text, 'Two carvers — see the Stone Row');
});

test('load reads /raw and takes the base stone from /stones (newest first)', async () => {
  const srv = makeServer(); const { src } = rig(srv);
  const doc = await src.load();
  assert.equal(doc.text, '# Doc\n');
  assert.equal(src.baseStone, 'st_0001');
});

test('debounced carve: dirty -> carving -> settled, base_stone sent and advanced', async () => {
  const srv = makeServer(); const { src, clock, seen } = rig(srv);
  await src.load();
  src.scheduleCarve('# Doc\nmore\n');
  assert.equal(src.getState().state, 'dirty');
  clock.advance(399); await flush(); assert.equal(srv.posts.length, 0);
  clock.advance(1); await flush();
  assert.equal(srv.posts.length, 1);
  assert.equal(srv.posts[0].base_stone, 'st_0001');
  assert.equal(srv.posts[0].content, '# Doc\nmore\n');
  assert.equal(src.getState().state, 'settled');
  assert.equal(src.baseStone, 'st_0002');
  assert.deepEqual(seen, ['dirty', 'carving', 'settled']);
});

test('stale base -> two-carvers word, base NOT advanced, no silent overwrite', async () => {
  const srv = makeServer(); const { src, clock } = rig(srv);
  await src.load();
  srv.living = 'st_9999'; // another carver carved meanwhile
  src.scheduleCarve('my words\n');
  clock.advance(400); await flush();
  assert.equal(src.getState().state, 'two-carvers');
  assert.equal(wordFor(src.getState().state).text, 'Two carvers — see the Stone Row');
  assert.equal(src.baseStone, 'st_0001');
  assert.equal(srv.text, '# Doc\n'); // server text untouched by us
});

test('offline -> held, and the retry settles the same words', async () => {
  const srv = makeServer(); const { src, clock } = rig(srv);
  await src.load();
  srv.offline = true;
  src.scheduleCarve('held words\n');
  clock.advance(400); await flush();
  assert.equal(src.getState().state, 'held');
  assert.equal(wordFor('held').tone, 'gold');
  srv.offline = false;
  clock.advance(1000); await flush();
  assert.equal(src.getState().state, 'settled');
  assert.equal(srv.text, 'held words\n');
});
