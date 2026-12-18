// plugin-lists.js — the lists block plugin for the Rúnrit fair view (WS-5).
//
// Dependency-free vanilla ES module. This file imports nothing: the fair-view
// parser (parse.js, WS-5 W1) registers it by calling
// registerBlockPlugin(listsPlugin). The plugin follows the WS-5 parse
// contract:
//   tryParse(lines, i, ctx) -> { node, next } | null
//   render(node, ctx, api)  -> string | null
// Every AST node carries srcLine/srcEnd (1-based, inclusive). Item content is
// parsed through ctx.parseBlocks(contentLines, firstLineNo) so nested lists,
// paragraphs and fences inside items recurse through the full parser with
// honest line numbers.
//
// Task items (DESIGN.md §6.6): the one sanctioned fair-view edit. A task item
// renders a real checkbox carrying data-src-line and data-check-col, where
// checkCol is the 0-based index, in the item's first source line exactly as
// written, of the character inside the task brackets — the fair view writes
// the x back into the source at that exact column.

const MARKER_RE = /^( *)([-*+]|\d{1,9}[.)])( +)(.*)$/;
const FENCE_RE = /^(`{3,}|~{3,})/;

function matchMarker(line) {
  const m = MARKER_RE.exec(line);
  if (!m) return null;
  const indent = m[1].length;
  if (indent > 3) return null; // 4+ spaces of indent is an indented code block
  const marker = m[2];
  const ordered = /^\d/.test(marker);
  return {
    indent,
    marker,
    ordered,
    start: ordered ? parseInt(marker, 10) : null,
    spaces: m[3].length,
    rest: m[4],
    // Column where the item's content begins on this line.
    contentIndent: indent + marker.length + m[3].length,
  };
}

function isBlank(line) {
  return line.trim() === '';
}

function indentOf(line) {
  let n = 0;
  while (n < line.length && line[n] === ' ') n += 1;
  return n;
}

// A line starts a sibling item of the list being collected when it carries a
// marker of the same ordered-ness at the list's base indent.
function isSiblingItem(line, baseIndent, ordered) {
  const m = matchMarker(line);
  return m !== null && m.indent === baseIndent && m.ordered === ordered;
}

function tryParse(lines, i, ctx) {
  const first = matchMarker(lines[i]);
  if (!first) return null;
  const baseIndent = first.indent;
  const ordered = first.ordered;
  const items = [];
  let j = i;

  while (j < lines.length) {
    const head = matchMarker(lines[j]);
    if (!head || head.indent !== baseIndent || head.ordered !== ordered) break;
    const itemSrcLine = j + 1; // 1-based line of this item within lines[]
    const contentIndent = head.contentIndent;

    // --- task detection -----------------------------------------------------
    // Task syntax: [ ], [x] or [X] immediately after the marker and ONE space.
    // checkCol indexes the character inside the brackets in the raw line.
    let task = null;
    let firstContent = head.rest;
    if (head.spaces === 1) {
      const tm = /^\[([ xX])\]/.exec(head.rest);
      if (tm) {
        const bracketCol = head.indent + head.marker.length + 1;
        task = { checked: tm[1] !== ' ', checkCol: bracketCol + 1 };
        firstContent = head.rest.slice(3);
        if (firstContent.startsWith(' ')) firstContent = firstContent.slice(1);
      }
    }

    // --- collect the item's content lines -----------------------------------
    const content = [firstContent];
    let itemEnd = j; // 0-based index of the last line owned by this item
    let k = j + 1;
    let fence = null; // { ch, len } while a fenced code block is open
    const noteFence = (text) => {
      const fm = FENCE_RE.exec(text);
      if (!fm) return;
      if (!fence) fence = { ch: fm[1][0], len: fm[1].length };
      else if (fm[1][0] === fence.ch && fm[1].length >= fence.len) fence = null;
    };
    noteFence(firstContent);

    while (k < lines.length) {
      const line = lines[k];
      if (fence) {
        // Inside a fence every line belongs to the item verbatim-ish (dedent
        // when the content indent is present), even lines that look like
        // list items at the base indent.
        content.push(indentOf(line) >= contentIndent ? line.slice(contentIndent) : line);
        noteFence(content[content.length - 1]);
        itemEnd = k;
        k += 1;
        continue;
      }
      if (isBlank(line)) {
        // Look past the blank run: the item continues only if what follows
        // is indented content; a sibling item ends this item (loose list);
        // anything else ends the list. Trailing blanks are never owned.
        let n = k;
        while (n < lines.length && isBlank(lines[n])) n += 1;
        if (n >= lines.length) { k = n; break; }
        const after = lines[n];
        if (isSiblingItem(after, baseIndent, ordered)) break;
        if (indentOf(after) >= contentIndent && !isBlank(after)) {
          for (let b = k; b < n; b += 1) content.push('');
          k = n;
          continue;
        }
        break;
      }
      if (isSiblingItem(line, baseIndent, ordered)) break;
      if (indentOf(line) >= contentIndent) {
        const text = line.slice(contentIndent);
        content.push(text);
        noteFence(text);
        itemEnd = k;
        k += 1;
        continue;
      }
      break; // unindented, non-item line: the list (and item) ends here
    }

    // Trim trailing blank content lines (they were separators, not content).
    while (content.length > 1 && isBlank(content[content.length - 1])) content.pop();
    if (content.length === 1 && isBlank(content[0])) content.pop();

    const absFirst = (ctx && typeof ctx.firstLineNo === 'number') ? ctx.firstLineNo : 1;
    const srcLine = absFirst + (itemSrcLine - 1);
    const srcEnd = absFirst + itemEnd;
    const children = content.length && ctx && typeof ctx.parseBlocks === 'function'
      ? ctx.parseBlocks(content, srcLine)
      : [];
    items.push({ srcLine, srcEnd, task, children });
    j = itemEnd + 1;
    // Skip blank separators between items; if the next non-blank is not a
    // sibling item the outer loop's head check will end the list.
    while (j < lines.length && isBlank(lines[j])) {
      // Only skip the blanks if a sibling item actually follows.
      let n = j;
      while (n < lines.length && isBlank(lines[n])) n += 1;
      if (n < lines.length && isSiblingItem(lines[n], baseIndent, ordered)) { j = n; } else { break; }
      break;
    }
    if (j < lines.length && !isSiblingItem(lines[j], baseIndent, ordered) && !isBlank(lines[j])) break;
    if (j >= lines.length) break;
    if (isBlank(lines[j])) break;
  }

  if (!items.length) return null;
  const absFirst = (ctx && typeof ctx.firstLineNo === 'number') ? ctx.firstLineNo : 1;
  const node = {
    type: 'list',
    ordered,
    start: ordered ? first.start : null,
    srcLine: absFirst + i,
    srcEnd: items[items.length - 1].srcEnd,
    items,
  };
  const next = (items[items.length - 1].srcEnd - absFirst) + 1;
  return { node, next };
}

function stripWrappingParagraph(html) {
  if (!html.startsWith('<p')) return html;
  const openEnd = html.indexOf('>');
  if (openEnd === -1) return html;
  const close = html.lastIndexOf('</p>');
  if (close === -1 || close < openEnd) return html;
  // Only unwrap when the whole string is that one paragraph.
  if (html.slice(close) !== '</p>' && html.slice(close).trim() !== '</p>') return html;
  return html.slice(openEnd + 1, close);
}

function unwrapFirstParagraph(html) {
  if (!html.startsWith('<p')) return html;
  const openEnd = html.indexOf('>');
  if (openEnd === -1) return html;
  const close = html.indexOf('</p>');
  if (close === -1) return html;
  return html.slice(openEnd + 1, close) + html.slice(close + 4);
}

// WS-5 integration fix: render.js puts a block's own ᚱ glyph inside its <p>;
// when an item unwraps its first paragraph, that glyph would duplicate the
// item's glyph (same line). Drop the unwrapped paragraph's leading glyph
// when it names the item's own line — the item's glyph remains the anchor.
function dropDupGlyph(html, line) {
  const prefix = '<span class="src-anchor" data-goto-line="' + line + '"';
  if (!html.startsWith(prefix)) return html;
  const end = html.indexOf('</span>');
  return end === -1 ? html : html.slice(end + 7);
}

function render(node, ctx, api) {
  const tag = node.ordered ? 'ol' : 'ul';
  const startAttr = node.ordered ? ` start="${node.start == null ? 1 : node.start}"` : '';
  let out = `<${tag}${startAttr}>`;
  for (const item of node.items) {
    const cls = item.task ? ' class="task-item"' : '';
    out += `<li data-src-line="${item.srcLine}" data-src-end="${item.srcEnd}"${cls}>`;
    out += api.glyph(item);
    if (item.task) {
      out += `<input type="checkbox" class="task-box" data-src-line="${item.srcLine}" data-check-col="${item.task.checkCol}"${item.task.checked ? ' checked' : ''}>`;
    }
    let body = api.renderBlocks(item.children, ctx);
    if (item.task) {
      body = dropDupGlyph(unwrapFirstParagraph(body), item.srcLine);
    } else if (item.children.length === 1) {
      body = dropDupGlyph(stripWrappingParagraph(body), item.srcLine);
    }
    out += body;
    out += '</li>';
  }
  out += `</${tag}>`;
  return out;
}

export const listsPlugin = { name: 'lists', tryParse, render };
export const plugin = listsPlugin;
export default listsPlugin;
