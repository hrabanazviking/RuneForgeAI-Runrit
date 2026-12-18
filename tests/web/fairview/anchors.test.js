// anchors.test.js — WS-5 W6: the anchor engine (DESIGN §6.3, §6.6).
// Hand-built synthetic AST; the module under test is pure and never
// sees the parser. Line map of the fixture document:
//   1  # Title
//   3  Intro paragraph (3-4)
//   6  ## Section
//   8  > Quote paragraph one
//   9  >
//  10  > Quote paragraph two        (blockquote 8-10)
//  12  - First item
//  13  - Second item
//  14    - Nested item A
//  15    - Nested item B            (list 12-16)
//  16  - [ ] Task item
//  18  ``` fence (18-20)
//  22  table (22-24)
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  flattenBlocks,
  blockAtLine,
  lineForBlock,
  headingAtOrAbove,
  blockIndexAtLine,
} from '../../../web/fairview/anchors.js';

const para = (srcLine, srcEnd = srcLine) => ({ type: 'paragraph', srcLine, srcEnd });
const item = (srcLine, srcEnd, children, extra = {}) => ({ srcLine, srcEnd, children, ...extra });

function buildDoc() {
  return {
    type: 'document',
    children: [
      { type: 'heading', level: 1, srcLine: 1, srcEnd: 1 },
      para(3, 4),
      { type: 'heading', level: 2, srcLine: 6, srcEnd: 6 },
      { type: 'blockquote', srcLine: 8, srcEnd: 10, children: [para(8), para(10)] },
      {
        type: 'list', srcLine: 12, srcEnd: 16,
        items: [
          item(12, 12, [para(12)]),
          item(13, 15, [
            para(13),
            {
              type: 'list', srcLine: 14, srcEnd: 15,
              items: [item(14, 14, [para(14)]), item(15, 15, [para(15)])],
            },
          ]),
          item(16, 16, [para(16)], { task: true, checked: false }),
        ],
      },
      { type: 'code', srcLine: 18, srcEnd: 20 },
      { type: 'table', srcLine: 22, srcEnd: 24 },
    ],
  };
}

const blocks = flattenBlocks(buildDoc());

test('flattenBlocks: document order, depth and index', () => {
  // [srcLine, depth] for every expected block, in order.
  const expected = [
    [1, 0],   // 0  title heading
    [3, 0],   // 1  intro paragraph
    [6, 0],   // 2  section heading
    [8, 0],   // 3  blockquote
    [8, 1],   // 4  quote paragraph one
    [10, 1],  // 5  quote paragraph two
    [12, 0],  // 6  list
    [12, 1],  // 7  item one
    [12, 2],  // 8  item one's paragraph
    [13, 1],  // 9  item two
    [13, 2],  // 10 item two's paragraph
    [14, 2],  // 11 nested list
    [14, 3],  // 12 nested item A
    [14, 4],  // 13 nested item A's paragraph
    [15, 3],  // 14 nested item B
    [15, 4],  // 15 nested item B's paragraph
    [16, 1],  // 16 task item
    [16, 2],  // 17 task item's paragraph
    [18, 0],  // 18 code fence
    [22, 0],  // 19 table
  ];
  assert.equal(blocks.length, expected.length);
  expected.forEach(([srcLine, depth], i) => {
    assert.equal(blocks[i].index, i, `index at ${i}`);
    assert.equal(blocks[i].srcLine, srcLine, `srcLine at ${i}`);
    assert.equal(blocks[i].depth, depth, `depth at ${i}`);
    assert.ok(blocks[i].srcEnd >= blocks[i].srcLine, `range at ${i}`);
  });
});

