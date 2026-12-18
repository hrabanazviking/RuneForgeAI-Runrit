import { test } from 'node:test';
import assert from 'node:assert/strict';
import { renderDocument, renderBlocks, glyph, anchorAttrs } from '../../../web/fairview/render.js';
import { registerBlockPlugin, __resetBlockPlugins } from '../../../web/fairview/parse.js';

const doc = (children) => ({ type: 'document', children });
const inline = (t) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;');
const ctx = { renderInline: inline };

test('glyph carries the exact source line and shape', () => {
  assert.equal(glyph({ srcLine: 7 }), '<span class="src-anchor" data-goto-line="7" title="Source line 7" aria-label="Go to source line 7" role="button" tabindex="0">\u16B1</span>');
});

test('anchorAttrs emits both ends', () => {
  assert.equal(anchorAttrs({ srcLine: 2, srcEnd: 5 }), ' data-src-line="2" data-src-end="5"');
});

test('heading depth mapping and glyph', () => {
  const html = renderDocument(doc([{ type: 'heading', depth: 3, text: 'Deep', srcLine: 4, srcEnd: 4 }]), ctx);
  assert.equal(html, '<h3 data-src-line="4" data-src-end="4">' + glyph({ srcLine: 4 }) + 'Deep</h3>');
  for (let d = 1; d <= 6; d++) {
    const h = renderBlocks([{ type: 'heading', depth: d, text: 'x', srcLine: 1, srcEnd: 1 }], ctx);
    assert.ok(h.startsWith(`<h${d} `) && h.endsWith(`</h${d}>`), `depth ${d}`);
  }
});

test('paragraph carries attrs, glyph and inline output', () => {
  const html = renderBlocks([{ type: 'paragraph', text: 'a < b', srcLine: 2, srcEnd: 2 }], ctx);
  assert.ok(html.startsWith('<p data-src-line="2" data-src-end="2">'));
  assert.ok(html.includes(glyph({ srcLine: 2 })));
  assert.ok(html.includes('a &lt; b'));
  assert.ok(html.endsWith('</p>'));
});

test('standalone image paragraph uses ctx.renderStandaloneImage when provided', () => {
  let seen = null;
  const c = { renderInline: inline, renderStandaloneImage: (img) => { seen = img; return '<figure>IMG</figure>'; } };
  const html = renderBlocks([{ type: 'paragraph', text: '![A stone](stone.png "The stone")', srcLine: 9, srcEnd: 9 }], c);
  assert.equal(html, '<figure>IMG</figure>');
  assert.deepEqual(seen, { alt: 'A stone', ref: 'stone.png', title: 'The stone' });
  const fallback = renderBlocks([{ type: 'paragraph', text: '![A stone](stone.png)', srcLine: 9, srcEnd: 9 }], ctx);
  assert.ok(fallback.startsWith('<p '));
});

test('code escapes markup and sets language class only when lang present', () => {
  const html = renderBlocks([{ type: 'code', lang: 'js', text: '<script>alert(1)</script>', srcLine: 5, srcEnd: 7 }], ctx);
  assert.ok(html.startsWith('<pre data-src-line="5" data-src-end="7">'));
  assert.ok(html.includes(glyph({ srcLine: 5 })));
  assert.ok(html.includes('<code class="language-js">&lt;script&gt;alert(1)&lt;/script&gt;</code>'));
  assert.ok(!html.includes('<script>'));
  const bare = renderBlocks([{ type: 'code', lang: null, text: 'plain', srcLine: 1, srcEnd: 1 }], ctx);
  assert.ok(bare.includes('<code>plain</code>'));
});

test('blockquote nests rendered children with its own glyph', () => {
  const html = renderBlocks([{ type: 'blockquote', srcLine: 3, srcEnd: 4, children: [{ type: 'paragraph', text: 'quoted', srcLine: 3, srcEnd: 4 }] }], ctx);
  assert.ok(html.startsWith('<blockquote data-src-line="3" data-src-end="4">'));
  assert.ok(html.includes(glyph({ srcLine: 3 })));
  assert.ok(html.includes('<p data-src-line="3" data-src-end="4">'));
  assert.ok(html.endsWith('</blockquote>'));
});

test('thematic break carries data attrs but no glyph', () => {
  const html = renderBlocks([{ type: 'thematicBreak', srcLine: 8, srcEnd: 8 }], ctx);
  assert.equal(html, '<hr data-src-line="8" data-src-end="8">');
});

test('front matter renders the filed B-WS5-1 shape, raw escaped', () => {
  const html = renderBlocks([{ type: 'frontMatter', raw: 'title: <Hall>', srcLine: 1, srcEnd: 3 }], ctx);
  assert.equal(html, '<section class="front-matter" data-src-line="1" data-src-end="3">' + glyph({ srcLine: 1 }) + '<em class="fm-name">Front matter</em><pre>title: &lt;Hall&gt;</pre></section>');
});

test('list and table delegate to registered plugins via the api', () => {
  __resetBlockPlugins();
  registerBlockPlugin({ name: 'list', tryParse: () => null, render: (node, c, api) => `<ul${api.anchorAttrs(node)}>${api.glyph(node)}<li>${node.items.length}</li></ul>` });
  registerBlockPlugin({ name: 'table', tryParse: () => null, render: (node, c, api) => `<table${api.anchorAttrs(node)}><tr><td>${api.renderInline(node.header[0], c)}</td></tr></table>` });
  const list = renderBlocks([{ type: 'list', ordered: false, start: 1, items: [{ srcLine: 2, srcEnd: 2, task: null, children: [] }], srcLine: 2, srcEnd: 2 }], ctx);
  assert.ok(list.startsWith('<ul data-src-line="2" data-src-end="2">'));
  assert.ok(list.includes('<li>1</li>'));
  const table = renderBlocks([{ type: 'table', align: [null], header: ['H'], rows: [], srcLine: 6, srcEnd: 8 }], ctx);
  assert.ok(table.startsWith('<table data-src-line="6" data-src-end="8">'));
  __resetBlockPlugins();
});

test('unrendered plugin-backed and unknown types become comments', () => {
  __resetBlockPlugins();
  assert.equal(renderBlocks([{ type: 'list', ordered: false, start: 1, items: [], srcLine: 1, srcEnd: 1 }], ctx), '<!-- unrendered: list -->');
  assert.equal(renderBlocks([{ type: 'mystery', srcLine: 1, srcEnd: 1 }], ctx), '<!-- unrendered: mystery -->');
});

test('every block in a mixed document carries its source span; blocks join with newline', () => {
  const html = renderDocument(doc([
    { type: 'heading', depth: 1, text: 'T', srcLine: 1, srcEnd: 1 },
    { type: 'paragraph', text: 'body', srcLine: 3, srcEnd: 4 },
    { type: 'thematicBreak', srcLine: 6, srcEnd: 6 },
  ]), ctx);
  const lines = html.split('\n');
  assert.equal(lines.length, 3);
  assert.ok(lines[0].includes('data-src-line="1" data-src-end="1"'));
  assert.ok(lines[1].includes('data-src-line="3" data-src-end="4"'));
  assert.ok(lines[2].includes('data-src-line="6" data-src-end="6"'));
});

test('default stub inline is used when ctx supplies none', () => {
  const html = renderBlocks([{ type: 'paragraph', text: 'a < b', srcLine: 1, srcEnd: 1 }]);
  assert.ok(html.includes('a &lt; b'));
});
