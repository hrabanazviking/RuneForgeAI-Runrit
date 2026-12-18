// fairmd.js — PREP fair renderer for the Stone Row's compare-fair view (WS-8 W5).
//
// HAND-OFF NOTE (planned, not a divergence): this is a PREP renderer for the
// Stone Row's compare-fair view. WS-5 owns the production fair renderer;
// this is the smallest honest lens that lets compare-fair stand now, and it
// will be replaced by WS-5's renderer behind the same function shape
// (renderFair(mdText) -> HTML string).
//
// Subset (DESIGN.md §6.6 fair view, §4.2 formatted typography): ATX headings,
// paragraphs, unordered/ordered lists, task-list items (disabled checkboxes),
// blockquotes, fenced code blocks, horizontal rules. Inline: **bold**,
// *italic*, `code`, and [text](url) links — anchors only for relative, .md,
// or http(s) hrefs; any other href renders as plain text (no javascript:
// doors, ever). EVERY source character is HTML-escaped first; there is no
// raw HTML passthrough. Each block element carries data-src="<first source
// line number>" (§6.6 source-line anchoring) and class "fair-block";
// styling is compare.css's / the fair view's business, not this file's.
"use strict";

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Href policy: http(s), or a relative reference (no scheme, not
// protocol-relative). Anything else (javascript:, data:, vbscript:, //host,
// scheme-relative tricks) is refused and the link renders as plain text.
function hrefAllowed(href) {
  var h = String(href).trim();
  if (!h) return false;
  if (/^https?:\/\//i.test(h)) return true;
  if (/^\/\//.test(h)) return false;          // protocol-relative: refused
  if (/^[a-z][a-z0-9+.-]*:/i.test(h)) return false; // any other scheme: refused
  return true; // relative path / fragment / .md file
}

// Inline rendering. Input is RAW source; everything is escaped first, then
// the inline subset is applied to the escaped text (code spans are lifted
// out first so their contents are never re-interpreted).
function renderInline(raw) {
  var s = escapeHtml(raw);
  var spans = [];
  s = s.replace(/`([^`]+)`/g, function (m, code) {
    spans.push(code);
    return "\u0000" + (spans.length - 1) + "\u0000";
  });
  s = s.replace(/\[([^\]]+)\]\(([^()\s]+(?:\([^()]*\)[^()\s]*)*)(?:\s+&quot;[^&]*&quot;)?\)/g,
    function (m, text, url) {
      var href = url.replace(/&amp;/g, "&");
      if (!hrefAllowed(href)) return text; // plain text, no door
      return '<a href="' + escapeHtml(href) + '">' + text + "</a>";
    });
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  s = s.replace(/\u0000(\d+)\u0000/g, function (m, i) {
    return "<code>" + spans[Number(i)] + "</code>";
  });
  return s;
}

function isBlank(line) { return /^\s*$/.test(line); }

var RE_FENCE = /^\s*```/;
var RE_HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
var RE_HR = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;
var RE_QUOTE = /^\s*>\s?/;
var RE_UL = /^(\s*)[-*+]\s+(.*)$/;
var RE_OL = /^(\s*)\d+[.)]\s+(.*)$/;

function startsBlock(line) {
  return RE_FENCE.test(line) || RE_HEADING.test(line) || RE_HR.test(line) ||
    RE_QUOTE.test(line) || RE_UL.test(line) || RE_OL.test(line);
}

// Render a list run (consecutive list lines, already known to start at
// `start`) into one <ul>/<ol> block. Indentation deeper than the run's base
// indent nests a new list inside the previous item. Returns {html, next}.
function renderList(lines, start) {
  var first = lines[start];
  var baseIndent = (RE_UL.exec(first.text) || RE_OL.exec(first.text))[1].length;
  var ordered = RE_OL.test(first.text);
  var items = []; // {src, text, children: [html]}
  var i = start;
  while (i < lines.length) {
    var m = RE_UL.exec(lines[i].text) || RE_OL.exec(lines[i].text);
    if (!m) break;
    var indent = m[1].length;
    if (indent < baseIndent) break;
    if (indent > baseIndent && items.length) {
      var sub = renderList(lines, i);
      items[items.length - 1].children.push(sub.html);
      i = sub.next;
      continue;
    }
    if (RE_OL.test(lines[i].text) !== ordered) break;
    items.push({ src: lines[i].num, text: m[2], children: [] });
    i++;
  }
  var tag = ordered ? "ol" : "ul";
  var out = ["<" + tag + ' class="fair-block" data-src="' + first.num + '">'];
  items.forEach(function (it) {
    var task = /^\[( |x|X)\]\s+(.*)$/.exec(it.text);
    var inner;
    var liClass = "fair-block";
    if (task) {
      liClass += " fair-task";
      var checked = task[1].toLowerCase() === "x" ? " checked" : "";
      inner = '<input type="checkbox" disabled' + checked + "> " + renderInline(task[2]);
    } else {
      inner = renderInline(it.text);
    }
    out.push('<li class="' + liClass + '" data-src="' + it.src + '">' + inner +
      (it.children.length ? "\n" + it.children.join("\n") + "\n" : "") + "</li>");
  });
  out.push("</" + tag + ">");
  return { html: out.join("\n"), next: i };
}

// Block renderer over [{num, text}] lines. Returns [{src, html}].
function renderBlocks(lines) {
  var blocks = [];
  var i = 0;
  while (i < lines.length) {
    var line = lines[i];
    if (isBlank(line.text)) { i++; continue; }
    // Fenced code
    if (RE_FENCE.test(line.text)) {
      var code = [];
      var j = i + 1;
      while (j < lines.length && !RE_FENCE.test(lines[j].text)) { code.push(lines[j].text); j++; }
      blocks.push({ src: line.num, html: '<pre class="fair-block" data-src="' + line.num + '"><code>' + escapeHtml(code.join("\n")) + "</code></pre>" });
      i = (j < lines.length) ? j + 1 : j;
      continue;
    }
    // ATX heading
    var h = RE_HEADING.exec(line.text);
    if (h) {
      var lvl = h[1].length;
      blocks.push({ src: line.num, html: "<h" + lvl + ' class="fair-block" data-src="' + line.num + '">' + renderInline(h[2]) + "</h" + lvl + ">" });
      i++;
      continue;
    }
    // Horizontal rule
    if (RE_HR.test(line.text)) {
      blocks.push({ src: line.num, html: '<hr class="fair-block" data-src="' + line.num + '">' });
      i++;
      continue;
    }
    // Blockquote: strip the marker and render the inside as blocks (§6.6).
    if (RE_QUOTE.test(line.text)) {
      var inner = [];
      var q = i;
      while (q < lines.length && RE_QUOTE.test(lines[q].text)) {
        inner.push({ num: lines[q].num, text: lines[q].text.replace(RE_QUOTE, "") });
        q++;
      }
      var innerHtml = renderBlocks(inner).map(function (b) { return b.html; }).join("\n");
      blocks.push({ src: line.num, html: '<blockquote class="fair-block" data-src="' + line.num + '">' + innerHtml + "</blockquote>" });
      i = q;
      continue;
    }
    // Lists
    if (RE_UL.test(line.text) || RE_OL.test(line.text)) {
      var lst = renderList(lines, i);
      blocks.push({ src: line.num, html: lst.html });
      i = lst.next;
      continue;
    }
    // Paragraph: consecutive plain lines
    var para = [line.text];
    var p = i + 1;
    while (p < lines.length && !isBlank(lines[p].text) && !startsBlock(lines[p].text)) {
      para.push(lines[p].text);
      p++;
    }
    blocks.push({ src: line.num, html: '<p class="fair-block" data-src="' + line.num + '">' + para.map(renderInline).join("\n") + "</p>" });
    i = p;
  }
  return blocks;
}

function toLines(mdText) {
  return String(mdText == null ? "" : mdText).split(/\r\n|\r|\n/).map(function (text, idx) {
    return { num: idx + 1, text: text };
  });
}

function renderFairBlocks(mdText) { return renderBlocks(toLines(mdText)); }

function renderFair(mdText) {
  return renderFairBlocks(mdText).map(function (b) { return b.html; }).join("\n");
}

var RunritFair = { renderFair: renderFair, renderFairBlocks: renderFairBlocks, escapeHtml: escapeHtml };
if (typeof module !== "undefined" && module.exports) { module.exports = RunritFair; }
if (typeof window !== "undefined") { window.RunritFair = RunritFair; }
