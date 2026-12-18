import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { rowsFor, escapeHtml } from '../../web/rawbench/domview.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const read = (rel) => readFileSync(join(root, rel), 'utf8');
const html = read('web/rawbench/editor.html');
const frame = read('web/rawbench/frame.js');
const domview = read('web/rawbench/domview.js');
const css = read('web/rawbench/bench.css');

test('rowsFor escapes document text: <script> and & are data, spans stay intact', () => {
  const line = 'x <script>alert(1)</script> & y';
  const rows = rowsFor({ firstLine: 0, lines: [{ n: 3, text: line, spans: [
    { start: 0, end: 2, cls: 'md-h' }, { start: 2, end: line.length, cls: 'md-text' }] }] });
  assert.equal(rows.length, 1); assert.equal(rows[0].n, 3);
  assert.ok(!rows[0].html.includes('<script>'), rows[0].html);
  assert.ok(rows[0].html.includes('&lt;script&gt;'));
  assert.ok(rows[0].html.includes('&amp;'));
  assert.ok(rows[0].html.includes('<span class="md-h">x </span>'));
  // Stripping the span tags and unescaping reproduces the raw line exactly.
  const stripped = rows[0].html.replace(/<\/?span[^>]*>/g, '')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
  assert.equal(stripped, line);
});

test('rowsFor span offsets map to RAW text, not escaped text', () => {
  const line = 'a & b'; // & escapes to &amp; (5 chars) — offsets must not shift
  const rows = rowsFor({ lines: [{ n: 0, text: line, spans: [{ start: 4, end: 5, cls: 'md-em' }] }] });
  assert.equal(rows[0].html, 'a &amp; <span class="md-em">b</span>');
});

test('rowsFor: gaps render as escaped plain text, bad classes are dropped', () => {
  const rows = rowsFor({ lines: [{ n: 0, text: '<b>x</b>', spans: [{ start: 3, end: 4, cls: 'x" onmouseover="evil' }] }] });
  assert.ok(!rows[0].html.includes('onmouseover'));
  assert.ok(rows[0].html.includes('&lt;b&gt;'));
  assert.equal(escapeHtml('<a & "q">'), '&lt;a &amp; &quot;q&quot;&gt;');
});

test('editor.html: radiogroup has Raw first with aria-checked=true, Fair second', () => {
  const rawIdx = html.indexOf('id="btn-raw"'); const fairIdx = html.indexOf('id="btn-fair"');
  assert.ok(rawIdx > -1 && fairIdx > rawIdx);
  assert.match(html, /id="btn-raw" role="radio" aria-checked="true"/);
  assert.match(html, /id="btn-fair" role="radio" aria-checked="false"/);
  assert.ok(html.includes('ᚱ'));
  assert.ok(html.includes('ᚠ'));
  assert.match(html, /role="radiogroup"/);
});

test('editor.html: no external http(s) src/href, no IP literals in shipped frame files', () => {
  assert.ok(!/(?:src|href)\s*=\s*"https?:\/\//.test(html), 'external src/href found');
  const ip = /\b(?:\d{1,3}\.){3}\d{1,3}\b/;
  for (const [name, text] of [['editor.html', html], ['frame.js', frame], ['domview.js', domview], ['bench.css', css]]) {
    assert.ok(!ip.test(text), `${name} contains an IP literal`);
  }
});

test('frame.js boots raw: no boot-path call switches to fair', () => {
  assert.ok(!frame.includes("setMode('fair')") || frame.indexOf("setMode('fair')") > frame.indexOf('function setMode'));
  // The only fair entry is the toggle/menu seam, guarded by __runritFairView.
  assert.ok(frame.includes('__runritFairView'));
  assert.ok(frame.includes('Fair view — the source is untouched') || html.includes('Fair view — the source is untouched'));
  assert.ok(frame.includes('WS-2 SEAM STAND-IN') || frame.includes('seam stand-in') || frame.includes('STAND-IN'));
});

test('every module frame.js imports exists on disk', () => {
  const imports = [...frame.matchAll(/from\s+'\.\/([a-z]+\.js)'/g)].map((m) => m[1]);
  assert.ok(imports.length >= 5, imports.join(','));
  for (const f of imports) assert.ok(existsSync(join(root, 'web/rawbench', f)), f);
});

test('keyboard-map dialog lists the load-bearing chords', () => {
  for (const chord of ['Ctrl+E','Ctrl+F','Ctrl+H','Ctrl+G','Ctrl+Shift+O','Ctrl+D','Ctrl+S','Ctrl+Z','Ctrl+Shift+Z','Ctrl+Y','Ctrl+A','F2','Home','End','PageUp','PageDown']) {
    assert.ok(html.includes(chord), `missing ${chord}`);
  }
});

test('menus list the §5.3 menus and items; counts format and bench-head present', () => {
  for (const menu of ['File','Edit','View','Insert','Format','Tools','Help']) assert.ok(html.includes(`>${menu}</button>`) || html.includes(`data-menu`), menu);
  for (const item of ['Undo','Redo','Find','Replace','Go to line','Outline','Keyboard map','About','Formatted','Select all']) assert.ok(html.includes(item), item);
  assert.ok(html.includes('words') && html.includes('lines'));
  assert.ok(frame.includes('words') && frame.includes('lines'));
  for (const s of ['spaces: 2','wrap: off','UTF-8','Markdown','the source is the document — raw changes nothing']) assert.ok(html.includes(s), s);
  assert.ok(html.includes('id="carveword"') && html.includes('id="btn-stones"') && html.includes('id="btn-share"'));
  assert.ok(html.includes('id="findbar"') && html.includes('id="outline-panel"') && html.includes('id="gotobar"'));
});

test('bench.css carries the design tokens and live-element rules, no external refs', () => {
  for (const tok of ['--violet:#5b2ea6','--ink:#17141f','--mono:']) assert.ok(css.includes(tok), tok);
  for (const sel of ['.caret','.sel','.findbar','.outline','.dropdown','wrap-on']) assert.ok(css.includes(sel), sel);
  assert.ok(!/https?:\/\//.test(css));
});
