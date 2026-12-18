// Tests for web/fairview/plugin-lists.js (WS-5, crew W2).
// Run: node --test tests/web/fairview/plugin-lists.test.js
//
// parse.js (W1) does not exist in this worktree yet, so this file carries a
// minimal local harness implementing the WS-5 parse contract's ctx surface:
// ctx.parseBlocks(lineArray, firstLineNo) handling paragraphs, headings and
// code fences minimally, and delegating list blocks back to the plugin under
// test (which is exactly how the real parser's plugin registry behaves).
// All fixtures are synthetic.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { listsPlugin } from '../../../web/fairview/plugin-lists.js';

// --- fake parser harness ----------------------------------------------------

function parseBlocks(lines, firstLineNo) {
  const ctx = { firstLineNo, parseBlocks };
  const nodes = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim() === '') { i += 1; continue; }
    if (line.startsWith('```')) {
      const start = i;
      const buf = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith('```')) { buf.push(lines[i]); i += 1; }
      const end = i < lines.length ? i : i - 1;
      if (i < lines.length) i += 1; // closing fence
      nodes.push({ type: 'code', text: buf.join('\n'), srcLine: firstLineNo + start, srcEnd: firstLineNo + end });
      continue;
    }
    const h = /^(#{1,6}) (.*)$/.exec(line);
    if (h) {
      nodes.push({ type: 'heading', level: h[1].length, text: h[2], srcLine: firstLineNo + i, srcEnd: firstLineNo + i });
      i += 1;
      continue;
    }
    const asList = listsPlugin.tryParse(lines, i, ctx);
    if (asList) { nodes.push(asList.node); i = asList.next; continue; }
    const start = i;
    const buf = [];
    while (i < lines.length && lines[i].trim() !== '' && !lines[i].startsWith('```')
      && !/^(#{1,6}) /.test(lines[i]) && !listsPlugin.tryParse(lines, i, ctx)) {
      buf.push(lines[i]); i += 1;
    }
    nodes.push({ type: 'paragraph', text: buf.join('\n'), srcLine: firstLineNo + start, srcEnd: firstLineNo + i - 1 });
  }
  return nodes;
}

function ctxAt(firstLineNo) { return { firstLineNo, parseBlocks }; }

function parseList(text, firstLineNo = 1) {
  const lines = text.split('\n');
  const res = listsPlugin.tryParse(lines, 0, ctxAt(firstLineNo));
  assert.ok(res, 'expected a list node');
  return res;
}

// --- fake render api ---------------------------------------------------------

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const api = {
  renderBlocks(children, ctx) {
    return children.map((n) => {
      if (n.type === 'list') return listsPlugin.render(n, ctx, api);
      if (n.type === 'paragraph') return `<p>${esc(n.text)}</p>`;
      if (n.type === 'heading') return `<h${n.level}>${esc(n.text)}</h${n.level}>`;
      if (n.type === 'code') return `<pre><code>${esc(n.text)}</code></pre>`;
      return '';
    }).join('');
  },
  renderInline(text) { return esc(text); },
  glyph(node) { return `<span class="src-glyph" data-src-line="${node.srcLine}">\u{16B1}</span>`; },
};

function renderList(text) {
  const { node } = parseList(text);
  return listsPlugin.render(node, ctxAt(1), api);
}

// --- parse tests -------------------------------------------------------------

test('flat unordered list', () => {
  const { node, next } = parseList('- alpha\n- beta\n- gamma');
  assert.equal(node.type, 'list');
  assert.equal(node.ordered, false);
  assert.equal(node.start, null);
  assert.equal(node.srcLine, 1);
  assert.equal(node.srcEnd, 3);
  assert.equal(next, 3);
  assert.equal(node.items.length, 3);
  assert.deepEqual(node.items.map((it) => [it.srcLine, it.srcEnd]), [[1, 1], [2, 2], [3, 3]]);
  assert.equal(node.items[0].task, null);
  assert.equal(node.items[0].children[0].type, 'paragraph');
  assert.equal(node.items[0].children[0].text, 'alpha');
});

test('ordered list keeps its start number', () => {
  const { node } = parseList('3. third\n4. fourth');
  assert.equal(node.ordered, true);
  assert.equal(node.start, 3);
  assert.equal(node.items.length, 2);
  const paren = parseList('5) five\n6) six');
  assert.equal(paren.node.start, 5);
});

test('nested list lives inside the parent item with honest line numbers', () => {
  const { node } = parseList('- outer\n  - inner one\n  - inner two\n- second');
  assert.equal(node.items.length, 2);
  const outer = node.items[0];
  assert.equal(outer.srcLine, 1);
  assert.equal(outer.srcEnd, 3);
  assert.equal(outer.children.length, 2);
  assert.equal(outer.children[0].type, 'paragraph');
  const sub = outer.children[1];
  assert.equal(sub.type, 'list');
  assert.equal(sub.srcLine, 2);
  assert.equal(sub.srcEnd, 3);
  assert.deepEqual(sub.items.map((it) => it.srcLine), [2, 3]);
  assert.equal(node.items[1].srcLine, 4);
});

