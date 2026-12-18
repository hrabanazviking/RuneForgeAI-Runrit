// WS-8 HTTP store — implements web/stonerow/CONTRACT.md's store shape over
// the Runrit file endpoints (JS-WIRING; server side by INT-CORE):
//   GET  /file/<id>/stones  -> [ {stone_id, carver, carved_at, note} ] newest first
//   POST /file/<id>/restore JSON {stone_id} -> {stone}   (additive restore)
//   POST /file/<id>/carve   JSON {content, base_stone?} -> {stone, state}
//   GET  /file/<id>/raw     -> true bytes (the living content)
// panel.js / restore.js / twocarvers.js run unchanged against this store.
// Stone content and naming are served (final integration wave):
//   GET  /file/<id>/stones/<stone_id>        -> the stone's true bytes
//   POST /file/<id>/stones/<stone_id>/name   JSON {name} -> {stone, name}
// readStone returns { stone, content }; nameStone returns the server's
// answer (a 403 for a non-Steward hand is refused in plain words).
// restoreStone's pre_restore_stone is the stone that was living when the
// restore was asked for (the server cuts the true pre-restore stone).
// Dual export: Node CommonJS + browser global RunritHttpStore.
"use strict";
(function (global) {
  function deepCopy(o) { return o == null ? o : JSON.parse(JSON.stringify(o)); }
  function frozenCopy(o) { return o == null ? o : Object.freeze(deepCopy(o)); }
  function normCarver(c) {
    if (!c) return { name: "unknown", kind: "person" };
    if (typeof c === "string") return { name: c, kind: "person" };
    return { name: c.name || "unknown", kind: c.kind || "person" };
  }
  function normStone(row, fileId, seq) {
    if (!row) return null;
    return {
      id: row.stone_id != null ? row.stone_id : row.id,
      file_id: fileId,
      seq: seq != null ? seq : (row.seq || 0),
      carver: normCarver(row.carver),
      carved_at: row.carved_at || null,
      name: row.name != null ? row.name : null,
      note: row.note != null ? row.note : null,
      words_added: row.words_added || 0,
      words_removed: row.words_removed || 0,
      folded: row.folded || null,
      origin: row.origin || "carve",
      restored_from: row.restored_from || null,
      content_hash: row.content_hash || null,
    };
  }
  function createHttpStore(opts) {
    opts = opts || {};
    const fetchFn = opts.fetchFn || function () { return globalThis.fetch.apply(null, arguments); };
    const base = new Map();
    const pending = new Map();
    const url = (fileId, tail) => "/file/" + encodeURIComponent(fileId) + tail;
    async function json(res) { try { return await res.json(); } catch (e) { return null; } }
    async function listStones(fileId) {
      const res = await fetchFn(url(fileId, "/stones"));
      if (!res || res.ok === false) throw new Error("listStones failed");
      const data = await json(res);
      const rows = Array.isArray(data) ? data : ((data && data.stones) || []);
      const stones = rows.map((r, i) => frozenCopy(normStone(r, fileId, rows.length - i)));
      const living = stones.length ? stones[0].id : null;
      if (living) base.set(fileId, living);
      return frozenCopy({ file_id: fileId, living_stone_id: living, stones });
    }
    async function readLiving(fileId) {
      const res = await fetchFn(url(fileId, "/raw"));
      if (!res || res.ok === false) return frozenCopy({ error: "file-not-found" });
      const content = await res.text();
      const listed = await listStones(fileId).catch(() => null);
      return frozenCopy({ stone_id: listed ? listed.living_stone_id : null, content, content_hash: null });
    }
    async function readStone(fileId, stoneId) {
      const listed = await listStones(fileId).catch(() => null);
      const stone = listed ? listed.stones.find((s) => s.id === stoneId) : null;
      if (!stone) return frozenCopy({ error: "stone-not-found" });
      const res = await fetchFn(url(fileId, "/stones/" + encodeURIComponent(stoneId)));
      if (!res || res.ok === false) return frozenCopy({ error: "stone-not-found", stone });
      const content = await res.text();
      return frozenCopy({ stone, content });
    }
    async function carve(fileId, content, carver, carveOpts) {
      const body = { content: String(content) };
      const b = (carveOpts && carveOpts.base_stone) || base.get(fileId);
      if (b) body.base_stone = b;
      const res = await fetchFn(url(fileId, "/carve"), { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      const data = res ? await json(res) : null;
      const state = data ? String(data.state || "").toLowerCase() : "";
      if ((res && res.status === 409) || state === "two_carvers" || state === "two-carvers") {
        const listed = await listStones(fileId).catch(() => null);
        const newest = listed && listed.stones[0];
        if (newest) pending.set(fileId, { other_carver: newest.carver, carved_at: newest.carved_at, their_stone_id: newest.id });
        return frozenCopy({ error: "two-carvers", stone: null });
      }
      if (!res || res.ok === false || !data || !data.stone) return frozenCopy({ error: "carve-failed", stone: null });
      const stone = frozenCopy(normStone(data.stone, fileId));
      if (stone.id) base.set(fileId, stone.id);
      return frozenCopy({ stone });
    }
    async function restoreStone(fileId, stoneId, carver) {
      const before = await listStones(fileId);
      if (stoneId === before.living_stone_id) return frozenCopy({ error: "already-living" });
      const chosen = before.stones.find((s) => s.id === stoneId);
      if (!chosen) return frozenCopy({ error: "stone-not-found" });
      const preRestore = before.stones.find((s) => s.id === before.living_stone_id) || null;
      const res = await fetchFn(url(fileId, "/restore"), { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ stone_id: stoneId }) });
      const data = res ? await json(res) : null;
      if (!res || res.ok === false || !data || !data.stone) return frozenCopy({ error: "restore-failed" });
      const newStone = frozenCopy(normStone(data.stone, fileId));
      if (newStone.id) base.set(fileId, newStone.id);
      return frozenCopy({ pre_restore_stone: preRestore, new_stone: newStone });
    }
    async function nameStone(fileId, stoneId, name) {
      const res = await fetchFn(url(fileId, "/stones/" + encodeURIComponent(stoneId) + "/name"), { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ name: String(name) }) });
      const data = res ? await json(res) : null;
      if (!res || res.ok === false) return frozenCopy({ error: (data && data.error) || "name-failed" });
      return frozenCopy({ stone: data.stone, name: data.name });
    }
    async function twoCarversEvent(fileId, localContent, baseStoneId) {
      if (pending.has(fileId)) return frozenCopy(deepCopy(pending.get(fileId)));
      const baseId = baseStoneId || base.get(fileId);
      if (!baseId) return null;
      const listed = await listStones(fileId).catch(() => null);
      if (!listed || !listed.stones.length) return null;
      const newest = listed.stones[0];
      if (newest.id === baseId) return null;
      const ev = { other_carver: newest.carver, carved_at: newest.carved_at, their_stone_id: newest.id };
      pending.set(fileId, ev);
      return frozenCopy(deepCopy(ev));
    }
    async function resolveTwoCarvers(fileId, choice, localContent, carver, keepMineStone) {
      const ev = pending.get(fileId) || (await twoCarversEvent(fileId, localContent, null));
      if (!ev) return frozenCopy({ error: "no-two-carvers" });
      if (choice === "see-both") return frozenCopy({ stone: null, choice });
      if (choice === "keep-mine") {
        base.set(fileId, ev.their_stone_id);
        const r = await carve(fileId, localContent, carver, { base_stone: ev.their_stone_id });
        if (r.error) return r;
        pending.delete(fileId);
        return frozenCopy({ stone: r.stone, their_stone: null });
      }
      if (choice === "take-theirs") {
        let kept = null;
        if (keepMineStone) {
          base.set(fileId, ev.their_stone_id);
          const r = await carve(fileId, localContent, carver, { base_stone: ev.their_stone_id });
          if (!r.error) kept = r.stone;
        }
        const rr = await restoreStone(fileId, ev.their_stone_id, carver);
        if (rr.error) return rr;
        pending.delete(fileId);
        return frozenCopy({ stone: rr.new_stone, kept_mine_stone: kept, their_stone: rr.new_stone });
      }
      return frozenCopy({ error: "unknown-choice" });
    }
    return { listStones, readLiving, readStone, carve, restoreStone, nameStone, twoCarversEvent, resolveTwoCarvers, createHttpStore };
  }
  const api = Object.assign(createHttpStore(), { createHttpStore });
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  global.RunritHttpStore = api;
})(typeof window !== "undefined" ? window : globalThis);
