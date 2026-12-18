import { test } from 'node:test';
import assert from 'node:assert/strict';
import { tablesPlugin, tryParse, render } from '../../../web/fairview/plugin-tables.js';

const api = { renderInline: (t) => t, glyph: () => '<span class="src-anchor"></span>', renderBlocks: () => '' };
const ctx = {};

test('plugin is named tables', () => {
  assert.equal(tablesPlugin.name, 'tables');
  assert.equal(typeof tablesPlugin.tryParse, 'function');
  assert.equal(typeof tablesPlugin.render, 'function');
});

test('basic 3-col table with all alignments', () => {
  const lines = [
    '| Name | Age | City |',
    '| :--- | :---: | ---: |',
    '| Ada | 36 | Bergen |',
    '| Bo | 41 | Tromso |',
    '',
    'after',
  ];
  const r = tryParse(lines, 0, ctx);
  assert.ok(r);
  assert.equal(r.node.type, 'table');
  assert.equal(r.node.srcLine, 1);
  assert.equal(r.node.srcEnd, 4);
  assert.equal(r.next, 4);
  assert.deepEqual(r.node.align, ['left', 'center', 'right']);
  assert.deepEqual(r.node.header, ['Name', 'Age', 'City']);
  assert.deepEqual(r.node.rows, [['Ada', '36', 'Bergen'], ['Bo', '41', 'Tromso']]);
});

test('table without outer pipes', () => {
  const lines = ['Name | Age', '--- | ---', 'Ada | 36'];
  const r = tryParse(lines, 0, ctx);
  assert.ok(r);
  assert.deepEqual(r.node.header, ['Name', 'Age']);
  assert.deepEqual(r.node.align, [null, null]);
  assert.deepEqual(r.node.rows, [['Ada', '36']]);
  assert.equal(r.node.srcEnd, 3);
  assert.equal(r.next, 3);
});

test('escaped pipe inside a cell stays escaped in raw text', () => {
  const lines = ['| A | B |', '| --- | --- |', '| a \\| b | c |'];
  const r = tryParse(lines, 0, ctx);
  assert.ok(r);
  assert.deepEqual(r.node.rows, [['a \\| b', 'c']]);
});

test('ragged rows padded and truncated to header width', () => {
  const lines = ['| A | B | C |', '| --- | --- | --- |', '| 1 | 2 |', '| 1 | 2 | 3 | 4 |'];
  const r = tryParse(lines, 0, ctx);
  assert.ok(r);
  assert.deepEqual(r.node.rows, [['1', '2', ''], ['1', '2', '3']]);
});

test('delimiter/header count mismatch returns null', () => {
  assert.equal(tryParse(['| A | B |', '| --- |'], 0, ctx), null);
  assert.equal(tryParse(['| A |', '| --- | --- |'], 0, ctx), null);
});

test('header-looking line not followed by delimiter returns null', () => {
  assert.equal(tryParse(['| A | B |', '| x | y |'], 0, ctx), null);
  assert.equal(tryParse(['| A | B |'], 0, ctx), null);
  assert.equal(tryParse(['plain text', '---'], 0, ctx), null);
});

test('body stops at blank line and at pipe-less line', () => {
  const lines = ['A | B', '--- | ---', '1 | 2', 'no pipe here', '3 | 4'];
  const r = tryParse(lines, 0, ctx);
  assert.deepEqual(r.node.rows, [['1', '2']]);
  assert.equal(r.next, 3);
  assert.equal(r.node.srcEnd, 3);
});

test('srcLine offsets when table is not at top', () => {
  const lines = ['intro', '| A |', '| --- |', '| 1 |'];
  const r = tryParse(lines, 1, ctx);
  assert.equal(r.node.srcLine, 2);
  assert.equal(r.node.srcEnd, 4);
});

test('render: th scope, caption glyph, data attrs, alignment styles', () => {
  const lines = ['| Name | Age | City |', '| :--- | :---: | ---: |', '| Ada | 36 | Bergen |'];
  const { node } = tryParse(lines, 0, ctx);
  const html = render(node, ctx, api);
  assert.ok(html.startsWith('<table data-src-line="1" data-src-end="3">'));
  assert.ok(html.includes('<caption class="src-caption"><span class="src-anchor"></span></caption>'));
  assert.ok(html.includes('<th scope="col" style="text-align:left">Name</th>'));
  assert.ok(html.includes('<th scope="col" style="text-align:center">Age</th>'));
  assert.ok(html.includes('<th scope="col" style="text-align:right">City</th>'));
  assert.ok(html.includes('<td style="text-align:left">Ada</td>'));
  assert.ok(html.includes('<td style="text-align:center">36</td>'));
  assert.ok(html.includes('<td style="text-align:right">Bergen</td>'));
  assert.ok(html.includes('<thead>') && html.includes('<tbody>'));
});

test('render: no alignment means no style attribute; inline renderer is used', () => {
  const lines = ['A | B', '--- | ---', 'x | y'];
  const { node } = tryParse(lines, 0, ctx);
  const html = render(node, ctx, { renderInline: (t) => `<b>${t}</b>`, glyph: () => 'G' });
  assert.ok(html.includes('<th scope="col"><b>A</b></th>'));
  assert.ok(html.includes('<td><b>x</b></td>'));
  assert.ok(html.includes('<caption class="src-caption">G</caption>'));
  assert.ok(!html.includes('text-align'));
});

test('render returns null for non-table node', () => {
  assert.equal(render({ type: 'paragraph' }, ctx, api), null);
  assert.equal(render(null, ctx, api), null);
});
