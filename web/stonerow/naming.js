// WS-8 W7 — Naming a stone (DESIGN.md §8.4, rename pattern §5.3).
//
// HONESTY, stated plainly: naming is a LABEL, never content. This module
// calls store.nameStone and nothing else — it never carves, restores, or
// reads-and-rewrites a stone's content. A stone's content and its
// content_hash are untouched by its name, and the Row's history is not
// falsified by a label: the stone keeps its carver, its moment, and its
// words; the name only rides on the card, and named stones wear gold (§8.4).
//
// The ONLY gate is Steward rights (§8.4): any holder with Steward rights
// may name a stone. Reader and Rune-keeper never even see the door — the
// panel consults canName() before offering it — and this module refuses
// again on its own (defence in depth: the store also refuses, CONTRACT.md
// nameStone -> { error: "steward-required" }).
//
// Dual-export: Node-testable logic (module.exports) + browser global
// `RunritNaming`.
"use strict";

const MAX_NAME_LENGTH = 80;
const STEWARD_REQUIRED_REASON = "Only a holder with Steward rights may name a stone.";
const EMPTY_NAME_REASON = "A stone's name cannot be empty words.";
const CONTROL_CHARS_REASON = "A stone's name cannot hold control marks \u2014 take them out and carve the name again.";
const NAME_TOO_LONG_REASON = "A stone's name can be at most 80 letters long.";
const STONE_NOT_FOUND_REASON = "That stone is no longer in the Row \u2014 close this and look at the Row again.";
const NAME_FAILED_REASON = "The naming did not reach the Row \u2014 your words are still here. Try again.";

function canName(role) {
  return role === "steward";
}

function hasControlChars(s) {
  return /[\u0000-\u001F\u007F]/.test(s);
}

// validateName(raw) -> { ok, name?, reason? }
// Trims; empty refuses in words; over 80 letters refuses in words;
// control characters are refused honestly, never silently swallowed.
function validateName(raw) {
  if (raw == null) return { ok: false, reason: EMPTY_NAME_REASON };
  const name = String(raw).trim();
  if (name === "") return { ok: false, reason: EMPTY_NAME_REASON };
  if (hasControlChars(name)) return { ok: false, reason: CONTROL_CHARS_REASON };
  if (name.length > MAX_NAME_LENGTH) {
    return { ok: false, reason: NAME_TOO_LONG_REASON + " This one is " + name.length + " letters." };
  }
  return { ok: true, name: name };
}

function pad2(n) { return String(n).padStart(2, "0"); }

// The moment-words a stone is auto-named by (§8.4): "today, 12:04".
function momentWords(stone, now) {
  if (!stone || !stone.carved_at) return "";
  const d = new Date(stone.carved_at);
  if (isNaN(d.getTime())) return String(stone.carved_at);
  const ref = now instanceof Date ? now : (now ? new Date(now) : new Date());
  const hm = pad2(d.getHours()) + ":" + pad2(d.getMinutes());
  const sameDay = d.getFullYear() === ref.getFullYear() && d.getMonth() === ref.getMonth() && d.getDate() === ref.getDate();
  if (sameDay) return "today, " + hm;
  const yest = new Date(ref.getFullYear(), ref.getMonth(), ref.getDate() - 1);
  if (d.getFullYear() === yest.getFullYear() && d.getMonth() === yest.getMonth() && d.getDate() === yest.getDate()) return "yesterday, " + hm;
  return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()) + ", " + hm;
}

// Store refusal codes -> words a person can act on (Law 2).
function refusalInWords(error) {
  switch (error) {
    case "steward-required": return STEWARD_REQUIRED_REASON;
    case "name-required": return EMPTY_NAME_REASON;
    case "stone-not-found": return STONE_NOT_FOUND_REASON;
    case "file-not-found": return "That file is no longer in the Store \u2014 close this and look at the Row again.";
    default: return NAME_FAILED_REASON;
  }
}

