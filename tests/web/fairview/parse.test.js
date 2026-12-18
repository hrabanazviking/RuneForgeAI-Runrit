import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseDocument, registerBlockPlugin, getBlockPlugins } from '../../../web/fairview/parse.js';

const MIXED = [
  '---',               // 1
  'title: Synthetic',  // 2
  '---',               // 3
  '# Alpha *one* ##',  // 4
  '',                  // 5
  'First para line',   // 6
  'second para line',  // 7
  '',                  // 8
  '```js',             // 9
  'const x = 1;',      // 10
  '```',               // 11
  '',                  // 12
  '***',               // 13
  '',                  // 14
  '> quoted',          // 15
].join('\n');

test('mixed fixture: every core block shape and source lines', () => {
  const doc = parseDocument(MIXED);
  assert.equal(doc.type, 'document');
  assert.deepEqual(doc.children.map((n) => n.type), ['frontMatter', 'heading', 'paragraph', 'code', 'thematicBreak', 'blockquote']);
  const [fm, h, p, code, tb, q] = doc.children;
  assert.deepEqual([fm.srcLine, fm.srcEnd], [1, 3]);
  assert.equal(fm.raw, 'title: Synthetic');
  assert.deepEqual([h.depth, h.text, h.srcLine, h.srcEnd], [1, 'Alpha *one*', 4, 4]);
  assert.deepEqual([p.text, p.srcLine, p.srcEnd], ['First para line\nsecond para line', 6, 7]);
  assert.deepEqual([code.lang, code.text, code.srcLine, code.srcEnd], ['js', 'const x = 1;', 9, 11]);
  assert.deepEqual([tb.srcLine, tb.srcEnd], [13, 13]);
  assert.deepEqual([q.srcLine, q.srcEnd], [15, 15]);
  assert.equal(q.children[0].type, 'paragraph');
  assert.equal(q.children[0].text, 'quoted');
  assert.deepEqual([q.children[0].srcLine, q.children[0].srcEnd], [15, 15]);
});

test('fence blindness: headings and breaks inside a fence stay code', () => {
  const doc = parseDocument(['# Real', '', '~~~', '# not a heading', '---', '~~~', '', 'after'].join('\n'));
  assert.deepEqual(doc.children.map((n) => n.type), ['heading', 'code', 'paragraph']);
  assert.equal(doc.children[1].text, '# not a heading\n---');
  assert.deepEqual([doc.children[1].srcLine, doc.children[1].srcEnd], [3, 6]);
  assert.equal(doc.children[1].lang, '');
});

test('unclosed fence runs to EOF', () => {
  const doc = parseDocument('```py\nprint(1)\nprint(2)');
  assert.equal(doc.children.length, 1);
  assert.deepEqual([doc.children[0].lang, doc.children[0].text, doc.children[0].srcEnd], ['py', 'print(1)\nprint(2)', 3]);
});

test('setext headings: = is depth 1, --- underline is depth 2 not a break', () => {
  const doc = parseDocument(['Title One', '=========', '', 'Title Two', '---------', '', '---'].join('\n'));
  assert.deepEqual(doc.children.map((n) => n.type), ['heading', 'heading', 'thematicBreak']);
  assert.deepEqual([doc.children[0].depth, doc.children[0].text, doc.children[0].srcLine, doc.children[0].srcEnd], [1, 'Title One', 1, 2]);
  assert.deepEqual([doc.children[1].depth, doc.children[1].text, doc.children[1].srcLine, doc.children[1].srcEnd], [2, 'Title Two', 4, 5]);
  assert.deepEqual([doc.children[2].srcLine, doc.children[2].srcEnd], [7, 7]);
});

test('ATX depths, closing hashes stripped, hash without space is a paragraph', () => {
  const doc = parseDocument(['### Deep ###', '', '#nospace'].join('\n'));
  assert.deepEqual([doc.children[0].depth, doc.children[0].text], [3, 'Deep']);
  assert.equal(doc.children[1].type, 'paragraph');
  assert.equal(doc.children[1].text, '#nospace');
});

