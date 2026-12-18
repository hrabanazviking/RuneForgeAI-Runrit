// httpsource.js — the Raw Bench's real Carve seam (JS-WIRING, Rúnrit).
//
// Implements the SAME DocumentSource / CarveWord state-source seam as
// FixtureSource in carveword.js ({ getState(), subscribe(fn) } plus the
// frame's set(state, ctx) driving shape), but backed by the file HTTP
// endpoints (coordinator's endpoint contract, implemented server-side by
// INT-CORE):
//   GET  /file/<id>/raw     -> true bytes (text/plain)
//   POST /file/<id>/carve   JSON {content, base_stone?}
//                           -> JSON {stone, state}
//   GET  /file/<id>/stones  -> JSON [ {stone_id, carver, carved_at, note} ]
//                              newest first
//
// State mapping to the six DESIGN §8.1 Carving words (carveword.js
// CARVE_STATES): settled / carving (the server's "working") / dirty
// (the server's "dirty-waiting") / held / two-carvers / failed.
// A 409-style refusal — HTTP 409, or a JSON body whose state is
// "two_carvers" / "two-carvers", or a stale-base refusal — maps to the
// two-carvers word, NEVER a silent overwrite: the local words stay in
// the model and the base stone is not advanced. A network failure maps
// to held, and the pending carve is retried until it settles.
//
// Vanilla ES module, no dependencies. fetch is injectable for Node tests.

export function mapServerState(serverState) {
  switch (String(serverState ?? '').trim().toLowerCase()) {
    case 'settled': case 'carved': case 'ok': return 'settled';
    case 'carving': case 'working': return 'carving';
    case 'dirty': case 'dirty-waiting': case 'dirty_waiting': case 'waiting': return 'dirty';
    case 'held': case 'offline': return 'held';
    case 'two_carvers': case 'two-carvers': case 'two carvers': case 'conflict': case 'stale': case 'stale-base': case 'stale_base': return 'two-carvers';
    case 'failed': case 'error': return 'failed';
    default: return 'failed'; // never silence (carveword.js's own rule)
  }
}

function timeOf(carvedAt) {
  if (!carvedAt) return '';
  const d = new Date(carvedAt);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString('en-GB', { hour12: false });
}

export class HttpSource {
  constructor({ fileId, fetchFn, debounceMs = 400, retryMs = 1500, setTimeoutFn = setTimeout, clearTimeoutFn = clearTimeout } = {}) {
    if (!fileId) throw new TypeError('HttpSource: fileId is required');
    this.fileId = String(fileId);
    this._fetch = fetchFn || ((...a) => globalThis.fetch(...a));
    this._debounceMs = debounceMs;
    this._retryMs = retryMs;
    this._setTimeout = setTimeoutFn; this._clearTimeout = clearTimeoutFn;
    this._state = 'settled'; this._ctx = {};
    this._subscribers = new Set();
    this.baseStone = null;      // stone id the living file stood on at load / last settle
    this._pendingContent = null;
    this._debounceTimer = null; this._retryTimer = null;
    this._carving = false;
  }
  // --- CarveWord source seam (same shape as FixtureSource) ---
  getState() { return { state: this._state, ctx: { ...this._ctx } }; }
  set(state, ctx = {}) {
    this._state = state; this._ctx = { ...(ctx ?? {}) };
    const snap = this.getState();
    for (const fn of [...this._subscribers]) fn(snap);
  }
  subscribe(fn) {
    if (typeof fn !== 'function') throw new TypeError('HttpSource.subscribe: fn must be a function');
    this._subscribers.add(fn);
    return () => { this._subscribers.delete(fn); };
  }
  // --- DocumentSource seam ---
  async load() {
    const res = await this._fetch(`/file/${encodeURIComponent(this.fileId)}/raw`);
    if (!res || res.ok === false) throw new Error(`HttpSource.load: raw fetch failed (${res && res.status})`);
    const text = await res.text();
    try {
      const stones = await this.listStones();
      this.baseStone = stones.length ? (stones[0].stone_id ?? stones[0].id ?? null) : null;
    } catch { /* stones are advisory at load; the carve base is re-checked on carve */ }
    return { name: this.fileId, text };
  }
  async listStones() {
    const res = await this._fetch(`/file/${encodeURIComponent(this.fileId)}/stones`);
    if (!res || res.ok === false) throw new Error(`HttpSource.listStones: failed (${res && res.status})`);
    const data = await res.json();
    return Array.isArray(data) ? data : (data.stones || []);
  }
  // --- Carving ---
  scheduleCarve(content) {
    this._pendingContent = String(content);
    this.set('dirty');
    if (this._debounceTimer) this._clearTimeout(this._debounceTimer);
    this._debounceTimer = this._setTimeout(() => { this._debounceTimer = null; this._flush(); }, this._debounceMs);
  }
  carveNow(content) {
    if (content !== undefined) this._pendingContent = String(content);
    if (this._debounceTimer) { this._clearTimeout(this._debounceTimer); this._debounceTimer = null; }
    return this._flush();
  }
  async _flush() {
    if (this._carving || this._pendingContent == null) return;
    this._carving = true;
    const content = this._pendingContent;
    this.set('carving');
    try {
      const body = { content };
      if (this.baseStone) body.base_stone = this.baseStone;
      const res = await this._fetch(`/file/${encodeURIComponent(this.fileId)}/carve`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
      });
      let data = null;
      try { data = res && typeof res.json === 'function' ? await res.json() : null; } catch { data = null; }
      const conflict = (res && res.status === 409) || (data && mapServerState(data.state) === 'two-carvers');
      if (conflict) {
        // Two carvers: never overwrite. Base stays put; words stay local.
        this.set('two-carvers');
        return;
      }
      if (!res || res.ok === false) { this.set('failed'); return; }
      const mapped = mapServerState(data && data.state ? data.state : 'settled');
      if (mapped === 'two-carvers') { this.set('two-carvers'); return; }
      if (data && data.stone) this.baseStone = data.stone.stone_id ?? data.stone.id ?? this.baseStone;
      if (this._pendingContent === content) this._pendingContent = null;
      const time = data && data.stone ? timeOf(data.stone.carved_at) : '';
      this.set(mapped === 'settled' ? 'settled' : mapped, time ? { time } : {});
      if (this._pendingContent != null) this.scheduleCarve(this._pendingContent);
    } catch {
      // Offline / hall silent: held, and the same words retry until they settle.
      this.set('held');
      if (this._retryTimer) this._clearTimeout(this._retryTimer);
      this._retryTimer = this._setTimeout(() => { this._retryTimer = null; this._flush(); }, this._retryMs);
    } finally { this._carving = false; }
  }
}
