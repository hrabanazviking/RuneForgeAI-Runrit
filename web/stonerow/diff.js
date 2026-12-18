// WS-8 W4 — line/word diff + raw-lit compare (DESIGN.md §8.4).
// Dual export: Node CommonJS + browser global `RunritDiff`.
// No dependencies. All rendered text goes through textContent, never
// innerHTML, so a stone containing HTML renders as text, never markup.
"use strict";

// ---------------------------------------------------------------- lines --

function splitLines(text) {
  if (text === null || text === undefined) return [];
  var s = String(text);
  if (s === "") return [];
  return s.split("\n");
}

// Full-table LCS backtrack. Only called when the table is affordable
// (see TABLE_CELL_CAP in diffArrays).
function tableOps(a, b) {
  var n = a.length, m = b.length;
  var w = m + 1;
  var dp = new Uint32Array((n + 1) * w);
  for (var i = n - 1; i >= 0; i--) {
    for (var j = m - 1; j >= 0; j--) {
      dp[i * w + j] = a[i] === b[j]
        ? dp[(i + 1) * w + j + 1] + 1
        : Math.max(dp[(i + 1) * w + j], dp[i * w + j + 1]);
    }
  }
  var ops = [];
  var x = 0, y = 0;
  while (x < n && y < m) {
    if (a[x] === b[y]) { ops.push({ type: "same", value: a[x] }); x++; y++; }
    else if (dp[(x + 1) * w + y] >= dp[x * w + y + 1]) { ops.push({ type: "del", value: a[x] }); x++; }
    else { ops.push({ type: "add", value: b[y] }); y++; }
  }
  while (x < n) { ops.push({ type: "del", value: a[x] }); x++; }
  while (y < m) { ops.push({ type: "add", value: b[y] }); y++; }
  return ops;
}

// One LCS-length row for a[a0..a1) against b[b0..b1), O(b-range) memory.
function lcsRow(a, a0, a1, b, b0, b1) {
  var m = b1 - b0;
  var prev = new Uint32Array(m + 1);
  var cur = new Uint32Array(m + 1);
  for (var i = a0; i < a1; i++) {
    cur[0] = 0;
    for (var j = 0; j < m; j++) {
      cur[j + 1] = a[i] === b[b0 + j]
        ? prev[j] + 1
        : Math.max(prev[j + 1], cur[j]);
    }
    var t = prev; prev = cur; cur = t;
  }
  return prev;
}
function lcsRowRev(a, a0, a1, b, b0, b1) {
  var m = b1 - b0;
  var prev = new Uint32Array(m + 1);
  var cur = new Uint32Array(m + 1);
  for (var i = a1 - 1; i >= a0; i--) {
    cur[m] = 0;
    for (var j = m - 1; j >= 0; j--) {
      cur[j] = a[i] === b[b0 + j]
        ? prev[j + 1] + 1
        : Math.max(prev[j], cur[j + 1]);
    }
    var t = prev; prev = cur; cur = t;
  }
  return prev;
}

// Hirschberg divide-and-conquer: same LCS result as the full table, but
// O(min-range) memory instead of O(n*m). This is the large-file fallback.
function hirschbergOps(a, a0, a1, b, b0, b1, out) {
  var n = a1 - a0, m = b1 - b0;
  if (n === 0) { for (var j = b0; j < b1; j++) out.push({ type: "add", value: b[j] }); return; }
  if (m === 0) { for (var i = a0; i < a1; i++) out.push({ type: "del", value: a[i] }); return; }
  if (n === 1) {
    var idx = -1;
    for (var k = b0; k < b1; k++) { if (b[k] === a[a0]) { idx = k; break; } }
    if (idx === -1) {
      out.push({ type: "del", value: a[a0] });
      for (var j2 = b0; j2 < b1; j2++) out.push({ type: "add", value: b[j2] });
    } else {
      for (var j3 = b0; j3 < idx; j3++) out.push({ type: "add", value: b[j3] });
      out.push({ type: "same", value: a[a0] });
      for (var j4 = idx + 1; j4 < b1; j4++) out.push({ type: "add", value: b[j4] });
    }
    return;
  }
  if (n * m <= 4096) {
    var small = tableOps(a.slice(a0, a1), b.slice(b0, b1));
    for (var s = 0; s < small.length; s++) out.push(small[s]);
    return;
  }
  var aMid = a0 + Math.floor(n / 2);
  var fwd = lcsRow(a, a0, aMid, b, b0, b1);
  var rev = lcsRowRev(a, aMid, a1, b, b0, b1);
  var best = -1, bMid = b0;
  for (var t = 0; t <= m; t++) {
    var score = fwd[t] + rev[t];
    if (score > best) { best = score; bMid = b0 + t; }
  }
  hirschbergOps(a, a0, aMid, b, b0, bMid, out);
  hirschbergOps(a, aMid, a1, b, bMid, b1, out);
}