test('task items: checkCol is exact for -, * and 1. markers', () => {
  const dash = parseList('- [ ] rope');
  assert.deepEqual(dash.node.items[0].task, { checked: false, checkCol: 3 });
  const star = parseList('* [x] sail');
  assert.deepEqual(star.node.items[0].task, { checked: true, checkCol: 3 });
  const starCaps = parseList('* [X] mast');
  assert.deepEqual(starCaps.node.items[0].task, { checked: true, checkCol: 3 });
  const ord = parseList('1. [ ] oar');
  assert.deepEqual(ord.node.items[0].task, { checked: false, checkCol: 4 });
  const ordParen = parseList('2) [x] rudder');
  assert.deepEqual(ordParen.node.items[0].task, { checked: true, checkCol: 4 });
  // The bracket text is stripped from the rendered content.
  assert.equal(dash.node.items[0].children[0].text, 'rope');
  // A bracket that is not a task marker stays plain text.
  const plain = parseList('- [y] not a task');
  assert.equal(plain.node.items[0].task, null);
  assert.equal(plain.node.items[0].children[0].text, '[y] not a task');
});

test('loose list (blank line between items) is still one list', () => {
  const { node, next } = parseList('- one\n\n- two\n\nAfterward');
  assert.equal(node.items.length, 2);
  assert.deepEqual(node.items.map((it) => it.srcLine), [1, 3]);
  assert.equal(node.srcEnd, 3);
  assert.equal(next, 3); // the paragraph line is not consumed
});

test('a code fence inside an item keeps fence lines out of the list', () => {
  const text = '- item\n  ```\n  - not an item\n  ```\n- after';
  const { node } = parseList(text);
  assert.equal(node.items.length, 2);
  const first = node.items[0];
  assert.equal(first.srcLine, 1);
  assert.equal(first.srcEnd, 4);
  assert.deepEqual(first.children.map((c) => c.type), ['paragraph', 'code']);
  assert.equal(first.children[1].text, '- not an item');
  assert.equal(first.children[1].srcLine, 2);
  assert.equal(first.children[1].srcEnd, 4);
  assert.equal(node.items[1].srcLine, 5);
});

test('multi-line item content keeps line numbers', () => {
  const { node } = parseList('- first line\n  second line\n- next');
  const para = node.items[0].children[0];
  assert.equal(para.type, 'paragraph');
  assert.equal(para.text, 'first line\nsecond line');
  assert.equal(para.srcLine, 1);
  assert.equal(para.srcEnd, 2);
});

test('non-list lines are refused', () => {
  assert.equal(listsPlugin.tryParse(['just prose'], 0, ctxAt(1)), null);
  assert.equal(listsPlugin.tryParse(['# heading'], 0, ctxAt(1)), null);
  assert.equal(listsPlugin.tryParse(['-no space'], 0, ctxAt(1)), null);
});

test('line numbers honour the ctx firstLineNo offset', () => {
  const { node } = parseList('- a\n- b', 10);
  assert.equal(node.srcLine, 10);
  assert.deepEqual(node.items.map((it) => it.srcLine), [10, 11]);
});

// --- render tests ------------------------------------------------------------

test('render: flat ul, glyph first, single paragraph unwrapped', () => {
  const html = renderList('- alpha\n- beta');
  assert.equal(html,
    '<ul>'
    + '<li data-src-line="1" data-src-end="1"><span class="src-glyph" data-src-line="1">\u{16B1}</span>alpha</li>'
    + '<li data-src-line="2" data-src-end="2"><span class="src-glyph" data-src-line="2">\u{16B1}</span>beta</li>'
    + '</ul>');
});

test('render: ol carries start attribute', () => {
  const html = renderList('3. third\n4. fourth');
  assert.ok(html.startsWith('<ol start="3">'));
  assert.ok(html.endsWith('</ol>'));
});

test('render: task item checkbox is exact and its paragraph unwraps', () => {
  const html = renderList('- [ ] buy rope');
  assert.equal(html,
    '<ul><li data-src-line="1" data-src-end="1" class="task-item">'
    + '<span class="src-glyph" data-src-line="1">\u{16B1}</span>'
    + '<input type="checkbox" class="task-box" data-src-line="1" data-check-col="3">'
    + 'buy rope</li></ul>');
  const done = renderList('* [x] sail');
  assert.ok(done.includes('<input type="checkbox" class="task-box" data-src-line="1" data-check-col="3" checked>'));
});

test('render: item with several children keeps its blocks', () => {
  const html = renderList('- text\n  - sub');
  assert.ok(html.includes('<p>text</p>'));
  assert.ok(html.includes('<ul>'));
  assert.ok(html.includes('>sub</li>'));
});
