// compare-fair.js — the Stone Row's fair compare (WS-8 W5, DESIGN §8.4:
// "or — for the reader — the fair view of each").
//
// HAND-OFF NOTE (planned, not a divergence): the fair views here are drawn
// by fairmd.js, a PREP renderer. WS-5 owns the production fair renderer;
// fairmd.js is the smallest honest lens that lets compare-fair stand now,
// and it will be replaced by WS-5's renderer behind the same function
// shape. This file consumes only renderFairBlocks/renderFair, so the
// hand-off touches nothing here.
//
// renderCompareFair(container, aText, bText, aLabel, bLabel) renders both
// stones' fair views side by side under their labels and aligns blocks by
// source line (§6.6 data-src anchoring). When RunritDiff (W4) is present,
// its pairBlocks over the source lines marks blocks changed / added /
// removed with the house marks-and-words discipline: a tint class PLUS an
// sr-only word — colour never carries meaning alone (§8.4, CONTRACT.md).
//
// DEGRADATION: if RunritDiff is absent (or its pairBlocks shape is not one
// this file recognises), both columns render unmarked rather than wrongly
// marked. That is deliberate: an unmarked fair compare is honest; a
// mis-marked one would lie about another carver's words.
"use strict";

function fairApi() {
  if (typeof module !== "undefined" && module.exports && typeof require === "function") {
    try { return require("./fairmd.js"); } catch (e) { /* fall through */ }
  }
  if (typeof globalThis !== "undefined" && globalThis.RunritFair) return globalThis.RunritFair;
  return null;
}

function diffApi() {
  if (typeof globalThis !== "undefined" && globalThis.RunritDiff &&
      typeof globalThis.RunritDiff.pairBlocks === "function") {
    return globalThis.RunritDiff;
  }
  return null;
}

function esc(s) {
  var f = fairApi();
  if (f && typeof f.escapeHtml === "function") return f.escapeHtml(s);
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function blocksOf(text) {
  var f = fairApi();
  if (!f) return [];
  if (typeof f.renderFairBlocks === "function") return f.renderFairBlocks(text);
  // Fallback if only renderFair exists: one unanchored block per document.
  return [{ src: 1, html: f.renderFair(text) }];
}

function linesOf(text) { return String(text == null ? "" : text).split(/\r\n|\r|\n/); }

// Normalise one pairBlocks entry to {a: lineNo|null, b: lineNo|null, kind}
// where kind is "same" | "changed" | "added" | "removed". Returns null for
// shapes this file does not recognise (caller then degrades to unmarked).
function normPair(p) {
  if (!p || typeof p !== "object") return null;
  function lineOf(keysIdx, keysLine) {
    for (var k = 0; k < keysLine.length; k++) {
      if (typeof p[keysLine[k]] === "number") return p[keysLine[k]];
    }
    for (var j = 0; j < keysIdx.length; j++) {
      if (typeof p[keysIdx[j]] === "number") return p[keysIdx[j]] + 1; // 0-based index
    }
    return null;
  }
  var a = lineOf(["aIndex", "aIdx", "a_index"], ["aLine", "a_line", "aSrc", "a"]);
  var b = lineOf(["bIndex", "bIdx", "b_index"], ["bLine", "b_line", "bSrc", "b"]);
  var raw = String(p.status || p.type || p.kind || p.op || "").toLowerCase();
  var kind = null;
  if (/same|equal|unchanged|context/.test(raw)) kind = "same";
  else if (/chang|modif|replace/.test(raw)) kind = "changed";
  else if (/add|insert/.test(raw)) kind = "added";
  else if (/remov|delet/.test(raw)) kind = "removed";
  if (!kind) {
    if (a != null && b == null) kind = "removed";
    else if (a == null && b != null) kind = "added";
    else if (a != null && b != null) kind = "same";
  }
  if (!kind || (a == null && b == null)) return null;
  return { a: a, b: b, kind: kind };
}

// Map block start-lines to the set of marks touching their line range.
function marksForBlocks(blocks, markedLines) {
  var marks = {};
  for (var i = 0; i < blocks.length; i++) {
    var from = blocks[i].src;
    var to = (i + 1 < blocks.length) ? blocks[i + 1].src - 1 : Infinity;
    markedLines.forEach(function (kind, ln) {
      if (ln >= from && ln <= to) {
        if (!marks[from]) marks[from] = {};
        marks[from][kind] = true;
      }
    });
  }
  return marks;
}

var WORD = { changed: "changed", added: "added", removed: "removed" };

function markedHtml(block, kinds) {
  if (!kinds) return block.html;
  var list = Object.keys(kinds);
  if (!list.length) return block.html;
  var cls = list.map(function (k) { return "fair-" + k; }).join(" ");
  var words = list.map(function (k) {
    return '<span class="sr-only">(' + WORD[k] + ")</span>";
  }).join(" ");
  // Add the tint class(es) to the block's opening tag and lead with the
  // sr-only word(s), so the mark is text as well as tint.
  return block.html.replace(/^(<[a-z][a-z0-9]*)([^>]*?)class="([^"]*)"/,
    function (m, tag, pre, existing) { return tag + pre + 'class="' + existing + " " + cls + '"'; })
    .replace(/^(<[a-z][a-z0-9]*[^>]*>)/, "$1" + words + " ");
}

