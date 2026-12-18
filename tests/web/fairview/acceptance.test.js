// WS-5 ACCEPTANCE — W10. Runs GREEN only at the coordinator's integration, when the
// sibling crews' web/fairview modules land together. Standalone it fails to load
// (module not found) — that is honest pre-integration state, NOT a stubbed proof
// (house law 4: no mock mode). Fixture sanity that CAN run now lives in fixtures.test.js.
// Line convention: 1-based source lines (the fair-view contract, DESIGN §6.6).
// (WS-5 integration reconciliation: W10's draft ran 0-based; the shipped
// modules are 1-based, so content-search targets shift +1 at use.)
// Pipeline assumption (flagged to coordinator): parseDocument(text) returns blocks
// or {blocks}; renderDocument/render + flattenBlocks consume that parse result;
// anchors consume the flattened block array. asBlocks() normalises the parse shape.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { parseDocument } from '../../../web/fairview/parse.js';
import { renderDocument } from '../../../web/fairview/render.js';
import { flattenBlocks, blockAtLine, blockIndexAtLine } from '../../../web/fairview/anchors.js';
import { createModeToggle } from '../../../web/fairview/toggle.js';
import { registerBuiltinPlugins } from '../../../web/fairview/plugins.js';
registerBuiltinPlugins();
import { tenTargetLines } from './fixtures.test.js';
const here = dirname(fileURLToPath(import.meta.url));
const fx = (n) => readFileSync(join(here, '..', 'fixtures', 'fairview', n), 'utf8');
const linesOf = (t) => t.replace(/\n$/, '').split('\n');
function asBlocks(parsed) { return Array.isArray(parsed) ? parsed : parsed.blocks; }
function flatOf(text) { const p = parseDocument(text); return { parsed: p, blocks: flattenBlocks(p) }; }
// --- hand-rolled minimal fakes (no DOM library, no dependencies) ---
class FakeClassList { constructor() { this.s = new Set(); } add(...c) { c.forEach((x) => this.s.add(x)); } remove(...c) { c.forEach((x) => this.s.delete(x)); } contains(c) { return this.s.has(c); } toggle(c, f) { if (f === undefined) f = !this.s.has(c); f ? this.s.add(c) : this.s.delete(c); return f; } }
class FakeEl {
  constructor(tag = 'div') { this.tagName = tag.toUpperCase(); this.classList = new FakeClassList(); this.attrs = {}; this.listeners = {}; this.style = {}; this.dataset = {}; this.children = []; this.textContent = ''; this.hidden = false; this.focused = false; }
  setAttribute(k, v) { this.attrs[k] = String(v); } getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; } removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(t, fn) { (this.listeners[t] ||= []).push(fn); } removeEventListener() {}
  appendChild(c) { this.children.push(c); return c; } querySelectorAll() { return []; } querySelector() { return null; }
  focus() { this.focused = true; } click() { (this.listeners.click || []).forEach((f) => f({ preventDefault() {} })); }
}
function makeHost(blocks, cursorLine, topLine) {
  const calls = { scrollToBlock: [], setCursorLine: [], scrollToLine: [], applyMode: [] };
  let mode = 'raw';
  return { calls,
    getMode: () => mode,
    applyMode: (m) => { mode = m; calls.applyMode.push(m); },
    getCursorLine: () => cursorLine,
    setCursorLine: (l) => { calls.setCursorLine.push(l); },
    getTopLine: () => topLine,
    scrollToLine: (l) => { calls.scrollToLine.push(l); },
    getTopBlockIndex: () => blockIndexAtLine(blocks, topLine),
    scrollToBlock: (i) => { calls.scrollToBlock.push(i); } };
}
const instantClock = (fn) => { fn(); return 1; };
function makeToggle(blocks, parsed, host) {
  return createModeToggle({ toggleEl: new FakeEl('div'), rawEl: new FakeEl('section'), fairEl: new FakeEl('section'), blocks, host, doc: new FakeEl('div'), reducedMotion: true, setTimeoutFn: instantClock });
}
// --- THE TEN PLACES ---
test('ten places: every landing is the block you left', () => {
  const text = fx('long-doc.md'); const lines = linesOf(text);
  const { parsed, blocks } = flatOf(text);
  assert.ok(blocks.length > 20, 'expected a rich block list');
  for (const t of tenTargetLines(lines)) {
    const cursorLine = t.line + 1; // content-search index (0-based) -> source line (1-based)
    const idx = blockIndexAtLine(blocks, cursorLine);
    assert.ok(idx >= 0, `${t.label}: no block contains cursor line ${cursorLine}`);
    const block = blocks[idx];
    assert.ok(block.srcLine <= cursorLine && cursorLine <= block.srcEnd, `${t.label}: block [${block.srcLine},${block.srcEnd}] must contain ${cursorLine}`);
    // top of view: nearest section heading at or above the cursor (fallback: doc start)
    let topLine = 1; for (let i = cursorLine; i >= 1; i--) { if (lines[i - 1].startsWith('## ')) { topLine = i; break; } }
    const topIdx = blockIndexAtLine(blocks, topLine); const topBlock = blocks[topIdx];
    const host = makeHost(blocks, cursorLine, topLine);
    const toggle = makeToggle(blocks, parsed, host);
    toggle.setMode('fair');
    // §6.3's two promises, separately: the SCROLL keeps the top block (the
    // heading topping the raw view tops the fair view); the CURSOR's block is
    // remembered by the toggle and proven on the return leg below.
    assert.ok(host.calls.scrollToBlock.includes(topIdx), `${t.label}: fair scroll must land on the top block scrollToBlock(${topIdx}), got ${JSON.stringify(host.calls.scrollToBlock)}`);
    const landed = blocks[host.calls.scrollToBlock[host.calls.scrollToBlock.length - 1]];
    assert.ok(landed === topBlock, `${t.label}: landed block must be the block at the top of the raw view`);
    host.calls.setCursorLine.length = 0; host.calls.scrollToLine.length = 0;
    toggle.setMode('raw');
    assert.ok(host.calls.setCursorLine.includes(block.srcLine), `${t.label}: raw cursor must return to block srcLine ${block.srcLine}, got ${JSON.stringify(host.calls.setCursorLine)}`);
    assert.ok(host.calls.scrollToLine.includes(topBlock.srcLine), `${t.label}: raw scroll must return to top block srcLine ${topBlock.srcLine}, got ${JSON.stringify(host.calls.scrollToLine)}`);
  }
});
// --- READS LIKE A BOOK ---
for (const name of ['corpus-roadmap.md', 'corpus-laws.md', 'corpus-saga.md']) {
  test(`${name}: reads like a book`, () => {
    const { parsed } = flatOf(fx(name));
    const html = String(renderDocument(parsed));
    assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, 'exactly one <h1');
    const levels = [...html.matchAll(/<h([1-6])[\s>]/g)].map((m) => Number(m[1]));
    assert.ok(levels.length >= 3, 'headings present');
    for (let i = 1; i < levels.length; i++) assert.ok(levels[i] <= levels[i - 1] + 1, `heading level skips: h${levels[i - 1]} -> h${levels[i]}`);
    for (const m of html.matchAll(/<img\b[^>]*>/g)) assert.ok(/\balt="[^"]*"/.test(m[0]), `img without alt: ${m[0]}`);
    for (const m of html.matchAll(/<table\b[\s\S]*?<\/table>/g)) assert.ok(m[0].includes('<th'), 'table without <th');
    const srcSeq = [...html.matchAll(/data-src-line="(\d+)"/g)].map((m) => Number(m[1]));
    assert.ok(srcSeq.length >= 10, `every block carries data-src-line (found ${srcSeq.length})`);
    for (let i = 1; i < srcSeq.length; i++) assert.ok(srcSeq[i] >= srcSeq[i - 1], `data-src-line not non-decreasing at ${i}: ${srcSeq[i - 1]} -> ${srcSeq[i]}`);
    assert.ok(!html.includes('<script'), 'unescaped <script in output');
  });
}
test('long-doc render: tables have th, images have alt, script text is escaped', () => {
  const { parsed } = flatOf(fx('long-doc.md'));
  const html = String(renderDocument(parsed));
  assert.ok(html.includes('<table'), 'long-doc has a table');
  for (const m of html.matchAll(/<table\b[\s\S]*?<\/table>/g)) assert.ok(m[0].includes('<th'), 'table without <th');
  assert.ok(html.includes('<img'), 'long-doc has images');
  for (const m of html.matchAll(/<img\b[^>]*>/g)) assert.ok(/\balt="[^"]+"/.test(m[0]), `img without alt text: ${m[0]}`);
  const evil = flatOf('Safe text.\n\n<script>alert(1)</script>\n');
  const evilHtml = String(renderDocument(evil.parsed));
  assert.ok(!evilHtml.includes('<script>alert'), 'source <script> must be escaped, never emitted raw');
});
// --- ANCHORS LIKE A MAP ---
test('anchor completeness on long-doc.md', () => {
  const text = fx('long-doc.md'); const lines = linesOf(text);
  const { blocks } = flatOf(text);
  lines.forEach((l, i) => { const n = i + 1; if (l.trim() === '') return; assert.ok(blocks.some((b) => b.srcLine <= n && n <= b.srcEnd), `non-blank line ${n} uncovered: ${l.slice(0, 50)}`); });
  const sample = []; for (let k = 0; k < 50; k++) sample.push(Math.floor((k / 50) * lines.length));
  for (const i of sample) {
    const n = i + 1; // sample indexes are 0-based; source lines are 1-based
    const containing = blocks.filter((b) => b.srcLine <= n && n <= b.srcEnd);
    let expected;
    if (containing.length) {
      expected = containing.reduce((a, b) => (b.depth > a.depth || (b.depth === a.depth && b.srcLine >= a.srcLine) ? b : a));
    } else {
      const before = blocks.filter((b) => b.srcEnd < n);
      expected = before.length
        ? before.reduce((a, b) => (b.srcEnd > a.srcEnd || (b.srcEnd === a.srcEnd && b.depth > a.depth) ? b : a))
        : blocks[0];
    }
    const got = blockAtLine(blocks, n);
    const gotBlock = typeof got === 'number' ? blocks[got] : got;
    assert.ok(gotBlock && expected && gotBlock.srcLine === expected.srcLine && gotBlock.srcEnd === expected.srcEnd, `line ${n}: blockAtLine disagrees with the contract scan`);
  }
});
