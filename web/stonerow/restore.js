// WS-8 W3 — Restore flow for the Stone Row (DESIGN.md \u00a78.4).
// Honest at every step: the dialog says exactly what will happen before
// anything acts, restore is additive (it cuts new stones, never deletes),
// the living stone is never fake-restored, a pending two-carvers meeting
// is never silently resolved, and a store error never loses the user's place.
// Dual export: Node (module.exports) + browser global `RunritRestore`.
"use strict";

(function (global) {
  var RESTORE_SENTENCE =
    "Restoring cuts a new stone; nothing is lost, and this can itself be undone.";
  var LIVING_MESSAGE =
    "This stone is the living file \u2014 there is nothing to restore.";
  var TWO_CARVERS_MESSAGE =
    "Two carvers are waiting to be settled above \u2014 settle that meeting " +
    "first, so no words are lost in the crossing.";

  var MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

  function pad2(n) { return (n < 10 ? "0" : "") + n; }

  // Times in words (DESIGN \u00a78.4 / CONTRACT): "today, 12:04", "yesterday, 21:12",
  // otherwise "17 Dec 2026, 21:12". Unparseable input is returned as-is.
  function timeInWords(carvedAt, now) {
    if (!carvedAt) return "";
    var d = carvedAt instanceof Date ? carvedAt : new Date(carvedAt);
    if (isNaN(d.getTime())) return String(carvedAt);
    var ref = now ? new Date(now) : new Date();
    var time = pad2(d.getHours()) + ":" + pad2(d.getMinutes());
    var startOf = function (x) { return new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); };
    var dayDiff = Math.round((startOf(ref) - startOf(d)) / 86400000);
    if (dayDiff === 0) return "today, " + time;
    if (dayDiff === 1) return "yesterday, " + time;
    return d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() + ", " + time;
  }

  function carverName(carver) {
    if (!carver) return "an unknown carver";
    if (typeof carver === "string") return carver;
    return carver.name || "an unknown carver";
  }

  function livingIdOf(store) {
    if (!store) return null;
    return store.living_stone_id || store.livingStoneId ||
      (store.living && (store.living.id || store.living.stone_id)) || null;
  }

  function twoCarversOf(store) {
    if (!store) return null;
    // Dialog pre-resolves an async/function twoCarversEvent into
    // twoCarversPending; a plain non-null property is honoured directly.
    if (store.twoCarversPending) return store.twoCarversPending;
    var v = store.twoCarversEvent;
    if (v && typeof v !== "function") return v;
    if (store.two_carvers_event) return store.two_carvers_event;
    return null;
  }

  function findStone(store, stoneId) {
    var stones = (store && store.stones) || [];
    for (var i = 0; i < stones.length; i++) if (stones[i].id === stoneId) return stones[i];
    return null;
  }

  // Pure logic, separable from the DOM and testable in Node.
  // planRestore(store, fileId, stoneId) -> { ok, reason?, steps: [strings] }
  // `store` here is a synchronous snapshot: { living_stone_id, stones,
  // twoCarversEvent (value, not function) } \u2014 the dialog builds that
  // snapshot from the async store before calling this.
  function planRestore(store, fileId, stoneId) {
    var two = twoCarversOf(store);
    if (two) {
      return { ok: false, reason: "two-carvers-pending", steps: [TWO_CARVERS_MESSAGE] };
    }
    var livingId = livingIdOf(store);
    if (livingId && stoneId === livingId) {
      return { ok: false, reason: "already-living", steps: [LIVING_MESSAGE] };
    }
    var stone = findStone(store, stoneId);
    if (store && Array.isArray(store.stones) && store.stones.length && !stone) {
      return { ok: false, reason: "stone-not-found",
        steps: ["That stone is not in this file's Stone Row \u2014 there is nothing to restore."] };
    }
    var who = stone ? carverName(stone.carver) : "the chosen carver";
    var when = stone ? timeInWords(stone.carved_at) : "";
    var chosen = when ? who + "'s stone of " + when : "the chosen stone";
    return {
      ok: true,
      steps: [
        "First, the current living text becomes a stone of its own: Before the restore.",
        "Then " + chosen + " becomes the living file.",
        "That becoming is cut as a new stone, so the restore itself stands in the Row.",
        RESTORE_SENTENCE
      ]
    };
  }

  function successMessage(stone) {
    var when = stone ? timeInWords(stone.carved_at) : "";
    return "Restored. The words of " + when +
      " are the living file now. What stood there a breath ago stands as " +
      "its own stone, and can itself be restored.";
  }

  function errorWords(err) {
    if (!err) return "The restore did not happen. Your place is kept \u2014 try again.";
    var msg = typeof err === "string" ? err : (err.message || err.error || String(err));
    return "The restore did not happen: " + msg + " Your place is kept \u2014 nothing was changed.";
  }

  // ---- DOM dialog (browser only) ----
  function ensureLiveRegion(doc) {
    var live = doc.getElementById("runrit-restore-live");
    if (!live) {
      live = doc.createElement("div");
      live.id = "runrit-restore-live";
      live.className = "runrit-restore-live";
      live.setAttribute("aria-live", "polite");
      live.setAttribute("role", "status");
      doc.body.appendChild(live);
    }
    return live;
  }

  async function resolveSnapshot(store, fileId, stone) {
    var snap = { living_stone_id: livingIdOf(store), stones: null, twoCarversEvent: null };
    if (store && Array.isArray(store.stones)) snap.stones = store.stones;
    if (store && typeof store.listStones === "function") {
      try {
        var listed = await store.listStones(fileId);
        if (listed) {
          if (listed.living_stone_id) snap.living_stone_id = listed.living_stone_id;
          if (Array.isArray(listed.stones)) snap.stones = listed.stones;
        }
      } catch (e) { /* fall back to what we were handed */ }
    }
    if (!snap.living_stone_id && stone && stone.id && store && store._livingStoneId) snap.living_stone_id = store._livingStoneId;
    var tc = store ? store.twoCarversEvent : null;
    if (typeof tc === "function") {
      try { snap.twoCarversEvent = await tc.call(store, fileId); } catch (e) { snap.twoCarversEvent = null; }
    } else if (tc) snap.twoCarversEvent = tc;
    if (!snap.stones && stone) snap.stones = [stone];
    return snap;
  }

  async function openRestoreDialog(opts) {
    opts = opts || {};
    var store = opts.store, fileId = opts.fileId, stone = opts.stone;
    var carver = opts.carver, onDone = opts.onDone;
    if (typeof document === "undefined") throw new Error("openRestoreDialog needs a DOM");
    var doc = document;
    var invoker = doc.activeElement;
    var snap = await resolveSnapshot(store, fileId, stone);
    // If the caller knows the living stone via the stone object itself, honour it.
    if (stone && stone.is_living) snap.living_stone_id = stone.id;
    var plan = planRestore(snap, fileId, stone && stone.id);
    var live = ensureLiveRegion(doc);

    var overlay = doc.createElement("div");
    overlay.className = "runrit-restore-overlay";
    var dialog = doc.createElement("div");
    dialog.className = "runrit-restore-dialog";
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-labelledby", "runrit-restore-title");
    dialog.tabIndex = -1;

    var title = doc.createElement("h2");
    title.id = "runrit-restore-title";
    title.textContent = "Restore this stone";
    dialog.appendChild(title);

    var body = doc.createElement("div");
    body.className = "runrit-restore-body";
    dialog.appendChild(body);

    var errorBox = doc.createElement("p");
    errorBox.className = "runrit-restore-error";
    errorBox.setAttribute("role", "alert");
    errorBox.hidden = true;
    dialog.appendChild(errorBox);

    var doors = doc.createElement("div");
    doors.className = "runrit-restore-doors";
    dialog.appendChild(doors);
    overlay.appendChild(dialog);
    doc.body.appendChild(overlay);

    var closed = false;
    function close() {
      if (closed) return; closed = true;
      doc.removeEventListener("keydown", onKey, true);
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      if (invoker && typeof invoker.focus === "function") invoker.focus();
    }
    function onKey(ev) {
      if (ev.key === "Escape" || ev.key === "Esc") { ev.preventDefault(); close(); }
    }
    doc.addEventListener("keydown", onKey, true);

    function addDoor(label, className, handler) {
      var b = doc.createElement("button");
      b.type = "button"; b.textContent = label; b.className = className;
      b.addEventListener("click", handler); doors.appendChild(b); return b;
    }
    function para(text) { var p = doc.createElement("p"); p.textContent = text; body.appendChild(p); return p; }

    if (!plan.ok && plan.reason === "already-living") {
      para(LIVING_MESSAGE);
      addDoor("Close", "runrit-restore-door", close);
    } else if (!plan.ok && plan.reason === "two-carvers-pending") {
      para(TWO_CARVERS_MESSAGE);
      addDoor("Close", "runrit-restore-door", close);
    } else if (!plan.ok) {
      para(plan.steps[0]);
      addDoor("Close", "runrit-restore-door", close);
    } else {
      para(RESTORE_SENTENCE);
      var list = doc.createElement("ol");
      plan.steps.slice(0, 3).forEach(function (s) {
        var li = doc.createElement("li"); li.textContent = s; list.appendChild(li);
      });
      body.appendChild(list);
      var busy = false;
      var restoreBtn;
      async function attempt() {
        if (busy) return; busy = true;
        if (restoreBtn) { restoreBtn.disabled = true; restoreBtn.textContent = "Restoring\u2026"; }
        errorBox.hidden = true;
        try {
          var result = await store.restoreStone(fileId, stone.id, carver);
          if (result && result.error) throw new Error(result.error);
          var msg = successMessage(stone);
          live.textContent = msg;
          var payload = {
            pre_restore_stone: result && result.pre_restore_stone,
            new_stone: result && result.new_stone
          };
          close();
          if (typeof onDone === "function") onDone(payload);
        } catch (err) {
          busy = false;
          // Law 3: the dialog stays, the user's place is never lost.
          errorBox.textContent = errorWords(err); errorBox.hidden = false;
          if (restoreBtn) { restoreBtn.disabled = false; restoreBtn.textContent = "Try again"; restoreBtn.focus(); }
        }
      }
      restoreBtn = addDoor("Restore this stone", "runrit-restore-door runrit-restore-door--violet", attempt);
      addDoor("Not yet", "runrit-restore-door", close);
    }
    dialog.focus();
    return { close: close, dialog: dialog, plan: plan };
  }

  var api = {
    openRestoreDialog: openRestoreDialog,
    planRestore: planRestore,
    timeInWords: timeInWords,
    successMessage: successMessage,
    RESTORE_SENTENCE: RESTORE_SENTENCE,
    LIVING_MESSAGE: LIVING_MESSAGE,
    TWO_CARVERS_MESSAGE: TWO_CARVERS_MESSAGE
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  global.RunritRestore = api;
})(typeof window !== "undefined" ? window : globalThis);
