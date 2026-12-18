// anchors.js — WS-5 fair view: source anchoring (DESIGN §6.3, §6.6).
//
// Pure functions over the parser's AST. Every AST node carries
// srcLine/srcEnd (1-based, inclusive). flattenBlocks turns a document
// into the flat, document-ordered block list the fair view renders;
// blockAtLine maps a raw cursor/scroll line back to the block that
// owns it, so the Raw<->Fair toggle keeps scroll and cursor BY MEANING:
// you land on the block you were in, never on a guessed pixel offset.
//
// Vanilla ES module, no dependencies.

/**
 * Flatten a parsed document into its blocks, depth-first, in document
 * order. A blockquote contributes itself, then its children (depth+1).
 * A list contributes itself, then for each item a pseudo-block for the
 * item (depth+1) followed by the item's children (depth+2). A table is
 * one block — its rows are not blocks. Every entry is
 * {node, srcLine, srcEnd, depth, index} where index is the entry's
 * position in the returned array.
 */
export function flattenBlocks(doc) {
  const blocks = [];
  const push = (node, depth) => {
    blocks.push({
      node,
      srcLine: node.srcLine,
      srcEnd: node.srcEnd,
      depth,
      index: blocks.length,
    });
  };
  const visit = (node, depth) => {
    if (!node || typeof node !== 'object') return;
    push(node, depth);
    if (node.type === 'blockquote' && Array.isArray(node.children)) {
      for (const child of node.children) visit(child, depth + 1);
    } else if (node.type === 'list' && Array.isArray(node.items)) {
      for (const item of node.items) {
        if (!item || typeof item !== 'object') continue;
        push(item, depth + 1);
        if (Array.isArray(item.children)) {
          for (const child of item.children) visit(child, depth + 2);
        }
      }
    }
  };
  const children = doc && Array.isArray(doc.children) ? doc.children : [];
  for (const child of children) visit(child, 0);
  return blocks;
}

/**
 * The block the toggle should land on for a raw line: the DEEPEST entry
 * whose [srcLine, srcEnd] contains the line (ties at equal depth go to
 * the later-starting entry). If the line falls in a gap (blank lines
 * between blocks), the nearest entry ending before the line — the block
 * just above the gap, deepest such entry when several end together.
 * A line before the first block lands on the first entry; a line after
 * the last block lands on the last entry. Returns null for no blocks.
 */
export function blockAtLine(blocks, line) {
  if (!Array.isArray(blocks) || blocks.length === 0) return null;
  let best = null;
  for (const entry of blocks) {
    if (entry.srcLine <= line && line <= entry.srcEnd) {
      if (
        !best ||
        entry.depth > best.depth ||
        (entry.depth === best.depth &&
          (entry.srcLine > best.srcLine ||
            (entry.srcLine === best.srcLine && entry.index > best.index)))
      ) {
        best = entry;
      }
    }
  }
  if (best) return best;
  if (line < blocks[0].srcLine) return blocks[0];
  let above = null;
  for (const entry of blocks) {
    if (entry.srcEnd < line) {
      if (
        !above ||
        entry.srcEnd > above.srcEnd ||
        (entry.srcEnd === above.srcEnd &&
          (entry.depth > above.depth ||
            (entry.depth === above.depth && entry.index > above.index)))
      ) {
        above = entry;
      }
    }
  }
  return above ?? blocks[blocks.length - 1];
}

/** The raw line a fair-view block returns the cursor to. */
export function lineForBlock(entry) {
  return entry ? entry.srcLine : null;
}

/**
 * The nearest heading entry with srcLine <= line — DESIGN §6.3's
 * "heading nearest the top" made concrete — or null when no heading
 * stands at or above the line.
 */
export function headingAtOrAbove(blocks, line) {
  if (!Array.isArray(blocks)) return null;
  let best = null;
  for (const entry of blocks) {
    if (entry.node && entry.node.type === 'heading' && entry.srcLine <= line) {
      if (!best || entry.srcLine > best.srcLine) best = entry;
    }
  }
  return best;
}

/** Index (into blocks / the fair view's block order) of blockAtLine. */
export function blockIndexAtLine(blocks, line) {
  const entry = blockAtLine(blocks, line);
  return entry ? entry.index : -1;
}