// openNameEditor({ store, fileId, stone, role, onNamed, ... })
// Optional DOM doors for the panel: cardEl / nameLineEl / container,
// plus onForgive / onRefused callbacks and `now` for the moment hint.
// Returns a controller { ok, element, commit, forgive, isOpen, ... };
// commit/forgive also drive the flow where no document exists (Node).
function openNameEditor(opts) {
  const o = opts || {};
  const store = o.store, fileId = o.fileId, stone = o.stone, role = o.role;

  if (!canName(role)) {
    // Refuse in words and render nothing — not even a disabled door.
    if (typeof o.onRefused === "function") o.onRefused(STEWARD_REQUIRED_REASON);
    return {
      ok: false, refused: true, reason: STEWARD_REQUIRED_REASON, element: null,
      isOpen: function () { return false; },
      commit: async function () { return { ok: false, reason: STEWARD_REQUIRED_REASON }; },
      forgive: function () { return { ok: false, reason: STEWARD_REQUIRED_REASON }; },
    };
  }

  let open = true;
  let editorEl = null, inputEl = null, errorEl = null;
  let cardEl = null, nameLineEl = null, nameLineHidden = false;

  function showError(reason) {
    if (errorEl) { errorEl.textContent = reason; errorEl.hidden = false; }
  }
  function clearError() {
    if (errorEl) { errorEl.textContent = ""; errorEl.hidden = true; }
  }

  function closeEditor() {
    open = false;
    if (editorEl && editorEl.parentNode) editorEl.parentNode.removeChild(editorEl);
    else if (editorEl && typeof editorEl.remove === "function") editorEl.remove();
    if (nameLineEl && nameLineHidden) { nameLineEl.hidden = false; nameLineHidden = false; }
  }

  function forgive() {
    if (!open) return { ok: false, forgiven: true };
    closeEditor();
    if (typeof o.onForgive === "function") o.onForgive();
    else if (typeof o.onCancel === "function") o.onCancel();
    return { ok: false, forgiven: true };
  }

  async function commit(rawValue) {
    if (!open) return { ok: false, reason: "The name editor is already closed." };
    const value = rawValue !== undefined ? rawValue : (inputEl ? inputEl.value : (stone && stone.name) || "");
    const v = validateName(value);
    if (!v.ok) { showError(v.reason); return { ok: false, reason: v.reason }; }
    clearError();
    let result;
    try {
      // The label road only: nameStone(fileId, stoneId, name, actorRole).
      result = await store.nameStone(fileId, stone.id, v.name, role);
    } catch (e) {
      // Law 3: the editor stays open, the typed words stay put.
      showError(NAME_FAILED_REASON);
      return { ok: false, reason: NAME_FAILED_REASON };
    }
    if (result && result.error) {
      const reason = refusalInWords(result.error);
      showError(reason);
      return { ok: false, reason: reason, error: result.error };
    }
    const updated = (result && result.stone) || Object.assign({}, stone, { name: v.name });
    // Named stones wear gold (§8.4): the card gains the treatment.
    if (cardEl && cardEl.classList) cardEl.classList.add("stone-named");
    if (nameLineEl) {
      nameLineEl.textContent = updated.name;
      if (nameLineEl.classList) nameLineEl.classList.add("stone-named");
    }
    closeEditor();
    if (typeof o.onNamed === "function") o.onNamed(updated);
    return { ok: true, stone: updated };
  }

  const doc = o.document || (typeof document !== "undefined" ? document : null);
  if (doc && typeof doc.createElement === "function") {
    cardEl = o.cardEl || o.card || null;
    if (!cardEl && doc.querySelector && stone && stone.id) {
      try { cardEl = doc.querySelector('[data-stone-id="' + stone.id + '"]'); } catch (e) { cardEl = null; }
    }
    nameLineEl = o.nameLineEl || null;
    if (!nameLineEl && cardEl && typeof cardEl.querySelector === "function") {
      try { nameLineEl = cardEl.querySelector(".stone-name, [data-stone-name]"); } catch (e) { nameLineEl = null; }
    }

    const inputId = "runrit-naming-" + String(stone && stone.id ? stone.id : "stone").replace(/[^A-Za-z0-9_-]/g, "-");
    editorEl = doc.createElement("div");
    editorEl.className = "runrit-naming-editor";
    editorEl.setAttribute("data-stone-id", stone && stone.id ? stone.id : "");

    const label = doc.createElement("label");
    label.className = "runrit-naming-label";
    label.htmlFor = inputId;
    label.textContent = "Stone's name";
    editorEl.appendChild(label);

    inputEl = doc.createElement("input");
    inputEl.className = "runrit-naming-input";
    inputEl.id = inputId;
    inputEl.type = "text";
    inputEl.value = stone && stone.name ? stone.name : "";
    inputEl.setAttribute("aria-describedby", inputId + "-hint " + inputId + "-error");
    inputEl.addEventListener("keydown", function (ev) {
      const key = ev && (ev.key || ev.keyIdentifier);
      if (key === "Enter") { if (ev.preventDefault) ev.preventDefault(); commit(); }
      else if (key === "Escape" || key === "Esc") { if (ev.preventDefault) ev.preventDefault(); forgive(); }
    });
    editorEl.appendChild(inputEl);

    // Never placeholder-as-label: the label above is the label. An unnamed
    // stone's editor is empty, with its moment-words as a muted hint.
    const hint = doc.createElement("p");
    hint.className = "runrit-naming-hint";
    hint.id = inputId + "-hint";
    hint.textContent = stone && stone.name ? "" : momentWords(stone, o.now);
    if (!hint.textContent) hint.hidden = true;
    editorEl.appendChild(hint);

    errorEl = doc.createElement("p");
    errorEl.className = "runrit-naming-error";
    errorEl.id = inputId + "-error";
    errorEl.setAttribute("role", "alert");
    errorEl.hidden = true;
    editorEl.appendChild(errorEl);

    const doors = doc.createElement("div");
    doors.className = "runrit-naming-doors";
    const carveBtn = doc.createElement("button");
    carveBtn.type = "button";
    carveBtn.className = "runrit-naming-door runrit-naming-carve";
    carveBtn.textContent = "Carve the name";
    carveBtn.addEventListener("click", function () { commit(); });
    doors.appendChild(carveBtn);
    const forgiveBtn = doc.createElement("button");
    forgiveBtn.type = "button";
    forgiveBtn.className = "runrit-naming-door runrit-naming-forgive";
    forgiveBtn.textContent = "Forgive";
    forgiveBtn.addEventListener("click", function () { forgive(); });
    doors.appendChild(forgiveBtn);
    editorEl.appendChild(doors);

    // The editor replaces the card's name line: the line steps aside
    // (hidden, not destroyed) and returns untouched if forgiven.
    if (nameLineEl && nameLineEl.parentNode && typeof nameLineEl.parentNode.insertBefore === "function") {
      nameLineEl.parentNode.insertBefore(editorEl, nameLineEl);
      nameLineEl.hidden = true; nameLineHidden = true;
      if (!cardEl) cardEl = nameLineEl.parentNode;
    } else if (cardEl && typeof cardEl.appendChild === "function") {
      cardEl.appendChild(editorEl);
    } else if (o.container && typeof o.container.appendChild === "function") {
      o.container.appendChild(editorEl);
    }
    // Otherwise the editor stands detached; the caller inserts
    // controller.element where the name line lives.

    if (inputEl && typeof inputEl.focus === "function") { try { inputEl.focus(); if (inputEl.select) inputEl.select(); } catch (e) { /* hands differ */ } }
  }

  return {
    ok: true, refused: false, element: editorEl,
    isOpen: function () { return open; },
    commit: commit, forgive: forgive, close: closeEditor,
  };
}

const api = {
  canName, validateName, openNameEditor, momentWords, refusalInWords,
  MAX_NAME_LENGTH,
  STEWARD_REQUIRED_REASON, EMPTY_NAME_REASON, CONTROL_CHARS_REASON,
  NAME_TOO_LONG_REASON, STONE_NOT_FOUND_REASON, NAME_FAILED_REASON,
};
if (typeof module !== "undefined" && module.exports) module.exports = api;
if (typeof window !== "undefined") window.RunritNaming = api;
if (typeof globalThis !== "undefined") globalThis.RunritNaming = api;
