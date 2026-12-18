// WS-8 fixture store — implements web/stonerow/CONTRACT.md exactly.
// Dual export: Node CommonJS (module.exports) + browser global `RunritStore`.
// All functions are async (return Promises), per the contract.
"use strict";

const FOLD_MS = 60000;

function wordCounts(text) {
  const m = new Map();
  const words = String(text == null ? "" : text).split(/\s+/).filter(Boolean);
  for (const w of words) m.set(w, (m.get(w) || 0) + 1);
  return m;
}
function wordDiff(prev, next) {
  const a = wordCounts(prev), b = wordCounts(next);
  let added = 0, removed = 0;
  for (const [w, c] of b) { const d = c - (a.get(w) || 0); if (d > 0) added += d; }
  for (const [w, c] of a) { const d = c - (b.get(w) || 0); if (d > 0) removed += d; }
  return { words_added: added, words_removed: removed };
}
async function sha256Hex(text) {
  const s = String(text == null ? "" : text);
  try {
    if (typeof require === "function") {
      const c = require("crypto");
      if (c && c.createHash) return c.createHash("sha256").update(s, "utf8").digest("hex");
    }
  } catch (e) { /* fall through to subtle */ }
  const enc = new TextEncoder().encode(s);
  const buf = await globalThis.crypto.subtle.digest("SHA-256", enc);
  return Array.from(new Uint8Array(buf)).map(x => x.toString(16).padStart(2, "0")).join("");
}
function deepCopy(o) { return o == null ? o : JSON.parse(JSON.stringify(o)); }
function deepFreeze(o) {
  if (o && typeof o === "object" && !Object.isFrozen(o)) {
    Object.freeze(o);
    for (const k of Object.keys(o)) deepFreeze(o[k]);
  }
  return o;
}
function frozenCopy(o) { return deepFreeze(deepCopy(o)); }
function toMs(at) {
  if (at == null) return Date.now();
  if (typeof at === "number") return at;
  if (at instanceof Date) return at.getTime();
  const t = Date.parse(at); return Number.isNaN(t) ? Date.now() : t;
}
function toIso(at) { return new Date(toMs(at)).toISOString(); }
function padSeq(seq) { return "st_" + String(seq).padStart(4, "0"); }
function sameCarver(a, b) { return !!a && !!b && a.name === b.name && a.kind === b.kind; }
function publicStone(s) {
  return frozenCopy({
    id: s.id, file_id: s.file_id, seq: s.seq, carver: s.carver,
    carved_at: s.carved_at, name: s.name == null ? null : s.name,
    words_added: s.words_added, words_removed: s.words_removed,
    folded: s.folded ? { settles: s.folded.settles, minutes: s.folded.minutes } : null,
    origin: s.origin, restored_from: s.restored_from == null ? null : s.restored_from,
    content_hash: s.content_hash,
  });
}