// Performance guard (task §W4): a full LCS table over two 10,000-line
// texts would allocate 100M+ cells. Common prefix/suffix are trimmed
// first (the common case in stone compares), and when the remaining
// table would exceed TABLE_CELL_CAP cells — in particular whenever BOTH
// texts exceed 4000 lines and share little — we fall back to the
// Hirschberg chunked/divide-and-conquer comparison above, which keeps
// memory linear. Correctness first: both paths return a true LCS diff.
var TABLE_CELL_CAP = 4000000; // 4M cells * 4 bytes = 16 MB, bounded.

function diffArrays(a, b) {
  var ops = [];
  var a0 = 0, b0 = 0, a1 = a.length, b1 = b.length;
  while (a0 < a1 && b0 < b1 && a[a0] === b[b0]) a0++, b0++;
  while (a1 > a0 && b1 > b0 && a[a1 - 1] === b[b1 - 1]) a1--, b1--;
  var i;
  for (i = 0; i < a0; i++) ops.push({ type: "same", value: a[i] });
  var n = a1 - a0, m = b1 - b0;
  if (n === 0) {
    for (i = b0; i < b1; i++) ops.push({ type: "add", value: b[i] });
  } else if (m === 0) {
    for (i = a0; i < a1; i++) ops.push({ type: "del", value: a[i] });
  } else if ((n + 1) * (m + 1) <= TABLE_CELL_CAP) {
    var mid = tableOps(a.slice(a0, a1), b.slice(b0, b1));
    for (i = 0; i < mid.length; i++) ops.push(mid[i]);
  } else {
    hirschbergOps(a, a0, a1, b, b0, b1, ops);
  }
  for (i = a1; i < a.length; i++) ops.push({ type: "same", value: a[i] });
  return ops;
}

function diffLines(aText, bText) {
  var ops = diffArrays(splitLines(aText), splitLines(bText));
  return ops.map(function (op) { return { type: op.type, line: op.value }; });
}

function pairBlocks(ops) {
  var blocks = [];
  var i = 0;
  while (i < ops.length) {
    if (ops[i].type === "same") {
      var lines = [];
      while (i < ops.length && ops[i].type === "same") { lines.push(ops[i].line); i++; }
      blocks.push({ type: "same", lines: lines });
    } else {
      var removed = [], added = [];
      while (i < ops.length && ops[i].type !== "same") {
        if (ops[i].type === "del") removed.push(ops[i].line); else added.push(ops[i].line);
        i++;
      }
      if (removed.length && added.length) blocks.push({ type: "changed", removed: removed, added: added });
      else if (removed.length) blocks.push({ type: "removed", lines: removed });
      else blocks.push({ type: "added", lines: added });
    }
  }
  return blocks;
}

// ---------------------------------------------------------------- words --

// Tokenise on word boundaries, whitespace attached to the token before it
// (a leading whitespace run is its own token), so tokens re-join exactly.
function tokenise(line) {
  if (!line) return [];
  return String(line).match(/\S+\s*|\s+/g) || [];
}

function diffWords(aLine, bLine) {
  var aTok = tokenise(aLine), bTok = tokenise(bLine);
  var ops = diffArrays(aTok, bTok);
  var a = [], b = [];
  ops.forEach(function (op) {
    if (op.type === "same") {
      a.push({ text: op.value, changed: false });
      b.push({ text: op.value, changed: false });
    } else if (op.type === "del") {
      a.push({ text: op.value, changed: true });
    } else {
      b.push({ text: op.value, changed: true });
    }
  });
  return { a: a, b: b };
}

// ------------------------------------------------------------- rendering --

