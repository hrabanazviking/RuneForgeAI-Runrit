// anchors.js — STUB (WS-5 crew W7, toggle worktree only).
//
// The real anchors.js belongs to crew W6 (parallel crew) and exports
// flattenBlocks(doc) plus blockAtLine(blocks, line) /
// blockIndexAtLine(blocks, line) over flattened entries
// { srcLine, srcEnd, index }. This stub exists only so that toggle.js's
// import of './anchors.js' resolves under `node --test` in this worktree.
// The WS-5 coordinator DISCARDS this stub at integration and keeps W6's
// real module. The semantics below mirror the contracted shapes: a line
// belongs to the last block whose srcLine <= line <= srcEnd; a line in a
// gap between blocks belongs to the preceding block; a line before the
// first block belongs to no block (null / -1).

export function flattenBlocks(doc) {
  // STUB: the real W6 implementation flattens a parsed document. Here a
  // doc that is already an array of block entries is returned indexed.
  if (!Array.isArray(doc)) return [];
  return doc.map((b, i) => ({ srcLine: b.srcLine, srcEnd: b.srcEnd, index: i }));
}

export function blockIndexAtLine(blocks, line) {
  if (!Array.isArray(blocks) || blocks.length === 0) return -1;
  let found = -1;
  for (let i = 0; i < blocks.length; i++) {
    if (blocks[i].srcLine <= line) found = i;
    if (blocks[i].srcLine <= line && line <= blocks[i].srcEnd) return i;
  }
  return found;
}

export function blockAtLine(blocks, line) {
  const i = blockIndexAtLine(blocks, line);
  return i < 0 ? null : blocks[i];
}