function createStore() {
  // files: Map fileId -> { stones: [], contents: Map, living_id, pending: null|{stoneRaw, event}, foldStart: Map }
  const files = new Map();
  function getFile(fileId) { return files.get(fileId) || null; }
  function ensureFile(fileId) {
    if (!files.has(fileId)) files.set(fileId, { stones: [], contents: new Map(), living_id: null, pending: null, foldStart: new Map() });
    return files.get(fileId);
  }
  function newest(f) { return f.stones.length ? f.stones[f.stones.length - 1] : null; }
  function prevContentBefore(f, stone) {
    const idx = f.stones.indexOf(stone);
    if (idx <= 0) return idx === 0 ? "" : null;
    return f.contents.get(f.stones[idx - 1].id);
  }
  async function mintStone(f, fileId, content, carver, opts) {
    const prev = newest(f);
    const prevContent = prev ? f.contents.get(prev.id) : "";
    const seq = prev ? Math.max(...f.stones.map(s => s.seq)) + 1 : 1;
    const diff = wordDiff(prevContent, content);
    const atIso = opts && opts.at != null ? (typeof opts.at === "string" && opts.forceIso ? opts.at : toIso(opts.at)) : toIso(opts && opts.at);
    const stone = {
      id: (opts && opts.id) || padSeq(seq), file_id: fileId,
      seq: (opts && opts.seq != null) ? opts.seq : seq,
      carver: deepCopy(carver), carved_at: atIso,
      name: null, words_added: diff.words_added, words_removed: diff.words_removed,
      folded: null, origin: (opts && opts.origin) || "carve",
      restored_from: (opts && opts.restored_from) || null,
      content_hash: await sha256Hex(content),
    };
    // If a caller supplies an explicit seq, keep id/seq consistent unless id also supplied.
    f.stones.push(stone);
    f.contents.set(stone.id, String(content));
    f.foldStart.set(stone.id, toMs(stone.carved_at));
    f.living_id = stone.id;
    return stone;
  }

  async function seed(fixture, opts) {
    opts = opts || {};
    const fileId = fixture.file.id;
    const f = { stones: [], contents: new Map(), living_id: null, pending: null, foldStart: new Map() };
    files.set(fileId, f);
    let prevContent = "";
    for (const raw of fixture.stones) {
      const diff = wordDiff(prevContent, raw.content);
      const stone = {
        id: raw.id, file_id: fileId, seq: raw.seq, carver: deepCopy(raw.carver),
        carved_at: raw.carved_at, name: raw.name == null ? null : raw.name,
        words_added: diff.words_added, words_removed: diff.words_removed,
        folded: raw.folded ? deepCopy(raw.folded) : null,
        origin: raw.origin || "carve", restored_from: raw.restored_from || null,
        content_hash: await sha256Hex(raw.content),
      };
      f.stones.push(stone);
      f.contents.set(stone.id, String(raw.content));
      const startOffset = stone.folded ? stone.folded.minutes * 60000 : 0;
      f.foldStart.set(stone.id, toMs(stone.carved_at) - startOffset);
      prevContent = String(raw.content);
    }
    f.living_id = fixture.living_stone_id;
    if (opts.withTwoCarvers && fixture.two_carvers) {
      const their = fixture.two_carvers.their_stone;
      f.pending = {
        stoneRaw: deepCopy(their),
        event: { other_carver: deepCopy(their.carver), carved_at: their.carved_at, their_stone_id: their.id },
      };
    }
    return listStones(fileId);
  }

  async function listStones(fileId) {
    const f = getFile(fileId);
    if (!f) return frozenCopy({ file_id: fileId, living_stone_id: null, stones: [] });
    const stones = [...f.stones].sort((a, b) => b.seq - a.seq).map(publicStone);
    return frozenCopy({ file_id: fileId, living_stone_id: f.living_id, stones });
  }

  async function readLiving(fileId) {
    const f = getFile(fileId);
    if (!f || !f.living_id) return frozenCopy({ error: "file-not-found" });
    const stone = f.stones.find(s => s.id === f.living_id);
    return frozenCopy({ stone_id: stone.id, content: f.contents.get(stone.id), content_hash: stone.content_hash });
  }

  async function readStone(fileId, stoneId) {
    const f = getFile(fileId);
    const stone = f ? f.stones.find(s => s.id === stoneId) : null;
    if (!stone) return frozenCopy({ error: "stone-not-found" });
    return frozenCopy({ stone: publicStone(stone), content: f.contents.get(stone.id) });
  }

  async function carve(fileId, content, carver, opts) {
    opts = opts || {};
    const f = ensureFile(fileId);
    const atMs = opts.at != null ? toMs(opts.at) : Date.now();
    const atIso = new Date(atMs).toISOString();
    const cur = newest(f);
    if (cur && sameCarver(cur.carver, carver) && (atMs - toMs(cur.carved_at)) < FOLD_MS && (atMs - toMs(cur.carved_at)) >= 0) {
      const prevContent = prevContentBefore(f, cur);
      const diff = wordDiff(prevContent == null ? "" : prevContent, content);
      cur.words_added = diff.words_added; cur.words_removed = diff.words_removed;
      cur.content_hash = await sha256Hex(content);
      const start = f.foldStart.has(cur.id) ? f.foldStart.get(cur.id) : toMs(cur.carved_at);
      const settles = (cur.folded ? cur.folded.settles : 1) + 1;
      const minutes = Math.floor((atMs - start) / 60000);
      cur.folded = { settles, minutes };
      cur.carved_at = atIso;
      f.contents.set(cur.id, String(content));
      f.living_id = cur.id;
      return frozenCopy({ stone: publicStone(cur) });
    }
    const stone = await mintStone(f, fileId, content, carver, { at: atIso, origin: opts.origin || "carve", forceIso: true });
    return frozenCopy({ stone: publicStone(stone) });
  }

  async function restoreStone(fileId, stoneId, carver) {
    const f = getFile(fileId);
    if (!f) return frozenCopy({ error: "file-not-found" });
    if (stoneId === f.living_id) return frozenCopy({ error: "already-living" });
    const chosen = f.stones.find(s => s.id === stoneId);
    if (!chosen) return frozenCopy({ error: "stone-not-found" });
    const oldLivingContent = f.contents.get(f.living_id);
    const chosenContent = f.contents.get(stoneId);
    const nowIso = toIso();
    const pre = await mintStone(f, fileId, oldLivingContent, carver, { at: nowIso, origin: "pre-restore", forceIso: true });
    const fresh = await mintStone(f, fileId, chosenContent, carver, { at: nowIso, origin: "restore", restored_from: stoneId, forceIso: true });
    f.living_id = fresh.id;
    return frozenCopy({ pre_restore_stone: publicStone(pre), new_stone: publicStone(fresh) });
  }

  async function nameStone(fileId, stoneId, name, actorRole) {
    if (actorRole !== "steward") return frozenCopy({ error: "steward-required" });
    if (name == null || String(name).trim() === "") return frozenCopy({ error: "name-required" });
    const f = getFile(fileId);
    const stone = f ? f.stones.find(s => s.id === stoneId) : null;
    if (!stone) return frozenCopy({ error: "stone-not-found" });
    stone.name = String(name);
    return frozenCopy({ stone: publicStone(stone) });
  }

  async function twoCarversEvent(fileId, localContent, baseStoneId) {
    const f = getFile(fileId);
    if (!f || !f.pending) return null;
    return frozenCopy(deepCopy(f.pending.event));
  }

  async function joinPending(f, fileId, reassignIfClash) {
    const raw = f.pending.stoneRaw;
    let id = raw.id, seq = raw.seq;
    const clash = f.stones.some(s => s.id === id || s.seq === seq);
    if (clash && reassignIfClash) {
      seq = Math.max(...f.stones.map(s => s.seq)) + 1; id = padSeq(seq);
    }
    const stone = await mintStone(f, fileId, raw.content, raw.carver, { at: raw.carved_at, origin: raw.origin || "carve", id, seq, forceIso: true });
    stone.carved_at = raw.carved_at;
    stone.name = raw.name == null ? null : raw.name;
    stone.folded = raw.folded ? deepCopy(raw.folded) : null;
    return stone;
  }

  async function resolveTwoCarvers(fileId, choice, localContent, carver, keepMineStone) {
    const f = getFile(fileId);
    if (!f || !f.pending) return frozenCopy({ error: "no-two-carvers" });
    if (choice === "see-both") {
      return frozenCopy({ stone: null, choice });
    }
    if (choice === "keep-mine") {
      const theirs = await joinPending(f, fileId, false);
      const mine = await mintStone(f, fileId, localContent, carver, { at: toIso(), origin: "conflict-keep", forceIso: true });
      f.pending = null; f.living_id = mine.id;
      return frozenCopy({ stone: publicStone(mine), their_stone: publicStone(theirs) });
    }
    if (choice === "take-theirs") {
      let kept = null;
      if (keepMineStone) {
        kept = await mintStone(f, fileId, localContent, carver, { at: toIso(), origin: "conflict-take", forceIso: true });
      }
      const theirs = await joinPending(f, fileId, !!keepMineStone);
      f.pending = null; f.living_id = theirs.id;
      return frozenCopy({ stone: publicStone(theirs), kept_mine_stone: kept ? publicStone(kept) : null, their_stone: publicStone(theirs) });
    }
    return frozenCopy({ error: "unknown-choice" });
  }

  return { FOLD_MS, seed, listStones, readLiving, readStone, carve, restoreStone, nameStone, twoCarversEvent, resolveTwoCarvers };
}

const defaultStore = createStore();
const api = Object.assign({}, defaultStore, { createStore, FOLD_MS });
if (typeof module !== "undefined" && module.exports) { module.exports = api; }
if (typeof globalThis !== "undefined") { globalThis.RunritStore = api; }