test('flattenBlocks: containers, items and the table-as-one-block', () => {
  assert.equal(blocks[3].node.type, 'blockquote');
  assert.equal(blocks[6].node.type, 'list');
  assert.equal(blocks[11].node.type, 'list'); // nested list is its own block
  assert.equal(blocks[7].node, blocks[6].node.items[0]); // item pseudo-block wraps the item object
  assert.equal(blocks[16].node.task, true); // the task item
  const tables = blocks.filter((b) => b.node.type === 'table');
  assert.equal(tables.length, 1); // rows are not blocks
  assert.equal(tables[0].srcEnd, 24);
  assert.deepEqual(flattenBlocks({ type: 'document', children: [] }), []);
  assert.deepEqual(flattenBlocks(null), []);
});

test('blockAtLine: deepest entry wins inside a nested item', () => {
  const hit = blockAtLine(blocks, 14);
  assert.equal(hit.index, 13); // nested item A's own paragraph, depth 4
  assert.equal(hit.depth, 4);
  assert.equal(hit.node.type, 'paragraph');
  // Line 13 is inside list > item two > its paragraph.
  assert.equal(blockAtLine(blocks, 13).index, 10);
  // Line 9 is the blank quote line: only the blockquote contains it.
  assert.equal(blockAtLine(blocks, 9).index, 3);
});

test('blockAtLine: a blank line in a gap lands on the block above', () => {
  assert.equal(blockAtLine(blocks, 5).index, 1); // intro paragraph, above the section heading
  assert.equal(blockAtLine(blocks, 11).index, 5); // quote paragraph two, above the list
  assert.equal(blockAtLine(blocks, 17).index, 17); // task item's paragraph, above the fence
  assert.equal(blockAtLine(blocks, 21).index, 18); // the fence, above the table
});

test('blockAtLine: edges — line 1, past EOF, inside the fence, the heading line', () => {
  assert.equal(blockAtLine(blocks, 1).index, 0);
  assert.equal(blockAtLine(blocks, 0).index, 0); // before the first block
  assert.equal(blockAtLine(blocks, 999).index, 19); // past EOF -> last block
  assert.equal(blockAtLine(blocks, 19).index, 18); // inside the fence
  assert.equal(blockAtLine(blocks, 18).index, 18); // fence opening line
  assert.equal(blockAtLine(blocks, 20).index, 18); // fence closing line
  const heading = blockAtLine(blocks, 6); // the heading line itself
  assert.equal(heading.index, 2);
  assert.equal(heading.node.type, 'heading');
  assert.equal(blockAtLine([], 5), null);
});

test('lineForBlock returns the entry source line', () => {
  assert.equal(lineForBlock(blocks[11]), 14);
  assert.equal(lineForBlock(blockAtLine(blocks, 19)), 18);
  assert.equal(lineForBlock(null), null);
});

test('headingAtOrAbove: mid-document, at a heading, and before any heading', () => {
  assert.equal(headingAtOrAbove(blocks, 10).srcLine, 6); // section governs the quote
  assert.equal(headingAtOrAbove(blocks, 24).srcLine, 6); // and the table
  assert.equal(headingAtOrAbove(blocks, 4).srcLine, 1); // title governs the intro
  assert.equal(headingAtOrAbove(blocks, 6).srcLine, 6); // the heading line itself
  const late = flattenBlocks({
    type: 'document',
    children: [para(1, 2), { type: 'heading', level: 1, srcLine: 4, srcEnd: 4 }],
  });
  assert.equal(headingAtOrAbove(late, 2), null); // before any heading
  assert.equal(headingAtOrAbove(late, 4).srcLine, 4);
});

test('blockIndexAtLine is consistent with blockAtLine', () => {
  for (const line of [1, 4, 5, 6, 9, 11, 13, 14, 16, 19, 21, 24, 999]) {
    const idx = blockIndexAtLine(blocks, line);
    assert.equal(blocks[idx], blockAtLine(blocks, line), `line ${line}`);
    assert.equal(idx, blockAtLine(blocks, line).index, `line ${line}`);
  }
  assert.equal(blockIndexAtLine(blocks, 14), 13);
  assert.equal(blockIndexAtLine([], 3), -1);
});