function el(doc, tag, cls, text) {
  var node = doc.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function srOnly(doc, text) {
  var s = el(doc, "span", "sr-only", text);
  return s;
}

function lineRow(doc, kind, markChar, srText) {
  var row = el(doc, "div", "compare-line line-" + kind);
  var mark = el(doc, "span", "compare-mark", markChar || "");
  mark.setAttribute("aria-hidden", "true");
  row.appendChild(mark);
  if (srText) row.appendChild(srOnly(doc, srText));
  var content = el(doc, "span", "line-content");
  row.appendChild(content);
  row._content = content;
  return row;
}

function fillPlain(row, line) {
  row._content.textContent = line;
}

function fillWords(row, tokens, changedCls) {
  tokens.forEach(function (tok) {
    if (tok.changed) row._content.appendChild(el(row.ownerDocument, "span", changedCls, tok.text));
    else row._content.appendChild(documentText(row, tok.text));
  });
}
function documentText(row, text) {
  return row.ownerDocument.createTextNode(text);
}

function emptyRow(doc) {
  var row = el(doc, "div", "compare-line line-empty");
  row.setAttribute("aria-hidden", "true");
  row.appendChild(el(doc, "span", "compare-mark", ""));
  row.appendChild(el(doc, "span", "line-content", ""));
  return row;
}

function renderCompareRaw(container, aText, bText, aLabel, bLabel) {
  if (!container) throw new Error("renderCompareRaw: container required");
  var doc = container.ownerDocument || (typeof document !== "undefined" ? document : null);
  if (!doc) throw new Error("renderCompareRaw: no DOM document available");
  while (container.firstChild) container.removeChild(container.firstChild);
  container.classList.add("runrit-compare");

  var wrap = el(doc, "div", "compare-raw");
  var colA = el(doc, "section", "compare-col compare-col-a");
  var colB = el(doc, "section", "compare-col compare-col-b");
  colA.appendChild(el(doc, "h3", "compare-label", aLabel == null ? "" : String(aLabel)));
  colB.appendChild(el(doc, "h3", "compare-label", bLabel == null ? "" : String(bLabel)));
  var bodyA = el(doc, "div", "compare-body");
  var bodyB = el(doc, "div", "compare-body");
  colA.appendChild(bodyA); colB.appendChild(bodyB);
  wrap.appendChild(colA); wrap.appendChild(colB);
  container.appendChild(wrap);

  var blocks = pairBlocks(diffLines(aText, bText));
  blocks.forEach(function (block) {
    var i, rowA, rowB;
    if (block.type === "same") {
      for (i = 0; i < block.lines.length; i++) {
        rowA = lineRow(doc, "same", "", null); fillPlain(rowA, block.lines[i]); bodyA.appendChild(rowA);
        rowB = lineRow(doc, "same", "", null); fillPlain(rowB, block.lines[i]); bodyB.appendChild(rowB);
      }
    } else if (block.type === "removed") {
      for (i = 0; i < block.lines.length; i++) {
        rowA = lineRow(doc, "removed", "\u2212", "removed"); fillPlain(rowA, block.lines[i]); bodyA.appendChild(rowA);
        bodyB.appendChild(emptyRow(doc));
      }
    } else if (block.type === "added") {
      for (i = 0; i < block.lines.length; i++) {
        bodyA.appendChild(emptyRow(doc));
        rowB = lineRow(doc, "added", "+", "added"); fillPlain(rowB, block.lines[i]); bodyB.appendChild(rowB);
      }
    } else { // changed: pair lines index-wise, light the words inside
      var count = Math.max(block.removed.length, block.added.length);
      for (i = 0; i < count; i++) {
        var oldLine = i < block.removed.length ? block.removed[i] : null;
        var newLine = i < block.added.length ? block.added[i] : null;
        if (oldLine !== null && newLine !== null) {
          var words = diffWords(oldLine, newLine);
          rowA = lineRow(doc, "changed-del", "\u2212", "removed"); fillWords(rowA, words.a, "word-del"); bodyA.appendChild(rowA);
          rowB = lineRow(doc, "changed-add", "+", "added"); fillWords(rowB, words.b, "word-add"); bodyB.appendChild(rowB);
        } else if (oldLine !== null) {
          rowA = lineRow(doc, "removed", "\u2212", "removed"); fillPlain(rowA, oldLine); bodyA.appendChild(rowA);
          bodyB.appendChild(emptyRow(doc));
        } else {
          bodyA.appendChild(emptyRow(doc));
          rowB = lineRow(doc, "added", "+", "added"); fillPlain(rowB, newLine); bodyB.appendChild(rowB);
        }
      }
    }
  });
  return wrap;
}

var RunritDiff = {
  diffLines: diffLines,
  pairBlocks: pairBlocks,
  diffWords: diffWords,
  renderCompareRaw: renderCompareRaw,
  splitLines: splitLines,
  tokenise: tokenise
};

if (typeof module !== "undefined" && module.exports) module.exports = RunritDiff;
if (typeof window !== "undefined") window.RunritDiff = RunritDiff;
if (typeof globalThis !== "undefined") globalThis.RunritDiff = RunritDiff;
