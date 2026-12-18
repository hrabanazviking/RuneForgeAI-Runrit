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


test('menu contract: each menu equals DESIGN \u00a75.3 verbatim, in order (SUP-001)', () => {
  const expected = {
    file: ['New', 'Open\u2026', 'Take a copy (.md)', 'Take a copy (.html)', 'Make a copy', 'Rename', 'Move to shelf', 'Move to Trash', 'Stones\u2026'],
    edit: ['Undo', 'Redo', 'Cut', 'Copy', 'Paste', 'Find', 'Replace', 'Go to line'],
    view: ['Raw', 'Formatted', 'Line numbers', 'Wrap long lines', 'Outline', 'Dark page'],
    insert: ['Link', 'Picture from the Store', 'Table', 'Code fence', 'Rune-stone break'],
    format: ['Heading 1', 'Heading 2', 'Heading 3', 'Bold', 'Italic', 'Code', 'Quote', 'List'],
    tools: ['Spell-check the fair view', 'Word count', 'Keyboard map'],
    help: ['Keyboard map', 'About the hall'],
  };
  const labels = (name) => {
    const m = html.match(new RegExp('data-dropdown="' + name + '">([\\s\\S]*?)</div>'));
    assert.ok(m, 'dropdown ' + name + ' missing');
    return [...m[1].matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)]
      .map((b) => b[1].replace(/<span class="sc">[\s\S]*?<\/span>/g, '').replace(/<[^>]+>/g, '').trim());
  };
  for (const [menu, items] of Object.entries(expected)) assert.deepEqual(labels(menu), items, menu);
  const btn = (action) => html.match(new RegExp('data-action="' + action + '">([\\s\\S]*?)</button>'))[1];
  for (const [action, sc] of [['undo','Ctrl+Z'],['redo','Ctrl+Shift+Z'],['find','Ctrl+F'],['replace','Ctrl+H'],['goto','Ctrl+G'],['mode-raw','Ctrl+E'],['mode-fair','Ctrl+E'],['outline','Ctrl+Shift+O']]) {
    assert.ok(btn(action).includes('<span class="sc">' + sc + '</span>'), action + ' shortcut ' + sc);
  }
  const allLabels = Object.keys(expected).flatMap((menu) => labels(menu));
  for (const gone of ['Carve now', 'Select all', 'Add next occurrence', 'Toggle comment', 'Toggle auto-close', 'Redo (alt)', 'Toggle soft wrap', 'Toggle line numbers', 'About the Raw Bench', 'Heading', 'List item']) {
    assert.ok(!allLabels.includes(gone), gone);
  }
  for (const goneAction of ['carve-now', 'select-all', 'add-next', 'toggle-comment', 'toggle-autoclose', 'redo-alt']) {
    assert.ok(!html.includes('data-action="' + goneAction + '"'), goneAction);
  }
});

test('menu wiring: WS-4 items are real in frame.js, other owners are seamed by name', () => {
  for (const a of ['take-copy-md','word-count','dark-page','cut','copy','paste','insert-link','insert-table','rune-stone','format-heading-1','format-quote','format-list']) {
    assert.ok(frame.includes("'" + a + "'"), a);
  }
  for (const owner of ['WS-3, the Hall', 'WS-5', 'WS-6', 'WS-8']) assert.ok(frame.includes(owner), owner);
  assert.ok(frame.includes('navigator.clipboard'));
  assert.ok(frame.includes('createObjectURL'));
  assert.ok(frame.includes('wordcount-dialog') && html.includes('id="wordcount-dialog"'));
  assert.ok(frame.includes('dark-page') && css.includes('.stage.dark-page'));
});
