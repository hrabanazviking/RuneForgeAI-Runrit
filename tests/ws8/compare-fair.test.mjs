// WS-8 integration test - the compare-fair x diff seam.
// compare-fair's first draft called pairBlocks(linesA, linesB), a shape
// W4's diff never shipped; every fair compare silently degraded to
// unmarked. This test pins the seam: with the REAL RunritDiff present,
// renderCompareFair must light changed/added blocks and pair every tint
// with an sr-only word (DESIGN 8.4, 4.1). Coordinator integration fix.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const Diff = require('../../web/stonerow/diff.js');
const Fair = require('../../web/stonerow/fairmd.js');
const CF = require('../../web/stonerow/compare-fair.js');
const fx = require('../../web/stonerow/fixtures/stones-fixture.js');

globalThis.RunritDiff = Diff;
globalThis.RunritFair = Fair;

test('compare-fair marks changed and added blocks against the real diff', () => {
  const V3 = fx.stones[2].content, V5 = fx.stones[4].content;
  const c = { innerHTML: '' };
  CF.renderCompareFair(c, V3, V5, 'Earlier stone', 'Later stone');
  const html = c.innerHTML;
  assert.match(html, /fair-changed/, 'changed blocks are lit');
  assert.match(html, /fair-added/, 'added blocks are lit');
  assert.match(html, /sr-only/, 'every tint is paired with a word');
  assert.ok(html.includes('Earlier stone') && html.includes('Later stone'), 'labels present');
});

test('compare-fair of identical texts marks nothing', () => {
  const V5 = fx.stones[4].content;
  const c = { innerHTML: '' };
  CF.renderCompareFair(c, V5, V5, 'Same', 'Same');
  assert.doesNotMatch(c.innerHTML, /fair-changed|fair-added|fair-removed/);
});