// Adapt W4's real diff API (diffLines -> pairBlocks over ops, yielding
// blocks of line texts) to the per-line pair entries normPair consumes.
// Added at integration by the WS-8 coordinator: compare-fair's first draft
// called pairBlocks(linesA, linesB), a shape W4 never shipped, so every
// fair compare silently degraded to unmarked. This adapter is the seam;
// it is proven live against the real diff in the WS-8 integration check.
function pairsFromDiff(diff, aText, bText) {
  if (typeof diff.diffLines !== "function" || typeof diff.pairBlocks !== "function") return null;
  var blocks = diff.pairBlocks(diff.diffLines(aText, bText));
  if (!Array.isArray(blocks)) return null;
  var pairs = [];
  var aNo = 0, bNo = 0;
  blocks.forEach(function (blk) {
    if (!blk || typeof blk !== "object") return;
    if (blk.type === "same") {
      (blk.lines || []).forEach(function () { aNo++; bNo++; pairs.push({ aLine: aNo, bLine: bNo, type: "same" }); });
    } else if (blk.type === "changed") {
      var rem = blk.removed || [], add = blk.added || [];
      var n = Math.max(rem.length, add.length);
      for (var i = 0; i < n; i++) {
        var aL = null, bL = null;
        if (i < rem.length) { aNo++; aL = aNo; }
        if (i < add.length) { bNo++; bL = bNo; }
        pairs.push({ aLine: aL, bLine: bL, type: (aL !== null && bL !== null) ? "changed" : (aL !== null ? "removed" : "added") });
      }
    } else if (blk.type === "added") {
      (blk.lines || []).forEach(function () { bNo++; pairs.push({ aLine: null, bLine: bNo, type: "added" }); });
    } else if (blk.type === "removed") {
      (blk.lines || []).forEach(function () { aNo++; pairs.push({ aLine: aNo, bLine: null, type: "removed" }); });
    }
  });
  return pairs;
}

function renderCompareFair(container, aText, bText, aLabel, bLabel) {
  var aBlocks = blocksOf(aText);
  var bBlocks = blocksOf(bText);
  var aMarks = null, bMarks = null;
  var diff = diffApi();
  if (diff) {
    try {
      var pairs = pairsFromDiff(diff, aText, bText);
      if (Array.isArray(pairs)) {
        var aMarked = new Map(), bMarked = new Map();
        var recognised = true;
        pairs.forEach(function (p) {
          var n = normPair(p);
          if (!n) { recognised = false; return; }
          if (n.kind === "changed") {
            if (n.a != null) aMarked.set(n.a, "changed");
            if (n.b != null) bMarked.set(n.b, "changed");
          } else if (n.kind === "removed" && n.a != null) aMarked.set(n.a, "removed");
          else if (n.kind === "added" && n.b != null) bMarked.set(n.b, "added");
        });
        if (recognised) {
          aMarks = marksForBlocks(aBlocks, aMarked);
          bMarks = marksForBlocks(bBlocks, bMarked);
        }
        // Unrecognised pair shape: degrade to unmarked (see header note).
      }
    } catch (e) {
      aMarks = bMarks = null; // a failing diff must never break the reading
    }
  }
  // No RunritDiff: both columns render unmarked (see header degradation note).
  function side(blocks, marks, label, sideCls) {
    var body = blocks.map(function (bl) {
      return marks ? markedHtml(bl, marks[bl.src]) : bl.html;
    }).join("\n");
    return '<section class="compare-fair-side ' + sideCls + '">' +
      '<h3 class="compare-fair-label">' + esc(label == null ? "" : label) + "</h3>" +
      '<div class="compare-fair-body">' + body + "</div></section>";
  }
  var html = '<div class="compare-fair">' +
    side(aBlocks, aMarks, aLabel, "compare-fair-a") +
    side(bBlocks, bMarks, bLabel, "compare-fair-b") + "</div>";
  if (container && typeof container === "object") container.innerHTML = html;
  return html;
}

var RunritCompareFair = { renderCompareFair: renderCompareFair };
if (typeof module !== "undefined" && module.exports) { module.exports = RunritCompareFair; }
if (typeof window !== "undefined") { window.RunritCompareFair = RunritCompareFair; }