test('blockquote nesting: inner heading and nested quote keep source lines', () => {
  const doc = parseDocument(['intro', '', '> # Inner Head', '> text', '> > nested words', '', 'tail'].join('\n'));
  const q = doc.children[1];
  assert.equal(q.type, 'blockquote');
  assert.deepEqual([q.srcLine, q.srcEnd], [3, 5]);
  assert.deepEqual(q.children.map((n) => n.type), ['heading', 'paragraph', 'blockquote']);
  assert.deepEqual([q.children[0].text, q.children[0].srcLine], ['Inner Head', 3]);
  assert.deepEqual([q.children[1].text, q.children[1].srcLine], ['text', 4]);
  const nested = q.children[2];
  assert.deepEqual([nested.srcLine, nested.srcEnd], [5, 5]);
  assert.equal(nested.children[0].text, 'nested words');
  assert.equal(nested.children[0].srcLine, 5);
});

test('front matter only at line 1; a later --- is a thematic break', () => {
  const doc = parseDocument(['# Head', '', '---', '', 'body'].join('\n'));
  assert.deepEqual(doc.children.map((n) => n.type), ['heading', 'thematicBreak', 'paragraph']);
  assert.ok(!doc.children.some((n) => n.type === 'frontMatter'));
});

test('front matter closed by ... and heading inside it is not a heading', () => {
  const doc = parseDocument(['---', '# not a heading', '...', '# Real'].join('\n'));
  assert.deepEqual(doc.children.map((n) => n.type), ['frontMatter', 'heading']);
  assert.equal(doc.children[0].raw, '# not a heading');
  assert.deepEqual([doc.children[0].srcLine, doc.children[0].srcEnd], [1, 3]);
});

test('empty and blank-only documents have no children', () => {
  assert.deepEqual(parseDocument('').children, []);
  assert.deepEqual(parseDocument('\n\n  \n').children, []);
});

test('CRLF: \\r stays with the line content, lines split on \\n only', () => {
  const doc = parseDocument('one\r\ntwo');
  assert.equal(doc.children.length, 1);
  assert.equal(doc.children[0].text, 'one\r\ntwo');
});

// Plugin tests run last: registration is module-global and additive.
test('plugin registry: dummy plugin wins over paragraph, loses to fence', () => {
  const before = getBlockPlugins().length;
  registerBlockPlugin({
    name: 'dummy-marker',
    tryParse(lines, i) {
      if (!lines[i].startsWith('!!dummy')) return null;
      return { node: { type: 'dummy', text: lines[i].slice(7).trim() }, next: i + 1 };
    },
    render: () => null,
  });
  assert.equal(getBlockPlugins().length, before + 1);
  assert.equal(getBlockPlugins().at(-1).name, 'dummy-marker');
  const doc = parseDocument(['!!dummy hello', '', '```', '!!dummy fenced', '```'].join('\n'));
  assert.equal(doc.children[0].type, 'dummy');
  assert.equal(doc.children[0].text, 'hello');
  assert.deepEqual([doc.children[0].srcLine, doc.children[0].srcEnd], [1, 1]);
  assert.equal(doc.children[1].type, 'code');
  assert.equal(doc.children[1].text, '!!dummy fenced');
});

test('plugin ctx.parseBlocks recurses with correct line numbers', () => {
  registerBlockPlugin({
    name: 'dummy-box',
    tryParse(lines, i, ctx) {
      if (lines[i] !== '!!box') return null;
      let j = i + 1;
      const inner = [];
      while (j < lines.length && lines[j] !== '!!end') { inner.push(lines[j]); j++; }
      if (j >= lines.length) return null;
      return { node: { type: 'box', children: ctx.parseBlocks(inner, i + 2) }, next: j + 1 };
    },
    render: () => null,
  });
  const doc = parseDocument(['top', '', '!!box', '# Boxed', '!!end'].join('\n'));
  const box = doc.children[1];
  assert.equal(box.type, 'box');
  assert.deepEqual([box.srcLine, box.srcEnd], [3, 5]);
  assert.equal(box.children[0].type, 'heading');
  assert.equal(box.children[0].srcLine, 4);
});
