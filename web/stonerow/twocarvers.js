// WS-8 W6 — Two carvers banner and its three doors (DESIGN.md §8.3).
// Dual-export: Node-testable logic (module.exports) + browser global
// `RunritTwoCarvers`. No state change on "see-both"; resolution goes
// through store.resolveTwoCarvers exactly as CONTRACT.md specifies:
//   resolveTwoCarvers(fileId, choice, localContent, carver, keepMineStone)
"use strict";

const TWO_CARVERS_WORD = "Two carvers \u2014 see the Stone Row";
const DOORS = ["see-both", "keep-mine", "take-theirs"];

function pad2(n) { return String(n).padStart(2, "0"); }

function timeInWords(carvedAt, now) {
  const d = carvedAt instanceof Date ? carvedAt : new Date(carvedAt);
  const ref = now instanceof Date ? now : (now ? new Date(now) : new Date());
  if (isNaN(d.getTime())) return String(carvedAt);
  const hm = pad2(d.getHours()) + ":" + pad2(d.getMinutes());
  const sameDay = d.getFullYear() === ref.getFullYear() && d.getMonth() === ref.getMonth() && d.getDate() === ref.getDate();
  if (sameDay) return hm;
  const yest = new Date(ref.getFullYear(), ref.getMonth(), ref.getDate() - 1);
  if (d.getFullYear() === yest.getFullYear() && d.getMonth() === yest.getMonth() && d.getDate() === yest.getDate()) return "yesterday, " + hm;
  return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()) + ", " + hm;
}

function carverOf(event) {
  if (!event) return { name: "Another carver", kind: "person" };
  return event.other_carver || event.carver || event.otherCarver || { name: "Another carver", kind: "person" };
}
function theirStoneIdOf(event) {
  if (!event) return null;
  return event.their_stone_id || event.theirStoneId || (event.their_stone && event.their_stone.id) || null;
}

function bannerModel(event, now) {
  const carver = carverOf(event);
  const at = event ? (event.carved_at || (event.their_stone && event.their_stone.carved_at)) : null;
  const text = carver.name + " carved this file at " + timeInWords(at, now) + " while you were writing. Your words are untouched.";
  return { text: text, doors: DOORS.slice() };
}

function carvingWordTwoCarvers() { return TWO_CARVERS_WORD; }
function setCarvingWordTwoCarvers(element) {
  if (element) element.textContent = TWO_CARVERS_WORD;
  return TWO_CARVERS_WORD;
}

function resolveLocal(getLocalContent) {
  return typeof getLocalContent === "function" ? getLocalContent() : getLocalContent;
}
function resolveCarver(getCarver) {
  return typeof getCarver === "function" ? getCarver() : getCarver;
}

function renderBanner(container, opts) {
  if (!container) throw new Error("renderBanner: container is required");
  const o = opts || {};
  const store = o.store, fileId = o.fileId, event = o.event;
  const doc = container.ownerDocument || (typeof document !== "undefined" ? document : null);
  if (!doc) throw new Error("renderBanner: no document available");
  const model = bannerModel(event, o.now);
  const other = carverOf(event);
  const theirStoneId = theirStoneIdOf(event);

  const live = doc.createElement("div");
  live.className = "runrit-twocarvers-live";
  live.setAttribute("aria-live", "polite");
  live.setAttribute("role", "status");
  function announce(msg) { live.textContent = msg; }

  const banner = doc.createElement("div");
  banner.className = "runrit-twocarvers-banner";
  banner.setAttribute("role", "region");
  banner.setAttribute("aria-label", "Two carvers");

  const text = doc.createElement("p");
  text.className = "runrit-twocarvers-text";
  text.textContent = model.text;
  banner.appendChild(text);

  const doorsEl = doc.createElement("div");
  doorsEl.className = "runrit-twocarvers-doors";
  banner.appendChild(doorsEl);

  function fall() {
    if (banner.parentNode) banner.parentNode.removeChild(banner);
    else if (typeof banner.remove === "function") banner.remove();
  }

  function mkButton(label, door) {
    const b = doc.createElement("button");
    b.type = "button";
    b.className = "runrit-twocarvers-door";
    b.setAttribute("data-door", door);
    b.textContent = label;
    return b;
  }

  const seeBtn = mkButton("See both", "see-both");
  seeBtn.addEventListener("click", function () {
    if (typeof o.onSeeBoth === "function") o.onSeeBoth(theirStoneId, resolveLocal(o.getLocalContent));
  });
  doorsEl.appendChild(seeBtn);

  const keepBtn = mkButton("Keep mine as the newest stone", "keep-mine");
  keepBtn.addEventListener("click", async function () {
    const localContent = resolveLocal(o.getLocalContent);
    const carver = resolveCarver(o.getCarver);
    await store.resolveTwoCarvers(fileId, "keep-mine", localContent, carver, true);
    fall();
    announce("Your words stand as the newest stone. " + other.name + "'s stone remains in the Row, restorable.");
  });
  doorsEl.appendChild(keepBtn);

  const takeBtn = mkButton("Take theirs", "take-theirs");
  doorsEl.appendChild(takeBtn);

  const takePanel = doc.createElement("div");
  takePanel.className = "runrit-twocarvers-take-panel";
  takePanel.hidden = true;
  const label = doc.createElement("label");
  label.className = "runrit-twocarvers-keep-label";
  const checkbox = doc.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = true;
  checkbox.className = "runrit-twocarvers-keep-checkbox";
  label.appendChild(checkbox);
  const labelText = doc.createElement("span");
  labelText.textContent = "my words are kept as a stone too";
  label.appendChild(labelText);
  takePanel.appendChild(label);
  const confirmBtn = mkButton("Take theirs", "take-theirs-confirm");
  takePanel.appendChild(confirmBtn);
  banner.appendChild(takePanel);

  takeBtn.addEventListener("click", function () { takePanel.hidden = false; });

  confirmBtn.addEventListener("click", async function () {
    const localContent = resolveLocal(o.getLocalContent);
    const carver = resolveCarver(o.getCarver);
    const keep = !!checkbox.checked;
    const result = await store.resolveTwoCarvers(fileId, "take-theirs", localContent, carver, keep);
    let theirContent = null;
    if (result && typeof result.content === "string") theirContent = result.content;
    else if (result && typeof result.their_content === "string") theirContent = result.their_content;
    else if (store && typeof store.readStone === "function" && theirStoneId) {
      try { const r = await store.readStone(fileId, theirStoneId); if (r && typeof r.content === "string") theirContent = r.content; } catch (e) { /* keep null */ }
    } else if (store && typeof store.readLiving === "function") {
      try { const r = await store.readLiving(fileId); if (r && typeof r.content === "string") theirContent = r.content; } catch (e) { /* keep null */ }
    }
    fall();
    announce(keep
      ? "You took " + other.name + "'s words. Your words are kept as a stone too."
      : "You took " + other.name + "'s words. Your words were not kept as a stone.");
    if (typeof o.onResolved === "function") o.onResolved(theirContent);
  });

  container.appendChild(live);
  container.appendChild(banner);
  return { banner: banner, liveRegion: live, announce: announce, fall: fall, model: model };
}

const api = { bannerModel, renderBanner, carvingWordTwoCarvers, setCarvingWordTwoCarvers, TWO_CARVERS_WORD, CARVING_WORD_TWO_CARVERS: TWO_CARVERS_WORD, DOORS, timeInWords };
if (typeof module !== "undefined" && module.exports) module.exports = api;
if (typeof window !== "undefined") window.RunritTwoCarvers = api;
if (typeof globalThis !== "undefined") globalThis.RunritTwoCarvers = api;
